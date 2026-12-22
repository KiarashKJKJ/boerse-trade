"""Tests mit künstlichen Kursreihen (keine echten Marktdaten, kein Netzwerk)."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from signal_system import claude_news  # noqa: E402
from signal_system.backtest import kennzahlen, simuliere  # noqa: E402
from hilfen import vorsichtig  # noqa: E402
from signal_system.config import lade_config  # noqa: E402
from signal_system.data import parse_yahoo_chart  # noqa: E402
from signal_system.indicators import atr, berechne_alle, rsi  # noqa: E402
from signal_system.kalender import Kalender, Termin  # noqa: E402
from signal_system.news import Meldung, _passt, parse_rss  # noqa: E402
from signal_system.risk import berechne_position  # noqa: E402
from signal_system.sentiment import bewerte_titel  # noqa: E402
from signal_system.strategy import bewerte_aktie, markt_scores, news_zusammenfassen  # noqa: E402


def kunstkurs(drift: float, vola: float = 0.012, tage: int = 600, seed: int = 1, start: float = 100.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    r = rng.normal(drift, vola, tage)
    close = start * np.exp(np.cumsum(r))
    open_ = np.r_[start, close[:-1]] * np.exp(rng.normal(0, vola / 4, tage))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, vola / 2, tage)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, vola / 2, tage)))
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=tage)
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": 1e6}, index=idx)


@pytest.fixture
def cfg():
    c = vorsichtig(lade_config())
    c["ki"]["zugang"] = "api"  # die Claude-Tests hier prüfen den API-Weg mit gefälschten Antworten
    return c


KEINE_NEWS = {"anzahl": 0, "stimmung": 0.0, "kritisch": False, "ereignis": False, "schlagzeilen": []}
AKTIE = {"symbol": "TEST.DE", "name": "Testfirma", "region": "DE", "suche": ["Testfirma"]}


# ---------------- Indikatoren ----------------
def test_rsi_steigend_ist_100():
    s = pd.Series(np.arange(1, 60, dtype=float))
    assert rsi(s).iloc[-1] == pytest.approx(100.0)


def test_atr_konstante_spanne():
    df = pd.DataFrame({"high": [11.0] * 40, "low": [9.0] * 40, "close": [10.0] * 40})
    assert atr(df).iloc[-1] == pytest.approx(2.0)


# ---------------- Daten & Feeds ----------------
def test_parse_yahoo_chart():
    ts = [1764576000 + i * 86400 for i in range(3)]
    daten = {"chart": {"error": None, "result": [{
        "meta": {"exchangeTimezoneName": "Europe/Berlin"},
        "timestamp": ts,
        "indicators": {
            "quote": [{"open": [10, 11, None], "high": [11, 12, None], "low": [9, 10, None],
                       "close": [10.5, 11.5, None], "volume": [100, 200, None]}],
            "adjclose": [{"adjclose": [5.25, 5.75, None]}],
        }}]}}
    df = parse_yahoo_chart(daten)
    assert len(df) == 2
    assert df["close"].iloc[0] == pytest.approx(5.25)   # um Dividenden/Splits bereinigt
    assert df["open"].iloc[0] == pytest.approx(5.0)


def test_parse_google_news_rss():
    xml = """<?xml version="1.0"?><rss version="2.0"><channel>
      <item><title>SAP hebt Prognose an - Handelsblatt</title><link>https://x/1</link>
      <pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate><source url="https://hb">Handelsblatt</source></item>
      <item><title>Apple beats estimates &amp; raises guidance</title><link>https://x/2</link>
      <pubDate>Tue, 08 Dec 2026 11:00:00 +0000</pubDate></item>
    </channel></rss>"""
    m = parse_rss(xml, "Feed")
    assert m[0].titel == "SAP hebt Prognose an" and m[0].quelle == "Handelsblatt"
    assert m[1].titel == "Apple beats estimates & raises guidance" and m[1].quelle == "Feed"
    assert m[0].zeit == datetime(2026, 12, 8, 10, tzinfo=timezone.utc)


def test_namenszuordnung():
    assert _passt("Meta stellt neue KI vor", ["Meta"])
    assert not _passt("Metallpreise steigen", ["Meta"])
    assert not _passt("meta-analysis shows", ["Meta"])
    assert _passt("Kursziel für SAP erhöht", ["SAP"])


# ---------------- Stimmung ----------------
def test_stimmung_wortliste():
    assert bewerte_titel("Apple beats estimates, raises guidance").stimmung > 0.6
    b = bewerte_titel("Gewinnwarnung: Testfirma senkt Prognose")
    assert b.stimmung < -0.8 and b.kritisch
    assert bewerte_titel("Analyst upgraded the stock").stimmung == pytest.approx(bewerte_titel("Analyst upgrade").stimmung)
    assert bewerte_titel("Testfirma legt am Donnerstag Zahlen vor").ereignis
    assert not bewerte_titel("Testfirma earnings beat").ereignis
    assert bewerte_titel("Kein Kurssturz trotz Zöllen").stimmung > bewerte_titel("Kurssturz wegen Zöllen").stimmung


# ---------------- Risiko ----------------
def test_long_position_regeln(cfg):
    p = berechne_position("LONG", kurs=100, atr=2, konfidenz=1.0, cfg=cfg)
    assert p.produkt == "Knock-out"
    assert p.ko_schwelle < p.stop < p.kurs < p.ziel           # Stop liegt VOR der KO-Schwelle
    assert p.hebel <= cfg["konto"]["max_hebel"]
    assert (p.kurs - p.ko_schwelle) / p.kurs >= cfg["risiko"]["min_ko_abstand"] - 1e-9
    kap = cfg["konto"]["kapital_eur"]
    assert p.einsatz_eur <= kap * cfg["konto"]["max_totalverlust_pro_position"]
    assert p.verlust_bei_stop_eur <= kap * cfg["konto"]["risiko_pro_trade"] + 2 * cfg["konto"]["gebuehr_pro_order_eur"] + 0.01


def test_short_position_spiegelbildlich(cfg):
    p = berechne_position("SHORT", kurs=100, atr=2, konfidenz=0.5, cfg=cfg)
    assert p.ziel < p.kurs < p.stop < p.ko_schwelle


def test_zu_volatil_fuer_hebel(cfg):
    # ATR 20 %: KO müsste > 70 % entfernt sein -> Hebel < 2 -> kein sinnvoller Knock-out
    assert berechne_position("SHORT", kurs=100, atr=20, konfidenz=1.0, cfg=cfg) is None
    p = berechne_position("LONG", kurs=100, atr=20, konfidenz=1.0, cfg=cfg)
    assert p.produkt == "Aktie direkt" and p.hebel == 1.0


# ---------------- Signale ----------------
def test_aufwaertstrend_ergibt_long(cfg):
    ind = berechne_alle(kunstkurs(drift=0.002, seed=3))
    sig = bewerte_aktie(AKTIE, ind, KEINE_NEWS, markt=0.75, vix=15.0, cfg=cfg)
    assert sig.aktion == "LONG", sig.als_dict()
    assert sig.position and sig.position.hebel >= cfg["konto"]["min_hebel"]


def test_abwaertstrend_ergibt_short(cfg):
    ind = berechne_alle(kunstkurs(drift=-0.002, seed=4))
    sig = bewerte_aktie(AKTIE, ind, KEINE_NEWS, markt=-0.5, vix=25.0, cfg=cfg)
    assert sig.aktion == "SHORT", sig.als_dict()


def test_kritische_news_blockieren_long(cfg):
    ind = berechne_alle(kunstkurs(drift=0.002, seed=3))
    news = dict(KEINE_NEWS, anzahl=2, stimmung=-0.2, kritisch=True)
    sig = bewerte_aktie(AKTIE, ind, news, markt=0.75, vix=15.0, cfg=cfg)
    assert sig.aktion == "ABWARTEN" and "Kritische" in sig.warnungen[0]


def test_termin_fuehrt_zu_abwarten(cfg):
    ind = berechne_alle(kunstkurs(drift=0.002, seed=3))
    sig = bewerte_aktie(AKTIE, ind, dict(KEINE_NEWS, ereignis=True), markt=0.75, vix=15.0, cfg=cfg)
    assert sig.aktion == "ABWARTEN"
    nur_zahlen = dict(KEINE_NEWS, ereignis=True, nur_zahlen=True)  # „Meta to report …“ in einer Schlagzeile
    assert bewerte_aktie(AKTIE, ind, nur_zahlen, markt=0.75, vix=15.0, cfg=cfg).aktion == "ABWARTEN", "ohne Kalender lieber vorsichtig"
    assert bewerte_aktie(AKTIE, ind, nur_zahlen, markt=0.75, vix=15.0, cfg=cfg, kalender=Kalender([], "")).aktion == "ABWARTEN", "Abruf fehlgeschlagen"
    kalender = Kalender([Termin("2030-01-02", "makro", "Zinsentscheid")], "")
    assert bewerte_aktie(AKTIE, ind, nur_zahlen, markt=0.75, vix=15.0, cfg=cfg, kalender=kalender).aktion == "LONG", "der Kalender weiß es besser"
    assert bewerte_titel("Testfirma to report earnings on Thursday").nur_zahlen and not bewerte_titel("Testfirma awaits FDA decision").nur_zahlen


def test_seitwaerts_ergibt_abwarten(cfg):
    # Kurs pendelt zufällig um 100, ohne Trend
    rng = np.random.default_rng(5)
    close = 100 * np.exp(rng.normal(0, 0.01, 600))
    df = kunstkurs(0.0, seed=5)
    df["close"] = close
    df["open"] = np.r_[100, close[:-1]]
    df["high"] = np.maximum(df["open"], df["close"]) * 1.005
    df["low"] = np.minimum(df["open"], df["close"]) * 0.995
    sig = bewerte_aktie(AKTIE, berechne_alle(df), KEINE_NEWS, markt=0.0, vix=20.0, cfg=cfg)
    assert sig.aktion == "ABWARTEN" and abs(sig.score) < 0.25, sig.als_dict()


def test_zu_kurze_historie(cfg):
    ind = berechne_alle(kunstkurs(drift=0.002, tage=100))
    assert bewerte_aktie(AKTIE, ind, KEINE_NEWS, 0.0, None, cfg).aktion == "ABWARTEN"


def test_news_wortliste_zusammenfassung():
    jetzt = datetime.now(timezone.utc)
    m = [Meldung("Testfirma hebt Prognose an", "l", "Q", jetzt - timedelta(hours=2)),
         Meldung("Testfirma übertrifft Erwartungen", "l", "Q", jetzt - timedelta(hours=5)),
         Meldung("Testfirma Aktie steigt", "l", "Q", jetzt - timedelta(hours=30))]
    n = news_zusammenfassen(AKTIE, m, None, 24)
    assert n["quelle"] == "wortliste" and n["stimmung"] > 0.5 and not n["kritisch"]


# ---------------- Claude (gemockt, kein echter Aufruf) ----------------
def test_claude_antwort_wird_verarbeitet(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    analyse = claude_news.ClaudeAnalyse(cfg)
    antwort_json = {"stimmung": "stark_negativ", "auswirkung": "hoch", "kritisch": True,
                    "ereignis_risiko": False, "zusammenfassung": "Gewinnwarnung.", "relevante_ids": ["a", "b"]}
    aufrufe = []

    def create(**kw):
        aufrufe.append(kw)
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text=json.dumps(antwort_json))])

    import anthropic
    analyse.ki.aktiv = True
    analyse.ki._anthropic = anthropic
    analyse.ki._client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    jetzt = datetime.now(timezone.utc)
    meld = [Meldung("Testfirma: Gewinnwarnung", "l", "Q", jetzt), Meldung("Testfirma bricht ein", "l", "Q", jetzt)]
    n = news_zusammenfassen(AKTIE, meld, analyse, 24)
    assert n["quelle"] == "claude" and n["stimmung"] == pytest.approx(-1.0) and n["kritisch"]
    kw = aufrufe[0]
    assert kw["model"] == cfg["ki"]["modell"]
    assert kw["fallbacks"] == "default" and kw["betas"]
    assert kw["output_config"]["format"]["type"] == "json_schema"
    # Zweiter Aufruf mit denselben Meldungen kommt aus dem Cache
    news_zusammenfassen(AKTIE, meld, analyse, 24)
    assert len(aufrufe) == 1


def test_claude_ohne_zugangsdaten_faellt_zurueck(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "leer"))
    cfg["kostenlos"] = False  # hier geht es um fehlende Zugangsdaten
    analyse = claude_news.ClaudeAnalyse(cfg)
    m = [Meldung("Testfirma hebt Prognose an", "l", "Q", datetime.now(timezone.utc))]
    n = news_zusammenfassen(AKTIE, m, analyse, 24)
    assert n["quelle"] == "wortliste"
    assert analyse.hinweis and not analyse.aktiv


# ---------------- Backtest ----------------
def test_backtest_laeuft_und_knockout_bei_kursluecke(cfg):
    df = kunstkurs(drift=0.002, seed=3, tage=500)
    ind = berechne_alle(df)
    markt = pd.Series(0.75, index=ind.index)
    trades = simuliere({"T": ind}, {"T": markt}, None, cfg)
    assert trades, "Im Aufwärtstrend sollte es Trades geben"
    assert all(t.richtung == "LONG" for t in trades)
    assert all(t.rendite_zert >= -1.01 for t in trades)
    k = kennzahlen(trades, ind.index[0], ind.index[-1])
    assert k["trades"] == len(trades)

    # Crash-Tag einbauen: Eröffnung 40 % tiefer -> Knock-out (Totalverlust)
    erster = trades[0]
    df2 = df.copy()
    pos = df2.index.get_loc(erster.einstieg_datum) + 1
    df2.iloc[pos:, :4] = df2.iloc[pos:, :4] * 0.3  # -70 %: über jede erlaubte KO-Schwelle hinweg
    t2 = simuliere({"T": berechne_alle(df2)}, {"T": markt}, None, cfg)
    ko = [t for t in t2 if t.einstieg_datum == erster.einstieg_datum][0]
    assert ko.grund == "knockout" and ko.rendite_zert < -1.0 + 1e-9


def test_marktscore_grenzen(cfg):
    ind = berechne_alle(kunstkurs(drift=0.001))
    vix = pd.Series(np.linspace(10, 50, len(ind)), index=ind.index)
    s = markt_scores(ind, vix, cfg)
    assert s.dropna().between(-1, 1).all()


# ---------------- Ende-zu-Ende ----------------
def test_tageslauf_ende_zu_ende(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    kurse = tmp_path / "data" / "kurse"
    kurse.mkdir(parents=True)
    for i, sym in enumerate(["IDX_GDAXI", "IDX_GSPC", "SAP.DE", "NVDA", "BAYN.DE"]):
        drift = {"BAYN.DE": -0.003, "NVDA": 0.002, "IDX_GDAXI": -0.0005}.get(sym, 0.0008)
        kunstkurs(drift, seed=10 + i).rename_axis("date").to_csv(kurse / f"{sym}.csv")
    vix = kunstkurs(0.0, vola=0.01, seed=99, start=16)
    vix.rename_axis("date").to_csv(kurse / "IDX_VIX.csv")

    # Termine ohne Netzwerk: Bayer-Zahlen übermorgen (kürzere Haltedauer), Fed-Termin morgen
    from signal_system import tageslauf
    from signal_system.kalender import Kalender, Termin
    heute = pd.Timestamp.now(tz="Europe/Berlin").normalize().tz_localize(None)  # wie das Programm
    if heute.weekday() >= 5:
        pytest.skip("Handelstage-Zählung ab Wochenende weicht ab – Test läuft nur werktags")
    in_tagen = lambda n: (heute + pd.offsets.BDay(n)).date().isoformat()  # noqa: E731
    kal = Kalender([Termin(in_tagen(4), "zahlen", "Quartalszahlen", "BAYN.DE", zusatz="vor Börsenöffnung"),
                    Termin(in_tagen(1), "makro", "Fed-Zinsentscheid", zeit=f"{in_tagen(1)}T20:00:00+01:00")], "")
    monkeypatch.setattr(tageslauf, "lade_kalender", lambda *a, **k: kal)

    import run_daily
    rc = run_daily.main(["--ohne-news", "--kein-telegram", "--nur", "SAP.DE", "NVDA", "BAYN.DE"])
    assert rc == 0
    aus = tmp_path / "ausgabe"
    daten = json.loads((aus / "aktuell.json").read_text(encoding="utf-8"))
    aktionen = {s["symbol"]: s["aktion"] for s in daten["signale"]}
    assert aktionen["NVDA"] == "LONG" and aktionen["BAYN.DE"] == "SHORT"
    html = (aus / "aktuell.html").read_text(encoding="utf-8")
    assert "Knock-out" in html and "$" in html and "Keine Anlageberatung" in html
    assert "Risiko" in html and "/10" in html and "Quartalszahlen Bayer" in html and "Fed-Zinsentscheid" in html
    bayer = next(s for s in daten["signale"] if s["symbol"] == "BAYN.DE")
    assert bayer["position"]["haltetage"] == 3, "Zahlen in 4 Handelstagen -> spätestens nach 3 Tagen raus"
    assert bayer["naechste_zahlen"].endswith("Quartalszahlen (vor Börsenöffnung)")
