"""Kursdaten laden.

Reihenfolge:
  1. Eigene CSV-Datei in data/kurse/<SYMBOL>.csv (falls vorhanden)
  2. Yahoo-Finance-Chart-API (direkt, ohne Zusatzpaket)
  3. Paket `yfinance` (falls installiert) als Ersatz
Ergebnisse werden pro Tag in data/cache/ zwischengespeichert.
"""
from __future__ import annotations

import time
from datetime import date

import pandas as pd
import requests

from .config import ordner

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
SPALTEN = ["open", "high", "low", "close", "volume"]


class KeineDaten(Exception):
    pass


def _dateiname(symbol: str) -> str:
    return symbol.replace("^", "IDX_").replace("/", "_")


def _aus_csv(symbol: str) -> pd.DataFrame | None:
    pfad = ordner("data/kurse") / f"{_dateiname(symbol)}.csv"
    if not pfad.exists():
        return None
    df = pd.read_csv(pfad)
    df.columns = [c.strip().lower() for c in df.columns]
    datum = next(c for c in df.columns if c in ("date", "datum"))
    df[datum] = pd.to_datetime(df[datum])
    df = df.set_index(datum).sort_index()
    df.index.name = "date"
    return df[SPALTEN].astype(float)


def parse_yahoo_chart(daten: dict) -> pd.DataFrame:
    """Wandelt die Antwort der Yahoo-Chart-API in einen DataFrame um."""
    fehler = daten.get("chart", {}).get("error")
    ergebnis = (daten.get("chart", {}).get("result") or [None])[0]
    if fehler or not ergebnis or not ergebnis.get("timestamp"):
        raise KeineDaten(str(fehler or "leere Antwort"))
    q = ergebnis["indicators"]["quote"][0]
    df = pd.DataFrame(
        {k: q.get(k) for k in SPALTEN},
        index=pd.to_datetime(ergebnis["timestamp"], unit="s", utc=True),
    )
    # Auf Börsentag (ohne Uhrzeit) normalisieren
    tz = ergebnis.get("meta", {}).get("exchangeTimezoneName") or "UTC"
    df.index = df.index.tz_convert(tz).tz_localize(None).normalize()
    df.index.name = "date"
    # Dividenden/Splits über "adjclose" bereinigen
    adj = (ergebnis["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    if adj is not None:
        faktor = pd.Series(adj, index=df.index) / df["close"]
        for k in ("open", "high", "low", "close"):
            df[k] = df[k] * faktor
    df = df.dropna(subset=["close"])
    df = df[~df.index.duplicated(keep="last")]
    df["volume"] = df["volume"].fillna(0)
    return df.astype(float)


# Yahoo bremst manche Server (z. B. GitHub) mit „429 Too Many Requests“ aus. Dann für den Rest
# des Laufs gleich yfinance nehmen, statt bei jeder Aktie erst zu warten.
_YAHOO_GESPERRT = {"ja": False}


def yahoo_direkt_moeglich() -> bool:
    return not _YAHOO_GESPERRT["ja"]


def yahoo_gesperrt() -> None:
    _YAHOO_GESPERRT["ja"] = True


def _von_yahoo(symbol: str, zeitraum: str) -> pd.DataFrame:
    if not yahoo_direkt_moeglich():
        raise KeineDaten(f"{symbol}: Yahoo bremst gerade (429)")
    letzter_fehler: Exception | None = None
    for host in ("query1", "query2"):
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}"
        params = {"range": zeitraum, "interval": "1d", "includeAdjustedClose": "true"}
        for _ in range(2):
            try:
                r = requests.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=20)
                if r.status_code == 429:
                    yahoo_gesperrt()
                    raise KeineDaten(f"{symbol}: Yahoo bremst gerade (429)")
                r.raise_for_status()
                return parse_yahoo_chart(r.json())
            except (requests.RequestException, ValueError) as e:
                letzter_fehler = e
                time.sleep(1)
            except KeineDaten as e:
                if not yahoo_direkt_moeglich():
                    raise
                letzter_fehler = e
                break
    raise KeineDaten(f"{symbol}: {letzter_fehler}")


def _von_yfinance(symbol: str, zeitraum: str) -> pd.DataFrame:
    try:
        import yfinance as yf  # optional
    except ImportError as e:
        raise KeineDaten("yfinance nicht installiert") from e
    df = yf.Ticker(symbol).history(period=zeitraum, auto_adjust=True)
    if df.empty:
        raise KeineDaten(f"{symbol}: yfinance lieferte nichts")
    df.columns = [c.lower() for c in df.columns]
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df.index.name = "date"
    return df[SPALTEN].astype(float)


def lade_kurse(symbol: str, zeitraum: str = "2y", cache: bool = True) -> pd.DataFrame:
    df = _aus_csv(symbol)
    if df is not None:
        return df

    cache_pfad = ordner("data/cache") / f"{_dateiname(symbol)}_{zeitraum}_{date.today()}.csv"
    if cache and cache_pfad.exists():
        return pd.read_csv(cache_pfad, index_col="date", parse_dates=True)

    try:
        df = _von_yahoo(symbol, zeitraum)
    except KeineDaten as e1:
        try:
            df = _von_yfinance(symbol, zeitraum)
        except KeineDaten:
            raise e1
    if cache:
        df.to_csv(cache_pfad)
    return df
