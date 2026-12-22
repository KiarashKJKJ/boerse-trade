"""Knöpfe unter den ntfy-Meldungen: antippen statt schreiben, ohne eigene App und ohne GitHub.

ntfy zeigt unter jeder Meldung bis zu drei Knöpfe (https://docs.ntfy.sh/publish/#action-buttons), auf dem iPhone in der Liste und beim
Gedrückthalten der Mitteilung. Ein Tipp schickt ein kurzes Wort wie „fokus GOOGL“ an ein zweites ntfy-Thema, hier wird es mitgelesen.
Das zweite Thema ergibt sich aus dem geheimen ersten: Tippen kann nur, wer auch die Meldungen bekommt. Es gehört nie ins Protokoll.

Was die Tipps bewirken, steht in bedienung.py.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

import requests

BEFEHLE = ("fokus", "fokus-aus", "fokus-wahl", "drin", "hebel", "raus", "doch", "stand", "aktie", "news")
_MUSTER = re.compile(rf"(?P<name>{'|'.join(sorted(BEFEHLE, key=len, reverse=True))})"
                     r"(?: (?P<aktie>[A-Z][A-Z0-9.-]{0,9}))?(?: (?P<zusatz>LONG|SHORT|\d{2,3}))?")
HOECHSTENS = 3             # mehr Knöpfe nimmt ntfy nicht an
JE_MINUTE = 12             # mehr Tipps in einer Minute sind kein Mensch
NACHLESEN_S = 12 * 3600    # so lange hebt ntfy Nachrichten auf


@dataclass(frozen=True)
class Knopf:
    name: str     # Beschriftung, kurz: Auf dem iPhone stehen drei nebeneinander
    befehl: str   # „fokus GOOGL“


@dataclass(frozen=True)
class Tipp:
    name: str
    aktie: str = ""
    zusatz: str = ""    # LONG, SHORT oder der Hebel
    zeit: float = 0.0   # Unix-Zeit laut ntfy
    id: str = ""


def tipp_thema(thema: str) -> str:
    """Das zweite Thema für die Tipps. Aus ihm lässt sich das erste nicht zurückrechnen."""
    return "k" + hashlib.sha256(f"knopf|{thema}".encode()).hexdigest()[:30]


def aktionen(knoepfe: list[Knopf], server: str, thema: str) -> list[dict]:
    """Knöpfe so, wie ntfy sie erwartet: Ein Tipp schickt den Befehl als POST an das zweite Thema."""
    return [{"action": "http", "label": k.name, "url": f"{server}/{tipp_thema(thema)}", "body": k.befehl} for k in knoepfe]


def tipp_aus(text: str, zeit: float = 0.0, kennung: str = "") -> Tipp | None:
    """„drin NVDA LONG“ -> Tipp. None, wenn es keiner der erlaubten Befehle ist."""
    x = _MUSTER.fullmatch(text.strip())
    return Tipp(x["name"], x["aktie"] or "", x["zusatz"] or "", zeit, kennung) if x else None


def lesen(zeile: str | bytes) -> Tipp | None:
    """Eine Zeile aus dem ntfy-Strom. None für alles, was kein gültiger Tipp ist (Lebenszeichen, fremder Text)."""
    try:
        d = json.loads(zeile)
        return tipp_aus(str(d.get("message", "")), float(d["time"]), str(d["id"])) if d.get("event") == "message" else None
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


class Mitleser:
    """Liest das zweite Thema dauerhaft mit. `neue()` gibt die Tipps seit dem letzten Aufruf."""

    def __init__(self, server: str, thema: str, log: Callable[[str], None] = print, stand: dict | None = None,
                 kopf: Callable[[], dict] = dict, uhr: Callable[[], float] = time.time, weckruf: threading.Event | None = None):
        stand = stand or {}
        self._weckruf = weckruf or threading.Event()  # gesetzt bei jedem Tipp, dann wartet der Dauerlauf nicht auf den nächsten Puls
        self._url, self.log, self._kopf, self._uhr = f"{server}/{tipp_thema(thema)}/json", log, kopf, uhr
        # Beim Wechsel zum nächsten Lauf fehlt knapp eine Minute: Ab dem letzten Stand nachlesen, Bekanntes überspringen
        self.seit = max(float(stand.get("seit") or uhr() - 600), uhr() - NACHLESEN_S)
        self._ids: deque[str] = deque(stand.get("ids") or [], maxlen=60)
        self._neu: deque[Tipp] = deque(maxlen=40)
        self._zeiten: deque[float] = deque(maxlen=JE_MINUTE)
        self._sperre, self._ende = threading.Lock(), threading.Event()
        self._faden: threading.Thread | None = None
        self.verbunden = False

    def starten(self) -> None:
        if self._faden is None:
            self._faden = threading.Thread(target=self._mitlesen, name="knoepfe", daemon=True)
            self._faden.start()

    def beenden(self) -> None:
        self._ende.set()

    def neue(self) -> list[Tipp]:
        with self._sperre:
            tipps = list(self._neu)
            self._neu.clear()
            return tipps

    def stand(self) -> dict:
        """Bis wohin gelesen und beantwortet ist – für den nächsten Lauf."""
        with self._sperre:
            wartet = {t.id for t in self._neu}
            return {"seit": min([self.seit, *(t.zeit for t in self._neu)]), "ids": [i for i in self._ids if i not in wartet][-20:]}

    def annehmen(self, zeile: str | bytes) -> None:
        t = lesen(zeile)
        if t is None:
            return
        with self._sperre:
            if t.id in self._ids:
                return
            self._ids.append(t.id)
            self.seit = max(self.seit, t.zeit)
            if len(self._zeiten) == JE_MINUTE and t.zeit - self._zeiten[0] < 60:
                return
            self._zeiten.append(t.zeit)
            self._neu.append(t)
        self._weckruf.set()

    def _mitlesen(self) -> None:
        pause = 3.0
        while not self._ende.is_set():
            try:
                self._verbindung()
                pause = 3.0
            except Exception as e:  # Verbindung weg: neu verbinden und nachlesen, was dazwischen kam
                if self.verbunden or pause == 3.0:
                    self.log(f"Knöpfe: Verbindung unterbrochen ({type(e).__name__})")  # nur die Art: Im Text stünde die Adresse
                pause = 3.0 if self.verbunden else min(300.0, pause * 2)
            self.verbunden = False
            self._ende.wait(pause)

    def _verbindung(self) -> None:
        with requests.get(self._url, params={"since": int(self.seit)}, headers={"Accept-Encoding": "identity", **self._kopf()}, stream=True, timeout=(10, 80)) as r:
            r.raise_for_status()
            for zeile in r.iter_lines(chunk_size=1):  # sofort, was da ist; alle 45 Sekunden kommt ein Lebenszeichen
                self.verbunden = True
                if self._ende.is_set():
                    return
                self.annehmen(zeile)
