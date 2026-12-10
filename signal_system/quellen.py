"""Schnelle Nachrichtenquellen (optional, per Umgebungsvariable aktiviert).

Finnhub (FINNHUB_API_KEY, kostenloser Schlüssel auf finnhub.io):
    Echtzeit-Unternehmensnachrichten für US-Aktien und allgemeine Marktnachrichten.

X / Twitter (X_BEARER_TOKEN, developer.x.com):
    Die schnellsten Eilmeldungs-Konten ("Squawks"). ACHTUNG: Die X-API kostet Geld pro
    gelesenem Beitrag (Stand Ende 2026 laut mehreren Quellen ca. 0,005 $ je Post, bitte
    selbst in der X-Developer-Konsole prüfen). Deshalb gibt es ein hartes Tagesbudget.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone

from zoneinfo import ZoneInfo

import requests

from .config import kostenlos, ordner
from .news import Meldung

BERLIN = ZoneInfo("Europe/Berlin")


def finnhub_aktiv(cfg: dict) -> bool:
    modus = str(cfg.get("quellen", {}).get("finnhub", "auto")).lower()
    return modus not in ("aus", "off", "false") and bool(os.environ.get("FINNHUB_API_KEY"))


def _finnhub(pfad: str, params: dict) -> list:
    params = dict(params, token=os.environ["FINNHUB_API_KEY"])
    try:
        r = requests.get(f"https://finnhub.io/api/v1/{pfad}", params=params, timeout=15)
        if r.status_code != 200:
            return []
        daten = r.json()
        return daten if isinstance(daten, list) else []
    except (requests.RequestException, ValueError):
        return []


def _finnhub_meldung(e: dict) -> Meldung | None:
    titel = (e.get("headline") or "").strip()
    if not titel or not e.get("datetime"):
        return None
    zeit = datetime.fromtimestamp(int(e["datetime"]), tz=timezone.utc)
    return Meldung(titel, e.get("url", ""), f"Finnhub/{e.get('source', '')}".rstrip("/"), zeit)


def finnhub_nachrichten(cfg: dict, tage: int = 2) -> list[tuple[Meldung, str | None]]:
    """Gibt (Meldung, Symbol oder None) zurück. Firmen-News nur für US-Werte (Gratis-Tarif)."""
    if not finnhub_aktiv(cfg):
        return []
    ergebnis: list[tuple[Meldung, str | None]] = []
    for e in _finnhub("news", {"category": "general"}):
        m = _finnhub_meldung(e)
        if m:
            ergebnis.append((m, None))
    heute = datetime.now(timezone.utc).date()
    von = (heute - timedelta(days=tage)).isoformat()
    for a in cfg["watchlist"]:
        if a.get("region") != "US":
            continue
        for e in _finnhub("company-news", {"symbol": a["symbol"], "from": von, "to": heute.isoformat()})[:30]:
            m = _finnhub_meldung(e)
            if m:
                ergebnis.append((m, a["symbol"]))
    return ergebnis


# ---------------------------------------------------------------- X
X_ZUSTAND = "x_zustand.json"


def x_aktiv(cfg: dict) -> bool:
    if kostenlos(cfg):  # X kostet pro gelesenem Beitrag
        return False
    modus = str(cfg.get("x", {}).get("aktiv", "auto")).lower()
    return modus not in ("aus", "off", "false") and bool(os.environ.get("X_BEARER_TOKEN"))


def _x_zustand_laden() -> dict:
    try:
        return json.loads((ordner("data") / X_ZUSTAND).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _x_zustand_speichern(z: dict):
    (ordner("data") / X_ZUSTAND).write_text(json.dumps(z), encoding="utf-8")


def x_abfragen(cfg: dict) -> list[str]:
    xc = cfg.get("x", {})
    abfragen = []
    konten = xc.get("konten") or []
    if konten:
        abfragen.append("(" + " OR ".join(f"from:{k}" for k in konten) + ") -is:retweet -is:reply")
    if xc.get("cashtags"):
        tags = [a["symbol"].split(".")[0] for a in cfg["watchlist"] if a.get("region") == "US"]
        abfragen.append("(" + " OR ".join(f"${t}" for t in tags) + ") -is:retweet lang:en")
    return abfragen


def _bereinige(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\s+", " ", text).strip(" *-–")
    return text[:280]


def cashtags(text: str) -> set[str]:
    return {t.upper() for t in re.findall(r"\$([A-Za-z]{1,6}\d?)\b", text)}


def x_takt_minuten(z: dict, budget: int, jetzt: datetime, mindestens: float = 5.0, ende_stunde: int = 22) -> float:
    """Abstand zwischen zwei X-Abrufen, damit das Tagesbudget bis zum Abend reicht.

    Geschätzt wird mit den bisher gelesenen Beiträgen pro Abruf (anfangs 10)."""
    rest = budget - z.get("gelesen", 0)
    pro_abruf = max(3.0, z.get("gelesen", 0) / z["abrufe"]) if z.get("abrufe") else 10.0
    lokal = jetzt.astimezone(BERLIN)
    minuten_rest = max(30.0, (lokal.replace(hour=ende_stunde, minute=0, second=0) - lokal).total_seconds() / 60)
    moeglich = max(1.0, rest / pro_abruf)
    return max(mindestens, minuten_rest / moeglich)


def x_nachrichten(cfg: dict, jetzt: datetime | None = None) -> tuple[list[tuple[Meldung, str | None]], str | None]:
    """Neue Beiträge seit dem letzten Abruf. Rückgabe: (Meldungen, Hinweis).

    Kostenschutz: hartes Tagesbudget (tagesbudget_posts) und automatisches Abruf-Tempo,
    damit das Budget bis zum Abend reicht (mehr Budget = häufigere Abrufe)."""
    if not x_aktiv(cfg):
        return [], None
    xc = cfg.get("x", {})
    budget = int(xc.get("tagesbudget_posts", 300))
    jetzt = jetzt or datetime.now(timezone.utc)
    z = _x_zustand_laden()
    heute = jetzt.astimezone(BERLIN).date().isoformat()
    if z.get("datum") != heute:
        z = {"datum": heute, "gelesen": 0, "abrufe": 0, "since_id": z.get("since_id", {})}
    if z.get("letzter_abruf"):
        takt = x_takt_minuten(z, budget, jetzt, float(xc.get("intervall_minuten", 5)))
        if jetzt - datetime.fromisoformat(z["letzter_abruf"]) < timedelta(minutes=takt - 0.5):
            return [], None  # noch nicht dran – spart Budget
    ergebnis: list[tuple[Meldung, str | None]] = []
    hinweis = None
    abgefragt = False
    basis = {a["symbol"].split(".")[0].upper(): a["symbol"] for a in cfg["watchlist"]}
    for nr, abfrage in enumerate(x_abfragen(cfg)):
        rest = budget - z["gelesen"]
        if rest < 10:  # die X-API liefert mindestens 10 Beiträge pro Abruf
            hinweis = f"X-Tagesbudget von {budget} Beiträgen erreicht – X pausiert bis morgen."
            break
        params = {
            "query": abfrage,
            "max_results": max(10, min(int(xc.get("max_pro_abruf", 20)), rest, 100)),
            "tweet.fields": "created_at,author_id",
            "expansions": "author_id",
            "user.fields": "username",
        }
        sid = z["since_id"].get(str(nr))
        if sid:
            params["since_id"] = sid
        else:  # erster Abruf: nur die letzte Stunde
            params["start_time"] = (jetzt.astimezone(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            abgefragt = True
            r = requests.get("https://api.x.com/2/tweets/search/recent", params=params,
                             headers={"Authorization": f"Bearer {os.environ['X_BEARER_TOKEN']}"}, timeout=20)
        except requests.RequestException:
            hinweis = "X nicht erreichbar."
            continue
        if r.status_code == 429:
            hinweis = "X: Abruflimit erreicht, nächster Versuch beim nächsten Durchlauf."
            continue
        if r.status_code in (401, 403):
            hinweis = f"X: Zugriff verweigert ({r.status_code}) – Token/Guthaben prüfen."
            break
        if r.status_code != 200:
            hinweis = f"X: Fehler {r.status_code}."
            continue
        try:
            daten = r.json()
        except ValueError:
            hinweis = "X: unlesbare Antwort."
            continue
        beitraege = daten.get("data") or []
        z["gelesen"] += len(beitraege)
        z["abrufe"] = z.get("abrufe", 0) + 1
        if daten.get("meta", {}).get("newest_id"):
            z["since_id"][str(nr)] = daten["meta"]["newest_id"]
        nutzer = {u["id"]: u.get("username", "") for u in (daten.get("includes") or {}).get("users", [])}
        for b in beitraege:
            text = _bereinige(b.get("text", ""))
            if not text:
                continue
            name = nutzer.get(b.get("author_id"), "")
            zeit = datetime.fromisoformat(b["created_at"].replace("Z", "+00:00")) if b.get("created_at") \
                else jetzt.astimezone(timezone.utc)
            m = Meldung(text, f"https://x.com/{name or 'i'}/status/{b['id']}", f"X @{name}" if name else "X", zeit)
            treffer = [basis[t] for t in cashtags(b.get("text", "")) if t in basis]
            if treffer:
                for s in treffer:
                    ergebnis.append((m, s))
            else:
                ergebnis.append((m, None))
    if abgefragt:
        z["letzter_abruf"] = jetzt.isoformat()
    _x_zustand_speichern(z)
    return ergebnis, hinweis
