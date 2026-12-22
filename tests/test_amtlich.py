"""Zahlen direkt vom Amt: Seiten lesen, nur nach dem passenden Termin fragen."""
import time
from datetime import date, datetime, timezone

import pytest

from signal_system import amtlich, konjunktur, marktnews
from signal_system.eilnews import NewsTicker, Quelle, einordnen, quellen_aus_config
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


def test_amt_steht_in_der_config():
    q, = quellen_aus_config({"news": {"schnelle_quellen": [{"name": "US-Notenbank", "amt": "fed", "nur_bei": "Zinsentscheid", "sekunden": 3}]}, "watchlist": []})
    assert q.holen is amtlich.fed_entscheid and q.nur_bei == "Zinsentscheid" and q.takt == 3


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
])
def test_inflation_steht_im_feed_des_statistikamts(alles, kern, soll):
    assert amtlich.bea_werte(amtlich.seitentext(PCE.format(alles=alles, kern=kern))) == soll


def test_nur_was_heute_veroeffentlicht_wurde(monkeypatch):
    feed = _feed(("Personal Income and Outlays, November 2026", "Wed, 23 Dec 2026 08:30:00 -0500", PCE.format(alles="increased 0.3 percent", kern="increased 0.4 percent")),
                 ("GDP (Updated Estimate), 3rd Quarter 2026", "Wed, 23 Dec 2026 08:30:00 -0500", "<p>Real gross domestic product (GDP) increased at an annual rate of 4.4 percent in the third quarter.</p>"),
                 ("GDP by State, 2nd Quarter 2026", "Wed, 23 Dec 2026 10:00:00 -0500", "<p>Real gross domestic product (GDP) increased in 47 states, with the percent change ranging from 7.9 percent in Texas.</p>"),
                 ("Personal Income and Outlays, October 2026", "Wed, 25 Nov 2026 08:30:00 -0500", PCE.format(alles="increased 0.1 percent", kern="increased 0.1 percent")))
    monkeypatch.setattr(amtlich.requests, "get", lambda url, **k: _Antwort(200, feed))
    pce, bip = amtlich.bea_zahlen(date(2026, 12, 23))
    assert pce.titel.startswith("US core PCE m/m 0.4%") and bip.titel == "US GDP q/q 4.4%" and pce.quelle == bip.quelle == "US-Statistikamt"
    assert amtlich.bea_zahlen(date(2026, 12, 24)) == []
    prognosen = {"Kerninflation (PCE) zum Vormonat": ("0.2%", "0.3%"), "Wirtschaftswachstum (BIP, aufs Jahr gerechnet)": ("4.3%", "4.3%")}
    assert [z.text for m in (pce, bip) for z in konjunktur.lesen(m.titel, prognosen)] == [
        "Kerninflation (PCE) zum Vormonat: 0,4 %, erwartet 0,2 %, zuletzt 0,3 % → höher als erwartet",
        "Wirtschaftswachstum (BIP, aufs Jahr gerechnet): 4,4 %, erwartet 4,3 %, zuletzt 4,3 % → höher als erwartet"]


def test_einzelhandel_steht_im_feed_des_statistikamts(monkeypatch):
    """Wortlaut des echten Feeds vom 16.12.2026."""
    feed = _feed(("Advance Monthly Sales for Retail and Food Services", "Wed, 16 Dec 2026 08:30:00 -0500",
                  "U.S. retail and food services sales for November 2026 were $748.7 billion, virtually unchanged (+/-0.4 percent)* from the previous month.<p>"
                  "<br>November 2026: 0.0* % Change<br>October 2026 (r): +0.3 % Change<br></p>"),
                 ("Manufacturing and Trade Inventories and Sales", "Wed, 16 Dec 2026 10:00:00 -0500", "October 2026: +0.7 % Change in Inventories"))
    monkeypatch.setattr(amtlich.requests, "get", lambda url, **k: _Antwort(200, feed))
    m, = amtlich.census_zahlen(date(2026, 12, 16))
    z, = konjunktur.lesen(m.titel, {"Einzelhandelsumsätze zum Vormonat": ("0.3%", "0.3%")})
    assert z.text == "Einzelhandelsumsätze zum Vormonat: 0,0 %, erwartet 0,3 %, zuletzt 0,3 % → niedriger als erwartet"
