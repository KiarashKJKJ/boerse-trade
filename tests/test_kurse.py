"""Kursspeicher: Sammelabfrage plus Live-Strom, ohne Netz."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from signal_system import intraday
from signal_system.data import KeineDaten
from signal_system.kurse import Kursspeicher, nur_regulaer
from test_sofort import kerzen, um


@pytest.fixture
def speicher(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    zeit = [um(17, 1)]
    s = Kursspeicher(["NVDA", "NQ=F", "LEER"], log=lambda t: None, strom=False, uhr=lambda: zeit[0].astimezone(timezone.utc),
                     laden=lambda symbole: {x: kerzen(zeit[0]) for x in symbole if x != "LEER"})
    s.stelle = lambda z: zeit.__setitem__(0, z)
    return s


def test_ohne_abfrage_nichts(speicher):
    assert speicher.hole("NVDA") is None and not speicher.bereit and not speicher.live


def test_live_kurse_schreiben_die_kerze_fort(speicher):
    speicher.aktualisieren()
    speicher.neuer_kurs("NVDA", 101.0, um(17, 1, 5))
    speicher.neuer_kurs("NVDA", 99.5, um(17, 2))
    speicher.stelle(um(17, 6))
    speicher.neuer_kurs("NVDA", 100.4, um(17, 5, 30))
    df, info = speicher.hole("NVDA")
    laufend, neu = df.iloc[-2], df.iloc[-1]
    assert (laufend["high"], laufend["low"], laufend["close"]) == (101.0, 99.5, 99.5) and laufend["volume"] == 1000
    assert df.index[-1] == pd.Timestamp(um(17, 5)) and neu["open"] == neu["close"] == 100.4 and info["kurs"] == 100.4
    assert speicher.live and speicher.kurs("NVDA")[0] == 100.4 and len(speicher.verlauf("NVDA", 20)) == 3
    assert len(speicher.verlauf("NVDA", 2)) == 1


def test_ausreisser_und_alte_kurse_zaehlen_nicht(speicher):
    speicher.aktualisieren()
    speicher.neuer_kurs("NVDA", 100.0, um(17, 1))
    speicher.neuer_kurs("NVDA", 10.0, um(17, 1, 4))                      # Zahlendreher
    speicher.neuer_kurs("NVDA", 105.0, um(16, 30))                       # alte Meldung nach dem Verbinden
    speicher.neuer_kurs("XYZ", 5.0, um(17, 1))                           # nicht bestellt
    assert [k for _, k in speicher.verlauf("NVDA", 10)] == [100.0] and speicher.verlauf("XYZ", 10) == []
    speicher.neuer_kurs("NVDA", 64.0, um(17, 1, 8))
    assert len(speicher.verlauf("NVDA", 10)) == 1, "−36 % auf einen Schlag: erst einmal zweifelhaft"
    speicher.neuer_kurs("NVDA", 63.8, um(17, 1, 9))
    assert speicher.verlauf("NVDA", 10)[-1][1] == 63.8, "der nächste Kurs bestätigt den Absturz"


def test_nur_boersenhandel_und_offizieller_vortag(speicher):
    speicher.aktualisieren()
    df, info = speicher.hole("NVDA")
    assert df.index[0].strftime("%H:%M") == "09:30" and {t.strftime("%H:%M") for t in df.index} <= {
        f"{h:02d}:{m:02d}" for h in range(9, 16) for m in range(0, 60, 5)}
    voll, _ = speicher.hole("NVDA", vorboerse=True)
    assert voll.index[0].strftime("%H:%M") == "04:00" and len(voll) > len(df)
    speicher.neuer_kurs("NVDA", 102.0, um(17, 1, 5), aenderung=2.5)       # Yahoo: +2,50 $ seit gestern -> Vortag 99,50 $
    assert speicher.hole("NVDA")[1]["vortag"] == pytest.approx(99.5)


def test_halber_handelstag_endet_um_13_uhr():
    df = kerzen(um(20, 30, tag=24), tage=1)
    assert nur_regulaer(df, "NVDA").index[-1].strftime("%H:%M") == "12:55"
    assert len(nur_regulaer(df, "NQ=F")) == len(df), "Futures laufen durch"


def test_intraday_nutzt_den_speicher(speicher, monkeypatch):
    monkeypatch.setattr(intraday, "SPEICHER", speicher)
    speicher.aktualisieren()
    df, info = intraday.lade_intraday("NVDA")
    assert info["kurs"] == 100.0 and len(df) > 50
    with pytest.raises(KeineDaten, match="noch keine Kerzen"):
        intraday.lade_intraday("LEER")
    with pytest.raises(KeineDaten, match="Netz in Tests"):
        intraday.lade_intraday("ANDERE")  # steht nicht im Speicher: einzeln abfragen


def test_fehler_bei_yahoo_werden_gebremst(tmp_path):
    versuche, uhr = [], [1000.0]

    def laden(symbole):
        versuche.append(1)
        raise ConnectionError("weg")

    from signal_system import kurse
    s = Kursspeicher(["NVDA"], log=lambda t: None, strom=False, laden=laden)
    alt = kurse.time.monotonic
    try:
        kurse.time.monotonic = lambda: uhr[0]
        assert not s.aktualisieren(0) and not s.aktualisieren(0) and len(versuche) == 1, "nicht sofort noch einmal"
        uhr[0] += 11
        s.aktualisieren(0)
        assert len(versuche) == 2
        uhr[0] += 11
        s.aktualisieren(0)
        assert len(versuche) == 2, "Pause wird länger"
    finally:
        kurse.time.monotonic = alt


def test_protokoll_zeigt_welche_werte_live_kommen():
    jetzt = datetime(2026, 12, 9, 16, 0, tzinfo=timezone.utc)
    s = Kursspeicher(["NVDA", "AAPL", "NQ=F"], log=lambda t: None, strom=False, laden=lambda w: {}, uhr=lambda: jetzt)
    for k in (100.0, 100.1, 100.2):
        s.neuer_kurs("NVDA", k, jetzt)
    s.neuer_kurs("AAPL", 200.0, jetzt)
    assert s.strom_text() == "Live-Strom, Kurse je Wert: NVDA 3 · AAPL 1 · keine: NQ=F"
    assert s.strom_text() == "Live-Strom, Kurse je Wert: keine: NVDA, AAPL, NQ=F", "zählt jedes Mal neu"
