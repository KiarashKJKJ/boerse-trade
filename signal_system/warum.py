"""Warum bewegt sich die Aktie? Sucht, wann das meiste passiert ist, und die Nachricht, die dazu passt.

Ob es an der Aktie liegt, an ihrer Gruppe oder am ganzen Markt, rechnet die App selbst aus (app/warum.js), mit den laufenden Kursen. Von hier
kommen dazu: der Abschnitt mit der größten Bewegung und bis zu zwei Schlagzeilen, eine über die Aktie selbst und eine über den Markt oder ihre Gruppe.

Am meisten wert sind Schlagzeilen, die den Grund gleich mitliefern („Nvidia falls as …“). Sonst zählt, wie wichtig eine Nachricht ist, ob sie zur
Richtung passt und wie kurz vor dem Sprung sie kam. Beweisen lässt sich das nie: Die App schreibt deshalb „wahrscheinlich“ oder „vielleicht“.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median
from urllib.parse import quote_plus

import pandas as pd

from . import eilnews
from .kurse import nur_regulaer
from .trump import Beitrag

KLEIN = 0.003                         # bewegt sich die Aktie weniger, gibt es nichts zu erklären
FENSTER = timedelta(minutes=45)       # so lange darf ein Sprung dauern
ANTEIL = 0.45                         # so viel der ganzen Bewegung muss darin stecken, sonst ging es nach und nach
DAVOR, DANACH = timedelta(minutes=45), timedelta(minutes=20)  # so weit vor dem Sprung darf die Nachricht liegen, und so weit nach seinem Ende (manche Quelle ist langsam)
WAHRSCHEINLICH, VIELLEICHT = 5.5, 3.0  # Punkte
GROSS_DANACH = 0.01                   # nach Börsenschluss: ab dieser Bewegung geht es um sie, nicht mehr um den Handelstag
HOECHSTENS = {"_MARKT": 40, "": 10}   # so viele Schlagzeilen bleiben gemerkt, sonst je Aktie
GEMERKT = timedelta(days=4)           # am Sonntag zählt noch der Freitag, nach einem langen Wochenende der Donnerstag


# ---------------------------------------------------------------- Schlagzeilen, die den Grund selbst nennen
_RUNTER = (r"falls?|fell|falling|drops?|dropped|dropping|slides?|slid|sliding|sinks?|sank|sinking|tumbles?|tumbled|tumbling|slips?|slipped|plunges?|plunged|plunging|plummets?|plummeted|"
           r"declines?|declined|dips?|dipped|loses?|lost|retreats?|retreated|slumps?|slumped|crash(?:es|ed)?|skids?|sell[- ]?off|sells? off|sold off|(?:(?:trade|move|head|open|close|turn|go)s? |ends? |are |is )?(?:down|lower)|"
           r"(?:come|came|is|are) under pressure|fällt|fallen|verlier(?:t|en)|rutsch(?:t|en)|sink(?:t|en)|bricht ein|brechen ein|gibt nach|geben nach|unter druck|(?:pares?|trims?|erases?|gives? up|cuts?)(?: \w+)? gains")
_RAUF = (r"rises?|rose|rising|jumps?|jumped|jumping|gains?|gained|climbs?|climbed|climbing|surges?|surged|surging|soars?|soared|soaring|rall(?:y|ies|ied|ying)|pops?|popped|advances?|advanced|"
         r"rebounds?|rebounded|recovers?|recovered|bounces?|bounced|(?:(?:trade|move|head|open|close|turn|go)s? |ends? |are |is )?(?:up|higher)|steig(?:t|en)|spring(?:t|en)|klettert|klettern|"
         r"legt zu|legen zu|gewinn(?:t|en)|zieht an|ziehen an|erhol(?:t|en) sich|(?:pares?|trims?|erases?|cuts?|recoups?)(?: \w+)? losses")
# Danach muss es um den Kurs gehen: „falls 7% as …“, „rises after …“, aber nicht „loses antitrust appeal over …“ oder „down for thousands of users“
_WEITER = (r"(?=\W*(?:$|[$€]?\d|(?:as|after|on|amid|because|following|over|with|due|by|in|to|from|below|above|past|most|more|nearly|almost|about|around|another|again|further|"
           r"sharply|slightly|modestly|broadly|worldwide|globally|across|early|late|premarket|pre-market|after-hours|afterhours|today|while|and|but|ahead|before|since|against|under|double|single|"
           r"nach|nachdem|wegen|weil|aufgrund|da|auf|um|angesichts|deutlich|stark|kräftig|leicht|weiter|erneut|vorbörslich|nachbörslich|heute|fast|rund|mehr|zum|im|am|und)\b|"
           r"for (?:an? )?(?:second|third|fourth|fifth|sixth|\d)|(?:mon|tues|wednes|thurs|fri)day\b))")
_BEWEGT = re.compile(rf"\b(?:(?P<runter>{_RUNTER})|(?P<rauf>{_RAUF}))\b{_WEITER}", re.IGNORECASE)
_WEIL = re.compile(r"\b(?:as|after|on|amid|because(?: of)?|following|over|with|due to|by|nach|nachdem|wegen|weil|aufgrund|da|auf|angesichts)\b(?P<grund>.*)$", re.IGNORECASE)
_SCHIEBT = re.compile(r"\b(?:(?P<runter>drags?(?: down)?|dragged|knocks?|knocked|hits?|weighs? on|weighing on|pressures?|batters?|hammers?|rattles?|spooks?|roils?|sinks?|sank|crushes|"
                      r"belaste(?:t|n)|drückt|drücken)|(?P<rauf>lifts?|lifted|boosts?|boosted|fuels?|powers?|propels?|buoys?|treibt|beflügel(?:t|n))|(?P<offen>sends?|sent|pushes|pushed|sparks?|triggers?|schickt))\b", re.IGNORECASE)
_MARKT = re.compile(r"\b(?:stocks?|equities|wall (?:street|st)|nasdaq|s&p(?: 500)?|dow(?: jones)?|(?:stock )?futures|us-börsen?|aktienmarkt|aktien)\b", re.IGNORECASE)
_TECH = re.compile(r"\b(?:tech(?:nology)?|big tech|megacaps?|ai|mag(?:nificent)? ?(?:7|seven)|growth)\b[\w\s,-]*\b(?:stocks?|shares|names|trade|giants?|megacaps?)\b|\bbig tech\b|\btech-aktien\b", re.IGNORECASE)
_CHIPS = re.compile(r"\b(?:chip|chipmaker|semiconductor|semi)s?\b(?: \w+)? ?(?:stocks?|shares|names|index|sector|makers?|selloff|rally)?|\bchipmakers?\b|\bhalbleiter\w*|\bchip-?(?:aktien|werte\w*)\b|\bsox\b", re.IGNORECASE)
_ANDERSWO = re.compile(r"\b(?:asian?|asia[- ]pacific|european?|europe|eu|japan\w*|china|chinese|hong kong|(?:south )?korean?|kospi|taiwan\w*|taiex|indian?|sensex|nifty|uk|london|ftse|dax|cac|stoxx|nikkei|hang seng|"
                       r"canad\w+|tsx|australia\w*|asx|brazil\w*|mexic\w+|emerging|global|world|dollar|yields?|treasur\w+|bonds?|oil|crude|gold|silver|copper|bitcoin|crypto\w*|euro|yen|"
                       r"rare[- ]earths?|mining|miners?|defen[cs]e|energy|steel|solar|uranium|nuclear|bank(?:ing)?s?|airlines?|shipping|retail\w*|pharma\w*|drug\w*|biotech|health\w*|travel|auto\w*|homebuild\w+|housing|"
                       r"insur\w+|cruise|cannabis|space|quantum|small[- ]caps?|russell|meme|ev|software)\b", re.IGNORECASE)
# „Nvidia supplier SK Hynix falls …“, „Eli Lilly rival Novo Nordisk …“ handeln von einer anderen Firma
_ANDERE = re.compile(r"\b[\w.&'’]+(?:['’]s)?[ -](?:suppliers?|rivals?|partners?|backed|customers?|competitors?|challengers?|peers?|linked|zulieferer\w*|konkurrent\w*|rivale\w*)\b", re.IGNORECASE)
# „Nvidia says demand is up as …“, „Tesla deliveries drop after …“: Da bewegt sich etwas anderes als der Kurs
_SACHE = re.compile(r"\b(?:says?|said|sees|warns?|expects?|reports?|demand|sales|revenues?|profits?|orders?|shipments?|deliveries|prices?|costs?|spending|earnings|margins?|output|production|"
                    r"market share|capex|umsatz|gewinn|absatz|auslieferungen|nachfrage)\b(?!.*\b(?:stocks?|shares?|futures|aktien?)\b)", re.IGNORECASE)
_VIELLEICHT = re.compile(r"\b(?:could|may|might|would|will|if|should|set to|poised|likely|expected to|könnte\w*|dürfte\w*|why|how|when|what|is it|should you|warum|wieso)\b|\?|\b(?:since|in) (?:the past|\d{4}|\d+ (?:years?|months?))", re.IGNORECASE)
_NUR_ZAHL = re.compile(r"^\W*(?:\$|€)?\d[\d.,]*\s?(?:%|percent|points?|pct|prozent|punkte)?\W*$|^\W*(?:the |a )?(?:\w+ )?(?:day|week|month|year|monday|tuesday|wednesday|thursday|friday|tag|woche)\W*$", re.IGNORECASE)


def erklaert(titel: str, watchlist: list[dict]) -> list[tuple[str, int]]:
    """„Chip stocks slide as US weighs new export curbs“ → [("_CHIPS", −1)]: um wen es geht und wohin. Leer, wenn die Schlagzeile keinen Grund nennt,
    von anderswo erzählt oder nur vermutet."""
    titel = re.sub(r"\s+", " ", titel).strip()
    if _VIELLEICHT.search(titel):
        return []
    if (b := _BEWEGT.search(titel)) and (g := _WEIL.search(titel, b.end())) and len(g["grund"].split()) >= 2 and not _NUR_ZAHL.match(g["grund"]):
        if wer := _um_wen(titel[:b.start()], watchlist):
            return [(s, -1 if b["runter"] else 1) for s in wer]
    # „New chip curbs weigh on Nvidia“, „Tariff threat sends stocks tumbling“: Der Grund steht vorn
    for s in _SCHIEBT.finditer(titel):
        danach = titel[s.end():]
        if len(titel[:s.start()].split()) < 2 or not (wer := _um_wen(" ".join(danach.split()[:6]), watchlist)):
            continue
        wohin = _BEWEGT.search(danach)
        if s["offen"] and not wohin:
            continue
        runter = bool(wohin["runter"]) if s["offen"] else bool(s["runter"])
        return [(w, -1 if runter else 1) for w in wer]
    return []


def _um_wen(teil: str, watchlist: list[dict]) -> list[str]:
    """Aktien, „_CHIPS“ oder „_MARKT“. Höchstens drei Namen: Danach ist es eine Aufzählung."""
    teil = _ANDERE.sub(" ", teil)
    if _SACHE.search(teil):
        return []
    aktien = [a["symbol"] for a in watchlist if eilnews.nennt(teil, a)]
    if aktien:
        return aktien if len(aktien) <= 3 else []
    if _CHIPS.search(teil):
        return [] if re.search(r"\b(?:asian?|european?|japan\w*|chinese|china|korean?|taiwan\w*)\b", teil, re.IGNORECASE) else ["_CHIPS"]
    if _TECH.search(teil) or (_MARKT.search(teil) and not _ANDERSWO.search(teil)):
        return ["_MARKT"]
    return []


# ---------------------------------------------------------------- Was heute über den Ticker lief
def merken(gemerkt: list[dict], m, watchlist: list[dict], gelesen: list[tuple]) -> None:
    """Eine Nachricht aufheben, falls sie später eine Bewegung erklärt. gelesen: [(Aktie oder None, Einordnung, Zahlen darin)] wie im laufenden System.
    gemerkt: [{t Zeit, s Kürzel oder „_MARKT“ oder „_CHIPS“, w Wirkung, r Stimmung, k Thema, n Titel, q Quelle, l Link, e 1 = nennt den Grund}]"""
    gut = isinstance(m, Beitrag) or (eilnews.serioes(m.quelle) and not eilnews.ist_muell(m.titel, m.quelle))

    def dazu(symbol: str, wirkung: int, stimmung: float, thema: str, titel: str, grund: int = 0) -> None:
        if not any(x["s"] == symbol and x["n"] == titel[:180] for x in gemerkt):
            gemerkt.append({"t": m.zeit.isoformat(), "s": symbol, "w": wirkung, "r": round(stimmung, 2), "k": thema, "n": titel[:180], "q": m.quelle[:40],
                            "l": m.link if len(m.link) <= 600 else "", "e": grund})

    if gut and not isinstance(m, Beitrag):
        for symbol, richtung in erklaert(m.titel, watchlist):
            dazu(symbol, 2, 0.7 * richtung, "", m.titel, 1)
    for a, e, zahlen in gelesen:
        if e.klasse != "Kurs bewegt sich" and (e.wirkung >= 2 or (e.wirkung and gut)):
            dazu(a["symbol"] if a else "_MARKT", e.wirkung, e.stimmung, "" if e.klasse == "Nachricht" else e.klasse, " · ".join(z.text for z in zahlen[:2]) or m.merktext)


def aufraeumen(gemerkt: list[dict], jetzt: datetime) -> None:
    """Alte vergessen, und von den übrigen nur die neuesten behalten."""
    behalten, anzahl = [], {}
    for x in sorted(gemerkt, key=lambda x: datetime.fromisoformat(x["t"]), reverse=True):
        art = "_MARKT" if x["s"].startswith("_") else ""
        schluessel = art or x["s"]
        if jetzt - datetime.fromisoformat(x["t"]) < GEMERKT and anzahl.get(schluessel, 0) < HOECHSTENS[art]:
            anzahl[schluessel] = anzahl.get(schluessel, 0) + 1
            behalten.append(x)
    gemerkt[:] = behalten[::-1]


# ---------------------------------------------------------------- Der Kurs
@dataclass(frozen=True)
class Verlauf:
    """Worum es geht: vom letzten Börsenschluss davor bis jetzt oder bis zum Ende des letzten Handelstags."""
    punkte: list[tuple[datetime, float]]   # (Ende der Kerze, Kurs), der erste ist der Schlusskurs davor
    nachher: bool                          # die Bewegung nach Börsenschluss (und vor der nächsten Eröffnung), nicht der Handelstag selbst

    @property
    def bewegung(self) -> float:
        return self.punkte[-1][1] / self.punkte[0][1] - 1


@dataclass(frozen=True)
class Abschnitt:
    von: datetime
    bis: datetime
    bewegung: float
    art: str   # „sprung“, „pause“ (dazwischen wurde nicht gehandelt, etwa über Nacht) oder „verteilt“


KERZE = timedelta(minutes=5)


def verlauf(df: pd.DataFrame | None, symbol: str, phase: str) -> Verlauf | None:
    """df: 5-Minuten-Kerzen samt Vor- und Nachbörse. phase: vor, offen, nach oder zu (siehe sofort.handelsphase)."""
    if df is None or df.empty or (handel := nur_regulaer(df, symbol)).empty:
        return None
    danach = df[df.index > handel.index[-1]]
    if len(danach) and (phase == "vor" or (phase in ("nach", "zu") and abs(danach["close"].iloc[-1] / handel["close"].iloc[-1] - 1) >= GROSS_DANACH)):
        return _punkte(handel, danach, nachher=True)
    if phase == "vor":
        return None  # vorbörslich hat noch niemand gehandelt
    vorher = handel[handel.index.date < handel.index[-1].date()]
    return None if vorher.empty else _punkte(vorher, df[(df.index > vorher.index[-1]) & (df.index <= handel.index[-1])], nachher=False)


def _punkte(davor: pd.DataFrame, d: pd.DataFrame, nachher: bool) -> Verlauf:
    """Vor und nach der Börse stehen einzelne Kurse, die es so nie gab: Es zählt immer der mittlere von dreien."""
    roh = [float(davor["close"].iloc[-1]), *map(float, d["close"])]
    glatt = [roh[0], *(median(roh[max(1, i - 1):i + 2]) if len(roh[max(1, i - 1):i + 2]) == 3 else roh[i] for i in range(1, len(roh)))]
    zeiten = [davor.index[-1] + KERZE, *(d.index + KERZE)]
    return Verlauf(list(zip([z.to_pydatetime() for z in zeiten], glatt)), nachher)


def abschnitt(v: Verlauf) -> Abschnitt | None:
    """In welcher Dreiviertelstunde ging es am weitesten in die Richtung des ganzen Tages? None: Die Aktie bewegt sich kaum."""
    if len(v.punkte) < 2 or abs(v.bewegung) < KLEIN:
        return None
    seite, bester = 1 if v.bewegung > 0 else -1, None
    for i, (von, a) in enumerate(v.punkte[:-1]):
        for bis, b in v.punkte[i + 1:]:
            naechste = bis == v.punkte[i + 1][0]
            if bis - von > FENSTER and not naechste:
                break
            weg = (b / a - 1) * seite
            # Bei gleicher Bewegung zählt der kürzere Abschnitt: „zwischen 16:05 und 16:15“ sagt mehr als „zwischen 15:40 und 16:20“
            if weg > 0 and (bester is None or weg > bester[2] * 1.06 or (weg > bester[2] * 0.94 and bis - von < bester[1] - bester[0])):
                bester = (von, bis, weg)
    if bester is None or bester[2] < ANTEIL * abs(v.bewegung):
        return Abschnitt(v.punkte[0][0], v.punkte[-1][0], v.bewegung, "verteilt")
    return Abschnitt(bester[0], bester[1], bester[2] * seite, "pause" if bester[1] - bester[0] > FENSTER else "sprung")


def eroeffnung(df: pd.DataFrame, symbol: str) -> list | None:
    """Der letzte Börsenstart: [Sprung gegenüber dem Schluss davor, danach bis zum letzten Kurs im Handel, Zeit]. Damit zeigt die App auch abends und
    am Wochenende, was nach so einem Start sonst kam."""
    handel = nur_regulaer(df, symbol)
    vorher, tag = handel[handel.index.date < handel.index[-1].date()], handel[handel.index.date == handel.index[-1].date()]
    if vorher.empty or (auf := float(tag["open"].iloc[0])) <= 0:
        return None
    return [round(auf / float(vorher["close"].iloc[-1]) - 1, 4), round(float(tag["close"].iloc[-1]) / auf - 1, 4), int(tag.index[0].timestamp())]


def zwischen(df: pd.DataFrame | None, von: datetime, bis: datetime) -> float | None:
    """Wie weit ging es bei einer anderen Aktie in genau dieser Zeit?"""
    if df is None or (davor := df["close"][df.index + KERZE <= von]).empty or davor.iloc[-1] <= 0:
        return None
    return round(float(df["close"][df.index + KERZE <= bis].iloc[-1] / davor.iloc[-1]) - 1, 4)


# ---------------------------------------------------------------- Was passt zusammen?
def punkte(n: dict, a: Abschnitt, selbst: bool) -> float:
    """Wie gut erklärt diese Schlagzeile den Abschnitt? 0 = gar nicht. selbst: Sie handelt von der Aktie, nicht vom Markt oder ihrer Gruppe."""
    zeit, seite = datetime.fromisoformat(n["t"]), 1 if a.bewegung > 0 else -1
    passt = n["r"] * seite
    if n["e"]:  # erscheint oft erst eine Stunde nach dem Sprung, sagt dafür selbst, woran es liegt
        return 6.5 if passt > 0 and zeit >= a.von - timedelta(minutes=15) else 0.0
    if n["k"] in SOFORT:
        return 7.5 if a.art == "sprung" and a.von - timedelta(minutes=6) <= zeit <= a.von + timedelta(minutes=12) else 0.0
    if passt < 0 and (n["w"] < 3 or not selbst):
        return 0.0  # „Zölle gelockert“ ist kein Grund für ein Minus. Nur große Nachrichten zur Firma selbst wirken manchmal andersherum
    wert = 2.0 * n["w"] + (1.5 if passt > 0 else -1.5 if passt < 0 else 0)
    if a.art == "verteilt":
        return wert - 1 if n["w"] >= 2 and zeit >= a.von else 0.0
    if not a.von - (timedelta(0) if a.art == "pause" else DAVOR) <= zeit <= a.bis + DANACH:
        return 0.0
    if a.art == "pause":
        return wert
    versatz = (a.von - zeit) / timedelta(minutes=1)
    return wert - (versatz / 15 if versatz >= 0 else -versatz / 10)


SOFORT = (eilnews.marktnews.DATEN, "Zinsentscheid")  # wirken in den ersten Minuten oder gar nicht, und nicht immer so herum, wie man denkt


def beste(gemerkt: list[dict], a: Abschnitt, wer: set[str], selbst: bool) -> dict | None:
    """Die passendste Schlagzeile zu einer dieser Aktien (oder „_MARKT“, „_CHIPS“), mit ihren Punkten in „p“."""
    treffer = [(punkte(n, a, selbst), n) for n in gemerkt if n["s"] in wer and (selbst or n["w"] >= 2)]
    wert, n = max(treffer, key=lambda x: (x[0], x[1]["t"]), default=(0.0, None))
    return {**n, "p": round(wert, 1)} if n and wert >= VIELLEICHT else None


def fuer_app(n: dict | None) -> list | None:
    """[Titel, Quelle, Zeit, Link, Thema, 1 = wahrscheinlich 0 = vielleicht, Kürzel, wenn sie von einer anderen Aktie der Gruppe handelt]"""
    if n is None:
        return None
    return [n["n"], n["q"], int(datetime.fromisoformat(n["t"]).timestamp()), n["l"] if n["l"].startswith(("https://", "http://")) else "", n["k"], int(n["p"] >= WAHRSCHEINLICH),
            "" if n["s"].startswith("_") else n["s"]]


def daten(symbol: str, kerzen: Callable[[str], pd.DataFrame | None], phase: str, markt: str, gruppe: tuple[str, list[str]] | None, gemerkt: list[dict]) -> dict | None:
    """„wa“ für die Aktien-Seite der App:
      g   so weit hat sich die Aktie bewegt, seit t0 (dem Börsenschluss davor), n = 1: nach Börsenschluss und vor der nächsten Eröffnung
      m   der Markt (QQQ oder SPY) in derselben Zeit, r [Name der Gruppe, [[Kürzel, Veränderung] …]]
      z   [von, bis] des Abschnitts, in dem am meisten passiert ist, b die Bewegung darin, a „sprung“, „pause“ oder „verteilt“, mz der Markt in dieser Zeit
      s   Schlagzeile über die Aktie selbst, u über den Markt oder ihre Gruppe (siehe fuer_app)
      e   der letzte Börsenstart (siehe eroeffnung)
    None, solange es keine Kurse gibt."""
    v = verlauf(kerzen(symbol), symbol, phase)
    if v is None:
        return None
    name, andere = gruppe or ("", [])
    beginn, ende = v.punkte[0][0], v.punkte[-1][0]

    def mit(s: str, von: datetime, bis: datetime) -> float | None:
        return zwischen(kerzen(s), von, bis)
    d = {"g": round(v.bewegung, 4), "t0": int(beginn.timestamp()), "n": int(v.nachher), "m": mit(markt, beginn, ende)}
    if weg := [[s, x] for s in andere if (x := mit(s, beginn, ende)) is not None]:
        d["r"] = [name, weg]
    if start := eroeffnung(kerzen(symbol), symbol):
        d["e"] = start
    if (a := abschnitt(v)) is None:
        return d

    def zieht(x: float | None) -> bool:
        """Ging der Markt oder eine andere Aktie in dieser Zeit wirklich denselben Weg? Sonst erklärt eine Nachricht darüber nichts."""
        return x is not None and x * a.bewegung > 0 and abs(x) >= 0.2 * abs(a.bewegung)
    im_markt, chips = mit(markt, a.von, a.bis), symbol in eilnews.CHIPS
    # Was bei Nvidia passiert, bewegt alle Chip-Aktien und die KI-Aktien gleich mit. Ein schwacher Tag bei Apple erklärt dagegen nichts bei Meta
    wer = {s for s in andere if s in eilnews.CHIPS and zieht(mit(s, a.von, a.bis))}
    if wer and chips:
        wer.add("_CHIPS")
    if zieht(im_markt):
        wer.add("_MARKT")
    return {**d, "z": [int(a.von.timestamp()), int(a.bis.timestamp())], "b": round(a.bewegung, 4), "a": a.art, "mz": im_markt,
            "s": fuer_app(beste(gemerkt, a, {symbol}, selbst=True)), "u": fuer_app(beste(gemerkt, a, wer, selbst=False))}


# ---------------------------------------------------------------- Noch einmal zurückschauen
MARKT_SUCHE = '(Nasdaq OR "Wall Street" OR "stock futures" OR "chip stocks")'


def nachlesen(gemerkt: list[dict], aktien: list[dict], watchlist: list[dict], stunden: float, budget: float = 20) -> int:
    """Google News über die ganze Zeit fragen, zum Markt und zu diesen Aktien: Der Ticker behält nur, was kam, während das System lief.
    Rückgabe: so viele Schlagzeilen kamen dazu."""
    markt = eilnews.Quelle("Rückblick Markt", 300, eilnews._feed("https://news.google.com/rss/search?q=" + quote_plus(
        f"{MARKT_SUCHE} when:{max(1, round(stunden))}h ({eilnews._GROSSE_SEITEN})") + "&hl=en-US&gl=US&ceid=US:en", "Google News", versuche=2))
    pool = ThreadPoolExecutor(max_workers=4)
    laufend = [pool.submit(q.aktuell) for q in [markt, *eilnews.rueckblick_quellen(aktien, stunden)]]
    fertig, _ = wait(laufend, timeout=budget)
    pool.shutdown(wait=False, cancel_futures=True)
    vorher = len(gemerkt)
    for m in [m for f in laufend if f in fertig and not f.exception() for m in f.result()]:
        m.titel = eilnews.saeubern(m.titel, watchlist)
        merken(gemerkt, m, watchlist, lesen(m, watchlist))
    return len(gemerkt) - vorher


def lesen(m, watchlist: list[dict], prognosen: dict | None = None) -> list[tuple]:
    """[(Aktie oder None für den Markt, Einordnung, Zahlen darin)]"""
    return [(a, e, eilnews.zahlenzeilen(m.titel, prognosen) if e.wirkung and e.klasse in (eilnews.marktnews.DATEN, eilnews.firmenzahlen.KLASSE) else [])
            for a, e in eilnews.einordnungen(m, watchlist, prognosen)]
