"""Einfache Stimmungsanalyse für Finanz-Schlagzeilen (Deutsch + Englisch).

Das ist der Fallback ohne KI: grob, aber transparent. Für bessere Ergebnisse
die Claude-Analyse aktivieren (siehe claude_news.py).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

# Gewichtete Begriffe (Teilwort-Treffer, Kleinschreibung)
POSITIV = {
    # Deutsch
    "hebt prognose": 2, "prognose angehoben": 2, "erhöht prognose": 2, "übertrifft": 2,
    "über erwartungen": 2, "rekordgewinn": 2, "gewinnsprung": 2, "kursziel erhöht": 1.5,
    "hebt kursziel": 1.5, "kaufempfehlung": 1.5, "hochgestuft": 1.5, "aufstufung": 1.5,
    "aktienrückkauf": 1, "rückkaufprogramm": 1, "großauftrag": 1.5, "rekord": 1,
    "steigt": 0.5, "springt": 1, "legt zu": 0.5, "erholt": 0.5, "kursfeuerwerk": 1.5,
    "dividendenerhöhung": 1, "übernahmeangebot": 1, "zulassung": 1, "durchbruch": 1,
    # Englisch
    "beats": 2, "tops estimates": 2, "raises guidance": 2, "raises outlook": 2,
    "raises forecast": 2, "record profit": 2, "record revenue": 1.5, "upgrade": 1.5,
    "upgraded": 1.5, "price target raised": 1.5, "raises price target": 1.5, "outperform": 1,
    "buyback": 1, "surges": 1.5, "soars": 1.5, "jumps": 1, "rallies": 1, "gains": 0.5,
    "rises": 0.5, "strong demand": 1, "approval": 1, "wins contract": 1.5, "breakthrough": 1,
    "surge": 1.5, "soar": 1.5, "jump": 1, "rally": 1, "climb": 0.5, "record high": 1,
    "pares losses": 1.5, "trims losses": 1.5, "cuts losses": 1.5, "erases losses": 2, "recoups losses": 2, "verluste ein": 1.5, "verluste auf": 2,
}
NEGATIV = {
    # Deutsch
    "gewinnwarnung": 3, "senkt prognose": 2, "prognose gesenkt": 2, "kappt prognose": 2,
    "verfehlt": 2, "unter erwartungen": 2, "kursziel gesenkt": 1.5, "senkt kursziel": 1.5,
    "abgestuft": 1.5, "abstufung": 1.5, "verkaufsempfehlung": 1.5, "ermittlungen": 2,
    "razzia": 2.5, "klage": 1, "strafe": 1, "rückruf": 1.5, "insolvenz": 3, "betrug": 3,
    "bilanzskandal": 3, "stellenabbau": 1, "kurssturz": 2, "bricht ein": 2, "einbruch": 1.5,
    "fällt": 0.5, "sinkt": 0.5, "verliert": 0.5, "rutscht": 1, "absturz": 2, "verlust": 1,
    "zölle": 0.5, "streik": 1, "kapitalerhöhung": 1, "pares gains": 1.5, "trims gains": 1.5, "erases gains": 2, "gives up gains": 2,
    # Englisch
    "profit warning": 3, "cuts guidance": 2, "lowers guidance": 2, "cuts forecast": 2,
    "misses": 2, "below estimates": 2, "downgrade": 1.5, "downgraded": 1.5,
    "price target cut": 1.5, "cuts price target": 1.5, "underperform": 1,
    "investigation": 2, "probe": 1.5, "lawsuit": 1, "sued": 1, "fine": 0.5, "recall": 1.5,
    "bankruptcy": 3, "fraud": 3, "layoffs": 1, "plunges": 2, "plummets": 2, "tumbles": 1.5,
    "slumps": 1.5, "sinks": 1, "falls": 0.5, "drops": 0.5, "loss": 0.5, "tariffs": 0.5,
    "strike": 0.5, "sec charges": 3, "short seller": 2, "dilution": 1,
    "stumble": 1, "falter": 1, "slide": 1, "sink": 1, "tumble": 1.5, "plunge": 2, "plummet": 2, "slump": 1.5, "slip": 0.5, "retreat": 0.5,
}
# Diese Begriffe gelten als kritisch: kein Long-Trade, Alarm im News-Wächter
KRITISCH = [
    "gewinnwarnung", "profit warning", "insolvenz", "bankruptcy", "betrug", "fraud",
    "bilanzskandal", "razzia", "sec charges", "short seller", "accounting irregularit",
]
# Termine mit Kurssprung-Gefahr (Knock-out-Risiko über Nacht), nur BEVORSTEHENDE – "earnings beat" ist schon vorbei
EREIGNIS_ZAHLEN = [  # Quartalszahlen: Das genaue Datum weiß der Termin-Kalender, dies ist nur der Ersatz ohne ihn
    "vor den zahlen", "vor quartalszahlen", "vor der bilanz", "zahlen am", "legt am", "legt zahlen vor",
    "to report", "results due", "earnings preview", "ahead of earnings", "earnings next week", "reports on",
]
EREIGNIS = ["kapitalmarkttag", "hauptversammlung am", "urteil erwartet", "investor day", "fda decision", "verdict expected"]
NEGATIONEN = ["nicht ", "kein ", "keine ", "no ", "not ", "without ", "ohne "]


@dataclass
class Bewertung:
    stimmung: float   # -1 (sehr negativ) bis +1 (sehr positiv)
    kritisch: bool
    ereignis: bool
    nur_zahlen: bool = False  # das Ereignis sind (nur) Quartalszahlen


# Längste Begriffe zuerst, damit "raises price target" nicht zusätzlich als "raises" zählt
_BEGRIFFE = sorted(
    [(w, g) for w, g in POSITIV.items()] + [(w, -g) for w, g in NEGATIV.items()],
    key=lambda x: len(x[0]), reverse=True,
)
_WORTANFANG = r"(?<![a-z0-9äöüß])"
# „strikes a deal“ ist kein Streik, „fine-tunes“ keine Strafe
_HARMLOS = re.compile(r"\b(?:strikes?|striking)\b(?=.{0,60}\b(?:deal|agreement|partnership|pact|accord)\b)|\bfine-?tun\w*|\bfinest\b")


def bewerte_titel(titel: str) -> Bewertung:
    t = " " + titel.lower() + " "
    rest = _HARMLOS.sub(lambda m: " " * len(m[0]), t)  # Bereits gezählte Stellen werden ausgeblendet
    pos = neg = 0.0
    for wort, gewicht in _BEGRIFFE:
        for m in list(re.finditer(_WORTANFANG + re.escape(wort), rest)):
            davor = t[max(0, m.start() - 12): m.start()]
            umkehr = any(n in davor for n in NEGATIONEN)
            beitrag = -gewicht if umkehr else gewicht
            if beitrag > 0:
                pos += beitrag
            else:
                neg -= beitrag
            rest = rest[: m.start()] + " " * (m.end() - m.start()) + rest[m.end():]
    roh = pos - neg
    stimmung = math.tanh(roh / 2.0)
    kritisch = any(k in t for k in KRITISCH)
    termin, zahlen = any(k in t for k in EREIGNIS), any(k in t for k in EREIGNIS_ZAHLEN)
    return Bewertung(round(stimmung, 3), kritisch, termin or zahlen, zahlen and not termin)
