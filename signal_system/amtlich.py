"""Zinsentscheide und Konjunkturzahlen direkt von den US-Behörden: kostenlos und offiziell.

Nachrichtendienste schreiben dort ab. Zu den großen Terminen fragt das System deshalb auch selbst nach, aber nur in den
ersten Minuten danach (`Quelle.nur_bei` in eilnews.py). Jeder Zugang gibt Schlagzeilen zurück, wie sie auch eine
Nachrichtenquelle schreiben würde („US core PCE m/m 0.2%“); gelesen werden sie von konjunktur.py und marktnews.py.
"""
from __future__ import annotations

import html
import re
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import partial
from zoneinfo import ZoneInfo

import requests

from .data import USER_AGENT
from .news import Meldung, lies_xml

NEW_YORK = ZoneInfo("America/New_York")
FED = "https://www.federalreserve.gov/newsevents/pressreleases/monetary{tag:%Y%m%d}a.htm"
BEA = "https://apps.bea.gov/rss/rss.xml"
BEA_BIP = "https://www.bea.gov/data/gdp/gross-domestic-product"
BEA_PCE = "https://www.bea.gov/news/{tag:%Y}/personal-income-and-outlays-{monat:%B-%Y}"
CENSUS = "https://www.census.gov/economic-indicators/indicator.xml"
BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/"  # offene Schnittstelle, 25 Abfragen am Tag


def _heute() -> date:
    return datetime.now(NEW_YORK).date()


def _hole(adresse: str) -> bytes:
    r = requests.get(adresse, headers={"User-Agent": USER_AGENT}, timeout=6)
    r.raise_for_status()
    return r.content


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
    adresse = FED.format(tag=tag or _heute())
    r = requests.get(adresse, headers={"User-Agent": USER_AGENT}, timeout=6)
    if r.status_code == 404:
        return []
    r.raise_for_status()
    satz = fed_beschluss(r.content.decode("utf-8", "replace"))
    return [Meldung(satz, adresse, "US-Notenbank", datetime.now(timezone.utc))] if satz else []


def veroeffentlichungen(feed: bytes) -> list[tuple[date | None, str, str, str]]:
    """(New Yorker Datum, Titel, Text, Link) aller Einträge im Feed einer Behörde."""
    if (wurzel := lies_xml(feed)) is None:
        raise ValueError("kein lesbarer Feed")
    ergebnis = []
    for x in wurzel.iter("item"):
        try:
            tag = parsedate_to_datetime(x.findtext("pubDate") or "").astimezone(NEW_YORK).date()
        except ValueError:
            tag = None
        ergebnis.append((tag, seitentext(x.findtext("title") or ""), seitentext(x.findtext("description") or ""), re.sub(r"^(?=www\.)", "https://", (x.findtext("link") or "").strip())))
    return ergebnis


def _wert(name: str) -> str:
    return (rf"(?:also )?(?:increased|rose|(?P<{name}m>decreased|declined|fell)|(?P<{name}u>(?:was|were|remained) (?:virtually )?unchanged))"
            rf"(?: at an annual rate of| by)*(?P<{name}k> less than)?(?: (?P<{name}>\d+\.\d) percent)?")


_PCE = re.compile(r"From the (?:(?P<monat>preceding month)|same month one year ago),? the PCE price index(?: for \w+)? " + _wert("alles")
                  + r"(?:[^.]|\.(?=\d))*\. ?Excluding food and energy,? the PCE price index " + _wert("kern"), re.IGNORECASE)
_BIP = re.compile(r"\bReal (?:gross domestic product \(GDP\)|gross domestic product|GDP) " + _wert("bip"), re.IGNORECASE)
_MONATSWERT = re.compile(r"\b20\d\d(?: \(\w\))?: ([-+]?\d+\.\d)[*°]* ?% Change", re.IGNORECASE)  # „November 2026: +0.3* % Change“, der neueste Monat zuerst


def _prozent(m: re.Match, name: str) -> str:
    return "0.0%" if m[name + "u"] or m[name + "k"] else f"{'-' if m[name + 'm'] else ''}{m[name]}%" if m[name] else ""


def pce_werte(text: str) -> str:
    """Die Inflation (PCE) aus dem Text der Veröffentlichung, geschrieben wie eine Schlagzeile."""
    werte = []
    for m in _PCE.finditer(text):
        art = "m/m" if m["monat"] else "y/y"
        werte += [f"US {name} {art} {z}" for name, z in (("core PCE", _prozent(m, "kern")), ("PCE", _prozent(m, "alles"))) if z]
    return "; ".join(werte)


def bip_wert(text: str) -> str:
    """Das Wirtschaftswachstum aus dem Text der Veröffentlichung, geschrieben wie eine Schlagzeile."""
    return f"US GDP q/q {z}" if (m := _BIP.search(text)) and (z := _prozent(m, "bip")) else ""


def census_werte(titel: str, text: str) -> str:
    """Einzelhandel und Bestellungen langlebiger Güter: Der Feed nennt die Veränderung zum Vormonat direkt."""
    was = next((name for anfang, name in (("advance monthly sales for retail", "retail sales"), ("advance monthly manufacturers", "durable goods orders"))
                if titel.lower().startswith(anfang)), "")
    return f"US {was} m/m {m[1]}%" if was and (m := _MONATSWERT.search(text)) else ""


def _bea_seite(adresse: str) -> str:
    """Text einer Seite des BEA, leer, solange es sie noch nicht gibt. Die Antworten liegen dort bis zu 60 Sekunden im
    Zwischenspeicher, auch ein „gibt es nicht“: Der Zusatz an der Adresse holt sie jedes Mal frisch."""
    r = requests.get(f"{adresse}?z={time.time_ns()}", headers={"User-Agent": USER_AGENT}, timeout=6)
    if r.status_code in (403, 404):
        return ""
    r.raise_for_status()
    return seitentext(r.content.decode("utf-8", "replace"))


def _bea_feed(tag: date) -> list[tuple[str, str, str]]:
    """(Titel, Text, Link) der Einträge dieses Tages. Das BEA ergänzt den Feed auf die Sekunde genau, manche Veröffentlichung fehlt
    dort aber ganz. Deshalb ist er nie der einzige Weg, und ein Ausfall hält den anderen nicht auf."""
    try:
        return [e[1:] for e in veroeffentlichungen(_hole(BEA)) if e[0] == tag]
    except (requests.RequestException, ValueError):
        return []


def bip(tag: date | None = None) -> list[Meldung]:
    """Das Wirtschaftswachstum: steht im Feed, sonst auf der Übersichtsseite (dort zählt es nur mit dem richtigen Datum)."""
    tag = tag or _heute()
    werte, link = next(((w, e[2]) for e in _bea_feed(tag) if (w := bip_wert(e[1]))), ("", BEA_BIP))
    if not werte and f"Current release: {tag:%B} {tag.day}, {tag.year}" in (text := _bea_seite(BEA_BIP)):
        werte = bip_wert(text)
    return [Meldung(werte, link, "US-Statistikamt", datetime.now(timezone.utc))] if werte else []


def pce(tag: date | None = None) -> list[Meldung]:
    """Die Inflation (PCE) steht nur auf der Seite der Veröffentlichung. Deren Adresse ist vorhersehbar, sonst nennt sie der Feed."""
    tag = tag or _heute()
    link = BEA_PCE.format(tag=tag, monat=tag.replace(day=1) - timedelta(days=1)).lower()
    werte = pce_werte(_bea_seite(link))
    if not werte and (andere := [e[2] for e in _bea_feed(tag) if e[0].lower().startswith("personal income and outlays") and e[2] != link]):
        link = andere[0]
        werte = pce_werte(_bea_seite(link))
    return [Meldung(werte, link, "US-Statistikamt", datetime.now(timezone.utc))] if werte else []


def census_zahlen(tag: date | None = None) -> list[Meldung]:
    """Was das Census Bureau heute veröffentlicht hat: Einzelhandel und langlebige Güter."""
    return [Meldung(werte, link, "US-Statistikamt", datetime.now(timezone.utc)) for wann, titel, text, link in veroeffentlichungen(_hole(CENSUS))
            if wann == (tag or _heute()) and (werte := census_werte(titel, text))]


# Thema → (Datenreihe, Name in der Schlagzeile, Rechnung): Die Schnittstelle des Arbeitsministeriums liefert nur Indexstände
_REIHEN = {
    "inflation": (("CUSR0000SA0L1E", "core CPI m/m", "vormonat"), ("CUSR0000SA0", "CPI m/m", "vormonat"),
                  ("CUUR0000SA0L1E", "core CPI y/y", "vorjahr"), ("CUUR0000SA0", "CPI y/y", "vorjahr")),
    "jobs": (("CES0000000001", "nonfarm payrolls", "unterschied"), ("LNS14000000", "unemployment rate", "wert"),
             ("CES0500000003", "average hourly earnings m/m", "vormonat"), ("CES0500000003", "average hourly earnings y/y", "vorjahr")),
    "erzeugerpreise": (("WPSFD49104", "core PPI m/m", "vormonat"), ("WPSFD4", "PPI m/m", "vormonat")),
}


def bls_werte(antwort: dict, thema: str, monat: tuple[int, int]) -> str:
    """Die gewohnten Zahlen für diesen Monat aus den Datenreihen, leer, solange der Monat in einer davon fehlt."""
    reihen: dict[str, dict[tuple[int, int], float]] = {}
    for reihe in (antwort.get("Results") or {}).get("series") or []:
        reihen[reihe["seriesID"]] = {(int(d["year"]), int(d["period"][1:])): float(d["value"]) for d in reihe["data"]
                                     if re.fullmatch(r"M(?:0\d|1[0-2])", d["period"]) and re.fullmatch(r"[\d.]+", d["value"])}
    if any(monat not in reihen.get(kennung, {}) for kennung, *_ in _REIHEN[thema]):
        return ""
    jahr, m = monat
    vormonat, vorjahr = (jahr, m - 1) if m > 1 else (jahr - 1, 12), (jahr - 1, m)
    werte = []
    for kennung, name, rechnung in _REIHEN[thema]:
        neu, alt = reihen[kennung][monat], reihen[kennung].get(vorjahr if rechnung == "vorjahr" else vormonat)
        if alt is None and rechnung != "wert":
            continue
        werte.append(f"US {name} " + (f"{neu:.1f}%" if rechnung == "wert" else f"{neu - alt:.0f}K" if rechnung == "unterschied" else f"{round((neu / alt - 1) * 100, 1) + 0:.1f}%"))
    return "; ".join(werte)


def bls_zahlen(thema: str, tag: date | None = None) -> list[Meldung]:
    """Inflation, Erzeugerpreise oder Arbeitsmarkt vom Arbeitsministerium (BLS), veröffentlicht wird immer der Monat davor."""
    tag = tag or _heute()
    monat = (tag.year, tag.month - 1) if tag.month > 1 else (tag.year - 1, 12)
    r = requests.post(BLS, json={"seriesid": sorted({x[0] for x in _REIHEN[thema]}), "startyear": str(monat[0] - 1), "endyear": str(tag.year)},
                      headers={"User-Agent": USER_AGENT}, timeout=8)
    r.raise_for_status()
    antwort = r.json()
    if antwort.get("status") != "REQUEST_SUCCEEDED":  # etwa das Tageslimit
        raise requests.HTTPError("; ".join(antwort.get("message") or [])[:200], response=r)
    werte = bls_werte(antwort, thema, monat)
    return [Meldung(werte, "https://www.bls.gov/", "US-Arbeitsministerium", datetime.now(timezone.utc))] if werte else []


# Zugänge, die in config.yaml als `amt: …` stehen können
QUELLEN = {"fed": fed_entscheid, "bip": bip, "pce": pce, "census": census_zahlen} | {thema: partial(bls_zahlen, thema) for thema in _REIHEN}
