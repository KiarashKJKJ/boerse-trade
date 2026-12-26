"""Sofort-Alarme: Kurssprünge, Eilmeldungen mit Kursreaktion, Live-Prüfung offener Trades (alles künstlich, kein Netz)."""
from __future__ import annotations

import io
import json
import time
from concurrent.futures import wait
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pandas as pd
import pytest
from PIL import Image

from hilfen import BERLIN, NEW_YORK, vorsichtig
from signal_system import live_engine, statistik
from signal_system.alarme import bestaetigt, finde_sprung, reaktion, sprung_schwelle
from signal_system.config import lade_config, ordner
from signal_system.eilnews import NewsTicker, Quelle
from signal_system.kalender import Kalender, Termin, zahl_deutsch
from signal_system.kurse import Kursspeicher
from signal_system.live_logik import us_lage
from signal_system.news import Meldung
from signal_system.papierdepot import PapierTrade
from signal_system.sofort import handelsphase, speicher_aktivieren, uszahlen_seite

AKTIEN = {"NVDA": "Nvidia", "AAPL": "Apple", "TSLA": "Tesla", "META": "Meta", "MSFT": "Microsoft"}


def um(h: int, m: int, s: int = 0, tag: int = 9) -> datetime:
    return datetime(2026, 12, tag, h, m, s, tzinfo=BERLIN)


def kerzen(bis: datetime, preis: float = 100.0, tage: int = 3, volumen: float = 1000.0) -> pd.DataFrame:
    """Flache 5-Minuten-Kerzen von 4 bis 20 Uhr New York, bis zum Zeitpunkt `bis`."""
    ende = bis.astimezone(NEW_YORK)
    zeiten = []
    for tag in pd.bdate_range(end=ende.date(), periods=tage):
        zeiten += list(pd.date_range(f"{tag:%Y-%m-%d} 04:00", f"{tag:%Y-%m-%d} 19:55", freq="5min", tz=NEW_YORK))
    index = pd.DatetimeIndex([z for z in zeiten if z <= ende])
    return pd.DataFrame({"open": preis, "high": preis, "low": preis, "close": preis, "volume": volumen}, index=index)


class Buehne:
    """LiveEngine mit Kursspeicher, Nachrichten-Ticker und einer Uhr zum Vorstellen."""

    def __init__(self, tmp_path, start: datetime):
        self.zeit = start
        self.cfg = vorsichtig(lade_config())
        self.cfg["ki"]["modus"] = "aus"
        self.cfg["watchlist"] = [{"symbol": s, "name": n, "region": "US", "suche": [n]} for s, n in AKTIEN.items()]
        self.cfg["live"]["zock"]["haupt"] = True
        uhr = lambda: self.zeit.astimezone(timezone.utc)  # noqa: E731
        self.speicher = Kursspeicher([*AKTIEN, "QQQ", "SPY", "NQ=F", "ES=F", "^GSPC", "^VIX"], log=lambda t: None, strom=False, uhr=uhr,
                                     laden=lambda symbole: {s: kerzen(self.zeit) for s in symbole})
        self.speicher.aktualisieren()
        self.ticker = NewsTicker([], log=lambda t: None, uhr=uhr)
        self.texte: list[str] = []
        self.protokoll: list[str] = []
        self.engine = live_engine.LiveEngine(self.cfg, senden=self.texte.append, kalender=Kalender([], ""),
                                             log=self.protokoll.append, ticker=self.ticker)
        speicher_aktivieren(self.engine, self.speicher)

    def weiter(self, sekunden: float, takt: float = 4, **preise: float) -> list[str]:
        """Lässt die Zeit laufen: Kurse wandern gleichmäßig zum Ziel, alle 4 Sekunden ein Puls."""
        start = {s: (self.speicher.kurs(s) or (100.0, None))[0] for s in preise}
        vorher, schritte = len(self.texte), max(1, round(sekunden / takt))
        for i in range(1, schritte + 1):
            self.zeit += timedelta(seconds=takt)
            for s, ziel in preise.items():
                self.speicher.neuer_kurs(s, start[s] + (ziel - start[s]) * i / schritte, self.zeit)
            self.engine.puls(self.zeit)
        fehler = [z for z in self.protokoll if z.startswith("Fehler in")]
        assert not fehler, fehler[0]
        return self.texte[vorher:]

    def meldung(self, titel: str, vor_sekunden: float = 30, quelle: str = "Reuters", **k) -> None:
        self.ticker.aufnehmen([Meldung(titel, k.pop("link", "https://example.com/a"), quelle,
                                       self.zeit.astimezone(timezone.utc) - timedelta(seconds=vor_sekunden), **k)])


@pytest.fixture
def buehne(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    return lambda start=um(17, 1): Buehne(tmp_path, start)


# ---------------------------------------------------------------- Rechenregeln
def test_sprung_braucht_mehr_als_einen_ausreisser():
    t0 = um(17, 0)
    flach = [(t0 + timedelta(seconds=10 * i), 100.0) for i in range(20)]
    assert finde_sprung(flach, 0.008) is None
    assert finde_sprung(flach + [(t0 + timedelta(seconds=201), 97.0)], 0.008) is None, "ein einzelner Kurs zählt nicht"
    frueher = flach[:8] + [(flach[8][0], 97.0)] + flach[9:]
    assert finde_sprung(frueher, 0.008) is None, "auch nicht, wenn er schon vorbei ist"
    fall = flach + [(t0 + timedelta(seconds=200 + 10 * i), 100 - 0.4 * i) for i in range(1, 6)]
    s = finde_sprung(fall, 0.008)
    assert s and s.bewegung == pytest.approx(-0.016) and s.kurs == pytest.approx(98.4)
    assert finde_sprung(fall[:5], 0.001) is None, "zu wenige Kurse"
    assert sprung_schwelle(0.015) == pytest.approx(0.008) and sprung_schwelle(0.04) == pytest.approx(0.014)


def test_kursreaktion_seit_der_meldung():
    df = kerzen(um(17, 14))
    df.iloc[-2:, df.columns.get_loc("close")] = [101.0, 102.0]          # Kerzen 17:05 und 17:10
    assert reaktion(df, um(17, 6)) == pytest.approx(0.02)               # letzter Schluss davor: Kerze 17:00
    assert reaktion(df, um(17, 16)) is None, "seit der Meldung wurde noch nicht gehandelt"
    assert reaktion(df[:-40], um(17, 6)) is None, "der letzte Kurs davor ist zu alt"
    assert bestaetigt(0.004, 2, 0.02) and not bestaetigt(0.004, 1, 0.02) and not bestaetigt(None, 3, 0.02)


def test_us_lage_auf_der_startseite():
    for zeit, text in ((um(7, 0), "US-Börse öffnet um 15:30"), (um(16, 0), "US-Börse offen bis 22:00"), (um(22, 5), "US-Börse öffnet am Do um 15:30"),
                       (um(17, 0, tag=24), "US-Börse offen bis 19:00"), (um(19, 0, tag=24), "US-Börse öffnet am Mo um 15:30"),
                       (um(12, 0, tag=25), "Feiertag: Weihnachten · US-Börse öffnet am Mo um 15:30")):
        assert us_lage(zeit) == text


def test_handelsphasen():
    assert [handelsphase(um(h, m)) for h, m in ((9, 59), (10, 0), (15, 29), (15, 30), (21, 59), (22, 0))] == \
        ["zu", "vor", "vor", "offen", "offen", "nach"]
    assert handelsphase(um(18, 59, tag=24)) == "offen" and handelsphase(um(19, 0, tag=24)) == "nach", "Heiligabend bis 19 Uhr"
    assert handelsphase(um(17, 0, tag=25)) == "zu", "Weihnachten"


# ---------------------------------------------------------------- Kurssprünge
def test_kurssprung_kommt_sofort_mit_grund_und_chart(buehne):
    b = buehne()
    assert b.weiter(240, NVDA=100.0) == []
    b.meldung("Nvidia hit with new U.S. export curbs on AI chips to China", quelle="FinancialJuice")
    b.engine._gedaechtnis.merken("Nvidia hit with new U.S. export curbs on AI chips to China", "NVDA", "Exportregeln und Verbote", b.zeit)
    texte = b.weiter(80, NVDA=98.4)
    assert len(texte) == 1, texte
    zeilen = texte[0].splitlines()
    assert zeilen[0].startswith("⚡ Nvidia −1,") and "Minute" in zeilen[0]
    assert zeilen[1].startswith("Kurs 98,") and "heute −1," in zeilen[1]
    assert "Möglicher Grund: „Nvidia hit with new U.S. export curbs on AI chips to China“ (FinancialJuice, " in texte[0]
    n = b.engine.nachrichten[-1]
    assert n.art == "alarm" and n.eilig and n.symbol == "NVDA" and n.chart.png().startswith(b"\x89PNG")
    assert b.weiter(120, NVDA=97.0) == [], "gleiche Richtung höchstens alle 30 Minuten"


def test_moeglicher_grund_muss_zur_bewegung_passen(buehne):
    """22.12.2026, 16:18: Zum Plus des Marktes stand ein schwacher Wert von 16:00 als möglicher Grund."""
    b = buehne()
    b.weiter(240, QQQ=100.0)
    schwach = "US CB Consumer Confidence Dec: 92.2 (est 101.8; prev 103.3)"
    b.meldung(schwach, vor_sekunden=16 * 60, quelle="marketfeed")
    b.meldung("Trump announces 50% tariffs on all imports from the EU", vor_sekunden=8 * 60, quelle="marketfeed", link="https://example.com/z")
    m = b.engine._moeglicher_grund
    assert m(None, 0.005, b.zeit) is None, "Zölle machen kein Plus, und die Zahl ist zu lange her"
    assert "tariffs" in m(None, -0.005, b.zeit).titel
    b.meldung("US ISM Manufacturing PMI Dec: 48.1 (est 49.0; prev 48.7)", vor_sekunden=5 * 60, quelle="marketfeed", link="https://example.com/y")
    assert "ISM" in m(None, 0.005, b.zeit).titel, "ein paar Minuten nach der Zahl kann sie es sein"
    # Zur Firma selbst: Große Nachrichten wirken manchmal andersherum, kleine nicht
    b = buehne()
    m = b.engine._moeglicher_grund
    b.meldung("Tesla price target raised to $500 at Citi", quelle="Reuters", link="https://example.com/x")
    assert m("TSLA", -0.02, b.zeit) is None and "Citi" in m("TSLA", 0.02, b.zeit).titel
    b.meldung("Tesla Q4 deliveries beat estimates", quelle="Reuters", link="https://example.com/w")
    assert "beat" in m("TSLA", -0.02, b.zeit).titel


def test_kurssprung_ohne_grund_wird_nachgereicht(buehne):
    b = buehne()
    b.weiter(240, TSLA=100.0)
    texte = b.weiter(80, TSLA=102.0)
    assert texte[0].startswith("⚡ Tesla +") and "ich suche weiter" in texte[0]
    b.meldung("Tesla to partner with Uber on robotaxi network", vor_sekunden=200)
    texte = b.weiter(8, TSLA=102.0)
    assert len(texte) == 1 and "Tesla to partner with Uber" in texte[0]


def test_viele_spruenge_ergeben_eine_meldung(buehne):
    b = buehne()
    b.weiter(240, NVDA=100.0, AAPL=100.0, META=100.0, MSFT=100.0, QQQ=100.0)
    texte = b.weiter(80, NVDA=98.0, AAPL=98.4, META=98.2, MSFT=98.3, QQQ=98.9)
    assert len(texte) == 1 and texte[0].startswith("⚡ Der Markt fällt: Nasdaq −"), texte
    assert "Am stärksten: Nvidia −" in texte[0] and "Meta −" in texte[0]


def test_markt_in_echtzeit_statt_verspaetetem_future(buehne):
    """Yahoo liefert Futures 11 Minuten verspätet und nicht im Live-Strom: Sobald QQQ gehandelt wird, zählt QQQ."""
    b = buehne(um(12, 0))
    e = b.engine
    b.cfg["markt"] = lade_config()["markt"]
    assert e._markt_symbol(b.zeit) == "QQQ" and e._marktwerte(b.zeit) == {"Nasdaq 100": "QQQ", "S&P 500": "SPY"}
    assert e._chart("QQQ", b.zeit).name == "Nasdaq 100 (QQQ)"
    assert e._markt_symbol(um(8, 0)) == "NQ=F", "nachts zählt der Future, solange vom ETF kein frischer Kurs kommt"
    b.speicher._kerzen["QQQ"] = b.speicher._kerzen["QQQ"].iloc[:-6]
    assert e._markt_symbol(b.zeit) == "NQ=F", "seit einer halben Stunde kein Kurs mehr vom ETF"
    assert e._marktwerte(um(16, 0)) == {"S&P 500": "^GSPC", "Nasdaq": "^IXIC"}


def test_nach_der_marktmeldung_keine_flut_von_einzelnen(buehne):
    b = buehne()
    b.weiter(240, NVDA=100.0, AAPL=100.0, META=100.0, MSFT=100.0, TSLA=100.0, QQQ=100.0)
    b.meldung("Trump says Wall Street has had a great year", quelle="FinancialJuice", vor_sekunden=60)
    texte = b.weiter(80, QQQ=98.9, NVDA=99.4)
    assert len(texte) == 1 and texte[0].startswith("⚡ Der Markt fällt: Nasdaq −"), texte
    assert "📰 " in texte[0] and "Wall Street has had a great year" in texte[0], "was kurz davor gemeldet wurde"
    # Aktien ziehen nach: keine Einzelmeldungen – außer eine bricht viel stärker ein als der Markt
    assert b.weiter(80, NVDA=98.2, AAPL=98.6, META=98.7) == []
    texte = b.weiter(60, TSLA=96.5)
    assert len(texte) == 1 and texte[0].startswith("⚡ Tesla −"), texte


def test_nachricht_mit_kursreaktion_wird_nicht_gleich_wiederholt(buehne):
    b = buehne()
    b.weiter(240, NVDA=100.0, AAPL=100.0, META=100.0, QQQ=100.0)
    b.meldung("Fed's Powell says economy faces new risks", quelle="FinancialJuice", vor_sekunden=60)
    texte = b.weiter(60, QQQ=99.3, NVDA=99.1, AAPL=99.2)
    assert len(texte) == 1 and texte[0].startswith("🌍 Markt: Aussage der Notenbank") and "seit der Meldung −0,3 %" in texte[0], texte
    texte = b.weiter(80, QQQ=97.8)
    assert len(texte) == 1 and texte[0].startswith("⚡ Der Markt fällt: Nasdaq −"), f"viel stärker als gemeldet: {texte}"


def test_sprung_in_deine_richtung_bleibt_still(buehne):
    b = buehne()
    b.weiter(240, NVDA=100.0)
    t = _long(b, stop=90.0, ziel=120.0)
    t.ko = 80.0
    assert b.weiter(80, NVDA=102.0) == [], "läuft für dich – Ziel und Stop melden sich selbst"
    texte = b.weiter(80, NVDA=99.5)
    assert len(texte) == 1 and "Gegen dein Signal" in texte[0], texte


def test_kurssprung_auch_frueh_morgens(buehne):
    b = buehne(um(8, 0))  # in New York ist es 2 Uhr nachts, große Aktien werden trotzdem gehandelt
    assert b.weiter(240, NVDA=100.0) == []
    texte = b.weiter(80, NVDA=97.0)
    assert len(texte) == 1 and texte[0].startswith("⚡ Nvidia −") and "seit Börsenschluss −" in texte[0], texte
    b = buehne(um(8, 0, tag=25))
    b.weiter(240, NVDA=100.0)
    assert b.weiter(80, NVDA=97.0) == [], "an Weihnachten ist nichts echt"


def test_eroeffnung_loest_keinen_sprung_aus(buehne):
    b = buehne(um(15, 28))
    b.weiter(100, NVDA=100.0)
    assert not [t for t in b.weiter(120, NVDA=98.5) if t.startswith("⚡")], "erste Minuten: normale Eröffnungsbewegung"


# ---------------------------------------------------------------- Eilmeldungen
def test_grosse_nachricht_kommt_sofort_und_nur_einmal(buehne):
    b = buehne()
    b.weiter(20, META=100.0)
    b.meldung("Meta raises full-year revenue guidance", link="https://example.com/meta", bild="https://example.com/m.jpg")
    texte = b.weiter(8, META=100.0)
    assert len(texte) == 1 and texte[0].startswith("📰 Meta: Prognose erhöht – eher gut 📈\n„Meta raises full-year revenue guidance“")
    assert "Reuters, vor 1 Min" in texte[0] or "Reuters, gerade eben" in texte[0]
    n = b.engine.nachrichten[-1]
    assert n.link == "https://example.com/meta" and n.foto == "https://example.com/m.jpg" and n.chart.marken[0].name.startswith("Nachricht ")
    b.meldung("Meta lifts full-year guidance after strong ad sales", quelle="Bloomberg", link="https://example.com/b")
    assert b.weiter(8, META=100.0) == [], "dieselbe Geschichte aus einer zweiten Quelle"


def test_mittlere_nachricht_erst_wenn_der_kurs_reagiert(buehne):
    b = buehne()
    b.weiter(20, AAPL=100.0)
    b.meldung("Apple upgraded to buy at Goldman Sachs")
    assert b.weiter(120, AAPL=100.0) == [], "noch keine Reaktion"
    texte = b.weiter(60, AAPL=100.5)
    assert len(texte) == 1 and texte[0].startswith("📰 Apple: Hochgestuft – eher gut 📈") and "seit der Meldung +0," in texte[0]
    b.meldung("Microsoft wins $2 billion cloud contract")
    assert b.weiter(800, takt=20, MSFT=100.0) == [], "ohne Reaktion verfällt die Meldung nach 12 Minuten"


def test_kurs_laeuft_gegen_die_nachricht(buehne):
    b = buehne()
    b.weiter(20, AAPL=100.0)
    b.meldung("Apple upgraded to buy at Goldman Sachs")
    texte = b.weiter(60, AAPL=99.4)
    assert "genau andersherum" in texte[0]
    assert b.engine._news_dagegen("AAPL", "LONG") and not b.engine._news_dagegen("AAPL", "SHORT"), "der Kurs entscheidet"


def test_bewegung_des_ganzen_markts_ist_keine_reaktion(buehne):
    b = buehne()
    b.weiter(20, AAPL=100.0, QQQ=100.0)
    b.meldung("Apple upgraded to buy at Goldman Sachs")
    assert b.weiter(60, AAPL=99.45, QQQ=99.5) == [], "Apple fällt nur mit dem Markt"
    texte = b.weiter(60, AAPL=100.4, QQQ=99.5)
    assert [t.split(" –")[0] for t in texte if t.startswith("📰")] == ["📰 Apple: Hochgestuft"], "jetzt steigt die Aktie von allein"


def test_kleine_nachricht_nur_frisch_und_in_ihrer_richtung(buehne):
    b = buehne()
    b.weiter(20, AAPL=100.0, META=100.0)
    b.meldung("Apple launches new smart glasses")
    assert b.weiter(80, AAPL=99.45) == [], "eine kleine gute Nachricht erklärt kein Minus"
    texte = b.weiter(500, takt=10, AAPL=100.6)
    assert len(texte) == 1 and texte[0].startswith("📰 Apple: Neues Produkt – eher gut 📈"), texte
    b.meldung("Meta launches new smart glasses", vor_sekunden=20 * 60)
    assert b.weiter(60, META=101.0) == [], "20 Minuten alt: für eine Kleinigkeit zu spät"


def test_falsche_schlagzeile_wirkt_nach_einem_neustart_nicht_nach(buehne):
    """Die „Gewinnwarnung“ eines Blogs sperrte am 22.12.2026 zwei Stunden lang Short-Käufe für Nvidia, auch nachdem der Fehler behoben war."""
    b = buehne()
    bis = (b.zeit + timedelta(hours=2)).isoformat()
    blog = "Nvidia’s P/E is below the S&P 500’s, while its lower Q4 margin outlook and future pricing power concern the author."
    echt = "Tesla wins EU approval for assisted driving rollout"
    for symbol, titel in (("NVDA", blog), ("TSLA", echt)):
        b.engine.zustand["news_sperre"][symbol] = {"bis": bis, "zeit": b.zeit.isoformat(), "stimmung": 0.5, "kritisch": False, "titel": titel}
        b.engine.zustand["schlagzeilen"][symbol] = {"titel": titel, "zeit": b.zeit.isoformat(), "stimmung": 0.5, "link": "", "klasse": "Nachricht"}
    assert b.engine._news_dagegen("NVDA", "SHORT")
    b.engine.speichern()
    neu = live_engine.LiveEngine(b.engine.cfg, senden=lambda t: None, log=lambda t: None)
    assert neu._news_dagegen("NVDA", "SHORT") is None and neu._schlagzeile("NVDA", b.zeit) == ""
    assert neu._news_dagegen("TSLA", "SHORT") and neu._schlagzeile("TSLA", b.zeit) == echt, "echte Nachrichten bleiben"


def test_kein_doppel_wenn_der_sprung_alarm_die_nachricht_schon_nennt(buehne):
    b = buehne()
    b.weiter(20, AAPL=100.0)
    b.meldung("Apple launches new smart glasses")
    texte = b.weiter(60, AAPL=99.3) + b.weiter(120, AAPL=101.2)
    assert len(texte) == 1 and texte[0].startswith("⚡ Apple +") and "Möglicher Grund: „Apple launches new smart glasses“" in texte[0], texte


def test_kleine_nachricht_wartet_die_ersten_minuten_nach_der_eroeffnung_ab(buehne):
    b = buehne(um(15, 29))
    b.weiter(20, AAPL=100.0)
    b.meldung("Apple launches new smart glasses")
    assert not [t for t in b.weiter(200, AAPL=100.9) if "Neues Produkt" in t], "Eröffnung: alles springt"
    assert [t for t in b.weiter(180, AAPL=101.0) if "Neues Produkt" in t], "danach zählt die Bewegung"


def test_ohne_klare_erwartung_kein_andersherum(buehne):
    b = buehne()
    b.weiter(20, NVDA=100.0)
    b.meldung("Nvidia rallies suppliers behind new breakthrough")
    texte = b.weiter(60, NVDA=98.8)
    assert texte[0].startswith("📰 Nvidia reagiert auf eine Nachricht: −0,") and "andersherum" not in texte[0]


def test_alte_meldungen_kommen_nicht_mehr(buehne):
    b = buehne()
    b.weiter(20, AAPL=100.0, META=100.0)
    b.meldung("Apple upgraded to buy at Goldman Sachs", vor_sekunden=36 * 60)
    assert b.weiter(60, AAPL=101.0) == [], "36 Minuten alt: zu spät, um noch etwas davon zu haben"
    b.meldung("Meta raises full-year revenue guidance", vor_sekunden=40 * 60)
    assert len(b.weiter(8, META=100.0)) == 1, "ganz große Meldungen schon"


def test_nach_einem_abbruch_kommt_gesehenes_nicht_noch_einmal(buehne):
    b = buehne()
    b.weiter(20, META=100.0, AAPL=100.0)
    b.meldung("Meta raises full-year revenue guidance", link="https://example.com/meta")
    b.meldung("Apple upgraded to buy at Goldman Sachs", link="https://example.com/apple")
    assert len(b.weiter(8, META=100.0, AAPL=100.0)) == 1
    assert len(b.engine._news_warten) == 1, "Apple wartet noch auf den Kurs"
    b.engine.speichern()  # läuft jede Minute mit
    neu = Buehne(None, b.zeit)
    neu.ticker.merke_gesehen(neu.engine.zustand["news_gesehen"])
    neu.meldung("Meta raises full-year revenue guidance", link="https://example.com/meta")
    neu.meldung("Apple upgraded to buy at Goldman Sachs", link="https://example.com/apple")
    assert [m.link for m in neu.ticker.neue()] == ["https://example.com/apple"], "was noch wartete, geht im nächsten Lauf weiter"


# ---------------------------------------------------------------- Morgenbericht
def test_bericht_beginnt_mit_der_nacht(buehne):
    b = buehne(um(7, 44))
    b.cfg["markt"] = lade_config()["markt"]
    b.weiter(20, NVDA=95.0, AAPL=100.2, TSLA=101.5, **{"NQ=F": 99.4, "ES=F": 99.7})
    b.ticker.quellen = [Quelle("Test", 60, lambda: [
        Meldung("Nvidia hit with new U.S. export curbs on AI chips to China", "https://example.com/n", "Reuters", um(5, 12)),
        Meldung("Microsoft wins $2 billion cloud contract", "https://example.com/m", "Reuters", um(4, 0)),
        Meldung("Apple cuts outlook", "https://example.com/alt", "Reuters", um(21, 0, tag=8))])]
    b.engine.signale = lambda jetzt: [{"symbol": s, "name": n, "aktion": "LONG", "position": {"hebel": 100}, "score": 0.5, "region": "US"}
                                      for s, n in (("NVDA", "Nvidia"), ("TSLA", "Tesla"))]
    bericht = "📊 Börsen-Signale Mi 09.12.2026\nS&P 500 über 200-Tage-Linie · VIX 17,0 (ruhig)\n\n🟢 LONG-Kandidat Nvidia\n…"
    zeilen = b.engine._mit_nacht(bericht, b.zeit).splitlines()
    assert zeilen[:3] == bericht.splitlines()[:3], "Titel und Marktlage bleiben oben"
    assert zeilen[3] == "🌙 Seit US-Schluss: Nasdaq 100 −0,6 % · S&P 500 −0,3 %", zeilen
    assert zeilen[4] == "Am stärksten bewegt: Nvidia −5,0 % · Tesla +1,5 %"
    assert zeilen[5] == "✗ Läuft gerade gegen das Signal: Nvidia Long (−5,0 %)"
    assert zeilen[6].startswith("📉 Nvidia (seit Börsenschluss −5,0 %) – Exportregeln und Verbote: Nvidia hit with new U.S.")
    assert zeilen[7].startswith("📈 Microsoft") and "Apple cuts outlook" not in "\n".join(zeilen), "von vor dem US-Schluss: bekannt"
    assert zeilen[8:] == ["", "🟢 LONG-Kandidat Nvidia", "…"]
    b.engine._nacht_zeilen = lambda jetzt: 1 / 0
    assert b.engine._mit_nacht(bericht, b.zeit) == bericht, "der Bericht kommt auch ohne den Überblick"


def test_letzter_us_schluss():
    assert live_engine.letzter_us_schluss(um(7, 45)) == um(22, 0, tag=8)
    assert live_engine.letzter_us_schluss(um(7, 45, tag=14)) == um(22, 0, tag=11), "Montag früh: seit Freitagabend"
    assert live_engine.letzter_us_schluss(um(7, 45, tag=28)) == um(19, 0, tag=24), "nach Weihnachten: seit Heiligabend 19 Uhr"
    assert live_engine.letzter_us_schluss(um(22, 5)) == um(22, 0)


def test_chipregel_ohne_firmennamen_kommt_sofort(buehne):
    b = buehne()
    b.cfg["watchlist"] += [{"symbol": s, "name": n, "region": "US", "suche": [n]} for s, n in (("AMD", "AMD"), ("MU", "Micron"))]
    b.weiter(20, NVDA=100.0)
    b.meldung("Trump signs AI chip export control bills into law", quelle="CNBC")
    texte = b.weiter(8, NVDA=100.0)
    assert len(texte) == 1 and texte[0].startswith("📰 Nvidia: Exportregeln und Verbote – eher schlecht 📉"), texte
    assert "Kann auch AMD, Micron bewegen." in texte[0]


def test_konjunkturdaten_werden_gebuendelt(buehne):
    b = buehne(um(14, 30, 20))
    for t in ("US CPI YoY Actual 3.1% (Forecast 2.9%, Previous 2.8%)", "US Core CPI MoM Actual 0.4% (Forecast 0.2%, Previous 0.2%)"):
        b.meldung(t, vor_sekunden=10, quelle="FinancialJuice", link=f"https://example.com/{len(t)}")
    texte = b.weiter(60, takt=5, QQQ=100.0)
    assert len(texte) == 1 and texte[0].startswith("🌍 US-Zahlen: Kerninflation höher als erwartet – eher schlecht 📉\n"), texte
    assert "• Inflation (CPI) zum Vorjahr: 3,1 %, erwartet 2,9 %, zuletzt 2,8 % → höher als erwartet" in texte[0]
    assert "• Kerninflation (CPI) zum Vormonat: 0,4 %, erwartet 0,2 %" in texte[0]


# ---------------------------------------------------------------- Offene Trades mit Live-Kursen
def _long(b: Buehne, stop=99.5, ziel=101.0):
    from signal_system.risk import zock_position
    sig = {"symbol": "NVDA", "name": "Nvidia", "region": "US", "waehrung": "$"}
    t = b.engine.depot.eroeffnen(sig, 100.0, zock_position("LONG", 100.0, 2.0, b.cfg)[0], b.zeit)
    t.stop = t.stop_start = stop
    t.ziel, t.ko = ziel, 99.0
    return t


def test_stop_zaehlt_auch_in_der_kerze_des_kaufs(buehne):
    b = buehne(um(17, 1, 30))
    b.weiter(8, NVDA=100.0)
    t = _long(b)
    texte = b.weiter(20, NVDA=99.4)   # noch in derselben 5-Minuten-Kerze
    assert t.status == "geschlossen" and t.grund == "stop" and texte[0].startswith("🛑 JETZT LONG VERKAUFEN (Stop erreicht): Nvidia")
    n = b.engine.nachrichten[-1]
    assert n.art == "verkauf" and n.eilig and [m.name for m in n.chart.marken] == ["Kauf", "Verkauf"]


def test_kurse_vor_dem_kauf_zaehlen_nicht(buehne):
    b = buehne(um(17, 1))
    b.weiter(40, NVDA=99.4)           # Tief der Kerze liegt unter dem späteren Stop …
    b.weiter(40, NVDA=100.0)
    t = _long(b)
    assert b.weiter(300, NVDA=100.1) == [] and t.status == "offen", "… war aber vor dem Kauf"


def test_neuer_stop_gilt_erst_ab_jetzt(buehne):
    b = buehne(um(17, 1))
    b.weiter(8, NVDA=100.0)
    t = _long(b)
    b.weiter(12, NVDA=99.9)
    texte = b.weiter(40, NVDA=100.6)  # +1R: Stop auf den Kaufpreis
    assert len(texte) == 1 and texte[0].startswith("🔒 Nvidia Long") and t.einstand and t.stop == 100.0
    assert b.weiter(60, NVDA=100.5) == [] and t.status == "offen", "das Tief von vorhin löst den neuen Stop nicht aus"
    texte = b.weiter(20, NVDA=99.95)
    assert t.grund == "stop" and texte[0].startswith("🔒 JETZT LONG VERKAUFEN (Stop auf Einstand")


def test_ohne_live_strom_zaehlt_der_aktuelle_kurs(buehne):
    b = buehne(um(17, 1))
    t = _long(b)
    tief = kerzen(um(17, 2)); tief.iloc[-1, :4] = [100.0, 100.0, 98.9, 99.3]
    b.zeit = um(17, 3)
    b.speicher._kerzen["NVDA"] = tief
    b.engine.puls(b.zeit)
    assert t.grund == "stop", "auch ohne Strom: Kurs unter dem Stop wird erkannt"


def test_kaufsignal_muss_kurz_halten(buehne):
    b = buehne()
    b.weiter(8, NVDA=100.0)
    e = b.engine
    assert not e._gereift("NVDA", "LONG", b.zeit)
    assert not e._gereift("NVDA", "LONG", b.zeit + timedelta(seconds=12))
    assert e._gereift("NVDA", "LONG", b.zeit + timedelta(seconds=21))
    assert not e._gereift("NVDA", "SHORT", b.zeit + timedelta(seconds=22)), "Richtung gedreht: von vorn"
    b.speicher._letzter_tick = 0.0
    assert e._gereift("AAPL", "LONG", b.zeit), "ohne Live-Strom gelten die Regeln wie früher"


# ---------------------------------------------------------------- Fragen aus der App und Startseite
def test_app_fragen_und_startseite(buehne):
    b = buehne(um(17, 1))
    antworten, staende = [], []

    class App:
        abos = {"handy1": {}}
        gerade_geoeffnet, gesendet = False, 0
        liste = [{"von": "handy1", "name": "aktie", "arg": "nvda"}, {"von": "handy1", "name": "jetzt", "arg": ""},
                 {"von": "handy1", "name": "bilanz", "arg": ""}, {"von": "handy1", "name": "test", "arg": ""},
                 {"von": "handy1", "name": "unsinn", "arg": "rm -rf"}]

        def fragen(self):
            offen, self.liste = self.liste, []
            return offen

        def gebraucht(self):
            return bool(self.abos)

        def fokus(self):
            return {}

        def antworten(self, frage, n):
            antworten.append((frage["von"], n))

        def stand(self, daten):
            staende.append(daten)

    b.engine.app = App()
    b.weiter(8, NVDA=100.5)
    b.engine._app_pool.shutdown(wait=True)
    assert [k for k, _ in antworten] == ["handy1"] * 4
    antworten.sort(key=lambda x: "🔎📍🌙🔔".index(x[1].text[0]))
    assert antworten[0][1].text.startswith("🔎 Nvidia +0,")
    assert antworten[0][1].chart is not None and antworten[1][1].text.startswith("📍 Stand jetzt")
    assert len(staende) == 1, "nur alle paar Minuten"
    s = staende[0]
    assert s["ph"] == "offen" and s["l"] == "US-Börse offen bis 22:00" and [w["s"] for w in s["w"]] == list(AKTIEN)
    assert len(s["w"][0]["m"]) == 20 and s["li"] is True and "rb" not in s
    (ordner("data") / "tagestest.json").write_text('{"stand": "2026-12-22", "tage": 716, "trades": 2493, "treffer": 0.483, "je_trade": -3.16}')
    assert b.engine.stand_daten(b.zeit)["rb"] == [716, 2493, 0.48, -3.16]


def test_kalender_fuer_die_app_wird_hingelegt_bis_er_liegt(buehne, monkeypatch):
    """Am Anfang stehen die Leitungen noch nicht: jede Minute noch einmal. Liegt er, dann erst wieder, wenn sich etwas ändert."""
    b, geklappt, gelegt, uhr = buehne(), [False, True, True, True, True, True], [], [1000.0]
    monkeypatch.setattr("signal_system.sofort.time", SimpleNamespace(monotonic=lambda: uhr[0]))

    class App:
        def kalender(self, daten):
            gelegt.append([z["n"] for z in daten["k"] if z["a"] == "z"] + [*daten["q"], *daten["m"]])
            return geklappt.pop(0)

    class Gleich:
        def submit(self, tun, *arg):
            tun(*arg)
    e, zahlen = b.engine, [Termin("2027-01-27", "zahlen", "Quartalszahlen", "META")]
    e.cfg["watchlist"] = [{"symbol": "META", "name": "Meta", "region": "US"}, {"symbol": "NVDA", "name": "Nvidia", "region": "US"}]
    e.app, e._app_pool = App(), Gleich()

    def nach(sekunden: float) -> int:
        uhr[0] += sekunden
        e._kalender_fest = Kalender([], b.zeit.isoformat(), zahlen)
        e._app_kalender(b.zeit)
        return len(gelegt)
    assert [nach(s) for s in (0, 30, 31, 61, 61)] == [1, 1, 2, 2, 2], "nach einer Minute noch einmal, dann liegt er"
    zahlen.append(Termin("2027-02-24", "zahlen", "Quartalszahlen", "NVDA"))
    assert nach(61) == 3 and gelegt[-1] == ["Meta", "Nvidia"]
    assert nach(3600) == 3 and nach(3 * 3600) == 4, "alle drei Stunden noch einmal, falls ein Relay ihn verloren hat"
    e._zahlen_spruenge = {"META": [["2026-10-28", "n", -62, -123, -55, -113]], "ALT": [["2026-10-28", "n", 1, 1, 1, 1]]}
    monkeypatch.setattr(e, "bericht", lambda: {"signale": [{"symbol": "NVDA", "kurs": 100.0, "atr": 2.0}]})
    assert nach(61) == 5 and nach(61) == 5 and gelegt[-1] == ["Meta", "Nvidia", "META", "NVDA"], "neue Sprünge nach Zahlen gehen gleich mit"
    zahlen.clear()
    assert nach(4 * 3600) == 5, "ein leerer Abruf überschreibt den guten nicht"


def test_statistik_geht_in_die_app_sobald_neu_gerechnet_ist(buehne, monkeypatch):
    """Am Sonntag rechnet ein eigener Lauf. Wer danach läuft, legt das Ergebnis hin, auch über Neustarts hinweg nur einmal am Tag."""
    b, gelegt, geht, uhr = buehne(), [], [False], [1000.0]
    monkeypatch.setattr("signal_system.sofort.time", SimpleNamespace(monotonic=lambda: uhr[0]))

    class Gleich:
        def submit(self, tun, *arg):
            tun(*arg)
    e = b.engine
    e._app_pool = Gleich()
    e.app = SimpleNamespace(statistik=lambda d: gelegt.append(d["t"]) or geht[0])

    def rechnung(t: int) -> None:
        (ordner("data") / "statistik.json").write_text(json.dumps({"t": t, "bis": "2026-12-24", "aktien": {"NVDA": {}}, "stufen": list(statistik.STUFEN),
                                                                   "hebel": list(statistik.HEBEL)}), encoding="utf-8")

    def nach(sekunden: float) -> list[int]:
        uhr[0] += sekunden
        b.zeit += timedelta(seconds=sekunden)
        e._app_statistik(b.zeit)
        return list(gelegt)
    assert nach(0) == []                                   # noch nie gerechnet
    rechnung(1)
    assert nach(60) == [] and nach(601) == [1]             # die Leitungen stehen noch nicht …
    geht[0] = True
    assert nach(601) == [1, 1] and nach(601) == [1, 1]     # … jetzt liegt sie
    e.zustand = json.loads(json.dumps(e.zustand))          # der nächste Lauf
    assert nach(3600) == [1, 1] and nach(86400) == [1, 1, 1]
    rechnung(2)
    assert nach(601) == [1, 1, 1, 2] and nach(3600) == [1, 1, 1, 2]


def test_spruenge_nach_zahlen_werden_im_hintergrund_geholt(buehne, monkeypatch):
    """Sofort gilt, was vom letzten Mal da ist. Nachsehen kann eine Minute dauern, deshalb läuft es daneben, höchstens alle drei Stunden."""
    b = buehne()
    e, geholt, zeile = b.engine, [], ["2026-10-28", "n", -62, -123, -55, -113]
    (ordner("data") / "spruenge.json").write_text(json.dumps({"stand": "2026-12-01", "aktien": {"META": [zeile]}}), encoding="utf-8")

    def lade(cfg, jetzt, log):
        geholt.append(jetzt)
        if len(geholt) == 2:
            raise ValueError("kaputt")
        return {"META": [zeile, zeile]}
    monkeypatch.setattr("signal_system.live_engine.spruenge.lade", lade)
    log = []
    e.log = log.append

    def fragen(stunden: float) -> int:
        n = len(e.zahlen_spruenge(b.zeit + timedelta(hours=stunden))["META"])
        if e._zahlen_neu:
            wait([e._zahlen_neu])
        return n
    assert [fragen(0), fragen(0)] == [1, 1] and geholt == [], "in Tests mit festem Kalender geht nichts ins Netz"
    e._kalender_fest = None
    assert [fragen(h) for h in (0, 0.1, 3.2, 3.3, 6.5, 6.6)] == [1, 2, 2, 2, 2, 2] and len(geholt) == 3, "ein Fehler lässt das Alte stehen"
    assert log == ["Sprünge nach Zahlen: ValueError"]


def test_aktie_mit_nachricht_und_reaktion_meldet_den_sprung_nicht_doppelt(buehne):
    b = buehne()
    b.weiter(240, TSLA=100.0)
    b.weiter(8, TSLA=98.0)
    b.meldung("Tesla finance chief steps down", quelle="CNBC", vor_sekunden=30)
    texte = b.weiter(80, TSLA=97.8)
    assert len(texte) == 1 and texte[0].startswith("📰 Tesla") and "seit der Meldung −2" in texte[0], texte
    texte = b.weiter(60, TSLA=94.0)
    assert len(texte) == 1 and texte[0].startswith("⚡ Tesla −"), f"fällt viel weiter als gemeldet: {texte}"


def test_quartalszahlen_in_einer_meldung_und_jede_zahl_nur_einmal(buehne):
    b = buehne()
    b.weiter(240, TSLA=100.0)
    b.meldung("Tesla Q4 adj. EPS $0.61, est. $0.45", quelle="marketfeed", vor_sekunden=5, link="1")
    b.meldung("Tesla Q4 revenue $25.71B, est. $25.1B", quelle="marketfeed", vor_sekunden=4, link="2")
    texte = b.weiter(20, TSLA=103.0)
    assert len(texte) == 1 and texte[0].startswith("📰 Tesla: Neue Zahlen – eher gut 📈\n"), texte
    assert "• Gewinn je Aktie Q4: 0,61 $, erwartet 0,45 $ → besser als erwartet\n• Umsatz Q4: 25,71 Mrd. $, erwartet 25,1 Mrd. $ → besser als erwartet" in texte[0]
    b.meldung("Tesla Q4 revenue $25.71B vs. $25.1B expected", quelle="FinancialJuice", vor_sekunden=5, link="3")
    b.meldung("Tesla beats Wall Street estimates for quarterly revenue", vor_sekunden=5, link="4")
    assert b.weiter(60, TSLA=103.2) == [], "dieselbe Zahl aus zweiter Quelle, dazu der Artikel: kein neuer Alarm"
    b.meldung("Tesla sees Q1 gross margin 16.1%, est. 17.2%", quelle="marketfeed", vor_sekunden=5, link="5")
    texte = b.weiter(20, TSLA=103.0)
    assert len(texte) == 1 and "• Ausblick Gewinnspanne Q1: 16,1 %, erwartet 17,2 % → schlechter als erwartet" in texte[0], texte


def test_dieselbe_geschichte_nur_noch_wenn_der_kurs_reagiert(buehne):
    b = buehne()
    b.weiter(240, NVDA=100.0)
    b.meldung("House passes AI chip export control bill", link="1")
    assert len(b.weiter(8, NVDA=100.0)) == 1
    b.engine._gedaechtnis.eintraege[0]["zeit"] = (b.zeit - timedelta(hours=2)).isoformat()
    b.meldung("Broad chips export-control bill clears US House, sending US chip stocks lower premarket", quelle="marketfeed", link="2")
    assert b.weiter(60, NVDA=100.0) == [], "zwei Stunden später noch einmal dasselbe"
    b.meldung("Trump signs AI chip export controls into law", link="3")
    texte = b.weiter(8, NVDA=100.0)
    assert len(texte) == 1 and "„Trump signs AI chip export controls into law“" in texte[0], texte


def test_grund_fuer_grosse_bewegungen(buehne):
    e, jetzt = buehne().engine, um(17, 0)
    e.zustand["schlagzeilen"] = {
        "NVDA": {"titel": "x", "zeit": um(10, 0).isoformat(), "stimmung": -0.9, "klasse": "Exportregeln und Verbote"},
        "TSLA": {"titel": "y", "zeit": um(11, 0).isoformat(), "stimmung": 0.7, "klasse": "Mehr Absatz"},
        "AAPL": {"titel": "z", "zeit": um(11, 0).isoformat(), "stimmung": -0.5, "klasse": "Nachricht"}}
    bewegt = [("NVDA", "Nvidia", -0.05), ("AMD", "AMD", -0.04), ("TSLA", "Tesla", -0.03), ("AAPL", "Apple", -0.03), ("MU", "Micron", -0.01)]
    assert e._gruende(bewegt, jetzt) == ["📰 Warum: Nvidia, AMD – Exportregeln und Verbote"], "Tesla fällt trotz guter Nachricht: Das ist nicht der Grund"
    assert e._gruende([("TSLA", "Tesla", 0.03)], jetzt) == ["📰 Warum: Tesla – Mehr Absatz"] and e._gruende([("TSLA", "Tesla", 0.03)], um(17, 0, tag=11)) == []


# ---------------------------------------------------------------- US-Zahlen mit festem Termin
def us_termin(zp: datetime, titel: str, original: str, prognose: str = "", zuletzt: str = "") -> Termin:
    """Ein Termin, wie ihn der Wirtschaftskalender liefert."""
    zusatz = ", ".join(f"{wort} {zahl_deutsch(w)}" for wort, w in (("Prognose", prognose), ("zuletzt", zuletzt)) if w)
    return Termin(zp.date().isoformat(), "makro", titel, zeit=zp.isoformat(), zusatz=zusatz, land="USD", original=original, prognose=prognose, zuletzt=zuletzt)


def _termine_1430(b: Buehne) -> None:
    b.engine._kalender_fest = Kalender([
        us_termin(um(14, 30), "USA: Kerninflation (PCE)", "Core PCE Price Index m/m", "0.2%", "0.3%"),
        us_termin(um(14, 30), "USA: Bruttoinlandsprodukt", "Final GDP q/q", "4.3%")], "")


def test_zahlen_derselben_uhrzeit_eine_vorwarnung(buehne):
    b = buehne(um(13, 45))
    _termine_1430(b)
    b.engine._makro_vorwarnung(b.zeit)
    b.engine._makro_vorwarnung(b.zeit + timedelta(minutes=5))
    assert b.texte == ["⏰ In 45 Min (14:30 Uhr): 2 wichtige US-Zahlen\n• Kerninflation (PCE) zum Vormonat: Prognose 0,2 %, zuletzt 0,3 %\n"
                       "• Wirtschaftswachstum (BIP, aufs Jahr gerechnet): Prognose 4,3 %\nInflation über der Prognose ist meist schlecht für Tech-Aktien, darunter meist gut.\n"
                       "Die Kurse können dann in Sekunden springen, auch durch einen Knock-out."], b.texte
    assert b.engine.nachrichten[0].chart is not None


@pytest.mark.parametrize("werte_kamen", [False, True])
def test_ohne_werte_wenigstens_die_reaktion(buehne, werte_kamen):
    b = buehne(um(14, 25))
    _termine_1430(b)
    b.weiter(320, QQQ=100.0)
    if werte_kamen:
        b.meldung("US Core PCE Price Index MoM Actual 0.4% (Forecast 0.2%, Previous 0.3%)", quelle="FinancialJuice", vor_sekunden=5)
    texte = b.weiter(170, QQQ=99.5)
    b.engine._makro_danach(b.zeit)
    b.engine._makro_danach(b.zeit + timedelta(minutes=2))
    danach = [t for t in b.texte if t.startswith("🌍 Die Zahlen von 14:30")]
    if werte_kamen:
        assert danach == [] and "• Kerninflation (PCE) zum Vormonat: 0,4 %, erwartet 0,2 %, zuletzt 0,3 % → höher als erwartet" in texte[0], b.texte
    else:
        assert danach == ["🌍 Die Zahlen von 14:30 sind raus: Kerninflation (PCE), Bruttoinlandsprodukt\nDer Markt nimmt sie schlecht auf: Nasdaq seitdem −0,5 %\n"
                          "Die genauen Werte habe ich noch nicht. Sie kommen, sobald eine Quelle sie meldet."], b.texte


def test_kurssprung_nennt_den_termin_als_grund(buehne):
    b = buehne(um(14, 25))
    _termine_1430(b)
    b.weiter(300, QQQ=100.0, NVDA=100.0)
    texte = b.weiter(100, QQQ=98.8, NVDA=97.0)
    assert any("📰 Wahrscheinlicher Grund: Kerninflation (PCE), Bruttoinlandsprodukt (um 14:30)" in t for t in texte), texte


def test_nachzuegler_zu_den_zahlen_klingeln_nicht_noch_einmal(buehne):
    b = buehne(um(14, 25))
    _termine_1430(b)
    b.weiter(304, QQQ=100.0, NVDA=100.0, TSLA=100.0)
    b.meldung("US GDP Growth Rate QoQ Final Actual 4.4% (Forecast 4.3%, Previous 4.3%)", quelle="FinancialJuice", vor_sekunden=3, link="1")
    b.meldung("US Core PCE Price Index MoM Actual 0.4% (Forecast 0.2%, Previous 0.3%)", quelle="FinancialJuice", vor_sekunden=2, link="2")
    texte = b.weiter(20, QQQ=100.0)
    assert len(texte) == 1 and texte[0].startswith("🌍 US-Zahlen: Kerninflation höher als erwartet – eher schlecht 📉\n• Kerninflation (PCE) zum Vormonat: 0,4 %"), texte
    b.meldung("US Durable Goods Orders Actual -0.8% (Forecast -1.0%, Previous 0.7%)", quelle="FinancialJuice", vor_sekunden=2, link="3")
    b.meldung("Fed's preferred inflation gauge rose 3.0% in November, higher than expected", quelle="CNBC", vor_sekunden=2, link="4")
    assert b.weiter(120, QQQ=99.6, NVDA=98.9, TSLA=99.5) == [], "Beiwerk und der Artikel dazu"
    b.engine._makro_danach(b.zeit + timedelta(seconds=40))
    assert b.texte[-1] == ("🌍 Schlechte Reaktion auf die US-Zahlen von 14:30: Nasdaq −0,4 %\nAm stärksten: Nvidia −1,1 % · Tesla −0,5 %"), b.texte[-1]
    b.meldung("US Core PCE Price Index YoY Actual 3.0% (Forecast 2.8%, Previous 2.8%)", quelle="FinancialJuice", vor_sekunden=2, link="5")
    assert b.weiter(20, QQQ=99.6) == [], "auch die Jahresrate ist höher: nichts Neues"
    b.meldung("US Core PCE Price Index YoY Actual 2.8% (Forecast 2.8%, Previous 2.8%)", quelle="marketfeed", vor_sekunden=2, link="6")
    assert b.weiter(20, QQQ=99.6) == [], "„wie erwartet“ würde der ersten Meldung nur widersprechen"


def test_nach_der_kernrate_des_amtes_ist_ruhe(buehne):
    """So war es am 23.12.2026: Um 14:30:29 stimmte alles, danach kamen noch zwei Meldungen, die der ersten zu widersprechen schienen."""
    b = buehne(um(14, 25))
    _termine_1430(b)
    b.weiter(304, QQQ=100.0)
    b.meldung("US GDP QoQ Final Actual 4.3% (Forecast 4.3%, Previous 4.3%)", quelle="FinancialJuice", vor_sekunden=3, link="1")
    assert ["Wirtschaftswachstum wie erwartet" in t for t in b.weiter(20, QQQ=100.0)] == [True]
    b.meldung("US core PCE m/m 0.2%; US PCE m/m 0.1%; US core PCE y/y 3.4%; US PCE y/y 3.8%", quelle="US-Statistikamt", vor_sekunden=1, link="2")
    assert ["Kerninflation wie erwartet" in t for t in b.weiter(8, QQQ=100.0)] == [True]
    b.meldung("US Core PCE Price Index YoY Actual 3.413079% (Forecast 3.3%, Previous 3.3%)", quelle="FinancialJuice", vor_sekunden=2, link="3")
    b.meldung("US PCE Price Index MoM Actual 0.1% (Forecast 0.0%, Previous 0.3%)", quelle="FinancialJuice", vor_sekunden=2, link="4")
    b.meldung("US PCE Price Index YoY Actual 3.8% (Forecast 3.7%, Previous 3.8%)", quelle="FinancialJuice", vor_sekunden=2, link="5")
    assert b.weiter(90, QQQ=100.0) == [], "die Gesamtrate nach der Kernrate"
    b.meldung("US Core PCE Prices QoQ Final Actual 2.6% (Forecast 2.5%, Previous 2.5%)", quelle="marketfeed", vor_sekunden=2, link="6")
    assert b.weiter(60, QQQ=100.0) == [], "und die Quartalszahl aus dem Bericht zum BIP"


def test_eine_andere_wichtige_zahl_kommt_auch_spaeter_noch(buehne):
    b = buehne(um(14, 25))
    _termine_1430(b)
    b.weiter(304, QQQ=100.0)
    b.meldung("US GDP Growth Rate QoQ Final Actual 4.4% (Forecast 4.3%, Previous 4.3%)", quelle="FinancialJuice", vor_sekunden=3, link="1")
    assert ["Wirtschaftswachstum höher als erwartet" in t for t in b.weiter(20, QQQ=100.0)] == [True]
    b.meldung("US Core PCE Price Index MoM Actual 0.4% (Forecast 0.2%, Previous 0.3%)", quelle="FinancialJuice", vor_sekunden=2, link="2")
    assert ["Kerninflation höher als erwartet" in t for t in b.weiter(60, QQQ=100.0)] == [True]


def test_sind_alle_zahlen_da_geht_es_sofort_raus(buehne):
    """Das Amt liefert alles auf einmal: Dann wartet niemand noch zwölf Sekunden auf weitere Zeilen."""
    b = buehne(um(14, 25))
    _termine_1430(b)
    b.weiter(304, QQQ=100.0)
    b.meldung("US GDP q/q 4.4%", quelle="US-Statistikamt", vor_sekunden=1, link="1")
    assert b.weiter(4, QQQ=100.0) == [], "die Inflation fehlt noch"
    b.meldung("US core PCE m/m 0.4%; US PCE m/m 0.3%; US core PCE y/y 3.0%; US PCE y/y 2.9%", quelle="US-Statistikamt", vor_sekunden=1, link="2")
    texte = b.weiter(4, QQQ=100.0)
    assert len(texte) == 1 and texte[0].split("\n")[:3] == [
        "🌍 US-Zahlen: Kerninflation höher als erwartet – eher schlecht 📉",
        "• Kerninflation (PCE) zum Vormonat: 0,4 %, erwartet 0,2 %, zuletzt 0,3 % → höher als erwartet",
        "• Wirtschaftswachstum (BIP, aufs Jahr gerechnet): 4,4 %, erwartet 4,3 % → höher als erwartet"], texte


def test_die_inflation_wartet_nicht_auf_den_abstand_zum_bip(buehne):
    """Kommt das BIP zuerst und die Inflation etwas später, geht auch sie sofort raus. Danach ist Ruhe."""
    b = buehne(um(14, 25))
    _termine_1430(b)
    b.weiter(304, QQQ=100.0)
    b.meldung("US GDP q/q 4.4%", quelle="US-Statistikamt", vor_sekunden=1, link="1")
    assert ["Wirtschaftswachstum höher als erwartet" in t for t in b.weiter(16, QQQ=100.0)] == [True]
    b.meldung("US core PCE m/m 0.4%; US PCE m/m 0.3%; US core PCE y/y 3.0%; US PCE y/y 2.9%", quelle="US-Statistikamt", vor_sekunden=1, link="2")
    texte = b.weiter(4, QQQ=100.0)
    assert len(texte) == 1 and texte[0].startswith("🌍 US-Zahlen: Kerninflation höher als erwartet – eher schlecht 📉"), texte
    b.meldung("US NOV CORE PCE PRICE INDEX +0.4 PCT (CONSENSUS +0.2 PCT) VS OCT +0.3 PCT; YEAR-OVER-YEAR +3.0 PCT (CONS +2.8 PCT)", quelle="marketfeed", vor_sekunden=1, link="3")
    b.meldung("US Q3 FINAL GDP +4.4 PCT (CONSENSUS +4.3 PCT), PRELIM +4.3 PCT", quelle="marketfeed", vor_sekunden=1, link="4")
    assert b.weiter(80, QQQ=100.0) == [], "dieselben Zahlen aus der nächsten Quelle"


def test_reaktion_kommt_noch_einmal_wenn_sie_viel_groesser_wird(buehne):
    b = buehne(um(14, 25))
    _termine_1430(b)
    b.weiter(304, QQQ=100.0)
    b.meldung("US Core PCE Price Index MoM Actual 0.4% (Forecast 0.2%, Previous 0.3%)", quelle="FinancialJuice", vor_sekunden=2)
    texte = b.weiter(16, QQQ=99.7)
    assert len(texte) == 1 and "Nasdaq 100 seit der Meldung −0,3 %" in texte[0], texte
    b.weiter(140, QQQ=99.7)
    kopie = {**b.engine.zustand, "gewarnt": list(b.engine.zustand["gewarnt"])}
    b.engine._makro_danach(b.zeit + timedelta(seconds=30))
    assert len(b.texte) == 1, "steht schon in der ersten Meldung"
    b.engine.zustand["gewarnt"] = [x for x in kopie["gewarnt"] if not x.startswith("danach")]
    b.weiter(20, QQQ=99.3)
    b.engine._makro_danach(b.zeit + timedelta(seconds=10))
    assert b.texte[-1].startswith("🌍 Schlechte Reaktion auf die US-Zahlen von 14:30: Nasdaq −0,7 %"), b.texte


def test_kurssprung_nennt_das_ergebnis_der_zahlen(buehne):
    b = buehne(um(14, 25))
    _termine_1430(b)
    b.weiter(304, QQQ=100.0)
    b.meldung("US Core PCE Price Index MoM Actual 0.4% (Forecast 0.2%, Previous 0.3%)", quelle="FinancialJuice", vor_sekunden=2)
    b.weiter(16, QQQ=100.0)
    texte = b.weiter(100, QQQ=98.8)
    assert len(texte) == 1 and "📰 Wahrscheinlicher Grund: Kerninflation höher als erwartet (um 14:30)" in texte[0], texte


def test_monats_und_jahresrate_stehen_beide_in_der_vorwarnung(buehne):
    b, zp = buehne(um(13, 45)), um(14, 30)
    b.engine._kalender_fest = Kalender([us_termin(zp, "USA: Kerninflation (CPI)", "Core CPI m/m", "0.3%", "0.2%"),
                                        us_termin(zp, "USA: Inflationsdaten (CPI)", "CPI m/m", "0.3%"), us_termin(zp, "USA: Inflationsdaten (CPI)", "CPI y/y", "2.8%", "2.7%")], "")
    b.engine._makro_vorwarnung(b.zeit)
    assert b.texte[0].split("\n")[:4] == ["⏰ In 45 Min (14:30 Uhr): 3 wichtige US-Zahlen", "• Kerninflation (CPI) zum Vormonat: Prognose 0,3 %, zuletzt 0,2 %",
                                          "• Inflation (CPI) zum Vormonat: Prognose 0,3 %", "• Inflation (CPI) zum Vorjahr: Prognose 2,8 %, zuletzt 2,7 %"]


def test_die_app_bekommt_die_us_zahlen_und_die_kurse_davor(buehne):
    """Ab der Minute, in der sie kommen: Die App zeigt, wer seitdem losläuft. Die Werte kommen in mehreren Meldungen nach."""
    b = buehne(um(14, 25))
    _termine_1430(b)
    e = b.engine
    e.app = SimpleNamespace(gebraucht=lambda: False, fragen=lambda: [], fokus=lambda: {}, senden=lambda m: None, umzug={})
    b.weiter(290, QQQ=100.0, NVDA=99.0)
    e._uszahlen(b.zeit)
    assert e.zustand["uszahlen"] == {} and "uz" not in e.stand_daten(b.zeit)
    b.weiter(16, QQQ=100.0, NVDA=99.0)
    e._uszahlen(b.zeit)
    uz = e.stand_daten(b.zeit)["uz"]
    assert uz["t"] == int(um(14, 30).timestamp()) and uz["n"] == "2 wichtige US-Zahlen" and set(uz) == {"t", "n", "b"} and e._stand_sofort
    assert uz["b"]["NVDA"] == 99.0 and {"NVDA", "QQQ"} <= set(uz["b"])
    b.meldung("US Core PCE Price Index MoM Actual 0.4% (Forecast 0.2%, Previous 0.3%)", quelle="FinancialJuice", vor_sekunden=5)
    b.weiter(30, QQQ=99.5, NVDA=97.0)
    uz = e.stand_daten(b.zeit)["uz"]
    assert (uz["h"], uz["r"], uz["b"]["NVDA"]) == ("Kerninflation höher als erwartet", -1, 99.0)
    assert uz["w"] == ["Kerninflation (PCE) zum Vormonat: 0,4 %, erwartet 0,2 %, zuletzt 0,3 % → höher als erwartet"]
    b.meldung("US GDP QoQ Actual 4.3% (Forecast 4.3%)", quelle="FinancialJuice", vor_sekunden=5)
    b.weiter(90, QQQ=99.5, NVDA=97.0)
    uz = json.loads(json.dumps(e.stand_daten(b.zeit)))["uz"]
    assert uz["h"] == "Kerninflation höher als erwartet" and len(uz["w"]) == 2 and uz["w"][1].startswith("Wirtschaftswachstum")
    assert "uz" not in e.stand_daten(b.zeit + timedelta(hours=13))


def test_meldungen_zu_den_us_zahlen_oeffnen_den_countdown(buehne):
    """Vorwarnung, Ergebnis und Reaktion tragen die Uhrzeit der Zahlen mit: Ein Tipp darauf zeigt in der App dieselbe Seite."""
    zp = int(um(14, 30).timestamp())
    b = buehne(um(13, 45))
    _termine_1430(b)
    b.engine.app = SimpleNamespace(gebraucht=lambda: False, fragen=lambda: [], fokus=lambda: {}, senden=lambda m: None, umzug={})
    b.engine._makro_vorwarnung(b.zeit)
    assert [n.daten for n in b.engine.nachrichten] == [{"uz": zp}] and b.engine.nachrichten[0].fuer_app()["d"] == {"uz": zp}
    b.zeit = um(14, 25)
    b.weiter(304, QQQ=100.0)
    b.meldung("US Core PCE Price Index MoM Actual 0.4% (Forecast 0.2%, Previous 0.3%)", quelle="FinancialJuice", vor_sekunden=3)
    b.weiter(20, QQQ=100.0)
    assert b.texte[-1].startswith("🌍 US-Zahlen: Kerninflation höher als erwartet") and b.engine.nachrichten[-1].daten == {"uz": zp}
    b.weiter(170, QQQ=99.4)
    b.engine._makro_danach(b.zeit)
    assert b.texte[-1].startswith("🌍 Schlechte Reaktion auf die US-Zahlen von 14:30") and b.engine.nachrichten[-1].daten == {"uz": zp}


def test_welche_termine_einen_countdown_bekommen():
    zp = um(14, 30)
    rede, zahl = us_termin(zp, "Rede des Fed-Chefs", "Fed Chair Speaks"), us_termin(zp, "USA: Arbeitsmarktbericht", "Non-Farm Employment Change")
    for titel in ("Pressekonferenz der Fed", "Fed-Protokoll", "EZB-Zinsentscheid", "Inflation in der Eurozone"):
        assert uszahlen_seite(zp, [us_termin(zp, titel, "x")]) is None, titel
    assert uszahlen_seite(zp, [rede]) is None and uszahlen_seite(zp, [rede, zahl]) == {"uz": int(zp.timestamp())}
    assert uszahlen_seite(um(20, 0), [us_termin(um(20, 0), "Fed-Zinsentscheid", "FOMC Statement")]) == {"uz": int(um(20, 0).timestamp())}


def test_nur_meldungen_zur_rechten_zeit_gehoeren_zu_den_zahlen(buehne):
    b = buehne(um(14, 31))
    assert b.engine._uszahlen_zu(b.zeit) is None, "noch keine Zahlen heute"
    b.engine.zustand["uszahlen"] = {"t": int(um(14, 30).timestamp()), "n": "Kerninflation (PCE)", "b": {}, "z": {}}
    passt = [bool(b.engine._uszahlen_zu(z)) for z in (um(14, 27), um(14, 28), um(14, 30, 5), um(14, 50), um(14, 51), um(14, 30, tag=10))]
    assert passt == [False, True, True, True, False, False]


def test_eine_rede_ist_keine_zahl(buehne):
    b = buehne(um(20, 0, 5))
    b.engine.app = SimpleNamespace()
    b.engine._kalender_fest = Kalender([us_termin(um(20, 0), "Rede des Fed-Chefs", "Fed Chair Speaks")], "")
    b.engine._uszahlen(b.zeit)
    assert b.engine.zustand["uszahlen"] == {}


def test_nackter_wert_reicht_die_prognose_steht_im_kalender(buehne):
    b = buehne(um(14, 25))
    _termine_1430(b)
    b.weiter(304, QQQ=100.0)
    b.meldung("US core PCE prices rose 0.4% in November", quelle="CNBC", vor_sekunden=2)
    texte = b.weiter(20, QQQ=100.0)
    assert [t.split("\n")[:2] for t in texte] == [["🌍 US-Zahlen: Kerninflation höher als erwartet – eher schlecht 📉",
                                                  "• Kerninflation (PCE) zum Vormonat: 0,4 %, erwartet 0,2 %, zuletzt 0,3 % → höher als erwartet"]]
    b = buehne(um(14, 55))
    _termine_1430(b)
    b.weiter(4, QQQ=100.0)
    b.meldung("US core PCE prices rose 0.4% in November", quelle="CNBC", vor_sekunden=2)
    assert b.weiter(60, QQQ=100.0) == [], "eine halbe Stunde später ist das keine Neuigkeit mehr"


@pytest.mark.parametrize("satz, prognose, kopf", [
    ("lower the target range for the federal funds rate by 1/4 percentage point to 3-1/4 to 3-1/2 percent", "3.50%",
     "Fed senkt die Zinsen um 0,25 Punkte auf 3,25 bis 3,50 %, wie erwartet"),
    ("maintain the target range for the federal funds rate at 3-1/2 to 3-3/4 percent", "3.50%",
     "Fed lässt die Zinsen unverändert bei 3,50 bis 3,75 %, anders als erwartet"),
])
def test_zinsentscheid_direkt_von_der_fed(buehne, satz, prognose, kopf):
    zp = um(20, 0)
    b = buehne(zp - timedelta(minutes=5))
    b.engine._kalender_fest = Kalender([us_termin(zp, "Fed-Zinsentscheid", "FOMC Statement"),
                                        us_termin(zp, "Fed-Zinsentscheid", "Federal Funds Rate", prognose, "3.75%")], "")
    b.engine.zustand["gewarnt"].append(f"makro|{zp.isoformat()}")
    b.weiter(304, QQQ=100.0)
    b.meldung(f"Fed decided to {satz}", quelle="US-Notenbank", vor_sekunden=1)
    texte = b.weiter(12, QQQ=100.0)
    assert [t.split("\n")[0] for t in texte] == [f"🌍 {kopf}"]
    b.meldung("FED DECISION: RATES TO 3.25%-3.50%", quelle="marketfeed", vor_sekunden=1)
    texte = b.weiter(80, QQQ=99.0)
    assert len(texte) == 1 and f"📰 Wahrscheinlicher Grund: {kopf} (um 20:00)" in texte[0], texte


def test_rund_um_den_termin_fragen_schnelle_quellen_oefter(buehne):
    schnell, normal = Quelle("marketfeed", 20, list, eilig=8), Quelle("CNBC", 45, list)
    t = NewsTicker([schnell, normal], log=lambda t: None)
    t.abfragen(schnell), t.abfragen(normal)
    in_neun = time.monotonic() + 9
    assert not t._dran(schnell, in_neun) and not t._dran(normal, in_neun)
    t.termin(3)
    assert t._dran(schnell, in_neun) and not t._dran(schnell, in_neun - 4) and not t._dran(normal, in_neun)
    schnell.fehler, schnell.faellig = 1, in_neun + 60
    assert t._dran(schnell, in_neun), "nur das Netz hat gehakt: gleich noch einmal"
    schnell.abgelehnt = True
    assert not t._dran(schnell, in_neun), "wer gerade blockt, wird nicht noch öfter gefragt"


def test_wer_selten_antwortet_wird_fuer_den_termin_aufgespart():
    q = Quelle("FinancialJuice", 95, list, aufsparen=True)
    t = NewsTicker([q], log=lambda t: None)
    jetzt = time.monotonic()
    q.zuletzt, q.faellig = jetzt - 200, jetzt
    assert t._dran(q, jetzt), "ohne Termin ganz normal"
    t.termin(60)
    assert not any(t._dran(q, jetzt + s) for s in (0, 30, 59, 65)), "kurz vor dem Termin nicht mehr fragen"
    assert t._dran(q, jetzt + 71), "zehn Sekunden danach genau einmal"
    q.zuletzt, q.faellig = jetzt + 71, jetzt + 166
    assert not t._dran(q, jetzt + 80) and not t._dran(q, jetzt + 100) and t._dran(q, jetzt + 167), "danach im erlaubten Abstand"
    t.termin(300)
    q.zuletzt, q.faellig = jetzt, jetzt + 95
    assert t._dran(q, jetzt + 96), "bis dahin ist noch genug Zeit"


# ---------------------------------------------------------------- Aktie des Tages (live → schwerpunkt)
def _fokus(b, **k):
    b.cfg["live"]["schwerpunkt"] = {"name": "Dein Fokus", "zeichen": "⭐", "bis": "2026-12-09", "symbole": ["NVDA"], "wichtig": ["NVDA"], "index": {},
                                    "sprung_faktor": 0.6, "boersenstart": {"vorher_minuten": 10, "start_ab_minuten": 2, "takt_minuten": 5, "bis_minuten": 60}, **k}


def test_aktie_des_tages_mittelgrosse_meldung_kommt_sofort(buehne):
    for fokus in (False, True):
        b = buehne()
        if fokus:
            _fokus(b)
        b.weiter(240, NVDA=100.0, AAPL=100.0)
        b.meldung("Nvidia halts H200 production for China")
        b.meldung("Apple halts Vision Pro production", link="https://example.com/b")
        texte = b.weiter(20)
        assert len(texte) == (1 if fokus else 0), texte
        if fokus:
            assert "Nvidia" in texte[0] and "halts H200 production" in texte[0] and "Weniger Aufträge" in texte[0]
            assert b.engine.nachrichten[-1].eilig, "klingelt durch"
            b.meldung("Nvidia halts production of H200 chips for China", quelle="CNBC", link="https://example.com/c")
            assert b.weiter(20) == [], "dieselbe Geschichte nicht noch einmal"


def test_aktie_des_tages_meldet_kleinere_spruenge(buehne):
    for fokus in (False, True):
        b = buehne()
        if fokus:
            _fokus(b)
        b.engine._atr = lambda sym, jetzt: 0.05          # schwankt 5 % am Tag: üblich wären 1,75 %
        b.weiter(240, NVDA=100.0, AAPL=100.0)
        texte = b.weiter(80, NVDA=98.7, AAPL=98.7) + b.weiter(24)       # −1,3 %
        assert [t.split(" −")[0] for t in texte] == (["⚡ Nvidia"] if fokus else []), texte


def test_nachrichten_im_ueberblick_und_in_jedem_zwischenstand(buehne):
    b = buehne(um(15, 19))
    _fokus(b)
    jetzt = b.zeit.astimezone(timezone.utc)

    def feed(titel, quelle, minuten):
        return Meldung(titel, f"https://example.com/{minuten}", quelle, jetzt - timedelta(minutes=minuten))
    b.ticker.quellen = [
        Quelle("CNBC", 60, lambda: [feed("China vows countermeasures over US chip export law", "CNBC", 90),
                                feed("Apple raises iPhone prices in Europe", "CNBC", 80)]),
        Quelle("Google NVDA en", 120, lambda: [feed("Congress passes chip export controls bill amid Nvidia scandal", "Bloomberg", 600)]),
        Quelle("Google AAPL en", 300, lambda: pytest.fail("Quellen anderer Aktien kosten nur Zeit")),
    ]
    b.engine._boersenstart(um(15, 20))
    vorab = b.texte[-1]
    assert "Das Wichtigste zu Nvidia seit dem letzten US-Schluss:" in vorab, vorab
    assert "📉 Exportregeln und Verbote: China vows countermeasures over US chip export law (CNBC, 13:49)" in vorab
    assert "📉 Exportregeln und Verbote: Congress passes chip export controls bill amid Nvidia scandal (Bloomberg, 05:19)" in vorab
    assert "iPhone" not in vorab

    def stand(m):
        b.zeit = um(15, m)
        b.speicher.aktualisieren(0)
        b.engine._boersenstart(b.zeit)
        assert b.texte[-1].startswith(f"📊 Zwischenstand 15:{m} – Nvidia"), b.texte[-1]
    b.zeit = um(15, 36)
    b.meldung("China vows countermeasures over US chip export law", vor_sekunden=1200, quelle="CNBC")
    stand(36)
    assert "📰 Nichts Neues zu Nvidia." in b.texte[-1], b.texte[-1]
    b.meldung("Trump says he will veto the chip export bill", vor_sekunden=60, link="https://example.com/v")
    b.meldung("Nvidia CEO Huang to speak at CES on January 5", vor_sekunden=90, link="https://example.com/w")
    b.meldung("Money Matters: Congress Passes AI Chip Export Restrictions Amid Nvidia Scandal", vor_sekunden=80, quelle="WKMG", link="https://example.com/x")
    stand(41)
    zeilen = [z for z in b.texte[-1].splitlines() if z[0] in "📈📉📰"]
    assert zeilen == ["📈 Exportregeln wackeln: Trump says he will veto the chip export bill (Reuters, 15:35)",
                      "📰 Nvidia CEO Huang to speak at CES on January 5 (Reuters, 15:34)"], b.texte[-1]
    stand(46)
    assert "📰 Nichts Neues zu Nvidia." in b.texte[-1], "jede Schlagzeile nur einmal"
    # Zur vollen Stunde ersetzt das Marktupdate den Zwischenstand: Die Nachrichten zur Aktie des Tages stehen dann dort
    b.zeit = um(17, 0)
    b.speicher.aktualisieren(0)
    b.meldung("Nvidia CEO Huang details compliance overhaul to rebuild trust", vor_sekunden=600, link="https://example.com/p")
    b.meldung("Trump signs chip export bill into law", vor_sekunden=300, link="https://example.com/q")
    b.meldung("Scoop: Apple car launches in Richmond", vor_sekunden=200, quelle="Axios", link="https://example.com/r")
    update = b.engine.marktupdate_text(b.zeit).splitlines()
    assert "📉 Exportregeln und Verbote: Trump signs chip export bill into law (Reuters, 16:55)" in update, update
    assert "📰 Nvidia CEO Huang details compliance overhaul to rebuild trust (Reuters, 16:50)" in update
    assert sum("Trump signs" in z for z in update) == 1 and not any("Richmond" in z for z in update), update


def test_aktie_kommt_mitten_am_tag_in_den_fokus(buehne):
    """„Alphabet ist jetzt auch wichtig für heute“: nicht erst beim nächsten Zwischenstand etwas dazu hören."""
    start = {"vorher_minuten": 10, "start_ab_minuten": 2, "takt_minuten": 5, "bis_minuten": 60, "danach_minuten": 30}
    b = buehne(um(17, 5))
    _fokus(b, boersenstart=start)
    b.engine.zustand["boersenstart"] = {"datum": "2026-12-09", "vorab": True, "takt": 18, "erklaert": True}
    assert b.weiter(8, NVDA=100.0, AAPL=100.0) == []
    b.engine.zustand.pop("fokus_aktien")  # Zustand eines älteren Stands: Dort stehen nur die Schlagzeilen vom Tag
    b.engine._fokus_gezeigt().merken("Congress passes chip export controls bill", "NVDA", "Exportregeln und Verbote", b.zeit)
    jetzt = b.zeit.astimezone(timezone.utc)
    b.ticker.quellen = [Quelle("CNBC", 60, lambda: [Meldung("Apple halts Vision Pro production", "https://example.com/1", "CNBC", jetzt - timedelta(minutes=200)),
                                                    Meldung("Nvidia auditor PwC resigns", "https://example.com/2", "CNBC", jetzt - timedelta(minutes=100))])]
    _fokus(b, symbole=["NVDA", "AAPL"], wichtig=["NVDA", "AAPL"], boersenstart=start)
    b.engine._fokus_zugang(b.zeit)
    neu, = [t for t in b.texte if "Neu im Fokus" in t]
    assert neu.startswith("⭐ Neu im Fokus: Apple\n") and "Apple 100,00 $" in neu and "Long über" in neu, neu
    assert "Weniger Aufträge, Absatz oder Produktion: Apple halts Vision Pro production (CNBC, 13:45)" in neu and "PwC" not in neu
    assert neu.endswith("Ab jetzt: alle 30 Minuten ein Stand, wichtige Nachrichten und Kurssprünge sofort.")
    n = b.engine.nachrichten[-1]
    assert n.chart.symbol == "AAPL" and n.eilig and not n.weitere
    b.ticker.quellen = []
    b.engine._fokus_zugang(b.zeit)
    assert sum("Neu im Fokus" in t for t in b.texte) == 1, "nur einmal"
    # Der nächste Zwischenstand zeigt beide, auch im Bild
    b.zeit = um(17, 30)
    b.speicher.aktualisieren(0)
    b.engine._boersenstart(b.zeit)
    stand, n = b.texte[-1], b.engine.nachrichten[-1]
    assert stand.startswith("📊 Zwischenstand 17:30 – Nvidia und Apple\n") and "Nvidia 100" in stand and "Apple 100" in stand, stand
    assert (n.chart.symbol, [c.symbol for c in n.weitere]) == ("NVDA", ["AAPL"])
    assert Image.open(io.BytesIO(n.bild)).size == (1200, 1800) and n.fuer_app()["c"]["s"] == "NVDA"
    # Am nächsten Tag steht der Fokus von Anfang an fest: keine Extra-Meldung
    b.engine.zustand["fokus_aktien"] = {"datum": "2026-12-08", "aktien": ["NVDA"]}
    b.engine._fokus_zugang(b.zeit)
    assert sum("Neu im Fokus" in t for t in b.texte) == 1
    # Gestern und heute früh gab es keinen Fokus, jetzt kommt mitten am Tag einer dazu: Das ist wieder neu
    b.engine.zustand.update(fokus_aktien={"datum": "2026-12-07", "aktien": ["NVDA"]}, tagesbericht="2026-12-09")
    b.engine._fokus_zugang(b.zeit)
    neu = [t for t in b.texte if "Neu im Fokus" in t]
    assert len(neu) == 2 and neu[1].startswith("⭐ Neu im Fokus: Apple\n"), neu
    b.engine._fokus_zugang(b.zeit)
    assert sum("Neu im Fokus" in t for t in b.texte) == 2, "nur einmal"


def test_offenes_signal_steht_in_jedem_stand_mit_gewinn_ziel_und_stop(buehne):
    """Am 22.12.2026 kam um 18:25 „Alphabet Short“. Danach zählt nur noch: Wie steht es, wo ist das Ziel, wo der Stop?"""
    b = buehne(um(18, 29))
    _fokus(b, symbole=["NVDA", "AAPL"], wichtig=["NVDA", "AAPL"],
           boersenstart={"vorher_minuten": 10, "start_ab_minuten": 2, "takt_minuten": 5, "bis_minuten": 60, "danach_minuten": 30})
    e = b.engine
    e.zustand["boersenstart"] = {"datum": "2026-12-09", "vorab": True, "takt": 30, "erklaert": True}
    e.zustand["einstiege"]["AAPL"] = um(18, 25).isoformat()
    t = PapierTrade("x", "AAPL", "Apple", "SHORT", "US", "$", 100.2, um(18, 25).isoformat(), 75, 101.5, 100.87, 100.87, 99.5, 50, 0)
    e.depot.trades.append(t)
    b.zeit = um(18, 30)
    b.speicher.aktualisieren(0)
    e._boersenstart(b.zeit)
    zeile = "💼 Short seit 18:25 (100,20 $): ca. +13 % · Ziel 99,50 $ · Stop 100,87 $"  # 75 x 0,2 % minus Spread
    assert "   → " + zeile in b.texte[-1].splitlines(), b.texte[-1]
    update = e.marktupdate_text(b.zeit)
    assert f"⭐ Apple 100,00 $ · {zeile}" in update.splitlines() and "💼 Offen (Papierdepot): Apple Short +13 %" in update.splitlines(), update
    e.depot.schliessen(t, 99.5, "ziel", b.zeit, e.cfg)
    assert t.ergebnis_eur > 20 and e._signal_stand("AAPL", b.zeit) == f"heute schon gemeldet: Short +{t.ergebnis_eur:.0f} €" and e._signal_stand("NVDA", b.zeit) == ""


def test_marktupdate_kommt_zur_vollen_stunde_sofort(buehne):
    """Nicht erst beim nächsten Durchlauf irgendwann in der Minute."""
    b = buehne(um(16, 59))
    b.cfg["live"]["marktupdate_stunden"] = [17]
    assert not any("Marktupdate" in t for t in b.weiter(56))
    texte = b.weiter(12)
    assert [t.splitlines()[0] for t in texte] == ["📈 Marktupdate 17:00"], texte
    assert not any("Marktupdate" in t for t in b.weiter(60)), "nur einmal"
