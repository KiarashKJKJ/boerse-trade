#!/usr/bin/env python3
"""Backtest: Wie hätte die Signal-Logik in den letzten Jahren abgeschnitten?

    python run_backtest.py               # 10 Jahre, ganze Watchlist
    python run_backtest.py --zeitraum 5y
    python run_backtest.py --nur SAP.DE NVDA

BITTE ZUERST AUSFÜHREN, bevor du echtes Geld nach den Signalen einsetzt.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

import numpy as np
import pandas as pd

from signal_system.backtest import kennzahlen, simuliere
from signal_system import konsole_utf8
from signal_system.config import lade_config, ordner
from signal_system.data import KeineDaten, lade_kurse
from signal_system.indicators import berechne_alle
from signal_system.strategy import markt_scores


def pct(x: float) -> str:
    return f"{x:+.1%}".replace(".", ",")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Backtest der Signal-Logik")
    ap.add_argument("--config", default=None)
    ap.add_argument("--zeitraum", default="10y", help="z. B. 5y, 10y, max")
    ap.add_argument("--nur", nargs="*")
    ap.add_argument("--spread", type=float, default=0.004, help="Spread-Kosten je Trade (0.004 = 0,4 %)")
    args = ap.parse_args(argv)

    konsole_utf8()
    cfg = lade_config(args.config)
    watch = [a for a in cfg["watchlist"] if not args.nur or a["symbol"] in args.nur]

    print("Lade Kursdaten …")
    try:
        vix = lade_kurse(cfg["markt"]["vix"], args.zeitraum)["close"]
    except KeineDaten:
        vix = None
        print("  VIX nicht verfügbar – Marktfilter ohne VIX.")
    markt_region = {}
    for region, sym in cfg["markt"]["indizes"].items():
        try:
            ind = berechne_alle(lade_kurse(sym, args.zeitraum))
            # VIX schließt nach Xetra-Schluss -> für Europa erst am Folgetag bekannt
            v = vix.shift(1) if (vix is not None and region != "US") else vix
            markt_region[region] = markt_scores(ind, v, cfg)
        except KeineDaten:
            markt_region[region] = None

    daten, maerkte, buy_hold = {}, {}, []
    for a in watch:
        try:
            ind = berechne_alle(lade_kurse(a["symbol"], args.zeitraum))
        except KeineDaten as e:
            print(f"  {a['name']}: übersprungen ({e})")
            continue
        daten[a["symbol"]] = ind
        m = markt_region.get(a.get("region", "US"))
        maerkte[a["symbol"]] = m if m is not None else pd.Series(0.0, index=ind.index)
        # Vergleich: Aktie einfach halten (ab dem Zeitpunkt, ab dem Signale möglich sind)
        start = ind["sma200"].first_valid_index()
        if start is not None:
            c = ind["close"].loc[start:]
            buy_hold.append(c / c.iloc[0])

    if not daten:
        print("Keine Kursdaten – Backtest nicht möglich.")
        return 1

    print(f"Simuliere {len(daten)} Aktien …")
    trades = simuliere(daten, maerkte, vix, cfg, spread=args.spread)
    start = min(ind["sma200"].first_valid_index() for ind in daten.values())
    ende = max(ind.index[-1] for ind in daten.values())
    k = kennzahlen(trades, start, ende)

    bh = pd.concat(buy_hold, axis=1).ffill().mean(axis=1)
    bh_jahre = max((bh.index[-1] - bh.index[0]).days / 365.25, 0.1)
    bh_pa = bh.iloc[-1] ** (1 / bh_jahre) - 1
    bh_dd = (bh / bh.cummax() - 1).min()

    print("\n================ ERGEBNIS ================")
    print(f"Zeitraum:            {start:%d.%m.%Y} – {ende:%d.%m.%Y} ({k.get('jahre', 0):.1f} Jahre)")
    if k["trades"] == 0:
        print("Keine Trades ausgelöst.")
        return 0
    print(f"Trades:              {k['trades']} (Long {k['long']}, Short {k['short']})")
    print(f"Trefferquote:        {k['trefferquote']:.0%}")
    print(f"Ausgang:             Ziel {k['ziel_erreicht']}, Stop {k['stop']}, Zeit {k['zeit']}, KNOCK-OUT {k['knockouts']}")
    print(f"Profit-Faktor:       {k['profit_faktor']:.2f}".replace(".", ",") + f"   (über 1,3 = brauchbar, unter 1 = Verlust)")
    print(f"Rendite gesamt:      {pct(k['gesamtrendite'])}")
    print(f"Rendite pro Jahr:    {pct(k['rendite_pa'])}")
    print(f"Max. Rückgang:       {pct(k['max_drawdown'])}")
    print("------------------------------------------")
    print(f"Vergleich Kaufen & Halten (gleichgewichtet): {pct(bh_pa)} pro Jahr, max. Rückgang {pct(bh_dd)}")
    print("==========================================")
    if k["rendite_pa"] <= bh_pa:
        print("⚠️  Die Strategie war schlechter als einfaches Kaufen & Halten.")
    if k["profit_faktor"] < 1:
        print("⚠️  Profit-Faktor unter 1: Die Logik hätte unterm Strich Geld verloren.")
    print("Hinweis: Vergangene Ergebnisse sagen nichts Sicheres über die Zukunft. News sind im Backtest nicht enthalten.")

    # Kennzahlen je Aktie: erscheinen im Tagesbericht ("Backtest 10 J.: 23 Trades, 52 % Treffer …")
    stats = {}
    for sym in daten:
        eigene = [t for t in trades if t.symbol == sym]
        if not eigene:
            continue
        erg = np.array([t.ergebnis_kapital for t in eigene])
        gewinn, verlust = float(erg[erg > 0].sum()), float(-erg[erg < 0].sum())
        stats[sym] = {
            "trades": len(eigene),
            "trefferquote": round(float((erg > 0).mean()), 3),
            "profit_faktor": round(gewinn / verlust, 2) if verlust > 0 else None,
            "knockouts": sum(t.grund == "knockout" for t in eigene),
            "zeitraum": args.zeitraum.replace("y", " J."),
        }
    (ordner("data") / "backtest_stats.json").write_text(
        json.dumps({"stand": datetime.now().isoformat(timespec="minutes"), "aktien": stats}, indent=1), encoding="utf-8")
    namen = {a["symbol"]: a["name"] for a in watch}
    print("\nJe Aktie (Profit-Faktor, höher = besser):")
    for sym, st in sorted(stats.items(), key=lambda x: -(x[1]["profit_faktor"] or 99)):
        pf = f"{st['profit_faktor']:.2f}".replace(".", ",") if st["profit_faktor"] is not None else "nur Gewinner"
        print(f"  {namen.get(sym, sym):<18} {st['trades']:>4} Trades  {st['trefferquote']:>4.0%} Treffer  PF {pf}"
              + (f"  ⚠️ {st['knockouts']} Knock-out(s)" if st["knockouts"] else ""))

    aus = ordner("ausgabe")
    pd.DataFrame([{**t.__dict__, "ergebnis_kapital": t.ergebnis_kapital} for t in trades]).to_csv(
        aus / "backtest_trades.csv", index=False)
    k["kurve"].to_csv(aus / "backtest_kapitalkurve.csv", header=["kapital"])
    print(f"\nEinzelne Trades: {aus / 'backtest_trades.csv'}")
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
