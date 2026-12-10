"""Intraday-Kurse (5-Minuten-Kerzen) und Kennzahlen für den Live-Modus.

Hinweis: Kostenlose Yahoo-Daten sind je nach Börse bis zu 15 Minuten verzögert
(Xetra meist verzögert, US-Börsen meist nahezu in Echtzeit).
Für Tests/ohne Internet: CSV in data/intraday/<SYMBOL>.csv mit Spalten
time (ISO mit Zeitzone), open, high, low, close, volume und optional vortag.
"""
from __future__ import annotations

import time
from datetime import timedelta

import pandas as pd
import requests

from .config import ordner
from .data import USER_AGENT, KeineDaten, _dateiname, yahoo_direkt_moeglich, yahoo_gesperrt

SPALTEN = ["open", "high", "low", "close", "volume"]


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


def lade_intraday(symbol: str, intervall: str = "5m", zeitraum: str = "5d") -> tuple[pd.DataFrame, dict]:
    lokal = _aus_csv(symbol)
    if lokal is not None:
        return lokal
    fehler: Exception | None = None
    for host in ("query1", "query2"):
        if not yahoo_direkt_moeglich():
            break
        try:
            r = requests.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}",
                             params={"range": zeitraum, "interval": intervall, "includePrePost": "false"},
                             headers={"User-Agent": USER_AGENT}, timeout=15)
            if r.status_code == 429:
                yahoo_gesperrt()  # ab jetzt gleich yfinance
                break
            r.raise_for_status()
            return parse_yahoo_intraday(r.json())
        except (requests.RequestException, ValueError, KeineDaten) as e:
            fehler = e
            time.sleep(0.5)
    try:
        return _intraday_yfinance(symbol, intervall, zeitraum)
    except Exception as e:  # yfinance wirft sehr unterschiedliche Fehler
        raise KeineDaten(f"{symbol}: {fehler or 'Yahoo bremst (429)'}; yfinance: {e}") from e


def _intraday_yfinance(symbol: str, intervall: str, zeitraum: str) -> tuple[pd.DataFrame, dict]:
    """Ersatz über das Paket yfinance (holt sich die nötigen Yahoo-Cookies selbst)."""
    import yfinance as yf
    df = yf.Ticker(symbol).history(period=zeitraum, interval=intervall, auto_adjust=False, prepost=False)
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
        "rel_vol": rel_vol,
        "balken": len(d),
    }
