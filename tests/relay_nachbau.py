"""Kleiner Nachbau eines Nostr-Relays für die Tests: nimmt nur richtig unterschriebene Einträge an, behält je Absender
und Fach den neuesten und schickt ihn sofort an alle, die mitlesen.

    python tests/relay_nachbau.py [Port]
"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import time

from websockets.sync.server import serve

P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _plus(a, b):
    if a is None or b is None:
        return a or b
    if a[0] == b[0] and a[1] != b[1]:
        return None
    s = (3 * a[0] * a[0] * pow(2 * a[1], -1, P) if a == b else (b[1] - a[1]) * pow(b[0] - a[0], -1, P)) % P
    x = (s * s - a[0] - b[0]) % P
    return x, (s * (a[0] - x) - a[1]) % P


def _mal(punkt, n: int):
    summe = None
    while n:
        if n & 1:
            summe = _plus(summe, punkt)
        punkt, n = _plus(punkt, punkt), n >> 1
    return summe


def unterschrift_stimmt(nachricht: bytes, absender: bytes, unterschrift: bytes) -> bool:
    """Schnorr-Unterschrift nach BIP 340, wie sie jedes echte Relay prüft."""
    x, r, s = (int.from_bytes(t, "big") for t in (absender, unterschrift[:32], unterschrift[32:]))
    y = pow(x**3 + 7, (P + 1) // 4, P)
    if x >= P or r >= P or s >= N or y * y % P != (x**3 + 7) % P:
        return False
    marke = hashlib.sha256(b"BIP0340/challenge").digest()
    e = int.from_bytes(hashlib.sha256(marke + marke + unterschrift[:32] + absender + nachricht).digest(), "big") % N
    punkt = _plus(_mal(G, s), _mal((x, y if y % 2 == 0 else P - y), N - e))
    return punkt is not None and punkt[1] % 2 == 0 and punkt[0] == r


def grund_zur_ablehnung(e: dict) -> str:
    kennung = hashlib.sha256(json.dumps([0, e["pubkey"], e["created_at"], e["kind"], e["tags"], e["content"]],
                                        ensure_ascii=False, separators=(",", ":")).encode()).digest()
    if kennung.hex() != e["id"]:
        return "invalid: event id does not match"
    if not unterschrift_stimmt(kennung, bytes.fromhex(e["pubkey"]), bytes.fromhex(e["sig"])):
        return "invalid: bad signature"
    if abs(e["created_at"] - time.time()) > 900:
        return "invalid: created_at too far off"
    return ""


class Relay:
    def __init__(self, port: int = 0):
        self.eintraege: dict[tuple, dict] = {}
        self.abgelehnt: list[str] = []
        self.voll = ""      # Grund, aus dem es gerade nichts annimmt
        self._tot: set = set()  # still abgerissene Leitungen
        self.extra = 0      # Einträge, für die jemand eigens eine Verbindung aufgebaut hat
        self.still = False  # wie am Wochenende: Was das System abgelegt hat, bekommt die App nicht
        self._leser: list[tuple] = []
        self._sperre = threading.RLock()
        self._server = serve(self._bedienen, "localhost", port)
        self.adresse = f"ws://localhost:{self._server.socket.getsockname()[1]}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def beenden(self) -> None:
        self._server.shutdown()

    def ablegen(self, e: dict) -> None:
        """Ohne Prüfung ablegen und verteilen (für Tests, die nicht unterschreiben können)."""
        fach = (e["pubkey"], e["kind"], next((t[1] for t in e["tags"] if t[0] == "d"), ""))
        with self._sperre:
            if fach not in self.eintraege or self.eintraege[fach]["created_at"] < e["created_at"]:
                self.eintraege[fach] = e
            leser = [(ws, abo) for ws, abo, filter_ in self._leser if self._passt(e, filter_) and ws not in self._tot]
        for ws, abo in leser:
            try:
                ws.send(json.dumps(["EVENT", abo, e]))
            except Exception:  # Leser ist weg
                pass

    def _zur_app(self) -> list:
        """Leitungen der App: Sie fragt nach Fächern, das System nach dem Absender."""
        with self._sperre:
            return [ws for ws, _, filter_ in self._leser if any("#d" in f for f in filter_)]

    def abreissen(self) -> None:
        for ws in self._zur_app():
            ws.close()

    def verstummen(self) -> None:
        """Das Handy hat das Netz gewechselt: Die Leitungen sind tot, ohne dass es das merkt. Neue gehen."""
        self._tot |= set(self._zur_app())

    def _passt(self, e: dict, filter_: list[dict]) -> bool:
        faecher = {t[1] for t in e["tags"] if t[0] == "d"}
        return any(e["kind"] in f.get("kinds", [e["kind"]]) and e["pubkey"] in f.get("authors", [e["pubkey"]]) and e["created_at"] >= f.get("since", 0)
                   and ("#d" not in f or (faecher & set(f["#d"]) and not self.still)) for f in filter_)

    def _bedienen(self, ws) -> None:
        steht = False
        try:
            for roh in ws:
                art, *rest = json.loads(roh)
                if art == "EVENT":
                    if ws in self._tot:
                        continue
                    self.extra += not steht
                    grund = self.voll or grund_zur_ablehnung(rest[0])
                    if grund:
                        self.abgelehnt.append(grund)
                    if not grund:
                        self.ablegen(rest[0])  # erst ablegen, dann bestätigen, wie ein echtes Relay
                    ws.send(json.dumps(["OK", rest[0]["id"], not grund, grund]))
                elif art == "REQ":
                    abo, *filter_ = rest
                    steht = True
                    with self._sperre:
                        da = [e for e in self.eintraege.values() if self._passt(e, filter_)]
                        self._leser.append((ws, abo, filter_))
                    for e in da:
                        ws.send(json.dumps(["EVENT", abo, e]))
                    ws.send(json.dumps(["EOSE", abo]))
        except Exception:  # Verbindung weg
            pass
        finally:
            with self._sperre:
                self._leser = [x for x in self._leser if x[0] is not ws]


if __name__ == "__main__":
    print(Relay(int(sys.argv[1]) if len(sys.argv) > 1 else 0).adresse, flush=True)
    threading.Event().wait()
