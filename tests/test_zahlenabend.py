"""Der Zahlen-Abend: Kommen Quartalszahlen erst nach Börsenschluss, bleibt das System wach und schreibt, ob sie gut oder schlecht sind
(erfundene Zahlen und Kurse, kein Netz)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

import live
from hilfen import BERLIN
from signal_system.kalender import Kalender, Termin
from signal_system.zahlenabend import ENDE, richtung, satz, urteil
from test_bedienung import EigeneApp
from test_sofort import Buehne, um

WIEDER = "Kaufen und verkaufen kannst du wieder morgen ab 8 Uhr, die US-Börse öffnet um 15:30 Uhr."
FRUEHER = [["2026-01-28", "n", 10, -20, 100, 84], ["2026-04-29", "n", 10, -90, 20, -84], ["2026-07-29", "n", 10, -20, 100, 84]]  # im Schnitt 8,4 %


class Abend(Buehne):
    """Heute kommen die Zahlen von Meta (und auf Wunsch weiterer Aktien)."""

    def __init__(self, tmp_path, start, *termine: Termin):
        super().__init__(tmp_path, start)
        self.cfg["live"]["abendbilanz_uhrzeit"] = "21:40"
        self.engine._kalender_fest = Kalender(list(termine) or [termin()], "")
        self.engine._zahlen_spruenge = {"META": FRUEHER}
        self.engine._tagesbericht = lambda jetzt: None  # der bräuchte echte Tageskurse

    def bis(self, h: int, m: int, takt: float = 12, **preise: float) -> list[str]:
        """Lässt die Uhr laufen, mit einem ganzen Durchlauf jede Minute. Rückgabe: was dazu geschickt wurde."""
        vorher, ende = len(self.texte), self.zeit.replace(hour=h, minute=m, second=0)
        while self.zeit < ende:
            self.weiter(min(60, (ende - self.zeit).total_seconds()), takt, **preise)
            self.engine.tick(self.zeit)
        return self.texte[vorher:]


def termin(symbol: str = "META", tag: str = "2026-12-09", zusatz: str = "nach Börsenschluss", **k) -> Termin:
    return Termin(tag, "zahlen", "Quartalszahlen", symbol, zusatz=zusatz, **k)


@pytest.fixture
def abend(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    return lambda *termine, start=um(21, 58): Abend(tmp_path, start, *termine)


# ---------------------------------------------------------------- Rechenregeln
def _z(*zahlen: tuple[int, bool], artikel: tuple = ()) -> dict:
    return {"zahlen": {f"Zahl {i}": ["Text", w, a] for i, (w, a) in enumerate(zahlen)}, "artikel": [{"s": list(s)} for s in artikel]}


@pytest.mark.parametrize("z, erwartet", [
    ({}, ""), (_z((1, False), (1, False)), "gut"), (_z((-1, False), (0, False)), "schlecht"), (_z((1, False), (-1, False)), "gemischt"),
    (_z((0, False), (0, False)), "erwartet"), (_z((1, False), (-1, True)), "gemischt"), (_z((0, False), (-1, True)), "schlecht"),
    (_z((1, False), artikel=[(0, -1)]), "gemischt"),             # den Ausblick kennt nur ein Artikel
    (_z((1, False), (0, True), artikel=[(0, -1)]), "gut"),       # steht er in den Zahlen, gelten die
    (_z(artikel=[(1, 0), (-1, 0)]), "gut"), (_z(artikel=[(1, -1)]), "gemischt"), (_z(artikel=[(0, 1)]), "gut")])
def test_urteil(z, erwartet):
    assert urteil(z) == erwartet


@pytest.mark.parametrize("u, r, text, seite", [
    ("gut", 0.05, "Gute Zahlen, die Aktie steigt", 1), ("gut", -0.05, "Gute Zahlen, aber die Aktie fällt", -1),
    ("schlecht", -0.05, "Schlechte Zahlen, die Aktie fällt", -1), ("schlecht", 0.05, "Schlechte Zahlen, aber die Aktie steigt", 1),
    ("gut", 0.004, "Gute Zahlen, die Aktie bewegt sich bisher kaum", 1), ("gemischt", -0.004, "Gemischte Zahlen, die Aktie bewegt sich bisher kaum", 0),
    ("erwartet", -0.03, "Zahlen wie erwartet, die Aktie fällt", -1), ("gut", None, "Gute Zahlen", 1), ("", -0.05, "Die Zahlen sind wohl da, die Aktie fällt", -1)])
def test_ueberschrift_und_richtung(u, r, text, seite):
    assert satz(u, r) == text and richtung(u, r) == seite


# ---------------------------------------------------------------- Ein ganzer Abend
def test_ein_ganzer_abend(abend):
    b = abend(start=um(21, 38))
    bilanz, = b.bis(21, 45, META=100.0)
    assert bilanz.splitlines()[:5] == [
        "🌙 Bilanz Mi 09.12. (Papierdepot)",
        "📊 Heute nach 22 Uhr kommen die Zahlen von Meta. Ich bleibe deshalb bis kurz vor Mitternacht wach und schreibe dir, ob sie gut oder schlecht sind.",
        "Nach den letzten 3 Zahlen ging es im Schnitt um 8,4 % hoch oder runter.",
        "Trade Republic schließt um 22 Uhr. Ein Schein mit hohem Hebel kann danach über Nacht wertlos werden, und du kannst ihn nicht mehr verkaufen.", ""]
    assert "za" not in b.engine.stand_daten(b.zeit)
    assert b.bis(22, 1, META=100.0) == []
    assert b.engine.stand_daten(b.zeit)["za"] == [["META", 100.0, "?"]], "die App weiß, dass noch etwas kommt"
    # Umsatz und Gewinn kommen kurz nacheinander, der Kurs reagiert: eine Meldung
    b.meldung("Meta Q3 EPS $7.25 vs $6.70 expected", quelle="FinancialJuice", vor_sekunden=5)
    b.weiter(20)
    b.meldung("Meta Q3 Revenue $51.24B vs $49.41B expected", quelle="FinancialJuice", vor_sekunden=5)
    b.meldung("Meta shares fall in extended trading", quelle="CNBC", vor_sekunden=5)
    mit, = b.weiter(90, META=94.0, NVDA=98.0)  # die Zahlen selbst sammelt es erst ein
    assert mit.startswith("⚡ Nvidia −1") and mit.splitlines()[2] == "📰 Wohl wegen der Zahlen von Meta"
    text, = b.weiter(30)
    assert text.splitlines() == [
        "📊 Meta: Gute Zahlen, aber die Aktie fällt – eher schlecht 📉",
        "• Umsatz Q3: 51,24 Mrd. $, erwartet 49,41 Mrd. $ → besser als erwartet",
        "• Gewinn je Aktie Q3: 7,25 $, erwartet 6,70 $ → besser als erwartet",
        "FinancialJuice, vor 2 Min", "Kurs 94,00 $ · seit Börsenschluss −6,0 %",
        "Zum Vergleich: Nach den letzten 3 Zahlen ging es im Schnitt um 8,4 % hoch oder runter.",
        "Es bewegen sich mit: Nvidia −2,0 %", WIEDER]
    n = b.engine.nachrichten[-1]
    assert (n.art, n.symbol, n.eilig, n.leise) == ("news", "META", False, False) and [m.name for m in n.chart.marken] == ["Zahlen 22:01"]
    # Den Ausblick kennt nur ein Artikel, und er dreht das Bild. Warum die Aktie fällt, steht oft daneben
    b.meldung("Meta forecasts Q4 revenue below estimates", quelle="CNBC", vor_sekunden=5, link="https://example.com/ausblick")
    b.meldung("Meta raises 2027 capex forecast to $150 billion", quelle="Reuters", vor_sekunden=5)
    assert b.bis(22, 12, META=93.0) == [], "nicht gleich noch eine"
    text, = b.bis(22, 20)
    assert text.splitlines() == [
        "📊 Meta: Gemischte Zahlen, die Aktie fällt – eher schlecht 📉",
        "• Umsatz Q3: 51,24 Mrd. $, erwartet 49,41 Mrd. $ → besser als erwartet",
        "• Gewinn je Aktie Q3: 7,25 $, erwartet 6,70 $ → besser als erwartet",
        "FinancialJuice, vor 12 Min",
        "„Meta forecasts Q4 revenue below estimates“", "CNBC, vor 10 Min",
        "„Meta raises 2027 capex forecast to $150 billion“", "Reuters, vor 10 Min",
        "Kurs 93,00 $ · seit Börsenschluss −7,0 %",
        "Zum Vergleich: Nach den letzten 3 Zahlen ging es im Schnitt um 8,4 % hoch oder runter.",
        "Es bewegen sich mit: Nvidia −2,0 %", WIEDER]
    assert b.engine.nachrichten[-1].link == "https://example.com/ausblick" and b.engine.stand_daten(b.zeit)["za"] == [["META", 100.0, "gemischt"]]
    # Der Kurs dreht: kurz Bescheid sagen. Mehr als drei Meldungen gibt es zu einer Aktie nicht
    text, = b.bis(22, 50, META=106.0)
    assert text.splitlines() == ["📊 Meta nach den Zahlen: jetzt +6,0 % – eher gut 📈", "Um 22:13 waren es noch −7,0 %. Kurs 106,00 $", WIEDER]
    assert b.bis(23, 40, META=90.0) == []
    text, = b.bis(23, 55, META=105.0)
    assert text.splitlines()[1] == "• Meta: Gemischte Zahlen, die Aktie steigt." and b.engine.nachrichten[-1].leise
    assert text.startswith("📊 Zahlen-Abend: Meta +") and text.endswith("Verglichen mit dem Börsenschluss. Bis zum nächsten US-Start kann sich das noch drehen.")
    json.dumps(b.engine.zustand)
    # Am nächsten Morgen wiederholen die Artikel nur, was hier schon stand
    b.zeit = um(8, 1, tag=10)
    b.meldung("Meta tops estimates but warns on costs", quelle="Reuters")
    b.meldung("Meta Q3 revenue $51.24B, est. $49.41B", quelle="Telegram marketfeed")
    assert not [t for t in b.weiter(60) if "Meta" in t] and "za" not in b.engine.stand_daten(b.zeit)


def test_nur_der_kurs_verraet_es(abend):
    """Schreibt noch niemand etwas, reicht ein großer Sprung, der ein paar Minuten hält. Die Werte kommen nach, sobald eine Quelle sie hat."""
    b = abend()
    b.bis(22, 1, META=100.0)
    b.weiter(12, META=96.0)
    assert b.weiter(24, META=99.8) == [] and "seit" not in b.engine.zustand["abend"]["wer"]["META"], "ein kurzer Ausschlag zählt nicht"
    assert b.weiter(12, META=108.0) == b.weiter(280) == []
    text, = b.weiter(20)
    assert text.splitlines() == [
        "📊 Meta: Die Zahlen sind wohl da, die Aktie steigt – eher gut 📈", "Kurs 108,00 $ · seit Börsenschluss +8,0 %",
        "Die genauen Werte habe ich noch nicht. Sobald eine Quelle sie meldet, schreibe ich dir.",
        "Zum Vergleich: Nach den letzten 3 Zahlen ging es im Schnitt um 8,4 % hoch oder runter.", WIEDER]
    assert b.engine.stand_daten(b.zeit)["za"] == [["META", 100.0, ""]]
    b.meldung("Meta tops Wall Street estimates as ad sales surge", quelle="CNBC", vor_sekunden=5)
    assert b.weiter(100) == []
    text, = b.weiter(40)
    assert text.splitlines()[:4] == ["📊 Meta: Gute Zahlen, die Aktie steigt – eher gut 📈", "„Meta tops Wall Street estimates as ad sales surge“", "CNBC, vor 2 Min",
                                     "Kurs 108,00 $ · seit Börsenschluss +8,0 %"]


def test_an_dem_tag_kam_doch_nichts(abend):
    """Das Datum war nur geschätzt. Einem einzelnen Artikel traut es ohne Reaktion des Kurses nicht: Vielleicht geht es um das letzte Quartal."""
    b = abend(termin(geschaetzt=True), start=um(21, 38))
    assert "📊 Heute nach 22 Uhr kommen voraussichtlich die Zahlen von Meta." in b.bis(21, 45, META=100.0)[0]
    b.bis(22, 3, META=100.0)
    b.meldung("Meta beat earnings estimates again, here is what comes next", quelle="CNBC", vor_sekunden=5)
    assert b.bis(23, 44, META=100.5) == []
    text, = b.bis(23, 55)
    assert text.splitlines() == ["📊 Zahlen-Abend: nichts gefunden", "• Meta: Ich habe heute Abend keine Zahlen gefunden. Der Kurs steht bei +0,5 %."]
    assert b.engine.zustand["abend"]["wer"]["META"].get("raus") is None and b.engine.stand_daten(b.zeit)["za"] == [["META", 100.0, "?"]]


def test_mehrere_firmen_am_selben_abend(abend):
    b = abend(termin(), termin("MSFT", geschaetzt=True), termin("AAPL", zusatz="vor Börsenöffnung"), termin("TSLA", tag="2026-12-10"), start=um(21, 38))
    bilanz, = b.bis(21, 45, META=100.0, MSFT=100.0)
    assert "📊 Heute nach 22 Uhr kommen die Zahlen von Meta und Microsoft. " in bilanz and "\nSo weit ging es nach den letzten Zahlen im Schnitt: Meta 8,4 %\n" in bilanz
    b.bis(22, 1, META=100.0, MSFT=100.0)
    b.meldung("Meta beats earnings expectations as ad sales surge", quelle="CNBC", vor_sekunden=5)
    b.meldung("Microsoft misses on revenue as cloud growth slows", quelle="CNBC", vor_sekunden=5)
    texte = {t.splitlines()[0]: t for t in b.bis(22, 5, META=104.0, MSFT=94.0, NVDA=98.0) if t.startswith("📊")}
    assert sorted(texte) == ["📊 Meta: Gute Zahlen, die Aktie steigt – eher gut 📈", microsoft := "📊 Microsoft: Schlechte Zahlen, die Aktie fällt – eher schlecht 📉"]
    assert "Es bewegen sich mit: Nvidia" in texte[microsoft] and "Zum Vergleich" not in texte[microsoft], "ohne frühere Zahlen kein Vergleich"
    b.bis(23, 44)
    text, = b.bis(23, 55)
    assert text.splitlines()[:3] == ["📊 Zahlen-Abend: Meta +4,0 % · Microsoft −6,0 %", "• Meta: Gute Zahlen, die Aktie steigt.", "• Microsoft: Schlechte Zahlen, die Aktie fällt."]
    assert b.engine.nachrichten[-1].symbol == ""


@pytest.mark.parametrize("t, dabei", [
    (termin(), True), (termin(zusatz="vor Börsenöffnung"), False), (termin(tag="2026-12-10"), False), (termin(zusatz=""), True), (termin("AAPL", zusatz=""), False),
    (termin("SAP.DE"), False), (Termin("2026-12-09", "makro", "US-Zinsentscheid"), False)])
def test_wessen_zahlen_kommen_am_abend(abend, t, dabei):
    """Steht die Tageszeit nicht im Kalender, zählt, wann es die letzten Male war."""
    b = abend(t, start=um(21, 50))
    b.bis(21, 52, META=100.0)
    assert bool(b.engine._abend_heute(b.zeit)) == dabei == b.engine.zahlen_fenster(b.zeit), "zehn Minuten vorher übergibt kein Lauf mehr"
    assert not b.engine.abend(b.zeit) and not b.engine.nachtschicht(b.zeit)
    b.bis(22, 1)
    b.engine._kalender_fest = Kalender([termin(tag="2027-03-10")], "")  # Nach der Veröffentlichung steht dort schon das nächste Quartal
    b.bis(22, 21, META=100.0)
    assert bool(b.engine.abend(b.zeit)) == dabei == b.engine.nachtschicht(b.zeit)


def test_abgeschaltet(abend):
    b = abend(start=um(21, 38))
    b.cfg["live"]["zahlen_abend"] = False
    assert "📊" not in b.bis(21, 45, META=100.0)[0] and not b.engine.zustand["abend"]


# ---------------------------------------------------------------- Was sonst noch passiert
def test_kleinkram_faellt_weg_grosses_kommt_sofort(abend):
    b = abend()
    b.bis(22, 1, META=100.0, NVDA=100.0)
    # Der Kurs springt wegen der Zahlen. Ein Kursziel von eben hat damit nichts zu tun
    b.meldung("Meta price target raised to $900 from $850 at JPMorgan", quelle="Reuters", vor_sekunden=5)
    b.meldung("Meta unveils new smart glasses", quelle="Reuters", vor_sekunden=5)
    assert b.bis(22, 4, META=101.4) == []
    b.meldung("Meta to buy AI chip startup Rivos for $4 billion", quelle="Reuters", vor_sekunden=5)
    assert [t.split(":")[0] for t in b.weiter(60)] == ["🚨 Meta"] or "Meta" in b.texte[-1]
    # Nach 22:20 läuft es nur noch wegen der Zahlen. Andere Aktien brauchen dann schon eine sehr große Nachricht
    b.bis(22, 21)
    b.meldung("Nvidia downgraded to sell at Jefferies", quelle="Reuters", vor_sekunden=5)
    assert b.weiter(90, NVDA=97.0) == [], "auch kein Kurssprung mehr"
    b.meldung("U.S. bans Nvidia AI chip exports to China", quelle="Reuters", vor_sekunden=5)
    text, = b.weiter(60)
    assert text.startswith("📰 Nvidia: Exportregeln und Verbote – eher schlecht")


def test_chefwechsel_an_dem_abend(abend):
    """Der steht oft im selben Bericht, ist aber eine eigene Nachricht."""
    b = abend()
    b.bis(22, 21, META=100.0)
    b.meldung("Meta CEO Mark Zuckerberg to step down", quelle="Reuters", vor_sekunden=5)
    text, = b.weiter(120, META=93.0)
    assert text.splitlines()[1] == "„Meta CEO Mark Zuckerberg to step down“"


def test_was_vor_boersenschluss_kam_zaehlt_nicht(abend):
    b = abend(start=um(21, 50))
    b.bis(21, 56, META=100.0)
    b.meldung("Meta expected to beat estimates tonight, analysts say", quelle="CNBC")
    b.meldung("Meta beats estimates in ad market share study", quelle="Reuters")
    b.bis(22, 10, META=100.0)
    assert not {"artikel", "zahlen", "raus"} & set(b.engine.zustand["abend"]["wer"]["META"])


def test_pause_heisst_ruhe(abend):
    b = abend()
    b.bis(22, 1, META=100.0)
    b.engine.zustand["pause"] = True
    b.meldung("Meta Q3 EPS $7.25 vs $6.70 expected", quelle="FinancialJuice", vor_sekunden=5)
    assert b.bis(23, 55, META=90.0) == []


# ---------------------------------------------------------------- Wer die Aktie gekauft hat
@pytest.mark.parametrize("kurs, zeile", [
    (103.0, "💼 Dein Schein (Long) stünde bei diesem Kurs ungefähr bei +"),
    (94.0, "❗ Dein Schein (Long): Der Kurs ist unter deinem Knock-out (etwa 98,00 $). Ist er das auch noch, wenn die US-Börse wieder öffnet, ist der Schein wertlos.")])
def test_eigener_kauf_steht_nur_auf_dem_eigenen_handy(abend, kurs, zeile):
    b = abend(start=um(21, 48))
    app = EigeneApp(b)
    b.weiter(4, META=100.0)
    app.frage("META LONG", e=100.0, ko=98.0, h=40, g=50)
    b.bis(22, 1, META=100.0)
    app.nur.clear()
    b.meldung("Meta Q3 EPS $7.25 vs $6.70 expected", quelle="FinancialJuice", vor_sekunden=5)
    alle = [t for t in b.bis(22, 5, META=kurs) if t.startswith("📊 Meta")]
    (handy, meins), = [x for x in app.abholen() if x[1].startswith("📊 Meta")]
    assert handy == "handy1" and meins.splitlines()[1].startswith(zeile) and "Schein" not in alle[0]
    assert [x for i, x in enumerate(meins.splitlines()) if i != 1] == alle[0].splitlines() and list(b.engine.nachrichten[-1].ohne) == ["handy1"]
    assert not [z for z in b.protokoll if "Dein Schein" in z], "das Protokoll ist öffentlich"


# ---------------------------------------------------------------- Laufzeit
def _laufen(monkeypatch, tmp_path, start: datetime, **engine) -> tuple[str, str, list]:
    zeit, feierabend = [start], []
    monkeypatch.setattr(live, "verarbeite", lambda e, warten_s=0: 0)
    monkeypatch.setattr(live, "empfaenger", lambda cfg: "x")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
    (tmp_path / "out").write_text("")
    e = SimpleNamespace(zustand={"begruesst": "x"}, tick=lambda: None, puls=lambda: None, speichern=lambda: None, senden=lambda t: None, feierabend=feierabend.append, **engine)
    live.dauerlauf({}, e, 115, 60, uhr=lambda: zeit[0], schlafen=lambda s: zeit.__setitem__(0, zeit[0] + timedelta(seconds=s)))
    return f"{zeit[0]:%H:%M}", (tmp_path / "out").read_text().strip(), feierabend


def test_an_so_einem_abend_laeuft_es_bis_kurz_vor_mitternacht(abend, monkeypatch, tmp_path):
    b = abend(start=um(21, 40))
    b.bis(21, 41, META=100.0)
    engine = {n: getattr(b.engine, n) for n in ("nachtschicht", "zahlen_fenster")}
    ende, weiter, feierabend = _laufen(monkeypatch, tmp_path, um(20, 0), **engine)
    assert (ende, weiter) == ("23:55", "weiter=false") and len(feierabend) == 1, "21:55 wäre Übergabe, mitten in den Zahlen: läuft weiter"
    assert _laufen(monkeypatch, tmp_path, um(19, 40), **engine)[:2] == ("21:35", "weiter=true"), "vorher übergibt es wie immer"
    assert _laufen(monkeypatch, tmp_path, um(22, 40), **engine)[:2] == ("23:55", "weiter=false"), "ein abgebrochener Abend geht weiter"
    assert _laufen(monkeypatch, tmp_path, um(21, 0, tag=10), **engine)[:2] == ("22:20", "weiter=false"), "am nächsten Tag ist alles wie sonst"
    for zeit, wache in ((um(22, 30), False), (um(23, 56), True), (um(22, 30, tag=10), True), (um(12, 0), False)):
        assert live.nur_wache(zeit, b.engine) == wache
    assert live.im_dienst(um(23, 54), b.engine) and ENDE == (23, 55)


def test_schliesst_new_york_schon_um_21_uhr_geht_es_schneller(tmp_path, monkeypatch):
    """Zwei Wochen im März ist in New York schon Sommerzeit. Dann hat Trade Republic noch eine Stunde offen."""
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    b = Abend(tmp_path, datetime(2027, 3, 24, 20, 58, tzinfo=BERLIN), termin(tag="2027-03-24"))
    b.bis(21, 1, META=100.0)
    b.meldung("Meta Q3 EPS $7.25 vs $6.70 expected", quelle="FinancialJuice", vor_sekunden=5)
    text, = b.weiter(48, META=97.0)
    assert text.startswith("📊 Meta: Gute Zahlen, aber die Aktie fällt") and "Kaufen und verkaufen kannst du wieder" not in text
    assert "Heute nach" not in b.bis(21, 45)[0], "der Hinweis in der Bilanz käme zu spät"
