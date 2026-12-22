"""Der Tagestest muss genau so entscheiden wie der Live-Modus – sonst wäre sein Ergebnis wertlos."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from run_tagestest import LAUFEN, VORTAGE, Kerzen, Regeln, Tagestest, ausstieg, bilanz, varianten
from signal_system.config import lade_config
from signal_system.intraday import kennzahlen
from signal_system.live_logik import pruefe_einstieg, pruefe_position
from signal_system.papierdepot import PapierTrade
from tests.hilfen import NEW_YORK

TAGE = [date(2026, 11, 23) + timedelta(days=i) for i in (0, 1, 2, 4, 7, 8, 9, 10)]   # ohne Thanksgiving, mit halbem Tag danach
ATR = 2.0


@pytest.fixture
def cfg():
    return lade_config()


def zufallskurs(seed: int, takt: int, schwankung: float = 0.12) -> pd.DataFrame:
    """Zufällige Kerzen für alle TAGE, am 27.11. nur bis 13 Uhr."""
    rng, teile, kurs = np.random.default_rng(seed), [], 100.0
    for tag in TAGE:
        n = (210 if tag == date(2026, 11, 27) else 390) // takt
        c = kurs + np.cumsum(rng.normal(0, schwankung * np.sqrt(takt / 5), n))
        o = np.r_[kurs, c[:-1]]
        h, l = np.maximum(o, c) + rng.uniform(0, 0.05, n), np.minimum(o, c) - rng.uniform(0, 0.05, n)
        zeit = pd.date_range(datetime(tag.year, tag.month, tag.day, 9, 30, tzinfo=NEW_YORK), periods=n, freq=f"{takt}min")
        teile.append(pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": rng.uniform(500, 1500, n)}, index=zeit))
        kurs = c[-1]
    return pd.concat(teile)


def auf_5_minuten(df: pd.DataFrame) -> pd.DataFrame:
    return df.resample("5min").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()


@pytest.mark.parametrize("takt", [5, 1])
def test_entscheidet_wie_live(cfg, takt):
    cfg["live"].update(kandidat_schwelle=0.1, kandidat_min_relvolumen=1.0)
    aktien, index = {"A": zufallskurs(1, takt), "B": zufallskurs(2, takt)}, zufallskurs(3, takt, 0.05)
    k = Kerzen(aktien, index, takt)
    sig = {"aktion": "ABWARTEN", "score": 0.15, "atr": ATR, "warnungen": []}
    test = Tagestest(k, [[sig, sig]] * len(TAGE), cfg)
    assert k.tage == TAGE and list(k.dauer) == [390, 390, 390, 210, 390, 390, 390, 390]
    rng, ja = np.random.default_rng(7), 0
    for spanne in (15, 30):
        an = {vz: test.signale(Regeln(spanne=spanne, herkunft="immer"), vz) for vz in (1, -1)}
        for _ in range(60):
            t, s = int(rng.integers(VORTAGE, len(TAGE))), int(rng.integers(0, 2))
            i = int(rng.integers(spanne // takt, 295 // takt))
            if rng.random() < 0.5 and (treffer := np.flatnonzero(an[1][t, s] | an[-1][t, s])).size:
                i = int(rng.choice(treffer))    # auch oft dort nachsehen, wo es Signale gibt
            ab = pd.Timestamp(TAGE[t - VORTAGE], tz=NEW_YORK)
            bis = pd.Timestamp(TAGE[t], tz=NEW_YORK) + pd.Timedelta(minutes=570 + i * takt)
            ik, markt = (kennzahlen(auf_5_minuten(x[(x.index >= ab) & (x.index <= bis)]), {}, spanne) for x in (aktien["AB"[s]], index))
            assert ik["kurs"] == pytest.approx(k.c[t, s, i]) and markt["veraenderung"] == pytest.approx(k.markt[t, i])
            assert ik["vwap"] == pytest.approx(k.vwap[t, s, i], rel=2e-4)     # 1 Minute: etwas feiner gerechnet als live
            assert ik["ema9"] - ik["ema21"] == pytest.approx(k.trend[t, s, i], abs=1e-9)
            assert ik["rel_vol"] == pytest.approx(k.rel["tag"][t, s, i])
            for vz in (1, -1):
                live = pruefe_einstieg("LONG" if vz == 1 else "SHORT", ik, ATR, markt, cfg, kandidat=True)[0]
                if abs(ik["kurs"] - ik["vwap"]) > 0.02:
                    assert bool(an[vz][t, s, i]) == live, (t, s, i, vz)
                    ja += live
    assert ja > 20


@pytest.mark.parametrize("ziel", [50, 100, LAUFEN])
def test_verkauft_wie_live(ziel):
    gruende = set()
    for seed in range(120):
        d = zufallskurs(seed, 5, 0.25).iloc[:60]
        vz, kauf, abstand = 1 if seed % 2 else -1, float(d["open"].iloc[0]), 0.015
        ko, stop, zielkurs = kauf * (1 - vz * abstand), kauf * (1 - vz * abstand / 2), kauf * (1 + vz * abstand * ziel / 100)
        t = PapierTrade("x", "A", "A", "LONG" if vz == 1 else "SHORT", "US", "$", kauf, d.index[0].isoformat(), 66, ko, stop, stop, zielkurs, 50, 0)
        live = [e for e in pruefe_position(t, d, d.index[-1].to_pydatetime()) if e[0] != "einstand"]
        o, h, l = (d[x].to_numpy() for x in ("open", "high", "low"))
        test = ausstieg(o, h, l, vz, kauf, ko, stop, zielkurs)
        if test is None:
            assert not live
        else:
            assert (live[0][0], round(live[0][1], 9)) == (test[2], round(test[1], 9))
            gruende.add(test[2])
    assert gruende >= {"stop"} and (ziel == LAUFEN or "ziel" in gruende)


def test_ein_trade_pro_aktie_und_nicht_zu_viele_gleiche(cfg):
    aktien = {s: zufallskurs(i, 5) for i, s in enumerate("ABCDE")}
    k = Kerzen(aktien, zufallskurs(9, 5, 0.05), 5)
    cfg["live"]["max_gleiche_in_10_minuten"] = 2
    sig = {"aktion": "LONG", "score": 0.5, "atr": ATR, "warnungen": []}
    test = Tagestest(k, [[sig] * 5] * len(TAGE), cfg)
    trades = test.laufen(Regeln(herkunft="immer"))
    assert trades and len({(x.tag, x.symbol) for x in trades}) == len(trades)
    for x in trades:
        assert sum(y.tag == x.tag and y.vz == x.vz and 0 <= x.minute - y.minute < 10 for y in trades) <= 2
        assert x.minute + x.dauer <= k.dauer[x.tag] - 45 and -52 <= x.euro
    gleich, spaeter = test.laufen(Regeln(herkunft="immer", umgekehrt=True)), test.laufen(Regeln(herkunft="immer", warten=10))
    assert {(x.tag, x.symbol, -x.vz) for x in gleich} == {(x.tag, x.symbol, x.vz) for x in trades}
    assert {(x.tag, x.symbol): x.minute for x in trades}.items() >= {(x.tag, x.symbol): x.minute - 10 for x in spaeter}.items()
    b = bilanz(trades, range(VORTAGE, len(TAGE)))
    assert b["n"] == len(trades) and b["summe"] == pytest.approx(sum(x.euro for x in trades))
    assert "WIE LIVE" in varianten(Regeln(), 1)


def test_reiner_zufall_kostet_genau_die_gebuehren(cfg):
    """Bei Zufallskursen darf kein Gewinn herauskommen: sonst schaut der Test irgendwo in die Zukunft."""
    cfg["konto"]["gebuehr_pro_order_eur"] = 1.0
    cfg["live"]["zock"].update(einsatz_eur=50, spread=0.015)
    aktien = {f"S{i}": zufallskurs(100 + i, 1, 0.12) for i in range(60)}
    k = Kerzen(aktien, zufallskurs(9, 1, 0.05), 1)
    sig = {"aktion": "LONG", "score": 0.5, "atr": ATR, "warnungen": []}
    cfg["live"]["max_gleiche_in_10_minuten"] = 99
    test = Tagestest(k, [[sig] * 60] * len(TAGE), cfg)
    b = bilanz(test.laufen(Regeln(herkunft="immer", volumen="aus")), range(VORTAGE, len(TAGE)))
    assert b["n"] > 150 and b["je_trade"] == pytest.approx(-2.75, abs=4.5)
