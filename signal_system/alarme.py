"""Rechenregeln der Sofort-Alarme (ohne Netzwerk): Kurssprünge erkennen und Nachrichten am Kurs messen."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

import pandas as pd


@dataclass(frozen=True)
class Sprung:
    bewegung: float   # z. B. −0.012 = −1,2 %
    minuten: float    # so lange hat die Bewegung gedauert
    kurs: float


def finde_sprung(verlauf: list[tuple[datetime, float]], schwelle: float, mindestens: int = 8) -> Sprung | None:
    """Größte Bewegung vom höchsten bzw. tiefsten Kurs des Zeitfensters bis jetzt.
    Es zählt immer der mittlere von drei Kursen nacheinander – ein einzelner Ausreißer löst nichts aus, auch kein früherer."""
    if len(verlauf) < mindestens:
        return None
    jetzt, kurs = verlauf[-1][0], median(k for _, k in verlauf[-3:])
    frueher = [(verlauf[i][0], sorted(k for _, k in verlauf[i - 1:i + 2])[1]) for i in range(1, len(verlauf) - 3)]
    zeit_hoch, hoch = max(frueher, key=lambda x: x[1])
    zeit_tief, tief = min(frueher, key=lambda x: x[1])
    runter, rauf = kurs / hoch - 1, kurs / tief - 1
    bewegung, seit = (runter, zeit_hoch) if -runter >= rauf else (rauf, zeit_tief)
    if abs(bewegung) < schwelle:
        return None
    return Sprung(bewegung, max(1.0, (jetzt - seit).total_seconds() / 60), kurs)


def sprung_schwelle(atr_anteil: float, faktor_phase: float = 1.0, mindestens: float = 0.008, atr_faktor: float = 0.35) -> float:
    """Ruhige Aktien melden sich ab 0,8 %, wilde erst bei mehr (ein Drittel der üblichen Tagesschwankung)."""
    return max(mindestens, atr_faktor * atr_anteil) * faktor_phase


def reaktion(df: pd.DataFrame, seit: datetime, balken_min: int = 5) -> float | None:
    """Kursänderung seit einer Meldung: letzter Kurs davor gegen den aktuellen. None, wenn seitdem nicht
    gehandelt wurde oder der Kurs davor zu alt ist."""
    if df is None or df.empty:
        return None
    vorher = df[df.index + pd.Timedelta(minutes=balken_min) <= seit]
    if vorher.empty or df.index[-1] + pd.Timedelta(minutes=balken_min) <= seit:
        return None
    if seit - vorher.index[-1] > timedelta(minutes=90):
        return None
    return float(df["close"].iloc[-1]) / float(vorher["close"].iloc[-1]) - 1


def bestaetigt(r: float | None, wirkung: int, atr_anteil: float) -> bool:
    """Reagiert der Kurs auf die Nachricht? Bei wichtigen Nachrichten reicht eine kleinere Bewegung."""
    if r is None:
        return False
    grenze = max(0.0025, 0.10 * atr_anteil) if wirkung >= 2 else max(0.005, 0.20 * atr_anteil)
    return abs(r) >= grenze
