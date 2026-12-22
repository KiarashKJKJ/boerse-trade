"""Rückweg aus der App: Anmeldungen und Fragen kommen verschlüsselt über öffentliche Nostr-Relays.

ntfy.sh lässt fremde Webseiten nur lesen, nicht schreiben. Nostr-Relays sind dafür gedacht, dass Apps im Browser dort
eigene Daten ablegen (NIP-78, Art 30078). Je Handy bleibt nur der neueste Eintrag liegen, und zwar wochenlang: Wer sich
am Sonntag anmeldet, ist am Montag dabei. Die App schreibt an alle eingestellten Relays, hier wird bei allen mitgelesen –
es genügt also, wenn eines davon läuft. Lesen kann die Einträge nur, wer den Code kennt.
"""
from __future__ import annotations

import json
import threading
from typing import Callable

ART = 30078


class Rueckweg:
    def __init__(self, relays: list[str], absender: str, annehmen: Callable[[dict], None], log: Callable[[str], None] = print):
        """absender: öffentlicher Schlüssel, mit dem die App unterschreibt. annehmen bekommt jeden Eintrag (auch mehrfach)."""
        self.relays, self.log = list(relays), log
        self._frage = json.dumps(["REQ", "app", {"authors": [absender], "kinds": [ART]}])
        self._annehmen = annehmen
        self._ende = threading.Event()
        self._faeden: list[threading.Thread] = []
        self.verbunden: set[str] = set()

    def starten(self) -> None:
        """Bei allen Relays dauerhaft mitlesen."""
        if not self._faeden:
            self._faeden = [threading.Thread(target=self._mitlesen, args=(r,), name="app-rueckweg", daemon=True) for r in self.relays]
            for faden in self._faeden:
                faden.start()

    def beenden(self) -> None:
        self._ende.set()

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
                elif art == "EOSE":  # alles Abgelegte ist da, ab jetzt kommt Neues sofort
                    self.verbunden.add(relay)
                elif art == "CLOSED":
                    raise ConnectionError(str(rest[-1])[:80])
