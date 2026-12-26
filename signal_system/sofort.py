"""Alles, was sofort kommen soll: Kurssprünge, Eilmeldungen mit Kursreaktion, Fragen aus der App.

Gehört zur LiveEngine (live_engine.py) und läuft dort alle paar Sekunden. Grundregel für Nachrichten:
Nur wirklich große Meldungen gehen sofort raus. Alles andere erst, wenn der Kurs darauf reagiert –
sonst wäre es nur Lärm.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from . import eilnews, intraday, konjunktur, notify, statistik, stimmung, trumpeffekt, warum
from .alarme import Sprung, bestaetigt, finde_sprung, reaktion, sprung_schwelle
from .app_kalender import kalender_daten
from .app_kanal import jetzt_genau
from .bilder import Linie, Marke
from .config import ordner, schwerpunkt
from .data import KeineDaten
from .intraday import lade_intraday
from .kurse import lade_alle
from .live_logik import boersenschluss, einstiegsfenster, fehlt_kurz, handelstag, markt_offen, us_handelstag, us_lage
from .nachricht import Chart, Nachricht
from .papierdepot import Papierdepot, PapierTrade
from .report import eur, pm_eur, pm_prozent
from .risk import zock_haupt, zock_plan
from .trump import Beitrag, zitat

BERLIN, NEW_YORK = ZoneInfo("Europe/Berlin"), ZoneInfo("America/New_York")
INDIZES = {"^IXIC", "^GSPC", "QQQ", "SPY"}  # schwanken deutlich weniger als einzelne Aktien
RAHMEN = (15, 60, 1440)  # weitere Kerzenlängen in Minuten für den großen Chart der App (5 kommt mit der Antwort, 1 erst auf Wunsch)
OHNE_ERWARTUNG = ("Nachricht", "Kurs bewegt sich")  # hier ist offen, ob die Meldung gut oder schlecht ist


def vor_minuten(zeit: datetime, jetzt: datetime) -> str:
    m = round((jetzt - zeit).total_seconds() / 60)
    return "gerade eben" if m < 1 else f"vor {m} Min" if m < 90 else f"um {zeit.astimezone(BERLIN):%H:%M}"


def handelsphase(jetzt: datetime) -> str:
    """vor (ab 4 Uhr New York), offen, nach (bis 20 Uhr New York) oder zu."""
    ny = jetzt.astimezone(NEW_YORK)
    if not handelstag("US", ny.date()):
        return "zu"
    if markt_offen("US", jetzt):
        return "offen"
    uhr, zu = ny.hour * 60 + ny.minute, boersenschluss("US", ny.date())
    schluss = zu.hour * 60 + zu.minute
    return "vor" if 4 * 60 <= uhr < 9 * 60 + 30 else "nach" if schluss <= uhr < schluss + 4 * 60 else "zu"


def _schlagzeile_mit_quelle(m, jetzt: datetime) -> str:
    """„Fed signals pause“ (Reuters, vor 3 Min). Beiträge von Trump stehen dort mit ihrer deutschen Überschrift."""
    return f"{m.merktext if isinstance(m, Beitrag) else f'„{m.titel}“'} ({m.quelle}, {vor_minuten(m.zeit, jetzt)})"


NUR_REDEN = re.compile(r"\bRede\b|konferenz|Protokoll|EZB|Euro")  # Termine ohne eine US-Zahl, nach der alle Kurse auf einmal springen


def uszahlen_seite(zp: datetime, termine: list) -> dict | None:
    """Damit öffnet die Mitteilung in der App gleich den Countdown und danach die Rangliste (app/uszahlen.js). None: nur eine Rede oder etwas aus Europa."""
    return None if all(NUR_REDEN.search(t.titel) for t in termine) else {"uz": int(zp.timestamp())}


def seit_wort(jetzt: datetime) -> str:
    """Worauf sich eine Tagesbewegung bezieht: „heute +1,2 %“ oder „vorbörslich +1,2 %“."""
    return {"vor": "vorbörslich", "zu": "seit Börsenschluss"}.get(handelsphase(jetzt), "heute")


def termine_titel(termine: list) -> tuple[str, list[str]]:
    """Überschrift und Punkte einer Vorwarnung: „USA: Inflationsdaten (CPI)“, bei mehreren zur selben Uhrzeit „2 wichtige US-Zahlen“."""
    punkte: dict[str, str] = {}
    for t in termine:  # „CPI m/m“ und „CPI y/y“ heißen im Kalender gleich, haben aber eigene Prognosen
        name = (konjunktur.messwert(t.original) if t.land == "USD" else "") or t.titel.removeprefix("USA: ")
        punkte[name] = punkte.get(name) or t.zusatz
    if len(punkte) == 1:
        return termine[0].titel, [z for z in punkte.values() if z]
    return f"{len(punkte)} wichtige {'US-Zahlen' if all(t.titel.startswith('USA: ') for t in termine) else 'Termine'}", \
        [f"• {name}" + (f": {zusatz}" if zusatz else "") for name, zusatz in punkte.items()]


class Sofort:
    """Teil der LiveEngine. Nutzt deren cfg, zustand, depot, speicher, ticker, app und senden()."""

    # ------------------------------------------------------------ Hilfen
    def _aktie(self, symbol: str) -> dict:
        return next((a for a in self.cfg["watchlist"] if a["symbol"] == symbol), {"symbol": symbol, "name": symbol})

    def _waehrung(self, symbol: str) -> str:
        return "€" if symbol.endswith(".DE") else "$"

    def _atr(self, symbol: str, jetzt: datetime) -> float:
        """Übliche Tagesschwankung als Anteil vom Kurs (aus dem Tagesbericht, sonst 2,5 %)."""
        for s in (self.bericht() or {}).get("signale", []):
            if s["symbol"] == symbol and s.get("atr") and s.get("kurs"):
                return float(s["atr"]) / float(s["kurs"])
        return 0.012 if symbol in INDIZES or symbol.endswith("=F") else 0.025

    def _echtzeit(self, symbol: str, jetzt: datetime) -> str:
        """Yahoo liefert Futures rund 11 Minuten verspätet. Wird der passende ETF schon gehandelt, zählt der."""
        etf = (self.cfg["markt"].get("echtzeit") or {}).get(symbol)
        teile = self._kerzen(etf, jetzt) if etf else None
        return etf if teile and jetzt - teile[0].index[-1] < timedelta(minutes=15) else symbol

    def _markt_symbol(self, jetzt: datetime) -> str:
        """Woran sich zeigt, wie der Markt auf eine Nachricht reagiert."""
        return self._echtzeit(self.cfg["markt"].get("us_future") or "NQ=F", jetzt)

    def _marktwerte(self, jetzt: datetime) -> dict[str, str]:
        """{Name: Symbol} der Leitmärkte: während und nach der Börse die Indizes, davor ETF bzw. Future."""
        m = self.cfg["markt"]
        if handelsphase(jetzt) in ("offen", "nach"):
            return dict(m.get("update") or {})
        return {name: self._echtzeit(sym, jetzt) for name, sym in (m.get("update_vorboerse") or {}).items()}

    def _kerzen(self, symbol: str, jetzt: datetime):
        """Kerzen samt Vor- und Nachbörse bis jetzt, oder None."""
        try:
            df, info = lade_intraday(symbol, vorboerse=True)
        except KeineDaten as e:
            self.log(f"Kerzen {symbol}: {e}")
            return None
        df = df[df.index <= jetzt]
        return (df, info) if len(df) else None

    def _tagesbewegung(self, symbol: str, jetzt: datetime) -> tuple[float, float] | None:
        """(Kurs, Veränderung) – während und nach der Börse seit gestern, davor seit dem letzten Börsenschluss."""
        phase = handelsphase(jetzt)
        if phase in ("offen", "nach") and symbol.endswith("=F"):
            # Futures laufen rund um die Uhr: Vergleich wie bei Aktien mit dem US-Börsenschluss gestern
            teile = self._kerzen(symbol, jetzt)
            if teile is None:
                return None
            df, ny = teile[0], teile[0].index.tz_convert(NEW_YORK)
            gestern = df["close"][(ny.date < jetzt.astimezone(NEW_YORK).date()) & (ny.hour >= 9) & (ny.hour < 16)]
            kurs = float(df["close"].iloc[-1])
            return (kurs, kurs / float(gestern.iloc[-1]) - 1) if len(gestern) else None
        ik = self._intraday(symbol, jetzt) if phase == "offen" or symbol.endswith(".DE") else None
        if ik:
            return ik["kurs"], ik["veraenderung"]
        x = self._ausserboerslich(symbol)
        if not x:
            return None
        if phase == "nach":
            teile = self._kerzen(symbol, jetzt)
            if teile and (vortag := teile[1].get("vortag")):
                return x["kurs"], x["kurs"] / float(vortag) - 1
        return x["kurs"], x["veraenderung"]

    def _chart(self, symbol: str, jetzt: datetime, linien=(), marken=(), etikett=None) -> Chart | None:
        """Kerzen-Chart zur Meldung. Klappt es nicht, geht die Meldung eben ohne Bild raus."""
        try:
            teile = self._kerzen(symbol, jetzt)
            if teile is None or len(teile[0]) < 6:
                return None
            bewegung = self._tagesbewegung(symbol, jetzt)
            m = self.cfg["markt"]
            namen = {**{v: k for k, v in (m.get("update_vorboerse") or {}).items()}, **{v: k for k, v in (m.get("update") or {}).items()}}
            namen |= {etf: f"{namen.get(future, future)} ({etf})" for future, etf in (m.get("echtzeit") or {}).items()}
            return Chart(teile[0].iloc[-100:], symbol, namen.get(symbol) or self._aktie(symbol)["name"],
                         "Punkte" if symbol.startswith("^") or symbol.endswith("=F") else self._waehrung(symbol),
                         list(linien), list(marken), etikett, bewegung[1] if bewegung else None)
        except Exception as e:  # ein Bild ist nur Zugabe
            self.log(f"Chart {symbol}: {type(e).__name__}: {e}")
            return None

    def _uebersicht(self, jetzt: datetime, titel: str) -> tuple | None:
        """Alle Aktien mit Tagesbewegung (für das Übersichtsbild), dazu die Leitmärkte."""
        try:
            return self._uebersicht_werte(jetzt, titel)
        except Exception as e:  # auch die Übersicht ist nur Zugabe
            self.log(f"Übersicht: {type(e).__name__}: {e}")
            return None

    def _uebersicht_werte(self, jetzt: datetime, titel: str) -> tuple | None:
        phase = handelsphase(jetzt)
        werte, indizes = [], []
        for a in self.cfg["watchlist"]:
            if a.get("region", "DE") == "US" and (x := self._tagesbewegung(a["symbol"], jetzt)):
                werte.append((a["name"], x[1]))
        for name, sym in self._marktwerte(jetzt).items():
            if x := self._tagesbewegung(sym, jetzt):
                indizes.append((name, x[1]))
        if len(werte) < 3:
            return None
        zusatz = {"vor": "vorbörslich", "nach": "nach Börsenschluss", "zu": "seit US-Schluss"}.get(phase, "heute")
        return titel, f"{jetzt:%d.%m. %H:%M} · {zusatz}", werte, indizes

    def _makro_termine(self, jetzt: datetime, alle: bool = False) -> dict[datetime, list]:
        """Wichtige Wirtschaftstermine von heute nach Uhrzeit: Um 14:30 kommen oft mehrere Zahlen auf einmal."""
        termine: dict[datetime, list] = {}
        for t in self.kalender(jetzt).makro(jetzt.date(), jetzt.date(), alle):
            if t.zeitpunkt:
                termine.setdefault(t.zeitpunkt.astimezone(BERLIN), []).append(t)
        return termine

    def _prognosen(self, jetzt: datetime) -> dict[str, tuple[str, str]]:
        """Prognose und letzter Wert zu den US-Zahlen der letzten 20 Minuten, nach Messgröße. Manche Quelle nennt nur den neuen Wert."""
        return {name: (t.prognose, t.zuletzt) for zp, termine in self._makro_termine(jetzt, alle=True).items() if timedelta(0) <= jetzt - zp <= timedelta(minutes=20)
                for t in termine if t.land == "USD" and t.prognose and (name := konjunktur.messwert(t.original))}

    def _termin_eben(self, jetzt: datetime, minuten: float = 12) -> str:
        """Kamen gerade wichtige Zahlen? „Kerninflation höher als erwartet (um 14:30)“, ohne Werte „Kerninflation (PCE), Bruttoinlandsprodukt (um 14:30)“."""
        if self._zahlen_thema and jetzt - self._zahlen_thema[0] <= timedelta(minutes=minuten):
            return f"{self._zahlen_thema[1]} (um {self._zahlen_thema[0].astimezone(BERLIN):%H:%M})"
        for zp, termine in self._makro_termine(jetzt).items():
            if timedelta(0) <= jetzt - zp <= timedelta(minutes=minuten):
                return ", ".join(t.titel.removeprefix("USA: ") for t in termine) + f" (um {zp:%H:%M})"
        return ""

    def _position_zeile(self, symbol: str, dagegen: bool | None = None) -> str:
        """Hinweis auf ein offenes Signal zu dieser Aktie. dagegen=True: Die Nachricht spricht gegen die Richtung."""
        t = self.depot.offen_fuer(symbol)
        if t is None:
            return ""
        lage = (f"Offenes Signal: {t.richtung.title()} seit {datetime.fromisoformat(t.zeit):%H:%M}, "
                f"Stop bei {eur(t.stop, symbol=t.waehrung)}.")
        return f"⚠️ Gegen dein Signal! {lage}" if dagegen else f"💼 {lage}"

    # ------------------------------------------------------------ Kurssprünge
    def _kurssprung(self, jetzt: datetime):
        if self._sprung_faktor(jetzt):
            self._fuer_jeden(self._spruenge_suchen, jetzt)

    def _sprung_faktor(self, jetzt: datetime) -> float:
        """Um wie viel stärker als sonst eine Aktie springen muss, damit es eine Meldung gibt. 0: Gerade gibt es keine."""
        sc, phase = self.cfg["live"].get("sprung") or {}, handelsphase(jetzt)  # auch „zu“ zählt: Große US-Aktien werden inzwischen die ganze Nacht gehandelt
        if self.speicher is None or not self.speicher.live or not sc.get("aktiv", True) or not handelstag("US", jetzt.astimezone(NEW_YORK).date()):
            return 0
        minuten = (jetzt - jetzt.astimezone(NEW_YORK).replace(hour=9, minute=30, second=0, microsecond=0)).total_seconds() / 60
        if phase == "offen" and minuten < float(sc.get("ab_minute", 3)):
            return 0  # Eröffnungssprung: Dafür gibt es die Start-Meldung
        return 1.5 if phase != "offen" else 1.8 if minuten < 15 else 1.4 if minuten < 35 else 1.0

    def _spruenge_suchen(self, jetzt: datetime):
        """„⚡ Nvidia −1,2 % in 4 Minuten“ – mit möglichem Grund und Chart. Springen viele Aktien gleichzeitig, kommt eine gemeinsame Meldung.
        Auf einem Handy mit eigenem Fokus melden sich die Aktien daraus schon bei einer kleineren Bewegung. Was gerade für alle kam, kommt
        dort nicht noch einmal."""
        sc, faktor = self.cfg["live"].get("sprung") or {}, self._sprung_faktor(jetzt)
        gemeinsam, gemeldet = self.zustand.setdefault("sprung", {}), self._merkzettel().setdefault("sprung", {})
        ruhe, viertelstunde = timedelta(minutes=float(sc.get("ruhe_minuten", 30))), timedelta(minutes=15)

        def schluessel(name: str, bewegung: float) -> str:
            return f"{name}|{'hoch' if bewegung > 0 else 'runter'}"

        def vor_kurzem(name: str, bewegung: float, frist: timedelta) -> bool:
            zeiten = [topf.get(schluessel(name, bewegung)) for topf in (gemeinsam, gemeldet)]
            return any(x and jetzt - datetime.fromisoformat(x) < frist for x in zeiten)

        def schon_erzaehlt(name: str, bewegung: float) -> bool:
            """Stand die Bewegung gerade erst bei der Nachricht dabei („seit der Meldung −2,0 %“)?"""
            n = self._news_reaktion.get(name)
            return bool(n) and self._handy not in n[2] and jetzt - n[0] < timedelta(minutes=4) and n[1] * bewegung > 0 and abs(bewegung) < 1.5 * abs(n[1])

        markt, leer = str(sc.get("markt_symbol", "QQQ")), {"symbole": []}
        alle, sp = schwerpunkt(self.cfg, jetzt.date()) or leer, self._schwerpunkt(jetzt) or leer
        symbole = ([s for s in sp["symbole"] if s not in alle["symbole"]] if self._handy else
                   [a["symbol"] for a in self.cfg["watchlist"] if a.get("region") == "US"] + [markt])
        gesammelt, abend = self._spruenge.setdefault(self._handy, {}), self.abend(jetzt)
        for sym in symbole:
            if (self.zustand["pause"] and not self.depot.offen_fuer(sym)) or sym in abend:  # nach den Quartalszahlen steht der Kurs in deren Meldung
                continue
            fokus = sym in sp["symbole"]
            normal = (float(sc.get("markt_prozent", 0.45)) / 100 * faktor if sym == markt else
                      sprung_schwelle(self._atr(sym, jetzt), faktor, float(sc.get("mindestens_prozent", 0.8)) / 100, float(sc.get("atr_faktor", 0.35))))
            schwelle = normal * (float(sp.get("sprung_faktor", 1)) if fokus else 1)
            sprung = finde_sprung(self.speicher.verlauf(sym, float(sc.get("fenster_minuten", 5))), schwelle)
            if sprung is None or vor_kurzem(sym, sprung.bewegung, ruhe / 2 if fokus else ruhe):
                continue
            t = self.depot.offen_fuer(sym)
            if t and (t.richtung == "LONG") == (sprung.bewegung > 0):  # läuft in deine Richtung: Ziel und Stop melden sich selbst
                gemeldet[schluessel(sym, sprung.bewegung)] = jetzt.isoformat()
                continue
            if t is None and abs(sprung.bewegung) < 2.2 * schwelle and vor_kurzem("_MARKT", sprung.bewegung, viertelstunde):
                continue  # zieht nur mit dem Markt mit (oder der Markt selbst: kaum mehr als schon gemeldet)
            if schon_erzaehlt(sym, sprung.bewegung):
                continue
            gesammelt[sym] = (sprung, gesammelt[sym][1] if sym in gesammelt else jetzt, normal)
        # Kurz sammeln: Oft springen mehrere Aktien im selben Moment
        if not gesammelt or jetzt - min(seit for _, seit, _ in gesammelt.values()) < timedelta(seconds=float(sc.get("sammeln_sekunden", 10))):
            return
        normal = {k: v[2] for k, v in gesammelt.items()}
        gesammelt = {k: v[0] for k, v in self._spruenge.pop(self._handy).items() if not schon_erzaehlt(k, v[0].bewegung)}
        if self._handy:  # Kam inzwischen eine Meldung für alle?
            gesammelt = {k: s for k, s in gesammelt.items() if not vor_kurzem(k, s.bewegung, ruhe / 2) and not vor_kurzem("_MARKT", s.bewegung, viertelstunde)}
        for sym, s in gesammelt.items():
            gemeldet[schluessel(sym, s.bewegung)] = jetzt.isoformat()
        if self._handy or not gesammelt:
            for sym, s in gesammelt.items():
                self._aktien_sprung(jetzt, sym, s)
            return
        future = gesammelt.pop(markt, None)
        hoch = {k: s for k, s in gesammelt.items() if s.bewegung > 0}
        runter = {k: s for k, s in gesammelt.items() if s.bewegung < 0}
        gruppe = (hoch if future.bewegung > 0 else runter) if future else max(hoch, runter, key=len)
        if future or len(gruppe) >= 3:
            gemeldet[schluessel("_MARKT", (future or next(iter(gruppe.values()))).bewegung)] = jetzt.isoformat()
            self._markt_sprung(jetzt, future, gruppe, markt)
        else:
            gruppe = {}
        for sym, s in gesammelt.items():
            if sym not in gruppe or self.depot.offen_fuer(sym):  # gegen ein offenes Signal immer auch einzeln, mit Stop im Chart
                self._aktien_sprung(jetzt, sym, s, self._ohne_sprung(sym, s.bewegung, normal[sym], jetzt))

    def _ohne_sprung(self, sym: str, bewegung: float, normal: float, jetzt: datetime) -> tuple[str, ...]:
        """Handys, die diese Meldung nicht brauchen: Dort kam sie gerade schon, oder die Aktie ist abgewählt und der Sprung für eine gewöhnliche
        Aktie zu klein. Ein Absturz geht immer an alle."""
        def ueberfluessig(handy: str, sp: dict | None) -> bool:
            schon = (self.zustand.get("handys", {}).get(handy) or {}).get("sprung", {}).get(f"{sym}|{'hoch' if bewegung > 0 else 'runter'}")
            if schon and jetzt - datetime.fromisoformat(schon) < timedelta(minutes=15):
                return abs(bewegung) < 2 * normal
            return abs(bewegung) < normal and sym not in (sp or {"symbole": []})["symbole"]
        return tuple(h for h, sp in self._auswahl.items() if ueberfluessig(h, sp))

    def _aktien_sprung(self, jetzt: datetime, sym: str, s: Sprung, ohne: tuple[str, ...] = ()):
        name, w = self._aktie(sym)["name"], self._waehrung(sym)
        heute = self._tagesbewegung(sym, jetzt)
        z = [f"⚡ {name} {pm_prozent(s.bewegung)} in {round(s.minuten)} {'Minute' if round(s.minuten) == 1 else 'Minuten'}",
             f"Kurs {eur(s.kurs, symbol=w)}" + (f" · {seit_wort(jetzt)} {pm_prozent(heute[1])}" if heute else "")]
        grund = self._moeglicher_grund(sym, s.bewegung, jetzt)
        if grund:
            z.append(f"📰 Möglicher Grund: {_schlagzeile_mit_quelle(grund, jetzt)}")
            if (e := eilnews.einordnen(grund, self._aktie(sym))) and e.wirkung < 3:
                self._news_gemerkt().merken(grund.merktext, sym, e.klasse, jetzt)  # steht damit schon hier: keine zweite Meldung dazu
        elif termin := self._termin_eben(jetzt):
            z.append(f"📰 Kurz davor: {termin}")
        elif wer := self._abend_zieht(s.bewegung, jetzt):
            z.append(f"📰 Wohl wegen der Zahlen von {wer}")
        elif self._handy:
            z.append("📰 Noch keine passende Nachricht gefunden.")
        else:
            z.append("📰 Noch keine passende Nachricht gefunden – ich suche weiter.")
            self._grund_offen[sym] = (jetzt + timedelta(minutes=20), s.bewegung)
        t = self.depot.offen_fuer(sym)
        if t:
            z.append(self._position_zeile(sym, dagegen=(s.bewegung > 0) != (t.richtung == "LONG")))
        elif handelsphase(jetzt) == "offen":
            z.append("Das ist noch kein Kaufsignal – nicht hinterherspringen.")
        self.senden("\n".join(z), art="alarm", symbol=sym, chart=self._chart(sym, jetzt), foto=grund.bild if grund else "",
                    link=grund.link if grund else "", ohne=ohne)

    def _markt_sprung(self, jetzt: datetime, s: Sprung | None, aktien: dict[str, Sprung], markt: str):
        bewegung = s.bewegung if s else sum(x.bewegung for x in aktien.values()) / len(aktien)
        if s:
            self._news_reaktion["_MARKT"] = (jetzt, bewegung, ())
        verb = "steigt" if bewegung > 0 else "fällt"
        kopf = (f"⚡ Der Markt {verb}: Nasdaq {pm_prozent(s.bewegung)} in {round(s.minuten)} {'Minute' if round(s.minuten) == 1 else 'Minuten'}" if s else
                f"⚡ Viele Aktien {'steigen' if bewegung > 0 else 'fallen'} gerade gleichzeitig")
        z = [kopf]
        # Alle Aktien im selben Zeitraum, nicht nur die mit eigenem Alarm
        minuten = max(3.0, s.minuten if s else max(x.minuten for x in aktien.values()))
        bewegt = {a["symbol"]: a["name"] for a in self.cfg["watchlist"] if a.get("region") == "US"}
        werte = sorted(((n, r) for k, n in bewegt.items() if (r := self._bewegung_seit(k, minuten)) is not None and r * bewegung > 0),
                       key=lambda x: -abs(x[1]))
        if werte:
            z.append("Am stärksten: " + " · ".join(f"{n} {pm_prozent(r)}" for n, r in werte[:5]))
        grund, termin = self._moeglicher_grund(None, bewegung, jetzt), self._termin_eben(jetzt)
        if termin and (grund is None or eilnews.zahlenzeilen(grund.titel) or (eilnews.marktnews.lesen(grund.titel) or ("",))[0] == "Zinsentscheid"):
            z.append(f"📰 Wahrscheinlicher Grund: {termin}")
        elif grund:
            z.append(f"📰 Möglicher Grund: {_schlagzeile_mit_quelle(grund, jetzt)}")
        elif wer := self._abend_zieht(bewegung, jetzt):
            z.append(f"📰 Wohl wegen der Zahlen von {wer}")
        elif davor := self._kurz_davor(jetzt):
            z.append("📰 Kurz davor gemeldet: " + " · ".join(_schlagzeile_mit_quelle(m, jetzt) for m in davor))
        else:
            z.append("📰 Noch keine passende Nachricht gefunden.")
        betroffen = [t for t in self.depot.offene() if (t.richtung == "LONG") != (bewegung > 0)]
        if betroffen:
            z.append("⚠️ Gegen deine offenen Signale: " + ", ".join(f"{t.name} {t.richtung.title()}" for t in betroffen))
        chart = self._chart(markt, jetzt) if s else None
        self.senden("\n".join(z), art="alarm", symbol=markt if s else "", chart=chart,
                    liste=None if chart else self._uebersicht(jetzt, "Alle Aktien"), link=grund.link if grund else "")

    def _bewegung_seit(self, symbol: str, minuten: float) -> float | None:
        """Kursänderung der letzten Minuten aus den Live-Kursen."""
        v = self.speicher.verlauf(symbol, minuten) if self.speicher is not None else []
        return v[-1][1] / v[0][1] - 1 if len(v) >= 3 else None

    def _kurz_davor(self, jetzt: datetime, minuten: float = 10, anzahl: int = 2) -> list:
        """Die letzten Meldungen der schnellen Marktquellen – ohne Behauptung, dass sie der Grund sind."""
        if self.ticker is None:
            return []
        return [m for m in self.ticker.letzte(minuten) if eilnews.marktrelevant(m)][:anzahl]

    def _moeglicher_grund(self, symbol: str | None, bewegung: float, jetzt: datetime):
        """Die Schlagzeile der letzten 45 Minuten, die am besten zur Bewegung passt (oder None)."""
        if self.ticker is None:
            return None
        if symbol:
            self.ticker.sofort(symbol)  # jetzt gleich nachsehen, nicht erst beim nächsten Takt
        aktie, beste, punkte_beste = (self._aktie(symbol) if symbol else None), None, 0.0
        for m in self.ticker.letzte(45):
            titel_passt = aktie is not None and aktie in eilnews.gemeint(m, self.cfg["watchlist"])
            e = eilnews.einordnen(m, aktie) if titel_passt else eilnews.einordnen(m, None)
            alter = (jetzt - m.zeit).total_seconds() / 60
            if e is None or (e.wirkung == 0 and not eilnews.serioes(m.quelle)) or (e.klasse == eilnews.marktnews.DATEN and alter > 12):
                continue  # US-Zahlen wirken in den ersten Minuten, eine Viertelstunde später nicht mehr
            if e.stimmung * bewegung < 0 and (e.wirkung < 3 or not titel_passt) and e.klasse != "Zinsentscheid":
                continue  # „Zölle angekündigt“ ist kein Grund für ein Plus. Nur große Nachrichten zur Firma selbst wirken manchmal andersherum
            punkte = 1.0 + 2 * e.wirkung + (1.5 if e.stimmung * bewegung > 0 else -1.5 if e.stimmung * bewegung < 0 else 0) - alter / 20
            if punkte > punkte_beste:
                beste, punkte_beste = m, punkte
        return beste

    # ------------------------------------------------------------ Eilmeldungen
    def _eilnews(self, jetzt: datetime):
        if self.ticker is None:
            return
        nc, neue = self.cfg.get("news") or {}, self.ticker.neue()
        prognosen = self._prognosen(jetzt) if neue else {}
        for m in neue:
            if not isinstance(m, Beitrag):  # ihn wörtlich
                m.titel = eilnews.saeubern(m.titel, self.cfg["watchlist"])
            gelesen = warum.lesen(m, self.cfg["watchlist"], prognosen)
            warum.merken(self.zustand["gruende"], m, self.cfg["watchlist"], gelesen)
            for a, e, zahlen in gelesen:
                if e.wirkung:
                    if self._abend_sammeln(m, a, e, zahlen, jetzt):
                        continue
                    self._news_warten.append({"m": m, "a": a, "e": e, "seit": jetzt, "zahlen": zahlen,
                                              "bis": jetzt + timedelta(minutes=float(nc.get("reaktion_minuten", 12)))})
        if neue:
            warum.aufraeumen(self.zustand["gruende"], jetzt)
        bleiben = []
        for eintrag in self._news_warten:
            if self._news_pruefen(eintrag, jetzt):
                bleiben.append(eintrag)
        self._news_warten = bleiben

    def _news_pruefen(self, x: dict, jetzt: datetime) -> bool:
        """Entscheidet über eine wartende Meldung. True = weiter warten, ob der Kurs reagiert."""
        m, a, e = x["m"], x["a"], x["e"]
        symbol = a["symbol"] if a else "_MARKT"
        if jetzt > x["bis"] or (self.zustand["pause"] and not (a and self.depot.offen_fuer(symbol))) or (
                e.wirkung < 3 and self.nachtschicht(jetzt) and symbol not in self.abend(jetzt)):
            return False
        if x["zahlen"]:
            return self._zahlen_pruefen(x, symbol, jetzt)
        if self._gedaechtnis.bekannt(m.merktext, symbol, e.klasse, jetzt, e.wirkung) or (isinstance(m, Beitrag) and m.spur in self.zustand.get("trump", [])):
            return False
        kurs_symbol = symbol if a else self._markt_symbol(jetzt)
        teile = self._kerzen(kurs_symbol, jetzt)
        r = reaktion(teile[0], m.zeit) if teile else None
        atr = self._atr(kurs_symbol, jetzt)
        # Dieselbe Geschichte wie vorhin, nur von einer anderen Quelle: lohnt nur, wenn der Kurs noch einmal deutlich reagiert
        wirkung = 1 if self._gedaechtnis.erzaehlt(m.merktext, symbol, e.klasse, jetzt) else e.wirkung
        eilig = wirkung == 2 and eilnews.serioes(m.quelle) and e.klasse not in ("Chip-Branche", "Neues KI-Modell aus China")
        if eilig and self._im_fokus(symbol, jetzt):
            wirkung = 3  # Aktie des Tages: nicht erst abwarten, ob der Kurs reagiert (bei unbekannten Quellen schon)
        reagiert = bestaetigt(r, wirkung, atr) and (not a or wirkung >= 3 or self._wegen_der_meldung(r, m.zeit, jetzt, wirkung, atr, e))
        offen_grund = self._grund_offen.get(symbol)
        erklaert = bool(offen_grund and jetzt < offen_grund[0] and e.stimmung * offen_grund[1] >= 0)
        nur_wichtig = self.cfg["live"].get("news_meldungen", "alle") == "wichtig"
        if nur_wichtig and not (e.kritisch or (a and self.depot.offen_fuer(symbol))):
            return False
        if eilig and wirkung < 3:
            self._news_vorab(x, symbol, r, jetzt)
        if wirkung < 3 and not erklaert:
            alter = ("senden_max_alter_minuten", 35) if wirkung == 2 else ("klein_max_alter_minuten", 15)
            if jetzt - m.zeit > timedelta(minutes=float((self.cfg.get("news") or {}).get(*alter))):
                return False  # zu spät, um noch etwas davon zu haben
            if not reagiert:
                return True
        if len([z for z in self.zustand.get("news_zeiten", []) if jetzt - datetime.fromisoformat(z) < timedelta(hours=1)]) \
                >= int((self.cfg.get("news") or {}).get("max_pro_stunde", 10)) and wirkung < 3:
            return False
        self._news_senden(x, r, jetzt)
        self._grund_offen.pop(symbol, None)
        return False

    def _news_vorab(self, x: dict, symbol: str, r: float | None, jetzt: datetime) -> None:
        """Ist die Aktie auf einem Handy im eigenen Fokus, kommt die Nachricht dort sofort. Für alle anderen wartet sie, ob der Kurs reagiert."""
        m, e = x["m"], x["e"]
        for handy, sp in self._auswahl.items():
            if sp and symbol in sp["symbole"] and handy not in x.setdefault("vorab", []):
                x["vorab"].append(handy)
                with self._nur_fuer(handy):
                    if not (gemerkt := self._news_gemerkt()).bekannt(m.merktext, symbol, e.klasse, jetzt, 3):
                        gemerkt.merken(m.merktext, symbol, e.klasse, jetzt)
                        text, zubehoer, _, _ = self._news_meldung(x, r, jetzt)
                        self.senden(text, **zubehoer)

    def _news_gemerkt(self) -> eilnews.NewsGedaechtnis:
        """Was schon gemeldet ist: an alle oder, innerhalb von _nur_fuer(handy), nur an dieses Handy."""
        return eilnews.NewsGedaechtnis(self._merkzettel().setdefault("news", [])) if self._handy else self._gedaechtnis

    def _wegen_der_meldung(self, r: float, zeit: datetime, jetzt: datetime, wirkung: int, atr: float, e) -> bool:
        """Bewegt sich die Aktie wirklich wegen dieser Meldung? Zieht nur der ganze Markt, sagt das nichts über sie. Und eine kleine
        gute Nachricht erklärt weder ein Minus noch das Durcheinander der ersten Minuten nach der Eröffnung."""
        seit_start = (jetzt - jetzt.astimezone(NEW_YORK).replace(hour=9, minute=30, second=0, microsecond=0)).total_seconds() / 60
        dagegen = e.stimmung * r < 0 and e.klasse not in OHNE_ERWARTUNG
        if wirkung == 1 and (dagegen or 0 <= seit_start < 5):
            return False
        teile = self._kerzen(self._markt_symbol(jetzt), jetzt)
        eigen = r - ((reaktion(teile[0], zeit) if teile else None) or 0.0)
        return eigen * r > 0 and bestaetigt(eigen, wirkung, atr)

    def _zahlen_pruefen(self, x: dict, symbol: str, jetzt: datetime) -> bool:
        """Konjunktur- und Quartalszahlen kommen in mehreren Zeilen und von mehreren Quellen: kurz sammeln, dann alles in
        einer Meldung. Jede Zahl kommt nur einmal, später nachgereichte (etwa der Ausblick) aber schon."""
        letzte = self._zahlen_zeit.get(symbol)
        schon = {k: t for k, t in self.zustand.get("zahlen", {}).items() if jetzt - datetime.fromisoformat(t) < timedelta(hours=18)}
        # Ist alles da, was laut Kalender noch fehlt, geht es sofort raus
        fehlt = {n for n in self._prognosen(jetzt) if f"{symbol}|{n}" not in schon} if x["a"] is None else set()
        komplett = fehlt and fehlt <= {z.name for y in self._news_warten if y["a"] is None for z in y["zahlen"]}
        if not komplett and (jetzt - x["seit"] < timedelta(seconds=12) or (letzte and jetzt - letzte < timedelta(seconds=45))):
            return True
        neu = {}
        for y in self._news_warten:
            if y["zahlen"] and (y["a"]["symbol"] if y["a"] else "_MARKT") == symbol:
                neu |= {z.name: z for z in y["zahlen"] if f"{symbol}|{z.name}" not in schon and z.name not in neu}
        self.zustand["zahlen"] = schon | {f"{symbol}|{name}": jetzt.isoformat() for name in neu}
        if not neu:
            return False
        thema = ""
        if x["a"] is None:
            neu = {z.name: z for z in konjunktur.geordnet(list(neu.values()))}
            # Nachzügler und Artikel zu den Zahlen von eben: kein zweites Klingeln, auch nicht für die Jahresrate nach der Monatsrate
            gesagt = konjunktur.schon_gesagt(k.split("|")[1] for k in schon)
            if letzte and jetzt - letzte < timedelta(minutes=20) and not any(konjunktur.wichtig(z) and z.name.split(" zum ")[0] not in gesagt for z in neu.values()):
                return False
            thema = konjunktur.ueberschrift(list(neu.values()))
            self._zahlen_thema = (x["m"].zeit, thema)
            self._uszahlen_da(x["m"].zeit, jetzt, thema, list(neu.values()))
        self._zahlen_zeit[symbol] = jetzt
        x["e"].stimmung = 0.6 * (eilnews.firmenzahlen if x["a"] else konjunktur).richtung(list(neu.values()))
        teile = self._kerzen(symbol if x["a"] else self._markt_symbol(jetzt), jetzt)
        self._news_senden(x, reaktion(teile[0], x["m"].zeit) if teile else None, jetzt, [z.text for z in neu.values()][:6], thema and f"US-Zahlen: {thema}")
        for klasse in ("Zahlen besser als erwartet", "Zahlen schlechter als erwartet") if x["a"] else ():  # die Artikel dazu wiederholen nur
            self._gedaechtnis.merken(x["m"].titel, symbol, klasse, jetzt)
        return False

    # ------------------------------------------------------------ US-Zahlen in der App
    def _uszahlen(self, jetzt: datetime):
        """In der Minute, in der US-Zahlen kommen, die Kurse davor festhalten: Die App zeigt damit live, wer seitdem losläuft."""
        if self.app is None:
            return
        for zp, termine in self._makro_termine(jetzt).items():
            if not timedelta(0) <= jetzt - zp <= timedelta(minutes=15) or self.zustand["uszahlen"].get("t") == int(zp.timestamp()) \
                    or all(NUR_REDEN.search(t.titel) for t in termine):
                continue
            davor = {}
            for s in [*self.namen, "QQQ"]:
                teile = self._kerzen(s, jetzt)
                kurse = teile[0]["close"][teile[0].index + timedelta(minutes=5) <= zp] if teile else ()
                if len(kurse):
                    davor[s] = round(float(kurse.iloc[-1]), 2)
            self.zustand["uszahlen"] = {"t": int(zp.timestamp()), "n": termine_titel(termine)[0].removeprefix("USA: "), "b": davor, "z": {}}
            self._stand_sofort = True

    def _uszahlen_da(self, zeit: datetime, jetzt: datetime, thema: str, zahlen: list = ()) -> None:
        """Die Werte sind da, oft in mehreren Meldungen nacheinander: h Überschrift, r Richtung (0: das entscheidet der Kurs), z {Name: [Text, Wirkung]}."""
        self._uszahlen(jetzt)
        if uz := self._uszahlen_zu(zeit):
            uz["z"] |= {z.name: [z.text, z.wirkung] for z in zahlen}
            alle = konjunktur.geordnet([eilnews.firmenzahlen.Zahl(name, text, wirkung) for name, (text, wirkung) in uz["z"].items()])
            uz |= {"h": konjunktur.ueberschrift(alle) if alle else thema, "r": konjunktur.richtung(alle) if alle else 0}
            self._stand_sofort = True

    def _uszahlen_zu(self, zeit: datetime) -> dict | None:
        """Der letzte Termin, falls eine Meldung von dieser Zeit seine Zahlen enthält."""
        uz = self.zustand["uszahlen"]
        return uz if uz and -120 <= zeit.timestamp() - uz["t"] <= 1200 else None

    def _uszahlen_stand(self, jetzt: datetime) -> dict | None:
        """„uz“ für die Startseite, bis zum Ende des Tages: t wann, n was, b {Kürzel: Kurs davor}, sobald die Werte da sind h, r und w (die Werte in Worten)."""
        uz = self.zustand["uszahlen"]
        if not uz or not 0 <= jetzt.timestamp() - uz["t"] < 12 * 3600:
            return None
        alle = konjunktur.geordnet([eilnews.firmenzahlen.Zahl(name, *x) for name, x in uz["z"].items()])
        return {**{k: uz[k] for k in ("t", "n", "b", "h", "r") if k in uz}, **({"w": [z.text for z in alle[:4]]} if alle else {})}

    def _zins_erwartet(self, titel: str, jetzt: datetime) -> str:
        """„, wie erwartet“, wenn die Schlagzeile das offenlässt und der Kalender eine Prognose hat."""
        if "erwartet" in (text := eilnews.marktnews.zinsentscheid(titel)) or "überraschend" in text or (oben := eilnews.marktnews.zins_oben(titel)) is None:
            return ""
        for termine in self._makro_termine(jetzt, alle=True).values():
            for t in termine:
                if "Zinsentscheid" in t.titel and t.land == "USD" and (p := re.match(r"\d+\.\d+", t.prognose)):
                    return ", wie erwartet" if abs(float(p[0]) - oben) < 0.01 else ", anders als erwartet"
        return ""

    def _news_meldung(self, x: dict, r: float | None, jetzt: datetime, zeilen: list[str] | None = None, thema: str = "", kurs: bool = True) -> tuple[str, dict, float, bool]:
        """(Text, Zubehör für senden(), Stimmung, hat der Kurs schon reagiert?)
        kurs=False: Gerade wird nicht gehandelt (nachts, am Wochenende). Kurs und Chart wären von vorher und würden nur verwirren."""
        m, a, e = x["m"], x["a"], x["e"]
        symbol, name = (a["symbol"], a["name"]) if a else ("_MARKT", "Markt")
        kurs_symbol = symbol if a or not kurs else self._markt_symbol(jetzt)
        reagiert = kurs and bestaetigt(r, e.wirkung, self._atr(kurs_symbol, jetzt))
        stimmung = e.stimmung
        gegenlaeufig = reagiert and stimmung * r < 0
        if reagiert and (stimmung == 0 or gegenlaeufig):
            stimmung = 0.5 if r > 0 else -0.5  # der Kurs entscheidet
        zeichen, von_trump = "🚨" if e.kritisch else "📰" if a else "🌍", isinstance(m, Beitrag)
        if von_trump:
            kopf = f"🇺🇸 {m.merktext}" + (f" – {e.lage}" if e.stimmung else "")
        elif e.klasse in OHNE_ERWARTUNG and reagiert:
            kopf = f"{zeichen} {name} reagiert auf eine Nachricht: {pm_prozent(r)}"
        else:
            kopf = f"{zeichen} {thema or f'{name}: {e.klasse}'}" + (f" – {e.lage}" if e.stimmung else "")
        z = [kopf] + ([f"• {t}" for t in zeilen] if zeilen else [f"„{zitat(m.titel) if von_trump else m.titel}“"])
        z.append(f"{'Donald Trump auf ' if von_trump else ''}{m.quelle}, {vor_minuten(m.zeit, jetzt)}")
        heute = self._tagesbewegung(kurs_symbol, jetzt) if kurs else None
        if heute:
            seit = "" if r is None else f"seit der Meldung {pm_prozent(r)}" if reagiert else "noch keine klare Reaktion"
            z.append(" · ".join(t for t in ("Kurs " + eur(heute[0], symbol=self._waehrung(symbol)) if a else "", ("Nasdaq 100 " if not a else "") + seit
                                            if seit else "", ("Nasdaq 100 " if not a and not seit else "") + f"{seit_wort(jetzt)} {pm_prozent(heute[1])}") if t))
        if gegenlaeufig and e.klasse not in OHNE_ERWARTUNG:
            z.append("Achtung: Der Kurs läuft genau andersherum als erwartet. Es zählt der Kurs.")
        if von_trump and (andere := [b["name"] for b in self.cfg["watchlist"] if b["symbol"] in m.lesart.aktien and b is not a]):
            z.append(f"{'Trifft auch' if a else 'Trifft vor allem'}: {', '.join(andere)}")
        if von_trump and a is None and (frueher := trumpeffekt.satz(m.lesart.klasse, m.lesart.richtung, jetzt)):
            z.append(frueher)
        if von_trump and a is None and stimmung and (gegen := [t for t in self.depot.offene() if (t.richtung == "LONG") != (stimmung > 0)]):
            z.append("⚠️ Gegen deine offenen Signale: " + ", ".join(f"{t.name} {t.richtung.title()}" for t in gegen))
        if a and not von_trump and eilnews.chipregel(m.titel):
            andere = [b["name"] for b in self.cfg["watchlist"] if b["symbol"] in eilnews._CHIPFIRMEN and b is not a]
            if andere:
                z.append("Kann auch " + ", ".join(andere) + " bewegen.")
        t = self.depot.offen_fuer(symbol) if a else None
        if t:
            z.append(self._position_zeile(symbol, dagegen=stimmung != 0 and (stimmung > 0) != (t.richtung == "LONG")))
        marke = Marke(m.zeit, f"Nachricht {m.zeit.astimezone(BERLIN):%H:%M}")
        return "\n".join(z), {"art": "trump" if von_trump else "news", "symbol": "" if a is None else symbol, "chart": self._chart(kurs_symbol, jetzt, marken=[marke]) if kurs else None, "foto": m.bild, "link": m.link,
                              "dringend": e.wirkung >= 3 or e.kritisch or (e.wirkung == 2 and self._im_fokus(symbol, jetzt))}, stimmung, reagiert

    def _news_senden(self, x: dict, r: float | None, jetzt: datetime, zeilen: list[str] | None = None, thema: str = ""):
        m, a, e = x["m"], x["a"], x["e"]
        symbol = a["symbol"] if a else "_MARKT"
        if a is None and e.klasse == "Zinsentscheid":
            thema = eilnews.marktnews.zinsentscheid(m.titel) + self._zins_erwartet(m.titel, jetzt)
            self._zahlen_thema = (m.zeit, thema)
            self._uszahlen_da(m.zeit, jetzt, thema)
        text, zubehoer, stimmung, reagiert = self._news_meldung(x, r, jetzt, zeilen, thema)
        if a is None and thema and (uz := self._uszahlen_zu(m.zeit)):
            zubehoer["daten"] = {"uz": uz["t"]}
        # Wer die Aktie im eigenen Fokus hat, kennt die Nachricht vielleicht schon
        ohne = () if zeilen or not a else tuple(
            h for h in self._auswahl if eilnews.NewsGedaechtnis((self.zustand.get("handys", {}).get(h) or {}).get("news", [])).bekannt(
                m.merktext, symbol, e.klasse, jetzt, e.wirkung))
        self._news_merken(m, a, e, stimmung, reagiert, jetzt, zeilen)
        if reagiert:
            self._news_reaktion[symbol] = (jetzt, r, ohne)
            if a is None:  # Aktien, die nur mitziehen, brauchen keine eigene Meldung mehr
                self.zustand.setdefault("sprung", {})[f"_MARKT|{'hoch' if r > 0 else 'runter'}"] = jetzt.isoformat()
        zeiten = self.zustand.setdefault("news_zeiten", [])
        zeiten.append(jetzt.isoformat())
        self.zustand["news_zeiten"] = zeiten[-40:]
        self.senden(text, **zubehoer, ohne=ohne)

    def _news_merken(self, m, a: dict | None, e, stimmung: float, reagiert: bool, jetzt: datetime, zeilen: list[str] | None = None) -> None:
        """Was gemeldet ist, kommt nicht noch einmal. Eine große Nachricht sperrt außerdem Käufe, die gegen sie gehen."""
        symbol = a["symbol"] if a else "_MARKT"
        for klasse in m.lesart.klassen if isinstance(m, Beitrag) else (e.klasse,):  # „China 125 %, für alle anderen Pause“ sind zwei Themen: Über beide schreibt gleich die Presse
            self._gedaechtnis.merken(m.merktext, symbol, klasse, jetzt)
        if isinstance(m, Beitrag):
            self.zustand["trump"] = [*self.zustand.get("trump", []), m.spur][-60:]
        if a:
            self.zustand.setdefault("schlagzeilen", {})[symbol] = {"titel": zeilen[0] if zeilen else m.merktext, "zeit": jetzt.isoformat(),
                                                                  "stimmung": stimmung, "link": m.link, "klasse": e.klasse}
            if stimmung and (e.wirkung >= 3 or reagiert):
                # Käufe gegen diese Nachricht sperren – nur bei großen Meldungen oder wenn der Kurs mitgeht
                stunden = float(self.cfg["live"].get("news_sperre_stunden", 6)) if e.kritisch else 2.0
                self.zustand["news_sperre"][symbol] = {
                    "bis": (jetzt + timedelta(hours=stunden)).isoformat(), "zeit": jetzt.isoformat(),
                    "stimmung": stimmung, "kritisch": e.kritisch and stimmung < 0, "titel": m.merktext}

    def _im_fokus(self, symbol: str, jetzt: datetime) -> bool:
        """Aktie des Tages: für alle (live → schwerpunkt) oder auf dem Handy, um das es gerade geht?"""
        return symbol in (self._schwerpunkt(jetzt) or {"symbole": []})["symbole"]

    def _fokus_zeile(self, sp: dict, symbol: str, m, e) -> str:
        """„📉 Exportregeln und Verbote: Congress passes … (Bloomberg, 12:09)“, bei mehreren Aktien mit Namen davor."""
        name = "" if len(sp["symbole"]) == 1 else self._aktie(symbol)["name"]
        thema = "" if not e.wirkung or isinstance(m, Beitrag) or e.klasse in ("Nachricht", "Kurs bewegt sich") else e.klasse
        kopf = " – ".join(t for t in (name, thema) if t)
        return (f"{'📈' if e.stimmung > 0.15 else '📉' if e.stimmung < -0.15 else '📰'} {kopf + ': ' if kopf else ''}{m.merktext} "
                f"({m.quelle}, {m.zeit.astimezone(BERLIN):%H:%M})")

    def _fokus_lage(self, sp: dict, jetzt: datetime, stunden: float, anzahl: int = 5) -> list[str]:
        """Die wichtigsten Nachrichten zu den Aktien des Tages, jedes Thema einmal."""
        if self.ticker is None:
            return []
        lage = eilnews.fokus_lage(self.ticker.quellen, self.cfg["watchlist"], sp["symbole"], stunden, anzahl, budget=4 if self._handy else 8,
                                  jetzt=jetzt, rueckblick=self._rueckblick)
        for symbol, m, e in lage:
            self._fokus_gezeigt().merken(m.titel, symbol, e.klasse, jetzt)
        return [self._fokus_zeile(sp, *x) for x in lage]

    def _fokus_gezeigt(self) -> eilnews.NewsGedaechtnis:
        """Schlagzeilen, die schon in einem Stand zu den Aktien des Tages standen."""
        return eilnews.NewsGedaechtnis(self._merkzettel().setdefault("fokus_gezeigt", []))

    def _fokus_neu(self, sp: dict, jetzt: datetime, minuten: float) -> list[str]:
        """Was seit dem letzten Stand dazukam, auch kleinere Meldungen seriöser Quellen. Das Wichtigste zuerst."""
        if self.ticker is None:
            return []
        anzahl = 3 if len(sp["symbole"]) == 1 else 4
        neu, gezeigt = [], self._fokus_gezeigt()
        for m in self.ticker.letzte(minuten):
            for a, e in eilnews.einordnungen(m, self.cfg["watchlist"]):
                if a and a["symbol"] in sp["symbole"] and e.klasse != "Kurs bewegt sich" and eilnews.serioes(m.quelle):
                    neu.append((a["symbol"], m, e))
        z = []
        for symbol, m, e in sorted(neu, key=lambda x: (x[2].wirkung, x[1].zeit), reverse=True):
            if len(z) < anzahl and not gezeigt.gezeigt(m.titel, symbol, e.klasse, jetzt, e.wirkung):
                gezeigt.merken(m.titel, symbol, e.klasse, jetzt)
                z.append(self._fokus_zeile(sp, symbol, m, e))
        return z

    def _falsches_vergessen(self) -> None:
        """Neue Regeln gelten auch rückwirkend: Eine gemerkte Schlagzeile, die heute als Werbung oder Meinung durchfiele, sperrt keinen Kauf mehr
        und taucht in keinem Marktupdate mehr auf."""
        for topf in ("schlagzeilen", "news_sperre"):
            alle = self.zustand.get(topf) or {}
            for symbol in [s for s, x in alle.items() if x.get("titel") and eilnews.ist_muell(x["titel"])]:
                self.log(f"Vergessen ({symbol}): {alle.pop(symbol)['titel'][:120]}")

    def _schlagzeile(self, symbol: str, jetzt: datetime, stunden: float = 18, seit: datetime | None = None, bewegung: float = 0.0, mit_zeit: bool = False) -> str:
        """Letzte wichtige Schlagzeile zu einer Aktie (für Marktupdates). Steht sie neben einer `bewegung` ab dem Zeitpunkt `seit`, muss sie danach
        gekommen sein und in dieselbe Richtung zeigen: „Warum Micron fällt“ von gestern Abend erklärt kein Plus von heute früh."""
        for topf in ("schlagzeilen", "news_sperre"):
            s = (self.zustand.get(topf) or {}).get(symbol) or {}
            if s.get("titel") and s.get("zeit") and jetzt - (zeit := datetime.fromisoformat(s["zeit"])) <= timedelta(hours=stunden) \
                    and (seit is None or zeit >= seit) and (s.get("stimmung") or 0) * bewegung >= 0:
                wann = zeit.astimezone(BERLIN)
                return s["titel"] + (f" ({'' if wann.date() == jetzt.astimezone(BERLIN).date() else 'gestern '}{wann:%H:%M})" if mit_zeit else "")
        return ""

    def _gruende(self, bewegt: list[tuple[str, str, float]], jetzt: datetime, grenze: float = 0.02, seit: datetime | None = None) -> list[str]:
        """„📰 Warum: Nvidia, AMD – Exportregeln und Verbote“: bekannte Gründe für große Bewegungen, damit jedes Marktupdate für sich
        verständlich ist. Nur, wenn die Aktie auch in die Richtung läuft, die zur Nachricht passt, und die Nachricht nicht vor `seit` kam."""
        alle, gruende = self.zustand.get("schlagzeilen") or {}, {}
        for sym, name, v in bewegt:
            s = alle.get(sym) or {}
            if sym in ("AMD", "AVGO", "MU") and not s.get("klasse") and (n := alle.get("NVDA") or {}).get("klasse", "").startswith(("Exportregeln", "Chip-Branche")):
                s = n
            if abs(v) >= grenze and s.get("klasse") not in (None, "Nachricht", "Kurs bewegt sich") and s["stimmung"] * v > 0 \
                    and jetzt - (zeit := datetime.fromisoformat(s["zeit"])) <= timedelta(hours=18) and (seit is None or zeit >= seit):
                gruende.setdefault(s["klasse"], []).append(name)
        return ["📰 Warum: " + " · ".join(f"{', '.join(namen[:4])} – {grund}" for grund, namen in list(gruende.items())[:3])] if gruende else []

    # ------------------------------------------------------------ Einstieg muss kurz halten
    def _gereift(self, symbol: str, richtung: str, jetzt: datetime) -> bool:
        """Mit Live-Kursen: Das Signal muss einige Sekunden bestehen, damit kein kurzes Zucken auslöst."""
        sekunden = float(self.cfg["live"].get("einstieg_bestaetigen_sekunden", 20))
        if self.speicher is None or not self.speicher.live or sekunden <= 0:
            return True
        alt = self._reif.get(symbol)
        if alt is None or alt[0] != richtung or jetzt - alt[2] > timedelta(seconds=90):
            self._reif[symbol] = (richtung, jetzt, jetzt)
            return False
        self._reif[symbol] = (richtung, alt[1], jetzt)
        return jetzt - alt[1] >= timedelta(seconds=sekunden)

    # ------------------------------------------------------------ Eigene App
    def _app_fragen(self, jetzt: datetime):
        """Was in der App angetippt wurde, sofort beantworten – nur an das Handy, das gefragt hat."""
        if self.app is None:
            return
        for f in self.app.fragen():
            name, arg = f["name"], f["arg"].strip().upper()
            if not f["von"]:
                continue  # Ohne Absender beträfe es alle
            try:
                if name == "umzug":
                    self._umziehen(f["arg"], f["von"])
                    self._ungespeichert = True
                    continue
                if name in ("kauf", "tipp"):  # „tipp“ schickt eine App, die noch nicht neu geladen ist
                    with self._nur_fuer(f["von"]):
                        problem = self._aus_der_app(name, f["arg"], f.get("d") or {}, jetzt, f.get("t") or 0.0)
                    self._ungespeichert = True
                    if problem:
                        self._app_pool.submit(self.app.antworten, f, Nachricht(problem, "antwort", next((s for s in arg.split() if s in self.namen), "")))
                    self._stand_zeit = time.monotonic()
                    self._app_pool.submit(self.app.stand, self.stand_daten(jetzt))
                    continue
                if name == "schein":
                    self._schein_frage(f, jetzt)
                    continue
                if name == "kerzen":  # 1-Minuten-Kerzen kommen frisch von Yahoo, darauf darf der Lauf nicht warten
                    if (sym := arg.split()[0] if arg else "") in self.namen and self.speicher is not None:
                        self._app_pool.submit(self._sicher_senden, lambda n, f=f: self.app.antworten(f, self._minuten_chart(n)), sym)
                    continue
                chart, liste, symbol = None, None, ""
                if name == "jetzt":
                    with self._nur_fuer(f["von"]):
                        text, liste = self.jetzt_text(jetzt), self._uebersicht(jetzt, "Alle Aktien")
                elif name == "news":
                    text = self.news_ueberblick_text(jetzt)
                elif name == "bilanz":
                    text = self.bilanz_text(jetzt, woche=True)
                elif name == "aktie" and any(a["symbol"] == arg for a in self.cfg["watchlist"]):
                    with self._nur_fuer(f["von"]):
                        self._app_pool.submit(self.app.antworten, f, self._aktie_nachricht(arg, jetzt))
                    continue
                elif name == "test":
                    text = "🔔 Test: So kommen deine Meldungen an.\nTippe drauf, dann öffnet sich die App."
                    erste = self.cfg["watchlist"][0]["symbol"]
                    symbol, chart = erste, self._chart(erste, jetzt)
                else:
                    continue
                self._app_pool.submit(self.app.antworten, f, Nachricht(text, "antwort", symbol, chart, liste=liste))
            except Exception as e:  # eine Frage darf den Lauf nicht stören. Was gefragt war, geht niemanden etwas an
                self.log(f"App-Frage {name}: {type(e).__name__}")
        self._fokus_anwenden(jetzt)  # Mit den Fragen kommt auch, wer welche Aktien im Fokus haben will

    def _aktie_nachricht(self, symbol: str, jetzt: datetime) -> Nachricht:
        """Kurzer Stand zu einer Aktie, dazu der Chart in allen Kerzenlängen: für die Aktien-Seite der App."""
        chart, wa = self._chart(symbol, jetzt, linien=self._ausloeser_linien(symbol, jetzt)), self._warum(symbol, jetzt)
        return Nachricht(self.aktie_kurz_text(symbol, jetzt), "antwort", symbol, chart, rahmen=self._rahmen(chart) if chart else [], daten={"wa": wa} if wa else None)

    def _warum(self, symbol: str, jetzt: datetime) -> dict | None:
        """„wa“ für die Aktien-Seite: Wann ist am meisten passiert, und welche Nachricht passt dazu? (siehe warum.py)"""
        geladen: dict[str, pd.DataFrame | None] = {}

        def kerzen(s: str) -> pd.DataFrame | None:
            if s not in geladen:
                teile = self._kerzen(s, jetzt)
                geladen[s] = teile[0] if teile else None
            return geladen[s]
        try:
            return warum.daten(symbol, kerzen, handelsphase(jetzt), self._aktie(symbol).get("markt", "QQQ"), self._gruppen.get(symbol), self.zustand["gruende"])
        except Exception as e:  # Chart und Kurs kommen trotzdem
            self.log(f"Warum {symbol}: {type(e).__name__}: {e}")
            return None

    def _gruende_nachlesen(self, jetzt: datetime) -> None:
        """Aktien, die sich deutlich bewegt haben, ohne dass eine Nachricht dazu gemerkt ist: noch einmal zurückschauen, bevor alle schlafen gehen."""
        offen = [(abs(w["g"]), a, w["t0"]) for a in self.cfg["watchlist"] if (w := self._warum(a["symbol"], jetzt)) and abs(w["g"]) >= 0.01 and not (w.get("s") or w.get("u"))]
        if offen:
            offen.sort(key=lambda x: -x[0])
            stunden = min(96.0, (jetzt.timestamp() - min(t for _, _, t in offen)) / 3600)
            neu = warum.nachlesen(self.zustand["gruende"], [a for _, a, _ in offen[:8]], self.cfg["watchlist"], stunden)
            warum.aufraeumen(self.zustand["gruende"], jetzt)
            self.log(f"Gründe: {len(offen)} Aktien ohne passende Nachricht, {neu} Schlagzeilen aus den letzten {stunden:.0f} Stunden nachgelesen")

    def feierabend(self, jetzt: datetime, nachlesen: bool | None = None) -> None:
        """Von jeder Aktie Stand und Charts in den Verlauf der App legen, ohne Mitteilung: So hat sie ihren eigenen Chart
        auch dann, wenn das System schläft. Danach ein letzter Stand, damit sie sofort weiß, dass jetzt niemand mehr antwortet."""
        if self.app is None:
            return
        if nachlesen or (nachlesen is None and self.ticker is not None and any(q.name.startswith("Google ") for q in self.ticker.quellen)):
            self._gruende_nachlesen(jetzt)
        da = 0
        for a in self.cfg["watchlist"]:
            try:
                n = self._aktie_nachricht(a["symbol"], jetzt)
                da += bool(n.chart and self.app.verlauf([{**n.fuer_app(), "fr": "aktie"}], n.id))
            except Exception as e:  # Feierabend ist trotzdem
                self.log(f"Chart für die Nacht {a['symbol']}: {type(e).__name__}: {e}")
        self.log(f"Charts für die Nacht: {da} von {len(self.cfg['watchlist'])}")
        self.app.stand({**self.stand_daten(jetzt), "aus": 1})

    def _rahmen(self, chart: Chart) -> list[Chart]:
        """Derselbe Chart mit längeren Kerzen, für den großen Chart der App."""
        reihen = {m: self.speicher.reihe(chart.symbol, m) for m in RAHMEN} if self.speicher is not None else {}
        return [replace(chart, kerzen=df, minuten=m, linien=[], marken=[]) for m, df in reihen.items() if df is not None and len(df) >= 6]

    def _minuten_chart(self, symbol: str) -> Nachricht:
        df, a = self.speicher.minutenkerzen(symbol), self._aktie(symbol)
        chart = Chart(df.iloc[-120:], symbol, a["name"], self._waehrung(symbol), minuten=1) if df is not None and len(df) >= 6 else None
        return Nachricht(f"{a['name']}: 1-Minuten-Kerzen", "antwort", symbol, chart)

    def _ausloeser_linien(self, symbol: str, jetzt: datetime) -> list[Linie]:
        """Marken im Chart: beim offenen Signal Kauf/Stop/Ziel/Knock-out, sonst die Auslöse-Kurse."""
        if t := self.depot.offen_fuer(symbol):
            return [Linie(t.einstieg, "Kauf", "kauf"), Linie(t.ziel, "Ziel", "ziel"), Linie(t.stop, "Stop", "stop")] + (
                [Linie(t.ko, "KO", "ko")] if t.ko else [])
        ik = self._intraday(symbol, jetzt)
        if ik and ik["or_fertig"]:
            return [Linie(ik["or_hoch"], "Long ab", "long"), Linie(ik["or_tief"], "Short ab", "short")]
        return []

    def _rendite_jetzt(self, t, jetzt: datetime, kurs: float | None = None) -> float:
        """Was das Zertifikat zum offenen Signal gerade ungefähr gebracht hat (auf den Einsatz, Spread abgezogen)."""
        if kurs is None and (x := self._tagesbewegung(t.symbol, jetzt)):
            kurs = x[0]
        return Papierdepot.rendite(t, kurs or t.letzter_kurs or t.einstieg, jetzt, self.cfg)

    def _signal_stand(self, symbol: str, jetzt: datetime, kurs: float | None = None) -> str:
        """„💼 Short seit 18:25 (286,73 $): ca. +12 % · Ziel 284,82 $ · Stop 288,64 $“, nach dem Verkauf das Ergebnis, ohne Signal nichts."""
        w = self._waehrung(symbol)
        if t := self.depot.offen_fuer(symbol):
            return (f"💼 {t.richtung.title()} seit {datetime.fromisoformat(t.zeit):%H:%M} ({eur(t.einstieg, symbol=w)}): ca. "
                    f"{pm_prozent(self._rendite_jetzt(t, jetzt, kurs), 0)} · Ziel {eur(t.ziel, symbol=w)} · Stop {eur(t.stop, symbol=w)}")
        if symbol not in self.zustand.get("einstiege", {}):
            return ""
        fertig = [t for t in self.depot.geschlossene() if t.symbol == symbol and t.zeit.startswith(jetzt.date().isoformat())]
        return "heute schon gemeldet" + (f": {fertig[-1].richtung.title()} {pm_eur(fertig[-1].ergebnis_eur)}" if fertig else "")

    def aktie_kurz_text(self, symbol: str, jetzt: datetime) -> str:
        """Antwort auf „Was ist mit …?“ aus der App: Kurs, Auslöser, was noch fehlt, letzte Schlagzeile."""
        a, w = self._aktie(symbol), self._waehrung(symbol)
        x = self._tagesbewegung(symbol, jetzt)
        z = [f"🔎 {a['name']} {pm_prozent(x[1])}" if x else f"🔎 {a['name']}"]
        if x:
            z.append(f"Kurs {eur(x[0], symbol=w)} ({seit_wort(jetzt)})")
        z += self._drin_kurz(jetzt, symbol)
        t = self.depot.offen_fuer(symbol)
        ik = self._intraday(symbol, jetzt)
        if t:
            r = Papierdepot.rendite(t, x[0] if x else t.letzter_kurs or t.einstieg, jetzt, self.cfg)
            z.append(f"💼 Offenes Signal: {t.richtung.title()} seit {datetime.fromisoformat(t.zeit):%H:%M}, "
                     f"Zertifikat ca. {pm_prozent(r)}")
            z.append(f"Stop {eur(t.stop, symbol=w)} · Ziel {eur(t.ziel, symbol=w)}")
        elif symbol in self.zustand.get("einstiege", {}):
            z.append("Heute gab es schon ein Kaufsignal, es ist abgeschlossen.")
        elif ik and ik["or_fertig"] and einstiegsfenster("US", jetzt):
            kann, b = self._richtungen(symbol, jetzt), self.zustand.get("beobachtet", {}).get(symbol) or {}
            marken = {"LONG": f"🟢 Long über {eur(ik['or_hoch'], symbol=w)}", "SHORT": f"🔴 Short unter {eur(ik['or_tief'], symbol=w)}"}
            z.append(("" if len(kann) == 2 else "Heute nur ") + " · ".join(marken[r] for r in sorted(kann)) if kann else
                     "Heute kommt hier kein Kaufsignal mehr." if self._nichts_mehr(symbol, jetzt) else "Gerade kein Kandidat für ein Kaufsignal.")
            if b.get("richtung") in kann and (satz := fehlt_kurz(b.get("fehlt") or [], 3)):
                z.append(f"Für {b['richtung'].title()} {satz}")
        else:
            z.append("Kaufsignale gibt es erst nach den ersten Minuten der US-Börse, wenn der Kurs die Richtung bestätigt.")
        if s := self._schlagzeile(symbol, jetzt, mit_zeit=True):
            z.append(f"📰 {s}")
        return "\n".join(z)

    def _app_stand(self, jetzt: datetime):
        """Momentaufnahme für die Startseite der App, alle paar Minuten und nach jedem Kauf oder Verkauf."""
        if self.app is None or not self.app.gebraucht():
            return
        takt = 60 * float((self.cfg["live"].get("app") or {}).get("stand_minuten", 4))
        if notify.KONTINGENT.app > 100:  # die Relays fallen aus, alles geht über ntfy: Dort gehen Meldungen vor
            takt *= 4
        alt = time.monotonic() - self._stand_zeit
        if alt < 15 or (alt < takt and not self._stand_sofort and not self.app.gerade_geoeffnet):
            return
        self._stand_zeit, self._stand_sofort = time.monotonic(), False
        self._app_pool.submit(self.app.stand, self.stand_daten(jetzt))

    def _app_kalender(self, jetzt: datetime):
        """Der Kalender in der App: neu hinlegen, wenn sich etwas geändert hat, sonst alle drei Stunden (falls ein Relay ihn verloren hat)."""
        if self.app is None or time.monotonic() < self._kalender_ab:
            return
        self._kalender_ab = time.monotonic() + 60
        kal = self.kalender(jetzt)
        daten = kalender_daten(kal, self.cfg, jetzt, self.zahlen_spruenge(jetzt), (self.bericht() or {}).get("signale"))
        if kal.fern and ({**daten, "t": 0} != self._kalender_liegt[0] or time.monotonic() - self._kalender_liegt[1] > 3 * 3600):
            self._app_pool.submit(self._kalender_hinlegen, daten)

    def _kalender_hinlegen(self, daten: dict) -> None:
        if self.app.kalender(daten):  # sonst gleich in der nächsten Minute wieder: Am Anfang stehen die Leitungen noch nicht
            self._kalender_liegt = ({**daten, "t": 0}, time.monotonic())
            self.log(f"App: Kalender liegt bereit ({len(daten['k'])} Termine bis {daten['bis']}, Sprünge nach Zahlen zu {len(daten['q'])} Aktien)")

    def _app_statistik(self, jetzt: datetime):
        if self.app is not None and time.monotonic() >= self._statistik_ab:
            self._statistik_ab = time.monotonic() + 600
            self._app_pool.submit(self.statistik_hinlegen, jetzt)

    def statistik_hinlegen(self, jetzt: datetime) -> None:
        """Was run_statistik.py am Sonntag gezählt hat: eine neue Rechnung gleich in die App, sonst einmal am Tag (falls ein Relay sie verloren hat)."""
        liegt, d = self.zustand["statistik"], statistik.gespeichert()
        if self.app is None or d is None or (d["t"] == liegt[0] and jetzt - datetime.fromisoformat(liegt[1]) < timedelta(days=1)):
            return
        if self.app.statistik(d):  # sonst beim nächsten Mal wieder
            liegt[:] = [d["t"], jetzt.isoformat()]
            self.log(f"App: Statistik bis {d['bis']} liegt bereit ({len(d['aktien'])} Aktien)")

    def stimmung(self, jetzt: datetime) -> dict | None:
        """Für den Tacho in der App: sofort das Gemerkte, nachgerechnet wird im Hintergrund. Solange gehandelt wird alle zehn Minuten
        (das letzte Mal kurz nach Börsenschluss), sonst alle drei Stunden."""
        if self._stimmung is None:
            self._stimmung = stimmung.gespeichert() or {}
        if self._stimmung_neu is not None and self._stimmung_neu.done():
            fertig, self._stimmung_neu = self._stimmung_neu, None
            if fehler := fertig.exception():
                self.log(f"Stimmung: {type(fehler).__name__}")
            else:
                self._stimmung = fertig.result() or self._stimmung
        phase = handelsphase(jetzt)
        zeit, davor = self._stimmung_gefragt or (None, "")
        takt = timedelta(minutes=10) if "offen" in (phase, davor) else timedelta(hours=3)
        if self._kalender_fest is None and self._stimmung_neu is None and (zeit is None or jetzt - zeit > takt):
            self._stimmung_gefragt = (jetzt, phase)
            self._stimmung_neu = self._hintergrund.submit(stimmung.lade, self.cfg, jetzt, lade_alle, self.log)
        return self._stimmung or None

    def _boersenzeiten(self, jetzt: datetime) -> dict:
        """„bz“ für die App: wann der laufende oder nächste US-Handelstag beginnt, ab wann dann Kaufsignale kommen und wann er endet."""
        auf, zu = us_handelstag(jetzt)
        return {"bz": [int(t.timestamp()) for t in (auf, auf + timedelta(minutes=self._spanne_minuten()), zu)]}

    def stand_daten(self, jetzt: datetime) -> dict:
        """Inhalt der Startseite in kurzen Schlüsseln (muss verschlüsselt in eine ntfy-Nachricht passen)."""
        beginn, phase = jetzt_genau(), handelsphase(jetzt)
        aktien, signale = [], {s["symbol"]: s for s in self.signale(jetzt)}
        for a in self.cfg["watchlist"]:
            sym, x = a["symbol"], self._tagesbewegung(a["symbol"], jetzt)
            if not x:
                continue
            ik = self._intraday(sym, jetzt) if phase == "offen" else None
            teile = self._kerzen(sym, jetzt)
            mini = [round(float(k), 2) for k in teile[0]["close"].iloc[-60::3]] if teile else []
            s = signale.get(sym) or {}
            eintrag = {"s": sym, "n": a["name"], "k": round(x[0], 2), "v": round(x[1], 4), "m": mini}
            if ik and jetzt - us_handelstag(jetzt)[0] >= timedelta(minutes=2):  # die allerersten Kurse sind oft noch vorbörslich
                eintrag["o"] = round(ik["eroeffnung"], 2)
            if ik and ik["or_fertig"]:
                kann = self._richtungen(sym, jetzt)
                eintrag |= {"l": round(ik["or_hoch"], 2), "h": round(ik["or_tief"], 2), **({"nur": min(kann, default="-")} if len(kann) < 2 else {})}
            if s.get("atr") and zock_haupt(self.cfg):
                eintrag["x"] = zock_plan(True, x[0], float(s["atr"]) / float(s["kurs"]), self.cfg)["hebel"]
            b = self.zustand.get("beobachtet", {}).get(sym) or {}
            if b.get("fehlt"):
                eintrag |= {"r": b["richtung"], "f": fehlt_kurz(b["fehlt"], 1)[:90], "z": len(b["fehlt"])}
            aktien.append(eintrag)
        offen, selbst = [self._trade_daten(t, jetzt) for t in self.depot.offene()], self._eigene_daten(jetzt)
        heute = jetzt.date().isoformat()
        zu_heute = [[t.name, t.richtung, round(t.ergebnis_eur or 0, 1), t.grund] for t in self.depot.geschlossene()
                    if (t.ausstieg_zeit or "").startswith(heute)]
        g = self.depot.bilanz(cfg=self.cfg, jetzt=jetzt)
        indizes = []
        for name, sym in self._marktwerte(jetzt).items():
            if x := self._tagesbewegung(sym, jetzt):
                indizes.append([name, round(x[1], 4), sym, round(x[0], 2)])
        termine = [[f"{t.zeitpunkt.astimezone(BERLIN):%H:%M}", t.titel[:70]] for t in self.kalender(jetzt).makro(jetzt.date(), jetzt.date())
                   if t.zeitpunkt and t.zeitpunkt > jetzt][:4]
        sp, seit = schwerpunkt(self.cfg, jetzt.date()), jetzt - us_handelstag(jetzt)[0]
        if timedelta(minutes=2) <= seit < timedelta(minutes=5) and not all("o" in a for a in aktien):
            self._stand_sofort = True  # gleich noch einmal, bis die App alle Eröffnungskurse hat
        return {"t": beginn, "l": us_lage(jetzt), "ph": phase, **self._boersenzeiten(jetzt), "i": indizes, "w": aktien, "p": offen, "e": zu_heute[-8:], "te": termine,
                "g": [g["trades"], round(g["trefferquote"], 2), round(g["summe_eur"], 1), g["knockouts"]],
                "pa": bool(self.zustand["pause"]), "li": bool(self.speicher and self.speicher.live),
                **({"sp": sp["symbole"], "spb": str(sp.get("bis") or "")} if sp else {}), **({"dr": selbst} if selbst else {}),
                **({"rb": rb} if (rb := _rueckblick()) else {}), **({"sm": sm} if (sm := stimmung.fuer_app(self.stimmung(jetzt))) else {}),
                **({"za": za} if (za := self._abend_stand(jetzt)) else {}), **({"uz": uz} if (uz := self._uszahlen_stand(jetzt)) else {})}

    def _eigene_daten(self, jetzt: datetime) -> list[dict]:
        """Eigene Käufe. „an“: auf welchem Handy eingetragen, nur dort zeigt die App sie an. „q“: Quittung für genau diesen Tipp.
        Für den Gewinn-Wächter: „mx“ bester Kurs seit dem Kauf, „gk“ [bester Kurs beim letzten Klingeln, welcher Teil des Gewinns da weg war]."""
        return [{**self._trade_daten(PapierTrade(**d["trade"]), jetzt), "an": handy[:6], **({"q": d["q"]} if d.get("q") else {}),
                 **({"mx": round(d["hoch"], 4)} if "hoch" in d else {}), **({"gk": [round(x, 4) for x in d["geklingelt"]]} if "geklingelt" in d else {})}
                for handy, drin in self.zustand.get("drin_app", {}).items() for d in drin.values()]

    def _trade_daten(self, t: PapierTrade, jetzt: datetime) -> dict:
        x = self._tagesbewegung(t.symbol, jetzt)
        kurs = x[0] if x else t.letzter_kurs or t.einstieg
        r = Papierdepot.rendite(t, kurs, jetzt, self.cfg)
        return {"s": t.symbol, "n": t.name, "r": t.richtung, "e": t.einstieg, "st": t.stop, "z": t.ziel, "ko": t.ko, "h": t.hebel, "k": kurs, "p": round(r, 3),
                "u": round(t.einsatz * r, 2), "t": int(datetime.fromisoformat(t.zeit).timestamp()), "w": t.waehrung, "b": t.einsatz}


def _rueckblick() -> list | None:
    """Wie solche Signale früher gelaufen wären (run_tagestest.py): [Handelstage, Trades, Trefferquote, € je Trade]."""
    try:
        d = json.loads((ordner("data") / "tagestest.json").read_text(encoding="utf-8"))
        return [d["tage"], d["trades"], round(d["treffer"], 2), d["je_trade"]]
    except (OSError, ValueError, KeyError):
        return None


def speicher_aktivieren(engine, speicher) -> None:
    """Ab jetzt kommen alle 5-Minuten-Kerzen aus dem Kursspeicher."""
    engine.speicher = intraday.SPEICHER = speicher

