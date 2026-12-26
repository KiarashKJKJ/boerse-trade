#!/usr/bin/env python3
"""Trump-Effekt: Was hat der Nasdaq 100 nach früheren Beiträgen von Donald Trump gemacht?

    python run_trumpeffekt.py

Läuft auf GitHub jeden Sonntag mit dem Backtest, dauert etwa eine Minute und schreibt data/trumpeffekt.json. Daraus kommt im Trump-Alarm die
Zeile „Nach seinen letzten 20 Beiträgen über … ist der Nasdaq 100 bis US-Börsenschluss …-mal gefallen“ (signal_system/trumpeffekt.py).
"""
from __future__ import annotations

import json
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

# Nur für diese eine Durchsicht: falsch gelesene oder übersehene Beiträge
GENAU = (
    "29.11.25 13:43|08.12.25 14:20|03.01.26 10:21|07.01.26 00:46|09.01.26 20:58|14.01.26 12:39|19.01.26 05:10|20.01.26 06:26|"
    "28.01.26 13:12|21.02.26 16:59|23.02.26 13:03|23.02.26 15:34|28.02.26 22:37|01.03.26 06:25|01.03.26 18:21|03.03.26 20:37|"
    "07.03.26 12:11|08.03.26 23:54|10.03.26 01:30|18.03.26 12:22|19.03.26 03:05|20.03.26 22:13|25.03.26 19:17|26.03.26 11:39|"
    "30.03.26 04:29|31.03.26 13:11|02.04.26 18:37|03.04.26 04:41|04.04.26 16:05|04.04.26 22:37|05.04.26 14:03|07.04.26 14:06|"
    "08.04.26 06:01|08.04.26 13:22|08.04.26 13:30|09.04.26 23:08|10.04.26 00:29|10.04.26 18:28|13.04.26 06:43|16.04.26 17:36|"
    "17.04.26 15:06|17.04.26 16:13|17.04.26 16:40|20.04.26 20:11|21.04.26 22:09|23.04.26 14:45|23.04.26 20:21|25.04.26 18:27|"
    "25.04.26 20:19|29.04.26 10:05|03.05.26 22:35|04.05.26 19:16|06.05.26 00:52|08.05.26 00:34|10.05.26 22:12|12.05.26 22:24|"
    "17.05.26 18:42|24.05.26 16:10|24.05.26 20:16|25.05.26 14:23|25.05.26 23:45|01.06.26 07:02|01.06.26 19:29|01.06.26 19:43|"
    "02.06.26 19:00|08.06.26 11:36|08.06.26 12:34|10.06.26 13:03|10.06.26 13:32|11.06.26 14:22|12.06.26 15:40|16.06.26 01:17|"
    "18.06.26 20:01|20.06.26 21:15|21.06.26 15:30|29.06.26 13:31|08.07.26 23:35|11.07.26 05:18|20.07.26 18:41|22.07.26 14:56|"
    "24.07.26 00:04|03.08.26 17:25|12.08.26 16:31|20.08.26 00:59|24.08.26 14:41|25.08.26 16:30|27.08.26 23:24|29.08.26 00:47|"
    "02.09.26 03:13|14.09.26 17:32|18.09.26 23:18|28.09.26 23:34|06.10.26 05:18|11.10.26 16:16|18.10.26 22:36|08.11.26 21:46|"
    "09.11.26 22:29|12.11.26 13:04|12.11.26 14:07|12.11.26 16:29|22.11.26 18:20|23.11.26 03:54|23.11.26 15:50|03.12.26 14:08|"
    "07.12.26 19:23|08.12.26 12:30|10.12.26 20:12|12.12.26 19:30|").split("|")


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
    print("\nGanze Texte zum Verbessern der Regeln:")
    for zeit, text in sorted(beitraege):
        l, wann = trump.lesen(text, zeit), f"{zeit.astimezone(BERLIN):%d.%m.%y %H:%M}"
        if zeit >= jetzt - NACHLESEN and (l and l.wirkung >= 2 or wann in GENAU):
            print(f"@@ {wann} {json.dumps(text, ensure_ascii=False)}")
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
