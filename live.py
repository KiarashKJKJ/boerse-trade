#!/usr/bin/env python3
"""Live-Modus: beobachtet Kurse, Nachrichten und Termine und meldet sich per Push-Nachricht
(App ntfy) und/oder Telegram – „🟢 JETZT LONG KAUFEN …“, „🔴 JETZT LONG VERKAUFEN …“,
„⏰ In 30 Min: US-Inflationsdaten“ usw. Erstellt morgens automatisch den Tagesbericht, abends
die Bilanz, und beantwortet Befehle aus Telegram (/status, /signale, /analyse NVDA, /pause …).

    python live.py             # Dauerbetrieb (PC, Raspberry Pi, kleiner Server)
    python live.py --einmal    # ein Durchlauf (für GitHub Actions oder Cron)
    python live.py --bericht   # Tagesbericht sofort erstellen
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from signal_system import konsole_utf8
from signal_system.config import kostenlos, lade_config
from signal_system.live_engine import LiveEngine
from signal_system.notify import empfaenger, kanaele, telegram_aktiv
from signal_system.quellen import finnhub_aktiv, x_aktiv
from signal_system.telegram_bot import verarbeite


def status_zeile(cfg: dict, engine: LiveEngine) -> str:
    teile = [
        "Kostenlos-Modus" if kostenlos(cfg) else "Kostenlos-Modus AUS (API/X können Geld kosten)",
        ("Meldungen per " + " und ".join(kanaele(cfg)) if kanaele(cfg) else
         "Meldungen AUS (kein ntfy-Thema in config.yaml, kein Telegram)"),
        f"KI {engine.ki.kurzstatus()}",
        f"Finnhub {'an' if finnhub_aktiv(cfg) else 'aus'}",
        f"X {'an' if x_aktiv(cfg) else 'aus'}",
        f"Papierdepot: {len(engine.depot.offene())} offen",
    ]
    return " · ".join(teile)


def begruessen(cfg: dict, engine: LiveEngine) -> None:
    """Erster einzelner Durchlauf (GitHub, Cron) mit einem neuen Empfänger (ntfy-Thema oder
    Telegram-Chat): kurze Bestätigung, damit man sieht, dass es klappt. Der Dauerbetrieb meldet
    sich ohnehin bei jedem Start."""
    wer = empfaenger(cfg)
    if not wer or engine.zustand.get("begruesst") == wer:
        return
    befehle = telegram_aktiv(cfg)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        zeilen = ["✅ Verbunden!",
                  "Ich laufe jetzt auf GitHub: Mo–Fr etwa alle 3 Minuten von 6:30 bis 22 Uhr.",
                  "• Werktags morgens: der Tagesbericht – welche Aktien LONG oder SHORT, mit Hebel, Einsatz, "
                  "Stop und Ziel.",
                  "• Tagsüber: „🟢 JETZT LONG KAUFEN“ bzw. „🔴 JETZT SHORT KAUFEN“, sobald ein Einstieg passt, dazu Ausstiege, "
                  "wichtige News und Termine.",
                  "• Abends: die Bilanz des Papierdepots."]
        if befehle:
            zeilen.append("Befehle wie /status oder /bericht beantworte ich beim nächsten Durchlauf, also mit bis "
                          "zu 30 Minuten Verzögerung. /hilfe zeigt alle Befehle.")
    else:
        zeilen = ["✅ Verbunden!", "Ich melde mich bei Einstiegen, Ausstiegen, wichtigen News und Terminen."
                  + (" /hilfe zeigt alle Befehle." if befehle else "")]
    zeilen.append("⚠️ Keine Anlageberatung. Knock-outs können komplett wertlos werden.")
    engine.senden("\n".join(zeilen))
    engine.zustand["begruesst"] = wer


def handelszeit(jetzt: datetime) -> bool:
    """Mo–Fr 6:30–22:20 Uhr deutscher Zeit: Bericht, Xetra, US-Börsen, Abendbilanz."""
    return jetzt.weekday() < 5 and (6, 30) <= (jetzt.hour, jetzt.minute) < (22, 20)


def dauerlauf(cfg: dict, engine: LiveEngine, dauer_minuten: float, intervall: float,
              uhr=lambda: datetime.now(ZoneInfo("Europe/Berlin")), schlafen=time.sleep, sofort: bool = False) -> int:
    """Für GitHub: prüft alle `intervall` Sekunden, solange Handelszeit ist, höchstens `dauer_minuten`.
    Danach weiter=true, wenn der nächste Lauf direkt anschließen soll (noch Handelszeit).
    sofort=True: nach dem ersten Durchlauf „📍 Stand jetzt“ und die neuesten Nachrichten schicken."""
    begruessen(cfg, engine)
    ueberblick = getattr(engine, "ueberblick_senden", lambda: None)
    if sofort and not handelszeit(uhr()):
        ueberblick()
        sofort = False
    ende = time.monotonic() + dauer_minuten * 60
    while handelszeit(uhr()) and time.monotonic() + intervall < ende:
        verarbeite(engine, warten_s=0)
        engine.tick()
        if sofort:
            ueberblick()
            sofort = False
        if getattr(engine, "fokus_aktiv", lambda: False)():
            schlafen(60)  # Fokus: jede Minute prüfen
            continue
        # Offene Tages-Trades mit hohem Hebel: zwischen den Durchläufen jede Minute die Ausstiege prüfen
        geschlafen = 0
        while geschlafen + 60 < intervall and (getattr(engine, "tages_trades_offen", lambda: False)()
                                               or getattr(engine, "startphase", lambda: False)()):
            schlafen(60)
            geschlafen += 60
            engine.schnellcheck()
        schlafen(intervall - geschlafen)
    if handelszeit(uhr()):
        verarbeite(engine, warten_s=0)
        engine.tick()
    engine.speichern()
    weiter = handelszeit(uhr())
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"weiter={'true' if weiter else 'false'}\n")
    print(f"Dauerlauf beendet ({uhr():%H:%M}). " + ("Nächster Lauf schließt an." if weiter else "Feierabend."))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Live-Modus mit Push-Meldungen (ntfy/Telegram)")
    ap.add_argument("--config", default=None)
    ap.add_argument("--einmal", action="store_true", help="Nur ein Durchlauf (GitHub Actions / Cron)")
    ap.add_argument("--bericht", action="store_true", help="Tagesbericht sofort erstellen und beenden")
    ap.add_argument("--dauer-minuten", type=float, default=0,
                    help="Dauerlauf mit Zeitlimit (GitHub): während der Handelszeit laufen, nach so vielen "
                         "Minuten speichern und beenden. Schreibt weiter=true/false nach $GITHUB_OUTPUT.")
    ap.add_argument("--fokus", default="", help="Nur diese Werte melden, z. B. META,DIS (eigene Positionen)")
    ap.add_argument("--fokus-minuten", type=float, default=120)
    ap.add_argument("--fokus-richtung", default="LONG", choices=["LONG", "SHORT", "long", "short"])
    ap.add_argument("--jetzt", action="store_true",
                    help="Sofort „📍 Stand jetzt“ (Kaufsignale, Kandidaten, Markt) und die neuesten Nachrichten schicken")
    args = ap.parse_args(argv)

    konsole_utf8()
    cfg = lade_config(args.config)
    engine = LiveEngine(cfg)
    print(status_zeile(cfg, engine))
    if engine.ki.hinweis:
        print(engine.ki.hinweis)

    if args.bericht:
        begruessen(cfg, engine)
        engine.erstelle_tagesbericht()
        engine.speichern()
        return 0
    if args.einmal:
        begruessen(cfg, engine)
        verarbeite(engine, warten_s=0)
        engine.tick()
        verarbeite(engine, warten_s=0)
        return 0

    if args.fokus.strip().lower() in ("aus", "off", "ende", "-"):
        if engine.zustand.get("fokus"):
            engine.zustand["fokus"] = {}
            engine.senden("🎯 Fokus beendet – ab jetzt wieder alle Signale.")
        engine.speichern()
    elif args.fokus.strip():
        engine.setze_fokus(args.fokus.split(","), args.fokus_minuten, richtung=args.fokus_richtung)
        engine.speichern()
    intervall = max(1, int(cfg["live"]["intervall_minuten"])) * 60
    if args.dauer_minuten:
        return dauerlauf(cfg, engine, args.dauer_minuten, intervall, sofort=args.jetzt)
    if args.jetzt:
        engine.ueberblick_senden()
    engine.senden(f"🤖 Live-Modus gestartet ({datetime.now(ZoneInfo('Europe/Berlin')):%d.%m. %H:%M})\n"
                  "Ich melde mich bei Einstiegen, Ausstiegen, wichtigen News und Terminen."
                  + (" /hilfe zeigt die Befehle." if telegram_aktiv(cfg) else "")
                  + (" Kostenlos-Modus: an." if kostenlos(cfg) else "") + f" KI: {engine.ki.kurzstatus()}.")
    try:
        while True:
            engine.tick()
            ende = time.monotonic() + intervall
            while (rest := ende - time.monotonic()) > 1:
                if telegram_aktiv(cfg):
                    # Long-Polling: Befehle werden sofort beantwortet, während wir auf den nächsten Durchlauf warten
                    if verarbeite(engine, warten_s=int(min(50, rest))) < 0:
                        time.sleep(min(30, rest))  # Telegram gerade nicht erreichbar
                else:
                    time.sleep(rest)
    except KeyboardInterrupt:
        engine.speichern()
        print("\nLive-Modus beendet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
