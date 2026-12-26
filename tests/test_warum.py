"""Warum bewegt sich die Aktie? Kurse mit einem bekannten Sprung und Schlagzeilen davor, danach und daneben."""
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from hilfen import BERLIN, NEW_YORK
from signal_system import eilnews, warum
from signal_system.config import lade_config
from signal_system.news import Meldung
from signal_system.trump import _beitrag, einordnen_alle
from test_sofort import buehne  # noqa: F401

WATCHLIST = lade_config()["watchlist"]


def um(h: int, m: int = 0, tag: int = 9) -> datetime:
    return datetime(2026, 12, tag, h, m, tzinfo=BERLIN)


def kurse(*schritte: tuple[datetime, float], start: float = 100.0, bis: datetime = um(18), luecken: tuple = ()) -> pd.DataFrame:
    """5-Minuten-Kerzen ab Dienstag 15:30 Uhr, von 10 Uhr bis 2 Uhr. schritte: (ab wann, um wie viel es in dieser Kerze geht)."""
    zeiten = [t for t in pd.date_range(um(15, 30, 8), bis, freq="5min", inclusive="left") if 4 <= t.tz_convert(NEW_YORK).hour < 20
              and not any(von <= t < zu for von, zu in luecken)]
    schluss, k = [], start
    for t in zeiten:
        k *= 1 + sum(weg for ab, weg in schritte if ab <= t < ab + timedelta(minutes=5))
        schluss.append(k)
    s = np.array(schluss)
    return pd.DataFrame({"open": s, "high": s, "low": s, "close": s, "volume": 1000.0}, index=pd.DatetimeIndex(zeiten).tz_convert(NEW_YORK))


def nachricht(titel: str, zeit: datetime, quelle: str = "Reuters") -> Meldung:
    return Meldung(titel, "https://example.com/" + str(abs(hash(titel)) % 1000), quelle, zeit)


def gemerkt(*meldungen) -> list[dict]:
    liste: list[dict] = []
    for m in meldungen:
        warum.merken(liste, m, WATCHLIST, warum.lesen(m, WATCHLIST))
    return liste


def daten(welche: dict[str, pd.DataFrame], schlagzeilen=(), symbol: str = "NVDA", phase: str = "offen", gruppe=("Chip-Aktien", ["AVGO", "AMD", "MU"])) -> dict:
    return warum.daten(symbol, welche.get, phase, "QQQ", gruppe, list(schlagzeilen))


# ---------------------------------------------------------------- Schlagzeilen, die den Grund selbst nennen
@pytest.mark.parametrize("titel, erwartet", [
    ("Nvidia stock falls after report of new China curbs", "NVDA-"),
    ("Chip stocks slide as US weighs new export curbs", "_CHIPS-"),
    ("Stocks fall as hot inflation data dims rate-cut hopes", "_MARKT-"),
    ("Tech stocks rally as yields fall", "_MARKT+"),
    ("Stocks pare losses as Trump delays tariffs", "_MARKT+"),
    ("Tariff threat sends stocks tumbling", "_MARKT-"),
    ("Trump's tariff threat drags Apple shares lower", "AAPL-"),
    ("New chip curbs weigh on Nvidia", "NVDA-"),
    ("Nvidia, AMD shares fall after Trump signs export bill", "NVDA- AMD-"),
    ("Tesla falls for a third day as deliveries disappoint", "TSLA-"),
    ("Nvidia-Aktie fällt nach Bericht über neue Exportregeln", "NVDA-"),
    ("Chipwerte unter Druck wegen neuer Zölle", "_CHIPS-"),
    ("Why Nvidia stock is falling today", ""),                              # nennt keinen
    ("Nasdaq drops on Monday", ""),
    ("Nvidia could fall if China retaliates", ""),                          # nur vermutet
    ("Asian stocks fall as chip selloff spreads", ""),                      # anderswo
    ("Bank stocks fall as credit fears mount", ""),
    ("Nvidia supplier SK Hynix falls on profit warning", ""),               # eine andere Firma
    ("Google loses antitrust appeal over Android fine", ""),                # kein Kurs
    ("Apple gains approval for new sensor after long review", ""),
    ("Tesla deliveries drop after tax credit ends", ""),
    ("Microsoft down for thousands of users after faulty update", ""),
    ("Tesla stock soars 500% since 2019", ""),
])
def test_wer_warum_faellt(titel, erwartet):
    assert " ".join(f"{s}{'+' if r > 0 else '-'}" for s, r in warum.erklaert(titel, WATCHLIST)) == erwartet


# ---------------------------------------------------------------- Wann ist es passiert?
def test_der_sprung_wird_gefunden():
    v = warum.verlauf(kurse((um(16, 5), -0.008), (um(16, 10), -0.009), (um(17), 0.003)), "NVDA", "offen")
    a = warum.abschnitt(v)
    assert round(v.bewegung, 4) == -0.0140 and not v.nachher and v.punkte[0][0] == um(22, 0, 8)
    assert (a.von, a.bis, a.art, round(a.bewegung, 4)) == (um(16, 5), um(16, 15), "sprung", -0.0169)


def test_was_in_kleinen_schritten_kommt_hat_keinen_einen_moment():
    a = warum.abschnitt(warum.verlauf(kurse(*((um(10) + timedelta(minutes=20 * i), -0.001) for i in range(20))), "NVDA", "offen"))
    assert a.art == "verteilt" and a.von == um(22, 0, 8) and round(a.bewegung, 3) == -0.020
    assert warum.abschnitt(warum.verlauf(kurse((um(16), 0.002)), "NVDA", "offen")) is None, "ruhiger Tag"


def test_ueber_nacht_wird_nicht_gehandelt():
    a = warum.abschnitt(warum.verlauf(kurse((um(10), 0.03), bis=um(12)), "NVDA", "vor"))
    assert (a.von, a.bis, a.art) == (um(2, 0), um(10, 5), "pause")


def test_ein_einzelner_falscher_kurs_ist_kein_sprung():
    """Vor der Börse stehen manchmal Kurse, die es so nie gab."""
    a = warum.abschnitt(warum.verlauf(kurse((um(11), 0.06), (um(11, 5), 1 / 1.06 - 1), (um(16, 30), 0.012)), "NVDA", "offen"))
    assert (a.von, a.bis) == (um(16, 30), um(16, 35))


def test_nach_boersenschluss_zaehlt_die_neue_bewegung():
    df = kurse((um(16), -0.02), (um(22, 10), 0.05), bis=um(23))
    assert round(warum.verlauf(df, "NVDA", "nach").bewegung, 3) == 0.05 and warum.verlauf(df, "NVDA", "nach").nachher
    ruhig = kurse((um(16), -0.02), (um(22, 10), 0.002), bis=um(23))
    assert round(warum.verlauf(ruhig, "NVDA", "zu").bewegung, 3) == -0.02, "am Wochenende geht es um den letzten Handelstag"
    assert warum.verlauf(kurse(bis=um(21, 55, 8)), "NVDA", "vor") is None and warum.verlauf(None, "NVDA", "offen") is None


# ---------------------------------------------------------------- Welche Nachricht passt?
FAELLT = (um(16, 5), -0.02)
RUHIG = kurse()


def test_die_nachricht_kurz_davor():
    d = daten({"NVDA": kurse(FAELLT), "QQQ": RUHIG}, gemerkt(
        nachricht("US weighs new export curbs on Nvidia AI chips to China", um(16, 2)),
        nachricht("Nvidia wins huge AI chip order from Saudi Arabia", um(16, 0)),                      # falsche Richtung
        nachricht("US bans sale of Nvidia H20 chips to China", um(11, 0)),                           # Stunden vorher
        nachricht("Nvidia CEO to speak at conference next month", um(16, 4))))
    assert d["s"][:2] == ["US weighs new export curbs on Nvidia AI chips to China", "Reuters"] and d["s"][5] == 1 and d["u"] is None
    assert d["g"] == d["b"] == -0.02 and d["a"] == "sprung" and d["z"] == [int(um(16, 5).timestamp()), int(um(16, 10).timestamp())]
    assert (d["m"], d["mz"], d["n"]) == (0.0, 0.0, 0) and "r" not in d


def test_wer_den_grund_nennt_darf_spaeter_kommen():
    d = daten({"NVDA": kurse(FAELLT), "QQQ": RUHIG}, gemerkt(nachricht("Nvidia shares fall after Google unveils cheaper AI chip", um(16, 50))))
    assert d["s"][0].startswith("Nvidia shares fall") and d["s"][5] == 1
    frueh = daten({"NVDA": kurse(FAELLT), "QQQ": RUHIG}, gemerkt(nachricht("Nvidia shares fall after Google unveils cheaper AI chip", um(14))))
    assert frueh["s"] is None, "da war der Sprung noch gar nicht passiert"


def test_der_markt_erklaert_nur_wenn_er_mitgeht():
    zoelle = gemerkt(nachricht("Trump announces 50% tariffs on all Chinese goods", um(16, 3)))
    assert [x["s"] for x in zoelle] == ["_MARKT"]
    mit = daten({"NVDA": kurse(FAELLT), "QQQ": kurse((um(16, 5), -0.012))}, zoelle)
    assert mit["u"][0].startswith("Trump announces") and mit["mz"] == -0.012 and mit["s"] is None
    assert daten({"NVDA": kurse(FAELLT), "QQQ": RUHIG}, zoelle)["u"] is None


def test_eine_andere_chip_aktie_kann_der_grund_sein():
    broadcom = gemerkt(nachricht("Broadcom sinks 8% as AI revenue forecast disappoints", um(16, 20)))
    alle = {"NVDA": kurse(FAELLT), "AVGO": kurse((um(16, 0), -0.08)), "AMD": kurse((um(16, 5), -0.03)), "QQQ": RUHIG}
    d = daten(alle | {"AVGO": kurse((um(16, 5), -0.08))}, broadcom)
    assert d["u"][0].startswith("Broadcom") and d["u"][6] == "AVGO" and d["r"] == ["Chip-Aktien", [["AVGO", -0.08], ["AMD", -0.03]]]
    # Bei Meta erklärt ein schwacher Tag von Apple nichts
    apple = gemerkt(nachricht("Apple slips after report iPhone demand is weak in China", um(16, 4)))
    meta = daten({"META": kurse(FAELLT), "AAPL": kurse((um(16, 5), -0.03)), "QQQ": RUHIG}, apple, symbol="META", gruppe=("Tech-Riesen", ["AAPL"]))
    assert meta["u"] is None and meta["r"] == ["Tech-Riesen", [["AAPL", -0.03]]]


def test_us_zahlen_wirken_sofort_oder_gar_nicht():
    zahlen = gemerkt(nachricht("US CPI YoY 3.4% vs 3.1% expected", um(14, 30), "FinancialJuice"))
    assert len(zahlen) == 1 and zahlen[0]["s"] == "_MARKT" and "Inflation" in zahlen[0]["n"]
    sprung = {"NVDA": kurse((um(14, 30), -0.015)), "QQQ": kurse((um(14, 30), -0.01))}
    assert daten(sprung, zahlen)["u"][4] == eilnews.marktnews.DATEN
    # Der Markt dreht nach guten Zahlen ins Minus: Es waren trotzdem die Zahlen
    gut = gemerkt(nachricht("US CPI YoY 2.9% vs 3.1% expected", um(14, 30), "FinancialJuice"))
    assert daten(sprung, gut)["u"]
    assert daten({"NVDA": kurse(FAELLT), "QQQ": kurse(FAELLT)}, zahlen)["u"] is None, "anderthalb Stunden später liegt es an etwas anderem"


def test_ohne_passende_nachricht_bleibt_es_leer():
    d = daten({"NVDA": kurse(FAELLT), "QQQ": RUHIG}, gemerkt(nachricht("Nvidia CEO to speak at conference next month", um(16, 4), "Benzinga")))
    assert d["s"] is None and d["u"] is None and d["b"] == -0.02
    ruhig = daten({"NVDA": RUHIG, "QQQ": RUHIG})
    assert ruhig == {"g": 0.0, "t0": int(um(22, 0, 8).timestamp()), "n": 0, "m": 0.0, "e": [0.0, 0.0, int(um(15, 30).timestamp())]}
    assert daten({}) is None


def test_der_letzte_boersenstart_kommt_mit():
    """Abends und am Wochenende: Womit hat sie eröffnet, und wie ging es danach weiter?"""
    morgens, mittags = (um(14, 30), -0.02), (um(17), 0.01)
    df = kurse(morgens, mittags, bis=um(23))
    assert warum.eroeffnung(df, "NVDA") == [-0.02, 0.01, int(um(15, 30).timestamp())]
    assert daten({"NVDA": df, "QQQ": RUHIG}, phase="zu")["e"][:2] == [-0.02, 0.01]
    vor = daten({"NVDA": kurse((um(12), 0.03), bis=um(13)), "QQQ": RUHIG}, phase="vor")  # vor der Börse: noch der Start von gestern, davor gibt es hier nichts
    assert vor["g"] == 0.03 and "e" not in vor


# ---------------------------------------------------------------- Merken
def test_jede_schlagzeile_steht_einmal_da_und_nicht_ewig():
    m = nachricht("Nvidia shares fall after Google unveils cheaper AI chip", um(16, 50))
    assert [x["s"] for x in gemerkt(m, m)] == ["NVDA", "GOOGL"]  # für Google eine gute Nachricht
    liste = gemerkt(*(nachricht(f"US bans sale of Nvidia chips to country number {i}", um(9) + timedelta(minutes=i)) for i in range(30)))
    warum.aufraeumen(liste, um(17))
    assert len([x for x in liste if x["s"] == "NVDA"]) == warum.HOECHSTENS[""] and liste[-1]["n"].endswith("number 29")
    warum.aufraeumen(liste, um(17) + warum.GEMERKT)
    assert liste == []


def test_trump_steht_mit_seiner_deutschen_ueberschrift_da():
    b, = einordnen_alle([_beitrag("Effective immediately, I am imposing a 100% Tariff on China!", "1", um(16, 2), "", True)])
    zeile, *_ = gemerkt(b)
    assert zeile["s"] == "_MARKT" and "Trump" in zeile["n"] and "100 %" in zeile["n"]


def test_nachlesen_fragt_google_einmal_je_aktie_und_einmal_nach_dem_markt(monkeypatch):
    gefragt = []

    def feed(url, name, versuche=1):
        def holen():
            gefragt.append(url)
            if "Nasdaq" in url:
                raise ValueError("kaputt")
            return [nachricht("Nvidia shares fall after Google unveils cheaper AI chip", um(16, 50))]
        return holen
    monkeypatch.setattr(eilnews, "_feed", feed)
    liste: list[dict] = []
    assert warum.nachlesen(liste, [a for a in WATCHLIST if a["symbol"] == "NVDA"], WATCHLIST, 40.4) == 2
    assert len(gefragt) == 3 and all("when%3A40h" in u for u in gefragt) and liste[0]["s"] == "NVDA"


# ---------------------------------------------------------------- Im laufenden System
def test_die_antwort_zur_aktie_bringt_den_grund_mit(buehne, monkeypatch):  # noqa: F811
    b = buehne(um(16, 30))
    e, da = b.engine, []
    e.app = SimpleNamespace(fragen=lambda: [{"name": "aktie", "arg": "NVDA", "von": "handy1", "offen": True}], antworten=lambda f, n: da.append(n), fokus=lambda: {}, umzug={})
    monkeypatch.setattr(e, "_kerzen", lambda s, j: (kurse(FAELLT, bis=um(16, 30)) if s == "NVDA" else kurse(bis=um(16, 30)), {}))
    e.zustand["gruende"] = gemerkt(nachricht("Nvidia shares fall after Google unveils cheaper AI chip", um(16, 20)))
    e._app_fragen(b.zeit)
    e._app_pool.shutdown(wait=True)
    assert da[0].fuer_app()["d"]["wa"]["s"][0].startswith("Nvidia shares fall")


def test_was_ueber_den_ticker_laeuft_wird_gemerkt(buehne):  # noqa: F811
    b = buehne(um(16, 30))
    b.engine.ticker = SimpleNamespace(neue=lambda: [nachricht("Nvidia shares fall after Google unveils cheaper AI chip", um(16, 29))], letzte=lambda m: [], quellen=[],
                                      kennungen=lambda: [], sofort=lambda s: None)
    b.engine._eilnews(b.zeit)
    assert [(x["s"], x["e"]) for x in b.engine.zustand["gruende"]][0] == ("NVDA", 1)


def test_vor_dem_schlafengehen_wird_nachgelesen(buehne, monkeypatch):  # noqa: F811
    b, gefragt = buehne(um(22, 20)), []
    e = b.engine
    e.app = SimpleNamespace(verlauf=lambda x, i: True, stand=lambda d: None)
    monkeypatch.setattr(e, "_warum", lambda s, j: {"NVDA": {"g": -0.03, "t0": int(um(22, 0, 8).timestamp())}, "META": {"g": 0.02, "t0": int(um(22, 0, 8).timestamp()), "s": ["x"]},
                                                   "AAPL": {"g": 0.004, "t0": 0}}.get(s))
    monkeypatch.setattr(e, "_aktie_nachricht", lambda s, j: SimpleNamespace(chart=None))
    monkeypatch.setattr(warum, "nachlesen", lambda liste, aktien, watchlist, stunden: gefragt.append(([a["symbol"] for a in aktien], round(stunden))) or 0)
    e.feierabend(b.zeit)
    assert gefragt == [], "ohne Ticker ist kein Netz da"
    e.feierabend(b.zeit, nachlesen=True)
    assert gefragt == [(["NVDA"], 24)]
