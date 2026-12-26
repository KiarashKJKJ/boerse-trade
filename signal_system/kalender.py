"""Termin-Kalender: Quartalszahlen der Watchlist und wichtige Wirtschaftstermine.

Quellen (alle kostenlos, Fehler einzelner Quellen werden übersprungen):
  * Nasdaq-Kalender (US-Aktien, inkl. "vor/nach Börsenöffnung")
  * Yahoo Finance über das Paket yfinance (deutsche und US-Aktien)
  * Finnhub (optional, Umgebungsvariable FINNHUB_API_KEY, US-Aktien)
  * Wirtschaftskalender (ForexFactory-Feed): Zinsentscheide, Inflation, Arbeitsmarkt … für diese und nächste Woche
  * Pläne der US-Behörden für die Zeit danach (AMTLICH)
  * Eigene Termine aus config.yaml (termine: manuell)
Der Kalender wird in data/kalender.json zwischengespeichert (Standard: 6 Stunden).
"""
from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import requests

from .config import ordner
from .data import USER_AGENT

BERLIN, NEW_YORK = ZoneInfo("Europe/Berlin"), ZoneInfo("America/New_York")
WOCHENTAG_KURZ = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
WOCHENTAG = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def zahl_deutsch(t: str) -> str:
    """„1,923.5K“ -> „1.923,5 Tsd.“, „-0.2%“ -> „−0,2 %“"""
    if not (m := re.fullmatch(r"\s*([-+\d.,]+)\s*([%KMBT]?)\s*", t, re.IGNORECASE)):
        return t
    wert = m[1].replace(",", "\0").replace(".", ",").replace("\0", ".").replace("-", "−")
    return wert + {"%": " %", "K": " Tsd.", "M": " Mio.", "B": " Mrd.", "T": " Bio."}.get(m[2].upper(), "")


# Häufige Wirtschaftstermine auf Deutsch: (Teilstring, Name, Land voranstellen?)
MAKRO_NAMEN = [
    ("FOMC Press Conference", "Fed-Pressekonferenz", False),
    ("FOMC Statement", "Fed-Zinsentscheid", False),
    ("Federal Funds Rate", "Fed-Zinsentscheid", False),
    ("FOMC Meeting Minutes", "Fed-Protokoll", False),
    ("FOMC Economic Projections", "Fed-Prognosen", False),
    ("Fed Chair", "Rede des Fed-Chefs", False),
    ("Main Refinancing Rate", "EZB-Zinsentscheid", False),
    ("Monetary Policy Statement", "EZB-Zinsentscheid", False),
    ("ECB Press Conference", "EZB-Pressekonferenz", False),
    ("ECB President", "Rede der EZB-Präsidentin", False),
    ("Core CPI", "Kerninflation (CPI)", True),
    ("CPI", "Inflationsdaten (CPI)", True),
    ("Core PCE", "Kerninflation (PCE)", True),
    ("ADP", "Neue Jobs (Umfrage von ADP)", True),
    ("Non-Farm Employment Change", "Arbeitsmarktbericht", True),
    ("Hourly Earnings", "Stundenlöhne", True),
    ("JOLTS", "Offene Stellen (JOLTS)", True),
    ("Unemployment Rate", "Arbeitslosenquote", True),
    ("Unemployment Claims", "Erstanträge Arbeitslosenhilfe", True),
    ("GDP", "Bruttoinlandsprodukt", True),
    ("Retail Sales", "Einzelhandelsumsatz", True),
    ("ISM Manufacturing PMI", "ISM-Industrieindex", True),
    ("ISM Services PMI", "ISM-Dienstleistungsindex", True),
    ("PPI", "Erzeugerpreise", True),
    ("Consumer Confidence", "Verbrauchervertrauen", True),
    ("Consumer Sentiment", "Verbraucherstimmung (Uni Michigan)", True),
    ("Durable Goods", "Bestellungen langlebiger Güter", True),
    ("Trump Speaks", "Rede von Präsident Trump", False),
    ("German ifo", "ifo-Geschäftsklima", False),
    ("ZEW", "ZEW-Konjunkturerwartungen", True),
]
LAND = {"USD": "USA", "EUR": "Euroraum"}
# Die Pläne der US-Behörden für 2027: Name wie im Wirtschaftskalender, Uhrzeit in New York, Tage. Nachgesehen am 24.12.2026 bei federalreserve.gov
# (Plan vom 12.11.2026: Im Oktober berät die Notenbank nur ihre Strategie, dafür tagt sie im November), bls.gov/schedule/2027 und bea.gov/news/schedule
AMTLICH = [(name, zeit, [date.fromisoformat(f"2027-{t}") for t in tage.split()]) for name, zeit, tage in (
    ("FOMC Statement", time(14, 0), "01-27 03-17 04-28 06-09 07-28 09-15 11-17"),
    ("Non-Farm Employment Change", time(8, 30), "01-08 02-05 03-05 04-02 05-07 06-04 07-02 08-06 09-03 10-08 11-05 12-03"),
    ("CPI y/y", time(8, 30), "01-13 02-11 03-10 04-13 05-12 06-10 07-14 08-11 09-14 10-14 11-10 12-10"),
    ("Core PCE Price Index m/m", time(8, 30), "01-28 02-25 03-31 04-29 05-27 06-25 07-29 08-25 09-30 10-28 11-24 12-22"),
)]
YAHOO_ALLE = "https://query1.finance.yahoo.com/v7/finance/quote"
ZAHLEN_ZEIT = {
    "time-pre-market": "vor Börsenöffnung", "bmo": "vor Börsenöffnung",
    "time-after-hours": "nach Börsenschluss", "amc": "nach Börsenschluss",
    "dmh": "während der Handelszeit",
}


@dataclass
class Termin:
    datum: str              # JJJJ-MM-TT (deutsche Zeit)
    art: str                # "zahlen" oder "makro"
    titel: str
    symbol: str | None = None
    zeit: str | None = None  # ISO-Zeitpunkt, falls bekannt
    zusatz: str = ""         # z. B. "nach Börsenschluss"
    wichtigkeit: str = "hoch"
    quelle: str = ""
    land: str = ""           # bei Wirtschaftsterminen: USD, EUR
    original: str = ""       # Name im Wirtschaftskalender: „Core PCE Price Index m/m“
    prognose: str = ""       # „0.2%“
    zuletzt: str = ""
    geschaetzt: bool = False  # bei Quartalszahlen: Die Firma hat den Tag noch nicht bestätigt

    @property
    def tag(self) -> date:
        return date.fromisoformat(self.datum)

    @property
    def zeitpunkt(self) -> datetime | None:
        return datetime.fromisoformat(self.zeit) if self.zeit else None

    def kurz(self, namen: dict[str, str] | None = None) -> str:
        """z. B. "Do 11.12. Quartalszahlen (nach Börsenschluss)".
        Mit namen ({symbol: name}) wird bei Quartalszahlen der Firmenname ergänzt."""
        t = self.tag
        txt = f"{WOCHENTAG_KURZ[t.weekday()]} {t:%d.%m.}"
        if self.zeitpunkt:
            txt += f" {self.zeitpunkt.astimezone(BERLIN):%H:%M}"
        txt += f" {self.titel}"
        if namen is not None and self.art == "zahlen" and self.symbol:
            txt += f" {namen.get(self.symbol, self.symbol)}"
        if self.zusatz or self.geschaetzt:
            txt += f" ({self.zusatz or 'voraussichtlich'})"
        return txt


def handelstage_bis(ziel: date, heute: date | None = None) -> int:
    """Handelstage (Mo–Fr) von heute bis zum Zieltag. 0 = heute, 1 = nächster Handelstag."""
    heute = heute or datetime.now(BERLIN).date()
    if ziel < heute:
        return -1
    return int(np.busday_count(heute, ziel))


def _makro_name(titel: str, land: str) -> str:
    for teil, name, mit_land in MAKRO_NAMEN:
        if teil.lower() in titel.lower():
            return f"{LAND.get(land, land)}: {name}" if mit_land else name
    return f"{LAND.get(land, land)}: {titel}"


# ---------------------------------------------------------------- Quellen
def _nasdaq_zahlen(tage: list[date], symbole: dict[str, str]) -> list[Termin]:
    """symbole: {Börsenkürzel (z. B. AAPL): Watchlist-Symbol}"""
    kopf = {"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*",
            "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}

    def holen(tag: date) -> list[Termin] | None:  # None: Server antwortet gar nicht
        try:
            r = requests.get("https://api.nasdaq.com/api/calendar/earnings",
                             params={"date": tag.isoformat()}, headers=kopf, timeout=8)
            r.raise_for_status()
            zeilen = ((r.json() or {}).get("data") or {}).get("rows") or []
        except requests.Timeout:
            return None
        except (requests.RequestException, ValueError):
            return []
        return [Termin(tag.isoformat(), "zahlen", "Quartalszahlen", symbole[sym],
                       zusatz=ZAHLEN_ZEIT.get(z.get("time", ""), ""), quelle="Nasdaq")
                for z in zeilen if (sym := (z.get("symbol") or "").upper()) in symbole]

    if not tage or (erster := holen(tage[0])) is None:
        return []  # von GitHub aus nicht erreichbar: nicht auf jeden einzelnen Tag warten, Yahoo springt ein
    with ThreadPoolExecutor(max_workers=4) as pool:
        return erster + [t for liste in pool.map(holen, tage[1:]) for t in liste or []]


def _finnhub_zahlen(von: date, bis: date, symbole: dict[str, str]) -> list[Termin]:
    key = os.environ.get("FINNHUB_API_KEY")
    if not key:
        return []
    try:
        r = requests.get("https://finnhub.io/api/v1/calendar/earnings",
                         params={"from": von.isoformat(), "to": bis.isoformat(), "token": key}, timeout=15)
        r.raise_for_status()
        eintraege = r.json().get("earningsCalendar") or []
    except (requests.RequestException, ValueError):
        return []
    return [
        Termin(e["date"], "zahlen", "Quartalszahlen", symbole[e["symbol"].upper()],
               zusatz=ZAHLEN_ZEIT.get(e.get("hour", ""), ""), quelle="Finnhub")
        for e in eintraege if e.get("symbol", "").upper() in symbole and e.get("date")
    ]


def _yahoo_zahlen(symbole: list[str], heute: date, bis: date) -> list[Termin]:
    """Die nächsten Quartalszahlen aller Aktien mit einer einzigen Anfrage, samt Uhrzeit und ob der Tag nur geschätzt ist. Mehr als sechs Wochen
    vorher hat ihn kaum eine Firma schon angekündigt, auch wenn Yahoo ihn für sicher hält (24.12.2026: Broadcom am 3. März)."""
    try:
        from yfinance.data import YfData
        zeilen = YfData().get_raw_json(YAHOO_ALLE, params={"symbols": ",".join(symbole), "formatted": "false"}, timeout=15)["quoteResponse"]["result"]
    except Exception:  # yfinance wirft je nach Version sehr unterschiedliche Fehler
        return []
    termine = []
    for z in zeilen if isinstance(zeilen, list) else []:
        von, ende = z.get("earningsTimestampStart"), z.get("earningsTimestampEnd")
        zeiten = [datetime.fromtimestamp(x, NEW_YORK) for x in (z.get("earningsTimestamp"), von) if isinstance(x, (int, float))]
        zp = min((x for x in zeiten if heute <= x.date() <= bis), default=None)
        if zp is None or z.get("symbol") not in symbole:
            continue
        geschaetzt = bool(z.get("isEarningsDateEstimate", von != ende)) or zp.date() > heute + timedelta(days=42)
        zusatz = "" if geschaetzt else "vor Börsenöffnung" if zp.time() < time(9, 30) else "nach Börsenschluss" if zp.time() >= time(15, 55) else ""
        termine.append(Termin(zp.date().isoformat(), "zahlen", "Quartalszahlen", z["symbol"], zusatz=zusatz, quelle="Yahoo", geschaetzt=geschaetzt))
    return termine


def _yfinance_zahlen(symbol: str, heute: date, bis: date) -> Termin | None:
    try:
        import yfinance as yf
    except ImportError:
        return None
    try:
        kal = yf.Ticker(symbol).calendar
        daten = kal.get("Earnings Date") if isinstance(kal, dict) else None
        if daten is None and hasattr(kal, "loc"):  # ältere yfinance-Versionen: DataFrame
            daten = list(kal.loc["Earnings Date"].values)
    except Exception:  # yfinance wirft je nach Version sehr unterschiedliche Fehler
        return None
    for d in daten or []:
        try:
            d = d.date() if hasattr(d, "date") and callable(d.date) else d
            d = date.fromisoformat(str(d)[:10])
        except ValueError:
            continue
        if heute <= d <= bis:
            return Termin(d.isoformat(), "zahlen", "Quartalszahlen", symbol, quelle="Yahoo", geschaetzt=len(daten) > 1)
    return None


def _makro(heute: date) -> tuple[list[Termin], list[tuple[date, date]]]:
    """Wirtschaftstermine und für welche Zeit der Kalender welche nennt."""
    termine, gedeckt = [], []
    for woche in ("thisweek", "nextweek"):
        try:
            r = requests.get(f"https://nfs.faireconomy.media/ff_calendar_{woche}.json",
                             headers={"User-Agent": USER_AGENT}, timeout=15)
            if r.status_code != 200:
                continue
            eintraege = r.json()
        except (requests.RequestException, ValueError):
            continue
        tage = []
        for e in eintraege if isinstance(eintraege, list) else []:
            try:
                zp = datetime.fromisoformat(e["date"])
            except (KeyError, ValueError):
                continue
            tag = zp.astimezone(BERLIN).date()
            tage.append(tag)
            if tag < heute or e.get("impact") != "High" or e.get("country") not in ("USD", "EUR"):
                continue
            termine.append(Termin(tag.isoformat(), "makro", _makro_name(e.get("title", ""), e["country"]),
                                  zeit=zp.astimezone(BERLIN).isoformat(), quelle="Wirtschaftskalender", land=e["country"],
                                  zusatz=", ".join(f"{wort} {zahl_deutsch(e[k])}" for k, wort in (("forecast", "Prognose"), ("previous", "zuletzt")) if e.get(k)),
                                  original=e.get("title", ""), prognose=e.get("forecast") or "", zuletzt=e.get("previous") or ""))
        if tage:
            gedeckt.append((min(tage), max(tage)))
    return termine, gedeckt


def _amtlich(von: date, bis: date, gedeckt: list[tuple[date, date]]) -> list[Termin]:
    """Was der Wirtschaftskalender noch nicht nennt. Für seine Wochen zählt nur er: Dort steht auch, was verschoben wurde."""
    return [Termin(tag.isoformat(), "makro", _makro_name(name, "USD"), zeit=datetime.combine(tag, zeit, NEW_YORK).astimezone(BERLIN).isoformat(),
                   quelle="Behörde", land="USD", original=name)
            for name, zeit, tage in AMTLICH for tag in tage if von <= tag <= bis and not any(a <= tag <= z for a, z in gedeckt)]


def _land_passt(t: Termin, laender: set[str]) -> bool:
    if t.land:
        return t.land in laender
    # ältere gespeicherte Termine ohne Land: am Titel erkennen
    europa = "EZB" in t.titel or t.titel.startswith(LAND["EUR"])
    return ("EUR" if europa else "USD") in laender


# ---------------------------------------------------------------- Kalender
class Kalender:
    """termine: die nächsten Wochen, daraus werden Meldungen und Regeln. fern: was danach kommt, nur für den Kalender in der App."""

    def __init__(self, termine: list[Termin], stand: str, fern: list[Termin] | None = None):
        self.termine, self.fern = (sorted(liste, key=lambda t: (t.datum, t.zeit or "")) for liste in (termine, fern or []))
        self.stand = stand

    @classmethod
    def lade(cls, cfg: dict, max_alter_h: float = 6, jetzt: datetime | None = None) -> "Kalender":
        jetzt = jetzt or datetime.now(BERLIN)
        pfad = ordner("data") / "kalender.json"
        try:
            daten = json.loads(pfad.read_text(encoding="utf-8"))
            stand = datetime.fromisoformat(daten["stand"])
            if jetzt - stand < timedelta(hours=max_alter_h) and stand.date() == jetzt.date() and daten["fern"]:
                return cls._mit_manuellen([Termin(**t) for t in daten["termine"]], daten["stand"], cfg, jetzt.date())
        except (FileNotFoundError, KeyError, ValueError, TypeError):
            pass
        kal = cls.abrufen(cfg, jetzt)
        def zahlen(k: Kalender) -> list[Termin]:
            return [t for t in k.termine + k.fern if t.art == "zahlen" and t.quelle != "eigene"]
        if not zahlen(kal) and (alt := cls.gespeichert(cfg, jetzt)):  # Yahoo antwortet gerade nicht: lieber die Tage von vorhin als gar keine
            rest = [t for t in kal.termine + kal.fern if t.quelle != "eigene"]
            kal = cls._mit_manuellen(rest + [t for t in zahlen(alt) if t.tag >= jetzt.date()], kal.stand, cfg, jetzt.date())
        pfad.write_text(json.dumps({"stand": kal.stand, "fern": True, "termine": [asdict(t) for t in kal.termine + kal.fern if t.quelle != "eigene"]},
                                   ensure_ascii=False, indent=1), encoding="utf-8")
        return kal

    @classmethod
    def gespeichert(cls, cfg: dict, jetzt: datetime, max_tage: int = 3) -> "Kalender | None":
        """Der letzte gespeicherte Stand, auch wenn er ein paar Tage alt ist – damit beim Start nichts warten muss."""
        try:
            daten = json.loads((ordner("data") / "kalender.json").read_text(encoding="utf-8"))
            if jetzt - datetime.fromisoformat(daten["stand"]) > timedelta(days=max_tage):
                return None
            return cls._mit_manuellen([Termin(**t) for t in daten["termine"]], daten["stand"], cfg, jetzt.date())
        except (FileNotFoundError, KeyError, ValueError, TypeError):
            return None

    @classmethod
    def abrufen(cls, cfg: dict, jetzt: datetime | None = None) -> "Kalender":
        jetzt = jetzt or datetime.now(BERLIN)
        heute = jetzt.date()
        bis = heute + timedelta(days=cfg.get("termine", {}).get("app_tage", 100))
        us = {a["symbol"].upper(): a["symbol"] for a in cfg["watchlist"] if a.get("region") == "US"}
        termine: list[Termin] = []
        tage_nasdaq = [heute + timedelta(days=i) for i in range(15) if (heute + timedelta(days=i)).weekday() < 5]
        with ThreadPoolExecutor(max_workers=6) as pool:
            makro = pool.submit(_makro, heute)
            quellen = [pool.submit(_nasdaq_zahlen, tage_nasdaq, us), pool.submit(_finnhub_zahlen, heute, bis, us)]
            termine += [t for q in quellen for t in q.result()]
            termine += _yahoo_zahlen([a["symbol"] for a in cfg["watchlist"]], heute, bis)
            gefunden = {t.symbol for t in termine}
            fehlen = [a["symbol"] for a in cfg["watchlist"] if a["symbol"] not in gefunden]
            termine += [t for t in pool.map(lambda s: _yfinance_zahlen(s, heute, bis), fehlen) if t]
            nah, gedeckt = makro.result()
            termine += nah + _amtlich(heute, bis, gedeckt)
        return cls._mit_manuellen(termine, jetzt.isoformat(), cfg, heute)

    @classmethod
    def _mit_manuellen(cls, termine: list[Termin], stand: str, cfg: dict, heute: date) -> "Kalender":
        for m in cfg.get("termine", {}).get("manuell") or []:
            d = m["datum"] if isinstance(m["datum"], date) else date.fromisoformat(str(m["datum"]))
            if d >= heute:
                art = "zahlen" if m.get("symbol") else "makro"
                termine.append(Termin(d.isoformat(), art, m.get("titel") or "Quartalszahlen", m.get("symbol"),
                                      zeit=m.get("zeit"), quelle="eigene"))
        # Nur Wirtschaftstermine der gewünschten Länder (z. B. nur USA, wenn nur US-Aktien beobachtet werden)
        laender = set(cfg.get("termine", {}).get("makro_laender") or ["USD", "EUR"])
        termine = [t for t in termine if t.art != "makro" or t.quelle == "eigene" or _land_passt(t, laender)]
        # Doppelte Quartalszahlen-Termine (mehrere Quellen) zusammenführen: früheste gewinnt,
        # Uhrzeit-Zusatz aus der genaueren Quelle übernehmen
        zahlen: dict[str, Termin] = {}
        rest = []
        for t in sorted(termine, key=lambda t: t.datum):
            if t.art != "zahlen":
                rest.append(t)
            elif t.symbol not in zahlen:
                zahlen[t.symbol] = t
            elif zahlen[t.symbol].datum == t.datum and t.zusatz and not zahlen[t.symbol].zusatz:
                zahlen[t.symbol] = replace(zahlen[t.symbol], zusatz=t.zusatz, geschaetzt=False)
        alle, nah = rest + list(zahlen.values()), heute + timedelta(days=cfg.get("termine", {}).get("vorschau_tage", 21))
        return cls([t for t in alle if t.tag <= nah], stand, [t for t in alle if t.tag > nah])

    # ------------------------------------------------------------ Abfragen
    def naechste_zahlen(self, symbol: str) -> Termin | None:
        return next((t for t in self.termine if t.art == "zahlen" and t.symbol == symbol), None)

    def makro(self, von: date, bis: date, alle: bool = False) -> list[Termin]:
        """Wirtschaftstermine. Dieselbe Meldung (gleiche Zeit, gleicher Titel – z. B. Monats- und
        Jahresrate der Erzeugerpreise) kommt nur einmal vor, mit `alle` jede einzeln."""
        res, schon = [], set()
        for t in self.termine:
            if t.art == "makro" and von <= t.tag <= bis and (alle or (t.tag, t.zeitpunkt, t.titel) not in schon):
                schon.add((t.tag, t.zeitpunkt, t.titel))
                res.append(t)
        return res

    def woche(self, heute: date | None = None, symbole: set[str] | None = None) -> list[Termin]:
        heute = heute or datetime.now(BERLIN).date()
        bis = heute + timedelta(days=7)
        return [t for t in self.termine if heute <= t.tag <= bis
                and (t.art == "makro" or symbole is None or t.symbol in symbole)]

    def makro_sperre(self, jetzt: datetime, minuten: int = 30) -> Termin | None:
        """Wichtiger Wirtschaftstermin in den nächsten/letzten `minuten` Minuten?"""
        for t in self.termine:
            zp = t.zeitpunkt
            if t.art == "makro" and zp and abs((zp - jetzt).total_seconds()) <= minuten * 60:
                return t
        return None

    def zahlen_regel(self, symbol: str, max_halten: int, heute: date | None = None) -> tuple[str, int, Termin | None]:
        """Prüft Quartalszahlen gegen die geplante Haltedauer.

        Rückgabe (status, erlaubte_haltetage, termin):
          "frei"     – keine Zahlen im Haltezeitraum
          "kuerzen"  – Zahlen im Haltezeitraum: spätestens am Vortag schließen
          "sperre"   – Zahlen heute oder am nächsten Handelstag: kein neuer Trade
        """
        t = self.naechste_zahlen(symbol)
        if t is None:
            return "frei", max_halten, None
        tage = handelstage_bis(t.tag, heute)
        if tage < 0 or tage > max_halten:
            return "frei", max_halten, t
        if tage <= 1:
            return "sperre", 0, t
        return "kuerzen", tage - 1, t
