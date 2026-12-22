"""Zahlen direkt vom Amt: Seiten lesen, nur nach dem passenden Termin fragen."""
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
import yaml

from signal_system import amtlich, konjunktur, marktnews
from signal_system.eilnews import NewsTicker, Quelle, einordnen, quellen_aus_config
from signal_system.kalender import _makro_name
from signal_system.news import Meldung

FED = """<html><head><title>Federal Reserve Board - Federal Reserve issues FOMC statement</title><script>var a = "decided to raise";</script></head>
<body><h3>Federal Reserve issues FOMC statement</h3><p>In support of its goals and in light of the shift in the balance of risks, the Committee
decided to {was} percent. In considering the extent and timing of additional adjustments to the target range for the federal funds rate, the Committee
will carefully assess incoming data.</p></body></html>"""


class _Antwort:
    def __init__(self, status: int, seite: str = ""):
        self.status_code, self.content = status, seite.encode()

    def raise_for_status(self):
        if self.status_code >= 400:
            raise amtlich.requests.HTTPError(response=self)


@pytest.mark.parametrize("was, soll", [
    ("lower the target range for the federal funds rate by 1/4 percentage point to 3&#8209;1/2 to 3&#8209;3/4", "Fed senkt die Zinsen um 0,25 Punkte auf 3,50 bis 3,75 %"),
    ("maintain the target range for the federal funds rate at 3‑1/2 to 3‑3/4", "Fed lässt die Zinsen unverändert bei 3,50 bis 3,75 %"),
    ("raise the target range for the <a href='/x'>federal funds rate</a> by 1/2 percentage point to 4-1/4 to 4-1/2", "Fed erhöht die Zinsen um 0,50 Punkte auf 4,25 bis 4,50 %"),
])
def test_erklaerung_der_fed_wird_gelesen(monkeypatch, was, soll):
    gefragt = []
    monkeypatch.setattr(amtlich.requests, "get", lambda url, **k: gefragt.append(url) or _Antwort(200, FED.replace("{was}", was)))
    m, = amtlich.fed_entscheid(date(2027, 1, 27))
    assert gefragt == ["https://www.federalreserve.gov/newsevents/pressreleases/monetary20270127a.htm"]
    assert marktnews.zinsentscheid(m.titel) == soll and m.quelle == "US-Notenbank"
    e = einordnen(m, None)
    assert (e.klasse, e.wirkung) == ("Zinsentscheid", 3)


def test_vor_der_veroeffentlichung_kommt_nichts(monkeypatch):
    monkeypatch.setattr(amtlich.requests, "get", lambda url, **k: _Antwort(404))
    assert amtlich.fed_entscheid() == []
    monkeypatch.setattr(amtlich.requests, "get", lambda url, **k: _Antwort(200, "<html><body>Federal Reserve issues FOMC statement</body></html>"))
    assert amtlich.fed_entscheid() == [], "ohne den entscheidenden Satz lieber nichts"
    monkeypatch.setattr(amtlich.requests, "get", lambda url, **k: _Antwort(503))
    with pytest.raises(amtlich.requests.HTTPError):
        amtlich.fed_entscheid()


def test_amt_wird_nur_nach_dem_passenden_termin_gefragt():
    antworten = [[], [], [Meldung("Fed decided to maintain the target range", "l", "US-Notenbank", datetime.now(timezone.utc))]]
    q = Quelle("US-Notenbank", 3, lambda: antworten.pop(0), nur_bei="Zinsentscheid")
    t = NewsTicker([q], log=lambda t: None)
    jetzt = time.monotonic()
    assert not t._dran(q, jetzt + 100), "ohne Termin nie"
    t.alle_abfragen()
    assert len(antworten) == 3, "auch nicht beim Durchgang über alle Quellen"
    t.termin(0, "USA: Kerninflation (PCE) USA: Bruttoinlandsprodukt")
    assert not t._dran(q, jetzt + 5), "falscher Termin"
    t.termin(0, "Fed-Zinsentscheid Fed-Pressekonferenz")
    assert not t._dran(q, jetzt - 5) and t._dran(q, jetzt + 5) and not t._dran(q, jetzt + 300)
    t.abfragen(q)
    assert not t._dran(q, jetzt + 1) and t._dran(q, jetzt + 4), "die Seite fehlt noch: gleich noch einmal"
    t.abfragen(q)
    t.abfragen(q)
    assert [m.quelle for m in t.neue()] == ["US-Notenbank"] and not t._dran(q, jetzt + 30), "erledigt"


def test_amt_wird_gefragt_bis_zu_jedem_thema_etwas_da_ist():
    """PCE und BIP kommen im selben Moment, stehen aber vielleicht nicht im selben Moment im Feed."""
    pce, bip = (Meldung(t, t, "US-Statistikamt", datetime.now(timezone.utc)) for t in ("US core PCE m/m 0.4%", "US GDP q/q 4.4%"))
    antworten = [[pce], [pce, bip]]
    q = Quelle("US-Statistikamt", 4, lambda: antworten.pop(0), nur_bei="PCE|Bruttoinlandsprodukt")
    t = NewsTicker([q], log=lambda t: None)
    jetzt = time.monotonic()
    t.termin(0, "USA: Kerninflation (PCE) USA: Bruttoinlandsprodukt USA: Kerninflation (PCE)")
    t.abfragen(q)
    assert t._dran(q, jetzt + 6), "das BIP fehlt noch"
    t.abfragen(q)
    assert not t._dran(q, jetzt + 30), "beides da"
    assert [m.titel for m in t.neue()] == [pce.titel, bip.titel], "nichts doppelt"


def test_zweiter_termin_am_selben_tag():
    """BIP um 14:30, Inflation erst um 16:00: Was schon da war, zählt beim zweiten Termin nicht mit."""
    bip, pce = (Meldung(t, t, "US-Statistikamt", datetime.now(timezone.utc)) for t in ("US GDP q/q 4.4%", "US core PCE m/m 0.4%"))
    antworten = [[bip], [bip], [bip, pce]]
    q = Quelle("US-Statistikamt", 4, lambda: antworten.pop(0), nur_bei="PCE|Bruttoinlandsprodukt")
    t = NewsTicker([q], log=lambda t: None)
    jetzt = time.monotonic()
    t.termin(0, "USA: Bruttoinlandsprodukt")
    t.abfragen(q)
    assert not t._dran(q, jetzt + 30)
    t.termin(100, "USA: Kerninflation (PCE)")
    assert not t._dran(q, jetzt + 50), "noch nicht so weit"
    assert t._dran(q, jetzt + 101)
    t.abfragen(q)
    assert t._dran(q, jetzt + 110), "nur das alte BIP"
    t.abfragen(q)
    assert not t._dran(q, jetzt + 120)


def test_amt_steht_in_der_config():
    q, = quellen_aus_config({"news": {"schnelle_quellen": [{"name": "US-Notenbank", "amt": "fed", "nur_bei": "Zinsentscheid", "sekunden": 3}]}, "watchlist": []})
    assert q.holen is amtlich.fed_entscheid and q.nur_bei == "Zinsentscheid" and q.takt == 3


@pytest.mark.parametrize("termin, aemter", [
    ("Core PCE Price Index m/m", {"pce"}), ("Final GDP q/q", {"bip"}), ("Advance GDP q/q", {"bip"}), ("Core CPI m/m", {"inflation"}), ("CPI y/y", {"inflation"}),
    ("Non-Farm Employment Change", {"jobs"}), ("Core PPI m/m", {"erzeugerpreise"}), ("Retail Sales m/m", {"census"}), ("Durable Goods Orders m/m", {"census"}),
    ("Federal Funds Rate", {"fed"}), ("FOMC Statement", {"fed"}), ("FOMC Press Conference", set()), ("ISM Services PMI", set()), ("Unemployment Claims", set()),
])
def test_echte_config_fragt_zu_jedem_termin_das_richtige_amt(termin, aemter):
    """Vom Namen im Wirtschaftskalender bis zum Amt: Ein Tippfehler in einem Muster würde erst am großen Tag auffallen."""
    titel = _makro_name(termin, "USD")
    echte = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text(encoding="utf-8"))
    gefragt = [q for q in quellen_aus_config({"news": echte["news"], "watchlist": []}) if q.nur_bei and re.search(q.nur_bei, titel)]
    assert {name for name, holen in amtlich.QUELLEN.items() for q in gefragt if q.holen is holen} == aemter and len(gefragt) == len(aemter), titel


def _feed(*eintraege) -> str:
    return "<rss><channel>" + "".join(f"<item><title>{t}</title><link>https://amt.example/{i}</link><description><![CDATA[{d}]]></description><pubDate>{z}</pubDate></item>"
                                      for i, (t, z, d) in enumerate(eintraege)) + "</channel></rss>"


PCE = ("<p>Personal income increased $95.7 billion (0.4 percent at a monthly rate) in November.</p><p>From the preceding month, the PCE price index for November {alles}. "
       "Excluding food and energy, the PCE price index {kern}.</p> <p>From the same month one year ago, the PCE price index for November increased 2.7 percent. "
       "Excluding food and energy, the PCE price index increased 2.9 percent from one year ago.</p>")


@pytest.mark.parametrize("alles, kern, soll", [
    ("increased 0.3 percent", "also increased 0.4 percent", "US core PCE m/m 0.4%; US PCE m/m 0.3%; US core PCE y/y 2.9%; US PCE y/y 2.7%"),
    ("was unchanged", "increased 0.1 percent", "US core PCE m/m 0.1%; US PCE m/m 0.0%; US core PCE y/y 2.9%; US PCE y/y 2.7%"),
    ("decreased 0.1 percent, following an increase of 0.2 percent", "increased 0.2 percent", "US core PCE m/m 0.2%; US PCE m/m -0.1%; US core PCE y/y 2.9%; US PCE y/y 2.7%"),
    ("increased less than 0.1 percent", "increased 0.2 percent", "US core PCE m/m 0.2%; US PCE m/m 0.0%; US core PCE y/y 2.9%; US PCE y/y 2.7%"),
])
def test_inflation_lesen(alles, kern, soll):
    assert amtlich.pce_werte(amtlich.seitentext(PCE.format(alles=alles, kern=kern))) == soll


TAG, SEITE = date(2026, 12, 23), "https://www.bea.gov/news/2026/personal-income-and-outlays-november-2026"
BIP = "Real gross domestic product (GDP) increased at an annual rate of {} percent in the third quarter of 2026, according to the updated estimate released today."
UEBERSICHT = f"<h2>Gross Domestic Product</h2><p>{BIP}</p><ul><li>Current release: {{}}</li><li>Next release: January 28, 2027</li></ul>"
INFLATION = PCE.format(alles="increased 0.3 percent", kern="increased 0.4 percent")


@pytest.fixture
def bea(monkeypatch):
    """Die Seiten des BEA zum Nachbauen: Was hier nicht steht, gibt es noch nicht."""
    seiten, gefragt = {}, []

    def get(url, **k):
        gefragt.append(url)
        inhalt = seiten.get(url.split("?")[0], 404)
        return _Antwort(inhalt) if isinstance(inhalt, int) else _Antwort(200, inhalt)
    monkeypatch.setattr(amtlich.requests, "get", get)
    return seiten, gefragt


def _titel(meldungen: list[Meldung]) -> list[str]:
    return [m.titel for m in meldungen]


def test_bip_steht_im_feed_oder_auf_der_uebersicht(bea):
    seiten, gefragt = bea
    seiten[amtlich.BEA] = _feed(("Personal Income and Outlays, November 2026", "Wed, 23 Dec 2026 08:30:00 EST", "<p>Personal income increased $201.8 billion (0.7 percent at a monthly rate) in November.</p>"),
                                ("GDP by State, 2nd Quarter 2026", "Wed, 23 Dec 2026 10:00:00 -0500", "<p>Real gross domestic product (GDP) increased in 47 states, with the percent change ranging from 7.9 percent in Texas.</p>"),
                                ("GDP (Updated Estimate), 3rd Quarter 2026", "Wed, 23 Dec 2026 08:30:00 -0500", f"<p>{BIP.format('4.4')}</p>"),
                                ("GDP, (Second Estimate) and Corporate Profits, 3rd Quarter 2026", "Wed, 25 Nov 2026 08:30:00 -0500", f"<p>{BIP.format('4.3')}</p>"))
    m, = amtlich.bip(TAG)
    assert (m.titel, m.quelle, m.link) == ("US GDP q/q 4.4%", "US-Statistikamt", "https://amt.example/2") and gefragt == [amtlich.BEA], "mehr braucht es nicht"
    # Im Feed fehlt manche Veröffentlichung. Die Übersicht zeigt vor dem Termin noch die alte Zahl.
    for feed in (_feed(), "<html><p>Wartung</body>", 503):
        seiten[amtlich.BEA] = feed
        seiten[amtlich.BEA_BIP] = UEBERSICHT.format("4.3", "November 25, 2026")
        assert amtlich.bip(TAG) == [], "die Zahl vom letzten Mal"
        seiten[amtlich.BEA_BIP] = UEBERSICHT.format("4.4", "December 23, 2026")
        assert _titel(amtlich.bip(TAG)) == ["US GDP q/q 4.4%"], feed
    seiten[amtlich.BEA_BIP] = 503
    with pytest.raises(amtlich.requests.HTTPError):  # beide Wege fallen aus: Das soll im Protokoll stehen
        amtlich.bip(TAG)


def test_inflation_steht_auf_der_seite_der_veroeffentlichung(bea):
    seiten, gefragt = bea
    seiten[amtlich.BEA] = _feed()
    assert amtlich.pce(TAG) == [] and gefragt[0].startswith(SEITE + "?"), "noch nicht online"
    seiten[SEITE] = 403
    assert amtlich.pce(TAG) == [], "angelegt, aber noch gesperrt"
    seiten[SEITE] = f"<html><head><title>x</title></head><body>{INFLATION}</body></html>"
    gefragt.clear()
    m, = amtlich.pce(TAG)
    amtlich.pce(TAG)
    assert m.titel == "US core PCE m/m 0.4%; US PCE m/m 0.3%; US core PCE y/y 2.9%; US PCE y/y 2.7%" and (m.quelle, m.link) == ("US-Statistikamt", SEITE)
    assert len(set(gefragt)) == 2, "jedes Mal eine andere Adresse, sonst käme die Antwort aus dem Zwischenspeicher"
    # Heißt die Seite einmal anders, nennt der Feed die Adresse
    del seiten[SEITE]
    seiten[amtlich.BEA] = _feed(("Personal Income and Outlays, October and November 2026", "Wed, 23 Dec 2026 08:30:00 EST", "<p>Personal income increased.</p>"))
    seiten["https://amt.example/0"] = INFLATION
    assert _titel(amtlich.pce(TAG)) == [m.titel] and amtlich.pce(date(2026, 12, 24)) == []
    # Im Januar geht es um den Dezember des alten Jahres
    seiten.clear()
    seiten["https://www.bea.gov/news/2027/personal-income-and-outlays-december-2026"] = INFLATION
    assert _titel(amtlich.pce(date(2027, 1, 29))) == [m.titel]


def test_amtliche_werte_mit_prognose_aus_dem_kalender():
    prognosen = {"Kerninflation (PCE) zum Vormonat": ("0.2%", "0.3%"), "Wirtschaftswachstum (BIP, aufs Jahr gerechnet)": ("4.3%", "4.3%")}
    titel = (amtlich.pce_werte(amtlich.seitentext(INFLATION)), amtlich.bip_wert(BIP.format("4.4")))
    assert [z.text for t in titel for z in konjunktur.lesen(t, prognosen)] == [
        "Kerninflation (PCE) zum Vormonat: 0,4 %, erwartet 0,2 %, zuletzt 0,3 % → höher als erwartet",
        "Wirtschaftswachstum (BIP, aufs Jahr gerechnet): 4,4 %, erwartet 4,3 %, zuletzt 4,3 % → höher als erwartet"]


def test_unlesbarer_feed_faellt_auf(monkeypatch):
    monkeypatch.setattr(amtlich.requests, "get", lambda url, **k: _Antwort(200, "<html><p>Wartung</body>"))
    with pytest.raises(ValueError):
        amtlich.census_zahlen()


def _reihe(kennung: str, werte: dict) -> dict:
    return {"seriesID": kennung, "data": [{"year": str(jahr), "period": monat, "value": wert} for (jahr, monat), wert in werte.items()]}


REIHEN = [_reihe("CUSR0000SA0", {(2026, "M12"): "338.012", (2026, "M11"): "337.196"}), _reihe("CUUR0000SA0", {(2026, "M12"): "336.0", (2025, "M12"): "327.1", (2025, "M13"): "322.1"}),
          _reihe("CUSR0000SA0L1E", {(2026, "M12"): "340.4", (2026, "M11"): "340.5"}), _reihe("CUUR0000SA0L1E", {(2026, "M12"): "341.2", (2025, "M12"): "-"}),
          _reihe("CES0000000001", {(2026, "M12"): "159700", (2026, "M11"): "159805"}), _reihe("LNS14000000", {(2026, "M12"): "4.6"}),
          _reihe("CES0500000003", {(2026, "M12"): "38.11", (2026, "M11"): "38.02", (2025, "M12"): "36.9"})]


def test_inflation_und_jobs_vom_arbeitsministerium(monkeypatch):
    """Die Schnittstelle liefert nur Indexstände, gerechnet wird hier: zum Vormonat, zum Vorjahr, neue Stellen."""
    anfragen = []
    antwort = _Antwort(200)
    antwort.json = lambda: {"status": "REQUEST_SUCCEEDED", "Results": {"series": REIHEN}}
    monkeypatch.setattr(amtlich.requests, "post", lambda url, **k: anfragen.append(k["json"]) or antwort)
    m, = amtlich.QUELLEN["inflation"](date(2027, 1, 13))
    assert m.titel == "US core CPI m/m 0.0%; US CPI m/m 0.2%; US CPI y/y 2.7%" and m.quelle == "US-Arbeitsministerium", "die Lücke im Vorjahr fällt weg"
    assert anfragen[0] == {"seriesid": ["CUSR0000SA0", "CUSR0000SA0L1E", "CUUR0000SA0", "CUUR0000SA0L1E"], "startyear": "2025", "endyear": "2027"}
    m, = amtlich.QUELLEN["jobs"](date(2027, 1, 8))
    assert m.titel == "US nonfarm payrolls -105K; US unemployment rate 4.6%; US average hourly earnings m/m 0.2%; US average hourly earnings y/y 3.3%"
    assert [z.text for z in konjunktur.lesen(m.titel, {"Neue Jobs": ("60K", "64K"), "Arbeitslosenquote": ("4.5%", "4.6%")})] == [
        "Neue Jobs: −105 Tsd., erwartet 60 Tsd., zuletzt 64 Tsd. → weniger als erwartet", "Arbeitslosenquote: 4,6 %, erwartet 4,5 %, zuletzt 4,6 % → höher als erwartet"]
    assert amtlich.QUELLEN["jobs"](date(2027, 2, 5)) == [], "der neue Monat fehlt noch"
    antwort.json = lambda: {"status": "REQUEST_SUCCEEDED", "Results": {"series": REIHEN[:4] + REIHEN[5:]}}
    assert amtlich.QUELLEN["jobs"](date(2027, 1, 8)) == [], "die neuen Stellen fehlen noch: lieber gleich noch einmal fragen"
    antwort.json = lambda: {"status": "REQUEST_NOT_PROCESSED", "message": ["daily threshold reached"]}
    with pytest.raises(amtlich.requests.HTTPError, match="threshold"):
        amtlich.QUELLEN["jobs"](date(2027, 1, 8))


def test_einzelhandel_steht_im_feed_des_statistikamts(monkeypatch):
    """Wortlaut des echten Feeds vom 16.12.2026."""
    feed = _feed(("Advance Monthly Sales for Retail and Food Services", "Wed, 16 Dec 2026 08:30:00 -0500",
                  "U.S. retail and food services sales for November 2026 were $748.7 billion, virtually unchanged (+/-0.4 percent)* from the previous month.<p>"
                  "<br>November 2026: 0.0* % Change<br>October 2026 (r): +0.3 % Change<br></p>"),
                 ("Manufacturing and Trade Inventories and Sales", "Wed, 16 Dec 2026 10:00:00 -0500", "October 2026: +0.7 % Change in Inventories"),
                 ("Advance Monthly Manufacturers' Shipments, Inventories, and Orders", "Thu, 24 Dec 2026 08:30:00 -0500", 
                  "New orders for manufactured durable goods in November, down after eight months of increases, decreased $7.3 billion or 2.1 percent to $339.4 billion."
                  "<p><br>November 2026: -2.1° % Change<br>October 2026 (r): +0.2° % Change<br></p>"))
    monkeypatch.setattr(amtlich.requests, "get", lambda url, **k: _Antwort(200, feed))
    assert [m.titel for m in amtlich.census_zahlen(date(2026, 12, 24))] == ["US durable goods orders m/m -2.1%"]
    m, = amtlich.census_zahlen(date(2026, 12, 16))
    z, = konjunktur.lesen(m.titel, {"Einzelhandelsumsätze zum Vormonat": ("0.3%", "0.3%")})
    assert z.text == "Einzelhandelsumsätze zum Vormonat: 0,0 %, erwartet 0,3 %, zuletzt 0,3 % → niedriger als erwartet"
