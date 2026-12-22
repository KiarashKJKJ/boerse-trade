"""Knock-out-Scheine nachschlagen: ISIN lesen, Informationsblätter der vier Herausgeber, Register der EU (alles ohne Netz)."""
from __future__ import annotations

import json
from datetime import date

import pytest
import requests

from signal_system import scheine
from signal_system.scheine import Beendet, NichtGefunden, Schein, aus_blatt, aus_register, aus_seite, isin_aus, nachschlagen
from test_sofort import um

# So kommen die Zeilen aus den echten PDFs (gekürzt)
HSBC_PUT = """Name des Produkts: Put Open End-Turbo-Optionsschein mit Kündigungsrecht des Emittenten
auf SANDISK-Aktien
WKN / ISIN: HM82L2 / DE000HM82L21
Datum des Basisinformationsblatts: 09.12.2026
Die Laufzeit des Produkts endet, sofern ein Knock-out-Ereignis eintritt.
Basiswert (ISIN) Sandisk Corp (US80004C2008) Währung des Produkts Euro (EUR)
Währung des Basis-
werts US-Dollar (USD) Basispreis 240,6291 USD
Bezugsverhältnis 0,80 Knock-out-Fristbeginn 13.07.2026
Art der Ausübung Bermudan Optionsscheintyp Put (auf fallende Kurse setzend)"""
HSBC_MINI = """Name des Produkts: Long Mini Future Zertifikat mit Kündigungsrecht des Emittenten auf
Crowdstrike-Aktien
WKN / ISIN: HM7124 / DE000HM71248
Datum des Basisinformationsblatts: 09.12.2026
Basiswert (ISIN) Crowdstrike Holdings Inc. (US22788C1053) Währung des Produkts Euro (EUR)
werts US-Dollar (USD) Basispreis 157,331 USD
Knock-out-Barriere 169,1308 USD Anpassungssatz 1,075
Bezugsverhältnis 0,40 Knock-out-Fristbeginn 12.06.2026"""
SG_BEST = """Produkt
BEST Unlimited TURBO-Optionsscheine (Call) bezogen auf Aktien der NVIDIA Corporation (Non-Quanto)
ISIN:\xa0DE000SX4EP85 / WKN: SX4EP8
ERSTELLUNGSDATUM DES BASISINFORMATIONSBLATTS:\xa06. November 2026
Das Produkt kann jederzeit während seiner Laufzeit verfallen, sobald ein Knock-out-Ereignis eintritt.
Basiswert: Aktien der NVIDIA Corporation (ISIN 
US67066G1040)
Währung des Basiswerts: US-Dollar (USD)
Typ: Call
Bezugsverhältnis: 0,10
Basispreis: USD 132,814141
Knock-out-Barriere: USD 132,814141"""
SG_UNLIMITED = """Unlimited TURBO-Optionsscheine (Call) bezogen auf DAX® Index
ISIN:\xa0DE000SX751E2 / WKN: SX751E
ERSTELLUNGSDATUM DES BASISINFORMATIONSBLATTS:\xa04. Dezember 2026
Basiswert: DAX® Index (ISIN DE0008469008)
Typ: Call
Bezugsverhältnis: 0,01
Basispreis: 20.780,252808 Punkte
Knock-out-Barriere: 21.230,00 Punkte"""
UBS_1 = """Name des Produkts Open-End Turbo Put Optionsschein bezogen auf Stammaktien
Produktkennnummern ISIN: DE000WA68ST8 | Valor: 157176069 | WKN: WA68ST
Erstellungsdatum und -zeit 31. Juli 2026 um 7:53 Uhr Ortszeit Zürich
Knock Out-Ereignis: Liegt der Kurs des Basiswerts auf oder über der Barriere, verfällt das Produkt
Richtung Short Basispreis Am 31. Juli 2026: 224,110079 USD
Basiswert Stammaktien der NVIDIA Corporation 
(ISIN: US67066G1040)
Barriere Am 31. Juli 2026: 224,110079 USD
Bezugsverhältnis 0,10 Referenzstelle NASDAQ - All Markets"""
UBS_2 = """Produkt
Open End Turbo Call Optionsschein bezogen auf NVIDIA Corp
Wertpapier-Kennnummer: ISIN: DE000WA9FEW7 / WKN: WA9FEW / Valor: 159199803
Überarbeitung des
Basisinformationsblatts:
05.11.2026
der Aktuelle Knock-Out-Level. Der „Aktuelle Knock-Out-Level“ entspricht dem Aktuellen Strike-Level.
Der Strike-Level wird tagesaktuell, vor Marktö\ufb00nung, angepasst (und ist dann der „Aktuelle Strike-Level“)
Basiswert NVIDIA Corporation (ISIN: US67066G1040) Abrechnungskurs Der offizielle Schlusskurs des Basiswerts am Bewertungstag, wie
Festlegungstag 30.07.2026 Ausgabepreis 0,67 EUR
Aktueller Strike-Level /
Aktuelles Knock-Out-
Level
186,2826 USD
Bezugsverhältnis 10 : 1 (10 Produkt(e) beziehen sich auf 1 Basiswert(e)) Währungsabsicherung"""


@pytest.mark.parametrize("getippt, erwartet", [
    ("DE000VM4S9K1", "DE000VM4S9K1"), ("de00 0vm4 s9k1 ", "DE000VM4S9K1"), ("VM4S9K", "DE000VM4S9K1"), ("DEOOOVM4S9KI", "DE000VM4S9K1"),
    ("NVIDIA Call, ISIN: DE000VM4S9K1 (WKN VM4S9K)", "DE000VM4S9K1"), ("https://example.com/p/DE000VM4S9K1?x=1", "DE000VM4S9K1"),
    ("US67066G1040", "US67066G1040"), ("DE000VM4S9K2", ""), ("DE000VM4S9K", ""), ("NVIDIA", ""), ("", ""), ("rm -rf /", ""), ("€" * 999, "")])
def test_isin_so_wie_man_sie_tippt(getippt, erwartet):
    assert isin_aus(getippt) == erwartet


@pytest.mark.parametrize("text, isin, haus, erwartet", [
    (HSBC_PUT, "DE000HM82L21", "HSBC", ("SHORT", 240.6291, 240.6291, "Sandisk Corp", "US80004C2008", 0.8, "USD", date(2026, 12, 9))),
    (HSBC_MINI, "DE000HM71248", "HSBC", ("LONG", 157.331, 169.1308, "Crowdstrike Holdings Inc.", "US22788C1053", 0.4, "USD", date(2026, 12, 9))),
    (SG_BEST, "DE000SX4EP85", "Société Générale", ("LONG", 132.814141, 132.814141, "NVIDIA Corporation", "US67066G1040", 0.1, "USD", date(2026, 11, 6))),
    (SG_UNLIMITED, "DE000SX751E2", "Société Générale", ("LONG", 20780.252808, 21230.0, "DAX® Index", "DE0008469008", 0.01, "Punkte", date(2026, 12, 4))),
    (UBS_1, "DE000WA68ST8", "UBS", ("SHORT", 224.110079, 224.110079, "NVIDIA Corporation", "US67066G1040", 0.1, "USD", date(2026, 7, 31))),
    (UBS_2, "DE000WA9FEW7", "UBS", ("LONG", 186.2826, 186.2826, "NVIDIA Corporation", "US67066G1040", 0.1, "USD", date(2026, 11, 5)))])
def test_informationsblaetter_der_herausgeber(text, isin, haus, erwartet):
    s = aus_blatt(text, isin, haus)
    assert (s.richtung, s.basis, s.ko, s.name, s.basis_isin, s.verhaeltnis, s.waehrung, s.stand) == erwartet and not s.unsicher
    assert aus_blatt(text, "DE000HS4ZUK6", haus) is None, "ein Blatt zu einem anderen Schein zählt nicht"


def test_was_kein_knock_out_schein_ist_wird_nicht_geraten():
    isin = "DE000SX4EP85"
    assert aus_blatt(SG_BEST.replace("Knock-out-", "").replace("Knock-out", ""), isin, "x") is None, "gewöhnlicher Optionsschein"
    assert aus_blatt("Faktor-Optionsschein Long " + SG_BEST, isin, "x") is None
    assert aus_blatt(SG_BEST.replace("Typ: Call", "").replace("(Call)", ""), isin, "x") is None, "ohne Richtung"
    assert aus_blatt(SG_BEST.replace("Barriere: USD 132,814141", "Barriere: USD 120,00"), isin, "x") is None, "Knock-out auf der falschen Seite"
    assert aus_blatt("", isin, "x") is None


def seite(isin="DE000VM4S9K1", aktiv="true", art="Call", **k) -> str:
    d = json.dumps({"relevantProperties": [0, 2], "isin": isin, "productType": 5, "direction": 1, "currency": "EUR", "underlyingCurrency": "USD",
                    "name": "NVIDIA Corp.", "ratio": 0.1, "knockOut": 52.81, "strikePrice": 52.81, "barrier": 52.81, **k}, separators=(",", ":"))[:-1]
    return (f'<title>NVIDIA Corp. Turbo-Optionsschein Open-End {art} | {isin}</title><script>{{"page":{{"isin":"{isin}","pageTrackingDto":{{"a":1}}}},'
            f'"additionalData":{{"features":[1,2],"data":{d},"isActive":{aktiv}}},"price":{{"latest":7.7}},"underlyings":[{{"id":223,"cardProperties":[8,10],'
            f'"isin":"US67066G1040","symbol":"NVDA"}}]}}}}</script><script>{{"@type":"PropertyValue","propertyID":"direction","name":"Richtung","value":"{art}"}}</script>'
            '"isin":"DE000VX11111","productType":5,"strikePrice":99.9')


def test_produktseite_von_vontobel():
    s = aus_seite(seite(), "DE000VM4S9K1", date(2026, 12, 9))
    assert (s.richtung, s.basis, s.ko, s.name, s.basis_isin, s.verhaeltnis, s.waehrung, s.stand) == ("LONG", 52.81, 52.81, "NVIDIA Corp.", "US67066G1040", 0.1, "USD", date(2026, 12, 9))
    s = aus_seite(seite(art="Short", strikePrice=151.02, barrier=145.3, knockOut=145.3), "DE000VM4S9K1", date(2026, 12, 9))
    assert (s.richtung, s.basis, s.ko) == ("SHORT", 151.02, 145.3), "Mini-Future"
    assert aus_seite("<html>Seite oder Produkt nicht gefunden</html>", "DE000VM4S9K1", date(2026, 12, 9)) is None
    with pytest.raises(Beendet):
        aus_seite(seite(aktiv="false"), "DE000VM4S9K1", date(2026, 12, 9))


def eintrag(name, mic="FRAB", tag="2026-12-09", art="CALL", status="MODF", ende="9999-12-31T22:00:00Z", isin="DE000SX4EP85", lei="529900W18LQJJN6SJ336") -> dict:
    return {"isin": isin, "mic": mic, "gnr_full_name": name, "lei": lei, "drv_underlng_isin": "US67066G1040", "drv_option_type": art, "status": status,
            "valid_from_date": f"{tag}T00:00:00Z", "mrkt_trdng_trmination_date": ende}


def test_register_der_eu():
    jetzt = um(17, 0)
    alt = eintrag("Société Générale Effekten GmbHTurboL O.End NVIDIA 132,814141", tag="2026-12-04")
    neu = eintrag("Société Générale Effekten GmbHTurboL O.End NVIDIA 133,108685")
    s = aus_register([neu, alt], "DE000SX4EP85", jetzt)
    assert (s.richtung, s.basis, s.name, s.basis_isin, s.haus, s.stand) == ("LONG", 133.108685, "NVIDIA", "US67066G1040", "Société Générale", date(2026, 12, 9)) and s.unsicher
    s = aus_register([eintrag("UBS AG TurboP O.End NVIDIA 224,068123", mic="HAND", art="PUTO", lei="BFM8T61CT2L1QCEMIK50")], "DE000SX4EP85", jetzt)
    assert (s.richtung, s.basis, s.haus) == ("SHORT", 224.068123, "UBS")
    assert aus_register([], "DE000SX4EP85", jetzt) is None
    assert aus_register([eintrag("HSBC Trinkaus & Burkhardt GmbH TurboC O.End NVIDIA"), eintrag("Turbo 1", mic="STUB")], "DE000SX4EP85", jetzt) is None, "ohne Basispreis"
    with pytest.raises(Beendet):
        aus_register([eintrag("UBS AG TurboC O.End NVIDIA 1,5", status="TERM"), eintrag("x", mic="STUB", ende="2026-11-06T22:59:59Z"), alt], "DE000SX4EP85", jetzt)


class Netz:
    """Beantwortet Anfragen nach Adresse: {Teil der Adresse: (Status, Inhalt) oder Fehler}."""

    def __init__(self, monkeypatch, **antworten):
        self.antworten, self.gefragt = antworten, []
        monkeypatch.setattr(scheine.requests, "get", self.get)
        monkeypatch.setattr(scheine, "_pdf_text", lambda inhalt: inhalt[4:].decode())

    def get(self, url, headers, timeout, params=None):
        name = next(n for n, teil in {"hsbc": "hsbc-zertifikate", "sg": "sgmarkets", "ubs": "kid.ubs", "vontobel": "vontobel", "esma": "esma"}.items() if teil in url)
        self.gefragt.append(name)
        assert "mail" not in headers["User-Agent"].lower()
        a = self.antworten.get(name, (404, ""))
        if isinstance(a, Exception):
            raise a
        r = requests.Response()
        r.status_code, inhalt = a
        r._content = (json.dumps({"response": {"docs": inhalt}}) if name == "esma" and r.status_code == 200 else inhalt if name == "vontobel" else "%PDF" + inhalt).encode()
        r.encoding = "utf-8"
        return r


def test_nachschlagen_bei_jedem_herausgeber(monkeypatch):
    jetzt = um(17, 0)   # Mittwoch, 9. Dezember
    n = Netz(monkeypatch, hsbc=(200, HSBC_PUT))
    assert nachschlagen("DE000HM82L21", jetzt).basis == 240.6291 and n.gefragt == ["hsbc"], "ein Blatt von heute genügt"
    n = Netz(monkeypatch, vontobel=(200, seite()))
    assert nachschlagen("DE000VM4S9K1", jetzt).haus == "Vontobel" and n.gefragt == ["vontobel"]
    # Société Générale: Blatt von Anfang November, im Register steht der Basispreis von heute
    best = eintrag("Société Générale Effekten GmbHTurboL O.End NVIDIA 133,108685")
    Netz(monkeypatch, sg=(200, SG_BEST), esma=(200, [best]))
    s = nachschlagen("DE000SX4EP85", jetzt)
    assert (s.basis, s.ko, s.stand, s.verhaeltnis, s.register, s.unsicher) == (133.108685, 133.108685, date(2026, 12, 9), 0.1, True, False)
    # Liegt die Schwelle vor dem Basispreis, wandert sie mit
    Netz(monkeypatch, sg=(200, SG_BEST.replace("Barriere: USD 132,814141", "Barriere: USD 140,00")), esma=(200, [best]))
    assert nachschlagen("DE000SX4EP85", jetzt).ko == pytest.approx(140 * 133.108685 / 132.814141, abs=1e-5)
    # Register nicht erreichbar: das ältere Blatt mit seinem Datum. Blatt nicht erreichbar: nur das Register
    Netz(monkeypatch, sg=(200, SG_BEST), esma=requests.Timeout())
    assert nachschlagen("DE000SX4EP85", jetzt).stand == date(2026, 11, 6)
    Netz(monkeypatch, sg=requests.Timeout(), esma=(200, [best]))
    s = nachschlagen("DE000SX4EP85", jetzt)
    assert s.unsicher and s.basis == 133.108685


def test_nachschlagen_wenn_es_den_schein_nicht_mehr_gibt(monkeypatch):
    jetzt = um(17, 0)
    Netz(monkeypatch, hsbc=(410, ""))
    with pytest.raises(Beendet):
        nachschlagen("DE000HM82L21", jetzt)
    Netz(monkeypatch, ubs=(200, UBS_1), esma=(200, [eintrag("UBS AG TurboP O.End NVIDIA 224,068123", isin="DE000WA68ST8", status="TERM", art="PUTO")]))
    with pytest.raises(Beendet):
        nachschlagen("DE000WA68ST8", jetzt)
    Netz(monkeypatch, vontobel=(200, seite(aktiv="false")))
    with pytest.raises(Beendet):
        nachschlagen("DE000VM4S9K1", jetzt)


def test_nachschlagen_ohne_treffer_und_ohne_netz(monkeypatch):
    jetzt = um(17, 0)
    Netz(monkeypatch, esma=(200, []))
    with pytest.raises(NichtGefunden):
        nachschlagen("DE000VM4S9K1", jetzt)
    n = Netz(monkeypatch, esma=(200, []))
    with pytest.raises(NichtGefunden):
        nachschlagen("US67066G1040", jetzt)   # eine Aktie
    assert n.gefragt == ["esma"]
    # Unbekannte Kennnummer: Das Register nennt den Herausgeber, dann hilft dessen Blatt
    n = Netz(monkeypatch, hsbc=(200, HSBC_PUT.replace("DE000HM82L21", "DE000A1B2C38")), esma=(200, [eintrag("x", isin="DE000A1B2C38", lei="JUNT405OW8OY5GN4DX16")]))
    assert nachschlagen("DE000A1B2C38", jetzt).haus == "HSBC" and n.gefragt == ["esma", "hsbc"]
    Netz(monkeypatch, hsbc=requests.ConnectionError(), esma=requests.ConnectionError())
    with pytest.raises(requests.RequestException):
        nachschlagen("DE000HM82L21", jetzt)


def test_werte_vom_letzten_handelstag_genuegen():
    s = Schein("x", "HSBC", "LONG", 1, 1, stand=date(2026, 12, 11))
    assert [scheine._von_heute(s, date(2026, 12, t)) for t in (11, 12, 13, 14, 15)] == [True, True, True, True, False]
