"""Probiert die App im iPhone-Simulator aus (läuft auf GitHub, braucht einen Mac mit Xcode und XcodeGen):
ein Durchlauf in echtem Safari (app_selbstlauf.js), das Einrichten wie auf dem Handy samt eigenem Kauf und das neue Symbol auf einem Handy,
das die App schon hat (beides iphone/Installieren.swift).

    python tests/app_iphone.py [Ordner für Bilder]
    python tests/app_iphone.py bilder --teil=durchlauf     # nur das eine, oder --teil=einrichten, --teil=umstieg
    python tests/app_iphone.py --nur-server     # zum Ausprobieren ohne Mac: Adresse im Browser öffnen
"""
from __future__ import annotations

import json
import os
import plistlib
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app_umgebung import OHNE_BOERSE, aufbauen  # noqa: E402
from tls_davor import zertifikate  # noqa: E402

PROJEKT = Path(__file__).resolve().parent / "iphone"
RECHNER = "signale.example.com"  # zeigt auf diesen Mac (/etc/hosts, siehe app.yml)
SCHREIBER = (Path(__file__).resolve().parent / "app_fahrtenschreiber.js").read_text(encoding="utf-8")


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


def deutsch(kennung: str) -> None:
    """Sprache vor dem ersten Start einstellen, damit alles so heißt wie auf einem deutschen iPhone."""
    datei = Path.home() / f"Library/Developer/CoreSimulator/Devices/{kennung}/data/Library/Preferences/.GlobalPreferences.plist"
    datei.parent.mkdir(parents=True, exist_ok=True)
    alt = plistlib.loads(datei.read_bytes()) if datei.exists() else {}
    datei.write_bytes(plistlib.dumps({**alt, "AppleLanguages": ["de-DE"], "AppleLocale": "de_DE"}, fmt=plistlib.FMT_BINARY))


# Was der Test nicht braucht, den Mac aber beschäftigt. Vor allem Apples Mitteilungsdienst: Auf den Macs von GitHub bekommt er keine Verbindung,
# versucht es ohne Pause und schreibt dabei so viel mit, dass für Safari kaum etwas übrig bleibt. Anmelden könnte er die App dort ohnehin nicht.
UNNOETIG = ("com.apple.apsd", "com.apple.amsengagementd", "com.apple.mediaanalysisd", "com.apple.photoanalysisd", "com.apple.triald")


def entlasten(kennung: str, gestartet: bool) -> None:
    """Diese Dienste im Simulator abstellen: vor dem Start in seiner Liste, danach noch einmal bei ihm selbst, falls sie trotzdem laufen."""
    if gestartet:
        liste = [z.split("\t") for z in simctl("spawn", kennung, "launchctl", "list").splitlines()]
        laufen = [z[-1] for z in liste if z[-1] in UNNOETIG and z[0].isdigit()]
        print("Unnötige Dienste:", ", ".join(laufen) or "alle aus", flush=True)
        for dienst in laufen:
            for befehl in ("disable", "bootout"):
                simctl("spawn", kennung, "launchctl", befehl, f"system/{dienst}")
        return
    try:
        datei = Path(f"/private/var/tmp/com.apple.CoreSimulator.SimDevice.{kennung}/disabled.plist")
        datei.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        alt = plistlib.loads(datei.read_bytes()) if datei.exists() else {}
        datei.write_bytes(plistlib.dumps({**alt, **dict.fromkeys(UNNOETIG, True)}))
    except OSError as e:
        print(f"Dienste lassen sich vor dem Start nicht abstellen: {e}")


def selbstlauf(nachbau, foto) -> bool:
    """Die Seite spielt sich selbst durch und meldet, was sie dabei sieht."""
    gelesen, gut, ende = 0, True, time.monotonic() + 540
    while time.monotonic() < ende:
        with nachbau.neu:
            nachbau.neu.wait(1)
            neue = [json.loads(n["message"]) for n in nachbau.nachrichten if n["topic"] == "bericht"][gelesen:]
        for n in neue:
            gelesen += 1
            if n["was"] == "ENDE":
                return gut
            if n["was"].startswith("FOTO "):
                foto(f"{gelesen:02d}_{n['was'][5:]}")
                nachbau.dazu({"topic": "weiter", "message": "gemacht"})
                continue
            gut = gut and n["ok"]
            print(f"{'✅' if n['ok'] else '❌'} {n['was']}  {n['info']}".rstrip(), flush=True)
    print("❌ Zeit abgelaufen")
    foto("19_haengt")
    return False


def _test_laufen_lassen(welcher: str, kennung: str, ablage: str, bilder: Path, umgebung: dict[str, str], neue_fassung) -> tuple[int, str]:
    """(Rückgabewert, Protokoll) – macht nebenbei die Bilder, um die der Test bittet."""
    protokoll = Path(ablage) / "protokoll.txt"
    with protokoll.open("w", encoding="utf-8") as ausgabe:
        test = subprocess.Popen(["xcodebuild", "test-without-building", "-project", "Installieren.xcodeproj", "-scheme", "Installieren",
                                 "-destination", f"id={kennung}", "-derivedDataPath", ablage, f"-only-testing:InstallierenTests/Installieren/{welcher}"], cwd=PROJEKT, stdout=ausgabe, stderr=subprocess.STDOUT,
                                env={**os.environ, "TEST_RUNNER_BILDER": str(bilder.resolve()), **{f"TEST_RUNNER_{k}": v for k, v in umgebung.items()}})
        ende = time.monotonic() + 2100
        while test.poll() is None and time.monotonic() < ende:
            if (wunsch := bilder / "fassung.neu").exists():     # jetzt soll die neue Fassung der App erscheinen
                neue_fassung()
                wunsch.unlink()
            if (kopie := bilder / "zwischenablage.kopieren").exists():     # der Test möchte etwas in die Zwischenablage legen
                try:
                    r = subprocess.run(["xcrun", "simctl", "pbcopy", kennung], input=kopie.read_text(), text=True, capture_output=True, timeout=60)
                    print("Zwischenablage gefüllt" if not r.returncode else f"Zwischenablage: {r.stderr.strip()[:300]}", flush=True)
                except subprocess.TimeoutExpired:
                    print("Zwischenablage: dauert zu lange", flush=True)
                kopie.unlink()
            for bitte in sorted(bilder.glob("*.bitte")):     # der Test bittet um ein Bild und wartet darauf
                ziel = bitte.with_suffix(".png")
                for _ in range(2):   # der Simulator hängt manchmal kurz
                    try:
                        simctl("io", kennung, "screenshot", "--type=png", str(ziel.resolve()), frist=32)
                        break
                    except subprocess.TimeoutExpired:
                        ziel.unlink(missing_ok=True)
                else:
                    print(f"Kein Bild: {bitte.stem}")
                bitte.unlink()
            time.sleep(0.2)
        if test.poll() is None:
            print("❌ Zeit abgelaufen")
            test.kill()
            test.wait()
    return test.returncode, protokoll.read_text(encoding="utf-8", errors="replace")


def kurz(text: str) -> str:
    """Vom Protokoll nur die Schritte und Fehler, dazu (falls etwas fehlt) das, was gerade zu sehen war."""
    zeilen, gezeigt = [], 0
    for z in text.splitlines():
        if "SCHRITT" in z or "error:" in z or "Test Case" in z:
            zeilen.append(z[:400])
            gezeigt = 0
        elif "label:" in z and not re.match(r"\s*t =\s", z) and gezeigt < 90:
            zeilen.append(re.sub(r", 0x[0-9a-f]+|, Focused", "", z.strip())[:200])
            gezeigt += 1
    return "\n".join(zeilen)


def alte_fassung(seite: Path):
    """Legt zuerst eine alte Fassung der App mit rotem Symbol auf den Server. Gibt zurück, womit danach die neue erscheint."""
    Image.new("RGB", (180, 180), (255, 0, 0)).save(seite / "icons" / "alt.png")
    neu = {name: (seite / name).read_text(encoding="utf-8") for name in ("index.html", "sw.js")}
    (seite / "index.html").write_text(re.sub(r'(rel="apple-touch-icon" href=")[^"]+', r"\1icons/alt.png", neu["index.html"]), encoding="utf-8")
    (seite / "sw.js").write_text(neu["sw.js"].replace('VERSION = "', 'VERSION = "alt-'), encoding="utf-8")
    return lambda: [(seite / name).write_text(text, encoding="utf-8") for name, text in neu.items()]


def neues_symbol(text: str, bilder: Path) -> bool:
    """Ist es wirklich das neue und nicht das rote? Dazu ein Bild davon in voller Schärfe, denn die anderen werden fürs Protokoll verkleinert."""
    stelle, home = re.search(r"Neues Symbol öffnen: „[^“]*“ bei (\d+), (\d+)", text), max(bilder.glob("*_home.png"), default=None)
    if not (stelle and home):
        return False
    x, y = (int(z) * 3 for z in stelle.groups())   # drei Bildpunkte je Punkt
    symbol = Image.open(home).convert("RGB").crop((x - 200, y - 200, x + 200, y + 200))
    symbol.save(bilder / f"{home.stem}_symbol.png")
    r, g, _ = symbol.crop((140, 140, 260, 260)).resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    print("SCHRITT ❌ Noch das alte Symbol" if r > 150 and g < 80 else "SCHRITT ✅ Es ist das neue Symbol")
    return not (r > 150 and g < 80)


def fahrt_zeigen(nachbau) -> None:
    print("Fahrtenschreiber (nur die ausgedachte Testseite):")
    print("\n".join(n["message"] for n in nachbau.nachrichten if n["topic"] == "fahrt")[-60000:], flush=True)


def nachsehen(kennung: str, seit: float) -> None:
    """Etwas ging schief: War der Mac überlastet, ist im Simulator etwas abgestürzt, und was weiß iOS über die Frage nach den Mitteilungen?"""
    frage = 'process == "webpushd" OR (process == "SpringBoard" AND (eventMessage CONTAINS[c] "webapp" OR eventMessage CONTAINS[c] "authorization"))'
    for was, befehl in (("Mac", ["sh", "-c", "uptime; memory_pressure -Q; df -h /System/Volumes/Data; ps -Ao time,pcpu,comm | sort -t: -k1,1nr -k2,2nr | head -16"]),
                        ("iOS", ["xcrun", "simctl", "spawn", kennung, "log", "show", "--last", "8m", "--style", "compact", "--predicate", frage])):
        try:
            r = subprocess.run(befehl, capture_output=True, text=True, errors="replace", timeout=150)
            print(f"{was}:\n" + "\n".join(z[:260] for z in (r.stdout or r.stderr).splitlines()[-120:]), flush=True)
        except subprocess.TimeoutExpired:
            print(f"{was}: antwortet nicht")
    for datei in sorted((Path.home() / "Library/Logs/DiagnosticReports").glob("*.ips")):
        if datei.stat().st_mtime > seit:
            grund = re.findall(r'"(?:exception|termination|asi)" ?: ?\{[^}]{0,300}\}', datei.read_text(encoding="utf-8", errors="replace"))
            print("Abgestürzt:", datei.name, *grund[:3])


def einrichten(kennung: str, ablage: str, bilder: Path, umstieg: bool) -> bool:
    """Link mit Code öffnen, zum Home-Bildschirm hinzufügen, von dort starten, Mitteilungen erlauben, einen Kauf eintragen. Oder der Umstieg:
    Das Handy hat die App schon, dann erscheint eine Fassung mit neuem Symbol."""
    stelle, zertifikat = zertifikate(RECHNER, Path(ablage))
    simctl("keychain", kennung, "add-root-cert", str(stelle))
    adresse, code, befehl, nachbau = aufbauen(rechner=RECHNER, zertifikat=zertifikat, vorspann=OHNE_BOERSE + SCHREIBER)
    print(f"Testseite: {adresse}", flush=True)
    neue_fassung, seit = alte_fassung(nachbau.ordner) if umstieg else None, time.time()

    def wach():     # ohne frischen Stand denkt die App nach sieben Minuten, das System schläft
        while True:
            time.sleep(60)
            befehl("stand")

    threading.Thread(target=wach, daemon=True).start()
    try:
        simctl("openurl", kennung, adresse)     # Der allererste Start von Safari dauert lange. Er soll nicht in den Test fallen.
    except subprocess.TimeoutExpired:
        print("Safari braucht lange zum Starten")
    time.sleep(60)
    for _ in range(2):
        code_ende, text = _test_laufen_lassen("testNebenDerAltenApp" if umstieg else "testAufDenHomeBildschirm", kennung, ablage, bilder,
                                              {"ADRESSE": f"{adresse}#code={code}", "CODE": code}, neue_fassung)
        if "failed to initialize for UI testing" not in text:
            break
        print("Der Simulator war noch nicht bereit", flush=True)   # kam gar nicht bis zur App: noch ein Versuch
    print(kurz(text)[:60000])
    print(f"Last am Ende: {os.getloadavg()[0]:.0f}")
    symbol = neues_symbol(text, bilder)
    fahrt_zeigen(nachbau)
    if code_ende:
        print("Laufende Apps:\n" + "\n".join(z for z in simctl("spawn", kennung, "launchctl", "list").splitlines() if "UIKitApplication" in z))
        if "SCHRITT" not in text:
            print(text[-3000:])
        nachsehen(kennung, seit)
    return code_ende == 0 and symbol


def main() -> int:
    vorspann = (Path(__file__).parent / "app_selbstlauf.js").read_text(encoding="utf-8")
    adresse, _, _, nachbau = aufbauen(vorspann=OHNE_BOERSE + SCHREIBER + vorspann)
    print(f"Testseite: {adresse}", flush=True)
    if "--nur-server" in sys.argv:
        return 0 if selbstlauf(nachbau, lambda name: None) else 1
    teil = next((a.partition("=")[2] for a in sys.argv if a.startswith("--teil=")), "")
    bilder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
    t0, gut, bau = time.monotonic(), True, None
    name, kennung = neuestes_iphone()
    deutsch(kennung)
    ablage = tempfile.mkdtemp(prefix="xcode-")
    if teil != "durchlauf":
        bau = subprocess.Popen(f"nice -n 15 xcodegen generate --quiet && nice -n 15 xcodebuild build-for-testing -quiet -project Installieren.xcodeproj -scheme Installieren "
                               f"-destination id={kennung} -derivedDataPath {ablage}", shell=True, cwd=PROJEKT, text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    entlasten(kennung, gestartet=False)
    simctl("boot", kennung)
    try:
        simctl("bootstatus", kennung, "-b", frist=1500)    # auf langsamen Macs dauert der erste Start 6 bis über 10 Minuten
    except subprocess.TimeoutExpired:
        sys.exit(f"❌ {name} ist nach {time.monotonic() - t0:.0f} s noch nicht gestartet, Last {os.getloadavg()[0]:.0f}: Zeit abgelaufen")
    print(f"{name} gestartet nach {time.monotonic() - t0:.0f} s, Last {os.getloadavg()[0]:.0f}", flush=True)
    entlasten(kennung, gestartet=True)
    if bau:
        ausgabe = bau.communicate(timeout=900)[0]     # erst fertig bauen: beides zugleich bremst den Simulator aus
        print(f"Test gebaut nach {time.monotonic() - t0:.0f} s, Last {os.getloadavg()[0]:.0f}" if not bau.returncode else "❌ Test lässt sich nicht bauen:\n" + ausgabe[-3000:], flush=True)
    simctl("status_bar", kennung, "override", "--time", "17:05", "--batteryState", "charged", "--batteryLevel", "100")
    simctl("ui", kennung, "appearance", "dark")
    if teil in ("", "durchlauf"):
        simctl("openurl", kennung, adresse)
        gut = selbstlauf(nachbau, lambda name: simctl("io", kennung, "screenshot", "--type=png", str(bilder / f"{name}.png")))
        print("Durchlauf in Safari", "bestanden" if gut else "NICHT bestanden", f"({time.monotonic() - t0:.0f} s)", flush=True)
        fahrt_zeigen(nachbau)
    if bau:
        fertig = not bau.returncode and einrichten(kennung, ablage, bilder, umstieg=teil == "umstieg")
        print("Einrichten auf dem Home-Bildschirm", "bestanden" if fertig else "NICHT bestanden", f"({time.monotonic() - t0:.0f} s)")
        gut = gut and fertig
    return 0 if gut else 1


if __name__ == "__main__":
    sys.exit(main())
