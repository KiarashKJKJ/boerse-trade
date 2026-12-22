"""Intraday-Kurse (5-Minuten-Kerzen) und Kennzahlen für den Live-Modus.

Im Dauerlauf kommen die Kurse aus dem Kursspeicher (kurse.py): alle Werte auf einmal, dazu der Live-Strom.
Ohne ihn wird jeder Wert einzeln abgefragt (Xetra bis zu 15 Minuten verzögert, US-Börsen nahezu live).
Für Tests/ohne Internet: CSV in data/intraday/<SYMBOL>.csv mit Spalten
time (ISO mit Zeitzone), open, high, low, close, volume und optional vortag.
"""
from __future__ import annotations

import time
from datetime import time as uhrzeit, timedelta
from typing import TYPE_CHECKING

import pandas as pd
import requests

from .config import ordner
from .data import USER_AGENT, KeineDaten, _dateiname, yahoo_direkt_moeglich, yahoo_gesperrt
from .live_logik import boersenschluss

if TYPE_CHECKING:
    from .kurse import Kursspeicher

SPALTEN = ["open", "high", "low", "close", "volume"]
SPEICHER: Kursspeicher | None = None   # im Dauerlauf gesetzt (live.py)
WARTEN_S = 0.5                         # Pause vor dem zweiten Versuch
_EINZELN: dict[str, float] = {}        # letzte Einzelabfrage je Wert, falls der Speicher gerade leer ist


def parse_yahoo_intraday(daten: dict) -> tuple[pd.DataFrame, dict]:
    ergebnis = (daten.get("chart", {}).get("result") or [None])[0]
    if not ergebnis or not ergebnis.get("timestamp"):
        raise KeineDaten(str(daten.get("chart", {}).get("error") or "leere Antwort"))
    meta = ergebnis.get("meta", {})
    tz = meta.get("exchangeTimezoneName") or "UTC"
    q = ergebnis["indicators"]["quote"][0]
    df = pd.DataFrame({k: q.get(k) for k in SPALTEN},
                      index=pd.to_datetime(ergebnis["timestamp"], unit="s", utc=True).tz_convert(tz))
    df = df.dropna(subset=["close"])
    df["volume"] = df["volume"].fillna(0)
    info = {
        "vortag": meta.get("chartPreviousClose") or meta.get("previousClose"),
        "kurs": meta.get("regularMarketPrice"),
        "waehrung": meta.get("currency"),
        "tz": tz,
    }
    return df.astype(float), info


def _aus_csv(symbol: str) -> tuple[pd.DataFrame, dict] | None:
    pfad = ordner("data/intraday") / f"{_dateiname(symbol)}.csv"
    if not pfad.exists():
        return None
    df = pd.read_csv(pfad)
    df["time"] = pd.to_datetime(df["time"], utc=True)
    tz = "Europe/Berlin" if symbol.endswith(".DE") or symbol in ("^GDAXI", "^STOXX50E") else "America/New_York"
    df = df.set_index("time").tz_convert(tz)
    vortag = float(df["vortag"].iloc[0]) if "vortag" in df else float(df["open"].iloc[0])
    return df[SPALTEN].astype(float), {"vortag": vortag, "kurs": float(df["close"].iloc[-1]), "tz": tz}


def lade_intraday(symbol: str, intervall: str = "5m", zeitraum: str = "5d",
                  vorboerse: bool = False) -> tuple[pd.DataFrame, dict]:
    """5-Minuten-Kerzen der letzten Tage. vorboerse=True: inklusive vor- und nachbörslichem Handel
    (US: 4:00–9:30 und 16:00–20:00 Uhr New York)."""
    lokal = _aus_csv(symbol)
    if lokal is not None:
        return lokal
    if SPEICHER is not None and symbol in SPEICHER.symbole and intervall == "5m":
        if (treffer := SPEICHER.hole(symbol, vorboerse)) is not None:
            return treffer
        jetzt = time.monotonic()
        if SPEICHER.bereit or jetzt - _EINZELN.get(symbol, -1e9) < 60:
            raise KeineDaten(f"{symbol}: noch keine Kerzen")
        _EINZELN[symbol] = jetzt  # Sammelabfrage klappt nicht: einzeln versuchen, aber nicht im Sekundentakt
    fehler: Exception | None = None
    for host in ("query1", "query2"):
        if not yahoo_direkt_moeglich():
            break
        try:
            r = requests.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}",
                             params={"range": zeitraum, "interval": intervall,
                                     "includePrePost": "true" if vorboerse else "false"},
                             headers={"User-Agent": USER_AGENT}, timeout=15)
            if r.status_code == 429:
                yahoo_gesperrt()  # ab jetzt gleich yfinance
                break
            r.raise_for_status()
            return parse_yahoo_intraday(r.json())
        except (requests.RequestException, ValueError, KeineDaten) as e:
            fehler = e
            time.sleep(WARTEN_S)
    try:
        return _intraday_yfinance(symbol, intervall, zeitraum, vorboerse)
    except Exception as e:  # yfinance wirft sehr unterschiedliche Fehler
        raise KeineDaten(f"{symbol}: {fehler or 'Yahoo bremst (429)'}; yfinance: {e}") from e


def _intraday_yfinance(symbol: str, intervall: str, zeitraum: str, vorboerse: bool = False) -> tuple[pd.DataFrame, dict]:
    """Ersatz über das Paket yfinance (holt sich die nötigen Yahoo-Cookies selbst)."""
    import yfinance as yf
    df = yf.Ticker(symbol).history(period=zeitraum, interval=intervall, auto_adjust=False, prepost=vorboerse)
    if df is None or df.empty:
        raise KeineDaten("yfinance lieferte nichts")
    df.columns = [c.lower() for c in df.columns]
    df = df[SPALTEN].dropna(subset=["close"]).astype(float)
    df["volume"] = df["volume"].fillna(0)
    tz = str(df.index.tz) if df.index.tz is not None else "UTC"
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    tage = sorted(set(df.index.date))
    vortag = float(df[df.index.date == tage[-2]]["close"].iloc[-1]) if len(tage) > 1 else float(df["open"].iloc[0])
    return df, {"vortag": vortag, "kurs": float(df["close"].iloc[-1]), "waehrung": None, "tz": tz}


def ausserboerslich(df: pd.DataFrame) -> dict | None:
    """Letzter Kurs (auch vor- oder nachbörslich, bei Futures rund um die Uhr) im Vergleich zum
    letzten regulären US-Schlusskurs (Kerzen 9:30–16:00 Uhr New York).
    frisch=True: Es gibt Kurse nach diesem Schluss, die Bewegung ist also echt."""
    if df is None or df.empty:
        return None
    ny = df.index.tz_convert("America/New_York")
    zu = {tag: boersenschluss("US", tag) or uhrzeit(0, 0) for tag in set(ny.date)}  # halbe Tage enden 13 Uhr
    regulaer = (ny.time >= uhrzeit(9, 30)) & [t < zu[tag] for t, tag in zip(ny.time, ny.date)]
    if not regulaer.any():
        return None
    letzte = df.index[regulaer][-1]
    schluss = float(df["close"][regulaer].iloc[-1])
    kurs = float(df["close"].iloc[-1])
    if schluss <= 0:
        return None
    return {"kurs": kurs, "schluss": schluss, "veraenderung": kurs / schluss - 1, "zeit": df.index[-1],
            "frisch": bool(df.index[-1] > letzte)}


def kennzahlen(df: pd.DataFrame, info: dict, oeffnung_min: int = 30) -> dict | None:
    """Kennzahlen des letzten Handelstags im DataFrame."""
    if df.empty:
        return None
    tag = df.index[-1].date()
    d = df[df.index.date == tag]
    frueher = df[df.index.date < tag]
    if d.empty:
        return None
    start = d.index[0]
    or_bars = d[d.index < start + timedelta(minutes=oeffnung_min)]
    typisch = (d["high"] + d["low"] + d["close"]) / 3
    vol = d["volume"]
    if vol.sum() > 0:
        vwap = float((typisch * vol).cumsum().iloc[-1] / vol.cumsum().iloc[-1])
    else:  # Indizes haben kein Volumen
        vwap = float(typisch.mean())
    rel_vol = None
    if not frueher.empty and frueher["volume"].sum() > 0 and vol.sum() > 0:
        tage_frueher = max(1, len(set(frueher.index.date)))
        balken_pro_tag = len(frueher) / tage_frueher
        schnitt_pro_balken = frueher["volume"].sum() / (tage_frueher * balken_pro_tag)
        rel_vol = float(vol.sum() / (schnitt_pro_balken * len(d)))
    kurs = float(d["close"].iloc[-1])
    vortag = info.get("vortag") or (float(frueher["close"].iloc[-1]) if not frueher.empty else float(d["open"].iloc[0]))
    return {
        "datum": tag,
        "zeit": d.index[-1],
        "kurs": kurs,
        "vortag": float(vortag),
        "veraenderung": kurs / float(vortag) - 1,
        "vwap": vwap,
        "or_hoch": float(or_bars["high"].max()),
        "or_tief": float(or_bars["low"].min()),
        "or_fertig": d.index[-1] >= start + timedelta(minutes=oeffnung_min),
        "ema9": float(d["close"].ewm(span=9, adjust=False).mean().iloc[-1]),
        "ema21": float(d["close"].ewm(span=21, adjust=False).mean().iloc[-1]),
        "hoch": float(d["high"].max()),
        "tief": float(d["low"].min()),
        "eroeffnung": float(d["open"].iloc[0]),
        "rel_vol": rel_vol,
        "balken": len(d),
    }
