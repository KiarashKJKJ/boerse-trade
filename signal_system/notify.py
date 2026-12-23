"""Benachrichtigungen aufs Handy: ntfy (am einfachsten) und/oder Telegram.

ntfy: kostenlos, ohne Konto, ohne Token.
  1. App „ntfy“ installieren (iPhone: App Store, Android: Google Play oder F-Droid).
  2. In der App auf + tippen und das Thema aus config.yaml (benachrichtigung → ntfy_thema)
     abonnieren. Fertig: Jede Meldung kommt als Push-Nachricht.
  Wer das Thema kennt, kann mitlesen. Deshalb ist es ein zufälliger Name, den du wie ein
  Passwort behandelst. Statt in config.yaml geht auch die Umgebungsvariable NTFY_THEMA.
  Kerzen-Charts und Übersichten hängen als Bild an der Nachricht (ntfy hebt sie 3 Stunden auf).

Eigene App (app/, siehe app_kanal.py): bekommt dieselben Meldungen direkt als Push, ohne Umweg über ntfy.

Telegram (optional, zusätzlich mit Befehlen wie /status):
  python telegram_einrichten.py, oder TELEGRAM_BOT_TOKEN und TELEGRAM_CHAT_ID setzen
  (lokal in der Datei .env, auf GitHub als Repository-Secrets).
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
from pathlib import Path

import requests

from . import knoepfe
from .bilder import foto_laden
from .nachricht import Nachricht, als_nachricht

API = "https://api.telegram.org/bot{token}/{methode}"
NTFY_SERVER = "https://ntfy.sh"
NTFY_GRENZE = 3800  # ntfy nimmt bis 4096 Bytes je Nachricht; etwas Luft lassen
MIT_BILD_GRENZE = 2400  # mit Bild steht der Text in den Kopfzeilen der Anfrage, da passt weniger hinein
THEMA_MUSTER = re.compile(r"[A-Za-z0-9_-]{1,64}")
# Diese Meldungen sollen auffallen: ntfy-Priorität 4 („hoch“) = langes Vibrieren und Pop-up
DRINGEND = ("JETZT", "KNOCK-OUT", "GEWINN MITNEHMEN", "VOR DEN ZAHLEN", "Markt-Schock")


def _warnen(text: str) -> None:
    """Fehler beim Senden sichtbar machen (auf GitHub als gelbe Warnung im Lauf)."""
    print(f"::warning title=Benachrichtigung::{text}" if os.environ.get("GITHUB_ACTIONS") == "true" else text)


# ---------------------------------------------------------------- ntfy
class Kontingent:
    """ntfy.sh nimmt je Adresse 250 Nachrichten am Tag an. Hier zählt, was dieser Lauf dorthin schickt."""
    TAGESLIMIT = 42908  # so meldet ntfy, dass es erreicht ist

    def __init__(self):
        self.meldungen = self.app = 0  # app: der Datenkanal der eigenen App
        self.leer = False              # heute nimmt ntfy von hier nichts mehr an

    @property
    def summe(self) -> int:
        return self.meldungen + self.app

    @property
    def von_anderen_verbraucht(self) -> bool:
        """Auf GitHub teilen sich viele Projekte eine Adresse."""
        return self.leer and self.summe < 200

    def zaehlen(self, r, app: bool = False) -> str:
        """Nach jedem Senden. Rückgabe: warum ntfy es nicht angenommen hat, sonst ""."""
        if r.ok:
            self.app, self.meldungen = self.app + app, self.meldungen + (not app)
            return ""
        try:
            code = r.json().get("code") if r.status_code == 429 else 0
        except (ValueError, AttributeError):
            code = 0
        self.leer = self.leer or code == self.TAGESLIMIT
        return f"HTTP {r.status_code}" + (", Tageslimit erreicht" if code == self.TAGESLIMIT else "")


KONTINGENT = Kontingent()


def ntfy_thema(cfg: dict, umgebung=None) -> str:
    """Thema (Kanal) für ntfy. Die Umgebungsvariable NTFY_THEMA hat Vorrang vor config.yaml.
    Eine mitkopierte Adresse (https://ntfy.sh/thema) stört nicht. Leer = ntfy aus."""
    umgebung = os.environ if umgebung is None else umgebung
    eintrag = (cfg.get("benachrichtigung") or {}).get("ntfy_thema")
    thema = str(umgebung.get("NTFY_THEMA", "").strip() or eintrag or "").strip()
    thema = thema.rstrip("/").rsplit("/", 1)[-1]
    return thema if THEMA_MUSTER.fullmatch(thema) else ""


def ntfy_server(cfg: dict) -> str:
    return str((cfg.get("benachrichtigung") or {}).get("ntfy_server") or NTFY_SERVER).rstrip("/")


def ntfy_aktiv(cfg: dict) -> bool:
    return bool(ntfy_thema(cfg))


def app_adresse(cfg: dict, umgebung=None) -> str:
    """Adresse der eigenen App. Auf GitHub ergibt sie sich aus dem Namen des Repositorys (GitHub Pages),
    sonst steht sie in config.yaml (benachrichtigung → app_adresse). Leer = keine App."""
    umgebung = os.environ if umgebung is None else umgebung
    eintrag = str((cfg.get("benachrichtigung") or {}).get("app_adresse") or "").strip()
    if eintrag.lower() in ("aus", "off", "-"):
        return ""
    if not eintrag and "/" in (repo := umgebung.get("GITHUB_REPOSITORY", "")):
        besitzer, name = repo.split("/", 1)
        eintrag = f"https://{besitzer.lower()}.github.io/{name}"
    return eintrag.rstrip("/") + "/" if eintrag.startswith("https://") else ""


def app_link(cfg: dict) -> str:
    """Link zum Einrichten der eigenen App. Der Code steckt schon darin (hinter dem #, diesen Teil schickt der Browser
    an keinen Server), so muss ihn niemand abtippen. Leer = keine App oder kein Thema."""
    adresse, thema = app_adresse(cfg), ntfy_thema(cfg)
    return f"{adresse}#code={thema}" if adresse and thema else ""


def sende_app_link(cfg: dict) -> bool:
    """Den Link in die ntfy-App schicken: Antippen genügt zum Einrichten."""
    link = app_link(cfg)
    return bool(link) and _ntfy_post(ntfy_server(cfg), {
        "topic": ntfy_thema(cfg), "title": "📲 Deine eigene App ist da", "priority": 4, "click": link,
        "message": "Signale, Alarme und News mit Kerzen-Charts zum Antippen. Tippe hier drauf und mach die vier kleinen "
                   "Schritte, die dann zu sehen sind. Den Code musst du nicht eingeben, er kommt automatisch mit.\n"
                   "iPhone: Der Link muss in Safari aufgehen.",
        "actions": [{"action": "view", "label": "App einrichten", "url": link}]})


def app_relays(cfg: dict) -> list[str]:
    """Server, über die Anmeldungen und Fragen aus der App ankommen (siehe rueckweg.py)."""
    return [str(r) for r in (cfg.get("benachrichtigung") or {}).get("app_relays") or []]


def _bytes(text: str) -> int:
    return len(text.encode("utf-8"))


def _stuecke_bytes(text: str, grenze: int = NTFY_GRENZE) -> list[str]:
    """Teilt Text in Stücke von höchstens `grenze` Bytes (ntfy zählt Bytes, ein Emoji = 4),
    möglichst an einer Leerzeile, sonst am Zeilenende."""
    zeilen: list[str] = []
    for zeile in text.split("\n"):
        while _bytes(zeile) > grenze:  # einzelne Riesenzeile: am Wortende teilen
            teil = zeile.encode("utf-8")[:grenze].decode("utf-8", errors="ignore")
            if (leer := teil.rfind(" ")) > len(teil) // 2:
                teil = teil[:leer]
            zeilen.append(teil)
            zeile = zeile[len(teil):].lstrip(" ")
        zeilen.append(zeile)

    stuecke: list[list[str]] = [[]]
    groesse = 0  # Bytes des aktuellen Stücks + 1
    for zeile in zeilen:
        extra = _bytes(zeile) + 1
        while stuecke[-1] and groesse + extra > grenze + 1:
            aktuell = stuecke[-1]
            absatz = max((i for i, z in enumerate(aktuell) if not z.strip()), default=-1)
            if absatz > 0 and _bytes("\n".join(aktuell[:absatz])) >= grenze // 3:
                # den angefangenen Absatz ins nächste Stück (vorne bleibt genug stehen)
                stuecke[-1], neu = aktuell[:absatz], aktuell[absatz + 1:]
            else:
                neu = []
            stuecke.append(neu)
            groesse = sum(_bytes(z) + 1 for z in neu)
        stuecke[-1].append(zeile)
        groesse += extra
    return [t for t in ("\n".join(s).strip("\n") for s in stuecke) if t.strip()]


def _titel_und_rest(text: str) -> tuple[str, str]:
    """Die erste Zeile wird zur fetten Überschrift der Push-Nachricht, der Rest zum Text."""
    text = text.strip("\n")
    kopf, _, rest = text.partition("\n")
    if not rest.strip() or _bytes(kopf) > 200:
        return "", text
    return kopf.strip(), rest.strip("\n")


def _prioritaet(n: Nachricht) -> int:
    if n.leise:
        return 2
    if n.art != "info" or n.dringend is not None:
        return 4 if n.eilig else 3
    kopf = n.text.strip().split("\n", 1)[0]
    return 4 if any(w in kopf for w in DRINGEND) or "🚨" in n.text else 3


def _ntfy_kopf(umgebung=None) -> dict:
    """Mit eigenem (kostenlosem) ntfy-Konto zählt das Push-Kontingent pro Konto
    statt pro geteilter GitHub-IP-Adresse."""
    token = ((umgebung if umgebung is not None else os.environ).get("NTFY_TOKEN") or "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def _ntfy_post(server: str, daten: dict, versuche: int = 4) -> bool:
    fehler = ""
    for versuch in range(versuche):
        try:
            r = requests.post(server, json=daten, headers=_ntfy_kopf(), timeout=20)
        except requests.RequestException as e:
            fehler = type(e).__name__
        else:
            if not (fehler := KONTINGENT.zaehlen(r)):
                return True
            if KONTINGENT.leer or r.status_code not in (429, 500, 502, 503, 504):
                break
        if versuch + 1 < versuche:
            time.sleep((2, 5, 12)[min(versuch, 2)])
    _warnen(f"ntfy: Senden fehlgeschlagen ({fehler}).")
    return False


def _kopfzeile(text: str) -> str:
    """Umlaute, Emojis und Zeilenumbrüche für eine HTTP-Kopfzeile verpacken (RFC 2047)."""
    return "=?UTF-8?B?" + base64.b64encode(text.replace("\n", "\\n").encode()).decode() + "?="


def _ntfy_mit_bild(server: str, daten: dict, bild: bytes) -> bool:
    """Nachricht samt Bild. Ein Versuch – klappt es nicht, geht der Text danach ohne Bild raus."""
    kopf = {**_ntfy_kopf(), "Filename": "chart.png" if bild.startswith(b"\x89PNG") else "bild.jpg",
            "Message": _kopfzeile(daten["message"]), "Priority": str(daten["priority"])}
    if daten.get("title"):
        kopf["Title"] = _kopfzeile(daten["title"])
    if daten.get("actions"):
        kopf["Actions"] = json.dumps(daten["actions"])
    try:
        r = requests.post(f"{server}/{daten['topic']}", data=bild, headers=kopf, timeout=(8, 20))
    except requests.RequestException as e:
        grund = type(e).__name__
    else:
        if not (grund := KONTINGENT.zaehlen(r)):
            return True
    print(f"ntfy: Bild nicht angenommen ({grund}), sende ohne Bild.")
    return False


def sende_ntfy(x: Nachricht | str, cfg: dict) -> bool:
    n, thema = als_nachricht(x), ntfy_thema(cfg)
    if not thema or not n.text.strip():
        return False
    titel, rest = _titel_und_rest(n.text)
    bild = n.bild or (foto_laden(n.foto) if n.foto else None)
    aktionen = [{"action": "view", "label": "Artikel lesen", "url": n.link}] if n.link.startswith(("https://", "http://")) else []
    aktionen = (aktionen + knoepfe.aktionen(n.knoepfe or [], ntfy_server(cfg), thema))[:knoepfe.HOECHSTENS]
    stuecke = _stuecke_bytes(rest, NTFY_GRENZE - _bytes(json.dumps(aktionen)))
    if bild and _bytes(stuecke[0]) > MIT_BILD_GRENZE:
        erstes = _stuecke_bytes(rest, MIT_BILD_GRENZE)[0]
        stuecke = [erstes] + _stuecke_bytes(rest[len(erstes):].strip("\n"))
    ok = True
    for i, stueck in enumerate(stuecke, 1):
        daten = {"topic": thema, "message": stueck, "priority": _prioritaet(n) if i == 1 else 3}
        if titel:
            daten["title"] = titel if len(stuecke) == 1 else f"{titel} ({i}/{len(stuecke)})"
        if i == 1 and aktionen:
            daten["actions"] = aktionen
        if i == 1 and bild and _ntfy_mit_bild(ntfy_server(cfg), daten, bild):
            continue
        ok = _ntfy_post(ntfy_server(cfg), daten) and ok
    return ok


# ---------------------------------------------------------------- Telegram
def telegram_aktiv(cfg: dict) -> bool:
    modus = str(cfg.get("telegram", {}).get("aktiv", "auto")).lower()
    if modus in ("aus", "off", "false"):
        return False
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def telegram_api(methode: str, timeout: float = 20, **kwargs) -> dict | None:
    """Ruft eine Methode der Bot-API auf. Gibt das JSON oder None (Fehler) zurück."""
    url = API.format(token=os.environ["TELEGRAM_BOT_TOKEN"], methode=methode)
    try:
        r = requests.post(url, timeout=timeout, **kwargs)
        daten = r.json()
    except (requests.RequestException, ValueError):
        return None
    return daten if daten.get("ok") else None


def _stuecke(text: str, laenge: int = 4000) -> list[str]:
    """Telegram erlaubt max. 4096 Zeichen pro Nachricht – möglichst an Zeilenenden teilen."""
    stuecke, rest = [], text
    while len(rest) > laenge:
        schnitt = rest.rfind("\n", 0, laenge)
        if schnitt < laenge // 2:
            schnitt = laenge
        stuecke.append(rest[:schnitt])
        rest = rest[schnitt:].lstrip("\n")
    if rest:
        stuecke.append(rest)
    return stuecke


def sende_telegram(x: Nachricht | str, cfg: dict) -> bool:
    if not telegram_aktiv(cfg):
        return False
    chat = os.environ["TELEGRAM_CHAT_ID"]
    ok = True
    for stueck in _stuecke(als_nachricht(x).text):
        antwort = telegram_api("sendMessage", json={"chat_id": chat, "text": stueck,
                                                    "disable_web_page_preview": True})
        ok = ok and antwort is not None
    if not ok:
        _warnen("Telegram: Senden fehlgeschlagen.")
    return ok


def sende_datei(pfad: Path, beschriftung: str, cfg: dict) -> bool:
    """Schickt eine Datei (z. B. den HTML-Bericht) in den Telegram-Chat."""
    if not telegram_aktiv(cfg) or not Path(pfad).exists():
        return False
    with open(pfad, "rb") as f:
        antwort = telegram_api("sendDocument", timeout=60,
                               data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "caption": beschriftung[:1000]},
                               files={"document": (Path(pfad).name, f, "text/html")})
    return antwort is not None


# ---------------------------------------------------------------- alle Wege
def kanaele(cfg: dict) -> list[str]:
    """Eingerichtete Wege, z. B. ["ntfy", "Telegram"]."""
    return [name for name, an in (("ntfy", ntfy_aktiv(cfg)), ("Telegram", telegram_aktiv(cfg))) if an]


def benachrichtigung_aktiv(cfg: dict) -> bool:
    return bool(kanaele(cfg))


def empfaenger(cfg: dict) -> str:
    """Kennung der eingerichteten Empfänger. Ändert sie sich, gibt es eine neue Begrüßung."""
    teile = [f"ntfy:{ntfy_thema(cfg)}"] if ntfy_aktiv(cfg) else []
    if telegram_aktiv(cfg):
        teile.append(f"telegram:{os.environ['TELEGRAM_CHAT_ID']}")
    return "|".join(teile)


def sende(x: Nachricht | str, cfg: dict) -> bool:
    """Schickt eine Meldung über alle eingerichteten Wege (ntfy und/oder Telegram).
    True, wenn mindestens ein Weg eingerichtet ist und alle geklappt haben."""
    ergebnisse = [senden(x, cfg) for an, senden in ((ntfy_aktiv(cfg), sende_ntfy),
                                                       (telegram_aktiv(cfg), sende_telegram)) if an]
    return bool(ergebnisse) and all(ergebnisse)
