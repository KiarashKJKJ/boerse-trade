"""Zinsentscheide und Konjunkturzahlen direkt von den US-Behörden: kostenlos und offiziell.

Nachrichtendienste schreiben dort ab. Zu den großen Terminen fragt das System deshalb auch selbst nach, aber nur in den
ersten Minuten danach (`Quelle.nur_bei` in eilnews.py). Inflation (CPI) und Jobs fehlen hier: Das Arbeitsministerium lässt
automatische Abfragen ohne Kontaktadresse nicht zu.
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests

from .data import USER_AGENT
from .news import Meldung, lies_xml

NEW_YORK = ZoneInfo("America/New_York")
FED = "https://www.federalreserve.gov/newsevents/pressreleases/monetary{tag:%Y%m%d}a.htm"
BEA = "https://apps.bea.gov/rss/rss.xml"
CENSUS = "https://www.census.gov/economic-indicators/indicator.xml"


def seitentext(seite: str) -> str:
    """Der sichtbare Text einer Seite in einer Zeile, mit einfachen Bindestrichen (die Fed schreibt „3‑1/2“ mit einem besonderen)."""
    seite = re.sub(r"<(script|style|head)\b.*?</\1>", " ", seite, flags=re.DOTALL | re.IGNORECASE)
    seite = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</?(?:p|div|br|li|h\d|td|tr)\b[^>]*>", " ", seite, flags=re.IGNORECASE)))
    return re.sub(r"\s+", " ", re.sub("[\u2010-\u2015\u2212]", "-", seite)).strip()


_BESCHLUSS = re.compile(r"\bthe Committee (decided to (?:maintain|keep|leave|hold|lower|reduce|raise|increase)\b.{0,60}?\btarget range for the federal funds rate\b"
                        r".{0,80}? percent)\b", re.IGNORECASE)


def fed_beschluss(seite: str) -> str:
    """Der entscheidende Satz aus der Erklärung der Fed, leer, wenn er nicht darin steht."""
    m = _BESCHLUSS.search(seitentext(seite))
    return f"Fed {m[1]}" if m else ""


def fed_entscheid(tag: date | None = None) -> list[Meldung]:
    """Der Zinsentscheid dieses Tages (New Yorker Datum). Vor der Veröffentlichung gibt es die Seite noch nicht: leere Liste."""
    jetzt = datetime.now(timezone.utc)
    adresse = FED.format(tag=tag or jetzt.astimezone(NEW_YORK).date())
    r = requests.get(adresse, headers={"User-Agent": USER_AGENT}, timeout=6)
    if r.status_code == 404:
        return []
    r.raise_for_status()
    satz = fed_beschluss(r.content.decode("utf-8", "replace"))
    return [Meldung(satz, adresse, "US-Notenbank", jetzt)] if satz else []


def veroeffentlichungen(feed: bytes) -> list[tuple[date | None, str, str, str]]:
    """(New Yorker Datum, Titel, Text, Link) aller Einträge im Feed einer Behörde."""
    ergebnis = []
    for x in (wurzel.iter("item") if (wurzel := lies_xml(feed)) is not None else ()):
        try:
            tag = parsedate_to_datetime(x.findtext("pubDate") or "").astimezone(NEW_YORK).date()
        except ValueError:
            tag = None
        ergebnis.append((tag, seitentext(x.findtext("title") or ""), seitentext(x.findtext("description") or ""), (x.findtext("link") or "").strip()))
    return ergebnis


def _wert(name: str) -> str:
    return (rf"(?:also )?(?:increased|rose|(?P<{name}m>decreased|declined|fell)|(?P<{name}u>(?:was|were|remained) (?:virtually )?unchanged))"
            rf"(?: at an annual rate of| by| less than)*(?: (?P<{name}>\d+\.\d) percent)?")


_PCE = re.compile(r"From the (?:(?P<monat>preceding month)|same month one year ago),? the PCE price index(?: for \w+)? " + _wert("alles")
                  + r"(?:[^.]|\.(?=\d))*\. ?Excluding food and energy,? the PCE price index " + _wert("kern"), re.IGNORECASE)
_BIP = re.compile(r"\bReal (?:gross domestic product \(GDP\)|gross domestic product|GDP) " + _wert("bip"), re.IGNORECASE)
_MONATSWERT = re.compile(r"\b20\d\d(?: \(\w\))?: ([-+]?\d+\.\d)\*? ?% Change", re.IGNORECASE)  # „November 2026: +0.3* % Change“, der neueste Monat zuerst


def _prozent(m: re.Match, name: str) -> str:
    return "0.0%" if m[name + "u"] else f"{'-' if m[name + 'm'] else ''}{m[name]}%" if m[name] else ""


def bea_werte(text: str) -> str:
    """Inflation (PCE) und Wirtschaftswachstum aus dem Text der Veröffentlichung, geschrieben wie eine Schlagzeile."""
    werte = []
    for m in _PCE.finditer(text):
        art = "m/m" if m["monat"] else "y/y"
        werte += [f"US {name} {art} {z}" for name, z in (("core PCE", _prozent(m, "kern")), ("PCE", _prozent(m, "alles"))) if z]
    if not werte and (m := _BIP.search(text)) and (z := _prozent(m, "bip")):  # bei beidem im selben Text zählt die Inflation
        werte.append(f"US GDP q/q {z}")
    return "; ".join(werte)


def census_werte(titel: str, text: str) -> str:
    """Einzelhandel und Bestellungen langlebiger Güter: Der Feed nennt die Veränderung zum Vormonat direkt."""
    was = "retail sales" if re.search(r"\bretail and food services\b", titel, re.IGNORECASE) else "durable goods orders" if re.search(r"\bdurable goods\b", titel, re.IGNORECASE) else ""
    return f"US {was} m/m {m[1]}%" if was and (m := _MONATSWERT.search(text)) else ""


def _heute(adresse: str, lesen, tag: date | None) -> list[Meldung]:
    jetzt = datetime.now(timezone.utc)
    r = requests.get(adresse, headers={"User-Agent": USER_AGENT}, timeout=6)
    r.raise_for_status()
    tag = tag or jetzt.astimezone(NEW_YORK).date()
    return [Meldung(werte, link or adresse, "US-Statistikamt", jetzt) for wann, titel, text, link in veroeffentlichungen(r.content)
            if wann == tag and (werte := lesen(titel, text))]


def bea_zahlen(tag: date | None = None) -> list[Meldung]:
    """Was das Bureau of Economic Analysis heute veröffentlicht hat: PCE-Inflation und BIP."""
    return _heute(BEA, lambda titel, text: bea_werte(text), tag)


def census_zahlen(tag: date | None = None) -> list[Meldung]:
    """Was das Census Bureau heute veröffentlicht hat: Einzelhandel und langlebige Güter."""
    return _heute(CENSUS, census_werte, tag)


# Zugänge, die in config.yaml als `amt: …` stehen können
QUELLEN = {"fed": fed_entscheid, "bea": bea_zahlen, "census": census_zahlen}
