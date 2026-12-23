"""Baut die Web-App fertig zum Veröffentlichen: kopiert app/, trägt Version und öffentliche Schlüssel ein.

    NTFY_THEMA=… python werkzeuge/app_bauen.py _seite

In die fertige Seite kommt nur Öffentliches: der Push-Schlüssel und ein Prüfwert, an dem die App erkennt,
ob der eingetippte Code stimmt. Der Code selbst steht nur verschlüsselt darin (siehe einladung).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from signal_system import push  # noqa: E402
from signal_system.config import lade_config  # noqa: E402
from signal_system.notify import app_relays, ntfy_server, ntfy_thema  # noqa: E402


def _eintragen(datei: Path, platz: str, wert: str) -> None:
    text = datei.read_text(encoding="utf-8")
    if platz not in text:
        raise SystemExit(f"{datei.name}: Der Platz für {platz} fehlt")
    datei.write_text(text.replace(platz, wert), encoding="utf-8")


def einladung(code: str) -> str:
    """Der Code, verschlüsselt mit dem Schlüssel, der aus ihm selbst entsteht: Lesen kann ihn nur, wer ihn schon einmal bekommen
    hat. Daraus baut die App unter „Freunde einladen“ den fertigen Link. Immer gleich lang, damit die Länge nichts verrät."""
    return push.b64(push.einpacken([code, push.b64(os.urandom(48))[len(code):]], push.schluessel_aus_code(code).kanal, "einladung"))


def bauen(ziel: Path, code: str, server: str, relays: list[str]) -> dict:
    quelle = WURZEL / "app"
    summe = hashlib.sha256()
    for datei in sorted(p for p in quelle.rglob("*") if p.is_file()):
        summe.update(datei.relative_to(quelle).as_posix().encode() + b"\0" + datei.read_bytes())
    shutil.copytree(quelle, ziel, dirs_exist_ok=True)
    version = summe.hexdigest()[:8]
    _eintragen(ziel / "sw.js", "__VERSION__", version)
    _eintragen(ziel / "index.html", "__SERVER__", " ".join([server, *relays]))  # nur mit diesen darf die App sprechen
    s = push.schluessel_aus_code(code)
    konfig = {"server": server, "relays": relays, "vapid": s.vapid_oeffentlich, "pruefwert": s.pruefwert, "version": version,
              "einladung": einladung(code)}
    (ziel / "konfig.json").write_text(json.dumps(konfig), encoding="utf-8")
    return konfig


if __name__ == "__main__":
    cfg = lade_config()
    thema = ntfy_thema(cfg)
    if not thema:
        raise SystemExit("Kein Thema eingestellt (GitHub-Secret NTFY_THEMA fehlt) – die App könnte sich mit nichts verbinden.")
    fertig = bauen(Path(sys.argv[1] if len(sys.argv) > 1 else "_seite"), thema, ntfy_server(cfg), app_relays(cfg))
    print(f"App gebaut, Version {fertig['version']}")
