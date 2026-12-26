"""Statistik für die App: Was kam nach ähnlichen Starts, wann bewegt sich eine Aktie wie stark, und wie sehr macht sie den Markt mit?"""
import json
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from signal_system import push, statistik
from signal_system.live_logik import BERLIN

NY = "America/New_York"
HEUTE = date(2026, 12, 28)


def tageskurse(zeilen, ende="2026-12-24") -> pd.DataFrame:
    """Je Zeile (Sprung, Ende, Tief, Hoch) in Prozent: Sprung gegenüber dem Vortag, der Rest gegenüber der Eröffnung."""
    zu, d = 100.0, [(100.0, 100.0, 100.0, 100.0)]
    for sprung, ende_, tief, hoch in zeilen:
        auf = zu * (1 + sprung / 100)
        zu = auf * (1 + ende_ / 100)
        d.append((auf, auf * (1 + hoch / 100), auf * (1 + tief / 100), zu))
    index = pd.bdate_range(end=ende, periods=len(d)).tz_localize(NY)
    return pd.DataFrame(d, columns=["open", "high", "low", "close"], index=index).assign(volume=1.0)


def test_aehnliche_starts_werden_richtig_gezaehlt():
    """20 Starts um −3 %: 12-mal ging es danach hoch, 5-mal war der Schluss von gestern wieder erreicht. Andere Starts zählen nicht mit."""
    zeilen = []
    for i in range(20):
        hoch = i < 12
        # Bei −3 % muss es gut 3,1 % hochgehen, bis der Kurs wieder da ist, wo er gestern aufgehört hat
        zeilen += [(-3 + 0.01 * i, 1.0 if hoch else -1.5, -0.5 if hoch else -2.5, 3.5 if i < 5 else 1.2), (3.1, -1, -1.1, 0.2), (0.1, 0.5, -0.1, 0.6)]
    d = statistik.starts(tageskurse(zeilen), HEUTE)
    drei = d["u"][statistik.STUFEN.index(3)]
    n, hoeher, zurueck, von, bis, unten, oben, lang, kurz = drei
    assert (n, hoeher, zurueck) == (20, 12, 5)
    assert (von, bis) == (-300, -281)                     # in Hundertstel Prozent
    assert (unten, oben) == (-150, 100)
    # Long bei 30x ist nach 3,3 % minus wertlos, bei 50x nach 2 %, bei 75x nach 1,3 % … Die acht schlechten Tage gingen 2,5 % runter, die guten 0,5 %
    assert dict(zip(statistik.HEBEL, lang)) == {30: 0, 50: 8, 75: 8, 100: 8, 150: 8}
    assert dict(zip(statistik.HEBEL, kurz)) == {30: 5, 50: 5, 75: 5, 100: 20, 150: 20}
    assert d["o"][statistik.STUFEN.index(3)][:2] == [20, 0]  # nach oben gesprungen und immer gefallen
    assert d["n"][:2] == [20, 20]                            # ohne Sprung
    assert d["a"][:2] == [60, 32]                            # alle Tage, zum Vergleich
    assert d["u"][statistik.STUFEN.index(8)] is None         # so ein Sprung kam nie vor


def test_nur_die_fuenfzig_aehnlichsten():
    """Von 120 Starts zwischen −2 und −4,4 % zählen die 50, die am nächsten bei −3 % liegen."""
    zeilen = [(-2 - 0.02 * i, 1, -0.1, 1.1) for i in range(120)]
    n, _, _, von, bis, *_ = statistik.starts(tageskurse(zeilen), HEUTE)["u"][statistik.STUFEN.index(3)]
    assert n == statistik.FAELLE == 50
    assert -352 <= von <= -348 and -252 <= bis <= -248


def test_zu_selten_gibt_keine_aussage():
    zeilen = [(-5, 1, -0.1, 1.1)] * (statistik.MINDESTENS - 1) + [(0.05, 0.1, -0.1, 0.2)] * 30
    d = statistik.starts(tageskurse(zeilen), HEUTE)
    assert d["u"][statistik.STUFEN.index(5)] is None and d["n"][0] == 30


def test_der_laufende_tag_zaehlt_nicht():
    """Am Montagabend steht der Montag schon in den Tageskursen, ist aber noch nicht zu Ende."""
    zeilen = [(0.05, 0.1, -0.1, 0.2)] * 30 + [(-3, 1, -0.1, 1.1)]
    d = statistik.starts(tageskurse(zeilen, ende="2026-12-28"), HEUTE)
    assert d["a"][0] == 30


def fuenf_minuten(tage: int, weg, halber_tag=()) -> pd.DataFrame:
    """Jeden Tag dieselben Kerzen von 4 bis 20 Uhr New Yorker Zeit. weg(Minuten seit 9:30): So weit läuft der Kurs in dieser Kerze (in Prozent)."""
    teile = []
    for tag in pd.bdate_range(end="2026-12-23", periods=tage):
        z = pd.date_range(tag + pd.Timedelta(hours=4), tag + pd.Timedelta(hours=20), freq="5min", inclusive="left")
        if tag.date() in halber_tag:
            z = z[z < tag + pd.Timedelta(hours=13)]
        minuten = z.hour * 60 + z.minute - 570
        auf = np.full(len(z), 100.0)
        hoch = 100 * (1 + np.array([weg(m) for m in minuten]) / 100)
        teile.append(pd.DataFrame({"open": auf, "high": hoch, "low": auf, "close": np.where((minuten >= 0) & (minuten < 390), auf, hoch), "volume": 1.0}, index=z.tz_localize(NY)))
    return pd.concat(teile)


def test_boersen_uhr_misst_jede_halbe_stunde():
    """Um 15:30 Uhr deutscher Zeit beginnt die zwölfte halbe Stunde nach 10 Uhr. Dort geht es um 1,5 %, sonst um 0,2 %."""
    d = fuenf_minuten(30, lambda m: 1.5 if 0 <= m < 30 else 0.2)
    u = statistik.uhr(d, "NVDA", HEUTE)
    assert len(u) == statistik.HALBE == 24
    assert u[11] == [150, 150] and u[12] == [20, 20] and u[0] == [20, 20] and u[23] == [20, 20]


def test_unsinnige_hochs_vor_der_boerse_zaehlen_nicht():
    """Vorbörslich melden die Kerzen manchmal ein Hoch, das es nie gab. Während der Börse stimmen sie."""
    d = fuenf_minuten(30, lambda m: 0.2)
    vorher, waehrend = d.index.strftime("%H:%M") == "08:00", d.index.strftime("%H:%M") == "11:00"
    d.loc[vorher | waehrend, "high"] = 130.0
    u = statistik.uhr(d, "NVDA", HEUTE)
    assert u[8] == [20, 20] and u[14][0] == 3000


def test_wilde_tage_stehen_extra():
    """An fünf von dreißig Tagen ging es um 3 % statt um 1 %: Normal sind 1 %, an einem von zehn Tagen sind es 3 %."""
    d = fuenf_minuten(30, lambda m: 1.0)
    tage = sorted(set(d.index.date))
    wild = np.isin(d.index.date, tage[::6]) & (d.index.strftime("%H:%M") == "09:30")
    d.loc[wild, "high"] = 103.0
    assert statistik.uhr(d, "NVDA", HEUTE)[11] == [100, 300]


def test_an_halben_tagen_fehlt_der_nachmittag():
    """Am 24.12. schließt die Börse um 19 Uhr unserer Zeit. Danach gibt es keine Kerzen, und die leeren Stunden sind nicht „ruhig“."""
    halb = {date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23)}
    d = fuenf_minuten(20, lambda m: 0.8, halber_tag=halb)
    assert statistik.uhr(d, "NVDA", HEUTE)[20] == [80, 80]


def test_vor_der_boerse_darf_der_handel_fehlen():
    """So war es am 26.12.2026 bei Oracle, Eli Lilly, JPMorgan und Disney: Morgens gibt es an den meisten Tagen kaum Kerzen, ab 15:30 Uhr sind alle da."""
    d = fuenf_minuten(30, lambda m: 0.4)
    stunde, tage = d.index.hour, sorted(set(d.index.date))
    duenn = (stunde < 7) & ~((d.index.minute % 30 == 0) | np.isin(d.index.date, tage[:5]))  # sonst nur eine Kerze je halbe Stunde
    u = statistik.uhr(d[~duenn], "DIS", HEUTE)
    assert u[:6] == [[0, 0]] * 6 and u[6:] == [[40, 40]] * 18
    assert statistik.uhr(d[~((stunde == 15) & (d.index.minute < 30))], "DIS", HEUTE) is None, "am Handelstag selbst muss alles da sein"


def test_ohne_genug_tage_keine_uhr():
    assert statistik.uhr(fuenf_minuten(5, lambda m: 1.0), "NVDA", HEUTE) is None
    assert statistik.uhr(fuenf_minuten(5, lambda m: 1.0).iloc[:0], "NVDA", HEUTE) is None


CFG = {"watchlist": [{"symbol": "NVDA", "name": "Nvidia", "region": "US"}, {"symbol": "AMD", "name": "AMD", "region": "US"},
                     {"symbol": "DIS", "name": "Disney", "region": "US", "markt": "SPY"}],
       "gruppen": {"Chip-Aktien": ["NVDA", "AMD"], "KI-Aktien": ["AMD", "NVDA", "DIS"]}}


@pytest.fixture
def kurse() -> dict[str, pd.DataFrame]:
    """Nvidia macht den Nasdaq doppelt mit, Disney den S&P halb, AMD läuft wie Nvidia."""
    zufall, n = np.random.default_rng(3), 400
    qqq, spy = zufall.normal(0, 0.01, n), zufall.normal(0, 0.008, n)
    wege = {"QQQ": qqq, "SPY": spy, "NVDA": 2 * qqq, "AMD": 2 * qqq, "DIS": 0.5 * spy}
    return {s: tageskurse([(0, 100 * x, min(0, 100 * x), max(0, 100 * x)) for x in w]) for s, w in wege.items()}


def test_wie_stark_eine_aktie_den_markt_mitmacht(kurse):
    z = statistik.zusammenhang(kurse, CFG, HEUTE)
    assert z["NVDA"]["b"] == ["QQQ", 2.0] and z["NVDA"]["g"] == 1.0
    assert z["DIS"]["b"] == ["SPY", 0.5]  # wird mit dem S&P 500 verglichen
    assert 1.7 < z["NVDA"]["s"] < 2.3     # bewegt sich an einem gewöhnlichen Tag um rund 2 %


def test_jede_aktie_hat_eine_gruppe():
    """Steht sie in mehreren, zählt die erste."""
    assert statistik.gruppen(CFG) == {"NVDA": ("Chip-Aktien", ["AMD"]), "AMD": ("Chip-Aktien", ["NVDA"]), "DIS": ("KI-Aktien", ["AMD", "NVDA"])}
    assert statistik.gruppen({"watchlist": []}) == {}


def test_die_echten_gruppen_passen_zur_watchlist():
    from signal_system.config import PROJEKT, lade_config
    cfg = lade_config(PROJEKT / "config.yaml")
    symbole = {a["symbol"] for a in cfg["watchlist"]}
    assert cfg["gruppen"] and all(set(m) <= symbole and len(m) >= 3 for m in cfg["gruppen"].values())
    g = statistik.gruppen(cfg)
    assert g["NVDA"][0] == "Chip-Aktien" and g["META"][0] == "Tech-Riesen" and g["ORCL"][0] == "KI-Aktien"
    assert {a["symbol"]: a.get("markt", "QQQ") for a in cfg["watchlist"]}["DIS"] == "SPY"


def test_rechnen_merken_und_wieder_lesen(kurse, tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    assert statistik.gespeichert() is None
    jetzt = datetime(2026, 12, 27, 10, 20, tzinfo=BERLIN)
    d = statistik.rechne(kurse, {"NVDA": fuenf_minuten(30, lambda m: 1.0)}, CFG, jetzt)
    assert d["bis"] == "2026-12-24" and set(d["aktien"]) == {"NVDA", "AMD", "DIS"}
    assert d["aktien"]["NVDA"]["uh"][11] == [100, 100] and d["aktien"]["AMD"]["uh"] is None
    statistik.merke(d)
    assert statistik.gespeichert() == json.loads(json.dumps(d))
    # Eine Woche später antwortet Yahoo zu AMD gar nicht und zu Nvidia nur mit den Tageskursen: Beides gilt weiter
    spaeter = statistik.rechne({s: k for s, k in kurse.items() if s != "AMD"}, {}, CFG, jetzt + timedelta(days=7))
    assert "AMD" not in spaeter["aktien"] and spaeter["aktien"]["NVDA"]["uh"] is None
    statistik.merke(spaeter)
    neu = statistik.gespeichert()
    assert neu["t"] > d["t"] and neu["aktien"]["AMD"] == d["aktien"]["AMD"] and neu["aktien"]["NVDA"]["uh"][11] == [100, 100]


def test_eine_rechnung_mit_anderen_stufen_gilt_nicht_mehr(tmp_path, monkeypatch):
    """Ändern sich die Stufen im Programm, stünden die alten Zahlen in der App an der falschen Stelle."""
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    (tmp_path / "data").mkdir()
    datei, gut = tmp_path / "data" / "statistik.json", {"t": 1, "aktien": {"NVDA": {}}, "stufen": list(statistik.STUFEN), "hebel": list(statistik.HEBEL)}
    datei.write_text(json.dumps(gut))
    assert statistik.gespeichert()
    for kaputt in (json.dumps({**gut, "stufen": [1, 2]}), json.dumps({**gut, "aktien": {}}), "[]", "{", "null"):
        datei.write_text(kaputt)
        assert statistik.gespeichert() is None


@pytest.fixture
def programm(tmp_path, monkeypatch):
    import run_statistik
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    monkeypatch.setattr(run_statistik, "lade_config", lambda: CFG)
    return run_statistik


def test_das_programm_holt_fehlende_aktien_noch_einmal(programm, kurse, monkeypatch, capsys):
    gefragt = []

    def lade(symbole, takt, zeitraum, bereinigt=False):
        gefragt.append((tuple(symbole), takt, bereinigt))
        if takt == "5m":
            return {s: fuenf_minuten(30, lambda m: 1.0) for s in symbole}
        return {s: kurse[s] for s in symbole if s != "AMD" or len(gefragt) > 1}  # stolpert beim ersten Mal
    monkeypatch.setattr(programm, "lade_alle", lade)
    assert programm.main() == 0
    assert gefragt == [(("NVDA", "AMD", "DIS", "QQQ", "SPY"), "1d", True), (("AMD",), "1d", True), (("NVDA", "AMD", "DIS"), "5m", False)]
    ausgabe = capsys.readouterr().out
    assert "3 Aktien" in ausgabe and "QQQ 2.00 · Gruppe 1.00" in ausgabe and "SPY 0.50" in ausgabe
    assert set(statistik.gespeichert()["aktien"]) == {"NVDA", "AMD", "DIS"}


def test_ohne_kurse_bleibt_die_letzte_rechnung(programm, monkeypatch, capsys):
    monkeypatch.setattr(programm, "lade_alle", lambda *a, **k: {})
    assert programm.main() == 1
    assert "bleibt bei der letzten Rechnung" in capsys.readouterr().out and statistik.gespeichert() is None


def test_passt_auf_die_relays(kurse):
    """Ein Relay nimmt höchstens 64 KB je Eintrag an. Mit allen 16 Aktien bleibt viel Luft."""
    d = statistik.rechne(kurse, {s: fuenf_minuten(30, lambda m: 1.0) for s in ("NVDA", "AMD", "DIS")}, CFG, datetime(2026, 12, 27, tzinfo=BERLIN))
    voll = d["aktien"]["NVDA"]
    d["aktien"] = {f"A{i}": json.loads(json.dumps(voll)) for i in range(16)}
    zufall = np.random.default_rng(1)
    for x in d["aktien"].values():  # nicht 16-mal dasselbe: Das ließe sich viel zu gut packen
        x["st"]["u"] = x["st"]["o"] = [[int(z) for z in zufall.integers(-600, 600, 17)] for _ in statistik.STUFEN]
    assert len(push.b64(push.einpacken(d, bytes(16), "statistik"))) < 40_000
