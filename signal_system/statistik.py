"""Statistik je Aktie aus alten Kursen, einmal in der Woche gerechnet (run_statistik.py), für drei Seiten der App:

  Nach so einem Start     Die Aktie eröffnet 3 % tiefer als gestern: Was kam nach den 50 ähnlichsten Starts bis zum Abend? (Tageskurse, zehn Jahre)
  Börsen-Uhr              In welcher halben Stunde läuft sie normalerweise wie weit? (5-Minuten-Kerzen, 60 Tage)
  Warum bewegt sie sich?  Wie stark macht sie sonst mit, was der Markt und die Aktien ihrer Gruppe tun? (Tageskurse, ein Jahr)

Gezählt wird nur, was war. Ob es beim nächsten Mal wieder so kommt, weiß niemand, und das sagt die App auch dazu.
"""
from __future__ import annotations

import json
from datetime import date, datetime

import numpy as np
import pandas as pd

from .config import ordner
from .kurse import nur_regulaer

# So weit über oder unter dem Vortag, in Prozent. Die App nimmt die Stufe, die am nächsten liegt. 0 = praktisch kein Sprung
STUFEN = (0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 8, 10)
AEHNLICH = 1.5                # ein Start zählt noch als ähnlich, wenn der Sprung höchstens anderthalbmal so groß oder klein war
OHNE_SPRUNG = 0.25            # Prozent: bis dahin ist es ein Start ohne Sprung
FAELLE, MINDESTENS = 50, 10   # so viele der ähnlichsten Starts zählen, und bei weniger gibt es keine Aussage
HEBEL = (30, 50, 75, 100, 150)  # bei welchem Hebel wäre ein Schein, gekauft zur Eröffnung, bis zum Abend wertlos gewesen?
AB, HALBE = 4, 24             # die Uhr beginnt um 4 Uhr New Yorker Zeit (10 Uhr bei uns) und hat 24 halbe Stunden: genau einmal rundherum
BOERSE = 11                   # in dieser halben Stunde öffnet die US-Börse (bei uns 15:30 Uhr)


def _tage(df: pd.DataFrame, heute: date) -> pd.DataFrame:
    """Je Handelstag: Sprung zur Eröffnung, danach bis zum Schluss, bis zum tiefsten und bis zum höchsten Kurs, alles in Prozent. Ohne heute, der Tag läuft noch."""
    d = df[(df[["open", "high", "low", "close"]] > 0).all(axis=1)]
    vortag = d["close"].shift(1)
    t = pd.DataFrame({"sprung": d["open"] / vortag - 1, "ende": d["close"] / d["open"] - 1, "tief": d[["low", "open", "close"]].min(axis=1) / d["open"] - 1,
                      "hoch": d[["high", "open", "close"]].max(axis=1) / d["open"] - 1}) * 100
    # Den Schluss von gestern an dem Tag wieder erreicht?
    t["zurueck"] = np.where(t["sprung"] < 0, d["high"] >= vortag, d["low"] <= vortag)
    return t[pd.Index(d.index.date) < heute].dropna()


def aehnliche(tage: pd.DataFrame, sprung: float) -> pd.DataFrame:
    """Die Starts, die diesem am ähnlichsten waren, höchstens FAELLE."""
    if not sprung:
        t = tage[tage["sprung"].abs() <= OHNE_SPRUNG]
    else:
        weite = tage["sprung"] * np.sign(sprung)
        t = tage[(weite >= abs(sprung) / AEHNLICH) & (weite <= abs(sprung) * AEHNLICH)]
    return t.loc[(t["sprung"] - sprung).abs().sort_values(kind="stable").index[:FAELLE]]


def zaehlen(t: pd.DataFrame) -> list | None:
    """[Fälle, davon am Abend höher als zur Eröffnung, davon wieder beim Schluss von gestern, kleinster und größter Sprung, so tief und so hoch stand
    sie am Abend meistens (jedes fünfte Mal tiefer, jedes fünfte Mal höher), wertlose Long-Scheine je Hebel, wertlose Short-Scheine je Hebel].
    Kurse in Hundertstel Prozent. None: zu selten."""
    if len(t) < MINDESTENS:
        return None

    def hundertstel(x: float) -> int:
        return round(float(x) * 100)
    return [len(t), int((t["ende"] > 0).sum()), int(t["zurueck"].sum()), hundertstel(t["sprung"].min()), hundertstel(t["sprung"].max()),
            hundertstel(t["ende"].quantile(0.2)), hundertstel(t["ende"].quantile(0.8)),
            [int((t["tief"] <= -100 / h).sum()) for h in HEBEL], [int((t["hoch"] >= 100 / h).sum()) for h in HEBEL]]


def starts(df: pd.DataFrame, heute: date) -> dict:
    """Für alle Stufen, dazu „a“: alle Tage zusammen, zum Vergleich."""
    tage = _tage(df, heute)
    return {"u": [zaehlen(aehnliche(tage, -s)) for s in STUFEN], "n": zaehlen(aehnliche(tage, 0)), "o": [zaehlen(aehnliche(tage, s)) for s in STUFEN], "a": zaehlen(tage)}


def uhr(df: pd.DataFrame, symbol: str, heute: date) -> list[list[int]] | None:
    """Je halbe Stunde: So weit lief der Kurs von seinem Anfang weg, rauf oder runter. [an einem normalen Tag, an einem von zehn Tagen mehr als das],
    in Hundertstel Prozent. Vor und nach der Börse zählen nur die Schlusskurse der Kerzen: Dort stehen einzelne unsinnige Hochs und Tiefs.
    [0, 0]: Vor der Börse wird manche Aktie kaum gehandelt, zum Beispiel Disney oder JPMorgan. None: Die Zahlen reichen nicht einmal für den Handelstag."""
    d = df[pd.Index(df.index.date) < heute]
    if d.empty:
        return None
    handel = d.index.isin(nur_regulaer(d, symbol).index)
    hoch, tief = np.where(handel, d["high"], d[["open", "close"]].max(axis=1)), np.where(handel, d["low"], d[["open", "close"]].min(axis=1))
    nummer = (d.index.hour * 60 + d.index.minute - AB * 60) // 30
    t = pd.DataFrame({"tag": d.index.date, "nr": nummer, "auf": d["open"].to_numpy(), "hoch": hoch, "tief": tief})
    t = t[(t["nr"] >= 0) & (t["nr"] < HALBE)].groupby(["nr", "tag"]).agg(auf=("auf", "first"), hoch=("hoch", "max"), tief=("tief", "min"), n=("auf", "size"))
    # Fehlen in einer halben Stunde die meisten Kerzen, sagt sie nichts (an halben Handelstagen ist nachmittags zu)
    weit = np.maximum(t["hoch"] / t["auf"] - 1, 1 - t["tief"] / t["auf"])[t["n"] >= 4] * 10_000
    je = {nr: x for nr, x in weit.groupby(level="nr") if len(x) >= MINDESTENS}
    if not je.keys() >= set(range(BOERSE, HALBE)):
        return None
    return [[round(float(je[nr].median())), round(float(je[nr].quantile(0.9)))] if nr in je else [0, 0] for nr in range(HALBE)]


def _folgt(eigen: pd.Series, fremd: pd.Series) -> float:
    """Steigt der andere um 1 %, steigt diese im Schnitt um so viel Prozent."""
    d = pd.concat([eigen, fremd], axis=1).dropna()
    streuung = float(d.iloc[:, 1].var())
    return round(float(d.iloc[:, 0].cov(d.iloc[:, 1])) / streuung, 2) if len(d) >= 60 and streuung > 0 else 1.0


def gruppen(cfg: dict) -> dict[str, tuple[str, list[str]]]:
    """Je Aktie: (Name ihrer Gruppe, die übrigen darin). Steht sie in mehreren, zählt die erste."""
    ergebnis: dict[str, tuple[str, list[str]]] = {}
    for name, mitglieder in (cfg.get("gruppen") or {}).items():
        for s in mitglieder:
            ergebnis.setdefault(s, (name, [x for x in mitglieder if x != s]))
    return ergebnis


def zusammenhang(kurse: dict[str, pd.DataFrame], cfg: dict, heute: date, tage: int = 250) -> dict[str, dict]:
    """Je Aktie: b womit sie verglichen wird und wie stark sie da mitgeht, g dasselbe für ihre Gruppe, s ihre übliche Tagesbewegung in Prozent."""
    wege = pd.DataFrame({s: d["close"][pd.Index(d.index.date) < heute] for s, d in kurse.items()}).pct_change(fill_method=None).iloc[-tage:]
    zugehoerig, ergebnis = gruppen(cfg), {}
    for a in cfg["watchlist"]:
        s, markt = a["symbol"], a.get("markt", "QQQ")
        if s not in wege or markt not in wege or wege[s].count() < 60:
            continue
        ergebnis[s] = {"b": [markt, _folgt(wege[s], wege[markt])], "s": round(float(wege[s].std()) * 100, 2)}
        if andere := [x for x in zugehoerig.get(s, ("", []))[1] if x in wege]:
            ergebnis[s]["g"] = _folgt(wege[s], wege[andere].mean(axis=1))
    return ergebnis


def rechne(taeglich: dict[str, pd.DataFrame], fuenfer: dict[str, pd.DataFrame], cfg: dict, jetzt: datetime) -> dict:
    """Alles zusammen, so wie es in data/statistik.json steht und in die App geht."""
    heute, zusammen = jetzt.date(), zusammenhang(taeglich, cfg, jetzt.date())
    aktien = {}
    for a in cfg["watchlist"]:
        s = a["symbol"]
        if s in taeglich and (st := starts(taeglich[s], heute))["a"]:
            aktien[s] = {"st": st, "seit": f"{taeglich[s].index[0].date()}", "uh": uhr(fuenfer[s], s, heute) if s in fuenfer else None, **zusammen.get(s, {})}
    letzter = max((d.index[pd.Index(d.index.date) < heute][-1].date() for s, d in taeglich.items() if s in aktien), default=heute)
    return {"t": int(jetzt.timestamp()), "bis": letzter.isoformat(), "stufen": list(STUFEN), "hebel": list(HEBEL), "aktien": aktien,
            "gruppen": [[name, list(x)] for name, x in (cfg.get("gruppen") or {}).items()]}


# ---------------------------------------------------------------- Aufheben
def _datei():
    return ordner("data") / "statistik.json"


def merke(d: dict) -> None:
    """Fehlt diesmal eine Aktie oder ihre Uhr, weil Yahoo gerade nicht antwortet, gilt für sie die Rechnung der letzten Woche weiter."""
    alt = (gespeichert() or {}).get("aktien", {})
    for s, x in alt.items():
        if s not in d["aktien"]:
            d["aktien"][s] = x
        elif not d["aktien"][s].get("uh"):
            d["aktien"][s]["uh"] = x.get("uh")
    _datei().write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def gespeichert() -> dict | None:
    """Die letzte Rechnung, None = es gibt noch keine."""
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
        return d if d.get("aktien") and d.get("stufen") == list(STUFEN) and d.get("hebel") == list(HEBEL) else None
    except (OSError, ValueError, AttributeError):
        return None
