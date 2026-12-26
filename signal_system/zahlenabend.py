"""Der Zahlen-Abend: Kommen die Quartalszahlen einer Aktie erst nach Börsenschluss, läuft das System bis kurz vor Mitternacht und schreibt,
ob sie gut oder schlecht sind und was die Aktie daraus macht.

Trade Republic handelt Scheine nur bis 22 Uhr, danach kommt es nicht mehr auf Sekunden an. Deshalb sammelt das System erst alles ein (Umsatz,
Gewinn, Ausblick, die erste Reaktion des Kurses) und schickt dann eine Meldung statt fünf. Eine zweite gibt es nur, wenn sich am Bild etwas ändert:
Der Ausblick kommt nach, oder der Kurs dreht. Zum Schluss steht ohne Ton das Ergebnis des Abends in der App.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from . import chefs, spruenge
from .bilder import Marke
from .eilnews import Einordnung, serioes
from .firmenzahlen import KLASSE
from .live_logik import us_schluss_berlin, wieder_offen
from .news import Meldung
from .papierdepot import Papierdepot, PapierTrade
from .report import eur, pm_eur, pm_prozent, prozent, und
from .sofort import BERLIN, vor_minuten
from .trump import Beitrag

ENDE = (23, 55)                       # so lange läuft das System an so einem Abend
BILANZ = (23, 45)                     # dann kommt das Ergebnis des Abends
SAMMELN = timedelta(minutes=2)        # so lange dürfen nach dem ersten Zeichen die übrigen Werte nachkommen
EILIG = timedelta(seconds=20)         # solange Trade Republic noch offen hat: Ein paar Wochen im Jahr schließt New York schon um 21 Uhr
NUR_KURS = timedelta(minutes=5)       # so lange, wenn nur der Kurs springt und noch keine Quelle etwas schreibt
PAUSE = timedelta(minutes=10)         # frühestens dann kommt die nächste Meldung zur selben Aktie
HOECHSTENS = 3                        # Meldungen je Aktie
RUHIG = 0.01                          # bewegt sich der Kurs weniger, ist das noch keine Reaktion
TAKT = timedelta(seconds=12)

_ERGEBNIS = {"Zahlen besser als erwartet": 1, "Zahlen schlechter als erwartet": -1}
_AUSBLICK = {"Ausblick besser als erwartet": 1, "Ausblick schlechter als erwartet": -1, "Prognose erhöht": 1, "Gewinnwarnung": -1}
_AUCH = {"Investitionsplan geändert", "Aktienrückkauf, Split oder Dividende", "Stellenabbau", "Mehr Absatz",
         "Weniger Aufträge, Absatz oder Produktion"}  # steht oft im selben Bericht und erklärt, warum die Aktie trotz guter Zahlen fällt
_WORT = {"gut": "Gute Zahlen", "schlecht": "Schlechte Zahlen", "gemischt": "Gemischte Zahlen", "erwartet": "Zahlen wie erwartet", "": "Die Zahlen sind wohl da"}


# ---------------------------------------------------------------- Rechenregeln
def urteil(z: dict) -> str:
    """„gut“, „schlecht“, „gemischt“ oder „erwartet“, gemessen an dem, womit die Analysten gerechnet haben. „“: Die Werte fehlen noch."""
    zahlen = z.get("zahlen", {}).values()

    def seite(ausblick: bool) -> int:  # Was in den Zahlen selbst steht, gilt mehr als eine Überschrift darüber
        if werte := [w for _, w, a in zahlen if a == ausblick]:
            return (sum(werte) > 0) - (sum(werte) < 0)
        return next((a["s"][ausblick] for a in z.get("artikel", []) if a["s"][ausblick]), 0)
    ergebnis, ausblick = seite(False), seite(True)
    if ergebnis * ausblick < 0 or (not ergebnis and not ausblick and any(w for _, w, _ in zahlen)):
        return "gemischt"
    if ergebnis or ausblick:
        return "gut" if ergebnis + ausblick > 0 else "schlecht"
    return "erwartet" if zahlen else ""


def satz(u: str, r: float | None) -> str:
    """„Gute Zahlen, aber die Aktie fällt“"""
    if r is None:
        return _WORT[u]
    if abs(r) < RUHIG:
        return f"{_WORT[u]}, die Aktie bewegt sich bisher kaum"
    dagegen = (u == "gut" and r < 0) or (u == "schlecht" and r > 0)
    return f"{_WORT[u]}, {'aber ' if dagegen else ''}die Aktie {'steigt' if r > 0 else 'fällt'}"


def richtung(u: str, r: float | None) -> int:
    """+1 gut für die Aktie, −1 schlecht, 0 offen. Was zählt, ist der Kurs. Nur solange er stillhält, zählen die Zahlen."""
    if r is not None and abs(r) >= RUHIG:
        return 1 if r > 0 else -1
    return {"gut": 1, "schlecht": -1}.get(u, 0)


def _lage(seite: int) -> str:
    return " – eher gut 📈" if seite > 0 else " – eher schlecht 📉" if seite < 0 else ""


def _zitate(z: dict) -> list[dict]:
    """Welche Schlagzeilen stehen dabei? Ohne Zahlen die erste. Dann die über den Ausblick, wenn der nur in einem Artikel steht: Sonst versteht
    niemand, warum lauter gute Zahlen „gemischt“ sind. Und eine über das, was sonst noch im Bericht steht."""
    alle, zahlen = z.get("artikel", []), z.get("zahlen", {}).values()
    zitate = [] if zahlen else alle[:1]
    if not any(a for _, _, a in zahlen) and (mehr := next((a for a in alle if a["s"][1]), None)) and mehr not in zitate:
        zitate = [*zitate, mehr]
    return [*zitate, *z.get("auch", [])[:1]]


def _rang(name: str) -> int:
    """Umsatz und Gewinn je Aktie zuerst, dann die Sparten."""
    return 0 if re.fullmatch(r"(?:Ausblick )?Umsatz(?: Q\d| Gesamtjahr)?", name) else 1 if "je Aktie" in name else 2


# ---------------------------------------------------------------- Der Abend
class Zahlenabend:
    """Teil der LiveEngine. zustand["abend"]: {tag, wer: {Kürzel: siehe unten}, ende}
    Je Aktie: v Tag nur geschätzt · seit erstes Zeichen · da erste Nachricht · zahlen {Name: [Text, Wirkung, Ausblick?]} · wo [Quelle, Zeit] der Zahlen ·
    artikel [{t Titel, q Quelle, z Zeit, l Link, s [Urteil über das Ergebnis, über den Ausblick]}] · auch: ebenso, was sonst noch im Bericht steht ·
    raus [{t, u, r}] was schon gemeldet ist"""

    _abend_blick: datetime | None = None

    def _abend_merken(self, jetzt: datetime) -> None:
        """Wessen Zahlen kommen heute nach Börsenschluss? Bis dahin gilt der Kalender. Danach bleibt es dabei: Dort steht dann vielleicht schon das nächste Quartal."""
        schluss, heute, alt = us_schluss_berlin(jetzt), jetzt.date().isoformat(), self.zustand.get("abend") or {}
        if schluss is None or not self.cfg["live"].get("zahlen_abend", True) or (alt.get("tag") == heute and jetzt >= schluss):
            return
        wer = {t.symbol: {"v": 1} if t.geschaetzt else {} for t in self.kalender(jetzt).termine
               if t.art == "zahlen" and t.datum == heute and t.symbol in self.namen and self._abends(t, jetzt)}
        self.zustand["abend"] = {"tag": heute, "wer": wer}

    def _abends(self, t, jetzt: datetime) -> bool:
        """Nach Börsenschluss? Steht es nicht dabei, kommt es so wie die letzten Male."""
        if t.zusatz:
            return "nach" in t.zusatz
        frueher = (self.zahlen_spruenge(jetzt).get(t.symbol) or [])[-3:]
        return len(frueher) == 3 and all(x[1] == spruenge.NACH for x in frueher)

    def _abend_heute(self, jetzt: datetime) -> dict[str, dict]:
        a = self.zustand.get("abend") or {}
        return a.get("wer") or {} if a.get("tag") == jetzt.date().isoformat() else {}

    def abend(self, jetzt: datetime) -> dict[str, dict]:
        """Ab Börsenschluss: die Aktien, deren Zahlen heute kommen. Vorher und an allen anderen Tagen leer."""
        schluss = us_schluss_berlin(jetzt)
        return self._abend_heute(jetzt) if schluss and jetzt >= schluss else {}

    def nachtschicht(self, jetzt: datetime) -> bool:
        """Läuft das System gerade nur wegen der Zahlen noch?"""
        return bool(self.abend(jetzt)) and (22, 20) <= (jetzt.hour, jetzt.minute) < ENDE

    def zahlen_fenster(self, jetzt: datetime) -> bool:
        """Von kurz vor Börsenschluss bis zum Ende: Da übergibt ein Lauf nicht an den nächsten."""
        schluss = us_schluss_berlin(jetzt)
        return bool(self._abend_heute(jetzt)) and schluss is not None and jetzt >= schluss - timedelta(minutes=10)

    def _abend_ueblich(self, symbol: str, jetzt: datetime) -> tuple[float, int]:
        """(So weit ging es am Tag nach den Zahlen im Schnitt, bei so vielen Berichten) – dieselbe Rechnung wie im Kalender der App."""
        q = self.zahlen_spruenge(jetzt).get(symbol) or []
        return (sum(abs(x[5]) for x in q) / len(q) / 1000, len(q)) if len(q) >= 3 else (0.0, 0)

    def abend_hinweis(self, jetzt: datetime) -> str:
        """Für die Abendbilanz, solange Trade Republic noch offen hat."""
        wer, schluss = self._abend_heute(jetzt), us_schluss_berlin(jetzt)
        if not wer or schluss is None or jetzt >= schluss:
            return ""
        z = [f"📊 Heute nach {schluss:%H} Uhr kommen {'voraussichtlich ' if all(x.get('v') for x in wer.values()) else ''}die Zahlen von {und([self.namen[s] for s in wer])}. "
             "Ich bleibe deshalb bis kurz vor Mitternacht wach und schreibe dir, ob sie gut oder schlecht sind."]
        weit = [(self.namen[s], *w) for s in wer if (w := self._abend_ueblich(s, jetzt))[1]]
        if len(wer) == 1 and weit:
            z.append(f"Nach den letzten {weit[0][2]} Zahlen ging es im Schnitt um {prozent(weit[0][1], 1)} hoch oder runter.")
        elif weit:
            z.append("So weit ging es nach den letzten Zahlen im Schnitt: " + " · ".join(f"{n} {prozent(w, 1)}" for n, w, _ in weit))
        z.append("Trade Republic schließt um 22 Uhr. Ein Schein mit hohem Hebel kann danach über Nacht wertlos werden, und du kannst ihn nicht mehr verkaufen.")
        return "\n".join(z)

    def _abend_zieht(self, bewegung: float, jetzt: datetime) -> str:
        """„Meta“: Wer hat nach den Zahlen gerade deutlich in dieselbe Richtung reagiert? Andere Aktien ziehen dann oft mit."""
        werte = {s: self._ausserboerslich(s) for s in self.abend(jetzt)}
        return und([self.namen[s] for s, x in werte.items() if x and x["frisch"] and abs(x["veraenderung"]) >= RUHIG and x["veraenderung"] * bewegung > 0])

    # ------------------------------------------------------------ Einsammeln
    def _abend_sammeln(self, m: Meldung, a: dict | None, e: Einordnung, zahlen: list, jetzt: datetime) -> bool:
        """Gehört diese Nachricht zu den Zahlen von heute Abend? Dann wartet sie auf die gemeinsame Meldung. Kleinkram zur selben Aktie fällt weg:
        Der Kurs springt jetzt wegen der Zahlen, und es sähe so aus, als läge es daran. Große Nachrichten gehen ihren normalen Weg."""
        z = self.abend(jetzt).get(a["symbol"]) if a else None
        if z is None or m.zeit < us_schluss_berlin(jetzt) - timedelta(minutes=1) or e.klasse in chefs.NAMEN or isinstance(m, Beitrag):
            return False
        for n in zahlen:
            z.setdefault("zahlen", {}).setdefault(n.name, [n.text, n.wirkung, n.ausblick])
        if zahlen:
            z.setdefault("wo", [m.quelle, m.zeit.isoformat()])
            return True
        seite = _ERGEBNIS.get(e.klasse) or _AUSBLICK.get(e.klasse)
        if not seite and e.klasse not in _AUCH:
            return e.wirkung < 3 or e.klasse == "Vorläufige Zahlen"
        liste = z.setdefault("artikel" if seite else "auch", [])
        if serioes(m.quelle) and len(liste) < 5:
            liste.append({"t": m.titel, "q": m.quelle, "z": m.zeit.isoformat(), "l": m.link})
            if seite:  # „Netflix tops estimates, but outlook disappoints“ sagt beides
                anders = 0 if e.stimmung else -seite
                liste[-1]["s"] = [seite, anders] if e.klasse in _ERGEBNIS else [anders, seite]
        return True

    # ------------------------------------------------------------ Melden
    def _zahlen_abend(self, jetzt: datetime) -> None:
        abend = self.abend(jetzt)
        if not abend or self.zustand["pause"] or (self._abend_blick and jetzt - self._abend_blick < TAKT):
            return
        self._abend_blick = jetzt
        for symbol, z in abend.items():
            x = self._ausserboerslich(symbol)
            r = x["veraenderung"] if x and x["frisch"] else None
            ueblich = self._abend_ueblich(symbol, jetzt)[0]
            if self._abend_faellig(z, r, ueblich, jetzt):
                self._abend_melden(symbol, z, x if r is not None else None, r, jetzt)
        if (jetzt.hour, jetzt.minute) >= BILANZ and not self.zustand["abend"].get("ende"):
            self.zustand["abend"]["ende"] = True
            self._abend_ergebnis(abend, jetzt)

    def _abend_faellig(self, z: dict, r: float | None, ueblich: float, jetzt: datetime) -> bool:
        """Ist genug da für eine Meldung, oder hat sich seit der letzten etwas geändert?"""
        # Einem einzelnen Artikel ohne Reaktion des Kurses traut es nicht: Vielleicht geht es darin noch um das letzte Quartal
        artikel = len(z.get("artikel", []))
        inhalt = bool(z.get("zahlen")) or artikel >= 2 or (artikel == 1 and r is not None and abs(r) >= RUHIG)
        def seit(feld: str) -> timedelta:
            return jetzt - datetime.fromisoformat(z.setdefault(feld, jetzt.isoformat()))
        beisammen = inhalt and seit("da") >= (EILIG if jetzt.hour < 22 else SAMMELN)
        raus = z.get("raus") or []
        if not raus:
            if inhalt:
                z.setdefault("seit", z["da"])
                return beisammen
            if r is None or abs(r) < max(0.015, 0.3 * ueblich):
                z.pop("seit", None)
                return False
            return seit("seit") >= NUR_KURS
        letzte = raus[-1]
        if len(raus) >= HOECHSTENS:
            return False
        if not letzte["u"] and beisammen:  # bisher wusste es nur der Kurs
            return True
        return jetzt - datetime.fromisoformat(letzte["t"]) >= PAUSE and (
            (beisammen and urteil(z) != letzte["u"]) or _gedreht(letzte["r"], r, max(0.02, 0.4 * ueblich)))

    def _abend_melden(self, symbol: str, z: dict, x: dict | None, r: float | None, jetzt: datetime) -> None:
        name, w, u, vorher = self.namen[symbol], self._waehrung(symbol), urteil(z), (z.get("raus") or [None])[-1]
        preis = f"Kurs {eur(x['kurs'], symbol=w)}" if x else ""
        zeit = datetime.fromisoformat(z["seit"])
        if vorher and vorher["u"] == u:  # nur der Kurs hat gedreht
            um = f"{datetime.fromisoformat(vorher['t']).astimezone(BERLIN):%H:%M}"
            zeilen = [f"📊 {name} nach den Zahlen: jetzt {pm_prozent(r)}{_lage(richtung(u, r))}",
                      (f"Um {um} waren es noch {pm_prozent(vorher['r'])}. " if vorher["r"] is not None and abs(vorher["r"]) >= RUHIG else f"Um {um} hatte sich der Kurs noch kaum bewegt. ") + preis]
        else:
            zahlen = sorted(z.get("zahlen", {}).items(), key=lambda n: (n[1][2], _rang(n[0])))
            zeilen = [f"📊 {name}: {satz(u, r)}{_lage(richtung(u, r))}", *(f"• {text}" for _, (text, _, _) in zahlen[:7])]
            if zahlen:
                zeilen.append(f"{z['wo'][0]}, {vor_minuten(datetime.fromisoformat(z['wo'][1]), jetzt)}")
            for a in _zitate(z):
                zeilen += [f"„{a['t']}“", f"{a['q']}, {vor_minuten(datetime.fromisoformat(a['z']), jetzt)}"]
            if x:
                zeilen.append(f"{preis} · seit Börsenschluss {pm_prozent(r)}")
            if not u:
                zeilen.append("Die genauen Werte habe ich noch nicht. Sobald eine Quelle sie meldet, schreibe ich dir.")
            weit, anzahl = self._abend_ueblich(symbol, jetzt)
            if anzahl:
                zeilen.append(f"Zum Vergleich: Nach den letzten {anzahl} Zahlen ging es im Schnitt um {prozent(weit, 1)} hoch oder runter.")
            if r is not None and abs(r) >= RUHIG and (mit := [f"{n} {pm_prozent(v)}" for s, n, v in self._bewegt(set(self.abend(jetzt))) if abs(v) >= RUHIG and v * r > 0]):
                zeilen.append("Es bewegen sich mit: " + " · ".join(mit[:4]))
        if jetzt.hour >= 22:
            zeilen.append(wieder_offen(jetzt))
        z.setdefault("raus", []).append({"t": jetzt.isoformat(), "u": u, "r": r})
        self._abend_gemeldet(symbol, z, richtung(u, r), jetzt)
        zubehoer = {"art": "news", "symbol": symbol, "link": next((a["l"] for a in z.get("artikel", [])), ""), "chart": self._chart(symbol, jetzt, marken=[Marke(zeit, f"Zahlen {zeit.astimezone(BERLIN):%H:%M}")])}
        drin = {h: d[symbol] for h, d in self.zustand.get("drin_app", {}).items() if symbol in d} if self.app is not None else {}
        for handy, d in drin.items():  # Wer die Aktie selbst gekauft hat, liest dazu, was das für den eigenen Schein heißt
            with self._nur_fuer(handy):
                self.senden("\n".join([zeilen[0], *([mein] if x and (mein := self._abend_schein(d, x["kurs"], jetzt)) else []), *zeilen[1:]]), **zubehoer)
        self.senden("\n".join(zeilen), **zubehoer, ohne=tuple(drin))

    def _abend_schein(self, d: dict, kurs: float, jetzt: datetime) -> str:
        t = PapierTrade(**d["trade"])
        if t.ko and t.vz * (kurs - t.ko) <= 0:
            return (f"❗ Dein Schein ({t.richtung.title()}): Der Kurs ist {'unter' if t.vz > 0 else 'über'} deinem Knock-out (etwa {eur(t.ko, symbol=t.waehrung)}). "
                    "Ist er das auch noch, wenn die US-Börse wieder öffnet, ist der Schein wertlos.")
        r = Papierdepot.rendite(t, kurs, jetzt, self.cfg)
        return f"💼 Dein Schein ({t.richtung.title()}) stünde bei diesem Kurs ungefähr bei {pm_prozent(r, 0)} ({pm_eur(t.einsatz * r)})."

    def _abend_gemeldet(self, symbol: str, z: dict, seite: int, jetzt: datetime) -> None:
        """Die Artikel dazu wiederholen am nächsten Morgen nur, was hier schon stand."""
        zahlen, artikel = z.get("zahlen", {}), next(iter(z.get("artikel", [])), {})
        self.zustand["zahlen"] = {**self.zustand.get("zahlen", {}), **{f"{symbol}|{name}": jetzt.isoformat() for name in zahlen}}
        titel = artikel.get("t") or next((text for text, _, _ in zahlen.values()), "Quartalszahlen")
        for klasse in (*_ERGEBNIS, *_AUSBLICK):
            self._gedaechtnis.merken(titel, symbol, klasse, jetzt)
        self._news_merken(Meldung(titel, artikel.get("l", ""), artikel.get("q", ""), jetzt), {"symbol": symbol}, Einordnung(KLASSE, 2, 0.5 * seite, False), 0.5 * seite, False, jetzt)

    def _abend_ergebnis(self, abend: dict[str, dict], jetzt: datetime) -> None:
        """Ohne Ton: Wie steht es am Ende des Abends?"""
        kopf, zeilen = [], []
        for symbol, z in abend.items():
            x, name = self._ausserboerslich(symbol), self.namen[symbol]
            r = x["veraenderung"] if x and x["frisch"] else None
            if not z.get("raus"):
                zeilen.append(f"• {name}: Ich habe heute Abend keine Zahlen gefunden." + (f" Der Kurs steht bei {pm_prozent(r)}." if r is not None else ""))
                continue
            kopf.append(name + (f" {pm_prozent(r)}" if r is not None else ""))
            zeilen.append(f"• {name}: {satz(urteil(z), r).replace(' bisher', '')}.")
        zeilen = [f"📊 Zahlen-Abend: {' · '.join(kopf) or 'nichts gefunden'}", *zeilen]
        if kopf:
            zeilen.append("Verglichen mit dem Börsenschluss. Bis zum nächsten US-Start kann sich das noch drehen.")
        self.senden("\n".join(zeilen), art="news", symbol=next(iter(abend)) if len(abend) == 1 else "", leise=True)

    # ------------------------------------------------------------ App
    def _abend_stand(self, jetzt: datetime) -> list[list]:
        """Für die Startseite der App: [Kürzel, Schlusskurs, Urteil]. „?“ heißt, dass noch nichts da ist, „“, dass es nur der Kurs verrät."""
        return [[s, round(x["schluss"], 2), urteil(z) if z.get("raus") else "?"] for s, z in self.abend(jetzt).items() if (x := self._ausserboerslich(s))]


def _gedreht(alt: float | None, r: float | None, grenze: float) -> bool:
    """Steht die Aktie jetzt ganz anders da als in der letzten Meldung?"""
    return r is not None and abs(r) >= grenze and (alt is None or abs(alt) < RUHIG or alt * r < 0)
