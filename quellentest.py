#!/usr/bin/env python3
"""Prüft, welche kostenlosen Kurs- und Nachrichtenquellen erreichbar sind und wie schnell sie sind.

    python quellentest.py                # ein Durchgang, etwa 2 Minuten
    python quellentest.py --minuten 10   # zusätzlich messen, wie spät neue Meldungen auftauchen
    python quellentest.py --probelauf    # der ganze Dauerlauf für ein paar Minuten, Meldungen an ein zufälliges Thema

Auf GitHub: Actions → Börsen-Signale → Run workflow → Aufgabe „quellentest“.
An dich verschickt das nichts, und es gibt keine Geheimnisse aus, nur Statuscodes, Anzahlen und Zeiten.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import os
import re
import statistics
import subprocess
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests

from signal_system import konsole_utf8
from signal_system.config import PROJEKT, lade_config
from signal_system.data import USER_AGENT

BERLIN = ZoneInfo("Europe/Berlin")
ATOM = "{http://www.w3.org/2005/Atom}"
STROM_URL = "wss://streamer.finance.yahoo.com/?version=2"
FUTURES = ["NQ=F", "ES=F", "BTC-USD"]

# Kandidaten, die (noch) nicht in config.yaml stehen
KANDIDATEN = {
    "SeekingAlpha Eil": "https://seekingalpha.com/market_currents.xml",
    "SeekingAlpha NVDA": "https://seekingalpha.com/api/sa/combined/NVDA.xml",
    "MarketWatch Eil": "https://feeds.content.dowjones.io/public/rss/mw_bulletins",
    "CNBC Märkte": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258",
    "CNBC Tech": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=19854910",
    "CNBC Zahlen": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=15839135",
    "Investing Firmen": "https://www.investing.com/rss/news_1062.rss",
    "Investing Analysten": "https://www.investing.com/rss/news_1061.rss",
    "Investing Wirtschaft": "https://www.investing.com/rss/news_14.rss",
    "Investing Daten": "https://www.investing.com/rss/news_95.rss",
    "Benzinga": "https://www.benzinga.com/feed",
    "PR Newswire": "https://www.prnewswire.com/rss/news-releases-list.rss",
    "US-Notenbank": "https://www.federalreserve.gov/feeds/press_all.xml",
    "investingLive": "https://investinglive.com/feed/news",
    "Google NVDA 1h": "https://news.google.com/rss/search?q=%22Nvidia%22+stock+when:1h&hl=en-US&gl=US&ceid=US:en",
    "Google Reuters": "https://news.google.com/rss/search?q=site:reuters.com+(Nvidia+OR+Apple+OR+Meta+OR+Tesla+OR+"
                      "Microsoft)+when:1d&hl=en-US&gl=US&ceid=US:en",
    "FinanzNachrichten": "https://www.finanznachrichten.de/rss-aktien-nachrichten",
    "Trump (Truth Social)": "https://trumpstruth.org/feed",
}
# Für --roh: von diesen Quellen eine Meldung im Original zeigen (welche Felder gibt es?)
ROH = ["SeekingAlpha Eil", "US-Notenbank", "MarketWatch Eil", "CNBC Tech", "Investing Firmen", "Benzinga", "PR Newswire",
       "Trump (Truth Social)"]
FINANCIALJUICE = "https://www.financialjuice.com/feed.ashx?xy=rss"
FED_GELDPOLITIK = "https://www.federalreserve.gov/feeds/press_monetary.xml"
TELEGRAM = ["WalterBloomberg", "FirstSquawk", "financialjuice", "marketfeed", "DeItaone", "unusual_whales"]


def _zeit(text: str | None) -> datetime | None:
    if not text:
        return None
    for lesen in (parsedate_to_datetime, lambda t: datetime.fromisoformat(t.replace("Z", "+00:00"))):
        try:
            d = lesen(text)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
    return None


def feed_lesen(name: str, url: str) -> dict:
    """Ein RSS-/Atom-Feed: Status, Dauer, [(Titel, Zeit)], ob Bilder dabei sind."""
    start = time.time()
    erg = {"name": name, "status": "", "dauer": 0.0, "meldungen": [], "bild": False}
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, text/xml, */*"},
                         timeout=10)
        erg["status"] = str(r.status_code)
        root = ET.fromstring(r.content)
        for it in root.findall(".//item") or root.findall(f".//{ATOM}entry"):
            titel = (it.findtext("title") or it.findtext(f"{ATOM}title") or "").strip()
            zeit = _zeit(it.findtext("pubDate") or it.findtext(f"{ATOM}updated") or it.findtext(f"{ATOM}published"))
            if titel:
                erg["meldungen"].append((titel, zeit))
            erg["bild"] |= any("thumbnail" in k.tag or k.tag == "enclosure" or k.tag.endswith("}content") for k in it)
    except requests.RequestException as e:
        erg["status"] = type(e).__name__
    except ET.ParseError:
        erg["status"] += " kein Feed"
    erg["dauer"] = time.time() - start
    return erg


def telegram_lesen(kanal: str) -> dict:
    """Öffentliche Vorschau eines Telegram-Kanals (ohne Konto)."""
    start = time.time()
    erg = {"name": f"Telegram {kanal}", "status": "", "dauer": 0.0, "meldungen": [], "bild": False}
    try:
        r = requests.get(f"https://t.me/s/{kanal}", headers={"User-Agent": USER_AGENT}, timeout=10)
        erg["status"] = str(r.status_code)
        for teil in r.text.split('<div class="tgme_widget_message_wrap')[1:]:
            text = re.search(r'<div class="tgme_widget_message_text[^>]*>(.*?)</div>', teil, flags=re.S)
            zeit = re.search(r'<time datetime="([^"]+)"', teil)
            if text and zeit:
                erg["meldungen"].append((re.sub(r"<[^>]+>", " ", text.group(1)).strip()[:200], _zeit(zeit.group(1))))
    except requests.RequestException as e:
        erg["status"] = type(e).__name__
    erg["dauer"] = time.time() - start
    return erg


def alle_nachrichtenquellen(cfg: dict) -> list[dict]:
    symbole = ",".join(a["symbol"] for a in cfg["watchlist"])
    feeds = {f["name"]: f["url"] for f in cfg["news"]["allgemeine_feeds"]}
    feeds |= {n: u.replace("{symbole}", symbole) for n, u in KANDIDATEN.items()}
    with ThreadPoolExecutor(max_workers=16) as pool:
        auftraege = [pool.submit(feed_lesen, n, u) for n, u in feeds.items()]
        auftraege += [pool.submit(telegram_lesen, k) for k in TELEGRAM]
        return [a.result() for a in auftraege]


def teste_nachrichten(cfg: dict, minuten: float) -> None:
    print("\n== Nachrichten")
    gesehen: set[tuple[str, str]] = set()
    verzug: dict[str, list[tuple[float, str]]] = {}
    antworten: dict[str, dict[str, int]] = {}
    ende, erste = time.time() + minuten * 60, True
    while True:
        jetzt = datetime.now(timezone.utc)
        for q in alle_nachrichtenquellen(cfg):
            zaehler = antworten.setdefault(q["name"], {})
            zaehler[str(q["status"])] = zaehler.get(str(q["status"]), 0) + 1
            if erste:
                alter = [(jetzt - z).total_seconds() / 60 for _, z in q["meldungen"] if z]
                print(f"{q['name'][:24]:24} {q['status']:18} {q['dauer']:5.1f} s · {len(q['meldungen']):3} Meldungen · "
                      + (f"neueste vor {min(alter):6.0f} Min" if alter else "ohne Zeitangabe    ")
                      + (" · mit Bild" if q["bild"] else ""))
            for titel, zeit in q["meldungen"]:
                if (q["name"], titel) in gesehen:
                    continue
                gesehen.add((q["name"], titel))
                if not erste and zeit:
                    verzug.setdefault(q["name"], []).append(((jetzt - zeit).total_seconds() / 60, titel))
        erste = False
        if time.time() >= ende:
            break
        time.sleep(30)
    if minuten <= 0:
        return
    print(f"\n== Neue Meldungen in {minuten:g} Minuten: Verzug zwischen Zeitstempel und erstem Auftauchen")
    for name, werte in sorted(verzug.items(), key=lambda x: statistics.median(v for v, _ in x[1])):
        print(f"{name[:24]:24} {len(werte):3} neu · Verzug im Mittel {statistics.median(v for v, _ in werte):6.1f} Min · "
              + " | ".join(f"{v:.0f}: {t[:70]}" for v, t in werte[:3]))
    print("\n== Antworten je Quelle (alle 30 bis 40 Sekunden gefragt)")
    for name, zaehler in antworten.items():
        if set(zaehler) != {"200"}:
            print(f"{name[:24]:24} " + ", ".join(f"{n}× {status}" for status, n in zaehler.items()))


def teste_amtlich() -> None:
    """Zahlen direkt vom Amt: Kommt der Zugang durch, und liest das System die letzten echten Veröffentlichungen richtig?"""
    from signal_system import amtlich, marktnews
    print("\n== Direkt vom Amt: die letzten echten Veröffentlichungen")

    def lies(name: str, holen, zeigen=lambda titel: titel) -> None:
        start = time.monotonic()
        try:
            meldungen = holen()
            print(f"{name}: {time.monotonic() - start:.1f} s · " + ("; ".join(zeigen(m.titel) for m in meldungen) or "NICHTS GELESEN"))
        except requests.RequestException as e:
            print(f"{name}: {type(e).__name__} {str(e)[:160]}")

    def eintraege(url: str) -> list[tuple]:
        try:
            return amtlich.veroeffentlichungen(requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=10).content)
        except requests.RequestException as e:
            print(f"{url}: {type(e).__name__}")
            return []

    def status(adresse: str, zusatz: str = "") -> str:
        """Antwort und Alter: Eine Seite aus dem Zwischenspeicher käme im wichtigsten Moment zu spät."""
        try:
            r = requests.get(adresse + zusatz, headers={"User-Agent": USER_AGENT}, timeout=10)
        except requests.RequestException as e:
            return type(e).__name__
        return f"{r.status_code} " + str({k.lower(): v[:70] for k, v in r.headers.items() if re.search(r"cache-(?:control|status)|x-cache$|^age$|expires|last-modified", k, re.IGNORECASE)})

    feed = eintraege(amtlich.BEA)
    print(f"  BEA-Feed, {len(feed)} Einträge: " + " | ".join(f"{e[0]} {e[1][:90]}" for e in feed[:14]))
    for tag in sorted({e[0] for e in feed if e[1].lower().startswith("personal income and outlays")}, reverse=True)[:4]:
        lies(f"BEA, Inflation (PCE) {tag}", lambda: amtlich.pce(tag))
    for tag in sorted({e[0] for e in feed if re.match(r"(?:gdp|gross domestic product)\b.*estimate", e[1], re.IGNORECASE)}, reverse=True)[:2]:
        lies(f"BEA, BIP {tag}", lambda: amtlich.bip(tag))
        mit_feed, amtlich._bea_feed = amtlich._bea_feed, lambda tag: []  # im Feed fehlt manche Veröffentlichung: Klappt es auch ohne?
        lies(f"BEA, BIP {tag} nur mit der Übersicht", lambda: amtlich.bip(tag))
        amtlich._bea_feed = mit_feed
    census = eintraege(amtlich.CENSUS)
    for tag in sorted({e[0] for e in census if e[0]}, reverse=True):
        if werte := "; ".join(m.titel for m in amtlich.census_zahlen(tag)):
            print(f"Census {tag}: {werte}")
    print("  " + "\n  ".join(f"{e[0]} {e[1]}: {e[2][:300]}" for e in census if "advance monthly" in e[1].lower()))
    heute = datetime.now(timezone.utc).date()
    for thema in ("inflation", "jobs", "erzeugerpreise"):
        lies(f"Arbeitsministerium, {thema}", lambda: amtlich.bls_zahlen(thema, heute))
    tage = [m[1] for e in eintraege(FED_GELDPOLITIK) if "FOMC statement" in e[1] and (m := re.search(r"monetary(\d{8})a\.htm", e[3]))]
    for tag in tage[:3]:
        lies(f"Fed {tag}", lambda: amtlich.fed_entscheid(datetime.strptime(tag, "%Y%m%d").date()), marktnews.zinsentscheid)
    print("Zwischenspeicher: Wie alt kann die Antwort sein? (auch für Seiten, die es noch nicht gibt)")
    morgen = datetime.now(timezone.utc) + timedelta(days=1)
    vormonat = morgen.replace(day=1) - timedelta(days=1)
    for name, adresse in (("BEA-Feed", amtlich.BEA), ("BEA, Übersicht zum BIP", amtlich.BEA_BIP), ("BEA, nächste Inflation", amtlich.BEA_PCE.format(tag=morgen, monat=vormonat).lower()),
                          ("Census-Feed", amtlich.CENSUS), ("Fed, letzter Entscheid", tage and amtlich.FED.format(tag=datetime.strptime(tage[0], "%Y%m%d"))),
                          ("Fed, noch keine Seite", amtlich.FED.format(tag=morgen))):
        if adresse:
            print(f"  {name}: {status(adresse)} · mit Zusatz: {status(adresse, f'?z={time.time_ns()}')}")


def teste_abstand(adresse: str, abstaende: tuple[int, ...] = (45, 60, 60, 75, 75, 90, 90)) -> str:
    """Eine Quelle, die oft mit HTTP 429 ablehnt: Wie viel Abstand braucht sie, damit sie antwortet?"""
    zeilen = []
    for pause in (0, *abstaende):
        time.sleep(pause)
        try:
            r = requests.get(adresse, headers={"User-Agent": USER_AGENT}, timeout=10)
            koepfe = {k.lower(): v[:60] for k, v in r.headers.items() if re.search(r"retry|rate|age|cache|modified|etag|expires|^server$", k, re.IGNORECASE)}
            neueste = re.search(r"<pubDate>([^<]+)", r.text)
            zeilen.append(f"  {pause:3} s später: {r.status_code}, {len(r.content)} Bytes, erste Meldung {neueste[1] if neueste else '–'} {koepfe}")
        except requests.RequestException as e:
            zeilen.append(f"  {pause:3} s später: {type(e).__name__}")
    return "\n".join(zeilen)


def teste_eilig(cfg: dict, minuten: float = 4) -> None:
    """So dicht gefragt wie bei wichtigen US-Zahlen: Machen die Quellen das mit, und nach wie vielen Sekunden ist eine Meldung da?"""
    from signal_system.eilnews import NewsTicker, quellen_aus_config
    quellen = [q for q in quellen_aus_config(cfg) if q.eilig]
    print(f"\n== Eilig: {minuten:g} Minuten lang alle 8 bis 15 Sekunden")
    ticker = NewsTicker(quellen, log=lambda t: print("  " + t))
    ticker.termin(5)
    ticker.starten()
    time.sleep(10)
    ticker.neue()  # was schon vorher da war, zählt nicht
    ende = time.monotonic() + minuten * 60
    while time.monotonic() < ende:
        time.sleep(1)
        for m in ticker.neue():
            print(f"  {(datetime.now(timezone.utc) - m.zeit).total_seconds():4.0f} s danach: {m.quelle}: {m.titel[:120]}")
    ticker.beenden()
    for q in quellen:
        print(f"  {q.name}: {q.gut} gut" + "".join(f", {n}× {grund}" for grund, n in q.ausfaelle.items()))


def teste_kurse(symbole: list[str]) -> None:
    print("\n== Kurse abfragen")
    for host in ("query1", "query2"):
        codes: dict[str, int] = {}
        for s in symbole[:4]:
            try:
                r = requests.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{s}",
                                 params={"range": "1d", "interval": "1m"}, headers={"User-Agent": USER_AGENT}, timeout=10)
                codes[str(r.status_code)] = codes.get(str(r.status_code), 0) + 1
            except requests.RequestException as e:
                codes[type(e).__name__] = codes.get(type(e).__name__, 0) + 1
        print(f"Yahoo direkt ({host}): {codes}")
    try:
        import yfinance as yf
    except ImportError:
        print("yfinance ist nicht installiert.")
        return
    for intervall, zeitraum in (("1m", "1d"), ("5m", "5d")):
        start = time.time()
        try:
            d = yf.download(symbole, period=zeitraum, interval=intervall, group_by="ticker", threads=8, progress=False,
                            auto_adjust=False, prepost=True)
            da = [s for s in symbole if s in d.columns.get_level_values(0) and d[s]["Close"].notna().any()]
            print(f"yfinance {intervall}: {len(da)} von {len(symbole)} Werten in {time.time() - start:.1f} s, "
                  f"letzte Kerze {d.index[-1]:%d.%m. %H:%M %Z}")
        except Exception as e:  # yfinance wirft sehr unterschiedliche Fehler
            print(f"yfinance {intervall}: {type(e).__name__}: {str(e)[:150]}")
    try:
        start = time.time()
        news = yf.Ticker(symbole[0]).get_news(count=10)
        inhalt = [n.get("content", n) for n in news]
        print(f"yfinance Nachrichten {symbole[0]}: {len(news)} in {time.time() - start:.1f} s, neueste "
              f"{max((str(c.get('pubDate')) for c in inhalt), default='–')}, mit Bild {sum(bool(c.get('thumbnail')) for c in inhalt)}")
    except Exception as e:
        print(f"yfinance Nachrichten: {type(e).__name__}: {str(e)[:150]}")


def teste_strom(symbole: list[str], sekunden: float) -> None:
    """Live-Strom von Yahoo: jede Kursänderung sofort statt Abfrage alle paar Minuten."""
    print(f"\n== Live-Strom ({sekunden:g} s)")
    try:
        from websockets.sync.client import connect
        from yfinance.pricing_pb2 import PricingData
    except ImportError as e:
        print(f"nicht möglich: {e}")
        return
    anzahl: dict[str, int] = {}
    erste: dict[str, str] = {}
    verzug: list[float] = []
    start = time.time()
    try:
        with connect(STROM_URL, open_timeout=15) as ws:
            ws.send(json.dumps({"subscribe": symbole}))
            while time.time() - start < sekunden:
                try:
                    nachricht = json.loads(ws.recv(timeout=5))
                except TimeoutError:
                    continue
                p = PricingData()
                p.ParseFromString(base64.b64decode(nachricht.get("message", "")))
                anzahl[p.id] = anzahl.get(p.id, 0) + 1
                erste.setdefault(p.id, f"{p.price:.2f} (Phase {p.market_hours}, Volumen {p.day_volume})")
                verzug.append(time.time() - p.time / 1000)
    except Exception as e:
        print(f"Fehler: {type(e).__name__}: {str(e)[:200]}")
    print("Meldungen je Wert:", dict(sorted(anzahl.items(), key=lambda x: -x[1])) or "keine")
    for s, t in list(erste.items())[:8]:
        print(f"  {s}: {t}")
    if verzug:
        verzug.sort()
        print(f"Verzug: Mitte {statistics.median(verzug):.1f} s, 90 % unter {verzug[int(len(verzug) * 0.9)]:.1f} s")


def marktwerte_im_strom(sekunden: float = 50) -> str:
    """Welche Marktwerte liefert der Live-Strom wirklich, mit welchem Verzug, und wie alt sind ihre letzten Kerzen?"""
    from websockets.sync.client import connect
    from yfinance.pricing_pb2 import PricingData
    from signal_system.kurse import lade_alle
    symbole = ["QQQ", "SPY", "NQ=F", "ES=F", "^NDX", "^IXIC", "^GSPC", "^VIX", "SMH", "NVDA"]
    zeilen, verzug, letzte = [f"Marktwerte im Live-Strom ({sekunden:g} s):"], {s: [] for s in symbole}, {}
    try:
        kerzen = {s: (datetime.now(timezone.utc) - d.index[-1]).total_seconds() / 60 for s, d in lade_alle(symbole, "1m", "1d").items()}
        start = time.time()
        with connect(STROM_URL, open_timeout=15) as ws:
            ws.send(json.dumps({"subscribe": symbole}))
            while time.time() - start < sekunden:
                try:
                    roh = json.loads(ws.recv(timeout=5))
                except TimeoutError:
                    continue
                p = PricingData()
                p.ParseFromString(base64.b64decode(roh.get("message", "")))
                if p.id in verzug:
                    verzug[p.id].append(time.time() - p.time / 1000)
                    letzte[p.id] = f"{p.price:.2f} (Phase {p.market_hours})"
    except Exception as e:  # nur eine Messung
        return f"Marktwerte im Live-Strom: {type(e).__name__}: {str(e)[:200]}"
    for s in symbole:
        v = sorted(verzug[s])
        zeilen.append(f"  {s:6} {len(v):4} Kurse" + (f" · Verzug Mitte {statistics.median(v):.1f} s, höchstens {v[-1]:.0f} s · {letzte[s]}" if v else "")
                      + (f" · letzte 1-Minuten-Kerze {kerzen[s]:.0f} Min alt" if s in kerzen else " · keine Kerzen"))
    return "\n".join(zeilen)


def teste_last(symbole: list[str], abstand: float = 5, mal: int = 8) -> None:
    """Verträgt Yahoo eine Abfrage aller Werte alle paar Sekunden?"""
    print(f"\n== Alle Werte {mal}x im Abstand von {abstand:g} s")
    try:
        import yfinance as yf
    except ImportError:
        return
    for _ in range(mal):
        start = time.time()
        try:
            d = yf.download(symbole, period="1d", interval="1m", group_by="ticker", threads=8, progress=False,
                            auto_adjust=False, prepost=True)
            da = sum(d[s]["Close"].notna().any() for s in symbole if s in d.columns.get_level_values(0))
            print(f"{datetime.now(timezone.utc):%H:%M:%S} {da}/{len(symbole)} in {time.time() - start:.1f} s, letzte {d.index[-1]:%H:%M}")
        except Exception as e:
            print(f"{type(e).__name__}: {str(e)[:120]}")
        time.sleep(max(0.0, abstand - (time.time() - start)))


def zeige_roh(symbole: list[str]) -> None:
    """Je eine Meldung im Original: welche Felder (Bild, Aktienkürzel, Kategorie) liefert die Quelle?"""
    print("\n== Meldungen im Original")
    for name in ROH:
        try:
            r = requests.get(KANDIDATEN[name], headers={"User-Agent": USER_AGENT}, timeout=10)
            teile = re.findall(r"<item[ >].*?</item>", r.text, flags=re.S)
            print(f"--- {name}\n" + re.sub(r"\s+", " ", teile[0] if teile else r.text[:500])[:1300])
        except requests.RequestException as e:
            print(f"--- {name}: {type(e).__name__}")
    try:
        r = requests.get("https://t.me/s/marketfeed", headers={"User-Agent": USER_AGENT}, timeout=10)
        print("--- Telegram marketfeed\n" + re.sub(r"\s+", " ", r.text.split('<div class="tgme_widget_message_wrap')[-1])[:2200])
    except requests.RequestException as e:
        print(f"--- Telegram: {type(e).__name__}")
    try:
        import yfinance as yf
        start = time.time()
        for s in symbole[:16]:
            n = yf.Ticker(s).get_news(count=8)
            inhalt = [x.get("content", x) for x in n]
            print(f"{s}: {len(n)} · neueste {max((str(c.get('pubDate')) for c in inhalt), default='–')} · "
                  + " | ".join(f"{(c.get('provider') or {}).get('displayName')}: {str(c.get('title'))[:60]}" for c in inhalt[:3]))
        print(f"yfinance Nachrichten für {len(symbole[:16])} Werte in {time.time() - start:.1f} s")
        print(json.dumps(n[0], ensure_ascii=False)[:1800])
    except Exception as e:
        print(f"--- yfinance Nachrichten: {type(e).__name__}: {str(e)[:150]}")


def teste_versand() -> None:
    """Sind die Wege zum Handy erreichbar? Schickt nichts ab (bei Apple bewusst eine ungültige Adresse)."""
    print("\n== Versandwege und Einbettungen")
    for name, url in (("ntfy", "https://ntfy.sh/v1/health"),
                      ("ntfy lesen", "https://ntfy.sh/quellentest-ohne-inhalt/json?poll=1"),
                      ("TradingView Chart", "https://s.tradingview.com/widgetembed/?symbol=NASDAQ%3ANVDA&interval=5"),
                      ("TradingView Widget", "https://www.tradingview-widget.com/embed-widget/advanced-chart/?locale=de_DE")):
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT, "Origin": "https://example.com"}, timeout=15)
            wichtig = {k: v[:120] for k, v in r.headers.items()
                       if k.lower() in ("access-control-allow-origin", "x-frame-options", "content-security-policy")}
            print(f"{name}: {r.status_code} {wichtig}")
        except requests.RequestException as e:
            print(f"{name}: {type(e).__name__}")
    for host, pfad in (("web.push.apple.com", "/ungueltig"), ("fcm.googleapis.com", "/fcm/send/ungueltig")):
        try:
            r = requests.post(f"https://{host}{pfad}", data=b"", headers={"TTL": "60"}, timeout=15)
            print(f"Push {host}: erreichbar ({r.status_code}) {r.text[:120]!r}")
        except requests.RequestException as e:
            print(f"Push {host}: {type(e).__name__}")


def zeige_ueberblick(cfg: dict, stunden: float = 17) -> None:
    """So sähe der Überblick zur Aktie des Tages jetzt aus (kommt sonst um 15:20 Uhr)."""
    from signal_system import eilnews
    from signal_system.config import schwerpunkt
    symbole = (schwerpunkt(cfg) or {}).get("symbole") or ["NVDA"]
    print(f"\n== Überblick zur Aktie des Tages ({', '.join(symbole)}, letzte {stunden:g} Std.)")
    for q in eilnews.rueckblick_quellen([a for a in cfg["watchlist"] if a["symbol"] in symbole], stunden):
        t = time.monotonic()
        try:
            ms = q.holen()
            print(f"  {q.name}: {len(ms)} Meldungen in {time.monotonic() - t:.1f} s, älteste {min(m.zeit for m in ms):%d.%m. %H:%M} UTC" if ms else f"  {q.name}: leer")
        except Exception as e:  # nur berichten
            print(f"  {q.name}: {type(e).__name__}: {str(e)[:80]}")
    t = time.monotonic()
    for sym, m, e in eilnews.fokus_lage(eilnews.quellen_aus_config(cfg), cfg["watchlist"], symbole, stunden):
        print(f"  {e.wirkung} {e.stimmung:+.1f} {sym} {e.klasse}: {m.titel} ({m.quelle}, {m.zeit:%d.%m. %H:%M} UTC)")
    print(f"  fertig nach {time.monotonic() - t:.1f} s")


def zeige_auswahl(cfg: dict, stunden: float = 60) -> None:
    """Trockenlauf der Eilmeldungen: Welche echten Schlagzeilen der letzten Tage kämen durch, welche nicht?"""
    from signal_system import eilnews
    print(f"\n== Auswahl der Eilmeldungen (letzte {stunden:g} Std.)")
    cfg["news"]["google_sekunden"] = cfg["news"].get("google_sekunden") or 300
    quellen = eilnews.quellen_aus_config(cfg)
    for q in quellen:  # für den Test mehr Meldungen je Aktie als im Alltag
        if q.name.startswith("Yahoo "):
            q.holen = lambda sym=q.name.split()[1]: eilnews.yahoo_aktiennews(sym, 50)
    quellen += eilnews.rueckblick_quellen(cfg["watchlist"], 24)  # und Google für den ganzen Tag statt nur für die letzte Stunde
    t0 = time.monotonic()
    ergebnis: dict[str, list] = {}

    def holen(q):
        t = time.monotonic()
        try:
            return q.name, q.holen(), time.monotonic() - t
        except Exception as e:  # nur berichten
            return q.name, f"{type(e).__name__}: {str(e)[:80]}", time.monotonic() - t

    with ThreadPoolExecutor(max_workers=10) as pool:
        for name, meldungen, dauer in pool.map(holen, quellen):
            if isinstance(meldungen, str):
                print(f"  {name}: FEHLER {meldungen}")
                continue
            ergebnis.setdefault(name, []).extend(meldungen)
            if not name.startswith(("Yahoo ", "Google ", "Rückblick ")) or not meldungen:
                print(f"  {name}: {len(meldungen)} Meldungen in {dauer:.1f} s")
    print(f"  alle Quellen in {time.monotonic() - t0:.1f} s")
    jetzt, gesehen, durch, weg = datetime.now(timezone.utc), set(), [], []
    for name, meldungen in ergebnis.items():
        for m in meldungen:
            if m.id in gesehen or (jetzt - m.zeit).total_seconds() > stunden * 3600:
                continue
            gesehen.add(m.id)
            treffer = [a for a in cfg["watchlist"] if eilnews.nennt(m.titel, a)]
            for a in treffer or [None]:
                e = eilnews.einordnen(m, a)
                zeile = f"{m.zeit:%d.%m. %H:%M} {m.quelle[:18]:18} {(a or {}).get('symbol', 'MARKT'):6}"
                if e and e.wirkung:
                    durch.append((m.zeit, f"{e.wirkung} {zeile} [{e.klasse} {e.stimmung:+.1f}] {m.titel[:150]}"))
                elif a is not None:
                    weg.append((m.zeit, f"{'M' if e is None else '0'} {zeile} {m.titel[:130]}"))
    print(f"\n-- kämen durch: {len(durch)} (3 = sofort, 2 = wichtig, 1 = nur mit Kursbewegung)")
    for _, z in sorted(set(durch), reverse=True)[:2500]:
        print(z)
    print(f"\n-- aussortiert: {len(weg)} (M = Werbung/Ratgeber, 0 = nichts Kursbewegendes)")
    for _, z in sorted(set(weg), reverse=True)[:2500]:
        print(z)
    print("\n-- Konjunkturzahlen im Original (= erkannt, ? nicht erkannt)")
    daten = re.compile(r"\b(?:cpi|ppi|pce|gdp|pmi|ism|claims|payrolls?|retail sales|confidence|sentiment|durable|orders|inflation|unemployment|housing|home sales)\b", re.IGNORECASE)
    blitz = [m for name, liste in ergebnis.items() if name.startswith(("Telegram ", "FinancialJuice")) for m in liste]
    for m in sorted((m for m in blitz if daten.search(m.titel) and re.search(r"\d", m.titel)), key=lambda m: m.zeit, reverse=True)[:60]:
        print(f"{'=' if eilnews.zahlenzeilen(m.titel) else '?'} {m.zeit:%d.%m. %H:%M} {m.quelle[:15]:15} {m.titel[:200]}")
    print("\n-- Neueste Zeilen aus Telegram")
    for name, liste in ergebnis.items():
        if name.startswith("Telegram "):
            for m in sorted(liste, key=lambda m: m.zeit, reverse=True)[:12]:
                print(f"{m.zeit:%d.%m. %H:%M} {name[9:]:15} {m.titel[:200]}")


def strom_aus_der_app(herkunft: str) -> None:
    """Nimmt Yahoos Kurs-Strom auch eine Verbindung an, die aus der eigenen Web-App kommt?"""
    from websockets.sync.client import connect
    try:
        with connect(STROM_URL, origin=herkunft, user_agent_header="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
                     "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1", open_timeout=10) as ws:
            ws.send(json.dumps({"subscribe": ["NQ=F", "ES=F", "BTC-USD"]}))
            erste = [str(ws.recv(timeout=20))[:160] for _ in range(3)]
            print(f"Kurs-Strom mit Herkunft der App: angenommen, z. B. {erste[0]}")
    except Exception as e:
        print(f"Kurs-Strom mit Herkunft der App: {type(e).__name__}: {str(e)[:200]}")


# Fragt dreimal genau so wie die App auf dem Handy (mit deren eigenem Programm) und nennt die Absende-Zeiten
FRAGEN_AUS_DER_APP = """
import { schluesselAusCode } from "./krypto.js";
import { Kanal } from "./kanal.js";
const [code, ...relays] = process.env.APP_PROBE.split(" ");
const kanal = new Kanal("", relays, await schluesselAusCode(code), {});
for (let i = 0; i < 3; i++) {
  const t = Date.now();
  await kanal.senden("frage/probe", { typ: "frage", id: "probe", name: "jetzt" });
  console.log(t);
  await new Promise((r) => setTimeout(r, 2500));
}
process.exit(0);
"""


def fragen_aus_der_app(app, code: str) -> list[float]:
    """Wie lange ist eine Frage vom Handy bis hierher unterwegs? Liefert die Sekunden für jede, die ankam."""
    ende = time.monotonic() + 6
    while len(app.rueckweg.verbunden) < len(app.rueckweg.relays) and time.monotonic() < ende:
        time.sleep(0.1)
    print(f"Rückweg der App: mit {len(app.rueckweg.verbunden)} von {len(app.rueckweg.relays)} Relays verbunden")
    try:
        handy = subprocess.Popen(["node", "--input-type=module", "-e", FRAGEN_AUS_DER_APP], cwd=PROJEKT / "app", text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, "APP_PROBE": " ".join([code, *app.rueckweg.relays])})
    except FileNotFoundError:
        print("Node ist nicht installiert, Fragen aus der App nicht geprüft")
        return []
    ankunft = []
    while len(ankunft) < 3 and app.weckruf.wait(20):
        ankunft.append(time.time())
        app.fragen()
    aus, fehler = handy.communicate(timeout=40)
    if handy.returncode:
        print(f"App-Programm: {fehler[-600:]}")
    return [round(da - int(ab) / 1000, 2) for ab, da in zip(aus.split(), ankunft)]


# Zwei Handys mit dem Programm der App: Das erste nimmt Tesla in den Fokus, gibt eine ISIN ein und trägt einen Kauf mit 20 € ein, das zweite nichts davon.
# Startseite und Kalender liegen beim Verbinden schon bereit, auf die Antwort zur ISIN wartet es wie die App.
ZWEI_HANDYS = """
import { schluesselAusCode } from "./krypto.js";
import { Kanal } from "./kanal.js";
const [code, isin, ko, ...relays] = process.env.APP_PROBE.split(" ");
const da = { stand: false, termine: 0, antworten: [] }, bis = async (tun, ms) => { for (const ende = Date.now() + ms; !tun() && Date.now() < ende;) await new Promise((ok) => setTimeout(ok, 50)); };
const kanal = new Kanal("", relays, await schluesselAusCode(code), { beiVerbindung() {}, beiStand() { da.stand = true; }, beiKalender(k) { da.termine = k.k.length; },
  beiDaten(liste) { for (const { fr, an, d } of liste) if (fr === "schein") da.antworten.push({ an, d }); } });
await kanal._mitlesen();
await bis(() => da.stand && da.termine, 10000);
const frage = { typ: "frage", id: "handy1", offen: true };
await kanal.senden("hallo/handy1", { typ: "hallo", id: "handy1", fokus: { dazu: ["TSLA"], weg: {} } });
await kanal.senden("hallo/handy2", { typ: "hallo", id: "handy2", fokus: { dazu: [], weg: {} } });
await kanal.senden("schein/handy1", { ...frage, name: "schein", arg: `NVDA ${isin}` });
await kanal.senden("kauf/handy1/NVDA", { ...frage, name: "kauf", arg: "NVDA LONG", d: { ko: Number(ko), g: 20 } });
await bis(() => da.antworten.length, 20000);
process.stdout.write(JSON.stringify(da), () => process.exit(0));
"""


def zwei_handys(engine, code: str) -> int:
    """Bleiben Fokus und Kauf auf dem Handy, das sie eingestellt hat, und kommt alles andere dort an? Den Rest erledigt der normale Puls.
    Rückgabe: Anzahl der Fehler."""
    app, bewegung = engine.app, engine._tagesbewegung("NVDA", datetime.now(BERLIN))
    if app is None or bewegung is None:
        print("Zwei Handys: nicht geprüft (kein Code oder kein Kurs)")
        return 1
    probe = [code, SCHEINE["HSBC"][0], f"{bewegung[0] * 0.97:.2f}", *app.rueckweg.relays]
    handy = subprocess.Popen(["node", "--input-type=module", "-e", ZWEI_HANDYS], cwd=PROJEKT / "app", text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env={**os.environ, "APP_PROBE": " ".join(probe)})
    t0, drin, fokus = time.monotonic(), {}, {}
    while time.monotonic() - t0 < 40 and not (drin.get("handy1") and {"handy1", "handy2"} <= set(fokus) and handy.poll() is not None):
        engine.puls()
        drin, fokus = engine.zustand.get("drin_app") or {}, app.fokus()
        engine.warten(0.2)
    dauer = time.monotonic() - t0
    aus, fehler = handy.communicate(timeout=40)
    if handy.returncode:
        print(f"App-Programm: {fehler[-600:]}")
    da, jetzt = json.loads(aus or "{}"), datetime.now(BERLIN)
    kauf = (drin.get("handy1") or {}).get("NVDA", {}).get("trade", {})
    dr = engine.stand_daten(jetzt).get("dr") or []
    geprueft = {"eigener Fokus nur beim ersten": (fokus.get("handy1") or {}).get("dazu") == ["TSLA"] and fokus.get("handy2", {"dazu": 1})["dazu"] == [],
                "eigener Kauf nur beim ersten": bool(kauf) and not drin.get("handy2") and [x.get("an") for x in dr] == ["handy1"],
                "Einsatz 20 € übernommen": kauf.get("einsatz") == 20, "Hebel aus dem Knock-out berechnet": 20 < kauf.get("hebel", 0) < 60,
                "Startseite lag schon bereit": bool(da.get("stand")), f"Kalender lag schon bereit, {da.get('termine', 0)} Termine": bool(da.get("termine"))}
    print(f"Zwei Handys, nach {dauer:.1f} s: " + " · ".join(f"{was} {'ok' if gut else 'NICHT OK'}" for was, gut in geprueft.items()))
    return sum(not gut for gut in geprueft.values()) + schein_antwort(da.get("antworten") or [])


def schein_antwort(antworten: list[dict]) -> int:
    """Die Antwort zur ISIN, wie sie auf dem Handy ankam: nur ob sie da ist und was sie enthält, keine Preise. Rückgabe: Anzahl der Fehler."""
    d = antworten[0].get("d") or {} if antworten else {}
    gut = bool(d.get("ko") and d.get("b") and d.get("s") == "NVDA" and d.get("r") == "LONG") and all(i.get("an") == "handy1" for i in antworten)
    print(f"Antwort zur ISIN nur an das Handy, das gefragt hat: {'ok, von ' + str(d.get('hs')) if gut else 'NICHT OK, ' + str(d.get('f') or 'keine Antwort')}")
    return int(not gut)


def grosser_chart(engine, jetzt: datetime) -> int:
    """Kerzen für den großen Chart der App: Kommen alle Längen an, wie viele und wie schnell? Rückgabe: Anzahl der Fehler."""
    from signal_system import push
    from signal_system.nachricht import Nachricht
    ende, fehler = time.monotonic() + 45, 0
    while engine.speicher._lang_tag is None and time.monotonic() < ende:
        time.sleep(0.5)
    for s in ("NVDA", "META"):
        t0 = time.monotonic()
        chart, minute = engine._chart(s, jetzt), engine._minuten_chart(s).chart
        n = Nachricht("Probe", "antwort", s, chart, rahmen=engine._rahmen(chart) if chart else [])
        teile = push.in_teile(push.einpacken([n.fuer_app()], bytes(32), "daten"), n.id)
        reihen = {c.minuten: c.kerzen.index for c in (minute, chart, *n.rahmen) if c is not None}
        fehler += len({1, 5, 15, 60, 1440} - set(reihen))
        print(f"Großer Chart {s}: " + " · ".join(f"{m} Min {len(i)} Kerzen, {i[0].astimezone(BERLIN):%d.%m. %H:%M} bis {i[-1].astimezone(BERLIN):%d.%m. %H:%M}" for m, i in reihen.items())
              + f" · Stundenkerzen beginnen zur Minute {sorted({t.minute for t in reihen.get(60, [])})} · {len(teile)} ntfy-Nachrichten · {time.monotonic() - t0:.1f} s")
    return fehler


def knoepfe_antippen(engine, server: str, thema: str) -> list[float]:
    """Drückt echte Knöpfe aus den gerade verschickten Meldungen, so wie die ntfy-App: Wie schnell kommt der Tipp hier an?
    Die Antworten schickt danach der normale Dauerlauf."""
    m, dauer, ende = engine.mitleser, [], time.monotonic() + 15
    while not m.verbunden and time.monotonic() < ende:
        time.sleep(0.05)
    engine.versand_abwarten()
    zeilen = requests.get(f"{server}/{thema}/json", params={"poll": "1", "since": "all"}, timeout=20).text.splitlines()
    mit_knopf = [d for d in map(json.loads, zeilen) if d.get("event") == "message" and any(a["action"] == "http" for a in d.get("actions") or [])]
    print(f"Mitleser verbunden: {m.verbunden} · {len(mit_knopf)} Meldungen mit Knöpfen, davon mit Bild: {sum('attachment' in d for d in mit_knopf)}")
    for d in mit_knopf:
        print(f"  {d.get('title', '')[:60]} → {[a['label'] for a in d['actions']]}")
    adresse = next(a["url"] for d in mit_knopf for a in d["actions"] if a["action"] == "http")
    for befehl in ("aktie TSLA", "aktie NVDA", "stand"):
        vorher, t0 = len(m._neu), time.monotonic()
        antwort = requests.post(adresse, data=befehl.encode(), timeout=15)
        while len(m._neu) == vorher and time.monotonic() - t0 < 10:
            time.sleep(0.01)
        print(f"  Tipp „{befehl}“: HTTP {antwort.status_code}, hier nach {time.monotonic() - t0:.2f} s" + ("" if len(m._neu) > vorher else " NICHT ANGEKOMMEN"))
        if len(m._neu) > vorher:
            dauer.append(round(time.monotonic() - t0, 2))
    return dauer


# Öffentliche Beispiele, von jedem Herausgeber ein paar: laufende, beendete und eine Aktie (die ist kein Schein)
SCHEINE = {"HSBC": ["DE000HS4ZUK6", "DE000HM82L21", "DE000HM71248", "DE000HT5H997"], "Société Générale": ["DE000SX751E2", "DE000FD21W25", "DE000SX4EP85"],
           "UBS": ["DE000UH6F2W6", "DE000WA9FEW7", "DE000WA68ST8"], "Vontobel": ["DE000VM4S9K1", "DE000VC7WJE2", "DE000VK59VE4"], "Aktie": ["US67066G1040"]}


TRUMP_KANDIDATEN = [{"name": "Kandidat", "trump": "bluesky:donaldtrumpposts.bsky.social", "sekunden": 20}]  # noch nicht im System: Wären sie schneller?
TRUMP_TELEGRAM = ["TrumpTruthSocial_Alert"]


def _telegram(kanal: str) -> tuple[requests.Response, list[tuple[str, datetime | None, str]]]:
    """Öffentliche Vorschau eines Kanals: (Nummer der Nachricht, wann sie dort stand, ihr HTML)"""
    r = requests.get(f"https://t.me/s/{kanal}", headers={"User-Agent": USER_AGENT}, timeout=10)
    return r, [((re.search(r'data-post="([\w/]+)"', t) or ["", "?"])[1], _zeit((re.search(r'<time datetime="([^"]+)"', t) or ["", ""])[1]), t)
               for t in r.text.split('<div class="tgme_widget_message_wrap')[1:]]


def teste_trump_telegram(kanal: str, archiv: dict) -> None:
    """Wie schnell ist ein öffentlicher Telegram-Kanal mit seinen Beiträgen, und wie sehen sie dort aus?"""
    from signal_system import trump
    try:
        r, nachrichten = _telegram(kanal)
    except requests.RequestException as e:
        print(f"Telegram {kanal}: {type(e).__name__}")
        return
    nur = lambda t: re.sub(r"[^a-z0-9]+", "", re.sub(r"<[^>]+>", " ", html.unescape(t)).lower())
    verzug, nummern = [], 0
    for _, da, teil in nachrichten:
        nummer, inhalt = trump._NUMMER.search(teil), nur(teil)
        nummern += bool(nummer)
        zeit = trump.zeit_aus_nummer(nummer[1]) if nummer else next((b.zeit for b in archiv.values() if len(a := nur(b.text)[:45]) == 45 and a in inhalt), None)
        if da and zeit and 0 <= (da - zeit).total_seconds() < 7200:
            verzug.append((da - zeit).total_seconds())
    print(f"Telegram {kanal}: HTTP {r.status_code}, {len(nachrichten)} Nachrichten, {nummern} mit Nummer, von {nachrichten[0][1] if nachrichten else '-'} bis {nachrichten[-1][1] if nachrichten else '-'}")
    if verzug:
        print(f"    später als auf Truth Social: in der Mitte {statistics.median(verzug):.0f} s ({len(verzug)} Beiträge: {', '.join(f'{v:.0f}' for v in verzug)})")
    for post, da, teil in nachrichten[-9:]:
        text = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', teil, flags=re.S)
        print(f"    {post} {da} " + re.sub(r"\s+", " ", text[1] if text else "(kein Text) " + ", ".join(sorted(set(re.findall(r"tgme_widget_message_(\w+)", teil))))[:200])[:900])


def teste_trump(cfg: dict, minuten: float = 0) -> None:
    """Trump-Alarm: Antworten die Spiegel, wie viel später als auf Truth Social steht ein Beitrag dort, und was davon käme als Meldung?"""
    from signal_system import trump
    print("\n== Trump-Alarm")
    quellen, beitraege, archiv = [q for q in cfg["news"]["schnelle_quellen"] if q.get("trump")], {}, {}
    for q in sorted(quellen + TRUMP_KANDIDATEN, key=lambda q: ":" in str(q["trump"])):  # das Archiv zuerst: Es kennt den genauen Zeitpunkt
        name, konto, r = q["name"], str(q["trump"]).partition(":")[2], None
        for warten in (65, 0):
            try:
                if konto:
                    r = requests.get(trump.BLUESKY, params={"actor": konto, "limit": "100", "filter": "posts_and_author_threads"}, headers={"User-Agent": USER_AGENT}, timeout=10)
                    alle = trump.lies_bluesky(r.json())
                else:
                    r = requests.get(q["url"], headers={"User-Agent": USER_AGENT}, timeout=10)
                    alle = trump.lies_feed(r.content)
                break
            except (requests.RequestException, ValueError, ET.ParseError) as e:
                print(f"{name:13} {type(e).__name__}, HTTP {getattr(r, 'status_code', '-')}" + (", in einer Minute noch einmal" if warten else ""))
                time.sleep(warten)
        else:
            continue
        beitraege[name] = {b.spur: b for b in alle}
        jetzt = datetime.now(timezone.utc)
        neueste = f", neuester vor {(jetzt - max(b.zeit for b in alle)).total_seconds() / 60:.0f} Min" if alle else ""
        print(f"{name:13} {r.status_code} · {len(alle)} Beiträge, davon {len(beitraege[name])} verschiedene{neueste} · mit Nummer {sum(b.nummer.isdigit() for b in alle)} · "
              f"ganz {sum(b.ganz for b in alle)} · Cache {r.headers.get('Cache-Control', '-')}")
        if not konto:
            archiv = beitraege[name]
            print(f"{'':13} {len(r.content) // 1024} KB, {', '.join(f'{k}: {r.headers[k]}' for k in ('Content-Encoding', 'Content-Length', 'ETag', 'Last-Modified', 'Age', 'Retry-After') if k in r.headers)}")
            continue
        verzug, angabe = [], []  # wann der Spiegel ihn wirklich hatte, und wie weit seine eigene Zeitangabe danebenliegt
        for x in r.json().get("feed") or []:
            post = x.get("post") or {}
            if not (b := trump.lies_bluesky({"feed": [x]})) or not (original := b[0] if b[0].nummer.isdigit() else archiv.get(b[0].spur)):
                continue
            da, sagt = _zeit(post.get("indexedAt")), _zeit((post.get("record") or {}).get("createdAt"))
            if da and sagt and 0 <= (da - original.zeit).total_seconds() < 7200:
                verzug.append((da - original.zeit).total_seconds())
                angabe.append((sagt - original.zeit).total_seconds())
        if verzug:
            print(f"{'':13} später als auf Truth Social: in der Mitte {statistics.median(verzug):.0f} s, {min(verzug):.0f} bis {max(verzug):.0f} s ({len(verzug)} Beiträge) · "
                  f"eigene Zeitangabe {statistics.median(angabe):+.0f} s, {min(angabe):+.0f} bis {max(angabe):+.0f} s")
        for x in (r.json().get("feed") or [])[:12]:
            post = x.get("post") or {}
            f = post.get("record") or {}
            print(f"{'':13} {str(f.get('createdAt'))[5:23]} da {str(post.get('indexedAt'))[11:19]} {'Antwort' if f.get('reply') else 'Beitrag'} "
                  f"{len(f.get('text') or ''):3} Z. {(f.get('embed') or {}).get('$type', '-')[-12:]:12} {(f.get('text') or '')[:74]!r} … {(f.get('text') or '')[-22:]!r}")
        ab = min((b.zeit for b in alle), default=jetzt)
        fehlt = [b for s, b in archiv.items() if b.zeit > ab + timedelta(minutes=5) and s not in beitraege[name] and jetzt - b.zeit > timedelta(minutes=10)]
        fremd = [b for s, b in beitraege[name].items() if archiv and b.zeit > min(a.zeit for a in archiv.values()) and s not in archiv]
        print(f"{'':13} dem Archiv zufolge fehlen {len(fehlt)}, nur hier stehen {len(fremd)}")
        for wo, liste in (("fehlt", fehlt), ("nur hier", fremd)):  # Beginnt derselbe Beitrag dort anders? Dann käme er zweimal
            for b in liste[:7]:
                print(f"{'':15} {wo}: {b.zeit:%d.%m. %H:%M:%S} {b.text[:90]!r}")
        for s, b in list(beitraege[name].items()):  # Schreibt der Spiegel etwas anders? Dann liest das System vielleicht falsch
            if s in archiv and b.ganz and (hier := b.text.split()) != (dort := archiv[s].text.split()):
                i = next((i for i, (u, v) in enumerate(zip(hier, dort)) if u != v), min(len(hier), len(dort)))
                print(f"{'':15} anders: {' '.join(hier[max(0, i - 2):i + 7])[:90]!r} statt {' '.join(dort[max(0, i - 2):i + 7])[:90]!r}")
    for kanal in TRUMP_TELEGRAM:
        teste_trump_telegram(kanal, archiv)
    alle = {b.spur: b for da in beitraege.values() for b in da.values()}
    treffer = [b for b in trump.einordnen_alle(sorted(alle.values(), key=lambda b: b.zeit, reverse=True)) if b.lesart]
    print(f"Zusammen {len(alle)} Beiträge, daraus würden (3 = sofort, 2 = wenn der Kurs reagiert, 1 = Randnotiz):")
    for b in treffer:
        print(f"  {b.lesart.wirkung} {b.zeit:%d.%m. %H:%M} UTC {b.lesart.titel}\n      „{b.lesart.satz[:200]}“")
    if minuten <= 0:
        return
    # Postet er gerade etwas: Wo steht es zuerst? Jede Quelle für sich, mit Uhrzeit
    kanaele = [{"name": f"Telegram {k}", "sekunden": 20, "kanal": k} for k in TRUMP_TELEGRAM]
    fragen = [*quellen, *TRUMP_KANDIDATEN, *kanaele]
    gesehen: dict[str, set] = {q["name"]: set(beitraege.get(q["name"], alle)) for q in fragen if "kanal" not in q}
    ende, takte, fehler = time.monotonic() + minuten * 60, {q["name"]: time.monotonic() + ("kanal" not in q) * float(q["sekunden"]) for q in fragen}, {}
    while time.monotonic() < ende:
        for q in fragen:
            if time.monotonic() < takte[q["name"]]:
                continue
            takte[q["name"]] = time.monotonic() + float(q["sekunden"])
            try:
                da = {post: (zeit, re.sub(r"<[^>]+>", " ", teil.partition("message_text")[2])[:140]) for post, zeit, teil in _telegram(q["kanal"])[1]} if "kanal" in q \
                    else {b.spur: (b.zeit, b.text[:90]) for b in trump.quelle(q)()}
            except Exception as e:  # nur berichten
                fehler[f"{q['name']} {type(e).__name__}"] = fehler.get(f"{q['name']} {type(e).__name__}", 0) + 1
                continue
            jetzt = datetime.now(timezone.utc)
            for spur, (zeit, text) in da.items():
                if q["name"] in gesehen and spur not in gesehen[q["name"]]:
                    print(f"  {jetzt:%H:%M:%S} neu bei {q['name']}: {(jetzt - zeit).total_seconds() if zeit else 0:.0f} s nach der Zeitangabe, {' '.join(text.split())!r}")
            gesehen.setdefault(q["name"], set()).update(da)
        time.sleep(1)
    print(f"{minuten:g} Minuten im echten Takt gefragt, Fehler: {fehler or 'keine'}")


def kalender_hinlegen(cfg: dict, daten: dict, sekunden: float = 20) -> bool:
    """Die Termine gleich in die App legen, auch wenn gerade kein Dauerlauf da ist. Auf den Handys meldet sich dabei nichts, und was sie
    gerade fragen, bleibt für den Dauerlauf liegen."""
    from signal_system.app_kanal import AppKanal
    from signal_system.notify import app_adresse, app_relays, ntfy_server, ntfy_thema
    if not (code := ntfy_thema(cfg)):
        return False
    kanal, ende = AppKanal(code, app_adresse(cfg), ntfy_server(cfg), app_relays(cfg)), time.monotonic() + sekunden
    kanal.starten()
    while not (liegt := kanal.kalender(daten)) and time.monotonic() < ende:  # die Leitungen brauchen einen Moment
        time.sleep(0.3)
    kanal.beenden()
    return liegt


def zeige_vorschau(cfg: dict, jetzt: datetime) -> None:
    """Die Sonntags-Vorschau mit echten Daten, nur angezeigt."""
    from signal_system import vorschau
    t0 = time.monotonic()
    n, _ = vorschau.erstellen(cfg, jetzt)
    print(f"\n== Sonntags-Vorschau, wie sie jetzt aussähe ({time.monotonic() - t0:.0f} s)\n{n.text}\n")


def teste_kalender(cfg: dict) -> None:
    """Woher kommen die Termine im Kalender der App, und fehlt bei einer Aktie der Tag der nächsten Zahlen? Danach liegen sie auch gleich darin."""
    from signal_system import kalender
    from signal_system.app_kalender import kalender_daten
    jetzt, namen = datetime.now(BERLIN), {a["symbol"]: a["name"] for a in cfg["watchlist"]}
    bis = jetzt.date() + timedelta(days=cfg["termine"]["app_tage"])
    alle = kalender._yahoo_zahlen(list(namen), jetzt.date(), bis)
    nah, gedeckt = kalender._makro(jetzt.date())
    print(f"Yahoo (eine Anfrage): {len(alle)} von {len(namen)} Aktien, davon {sum(t.geschaetzt for t in alle)} nur geschätzt")
    print(f"Wirtschaftskalender: {len(nah)} wichtige Termine, er reicht {', '.join(f'{a:%d.%m.}–{z:%d.%m.}' for a, z in gedeckt) or 'gar nicht'}")
    t0 = time.monotonic()
    kal = kalender.Kalender.lade(cfg, 0, jetzt)
    daten = kalender_daten(kal, cfg, jetzt)
    print(f"Zusammen {len(daten['k'])} Zeilen bis {daten['bis']} in {time.monotonic() - t0:.0f} s, ohne Termin: "
          f"{', '.join(n for s, n in namen.items() if not any(z.get('s') == s for z in daten['k'])) or 'keine'}")
    for z in daten["k"]:
        print(f"  {z['d']} {z.get('u', ''):5} {z['a']} {z['n']}{' (voraussichtlich)' if z.get('v') else ''}{' · ' + z['z'] if z.get('z') else ''}")
    zeige_vorschau(cfg, jetzt)
    print("In der App liegen sie jetzt auch." if kalender_hinlegen(cfg, daten) else "In die App legen ging nicht (kein Code oder kein Relay erreichbar).")


def teste_scheine() -> None:
    """Findet die App zu einer ISIN alles, was sie braucht? Prüft bekannte Beispiele, nichts von euch, und zeigt keine Preise."""
    from signal_system import scheine

    def einer(isin: str) -> str:
        t0 = time.monotonic()
        try:
            s = scheine.nachschlagen(isin, datetime.now(BERLIN))
            text = (f"{s.richtung:5} {s.name[:28]:28} {s.basis_isin or '-':12} Schwelle {'vor dem' if s.ko != s.basis else 'gleich '} Basispreis · "
                    f"Verhältnis {s.verhaeltnis or 0:g} · Stand {s.stand:%d.%m.}{' (EU-Register)' if s.register else ''}")
        except scheine.Beendet:
            text = "gibt es nicht mehr"
        except scheine.NichtGefunden:
            text = "nicht gefunden"
        except Exception as e:
            text = f"Fehler: {type(e).__name__}"
        return f"  {isin} nach {time.monotonic() - t0:4.1f} s: {text}"

    with ThreadPoolExecutor(5) as pool:
        for haus, zeilen in [(h, [pool.submit(einer, i) for i in isins]) for h, isins in SCHEINE.items()]:
            print(f"\n== {haus}", *(z.result() for z in zeilen), sep="\n")


def probelauf(cfg: dict, minuten: float = 1.0) -> int:
    """Der ganze Dauerlauf mit echten Kursen und Nachrichten. Alle Meldungen gehen an ein zufälliges,
    einmaliges ntfy-Thema (nicht an dich). Danach wird nachgelesen, was wirklich angekommen ist."""
    import secrets
    import tempfile
    from live import dienste_beenden, live_dienste, vorschau
    from signal_system import push
    from signal_system import live_engine
    from signal_system.live_engine import LiveEngine
    from signal_system.notify import app_adresse, ntfy_server

    thema = "probe-" + secrets.token_urlsafe(18)
    os.environ.update(NTFY_THEMA=thema, SIGNAL_ARBEITSORDNER=tempfile.mkdtemp(prefix="probe-"))
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        os.environ.pop(name, None)
    print(f"\n=== PROBELAUF ({minuten:g} Minuten, zufälliges Thema) ===")
    engine = LiveEngine(cfg)
    t0 = time.monotonic()
    live_dienste(cfg, engine)
    print(f"Dienste gestartet nach {time.monotonic() - t0:.1f} s · Kerzen da: {engine.speicher.bereit}")
    engine.tick()
    print(f"erster Durchlauf fertig nach {time.monotonic() - t0:.1f} s")
    jetzt = datetime.now(BERLIN)
    engine.ueberblick_senden()
    engine.senden("🔔 Probe mit Kerzen-Chart: Nvidia\nUmlaute äöüß, Emojis 🟢🔴 und\nmehrere Zeilen.", art="alarm", symbol="NVDA",
                  chart=engine._chart("NVDA", jetzt, linien=engine._ausloeser_linien("NVDA", jetzt)))

    # Eine Frage „aus der App“: Wie schnell ist sie hier?
    app, dauer = engine.app, []
    if app is not None:
        dauer = fragen_aus_der_app(app, thema)
        print(f"Fragen aus der App kamen an nach (s): {dauer}")
        app.stand(engine.stand_daten(jetzt))

    ohne_kerzen = grosser_chart(engine, jetzt)
    getippt = knoepfe_antippen(engine, ntfy_server(cfg), thema)
    getrennt = zwei_handys(engine, thema)

    # Wie lange dauern die großen Texte mit echten Daten? (werden hier nur berechnet, nicht verschickt)
    auf = live_engine.us_eroeffnung_berlin(jetzt)
    for name, f in {"Marktupdate": lambda: engine.marktupdate_text(jetzt), "Vorbörse": lambda: engine._vorboerse_text(jetzt, auf),
                    "Ausblick 15 Uhr": lambda: engine._us_vorab_text(jetzt, auf), "US-Start": lambda: engine._us_start_text(auf, ik, engine._intraday("^IXIC", jetzt)) if (ik := engine._intraday("^GSPC", jetzt)) else "(erst nach dem US-Start)",
                    "Bilanz": lambda: engine.bilanz_text(jetzt), "Aktie": lambda: engine.aktie_kurz_text("NVDA", jetzt),
                    "Startseite": lambda: json.dumps(engine.stand_daten(jetzt), ensure_ascii=False)}.items():
        t1 = time.monotonic()
        try:
            text = f()
        except Exception as e:
            text = f"FEHLER {type(e).__name__}: {e}"
        print(f"\n### {name}: {time.monotonic() - t1:.1f} s, {len(text)} Zeichen\n{text[:1500]}")

    messung = ThreadPoolExecutor(1).submit(marktwerte_im_strom, max(20.0, minuten * 60 - 8))
    pulse, kurse, t0 = [], {}, time.monotonic()
    while time.monotonic() - t0 < minuten * 60:
        t1 = time.perf_counter()
        engine.puls()
        pulse.append(time.perf_counter() - t1)
        for s in [a["symbol"] for a in cfg["watchlist"]] + ["QQQ", "SPY"]:
            v = engine.speicher.verlauf(s, 10)
            kurse[s] = len(v)
        engine.warten(4)
    print(f"Live-Strom an: {engine.speicher.live} · Kurse je Wert in 10 Min: {kurse}")
    print(messung.result(timeout=60))
    print(f"{len(pulse)} Pulse, im Mittel {1000 * sum(pulse) / len(pulse):.0f} ms, längster {1000 * max(pulse):.0f} ms")
    meldungen = engine.ticker.letzte(24 * 60)
    print(f"Nachrichten im Ticker: {len(meldungen)} aus {len({m.quelle for m in meldungen})} Quellen")
    dienste_beenden(engine)
    # Die Sonntags-Vorschau geht denselben Weg wie sonntags um 18 Uhr, nur sofort
    sonntag = LiveEngine(cfg)
    code = vorschau(cfg, sonntag, uhr=lambda: datetime.now(BERLIN).replace(hour=18, minute=5), schlafen=lambda s: time.sleep(min(s, 10)))
    print(f"Sonntags-Vorschau: Rückgabe {code}, gemerkt für die Woche ab {sonntag.zustand.get('vorschau')}")
    if adresse := app_adresse(cfg):
        strom_aus_der_app("/".join(adresse.split("/")[:3]))

    # Nachlesen, was angekommen ist
    fehler = int(app is not None and len(dauer) < 3) + int(len(getippt) < 3) + ohne_kerzen + getrennt
    for name, t in [("Meldungen", thema)] + ([("App-Verlauf", app.s.thema_daten)] if app else []):
        zeilen = requests.get(f"{ntfy_server(cfg)}/{t}/json", params={"poll": "1", "since": "all"}, timeout=20).text.splitlines()
        nachrichten = [d for d in map(json.loads, zeilen) if d.get("event") == "message"]
        print(f"\n--- {name}: {len(nachrichten)} angekommen")
        for d in nachrichten:
            if name != "Meldungen":
                print(f"  {d['message'].split('.')[:3]} {len(d['message'])} Zeichen")
                continue
            bild = d.get("attachment") or {}
            print(f"  Priorität {d.get('priority', 3)} · {d.get('title', '(ohne Titel)')} · {len(d.get('message', ''))} Zeichen: {d.get('message', '')[:90]!r}")
            if bild:
                inhalt = requests.get(bild["url"], timeout=20)
                gut = inhalt.ok and inhalt.content[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1", b"\xff\xd8\xff\xdb")
                fehler += not gut
                print(f"     Bild {bild.get('name')} {bild.get('type')} {bild.get('size', 0) // 1024} KB, lesbar: {gut}")
        if app and name != "Meldungen":
            teile: dict[str, dict] = {}
            for d in nachrichten:
                kennung, nr, anzahl, rest = d["message"].split(".", 3)
                teile.setdefault(kennung, {"n": int(anzahl)})[int(nr)] = rest
            for kennung, x in teile.items():
                inhalt = push.auspacken(push.unb64("".join(x[i] for i in range(1, x["n"] + 1))), app.s.kanal, "daten")
                fehler += inhalt is None
                print(f"  {kennung}: entschlüsselt {inhalt is not None}, {[(i.get('a'), i.get('h', '')[:40]) for i in inhalt or []]}")
    print(f"\nProbelauf {'OK' if not fehler else 'mit ' + str(fehler) + ' Fehlern'}")
    return 1 if fehler else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Kurs- und Nachrichtenquellen prüfen")
    ap.add_argument("--probelauf", action="store_true", help="ganzer Dauerlauf für ein paar Minuten, Meldungen an ein zufälliges Thema")
    ap.add_argument("--minuten", type=float, default=0, help="so lange auf neue Meldungen warten und den Verzug messen")
    ap.add_argument("--strom-sekunden", type=float, default=45)
    ap.add_argument("--auswahl", action="store_true", help="nur zeigen, welche echten Schlagzeilen durchkämen")
    ap.add_argument("--roh", action="store_true", help="zusätzlich Beispiele im Original und einen Belastungstest")
    ap.add_argument("--scheine", action="store_true", help="nur prüfen, woher die Stammdaten der Knock-out-Scheine kommen")
    ap.add_argument("--kalender", action="store_true", help="nur die Termine für den Kalender in der App holen, zeigen und gleich hineinlegen")
    args = ap.parse_args()
    konsole_utf8()
    cfg = lade_config()
    symbole = [a["symbol"] for a in cfg["watchlist"]] + ["^GSPC", "^IXIC", "^VIX"] + FUTURES
    print(f"Quellentest {datetime.now(timezone.utc):%d.%m.%Y %H:%M} UTC")
    if args.scheine:
        teste_scheine()
        return 0
    if args.kalender:
        teste_kalender(cfg)
        return 0
    if args.auswahl:
        zeige_ueberblick(cfg)
        zeige_auswahl(cfg)
        if args.minuten > 0:
            abstand = ThreadPoolExecutor(1).submit(teste_abstand, FINANCIALJUICE)
            verzug = ThreadPoolExecutor(1).submit(teste_trump, cfg, args.minuten)
            teste_amtlich()
            teste_eilig(cfg)
            teste_nachrichten(cfg, args.minuten)
            print(f"\n== Abstand: So oft antwortet FinancialJuice\n{abstand.result(timeout=300)}")
            verzug.result(timeout=300)
    if args.probelauf:
        return probelauf(cfg)
    if args.auswahl:
        return 0
    teste_versand()
    teste_kurse(symbole)
    if args.roh:
        teste_last(symbole)
        zeige_roh(symbole)
    teste_strom(symbole, args.strom_sekunden)
    teste_nachrichten(cfg, args.minuten)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
