"""Tests der Bausteine: Kalender, Risikomodell, Quellen (Finnhub/X), KI-Recherche,
Papierdepot, Live-Logik, Telegram. Kein Netzwerk – alle Antworten sind gefälscht."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hilfen import BERLIN, FakeAntwort, kunstkurs, tagesbalken, vorsichtig  # noqa: E402
from signal_system import kalender as kalender_mod  # noqa: E402
from signal_system import quellen  # noqa: E402
from signal_system.config import lade_config  # noqa: E402
from signal_system.indicators import berechne_alle  # noqa: E402
from signal_system.intraday import kennzahlen  # noqa: E402
from signal_system.kalender import Kalender, Termin, handelstage_bis  # noqa: E402
from signal_system.ki import KI  # noqa: E402
from signal_system.live_logik import einstiegsfenster, markt_offen, pruefe_einstieg, pruefe_position  # noqa: E402
from signal_system.notify import _stuecke  # noqa: E402
from signal_system.papierdepot import Papierdepot, PapierTrade  # noqa: E402
from signal_system.risikomodell import barriere_formel, barriere_historisch, bewerte_risiko, klumpenrisiko  # noqa: E402
from signal_system.risk import berechne_position, skaliere_position  # noqa: E402
from signal_system.tiefenanalyse import tiefenanalyse  # noqa: E402


@pytest.fixture
def cfg():
    c = vorsichtig(lade_config())
    c["ki"]["modus"], c["ki"]["zugang"] = "aus", "api"
    return c


@pytest.fixture
def ordner(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    return tmp_path


# ---------------------------------------------------------------- Kalender
def test_kalender_quellen_und_regeln(cfg, ordner, monkeypatch):
    def fake_get(url, params=None, headers=None, timeout=None):
        if "nasdaq" in url:
            zeilen = [{"symbol": "NVDA", "time": "time-after-hours"}, {"symbol": "XYZ"}] \
                if params["date"] == "2026-12-10" else []
            return FakeAntwort(200, {"data": {"rows": zeilen}})
        if "thisweek" in url:
            return FakeAntwort(200, [
                {"title": "CPI m/m", "country": "USD", "date": "2026-12-10T08:30:00-05:00", "impact": "High",
                 "forecast": "0.3%", "previous": "-215.5K"},
                {"title": "Crude Oil Inventories", "country": "USD", "date": "2026-12-10T10:30:00-05:00", "impact": "Low"},
                {"title": "Main Refinancing Rate", "country": "EUR", "date": "2026-12-11T08:15:00-05:00", "impact": "High"},
                {"title": "Old", "country": "USD", "date": "2026-12-01T08:30:00-05:00", "impact": "High"},
            ])
        return FakeAntwort(404, None)

    monkeypatch.setattr(kalender_mod.requests, "get", fake_get)
    monkeypatch.setattr(kalender_mod, "_yfinance_zahlen", lambda *a: None)
    jetzt = datetime(2026, 12, 9, 8, 0, tzinfo=BERLIN)  # Mittwoch
    kal = Kalender.abrufen(cfg, jetzt)

    t = kal.naechste_zahlen("NVDA")
    assert t.datum == "2026-12-10" and t.zusatz == "nach Börsenschluss"
    assert t.kurz({"NVDA": "Nvidia"}) == "Do 10.12. Quartalszahlen Nvidia (nach Börsenschluss)"
    makro = kal.makro(date(2026, 12, 9), date(2026, 12, 12))
    assert [m.titel for m in makro] == ["USA: Inflationsdaten (CPI)", "EZB-Zinsentscheid"]
    assert "14:30" in makro[0].kurz() and "14:15" in makro[1].kurz()
    assert makro[0].zusatz == "Prognose 0,3 %, zuletzt −215,5 Tsd." and makro[1].zusatz == ""

    # Zahlen morgen = nächster Handelstag -> Sperre
    assert kal.zahlen_regel("NVDA", 10, date(2026, 12, 9))[0] == "sperre"
    # Zahlen in 5 Handelstagen -> Haltedauer kürzen
    kal2 = Kalender([Termin("2026-12-16", "zahlen", "Quartalszahlen", "SAP.DE")], jetzt.isoformat())
    assert kal2.zahlen_regel("SAP.DE", 10, date(2026, 12, 9)) [:2] == ("kuerzen", 4)
    assert kal2.zahlen_regel("SAP.DE", 3, date(2026, 12, 9))[0] == "frei"
    # Sperrzeit um Wirtschaftsdaten
    assert kal.makro_sperre(datetime(2026, 12, 10, 14, 10, tzinfo=BERLIN), 30) is not None
    assert kal.makro_sperre(datetime(2026, 12, 10, 13, 0, tzinfo=BERLIN), 30) is None
    assert handelstage_bis(date(2026, 12, 14), date(2026, 12, 11)) == 1  # Fr -> Mo
    assert handelstage_bis(date(2026, 12, 1), date(2026, 12, 9)) == -1


def test_kalender_cache_und_eigene_termine(cfg, ordner, monkeypatch):
    aufrufe = []
    monkeypatch.setattr(Kalender, "abrufen", classmethod(
        lambda cls, c, jetzt=None: aufrufe.append(1) or cls([Termin("2026-12-10", "zahlen", "Quartalszahlen", "NVDA")],
                                                              jetzt.isoformat())))
    cfg["termine"]["manuell"] = [{"datum": "2026-12-15", "symbol": "SAP.DE", "titel": "Quartalszahlen"},
                                 {"datum": "2026-12-01", "titel": "Vergangen"}]
    jetzt = datetime(2026, 12, 9, 8, 0, tzinfo=BERLIN)
    k1 = Kalender.lade(cfg, jetzt=jetzt)
    k2 = Kalender.lade(cfg, jetzt=jetzt + timedelta(hours=1))
    assert len(aufrufe) == 1, "zweiter Aufruf kommt aus dem Cache"
    assert k2.naechste_zahlen("SAP.DE").quelle == "eigene"
    assert all(t.titel != "Vergangen" for t in k2.termine)
    assert k1.naechste_zahlen("NVDA") is not None


# ---------------------------------------------------------------- Risikomodell
def test_barriere_wahrscheinlichkeiten():
    nah, fern = barriere_formel(0.05, 0.02, 10, "LONG"), barriere_formel(0.20, 0.02, 10, "LONG")
    assert 0 < fern < nah < 1
    assert barriere_formel(0.20, 0.02, 20, "LONG") > fern  # länger halten = riskanter
    assert barriere_formel(1.0, 0.02, 10, "LONG") == 0.0
    assert barriere_formel(0.0, 0.02, 10, "SHORT") == 1.0
    ind = berechne_alle(kunstkurs(0.0, vola=0.02, tage=800, seed=5))
    h_nah = barriere_historisch(ind, 0.05, 10, "LONG")
    h_fern = barriere_historisch(ind, 0.25, 10, "LONG")
    assert h_nah is not None and h_fern is not None and h_fern < h_nah


def test_risiko_score_reagiert_auf_termine_und_news(cfg):
    ind = berechne_alle(kunstkurs(0.001, seed=2))
    basis = bewerte_risiko(ind, "LONG", 0.25, 0.05, 10, 3.0, cfg=cfg)
    mit_zahlen = bewerte_risiko(ind, "LONG", 0.25, 0.05, 10, 3.0, zahlen_status="sperre", zahlen_text="Do", cfg=cfg)
    mit_news = bewerte_risiko(ind, "LONG", 0.25, 0.05, 10, 3.0, news={"kritisch": True, "stimmung": -0.8}, cfg=cfg)
    panik = bewerte_risiko(ind, "LONG", 0.25, 0.05, 10, 3.0, vix=35, vix_5t_aenderung=0.3, cfg=cfg)
    assert 1 <= basis.score <= 10 and basis.ko_wahrscheinlichkeit is not None
    assert mit_zahlen.score == min(10, basis.score + 3)
    assert mit_news.score == min(10, basis.score + 3)  # kritisch +2, gegen die Richtung +1
    assert panik.score == min(10, basis.score + 3)
    assert any("Quartalszahlen" in f for f in mit_zahlen.faktoren)


def test_klumpenrisiko_findet_gleichlaeufer():
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2026-01-01", periods=80)
    a = pd.Series(rng.normal(0, 0.01, 80), index=idx)
    b = a + pd.Series(rng.normal(0, 0.002, 80), index=idx)  # fast gleich
    c = pd.Series(rng.normal(0, 0.01, 80), index=idx)       # unabhängig
    ergebnis = klumpenrisiko({"A": a, "B": b, "C": c}, {"A": "LONG", "B": "LONG", "C": "LONG"}, 0.7)
    assert list(ergebnis) == ["B"] and ergebnis["B"][0] == "A"
    # Gegenläufige Richtungen sind kein Klumpen
    assert klumpenrisiko({"A": a, "B": b}, {"A": "LONG", "B": "SHORT"}, 0.7) == {}


def test_position_verkleinern(cfg):
    pos = berechne_position("LONG", 100.0, 2.0, 0.8, cfg)
    vorher = pos.einsatz_eur
    skaliere_position(pos, 0.5, cfg)
    assert pos.einsatz_eur <= vorher / 2 and pos.einsatz_eur % 10 == 0
    assert pos.max_verlust_eur == pytest.approx(pos.einsatz_eur + 2 * cfg["konto"]["gebuehr_pro_order_eur"])


# ---------------------------------------------------------------- Quellen
def test_finnhub_nachrichten(cfg, ordner, monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "test")
    ts = int(datetime.now(timezone.utc).timestamp())

    def fake_get(url, params=None, timeout=None, **kw):
        assert params["token"] == "test"
        if url.endswith("/news"):
            return FakeAntwort(200, [{"headline": "Fed signals pause", "datetime": ts, "url": "u", "source": "Reuters"}])
        if params.get("symbol") == "NVDA":
            return FakeAntwort(200, [{"headline": "Nvidia beats estimates", "datetime": ts, "url": "u2", "source": "CNBC"},
                                     {"headline": "", "datetime": ts}])
        return FakeAntwort(200, [])

    monkeypatch.setattr(quellen.requests, "get", fake_get)
    ergebnis = quellen.finnhub_nachrichten(cfg)
    assert ("Fed signals pause", None) in [(m.titel, s) for m, s in ergebnis]
    assert ("Nvidia beats estimates", "NVDA") in [(m.titel, s) for m, s in ergebnis]
    assert all(m.titel for m, _ in ergebnis)


def test_x_nachrichten_budget_tempo_und_since_id(cfg, ordner, monkeypatch):
    monkeypatch.setenv("X_BEARER_TOKEN", "test")
    cfg["kostenlos"] = False  # X nur außerhalb des Kostenlos-Modus
    cfg["x"]["tagesbudget_posts"] = 400
    abrufe = []

    def fake_get(url, params=None, headers=None, timeout=None):
        abrufe.append(params)
        n = len(abrufe)
        daten = [{"id": f"{n}01", "text": "*NVIDIA SAID TO WIN DEAL $NVDA https://t.co/x", "author_id": "1",
                  "created_at": "2026-12-09T14:00:00.000Z"},
                 {"id": f"{n}02", "text": "*SAP RAISES OUTLOOK $SAP", "author_id": "1",
                  "created_at": "2026-12-09T14:01:00.000Z"}]
        daten += [{"id": f"{n}{i:02d}", "text": f"Markt Meldung {i}", "author_id": "1"}
                  for i in range(3, params["max_results"] + 1)]  # volle Seite
        return FakeAntwort(200, {"data": daten, "includes": {"users": [{"id": "1", "username": "DeItaone"}]},
                                 "meta": {"newest_id": f"{n}99"}})

    monkeypatch.setattr(quellen.requests, "get", fake_get)
    t0 = datetime(2026, 12, 9, 10, 0, tzinfo=BERLIN)
    meldungen, hinweis = quellen.x_nachrichten(cfg, t0)
    zuordnung = {s for _, s in meldungen if s}
    assert zuordnung == {"NVDA", "SAP.DE"}, "Cashtags werden der Watchlist zugeordnet (auch .DE)"
    assert meldungen[0][0].titel == "NVIDIA SAID TO WIN DEAL $NVDA" and meldungen[0][0].quelle == "X @DeItaone"
    assert "start_time" in abrufe[0] and abrufe[0]["max_results"] == 20 and hinweis is None
    # Tempo: 380 Beiträge übrig, 20 pro Abruf, 12 Stunden bis 22 Uhr -> etwa alle 38 Minuten
    assert quellen.x_nachrichten(cfg, t0 + timedelta(minutes=10)) == ([], None) and len(abrufe) == 1
    quellen.x_nachrichten(cfg, t0 + timedelta(minutes=40))
    assert len(abrufe) == 2 and abrufe[1]["since_id"] == "199" and "start_time" not in abrufe[1]
    # Budget fast aufgebraucht -> weniger als eine Mindestseite (10) übrig -> X pausiert bis morgen
    z = json.loads((ordner / "data" / "x_zustand.json").read_text())
    z["gelesen"] = 395
    (ordner / "data" / "x_zustand.json").write_text(json.dumps(z))
    _, hinweis = quellen.x_nachrichten(cfg, t0 + timedelta(hours=11))
    assert len(abrufe) == 2 and "Tagesbudget" in hinweis
    # Neuer Tag: Budget wieder frei
    quellen.x_nachrichten(cfg, t0 + timedelta(days=1))
    assert len(abrufe) == 3


def test_x_tempo_rechnung():
    jetzt = datetime(2026, 12, 9, 10, 0, tzinfo=BERLIN)
    # Noch kein Abruf heute: Annahme 10 Beiträge pro Abruf, 300 Budget -> 30 Abrufe in 720 Minuten
    assert quellen.x_takt_minuten({"gelesen": 0, "abrufe": 0}, 300, jetzt) == pytest.approx(24.0)
    # Ruhige Konten (3 Beiträge pro Abruf) -> darf öfter, aber nie schneller als das Minimum
    assert quellen.x_takt_minuten({"gelesen": 30, "abrufe": 10}, 3000, jetzt) == 5.0


def test_kostenlos_modus_sperrt_api_und_x(ordner, monkeypatch):
    from signal_system.config import kostenlos
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("X_BEARER_TOKEN", "test")
    monkeypatch.setattr(quellen.requests, "get", lambda *a, **k: pytest.fail("X darf nicht abgerufen werden"))
    c = vorsichtig(lade_config())
    assert c["kostenlos"] is True and kostenlos(c), "Auslieferung: kostenlos"
    c["ki"]["zugang"], c["ki"]["modus"] = "api", "an"  # selbst erzwungen: keine Anfrage, kein Fehler
    ki = KI(c)
    assert not ki.aktiv and not ki.verfuegbar() and ki._client is None and "Kostenlos-Modus" in ki.hinweis
    assert ki.anfrage(max_tokens=10, messages=[]) is None
    assert not quellen.x_aktiv(c) and quellen.x_nachrichten(c) == ([], None)
    assert kostenlos({}) and not kostenlos({"kostenlos": False}) and not kostenlos({"kostenlos": "nein"})
    c["kostenlos"], c["ki"]["modus"] = False, "auto"
    assert KI(c).aktiv and quellen.x_aktiv(c), "nur mit kostenlos: false freigeschaltet"


def test_x_ohne_token_inaktiv(cfg, ordner, monkeypatch):
    monkeypatch.delenv("X_BEARER_TOKEN", raising=False)
    assert quellen.x_nachrichten(cfg) == ([], None)


# ---------------------------------------------------------------- KI-Recherche (gefälscht)
def _ki_mit(antworten: list, cfg: dict) -> tuple[KI, list]:
    import anthropic
    ki = KI(cfg)
    ki.aktiv, ki._anthropic, ki.hinweis = True, anthropic, None
    aufrufe = []

    def create(**kw):
        aufrufe.append(json.loads(json.dumps(kw, default=lambda o: "<obj>")))
        return antworten.pop(0)

    ki._client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    return ki, aufrufe


def _usage(suchen=0):
    return SimpleNamespace(input_tokens=10_000, output_tokens=1_000, cache_creation_input_tokens=0,
                           cache_read_input_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=suchen))


def test_tiefenanalyse_mit_pause_und_quellen(cfg, ordner):
    pausiert = SimpleNamespace(stop_reason="pause_turn", container=None, usage=_usage(2), content=[
        SimpleNamespace(type="server_tool_use", name="web_search", input={"query": "Nvidia news"}),
        SimpleNamespace(type="web_search_tool_result",
                        content=[SimpleNamespace(url="https://beispiel.de/a", title="Artikel A")]),
    ])
    urteil = {"urteil": "ABWARTEN", "risiko": "hoch", "naechster_termin": "Zahlen am 25.02.",
              "begruendung": "Zahlen stehen bevor.", "hauptrisiken": ["Kurslücke"]}
    fertig = SimpleNamespace(stop_reason="tool_use", container=None, usage=_usage(1), content=[
        SimpleNamespace(type="text", text="Kurz:", citations=[SimpleNamespace(url="https://beispiel.de/b", title="B")]),
        SimpleNamespace(type="tool_use", name="bewertung_abgeben", input=urteil, id="t1"),
    ])
    cfg["ki"]["modus"] = "auto"
    ki, aufrufe = _ki_mit([pausiert, fertig], cfg)
    signal = {"symbol": "NVDA", "name": "Nvidia", "aktion": "LONG", "kurs": 180.0, "score": 0.6, "waehrung": "$",
              "teil": {"trend": 0.8}, "position": {"hebel": 3.0, "ko_schwelle": 120.0, "stop": 170.0, "ziel": 200.0,
                                                   "haltetage": 10},
              "risiko_details": {"score": 4, "faktoren": []}, "news": {"schlagzeilen": []}}
    a = tiefenanalyse(ki, cfg, signal, "Do 10.12. Quartalszahlen")
    assert a["urteil"] == "ABWARTEN" and a["risiko"] == "hoch"
    assert [q["url"] for q in a["quellen"]] == ["https://beispiel.de/b", "https://beispiel.de/a"]
    assert len(aufrufe) == 2
    # Fortsetzung nach pause_turn: Antwort des Assistenten wird mitgeschickt
    assert aufrufe[1]["messages"][-1]["role"] == "assistant"
    assert aufrufe[0]["model"] == cfg["ki"]["modell"] and aufrufe[0]["fallbacks"] == "default"
    assert any(t.get("type") == "web_search_20260318" for t in aufrufe[0]["tools"])
    # Kosten: 2 x (10k Eingabe, 1k Ausgabe) + 3 Websuchen
    kosten = ki.kosten_heute()
    assert kosten == pytest.approx(2 * (10_000 * 4e-6 + 1_000 * 20e-6) + 3 * 0.01)
    # Zweiter Aufruf am selben Tag kommt aus dem Cache (keine neuen Aufrufe)
    assert tiefenanalyse(ki, cfg, signal, "")["urteil"] == "ABWARTEN" and len(aufrufe) == 2


def test_ki_budget_stoppt_aufrufe(cfg, ordner):
    cfg["ki"]["modus"] = "auto"
    cfg["ki"]["tagesbudget_usd"] = 0.01
    antwort = SimpleNamespace(stop_reason="end_turn", usage=_usage(0), content=[])
    ki, aufrufe = _ki_mit([antwort, antwort], cfg)
    assert ki.anfrage(max_tokens=10, messages=[]) is not None
    assert ki.anfrage(max_tokens=10, messages=[]) is None and "Tagesbudget" in ki.hinweis
    assert len(aufrufe) == 1


# ---------------------------------------------------------------- Papierdepot
def _trade(**kw) -> PapierTrade:
    werte = dict(id="X", symbol="NVDA", name="Nvidia", richtung="LONG", region="US", waehrung="$", einstieg=100.0,
                 zeit="2026-12-09T16:30+01:00", hebel=4.0, ko=75.0, stop=95.0, stop_start=95.0, ziel=110.0,
                 einsatz=400.0, haltetage=10)
    werte.update(kw)
    return PapierTrade(**werte)


def test_papierdepot_rendite_und_bilanz(cfg, ordner):
    jetzt = datetime(2026, 12, 9, 20, 0, tzinfo=BERLIN)
    t = _trade()
    # +5 % Aktie, Hebel 4 -> +20 % minus Spread 0,4 % minus Haltekosten 1 Tag
    assert Papierdepot.rendite(t, 105.0, jetzt, cfg) == pytest.approx(0.2 - 0.004 - 3 * 0.07 / 365)
    assert Papierdepot.rendite(t, 50.0, jetzt, cfg) == -1.0
    kurz = _trade(richtung="SHORT", ko=125.0, stop=105.0, stop_start=105.0, ziel=90.0)
    assert Papierdepot.rendite(kurz, 95.0, jetzt, cfg) > 0
    d = Papierdepot.lade()
    d.trades += [t, kurz, _trade(id="Y", symbol="SAP.DE")]
    d.schliessen(t, 110.0, "ziel", jetzt, cfg)
    d.schliessen(kurz, 105.0, "stop", jetzt, cfg)
    d.speichern()
    d2 = Papierdepot.lade()
    b = d2.bilanz(cfg=cfg, jetzt=jetzt)
    assert b["trades"] == 2 and b["gewinner"] == 1 and b["offen"] == 1
    assert d2.trades[0].ergebnis_eur == pytest.approx(400 * d2.trades[0].rendite - 2.0)


# ---------------------------------------------------------------- Live-Logik
def _ik(**kw):
    werte = dict(kurs=102.0, vwap=101.0, or_hoch=101.5, or_tief=99.0, or_fertig=True, ema9=101.8, ema21=101.2,
                 rel_vol=1.6, veraenderung=0.01)
    werte.update(kw)
    return werte


def test_einstieg_bedingungen(cfg):
    ok, erfuellt, fehlt = pruefe_einstieg("LONG", _ik(), atr_tag=3.0, markt_ik={"veraenderung": 0.002}, cfg=cfg)
    assert ok and not fehlt and any("Ausbruch" in e for e in erfuellt)
    assert not pruefe_einstieg("LONG", _ik(or_fertig=False), 3.0, None, cfg)[0]
    assert not pruefe_einstieg("LONG", _ik(kurs=100.5), 3.0, None, cfg)[0]                 # kein Ausbruch
    assert not pruefe_einstieg("LONG", _ik(), 3.0, {"veraenderung": -0.01}, cfg)[0]          # Markt dagegen
    assert not pruefe_einstieg("LONG", _ik(kurs=106.0, or_hoch=105.0), 3.0, None, cfg)[0]    # überdehnt
    assert not pruefe_einstieg("LONG", _ik(rel_vol=1.1), 3.0, None, cfg, kandidat=True)[0]   # Kandidat ohne Volumen
    short = _ik(kurs=98.0, vwap=99.0, or_hoch=101.0, or_tief=98.5, ema9=98.4, ema21=99.0)
    assert pruefe_einstieg("SHORT", short, 3.0, {"veraenderung": -0.002}, cfg)[0]


def test_handelszeiten():
    mi_10 = datetime(2026, 12, 9, 10, 0, tzinfo=BERLIN)
    assert markt_offen("DE", mi_10) and not markt_offen("US", mi_10)
    assert einstiegsfenster("DE", mi_10) and not einstiegsfenster("DE", mi_10.replace(hour=9, minute=15))
    assert einstiegsfenster("US", datetime(2026, 12, 9, 16, 5, tzinfo=BERLIN))
    assert not markt_offen("DE", datetime(2026, 12, 12, 10, 0, tzinfo=BERLIN))  # Samstag


def _kerzen(zeilen: list[tuple]) -> pd.DataFrame:
    idx = [z[0] for z in zeilen]
    return pd.DataFrame([z[1:] for z in zeilen], columns=["open", "high", "low", "close"], index=idx)


def test_position_stop_ziel_knockout_einstand(cfg):
    t0 = datetime(2026, 12, 9, 16, 30, tzinfo=BERLIN)
    k = lambda i, o, h, l, c: (t0 + timedelta(minutes=5 * i), o, h, l, c)  # noqa: E731
    # Stop
    ev = pruefe_position(_trade(), _kerzen([k(1, 100, 101, 99, 100), k(2, 100, 100, 94, 95)]), t0, cfg=cfg)
    assert ev[-1][0] == "stop" and ev[-1][1] == 95.0
    # Ziel
    ev = pruefe_position(_trade(), _kerzen([k(1, 100, 111, 99.5, 110)]), t0, cfg=cfg)
    assert ev[-1][0] == "ziel"
    # Kurslücke unter die KO-Schwelle
    ev = pruefe_position(_trade(), _kerzen([k(1, 70, 72, 69, 71)]), t0, cfg=cfg)
    assert ev[-1][0] == "knockout"
    # +1R -> Stop auf Einstand, danach Rückfall auf Einstand = Stop ohne Verlust
    t = _trade()
    ev = pruefe_position(t, _kerzen([k(1, 100, 105.5, 100, 105), k(2, 105, 105, 99.5, 99.8)]), t0, cfg=cfg)
    assert [e[0] for e in ev] == ["einstand", "stop"] and t.stop == 100.0 and ev[-1][1] == 100.0


def test_position_haltedauer_und_zahlen(cfg):
    spaet = datetime(2026, 12, 9, 21, 30, tzinfo=BERLIN)  # US-Schlussphase
    kerzen = _kerzen([(spaet - timedelta(minutes=5), 100, 100.5, 99.8, 100.2)])
    alt = _trade(zeit="2026-11-24T16:30+01:00", haltetage=10)
    assert pruefe_position(alt, kerzen, spaet, cfg=cfg)[-1][0] == "zeit"
    kal = Kalender([Termin("2026-12-10", "zahlen", "Quartalszahlen", "NVDA", zusatz="vor Börsenöffnung")], "")
    ev = pruefe_position(_trade(), kerzen, spaet, kalender=kal, cfg=cfg)
    assert ev[-1][0] == "zahlen"
    assert pruefe_position(_trade(), kerzen, spaet, news_gegen=True, cfg=cfg)[-1][0] == "news"
    assert pruefe_position(_trade(), kerzen.iloc[:0], spaet, news_gegen=True, cfg=cfg) == []


def test_intraday_kennzahlen():
    tag = datetime(2026, 12, 9)
    vortag = tagesbalken(tag - timedelta(days=1), "09:30", 78, [100.0] * 78, volumen=1000)
    preise = [100, 100.4, 99.8, 100.2, 100.1, 100.3] + [100.4 + 0.1 * i for i in range(10)]
    heute = tagesbalken(tag, "09:30", len(preise), preise, volumen=2000)
    df = pd.DataFrame([b[1:] for b in vortag + heute], columns=["open", "high", "low", "close", "volume"],
                      index=pd.DatetimeIndex([b[0] for b in vortag + heute]))
    ik = kennzahlen(df, {"vortag": 100.0})
    assert ik["datum"] == date(2026, 12, 9) and ik["or_fertig"] and ik["balken"] == len(preise)
    assert ik["or_hoch"] == pytest.approx(100.4) and ik["kurs"] == pytest.approx(preise[-1])
    assert ik["ema9"] > ik["ema21"] and ik["kurs"] > ik["vwap"]
    assert ik["rel_vol"] == pytest.approx(2.0)


# ---------------------------------------------------------------- Telegram
def test_lange_nachrichten_werden_geteilt():
    text = "\n".join(f"Zeile {i} " + "x" * 50 for i in range(200))
    stuecke = _stuecke(text)
    assert all(len(s) <= 4000 for s in stuecke) and len(stuecke) > 1
    assert "".join(s.replace("\n", "") for s in stuecke) == text.replace("\n", "")


# ---------------------------------------------------------------- ntfy (Push-App)
def test_ntfy_thema_aus_config_und_umgebung(monkeypatch):
    from signal_system import notify
    cfg = {"benachrichtigung": {"ntfy_thema": " boersen-abc123 "}}
    monkeypatch.delenv("NTFY_THEMA")
    assert notify.ntfy_thema(cfg) == "boersen-abc123" and notify.ntfy_aktiv(cfg)
    assert notify.ntfy_server(cfg) == "https://ntfy.sh"
    assert notify.ntfy_thema({}) == "" and not notify.benachrichtigung_aktiv({})
    monkeypatch.setenv("NTFY_THEMA", "https://ntfy.sh/mein_thema/")  # ganze Adresse mitkopiert
    assert notify.ntfy_thema(cfg) == "mein_thema", "Umgebung hat Vorrang, Adresse stört nicht"
    monkeypatch.setenv("NTFY_THEMA", "kein gültiges Thema!")
    assert notify.ntfy_thema(cfg) == "" and notify.kanaele(cfg) == []
    assert notify.ntfy_thema({"benachrichtigung": {"ntfy_thema": "x"}}, umgebung={}) == "x"


def test_ntfy_stuecke_zaehlen_bytes():
    from signal_system.notify import _bytes, _stuecke_bytes
    absatz = "\n".join(f"🟢 Zeile {i}: " + "ä" * 20 for i in range(4))
    text = "\n\n".join([absatz] * 12)
    stuecke = _stuecke_bytes(text, grenze=400)
    assert len(stuecke) > 1 and all(_bytes(s) <= 400 for s in stuecke)
    assert "".join(stuecke).replace("\n", "") == text.replace("\n", ""), "nichts geht verloren"
    assert all(s.startswith("🟢 Zeile 0") for s in stuecke), "an Absätzen geteilt"
    riesig = "wort " * 300  # eine einzige lange Zeile
    teile = _stuecke_bytes(riesig.strip(), grenze=200)
    assert all(_bytes(t) <= 200 for t in teile) and " ".join(teile).split() == riesig.split()
    assert _stuecke_bytes("kurz") == ["kurz"]


def test_ntfy_senden(monkeypatch):
    from signal_system import notify
    monkeypatch.setenv("NTFY_THEMA", "boersen-test")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setattr(notify.time, "sleep", lambda s: None)
    posts, antworten = [], []

    def fake_post(url, json=None, timeout=None, **kw):
        posts.append((url, json))
        return antworten.pop(0) if antworten else FakeAntwort(200, {"id": "x"})

    monkeypatch.setattr(notify.requests, "post", fake_post)
    cfg = {}
    assert notify.sende("🟢 JETZT LONG: Nvidia (NVDA)\nKurs 180 $\nHebel ca. 4x", cfg)
    url, daten = posts[-1]
    assert url == "https://ntfy.sh" and daten["topic"] == "boersen-test"
    assert daten["title"] == "🟢 JETZT LONG: Nvidia (NVDA)" and daten["message"] == "Kurs 180 $\nHebel ca. 4x"
    assert daten["priority"] == 4, "Einstiege fallen auf"
    notify.sende("📰 News 10:15\n\n📰 SAP: neue Studie", cfg)
    assert posts[-1][1]["priority"] == 3 and posts[-1][1]["message"] == "📰 SAP: neue Studie"
    notify.sende("✅ Verbunden!", cfg)  # eine Zeile: ohne Überschrift
    assert "title" not in posts[-1][1] and posts[-1][1]["message"] == "✅ Verbunden!"

    posts.clear()
    lang = "📊 Börsen-Signale Mo 14.12.2026\n" + "\n\n".join("🟢 LONG Firma\n" + "x" * 300 for _ in range(30))
    assert notify.sende(lang, cfg)
    titel = [d["title"] for _, d in posts]
    assert len(posts) > 1 and titel[0].endswith(f"(1/{len(posts)})") and titel[-1].endswith(f"({len(posts)}/{len(posts)})")
    assert all(len(d["message"].encode()) <= notify.NTFY_GRENZE for _, d in posts)

    # Überlastet (429): einmal neu versuchen. Abgelehnt (400): nicht wiederholen, Warnung, False
    posts.clear()
    antworten[:] = [FakeAntwort(429), FakeAntwort(200)]
    assert notify.sende("Test", cfg) and len(posts) == 2
    posts.clear()
    antworten[:] = [FakeAntwort(400)]
    assert not notify.sende("Test", cfg) and len(posts) == 1
    # „Zu schnell“ (42901) geht vorbei. Ist aber das Tageslimit erreicht (42908), hilft auch Warten nicht
    posts.clear()
    antworten[:] = [FakeAntwort(429, {"code": 42901}), FakeAntwort(200)]
    vorher = notify.KONTINGENT.meldungen
    assert notify.sende("Test", cfg) and len(posts) == 2 and not notify.KONTINGENT.leer and notify.KONTINGENT.meldungen == vorher + 1
    posts.clear()
    antworten[:] = [FakeAntwort(429, {"code": 42908})]
    assert not notify.sende("Test", cfg) and len(posts) == 1 and notify.KONTINGENT.leer
    notify.KONTINGENT.leer = False

    def kein_netz(*a, **k):
        raise notify.requests.ConnectionError("weg")

    monkeypatch.setattr(notify.requests, "post", kein_netz)
    assert not notify.sende("Test", cfg)
    monkeypatch.setenv("NTFY_THEMA", "aus (Tests)")
    assert not notify.sende("Test", cfg), "nichts eingerichtet: False"


def test_ntfy_und_telegram_zusammen(monkeypatch):
    from signal_system import notify
    monkeypatch.setenv("NTFY_THEMA", "boersen-test")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    ziele = []
    monkeypatch.setattr(notify.requests, "post",
                        lambda url, **kw: ziele.append(url.split("/")[2]) or FakeAntwort(200, {"ok": True}))
    cfg = {"telegram": {"aktiv": "auto"}}
    assert notify.kanaele(cfg) == ["ntfy", "Telegram"]
    assert notify.empfaenger(cfg) == "ntfy:boersen-test|telegram:42"
    assert notify.sende("Hallo\nWelt", cfg) and ziele == ["ntfy.sh", "api.telegram.org"]


def test_bot_nur_eigener_chat(monkeypatch):
    from signal_system import notify, telegram_bot

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    gesendet = []

    def fake_post(url, timeout=None, json=None, **kw):
        methode = url.rsplit("/", 1)[-1]
        if methode == "getUpdates":
            assert json["offset"] == 7
            return FakeAntwort(200, {"ok": True, "result": [
                {"update_id": 7, "message": {"chat": {"id": 42}, "text": "/status"}},
                {"update_id": 8, "message": {"chat": {"id": 666}, "text": "/pause"}},
                {"update_id": 9, "message": {"chat": {"id": 42}, "text": "/aktie@MeinBot sap"}},
                {"update_id": 10, "message": {"chat": {"id": 42}, "text": "hallo"}},
            ]})
        gesendet.append((methode, json))
        return FakeAntwort(200, {"ok": True, "result": {}})

    monkeypatch.setattr(notify.requests, "post", fake_post)

    class Engine:
        cfg = {"telegram": {"aktiv": "auto"}}
        zustand = {"telegram_offset": 7, "befehle_gesetzt": False}
        befehle = []

        def befehl(self, name, arg=""):
            self.befehle.append((name, arg))
            return f"Antwort {name}"

        def senden(self, text):
            notify.sende_telegram(text, self.cfg)

        def speichern(self):
            pass

    e = Engine()
    assert telegram_bot.verarbeite(e) == 2
    assert e.befehle == [("status", ""), ("aktie", "sap")]
    assert e.zustand["telegram_offset"] == 11 and e.zustand["befehle_gesetzt"]
    texte = [j["text"] for m, j in gesendet if m == "sendMessage"]
    assert texte == ["Antwort status", "Antwort aktie"]
    assert all(j["chat_id"] == "42" for m, j in gesendet if m == "sendMessage")


def test_telegram_einrichten(tmp_path, monkeypatch):
    import telegram_einrichten as te
    from signal_system.telegram_bot import BEFEHLE

    token = "123456789:" + "A" * 35
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "env.beispiel").write_text("# Vorlage\nTELEGRAM_BOT_TOKEN=\nTELEGRAM_CHAT_ID=\n",
                                                     encoding="utf-8")
    (tmp_path / ".env").write_text("# meine Datei\nFINNHUB_API_KEY=abc\nTELEGRAM_CHAT_ID=1\n", encoding="utf-8")
    updates = [  # 1. Abruf: Gruppe (wird ignoriert) + fremde Person; 2. Abruf: du selbst
        [{"update_id": 5, "message": {"chat": {"id": -9, "type": "group"}, "text": "x"}},
         {"update_id": 6, "message": {"chat": {"id": 666, "type": "private", "first_name": "Fremd"}, "text": "hi"}}],
        [{"update_id": 7, "message": {"chat": {"id": 4711, "type": "private", "first_name": "Max"}, "text": "/start"}}],
    ]
    aufrufe = []

    def fake_api(tok, methode, http_timeout=20, **daten):
        aufrufe.append((methode, daten))
        assert tok == token or methode == "getMe"
        if methode == "getMe":
            return {"ok": True, "result": {"username": "mein_signal_bot"}} if tok == token else \
                {"ok": False, "description": "Unauthorized"}
        if methode == "getUpdates":
            return {"ok": True, "result": updates.pop(0) if updates and daten.get("timeout") else []}
        return {"ok": True, "result": True}

    monkeypatch.setattr(te, "api", fake_api)
    antworten = iter(["kein-token", "999999:" + "B" * 35, token, "n", ""])
    ausgaben = []
    rc = te.main(eingabe=lambda frage: next(antworten), ausgabe=ausgaben.append, projekt=tmp_path)
    assert rc == 0, ausgaben
    text = "\n".join(ausgaben)
    assert "sieht nicht wie ein Token aus" in text and "Unauthorized" in text and "@mein_signal_bot" in text
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert f"TELEGRAM_BOT_TOKEN={token}" in env and "TELEGRAM_CHAT_ID=4711" in env
    assert "FINNHUB_API_KEY=abc" in env and "# meine Datei" in env and "TELEGRAM_CHAT_ID=1\n" not in env
    gesendet = [d for m, d in aufrufe if m == "sendMessage"]
    assert len(gesendet) == 1 and gesendet[0]["chat_id"] == 4711, "nur an dich, nicht an Fremd"
    befehle = next(d for m, d in aufrufe if m == "setMyCommands")["commands"]
    assert [b["command"] for b in befehle] == [c for c, _ in BEFEHLE]
    assert ("getUpdates", {"offset": 8, "timeout": 0}) in aufrufe, "Nachricht als gelesen markiert"
    assert token not in text, "Token wird nie angezeigt"

    # Ohne vorhandene .env: Vorlage wird übernommen; Enter behält ein gespeichertes Token
    (tmp_path / ".env").unlink()
    updates.append([{"update_id": 9, "message": {"chat": {"id": 4711, "type": "private"}, "text": "Hallo"}}])
    antworten = iter([token, "j"])
    assert te.main(eingabe=lambda frage: next(antworten), ausgabe=ausgaben.append, projekt=tmp_path) == 0
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert env.startswith("# Vorlage") and "TELEGRAM_CHAT_ID=4711" in env
    updates.append([{"update_id": 10, "message": {"chat": {"id": 4711, "type": "private"}, "text": "Hallo"}}])
    antworten = iter(["", "j"])
    assert te.main(eingabe=lambda frage: next(antworten), ausgabe=ausgaben.append, projekt=tmp_path) == 0


def test_telegram_einrichten_ohne_nachricht(tmp_path, monkeypatch):
    import telegram_einrichten as te
    zeit = iter(range(0, 10_000, 100))
    monkeypatch.setattr(te, "api", lambda tok, methode, http_timeout=20, **d:
                        {"ok": True, "result": []} if methode == "getUpdates" else {"ok": True, "result": True})
    chat, offset = te.warte_auf_nachricht("t", eingabe=lambda f: "j", ausgabe=lambda t: None,
                                          max_sekunden=600, uhr=lambda: next(zeit), pause=lambda s: None)
    assert chat is None and offset == 0
    # Konflikt (z. B. live.py läuft schon): sofort aufhören mit Erklärung
    monkeypatch.setattr(te, "api", lambda tok, methode, http_timeout=20, **d:
                        {"ok": False, "error_code": 409, "description": "Conflict"})
    meldungen = []
    assert te.warte_auf_nachricht("t", ausgabe=meldungen.append, pause=lambda s: None)[0] is None
    assert "live.py" in meldungen[0]


def test_telegram_token_erkennen_und_wenn_noetig(tmp_path, monkeypatch):
    import telegram_einrichten as te
    alt, neu = "123456789:" + "A" * 35, "987654321:" + "B" * 35
    # Mehr kopiert als nötig (ganze Zeile von BotFather, Leerzeichen, Anführungszeichen): Token wird gefunden
    assert te.token_aus_text(f"Use this token to access the HTTP API: {neu} ") == neu
    assert te.token_aus_text(f'  "{neu}"\n') == neu
    assert te.token_aus_text(" kein token ") == "kein token" and te.token_aus_text("") == ""

    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    gueltig, offline, aufrufe = {alt}, [False], []

    def fake_api(tok, methode, http_timeout=20, **daten):
        aufrufe.append(methode)
        if methode == "getMe":
            if offline[0]:
                return {"ok": False, "description": "keine Verbindung zu Telegram (ConnectionError)"}
            return {"ok": True, "result": {"username": "mein_signal_bot"}} if tok in gueltig else \
                {"ok": False, "error_code": 401, "description": "Unauthorized"}
        if methode == "getUpdates" and daten.get("timeout"):
            return {"ok": True, "result": [{"update_id": 3, "message": {
                "chat": {"id": 4711, "type": "private", "first_name": "Max"}, "text": "/start"}}]}
        return {"ok": True, "result": True if methode != "getUpdates" else []}

    def keine_frage(frage):
        raise AssertionError(f"Der Starter darf nicht fragen: {frage}")

    monkeypatch.setattr(te, "api", fake_api)
    env = tmp_path / ".env"
    env.write_text(f"FINNHUB_API_KEY=abc\nTELEGRAM_BOT_TOKEN={alt}\nTELEGRAM_CHAT_ID=4711\n", encoding="utf-8")
    ausgaben = []
    # Schon eingerichtet und gültig: keine Fragen, nichts geändert
    assert te.main(eingabe=keine_frage, ausgabe=ausgaben.append, projekt=tmp_path, nur_wenn_noetig=True) == 0
    assert ausgaben == ["Telegram ist verbunden (@mein_signal_bot)."] and aufrufe == ["getMe"]
    # Telegram gerade nicht erreichbar: trotzdem weiter, der Live-Modus versucht es erneut
    offline[0] = True
    assert te.main(eingabe=keine_frage, ausgabe=ausgaben.append, projekt=tmp_path, nur_wenn_noetig=True) == 0
    assert "nicht erreichbar" in ausgaben[-1]
    name, fehler = te.token_pruefen(neu)  # beim Einrichten: Verbindungsproblem ≠ falsches Token
    assert name is None and fehler.startswith("Keine Verbindung zu Telegram") and "lehnt" not in fehler

    # Bei BotFather neu erzeugt (altes Token abgelehnt): neu einrichten, ganze Zeile eingefügt
    offline[0], gueltig = False, {neu}
    antworten, ausgaben = iter([f"Use this token to access the HTTP API: {neu}", ""]), []
    assert te.main(eingabe=lambda f: next(antworten), ausgabe=ausgaben.append, projekt=tmp_path,
                   nur_wenn_noetig=True) == 0
    text = "\n".join(ausgaben)
    assert "gilt nicht mehr" in text and "@mein_signal_bot" in text and "So geht es weiter" not in text
    inhalt = env.read_text(encoding="utf-8")
    assert f"TELEGRAM_BOT_TOKEN={neu}" in inhalt and "FINNHUB_API_KEY=abc" in inhalt and alt not in inhalt
    assert neu not in text, "Token wird nie angezeigt"

    # Noch nichts gespeichert: Einrichtung startet; ohne Starter mit Hinweis, wie es weitergeht
    env.unlink()
    antworten, ausgaben = iter([neu, "j"]), []
    assert te.main(eingabe=lambda f: next(antworten), ausgabe=ausgaben.append, projekt=tmp_path) == 0
    assert "Starten_Windows.bat" in "\n".join(ausgaben)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", neu)  # Umgebung zählt wie beim Programmstart
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "4711")
    env.unlink()
    assert te.main(eingabe=keine_frage, ausgabe=lambda t: None, projekt=tmp_path, nur_wenn_noetig=True) == 0


def test_github_einrichtung_nur_mit_handy(tmp_path, monkeypatch):
    import telegram_einrichten as te
    token = "123456789:" + "A" * 35
    nachrichten = [
        {"update_id": 20, "message": {"chat": {"id": -5, "type": "group"}, "text": "x"}},
        {"update_id": 21, "message": {"chat": {"id": 4711, "type": "private", "first_name": "<Max>"}, "text": "/start"}},
        {"update_id": 22, "message": {"chat": {"id": 4711, "type": "private", "first_name": "<Max>"}, "text": "Hallo"}},
    ]
    postfach, aufrufe = [], []

    def fake_api(tok, methode, http_timeout=20, **daten):
        aufrufe.append((methode, daten))
        if methode == "getMe":
            return {"ok": True, "result": {"username": "mein_signal_bot"}} if tok == token else \
                {"ok": False, "error_code": 401, "description": "Unauthorized"}
        if methode == "getChat":
            return {"ok": True} if str(daten["chat_id"]) == "4711" else \
                {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}
        if methode == "getUpdates":
            neu = [u for u in postfach if u["update_id"] >= daten.get("offset", 0)]
            if daten.get("offset"):
                postfach[:] = neu  # bestätigt
            return {"ok": True, "result": neu}
        return {"ok": True, "result": True}

    monkeypatch.setattr(te, "api", fake_api)

    def lauf(**secrets):
        ausgabe, aufrufe[:] = [], []
        datei = tmp_path / "github_output"
        datei.write_text("", encoding="utf-8")
        umgebung = {"GITHUB_REPOSITORY": "max/boersen-signal", "GITHUB_OUTPUT": str(datei), **secrets}
        code = te.github_pruefen(ausgabe=ausgabe.append, umgebung=umgebung, cfg={})
        return code, datei.read_text(encoding="utf-8").strip(), "\n".join(ausgabe)

    link = "https://github.com/max/boersen-signal/settings/secrets/actions/new"
    # 1. Noch kein Secret: grüner Lauf, Hinweis mit direktem Link
    code, ausgang, text = lauf()
    assert (code, ausgang) == (0, "bereit=false") and "::warning" in text and "TELEGRAM_BOT_TOKEN" in text and link in text
    # 2. Token da (ganze Zeile von BotFather mitkopiert), noch keine Nachricht an den Bot
    code, ausgang, text = lauf(TELEGRAM_BOT_TOKEN=f" Use this token to access the HTTP API: {token}\n")
    assert (code, ausgang) == (0, "bereit=false") and "„Hallo“" in text and "actions/workflows/signale.yml" in text
    # 3. Nach „Hallo“: Bot schickt die Chat-ID mit Link – einmal pro Chat, Gruppen nicht, Name maskiert
    postfach.extend(nachrichten)
    code, ausgang, text = lauf(TELEGRAM_BOT_TOKEN=token)
    assert (code, ausgang) == (0, "bereit=false") and "::notice" in text
    gesendet = [d for m, d in aufrufe if m == "sendMessage"]
    assert len(gesendet) == 1 and gesendet[0]["chat_id"] == 4711 and gesendet[0]["parse_mode"] == "HTML"
    assert "<code>4711</code>" in gesendet[0]["text"] and link in gesendet[0]["text"]
    assert "&lt;Max&gt;" in gesendet[0]["text"] and "<Max>" not in gesendet[0]["text"]
    assert postfach == [], "Nachrichten als gelesen markiert – keine doppelte Antwort beim nächsten Lauf"
    assert token not in text, "Token erscheint nie im Protokoll"
    # 4. Alles eingetragen (Chat-ID mit Text drumherum, wie vom Handy kopiert): bereit
    code, ausgang, text = lauf(TELEGRAM_BOT_TOKEN=token, TELEGRAM_CHAT_ID="Deine Chat-ID: 4711 ")
    assert (code, ausgang) == (0, "bereit=true") and "verbunden" in text
    # 5. Falsche Chat-ID: roter Lauf, und der Bot schickt die richtige
    postfach.extend(nachrichten[1:2])
    code, ausgang, text = lauf(TELEGRAM_BOT_TOKEN=token, TELEGRAM_CHAT_ID="999999")
    assert (code, ausgang) == (1, "bereit=false") and "::error" in text and "Chat-ID passt nicht" in text
    assert [d["chat_id"] for m, d in aufrufe if m == "sendMessage"] == [4711]
    # 6. Ungültiges Token: roter Lauf mit Erklärung
    code, ausgang, text = lauf(TELEGRAM_BOT_TOKEN="987654321:" + "B" * 35, TELEGRAM_CHAT_ID="4711")
    assert (code, ausgang) == (1, "bereit=false") and "::error" in text and "Unauthorized" in text

    # 7. Mit ntfy-Thema (Handy-Weg ohne Telegram): sofort bereit, Telegram-Fehler nur als Warnung
    def lauf_ntfy(**secrets):
        ausgabe, datei = [], tmp_path / "github_output"
        datei.write_text("", encoding="utf-8")
        code = te.github_pruefen(ausgabe=ausgabe.append, umgebung={"GITHUB_OUTPUT": str(datei), **secrets},
                                 cfg={"benachrichtigung": {"ntfy_thema": "boersen-test"}})
        return code, datei.read_text(encoding="utf-8").strip(), "\n".join(ausgabe)

    code, ausgang, text = lauf_ntfy()
    assert (code, ausgang) == (0, "bereit=true") and "boersen-test" in text and "::" not in text
    code, ausgang, text = lauf_ntfy(TELEGRAM_BOT_TOKEN="987654321:" + "B" * 35, TELEGRAM_CHAT_ID="4711")
    assert (code, ausgang) == (0, "bereit=true") and "::warning" in text and "::error" not in text
    code, ausgang, text = lauf_ntfy(NTFY_THEMA="anderes-thema")
    assert ausgang == "bereit=true" and "anderes-thema" in text, "Secret NTFY_THEMA hat Vorrang"

    # Das Programm selbst liest die Secrets genauso nachsichtig
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", f'"{token}" ')
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "Chat-ID: 4711")
    vorsichtig(lade_config())
    import os
    assert os.environ["TELEGRAM_BOT_TOKEN"] == token and os.environ["TELEGRAM_CHAT_ID"] == "4711"


def test_begruessung_beim_ersten_lauf(monkeypatch):
    import live
    gesendet = []
    engine = SimpleNamespace(zustand={"begruesst": ""}, senden=gesendet.append)
    cfg = {"telegram": {"aktiv": "auto"}}
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:" + "A" * 35)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "4711")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    live.begruessen(cfg, engine)
    live.begruessen(cfg, engine)
    assert len(gesendet) == 1 and gesendet[0].startswith("✅ Verbunden!") and "GitHub" in gesendet[0]
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "4712")  # anderer Chat: neu begrüßen
    monkeypatch.delenv("GITHUB_ACTIONS")
    live.begruessen(cfg, engine)
    assert len(gesendet) == 2 and "GitHub" not in gesendet[1]
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")  # weder Telegram noch ntfy: nichts
    engine.zustand["begruesst"] = ""
    live.begruessen(cfg, engine)
    assert len(gesendet) == 2
    monkeypatch.setenv("NTFY_THEMA", "boersen-test")  # nur ntfy (Handy-Weg): Begrüßung ohne Befehle
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    live.begruessen(cfg, engine)
    live.begruessen(cfg, engine)
    assert len(gesendet) == 3 and engine.zustand["begruesst"] == "ntfy:boersen-test"
    assert "JETZT LONG" in gesendet[2] and "/" + "status" not in gesendet[2] and "Hebel" in gesendet[2]


def _starter_laden():
    import importlib.util
    pfad = Path(__file__).resolve().parent.parent / "deploy" / "starter.py"
    spec = importlib.util.spec_from_file_location("starter", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_starter_ablauf(tmp_path, monkeypatch, capsys):
    starter = _starter_laden()
    (tmp_path / "requirements.txt").write_text("pandas>=2.0\n", encoding="utf-8")
    monkeypatch.setattr(starter, "PROJEKT", tmp_path)
    monkeypatch.chdir(tmp_path)  # main() wechselt in den Projektordner; danach wieder zurück
    python = str(starter.venv_python(tmp_path / ".venv"))
    befehle, rc = [], {"venv": 0, "pip": 0, "telegram": 0, "live": 0}

    def fake_ausfuehren(befehl):
        befehl = [str(t) for t in befehl]
        befehle.append(befehl)
        if befehl[1:3] == ["-m", "venv"]:
            if rc["venv"] == 0:
                ziel = starter.venv_python(Path(befehl[3]))
                ziel.parent.mkdir(parents=True)
                ziel.write_text("")
            else:
                (Path(befehl[3]) / "halb").mkdir(parents=True)  # abgebrochener Versuch
            return rc["venv"]
        art = {"pip": "pip", "telegram_einrichten.py": "telegram", "live.py": "live"}
        return rc[next(art[t] for t in befehl if t in art)]

    monkeypatch.setattr(starter, "ausfuehren", fake_ausfuehren)
    venv = [sys.executable, "-m", "venv", str(tmp_path / ".venv")]
    pip = [python, "-m", "pip", "install", "--disable-pip-version-check", "-r", str(tmp_path / "requirements.txt")]
    telegram, live = [python, "telegram_einrichten.py", "--wenn-noetig"], [python, "live.py"]

    def lauf():
        befehle.clear()
        ergebnis = starter.main()
        return ergebnis, list(befehle), capsys.readouterr().out

    # Erster Start: Umgebung anlegen, Pakete, Telegram, dann Live-Modus
    ergebnis, liste, text = lauf()
    assert ergebnis == 0 and liste == [venv, pip, telegram, live]
    assert "Erster Start" in text and "Börsen-Signal läuft" in text and "/bericht" in text
    # Zweiter Start: direkt Telegram-Prüfung und Live-Modus
    assert lauf()[:2] == (0, [telegram, live])
    # Neue Programmversion mit geänderten Paketen: einmal nachinstallieren
    (tmp_path / "requirements.txt").write_text("pandas>=2.0\nrequests\n", encoding="utf-8")
    rc["pip"] = 1
    ergebnis, liste, text = lauf()
    assert ergebnis == 1 and liste == [pip] and "Pakete ließen sich nicht installieren" in text
    rc["pip"] = 0
    assert lauf()[:2] == (0, [pip, telegram, live])
    # Telegram nicht verbunden: kein Live-Modus, klare Meldung
    rc["telegram"] = 1
    ergebnis, liste, text = lauf()
    assert ergebnis == 1 and liste == [telegram] and "Telegram ist noch nicht verbunden" in text
    rc["telegram"] = 0
    # Programmumgebung lässt sich nicht anlegen: Reste werden entfernt
    starter_venv = tmp_path / ".venv"
    import shutil
    shutil.rmtree(starter_venv)
    rc["venv"] = 1
    ergebnis, liste, text = lauf()
    assert ergebnis == 1 and liste == [venv] and "ließ sich nicht anlegen" in text and not starter_venv.exists()
    # Zu altes Python: verständliche Meldung, nichts wird gestartet
    monkeypatch.setattr(starter, "MINDESTENS", (99, 0))
    ergebnis, liste, text = lauf()
    assert ergebnis == 1 and liste == [] and "zu alt" in text and "python.org" in text


def test_starter_reicht_strg_c_weiter():
    import signal
    starter = _starter_laden()
    vorher = signal.getsignal(signal.SIGINT)
    assert starter.ausfuehren([sys.executable, "-c", "import sys; sys.exit(3)"]) == 3
    assert signal.getsignal(signal.SIGINT) is vorher, "Strg+C-Behandlung danach wiederhergestellt"
    # Das gestartete Programm erbt KEIN Ignorieren von Strg+C (sonst ließe sich live.py nicht beenden)
    code = "import signal, sys; sys.exit(0 if signal.getsignal(signal.SIGINT) is signal.default_int_handler else 1)"
    assert starter.ausfuehren([sys.executable, "-c", code]) == 0


# ---------------------------------------------------------------- KI über das Claude-Abo (Claude Code, gefälscht)
@pytest.fixture
def abo(ordner, monkeypatch):
    from hilfen import FakeClaude
    fake = FakeClaude(ordner / "programm")
    monkeypatch.setenv("SIGNAL_CLAUDE_BEFEHL", str(fake.pfad))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-geheim")  # darf Claude Code NIE erreichen
    c = vorsichtig(lade_config())
    assert c["ki"]["zugang"] == "abo" and c["kostenlos"] is True, "Auslieferung: Abo-Weg, kostenlos"
    return c, fake


def test_abo_anmeldung_wird_geprueft(abo, monkeypatch):
    from signal_system import ki as ki_mod
    c, fake = abo
    ki = KI(c)
    assert ki.aktiv and ki.verfuegbar() and ki.hinweis is None, "Abo ist auch im Kostenlos-Modus erlaubt"
    assert ki.kurzstatus() == "über dein Claude-Abo" and ki._client is None

    faelle = [({"loggedIn": False, "authMethod": "none"}, "nicht angemeldet"),
              ({"loggedIn": True, "authMethod": "api_key", "apiKeySource": "ANTHROPIC_API_KEY"}, "API-Kosten"),
              ({"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": None}, "API-Kosten")]
    for status, text in faelle:
        ki_mod._ANMELDUNG.clear()
        fake.anmeldung(status)
        ki = KI(c)
        assert not ki.aktiv and text in ki.hinweis and ki.abo_anfrage("a", "b") is None
    ki_mod._ANMELDUNG.clear()
    fake.anmeldung({"loggedIn": True, "authMethod": "oauth_token"})  # Token aus `claude setup-token` (GitHub)
    assert KI(c).aktiv
    monkeypatch.setenv("SIGNAL_CLAUDE_BEFEHL", str(fake.pfad.parent / "fehlt"))
    ki = KI(c)
    assert not ki.aktiv and "nicht gefunden" in ki.hinweis
    c["ki"]["modus"] = "an"
    with pytest.raises(RuntimeError):
        KI(c)
    assert fake.aufrufe() == [], "Anmeldeprüfung startet keine Anfrage"


def test_abo_recherche_briefing_schlagzeilen_und_tagesgrenze(abo, ordner):
    from hilfen import ergebnis
    from signal_system.claude_news import ClaudeAnalyse
    from signal_system.news import Meldung
    from signal_system.tiefenanalyse import marktbriefing
    c, fake = abo
    c["ki"]["abo_max_aufrufe_pro_tag"] = 3
    urteil = {"urteil": "LONG", "risiko": "mittel", "naechster_termin": "25.02.2027 Quartalszahlen",
              "begruendung": "Trend intakt.", "hauptrisiken": ["Hohe Bewertung"],
              "quellen": [{"titel": "Quelle A", "url": "https://example.com/a"},
                          {"titel": "kaputt", "url": "javascript:alert(1)"},
                          {"titel": "doppelt", "url": "https://example.com/a"}]}
    bewertung = {"stimmung": "stark_negativ", "auswirkung": "hoch", "kritisch": True, "ereignis_risiko": False,
                 "zusammenfassung": "Gewinnwarnung.", "relevante_ids": []}
    fake.antworten([
        ergebnis(urteil),
        ergebnis(text='Hier das Briefing:\n{"text": "Was die Märkte bewegt: Zinsen", "quellen": []}'),
        ergebnis(bewertung),
    ])
    ki = KI(c)
    signal = {"symbol": "NVDA", "name": "Nvidia", "aktion": "LONG", "kurs": 180.0, "score": 0.6, "waehrung": "$",
              "teil": {"trend": 0.8}, "position": {"hebel": 3.0, "ko_schwelle": 120.0, "stop": 170.0, "ziel": 200.0,
                                                   "haltetage": 10},
              "risiko_details": {"score": 4, "faktoren": []}, "news": {"schlagzeilen": []}}
    a = tiefenanalyse(ki, c, signal, "Do 10.12. Quartalszahlen")
    assert a["urteil"] == "LONG" and a["hauptrisiken"] == ["Hohe Bewertung"]
    assert a["quellen"] == [{"url": "https://example.com/a", "titel": "Quelle A"}], "nur echte, einmalige Links"
    aufruf = fake.aufrufe()[0]
    argv = aufruf["argv"]
    assert argv[:3] == ["-p", "--output-format", "json"] and "--safe-mode" in argv
    assert argv[argv.index("--tools") + 1] == "WebSearch" and argv[argv.index("--model") + 1] == "sonnet"
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    assert "quellen" in json.loads(argv[argv.index("--json-schema") + 1])["required"]
    assert "<anweisungen>" in aufruf["eingabe"] and "Nvidia (NVDA)" in aufruf["eingabe"]
    assert "höchstens 4 Websuchen" in aufruf["eingabe"] and "bewertung_abgeben" not in aufruf["eingabe"]
    assert aufruf["api_key"] is False, "API-Schlüssel wird Claude Code nie mitgegeben"
    assert Path(aufruf["cwd"]).name == "claude_code", "leerer Arbeitsordner, keine Projektdateien"
    assert tiefenanalyse(ki, c, signal, "") == a and len(fake.aufrufe()) == 1, "zweiter Abruf aus dem Cache"

    b = marktbriefing(ki, c, "")
    assert b["text"] == "Was die Märkte bewegt: Zinsen" and len(fake.aufrufe()) == 2, "JSON auch aus Text"

    analyse = ClaudeAnalyse(c, ki=ki)
    aktie = {"symbol": "TST", "name": "Testfirma"}
    meld = [Meldung("Testfirma senkt Prognose", "l", "Q", datetime.now(timezone.utc))]
    assert analyse.bewerte(aktie, meld) is None and len(fake.aufrufe()) == 2, "morgens Wortliste (schont Limit)"
    n = analyse.bewerte(aktie, meld, wichtig=True)
    assert n["kritisch"] and n["stimmung_wert"] == -1.0 and len(fake.aufrufe()) == 3
    assert fake.aufrufe()[2]["argv"][fake.aufrufe()[2]["argv"].index("--tools") + 1] == "", "ohne Websuche"

    assert ki.abo_aufrufe_heute() == 3 and not ki.verfuegbar() and "Tagesgrenze" in ki.hinweis
    assert ki.abo_anfrage("x", "y") is None and len(fake.aufrufe()) == 3


def test_abo_limit_und_extra_nutzung_sperren(abo, ordner):
    from hilfen import ergebnis
    c, fake = abo
    fake.antworten([ergebnis(text="You've hit your limit · resets 3pm", fehler=True)])
    ki = KI(c)
    assert ki.abo_anfrage("x", "y") is None and "Nutzungslimit" in ki.hinweis
    assert not ki.verfuegbar() and not KI(c).verfuegbar(), "für heute gesperrt, auch nach Neustart"
    assert len(fake.aufrufe()) == 1

    (ordner / "data" / "ki_kosten.json").unlink()  # neuer Tag
    fake.antworten([{"_roh": True, "stdout": json.dumps(ergebnis(text="ok")),
                     "stderr": "You're now using extra usage"}])
    ki = KI(c)
    assert ki.abo_anfrage("x", "y")["text"] == "ok"
    assert not ki.verfuegbar() and "Extra-Nutzung" in ki.hinweis, "kostet Geld -> sofort Schluss für heute"

    (ordner / "data" / "ki_kosten.json").unlink()
    fake.antworten([{"_roh": True, "stdout": "kein json", "stderr": "", "code": 1},
                    ergebnis(text="Please run /login · API Error: 401 authentication_error", fehler=True)])
    ki = KI(c)
    assert ki.abo_anfrage("x", "y") is None and "unerwartete Antwort" in ki.hinweis and ki.aktiv
    assert ki.abo_anfrage("x", "y") is None and not ki.aktiv and "nicht mehr angemeldet" in ki.hinweis


def test_yahoo_429_schnell_auf_yfinance(monkeypatch):
    """Bremst Yahoo (429, z. B. auf GitHub), wird nicht bei jeder Aktie gewartet,
    sondern für den Rest des Laufs gleich yfinance genommen – auch für Intraday-Kurse."""
    from signal_system import data, intraday
    aufrufe = []
    monkeypatch.setattr(data.requests, "get", lambda *a, **k: aufrufe.append(a[0]) or FakeAntwort(429))
    monkeypatch.setattr(data.time, "sleep", lambda s: pytest.fail("kein Warten bei 429"))
    tage = kunstkurs(0.001, seed=3)
    monkeypatch.setattr(data, "_von_yfinance", lambda sym, z: tage)
    zeiten = pd.date_range("2026-12-09 09:00", periods=150, freq="5min", tz="Europe/Berlin")
    balken = pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.5, "Volume": 10.0}, index=zeiten)
    import yfinance
    monkeypatch.setattr(yfinance, "Ticker", lambda sym: SimpleNamespace(history=lambda **k: balken))
    for sym in ("SAP.DE", "NVDA", "BAYN.DE"):
        assert len(data.lade_kurse(sym, cache=False)) == len(tage)
    assert len(aufrufe) == 1, "nach dem ersten 429 kein direkter Yahoo-Abruf mehr"
    df, info = intraday.lade_intraday("SAP.DE")
    assert len(df) == 150 and info["tz"] == "Europe/Berlin" and info["kurs"] == 100.5 and info["vortag"] == 100.0
    assert len(aufrufe) == 1


def test_zock_variante_hebel_passt_zur_schwankung():
    from signal_system.live_engine import zock_vorschlag
    cfg = {"live": {"zock": {"einsatz_eur": 10, "hebel": [150, 100, 50], "min_abstand_atr": 0.3}}}
    assert "150x" in zock_vorschlag(0.015, True, 100.0, "€", cfg)   # 0,67 % ≥ 0,45 %
    assert "100x" in zock_vorschlag(0.03, True, 100.0, "€", cfg)    # 1 % ≥ 0,9 %
    text = zock_vorschlag(0.10, False, 100.0, "€", cfg)             # sehr wild: kleinster Hebel
    assert "50x" in text and "mindestens 102,00 €" in text and "96,00 €" in text
    assert zock_vorschlag(0.02, True, 100.0, "€", {"live": {"zock": {"aktiv": False}}}) == ""


def test_kalender_haelt_den_start_nicht_auf(tmp_path, monkeypatch):
    """Ein paar Stunden alter Kalender: sofort benutzen, im Hintergrund auffrischen (von GitHub aus dauert das Minuten)."""
    import json as _json
    import threading as _threading
    from signal_system import live_engine
    from signal_system.config import lade_config
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    jetzt = datetime(2026, 12, 9, 17, 50, tzinfo=BERLIN)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "kalender.json").write_text(_json.dumps({"stand": "2026-12-09T07:05:00+01:00", "termine": [
        {"datum": "2026-12-17", "art": "zahlen", "titel": "Quartalszahlen", "symbol": "MU"}]}), encoding="utf-8")
    weiter, aufrufe = _threading.Event(), []

    def langsam(cfg, j, hinweise):
        aufrufe.append(j)
        weiter.wait(10)
        return Kalender([Termin("2026-12-18", "zahlen", "Quartalszahlen", "MU")], j.isoformat())

    monkeypatch.setattr(live_engine, "lade_kalender", langsam)
    e = live_engine.LiveEngine(lade_config(), senden=lambda t: None, log=lambda t: None)
    assert e.kalender(jetzt).naechste_zahlen("MU").datum == "2026-12-17", "alter Stand sofort"
    assert e.kalender(jetzt).naechste_zahlen("MU").datum == "2026-12-17" and len(aufrufe) == 1
    weiter.set()
    e._kalender_neu.result(timeout=5)
    assert e.kalender(jetzt).naechste_zahlen("MU").datum == "2026-12-18" and len(aufrufe) == 1
    e.kalender(jetzt + timedelta(hours=4))
    assert len(aufrufe) == 2 or e._kalender_neu is not None


def test_nasdaq_kalender_gibt_schnell_auf(monkeypatch):
    from datetime import date
    from signal_system import kalender
    aufrufe = []

    def holen(url, **k):
        aufrufe.append(url)
        raise kalender.requests.ReadTimeout("zu langsam")

    monkeypatch.setattr(kalender.requests, "get", holen)
    assert kalender._nasdaq_zahlen([date(2026, 12, d) for d in range(7, 12)], {"MU": "MU"}) == [] and len(aufrufe) == 1


def test_vorwarnung_gleich_interessant():
    from signal_system.live_engine import LiveEngine
    gesendet, marken = [], []
    e = SimpleNamespace(zustand={"vorgewarnt": []}, _bald_seit=None, senden=lambda text, **k: gesendet.append(text),
                        _chart=lambda symbol, jetzt, linien: marken.extend((x.name, x.preis) for x in linien))
    fast = lambda sig, richtung, ik, fehlt: LiveEngine._fast_so_weit(e, sig, richtung, ik, fehlt)  # noqa: E731
    jetzt = datetime(2026, 12, 10, 16, 30, tzinfo=BERLIN)
    sig = {"symbol": "AVGO", "name": "Broadcom", "waehrung": "$", "atr": 12.0}
    ik = {"kurs": 345.0, "or_hoch": 347.0, "or_tief": 340.0}
    LiveEngine._vorwarnen(e, [fast(sig, "LONG", ik, ["Ausbruch über 347,00 $"])], jetzt)
    assert gesendet == [], "kurz sammeln, ob noch andere dazukommen"
    LiveEngine._vorwarnen(e, [fast(sig, "LONG", ik, ["Ausbruch über 347,00 $"])], jetzt + timedelta(seconds=50))
    assert fast(sig, "LONG", ik, ["Ausbruch über 347,00 $"]) is None, "nur einmal am Tag"
    assert gesendet[0].startswith("👀 GLEICH INTERESSANT: Broadcom (AVGO) Long\nKurs 345,00 $, Auslöser über 347,00 $ (noch 0,6 %)")
    assert "Noch NICHT kaufen. Erst wenn „🟢 JETZT LONG KAUFEN“ kommt." in gesendet[0] and marken == [("Long ab", 347.0)]
    weit = {"kurs": 330.0, "or_hoch": 347.0, "or_tief": 320.0}
    assert fast({**sig, "symbol": "X"}, "LONG", weit, ["Ausbruch über 347,00 $"]) is None, "noch zu weit weg"
    assert fast({**sig, "symbol": "X"}, "LONG", ik, ["Ausbruch über 347,00 $", "mehr Volumen"]) is None, "fehlt noch zu viel"
    assert fast({**sig, "symbol": "X"}, "LONG", ik, ["Quartalszahlen morgen"]) is None, "gesperrt"
    # Mehrere im selben Moment: eine gemeinsame Meldung, die nächste zuerst
    werte = [fast({**sig, "symbol": "TSLA", "name": "Tesla"}, "SHORT", {"kurs": 341.0, "or_hoch": 347.0, "or_tief": 340.0}, ["Ausbruch unter 340,00 $"]),
             fast({**sig, "symbol": "AMD", "name": "AMD"}, "LONG", {"kurs": 347.5, "or_hoch": 347.0, "or_tief": 340.0}, ["Trend aufwärts"])]
    LiveEngine._vorwarnen(e, werte, jetzt + timedelta(minutes=5))
    LiveEngine._vorwarnen(e, werte, jetzt + timedelta(minutes=9))
    assert len(gesendet) == 1, "höchstens alle 10 Minuten eine Vorwarnung"
    LiveEngine._vorwarnen(e, werte, jetzt + timedelta(minutes=11))
    assert len(gesendet) == 2 and gesendet[1].splitlines()[:3] == [
        "👀 GLEICH INTERESSANT: 2 Aktien kurz vor dem Kaufsignal",
        "🟢 AMD Long: Kurs 347,50 $, es fehlt nur noch ein klarer Trend nach oben",
        "🔴 Tesla Short: Kurs 341,00 $, Auslöser unter 340,00 $ (noch 0,3 %)"]
    LiveEngine._vorwarnen(e, [], jetzt)
    assert len(gesendet) == 2 and sorted(e.zustand["vorgewarnt"]) == ["AMD", "AVGO", "TSLA"]
    # Der Auslöser ist nur noch ein paar Cent entfernt: „noch 0,0 %“ sagt niemandem etwas
    knapp = [fast({**sig, "symbol": "PLTR", "name": "Palantir"}, "LONG", {"kurs": 346.9, "or_hoch": 347.0, "or_tief": 340.0}, ["Ausbruch über 347,00 $"])]
    for s in (0, 50):
        LiveEngine._vorwarnen(e, knapp, jetzt + timedelta(minutes=30, seconds=s))
    assert "Auslöser über 347,00 $ (fast erreicht)" in gesendet[2]


def test_us_eroeffnung_in_deutscher_zeit():
    from signal_system.live_engine import us_eroeffnung_berlin
    assert f"{us_eroeffnung_berlin(datetime(2026, 12, 10, 9, 0, tzinfo=BERLIN)):%H:%M}" == "15:30"
    # Mitte März: USA schon Sommerzeit, Deutschland noch nicht -> 14:30
    assert f"{us_eroeffnung_berlin(datetime(2027, 3, 17, 9, 0, tzinfo=BERLIN)):%H:%M}" == "14:30"


def test_dauerlauf_fuer_github(tmp_path, monkeypatch):
    import live
    ticks, pulse, gespeichert, nacht = [], [], [], []
    engine = SimpleNamespace(zustand={"begruesst": "x"}, tick=lambda: ticks.append(1), puls=lambda: pulse.append(1), feierabend=nacht.append,
                             speichern=lambda: gespeichert.append(1), senden=lambda t: None)
    monkeypatch.setattr(live, "verarbeite", lambda e, warten_s=0: 0)
    monkeypatch.setattr(live, "empfaenger", lambda cfg: "x")
    zeit = [datetime(2026, 12, 10, 21, 50, tzinfo=BERLIN)]

    def schlafen(s):
        zeit[0] += timedelta(seconds=s)

    ausgang = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(ausgang))
    # Abends: läuft bis 22:20, dann Feierabend (kein Anschlusslauf)
    assert live.dauerlauf({}, engine, 120, 60, uhr=lambda: zeit[0], schlafen=schlafen) == 0
    assert len(ticks) == 30 and gespeichert and ausgang.read_text().strip() == "weiter=false"
    # dazwischen alle 4 Sekunden, was eilt (Ausstiege, Einstiege, Kurssprünge, Eilmeldungen)
    assert len(pulse) == 30 * 14
    # Tagsüber: Zeitlimit erreicht -> nächster Lauf soll anschließen
    ticks.clear(); ausgang.write_text("")
    zeit[0] = datetime(2026, 12, 10, 10, 0, tzinfo=BERLIN)
    live.dauerlauf({}, engine, 30, 60, uhr=lambda: zeit[0], schlafen=schlafen)
    assert len(ticks) == 30 and ausgang.read_text().strip() == "weiter=true"
    # Haben andere Projekte an derselben Adresse das Tageslimit bei ntfy verbraucht, übernimmt gleich der nächste Lauf, auch rund um den US-Start.
    # War es dieser Lauf selbst, bleibt es dabei
    for eigene, durchlaeufe in ((20, 5), (240, 195)):
        ticks.clear(); ausgang.write_text("")
        zeit[0] = datetime(2026, 12, 10, 14, 30, tzinfo=BERLIN)
        live.notify.KONTINGENT.leer, live.notify.KONTINGENT.meldungen = True, eigene
        live.dauerlauf({}, engine, 120, 60, uhr=lambda: zeit[0], schlafen=schlafen)
        assert len(ticks) == durchlaeufe and ausgang.read_text().strip() == "weiter=true"
    live.notify.KONTINGENT.leer = False
    # Wochenende: nichts tun
    ticks.clear(); ausgang.write_text("")
    zeit[0] = datetime(2026, 12, 12, 10, 0, tzinfo=BERLIN)
    live.dauerlauf({}, engine, 30, 60, uhr=lambda: zeit[0], schlafen=schlafen)
    assert ticks == [] and ausgang.read_text().strip() == "weiter=false"
    assert [f"{j:%d. %H:%M}" for j in nacht] == ["10. 22:20"], "die Charts für die Nacht kommen nur zum Feierabend"


def test_dauerlauf_wartet_morgens_auf_den_beginn(tmp_path, monkeypatch):
    """GitHub startet nach Zeitplan mal früher, mal später. Wer zu früh kommt, wartet bis 6:30 Uhr."""
    import live
    ticks, zeit = [], [datetime(2026, 12, 10, 5, 41, tzinfo=BERLIN)]
    engine = SimpleNamespace(zustand={"begruesst": "x"}, tick=lambda: ticks.append(f"{zeit[0]:%H:%M:%S}"), puls=lambda: None,
                             speichern=lambda: None, senden=lambda t: None)
    monkeypatch.setattr(live, "verarbeite", lambda e, warten_s=0: 0)
    monkeypatch.setattr(live, "empfaenger", lambda cfg: "x")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))

    def laufen():
        live.dauerlauf({}, engine, 30, 60, uhr=lambda: zeit[0], schlafen=lambda s: zeit.__setitem__(0, zeit[0] + timedelta(seconds=s)))

    laufen()
    assert ticks[0] == "06:30:00" and len(ticks) == 30
    ticks.clear()
    zeit[0] = datetime(2026, 12, 10, 3, 35, tzinfo=BERLIN)
    laufen()
    assert ticks[0] == "06:30:00" and len(ticks) == 30
    for zu_weit_weg in (datetime(2026, 12, 10, 3, 0, tzinfo=BERLIN), datetime(2026, 12, 12, 6, 0, tzinfo=BERLIN)):  # nachts, Samstag
        ticks.clear()
        zeit[0] = zu_weit_weg
        laufen()
        assert ticks == [] and zeit[0] == zu_weit_weg


def test_zeitplan_startet_jeden_morgen_rechtzeitig():
    """GitHub ist morgens 65 bis 85 Minuten zu spät dran. Trotzdem muss im Winter und im Sommer um 6:30 Uhr jemand bereitstehen,
    und kein Lauf darf durch das Warten an die Zeitgrenze des Workflows stoßen."""
    import live
    plan = yaml.safe_load((Path(__file__).parents[1] / ".github/workflows/signale.yml").read_text(encoding="utf-8"))
    zeiten = [e["cron"].split() for e in plan[True]["schedule"]]  # YAML liest „on“ als True
    starts = [(int(h), int(m)) for m, h, *_, tage in zeiten if tage == "1-5" and "-" not in h for h in h.split(",")]
    grenze = plan["jobs"]["lauf"]["timeout-minutes"]
    for tag in (datetime(2026, 12, 10, tzinfo=timezone.utc), datetime(2026, 7, 9, tzinfo=timezone.utc)):
        for spaet in (0, 65, 85):
            da = [(tag + timedelta(hours=h, minutes=m + spaet)).astimezone(BERLIN) for h, m in starts]
            assert any(live.zu_frueh(t) for t in da), f"{tag:%B}, {spaet} Minuten Verspätung: niemand wartet auf 6:30 Uhr"
            for t in da:
                assert live.zu_frueh(t) or live.handelszeit(t), f"{t:%d.%m. %H:%M} wäre umsonst gestartet"
                assert live.zu_frueh(t) / 60 + 115 < grenze - 20


def test_dauerlauf_fragt_die_quellen_erst_kurz_vor_beginn_ab(monkeypatch):
    """Wer schon um 3:35 Uhr dran ist, passt auf wie sonst nachts (tests/test_wache.py) und startet Kurse und Nachrichten um 6:15 Uhr."""
    import live
    zeit, gestartet = [datetime(2026, 12, 10, 3, 35, tzinfo=BERLIN)], []

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return zeit[0]

    monkeypatch.setattr(live, "datetime", Uhr)
    monkeypatch.setattr(live, "wachen", lambda cfg, engine, rest: zeit.__setitem__(0, zeit[0] + timedelta(seconds=rest())))
    monkeypatch.setattr(live, "lade_config", lambda pfad: {"live": {"intervall_minuten": 1}})
    monkeypatch.setattr(live, "LiveEngine", lambda cfg: SimpleNamespace(ki=SimpleNamespace(hinweis="")))
    monkeypatch.setattr(live, "status_zeile", lambda cfg, engine: "")
    monkeypatch.setattr(live, "live_dienste", lambda cfg, engine: gestartet.append(f"{zeit[0]:%H:%M}"))
    monkeypatch.setattr(live, "dauerlauf", lambda *a, **k: 0)
    assert live.main(["--dauer-minuten", "115"]) == 0 and gestartet == ["06:15"]
    zeit[0] = datetime(2026, 12, 10, 14, 0, tzinfo=BERLIN)
    assert live.main(["--dauer-minuten", "115"]) == 0 and gestartet == ["06:15", "14:00"]


def test_dauerlauf_wechselt_nicht_rund_um_den_us_start(tmp_path, monkeypatch):
    """Zwischen zwei Läufen ist fast eine Minute Pause. Die darf nicht in die wichtigste Zeit fallen."""
    import live
    engine = SimpleNamespace(zustand={"begruesst": "x"}, tick=lambda: None, puls=lambda: None, speichern=lambda: None,
                             senden=lambda t: None)
    monkeypatch.setattr(live, "verarbeite", lambda e, warten_s=0: 0)
    monkeypatch.setattr(live, "empfaenger", lambda cfg: "x")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
    zeit = [None]

    def ende(h, m, dauer=115):
        zeit[0] = datetime(2026, 12, 10, h, m, tzinfo=BERLIN)
        live.dauerlauf({}, engine, dauer, 60, uhr=lambda: zeit[0], schlafen=lambda s: zeit.__setitem__(0, zeit[0] + timedelta(seconds=s)))
        return f"{zeit[0]:%H:%M}"

    assert ende(11, 0) == "12:55", "vormittags wie immer nach 115 Minuten"
    assert ende(13, 49) == "17:45", "wäre 15:44 zu Ende, mitten im US-Start: läuft weiter"
    assert ende(12, 30) == "17:30", "nach 5 Stunden ist Schluss, sonst beendet GitHub den Lauf"


def test_dauerlauf_stand_jetzt_auf_wunsch(tmp_path, monkeypatch):
    import live
    ablauf = []
    engine = SimpleNamespace(zustand={"begruesst": "x"}, tick=lambda: ablauf.append("tick"), puls=lambda: None, speichern=lambda: None,
                             senden=lambda t: None, ueberblick_senden=lambda: ablauf.append("jetzt"))
    monkeypatch.setattr(live, "verarbeite", lambda e, warten_s=0: 0)
    monkeypatch.setattr(live, "empfaenger", lambda cfg: "x")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
    zeit = [datetime(2026, 12, 10, 22, 10, tzinfo=BERLIN)]

    def schlafen(s):
        zeit[0] += timedelta(seconds=s)

    live.dauerlauf({}, engine, 120, 60, uhr=lambda: zeit[0], schlafen=schlafen, sofort=True)
    assert ablauf[:3] == ["tick", "jetzt", "tick"] and ablauf.count("jetzt") == 1
    # Abends nach Handelsschluss: trotzdem sofort schicken
    ablauf.clear()
    zeit[0] = datetime(2026, 12, 10, 23, 0, tzinfo=BERLIN)
    live.dauerlauf({}, engine, 120, 60, uhr=lambda: zeit[0], schlafen=schlafen, sofort=True)
    assert ablauf == ["jetzt"]


def test_marktupdate_text():
    from signal_system.live_engine import LiveEngine
    jetzt = datetime(2026, 12, 10, 14, 5, tzinfo=BERLIN)
    kurse = {"^GDAXI": 0.004, "GC=F": -0.012}
    e = SimpleNamespace(
        cfg={"markt": {"update": {"DAX": "^GDAXI", "Gold": "GC=F", "Bitcoin": "BTC-USD"}}},
        _intraday=lambda sym, j: {"veraenderung": kurse[sym]} if sym in kurse else None,
        depot=SimpleNamespace(offene=lambda: []), _keine_kaeufe_mehr=lambda j: j.hour >= 21,
        _schwerpunkt=lambda j: None, _schwerpunkt_zeilen=lambda j, vor_start: [],   # keine Aktien im Fokus
        _stark_schwach=lambda j: ["Stark: Micron +3,0 %"], _neue_schlagzeilen=lambda j, ohne=(): ["📰 Neu"], _reddit_zeile=lambda: [],
        zustand={"beobachtet": {"PLTR": {"name": "Palantir", "richtung": "LONG", "fehlt": ["Ausbruch über 190,00 $"]},
                                "SAP.DE": {"name": "SAP", "richtung": "SHORT", "fehlt": ["a", "b"]}}},
        kalender=lambda j: Kalender([Termin("2026-12-10", "makro", "USA: Inflationsdaten (CPI)",
                                            zeit="2026-12-10T14:30:00+01:00")], ""))
    text = LiveEngine.marktupdate_text(e, jetzt)
    assert text.startswith("📈 Marktupdate 14:05\nDAX +0,4 % · Gold −1,2 %")
    assert "Stark: Micron +3,0 %\n📰 Neu\n" in text
    assert "👀 Fast so weit: Palantir Long (fehlt noch: Ausbruch über 190,00 $)" in text and "🔎 Im Blick: SAP (Short)" in text
    assert "⏰ Gleich: 14:30 USA: Inflationsdaten (CPI)" in text
    abends = LiveEngine.marktupdate_text(e, jetzt.replace(hour=21))
    assert "🛒 Heute kommt kein neues Kaufsignal mehr" in abends and "Fast so weit" not in abends and "Im Blick" not in abends


def test_makro_nur_gewuenschte_laender():
    from signal_system.config import lade_config
    from signal_system.kalender import Kalender, Termin
    cfg = lade_config()
    cfg["termine"] = {**cfg.get("termine", {}), "makro_laender": ["USD"], "manuell": []}
    termine = [Termin("2026-12-17", "makro", "EZB-Zinsentscheid", land="EUR"),
               Termin("2026-12-17", "makro", "USA: Einzelhandelsumsatz", land="USD"),
               Termin("2026-12-17", "makro", "EZB-Pressekonferenz"),  # alter Speicherstand ohne Land
               Termin("2026-12-17", "zahlen", "Quartalszahlen", "MU")]
    from datetime import date
    kal = Kalender._mit_manuellen(termine, "2026-12-14T07:00:00+01:00", cfg, date(2026, 12, 14))
    assert sorted(t.titel for t in kal.termine) == ["Quartalszahlen", "USA: Einzelhandelsumsatz"]


# ---------------------------------------------------------------- Kalender in der App
def test_amtliche_termine_springen_ein_wo_der_wirtschaftskalender_aufhoert(cfg, ordner, monkeypatch):
    """Der Feed kennt nur zwei Wochen. Danach gelten die Pläne der US-Behörden, in seinen Wochen nur er (dort steht, was verschoben wurde)."""
    feed = {"thisweek": [{"title": "CPI m/m", "country": "USD", "date": "2027-01-14T08:30:00-05:00", "impact": "High"},  # verschoben, geplant war der 13.
                         {"title": "Bank Holiday", "country": "JPY", "date": "2027-01-11T00:00:00-05:00", "impact": "Holiday"},
                         {"title": "Egal", "country": "GBP", "date": "2027-01-15T04:30:00-05:00", "impact": "Low"}]}
    monkeypatch.setattr(kalender_mod.requests, "get", lambda url, **_: FakeAntwort(200, next((v for k, v in feed.items() if k in url), None)))
    monkeypatch.setattr(kalender_mod, "_yahoo_zahlen", lambda *a: [])
    monkeypatch.setattr(kalender_mod, "_yfinance_zahlen", lambda *a: None)
    kal = Kalender.abrufen(cfg, datetime(2027, 1, 11, 8, 0, tzinfo=BERLIN))
    assert [(t.datum, t.titel) for t in kal.termine] == [("2027-01-14", "USA: Inflationsdaten (CPI)"), ("2027-01-27", "Fed-Zinsentscheid"), ("2027-01-28", "USA: Kerninflation (PCE)")]
    fern = {t.datum: (t.titel, t.zeitpunkt.astimezone(BERLIN).strftime("%H:%M")) for t in kal.fern}
    assert fern["2027-03-17"] == ("Fed-Zinsentscheid", "19:00"), "dann gilt in den USA schon Sommerzeit"
    assert fern["2027-04-13"][0] == "USA: Inflationsdaten (CPI)" and max(fern) <= "2027-04-21"
    # Antwortet der Feed gar nicht, fehlt trotzdem nichts Wichtiges
    feed.clear()
    monkeypatch.setattr(kalender_mod.requests, "get", lambda url, **_: FakeAntwort(503, None))
    assert "2027-01-13" in [t.datum for t in Kalender.abrufen(cfg, datetime(2027, 1, 11, 8, 0, tzinfo=BERLIN)).termine]


def test_amtliche_termine_sind_handelstage_mit_deutschem_namen():
    from signal_system.live_logik import handelstag
    for name, _, tage in kalender_mod.AMTLICH:
        assert tage == sorted(set(tage)) and all(handelstag("US", t) for t in tage), name
        assert kalender_mod._makro_name(name, "USD").removeprefix("USA: ") != name
    entscheide = next(tage for name, _, tage in kalender_mod.AMTLICH if name == "FOMC Statement")
    assert len(entscheide) == 7 and not any(t.month in (10, 12) for t in entscheide), "Plan der Notenbank vom 12.11.2026"


def test_quartalszahlen_aller_aktien_mit_einer_anfrage(cfg, monkeypatch):
    """Yahoo nennt Uhrzeit und ob der Tag nur geschätzt ist. Vergangene Zahlen und fremde Kürzel zählen nicht."""
    def ts(monat, tag, stunde, minute=0, jahr=2027):
        return datetime(jahr, monat, tag, stunde, minute, tzinfo=kalender_mod.NEW_YORK).timestamp()
    antwort, anfragen = [
        {"symbol": "META", "earningsTimestamp": ts(1, 27, 16), "earningsTimestampStart": ts(1, 27, 16), "earningsTimestampEnd": ts(1, 27, 16), "isEarningsDateEstimate": False},
        {"symbol": "NVDA", "earningsTimestamp": ts(11, 18, 16, jahr=2026), "earningsTimestampStart": ts(2, 24, 16), "earningsTimestampEnd": ts(3, 1, 16), "isEarningsDateEstimate": True},
        {"symbol": "JPM", "earningsTimestampStart": ts(1, 14, 7), "earningsTimestampEnd": ts(1, 14, 7)},
        {"symbol": "AVGO", "earningsTimestamp": ts(3, 3, 16), "earningsTimestampStart": ts(3, 3, 16), "earningsTimestampEnd": ts(3, 3, 16), "isEarningsDateEstimate": False},
        {"symbol": "XYZ", "earningsTimestampStart": ts(1, 14, 7)}, {"symbol": "AMD", "earningsTimestamp": ts(11, 3, 16, jahr=2026)}, {"symbol": "TSLA"}], []

    class Yf:
        def get_raw_json(self, url, params=None, timeout=30):
            anfragen.append(params["symbols"])
            if antwort is None:
                raise ValueError("Yahoo sagt nein")
            return {"quoteResponse": {"result": antwort}}
    monkeypatch.setitem(sys.modules, "yfinance.data", SimpleNamespace(YfData=Yf))
    termine = {t.symbol: t for t in kalender_mod._yahoo_zahlen(["META", "NVDA", "JPM", "AMD", "TSLA", "AVGO"], date(2026, 12, 24), date(2027, 4, 3))}
    assert anfragen == ["META,NVDA,JPM,AMD,TSLA,AVGO"] and set(termine) == {"META", "NVDA", "JPM", "AVGO"}
    assert termine["AVGO"].geschaetzt and not termine["AVGO"].zusatz, "so weit voraus ist kaum ein Tag schon angekündigt"
    assert termine["META"].kurz({"META": "Meta"}) == "Mi 27.01. Quartalszahlen Meta (nach Börsenschluss)"
    assert termine["JPM"].zusatz == "vor Börsenöffnung" and termine["NVDA"].kurz() == "Mi 24.02. Quartalszahlen (voraussichtlich)"
    antwort = None
    assert kalender_mod._yahoo_zahlen(["META"], date(2026, 12, 24), date(2027, 4, 3)) == []


def test_antwortet_yahoo_nicht_bleiben_die_alten_zahlentermine(cfg, ordner, monkeypatch):
    zahlen = [[Termin("2027-01-27", "zahlen", "Quartalszahlen", "META"), Termin("2027-02-24", "zahlen", "Quartalszahlen", "NVDA", geschaetzt=True)], []]
    monkeypatch.setattr(Kalender, "abrufen", classmethod(lambda cls, c, jetzt=None: cls._mit_manuellen(
        zahlen.pop(0) + [Termin("2027-01-08", "makro", "USA: Arbeitsmarktbericht", land="USD")], jetzt.isoformat(), c, jetzt.date())))
    jetzt, datei = datetime(2026, 12, 28, 8, 0, tzinfo=BERLIN), kalender_mod.ordner("data") / "kalender.json"
    datei.write_text(json.dumps({"stand": jetzt.isoformat(), "termine": []}), encoding="utf-8")  # von vor dem Kalender in der App: Da fehlt alles, was weiter weg ist
    k1, k2 = Kalender.lade(cfg, jetzt=jetzt), Kalender.lade(cfg, jetzt=jetzt + timedelta(hours=8))
    assert not zahlen, "beide Male neu geholt"
    assert Kalender.lade(cfg, jetzt=jetzt + timedelta(hours=9)).fern == k2.fern, "eine Stunde später reicht der gespeicherte"
    for k in (k1, k2):
        assert [t.symbol for t in k.termine + k.fern if t.art == "zahlen"] == ["META", "NVDA"] and k.fern[-1].geschaetzt
        assert [t.datum for t in k.termine] == ["2027-01-08"], "was weiter weg ist, darf in keiner Meldung auftauchen"
        assert k.naechste_zahlen("META") is None


def test_besondere_boersentage():
    from signal_system.app_kalender import boersentag
    texte = {tag: " | ".join(f"{z['n']}: {z.get('z', '')} {z.get('x', '')}" for z in boersentag(tag)) for tag in (date(2026, 12, 20) + timedelta(days=i) for i in range(400))}
    besonders = [t for t, text in texte.items() if text]
    assert besonders == [date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 15),
                         date(2027, 3, 26), date(2027, 3, 29), date(2027, 5, 31), date(2027, 6, 18), date(2027, 7, 5), date(2027, 9, 6), date(2027, 11, 1), date(2027, 11, 25), date(2027, 11, 26),
                         date(2027, 12, 24), date(2027, 12, 30), date(2027, 12, 31), date(2028, 1, 17)]
    assert texte[date(2026, 12, 24)].startswith("Trade Republic wohl zu: Heiligabend. Die US-Börse hat bis 19 Uhr offen.") and "am Mo 28.12." in texte[date(2026, 12, 24)]
    assert "wohl nur bis 14 Uhr" in texte[date(2026, 12, 30)] and "bis Mo 04.01." in texte[date(2026, 12, 30)]
    assert texte[date(2027, 1, 18)].startswith("US-Börse geschlossen: Martin-Luther-King-Tag")
    assert "bis Do 25.03." in texte[date(2027, 3, 15)] and "bis Fr 05.11." in texte[date(2027, 11, 1)], "Karfreitag zählt nicht mehr"
    assert texte[date(2027, 11, 26)].startswith("US-Börse schließt schon um 19 Uhr")
    assert texte[date(2027, 12, 24)].startswith("Börsen geschlossen: Heiligabend"), "fällt der 25. auf einen Samstag, hat die US-Börse am 24. zu"


def test_kalenderzeilen_fuer_die_app(cfg):
    from signal_system import push
    from signal_system.app_kalender import ERKLAERT, SONST, kalender_daten
    um = "2027-01-28T14:30:00+01:00"
    cfg["watchlist"] = [{"symbol": "META", "name": "Meta", "region": "US"}, {"symbol": "NVDA", "name": "Nvidia", "region": "US"}]
    termine = [Termin("2027-01-28", "makro", kalender_mod._makro_name(name, "USD"), zeit=um, land="USD", original=name, zusatz=zusatz) for name, zusatz in (
        ("Unemployment Claims", "zuletzt 214 Tsd."), ("Core PCE Price Index m/m", "Prognose 0,2 %"), ("Advance GDP q/q", "Prognose 2,1 %, zuletzt 3,0 %"))]
    termine += [Termin("2027-01-13", "makro", "USA: Inflationsdaten (CPI)", zeit="2027-01-13T14:30:00+01:00", original=o, zusatz=x) for o, x in (("CPI m/m", "Monat"), ("CPI y/y", "Jahr"))]
    termine += [Termin("2027-01-27", "zahlen", "Quartalszahlen", "META", zusatz="nach Börsenschluss"), Termin("2027-02-24", "zahlen", "Quartalszahlen", "NVDA", geschaetzt=True),
                Termin("2027-01-20", "zahlen", "Quartalszahlen", "NFLX"), Termin("2027-01-27", "makro", "Fed-Zinsentscheid", zeit="2027-01-27T20:00:00+01:00"),
                Termin("2026-12-22", "makro", "Vorbei"), Termin("2027-05-01", "makro", "Zu weit weg")]
    jetzt = datetime(2026, 12, 24, 18, 0, tzinfo=BERLIN)
    d = kalender_daten(Kalender._mit_manuellen(termine, "", cfg, jetzt.date()), cfg, jetzt)
    assert d["bis"] == "2027-04-03" and d["t"] == int(jetzt.timestamp())
    zeilen = [(z["d"][5:], z["a"], z["n"]) for z in d["k"] if z["a"] != "b"]
    assert zeilen == [("01-13", "w", "Inflationsdaten (CPI)"), ("01-27", "w", "Fed-Zinsentscheid"), ("01-27", "z", "Meta"), ("01-28", "w", "Kerninflation (PCE)"), ("02-24", "z", "Nvidia")]
    mal = {z["d"][5:] + z["a"]: z for z in d["k"]}
    assert mal["01-13w"] == {"d": "2027-01-13", "u": "14:30", "a": "w", "n": "Inflationsdaten (CPI)", "z": "Jahr", "x": dict(ERKLAERT)["Inflationsdaten"]}, "die Jahresrate"
    assert mal["01-28w"]["x"].endswith("Zur selben Zeit: Bruttoinlandsprodukt, Erstanträge Arbeitslosenhilfe.")
    assert mal["01-27z"] == {"d": "2027-01-27", "a": "z", "n": "Meta", "s": "META", "z": "nach Börsenschluss"} and mal["02-24z"]["v"] == 1
    assert d["k"][0]["a"] == "b" and d["k"][0]["d"] == "2026-12-24"
    # Jeder Name, den der Wirtschaftskalender hier bekommt, hat eine eigene Erklärung (sonst passt der allgemeine Satz)
    ohne = [name for teil, name, _ in kalender_mod.MAKRO_NAMEN if "EZB" not in name and "ZEW" not in name and "ifo" not in name and not any(name.startswith(a) for a, _ in ERKLAERT)]
    assert ohne == ["Fed-Prognosen", "Stundenlöhne", "Arbeitslosenquote", "Bestellungen langlebiger Güter"] and SONST
    # Dazu, was sich zu den Aktien selten ändert: Sprünge nach Zahlen, ISIN und die Bewegung an einem gewöhnlichen Tag
    assert (d["q"], d["i"], d["m"]) == ({}, {}, {})
    cfg["watchlist"][0]["isin"] = "US30303M1027"
    zeile = ["2026-10-28", "n", -62, -123, -55, -113]
    mehr = kalender_daten(Kalender([], ""), cfg, jetzt, {"META": [zeile], "NVDA": [], "ALT": [zeile]},
                          [{"symbol": "META", "kurs": 640.0, "atr": 13.5}, {"symbol": "NVDA", "kurs": 180.0}, {"symbol": "ALT", "kurs": 10.0, "atr": 1.0}])
    assert (mehr["q"], mehr["i"], mehr["m"]) == ({"META": [zeile]}, {"META": "US30303M1027"}, {"META": 0.021}), "nur beobachtete Aktien, und nur, was da ist"
    # Ein voller Kalender passt bequem in einen Eintrag
    zufall = np.random.default_rng(1)
    voll = {**d, "k": [{**z, "d": f"2027-02-{1 + i % 28:02}"} for i, z in enumerate(d["k"] * 8)],
            "q": {f"AK{i}": [[f"{2025 + q // 4}-{1 + q % 4 * 3:02}-{15 + i // 2}", "vn"[i % 2], *map(int, zufall.integers(-150, 150, 4))] for q in range(8)] for i in range(20)},
            "i": {f"AK{i}": f"US{zufall.integers(10**9, 10**10)}" for i in range(20)}, "m": {f"AK{i}": 0.02 + i / 1000 for i in range(20)}}
    assert len(d["k"]) * 8 > 100 and len(push.b64(push.einpacken(voll, b"k" * 32, "kalender"))) < 9000
