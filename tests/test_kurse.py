"""Kursspeicher: Sammelabfrage plus Live-Strom, ohne Netz."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from signal_system import intraday
from signal_system.data import KeineDaten
from signal_system.kurse import Kursspeicher, lade_alle, nur_regulaer
from test_sofort import kerzen, um


@pytest.fixture
def speicher(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    zeit = [um(17, 1)]
    s = Kursspeicher(["NVDA", "NQ=F", "LEER"], log=lambda t: None, strom=False, uhr=lambda: zeit[0].astimezone(timezone.utc),
                     laden=lambda symbole: {x: kerzen(zeit[0]) for x in symbole if x != "LEER"})
    s.stelle = lambda z: zeit.__setitem__(0, z)
    return s


def test_andere_kerzenlaengen_fuer_den_grossen_chart(speicher):
    """15 Minuten, 1 Stunde, 1 Tag: die letzten Tage aus den 5-Minuten-Kerzen, alles davor aus einer Abfrage am Tag. Die letzte Kerze läuft live mit."""
    abfragen, kaputt = [], [True]

    def lang(symbole, intervall, zeitraum):
        abfragen.append((tuple(symbole), intervall))
        if kaputt[0]:
            raise RuntimeError("429")
        ende = pd.Timestamp(um(17, 1)).tz_convert("America/New_York").normalize()
        zeiten = pd.bdate_range(end=ende, periods=30) + (pd.Timedelta(hours=9, minutes=30) if intervall == "60m" else pd.Timedelta(0))
        return {s: pd.DataFrame({"open": 90.0, "high": 91.0, "low": 89.0, "close": 90.5, "volume": 5000.0}, index=zeiten) for s in symbole}

    speicher._laden_lang = lang
    speicher.aktualisieren()
    assert len(speicher.reihe("NVDA", 1440)) == 3 and speicher.reihe("LEER", 60) is None, "ohne Vorgeschichte eben nur die letzten Tage"
    speicher.lange_laden(); speicher.lange_laden()
    assert len(abfragen) == 1, "nach einem Fehler Abstand halten"
    kaputt[0], speicher._lang_ab = False, 0.0
    speicher.lange_laden(); speicher.lange_laden()
    assert abfragen[1:] == [(("NVDA", "LEER"), "60m"), (("NVDA", "LEER"), "1d")], "nur Aktien, und einmal am Tag genügt"

    # Stolpert eine Aktie, wird nur sie noch einmal geholt: sofort, danach alle 10 Minuten. Die anderen haben ihren Chart trotzdem
    speicher._lang_tag, speicher._lang_ab, speicher._lang_heute = None, 0.0, (None, {})
    abfragen.clear()
    speicher._laden_lang = lambda symbole, *a: {s: d for s, d in lang(symbole, *a).items() if s != "LEER" or len(abfragen) > 5}
    speicher.lange_laden(); speicher.lange_laden()
    beide, eine = ("NVDA", "LEER"), ("LEER",)
    assert abfragen == [(beide, "60m"), (beide, "1d"), (eine, "60m"), (eine, "1d")] and speicher._lang_tag is None
    speicher._lang_ab = 0.0
    speicher.lange_laden(); speicher._lang_ab = 0.0; speicher.lange_laden()
    assert abfragen[4:] == [(eine, "60m"), (eine, "1d"), (eine, "60m")] and speicher._lang_tag == um(17, 1).date()

    speicher.neuer_kurs("NVDA", 103.0, um(17, 1, 5))
    speicher.neuer_kurs("NVDA", 102.0, um(17, 1, 9))
    tag, stunde, viertel = (speicher.reihe("NVDA", m) for m in (1440, 60, 15))
    assert len(tag) == 30 and list(tag["close"])[-2:] == [90.5, 102.0] and tag["high"].iloc[-1] == 103.0, "gestern amtlich, heute live"
    assert tag.index[-1] == pd.Timestamp("2026-12-09", tz="America/New_York") and tag.index.is_monotonic_increasing and tag.index.is_unique
    assert {t.minute for t in stunde.index} == {30} and stunde.index[-1] == pd.Timestamp(um(16, 30)) and stunde["close"].iloc[-1] == 102.0
    assert stunde.index.is_monotonic_increasing and stunde["volume"].iloc[-2] == 12 * 1000 and stunde["close"].iloc[0] == 90.5
    # Vor- und Nachbörse zählen nur heute: So endet der Chart auch morgens beim Kurs von jetzt
    assert viertel.index[-1] == pd.Timestamp(um(17, 0)) and len(viertel) == 26 * 2 + 22 + 7 and viertel["high"].iloc[-1] == 103.0


def test_minutenkerzen_nur_auf_wunsch(speicher):
    abfragen = []
    speicher._laden_lang = lambda symbole, *a: abfragen.append((symbole, *a)) or {"NVDA": kerzen(um(17, 1))}
    assert len(speicher.minutenkerzen("NVDA")) and len(speicher.minutenkerzen("NVDA")) and abfragen == [(["NVDA"], "1m", "2d")], "zweimal hintereinander: eine Abfrage"
    speicher._minuten["NVDA"] = (-1e9, speicher._minuten["NVDA"][1])
    speicher._laden_lang = lambda *a: 1 / 0
    assert len(speicher.minutenkerzen("NVDA")), "klappt es nicht, dann die von vorhin"
    assert speicher.minutenkerzen("AAPL") is None


def test_minutenkerzen_gehen_auch_nachts_bis_jetzt(speicher):
    """Zwischen 2 und 10 Uhr schickt Yahoo nur den Strom, keine Kerzen. Der 1-Minuten-Chart darf dann nicht stehen bleiben."""
    alt = kerzen(um(12, 0))
    speicher._laden_lang = lambda *a: {"NVDA": alt}
    ohne = speicher.minutenkerzen("NVDA")
    for kurs, zeit in ((101.0, um(17, 0, 20)), (103.0, um(17, 0, 40)), (100.5, um(17, 1, 1)), (102.0, um(17, 1, 5))):
        speicher.neuer_kurs("NVDA", kurs, zeit)
    df = speicher.minutenkerzen("NVDA")
    assert len(df) == len(ohne) + 2 and df.index[-1] == pd.Timestamp(um(17, 1)) and df.index.tz is not None and df.index.is_monotonic_increasing
    assert df[["open", "high", "low", "close"]].iloc[-2:].values.tolist() == [[101.0, 103.0, 101.0, 103.0], [100.5, 102.0, 100.5, 102.0]]
    assert len(speicher._minuten["NVDA"][1]) == len(ohne), "gemerkt bleibt nur, was Yahoo geschickt hat"
    # Tagsüber gibt es die laufende Minute schon: Sie wächst nur mit
    speicher._minuten.clear()
    speicher._laden_lang = lambda *a: {"NVDA": kerzen(um(17, 1))}
    ganz = speicher.minutenkerzen("NVDA")
    assert ganz.index.is_unique and ganz.index[-1] == pd.Timestamp(um(17, 1)) and ganz["close"].iloc[-1] == 102.0


def test_tageskerzen_haben_das_richtige_datum(monkeypatch):
    """Yahoo schickt Tageskerzen ohne Zeitzone. Als UTC gelesen lägen sie in New York am Abend davor."""
    import yfinance
    d = pd.DataFrame({(s, k): [100.0, 101.0] for s in ("NVDA", "AAPL") for k in ("Open", "High", "Low", "Close", "Volume")}, index=pd.DatetimeIndex(["2026-12-08", "2026-12-09"]))
    monkeypatch.setattr(yfinance, "download", lambda *a, **k: d, raising=False)
    df = lade_alle(["NVDA", "AAPL"], "1d", "6mo")["NVDA"]
    assert [str(t) for t in df.index] == ["2026-12-08 00:00:00-05:00", "2026-12-09 00:00:00-05:00"]
    assert df.index[-1].to_pydatetime() - df.index[0].to_pydatetime() == timedelta(days=1)


def test_beim_start_wird_eine_gestolperte_aktie_gleich_noch_einmal_geholt():
    """Am 26.12. hatte Netflix deshalb keinen Chart: „database is locked“, und die Wache fragt nur einmal."""
    fragen, texte, zweite = [], [], []

    def laden(symbole):
        fragen.append(tuple(symbole))
        if zweite and symbole == ["NFLX"]:
            raise RuntimeError("429")
        return {s: kerzen(um(17, 1)) for s in symbole if s != "NFLX" or len(fragen) == 2}

    def neu():
        fragen.clear(); texte.clear()
        return Kursspeicher(["NVDA", "NFLX"], log=texte.append, strom=False, uhr=lambda: um(17, 1).astimezone(timezone.utc), laden=laden)

    s = neu()
    assert s.aktualisieren() and s.hole("NFLX") is not None and fragen == [("NVDA", "NFLX"), ("NFLX",)] and not texte
    assert s.aktualisieren(hoechstens_alt=-1) and len(fragen) == 3, "im laufenden Betrieb reicht die nächste Abfrage in 30 Sekunden"

    zweite.append(True)
    s = neu()
    assert s.aktualisieren() and s.hole("NVDA") is not None and s.hole("NFLX") is None, "klappt auch das nicht, bleiben die anderen"
    assert texte == ["Kurse: zweiter Versuch fehlgeschlagen (RuntimeError: 429)", "Kurse: ohne Daten: NFLX"]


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
