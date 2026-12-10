"""Telegram-Bot: Befehle aus dem Chat entgegennehmen und beantworten.

Sicherheit: Es werden NUR Nachrichten aus deinem eigenen Chat (TELEGRAM_CHAT_ID)
beachtet. Schreibt jemand anderes deinem Bot, passiert nichts.
"""
from __future__ import annotations

import os

from .notify import telegram_aktiv, telegram_api

BEFEHLE = [
    ("signale", "Heutige Signale"),
    ("status", "Offene Positionen, Beobachtung, Pause"),
    ("bilanz", "Bilanz des Papierdepots"),
    ("termine", "Quartalszahlen und Wirtschaftsdaten (7 Tage)"),
    ("aktie", "Alles zu einer Aktie, z. B. /aktie SAP"),
    ("analyse", "KI-Recherche jetzt, z. B. /analyse NVDA"),
    ("risiko", "Risiko-Überblick"),
    ("bericht", "Tagesbericht neu erstellen"),
    ("pause", "Keine Einstiegs- und News-Meldungen"),
    ("weiter", "Wieder alles melden"),
    ("hilfe", "Alle Befehle"),
]


def befehle_registrieren() -> bool:
    """Zeigt die Befehle im Telegram-Menü (Schrägstrich-Taste) an."""
    antwort = telegram_api("setMyCommands", json={"commands": [{"command": c, "description": d} for c, d in BEFEHLE]})
    return antwort is not None


def hole_befehle(offset: int, warten_s: int = 0) -> tuple[list[tuple[str, str]], int, bool]:
    """Holt neue Nachrichten (Long-Polling bis warten_s Sekunden).

    Rückgabe: ([(befehl, argument)], neuer_offset, ok)."""
    antwort = telegram_api("getUpdates", timeout=warten_s + 15,
                           json={"offset": offset, "timeout": warten_s, "allowed_updates": ["message"]})
    if antwort is None:
        return [], offset, False
    eigener_chat = str(os.environ.get("TELEGRAM_CHAT_ID", ""))
    befehle = []
    for update in antwort.get("result", []):
        offset = max(offset, int(update["update_id"]) + 1)
        nachricht = update.get("message") or {}
        if str((nachricht.get("chat") or {}).get("id")) != eigener_chat:
            continue  # fremde Chats ignorieren
        text = (nachricht.get("text") or "").strip()
        if not text.startswith("/"):
            continue
        kopf, _, rest = text[1:].partition(" ")
        befehle.append((kopf.split("@")[0].lower(), rest.strip()))
    return befehle, offset, True


def verarbeite(engine, warten_s: int = 0) -> int:
    """Beantwortet neue Befehle. Rückgabe: Anzahl Befehle, -1 bei Verbindungsfehler."""
    if not telegram_aktiv(engine.cfg):
        return 0
    if not engine.zustand.get("befehle_gesetzt"):
        engine.zustand["befehle_gesetzt"] = befehle_registrieren()
    befehle, offset, ok = hole_befehle(int(engine.zustand.get("telegram_offset", 0)), warten_s)
    if not ok:
        return -1
    engine.zustand["telegram_offset"] = offset
    for name, arg in befehle:
        try:
            antwort = engine.befehl(name, arg)
        except Exception as e:  # ein kaputter Befehl darf den Bot nicht stoppen
            antwort = f"⚠️ Fehler bei /{name}: {type(e).__name__}: {str(e)[:150]}"
        engine.senden(antwort)
    engine.speichern()
    return len(befehle)
