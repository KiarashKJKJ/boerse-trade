"""Sprünge nach Quartalszahlen: Welcher Tag kennt die Zahlen, wie weit ging es, und wie oft fragen wir danach? Ohne Netz."""
from __future__ import annotations

import json
import sys
import types
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hilfen import BERLIN, NEW_YORK, FakeAntwort, kunstkurs  # noqa: E402
from signal_system import spruenge  # noqa: E402
from signal_system.data import KeineDaten  # noqa: E402

HEUTE = date(2026, 12, 25)
JETZT = datetime(2026, 12, 25, 8, 0, tzinfo=BERLIN)
QUARTALE = [date(2025, 1, 29), date(2025, 4, 24), date(2025, 7, 30), date(2025, 10, 29), date(2026, 1, 28), date(2026, 4, 23), date(2026, 7, 29), date(2026, 10, 28)]


@pytest.fixture
def yahoo(monkeypatch):
    """Yahoos Kalender und die Seiten der einzelnen Aktien. None = antwortet nicht."""
    y = types.SimpleNamespace(kalender=None, seiten={}, gefragt=[], angesehen=[])

    class YfData:
        def post(self, url, body=None, params=None, timeout=None):
            y.gefragt.append(body)
            if y.kalender is None:
                raise RuntimeError("429")
            zeilen = y.kalender[body["offset"]:body["offset"] + body["size"]]
            return FakeAntwort(daten={"finance": {"result": [{"documents": [{"columns": [], "rows": zeilen}]}]}})

    class Ticker:
        def __init__(self, symbol):
            self.symbol = symbol

        def get_earnings_dates(self, limit=12, offset=0):
            y.angesehen.append(self.symbol)
            if self.symbol not in y.seiten:
                raise RuntimeError("404")
            zeilen = y.seiten[self.symbol][:limit]
            return pd.DataFrame({"EPS Estimate": 1.0, "Reported EPS": [eps for _, eps in zeilen]}, index=pd.DatetimeIndex([z for z, _ in zeilen], name="Earnings Date"))

    paket, teil = types.ModuleType("yfinance"), types.ModuleType("yfinance.data")
    paket.Ticker, teil.YfData, paket.data = Ticker, YfData, teil
    monkeypatch.setitem(sys.modules, "yfinance", paket)
    monkeypatch.setitem(sys.modules, "yfinance.data", teil)
    return y


def seite(tage: list[date], stunde: int = 16):
    """So sieht die Seite einer Aktie aus: das Neueste zuerst, oben die Schätzung für das nächste Mal."""
    zeiten = [pd.Timestamp(datetime(t.year, t.month, t.day, stunde), tz=NEW_YORK) for t in tage]
    return [(pd.Timestamp("2027-01-27 16:00", tz=NEW_YORK), float("nan")), *((z, 1.5) for z in reversed(zeiten))]


def test_vor_oder_nach_der_boerse():
    um = lambda h, m=0: datetime(2026, 10, 28, h, m, tzinfo=NEW_YORK)  # noqa: E731
    assert [spruenge._wann(um(*z)) for z in ((7,), (9, 29), (9, 30), (13,), (15, 55), (16, 5), (0,))] == ["v", "v", "", "", "n", "n", ""], "um Mitternacht heißt: Uhrzeit unbekannt"
    assert [spruenge._wann(um(12), art) for art in ("BMO", "AMC", "TNS", "TAS")] == ["v", "n", "", ""]


def test_je_quartal_ein_bericht():
    doppelt = [(t + timedelta(days=n), wann, da) for t in QUARTALE for n, wann, da in ((0, "", True), (1, "n", True), (20, "v", True))]
    assert spruenge._ordnen(doppelt) == [(t + timedelta(days=1), "n") for t in QUARTALE], "der mit der Uhrzeit zählt"
    nur_geschaetzt = [(date(2026, 12, 23), "n", False)]
    assert spruenge._ordnen([(t, "n", True) for t in QUARTALE] + nur_geschaetzt)[-1] == (QUARTALE[-1], "n"), "ohne Ergebnis war der Tag nur geschätzt"
    assert spruenge._ordnen(nur_geschaetzt) == [(date(2026, 12, 23), "n")], "fehlt es überall, zählt eben der Tag"
    vierzig = [(date(2016, 1, 1) + timedelta(days=91 * i), "n", True) for i in range(40)]
    assert spruenge._ordnen(vierzig) == [(t, w) for t, w, _ in vierzig[-8:]]


def test_alle_aktien_mit_einer_anfrage(yahoo):
    """Die Reihenfolge der Spalten sagt Yahoo nirgends zu."""
    yahoo.kalender = [["META", f"{t}T{20 + (t.month in (1, 10) and t.day > 1)}:05:00.000Z", "AMC", 7.1] for t in QUARTALE]
    yahoo.kalender += [[1.2, "JPM", "BMO", f"{t}T11:45:00Z"] for t in QUARTALE] + [["NFLX", f"{t}T00:00:00.000Z", "TNS", 3.3] for t in QUARTALE]
    yahoo.kalender += [["NFLX", "2026-12-24T21:00:00.000Z", "AMC", None], ["FREMD", "2026-10-28T20:00:00Z", "AMC", 1.0], ["META", None, "AMC", 1.0]]
    log = []
    res = spruenge.berichte(["META", "JPM", "NFLX"], HEUTE, log.append)
    assert res == {"META": [(t, "n") for t in QUARTALE], "JPM": [(t, "v") for t in QUARTALE], "NFLX": [(t, "") for t in QUARTALE]}
    assert len(yahoo.gefragt) == 1 and yahoo.angesehen == [] and log == ["Quartalszahlen von früher: 24 Berichte zu 3 von 3 Aktien, davon 0 einzeln nachgeschlagen"]
    yahoo.kalender = [["META", f"{HEUTE - timedelta(days=i)}T21:05:00Z", "AMC", 1.0] for i in range(230)]
    spruenge.berichte(["META"], HEUTE, log.append)
    assert [f["offset"] for f in yahoo.gefragt[1:]] == [0, 100, 200], "viele Einträge kommen in mehreren Seiten"


def test_antwortet_der_kalender_nicht_hilft_die_seite_der_aktie(yahoo):
    yahoo.seiten, log = {"META": seite(QUARTALE), "JPM": seite(QUARTALE, 7)}, []
    res = spruenge.berichte(["META", "JPM"], HEUTE, log.append)
    assert res == {"META": [(t, "n") for t in QUARTALE], "JPM": [(t, "v") for t in QUARTALE]}
    assert log == ["Quartalszahlen von früher: Kalender RuntimeError", "Quartalszahlen von früher: 16 Berichte zu 2 von 2 Aktien, davon 2 einzeln nachgeschlagen"]
    # Der Kalender kennt eine Aktie nicht oder kaum: nur zu ihr die Seite holen, und nur nehmen, wenn dort mehr steht
    yahoo.kalender = [["META", f"{t}T20:05:00Z", "AMC", 1.0] for t in QUARTALE] + [["JPM", f"{t}T11:00:00Z", "BMO", 1.0] for t in QUARTALE[-3:]]
    yahoo.angesehen.clear()
    assert len(spruenge.berichte(["META", "JPM"], HEUTE, log.append)["JPM"]) == 8 and yahoo.angesehen == ["JPM"]
    yahoo.seiten["JPM"] = seite(QUARTALE[-2:], 7)
    assert len(spruenge.berichte(["META", "JPM"], HEUTE, log.append)["JPM"]) == 3
    yahoo.kalender, yahoo.seiten = None, {}
    yahoo.angesehen.clear()
    assert spruenge.berichte(["A", "B", "C", "D"], HEUTE, log.append) == {} and yahoo.angesehen == ["A", "B"], "zweimal vergeblich reicht"


def kurse(*tage: tuple) -> pd.DataFrame:
    """(Tag, Eröffnung, Hoch, Tief, Schluss)"""
    return pd.DataFrame([z[1:] for z in tage], columns=["open", "high", "low", "close"], index=pd.DatetimeIndex([z[0] for z in tage]), dtype=float).assign(volume=1e6)


def test_sprung_am_ersten_handelstag_der_die_zahlen_kennt():
    df = kurse(("2026-10-27", 99, 101, 98, 100), ("2026-10-28", 100, 102, 99, 101), ("2026-10-29", 90.9, 95.95, 85.85, 88.88), ("2026-10-30", 89, 90, 88, 89), ("2026-11-02", 97.9, 98, 97, 97.9))
    mi, fertig = date(2026, 10, 28), date(2026, 12, 24)
    assert spruenge.messen(df, mi, "n", fertig) == ["2026-10-28", "n", -100, -150, -50, -120], "nach Börsenschluss: der nächste Tag, verglichen mit dem Schluss davor"
    assert spruenge.messen(df, mi, "v", fertig) == ["2026-10-28", "v", 0, -10, 20, 10], "vor Börsenöffnung: derselbe Tag"
    assert spruenge.messen(df, mi, "", fertig) == ["2026-10-28", "n", -100, -150, -50, -120], "ohne Uhrzeit entscheidet der größere Sprung am Morgen"
    assert spruenge.messen(df, date(2026, 10, 29), "", fertig)[:3] == ["2026-10-29", "v", -100]
    assert spruenge.messen(df, date(2026, 10, 30), "n", fertig)[2] == 100, "über das Wochenende"
    assert spruenge.messen(df, date(2026, 10, 31), "", fertig) == spruenge.messen(df, date(2026, 10, 31), "v", fertig) == ["2026-10-31", "v", 100, 90, 101, 100], "am Samstag: der Montag"
    assert spruenge.messen(df, date(2026, 10, 31), "n", fertig) == ["2026-10-31", "n", 100, 90, 101, 100], "auch am Samstagabend: der Montag, nicht der Dienstag"
    # Noch nicht zu Ende gehandelt, noch gar keine Kurse oder nichts zum Vergleichen
    assert spruenge.messen(df, mi, "n", mi) is None and spruenge.messen(df, mi, "n", date(2026, 10, 29)) is not None
    assert spruenge.messen(df, date(2026, 11, 2), "n", fertig) is None and spruenge.messen(df, date(2026, 11, 3), "", fertig) is None
    assert spruenge.messen(df, date(2026, 10, 27), "v", fertig) is None
    assert spruenge.messen(df, mi, "", mi) is None and spruenge.messen(df.iloc[:2], mi, "", fertig) is None, "ohne Uhrzeit erst, wenn auch der Tag danach vorbei ist"


@pytest.fixture
def ablage(tmp_path, monkeypatch, yahoo):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    kursabfragen = []

    def lade_kurse(symbol, zeitraum="2y", cache=True):
        kursabfragen.append(symbol)
        if symbol == "OHNE":
            raise KeineDaten("nichts")
        return kunstkurs(0.0, tage=1300, ende="2026-12-24", seed=len(symbol))

    monkeypatch.setattr(spruenge, "lade_kurse", lade_kurse)
    yahoo.kalender = [[s, f"{t}T20:05:00Z", "AMC", 1.0] for s in ("META", "OHNE") for t in QUARTALE]
    yahoo.kursabfragen, yahoo.log = kursabfragen, []
    yahoo.cfg = {"watchlist": [{"symbol": "META", "region": "US"}, {"symbol": "OHNE", "region": "US"}, {"symbol": "SAP.DE", "region": "DE"}]}
    yahoo.lade = lambda jetzt=JETZT, **kw: spruenge.lade(yahoo.cfg, jetzt, yahoo.log.append, **kw)
    return yahoo


def test_hoechstens_einmal_am_tag_und_kurse_nur_wenn_etwas_fehlt(ablage):
    a = ablage
    erste = a.lade()
    assert set(erste) == {"META", "OHNE"} and erste["OHNE"] == [] and [z[0] for z in erste["META"]] == [t.isoformat() for t in QUARTALE]
    assert all(z[1] == "n" and z[3] <= min(z[2], z[5]) and z[4] >= max(z[2], z[5]) for z in erste["META"]) and spruenge.gespeichert() == erste
    assert a.log[-1] == "Sprünge nach Zahlen OHNE: KeineDaten" and a.kursabfragen == ["META", "OHNE"]
    assert a.lade(JETZT + timedelta(hours=9)) == erste and len(a.gefragt) == 1 and len(a.kursabfragen) == 2, "heute schon nachgesehen"
    morgen = JETZT + timedelta(days=1)
    assert a.lade(morgen) == erste and len(a.gefragt) == 2 and a.kursabfragen[2:] == ["OHNE"], "zu META fehlt nichts"
    # Ein neuer Bericht: Er zählt, sobald der Handelstag danach vorbei ist, dafür fällt der älteste weg
    a.kalender += [["META", "2026-12-23T21:05:00Z", "AMC", 1.0]]
    neu = a.lade(JETZT + timedelta(days=2))["META"]
    assert neu[:-1] == erste["META"][1:] and neu[-1][0] == "2026-12-23"
    assert a.lade(neu=True)["META"][-1] == neu[-1] and a.kursabfragen[-2:] == ["META", "OHNE"]


def test_antwortet_yahoo_nicht_bleibt_das_alte(ablage):
    a = ablage
    erste = a.lade()
    a.kalender = None
    spaeter = JETZT + timedelta(days=1)
    assert a.lade(spaeter) == erste and a.lade(spaeter) == erste and len(a.gefragt) == 3, "beim nächsten Mal wieder versuchen"
    # Nur eine Aktie fehlt in der Antwort: Ihre alten Zeilen bleiben
    a.kalender = [["OHNE", f"{t}T20:05:00Z", "AMC", 1.0] for t in QUARTALE]
    assert a.lade(spaeter)["META"] == erste["META"]
    a.cfg["watchlist"].pop(0)
    assert set(a.lade(spaeter + timedelta(days=1))) == {"OHNE"}, "nicht mehr beobachtet"
    datei = Path(spruenge._datei())
    for kaputt in ("", "[]", '{"stand": "2026-12-25"}', json.dumps({"stand": "2026-12-25", "aktien": None})):
        datei.write_text(kaputt, encoding="utf-8")
        assert spruenge.gespeichert() == {}
        assert set(a.lade()) == {"OHNE"}
