#!/usr/bin/env python3
"""Täglicher Lauf: Kurse, News, Termine und KI-Recherche -> Signale und Bericht.

    python run_daily.py                 # normaler Lauf
    python run_daily.py --ohne-news     # nur Chartanalyse (schneller, ohne KI)
    python run_daily.py --ohne-ki       # mit News (Wortliste), aber ohne Claude
    python run_daily.py --nur SAP.DE NVDA

Tipp: live.py erstellt diesen Bericht jeden Morgen automatisch.
"""
from __future__ import annotations

import argparse
import sys

from signal_system import konsole_utf8
from signal_system.config import lade_config
from signal_system.tageslauf import fuehre_tageslauf


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Tägliche Long/Short-Signale")
    ap.add_argument("--config", default=None)
    ap.add_argument("--ohne-news", action="store_true", help="Nur Chartanalyse (ohne News und KI)")
    ap.add_argument("--ohne-ki", action="store_true", help="Ohne Claude (spart Kosten)")
    ap.add_argument("--kein-telegram", action="store_true")
    ap.add_argument("--nur", nargs="*", help="Nur diese Symbole bewerten")
    args = ap.parse_args(argv)

    konsole_utf8()
    cfg = lade_config(args.config)
    erg = fuehre_tageslauf(cfg, ohne_news=args.ohne_news, ohne_ki=args.ohne_ki, nur=args.nur,
                           telegram=not args.kein_telegram)
    if erg is None:
        return 1

    print("\nMarkt: " + " · ".join(erg.markt_info))
    print(f"\n{'Aktie':<18}{'Aktion':<10}{'Score':>7}{'Risiko':>8}{'Hebel':>7}  {'KO-Schwelle':>12}  {'Stop':>10}  {'Einsatz':>8}")
    for s in erg.signale:
        p = s.position
        risiko = f"{s.risiko_score}/10" if s.risiko_score else "–"
        if p:
            ko = f"{p.ko_schwelle:.2f}" if p.ko_schwelle else "–"
            print(f"{s.name:<18}{s.aktion:<10}{s.score:>+7.2f}{risiko:>8}{p.hebel:>6.1f}x  {ko:>12}  {p.stop:>10.2f}  {p.einsatz_eur:>7.0f}€")
        else:
            print(f"{s.name:<18}{s.aktion:<10}{s.score:>+7.2f}{risiko:>8}")
    if erg.termine:
        print("\nTermine (7 Tage):")
        namen = {a["symbol"]: a["name"] for a in cfg["watchlist"]}
        for t in erg.termine:
            print(f"  {t.kurz(namen)}")
    for h in erg.hinweise:
        print(f"Hinweis: {h}")
    print(f"\nBericht: {erg.pfade['html']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
