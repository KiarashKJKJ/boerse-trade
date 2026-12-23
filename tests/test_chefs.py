"""Der Chef in Schlagzeilen: geht, bleibt, soll gehen, fällt aus, kommt zurück – oder nichts davon."""
from datetime import datetime, timezone

import pytest

from signal_system import chefs
from signal_system.config import lade_config
from signal_system.eilnews import NewsGedaechtnis, einordnen
from signal_system.news import Meldung

AKTIEN = {a["symbol"]: a for a in lade_config()["watchlist"]}
FAELLE = {
    chefs.GEHT: (
        ("NVDA", "Nvidia CEO Jensen Huang resigns"),
        ("NVDA", "Jensen Huang steps down as Nvidia CEO"),
        ("NVDA", "Jensen Huang to step down as CEO of Nvidia"),
        ("NVDA", "Nvidia ousts CEO Jensen Huang"),
        ("NVDA", "Nvidia board removes Jensen Huang as CEO"),
        ("NVDA", "Nvidia fires CFO amid chip probe"),
        ("NVDA", "Nvidia's Huang resigns as chief executive"),
        ("NVDA", "Nvidia CEO Huang to resign - WSJ"),
        ("AAPL", "Tim Cook to step down as Apple CEO, Ternus named successor"),
        ("AAPL", "Apple CEO Tim Cook to retire next year"),
        ("ORCL", "Oracle CEO Safra Catz steps down"),
        ("TSLA", "Tesla CFO leaves company"),
        ("TSLA", "Tesla CFO Zach Kirkhorn departs after 13 years"),
        ("NVDA", "Nvidia CEO to leave at end of year"),
        ("MU", "Micron chairman quits"),
        ("META", "Meta CFO departure rattles investors"),
        ("PLTR", "Palantir CFO retiring in June"),
        ("DIS", "Disney CFO to step down in March, company says: chief financial officer steps down"),
        ("NVDA", "Nvidia-Chef Jensen Huang tritt zurück"),
        ("DIS", "Disney-Finanzchefin verlässt den Konzern"),
        ("NVDA", "Nvidia CEO Huang placed on leave during investigation"),
        ("NVDA", "Nvidia finance chief resigns"),
        ("NVDA", "NVIDIA CEO JENSEN HUANG STEPS DOWN"),
        ("NVDA", "Nvidia CEO Huang resigns, denies wrongdoing in chip scandal"),
        ("NVDA", "Nvidia CEO Huang resigns after Trump demands"),
        ("NVDA", "Nvidia CEO resigns under pressure from investors"),
        ("NVDA", "Nvidia CEO denies wrongdoing and resigns"),
        ("NVDA", "Nvidia CEO Huang, 63, to step down in May"),
        ("NVDA", "Nvidia CEO Is Said to Step Down"),
        ("NVDA", "Nvidia CEO Huang says he will step down next year"),
        ("NVDA", "Huang to leave Nvidia after 33 years"),
        ("NVDA", "Nvidia board ousts Huang"),
        ("NVDA", "Nvidia's Huang steps down"),
        ("NVDA", "Nvidia boss Jensen Huang quits"),
        ("NVDA", "Nvidia chief Jensen Huang to step down"),
        ("NVDA", "Jensen Huang out as Nvidia CEO"),
        ("NVDA", "Jensen Huang leaves post as Nvidia CEO"),
        ("NVDA", "Resignation of Nvidia CEO sends shares lower"),
        ("NVDA", "Nvidia-Chef Huang legt Amt nieder"),
        ("AAPL", "Apple CEO Cook's departure marks end of era"),
        ("AAPL", "Tim Cook leaving Apple"),
        ("JPM", "Jamie Dimon to retire as JPMorgan CEO by year-end"),
        ("NVDA", "Nvidia CEO Huang stepping down"),
        ("NVDA", "Nvidia CEO Huang leaving company"),
        ("DIS", "Disney shareholders oust CEO"),
        ("NVDA", "Nvidia board votes to remove CEO Huang"),
        ("NVDA", "Nvidia CEO resigns amid export curbs"),
        ("NVDA", "Nvidia-Aktie bricht ein: Chef Huang tritt zurück"),
        ("AAPL", "Apple-Finanzchef verlässt Konzern"),
        ("NVDA", "NVIDIA CEO HUANG TO STEP DOWN, SUCCESSOR TO BE NAMED"),
        ("NVDA", "NVIDIA: CEO JENSEN HUANG RESIGNS EFFECTIVE IMMEDIATELY"),
        ("NVDA", "Nvidia shares plunge after CEO Huang steps down"),
        ("NVDA", "Nvidia plunges as Huang resigns as CEO"),
        ("ORCL", "Oracle co-CEOs step down"),
        ("NVDA", "Nvidia CEO Jensen Huang takes medical leave"),
    ),
    chefs.ZURUECK: (
        ("DIS", "Disney brings back Bob Iger as CEO"),
        ("DIS", "Bob Iger returns as Disney CEO"),
        ("DIS", "Former Disney CEO returns to lead company"),
        ("ORCL", "Oracle CEO returns from medical leave"),
        ("ORCL", "Oracle CEO returns to work after surgery"),
        ("TSLA", "Tesla CEO returns to the company full time"),
        ("TSLA", "Tesla CEO Musk returns to the helm"),
        ("NFLX", "Netflix CEO is back at the helm"),
        ("META", "Meta rehires former CFO"),
        ("AMD", "AMD CEO reinstated by board"),
        ("NVDA", "Nvidia reinstates Jensen Huang as CEO"),
        ("NVDA", "Jensen Huang returns as CEO of Nvidia"),
        ("NVDA", "Jensen Huang is back as Nvidia CEO"),
        ("NVDA", "Nvidia CEO Jensen Huang returns to work"),
        ("NVDA", "Nvidia-Chef Huang kehrt an die Spitze zurück"),
    ),
    chefs.SOLL: (
        ("NVDA", "Senator Warren calls on Nvidia CEO to resign"),
        ("NVDA", "Nvidia shareholders push for CEO Huang to step down"),
        ("NVDA", "Trump says Nvidia CEO must resign"),
        ("NVDA", "Trump demands Nvidia CEO resign immediately"),
        ("NVDA", "Senatorin fordert Rücktritt von Nvidia-Chef Huang"),
        ("DIS", "Activist investor seeks to oust Disney CEO"),
        ("NVDA", "Calls grow for Nvidia CEO to resign"),
        ("NVDA", "Pressure mounts on Nvidia CEO to resign"),
    ),
    chefs.KOENNTE: (
        ("NVDA", "Nvidia CEO could step down as soon as January, sources say"),
        ("NVDA", "Nvidia CEO considers stepping down, WSJ reports"),
        ("NVDA", "Nvidia board weighs replacing CEO Huang"),
        ("NVDA", "Nvidia CEO weighs leaving company"),
    ),
    chefs.BLEIBT: (
        ("NVDA", "Nvidia CEO Huang refuses to resign over chip scandal"),
        ("NVDA", "Nvidia CEO rejects calls to step down"),
        ("NVDA", "Nvidia CEO Huang says he has no plans to step down"),
        ("NVDA", "Nvidia CEO Huang won't resign, company says"),
        ("NVDA", "Nvidia-Chef Huang schließt Rücktritt aus"),
        ("NVDA", "Nvidia CEO survives vote to oust him"),
        ("NVDA", "Nvidia board rejects Huang's resignation as CEO"),
        ("NVDA", "Nvidia CEO Huang will not step down"),
        ("NVDA", "Nvidia denies CEO Huang is leaving"),
        ("NVDA", "Nvidia denies report CEO Huang resigned"),
        ("NVDA", "Nvidia CEO Huang: 'I will not resign'"),
        ("NVDA", "NVIDIA CEO HUANG: I HAVE NO PLANS TO RETIRE"),
    ),
    chefs.AUSFALL: (
        ("NVDA", "Nvidia CEO Jensen Huang hospitalized"),
        ("NVDA", "Nvidia CEO Jensen Huang dies at 63"),
        ("NVDA", "Nvidia CEO arrested in chip smuggling case"),
    ),
    None: (
        ("NVDA", "Mohamed El-Erian has a warning for Jensen Huang as the Nvidia CEO returns to the spotlight"),
        ("NVDA", "Nvidia CEO returns to China as export curbs loom"),
        ("NVDA", "Nvidia CEO is back in Taiwan for supplier talks"),
        ("NVDA", "Nvidia CEO returns to Washington to lobby against chip bill"),
        ("NVDA", "Nvidia CEO says returns on AI spending are strong"),
        ("MSFT", "Microsoft CEO defends returns on AI investment"),
        ("META", "Meta CEO returns to court in antitrust case"),
        ("AAPL", "Apple CEO returns from China trip"),
        ("AMZN", "Amazon CEO wants staff to return to the office"),
        ("AMZN", "Amazon CEO tells employees to return to office five days a week"),
        ("TSLA", "Tesla CEO Musk returns to X with new poll"),
        ("ORCL", "Oracle CEO promises higher shareholder returns"),
        ("ORCL", "Oracle CEO Promises Higher Shareholder Returns"),
        ("AAPL", "Apple brings back blood oxygen feature, CEO says"),
        ("NVDA", "Nvidia CEO returns to CES stage with new chips"),
        ("JPM", "JPMorgan CEO Dimon warns market returns will be lower"),
        ("TSLA", "Tesla brings back free Supercharging, CEO Musk says"),
        ("NVDA", "Nvidia CEO leaves door open for China chip sales"),
        ("NVDA", "Nvidia CEO meets Commerce Department officials"),
        ("NVDA", "Nvidia CEO to testify as Justice Department widens probe"),
        ("JPM", "JPMorgan CEO Dimon says retirement savings at risk"),
        ("NVDA", "Nvidia CEO Huang leaves Beijing without deal"),
        ("AAPL", "Apple CEO Cook leaves analysts guessing on AI"),
        ("META", "Meta CEO Zuckerberg leaves courthouse after testimony"),
        ("AMZN", "Amazon CEO says 14,000 corporate workers fired"),
        ("NVDA", "Nvidia CEO says AI leaves no industry untouched"),
        ("MSFT", "Microsoft CEO Nadella says Windows 10 users retire old PCs"),
        ("NVDA", "Nvidia CEO under pressure as chip scandal widens"),
        ("NVDA", "Should Nvidia CEO Jensen Huang step down?"),
        ("NVDA", "Nvidia CEO declares Moore's Law dead"),
        ("NVDA", "Nvidia CEO says Moore's Law is dead"),
        ("NVDA", "President Trump leaves door open to Nvidia chip sales to China"),
        ("NVDA", "Nvidia hits back as CEO Huang faces probe"),
        ("TSLA", "Judge dismisses Tesla CEO Musk's appeal"),
        ("TSLA", "Musk leaves Tesla investors guessing on robotaxi"),
        ("META", "Meta chief AI scientist Yann LeCun leaves company"),
        ("META", "Meta AI chief quits after four months"),
        ("AMZN", "Amazon CEO won't leave China market"),
        ("NVDA", "Nvidia CEO out with new book on AI"),
        ("AAPL", "Apple CEO retires iPhone mini"),
        ("TSLA", "Tesla CEO Musk to leave White House role"),
        ("NVDA", "Nvidia engineer quits as CEO Huang cuts jobs"),
        ("NVDA", "Ex-Nvidia-Chef gründet Start-up"),
        ("NVDA", "Nvidia CEO goes to Washington to meet Trump"),
        ("NVDA", "Nvidia CEO to go to Beijing next month"),
        ("NVDA", "Nvidia shares fall as Intel CEO resigns"),
        ("AMD", "AMD gains as Nvidia CEO steps down"),
        ("NVDA", "Intel CEO resigns, Nvidia shares rise"),
        ("NVDA", "Trump demands Intel CEO resign, Nvidia gains"),
        ("NVDA", "Pat Gelsinger steps down as Intel CEO; Nvidia among winners"),
        ("NVDA", "Nvidia CEO's exit would be a blow, analysts say"),
    ),
}


@pytest.mark.parametrize("symbol, titel, soll", [(s, t, soll) for soll, faelle in FAELLE.items() for s, t in faelle])
def test_was_die_schlagzeile_ueber_den_chef_sagt(symbol, titel, soll):
    e = einordnen(Meldung(titel, "", "Reuters", datetime(2026, 12, 23, 9, tzinfo=timezone.utc)), AKTIEN[symbol])
    assert (e.klasse if e and e.klasse in chefs.NAMEN else None) == soll, e
    if soll in (chefs.GEHT, chefs.SOLL, chefs.KOENNTE, chefs.AUSFALL):
        assert e.wirkung >= 2 and e.stimmung < -0.15, e
    elif soll == chefs.ZURUECK:
        assert e.wirkung == 2 and e.stimmung > 0.15, e
    elif soll == chefs.BLEIBT:
        assert e.wirkung == 1 and e.stimmung == 0, e


def test_jeder_schritt_ist_eine_eigene_meldung():
    jetzt, gedaechtnis = datetime(2026, 12, 23, 9, tzinfo=timezone.utc), NewsGedaechtnis([])
    ablauf = (("Trump demands Nvidia CEO Huang resign", False), ("Trump demands resignation of Nvidia CEO Huang", True), ("Nvidia CEO Huang refuses to resign", False), ("Nvidia CEO Huang resigns", False),
              ("Nvidia CEO Jensen Huang steps down", True), ("Nvidia CEO Huang returns to work", False))
    for titel, schon_bekannt in ablauf:
        e = einordnen(Meldung(titel, "", "Reuters", jetzt), AKTIEN["NVDA"])
        assert gedaechtnis.bekannt(titel, "NVDA", e.klasse, jetzt, e.wirkung) == schon_bekannt, (titel, e)
        gedaechtnis.merken(titel, "NVDA", e.klasse, jetzt)


def test_lange_schlagzeilen_bremsen_nicht():
    lang = "Nvidia CEO " + "Jensen Huang and the board of the chip maker " * 40 + "leaves"
    start = datetime.now()
    for _ in range(20):
        chefs.lage(lang)
    assert (datetime.now() - start).total_seconds() < 2
