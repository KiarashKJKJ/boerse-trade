"""Technische Indikatoren (ohne Zusatzpakete)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """RSI nach Wilder."""
    diff = close.diff()
    gewinn = diff.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    verlust = (-diff.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gewinn / verlust.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(verlust != 0, 100.0).where(gewinn.notna())


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Average True Range nach Wilder."""
    vorher = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - vorher).abs(), (df["low"] - vorher).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def macd(close: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    linie = ema(close, 12) - ema(close, 26)
    signal = ema(linie, 9)
    return linie, signal, linie - signal


def berechne_alle(df: pd.DataFrame) -> pd.DataFrame:
    """Fügt alle Indikatoren als Spalten hinzu."""
    out = df.copy()
    c = out["close"]
    out["sma20"] = sma(c, 20)
    out["sma50"] = sma(c, 50)
    out["sma200"] = sma(c, 200)
    out["rsi14"] = rsi(c, 14)
    out["atr14"] = atr(out, 14)
    out["macd"], out["macd_signal"], out["macd_hist"] = macd(c)
    tagesrendite = np.log(c).diff()
    out["vola_tag"] = tagesrendite.rolling(20, min_periods=20).std()
    out["vola_jahr"] = out["vola_tag"] * np.sqrt(252)
    out["rendite_21"] = c / c.shift(21) - 1
    # 6-Monats-Momentum ohne die letzte Woche (vermeidet kurzfristige Umkehr-Effekte)
    out["rendite_126_5"] = c.shift(5) / c.shift(126) - 1
    out["hoch_52w"] = c.rolling(252, min_periods=120).max()
    out["tief_52w"] = c.rolling(252, min_periods=120).min()
    return out
