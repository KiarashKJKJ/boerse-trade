"""„Börsenstart live“: was das System der App dafür schickt (Zeiten, Eröffnungskurse, die Meldung 15 Minuten vorher). Kein Netz, Kurse künstlich."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import test_sofort
from hilfen import BERLIN
from signal_system.live_logik import us_handelstag

buehne, um = test_sofort.buehne, test_sofort.um


@pytest.mark.parametrize("jetzt, auf, zu", [
    ("2026-12-28 07:00", "2026-12-28 15:30", "2026-12-28 22:00"),  # morgens
    ("2026-12-28 15:29", "2026-12-28 15:30", "2026-12-28 22:00"),
    ("2026-12-28 18:00", "2026-12-28 15:30", "2026-12-28 22:00"),  # mittendrin: der laufende
    ("2026-12-28 22:00", "2026-12-29 15:30", "2026-12-29 22:00"),  # genau bei Schluss: schon der nächste
    ("2026-12-25 12:00", "2026-12-28 15:30", "2026-12-28 22:00"),  # Weihnachten, dann Wochenende
    ("2026-12-31 23:00", "2027-01-04 15:30", "2027-01-04 22:00"),  # Neujahr und Wochenende, über den Jahreswechsel
    ("2026-11-27 10:00", "2026-11-27 15:30", "2026-11-27 19:00"),  # nach Thanksgiving nur bis 19 Uhr
    ("2026-11-27 19:30", "2026-11-30 15:30", "2026-11-30 22:00"),
    ("2026-10-27 09:00", "2026-10-27 14:30", "2026-10-27 21:00"),  # hier schon Winterzeit, in New York noch nicht
    ("2026-12-29 01:30", "2026-12-29 15:30", "2026-12-29 22:00"),  # nachts, in New York ist noch der Vortag
])
def test_welcher_us_handelstag_laeuft_oder_kommt(jetzt, auf, zu):
    zeit = lambda t: datetime.fromisoformat(t).replace(tzinfo=BERLIN)  # noqa: E731
    beginn, ende = us_handelstag(zeit(jetzt))
    assert (beginn, ende) == (zeit(auf), zeit(zu))
    assert us_handelstag(zeit(jetzt).astimezone(timezone.utc)) == (beginn, ende), "egal, in welcher Zeitzone man fragt"


def test_die_app_bekommt_zeiten_und_eroeffnungskurse(buehne):
    b = buehne(um(15, 20))
    stand = b.engine.stand_daten(b.zeit)
    assert stand["ph"] == "vor" and stand["bz"] == [int(um(15, 30).timestamp()), int(um(16, 0).timestamp()), int(um(22, 0).timestamp())]
    assert len(stand["w"]) == 5 and not any("o" in w for w in stand["w"]), "vor dem Start gibt es noch keinen"
    # Um 15:30 ziehen zwei Aktien los
    b.zeit = um(15, 30)
    b.weiter(60, NVDA=101.0, META=99.0)
    b.engine._stand_sofort = False
    stand = b.engine.stand_daten(b.zeit)
    assert stand["ph"] == "offen" and not any("o" in w for w in stand["w"]), "in den ersten zwei Minuten sind sie noch unsicher"
    b.weiter(64, NVDA=101.4)
    b.speicher.aktualisieren(0)  # die übrigen kommen mit der regelmäßigen Abfrage
    stand = b.engine.stand_daten(b.zeit)
    kurse = {w["s"]: (w.get("o"), w["k"]) for w in stand["w"]}
    assert set(kurse) == set(test_sofort.AKTIEN) and all(o and abs(o - 100) < 0.2 for o, _ in kurse.values()), kurse
    assert kurse["NVDA"][1] == 101.4 and kurse["META"][1] == 99.0
    assert b.engine.stand_daten(um(21, 59))["bz"] == stand["bz"] and b.engine.stand_daten(um(22, 1))["bz"][0] == int(um(15, 30, tag=10).timestamp())


def test_eroeffnungskurse_kommen_sofort_und_bis_alle_da_sind(buehne, monkeypatch):
    """Zwei Minuten nach dem Start geht der Stand außer der Reihe raus, und noch einmal, solange eine Aktie keinen Eröffnungskurs hat."""
    b = buehne(um(15, 28))
    e = b.engine
    b.weiter(200, NVDA=100.5)
    assert "us|kurse" not in e.zustand["gewarnt"] and not e._stand_sofort
    b.weiter(60, NVDA=100.6)
    assert e.zustand["gewarnt"].count("us|kurse") == 1 and e._stand_sofort
    e._stand_sofort = False
    b.weiter(20, NVDA=100.7)
    assert not e._stand_sofort, "nur einmal"
    b.speicher.aktualisieren(0)
    e.stand_daten(b.zeit)
    assert not e._stand_sofort, "alle sind da"
    echt = e._intraday
    monkeypatch.setattr(e, "_intraday", lambda s, jetzt: None if s == "TSLA" else echt(s, jetzt))
    assert [w["s"] for w in e.stand_daten(b.zeit)["w"] if "o" not in w] == ["TSLA"] and e._stand_sofort
    e._stand_sofort = False
    e.stand_daten(um(15, 36))
    assert not e._stand_sofort, "irgendwann ist Schluss: Dann gilt der normale Takt"


def test_die_meldungen_zum_start_fuehren_zum_countdown(buehne):
    b = buehne(um(15, 14))
    assert not [t for t in b.weiter(56, NVDA=102.5) if t.startswith("🇺🇸")], "nicht früher als 15 Minuten vorher"
    b.weiter(12, NVDA=102.5)
    n = b.engine.nachrichten[-1]
    assert n.titel == "🇺🇸 Um 15:30 startet die US-Börse: Nvidia +2,5 %" and n.art == "start"
    assert n.daten == {"bz": [int(um(h, m).timestamp()) for h, m in ((15, 30), (16, 0), (22, 0))]}
    assert n.fuer_app()["d"] == n.daten, "in der App steht es unter „d“"
    b.weiter(120)
    assert sum(t.startswith("🇺🇸 Um 15:30") for t in b.texte) == 1, "nur einmal"
    b.zeit = um(15, 30)
    b.weiter(60, NVDA=103.0, AAPL=99.0)
    b.speicher.aktualisieren(0)
    b.weiter(40, NVDA=103.0, AAPL=99.0)
    start = [x for x in b.engine.nachrichten if x.titel.startswith("🇺🇸 US-Start")]
    assert len(start) == 1 and start[0].daten == n.daten


def test_ruhig_vor_dem_start(buehne):
    b = buehne(um(15, 16))
    b.weiter(8)
    assert b.engine.nachrichten[-1].titel == "🇺🇸 Um 15:30 startet die US-Börse: vorbörslich bisher ruhig"


def test_am_feiertag_kommt_nichts(buehne):
    b = buehne(um(15, 20, tag=25))
    b.weiter(12)
    assert not [t for t in b.texte if "startet die US-Börse" in t]
    assert b.engine.stand_daten(b.zeit)["bz"][0] == int((um(15, 30, tag=25) + timedelta(days=3)).timestamp())
