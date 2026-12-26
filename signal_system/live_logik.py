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

from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .kalender import BERLIN, WOCHENTAG, WOCHENTAG_KURZ, handelstage_bis

NEW_YORK = ZoneInfo("America/New_York")
BOERSEN = {
    "DE": (ZoneInfo("Europe/Berlin"), time(9, 0), time(17, 30)),
    "US": (ZoneInfo("America/New_York"), time(9, 30), time(16, 0)),
}


def _ostersonntag(jahr: int) -> date:
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = divmod(b, 4)
    h = (19 * a + b - d - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    i, k = divmod(c, 4)
    n = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * n) // 451
    monat, tag = divmod(h + n - 7 * m + 114, 31)
    return date(jahr, monat, tag + 1)


def _wochentag_im_monat(jahr: int, monat: int, wochentag: int, nr: int) -> date:
    """Der nr-te Wochentag (0 = Montag) im Monat; nr = -1: der letzte."""
    if nr > 0:
        erster = date(jahr, monat, 1)
        return erster + timedelta(days=(wochentag - erster.weekday()) % 7 + 7 * (nr - 1))
    letzter = date(jahr + monat // 12, monat % 12 + 1, 1) - timedelta(days=1)
    return letzter - timedelta(days=(letzter.weekday() - wochentag) % 7)


@lru_cache(maxsize=16)
def us_feiertage(jahr: int) -> dict[date, str]:
    """Tage, an denen NYSE und Nasdaq geschlossen sind (feste Regeln, keine Abfrage nötig)."""
    def verschoben(d: date) -> date:  # Samstag -> Freitag davor, Sonntag -> Montag danach
        return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d
    tage = {
        _wochentag_im_monat(jahr, 1, 0, 3): "Martin-Luther-King-Tag",
        _wochentag_im_monat(jahr, 2, 0, 3): "Presidents' Day",
        _ostersonntag(jahr) - timedelta(days=2): "Karfreitag",
        _wochentag_im_monat(jahr, 5, 0, -1): "Memorial Day",
        verschoben(date(jahr, 6, 19)): "Juneteenth",
        verschoben(date(jahr, 7, 4)): "Unabhängigkeitstag",
        _wochentag_im_monat(jahr, 9, 0, 1): "Labor Day",
        _wochentag_im_monat(jahr, 11, 3, 4): "Thanksgiving",
        verschoben(date(jahr, 12, 25)): "Weihnachten",
    }
    neujahr = date(jahr, 1, 1)
    if neujahr.weekday() != 5:  # fällt Neujahr auf einen Samstag, wird nicht vorgezogen
        tage[verschoben(neujahr)] = "Neujahr"
    return tage


@lru_cache(maxsize=16)
def us_halbe_tage(jahr: int) -> set[date]:
    """Tage mit frühem Schluss (13 Uhr New York = 19 Uhr hier): vor dem Unabhängigkeitstag,
    nach Thanksgiving und an Heiligabend."""
    frei = us_feiertage(jahr)
    tage = {date(jahr, 7, 3), _wochentag_im_monat(jahr, 11, 3, 4) + timedelta(days=1), date(jahr, 12, 24)}
    return {t for t in tage if t.weekday() < 5 and t not in frei}


@lru_cache(maxsize=16)
def de_feiertage(jahr: int) -> dict[date, str]:
    """Tage, an denen Xetra und Frankfurt geschlossen sind."""
    ostern = _ostersonntag(jahr)
    return {date(jahr, 1, 1): "Neujahr", ostern - timedelta(days=2): "Karfreitag", ostern + timedelta(days=1): "Ostermontag",
            date(jahr, 5, 1): "Tag der Arbeit", date(jahr, 12, 24): "Heiligabend", date(jahr, 12, 25): "Weihnachten",
            date(jahr, 12, 26): "Weihnachten", date(jahr, 12, 31): "Silvester"}


def feiertag(region: str, tag: date) -> str:
    """Name des Börsenfeiertags oder ""."""
    return (us_feiertage if region == "US" else de_feiertage)(tag.year).get(tag, "")


def handelstag(region: str, tag: date) -> bool:
    return tag.weekday() < 5 and not feiertag(region, tag)


def handelstag_nach(region: str, tag: date) -> date:
    """Der erste Handelstag nach diesem Tag."""
    tag += timedelta(days=1)
    while not handelstag(region, tag):
        tag += timedelta(days=1)
    return tag


def letzter_im_jahr(tag: date) -> bool:
    """Am letzten Handelstag des Jahres machen die deutschen Börsen schon um 14 Uhr zu."""
    return handelstag("DE", tag) and handelstag_nach("DE", tag).year > tag.year


def handel_hinweis(jetzt: datetime) -> str:
    """An Heiligabend, Silvester, Ostermontag und am 1. Mai kann die US-Börse offen haben, die deutschen Handelsplätze haben aber zu. Dann lassen
    sich Scheine wahrscheinlich weder kaufen noch verkaufen, ausgeknockt werden können sie trotzdem. Am letzten Handelstag des Jahres gilt das
    ab 14 Uhr. An allen anderen Tagen „“."""
    hier = jetzt.astimezone(BERLIN)
    if frei := feiertag("DE", hier.date()):
        return f"⚠️ {frei}: Die deutschen Börsen haben zu. In Trade Republic kannst du heute wahrscheinlich nichts kaufen oder verkaufen."
    if not letzter_im_jahr(hier.date()):
        return ""
    if hier.hour < 14:
        return "⚠️ Letzter Handelstag des Jahres: In Trade Republic kannst du heute wahrscheinlich nur bis 14 Uhr kaufen und verkaufen."
    weiter = handelstag_nach("DE", hier.date())
    return ("⚠️ Letzter Handelstag des Jahres: Die deutschen Börsen haben seit 14 Uhr zu. In Trade Republic kannst du wahrscheinlich erst am "
            f"{WOCHENTAG_KURZ[weiter.weekday()]} {weiter:%d.%m.} wieder kaufen oder verkaufen.")


def boersenschluss(region: str, tag: date) -> time | None:
    """Uhrzeit des Handelsschlusses in Ortszeit der Börse; None = an dem Tag geschlossen."""
    if not handelstag(region, tag):
        return None
    if region == "US" and tag in us_halbe_tage(tag.year):
        return time(13, 0)
    return BOERSEN.get(region, BOERSEN["DE"])[2]


def us_eroeffnung_berlin(jetzt: datetime) -> datetime:
    """US-Börsenstart (9:30 New York) in deutscher Zeit – meist 15:30, wegen unterschiedlicher
    Sommerzeit-Umstellung ein paar Wochen im Jahr 14:30."""
    ny = jetzt.astimezone(NEW_YORK)
    return ny.replace(hour=9, minute=30, second=0, microsecond=0).astimezone(BERLIN)


def us_schluss_berlin(jetzt: datetime) -> datetime | None:
    """US-Börsenschluss in deutscher Zeit (meist 22:00, an halben Tagen 19:00) – None am Feiertag."""
    ny = jetzt.astimezone(NEW_YORK)
    zu = boersenschluss("US", ny.date())
    return ny.replace(hour=zu.hour, minute=zu.minute, second=0, microsecond=0).astimezone(BERLIN) if zu else None


def us_handelstag(jetzt: datetime) -> tuple[datetime, datetime]:
    """Beginn und Ende des laufenden US-Handelstags. Ist er schon vorbei oder heute keiner, dann die des nächsten."""
    tag = jetzt.astimezone(NEW_YORK).date()
    while not (zu := boersenschluss("US", tag)) or datetime.combine(tag, zu, NEW_YORK) <= jetzt:
        tag += timedelta(days=1)
    return datetime.combine(tag, BOERSEN["US"][1], NEW_YORK), datetime.combine(tag, zu, NEW_YORK)


def letzter_us_schluss(jetzt: datetime) -> datetime:
    """Wann die US-Börsen zuletzt geschlossen haben (am Montagmorgen also am Freitagabend)."""
    tag = jetzt
    while not (zu := us_schluss_berlin(tag)) or zu > jetzt:
        tag -= timedelta(days=1)
    return zu


def _lokal(region: str, jetzt: datetime) -> tuple[datetime, time, time]:
    tz, auf, zu = BOERSEN.get(region, BOERSEN["DE"])
    j = jetzt.astimezone(tz)
    return j, auf, boersenschluss(region, j.date()) or zu


def markt_offen(region: str, jetzt: datetime) -> bool:
    j, auf, zu = _lokal(region, jetzt)
    return handelstag(region, j.date()) and auf <= j.time() < zu


def us_lage(jetzt: datetime) -> str:
    """„US-Börse offen bis 22:00“, „US-Börse öffnet um 15:30“ oder „Feiertag: Weihnachten · US-Börse öffnet am Mo um 15:30“ (deutsche Zeit)."""
    (zone, auf, _), berlin = BOERSEN["US"], BOERSEN["DE"][0]
    tag = jetzt.astimezone(zone).date()
    if markt_offen("US", jetzt):
        return f"US-Börse offen bis {datetime.combine(tag, boersenschluss('US', tag), zone).astimezone(berlin):%H:%M}"
    fest = feiertag("US", tag)
    while not handelstag("US", tag) or datetime.combine(tag, auf, zone) <= jetzt:
        tag += timedelta(days=1)
    beginn = datetime.combine(tag, auf, zone).astimezone(berlin)
    wann = "" if beginn.date() == jetzt.astimezone(berlin).date() else f"am {WOCHENTAG_KURZ[beginn.weekday()]} "
    return (f"Feiertag: {fest} · " if fest else "") + f"US-Börse öffnet {wann}um {beginn:%H:%M}"


def wieder_offen(jetzt: datetime) -> str:
    """„Kaufen und verkaufen kannst du wieder am Montag ab 8 Uhr, die US-Börse öffnet um 15:30 Uhr.“ Für Meldungen, wenn gerade alles zu hat."""
    hier = jetzt.astimezone(BERLIN)
    heute = hier.date()
    tag = heute if handelstag("DE", heute) and hier.hour < 8 else handelstag_nach("DE", heute)
    auf = us_handelstag(jetzt)[0].astimezone(BERLIN)

    def wann(d: date) -> str:
        tage = (d - heute).days
        return ("heute", "morgen")[tage] if tage < 2 else f"am {WOCHENTAG[d.weekday()]}" + (f" ({d:%d.%m.})" if tage > 6 else "")
    us = "" if auf.date() == tag else f"{wann(auf.date())} "
    return f"Kaufen und verkaufen kannst du wieder {wann(tag)} ab 8 Uhr, die US-Börse öffnet {us}um {auf:%H:%M} Uhr."


def einstiegsfenster(region: str, jetzt: datetime, nach_minuten: int = 30) -> bool:
    """Neue Trades erst 30 Min nach Eröffnung und nicht in der letzten halben Stunde."""
    j, auf, zu = _lokal(region, jetzt)
    start = (datetime.combine(j.date(), auf) + timedelta(minutes=nach_minuten)).time()
    ende = (datetime.combine(j.date(), zu) - timedelta(minutes=30)).time()
    return handelstag(region, j.date()) and start <= j.time() < ende


def schlussphase(region: str, jetzt: datetime, minuten: int = 45) -> bool:
    j, _, zu = _lokal(region, jetzt)
    grenze = (datetime.combine(j.date(), zu) - timedelta(minutes=minuten)).time()
    return handelstag(region, j.date()) and j.time() >= grenze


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

    seite, trend = ("über", "aufwärts") if vz == 1 else ("unter", "abwärts")
    pruefe(ik["or_fertig"], "Eröffnungsphase vorbei", "Ende der Eröffnungsphase")
    grenze = ik["or_hoch"] if vz == 1 else ik["or_tief"]
    pruefe(vz * (ik["kurs"] - grenze) > 0, f"Ausbruch {seite} {_z(grenze)} {waehrung}", f"Ausbruch {seite} {_z(grenze)} {waehrung}")
    pruefe(vz * (ik["kurs"] - ik["vwap"]) > 0, f"{seite} dem Tagesdurchschnitt", f"Kurs {seite} dem Tagesdurchschnitt")
    pruefe(vz * (ik["ema9"] - ik["ema21"]) > 0, f"Trend {trend}", f"Trend {trend}")
    abstand = abs(ik["kurs"] - ik["vwap"]) / atr_tag if atr_tag > 0 else 0.0
    pruefe(abstand <= lc["max_abstand_vwap_atr"], "nicht überdehnt", "ein Rücksetzer – schon zu weit gelaufen")
    if markt_ik is not None:
        grenze_markt = lc["markt_filter_prozent"] / 100
        pruefe(vz * markt_ik["veraenderung"] > -grenze_markt, "Gesamtmarkt spielt mit",
               f"Rückenwind vom Gesamtmarkt ({_z(markt_ik['veraenderung'] * 100, 1)} %)")
    if kandidat:
        rv = ik.get("rel_vol")
        pruefe(rv is not None and rv >= lc["kandidat_min_relvolumen"],
               f"Volumen {_z(rv or 0, 1)}x normal", "mehr Volumen")
    elif ik.get("rel_vol"):
        ok.append(f"Volumen {_z(ik['rel_vol'], 1)}x normal")
    return not fehlt, ok, fehlt


_SELBSTVERSTAENDLICH = {"Eröffnungsphase vorbei", "nicht überdehnt"}
_SPERREN = ("Nachricht dagegen", "Quartalszahlen", "US-Markt dagegen", "Risiko zu hoch", "schon ")


def gesperrt(fehlt: list[str]) -> bool:
    """Kein Warten auf den Kurs, sondern ein Verbot (schlechte Nachricht, Quartalszahlen …)."""
    return bool(fehlt) and fehlt[0].startswith(_SPERREN)


def gruende_kurz(erfuellt: list[str]) -> str:
    """„Ausbruch über 501,09 $ · Trend aufwärts · …“ – ohne das, was ohnehin immer gilt."""
    return " · ".join(e for e in erfuellt if e not in _SELBSTVERSTAENDLICH)


def fehlt_kurz(fehlt: list[str], anzahl: int = 2) -> str:
    """„fehlt noch: Ausbruch über 112,46 $; Trend aufwärts“ bzw. „gesperrt: Quartalszahlen …“."""
    if not fehlt:
        return ""
    if gesperrt(fehlt):
        return f"gesperrt: {fehlt[0]}"
    return "fehlt noch: " + "; ".join(fehlt[:anzahl])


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
