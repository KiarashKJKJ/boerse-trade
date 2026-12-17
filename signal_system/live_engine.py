"""Live-Modus: Ein Durchlauf (tick) prüft Kurse, Nachrichten und Termine und meldet sich
per Telegram, sobald etwas zu tun ist.

Je nach Uhrzeit:
  1. Tagesbericht (ab 07:45, einmal pro Handelstag)
  2. Vorwarnung vor wichtigen Wirtschaftsdaten (45 Min vorher)
  3. Markt-Schock (Index fällt/steigt stark, VIX springt)
  4. Neue Nachrichten (schnelle Quellen bei jedem Durchlauf, alle Quellen alle 30 Min)
  5. Offene Papier-Positionen: Knock-out, Stop, Ziel, Einstand, Haltedauer, Zahlen, News
  6. Einstiege: „🟢 JETZT LONG KAUFEN …“, sobald der Tagesverlauf das Signal bestätigt
  7. Abendbilanz (22:15), freitags mit Wochenbilanz und den Terminen der nächsten Woche

Was schon gemeldet wurde, steht in data/live_zustand.json (keine doppelten Meldungen).
"""
from __future__ import annotations

import json
import re
import traceback
from datetime import datetime, time, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

import pandas as pd

from .claude_news import ClaudeAnalyse
from .config import ordner, regionen, schwerpunkt
from .data import KeineDaten, lade_kurse
from .indicators import berechne_alle
from .intraday import ausserboerslich, kennzahlen, lade_intraday
from .kalender import Kalender
from .ki import KI
from .live_logik import (einstiegsfenster, markt_offen, pruefe_einstieg, pruefe_position, schlussphase,
                         schlussphase_beginn)
from . import news as _news
from .newsalarm import pruefe_news
from .notify import sende, sende_datei
from .papierdepot import Papierdepot, PapierTrade
from .report import eur, lade_aktuell, prozent, zahl
from .risikomodell import Risiko, bewerte_risiko
from .risk import Position, berechne_position, skaliere_position, zock_haupt, zock_plan, zock_position
from .sentiment import bewerte_titel
from .tageslauf import INDEX_NAMEN, fuehre_tageslauf, lade_kalender, naechster_handelstag, termine_text
from .tiefenanalyse import tiefenanalyse

BERLIN = ZoneInfo("Europe/Berlin")
WT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
NEW_YORK = ZoneInfo("America/New_York")


def us_eroeffnung_berlin(jetzt: datetime) -> datetime:
    """US-Börsenstart (9:30 New York) in deutscher Zeit – meist 15:30, wegen unterschiedlicher
    Sommerzeit-Umstellung ein paar Wochen im Jahr 14:30."""
    ny = jetzt.astimezone(NEW_YORK)
    return ny.replace(hour=9, minute=30, second=0, microsecond=0).astimezone(BERLIN)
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


def _pm_eur(x: float | None) -> str:
    if x is None:
        return "–"
    return ("+" if x > 0 else "−" if x < 0 else "±") + eur(abs(x), 0)


def _pm_prozent(x: float | None) -> str:
    if x is None:
        return "–"
    return ("+" if x > 0 else "−" if x < 0 else "±") + f"{zahl(abs(x) * 100, 1)} %"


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


class LiveEngine:
    def __init__(self, cfg: dict, senden: Callable[[str], None] | None = None, kalender: Kalender | None = None,
                 tageslauf: Callable | None = None, log: Callable[[str], None] = print):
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
        self._tageslauf = tageslauf or fuehre_tageslauf
        self.log = log
        self.protokoll: list[str] = []
        self.hinweise: list[str] = []
        self._markt_ik: dict[str, dict] = {}
        self.namen = {a["symbol"]: a["name"] for a in cfg["watchlist"]}

    # ------------------------------------------------------------ Zustand & Senden
    def _lade_zustand(self) -> dict:
        try:
            gespeichert = json.loads(self._zustand_pfad.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            gespeichert = {}
        return {**json.loads(json.dumps(STANDARD_ZUSTAND)), **gespeichert}

    def speichern(self):
        self._zustand_pfad.write_text(json.dumps(self.zustand, ensure_ascii=False, indent=1), encoding="utf-8")
        self.depot.speichern()
        self.claude.speichern()

    def senden(self, text: str):
        if not text:
            return
        if not self._fokus_erlaubt(text):
            self.log(f"(Fokus: nicht gesendet) {text.splitlines()[0]}")
            return
        self.protokoll.append(text)
        self.log(f"--- Nachricht ---\n{text}\n")
        if self._senden is not None:
            self._senden(text)
        else:
            sende(text, self.cfg)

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
            self.senden(kopf + "\n\n" + "\n\n".join(zeilen) + f"\n\nFokus bis {datetime.fromisoformat(f['bis']):%H:%M}.")

    def _neuer_tag(self, jetzt: datetime):
        heute = jetzt.date().isoformat()
        if self.zustand["datum"] != heute:
            self.zustand.update(datum=heute, gewarnt=[], einstiege={}, beobachtet={}, tagesbericht_fehler=0,
                                vorgewarnt=[])
        self.zustand["news_sperre"] = {k: v for k, v in self.zustand["news_sperre"].items()
                                       if datetime.fromisoformat(v["bis"]) > jetzt}

    def kalender(self, jetzt: datetime) -> Kalender:
        if self._kalender_fest is not None:
            return self._kalender_fest
        if (self._kalender is None or self._kalender_zeit is None or self._kalender_zeit.date() != jetzt.date()
                or jetzt - self._kalender_zeit > timedelta(hours=3)):
            self._kalender = lade_kalender(self.cfg, jetzt, self.hinweise)
            self._kalender_zeit = jetzt
        return self._kalender

    def bericht(self) -> dict | None:
        return lade_aktuell()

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
        ik = kennzahlen(df, info)
        if ik is None or ik["datum"] != jetzt.astimezone(df.index.tz).date():
            return None  # Feiertag oder veraltete Daten
        return ik

    # ------------------------------------------------------------ Ein Durchlauf
    def tick(self, jetzt: datetime | None = None) -> list[str]:
        jetzt = (jetzt or datetime.now(BERLIN)).astimezone(BERLIN)
        start = len(self.protokoll)
        self._neuer_tag(jetzt)
        self._markt_ik = {}
        schritte = (self._aufraeumen, self._fokus, self._tagesbericht, self._makro_vorwarnung, self._markt_check, self._us_eroeffnung, self._boersenstart,
                    self._news, self._positionen, self._einstiege, self._marktupdate, self._abendbilanz)
        if self.fokus_aktiv(jetzt):
            # Fokus: nur die eigenen Werte (jede Minute) und Markt-Schocks – der Rest holt danach auf
            schritte = (self._fokus, self._markt_check)
        for schritt in schritte:
            try:
                schritt(jetzt)
            except Exception as e:  # ein Fehler in einem Schritt soll die anderen nicht aufhalten
                self.log(f"Fehler in {schritt.__name__}: {type(e).__name__}: {e}\n{traceback.format_exc(limit=4)}")
        self.speichern()
        return self.protokoll[start:]

    # 1. Tagesbericht ------------------------------------------------
    def _tagesbericht(self, jetzt: datetime):
        z = self.zustand
        if (jetzt.weekday() >= 5 or z["tagesbericht"] == jetzt.date().isoformat()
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
        self.senden(erg.telegram)
        if self._senden is None:
            sende_datei(erg.pfade["html"], "Ausführlicher Bericht – im Browser öffnen", self.cfg)
        try:
            self.senden(self.fahrplan_text(jetzt))
        except Exception as e:  # der Fahrplan ist Zugabe, der Bericht ist schon raus
            self.log(f"Fahrplan nicht möglich: {e}")

    # 2. Wirtschaftstermine ------------------------------------------
    def _makro_vorwarnung(self, jetzt: datetime):
        vorlauf = self.cfg["live"].get("makro_vorwarnung_minuten", 45)
        sperre = self.cfg.get("termine", {}).get("makro_sperre_minuten", 30)
        for t in self.kalender(jetzt).termine:
            zp = t.zeitpunkt
            if t.art != "makro" or zp is None:
                continue
            minuten = (zp - jetzt).total_seconds() / 60
            schluessel = f"makro|{t.zeit}|{t.titel}"
            if not 0 < minuten <= vorlauf or schluessel in self.zustand["gewarnt"]:
                continue
            self.zustand["gewarnt"].append(schluessel)
            zeilen = [f"⏰ In {round(minuten)} Min ({zp.astimezone(BERLIN):%H:%M} Uhr): {t.titel}",
                      f"{sperre} Min davor bis {sperre} Min danach meldet das System keine neuen Einstiege – "
                      "Kurssprünge in beide Richtungen möglich."]
            offen = self.depot.offene()
            if offen:
                zeilen.append("Offene Positionen: " + ", ".join(f"{p.name} {p.richtung.title()}" for p in offen)
                              + " – Stops prüfen.")
            self.senden("\n".join(zeilen))

    # 3a. US-Eröffnung (meist 15:30 Uhr) ------------------------------
    def _us_eroeffnung(self, jetzt: datetime):
        """Die Nasdaq-/NYSE-Eröffnung bewegt auch deutsche Aktien. Vorher: Ausblick über den
        Nasdaq-Future, danach: wie der Start gelaufen ist. Einstiegs-Pause rund um die Eröffnung
        und der US-Markt als zusätzlicher Filter für deutsche Aktien stehen in _einstiege."""
        if jetzt.weekday() >= 5:
            return
        auf = us_eroeffnung_berlin(jetzt)
        gewarnt = self.zustand["gewarnt"]
        minuten = (jetzt - auf).total_seconds() / 60
        if -30 <= minuten < 0 and "us|vorab" not in gewarnt:
            gewarnt.append("us|vorab")
            self.senden(self._us_vorab_text(jetzt, auf))
        elif 10 <= minuten < 60 and "us|start" not in gewarnt:
            ik = self._markt_ik.get("US") or self._intraday(self.cfg["markt"]["indizes"].get("US", "^GSPC"), jetzt)
            if ik is None:
                return
            gewarnt.append("us|start")
            sym = self.cfg["markt"].get("nasdaq", "^IXIC")
            nasdaq = self._intraday(sym, jetzt) if sym else None
            self.senden(self._us_start_text(auf, ik, nasdaq))

    # ------------------------------------------------------------ Börsenstart der Schwerpunkt-Werte
    def _start_einstellung(self, jetzt: datetime) -> tuple[dict, dict, float] | None:
        """(Schwerpunkt, Einstellungen, Minuten seit US-Start) – nur an Tagen mit `schwerpunkt.boersenstart`."""
        sp = schwerpunkt(self.cfg, jetzt.date())
        bs = (sp or {}).get("boersenstart")
        if not sp or not bs or jetzt.weekday() >= 5:
            return None
        return sp, bs, (jetzt - us_eroeffnung_berlin(jetzt)).total_seconds() / 60

    def startphase(self, jetzt: datetime | None = None) -> bool:
        """Läuft gerade die Zeit rund um den US-Start, in der jede Minute geprüft wird?"""
        jetzt = (jetzt or datetime.now(BERLIN)).astimezone(BERLIN)
        e = self._start_einstellung(jetzt)
        return bool(e) and -float(e[1].get("vorher_minuten", 10)) <= e[2] <= float(e[1].get("bis_minuten", 60))

    def _boersenstart(self, jetzt: datetime):
        """Für die Werte des Schwerpunkts rund um den US-Start: kurz vorher ein Überblick (vorbörslich),
        direkt zum Start wie sie eröffnen und danach im festen Takt (z. B. 15:35, 15:40 …) ein Zwischenstand –
        ab dem Ende der ersten 30 Minuten mit den Kursen, ab denen ein Kaufsignal kommen kann."""
        e = self._start_einstellung(jetzt)
        if not e:
            return
        sp, bs, minuten = e
        takt = max(1.0, float(bs.get("takt_minuten", 5)))
        z = self.zustand.get("boersenstart") or {}
        if z.get("datum") != jetzt.date().isoformat():
            z = {"datum": jetzt.date().isoformat(), "vorab": False, "takt": -1}
        self.zustand["boersenstart"] = z
        auf = us_eroeffnung_berlin(jetzt)
        if -float(bs.get("vorher_minuten", 10)) <= minuten < 0:
            if not z["vorab"]:
                z["vorab"] = True
                self.senden(self._start_vorab_text(jetzt, auf, sp, takt))
            return
        if minuten < 0 or minuten > float(bs.get("bis_minuten", 60)):
            return
        if minuten < float(bs.get("start_ab_minuten", 2)):
            return  # die allerersten Kurse sind oft noch vorbörslich – den offiziellen Eröffnungskurs abwarten
        stufe = int(minuten // takt)
        if stufe <= z["takt"]:
            return
        text = self._start_text(jetzt, auf, sp, takt, erste=z["takt"] < 0 and stufe == 0)
        if text:  # ohne Kurse (Daten kommen ein paar Minuten verzögert) beim nächsten Durchlauf erneut
            z["takt"] = stufe
            self.senden(text)

    def _start_vorab_text(self, jetzt: datetime, auf: datetime, sp: dict, takt: float) -> str:
        namen = {a["symbol"]: a["name"] for a in self.cfg["watchlist"]}
        z = [f"⏰ Gleich US-Start ({auf:%H:%M}) – {sp['name']} vorbörslich:"]
        for sym in sp["symbole"]:
            x = self._ausserboerslich(sym)
            if x and x["frisch"]:
                z.append(f"• {namen.get(sym, sym)} {eur(x['kurs'], symbol='$')} ({_pm_prozent(x['veraenderung'])} seit gestern)")
            else:
                z.append(f"• {namen.get(sym, sym)}: noch kein vorbörslicher Kurs")
        werte = self._futures_werte()
        if werte:
            z.append("🌍 " + " · ".join(werte) + " seit US-Schluss")
        for sym in sp["symbole"]:
            s = self.zustand.get("news_sperre", {}).get(sym) or {}
            if s.get("titel") and s.get("zeit") and jetzt - datetime.fromisoformat(s["zeit"]) <= timedelta(hours=18):
                z.append(f"📰 {namen.get(sym, sym)}: {s['titel']}")
        z.append(f"Um {auf:%H:%M} und danach alle {takt:g} Minuten kommt ein Zwischenstand. Kaufsignale frühestens ab "
                 f"{auf + timedelta(minutes=30):%H:%M}, wenn der Kurs die Richtung bestätigt.")
        return "\n".join(z)

    def _start_text(self, jetzt: datetime, auf: datetime, sp: dict, takt: float, erste: bool) -> str | None:
        namen = {a["symbol"]: a["name"] for a in self.cfg["watchlist"]}
        zeilen, da = [], 0
        for sym in sp["symbole"]:
            n, ik = namen.get(sym, sym), self._intraday(sym, jetzt)
            if ik is None:
                zeilen.append(f"• {n}: noch keine Kurse")
                continue
            da += 1
            w = "€" if sym.endswith(".DE") else "$"
            if erste:
                zeilen.append(f"• {n} eröffnet bei {eur(ik['eroeffnung'], symbol=w)} "
                              f"({_pm_prozent(ik['eroeffnung'] / ik['vortag'] - 1)} zu gestern), "
                              f"jetzt {eur(ik['kurs'], symbol=w)}")
                continue
            hoch, trend = ik["kurs"] > ik["vwap"], ik["ema9"] > ik["ema21"]
            zeichen = "🟢" if hoch and trend else "🔴" if not hoch and not trend else "➖"
            lage = ("über dem Tagesdurchschnitt, Trend aufwärts" if zeichen == "🟢" else
                    "unter dem Tagesdurchschnitt, Trend abwärts" if zeichen == "🔴" else "gemischt")
            zeilen.append(f"{zeichen} {n} {eur(ik['kurs'], symbol=w)} · {_pm_prozent(ik['veraenderung'])} heute · "
                          f"seit Eröffnung ({eur(ik['eroeffnung'], symbol=w)}) {_pm_prozent(ik['kurs'] / ik['eroeffnung'] - 1)}"
                          f" · {lage}")
            if sym in self.zustand.get("einstiege", {}):
                zeilen.append("   → heute schon gemeldet")
            elif ik["or_fertig"]:
                zeilen.append(f"   → Long über {eur(ik['or_hoch'], symbol=w)} · Short unter {eur(ik['or_tief'], symbol=w)}")
        if not da:
            return None
        ab = auf + timedelta(minutes=30)
        if erste:
            z = [f"🔔 US-Start {jetzt:%H:%M} – so starten {sp['name']}:"] + zeilen
            werte = []
            for name, sym in (self.cfg["markt"].get("update") or {}).items():
                ik = self._intraday(sym, jetzt)
                if ik is not None:
                    werte.append(f"{name} {_pm_prozent(ik['veraenderung'])}")
            if werte:
                z.append("🌍 " + " · ".join(werte))
            z.append(f"Nächster Zwischenstand um {auf + timedelta(minutes=takt):%H:%M}. Bis {ab:%H:%M} keine Käufe – "
                     "die ersten 30 Minuten sind die wildesten.")
            return "\n".join(z)
        z = [f"📊 Zwischenstand {jetzt:%H:%M} – {sp['name']}"] + zeilen
        if jetzt < ab:
            z.append(f"Kaufsignale frühestens ab {ab:%H:%M}.")
        else:
            z.append("Steigt der Kurs über die Long-Marke (bzw. fällt unter die Short-Marke) und passt der Rest, "
                     "kommt sofort „🟢 JETZT LONG KAUFEN“ bzw. „🔴 JETZT SHORT KAUFEN“.")
        return "\n".join(z)

    def _us_vorab_text(self, jetzt: datetime, auf: datetime) -> str:
        z = [f"🇺🇸 Gleich {auf:%H:%M} Uhr: US-Börsen öffnen (Nasdaq, NYSE)"]
        try:
            future = self.cfg["markt"].get("us_future", "NQ=F")
            if not future:
                raise KeineDaten("kein Future eingestellt")
            _, info = lade_intraday(future)
            v = info["kurs"] / info["vortag"] - 1
            stimmung = ("eher freundlicher Start erwartet" if v > 0.003 else
                        "eher schwacher Start erwartet" if v < -0.003 else "kaum verändert – Richtung offen")
            z.append(f"Nasdaq-Future {_pm_prozent(v)} seit gestern → {stimmung}")
        except (KeineDaten, KeyError, TypeError, ZeroDivisionError):
            z.append("Nasdaq-Future gerade nicht abrufbar.")
        z.append(f"• {auf:%H:%M}–{auf + timedelta(minutes=15):%H:%M}: keine neuen Einstiege – die ersten Minuten "
                 "sind die wildesten" + (", auch deutsche Aktien springen dann oft." if "DE" in regionen(self.cfg) else "."))
        offen = self.depot.offene()
        if offen:
            z.append("• Offene Positionen im Blick behalten: " + ", ".join(f"{p.name} {p.richtung.title()}" for p in offen))
        us = [f"{s['name']} ({s['_richtung'].title()})" for s in self._live_kandidaten(self.signale(jetzt) or [])
              if s.get("region") == "US"]
        if us:
            z.append(f"• US-Kandidaten ab {auf + timedelta(minutes=30):%H:%M}: " + ", ".join(us[:8]))
        return "\n".join(z)

    def _us_start_text(self, auf: datetime, sp: dict, nasdaq: dict | None) -> str:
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
        return (f"🇺🇸 US-Start ({auf:%H:%M} Uhr): {' · '.join(teile)} seit gestern\n{fazit}\n"
                f"Ab {auf + timedelta(minutes=30):%H:%M} prüfe ich auch US-Einstiege.")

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
            self.senden(text)
        if markt_offen("US", jetzt) and "schock|VIX" not in gewarnt:
            ik = self._intraday(self.cfg["markt"]["vix"], jetzt)
            if ik and ik["veraenderung"] * 100 >= lc["schock_vix_prozent"]:
                gewarnt.append("schock|VIX")
                self.senden(f"😨 Angst steigt: VIX {_pm_prozent(ik['veraenderung'])} heute auf {zahl(ik['kurs'], 1)}.\n"
                            "Märkte nervös – Hebel klein halten, keine überstürzten Einstiege.")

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
                                          hinweise=hinweise, erster=True)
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
            self.senden(f"📰 News {jetzt:%H:%M}\n\n" + "\n\n".join(alarme.values()))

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
            seit = datetime.fromisoformat(t.letzter_check or t.zeit)
            # nur abgeschlossene 5-Minuten-Kerzen, die noch nicht geprüft wurden …
            fertig = df[(df.index > seit) & (df.index + pd.Timedelta(minutes=BALKEN_MIN) <= jetzt)]
            pruef = fertig
            if t.haltetage == 0:
                # … bei Tages-Trades mit hohem Hebel auch die laufende Kerze: Hoch/Tief bis jetzt sind
                # schon passiert, und bei 100x zählt jede Minute. Als geprüft gilt sie erst, wenn sie fertig ist.
                pruef = df[(df.index > seit) & (df.index <= jetzt)]
            news = self._news_dagegen(t.symbol, t.richtung, seit=datetime.fromisoformat(t.zeit))
            ereignisse = pruefe_position(t, pruef, jetzt, kal, news is not None, self.cfg)
            if not fertig.empty:
                t.letzter_check = fertig.index[-1].isoformat()
            if not pruef.empty:
                t.letzter_kurs = float(pruef["close"].iloc[-1])
            for art, kurs, text in ereignisse:
                if art == "einstand":
                    t.notizen.append(f"{jetzt:%d.%m. %H:%M} Stop auf Einstand")
                    if t.haltetage == 0:
                        r = Papierdepot.rendite(t, kurs, jetzt, self.cfg)
                        self.senden(f"🔒 {t.name} {t.richtung.title()}: Zertifikat ca. {_pm_prozent(r)} – "
                                    "Stop-Loss jetzt auf deinen Kaufpreis hochziehen.\n"
                                    "Ab jetzt kein Verlust mehr – außer durch Kurslücken und Kosten.")
                    else:
                        self.senden(f"🔒 {t.name} {t.richtung.title()}: +1R erreicht – Stop auf Einstand "
                                    f"({eur(t.einstieg, symbol=t.waehrung)}) nachziehen.\n"
                                    "Ab jetzt kein Verlust mehr – außer durch Kurslücken und Kosten.")
                    continue
                if art == "news" and news:
                    text = f"Nachricht gegen die Position: {news['titel']}"
                self.depot.schliessen(t, kurs, art, jetzt, self.cfg)
                self.senden(self._ausstieg_text(t, art, text))

    def tages_trades_offen(self) -> bool:
        """Offene Tages-Trades mit hohem Hebel? Dann prüft der Dauerlauf jede Minute die Ausstiege."""
        return any(t.haltetage == 0 for t in self.depot.offene())

    def schnellcheck(self, jetzt: datetime | None = None) -> list[str]:
        """Zwischen zwei Durchläufen nur die Ausstiege prüfen (Stop, Ziel, Knock-out, Tagesende) –
        bei 100x Hebel sind 3 Minuten zu lang."""
        jetzt = (jetzt or datetime.now(BERLIN)).astimezone(BERLIN)
        start = len(self.protokoll)
        start_phase = self.startphase(jetzt)
        if self.fokus_aktiv(jetzt) or not (self.tages_trades_offen() or start_phase):
            return []
        try:
            if self.tages_trades_offen():
                self._positionen(jetzt)
            if start_phase:
                self._boersenstart(jetzt)
        except Exception as e:
            self.log(f"Fehler in schnellcheck: {type(e).__name__}: {e}\n{traceback.format_exc(limit=4)}")
        self.speichern()
        return self.protokoll[start:]

    def _ausstieg_text(self, t: PapierTrade, art: str, text: str) -> str:
        r = f"JETZT {t.richtung.upper()} VERKAUFEN"
        tages = t.haltetage == 0
        kopf = {"stop": f"🔴 {r} (Stop erreicht)", "knockout": f"💥 KNOCK-OUT ({t.richtung.title()})",
                "ziel": f"✅ {r} – Gewinn mitnehmen", "zeit": f"⏱ {r} ({'Tagesende' if tages else 'Haltezeit vorbei'})",
                "zahlen": f"📅 {r} – vor den Quartalszahlen", "news": f"📰 {r} – Nachricht dagegen"}.get(art, f"🔴 {r}")
        if art == "stop" and t.einstand:
            kopf = f"🔒 {r} (Stop auf Einstand – ohne Verlust raus)"
        z = [f"{kopf}: {t.name}", f"Grund: {text}",
             f"Kurs {eur(t.ausstieg, symbol=t.waehrung)} · Einstieg {eur(t.einstieg, symbol=t.waehrung)} "
             f"am {datetime.fromisoformat(t.zeit):%d.%m. %H:%M}",
             f"Papierdepot: {_pm_prozent(t.rendite)} auf den Einsatz = {_pm_eur(t.ergebnis_eur)}"]
        seit = f"{datetime.fromisoformat(t.zeit):%d.%m. %H:%M}"
        if art == "knockout":
            z.append("Das Zertifikat ist ausgeknockt – Totalverlust des Einsatzes. "
                     + ("Das ist das Risiko bei so hohem Hebel." if tages else "Genau dafür ist der Einsatz begrenzt."))
            z.append(f"👉 Falls du beim Signal vom {seit} eingestiegen bist: Da ist nichts mehr zu tun.")
        elif tages:
            z.append(f"👉 Falls du beim Signal vom {seit} eingestiegen bist: JETZT in Trade Republic verkaufen"
                     + (" (falls deine Stop-Loss-Order nicht schon ausgelöst hat)." if art == "stop"
                        else " (falls nötig vorher deine Stop-Loss-Order löschen)."))
        else:
            z.append(f"👉 Falls du beim Signal vom {seit} eingestiegen bist: JETZT in Trade Republic verkaufen"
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
                        "_trend": f"{'Markt stark im Plus' if richtung == 'LONG' else 'Markt stark im Minus'} "
                                  f"({_pm_prozent(ik['veraenderung'])}) – Aktie folgt dem Trend"})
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
        if auf - timedelta(minutes=5) <= jetzt < auf + timedelta(minutes=15):
            return  # US-Eröffnung: die wildesten Minuten abwarten
        us_markt = self._markt_ik.get("US") if jetzt >= auf + timedelta(minutes=15) else None
        # Eigenes, höheres Limit für Live-Signale: Sonst verstummt das System, sobald morgens ein paar
        # Signale offen sind – auch wenn du selbst gar nicht alle nachgemacht hast.
        frei = int(self.cfg["live"].get("max_offene_signale", self.cfg["konto"]["max_positionen"])) - len(self.depot.offene())
        beobachtet = self.zustand["beobachtet"]
        # Tages-Trades mit hohem Hebel brauchen Zeit bis zum Verkauf vor Börsenschluss
        spaet = int(self.cfg["live"].get("zock", {}).get("letzter_einstieg_vor_schluss_minuten", 90)) \
            if zock_haupt(self.cfg) else 0
        kandidaten = self._live_kandidaten(signale)
        kandidaten += self._trend_kandidaten(signale, kandidaten, self._markt_ik)
        kandidaten = self._schwerpunkt_kandidaten(signale, kandidaten, jetzt)
        for sig in self._schwerpunkt_zuerst(kandidaten, jetzt):
            if frei <= 0:
                break
            sym, region = sig["symbol"], sig.get("region", "DE")
            if not einstiegsfenster(region, jetzt) or self.depot.offen_fuer(sym) or sym in self.zustand["einstiege"] \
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
                    beobachtet[sym] = {"name": sig["name"], "richtung": richtung,
                                       "fehlt": [f"US-Markt dagegen ({_pm_prozent(us_markt['veraenderung'])})"],
                                       "zeit": jetzt.isoformat(timespec="minutes")}
                    continue
            news = self._news_dagegen(sym, richtung)
            if news:
                beobachtet[sym] = {"name": sig["name"], "richtung": richtung, "fehlt": [f"Nachricht dagegen: {news['titel']}"],
                                   "zeit": jetzt.isoformat(timespec="minutes")}
                continue
            ik = ik or self._intraday(sym, jetzt)
            if ik is None:
                continue
            ok, erfuellt, fehlt = pruefe_einstieg(richtung, ik, sig["atr"], self._markt_ik.get(region), self.cfg,
                                                  kandidat, sig.get("waehrung", "€"))
            beobachtet[sym] = {"name": sig["name"], "richtung": richtung, "kurs": ik["kurs"], "fehlt": fehlt,
                               "zeit": jetzt.isoformat(timespec="minutes")}
            if not ok:
                self._vorwarnung(sig, richtung, ik, fehlt)
                continue
            plan = self._plan(sig, richtung, kandidat, ik["kurs"], kal, jetzt)
            if plan is None:
                continue
            pos, risiko = plan
            t = self.depot.eroeffnen({**sig, "region": region}, ik["kurs"], pos, jetzt)
            self.zustand["einstiege"][sym] = jetzt.isoformat(timespec="minutes")
            beobachtet.pop(sym, None)
            self.senden(self._einstieg_text(sig, t, pos, risiko, erfuellt, kandidat))
            frei -= 1

    def _vorwarnung(self, sig: dict, richtung: str, ik: dict, fehlt: list[str]):
        """„👀 GLEICH INTERESSANT“: Es fehlt nur noch der Ausbruch (oder eine Kleinigkeit) –
        einmal pro Aktie und Tag, damit du rechtzeitig die App öffnest."""
        sym = sig["symbol"]
        if len(fehlt) != 1 or "Eröffnungsphase" in fehlt[0] or "Volumen" in fehlt[0] \
                or sym in self.zustand["vorgewarnt"]:
            return
        w, lang = sig.get("waehrung", "€"), richtung == "LONG"
        z = [f"👀 GLEICH INTERESSANT: {sig['name']} ({sym}) {richtung.title()}",
             f"Kurs {eur(ik['kurs'], symbol=w)} · fehlt nur noch: {fehlt[0]}"]
        if "Ausbruch" in fehlt[0]:
            grenze = ik["or_hoch"] if lang else ik["or_tief"]
            abstand = abs(grenze - ik["kurs"]) / ik["kurs"]
            if abstand > 0.015:  # noch weit weg: keine Vorwarnung
                return
            z.append(f"Auslöser: Kurs {'über' if lang else 'unter'} {eur(grenze, symbol=w)} "
                     f"(noch {abstand * 100:.1f} %)".replace(".", ",", 1))
        z.append(f"Noch NICHT kaufen. Dann kommt „{'🟢 JETZT LONG KAUFEN' if lang else '🔴 JETZT SHORT KAUFEN'}“ "
                 "mit Hebel und Einsatz. Schon mal das Produkt in der App raussuchen.")
        self.zustand["vorgewarnt"].append(sym)
        self.senden("\n".join(z))

    def fahrplan_text(self, jetzt: datetime) -> str:
        """„🗓 Fahrplan heute“: wann was interessant wird (Börsenstarts, Termine, Zahlen, Kandidaten)."""
        heute = jetzt.date()
        kal = self.kalender(jetzt)
        mit_de = "DE" in regionen(self.cfg)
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
        punkte += [(f"{auf - timedelta(minutes=30):%H:%M}", "Ausblick auf den US-Start (Nasdaq-Future) kommt per Nachricht"),
                   (f"{auf:%H:%M}", "US-Börsen öffnen (Nasdaq, NYSE)" + (" – bewegt auch deutsche Aktien" if mit_de else "")
                                    + f"; bis {auf + timedelta(minutes=15):%H:%M} keine neuen Einstiege"),
                   (f"{auf + timedelta(minutes=30):%H:%M}", "ab jetzt Einstiege bei US-Aktien möglich"),
                   (f"{auf + timedelta(hours=6, minutes=30):%H:%M}", "US-Börsen schließen")]
        if mit_de:
            punkte.append(("17:30", "Xetra schließt"))
        namen = {a["symbol"]: a["name"] for a in self.cfg["watchlist"]}
        zahlen = [t for t in kal.termine if t.art == "zahlen" and t.tag == heute and t.symbol in namen]
        z = [f"🗓 Fahrplan heute ({WT[jetzt.weekday()]} {jetzt:%d.%m.})"]
        z += [f"{zeit} {text}" for zeit, text in sorted(punkte)]
        if zahlen:
            z.append("")
            z += [f"📅 Zahlen heute: {namen[t.symbol]} {t.zusatz}".rstrip() + " – vorher keine neuen Trades darauf"
                  for t in zahlen]
        kandidaten = self._schwerpunkt_zuerst(self._live_kandidaten(self.signale(jetzt) or []), jetzt)
        sp = schwerpunkt(self.cfg, heute)
        if sp:
            z += ["", f"🤖 Schwerpunkt heute: {sp['name']} – " + ", ".join(namen.get(s, s) for s in sp["symbole"])
                  + ". Hier kommt ein Kaufsignal schon beim bestätigten Ausbruch (nach oben Long, nach unten Short)."]
        for region, titel in (("DE", "🇩🇪 Im Blick ab 09:30"),
                              ("US", f"🇺🇸 Im Blick ab {auf + timedelta(minutes=30):%H:%M}")):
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
                or schluessel in self.zustand["gewarnt"]:
            return
        self.zustand["gewarnt"].append(schluessel)
        self.senden(self.marktupdate_text(jetzt))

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
        offen = self.depot.offene()
        if offen:
            z.append("💼 Offen (Papierdepot): " + ", ".join(f"{p.name} {p.richtung.title()}" for p in offen))
        beob = self.zustand.get("beobachtet", {})
        knapp = [(b["name"], b["richtung"], b["fehlt"][0]) for b in beob.values() if len(b.get("fehlt", [])) == 1]
        if knapp:
            z.append("👀 Fast so weit: " + "; ".join(f"{n} {r.title()} (fehlt: {f})" for n, r, f in knapp[:5]))
        rest = [f"{b['name']} ({b['richtung'].title()})" for b in beob.values() if len(b.get("fehlt", [])) > 1]
        if rest:
            z.append("🔎 Im Blick: " + ", ".join(rest[:10]))
        if not knapp and not rest and not offen:
            z.append("Gerade nichts kurz vor einem Einstieg – ich melde mich, sobald sich etwas tut.")
        try:
            heiss = _news.reddit_trends(self.cfg)
        except Exception as e:  # Reddit ist nur ein Zusatz
            self.log(f"Reddit: {e}")
            heiss = []
        if heiss:
            z.append("🗣 Reddit spricht über: " + ", ".join(f"{n} ({k}x)" for n, k in heiss[:5])
                     + " – nur Stimmung, kein Signal")
        kal = self.kalender(jetzt)
        bald = [t for t in kal.makro(jetzt.date(), jetzt.date())
                if t.zeitpunkt and jetzt < t.zeitpunkt <= jetzt + timedelta(hours=3)]
        if bald:
            z.append("⏰ Gleich: " + ", ".join(f"{t.zeitpunkt.astimezone(BERLIN):%H:%M} {t.titel}" for t in bald[:3]))
        return "\n".join(z)

    def _ausserboerslich(self, symbol: str) -> dict | None:
        try:
            df, _ = lade_intraday(symbol, vorboerse=True)
        except KeineDaten as e:
            self.log(f"Vorbörse {symbol}: {e}")
            return None
        return ausserboerslich(df)

    def _schwerpunkt_werte(self, jetzt: datetime, vor_start: bool) -> list[tuple[str, str, float]]:
        """(Symbol, Name, Veränderung) aller Werte des Tages-Schwerpunkts, vom stärksten zum schwächsten –
        vor dem US-Start vor-/nachbörslich seit dem letzten Schluss, danach seit gestern."""
        sp = schwerpunkt(self.cfg, jetzt.date())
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
        sp = schwerpunkt(self.cfg, jetzt.date())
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
        """„⭐ Nvidia 182,40 $ · Long über 184,10 $, Short unter 179,90 $ · fehlt noch: …“ – wo die
        Kaufsignale der wichtigen Werte auslösen (Spanne der ersten 30 Minuten) und was noch fehlt."""
        aktien = {a["symbol"]: a for a in self.cfg["watchlist"]}
        z = []
        for sym in symbole:
            a, ik = aktien.get(sym), self._intraday(sym, jetzt)
            if not a or not ik:
                continue
            w = a.get("waehrung") or ("$" if a.get("region") == "US" else "€")
            teile = [f"⭐ {a['name']} {eur(ik['kurs'], symbol=w)}"]
            if sym in self.zustand.get("einstiege", {}):
                teile.append("heute schon gemeldet")
            elif not ik["or_fertig"]:
                teile.append("Auslöse-Kurse nach den ersten 30 Minuten")
            else:
                teile.append(f"Long über {eur(ik['or_hoch'], symbol=w)}, Short unter {eur(ik['or_tief'], symbol=w)}")
                fehlt = [f for f in (self.zustand.get("beobachtet", {}).get(sym) or {}).get("fehlt", [])
                         if "Ausbruch" not in f]
                if fehlt:
                    teile.append("fehlt noch: " + "; ".join(fehlt[:2]))
            z.append(" · ".join(teile))
        return z

    def _schwerpunkt_zuerst(self, liste: list[dict], jetzt: datetime) -> list[dict]:
        """Werte des Tages-Schwerpunkts nach vorn (Reihenfolge sonst unverändert)."""
        sp = schwerpunkt(self.cfg, jetzt.date())
        if not sp:
            return liste
        return sorted(liste, key=lambda s: s["symbol"] not in sp["symbole"])

    def _futures_werte(self) -> list[str]:
        werte = []
        for name, sym in (self.cfg["markt"].get("update_vorboerse") or {}).items():
            a = self._ausserboerslich(sym)
            if a and a["frisch"]:
                werte.append(f"{name} {_pm_prozent(a['veraenderung'])}")
        return werte

    # ------------------------------------------------------------ Auf Wunsch: Stand jetzt
    def ueberblick_senden(self, jetzt: datetime | None = None):
        """Auf Wunsch sofort: „📍 Stand jetzt“ (Kaufsignale, Kandidaten, Markt) und die neuesten Nachrichten."""
        jetzt = (jetzt or datetime.now(BERLIN)).astimezone(BERLIN)
        for teil in (self.jetzt_text, self.news_ueberblick_text):
            try:
                self.senden(teil(jetzt))
            except Exception as e:  # ein Teil soll den anderen nicht aufhalten
                self.log(f"Fehler in {teil.__name__}: {type(e).__name__}: {e}\n{traceback.format_exc(limit=4)}")
        self.speichern()

    def jetzt_text(self, jetzt: datetime) -> str:
        auf = us_eroeffnung_berlin(jetzt)
        ab = auf + timedelta(minutes=30)
        z = [f"📍 Stand jetzt {jetzt:%H:%M}"]
        offen = self.depot.offene()
        if offen:
            z.append("🛒 Offene Kaufsignale:")
            for t in offen:
                r = Papierdepot.rendite(t, t.letzter_kurs or t.einstieg, jetzt, self.cfg)
                z.append(f"• {t.name} {t.richtung.title()} seit {datetime.fromisoformat(t.zeit):%H:%M}: "
                         f"{_pm_prozent(r)} ({_pm_eur(t.einsatz * r)}), Stop {eur(t.stop, symbol=t.waehrung)}")
        elif jetzt < ab:
            z.append(f"🛒 Noch kein Kaufsignal – US-Aktien kaufe ich frühestens ab {ab:%H:%M}, wenn der Kursverlauf "
                     "das Signal bestätigt. Dann kommt sofort „🟢 JETZT LONG KAUFEN“ bzw. „🔴 JETZT SHORT KAUFEN“.")
        else:
            z.append("🛒 Gerade kein Kaufsignal – bei keinem Kandidaten passt schon alles. Sobald es so weit ist, "
                     "kommt sofort „🟢 JETZT …“.")
        heute = jetzt.date().isoformat()
        erledigt = [t for t in self.depot.geschlossene() if t.zeit.startswith(heute)]
        if erledigt:
            z.append("Heute schon erledigt: " + ", ".join(f"{t.name} {t.richtung.title()} {_pm_eur(t.ergebnis_eur)}"
                                                          for t in erledigt[:6]))
        kand = self._schwerpunkt_zuerst([s for s in self._live_kandidaten(self.signale(jetzt) or [])
                                         if not self.depot.offen_fuer(s["symbol"])], jetzt)
        if kand:
            z += ["", "🎯 Kandidaten – kaufen erst beim JETZT-Signal:"]
            wort = "vorbörslich" if jetzt.astimezone(NEW_YORK).hour >= 4 else "nachbörslich"
            for s in kand[:8]:
                lang = s["_richtung"] == "LONG"
                teile = [f"{'🟢' if lang else '🔴'} {s['name']} {s['_richtung'].title()}"]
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
                    b = self.zustand.get("beobachtet", {}).get(s["symbol"]) or {}
                    if b.get("fehlt"):
                        teile.append("fehlt noch: " + "; ".join(b["fehlt"][:2]))
                z.append(" · ".join(teile))
        chips = self._schwerpunkt_zeilen(jetzt, vor_start=jetzt < auf)
        if chips:
            z += [""] + chips + ["   → Hier kommt ein Kaufsignal schon beim bestätigten Ausbruch (nach oben Long, "
                                 "nach unten Short)."]
        if jetzt < auf and self.cfg["markt"].get("update_vorboerse"):
            werte = self._futures_werte()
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
        nachrichten = _news.sammle_nachrichten(self.cfg, pause_s=0.2, modus="voll")
        namen = {a["symbol"]: a["name"] for a in self.cfg["watchlist"]}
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

    def _vorboerse_text(self, jetzt: datetime, auf: datetime) -> str:
        """Marktupdate vor dem US-Start: Futures und vor-/nachbörsliche Kurse seit dem letzten US-Schluss,
        dazu Schlagzeilen zu den größten Bewegungen und die Kandidaten des Tages."""
        z = [f"📈 Marktupdate {jetzt:%H:%M} · US-Börsen öffnen um {auf:%H:%M}"]
        werte = self._futures_werte()
        if werte:
            z.append(" · ".join(werte) + " seit US-Schluss")
        chip_werte = self._schwerpunkt_werte(jetzt, vor_start=True)
        z += self._schwerpunkt_zeilen(jetzt, True, chip_werte)
        sp_symbole = {w[0] for w in chip_werte}
        bewegt = []
        for a in self.cfg["watchlist"]:
            if a.get("region", "DE") != "US" or a["symbol"] in sp_symbole:
                continue
            x = self._ausserboerslich(a["symbol"])
            if x and x["frisch"]:
                bewegt.append((a["symbol"], a["name"], x["veraenderung"]))
        grenze = float(self.cfg["live"].get("vorboerse_grenze_prozent", 0.5)) / 100
        gross = sorted([b for b in bewegt if abs(b[2]) >= grenze], key=lambda b: -abs(b[2]))
        ny = jetzt.astimezone(NEW_YORK)
        wort = "Vorbörslich" if ny.hour >= 4 else "Nachbörslich gestern"
        if gross:
            z.append(f"🌅 {wort}: " + " · ".join(f"{n} {_pm_prozent(v)}" for _, n, v in gross[:6]))
        elif bewegt:
            z.append(f"🌅 {wort}: alles ruhig (alle {len(bewegt)} Werte unter ±{zahl(grenze * 100, 1)} %)")
        # Schlagzeilen zu den größten Bewegungen – Werte des Schwerpunkts zählen mit
        chips_gross = [w for w in chip_werte if abs(w[2]) >= grenze]
        for sym, n, _ in sorted(chips_gross + gross, key=lambda b: -abs(b[2]))[:3]:
            s = self.zustand.get("news_sperre", {}).get(sym) or {}
            zeit = s.get("zeit")
            if s.get("titel") and zeit and jetzt - datetime.fromisoformat(zeit) <= timedelta(hours=18):
                z.append(f"📰 {n}: {s['titel']}")
        if not werte and not bewegt and not chip_werte:
            z.append("Vorbörsliche Kurse gerade nicht abrufbar.")
        kand = self._schwerpunkt_zuerst([s for s in self._live_kandidaten(self.signale(jetzt) or [])
                                         if s.get("region") == "US"], jetzt)
        if kand:
            z.append(f"🎯 Kandidaten heute (kaufen frühestens ab {auf + timedelta(minutes=30):%H:%M}, nur beim "
                     "JETZT-Signal): " + ", ".join(f"{s['name']} {s['_richtung'].title()}" for s in kand[:8]))
        offen = self.depot.offene()
        if offen:
            z.append("💼 Offen (Papierdepot): " + ", ".join(f"{p.name} {p.richtung.title()}" for p in offen))
        heute = [t for t in self.kalender(jetzt).makro(jetzt.date(), jetzt.date())
                 if t.zeitpunkt and t.zeitpunkt > jetzt]
        if heute:
            z.append("⏰ Heute noch: " + ", ".join(f"{t.zeitpunkt.astimezone(BERLIN):%H:%M} {t.titel}" for t in heute[:4]))
        try:
            heiss = _news.reddit_trends(self.cfg)
        except Exception as e:  # Reddit ist nur ein Zusatz
            self.log(f"Reddit: {e}")
            heiss = []
        if heiss:
            z.append("🗣 Reddit spricht über: " + ", ".join(f"{n} ({k}x)" for n, k in heiss[:5])
                     + " – nur Stimmung, kein Signal")
        return "\n".join(z)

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
        z = [f"{'🟢 JETZT LONG KAUFEN' if lang else '🔴 JETZT SHORT KAUFEN'}: {sig['name']} ({sig['symbol']})",
             f"Kurs {eur(t.einstieg, symbol=w)} – der Tagesverlauf bestätigt das Signal:"]
        z += [f"✓ {e}" for e in erfuellt]
        tages = t.haltetage == 0  # dein Stil: fester Einsatz, höchster passender Hebel – kein „kleiner Hebel“
        if sig.get("_trend"):
            z.append(f"⚡ Trend-Trade: {sig['_trend']}. Nicht im Tagesbericht – "
                     + ("" if tages else "kleiner Hebel, ")
                     + "eng am Stop bleiben, Gegenbewegungen nach Abstürzen kommen oft plötzlich.")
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
        z.append("")
        if t.haltetage == 0 and pos.ko_schwelle:
            z += self._hebel_trade_zeilen(sig, t, pos)
            if sig.get("naechste_zahlen"):
                z.append(f"📅 Nächste Zahlen: {sig['naechste_zahlen']}")
            offen = len(self.depot.offene())
            if offen > self.cfg["konto"]["max_positionen"]:
                z.append(f"⚠️ Das ist schon das {offen}. offene Signal – nicht alle gleichzeitig nachmachen.")
            z.append(f"⏱ Meine Kurse können ein paar Minuten hinterherhinken – bei {_hebel(pos.hebel)}x zählt jede "
                     "Minute: Preis in der App prüfen. Das Papierdepot handelt mit.")
            return "\n".join(z)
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

    def _hebel_trade_zeilen(self, sig: dict, t: PapierTrade, pos: Position) -> list[str]:
        """Dein Stil: fester Einsatz, sehr hoher Hebel, Stop-Loss in der App, noch heute verkaufen."""
        w, name, lang = sig.get("waehrung", "€"), sig["name"], pos.richtung == "LONG"
        p = zock_plan(lang, t.einstieg, float(sig.get("atr") or 0) / t.einstieg, self.cfg)
        pz = lambda x: f"{zahl(x * 100, 1)} %"  # noqa: E731
        stop_p, ziel_p = p["stop_prozent"], p["ziel_prozent"]
        haelfte = "der Hälfte deines Kaufpreises" if abs(stop_p - 0.5) < 1e-9 else \
            f"{zahl((1 - stop_p) * 100, 0)} % deines Kaufpreises"
        schluss = schlussphase_beginn(t.region, datetime.fromisoformat(t.zeit))
        z = [f"🎰 Dein Trade: {eur(pos.einsatz_eur, 0)} in Knock-out {pos.richtung.title()} auf {name}, "
             f"Hebel ca. {_hebel(pos.hebel)}x",
             f"KO-Schwelle {'höchstens' if lang else 'mindestens'} {eur(pos.ko_schwelle, symbol=w)} "
             f"({pz(p['abstand'])} {'unter' if lang else 'über'} dem Kurs)",
             produkt_suche(name, lang, t.einstieg, pos.ko_schwelle, w, ko_sicher=p["ko_sicher"]),
             f"🛑 Gleich nach dem Kauf eine Stop-Loss-Order setzen: bei {haelfte} "
             f"(−{zahl(stop_p * 100, 0)} % = −{eur(pos.verlust_bei_stop_eur, 0)}). "
             f"Das entspricht {name} bei {eur(pos.stop, symbol=w)}.",
             f"🎯 Gewinn mitnehmen bei ca. +{zahl(ziel_p * 100, 0)} % (+{eur(pos.gewinn_bei_ziel_eur, 0)}) = "
             f"{name} bei {eur(pos.ziel, symbol=w)} – ich melde mich.",
             f"⏱ Spätestens um {schluss:%H:%M} verkaufen – nicht über Nacht halten (Kurslücke = Knock-out)."]
        if p["wild"]:
            z.append(f"⚠️ {name} schwankt extrem ({pz(p['atr_anteil'])} am Tag) – selbst {_hebel(pos.hebel)}x ist "
                     "dafür eigentlich zu viel. Knock-out sehr wahrscheinlich – lieber auslassen.")
        elif p["atr_anteil"] > p["abstand"]:
            z.append(f"⚠️ {name} schwankt im Schnitt {pz(p['atr_anteil'])} am Tag, die KO-Schwelle liegt nur "
                     f"{pz(p['abstand'])} entfernt – ein Knock-out (alle {eur(pos.einsatz_eur, 0)} weg) kann sehr "
                     "schnell gehen.")
        return z

    # 7. Abendbilanz --------------------------------------------------
    def _abendbilanz(self, jetzt: datetime):
        z = self.zustand
        if (jetzt.weekday() >= 5 or z["abendbilanz"] == jetzt.date().isoformat()
                or jetzt.time() < _uhrzeit(self.cfg["live"]["abendbilanz_uhrzeit"])):
            return
        z["abendbilanz"] = jetzt.date().isoformat()
        self.senden(self.bilanz_text(jetzt, woche=jetzt.weekday() == 4))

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
                z.append(f"• {v['name']} {v['richtung'].title()} – fehlt: {'; '.join(v['fehlt'][:2])}")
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
            z.append(f"Live: wartet auf {', '.join(b['fehlt'][:3])}")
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
