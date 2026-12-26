"""Die Stimmung an der Börse als eine Zahl: 0 = alle haben Angst und verkaufen, 100 = alle wollen kaufen. Für den Tacho in der App.

Fünf Anzeiger aus echten Tageskursen, jeder verglichen mit dem Jahr davor. Es zählt, an wie vielen von 100 Tagen er niedriger stand:
  1. der VIX, das „Angst-Barometer“ (umgekehrt: hoher VIX = Angst)
  2. der S&P 500 gegenüber seinem Schnitt der letzten 125 Tage
  3. wie viele Aktien der Watchlist über ihrem Schnitt der letzten 50 Tage stehen
  4. ob Aktien in den letzten 20 Tagen besser liefen als Staatsanleihen (die kauft, wer Angst hat)
  5. ob riskante Firmenanleihen besser liefen als sichere Staatsanleihen
50 ist also ein ganz normaler Tag. Es beschreibt, wie es gerade ist, und sagt nichts voraus.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Callable

import numpy as np
import pandas as pd

from .config import ordner
from .indicators import sma

JAHR = 250                       # Handelstage zum Vergleich
VERLAUF = 60                     # so viele Tage zeigt die Linie in der App
MINDESTENS = 3                   # so viele der fünf Anzeiger müssen da sein
LANGE, SICHERE, RISKANTE = "TLT", "IEI", "HYG"  # Fonds: lange und mittlere US-Staatsanleihen, riskante Firmenanleihen
TEILE = ("vix", "trend", "breite", "anleihen", "risiko")


def symbole(cfg: dict) -> list[str]:
    return [cfg["markt"]["vix"], cfg["markt"]["indizes"]["US"], LANGE, SICHERE, RISKANTE, *(a["symbol"] for a in cfg["watchlist"] if a.get("region") == "US")]


def _rang(reihe: pd.Series) -> pd.Series:
    """An wie vielen von 100 Tagen im Jahr davor war der Wert niedriger? Gleiche zählen halb."""
    def rang(x):
        davor = x[:-1][~np.isnan(x[:-1])]
        return 100 * ((davor < x[-1]).mean() + (davor == x[-1]).mean() / 2) if len(davor) >= JAHR // 2 and x[-1] == x[-1] else np.nan
    return reihe.rolling(JAHR + 1, min_periods=1).apply(rang, raw=True)


def berechnen(kurse: dict[str, pd.DataFrame], cfg: dict) -> dict | None:
    """kurse: Tageskerzen je Symbol, zwei Jahre. None = zu wenig davon ist da."""
    vix, index = cfg["markt"]["vix"], cfg["markt"]["indizes"]["US"]
    if (sp := kurse.get(index)) is None or len(sp) < JAHR:
        return None
    zu = pd.DataFrame({s: pd.Series(df["close"].to_numpy(float), index=pd.to_datetime(df.index.date)) for s, df in kurse.items() if len(df) > 1})
    zu = zu.sort_index().ffill(limit=5).reindex(pd.to_datetime(sp.index.date))  # es zählen die Handelstage der Aktienbörse
    seit20 = 100 * (zu / zu.shift(20) - 1)
    aktien = [a["symbol"] for a in cfg["watchlist"] if a["symbol"] in zu]
    schnitt = {s: sma(zu[s], 50) for s in aktien}
    werte = {"trend": 100 * (zu[index] / sma(zu[index], 125) - 1)}
    if vix in zu:
        werte["vix"] = zu[vix]
    if len(aktien) >= 5:
        darueber = pd.DataFrame({s: (zu[s] > m).where(m.notna()) for s, m in schnitt.items()}).astype(float)
        werte["breite"] = 100 * darueber.mean(axis=1)
    if LANGE in zu:
        werte["anleihen"] = seit20[index] - seit20[LANGE]
    if RISKANTE in zu and SICHERE in zu:
        werte["risiko"] = seit20[RISKANTE] - seit20[SICHERE]
    raenge = pd.DataFrame({k: _rang(v) for k, v in werte.items()})
    if "vix" in raenge:
        raenge["vix"] = 100 - raenge["vix"]
    verlauf = raenge.mean(axis=1).where(raenge.notna().sum(axis=1) >= MINDESTENS).dropna()
    if verlauf.empty or verlauf.index[-1] != zu.index[-1]:
        return None
    heute, jetzt = raenge.iloc[-1], {k: float(v.iloc[-1]) for k, v in werte.items()}
    da = [k for k in TEILE if k in raenge and heute[k] == heute[k]]
    ganz = lambda r: int(r) if r in (0, 100) else min(99, max(1, round(r)))  # 100 und 0 heißen in der App „so viel wie nie“ und „so wenig wie nie“
    return {"wert": round(float(verlauf.iloc[-1])), "tag": f"{zu.index[-1]:%Y-%m-%d}", "raenge": {k: ganz(float(heute[k])) for k in da},
            "werte": {k: round(jetzt[k], 1) for k in da}, "aktien": [round(jetzt["breite"] * len(aktien) / 100), len(aktien)] if "breite" in da else None,
            "verlauf": [round(float(x)) for x in verlauf.iloc[-VERLAUF:]]}


# ---------------------------------------------------------------- Gemerkt
def _datei():
    return ordner("data") / "stimmung.json"


def gespeichert() -> dict | None:
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
        return d if {"wert", "raenge", "werte", "verlauf", "zeit"} <= d.keys() else None
    except (OSError, ValueError, AttributeError):
        return None


def lade(cfg: dict, jetzt: datetime, laden: Callable, log: Callable[[str], None] = print) -> dict | None:
    """Neu rechnen und merken. laden(symbole, intervall, zeitraum): siehe kurse.lade_alle."""
    alle = symbole(cfg)
    kurse = laden(alle, "1d", "2y", bereinigt=True)
    if fehlen := [s for s in alle if s not in kurse]:
        kurse |= laden(fehlen, "1d", "2y", bereinigt=True)  # beim ersten Mal stolpern oft einzelne
    if (d := berechnen(kurse, cfg)) is None:
        log(f"Stimmung: zu wenige Kurse ({len(kurse)} von {len(alle)})")
        return gespeichert()
    d["zeit"] = jetzt.isoformat(timespec="seconds")
    _datei().write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    log(f"Stimmung: {d['wert']} von 100 (" + ", ".join(f"{k} {r}" for k, r in d["raenge"].items()) + ")")
    return d


def fuer_app(d: dict | None) -> list | None:
    """Kurz für die Startseite der App: [Zeit, Wert, Ränge, Werte, [Aktien darüber, von], Verlauf]. −1 und null: Dieser Anzeiger fehlt gerade."""
    if not d:
        return None
    return [int(datetime.fromisoformat(d["zeit"]).timestamp()), d["wert"], [d["raenge"].get(k, -1) for k in TEILE], [d["werte"].get(k) for k in TEILE],
            d.get("aktien") or [0, 0], d["verlauf"]]
