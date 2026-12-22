"""Neue Nachrichten erkennen, bewerten und Alarme formulieren.

Wird vom News-Wächter (news_watch.py) und vom Live-Modus (live.py) genutzt.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from .claude_news import ClaudeAnalyse
from .config import ordner
from .news import Meldung, sammle_nachrichten
from .sentiment import bewerte_titel

MARKT = {"symbol": "_MARKT", "name": "Gesamtmarkt"}


def _gesehen_pfad():
    return ordner("data") / "gesehene_news.json"


def lade_gesehen() -> dict[str, str]:
    try:
        return json.loads(_gesehen_pfad().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def speichere_gesehen(gesehen: dict[str, str]):
    grenze = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    _gesehen_pfad().write_text(json.dumps({k: v for k, v in gesehen.items() if v >= grenze}), encoding="utf-8")


def bewerte_neue(aktie: dict, neue: list[Meldung], claude: ClaudeAnalyse | None) -> dict:
    bew = [bewerte_titel(m.titel) for m in neue]
    staerkste = max(bew, key=lambda b: abs(b.stimmung))
    wortliste = {"stimmung": staerkste.stimmung, "kritisch": any(b.kritisch for b in bew),
                 "ereignis": any(b.ereignis for b in bew), "text": "", "quelle": "Wortliste"}
    # Vorfilter: Claude nur fragen, wenn die Wortliste etwas Auffälliges sieht.
    # Spart Kosten (läuft alle paar Minuten) und Claude filtert Fehlalarme heraus.
    auffaellig = wortliste["kritisch"] or abs(wortliste["stimmung"]) >= 0.3 or wortliste["ereignis"]
    ki = claude.bewerte(aktie, neue, wichtig=True) if (claude and auffaellig) else None
    if ki:
        return {"stimmung": ki["stimmung_wert"] * ki["auswirkung_faktor"], "kritisch": bool(ki["kritisch"]),
                "ereignis": bool(ki["ereignis_risiko"]), "text": ki.get("zusammenfassung", ""), "quelle": "KI"}
    return wortliste


def pruefe_news(cfg: dict, claude: ClaudeAnalyse | None, signale: dict[str, str], modus: str = "voll",
                hinweise: list[str] | None = None, erster: bool = False,
                offen: set[str] | None = None) -> tuple[dict[str, str], dict[str, dict]]:
    """Holt Nachrichten, bewertet nur NEUE Meldungen.

    signale: {symbol: LONG/SHORT} aus dem Tagesbericht oder von offenen Positionen, für den Widerspruchs-Hinweis.
    offen: Symbole mit einer offenen Position.
    erster: Ist noch nichts gemerkt, werden vorhandene Meldungen nur gemerkt (kein Alarm-Schwall).
    Rückgabe: ({symbol: Alarm-Text}, {symbol: Bewertung}) – nur auffällige Meldungen.
    """
    gesehen = lade_gesehen()
    initialisieren = erster and not gesehen
    nachrichten = sammle_nachrichten(cfg, pause_s=0.2, modus=modus, hinweise=hinweise)
    jetzt = datetime.now(timezone.utc)
    aktien = {a["symbol"]: a for a in cfg["watchlist"]}
    aktien["_MARKT"] = MARKT
    alarme: dict[str, str] = {}
    bewertungen: dict[str, dict] = {}

    for sym, meldungen in nachrichten.items():
        neue = [m for m in meldungen if m.id not in gesehen and m.alter_stunden(jetzt) <= 12]
        for m in meldungen:
            gesehen.setdefault(m.id, jetzt.isoformat())
        if not neue or initialisieren or sym not in aktien:
            continue
        b = bewerte_neue(aktien[sym], neue, claude)
        if not (b["kritisch"] or abs(b["stimmung"]) >= cfg["news"]["alarm_schwelle"]):
            continue
        # die Schlagzeile zuerst, die den Alarm ausgelöst hat
        neue = sorted(neue, key=lambda m: -abs(bewerte_titel(m.titel).stimmung))
        b["schlagzeilen"] = [m.titel for m in neue[:3]]
        b["zeit"] = jetzt.isoformat()
        bewertungen[sym] = b
        richtung = "positiv 📈" if b["stimmung"] > 0 else "negativ 📉"
        zeilen = [f"{'🚨' if b['kritisch'] else '📰'} {aktien[sym]['name']}: Nachrichtenlage {richtung} "
                  f"({b['stimmung']:+.2f}, {b['quelle']})".replace(".", ",", 1)]
        if b["text"]:
            zeilen.append(b["text"])
        zeilen += [f"• {m.titel} ({m.quelle})" for m in neue[:3]]
        signal = signale.get(sym)
        if (signal == "LONG" and (b["stimmung"] < 0 or b["kritisch"])) or (signal == "SHORT" and b["stimmung"] > 0):
            zeilen.append(f"⚠️ Widerspricht deinem {signal}: Position prüfen, Stop ggf. enger ziehen." if sym in (offen or ())
                          else f"⚠️ Widerspricht dem {signal}-Signal aus dem Tagesbericht.")
        elif signal:
            zeilen.append(f"Aktuelles Signal: {signal}")
        alarme[sym] = "\n".join(zeilen)

    speichere_gesehen(gesehen)
    if claude:
        claude.speichern()
    if initialisieren and hinweise is not None:
        hinweise.append(f"Erster Start: {len(gesehen)} vorhandene Meldungen gemerkt, ab jetzt nur neue.")
    return alarme, bewertungen
