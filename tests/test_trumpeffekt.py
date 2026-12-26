"""Was der Nasdaq 100 nach früheren Trump-Beiträgen gemacht hat: gerechnet mit künstlichen Kursen, die Antworten der Quellen sind nachgebaut."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest
import requests

import run_trumpeffekt
from hilfen import BERLIN, NEW_YORK, FakeAntwort
from signal_system import trump, trumpeffekt
from signal_system.config import lade_config
from signal_system.live_logik import boersenschluss
from signal_system.trumpeffekt import Verlauf, faelle, merke, rechne, satz, thema
from test_sofort import buehne, um  # noqa: F401
from test_trump import CHINA, ZOLL, bsky, nummer, posten
from test_wache import nacht  # noqa: F401

PAUSE = "I have just signed an Executive Order that will extend the Tariff Suspension on China for another 90 days."
FIRMA = "If that is not the case, a Tariff of at least 25% must be paid by Apple to the U.S."
ALLTAG = "BILLIONS OF DOLLARS IN TARIFFS ARE NOW FLOWING INTO THE UNITED STATES OF AMERICA!"
SONNTAG = datetime(2026, 12, 27, 10, 40, tzinfo=BERLIN)


def ny(monat: int, tag: int, stunde: int, minute: int = 0) -> datetime:
    return datetime(2026, monat, tag, stunde, minute, tzinfo=NEW_YORK)


def kerzen(bewegung, ab: str = "2026-09-01", bis: str = "2026-12-24") -> pd.DataFrame:
    """Stundenkerzen wie beim Nasdaq-Future: So 18 Uhr bis Fr 17 Uhr New York, täglich eine Stunde Pause. bewegung(Beginn der Stunde) = Änderung in %."""
    zeiten = [t for t in pd.date_range(ab, bis, freq="1h", tz=NEW_YORK)
              if t.hour != 17 and not (t.weekday() == 5 or (t.weekday() == 4 and t.hour > 17) or (t.weekday() == 6 and t.hour < 18))]
    preis = 20000 * np.cumprod([1 + bewegung(t) / 100 for t in zeiten])
    return pd.DataFrame({"open": preis, "high": preis, "low": preis, "close": preis, "volume": 1.0}, index=pd.DatetimeIndex(zeiten))


def boersentage(anzahl: int, ab: date = date(2026, 9, 8)) -> list[date]:
    tage = [ab + timedelta(days=i) for i in range(200)]
    return [t for t in tage if boersenschluss("US", t)][:anzahl]


# ---------------------------------------------------------------- Welche Fälle, bis wann
@pytest.mark.parametrize("wann, schluss", [
    (ny(12, 10, 10), ny(12, 10, 16)),              # mitten am Tag: bis heute Abend
    (ny(12, 10, 3), ny(12, 10, 16)),               # nachts
    (ny(12, 10, 15, 10), ny(12, 11, 16)),          # keine Stunde mehr bis zum Schluss: bis morgen
    (ny(12, 11, 16, 50), ny(12, 14, 16)),          # Freitag nach Schluss und am Wochenende: bis Montag
    (ny(12, 13, 9), ny(12, 14, 16)),
    (ny(11, 25, 18), ny(11, 27, 13)),              # vor Thanksgiving: Der Freitag danach endet schon um 13 Uhr
])
def test_bis_zum_naechsten_boersenschluss(wann, schluss):
    assert trumpeffekt._schluss(wann) == schluss


def test_was_zaehlt_und_was_nicht():
    gefunden = faelle([(ny(12, 8, 9), ZOLL), (ny(12, 8, 11), CHINA), (ny(12, 8, 15, 30), CHINA), (ny(12, 8, 12), PAUSE), (ny(12, 9, 9), FIRMA), (ny(12, 9, 10), ALLTAG)])
    assert gefunden == {"streit": [ny(12, 8, 9), ny(12, 8, 15, 30)], "handel": [ny(12, 8, 12)]}, "zwei vor demselben Schluss zählen einmal, eine Firma und Eigenlob nie"
    assert thema("Zölle", -1) == "streit" and thema("Zölle gelockert", 1) == "handel"
    assert thema("Zölle", 0) == thema("KI-Regeln", 0) == thema("Medikamentenpreise", -1) == "", "ohne klare Richtung gibt es nichts zu zählen"


def test_jedes_thema_gibt_es_wirklich():
    """Heißt eine Klasse in trump.py einmal anders, fällt es hier auf."""
    from pathlib import Path
    quelltext = Path(trump.__file__).read_text(encoding="utf-8")
    for _, _, klassen in trumpeffekt.THEMEN.values():
        assert all(f'"{k}"' in quelltext for k in klassen), klassen


# ---------------------------------------------------------------- Rechnen
def test_ausgang_vom_letzten_kurs_davor_bis_zum_schluss():
    k = kerzen(lambda t: {10: -1.0, 11: -1.0, 15: 0.5}.get(t.hour, 0) if t.date() == date(2026, 12, 10) else 0)
    ganz, spaeter = Verlauf(k).ausgang(ny(12, 10, 10, 20))
    assert ganz == pytest.approx(0.99 * 0.99 * 1.005 - 1) and spaeter == pytest.approx(0.99 * 1.005 - 1), "die volle Stunde nach 10:20 endet um 11 Uhr"
    assert Verlauf(k).ausgang(ny(12, 10, 15, 30))[0] == pytest.approx(0.005), "bis morgen, und die Stunde ab 15 Uhr war da noch nicht vorbei"
    assert Verlauf(k).ausgang(ny(12, 25, 10)) is None and Verlauf(k).ausgang(ny(8, 1, 10)) is None, "davor und danach gibt es keine Kurse"


def test_wochenende_beginnt_beim_letzten_kurs_vom_freitag():
    k = kerzen(lambda t: -2.0 if (t.weekday(), t.hour) == (6, 18) else 0)
    ganz, spaeter = Verlauf(k).ausgang(ny(12, 12, 14))
    assert ganz == pytest.approx(-0.02) and spaeter == 0.0, "der Sprung zur Eröffnung am Sonntagabend gehört dazu, danach ging es nicht weiter"


def test_nach_zoellen_faellt_es_oefter_als_sonst():
    """Jeden zweiten Tag geht es von allein runter. An den Tagen mit einem Beitrag fast immer, und zwar gleich in der ersten Stunde."""
    tage = boersentage(70)
    mit_beitrag = tage[::3][:22]
    ausnahme = mit_beitrag[5]

    def weg(t):
        if t.date() in mit_beitrag and t.date() != ausnahme:
            return -1.0 if t.hour == 11 else 0.05 if t.hour == 14 and t.day % 2 else -0.05 if t.hour == 14 else 0
        return (0.4 if t.toordinal() % 2 else -0.4) if t.hour == 13 else 0
    d = rechne([(datetime(t.year, t.month, t.day, 11, 5, tzinfo=NEW_YORK), ZOLL) for t in mit_beitrag], kerzen(weg))
    t = d["themen"]["streit"]
    assert (t["n"], t["alle"]) == (20, 22) and t["mal"] >= 19 and t["klar"] and t["gleich"], t
    assert 0.3 < d["faellt"] < 0.7 and t["normal"] == round(20 * d["faellt"]) and t["schnitt"] < -0.5, d


def test_ohne_zusammenhang_ist_nichts_auffaellig():
    zufall = np.random.default_rng(7)
    k = kerzen(lambda t: zufall.normal(0, 0.2))
    d = rechne([(datetime(t.year, t.month, t.day, 11, 5, tzinfo=NEW_YORK), ZOLL if i % 2 else PAUSE) for i, t in enumerate(boersentage(70))], k)
    assert not d["themen"]["streit"]["klar"] and not d["themen"]["handel"]["klar"] and not d["themen"]["streit"]["gleich"], d
    assert d["themen"]["handel"]["normal"] + d["themen"]["streit"]["normal"] == 20, "steigen und fallen zusammen sind alle Tage"


def test_keine_kurse_keine_faelle():
    d = rechne([(ny(3, 3, 11), ZOLL)], kerzen(lambda t: 0))
    assert d["themen"]["streit"]["n"] == 0 and d["faellt"] == 0.0


# ---------------------------------------------------------------- Die Zeile in der Meldung
@pytest.fixture
def platz(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    return tmp_path


def fall(n=20, mal=14, normal=9, klar=True, gleich=False) -> dict:
    return {"n": n, "mal": mal, "normal": normal, "klar": klar, "gleich": gleich}


@pytest.mark.parametrize("t, ende", [
    (fall(), "14-mal gefallen. Normal wären 9."),
    (fall(gleich=True), "14-mal gefallen. Normal wären 9. Meist war das nach der ersten Stunde schon vorbei."),
    (fall(mal=12, klar=False), "12-mal gefallen. Normal wären 9, der Unterschied kann Zufall sein."),
    (fall(mal=10), "10-mal gefallen. Normal wären 9, also kaum ein Unterschied."),
    (fall(mal=9, klar=False), "9-mal gefallen. Normal wären 9, also kein Unterschied."),
    (fall(mal=4), "4-mal gefallen. Normal wären 9."),
])
def test_satz(platz, t, ende):
    merke({"themen": {"streit": t}}, SONNTAG)
    assert satz("Zölle", -1, SONNTAG + timedelta(days=3)) == f"📊 Nach seinen letzten 20 Beiträgen über neue Zölle und Handelsstreit ist der Nasdaq 100 bis US-Börsenschluss {ende}"


def test_satz_nur_mit_genug_faellen_und_frisch(platz):
    assert satz("Zölle", -1, SONNTAG) == "", "noch nie gerechnet"
    merke({"themen": {"streit": fall(), "krieg": fall(n=7, mal=5, normal=3), "handel": fall(n=9, mal=8, normal=5)}}, SONNTAG)
    assert satz("Krieg und Angriffe", -1, SONNTAG) == "", "sieben Fälle sagen nichts"
    assert satz("Handelsabkommen", 0.5, SONNTAG).endswith("über weniger Zölle und Handelsabkommen ist der Nasdaq 100 bis US-Börsenschluss 8-mal gestiegen. Normal wären 5.")
    assert satz("Waffenruhe", 1, SONNTAG) == satz("Medikamentenpreise", -1, SONNTAG) == satz("Zölle", 0, SONNTAG) == ""
    assert satz("Zölle", -1, SONNTAG + timedelta(days=46)) == "", "veraltet"
    (platz / "data" / "trumpeffekt.json").write_text("kaputt", encoding="utf-8")
    assert satz("Zölle", -1, SONNTAG) == ""


def test_steht_im_trump_alarm(buehne):  # noqa: F811
    b = buehne()
    b.weiter(8, QQQ=100.0)
    merke({"themen": {"streit": fall()}}, b.zeit)
    posten(b, CHINA)
    text, = b.weiter(8, QQQ=100.0)
    assert text.split("\n")[-2:] == ["Trifft vor allem: Nvidia, Apple, Tesla",
                                     "📊 Nach seinen letzten 20 Beiträgen über neue Zölle und Handelsstreit ist der Nasdaq 100 bis US-Börsenschluss 14-mal gefallen. Normal wären 9."]
    posten(b, "The easiest way to save money in our Budget, Billions and Billions of Dollars, is to terminate Elon’s Governmental Subsidies and Contracts.")
    firma, = b.weiter(8, QQQ=100.0)
    assert "Tesla" in firma and "Nach seinen letzten" not in firma, "die Zahlen gelten für den ganzen Markt, nicht für eine Firma"


def test_steht_auch_nachts_dabei(nacht):  # noqa: F811
    n = nacht()
    merke({"themen": {"streit": fall(mal=12, klar=False)}}, n.b.zeit)
    n.trump(CHINA)
    text, = n.runde()
    assert "📊 Nach seinen letzten 20 Beiträgen über neue Zölle und Handelsstreit" in text and text.count("Zufall") == 1, text


# ---------------------------------------------------------------- Woher die Beiträge kommen
def archiv(*eintraege: tuple[str, datetime]) -> list[dict]:
    """So sieht die Datei aus (nachgelesen im öffentlichen Archiv auf GitHub, das dieselbe Quelle hat)."""
    return [{"id": nummer(zeit), "created_at": zeit.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), "content": text, "url": "https://truthsocial.com/@realDonaldTrump/1",
             "media": [], "replies_count": 1, "reblogs_count": 1, "favourites_count": 1} for text, zeit in eintraege]


def test_archiv_lesen():
    krumm = "We don’t want it &amp; “never” will".encode().decode("latin-1")   # zweimal verschlüsselt, wie im echten Archiv
    gelesen = trump.lies_archiv(archiv((krumm, ny(12, 1, 9)), ("RT @realDonaldTrump" + ZOLL, ny(12, 1, 10)), ("", ny(12, 1, 11)), (ZOLL, ny(1, 1, 9)),
                                       ('<p>Tariffs on <a href="https://x.y">them</a></p><p>Now</p>', ny(12, 2, 9))), ny(11, 1, 0))
    assert [b.text for b in gelesen] == ["We don’t want it & “never” will", "Tariffs on them\nNow"] and gelesen[0].zeit == ny(12, 1, 9)


def test_erst_das_archiv_dann_bluesky(monkeypatch):
    gefragt, protokoll = [], []
    seiten = {"": {"cursor": "s2", "feed": [bsky("on China, starting now. (2/2)", ny(12, 2, 9, 1), "2b", record={"reply": {"root": {"uri": "at://did:plc:spiegel/app.bsky.feed.post/2a"}}})]},
              "s2": {"cursor": "s3", "feed": [bsky("(1/2) The United States will impose a 50% Tariff", ny(12, 2, 9), "2a"), bsky(ZOLL, ny(12, 1, 9), "1a")]},
              "s3": {"cursor": "s4", "feed": [bsky(PAUSE, ny(1, 1, 9), "0a")]}}
    for s in seiten.values():
        for e in s["feed"]:
            e["post"]["indexedAt"] = e["post"]["record"]["createdAt"]

    def holen(url, params=None, **k):
        gefragt.append((url, dict(params or {})))
        if url == trumpeffekt.ARCHIV:
            return FakeAntwort(503)
        return FakeAntwort(daten=seiten[params.get("cursor", "")])
    monkeypatch.setattr(requests, "get", holen)
    monkeypatch.setattr(trumpeffekt.time, "sleep", lambda s: None)
    gefunden = trumpeffekt.hole(lade_config(), ny(6, 1, 0), protokoll.append)
    assert sorted(gefunden) == [(ny(12, 1, 9), ZOLL), (ny(12, 2, 9), "The United States will impose a 50% Tariff on China, starting now.")], "auch wenn die Teile auf zwei Seiten stehen"
    assert len(gefragt) == 4 and gefragt[1][1]["actor"] == "trumpreposter.bsky.social", "beim ersten zu alten Beitrag ist Schluss"
    assert "HTTPError" in protokoll[0] and "Beiträge von Bluesky" in protokoll[1]


def test_einmal_in_der_woche(platz, monkeypatch, capsys):
    k, tage = kerzen(lambda t: -0.3 if t.hour == 12 else 0.2 if t.hour == 20 else 0), boersentage(30)
    antwort = FakeAntwort(daten=archiv(*((ZOLL, datetime(t.year, t.month, t.day, 11, 5, tzinfo=NEW_YORK)) for t in tage)))
    antwort.content = b"x" * 2_000_000
    monkeypatch.setattr(run_trumpeffekt, "lade_alle", lambda s, i, z: {s[0]: k})
    assert len(k) < 3000 and run_trumpeffekt.main() == 1 and not (platz / "data" / "trumpeffekt.json").exists(), "zu wenige Kurse: lieber nichts"
    k = kerzen(lambda t: -0.3 if t.hour == 12 else 0.2 if t.hour == 20 else 0, ab="2026-05-01")
    assert run_trumpeffekt.main() == 1 and "keine Beiträge zu bekommen" in capsys.readouterr().out, "ohne Netz bleibt es bei der letzten Rechnung"
    monkeypatch.setattr(requests, "get", lambda url, **kw: antwort)
    assert run_trumpeffekt.main() == 0
    d = json.loads((platz / "data" / "trumpeffekt.json").read_text(encoding="utf-8"))
    ausgabe = capsys.readouterr().out
    assert d["themen"]["streit"]["n"] == 20 and d["themen"]["streit"]["mal"] == 20 and "20 von 20 gefallen" in ausgabe
    zeilen = ausgabe.partition("Beiträge über neue Zölle und Handelsstreit:\n")[2].partition("\n\n")[0].splitlines()
    assert len(zeilen) == 30 and zeilen[0].startswith("08.09.26 17:05 ↓ 3 Trump ") and ZOLL[:60] in zeilen[0], "zum Nachlesen steht jeder gezählte Beitrag da, mit deutscher Uhrzeit"
    assert satz("Zölle", -1, datetime.now(timezone.utc)).startswith("📊 Nach seinen letzten 20 Beiträgen")
