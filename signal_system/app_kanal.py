"""Verbindung zur eigenen App: Push an die angemeldeten Handys, Verlauf zum Nachladen, Fragen aus der App.

  System -> App   Meldungen: Push direkt über Apple/Google (kommt sofort) und derselbe Inhalt im Datenkanal (ntfy, 12 Stunden)
                  Startseite und Antworten: über öffentliche Relays (siehe rueckweg.py), nur ersatzweise über ntfy
  App -> System   Anmeldung und Fragen wie „Stand jetzt“ über dieselben Relays

Ist kein geheimes Thema eingestellt (NTFY_THEMA), bleibt das alles aus.
"""
from __future__ import annotations

import hashlib
import json
import math
import queue
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Callable, Iterable

import requests

from . import notify, push
from .config import ordner
from .nachricht import ARTEN, Nachricht
from .rueckweg import Rueckweg
from .waechter import STUFEN

MAX_ABOS = 20
ABO_GUELTIG_S = 45 * 86400     # ältere Anmeldungen nicht mehr übernehmen (die App erneuert sie bei jedem Öffnen)
OFFEN_S = 12 * 3600            # so lange nach dem letzten Öffnen die Startseite weiter auffrischen
NEU_S = 180                    # so lange gilt eine Anmeldung als frisch: Google und Apple kennen sie nicht immer sofort
FRAGE_GUELTIG_S = 5 * 60       # ältere Fragen nicht mehr beantworten
FRAGEN_JE_MINUTE = 30          # Schutz vor Dauerfeuer, je Handy
STAND_GRENZE = 4000            # die Startseite muss in eine einzige ntfy-Nachricht passen
STAND_NTFY_S = 15 * 60         # so oft geht sie zusätzlich über ntfy, für Handys, die gerade kein Relay erreichen
FAECHER = 12                   # so viele Antworten liegen auf den Relays höchstens nebeneinander (wie in app/kanal.js)
ANTWORT_GUELTIG_S = 600
LANGE_GUELTIG_S = 14 * 86400    # Kalender und Statistik: So lange braucht sie kein laufendes System
NTFY_FUER_DIE_APP = 170        # hat ein Lauf so viel über ntfy geschickt, bleibt der Rest des Tageslimits für die Meldungen
FOKUS_AKTIEN = 3               # mehr Aktien im Fokus eines Handys wären zu viele Meldungen


def _kuerzen(text: str, grenze: int) -> str:
    """Auf höchstens `grenze` Bytes kürzen, möglichst am Zeilen- oder Wortende."""
    roh = text.encode()
    if len(roh) <= grenze:
        return text
    kurz = roh[:max(0, grenze - 4)].decode(errors="ignore")
    schnitt = max(kurz.rfind("\n"), kurz.rfind(" "))
    return (kurz[:schnitt] if schnitt > len(kurz) // 2 else kurz).rstrip() + " …"


_uhr = {"zuletzt": 0.0, "sperre": threading.Lock()}


def jetzt_genau() -> float:
    """Zeit in Sekunden auf Hundertstel, und nie zweimal dieselbe: So haben auch zwei Stände im selben Augenblick eine Reihenfolge."""
    with _uhr["sperre"]:
        _uhr["zuletzt"] = max(round(time.time(), 2), round(_uhr["zuletzt"] + 0.01, 2))
        return _uhr["zuletzt"]


def _fokus_aus(d: dict) -> dict:
    """Welche Aktien dieses Handy selbst in den Fokus genommen („dazu“) und welche vom Fokus für alle es abgewählt hat („weg“: Aktie ->
    bis wann dieser Fokus galt, der nächste zählt wieder)."""
    f = d.get("fokus") if isinstance(d.get("fokus"), dict) else {}
    dazu, weg = f.get("dazu"), f.get("weg")
    return {"dazu": [s[:10] for s in dazu if isinstance(s, str)][:FOKUS_AKTIEN] if isinstance(dazu, list) else [],
            "weg": {str(s)[:10]: str(bis)[:10] for s, bis in list(weg.items())[:20]} if isinstance(weg, dict) else {}}


def _waechter_aus(d: dict) -> str:
    """Wie früh der Gewinn-Wächter auf diesem Handy klingeln soll. Eine App von vorher schickt das nicht mit, dann gilt die mittlere Stufe."""
    return w if isinstance(w := d.get("waechter"), str) and w in STUFEN else "normal"


def _angaben(d) -> dict:
    """Zahlen und kurze Wörter zu einer Frage, etwa Knock-out und Einsatz beim eigenen Kauf. Alles andere fällt weg."""
    return {k: v for k, v in list(d.items())[:12] if isinstance(k, str) and len(k) <= 4 and not isinstance(v, bool)
            and (isinstance(v, (int, float)) and math.isfinite(v) or isinstance(v, str) and len(v) <= 20)} if isinstance(d, dict) else {}


def push_inhalt(n: Nachricht, adresse: str, ungelesen: int = 1) -> bytes:
    """Push im „Declarative Web Push“-Format: Das iPhone zeigt die Meldung auch dann an, wenn die App
    nicht geladen werden kann. Passt der Text samt Chart nicht in 4 KB, wird zuerst der Chart kleiner. Der Wochenplan der
    Sonntags-Vorschau (d → k) bleibt dann ganz weg, die App holt ihn sich aus dem Datenkanal."""
    d = n.fuer_app()
    d.pop("cc", None)  # die längeren Kerzen gibt es nur in der offenen App
    titel, text = d.pop("h"), d.pop("x")
    voll = text
    for schritt, (kerzen, zeichen) in enumerate(((72, 9999), (48, 9999), (48, 1200), (30, 900), (0, 1500), (0, 600))):
        daten = dict(d)
        if schritt and "k" in (n.daten or {}):
            daten |= {"d": {k: v for k, v in n.daten.items() if k != "k"}, "k": 1}
        if n.chart is not None and "c" in d:
            if kerzen:
                daten["c"] = d["c"] if kerzen == 72 else n.chart.kompakt(kerzen)
            else:
                daten.pop("c")
        text = _kuerzen(voll, zeichen)
        if text != voll:
            daten["k"] = 1  # gekürzt: Die App holt den ganzen Text aus dem Datenkanal
        inhalt = json.dumps({
            "web_push": 8030, "mutable": True, "app_badge": ungelesen,
            "notification": {"title": _kuerzen(titel, 240), "body": text or " ", "navigate": f"{adresse}#m={n.id}",
                             "tag": n.id, "lang": "de", "dir": "ltr", "silent": False, "data": daten},
        }, ensure_ascii=False, separators=(",", ":")).encode()
        if len(inhalt) <= push.PUSH_GRENZE:
            break
    return inhalt


class AppKanal:
    def __init__(self, code: str, adresse: str, server: str = "https://ntfy.sh", relays: Iterable[str] = (),
                 log: Callable[[str], None] = print, weckruf: threading.Event | None = None):
        self.s = push.schluessel_aus_code(code)
        self.adresse, self.server, self.log = adresse.rstrip("/") + "/", server.rstrip("/"), log
        self._pfad = ordner("data") / "app_handys.json"
        self._sperre = threading.RLock()
        self.abos: dict[str, dict] = {}   # Kennung -> Push-Adresse mit Schlüsseln, abgeschaltete Arten, Fokus, Zeit der Anmeldung
        self._weg: dict[str, float] = {}  # abgemeldete Handys und seit wann
        self._ohne_push: dict[str, dict] = {}  # Kennung -> Fokus, Stufe des Gewinn-Wächters und wann die App zuletzt offen war (ohne Mitteilungen, etwa am Rechner)
        self._laden()
        self.rueckweg = Rueckweg(list(relays), self.s.absender, self._aufnehmen, log, self.s.hinweg)
        self._fach, self._stand_ntfy = 0, -1e9
        self._eingang: queue.Queue[dict] = queue.Queue(maxsize=200)
        self._gesehen: dict[str, bool] = {}
        self._pool = ThreadPoolExecutor(max_workers=12, thread_name_prefix="push")
        self._sitzung = requests.Session()
        self.weckruf = weckruf or threading.Event()  # gesetzt, sobald etwas aus der App ankommt
        self._fragezeiten: dict[tuple[str, bool], deque[float]] = {}  # (Handy, Kauf oder Verkauf?) -> wann es zuletzt etwas wollte
        self._wege: list[float] = []      # so viele Sekunden waren Fragen und Käufe vom Handy hierher unterwegs
        self.zuletzt_offen = 0.0          # wann zuletzt jemand die App geöffnet hat
        self.gerade_geoeffnet = False     # dann gleich eine frische Startseite schicken
        self._stand_sperre, self._neuester_stand = threading.Lock(), 0.0

    # ------------------------------------------------------------ angemeldete Handys (verschlüsselt gespeichert)
    def _laden(self) -> None:
        try:
            roh = json.loads(self._pfad.read_text(encoding="utf-8"))
            d = push.auspacken(push.unb64(roh["handys"]), self.s.speicher, "handys") or {}
            self.abos, self._weg, self._ohne_push = d["abos"], d["weg"], d.get("ohne_push") or {}
        except (FileNotFoundError, json.JSONDecodeError, KeyError, ValueError, TypeError):
            self.abos, self._weg, self._ohne_push = {}, {}, {}

    def speichern(self) -> None:
        with self._sperre:
            self._weg = {k: t for k, t in self._weg.items() if time.time() - t < ABO_GUELTIG_S}
            self._ohne_push = {k: x for k, x in self._ohne_push.items() if time.time() - x["t"] < OFFEN_S}
            paket = push.b64(push.einpacken({"abos": self.abos, "weg": self._weg, "ohne_push": self._ohne_push}, self.s.speicher, "handys"))
        self._pfad.write_text(json.dumps({"handys": paket}), encoding="utf-8")

    def _entfernen(self, kennung: str, zeit: float) -> bool:
        """Handy abmelden. Gemerkt, weil die alte Anmeldung noch auf einem Relay liegen kann."""
        with self._sperre:
            self._weg[kennung] = max(zeit, self._weg.get(kennung, 0))
            war_da = self.abos.pop(kennung, None) is not None
        self.speichern()
        return war_da

    def fokus(self) -> dict[str, dict]:
        """Kennung -> was dieses Handy selbst im Fokus haben will: {"dazu": [Aktien], "weg": {Aktie: bis wann}}. Die Auswahl steht auf dem Handy
        und kommt mit jeder Anmeldung mit. Ohne Mitteilungen zählt ein Handy nur, solange die App vor Kurzem offen war."""
        with self._sperre:
            return {k: x["fokus"] for k, x in [*self._ohne_push.items(), *self.abos.items()]
                    if x.get("fokus") and ("endpoint" in x or time.time() - x["t"] < OFFEN_S)}

    def waechter(self, kennung: str) -> str:
        """Eingestellte Stufe des Gewinn-Wächters: „frueh“, „normal“, „spaet“ oder „aus“."""
        with self._sperre:
            return (self.abos.get(kennung) or self._ohne_push.get(kennung) or {}).get("waechter", "normal")

    def kennt(self, kennung: str) -> bool:
        """Ist dieses Handy angemeldet oder hatte es die App vor Kurzem offen?"""
        with self._sperre:
            return kennung in self.abos or time.time() - self._ohne_push.get(kennung, {"t": 0})["t"] < OFFEN_S

    # ------------------------------------------------------------ Eingang: Anmeldungen und Fragen aus der App
    def starten(self) -> None:
        self.rueckweg.starten()

    def beenden(self) -> None:
        self.rueckweg.beenden()
        self._pool.shutdown(wait=True)
        if wege := sorted(self._wege):  # nur Anzahl und Dauer: Das Protokoll auf GitHub ist öffentlich
            self.log(f"Aus der App kamen {len(wege)} Fragen und Käufe: unterwegs meist {wege[len(wege) // 2]:.1f} s, "
                     f"{sum(w > 5 for w in wege)} davon länger als 5 s")

    def _aufnehmen(self, eintrag: dict) -> None:
        """Einen Eintrag aus der App prüfen und einreihen. Jeder kommt von mehreren Relays, Fremde und Verändertes fallen weg."""
        try:
            kennung = str(eintrag["id"])
            with self._sperre:
                if kennung in self._gesehen:
                    return
                self._gesehen[kennung] = True
                if len(self._gesehen) > 500:
                    self._gesehen = dict(list(self._gesehen.items())[-250:])
            d = push.auspacken(push.unb64(str(eintrag["content"])), self.s.kanal, "eingang", 20_000)
        except (KeyError, TypeError, ValueError):
            return
        if isinstance(d, dict):
            try:
                self._eingang.put_nowait(d)
                self.weckruf.set()
            except queue.Full:
                pass

    def fragen(self) -> list[dict]:
        """Neue Fragen aus der App als [{"von": Handy-Kennung, "name": …, "arg": …, "offen": …}], beim eigenen Kauf dazu „d“ mit den Zahlen
        und „t“, wann er auf dem Handy angetippt wurde.
        offen: Die App ist gerade zu sehen und liest im Datenkanal mit. Anmeldungen und den Fokus erledigt es selbst. Hat ein Handy dabei eine
        neue Kennung bekommen (Mitteilungen aus- und wieder eingeschaltet), steht das als „umzug“ mit der alten Kennung in der Liste."""
        self.weckruf.clear()
        ergebnis = []
        while True:
            try:
                d = self._eingang.get_nowait()
            except queue.Empty:
                return ergebnis
            try:
                zeit, typ = float(d.get("t", 0)), d.get("typ")
                alter = time.time() - zeit
                if alter < -600:
                    continue
                if typ in ("abo", "hallo", "frage") and alter < 90:
                    self.zuletzt_offen, self.gerade_geoeffnet = time.time(), True
                if typ == "hallo" and alter < 600 and (wer := str(d.get("id") or "")[:16]):
                    with self._sperre:  # Hat das Handy seine Anmeldung verloren, kennt das System sie vielleicht noch. Was es sagt, gilt trotzdem
                        liste = self.abos if wer in self.abos else self._ohne_push
                        if neuer := zeit > liste.get(wer, {"t": 0})["t"]:
                            if wer not in liste and len(liste) >= MAX_ABOS:  # am längsten nicht geöffnet
                                liste.pop(min(liste, key=lambda k: liste[k]["t"]))
                            liste[wer] = {**liste.get(wer, {}), "fokus": _fokus_aus(d), "waechter": _waechter_aus(d), "t": zeit}
                    if neuer:
                        self.speichern()
                if typ == "abo" and alter < ABO_GUELTIG_S:
                    neu = self._anmelden(d, zeit, frisch=alter < 600)
                    if neu and d.get("vorher"):
                        ergebnis.append({"von": neu, "name": "umzug", "arg": str(d["vorher"])[:16], "offen": True})
                elif typ == "ab":
                    if self._entfernen(str(d.get("id"))[:16], zeit):
                        self.log("App: ein Handy abgemeldet")
                elif typ == "frage" and alter < FRAGE_GUELTIG_S:
                    von, name = str(d.get("id", ""))[:16], str(d.get("name", ""))[:20]
                    kauf = name in ("kauf", "tipp")
                    if self._dauerfeuer(von, kauf):
                        continue
                    self._wege.append(max(0.0, alter))
                    ergebnis.append({"von": von, "name": name, "arg": str(d.get("arg", ""))[:40], "offen": bool(d.get("offen")),
                                     **({"d": x} if (x := _angaben(d.get("d"))) else {}), **({"t": zeit} if kauf else {})})
            except (TypeError, ValueError):
                continue

    def _dauerfeuer(self, handy: str, kauf: bool) -> bool:
        """Will dieses Handy gerade zu viel? Das bremst nie die anderen. Käufe und Verkäufe zählen für sich: Auch wer viel blättert, kann noch
        einen eintragen."""
        if len(self._fragezeiten) > 4 * MAX_ABOS:
            self._fragezeiten.clear()
        jetzt, zeiten = time.monotonic(), self._fragezeiten.setdefault((handy, kauf), deque(maxlen=FRAGEN_JE_MINUTE))
        if len(zeiten) == FRAGEN_JE_MINUTE and jetzt - zeiten[0] < 60:
            return True
        zeiten.append(jetzt)
        return False

    def _anmelden(self, d: dict, zeit: float, frisch: bool = True) -> str:
        """Rückgabe: Kennung des Handys. frisch=False: beim Start nachgelesen, das Handy wurde also schon begrüßt."""
        abo = d.get("abo") or {}
        if not push.gueltiges_abo(abo):
            self.log("App: ungültige Anmeldung ignoriert")
            return ""
        kennung = hashlib.sha256(abo["endpoint"].encode()).hexdigest()[:12]
        aus = [a for a in d.get("aus") or [] if a in ARTEN]
        if "news" in aus:  # eine ältere App hat diese Schalter noch nicht: Wer keine Nachrichten will, will auch das nicht
            aus += [a for a in ("trump", "wache") if a not in aus and a not in (d.get("kennt") or ())]
        with self._sperre:
            alt = self.abos.get(kennung)
            if zeit <= max((alt or {}).get("t", 0), self._weg.get(kennung, 0)):
                return ""  # überholt: Ein anderes Relay hatte schon etwas Neueres
            if alt is None and len(self.abos) >= MAX_ABOS:  # am längsten nicht geöffnet
                self.abos.pop(min(self.abos, key=lambda k: self.abos[k]["t"]))
            self.abos[kennung] = {"endpoint": abo["endpoint"], "p256dh": abo["p256dh"], "auth": abo["auth"], "aus": aus, "fokus": _fokus_aus(d),
                                  "waechter": _waechter_aus(d), "t": zeit}
            self._ohne_push.pop(str(d.get("vorher"))[:16], None)
        self.speichern()
        if alt is None:
            self.log(f"App: Handy angemeldet ({len(self.abos)} insgesamt)")
        if d.get("neu") and frisch:
            self._pool.submit(self.an_eines, kennung, Nachricht(
                "✅ Verbunden!\nAb jetzt kommen die Meldungen direkt in deine App – mit Kerzen-Chart zum Antippen.", "info"))
        return kennung

    # ------------------------------------------------------------ Versand
    def senden(self, n: Nachricht) -> int:
        """Push an alle angemeldeten Handys (gleichzeitig) und in den Verlauf. Rückgabe: erreichte Handys."""
        with self._sperre:
            ziele = [k for k, a in self.abos.items() if n.art not in a.get("aus", []) and k not in n.ohne] if not n.leise else []
        inhalt = push_inhalt(n, self.adresse) if ziele else b""
        verlauf = self._pool.submit(self.verlauf, [{**n.fuer_app(), **({"oh": sorted(n.ohne)} if n.ohne else {})}], n.id)
        pushes = [self._pool.submit(self._push, k, inhalt, n) for k in ziele]
        # Ein Handy mit Störung läuft nebenher weiter und hält die nächste Meldung an alle anderen nicht auf
        fertig, _ = wait([verlauf, *pushes], timeout=5)
        return sum(p.result() for p in pushes if p in fertig)

    def antworten(self, frage: dict, n: Nachricht) -> bool:
        """Antwort nur für das Handy, das gefragt hat: Ist die App offen, erscheint sie direkt darin, sonst als Push."""
        inhalt = [{**n.fuer_app(), "an": frage["von"], "fr": frage.get("name", "")}]
        ok = self._ueber_relays(inhalt) or self._ueber_ntfy(inhalt, n.id, wichtig=False)
        return ok if frage.get("offen") else self.an_eines(frage["von"], n) or ok

    def nur_an(self, kennung: str, n: Nachricht, immer: bool = False) -> bool:
        """Meldung zum eigenen Fokus oder zu einem eigenen Kauf: Push und Verlauf nur für dieses eine Handy. Ist diese Art dort abgeschaltet
        oder die Meldung leise, steht sie nur in der Liste. immer: auch dann als Push (Warnung vor dem Knock-out)."""
        verlauf = self._pool.submit(self.verlauf, [{**n.fuer_app(), "an": kennung}], n.id)
        with self._sperre:
            still = n.leise or (not immer and n.art in self.abos.get(kennung, {}).get("aus", []))
        return (not still and self.an_eines(kennung, n)) or verlauf.result()

    def an_eines(self, kennung: str, n: Nachricht) -> bool:
        """Push nur an ein einzelnes Handy."""
        with self._sperre:
            if kennung not in self.abos:
                return False
        return self._push(kennung, push_inhalt(n, self.adresse), n)

    def _push(self, kennung: str, inhalt: bytes, n: Nachricht) -> bool:
        with self._sperre:
            abo = self.abos.get(kennung)
        if abo is None:
            return False
        neu = time.time() - abo["t"] < NEU_S
        pausen = [1, 3, 8, 15, 30] if neu else [1, 3]  # gemessen: Google braucht bis zu 12 Sekunden
        while True:
            code, grund = push.push_senden(abo, inhalt, self.s, eilig=True, sitzung=self._sitzung)
            if 200 <= code < 300:
                return True
            if code == 413 and n.chart is not None:  # zu groß: ohne Chart noch einmal
                n = Nachricht(n.text, n.art, n.symbol, link=n.link, zeit=n.zeit)
                inhalt = push_inhalt(n, self.adresse)
                continue
            unbekannt = neu and code in (404, 410)  # das Handy hat sich gerade erst mit dieser Adresse gemeldet
            if not pausen or not (unbekannt or code in (0, 429) or code >= 500):
                break
            if unbekannt:
                self.log(f"App: Der Push-Dienst kennt das neue Handy noch nicht ({code} {grund}), gleich noch einmal")
            time.sleep(pausen.pop(0))
        if code in (404, 410):  # App gelöscht oder Mitteilungen abgeschaltet
            self._entfernen(kennung, time.time())
            self.log(f"App: ein Handy hat die Mitteilungen abgeschaltet und wurde entfernt ({code} {grund})")
        else:
            self.log(f"App-Push nicht angenommen: {code or 'keine Verbindung'} {grund}".rstrip())
        return False

    def verlauf(self, inhalte: list[dict], kennung: str) -> bool:
        """Verschlüsselt in den Datenkanal legen. Die App holt sich dort alles, was sie verpasst hat. Nimmt ntfy nichts mehr an, bekommt es
        wenigstens, wer die App gerade offen hat."""
        return self._ueber_ntfy(inhalte, kennung) or self._ueber_relays(inhalte)

    def _ueber_relays(self, inhalte: list[dict]) -> bool:
        with self._sperre:
            self._fach = (self._fach + 1) % FAECHER
            fach = f"antwort-{self._fach}"
        return self.rueckweg.ablegen(fach, push.b64(push.einpacken(inhalte, self.s.kanal, "daten")), ANTWORT_GUELTIG_S)

    def _ueber_ntfy(self, inhalte: list[dict], kennung: str, wichtig: bool = True) -> bool:
        teile = push.in_teile(push.einpacken(inhalte, self.s.kanal, "daten"), kennung)
        return all([self._in_den_kanal(self.s.thema_daten, teil, wichtig) for teil in teile])

    def _in_den_kanal(self, thema: str, text: str, wichtig: bool = True) -> bool:
        limit = notify.KONTINGENT
        if limit.leer or (not wichtig and limit.summe >= NTFY_FUER_DIE_APP):
            return False
        for versuch in range(2):
            try:
                r = requests.post(self.server, json={"topic": thema, "message": text, "priority": 1},
                                  headers={"Firebase": "no"}, timeout=15)
                if not (grund := limit.zaehlen(r, app=True)):
                    return True
                if limit.leer or r.status_code not in (429, 500, 502, 503, 504):
                    break
            except requests.RequestException as e:
                grund = type(e).__name__
            if not versuch:
                time.sleep(3)
        self.log(f"App-Datenkanal: {grund}")
        return False

    def gebraucht(self) -> bool:
        """Ist überhaupt ein Handy mit der App verbunden?"""
        return bool(self.abos) or time.time() - self.zuletzt_offen < OFFEN_S

    def kalender(self, daten: dict) -> bool:
        """Termine für die Kalender-Seite. Sie bleiben zwei Wochen auf den Relays liegen, sind also auch nachts und am Wochenende da."""
        return self._lange("kalender", daten)

    def statistik(self, daten: dict) -> bool:
        """Was die Sonntagsrechnung zu jeder Aktie gezählt hat (siehe statistik.py), ebenfalls zwei Wochen lang."""
        return self._lange("statistik", daten)

    def _lange(self, fach: str, daten: dict) -> bool:
        return self.rueckweg.ablegen(fach, push.b64(push.einpacken(daten, self.s.kanal, fach)), LANGE_GUELTIG_S)

    def stand(self, daten: dict) -> bool:
        """Momentaufnahme für die Startseite der App (offene Signale, Aktien, Marktlage). Muss in eine Nachricht
        passen: notfalls werden die kleinen Kursverläufe gröber oder fallen weg. „t“ in den Daten: von wann sie sind. Ist schon ein
        neuerer unterwegs, fällt dieser weg, sonst stünde ein gerade eingetragener Kauf auf dem Handy plötzlich wieder nicht mehr da."""
        self.gerade_geoeffnet = False
        with self._sperre:
            daten = {"a": "stand", "t": jetzt_genau(), "d": [k[:6] for k in self.abos], **daten}
            self._neuester_stand = max(self._neuester_stand, daten["t"])
        with self._stand_sperre:
            if daten["t"] < self._neuester_stand:
                return True
            for schritt in (1, 2, 4, 0):
                werte = [{**w, "m": w["m"][::-schritt][::-1] if schritt else []} for w in daten.get("w") or []]
                text = push.b64(push.einpacken({**daten, "w": werte}, self.s.kanal, "stand"))
                if len(text) <= STAND_GRENZE:
                    break
            schluss = bool(daten.get("aus"))  # der letzte vor Feierabend: Den sieht die App auch noch nach dem Wochenende
            ok = self.rueckweg.ablegen("stand", text, 4 * 86400 if schluss else OFFEN_S)
            if not ok or schluss or time.monotonic() - self._stand_ntfy > STAND_NTFY_S:
                self._stand_ntfy = time.monotonic()
                ok = self._in_den_kanal(self.s.thema_stand, text, wichtig=schluss) or ok
            return ok
