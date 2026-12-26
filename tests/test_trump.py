"""Trump-Alarm: Aus seinen Beiträgen wird nur dann eine Meldung, wenn sie Kurse bewegen kann. Die Sätze sind kurze Auszüge aus echten
Beiträgen von 2025 und 2026, die Antworten der Quellen sind nachgebaut (kein Netz)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

import test_app_kanal
import test_sofort
from signal_system import eilnews, live_engine, trump, vorschau
from signal_system.config import lade_config
from signal_system.eilnews import Quelle, aktuelle_lage, einordnungen
from signal_system.nachricht import Nachricht
from signal_system.papierdepot import PapierTrade
from test_app_kanal import Handy, anmelden
from test_sofort import AKTIEN

aufbau, buehne = test_app_kanal.aufbau, test_sofort.buehne
SOMMER = datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc)

BEISPIELE = [  # (Satz, Wirkung, Richtung, Überschrift)
    ("Today, I have implemented a 25% Tariff on Imports from Mexico and Canada (10% on Canadian Energy), and a 10% additional Tariff on China.", 3, -1,
     "Trump kündigt Zölle an: bis zu 25 % auf Mexiko, Kanada und China"),
    ("Therefore, if China does not withdraw its 34% increase above their already long term trading abuses by tomorrow, April 8th, 2025, the United States will impose ADDITIONAL Tariffs on China of 50%, effective April 9th.",
     3, -1, "Trump droht mit Zöllen: 50 % auf China, ab 9. April"),
    ("Therefore, I am recommending a straight 50% Tariff on the European Union, starting on June 1, 2025.", 3, -1, "Trump droht mit Zöllen: 50 % auf die EU, ab 1. Juni"),
    ("Because of their serious misrepresentation of the facts, and hostile act, I am increasing the Tariff on Canada by 10% over and above what they are paying now.", 3, -1,
     "Trump kündigt Zölle an: 10 % auf Kanada"),
    ("Starting October 1st, 2025, we will be imposing a 100% Tariff on any branded or patented Pharmaceutical Product, unless a Company IS BUILDING their Pharmaceutical Manufacturing Plant in America.", 3, -1,
     "Trump kündigt Zölle an: 100 % auf Medikamente, ab 1. Oktober"),
    ("I will be imposing a 100% Tariff on any and all movies that are made outside of the United States.", 3, -1, "Trump kündigt Zölle an: 100 % auf Filme"),
    ("We are taking a look at Semiconductors and the WHOLE ELECTRONICS SUPPLY CHAIN in the upcoming National Security Tariff Investigations.", 3, -1, "Trump lässt Zölle prüfen: auf Chips und Elektronik"),
    ("If that is not the case, a Tariff of at least 25% must be paid by Apple to the U.S.", 3, -1, "Trump droht Apple mit Zöllen: 25 %"),
    ("I am announcing a 50% TARIFF on Copper, effective August 1, 2025, after receiving a robust NATIONAL SECURITY ASSESSMENT.", 2, -1, "Trump kündigt Zölle an: 50 % auf Kupfer, ab 1. August"),
    ("I have just signed documents imposing a 100% Tariff on Anthracite Coal Imports that will make our coal mines BOOM, while at the same time providing additional National Security.", 1, -1,
     "Trump kündigt Zölle an: 100 % auf Kohle"),
    ("I am very pleased with this initial outcome, and the Tariffs announced on Saturday will be paused for a 30 day period to see whether or not a final Economic deal with Canada can be structured.", 3, 1,
     "Trump setzt Zölle für Kanada aus: 30 Tage"),
    ("I have just signed an Executive Order that will extend the Tariff Suspension on China for another 90 days.", 3, 1, "Trump verlängert die Zoll-Pause für China: 90 Tage"),
    ("After speaking with President Claudia Sheinbaum of Mexico, I have agreed that Mexico will not be required to pay Tariffs on anything that falls under the USMCA Agreement.", 3, 1,
     "Trump nimmt Zölle für Mexiko zurück"),
    ("We just completed a massive Deal with Japan, perhaps the largest Deal ever made.", 3, 1, "Trump meldet Handelsabkommen mit Japan"),
    ("OUR DEAL WITH CHINA IS DONE, SUBJECT TO FINAL APPROVAL WITH PRESIDENT XI AND ME.", 3, 1, "Trump meldet Handelsabkommen mit China"),
    ("The bad news is that China, perhaps not surprisingly to some, HAS TOTALLY VIOLATED ITS AGREEMENT WITH US.", 3, -1, "Trump wirft China Vertragsbruch vor"),
    ("Based on their egregious behavior, ALL TRADE NEGOTIATIONS WITH CANADA ARE HEREBY TERMINATED.", 3, -1, "Trump bricht Gespräche mit Kanada ab"),
    ("Don’t worry about China, it will all be fine!", 3, 1, "Trump beruhigt im Streit mit China"),
    ("THIS IS A GREAT TIME TO BUY!!! DJT", 3, 1, "Trump: „Jetzt ist eine gute Zeit zum Kaufen“"),
    ("DRUG PRICES TO BE CUT BY 59%, PLUS!", 3, -1, "Trump will Medikamentenpreise senken"),
    ("We have completed our very successful attack on the three Nuclear sites in Iran, including Fordow, Natanz, and Esfahan.", 3, -1, "Trump meldet Militäreinsatz: Iran"),
    ("It has been fully agreed by and between Israel and Iran that there will be a Complete and Total CEASEFIRE", 3, 1, "Trump meldet Waffenruhe: Iran"),
    ("Cook must resign, now!!!", 2, -1, "Trump will Wechsel an der Notenbank-Spitze"),
    ("The easiest way to save money in our Budget, Billions and Billions of Dollars, is to terminate Elon’s Governmental Subsidies and Contracts.", 3, -1, "Trump greift Tesla an"),
    ("Europe today “hit” another great American company, Google, with a $3.5 Billion Dollar fine, effectively taking money that would otherwise go to American Investments and Jobs.", 2, 0, "Trump nimmt Google in Schutz"),
]
BEISPIELE += [  # aus dem November 2024: Mit diesen Regeln wurde an ihnen nichts eingestellt
    ("On January 20th, as one of my many first Executive Orders, I will sign all necessary documents to charge Mexico and Canada a 25% Tariff on ALL products coming into the United States, and its ridiculous Open Borders.", 3, -1,
     "Trump kündigt Zölle an: 25 % auf Mexiko und Kanada, ab 20. Januar"),
    ("Until such time as they stop, we will be charging China an additional 10% Tariff, above any additional Tariffs, on all of their many products coming into the United States of America.", 3, -1,
     "Trump kündigt Zölle an: 10 % auf China"),
]
BEISPIELE += [  # aus 2026: Venezuela, der Krieg mit dem Iran, neue Zölle nach dem Urteil des Supreme Court
    ("The United States of America has successfully carried out a large scale strike against Venezuela and its leader, President Nicolas Maduro, who has been, along with his wife, captured and flown out of the Country.", 3, -1,
     "Trump meldet Militäreinsatz: Venezuela"),
    ("Moments ago, at my direction, the United States Central Command executed one of the most powerful bombing raids in the History of the Middle East, and totally obliterated every MILITARY target in Iran’s crown jewel, Kharg Island.", 3, -1,
     "Trump meldet Militäreinsatz: Iran"),
    ("United States aircraft just struck Iranian missile and drone storage locations, and coastal radar sites, for violating the Cease Fire Agreement, AGAIN!", 3, -1, "Trump meldet Militäreinsatz: Iran"),
    ("The United States is, as we speak, striking Iranian Targets near the Strait of Hormuz.", 3, -1, "Trump meldet Militäreinsatz: Iran"),
    ("The United States will be hitting Iran (Whose Navy, Air Force, Radar, Anti Aircraft, and all other forms of Defense, together with most of its offensive capability, are GONE!), VERY HARD TONIGHT.", 3, -1,
     "Trump droht mit Angriff: Iran"),
    ("If they don’t, we’ll hit Iran very hard again, just like we did last week, only harder!!!", 3, -1, "Trump droht mit Angriff: Iran"),
    ("Everyone should immediately evacuate Tehran!", 3, -1, "Trump droht mit Angriff: Iran"),
    ("Iran is all talk and no action. They’ve taken too long to negotiate a deal that would have been great for them, now they will have to pay the price!!!", 3, -1, "Trump droht mit Angriff: Iran"),
    ("Effective immediately, the United States Navy, the Finest in the World, will begin the process of BLOCKADING any and all Ships trying to enter, or leave, the Strait of Hormuz.", 3, -1,
     "Trump kündigt Seeblockade an: Iran"),
    ("Three World Class American Destroyers just transited, very successfully, out of the Strait of Hormuz, under fire.", 3, -1, "Trump meldet Beschuss: Iran"),
    ("I have just been informed by our Great Military that last night the Iranians shot down one of our highly sophisticated Apache Helicopters while patrolling over the Strait of Hormuz.", 3, -1,
     "Trump meldet Beschuss: Iran"),
    ("There will be no deal with Iran except UNCONDITIONAL SURRENDER!", 3, -1, "Trump lehnt Abkommen mit dem Iran ab"),
    ("I just cancelled the trip of my representatives going to Islamabad, Pakistan, to meet with the Iranians.", 3, -1, "Trump sagt Gespräche mit dem Iran ab"),
    ("There are no talks or conversations going on, or scheduled, with the Islamic Republic of Iran.", 3, -1, "Trump: Keine Gespräche mit dem Iran"),
    ("I have just read the response from Iran’s so-called “Representatives.” I don’t like it — TOTALLY UNACCEPTABLE!", 3, -1, "Trump: Einigung mit dem Iran wackelt"),
    ("The Islamic Republic of Iran has asked us to continue “talks.” We have agreed to do so, but the United States has stated to them, in no uncertain terms, that the Cease Fire is OVER!", 3, -1,
     "Trump: Waffenruhe mit dem Iran ist vorbei"),
    ("Today, I have, as President of the United States of America, cancelled the scheduled strikes and bombings against Iran this evening.", 3, 1, "Trump meldet Entspannung: Iran"),
    ("Iran’s New Regime President, much less Radicalized and far more intelligent than his predecessors, has just asked the United States of America for a CEASEFIRE!", 3, 1,
     "Trump stellt Waffenruhe in Aussicht: Iran"),
    ("Russia and Ukraine will immediately start negotiations toward a Ceasefire and, more importantly, an END to the War.", 2, 1, "Trump meldet Gespräche über Waffenruhe: Russland und Ukraine"),
    ("The Christmas Ceasefire between Russia and Ukraine (which both sides agreed to upon my request!) is in effect NOW, and will continue through December 26th.", 2, 1,
     "Trump meldet Waffenruhe: Russland und Ukraine"),
    ("Talks are continuing, at a rapid pace, with the Islamic Republic of Iran.", 3, 1, "Trump lobt Gespräche mit dem Iran"),
    ("We are getting very close to meeting our objectives as we consider winding down our great Military efforts in the Middle East with respect to the Terrorist Regime of Iran.", 3, 1,
     "Trump stellt Kriegsende in Aussicht: Iran"),
    ("The Deal with the Islamic Republic of Iran is now complete.", 3, 1, "Trump meldet Einigung: Iran"),
    ("THE STRAIT OF HORMUZ IS COMPLETELY OPEN AND READY FOR BUSINESS AND FULL PASSAGE, BUT THE NAVAL BLOCKADE WILL REMAIN IN FULL FORCE AND EFFECT.", 3, 1, "Trump: Straße von Hormus ist offen"),
    ("Ships caught in the Strait of Hormuz due to our amazing and unprecedented Naval Blockade, which will now be lifted, may start the process of “heading home!”", 3, 1, "Trump hebt Seeblockade auf: Iran"),
    ("I, as President of the United States of America, will be, effective immediately, raising the 10% Worldwide Tariff on Countries, many of which have been “ripping” the U.S. off for decades, without retribution (until I came "
     "along!), to the fully allowed, and legally tested, 15% level.", 3, -1, "Trump kündigt Zölle an: 15 % auf alle Länder, ab sofort"),
    ("Any Country that wants to “play games” with the ridiculous supreme court decision, especially those that have “Ripped Off” the U.S.A. for years, will be met with a much higher Tariff.", 3, -1,
     "Trump droht mit Zöllen: auf Länder, die sich nicht an Absprachen halten"),
    ("Effective immediately, any Country doing business with the Islamic Republic of Iran will pay a Tariff of 25% on any and all business being done with the United States of America.", 3, -1,
     "Trump kündigt Zölle an: 25 % auf Länder, die mit dem Iran handeln, ab sofort"),
    ("A Country supplying Military Weapons to Iran will be immediately tariffed, on any and all goods sold to the United States of America, 50%, effective immediately.", 3, -1,
     "Trump kündigt Zölle an: 50 % auf Länder, die Waffen an den Iran liefern, ab sofort"),
    ("If Canada makes a deal with China, it will immediately be hit with a 100% Tariff against all Canadian goods and products coming into the U.S.A.", 3, -1, "Trump droht mit Zöllen: 100 % auf Kanada"),
    ("I am hereby increasing South Korean TARIFFS on Autos, Lumber, Pharma, and all other Reciprocal TARIFFS, from 15% to 25%.", 3, -1,
     "Trump kündigt Zölle an: 25 % auf Autos und Medikamente sowie Holz und Möbel aus Südkorea, ab sofort"),
    ("Canada feels entitled. On January First, 2027, Tariffs on all Cars, Trucks, both large and small, Automotive Parts, and Steel, will be increased to 50%.", 3, -1,
     "Trump kündigt Zölle an: 50 % auf Autos, Lastwagen und Stahl aus Kanada, ab 1. Januar"),
    ("Numerous European Countries have been discussing a Digital Services Tax on American Companies. Any Country that imposes such a Tax will immediately be met with a 100% TARIFF on any and all Goods sent to the United States of America.",
     3, -1, "Trump kündigt Zölle an: 100 % auf Länder mit Digitalsteuern"),
    ("MEXICO MUST STOP THEM, NOW, and if they do not do so, the Tariffs on Mexico will be IMMEDIATELY DOUBLED.", 3, -1, "Trump droht mit doppelten Zöllen: auf Mexiko"),
    ("I’ve been waiting patiently for the EU to fulfill their side of the Historic Trade Deal we agreed. I agreed to give her until our Country’s 250th Birthday or, unfortunately, their Tariffs would immediately jump to much higher levels.",
     3, -1, "Trump droht mit Zöllen: auf die EU"),
    ("I am now heading to China, from the Philippines, where we had a wonderful meeting on Trade. I am pleased to announce that we made a new and completely different Trade Deal with the Philippines.", 2, 1,
     "Trump meldet Handelsabkommen mit den Philippinen"),
    ("AI WILL BE DESTROYED IN ITS INFANCY! I will be doing a ONE RULE Executive Order this week.", 2, 0, "Trump kündigt Regeln für KI an"),
    ("The NVIDIA Board of Directors has made the correct and proper decision to return Jensen Huang to the position of CEO. NVIDIA should continue its thorough internal investigation of the Company’s compliance with U.S. export controls.", 2, 1,
     "Trump über Nvidia: gute Nachricht"),
    ("Congress should do its work, but if nothing is found, it should be ended, Jensen should be allowed to focus on growing NVIDIA, and they should continue to dominate China in what has become the single most important weapon, A CHIP.", 2, 0,
     "Trump nimmt Nvidia in Schutz"),
]
STILL = [  # Davon schreibt er jeden Tag etwas
    "Tariffs will help build back our American Copper Industry, and strengthen our National Defense.",
    "BILLIONS OF DOLLARS IN TARIFFS ARE NOW FLOWING INTO THE UNITED STATES OF AMERICA!",
    "MAKE YOUR PRODUCT IN THE USA AND THERE ARE NO TARIFFS!",
    "Canada is a Tariff abuser, and always has been, but the United States is not going to be subsidizing Canada any longer.",
    "“Too Late” Powell must now LOWER THE RATE.",
    "This would be a PERFECT time for Fed Chairman Jerome Powell to cut Interest Rates.",
    "Congratulations to our new Ambassador to China, David Perdue!",
    "We have done very little business with India, their Tariffs are too high, among the highest in the World.",
    "Hopefully, an acceptable ceasefire will be observed, and both Countries will be held accountable for respecting the sanctity of these direct negotiations.",
    "This is Biden’s Stock Market, not Trump’s.",
    "The Fed would be MUCH better off CUTTING RATES as U.S. Tariffs start to transition (ease!) their way into the economy.",  # die Zinsen, nicht die Zölle
    "Ellie Cohanim on Israel, and Phill Flynn on Tariffs, were GREAT on Fox & Friends this morning.",
    "As American as Apple Pie, and we will always protect it from Tariffs of 100% on China!"[:25],
    "RT @realDonaldTrumpAny Country aligning themselves with the Anti-American policies of BRICS, will be charged an ADDITIONAL 10% Tariff.",
    "“The European Union will impose a 25% tariff on American products starting on June 1”",
    "https://truthsocial.com/@realDonaldTrump/114000000000000000",
    "",
    # Überschriften aus der Zeitung, die er nur teilt
    "NEW: Trump confirms talks with Cuba, hopeful he will strike deal: https://www.foxnews.com/video/6388671040112",
    "US allies need to get a grip – step up and help open the Strait of Hormuz: https://nypost.com/2026/03/17/opinion/us-allies-germany-the-uk-owe-america-their-help/",
    "Trump open to Iran deal as US strikes targets in Tehran tonight: www.foxnews.com/video/6388674503112",
    # Rückblick, Eigenlob, Wahlkampf
    "Our recent successful negotiation with China, and many others, put us in a strong position only because we had Tariffs with which to negotiate fair and sustainable Deals.",
    "The Failing New York Times did everything possible to make my very successful meeting with President Xi, of China, look as bad as possible.",
    "That heavy inventory purchase is now, however, wearing thin, and soon Tariffs will be paid on everything they apply to, without avoidance.",
    "Numbers recently released show that TARIFFS have reduced the Trade Deficit of the United States by more than half.",
    "Our long ago stolen businesses are now coming back to America from Canada in order to avoid paying tariffs.",
    "Businesses are opening up because these foreign companies and countries don’t want to pay the Tariffs that I imposed on them.",
    "TERMINATE THE FILIBUSTER NOW, END THE RIDICULOUS SHUTDOWN IMMEDIATELY!",
    "She sort of reminds me of a Rotten Apple, really bad!",
    "She is adding so many Taxes, a Food and Beverage Tax, Digital Services Tax, Utilities Tax, and more.",
    "There was great speculation that highly respected Kevin Hassett was going to be named Chairman of the Fed.",
    "Google has recently stated that they want to build a massive Plant in Finland, all because they are finding permitting too difficult in the United States.",
    # Krieg, aber keine Neuigkeit
    "Last weekend, the United States successfully carried out a massive precision strike on Iran’s nuclear enrichment facilities.",
    "The choice for the Iran-backed Houthis is clear: Stop shooting at U.S. ships, and we will stop shooting at you.",
    "I had an excellent conversation with the Prime Minister of Qatar, wherein much was discussed with respect to the Islamic Republic of Iran.",
    "There will be NO TOLLS in the Hormuz Strait for 60 days during the Cease Fire Period.",
    "Should there be any change with respect to Iran, the United States of America is “locked and loaded” and ready to go.",
    "The deal with Iran will either be a great and meaningful one, or there will be no deal.",
    "For the treasonous SCUM that refuses to accurately report on our Military Operation in Iran: We are producing Munitions at levels never seen before.",
    "Translation: 99.99% of Iranian missiles and drones have been shot down or, in any event, not caused U.S. deaths.",
]


@pytest.mark.parametrize("satz,wirkung,richtung,titel", BEISPIELE)
def test_echte_beitraege(satz, wirkung, richtung, titel):
    l = trump.lesen(satz, SOMMER)
    assert l and (l.wirkung, l.richtung, l.titel) == (wirkung, richtung, titel)
    assert l.satz.strip("… ") in satz, "das Zitat steht wörtlich so im Beitrag"


@pytest.mark.parametrize("satz", STILL)
def test_alltag_bleibt_still(satz):
    l = trump.lesen(satz, SOMMER)
    assert l is None or l.wirkung < 2, l


@pytest.mark.parametrize("satz,titel", [
    ("I will be imposing a 200% Tariff on Rare Earth Magnets, effective immediately.", "Trump kündigt Zölle an: 200 % auf ‚Rare Earth Magnets‘, ab sofort"),
    ("A 35% Tariff will be put on all Ships and Cranes!", "Trump kündigt Zölle an: 35 % auf ‚Ships and Cranes‘"),
    ("Today I raised the Tariff on Robots to 40%.", "Trump kündigt Zölle an: 40 % auf Roboter und Maschinen"),
    ("I just signed a 10% Tariff on every single Country in the World.", "Trump kündigt Zölle an: 10 % auf alle Länder"),
    ("I will be imposing Tariffs on Monday.", "Trump kündigt Zölle an"),
])
def test_worauf_die_zoelle_gelten(satz, titel):
    """„Zölle an: 200 %“ allein klänge nach allem. Kennt das System die Ware nicht, zeigt es seine eigenen Worte."""
    assert trump.lesen(satz, SOMMER).titel == titel


def test_zwei_dinge_in_einem_beitrag():
    """9. April 2025: Der S&P 500 stieg danach um 9,5 %. Allein der erste Satz hätte nach dem Gegenteil geklungen."""
    text = ("Based on the lack of respect that China has shown to the World’s Markets, I am hereby raising the Tariff charged to China by the United States of America to 125%, effective immediately. "
            "Based on the fact that more than 75 Countries have called, I have authorized a 90 day PAUSE, and a substantially lowered Reciprocal Tariff during this period, of 10%, also effective immediately.")
    l = trump.lesen(text, SOMMER)
    assert (l.wirkung, l.richtung, l.titel) == (3, 0, "Trump ändert Zölle: 125 % auf China, 90 Tage Pause für alle Länder")
    assert set(l.klassen) == {"Zölle", "Zölle gelockert"} and "NVDA" in l.aktien


def test_verhandelt_und_droht():
    """30. März 2026: erst die gute, dann die schlechte Nachricht. Wer nur eine Hälfte liest, liegt falsch."""
    text = ("The United States of America is in serious discussions with A NEW, AND MORE REASONABLE, REGIME to end our Military Operations in Iran. Great progress has been made but, if for any reason a deal is not shortly reached, "
            "we will conclude our lovely “stay” in Iran by blowing up and completely obliterating all of their Electric Generating Plants, Oil Wells and Kharg Island.")
    l = trump.lesen(text, SOMMER)
    assert (l.wirkung, l.richtung, l.titel) == (3, 0, "Trump verhandelt und droht zugleich: Iran") and set(l.klassen) == {"Waffenruhe", "Krieg und Angriffe"}


def test_strike_deal_ist_kein_angriff():
    l = trump.lesen("I hope that we can, tonight, strike a deal with Iran.", SOMMER)
    assert l.wirkung == 1 and "Angriff" not in l.titel and "Militär" not in l.titel


def test_geteilte_artikel_nur_aus_der_zeitung():
    """Die Überschrift einer Zeitung ist keine Ansage von ihm, ein Dokument der Regierung schon."""
    satz = "Trump imposes a 25% Tariff on Canada, effective immediately: https://"
    assert trump.lesen(satz + "www.foxnews.com/video/6388674503112", SOMMER) is None or trump.lesen(satz + "www.foxnews.com/video/6388674503112", SOMMER).wirkung == 1
    selbst = "I am imposing a 25% Tariff on Canada, effective immediately: https://"
    assert trump.lesen(selbst + "nypost.com/a/", SOMMER).wirkung == 1 and trump.lesen(selbst + "www.whitehouse.gov/presidential-actions/2026/02/x/", SOMMER).wirkung == 3


def test_termin_in_deutscher_zeit():
    ruft = "NEWS CONFERENCE ON RECIPROCAL TARIFFS TODAY, 1:00 P.M., THE OVAL OFFICE."
    assert trump.lesen(ruft, datetime(2025, 2, 13, 13, 49, tzinfo=timezone.utc)).titel == "Trump spricht heute um 19:00 Uhr über Zölle und Handel"
    assert trump.lesen(ruft, datetime(2025, 3, 20, 13, 49, tzinfo=timezone.utc)).titel == "Trump spricht heute um 18:00 Uhr über Zölle und Handel", "in den Wochen, in denen nur die USA Sommerzeit haben"
    abends = "I will be giving an ADDRESS TO THE NATION ON TARIFFS tonight at 9:00 P.M."
    assert trump.lesen(abends, datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc)).titel == "Trump spricht morgen um 03:00 Uhr über Zölle und Handel"


# ---------------------------------------------------------------- Quellen
def nummer(zeit: datetime) -> str:
    return str(int(zeit.timestamp() * 1000) << 16)


def bsky(text: str, zeit: datetime, rkey: str = "3laa", link: str = "", **k) -> dict:
    record = {"$type": "app.bsky.feed.post", "text": text, "createdAt": zeit.isoformat().replace("+00:00", "Z")}
    if link:
        record["facets"] = [{"index": {"byteStart": 0, "byteEnd": 4}, "features": [{"$type": "app.bsky.richtext.facet#link", "uri": link}]}]
    record |= k.pop("record", {})
    return {"post": {"uri": f"at://did:plc:spiegel/app.bsky.feed.post/{rkey}", "record": record}, **k}


def feed(*eintraege: tuple[str, datetime, str], art: str = "original", bild: str = "") -> bytes:
    """So sieht der Feed des Archivs aus (nachgelesen am 22.12.2026)."""
    items = "".join(
        f"<item> <title><![CDATA[{text[:80]}]]></title> <link>https://www.trumpstruth.org/statuses/{i}</link> <description><![CDATA[<p>{text}</p>"
        + (f'<p><a href="{bild}">View image</a></p>' if bild else "") + f"]]></description> <dc:creator>Donald J. Trump</dc:creator> <guid>https://www.trumpstruth.org/statuses/{i}</guid> "
        f"<pubDate>{zeit:%a, %d %b %Y %H:%M:%S} +0000</pubDate> " + (f"<truth:originalUrl>https://truthsocial.com/@realDonaldTrump/{nr}</truth:originalUrl> <truth:originalId>{nr}</truth:originalId> " if nr else "")
        + f"<archive:postType>{art}</archive:postType> <archive:removed>false</archive:removed> "
        + (f'<media:content url="{bild}" medium="image"> <media:thumbnail url="{bild}?klein" /> </media:content> ' if bild else "") + "</item>"
        for i, (text, zeit, nr) in enumerate(eintraege, 1))
    raeume = " ".join(f'xmlns:{k}="https://example.com/{k}"' for k in ("dc", "truth", "archive", "media"))
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" {raeume}><channel><title>Trump’s Truth</title>{items}</channel></rss>'.encode()


ZOLL = "Therefore, I am recommending a straight 50% Tariff on the European Union, starting on June 1, 2025. Thank you for your attention to this matter!"


def test_zeitpunkt_steckt_in_der_nummer():
    zeit = datetime(2026, 4, 28, 13, 29, 7, tzinfo=timezone.utc)
    assert trump.zeit_aus_nummer(nummer(zeit)) == zeit
    assert trump.zeit_aus_nummer("12345") is None and trump.zeit_aus_nummer("") is None and trump.zeit_aus_nummer("9" * 20) is None


def test_bluesky_spiegel_lesen():
    zeit = datetime(2026, 12, 9, 16, 0, tzinfo=timezone.utc)
    nr, wurzel = nummer(zeit), "at://did:plc:spiegel/app.bsky.feed.post/3lbb"
    antwort = {"feed": [
        bsky(ZOLL, zeit + timedelta(seconds=40), "3laa", f"https://truthsocial.com/@realDonaldTrump/{nr}"),
        bsky("Tariffs of 100% on China will be imposed, says someone else", zeit, "3lxx", reason={"$type": "app.bsky.feed.defs#reasonRepost"}),
        bsky("as one of the Policies, I am hereby imposing a 100% Tariff on China. 2/2", zeit + timedelta(seconds=62), "3lcc", record={"reply": {"root": {"uri": wurzel}, "parent": {"uri": wurzel}}}),
        bsky("After careful consideration, and because of the very hostile actions … 1/2", zeit + timedelta(seconds=60), "3lbb"),
        bsky("I will be imposing a 100% Tariff on any and all movies that are made outside of the …", zeit, "3ldd"),
        bsky("", zeit, "3lee"),
        {"post": {}}, {},
    ]}
    b = {x.text[:9]: x for x in trump.lies_bluesky(antwort)}
    assert set(b) == {"Therefore", "After car", "I will be"}
    eins = b["Therefore"]
    assert eins.zeit == zeit and eins.link == f"https://truthsocial.com/@realDonaldTrump/{nr}" and eins.quelle == "Truth Social" and eins.ganz, "die Zeit von Truth Social, nicht die des Spiegels"
    faden = b["After car"]
    assert faden.text == "After careful consideration, and because of the very hostile actions as one of the Policies, I am hereby imposing a 100% Tariff on China." and faden.ganz
    assert not b["I will be"].ganz, "abgeschnitten"
    assert trump.lies_bluesky({}) == [] and trump.lies_bluesky({"feed": None}) == []


def test_bluesky_teile_mit_nummer_davor():
    """So schreibt es der erste Spiegel (gesehen am 25.12.2026). Erkennt das System darin nicht den Beitrag aus dem Archiv, meldet es ihn zweimal."""
    zeit, antwort = datetime(2026, 12, 23, 23, 35, tzinfo=timezone.utc), {"reply": {"root": {"uri": "at://did:plc:spiegel/app.bsky.feed.post/3aa"}}}
    archiv, = trump.lies_feed(feed(("The Christmas Ceasefire between Russia and Ukraine (which both sides agreed to upon my request!) is in effect NOW, and will continue through December 26th.", zeit, nummer(zeit))))
    teile = [bsky("(1/3) The Christmas Ceasefire between Russia and Ukraine (which both sides agreed to upon my request! )", zeit, "3aa"),
             bsky("(2/3) is in effect NOW, and will continue", zeit, "3zz", record=antwort), bsky("(3/3) through December 26th.", zeit, "3bb", record=antwort)]
    faden, = trump.lies_bluesky({"feed": teile[::-1]})
    assert faden.text == "The Christmas Ceasefire between Russia and Ukraine (which both sides agreed to upon my request!) is in effect NOW, and will continue through December 26th."
    assert faden.ganz and faden.id == archiv.id
    for da in (1, 2):  # die anderen Teile stehen noch nicht dort
        anfang, = trump.lies_bluesky({"feed": teile[:da]})
        assert not anfang.ganz and anfang.spur == archiv.spur
    assert trump.lies_bluesky({"feed": teile[1:]}) == [], "der Anfang ist aus der Antwort gerutscht: kein neuer Beitrag"


@pytest.mark.parametrize("text", ["We will never forget the Heroes of 9/11", "9/11 was a terrible day for our Country", "7/4 is the GREATEST day of the year!"])
def test_ein_datum_ist_keine_teilnummer(text):
    b, = trump.lies_bluesky({"feed": [bsky(text, datetime(2026, 9, 11, 13, 0, tzinfo=timezone.utc))]})
    assert b.text == text and b.ganz


@pytest.mark.parametrize("spiegel, original", [  # So kommt es beim schnellen Spiegel an, so hat er es geschrieben
    ("The Ceasefire (which both sides agreed to upon my request! ) is in effect NOW", "The Ceasefire (which both sides agreed to upon my request!) is in effect NOW"),
    ("They loved the U. S. A. , and wanted to see it become GREAT! ! ! President DJT", "They loved the U.S.A., and wanted to see it become GREAT!!! President DJT"),
    ("our great U. S. Coal Miners. President DONALD J. TRUMP", "our great U.S. Coal Miners. President DONALD J. TRUMP"),
    ("I told him, “MAKE A DEAL. ” NO MORE", "I told him, “MAKE A DEAL.” NO MORE"),
    ("a Tariff of 12. 5% on China", "a Tariff of 12.5% on China"),
    ("Gasoline just broke $1. 98 a Gallon, and $5. 7 Billion", "Gasoline just broke $1.98 a Gallon, and $5.7 Billion"),
    ("It starts on April 9. 50% is a lot. In 2025. 50% of all", "It starts on April 9. 50% is a lot. In 2025. 50% of all"),
    ("He said “We will win” and left", "He said “We will win” and left"),
])
def test_luecken_des_schnellen_spiegels(spiegel, original):
    assert trump.lies_bluesky({"feed": [bsky(spiegel, SOMMER)]})[0].text == original


def test_gekuerzter_link_am_ende_heisst_nicht_abgeschnitten():
    ganz = lambda text: trump.lies_bluesky({"feed": [bsky(text, SOMMER)]})[0].ganz
    assert ganz("Witkoff, Kushner oversee Russia-Ukraine prisoner exchange: abcnews.com/Internationa...")
    assert not ganz("I am hereby announcing that, starting on February 1st, we will be charging ...") and not ganz("x" * 290)


def test_links_zaehlen_nicht():
    zeit = datetime(2026, 12, 25, 11, 0, tzinfo=timezone.utc)
    for archiv, spiegel in (("Witkoff, Kushner oversee prisoner exchange: https://abcnews.com/International/witkoff/story?utm_source=x", "Witkoff, Kushner oversee prisoner exchange:"),
                            ("Trump signs the Farm Act of 2026: https://www.youtube.com/watch?v=OM8uXyZ", "Trump signs the Farm Act of 2026: www.youtube.com/watch?v=OM8u...")):
        assert trump._beitrag(archiv, "", zeit, "", True).spur == trump._beitrag(spiegel, "", zeit, "", True).spur
        assert trump.lesen(archiv) is None and trump.lesen(spiegel) is None, "ein Video auf YouTube ist keine Nachricht über Google"


def test_bluesky_langer_text_als_vorschau_oder_bild():
    zeit = datetime(2026, 12, 9, 16, 0, tzinfo=timezone.utc)
    lang = "The European Union, which was formed for the primary purpose of taking advantage of the United States on TRADE, has been very difficult to deal with. " + ZOLL
    for embed in ({"$type": "app.bsky.embed.images", "images": [{"alt": lang}]},
                  {"$type": "app.bsky.embed.external", "external": {"uri": f"https://truthsocial.com/@realDonaldTrump/{nummer(zeit)}", "description": lang, "title": "Truth"}}):
        x, = trump.einordnen_alle(trump.lies_bluesky({"feed": [bsky(lang[:120] + "…", zeit, record={"embed": embed})]}))
        assert x.lesart.titel == "Trump droht mit Zöllen: 50 % auf die EU, ab 1. Juni" and x.titel == "Therefore, I am recommending a straight 50% Tariff on the European Union, starting on June 1, 2025."
    fremd, = trump.lies_bluesky({"feed": [bsky("Must read!", zeit, record={"embed": {"external": {"uri": "https://example.com/a", "description": ZOLL}}})]})
    assert fremd.text == "Must read!", "der Text einer verlinkten Seite ist nicht von ihm"


def test_archiv_lesen():
    zeit, foto = datetime(2026, 12, 9, 16, 0, 5, tzinfo=timezone.utc), "https://truth-archive.example.com/a.jpg"
    eins, zwei, drei = trump.lies_feed(feed(
        ("We&#8217;re doing great!<br />" + ZOLL, zeit + timedelta(minutes=3), nummer(zeit)), ("RT @someone I am hereby imposing Tariffs", zeit, nummer(zeit)),
        ("Donâ\x80\x99t worry about China, it will all be fine!", zeit, ""), ("It will all be fine! " * 30, zeit, nummer(zeit))))
    assert eins.zeit == zeit and eins.text.startswith("We’re doing great!\nTherefore") and eins.ganz and eins.nummer == nummer(zeit) and eins.bild == ""
    assert zwei.text == "Don’t worry about China, it will all be fine!" and zwei.link == "https://www.trumpstruth.org/statuses/3" and zwei.zeit == zeit
    assert len(drei.text) > 500
    mit_foto, = trump.lies_feed(feed((ZOLL, zeit, nummer(zeit)), bild=foto))
    assert mit_foto.bild == foto and mit_foto.text == ZOLL, "„View image“ hat das Archiv dazugeschrieben"
    assert trump.lies_feed(feed(("", zeit, nummer(zeit)), bild=foto)) == [], "nur ein Bild"
    assert trump.lies_feed(feed((ZOLL, zeit, nummer(zeit)), art="retruth")) == []
    with pytest.raises(Exception):
        trump.lies_feed(b"<html>Just a moment")


def test_zugang_fragt_nur_freie_schnittstellen(monkeypatch):
    """Truth Social selbst wird nie abgefragt."""
    zeit, gefragt = datetime.now(timezone.utc) - timedelta(minutes=1), []

    class Antwort:
        content = feed((ZOLL, zeit, nummer(zeit)))
        raise_for_status = staticmethod(lambda: None)
        json = staticmethod(lambda: {"feed": [bsky(ZOLL, zeit, link=f"https://truthsocial.com/@realDonaldTrump/{nummer(zeit)}")]})

    monkeypatch.setattr(trump.requests, "get", lambda url, **k: gefragt.append((url, k.get("params"), k["headers"]["User-Agent"])) or Antwort)
    quellen = [q for q in eilnews.quellen_aus_config(lade_config()) if q.name.startswith("Trump")]
    assert [q.name for q in quellen] == ["Trump", "Trump 2", "Trump Archiv"] and all(q.takt >= 15 for q in quellen)
    geholt = [q.holen() for q in quellen]
    assert [x.lesart.titel for liste in geholt for x in liste] == ["Trump droht mit Zöllen: 50 % auf die EU, ab 1. Juni"] * 3
    assert len({x.id for liste in geholt for x in liste}) == 1, "derselbe Beitrag, egal von welchem Spiegel"
    assert {url.split("/")[2] for url, *_ in gefragt} == {"public.api.bsky.app", "trumpstruth.org"} and gefragt[0][1]["actor"].endswith(".bsky.social")
    assert not any("@" in agent for *_, agent in gefragt)


def test_zeitangabe_des_schnellen_spiegels_ist_zu_spaet(monkeypatch):
    """Er nennt den Moment, in dem er kopiert hat: zwei Minuten nach dem Original. Ohne Abzug fehlte der erste Ruck in der Kursreaktion."""
    kopiert = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(seconds=5)
    original = kopiert - timedelta(seconds=97)
    antwort = {"feed": [bsky(ZOLL, kopiert, "3a"), bsky("MERRY CHRISTMAS TO ALL!", kopiert, "3b", link=f"https://truthsocial.com/@realDonaldTrump/{nummer(original)}")]}
    monkeypatch.setattr(trump.requests, "get", lambda *a, **k: type("Antwort", (), {"raise_for_status": lambda s: None, "json": lambda s: antwort})())
    schnell, ersatz = ({b.text[:5]: b.zeit for b in q.holen()} for q in eilnews.quellen_aus_config(lade_config()) if q.name in ("Trump", "Trump 2"))
    assert schnell[ZOLL[:5]] == kopiert - timedelta(seconds=120), "geschätzt"
    assert abs(schnell["MERRY"] - original) < timedelta(seconds=1), "mit der Nummer des Originals steht der Zeitpunkt fest"
    assert ersatz[ZOLL[:5]] == kopiert, "der zweite Spiegel nennt schon den Zeitpunkt des Originals"


# ---------------------------------------------------------------- Im laufenden System
def posten(b, text: str, vor: float = 20, ganz: bool = True, nr: str = "") -> None:
    zeit = b.zeit.astimezone(timezone.utc) - timedelta(seconds=vor)
    b.ticker.aufnehmen(trump.einordnen_alle([trump._beitrag(text, nr or nummer(zeit), zeit, "", ganz)]))


CHINA = "Starting November 1st, 2025, the United States of America will impose a Tariff of 100% on China, over and above any Tariff that they are currently paying. It is “impossible” to believe!"


def test_alarm_kommt_sofort_und_nur_einmal(buehne):
    b = buehne()
    b.weiter(8, QQQ=100.0)
    posten(b, CHINA)
    text, = b.weiter(8, QQQ=100.0)
    zeilen = text.split("\n")
    assert zeilen[0] == "🇺🇸 Trump kündigt Zölle an: 100 % auf China, ab 1. November – eher schlecht 📉"
    assert zeilen[1] == "„Starting November 1st, 2025, the United States of America will impose a Tariff of 100% on China, over and above any Tariff that they are currently paying.“"
    assert zeilen[2] == "Donald Trump auf Truth Social, gerade eben"
    assert zeilen[-1] == "Trifft vor allem: Nvidia, Apple, Tesla", zeilen
    posten(b, CHINA)                                                # der zweite Spiegel, Sekunden später
    posten(b, CHINA[:150] + "…", ganz=False)
    assert b.weiter(60, QQQ=99.9) == []
    b.meldung("TRUMP: US WILL IMPOSE A TARIFF OF 100% ON CHINA FROM NOVEMBER 1", quelle="FinancialJuice")
    b.meldung("Trump announces 100% tariffs on China starting Nov 1", quelle="Reuters")
    assert not [t for t in b.weiter(60, QQQ=99.9) if t.startswith("🌍")], "darüber schreibt gleich jeder: Er hat es schon erzählt"


def test_anfuehrungszeichen_beenden_das_zitat_nicht(buehne):
    """Die App sucht „…“ in der Meldung und bietet dafür die Übersetzung an."""
    b = buehne()
    b.weiter(8, QQQ=100.0)
    posten(b, "Because of their “hostile” act, I am increasing the Tariff on Canada by 10% over and above what they are paying now.")
    text, = b.weiter(8, QQQ=100.0)
    assert text.split("\n")[1] == "„Because of their ‚hostile‘ act, I am increasing the Tariff on Canada by 10% over and above what they are paying now.“"


def test_abgeschnitten_kommt_der_ganze_text_noch_dran(buehne):
    """Bluesky erlaubt 300 Zeichen. Steht das Wichtige dahinter, kommt es über das Archiv ein paar Minuten später."""
    b = buehne()
    b.weiter(8, QQQ=100.0)
    lang = "I have been in very long and very serious conversations about what has been taking place all over the World, and none of it was good for our wonderful Country, " * 2 + CHINA
    posten(b, lang[:280] + "…", ganz=False)
    assert b.weiter(60, QQQ=100.0) == []
    posten(b, lang, vor=200)
    text, = b.weiter(8, QQQ=100.0)
    assert text.startswith("🇺🇸 Trump kündigt Zölle an: 100 % auf China") and "vor 3 Min" in text


def test_kleineres_wartet_auf_den_kurs(buehne):
    b = buehne()
    b.weiter(20, QQQ=100.0)
    posten(b, "I am announcing a 50% TARIFF on Copper, effective August 1, 2025.")
    assert b.weiter(60, QQQ=100.0) == [], "bewegt den Markt nicht, also keine Meldung"
    texte = b.weiter(60, QQQ=99.5)
    assert any("Trump kündigt Zölle an: 50 % auf Kupfer" in t for t in texte), texte
    b = buehne()
    b.weiter(20, QQQ=100.0)
    posten(b, "Tariffs are making our Country RICH AGAIN! China is not happy about it.")
    assert b.weiter(120, QQQ=99.2) == [] or not any("Trump" in t for t in b.texte)


def test_nur_eine_firma(buehne):
    b = buehne()
    b.weiter(8, AAPL=100.0, QQQ=100.0)
    posten(b, "If that is not the case, a Tariff of at least 25% must be paid by Apple to the U.S.")
    text, = b.weiter(8, AAPL=100.0, QQQ=100.0)
    assert text.startswith("🇺🇸 Trump droht Apple mit Zöllen: 25 % – eher schlecht 📉\n") and "Kurs 100,00 $" in text and "Trifft" not in text


def test_offene_signale_stehen_dabei(buehne):
    b = buehne()
    b.weiter(8, QQQ=100.0, NVDA=100.0, META=100.0)
    for symbol, richtung in (("NVDA", "LONG"), ("META", "SHORT")):
        rauf = 1 if richtung == "LONG" else -1
        b.engine.depot.trades.append(PapierTrade(symbol, symbol, AKTIEN[symbol], richtung, "US", "$", 100.0, b.zeit.isoformat(), 30, 100 - 4 * rauf, 100 - 3 * rauf, 100 - 3 * rauf, 100 + 5 * rauf, 50, 0))
    posten(b, CHINA)
    text = next(t for t in b.weiter(8, QQQ=100.0) if t.startswith("🇺🇸"))
    assert text.split("\n")[-1] == "⚠️ Gegen deine offenen Signale: Nvidia Long"


def test_eigene_art_mit_eigenem_schalter(buehne, monkeypatch):
    b = buehne()
    gesendet = []
    monkeypatch.setattr(b.engine, "senden", lambda text, art="info", **k: gesendet.append((art, text, k)))
    b.weiter(8, QQQ=100.0)
    posten(b, CHINA)
    b.meldung("Apple upgraded to buy at Goldman Sachs")
    b.weiter(30, QQQ=100.0, AAPL=101.0)
    arten = {text.split(" ")[1]: art for art, text, _ in gesendet}
    assert arten["Trump"] == "trump" and arten["Apple:"] == "news", arten
    assert next(k for art, _, k in gesendet if art == "trump")["dringend"]


def test_nach_neustart_nicht_noch_einmal(buehne):
    b = buehne()
    b.weiter(8, QQQ=100.0)
    posten(b, CHINA, nr=(nr := nummer(b.zeit)))
    posten(b, "The easiest way to save money is to terminate Elon’s Governmental Subsidies and Contracts.")
    assert len(b.weiter(8, QQQ=100.0)) == 2
    b.engine.speichern()
    neu = live_engine.LiveEngine(b.cfg, senden=lambda t: None, log=lambda t: None)
    assert len(neu.zustand["trump"]) == 2 and neu._schlagzeile("TSLA", b.zeit) == "Trump greift Tesla an", "deutsche Überschrift gilt nicht als Werbung"
    assert nr


@pytest.mark.parametrize("titel", sorted({t for *_, t in BEISPIELE}))
def test_ueberschriften_gelten_nicht_als_werbung(titel):
    assert not eilnews.ist_muell(titel)


def test_uebersicht_und_vorschau_nennen_ihn(tmp_path, monkeypatch):
    """Nachts und am Wochenende läuft das System nicht. Dann steht er morgens in der Übersicht und sonntags in der Vorschau."""
    zeit = datetime.now(timezone.utc) - timedelta(hours=3)
    liste = trump.einordnen_alle([trump._beitrag(CHINA, nummer(zeit), zeit, "", True), trump._beitrag("Happy Birthday to a GREAT American!", "", zeit, "https://example.com", True)])
    lage = aktuelle_lage([Quelle("Trump", 60, lambda: liste)], lade_config()["watchlist"], 12)
    assert [(s, m.titel, e.klasse, e.wirkung) for s, m, e in lage] == [("_MARKT", "Trump kündigt Zölle an: 100 % auf China, ab 1. November", "Zölle", 3)]
    assert [aktie for aktie, _ in einordnungen(liste[0], lade_config()["watchlist"])] == [None]
    assert vorschau.Beitrag is trump.Beitrag


def test_ein_handy_ohne_trump_alarm(aufbau):
    meins, freund, alt = Handy(), Handy("https://web.push.apple.com/QFreund"), Handy("https://web.push.apple.com/QAlt")
    kennt = ["signal", "news", "trump", "wache"]
    anmelden(aufbau, meins, aus=["trump"], kennt=kennt)
    anmelden(aufbau, freund, "n2", aus=["news"], kennt=kennt)
    anmelden(aufbau, alt, "n3", aus=["news"])
    aufbau.netz.pushes.clear()
    aufbau.k.senden(Nachricht("🇺🇸 Trump droht mit Zöllen: 50 % auf die EU – eher schlecht 📉", "trump"))
    test_app_kanal.wait(aufbau.k._pool.offen)
    assert [url for url, *_ in aufbau.netz.pushes] == [freund.abo["endpoint"]], "die ältere App kennt den Schalter noch nicht: Wer keine Nachrichten will, will auch das nicht"
    assert json.loads(json.dumps(sorted(a["aus"] for a in aufbau.k.abos.values()))) == [["news"], ["news", "trump", "wache"], ["trump"]]
