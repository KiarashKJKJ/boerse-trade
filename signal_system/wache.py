"""Die Wache: Nachts und am Wochenende schläft das System. Dann sieht immer wieder ein kurzer Lauf nach, ob etwas ganz Großes passiert ist,
und nur dann klingelt es. Geplant ist das alle Viertelstunde, GitHub startet solche Läufe aber oft erst nach 40 bis 70 Minuten.

Kurse, an denen man die Wirkung ablesen könnte, gibt es zu diesen Zeiten kaum. Deshalb ist die Wache streng:
  * Es zählt nur die höchste Stufe: neue Zölle, Krieg, Waffenruhe, ein Zinsentscheid außer der Reihe, eine Übernahme bei einer deiner Aktien …
  * Schreibt Trump selbst, reicht das. Alles andere müssen zwei verschiedene Häuser melden, etwa Reuters und CNBC.
  * Was vorher schon bekannt war, kommt nicht noch einmal. Neu ist erst der nächste Schritt (ein anderes Land, eine andere Prozentzahl).
  * Höchstens drei Meldungen in zwölf Stunden klingeln, weitere stehen nur in der Liste.
Dazu ein Blick auf den Nasdaq-Future, der fast rund um die Uhr läuft: Bewegt er sich stark, ist etwas passiert, auch wenn keine Regel passt.
Am Wochenende legt die Wache außerdem morgens und abends die Charts und die Startseite der App neu hin.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

from . import chefs, eilnews, marktnews, warum
from .alarme import reaktion
from .intraday import ausserboerslich
from .kurse import Kursspeicher, live_symbole
from .live_logik import letzter_us_schluss, wieder_offen
from .report import pm_prozent, und
from .sofort import speicher_aktivieren, vor_minuten
from .trump import Beitrag

BERLIN, NEW_YORK = ZoneInfo("Europe/Berlin"), ZoneInfo("America/New_York")
QUELLEN = {"Telegram marketfeed", "Telegram financialjuice", "CNBC", "MarketWatch", "Investing.com", "Trump", "Trump 2", "Trump Archiv"}
THEMEN = ('(Trump OR tariffs OR "trade deal" OR China OR Taiwan OR Iran OR Hormuz OR ceasefire OR Fed OR "credit rating" OR "bank failure" '
          'OR "stock futures" OR "export controls")')
FENSTER = timedelta(hours=3)       # so weit zurück zählt eine Meldung als neu: So lange darf sich das zweite Haus Zeit lassen
HOECHSTENS = timedelta(hours=6)    # … und so weit, wenn GitHub Läufe ausgelassen hat
RUHE = timedelta(hours=12)         # so lange nicht mehr gehört: Dann ist es wieder eine neue Geschichte
LAUT = 3                           # so viele Meldungen klingeln in zwölf Stunden
FORM = 2                           # steckt in den Charts oder im Stand für die App etwas Neues, geht die Zahl hoch: Dann legt die Wache sie gleich noch einmal hin
FRISCH = timedelta(minutes=35)     # ältere Kurse zeigen keine Reaktion (Yahoo liefert Futures rund elf Minuten verspätet)
SPRUNG = 0.02                      # so weit muss sich der Nasdaq-Future seit dem US-Schluss bewegt haben

_HAEUSER = (  # (Name in der Meldung, Muster). Wall Street Journal, Barron's und MarketWatch gehören zusammen, und die Eildienste schreiben alle dieselben Zeilen ab
    ("Eildienst", r"marketfeed|financialjuice|investinglive"),
    ("Reuters", r"reuters"), ("Bloomberg", r"bloomberg"), ("CNBC", r"cnbc"), ("Wall Street Journal", r"wall street journal|\bwsj\b|barron|marketwatch|dow jones"),
    ("Financial Times", r"financial times|\bft\b"), ("AP", r"associated press|\bap\b"))
_ORTE = tuple((name, re.compile(muster)) for name, muster in (  # für jede Schlagzeile, englisch oder deutsch
    ("USA", r"\bUS\b|\bU\.S\.|United States|\bUSA\b"), ("Iran", r"\bIran"), ("Israel", r"\bIsrael"), ("Hormus", r"\bHorm[uo][zs]"), ("Katar", r"\b(?:Qatar|Katar)"),
    ("Saudi-Arabien", r"\bSaudi"), ("Taiwan", r"\bTaiwan"), ("China", r"\bChin(?:a|ese)|Beijing|Peking"), ("Russland", r"\bRuss|Moscow|Kremlin"), ("Ukraine", r"\bUkrain|Kyiv"),
    ("Nato", r"\bN(?:ATO|ato)\b|\bPol(?:and|ish|en)\b"), ("Nordkorea", r"North Korea|Nordkorea|Pyongyang"), ("Südkorea", r"South Korea|Südkorea"), ("Japan", r"\bJapan"),
    ("Europa", r"\bEU\b|\bEurop"), ("Kanada", r"\b[CK]anad"), ("Mexiko", r"\bMexi"), ("Indien", r"\bIndi[ae]"), ("Venezuela", r"\bVenezuel"), ("Atom", r"\b(?:[Nn]uclear|Atom)")))
_FED_CHEF_GEHT = re.compile(r"\b(?:powell|warsh|fed(?:eral reserve)? chair\w*)\b.{0,40}\b(?:resign\w*|fired|steps? down|stepping down|removed|ousted|dies|dead)\b|"
                            r"\b(?:fires|removes|ousts|dismisses)\b.{0,30}\b(?:powell|warsh|fed(?:eral reserve)? chair)", re.IGNORECASE)
_CEO = re.compile(r"\b(?:ceo|chief executive)\b", re.IGNORECASE)
_GROSSES_VERBOT = re.compile(r"\bexport|\bchips?\b|\bChin(?:a|ese)\b|\bBeijing\b|\bU\.?S\.?\b|\bCongress|\bSenate|\bWhite House|\bTrump|\bEU\b|\bEuropean (?:Union|Commission)")


def haus(quelle: str) -> str:
    """Wer berichtet? „The Wall Street Journal“ und „MarketWatch“ sind ein Haus, zwei Feeds von CNBC auch."""
    return next((name for name, muster in _HAEUSER if re.search(muster, quelle, re.IGNORECASE)), quelle)


def gross(e: eilnews.Einordnung, titel: str) -> bool:
    """Wichtig genug, um nachts oder am Wochenende zu klingeln?"""
    if e.klasse in (marktnews.DATEN, "Trump kündigt Auftritt an") or (e.klasse == "Exportregeln und Verbote" and not _GROSSES_VERBOT.search(titel)):
        return False  # zuletzt etwa: Ein niederländisches Gericht verbietet die Brille von Meta
    return e.wirkung >= 3 or e.klasse == "Neue Führung der Notenbank" or (e.klasse == "Streit um die Notenbank" and bool(_FED_CHEF_GEHT.search(titel))) \
        or (e.klasse == chefs.GEHT and e.wirkung == 2 and bool(_CEO.search(titel)))


def schritte(titel: str, klasse: str, symbol: str) -> set[str]:
    """Woran sich zeigt, dass eine bekannte Geschichte weitergeht: beim ganzen Markt andere Länder und Prozentzahlen, bei einer Firma siehe eilnews."""
    if symbol != "_MARKT":
        return eilnews._schritte(titel, klasse)
    prozent = {x.replace(" ", "") for x in re.findall(r"\d+(?:[.,]\d+)?\s?%", titel)} if klasse.startswith("Zölle") else set()
    return prozent | {name for name, muster in _ORTE if muster.search(titel)}


def future_laeuft(jetzt: datetime) -> bool:
    """Der Nasdaq-Future wird von Sonntag 18 Uhr bis Freitag 17 Uhr New Yorker Zeit gehandelt, jeden Tag mit einer Stunde Pause ab 17 Uhr."""
    ny = jetzt.astimezone(NEW_YORK)
    tag, h = ny.weekday(), ny.hour
    return h != 17 and tag != 5 and not (tag == 6 and h < 18) and not (tag == 4 and h > 17)


def _iso(zeit: datetime) -> str:
    return zeit.astimezone(timezone.utc).isoformat(timespec="seconds")


class Wache:
    """runde() sieht einmal nach. Ein Lauf, der sowieso wartet, ruft das alle paar Minuten auf."""

    def __init__(self, cfg: dict, engine, quellen: list[eilnews.Quelle] | None = None):
        self.cfg, self.engine = cfg, engine
        self.z: dict = engine.zustand.setdefault("wache", {})
        self._gesagt: dict[str, dict] = self.z.setdefault("gesagt", {})  # „_MARKT|Zölle“ -> zuletzt gehört (t), gemeldet (a), Schritte (s), Häuser (h)
        self._fest = quellen
        self._immer = [q for q in eilnews.quellen_aus_config(cfg) if q.name in QUELLEN and not q.nur_bei] if quellen is None else quellen
        self._beginn: datetime | None = None

    @property
    def _erste(self) -> bool:
        """Ist das System gerade erst schlafen gegangen? Dann zuerst nachsehen, was da schon bekannt war."""
        return self.z.get("bis", "") <= self.z.get("ab", "")

    # ------------------------------------------------------------ Eine Runde
    def runde(self, uhr, schlafen) -> int:
        """Einmal nachsehen und melden, was wirklich groß ist. Währenddessen kommen die Anmeldungen der Handys an. Rückgabe: so viele Meldungen."""
        self._beginn = self._beginn or uhr()
        self.engine._nachsenden(uhr())
        meldungen = self._holen()
        if (app := self.engine.app) is not None:
            schlafen(max(0.0, 15 - (uhr() - self._beginn).total_seconds()))
            for f in app.fragen():  # Fragen beantwortet nur das laufende System. Wer die Mitteilungen neu eingeschaltet hat, behält seine Käufe
                if f["name"] == "umzug" and f["von"]:
                    self.engine._umziehen(f["arg"], f["von"])
        gemeldet = self.auswerten(meldungen, uhr())
        self._startseite(uhr())
        self.engine.statistik_hinlegen(uhr())  # am Sonntag frisch gerechnet
        self.engine.versand_abwarten()
        return gemeldet

    def _startseite(self, jetzt: datetime) -> None:
        """Samstags und sonntags, morgens und abends: ntfy hebt die Charts der App nur zwölf Stunden auf, der letzte Stand ist vom Freitag."""
        engine, zuletzt = self.engine, self.z.get("stand") if self.z.get("form") == FORM else None
        if engine.app is None or jetzt.weekday() < 5 or not 8 <= jetzt.hour < 22 or (zuletzt and jetzt - datetime.fromisoformat(zuletzt) < timedelta(hours=10)):
            return
        speicher = Kursspeicher(live_symbole(self.cfg), log=engine.log, strom=False)
        if not speicher.aktualisieren():
            return  # beim nächsten Mal
        speicher.lange_laden()
        speicher_aktivieren(engine, speicher)
        try:
            engine.stimmung(jetzt)  # rechnet im Hintergrund
            if engine._stimmung_neu is not None:
                wait([engine._stimmung_neu], timeout=90)
            engine.feierabend(jetzt, nachlesen=self._fest is None)
            self.z.update(stand=_iso(jetzt), form=FORM)
        finally:
            speicher_aktivieren(engine, None)

    def _suche(self, stunden: int) -> list[eilnews.Quelle]:
        """Google News, nur große Redaktionen: einmal die Themen, die alles bewegen, einmal deine Aktien."""
        firmen = "(" + " OR ".join(f'"{a["name"]}"' if " " in a["name"] else a["name"] for a in self.cfg["watchlist"]) + ")"
        return [eilnews.Quelle(f"Google {was} {stunden}h", 600, eilnews._feed("https://news.google.com/rss/search?q=" + quote_plus(
                    f"{worte} when:{stunden}h ({eilnews._GROSSE_SEITEN})") + "&hl=en-US&gl=US&ceid=US:en", "Google News", versuche=3))
                for was, worte in (("Themen", THEMEN), ("Aktien", firmen))]

    def _holen(self) -> list:
        """Alle Quellen einmal, gleichzeitig. Fällt eine aus, müssen die anderen reichen."""
        quellen = self._immer + ([] if self._fest is not None else self._suche(3) + (self._suche(24) if self._erste else []))
        pool = ThreadPoolExecutor(max_workers=12)
        laufend = {pool.submit(q.aktuell): q.name for q in quellen}
        fertig, _ = wait(laufend, timeout=45)
        pool.shutdown(wait=False, cancel_futures=True)
        meldungen, fehlt = [], []
        for f, name in laufend.items():
            if f not in fertig or f.exception():
                fehlt.append(f"{name} ({eilnews._fehlername(f.exception()) if f in fertig else 'zu langsam'})")
            else:
                meldungen += f.result()
        self.engine.log(f"Wache: {len(meldungen)} Meldungen aus {len(quellen) - len(fehlt)} von {len(quellen)} Quellen" + (f", nicht erreicht: {', '.join(fehlt)}" if fehlt else ""))
        return meldungen

    def _ab(self, jetzt: datetime) -> datetime:
        """Ab wann eine Meldung neu ist. Was kam, während das System lief, hat es selbst gemeldet oder für zu klein gehalten."""
        bis, ende = (datetime.fromisoformat(self.z[k]) if self.z.get(k) else None for k in ("bis", "ab"))
        ab = max(min(jetzt - FENSTER, bis - timedelta(minutes=30)) if bis else jetzt - FENSTER, jetzt - HOECHSTENS)
        return max(ab, ende - timedelta(minutes=10)) if ende else ab

    # ------------------------------------------------------------ Was ist neu, was ist groß?
    def auswerten(self, meldungen: list, jetzt: datetime) -> int:
        ab, watchlist = self._ab(jetzt), self.cfg["watchlist"]
        if self._erste:  # Was das System zuletzt gemeldet hat, ist bekannt
            for x in self.engine.zustand["news_gesendet"]:
                zeit = datetime.fromisoformat(x["zeit"])
                self._merken(x["symbol"], [x["klasse"]], schritte(x["titel"], x["klasse"], x["symbol"]), zeit, gemeldet=zeit)
        treffer = []
        for m in meldungen:
            if m.zeit > jetzt + timedelta(minutes=10):
                continue
            if not isinstance(m, Beitrag):
                m.titel = eilnews.saeubern(m.titel, watchlist)
            gelesen = self._lesen(m)
            warum.merken(self.engine.zustand["gruende"], m, watchlist, [(a, e, []) for a, e in gelesen])  # falls die Kurse am Morgen woanders stehen
            treffer += [(m, a, e) for a, e in gelesen if gross(e, m.titel)]
        warum.aufraeumen(self.engine.zustand["gruende"], jetzt)
        self._presse([x for x in treffer if x[0].zeit <= ab and not isinstance(x[0], Beitrag)], jetzt, neu=False)
        for b, a, _ in (x for x in treffer if x[0].zeit <= ab and isinstance(x[0], Beitrag)):
            self._merken(*self._wovon(b, a), b.zeit)
        neue = [x for x in treffer if x[0].zeit > ab]
        gemeldet = self._trump([x for x in neue if isinstance(x[0], Beitrag)], jetzt) + self._presse([x for x in neue if not isinstance(x[0], Beitrag)], jetzt)
        gemeldet += self._nasdaq([x for x in neue if x[1] is None], jetzt)
        self.z["bis"] = _iso(jetzt)
        for k in [k for k, x in self._gesagt.items() if jetzt - datetime.fromisoformat(x["t"]) > RUHE]:
            self._gesagt.pop(k)
        self.engine.log(f"Wache: {len(neue)} große Schlagzeilen seit {ab.astimezone(BERLIN):%a %H:%M}, {gemeldet} gemeldet")
        return gemeldet

    def _lesen(self, m) -> list[tuple]:
        """Wie im laufenden System. Dort zählen Meldungen über den ganzen Markt nur aus schnellen Quellen, hier aus jeder großen Redaktion."""
        treffer = eilnews.einordnungen(m, self.cfg["watchlist"])
        if not treffer and not isinstance(m, Beitrag) and eilnews.serioes(m.quelle) and not eilnews.ist_muell(m.titel, m.quelle) and (e := eilnews.fuer_alle(m)):
            return [(None, e)]
        return treffer

    def _wovon(self, b: Beitrag, a: dict | None) -> tuple[str, tuple[str, ...], set[str]]:
        symbol = a["symbol"] if a else "_MARKT"
        return symbol, b.lesart.klassen or (b.lesart.klasse,), schritte(b.merktext, b.lesart.klasse, symbol)

    def _merken(self, symbol: str, klassen, neue_schritte: set[str], zeit: datetime, haeuser: int = 1, gemeldet: datetime | None = None) -> None:
        for klasse in klassen:
            alt = self._gesagt.get(k := f"{symbol}|{klasse}", {})
            self._gesagt[k] = {"t": max(alt.get("t", ""), _iso(zeit)), "s": sorted({*alt.get("s", []), *neue_schritte}), "h": max(alt.get("h", 0), haeuser),
                               **({"a": max(alt.get("a", ""), _iso(gemeldet))} if gemeldet else {"a": alt["a"]} if "a" in alt else {})}
            if "a" in self._gesagt[k]:  # Darüber wird weiter geschrieben: Das System soll es am nächsten Morgen noch wissen
                for x in self.engine.zustand["news_gesendet"]:
                    if x["symbol"] == symbol and x["klasse"] == klasse:
                        x["zeit"] = max(datetime.fromisoformat(x["zeit"]), zeit).isoformat()

    def _neu(self, symbol: str, klassen, neue_schritte: set[str], jetzt: datetime, haeuser: int = 0) -> bool:
        """Noch nicht bekannt, oder geht es weiter? Trump selbst (haeuser = 0) meldet jeden neuen Schritt, die Presse in den ersten zwölf Stunden
        nach einem Alarm keinen: Da steht dasselbe nur überall ein bisschen anders. Schreiben plötzlich doppelt so viele Häuser über etwas, das bisher
        eine Randnotiz war, ist etwas Neues passiert."""
        for klasse in klassen:
            alt = self._gesagt.get(f"{symbol}|{klasse}")
            if alt is None or jetzt - datetime.fromisoformat(alt["t"]) > RUHE:
                return True
            gerade = "a" in alt and jetzt - datetime.fromisoformat(alt["a"]) < RUHE
            if (neue_schritte - set(alt["s"]) and not (haeuser and gerade)) or (haeuser >= 4 and haeuser >= 2 * alt["h"] and not gerade):
                return True
        return False

    # ------------------------------------------------------------ Melden
    def _trump(self, treffer: list, jetzt: datetime) -> int:
        """Seine Beiträge kommen von mehreren Spiegeln, einer kürzt sie. Von mehreren zum selben Thema zählt der neueste."""
        beitraege: dict[str, tuple] = {}
        for x in sorted(treffer, key=lambda x: (x[0].ganz, x[0].zeit)):
            beitraege[x[0].spur] = x
        gemeldet, dran = 0, set()
        for b, a, e in sorted(beitraege.values(), key=lambda x: x[0].zeit, reverse=True):
            symbol, klassen, neues = self._wovon(b, a)
            neu = b.spur not in self.engine.zustand.get("trump", []) and self._neu(symbol, klassen, neues, jetzt) and not {(symbol, k) for k in klassen} <= dran
            dran |= {(symbol, k) for k in klassen}
            self._merken(symbol, klassen, neues, b.zeit, gemeldet=jetzt if neu else None)
            self.engine.log(f"Wache, Trump um {b.zeit.astimezone(BERLIN):%H:%M}: {b.merktext} ({'Meldung' if neu else 'schon bekannt'})")
            if neu:
                self._senden(b, a, e, jetzt)
                gemeldet += 1
        return gemeldet

    def _presse(self, treffer: list, jetzt: datetime, neu: bool = True) -> int:
        """Ein Haus allein kann sich irren oder eine alte Geschichte aufwärmen: Erst das zweite macht eine Meldung daraus.
        neu=False: Das alles war schon bekannt, bevor das System schlafen ging."""
        gruppen: dict[tuple[str, str], list] = {}
        for m, a, e in treffer:
            gruppen.setdefault((a["symbol"] if a else "_MARKT", e.klasse), []).append((m, a, e))
        gemeldet, dran = 0, set()
        for (symbol, klasse), gruppe in sorted(gruppen.items(), key=lambda g: max(x[2].wirkung for x in g[1]), reverse=True):
            haeuser = list(dict.fromkeys(haus(m.quelle) for m, _, _ in sorted(gruppe, key=lambda x: x[0].zeit)))
            neues = set().union(*(schritte(m.titel, klasse, symbol) for m, _, _ in gruppe))
            zuletzt = max(m.zeit for m, _, _ in gruppe)
            if len(haeuser) < 2:
                if "a" in self._gesagt.get(f"{symbol}|{klasse}", {}):  # schon gemeldet, und es wird weiter darüber geschrieben
                    self._merken(symbol, [klasse], neues, zuletzt)
                elif neu:
                    self.engine.log(f"Wache, {symbol} {klasse}: bisher nur {haeuser[0]} („{gruppe[0][0].titel[:120]}“)")
                continue
            melden = neu and self._neu(symbol, [klasse], neues, jetzt, len(haeuser)) and not (symbol != "_MARKT" and symbol in dran)
            self._merken(symbol, [klasse], neues, zuletzt, len(haeuser), gemeldet=jetzt if melden else None)
            if neu:
                self.engine.log(f"Wache, {symbol} {klasse}: {und(haeuser)} ({'Meldung' if melden else 'schon bekannt'})")
            if melden:
                m, a, e = max(gruppe, key=lambda x: (x[2].wirkung, eilnews.serioes(x[0].quelle), x[0].zeit))
                self._senden(replace(m, quelle=und(haeuser[:3])), a, e, jetzt)
                dran.add(symbol)
                gemeldet += 1
        return gemeldet

    def _raus(self, text: str, jetzt: datetime, **zubehoer) -> None:
        """Nachts normal statt dringend, damit „Nicht stören“ gilt. Nach drei Meldungen in zwölf Stunden nur noch leise."""
        if self.engine.zustand["pause"]:
            self.engine.log(f"Wache, Pause ist an: {text.splitlines()[0]}")
            return
        laute = [t for t in self.z.get("gesendet", []) if jetzt - datetime.fromisoformat(t) < timedelta(hours=12)]
        leise = len(laute) >= LAUT
        self.z["gesendet"] = laute + ([] if leise else [_iso(jetzt)])
        self.engine.senden(f"{text}\n{wieder_offen(jetzt)}", **{**zubehoer, "art": "wache", "leise": leise, "dringend": 7 <= jetzt.astimezone(BERLIN).hour < 23})

    def _senden(self, m, a: dict | None, e: eilnews.Einordnung, jetzt: datetime) -> None:
        engine, teile = self.engine, None
        if future_laeuft(jetzt):  # sonst wird nirgends gehandelt
            teile = engine._kerzen(a["symbol"] if a else engine._markt_symbol(jetzt), jetzt)
        frisch = bool(teile) and jetzt - teile[0].index[-1] < FRISCH
        thema = marktnews.zinsentscheid(m.titel) if a is None and e.klasse == "Zinsentscheid" and not isinstance(m, Beitrag) else ""
        text, zubehoer, stimmung, reagiert = engine._news_meldung({"m": m, "a": a, "e": e}, reaktion(teile[0], m.zeit) if frisch else None, jetzt,
                                                                  thema=thema, kurs=frisch)
        engine._news_merken(m, a, e, stimmung, reagiert, jetzt)
        # Wer den Trump-Alarm abgeschaltet hat, will auch nachts nichts von ihm
        ohne = [k for k, x in engine.app.abos.items() if "trump" in x.get("aus", [])] if isinstance(m, Beitrag) and engine.app is not None else ()
        self._raus(text, jetzt, **zubehoer, ohne=ohne)

    def _nasdaq(self, treffer: list, jetzt: datetime) -> int:
        """Bewegt sich der Nasdaq-Future seit dem US-Schluss um mehr als zwei Prozent? Je Nacht und Richtung einmal, danach erst wieder beim Doppelten."""
        engine = self.engine
        symbol = self.cfg["markt"].get("us_future") or "NQ=F"
        teile = engine._kerzen(symbol, jetzt) if future_laeuft(jetzt) else None
        x = ausserboerslich(teile[0]) if teile else None
        if not x or jetzt - x["zeit"] > FRISCH:
            return 0
        v, nacht, alt = x["veraenderung"], _iso(letzter_us_schluss(jetzt)), self.z.get("sprung") or {}
        bisher = alt["v"] if alt.get("t") == nacht and alt["v"] * v > 0 else 0.0
        engine.log(f"Wache, Nasdaq-Future: {pm_prozent(v)} seit dem US-Schluss")
        if abs(v) < max(SPRUNG, 2 * abs(bisher)):
            return 0
        self.z["sprung"] = {"t": nacht, "v": round(v, 4)}
        passend = [(m, e) for m, _, e in treffer if e.stimmung * v > 0]
        zeilen = [f"{'📈' if v > 0 else '📉'} Nasdaq-Future {pm_prozent(v)} seit Börsenschluss", "Er läuft auch nachts und zeigt, wo die US-Börse gerade öffnen würde."]
        if passend:
            m, _ = max(passend, key=lambda y: (y[1].wirkung, y[0].zeit))
            zeilen.append(f"Möglicher Grund: {m.merktext if isinstance(m, Beitrag) else f'„{m.titel}“'} ({m.quelle}, {vor_minuten(m.zeit, jetzt)})")
        self._raus("\n".join(zeilen), jetzt, chart=engine._chart(symbol, jetzt))
        return 1
