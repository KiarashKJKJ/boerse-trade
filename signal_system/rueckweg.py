"""Verbindung zwischen App und System über öffentliche Nostr-Relays, in beide Richtungen.

App -> System   Anmeldungen und Fragen. ntfy.sh lässt fremde Webseiten nur lesen, nicht schreiben. Nostr-Relays sind dafür gedacht,
                dass Apps im Browser dort eigene Daten ablegen (NIP-78, Art 30078).
System -> App   Startseite und Antworten. ntfy.sh nimmt je Adresse nur 250 Nachrichten am Tag an, die bleiben für die Meldungen.

Je Fach bleibt nur der neueste Eintrag liegen, eine Anmeldung wochenlang: Wer sich am Sonntag anmeldet, ist am Montag dabei. Geschrieben
wird an alle eingestellten Relays, und gelesen wird bei allen – ein paar davon dürfen ausfallen. Lesen kann die Einträge nur, wer den Code kennt.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from typing import Callable

from cryptography.hazmat.primitives.asymmetric import ec

from .push import ORDNUNG_K1

ART = 30078


def _marke(name: str, *teile: bytes) -> int:
    m = hashlib.sha256(name.encode()).digest()
    return int.from_bytes(hashlib.sha256(m + m + b"".join(teile)).digest(), "big")


def unterschreiben(geheim: ec.EllipticCurvePrivateKey, nachricht: bytes, zufall: bytes | None = None) -> bytes:
    """Schnorr-Unterschrift nach BIP 340, wie sie jedes Relay prüft."""
    def gerade(zahl: int) -> tuple[int, bytes]:
        """Punkt zur Zahl. Es zählt nur der mit gerader zweiter Koordinate, sonst wechselt die Zahl das Vorzeichen."""
        p = ec.derive_private_key(zahl, ec.SECP256K1()).public_key().public_numbers()
        return ORDNUNG_K1 - zahl if p.y % 2 else zahl, p.x.to_bytes(32, "big")

    d, absender = gerade(geheim.private_numbers().private_value)
    maske = (d ^ _marke("BIP0340/aux", os.urandom(32) if zufall is None else zufall)).to_bytes(32, "big")
    k, r = gerade(_marke("BIP0340/nonce", maske, absender, nachricht) % ORDNUNG_K1)
    return r + ((k + _marke("BIP0340/challenge", r, absender, nachricht) * d) % ORDNUNG_K1).to_bytes(32, "big")


def eintrag(geheim: ec.EllipticCurvePrivateKey, fach: str, inhalt: str, gueltig: int, zeit: int) -> dict:
    """Fertig unterschriebener Eintrag für ein Relay, gültig für `gueltig` Sekunden."""
    absender, tags = f"{geheim.public_key().public_numbers().x:064x}", [["d", fach], ["expiration", str(zeit + gueltig)]]
    kennung = hashlib.sha256(json.dumps([0, absender, zeit, ART, tags, inhalt], ensure_ascii=False, separators=(",", ":")).encode()).digest()
    return {"id": kennung.hex(), "pubkey": absender, "created_at": zeit, "kind": ART, "tags": tags, "content": inhalt,
            "sig": unterschreiben(geheim, kennung).hex()}


class Rueckweg:
    def __init__(self, relays: list[str], absender: str, annehmen: Callable[[dict], None], log: Callable[[str], None] = print,
                 geheim: ec.EllipticCurvePrivateKey | None = None):
        """absender: öffentlicher Schlüssel, mit dem die App unterschreibt. annehmen bekommt jeden Eintrag (auch mehrfach).
        geheim: damit unterschreibt das System, was es ablegt."""
        self.relays, self.log = list(relays), log
        self._frage = json.dumps(["REQ", "app", {"authors": [absender], "kinds": [ART]}])
        self._annehmen, self._geheim = annehmen, geheim
        self._ende, self._sperre = threading.Event(), threading.Lock()
        self._faeden: list[threading.Thread] = []
        self.verbunden: set[str] = set()
        self._leitungen: dict[str, object] = {}
        self._wartet: dict[str, threading.Semaphore] = {}  # Kennung eines Eintrags -> zählt die Relays, die ihn angenommen haben
        self._zeiten: dict[str, int] = {}                  # Fach -> Zeit des letzten Eintrags: Der nächste muss neuer sein
        self._abgelehnt: set[tuple[str, str]] = set()

    def starten(self) -> None:
        """Bei allen Relays dauerhaft mitlesen."""
        if not self._faeden:
            self._faeden = [threading.Thread(target=self._mitlesen, args=(r,), name="app-rueckweg", daemon=True) for r in self.relays]
            for faden in self._faeden:
                faden.start()

    def beenden(self) -> None:
        self._ende.set()

    def ablegen(self, fach: str, inhalt: str, gueltig: int, frist: float = 3.0) -> bool:
        """Etwas für die App bereitlegen, bei allen verbundenen Relays zugleich. True, sobald zwei davon es angenommen haben:
        Die App liest bei allen mit, eines kann also auch gerade bei ihr fehlen."""
        genug = min(2, len(self.relays))
        with self._sperre:
            leitungen = list(self._leitungen.values())
            if not genug or len(leitungen) < genug:
                return False
            zeit = self._zeiten[fach] = max(int(time.time()), self._zeiten.get(fach, 0) + 1)
        e, angenommen = eintrag(self._geheim, fach, inhalt, gueltig, zeit), threading.Semaphore(0)
        self._wartet[e["id"]] = angenommen
        try:
            for leitung in leitungen:
                try:
                    leitung.send(json.dumps(["EVENT", e]))
                except Exception:  # gerade abgerissen, _mitlesen verbindet sich neu
                    pass
            ende = time.monotonic() + frist
            return all(angenommen.acquire(timeout=max(0.0, ende - time.monotonic())) for _ in range(genug))
        finally:
            self._wartet.pop(e["id"], None)

    def _bestaetigt(self, relay: str, kennung: str, ok: bool, grund: str) -> None:
        if ok and (wartet := self._wartet.get(kennung)):
            wartet.release()
        elif not ok and (relay, grund := grund.split(":")[0][:30]) not in self._abgelehnt:  # vorn steht das Stichwort, etwa „rate-limited“
            self._abgelehnt.add((relay, grund))
            self.log(f"App: {relay} nimmt etwas nicht an ({grund})")

    def _mitlesen(self, relay: str) -> None:
        pause = 3.0
        while not self._ende.is_set():
            war_da = False
            try:
                self._lesen(relay)
            except Exception as e:  # Verbindung weg: neu verbinden, solange lesen die anderen mit
                war_da = relay in self.verbunden
                self.verbunden.discard(relay)
                if war_da and not self.verbunden:
                    self.log(f"App-Rückweg: gerade kein Relay erreichbar ({type(e).__name__})")
            pause = 3.0 if war_da else min(300.0, pause * 2)
            self._ende.wait(pause)

    def _lesen(self, relay: str) -> None:
        from websockets.sync.client import connect
        with connect(relay, open_timeout=10, close_timeout=2, max_size=200_000) as ws:
            ws.send(self._frage)
            with self._sperre:
                self._leitungen[relay] = ws
            try:
                while not self._ende.is_set():
                    try:
                        roh = ws.recv(timeout=40)
                    except TimeoutError:
                        if not ws.ping().wait(15):  # still abgerissen
                            raise ConnectionError("keine Antwort") from None
                        continue
                    art, *rest = json.loads(roh)
                    if art == "EVENT":
                        self._annehmen(rest[1])
                    elif art == "OK":
                        self._bestaetigt(relay, str(rest[0]), rest[1] is True, str(rest[2] if len(rest) > 2 else ""))
                    elif art == "EOSE":  # alles Abgelegte ist da, ab jetzt kommt Neues sofort
                        self.verbunden.add(relay)
                    elif art == "CLOSED":
                        raise ConnectionError(str(rest[-1])[:80])
            finally:
                with self._sperre:
                    self._leitungen.pop(relay, None)
