"""Liest Quartalszahlen in der Kurzform der schnellen Quellen: „Nvidia Q3 revenue $57.01B, est. $55.19B“.

Diese Zeilen kommen Sekunden nach der Veröffentlichung, lange vor dem ersten Artikel. Verglichen wird immer mit der
Erwartung der Analysten. Zeilen ohne Erwartung („vs 462,890 last year“) zählen nicht: Ob das gut oder schlecht ist,
steht nicht da.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .kalender import zahl_deutsch

KLASSE = "Neue Zahlen"


@dataclass(frozen=True)
class Zahl:
    name: str              # „Umsatz Rechenzentren Q3“ – dieselbe Zahl aus einer zweiten Quelle heißt genauso
    text: str              # „Umsatz Rechenzentren Q3: 51,2 Mrd. $, erwartet 49,34 Mrd. $ → besser als erwartet“
    wirkung: int           # +1 gut, −1 schlecht, 0 offen oder wie erwartet
    ausblick: bool = False


_BETRAG = r"[-−]?(?:(?:NT|HK|US)?[$€£])?\s?[-−]?\d[\d,]*(?:\.\d+)?(?:\s?(?:%|[KMBT]\b|bn\b|mln\b|thousand\b|million\b|billion\b|trillion\b|cents?\b|c\b))?(?:\s?dollars?\b)?"
_SCHAETZUNG = r"(?:est(?:imate[sd]?|s)?|exp(?:ected|ectations?)?|consensus|fcst|forecast|street|view)\b\.?"
_WER = r"(?:factset|lseg|refinitiv|bloomberg|analysts?|street|consensus)"
_ZUSATZ = rf"(?:\s?(?:,?\s?\(?(?:plus or minus|\+/-|±)\s?{_BETRAG}(?:\s?(?:basis points|bps))?\)?|,?\s?[-+−]?[\d.]+ ?%\s?(?:y/y|yoy|q/q)|y/y|yoy|/shr|per share|a share))*"
_PAAR = re.compile(
    rf"(?P<ist>{_BETRAG})(?:\s?(?:-|–|to|and)\s?(?P<bis>{_BETRAG}))?{_ZUSATZ}\s?[,;(/]?\s?"            # 57.01B oder 9.5B-10.1B
    rf"(?:(?:vs\.?|versus|against|compared (?:with|to))\s(?:the\s)?(?:{_WER}\s)*(?:(?P<vor>{_SCHAETZUNG}):?\s(?:of\s)?)?|"
    rf"(?:{_WER}\s)*(?P<vor2>{_SCHAETZUNG}):?\s(?:of\s)?(?:about\s)?)"
    rf"(?P<soll>{_BETRAG})(?:\s?(?:-|–|to)\s?{_BETRAG})?(?:\s(?:a|per) share)?(?:\s(?P<nach>(?:{_WER}\s)?{_SCHAETZUNG}))?", re.IGNORECASE)

_WERTE = (  # (Muster, deutscher Name, +1 = mehr ist besser, −1 = weniger ist besser, 0 = offen)
    (r"\bloss(?:es)? (?:per|a) share", "Verlust je Aktie", -1),
    (r"\beps\b|(?:profit|earnings) (?:per|a) share", "Gewinn je Aktie", 1),
    (r"(?:gross |operating )?margins?\b", "Gewinnspanne", 1),
    (r"free cash ?flow|\bfcf\b", "Freier Geldfluss", 1),
    (r"operating (?:income|profit)|\bop\.? income|\bebit(?:da)?\b", "Betriebsgewinn", 1),
    (r"net income|net profit|\bprofit\b|\bearnings\b", "Gewinn", 1),
    (r"\brev(?:enues?|s)?\b\.?|\bsales\b", "Umsatz", 1),
    (r"\bdeliver(?:y|ies)\b|\bshipments?\b", "Auslieferungen", 1), (r"\bproduction\b", "Produktion", 1),
    (r"net add(?:s|itions)\b|subscribers? add(?:s|itions|ed)\b", "Neue Abonnenten", 1), (r"\bsubscribers?\b|\bsubs\b", "Abonnenten", 1),
    (r"daily active(?: \w+)?|\bdaus?\b|\bdap\b|monthly active(?: \w+)?|\bmaus?\b", "Aktive Nutzer", 1),
    (r"\bbookings\b|\bbacklog\b|\brpo\b|remaining performance obligations?", "Auftragsbestand", 1),
    (r"\bcapex\b|capital (?:expenditures?|spending)", "Investitionen", 0),
)
_SPARTEN = (  # „Data center revenue“, „iPhone rev.“
    (r"data ?-?cent(?:er|re)s?", "Rechenzentren"), (r"iphone", "iPhone"), (r"ipad", "iPad"), (r"mac", "Mac"), (r"services?", "Dienste"), (r"aws", "AWS"), (r"azure", "Azure"),
    (r"cloud", "Cloud"), (r"youtube", "YouTube"), (r"advertising|ads?", "Werbung"), (r"gaming", "Gaming"), (r"china", "China"), (r"automotive", "Autos"),
    (r"semiconductors?|ai", "KI-Chips"), (r"streaming", "Streaming"),
)
_AUSBLICK = re.compile(r"\b(?:sees?|seen|seeing|guid(?:es?|ed|ance)|forecasts?|expects?|outlook|projects?|targets?)\b", re.IGNORECASE)
_QUARTAL = re.compile(r"\bq([1-4])\b|\b([1-4])q\b|\b(first|second|third|fourth)[- ]quarter\b", re.IGNORECASE)
_JAHR = re.compile(r"\bfy ?'?\d*\b|\bfull[- ]year\b|\bfiscal(?: year)? \d{4}\b|\bannual\b", re.IGNORECASE)
_FAKTOR = (("trillion", 1e12), ("billion", 1e9), ("million", 1e6), ("thousand", 1e3), ("cents", 0.01), ("cent", 0.01), ("mln", 1e6), ("bn", 1e9),
           ("t", 1e12), ("b", 1e9), ("m", 1e6), ("k", 1e3), ("c", 0.01))


def _wert(text: str) -> tuple[float, float, str]:
    """„$57.01B“ -> (57.01, 1000000000.0, "$")"""
    t = re.sub(r"\s?dollars?$", "$", text.lower().replace("−", "-").replace(",", "").strip())
    faktor = next((f for w, f in _FAKTOR if t.rstrip("$").endswith(w)), 1.0)
    einheit = "%" if t.endswith("%") else next((z for z in "$€£" if z in t), "$" if faktor == 0.01 else "")
    return float(re.sub(r"[^\d.\-]", "", t).strip(".")), faktor, einheit


def _deutsch(wert: float, einheit: str) -> str:
    grenze, kurz = next(((g, k) for g, k in ((1e12, "T"), (1e9, "B"), (1e6, "M")) if abs(wert) >= g), (1.0, ""))
    zahl = f"{wert / grenze:,.2f}" if kurz or abs(wert) < 1000 else f"{wert:,.0f}"
    geld = einheit not in ("", "%")
    if "." in zahl and (kurz or not geld):  # Beträge je Aktie immer mit zwei Stellen: 1,30 $
        zahl = zahl.rstrip("0").rstrip(".")
    return zahl_deutsch(zahl + ("%" if einheit == "%" else kurz)) + (f" {einheit}" if geld else "")


def _groesse(davor: str) -> tuple[str, int] | None:
    """Welche Größe direkt vor der Zahl steht: In „Earnings Flash: Nvidia Q3 Revenue $57B“ geht es um den Umsatz."""
    stellen = [(s.end(), -nr, name, r) for nr, (muster, name, r) in enumerate(_WERTE) for s in re.finditer(muster, davor, re.IGNORECASE)]
    return max(stellen)[2:] if stellen else None


def lesen(titel: str) -> list[Zahl]:
    """Alle Zahlen mit Erwartung in einer Zeile. Leer = keine Quartalszahlen in Kurzform."""
    ergebnis, start, zeitraum = [], 0, ""
    for m in _PAAR.finditer(titel):
        davor, start = titel[start:m.start()], m.end()
        groesse = _groesse(davor)
        if not groesse or not (m["vor"] or m["vor2"] or m["nach"]):
            continue  # „vs 462,890 last year“: keine Erwartung
        try:
            (x, f, einheit), (y, g, einheit2) = _wert(m["ist"]), _wert(m["soll"])
            von = bis = x * f
            if m["bis"]:  # Spanne: verglichen wird die Mitte. Bei „$9.5-10.1B“ gilt „Milliarden“ für beide
                z, h, einheit3 = _wert(m["bis"])
                von, bis, einheit = x * (h if f == 1.0 else f), z * h, einheit or einheit3
            ist, soll = (von + bis) / 2, y * g
        except ValueError:
            continue
        einheit, einheit2 = einheit or einheit2, einheit2 or einheit
        if einheit != einheit2 or not soll or (not 0.2 < ist / soll < 5 and abs(ist - soll) > 2):
            continue  # Prozent gegen Dollar oder Millionen gegen Milliarden: falsch gelesen
        name, mehr_ist_gut = groesse
        if q := _QUARTAL.search(davor):
            zeitraum = " Q" + (q[1] or q[2] or str(("first", "second", "third", "fourth").index(q[3].lower()) + 1))
        elif _JAHR.search(davor):
            zeitraum = " Gesamtjahr"
        elif _AUSBLICK.search(davor):
            zeitraum = ""
        ausblick = bool(_AUSBLICK.search(davor))
        sparte = next((f" {n}" for muster, n in _SPARTEN if re.search(rf"\b(?:{muster})\b", davor, re.IGNORECASE)), "") \
            if name in ("Umsatz", "Gewinnspanne", "Betriebsgewinn") else ""
        name = ("Ausblick " if ausblick else "") + (name + "wachstum" if name == "Umsatz" and einheit == "%" else name) + sparte + zeitraum
        abweichung = (ist - soll) / abs(soll)
        lage = 0 if abs(abweichung) < 0.005 else 1 if abweichung > 0 else -1
        wirkung = lage * mehr_ist_gut
        wort = "wie erwartet" if not lage else {1: "besser", -1: "schlechter", 0: "höher" if lage > 0 else "niedriger"}[wirkung] + " als erwartet"
        spanne = _deutsch(von, einheit) + (f" bis {_deutsch(bis, einheit)}" if m["bis"] else "")
        ergebnis.append(Zahl(name, f"{name}: {spanne}, erwartet {_deutsch(soll, einheit2)} → {wort}", wirkung, ausblick))
    return ergebnis


def beginn(titel: str) -> str:
    """Der Text vor der ersten Zahl: Dort steht, um welche Firma es geht."""
    m = _PAAR.search(titel)
    return titel[:m.start()] if m else ""


def richtung(zahlen: list[Zahl]) -> int:
    """+1 gut, −1 schlecht, 0 gemischt oder offen. Laufen Ausblick und vergangenes Quartal auseinander, entscheidet der Kurs."""
    ausblick, ergebnis = sum(z.wirkung for z in zahlen if z.ausblick), sum(z.wirkung for z in zahlen if not z.ausblick)
    if ausblick * ergebnis < 0:
        return 0
    return (ausblick + ergebnis > 0) - (ausblick + ergebnis < 0)
