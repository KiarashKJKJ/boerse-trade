"""Knöpfe unter den ntfy-Meldungen: Fokus wählen, „Bin drin“, Stand (künstliche Kurse, höchstens der ntfy-Nachbau auf diesem Rechner)."""
from __future__ import annotations

import itertools
import json
import threading
import time
from concurrent.futures import Future
from types import SimpleNamespace

import pandas as pd
import pytest
import requests

from hilfen import FakeAntwort
from ntfy_nachbau import Nachbau, server
from signal_system import knoepfe, live_engine, notify
from signal_system.app_kanal import AppKanal
from signal_system.bedienung import andere_hebel
from signal_system.knoepfe import Knopf, Mitleser
from signal_system.nachricht import Nachricht
from signal_system.papierdepot import PapierTrade
from test_sofort import AKTIEN, Buehne, _fokus, kerzen, um

ECHTE_ANFRAGE = requests.Session.request  # conftest sperrt das Netz erst je Test
THEMA = "boersen-geheim123"
_nr = itertools.count()


def tipp(b: Buehne, befehl: str, vor_sekunden: float = 1) -> None:
    b.engine.mitleser.annehmen(json.dumps({"id": f"t{next(_nr)}", "time": int(b.zeit.timestamp() - vor_sekunden), "event": "message", "topic": "x", "message": befehl}))


def knoepfe_von(n: Nachricht) -> list[str]:
    return [k.name for k in n.knoepfe]


@pytest.fixture
def buehne(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))

    def bauen(start=um(17, 1)) -> Buehne:
        b = Buehne(tmp_path, start)
        b.engine.mitleser = Mitleser("https://ntfy.example", THEMA, log=b.protokoll.append, uhr=lambda: b.zeit.timestamp())
        b.engine.zustand["knoepfe_erklaert"] = "ja"
        return b
    return bauen


# ---------------------------------------------------------------- Der Weg hin und zurück
def test_zweites_thema_verraet_das_erste_nicht():
    t = knoepfe.tipp_thema(THEMA)
    assert notify.THEMA_MUSTER.fullmatch(t) and "geheim" not in t and t == knoepfe.tipp_thema(THEMA) != knoepfe.tipp_thema(THEMA + "x")


@pytest.mark.parametrize("text, erwartet", [
    ("fokus GOOGL", ("fokus", "GOOGL", "")), ("fokus-aus BRK.B", ("fokus-aus", "BRK.B", "")), ("drin NVDA LONG", ("drin", "NVDA", "LONG")),
    ("hebel NVDA 100", ("hebel", "NVDA", "100")), ("stand", ("stand", "", "")), (" news\n", ("news", "", "")),
    ("fokus googl", None), ("fokus GOOGL; rm -rf /", None), ("verkaufen NVDA", None), ("hebel NVDA 5000", None), ("", None), ("Test", None)])
def test_nur_bekannte_befehle(text, erwartet):
    t = knoepfe.lesen(json.dumps({"id": "a", "time": 5, "event": "message", "message": text}))
    assert (t and (t.name, t.aktie, t.zusatz)) == erwartet


def test_lebenszeichen_und_muell_stoeren_nicht():
    for zeile in (b"", b"{", b"null", b"[]", b'{"event":"open"}', b'{"event":"keepalive"}', b'{"event":"message"}', b'{"event":"message","message":"stand"}'):
        assert knoepfe.lesen(zeile) is None


def test_knoepfe_stehen_in_der_ntfy_meldung(monkeypatch):
    """Als JSON ohne Bild, als Kopfzeile mit Bild. Mehr als drei nimmt ntfy nicht an, und alles zusammen muss in 4096 Bytes passen."""
    gesendet = []

    def post(url, json=None, data=None, headers=None, timeout=None):
        gesendet.append((url, json, headers))
        return FakeAntwort(200, {})
    monkeypatch.setattr(notify.requests, "post", post)
    monkeypatch.setenv("NTFY_THEMA", THEMA)
    drei = [Knopf("⭐ Fokus", "fokus NVDA"), Knopf("🔎 Details", "aktie NVDA"), Knopf("📊 Stand", "stand")]
    assert notify.sende_ntfy(Nachricht("Titel\nText", "news", "NVDA", link="https://example.com/a", knoepfe=drei), {})
    _, d, _ = gesendet.pop()
    assert [a["label"] for a in d["actions"]] == ["Artikel lesen", "⭐ Fokus", "🔎 Details"]
    assert d["actions"][1] == {"action": "http", "label": "⭐ Fokus", "url": f"https://ntfy.sh/{knoepfe.tipp_thema(THEMA)}", "body": "fokus NVDA"}
    assert THEMA not in json.dumps(d["actions"]), "das geheime Thema steht nicht im Knopf"

    monkeypatch.setattr(Nachricht, "bild", b"\x89PNG")
    notify.sende_ntfy(Nachricht("Titel\nText", "kauf", "NVDA", knoepfe=drei), {})
    _, _, kopf = gesendet.pop()
    assert json.loads(kopf["Actions"])[0]["body"] == "fokus NVDA" and kopf["Actions"].isascii()

    monkeypatch.setattr(Nachricht, "bild", None)
    notify.sende_ntfy(Nachricht("Titel\n" + "Zeile mit Umlauten äöü\n" * 300, "markt", knoepfe=drei), {})
    assert len(gesendet) > 1 and all(len(x["message"].encode()) + len(json.dumps(x.get("actions", []))) <= notify.NTFY_GRENZE for _, x, _ in gesendet)
    assert [("actions" in x) for _, x, _ in gesendet] == [True] + [False] * (len(gesendet) - 1), "nur unter dem ersten Teil"
    gesendet.clear()
    notify.sende_ntfy(Nachricht("Titel\nText"), {})
    notify.sende_ntfy(Nachricht("Titel\nText", leise=True, dringend=True), {})
    assert "actions" not in gesendet[0][1] and [x["priority"] for _, x, _ in gesendet] == [3, 2]


def test_vom_knopf_bis_zur_antwort(tmp_path, monkeypatch):
    """Einmal rundherum über einen echten Server auf diesem Rechner: Meldung → Knopf → zweites Thema → System → Antwort."""
    nachbau = Nachbau()
    s = server(nachbau)
    adresse = f"http://127.0.0.1:{s.server_address[1]}"
    monkeypatch.setattr(requests.Session, "request", ECHTE_ANFRAGE)
    monkeypatch.setenv("NTFY_THEMA", THEMA)
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    b = Buehne(tmp_path, um(17, 1))
    b.cfg.setdefault("benachrichtigung", {})["ntfy_server"] = adresse
    e, echt = b.engine, []
    e._senden = None
    e.mitleser = Mitleser(adresse, THEMA, log=b.protokoll.append)
    e.mitleser.starten()

    def warte(bedingung, sekunden=10):
        ende = time.monotonic() + sekunden
        while not bedingung():
            assert time.monotonic() < ende, b.protokoll[-5:]
            time.sleep(0.02)

    warte(lambda: e.mitleser.verbunden)
    e._knoepfe_erklaeren(b.zeit)
    e.versand_abwarten()
    erste, = [n for n in nachbau.nachrichten if n["topic"] == THEMA]
    knopf = erste["actions"][1]
    assert knopf["label"] == "📊 Stand"
    b.zeit = um(17, 2)
    assert requests.post(knopf["url"], data=knopf["body"].encode(), timeout=5).ok      # das macht die ntfy-App beim Antippen
    warte(lambda: e.mitleser._neu)
    monkeypatch.setattr(e.mitleser, "neue", lambda neue=e.mitleser.neue: [type(t)(t.name, t.aktie, t.zusatz, b.zeit.timestamp(), t.id) for t in neue()])
    e.puls(b.zeit)
    e.versand_abwarten()
    echt = [n for n in nachbau.nachrichten if n["topic"] == THEMA]
    assert len(echt) == 2 and echt[1]["title"].startswith("📍 Stand jetzt 17:02") and echt[1]["attachment"], echt[-1]
    assert [a["label"] for a in echt[1]["actions"]] == ["⭐ Fokus wählen", "📰 News"]
    e.mitleser.beenden()
    s.shutdown()
    assert not any(THEMA in z or knoepfe.tipp_thema(THEMA) in z for z in b.protokoll), "die Themen gehören nicht ins öffentliche Protokoll"


def test_verbindung_bricht_ab_und_liest_nach(monkeypatch):
    protokoll, anfragen = [], []

    class Strom:
        def __init__(self, zeilen, fehler=None):
            self.zeilen, self.fehler = zeilen, fehler

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def raise_for_status(self):
            if self.fehler and not self.zeilen:
                raise self.fehler

        def iter_lines(self, chunk_size):
            yield from self.zeilen
            if self.fehler:
                raise self.fehler

    def zeile(i, t, text="stand"):
        return json.dumps({"id": i, "time": t, "event": "message", "message": text}).encode()

    geheim = requests.ConnectionError(f"https://ntfy.sh/{knoepfe.tipp_thema(THEMA)}/json")
    plan = [Strom([b'{"event":"open"}', zeile("a", 1000)], geheim), Strom([], geheim), Strom([], geheim), Strom([zeile("a", 1000), zeile("b", 1003, "news")])]
    m = Mitleser("https://ntfy.sh", THEMA, log=protokoll.append, uhr=lambda: 1010.0)
    pausen = []

    def get(url, params, **k):
        anfragen.append(params["since"])
        assert k["stream"] and k["headers"]["Accept-Encoding"] == "identity"
        return plan.pop(0)
    monkeypatch.setattr(knoepfe.requests, "get", get)
    monkeypatch.setattr(m._ende, "wait", lambda s: pausen.append(s) or (not plan and m._ende.set()))
    m._mitlesen()
    assert anfragen == [410, 1000, 1000, 1000], "nach dem Abbruch ab dem letzten Tipp nachlesen"
    assert [t.name for t in m.neue()] == ["stand", "news"], "den bekannten nicht noch einmal"
    assert pausen == [3.0, 6.0, 12.0, 3.0] and len(protokoll) == 2, (pausen, protokoll)
    assert not any("ntfy" in z for z in protokoll), "die Adresse steht nicht im Protokoll"


def test_naechster_lauf_verpasst_und_wiederholt_nichts():
    uhr = lambda: 5000.0  # noqa: E731
    m = Mitleser("https://ntfy.sh", THEMA, uhr=uhr)
    for i, t in enumerate((4900, 4950)):
        m.annehmen(json.dumps({"id": f"x{i}", "time": t, "event": "message", "message": "stand"}))
    assert len(m.neue()) == 2
    m.annehmen(json.dumps({"id": "offen", "time": 4960, "event": "message", "message": "news"}))   # kam noch an, wurde aber nicht mehr beantwortet
    stand = json.loads(json.dumps(m.stand()))
    assert stand == {"seit": 4960, "ids": ["x0", "x1"]}
    m2 = Mitleser("https://ntfy.sh", THEMA, uhr=uhr, stand=stand)
    for i, t in (("x1", 4950), ("offen", 4960)):
        m2.annehmen(json.dumps({"id": i, "time": t, "event": "message", "message": "news"}))
    assert [t.id for t in m2.neue()] == ["offen"]
    assert Mitleser("https://ntfy.sh", THEMA, uhr=lambda: 100_000.0, stand=stand).seit == 100_000 - knoepfe.NACHLESEN_S


def test_dauerfeuer_wird_gebremst():
    m = Mitleser("https://ntfy.sh", THEMA)
    for i in range(50):
        m.annehmen(json.dumps({"id": f"f{i}", "time": 1000 + i // 10, "event": "message", "message": "stand"}))
    assert len(m.neue()) == knoepfe.JE_MINUTE
    m.annehmen(json.dumps({"id": "spaeter", "time": 1100, "event": "message", "message": "stand"}))
    assert len(m.neue()) == 1


# ---------------------------------------------------------------- Was unter welcher Meldung steht
def test_jede_meldung_bekommt_passende_knoepfe(buehne):
    b = buehne()
    _fokus(b)
    b.weiter(4)
    e = b.engine
    e.depot.trades.append(PapierTrade("x", "TSLA", "Tesla", "SHORT", "US", "$", 100, um(17, 0).isoformat(), 50, 102, 101, 101, 99, 50, 0))
    for art, symbol, soll in (("kauf", "TSLA", ["✅ Bin drin", "🔎 Details", "⭐ Fokus"]), ("verkauf", "TSLA", ["⭐ Fokus", "🔎 Details"]),
                              ("news", "AAPL", ["⭐ Fokus", "🔎 Details"]), ("alarm", "NVDA", ["📊 Stand", "🔎 Details"]), ("bald", "META", ["⭐ Fokus", "🔎 Details"]),
                              ("markt", "", ["⭐ Fokus wählen", "📊 Stand", "📰 News"]), ("bericht", "", ["⭐ Fokus wählen", "📊 Stand", "📰 News"]),
                              ("alarm", "^GSPC", ["⭐ Fokus wählen", "📊 Stand", "📰 News"]), ("start", "NVDA", ["🔎 Nvidia", "⭐ Fokus wählen"]),
                              ("antwort", "AAPL", ["🟢 Bin Long", "🔴 Bin Short", "⭐ Fokus"]), ("antwort", "NVDA", ["🟢 Bin Long", "🔴 Bin Short", "☆ Fokus aus"])):
        e.senden("Text", art=art, symbol=symbol)
        n = e.nachrichten[-1]
        assert knoepfe_von(n) == soll, (art, symbol)
        for k in n.knoepfe:
            assert knoepfe.lesen(json.dumps({"id": "a", "time": 1, "event": "message", "message": k.befehl})), k
            assert len(k.name) <= 15
    e.senden("Text", art="kauf", symbol="TSLA")
    assert e.nachrichten[-1].knoepfe[0].befehl == "drin TSLA SHORT"
    e.mitleser = None
    e.senden("Text", art="markt")
    assert e.nachrichten[-1].knoepfe is None, "liest niemand mit, gibt es keine Knöpfe"


# ---------------------------------------------------------------- Stand, News, Details
def test_stand_news_und_details(buehne):
    b = buehne()
    tipp(b, "stand")
    tipp(b, "news")
    tipp(b, "aktie AAPL")
    tipp(b, "aktie SAP.DE")
    texte = b.weiter(4, AAPL=101.0)
    assert [t.split("\n")[0][:13] for t in texte] == ["📍 Stand jetzt", "📰 Wichtigste ", "🔎 Apple +1,0 "], texte
    n = b.engine.nachrichten[-1]
    assert n.chart.symbol == "AAPL" and n.art == "antwort" and n.nur_ntfy and not n.eilig
    assert b.weiter(8) == [], "nur einmal"


def test_zwei_handys_tippen_dasselbe_und_alte_tipps(buehne):
    b = buehne()
    tipp(b, "stand", 6)
    tipp(b, "stand", 1)
    assert len(b.weiter(4)) == 1
    b.weiter(24)
    tipp(b, "stand")
    assert len(b.weiter(4)) == 1, "später zählt er wieder"
    tipp(b, "stand", 3600)
    tipp(b, "fokus TSLA", 3600)
    tipp(b, "fokus META", 24 * 3600)
    assert [t.split("\n")[0] for t in b.weiter(4)] == ["⭐ Neu im Fokus: Tesla"], "der Fokus gilt auch verspätet, aber nicht von gestern"
    tipp(b, "drin AAPL LONG", 3600)
    t, = b.weiter(4)
    assert t.startswith("⏳ „Bin drin“ zu Apple von 16:01 kam erst jetzt an") and not b.engine._drin()


def test_antworten_auf_knoepfe_gehen_nicht_an_die_eigene_app(buehne):
    b, an_app = buehne(), []
    b.engine._senden = None
    b.engine.app = type("App", (), {"senden": lambda self, n: an_app.append(n.text), "fragen": lambda self: [], "abos": {}, "gerade_geoeffnet": False,
                                    "gebraucht": lambda self: False})()
    tipp(b, "stand")
    b.weiter(4)
    b.engine.senden("Kaufsignal", art="kauf", symbol="NVDA")
    b.engine.versand_abwarten()
    assert an_app == ["Kaufsignal"]


# ---------------------------------------------------------------- Fokus selbst wählen
def test_fokus_waehlen_ausprobieren_und_wieder_aus(buehne):
    b = buehne()
    e = b.engine
    b.weiter(8, TSLA=103.0, META=98.0, AAPL=100.5)
    tipp(b, "fokus-wahl")
    b.weiter(4)
    zwei, eins = e.nachrichten[-2:]
    assert eins.text.startswith("⭐ Welche Aktie soll in den Fokus?\nTesla +3,0 % · Meta −2,0 % · Apple +0,5 %") and not eins.leise
    assert knoepfe_von(eins) == ["⭐ Tesla", "⭐ Meta", "⭐ Apple"] and [k.befehl for k in eins.knoepfe] == ["fokus TSLA", "fokus META", "fokus AAPL"]
    assert zwei.leise and "(2/2)" in zwei.titel and knoepfe_von(zwei) == ["⭐ Nvidia", "⭐ Microsoft"]

    tipp(b, "fokus TSLA")
    t, = b.weiter(4)
    assert t.startswith("⭐ Neu im Fokus: Tesla\n") and "Tesla 103,00 $" in t and t.endswith("Ab jetzt: alle 30 Minuten ein Stand, wichtige Nachrichten und Kurssprünge sofort.")
    assert e.nachrichten[-1].chart.symbol == "TSLA" and knoepfe_von(e.nachrichten[-1]) == ["🔎 Tesla", "⭐ Fokus wählen"]
    sp = live_engine.schwerpunkt(b.cfg, b.zeit.date())
    assert sp["symbole"] == sp["wichtig"] == ["TSLA"] and sp["index"] == {} and sp["sprung_faktor"] == 0.6
    tipp(b, "fokus TSLA", -30)
    b.weiter(40)
    assert e.nachrichten[-1].titel == "⭐ Tesla ist schon im Fokus" and "☆ Fokus aus" in knoepfe_von(e.nachrichten[-1])

    tipp(b, "fokus NVDA")
    tipp(b, "fokus AAPL")
    texte = b.weiter(4)
    assert [t.split("\n")[0] for t in texte] == ["⭐ Neu im Fokus: Nvidia", "⭐ Neu im Fokus: Apple"]
    assert live_engine.schwerpunkt(b.cfg, b.zeit.date())["index"] == {"Chip-Index": "^SOX"}
    tipp(b, "fokus META")
    t, = b.weiter(4)
    assert t.endswith("Dafür ist Tesla raus: Mehr als 3 Aktien auf einmal wären zu viele Meldungen.") and e._fokus_heute(b.zeit) == ["NVDA", "AAPL", "META"]

    tipp(b, "fokus-aus AAPL")
    t, = b.weiter(4)
    assert t == "☆ Apple ist nicht mehr im Fokus\nWeiter im Fokus: Nvidia und Meta." and knoepfe_von(e.nachrichten[-1]) == ["⭐ Fokus wählen", "⭐ Doch wieder"]
    tipp(b, "fokus AAPL")
    assert b.weiter(4)[0].startswith("⭐ Neu im Fokus: Apple"), "gleich wieder dazu geht auch"
    for s in ("AAPL", "NVDA", "META"):
        tipp(b, f"fokus-aus {s}")
    assert b.weiter(4)[-1].endswith("Es kommen wieder die normalen Meldungen zu allen Aktien.")
    assert live_engine.schwerpunkt(b.cfg, b.zeit.date()) is None


def test_eigene_wahl_geht_vor_und_gilt_nur_heute(buehne, tmp_path):
    b = buehne()
    _fokus(b, symbole=["NVDA", "AAPL"], wichtig=["NVDA", "AAPL"], bis="2026-12-11")
    vorher = b.cfg["live"]["schwerpunkt"]
    b.weiter(4)
    tipp(b, "fokus-aus NVDA")
    b.weiter(4)
    assert b.engine._fokus_heute(b.zeit) == ["AAPL"] and b.cfg["live"]["schwerpunkt"]["boersenstart"] == vorher["boersenstart"]
    # Der nächste Lauf am selben Tag kennt die Wahl noch, am nächsten Tag gilt wieder config.yaml
    b.engine.speichern()
    cfg = {**b.cfg, "live": {**b.cfg["live"], "schwerpunkt": vorher}}
    e = live_engine.LiveEngine(cfg, senden=lambda t: None, log=lambda t: None)
    e._fokus_anwenden(um(18, 0))
    assert e._fokus_heute(um(18, 0)) == ["AAPL"]
    e._fokus_anwenden(um(6, 30, tag=10))
    assert e._fokus_heute(um(6, 30, tag=10)) == ["NVDA", "AAPL"] and cfg["live"]["schwerpunkt"] is vorher


@pytest.mark.parametrize("zeit, bis, wann", [(um(22, 5), "2026-12-10", "am Do 10.12."), (um(22, 5, tag=11), "2026-12-14", "am Mo 14.12."),
                                             (um(19, 5, tag=24), "2026-12-28", "am Mo 28.12.")])
def test_abends_gewaehlt_gilt_fuer_den_naechsten_handelstag(buehne, zeit, bis, wann):
    b = buehne(zeit)
    _fokus(b, bis=zeit.date().isoformat())
    tipp(b, "fokus TSLA")
    t, = b.weiter(4)
    assert t.startswith(f"⭐ Tesla ist {wann} im Fokus\n") and b.engine.zustand["fokus_wahl"] == {"bis": bis, "aktien": ["TSLA"]}, t
    tipp(b, "fokus-aus TSLA")
    b.weiter(4)
    assert b.engine.zustand["fokus_wahl"] == {"bis": bis, "aktien": []}


def test_abschalten_am_abend_verlaengert_nichts(buehne):
    """Nvidia und Apple galten nur heute. Wer um 22:05 Nvidia abwählt, will nicht, dass Apple morgen weiterläuft."""
    b = buehne(um(22, 5))
    _fokus(b, symbole=["NVDA", "AAPL"])
    tipp(b, "fokus-aus NVDA")
    b.weiter(4)
    assert b.engine.zustand["fokus_wahl"] == {"bis": "2026-12-09", "aktien": ["AAPL"]}


def test_quellen_der_fokus_aktie_werden_oefter_gefragt(buehne):
    from signal_system.eilnews import NewsTicker, quellen_aus_config
    b = buehne()
    b.engine.ticker = NewsTicker(quellen_aus_config(b.cfg), log=lambda t: None)
    takt = lambda name: next(q.takt for q in b.engine.ticker.quellen if q.name == name)  # noqa: E731
    normal = takt("Yahoo TSLA"), takt("Google TSLA de")
    b.engine._fokus_anwenden(b.zeit)
    # quellen_aus_config fragt nach dem echten Datum: Die Wahl muss auch dort gelten
    b.engine.zustand["fokus_wahl"] = {"bis": "2099-01-01", "aktien": ["TSLA"]}
    b.engine._fokus_anwenden(b.zeit)
    assert (takt("Yahoo TSLA"), takt("Google TSLA de")) == (20, 120) and takt("Yahoo AAPL") == normal[0]
    assert all(q.faellig <= time.monotonic() + q.takt for q in b.engine.ticker.quellen if "TSLA" in q.name)
    b.engine.zustand["fokus_wahl"]["aktien"] = []
    b.engine._fokus_anwenden(b.zeit)
    assert (takt("Yahoo TSLA"), takt("Google TSLA de")) == normal


# ---------------------------------------------------------------- „Bin drin“
def _signal(b: Buehne, richtung="LONG", ko=98.0, stop=99.0, ziel=101.0) -> PapierTrade:
    t = PapierTrade("x", "NVDA", "Nvidia", richtung, "US", "$", 100.0, b.zeit.isoformat(), 50, ko, stop, stop, ziel, 50, 0)
    b.engine.depot.trades.append(t)
    b.engine.zustand["einstiege"]["NVDA"] = b.zeit.isoformat()
    return t


def test_bin_drin_nach_dem_kaufsignal(buehne):
    b = buehne()
    e = b.engine
    _signal(b)
    b.weiter(4, NVDA=100.1)
    tipp(b, "drin NVDA LONG")
    t, = b.weiter(4)
    assert t.splitlines()[:3] == ["✅ Notiert: Nvidia Long", "Einstieg etwa 100,10 $ (Kurs beim Antippen) · gerechnet mit 48x Hebel",
                                  "🎯 Ziel 101,00 $ · 🛑 Stop 99,00 $ · 💥 Knock-out etwa 98,00 $"], t
    n = e.nachrichten[-1]
    assert knoepfe_von(n) == ["Hebel 30x", "Hebel 75x", "Hebel 100x"] and {x.name for x in n.chart.linien} == {"Einstieg", "Ziel", "Stop", "KO"}
    # Alle fünf Minuten ein Stand
    assert b.weiter(280, NVDA=100.5) == []
    stand, = b.weiter(20)
    assert stand.splitlines()[0] == "💼 Nvidia Long: ca. +18 % (+9 €) seit 17:01", stand   # 47,7 x 0,4 % minus Spread
    assert "Kurs 100,50 $ · Einstieg etwa 100,10 $ · 48x" in stand and "🎯 Ziel 101,00 $: noch 0,50 % · 💥 Knock-out etwa 98,00 $: noch 2,6 %" in stand
    assert knoepfe_von(e.nachrichten[-1]) == ["❌ Bin raus", "📊 Stand"] and not e.nachrichten[-1].eilig
    assert len(b.weiter(600, NVDA=100.6)) == 2
    # Noch einmal getippt: gleich der Stand
    tipp(b, "drin NVDA LONG")
    assert b.weiter(4)[0].startswith("💼 Nvidia Long")
    tipp(b, "stand")
    assert "✅ Bei euch: Nvidia Long seit 17:01, ca. +22 % (+11 €)" in b.weiter(4)[0].splitlines()
    tipp(b, "aktie NVDA")
    assert "✅ Bei euch: Nvidia Long" in b.weiter(4)[0] and knoepfe_von(e.nachrichten[-1]) == ["❌ Bin raus", "📊 Stand", "🔎 Details"]
    # Raus – und doch wieder drin, mit dem alten Einstieg
    tipp(b, "raus NVDA")
    t, = b.weiter(4)
    assert t.startswith("❌ Nvidia Long beendet\nSeit 17:01 ca. +22 %, das sind +11 € bei 50 € Einsatz.") and knoepfe_von(e.nachrichten[-1])[0] == "↩️ Noch drin"
    assert b.weiter(400) == []
    tipp(b, "doch NVDA")
    assert "Einstieg etwa 100,10 $" in b.weiter(4)[0]
    tipp(b, "raus NVDA")
    b.weiter(4)
    tipp(b, "raus NVDA", -25)
    assert b.weiter(28) == ["👌 Nvidia: Hier läuft gerade kein „Bin drin“"]


def test_eigener_kauf_ohne_signal_und_anderer_hebel(buehne):
    b = buehne()
    e = b.engine
    b.weiter(4, TSLA=100.0)
    tipp(b, "drin TSLA SHORT")
    t, = b.weiter(4)
    assert t.startswith("✅ Notiert: Tesla Short\nEinstieg etwa 100,00 $") and "gerechnet mit 125x Hebel" in t, t   # ruhige Testkurse: ATR 2,5 %
    assert "🎯 Ziel 99,60 $ · 🛑 Stop 100,40 $ · 💥 Knock-out etwa 100,80 $" in t
    assert knoepfe_von(e.nachrichten[-1]) == ["Hebel 75x", "Hebel 100x", "Hebel 150x"]
    tipp(b, "hebel TSLA 100")
    t, = b.weiter(4)
    assert t == "⚙️ Tesla Short: ab jetzt mit 100x Hebel\n🎯 Ziel 99,50 $ · 🛑 Stop 100,50 $ · 💥 Knock-out etwa 101,00 $"
    assert knoepfe_von(e.nachrichten[-1]) == ["Hebel 75x", "Hebel 150x", "❌ Bin raus"]
    dazu = lambda sekunden, kurs: [t for t in b.weiter(sekunden, TSLA=kurs) if "Tesla Short:" in t]  # noqa: E731  (ohne den Alarm zum Kurssprung)
    texte = dazu(60, 99.5)
    assert len(texte) == 1 and texte[0].startswith("🎯 Tesla Short: Ziel erreicht, ca. +4") and e.nachrichten[-1].eilig, texte
    texte = dazu(60, 100.52)
    assert len(texte) == 1 and texte[0].startswith("🛑 Tesla Short: Stop erreicht, ca. −5") and "Bis zum Knock-out sind es noch 0,4" in texte[0], texte
    texte = dazu(60, 100.8)
    assert len(texte) == 1 and texte[0].startswith("⚠️ Tesla Short: nur noch 0,2") and "Jetzt verkaufen rettet den Rest." in texte[0], texte
    texte = dazu(60, 101.1)
    assert [t.split("\n")[0] for t in texte] == ["💥 Tesla Short: Knock-out-Marke 101,00 $ erreicht"] and not e._drin(), texte


def test_nach_dem_verkaufssignal_passt_das_system_weiter_auf(buehne):
    """Ziel und Stop meldet beim Kaufsignal die Verkaufsmeldung. Wer trotzdem drinbleibt, wird weiter gewarnt, aber nicht doppelt."""
    b = buehne()
    b.weiter(120, NVDA=100.0)
    _signal(b)
    tipp(b, "drin NVDA LONG")
    b.weiter(4, NVDA=100.0)
    texte = b.weiter(40, NVDA=101.05)
    assert len(texte) == 1 and "VERKAUFEN" in texte[0] and b.engine.nachrichten[-1].knoepfe[0].name == "❌ Bin raus", texte
    assert not any(t.startswith("🎯 Nvidia Long: Ziel") for t in b.weiter(60, NVDA=101.1))
    texte = b.weiter(60, NVDA=98.9)
    assert any(t.startswith("🛑 Nvidia Long: Stop erreicht") for t in texte), texte


def test_zwei_positionen_in_einer_meldung(buehne):
    b = buehne()
    b.weiter(4, NVDA=100.0, META=100.0)
    tipp(b, "drin NVDA LONG")
    b.weiter(60)
    tipp(b, "drin META SHORT")
    b.weiter(4)
    texte = b.weiter(300, NVDA=100.1, META=99.95)
    assert len(texte) == 1 and texte[0].startswith("💼 Nvidia Long: ca.") and "\n\n💼 Meta Short: ca." in texte[0], texte
    n = b.engine.nachrichten[-1]
    assert knoepfe_von(n) == ["❌ Nvidia raus", "❌ Meta raus", "📊 Stand"] and [n.chart.symbol, n.weitere[0].symbol] == ["NVDA", "META"]


def test_bin_drin_vor_und_nach_der_boerse(buehne):
    b = buehne(um(14, 0))
    b.weiter(4, NVDA=100.0)
    tipp(b, "drin NVDA LONG")
    t, = b.weiter(4)
    assert "Ab 15:30 kommt alle 5 Minuten dein Stand" in t
    assert b.weiter(600) == []
    b2 = buehne(um(22, 5))
    b2.weiter(4, META=100.0)
    tipp(b2, "drin META LONG")
    t, = b2.weiter(4)
    assert t.startswith("🌙 Meta: Die US-Börse ist zu") and "META" not in b2.engine._drin()


def test_boersenschluss_und_naechster_tag(buehne):
    b = buehne(um(21, 40))
    b.weiter(4, NVDA=100.0)
    tipp(b, "drin NVDA LONG")
    b.weiter(4)
    texte = b.weiter(360)
    schluss = [t for t in texte if "⏰ Um 22:00 schließt die Börse." in t]
    assert len(schluss) == 1 and texte.index(schluss[0]) == 0, texte
    b.weiter(860)
    assert b.zeit > um(22, 0) and b.weiter(300) == []
    b.zeit = um(16, 0, tag=10)
    b.speicher.aktualisieren(0)
    assert not any("💼" in t for t in b.weiter(8)) and not b.engine._drin(), "gestern ist vorbei"


def test_position_uebersteht_den_wechsel_zum_naechsten_lauf(buehne):
    b = buehne()
    b.weiter(4, NVDA=100.0)
    tipp(b, "drin NVDA LONG")
    b.weiter(4)
    b.engine.speichern()
    e = live_engine.LiveEngine(b.cfg, senden=lambda t: None, log=lambda t: None)
    assert PapierTrade(**e._drin()["NVDA"]["trade"]).einstieg == 100.0 and e.zustand["knoepfe"]["ids"]


def test_hebel_zur_auswahl():
    assert [andere_hebel(h) for h in (30, 48, 62, 75, 100, 125, 150, 210)] == \
        [[50, 75, 100], [30, 75, 100], [50, 75, 100], [50, 100, 150], [50, 75, 150], [75, 100, 150], [50, 75, 100], [75, 100, 150]]


def test_ein_tipp_weckt_den_dauerlauf_sofort(buehne, monkeypatch):
    """Zwischen zwei Pulsen liegen 4 Sekunden. Wer tippt, wartet darauf nicht: weder in ntfy noch in der App."""
    import live
    from signal_system import eilnews, kurse, push

    b = buehne()
    e = b.engine
    monkeypatch.setenv("NTFY_THEMA", THEMA)
    b.cfg["benachrichtigung"]["app_adresse"] = "https://example.com/app/"
    for art in (Mitleser, AppKanal, eilnews.NewsTicker, kurse.Kursspeicher):  # aufbauen wie im echten Lauf, aber ohne Netz
        monkeypatch.setattr(art, "starten", lambda self, *a: None)
    live.live_dienste(b.cfg, e)
    b.zeit = um(17, 1).replace(year=2027)  # der echte Mitleser nimmt nur frische Tipps
    e.mitleser._uhr = lambda: b.zeit.timestamp()

    def dauer(tun=None, sekunden=5.0) -> float:
        if tun:
            threading.Timer(0.05, tun).start()
        t0 = time.monotonic()
        e.warten(sekunden)
        return time.monotonic() - t0

    frage = {"id": "n1", "tags": [], "content": push.b64(push.einpacken({"typ": "frage", "t": time.time(), "id": "h1", "name": "jetzt"}, e.app.s.kanal, "eingang"))}
    assert dauer(lambda: tipp(b, "stand")) < 2 and [t.name for t in e.mitleser.neue()] == ["stand"]
    assert dauer(sekunden=0.2) >= 0.2, "danach wird wieder normal gewartet"
    assert dauer(lambda: e.app._aufnehmen(frage)) < 2 and [f["name"] for f in e.app.fragen()] == ["jetzt"]
    assert dauer(lambda: e.mitleser.annehmen(b'{"event": "keepalive"}'), 0.3) >= 0.3, "ein Lebenszeichen weckt nicht"

    # Der Dauerlauf wartet genau so (und nicht mit time.sleep)
    pausen, zeit = [], [um(22, 18)]
    engine = SimpleNamespace(zustand={"begruesst": "x"}, tick=lambda: None, puls=lambda: None, speichern=lambda: None, senden=lambda t: None,
                             warten=lambda s: (pausen.append(s), zeit.__setitem__(0, zeit[0] + live.timedelta(seconds=s))))
    monkeypatch.setattr(live, "verarbeite", lambda e, warten_s=0: 0)
    monkeypatch.setattr(live, "empfaenger", lambda cfg: "x")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    assert live.dauerlauf({}, engine, 120, 60, uhr=lambda: zeit[0]) == 0 and len(pausen) == 30 and f"{zeit[0]:%H:%M}" == "22:20"


class EigeneApp:
    """Nachbau: stellt Fragen und merkt sich, was nur an ein einzelnes Handy geht. Was an alle geht, steht in b.texte."""
    abos, gerade_geoeffnet, gesendet = {"handy1": {}}, False, 0

    def __init__(self, b: Buehne):
        self.b, self.offen, self.staende, self.nur = b, [], [], []
        self.fuer_alle: list[dict] = []
        b.engine.app, b.engine._app_pool = self, self

    def submit(self, f, *a) -> Future:  # kein Versand im Hintergrund: alles sofort
        fertig = Future()
        fertig.set_result(f(*a))
        return fertig

    def fragen(self) -> list[dict]:
        offen, self.offen = self.offen, []
        return offen

    def stand(self, daten: dict) -> None:
        self.staende.append(daten)

    def nur_an(self, handy: str, n: Nachricht) -> bool:
        self.nur.append((handy, n))
        return True

    def antworten(self, frage: dict, n: Nachricht) -> bool:
        return self.nur_an(frage["von"], n)

    def verlauf(self, inhalte: list[dict], kennung: str) -> bool:
        self.fuer_alle += inhalte
        return True

    def __getattr__(self, name):
        return lambda *a, **k: True

    def frage(self, arg: str, von: str = "handy1", name: str = "tipp") -> list[str]:
        """In der App getippt. Rückgabe: was dazu an alle geht."""
        self.offen.append({"von": von, "name": name, "arg": arg, "offen": True})
        return self.b.weiter(1)

    def abholen(self) -> list[tuple[str, str]]:
        nur, self.nur = self.nur, []
        return [(handy, n.text) for handy, n in nur]


def test_tipps_aus_der_eigenen_app_wirken_wie_die_knoepfe(buehne):
    """Stern, „Bin Long“ und Hebel in der App: derselbe Weg wie in ntfy, dazu sofort ein frischer Stand für die App."""
    b = buehne()
    _fokus(b)
    app = EigeneApp(b)
    b.weiter(5, TSLA=100.0)
    assert app.staende[-1]["sp"] == ["NVDA"] and "dr" not in app.staende[-1]
    n = len(app.staende)
    assert app.frage("fokus TSLA")[0].startswith("⭐ Neu im Fokus: Tesla"), "der Fokus gilt für alle"
    assert app.staende[-1]["sp"] == ["NVDA", "TSLA"] and len(app.staende) == n + 1, "der Stand kommt sofort"
    app.frage("drin TSLA LONG")
    d, = app.staende[-1]["dr"]
    assert (d["s"], d["r"], d["e"], d["b"], d["an"]) == ("TSLA", "LONG", 100.0, 50, "handy1") and d["ko"] < d["st"] < 100 < d["z"]
    app.frage("hebel TSLA 100")
    assert app.staende[-1]["dr"][0]["h"] == 100 and b.engine.zustand["drin_app"]["handy1"]["TSLA"]["trade"]["hebel"] == 100
    app.frage("raus TSLA")
    app.frage("fokus-aus TSLA")
    assert "dr" not in app.staende[-1] and app.staende[-1]["sp"] == ["NVDA"]
    n = len(app.staende)
    for unsinn in ("rm -rf /", "fokus XXXX", "fokus nvda", "hebel NVDA 7", "stand", ""):
        app.frage(unsinn)
    assert len(app.staende) == n and not b.engine.zustand["drin_app"].get("handy1") and not b.engine.zustand.get("drin") and app.nur == []


def test_eigener_kauf_in_der_app_gehoert_nur_zu_diesem_handy(buehne):
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0, NVDA=100.0)
    assert app.frage("drin TSLA LONG") == [] and app.abholen() == [], "dass es geklappt hat, zeigt die App selbst"
    # Alle fünf Minuten ein Stand, aber nur auf diesem Handy
    assert b.weiter(310, TSLA=100.1) == []
    (handy, text), = app.abholen()
    assert handy == "handy1" and text.startswith("💼 Tesla Long: ca. +"), text
    # Freunde sehen davon nichts und können nichts beenden, was ihnen nicht gehört
    assert app.frage("raus TSLA", von="freund") == []
    assert app.abholen() == [("freund", "👌 Tesla: Hier läuft gerade kein „Bin drin“")] and "TSLA" in b.engine.zustand["drin_app"]["handy1"]
    app.frage("", name="jetzt")
    app.frage("", name="jetzt", von="freund")
    app.frage("TSLA", name="aktie")
    app.frage("TSLA", name="aktie", von="freund")
    meins, seins, details, seine_details = (text for _, text in app.abholen())
    assert "✅ Bei dir: Tesla Long seit 17:01" in meins and "✅ Bei dir: Tesla Long" in details
    assert "✅" not in seins and "✅" not in seine_details
    # Was jemand in ntfy antippt, gilt weiter für alle. Beenden kann es dann auch jeder in der App
    tipp(b, "drin NVDA SHORT")
    assert b.weiter(4)[0].startswith("✅ Notiert: Nvidia Short")
    assert [(d["s"], d.get("an")) for d in b.engine.stand_daten(b.zeit)["dr"]] == [("NVDA", None), ("TSLA", "handy1")]
    app.frage("", name="jetzt", von="freund")
    assert "✅ Bei euch: Nvidia Short" in app.abholen()[0][1]
    assert app.frage("raus NVDA", von="freund")[0].startswith("❌ Nvidia Short beendet") and not b.engine.zustand["drin"]
    # Mitteilungen aus- und wieder eingeschaltet: neue Kennung, der Kauf zieht mit
    app.frage("handy1", von="neu1", name="umzug")
    assert set(b.engine.zustand["drin_app"]) == {"neu1"}
    ko = b.engine.zustand["drin_app"]["neu1"]["TSLA"]["trade"]["ko"]
    app.abholen()
    assert not any("Tesla" in t for t in b.weiter(8, TSLA=ko * 1.0008))
    (handy, text), = app.abholen()
    assert handy == "neu1" and text.startswith("⚠️ Tesla Long: nur noch ") and "bis zum Knock-out" in text, text
    b.weiter(8, TSLA=ko * 0.999)
    assert app.abholen()[0][1].startswith("💥 Tesla Long: Knock-out-Marke")
    b.weiter(4)
    assert not b.engine.zustand["drin_app"]
    assert not any("Tesla Long" in z for z in b.protokoll), "das Protokoll auf GitHub ist öffentlich"


def test_kauf_in_der_app_wenn_die_boerse_zu_ist(buehne):
    b = buehne(um(22, 5))
    app = EigeneApp(b)
    b.weiter(4, META=100.0)
    assert app.frage("drin META LONG") == []
    (handy, text), = app.abholen()
    assert handy == "handy1" and text.startswith("🌙 Meta: Die US-Börse ist zu")


def test_eigener_kauf_uebersteht_den_wechsel_zum_naechsten_lauf(buehne):
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0)
    app.frage("drin TSLA SHORT")
    b.engine.speichern()
    e = live_engine.LiveEngine(b.cfg, senden=lambda t: None, log=lambda t: None)
    assert e.zustand["drin_app"]["handy1"]["TSLA"]["trade"]["richtung"] == "SHORT"
    e._eigene_positionen(um(16, 0, tag=10))
    assert not e.zustand["drin_app"], "gestern ist vorbei"


def test_grosser_chart_mit_allen_kerzenlaengen(buehne):
    """Zu einer Aktie bekommt die App 5 und 15 Minuten, 1 Stunde und 1 Tag auf einmal, 1 Minute erst auf Wunsch."""
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0)
    tage = pd.bdate_range(end="2026-12-08", periods=30, tz="America/New_York")
    b.speicher._lang = {1440: {"NVDA": pd.DataFrame({k: 95.0 for k in ("open", "high", "low", "close", "volume")}, index=tage)}}
    app.frage("NVDA", name="aktie")
    (_, n), = app.nur
    assert n.chart.minuten == 5 and [c.minuten for c in n.rahmen] == [15, 60, 1440] and {x.name for x in n.chart.linien} == {"Long ab", "Short ab"}
    assert all(c.name == "Nvidia" and not c.linien and float(c.kerzen["close"].iloc[-1]) == 100.0 for c in n.rahmen), "jede Länge endet beim Kurs von jetzt"
    assert len(n.rahmen[2].kerzen) == 31 and [d["m"] for d in n.fuer_app()["cc"]] == [15, 60, 1440]
    b.engine.feierabend(b.zeit)  # für alle Handys und jede Aktie, von der es Kerzen gibt
    assert app.staende[-1]["aus"] == 1 and all("aus" not in s for s in app.staende[:-1])
    nacht = next(d for d in app.fuer_alle if d["s"] == "NVDA")
    assert nacht["fr"] == "aktie" and "an" not in nacht and nacht["c"]["m"] == 5 and [c["m"] for c in nacht["cc"]] == [15, 60, 1440]
    assert len({d["s"] for d in app.fuer_alle}) == len(app.fuer_alle) and b.texte == []
    app.nur.clear()
    b.speicher._laden_lang = lambda symbole, *a: {"NVDA": kerzen(b.zeit)}
    app.frage("NVDA 1", name="kerzen")
    (_, n), = app.nur
    assert n.chart.minuten == 1 and n.chart.symbol == "NVDA" and n.fuer_app()["c"]["m"] == 1
    app.nur.clear()
    b.speicher._minuten.clear()
    b.speicher._laden_lang = lambda *a: {}
    app.frage("NVDA 1", name="kerzen")
    assert app.nur[0][1].chart is None, "keine Kerzen: Die App bekommt trotzdem eine Antwort"
    app.nur.clear()
    for unsinn in ("", "XXXX 1", "; rm"):
        app.frage(unsinn, name="kerzen")
    assert app.nur == []


def test_erklaerung_kommt_genau_einmal(buehne):
    b = buehne()
    e = b.engine
    e.zustand.pop("knoepfe_erklaert")
    e._knoepfe_erklaeren(b.zeit)
    assert not b.texte, "erst wenn die Verbindung wirklich steht"
    e.mitleser.verbunden = True
    e._knoepfe_erklaeren(b.zeit)
    e._knoepfe_erklaeren(b.zeit)
    assert len(b.texte) == 1 and knoepfe_von(e.nachrichten[-1]) == ["⭐ Fokus wählen", "📊 Stand", "📰 News"]


def test_alle_aktien_passen_auf_die_knoepfe():
    from signal_system.config import PROJEKT
    import yaml
    namen = [a["name"] for a in yaml.safe_load((PROJEKT / "config.yaml").read_text(encoding="utf-8"))["watchlist"]]
    assert max(map(len, namen)) <= 10 and len(AKTIEN) == 5
