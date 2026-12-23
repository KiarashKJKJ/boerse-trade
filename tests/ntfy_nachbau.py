"""Kleiner Nachbau von ntfy.sh für Tests ohne Internet: senden (JSON oder Bild), nachlesen und live mitlesen.

    python tests/ntfy_nachbau.py 8099 app/     # auf Port 8099, liefert zusätzlich die Dateien aus app/ aus
"""
from __future__ import annotations

import json
import mimetypes
import re
import sys
import threading
import time
from email.header import decode_header, make_header
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


class Nachbau:
    def __init__(self, ordner: str | None = None):
        self.nachrichten: list[dict] = []
        self.dateien: dict[str, bytes] = {}
        self.extra: dict[str, bytes] = {}      # Pfad -> Inhalt (z. B. konfig.json für die App)
        self.ordner = Path(ordner).resolve() if ordner else None
        self.neu = threading.Condition()
        self.abgerissen = 0  # wie oft alle Leitungen schon abgebrochen sind
        self.anfragen: list[str] = []
        self.troedelt: set[str] = set()  # diese Pfade antworten erst nach 8 Sekunden
        self.fehlt: set[str] = set()     # und diese gerade gar nicht, wie kurz nach dem Veröffentlichen
        self.voll = False   # das Tageslimit ist verbraucht
        self.still = False  # wie am Wochenende: Es liegt nichts bereit, und es kommt auch nichts

    def dazu(self, d: dict) -> dict:
        with self.neu:
            d = {"id": f"n{len(self.nachrichten):05d}", "time": int(time.time()), "event": "message", **d}
            self.nachrichten.append(d)
            self.neu.notify_all()
        return d

    def abreissen(self) -> None:
        with self.neu:
            self.abgerissen += 1
            self.neu.notify_all()

    def ab(self, themen: str, since: str) -> list[dict]:
        liste = [n for n in self.nachrichten if n["topic"] in themen.split(",") and not self.still]
        ids = [n["id"] for n in liste]
        if since in ids:
            return liste[ids.index(since) + 1:]
        if since == "latest":
            return liste[-1:]
        if since.isdigit():
            return [n for n in liste if n["time"] >= int(since)]
        return liste if since not in ("none", "") else []


def server(nachbau: Nachbau, port: int = 0) -> ThreadingHTTPServer:
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def handle_one_request(self):
            # Safari versucht es zuerst mit https: sofort auflegen, sonst wartet es ewig auf eine Antwort
            try:
                if self.rfile.peek(1)[:1] != b"\x16":
                    return super().handle_one_request()
            except ConnectionResetError:
                pass
            self.close_connection = True

        def _kopf(self, code: int, typ: str = "application/json", laenge: int | None = None):
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, PUT, POST, OPTIONS")
            if laenge is not None:
                self.send_header("Content-Length", str(laenge))
            else:
                self.send_header("Connection", "close")
            self.end_headers()

        def _antwort(self, daten: bytes, typ: str = "application/json", code: int = 200):
            self._kopf(code, typ, len(daten))
            self.wfile.write(daten)

        def do_OPTIONS(self):
            self._kopf(204, laenge=0)

        def do_POST(self):
            koerper = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            pfad = urlsplit(self.path).path.strip("/")
            frage = parse_qs(urlsplit(self.path).query)
            nachbau.anfragen.append(f"POST /{pfad}")
            if not pfad and self.headers.get("Origin"):  # so verhält sich das echte ntfy.sh gegenüber einem Browser
                self.send_response(403)
                self.send_header("Content-Length", "0")
                return self.end_headers()
            if nachbau.voll:
                return self._antwort(b'{"code":42908,"http":429,"error":"limit reached: daily message quota reached"}', code=429)
            if not pfad:
                d = json.loads(koerper)
                if len(d.get("message", "").encode()) > 4096:
                    return self._antwort(b'{"code":41301}', code=413)
                return self._antwort(json.dumps(nachbau.dazu(d)).encode())
            text = lambda name: str(make_header(decode_header(self.headers.get(name) or ""))).replace("\\n", "\n")  # noqa: E731
            stufe = self.headers.get("Priority", "")   # Safari schickt hier seine eigene Angabe mit („u=3, i“)
            d = {"topic": pfad, "message": text("Message"), "title": text("Title"),
                 "priority": int(stufe if stufe.isdigit() else frage.get("priority", ["3"])[0])}
            if self.headers.get("Actions"):
                d["actions"] = json.loads(self.headers["Actions"])
            if self.headers.get("Filename"):
                name = f"datei/{len(nachbau.dateien)}.png"
                nachbau.dateien[name] = koerper
                d["attachment"] = {"name": self.headers["Filename"], "type": "image/png", "size": len(koerper),
                                   "url": f"http://{self.headers['Host']}/{name}"}
            elif koerper:
                d["message"] = koerper.decode()
            self._antwort(json.dumps(nachbau.dazu(d)).encode())

        do_PUT = do_POST

        def do_GET(self):
            teile = urlsplit(self.path)
            pfad, frage = teile.path.lstrip("/"), parse_qs(teile.query)
            nachbau.anfragen.append(f"GET /{pfad}?{teile.query}")
            if pfad in nachbau.troedelt:
                time.sleep(8)
            if pfad in nachbau.fehlt:
                return self._antwort(b"404", "text/html", code=404)
            if pfad in nachbau.dateien:
                return self._antwort(nachbau.dateien[pfad], "image/png")
            if m := re.fullmatch(r"([\w,-]+)/sse", pfad):
                return self._strom(m[1], frage.get("since", ["none"])[0], sse=True)
            if m := re.fullmatch(r"([\w,-]+)/json", pfad):
                since = frage.get("since", ["none" if "poll" not in frage else "all"])[0]
                if "poll" in frage:
                    return self._antwort("".join(json.dumps(n) + "\n" for n in nachbau.ab(m[1], since)).encode(), "application/x-ndjson")
                return self._strom(m[1], since)
            if pfad in nachbau.extra:
                return self._antwort(nachbau.extra[pfad], mimetypes.guess_type(pfad)[0] or "application/json")
            if nachbau.ordner:
                datei = (nachbau.ordner / (pfad or "index.html")).resolve()
                if datei.is_dir():
                    datei /= "index.html"
                if datei.is_file() and datei.is_relative_to(nachbau.ordner):
                    typ = "text/javascript" if datei.suffix == ".js" else "application/manifest+json" if datei.suffix == ".webmanifest" \
                        else mimetypes.guess_type(datei.name)[0] or "application/octet-stream"
                    return self._antwort(datei.read_bytes(), typ + ("; charset=utf-8" if typ.startswith("text/") else ""))
            self._antwort(b'{"code":40401}', code=404)

        def _strom(self, themen: str, since: str, sse: bool = False):
            self._kopf(200, "text/event-stream; charset=utf-8" if sse else "application/x-ndjson")

            def schreiben(n: dict):
                art = n["event"]  # wie bei ntfy: normale Nachrichten ohne „event:“-Zeile
                zeile = json.dumps(n).encode()
                self.wfile.write((b"" if art == "message" else b"event: " + art.encode() + b"\n") + b"data: " + zeile + b"\n\n" if sse else zeile + b"\n")

            try:
                with nachbau.neu:  # ab hier geht nichts mehr verloren
                    gesendet, alte, leitung = {n["id"] for n in nachbau.nachrichten}, nachbau.ab(themen, since), nachbau.abgerissen
                schreiben({"event": "open"})
                for n in alte:
                    schreiben(n)
                self.wfile.flush()
                while leitung == nachbau.abgerissen:
                    with nachbau.neu:  # erst nachsehen, dann warten: Während des Schreibens kann schon die nächste gekommen sein
                        nachbau.neu.wait_for(lambda: leitung != nachbau.abgerissen or nachbau.nachrichten[-1:] and nachbau.nachrichten[-1]["id"] not in gesendet, 5)
                        if leitung != nachbau.abgerissen:
                            break
                        neue = [n for n in nachbau.nachrichten if n["id"] not in gesendet]
                        gesendet |= {n["id"] for n in neue}
                        neue = [n for n in neue if n["topic"] in themen.split(",") and not nachbau.still]
                    for n in neue or [{"event": "keepalive"}]:
                        schreiben(n)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            self.close_connection = True

    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


if __name__ == "__main__":
    s = server(Nachbau(sys.argv[2] if len(sys.argv) > 2 else None), int(sys.argv[1]) if len(sys.argv) > 1 else 8099)
    print(f"ntfy-Nachbau auf http://127.0.0.1:{s.server_address[1]}")
    threading.Event().wait()
