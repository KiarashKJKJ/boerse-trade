"""Probiert die App in echtem Safari im iPhone-Simulator aus (läuft auf GitHub, braucht einen Mac mit Xcode).

    python tests/app_iphone.py [Ordner für Bilder]
    python tests/app_iphone.py --nur-server     # zum Ausprobieren ohne Mac: Adresse im Browser öffnen
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app_umgebung import aufbauen  # noqa: E402


def simctl(*befehl: str, frist: float = 240) -> str:
    r = subprocess.run(["xcrun", "simctl", *befehl], capture_output=True, text=True, timeout=frist)
    if r.returncode:
        print(f"simctl {' '.join(befehl[:2])}: {r.stderr.strip()[:300]}")
    return r.stdout


def neuestes_iphone() -> tuple[str, str]:
    """(Name, Kennung) des größten iPhones mit dem neuesten iOS."""
    auswahl = []
    for laufzeit, geraete in json.loads(simctl("list", "devices", "available", "-j"))["devices"].items():
        if m := re.search(r"iOS-(\d+)-(\d+)", laufzeit):
            auswahl += [((int(m[1]), int(m[2])), "Pro Max" in g["name"], g["name"], g["udid"]) for g in geraete if "iPhone" in g["name"]]
    version, _, name, kennung = max(auswahl)
    return f"{name} mit iOS {version[0]}.{version[1]}", kennung


def main() -> int:
    vorspann = (Path(__file__).parent / "app_selbstlauf.js").read_text(encoding="utf-8")
    adresse, _, _, nachbau = aufbauen(vorspann=vorspann)
    print(f"Testseite: {adresse}", flush=True)
    ohne_mac = "--nur-server" in sys.argv
    bilder = Path(sys.argv[1]) if len(sys.argv) > 1 and not ohne_mac else None
    if not ohne_mac:
        t0 = time.monotonic()
        name, kennung = neuestes_iphone()
        simctl("boot", kennung)
        simctl("bootstatus", kennung, "-b", frist=600)
        print(f"{name} gestartet nach {time.monotonic() - t0:.0f} s", flush=True)
        simctl("status_bar", kennung, "override", "--time", "17:05", "--batteryState", "charged", "--batteryLevel", "100")
        simctl("ui", kennung, "appearance", "dark")
        simctl("openurl", kennung, adresse)

    gelesen, gut, ende = 0, True, time.monotonic() + 300
    while time.monotonic() < ende:
        with nachbau.neu:
            nachbau.neu.wait(1)
            neue = [json.loads(n["message"]) for n in nachbau.nachrichten if n["topic"] == "bericht"][gelesen:]
        for n in neue:
            gelesen += 1
            if n["was"] == "ENDE":
                print("Durchlauf im iPhone-Simulator", "bestanden" if gut else "NICHT bestanden")
                return 0 if gut else 1
            if n["was"].startswith("FOTO "):
                if bilder:
                    simctl("io", kennung, "screenshot", "--type=png", str(bilder / f"{gelesen:02d}_{n['was'][5:]}.png"))
                nachbau.dazu({"topic": "weiter", "message": "gemacht"})
                continue
            gut = gut and n["ok"]
            print(f"{'✅' if n['ok'] else '❌'} {n['was']}  {n['info']}".rstrip(), flush=True)
    print("❌ Zeit abgelaufen")
    if bilder:
        simctl("io", kennung, "screenshot", "--type=png", str(bilder / "99_haengt.png"))
    return 1


if __name__ == "__main__":
    sys.exit(main())
