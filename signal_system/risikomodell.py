"""Risikomodell: Wie gefährlich ist ein Trade? Ergebnis: Score 1 (gering) bis 10 (extrem).

Bausteine:
  * Knock-out-Wahrscheinlichkeit im Haltezeitraum – zweifach geschätzt, der höhere Wert zählt:
      1. Formel (Barrieren-Wahrscheinlichkeit einer zufälligen Kursbewegung, vorsichtige Vola)
      2. Historie: Wie oft fiel die Aktie in der Vergangenheit innerhalb von N Tagen so tief?
  * Kurslücken-Risiko: größte Übernacht-Lücke der letzten 2 Jahre im Vergleich zum KO-Abstand
  * Schwankung ungewöhnlich hoch (Perzentil der aktuellen Vola im letzten Jahr)
  * Termine (Quartalszahlen, Zinsentscheide), Angstbarometer VIX, Nachrichtenlage, Hebel
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Risiko:
    score: int
    stufe: str
    ko_wahrscheinlichkeit: float | None = None
    stop_wahrscheinlichkeit: float | None = None
    faktoren: list[str] = field(default_factory=list)

    def als_dict(self) -> dict:
        return asdict(self)


def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def barriere_formel(abstand: float, sigma_tag: float, tage: int, richtung: str) -> float:
    """Wahrscheinlichkeit, dass der Kurs eine Schwelle im Abstand `abstand` (z. B. 0.2 = 20 %)
    innerhalb von `tage` Handelstagen berührt (zufällige Bewegung ohne Trend)."""
    if abstand <= 0:
        return 1.0
    if sigma_tag <= 0 or tage <= 0 or (richtung == "LONG" and abstand >= 1):
        return 0.0
    grenze = math.log(1 - abstand) if richtung == "LONG" else -math.log(1 + abstand)
    return min(1.0, 2 * _phi(grenze / (sigma_tag * math.sqrt(tage))))


def barriere_historisch(ind: pd.DataFrame, abstand: float, tage: int, richtung: str, jahre: int = 5) -> float | None:
    """Anteil der historischen Zeitfenster, in denen die Schwelle berührt worden wäre."""
    if abstand <= 0:
        return 1.0
    df = ind.tail(jahre * 252 + tage)
    if len(df) < 120 + tage:
        return None
    if richtung == "LONG":
        extrem = df["low"][::-1].rolling(tage, min_periods=tage).min()[::-1].shift(-1)
        treffer = extrem / df["close"] - 1 <= -abstand
    else:
        extrem = df["high"][::-1].rolling(tage, min_periods=tage).max()[::-1].shift(-1)
        treffer = extrem / df["close"] - 1 >= abstand
    gueltig = extrem.notna()
    return float(treffer[gueltig].mean()) if gueltig.any() else None


def vorsichtige_vola(ind: pd.DataFrame) -> float:
    """Tägliche Vola: Maximum aus 20-Tage-Vola, schnell reagierender EWMA-Vola und 1-Jahres-Vola."""
    r = np.log(ind["close"]).diff().dropna()
    if len(r) < 30:
        return float(r.std()) if len(r) > 1 else 0.02
    v20 = float(r.tail(20).std())
    ewma = float(np.sqrt((r ** 2).ewm(alpha=0.06, adjust=False).mean().iloc[-1]))
    v1j = float(r.tail(252).std())
    return max(v20, ewma, 0.8 * v1j)


def schlimmste_luecke(ind: pd.DataFrame, richtung: str, tage: int = 504) -> float:
    """Größte Übernacht-Kurslücke gegen die Position (als positive Zahl, 0.08 = 8 %)."""
    df = ind.tail(tage + 1)
    luecken = (df["open"] / df["close"].shift(1) - 1).dropna()
    if luecken.empty:
        return 0.0
    return float(max(0.0, -luecken.min())) if richtung == "LONG" else float(max(0.0, luecken.max()))


def vola_perzentil(ind: pd.DataFrame) -> float | None:
    v = ind["vola_tag"].dropna().tail(252)
    if len(v) < 60:
        return None
    return float((v < v.iloc[-1]).mean())


def bewerte_risiko(
    ind: pd.DataFrame,
    richtung: str | None,
    ko_abstand: float | None,
    stop_abstand: float | None,
    haltetage: int,
    hebel: float,
    zahlen_status: str = "frei",
    zahlen_text: str = "",
    makro_text: str = "",
    vix: float | None = None,
    vix_5t_aenderung: float | None = None,
    news: dict | None = None,
    cfg: dict | None = None,
) -> Risiko:
    news = news or {}
    punkte = 1
    faktoren: list[str] = []

    def plus(n: int, text: str):
        nonlocal punkte
        if n > 0:
            punkte += n
            faktoren.append(f"{text} (+{n} {'Punkt' if n == 1 else 'Punkte'})")

    p_ko = p_stop = None
    sigma = vorsichtige_vola(ind)
    if richtung in ("LONG", "SHORT") and ko_abstand:
        p_ko = max(barriere_formel(ko_abstand, sigma, haltetage, richtung),
                   barriere_historisch(ind, ko_abstand, haltetage, richtung) or 0.0)
        n = 0 if p_ko < 0.01 else 1 if p_ko < 0.03 else 2 if p_ko < 0.07 else 3
        plus(n, f"Knock-out-Wahrscheinlichkeit in {haltetage} Tagen ca. {p_ko:.0%}")
        luecke = schlimmste_luecke(ind, richtung)
        verhaeltnis = luecke / ko_abstand
        if verhaeltnis >= 0.5:
            plus(2 if verhaeltnis >= 0.8 else 1,
                 f"Größte Kurslücke der letzten 2 Jahre {luecke:.0%} – KO-Schwelle {ko_abstand:.0%} entfernt")
    if richtung in ("LONG", "SHORT") and stop_abstand:
        p_stop = max(barriere_formel(stop_abstand, sigma, haltetage, richtung),
                     barriere_historisch(ind, stop_abstand, haltetage, richtung) or 0.0)
    if hebel >= 4:
        plus(1, f"Hoher Hebel ({hebel:.1f}x)")

    vp = vola_perzentil(ind)
    if vp is not None and vp >= 0.8:
        plus(2 if vp >= 0.95 else 1, f"Schwankung höher als an {vp:.0%} der Tage im letzten Jahr")

    if zahlen_status == "sperre":
        plus(3, f"Quartalszahlen unmittelbar bevor{': ' + zahlen_text if zahlen_text else ''}")
    elif zahlen_status == "kuerzen":
        plus(1, f"Quartalszahlen im Haltezeitraum{': ' + zahlen_text if zahlen_text else ''}")
    if makro_text:
        plus(1, f"Wichtiger Wirtschaftstermin: {makro_text}")

    angst = (cfg or {}).get("signal", {}).get("vix_angst", 30)
    if vix is not None:
        if vix >= angst:
            plus(2, f"Panik am Markt (VIX {vix:.0f})")
        elif vix >= angst - 5:
            plus(1, f"Nervöser Markt (VIX {vix:.0f})")
    if vix_5t_aenderung is not None and vix_5t_aenderung >= 0.2:
        plus(1, f"Angst steigt schnell (VIX +{vix_5t_aenderung:.0%} in 5 Tagen)")

    if news.get("kritisch"):
        plus(2, "Kritische Nachricht")
    stimmung = news.get("stimmung", 0.0) or 0.0
    if (richtung == "LONG" and stimmung <= -0.3) or (richtung == "SHORT" and stimmung >= 0.3):
        plus(1, "Nachrichten gegen die Richtung")
    if news.get("ereignis"):
        plus(1, "Termin laut Nachrichten")

    score = int(max(1, min(10, punkte)))
    stufe = "niedrig" if score <= 3 else "mittel" if score <= 6 else "hoch"
    return Risiko(score, stufe, p_ko, p_stop, faktoren)


def klumpenrisiko(renditen: dict[str, pd.Series], richtungen: dict[str, str], grenze: float = 0.7) -> dict[str, tuple[str, float]]:
    """Findet Trades in gleicher Richtung, deren Kurse sehr ähnlich laufen.

    renditen: {symbol: tägliche Renditen}, Reihenfolge = Rangfolge (stärkstes Signal zuerst).
    Rückgabe: {schwächeres_symbol: (stärkeres_symbol, korrelation)}
    """
    ergebnis: dict[str, tuple[str, float]] = {}
    symbole = list(renditen)
    for i, a in enumerate(symbole):
        for b in symbole[i + 1:]:
            if b in ergebnis or richtungen.get(a) != richtungen.get(b):
                continue
            df = pd.concat([renditen[a], renditen[b]], axis=1).dropna().tail(60)
            if len(df) < 30:
                continue
            k = float(df.corr().iloc[0, 1])
            if k >= grenze:
                ergebnis[b] = (a, k)
    return ergebnis
