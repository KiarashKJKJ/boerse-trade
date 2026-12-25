"""Simulierter Handelstag im Live-Modus (künstliche Kurse, kein Netzwerk, kein Telegram)."""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hilfen import BERLIN, NEW_YORK, kunstkurs, schreibe_intraday, schreibe_tageskurse, tagesbalken, vorsichtig  # noqa: E402
from signal_system import live_engine, newsalarm, tageslauf  # noqa: E402
from signal_system.config import lade_config  # noqa: E402
from signal_system.kalender import Kalender, Termin  # noqa: E402
from signal_system.news import Meldung  # noqa: E402
from signal_system.report import eur  # noqa: E402

TAG = datetime(2026, 12, 9)  # Mittwoch
VORTAG = datetime(2026, 12, 8)


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    for v in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "FINNHUB_API_KEY", "X_BEARER_TOKEN"):
        monkeypatch.delenv(v, raising=False)
    cfg = vorsichtig(lade_config())
    cfg["ki"]["modus"] = "aus"
    cfg["watchlist"] = [a for a in cfg["watchlist"] if a["symbol"] in ("NVDA", "SAP.DE")]
    ende = TAG - timedelta(days=1)
    schreibe_tageskurse(tmp_path, {
        "NVDA": kunstkurs(0.002, seed=13, ende=ende),
        "SAP.DE": kunstkurs(0.0008, seed=12, ende=ende),
        "^GDAXI": kunstkurs(-0.0005, seed=10, ende=ende),
        "^GSPC": kunstkurs(0.0008, seed=11, ende=ende),
        "^VIX": kunstkurs(0.0, vola=0.01, seed=99, start=16, ende=ende),
    })
    _index_intraday(tmp_path, "^GSPC", NEW_YORK, "09:30", 5000.0, aenderung=0.003)
    _index_intraday(tmp_path, "^VIX", NEW_YORK, "09:30", 16.0, aenderung=0.01)
    _index_intraday(tmp_path, "^GDAXI", BERLIN, "09:00", 20000.0, aenderung=0.001, anzahl=102)
    _index_intraday(tmp_path, "SAP.DE", BERLIN, "09:00", 100.0, aenderung=0.0, anzahl=102)
    kal = Kalender([Termin("2026-12-09", "makro", "USA: Inflationsdaten (CPI)",
                           zeit="2026-12-09T14:30:00+01:00")], TAG.isoformat())
    monkeypatch.setattr(tageslauf, "lade_kalender", lambda *a, **k: kal)
    nachrichten = {"inhalt": {}}
    monkeypatch.setattr(tageslauf, "sammle_nachrichten", lambda *a, **k: {})
    monkeypatch.setattr(newsalarm, "sammle_nachrichten", lambda *a, **k: nachrichten["inhalt"])
    nachrichten_liste: list[str] = []
    engine = live_engine.LiveEngine(cfg, senden=nachrichten_liste.append, kalender=kal, log=lambda t: None)
    return SimpleUmgebung(tmp_path, cfg, engine, nachrichten_liste, nachrichten)


class SimpleUmgebung:
    def __init__(self, pfad, cfg, engine, gesendet, nachrichten):
        self.pfad, self.cfg, self.engine, self.gesendet, self.nachrichten = pfad, cfg, engine, gesendet, nachrichten


def _um(h: int, m: int) -> datetime:
    return datetime(TAG.year, TAG.month, TAG.day, h, m, tzinfo=BERLIN)


def _index_intraday(pfad, symbol, tz, start, schlusskurs, aenderung=0.002, anzahl=78):
    vortag = tagesbalken(VORTAG, start, anzahl, [schlusskurs] * anzahl, volumen=0, tz=tz)
    ziel = schlusskurs * (1 + aenderung)
    heute = tagesbalken(TAG, start, anzahl, [schlusskurs + (ziel - schlusskurs) * (i + 1) / anzahl for i in range(anzahl)],
                        volumen=0, tz=tz)
    schreibe_intraday(pfad, symbol, vortag + heute, vortag=schlusskurs)


def test_handelstag_einstieg_stop_bilanz(umgebung):
    u = umgebung
    e = u.engine

    # 07:30 – noch nichts zu tun
    assert e.tick(_um(7, 30)) == []

    # 08:00 – Tagesbericht wird automatisch erstellt
    msgs = e.tick(_um(8, 0))
    assert len(msgs) == 2 and msgs[0].startswith("📊 Börsen-Signale Mi 09.12.2026")
    fahrplan = msgs[1]
    assert fahrplan.startswith("🗓 Fahrplan heute (Mi 09.12.)") and "15:30 US-Börsen öffnen" in fahrplan
    assert "14:30 ⚠️ USA: Inflationsdaten (CPI)" in fahrplan and "Nvidia (Long)" in fahrplan
    assert fahrplan.index("09:30") < fahrplan.index("14:30") < fahrplan.index("15:30"), "nach Uhrzeit sortiert"
    assert "🟢 LONG-Kandidat Nvidia" in msgs[0] and "JETZT LONG" in msgs[0]  # Hinweis auf Live-Einstieg
    assert "14:30 USA: Inflationsdaten (CPI)" in msgs[0]
    daten = json.loads((u.pfad / "ausgabe" / "aktuell.json").read_text(encoding="utf-8"))
    nvda = next(s for s in daten["signale"] if s["symbol"] == "NVDA")
    assert nvda["aktion"] == "LONG" and nvda["region"] == "US" and nvda["risiko_score"] >= 1
    assert e.tick(_um(8, 5)) == [], "Bericht nur einmal pro Tag"

    # 13:50 – Vorwarnung vor den US-Inflationsdaten (14:30), nur einmal
    msgs = e.tick(_um(13, 50))
    assert len(msgs) == 1 and msgs[0].startswith("⏰ In 40 Min (14:30 Uhr): USA: Inflationsdaten (CPI)\nInflation über der Prognose ist meist schlecht")
    assert "Von 14:00 bis 15:00 kommen keine neuen Kaufsignale." in msgs[0]
    assert e.tick(_um(13, 55)) == []

    # Intraday-Kurse: Eröffnungsspanne, dann Ausbruch nach oben, später Absturz unter den Stop
    p0, atr = nvda["kurs"], nvda["atr"]
    stop_abstand = nvda["position"]["stop_abstand"] * p0
    preise = [p0, p0 + 0.15 * atr, p0 - 0.1 * atr, p0 + 0.1 * atr, p0, p0 + 0.05 * atr]        # 9:30–9:55 NY
    preise += [p0 + 0.15 * atr + 0.04 * atr * i for i in range(1, 7)]                           # 10:00–10:25 Ausbruch
    hoch = preise[-1]
    preise += [hoch - (stop_abstand + 0.5 * atr) * i / 6 for i in range(1, 7)]                   # 10:30–10:55 Absturz
    preise += [preise[-1]] * 6
    vortag = tagesbalken(VORTAG, "09:30", 78, [p0] * 78, volumen=1000)
    heute = tagesbalken(TAG, "09:30", len(preise), preise, volumen=2000, spanne=0.01 * atr)
    schreibe_intraday(u.pfad, "NVDA", vortag + heute, vortag=p0)

    # 15:15 – Ausblick auf den US-Start, nicht früher
    assert e.tick(_um(15, 14)) == []
    msgs = e.tick(_um(15, 15))
    assert len(msgs) == 1 and msgs[0].startswith("🇺🇸 Um 15:30 startet die US-Börse: ")
    assert "15:30–15:45: keine neuen Einstiege" in msgs[0] and "Nvidia (Long)" in msgs[0]

    # 15:50 – US-Börse offen: Start-Bilanz, aber noch Eröffnungsphase (Einstieg erst ab 16:00)
    msgs = e.tick(_um(15, 50))
    assert len(msgs) == 1 and msgs[0].startswith("🇺🇸 US-Start (15:30 Uhr): S&P 500"), msgs
    assert e.tick(_um(15, 55)) == []

    # 16:21 (10:21 New York) – Ausbruch bestätigt -> JETZT LONG, Papierdepot kauft
    msgs = e.tick(_um(16, 21))
    assert len(msgs) == 1, msgs
    assert msgs[0].startswith("🟢 JETZT LONG KAUFEN: Nvidia (NVDA)")
    assert "🎰 Zock-Variante" in msgs[0] and "heute noch schließen" in msgs[0], "Spielgeld-Variante mit hohem Hebel"
    assert "✓ Ausbruch über " in msgs[0] and "Knock-out Long" in msgs[0]
    assert "Risiko" in msgs[0] and "Knock-out-Wahrscheinlichkeit" in msgs[0]
    offen = e.depot.offene()
    assert len(offen) == 1 and offen[0].symbol == "NVDA" and offen[0].hebel >= 2
    assert e.tick(_um(16, 26)) == [], "kein zweiter Einstieg"

    # Status per Telegram-Befehl
    status = e.befehl("status", jetzt=_um(16, 30))
    assert "Nvidia Long" in status and "Offene Positionen (1)" in status
    assert "Nvidia" in e.befehl("aktie", "nvda") and "LONG" in e.befehl("signale", jetzt=_um(16, 30))

    # 17:05 – Absturz unter den Stop -> JETZT VERKAUFEN
    msgs = e.tick(_um(17, 5))
    assert len(msgs) == 1 and msgs[0].startswith("🛑 JETZT LONG VERKAUFEN (Stop erreicht): Nvidia"), msgs
    assert "−" in msgs[0]  # Verlust
    t = e.depot.trades[0]
    assert t.status == "geschlossen" and t.grund == "stop" and t.ergebnis_eur < 0
    # Verlust = Einsatz x Hebel x Stop-Abstand + Spread + Gebühren – höchstens ~1 % des Kapitals
    erwartet = -t.einsatz * (t.hebel * (1 - t.stop_start / t.einstieg) + u.cfg["live"]["papier_spread"]) - 2.0
    assert t.ergebnis_eur == pytest.approx(erwartet, abs=3.0)
    assert t.ergebnis_eur > -0.01 * u.cfg["konto"]["kapital_eur"] - t.einsatz * 0.01 - 3
    assert e.tick(_um(17, 10)) == [], "nach dem Stop kein neuer Einstieg am selben Tag"

    # 22:20 – Abendbilanz
    msgs = e.tick(_um(22, 20))
    assert len(msgs) == 1 and msgs[0].startswith("🌙 Bilanz Mi 09.12.")
    assert "❌ Nvidia Long" in msgs[0] and "Stop" in msgs[0] and "Seit Start: 1 Trade," in msgs[0]
    assert e.tick(_um(22, 40)) == []

    # Zustand übersteht einen Neustart (wichtig für GitHub Actions)
    e2 = live_engine.LiveEngine(u.cfg, senden=u.gesendet.append, kalender=e._kalender_fest, log=lambda t: None)
    assert e2.zustand["abendbilanz"] == "2026-12-09" and len(e2.depot.trades) == 1
    assert e2.tick(_um(22, 45)) == []


def test_news_gegen_position_und_pause(umgebung):
    u = umgebung
    e = u.engine
    e.tick(_um(8, 0))  # Tagesbericht
    # Position direkt eröffnen (als hätte das System eingekauft)
    daten = json.loads((u.pfad / "ausgabe" / "aktuell.json").read_text(encoding="utf-8"))
    nvda = next(s for s in daten["signale"] if s["symbol"] == "NVDA")
    from signal_system.risk import berechne_position
    pos = berechne_position("LONG", nvda["kurs"], nvda["atr"], 0.5, u.cfg)
    e.depot.eroeffnen(nvda, nvda["kurs"], pos, _um(16, 10))
    p0 = nvda["kurs"]
    vortag = tagesbalken(VORTAG, "09:30", 78, [p0] * 78, volumen=1000)
    heute = tagesbalken(TAG, "09:30", 24, [p0] * 24, volumen=1000)
    schreibe_intraday(u.pfad, "NVDA", vortag + heute, vortag=p0)

    # Erster News-Durchlauf merkt sich nur den Bestand
    alt = Meldung("Nvidia stellt neue Chips vor", "l", "Q", datetime.now(BERLIN))
    alt.symbole.add("NVDA")
    u.nachrichten["inhalt"] = {"NVDA": [alt]}
    assert [m[:12] for m in e.tick(_um(16, 20))] == ["🇺🇸 US-Start "], "nur die US-Start-Meldung, keine News"

    # Pause: neue SAP-News ohne Position werden verschluckt, Nvidia-News (offene Position) nicht
    e.befehl("pause")
    neu = Meldung("Nvidia: Gewinnwarnung – Behörden ermitteln wegen Bilanzbetrug", "l", "Q", datetime.now(BERLIN))
    neu.symbole.add("NVDA")
    sap = Meldung("SAP Aktie bricht ein nach Gewinnwarnung", "l2", "Q", datetime.now(BERLIN))
    sap.symbole.add("SAP.DE")
    u.nachrichten["inhalt"] = {"NVDA": [neu, alt], "SAP.DE": [sap]}
    msgs = e.tick(_um(16, 31))
    texte = "\n".join(msgs)
    assert "📰 News" in texte and "Nvidia" in texte and "Widerspricht deinem LONG" in texte
    assert "SAP" not in texte.split("📰 JETZT LONG VERKAUFEN")[0], "SAP-News während der Pause unterdrückt"
    # Gegen-Nachricht nach dem Einstieg -> Papierdepot steigt aus (nächste fertige Kerze)
    assert any(m.startswith("📰 JETZT LONG VERKAUFEN – Nachricht dagegen: Nvidia") for m in msgs), msgs
    assert e.depot.trades[0].grund == "news"
    e.befehl("weiter")
    assert e.zustand["pause"] is False


def test_trend_kandidaten_an_absturztag(umgebung):
    e = umgebung.engine
    sig = {"symbol": "NVDA", "name": "Nvidia", "region": "US", "aktion": "LONG", "score": 0.5, "atr": 4.0,
           "position": {"hebel": 5}}
    schon = e._live_kandidaten([sig])
    assert [s["_richtung"] for s in schon] == ["LONG"]
    # Nasdaq/S&P stark im Minus → zusätzlich SHORT-Kandidat, ohne den Long-Plan vom Morgen
    trend = e._trend_kandidaten([sig], schon, {"US": {"veraenderung": -0.015}})
    assert len(trend) == 1 and trend[0]["_richtung"] == "SHORT" and trend[0]["_kandidat"]
    assert trend[0]["position"] is None and "Minus" in trend[0]["_trend"]
    # Kleine Bewegung oder anderer Markt → nichts
    assert e._trend_kandidaten([sig], schon, {"US": {"veraenderung": -0.003}}) == []
    assert e._trend_kandidaten([sig], schon, {"DE": {"veraenderung": -0.02}}) == []
    # Schon als SHORT markiert → nicht doppelt
    short = {**sig, "aktion": "SHORT"}
    assert e._trend_kandidaten([short], e._live_kandidaten([short]), {"US": {"veraenderung": -0.02}}) == []


def test_trend_kandidaten_begrenzt_und_sortiert(umgebung):
    e = umgebung.engine
    e.cfg["live"]["trend"] = {"aktiv": True, "markt_prozent": 1.0, "max_pruefungen": 2}
    sigs = [{"symbol": f"X{i}", "name": f"X{i}", "region": "US", "aktion": "ABWARTEN", "score": sc, "atr": 1.0}
            for i, sc in enumerate([0.1, -0.4, -0.1, 0.3])]
    trend = e._trend_kandidaten(sigs, [], {"US": {"veraenderung": -0.02}})
    assert [s["symbol"] for s in trend] == ["X1", "X2"]  # die schwächsten zuerst für SHORT


def test_ausstieg_sagt_klar_verkaufen(umgebung):
    from signal_system.papierdepot import PapierTrade
    t = PapierTrade(id="1", symbol="NFLX", name="Netflix", richtung="SHORT", region="US", waehrung="$",
                    einstieg=60.0, zeit=_um(16, 5).isoformat(), hebel=2.0, ko=None, stop=62.0, stop_start=62.0,
                    ziel=54.0, einsatz=50.0, haltetage=10)
    t.ausstieg, t.rendite, t.ergebnis_eur = 54.0, 0.2, 10.0
    text = umgebung.engine._ausstieg_text(t, "ziel", "Ziel erreicht")
    assert "JETZT in Trade Republic verkaufen" in text and "um 16:05" in text


def test_fokus_nur_eigene_werte(umgebung, monkeypatch):
    e, gesendet = umgebung.engine, umgebung.gesendet
    jetzt = _um(10, 0)
    monkeypatch.setattr(live_engine, "datetime", type("D", (datetime,), {"now": classmethod(lambda c, tz=None: jetzt)}))
    e.setze_fokus(["sap.de"], 120, jetzt)
    assert gesendet[-1].startswith("🎯 Fokus an bis 12:00: nur noch SAP")
    n = len(gesendet)
    e.senden("🟢 JETZT LONG: Nvidia (NVDA)\nKurs 100 $")
    assert len(gesendet) == n  # unterdrückt
    e.senden("📰 SAP: Nachrichtenlage positiv")
    e.senden("🚨 Markt-Schock: DAX −2 %")
    assert len(gesendet) == n + 2
    e._fokus(jetzt)
    assert gesendet[-1].startswith("🎯 Zwischenstand 10:00") and "SAP" in gesendet[-1]
    e._fokus(jetzt + timedelta(minutes=3))
    assert gesendet[-1].startswith("🎯 Zwischenstand 10:00")  # erst nach 10 Min wieder
    e._fokus(jetzt + timedelta(minutes=121))
    assert gesendet[-1] == "🎯 Fokus beendet – ab jetzt wieder alle Signale."
    assert not e.fokus_aktiv(jetzt + timedelta(minutes=121))


def test_produkt_suche_bereich():
    text = live_engine.produkt_suche("Meta", True, 100.0, 90.0, "$")
    assert "zwischen 85,00 $ und 90,00 $" in text and "6,7–10,0x" in text and "Spread" in text
    text = live_engine.produkt_suche("Netflix", False, 100.0, 110.0, "$")
    assert "zwischen 110,00 $ und 115,00 $" in text and "Short" in text


def test_nur_us_werte_ohne_xetra_und_ohne_alte_signale(umgebung, monkeypatch):
    from signal_system.papierdepot import PapierTrade
    e, gesendet = umgebung.engine, umgebung.gesendet
    e.cfg["watchlist"] = [a for a in e.cfg["watchlist"] if a["symbol"] == "NVDA"]
    # Fahrplan ohne deutsche Börsenzeiten
    fahrplan = e.fahrplan_text(_um(7, 45))
    assert "Xetra" not in fahrplan and "15:30 US-Börsen öffnen" in fahrplan and "Trade Republic" not in fahrplan
    # Heiligabend: US-Börse bis 19 Uhr offen, die deutschen zu
    fahrplan = e.fahrplan_text(datetime(2026, 12, 24, 7, 45, tzinfo=BERLIN))
    assert "⚠️ Heiligabend: Die deutschen Börsen haben zu. In Trade Republic kannst du heute wahrscheinlich nichts kaufen oder verkaufen." in fahrplan
    assert "19:00 US-Börsen schließen heute früher (halber Handelstag)" in fahrplan
    hinweis = {tag: live_engine.handel_hinweis(datetime(2026, 12, tag, 15, 0, tzinfo=BERLIN)) for tag in (23, 24, 28, 29, 30, 31)}
    assert {tag for tag, text in hinweis.items() if text} == {24, 30, 31} and hinweis[31].startswith("⚠️ Silvester: "), hinweis
    # Letzter Handelstag des Jahres: Um 14 Uhr ist hier Schluss, die US-Börse macht erst danach auf
    assert hinweis[30].endswith("seit 14 Uhr zu. In Trade Republic kannst du wahrscheinlich erst am Mo 04.01. wieder kaufen oder verkaufen.")
    assert "wahrscheinlich nur bis 14 Uhr" in e.fahrplan_text(datetime(2026, 12, 30, 7, 45, tzinfo=BERLIN))
    for tag in (23, 24):  # Ausblick kurz vor dem US-Start
        zeilen = e._us_vorab_text(datetime(2026, 12, tag, 15, 0, tzinfo=BERLIN), datetime(2026, 12, tag, 15, 30, tzinfo=BERLIN)).split("\n")
        assert (zeilen[1] == hinweis[24]) == (tag == 24) and zeilen[0].startswith("🇺🇸 Um 15:30 startet die US-Börse: "), zeilen
    # Altes Papier-Signal zu SAP (nicht mehr auf der Liste): still geschlossen, eine Sammelmeldung
    alt = PapierTrade(id="9", symbol="SAP.DE", name="SAP", richtung="SHORT", region="DE", waehrung="€",
                      einstieg=100.0, zeit=_um(9, 40).isoformat(), hebel=2.0, ko=None, stop=104.0,
                      stop_start=104.0, ziel=92.0, einsatz=50.0, haltetage=10, letzter_kurs=99.0)
    e.depot.trades.append(alt)
    e.zustand["beobachtet"]["SAP.DE"] = {"name": "SAP", "richtung": "SHORT", "fehlt": ["x"]}
    n = len(gesendet)
    e._aufraeumen(_um(10, 30))
    assert alt.status == "geschlossen" and alt.grund == "liste"
    assert len(gesendet) == n + 1 and gesendet[-1].startswith("🧹 Liste verkleinert: ab jetzt nur noch 1 Werte")
    assert "SAP.DE" not in e.zustand["beobachtet"]
    e._aufraeumen(_um(10, 33))
    assert len(gesendet) == n + 1, "nur einmal"


def test_news_nur_wichtiges(umgebung, monkeypatch):
    e, gesendet = umgebung.engine, umgebung.gesendet
    e.cfg["live"]["news_meldungen"] = "wichtig"
    alarme = {"NVDA": "📰 Nvidia: normal", "SAP.DE": "🚨 SAP: kritisch", "_MARKT": "📰 Gesamtmarkt: egal",
              "AVGO": "📰 Broadcom: normal"}
    bew = {"NVDA": {"kritisch": False, "stimmung": 0.7}, "SAP.DE": {"kritisch": True, "stimmung": -0.8},
           "_MARKT": {"kritisch": False, "stimmung": 0.7}, "AVGO": {"kritisch": False, "stimmung": 0.7}}
    monkeypatch.setattr(live_engine, "pruefe_news", lambda *a, **k: (dict(alarme), dict(bew)))
    monkeypatch.setattr(e.depot, "offene", lambda: [type("T", (), {"symbol": "NVDA", "richtung": "LONG"})()])
    n = len(gesendet)
    e._news(_um(16, 30))
    assert len(gesendet) == n + 1
    text = gesendet[-1]
    assert "Nvidia" in text and "SAP" in text and "Gesamtmarkt" not in text and "Broadcom" not in text


# ---------------------------------------------------------------- Dein Stil: 50 € mit 30x–150x
def _hebel_stil(cfg: dict) -> dict:
    cfg["live"].setdefault("zock", {}).update(
        aktiv=True, haupt=True, einsatz_eur=50, hebel=[150, 125, 100, 75, 50, 40, 30], min_abstand_atr=0.3,
        ziel_prozent=50, stop_prozent=50, spread=0.015, letzter_einstieg_vor_schluss_minuten=90)
    return cfg


def test_hebel_plan_passt_zur_schwankung():
    from signal_system.risk import zock_plan, zock_position
    cfg = _hebel_stil({"live": {}})
    assert zock_plan(True, 100.0, 0.02, cfg)["hebel"] == 150   # ruhige Aktie: KO 0,67 % ≥ 0,6 %
    assert zock_plan(True, 100.0, 0.03, cfg)["hebel"] == 100
    assert zock_plan(True, 100.0, 0.05, cfg)["hebel"] == 50
    wild = zock_plan(True, 100.0, 0.15, cfg)
    assert wild["hebel"] == 30 and wild["wild"], "nie unter 30x – dafür deutliche Warnung"
    pos, p = zock_position("LONG", 200.0, 6.0, cfg)            # 3 % am Tag -> 100x
    assert pos.hebel == 100 and pos.einsatz_eur == 50 and pos.haltetage == 0
    assert (pos.ko_schwelle, pos.stop, pos.ziel) == (pytest.approx(198.0), pytest.approx(199.0), pytest.approx(201.0))
    assert (pos.verlust_bei_stop_eur, pos.gewinn_bei_ziel_eur, pos.max_verlust_eur) == (25, 25, 50)
    kurz, _ = zock_position("SHORT", 200.0, 6.0, cfg)
    assert (kurz.ko_schwelle, kurz.stop, kurz.ziel) == (pytest.approx(202.0), pytest.approx(201.0), pytest.approx(199.0))
    text = live_engine.produkt_suche("Nvidia", True, 200.0, pos.ko_schwelle, "$", ko_sicher=p["ko_sicher"])
    assert "zwischen 197,00 $ und 198,00 $" in text and "67–100x" in text


def test_handelstag_hebel_stil_50_euro(umgebung):
    u, e = umgebung, umgebung.engine
    _hebel_stil(u.cfg)
    msgs = e.tick(_um(8, 0))
    assert "🟢 LONG-Kandidat Nvidia\n🎰 50 € · Knock-out ca. " in msgs[0] and "nur heute halten" in msgs[0]
    assert "Einsatz begrenzt" not in msgs[0] and "Handelstage" not in msgs[0]
    daten = json.loads((u.pfad / "ausgabe" / "aktuell.json").read_text(encoding="utf-8"))
    nvda = next(s for s in daten["signale"] if s["symbol"] == "NVDA")
    p0, atr = nvda["kurs"], nvda["atr"]
    preise = [p0, p0 + 0.15 * atr, p0 - 0.1 * atr, p0 + 0.1 * atr, p0, p0 + 0.05 * atr]   # 9:30–9:55 NY
    preise += [p0 + 0.15 * atr + 0.04 * atr * i for i in range(1, 7)]                      # 10:00–10:25 Ausbruch
    hoch = preise[-1]
    preise += [hoch * (1 + 0.004 * i) for i in range(1, 7)]                              # 10:30–10:55 weiter hoch
    preise += [preise[-1]] * 12
    vortag = tagesbalken(VORTAG, "09:30", 78, [p0] * 78, volumen=1000)
    heute = tagesbalken(TAG, "09:30", len(preise), preise, volumen=2000, spanne=0.01 * atr)
    schreibe_intraday(u.pfad, "NVDA", vortag + heute, vortag=p0)

    # 16:21 – Ausbruch bestätigt: JETZT LONG KAUFEN mit 50 € und hohem Hebel
    kauf = next(m for m in e.tick(_um(16, 21)) if m.startswith("🟢 JETZT LONG KAUFEN: Nvidia (NVDA)"))
    assert "In Trade Republic:\n1. Nvidia → Derivate → Knock-out → Long\n2. KO-Schwelle zwischen " in kauf
    assert "3. Für 50 € kaufen\n4. Sofort Stop-Loss-Order bei der Hälfte deines Kaufpreises (−25 €)\n5. Bei ca. +50 % (+25 €) verkaufen" in kauf
    assert "Spätestens um 21:15 raus, nicht über Nacht." in kauf and "\nWarum: Ausbruch über " in kauf
    assert "Zock-Variante" not in kauf and "Risiko " not in kauf and "können in Minuten ganz weg sein" in kauf
    assert len(kauf.encode()) < 1500, "kurz genug für Sperrbildschirm und eine ntfy-Nachricht mit Bild"
    t = e.depot.offene()[0]
    assert t.einsatz == 50 and t.haltetage == 0 and t.hebel in (150, 125, 100, 75, 50, 40, 30)
    assert t.ko == pytest.approx(t.einstieg * (1 - 1 / t.hebel), rel=1e-4)
    assert f"· ca. {t.hebel:g}x ·" in kauf and f"–{t.hebel:g}x)" in kauf
    # An Heiligabend steht gleich unter dem Titel, dass Trade Republic wahrscheinlich zu hat
    am_24 = e._einstieg_text(nvda, replace(t, zeit="2026-12-24T16:21:00+01:00"), live_engine.zock_position("LONG", t.einstieg, atr, u.cfg)[0], None,
                             ["Ausbruch über 100,00 $ (30-Min-Hoch)"], False)
    assert am_24.split("\n")[1].startswith("⚠️ Heiligabend: Die deutschen Börsen haben zu.") and "haben zu" not in kauf
    assert len(am_24.encode()) < 1500, len(am_24.encode())

    # Kurs steigt weiter: Zertifikat +50 % -> Gewinn mitnehmen
    msgs = e.tick(_um(17, 5))
    assert any(m.startswith("✅ JETZT LONG VERKAUFEN – Gewinn mitnehmen: Nvidia") for m in msgs), msgs
    assert t.status == "geschlossen" and t.grund == "ziel"
    assert t.ergebnis_eur == pytest.approx(50 * (0.5 - 0.015) - 2, abs=0.5)   # +25 € − Spread − 2 € Gebühren
    bilanz = e.bilanz_text(_um(22, 20))
    assert "✅ Nvidia Long: +" in bilanz and "(Ziel)" in bilanz and "Zock-Varianten" not in bilanz


def test_hebel_trade_laufende_kerze_und_tagesende(umgebung):
    from signal_system.risk import zock_position
    u, e, gesendet = umgebung, umgebung.engine, umgebung.gesendet
    _hebel_stil(u.cfg)
    p0 = 100.0
    sig = {"symbol": "NVDA", "name": "Nvidia", "region": "US", "waehrung": "$"}
    pos, _ = zock_position("LONG", p0, 2.0, u.cfg)                 # 2 % am Tag -> 150x, Stop bei −0,33 %
    assert pos.hebel == 150
    t = e.depot.eroeffnen(sig, p0, pos, _um(16, 30))
    vortag = tagesbalken(VORTAG, "09:30", 78, [p0] * 78, volumen=1000)
    heute = tagesbalken(TAG, "09:30", 78, [p0] * 78, volumen=1000)
    heute[14] = (heute[14][0], p0, p0, p0 * 0.995, p0 * 0.996, 1000)  # Kerze 16:40–16:45 fällt unter den Stop
    schreibe_intraday(u.pfad, "NVDA", vortag + heute, vortag=p0)
    assert e.puls(_um(16, 37)) == [] and t.status == "offen"
    # 16:42: Kerze läuft noch – der Stop ist trotzdem schon gerissen, also sofort melden
    msgs = e.puls(_um(16, 42))
    assert len(msgs) == 1 and msgs[0].startswith("🛑 JETZT LONG VERKAUFEN (Stop erreicht): Nvidia"), msgs
    assert "Stop-Loss-Order nicht schon ausgelöst" in msgs[0]
    assert t.grund == "stop" and t.ergebnis_eur == pytest.approx(-50 * (0.5 + 0.015) - 2, abs=0.05)
    assert not e.depot.offene() and e.puls(_um(16, 45)) == []

    # Zweiter Trade am Abend: spätestens 21:15 raus, nicht über Nacht
    t2 = e.depot.eroeffnen(sig, p0, zock_position("LONG", p0, 2.0, u.cfg)[0], _um(20, 0))
    assert e.puls(_um(21, 10)) == []
    msgs = e.puls(_um(21, 16))
    assert len(msgs) == 1 and msgs[0].startswith("⏱ JETZT LONG VERKAUFEN (Tagesende): Nvidia"), msgs
    assert "nicht über Nacht" in msgs[0] and "Stop-Loss-Order löschen" in msgs[0]
    assert t2.grund == "zeit" and t2.ergebnis_eur == pytest.approx(-50 * 0.015 - 2, abs=0.05)
    bilanz = e.bilanz_text(_um(22, 20))
    assert "(Stop)" in bilanz and "(Tagesende)" in bilanz and gesendet[-1] == msgs[0]


def test_hebel_stil_keine_kaeufe_kurz_vor_schluss(umgebung, monkeypatch):
    u, e = umgebung, umgebung.engine
    _hebel_stil(u.cfg)
    sig = {"symbol": "NVDA", "name": "Nvidia", "region": "US", "waehrung": "$", "aktion": "LONG", "score": 0.6,
           "konfidenz": 0.6, "atr": 2.0, "kurs": 100.0, "position": {"hebel": 3}, "warnungen": []}
    monkeypatch.setattr(e, "signale", lambda j: [sig])
    monkeypatch.setattr(e, "_intraday", lambda s, j: {"kurs": 100.0})
    monkeypatch.setattr(live_engine, "pruefe_einstieg", lambda *a, **k: (True, ["Ausbruch"], []))
    e._markt_ik = {}
    e._einstiege(_um(20, 35))   # 14:35 New York: zu spät für einen Tages-Trade
    assert e.depot.offene() == []
    e._einstiege(_um(20, 25))
    offen = e.depot.offene()
    assert len(offen) == 1 and offen[0].einsatz == 50 and offen[0].hebel == 150
    assert umgebung.gesendet[-1].startswith("🟢 JETZT LONG KAUFEN: Nvidia (NVDA)")


def test_hoechstens_zwei_gleiche_signale_in_zehn_minuten(umgebung, monkeypatch):
    """Rutscht der ganze Markt, wären fünf Shorts auf einmal fünfmal dieselbe Wette."""
    u, e = umgebung, umgebung.engine
    _hebel_stil(u.cfg)
    sigs = [{"symbol": s, "name": s, "region": "US", "waehrung": "$", "aktion": "SHORT", "score": -0.6, "konfidenz": 0.6,
             "atr": 2.0, "kurs": 100.0, "position": {"hebel": 3}, "warnungen": []} for s in ("A", "B", "C", "D")]
    monkeypatch.setattr(e, "signale", lambda j: sigs)
    monkeypatch.setattr(e, "_intraday", lambda s, j: {"kurs": 100.0})
    monkeypatch.setattr(live_engine, "pruefe_einstieg", lambda *a, **k: (True, ["Ausbruch unter 101,00 $"], []))
    e._markt_ik = {}
    e._einstiege(_um(16, 30))
    assert [t.symbol for t in e.depot.offene()] == ["A", "B"]
    assert e.zustand["beobachtet"]["C"]["fehlt"] == ["schon 2 Short-Signale in 10 Minuten"]
    e._einstiege(_um(16, 35))
    assert len(e.depot.offene()) == 2
    e._einstiege(_um(16, 41))
    assert [t.symbol for t in e.depot.offene()] == ["A", "B", "C", "D"]


def test_papierdepot_hebel_trade_kosten():
    from signal_system.papierdepot import Papierdepot, PapierTrade
    cfg = {"live": {"papier_spread": 0.004, "finanzierung_pa": 0.07, "zock": {"spread": 0.015}}}
    t = PapierTrade(id="1", symbol="NVDA", name="Nvidia", richtung="LONG", region="US", waehrung="$",
                    einstieg=100.0, zeit=_um(16, 30).isoformat(), hebel=100.0, ko=99.0, stop=99.5,
                    stop_start=99.5, ziel=100.5, einsatz=50.0, haltetage=0)
    # am selben Tag keine Haltekosten, nur Spread
    assert Papierdepot.rendite(t, 100.5, _um(21, 15), cfg) == pytest.approx(0.5 - 0.015)
    # über Nacht kostet der Hebel (99 x 7 % / 365)
    assert Papierdepot.rendite(t, 100.5, _um(21, 15) + timedelta(days=1), cfg) == pytest.approx(0.5 - 0.015 - 99 * 0.07 / 365)


def test_marktupdate_vor_dem_us_start(umgebung):
    """Vormittags: Futures und vorbörsliche Kurse seit dem US-Schluss, Schlagzeile, Kandidaten, Termine."""
    u, e = umgebung, umgebung.engine
    e.cfg["markt"]["update_vorboerse"] = {"Nasdaq-Future": "NQ=F"}
    e.cfg["live"]["marktupdate_stunden"] = [11]
    e.tick(_um(8, 0))  # Tagesbericht: Nvidia ist Long-Kandidat
    # Nvidia: gestern Schluss 100 $, heute vorbörslich (4:00–5:00 New York) bis 102,50 $
    vortag = tagesbalken(VORTAG, "09:30", 78, [100.0] * 78)
    vor = tagesbalken(TAG, "04:00", 13, [101.0 + 1.5 * i / 12 for i in range(13)])
    schreibe_intraday(u.pfad, "NVDA", vortag + vor, vortag=100.0)
    future = tagesbalken(VORTAG, "09:30", 78, [20000.0] * 78) + tagesbalken(TAG, "00:00", 13, [20080.0] * 13)
    schreibe_intraday(u.pfad, "NQ=F", future, vortag=20000.0)
    # gleiche Meldung zweimal im Kalender (Monats- und Jahresrate): nur einmal nennen
    e._kalender_fest.termine.append(Termin("2026-12-09", "makro", "USA: Inflationsdaten (CPI)",
                                           zeit="2026-12-09T14:30:00+01:00"))
    e.zustand["news_sperre"]["NVDA"] = {"bis": _um(13, 0).isoformat(), "zeit": _um(7, 0).isoformat(),
                                        "stimmung": 0.8, "kritisch": False, "titel": "Nvidia erhält Großauftrag"}
    text = next(m for m in e.tick(_um(11, 5)) if m.startswith("📈 Marktupdate 11:05"))
    assert "US-Börsen öffnen um 15:30" in text
    assert "Nasdaq-Future +0,4 % seit US-Schluss" in text
    assert "🌅 Vorbörslich: Nvidia +2,5 %" in text and "📰 Nvidia: Nvidia erhält Großauftrag" in text
    assert "🎯 Kandidaten heute" in text and "Nvidia Long" in text
    assert "⏰ Heute noch: 14:30 USA: Inflationsdaten (CPI)\n" in text + "\n" and text.count("Inflationsdaten") == 1
    assert not [m for m in e.tick(_um(11, 20)) if m.startswith("📈")], "nur einmal pro Stunde"


def test_marktupdate_nennt_nur_gruende_seit_dem_us_schluss(umgebung):
    """23.12.2026, 9:00: Neben „Micron +0,7 %“ seit US-Schluss stand ein Artikel vom Vorabend, warum die Aktie fällt."""
    u, e = umgebung, umgebung.engine
    vortag, vor = tagesbalken(VORTAG, "09:30", 78, [100.0] * 78), tagesbalken(TAG, "04:00", 13, [101.0 + 1.5 * i / 12 for i in range(13)])
    schreibe_intraday(u.pfad, "NVDA", vortag + vor, vortag=100.0)
    auf, abend = _um(15, 30), _um(18, 17) - timedelta(days=1)

    def text(titel: str, zeit: datetime, stimmung: float) -> str:
        e.zustand["schlagzeilen"] = {"NVDA": {"titel": titel, "zeit": zeit.isoformat(), "stimmung": stimmung, "klasse": "Exportregeln gelockert"}}
        e._merkzettel()["titel_genannt"] = []
        return e._vorboerse_text(_um(11, 5), auf)
    assert "Nvidia +2,5 %" in text("Trump allows Nvidia sales to China", _um(7, 0), 0.9)
    assert "📰 Nvidia: Trump allows Nvidia sales to China" in text("Trump allows Nvidia sales to China", _um(7, 0), 0.9), "nach dem Schluss und in dieselbe Richtung"
    for titel, zeit, stimmung in (("Trump allows Nvidia sales to China", abend, 0.9), ("House passes chip export bill", _um(7, 0), -0.9), ("Warum die Nvidia-Aktie fällt", abend, -0.9)):
        assert "📰" not in text(titel, zeit, stimmung), f"{titel} erklärt das Plus seit dem Schluss nicht"
    assert "📰 Nvidia: Trump is reviewing the bill" in text("Trump is reviewing the bill", _um(7, 0), 0.0), "Richtung offen"
    e.zustand["schlagzeilen"]["NVDA"]["zeit"] = abend.isoformat()
    assert e._schlagzeile("NVDA", _um(8, 0), mit_zeit=True) == "Trump is reviewing the bill (gestern 18:17)"
    assert e._schlagzeile("NVDA", _um(8, 0)) == "Trump is reviewing the bill"


def test_umstellung_schliesst_alte_signale_einmal(umgebung):
    from signal_system.papierdepot import PapierTrade
    from signal_system.risk import zock_position
    u, e, gesendet = umgebung, umgebung.engine, umgebung.gesendet
    alt = PapierTrade(id="7", symbol="NVDA", name="Nvidia", richtung="LONG", region="US", waehrung="$",
                      einstieg=100.0, zeit=_um(16, 0).isoformat(), hebel=2.0, ko=50.0, stop=95.0,
                      stop_start=95.0, ziel=110.0, einsatz=40.0, haltetage=10, letzter_kurs=98.0)
    e.depot.trades.append(alt)
    schreibe_intraday(u.pfad, "NVDA", tagesbalken(VORTAG, "09:30", 78, [98.0] * 78), vortag=100.0)
    e._aufraeumen(_um(9, 0))
    assert alt.status == "offen", "vorsichtiger Plan: alte Signale laufen weiter"
    _hebel_stil(u.cfg)
    neu = e.depot.eroeffnen({"symbol": "SAP.DE", "name": "SAP", "region": "DE"}, 100.0,
                            zock_position("LONG", 100.0, 2.0, u.cfg)[0], _um(10, 0))
    n = len(gesendet)
    e._aufraeumen(_um(10, 5))
    assert alt.status == "geschlossen" and alt.grund == "umstellung" and neu.status == "offen"
    assert alt.ausstieg == 98.0
    assert len(gesendet) == n + 1 and gesendet[-1].startswith("🔄 Umstellung auf deinen 50-€-Stil: 1 alte")
    assert "Nvidia Long" in gesendet[-1]
    e._aufraeumen(_um(10, 8))
    assert len(gesendet) == n + 1, "nur einmal"
    assert "(Umstellung auf 50-€-Stil)" in e.bilanz_text(_um(22, 20))


def test_was_ntfy_nicht_mehr_annahm_schickt_der_naechste_lauf(umgebung, monkeypatch):
    """Auf GitHub teilen sich viele Projekte eine Adresse. Ist deren Tageslimit bei ntfy verbraucht, darf kein Signal verloren gehen."""
    from signal_system import notify
    from signal_system.nachricht import Nachricht
    u, e = umgebung, umgebung.engine
    jetzt, geschickt = _um(16, 42), []
    monkeypatch.setattr(live_engine, "sende", lambda n, cfg: geschickt.append(n.text) or not notify.KONTINGENT.leer)
    e._an_alle(Nachricht("📰 kommt an", "news", zeit=jetzt))
    notify.KONTINGENT.leer = True
    e._an_alle(Nachricht("🟢 JETZT LONG KAUFEN: Nvidia (NVDA)\n50 €", "kauf", "NVDA", zeit=jetzt))
    e._an_alle(Nachricht("⚡ Micron −1,0 % in 5 Minuten", "alarm", "MU", zeit=jetzt - timedelta(minutes=14)))
    e._nachsenden(jetzt)
    assert len(geschickt) == 3 and len(e.zustand["nachsenden"]) == 2, "von hier aus geht heute nichts mehr"
    e.speichern()
    monkeypatch.setattr(notify, "KONTINGENT", notify.Kontingent())
    neu = live_engine.LiveEngine(u.cfg, senden=u.gesendet.append, kalender=e._kalender_fest, log=lambda t: None)
    u.gesendet.clear()
    neu._nachsenden(jetzt + timedelta(minutes=2))
    assert u.gesendet == ["🟢 JETZT LONG KAUFEN: Nvidia (NVDA)\n50 €\n⏱ Von 16:42 Uhr, kommt wegen einer Störung erst jetzt."], "den alten Alarm nicht mehr"
    neu._nachsenden(jetzt + timedelta(minutes=3))
    assert len(u.gesendet) == 1 and neu.zustand["nachsenden"] == []


def test_stand_jetzt_auf_wunsch(umgebung, monkeypatch):
    """„📍 Stand jetzt“: vor dem US-Start noch kein Kaufsignal, Kandidaten mit 50-€-Plan und Vorbörse."""
    u, e = umgebung, umgebung.engine
    _hebel_stil(u.cfg)
    e.cfg["markt"]["update_vorboerse"] = {"Nasdaq-Future": "NQ=F"}
    e.tick(_um(8, 0))  # Tagesbericht: Nvidia ist Long-Kandidat
    vortag = tagesbalken(VORTAG, "09:30", 78, [100.0] * 78)
    vor = tagesbalken(TAG, "04:00", 13, [100.0 - 1.2 * i / 12 for i in range(13)])  # vorbörslich −1,2 %
    schreibe_intraday(u.pfad, "NVDA", vortag + vor, vortag=100.0)
    future = tagesbalken(VORTAG, "09:30", 78, [20000.0] * 78) + tagesbalken(TAG, "00:00", 13, [20100.0] * 13)
    schreibe_intraday(u.pfad, "NQ=F", future, vortag=20000.0)
    text = e.jetzt_text(_um(11, 5))
    assert text.startswith("📍 Stand jetzt 11:05\n🛒 Noch kein Kaufsignal – US-Aktien kaufe ich frühestens ab 16:00")
    zeile = next(z for z in text.splitlines() if z.startswith("🟢 Nvidia Long"))
    assert "50 € · ca. " in zeile and "vorbörslich −1,2 % ✗ läuft gerade dagegen" in zeile
    assert "🌍 Nasdaq-Future +0,5 % seit US-Schluss" in text and "⏰ Heute noch: 14:30" in text

    # Nachrichten: klare Meldungen zuerst, je Aktie höchstens zwei, doppelte nur einmal
    from datetime import timezone
    def m(titel, minuten, sym):
        x = Meldung(titel, "l", "Q", (_um(11, 0) - timedelta(minutes=minuten)).astimezone(timezone.utc))
        x.symbole.add(sym)
        return x
    alle = {"NVDA": [m("Nvidia stellt neue Chips vor", 5, "NVDA"), m("Nvidia Aktie bricht ein nach Gewinnwarnung", 60, "NVDA"),
                     m("Nvidia Rekordumsatz übertrifft Erwartungen", 90, "NVDA"), m("Alt: Nvidia vor zwei Tagen", 60 * 30, "NVDA")],
            "_MARKT": [m("Märkte ruhig vor US-Daten", 10, "_MARKT")], "XYZ": [m("Fremde Aktie", 1, "XYZ")]}
    monkeypatch.setattr(live_engine._news, "sammle_nachrichten", lambda *a, **k: alle)
    news = e.news_ueberblick_text(_um(11, 5))
    zeilen = news.splitlines()
    assert zeilen[0] == "📰 Neueste Nachrichten zu deinen Aktien (letzte 12 Std.)"
    assert zeilen[1].startswith("📉 Nvidia: Nvidia Aktie bricht ein nach Gewinnwarnung (Q, 10:00)")
    assert sum("Nvidia:" in z for z in zeilen) == 2 and "Markt: Märkte ruhig vor US-Daten" in news
    assert "Fremde Aktie" not in news and "vor zwei Tagen" not in news

    # Beides zusammen auf Wunsch
    n = len(u.gesendet)
    e.ueberblick_senden(_um(11, 6))
    neu = u.gesendet[n:]
    assert len(neu) == 2 and neu[0].startswith("📍 Stand jetzt 11:06") and neu[1].startswith("📰 Neueste Nachrichten")


# ---------------------------------------------------------------- Tages-Schwerpunkt (z. B. KI-Chips)
def _chips(cfg: dict, symbole=("NVDA", "AMD"), bis="2026-12-09") -> dict:
    cfg["live"]["schwerpunkt"] = {"name": "KI-Chips", "bis": bis, "symbole": list(symbole),
                                  "index": {"Halbleiter-Index": "^SOX"}}
    return cfg


def test_schwerpunkt_gilt_nur_bis_zum_datum(tmp_path):
    import os
    from datetime import date

    import yaml
    from signal_system.config import schwerpunkt
    cfg = {"watchlist": [{"symbol": "NVDA", "name": "Nvidia"}, {"symbol": "AAPL", "name": "Apple"}],
           "live": {"schwerpunkt": {"name": "KI-Chips", "bis": "2026-12-15", "symbole": ["NVDA", "AMD"]}}}
    sp = schwerpunkt(cfg, date(2026, 12, 15))
    assert sp["name"] == "KI-Chips" and sp["symbole"] == ["NVDA"], "nur Werte, die auf der Watchlist stehen"
    assert schwerpunkt(cfg, date(2026, 12, 16)) is None, "ab dem nächsten Tag wieder normal"
    assert schwerpunkt({"watchlist": [], "live": cfg["live"]}, date(2026, 12, 15)) is None
    assert schwerpunkt({"watchlist": cfg["watchlist"], "live": {}}, date(2026, 12, 15)) is None
    # Aktien nur für den Schwerpunkt fallen nach ihrem Datum automatisch wieder von der Watchlist
    voll = yaml.safe_load(Path(os.environ["SIGNAL_CONFIG"]).read_text(encoding="utf-8"))
    voll["watchlist"] = [{"symbol": "NVDA", "name": "Nvidia", "region": "US"},
                         {"symbol": "TSM", "name": "TSMC", "region": "US", "bis": "2000-01-01"},
                         {"symbol": "INTC", "name": "Intel", "region": "US", "bis": date(2000, 1, 1)},
                         {"symbol": "ARM", "name": "Arm", "region": "US", "bis": "2999-12-31"}]
    pfad = tmp_path / "config.yaml"
    pfad.write_text(yaml.safe_dump(voll, allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert [a["symbol"] for a in lade_config(pfad)["watchlist"]] == ["NVDA", "ARM"]


def test_schwerpunkt_chips_richtung_aus_dem_kursverlauf(umgebung, monkeypatch):
    """KI-Chips: Ohne klares Tagessignal entscheidet der Kursverlauf die Richtung – hier Ausbruch nach unten."""
    u, e = umgebung, umgebung.engine
    _hebel_stil(u.cfg)
    p0, atr, jetzt = 100.0, 2.0, _um(16, 21)
    neutral = {"symbol": "NVDA", "name": "Nvidia", "region": "US", "waehrung": "$", "aktion": "ABWARTEN",
               "score": 0.05, "konfidenz": 0.0, "atr": atr, "kurs": p0, "position": None, "warnungen": []}
    schwach = {**neutral, "symbol": "AMD", "name": "AMD", "score": 0.35}            # schwacher Long-Kandidat
    stark = {**neutral, "symbol": "AVGO", "name": "Broadcom", "aktion": "SHORT", "score": -0.6,
             "position": {"hebel": 3}}                                              # echtes Short-Signal
    zahlen = {**neutral, "symbol": "MU", "name": "Micron", "warnungen": ["Quartalszahlen morgen – Kurssprung-Gefahr"]}
    signale = [neutral, schwach, stark, zahlen]
    vorher = e._live_kandidaten(signale)
    assert [(k["symbol"], k["_richtung"]) for k in vorher] == [("AVGO", "SHORT"), ("AMD", "LONG")]
    assert e._schwerpunkt_kandidaten(signale, vorher, jetzt) == vorher, "ohne Schwerpunkt alles wie gehabt"
    u.cfg["watchlist"] += [{"symbol": s, "name": s, "region": "US"} for s in ("AMD", "AVGO", "MU")]
    _chips(u.cfg, symbole=("NVDA", "AMD", "AVGO", "MU"))
    k = e._schwerpunkt_kandidaten(signale, vorher, jetzt)
    assert [(x["symbol"], x["_richtung"]) for x in k] == [("AVGO", "SHORT"), ("AMD", "AUTO"), ("NVDA", "AUTO")], \
        "echte Signale bleiben, schwache und neutrale Chips in beide Richtungen, Micron (Zahlen) nicht"
    assert e._schwerpunkt_kandidaten(signale, vorher, jetzt + timedelta(days=1)) == vorher, "nur heute"
    assert [x["symbol"] for x in e._schwerpunkt_zuerst([{"symbol": "AAPL"}, {"symbol": "NVDA"}], jetzt)] == \
        ["NVDA", "AAPL"], "Chips zuerst"

    monkeypatch.setattr(e, "signale", lambda j: [neutral])
    preise = [p0, p0 + 0.15 * atr, p0 - 0.1 * atr, p0 + 0.1 * atr, p0, p0 - 0.05 * atr]   # 9:30–9:55 NY
    preise += [p0 - 0.15 * atr - 0.04 * atr * i for i in range(1, 7)]                      # 10:00–10:25 nach unten
    vortag = tagesbalken(VORTAG, "09:30", 78, [p0] * 78, volumen=1000)
    heute = tagesbalken(TAG, "09:30", len(preise), preise, volumen=2000, spanne=0.01 * atr)
    schreibe_intraday(u.pfad, "NVDA", vortag + heute, vortag=p0)
    e._markt_ik = {}
    e._einstiege(jetzt)
    kauf = u.gesendet[-1]
    assert kauf.startswith("🔴 JETZT SHORT KAUFEN: Nvidia (NVDA)"), u.gesendet
    assert "Warum: Ausbruch unter " in kauf and "🤖 KI-Chips: Das Tagessignal war nicht eindeutig" in kauf
    assert "1. Nvidia → Derivate → Knock-out → Short\n" in kauf
    t = e.depot.offene()[0]
    assert (t.symbol, t.richtung, t.einsatz, t.haltetage) == ("NVDA", "SHORT", 50, 0)


def test_schwerpunkt_chip_block_in_bericht_update_und_stand_jetzt(umgebung):
    u, e = umgebung, umgebung.engine
    _chips(u.cfg)
    e.cfg["markt"]["update_vorboerse"] = {"Nasdaq-Future": "NQ=F"}
    bericht, fahrplan = e.tick(_um(8, 0))
    assert "🤖 Schwerpunkt heute: KI-Chips\nNvidia Long-Kandidat\nBei diesen Werten kommt ein Kaufsignal" in bericht
    assert "🤖 Schwerpunkt heute: KI-Chips – Nvidia. Hier kommt ein Kaufsignal schon beim bestätigten Ausbruch" \
        in fahrplan

    # Vor dem US-Start: Chips vorbörslich in eigener Zeile (nicht doppelt), Schlagzeile dazu
    vortag = tagesbalken(VORTAG, "09:30", 78, [100.0] * 78)
    vor = tagesbalken(TAG, "04:00", 13, [101.0 + 1.5 * i / 12 for i in range(13)])     # vorbörslich bis +2,5 %
    schreibe_intraday(u.pfad, "NVDA", vortag + vor, vortag=100.0)
    future = tagesbalken(VORTAG, "09:30", 78, [20000.0] * 78) + tagesbalken(TAG, "00:00", 13, [20080.0] * 13)
    schreibe_intraday(u.pfad, "NQ=F", future, vortag=20000.0)
    e.zustand["news_sperre"]["NVDA"] = {"bis": _um(13, 0).isoformat(), "zeit": _um(7, 0).isoformat(),
                                        "stimmung": 0.8, "kritisch": False, "titel": "Nvidia erhält Großauftrag"}
    text = e.marktupdate_text(_um(11, 5))
    assert "Nasdaq-Future +0,4 % seit US-Schluss\n🤖 KI-Chips vorbörslich: Nvidia +2,5 %\n" in text
    assert "🌅" not in text and "📰 Nvidia: Nvidia erhält Großauftrag" in text
    stand = e.jetzt_text(_um(11, 5))
    assert "\n🤖 KI-Chips vorbörslich: Nvidia +2,5 %\n   → Hier genügt für ein Kaufsignal schon der bestätigte Ausbruch." in stand

    # Während der US-Börse: Halbleiter-Index und jede Chip-Aktie seit gestern
    _index_intraday(u.pfad, "NVDA", NEW_YORK, "09:30", 100.0, aenderung=0.02)
    _index_intraday(u.pfad, "^SOX", NEW_YORK, "09:30", 5000.0, aenderung=0.012)
    assert "\n🤖 KI-Chips: Halbleiter-Index +1,2 % · Nvidia +2,0 %\n" in e.marktupdate_text(_um(21, 55))
    assert "\n🤖 KI-Chips: Halbleiter-Index +1,2 % · Nvidia +2,0 %\n" in e.jetzt_text(_um(21, 55))

    # Ab dem nächsten Tag kein Chip-Block mehr
    _chips(u.cfg, bis="2026-12-08")
    assert "🤖" not in e.marktupdate_text(_um(21, 55)) and "🤖" not in e.jetzt_text(_um(21, 55))


def test_schwerpunkt_wichtiger_wert_trotz_starker_schwankung(umgebung, monkeypatch):
    """Nvidia „wichtig“: kommt trotz extremer Schwankung (mit Warnung), steht vorn im Chip-Block mit Auslöse-Kursen."""
    u, e = umgebung, umgebung.engine
    _hebel_stil(u.cfg)
    p0, atr, jetzt = 100.0, 2.0, _um(16, 21)
    wild = {"symbol": "NVDA", "name": "Nvidia", "region": "US", "waehrung": "$", "aktion": "ABWARTEN",
            "score": -0.5, "konfidenz": 0.0, "atr": atr, "kurs": p0, "position": None,
            "warnungen": ["Extrem schwankungsreich (126% pro Jahr) – kein Hebel-Trade."]}
    _chips(u.cfg, symbole=("NVDA",))["live"]["schwerpunkt"]["index"] = {}   # ohne Netz: kein Halbleiter-Index
    assert e._schwerpunkt_kandidaten([wild], [], jetzt) == [], "ohne „wichtig“ gesperrt"
    u.cfg["live"]["schwerpunkt"]["wichtig"] = ["NVDA"]
    assert [k["_richtung"] for k in e._schwerpunkt_kandidaten([wild], [], jetzt)] == ["AUTO"]
    zahlen = {**wild, "warnungen": ["Quartalszahlen morgen – Kurssprung-Gefahr, erst danach neu bewerten."]}
    assert e._schwerpunkt_kandidaten([zahlen], [], jetzt) == [], "Quartalszahlen sperren auch wichtige Werte"

    monkeypatch.setattr(e, "signale", lambda j: [wild])
    preise = [p0, p0 + 0.15 * atr, p0 - 0.1 * atr, p0 + 0.1 * atr, p0, p0 + 0.05 * atr]   # 9:30–9:55 NY
    preise += [p0 + 0.15 * atr + 0.04 * atr * i for i in range(1, 7)]                      # 10:00–10:25 nach oben
    vortag = tagesbalken(VORTAG, "09:30", 78, [p0] * 78, volumen=1000)
    heute = tagesbalken(TAG, "09:30", len(preise), preise, volumen=2000, spanne=0.01 * atr)
    schreibe_intraday(u.pfad, "NVDA", vortag + heute, vortag=p0)

    # Vor dem Signal: Nvidia vorn im Chip-Block, mit Auslöse-Kursen (Spanne der ersten 30 Minuten)
    zeilen = e._schwerpunkt_zeilen(_um(15, 50), vor_start=False)
    assert zeilen[0].startswith("🤖 KI-Chips: Nvidia ") and zeilen[1].endswith("Auslöse-Kurse nach den ersten 30 Minuten")
    ik = e._intraday("NVDA", _um(16, 1))
    zeilen = e._schwerpunkt_zeilen(_um(16, 1), vor_start=False)
    assert zeilen[1] == f"⭐ Nvidia {eur(ik['kurs'], symbol='$')} · Über der Long-Marke ({eur(ik['or_hoch'], symbol='$')}) · noch kein Kaufsignal"

    # Ausbruch nach oben: JETZT LONG – gegen die Tagesanalyse (eher Short) und mit deutlicher Warnung
    e._markt_ik = {}
    e._einstiege(jetzt)
    kauf = u.gesendet[-1]
    assert kauf.startswith("🟢 JETZT LONG KAUFEN: Nvidia (NVDA)"), u.gesendet
    assert "gegen die Tagesanalyse (die sah eher Short)" in kauf
    assert "⚠️ Sonst gesperrt: Nvidia schwankt gerade extrem (126% pro Jahr) – nur heute als wichtiger Wert dabei." in kauf
    zeile = e._schwerpunkt_zeilen(_um(16, 25), vor_start=False)[1]
    assert " · 💼 Long seit 16:21 (100,70 $): ca. " in zeile and "Ziel" in zeile and "Stop" in zeile, zeile


def test_marken_nur_auf_der_seite_auf_der_ein_signal_kommen_kann(umgebung, monkeypatch):
    """Morgens Long markiert: „Short unter …“ wäre ein leeres Versprechen, solange der Markt nicht deutlich fällt."""
    u, e = umgebung, umgebung.engine
    _hebel_stil(u.cfg)
    amzn = {"symbol": "NVDA", "name": "Nvidia", "region": "US", "waehrung": "$", "aktion": "ABWARTEN", "score": 0.3,
            "konfidenz": 0.0, "atr": 2.0, "kurs": 100.0, "position": None}
    monkeypatch.setattr(e, "signale", lambda j: [amzn])
    um, tief = _um(17, 0), {"kurs": 98.0, "or_hoch": 101.0, "or_tief": 99.0, "or_fertig": True}
    e._markt_ik = {"US": {"veraenderung": -0.002}}
    assert e._richtungen("NVDA", um) == {"LONG"}
    assert e._marken_text("NVDA", tief, "$", um) == e._marken_text("NVDA", {**tief, "kurs": 100.0}, "$", um) == "heute nur Long über 101,00 $"
    assert e._marken_text("NVDA", {**tief, "kurs": 101.5}, "$", um) == "Über der Long-Marke (101,00 $) · noch kein Kaufsignal"
    e._markt_ik = {"US": {"veraenderung": -0.015}}   # der ganze Markt rutscht: jetzt zählt auch Short
    assert e._marken_text("NVDA", {**tief, "kurs": 100.0}, "$", um) == "Long über 101,00 $ · Short unter 99,00 $"
    assert e._marken_text("NVDA", tief, "$", um) == "Unter der Short-Marke (99,00 $) · noch kein Kaufsignal"
    assert e._marken_text("NVDA", tief, "$", _um(20, 45)) == "heute kommt hier kein Kaufsignal mehr", "ab 20:30 zu spät"
    e.zustand["einstiege"]["NVDA"] = _um(16, 5).isoformat()
    assert e._richtungen("NVDA", um) == set(), "jede Aktie höchstens einmal am Tag"
    monkeypatch.setattr(e, "signale", lambda j: [])
    assert e._richtungen("AMD", um) == {"LONG", "SHORT"}, "noch kein Tagesbericht: nichts ausschließen"


def test_beide_richtungen_geprueft_die_naehere_steht_in_stand_jetzt(umgebung, monkeypatch):
    """22.12.2026: „🟢 Tesla Long · fehlt noch: Ausbruch unter 382,68 $“ – Richtung und Bedingung gehörten zu verschiedenen Prüfungen."""
    u, e = umgebung, umgebung.engine
    _hebel_stil(u.cfg)
    sig = {"symbol": "NVDA", "name": "Nvidia", "region": "US", "waehrung": "$", "aktion": "ABWARTEN", "score": 0.3,
           "konfidenz": 0.0, "atr": 2.0, "kurs": 100.0, "position": None}
    monkeypatch.setattr(e, "signale", lambda j: [sig])
    e._markt_ik = {"US": {"veraenderung": -0.015}}

    def lage(preise):
        schreibe_intraday(u.pfad, "NVDA", tagesbalken(VORTAG, "09:30", 78, [100.0] * 78) + tagesbalken(TAG, "09:30", len(preise), preise, volumen=2000), vortag=100.0)
        e._einstiege(_um(17, 0))
        e.depot.trades.clear(), e.zustand["einstiege"].clear()
        return e.zustand["beobachtet"].get("NVDA"), e.jetzt_text(_um(17, 0))

    b, text = lage([100.0, 100.4, 99.6, 100.2, 99.8, 100.0] + [100.0 - 0.02 * i for i in range(12)])
    assert b["richtung"] == "SHORT" and b["fehlt"][0].startswith("Ausbruch unter")
    assert "🔴 Nvidia Short · " in text and "fehlt noch: Ausbruch unter" in text and "Nvidia Long" not in text
    b, text = lage([100.0, 100.4, 99.6, 100.2, 99.8, 100.0] + [100.0 + 0.02 * i for i in range(12)])
    assert b["richtung"] == "LONG" and "🟢 Nvidia Long · " in text and "Ausbruch über" in text and "Ausbruch unter" not in text

    abends = e.jetzt_text(_um(20, 45))
    assert "Heute kommt kein neues Kaufsignal mehr" in abends and "🎯 Kandidaten" not in abends


def test_richtung_im_zwischenstand_behauptet_nicht_zu_viel():
    def text(kurs, minuten, vwap=100.0, ema9=100.2, ema21=100.0):
        return live_engine.LiveEngine._richtung_text({"kurs": kurs, "eroeffnung": 100.0, "vwap": vwap, "ema9": ema9, "ema21": ema21}, minuten)
    assert text(100.02, 5) == text(99.8, 10) == ("➖", "noch keine klare Richtung")
    assert text(99.5, 10) == ("🔴", "bisher abwärts") and text(100.6, 14.9) == ("🟢", "bisher aufwärts")
    assert text(100.6, 15) == ("🟢", "über dem Tagesdurchschnitt, Trend aufwärts")
    assert text(99.4, 60, ema9=99.6) == ("🔴", "unter dem Tagesdurchschnitt, Trend abwärts")
    assert text(100.05, 60) == text(99.4, 60) == ("➖", "keine klare Richtung"), "winziger Abstand oder Trend und Kurs widersprechen sich"


def test_schwerpunkt_boersenstart_vorher_zum_start_und_danach(umgebung):
    """Fokus-Werte rund um den US-Start: 15:20 Überblick, 15:30 Eröffnung, danach alle 5 Minuten."""
    u, e = umgebung, umgebung.engine
    u.cfg["live"]["schwerpunkt"] = {"name": "Dein Fokus", "zeichen": "⭐", "bis": "2026-12-09", "symbole": ["NVDA"],
                                    "wichtig": ["NVDA"], "index": {},
                                    "boersenstart": {"vorher_minuten": 10, "takt_minuten": 5, "bis_minuten": 60}}
    vortag = tagesbalken(VORTAG, "09:30", 78, [100.0] * 78)
    vor = tagesbalken(TAG, "04:00", 13, [101.0 + 1.5 * i / 12 for i in range(13)])     # vorbörslich bis 102,50 $
    schreibe_intraday(u.pfad, "NVDA", vortag + vor, vortag=100.0)
    n = len(u.gesendet)
    e._boersenstart(_um(15, 10))
    assert len(u.gesendet) == n, "noch zu früh"
    e._boersenstart(_um(15, 20))
    vorab = u.gesendet[-1]
    assert vorab.startswith("⏰ Gleich US-Start (15:30) – Nvidia vorbörslich:\n• Nvidia 102,50 $ (+2,5 % seit gestern)"), "eine Aktie: ihr Name"
    assert "alle 5 Minuten kommt ein Zwischenstand" in vorab
    e._boersenstart(_um(15, 24))
    assert len(u.gesendet) == n + 1, "Überblick nur einmal"

    # Ab 15:30: Kerzen des Tages (Eröffnung 101 $, dann aufwärts)
    preise = [101.0 + 0.1 * i for i in range(14)]
    heute = tagesbalken(TAG, "09:30", len(preise), preise, volumen=2000, spanne=0.05)
    heute[0] = (heute[0][0], 101.0, 101.1, 100.9, 101.0, 2000)
    schreibe_intraday(u.pfad, "NVDA", vortag + heute, vortag=100.0)
    n = len(u.gesendet)
    e._boersenstart(_um(15, 31))
    assert len(u.gesendet) == n, "erste Minute: offiziellen Eröffnungskurs abwarten"
    e._boersenstart(_um(15, 32))
    start = u.gesendet[-1]
    assert start.startswith("🔔 US-Start 15:32 · Nvidia:\n• Nvidia eröffnet bei 101,00 $ (+1,0 % zu gestern)")
    assert "Nächster Zwischenstand um 15:35" in start and "Bis 16:00 keine Käufe" in start
    for m in (33, 34):
        e._boersenstart(_um(15, m))
    assert u.gesendet[-1] == start, "bis 15:35 nichts Neues"
    e._boersenstart(_um(15, 35))
    zwischen = u.gesendet[-1]
    assert zwischen.startswith("📊 Zwischenstand 15:35 – Nvidia\n➖ Nvidia 101,10 $ · +1,1 % heute · seit Eröffnung (101,00 $) +0,1 % · "
                               "noch keine klare Richtung"), "nach einer Kerze gibt es noch keinen Trend"
    assert "Long über" not in zwischen and "Kaufsignale frühestens ab 16:00" in zwischen
    n, u.cfg["live"]["marktupdate_stunden"] = len(u.gesendet), [16]
    e._boersenstart(_um(16, 0))
    assert len(u.gesendet) == n, "um 16 Uhr kommt das Marktupdate, da steht dasselbe drin"
    e._boersenstart(_um(16, 5))   # erste 30 Minuten vorbei: Auslöse-Kurse
    ik = e._intraday("NVDA", _um(16, 5))
    assert f"   → Über der Long-Marke ({eur(ik['or_hoch'], symbol='$')}) · " in u.gesendet[-1] and ik["or_fertig"]
    assert "kommt sofort „🟢 JETZT LONG KAUFEN“" in u.gesendet[-1], "die Erklärung steht einmal dabei"
    ruhig = {**ik, "kurs": (ik["or_hoch"] + ik["or_tief"]) / 2}
    assert e._marken_text("NVDA", ruhig, "$", _um(16, 5)).startswith("Long über ") and "Short unter" in e._marken_text("NVDA", ruhig, "$", _um(16, 5))
    e.zustand["beobachtet"] = {"NVDA": {"richtung": "LONG", "fehlt": ["mehr Volumen"]}}
    assert e._marken_text("NVDA", ik, "$", _um(16, 5)).endswith("· fehlt noch: mehr Volumen")
    e.zustand["beobachtet"]["NVDA"]["richtung"] = "SHORT"
    assert e._marken_text("NVDA", ik, "$", _um(16, 5)).endswith("· noch kein Kaufsignal"), "fehlt für die andere Richtung: hier ohne Belang"
    n = len(u.gesendet)
    e._boersenstart(_um(16, 31))
    assert len(u.gesendet) == n, "nach 60 Minuten Schluss"
    # Die Prüfung zwischen den Durchläufen übernimmt das auch ohne offene Trades. Sie kommt nie auf die Sekunde genau
    e.zustand["boersenstart"]["takt"] = 11
    assert e.puls(_um(16, 30) + timedelta(seconds=3)) and u.gesendet[-1].startswith("📊 Zwischenstand 16:30")
    # Mit `danach_minuten` geht es seltener weiter; zur vollen Stunde reicht das Marktupdate
    u.cfg["live"]["schwerpunkt"]["boersenstart"]["danach_minuten"] = 30
    u.cfg["live"]["marktupdate_stunden"] = [17, 18]
    n = len(u.gesendet)
    for h, m in ((16, 31), (16, 34), (16, 59), (17, 0), (17, 1), (17, 29)):
        e._boersenstart(_um(h, m))
        assert len(u.gesendet) == n, (h, m)
    e._boersenstart(_um(17, 30))
    assert len(u.gesendet) == n + 1 and u.gesendet[-1].startswith("📊 Zwischenstand 17:30 – Nvidia")
    e._boersenstart(_um(17, 45))
    e._boersenstart(_um(18, 2))
    assert len(u.gesendet) == n + 1
    # Ab 20:30 kommt kein Kaufsignal mehr, dann verspricht der Zwischenstand auch keins
    _hebel_stil(u.cfg)
    e.zustand["boersenstart"].pop("erklaert", None)
    e._boersenstart(_um(21, 30))
    assert "heute kommt hier kein Kaufsignal mehr" in u.gesendet[-1] and "JETZT LONG" not in u.gesendet[-1], u.gesendet[-1]
    e._boersenstart(_um(19, 3))   # um 19 Uhr kommt hier kein Marktupdate
    assert len(u.gesendet) == n + 2
    e._boersenstart(_um(22, 0))
    assert len(u.gesendet) == n + 2, "Börse zu"
