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
    for befehl in ("fokus-wahl", "aktie TSLA", "fokus TSLA", "drin TSLA LONG", "hebel TSLA 100", "stand"):
        vorher, t0 = len(m._neu), time.monotonic()
        antwort = requests.post(adresse, data=befehl.encode(), timeout=15)
        while len(m._neu) == vorher and time.monotonic() - t0 < 10:
            time.sleep(0.01)
        print(f"  Tipp „{befehl}“: HTTP {antwort.status_code}, hier nach {time.monotonic() - t0:.2f} s" + ("" if len(m._neu) > vorher else " NICHT ANGEKOMMEN"))
        if len(m._neu) > vorher:
            dauer.append(round(time.monotonic() - t0, 2))
    return dauer


REGISTER = "https://registers.esma.europa.eu/solr/esma_registers_firds/select"
# Bekannte Scheine auf Nvidia, je Herausgeber
TESTSCHEINE = {
    "HSBC": ["DE000HS4ZUK6"],
    "Société Générale": ["DE000SX4EP85", "DE000FC7B5T0"],
    "UBS": ["DE000UJ6HKP3", "DE000WA68ST8", "DE000WA84WN0", "DE000WA9FEW7"],
    "Vontobel": ["DE000VM4S9K1"],
}


def teste_scheine() -> None:
    """Woher kommen die Stammdaten eines Knock-out-Scheins? EU-Register (ESMA FIRDS) und das Informationsblatt von HSBC.
    Zeigt nur Stammdaten bekannter Scheine, keine Kurse und nichts von euch."""
    import io
    kopf = {"User-Agent": USER_AGENT}

    def register(isin: str) -> list[str]:
        zeilen = [f"\n== {isin}"]
        try:
            t0 = time.monotonic()
            r = requests.get(REGISTER, params={"wt": "json", "q": f"isin:{isin}", "rows": 60, "sort": "valid_from_date desc",
                                               "fl": "mic,gnr_full_name,gnr_short_name,valid_from_date,publication_date,status,drv_option_type,drv_underlng_isin,lei,latest_received_flag"},
                             headers=kopf, timeout=15)
            d = r.json() if "json" in r.headers.get("content-type", "") else {}
            docs = d.get("response", {}).get("docs", [])
            zeilen.append(f"  Register: HTTP {r.status_code} nach {time.monotonic() - t0:.1f} s, {d.get('response', {}).get('numFound')} Einträge {str(d.get('error', ''))[:200]}")
            je_platz: dict[str, list[dict]] = {}
            for x in docs:
                je_platz.setdefault(x.get("mic", "?"), []).append(x)
            for mic, xs in je_platz.items():
                zeilen.append(f"    {mic}: {len(xs)}x, neueste {xs[0].get('valid_from_date', '')[:10]} {xs[0].get('status')} {xs[0].get('drv_option_type')} "
                              f"{xs[0].get('drv_underlng_isin')} {xs[0].get('gnr_full_name')!r}, veröffentlicht {xs[0].get('publication_date', '')[:16]}")
        except Exception as e:
            zeilen.append(f"  Register: {type(e).__name__}: {str(e)[:200]}")
        return zeilen

    def blatt(isin: str) -> list[str]:
        try:
            t0 = time.monotonic()
            r = requests.get(f"https://kid.hsbc-zertifikate.de/DE/{isin}.pdf", headers=kopf, timeout=15)
            zeilen = [f"\n== HSBC-Informationsblatt {isin}: HTTP {r.status_code} nach {time.monotonic() - t0:.1f} s, {r.headers.get('content-type')}, {len(r.content)} Bytes"]
            if r.content[:4] == b"%PDF":
                import pypdf
                text = "\n".join(s.extract_text() for s in pypdf.PdfReader(io.BytesIO(r.content)).pages[:3])
                for m in re.finditer(r"Basispreis|Knock-?out|Bezugsverh|ISIN|Basiswert|Datum|Stand", text):
                    zeilen.append("     …" + text[max(0, m.start() - 20):m.start() + 90].replace("\n", " | "))
            return zeilen[:45]
        except Exception as e:
            return [f"  Informationsblatt: {type(e).__name__}: {str(e)[:200]}"]

    def verweise(url: str) -> list[str]:
        """Wohin verlinkt die Produktseite für das Informationsblatt?"""
        try:
            t0 = time.monotonic()
            r = requests.get(url, headers=kopf, timeout=40)
            zeilen = [f"\n== {url}: HTTP {r.status_code} nach {time.monotonic() - t0:.1f} s, {r.headers.get('content-type')}, {len(r.content)} Bytes"]
            letzte = -1000
            for m in re.finditer(r"(?i)\bkid|priip|basisinfo|informationsblatt", r.text if b"%PDF" not in r.content[:9] else ""):
                if m.start() - letzte > 220:
                    letzte = m.start()
                    zeilen.append("     …" + re.sub(r"\s+", " ", r.text[max(0, m.start() - 110):m.start() + 160]))
            return zeilen[:25]
        except Exception as e:
            return [f"\n== {url}: {type(e).__name__}: {str(e)[:200]}"]

    with ThreadPoolExecutor(4) as pool:
        auftraege = [pool.submit(register, i) for i in ("DE000HS4ZUK6", "DE000VM4S9K1")] + [pool.submit(blatt, "DE000HS4ZUK6")]
        auftraege += [pool.submit(verweise, u) for u in (
            "https://keyinvest-de.ubs.com/produkt/detail/index/isin/DE000WA9FEW7", "https://www.sg-zertifikate.de/product-details/sx4ep8",
            "https://www.sg-zertifikate.de/EmcWebApi/api/Downloads/document/mostrecent/KID/DE000SX4EP85",
            "https://markets.vontobel.com/de-de/produkte/hebel/turbo-optionsscheine-open-end/DE000VM4S9K1")]
        for a in auftraege:
            print("\n".join(a.result()))


def probelauf(cfg: dict, minuten: float = 1.0) -> int:
    """Der ganze Dauerlauf mit echten Kursen und Nachrichten. Alle Meldungen gehen an ein zufälliges,
    einmaliges ntfy-Thema (nicht an dich). Danach wird nachgelesen, was wirklich angekommen ist."""
    import secrets
    import tempfile
    from live import dienste_beenden, live_dienste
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
    if adresse := app_adresse(cfg):
        strom_aus_der_app("/".join(adresse.split("/")[:3]))

    # Nachlesen, was angekommen ist
    fehler = int(app is not None and len(dauer) < 3) + int(len(getippt) < 6) + ohne_kerzen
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
    args = ap.parse_args()
    konsole_utf8()
    cfg = lade_config()
    symbole = [a["symbol"] for a in cfg["watchlist"]] + ["^GSPC", "^IXIC", "^VIX"] + FUTURES
    print(f"Quellentest {datetime.now(timezone.utc):%d.%m.%Y %H:%M} UTC")
    if args.scheine:
        teste_scheine()
        return 0
    if args.auswahl:
        zeige_ueberblick(cfg)
        zeige_auswahl(cfg)
        if args.minuten > 0:
            abstand = ThreadPoolExecutor(1).submit(teste_abstand, FINANCIALJUICE)
            teste_amtlich()
            teste_eilig(cfg)
            teste_nachrichten(cfg, args.minuten)
            print(f"\n== Abstand: So oft antwortet FinancialJuice\n{abstand.result(timeout=300)}")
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
