"""Wie weit sprang eine Aktie nach ihren letzten Quartalszahlen?

Tage und Uhrzeiten der Berichte stehen im Kalender von Yahoo (eine Anfrage für alle Aktien, ersatzweise die Seite jeder einzelnen), die Sprünge
rechnen wir aus den Tageskursen: Eröffnung, Tief, Hoch und Schluss am ersten Handelstag, der die Zahlen kennt, verglichen mit dem letzten
Schlusskurs davor. So weit springt der Kurs über Nacht, ohne dass jemand reagieren kann.

Das ändert sich je Aktie nur alle drei Monate. Es liegt in data/spruenge.json, und mehr als einmal am Tag fragt niemand nach.
"""
from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable

import pandas as pd

from .config import ordner
from .data import KeineDaten, lade_kurse
from .kalender import NEW_YORK

ANZAHL = 8                    # so viele Berichte, also zwei Jahre
ZURUECK = timedelta(days=ANZAHL * 92 + 60)
QUARTAL = 45                  # zwei Einträge mit weniger Tagen Abstand gehören zum selben Bericht
KALENDER = "https://query1.finance.yahoo.com/v1/finance/visualization"
VOR, NACH = "v", "n"          # vor Börsenöffnung oder nach Börsenschluss
Bericht = tuple[date, str]    # Tag in New York, VOR, NACH oder „“ (Uhrzeit unbekannt)


# ---------------------------------------------------------------- Wann gab es Zahlen?
def _wann(zeit: datetime, art: str = "") -> str:
    """zeit in New York. art: was Yahoo dazu sagt (BMO = vor der Börse, AMC = danach, TNS = keine Uhrzeit bekannt)."""
    if art in ("BMO", "AMC"):
        return VOR if art == "BMO" else NACH
    minuten = zeit.hour * 60 + zeit.minute
    return "" if art == "TNS" or not minuten else VOR if minuten < 9 * 60 + 30 else NACH if minuten >= 15 * 60 + 55 else ""


def _ordnen(gefunden: list[tuple[date, str, bool]]) -> list[Bericht]:
    """(Tag, wann, liegt der Gewinn vor?) -> die letzten Berichte, je Quartal einer. Tage ohne Ergebnis waren oft nur geschätzt."""
    if any(da for *_, da in gefunden):
        gefunden = [x for x in gefunden if x[2]]
    berichte: list[Bericht] = []
    for tag, wann, _ in sorted(gefunden, key=lambda x: (x[0], not x[1])):
        if berichte and (tag - berichte[-1][0]).days < QUARTAL:
            if tag == berichte[-1][0] or berichte[-1][1]:
                continue
            berichte.pop()  # derselbe Bericht, aber erst hier mit Uhrzeit
        berichte.append((tag, wann))
    return berichte[-ANZAHL:]


def _aus_dem_kalender(symbole: list[str], heute: date) -> dict[str, list[Bericht]]:
    """Alle Aktien mit einer Anfrage (höchstens drei Seiten)."""
    from yfinance.data import YfData

    def und(*teile):
        return {"operator": "AND", "operands": list(teile)}

    def oder(feld: str, werte: list[str]):
        return {"operator": "OR", "operands": [{"operator": "EQ", "operands": [feld, w]} for w in werte]}

    frage = und({"operator": "EQ", "operands": ["region", "us"]}, oder("eventtype", ["EAD", "ERA"]), oder("ticker", symbole),
                {"operator": "GTE", "operands": ["startdatetime", (heute - ZURUECK).isoformat()]},
                {"operator": "LTE", "operands": ["startdatetime", heute.isoformat()]})
    gefunden: dict[str, list] = {}
    for ab in (0, 100, 200):
        d = YfData().post(KALENDER, params={"lang": "en-US", "region": "US"}, timeout=20, body={
            "sortType": "DESC", "entityIdType": "sp_earnings", "sortField": "startdatetime", "size": 100, "offset": ab, "query": frage,
            "includeFields": ["ticker", "startdatetime", "startdatetimetype", "epsactual"]}).json()
        zeilen = d["finance"]["result"][0]["documents"][0]["rows"]
        for z in zeilen:  # die Reihenfolge der Spalten ist nirgends zugesagt, an ihrem Inhalt sind sie eindeutig zu erkennen
            sym = next((x for x in z if x in symbole), None)
            zeit = next((x for x in z if isinstance(x, str) and re.match(r"\d{4}-\d\d-\d\dT", x)), None)
            if sym and zeit:
                zp = datetime.fromisoformat(zeit.replace("Z", "+00:00"))
                zp = zp.astimezone(timezone.utc) if zp.tzinfo else zp.replace(tzinfo=timezone.utc)
                zp = zp if zp.time() == time(0) else zp.astimezone(NEW_YORK)  # Mitternacht heißt: Nur der Tag ist bekannt
                art = next((x for x in z if x in ("BMO", "AMC", "TNS", "TAS")), "")
                gefunden.setdefault(sym, []).append((zp.date(), _wann(zp, art), any(isinstance(x, (int, float)) and math.isfinite(x) for x in z)))
        if len(zeilen) < 100:
            break
    return {s: _ordnen(x) for s, x in gefunden.items()}


def _von_der_seite(symbol: str, heute: date) -> list[Bericht]:
    """Dasselbe für eine einzelne Aktie, von ihrer Seite bei Yahoo."""
    from yfinance import Ticker
    df = Ticker(symbol).get_earnings_dates(limit=ANZAHL + 8)
    if df is None or df.empty:
        return []
    zeiten = [z.tz_convert(NEW_YORK) if z.tzinfo else z for z in df.index]
    return _ordnen([(z.date(), _wann(z), eps == eps) for z, eps in zip(zeiten, df["Reported EPS"]) if heute - ZURUECK <= z.date() <= heute])


def berichte(symbole: list[str], heute: date, log: Callable[[str], None] = print) -> dict[str, list[Bericht]]:
    """Die letzten Quartalsberichte je Aktie. Wozu es nichts gibt, fehlt."""
    try:
        res = _aus_dem_kalender(symbole, heute)
    except Exception as e:  # yfinance wirft je nach Version sehr unterschiedliche Fehler
        log(f"Quartalszahlen von früher: Kalender {type(e).__name__}")
        res = {}
    fehler, einzeln = 0, 0
    for s in [s for s in symbole if len(res.get(s, [])) < ANZAHL // 2]:
        if fehler >= 2:  # die Seiten gehen gerade auch nicht
            break
        try:
            if len(x := _von_der_seite(s, heute)) > len(res.get(s, [])):
                res[s] = x
                einzeln += 1
        except Exception as e:
            fehler += 1
            log(f"Quartalszahlen von früher: Seite {s} {type(e).__name__}")
    res = {s: x for s, x in res.items() if x}
    log(f"Quartalszahlen von früher: {sum(map(len, res.values()))} Berichte zu {len(res)} von {len(symbole)} Aktien, davon {einzeln} einzeln nachgeschlagen")
    return res


# ---------------------------------------------------------------- Wie weit sprang der Kurs?
def messen(df: pd.DataFrame, tag: date, wann: str, fertig: date) -> list | None:
    """[Tag des Berichts, v oder n, Eröffnung, Tief, Hoch, Schluss], alles in Promille gegenüber dem letzten Schlusskurs davor. None = die Kurse
    fehlen noch. fertig: bis zu diesem Tag sind die Tageskurse vollständig. Ohne Uhrzeit zählt der Tag mit dem größeren Sprung am Morgen."""
    i = int(df.index.searchsorted(pd.Timestamp(tag)))
    if i >= len(df):
        return None
    am_selben = df.index[i].date() == tag

    def luecke(j: int) -> float:
        return abs(float(df["open"].iloc[j]) / float(df["close"].iloc[j - 1]) - 1) if 0 < j < len(df) else -1.0

    if not wann and am_selben and (i + 1 >= len(df) or df.index[i + 1].date() > fertig):
        return None  # vielleicht kam der Bericht erst abends, das zeigt sich morgen
    if not wann:
        wann = VOR if not am_selben or luecke(i) >= luecke(i + 1) else NACH
    i += wann == NACH and am_selben
    if not 0 < i < len(df) or df.index[i].date() > fertig:
        return None
    davor = float(df["close"].iloc[i - 1])
    werte = [round((float(df[k].iloc[i]) / davor - 1) * 1000) for k in ("open", "low", "high", "close")]
    return [tag.isoformat(), wann, *werte]


# ---------------------------------------------------------------- Gemerkt
def _datei():
    return ordner("data") / "spruenge.json"


def _gelesen() -> tuple[str, dict[str, list[list]]]:
    """(An welchem Tag zuletzt nachgesehen, die Zeilen dazu)"""
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
        return d["stand"], dict(d["aktien"])
    except (FileNotFoundError, KeyError, ValueError, TypeError):
        return "", {}


def gespeichert() -> dict[str, list[list]]:
    """{Aktie: Zeilen aus messen(), die älteste zuerst}"""
    return _gelesen()[1]


def lade(cfg: dict, jetzt: datetime, log: Callable[[str], None] = print, neu: bool = False) -> dict[str, list[list]]:
    """Wie gespeichert(), vorher aber einmal am Tag nachsehen, ob es neue Berichte gibt. Kurse lädt es nur für Aktien, bei denen etwas fehlt.
    neu: alles noch einmal holen."""
    symbole, heute = [a["symbol"] for a in cfg["watchlist"] if a.get("region") == "US"], jetzt.date()
    stand, alt = ("", {}) if neu else _gelesen()
    alt = {s: x for s, x in alt.items() if s in symbole}
    if stand == heute.isoformat() and set(alt) == set(symbole):
        return alt
    if not (tage := berichte(symbole, heute, log)):
        return alt  # Yahoo antwortet nicht: in ein paar Stunden noch einmal
    fertig = heute - timedelta(days=1)  # der heutige Handelstag läuft vielleicht noch
    for s in symbole:
        da = {z[0]: z for z in alt.get(s, [])}
        soll = tage.get(s) or [(date.fromisoformat(z[0]), z[1]) for z in da.values()]
        if any(tag.isoformat() not in da for tag, _ in soll):
            try:
                df = lade_kurse(s, "5y")
                da |= {z[0]: z for tag, wann in soll if tag.isoformat() not in da and (z := messen(df, tag, wann, fertig))}
            except KeineDaten as e:
                log(f"Sprünge nach Zahlen {s}: {type(e).__name__}")
        alt[s] = [da[tag.isoformat()] for tag, _ in soll if tag.isoformat() in da]
    _datei().write_text(json.dumps({"stand": heute.isoformat(), "aktien": alt}, separators=(",", ":")), encoding="utf-8")
    return alt
