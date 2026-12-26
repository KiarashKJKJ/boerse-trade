#!/usr/bin/env python3
"""Live-Modus: beobachtet Kurse, Nachrichten und Termine und meldet sich per Push-Nachricht
(eigene App, ntfy und/oder Telegram) – „🟢 JETZT LONG KAUFEN …“, „🔴 JETZT LONG VERKAUFEN …“,
„⚡ Nvidia −1,2 % in 4 Minuten“ usw. Erstellt morgens automatisch den Tagesbericht, abends
die Bilanz, und beantwortet Fragen aus der App und Befehle aus Telegram.

    python live.py             # Dauerbetrieb (PC, Raspberry Pi, kleiner Server)
    python live.py --einmal    # ein Durchlauf (für Cron)
    python live.py --bericht   # Tagesbericht sofort erstellen
    python live.py --vorschau  # Sonntags-Vorschau: wartet bis 18 Uhr und schickt sie einmal je Woche
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from signal_system import konsole_utf8
from signal_system.config import kostenlos, lade_config
from signal_system.live_engine import LiveEngine
from signal_system import notify
from signal_system.notify import app_adresse, app_relays, empfaenger, kanaele, ntfy_server, ntfy_thema, telegram_aktiv
from signal_system.quellen import finnhub_aktiv, x_aktiv
from signal_system.telegram_bot import verarbeite

BERLIN = ZoneInfo("Europe/Berlin")
LAENGSTENS = timedelta(hours=5)  # GitHub beendet jeden Lauf nach spätestens 6 Stunden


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
                  "Ich laufe jetzt auf GitHub: Mo–Fr von 6:30 bis 22 Uhr, Kurse und Nachrichten im Sekundentakt. "
                  "Nachts und am Wochenende melde ich mich nur, wenn etwas ganz Großes passiert.",
                  "• Werktags morgens: der Tagesbericht – welche Aktien LONG oder SHORT, mit Hebel, Einsatz, "
                  "Stop und Ziel.",
                  "• Tagsüber: „🟢 JETZT LONG KAUFEN“ bzw. „🔴 JETZT SHORT KAUFEN“, sobald ein Einstieg passt, dazu Ausstiege, "
                  "Kurssprünge, wichtige News und Termine – mit Kerzen-Chart.",
                  "• Abends: die Bilanz des Papierdepots."]
        if befehle:
            zeilen.append("Befehle wie /status oder /bericht beantworte ich beim nächsten Durchlauf. "
                          "/hilfe zeigt alle Befehle.")
    else:
        zeilen = ["✅ Verbunden!", "Ich melde mich bei Einstiegen, Ausstiegen, wichtigen News und Terminen."
                  + (" /hilfe zeigt alle Befehle." if befehle else "")]
    zeilen.append("⚠️ Keine Anlageberatung. Knock-outs können komplett wertlos werden.")
    engine.senden("\n".join(zeilen))
    engine.zustand["begruesst"] = wer


def handelszeit(jetzt: datetime) -> bool:
    """Mo–Fr 6:30–22:20 Uhr deutscher Zeit: Bericht, Xetra, US-Börsen, Abendbilanz."""
    return jetzt.weekday() < 5 and (6, 30) <= (jetzt.hour, jetzt.minute) < (22, 20)


def im_dienst(jetzt: datetime, engine) -> bool:
    """Handelszeit. An Abenden mit Quartalszahlen läuft das System bis kurz vor Mitternacht weiter (signal_system/zahlenabend.py)."""
    return handelszeit(jetzt) or bool(getattr(engine, "nachtschicht", lambda _: False)(jetzt))


def zu_frueh(jetzt: datetime) -> float:
    """Sekunden bis zum Beginn um 6:30 Uhr, wenn er nah ist (höchstens drei Stunden), sonst 0."""
    rest = (jetzt.replace(hour=6, minute=30, second=0, microsecond=0) - jetzt).total_seconds()
    return rest if jetzt.weekday() < 5 and 0 < rest <= 10800 else 0


def uebergabe_moeglich(jetzt: datetime, engine=None) -> bool:
    """Beim Wechsel zum nächsten Lauf ist knapp eine Minute Pause – nie rund um den US-Start und nicht, wenn gleich Quartalszahlen kommen."""
    return not (14, 20) <= (jetzt.hour, jetzt.minute) < (17, 45) and not getattr(engine, "zahlen_fenster", lambda _: False)(jetzt)


def nur_wache(jetzt: datetime, engine=None) -> bool:
    """Nachts und am Wochenende läuft nichts durch: Da sieht jeder Lauf nur einmal nach, ob etwas ganz Großes passiert ist."""
    return not im_dienst(jetzt, engine) and not zu_frueh(jetzt)


def wachen(cfg: dict, engine: LiveEngine, rest=lambda: 0.0, uhr=lambda: datetime.now(BERLIN), schlafen=time.sleep) -> None:
    """Die Wache (signal_system/wache.py) sieht einmal nach. Wartet der Lauf sowieso auf etwas, sagt rest(), wie viele Sekunden noch Zeit sind:
    Solange sieht sie alle zehn Minuten nach. Geht dabei etwas schief, steht es nur im Protokoll und hält nichts anderes auf."""
    from signal_system.wache import Wache
    wache = None
    while True:
        naechste = uhr() + timedelta(minutes=10)
        try:
            _app_starten(cfg, engine)
            wache = wache or Wache(cfg, engine)
            wache.runde(uhr, schlafen)
        except Exception as e:
            engine.log(f"Wache: {type(e).__name__}: {e}")
        engine.speichern()
        while (noch := rest()) > 0 and uhr() < naechste:
            schlafen(max(1.0, min(noch, 60, (naechste - uhr()).total_seconds())))
        if noch <= 0:
            return


def _app_starten(cfg: dict, engine: LiveEngine) -> None:
    if engine.app is None and (code := ntfy_thema(cfg)) and (adresse := app_adresse(cfg)):
        from signal_system.app_kanal import AppKanal
        engine.app = AppKanal(code, adresse, ntfy_server(cfg), app_relays(cfg), log=engine.log, weckruf=engine.weckruf)
        engine.app.starten()


def live_dienste(cfg: dict, engine: LiveEngine) -> None:
    """Startet, was im Hintergrund mitläuft: Live-Kurse, Nachrichten-Ticker und die Verbindung zur eigenen App."""
    from signal_system import eilnews
    from signal_system.kurse import Kursspeicher, live_symbole
    from signal_system.sofort import speicher_aktivieren

    speicher = Kursspeicher(live_symbole(cfg), log=engine.log)
    speicher.starten(float(cfg["live"].get("kurse_sekunden", 20)))
    speicher_aktivieren(engine, speicher)

    ticker = eilnews.NewsTicker(eilnews.quellen_aus_config(cfg), log=engine.log,
                                max_alter_minuten=float(cfg["news"].get("eil_max_alter_minuten", 45)))
    ticker.merke_gesehen(engine.zustand.get("news_gesehen") or [])
    ticker.starten()
    engine.ticker = ticker

    if (code := ntfy_thema(cfg)) and (cfg.get("benachrichtigung") or {}).get("knoepfe", True):
        from signal_system.knoepfe import Mitleser
        from signal_system.notify import _ntfy_kopf
        engine.mitleser = Mitleser(ntfy_server(cfg), code, log=engine.log, stand=engine.zustand.get("knoepfe"), kopf=_ntfy_kopf,
                                   weckruf=engine.weckruf)
        engine.mitleser.starten()

    _app_starten(cfg, engine)


def dienste_beenden(engine: LiveEngine) -> None:
    versand = getattr(engine, "versand_abwarten", None)
    if versand:
        versand()
    if mitleser := getattr(engine, "mitleser", None):
        mitleser.beenden()
    if ticker := getattr(engine, "ticker", None):
        ticker.beenden()
    if speicher := getattr(engine, "speicher", None):
        speicher.beenden()
    if app := getattr(engine, "app", None):
        app.beenden()


def dauerlauf(cfg: dict, engine: LiveEngine, dauer_minuten: float, intervall: float,
              uhr=lambda: datetime.now(BERLIN), schlafen=None, sofort: bool = False, takt: float = 4) -> int:
    """Für GitHub: läuft während der Handelszeit (und an Zahlen-Abenden), höchstens `dauer_minuten` (rund um den US-Start länger).
    Alle `takt` Sekunden und nach jedem Tipp auf einen Knopf, was eilt (puls), alle `intervall` Sekunden der ganze Durchlauf (tick).
    Danach weiter=true, wenn der nächste Lauf direkt anschließen soll (noch Handelszeit).
    sofort=True: nach dem ersten Durchlauf „📍 Stand jetzt“ und die neuesten Nachrichten schicken."""
    schlafen = schlafen or engine.warten
    begruessen(cfg, engine)
    if sofort and not im_dienst(uhr(), engine):
        engine.ueberblick_senden()
        sofort = False
    while rest := zu_frueh(uhr()):  # GitHub startet nach Zeitplan mal früher, mal später: lieber warten als verpassen
        schlafen(min(rest, 60))
    beginn = naechster = uhr()
    gelaufen = None
    while im_dienst(jetzt := uhr(), engine):
        gelaufen = jetzt - beginn
        if gelaufen >= timedelta(minutes=dauer_minuten) and (uebergabe_moeglich(jetzt, engine) or gelaufen >= LAENGSTENS):
            break
        if notify.KONTINGENT.von_anderen_verbraucht and gelaufen >= timedelta(minutes=5):
            print("ntfy nimmt von dieser Adresse heute nichts mehr an, andere Projekte auf GitHub haben das Limit verbraucht. Der nächste Lauf übernimmt gleich.")
            break
        if jetzt >= naechster:
            naechster = jetzt + timedelta(seconds=intervall)
            verarbeite(engine, warten_s=0)
            engine.tick()
            if sofort:
                engine.ueberblick_senden()
                sofort = False
        else:
            engine.puls()
        gebraucht = (uhr() - jetzt).total_seconds()
        schlafen(max(0.5, min(takt, (naechster - jetzt).total_seconds()) - gebraucht))
    weiter = im_dienst(uhr(), engine)
    if gelaufen and not weiter:
        engine.zustand.setdefault("wache", {})["ab"] = uhr().astimezone(timezone.utc).isoformat(timespec="seconds")  # was jetzt schon bekannt ist, meldet sie nicht mehr
        if feierabend := getattr(engine, "feierabend", None):
            feierabend(uhr())
    dienste_beenden(engine)
    engine.speichern()
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"weiter={'true' if weiter else 'false'}\n")
    limit = notify.KONTINGENT
    print(f"ntfy: {limit.summe} von 250 Nachrichten am Tag gebraucht, davon {limit.app} für die eigene App")
    print(f"Dauerlauf beendet ({uhr():%H:%M}). " + ("Nächster Lauf schließt an." if weiter else "Feierabend."))
    return 0


def vorschau(cfg: dict, engine: LiveEngine, uhr=lambda: datetime.now(BERLIN), schlafen=time.sleep) -> int:
    """Die Sonntags-Vorschau, einmal je Woche. GitHub startet den Lauf am Sonntag mehrmals und nie pünktlich: Der erste wartet bis zur
    eingestellten Uhrzeit, die späteren sehen, dass alles erledigt ist. Von Hand gestartet (an einem anderen Tag oder schon am Morgen) geht sie sofort raus."""
    from signal_system.vorschau import erstellen, naechster_montag
    beginn = uhr()
    woche = naechster_montag(beginn.date()).isoformat()
    if engine.zustand.get("vorschau") == woche:
        print("Die Vorschau auf diese Woche ist schon raus.")
        return 0
    if not (8, 0) <= (beginn.hour, beginn.minute) <= (22, 30):  # mitten in der Nacht klingelt nichts: Am Montagmorgen kommt der Bericht
        print("Für die Vorschau ist es zu spät.")
        return 0
    stunde, minute = map(int, str(cfg["live"].get("vorschau_uhrzeit", "18:00")).split(":"))
    ziel = beginn.replace(hour=stunde, minute=minute, second=0, microsecond=0)
    if beginn.weekday() != 6 or ziel - beginn > timedelta(hours=4):
        ziel = beginn
    def rest() -> float:
        return (ziel - uhr()).total_seconds() - 180  # drei Minuten zum Nachsehen, was es Neues gibt
    if rest() > 0:
        wachen(cfg, engine, rest, uhr, schlafen)
    n, termine = erstellen(cfg, uhr(), (engine.bericht() or {}).get("signale"), engine.log)
    _app_starten(cfg, engine)
    schlafen(max(15.0, (ziel - uhr()).total_seconds()))  # solange kommen die Anmeldungen der Handys an, die sich seit Freitag gemeldet haben
    if engine.app is not None:
        engine.app.fragen()
        engine.app.kalender(termine)
    engine.senden(n.text, art=n.art, liste=n.liste, daten=n.daten)
    engine.zustand["vorschau"] = woche
    dienste_beenden(engine)
    engine.speichern()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Live-Modus mit Push-Meldungen (eigene App/ntfy/Telegram)")
    ap.add_argument("--config", default=None)
    ap.add_argument("--einmal", action="store_true", help="Nur ein Durchlauf (Cron)")
    ap.add_argument("--bericht", action="store_true", help="Tagesbericht sofort erstellen und beenden")
    ap.add_argument("--vorschau", action="store_true", help="Sonntags-Vorschau: bis zur eingestellten Uhrzeit warten, einmal je Woche schicken")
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

    if args.vorschau:
        return vorschau(cfg, engine)
    if args.bericht:
        begruessen(cfg, engine)
        engine.erstelle_tagesbericht()
        engine.versand_abwarten()
        engine.speichern()
        return 0
    if args.einmal:
        begruessen(cfg, engine)
        verarbeite(engine, warten_s=0)
        engine.tick()
        verarbeite(engine, warten_s=0)
        engine.versand_abwarten()
        return 0

    if args.fokus.strip().lower() in ("aus", "off", "ende", "-"):
        if engine.zustand.get("fokus"):
            engine.zustand["fokus"] = {}
            engine.senden("🎯 Fokus beendet – ab jetzt wieder alle Signale.")
        engine.speichern()
    elif args.fokus.strip():
        engine.setze_fokus(args.fokus.split(","), args.fokus_minuten, richtung=args.fokus_richtung)
        engine.speichern()
    intervall = max(0.5, float(cfg["live"]["intervall_minuten"])) * 60
    takt = max(1.0, float(cfg["live"].get("takt_sekunden", 4)))
    if args.dauer_minuten:
        if nur_wache(datetime.now(BERLIN), engine) and not args.jetzt and not args.fokus.strip():
            wachen(cfg, engine)
            dienste_beenden(engine)
            return 0
        if (rest := lambda: zu_frueh(datetime.now(BERLIN)) - 900)() > 0:  # Kurse und Nachrichten erst eine Viertelstunde vorher abfragen
            wachen(cfg, engine, rest)
    live_dienste(cfg, engine)
    if args.dauer_minuten:
        return dauerlauf(cfg, engine, args.dauer_minuten, intervall, sofort=args.jetzt, takt=takt)
    if args.jetzt:
        engine.ueberblick_senden()
    engine.senden(f"🤖 Live-Modus gestartet ({datetime.now(BERLIN):%d.%m. %H:%M})\n"
                  "Ich melde mich bei Einstiegen, Ausstiegen, wichtigen News und Terminen."
                  + (" /hilfe zeigt die Befehle." if telegram_aktiv(cfg) else "")
                  + (" Kostenlos-Modus: an." if kostenlos(cfg) else "") + f" KI: {engine.ki.kurzstatus()}.")
    try:
        while True:
            verarbeite(engine, warten_s=0)
            engine.tick()
            ende = time.monotonic() + intervall
            while time.monotonic() < ende:
                engine.warten(takt)
                engine.puls()
    except KeyboardInterrupt:
        dienste_beenden(engine)
        engine.speichern()
        print("\nLive-Modus beendet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
