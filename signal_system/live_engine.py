"""Live-Modus: prüft Kurse, Nachrichten und Termine und meldet sich, sobald etwas zu tun ist.

Zwei Takte: `puls` alle paar Sekunden für alles, was eilt (Ausstiege, Einstiege, Kurssprünge, Eilmeldungen,
US-Start – siehe sofort.py), `tick` einmal pro Minute für den Rest. Je nach Uhrzeit:
  1. Tagesbericht (ab 07:45, einmal pro Handelstag)
  2. Vorwarnung vor wichtigen Wirtschaftsdaten (45 Min vorher)
  3. Markt-Schock (Index fällt/steigt stark, VIX springt)
  4. Neue Nachrichten (jede Quelle im eigenen Takt, ab 20 Sekunden)
  5. Offene Papier-Positionen: Knock-out, Stop, Ziel, Einstand, Haltedauer, Zahlen, News
  6. Einstiege: „🟢 JETZT LONG KAUFEN …“, sobald der Tagesverlauf das Signal bestätigt
  7. Abendbilanz (22:15), freitags mit Wochenbilanz und den Terminen der nächsten Woche

Was schon gemeldet wurde, steht in data/live_zustand.json (keine doppelten Meldungen).
"""
from __future__ import annotations

import json
import re
import threading
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from time import monotonic
from typing import Callable, Collection
from zoneinfo import ZoneInfo

import pandas as pd

from . import marktnews, notify, spruenge, statistik
from .alarme import bestaetigt, reaktion
from .bedienung import Bedienung
from .bilder import HOCH, RUNTER, Linie, Marke
from .claude_news import ClaudeAnalyse
from .config import ordner, regionen, schwerpunkt
from .data import KeineDaten, lade_kurse
from .eilnews import NewsGedaechtnis, aehnlich, aktuelle_lage, betroffen, einordnen, einordnungen, serioes
from .indicators import berechne_alle
from .intraday import ausserboerslich, kennzahlen, lade_intraday
from .kalender import Kalender
from .ki import KI
from .live_logik import (einstiegsfenster, fehlt_kurz, feiertag, gesperrt, gruende_kurz, handel_hinweis, handelstag, letzter_us_schluss,
                         markt_offen, pruefe_einstieg, pruefe_position, schlussphase, schlussphase_beginn, us_eroeffnung_berlin, us_schluss_berlin)
from .nachricht import Nachricht
from . import news as _news
from .newsalarm import pruefe_news
from .notify import sende, sende_datei
from .papierdepot import Papierdepot, PapierTrade
from .report import eur, lade_aktuell, pm_eur as _pm_eur, pm_prozent as _pm_prozent, prozent, zahl
from .risikomodell import Risiko, bewerte_risiko
from .risk import Position, berechne_position, skaliere_position, zock_haupt, zock_plan, zock_position
from .sentiment import bewerte_titel
from .sofort import handelsphase, seit_wort, Sofort, termine_titel, uszahlen_seite
from .tageslauf import INDEX_NAMEN, fuehre_tageslauf, lade_kalender, naechster_handelstag, termine_text
from .tiefenanalyse import tiefenanalyse
from .trump import Beitrag
from .zahlenabend import Zahlenabend

BERLIN = ZoneInfo("Europe/Berlin")
WT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
NEW_YORK = ZoneInfo("America/New_York")


BALKEN_MIN = 5
GRUND = {"stop": "Stop", "knockout": "Knock-out", "ziel": "Ziel", "zeit": "Haltedauer",
         "zahlen": "vor Quartalszahlen", "news": "Nachricht", "manuell": "manuell", "liste": "von der Liste genommen",
         "umstellung": "Umstellung auf 50-€-Stil"}

HILFE = """🤖 Befehle
/signale – heutige Signale
/status – offene Positionen, Live-Beobachtung, Pause, KI-Kosten
/bilanz – Bilanz des Papierdepots
/termine – Quartalszahlen und Wirtschaftsdaten (7 Tage)
/aktie SAP – alles zu einer Aktie
/analyse SAP – KI recherchiert jetzt im Web (über dein Claude-Abo)
/risiko – Risiko-Überblick
/bericht – Tagesbericht jetzt neu erstellen
/pause – keine Einstiegs- und News-Meldungen mehr
/weiter – wieder alles melden

Ausstiegs-Alarme für offene Positionen und Markt-Schocks kommen immer."""

STANDARD_ZUSTAND = {
    "datum": "", "tagesbericht": "", "tagesbericht_fehler": 0, "abendbilanz": "", "pause": False,
    "telegram_offset": 0, "befehle_gesetzt": False, "gewarnt": [], "einstiege": {}, "news_sperre": {},
    "news_voll": "", "beobachtet": {}, "begruesst": "", "vorgewarnt": [], "fokus": {},
    "vorgewarnt_um": "", "titel_genannt": [], "sprung": {}, "schlagzeilen": {}, "news_gesendet": [], "news_zeiten": [], "news_gesehen": [],
    "nachsenden": [], "wache": {}, "abend": {}, "statistik": [0, ""], "gruende": [], "uszahlen": {},
}


def grund_text(t: PapierTrade) -> str:
    if t.grund == "zeit" and t.haltetage == 0:
        return "Tagesende"
    return GRUND.get(t.grund, t.grund)


def _hebel(h: float) -> str:
    return f"{h:g}" if h >= 10 else zahl(h, 1)


def _uhrzeit(text: str) -> time:
    h, m = str(text).split(":")
    return time(int(h), int(m))


def zock_vorschlag(atr_anteil: float, lang: bool, kurs: float, waehrung: str, cfg: dict) -> str:
    """Zock-Variante mit sehr hohem Hebel (50x–150x) für Spielgeld, ehrlich vorgerechnet.

    Bei Hebel h liegt die KO-Schwelle nur 1/h vom Kurs entfernt und ist zugleich der Stop.
    Gewählt wird der höchste Hebel, dessen KO-Abstand noch mindestens `min_abstand_atr` der
    typischen Tagesschwankung (ATR) beträgt – sonst der kleinste. Ziel: doppelter KO-Abstand,
    noch am selben Tag schließen."""
    z = cfg.get("live", {}).get("zock") or {}
    if not z.get("aktiv", True):
        return ""
    hebel_liste = sorted(z.get("hebel", [150, 100, 50]), reverse=True)
    min_abstand = float(z.get("min_abstand_atr", 0.3)) * atr_anteil
    hebel = next((h for h in hebel_liste if 1 / h >= min_abstand), hebel_liste[-1])
    abstand = 1 / hebel
    vz = 1 if lang else -1
    ko = kurs * (1 - vz * abstand)
    ziel = kurs * (1 + vz * 2 * abstand)
    einsatz = z.get("einsatz_eur", 10)
    pz = lambda x: f"{x * 100:.1f} %".replace(".", ",")  # noqa: E731 – eine Nachkommastelle
    gewinn = einsatz * 2  # Ziel = doppelter KO-Abstand -> Zertifikat ca. +200 %
    return (f"🎰 Zock-Variante (nur Spielgeld, {eur(einsatz, 0)}): Knock-out {'Long' if lang else 'Short'} "
            f"ca. {hebel}x, KO-Schwelle {'höchstens' if lang else 'mindestens'} {eur(ko, symbol=waehrung)} "
            f"({pz(abstand)} entfernt) · Ziel {eur(ziel, symbol=waehrung)} (≈ +{eur(gewinn, 0)}) · "
            f"heute noch schließen. Die Aktie schwankt im Schnitt {pz(atr_anteil)} am Tag – "
            "der Knock-out (Einsatz weg) ist hier deutlich wahrscheinlicher als das Ziel.")


def produkt_suche(name: str, lang: bool, kurs: float, ko: float, waehrung: str, ko_sicher: float | None = None) -> str:
    """Wie man in Trade Republic unter vielen Knock-outs das passende, günstigste Produkt findet.
    Bereich: von der empfohlenen KO-Schwelle bis zu einer etwas sichereren (Standard: ca. 1/3 weniger Hebel)."""
    abstand = abs(kurs - ko)
    if ko_sicher is None:
        ko_sicher = kurs - abstand * 1.5 if lang else kurs + abstand * 1.5
    h_max, h_min = kurs / abstand, kurs / abs(kurs - ko_sicher)
    hebel = (f"{zahl(h_min, 1)}–{zahl(h_max, 1)}x" if h_max < 20
             else f"{zahl(h_min, 0)}–{zahl(h_max, 0)}x")
    von, bis = (ko_sicher, ko) if lang else (ko, ko_sicher)
    return (f"🔎 Bestes Produkt finden: {name} suchen → Derivate → Knock-out → {'Long' if lang else 'Short'} → "
            f"KO-Schwelle zwischen {eur(von, symbol=waehrung)} und {eur(bis, symbol=waehrung)} "
            f"(Hebel ca. {hebel}). Darunter das mit dem kleinsten Abstand zwischen "
            "Kauf- und Verkaufspreis (Spread) nehmen, „Open End“ bevorzugen. Nie eine KO-Schwelle "
            f"{'über' if lang else 'unter'} {eur(ko, symbol=waehrung)} – sonst fliegt man zu schnell raus.")


class LiveEngine(Sofort, Bedienung, Zahlenabend):
    def __init__(self, cfg: dict, senden: Callable[[str], None] | None = None, kalender: Kalender | None = None,
                 tageslauf: Callable | None = None, log: Callable[[str], None] = print, speicher=None, ticker=None, app=None):
        self.cfg = cfg
        self.ki = KI(cfg)
        self.claude = ClaudeAnalyse(cfg, ki=self.ki)
        self.depot = Papierdepot.lade()
        self._zustand_pfad = ordner("data") / "live_zustand.json"
        self.zustand = self._lade_zustand()
        self._senden = senden
        self._kalender_fest = kalender
        self._kalender: Kalender | None = None
        self._kalender_zeit: datetime | None = None
        self._kalender_neu: Future | None = None
        self._bericht: dict | None = None
        self._bericht_stand: int | None = None
        self._tageslauf = tageslauf or fuehre_tageslauf
        self.log = log
        self.protokoll: list[str] = []
        self.hinweise: list[str] = []
        self._markt_ik: dict[str, dict] = {}
        self.namen = {a["symbol"]: a["name"] for a in cfg["watchlist"]}
        # Nur im Dauerlauf: Live-Kurse, Nachrichten-Ticker, eigene App (siehe sofort.py)
        self.speicher, self.ticker, self.app = speicher, ticker, app
        self._gedaechtnis = NewsGedaechtnis(self.zustand["news_gesendet"])
        self._spruenge: dict[str, dict] = {}   # Handy (leer: alle) -> Aktie -> (Sprung, seit wann, übliche Schwelle)
        self._news_warten: list[dict] = []
        self._grund_offen: dict = {}
        self._news_reaktion: dict = {}   # Aktie oder "_MARKT" -> (Zeit, Bewegung, ohne diese Handys): Nachricht, die schon mit Kursreaktion raus ist
        self._rueckblick: dict = {}      # Antworten für den Überblick zu Aktien im Fokus
        self._zahlen_zeit: dict = {}     # Aktie oder "_MARKT" -> wann zuletzt Zahlen gemeldet wurden
        self._zahlen_thema: tuple | None = None  # (Zeitpunkt, „Kerninflation höher als erwartet“) der letzten US-Zahlen
        self._reif: dict = {}
        self._bald_seit: datetime | None = None
        self._stand_zeit, self._stand_sofort = -1e9, False
        self._kalender_ab, self._kalender_liegt = 0.0, (None, 0.0)  # nächster Versuch, was zuletzt für die App hingelegt wurde und wann
        self._statistik_ab = 0.0
        self._gruppen = statistik.gruppen(cfg)  # Aktie -> (Name ihrer Gruppe, die übrigen darin)
        self._zahlen_spruenge: dict[str, list[list]] | None = None  # so weit ging es nach den letzten Quartalszahlen (siehe spruenge.py)
        self._zahlen_neu: Future | None = None
        self._zahlen_gefragt: datetime | None = None
        self._stimmung: dict | None = None           # wie viel Angst oder Gier an der Börse herrscht (siehe stimmung.py)
        self._stimmung_neu: Future | None = None
        self._stimmung_gefragt: tuple[datetime, str] | None = None
        # Knöpfe unter den ntfy-Meldungen (siehe bedienung.py)
        self.mitleser = None
        self.weckruf = threading.Event()  # gesetzt, sobald jemand getippt hat (in ntfy oder in der App)
        self._tipp_zeit: dict[str, datetime] = {}
        # Eigener Fokus und eigene Käufe je Handy (ebenfalls bedienung.py)
        self._handy = ""  # Kennung des Handys, um das es gerade geht (leer: alle gemeinsam)
        self._auswahl: dict[str, dict | None] = {}   # Handys mit eigenem Fokus
        self._fokus_takte: list[str] = []            # … und die Aktien darin, zu denen Nachrichten schneller kommen
        self._ungespeichert = False
        self._scheine: dict[str, tuple] = {}         # ISIN -> (Zeit, Schein oder warum nicht)
        self._schein_sperren: dict[str, threading.Lock] = {}
        self._gebucht: dict[tuple[str, str], float] = {}  # (Handy, Aktie) -> wann der letzte eigene Kauf oder Verkauf dort angetippt wurde
        self._reddit: tuple | None = None
        self._schein_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="schein")
        self._fokus_anwenden(datetime.now(BERLIN))
        self.nachrichten: list[Nachricht] = []
        # Versand im Hintergrund, damit ein langsamer Dienst die Kursprüfung nicht aufhält
        self._sendepool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ntfy")
        self._app_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="app")
        self._hintergrund = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hintergrund")
        self._sendungen: list[Future] = []
        self._falsches_vergessen()

    # ------------------------------------------------------------ Zustand & Senden
    def _lade_zustand(self) -> dict:
        try:
            gespeichert = json.loads(self._zustand_pfad.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            gespeichert = {}
        return {**json.loads(json.dumps(STANDARD_ZUSTAND)), **gespeichert}

    def speichern(self):
        if self.ticker is not None:  # Wird der Lauf abgebrochen, kommt Gesehenes nicht noch einmal – was noch wartet, schon
            wartet = {x["m"].id for x in self._news_warten}
            self.zustand["news_gesehen"] = [k for k in self.ticker.kennungen() if k not in wartet]
        if self.mitleser is not None:
            self.zustand["knoepfe"] = self.mitleser.stand()
        self._zustand_pfad.write_text(json.dumps(self.zustand, ensure_ascii=False, indent=1), encoding="utf-8")
        self._ungespeichert = False
        self.depot.speichern()
        self.claude.speichern()

    def senden(self, text: str, art: str = "info", **zubehoer):
        """Schickt eine Meldung an alle eingerichteten Wege, innerhalb von _nur_fuer(handy) nur an dieses eine.
        zubehoer: symbol, chart, liste, foto, link, dringend, knoepfe, leise, nur_ntfy, ohne (Handys)."""
        if not text:
            return
        if self._handy:
            self._an_ein_handy(text, art, **zubehoer)
            return
        if art not in ("verkauf", "wache") and not self._fokus_erlaubt(text):
            self.log(f"(Fokus: nicht gesendet) {text.splitlines()[0]}")
            return
        n = Nachricht(text, art, **zubehoer)
        if n.knoepfe is None and self.mitleser is not None:
            n.knoepfe = self._knoepfe_fuer(n)
        self.protokoll.append(text)
        self.nachrichten.append(n)
        self.log(f"--- Nachricht ({art}{', mit Bild' if n.chart or n.liste or n.foto else ''}) ---\n{text}\n")
        if self._senden is not None:
            self._senden(text)
            return
        if self.app is not None and not n.nur_ntfy:
            self._sendungen.append(self._app_pool.submit(self._sicher_senden, self.app.senden, n))
        self._sendungen.append(self._sendepool.submit(self._sicher_senden, self._an_alle, n))
        self._sendungen = [f for f in self._sendungen if not f.done()]
        self._stand_sofort = self._stand_sofort or art in ("kauf", "verkauf")

    def _an_ein_handy(self, text: str, art: str, immer: bool = False, **zubehoer):
        """Meldung zum eigenen Fokus oder Kauf. Das Protokoll auf GitHub ist öffentlich: Dort steht nur, dass es eine gab.
        immer: auch dann als Mitteilung, wenn diese Art auf dem Handy abgeschaltet ist."""
        if self.app is None:
            return
        handy, n = self._handy, Nachricht(text, art, **{k: v for k, v in zubehoer.items() if k not in ("knoepfe", "nur_ntfy", "ohne")})
        self.log(f"--- Nachricht nur an ein Handy ({art}) ---")
        self._sendungen = [f for f in self._sendungen if not f.done()]
        self._sendungen.append(self._app_pool.submit(self._sicher_senden, lambda x: self.app.nur_an(handy, x, immer), n))
        self._ungespeichert = True

    def _an_alle(self, n: Nachricht):
        """Über ntfy (und Telegram). Ist das Tageslimit dieser Adresse verbraucht, übernimmt der nächste Lauf die Meldung (_nachsenden)."""
        if not sende(n, self.cfg) and notify.KONTINGENT.leer:
            self.zustand["nachsenden"] = [*self.zustand["nachsenden"], {"t": n.zeit.isoformat(), "x": n.text, "a": n.art, "s": n.symbol}][-12:]
            self._ungespeichert = True

    def _nachsenden(self, jetzt: datetime):
        """Was der letzte Lauf bei ntfy nicht mehr losgeworden ist. In der eigenen App steht es schon. Nach einer Viertelstunde lohnt es sich nicht mehr,
        außer bei der Wache: Während sie aufpasst, kann ohnehin niemand handeln."""
        if notify.KONTINGENT.leer or not self.zustand["nachsenden"]:
            return
        liste, self.zustand["nachsenden"] = self.zustand["nachsenden"], []
        for x in liste:
            zeit = datetime.fromisoformat(x["t"]).astimezone(BERLIN)
            if jetzt - zeit < timedelta(minutes=180 if x["a"] == "wache" else 15):
                self.senden(f"{x['x']}\n⏱ Von {zeit:%H:%M} Uhr, kommt wegen einer Störung erst jetzt.", art=x["a"], symbol=x["s"], nur_ntfy=True)

    def _sicher_senden(self, weg: Callable, n: Nachricht):
        try:
            weg(n)
        except Exception as e:  # ein Weg darf den anderen nicht stören
            self.log(f"Versand nicht möglich: {type(e).__name__}: {e}")

    def versand_abwarten(self, sekunden: float = 60):
        """Vor dem Ende eines Laufs: warten, bis alles verschickt ist."""
        for f in list(self._sendungen):
            try:
                f.result(timeout=sekunden)
            except TimeoutError:
                self.log("Versand: Zeit abgelaufen, eine Meldung ist vielleicht nicht angekommen.")
        self._sendungen = []

    # ------------------------------------------------------------ Aufräumen
    def _schliessen_still(self, trades: list[PapierTrade], grund: str, jetzt: datetime):
        """Papier-Signale ohne Einzelmeldung zum aktuellen Kurs schließen."""
        for t in trades:
            kurs = t.letzter_kurs or t.einstieg
            try:
                df, _ = lade_intraday(t.symbol)
                kurs = float(df["close"].iloc[-1])
            except (KeineDaten, KeyError, IndexError) as e:
                self.log(f"Aufräumen {t.symbol}: {e} – letzter bekannter Kurs")
            self.depot.schliessen(t, kurs, grund, jetzt, self.cfg)

    def _aufraeumen(self, jetzt: datetime):
        """Werte, die nicht mehr auf der Liste stehen: offene Papier-Signale still schließen
        (zum aktuellen Kurs) und aus der Beobachtung nehmen – sonst kämen weiter Meldungen dazu.
        Im 50-€-Stil außerdem einmalig die alten Signale mit kleinem Hebel über mehrere Tage."""
        liste = {a["symbol"] for a in self.cfg["watchlist"]}
        for sym in [s for s in self.zustand.get("beobachtet", {}) if s not in liste]:
            self.zustand["beobachtet"].pop(sym, None)
        if zock_haupt(self.cfg):
            vorsichtig = [t for t in self.depot.offene() if t.haltetage > 0 and t.symbol in liste]
            if vorsichtig:
                self._schliessen_still(vorsichtig, "umstellung", jetzt)
                teile = [f"{t.name} {t.richtung.title()} {_pm_eur(t.ergebnis_eur)}" for t in vorsichtig[:12]]
                self.senden(f"🔄 Umstellung auf deinen 50-€-Stil: {len(vorsichtig)} alte Papier-Signale mit kleinem "
                            f"Hebel sind geschlossen ({', '.join(teile)}).\n"
                            "Ab jetzt rechnet das Papierdepot nur noch mit 50 € und hohem Hebel, und für diese Aktien "
                            "können wieder neue Kaufsignale kommen. Falls du davon selbst noch etwas hältst: Dazu kommen "
                            "keine Verkaufsmeldungen mehr – bitte selbst im Blick behalten.")
        alt = [t for t in self.depot.offene() if t.symbol not in liste]
        if not alt:
            return
        self._schliessen_still(alt, "liste", jetzt)
        namen = ", ".join(t.name for t in alt[:12]) + (" …" if len(alt) > 12 else "")
        self.senden(f"🧹 Liste verkleinert: ab jetzt nur noch {len(liste)} Werte.\n"
                    f"{len(alt)} ältere Signale zu Aktien, die nicht mehr auf der Liste stehen, sind geschlossen "
                    f"({namen}). Dazu kommen keine Meldungen mehr – falls du davon selbst noch etwas hältst, "
                    "behalte es bitte selbst im Blick.")

    # ------------------------------------------------------------ Fokus-Modus
    def setze_fokus(self, symbole: list[str], minuten: float, jetzt: datetime | None = None,
                    richtung: str = "LONG"):
        """Für eine Weile NUR Meldungen zu bestimmten Werten (z. B. eigene offene Positionen)
        plus regelmäßig ein Zwischenstand und sofortige Warnungen."""
        jetzt = (jetzt or datetime.now(BERLIN)).astimezone(BERLIN)
        namen = {a["symbol"].upper(): a["name"] for a in self.cfg["watchlist"]}
        werte = [{"symbol": x.strip().upper(), "name": namen.get(x.strip().upper(), x.strip().upper())}
                 for x in symbole if x.strip()]
        if not werte:
            return
        bis = jetzt + timedelta(minutes=minuten)
        self.zustand["fokus"] = {"werte": werte, "bis": bis.isoformat(), "richtung": richtung.upper(),
                                 "letzte": "", "lage": {}}
        self.senden(f"🎯 Fokus an bis {bis:%H:%M}: nur noch {' und '.join(w['name'] for w in werte)} "
                    f"({richtung.title()}).\nAlle {int(self.cfg['live'].get('fokus_intervall_minuten', 5))} Minuten ein Zwischenstand, bei Schwäche sofort eine Warnung. "
                    "Alle anderen Signale pausieren so lange.")

    def fokus_aktiv(self, jetzt: datetime | None = None) -> bool:
        f = self.zustand.get("fokus") or {}
        if not f.get("bis"):
            return False
        return (jetzt or datetime.now(BERLIN)) < datetime.fromisoformat(f["bis"])

    def _fokus_erlaubt(self, text: str) -> bool:
        if not self.fokus_aktiv() or text.startswith("🎯") or text.startswith("🚨 Markt-Schock"):
            return True
        for w in self.zustand["fokus"]["werte"]:
            if f"({w['symbol']})" in text or re.search(rf"(?<![\w-]){re.escape(w['name'])}(?![\w-])", text):
                return True
        return False

    def _fokus(self, jetzt: datetime):
        f = self.zustand.get("fokus") or {}
        if not f.get("bis"):
            return
        if jetzt >= datetime.fromisoformat(f["bis"]):
            self.zustand["fokus"] = {}
            self.senden("🎯 Fokus beendet – ab jetzt wieder alle Signale.")
            return
        lang = f.get("richtung", "LONG") == "LONG"
        vz = 1 if lang else -1
        zeilen, warnung = [], False
        for w in f["werte"]:
            ik = self._intraday(w["symbol"], jetzt)
            if ik is None:
                zeilen.append(f"{w['name']}: gerade keine aktuellen Kurse (Börse zu?)")
                continue
            waehrung = "€" if w["symbol"].endswith(".DE") else "$"
            vwap_ok = vz * (ik["kurs"] - ik["vwap"]) > 0
            trend_ok = vz * (ik["ema9"] - ik["ema21"]) > 0
            gegen = vz * (ik["kurs"] - ik["vwap"]) < 0 and vz * (ik["ema9"] - ik["ema21"]) < 0
            lage = "gut" if vwap_ok and trend_ok else "schwach" if gegen else "gemischt"
            alt = f["lage"].get(w["symbol"])
            f["lage"][w["symbol"]] = lage
            if lage == "schwach" and alt != "schwach":
                warnung = True
            z = [f"{'✅' if lage == 'gut' else '⚠️' if lage == 'schwach' else '➖'} {w['name']} "
                 f"{eur(ik['kurs'], symbol=waehrung)} ({_pm_prozent(ik['veraenderung'])} heute)",
                 f"{'✓' if vwap_ok else '✗'} {'über' if vwap_ok else 'unter'} Tagesdurchschnitt "
                 f"{eur(ik['vwap'], symbol=waehrung)} · {'✓' if trend_ok else '✗'} 5-Min-Trend "
                 f"{'aufwärts' if ik['ema9'] > ik['ema21'] else 'abwärts'}",
                 f"Tageshoch {eur(ik['hoch'], symbol=waehrung)} · Tagestief {eur(ik['tief'], symbol=waehrung)}"]
            if lage == "gut":
                z.append(f"→ {'Long' if lang else 'Short'} läuft – drinbleiben, Stop ggf. nachziehen.")
            elif lage == "schwach":
                z.append(f"→ {'Long' if lang else 'Short'} wackelt: Kurs und Trend drehen dagegen. Stop prüfen – "
                         f"oder JETZT {'LONG' if lang else 'SHORT'} VERKAUFEN, um Gewinne zu sichern.")
            else:
                z.append("→ unentschieden – beobachten.")
            zeilen.append("\n".join(z))
        faellig = not f.get("letzte") or jetzt >= datetime.fromisoformat(f["letzte"]) + timedelta(
            minutes=float(self.cfg["live"].get("fokus_intervall_minuten", 5)) - 0.25)
        if zeilen and (faellig or warnung):
            f["letzte"] = jetzt.isoformat()
            kopf = f"🎯 {'⚠️ WARNUNG' if warnung else 'Zwischenstand'} {jetzt:%H:%M}"
            erstes = f["werte"][0]["symbol"]
            self.senden(kopf + "\n\n" + "\n\n".join(zeilen) + f"\n\nFokus bis {datetime.fromisoformat(f['bis']):%H:%M}.",
                        art="alarm" if warnung else "info", symbol=erstes, chart=self._chart(erstes, jetzt))

    def _neuer_tag(self, jetzt: datetime):
        heute = jetzt.date().isoformat()
        if self.zustand["datum"] != heute:
            self.zustand.update(datum=heute, gewarnt=[], einstiege={}, beobachtet={}, tagesbericht_fehler=0,
                                vorgewarnt=[], titel_genannt=[])
            for merk in self.zustand.get("handys", {}).values():
                merk["titel_genannt"] = []
        self.zustand["news_sperre"] = {k: v for k, v in self.zustand["news_sperre"].items()
                                       if datetime.fromisoformat(v["bis"]) > jetzt}

    def kalender(self, jetzt: datetime) -> Kalender:
        if self._kalender_fest is not None:
            return self._kalender_fest
        if self._kalender_neu is not None and self._kalender_neu.done():
            self._kalender, self._kalender_neu = self._kalender_neu.result(), None
        if self._kalender is None:
            self._kalender = Kalender.gespeichert(self.cfg, jetzt)  # sofort, notfalls ein paar Stunden alt
            if self._kalender is None:  # allererster Start
                self._kalender, self._kalender_zeit = lade_kalender(self.cfg, jetzt, self.hinweise), jetzt
        if self._kalender_neu is None and (self._kalender_zeit is None or self._kalender_zeit.date() != jetzt.date()
                                           or jetzt - self._kalender_zeit > timedelta(hours=3)):
            # Auffrischen kann eine Minute dauern: im Hintergrund, damit die Kursprüfung weiterläuft
            self._kalender_neu, self._kalender_zeit = self._hintergrund.submit(lade_kalender, self.cfg, jetzt, self.hinweise), jetzt
        return self._kalender

    def zahlen_spruenge(self, jetzt: datetime) -> dict[str, list[list]]:
        """Wie weit die Aktien nach ihren letzten Quartalszahlen sprangen: sofort das Gemerkte, nachgesehen wird im Hintergrund."""
        if self._zahlen_spruenge is None:
            self._zahlen_spruenge = spruenge.gespeichert()
        if self._zahlen_neu is not None and self._zahlen_neu.done():
            fertig, self._zahlen_neu = self._zahlen_neu, None
            if fehler := fertig.exception():
                self.log(f"Sprünge nach Zahlen: {type(fehler).__name__}")
            else:
                self._zahlen_spruenge = fertig.result()
        if (self._kalender_fest is None and self._zahlen_neu is None
                and (self._zahlen_gefragt is None or jetzt - self._zahlen_gefragt > timedelta(hours=3))):
            self._zahlen_neu, self._zahlen_gefragt = self._hintergrund.submit(spruenge.lade, self.cfg, jetzt, self.log), jetzt
        return self._zahlen_spruenge

    def bericht(self) -> dict | None:
        """Der letzte Tagesbericht (wird oft gebraucht, deshalb nur bei Änderung neu gelesen)."""
        pfad = ordner("ausgabe") / "aktuell.json"
        stand = pfad.stat().st_mtime_ns if pfad.exists() else None
        if stand is None or stand != self._bericht_stand:
            self._bericht, self._bericht_stand = lade_aktuell(), stand
        return self._bericht

    def signale(self, jetzt: datetime) -> list[dict]:
        """Signale aus dem heutigen Tagesbericht (ältere gelten nicht für Einstiege)."""
        daten = self.bericht()
        if not daten:
            return []
        if datetime.fromisoformat(daten["zeit"]).astimezone(BERLIN).date() != jetzt.date():
            return []
        liste = {a["symbol"] for a in self.cfg["watchlist"]}
        return [s for s in daten.get("signale", []) if s["symbol"] in liste]

    def _intraday(self, symbol: str, jetzt: datetime) -> dict | None:
        """Kennzahlen des heutigen Handelstags; None, wenn heute (noch) nicht gehandelt wird."""
        try:
            df, info = lade_intraday(symbol)
        except KeineDaten as e:
            self.log(f"Intraday {symbol}: {e}")
            return None
        df = df[df.index <= jetzt]
        ik = kennzahlen(df, info, self._spanne_minuten())
        if ik is None or ik["datum"] != jetzt.astimezone(df.index.tz).date():
            return None  # Feiertag oder veraltete Daten
        return ik

    # ------------------------------------------------------------ Ein Durchlauf
    def tick(self, jetzt: datetime | None = None) -> list[str]:
        jetzt = (jetzt or datetime.now(BERLIN)).astimezone(BERLIN)
        start = len(self.protokoll)
        self._neuer_tag(jetzt)
        self._fokus_anwenden(jetzt)
        self._markt_ik = {}
        schritte = (self._nachsenden, self._aufraeumen, self._fokus, self._feiertag, self._tagesbericht, self._makro_vorwarnung, self._uszahlen, self._makro_danach, self._markt_check,
                    self._tipps, self._us_eroeffnung, self._fokus_meldungen, self._abend_merken, self._eilnews if self.ticker is not None else self._news, self._zahlen_abend,
                    self._positionen, self._eigene_positionen, self._einstiege, self._marktupdate, self._abendbilanz, self._knoepfe_erklaeren, self._app_stand,
                    self._app_kalender, self._app_statistik)
        if self.nachtschicht(jetzt):  # Es läuft nur noch wegen der Quartalszahlen: Alles andere hat bis morgen Zeit
            schritte = (self._nachsenden, self._tipps, self._eilnews, self._zahlen_abend, self._app_stand, self._app_kalender)
        elif self.fokus_aktiv(jetzt):
            # Fokus: nur die eigenen Werte (jede Minute) und Markt-Schocks – der Rest holt danach auf
            schritte = (self._fokus, self._markt_check)
        self._ausfuehren(schritte, jetzt)
        self.speichern()
        return self.protokoll[start:]

    def puls(self, jetzt: datetime | None = None) -> list[str]:
        """Alle paar Sekunden zwischen den Durchläufen: alles, was nicht warten kann."""
        jetzt = (jetzt or datetime.now(BERLIN)).astimezone(BERLIN)
        start = len(self.protokoll)
        self._fokus_anwenden(jetzt)
        schritte = (self._app_fragen, self._tipps, self._positionen, self._eigene_positionen, self._us_eroeffnung, self._fokus_meldungen,
                    self._kurssprung, self._eilnews, self._zahlen_abend, self._einstiege, self._marktupdate, self._app_stand)
        if self.nachtschicht(jetzt):
            schritte = (self._app_fragen, self._tipps, self._eilnews, self._zahlen_abend, self._app_stand)
        elif self.fokus_aktiv(jetzt):
            schritte = (self._app_fragen, self._tipps, self._positionen, self._eigene_positionen)
        self._ausfuehren(schritte, jetzt)
        if len(self.protokoll) > start or self._ungespeichert:
            self.speichern()
        return self.protokoll[start:]

    def warten(self, sekunden: float) -> None:
        """Bis zum nächsten Puls. Tippt jemand auf einen Knopf, geht es sofort weiter."""
        if self.weckruf.wait(sekunden):
            self.weckruf.clear()  # vor dem Puls: Was währenddessen kommt, weckt noch einmal

    def _ausfuehren(self, schritte: tuple, jetzt: datetime):
        for schritt in schritte:
            beginn = monotonic()
            try:
                schritt(jetzt)
            except Exception as e:  # ein Fehler in einem Schritt soll die anderen nicht aufhalten
                was = type(e).__name__ if self._handy else f"{type(e).__name__}: {e}"  # nichts Privates ins Protokoll
                self.log(f"Fehler in {schritt.__name__}: {was}\n" + "".join(traceback.format_tb(e.__traceback__, limit=-6)))
            if (dauer := monotonic() - beginn) > 3:
                self.log(f"Langsam: {schritt.__name__} hat {dauer:.0f} s gebraucht")

    # 0. Feiertage ----------------------------------------------------
    def _boersenfrei(self, jetzt: datetime) -> str:
        """Name des US-Feiertags, wenn heute keine Börse der Watchlist offen hat – sonst ""."""
        return feiertag("US", jetzt.astimezone(NEW_YORK).date()) if regionen(self.cfg) == {"US"} else ""

    def _feiertag(self, jetzt: datetime):
        name = self._boersenfrei(jetzt)
        if not name or jetzt.hour < 8 or jetzt.weekday() >= 5 or "feiertag" in self.zustand["gewarnt"]:
            return
        self.zustand["gewarnt"].append("feiertag")
        tag = jetzt.date() + timedelta(days=1)
        while not handelstag("US", tag):
            tag += timedelta(days=1)
        self.senden(f"🏖 Heute ist Börsenfeiertag in den USA ({name})\nDie Aktien werden nicht gehandelt, deshalb kommen heute "
                    f"keine Signale. Weiter geht es am {WT[tag.weekday()]} {tag:%d.%m.}")

    # 1. Tagesbericht ------------------------------------------------
    def _tagesbericht(self, jetzt: datetime):
        z = self.zustand
        if (jetzt.weekday() >= 5 or z["tagesbericht"] == jetzt.date().isoformat() or self._boersenfrei(jetzt)
                or jetzt.time() < _uhrzeit(self.cfg["live"]["tagesbericht_uhrzeit"])):
            return
        self.erstelle_tagesbericht(jetzt)

    def erstelle_tagesbericht(self, jetzt: datetime | None = None):
        jetzt = (jetzt or datetime.now(BERLIN)).astimezone(BERLIN)
        z = self.zustand
        try:
            erg = self._tageslauf(self.cfg, telegram=False, ki=self.ki, claude=self.claude, live=True,
                                  ausgabe=self.log, zeit=jetzt)
        except Exception as e:
            z["tagesbericht_fehler"] += 1
            if z["tagesbericht_fehler"] >= 3:
                z["tagesbericht"] = jetzt.date().isoformat()
                self.senden(f"⚠️ Tagesbericht heute nicht möglich ({type(e).__name__}: {str(e)[:150]}). "
                            "Ohne Tagesbericht meldet der Live-Modus keine Einstiege.")
            raise
        z["tagesbericht"] = jetzt.date().isoformat()
        if erg is None:
            self.senden("⚠️ Tagesbericht: keine Aktie konnte bewertet werden (Kursdaten nicht abrufbar?).")
            return
        self.senden(self._mit_nacht(erg.telegram, jetzt), art="bericht", liste=self._uebersicht(jetzt, "Guten Morgen"))
        if self._senden is None:
            sende_datei(erg.pfade["html"], "Ausführlicher Bericht – im Browser öffnen", self.cfg)
        try:
            self.senden(self.fahrplan_text(jetzt), art="bericht")
        except Exception as e:  # der Fahrplan ist Zugabe, der Bericht ist schon raus
            self.log(f"Fahrplan nicht möglich: {e}")

    def _mit_nacht(self, text: str, jetzt: datetime) -> str:
        """Der Bericht rechnet mit den Schlusskursen von gestern. Ganz oben steht deshalb, was seitdem passiert ist."""
        try:
            nacht = self._nacht_zeilen(jetzt)
        except Exception as e:  # ist Zugabe, der Bericht geht vor
            self.log(f"Überblick der Nacht: {type(e).__name__}: {e}")
            return text
        kopf = text.split("\n", 2)
        return "\n".join([*kopf[:2], "", *nacht, *kopf[2:]]) if nacht and len(kopf) == 3 else text

    def _nacht_zeilen(self, jetzt: datetime, anzahl: int = 3) -> list[str]:
        """Seit dem letzten US-Schluss: Leitmärkte, die größten Bewegungen, Kandidaten im Gegenwind, wichtige Nachrichten."""
        z = []
        if werte := self._futures_werte(jetzt):
            z.append("🌙 Seit US-Schluss: " + " · ".join(werte))
        grenze = float(self.cfg["live"].get("vorboerse_grenze_prozent", 0.5)) / 100
        gross = [b for b in self._bewegt() if abs(b[2]) >= grenze]
        if gross:
            z.append("Am stärksten bewegt: " + " · ".join(f"{n} {_pm_prozent(v)}" for _, n, v in gross[:5]))
        lage = {sym: v for sym, _, v in gross}
        dagegen = [f"{s['name']} {s['_richtung'].title()} ({_pm_prozent(lage[s['symbol']])})" for s in self._live_kandidaten(self.signale(jetzt) or [])
                   if s["symbol"] in lage and (lage[s["symbol"]] > 0) != (s["_richtung"] == "LONG")]
        if dagegen:
            z.append("✗ Läuft gerade gegen das Signal: " + ", ".join(dagegen[:5]))
        if self.ticker is not None:
            stunden = min(72.0, (jetzt - letzter_us_schluss(jetzt)).total_seconds() / 3600)
            news = [x for x in aktuelle_lage(self.ticker.quellen, self.cfg["watchlist"], stunden, 1, jetzt=jetzt) if x[2].wirkung]
            rang = {sym: i for i, sym in enumerate(lage)}
            news.sort(key=lambda x: rang.get(x[0], len(rang)))  # zuerst die Gründe für die größten Bewegungen
            z += [self._news_zeile(sym, m, e, jetzt) for sym, m, e in news[:anzahl]]
        return z

    # 2. Wirtschaftstermine ------------------------------------------
    def _makro_vorwarnung(self, jetzt: datetime):
        """Vorher eine Warnung mit allen Zahlen dieser Uhrzeit, rund um den Termin fragt der Ticker seine Quellen öfter."""
        vorlauf = self.cfg["live"].get("makro_vorwarnung_minuten", 45)
        sperre = timedelta(minutes=self.cfg.get("termine", {}).get("makro_sperre_minuten", 30))
        for zp, termine in self._makro_termine(jetzt).items():
            sekunden, schluessel = (zp - jetzt).total_seconds(), f"makro|{zp.isoformat()}"
            if self.ticker is not None and -240 < sekunden <= 200:
                self.ticker.termin(sekunden, " ".join(t.titel for t in termine if t.land == "USD"))
            if not 0 < sekunden <= vorlauf * 60 or schluessel in self.zustand["gewarnt"]:
                continue
            self.zustand["gewarnt"].append(schluessel)
            titel, punkte = termine_titel(self._makro_termine(jetzt, alle=True)[zp])
            z = [f"⏰ In {round(sekunden / 60)} Min ({zp:%H:%M} Uhr): {titel}", *punkte]
            if any("nflation" in t.titel or "Erzeugerpreise" in t.titel for t in termine):
                z.append("Inflation über der Prognose ist meist schlecht für Tech-Aktien, darunter meist gut.")
            z.append("Die Kurse können dann in Sekunden springen, auch durch einen Knock-out.")
            if "DE" in regionen(self.cfg) or zp + sperre > us_eroeffnung_berlin(jetzt):
                z.append(f"Von {zp - sperre:%H:%M} bis {zp + sperre:%H:%M} kommen keine neuen Kaufsignale.")
            if offen := self.depot.offene():
                z.append("Offene Positionen: " + ", ".join(f"{p.name} {p.richtung.title()}" for p in offen) + " – Stops prüfen.")
            self.senden("\n".join(z), chart=self._chart(self._markt_symbol(jetzt), jetzt), daten=uszahlen_seite(zp, termine))

    def _makro_danach(self, jetzt: datetime):
        """Drei Minuten nach wichtigen Zahlen: Wie kommen sie an? Hat keine Quelle die Werte geliefert, sagt es wenigstens der Kurs."""
        for zp, termine in self._makro_termine(jetzt).items():
            schluessel = f"danach|{zp.isoformat()}"
            if not 180 <= (jetzt - zp).total_seconds() <= 900 or schluessel in self.zustand["gewarnt"]:
                continue
            self.zustand["gewarnt"].append(schluessel)
            if all("Rede" in t.titel or "konferenz" in t.titel for t in termine):
                continue
            gemeldet = any(e["symbol"] == "_MARKT" and e["klasse"] in (marktnews.DATEN, "Zinsentscheid") and datetime.fromisoformat(e["zeit"]) >= zp
                           for e in self.zustand["news_gesendet"])
            symbol = self._markt_symbol(jetzt)
            kerzen = self._kerzen(symbol, jetzt)
            r = reaktion(kerzen[0], zp) if kerzen else None
            if r is None:
                continue
            klar, erzaehlt = bestaetigt(r, 2, self._atr(symbol, jetzt)), self._news_reaktion.get("_MARKT")
            if (gemeldet and not klar) or (erzaehlt and erzaehlt[0] >= zp and erzaehlt[1] * r > 0 and abs(r) < 1.5 * abs(erzaehlt[1])):
                continue  # nichts Neues: keine Reaktion, oder sie stand schon in einer Meldung
            aktien = sorted(((a["name"], x) for a in self.cfg["watchlist"] if a.get("region") == "US"
                             and (x := self._bewegung_seit(a["symbol"], (jetzt - zp).total_seconds() / 60)) is not None and x * r > 0), key=lambda x: -abs(x[1]))
            worauf = "den Zinsentscheid" if any("Zinsentscheid" in t.titel for t in termine) else "die US-Zahlen"
            z = [f"🌍 {'Gute' if r > 0 else 'Schlechte'} Reaktion auf {worauf} von {zp:%H:%M}: Nasdaq {_pm_prozent(r)}" if gemeldet else
                 f"🌍 Die Zahlen von {zp:%H:%M} sind raus: " + ", ".join(t.titel.removeprefix("USA: ") for t in termine)]
            if not gemeldet:
                lage = ("nimmt sie gut auf" if r > 0 else "nimmt sie schlecht auf") if klar else "reagiert bisher kaum"
                z.append(f"Der Markt {lage}: Nasdaq seitdem {_pm_prozent(r)}")
            if klar and aktien:
                z.append("Am stärksten: " + " · ".join(f"{n} {_pm_prozent(x)}" for n, x in aktien[:5]))
            if not gemeldet:
                z.append("Die genauen Werte habe ich noch nicht. Sie kommen, sobald eine Quelle sie meldet.")
            self.senden("\n".join(z), art="news", chart=self._chart(symbol, jetzt, marken=[Marke(zp, f"Zahlen {zp:%H:%M}")]), daten=uszahlen_seite(zp, termine))

    # 3a. US-Eröffnung (meist 15:30 Uhr) ------------------------------
    def _us_eroeffnung(self, jetzt: datetime):
        """Die Nasdaq-/NYSE-Eröffnung bewegt auch deutsche Aktien. Vorher: Ausblick über den
        Nasdaq 100, danach: wie der Start gelaufen ist. Einstiegs-Pause rund um die Eröffnung
        und der US-Markt als zusätzlicher Filter für deutsche Aktien stehen in _einstiege."""
        if not handelstag("US", jetzt.astimezone(NEW_YORK).date()):
            return
        auf = us_eroeffnung_berlin(jetzt)
        gewarnt = self.zustand["gewarnt"]
        minuten = (jetzt - auf).total_seconds() / 60
        if 2 <= minuten < 60 and "us|kurse" not in gewarnt:
            gewarnt.append("us|kurse")
            self._stand_sofort = True  # jetzt stehen die Eröffnungskurse fest: gleich an die App, für „Seit dem Start“
        if -float(self.cfg["live"].get("us_vorab_minuten", 15)) <= minuten < 0 and "us|vorab" not in gewarnt:
            gewarnt.append("us|vorab")
            self.senden(self._us_vorab_text(jetzt, auf), art="start", liste=self._uebersicht(jetzt, "Vor dem US-Start"), daten=self._boersenzeiten(jetzt))
        elif 1 <= minuten < 60 and "us|start" not in gewarnt:
            ik = self._intraday(self.cfg["markt"]["indizes"].get("US", "^GSPC"), jetzt)
            if ik is None:
                return
            us = [a for a in self.cfg["watchlist"] if a.get("region") == "US"]
            aktien = [(a["name"], x["veraenderung"]) for a in us if (x := self._intraday(a["symbol"], jetzt))]
            if minuten < 5 and len(aktien) < 0.8 * len(us):
                return  # noch nicht alle eröffnet – gleich noch einmal
            gewarnt.append("us|start")
            sym = self.cfg["markt"].get("nasdaq", "^IXIC")
            nasdaq = self._intraday(sym, jetzt) if sym else None
            self.senden(self._us_start_text(auf, ik, nasdaq, aktien), art="start",
                        liste=self._uebersicht(jetzt, "So startet die US-Börse"), daten=self._boersenzeiten(jetzt))

    # ------------------------------------------------------------ Börsenstart der Schwerpunkt-Werte
    def _start_einstellung(self, jetzt: datetime) -> tuple[dict, dict, float] | None:
        """(Schwerpunkt, Einstellungen, Minuten seit US-Start) – nur an Tagen mit `schwerpunkt.boersenstart`."""
        sp = self._schwerpunkt(jetzt)
        bs = (sp or {}).get("boersenstart")
        if not sp or not bs or not handelstag("US", jetzt.astimezone(NEW_YORK).date()):
            return None
        return sp, bs, (jetzt - us_eroeffnung_berlin(jetzt)).total_seconds() / 60

    def _start_zustand(self, jetzt: datetime) -> dict:
        merk = self._merkzettel()
        z = merk.get("boersenstart") or {}
        if z.get("datum") != jetzt.date().isoformat():
            z = {"datum": jetzt.date().isoformat(), "vorab": False, "takt": -1}
        merk["boersenstart"] = z
        return z

    @staticmethod
    def _start_stufe(bs: dict, minuten: float) -> int:
        """Nummer des Zwischenstands, der jetzt dran ist: in der ersten Stunde im engen Takt, danach im weiten."""
        takt, bis, danach = max(1.0, float(bs.get("takt_minuten", 5))), float(bs.get("bis_minuten", 60)), float(bs.get("danach_minuten") or 0)
        return int(minuten // danach * danach // takt) if danach and minuten >= bis + takt else int(minuten // takt)

    def _boersenstart(self, jetzt: datetime):
        """Für die Werte des Schwerpunkts rund um den US-Start: kurz vorher ein Überblick (vorbörslich, mit den wichtigsten
        Nachrichten), direkt zum Start wie sie eröffnen und danach im festen Takt (z. B. 15:35, 15:40 …) ein Zwischenstand mit neuen
        Schlagzeilen – ab dem Ende der ersten 30 Minuten mit den Kursen, ab denen ein Kaufsignal kommen kann.
        Mit `danach_minuten` geht es bis zum Börsenschluss weiter, nur seltener. Zur vollen Stunde reicht das Marktupdate."""
        e = self._start_einstellung(jetzt)
        if not e:
            return
        sp, bs, minuten = e
        takt, z, auf = max(1.0, float(bs.get("takt_minuten", 5))), self._start_zustand(jetzt), us_eroeffnung_berlin(jetzt)
        if -float(bs.get("vorher_minuten", 10)) <= minuten < 0:
            if not z["vorab"]:
                z["vorab"] = True
                self.senden(self._start_vorab_text(jetzt, auf, sp, takt), art="start", symbol=sp["symbole"][0], **self._fokus_charts(sp["symbole"], jetzt),
                            **self._ohne_eigene())
            return
        bis, danach = float(bs.get("bis_minuten", 60)), float(bs.get("danach_minuten") or 0)
        spaeter = minuten >= bis + takt
        if minuten < 0 or (minuten >= bis + 1 and not (spaeter and danach and handelsphase(jetzt) == "offen")):
            return
        if minuten < float(bs.get("start_ab_minuten", 2)):
            return  # die allerersten Kurse sind oft noch vorbörslich – den offiziellen Eröffnungskurs abwarten
        stufe = self._start_stufe(bs, minuten)
        if stufe <= z["takt"]:
            return
        if (auf + timedelta(minutes=stufe * takt)).minute == 0 and jetzt.hour in self.cfg["live"].get("marktupdate_stunden", []):
            z["takt"] = stufe  # steht alles im Marktupdate, das im selben Moment kommt
            return
        mit_kauf = self._mit_kauf() if stufe > 0 else []
        if self._handy in mit_kauf:
            z["takt"] = stufe  # steht im Stand zum eigenen Kauf, der genauso oft kommt (_staende_melden): eine Meldung statt zwei
            return
        text = self._start_text(jetzt, auf, sp, takt, erste=z["takt"] < 0 and stufe == 0, rueckblick=65 if spaeter else 25)
        if text:  # ohne Kurse (Daten kommen ein paar Minuten verzögert) beim nächsten Durchlauf erneut
            z["takt"] = stufe
            self.senden(text, art="start", symbol=sp["symbole"][0], **self._fokus_charts(sp["symbole"], jetzt), **self._ohne_eigene(*mit_kauf))

    def _fokus_charts(self, symbole: list[str], jetzt: datetime) -> dict:
        """Die Charts der Aktien des Tages, bei zweien beide in einem Bild."""
        charts = [c for s in symbole[:2] if (c := self._chart(s, jetzt, linien=self._ausloeser_linien(s, jetzt)))]
        return {"chart": charts[0], "weitere": charts[1:]} if charts else {}

    def _fokus_name(self, sp: dict) -> str:
        """Bei ein, zwei Aktien sagen ihre Namen mehr als „Dein Fokus“."""
        return " und ".join(self.namen.get(s, s) for s in sp["symbole"]) if len(sp["symbole"]) <= 2 else sp["name"]

    def _fokus_zugang(self, jetzt: datetime):
        """Eine Aktie kommt mitten am Tag dazu: sofort ihr Stand und die Nachrichten von heute, nicht erst beim nächsten Zwischenstand."""
        sp, heute, merk = self._schwerpunkt(jetzt), jetzt.date().isoformat(), self._merkzettel()
        if not sp:
            return
        if merk is self.zustand:
            bekannt = sorted({e["symbol"] for e in merk.get("fokus_gezeigt", [])}) or sp["symbole"]
        else:  # auf diesem Handy galt bis eben der gemeinsame Fokus
            bekannt = (schwerpunkt(self.cfg, jetzt.date()) or {"symbole": []})["symbole"]
        alt = merk.get("fokus_aktien") or {"datum": heute, "aktien": bekannt}
        # Der Tag läuft schon (Tagesbericht ist raus), aber einen Fokus gab es heute noch nicht: Dann ist er auch neu
        laeuft = alt["datum"] == heute or self.zustand.get("tagesbericht") == heute
        neu = [s for s in sp["symbole"] if s not in alt["aktien"]] if laeuft else []
        if neu and handelsphase(jetzt) != "zu":
            text = self._fokus_zugang_text(sp, neu, jetzt)
            if not text:
                return  # noch keine Kurse: beim nächsten Durchlauf
            # Wer den Stern gerade selbst angetippt hat, schaut ohnehin in die App: kein Klingeln
            selbst = bool(self._handy) and set(neu) <= set(self.app.fokus().get(self._handy, {}).get("dazu", []))
            self.senden(text, art="start", symbol=neu[0], dringend=True, leise=selbst, **self._fokus_charts(neu, jetzt), **self._ohne_eigene())
            e = self._start_einstellung(jetzt)
            if e and len(neu) == len(sp["symbole"]) and e[2] >= float(e[1].get("start_ab_minuten", 2)):  # Den Stand gab es gerade: weiter im Takt
                self._start_zustand(jetzt)["takt"] = self._start_stufe(e[1], e[2])
        merk["fokus_aktien"] = {"datum": heute, "aktien": list(sp["symbole"])}

    def _fokus_zugang_text(self, sp: dict, neu: list[str], jetzt: datetime) -> str | None:
        auf, zeilen = us_eroeffnung_berlin(jetzt), []
        for sym in neu:
            if handelsphase(jetzt) == "offen" and jetzt >= auf + timedelta(minutes=2):
                zeilen += self._fokus_aktie(sym, jetzt, auf) or []
            elif (x := self._ausserboerslich(sym)) and x["frisch"]:
                zeilen.append(f"• {self.namen.get(sym, sym)} {eur(x['kurs'], symbol='$')} ({_pm_prozent(x['veraenderung'])} seit dem letzten US-Schluss)")
        if not zeilen:
            return None
        minuten, bs = (jetzt - auf).total_seconds() / 60, sp.get("boersenstart") or {}
        takt = 0.0 if not bs or minuten < 0 else float(bs.get("takt_minuten", 5) if minuten < float(bs.get("bis_minuten", 60)) else bs.get("danach_minuten") or 0)
        stand = "der Kurs im Stand zu deinem Kauf, " if self._handy in self._mit_kauf() else f"alle {takt:g} Minuten ein Stand, " if takt else ""
        lage = self._fokus_lage({**sp, "symbole": neu}, jetzt, min(72.0, max(4.0, (jetzt - letzter_us_schluss(jetzt)).total_seconds() / 3600)), 4)
        return "\n".join([f"{sp.get('zeichen', '⭐')} Neu im Fokus: {self._fokus_name({**sp, 'symbole': neu})}", *zeilen,
                          *(["Das Wichtigste seit dem letzten US-Schluss:", *lage] if lage else ["📰 Seit dem letzten US-Schluss nichts Wichtiges."]),
                          f"Ab jetzt: {stand}wichtige Nachrichten und Kurssprünge sofort."])

    def _start_vorab_text(self, jetzt: datetime, auf: datetime, sp: dict, takt: float) -> str:
        namen = {a["symbol"]: a["name"] for a in self.cfg["watchlist"]}
        z = [f"⏰ Gleich US-Start ({auf:%H:%M}) – {self._fokus_name(sp)} vorbörslich:"]
        for sym in sp["symbole"]:
            x = self._ausserboerslich(sym)
            if x and x["frisch"]:
                z.append(f"• {namen.get(sym, sym)} {eur(x['kurs'], symbol='$')} ({_pm_prozent(x['veraenderung'])} seit gestern)")
            else:
                z.append(f"• {namen.get(sym, sym)}: noch kein vorbörslicher Kurs")
        werte = self._futures_werte(jetzt)
        if werte:
            z.append("🌍 " + " · ".join(werte) + " seit US-Schluss")
        if lage := self._fokus_lage(sp, jetzt, min(72.0, (jetzt - letzter_us_schluss(jetzt)).total_seconds() / 3600)):
            z += [f"Das Wichtigste zu {self._fokus_name(sp)} seit dem letzten US-Schluss:", *lage]
        else:
            z += [f"📰 {namen.get(sym, sym)}: {titel}" for sym in sp["symbole"] if (titel := self._schlagzeile(sym, jetzt, mit_zeit=True))]
        z.append(f"Um {auf:%H:%M} und danach alle {takt:g} Minuten kommt ein Zwischenstand. Kaufsignale frühestens ab "
                 f"{self._kauf_ab(auf):%H:%M}, wenn der Kurs die Richtung bestätigt.")
        return "\n".join(z)

    def _start_text(self, jetzt: datetime, auf: datetime, sp: dict, takt: float, erste: bool, rueckblick: float = 25) -> str | None:
        namen = {a["symbol"]: a["name"] for a in self.cfg["watchlist"]}
        zeilen, da = [], 0
        for sym in sp["symbole"]:
            stand = self._fokus_aktie(sym, jetzt, auf, erste)
            da += bool(stand)
            zeilen += stand or [f"• {namen.get(sym, sym)}: noch keine Kurse"]
        if not da:
            return None
        ab, werte = self._kauf_ab(auf), []
        for name, sym in {**(sp.get("index") or {}), **(self.cfg["markt"].get("update") or {})}.items():
            ik = self._intraday(sym, jetzt)
            if ik is not None:
                werte.append(f"{name} {_pm_prozent(ik['veraenderung'])}")
        if werte:
            zeilen.append("🌍 " + " · ".join(werte))
        zeilen += self._fokus_neu(sp, jetzt, rueckblick) or ([f"📰 Nichts Neues zu {self._fokus_name(sp)}."] if self.ticker else [])
        if erste:
            z = [f"🔔 US-Start {jetzt:%H:%M} · {self._fokus_name(sp)}:"] + zeilen
            z.append(f"Nächster Zwischenstand um {auf + timedelta(minutes=takt):%H:%M}. Bis {ab:%H:%M} keine Käufe – "
                     "die ersten Minuten sind die wildesten.")
            return "\n".join(z)
        z = [f"📊 Zwischenstand {jetzt:%H:%M} – {self._fokus_name(sp)}"] + zeilen
        stand = self._merkzettel().get("boersenstart") or {}
        if jetzt < ab:
            z.append(f"Kaufsignale frühestens ab {ab:%H:%M}.")
        elif not stand.get("erklaert") and not self._keine_kaeufe_mehr(jetzt):  # einmal am Tag reicht
            stand["erklaert"] = True
            z.append("Steigt der Kurs über die Long-Marke (bzw. fällt unter die Short-Marke) und passt der Rest, "
                     "kommt sofort „🟢 JETZT LONG KAUFEN“ bzw. „🔴 JETZT SHORT KAUFEN“.")
        return "\n".join(z)

    def _fokus_aktie(self, sym: str, jetzt: datetime, auf: datetime, erste: bool = False) -> list[str] | None:
        """Kurs, Richtung und Auslöse-Kurse einer Aktie des Tages (None ohne Kurse)."""
        ik = self._intraday(sym, jetzt)
        if ik is None:
            return None
        n, w = self.namen.get(sym, sym), "€" if sym.endswith(".DE") else "$"
        if erste:
            return [f"• {n} eröffnet bei {eur(ik['eroeffnung'], symbol=w)} ({_pm_prozent(ik['eroeffnung'] / ik['vortag'] - 1)} zu gestern), "
                    f"jetzt {eur(ik['kurs'], symbol=w)}"]
        zeichen, lage = self._richtung_text(ik, (jetzt - auf).total_seconds() / 60)
        z = [f"{zeichen} {n} {eur(ik['kurs'], symbol=w)} · {_pm_prozent(ik['veraenderung'])} heute · seit Eröffnung "
             f"({eur(ik['eroeffnung'], symbol=w)}) {_pm_prozent(ik['kurs'] / ik['eroeffnung'] - 1)} · {lage}"]
        if satz := self._signal_stand(sym, jetzt, ik["kurs"]):
            z.append("   → " + satz)
        elif ik["or_fertig"]:
            z.append("   → " + self._marken_text(sym, ik, w, jetzt))
        return z

    @staticmethod
    def _richtung_text(ik: dict, minuten: float) -> tuple[str, str]:
        """(Zeichen, Worte) zur Richtung im Zwischenstand. In der ersten Viertelstunde zählt nur die Bewegung seit dem Eröffnungskurs:
        Aus zwei, drei Kerzen ist noch kein Trend abzulesen. Winzige Abstände gelten nie als Richtung."""
        if minuten < 15:
            v = ik["kurs"] / ik["eroeffnung"] - 1
            return ("➖", "noch keine klare Richtung") if abs(v) < 0.003 else ("🟢", "bisher aufwärts") if v > 0 else ("🔴", "bisher abwärts")
        abstand, trend = ik["kurs"] / ik["vwap"] - 1, ik["ema9"] - ik["ema21"]
        if abstand > 0.001 and trend > 0:
            return "🟢", "über dem Tagesdurchschnitt, Trend aufwärts"
        if abstand < -0.001 and trend < 0:
            return "🔴", "unter dem Tagesdurchschnitt, Trend abwärts"
        return "➖", "keine klare Richtung"

    def _marken_text(self, sym: str, ik: dict, w: str, jetzt: datetime) -> str:
        """„Long über 184,10 $ · Short unter 179,90 $“ oder nur die Seite, auf der heute ein Kaufsignal kommen kann.
        Ist diese Marke schon durchbrochen, steht hier, was noch fehlt."""
        kann = self._richtungen(sym, jetzt)
        marken = {"LONG": f"Long über {eur(ik['or_hoch'], symbol=w)}", "SHORT": f"Short unter {eur(ik['or_tief'], symbol=w)}"}
        if not kann:
            return "heute kommt hier kein Kaufsignal mehr" if self._nichts_mehr(sym, jetzt) else "gerade kein Kandidat für ein Kaufsignal"
        hoch = ik["kurs"] > ik["or_hoch"]
        durch = "LONG" if hoch else "SHORT" if ik["kurs"] < ik["or_tief"] else ""
        if durch not in kann:
            return " · ".join(marken[r] for r in sorted(kann)) if len(kann) == 2 else f"heute nur {marken[next(iter(kann))]}"
        b = self.zustand.get("beobachtet", {}).get(sym) or {}
        satz = fehlt_kurz(b.get("fehlt") or []) if b.get("richtung") == durch else ""
        return ((f"Über der Long-Marke ({eur(ik['or_hoch'], symbol=w)})" if hoch else f"Unter der Short-Marke ({eur(ik['or_tief'], symbol=w)})")
                + f" · {satz or 'noch kein Kaufsignal'}")

    def _us_vorab_text(self, jetzt: datetime, auf: datetime) -> str:
        gross = [b for b in self._bewegt()[:5] if abs(b[2]) >= 0.005]
        z = [f"🇺🇸 Um {auf:%H:%M} startet die US-Börse: {' · '.join(f'{n} {_pm_prozent(v)}' for _, n, v in gross[:2]) or 'vorbörslich bisher ruhig'}"]
        if hinweis := handel_hinweis(jetzt):
            z.append(hinweis)
        try:
            future = self.cfg["markt"].get("us_future", "NQ=F")
            if not future:
                raise KeineDaten("kein Future eingestellt")
            x = self._ausserboerslich(self._echtzeit(future, jetzt))  # gleiche Grundlage wie im Marktupdate
            if not x or not x["frisch"]:
                raise KeineDaten("kein frischer Kurs")
            v = x["veraenderung"]
            stimmung = ("eher freundlicher Start erwartet" if v > 0.003 else
                        "eher schwacher Start erwartet" if v < -0.003 else "kaum verändert – Richtung offen")
            z.append(f"Nasdaq 100 {_pm_prozent(v)} seit US-Schluss → {stimmung}")
        except (KeineDaten, KeyError, TypeError, ZeroDivisionError):
            z.append("Nasdaq gerade nicht abrufbar.")
        if gross:
            z.append("🌅 Vorbörslich: " + " · ".join(f"{n} {_pm_prozent(v)}" for _, n, v in gross))
        if self.ticker is not None:
            lage = [x for x in aktuelle_lage(self.ticker.quellen, self.cfg["watchlist"], 18, 1, jetzt=jetzt) if x[2].wirkung]
            z += [self._news_zeile(sym, m, e, jetzt) for sym, m, e in lage[:5]]
        if "DE" in regionen(self.cfg):
            z.append(f"• {auf:%H:%M}–{auf + timedelta(minutes=15):%H:%M}: keine neuen Einstiege – die ersten Minuten "
                     "sind die wildesten, auch deutsche Aktien springen dann oft.")
        else:
            z.append(f"• Bis {self._kauf_ab(auf):%H:%M} nur zuschauen – die ersten Minuten sind die wildesten.")
        schluss = us_schluss_berlin(jetzt)
        if schluss and schluss.hour < 21:
            z.append(f"• ⚠️ Heute kurzer Handelstag: Die US-Börsen schließen schon um {schluss:%H:%M}.")
        offen = self.depot.offene()
        if offen:
            z.append("• Offene Positionen im Blick behalten: " + ", ".join(f"{p.name} {p.richtung.title()}" for p in offen))
        us = [f"{s['name']} ({s['_richtung'].title()})" for s in self._live_kandidaten(self.signale(jetzt) or [])
              if s.get("region") == "US"]
        if us:
            z.append(f"• US-Kandidaten ab {self._kauf_ab(auf):%H:%M}: " + ", ".join(us[:8]))
        return "\n".join(z)

    def _kauf_ab(self, auf: datetime) -> datetime:
        """Ab wann nach dem US-Start gekauft wird (erste Minuten = Eröffnungsspanne)."""
        return auf + timedelta(minutes=self._spanne_minuten())

    def _spanne_minuten(self) -> int:
        return int(self.cfg["live"].get("eroeffnungsspanne_minuten", 30))

    def _us_start_text(self, auf: datetime, sp: dict, nasdaq: dict | None, aktien: list[tuple[str, float]] = ()) -> str:
        v = (nasdaq or sp)["veraenderung"]
        teile = [f"S&P 500 {_pm_prozent(sp['veraenderung'])}"]
        if nasdaq:
            teile.insert(0, f"Nasdaq {_pm_prozent(nasdaq['veraenderung'])}")
        grenze = self.cfg["live"]["markt_filter_prozent"] / 100
        if v > grenze:
            fazit = ("Rückenwind für Longs" + (" – auch bei deutschen Aktien" if "DE" in regionen(self.cfg) else "")
                     + ". Shorts jetzt besonders vorsichtig.")
        elif v < -grenze:
            fazit = "Gegenwind für Longs – keine neuen Long-Einstiege, solange die USA so schwach sind. Shorts haben Rückenwind."
        else:
            fazit = "Ruhiger Start, keine klare Richtung – die Einzelsignale zählen."
        z = [f"🇺🇸 US-Start ({auf:%H:%M} Uhr): {' · '.join(teile)} seit gestern"]
        if len(aktien) >= 4:
            sortiert = sorted(aktien, key=lambda x: -x[1])
            vorn, hinten = [x for x in sortiert[:3] if x[1] > 0], [x for x in sortiert[::-1][:3] if x[1] < 0]
            if vorn:
                z.append("📈 Stark: " + " · ".join(f"{n} {_pm_prozent(x)}" for n, x in vorn))
            if hinten:
                z.append("📉 Schwach: " + " · ".join(f"{n} {_pm_prozent(x)}" for n, x in hinten))
        return "\n".join(z + [fazit, f"Kaufsignale gibt es ab {self._kauf_ab(auf):%H:%M} – die ersten Minuten sind die wildesten."])

    # 3. Markt-Schock ------------------------------------------------
    def _markt_check(self, jetzt: datetime):
        lc = self.cfg["live"]
        gewarnt = self.zustand["gewarnt"]
        aktiv = regionen(self.cfg)
        for region, symbol in self.cfg["markt"]["indizes"].items():
            if region not in aktiv or not markt_offen(region, jetzt):
                continue
            ik = self._intraday(symbol, jetzt)
            if ik is None:
                continue
            self._markt_ik[region] = ik
            v = ik["veraenderung"] * 100
            schluessel = f"schock|{region}|{'runter' if v < 0 else 'hoch'}"
            if abs(v) < lc["schock_index_prozent"] or schluessel in gewarnt:
                continue
            gewarnt.append(schluessel)
            name = INDEX_NAMEN.get(symbol, symbol)
            if v < 0:
                text = (f"🚨 Markt-Schock: {name} {_pm_prozent(v / 100)} heute ({zahl(ik['kurs'], 0)} Punkte).\n"
                        "Keine neuen Long-Einstiege, solange der Markt so schwach ist.")
            else:
                text = (f"🚀 Starker Markt: {name} {_pm_prozent(v / 100)} heute.\n"
                        "Shorts besonders vorsichtig – gegen einen so starken Markt verlieren sie oft.")
            betroffen = [p for p in self.depot.offene() if p.region == region
                         and (p.richtung == "LONG") == (v < 0)]
            if betroffen:
                text += "\nBetroffen: " + ", ".join(f"{p.name} {p.richtung.title()}" for p in betroffen) + " – Stop prüfen."
            self.senden(text, art="alarm", chart=self._chart(symbol, jetzt))
        if markt_offen("US", jetzt) and "schock|VIX" not in gewarnt:
            ik = self._intraday(self.cfg["markt"]["vix"], jetzt)
            if ik and ik["veraenderung"] * 100 >= lc["schock_vix_prozent"]:
                gewarnt.append("schock|VIX")
                self.senden(f"😨 Angst steigt: VIX {_pm_prozent(ik['veraenderung'])} heute auf {zahl(ik['kurs'], 1)}.\n"
                            "Märkte nervös – Hebel klein halten, keine überstürzten Einstiege.", art="alarm",
                            chart=self._chart(self.cfg["markt"]["vix"], jetzt))

    # 4. Nachrichten -------------------------------------------------
    def _news(self, jetzt: datetime):
        lc = self.cfg["live"]
        letzte = self.zustand.get("news_voll")
        voll = not letzte or jetzt - datetime.fromisoformat(letzte) >= timedelta(minutes=lc.get("news_voll_minuten", 30))
        positionen = {t.symbol: t.richtung for t in self.depot.offene()}
        aktionen = {s["symbol"]: s["aktion"] for s in self.signale(jetzt) if s["aktion"] != "ABWARTEN"}
        aktionen.update(positionen)
        hinweise: list[str] = []
        alarme, bewertungen = pruefe_news(self.cfg, self.claude, aktionen, modus="voll" if voll else "schnell",
                                          hinweise=hinweise, erster=True, offen=set(positionen))
        if voll:
            self.zustand["news_voll"] = jetzt.isoformat()
        for h in hinweise:
            self.log(h)
        stunden = lc.get("news_sperre_stunden", 6)
        for sym, b in bewertungen.items():
            self.zustand["news_sperre"][sym] = {
                "bis": (jetzt + timedelta(hours=stunden)).isoformat(), "zeit": jetzt.isoformat(),
                "stimmung": b["stimmung"], "kritisch": b["kritisch"], "titel": (b.get("schlagzeilen") or [""])[0],
            }
        if self.zustand["pause"]:
            alarme = {s: a for s, a in alarme.items() if s in positionen}
        if lc.get("news_meldungen", "wichtig") == "wichtig":
            # Weniger Lärm: nur News zu offenen Signalen und wirklich kritische Meldungen
            alarme = {s: a for s, a in alarme.items()
                      if (s in positionen and s != "_MARKT") or bewertungen.get(s, {}).get("kritisch")}
        if alarme:
            self.senden(f"📰 News {jetzt:%H:%M}\n\n" + "\n\n".join(alarme.values()), art="news")

    def _news_dagegen(self, symbol: str, richtung: str, seit: datetime | None = None) -> dict | None:
        s = self.zustand["news_sperre"].get(symbol)
        if not s or (seit is not None and datetime.fromisoformat(s["zeit"]) <= seit):
            return None
        dagegen = (s["stimmung"] < 0 or s["kritisch"]) if richtung == "LONG" else s["stimmung"] > 0
        return s if dagegen else None

    # 5. Offene Positionen --------------------------------------------
    def _positionen(self, jetzt: datetime):
        kal = self.kalender(jetzt)
        for t in list(self.depot.offene()):
            try:
                df, _ = lade_intraday(t.symbol)
            except KeineDaten as e:
                self.log(f"Intraday {t.symbol}: {e}")
                continue
            pruef, fertig_bis = self._ungeprueft(t, df, jetzt)
            news = self._news_dagegen(t.symbol, t.richtung, seit=datetime.fromisoformat(t.zeit))
            ereignisse = pruefe_position(t, pruef, jetzt, kal, news is not None, self.cfg)
            if fertig_bis is not None:
                t.letzter_check = fertig_bis.isoformat()
            if any(art == "einstand" for art, _, _ in ereignisse) and t.haltetage == 0:
                # Der neue Stop gilt erst ab jetzt: Was vorher in dieser Kerze war, darf ihn nicht auslösen
                t.letzter_check = jetzt.isoformat(timespec="seconds")
            if not pruef.empty:
                t.letzter_kurs = float(pruef["close"].iloc[-1])
            for art, kurs, text in ereignisse:
                if art == "einstand":
                    t.notizen.append(f"{jetzt:%d.%m. %H:%M} Stop auf Einstand")
                    bild = {"art": "verkauf", "symbol": t.symbol, "chart": self._chart(
                        t.symbol, jetzt, linien=[Linie(t.einstieg, "Stop neu", "kauf"), Linie(t.ziel, "Ziel", "ziel")],
                        marken=[Marke(datetime.fromisoformat(t.zeit), "Kauf", t.einstieg)])}
                    if t.haltetage == 0:
                        r = Papierdepot.rendite(t, kurs, jetzt, self.cfg)
                        self.senden(f"🔒 {t.name} {t.richtung.title()}: Zertifikat ca. {_pm_prozent(r)} – "
                                    "Stop-Loss jetzt auf deinen Kaufpreis hochziehen.\n"
                                    "Ab jetzt kein Verlust mehr – außer durch Kurslücken und Kosten.", **bild)
                    else:
                        self.senden(f"🔒 {t.name} {t.richtung.title()}: +1R erreicht – Stop auf Einstand "
                                    f"({eur(t.einstieg, symbol=t.waehrung)}) nachziehen.\n"
                                    "Ab jetzt kein Verlust mehr – außer durch Kurslücken und Kosten.", **bild)
                    continue
                if art == "news" and news:
                    text = f"Nachricht gegen die Position: {news['titel']}"
                self.depot.schliessen(t, kurs, art, jetzt, self.cfg)
                gewinn = (t.ergebnis_eur or 0) > 0
                self.senden(self._ausstieg_text(t, art, text), art="verkauf", symbol=t.symbol, chart=self._chart(
                    t.symbol, jetzt, linien=[Linie(t.einstieg, "Kauf", "kauf"), Linie(kurs, "Verkauf", "ziel" if gewinn else "stop")],
                    marken=[Marke(datetime.fromisoformat(t.zeit), "Kauf", t.einstieg), Marke(jetzt, "Verkauf", kurs)],
                    etikett=("GEWINN" if gewinn else "VERLUST", HOCH if gewinn else RUNTER)))

    def _ungeprueft(self, t: PapierTrade, df: pd.DataFrame, jetzt: datetime) -> tuple[pd.DataFrame, pd.Timestamp | None]:
        """(Kerzen seit der letzten Prüfung, bis wohin alles abgeschlossen ist).

        Mehrtägige Trades: nur fertige 5-Minuten-Kerzen. Tages-Trades mit hohem Hebel: auch die laufende, denn
        bei 100x zählt jede Sekunde. Gekauft wird mitten in einer Kerze – von ihr zählt nur, was danach kam:
        aus den Live-Kursen, ohne Live-Strom wenigstens der aktuelle Kurs."""
        seit = pd.Timestamp(t.letzter_check or t.zeit).tz_convert(df.index.tz)
        balken = pd.Timedelta(minutes=BALKEN_MIN)
        neu = df[(df.index >= seit) & (df.index <= jetzt)]
        if t.haltetage > 0:
            neu = neu[neu.index + balken <= jetzt]
            return neu, neu.index[-1] + balken if len(neu) else None
        # Eine Kerze gilt erst mit etwas Abstand als fertig, weil die letzten Kurse verspätet ankommen können
        fertig = neu.index[neu.index + balken + pd.Timedelta(seconds=40) <= jetzt]
        fertig_bis = fertig[-1] + balken if len(fertig) else None
        angefangen = df.index[(df.index < seit) & (df.index + balken > seit)]
        if not len(angefangen):
            return neu, fertig_bis
        ende = angefangen[-1] + balken
        kurse = [k for z, k in self.speicher.verlauf(t.symbol, 10) if seit < z < ende] if self.speicher is not None else []
        if not kurse and neu.empty:
            kurse = [float(df["close"].iloc[-1])]
        if not kurse:
            return neu, fertig_bis
        rest = pd.DataFrame([[kurse[0], max(kurse), min(kurse), kurse[-1], 0.0]], columns=["open", "high", "low", "close", "volume"],
                            index=pd.DatetimeIndex([seit]))
        return pd.concat([rest, neu[rest.columns]]), fertig_bis

    def _ausstieg_text(self, t: PapierTrade, art: str, text: str) -> str:
        r = f"JETZT {t.richtung.upper()} VERKAUFEN"
        tages = t.haltetage == 0
        kopf = {"stop": f"🛑 {r} (Stop erreicht)", "knockout": f"💥 KNOCK-OUT ({t.richtung.title()})",
                "ziel": f"✅ {r} – Gewinn mitnehmen", "zeit": f"⏱ {r} ({'Tagesende' if tages else 'Haltezeit vorbei'})",
                "zahlen": f"📅 {r} – vor den Quartalszahlen", "news": f"📰 {r} – Nachricht dagegen"}.get(art, f"🛑 {r}")
        if art == "stop" and t.einstand:
            kopf = f"🔒 {r} (Stop auf Einstand – ohne Verlust raus)"
        kauf = datetime.fromisoformat(t.zeit)
        heute = not t.ausstieg_zeit or datetime.fromisoformat(t.ausstieg_zeit).date() == kauf.date()
        seit = f"um {kauf:%H:%M}" if heute else f"vom {kauf:%d.%m. %H:%M}"
        z = [f"{kopf}: {t.name}"]
        if art in ("stop", "ziel", "knockout"):  # steht schon in der Überschrift
            pass
        elif text:
            z.append(f"Grund: {text}")
        z += [f"Kurs {eur(t.ausstieg, symbol=t.waehrung)} · Einstieg {eur(t.einstieg, symbol=t.waehrung)} {seit}",
              f"Papierdepot: {_pm_prozent(t.rendite)} auf den Einsatz = {_pm_eur(t.ergebnis_eur)}"]
        if art == "knockout":
            z.append("Das Zertifikat ist ausgeknockt – Totalverlust des Einsatzes. "
                     + ("Das ist das Risiko bei so hohem Hebel." if tages else "Genau dafür ist der Einsatz begrenzt."))
            z.append(f"👉 Falls du beim Signal {seit} eingestiegen bist: Da ist nichts mehr zu tun.")
        elif tages:
            z.append(f"👉 Falls du beim Signal {seit} eingestiegen bist: JETZT in Trade Republic verkaufen"
                     + (" (falls deine Stop-Loss-Order nicht schon ausgelöst hat)." if art == "stop"
                        else " (falls nötig vorher deine Stop-Loss-Order löschen)."))
        else:
            z.append(f"👉 Falls du beim Signal {seit} eingestiegen bist: JETZT in Trade Republic verkaufen"
                     + (" (falls deine Stop-Order nicht schon ausgelöst hat)." if art == "stop" else "."))
            if self.cfg["live"].get("zock", {}).get("aktiv"):
                z.append("🎰 Zock-Variante dazu gekauft? Die ebenfalls jetzt schließen.")
        return "\n".join(z)

    # 6. Einstiege ----------------------------------------------------
    def _live_kandidaten(self, signale: list[dict]) -> list[dict]:
        schwelle = self.cfg["live"]["kandidat_schwelle"]
        res = []
        for s in signale:
            if s["aktion"] in ("LONG", "SHORT") and s.get("position"):
                res.append({**s, "_richtung": s["aktion"], "_kandidat": False})
            elif s["aktion"] == "ABWARTEN" and not s.get("warnungen") and abs(s["score"]) >= schwelle and s.get("atr"):
                res.append({**s, "_richtung": "LONG" if s["score"] > 0 else "SHORT", "_kandidat": True})
        return sorted(res, key=lambda s: (s["_kandidat"], -abs(s["score"])))

    def _trend_kandidaten(self, signale: list[dict], schon: list[dict], markt: dict) -> list[dict]:
        """Bewegt sich der Gesamtmarkt heute stark (z. B. Nasdaq −1,5 %), auch Aktien mitnehmen,
        die morgens nicht in diese Richtung markiert waren – etwa Nvidia SHORT an einem Absturztag.
        Gleiche strenge Tagesverlauf-Prüfung wie Kandidaten (Ausbruch, VWAP, Trend, Volumen)."""
        tc = self.cfg["live"].get("trend", {})
        if not tc.get("aktiv", True):
            return []
        grenze = float(tc.get("markt_prozent", 1.0)) / 100
        vorhanden = {(s["symbol"], s["_richtung"]) for s in schon}
        res = []
        for s in signale:
            ik = markt.get(s.get("region", "DE"))
            if not ik or not s.get("atr") or abs(ik["veraenderung"]) < grenze:
                continue
            richtung = "LONG" if ik["veraenderung"] > 0 else "SHORT"
            if (s["symbol"], richtung) in vorhanden:
                continue
            res.append({**s, "position": None, "konfidenz": 0.0, "_richtung": richtung, "_kandidat": True,
                        "_trend": f"Markt {'deutlich ' if abs(ik['veraenderung']) >= 0.01 else ''}im "
                                  f"{'Plus' if richtung == 'LONG' else 'Minus'} ({_pm_prozent(ik['veraenderung'])}), die Aktie folgt dem Trend"})
        # Bei über 100 Werten nicht jede Aktie alle 3 Minuten abfragen: die passendsten zuerst
        res.sort(key=lambda s: -(1 if s["_richtung"] == "LONG" else -1) * float(s.get("score") or 0))
        return res[:int(tc.get("max_pruefungen", 30))]

    def _schwerpunkt_kandidaten(self, signale: list[dict], kandidaten: list[dict], jetzt: datetime) -> list[dict]:
        """Tages-Schwerpunkt (z. B. KI-Chips): mehr Chancen, in beide Richtungen. Bei Werten ohne klares
        Tagessignal (schwacher Kandidat oder neutral) bestimmt der Kursverlauf die Richtung – über dem
        VWAP Long, darunter Short –, danach gelten dieselben strengen Regeln (Ausbruch, VWAP, Trend, Volumen).
        Echte LONG/SHORT-Signale, Trend-Trades und Werte mit Warnung (z. B. Zahlen) bleiben, wie sie sind.
        Ausnahme `wichtig` (z. B. Nvidia): kommt auch, wenn die Aktie gerade extrem schwankt – mit Warnung."""
        sp = schwerpunkt(self.cfg, jetzt.date())
        if not sp:
            return kandidaten
        chips, wichtig = set(sp["symbole"]), set(sp.get("wichtig") or [])

        def erlaubt(s: dict) -> bool:
            w = s.get("warnungen") or []
            return not w or (s["symbol"] in wichtig and all("schwankungsreich" in x for x in w))

        zeichen = sp.get("zeichen", "🤖")
        res = [{**k, "_richtung": "AUTO", "_schwerpunkt": sp["name"], "_zeichen": zeichen}
               if k["symbol"] in chips and k["_kandidat"] and not k.get("_trend") else k for k in kandidaten]
        vorhanden = {k["symbol"] for k in res}
        res += [{**s, "position": None, "konfidenz": 0.0, "_richtung": "AUTO", "_kandidat": True,
                 "_schwerpunkt": sp["name"], "_zeichen": zeichen}
                for s in signale if s["symbol"] in chips and s["symbol"] not in vorhanden
                and s.get("atr") and erlaubt(s)]
        return res

    def _kandidaten(self, jetzt: datetime) -> list[dict]:
        """Alles, was gerade auf einen Einstieg geprüft wird: Signale des Tages, Aktien im Sog des Markts und der Schwerpunkt."""
        signale = self.signale(jetzt) or []
        kandidaten = self._live_kandidaten(signale)
        kandidaten += self._trend_kandidaten(signale, kandidaten, self._markt_ik)
        return self._schwerpunkt_kandidaten(signale, kandidaten, jetzt)

    def _richtungen(self, symbol: str, jetzt: datetime) -> set[str]:
        """In welche Richtung zu dieser Aktie heute noch ein Kaufsignal kommen kann. Leer = gar nicht mehr:
        Es gab schon eins, bis Börsenschluss bliebe zu wenig Zeit oder die Aktie ist gesperrt (z. B. vor Quartalszahlen)."""
        if self._nichts_mehr(symbol, jetzt):
            return set()
        if not self.signale(jetzt):
            return {"LONG", "SHORT"}  # noch kein Tagesbericht
        r = {k["_richtung"] for k in self._kandidaten(jetzt) if k["symbol"] == symbol}
        return {"LONG", "SHORT"} if "AUTO" in r else r

    def _nichts_mehr(self, symbol: str, jetzt: datetime) -> bool:
        return symbol in self.zustand["einstiege"] or self._keine_kaeufe_mehr(jetzt)

    def _keine_kaeufe_mehr(self, jetzt: datetime) -> bool:
        """Tages-Trades brauchen Zeit bis zum Verkauf vor Börsenschluss: ab 20:30 kommen keine neuen Kaufsignale mehr."""
        return zock_haupt(self.cfg) and schlussphase("US", jetzt, int(self.cfg["live"].get("zock", {}).get("letzter_einstieg_vor_schluss_minuten", 90)))

    def _einstiege(self, jetzt: datetime):
        if self.zustand["pause"]:
            return
        signale = self.signale(jetzt)
        if not signale:
            return
        kal = self.kalender(jetzt)
        if kal.makro_sperre(jetzt, self.cfg.get("termine", {}).get("makro_sperre_minuten", 30)):
            return
        auf = us_eroeffnung_berlin(jetzt)
        if auf - timedelta(minutes=5) <= jetzt < auf + timedelta(minutes=15) and handelstag("US", auf.date()):
            return  # US-Eröffnung: die wildesten Minuten abwarten
        us_markt = self._markt_ik.get("US") if jetzt >= auf + timedelta(minutes=15) else None
        # Eigenes, höheres Limit für Live-Signale: Sonst verstummt das System, sobald morgens ein paar
        # Signale offen sind – auch wenn du selbst gar nicht alle nachgemacht hast.
        frei = int(self.cfg["live"].get("max_offene_signale", self.cfg["konto"]["max_positionen"])) - len(self.depot.offene())
        beobachtet = self.zustand["beobachtet"]
        # Tages-Trades mit hohem Hebel brauchen Zeit bis zum Verkauf vor Börsenschluss
        spaet = int(self.cfg["live"].get("zock", {}).get("letzter_einstieg_vor_schluss_minuten", 90)) \
            if zock_haupt(self.cfg) else 0
        kandidaten, gesehen = self._kandidaten(jetzt), set()
        bald, hoechstens = [], int(self.cfg["live"].get("max_gleiche_in_10_minuten", 2))

        def voll(richtung: str) -> bool:  # Rutscht der ganze Markt, wären fünf Shorts auf einmal fünfmal dieselbe Wette
            return sum(t.richtung == richtung and jetzt - datetime.fromisoformat(t.zeit) < timedelta(minutes=10)
                       for t in self.depot.trades[-20:]) >= hoechstens

        def merken(sig: dict, richtung: str, fehlt: list[str], **mehr) -> None:
            """Morgens Long, dann fällt der ganze Markt: Solche Aktien werden in beide Richtungen geprüft. Es zählt die, die näher dran ist."""
            sym = sig["symbol"]
            if sym in gesehen and (gesperrt(alt := beobachtet[sym]["fehlt"]), len(alt)) <= (gesperrt(fehlt), len(fehlt)):
                return
            gesehen.add(sym)
            beobachtet[sym] = {"name": sig["name"], "richtung": richtung, **mehr, "fehlt": fehlt, "zeit": jetzt.isoformat(timespec="minutes")}

        for sig in self._schwerpunkt_zuerst(kandidaten, jetzt):
            if frei <= 0:
                break
            sym, region = sig["symbol"], sig.get("region", "DE")
            if not einstiegsfenster(region, jetzt, self._spanne_minuten()) or self.depot.offen_fuer(sym) or sym in self.zustand["einstiege"] \
                    or (spaet and schlussphase(region, jetzt, spaet)):
                continue
            richtung, kandidat = sig["_richtung"], sig["_kandidat"]
            ik = None
            if richtung == "AUTO":
                ik = self._intraday(sym, jetzt)
                if ik is None:
                    continue
                richtung = "LONG" if ik["kurs"] >= ik["vwap"] else "SHORT"
            if region != "US" and us_markt is not None:
                # Nach der US-Eröffnung zieht Amerika auch deutsche Aktien mit: nicht gegen den US-Markt handeln
                vz = 1 if richtung == "LONG" else -1
                if vz * us_markt["veraenderung"] < -self.cfg["live"]["markt_filter_prozent"] / 100:
                    merken(sig, richtung, [f"US-Markt dagegen ({_pm_prozent(us_markt['veraenderung'])})"])
                    continue
            news = self._news_dagegen(sym, richtung)
            if news:
                merken(sig, richtung, [f"Nachricht dagegen: {news['titel']}"])
                continue
            ik = ik or self._intraday(sym, jetzt)
            if ik is None:
                continue
            ok, erfuellt, fehlt = pruefe_einstieg(richtung, ik, sig["atr"], self._markt_ik.get(region), self.cfg,
                                                  kandidat, sig.get("waehrung", "€"))
            merken(sig, richtung, fehlt, kurs=ik["kurs"])
            if not ok:
                self._reif.pop(sym, None)
                if not voll(richtung) and (vorwarnung := self._fast_so_weit(sig, richtung, ik, fehlt)):
                    bald.append(vorwarnung)
                continue
            if not self._gereift(sym, richtung, jetzt):
                continue  # erst ein paar Sekunden abwarten, ob der Ausbruch hält
            if voll(richtung):
                beobachtet[sym]["fehlt"] = [f"schon {hoechstens} {richtung.title()}-Signale in 10 Minuten"]
                continue
            plan = self._plan(sig, richtung, kandidat, ik["kurs"], kal, jetzt)
            if plan is None:
                continue
            pos, risiko = plan
            t = self.depot.eroeffnen({**sig, "region": region}, ik["kurs"], pos, jetzt)
            self.zustand["einstiege"][sym] = jetzt.isoformat(timespec="minutes")
            beobachtet.pop(sym, None)
            lang = pos.richtung == "LONG"
            self.senden(self._einstieg_text(sig, t, pos, risiko, erfuellt, kandidat), art="kauf", symbol=sym, chart=self._chart(
                sym, jetzt, linien=self._ausloeser_linien(sym, jetzt), marken=[Marke(jetzt, "Kauf", t.einstieg)],
                etikett=(pos.richtung, HOCH if lang else RUNTER)))
            frei -= 1
        self._vorwarnen(bald, jetzt)

    def _fast_so_weit(self, sig: dict, richtung: str, ik: dict, fehlt: list[str]) -> dict | None:
        """Fehlt nur noch der Ausbruch (oder der Trend) und ist der Auslöser nah? Einmal pro Aktie und Tag."""
        sym, lang = sig["symbol"], richtung == "LONG"
        if len(fehlt) != 1 or not fehlt[0].startswith(("Ausbruch", "Trend")) or sym in self.zustand["vorgewarnt"]:
            return None
        grenze = ik["or_hoch"] if lang else ik["or_tief"]
        abstand = (grenze - ik["kurs"]) / ik["kurs"] * (1 if lang else -1)  # negativ: schon über dem Auslöser
        if abstand > max(0.004, 0.2 * float(sig.get("atr") or 0) / ik["kurs"]):
            return None  # noch zu weit weg
        return {"symbol": sym, "name": sig["name"], "lang": lang, "kurs": ik["kurs"], "grenze": grenze, "abstand": abstand,
                "fehlt": fehlt[0], "waehrung": sig.get("waehrung", "€")}

    def _vorwarnen(self, werte: list[dict], jetzt: datetime):
        """„👀 GLEICH INTERESSANT“ – damit du rechtzeitig die App öffnest. Eine Dreiviertelminute sammeln und
        höchstens alle 10 Minuten eine Meldung: Kommen mehrere Aktien auf einmal, stehen sie zusammen drin."""
        if not werte:
            self._bald_seit = None
            return
        self._bald_seit = self._bald_seit or jetzt
        letzte = self.zustand.get("vorgewarnt_um")
        if jetzt - self._bald_seit < timedelta(seconds=45) or letzte and jetzt - datetime.fromisoformat(letzte) < timedelta(minutes=10):
            return
        self._bald_seit, self.zustand["vorgewarnt_um"] = None, jetzt.isoformat()
        self.zustand["vorgewarnt"] += [x["symbol"] for x in werte]
        werte.sort(key=lambda x: x["abstand"])

        def lage(x: dict) -> str:
            kurs = f"Kurs {eur(x['kurs'], symbol=x['waehrung'])}"
            if x["abstand"] <= 0:
                return f"{kurs}, es fehlt nur noch ein klarer Trend nach {'oben' if x['lang'] else 'unten'}"
            weg = f"noch {zahl(x['abstand'] * 100, 1)} %" if x["abstand"] >= 0.0005 else "fast erreicht"
            return f"{kurs}, Auslöser {'über' if x['lang'] else 'unter'} {eur(x['grenze'], symbol=x['waehrung'])} ({weg})"

        x = werte[0]
        if len(werte) == 1:
            z = [f"👀 GLEICH INTERESSANT: {x['name']} ({x['symbol']}) {'Long' if x['lang'] else 'Short'}", lage(x)]
        else:
            z = [f"👀 GLEICH INTERESSANT: {len(werte)} Aktien kurz vor dem Kaufsignal"]
            z += [f"{'🟢' if y['lang'] else '🔴'} {y['name']} {'Long' if y['lang'] else 'Short'}: {lage(y)}" for y in werte[:5]]
        signal = {True: "„🟢 JETZT LONG KAUFEN“", False: "„🔴 JETZT SHORT KAUFEN“"}
        z.append(f"Noch NICHT kaufen. Erst wenn {' bzw. '.join(signal[r] for r in sorted({y['lang'] for y in werte}, reverse=True))} "
                 "kommt. Das Produkt kannst du schon raussuchen.")
        marke = Linie(x["grenze"], "Long ab" if x["lang"] else "Short ab", "long" if x["lang"] else "short")
        self.senden("\n".join(z), art="bald", symbol=x["symbol"], chart=self._chart(x["symbol"], jetzt, linien=[marke]))

    def fahrplan_text(self, jetzt: datetime) -> str:
        """„🗓 Fahrplan heute“: wann was interessant wird (Börsenstarts, Termine, Zahlen, Kandidaten)."""
        heute = jetzt.date()
        kal = self.kalender(jetzt)
        mit_de = "DE" in regionen(self.cfg) and handelstag("DE", heute)
        punkte: list[tuple[str, str]] = [("09:00", "Xetra öffnet – erste 30 Min nur zuschauen (wildeste Phase)"),
                                         ("09:30", "ab jetzt Einstiege bei deutschen Aktien möglich")] if mit_de else []
        makro: dict[str, list[str]] = {}
        for t in kal.makro(heute, heute):
            if t.zeitpunkt:
                titel = makro.setdefault(f"{t.zeitpunkt.astimezone(BERLIN):%H:%M}", [])
                if t.titel not in titel:  # gleiche Meldung mit mehreren Prognosen nur einmal
                    titel.append(t.titel)
        for zeit, titel in makro.items():
            punkte.append((zeit, f"⚠️ {', '.join(titel)} – 30 Min davor bis 30 Min danach keine neuen Einstiege, "
                                 "danach oft starke Bewegungen"))
        auf = us_eroeffnung_berlin(jetzt)
        schluss = us_schluss_berlin(jetzt) or auf + timedelta(hours=6, minutes=30)
        spaet = int(self.cfg["live"].get("zock", {}).get("letzter_einstieg_vor_schluss_minuten", 90)) if zock_haupt(self.cfg) else 30
        punkte += [(f"{auf - timedelta(minutes=30):%H:%M}", "Ausblick auf den US-Start kommt per Nachricht"),
                   (f"{auf:%H:%M}", "US-Börsen öffnen (Nasdaq, NYSE)" + (" – bewegt auch deutsche Aktien" if mit_de else "")
                                    + (f"; bis {auf + timedelta(minutes=15):%H:%M} keine neuen Einstiege" if mit_de else " – erst mal nur zuschauen")),
                   (f"{self._kauf_ab(auf):%H:%M}", "ab jetzt Einstiege bei US-Aktien möglich"),
                   (f"{schluss:%H:%M}", "US-Börsen schließen" + (" heute früher (halber Handelstag) – Käufe nur bis "
                                                                f"{schluss - timedelta(minutes=spaet):%H:%M}" if schluss.hour < 21 else ""))]
        if mit_de:
            punkte.append(("17:30", "Xetra schließt"))
        namen = {a["symbol"]: a["name"] for a in self.cfg["watchlist"]}
        zahlen = [t for t in kal.termine if t.art == "zahlen" and t.tag == heute and t.symbol in namen]
        z = [f"🗓 Fahrplan heute ({WT[jetzt.weekday()]} {jetzt:%d.%m.})"]
        if hinweis := handel_hinweis(jetzt):
            z.append(hinweis)
        z += [f"{zeit} {text}" for zeit, text in sorted(punkte)]
        if zahlen:
            z.append("")
            z += [f"📅 Zahlen heute: {namen[t.symbol]} {t.zusatz}".rstrip() + " – vorher keine neuen Trades darauf"
                  for t in zahlen]
            if any(self._abends(t, jetzt) for t in zahlen):
                z.append("Ich bleibe heute bis kurz vor Mitternacht wach und schreibe dir, ob sie gut oder schlecht sind.")
        kandidaten = self._schwerpunkt_zuerst(self._live_kandidaten(self.signale(jetzt) or []), jetzt)
        sp = schwerpunkt(self.cfg, heute)
        if sp:
            z += ["", f"🤖 Schwerpunkt heute: {sp['name']} – " + ", ".join(namen.get(s, s) for s in sp["symbole"])
                  + ". Hier kommt ein Kaufsignal schon beim bestätigten Ausbruch (nach oben Long, nach unten Short)."]
        for region, titel in (("DE", "🇩🇪 Im Blick ab 09:30"),
                              ("US", f"🇺🇸 Im Blick ab {self._kauf_ab(auf):%H:%M}")):
            liste = [f"{s['name']} ({s['_richtung'].title()})" for s in kandidaten if s.get("region", "DE") == region]
            if liste:
                z += ["", f"{titel}: " + ", ".join(liste[:10])]
        z += ["", "Ich melde mich mit „👀 GLEICH INTERESSANT“, wenn ein Einstieg kurz bevorsteht, und mit "
                  "„🟢 JETZT LONG KAUFEN“ / „🔴 JETZT SHORT KAUFEN“, sobald er da ist – erst dann kaufen."]
        return "\n".join(z)

    # 6b. Stündliches Marktupdate --------------------------------------
    def _marktupdate(self, jetzt: datetime):
        stunden = self.cfg["live"].get("marktupdate_stunden", list(range(9, 23)))
        schluessel = f"update|{jetzt:%H}"
        if jetzt.weekday() >= 5 or jetzt.hour not in stunden or jetzt.minute >= 30 \
                or schluessel in self.zustand["gewarnt"] or self._boersenfrei(jetzt):
            return
        schluss = us_schluss_berlin(jetzt)
        if regionen(self.cfg) == {"US"} and schluss and jetzt >= schluss:
            return  # halber Handelstag: nach 19 Uhr passiert nichts mehr
        self.zustand["gewarnt"].append(schluessel)
        self._fuer_jeden(self._marktupdate_senden, jetzt)

    def _marktupdate_senden(self, jetzt: datetime):
        self.senden(self.marktupdate_text(jetzt), art="markt", liste=self._uebersicht(jetzt, "Marktupdate"), **self._ohne_eigene())

    def _reddit_zeile(self) -> list[str]:
        try:
            if self._reddit is None or monotonic() - self._reddit[0] > 600:  # fragt mehrere Foren ab, das reicht einmal je Update
                self._reddit = (monotonic(), _news.reddit_trends(self.cfg))
            heiss = self._reddit[1]
        except Exception as e:  # Reddit ist nur ein Zusatz
            self.log(f"Reddit: {e}")
            heiss = []
        return ["🗣 Reddit spricht über: " + ", ".join(f"{n} ({k}x)" for n, k in heiss[:5]) + " – nur Stimmung, kein Signal"] if heiss else []

    def marktupdate_text(self, jetzt: datetime) -> str:
        """„📈 Marktupdate“: Indizes, Gold, Bitcoin, offene Positionen und was kurz vor dem Einstieg steht.
        Vor dem US-Start stattdessen: Futures, vorbörsliche Bewegungen, Kandidaten des Tages."""
        auf = us_eroeffnung_berlin(jetzt)
        if jetzt < auf and self.cfg["markt"].get("update_vorboerse"):
            return self._vorboerse_text(jetzt, auf)
        werte = []
        for name, sym in (self.cfg["markt"].get("update") or {}).items():
            ik = self._intraday(sym, jetzt)
            if ik is not None:
                werte.append(f"{name} {_pm_prozent(ik['veraenderung'])}")
        z = [f"📈 Marktupdate {jetzt:%H:%M}", " · ".join(werte) if werte else "Kurse gerade nicht abrufbar."]
        z += self._schwerpunkt_zeilen(jetzt, vor_start=jetzt < auf)
        sp = self._schwerpunkt(jetzt)
        z += self._fokus_neu(sp, jetzt, 35) if sp else []  # ersetzt zur vollen Stunde den Zwischenstand
        z += self._stark_schwach(jetzt) + self._neue_schlagzeilen(jetzt, ohne=sp["symbole"] if sp else ())
        offen = self.depot.offene()
        if offen:
            z.append("💼 Offen (Papierdepot): " + ", ".join(f"{p.name} {p.richtung.title()} {_pm_prozent(self._rendite_jetzt(p, jetzt), 0)}" for p in offen))
        schluss = self._keine_kaeufe_mehr(jetzt)  # dann wartet auch nichts mehr auf einen Einstieg
        beob = {} if schluss else self.zustand.get("beobachtet", {})
        einer = [b for b in beob.values() if len(b.get("fehlt", [])) == 1 and not gesperrt(b["fehlt"])]
        zu_weit = [b for b in einer if "Rücksetzer" in b["fehlt"][0]]
        knapp = [b for b in einer if b not in zu_weit]
        zu = [b for b in beob.values() if gesperrt(b.get("fehlt", []))]
        if knapp:
            nach_grund: dict[str, list[str]] = {}
            for b in knapp[:6]:
                nach_grund.setdefault(fehlt_kurz(b["fehlt"]), []).append(f"{b['name']} {b['richtung'].title()}")
            z.append("👀 Fast so weit: " + "; ".join(f"{', '.join(namen)} ({grund})" for grund, namen in nach_grund.items()))
        if zu_weit:
            z.append("🏃 Schon zu weit gelaufen (erst nach einem Rücksetzer wieder): "
                     + ", ".join(f"{b['name']} {b['richtung'].title()}" for b in zu_weit[:6]))
        rest = [f"{b['name']} ({b['richtung'].title()})" for b in beob.values() if len(b.get("fehlt", [])) > 1]
        if rest:
            z.append("🔎 Im Blick: " + ", ".join(rest[:10]))
        if zu:
            z.append("🔒 Gesperrt: " + ", ".join(f"{b['name']} {b['richtung'].title()} ({b['fehlt'][0].split(':')[0]})" for b in zu[:5]))
        if schluss:
            z.append("🛒 Heute kommt kein neues Kaufsignal mehr: Bis zum Börsenschluss bliebe zu wenig Zeit.")
        elif not einer and not rest and not offen:
            z.append("Gerade nichts kurz vor einem Einstieg – ich melde mich, sobald sich etwas tut.")
        z += self._reddit_zeile()
        kal = self.kalender(jetzt)
        bald = [t for t in kal.makro(jetzt.date(), jetzt.date())
                if t.zeitpunkt and jetzt < t.zeitpunkt <= jetzt + timedelta(hours=3)]
        if bald:
            z.append("⏰ Gleich: " + ", ".join(f"{t.zeitpunkt.astimezone(BERLIN):%H:%M} {t.titel}" for t in bald[:3]))
        return "\n".join(z)

    def _stark_schwach(self, jetzt: datetime) -> list[str]:
        """Die größten Bewegungen des Tages in einer Zeile: „Stark: Micron +3,0 % · … | Schwach: …“, dazu die bekannten Gründe."""
        werte = sorted(((a["symbol"], a["name"], x["veraenderung"]) for a in self.cfg["watchlist"] if a.get("region") == "US"
                        and (x := self._intraday(a["symbol"], jetzt))), key=lambda x: -x[2])
        if len(werte) < 4:
            return []
        vorn, hinten = [x for x in werte[:3] if x[2] >= 0.003], [x for x in werte[::-1][:3] if x[2] <= -0.003]
        teile = [f"{wort}: " + " · ".join(f"{n} {_pm_prozent(v)}" for _, n, v in liste) for wort, liste in (("Stark", vorn), ("Schwach", hinten)) if liste]
        return ([" | ".join(teile)] if teile else []) + self._gruende(sorted(vorn + hinten, key=lambda x: -abs(x[2])), jetzt)

    def _neue_schlagzeilen(self, jetzt: datetime, minuten: float = 60, anzahl: int = 2, ohne: Collection[str] = ()) -> list[str]:
        """Neue Schlagzeilen der letzten Stunde, die noch nicht als eigene Meldung kamen (nur im Dauerlauf). `ohne`: Aktien, die schon dran waren."""
        if self.ticker is None:
            return []
        zeilen, schon = [], []
        treffer = []
        for m in self.ticker.letzte(minuten):
            aktie = next(iter(betroffen(m.titel, self.cfg["watchlist"])), None)
            e = einordnen(m, aktie)
            if isinstance(m, Beitrag):
                aktie, e = next(iter(einordnungen(m, self.cfg["watchlist"])), (None, None))
            if e is not None and e.wirkung and e.klasse not in ("Neues Produkt", "Kurs bewegt sich") and (serioes(m.quelle) or e.wirkung >= 3) \
                    and not (aktie and aktie["symbol"] in ohne):
                treffer.append((e.wirkung, m, e, aktie))
        for _, m, e, aktie in sorted(treffer, key=lambda x: (x[0], x[1].zeit), reverse=True):
            symbol = aktie["symbol"] if aktie else "_MARKT"
            if len(zeilen) >= anzahl or any(aehnlich(m.merktext, t) for t in schon) or self._gedaechtnis.bekannt(m.merktext, symbol, e.klasse, jetzt, e.wirkung):
                continue
            schon.append(m.merktext)
            zeilen.append(self._news_zeile(symbol, m, e, jetzt))
        return zeilen

    def _ausserboerslich(self, symbol: str) -> dict | None:
        try:
            df, _ = lade_intraday(symbol, vorboerse=True)
        except KeineDaten as e:
            self.log(f"Vorbörse {symbol}: {e}")
            return None
        return ausserboerslich(df)

    def _bewegt(self, ohne: set[str] = frozenset()) -> list[tuple[str, str, float]]:
        """(Symbol, Name, Veränderung seit dem US-Schluss) aller US-Aktien, die seitdem gehandelt wurden – stärkste zuerst."""
        werte = [(a["symbol"], a["name"], x["veraenderung"]) for a in self.cfg["watchlist"] if a.get("region", "DE") == "US"
                 and a["symbol"] not in ohne and (x := self._ausserboerslich(a["symbol"])) and x["frisch"]]
        return sorted(werte, key=lambda b: -abs(b[2]))

    def _schwerpunkt_werte(self, jetzt: datetime, vor_start: bool) -> list[tuple[str, str, float]]:
        """(Symbol, Name, Veränderung) aller Werte des Tages-Schwerpunkts, vom stärksten zum schwächsten –
        vor dem US-Start vor-/nachbörslich seit dem letzten Schluss, danach seit gestern."""
        sp = self._schwerpunkt(jetzt)
        if not sp:
            return []
        namen = {a["symbol"]: a["name"] for a in self.cfg["watchlist"]}
        werte = []
        for sym in sp["symbole"]:
            if vor_start:
                x = self._ausserboerslich(sym)
                v = x["veraenderung"] if x and x["frisch"] else None
            else:
                ik = self._intraday(sym, jetzt)
                v = ik["veraenderung"] if ik else None
            if v is not None:
                werte.append((sym, namen.get(sym, sym), v))
        return sorted(werte, key=lambda w: -w[2])

    def _schwerpunkt_zeilen(self, jetzt: datetime, vor_start: bool,
                            werte: list[tuple[str, str, float]] | None = None) -> list[str]:
        """„🤖 KI-Chips: Halbleiter-Index +1,2 % · Nvidia +2,0 % · …“ (leer ohne aktiven Schwerpunkt)."""
        sp = self._schwerpunkt(jetzt)
        werte = self._schwerpunkt_werte(jetzt, vor_start) if werte is None else werte
        if not sp or not werte:
            return []
        wichtig = [s for s in sp.get("wichtig") or [] if s in sp["symbole"]]
        werte = sorted(werte, key=lambda w: w[0] not in wichtig)  # ⭐ zuerst, sonst nach Bewegung
        index = []
        if not vor_start:
            for name, sym in (sp.get("index") or {}).items():
                ik = self._intraday(sym, jetzt)
                if ik:
                    index.append(f"{name} {_pm_prozent(ik['veraenderung'])}")
        kopf = f"{sp.get('zeichen', '🤖')} {sp['name']}{' vorbörslich' if vor_start else ''}: "
        stern = set(wichtig) if set(wichtig) != set(sp["symbole"]) else set()
        z = [kopf + " · ".join(index + [f"{'⭐ ' if s in stern else ''}{n} {_pm_prozent(v)}" for s, n, v in werte])]
        return z + ([] if vor_start else self._wichtig_zeilen(jetzt, wichtig))

    def _wichtig_zeilen(self, jetzt: datetime, symbole: list[str]) -> list[str]:
        """„⭐ Nvidia 182,40 $ · Long über 184,10 $ · Short unter 179,90 $“ – wo die Kaufsignale der wichtigen Werte
        auslösen (Spanne der ersten 30 Minuten) oder was noch fehlt."""
        aktien = {a["symbol"]: a for a in self.cfg["watchlist"]}
        z = []
        for sym in symbole:
            a, ik = aktien.get(sym), self._intraday(sym, jetzt)
            if not a or not ik:
                continue
            w = a.get("waehrung") or ("$" if a.get("region") == "US" else "€")
            teile = [f"⭐ {a['name']} {eur(ik['kurs'], symbol=w)}"]
            if satz := self._signal_stand(sym, jetzt, ik["kurs"]):
                teile.append(satz)
            elif not ik["or_fertig"]:
                teile.append("Auslöse-Kurse nach den ersten 30 Minuten")
            else:
                teile.append(self._marken_text(sym, ik, w, jetzt))
            z.append(" · ".join(teile))
        return z

    def _schwerpunkt_zuerst(self, liste: list[dict], jetzt: datetime) -> list[dict]:
        """Werte des Tages-Schwerpunkts nach vorn (Reihenfolge sonst unverändert)."""
        sp = schwerpunkt(self.cfg, jetzt.date())
        if not sp:
            return liste
        return sorted(liste, key=lambda s: s["symbol"] not in sp["symbole"])

    def _futures_werte(self, jetzt: datetime) -> list[str]:
        werte = []
        for name, sym in (self.cfg["markt"].get("update_vorboerse") or {}).items():
            a = self._ausserboerslich(self._echtzeit(sym, jetzt))
            if a and a["frisch"]:
                werte.append(f"{name} {_pm_prozent(a['veraenderung'])}")
        return werte

    # ------------------------------------------------------------ Auf Wunsch: Stand jetzt
    def ueberblick_senden(self, jetzt: datetime | None = None):
        """Auf Wunsch sofort: „📍 Stand jetzt“ (Kaufsignale, Kandidaten, Markt) und die neuesten Nachrichten."""
        jetzt = (jetzt or datetime.now(BERLIN)).astimezone(BERLIN)
        for teil, art in ((self.jetzt_text, "markt"), (self.news_ueberblick_text, "news")):
            try:
                self.senden(teil(jetzt), art=art, dringend=False,
                            liste=self._uebersicht(jetzt, "Stand jetzt") if art == "markt" else None)
            except Exception as e:  # ein Teil soll den anderen nicht aufhalten
                self.log(f"Fehler in {teil.__name__}: {type(e).__name__}: {e}\n{traceback.format_exc(limit=4)}")
        self.speichern()

    def jetzt_text(self, jetzt: datetime) -> str:
        auf = us_eroeffnung_berlin(jetzt)
        ab = self._kauf_ab(auf)
        z = [f"📍 Stand jetzt {jetzt:%H:%M}"]
        if frei := self._boersenfrei(jetzt):
            z.append(f"🏖 Heute ist Börsenfeiertag in den USA ({frei}) – kein Handel, keine Signale.")
        z += self._drin_kurz(jetzt)
        offen = self.depot.offene()
        if offen:
            z.append("🛒 Offene Kaufsignale:")
            for t in offen:
                r = Papierdepot.rendite(t, t.letzter_kurs or t.einstieg, jetzt, self.cfg)
                z.append(f"• {t.name} {t.richtung.title()} seit {datetime.fromisoformat(t.zeit):%H:%M}: "
                         f"{_pm_prozent(r)} ({_pm_eur(t.einsatz * r)}), Stop {eur(t.stop, symbol=t.waehrung)}")
        elif frei:
            pass
        elif jetzt < ab:
            z.append(f"🛒 Noch kein Kaufsignal – US-Aktien kaufe ich frühestens ab {ab:%H:%M}, wenn der Kursverlauf "
                     "das Signal bestätigt. Dann kommt sofort „🟢 JETZT LONG KAUFEN“ bzw. „🔴 JETZT SHORT KAUFEN“.")
        elif self._keine_kaeufe_mehr(jetzt):
            z.append("🛒 Heute kommt kein neues Kaufsignal mehr: Bis zum Börsenschluss bliebe zu wenig Zeit.")
        else:
            z.append("🛒 Gerade kein Kaufsignal – bei keinem Kandidaten passt schon alles. Sobald es so weit ist, "
                     "kommt sofort „🟢 JETZT …“.")
        heute = jetzt.date().isoformat()
        erledigt = [t for t in self.depot.geschlossene() if t.zeit.startswith(heute)]
        if erledigt:
            z.append("Heute schon erledigt: " + ", ".join(f"{t.name} {t.richtung.title()} {_pm_eur(t.ergebnis_eur)}"
                                                          for t in erledigt[:6]))
        kand = [] if self._keine_kaeufe_mehr(jetzt) else self._schwerpunkt_zuerst(
            [s for s in self._live_kandidaten(self.signale(jetzt) or []) if not self.depot.offen_fuer(s["symbol"])], jetzt)
        if kand:
            z += ["", "🎯 Kandidaten – kaufen erst beim JETZT-Signal:"]
            wort = "vorbörslich" if jetzt.astimezone(NEW_YORK).hour >= 4 else "über Nacht"
            for s in kand[:8]:
                b = self.zustand.get("beobachtet", {}).get(s["symbol"]) or {}  # fällt der Markt, ist inzwischen vielleicht Short näher dran
                richtung = b.get("richtung") or s["_richtung"]
                lang = richtung == "LONG"
                teile = [f"{'🟢' if lang else '🔴'} {s['name']} {richtung.title()}"]
                if zock_haupt(self.cfg) and s.get("atr") and s.get("kurs"):
                    p = zock_plan(lang, float(s["kurs"]), float(s["atr"]) / float(s["kurs"]), self.cfg)
                    teile.append(f"{eur(p['einsatz'], 0)} · ca. {p['hebel']:g}x")
                if jetzt < auf:
                    x = self._ausserboerslich(s["symbol"])
                    if x and x["frisch"]:
                        v = x["veraenderung"]
                        lage = ("kaum bewegt" if abs(v) < 0.002 else
                                "✓ läuft in deine Richtung" if (v > 0) == lang else "✗ läuft gerade dagegen")
                        teile.append(f"{wort} {_pm_prozent(v)} {lage}")
                elif s["symbol"] in self.zustand.get("einstiege", {}):
                    teile.append("heute schon gemeldet")
                else:
                    if satz := fehlt_kurz(b.get("fehlt") or []):
                        teile.append(satz)
                z.append(" · ".join(teile))
        chips = self._schwerpunkt_zeilen(jetzt, vor_start=jetzt < auf)
        if chips:
            leichter = [s for s in (schwerpunkt(self.cfg, jetzt.date()) or {"symbole": []})["symbole"] if s in self._schwerpunkt(jetzt)["symbole"]]
            wo = "Hier" if len(leichter) == len(self._schwerpunkt(jetzt)["symbole"]) else "Bei " + " und ".join(self.namen[s] for s in leichter)
            z += [""] + chips + ([] if self._keine_kaeufe_mehr(jetzt) or not leichter else [f"   → {wo} genügt für ein Kaufsignal schon der bestätigte Ausbruch."])
        if jetzt < auf and self.cfg["markt"].get("update_vorboerse"):
            werte = self._futures_werte(jetzt)
            if werte:
                z += ["", "🌍 " + " · ".join(werte) + " seit US-Schluss"]
        else:
            werte = []
            for name, sym in (self.cfg["markt"].get("update") or {}).items():
                ik = self._intraday(sym, jetzt)
                if ik is not None:
                    werte.append(f"{name} {_pm_prozent(ik['veraenderung'])}")
            if werte:
                z += ["", "🌍 " + " · ".join(werte)]
        termine = [t for t in self.kalender(jetzt).makro(jetzt.date(), jetzt.date())
                   if t.zeitpunkt and t.zeitpunkt > jetzt]
        if termine:
            z.append("⏰ Heute noch: " + ", ".join(f"{t.zeitpunkt.astimezone(BERLIN):%H:%M} {t.titel}" for t in termine[:4]))
        return "\n".join(z)

    def news_ueberblick_text(self, jetzt: datetime, stunden: float = 12, anzahl: int = 10) -> str:
        """Die neuesten Schlagzeilen zu den beobachteten Aktien (auch schon gemeldete) – Meldungen mit klarer
        Stimmung zuerst, je Aktie höchstens zwei, zum Gesamtmarkt höchstens zwei."""
        namen = {a["symbol"]: a["name"] for a in self.cfg["watchlist"]}
        if self.ticker is not None:  # im Dauerlauf: die schnellen Quellen, in ein bis zwei Sekunden
            lage = aktuelle_lage(self.ticker.quellen, self.cfg["watchlist"], stunden, jetzt=jetzt)
            lage = [x for x in lage if x[2].wirkung] or lage[:3]  # Belangloses nur, wenn es sonst gar nichts gibt
            z = [f"📰 Wichtigste Nachrichten der letzten {stunden:g} Stunden"]
            z += [self._news_zeile(sym, m, e, jetzt) for sym, m, e in lage[:min(anzahl, 8)]]
            return "\n".join(z if len(z) > 1 else z + ["Gerade nichts, was deine Aktien bewegen dürfte."])
        nachrichten = _news.sammle_nachrichten(self.cfg, pause_s=0.2, modus="voll")
        bis = jetzt.astimezone(timezone.utc)
        eintraege, gesehen = [], set()
        for sym, meldungen in nachrichten.items():
            if sym != "_MARKT" and sym not in namen:
                continue
            frisch = sorted((m for m in meldungen if m.alter_stunden(bis) <= stunden), key=lambda m: m.zeit, reverse=True)
            n = 0
            for m in frisch:
                if m.id in gesehen or n >= 2:
                    continue
                gesehen.add(m.id)
                n += 1
                eintraege.append((abs(bewerte_titel(m.titel).stimmung) >= 0.2, m.zeit, sym, m))
        eintraege.sort(key=lambda e: (e[0], e[1]), reverse=True)
        z = [f"📰 Neueste Nachrichten zu deinen Aktien (letzte {stunden:g} Std.)"]
        for _, zeit, sym, m in eintraege[:anzahl]:
            st = bewerte_titel(m.titel).stimmung
            zeichen = "📈" if st >= 0.2 else "📉" if st <= -0.2 else "•"
            name = "Markt" if sym == "_MARKT" else namen[sym]
            z.append(f"{zeichen} {name}: {m.titel} ({m.quelle}, {zeit.astimezone(BERLIN):%H:%M})")
        if len(z) == 1:
            z.append("Keine neuen Schlagzeilen in den letzten Stunden.")
        return "\n".join(z)

    def _news_zeile(self, symbol: str, m, e, jetzt: datetime) -> str:
        """„📉 Nvidia (vorbörslich −1,2 %) – Exportregeln und Verbote: House passes … (CNBC, 14:05)“ – das Thema auf
        Deutsch, weil die schnellen Quellen fast alle englisch schreiben."""
        zeichen = "📈" if e.stimmung > 0.15 else "📉" if e.stimmung < -0.15 else "•"
        if isinstance(m, Beitrag):  # „Trump droht mit Zöllen: 100 % auf China“ sagt schon alles
            return f"{zeichen} {m.merktext} ({m.quelle}, {m.zeit.astimezone(BERLIN):%H:%M})"
        name = "Markt" if symbol == "_MARKT" else self.namen.get(symbol, symbol)
        bewegung = self._tagesbewegung(symbol, jetzt) if symbol != "_MARKT" else None
        klammer = f" ({seit_wort(jetzt)} {_pm_prozent(bewegung[1])})" if bewegung else ""
        thema = "" if not e.wirkung or e.klasse in ("Nachricht", "Kurs bewegt sich") else f" – {e.klasse}"
        return f"{zeichen} {name}{klammer}{thema}: {m.titel} ({m.quelle}, {m.zeit.astimezone(BERLIN):%H:%M})"

    def _vorboerse_text(self, jetzt: datetime, auf: datetime) -> str:
        """Marktupdate vor dem US-Start: Futures und vor-/nachbörsliche Kurse seit dem letzten US-Schluss,
        dazu Schlagzeilen zu den größten Bewegungen und die Kandidaten des Tages."""
        z = [f"📈 Marktupdate {jetzt:%H:%M} · US-Börsen öffnen um {auf:%H:%M}"]
        werte = self._futures_werte(jetzt)
        if werte:
            z.append(" · ".join(werte) + " seit US-Schluss")
        chip_werte = self._schwerpunkt_werte(jetzt, vor_start=True)
        z += self._schwerpunkt_zeilen(jetzt, True, chip_werte)
        bewegt = self._bewegt(ohne={w[0] for w in chip_werte})
        grenze = float(self.cfg["live"].get("vorboerse_grenze_prozent", 0.5)) / 100
        gross = [b for b in bewegt if abs(b[2]) >= grenze]
        wort = "🌅 Vorbörslich" if jetzt.astimezone(NEW_YORK).hour >= 4 else "🌙 Über Nacht"
        if gross:
            z.append(f"{wort}: " + " · ".join(f"{n} {_pm_prozent(v)}" for _, n, v in gross[:6]))
        elif bewegt:
            z.append(f"{wort}: alles ruhig (alle {len(bewegt)} Werte unter ±{zahl(grenze * 100, 1)} %)")
        # Schlagzeilen zu den größten Bewegungen – Werte des Schwerpunkts zählen mit. Was vor dem US-Schluss kam, steckt schon im Schlusskurs
        chips_gross, seit = [w for w in chip_werte if abs(w[2]) >= grenze], letzter_us_schluss(jetzt) - timedelta(minutes=30)
        ausgeschrieben, merk = set(), self._merkzettel()
        for sym, n, v in sorted(chips_gross + gross, key=lambda b: -abs(b[2]))[:3]:
            titel, genannt = self._schlagzeile(sym, jetzt, seit=seit, bewegung=v), merk.setdefault("titel_genannt", [])
            if titel and titel not in genannt:  # nur einmal am Tag, nicht in jedem Update
                genannt.append(titel)
                ausgeschrieben.add(sym)
                z.append(f"📰 {n}: {titel}")
        z += self._gruende([b for b in chips_gross + gross if b[0] not in ausgeschrieben], jetzt, seit=seit)
        if not werte and not bewegt and not chip_werte:
            z.append("Vorbörsliche Kurse gerade nicht abrufbar.")
        z += self._neue_schlagzeilen(jetzt)
        kand = self._schwerpunkt_zuerst([s for s in self._live_kandidaten(self.signale(jetzt) or [])
                                         if s.get("region") == "US"], jetzt)
        liste = ", ".join(f"{s['name']} {s['_richtung'].title()}" for s in kand[:8])
        genannt = f"{jetzt:%Y-%m-%d}|{liste}"
        neu = bool(kand) and merk.get("kandidaten_genannt") != genannt  # nur, wenn sich etwas geändert hat
        if neu:
            merk["kandidaten_genannt"] = genannt
            z.append(f"🎯 Kandidaten heute (kaufen frühestens ab {self._kauf_ab(auf):%H:%M}, nur beim JETZT-Signal): {liste}")
        offen = self.depot.offene()
        if offen:
            z.append("💼 Offen (Papierdepot): " + ", ".join(f"{p.name} {p.richtung.title()}" for p in offen))
        bis = jetzt + timedelta(hours=24 if neu else 3)  # alle Termine nur einmal, danach nur die nächsten
        heute = [t for t in self.kalender(jetzt).makro(jetzt.date(), jetzt.date()) if t.zeitpunkt and jetzt < t.zeitpunkt <= bis]
        if heute:
            z.append("⏰ Heute noch: " + ", ".join(f"{t.zeitpunkt.astimezone(BERLIN):%H:%M} {t.titel}" for t in heute[:4]))
        return "\n".join(z + self._reddit_zeile())

    def _plan(self, sig: dict, richtung: str, kandidat: bool, kurs: float, kal: Kalender,
              jetzt: datetime) -> tuple[Position, Risiko | None] | None:
        cfg = self.cfg
        haupt = zock_haupt(cfg)
        status, haltetage, termin = kal.zahlen_regel(sig["symbol"], cfg["risiko"]["max_haltedauer_tage"], jetzt.date())
        if status == "sperre" or (not haupt and status == "kuerzen" and haltetage < 2):
            self.zustand["beobachtet"][sig["symbol"]] = {"name": sig["name"], "richtung": richtung,
                                                         "fehlt": [f"Quartalszahlen {termin.kurz() if termin else ''}"],
                                                         "zeit": jetzt.isoformat(timespec="minutes")}
            return None
        if haupt:
            # Dein Stil: fester Einsatz, höchster noch passender Hebel, noch heute verkaufen. Das vorsichtige
            # Risikomodell (kleiner Hebel über mehrere Tage) würde solche Trades immer ablehnen.
            return zock_position(richtung, kurs, float(sig["atr"]), cfg)[0], None
        alt = sig.get("position") or {}
        max_hebel = alt.get("hebel") or cfg["konto"]["min_hebel"]
        konfidenz = 0.0 if kandidat else float(sig.get("konfidenz") or 0.0)
        pos = berechne_position(richtung, kurs, float(sig["atr"]), konfidenz, cfg, max_hebel=max_hebel, haltetage=haltetage)
        if pos is None or pos.einsatz_eur <= 0:
            return None
        if alt.get("einsatz_eur") and pos.einsatz_eur > alt["einsatz_eur"]:
            # z. B. halbiert wegen Klumpenrisiko oder KI-Bedenken: nicht wieder vergrößern
            skaliere_position(pos, alt["einsatz_eur"] / pos.einsatz_eur, cfg)
        risiko = None
        try:
            ind = berechne_alle(lade_kurse(sig["symbol"]))
            try:
                vix = float(lade_kurse(cfg["markt"]["vix"])["close"].iloc[-1])
            except KeineDaten:
                vix = None
            ko_abstand = abs(kurs - pos.ko_schwelle) / kurs if pos.ko_schwelle else None
            makro = "; ".join(t.kurz() for t in kal.makro(jetzt.date(), naechster_handelstag(jetzt.date())))
            risiko = bewerte_risiko(ind, richtung, ko_abstand, pos.stop_abstand, pos.haltetage, pos.hebel, status,
                                    termin.kurz() if termin else "", makro, vix, None, sig.get("news"), cfg)
        except KeineDaten:
            pass
        if risiko and risiko.score > cfg["risiko"].get("max_risiko_score_trade", 7):
            self.zustand["beobachtet"][sig["symbol"]] = {"name": sig["name"], "richtung": richtung,
                                                         "fehlt": [f"Risiko zu hoch ({risiko.score}/10)"],
                                                         "zeit": jetzt.isoformat(timespec="minutes")}
            return None
        return pos, risiko

    def _einstieg_text(self, sig: dict, t: PapierTrade, pos: Position, risiko: Risiko | None,
                       erfuellt: list[str], kandidat: bool) -> str:
        w = sig.get("waehrung", "€")
        lang = pos.richtung == "LONG"
        z = [f"{'🟢 JETZT LONG KAUFEN' if lang else '🔴 JETZT SHORT KAUFEN'}: {sig['name']} ({sig['symbol']})"]
        if hinweis := handel_hinweis(datetime.fromisoformat(t.zeit)):  # steht ganz oben, damit es schon auf dem Sperrbildschirm zu sehen ist
            z.append(hinweis)
        if t.haltetage == 0 and pos.ko_schwelle:  # das Wichtigste zuerst: So viel zeigt die Mitteilung auf dem Sperrbildschirm
            z += [f"{eur(pos.einsatz_eur, 0)} · {pos.richtung.title()} · ca. {_hebel(pos.hebel)}x · KO "
                  f"{'höchstens' if lang else 'mindestens'} {eur(pos.ko_schwelle, symbol=w)}",
                  f"🛑 Stop {eur(pos.stop, symbol=w)} · 🎯 Ziel {eur(pos.ziel, symbol=w)}", ""]
        tages = t.haltetage == 0  # dein Stil: fester Einsatz, höchster passender Hebel – kein „kleiner Hebel“
        if tages and pos.ko_schwelle:
            z += self._kauf_schritte(sig, t, pos) + ["", f"Warum: {gruende_kurz(erfuellt)}"]
        else:
            z.append(f"Kurs {eur(t.einstieg, symbol=w)} – der Tagesverlauf bestätigt das Signal:")
            z += [f"✓ {e}" for e in erfuellt]
        if sig.get("_trend"):
            z.append(f"⚡ Trend-Trade: {sig['_trend']}. " + ("" if tages else "Kleiner Hebel, eng am Stop bleiben. ")
                     + "Gegenbewegungen kommen oft plötzlich.")
        elif sig.get("_schwerpunkt"):
            kopf, score = f"{sig.get('_zeichen', '🤖')} {sig['_schwerpunkt']}: ", float(sig.get("score") or 0)
            if abs(score) < float(self.cfg["live"].get("kandidat_schwelle", 0.30)):
                z.append(kopf + "Das Tagessignal war nicht eindeutig – hier hat der Kursverlauf die Richtung entschieden.")
            elif (score > 0) == lang:
                z.append(kopf + f"Tagesanalyse und Kursverlauf zeigen beide {'nach oben' if lang else 'nach unten'}.")
            else:
                z.append(kopf + f"Der Kursverlauf hat entschieden – gegen die Tagesanalyse (die sah eher "
                         f"{'Long' if score > 0 else 'Short'}). Besonders eng am Stop bleiben.")
            wild = next((w for w in sig.get("warnungen") or [] if "schwankungsreich" in w), None)
            if wild:
                m = re.search(r"\(([^)]*)\)", wild)
                z.append(f"⚠️ Sonst gesperrt: {sig['name']} schwankt gerade extrem" + (f" ({m.group(1)})" if m else "")
                         + " – nur heute als wichtiger Wert dabei.")
        elif kandidat:
            z.append("(Schwächeres Tagessignal – " + ("erst der Tagesverlauf hat es bestätigt)" if tages
                                                      else "deshalb nur kleiner Hebel)"))
        if tages and pos.ko_schwelle:
            z.append(self._risiko_zeile(sig, t, pos))
            offen = len(self.depot.offene())
            if offen > self.cfg["konto"]["max_positionen"]:
                z.append(f"⚠️ Das ist schon das {offen}. offene Signal – nicht alle gleichzeitig nachmachen.")
            frisch = "ist nur Sekunden alt" if self.speicher is not None and self.speicher.live else \
                "kann ein paar Minuten alt sein"
            z.append(f"⏱ Mein Kurs ({eur(t.einstieg, symbol=w)}) {frisch} – vor dem Kauf in der App prüfen. Das Papierdepot handelt mit.")
            return "\n".join(z)
        z.append("")
        if pos.produkt == "Knock-out":
            z.append(f"Trade Republic: Knock-out {pos.richtung.title()} auf {sig['name']}, KO-Schwelle "
                     f"{'höchstens' if lang else 'mindestens'} {eur(pos.ko_schwelle, symbol=w)} (Hebel ca. {zahl(pos.hebel, 1)}x)")
            z.append(f"Einsatz {eur(pos.einsatz_eur, 0)} · Stop: {sig['name']} {'unter' if lang else 'über'} "
                     f"{eur(pos.stop, symbol=w)} (Zertifikat ca. −{zahl(pos.hebel * pos.stop_abstand * 100, 0)} %)")
            z.append(produkt_suche(sig["name"], lang, t.einstieg, pos.ko_schwelle, w))
        else:
            z.append(f"Aktie direkt kaufen, Einsatz {eur(pos.einsatz_eur, 0)} · Stop-Loss {eur(pos.stop, symbol=w)}")
        z.append(f"Ziel {eur(pos.ziel, symbol=w)} · spätestens nach {pos.haltetage} Handelstagen schließen")
        if risiko:
            ko = (f" · Knock-out-Wahrscheinlichkeit ca. {prozent(risiko.ko_wahrscheinlichkeit)}"
                  if risiko.ko_wahrscheinlichkeit is not None else "")
            z.append(f"Risiko {risiko.score}/10 ({risiko.stufe}){ko}")
        if sig.get("naechste_zahlen"):
            z.append(f"📅 Nächste Zahlen: {sig['naechste_zahlen']}")
        if pos.produkt == "Knock-out" and sig.get("atr") and t.einstieg:
            if zock := zock_vorschlag(float(sig["atr"]) / t.einstieg, lang, t.einstieg, w, self.cfg):
                z.append(zock)
        offen = len(self.depot.offene())
        if offen > self.cfg["konto"]["max_positionen"]:
            z.append(f"⚠️ Das ist schon das {offen}. offene Signal – bei deinem Kapital nicht alle gleichzeitig nachmachen.")
        z.append("⏱ Kurse können bis zu 15 Min verzögert sein – Preis in der App prüfen. Das Papierdepot handelt mit.")
        return "\n".join(z)

    def _kauf_schritte(self, sig: dict, t: PapierTrade, pos: Position) -> list[str]:
        """Dein Stil als kurze Anleitung: fester Einsatz, sehr hoher Hebel, Stop-Loss in der App, noch heute verkaufen."""
        w, name, lang = sig.get("waehrung", "€"), sig["name"], pos.richtung == "LONG"
        p = zock_plan(lang, t.einstieg, float(sig.get("atr") or 0) / t.einstieg, self.cfg)
        stop_p, ziel_p = p["stop_prozent"], p["ziel_prozent"]
        haelfte = "der Hälfte deines Kaufpreises" if abs(stop_p - 0.5) < 1e-9 else \
            f"{zahl((1 - stop_p) * 100, 0)} % deines Kaufpreises"
        schluss = schlussphase_beginn(t.region, datetime.fromisoformat(t.zeit))
        # Suchbereich: von der empfohlenen KO-Schwelle bis zu einer etwas sichereren
        von, bis = sorted((pos.ko_schwelle, p["ko_sicher"]))
        h_min = t.einstieg / abs(t.einstieg - p["ko_sicher"])
        return ["In Trade Republic:",
                f"1. {name} → Derivate → Knock-out → {'Long' if lang else 'Short'}",
                f"2. KO-Schwelle zwischen {eur(von, symbol=w)} und {eur(bis, symbol=w)} (Hebel {zahl(h_min, 0)}–{_hebel(pos.hebel)}x) – "
                "das mit dem kleinsten Spread, am besten „Open End“",
                f"3. Für {eur(pos.einsatz_eur, 0)} kaufen",
                f"4. Sofort Stop-Loss-Order bei {haelfte} (−{eur(pos.verlust_bei_stop_eur, 0)})",
                f"5. Bei ca. +{zahl(ziel_p * 100, 0)} % (+{eur(pos.gewinn_bei_ziel_eur, 0)}) verkaufen – ich melde mich. "
                f"Spätestens um {schluss:%H:%M} raus, nicht über Nacht."]

    def _risiko_zeile(self, sig: dict, t: PapierTrade, pos: Position) -> str:
        """Ein ehrlicher Satz zum Knock-out-Risiko."""
        p = zock_plan(pos.richtung == "LONG", t.einstieg, float(sig.get("atr") or 0) / t.einstieg, self.cfg)
        pz = lambda x: f"{zahl(x * 100, 1)} %"  # noqa: E731
        if p["wild"]:
            return (f"⚠️ {sig['name']} schwankt extrem ({pz(p['atr_anteil'])} am Tag) – selbst {_hebel(pos.hebel)}x ist "
                    "dafür eigentlich zu viel. Knock-out sehr wahrscheinlich – lieber auslassen.")
        return (f"⚠️ {sig['name']} schwankt im Schnitt {pz(p['atr_anteil'])} am Tag, der Knock-out liegt nur {pz(p['abstand'])} "
                f"entfernt: Die {eur(pos.einsatz_eur, 0)} können in Minuten ganz weg sein.")

    # 7. Abendbilanz --------------------------------------------------
    def _abendbilanz(self, jetzt: datetime):
        z = self.zustand
        ab = _uhrzeit(self.cfg["live"]["abendbilanz_uhrzeit"])
        schluss = us_schluss_berlin(jetzt)
        if regionen(self.cfg) == {"US"} and schluss and schluss.hour < 21:  # halber Handelstag: Bilanz entsprechend früher
            ab = min(ab, (schluss - timedelta(minutes=20)).time())
        if (jetzt.weekday() >= 5 or z["abendbilanz"] == jetzt.date().isoformat() or jetzt.time() < ab or self._boersenfrei(jetzt)):
            return
        z["abendbilanz"] = jetzt.date().isoformat()
        kopf, _, rest = self.bilanz_text(jetzt, woche=jetzt.weekday() == 4).partition("\n")
        hinweis = self.abend_hinweis(jetzt)  # Das steht oben: Bis 22 Uhr lässt sich noch etwas tun
        self.senden("\n".join([kopf, *([hinweis, ""] if hinweis else []), rest]), art="bericht")

    def bilanz_text(self, jetzt: datetime, woche: bool = False) -> str:
        tagstart = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
        z = [f"🌙 Bilanz {WT[jetzt.weekday()]} {jetzt:%d.%m.} (Papierdepot)"]
        if any(str(v).startswith(jetzt.date().isoformat()) for v in self.zustand.get("einstiege", {}).values()) \
                and self.cfg["live"].get("zock", {}).get("aktiv") and not zock_haupt(self.cfg):
            z.append("🎰 Zock-Varianten (50–150x) von heute noch offen? Jetzt schließen – über Nacht ist das zu gefährlich.")
        heute_zu = self.depot.geschlossene(tagstart.isoformat())
        if heute_zu:
            for t in heute_zu:
                z.append(f"{'✅' if (t.ergebnis_eur or 0) > 0 else '❌'} {t.name} {t.richtung.title()}: "
                         f"{_pm_eur(t.ergebnis_eur)} ({grund_text(t)})")
            z.append(f"Summe heute: {_pm_eur(sum(t.ergebnis_eur or 0 for t in heute_zu))}")
        else:
            z.append("Heute keine Position geschlossen.")
        offen = self.depot.offene()
        if offen:
            z += ["", "Offen:"]
            for t in offen:
                r = Papierdepot.rendite(t, t.letzter_kurs or t.einstieg, jetzt, self.cfg)
                z.append(f"• {t.name} {t.richtung.title()} seit {datetime.fromisoformat(t.zeit):%d.%m.}: "
                         f"{_pm_prozent(r)} ({_pm_eur(t.einsatz * r)}), Stop {eur(t.stop, symbol=t.waehrung)}"
                         + (" (Einstand)" if t.einstand else ""))
        if woche:
            montag = tagstart - timedelta(days=jetzt.weekday())
            bw = self.depot.bilanz(seit=montag.isoformat(), cfg=self.cfg, jetzt=jetzt)
            z += ["", f"📅 Woche: {bw['trades']} {'Trade' if bw['trades'] == 1 else 'Trades'}, "
                      f"{bw['gewinner']} Gewinner, Summe {_pm_eur(bw['summe_eur'])}"]
            naechster_montag = (montag + timedelta(days=7)).date()
            termine = self.kalender(jetzt).woche(naechster_montag, {a["symbol"] for a in self.cfg["watchlist"]})
            if termine:
                z.append("Termine nächste Woche:")
                z += [f"• {t.kurz(self.namen)}" for t in termine[:10]]
        gesamt = self.depot.bilanz(cfg=self.cfg, jetzt=jetzt)
        if gesamt["trades"]:
            pf = f", Profit-Faktor {zahl(gesamt['profit_faktor'])}" if gesamt["profit_faktor"] else ""
            ko = f", Knock-outs {gesamt['knockouts']}" if gesamt["knockouts"] else ""
            z += ["", f"Seit Start: {gesamt['trades']} {'Trade' if gesamt['trades'] == 1 else 'Trades'}, "
                      f"Trefferquote {prozent(gesamt['trefferquote'])}, "
                      f"Summe {_pm_eur(gesamt['summe_eur'])}{pf}{ko}"]
        if self.ki.aktiv and self.ki.kosten_heute() > 0:
            z.append(f"KI-Kosten heute: ca. {zahl(self.ki.kosten_heute())} $")
        return "\n".join(z)

    # ------------------------------------------------------------ Befehle (Telegram)
    def befehl(self, name: str, arg: str = "", jetzt: datetime | None = None) -> str:
        jetzt = (jetzt or datetime.now(BERLIN)).astimezone(BERLIN)
        name = name.lower()
        if name in ("start", "hilfe", "help"):
            return HILFE
        if name == "pause":
            self.zustand["pause"] = True
            self.speichern()
            return ("⏸ Pausiert: keine Einstiegs- und News-Meldungen. Ausstiege offener Positionen, "
                    "Markt-Schocks und der Tagesbericht kommen weiter. /weiter zum Fortsetzen.")
        if name == "weiter":
            self.zustand["pause"] = False
            self.speichern()
            return "▶️ Weiter – alle Meldungen sind wieder aktiv."
        if name == "signale":
            return self.signale_text(jetzt)
        if name == "status":
            return self.status_text(jetzt)
        if name == "bilanz":
            return self.bilanz_text(jetzt, woche=True)
        if name == "termine":
            return self.termine_text(jetzt)
        if name == "aktie":
            return self.aktie_text(arg)
        if name == "analyse":
            return self.analyse_text(arg, jetzt)
        if name == "risiko":
            return self.risiko_text(jetzt)
        if name == "bericht":
            self.erstelle_tagesbericht(jetzt)
            self.speichern()
            return ""
        return f"Unbekannter Befehl /{name}. /hilfe zeigt alle Befehle."

    def _finde(self, suche: str) -> dict | None:
        daten = self.bericht()
        if not daten or not suche:
            return None
        s = suche.strip().lower()
        signale = daten.get("signale", [])
        for sig in signale:
            if sig["symbol"].lower() in (s, f"{s}.de") or sig["name"].lower() == s:
                return sig
        return next((sig for sig in signale if sig["name"].lower().startswith(s)), None)

    def signale_text(self, jetzt: datetime) -> str:
        daten = self.bericht()
        if not daten:
            return "Noch kein Tagesbericht vorhanden. /bericht erstellt ihn jetzt."
        stand = datetime.fromisoformat(daten["zeit"]).astimezone(BERLIN)
        z = [f"📊 Signale vom {WT[stand.weekday()]} {stand:%d.%m. %H:%M}"]
        trades = [s for s in daten["signale"] if s["aktion"] in ("LONG", "SHORT") and s.get("position")]
        for s in trades:
            p = s["position"]
            w = s.get("waehrung", "€")
            z.append(f"{'🟢' if s['aktion'] == 'LONG' else '🔴'} {s['aktion']}-Kandidat {s['name']}: Hebel {zahl(p['hebel'], 1)}x, "
                     f"Stop {eur(p['stop'], symbol=w)}, Risiko {s.get('risiko_score', '?')}/10")
        if not trades:
            z.append("Kein Trade heute.")
        kand = [s for s in self._live_kandidaten(daten["signale"]) if s["_kandidat"]]
        if kand:
            z.append("👀 Kandidaten: " + ", ".join(f"{s['name']} ({s['_richtung'].title()})" for s in kand[:8]))
        if stand.date() != jetzt.date():
            z.append("(Bericht ist nicht von heute – /bericht für einen neuen)")
        return "\n".join(z)

    def status_text(self, jetzt: datetime) -> str:
        z = [f"📍 Status {jetzt:%d.%m. %H:%M}",
             f"Pause: {'ja' if self.zustand['pause'] else 'nein'} · "
             + (f"KI: über dein Claude-Abo ({self.ki.abo_aufrufe_heute()} von {self.ki.abo_max} Aufrufen heute)"
                if self.ki.aktiv and self.ki.zugang == "abo"
                else f"KI: API ({zahl(self.ki.kosten_heute())} $ von {zahl(self.ki.budget)} $ heute)" if self.ki.aktiv
                else f"KI: aus{' – ' + self.ki.hinweis if self.ki.hinweis else ''}")]
        offen = self.depot.offene()
        z.append(f"Offene Positionen ({len(offen)}):" if offen else "Keine offenen Positionen.")
        for t in offen:
            kurs = t.letzter_kurs or t.einstieg
            r = Papierdepot.rendite(t, kurs, jetzt, self.cfg)
            z.append(f"• {t.name} {t.richtung.title()} seit {datetime.fromisoformat(t.zeit):%d.%m. %H:%M}: "
                     f"{_pm_prozent(r)} ({_pm_eur(t.einsatz * r)}), Kurs {eur(kurs, symbol=t.waehrung)}, "
                     f"Stop {eur(t.stop, symbol=t.waehrung)}{' (Einstand)' if t.einstand else ''}")
        beob = {k: v for k, v in self.zustand.get("beobachtet", {}).items() if v.get("fehlt")}
        if beob:
            z.append("Live beobachtet:")
            for v in list(beob.values())[:8]:
                z.append(f"• {v['name']} {v['richtung'].title()} – {fehlt_kurz(v['fehlt'])}")
        termine = [t for t in self.kalender(jetzt).termine
                   if (t.zeitpunkt > jetzt if t.zeitpunkt else t.tag >= jetzt.date())][:3]
        if termine:
            z.append("Als Nächstes: " + " | ".join(t.kurz(self.namen) for t in termine))
        return "\n".join(z)

    def termine_text(self, jetzt: datetime) -> str:
        termine = self.kalender(jetzt).woche(jetzt.date(), {a["symbol"] for a in self.cfg["watchlist"]})
        if not termine:
            return "📅 In den nächsten 7 Tagen keine bekannten Termine (oder Quellen nicht erreichbar)."
        return "📅 Termine (7 Tage)\n" + "\n".join(f"• {t.kurz(self.namen)}" for t in termine)

    def aktie_text(self, suche: str) -> str:
        sig = self._finde(suche)
        if sig is None:
            return f"„{suche}“ nicht in der Watchlist gefunden. Beispiel: /aktie SAP"
        w = sig.get("waehrung", "€")
        z = [f"{sig['name']} ({sig['symbol']}): {sig['aktion']} · Score {zahl(sig['score'])} · Kurs {eur(sig['kurs'], symbol=w)}"]
        r = sig.get("risiko_details") or {}
        if sig.get("risiko_score"):
            z.append(f"Risiko {sig['risiko_score']}/10" + (f" – {'; '.join(r.get('faktoren', [])[:3])}" if r.get("faktoren") else ""))
        z += [f"• {g}" for g in sig.get("gruende", [])[:5]]
        z += [f"⚠️ {w_}" for w_ in sig.get("warnungen", [])[:3]]
        p = sig.get("position")
        if p:
            z.append(f"Plan: Hebel {zahl(p['hebel'], 1)}x, KO {eur(p['ko_schwelle'], symbol=w)}, Stop {eur(p['stop'], symbol=w)}, "
                     f"Ziel {eur(p['ziel'], symbol=w)}, Einsatz {eur(p['einsatz_eur'], 0)}")
        if sig.get("naechste_zahlen"):
            z.append(f"📅 Zahlen: {sig['naechste_zahlen']}")
        a = sig.get("tiefenanalyse")
        if a:
            z.append(f"🔎 KI: {a.get('urteil')}, Risiko {str(a.get('risiko', '')).replace('_', ' ')} – {a.get('begruendung', '')}")
        t = self.depot.offen_fuer(sig["symbol"])
        if t:
            z.append(f"Papierdepot: {t.richtung.title()} offen seit {datetime.fromisoformat(t.zeit):%d.%m. %H:%M}, "
                     f"Einstieg {eur(t.einstieg, symbol=t.waehrung)}, Stop {eur(t.stop, symbol=t.waehrung)}")
        b = self.zustand.get("beobachtet", {}).get(sig["symbol"])
        if b and b.get("fehlt"):
            z.append(f"Live: {fehlt_kurz(b['fehlt'], 3)}")
        return "\n".join(z)

    def analyse_text(self, suche: str, jetzt: datetime) -> str:
        if not self.ki.verfuegbar():
            return (f"KI nicht verfügbar: {self.ki.hinweis or 'nicht eingerichtet (README, Abschnitt 7)'}\n"
                    f"/aktie {suche or 'SAP'} zeigt dir alles, was ohne KI da ist.")
        sig = self._finde(suche)
        if sig is None:
            return f"„{suche}“ nicht gefunden. Beispiel: /analyse NVDA"
        a = tiefenanalyse(self.ki, self.cfg, sig, termine_text(self.kalender(jetzt), sig["symbol"], jetzt.date()), neu=True)
        if not a:
            return f"KI-Recherche für {sig['name']} fehlgeschlagen{': ' + self.ki.hinweis if self.ki.hinweis else ''}."
        z = [f"🔎 KI-Recherche {sig['name']}: {a.get('urteil')}, Risiko {str(a.get('risiko', '')).replace('_', ' ')}",
             a.get("begruendung", ""), f"Nächster Termin: {a.get('naechster_termin', '–')}"]
        z += [f"• {r}" for r in a.get("hauptrisiken", [])]
        z += [f"🔗 {q['titel'][:60]}: {q['url']}" for q in a.get("quellen", [])[:4]]
        z.append(f"(über dein Claude-Abo, Aufruf {self.ki.abo_aufrufe_heute()} von {self.ki.abo_max} heute)"
                 if self.ki.zugang == "abo" else f"(Kosten heute bisher ca. {zahl(self.ki.kosten_heute())} $)")
        return "\n".join(z)

    def risiko_text(self, jetzt: datetime) -> str:
        daten = self.bericht() or {}
        z = ["⚖️ Risiko-Überblick", "Markt: " + " · ".join(daten.get("markt", ["unbekannt"]))]
        for region, ik in self._markt_ik.items():
            z.append(f"{region} heute: {_pm_prozent(ik['veraenderung'])}")
        offen = self.depot.offene()
        for t in offen:
            kurs = t.letzter_kurs or t.einstieg
            if t.ko:
                z.append(f"• {t.name} {t.richtung.title()}: KO {zahl(abs(kurs - t.ko) / kurs * 100, 1)} % entfernt, "
                         f"Stop {zahl(abs(kurs - t.stop) / kurs * 100, 1)} % entfernt")
        riskant = sorted([s for s in daten.get("signale", []) if s.get("risiko_score")],
                         key=lambda s: -s["risiko_score"])[:5]
        if riskant:
            z.append("Höchstes Risiko in der Watchlist:")
            for s in riskant:
                f = (s.get("risiko_details") or {}).get("faktoren", [])
                z.append(f"• {s['name']} {s['risiko_score']}/10" + (f" – {f[0]}" if f else ""))
        sperre = self.kalender(jetzt).makro_sperre(jetzt, self.cfg.get("termine", {}).get("makro_sperre_minuten", 30))
        if sperre:
            z.append(f"⏰ Gerade Sperrzeit wegen: {sperre.kurz()}")
        return "\n".join(z)
