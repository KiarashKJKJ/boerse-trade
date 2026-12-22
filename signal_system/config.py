"""Konfiguration laden."""
from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

PROJEKT = Path(__file__).resolve().parent.parent
TOKEN_IM_TEXT = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{30,}")


def telegram_zugang(umgebung=None) -> tuple[str, str]:
    """Telegram-Token und Chat-ID, nachsichtig gelesen: Leerzeichen, Anführungszeichen oder
    mitkopierter Text (z. B. „Deine Chat-ID: 123…“, ganze Zeile von BotFather) stören nicht.
    Gerade beim Eintragen am Handy rutscht leicht etwas mit hinein."""
    umgebung = os.environ if umgebung is None else umgebung
    token = umgebung.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = umgebung.get("TELEGRAM_CHAT_ID", "").strip()
    if treffer := TOKEN_IM_TEXT.search(token):
        token = treffer.group(0)
    if zahl := re.search(r"-?\d{3,}", chat):
        chat = zahl.group(0)
    return token, chat


def lade_env(pfad: Path | None = None) -> None:
    """Liest Zugangsdaten aus einer Datei .env im Projektordner (Zeilen NAME=WERT).

    Bereits gesetzte Umgebungsvariablen haben Vorrang. Die Datei steht in .gitignore
    und wird nie hochgeladen."""
    pfad = pfad or PROJEKT / ".env"
    if not pfad.exists():
        return
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        name, wert = zeile.split("=", 1)
        name = name.strip().removeprefix("export ").strip()
        wert = wert.strip().strip('"').strip("'")
        if name and wert and name not in os.environ:
            os.environ[name] = wert


def lade_config(pfad: str | Path | None = None) -> dict:
    lade_env()
    for name, wert in zip(("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"), telegram_zugang()):
        if wert:
            os.environ[name] = wert  # bereinigt (siehe telegram_zugang)
    pfad = Path(pfad) if pfad else Path(os.environ.get("SIGNAL_CONFIG") or PROJEKT / "config.yaml")
    with open(pfad, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["watchlist"] = [a for a in cfg.get("watchlist") or [] if _noch_gueltig(a.get("bis"))]
    gew = cfg["signal"]["gewichte"]
    summe = sum(gew.values())
    if abs(summe - 1.0) > 1e-6:
        raise ValueError(f"Die Signal-Gewichte müssen zusammen 1 ergeben (aktuell {summe:.2f}).")
    return cfg


def _noch_gueltig(bis, heute=None) -> bool:
    """Für Einträge mit Ablaufdatum (z. B. Aktien nur für einen Tages-Schwerpunkt): gilt bis einschließlich `bis`."""
    if not bis:
        return True
    from datetime import date, datetime
    from zoneinfo import ZoneInfo
    heute = heute or datetime.now(ZoneInfo("Europe/Berlin")).date()
    return heute <= (bis if isinstance(bis, date) else date.fromisoformat(str(bis)))


def kostenlos(cfg: dict) -> bool:
    """Kostenlos-Modus (Standard, auch wenn der Eintrag fehlt): Claude (KI) und X bleiben aus,
    selbst wenn Schlüssel gesetzt sind. Nur `kostenlos: false` in config.yaml schaltet sie frei."""
    return str(cfg.get("kostenlos", True)).strip().lower() not in ("false", "nein", "aus", "off", "0", "no")


def ordner(name: str) -> Path:
    """Unterordner für Daten/Ausgaben (Basis per SIGNAL_ARBEITSORDNER änderbar)."""
    basis = Path(os.environ.get("SIGNAL_ARBEITSORDNER", PROJEKT))
    p = basis / name
    p.mkdir(parents=True, exist_ok=True)
    return p


# Einstellungen für Aktien im Fokus, soweit config.yaml (live → schwerpunkt) nichts anderes sagt
FOKUS_VORGABE = {
    "name": "Dein Fokus", "zeichen": "⭐", "index": {"Chip-Index": "^SOX"}, "sprung_faktor": 0.6,
    "nachrichten": {"yahoo_sekunden": 20, "google_sekunden": 120},
    "boersenstart": {"vorher_minuten": 10, "start_ab_minuten": 2, "takt_minuten": 5, "bis_minuten": 60, "danach_minuten": 30}}


def schwerpunkt(cfg: dict, heute=None) -> dict | None:
    """Aktiver Tages-Schwerpunkt (z. B. KI-Chips) oder None. Gilt bis einschließlich `bis`;
    nur Werte, die auch auf der Watchlist stehen."""
    sp = ((cfg or {}).get("live") or {}).get("schwerpunkt") or {}
    if not sp.get("symbole"):
        return None
    if not _noch_gueltig(sp.get("bis"), heute):
        return None
    liste = {a["symbol"] for a in cfg.get("watchlist", [])}
    symbole = [s for s in sp["symbole"] if s in liste]
    return {**sp, "symbole": symbole, "name": sp.get("name", "Schwerpunkt")} if symbole else None


def regionen(cfg: dict) -> set[str]:
    """Regionen, die in der Watchlist vorkommen (z. B. nur {"US"}): Indizes, Börsenzeiten und
    Termine anderer Regionen werden dann nicht gemeldet."""
    return {a.get("region", "DE") for a in cfg.get("watchlist", [])} or {"DE", "US"}
