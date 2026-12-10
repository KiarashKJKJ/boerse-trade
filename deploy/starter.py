#!/usr/bin/env python3
"""Starter: richtet beim ersten Mal alles ein und startet dann den Live-Modus.

Aufruf per Doppelklick auf Starten_Windows.bat bzw. Starten_Mac.command im Projektordner
(oder im Terminal: python deploy/starter.py). Ablauf:
  1. prüft die Python-Version (3.11 oder neuer),
  2. legt beim ersten Mal den Ordner .venv an und installiert die Pakete (1–3 Minuten),
  3. verbindet Telegram, falls weder ntfy noch Telegram eingerichtet ist
     (telegram_einrichten.py --wenn-noetig),
  4. startet den Live-Modus (live.py). Beenden: Fenster schließen oder Strg+C.

Nutzt nur die Standardbibliothek, damit es schon vor der Paket-Installation läuft, und bewusst
einfache Schreibweisen, damit auch eine zu alte Python-Version noch die Meldung dazu anzeigt.
"""
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
MINDESTENS = (3, 11)
DOWNLOAD = "https://www.python.org/downloads/"
LINIE = "=" * 72


class Abbruch(Exception):
    """Erwarteter Abbruch mit einer verständlichen Meldung."""


def venv_python(ordner):
    if os.name == "nt":
        return ordner / "Scripts" / "python.exe"
    return ordner / "bin" / "python"


def ausfuehren(befehl):
    """Startet ein Programm im selben Fenster und wartet, bis es fertig ist.

    Strg+C erreicht das gestartete Programm (es speichert dann in Ruhe), der Starter selbst
    ignoriert es so lange. Das Ignorieren beginnt erst nach dem Start: Sonst würde es vererbt."""
    prozess = subprocess.Popen([str(teil) for teil in befehl], cwd=str(PROJEKT))
    vorher = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        return prozess.wait()
    finally:
        signal.signal(signal.SIGINT, vorher)


def konsole_vorbereiten():
    """Umlaute sicher ausgeben (alle Systeme)."""
    for strom in (sys.stdout, sys.stderr):
        if hasattr(strom, "reconfigure"):
            try:
                strom.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def markieren_aus():
    """Windows: Ein Klick ins Fenster soll das Programm nicht anhalten.

    In der klassischen Eingabeaufforderung friert ein Klick die Ausgabe ein (Markieren-Modus),
    bis man eine Taste drückt; der Live-Modus stünde dann still. Gilt nur für dieses Fenster.
    Einfügen mit Strg+V geht weiterhin."""
    if os.name != "nt":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        eingabe = kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        modus = ctypes.c_uint32()
        if kernel32.GetConsoleMode(eingabe, ctypes.byref(modus)):
            # ENABLE_EXTENDED_FLAGS setzen, ENABLE_QUICK_EDIT_MODE löschen
            kernel32.SetConsoleMode(eingabe, (modus.value | 0x0080) & ~0x0040)
    except Exception:
        pass


def python_pruefen():
    if sys.version_info < MINDESTENS:
        raise Abbruch("Dein Python ist zu alt ({}.{}). Bitte Python 3.11 oder neuer installieren:\n"
                      "{}\nDanach den Starter noch einmal öffnen."
                      .format(sys.version_info[0], sys.version_info[1], DOWNLOAD))


def umgebung_einrichten():
    """Legt .venv an (einmalig) und installiert die Pakete, wenn requirements.txt neu oder geändert ist.
    Gibt den Python-Befehl der Umgebung zurück."""
    ordner = PROJEKT / ".venv"
    python = venv_python(ordner)
    if not python.exists():
        print("Erster Start: Ich richte alles ein. Das dauert einmalig 1 bis 3 Minuten ...\n")
        if ordner.exists():
            shutil.rmtree(str(ordner), ignore_errors=True)  # Rest eines abgebrochenen Versuchs
        rc = ausfuehren([sys.executable, "-m", "venv", ordner])
        if rc != 0 or not python.exists():
            shutil.rmtree(str(ordner), ignore_errors=True)
            hinweis = ""
            if sys.platform.startswith("linux"):
                hinweis = "\nUnter Linux fehlt dafür oft ein Paket: sudo apt install python3-venv"
            raise Abbruch("Die Programmumgebung (.venv) ließ sich nicht anlegen." + hinweis)

    anforderungen = PROJEKT / "requirements.txt"
    marke = ordner / "pakete_installiert.txt"
    soll = anforderungen.read_bytes()
    if marke.exists() and marke.read_bytes() == soll:
        return python
    print("Installiere die benötigten Pakete (pandas, yfinance …). Dafür braucht der PC Internet.\n")
    rc = ausfuehren([python, "-m", "pip", "install", "--disable-pip-version-check", "-r", anforderungen])
    if rc != 0:
        raise Abbruch("Die Pakete ließen sich nicht installieren (Meldungen siehe oben). Ist der PC online?\n"
                      "Öffne den Starter einfach noch einmal. Klappt es wieder nicht, kopiere die letzten\n"
                      "Zeilen oben und frag nach.")
    marke.write_bytes(soll)
    print("\nPakete installiert.\n")
    return python


def main():
    konsole_vorbereiten()
    try:
        python_pruefen()
        os.chdir(str(PROJEKT))
        python = umgebung_einrichten()
        if ausfuehren([python, "telegram_einrichten.py", "--wenn-noetig"]) != 0:
            raise Abbruch("Telegram ist noch nicht verbunden. Öffne den Starter einfach noch einmal.")
        markieren_aus()
        print("\n" + LINIE)
        print(" Börsen-Signal läuft. Dieses Fenster offen lassen (minimieren ist okay).")
        print(" Die Meldungen kommen aufs Handy (App ntfy bzw. Telegram). Ist der PC aus oder im")
        print(" Ruhezustand, pausiert alles. Mit Telegram: /bericht = Tagesbericht sofort, /hilfe = Befehle.")
        print(" Beenden: Fenster schließen oder Strg+C.")
        print(LINIE + "\n")
        return ausfuehren([python, "live.py"])
    except Abbruch as e:
        print("\n" + str(e))
        return 1
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
