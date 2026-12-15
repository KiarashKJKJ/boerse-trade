"""Entscheidungslogik des Live-Modus (ohne Netzwerk, dadurch gut testbar).

Einstieg ("JETZT LONG/SHORT") nur, wenn das Tagessignal UND der Tagesverlauf passen:
  1. Eröffnungsspanne (erste 30 Minuten) ist abgeschlossen
  2. Kurs bricht aus der Eröffnungsspanne aus (Long: über das Hoch, Short: unter das Tief)
  3. Kurs liegt auf der richtigen Seite des VWAP (Durchschnittspreis des Tages)
  4. Kurzfristiger Trend stimmt (EMA 9 über/unter EMA 21 auf 5-Minuten-Basis)
  5. Nicht hinterherlaufen: höchstens 1 ATR vom VWAP entfernt
  6. Gesamtmarkt arbeitet nicht dagegen
  7. Nur für Kandidaten (schwächeres Tagessignal): deutlich erhöhtes Volumen
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .kalender import handelstage_bis

BOERSEN = {
    "DE": (ZoneInfo("Europe/Berlin"), time(9, 0), time(17, 30)),
    "US": (ZoneInfo("America/New_York"), time(9, 30), time(16, 0)),
}


def _lokal(region: str, jetzt: datetime) -> tuple[datetime, time, time]:
    tz, auf, zu = BOERSEN.get(region, BOERSEN["DE"])
    return jetzt.astimezone(tz), auf, zu


def markt_offen(region: str, jetzt: datetime) -> bool:
    j, auf, zu = _lokal(region, jetzt)
    return j.weekday() < 5 and auf <= j.time() < zu


def einstiegsfenster(region: str, jetzt: datetime) -> bool:
    """Neue Trades erst 30 Min nach Eröffnung und nicht in der letzten halben Stunde."""
    j, auf, zu = _lokal(region, jetzt)
    start = (datetime.combine(j.date(), auf) + timedelta(minutes=30)).time()
    ende = (datetime.combine(j.date(), zu) - timedelta(minutes=30)).time()
    return j.weekday() < 5 and start <= j.time() < ende


def schlussphase(region: str, jetzt: datetime, minuten: int = 45) -> bool:
    j, _, zu = _lokal(region, jetzt)
    grenze = (datetime.combine(j.date(), zu) - timedelta(minutes=minuten)).time()
    return j.weekday() < 5 and j.time() >= grenze


def schlussphase_beginn(region: str, jetzt: datetime, minuten: int = 45) -> datetime:
    """Beginn der Schlussphase in der Zeitzone von `jetzt` (US meist 21:15 Uhr deutscher Zeit)."""
    j, _, zu = _lokal(region, jetzt)
    return (datetime.combine(j.date(), zu, tzinfo=j.tzinfo) - timedelta(minutes=minuten)).astimezone(jetzt.tzinfo)


def _z(x: float, nachkomma: int = 2) -> str:
    return f"{x:,.{nachkomma}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pruefe_einstieg(richtung: str, ik: dict, atr_tag: float, markt_ik: dict | None, cfg: dict,
                    kandidat: bool = False, waehrung: str = "€") -> tuple[bool, list[str], list[str]]:
    """Rückgabe: (auslösen?, erfüllte Bedingungen, fehlende Bedingungen)."""
    lc = cfg["live"]
    vz = 1 if richtung == "LONG" else -1
    ok, fehlt = [], []

    def pruefe(bedingung: bool, text_ok: str, text_fehlt: str):
        (ok if bedingung else fehlt).append(text_ok if bedingung else text_fehlt)

    pruefe(ik["or_fertig"], "Eröffnungsphase vorbei", "Eröffnungsphase läuft noch")
    grenze = ik["or_hoch"] if vz == 1 else ik["or_tief"]
    pruefe(vz * (ik["kurs"] - grenze) > 0,
           f"Ausbruch {'über' if vz == 1 else 'unter'} die Eröffnungsspanne ({_z(grenze)} {waehrung})",
           "kein Ausbruch aus der Eröffnungsspanne")
    pruefe(vz * (ik["kurs"] - ik["vwap"]) > 0, f"{'über' if vz == 1 else 'unter'} dem Tagesdurchschnitt (VWAP)",
           "falsche Seite des VWAP")
    pruefe(vz * (ik["ema9"] - ik["ema21"]) > 0, f"5-Min-Trend {'aufwärts' if vz == 1 else 'abwärts'}",
           "5-Min-Trend passt nicht")
    abstand = abs(ik["kurs"] - ik["vwap"]) / atr_tag if atr_tag > 0 else 0.0
    pruefe(abstand <= lc["max_abstand_vwap_atr"], "nicht überdehnt",
           f"schon {_z(abstand, 1)} ATR vom VWAP entfernt – nicht hinterherlaufen")
    if markt_ik is not None:
        grenze_markt = lc["markt_filter_prozent"] / 100
        pruefe(vz * markt_ik["veraenderung"] > -grenze_markt, "Gesamtmarkt spielt mit",
               f"Gesamtmarkt dagegen ({_z(markt_ik['veraenderung'] * 100, 1)} %)")
    if kandidat:
        rv = ik.get("rel_vol")
        pruefe(rv is not None and rv >= lc["kandidat_min_relvolumen"],
               f"Volumen {_z(rv or 0, 1)}x normal", "Volumen nicht erhöht (nur Kandidat)")
    elif ik.get("rel_vol"):
        ok.append(f"Volumen {_z(ik['rel_vol'], 1)}x normal")
    return not fehlt, ok, fehlt


def pruefe_position(t, balken: pd.DataFrame, jetzt: datetime, kalender=None,
                    news_gegen: bool = False, cfg: dict | None = None) -> list[tuple[str, float, str]]:
    """Prüft einen offenen Papier-Trade anhand der neuen 5-Min-Kerzen.

    Rückgabe: Liste von Ereignissen (art, kurs, text). art: knockout, stop, ziel, einstand,
    zeit, zahlen, news. Nach einem Ausstiegs-Ereignis folgt nichts mehr."""
    ereignisse: list[tuple[str, float, str]] = []
    vz = t.vz
    for _, b in balken.iterrows():
        o, h, l = float(b["open"]), float(b["high"]), float(b["low"])
        guenstig, unguenstig = (h, l) if vz == 1 else (l, h)
        if t.ko is not None and vz * (o - t.ko) <= 0:
            return ereignisse + [("knockout", t.ko, "Kurslücke durch die KO-Schwelle")]
        if vz * (o - t.stop) <= 0:
            return ereignisse + [("stop", o, "Kurslücke unter den Stop" if vz == 1 else "Kurslücke über den Stop")]
        if vz * (unguenstig - t.stop) <= 0:
            art = "stop"
            return ereignisse + [(art, t.stop, "Stop erreicht" if not t.einstand else "Stop auf Einstand erreicht")]
        if vz * (guenstig - t.ziel) >= 0:
            return ereignisse + [("ziel", max(t.ziel, o) if vz == 1 else min(t.ziel, o), "Ziel erreicht")]
        r = t.r_einheit()
        if not t.einstand and r > 0 and vz * (guenstig - (t.einstieg + vz * r)) >= 0:
            t.einstand = True
            t.stop = t.einstieg
            ereignisse.append(("einstand", t.einstieg, "+1R erreicht – Stop auf Einstand"))
    if balken.empty:
        return ereignisse
    kurs = float(balken["close"].iloc[-1])
    spaet = schlussphase(t.region, jetzt)
    gehalten = int(np.busday_count(datetime.fromisoformat(t.zeit).date(), jetzt.date()))
    if gehalten >= t.haltetage and spaet:
        if t.haltetage == 0:
            return ereignisse + [("zeit", kurs, "Börsenschluss naht – Hebel-Trades nicht über Nacht halten")]
        return ereignisse + [("zeit", kurs, f"Haltedauer von {t.haltetage} Handelstagen erreicht")]
    if kalender is not None:
        termin = kalender.naechste_zahlen(t.symbol)
        if termin is not None:
            tage = handelstage_bis(termin.tag, jetzt.date())
            nachher = "nach" in (termin.zusatz or "")
            if tage == 0 and not nachher:
                return ereignisse + [("zahlen", kurs, f"Quartalszahlen heute ({termin.zusatz or 'Uhrzeit unbekannt'})")]
            if (tage == 0 or (tage == 1 and not nachher)) and spaet:
                return ereignisse + [("zahlen", kurs, f"Quartalszahlen {termin.kurz()} – vorher schließen")]
    if news_gegen and (cfg or {}).get("live", {}).get("news_ausstieg", True):
        return ereignisse + [("news", kurs, "Nachricht gegen die Position")]
    return ereignisse
