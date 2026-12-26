#!/usr/bin/env python3
"""Trump-Effekt: Was hat der Nasdaq 100 nach früheren Beiträgen von Donald Trump gemacht?

    python run_trumpeffekt.py

Läuft auf GitHub jeden Sonntag mit dem Backtest, dauert etwa eine Minute und schreibt data/trumpeffekt.json. Daraus kommt im Trump-Alarm die
Zeile „Nach seinen letzten 20 Beiträgen über … ist der Nasdaq 100 bis US-Börsenschluss …-mal gefallen“ (signal_system/trumpeffekt.py).
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone

import requests

from signal_system import konsole_utf8, trump, trumpeffekt
from signal_system.config import lade_config
from signal_system.kurse import lade_alle
from signal_system.live_logik import BERLIN


def main() -> int:
    jetzt = datetime.now(timezone.utc)
    kerzen = lade_alle([trumpeffekt.FUTURE], "60m", "730d").get(trumpeffekt.FUTURE)
    if kerzen is None or len(kerzen) < 3000:
        print(f"Trump-Effekt: zu wenige Kurse ({0 if kerzen is None else len(kerzen)} Stunden), es bleibt bei der letzten Rechnung")
        return 1
    try:
        beitraege = trumpeffekt.hole(lade_config(), max(kerzen.index[0].to_pydatetime(), jetzt - trumpeffekt.ZURUECK))
    except (requests.RequestException, ValueError, KeyError) as f:
        print(f"Trump-Effekt: keine Beiträge zu bekommen ({type(f).__name__}), es bleibt bei der letzten Rechnung")
        return 1
    d = trumpeffekt.rechne(beitraege, kerzen)
    trumpeffekt.merke(d, jetzt)
    print(f"Trump-Effekt: {len(kerzen)} Stundenkurse seit {kerzen.index[0]:%d.%m.%Y}, bis zum nächsten US-Schluss fällt der Nasdaq sonst in {d['faellt']:.0%} der Fälle")
    print(f"{'Beiträge über':<36}{'Fälle':>6}{'traf ein':>9}{'nach 1 Std.':>12}{'im Schnitt':>11}   die letzten {trumpeffekt.ANZAHL}")
    for k, t in sorted(d["themen"].items(), key=lambda x: -x[1]["alle"]):
        name, richtung, _ = trumpeffekt.THEMEN[k]
        print(f"{name:<36}{t['alle']:>6}{t['alle_mal']:>9}{t['spaeter_mal']:>12}{t['schnitt']:>+10.2f}%   {t['mal']} von {t['n']} {'gefallen' if richtung < 0 else 'gestiegen'}, "
              f"normal {t['normal']}{', auffällig' if t['klar'] else ''}{', nach einer Stunde vorbei' if t['gleich'] else ''}")
    # Zum Nachlesen: jeder Beitrag, der mitzählt, mit der Überschrift, die der Alarm daraus macht. So fällt auf, wenn eine Regel danebenliegt
    texte, v = dict(beitraege), trumpeffekt.Verlauf(kerzen)
    for k, zeiten in trumpeffekt.faelle(beitraege).items():
        print(f"\nBeiträge über {trumpeffekt.THEMEN[k][0]}:")
        for zeit in zeiten:
            weg = v.ausgang(zeit)
            print(f"{zeit.astimezone(BERLIN):%d.%m.%y %H:%M} {'?' if weg is None else '↑' if weg[0] > 0 else '↓'} {trump.lesen(texte[zeit], zeit).titel} | {' '.join(texte[zeit].split())[:260]}")
    return 0


if __name__ == "__main__":
    konsole_utf8()
    sys.exit(main())
