"""Backtest der Signal-Logik mit Knock-out-Simulation.

Ablauf pro Handelstag (ohne Blick in die Zukunft):
  * Signal mit Schlusskursen von Tag t berechnen
  * Einstieg zum Eröffnungskurs von Tag t+1
  * Ausstieg bei Stop, Ziel, Knock-out oder nach max_haltedauer_tage
  * Kurslücke über die KO-Schwelle hinweg = Totalverlust
Nicht enthalten: Nachrichten (es gibt keine verlässlichen historischen Daten).
Getestet wird also der Chart-Teil – das Fundament der Signale.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .risk import berechne_position
from .strategy import entscheide, technische_scores


@dataclass
class Trade:
    symbol: str
    richtung: str
    einstieg_datum: pd.Timestamp
    ausstieg_datum: pd.Timestamp
    einstieg: float
    ausstieg: float
    hebel: float
    anteil: float        # Einsatz in % des Kapitals
    rendite_zert: float  # Rendite auf den Einsatz (nach Kosten)
    grund: str           # stop, ziel, knockout, zeit

    @property
    def ergebnis_kapital(self) -> float:
        """Gewinn/Verlust in % des Gesamtkapitals."""
        return self.anteil * self.rendite_zert


def _signal_tabelle(ind: pd.DataFrame, markt: pd.Series, vix: pd.Series | None, cfg: dict) -> pd.DataFrame:
    tech = technische_scores(ind)
    w = cfg["signal"]["gewichte"]
    m = markt.reindex(ind.index).ffill().fillna(0)
    score = w["trend"] * tech["trend"] + w["momentum"] * tech["momentum"] + w["ueberhitzung"] * tech["ueberhitzung"] + w["markt"] * m
    out = tech.copy()
    out["markt"] = m
    out["score"] = score
    out["vix"] = vix.reindex(ind.index).ffill() if vix is not None else np.nan
    return out


def simuliere(
    daten: dict[str, pd.DataFrame],
    maerkte: dict[str, pd.Series],
    vix: pd.Series | None,
    cfg: dict,
    spread: float = 0.004,
    finanzierung_pa: float = 0.07,
) -> list[Trade]:
    """daten: {symbol: Indikator-DataFrame}, maerkte: {symbol: Markt-Score-Serie}."""
    r, k = cfg["risiko"], cfg["konto"]
    kapital = k["kapital_eur"]
    tabellen = {s: _signal_tabelle(ind, maerkte[s], vix, cfg) for s, ind in daten.items()}
    alle_tage = sorted(set().union(*[set(ind.index) for ind in daten.values()]))
    offen: dict[str, dict] = {}
    trades: list[Trade] = []

    for tag in alle_tage:
        # 1) Offene Positionen prüfen
        for sym in list(offen):
            ind = daten[sym]
            if tag not in ind.index or tag < offen[sym]["start"]:
                continue
            p = offen[sym]
            bar = ind.loc[tag]
            vz = 1 if p["richtung"] == "LONG" else -1
            o, h, l, c = bar["open"], bar["high"], bar["low"], bar["close"]
            ausstieg, grund = None, None
            if p["ko"] is not None and (vz * o <= vz * p["ko"]):
                ausstieg, grund = p["ko"], "knockout"
            elif vz * o <= vz * p["stop"]:
                ausstieg, grund = o, "stop"  # Kurslücke über den Stop
            elif p["ko"] is not None and (l <= p["ko"] if vz == 1 else h >= p["ko"]):
                ausstieg, grund = p["ko"], "knockout"
            elif (l <= p["stop"]) if vz == 1 else (h >= p["stop"]):
                ausstieg, grund = p["stop"], "stop"  # vorsichtig: Stop vor Ziel
            elif (h >= p["ziel"]) if vz == 1 else (l <= p["ziel"]):
                ausstieg, grund = p["ziel"], "ziel"
            else:
                p["tage"] += 1
                if p["tage"] >= r["max_haltedauer_tage"]:
                    ausstieg, grund = c, "zeit"
            if ausstieg is None:
                continue
            tage = (tag - p["start"]).days + 1
            if grund == "knockout":
                rendite = -1.0
            else:
                rendite = p["hebel"] * vz * (ausstieg / p["einstieg"] - 1)
                rendite -= spread + (p["hebel"] - 1) * finanzierung_pa * tage / 365
                rendite = max(-1.0, rendite)
            rendite -= 2 * k["gebuehr_pro_order_eur"] / max(p["einsatz"], 1)
            trades.append(Trade(sym, p["richtung"], p["start"], tag, p["einstieg"], ausstieg,
                                p["hebel"], p["einsatz"] / kapital, rendite, grund))
            del offen[sym]

        # 2) Neue Signale (Einstieg am nächsten Handelstag zur Eröffnung)
        kandidaten = []
        for sym, tab in tabellen.items():
            if sym in offen or tag not in tab.index:
                continue
            zeile = tab.loc[tag]
            if np.isnan(zeile["score"]):
                continue
            ind_zeile = daten[sym].loc[tag]
            teil = {"trend": zeile["trend"], "momentum": zeile["momentum"],
                    "ueberhitzung": zeile["ueberhitzung"], "news": 0.0, "markt": zeile["markt"]}
            vix_wert = None if np.isnan(zeile["vix"]) else float(zeile["vix"])
            aktion, konf, _ = entscheide(float(zeile["score"]), teil, ind_zeile, {}, float(zeile["markt"]), vix_wert, cfg)
            if aktion != "ABWARTEN":
                kandidaten.append((konf, sym, aktion))
        frei = k["max_positionen"] - len(offen)
        for konf, sym, aktion in sorted(kandidaten, reverse=True)[:max(0, frei)]:
            ind = daten[sym]
            pos_idx = ind.index.get_loc(tag)
            if pos_idx + 1 >= len(ind):
                continue
            naechster = ind.index[pos_idx + 1]
            einstieg = float(ind["open"].iloc[pos_idx + 1])
            atr = float(ind["atr14"].iloc[pos_idx])
            pos = berechne_position(aktion, einstieg, atr, konf, cfg)
            if pos is None or pos.einsatz_eur <= 0:
                continue
            offen[sym] = {"richtung": aktion, "start": naechster, "einstieg": einstieg, "hebel": pos.hebel,
                          "ko": pos.ko_schwelle, "stop": pos.stop, "ziel": pos.ziel,
                          "einsatz": pos.einsatz_eur, "tage": 0}  # Stop/KO greifen schon am Einstiegstag
    return trades


def kennzahlen(trades: list[Trade], start: pd.Timestamp, ende: pd.Timestamp) -> dict:
    if not trades:
        return {"trades": 0}
    trades = sorted(trades, key=lambda t: t.ausstieg_datum)
    erg = np.array([t.ergebnis_kapital for t in trades])
    kapital = np.cumprod(1 + erg)
    spitze = np.maximum.accumulate(kapital)
    jahre = max((ende - start).days / 365.25, 0.1)
    gewinne, verluste = erg[erg > 0], erg[erg < 0]
    return {
        "trades": len(trades),
        "long": sum(t.richtung == "LONG" for t in trades),
        "short": sum(t.richtung == "SHORT" for t in trades),
        "trefferquote": float((erg > 0).mean()),
        "knockouts": sum(t.grund == "knockout" for t in trades),
        "ziel_erreicht": sum(t.grund == "ziel" for t in trades),
        "stop": sum(t.grund == "stop" for t in trades),
        "zeit": sum(t.grund == "zeit" for t in trades),
        "profit_faktor": float(gewinne.sum() / -verluste.sum()) if len(verluste) else float("inf"),
        "gesamtrendite": float(kapital[-1] - 1),
        "rendite_pa": float(kapital[-1] ** (1 / jahre) - 1),
        "max_drawdown": float((kapital / spitze - 1).min()),
        "jahre": jahre,
        "kurve": pd.Series(kapital, index=[t.ausstieg_datum for t in trades]),
    }
