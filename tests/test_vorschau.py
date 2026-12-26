"""Sonntags-Vorschau: Was steht drin, wann geht sie raus, und kommt sie wirklich nur einmal? (ausgedachte Termine und Kurse)"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

import live
from signal_system import eilnews, push, vorschau
from signal_system.app_kanal import push_inhalt
from signal_system.config import lade_config
from signal_system.data import KeineDaten
from signal_system.kalender import BERLIN, Kalender, Termin
from signal_system.live_engine import LiveEngine
from signal_system.nachricht import Nachricht
from signal_system.news import Meldung

SONNTAG = datetime(2026, 12, 27, 18, 0, tzinfo=BERLIN)
CFG = lade_config()


def termin(tag: str, titel: str = "", um: str = "", symbol: str | None = None, **mehr) -> Termin:
    zeit = datetime.fromisoformat(f"{tag}T{um}:00").replace(tzinfo=BERLIN).isoformat() if um else None
    return Termin(tag, "zahlen" if symbol else "makro", titel or "Quartalszahlen", symbol, zeit=zeit, land="" if symbol else "USD", **mehr)


def text_fuer(jetzt: datetime, *termine: Termin, bewegung=None, nachrichten=()) -> Nachricht:
    return vorschau.bauen(Kalender(list(termine), "x", []), CFG, jetzt, bewegung or {}, list(nachrichten))


def test_der_montag_der_woche():
    for tag, montag in ((date(2026, 12, 26), date(2026, 12, 28)), (date(2026, 12, 27), date(2026, 12, 28)), (date(2026, 12, 28), date(2026, 12, 28)),
                        (date(2026, 12, 29), date(2027, 1, 4))):
        assert vorschau.naechster_montag(tag) == montag


def test_woche_zwischen_den_jahren():
    """Wenig Termine, dafür andere Handelszeiten: Das Wichtigste steht im ersten Satz."""
    n = text_fuer(SONNTAG, termin("2026-12-30", "USA: Erstanträge auf Arbeitslosenhilfe", "14:30"), termin("2026-12-30", "USA: Fed-Protokoll", "20:00"),
                  termin("2027-01-14", symbol="JPM", zusatz="vor Börsenstart"), termin("2027-01-21", symbol="NFLX"))
    zeilen = n.text.split("\n")
    assert zeilen[0] == "🗓 Deine Börsenwoche vom 28.12. bis 01.01."
    assert zeilen[1] == ("In Trade Republic kannst du wahrscheinlich nur bis Mittwoch, 14 Uhr, handeln. Die US-Börse hat am Freitag zu (Neujahr). "
                         "Keine deiner Aktien legt Quartalszahlen vor. Als Nächstes JPMorgan am Do 14.01.")
    assert zeilen[2:] == ["", "Mi 30.12.: ⚠️ Trade Republic wohl nur bis 14 Uhr · 14:30 Erstanträge auf Arbeitslosenhilfe · 20:00 Fed-Protokoll",
                          "Do 31.12.: ⚠️ Trade Republic wohl zu", "Fr 01.01.: ⚠️ Börsen geschlossen"]
    assert n.art == "bericht" and n.liste is None
    assert n.daten["w"] == "2026-12-28" and {z["d"] for z in n.daten["k"]} == {"2026-12-30", "2026-12-31", "2027-01-01"}
    assert not any("x" in z for z in n.daten["k"])


def test_woche_mit_fed_und_quartalszahlen():
    n = text_fuer(datetime(2027, 1, 24, 18, 0, tzinfo=BERLIN), termin("2027-01-29", "USA: Kerninflation (PCE)", "14:30"), termin("2027-01-27", "USA: Fed-Zinsentscheid", "20:00"),
                  *(termin("2027-01-27", symbol=s, geschaetzt=True) for s in ("META", "MSFT", "TSLA")), termin("2027-01-28", symbol="AAPL", geschaetzt=True))
    assert n.inhalt.split("\n")[0] == ("Wichtigster Termin für alle Aktien: Fed-Zinsentscheid am Mittwoch um 20:00. "
                                       "Quartalszahlen kommen voraussichtlich am Mittwoch von Meta, Microsoft und Tesla und am Donnerstag von Apple.")
    assert "Mi 27.01.: Zahlen von Meta, Microsoft und Tesla (voraussichtlich) · 20:00 Fed-Zinsentscheid" in n.text
    assert "Mo 25.01." not in n.text  # an einem ruhigen Tag steht nichts


def test_feiertage_in_den_usa_und_hier():
    danksagung = text_fuer(datetime(2026, 11, 22, 18, 0, tzinfo=BERLIN)).inhalt
    assert "Die US-Börse hat am Donnerstag zu (Thanksgiving). Die US-Börse schließt am Freitag schon um 19 Uhr." in danksagung
    ostern = text_fuer(datetime(2027, 3, 28, 18, 0, tzinfo=BERLIN)).inhalt
    assert ostern.startswith("Trade Republic hat am Montag wahrscheinlich zu (Ostermontag).")
    karfreitag = text_fuer(datetime(2027, 3, 21, 18, 0, tzinfo=BERLIN)).inhalt
    assert karfreitag.startswith("In Trade Republic kannst du wahrscheinlich nur bis Donnerstag handeln. Die US-Börse hat am Freitag zu (Karfreitag).")
    assert text_fuer(datetime(2027, 2, 21, 18, 0, tzinfo=BERLIN)).inhalt == ""  # eine ganz gewöhnliche Woche, und kein Termin war zu bekommen


def test_letzte_woche_und_nachrichten_stehen_darunter():
    bewegung = {"NVDA": .031, "MU": .061, "TSLA": -.048, "AAPL": 0.0, "AMD": .012, "^GSPC": .008, "^IXIC": .012}
    n = text_fuer(SONNTAG, bewegung=bewegung, nachrichten=["📈 Nvidia: Probe (Reuters, Sa)"])
    ende = n.text.split("\n\n")
    assert ende[-2] == "📊 Letzte Woche: S&P 500 +0,8 %, Nasdaq +1,2 %\nStark: Micron +6,1 %, Nvidia +3,1 %, AMD +1,2 %\nSchwach: Tesla −4,8 %"
    assert ende[-1] == "📰 Seit Börsenschluss:\n📈 Nvidia: Probe (Reuters, Sa)"
    titel, stand, werte, oben = n.liste
    assert (titel, stand, werte[0], len(werte), oben[0]) == ("Letzte Woche", "21.12. bis 25.12.", ("Micron", .061), 5, ("S&P 500", .008))
    assert n.bild[:4] == b"\x89PNG"


def test_eine_volle_woche_passt_in_eine_mitteilung():
    jetzt = datetime(2027, 1, 24, 18, 0, tzinfo=BERLIN)
    tage = [f"2027-01-{t}" for t in range(25, 30)]
    termine = [termin(tag, f"USA: Termin Nummer {i} mit einem ziemlich langen Namen", um) for tag in tage for i, um in enumerate(("14:30", "15:45", "16:00", "16:30", "19:00", "20:00"))]
    termine += [termin(tage[i % 5], symbol=a["symbol"], geschaetzt=True) for i, a in enumerate(CFG["watchlist"])]
    n = text_fuer(jetzt, *termine, bewegung={a["symbol"]: .01 for a in CFG["watchlist"]}, nachrichten=["📈 Nvidia: " + "lange Schlagzeile " * 9] * 4)
    assert "und 2 weitere" in n.text and "Termin Nummer 5" not in n.text  # mehr als vier an einem Tag liest niemand
    inhalt = push_inhalt(n, "https://beispiel.de/app/")
    daten = json.loads(inhalt)["notification"]["data"]
    assert len(inhalt) <= push.PUSH_GRENZE and daten["d"] == {"w": "2027-01-25"} and daten["k"] == 1  # den Plan holt sich die App nach
    kurz = json.loads(push_inhalt(text_fuer(SONNTAG), "https://beispiel.de/app/"))["notification"]["data"]
    assert len(kurz["d"]["k"]) == 3 and "k" not in kurz  # sonst ist er gleich dabei


def test_wochenergebnis_zaehlt_ab_dem_letzten_schluss_der_vorwoche():
    def laden(symbol, zeitraum):
        if symbol == "WEG":
            raise KeineDaten("nichts da")
        tage = pd.to_datetime(["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"])  # am 25. war zu
        return pd.DataFrame({"close": [90.0, 100.0, 101.0, 99.0, 104.0, 110.0]}, index=tage)
    assert vorschau.letzte_woche(["NVDA", "WEG"], date(2026, 12, 28), laden) == {"NVDA": pytest.approx(0.10)}
    assert vorschau.letzte_woche(["NVDA"], date(2027, 1, 4), lambda s, z: laden(s, z)) == {}  # in der Woche davor kein einziger Kurs


def test_nachrichten_seit_boersenschluss(monkeypatch):
    """Nur Wichtiges, jede Aktie einmal, und nichts von vor dem letzten US-Schluss (hier Heiligabend, 19 Uhr)."""
    def m(titel, tag, stunde, quelle="Reuters"):
        return Meldung(titel, "https://beispiel.de", quelle, datetime(2026, 12, tag, stunde, tzinfo=timezone.utc))
    alle = [m("Nvidia raises full-year revenue forecast above estimates", 26, 10), m("Nvidia lifts annual revenue outlook again, shares seen higher", 26, 12),
            m("Tesla recalls 500,000 vehicles over steering defect", 25, 20), m("Apple cuts quarterly revenue forecast", 24, 9), m("Microsoft opens new office in Oslo", 26, 9)]
    monkeypatch.setattr(eilnews, "quellen_aus_config", lambda cfg: [eilnews.Quelle("Probe", 60, lambda: alle)])
    monkeypatch.setattr(eilnews, "rueckblick_quellen", lambda aktien, stunden: [])
    zeilen = vorschau.seit_boersenschluss(CFG, SONNTAG)
    assert [z.split(":")[0] for z in zeilen] == ["📈 Nvidia, Prognose erhöht", "📉 Tesla, Panne, Rückruf oder Hackerangriff"]
    assert "(Reuters, Sa)" in zeilen[0] and "(Reuters, Fr)" in zeilen[1] and "Oslo" not in str(zeilen) and "Apple" not in str(zeilen)


def test_ein_ausfall_haelt_die_meldung_nicht_auf(monkeypatch):
    protokoll = []
    monkeypatch.setattr(vorschau, "lade_kalender", lambda cfg, jetzt, hinweise: Kalender([termin("2026-12-30", "USA: Fed-Protokoll", "20:00")], "x", []))
    for name in ("letzte_woche", "seit_boersenschluss"):
        monkeypatch.setattr(vorschau, name, lambda *a, **k: 1 / 0)
    monkeypatch.setattr(vorschau.spruenge, "lade", lambda *a, **k: 1 / 0)
    n, termine = vorschau.erstellen(CFG, SONNTAG, None, protokoll.append)
    assert "20:00 Fed-Protokoll" in n.text and "Letzte Woche" not in n.text and "Seit Börsenschluss" not in n.text
    assert len(protokoll) == 3 and any(z["n"] == "Fed-Protokoll" for z in termine["k"])


# ---------------------------------------------------------------- Der Lauf am Sonntag
class App:
    """Steht für den Weg zu den Handys: merkt sich, was in welcher Reihenfolge passiert."""
    def __init__(self, ablauf):
        self.ablauf = ablauf

    def fragen(self):
        self.ablauf.append("anmeldungen")
        return []

    def kalender(self, daten):
        self.ablauf.append("kalender")
        return True

    def senden(self, n):
        self.ablauf.append(f"meldung {n.titel}")

    def beenden(self):
        self.ablauf.append("ende")


@pytest.fixture
def lauf(monkeypatch, tmp_path):
    """lauf(Beginn) → (Uhrzeit am Ende, Ablauf)"""
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    ablauf: list[str] = []
    monkeypatch.setattr(live, "_app_starten", lambda cfg, engine: setattr(engine, "app", App(ablauf)) or ablauf.append("app an"))
    monkeypatch.setattr(vorschau, "erstellen", lambda cfg, jetzt, signale, log: (ablauf.append(f"nachgesehen {jetzt:%H:%M}") or text_fuer(jetzt), {}))

    def wachen(cfg, engine, rest, uhr, schlafen):
        ablauf.append(f"Wache ab {uhr():%H:%M}")
        while rest() > 0:
            schlafen(rest())
    monkeypatch.setattr(live, "wachen", wachen)

    def starten(beginn: datetime):
        ablauf.clear()
        zeit = [beginn]
        assert live.vorschau(CFG, LiveEngine(CFG, log=lambda t: None), uhr=lambda: zeit[0], schlafen=lambda s: zeit.__setitem__(0, zeit[0] + timedelta(seconds=s))) == 0
        return zeit[0], list(ablauf)
    return starten


def test_der_erste_lauf_wartet_bis_18_uhr_und_die_spaeteren_schicken_nichts_mehr(lauf):
    ende, ablauf = lauf(datetime(2026, 12, 27, 16, 25, tzinfo=BERLIN))
    assert f"{ende:%H:%M:%S}" == "18:00:00"
    assert ablauf == ["Wache ab 16:25", "nachgesehen 17:57", "app an", "anmeldungen", "kalender", "meldung 🗓 Deine Börsenwoche vom 28.12. bis 01.01.", "ende"]
    for stunde in (18, 19, 20):
        assert lauf(datetime(2026, 12, 27, stunde, 26, tzinfo=BERLIN))[1] == []
    assert len(lauf(datetime(2027, 1, 3, 17, 26, tzinfo=BERLIN))[1]) == 7  # nächste Woche wieder


@pytest.mark.parametrize("beginn, kommt", [
    (datetime(2026, 12, 27, 19, 40, tzinfo=BERLIN), True),   # alle Starts bis dahin fielen aus: dann gleich
    (datetime(2026, 12, 27, 22, 45, tzinfo=BERLIN), False),  # so spät klingelt nichts mehr
    (datetime(2026, 12, 28, 0, 20, tzinfo=BERLIN), False),   # nach Mitternacht erst recht nicht, und er steht dem Montag nicht im Weg
    (datetime(2026, 12, 26, 11, 0, tzinfo=BERLIN), True),    # von Hand am Samstag
    (datetime(2026, 12, 27, 10, 0, tzinfo=BERLIN), True),    # von Hand am Sonntagmorgen
])
def test_wann_sie_ohne_warten_kommt(lauf, beginn, kommt):
    ende, ablauf = lauf(beginn)
    assert bool(ablauf) is kommt and ende - beginn < timedelta(minutes=1)


def test_zeitplan_am_sonntag():
    """GitHub ist 35 bis 85 Minuten zu spät dran: Trotzdem wartet im Winter und im Sommer jemand auf 18 Uhr, und zwar nicht zu lange."""
    plan = yaml.safe_load((Path(__file__).parents[1] / ".github/workflows/signale.yml").read_text(encoding="utf-8"))
    cron = next(e["cron"] for e in plan[True]["schedule"] if e["cron"].endswith(" 0") and not e["cron"].startswith("17 9"))
    minute, stunden = cron.split()[:2]
    von, bis = map(int, stunden.split("-"))
    for tag in (datetime(2026, 12, 27, tzinfo=timezone.utc), datetime(2026, 7, 26, tzinfo=timezone.utc)):
        for spaet in (0, 35, 85):
            da = [(tag + timedelta(hours=h, minutes=int(minute) + spaet)).astimezone(BERLIN) for h in range(von, bis + 1)]
            erster = da[0]
            assert (14, 0) <= (erster.hour, erster.minute) < (18, 25) and da[-1].weekday() == 6 and (da[-1].hour, da[-1].minute) < (22, 30)
    schritte = {s.get("name", ""): s.get("if", "") for s in plan["jobs"]["lauf"]["steps"]}
    assert f"github.event.schedule == '{cron}'" in schritte["Sonntags-Vorschau"]
    assert "!endsWith(github.event.schedule, ' 0')" in schritte["Dauerlauf (Live-Kurse, Nachrichten, Signale)"]


def test_an_einem_sonntag_ist_die_meldung_auch_in_der_app(monkeypatch, tmp_path):
    """Der ganze Weg mit dem echten Versand: Das Handy bekommt den Wochenplan mit, die Startseite („Stand“) bleibt unberührt."""
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    da: list[Nachricht] = []
    app = SimpleNamespace(fragen=lambda: [], kalender=lambda d: True, senden=da.append, beenden=lambda: None)
    monkeypatch.setattr(live, "_app_starten", lambda cfg, engine: setattr(engine, "app", app))
    monkeypatch.setattr(vorschau, "erstellen", lambda cfg, jetzt, signale, log: (text_fuer(jetzt, termin("2026-12-30", "USA: Fed-Protokoll", "20:00")), {}))
    engine = LiveEngine(CFG, log=lambda t: None)
    live.vorschau(CFG, engine, uhr=lambda: SONNTAG, schlafen=lambda s: None)
    (n,) = da
    assert n.fuer_app()["d"]["w"] == "2026-12-28" and engine.zustand["vorschau"] == "2026-12-28"
    assert LiveEngine(CFG, log=lambda t: None).zustand["vorschau"] == "2026-12-28"  # auch der nächste Lauf weiß davon
