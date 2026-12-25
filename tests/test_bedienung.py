"""Knöpfe unter den ntfy-Meldungen zum Nachsehen, dazu je Handy getrennt: Fokus, eigene Käufe und Scheine (künstliche Kurse, höchstens der
ntfy-Nachbau auf diesem Rechner)."""
from __future__ import annotations

import itertools
import json
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import date, timedelta, timezone
from types import SimpleNamespace

import pandas as pd
import pytest
import requests

from hilfen import FakeAntwort
from ntfy_nachbau import Nachbau, server
from signal_system import knoepfe, live_engine, notify, scheine, waechter
from signal_system.app_kanal import AppKanal
from signal_system.knoepfe import Knopf, Mitleser
from signal_system.nachricht import Nachricht
from signal_system.news import Meldung
from signal_system.papierdepot import PapierTrade
from signal_system.scheine import Schein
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
    knopf = erste["actions"][0]
    assert knopf["label"] == "📊 Stand"
    b.zeit = um(17, 2)
    assert requests.post(knopf["url"], data=knopf["body"].encode(), timeout=5).ok      # das macht die ntfy-App beim Antippen
    warte(lambda: e.mitleser._neu)
    monkeypatch.setattr(e.mitleser, "neue", lambda neue=e.mitleser.neue: [type(t)(t.name, t.aktie, t.zusatz, b.zeit.timestamp(), t.id) for t in neue()])
    e.puls(b.zeit)
    e.versand_abwarten()
    echt = [n for n in nachbau.nachrichten if n["topic"] == THEMA]
    assert len(echt) == 2 and echt[1]["title"].startswith("📍 Stand jetzt 17:02") and echt[1]["attachment"], echt[-1]
    assert [a["label"] for a in echt[1]["actions"]] == ["📰 News"]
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


# ---------------------------------------------------------------- Unter den ntfy-Meldungen: nur nachsehen
def test_jede_meldung_bekommt_passende_knoepfe(buehne):
    b = buehne()
    _fokus(b, symbole=["NVDA", "AAPL"], wichtig=["NVDA", "AAPL"])
    b.weiter(4)
    e = b.engine
    for art, symbol, soll in (("kauf", "TSLA", ["🔎 Details", "📊 Stand"]), ("news", "AAPL", ["🔎 Details", "📊 Stand"]), ("alarm", "NVDA", ["🔎 Details", "📊 Stand"]),
                              ("markt", "", ["📊 Stand", "📰 News"]), ("bericht", "", ["📊 Stand", "📰 News"]), ("alarm", "^GSPC", ["📊 Stand", "📰 News"]),
                              ("start", "NVDA", ["🔎 Nvidia", "🔎 Apple", "📊 Stand"])):
        e.senden("Text", art=art, symbol=symbol)
        n = e.nachrichten[-1]
        assert knoepfe_von(n) == soll, (art, symbol)
        for k in n.knoepfe:
            assert knoepfe.lesen(json.dumps({"id": "a", "time": 1, "event": "message", "message": k.befehl})).name in ("aktie", "stand", "news"), k
            assert len(k.name) <= 15
    e.mitleser = None
    e.senden("Text", art="markt")
    assert e.nachrichten[-1].knoepfe is None, "liest niemand mit, gibt es keine Knöpfe"


def test_alte_knoepfe_veraendern_nichts_mehr(buehne):
    """Auf den Handys stehen noch Meldungen mit „⭐ Fokus“ und „Bin drin“ darunter: Wer sie antippt, erfährt einmal, wo es das jetzt gibt."""
    b = buehne()
    b.weiter(4, TSLA=100.0)
    for befehl in ("fokus TSLA", "fokus-wahl", "drin TSLA LONG", "hebel TSLA 100", "raus TSLA", "fokus-aus TSLA"):
        tipp(b, befehl)
    t, = b.weiter(4)
    assert t.startswith("⭐ Fokus und „Bin drin“ gibt es jetzt nur noch in der eigenen App\n") and "für die anderen" in t
    n = b.engine.nachrichten[-1]
    assert n.leise and n.nur_ntfy and knoepfe_von(n) == ["📊 Stand", "📰 News"]
    assert live_engine.schwerpunkt(b.cfg, b.zeit.date()) is None and not b.engine.zustand.get("drin_app")
    b.zeit += timedelta(minutes=20)
    b.speicher.aktualisieren(0)
    tipp(b, "drin TSLA SHORT")
    assert b.weiter(4) == [], "eine Stunde lang nicht noch einmal"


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
    assert n.chart.symbol == "AAPL" and n.art == "antwort" and n.nur_ntfy and n.leise and not n.eilig, "gefragt hat nur einer: kein Klingeln bei allen"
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
    tipp(b, "drin AAPL LONG", 3600)
    assert b.weiter(4) == [], "auf Tipps von vor einer Stunde wartet niemand mehr"


def test_antworten_auf_knoepfe_gehen_nicht_an_die_eigene_app(buehne):
    b, an_app = buehne(), []
    b.engine._senden = None
    b.engine.app = type("App", (), {"senden": lambda self, n: an_app.append(n.text), "fragen": lambda self: [], "abos": {}, "gerade_geoeffnet": False,
                                    "gebraucht": lambda self: False, "fokus": lambda self: {}, "kennt": lambda self, handy: True})()
    tipp(b, "stand")
    b.weiter(4)
    b.engine.senden("Kaufsignal", art="kauf", symbol="NVDA")
    b.engine.versand_abwarten()
    assert an_app == ["Kaufsignal"]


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
    """Nachbau: stellt Fragen, kennt den Fokus jedes Handys und merkt sich, was nur an ein einzelnes geht. Was an alle geht, steht in b.texte."""
    gerade_geoeffnet, gesendet = False, 0

    def __init__(self, b: Buehne):
        self.b, self.offen, self.staende, self.nur, self.unbekannt = b, [], [], [], set()
        self.abos, self.wahl, self.stufe = {"handy1": {}, "freund": {}}, {}, {}
        self.fuer_alle: list[dict] = []
        b.engine.app, b.engine._app_pool, b.engine._schein_pool = self, self, self

    def submit(self, f, *a) -> Future:  # kein Versand im Hintergrund: alles sofort
        fertig = Future()
        fertig.set_result(f(*a))
        return fertig

    def fragen(self) -> list[dict]:
        offen, self.offen = self.offen, []
        return offen

    def fokus(self) -> dict[str, dict]:
        return self.wahl

    def waechter(self, handy: str) -> str:
        return self.stufe.get(handy, "normal")

    def kennt(self, handy: str) -> bool:
        return handy not in self.unbekannt

    def stand(self, daten: dict) -> None:
        self.staende.append(daten)

    def nur_an(self, handy: str, n: Nachricht, immer: bool = False) -> bool:
        self.nur.append((handy, n, immer))
        return True

    def antworten(self, frage: dict, n: Nachricht) -> bool:
        return self.nur_an(frage["von"], n)

    def verlauf(self, inhalte: list[dict], kennung: str) -> bool:
        self.fuer_alle += inhalte
        return True

    def __getattr__(self, name):
        return lambda *a, **k: True

    def frage(self, arg: str, von: str = "handy1", name: str = "kauf", t: float = 0.0, **d) -> list[str]:
        """In der App getippt (t: wann, Uhr des Handys). Rückgabe: was dazu an alle geht."""
        self.offen.append({"von": von, "name": name, "arg": arg, "offen": True, **({"d": d} if d else {}), **({"t": t} if t else {})})
        return self.b.weiter(1)

    def stern(self, *dazu: str, von: str = "handy1", weg: dict | None = None) -> None:
        self.wahl = {**self.wahl, von: {"dazu": list(dazu), "weg": weg or {}}}

    def abholen(self) -> list[tuple[str, str]]:
        nur, self.nur = self.nur, []
        return [(handy, n.text) for handy, n, _ in nur]


# ---------------------------------------------------------------- Fokus: jeder für sich
def test_eigener_fokus_gilt_nur_auf_dem_eigenen_handy(buehne):
    """„Wenn sie etwas in den Fokus setzen, dass es nicht automatisch bei mir auch in den Fokus geht.“"""
    b = buehne()
    app = EigeneApp(b)
    b.weiter(8, TSLA=103.0, NVDA=100.0)
    app.stern("TSLA", von="freund")
    assert b.weiter(4) == [], "an alle geht dazu nichts"
    (handy, n, immer), = app.nur
    assert handy == "freund" and n.text.startswith("⭐ Neu im Fokus: Tesla\n") and "Tesla 103,00 $" in n.text and not immer
    assert n.text.endswith("Ab jetzt: alle 30 Minuten ein Stand, wichtige Nachrichten und Kurssprünge sofort.")
    assert n.leise and n.chart.symbol == "TSLA", "wer gerade tippt, schaut schon hin: nur in der Liste, ohne Klingeln"
    assert "sp" not in b.engine.stand_daten(b.zeit), "die Startseite der anderen weiß davon nichts"
    app.nur.clear()
    # Der nächste Zwischenstand kommt nur dort, das Marktupdate mit den eigenen Aktien auch
    b.zeit = um(17, 29, 50)
    b.speicher.aktualisieren(0)
    assert not [t for t in b.weiter(20) if "Zwischenstand" in t]
    assert [(h, t.split("\n")[0]) for h, t in app.abholen()] == [("freund", "📊 Zwischenstand 17:30 – Tesla")]
    app.frage("", name="jetzt")
    app.frage("", name="jetzt", von="freund")
    meins, seins = (t for _, t in app.abholen())
    assert "Dein Fokus" not in meins and "Dein Fokus" in seins and "Tesla" in seins
    assert "genügt für ein Kaufsignal" not in seins, "Kaufsignale kommen für alle nach denselben Regeln"
    # Stern wieder aus: Es ist alles wie vorher
    app.stern(von="freund")
    b.weiter(4)
    assert not b.engine._auswahl and not b.engine.zustand["handys"]
    assert not any("Tesla" in z for z in b.protokoll if "Nachricht nur an ein Handy" in z)


def test_gemeinsamer_fokus_und_wer_ihn_aendert(buehne):
    """Steht in config.yaml ein Fokus für alle, kann ihn jeder für sich abwählen oder ergänzen."""
    b = buehne(um(15, 18))
    _fokus(b, bis="2026-12-11")
    app = EigeneApp(b)
    app.abos["dritter"] = {}
    app.stern("TSLA")                                        # Nvidia und Tesla
    app.stern(von="freund", weg={"NVDA": "2026-12-11"})      # gar keine
    app.stern(von="dritter", weg={"NVDA": "2026-12-08"})     # galt für einen früheren Fokus: Der neue zählt wieder
    b.weiter(8, NVDA=100.0, TSLA=100.0)
    assert {h: sp and sp["symbole"] for h, sp in b.engine._auswahl.items()} == {"handy1": ["NVDA", "TSLA"], "freund": None}
    app.nur.clear()
    b.zeit = um(15, 20)
    texte = [n for n in b.engine.nachrichten if n.art == "start"]
    b.weiter(8)
    alle, = [n for n in b.engine.nachrichten if n.art == "start" and n not in texte]
    assert alle.text.startswith("⏰ Gleich US-Start (15:30) – Nvidia vorbörslich:") and set(alle.ohne) == {"handy1", "freund"}
    assert [(h, t.split("\n")[0]) for h, t in app.abholen()] == [("handy1", "⏰ Gleich US-Start (15:30) – Nvidia und Tesla vorbörslich:")]


def test_drei_eigene_aktien_und_passender_index(buehne):
    b = buehne()
    app = EigeneApp(b)
    app.stern("TSLA", "META")
    app.stern("NVDA", "XXXX", von="freund")
    b.weiter(4)
    sp = b.engine._auswahl
    assert sp["handy1"]["index"] == {} and sp["freund"]["index"] == {"Chip-Index": "^SOX"} and sp["freund"]["symbole"] == ["NVDA"]
    assert sp["handy1"]["boersenstart"]["takt_minuten"] and sp["handy1"]["sprung_faktor"] == 0.6 and sp["handy1"]["name"] == "Dein Fokus"


def test_marktupdate_jeder_bekommt_sein_eigenes(buehne):
    b = buehne(um(17, 59, 50))
    b.cfg["live"]["marktupdate_stunden"] = [18]
    app = EigeneApp(b)
    app.stern("TSLA", von="freund")
    b.weiter(4, TSLA=102.0, NVDA=100.0)
    app.nur.clear()
    b.weiter(20)
    alle, = [n for n in b.engine.nachrichten if n.text.startswith("📈 Marktupdate")]
    assert alle.ohne == ("freund",) and "Dein Fokus" not in alle.text
    (handy, n, _), = app.nur
    assert handy == "freund" and n.text.startswith("📈 Marktupdate 18:00") and "⭐ Dein Fokus:" in n.text and n.liste, n.text


def test_kurssprung_im_eigenen_fokus_kommt_frueher_und_nicht_doppelt(buehne):
    b = buehne()
    app = EigeneApp(b)
    app.stern("NVDA", von="freund")
    b.engine._atr = lambda sym, jetzt: 0.05        # schwankt 5 % am Tag: üblich ist eine Meldung ab 1,75 %, im Fokus ab 1,05 %
    b.weiter(240, NVDA=100.0)
    app.nur.clear()
    assert b.weiter(80, NVDA=98.7) + b.weiter(24) == [], "−1,3 % reicht für alle anderen nicht"
    (handy, n, _), = app.nur
    assert handy == "freund" and n.text.startswith("⚡ Nvidia −1,") and "Noch keine passende Nachricht gefunden." in n.text and n.art == "alarm"
    assert not b.engine._grund_offen and "NVDA|runter" not in b.engine.zustand["sprung"], "für die anderen ist noch nichts gemeldet"
    app.nur.clear()
    t, = b.weiter(60, NVDA=98.0) + b.weiter(20)
    assert t.startswith("⚡ Nvidia −") and b.engine.nachrichten[-1].ohne == ("freund",) and app.nur == [], "der Freund weiß es schon"
    # Ein Absturz geht noch einmal an alle
    b.engine.zustand["sprung"].clear()
    t, = b.weiter(20, NVDA=92.0) + b.weiter(16)
    assert t.startswith("⚡ Nvidia −") and b.engine.nachrichten[-1].ohne == (), "so weit unten ist es neu"


def test_abgewaehlte_aktie_springt_erst_ab_der_ueblichen_groesse(buehne):
    b = buehne()
    _fokus(b)
    app = EigeneApp(b)
    app.stern(von="freund", weg={"NVDA": "2026-12-09"})
    b.engine._atr = lambda sym, jetzt: 0.05
    b.weiter(240, NVDA=100.0)
    t, = b.weiter(80, NVDA=98.7) + b.weiter(24)
    assert t.startswith("⚡ Nvidia −1,") and b.engine.nachrichten[-1].ohne == ("freund",)


def test_nachricht_zur_aktie_im_eigenen_fokus_kommt_sofort(buehne):
    b = buehne()
    app = EigeneApp(b)
    app.stern("NVDA")
    b.weiter(240, NVDA=100.0, AAPL=100.0)
    app.nur.clear()
    b.meldung("Nvidia halts H200 production for China")
    b.meldung("Apple halts Vision Pro production", link="https://example.com/b")
    assert b.weiter(20) == [], "für alle erst, wenn der Kurs reagiert"
    (handy, n, _), = app.nur
    assert handy == "handy1" and "halts H200 production" in n.text and n.eilig and n.link
    app.nur.clear()
    b.meldung("Nvidia halts production of H200 chips for China", quelle="CNBC", link="https://example.com/c")
    assert b.weiter(20) == [] and app.nur == [], "dieselbe Geschichte nicht noch einmal"
    b.weiter(40, NVDA=98.5)
    nachricht, sprung = b.engine.nachrichten[-2:]
    assert nachricht.art == "news" and "seit der Meldung −0," in nachricht.text and nachricht.ohne == ("handy1",), "die anderen bekommen sie mit der Reaktion"
    assert [h for h, t in app.abholen() if t.startswith("⚡ Nvidia −")] == ["handy1"], "wer sie schon kannte, erfährt den Kurssprung"
    assert sprung.text.startswith("⚡ Nvidia −1,") and sprung.ohne == ("handy1",)


def test_quellen_der_eigenen_fokus_aktien_werden_oefter_gefragt(buehne):
    from signal_system.eilnews import NewsTicker, quellen_aus_config
    b = buehne()
    b.engine.ticker = NewsTicker(quellen_aus_config(b.cfg), log=lambda t: None)
    app = EigeneApp(b)
    takt = lambda name: next(q.takt for q in b.engine.ticker.quellen if q.name == name)  # noqa: E731
    normal = takt("Yahoo TSLA"), takt("Google TSLA de")
    app.stern("TSLA", von="freund")
    b.engine._fokus_anwenden(b.zeit)
    assert (takt("Yahoo TSLA"), takt("Google TSLA de")) == (20, 120) and takt("Yahoo AAPL") == normal[0]
    assert all(q.faellig <= time.monotonic() + q.takt for q in b.engine.ticker.quellen if "TSLA" in q.name)
    app.stern(*AKTIEN)
    b.engine._fokus_anwenden(b.zeit)
    assert takt("Yahoo TSLA") == takt("Yahoo AAPL") == 25 < normal[0], "bei vielen Wünschen jede etwas seltener"
    app.wahl = {}
    b.engine._fokus_anwenden(b.zeit)
    assert (takt("Yahoo TSLA"), takt("Google TSLA de")) == normal


def test_neuer_tag_neuer_merkzettel_und_naechster_lauf(buehne):
    b = buehne(um(21, 0))
    app = EigeneApp(b)
    app.stern("TSLA")
    b.weiter(4, TSLA=100.0)
    b.engine.zustand["handys"]["handy1"]["titel_genannt"] = ["Tesla …"]
    b.engine.speichern()
    e = live_engine.LiveEngine(b.cfg, senden=lambda t: None, log=lambda t: None)
    assert e.zustand["handys"]["handy1"]["fokus_aktien"]["aktien"] == ["TSLA"], "der nächste Lauf fängt nicht von vorn an"
    e._neuer_tag(um(6, 30, tag=10))
    assert e.zustand["handys"]["handy1"]["titel_genannt"] == []


# ---------------------------------------------------------------- Eigene Käufe
def _signal(b: Buehne, richtung="LONG", ko=98.0, stop=99.0, ziel=101.0) -> PapierTrade:
    t = PapierTrade("x", "NVDA", "Nvidia", richtung, "US", "$", 100.0, b.zeit.isoformat(), 50, ko, stop, stop, ziel, 50, 0)
    b.engine.depot.trades.append(t)
    b.engine.zustand["einstiege"]["NVDA"] = b.zeit.isoformat()
    return t


def test_kauf_mit_eigenen_zahlen(buehne):
    """Knock-out, Kurs beim Kauf, Hebel und Einsatz kommen vom Schein, nicht aus einer Schätzung."""
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0)
    assert app.frage("TSLA LONG", e=99.8, ko=98.0, b=97.5, h=43.4, g=120) == [] and app.nur == [], "dass es geklappt hat, zeigt die App selbst"
    d, = app.staende[-1]["dr"]
    assert {k: d[k] for k in ("s", "r", "e", "ko", "h", "b", "an")} == {"s": "TSLA", "r": "LONG", "e": 99.8, "ko": 98.0, "h": 43.4, "b": 120, "an": "handy1"}
    assert d["z"] == pytest.approx(99.8 * (1 + 0.5 / 43.4), abs=1e-3) and d["st"] == pytest.approx(99.8 - 0.9), "Ziel bei +50 %, Stop auf halbem Weg zum Knock-out"
    assert d["p"] == pytest.approx(43.4 * (100 / 99.8 - 1), abs=0.03) and d["u"] == pytest.approx(120 * d["p"], abs=0.1)
    assert b.weiter(290, TSLA=100.2) == []
    b.weiter(16)
    (handy, n, immer), = app.nur
    assert handy == "handy1" and immer and n.text.splitlines()[:2] == [n.text.splitlines()[0], "Kurs 100,20 $ · Einstieg 99,80 $ · 43x"], n.text
    assert n.text.startswith("💼 Tesla Long: ca. +") and "💥 Knock-out etwa 98,00 $: noch 2,2 %" in n.text and n.chart.symbol == "TSLA"
    # Geändert: Zeit vom Kauf bleibt, der Rest ist neu
    seit = b.engine.zustand["drin_app"]["handy1"]["TSLA"]["trade"]["zeit"]
    app.frage("TSLA LONG", e=99.8, ko=99.0, h=100)
    t = b.engine.zustand["drin_app"]["handy1"]["TSLA"]["trade"]
    assert (t["zeit"], t["ko"], t["hebel"], t["einsatz"]) == (seit, 99.0, 100, 120), "ohne neuen Einsatz gilt der alte"
    app.frage("raus TSLA", name="tipp")
    assert "dr" not in app.staende[-1] and not b.engine.zustand["drin_app"].get("handy1")


@pytest.mark.parametrize("richtung, d, hebel", [("LONG", {"ko": 98.0}, 50.0), ("SHORT", {"ko": 102.0, "b": 102.5}, 40.0), ("SHORT", {"ko": 101.0, "b": 100.5}, 100.0),
                                                ("LONG", {"b": 96.0}, 25.0), ("LONG", {"ko": 98.0, "h": 30}, 30.0)])
def test_fehlender_hebel_wird_ausgerechnet(buehne, richtung, d, hebel):
    """Hebel = Kurs geteilt durch den Abstand zum Basispreis. Ein Basispreis auf der falschen Seite vom Knock-out zählt nicht."""
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0)
    app.frage(f"TSLA {richtung}", e=100.0, **d)
    assert app.staende[-1]["dr"][0]["h"] == hebel and app.nur == []


@pytest.mark.parametrize("richtung, d, antwort", [
    ("LONG", {"ko": 1.23}, "🤔 Das passt nicht zu Tesla\nDie Aktie steht gerade bei 100,00 $."), ("LONG", {"e": 2.5, "ko": 98.0}, "🤔 Das passt nicht zu Tesla"),
    ("LONG", {"ko": 98.0, "h": 5000}, "🤔 Da stimmt eine Zahl nicht"), ("LONG", {"ko": 98.0, "g": 0.5}, "🤔 Da stimmt eine Zahl nicht"),
    ("LONG", {"ko": 102.0}, "↔️ Der Knock-out liegt auf der falschen Seite"), ("SHORT", {"ko": 98.0}, "↔️ Der Knock-out liegt auf der falschen Seite"),
    ("LONG", {"e": 104.0, "ko": 101.0}, "💥 Tesla steht bei 100,00 $, also schon unter diesem Knock-out (101,00 $)"),
    ("SHORT", {"e": 97.0, "ko": 99.0}, "💥 Tesla steht bei 100,00 $, also schon über diesem Knock-out (99,00 $)")])
def test_was_nicht_stimmen_kann_wird_nicht_eingetragen(buehne, richtung, d, antwort):
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0)
    app.frage(f"TSLA {richtung}", **d)
    (handy, text), = app.abholen()
    assert handy == "handy1" and text.startswith(antwort), text
    assert not b.engine.zustand["drin_app"].get("handy1")


def test_ohne_kurs_und_mit_eigenem_kurs(buehne):
    b = buehne()
    app = EigeneApp(b)
    b.engine._tagesbewegung = lambda sym, jetzt: None
    app.frage("TSLA LONG")
    assert app.abholen() == [("handy1", "🤷 Zu Tesla habe ich gerade keinen Kurs\nVersuche es in ein, zwei Minuten noch einmal.")]
    app.frage("TSLA LONG", e=100.0, ko=98.0)
    assert app.nur == [] and b.engine.zustand["drin_app"]["handy1"]["TSLA"]["trade"]["ko"] == 98.0


def test_bin_drin_nach_dem_kaufsignal(buehne):
    """Ein Tipp unter dem Kaufsignal genügt: Dann gelten dessen Ziel, Stop und Knock-out."""
    b = buehne()
    app = EigeneApp(b)
    t = _signal(b)
    b.weiter(4, NVDA=100.1)
    app.frage("NVDA LONG", g=75)
    d, = app.staende[-1]["dr"]
    assert (d["e"], d["ko"], d["st"], d["z"], d["b"]) == (100.1, 98.0, 99.0, 101.0, 75) and d["h"] == pytest.approx(47.67)
    app.frage("NVDA LONG")
    assert app.staende[-1]["dr"][0]["b"] == 75 and app.nur == [], "noch einmal getippt ändert nichts"
    # Wird der Stop vom Kaufsignal nachgezogen, gilt das auch hier
    t.stop = 99.9
    b.weiter(310, NVDA=100.5)
    assert "🎯 Ziel 101,00 $: noch 0,5" in app.nur[-1][1].text and app.staende and not b.engine.zustand["drin_app"]["handy1"]["NVDA"]["gemeldet"]
    # Mit den Zahlen vom eigenen Schein bleiben Ziel und Stop vom Signal, solange der Stop vor dem Knock-out liegt
    app.frage("NVDA LONG", e=100.1, ko=97.0)
    d, = app.staende[-1]["dr"]
    assert (d["ko"], d["st"], d["z"]) == (97.0, 99.9, 101.0)
    app.frage("NVDA LONG", e=100.4, ko=99.95)
    d, = app.staende[-1]["dr"]
    assert d["ko"] == 99.95 and d["st"] > 99.95, "der Schein ist vor dem Stop schon weg: eigener Stop"


def test_nach_dem_verkaufssignal_passt_das_system_weiter_auf(buehne):
    """Ziel und Stop meldet beim Kaufsignal die Verkaufsmeldung. Wer trotzdem drinbleibt, wird weiter gewarnt, aber nicht doppelt."""
    b = buehne()
    app = EigeneApp(b)
    b.weiter(120, NVDA=100.0)
    _signal(b)
    app.frage("NVDA LONG")
    texte = b.weiter(40, NVDA=101.05)
    assert len(texte) == 1 and "VERKAUFEN" in texte[0], texte
    b.weiter(60, NVDA=101.1)
    assert not any("Ziel erreicht" in t for _, t in app.abholen())
    b.weiter(60, NVDA=98.9)
    assert any(t.startswith("🛑 Nvidia Long: Stop erreicht") for _, t in app.abholen())


def test_an_heiligabend_steht_bei_jetzt_verkaufen_dass_trade_republic_zu_hat(buehne):
    b = buehne(um(17, 1, tag=24))
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0)
    app.frage("TSLA SHORT", e=100.0, ko=101.0, h=100)
    b.weiter(60, TSLA=100.8)
    warnung = next(n.text for _, n, _ in app.nur if "bis zum Knock-out" in n.text and n.text.startswith("⚠️"))
    assert "Jetzt verkaufen rettet den Rest.\n⚠️ Heiligabend: Die deutschen Börsen haben zu. In Trade Republic kannst du heute" in warnung, warnung
    b.weiter(60, TSLA=101.1)
    assert "Heiligabend" not in next(n.text for _, n, _ in app.nur if n.text.startswith("💥")), "da ist nichts mehr zu verkaufen"


def test_warnungen_bis_zum_knockout(buehne):
    b = buehne()
    app = EigeneApp(b)
    app.stufe["handy1"] = "aus"  # sonst klingelt auf dem Weg vom Ziel zum Stop auch noch der Gewinn-Wächter
    b.weiter(4, TSLA=100.0)
    app.frage("TSLA SHORT", e=100.0, ko=101.0, h=100)

    def dazu(sekunden, kurs):
        b.weiter(sekunden, TSLA=kurs)
        return [(t, immer) for _, n, immer in app.nur if "Tesla Short:" in (t := n.text) and not t.startswith("💼")], app.nur.clear()
    (texte, _), = [dazu(60, 99.5)]
    assert len(texte) == 1 and texte[0][0].startswith("🎯 Tesla Short: Ziel erreicht, ca. +4") and texte[0][1], texte
    (texte, _), = [dazu(60, 100.52)]
    assert len(texte) == 1 and texte[0][0].startswith("🛑 Tesla Short: Stop erreicht, ca. −5") and "Bis zum Knock-out sind es noch 0,4" in texte[0][0], texte
    (texte, _), = [dazu(60, 100.8)]
    assert len(texte) == 1 and texte[0][0].startswith("⚠️ Tesla Short: nur noch 0,2") and "Jetzt verkaufen rettet den Rest." in texte[0][0], texte
    (texte, _), = [dazu(60, 101.1)]
    assert [t.split("\n")[0] for t, _ in texte] == ["💥 Tesla Short: Knock-out-Marke 101,00 $ erreicht"] and not b.engine.zustand["drin_app"], texte


# ---------------------------------------------------------------- Gewinn-Wächter
def _gedachter_kauf(richtung="LONG", hebel=100.0) -> tuple[PapierTrade, dict, list]:
    """(Kauf bei 100 $, sein Merkzettel, was der Schein bei einem Kurs bringt) ohne Spread und Haltekosten."""
    t = PapierTrade("x", "NVDA", "Nvidia", richtung, "US", "$", 100.0, um(17, 0).isoformat(), hebel, 99.0, 99.5, 99.5, 100.5, 50, 0)
    return t, {"trade": {"einstieg": 100.0}, **waechter.anfang(t, 100.0, um(17, 0))}, lambda k: max(-1.0, hebel * t.vz * (k / 100 - 1))


def _verlauf(d, t, gewinn, *kurse, stufe="normal") -> list[float]:
    """Jeden Kurs zweimal ansehen, wie im echten Lauf. Rückgabe: bei welchen Kursen er geklingelt hat."""
    return [k for k in kurse for _ in range(2) if waechter.nachsehen(d, t, k, stufe, um(17, 0), gewinn) is not None]


@pytest.mark.parametrize("stufe, still, klingelt", [("frueh", (100.24, 100.1), (100.4, 100.31, 100.3)), ("normal", (100.39, 100.1), (100.6, 100.41, 100.4)),
                                                    ("spaet", (100.49, 100.1), (100.6, 100.31, 100.3)), ("aus", (101.5, 100.1), None)])
@pytest.mark.parametrize("richtung", ["LONG", "SHORT"])
def test_waechter_klingelt_wenn_genug_vom_gewinn_weg_ist(stufe, still, klingelt, richtung):
    """Bei 100x heißt ein Cent ein Prozent. Zu kleine Gewinne lassen ihn kalt, danach zählt der Anteil am Höchststand."""
    seite = (lambda k: k) if richtung == "LONG" else (lambda k: round(200 - k, 4))
    t, d, gewinn = _gedachter_kauf(richtung)
    assert _verlauf(d, t, gewinn, *map(seite, still), stufe=stufe) == [] and waechter.lage(d, t, gewinn)[1] is None
    if klingelt is None:
        return
    (hoch, fast, grenze), an = map(seite, klingelt), seite(klingelt[2] - 0.001)
    assert _verlauf(d, t, gewinn, hoch, fast, stufe=stufe) == [], "noch nicht genug weg"
    assert waechter.lage(d, t, gewinn) == (pytest.approx(gewinn(hoch)), pytest.approx(grenze))
    assert _verlauf(d, t, gewinn, an, an, seite(99.9), stufe=stufe) == [an], "einmal je Höchststand"


def test_waechter_klingelt_erst_nach_einem_deutlich_hoeheren_stand_wieder():
    t, d, gewinn = _gedachter_kauf()
    assert _verlauf(d, t, gewinn, 100.6, 100.3, 100.6, 100.3, 100.79, 100.2) == [100.3], "60 %, dann 79 %: kaum höher"
    assert _verlauf(d, t, gewinn, 100.85, 100.6, 100.5) == [100.5] and d["geklingelt"] == [100.85, 1 / 3], "85 %: Er passt wieder auf"
    assert "Höchststand war ca. +85 % (+42 €)" in waechter.text(t, 100.5, 0.85, gewinn)


def test_waechter_faellt_nicht_auf_einen_ausreisser_herein():
    t, d, gewinn = _gedachter_kauf()
    zeit = um(17, 0)
    for i, k in enumerate((100.2, 100.9, 100.2, 100.5, 100.5, 100.1, 100.5, 100.5, 100.3, 100.3)):
        klingelt = waechter.nachsehen(d, t, k, "normal", zeit + timedelta(seconds=4 * i), gewinn)
        assert (klingelt is not None) == (i == 9), f"{i}: {k}"
    assert d["hoch"] == 100.5, "der eine hohe Kurs zählt nicht als Höchststand"
    # Wo es wenige Kurse gibt, liegen die beiden weiter auseinander: Derselbe falsche Kurs bestätigt sich nicht selbst
    t, d, gewinn = _gedachter_kauf()
    for sekunden, k, erwartet in ((40, 100.6, 100.0), (80, 100.6, 100.6), (84, 100.1, 100.6), (88, 100.1, 100.6)):
        assert waechter.nachsehen(d, t, k, "normal", zeit + timedelta(seconds=sekunden), gewinn, takt=30) is None and d["hoch"] == erwartet
    assert waechter.nachsehen(d, t, 100.1, "normal", zeit + timedelta(seconds=120), gewinn, takt=30) is None, "der erste tiefe Kurs"
    assert waechter.nachsehen(d, t, 100.1, "normal", zeit + timedelta(seconds=151), gewinn, takt=30) == pytest.approx(0.6)


def test_waechter_umstellen_klingelt_nicht_und_macht_nicht_blind():
    """Wer die Stufen nur durchprobiert, bekommt keine Meldung, und auf der alten Stufe passt er weiter auf."""
    t, d, gewinn = _gedachter_kauf()
    assert _verlauf(d, t, gewinn, 100.6, 100.43) == []
    assert _verlauf(d, t, gewinn, 100.43, 100.42, stufe="frueh") == [], "auf „früh“ wäre er längst dran gewesen, das sieht man in der App"
    assert _verlauf(d, t, gewinn, 100.42, stufe="aus") == [] and waechter.lage(d, t, gewinn)[1] is None
    assert _verlauf(d, t, gewinn, 100.42, 100.39) == [100.39]
    assert _verlauf(d, t, gewinn, 100.39, 100.31, 100.3, stufe="spaet") == [100.3] and _verlauf(d, t, gewinn, 100.3, 100.2) == []


def test_waechter_im_laufenden_betrieb(buehne):
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0)
    app.frage("TSLA LONG", e=100.0, ko=99.0, h=100, g=50)
    b.weiter(40, TSLA=100.63)
    assert [t.split(",")[0] for _, t in app.abholen()] == ["🎯 Tesla Long: Ziel erreicht"]
    b.weiter(300, TSLA=100.63)
    (_, stand), = app.abholen()
    assert stand.startswith("💼 Tesla Long: ca. +6") and "\n🔔 Höchststand +61 %. Der Wächter klingelt bei 100,42 $." in stand, stand
    app.staende.clear()
    b.weiter(60, TSLA=100.38)
    (handy, n, immer), = app.nur
    assert handy == "handy1" and immer and n.art == "alarm" and n.chart.symbol == "TSLA" and n.text.startswith("🔔 Tesla Long: Der Kurs dreht, noch ca. +3"), n.text
    assert "\nDein Höchststand war ca. +6" in n.text and "(+31 €)" in n.text and "Jetzt verkaufen sichert den Rest." in n.text
    app.nur.clear()
    b.weiter(8)
    d, = b.engine.stand_daten(b.zeit)["dr"]
    assert d["mx"] == pytest.approx(100.63, abs=0.02) and d["gk"] == [d["mx"], 0.3333], "die App zeigt, wann er wieder aufpasst"
    # Der Kauf übersteht die Übergabe an den nächsten Lauf samt Merkzettel
    e = live_engine.LiveEngine(b.cfg, senden=lambda t: None, log=lambda t: None)
    assert e.zustand["drin_app"]["handy1"]["TSLA"]["geklingelt"][0] == pytest.approx(100.63, abs=0.02)
    b.weiter(240, TSLA=100.3)
    assert not any("🔔" in t for _, t in app.abholen()), "nicht zweimal, und im Stand steht nichts mehr dazu"
    assert not any("Höchststand" in z or "+6" in z for z in b.protokoll), "das Protokoll ist öffentlich"


def test_waechter_gilt_je_handy_und_beginnt_beim_neuen_schein_von_vorn(buehne):
    b = buehne()
    app = EigeneApp(b)
    app.stufe = {"handy1": "aus", "freund": "frueh"}
    b.weiter(4, TSLA=100.0)
    for handy in ("handy1", "freund"):
        app.frage("TSLA LONG", von=handy, e=100.0, ko=99.0, h=100)
    b.weiter(30, TSLA=100.4)
    b.weiter(30, TSLA=100.25)
    assert [(h, t.split(",")[0]) for h, t in app.abholen()] == [("freund", "🔔 Tesla Long: Der Kurs dreht")]
    merkzettel = b.engine.zustand["drin_app"]
    assert merkzettel["handy1"]["TSLA"]["hoch"] == pytest.approx(100.4, abs=0.03), "abgeschaltet merkt er sich den Höchststand trotzdem"
    app.frage("TSLA LONG", von="freund", e=100.0, ko=99.0, h=100, g=80)
    assert merkzettel["freund"]["TSLA"]["geklingelt"] and merkzettel["freund"]["TSLA"]["hoch"] == merkzettel["handy1"]["TSLA"]["hoch"], "nur der Einsatz berichtigt"
    app.frage("TSLA LONG", von="freund", e=100.25, ko=99.2, h=95)
    assert "geklingelt" not in merkzettel["freund"]["TSLA"] and merkzettel["freund"]["TSLA"]["hoch"] == pytest.approx(100.25, abs=0.03), "neuer Schein"


def test_waechter_klingelt_nicht_zusaetzlich_zu_etwas_dringenderem(buehne):
    """Fällt der Kurs gleich bis zum Stop oder kommt die Verkaufsmeldung zum Kaufsignal, reicht diese eine Meldung."""
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0, NVDA=100.0)
    app.frage("TSLA LONG", e=100.0, ko=99.0, h=100)
    b.weiter(30, TSLA=100.45)
    b.weiter(60, TSLA=99.45)
    assert [t.split(",")[0] for _, t in app.abholen()] == ["🛑 Tesla Long: Stop erreicht"]
    s = _signal(b, stop=99.5, ziel=102.0)
    app.frage("NVDA LONG", e=100.0, ko=98.0, h=50, von="freund")
    b.weiter(30, NVDA=101.2)
    s.stop, s.letzter_check = 100.8, b.zeit.isoformat()  # nachgezogen, gilt ab jetzt
    app.nur.clear()
    texte = b.weiter(60, NVDA=100.7)
    assert len(texte) == 1 and "VERKAUFEN" in texte[0] and not [t for h, t in app.abholen() if "🔔" in t], texte
    b.weiter(30, NVDA=101.9)
    b.weiter(30, NVDA=101.1)
    assert any(t.startswith("🔔 Nvidia Long: Der Kurs dreht") for _, t in app.abholen()), "wer drinbleibt, wird beim nächsten Höchststand wieder gewarnt"


def test_waechter_passt_nach_dem_ziel_weiter_auf(buehne):
    """Die Verkaufsmeldung am Ziel ist raus. Wer den Gewinn laufen lässt, wird gewarnt, wenn er schmilzt."""
    b = buehne()
    app = EigeneApp(b)
    b.weiter(120, NVDA=100.0)
    _signal(b)
    app.frage("NVDA LONG")
    assert "VERKAUFEN" in b.weiter(40, NVDA=101.05)[0]
    b.weiter(8)
    app.nur.clear()
    b.weiter(40, NVDA=100.6)
    assert [t.split(",")[0] for _, t in app.abholen()] == ["🔔 Nvidia Long: Der Kurs dreht"]


def test_waechter_vor_dem_us_start(buehne):
    """Von 8 bis 22 Uhr handelt Trade Republic die Scheine. Kommt in der Zeit schon ein Alarm, fragt das System nicht auch noch, ob du noch drin bist."""
    b = buehne(um(11, 0))
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0)
    app.frage("NVDA LONG", e=100.0, ko=98.0, h=50)
    drin = b.engine.zustand["drin_app"]["handy1"]["NVDA"]
    drin["trade"]["zeit"], drin["hoch"] = (b.zeit - timedelta(days=1)).isoformat(), 101.2
    stand = {"kurs": 101.0, "frisch": True}
    b.engine._ausserboerslich = lambda sym: {"schluss": 100.0, "veraenderung": 0.01, "zeit": b.zeit, **stand}
    b.weiter(60)
    assert [t.split("\n")[0] for _, t in app.abholen()] == ["💼 Noch drin?"]
    stand["kurs"] = 100.6
    b.weiter(28)
    assert app.nur == [], "ein Kurs allein reicht nicht"
    drin["gefragt"] = "gestern"
    b.engine._ausser_der_zeit = lambda drin, jetzt, echt=b.engine._ausser_der_zeit: echt(drin, jetzt) if (jetzt - um(11, 0)).total_seconds() > 128 else None
    b.weiter(40)
    assert [t.split(",")[0] for _, t in app.abholen()] == ["🔔 Nvidia Long: Der Kurs dreht"], "ohne die Frage noch dazu"
    b.weiter(120)
    assert app.nur == []
    drin.pop("geklingelt")
    stand.update(kurs=99.9, frisch=False)
    b.weiter(120)
    assert app.nur == [], "ein alter Kurs zählt nicht"
    stand.update(frisch=True)
    b.weiter(80)
    (_, text), = app.abholen()
    assert text.startswith("🔔 Nvidia Long: Der Gewinn ist schon wieder weg, ca. −7 %") and "so schnell gedreht" in text, text


def test_zwei_positionen_in_einer_meldung(buehne):
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0, META=100.0)
    app.frage("NVDA LONG")
    b.weiter(60)
    app.frage("META SHORT")
    assert b.weiter(300, NVDA=100.1, META=99.95) == []
    (_, n, _), = app.nur
    assert n.text.startswith("💼 Nvidia Long: ca.") and "\n\n💼 Meta Short: ca." in n.text and n.chart.symbol == "NVDA", n.text


def test_fokus_und_eigener_kauf_in_einer_meldung(buehne):
    """„Zugemüllt von unnötigen Nachrichten“: Wer eine Aktie im Fokus und gekauft hat, bekommt alle 5 Minuten einen Stand und nicht zwei."""
    b = buehne(um(15, 43))
    app = EigeneApp(b)
    app.stern("NVDA", "TSLA")
    b.weiter(4, NVDA=100.0, TSLA=100.0)
    app.frage("NVDA LONG", ko=98.0, g=50)
    app.nur.clear()
    b.weiter(720, NVDA=100.0, TSLA=100.0)
    koepfe = [t.split("\n")[0] for _, t in app.abholen() if t.startswith(("📊", "💼"))]
    assert len(koepfe) == 2 and all(k.startswith("💼 Nvidia Long") for k in koepfe)
    # Die zweite Aktie im Fokus steht mit drin. Kommt sie erst dazu, sagt die Meldung das auch
    app.stern("NVDA", "META")
    b.weiter(8)
    (_, neu), = app.abholen()
    assert neu.startswith("⭐ Neu im Fokus: Meta") and "Ab jetzt: der Kurs im Stand zu deinem Kauf, wichtige Nachrichten" in neu
    b.weiter(300, NVDA=100.0, META=100.0)
    stand, = [t for _, t in app.abholen() if t.startswith("💼")]
    assert "\n\n⭐ Meta 100,00 $ (" in stand and "⭐ Nvidia" not in stand
    # Verkauft: ab da kommt wieder der Zwischenstand
    app.frage("raus NVDA", name="tipp")
    app.nur.clear()
    b.weiter(um(16, 6).timestamp() - b.zeit.timestamp(), NVDA=100.0, META=100.0)
    assert [t.split("\n")[0] for _, t in app.abholen() if t.startswith(("📊", "💼"))] == ["📊 Zwischenstand 16:05 – Nvidia und Meta"]


def test_gemeinsamer_fokus_und_eigener_kauf(buehne):
    """Steht der Fokus für alle in config.yaml, geht der Zwischenstand an alle ohne eigenen Kauf. Die anderen haben ihn im Stand zum Kauf."""
    b = buehne(um(15, 43))
    _fokus(b, bis="2026-12-11")
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0, TSLA=100.0)
    app.frage("TSLA SHORT", von="freund", ko=102.0, g=20)
    app.nur.clear()
    vorher = len(b.engine.nachrichten)
    b.weiter(420, NVDA=100.0, TSLA=100.0)
    alle = [n for n in b.engine.nachrichten[vorher:] if n.text.startswith("📊 Zwischenstand")]
    assert alle and all(tuple(n.ohne) == ("freund",) for n in alle)
    (handy, stand), = [(h, t) for h, t in app.abholen() if t.startswith("💼")]
    assert handy == "freund" and "⭐ Nvidia 100,00 $" in stand


def test_eigener_kauf_gehoert_nur_zu_diesem_handy(buehne):
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0, NVDA=100.0)
    app.frage("TSLA LONG", e=100.0, ko=99.0)
    app.frage("TSLA SHORT", e=100.0, ko=103.0, g=10, von="freund")
    assert sorted((d["an"], d["r"], d["b"]) for d in app.staende[-1]["dr"]) == [("freund", "SHORT", 10), ("handy1", "LONG", 50)], "dieselbe Aktie, zwei Käufe"
    assert b.weiter(310, TSLA=100.1) == []
    assert sorted((h, t.split(":")[0]) for h, t in app.abholen()) == [("freund", "💼 Tesla Short"), ("handy1", "💼 Tesla Long")]
    app.frage("raus TSLA", name="tipp", von="freund")
    assert list(b.engine.zustand["drin_app"]["handy1"]) == ["TSLA"] and app.nur == [], "beenden kann jeder nur seinen eigenen"
    app.frage("", name="jetzt")
    app.frage("", name="jetzt", von="freund")
    app.frage("TSLA", name="aktie")
    app.frage("TSLA", name="aktie", von="freund")
    meins, seins, details, seine_details = (text for _, text in app.abholen())
    assert "✅ Bei dir: Tesla Long seit 17:01" in meins and "✅ Bei dir: Tesla Long" in details
    assert "✅" not in seins and "✅" not in seine_details
    # Mitteilungen aus- und wieder eingeschaltet: neue Kennung, der Kauf zieht mit
    app.frage("handy1", von="neu1", name="umzug")
    b.weiter(4)
    assert set(b.engine.zustand["drin_app"]) == {"neu1"}
    assert not any("Tesla" in z or "TSLA" in z for z in b.protokoll), "das Protokoll auf GitHub ist öffentlich"
    # Ohne Absender beträfe es alle
    app.frage("NVDA LONG", von="")
    assert set(b.engine.zustand["drin_app"]) == {"neu1"}


def test_app_von_vorher_wird_um_neuladen_gebeten(buehne):
    """Wer die App seit dem Umbau nicht neu geöffnet hat, schickt noch die alten Befehle: Der Kauf klappt, der Fokus für alle nicht mehr."""
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0)
    app.frage("drin TSLA LONG", name="tipp")
    assert app.staende[-1]["dr"][0]["r"] == "LONG" and app.nur == []
    for alt in ("fokus TSLA", "hebel TSLA 100", "rm -rf /", ""):
        assert app.frage(alt, name="tipp") == []
        (_, text), = app.abholen()
        assert text.startswith("🔄 Bitte die App neu laden\n")
    assert live_engine.schwerpunkt(b.cfg, b.zeit.date()) is None and app.staende[-1]["dr"][0]["h"] != 100


def test_kauf_bleibt_ueber_nacht_stehen(buehne):
    """Über Nacht gehalten: vor dem Start einmal nachfragen, ab 15:30 geht es von allein weiter."""
    b = buehne(um(21, 40))
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0)
    app.frage("NVDA LONG", e=100.0, ko=98.0, h=50)
    b.weiter(360)
    schluss, = [t for _, t in app.abholen() if "⏰ Um 22:00 schließt die US-Börse." in t]
    assert "melde ich mich am nächsten Handelstag wieder" in schluss
    b.weiter(860)
    app.nur.clear()
    assert b.zeit > um(22, 0) and b.weiter(300) == [] and app.nur == []

    def morgens(h, m, preis):
        b.zeit = um(h, m, tag=10)
        b.speicher._laden = lambda symbole: {s: kerzen(b.zeit, preis if s == "NVDA" else 100.0) for s in symbole}
        b.speicher.aktualisieren(0)
        b.engine._eigene_positionen(b.zeit)
        return app.abholen()
    assert morgens(7, 0, 100.4) == [], "vor acht handelt auch Trade Republic nicht"
    (handy, text), = morgens(10, 5, 100.4)
    assert handy == "handy1" and text.startswith("💼 Noch drin?\nNvidia Long seit gestern 21:40: ca. +") and "Ab 15:30 kommt wieder alle 5 Minuten dein Stand." in text
    assert "„❌ Bin raus“" in text and "Knock-out etwa 98,00 $" in text
    assert morgens(11, 0, 100.4) == [], "nur einmal am Tag"
    (_, text), = morgens(13, 0, 98.3)
    assert text.startswith("⚠️ Nvidia: nur noch 0,31 % bis zum Knock-out") and "um 15:30 zum US-Start jenseits davon" in text, text
    assert morgens(14, 0, 97.5) == [] and "NVDA" in b.engine.zustand["drin_app"]["handy1"], "vor dem Start ist noch nichts ausgeknockt"
    (_, text), = morgens(15, 36, 97.5)
    assert text.startswith("💥 Nvidia Long: Knock-out-Marke 98,00 $ erreicht") and not b.engine.zustand["drin_app"]


def test_vor_dem_start_schon_hinter_dem_knockout(buehne):
    b = buehne(um(11, 0))
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0)
    app.frage("NVDA SHORT", e=100.0, ko=101.0, h=100)
    b.engine._ausserboerslich = lambda sym: {"kurs": 101.4, "schluss": 100.0, "veraenderung": 0.014, "zeit": b.zeit, "frisch": True}
    b.weiter(8)
    (_, text), = app.abholen()
    assert text.startswith("⚠️ Nvidia steht schon über deinem Knock-out\nKurs 101,40 $ · Knock-out etwa 101,00 $\nMeist zählt dafür nur die US-Handelszeit: ") and "NVDA" in b.engine.zustand["drin_app"]["handy1"]


def test_vergessene_kaeufe_verschwinden(buehne):
    b = buehne(um(11, 0))
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0, TSLA=100.0)
    app.frage("NVDA LONG", e=100.0, ko=98.0)
    app.frage("TSLA LONG", e=100.0, ko=98.0, von="freund")
    drin = b.engine.zustand["drin_app"]
    drin["handy1"]["NVDA"]["trade"]["zeit"] = (b.zeit - timedelta(days=31)).isoformat()
    b.weiter(8)
    assert [(h, t.split("\n")[0]) for h, t in app.abholen()] == [("handy1", "🗂 Nvidia: Dein Kauf ist nach 30 Tagen ausgetragen")]
    # Ein Handy, das sich nicht mehr meldet: erst einmal nur nichts schicken, nach vier Tagen vergessen
    app.unbekannt.add("freund")
    b.weiter(8)
    assert "freund" in b.engine.zustand["drin_app"] and app.nur == []
    b.engine.zustand["unbekannt"]["freund"] = (b.zeit - timedelta(days=5)).isoformat()
    b.weiter(8)
    assert b.engine.zustand["drin_app"] == {} == b.engine.zustand["unbekannt"]


def test_eigener_kauf_uebersteht_den_wechsel_zum_naechsten_lauf(buehne):
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0)
    app.frage("TSLA SHORT", e=100.0, ko=102.0, g=80)
    e = live_engine.LiveEngine(b.cfg, senden=lambda t: None, log=lambda t: None)   # Der Puls hat gespeichert, ohne dass etwas im Protokoll steht
    t = e.zustand["drin_app"]["handy1"]["TSLA"]["trade"]
    assert (t["richtung"], t["ko"], t["einsatz"]) == ("SHORT", 102.0, 80)


def test_fehler_bei_einem_handy_haelt_die_anderen_nicht_auf(buehne):
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, TSLA=100.0)
    app.frage("TSLA LONG", e=100.0, ko=98.0)
    app.frage("TSLA LONG", e=100.0, ko=98.0, von="freund")
    b.engine.zustand["drin_app"]["handy1"]["TSLA"]["trade"].pop("einstieg")
    b.zeit += timedelta(minutes=6)
    b.speicher.aktualisieren(0)
    b.engine.puls(b.zeit)
    assert [h for h, _ in app.abholen()] == ["freund"]
    fehler, = [z for z in b.protokoll if z.startswith("Fehler in")]
    assert "TypeError" in fehler and "einstieg" not in fehler.split("\n")[0], "der Text des Fehlers könnte Privates enthalten"


# ---------------------------------------------------------------- Schein zu einer ISIN
ISIN = {"NVDA": "US67066G1040", "TSLA": "US88160R1014"}
HSBC = "DE000HT1ABC5"


def test_kauf_mehrmals_geschickt_zaehlt_einmal(buehne):
    """Bleibt nach dem Tippen der frische Stand aus, schickt die App dasselbe noch einmal. Gebucht wird es einmal, der Stand kommt jedes Mal."""
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0)
    app.frage("NVDA LONG", e=100.0, ko=98.0, g=50, t=1000.25)
    d, = app.staende[-1]["dr"]
    assert d["q"] == 1000.25 and d["b"] == 50, "die Quittung für genau diesen Tipp"
    kauf = lambda: {k: v for k, v in b.engine.zustand["drin_app"]["handy1"]["NVDA"].items() if k not in ("hoch", "zuvor", "stufe")}  # noqa: E731
    vorher, bisher = kauf(), len(app.staende)
    b.weiter(8, NVDA=100.4)
    app.frage("NVDA LONG", e=100.0, ko=98.0, g=50, t=1000.25)
    assert kauf() == vorher and len(app.staende) == bisher + 1, "nichts geändert, aber ein neuer Stand"
    assert sum(z.endswith("eigener Kauf (noch einmal geschickt)") for z in b.protokoll) == 1
    # Nur eine Zahl geändert: neue Quittung. Der alte Tipp, der auf einem langsamen Weg erst jetzt ankommt, ändert nichts mehr
    app.frage("NVDA LONG", e=100.0, ko=98.0, g=50, h=60, t=1010.5)
    app.frage("NVDA LONG", e=100.0, ko=98.0, g=50, t=1000.25)
    d, = app.staende[-1]["dr"]
    assert (d["h"], d["q"]) == (60, 1010.5)
    app.frage("raus NVDA", name="tipp", t=1020.0)
    app.frage("NVDA LONG", e=100.0, ko=98.0, g=50, h=60, t=1010.5)
    assert "dr" not in app.staende[-1], "verkauft bleibt verkauft"
    # Ein neuer Kauf zählt, auch einer vom anderen Handy, dessen Uhr nachgeht
    app.frage("NVDA LONG", e=100.0, ko=98.0, g=30, t=1021.0)
    app.frage("NVDA SHORT", e=100.0, ko=102.0, g=20, t=900.0, von="freund")
    assert sorted((d["an"], d["b"], d["q"]) for d in app.staende[-1]["dr"]) == [("freund", 20, 900.0), ("handy1", 30, 1021.0)] and app.nur == []


def test_abgelehnter_kauf_wird_beim_zweiten_mal_wieder_geprueft(buehne):
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0)
    for _ in range(2):  # auch die Antwort kann verloren gehen
        app.frage("NVDA LONG", e=100.0, ko=101.0, g=50, t=1000.0)
    assert [t.split("\n")[0] for _, t in app.abholen()] == ["↔️ Der Knock-out liegt auf der falschen Seite"] * 2 and "dr" not in app.staende[-1]
    app.frage("NVDA LONG", g=75, t=1005.0)
    app.frage("NVDA LONG", g=75, t=1009.0)
    assert app.staende[-1]["dr"][0]["q"] == 1009.0, "noch einmal „Bin drin“ getippt: nichts geändert, trotzdem quittiert"


def _schein(**k) -> Schein:
    return Schein(**{"isin": HSBC, "haus": "HSBC", "richtung": "LONG", "basis": 97.0, "ko": 97.5, "name": "NVIDIA Corp.", "basis_isin": ISIN["NVDA"],
                     "verhaeltnis": 0.1, "waehrung": "USD", "stand": date(2026, 12, 9), "register": False, **k})


@pytest.fixture
def nachschlagen(monkeypatch):
    """Was der Herausgeber antwortet. Rückgabe: alle Nachfragen."""
    fragen, antwort = [], {}

    def holen(isin, jetzt):
        fragen.append(isin)
        a = antwort["a"]
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(scheine, "nachschlagen", holen)
    monkeypatch.setattr(scheine, "isin_aus", lambda text: text if len(text) == 12 else "")
    return SimpleNamespace(fragen=fragen, setze=lambda a: antwort.update(a=a))


def test_isin_fuellt_das_formular(buehne, nachschlagen):
    b = buehne()
    for a in b.cfg["watchlist"]:
        a["isin"] = ISIN.get(a["symbol"], "")
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0, TSLA=100.0)
    nachschlagen.setze(_schein())
    assert app.frage(f"NVDA {HSBC}", name="schein") == []
    (handy, n, _), = app.nur
    assert handy == "handy1" and n.text == "✅ Nvidia Long von HSBC" and n.symbol == "NVDA"
    assert n.daten == {"i": HSBC, "s": "NVDA", "r": "LONG", "ko": 97.5, "b": 97.0, "hs": "HSBC"} and n.fuer_app()["d"] == n.daten
    # Gleich noch einmal, auch von einem anderen Handy: Der Herausgeber wird nicht noch einmal gefragt
    app.frage(f"NVDA {HSBC}", name="schein", von="freund")
    assert nachschlagen.fragen == [HSBC] and app.nur[-1][0] == "freund"
    # Der Schein gehört zu einer anderen Aktie
    app.nur.clear()
    app.frage(f"TSLA {HSBC}", name="schein")
    assert app.nur[0][1].text == "✅ Nvidia Long von HSBC\nEr gehört zu Nvidia, nicht zu Tesla." and app.nur[0][1].daten["s"] == "NVDA"
    assert not any(HSBC in z or "NVDA" in z or "Nvidia" in z for z in b.protokoll), "wonach jemand fragt, geht niemanden etwas an"
    assert any(z.startswith("Schein nachgeschlagen: gefunden (HSBC), ") for z in b.protokoll)


def test_zwei_suchen_gleichzeitig_nach_derselben_isin(buehne, monkeypatch):
    """Der Herausgeber wird nur einmal gefragt, beide bekommen die Antwort."""
    b, fragen, los = buehne(), [], threading.Event()

    def langsam(isin, jetzt):
        fragen.append(isin)
        assert los.wait(5)
        return _schein()
    monkeypatch.setattr(scheine, "nachschlagen", langsam)
    with ThreadPoolExecutor(2) as pool:
        beide = [pool.submit(b.engine._schein_suchen, HSBC, b.zeit) for _ in range(2)]
        los.set()
        assert [x.result(5).ko for x in beide] == [97.5, 97.5] and fragen == [HSBC]


@pytest.mark.parametrize("antwort, text, f", [
    (_schein(basis_isin="US0378331005", name="Applied Digital Corp."), "🤷 Dieser Schein gehört zu Applied Digital Corp.", "fremd"),
    (_schein(waehrung="EUR"), "🤔 Dieser Schein rechnet in EUR", "waehrung"),
    (_schein(ko=100.5, basis=100.0), "💥 Dieser Schein ist wahrscheinlich ausgeknockt\nNvidia steht bei 100,00 $, der Knock-out liegt bei 100,50 $.", "weg"),
    (_schein(richtung="SHORT", ko=99.5, basis=100.0), "💥 Dieser Schein ist wahrscheinlich ausgeknockt", "weg"),
    (scheine.Beendet("x"), "💥 Diesen Schein gibt es nicht mehr", "beendet"),
    (scheine.NichtGefunden("x"), "🤷 Zu dieser ISIN finde ich keinen Knock-out-Schein", "unbekannt"),
    (requests.ConnectionError("https://beispiel/DE000HT1ABC5"), "⏳ Der Herausgeber antwortet gerade nicht", "stumm")])
def test_isin_ohne_brauchbare_antwort(buehne, nachschlagen, antwort, text, f):
    b = buehne()
    for a in b.cfg["watchlist"]:
        a["isin"] = ISIN.get(a["symbol"], "")
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0)
    nachschlagen.setze(antwort)
    app.frage(f"NVDA {HSBC}", name="schein")
    (_, n, _), = app.nur
    assert n.text.startswith(text) and n.daten == {"i": HSBC, "f": f}, n.text
    app.frage(f"NVDA {HSBC}", name="schein")
    assert len(nachschlagen.fragen) == (2 if f == "stumm" else 1), "nach einer Störung wird neu gefragt"
    assert not any(HSBC in z for z in b.protokoll)


def test_isin_hinweise_und_unsinn(buehne, nachschlagen):
    b = buehne()
    for a in b.cfg["watchlist"]:
        a["isin"] = ISIN.get(a["symbol"], "")
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0)
    for s, hinweis in ((_schein(stand=date(2026, 11, 20)), "Werte vom 20.11.: Der Knock-out verschiebt sich jeden Tag ein wenig. Bitte mit Trade Republic vergleichen."),
                       (_schein(stand=date(2026, 12, 4), ko=97.4, register=True), "Werte vom 04.12., aus dem Wertpapierregister der EU (ESMA): "),
                       (_schein(ko=97.0, register=True, verhaeltnis=None), "Ich kenne nur den Basispreis. Bei Mini-Futures liegt der Knock-out ein Stück davor: ")):
        nachschlagen.setze(s)
        b.engine._scheine.clear()
        app.nur.clear()
        app.frage(f"NVDA {HSBC}", name="schein")
        assert app.nur[0][1].text.startswith("✅ Nvidia Long von HSBC\n" + hinweis), app.nur[0][1].text
    # Nennt der Herausgeber nur den Namen, muss er eindeutig sein
    assert b.engine._aktie_zum_schein(_schein(basis_isin="")) == "NVDA" and b.engine._aktie_zum_schein(_schein(basis_isin="", name="Allianz SE")) == ""
    app.nur.clear()
    app.frage("NVDA DE000", name="schein")
    assert app.nur[0][1].text.startswith("🤔 Das ist keine gültige ISIN") and app.nur[0][1].daten == {"i": "", "f": "ungueltig"}
    app.nur.clear()
    app.frage(f"XXXX {HSBC}", name="schein")
    assert app.nur == []


def test_auswahl_ueberlebt_ohne_app(buehne):
    """Ohne eingerichtete App läuft alles wie bisher."""
    b = buehne()
    assert b.engine.app is None and b.engine._eigene_auswahl(b.zeit) == {}
    b.weiter(8, NVDA=100.0)
    b.engine._eigene_positionen(b.zeit)
    jetzt = b.zeit.astimezone(timezone.utc)
    b.ticker.aufnehmen([Meldung("Nvidia halts H200 production for China", "https://example.com/a", "Reuters", jetzt)])
    assert b.weiter(8) == []


def test_grosser_chart_mit_allen_kerzenlaengen(buehne):
    """Zu einer Aktie bekommt die App 5 und 15 Minuten, 1 Stunde und 1 Tag auf einmal, 1 Minute erst auf Wunsch."""
    b = buehne()
    app = EigeneApp(b)
    b.weiter(4, NVDA=100.0)
    tage = pd.bdate_range(end="2026-12-08", periods=30, tz="America/New_York")
    b.speicher._lang = {1440: {"NVDA": pd.DataFrame({k: 95.0 for k in ("open", "high", "low", "close", "volume")}, index=tage)}}
    app.frage("NVDA", name="aktie")
    (_, n, _), = app.nur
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
    (_, n, _), = app.nur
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
    assert len(b.texte) == 1 and knoepfe_von(e.nachrichten[-1]) == ["📊 Stand", "📰 News"]


def test_alle_aktien_passen_auf_die_knoepfe():
    from signal_system.config import PROJEKT
    import yaml
    namen = [a["name"] for a in yaml.safe_load((PROJEKT / "config.yaml").read_text(encoding="utf-8"))["watchlist"]]
    assert max(map(len, namen)) <= 10 and len(AKTIEN) == 5
