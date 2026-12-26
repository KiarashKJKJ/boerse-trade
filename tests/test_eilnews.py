"""Nachrichten-Filter und Ticker: echte und typische Schlagzeilen, kein Netz."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

from signal_system.config import lade_config
from signal_system.eilnews import (KeinFeed, NewsGedaechtnis, betroffen, NewsTicker, Quelle, _schreibweise, aehnlich, aktuelle_lage, einordnen, einordnungen, fokus_lage, ist_muell,
                                   lies_telegram, marktrelevant, nennt, quellen_aus_config, rueckblick_quellen, saeubern, serioes, zahlenzeilen)
from signal_system.news import Meldung

ORDNER = Path(__file__).resolve().parent.parent
JETZT = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
AKTIEN = {
    "NVDA": {"symbol": "NVDA", "name": "Nvidia", "region": "US", "suche": ["Nvidia"]},
    "AAPL": {"symbol": "AAPL", "name": "Apple", "region": "US", "suche": ["Apple"]},
    "META": {"symbol": "META", "name": "Meta", "region": "US", "suche": ["Meta Platforms", "Facebook"]},
    "TSLA": {"symbol": "TSLA", "name": "Tesla", "region": "US", "suche": ["Tesla"]},
    "MSFT": {"symbol": "MSFT", "name": "Microsoft", "region": "US", "suche": ["Microsoft"]},
    "JPM": {"symbol": "JPM", "name": "JPMorgan", "region": "US", "suche": ["JPMorgan", "JP Morgan"]},
    "DIS": {"symbol": "DIS", "name": "Disney", "region": "US", "suche": ["Disney"]},
}


def m(titel: str, quelle: str = "Reuters", alter_min: float = 2, link: str = "") -> Meldung:
    return Meldung(titel, link or f"https://example.com/{abs(hash((titel, quelle)))}", quelle, JETZT - timedelta(minutes=alter_min))


@pytest.mark.parametrize("symbol, titel, klasse, vorzeichen", [
    ("NVDA", "House passes AI export control bills, sending them to Trump amid Nvidia scandal fallout", "Exportregeln und Verbote", -1),
    ("NVDA", "AI chip curbs passed by U.S. Congress in wake of Nvidia scandal", "Exportregeln und Verbote", -1),
    ("NVDA", "US Congress Passes AI Chip Export Law After Nvidia Scandal, China and EU Push Back", "Exportregeln und Verbote", -1),
    ("NVDA", "U.S. eases export curbs, allows Nvidia chip sales to China", "Exportregeln gelockert", 1),
    ("META", "Meta raises full-year revenue guidance", "Prognose erhöht", 1),
    ("META", "Meta faces fifth service disruption this year as Facebook, Instagram, WhatsApp go down", "Panne, Rückruf oder Hackerangriff", -1),
    ("AAPL", "Apple upgraded to buy at Goldman Sachs", "Hochgestuft", 1),
    ("AAPL", "Apple cut to sell from hold, downgraded by Jefferies", "Herabgestuft", -1),
    ("AAPL", "Apple to buy AI startup for $3 billion", "Übernahme oder Beteiligung", 0),
    ("AAPL", "Apple senkt Prognose für das Weihnachtsquartal", "Gewinnwarnung", -1),
    ("TSLA", "Tesla deliveries miss estimates in fourth quarter", "Zahlen schlechter als erwartet", -1),
    ("TSLA", "Tesla recalls 120,000 vehicles over door latch issue", "Panne, Rückruf oder Hackerangriff", -1),
    ("MSFT", "Microsoft beats expectations as cloud revenue soars", "Zahlen besser als erwartet", 1),
    ("MSFT", "Microsoft wins $2 billion Pentagon cloud contract", "Auftrag oder Partnerschaft", 1),
    ("NVDA", "Trump allows Nvidia to sell H200 chips to China in exchange for 25% cut", "Exportregeln gelockert", 1),
    ("NVDA", "Nvidia gets approval to sell AI chips to Saudi Arabia", "Genehmigung", 1),
    ("TSLA", "Tesla wins approval for robotaxi service in California", "Genehmigung", 1),
    ("AAPL", "Apple cuts iPhone production orders for the first quarter, Nikkei reports", "Weniger Aufträge, Absatz oder Produktion", -1),
    ("MSFT", "Microsoft lowers AI software sales quotas as customers resist newer products", "Weniger Aufträge, Absatz oder Produktion", -1),
    ("AAPL", "Apple AI chief John Giannandrea to step down", "Abgang im Management", -1),
    ("DIS", "Disney launches hostile bid for Warner Bros", "Übernahme oder Beteiligung", 0),
    ("DIS", "Disney CFO to step down in March, company says: chief financial officer steps down", "Wechsel an der Spitze", -1),
])
def test_wichtige_schlagzeilen_richtig_eingeordnet(symbol, titel, klasse, vorzeichen):
    e = einordnen(m(titel), AKTIEN[symbol])
    assert e is not None and e.klasse == klasse, e
    assert (e.stimmung > 0) - (e.stimmung < 0) == vorzeichen or vorzeichen == 0, e


@pytest.mark.parametrize("vorzeichen, symbol, titel", [
    # Strengere Regeln „beschließen“ ist schlecht, auch wenn „approves“ oder „clears“ davorsteht
    (-1, "NVDA", "Senate approves AI chip export control bills amid Nvidia scandal"),
    (-1, "NVDA", "Congress approves bill to tighten AI export controls, Nvidia in focus"),
    (-1, "NVDA", "Congress clears sweeping AI chip curbs for China after Nvidia hearings"),
    (-1, "NVDA", "House approves measure to stop Nvidia sales to China"),
    (-1, "NVDA", "Lawmakers approve new licence requirement for Nvidia chip exports to China"),
    (-1, "NVDA", "Trump signs AI chip export control bills into law, Nvidia falls"),
    (-1, "NVDA", "Trump signs chip security bill targeting Nvidia sales"),
    (-1, "NVDA", "Congress overrides Trump's veto of chip export bill, Nvidia slides"),
    (-1, "NVDA", "US suspends Nvidia's chip exports to China under new rules"),
    (-1, "NVDA", "Nvidia delays chip launch amid China export rules"),
    (-1, "NVDA", "US-Kongress beschließt strengere Exportkontrollen für Nvidia-Chips"),
    (-1, "NVDA", "US-Kongress genehmigt schärfere Exportregeln: Nvidia unter Druck"),
    (1, "NVDA", "Trump vetoes AI chip export control bills in win for Nvidia"),
    (1, "NVDA", "Trump threatens veto of AI chip export bill, lifting Nvidia"),
    (1, "NVDA", "Trump delays AI chip export rules, Nvidia climbs"),
    (1, "NVDA", "Commerce Department approves licenses for Nvidia H200 exports to China"),
    (1, "NVDA", "US to lift ban on Nvidia chip sales to China"),
    (1, "NVDA", "USA lockern Exportregeln für Nvidia-Chips"),
    (1, "NVDA", "USA erlauben Nvidia Verkauf von H200-Chips nach China"),
    (1, "NVDA", "Trump opposes AI chip export bill, Nvidia rises"), (0, "NVDA", "Senate blocks AI chip export control bill aimed at Nvidia"),
    # Klagen und Prüfungen
    (-1, "NVDA", "Nvidia's $12.9B startup deal faces EU review"), (-1, "NVDA", "Senators urge DOJ to review Nvidia acquisition of AI startup"),
    (-1, "MSFT", "FTC sues to block Microsoft acquisition of game maker"), (-1, "NVDA", "Nvidia drops after DOJ probe widens"),
    (1, "NVDA", "DOJ drops Nvidia probe"), (1, "META", "Judge dismisses antitrust lawsuit against Meta"), (-1, "META", "FTC wins antitrust case against Meta"),
    # Wer handelt hier?
    (0, "MSFT", "Reactor maker's stock jumps on Microsoft nuclear deal"), (1, "TSLA", "Tesla shares surge 6% on robotaxi news"),
    (-1, "NVDA", "OpenAI launches own chip to take on Nvidia"), (-1, "NVDA", "Microsoft unveils AI chip to cut reliance on Nvidia"),
    (1, "MSFT", "Microsoft unveils AI chip to cut reliance on Nvidia"), (1, "NVDA", "AMD falls as rival Nvidia unveils new AI chip"),
    (1, "MSFT", "Microsoft strikes AI cloud deal with startup, ending ban on outside agents"),
    (-1, "TSLA", "Tesla-Rückruf: 120.000 Autos betroffen"), (-1, "NVDA", "Nvidia-Chef verlässt den Konzern"),
])
def test_richtung_stimmt(vorzeichen, symbol, titel):
    e = einordnen(m(titel), AKTIEN[symbol])
    assert e is not None and (e.stimmung > 0.15) - (e.stimmung < -0.15) == vorzeichen, e


@pytest.mark.parametrize("symbol, titel, klasse, vorzeichen", [
    # Eine andere Firma handelt: für diese Aktie zählt nur, was über sie selbst gesagt wird
    ("TSLA", "Tesla shares slide as BYD beats estimates", "Kurs bewegt sich", -1), ("TSLA", "Tesla Shares Slide As BYD Beats Estimates", "Kurs bewegt sich", -1),
    ("LLY", "Eli Lilly gains as Novo Nordisk cuts outlook", "Nachricht", 1), ("LLY", "Novo Nordisk cuts outlook as Eli Lilly gains share", "Nachricht", 1),
    ("LLY", "Eli Lilly drops as Novo Nordisk cuts outlook", "Nachricht", -1), ("AAPL", "Apple slides as Morgan Stanley upgrades Nvidia", "Nachricht", -1),
    ("NVDA", "Apple slides as Morgan Stanley upgrades Nvidia", "Hochgestuft", 1), ("NVDA", "Intel falls while Nvidia raises guidance", "Prognose erhöht", 1),
    ("NVDA", "Intel eyes a major breakthrough in China's AI chip market as Nvidia stumbles", "Nachricht", -1),
    ("NVDA", "Nvidia-Aktie fällt, während AMD Prognose erhöht", "Kurs bewegt sich", -1),
    # Zwei Satzteile, aber dieselbe Firma oder eine Behörde: Das Ereignis zählt
    ("AAPL", "Apple shares fall as it cuts iPhone production", "Weniger Aufträge", -1), ("AAPL", "Apple falls as Chinese sales miss expectations", "Zahlen schlechter", -1),
    ("NVDA", "Nvidia falls after Q3 results miss estimates", "Zahlen schlechter", -1), ("LLY", "Eli Lilly stock jumps as obesity drug trial meets endpoint", "Zulassung", 1),
    ("PLTR", "Palantir jumps after raising full-year outlook", "Prognose erhöht", 1), ("NVDA", "Nvidia falls as China bans H20 chips", "Exportregeln und Verbote", -1),
    ("NVDA", "Nvidia rises as U.S. bans chip exports to China", "Exportregeln und Verbote", 0),
    # Ohne Bindewort: Das Ereignis gehört trotzdem zur anderen Firma, der Kurs muss es bestätigen
    ("NVDA", "Super Micro cuts forecast, dragging Nvidia lower", "Nachricht", 0), ("NVDA", "TSMC raises forecast on AI demand, boosting Nvidia", "Nachricht", 0),
    ("NVDA", "CoreWeave plunges after convertible bond offering, Nvidia slips", "Nachricht", 0), ("NVDA", "Morgan Stanley upgrades AMD, cautious on Nvidia", "Nachricht", 0),
    ("AMD", "Morgan Stanley upgrades AMD, cautious on Nvidia", "Hochgestuft", 1), ("LLY", "Novo Nordisk pill wins FDA approval, Eli Lilly falls", "Nachricht", 0),
    ("LLY", "FDA approves Eli Lilly's weight-loss pill", "Zulassung", 1), ("MU", "Chipmaker Micron cuts outlook; shares sink", "Gewinnwarnung", -1),
    ("NVDA", "Q3 results beat estimates at Nvidia", "Zahlen besser", 1), ("AAPL", "Profit warning at Apple", "Gewinnwarnung", -1),
    ("NVDA", "Nvidia drops as Google in talks to sell TPUs to Meta", "Nachricht", -1), ("GOOGL", "Nvidia drops as Google in talks to sell TPUs to Meta", "Auftrag", 1),
])
def test_zwei_firmen_in_einer_schlagzeile(symbol, titel, klasse, vorzeichen):
    e = einordnen(m(titel), next(a for a in lade_config()["watchlist"] if a["symbol"] == symbol))
    assert e.klasse.startswith(klasse) and (e.stimmung > 0.15) - (e.stimmung < -0.15) == vorzeichen, e


@pytest.mark.parametrize("symbol, titel, klasse, vorzeichen", [
    ("META", "Meta raises capex forecast", "Investitionsplan geändert", 0), ("META", "Meta raises full-year revenue forecast as ad spending grows", "Prognose erhöht", 1),
    ("MSFT", "Microsoft raises capex forecast, Nvidia jumps", "Investitionsplan geändert", 0), ("TSLA", "Tesla cuts Model Y prices in China", "Preissenkung", -1),
    ("NFLX", "Netflix raises prices in the US", "Preiserhöhung", 1), ("TSLA", "Goldman raises Tesla price target to $400", "Kursziel erhöht", 1),
    ("TSLA", "Tesla China sales jump 30% in November", "Mehr Absatz", 1), ("AAPL", "iPhone sales fell 10% in China, Counterpoint says", "Weniger", -1),
    ("NVDA", "SoftBank sells entire Nvidia stake for $5.83 billion", "Großanleger steigt aus", -1), ("PLTR", "Palantir falls as Michael Burry discloses short position", "Wette", -1),
    ("GOOGL", "Berkshire Hathaway discloses new stake in Alphabet", "Großanleger", 1), ("AMZN", "AWS outage takes down major websites", "Panne", -1),
    ("GOOGL", "Google shares jump after judge rejects breakup of company", "Klage oder Ermittlung vom Tisch", 1),
    ("ORCL", "Oracle-Aktie bricht ein, nachdem Umsatz die Erwartungen verfehlt", "Zahlen schlechter", -1),
    ("TSLA", "Tesla-Aktie fällt, weil Absatz in China einbricht", "Weniger", -1), ("META", "Meta falls after company announces $25 billion bond sale", "Neue Schulden", -1),
    ("ORCL", "Oracle in talks to raise $38 billion in debt for data centers", "Neue Schulden", -1),
    ("AMZN", "Amazon Web Services outage hits thousands as company investigates", "Panne", -1), ("META", "FTC sues Meta over data breach", "Kartell", -1),
    ("NVDA", "Nvidia-Aktie steigt, nachdem Trump Verkauf von H200-Chips nach China erlaubt", "Exportregeln gelockert", 1),
])
def test_weitere_klassen(symbol, titel, klasse, vorzeichen):
    e = einordnen(m(titel), next(a for a in lade_config()["watchlist"] if a["symbol"] == symbol))
    assert e.klasse.startswith(klasse) and (e.stimmung > 0.15) - (e.stimmung < -0.15) == vorzeichen, e


@pytest.mark.parametrize("vorzeichen, symbol, titel", [
    # Wer hat vor Gericht gewonnen? Falsch herum wäre das ein teurer Fehlalarm
    (1, "META", "Judge rules in favor of Meta in FTC case"), (-1, "GOOGL", "Judge rules against Google in search case"),
    (1, "META", "Judge rules against FTC in Meta case"), (-1, "AAPL", "Court sides with Epic Games in Apple App Store fight"),
    (1, "GOOGL", "Google wins appeal against EU fine"), (-1, "AAPL", "Epic Games wins court battle against Apple"),
    (1, "META", "FTC loses case against Meta"), (-1, "AAPL", "Apple loses appeal in App Store case"),
    (1, "META", "Meta wins antitrust case as judge rejects FTC claims"), (1, "MSFT", "Judge rejects FTC bid to block Microsoft deal"),
    (-1, "AAPL", "Supreme Court rejects Apple appeal in Epic case"), (-1, "META", "Supreme Court declines to hear Meta appeal"),
    (1, "GOOGL", "EU court scraps 1.5 billion euro fine against Google"), (-1, "GOOGL", "EU court upholds 4.1 billion euro Google fine"),
    (1, "TSLA", "Appeals court overturns verdict against Tesla"), (-1, "AAPL", "Appeals court overturns verdict in favor of Apple"),
    (-1, "AAPL", "Apple shares fall after judge rules against it"), (1, "META", "Meta shares rise after judge rules in its favor"),
    (-1, "GOOGL", "Judge orders Google to sell ad exchange"), (1, "GOOGL", "Judge won't order Google to sell Chrome"),
    (1, "META", "Judge refuses to block Meta deal"), (1, "META", "Judge rules Meta is not a monopoly"),
    (-1, "GOOGL", "Google must share search data with rivals, judge rules"), (1, "TSLA", "Jury clears Tesla in Autopilot death trial"),
    (1, "TSLA", "Musk wins appeal as Delaware court restores Tesla pay package"), (-1, "AAPL", "Gericht gibt Epic im Streit mit Apple recht"),
    (1, "TSLA", "Gericht weist Klage gegen Tesla ab"), (-1, "META", "Landgericht München: Meta verliert gegen GEMA"), (1, "GOOGL", "EuGH kippt Strafe gegen Google"),
    # Noch nichts entschieden, oder es geht um jemand anderen: Der Kurs muss die Richtung zeigen
    (0, "NVDA", "Nvidia asks judge to throw out lawsuit"), (0, "GOOGL", "Google to appeal ruling in ad tech case"),
    (-1, "GOOGL", "DOJ asks judge to force Google to sell Chrome"), (0, "AAPL", "Trump wins court ruling on tariffs, Apple gains"),
    (0, "MSFT", "Court gives green light to Microsoft deal"), (0, "NVDA", "US judge blocks Trump order on AI chips, Nvidia in focus"),
])
def test_gerichtsurteile(vorzeichen, symbol, titel):
    e = einordnen(m(titel), next(a for a in lade_config()["watchlist"] if a["symbol"] == symbol))
    assert (e.stimmung > 0.15) - (e.stimmung < -0.15) == vorzeichen, e


def test_kleine_strafen_und_grossbuchstaben():
    aktien = {a["symbol"]: a for a in lade_config()["watchlist"]}
    assert einordnen(m("Disney ordered to pay $10 million over children's data"), aktien["DIS"]).wirkung == 1, "bewegt keinen Weltkonzern"
    assert einordnen(m("Disney ordered to pay $10 billion over children's data"), aktien["DIS"]).wirkung == 2
    titel = _schreibweise("$META WINS FTC ANTITRUST CASE")
    assert titel == "$META wins FTC antitrust case" and einordnen(m(titel), aktien["META"]).stimmung > 0.5
    assert einordnen(m(_schreibweise("$TSLA SHARES HALTED, NEWS PENDING")), aktien["TSLA"]).klasse == "Handel ausgesetzt"
    assert einordnen(m("Nvidia CEO says China sales resume"), aktien["NVDA"]).stimmung > 0.5


def test_promis_und_gesamtmarkt():
    aktien = lade_config()["watchlist"]
    assert ist_muell("Michael Burry says Palantir is overpriced", "CNBC") and not ist_muell("Michael Burry bets against Palantir", "Reuters")
    zoll = einordnungen(m("Trump says he will impose 100% tariffs on chips; Apple exempt", quelle="FinancialJuice"), aktien)
    assert [(a, e.klasse) for a, e in zoll] == [(None, "Zölle")], "nennt Apple, trifft aber den ganzen Markt"
    # Um das Abkommen geht es zuerst, die Chip-Regeln stehen nur am Rand. Von einer Quelle, die immer spät dran ist, zählt es nicht
    truce = "US, China extend trade truce, delaying showdown over chip curbs"
    assert [(a, e.klasse) for a, e in einordnungen(m(truce, quelle="CNBC"), aktien)] == [(None, "Handelsabkommen")] and einordnungen(m(truce, quelle="AP"), aktien) == []
    assert [a["symbol"] for a, _ in einordnungen(m("US bans chip exports to China despite trade truce", quelle="CNBC"), aktien)] == ["NVDA"]
    beide = einordnungen(m("Microsoft falls after OpenAI signs $38 billion deal with Amazon"), aktien)
    assert {a["symbol"]: e.wirkung for a, e in beide} == {"MSFT": 1, "AMZN": 2}


@pytest.mark.parametrize("symbol, titel, quelle", [
    ("AAPL", "Apple-Zulieferer streicht Stellen", "Reuters"), ("AAPL", "Apple Inc. (AAPL) Stock Forecasts", "Yahoo Finance"),
    ("AAPL", "Apple monitor tumbles to all-time low price with limited-time deal", "PC Guide"),
    ("NVDA", "Should you buy Nvidia stock before 2027?", "Nasdaq"), ("NVDA", "Nvidia vs. AMD: Which is the better buy?", "Reuters"),
    ("NVDA", "Here's why Nvidia could hit $300", "Reuters"), ("NVDA", "3 reasons to buy Nvidia stock now", "Forbes"),
    ("NVDA", "Nvidia announces results", "The Motley Fool"), ("AAPL", "If you had invested $1,000 in Apple ten years ago", "CNBC"),
    ("AAPL", "Apple-Aktie: So viel Gewinn hätte ein Investment von 2010 eingebracht", "finanzen.net"),
    ("META", "Rosen Law Firm reminds investors: Meta class action deadline", "PR Newswire"),
    ("DIS", "Form 4 Walt Disney: Dana Walden (President&Chief Creative Ofcr) For: 18 December", "Investing.com"),
    ("JPM", "Pro Medicus Limited : JPMorgan bekräftigt seine Kaufempfehlung", "MarketScreener"),
    ("JPM", "Tesla downgraded to underweight, says JPMorgan", "Reuters"), ("TSLA", "Tesla: 15% off accessories for the holidays", "Electrek"),
])
def test_werbung_und_meinung_fallen_weg(symbol, titel, quelle):
    assert einordnen(m(titel, quelle), AKTIEN[symbol]) is None


def test_richtung_wird_nicht_geraten():
    e = einordnen(m("Tesla denies report of recall"), AKTIEN["TSLA"])
    assert e.klasse.startswith("Panne") and e.stimmung == 0
    e = einordnen(m("Microsoft beats expectations but cuts full-year guidance"), AKTIEN["MSFT"])
    assert e.wirkung == 3 and e.stimmung == 0, "gute Zahlen, schlechte Prognose: offen lassen"


    e = einordnen(m("Senate rejects bill to ease chip export curbs, Nvidia falls"), AKTIEN["NVDA"])
    assert e.stimmung == 0, "abgelehnte Lockerung ist keine gute Nachricht"


@pytest.mark.parametrize("titel", [
    "Explainer-How a new US bill aims to limit chip access for China's AI giants",
    "Analysis-Nvidia faces new hurdles in China after export bill",
    "FACTBOX: Nvidia chips affected by the new export rules",
    "Why Nvidia stock is falling today",
    "Warum die Nvidia-Aktie heute fällt",
])
def test_hintergrund_ist_keine_eilmeldung(titel):
    assert ist_muell(titel, "Reuters")
    assert not ist_muell("Exclusive-Nvidia halts H20 chip production, sources say", "Reuters"), "exklusive Nachrichten sind echte Nachrichten"


def test_chipregeln_treffen_nvidia_auch_ohne_namen():
    alle = list(AKTIEN.values())

    def lage(titel, quelle="CNBC"):
        x = betroffen(titel, alle)
        return [a["symbol"] for a in x], einordnen(m(titel, quelle), x[0]) if x else None

    wer, e = lage("Trump signs AI chip export control bills into law")
    assert wer == ["NVDA"] and e.wirkung == 3 and e.stimmung < -0.5
    wer, e = lage("Trump vetoes chip export bill")
    assert wer == ["NVDA"] and e.stimmung > 0.5
    assert lage("Trump signs AI chip export control bills into law", "Irgendein Blog") == (["NVDA"], None), "ohne Namen nur aus schnellen Quellen"
    assert lage("Snack maker recalls potato chips across the US") == ([], None)
    # Das Gesetz heißt „MATCH Act“ – oft steht nur der Name da
    for titel, richtung in (("Trump signs MATCH Act into law", -1), ("Senate passes GAIN AI Act as part of defense bill", -1), ("Trump vetoes MATCH Act", 1),
                            ("Trump delays signing of Match Act", 1), ("White House: Trump declines to sign chip export bill for now", 1)):
        wer, e = lage(titel)
        assert wer == ["NVDA"] and e.wirkung == 3 and e.stimmung * richtung > 0.5, (titel, e)
    assert lage("ASML: Congressional vote on MATCH Act does not in itself introduce immediate changes to ASML's operations", "FinancialJuice") == ([], None)
    assert lage("Couples match act on stage in new Broadway show") == ([], None)
    assert lage("Apple hit by US export curbs on AI chips")[0] == ["AAPL"], "steht ein Name da, zählt der"


def test_unbekannte_quelle_braucht_den_kurs_als_bestaetigung():
    assert einordnen(m("Apple raises outlook for holiday quarter", "Reuters"), AKTIEN["AAPL"]).wirkung == 3
    assert einordnen(m("Apple raises outlook for holiday quarter", "Irgendein Blog"), AKTIEN["AAPL"]).wirkung == 2


@pytest.mark.parametrize("titel, klasse, vorzeichen", [
    ("Trump announces 25% tariffs on imported semiconductors", "Zölle", -1),
    ("Trump pauses tariffs on Mexico for 30 days", "Zölle gelockert", 1),
    ("Fed cuts rates by 25 basis points", "Zinsentscheid", 0),
    ("Fed's Powell: No rush to cut rates again", "Aussage der Notenbank", 0),
    ("Trump says new 25% tariffs on imported semiconductors will start in January", "Zölle", -1),
    ("US Supreme Court rules against Trump's reciprocal tariffs", "Gerichtsurteil zu Zöllen", 1),
    ("China to suspend rare earth export controls for one year", "Entspannung zwischen USA und China", 1),
    ("China retaliates with new export curbs on rare earths", "Streit zwischen USA und China", -1),
    ("US CPI YoY Actual 3.1% (Forecast 2.9%, Previous 2.8%)", "US-Konjunkturdaten", 0),
])
def test_marktnachrichten(titel, klasse, vorzeichen):
    e = einordnen(m(titel, "FinancialJuice"), None)
    assert e.klasse == klasse and (vorzeichen == 0 or e.stimmung * vorzeichen > 0)
    assert einordnen(m(titel, "Irgendein Blog"), None) is None, "Marktnachrichten nur aus schnellen, bekannten Quellen"


@pytest.mark.parametrize("titel, text, wirkung", [
    ("US CPI YoY Actual 3.1% (Forecast 2.9%, Previous 2.8%)",
     "Inflation (CPI) zum Vorjahr: 3,1 %, erwartet 2,9 %, zuletzt 2,8 % → höher als erwartet", -1),
    ("US Core CPI MoM Actual 0.2% (Forecast 0.3%, Previous 0.2%)",
     "Kerninflation (CPI) zum Vormonat: 0,2 %, erwartet 0,3 %, zuletzt 0,2 % → niedriger als erwartet", 1),
    ("US Non-Farm Payrolls Actual 64K (Forecast 50K, Previous -105K)",
     "Neue Jobs: 64 Tsd., erwartet 50 Tsd., zuletzt −105 Tsd. → mehr als erwartet", 0),
    ("US Continuing Jobless Claims Actual 1,923K (Forecast 1,923K)",
     "Arbeitslose mit laufender Hilfe: 1,923 Mio., erwartet 1,923 Mio. → wie erwartet", 0),
    ("US GDP growth surprises economists", None, 0), ("German CPI Actual 2.0% (Forecast 2.1%)", None, 0),
])
def test_konjunkturdaten_auf_deutsch(titel, text, wirkung):
    assert [(z.text, z.wirkung) for z in zahlenzeilen(titel)] == ([(text, wirkung)] if text else [])


def test_ueberblick_dieselbe_geschichte_nur_einmal_und_nur_gute_quellen():
    liste = [m("House passes AI export control bills, sending them to Trump amid Nvidia scandal fallout", "CNBC", 60),
             m("US House votes 331-0 to tighten AI chip export rules after Nvidia hearings", "fish4news.co.uk", 5),
             m("Nvidia launches new robotics platform", "Irgendein Blog", 5), m("Nvidia unveils Rubin Ultra chip", "Reuters", 90)]
    lage = aktuelle_lage([Quelle("q", 60, lambda: liste)], list(AKTIEN.values()), jetzt=JETZT)
    assert [x.quelle for _, x, _ in lage] == ["CNBC", "Reuters"], lage


def test_marktrelevant_nur_schnelle_quellen():
    assert marktrelevant(m("Fed's Williams: Policy is modestly restrictive", "FinancialJuice"))
    assert not marktrelevant(m("Fed's Williams: Policy is modestly restrictive", "Irgendein Blog"))


def test_firmennamen_und_saeubern():
    assert nennt("$NVDA halted", AKTIEN["NVDA"]) and nennt("Facebook owner sued", AKTIEN["META"])
    assert not nennt("Pineapple prices rise", AKTIEN["AAPL"])
    assert saeubern("Meta launches Muse Network for agents. $META") == "Meta launches Muse Network for agents."
    assert saeubern("Oracle slides on capex By Investing.com") == "Oracle slides on capex"
    assert saeubern("Exclusive-Intel wins major China AI chip commitments as Nvidia falters By Reuters") == "Intel wins major China AI chip commitments as Nvidia falters"
    assert saeubern("UPDATE 2-Nvidia shares fall") == "Nvidia shares fall" and saeubern("Exclusive rights deal for Netflix") == "Exclusive rights deal for Netflix"
    assert saeubern("Analyst backs chipmaker - NVIDIA (NASDAQ:NVDA)") == "Analyst backs chipmaker"
    assert saeubern("Fed holds rates - what now (live)") == "Fed holds rates - what now (live)"
    assert saeubern("CEO sees strong demand into 2027. $META $XYZ", list(AKTIEN.values())) == "CEO sees strong demand into 2027. (Meta)"
    assert saeubern("Meta launches Muse Network for agents. $META", list(AKTIEN.values())) == "Meta launches Muse Network for agents."
    assert _schreibweise("NVIDIA CEO SAYS US EXPORT CURBS HURT Q4 SALES") == "Nvidia CEO says US export curbs hurt Q4 sales"
    assert ist_muell("Kurz") and ist_muell("엔비디아 주가 상승 소식 전해드립니다", "한국경제")
    assert ist_muell("Netflix’s 8-Episode Crime Thriller Beats ‘Ozark’ at Its Own Game", "Collider")
    assert ist_muell("Netflix’s 8-episode crime thriller beats ‘Ozark’ at its own game", "Reuters") and ist_muell("Neue Netflix-Serie begeistert Fans weltweit")
    assert not ist_muell("Netflix raises prices for all plans in the US", "Reuters") and not ist_muell("Disney shares jump after streaming profit beats estimates")
    assert serioes("Fortune") and not serioes("Startup Fortune") and serioes("Investing.com Deutsch") and not serioes("Investing Cube")


def test_dieselbe_geschichte_nur_einmal():
    assert aehnlich("House passes AI chip export control bills", "AI chip export control bills passed by House")
    assert not aehnlich("Apple raises outlook", "Tesla recalls cars")
    g = NewsGedaechtnis([])
    g.merken("Meta raises full-year guidance", "META", "Prognose erhöht", JETZT)
    assert g.bekannt("Meta lifts its outlook for 2027", "META", "Prognose erhöht", JETZT + timedelta(minutes=20), 3)
    assert not g.bekannt("Meta lifts its outlook for 2027", "META", "Prognose erhöht", JETZT + timedelta(hours=3), 3)
    assert not g.bekannt("Meta sued by FTC over acquisitions", "META", "Kartell, Klage oder Ermittlung", JETZT + timedelta(minutes=5), 2)
    g.merken("Neu", "X", "y", JETZT + timedelta(hours=19))
    assert len(g.eintraege) == 1, "Altes wird vergessen"


def test_ticker_nimmt_nur_neues_und_frisches():
    abfragen = []
    quelle = Quelle("Reuters", 30, lambda: abfragen.append(1) or [m("Apple raises outlook", alter_min=3), m("Alte Meldung über Apple", alter_min=300)])
    kaputt = Quelle("Kaputt", 30, lambda: 1 / 0)
    protokoll = []
    t = NewsTicker([quelle, kaputt], log=protokoll.append, uhr=lambda: JETZT)
    t.alle_abfragen()
    t.alle_abfragen()
    assert [x.titel for x in t.neue()] == ["Apple raises outlook"] and t.neue() == [] and len(t.letzte(30)) == 1
    assert protokoll == ["News Kaputt: ZeroDivisionError (Versuch 1)"] and kaputt.faellig > quelle.faellig, "Pause nach Fehlern"
    t2 = NewsTicker([quelle], log=protokoll.append, uhr=lambda: JETZT)
    t2.merke_gesehen(t.kennungen())
    t2.alle_abfragen()
    assert t2.neue() == [], "nach dem Neustart kommt nichts doppelt"


class _Antwort:
    def __init__(self, status=200, text="", kopf=None):
        self.status_code, self.text, self.content, self.headers = status, text, text.encode(), kopf or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)


def test_feed_in_jeder_kodierung_lesbar(monkeypatch):
    """Die US-Notenbank schickt ihren Feed mit einer Markierung am Anfang (BOM). Als Text gelesen, kam davon keine einzige Meldung an."""
    def feed(kodierung: str) -> str:
        return (f'<?xml version="1.0" encoding="{kodierung}"?><rss><channel><item><title><![CDATA[Fed‑Chef: „Zinsen bleiben vorerst“]]></title>'
                "<link>l</link><pubDate><![CDATA[Mon, 21 Dec 2026 14:00:00 GMT]]></pubDate></item></channel></rss>")
    antwort = _Antwort()
    monkeypatch.setattr("signal_system.eilnews.requests.get", lambda *a, **k: antwort)
    q, = quellen_aus_config({"news": {"schnelle_quellen": [{"name": "US-Notenbank", "url": "https://x/feed", "sekunden": 60}]}, "watchlist": []})
    for roh in (b"\xef\xbb\xbf" + feed("utf-8").encode(), b"\r\n" + feed("utf-8").encode(), feed("windows-1252").replace("‑", "-").encode("windows-1252")):
        antwort.content, antwort.text = roh, roh.decode("latin-1")  # so rät requests, wenn der HTTP-Kopf nichts sagt
        assert [m.titel.replace("‑", "-") for m in q.holen()] == ["Fed-Chef: „Zinsen bleiben vorerst“"]
    antwort.content = b"<rss><channel></channel></rss>"
    assert q.holen() == [], "leer ist kein Fehler (bei Google heißt das: nichts Neues in der letzten Stunde)"
    antwort.content = b"<rss><channel><item>abgeschnitten"
    with pytest.raises(KeinFeed):
        q.holen()


def test_ausgefallene_quelle_faellt_auf_und_bekommt_eine_pause(monkeypatch):
    """„Zu viele Anfragen“ blieb früher unbemerkt: Der Ticker hat im selben Takt weitergefragt und wurde weiter ausgesperrt."""
    feed = "<rss><channel><item><title>Apple raises outlook</title><link>l</link><pubDate>Mon, 21 Dec 2026 14:00:00 GMT</pubDate></item></channel></rss>"
    antworten = [_Antwort(429, kopf={"Retry-After": "120"}), _Antwort(text="<html>Bitte warten</html>"), _Antwort(text=feed)]
    monkeypatch.setattr("signal_system.eilnews.requests.get", lambda *a, **k: antworten.pop(0))
    q, = quellen_aus_config({"news": {"schnelle_quellen": [{"name": "FinancialJuice", "url": "https://x/feed", "sekunden": 30}]}, "watchlist": []})
    protokoll = []
    t = NewsTicker([q], log=protokoll.append, uhr=lambda: datetime(2026, 12, 21, 14, 5, tzinfo=timezone.utc))
    t.abfragen(q)
    assert 119 < q.faellig - time.monotonic() < 122 and protokoll == ["News FinancialJuice: HTTP 429 (Versuch 1)"], "Die Quelle sagt selbst, wie lange"
    t.abfragen(q)
    assert q.fehler == 2 and 118 < q.faellig - time.monotonic() < 121, "Sperrseite statt Feed zählt auch, die Pause verdoppelt sich"
    t.abfragen(q)
    assert q.fehler == 0 and [x.titel for x in t.neue()] == ["Apple raises outlook"]
    assert t.bericht() == "FinancialJuice 1 gut, 1× HTTP 429, 1× KeinFeed" and t.bericht() == "alle 1 ohne Ausfall"


def test_ueberblick_fragt_nicht_doppelt_und_ueberbrueckt_ausfaelle():
    gefragt = []
    q = Quelle("CNBC", 60, lambda: gefragt.append(1) or [m("Apple raises outlook", "CNBC", 20)])
    NewsTicker([q], uhr=lambda: JETZT).alle_abfragen()
    lage = aktuelle_lage([q], list(AKTIEN.values()), jetzt=JETZT)
    lage[0][1].titel = "verändert"
    assert len(gefragt) == 1 and aktuelle_lage([q], list(AKTIEN.values()), jetzt=JETZT)[0][1].titel == "Apple raises outlook"
    q.antwort, q.fehler, q.holen = (q.antwort[0] - 600, q.antwort[1]), 1, lambda: 1 / 0
    assert len(aktuelle_lage([q], list(AKTIEN.values()), jetzt=JETZT)) == 1, "Quelle gerade gesperrt: die Antwort von eben zählt noch"


@pytest.mark.parametrize("titel", [
    "Meta To $880? Here Are 10 Top Analyst Forecasts For Tuesday", "Top Wall Street Forecasters Revamp Meta Expectations Ahead Of Q4 Earnings",
    "This Meta Analyst Turns Bullish; Here Are Top 5 Upgrades For Tuesday", "Meta Platforms Inc. stock underperforms Monday when compared to competitors",
    "Meta Likely To Report Higher Q4 Earnings; These Most Accurate Analysts Revise Forecasts Ahead Of Earnings Call"])
def test_taegliche_listen_sind_keine_nachricht(titel):
    assert not [x for x in einordnungen(m(titel, "Benzinga"), list(AKTIEN.values())) if x[1].wirkung], titel


@pytest.mark.parametrize("anbieter, titel", [
    ("GlobeNewswire", "NVIDIA Corp. (NASDAQ: NVDA) INVESTIGATION ALERT: Portnoy"),
    ("PR Newswire", "SEC Probe: Investors Who Lost Money on Nvidia Should Contact Robbins Geller"),
    ("Gwinnett Daily Post", "GOOGL, GOOG, GOOGM, GOOGN Investors Have Opportunity to Lead Alphabet Inc. Securities Lawsuit"),
    ("Business Wire", "Bronstein, Gewirtz & Grossman Reminds Shareholders of Nvidia Lawsuit"),
])
def test_anwaltswerbung_ist_keine_nachricht(anbieter, titel):
    assert ist_muell(titel, anbieter)


def test_echte_ermittlung_wegen_wertpapierbetrug_ist_eine_nachricht():
    e = einordnen(m("SEC opens securities fraud investigation into Nvidia", "Reuters"), AKTIEN["NVDA"])
    assert e.klasse == "Kartell, Klage oder Ermittlung" and e.wirkung == 3 and e.stimmung < 0


@pytest.mark.parametrize("symbol, anbieter, titel", [
    ("ORCL", "Reuters", "Introducing Oracle Fusion Claw"),
    ("ORCL", "Reuters", "Mastek Completes Oracle Fusion Cloud Go-Live Across Eight Dubai Investments Group Entities"),
    ("AMZN", "Barron's", "This Agent Points Shoppers to Buy Things via Amazon’s Alexa"),
    ("NFLX", "Reuters", "‘From’ Had Netflix’s Longest No. 1 Streak for an Acquired Show Since ‘Suits’"),
    ("META", "Reuters", "Project Vellum was Meta's plan to buy and destroy 20 million books, report says"),
    ("GOOGL", "Reuters", "Dutch prosecutors say ShinyHunters hacking probe suspect ordered murder of Google researcher"),
    ("NFLX", "Reuters", "City of Austin Sues Texas Comptroller to Keep Netflix Tax Dollars Flowing"),
    ("AMZN", "Investing.com", "Vistra Energy: BMO Kapital hebt Kursziel nach Atom-Deal mit Amazon auf $201 an"),
    ("AMZN", "Reuters", "BMO raises price target on Vistra after nuclear deal with Amazon"),
    ("MU", "Reuters", "Donghui Lu Takes on Expanded Micron Leadership Role in Asia"),
    ("JPM", "Reuters", "JPMorgan Estimates 2027 Bond Issuance Will Surge to $450 Billion"),
    ("GOOGL", "Reuters", "Wall St posts fourth day of gains as Alphabet, Meta climb"),
    ("ORCL", "Reuters", "Oracle Commodity Holding reduces exercise price of warrants"),
    ("AMZN", "Reuters", "Amazon Kindle Paperwhite Kids sees price cut to $149.99"),
    ("ORCL", "SeekingAlpha", "SA analyst upgrades/downgrades: ORCL, AMD, GAP, BIIB"),
    ("AMD", "Reuters", "Tuesday's analyst upgrades and downgrades: AMD, Gap and Biogen"),
    ("AMD", "MLQ.ai", "Chip stocks sink 5.6% as export bill nears Trump; AMD and Lam drop 7%"),
    ("MSFT", "Reuters", "Microsoft Stock Holds Steady as Chip Stocks Sink on Export Bill, After Its Best Four-Day Run Since August"),
    ("NVDA", "Investing.com", "Nasdaq sheds over 1% as new U.S. chip export curbs dent year-end rally hopes"),
    ("AMD", "Handelsblatt", "Chip-Aktien unter Druck: Nvidia, AMD und Micron verlieren"),
    ("NVDA", "Fox News", "“Rich People Do Get Away With Things” — Reacting to the Nvidia Scandal | Tomi Lahren is Fearless"),
])
def test_klingt_nur_wie_eine_nachricht(symbol, anbieter, titel):
    """Alles echte Schlagzeilen vom 21. und 22.12.2026, die falsch beschriftet durchgekommen wären."""
    e = next((e for a, e in einordnungen(m(titel, anbieter), list(WATCHLIST.values())) if a and a["symbol"] == symbol), None)
    assert e is None or e.wirkung == 0, e


@pytest.mark.parametrize("symbol, titel, klasse, richtung", [
    ("NVDA", "Nvidia to buy Hugging Face for $13 billion", "Übernahme oder Beteiligung", 0),
    ("NVDA", "Nvidia nears deal to buy AI chip startup Enfabrica", "Übernahme oder Beteiligung", 0),
    ("AMD", "OpenAI to buy $10 billion of AMD chips", "Auftrag oder Partnerschaft", 1),
    ("NFLX", "Fusion von Netflix und Warner geplatzt", "Übernahme oder Beteiligung", 0),
    ("AMZN", "Amazon sues Perplexity over AI shopping agent", "Klage gegen andere", 0),
    ("AAPL", "Musk's xAI sues Apple and OpenAI over App Store rankings", "Kartell, Klage oder Ermittlung", -1),
    ("MSFT", "Microsoft investigates Teams login issues", "Panne, Rückruf oder Hackerangriff", -1),
    ("NVDA", "Investigations deepen around Nvidia and Jensen Huang", "Kartell, Klage oder Ermittlung", -1),
    ("NVDA", "Nvidia's troubles spur shareholder push for boardroom changes", "Druck der Aktionäre", 0),
    ("MU", "Micron falls as Citi cuts price target", "Kursziel gesenkt", -1),
    ("AAPL", "Apple announces plan to buy back $100 billion in shares", "Aktienrückkauf, Split oder Dividende", 1),
    ("AMD", "Goldman upgrades AMD to buy, downgrades Intel", "Hochgestuft", 1),
    ("AMD", "Citi downgrades Nvidia, upgrades AMD", "Hochgestuft", 1),
    ("NVDA", "Citi downgrades Nvidia and upgrades AMD", "Herabgestuft", -1),
    ("NVDA", "Citi upgrades AMD and Nvidia, downgrades Intel", "Hochgestuft", 1),
    ("AMD", "Chip stocks tumble as Trump signs export bill, AMD down 6%", "Exportregeln und Verbote", -1),
    ("NVDA", "Nvidia shares steady as Trump signs chip export bill", "Exportregeln und Verbote", -1),
    ("MSFT", "Microsoft shares flat as FTC opens antitrust probe into cloud unit", "Kartell, Klage oder Ermittlung", -1),
    ("AMZN", "Amazon stock little changed after Q3 results miss estimates", "Zahlen schlechter als erwartet", -1),
])
def test_richtige_nachrichten_bleiben(symbol, titel, klasse, richtung):
    e = next(e for a, e in einordnungen(m(titel, "Reuters"), list(WATCHLIST.values())) if a and a["symbol"] == symbol)
    assert e.klasse == klasse and (e.stimmung > 0.15) - (e.stimmung < -0.15) == richtung, e


@pytest.mark.parametrize("symbol, titel, klasse", [
    ("NVDA", "S&P downgrades Nvidia to 'AA-'; outlook negative", "Kreditwürdigkeit herabgestuft"),   # 22.12.2026, 18:03
    ("NVDA", "S&P cuts Nvidia's credit rating to AA- on export curbs, governance concerns", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "Nvidia Cut to AA- by S&P on China Export Curbs", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "Moody's downgrades Nvidia to Aa3", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "Nvidia shares extend losses after S&P credit downgrade", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "S&P Global lowers Nvidia rating, cites China risk", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "Nvidia loses its AA rating as S&P cites leadership turmoil", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "S&P senkt Kreditrating von Nvidia auf AA-", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "Ratingagentur S&P stuft Nvidia herab", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "S&P senkt Bonitätsrating von NVIDIA – Negativer Ausblick wegen Governance-Bedenken", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "Nvidia-Aktie: S&P senkt die Bonitätsnote – am Geld liegt es nicht", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "S&P stuft Nvidia-Bonität ab", "Kreditwürdigkeit herabgestuft"),
    ("ORCL", "Moody's senkt Kreditnote von Oracle", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "S&P cuts Nvidia outlook to negative", "Kreditwürdigkeit in Gefahr"),
    ("NVDA", "Moody's cuts Nvidia's outlook to negative from stable", "Kreditwürdigkeit in Gefahr"),
    ("NVDA", "Moody's places Nvidia ratings on review for downgrade", "Kreditwürdigkeit in Gefahr"),
    ("NVDA", "Fitch Revises Nvidia Outlook to Negative; Affirms at 'AA-'", "Kreditwürdigkeit in Gefahr"),
    ("NVDA", "S&P puts Nvidia's AA credit rating on downgrade watch over governance", "Kreditwürdigkeit in Gefahr"),
    ("ORCL", "Moody's lowers Oracle outlook to negative on AI debt", "Kreditwürdigkeit in Gefahr"),
    ("NVDA", "Nvidia risks downgrade at Moody's over governance", "Kreditwürdigkeit in Gefahr"),
    ("NVDA", "S&P says it could cut Nvidia's rating again within two years", "Kreditwürdigkeit in Gefahr"),
    ("NVDA", "Nvidia's credit rating downgraded to AA-", "Kreditwürdigkeit herabgestuft"),
    ("NVDA", "S&P cuts Nvidia’s credit rating, warns of another downgrade over China risks", "Kreditwürdigkeit herabgestuft"),   # 22.12.2026, 21:10
    ("NVDA", "Nvidia’s credit downgrade tightens financing risks for neoclouds: analysis", "Kreditwürdigkeit herabgestuft"),     # 22.12.2026, 21:37
    ("NVDA", "S&P affirms Nvidia at 'AA', cuts outlook to negative", "Kreditwürdigkeit in Gefahr"),
    ("ORCL", "S&P upgrades Oracle to 'BBB+'; outlook stable", "Kreditwürdigkeit hochgestuft"),
    ("ORCL", "Moody's raises Oracle outlook to positive", "Kreditausblick verbessert"),
    ("NVDA", "S&P removes Nvidia from CreditWatch negative", "Kreditausblick verbessert"),
])
def test_urteil_einer_ratingagentur_ist_keine_gewinnwarnung(symbol, titel, klasse):
    e = einordnen(m(titel, "Reuters"), AKTIEN.get(symbol) or WATCHLIST[symbol])
    assert (e.klasse, e.wirkung) == (klasse, 2) and (e.stimmung < 0) == ("Gefahr" in klasse or "herab" in klasse), e


def test_ratingagentur_nur_einmal_melden():
    """Am 22.12.2026 um 18:03 kam das Urteil von S&P, danach schreiben es alle anderen ab. Moody's wäre dagegen neu."""
    g = NewsGedaechtnis([])
    g.merken("S&P downgrades Nvidia to 'AA-'; outlook negative", "NVDA", "Herabgestuft", JETZT)  # so stand es noch im alten Zustand
    for minuten, titel in ((9, "Nvidia Cut to AA- by S&P on China Export Curbs"), (25, "S&P cuts Nvidia outlook to negative after lowering rating"),
                           (187, "S&P cuts Nvidia’s credit rating, warns of another downgrade over China risks"),
                           (200, "Nvidia shares extend losses after S&P credit downgrade"),
                           (214, "Nvidia’s credit downgrade tightens financing risks for neoclouds: analysis"), (260, "Nvidia's credit rating cut on governance worries")):
        e, zeit = einordnen(m(titel, "Reuters"), AKTIEN["NVDA"]), JETZT + timedelta(minutes=minuten)
        assert e.klasse.startswith("Kredit"), (titel, e)
        assert g.bekannt(titel, "NVDA", e.klasse, zeit, e.wirkung) and g.gezeigt(titel, "NVDA", e.klasse, zeit, e.wirkung), titel
    neu = "Moody's downgrades Nvidia to Aa3"
    assert not g.bekannt(neu, "NVDA", "Kreditwürdigkeit herabgestuft", JETZT + timedelta(minutes=30), 2)
    assert not g.bekannt("S&P cuts Oracle rating to BBB-", "ORCL", "Kreditwürdigkeit herabgestuft", JETZT + timedelta(minutes=30), 2)


def test_ratingagentur_verwechslungen():
    nvda = AKTIEN["NVDA"]
    assert einordnen(m("Fitch affirms Nvidia at AA; outlook stable", "Reuters"), nvda).wirkung == 0
    for titel in ("S&P 500 falls as Nvidia downgrade weighs", "Citi downgrades Nvidia to neutral", "Nvidia cuts outlook as China sales dry up"):
        e = einordnen(m(titel, "Reuters"), nvda)
        assert e is None or not e.klasse.startswith("Kredit"), (titel, e)
    e = einordnen(m("S&P downgrades Boeing to junk, Nvidia unaffected", "Reuters"), nvda)
    assert e is None or not e.klasse.startswith("Kredit"), "das Urteil gilt Boeing"


def test_kleinigkeit_aus_unbekannter_quelle_zaehlt_nicht():
    """„Apple iMac M6 Launched in Nepal“ und „Elon Musk claims …“ kamen am 22.12.2026 kurz nach der Eröffnung als eigene Meldung."""
    assert einordnen(m("Apple iMac M6 launches in Kathmandu", "NepaliTelecom"), AKTIEN["AAPL"]).wirkung == 0
    assert einordnen(m("Apple launches new iPad mini", "CNBC"), AKTIEN["AAPL"]).wirkung == 1
    assert einordnen(m("Microsoft investigating major outage impacting Xbox Live", "MySA"), AKTIEN["MSFT"]).wirkung == 1  # wichtige Art: Der Kurs muss es bestätigen


def test_betrug_ist_nur_dann_ein_alarm_wenn_es_um_die_firma_geht():
    jpm, nvda = WATCHLIST["JPM"], AKTIEN["NVDA"]
    assert not einordnen(m("JPMorgan rolls out AI tool to fight fraud"), jpm).kritisch
    assert not einordnen(m("Nvidia accused of fraud by short seller", "Some Blog"), nvda).kritisch
    e = einordnen(m("Nvidia accused of accounting fraud in short seller report"), nvda)
    assert e.kritisch and e.wirkung == 3 and e.stimmung < 0


def test_meinungsartikel_mit_boersenkuerzel_ist_keine_nachricht():
    """Kam am 22.12.2026 als „Micron: Zahlen besser als erwartet“, während die Aktie 5,6 % verlor."""
    assert ist_muell("Micron Fell After A Record Quarter, And That's The Opportunity (NASDAQ:MU)", "Seeking Alpha")
    assert ist_muell("NVIDIA (NASDAQ:NVDA) Shares Down 4.5% - Here's Why", "MarketBeat")
    assert not ist_muell("Meta Platforms (NASDAQ: META) Announces Quarterly Cash Dividend", "PR Newswire")
    e = einordnen(m("Meta falls after a record quarter as spending worries grow"), AKTIEN["META"])
    assert e is None or e.klasse != "Zahlen besser als erwartet"
    assert einordnen(m("Meta posts record revenue on strong ad demand"), AKTIEN["META"]).klasse == "Zahlen besser als erwartet"


def test_top_als_verb_zaehlt_weiter():
    for titel in ("Meta earnings top estimates on strong ad sales", "Meta tops Wall Street forecasts", "Meta quarterly revenue easily top analyst expectations"):
        assert einordnen(m(titel), AKTIEN["META"]).klasse == "Zahlen besser als erwartet", titel


def test_chipgesetz_ohne_firmennamen_zaehlt_von_jeder_serioesen_quelle():
    for anbieter, titel, stimmung in (("ABC News", "Trump signs chip export bill into law", -1), ("Punchbowl News", "Trump to veto chip export bill, sources say", 1),
                                      ("South China Morning Post", "China vows countermeasures over US chip export act", -1)):
        (aktie, e), = einordnungen(m(titel, anbieter), list(AKTIEN.values()))
        assert aktie["symbol"] == "NVDA" and e.wirkung == 3 and e.stimmung * stimmung > 0, (titel, e)
    assert not [x for x in einordnungen(m("Trump signs chip export bill into law", "Irgendein Blog"), list(AKTIEN.values())) if x[1].wirkung], "Unbekannte nicht"


def test_ueberblick_zur_aktie_des_tages_reicht_bis_zum_letzten_us_schluss(monkeypatch):
    """Die laufenden Google-Feeds reichen nur eine Stunde zurück: Mittags fehlte dort die Exklusivmeldung vom Morgen."""
    def punkt(titel, quelle, vor_minuten):
        zeit = (JETZT - timedelta(minutes=vor_minuten)).strftime("%a, %d %b %Y %H:%M:%S GMT")
        return f"<item><title>{titel} - {quelle}</title><link>https://x/{len(titel)}</link><pubDate>{zeit}</pubDate><source url='https://x'>{quelle}</source></item>"
    gefragt = []

    def holen(url, **k):
        gefragt.append(url)
        if len(gefragt) == 1:
            return _Antwort(429)
        return _Antwort(text="<rss><channel>" + punkt("Intel wins major China AI chip commitments as Nvidia falters", "Reuters", 420)
                        + punkt("YieldMax NVDA Performance ETF declares $0.15 dividend", "Seeking Alpha", 20) + "</channel></rss>")
    monkeypatch.setattr("signal_system.eilnews.requests.get", holen)
    monkeypatch.setattr("signal_system.eilnews.time.sleep", lambda s: None)
    laufend = [Quelle("Google NVDA en", 120, lambda: [m("Nvidia CEO visits Taipei night market", "Reuters", 10)]), Quelle("Google AAPL en", 300, lambda: 1 / 0),
               Quelle("CNBC", 60, lambda: [m("Nvidia hit with new U.S. export curbs on AI chips to China", "CNBC", 30)])]
    lage = fokus_lage(laufend, list(AKTIEN.values()), ["NVDA"], 17.3, jetzt=JETZT)
    assert [(e.klasse, x.quelle) for _, x, e in lage] == [("Exportregeln und Verbote", "CNBC"), ("Konkurrenz", "Reuters")], lage
    assert all("when%3A17h" in u and "Nvidia" in u for u in gefragt) and any("site%3Areuters.com" in u for u in gefragt) and len(gefragt) >= 3, "nach einer Absage noch einmal"
    gefragt.clear()
    ohne = fokus_lage([Quelle("Test", 60, lambda: [m("Nvidia CEO visits Taipei night market", "Reuters", 10)])], list(AKTIEN.values()), ["NVDA"], 17, jetzt=JETZT)
    assert [e.wirkung for _, _, e in ohne] == [0] and not gefragt, "Unwichtiges nur, wenn es sonst nichts gibt; ohne Google kein Rückblick"


def test_google_sucht_mit_allen_namen_der_firma(monkeypatch):
    """22.12.2026: Im Überblick zu Alphabet fehlte Italiens Ermittlung – gesucht wurde nur nach „Alphabet“, geschrieben hatten alle „Google“."""
    from urllib.parse import unquote_plus
    from signal_system.news import feeds_fuer_aktie
    alphabet = {"symbol": "GOOGL", "name": "Alphabet", "region": "US", "suche": ["Alphabet", "Google"], "auch": ["YouTube"]}
    gefragt = []
    monkeypatch.setattr("signal_system.eilnews.requests.get", lambda url, **k: gefragt.append(unquote_plus(url)) or _Antwort(text="<rss><channel></channel></rss>"))
    for q in rueckblick_quellen([alphabet], 20) + [q for q in quellen_aus_config({"news": {}, "watchlist": [alphabet]}) if q.name.startswith("Google")]:
        q.holen()
    assert len(gefragt) == 4 and all('q=("Alphabet" OR "Google") ' in u for u in gefragt), gefragt
    assert all('("Alphabet" OR "Google")' in unquote_plus(u) for u, name in feeds_fuer_aktie(alphabet) if name == "Google News")
    assert 'q="Nvidia" Aktie' in unquote_plus(feeds_fuer_aktie(AKTIEN["NVDA"])[1][0]), "ein Name braucht keine Klammer"


def test_ueberblick_mit_zwei_aktien_kommt_jede_dran():
    """22.12.2026: Fünf Meldungen zu Nvidia hatten Italiens Steuerermittlung gegen Google verdrängt."""
    alphabet = {"symbol": "GOOGL", "name": "Alphabet", "region": "US", "suche": ["Alphabet", "Google"]}
    quelle = Quelle("Test", 60, lambda: [m(*x) for x in (
        ("House passes AI export control bills, sending them to Trump amid Nvidia scandal fallout", "CNBC", 900),
        ("S&P downgrades Nvidia rating to 'AA-'", "Reuters", 20),
        ("Intel wins major China AI chip commitments as Nvidia falters", "Reuters", 77),
        ("Nvidia Struck Gold in China With Compliance Shortcuts and Workarounds", "WSJ", 89),
        ("Jensen Huang says Nvidia has an emergency succession plan, but no heir apparent", "Investing.com", 30),
        ("EXCLUSIVE: Italy widens VAT crackdown to Spotify, TikTok and Google", "Reuters", 400),
        ("GM partners with Google on in-car AI assistant", "Reuters", 60))])
    watchlist = [AKTIEN["NVDA"], alphabet]
    beide = fokus_lage([quelle], watchlist, ["NVDA", "GOOGL"], 17, jetzt=JETZT)
    assert sorted(s for s, _, _ in beide) == ["GOOGL", "GOOGL", "NVDA", "NVDA", "NVDA"], [(s, x.titel) for s, x, _ in beide]
    assert any("Italy" in x.titel for _, x, _ in beide) and [e.wirkung for _, _, e in beide] == sorted((e.wirkung for _, _, e in beide), reverse=True)
    assert len(fokus_lage([quelle], watchlist, ["NVDA"], 17, jetzt=JETZT)) == 5, "eine Aktie allein bekommt alle Plätze"


@pytest.mark.parametrize("titel, klasse", [
    ("Google voluntarily dismisses lawsuit against SerpApi", "Nachricht"),   # 22.12.2026: Google hatte selbst geklagt
    ("Google drops its patent lawsuit against Sonos", "Nachricht"),
    ("Google zieht Klage gegen SerpApi zurück", "Nachricht"),
    ("Judge dismisses Google's lawsuit against SerpApi", "Nachricht"),
    ("US-Justizministerium zieht Klage gegen Google zurück", "Klage oder Ermittlung vom Tisch"),
    ("Kartellklage gegen Google eingereicht", "Kartell, Klage oder Ermittlung"),
    ("DOJ drops antitrust case against Google", "Klage oder Ermittlung vom Tisch"),
    ("Epic Games drops lawsuit against Google", "Klage oder Ermittlung vom Tisch"),
    ("Judge dismisses antitrust lawsuit against Google", "Klage oder Ermittlung vom Tisch"),
    ("Google wins as court dismisses privacy lawsuit against search giant", "Klage oder Ermittlung vom Tisch"),
    ("Google Slaps the Pixel 10 Into Price Cut Territory of Legends", "Nachricht"),
    ("Google’s Pixel 11 series is getting a price hike in 2027, but not for everyone", "Nachricht"),
    ("Google raises Workspace prices for businesses", "Preiserhöhung"),
])
def test_google_als_klaeger_und_preise_von_nebensachen(titel, klasse):
    e = einordnen(m(titel, "Reuters"), {"symbol": "GOOGL", "name": "Alphabet", "region": "US", "suche": ["Alphabet", "Google"]})
    assert (e.klasse if e else "Nachricht") == klasse and (klasse != "Nachricht" or e is None or e.wirkung == 0), e


@pytest.mark.parametrize("titel, verbot", [
    ("Nvidia CEO Huang details compliance overhaul to rebuild trust, curb export-control leaks", False),   # 22.12.2026
    ("Nvidia tightens export-control compliance after internal review", False),
    ("Nvidia overhauls compliance after US bars chip exports to China", True),
    ("Nvidia faces new U.S. export controls on AI chips", True),
])
def test_eigene_kontrollen_der_firma_sind_kein_neues_verbot(titel, verbot):
    e = einordnen(m(titel, "Reuters"), AKTIEN["NVDA"])
    assert (e is not None and e.klasse == "Exportregeln und Verbote" and e.wirkung == 3) is verbot, e


def test_ueberblick_nennt_jedes_thema_zuerst_einmal():
    """Echte Schlagzeilen vom 22.12.2026: Dreimal das Chip-Gesetz verdrängte Intel und das Wall Street Journal."""
    quelle = Quelle("Test", 60, lambda: [m(*x) for x in (
        ("European shares up, US stocks set to fall on US chip curbs", "Reuters", 45),
        ("Nvidia and ASML’s stocks fall after Congress passes the Match Act. Why Beijing may hold its fire.", "MarketWatch", 49),
        ("New US Chip Curbs Undercut Trade Truce, Daring China to Hit Back", "Bloomberg.com", 150),
        ("House passes AI export control bills, sending them to Trump amid Nvidia scandal fallout", "CNBC", 900),
        ("China’s commerce ministry on US export control act: if US persists, China will firmly adopt countermeasures", "FinancialJuice", 450),
        ("Hugging Face CEO tells Warren to back off Nvidia acquisition opposition", "The Hill", 1010),
        ("Intel wins major China AI chip commitments as Nvidia falters", "Investing.com", 77),
        ("Nvidia Struck Gold in China With Compliance Shortcuts and Workarounds", "WSJ", 89))])
    lage = fokus_lage([quelle], list(AKTIEN.values()), ["NVDA"], 17, jetzt=JETZT)
    assert [x.quelle for _, x, _ in lage] == ["MarketWatch", "The Hill", "FinancialJuice", "Investing.com", "WSJ"], [(x.titel, e.klasse) for _, x, e in lage]


def test_google_nach_der_ersten_absage_gleich_noch_einmal():
    def nein():
        raise RuntimeError("HTTP 429")
    q = Quelle("Google NVDA en", 120, nein)
    t = NewsTicker([q], log=lambda z: None)
    pausen = []
    for _ in range(3):
        t.abfragen(q)
        pausen.append(round(q.faellig - time.monotonic()))
    assert pausen == [30, 240, 480], "eine einzelne Absage kostet nur 30 Sekunden, erst danach wird die Pause lang"


def test_google_abfragen_verteilen_sich_ueber_den_takt():
    quellen = [Quelle(f"Google {s} {l}", 120 if s == "NVDA" else 300, lambda: []) for s in ("AAPL", "NVDA", "MSFT", "TSLA", "META", "MU") for l in ("de", "en")]
    andere = [Quelle(f"q{i}", 20, lambda: []) for i in range(12)]
    t = NewsTicker([*quellen, *andere])
    jetzt = time.monotonic()
    t._verteilen()
    start = {q.name: q.faellig - jetzt for q in t.quellen}
    assert start["Google NVDA de"] < 2 and 55 < start["Google NVDA en"] < 65, "Aktie des Tages zuerst"
    rest = sorted(v for n, v in start.items() if n.startswith("Google ") and "NVDA" not in n)
    assert all(b - a > 25 for a, b in zip(rest, rest[1:])) and rest[-1] < 300, "kein Schwung gleichzeitiger Anfragen"
    assert max(v for n, v in start.items() if n.startswith("q")) < 7


def test_ueberblick_nimmt_was_der_ticker_im_takt_geholt_hat():
    gefragt = []
    q = Quelle("Google AAPL en", 300, lambda: gefragt.append(1) or [Meldung("Apple raises outlook", "", "Reuters", JETZT)])
    q.aktuell()
    q.antwort = (time.monotonic() - 250, q.antwort[1])
    assert aktuelle_lage([q], list(AKTIEN.values()), jetzt=JETZT)[0][1].titel == "Apple raises outlook" and len(gefragt) == 1
    q.antwort = (time.monotonic() - 350, q.antwort[1])
    aktuelle_lage([q], list(AKTIEN.values()), jetzt=JETZT)
    assert len(gefragt) == 2, "älter als der eigene Takt: neu fragen"


def test_sofort_fragt_nur_die_quellen_der_aktie():
    gefragt = []
    quellen = [Quelle(n, 60, lambda n=n: gefragt.append(n) or []) for n in ("CNBC", "Yahoo NVDA", "Google NVDA de", "Yahoo AAPL")]
    NewsTicker(quellen, uhr=lambda: JETZT).sofort("NVDA")
    assert sorted(gefragt) == ["Google NVDA de", "Yahoo NVDA"]


def test_ueberblick_wichtigstes_zuerst():
    quellen = [Quelle("a", 60, lambda: [m("Apple launches new iPad app", alter_min=5), m("Nvidia hit with new U.S. export curbs on AI chips", alter_min=200),
                                        m("Tesla to partner with Uber on robotaxis", alter_min=2000)]),
               Quelle("b", 60, lambda: [m("Nvidia hit by new export curbs on AI chips, U.S. says", "CNBC", 190)]),
               Quelle("kaputt", 60, lambda: 1 / 0)]
    lage = aktuelle_lage(quellen, list(AKTIEN.values()), jetzt=JETZT)
    assert [s for s, _, _ in lage] == ["NVDA", "AAPL"], "wichtigste zuerst, Doppeltes und Altes weg"


def test_telegram_vorschau():
    seite = ('<div class="tgme_widget_message_wrap"><div data-post="marketfeed/77"><div class="tgme_widget_message_text js">*NVIDIA HALTS H20 '
             'PRODUCTION &amp; TELLS SUPPLIERS<br/>second line</div><time datetime="2026-12-21T14:59:30+00:00"></time></div>')
    x, = lies_telegram(seite, "marketfeed")
    assert x.titel == "Nvidia halts H20 production & tells suppliers" and x.link == "https://t.me/marketfeed/77"
    assert x.zeit == datetime(2026, 12, 21, 14, 59, 30, tzinfo=timezone.utc)
    x, = lies_telegram(seite.replace("*NVIDIA HALTS H20 PRODUCTION &amp; TELLS SUPPLIERS<br/>second line", "🇺🇸 US GDP QoQ Final Actual 4.3% (Forecast 3.3%)<br/>"
                                     "US Core PCE Price Index MoM Actual 0.2% (Forecast 0.2%)"), "FinancialJuice")
    assert lies_telegram(seite.replace("*NVIDIA HALTS H20 PRODUCTION &amp; TELLS SUPPLIERS", "UK GDP QoQ Actual 0.6% (Forecast 0.7%, Previous 0.7%)|FJ"), "FJ")[0].titel.endswith("0.7%)")
    assert [z.name for z in zahlenzeilen(x.titel)] == ["Wirtschaftswachstum (BIP, aufs Jahr gerechnet)", "Kerninflation (PCE) zum Vormonat"]


def test_quellen_aus_der_config():
    from signal_system.config import lade_config
    cfg = lade_config()
    cfg["watchlist"] = [AKTIEN["NVDA"]]
    namen = [q.name for q in quellen_aus_config(cfg)]
    assert "Telegram marketfeed" in namen and namen[-3:] == ["Yahoo NVDA", "Google NVDA de", "Google NVDA en"]


# ---------------------------------------------------------------- Prüfliste mit der echten Watchlist
WATCHLIST = {a["symbol"]: a for a in lade_config(str(ORDNER / "config.yaml"))["watchlist"]}


@pytest.mark.parametrize("symbol, titel, quelle, soll", [  # soll: "weg" oder (Klasse, Wirkung von, bis, Vorzeichen), "*"/None = egal
    # echte Schlagzeilen vom 21./22.12.2026
    ("NVDA", "US passes bill to restrict AI chip exports after Nvidia scandal", "The Times", ("Exportregeln und Verbote", 2, 3, -1)),
    ("NVDA", "US Congress unanimously passes 'sweeping' AI chip export controls amid Nvidia scandal fallout", "LBC", ("Exportregeln und Verbote", 2, 3, -1)),
    ("NVDA", "Democrats' agenda takes shape: Obamacare, DEI and Nvidia's $13B deal", "Fox Business", ("Nachricht", 0, 0, None)),
    ("NVDA", "Senators question Nvidia's $13 billion deal with OpenAI", "Reuters", ("Nachricht", 0, 1, None)),
    ("NVDA", "Lawmakers approve Nvidia's $13B deal with Saudi Arabia", "Reuters", ("Auftrag oder Partnerschaft", 2, 2, 1)),
    ("NVDA", "Nvidia signs $13B deal with xAI", "CNBC", ("Auftrag oder Partnerschaft", 2, 2, 1)),
    ("PLTR", "Michael Burry exits Nvidia position, reopens Palantir short", "SeekingAlpha", ("Wette auf fallende Kurse", 2, 2, -1)),
    ("NVDA", "Michael Burry exits Nvidia position, reopens Palantir short", "SeekingAlpha", ("Großanleger steigt aus", 1, 2, -1)),
    ("NVDA", "‘Biggest Bear’ Burry Flips to Bullish on Nvidia, Buys Long-Dated Calls", "Reuters", ("*", 0, 2, None)),
    ("MSFT", "Microsoft’s Voluntary Buyout Offer Closes; At Least 3,000 Employees Might Leave The Company", "Reuters", ("Stellenabbau", 1, 1, 0)),
    ("MSFT", "Amy Coleman’s Microsoft Buyout Memo: Why Some Top Employees Are Taking the Exit Offer", "Reuters", ("Stellenabbau", 1, 1, 0)),
    ("META", "Amazon strikes deal with AI agent Instinct for shopping suggestions, a shift after blocking Meta’s Muse", "Fortune", ("*", 0, 1, None)),
    ("AMZN", "Amazon strikes deal with AI agent Instinct for shopping suggestions, a shift after blocking Meta’s Muse", "Fortune", ("Auftrag oder Partnerschaft", 2, 2, 1)),
    ("LLY", "AbbVie boosts obesity drug portfolio with $2.2B deal for Zepbound challenger", "BioPharma Dive", ("Konkurrenz", 1, 1, -1)),
    ("LLY", "AbbVie takes on Eli Lilly and Novo Nordisk with $2.2 billion obesity drug deal", "Proactive", ("Konkurrenz", 1, 1, -1)),
    ("AMZN", "Granola bars sold at Walmart & Amazon recalled over choking and dental risks", "Reuters", "weg"),
    ("GOOGL", "Revolgy, a Leading Google Cloud Partner, Is Acquired by Sela Cloud", "Onvista", "weg"),
    ("AAPL", "The best iPads to buy in 2026: We tested every tablet in Apple’s lineup", "Mashable", "weg"),
    ("MSFT", "I took Microsoft's retirement buyout in my 50s. I'm pivoting to working with my hands and volunteering.", "Business Insider", "weg"),
    ("MSFT", "Microsoft offers retirement buyout to 7% of U.S. employees", "Reuters", ("Stellenabbau", 1, 1, 0)),
    ("AMZN", "Portable chargers sold on Amazon recalled after 16 reports of fires", "Reuters", "weg"),
    ("AMZN", "Amazon recalls 1 million Fire TV Sticks over overheating risk", "Reuters", ("Panne, Rückruf oder Hackerangriff", 2, 2, -1)),
    ("TSLA", "Used Cybertruck asking prices jump 18% since Tesla set the end of production", "MLQ.ai", "weg"),
    ("AVGO", "Broadcom: Forget Margin Fears, The Real Story Is Just Beginning (Rating Upgrade)", "Seeking Alpha", "weg"),
    ("AAPL", "Garden of Europe Campaign Highlights Responsible Pest Management in European Apple and Kiwifruit Production", "Business Wire", "weg"),
    ("AAPL", "Smartphone-guided pruning: European researchers bring AI into apple orchards", "Business Wire", "weg"),
    ("AAPL", "Apple growers in Washington state brace for tariffs", "Reuters", "weg"),
    ("AAPL", "Apple raises iPhone prices in Europe", "Reuters", ("Preiserhöhung", 2, 2, 1)),
    ("NVDA", "What US chip export controls will mean for Nvidia and the world", "Financial Times", "weg"),
    ("NVDA", "Letter: Nvidia chip scandal needs investigation", "Reuters", "weg"),
    ("NVDA", "Intel wins major China AI chip commitments as Nvidia falters", "Reuters", ("*", 1, 2, -1)),
    ("NVDA", "Intel eyes a major breakthrough in China's AI chip market as Nvidia stumbles", "investingLive", ("*", 1, 1, -1)),
    ("NVDA", "Nvidia Shareholders Reportedly Push For Easier Director Removal, Greater Lobbying Disclosure Amid Board Scrutiny", "Reuters", ("*", 0, 1, None)),
    ("NVDA", "European Commission to assess the proposed acquisition of Hugging Face by NVIDIA", "Reuters", ("*", 1, 3, None)),
    ("NVDA", "Chip stocks fall after House passes bill tightening AI export controls", "CNBC", ("Exportregeln und Verbote", 3, 3, -1)),
    ("NVDA", "Nvidia and ASML stock fall after Congress passes the Match Act. Why Beijing may hold its fire.", "MarketWatch", ("Exportregeln und Verbote", 3, 3, -1)),
    ("AMZN", "Amazon founder Jeff Bezos to donate billions", "Reuters", ("*", 0, 0, None)),
    ("AMZN", "Man, 74, With Alzheimer's Survives 11 Days in the Amazon", "Reuters", "weg"),
    ("AMZN", "Raoni Metuktire's Legacy of Struggle for the Amazon Rainforest", "Reuters", "weg"),
    ("AMZN", "Café Amazon expands in Asia with 243 outlets outside Thailand", "Reuters", "weg"),
    ("ORCL", "Curve Finance pauses new LlamaLend borrowing as DAO votes on oracle update", "Reuters", "weg"),
    ("ORCL", "Oracle Japan posts strong H1 2027 growth, keeps guidance", "Reuters", ("*", 0, 1, None)),
    ("TSLA", "Belgrade Nikola Tesla (BEG) (LYBE) live departures", "Reuters", "weg"),
    ("TSLA", "Tesla Aktie: Grünheide stoppt Model Y für mehrere Tage", "Reuters", ("Weniger Aufträge, Absatz oder Produktion", 1, 2, -1)),
    ("ORCL", "Some Oracle executives want to shrink workforce below 100,000, report says", "Investing.com", ("Stellenabbau", 1, 1, 0)),
    ("ORCL", "Billionaire Larry Ellison's Oracle denies VA deal corruption", "Reuters", "weg"),
    # Exportregeln in beide Richtungen
    ("NVDA", "China approves imports of Nvidia H200 chips", "Reuters", ("Exportregeln gelockert", 3, 3, 1)),
    ("NVDA", "China gives green light for importing Nvidia's H200 chips during CEO visit", "Reuters", ("Exportregeln gelockert", 3, 3, 1)),
    ("NVDA", "China tells tech firms they can prepare orders for Nvidia H200 chips", "Bloomberg", ("Exportregeln gelockert", 3, 3, 1)),
    ("NVDA", "Trump says US will allow Nvidia to sell H200 chips to China", "Reuters", ("Exportregeln gelockert", 3, 3, 1)),
    ("NVDA", "China customs blocks Nvidia H200 chips, sources say", "Reuters", ("Exportregeln und Verbote", 3, 3, -1)),
    ("NVDA", "China tells companies to halt orders for Nvidia H200 chips", "Reuters", ("Exportregeln und Verbote", 3, 3, -1)),
    ("NVDA", "China urges firms to avoid Nvidia H20 chips after US lifts ban", "Reuters", ("Exportregeln und Verbote", 2, 3, None)),
    # Firmenzahlen in Kurzform
    ("TSLA", "Tesla Q4 deliveries 418K vs 440K expected", "FinancialJuice", ("Neue Zahlen", 3, 3, -1)),
    ("TSLA", "Tesla Q3 deliveries 497,099 vs. 443,919 estimate", "marketfeed", ("Neue Zahlen", 3, 3, 1)),
    ("MU", "Micron Q1 adj. EPS $4.78 (est $3.95)", "FinancialJuice", ("Neue Zahlen", 3, 3, 1)),
    ("NVDA", "Nvidia Q3 revenue $57.01B, est. $55.19B", "marketfeed", ("Neue Zahlen", 3, 3, 1)),
    ("NVDA", "Nvidia Q4 rev. $68.1B, est. $66.2B; sees Q1 rev. $78B, est. $72.8B", "marketfeed", ("Neue Zahlen", 3, 3, 1)),
    ("AMD", "AMD sees Q1 revenue $9.5B-$10.1B, est. $9.4B", "FinancialJuice", ("*", 3, 3, 1)),
    ("ORCL", "Oracle Q2 adj. revenue $16.06B, est. $16.21B", "marketfeed", ("Neue Zahlen", 3, 3, -1)),
    ("NFLX", "Netflix Q4 EPS $0.56 vs $0.55 expected", "CNBC", ("*", 2, 3, None)),
    ("AAPL", "Apple Q1 iPhone revenue $85.27B, est. $78.31B", "marketfeed", ("Neue Zahlen", 3, 3, 1)),
    ("NVDA", "TSMC raises 2027 revenue forecast on AI demand", "Reuters", ("Chip-Branche", 2, 2, 1)),
    ("NVDA", "TSMC Q4 profit beats estimates on AI chip demand", "CNBC", ("Chip-Branche", 2, 2, 1)),
    ("NVDA", "TSMC November sales jump 39%", "Reuters", ("Chip-Branche", 2, 2, 1)),
    ("NVDA", "TSMC cuts capex plan for 2027", "Reuters", ("Chip-Branche", 2, 2, -1)),
    ("NVDA", "TSMC raises capex forecast to $60 billion", "Reuters", ("Chip-Branche", 2, 2, 1)),
    ("NVDA", "ASML cuts 2027 outlook as China sales slump", "Reuters", ("Chip-Branche", 2, 2, -1)),
    ("NVDA", "CoreWeave cuts 2026 revenue guidance", "CNBC", ("Chip-Branche", 2, 2, -1)),
    ("NVDA", "Earthquake in Taiwan halts production at TSMC", "Reuters", ("Chip-Branche", 2, 2, -1)),
    ("NVDA", "TSMC halts production after strong Taiwan earthquake", "Reuters", ("Chip-Branche", 2, 2, -1)),
    ("NVDA", "DeepSeek releases new AI model rivaling GPT-6", "Reuters", ("Neues KI-Modell aus China", 2, 2, 0)),
    ("NVDA", "TSMC Q4 net profit NT$505B vs. NT$478B est.", "marketfeed", ("Chip-Branche", 2, 2, 1)),
    ("NVDA", "TSMC to build second fab in Germany", "Reuters", "weg"),
    ("NVDA", "OpenAI launches new browser", "Reuters", "weg"),
    ("NVDA", "OpenAI cuts spending forecast for 2027", "Reuters", ("Chip-Branche", 2, 2, -1)),
    ("MU", "SK Hynix posts record profit on AI memory demand", "Reuters", ("Chip-Branche", 2, 2, 1)),
    ("MU", "SanDisk forecasts quarterly revenue above estimates", "Reuters", ("Chip-Branche", 2, 2, 1)),
    ("MU", "Samsung Electronics Q4 operating profit misses estimates", "Reuters", ("Chip-Branche", 2, 2, -1)),
    ("MU", "Samsung unveils Galaxy S27 Ultra", "Reuters", "weg"),
    ("NVDA", "Foxconn Q4 revenue jumps on AI server demand", "Reuters", ("Chip-Branche", 2, 2, 1)),
    ("NVDA", "Nvidia forecasts fourth-quarter revenue above estimates", "Reuters", ("Ausblick besser als erwartet", 3, 3, 1)),
    ("MU", "Micron sees second-quarter revenue above Wall Street estimates", "Reuters", ("Ausblick besser als erwartet", 3, 3, 1)),
    ("MU", "Micron forecasts current-quarter revenue below estimates", "Reuters", ("Ausblick schlechter als erwartet", 3, 3, -1)),
    ("NFLX", "Netflix sees first-quarter revenue below Wall Street estimates", "Reuters", ("Ausblick schlechter als erwartet", 3, 3, -1)),
    ("MU", "Micron shares jump after upbeat forecast on AI memory demand", "Reuters", ("Ausblick besser als erwartet", 3, 3, 1)),
    ("AMD", "AMD forecast disappoints as China sales weigh", "Reuters", ("*", 3, 3, -1)),
    ("NVDA", "Nvidia raises Q4 revenue outlook", "Reuters", ("Prognose erhöht", 3, 3, 1)),
    ("TSLA", "Tesla expects deliveries to miss Wall Street estimates", "Reuters", ("*", 3, 3, -1)),
    ("META", "Meta sees first-quarter revenue above expectations, raises capex forecast", "Reuters", ("*", 2, 3, None)),
    ("ORCL", "Oracle forecasts profit below estimates as data center costs bite", "Reuters", ("Ausblick schlechter als erwartet", 3, 3, -1)),
    ("LLY", "Eli Lilly sees 2027 profit above estimates on strong weight-loss drug demand", "Reuters", ("Ausblick besser als erwartet", 3, 3, 1)),
    ("AAPL", "Analysts expect Apple revenue above estimates", "Reuters", ("*", 0, 3, None)),
    ("JPM", "JPMorgan Q4 adj. EPS $5.23, est. $4.92", "marketfeed", ("Neue Zahlen", 3, 3, 1)),
    # Nur der Kurs, ohne Grund: Den kennt das System selbst, und zwar schneller
    ("NVDA", "Nvidia Stock (NVDA) Falls 3.9% Premarket, a $133B Drop", "FourWeekMBA", "weg"),
    ("NVDA", "Nvidia Shares Fall 3.82% as Chip Stocks Slide in Premarket Trading", "TokenPost", "weg"),
    ("AMD", "Chip stocks slide as Nvidia falls 3.9%, Broadcom drops 3.3%, AMD sinks 4.5%", "marketfeed", "weg"),
    ("NVDA", "Nvidia-Aktie verliert am Dienstag 4,1 Prozent", "dpa", "weg"),
    ("AVGO", "Broadcom stock wavers after report reveals deeper financial ties to OpenAI", "Yahoo Finance", ("Kurs bewegt sich", 1, 1, -1)),
    ("NVDA", "Nvidia shares drop 4% as Congress passes export controls", "Reuters", ("*", 1, 3, -1)),
    ("NVDA", "U.S. and EU examine Nvidia’s multi-billion acquisition", "Techzine Global", ("Kartell, Klage oder Ermittlung", 1, 2, -1)),
    ("AMZN", "Samsung's popular 50\" 2025 The Frame TV sees a solid price cut on Amazon in the run-up to Christmas", "PC Guide", "weg"),
])
def test_pruefliste(symbol, titel, quelle, soll):
    meldung = m(saeubern(titel, list(WATCHLIST.values())), quelle)
    genannt = [a["symbol"] for a in betroffen(meldung.titel, list(WATCHLIST.values()))]
    e = einordnen(meldung, WATCHLIST[symbol]) if symbol in genannt else None
    if soll == "weg":
        assert e is None, e
        return
    klasse, von, bis, vorzeichen = soll
    assert e and klasse in ("*", e.klasse) and von <= e.wirkung <= bis, e
    assert vorzeichen is None or (e.stimmung > 0) - (e.stimmung < 0) == vorzeichen, e


def test_dieselbe_geschichte_erst_beim_naechsten_schritt_wieder_wichtig():
    """Am 22.12.2026 kam „US-Kongress verschärft Chip-Exportregeln“ bis mittags viermal, jedes Mal aus einer anderen Quelle."""
    g, klasse, spaeter = NewsGedaechtnis([]), "Exportregeln und Verbote", JETZT + timedelta(hours=3)
    g.merken("House passes AI export control bills, sending them to Trump amid Nvidia scandal fallout", "NVDA", klasse, JETZT)
    assert g.erzaehlt("Broad chips export-control bill clears US House, sending US chip stocks lower premarket", "NVDA", klasse, spaeter)
    assert g.erzaehlt("U.S. export curbs could exacerbate chip shortages, ASML warns", "NVDA", klasse, spaeter)
    assert not g.erzaehlt("Trump signs AI chip export controls into law", "NVDA", klasse, spaeter), "das ist neu"
    assert not g.bekannt("Trump signs AI chip export controls into law", "NVDA", klasse, JETZT + timedelta(minutes=20), 3), "auch kurz danach"
    assert g.bekannt("Broad chips export-control bill clears US House, sending US chip stocks lower premarket", "NVDA", klasse, JETZT + timedelta(minutes=20), 3)
    assert not g.erzaehlt("Broad chips export-control bill clears US House", "NVDA", klasse, JETZT + timedelta(hours=13)), "am nächsten Tag zählt es wieder"
    g.merken("Trump imposes 25% tariffs on China", "_MARKT", "Zölle", JETZT)
    assert g.erzaehlt("Trump hits China with 25 % tariffs", "_MARKT", "Zölle", spaeter) and not g.erzaehlt("Trump raises China tariffs to 50%", "_MARKT", "Zölle", spaeter)


# ---------------------------------------------------------------- Der Nvidia-Tag (22.12.2026): Chip-Gesetz, Chinas Antwort, Bilanz, Chefwechsel
@pytest.mark.parametrize("titel, klasse, vorzeichen", [
    ("Trump signs Export Controls Modernization Act into law", "Exportregeln und Verbote", -1),
    ("Trump vetoes Export Controls Modernization Act", "Exportregeln gelockert", 1),
    ("Senate leaders say they have votes to override chip bill veto", "Exportregeln und Verbote", -1),
    ("Congress overrides Trump's veto of chip export controls", "Exportregeln und Verbote", -1),
    ("Senate fails to override Trump veto of chip export bill", "Exportregeln gelockert", 1),
    ("TRUMP SAYS HE WILL VETO CHIP EXPORT BILL", "Exportregeln wackeln", 1),
    ("WHITE HOUSE: TRUMP WILL REVIEW EXPORT CONTROLS MODERNIZATION ACT", "Exportregeln und Verbote", 0),
    ("White House says Trump has not decided on chip export bill", "Exportregeln und Verbote", 0),
    ("Trump says chip export bill 'goes too far'", "Exportregeln und Verbote", 0),
    ("Trump says bill restricting chip exports to China will likely cause trade war – wsj", "Exportregeln und Verbote", 0),
    ("Trump: Chip exports legislation would “likely cause a large-scale trade war, and worse.” - WSJ.", "Exportregeln und Verbote", 0),
    ("White House says legislation limiting chip exports would hurt allies", "Exportregeln und Verbote", 0),
    ("Trump backs bill restricting chip exports to China", "Exportregeln und Verbote", -1),
    ("Trump says Nvidia can sell H200 chips to China", "Exportregeln gelockert", 1),
    ("Trump to let Nvidia sell H200 chips to China", "Exportregeln gelockert", 1),
    ("US gives Nvidia green light to sell H200 chips to China", "Exportregeln gelockert", 1),
    ("China lets firms buy Nvidia H200 chips", "Exportregeln gelockert", 1),
    ("Trump says Nvidia can't sell Blackwell chips to China", "Exportregeln und Verbote", -1),
    ("Trump says he won't let Nvidia sell Blackwell to China", "Exportregeln und Verbote", -1),
    ("Trump will not allow Nvidia to sell Blackwell chips to China", "Exportregeln und Verbote", -1),
    ("Nvidia won't sell H20 chips to China anymore", "Exportregeln und Verbote", -1),
    ("White House says no Blackwell sales to China for now", "Exportregeln und Verbote", -1),
    ("USA verbieten Nvidia Verkauf von H200-Chips nach China", "Exportregeln und Verbote", -1),
    ("Sen. Warren urges Trump to sign chip export bill", "Exportregeln und Verbote", 0),
    ("Nvidia says chip export law will have limited impact on revenue", "Exportregeln und Verbote", 0),
    ("China calls new US chip export restrictions 'egregious', vows countermeasures", "Exportregeln und Verbote", -1),
    ("Nvidia-Aktie: China kündigt Gegenmaßnahmen an", "Exportregeln und Verbote", -1),
    ("China bans purchases of Nvidia chips in response to US law", "Exportregeln und Verbote", -1),
    ("Commerce Department halts Nvidia H200 licenses for China", "Exportregeln und Verbote", -1),
    ("Commerce Department approves Nvidia H200 licenses for China", "Exportregeln gelockert", 1),
    ("Nvidia halts H200 production for China", "Weniger Aufträge, Absatz oder Produktion", -1),
    ("Nvidia delays filing of quarterly report, cites material weakness in internal controls", "Probleme mit der Bilanz", -1),
    ("Nvidia auditor PwC resigns", "Probleme mit der Bilanz", -1),
    ("Nvidia to restate fiscal 2026 results", "Probleme mit der Bilanz", -1),
    ("Nvidia files delayed 10-Q, says internal review complete", "Bilanzprobleme gelöst", 1),
    ("Nvidia CEO Jensen Huang resigns", "Wechsel an der Spitze", -1),
    ("Nvidia reinstates Jensen Huang as CEO", "Chef kehrt zurück", 1),
    ("Nvidia names Colette Kress as interim CEO", "Neue Führung", 0),
    ("Huang Says Nvidia Board Has Named an Interim Takeover Team After November Crisis", "Nachfolge an der Spitze", 0),
    ("Nvidia creates 'interim chief operating team' in case Huang can't lead", "Nachfolge an der Spitze", 0),
    ("Nvidia's Huang says board has emergency succession plan", "Nachfolge an der Spitze", 0),
    ("Nvidia receives takeover approach for its networking unit", "Übernahme oder Beteiligung", 0),
    ("NVIDIA Announces Preliminary Fourth Quarter Results", "Vorläufige Zahlen", 0),
])
def test_nvidia_schlagzeilen(titel, klasse, vorzeichen):
    treffer = [(a, e) for a, e in einordnungen(Meldung(titel, "", "Reuters", JETZT), list(AKTIEN.values())) if a and a["symbol"] == "NVDA"]
    assert treffer, titel
    e = treffer[0][1]
    assert e.klasse == klasse and e.wirkung >= 1, (e.klasse, e.wirkung)
    assert (e.stimmung > 0.15) - (e.stimmung < -0.15) == vorzeichen, (titel, e.stimmung)


def test_kuendigt_an_ist_nur_bei_produkten_ein_neues_produkt():
    def klasse(titel):
        return einordnungen(Meldung(titel, "", "Reuters", JETZT), list(AKTIEN.values()))[0][1].klasse
    assert klasse("Apple kündigt neues iPhone an") == "Neues Produkt"
    assert klasse("Apple kündigt Klage gegen Patentamt an") != "Neues Produkt"


@pytest.mark.parametrize("symbol, titel, quelle, soll", [   # echte Schlagzeilen vom 22.12.2026
    ("NVDA", "Exclusive-Intel wins major China AI chip commitments as Nvidia falters", "Reuters", ("Konkurrenz", 2, -1)),
    ("NVDA", "Nvidia loses ground in China? Alibaba, Tencent line up for Intel chips worth billions", "Reuters", ("Konkurrenz", 2, -1)),
    ("NVDA", "Nvidia Struck Gold in China With Compliance Shortcuts and Workarounds", "WSJ", ("Vorwürfe gegen die Firma", 2, -1)),
    ("NVDA", "EU to Review Nvidia's Hugging Face Deal", "Reuters", ("Kartell, Klage oder Ermittlung", 2, -1)),
    ("NVDA", "Singapore Vows To Change Laws To Keep Nvidia Chips Out Of China", "Reuters", ("Exportregeln und Verbote", 3, -1)),
    ("NVDA", "China commerce ministry: U.S. export control act severely disrupts global trade order", "FinancialJuice", ("Exportregeln und Verbote", 1, 0)),
    ("NVDA", "China summons chipmakers over risks from new US export curbs: FT", "FinancialJuice", ("Exportregeln und Verbote", 3, -1)),
    ("TSLA", "Yes, Washington requires a front license plate, even on your Tesla", "Reuters", ("Nachricht", 0, 0)),
    ("AAPL", "Apple gains as Nvidia slips", "Reuters", ("Nachricht", 0, None)),
    ("AAPL", "Citi upgrades Apple to buy on iPhone sales", "Reuters", ("Hochgestuft", 2, 1)),
])
def test_echte_schlagzeilen_vom_nvidia_tag(symbol, titel, quelle, soll):
    e = next(e for a, e in einordnungen(Meldung(titel, "", quelle, JETZT), list(AKTIEN.values())) if a and a["symbol"] == symbol)
    vorzeichen = (e.stimmung > 0.15) - (e.stimmung < -0.15)
    assert (e.klasse, e.wirkung) == soll[:2] and soll[2] in (None, vorzeichen), e


def test_armenische_dram_und_technik_upgrades():
    assert not einordnungen(Meldung("Three people arrested over alleged AMD 28.9 million fraud at ENA", "", "Reuters", JETZT), list(AKTIEN.values()))
    (_, e), = einordnungen(Meldung("Apple Pencil Pro Could Finally Fix Its Biggest Problem With a 2027 Upgrade", "", "Reuters", JETZT), list(AKTIEN.values()))
    assert e.klasse != "Hochgestuft"


def test_chip_subventionen_sind_kein_verbot():
    treffer = einordnungen(Meldung("House approves $52 billion chip subsidies bill", "", "Reuters", JETZT), list(AKTIEN.values()))
    assert not any(e.klasse.startswith("Exportregeln") for _, e in treffer)


def test_chipgesetz_jeder_schritt_zaehlt_einmal():
    """Ankündigung, Entscheidung und Chinas Antwort sind je eine Meldung wert, die Wiederholungen dazwischen nicht."""
    g, zeit, gesendet = NewsGedaechtnis([]), JETZT, []
    for titel in ("Congress passes AI chip export controls amid fallout from Nvidia scandal",
                  "Chip export bill heads to Trump for signing after 331-0 vote",
                  "China vows countermeasures over US chip law",
                  "China threatens to retaliate against tighter U.S. chip export restrictions",
                  "TRUMP SAYS HE WILL SIGN CHIP EXPORT BILL",
                  "Trump says he'll sign chip export bill into law this afternoon",
                  "Trump signs chip export bill into law, Nvidia shares fall",
                  "Trump signs Export Controls Modernization Act into law",
                  "China bans purchases of Nvidia chips in response to US law",
                  "Trump weighs veto of chip export curbs, sources say",
                  "White House signals veto of chip export controls",
                  "Trump vows to veto chip export controls bill",
                  "Trump says he'll veto chip export bill, sending Nvidia shares higher",
                  "Trump vetoes chip export bill"):
        (_, e), = [x for x in einordnungen(Meldung(titel, "", "Reuters", zeit), list(AKTIEN.values())) if x[0] and x[0]["symbol"] == "NVDA"]
        if not g.bekannt(titel, "NVDA", e.klasse, zeit, e.wirkung) and not g.erzaehlt(titel, "NVDA", e.klasse, zeit):
            gesendet.append(titel.split()[0] + " " + titel.split()[1])
            g.merken(titel, "NVDA", e.klasse, zeit)
        zeit += timedelta(minutes=20)
    assert gesendet == ["Congress passes", "China vows", "TRUMP SAYS", "Trump signs", "China bans", "Trump weighs", "Trump vows", "Trump vetoes"]


@pytest.mark.parametrize("richtung, titel", [
    # Das Gesetz wackelt oder fällt: gut für Chip-Aktien
    (1, "Trump Weighs Veto of Chip Export Curbs After Call With Nvidia's Huang"), (1, "Trump considers vetoing chip export bill"),
    (1, "White House signals veto of chip export controls"), (1, "Trump mulls veto of AI chip export bill"), (1, "Trump unlikely to sign chip export bill"),
    (1, "Trump signals he may not sign chip export bill"), (1, "TRUMP: I WILL NOT SIGN THE CHIP EXPORT BILL"), (1, "Trump won't rule out veto of chip export bill"),
    (1, "Nvidia soars after Trump's veto of chip export bill"), (1, "Nvidia pares losses after Trump threatens veto of chip export bill"),
    (1, "Congress can't override Trump's veto of chip export bill"), (1, "Trump droht mit Veto gegen Chip-Exportgesetz"),
    (1, "Trump legt Veto gegen Chip-Gesetz ein"), (1, "Trump will Chip-Exportgesetz nicht unterschreiben"),
    # Es kommt: schlecht
    (-1, "Trump Plans to Sign Chip Export Bill This Week"), (-1, "Trump won't veto chip export bill, White House says"), (-1, "Trump rules out veto of chip export bill"),
    (-1, "House passes chip export bill with veto-proof majority"), (-1, "Senate passes chip export bill despite Trump veto threat"),
    (-1, "Nvidia falls as Trump signals he won't veto chip export bill"), (-1, "Trump lets chip export bill become law without signature"),
    (-1, "Chip export bill becomes law as Trump declines to act"), (-1, "Trump unterschreibt Chip-Gesetz"), (-1, "Kongress überstimmt Trumps Veto gegen Chip-Exportgesetz"),
    # Noch offen
    (0, "Trump has until Jan. 2 to sign or veto chip export bill"), (0, "Chip export bill would become law if Trump takes no action by January 2"),
])
def test_was_ein_veto_fuer_chip_aktien_heisst(richtung, titel):
    e = next(e for a, e in einordnungen(m(titel, "Reuters"), list(AKTIEN.values())) if a and a["symbol"] == "NVDA")
    assert e.klasse.startswith("Exportregeln") and e.wirkung == (3 if richtung else 2) and (e.stimmung > 0.15) - (e.stimmung < -0.15) == richtung, e


@pytest.mark.parametrize("richtung, titel", [
    # echt, 23.12.2026 kurz nach Mitternacht: Er lässt es offen. Vorher stand da „eher schlecht“
    (0, "Trump says, ’We’ll see’ when asked if he will sign AI chips export control bill"),
    (0, "'We'll see': Trump noncommittal on signing chip export control bill that Congress passed unanimously"),
    (0, "Trump won't commit to signing chip export bill"), (0, "Trump declines to say whether he will sign chip export bill"), (0, "Trump sagt „Wir werden sehen“ zum Chip-Exportgesetz"),
    # Er zweifelt: gut für Chip-Aktien (die erste ist echt)
    (1, "Trump signals skepticism on chip export bill in WSJ interview"), (1, "Nvidia shares rebound after Trump signals skepticism on chip export bill"),
    (1, "Trump casts doubt on chip export bill"), (1, "TRUMP: NOT A FAN OF CHIP EXPORT BILL"), (1, "Trump: I'm not sure I like the chip export bill"), (1, "Trump skeptisch beim Chip-Exportgesetz"),
    # Er unterschreibt doch
    (-1, "'We'll see what China does,' Trump says as he signs chip export bill"), (-1, "Trump leaning toward signing chip export bill, sources say"),
    (-1, "Trump dismisses doubts, plans to sign chip export bill"),
])
def test_trump_laesst_es_offen_oder_zweifelt(richtung, titel):
    e = next(e for a, e in einordnungen(m(titel, "Reuters"), list(AKTIEN.values())) if a and a["symbol"] == "NVDA")
    assert e.klasse.startswith("Exportregeln") and (e.stimmung > 0.15) - (e.stimmung < -0.15) == richtung and (richtung or e.wirkung == 2), e


def test_dieselbe_aussage_aus_zwei_quellen_kommt_einmal():
    """Am 23.12.2026 kam „We'll see“ zweimal in zwei Minuten: „bill that Congress passed“ und „asked if he will sign“ galten als neuer Schritt."""
    g, zeit, gesendet = NewsGedaechtnis([]), JETZT, []
    for minuten, titel in ((0, "Congress passes AI chip export controls amid fallout from Nvidia scandal"), (400, "Trump signals skepticism on chip export bill in WSJ interview"),
                           (410, "Trump says, ’We’ll see’ when asked if he will sign AI chips export control bill"),
                           (412, "'We'll see': Trump noncommittal on signing chip export control bill that Congress passed unanimously"),
                           (430, "Trump won't commit to signing chip export bill"), (440, "Trump says he will sign chip export bill")):
        zeit = JETZT + timedelta(minutes=minuten)
        (_, e), = [x for x in einordnungen(Meldung(titel, "", "Reuters", zeit), list(AKTIEN.values())) if x[0] and x[0]["symbol"] == "NVDA"]
        if not g.bekannt(titel, "NVDA", e.klasse, zeit, e.wirkung):
            gesendet.append(minuten)
            g.merken(titel, "NVDA", e.klasse, zeit)
    assert gesendet == [0, 400, 410, 440]


def test_ueberblick_zeigt_jeden_schritt_einer_geschichte():
    liste = [Meldung(t, "", q, JETZT - timedelta(minutes=m)) for m, q, t in (
        (60, "Reuters", "White House says Trump has not decided on chip export bill"),
        (120, "CNBC", "China calls new US chip export restrictions 'egregious', vows countermeasures"),
        (150, "Reuters", "China threatens to retaliate against tighter U.S. chip export restrictions"),
        (700, "CNBC", "House passes AI export control bills, sending them to Trump amid Nvidia scandal fallout"))]
    lage = aktuelle_lage([Quelle("q", 60, lambda: liste)], list(AKTIEN.values()), 18, 4, jetzt=JETZT)
    assert [m.titel.split()[0] for s, m, _ in lage if s == "NVDA"] == ["China", "House", "White"]


def test_quellen_zur_aktie_des_tages_oefter_fragen():
    cfg = {"news": {"yahoo_sekunden": 60, "google_sekunden": 300}, "watchlist": [{"symbol": s, "name": s, "region": "US", "suche": [s]} for s in ("NVDA", "AAPL")],
           "live": {"schwerpunkt": {"symbole": ["NVDA"], "bis": "2999-01-01", "nachrichten": {"yahoo_sekunden": 20, "google_sekunden": 120}}}}
    assert {q.name: q.takt for q in quellen_aus_config(cfg)} == {
        "Yahoo NVDA": 20, "Google NVDA de": 120, "Google NVDA en": 120, "Yahoo AAPL": 60, "Google AAPL de": 300, "Google AAPL en": 300}


@pytest.mark.parametrize("symbol, titel, klasse", [
    ("NFLX", "Lawmakers take aim at Netflix's FIFA World Cup deal", "Druck aus der Politik"),
    ("AAPL", "Trump takes aim at Apple over India production", "Druck aus der Politik"),
    ("NVDA", "Senators challenge Nvidia over China chip sales", "Druck aus der Politik"),
    ("NVDA", "Huawei challenges Nvidia as Trump weighs chip curbs", "Konkurrenz"),
    ("NFLX", "Disney takes on Netflix with new bundle", "Konkurrenz"),
])
def test_politiker_sind_keine_konkurrenz(symbol, titel, klasse):
    e = einordnen(Meldung(titel, "", "Reuters", JETZT), AKTIEN.get(symbol) or {"symbol": "NFLX", "name": "Netflix", "region": "US", "suche": ["Netflix"]})
    assert (e.klasse, e.wirkung) == (klasse, 1) and e.stimmung < 0, e


@pytest.mark.parametrize("symbol, titel", [
    ("AAPL", "Apple can sell iPhones in China with local AI partner"),
    ("NVDA", "Nvidia can sell more than $50 billion in China, analyst says"),
    ("NVDA", "Nvidia wins permission to build chip plant in Texas"),
    ("NVDA", "Nvidia may sell stake in China chip venture"),
    ("NVDA", "Huawei can sell AI chips in China at lower price than Nvidia"),
    ("NVDA", "Nvidia can't sell chips to China, so it courts Saudi Arabia"),
])
def test_keine_neue_exportregel(symbol, titel):
    e = einordnen(Meldung(titel, "", "Reuters", JETZT), AKTIEN[symbol])
    assert e is None or not e.klasse.startswith("Exportregeln"), e


def test_trump_spricht_wird_nur_einmal_gemeldet():
    """Dieselbe Äußerung aus zwei Quellen (23.12.2026, 10:17 und 10:18)."""
    g = NewsGedaechtnis([])
    g.merken("Trump: Chip exports legislation would “likely cause a large-scale trade war, and worse.” - WSJ.", "NVDA", "Exportregeln und Verbote", JETZT)
    assert g.bekannt("Trump says bill restricting chip exports to China will likely cause trade war – wsj", "NVDA", "Exportregeln und Verbote", JETZT + timedelta(minutes=1), 3)
    assert not g.bekannt("Trump signs bill restricting chip exports to China", "NVDA", "Exportregeln und Verbote", JETZT + timedelta(minutes=2), 3)


@pytest.mark.parametrize("symbol, titel, hoechstens, mindestens, richtung", [
    # Erzählt nur nach, oder jemand äußert sich: Das kommt nur noch, wenn der Kurs darauf reagiert
    ("NVDA", "Asia rare earth stocks jump as China retaliation fears grow over U.S. chip curbs", 1, 0, None),
    ("NVDA", "Rare earth stocks rally on U.S. chip curbs as China retaliation fears grow", 0, 0, None),
    ("GOOGL", "Google, Meta, and Tesla are market leaders again, and Dan Niles says investors may have to chase the rally", 0, 0, None),
    ("NVDA", "Chip stocks tumble as Trump signs export bill", 3, 3, -1),
    ("NVDA", "AI stocks slide after US tightens chip export rules", 3, 3, -1),
    ("NVDA", "Chip stocks slide on export worries", 0, 0, None),
    ("MU", "Exportkontrollen und Analystenskepsis: Warum die Aktie von Micron Technology heute unter Druck gerät", 0, 0, None),
    ("NVDA", "Darum fällt die Nvidia-Aktie nach dem Exportgesetz", 0, 0, None),
    ("NVDA", "China and EU criticise US move to restrict AI chip exports", 1, 1, 0),
    ("NVDA", "Europe pushes back on U.S. chip export bill as Nvidia and AMD slide", 1, 1, 0),
    ("NVDA", "U.S. export curbs could exacerbate chip shortages, boost China’s push to build its own machines, ASML warns", 1, 1, 0),
    ("NVDA", "Analysts warn US chip export curbs could hurt Nvidia", 1, 1, 0),
    ("NVDA", "Opening Bell: Exportkontrollen bringen Chip-Aktien unter Druck; WTI, US-Renditen, Nvidia, AMD, Crowdstrike", 1, 0, None),
    ("AVGO", "Pre-Market Movers: Nvidia, AMD and Broadcom Fall as Chip Export Bill Passes", 1, 0, None),
    ("NVDA", "NVIDIA expands compliance amid tougher chip-export rules and scrutiny", 1, 0, None),
    ("AVGO", "Broadcom Is Reportedly Co-Signing OpenAI’s Chip Bill", 0, 0, None),
    ("NVDA", "S&p: business and financial fundamentals strong but potential export-control violations, ongoing investigations pose downside credit risks. $NVDA", 2, 2, -1),
    # Das hier ist neu und muss sofort kommen
    ("NVDA", "Most Asian markets advance as Trump weighs chip bill veto", 3, 3, 1),
    ("NVDA", "China Slams US ‘Frenzy’ of Chip Curbs, Vows Countermeasures", 3, 3, -1),
    ("NVDA", "US House Passes Chip Export Bill, Drawing Criticism From China", 3, 3, -1),
    ("NVDA", "US restricts AI chip exports to China, EU criticises move", 3, 3, -1),
    ("NVDA", "US blocks Nvidia chip sales to China as tensions rise", 3, 3, -1),
    ("NVDA", "Commerce Department warns chipmakers of new export curbs", 3, 3, -1),
    ("NVDA", "China warns firms against buying Nvidia H20 chips", 3, 2, -1),
    ("NVDA", "Nvidia can resume H20 sales to China, Trump says", 3, 3, 1),
    ("NVDA", "Nvidia warns new export rules will cost $5.5 billion", 3, 3, None),
])
def test_neu_oder_nur_erzaehlt(symbol, titel, hoechstens, mindestens, richtung):
    e = einordnen(Meldung(titel, "", "Reuters", JETZT), {a["symbol"]: a for a in lade_config()["watchlist"]}[symbol])
    wirkung = e.wirkung if e else 0
    assert mindestens <= wirkung <= hoechstens, e
    assert richtung is None or not wirkung or (e.stimmung > 0.15) - (e.stimmung < -0.15) == richtung, e


def test_urteil_der_ratingagentur_wird_tagelang_nacherzaehlt():
    """22.12.2026, 18:04: „S&P downgrades Nvidia to 'AA-'“. Am nächsten Morgen um 10:31 kam dieselbe Geschichte noch einmal als Neuigkeit."""
    eintraege = []
    g, klasse = NewsGedaechtnis(eintraege), "Kreditwürdigkeit herabgestuft"
    g.merken("S&P downgrades Nvidia to 'AA-'; outlook negative", "NVDA", "Herabgestuft", JETZT)
    spaeter = JETZT + timedelta(hours=16, minutes=27)
    g.merken("Tesla recalls 1.2 million vehicles", "TSLA", "Rückruf", spaeter - timedelta(hours=1))
    assert g.bekannt("Nvidia Just Lost Its AA Credit Rating. But 93% of the Stock’s Drop Came Before the Downgrade", "NVDA", klasse, spaeter, 1)
    g.merken("Apple sued by DOJ", "AAPL", "Kartell, Klage oder Ermittlung", JETZT + timedelta(hours=60))  # räumt auf
    montag = JETZT + timedelta(hours=64)
    assert g.bekannt("S&P senkt Bonitätsrating von NVIDIA – Negativer Ausblick wegen Governance-Bedenken", "NVDA", klasse, montag, 2), "auch nach dem Wochenende"
    assert not g.bekannt("Moody's downgrades Nvidia to Aa3", "NVDA", klasse, montag, 2), "eine andere Agentur ist neu"
    assert not g.bekannt("S&P cuts Nvidia rating to A+", "NVDA", klasse, montag, 2), "eine andere Note ist neu"
    assert not g.bekannt("S&P cuts Oracle rating to BBB-", "ORCL", klasse, montag, 2)
    assert not g.bekannt("S&P cuts Nvidia credit rating again", "NVDA", klasse, JETZT + timedelta(hours=73), 2)
    assert not any("Tesla" in e["titel"] for e in eintraege), "alles andere bleibt nur 18 Stunden"


def test_kursberichte_zu_anderen_chip_aktien_wiederholen_nur_das_gesetz():
    """22.12.2026: Nach der Nvidia-Meldung über das Gesetz kamen noch eine zu AMD und eine zu Micron, ohne dass etwas Neues passiert war."""
    g, klasse = NewsGedaechtnis([]), "Exportregeln und Verbote"
    g.merken("Congress passes AI chip export controls amid fallout from Nvidia scandal", "NVDA", klasse, JETZT)
    spaeter = JETZT + timedelta(hours=4)
    assert g.erzaehlt("AMD falls 7% as proposed U.S. export restrictions hit chip stocks", "AMD", klasse, spaeter)
    assert g.erzaehlt("Micron stock slides after Congress passes chip export controls bill", "MU", klasse, spaeter)
    assert not g.erzaehlt("AMD falls 7% after Trump signs chip export bill", "AMD", klasse, spaeter), "Unterschrieben ist neu"
    assert not g.erzaehlt("US bans AMD MI308 chip exports to China", "AMD", klasse, spaeter), "ein eigenes Verbot für AMD ist neu"
    assert not g.erzaehlt("Tesla shares fall as US bans Chinese car software", "TSLA", klasse, spaeter), "keine Chip-Aktie"


def test_frage_nach_dem_veto_ist_keine_ankuendigung():
    g, klasse = NewsGedaechtnis([]), "Exportregeln wackeln"
    g.merken("Most Asian markets advance as Trump weighs chip bill veto", "NVDA", klasse, JETZT)
    frage = "Trump to Veto Chip Export Restrictions Bill? President Warns Curbs Could Hurt Semiconductor Stocks 'Very"
    assert g.bekannt(frage, "NVDA", klasse, JETZT + timedelta(minutes=57), 3) and g.erzaehlt(frage, "NVDA", klasse, JETZT + timedelta(hours=3))
    assert not g.bekannt("Trump says he will veto chip export bill", "NVDA", klasse, JETZT + timedelta(minutes=57), 3)
