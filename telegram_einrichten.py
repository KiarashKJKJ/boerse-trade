#!/usr/bin/env python3
"""Telegram einrichten – Schritt für Schritt, kostenlos.

    python telegram_einrichten.py               # (neu) einrichten
    python telegram_einrichten.py --wenn-noetig # nur, wenn noch nichts Gültiges gespeichert ist
                                                # (so ruft es der Starter auf)
    python telegram_einrichten.py --github      # in GitHub Actions: prüfen, wohin die Meldungen gehen
                                                # (ntfy-Thema oder Telegram-Secrets; Chat-ID per
                                                # Telegram schicken = Einrichtung nur mit dem Handy)

Telegram ist optional: Ohne Telegram kommen die Meldungen über die App ntfy (Thema in
config.yaml unter benachrichtigung). Telegram bietet zusätzlich Befehle wie /status.

Vorher in Telegram: @BotFather öffnen → /newbot → Namen und Benutzernamen vergeben
(der Benutzername muss auf "bot" enden). BotFather schickt dir ein Token (123456789:AAH…).

Dieses Programm
  1. fragt nach dem Token und prüft es bei Telegram,
  2. wartet, bis du deinem Bot eine Nachricht schickst, und liest so deine Chat-ID aus,
  3. speichert beides in der Datei .env (bleibt auf deinem Rechner),
  4. schickt dir eine Testnachricht und richtet das Befehlsmenü ein.
"""
from __future__ import annotations

import html
import os
import re
import sys
import time
from pathlib import Path

import requests
import yaml

from signal_system import konsole_utf8
from signal_system.config import TOKEN_IM_TEXT, lade_config, telegram_zugang
from signal_system.notify import ntfy_thema
from signal_system.telegram_bot import BEFEHLE

PROJEKT = Path(__file__).resolve().parent
API = "https://api.telegram.org/bot{token}/{methode}"
TOKEN_MUSTER = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,}$")
JA = ("", "j", "ja", "y", "yes")


def token_aus_text(text: str) -> str:
    """Findet das Token auch, wenn mehr kopiert wurde (z. B. die ganze Zeile von BotFather)."""
    treffer = TOKEN_IM_TEXT.search(text)
    return treffer.group(0) if treffer else text.strip().strip('"').strip("'")


def api(token: str, methode: str, http_timeout: float = 20, **daten) -> dict:
    """Ruft die Telegram-Bot-API auf. Gibt immer ein dict zurück ({"ok": False, …} bei Fehlern)."""
    try:
        r = requests.post(API.format(token=token, methode=methode), json=daten, timeout=http_timeout)
        return r.json()
    except (requests.RequestException, ValueError) as e:
        return {"ok": False, "description": f"keine Verbindung zu Telegram ({type(e).__name__})"}


def token_pruefen(token: str) -> tuple[str | None, str]:
    """Gibt (Benutzername des Bots, Fehlertext) zurück."""
    if not TOKEN_MUSTER.match(token):
        return None, ("Das sieht nicht wie ein Token aus. Es hat die Form 123456789:AAH… "
                      "(Zahlen, Doppelpunkt, dann eine lange Zeichenfolge). Bitte komplett kopieren.")
    antwort = api(token, "getMe")
    if not antwort.get("ok"):
        grund = antwort.get("description", "unbekannter Fehler")
        if "error_code" not in antwort:  # gar keine Antwort von Telegram
            return None, f"{grund[:1].upper()}{grund[1:]}. Ist der PC online? Dann bitte noch einmal einfügen."
        return None, (f"Telegram lehnt das Token ab ({grund}). Bitte noch einmal komplett kopieren: "
                      "bei @BotFather /mybots → dein Bot → API Token.")
    return antwort["result"].get("username") or "dein_bot", ""


def warte_auf_nachricht(token: str, eingabe=input, ausgabe=print, max_sekunden: float = 600,
                        uhr=time.monotonic, pause=time.sleep) -> tuple[int | None, int]:
    """Wartet auf eine private Nachricht an den Bot und lässt sie bestätigen.

    Gibt (chat_id, offset) zurück; chat_id ist None, wenn nichts kam."""
    offset, fehler = 0, 0
    ende = uhr() + max_sekunden
    while uhr() < ende:
        antwort = api(token, "getUpdates", http_timeout=40, offset=offset, timeout=25,
                      allowed_updates=["message"])
        if not antwort.get("ok"):
            if antwort.get("error_code") == 409:
                ausgabe("Telegram meldet einen Konflikt: Läuft live.py schon, oder ist der Bot woanders "
                        "verbunden? Dann live.py beenden (Strg+C) oder bei @BotFather einen neuen Bot anlegen.")
                return None, offset
            fehler += 1
            if fehler >= 5:
                ausgabe(f"Keine Verbindung zu Telegram: {antwort.get('description', 'unbekannter Fehler')}")
                return None, offset
            pause(3)
            continue
        for update in antwort.get("result", []):
            offset = update["update_id"] + 1
            nachricht = update.get("message") or {}
            chat = nachricht.get("chat") or {}
            if chat.get("type") != "private":
                continue  # Gruppen und Kanäle ignorieren
            von = chat.get("first_name") or chat.get("username") or "unbekannt"
            text = (nachricht.get("text") or "")[:40]
            if eingabe(f'Nachricht von "{von}" erhalten ("{text}"). Warst du das? [J/n]: ').strip().lower() in JA:
                return chat["id"], offset
            ausgabe("OK, ich warte weiter. Schick deinem Bot bitte selbst eine Nachricht.")
    return None, offset


def env_wert(pfad: Path, name: str) -> str:
    if not pfad.exists():
        return ""
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        roh = zeile.strip()
        if "=" in roh and not roh.startswith("#"):
            n, w = roh.split("=", 1)
            if n.removeprefix("export ").strip() == name:
                return w.strip().strip('"').strip("'")
    return ""


def env_schreiben(pfad: Path, werte: dict[str, str], vorlage: Path | None = None) -> None:
    """Trägt Werte in .env ein: vorhandene Zeilen werden ersetzt, alles andere bleibt."""
    if pfad.exists():
        zeilen = pfad.read_text(encoding="utf-8").splitlines()
    elif vorlage is not None and vorlage.exists():
        zeilen = vorlage.read_text(encoding="utf-8").splitlines()
    else:
        zeilen = []
    offen = dict(werte)
    neu = []
    for zeile in zeilen:
        roh = zeile.strip()
        name = roh.split("=", 1)[0].removeprefix("export ").strip() if "=" in roh and not roh.startswith("#") else ""
        neu.append(f"{name}={offen.pop(name)}" if name in offen else zeile)
    neu += [f"{n}={w}" for n, w in offen.items()]
    pfad.write_text("\n".join(neu) + "\n", encoding="utf-8")
    try:
        pfad.chmod(0o600)  # nur für dich lesbar (unter Windows ohne Wirkung)
    except OSError:
        pass


def gespeichert(env: Path, name: str) -> str:
    """Wert aus der Umgebung oder aus .env (wie beim Programmstart: Umgebung hat Vorrang)."""
    return os.environ.get(name, "").strip() or env_wert(env, name)


def schon_eingerichtet(env: Path, ausgabe=print) -> bool:
    """True, wenn Token und Chat-ID gespeichert sind und Telegram das Token nicht ablehnt.
    Ohne Internet gilt ein gespeichertes Token als gültig (der Live-Modus versucht es weiter)."""
    token, chat = gespeichert(env, "TELEGRAM_BOT_TOKEN"), gespeichert(env, "TELEGRAM_CHAT_ID")
    if not (token and chat):
        return False
    antwort = api(token, "getMe")
    if antwort.get("ok"):
        ausgabe(f"Telegram ist verbunden (@{antwort['result'].get('username', 'dein_bot')}).")
        return True
    if antwort.get("error_code") in (401, 404):
        ausgabe("Das gespeicherte Telegram-Token gilt nicht mehr (z. B. bei @BotFather neu erzeugt).\n"
                "Bitte einmal neu einrichten.\n")
        return False
    ausgabe("Telegram gerade nicht erreichbar – ich versuche es im Live-Modus weiter.")
    return True


def chat_id_text(chat_id: int, vorname: str, secret_link: str, lauf_link: str) -> str:
    """Antwort des Bots bei der Einrichtung über GitHub (HTML: <code> lässt sich antippen und kopieren)."""
    zeilen = [f"👋 Hallo {html.escape(vorname)}! Fast geschafft." if vorname else "👋 Hallo! Fast geschafft.", "",
              f"Deine Chat-ID: <code>{chat_id}</code> (antippen = kopieren)", "",
              "So trägst du sie bei GitHub ein:",
              f"1. Öffne: {secret_link}" if secret_link else
              "1. Im Repository: Settings → Secrets and variables → Actions → New repository secret",
              "2. Name: <code>TELEGRAM_CHAT_ID</code>",
              f"3. Secret: <code>{chat_id}</code>",
              "4. Auf „Add secret“ tippen.", "",
              (f"Danach den Lauf noch einmal starten: {lauf_link} → „Run workflow“." if lauf_link else
               "Danach bei GitHub unter Actions → Börsen-Signale → Run workflow noch einmal starten."),
              "Dann melde ich mich mit „✅ Verbunden!“."]
    return "\n".join(zeilen)


def chat_ids_melden(token: str, secret_link: str = "", lauf_link: str = "") -> list[int]:
    """Antwortet jedem, der dem Bot privat geschrieben hat, mit seiner Chat-ID (einmal pro Chat)
    und markiert die Nachrichten als gelesen. Gibt die Chat-IDs zurück."""
    antwort = api(token, "getUpdates", http_timeout=30, offset=0, timeout=0, allowed_updates=["message"])
    if not antwort.get("ok"):
        return []
    chats, offset = {}, 0
    for update in antwort.get("result", []):
        offset = max(offset, update["update_id"] + 1)
        chat = (update.get("message") or {}).get("chat") or {}
        if chat.get("type") == "private":
            chats.setdefault(chat["id"], chat.get("first_name") or chat.get("username") or "")
    for chat_id, vorname in chats.items():
        api(token, "sendMessage", chat_id=chat_id, parse_mode="HTML", link_preview_options={"is_disabled": True},
            text=chat_id_text(chat_id, vorname, secret_link, lauf_link))
    if offset:
        api(token, "getUpdates", offset=offset, timeout=0)  # als gelesen markieren
    return list(chats)


def github_pruefen(ausgabe=print, umgebung=None, cfg: dict | None = None) -> int:
    """Für GitHub Actions, z. B. wenn du nur ein Handy hast: prüft, wohin die Meldungen gehen,
    und hilft beim Verbinden.

    Schreibt bereit=true/false nach $GITHUB_OUTPUT; der Live-Durchlauf läuft nur bei true.
    - ntfy-Thema gesetzt (config.yaml oder Secret NTFY_THEMA): bereit. Telegram ist dann
      Zugabe; Probleme damit erscheinen nur als Warnung und halten nichts auf.
    - Weder ntfy noch Telegram: Hinweis im Protokoll, der Lauf bleibt grün.
    - Telegram-Token ungültig oder Chat-ID falsch (ohne ntfy): roter Lauf mit Erklärung.
    - Chat-ID fehlt: Der Bot antwortet jedem, der ihm privat schreibt, mit seiner Chat-ID und dem
      Link zur Secret-Seite. Rückgabe: Exit-Code."""
    umgebung = os.environ if umgebung is None else umgebung
    cfg = lade_config() if cfg is None else cfg
    thema = ntfy_thema(cfg, umgebung)
    stufe = "warning" if thema else "error"  # mit ntfy ist ein Telegram-Fehler kein Beinbruch
    token, chat = telegram_zugang(umgebung)
    repo = umgebung.get("GITHUB_REPOSITORY", "")
    server = umgebung.get("GITHUB_SERVER_URL", "https://github.com")
    secret_link = f"{server}/{repo}/settings/secrets/actions/new" if repo else ""
    lauf_link = f"{server}/{repo}/actions/workflows/signale.yml" if repo else ""
    wo = f": {secret_link}" if secret_link else ""

    def ergebnis(bereit: bool, code: int = 0) -> int:
        if thema:
            bereit, code = True, 0
        if umgebung.get("GITHUB_OUTPUT"):
            with open(umgebung["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                f.write(f"bereit={'true' if bereit else 'false'}\n")
        return code

    if thema:
        ausgabe(f"ntfy: Die Meldungen gehen an das Thema „{thema}“ (App ntfy → + → dieses Thema abonnieren).")
        if not token:
            return ergebnis(True)
    if not token:
        ausgabe("::warning title=Keine Benachrichtigung eingerichtet::In config.yaml unter benachrichtigung ein "
                "ntfy_thema eintragen (README, Abschnitt 6) oder das Secret TELEGRAM_BOT_TOKEN anlegen"
                f"{wo or ' (Settings → Secrets and variables → Actions → New repository secret)'} – "
                "Name: TELEGRAM_BOT_TOKEN, Secret: das Token von @BotFather.")
        return ergebnis(False)
    name, fehler = token_pruefen(token)
    if not name:
        if fehler.startswith("Keine Verbindung"):
            ausgabe("::warning title=Telegram nicht erreichbar::Telegram antwortet gerade nicht. Der Durchlauf "
                    "versucht es trotzdem, meist klappt es beim nächsten Mal wieder.")
            return ergebnis(bool(chat))  # der Live-Durchlauf versucht es selbst noch einmal
        ausgabe(f"::{stufe} title=Telegram-Token ungültig::{fehler} Dann das Secret TELEGRAM_BOT_TOKEN neu "
                f"anlegen{wo} (gleicher Name überschreibt das alte).")
        return ergebnis(False, 1)

    code = 0
    if chat:
        antwort = api(token, "getChat", chat_id=chat)
        if antwort.get("ok"):
            ausgabe(f"Telegram verbunden: @{name}.")
            return ergebnis(True)
        if "error_code" not in antwort:
            ausgabe(f"::warning title=Telegram nicht erreichbar::{antwort.get('description', 'unbekannt')}")
            return ergebnis(True)
        ausgabe(f"::{stufe} title=Chat-ID passt nicht::Telegram kennt den Chat aus TELEGRAM_CHAT_ID nicht "
                f"({antwort.get('description', 'unbekannt')}). Schreib deinem Bot @{name} „Hallo“: Beim nächsten "
                "Lauf schickt er dir die richtige Chat-ID.")
        code = 1
    gemeldet = chat_ids_melden(token, secret_link, lauf_link)
    if gemeldet:
        ausgabe(f"::notice title=Chat-ID per Telegram geschickt::@{name} hat dir deine Chat-ID geschickt. "
                f"Trag sie als Secret TELEGRAM_CHAT_ID ein{wo} und starte den Lauf noch einmal.")
    elif not chat:
        ausgabe(f"::warning title=Chat-ID fehlt::Schreib deinem Bot @{name} in Telegram „Hallo“ und starte den "
                f"Lauf noch einmal{': ' + lauf_link if lauf_link else ''}. Dann schickt er dir deine Chat-ID.")
    return ergebnis(False, code)


def ntfy_eingerichtet(projekt: Path, env: Path) -> str:
    """ntfy-Thema aus config.yaml bzw. NTFY_THEMA (Umgebung oder .env), sonst leer."""
    try:
        cfg = yaml.safe_load((projekt / "config.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        cfg = {}
    return ntfy_thema(cfg, {"NTFY_THEMA": gespeichert(env, "NTFY_THEMA")})


def main(eingabe=input, ausgabe=print, projekt: Path = PROJEKT, nur_wenn_noetig: bool = False,
         **warten) -> int:
    konsole_utf8()
    env = projekt / ".env"
    if nur_wenn_noetig and schon_eingerichtet(env, ausgabe):
        return 0
    if nur_wenn_noetig and (thema := ntfy_eingerichtet(projekt, env)):
        ausgabe(f"Die Meldungen kommen über die App ntfy, Thema „{thema}“ (in der App: + → Thema abonnieren).\n"
                "Telegram ist optional (dann auch mit Befehlen wie /status): python telegram_einrichten.py")
        return 0
    ausgabe("Telegram einrichten (kostenlos)\n")
    ausgabe("Schritt 1: Token einfügen. Du findest es in Telegram im Chat mit @BotFather, in der\n"
            "Nachricht \"Done! Congratulations …\" unter \"Use this token to access the HTTP API\".\n"
            "Antippen bzw. anklicken kopiert es. Am PC kommst du über https://web.telegram.org\n"
            "oder Telegram Desktop an den Chat. Noch kein Bot? Bei @BotFather /newbot senden, einen\n"
            "Namen und einen Benutzernamen vergeben (muss auf 'bot' enden).\n"
            "Einfügen: Strg+V oder Rechtsklick (Mac: Cmd+V), dann Enter.\n")

    vorhanden = env_wert(env, "TELEGRAM_BOT_TOKEN")
    name = None
    for _ in range(3):
        frage = "Token hier einfügen" + (" (Enter = gespeichertes behalten)" if vorhanden else "") + ": "
        token = token_aus_text(eingabe(frage)) or vorhanden
        name, fehler = token_pruefen(token)
        if name:
            break
        ausgabe(fehler)
    if not name:
        ausgabe("Abgebrochen. Das Token findest du bei @BotFather unter /mybots → dein Bot → API Token.")
        return 1
    ausgabe(f"Token ok: dein Bot heißt @{name}\n")

    ausgabe(f"Schritt 2: Öffne in Telegram den Chat mit @{name} (Link: https://t.me/{name}),\n"
            "tippe auf Start oder schreib 'Hallo'. Ich warte bis zu 10 Minuten ...")
    chat_id, offset = warte_auf_nachricht(token, eingabe, ausgabe, **warten)
    if chat_id is None:
        ausgabe("Keine Nachricht angekommen. Starte das Programm einfach noch einmal.")
        return 1

    env_schreiben(env, {"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": str(chat_id)},
                  vorlage=projekt / "deploy" / "env.beispiel")
    api(token, "getUpdates", offset=offset, timeout=0)  # Nachricht als gelesen markieren
    api(token, "setMyCommands", commands=[{"command": c, "description": d} for c, d in BEFEHLE])
    test = api(token, "sendMessage", chat_id=chat_id, text=(
        "✅ Verbunden! Hier bekommst du ab jetzt deine Börsen-Signale, solange das Programm läuft.\n"
        "Tipp: Mit / siehst du alle Befehle, z. B. /bericht für den Tagesbericht."))
    if not test.get("ok"):
        ausgabe(f"Gespeichert, aber die Testnachricht ging nicht raus: {test.get('description', 'unbekannt')}")
        return 1

    ausgabe(f"\nFertig! Du solltest jetzt eine Nachricht von @{name} haben.\n"
            f"Token und Chat-ID ({chat_id}) stehen in der Datei .env. Die bleibt auf diesem\n"
            "Rechner. Gib das Token niemandem weiter.")
    if not nur_wenn_noetig:  # der Starter macht danach selbst weiter
        ausgabe("\nSo geht es weiter:\n"
                "  Doppelklick auf Starten_Windows.bat bzw. Starten_Mac.command, oder:\n"
                "  python live.py --bericht   schickt dir sofort den Tagesbericht\n"
                "  python live.py             Live-Modus, läuft bis Strg+C (Rechner muss an bleiben)\n"
                "Für GitHub statt PC: Token und Chat-ID dort als Secrets eintragen (README, Abschnitt 11 B).")
    return 0


if __name__ == "__main__":
    try:
        if "--github" in sys.argv[1:]:
            sys.exit(github_pruefen())  # liest config.yaml selbst
        sys.exit(main(nur_wenn_noetig="--wenn-noetig" in sys.argv[1:]))
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
        sys.exit(1)
