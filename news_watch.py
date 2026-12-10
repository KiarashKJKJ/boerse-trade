#!/usr/bin/env python3
"""News-Wächter: liest laufend neue Börsennachrichten und schlägt Alarm,
wenn eine Meldung eine Aktie der Watchlist stark bewegen könnte – besonders,
wenn sie dem heutigen Signal widerspricht.

    python news_watch.py           # läuft dauerhaft (Intervall aus config.yaml)
    python news_watch.py --einmal  # ein Durchlauf (für Cron / GitHub Actions)

Tipp: live.py enthält diesen Wächter bereits – zusätzlich mit Einstiegs-/Ausstiegs-Alarmen.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from signal_system import konsole_utf8
from signal_system.claude_news import ClaudeAnalyse
from signal_system.config import lade_config, ordner
from signal_system.newsalarm import pruefe_news
from signal_system.notify import sende


def aktuelle_signale() -> dict[str, str]:
    try:
        daten = json.loads((ordner("ausgabe") / "aktuell.json").read_text(encoding="utf-8"))
        return {s["symbol"]: s["aktion"] for s in daten["signale"]}
    except (FileNotFoundError, json.JSONDecodeError, KeyError):
        return {}


def durchlauf(cfg: dict, claude: ClaudeAnalyse | None, erster: bool) -> int:
    hinweise: list[str] = []
    alarme, _ = pruefe_news(cfg, claude, aktuelle_signale(), modus="voll", hinweise=hinweise, erster=erster)
    zeit = datetime.now(ZoneInfo("Europe/Berlin"))
    for h in hinweise:
        print(f"[{zeit:%H:%M}] {h}")
    if alarme:
        text = f"News-Alarm {zeit:%d.%m. %H:%M}\n\n" + "\n\n".join(alarme.values())
        print(text)
        sende(text, cfg)
    elif not hinweise:
        print(f"[{zeit:%H:%M}] Nichts Auffälliges.")
    return len(alarme)


def main():
    ap = argparse.ArgumentParser(description="Dauerhafte News-Überwachung")
    ap.add_argument("--config", default=None)
    ap.add_argument("--einmal", action="store_true", help="Nur ein Durchlauf")
    args = ap.parse_args()
    konsole_utf8()
    cfg = lade_config(args.config)
    claude = ClaudeAnalyse(cfg)
    if claude.hinweis:
        print(claude.hinweis)
    intervall = cfg["news"]["watch_intervall_minuten"] * 60
    erster = True
    while True:
        try:
            durchlauf(cfg, claude, erster)
        except Exception as e:  # Wächter soll bei Netzproblemen nicht abbrechen
            print(f"Fehler im Durchlauf: {e}")
        erster = False
        if args.einmal:
            break
        time.sleep(intervall)


if __name__ == "__main__":
    main()
