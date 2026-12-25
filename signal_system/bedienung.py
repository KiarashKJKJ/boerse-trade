"""Was jeder für sich selbst steuert: Aktien im Fokus und eigene Käufe.

Beides kommt aus der eigenen App und gilt nur für das Handy, auf dem es eingestellt ist. Niemand ändert damit etwas für die anderen.
Unter den ntfy-Meldungen stehen nur Knöpfe zum Nachsehen (knoepfe.py): Dort sehen alle dasselbe, deshalb lässt sich dort nichts umstellen.

Die Regeln für Kaufsignale sind für alle gleich. Ein eigener Fokus bringt mehr Meldungen zu diesen Aktien, keine anderen Signale.
"""
from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, datetime, timedelta
from typing import Callable

import requests

from . import eilnews, scheine, waechter
from .bilder import Linie
from .config import FOKUS_VORGABE, schwerpunkt
from .kalender import WOCHENTAG_KURZ
from .knoepfe import HOECHSTENS, Knopf, Tipp, tipp_aus
from .live_logik import handel_hinweis, handelstag, us_eroeffnung_berlin, us_schluss_berlin
from .nachricht import Nachricht
from .papierdepot import Papierdepot, PapierTrade
from .report import eur, pm_eur, pm_prozent
from .risk import zock_einstellungen, zock_plan
from .scheine import Schein
from .sofort import BERLIN, NEW_YORK, handelsphase

FRISCH = timedelta(minutes=10)         # Auf „Stand“ von heute Nacht wartet morgens niemand mehr
KO_NAHE = 0.25                         # Warnung, wenn nur noch ein Viertel des Abstands zum Knock-out übrig ist
WAECHTER_TAKT_S = 30                   # Außerhalb der US-Zeit gibt es wenige Kurse: So weit liegen die beiden auseinander, die der Gewinn-Wächter vergleicht
LAENGSTENS = timedelta(days=30)        # so lange bleibt ein eigener Kauf stehen, wenn ihn niemand austrägt
UNBEKANNT = timedelta(days=4)          # … und so lange auf einem Handy, das sich nicht mehr meldet
SCHEIN_MERKEN_S = 1800                 # Angaben zu einer ISIN ändern sich höchstens einmal am Tag
NUR_IN_DER_APP = ("fokus", "fokus-aus", "fokus-wahl", "drin", "hebel", "raus", "doch")   # Knöpfe unter ntfy-Meldungen von früher
# Wählt ein Handy einen eigenen Fokus, startet es mit dem, was bis eben für alle galt: Sonst kämen dieselben Schlagzeilen noch einmal
MITNEHMEN = ("boersenstart", "fokus_gezeigt", "titel_genannt", "kandidaten_genannt")

STAND, NEWS = Knopf("📊 Stand", "stand"), Knopf("📰 News", "news")


def _prozent(x: float) -> str:
    """0.0162 -> „1,6 %“ (Abstände ohne Vorzeichen, unter 1 % genauer)."""
    return f"{x * 100:.{2 if x < 0.00995 else 1}f}".replace(".", ",") + " %"


def _seit(zeit: str, jetzt: datetime) -> str:
    """„16:05“, „gestern 16:05“, „Mo 16:05“ oder „14.12.“"""
    t = datetime.fromisoformat(zeit).astimezone(BERLIN)
    tage = (jetzt.date() - t.date()).days
    return f"{t:%d.%m.}" if tage > 6 else {0: "", 1: "gestern "}.get(tage, f"{WOCHENTAG_KURZ[t.weekday()]} ") + f"{t:%H:%M}"


def _positiv(d: dict, k: str) -> float | None:
    v = d.get(k)
    return float(v) if isinstance(v, (int, float)) and v > 0 else None


class Bedienung:
    """Teil der LiveEngine. Nutzt deren cfg, zustand, depot, ticker, namen und senden()."""

    # ------------------------------------------------------------ Für wen gilt das gerade?
    @contextmanager
    def _nur_fuer(self, handy: str):
        """In diesem Abschnitt geht es um ein einzelnes Handy: Fokus, Käufe und senden() betreffen nur dieses. Leer: alle gemeinsam."""
        vorher, self._handy = self._handy, handy
        try:
            yield
        finally:
            self._handy = vorher

    def _fuer_jeden(self, schritt: Callable[[datetime], None], jetzt: datetime):
        """Einmal für alle gemeinsam, dann für jedes Handy mit eigenem Fokus. Ein Fehler bei einem hält die anderen nicht auf."""
        for handy in ["", *self._auswahl]:
            with self._nur_fuer(handy):
                self._ausfuehren((schritt,), jetzt)

    def _ohne_eigene(self, *auch: str) -> dict:
        """Zubehör für gemeinsame Meldungen zum Fokus: Handys mit eigener Auswahl bekommen stattdessen ihre eigene. auch: weitere, die sie nicht brauchen."""
        ohne = tuple(dict.fromkeys([*self._auswahl, *auch]))
        return {"ohne": ohne} if ohne and not self._handy else {}

    def _mit_kauf(self) -> list[str]:
        """Handys mit einem eigenen Kauf. Sie bekommen alle paar Minuten den Stand dazu, und ihre Aktien im Fokus stehen dort gleich mit drin."""
        return [h for h, drin in self.zustand.get("drin_app", {}).items() if drin] if self.app is not None else []

    def _merkzettel(self) -> dict:
        """Was zum Fokus schon gemeldet ist: gemeinsam für alle oder, bei eigener Auswahl, nur für das Handy, um das es gerade geht."""
        if self._handy not in self._auswahl:
            return self.zustand
        handys = self.zustand.setdefault("handys", {})
        if self._handy not in handys:
            handys[self._handy] = json.loads(json.dumps({k: self.zustand[k] for k in MITNEHMEN if k in self.zustand}))
        return handys[self._handy]

    # ------------------------------------------------------------ Knöpfe unter den ntfy-Meldungen: nur nachsehen
    def _knoepfe_fuer(self, n: Nachricht) -> list[Knopf]:
        """Bis zu drei Knöpfe. Bei Nachrichten steht davor noch „Artikel lesen“, dann fällt der letzte weg."""
        if n.art == "start" and (sp := schwerpunkt(self.cfg, self._jetzt.date())):  # Zwischenstand zu den Aktien im Fokus
            return ([Knopf(f"🔎 {self.namen[s]}", f"aktie {s}") for s in sp["symbole"]] + [STAND])[:HOECHSTENS]
        return [Knopf("🔎 Details", f"aktie {n.symbol}"), STAND] if n.symbol in self.namen else [STAND, NEWS]

    def _tipps(self, jetzt: datetime):
        """Was in ntfy angetippt wurde. Die Antwort sehen alle, aber ohne Ton: Es hat ja nur einer gefragt."""
        if self.mitleser is None:
            return
        for t in self.mitleser.neue():
            if t.aktie and t.aktie not in self.namen:
                continue
            frueher = t.name in NUR_IN_DER_APP
            zeit, kennung = datetime.fromtimestamp(t.zeit, jetzt.tzinfo), "alter Knopf" if frueher else f"{t.name} {t.aktie}".strip()
            if jetzt - zeit > FRISCH:
                self.log(f"Tipp {kennung}: zu alt ({zeit:%d.%m. %H:%M})")
                continue
            if (letzter := self._tipp_zeit.get(kennung)) and abs(zeit - letzter) < timedelta(seconds=3600 if frueher else 20):
                continue  # Tippen zwei kurz nacheinander dasselbe, genügt eine Antwort
            self._tipp_zeit[kennung] = zeit
            self.log(f"Tipp: {kennung}")
            try:
                self._tipp_ausfuehren(t, jetzt)
            except Exception as e:  # ein Tipp darf den Lauf nicht stören
                self.log(f"Tipp {kennung}: {type(e).__name__}: {e}")

    def _tipp_ausfuehren(self, t: Tipp, jetzt: datetime):
        if t.name == "stand":
            self.senden(self.jetzt_text(jetzt), art="antwort", liste=self._uebersicht(jetzt, "Stand jetzt"), nur_ntfy=True, leise=True, knoepfe=[NEWS])
        elif t.name == "news":
            self.senden(self.news_ueberblick_text(jetzt), art="antwort", nur_ntfy=True, leise=True, knoepfe=[STAND])
        elif t.name == "aktie" and t.aktie:
            self.senden(self.aktie_kurz_text(t.aktie, jetzt), art="antwort", symbol=t.aktie, nur_ntfy=True, leise=True, knoepfe=[STAND, NEWS],
                        chart=self._chart(t.aktie, jetzt, linien=self._ausloeser_linien(t.aktie, jetzt)))
        elif t.name in NUR_IN_DER_APP:
            self.senden("⭐ Fokus und „Bin drin“ gibt es jetzt nur noch in der eigenen App\n"
                        "Dort stellt das jeder für sich ein, und niemand ändert mehr etwas für die anderen. "
                        "Hier zeigen die Knöpfe Details, Stand und News.", art="antwort", nur_ntfy=True, leise=True)

    def _knoepfe_erklaeren(self, jetzt: datetime):
        """Einmalig, wenn das System zum ersten Mal läuft."""
        if self.mitleser is None or not self.mitleser.verbunden or self.zustand.get("knoepfe_erklaert"):
            return
        self.zustand["knoepfe_erklaert"] = jetzt.isoformat(timespec="minutes")
        self.senden("👆 Unter den Meldungen stehen Knöpfe\n"
                    "🔎 Details: alles zu dieser Aktie.\n📊 Stand: Markt, Kandidaten und offene Signale.\n📰 News: die wichtigsten Schlagzeilen.\n"
                    "Die Antwort kommt nach ein paar Sekunden als neue Meldung, Mo–Fr 6:30–22:20. "
                    "Fokus und eigene Käufe stellst du in der eigenen App ein, nur für dich.", art="info", nur_ntfy=True, knoepfe=[STAND, NEWS])

    # ------------------------------------------------------------ Fokus: gemeinsam (config.yaml) oder eigener je Handy
    def _schwerpunkt(self, jetzt: datetime) -> dict | None:
        """Aktien im Fokus des Handys, um das es gerade geht. Ohne eigene Auswahl gilt der gemeinsame Fokus."""
        return self._auswahl[self._handy] if self._handy in self._auswahl else schwerpunkt(self.cfg, jetzt.date())

    def _eigene_auswahl(self, jetzt: datetime) -> dict[str, dict | None]:
        """Handys, deren Fokus vom gemeinsamen abweicht -> ihr eigener, None = dort ist keine Aktie im Fokus."""
        if self.app is None:
            return {}
        sp = schwerpunkt(self.cfg, jetzt.date())
        alle, bis = (list(sp["symbole"]), str(sp.get("bis") or "")) if sp else ([], "")
        auswahl = {}
        for handy, f in self.app.fokus().items():
            aktien = [s for s in alle if f["weg"].get(s) != bis] + [s for s in f["dazu"] if s in self.namen and s not in alle]
            if aktien != alle:
                auswahl[handy] = self._fokus_fuer(aktien) if aktien else None
        return auswahl

    def _fokus_fuer(self, aktien: list[str]) -> dict:
        """Dieselben Einstellungen wie beim gemeinsamen Fokus, nur mit anderen Aktien."""
        eingestellt = {k: v for k, v in (self.cfg["live"].get("schwerpunkt") or {}).items() if k not in ("name", "zeichen")}
        sp = {**FOKUS_VORGABE, **eingestellt, "symbole": aktien, "wichtig": aktien}
        return sp if set(aktien) & set(eilnews._CHIPFIRMEN) else {**sp, "index": {}}  # zu Tesla passt kein Chip-Index

    def _fokus_anwenden(self, jetzt: datetime) -> None:
        """Vor jedem Durchlauf und nach jeder Änderung in der App: Wer hat welche Aktien im Fokus? Zu allen davon kommen Nachrichten schneller."""
        self._jetzt, self._auswahl = jetzt, self._eigene_auswahl(jetzt)
        if self.app is not None and self.zustand.get("handys"):
            self.zustand["handys"] = {h: z for h, z in self.zustand["handys"].items() if h in self._auswahl}
        wunsch = sorted({s for sp in self._auswahl.values() if sp for s in sp["symbole"]})
        if self.ticker is not None and wunsch != self._fokus_takte:
            self._fokus_takte = wunsch
            self.ticker.takte_anpassen(self.cfg, wunsch)

    def _fokus_meldungen(self, jetzt: datetime):
        self._fuer_jeden(self._fokus_zugang, jetzt)
        self._fuer_jeden(self._boersenstart, jetzt)

    # ------------------------------------------------------------ Eigene Käufe eintragen
    def _drin(self) -> dict[str, dict]:
        """Aktie -> {trade, letzte (Meldung), gemeldet, signal (Ziel und Stop vom Kaufsignal?), q (wann auf dem Handy angetippt, die Quittung für
        die App), gefragt und gewarnt (an welchem Tag), dazu der Merkzettel des Gewinn-Wächters (waechter.py)}"""
        return self.zustand.setdefault("drin_app", {}).setdefault(self._handy, {})

    def _umziehen(self, alt: str, neu: str) -> None:
        """Dasselbe Handy mit neuer Kennung (Mitteilungen aus- und wieder eingeschaltet): Seine Käufe ziehen mit."""
        for topf in ("drin_app", "handys"):
            alle = self.zustand.get(topf) or {}
            if x := alle.pop(alt, None):
                alle[neu] = {**x, **alle.get(neu, {})}

    def _aus_der_app(self, name: str, arg: str, d: dict, jetzt: datetime, zeit: float = 0.0) -> str:
        """Eigener Kauf oder Verkauf. zeit: wann er auf dem Handy angetippt wurde. Rückgabe: was nicht geht. Dass es geklappt hat, zeigt der
        frische Stand. Bleibt der aus, schickt die App dasselbe noch einmal: Dann ist hier nichts mehr zu tun."""
        t = tipp_aus(arg if name == "tipp" else f"drin {arg}")
        nochmal = bool(t and zeit) and 0 <= self._gebucht.get((self._handy, t.aktie), 0.0) - zeit < 60  # oder ein älterer Tipp, der erst jetzt ankommt
        self.log("Aus der App: eigener Kauf" + (" (noch einmal geschickt)" if nochmal else ""))  # das Protokoll auf GitHub ist öffentlich
        if nochmal:
            return ""
        if t and t.name == "drin" and t.aktie in self.namen and t.zusatz in ("LONG", "SHORT"):
            if problem := self._kauf_eintragen(t.aktie, t.zusatz, d, jetzt):
                return problem
            self._drin()[t.aktie]["q"] = zeit
        elif t and t.name == "raus":
            self._drin().pop(t.aktie, None)
        else:
            return "🔄 Bitte die App neu laden\nSchließe sie einmal ganz und öffne sie wieder: Fokus und Käufe gelten jetzt nur noch auf deinem Handy."
        self._gebucht[self._handy, t.aktie] = zeit
        return ""

    def _kauf_eintragen(self, sym: str, richtung: str, d: dict, jetzt: datetime) -> str:
        """„Ich bin drin“, mit eigenen Zahlen oder ohne (dann gilt der Plan vom Kaufsignal). Rückgabe: was nicht stimmt, leer = notiert.
        d: e Kurs der Aktie beim Kauf, ko Knock-out, b Basispreis, h Hebel, g Einsatz in Euro. Alles darf fehlen."""
        name, w, x, alt = self.namen[sym], self._waehrung(sym), self._tagesbewegung(sym, jetzt), self._drin().get(sym)
        e, ko, basis, hebel, einsatz = (_positiv(d, k) for k in ("e", "ko", "b", "h", "g"))
        lang, vz = richtung == "LONG", 1 if richtung == "LONG" else -1
        if alt and alt["trade"]["richtung"] != richtung:
            alt = None  # gedreht: ein neuer Kauf
        if alt and not (e or ko or basis or hebel):
            return ""   # noch einmal „Bin drin“ getippt
        kurs = x[0] if x else e
        if kurs is None:
            return f"🤷 Zu {name} habe ich gerade keinen Kurs\nVersuche es in ein, zwei Minuten noch einmal."
        e, ko = e or kurs, ko or basis
        if not all(v is None or 0.2 < v / kurs < 5 for v in (e, ko, basis)):
            return (f"🤔 Das passt nicht zu {name}\nDie Aktie steht gerade bei {eur(kurs, symbol=w)}. Knock-out und Kurs beim Kauf sind Kurse der Aktie "
                    "in Dollar, nicht der Preis deines Scheins.")
        if (hebel and not 1 <= hebel <= 1000) or (einsatz and not 1 <= einsatz <= 100_000):
            return "🤔 Da stimmt eine Zahl nicht\nDer Hebel liegt zwischen 1 und 1.000, der Einsatz zwischen 1 und 100.000 €."
        if ko and vz * (e - ko) <= 0:
            return "↔️ Der Knock-out liegt auf der falschen Seite\nBei Long liegt er unter dem Kurs beim Kauf, bei Short darüber."
        if ko and vz * (kurs - ko) <= 0:
            return (f"💥 {name} steht bei {eur(kurs, symbol=w)}, also schon {'unter' if lang else 'über'} diesem Knock-out ({eur(ko, symbol=w)})\n"
                    "Dann ist der Schein wahrscheinlich ausgeknockt. Schau in Trade Republic nach.")
        if basis and vz * (ko - basis) < 0:
            basis = None  # beim Long liegt der Basispreis nie über dem Knock-out
        t, signal = self._eigener_plan(sym, richtung, kurs, e, ko, basis, hebel, jetzt)
        t.einsatz = einsatz or (alt["trade"]["einsatz"] if alt else t.einsatz)
        if alt:
            t.zeit = alt["trade"]["zeit"]
        # Ist der Kurs beim Eintragen schon über das Ziel hinaus, braucht es dazu keinen Alarm mehr
        schon = [n for n, da in (("ziel", vz * (kurs - t.ziel) >= 0), ("stop", vz * (kurs - t.stop) <= 0)) if da]
        self._drin()[sym] = {"trade": asdict(t), "letzte": jetzt.isoformat(), "gemeldet": schon, "signal": signal, **waechter.anfang(t, kurs, jetzt, alt)}
        return ""

    def _eigener_plan(self, sym: str, richtung: str, kurs: float, e: float, ko: float | None, basis: float | None, hebel: float | None,
                      jetzt: datetime) -> tuple[PapierTrade, bool]:
        """(Kauf mit Ziel und Stop, kommen sie vom offenen Kaufsignal?). Eigene Zahlen gehen immer vor."""
        vz, s = 1 if richtung == "LONG" else -1, self.depot.offen_fuer(sym)
        if s and (s.richtung != richtung or not s.ko or vz * (kurs - s.stop) <= 0 or vz * (e - s.ko) <= 0):
            s = None  # anderes Signal, oder der Kurs ist schon am Stop vorbei
        if ko is None and (s is None or hebel):
            return self._drin_plan(sym, richtung, e, jetzt, hebel), False
        ko = ko or s.ko
        if s and vz * (s.stop - ko) <= 0:
            s = None  # dein Schein ist vorher ausgeknockt
        h = hebel or e / abs(e - (basis or ko))
        halb = 0.5 / h  # so weit läuft die Aktie, bis der Schein 50 % mehr oder weniger wert ist
        stop = s.stop if s else e * (1 - vz * min(halb, 0.5 * abs(1 - ko / e)))
        ziel = s.ziel if s else e * (1 + vz * halb)
        return PapierTrade(id=f"du-{sym}", symbol=sym, name=self.namen[sym], richtung=richtung, region="US", waehrung=self._waehrung(sym),
                           einstieg=round(e, 4), zeit=jetzt.isoformat(timespec="seconds"), hebel=round(h, 2), ko=round(ko, 4), stop=round(stop, 4),
                           stop_start=round(stop, 4), ziel=round(ziel, 4), einsatz=float(zock_einstellungen(self.cfg).get("einsatz_eur", 50)),
                           haltetage=0), s is not None

    def _drin_plan(self, sym: str, richtung: str, kurs: float, jetzt: datetime, hebel: float | None = None) -> PapierTrade:
        """Ohne eigene Angabe der Hebel, den auch ein Kaufsignal nehmen würde."""
        z = zock_einstellungen(self.cfg)
        p = zock_plan(richtung == "LONG", kurs, self._atr(sym, jetzt), {**self.cfg, "live": {**self.cfg["live"], "zock": {**z, "hebel": [hebel]}}} if hebel else self.cfg)
        return PapierTrade(id=f"du-{sym}", symbol=sym, name=self.namen[sym], richtung=richtung, region="US", waehrung=self._waehrung(sym),
                           einstieg=round(kurs, 4), zeit=jetzt.isoformat(timespec="seconds"), hebel=float(p["hebel"]), ko=round(p["ko"], 4),
                           stop=round(p["stop"], 4), stop_start=round(p["stop"], 4), ziel=round(p["ziel"], 4), einsatz=p["einsatz"], haltetage=0)

    def _gewinn(self, t: PapierTrade, jetzt: datetime) -> Callable[[float], float]:
        """Kurs der Aktie -> was der Schein dann bringt, nach Spread und Haltekosten."""
        return lambda kurs: Papierdepot.rendite(t, kurs, jetzt, self.cfg)

    def _drin_takt(self) -> float:
        return float(self.cfg["live"].get("fokus_intervall_minuten", 5))

    def _drin_chart(self, t: PapierTrade, jetzt: datetime):
        return self._chart(t.symbol, jetzt, linien=[Linie(t.einstieg, "Einstieg", "kauf"), Linie(t.ziel, "Ziel", "ziel"), Linie(t.stop, "Stop", "stop")]
                           + ([Linie(t.ko, "KO", "ko")] if t.ko else []))

    def _drin_senden(self, text: str, t: PapierTrade, jetzt: datetime, vorbei: bool = False) -> None:
        """Ein Alarm zum eigenen Kauf, auch wenn Alarme auf dem Handy abgeschaltet sind. vorbei: Es gibt nichts mehr zu verkaufen."""
        if not vorbei and (hinweis := handel_hinweis(jetzt)):  # „Jetzt verkaufen“ geht dann vielleicht gar nicht
            text += f"\n{hinweis}"
        self.senden(text, art="alarm", symbol=t.symbol, chart=self._drin_chart(t, jetzt), immer=True)

    # ------------------------------------------------------------ … und was dazu gemeldet wird
    def _eigene_positionen(self, jetzt: datetime):
        """Zu jedem eigenen Kauf: Stände und Warnungen, nur an das Handy, auf dem er eingetragen ist."""
        if self.app is None or not (alle := self.zustand.get("drin_app")):
            return
        weg = self.zustand.setdefault("unbekannt", {})
        for handy in list(alle):
            if self.app.kennt(handy):
                weg.pop(handy, None)
                with self._nur_fuer(handy):
                    self._ausfuehren((self._positionen_pruefen,), jetzt)
            elif jetzt - datetime.fromisoformat(weg.setdefault(handy, jetzt.isoformat())) > UNBEKANNT:
                alle.pop(handy)
        self.zustand["drin_app"] = alle = {h: drin for h, drin in alle.items() if drin}
        self.zustand["unbekannt"] = {h: seit for h, seit in weg.items() if h in alle}

    def _positionen_pruefen(self, jetzt: datetime):
        drin = self._drin()
        if handelsphase(jetzt) == "offen":
            self._staende_melden(drin, jetzt)
        elif 8 <= jetzt.hour < 22 and handelstag("US", jetzt.astimezone(NEW_YORK).date()):  # dann handelt auch Trade Republic die Scheine
            for sym in [s for s, d in drin.items() if jetzt - datetime.fromisoformat(d["trade"]["zeit"]) > LAENGSTENS]:
                drin.pop(sym)
                self.senden(f"🗂 {self.namen[sym]}: Dein Kauf ist nach {LAENGSTENS.days} Tagen ausgetragen\nHältst du den Schein noch? Dann trage ihn in der App "
                            "neu ein. Der Knock-out hat sich inzwischen verschoben.", art="info", symbol=sym, immer=True)
            self._ausser_der_zeit(drin, jetzt)

    def _ausser_der_zeit(self, drin: dict[str, dict], jetzt: datetime):
        """Vor dem US-Start (und an kurzen Tagen danach): einmal am Tag nachfragen, ob du noch drin bist, und höchstens einmal warnen.
        Für den Knock-out zählt bei US-Aktien meist nur die Zeit, in der die US-Börse offen hat. Ausgetragen wird hier deshalb nichts."""
        heute, auf = jetzt.date().isoformat(), us_eroeffnung_berlin(jetzt)
        wann = f"um {auf:%H:%M}" if jetzt < auf else "am nächsten Handelstag"
        fragen = []
        for sym, d in drin.items():
            t, x = PapierTrade(**d["trade"]), self._ausserboerslich(sym)
            kurs = x["kurs"] if x and x["frisch"] else None
            r = Papierdepot.rendite(t, kurs, jetzt, self.cfg) if kurs else 0.0
            uebrig = t.vz * (kurs - t.ko) / abs(t.einstieg - t.ko) if kurs and t.ko and t.ko != t.einstieg else 1.0
            marken = f"Kurs {eur(kurs, symbol=t.waehrung)} · Knock-out etwa {eur(t.ko, symbol=t.waehrung)}" if kurs and t.ko else ""
            hoch = waechter.nachsehen(d, t, kurs, self.app.waechter(self._handy), jetzt, self._gewinn(t, jetzt), WAECHTER_TAKT_S) if kurs else None
            if uebrig <= KO_NAHE and d.get("gewarnt") != heute:
                d["gewarnt"] = d["gefragt"] = heute
                self.senden(f"⚠️ {t.name} steht schon {'unter' if t.vz > 0 else 'über'} deinem Knock-out\n{marken}\nMeist zählt dafür nur die US-Handelszeit: Steht die Aktie {wann} "
                            "zum US-Start auch dort, ist der Einsatz weg. Schau in Trade Republic nach, was der Schein noch wert ist." if uebrig <= 0 else
                            f"⚠️ {t.name}: nur noch {_prozent(abs(kurs / t.ko - 1))} bis zum Knock-out\nca. {pm_prozent(r, 0)} ({pm_eur(t.einsatz * r)}) · {marken}\n"
                            f"Steht die Aktie {wann} zum US-Start jenseits davon, ist der ganze Einsatz weg.",
                            art="alarm", symbol=sym, chart=self._drin_chart(t, jetzt), immer=True)
            elif hoch is not None:
                d["gefragt"] = heute
                self._drin_senden(waechter.text(t, kurs, hoch, self._gewinn(t, jetzt)), t, jetzt)
            elif jetzt < auf and not t.zeit.startswith(heute) and d.get("gefragt") != heute:
                d["gefragt"] = heute
                fragen.append((sym, "\n".join([
                    f"{t.name} {t.richtung.title()} seit {_seit(t.zeit, jetzt)}" + (f": ca. {pm_prozent(r, 0)} ({pm_eur(t.einsatz * r)})" if kurs else ""),
                    *([f"{marken} (noch {_prozent(abs(kurs / t.ko - 1))})"] if marken else [])])))
            if d.get("gefragt") == heute:  # neuer Tag: Vor dem Knock-out warne ich wieder
                d["gemeldet"] = [x for x in d["gemeldet"] if x in ("ziel", "stop") or heute in x]
        if fragen:
            self.senden("💼 Noch drin?\n" + "\n\n".join(text for _, text in fragen) + f"\n\nAb {auf:%H:%M} kommt wieder alle {self._drin_takt():g} Minuten dein "
                        "Stand. Schon verkauft? Dann tippe in der App bei der Aktie auf „❌ Bin raus“.", art="info", symbol=fragen[0][0], immer=True)

    def _staende_melden(self, drin: dict[str, dict], jetzt: datetime):
        """Während die US-Börse offen hat: alle paar Minuten der Stand, dazwischen sofort eine Meldung am Ziel, am Stop und nahe am Knock-out."""
        faellig, staende = [], {}
        schluss, heute = us_schluss_berlin(jetzt), jetzt.date().isoformat()
        for sym, d in list(drin.items()):
            if (ik := self._intraday(sym, jetzt)) is None or jetzt < us_eroeffnung_berlin(jetzt) + timedelta(seconds=30):
                continue  # noch kein sicherer Kurs von heute: Der vorbörsliche zählt für den Knock-out nicht
            t, kurs = PapierTrade(**d["trade"]), ik["kurs"]
            if d["signal"] and (s := self.depot.offen_fuer(sym)) and s.richtung == t.richtung:
                t.stop = s.stop  # wird bei Gewinn nachgezogen
            elif d["signal"]:  # Die Verkaufsmeldung ist raus, aber du bist noch drin: ab hier selbst auf Ziel und Stop achten
                d["signal"] = False
                d["gemeldet"] += [n for n, da in (("ziel", t.vz * (kurs - t.ziel) >= 0), ("stop", t.vz * (kurs - t.stop) <= 0)) if da]
                if "ziel" not in d["gemeldet"]:  # Am Ziel passt er weiter auf: Von dort kann der Kurs noch zurückfallen
                    waechter.abhaken(d)
            if self._drin_alarm(sym, d, t, kurs, jetzt):
                continue
            staende[sym] = self._drin_stand(t, kurs, jetzt)
            hoch, grenze = waechter.lage(d, t, self._gewinn(t, jetzt))
            if grenze is not None:
                staende[sym].append(f"🔔 Höchststand {pm_prozent(hoch, 0)}. Der Wächter klingelt bei {eur(grenze, symbol=t.waehrung)}.")
            if schluss and schluss - jetzt <= timedelta(minutes=15) and f"schluss {heute}" not in d["gemeldet"]:
                d["gemeldet"].append(f"schluss {heute}")
                staende[sym].append(f"⏰ Um {schluss:%H:%M} schließt die US-Börse. Über Nacht kann der Kurs über den Knock-out springen, ohne dass du noch "
                                    "verkaufen kannst. Bleibst du drin, melde ich mich am nächsten Handelstag wieder.")
                faellig.append(sym)
            elif not d["letzte"] or jetzt >= datetime.fromisoformat(d["letzte"]) + timedelta(minutes=self._drin_takt(), seconds=-5):
                faellig.append(sym)
        if not faellig:
            return
        for sym in staende:  # Ist eine fällig, kommen alle zusammen: eine Meldung statt zwei
            drin[sym]["letzte"] = jetzt.isoformat()
        reihe = faellig + [s for s in staende if s not in faellig]
        self.senden("\n\n".join(["\n".join(staende[s]) for s in reihe] + self._fokus_kurz(jetzt, ohne=drin)), art="info", symbol=reihe[0],
                    chart=self._drin_chart(PapierTrade(**drin[reihe[0]]["trade"]), jetzt), immer=True)

    def _fokus_kurz(self, jetzt: datetime, ohne: dict) -> list[str]:
        """„⭐ Meta 641,10 $ (+1,1 %)“: die übrigen Aktien im Fokus. Einen eigenen Zwischenstand dazu gibt es dann nicht (siehe _boersenstart)."""
        aktien = [s for s in (self._schwerpunkt(jetzt) or {"symbole": []})["symbole"] if s not in ohne][:3]
        z = [f"{self.namen.get(s, s)} {eur(x[0], symbol=self._waehrung(s))} ({pm_prozent(x[1])})" for s in aktien if (x := self._tagesbewegung(s, jetzt))]
        return ["⭐ " + " · ".join(z)] if z else []

    def _drin_alarm(self, sym: str, d: dict, t: PapierTrade, kurs: float, jetzt: datetime) -> bool:
        """Was nicht bis zum nächsten Stand warten kann. Ziel und Stop meldet beim Kaufsignal schon die Verkaufsmeldung."""
        w, name, r = t.waehrung, f"{t.name} {t.richtung.title()}", Papierdepot.rendite(t, kurs, jetzt, self.cfg)
        uebrig = t.vz * (kurs - t.ko) / abs(t.einstieg - t.ko) if t.ko and t.ko != t.einstieg else 1.0
        gewinn_bei = self._gewinn(t, jetzt)
        hoch = waechter.nachsehen(d, t, kurs, self.app.waechter(self._handy), jetzt, gewinn_bei)  # Kommt gleichzeitig etwas Dringenderes, reicht diese eine Meldung
        gewinn = f"ca. {pm_prozent(r, 0)} ({pm_eur(t.einsatz * r)})"
        if uebrig <= 0:
            self._drin().pop(sym)
            text = (f"💥 {name}: Knock-out-Marke {eur(t.ko, symbol=w)} erreicht\nLiegt deine Schwelle dort, ist der Einsatz weg. "
                    "Schau in Trade Republic nach. Bist du noch drin, liegt sie weiter weg: Dann trage den Kauf neu ein, hier ist er jetzt ausgetragen.")
        elif uebrig <= KO_NAHE and "ko" not in d["gemeldet"]:
            d["gemeldet"] += ["ko", "stop"]
            text = (f"⚠️ {name}: nur noch {_prozent(abs(kurs / t.ko - 1))} bis zum Knock-out\n{gewinn[0].upper() + gewinn[1:]} · Kurs {eur(kurs, symbol=w)} · "
                    f"Knock-out etwa {eur(t.ko, symbol=w)}\nBeim Knock-out ist der ganze Einsatz weg. Jetzt verkaufen rettet den Rest.")
        elif not d["signal"] and t.vz * (kurs - t.ziel) >= 0 and "ziel" not in d["gemeldet"]:
            d["gemeldet"].append("ziel")
            text = f"🎯 {name}: Ziel erreicht, {gewinn}\nKurs {eur(kurs, symbol=w)}. Jetzt verkaufen sichert den Gewinn."
        elif not d["signal"] and t.vz * (kurs - t.stop) <= 0 and "stop" not in d["gemeldet"]:
            d["gemeldet"].append("stop")
            text = (f"🛑 {name}: Stop erreicht, {gewinn}\nKurs {eur(kurs, symbol=w)}. Nach deinem Plan jetzt verkaufen. "
                    f"Bis zum Knock-out sind es noch {_prozent(abs(kurs / t.ko - 1))}.")
        elif hoch is not None:
            text = waechter.text(t, kurs, hoch, gewinn_bei)
        else:
            return False
        d["letzte"] = jetzt.isoformat()
        self._drin_senden(text, t, jetzt, vorbei=uebrig <= 0)
        return True

    def _drin_stand(self, t: PapierTrade, kurs: float, jetzt: datetime) -> list[str]:
        w, r, zum_ziel = t.waehrung, Papierdepot.rendite(t, kurs, jetzt, self.cfg), t.vz * (t.ziel / kurs - 1)
        z = [f"💼 {t.name} {t.richtung.title()}: ca. {pm_prozent(r, 0)} ({pm_eur(t.einsatz * r)}) seit {_seit(t.zeit, jetzt)}",
             f"Kurs {eur(kurs, symbol=w)} · Einstieg {eur(t.einstieg, symbol=w)} · {t.hebel:.0f}x",
             f"🎯 Ziel {eur(t.ziel, symbol=w)}: " + (f"noch {_prozent(zum_ziel)}" if zum_ziel > 0 else "erreicht")
             + (f" · 💥 Knock-out etwa {eur(t.ko, symbol=w)}: noch {_prozent(abs(kurs / t.ko - 1))}" if t.ko else "")]
        if t.vz * (kurs - t.stop) <= 0:
            z.append(f"🛑 Der Kurs steht {'unter' if t.vz > 0 else 'über'} dem Stop ({eur(t.stop, symbol=w)}): Nach dem Plan wäre schon verkauft.")
        elif ik := self._intraday(t.symbol, jetzt):
            fuer = [t.vz * (ik["kurs"] - ik["vwap"]) > 0, t.vz * (ik["ema9"] - ik["ema21"]) > 0]
            z.append("✅ Kurs und Trend laufen für dich." if all(fuer) else "➖ Gerade keine klare Richtung." if any(fuer) else "⚠️ Kurs und Trend laufen gegen dich.")
        return z

    def _drin_kurz(self, jetzt: datetime, symbol: str = "") -> list[str]:
        """„✅ Bei dir: Nvidia Long seit 16:05, ca. +18 % (+9 €)“ für „Stand jetzt“ und die Details zur Aktie, nur auf dem eigenen Handy."""
        z = []
        for sym, d in (self.zustand.get("drin_app", {}).get(self._handy, {}) if self._handy else {}).items():
            if (not symbol or sym == symbol) and (x := self._tagesbewegung(sym, jetzt)):
                t = PapierTrade(**d["trade"])
                r = Papierdepot.rendite(t, x[0], jetzt, self.cfg)
                z.append(f"✅ Bei dir: {t.name} {t.richtung.title()} seit {_seit(t.zeit, jetzt)}, ca. {pm_prozent(r, 0)} ({pm_eur(t.einsatz * r)})")
        return z

    # ------------------------------------------------------------ Schein zu einer ISIN
    def _schein_frage(self, f: dict, jetzt: datetime) -> None:
        """„NVDA DE000…“ aus der App: Richtung, Knock-out und Basispreis heraussuchen und nur diesem Handy antworten. Das dauert ein paar Sekunden
        und läuft deshalb nebenher. Die ISIN und Fehlermeldungen, in denen sie steckt, gehören nie ins Protokoll."""
        sym, _, eingabe = f["arg"].strip().upper().partition(" ")
        if sym not in self.namen:
            return
        kurse = {s: x[0] for s in self.namen if (x := self._tagesbewegung(s, jetzt))}

        def suchen():
            try:
                isin = scheine.isin_aus(eingabe)
                text, daten = self._schein_text(sym, self._schein_suchen(isin, jetzt) if isin else "ungueltig", kurse, jetzt.date())
                self.app.antworten(f, Nachricht(text, "antwort", sym, daten={"i": isin, **daten}))
            except Exception as e:
                self.log(f"Schein nachschlagen: {type(e).__name__}")

        self._schein_pool.submit(suchen)

    def _schein_suchen(self, isin: str, jetzt: datetime) -> Schein | str:
        """Der Schein oder warum es nicht geklappt hat. Fragen zwei nach demselben oder tippt einer noch einmal, reicht die erste Antwort."""
        with self._schein_sperren.setdefault(isin, threading.Lock()):  # läuft die Suche danach schon, auf sie warten
            beginn, alt = time.monotonic(), self._scheine.get(isin)
            if alt and beginn - alt[0] < (SCHEIN_MERKEN_S if isinstance(alt[1], Schein) else 120):
                return alt[1]
            try:
                gefunden: Schein | str = scheine.nachschlagen(isin, jetzt)
            except scheine.Beendet:
                gefunden = "beendet"
            except scheine.NichtGefunden:
                gefunden = "unbekannt"
            except (requests.RequestException, ValueError, KeyError) as e:
                self.log(f"Schein nachgeschlagen: keine Antwort ({type(e).__name__})")
                return "stumm"
            self._scheine[isin] = (beginn, gefunden)
        da = isinstance(gefunden, Schein)
        self.log(f"Schein nachgeschlagen: {f'gefunden ({gefunden.haus})' if da else gefunden}, {time.monotonic() - beginn:.0f} s")
        return gefunden

    def _aktie_zum_schein(self, s: Schein) -> str:
        """Auf welche der beobachteten Aktien er sich bezieht, leer = auf keine."""
        if s.basis_isin:
            return next((a["symbol"] for a in self.cfg["watchlist"] if a.get("isin") == s.basis_isin), "")
        treffer = [a for a in self.cfg["watchlist"] if eilnews.nennt(s.name, a)]  # Der Herausgeber nennt nur den Namen
        return treffer[0]["symbol"] if len(treffer) == 1 else ""

    def _schein_text(self, sym: str, s: Schein | str, kurse: dict[str, float], heute: date) -> tuple[str, dict]:
        """(Antwort in Worten, Zahlen für das Formular). „f“ in den Zahlen heißt: Damit lässt sich kein Kauf ausfüllen."""
        selbst = "Den Knock-out kannst du auch selbst eintippen, er steht in Trade Republic beim Schein."
        if isinstance(s, str):
            return {"ungueltig": "🤔 Das ist keine gültige ISIN\nSie hat 12 Zeichen und steht in Trade Republic auf der Seite des Scheins.",
                    "beendet": "💥 Diesen Schein gibt es nicht mehr\nEr ist ausgeknockt, abgelaufen oder gekündigt.",
                    "unbekannt": f"🤷 Zu dieser ISIN finde ich keinen Knock-out-Schein\nPrüfe die Nummer noch einmal. {selbst}",
                    "stumm": f"⏳ Der Herausgeber antwortet gerade nicht\nVersuche es gleich noch einmal. {selbst}"}[s], {"f": s}
        aktie = self._aktie_zum_schein(s)
        if not aktie:
            return f"🤷 Dieser Schein gehört zu {s.name[:60] or 'einer anderen Aktie'}\nDazu habe ich keine Kurse und kann ihn nicht verfolgen.", {"f": "fremd"}
        name, w = self.namen[aktie], self._waehrung(aktie)
        if s.waehrung not in ("", "USD"):
            return f"🤔 Dieser Schein rechnet in {s.waehrung}\nZu {name} habe ich nur Kurse in Dollar. Deshalb kann ich ihn nicht verfolgen.", {"f": "waehrung"}
        lang, kurs = s.richtung == "LONG", kurse.get(aktie)
        if kurs and (kurs <= s.ko if lang else kurs >= s.ko):
            return (f"💥 Dieser Schein ist wahrscheinlich ausgeknockt\n{name} steht bei {eur(kurs, symbol=w)}, der Knock-out liegt bei {eur(s.ko, symbol=w)}. "
                    "Schau in Trade Republic nach.", {"f": "weg"})
        hinweis = [f"Er gehört zu {name}, nicht zu {self.namen[sym]}."] if aktie != sym else []
        if s.unsicher:
            hinweis.append("Ich kenne nur den Basispreis. Bei Mini-Futures liegt der Knock-out ein Stück davor: Bitte mit Trade Republic vergleichen.")
        elif not scheine.von_heute(s, heute):
            hinweis.append((f"Werte vom {s.stand:%d.%m.}" if s.stand else "Die Werte sind vielleicht nicht von heute")
                           + (", aus dem Wertpapierregister der EU (ESMA)" if s.register else "")
                           + ": Der Knock-out verschiebt sich jeden Tag ein wenig. Bitte mit Trade Republic vergleichen.")
        return "\n".join([f"✅ {name} {s.richtung.title()}" + (f" von {s.haus}" if s.haus else ""), *hinweis]), {
            "s": aktie, "r": s.richtung, "ko": round(s.ko, 4), "b": round(s.basis, 4), "hs": s.haus}
