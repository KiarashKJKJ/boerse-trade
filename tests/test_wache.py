"""Die Wache: Nachts und am Wochenende klingelt nur, was wirklich groß und wirklich neu ist (alles künstlich, kein Netz)."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

import live
from hilfen import BERLIN, NEW_YORK
from signal_system import live_engine, statistik, trump, wache
from signal_system.eilnews import Quelle, einordnungen
from signal_system.live_logik import wieder_offen
from signal_system.news import Meldung
from signal_system.wache import Wache, future_laeuft, haus, schritte
from test_sofort import buehne, um  # noqa: F401
from test_trump import CHINA, nummer

SAMSTAG = datetime(2026, 12, 12, 14, 0, tzinfo=BERLIN)
NACHT = datetime(2026, 12, 9, 2, 0, tzinfo=BERLIN)         # Mittwoch
ZOLL = "Trump to raise tariffs on Chinese goods to 100%"
ANGRIFF = "US launches strikes on Iranian nuclear sites"


class Nacht:
    """Eine Wache mit einer einzigen Quelle, in die jeder Test hineinlegt, was gerade in der Welt passiert."""

    def __init__(self, b, start: datetime):
        self.b, self.da, self.engine = b, [], b.engine
        self.wache = Wache(b.cfg, b.engine, [Quelle("Test", 60, lambda: list(self.da))])
        self.z = b.engine.zustand["wache"]
        self.z["ab"] = wache._iso(start - timedelta(hours=8))
        self.z["bis"] = wache._iso(start - timedelta(minutes=15))

    def presse(self, titel: str, *haeuser: str, vor: float = 10) -> None:
        self.da += [Meldung(titel, "https://example.com/a", h, self.b.zeit.astimezone(timezone.utc) - timedelta(minutes=vor)) for h in haeuser or ("Reuters",)]

    def trump(self, text: str, vor: float = 5, ganz: bool = True, nr: str = "") -> None:
        zeit = self.b.zeit.astimezone(timezone.utc) - timedelta(minutes=vor)
        self.da += trump.einordnen_alle([trump._beitrag(text, nr or nummer(zeit), zeit, "", ganz)])

    def runde(self, minuten: float = 0) -> list[str]:
        self.b.zeit += timedelta(minutes=minuten)
        vorher = len(self.b.texte)
        self.wache.runde(lambda: self.b.zeit, lambda s: None)
        return self.b.texte[vorher:]


@pytest.fixture
def nacht(buehne):  # noqa: F811
    return lambda start=SAMSTAG: Nacht(buehne(start), start)


# ---------------------------------------------------------------- Wer, was, wann
def test_wer_berichtet():
    assert haus("The Wall Street Journal") == haus("MarketWatch") == haus("Barron's") and haus("CNBC") == haus("CNBC Tech")
    assert len({haus(q) for q in ("Reuters", "Bloomberg.com", "CNBC", "Financial Times", "AP News", "Axios")}) == 6
    assert haus("marketfeed") == haus("FinancialJuice") == haus("investingLive") == "Eildienst", "sie schreiben dieselben Zeilen ab, oft in derselben Minute"


@pytest.mark.parametrize("titel, klingelt", [
    ("Trump to raise tariffs on Chinese goods to 100%", True),
    ("US launches strikes on Iranian nuclear sites", True),
    ("Israel and Iran agree to ceasefire", True),
    ("Federal Reserve cuts rates by half a point in emergency move", True),
    ("Moody's strips US of its last triple-A credit rating", True),
    ("Silicon Valley Bank shut down by regulators in biggest bank failure since 2008", True),
    ("Fed Chair Powell resigns", True),
    ("Trump says he will fire Fed Chair Powell if he does not cut rates", False),   # Streit gibt es dauernd
    ("Trump threatens new tariffs on European cars", True),                          # schon die Drohung bewegt die Kurse
    ("US retail sales rise 0.6% in November, beating expectations", False),
    ("Stocks end the week higher", False),
    ("Nvidia to acquire Arm for $40 billion", True),
    ("Apple CEO Tim Cook to step down", True),
    ("Tesla finance chief steps down", False),
    ("US bans sale of Nvidia AI chips to China", True),
    ("House passes AI export control bills, sending them to Trump amid Nvidia scandal fallout", True),
    ("China bans Apple phones for government officials", True),
    ("Apple bans app from App Store after US complaint", False),
    ("US, China extend trade truce by six months as Trump weighs AI chip export bill", True),
    ("Dutch court bans Meta smart glasses sales over privacy and AI data concerns", False),
    ("Nvidia unveils new gaming chip", False),
])
def test_was_gross_ist(nacht, titel, klingelt):
    n = nacht()
    n.presse(titel, "Reuters", "CNBC")
    assert len(n.runde()) == klingelt, [(e.klasse, e.wirkung) for _, e in einordnungen(n.da[0], n.b.cfg["watchlist"])]


def test_neuer_schritt_einer_bekannten_geschichte():
    assert schritte("Trump to raise tariffs on China to 100 %", "Zölle", "_MARKT") == {"China", "100%"}
    assert schritte("Israel strikes Iran, oil jumps 5%", "Krieg und Angriffe", "_MARKT") == {"Israel", "Iran"}, "Prozente zählen nur bei Zöllen"
    assert schritte("us stocks: read this", "Zölle", "_MARKT") == set(), "„us“ klein geschrieben ist kein Land"


def test_wann_der_future_laeuft():
    laeuft = [(9, 2, 0), (8, 23, 59), (7, 0, 0), (14, 0, 0), (11, 22, 30)]                # Mi, Di, Mo ab Mitternacht, Fr bis 23 Uhr
    ruht = [(8, 23, 0 + 0), (12, 0, 30), (12, 14, 0), (13, 23, 59), (11, 23, 5)]          # jeden Tag eine Stunde Pause, Samstag, Sonntag
    assert [future_laeuft(um(h, m, tag=t)) for t, h, m in laeuft] == [True, False, True, True, True]
    assert not any(future_laeuft(um(h, m, tag=t)) for t, h, m in ruht)


@pytest.mark.parametrize("jetzt, satz", [
    ((2026, 12, 12, 14, 0), "am Montag ab 8 Uhr, die US-Börse öffnet um 15:30 Uhr"),
    ((2026, 12, 13, 19, 0), "morgen ab 8 Uhr, die US-Börse öffnet um 15:30 Uhr"),
    ((2026, 12, 9, 2, 0), "heute ab 8 Uhr, die US-Börse öffnet um 15:30 Uhr"),
    ((2026, 12, 8, 23, 0), "morgen ab 8 Uhr, die US-Börse öffnet um 15:30 Uhr"),
    ((2026, 12, 23, 23, 0), "am Montag ab 8 Uhr, die US-Börse öffnet morgen um 15:30 Uhr"),        # über Weihnachten
    ((2027, 1, 15, 23, 0), "am Montag ab 8 Uhr, die US-Börse öffnet am Dienstag um 15:30 Uhr"),    # Feiertag in den USA
    ((2027, 3, 13, 12, 0), "am Montag ab 8 Uhr, die US-Börse öffnet um 14:30 Uhr"),                # dort ist schon Sommerzeit
])
def test_wann_man_wieder_handeln_kann(jetzt, satz):
    assert wieder_offen(datetime(*jetzt, tzinfo=BERLIN)) == f"Kaufen und verkaufen kannst du wieder {satz}."


# ---------------------------------------------------------------- Presse: zwei Häuser, und nur Neues
def test_erst_das_zweite_haus_macht_eine_meldung(nacht):
    n = nacht()
    n.presse(ZOLL, "The Wall Street Journal", "MarketWatch")
    assert n.runde() == [] and any("bisher nur Wall Street Journal" in z for z in n.b.protokoll), "ein Verlag mit zwei Zeitungen ist ein Haus"
    n.presse("Trump says tariffs on China will rise to 100%", "CNBC", vor=2)
    text, = n.runde(15)
    assert text == ("🌍 Markt: Zölle – eher schlecht 📉\n„Trump says tariffs on China will rise to 100%“\nWall Street Journal und CNBC, vor 17 Min\n"
                    "Kaufen und verkaufen kannst du wieder am Montag ab 8 Uhr, die US-Börse öffnet um 15:30 Uhr.")
    assert n.runde(15) == [] and n.runde(60) == [], "dieselbe Geschichte kommt nur einmal"


def test_zinsentscheid_ausser_der_reihe(nacht):
    n = nacht(datetime(2026, 12, 13, 22, 30, tzinfo=BERLIN))  # so war es am 15. März 2020, an einem Sonntag
    n.presse("Fed cuts rates to near zero in emergency move", "CNBC")
    n.presse("Federal Reserve cuts rates by half a point in emergency move", "Reuters", vor=5)
    assert n.runde()[0].split("\n")[0] == "🌍 Fed senkt die Zinsen um 0,50 Punkte"


def test_was_das_system_schon_gemeldet_hat_kommt_nicht_noch_einmal(nacht):
    n = nacht()
    n.z["bis"] = ""  # gerade erst Feierabend gemacht
    n.engine.zustand["news_gesendet"] = [{"titel": "Trump to raise tariffs on China", "symbol": "_MARKT", "klasse": "Zölle", "zeit": (n.b.zeit - timedelta(hours=9)).isoformat()}]
    n.presse(ZOLL, "Reuters", "CNBC", "Bloomberg")
    assert n.runde() == [], "die Presse schreibt nachts weiter darüber, auch mit neuen Zahlen"
    n.presse(ANGRIFF, "Reuters", "CNBC", vor=1)
    assert len(n.runde(15)) == 1, "etwas anderes kommt durch"


def test_was_vorher_ueberall_stand_ist_nicht_neu(nacht):
    """Das System fand es zu klein oder zu alt. Die Wache darf es nicht als Neuigkeit verkaufen, nur weil jemand es noch einmal aufschreibt."""
    n = nacht()
    n.z["bis"] = ""
    n.presse(ANGRIFF, "Reuters", "CNBC", vor=11 * 60)
    n.presse("US launches strikes on Iran nuclear sites: what we know", "Bloomberg", "AP News", vor=20)
    assert n.runde() == []


def test_eine_randnotiz_wird_zur_grossen_geschichte(nacht):
    """Zwei Häuser sprachen schon am Nachmittag von Angriffen. Nachts schreiben auf einmal alle: Da ist wirklich etwas passiert."""
    n = nacht()
    n.z["bis"] = ""
    n.presse("Israel strikes targets in Iran", "Reuters", "AP News", vor=11 * 60)
    n.presse("Israel strikes Iran", "Reuters", "CNBC", "Bloomberg", "Axios", vor=20)
    assert len(n.runde()) == 1
    n.presse("Israel strikes Iran again", "Reuters", "CNBC", "Bloomberg", "Axios", "AP News", "Financial Times", "The New York Times", "BBC", "The Guardian", vor=1)
    assert n.runde(15) == [], "gerade erst gemeldet"


def test_nach_zwoelf_ruhigen_stunden_ist_es_wieder_neu(nacht):
    n = nacht()
    n.presse(ANGRIFF, "Reuters", "CNBC")
    assert len(n.runde()) == 1
    for _ in range(11):  # jede Stunde schreibt jemand weiter: Die Geschichte bleibt bekannt
        n.presse("US launches strikes on Iran", "CNBC", vor=1)
        assert n.runde(60) == []
    n.da.clear()
    for _ in range(13):
        assert n.runde(60) == []
    n.presse(ANGRIFF, "Reuters", "CNBC", vor=1)
    assert len(n.runde(1)) == 1


def test_hat_github_laeufe_ausgelassen_geht_nichts_verloren(nacht):
    n = nacht()
    n.z["bis"] = wache._iso(n.b.zeit - timedelta(hours=5))
    n.presse(ANGRIFF, "Reuters", "CNBC", vor=4.5 * 60)
    assert "Reuters und CNBC, um 09:30\n" in n.runde()[0]
    m = nacht()
    m.z["bis"] = wache._iso(m.b.zeit - timedelta(hours=20))
    m.presse(ANGRIFF, "Reuters", "CNBC", vor=7 * 60)
    assert m.runde() == [], "nach sechs Stunden klingelt es nicht mehr"


# ---------------------------------------------------------------- Trump
def test_trump_reicht_allein_und_kommt_einmal(nacht):
    n = nacht()
    n.trump(CHINA[:200], vor=6, ganz=False)     # der schnelle Spiegel kürzt
    n.trump(CHINA, vor=6)                       # das Archiv hat alles
    text, = n.runde()
    assert text.startswith("🇺🇸 Trump kündigt Zölle an: 100 % auf China, ab 1. November – eher schlecht 📉\n") and "Donald Trump auf " in text
    assert "wieder am Montag ab 8 Uhr" in text and "Nasdaq" not in text and n.engine.nachrichten[-1].art == "wache"
    n.presse(ZOLL, "Reuters", "CNBC", "Bloomberg", vor=1)
    assert n.runde(15) == [], "gleich darauf schreibt die Presse dasselbe"
    n.trump("I am hereby raising the Tariff on China to 125%, effective immediately!", vor=1)
    text, = n.runde(30)
    assert "125 %" in text, "er selbst legt nach: Das ist neu"


def test_trump_vom_abend_kommt_nachts_nicht_noch_einmal(nacht):
    n = nacht()
    n.trump(CHINA, vor=5)
    n.engine.zustand["trump"] = [n.da[0].spur]  # das System hat ihn noch selbst gemeldet
    assert n.runde() == []
    m = nacht()
    m.trump("Happy Birthday to a GREAT American!")
    m.trump("I will be making a major announcement on TARIFFS tomorrow at 2:00 P.M. in the Oval Office!")
    assert m.runde() == [], "Grüße und Ankündigungen von Auftritten sind kein Grund, jemanden zu wecken"


def test_wer_keinen_trump_alarm_will_bekommt_auch_nachts_keinen(nacht):
    n = nacht()
    n.engine.app = SimpleNamespace(abos={"a": {"aus": ["trump"]}, "b": {"aus": []}}, fragen=lambda: [], senden=lambda m: None)
    n.trump(CHINA)
    n.runde()
    assert list(n.engine.nachrichten[-1].ohne) == ["a"]
    n.presse(ANGRIFF, "Reuters", "CNBC")
    n.runde(15)
    assert not n.engine.nachrichten[-1].ohne, "Angriffe betreffen alle"


# ---------------------------------------------------------------- Nicht zu oft, nicht zu laut
def test_hoechstens_drei_klingeln_und_nachts_ist_keine_dringend(nacht):
    n = nacht(NACHT)
    for i, titel in enumerate((ANGRIFF, ZOLL, "Israel and Iran agree to ceasefire", "Moody's strips US of its last triple-A credit rating")):
        n.presse(titel, "Reuters", "CNBC", vor=1)
        assert len(n.runde(15)) == 1, titel
        m = n.engine.nachrichten[-1]
        assert m.leise == (i == 3) and not m.eilig
    n.b.zeit = NACHT.replace(hour=22, minute=30, day=10)
    n.da.clear()
    n.presse("China launches invasion of Taiwan", "Reuters", "CNBC", vor=1)
    assert len(n.runde()) == 1
    m = n.engine.nachrichten[-1]
    assert not m.leise and m.eilig, "am nächsten Abend wieder wie sonst"


def test_pause_gilt_auch_nachts(nacht):
    n = nacht()
    n.engine.zustand["pause"] = True
    n.presse(ANGRIFF, "Reuters", "CNBC")
    assert n.runde() == [] and any("Pause ist an" in z for z in n.b.protokoll)


def test_ein_ausfall_haelt_die_anderen_nicht_auf(nacht):
    n = nacht()
    n.presse(ANGRIFF, "Reuters", "CNBC")
    n.wache._immer.insert(0, Quelle("Kaputt", 60, lambda: 1 / 0))
    assert len(n.runde()) == 1 and any("nicht erreicht: Kaputt (ZeroDivisionError)" in z for z in n.b.protokoll)


def test_alles_gemerkte_passt_in_den_zustand(nacht):
    n = nacht(NACHT)
    n.trump(CHINA)
    n.presse(ANGRIFF, "Reuters", "CNBC")
    assert len(n.runde()) == 2
    n.engine.speichern()
    neu = live_engine.LiveEngine(n.b.cfg, senden=n.b.texte.append, log=lambda t: None)
    assert neu.zustand["wache"] == json.loads(json.dumps(n.z)) and neu.zustand["wache"]["gesagt"].keys() >= {"_MARKT|Zölle", "_MARKT|Krieg und Angriffe"}
    n.wache, n.engine = Wache(n.b.cfg, neu, [Quelle("Test", 60, lambda: list(n.da))]), neu
    assert n.runde(15) == [], "der nächste Lauf auf GitHub ist ein anderer Rechner und weiß trotzdem Bescheid"


def test_am_naechsten_morgen_weiss_das_system_davon(nacht):
    n = nacht(NACHT)
    n.presse(ANGRIFF, "Reuters", "CNBC")
    n.runde()
    assert [(x["symbol"], x["klasse"]) for x in n.engine.zustand["news_gesendet"]] == [("_MARKT", "Krieg und Angriffe")]


# ---------------------------------------------------------------- Der Nasdaq-Future
def future(b, preis: float, alt_minuten: float = 11) -> None:
    """Der Future läuft fast rund um die Uhr: bis zum US-Schluss 100 Punkte, danach `preis`."""
    ende = (b.zeit - timedelta(minutes=alt_minuten)).astimezone(NEW_YORK)
    index = pd.date_range(end=pd.Timestamp(ende).floor("5min"), periods=600, freq="5min")
    schluss = pd.Timestamp(wache.letzter_us_schluss(b.zeit)).tz_convert(NEW_YORK)
    df = pd.DataFrame({k: [100.0 if t < schluss else preis for t in index] for k in ("open", "high", "low", "close")}, index=index).assign(volume=1.0)
    b.engine._kerzen = lambda symbol, jetzt: (df, {})


def test_der_nasdaq_stuerzt_nachts_ab(nacht):
    n = nacht(NACHT)
    n.presse(ZOLL, "Reuters")  # ein Haus allein reicht nicht für eine eigene Meldung, aber als möglicher Grund
    future(n.b, 97.0)
    text, = n.runde()
    assert text.split("\n") == ["📉 Nasdaq-Future −3,0 % seit Börsenschluss", "Er läuft auch nachts und zeigt, wo die US-Börse gerade öffnen würde.",
                                f"Möglicher Grund: „{ZOLL}“ (Reuters, vor 10 Min)", "Kaufen und verkaufen kannst du wieder heute ab 8 Uhr, die US-Börse öffnet um 15:30 Uhr."]
    future(n.b, 96.0)
    assert n.runde(15) == [], "ein bisschen mehr ist keine neue Nachricht"
    future(n.b, 93.9)
    assert n.runde(15)[0].startswith("📉 Nasdaq-Future −6,1 %"), "das Doppelte schon"
    future(n.b, 102.5)
    assert n.runde(15)[0].startswith("📈 Nasdaq-Future +2,5 %"), "die Wende auch"


@pytest.mark.parametrize("start, preis, alt", [(NACHT, 98.5, 11), (NACHT, 90.0, 60), (SAMSTAG, 90.0, 11)])
def test_kleine_bewegungen_und_alte_kurse_zaehlen_nicht(nacht, start, preis, alt):
    n = nacht(start)
    future(n.b, preis, alt)
    assert n.runde() == []


# ---------------------------------------------------------------- Was nebenbei mitläuft
def test_am_wochenende_bleibt_die_startseite_frisch(nacht, monkeypatch):
    n, da = nacht(datetime(2026, 12, 12, 7, 45, tzinfo=BERLIN)), []
    n.engine.app = SimpleNamespace(abos={}, fragen=lambda: [], senden=lambda m: None, verlauf=lambda e, i: True, stand=lambda d: da.append((n.b.zeit, d)))

    class Speicher:
        def __init__(self, symbole, log, strom):
            assert "NVDA" in symbole and "QQQ" in symbole and not strom

        def aktualisieren(self):
            return n.b.zeit.hour != 8  # um 8 Uhr antwortet Yahoo gerade nicht

        def lange_laden(self):
            pass

    monkeypatch.setattr(wache, "Kursspeicher", Speicher)
    monkeypatch.setattr(wache, "speicher_aktivieren", lambda e, s: None)
    monkeypatch.setattr(n.engine, "_aktie_nachricht", lambda s, j: SimpleNamespace(chart=None))
    for _ in range(40):  # Samstag 7:45 Uhr bis Sonntag 22:45 Uhr
        n.runde(60)
    assert [f"{t:%a %H:%M}" for t, _ in da] == ["Sat 09:45", "Sat 19:45", "Sun 09:45", "Sun 19:45"] and all(d["aus"] == 1 for _, d in da)
    n.b.zeit = datetime(2026, 12, 13, 20, 0, tzinfo=BERLIN)
    n.runde()
    monkeypatch.setattr(wache, "FORM", wache.FORM + 1)  # neue Fassung: gleich noch einmal, sonst fehlte das Neue bis zum nächsten Morgen
    n.runde(1)
    n.runde(1)
    assert [f"{t:%H:%M}" for t, _ in da[4:]] == ["20:01"]
    m = nacht(NACHT.replace(hour=23))
    m.engine.app = SimpleNamespace(abos={}, fragen=lambda: [], senden=lambda m: None, stand=lambda d: 1 / 0)
    m.runde()


def test_die_wache_merkt_sich_warum_sich_etwas_bewegt(nacht):
    """Was nachts passiert, erklärt am Morgen die Vorbörse. Auch das, was für ein Klingeln zu klein ist."""
    n = nacht()
    n.presse("Nvidia shares fall after Google unveils cheaper AI chip")
    assert n.runde() == []
    assert [(x["s"], x["e"], x["r"] < 0) for x in n.engine.zustand["gruende"]] == [("NVDA", 1, True)]


def test_die_wache_legt_die_frische_statistik_hin(nacht, monkeypatch):
    """Gerechnet wird am Sonntag um 10:17 Uhr, wenn das System schläft. Die nächste Wache bringt das Ergebnis in die App."""
    n, da = nacht(datetime(2026, 12, 13, 10, 0, tzinfo=BERLIN)), []
    n.engine.app = SimpleNamespace(abos={}, fragen=lambda: [], stand=lambda d: None, verlauf=lambda e, i: True, statistik=lambda d: da.append((n.b.zeit, d["t"])) or True)
    monkeypatch.setattr(n.wache, "_startseite", lambda jetzt: None)
    n.runde()
    assert da == []
    monkeypatch.setattr(statistik, "gespeichert", lambda: {"t": 7, "bis": "2026-12-11", "aktien": {}})
    for _ in range(4):
        n.runde(40)
    assert [(f"{t:%H:%M}", nr) for t, nr in da] == [("10:40", 7)] and n.engine.zustand["statistik"][0] == 7


def test_ein_umzug_waehrend_der_wache_geht_nicht_verloren(nacht, monkeypatch):
    """Wer am Wochenende die Mitteilungen neu einschaltet, bekommt eine neue Kennung. Seine Käufe ziehen mit."""
    n, da = nacht(), []
    monkeypatch.setattr(n.engine, "_umziehen", lambda alt, neu: da.append((alt, neu)))
    n.engine.app = SimpleNamespace(abos={}, fragen=lambda: [{"name": "umzug", "arg": "alt", "von": "neu"}, {"name": "jetzt", "arg": "", "von": "neu"}], stand=lambda d: None,
                                   verlauf=lambda e, i: True)
    monkeypatch.setattr(n.wache, "_startseite", lambda jetzt: None)
    n.runde()
    assert da == [("alt", "neu")]


# ---------------------------------------------------------------- Wann sie läuft
def test_wer_nachts_startet_sieht_nur_einmal_nach(monkeypatch):
    zeit, ablauf = [None], []

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return zeit[0]

    monkeypatch.setattr(live, "datetime", Uhr)
    monkeypatch.setattr(live, "lade_config", lambda pfad: {"live": {"intervall_minuten": 1}})
    monkeypatch.setattr(live, "LiveEngine", lambda cfg: SimpleNamespace(ki=SimpleNamespace(hinweis=""), setze_fokus=lambda *a, **k: None, speichern=lambda: None))
    monkeypatch.setattr(live, "status_zeile", lambda cfg, engine: "")
    monkeypatch.setattr(live, "wachen", lambda cfg, engine, rest=lambda: 0: ablauf.append(f"Wache {rest() / 60:.0f}"))
    monkeypatch.setattr(live, "live_dienste", lambda cfg, engine: None)
    monkeypatch.setattr(live, "dienste_beenden", lambda engine: ablauf.append("Ende"))
    monkeypatch.setattr(live, "dauerlauf", lambda *a, **k: ablauf.append("Dauerlauf") or 0)

    def start(tag, h, m, *mehr):
        ablauf.clear()
        zeit[0] = um(h, m, tag=tag)
        assert live.main(["--dauer-minuten", "115", *mehr]) == 0
        return list(ablauf)

    for tag, h, m in ((9, 22, 20), (9, 23, 50), (10, 1, 10), (10, 3, 29), (12, 0, 5), (12, 7, 0), (12, 15, 0), (13, 18, 0), (14, 2, 0)):
        assert start(tag, h, m) == ["Wache 0", "Ende"], f"{tag}.12. {h}:{m:02d}"
    assert start(9, 14, 0) == ["Dauerlauf"] and start(9, 22, 19) == ["Dauerlauf"] and start(9, 6, 16) == ["Dauerlauf"]
    assert start(9, 3, 35) == ["Wache 160", "Dauerlauf"], "wartet auf den Beginn und passt solange auf"
    assert start(12, 15, 0, "--jetzt") == ["Dauerlauf"] and start(12, 15, 0, "--fokus", "META") == ["Dauerlauf"], "von Hand gewünscht geht vor"


def test_wer_wartet_sieht_alle_zehn_minuten_nach(monkeypatch):
    zeit, runden, protokoll, gesichert = [um(3, 40)], [], [], []
    engine = SimpleNamespace(app=None, log=protokoll.append, speichern=lambda: gesichert.append(1))

    class Immer:
        def __init__(self, cfg, e):
            pass

        def runde(self, uhr, schlafen):
            runden.append(f"{uhr():%H:%M}")
            schlafen(20)
            if len(runden) == 2:
                raise ValueError("kaputt")

    monkeypatch.setattr(wache, "Wache", Immer)
    monkeypatch.setattr(live, "_app_starten", lambda cfg, e: None)
    live.wachen({}, engine, lambda: (um(6, 15) - zeit[0]).total_seconds(), lambda: zeit[0], lambda s: zeit.__setitem__(0, zeit[0] + timedelta(seconds=s)))
    assert runden[:3] == ["03:40", "03:50", "04:00"] and len(runden) == 16 == len(gesichert) and f"{zeit[0]:%H:%M:%S}" == "06:15:00"
    assert protokoll == ["Wache: ValueError: kaputt"], "ein Fehler steht im Protokoll und hält nichts auf"
    live.wachen({}, engine, uhr=lambda: zeit[0], schlafen=lambda s: None)
    assert len(runden) == 17


def test_die_app_wird_nur_einmal_gestartet(monkeypatch):
    engine = SimpleNamespace(app="läuft schon")
    monkeypatch.setattr(live, "ntfy_thema", lambda cfg: 1 / 0)
    live._app_starten({}, engine)
    assert engine.app == "läuft schon"


def test_zeitplan_der_wache():
    """GitHub startet jeden geplanten Lauf, aber 35 bis 55 Minuten zu spät. Trotzdem sieht außerhalb der Handelszeit in jeder halben Stunde jemand nach."""
    plan = yaml.safe_load((Path(__file__).parents[1] / ".github/workflows/signale.yml").read_text(encoding="utf-8"))
    zeiten = [e["cron"].split() for e in plan[True]["schedule"] if e["cron"].startswith("7,22,37,52")]

    def werte(feld: str, alle: int) -> set[int]:
        teile = [t.split("-") for t in feld.split(",")] if feld != "*" else [["0", str(alle)]]
        return {i for t in teile for i in range(int(t[0]), int(t[-1]) + 1)}

    for montag in (date(2026, 12, 14), date(2026, 7, 6)):  # Winter und Sommer
        starts = sorted(datetime(t.year, t.month, t.day, h, m, tzinfo=timezone.utc) + timedelta(minutes=spaet) for tage in range(-1, 9) for t in [montag + timedelta(days=tage)]
                        for minuten, stunden, _, _, woche in zeiten if (t.weekday() + 1) % 7 in werte(woche, 6)
                        for h in werte(stunden, 23) for m in werte(minuten, 59) for spaet in (35, 55))
        zeit = datetime(montag.year, montag.month, montag.day, tzinfo=BERLIN)
        while zeit < datetime(montag.year, montag.month, montag.day, tzinfo=BERLIN) + timedelta(days=7):
            if live.nur_wache(zeit):
                davor = max(s for s in starts if s <= zeit)
                assert zeit - davor <= timedelta(minutes=30) or live.handelszeit(zeit - timedelta(minutes=60)), f"{zeit:%a %d.%m. %H:%M}: der letzte war um {davor.astimezone(BERLIN):%H:%M} da"
            zeit += timedelta(minutes=5)
