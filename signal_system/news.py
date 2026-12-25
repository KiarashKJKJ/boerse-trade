"""Nachrichten aus RSS-Feeds holen und den Aktien der Watchlist zuordnen."""
from __future__ import annotations

import hashlib
import html
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from concurrent.futures import TimeoutError as FuturesTimeout
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

import requests

from .data import USER_AGENT


@dataclass
class Meldung:
    titel: str
    link: str
    quelle: str
    zeit: datetime  # UTC
    symbole: set[str] = field(default_factory=set)
    bild: str = ""                                    # Bild-Adresse aus dem Artikel (falls vorhanden)
    kuerzel: set[str] = field(default_factory=set)    # Aktienkürzel, die die Quelle selbst nennt

    @property
    def id(self) -> str:
        return hashlib.sha1(_normalisiere(self.titel).encode()).hexdigest()[:16]

    @property
    def merktext(self) -> str:
        """Woran man die Geschichte wiedererkennt und wie sie in einem Überblick steht."""
        return self.titel

    def alter_stunden(self, jetzt: datetime | None = None) -> float:
        jetzt = jetzt or datetime.now(timezone.utc)
        return max(0.0, (jetzt - self.zeit).total_seconds() / 3600)


def _normalisiere(text: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", " ", text.lower()).strip()


def _zeit(text: str | None) -> datetime:
    if not text:
        return datetime.now(timezone.utc)
    try:
        dt = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def lies_xml(roh: bytes | str) -> ET.Element | None:
    """Am besten die Rohdaten übergeben: Die Kodierung steht im Feed selbst. Als Text rät `requests` sie oft falsch, dann fehlen
    Umlaute, oder der Feed ist gar nicht lesbar (US-Notenbank: 0 statt 20 Meldungen)."""
    try:
        return ET.fromstring(roh.strip())
    except ET.ParseError:
        return None


def ist_feed(roh: bytes | str) -> bool:
    """Ein lesbarer Feed, auch wenn er gerade leer ist? Eine Fehlerseite ist keiner."""
    root = lies_xml(roh)
    return root is not None and root.tag.rsplit("}", 1)[-1].lower() in ("rss", "feed", "rdf")


def parse_rss(roh: bytes | str, quelle: str) -> list[Meldung]:
    """Liest RSS 2.0 und Atom. Google-News-Titel enthalten ' - Quelle' am Ende."""
    root = lies_xml(roh)
    if root is None:
        return []
    meldungen: list[Meldung] = []
    atom = "{http://www.w3.org/2005/Atom}"
    items = root.findall(".//item") or root.findall(f".//{atom}entry")
    for it in items:
        titel = (it.findtext("title") or it.findtext(f"{atom}title") or "").strip()
        if not titel:
            continue
        link = it.findtext("link") or ""
        if not link:
            el = it.find(f"{atom}link")
            link = el.get("href", "") if el is not None else ""
        zeit = _zeit(it.findtext("pubDate") or it.findtext(f"{atom}updated") or it.findtext(f"{atom}published"))
        q = quelle
        src = it.find("source")
        if src is not None and src.text:
            q = src.text.strip()
            if titel.endswith(" - " + q):
                titel = titel[: -len(" - " + q)]
        kuerzel = {k.get("domain", "").rsplit("/", 1)[-1].upper() for k in it.findall("category")
                   if "/symbol/" in k.get("domain", "")}
        meldungen.append(Meldung(html.unescape(titel), link.strip(), q, zeit, bild=_bild(it), kuerzel=kuerzel))
    return meldungen


def _bild(it: ET.Element) -> str:
    """Bild-Adresse aus einem RSS-Eintrag (enclosure, media:content oder media:thumbnail), nur https."""
    media = "{http://search.yahoo.com/mrss/}"
    for el in (*it.iter("enclosure"), *it.iter(f"{media}content"), *it.iter(f"{media}thumbnail")):
        url, art = el.get("url", ""), el.get("type", "") + el.get("medium", "")
        if url.startswith("https://") and (not art or "image" in art):
            return url
    return ""


def hole_feed(url: str, quelle: str, timeout: float = 20, versuche: int = 2) -> list[Meldung]:
    for versuch in range(versuche):
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
            r.raise_for_status()
            return parse_rss(r.content, quelle)
        except requests.RequestException:
            time.sleep(1 + versuch)
    return []


def suchbegriff(aktie: dict) -> str:
    """Alle Namen der Firma für die Suche bei Google News: Die großen Redaktionen schreiben „Google“, kaum „Alphabet“."""
    namen = " OR ".join(f'"{s}"' for s in aktie["suche"])
    return f"({namen})" if len(aktie["suche"]) > 1 else namen


def feeds_fuer_aktie(aktie: dict) -> list[tuple[str, str]]:
    """Feed-URLs für eine Aktie: Yahoo Finance (englisch) + Google News (de/en)."""
    sym = aktie["symbol"]
    q = quote_plus(f'{suchbegriff(aktie)} Aktie when:3d')
    q_en = quote_plus(f'{suchbegriff(aktie)} stock when:3d')
    return [
        (f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={sym}&region=US&lang=en-US", "Yahoo Finance"),
        (f"https://news.google.com/rss/search?q={q}&hl=de&gl=DE&ceid=DE:de", "Google News"),
        (f"https://news.google.com/rss/search?q={q_en}&hl=en-US&gl=US&ceid=US:en", "Google News"),
    ]


def _passt(titel: str, begriffe: list[str]) -> bool:
    for b in begriffe:
        # Wortgrenzen, damit z. B. "Meta" nicht in "Metall" gefunden wird
        if re.search(rf"(?<![\w-]){re.escape(b)}(?![\w-])", titel, flags=re.IGNORECASE if len(b) > 4 else 0):
            return True
    return False


def sammle_nachrichten(cfg: dict, pause_s: float = 0.3, modus: str = "voll",
                       hinweise: list[str] | None = None) -> dict[str, list[Meldung]]:
    """Holt alle Feeds und gibt {symbol: [Meldungen]} zurück (plus '_MARKT').

    modus "voll":    alle Quellen inkl. Suche je Aktie (Tagesbericht, ~1–2 Minuten)
    modus "schnell": nur allgemeine Feeds + Finnhub + X (Live-Betrieb, wenige Sekunden)
    """
    from .quellen import finnhub_nachrichten, x_nachrichten  # spät importiert (Kreisbezug)

    max_alter = cfg["news"]["max_alter_stunden"]
    jetzt = datetime.now(timezone.utc)
    grenze = jetzt - timedelta(hours=max_alter)
    alle: dict[str, Meldung] = {}

    def aufnehmen(m: Meldung, symbol: str | None):
        if m.zeit < grenze:
            return
        vorhanden = alle.get(m.id)
        if vorhanden is None:
            alle[m.id] = vorhanden = m
        if symbol:
            vorhanden.symbole.add(symbol)

    if modus == "voll":
        # Bis zu 6 Feeds gleichzeitig: ~80 Feeds nacheinander dauerten auf GitHub rund 2 Minuten
        # Bei über 100 Werten (~380 Feeds) dauerte das 14 Minuten: deshalb mehr parallel, kürzere
        # Wartezeit je Feed und ein Zeitbudget. Zufällige Reihenfolge, damit nicht immer dieselben fehlen.
        auftraege = [(aktie, url, quelle) for aktie in cfg["watchlist"] for url, quelle in feeds_fuer_aktie(aktie)]
        random.shuffle(auftraege)
        budget = float(cfg["news"].get("voll_budget_sekunden", 120))
        pool = ThreadPoolExecutor(max_workers=int(cfg["news"].get("parallel", 12)))
        zukunft = {pool.submit(hole_feed, url, quelle, 8, 1): aktie for aktie, url, quelle in auftraege}
        ergebnisse: list[tuple[dict, list[Meldung]]] = []
        try:
            for f in as_completed(zukunft, timeout=budget):
                ergebnisse.append((zukunft[f], f.result()))
        except FuturesTimeout:
            pass  # Rest diesmal auslassen – beim nächsten vollen Durchlauf kommen andere zuerst dran
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        for aktie, meldungen in ergebnisse:
            for m in meldungen:
                # Nur zuordnen, wenn der Name wirklich in der Schlagzeile steht
                aufnehmen(m, aktie["symbol"] if _passt(m.titel, aktie["suche"]) else None)

    feeds = cfg["news"]["allgemeine_feeds"]
    if feeds:  # parallel und mit kurzer Wartezeit: eine hängende Quelle bremst den Takt nicht
        with ThreadPoolExecutor(max_workers=min(8, len(feeds))) as pool:
            for meldungen in pool.map(lambda f: hole_feed(f["url"], f["name"], 8, 1), feeds):
                for m in meldungen:
                    aufnehmen(m, "_MARKT")

    for m, sym in finnhub_nachrichten(cfg):
        aufnehmen(m, sym or "_MARKT")
    x_meldungen, x_hinweis = x_nachrichten(cfg)
    for m, sym in x_meldungen:
        aufnehmen(m, sym or "_MARKT")
    if x_hinweis and hinweise is not None:
        hinweise.append(x_hinweis)

    # Allgemeine Meldungen zusätzlich den Aktien zuordnen, die darin vorkommen
    for m in alle.values():
        for aktie in cfg["watchlist"]:
            if _passt(m.titel, aktie["suche"]):
                m.symbole.add(aktie["symbol"])

    nach_symbol: dict[str, list[Meldung]] = {a["symbol"]: [] for a in cfg["watchlist"]}
    nach_symbol["_MARKT"] = []
    for m in sorted(alle.values(), key=lambda x: x.zeit, reverse=True):
        for s in m.symbole:
            nach_symbol.setdefault(s, []).append(m)
    return nach_symbol


def _ticker_regex(symbol: str) -> re.Pattern | None:
    """US-Kürzel wie NVDA oder $TSLA (nur Großbuchstaben, mind. 3 Zeichen, sonst zu viele Zufallstreffer)."""
    if "." in symbol or "=" in symbol or "-" in symbol or len(symbol) < 3:
        return None
    return re.compile(rf"(?<![A-Za-z0-9])\$?{re.escape(symbol)}(?![A-Za-z0-9])")


def reddit_trends(cfg: dict, max_alter_stunden: float = 24) -> list[tuple[str, int]]:
    """Welche Werte der Watchlist werden in Börsen-Subreddits gerade am meisten genannt?
    Nur als Stimmungsbild – fließt NICHT in Signale ein (zu viel Lärm, Hype, Ironie)."""
    feeds = (cfg.get("news") or {}).get("community_feeds") or []
    if not feeds:
        return []
    with ThreadPoolExecutor(max_workers=min(6, len(feeds))) as pool:
        alle = [m for ms in pool.map(lambda f: hole_feed(f["url"], f["name"], 8, 1), feeds) for m in ms]
    grenze = datetime.now(timezone.utc) - timedelta(hours=max_alter_stunden)
    titel = {m.titel for m in alle if m.zeit >= grenze}
    zaehler: dict[str, int] = {}
    for aktie in cfg["watchlist"]:
        rx = _ticker_regex(aktie["symbol"])
        n = sum(1 for t in titel if _passt(t, aktie["suche"]) or (rx is not None and rx.search(t)))
        if n:
            zaehler[aktie["name"]] = n
    return sorted(zaehler.items(), key=lambda x: -x[1])
