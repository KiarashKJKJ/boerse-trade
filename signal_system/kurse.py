"""Aktuelle Kurse für den Live-Modus: alle Werte auf einmal und dazwischen per Live-Strom.

  1. Sammelabfrage (yfinance): alle Werte zusammen in rund einer Sekunde – 5-Minuten-Kerzen der letzten
     5 Tage samt Vor- und Nachbörse. Vorher wurde jede Aktie einzeln nacheinander abgefragt.
  2. Live-Strom (Yahoo-WebSocket): jede Kursänderung nach etwa 2 Sekunden. Sie schreibt die laufende
     Kerze fort, damit Stop, Ziel und Einstieg sofort geprüft werden können.

Fällt der Strom aus, geht es mit häufigeren Sammelabfragen weiter – niemand merkt es außer dem Protokoll.
"""
from __future__ import annotations

import base64
import json
import threading
import time
from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

import pandas as pd

from .live_logik import boersenschluss

NEW_YORK, BERLIN = ZoneInfo("America/New_York"), ZoneInfo("Europe/Berlin")
STROM_URL = "wss://streamer.finance.yahoo.com/?version=2"
SPALTEN = ["open", "high", "low", "close", "volume"]
BALKEN = timedelta(minutes=5)
LANG = {60: ("60m", "1mo"), 1440: ("1d", "6mo")}  # Kerzenlänge in Minuten -> Abfrage für alles vor den 5-Minuten-Kerzen
REGULAER = 1  # Handelsphase im Strom: 0 vorbörslich, 1 regulär, 2 nachbörslich, 3/4 über Nacht


def _zone(symbol: str) -> ZoneInfo:
    return BERLIN if symbol.endswith(".DE") or symbol in ("^GDAXI", "^STOXX50E") else NEW_YORK


def rund_um_die_uhr(symbol: str) -> bool:
    """Futures und Krypto: keine feste Börsenzeit, jede Kerze zählt."""
    return symbol.endswith("=F") or symbol.endswith("-USD") or symbol.endswith("=X")


def lade_alle(symbole: list[str], intervall: str = "5m", zeitraum: str = "5d", bereinigt: bool = False) -> dict[str, pd.DataFrame]:
    """Kerzen aller Werte in einer Sammelabfrage (die kurzen mit Vor- und Nachbörse). bereinigt: frühere Kurse um Ausschüttungen
    verringert, für faire Vergleiche über Wochen."""
    import yfinance as yf
    d = yf.download(symbole, period=zeitraum, interval=intervall, group_by="ticker", threads=8, progress=False,
                    auto_adjust=bereinigt, prepost=intervall in ("1m", "5m"))
    if d is None or d.empty:
        return {}
    ergebnis = {}
    for s in symbole:
        try:
            df = d[s] if isinstance(d.columns, pd.MultiIndex) else d
        except KeyError:
            continue
        df = df.rename(columns=str.lower)
        if not set(SPALTEN) <= set(df.columns):
            continue
        df = df[SPALTEN].dropna(subset=["close"]).astype(float)
        if df.empty:
            continue
        df["volume"] = df["volume"].fillna(0)
        index = df.index if df.index.tz is not None else df.index.tz_localize(_zone(s) if intervall.endswith("d") else "UTC")
        df.index = index.tz_convert(_zone(s))
        ergebnis[s] = df[~df.index.duplicated(keep="last")]
    return ergebnis


def nur_regulaer(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """Nur Kerzen aus dem normalen Börsenhandel (ohne Vor- und Nachbörse, halbe Handelstage beachtet)."""
    if rund_um_die_uhr(symbol) or df.empty:
        return df
    region = "DE" if _zone(symbol) is BERLIN else "US"
    uhr = df.index.hour * 60 + df.index.minute
    auf = 9 * 60 if region == "DE" else 9 * 60 + 30
    schluss = {tag: boersenschluss(region, tag) for tag in set(df.index.date)}
    zu = [schluss[t].hour * 60 + schluss[t].minute if schluss[t] else 0 for t in df.index.date]
    return df[(uhr >= auf) & (uhr < zu)]


def verdichten(df: pd.DataFrame, minuten: int, symbol: str) -> pd.DataFrame:
    """Kerzen zu gleichmäßigen oder längeren zusammenfassen. Stundenkerzen beginnen wie die US-Börse um halb."""
    halb = minuten == 60 and _zone(symbol) is NEW_YORK
    d = df.resample("D" if minuten >= 1440 else f"{minuten}min", offset="30min" if halb else None).agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return d.dropna(subset=["close"])


def _eintragen(kerzen: dict, beginn: datetime, kurs: float) -> None:
    """Ein Live-Kurs schreibt die Kerze ab `beginn` fort: [o, h, l, c]."""
    k = kerzen.setdefault(beginn, [kurs, kurs, kurs, kurs])
    k[1], k[2], k[3] = max(k[1], kurs), min(k[2], kurs), kurs


def live_symbole(cfg: dict) -> list[str]:
    """Alles, was das laufende System beobachtet: die Aktien, die Indizes, die Futures und wofür es Echtzeitkurse gibt."""
    m = cfg["markt"]
    return [s for s in [a["symbol"] for a in cfg["watchlist"]] + [*(m.get("update") or {}).values(), *(m.get("update_vorboerse") or {}).values(),
                                                                *(m.get("echtzeit") or {}).values(), m.get("nasdaq"), m.get("vix"), m.get("us_future"),
                                                                (cfg["live"].get("sprung") or {}).get("markt_symbol")] if s]


class Kursspeicher:
    """Hält die Kerzen aller Werte aktuell. `hole` liefert dasselbe Format wie intraday.lade_intraday."""

    def __init__(self, symbole: list[str], log: Callable[[str], None] = print, laden=lade_alle, strom: bool = True,
                 uhr=lambda: datetime.now(timezone.utc), laden_lang=lade_alle):
        self.symbole = list(dict.fromkeys(symbole))
        self.log, self._uhr = log, uhr
        self._laden = laden
        self._mit_strom = strom
        self._laden_lang = laden_lang           # für die anderen Kerzenlängen im großen Chart der App
        self._lang: dict[int, dict[str, pd.DataFrame]] = {}
        self._lang_heute: tuple = (None, {})    # (Tag, was davon heute schon geladen ist)
        self._lang_tag, self._lang_ab = None, 0.0
        self._minuten: dict[str, tuple[float, pd.DataFrame]] = {}
        self._sperre = threading.RLock()
        self._kerzen: dict[str, pd.DataFrame] = {}
        self._geladen = 0.0          # wann zuletzt eine Sammelabfrage geklappt hat (monotone Uhr)
        self._versuch = 0.0
        self._fehler = 0
        self._ticks: dict[str, deque] = {}      # (Zeit, Kurs) der letzten 20 Minuten
        self._live: dict[str, dict] = {}        # je Wert: {Kerzenbeginn: [o, h, l, c]}
        self._vortag: dict[str, tuple] = {}     # (Datum, offizieller Schlusskurs am Tag davor)
        self._letzter_tick = 0.0
        self._anzahl: Counter = Counter()       # Kursmeldungen je Wert seit dem letzten Protokoll
        self._zweifel: dict[str, float] = {}    # zuletzt verworfener Kurs (bestätigt ihn der nächste, gilt er doch)
        self._ende = threading.Event()
        self._faeden: list[threading.Thread] = []

    # ------------------------------------------------------------ Sammelabfrage
    @property
    def bereit(self) -> bool:
        """Hat eine Sammelabfrage in den letzten 10 Minuten geklappt?"""
        return bool(self._geladen) and time.monotonic() - self._geladen < 600

    def aktualisieren(self, hoechstens_alt: float = 30.0) -> bool:
        """Lädt alle Kerzen neu, wenn die letzte Abfrage älter ist als `hoechstens_alt` Sekunden."""
        jetzt = time.monotonic()
        if self._geladen and jetzt - self._geladen < hoechstens_alt:
            return False
        if self._fehler and jetzt - self._versuch < min(120, 5 * 2 ** self._fehler):
            return False  # nach Fehlern Abstand halten, sonst sperrt Yahoo uns aus
        self._versuch = jetzt
        try:
            neu = self._laden(self.symbole)
        except Exception as e:  # yfinance wirft sehr unterschiedliche Fehler
            neu = {}
            self.log(f"Kurse: Sammelabfrage fehlgeschlagen ({type(e).__name__}: {str(e)[:120]})")
        if not neu:
            self._fehler += 1
            return False
        if not self._geladen and (fehlen := [s for s in self.symbole if s not in neu]):
            # Beim Start stolpert yfinance über seine eigene Datenbank („database is locked“). Die Wache fragt nur einmal: Sonst fehlte stundenlang ein Chart
            try:
                neu = {**neu, **self._laden(fehlen)}
            except Exception as e:
                self.log(f"Kurse: zweiter Versuch fehlgeschlagen ({type(e).__name__}: {str(e)[:120]})")
            if fehlen := [s for s in fehlen if s not in neu]:
                self.log(f"Kurse: ohne Daten: {', '.join(fehlen)}")
        with self._sperre:
            self._kerzen.update(neu)
            self._geladen, self._fehler = time.monotonic(), 0
            for s, df in neu.items():  # ältere Live-Kerzen sind jetzt in den geladenen enthalten
                letzte = df.index[-1].to_pydatetime()
                self._live[s] = {z: k for z, k in self._live.get(s, {}).items() if z >= letzte}
        return True

    # ------------------------------------------------------------ Andere Kerzenlängen (großer Chart der App)
    def lange_laden(self) -> None:
        """Stunden- und Tageskerzen: einmal am Tag genügt, die letzten Tage kommen aus den laufenden 5-Minuten-Kerzen.
        Beim Start stolpern oft einzelne Aktien: Die werden sofort noch einmal geholt, notfalls in 10 Minuten wieder."""
        heute = self._uhr().date()
        if self._lang_tag == heute or time.monotonic() < self._lang_ab:
            return
        self._lang_ab = time.monotonic() + 600
        if self._lang_heute[0] != heute:
            self._lang_heute = (heute, {minuten: {} for minuten in LANG})
        da, aktien = self._lang_heute[1], [s for s in self.symbole if not s.startswith("^") and not rund_um_die_uhr(s)]
        grund = ""
        try:
            for minuten in (*LANG, *LANG):
                if offen := [s for s in aktien if s not in da[minuten]]:
                    da[minuten].update(self._laden_lang(offen, *LANG[minuten]))
        except Exception as e:  # yfinance wirft sehr unterschiedliche Fehler
            grund = f" ({type(e).__name__}: {str(e)[:120]})"
        self._lang = {minuten: {**self._lang.get(minuten, {}), **da[minuten]} for minuten in LANG}
        if fehlen := sorted({s for s in aktien for minuten in LANG if s not in da[minuten]}):
            self.log(f"Kurse: Stunden- und Tageskerzen fehlen noch bei {', '.join(fehlen)}{grund}")
        else:
            self._lang_tag = heute

    def reihe(self, symbol: str, minuten: int) -> pd.DataFrame | None:
        """Kerzen mit 15 Minuten, 1 Stunde oder 1 Tag Länge. Die letzte ist immer aktuell, deshalb zählen heute auch Vor- und Nachbörse."""
        teile = self.hole(symbol, vorboerse=True)
        if teile is None:
            return None
        df, handel = teile[0], nur_regulaer(teile[0], symbol)
        if minuten < 1440:
            heute = df.index[-1].date()
            handel = pd.concat([handel[handel.index.date < heute], df[df.index.date == heute]])
        neu = verdichten(handel, minuten, symbol)
        alt = self._lang.get(minuten, {}).get(symbol)
        if alt is None or neu.empty:
            return neu
        if minuten >= 1440:
            neu = neu.iloc[-1:]  # bis gestern zählt der amtliche Tageskurs
        return pd.concat([alt[alt.index < neu.index[0]], neu])

    def minutenkerzen(self, symbol: str) -> pd.DataFrame | None:
        """1-Minuten-Kerzen mit Vor- und Nachbörse. Erst wenn sie jemand sehen will, und höchstens alle 20 Sekunden neu.
        Die letzten Minuten kommen aus dem Strom: Zwischen 2 und 10 Uhr gibt es nur ihn, Yahoos Kerzen enden um 2 Uhr."""
        zeit, df = self._minuten.get(symbol, (-1e9, None))
        if time.monotonic() - zeit > 20:
            try:
                neu = self._laden_lang([symbol], "1m", "2d").get(symbol)
            except Exception as e:  # dann die von vorhin
                self.log(f"Kurse: 1-Minuten-Kerzen {symbol} fehlen ({type(e).__name__}: {str(e)[:120]})")
                neu = None
            if neu is not None:
                df = verdichten(neu, 1, symbol)  # Yahoos letzte Kerze beginnt mitten in der Minute
                self._minuten[symbol] = (time.monotonic(), df)
        if df is None:
            return None
        live: dict = {}
        with self._sperre:
            for zeit, kurs in self._ticks.get(symbol, ()):
                _eintragen(live, zeit.replace(second=0, microsecond=0), kurs)
        return self._mit_live(df, live)

    # ------------------------------------------------------------ Live-Strom
    def starten(self, takt: float = 20.0) -> None:
        """Hält die Kurse im Hintergrund aktuell: Sammelabfrage alle `takt` Sekunden, dazwischen der Strom."""
        if self._faeden:
            return
        self.aktualisieren()
        aufgaben = [("kursabfrage", lambda: self._nachladen(takt))]
        if self._mit_strom:
            aufgaben.append(("kursstrom", self._strom))
        for name, ziel in aufgaben:
            faden = threading.Thread(target=ziel, name=name, daemon=True)
            faden.start()
            self._faeden.append(faden)

    def _nachladen(self, takt: float) -> None:
        protokoll = time.monotonic() + 1800
        while not self._ende.wait(1.0):
            # Läuft der Strom, reichen seltenere Abfragen (für Volumen und vollständige Kerzen)
            self.aktualisieren(takt * 1.5 if self.live else takt)
            self.lange_laden()
            if time.monotonic() >= protokoll:
                protokoll += 1800
                self.log(self.strom_text())

    def strom_text(self) -> str:
        """Fürs Protokoll: wie viele Live-Kurse je Wert seit dem letzten Mal kamen, und welche Werte gar keine liefern."""
        with self._sperre:
            anzahl, self._anzahl = self._anzahl, Counter()
        ohne = [s for s in self.symbole if not anzahl[s]]
        return "Live-Strom, Kurse je Wert: " + " · ".join([f"{s} {n}" for s, n in anzahl.most_common()] + ([f"keine: {', '.join(ohne)}"] if ohne else []))

    def beenden(self) -> None:
        self._ende.set()

    @property
    def live(self) -> bool:
        """Kam in der letzten Minute etwas über den Live-Strom?"""
        return bool(self._letzter_tick) and time.monotonic() - self._letzter_tick < 60

    def _strom(self) -> None:
        try:
            from websockets.sync.client import connect
            from yfinance.pricing_pb2 import PricingData
        except ImportError as e:
            self.log(f"Live-Strom nicht möglich ({e}) – es geht mit Abfragen weiter.")
            return
        pause = 2.0
        while not self._ende.is_set():
            try:
                with connect(STROM_URL, open_timeout=15, close_timeout=3) as ws:
                    abo = json.dumps({"subscribe": self.symbole})
                    ws.send(abo)
                    erneut = time.monotonic() + 15
                    self.log(f"Live-Strom verbunden ({len(self.symbole)} Werte)")
                    while not self._ende.is_set():
                        if time.monotonic() >= erneut:  # Yahoo erwartet das Abo regelmäßig
                            ws.send(abo)
                            erneut = time.monotonic() + 15
                        try:
                            roh = ws.recv(timeout=5)
                        except TimeoutError:
                            continue
                        p = PricingData()
                        p.ParseFromString(base64.b64decode(json.loads(roh).get("message", "")))
                        self.neuer_kurs(p.id, p.price, datetime.fromtimestamp(p.time / 1000, timezone.utc),
                                        p.market_hours, p.change)
                        pause = 2.0
            except Exception as e:  # Verbindung weg: neu verbinden, zwischendurch laufen die Abfragen weiter
                if not self._ende.is_set():
                    self.log(f"Live-Strom unterbrochen ({type(e).__name__}) – neuer Versuch in {pause:.0f} s")
            self._ende.wait(pause)
            pause = min(60.0, pause * 2)

    def neuer_kurs(self, symbol: str, kurs: float, zeit: datetime, phase: int = REGULAER, aenderung: float = 0.0) -> None:
        """Eine Kursmeldung aus dem Strom: laufende 5-Minuten-Kerze fortschreiben."""
        if symbol not in self.symbole or not kurs or kurs <= 0:
            return
        zeit = zeit.astimezone(_zone(symbol))
        if abs((self._uhr() - zeit).total_seconds()) > 300:
            return  # alte Meldung (z. B. der letzte Kurs von gestern direkt nach dem Verbinden)
        beginn = zeit.replace(minute=zeit.minute - zeit.minute % 5, second=0, microsecond=0)
        with self._sperre:
            alt = self._ticks.get(symbol)
            if alt and not 0.7 < kurs / alt[-1][1] < 1.4:
                zweifel, self._zweifel[symbol] = self._zweifel.get(symbol), kurs
                if not zweifel or not 0.95 < kurs / zweifel < 1.05:
                    return  # Ausreißer – außer der nächste Kurs bestätigt ihn
            self._letzter_tick = time.monotonic()
            self._anzahl[symbol] += 1
            _eintragen(self._live.setdefault(symbol, {}), beginn, kurs)
            q = self._ticks.setdefault(symbol, deque())
            q.append((zeit, kurs))
            while q and zeit - q[0][0] > timedelta(minutes=20):
                q.popleft()
            if phase == REGULAER and aenderung and not rund_um_die_uhr(symbol):
                self._vortag[symbol] = (zeit.date(), kurs - aenderung)

    # ------------------------------------------------------------ Abfragen
    def hole(self, symbol: str, vorboerse: bool = False) -> tuple[pd.DataFrame, dict] | None:
        """(Kerzen, Angaben) wie lade_intraday – oder None, wenn es (noch) keine frischen Daten gibt."""
        with self._sperre:
            df = self._kerzen.get(symbol)
            if df is None or not self.bereit:
                return None
            live = {z: list(k) for z, k in self._live.get(symbol, {}).items()}
            vortag = self._vortag.get(symbol)
        if live:
            df = self._mit_live(df, live)
        if not vorboerse:
            df = nur_regulaer(df, symbol)
        if df.empty:
            return None
        heute = df.index[-1].date()
        frueher = df[df.index.date < heute]
        if not vorboerse or rund_um_die_uhr(symbol):
            basis = frueher
        else:
            basis = nur_regulaer(frueher, symbol)
        schluss = float(basis["close"].iloc[-1]) if not basis.empty else float(df["open"].iloc[0])
        if vortag and vortag[0] == heute and abs(vortag[1] / schluss - 1) < 0.03:
            schluss = vortag[1]  # offizieller Schlusskurs aus dem Live-Strom
        return df, {"vortag": schluss, "kurs": float(df["close"].iloc[-1]), "waehrung": None, "tz": str(df.index.tz)}

    @staticmethod
    def _mit_live(df: pd.DataFrame, live: dict) -> pd.DataFrame:
        letzte = df.index[-1]
        neu = {z: k for z, k in live.items() if z >= letzte}
        if not neu:
            return df
        df = df.copy()
        for z in sorted(neu):
            o, h, l, c = neu[z]
            z = pd.Timestamp(z)
            if z == letzte:
                df.loc[z, ["high", "low", "close"]] = [max(df.at[z, "high"], h), min(df.at[z, "low"], l), c]
            else:
                df.loc[z] = [o, h, l, c, 0.0]
        return df

    def kurs(self, symbol: str) -> tuple[float, datetime] | None:
        """Letzter Kurs aus dem Live-Strom (höchstens 2 Minuten alt) oder None."""
        with self._sperre:
            q = self._ticks.get(symbol)
            if not q:
                return None
            zeit, kurs = q[-1]
        return (kurs, zeit) if self._uhr() - zeit < timedelta(minutes=2) else None

    def verlauf(self, symbol: str, minuten: float) -> list[tuple[datetime, float]]:
        """Alle Live-Kurse der letzten Minuten (für den Sprung-Alarm)."""
        grenze = self._uhr() - timedelta(minutes=minuten)
        with self._sperre:
            return [(z, k) for z, k in self._ticks.get(symbol, ()) if z >= grenze]
