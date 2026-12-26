#!/usr/bin/env python3
"""Trump-Effekt: Was hat der Nasdaq 100 nach früheren Beiträgen von Donald Trump gemacht?

    python run_trumpeffekt.py

Läuft auf GitHub jeden Sonntag mit dem Backtest, dauert etwa eine Minute und schreibt data/trumpeffekt.json. Daraus kommt im Trump-Alarm die
Zeile „Nach seinen letzten 20 Beiträgen über … ist der Nasdaq 100 bis US-Börsenschluss …-mal gefallen“ (signal_system/trumpeffekt.py).
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone

import requests

from signal_system import konsole_utf8, trump, trumpeffekt
from signal_system.config import lade_config
from signal_system.kurse import lade_alle
from signal_system.live_logik import BERLIN

NACHLESEN = timedelta(days=425)
STICHWORT = re.compile(r"\b(?:tariff\w*|trade (?:deal|agreement|talks|war)|cease ?-?fire|hormuz|iran\w*|tehran|president xi|powell|warsh|fed(?:eral reserve)?|interest rates?|stock ?markets?|nasdaq|semi-?conductors?|chips?|nvidia|"
                       r"export controls?|sanctions?|strikes?|struck|bomb\w*|blockade\w*|troops|taiwan|greenland|venezuela|shutdown|artificial intelligence|a\.?i\.?|apple|google|amazon|microsoft|tesla|elon|oracle|netflix|disney|dimon|"
                       r"pharma\w*|drug prices|credit cards?|digital (?:tax\w*|services?)|press conference|executive order)\b", re.IGNORECASE)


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
            print(f"{zeit.astimezone(BERLIN):%d.%m.%y %H:%M} {'?' if weg is None else '↑' if weg[0] > 0 else '↓'} {_zeile(texte[zeit], zeit)}")
    print(f"\nBeiträge der letzten {NACHLESEN.days} Tage mit einem Stichwort für die Börse:")
    for zeit, text in sorted(beitraege):
        if zeit >= jetzt - NACHLESEN and STICHWORT.search(text):
            print(f"{zeit.astimezone(BERLIN):%d.%m.%y %H:%M} {_zeile(text, zeit)}")
    return 0


def _zeile(text: str, zeit: datetime) -> str:
    """Stufe (3 = Alarm, 2 = nur, wenn der Kurs reagiert), Überschrift, die Stelle, auf die es ankam, und wie der Beitrag anfängt."""
    l, anfang = trump.lesen(text, zeit), " ".join(text.split())
    if l is None:
        return f"– | {next((s for s in trump.saetze(text) if STICHWORT.search(s)), anfang)[:300]} | {len(anfang)}: {anfang[:90]}"
    return f"{l.wirkung}{' ' + '+'.join(l.aktien) if l.nur_aktie else ''} {l.titel} | {' '.join(l.satz.split())} | {len(anfang)}: {anfang[:90]}"


if __name__ == "__main__":
    konsole_utf8()
    sys.exit(main())
