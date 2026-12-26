"""Die Stimmungs-Anzeige: Stimmen Ränge und Zahl, was passiert, wenn Kurse fehlen, und wie oft wird nachgerechnet? Ohne Netz, alles ausgedacht."""
from __future__ import annotations

import json
from concurrent.futures import wait

import numpy as np
import pandas as pd
import pytest

from hilfen import NEW_YORK
from signal_system import stimmung
from signal_system.config import lade_config
from signal_system.kalender import Kalender
from test_sofort import buehne, um  # noqa: F401

TAGE = pd.bdate_range("2024-12-20", "2026-12-24", tz=NEW_YORK)
RUHE = len(TAGE) - 10  # davor bewegt sich nichts, danach zehn Tage lang alles


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    return lade_config()


def reihe(je_tag: float, start: float = 100.0, davor: float = 0.0) -> pd.DataFrame:
    c = start * np.r_[(1 + davor) ** np.arange(-RUHE + 1, 1), (1 + je_tag) ** np.arange(1, 11)]
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=TAGE)


def welt(cfg, seite: int) -> dict[str, pd.DataFrame]:
    """seite 1: Alle wollen kaufen, −1: Alle haben Angst. Davor steigt jede zweite Aktie ein bisschen, die anderen fallen ein bisschen."""
    aktien = {s: reihe(0.01 * seite, davor=0.0001 * (-1) ** i) for i, s in enumerate(stimmung.symbole(cfg))}
    return aktien | {cfg["markt"]["indizes"]["US"]: reihe(0.01 * seite), cfg["markt"]["vix"]: reihe(-0.03 * seite, 16.0), stimmung.LANGE: reihe(-0.004 * seite), stimmung.SICHERE: reihe(0.0), stimmung.RISKANTE: reihe(0.002 * seite)}


def test_rang_zaehlt_die_tage_darunter(monkeypatch):
    monkeypatch.setattr(stimmung, "JAHR", 4)
    rang = lambda *x: [None if r != r else r for r in stimmung._rang(pd.Series(x, dtype=float))]  # noqa: E731
    assert rang(1, 2, 3, 4, 2) == [None, None, 100, 100, 37.5], "unter der 2 liegt einer von vieren, der Gleiche zählt halb"
    assert rang(9, 1, 2, 3, 4, 5)[-1] == 100, "die 9 ist länger her als ein Jahr"
    assert rang(5, 5, 5, 5, 5)[-1] == 50 and rang(5, 4, 3, 2, 1)[-1] == 0
    assert rang(1, np.nan, 3, np.nan, 2)[-1] == 50 and rang(1, 2, 3, 4, np.nan)[-1] is None, "fehlende Tage zählen nicht mit"


def test_gier_und_angst(cfg):
    gier, angst = (stimmung.berechnen(welt(cfg, s), cfg) for s in (1, -1))
    # Alle Aktien über ihrem Schnitt, das war auch an den neun Tagen davor schon so: (241 + 9 / 2) / 250 = 98
    assert gier["raenge"] == dict.fromkeys(stimmung.TEILE, 100) | {"breite": 98} and gier["wert"] == 100 and gier["tag"] == "2026-12-24"
    assert angst["raenge"] == dict.fromkeys(stimmung.TEILE, 0) | {"breite": 2} and angst["wert"] == 0
    n = sum(a.get("region") == "US" for a in cfg["watchlist"])
    assert len(gier["verlauf"]) == stimmung.VERLAUF and gier["verlauf"][:50] == [50] * 50, "solange sich nichts bewegt, ist alles normal"
    assert gier["aktien"] == [n, n] and angst["aktien"] == [0, n] and n >= 5
    # Von Hand: VIX 16 × 0,97¹⁰ = 11,8. 20 Tage zurück standen alle auf 100, heute Aktien 110,46, lange Anleihen 96,07, riskante 102,02
    assert gier["werte"] == {"vix": 11.8, "trend": 10.0, "breite": 100.0, "anleihen": 14.4, "risiko": 2.0}
    assert angst["werte"]["vix"] == 21.5 and angst["werte"]["anleihen"] == -13.6


def test_die_zahl_ist_der_schnitt_der_fuenf(cfg):
    k = welt(cfg, 1) | {cfg["markt"]["vix"]: reihe(0.03, 16.0), stimmung.RISKANTE: reihe(0.0)}
    d = stimmung.berechnen(k, cfg)
    assert d["raenge"] == {"vix": 0, "trend": 100, "breite": 98, "anleihen": 100, "risiko": 50} and d["wert"] == 70
    fast = welt(cfg, 1)
    fast[cfg["markt"]["vix"]].iloc[-200, 3] = 1.0  # ein einziger Tag war noch ruhiger
    assert stimmung.berechnen(fast, cfg)["raenge"]["vix"] == 99, "100 heißt in der App „so ruhig wie nie“, das muss auch stimmen"


def test_kein_blick_in_die_zukunft(cfg):
    zufall = np.random.default_rng(4)
    k = {s: df.mul(np.exp(np.cumsum(zufall.normal(0, 0.01, len(TAGE)))), axis=0) for s, df in welt(cfg, 1).items()}
    ganz = stimmung.berechnen(k, cfg)
    for zurueck in (1, 10, 40):
        assert stimmung.berechnen({s: df.iloc[:-zurueck] for s, df in k.items()}, cfg)["wert"] == ganz["verlauf"][-1 - zurueck]


def test_fehlende_kurse(cfg):
    k, vix, index = welt(cfg, 1), cfg["markt"]["vix"], cfg["markt"]["indizes"]["US"]
    ohne = lambda *weg: stimmung.berechnen({s: df for s, df in k.items() if s not in weg}, cfg)  # noqa: E731
    assert ohne(vix)["raenge"] == {"trend": 100, "breite": 98, "anleihen": 100, "risiko": 100}
    assert set(ohne(vix, stimmung.RISKANTE)["raenge"]) == {"trend", "breite", "anleihen"}, "drei von fünf reichen"
    assert ohne(vix, stimmung.RISKANTE, stimmung.LANGE) is None and ohne(index) is None and stimmung.berechnen({}, cfg) is None
    aktien = [a["symbol"] for a in cfg["watchlist"] if a.get("region") == "US"]
    assert ohne(*aktien[4:])["aktien"] is None, "aus vier Aktien lässt sich nichts ablesen"
    einer_fehlt, lange_nichts = ({**k, stimmung.LANGE: k[stimmung.LANGE].iloc[:-n]} for n in (1, 8))
    assert stimmung.berechnen(einer_fehlt, cfg)["raenge"]["anleihen"] == 100, "fehlt nur der letzte Tag, gilt der davor"
    assert "anleihen" not in stimmung.berechnen(lange_nichts, cfg)["raenge"], "was seit acht Tagen stehen geblieben ist, zählt nicht"


def test_laden_merken_und_wieder_lesen(cfg):
    k, gefragt, log = welt(cfg, 1), [], []

    def laden(symbole, intervall, zeitraum, bereinigt):
        gefragt.append(symbole)
        assert (intervall, zeitraum, bereinigt) == ("1d", "2y", True), "Ausschüttungen der Anleihen-Fonds dürfen nicht wie Verluste aussehen"
        return {s: k[s] for s in symbole if len(gefragt) > 1 or s not in ("TLT", "^VIX")}
    assert stimmung.gespeichert() is None
    d = stimmung.lade(cfg, um(17, 0), laden, log.append)
    assert gefragt[1:] == [["^VIX", "TLT"]], "was beim ersten Mal fehlte, noch einmal"
    assert log == ["Stimmung: 100 von 100 (vix 100, trend 100, breite 98, anleihen 100, risiko 100)"] and stimmung.gespeichert() == d
    assert stimmung.lade(cfg, um(18, 0), lambda *a, **b: {}, log.append) == d and log[1].startswith("Stimmung: zu wenige Kurse (0 von "), "dann gilt das Letzte weiter"
    stimmung._datei().write_text('{"wert": 3}', encoding="utf-8")
    assert stimmung.gespeichert() is None and stimmung.fuer_app(None) is None and stimmung.fuer_app({}) is None


def test_kurzform_fuer_die_app(cfg):
    d = stimmung.berechnen(welt(cfg, -1), cfg) | {"zeit": um(22, 6).isoformat()}
    n = len([a for a in cfg["watchlist"] if a.get("region") == "US"])
    assert stimmung.fuer_app(d) == [int(um(22, 6).timestamp()), 0, [0, 0, 2, 0, 0], [21.5, -9.2, 0.0, -13.6, -2.0], [0, n], [50] * 50 + [0] * 10]
    ohne = stimmung.berechnen({s: df for s, df in welt(cfg, 1).items() if s not in ("^VIX", "TLT")}, cfg) | {"zeit": um(22, 6).isoformat()}
    assert stimmung.fuer_app(ohne)[2:4] == [[-1, 100, 98, -1, 100], [None, 10.0, 100.0, None, 2.0]], "was fehlt, bleibt an seinem Platz leer"
    assert len(json.dumps(stimmung.fuer_app(d), separators=(",", ":"))) < 320


def test_das_system_rechnet_im_hintergrund_nach(buehne, monkeypatch):  # noqa: F811
    b, geholt, log = buehne(), [], []
    e, alt = b.engine, {"wert": 40, "raenge": {}, "werte": {}, "verlauf": [40], "zeit": um(16, 0).isoformat()}
    stimmung._datei().write_text(json.dumps(alt), encoding="utf-8")

    def lade(cfg, jetzt, laden, log):
        geholt.append(f"{jetzt:%H:%M}")
        if len(geholt) == 2:
            raise ValueError("kaputt")
        return {**alt, "wert": 40 + len(geholt), "zeit": jetzt.isoformat()} if len(geholt) != 3 else None
    monkeypatch.setattr("signal_system.sofort.stimmung.lade", lade)
    e.log = log.append
    assert e.stand_daten(b.zeit)["sm"][1] == 40 and geholt == [], "in Tests mit festem Kalender geht nichts ins Netz"
    e._kalender_fest = None

    def fragen(*uhr, tag=9) -> int:
        d = e.stimmung(um(*uhr, tag=tag))
        if e._stimmung_neu:
            wait([e._stimmung_neu])
        return d["wert"]
    assert [fragen(*u) for u in ((17, 1), (17, 5), (17, 12), (17, 14), (17, 23), (17, 24))] == [40, 41, 41, 41, 41, 41], "ein Fehler und ein leerer Abruf lassen das Alte stehen"
    assert log == ["Stimmung: ValueError"] and geholt == ["17:01", "17:12", "17:23"]
    geholt[:] = [""] * 5
    assert [fragen(*u) for u in ((21, 55), (22, 3), (22, 6), (22, 17))][-1] == 47 and fragen(0, 0, tag=10) == 47 and fragen(2, 0, tag=10) == 47
    assert geholt[5:] == ["21:55", "22:06", "02:00"], "nach dem Schluss noch einmal mit den endgültigen Kursen, dann alle drei Stunden"
    e.app = type("App", (), {"verlauf": lambda *a: False, "stand": lambda self, d: geholt.append(d)})()
    e._kalender_fest = Kalender([], "")
    e.feierabend(um(22, 20))
    assert geholt[-1]["aus"] == 1 and geholt[-1]["sm"][1] == 48, "über Nacht zeigt der Tacho den letzten Stand"
