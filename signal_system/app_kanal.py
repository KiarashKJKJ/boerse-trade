"""Verbindung zur eigenen App: Push an die angemeldeten Handys, Verlauf zum Nachladen, Fragen aus der App.

  System -> App   Push direkt über Apple/Google (kommt sofort) und derselbe Inhalt im Datenkanal (12 Stunden)
  App -> System   Anmeldung und Fragen wie „Stand jetzt“ über ein zweites, verschlüsseltes ntfy-Thema

Ist kein geheimes Thema eingestellt (NTFY_THEMA), bleibt das alles aus.
"""
from __future__ import annotations

import hashlib
import json
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Callable

import requests

from . import push
from .config import ordner
from .nachricht import ARTEN, Nachricht

MAX_ABOS = 20
ABO_GUELTIG_S = 12 * 3600      # so lange hebt ntfy eine Anmeldung auf
FRAGE_GUELTIG_S = 15 * 60      # ältere Fragen nicht mehr beantworten


def _kuerzen(text: str, grenze: int) -> str:
    """Auf höchstens `grenze` Bytes kürzen, möglichst am Zeilen- oder Wortende."""
    roh = text.encode()
    if len(roh) <= grenze:
        return text
    kurz = roh[:max(0, grenze - 4)].decode(errors="ignore")
    schnitt = max(kurz.rfind("\n"), kurz.rfind(" "))
    return (kurz[:schnitt] if schnitt > len(kurz) // 2 else kurz).rstrip() + " …"


def push_inhalt(n: Nachricht, adresse: str, ungelesen: int = 1) -> bytes:
    """Push im „Declarative Web Push“-Format: Das iPhone zeigt die Meldung auch dann an, wenn die App
    nicht geladen werden kann. Passt der Text samt Chart nicht in 4 KB, wird zuerst der Chart kleiner."""
    d = n.fuer_app()
    titel, text = d.pop("h"), d.pop("x")
    voll = text
    for kerzen, zeichen in ((72, 9999), (48, 9999), (48, 1200), (30, 900), (0, 1500), (0, 600)):
        daten = dict(d)
        if n.chart is not None and "c" in d:
            if kerzen:
                daten["c"] = d["c"] if kerzen == 72 else n.chart.kompakt(kerzen)
            else:
                daten.pop("c")
        text = _kuerzen(voll, zeichen)
        if text != voll:
            daten["k"] = 1  # gekürzt: Die App holt den ganzen Text aus dem Datenkanal
        inhalt = json.dumps({
            "web_push": 8030, "mutable": True, "app_badge": ungelesen,
            "notification": {"title": _kuerzen(titel, 240), "body": text or " ", "navigate": f"{adresse}#m={n.id}",
                             "tag": n.id, "lang": "de", "dir": "ltr", "silent": False, "data": daten},
        }, ensure_ascii=False, separators=(",", ":")).encode()
        if len(inhalt) <= push.PUSH_GRENZE:
            break
    return inhalt


class AppKanal:
    def __init__(self, code: str, adresse: str, server: str = "https://ntfy.sh", log: Callable[[str], None] = print,
                 kopf: dict | None = None):
        self.s = push.schluessel_aus_code(code)
        self.adresse, self.server, self.log = adresse.rstrip("/") + "/", server.rstrip("/"), log
        self._kopf = kopf or {}
        self._pfad = ordner("data") / "app_abos.json"
        self._sperre = threading.RLock()
        self.abos: dict[str, dict] = self._laden()
        self._eingang: queue.Queue[dict] = queue.Queue(maxsize=200)
        self._gesehen: dict[str, float] = {}
        self._ende = threading.Event()
        self._faden: threading.Thread | None = None
        self._pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="push")
        self._sitzung = requests.Session()
        self.weckruf = threading.Event()  # gesetzt, sobald etwas aus der App ankommt

    # ------------------------------------------------------------ angemeldete Handys (verschlüsselt gespeichert)
    def _laden(self) -> dict[str, dict]:
        try:
            roh = json.loads(self._pfad.read_text(encoding="utf-8"))
            return push.auspacken(push.unb64(roh["abos"]), self.s.speicher, "abos") or {}
        except (FileNotFoundError, json.JSONDecodeError, KeyError, ValueError, TypeError):
            return {}

    def speichern(self) -> None:
        with self._sperre:
            paket = push.b64(push.einpacken(self.abos, self.s.speicher, "abos"))
        self._pfad.write_text(json.dumps({"abos": paket}), encoding="utf-8")

    # ------------------------------------------------------------ Eingang: Anmeldungen und Fragen aus der App
    def starten(self) -> None:
        if self._faden is None:
            self._faden = threading.Thread(target=self._zuhoeren, name="app-eingang", daemon=True)
            self._faden.start()

    def beenden(self) -> None:
        self._ende.set()
        self._pool.shutdown(wait=True)

    def abholen(self) -> None:
        """Einmal nachsehen (ohne Dauerverbindung), z. B. vor einem kurzen Lauf."""
        try:
            r = requests.get(f"{self.server}/{self.s.thema_eingang}/json", params={"poll": "1", "since": "12h"},
                             headers=self._kopf, timeout=20)
            for zeile in r.text.splitlines() if r.ok else []:
                self._aufnehmen(zeile)
        except requests.RequestException as e:
            self.log(f"App-Eingang: {type(e).__name__}")

    def _zuhoeren(self) -> None:
        """Dauerverbindung zu ntfy: Was in der App angetippt wird, ist nach etwa einer Sekunde hier."""
        seit, pause = "12h", 2.0
        while not self._ende.is_set():
            try:
                with requests.get(f"{self.server}/{self.s.thema_eingang}/json", params={"since": seit},
                                  headers=self._kopf, stream=True, timeout=(15, 120)) as r:
                    r.raise_for_status()
                    pause = 2.0
                    for zeile in r.iter_lines(chunk_size=1, decode_unicode=True):
                        if self._ende.is_set():
                            return
                        if zeile and (kennung := self._aufnehmen(zeile)):
                            seit = kennung
            except (requests.RequestException, ValueError) as e:
                if not self._ende.is_set():
                    self.log(f"App-Eingang unterbrochen ({type(e).__name__}), neuer Versuch in {pause:.0f} s")
            self._ende.wait(pause)
            pause = min(60.0, pause * 2)

    def _aufnehmen(self, zeile: str) -> str:
        """Eine Zeile von ntfy prüfen und einreihen. Fremde oder veränderte Nachrichten fallen still weg."""
        try:
            e = json.loads(zeile)
            if e.get("event") != "message":
                return ""
            kennung = str(e.get("id", ""))
            d = push.auspacken(push.unb64(str(e.get("message", ""))), self.s.kanal, "eingang", 20_000)
        except (ValueError, AttributeError):
            return ""
        if isinstance(d, dict) and kennung not in self._gesehen:
            self._gesehen[kennung] = time.time()
            if len(self._gesehen) > 500:
                self._gesehen = dict(list(self._gesehen.items())[-250:])
            try:
                self._eingang.put_nowait(d)
                self.weckruf.set()
            except queue.Full:
                pass
        return kennung

    def fragen(self) -> list[dict]:
        """Neue Fragen aus der App als [{"von": Handy-Kennung, "name": …, "arg": …}]. Anmeldungen erledigt es selbst."""
        self.weckruf.clear()
        ergebnis = []
        while True:
            try:
                d = self._eingang.get_nowait()
            except queue.Empty:
                return ergebnis
            try:
                alter = time.time() - float(d.get("t", 0))
                if d.get("typ") == "abo" and -600 < alter < ABO_GUELTIG_S:
                    self._anmelden(d)
                elif d.get("typ") == "ab":
                    with self._sperre:
                        weg = self.abos.pop(str(d.get("id")), None)
                    if weg:
                        self.log("App: ein Handy abgemeldet")
                        self.speichern()
                elif d.get("typ") == "frage" and -600 < alter < FRAGE_GUELTIG_S:
                    ergebnis.append({"von": str(d.get("id", ""))[:16], "name": str(d.get("name", ""))[:20],
                                     "arg": str(d.get("arg", ""))[:40]})
            except (TypeError, ValueError):
                continue

    def _anmelden(self, d: dict) -> None:
        abo = d.get("abo") or {}
        if not push.gueltiges_abo(abo):
            self.log("App: ungültige Anmeldung ignoriert")
            return
        kennung = hashlib.sha256(abo["endpoint"].encode()).hexdigest()[:12]
        aus = [a for a in d.get("aus") or [] if a in ARTEN]
        with self._sperre:
            alt = self.abos.get(kennung)
            if alt is None and len(self.abos) >= MAX_ABOS:  # ältestes Handy weicht
                self.abos.pop(min(self.abos, key=lambda k: self.abos[k].get("seit", 0)))
            self.abos[kennung] = {"endpoint": abo["endpoint"], "p256dh": abo["p256dh"], "auth": abo["auth"],
                                  "aus": aus, "seit": (alt or {}).get("seit") or time.time()}
        self.speichern()
        if alt is None or d.get("neu"):
            self.log(f"App: Handy angemeldet ({len(self.abos)} insgesamt)")
            self.an_eines(kennung, Nachricht(
                "✅ Verbunden!\nAb jetzt kommen die Meldungen direkt in deine App – mit Kerzen-Chart zum Antippen.", "info"))

    # ------------------------------------------------------------ Versand
    def senden(self, n: Nachricht) -> int:
        """Push an alle angemeldeten Handys (gleichzeitig) und in den Verlauf. Rückgabe: erreichte Handys."""
        with self._sperre:
            ziele = [k for k, a in self.abos.items() if n.art not in a.get("aus", [])]
        inhalt = push_inhalt(n, self.adresse) if ziele else b""
        verlauf = self._pool.submit(self.verlauf, [n.fuer_app()], n.id)
        ergebnisse = list(self._pool.map(lambda k: self._push(k, inhalt, n), ziele))
        verlauf.result()
        return sum(ergebnisse)

    def an_eines(self, kennung: str, n: Nachricht) -> bool:
        """Antwort nur an das Handy, das gefragt hat (steht trotzdem in dessen Verlauf)."""
        with self._sperre:
            if kennung not in self.abos:
                return False
        return self._push(kennung, push_inhalt(n, self.adresse), n)

    def _push(self, kennung: str, inhalt: bytes, n: Nachricht) -> bool:
        with self._sperre:
            abo = self.abos.get(kennung)
        if abo is None:
            return False
        code, grund = 0, ""
        for versuch in range(3):
            code, grund = push.push_senden(abo, inhalt, self.s, eilig=True, sitzung=self._sitzung)
            if code == 413:  # zu groß: ohne Chart noch einmal
                inhalt = push_inhalt(Nachricht(n.text, n.art, n.symbol, link=n.link, zeit=n.zeit), self.adresse)
                continue
            if code and code != 429 and code < 500:
                break
            if versuch < 2:
                time.sleep(1 + versuch * 2)
        if 200 <= code < 300:
            return True
        if code in (404, 410):  # App gelöscht oder Mitteilungen abgeschaltet
            with self._sperre:
                self.abos.pop(kennung, None)
            self.speichern()
            self.log("App: ein Handy hat die Mitteilungen abgeschaltet und wurde entfernt")
        else:
            self.log(f"App-Push nicht angenommen: {code or 'keine Verbindung'} {grund}".rstrip())
        return False

    def verlauf(self, inhalte: list[dict], kennung: str) -> bool:
        """Verschlüsselt in den Datenkanal legen. Die App holt sich dort alles, was sie verpasst hat."""
        ok = True
        for teil in push.in_teile(push.einpacken(inhalte, self.s.kanal, "daten"), kennung):
            try:
                r = requests.post(self.server, json={"topic": self.s.thema_daten, "message": teil, "priority": 1},
                                  headers={**self._kopf, "Firebase": "no"}, timeout=15)
                if not r.ok:
                    ok = False
                    self.log(f"App-Verlauf: HTTP {r.status_code}")
            except requests.RequestException as e:
                ok = False
                self.log(f"App-Verlauf: {type(e).__name__}")
        return ok

    def stand(self, daten: dict) -> bool:
        """Momentaufnahme für die Startseite der App (offene Signale, Aktien, Marktlage)."""
        return self.verlauf([{"a": "stand", "t": int(datetime.now(timezone.utc).timestamp()), **daten}], "stand")
