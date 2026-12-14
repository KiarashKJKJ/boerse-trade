"""Tageslauf: Kurse, Nachrichten, Termine und KI-Recherche -> Signale, Bericht, Telegram.

Wird von run_daily.py (Kommandozeile) und vom Live-Modus (automatisch am Morgen) genutzt.

Ablauf:
  1. Marktumfeld (DAX, S&P 500, VIX inkl. 5-Tage-Änderung)
  2. Termine (Quartalszahlen der Watchlist, wichtige Wirtschaftsdaten)
  3. Nachrichten (RSS, Finnhub, X) – bewertet per Wortliste oder Claude
  4. Jede Aktie: Score, Filter, Hebel/Einsatz, Risiko 1–10
  5. KI-Recherche mit Websuche für die stärksten Trades (zweite Meinung, darf stoppen)
  6. Positionslimit und Klumpenrisiko (ähnlich laufende Trades: halber Einsatz)
  7. Bericht (HTML/Markdown/JSON) und Telegram-Nachricht
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .claude_news import ClaudeAnalyse
from .config import ordner, regionen
from .data import KeineDaten, lade_kurse
from .indicators import berechne_alle
from .kalender import Kalender, Termin
from .ki import KI
from .news import sammle_nachrichten
from .notify import benachrichtigung_aktiv, sende, sende_datei
from .report import speichere, telegram_text, zahl
from .risikomodell import klumpenrisiko
from .risk import skaliere_position
from .strategy import Signal, bewerte_aktie, markt_scores, news_zusammenfassen
from .tiefenanalyse import marktbriefing, tiefenanalyse

BERLIN = ZoneInfo("Europe/Berlin")
INDEX_NAMEN = {"^GDAXI": "DAX", "^GSPC": "S&P 500", "^NDX": "Nasdaq 100", "^STOXX50E": "Euro Stoxx 50"}


@dataclass
class Tagesergebnis:
    zeit: datetime
    signale: list[Signal]
    markt_info: list[str]
    hinweise: list[str]
    termine: list[Termin] = field(default_factory=list)
    briefing: dict | None = None
    pfade: dict = field(default_factory=dict)
    telegram: str = ""


# ---------------------------------------------------------------- Bausteine
def marktlage(cfg: dict, hinweise: list[str]) -> dict:
    """VIX (Stand und Änderung über 5 Tage), Markt-Score je Region und eine Kurzbeschreibung."""
    vix_serie, vix_wert, vix_aenderung = None, None, None
    try:
        vix_serie = lade_kurse(cfg["markt"]["vix"])["close"]
        vix_wert = float(vix_serie.iloc[-1])
        if len(vix_serie) > 5:
            vix_aenderung = float(vix_serie.iloc[-1] / vix_serie.iloc[-6] - 1)
    except KeineDaten as e:
        hinweise.append(f"VIX nicht abrufbar ({e}).")
    scores, info = {}, []
    aktiv = regionen(cfg)
    for region, symbol in cfg["markt"]["indizes"].items():
        if region not in aktiv:
            continue
        try:
            ind = berechne_alle(lade_kurse(symbol))
        except KeineDaten as e:
            hinweise.append(f"Index {symbol} nicht abrufbar ({e}) – Marktfilter für {region} neutral.")
            scores[region] = 0.0
            continue
        wert = float(markt_scores(ind, vix_serie, cfg).iloc[-1])
        scores[region] = 0.0 if np.isnan(wert) else wert
        letzte = ind.iloc[-1]
        if not np.isnan(letzte["sma200"]):
            lage = "über" if letzte["close"] > letzte["sma200"] else "unter"
            info.append(f"{INDEX_NAMEN.get(symbol, symbol)} {lage} 200-Tage-Linie")
    if vix_wert is not None:
        stimmung = ("Panik" if vix_wert >= cfg["signal"]["vix_angst"]
                    else "ruhig" if vix_wert < cfg["signal"]["vix_ruhig"] else "nervös")
        info.append(f"VIX {zahl(vix_wert, 1)} ({stimmung})")
    return {"scores": scores, "vix": vix_wert, "vix_aenderung": vix_aenderung, "info": info}


def lade_kalender(cfg: dict, jetzt: datetime, hinweise: list[str]) -> Kalender:
    try:
        return Kalender.lade(cfg, jetzt=jetzt)
    except Exception as e:  # Termine sind wichtig, aber kein Grund für einen Abbruch
        hinweise.append(f"Terminkalender nicht abrufbar ({type(e).__name__}) – Quartalszahlen ungeprüft!")
        return Kalender([], jetzt.isoformat())


def naechster_handelstag(tag) -> "datetime.date":
    return pd.Timestamp(np.busday_offset(np.datetime64(tag), 1, roll="forward")).date()


def termine_text(kal: Kalender, symbol: str, heute) -> str:
    teile = []
    t = kal.naechste_zahlen(symbol)
    if t:
        teile.append(t.kurz())
    teile += [m.kurz() for m in kal.makro(heute, heute + timedelta(days=7))][:5]
    return "; ".join(teile)


def lade_historie() -> dict:
    """Backtest-Kennzahlen je Aktie (von run_backtest.py geschrieben)."""
    try:
        return json.loads((ordner("data") / "backtest_stats.json").read_text(encoding="utf-8")).get("aktien", {})
    except (FileNotFoundError, json.JSONDecodeError, AttributeError):
        return {}


def ki_einfluss(sig: Signal, analyse: dict, cfg: dict) -> None:
    """Zweite Meinung der KI-Recherche anwenden.

    Gegenrichtung oder Risiko "sehr hoch" -> kein Trade. "Abwarten" -> halber Einsatz.
    Mit ki.veto: false wird nur angezeigt, nichts verändert."""
    if sig.aktion not in ("LONG", "SHORT") or not sig.position or not cfg.get("ki", {}).get("veto", True):
        return
    urteil, risiko, grund = analyse.get("urteil"), analyse.get("risiko"), analyse.get("begruendung", "")
    gegen = urteil in ("LONG", "SHORT") and urteil != sig.aktion
    if gegen or risiko == "sehr_hoch":
        warum = "spricht für die Gegenrichtung" if gegen else "Risiko sehr hoch"
        sig.warnungen.insert(0, f"KI-Recherche rät ab ({warum}): {grund}")
        sig.aktion, sig.konfidenz, sig.position = "ABWARTEN", 0.0, None
    elif urteil == "ABWARTEN":
        skaliere_position(sig.position, 0.5, cfg)
        sig.warnungen.append("KI-Recherche rät eher zum Abwarten – Einsatz halbiert.")


def klumpen_pruefen(trades: list[Signal], renditen: dict[str, pd.Series], cfg: dict) -> None:
    """Trades in gleicher Richtung, die fast gleich laufen (z. B. BMW & Mercedes): schwächerer mit halbem Einsatz."""
    reihen = {s.symbol: renditen[s.symbol] for s in trades if s.symbol in renditen}
    doppelt = klumpenrisiko(reihen, {s.symbol: s.aktion for s in trades}, cfg["risiko"].get("korrelation_grenze", 0.7))
    namen = {s.symbol: s.name for s in trades}
    for s in trades:
        if s.symbol in doppelt and s.position:
            partner, k = doppelt[s.symbol]
            skaliere_position(s.position, 0.5, cfg)
            s.warnungen.append(f"Läuft fast gleich wie {namen[partner]} (Korrelation {zahl(k)}) – Einsatz halbiert.")


# ---------------------------------------------------------------- Hauptablauf
def fuehre_tageslauf(cfg: dict, ohne_news: bool = False, ohne_ki: bool = False, nur: list[str] | None = None,
                     telegram: bool = True, ki: KI | None = None, claude: ClaudeAnalyse | None = None,
                     live: bool = False, ausgabe: Callable[[str], None] = print,
                     zeit: datetime | None = None) -> Tagesergebnis | None:
    if nur:
        cfg = {**cfg, "watchlist": [a for a in cfg["watchlist"] if a["symbol"] in nur]}
    zeit = (zeit or datetime.now(BERLIN)).astimezone(BERLIN)
    heute = zeit.date()
    hinweise: list[str] = []
    ohne_ki = ohne_ki or ohne_news  # --ohne-news = reine Chartanalyse

    ausgabe("Lade Marktumfeld …")
    ml = marktlage(cfg, hinweise)
    ausgabe("Lade Termine …")
    kal = lade_kalender(cfg, zeit, hinweise)
    makro_text = "; ".join(t.kurz() for t in kal.makro(heute, naechster_handelstag(heute)))

    ki = ki or (None if ohne_ki else KI(cfg))
    nachrichten: dict = {}
    if not ohne_news:
        ausgabe("Lese Nachrichten …")
        nachrichten = sammle_nachrichten(cfg, hinweise=hinweise)
        if sum(len(v) for v in nachrichten.values()) == 0:
            hinweise.append("Keine Nachrichten abrufbar – Bewertung nur technisch.")
        claude = claude or (ClaudeAnalyse(cfg, ki=ki) if ki else None)
    else:
        claude = None

    historie = lade_historie()
    signale: list[Signal] = []
    renditen: dict[str, pd.Series] = {}
    for aktie in cfg["watchlist"]:
        sym = aktie["symbol"]
        ausgabe(f"  {sym:<8} {aktie['name']}")
        try:
            ind = berechne_alle(lade_kurse(sym))
        except KeineDaten as e:
            hinweise.append(f"{aktie['name']}: keine Kursdaten ({e}).")
            continue
        if ind.index[-1] < pd.Timestamp(heute) - timedelta(days=5):
            hinweise.append(f"{aktie['name']}: Kursdaten veraltet (letzter Tag {ind.index[-1]:%d.%m.%Y}).")
        renditen[sym] = ind["close"].pct_change().tail(90)
        news = news_zusammenfassen(aktie, nachrichten.get(sym, []), claude, cfg["news"]["halbwertszeit_stunden"])
        sig = bewerte_aktie(aktie, ind, news, ml["scores"].get(aktie.get("region", "US"), 0.0), ml["vix"], cfg,
                            kalender=kal, vix_aenderung=ml["vix_aenderung"], makro_text=makro_text)
        sig.historie = historie.get(sym)
        signale.append(sig)

    if claude:
        claude.speichern()

    # Zweite Meinung: KI recherchiert live im Web zu den stärksten Trades
    if ki is not None and ki.verfuegbar():
        n = int(cfg.get("ki", {}).get("tiefenanalyse_max_aktien", 3))
        staerkste = sorted([s for s in signale if s.aktion in ("LONG", "SHORT") and s.position],
                           key=lambda s: -s.konfidenz)[:n]
        for s in staerkste:
            ausgabe(f"  KI-Recherche: {s.name} …")
            analyse = tiefenanalyse(ki, cfg, s.als_dict(), termine_text(kal, s.symbol, heute))
            if analyse:
                s.tiefenanalyse = analyse
                ki_einfluss(s, analyse, cfg)

    # Höchstens max_positionen Trades, die stärksten zuerst
    trades = sorted([s for s in signale if s.aktion in ("LONG", "SHORT") and s.position], key=lambda s: -s.konfidenz)
    limit = cfg["konto"]["max_positionen"]
    for s in trades[limit:]:
        s.warnungen.insert(0, f"{s.aktion}-Kandidat, aber Limit von {limit} Positionen erreicht.")
        s.aktion, s.position = "ABWARTEN", None
    trades = trades[:limit]
    klumpen_pruefen(trades, renditen, cfg)
    rest = sorted([s for s in signale if s not in trades], key=lambda s: -abs(s.score))
    signale = trades + rest

    if not signale:
        ausgabe("Keine Aktie konnte bewertet werden. Hinweise:\n  " + "\n  ".join(hinweise))
        return None

    briefing = None
    if ki is not None and cfg.get("ki", {}).get("marktbriefing", True) and ki.verfuegbar():
        ausgabe("  KI-Marktbriefing …")
        briefing = marktbriefing(ki, cfg, "; ".join(t.kurz() for t in kal.makro(heute, heute)))
    if ki is not None and ki.hinweis:
        hinweise.append(ki.hinweis)

    symbole = {a["symbol"] for a in cfg["watchlist"]}
    termine = kal.woche(heute, symbole)
    pfade = speichere(signale, ml["info"], hinweise, zeit, termine=termine, briefing=briefing, cfg=cfg)
    text = telegram_text(signale, ml["info"], zeit, termine=termine, briefing=briefing, cfg=cfg, live=live)
    ergebnis = Tagesergebnis(zeit, signale, ml["info"], hinweise, termine, briefing, pfade, text)
    if telegram and benachrichtigung_aktiv(cfg):
        ok = sende(text, cfg)
        sende_datei(pfade["html"], "Ausführlicher Bericht – im Browser öffnen", cfg)  # nur Telegram
        ausgabe("Benachrichtigung: gesendet" if ok else "Benachrichtigung: FEHLER beim Senden")
    return ergebnis
