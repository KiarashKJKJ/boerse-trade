"""Die Sonntags-Vorschau: eine Meldung mit allem, was in der kommenden Börsenwoche wichtig wird.

Oben steht das Wichtigste in wenigen Sätzen, darunter jeder Tag mit seinen Terminen, dann, wie die letzte Woche lief und was seit
Börsenschluss passiert ist. Die App zeichnet daraus einen Wochenplan (daten „w“ und „k“), ntfy zeigt die Zeilen als Text.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from typing import Callable

from . import eilnews, spruenge
from .app_kalender import ERKLAERT, kalender_daten
from .data import KeineDaten, lade_kurse
from .kalender import BERLIN, WOCHENTAG_KURZ, Kalender
from .live_logik import NEW_YORK, boersenschluss, feiertag, handelstag, letzter_im_jahr, letzter_us_schluss
from .nachricht import Nachricht
from .report import pm_prozent
from .tageslauf import lade_kalender
from .trump import Beitrag

TAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag")
GROSSE_TERMINE = 5   # so viele Einträge von oben in ERKLAERT bewegen den ganzen Markt: Fed, Jobs, Inflation
JE_TAG = 4           # mehr Wirtschaftstermine an einem Tag liest niemand, der Rest steht im Kalender der App


def naechster_montag(tag: date) -> date:
    """Der Montag der Woche, um die es geht: am Wochenende der nächste, am Montag selbst dieser."""
    return tag + timedelta(days=-tag.weekday() % 7)


def _und(worte: list[str]) -> str:
    return " und ".join([", ".join(worte[:-1]), worte[-1]] if len(worte) > 1 else worte)


def _rang(name: str) -> int:
    return next((i for i, (anfang, _) in enumerate(ERKLAERT) if name.startswith(anfang)), len(ERKLAERT))


def wochentermine(kal: Kalender, cfg: dict, jetzt: datetime) -> tuple[date, list[dict]]:
    """(Montag, alle Termine von Montag bis Freitag), so wie sie auch im Kalender der App stehen."""
    montag = naechster_montag(jetzt.date())
    bis = (montag + timedelta(days=4)).isoformat()
    return montag, [z for z in kalender_daten(kal, cfg, jetzt)["k"] if montag.isoformat() <= z["d"] <= bis]


# ---------------------------------------------------------------- Das Wichtigste in wenigen Sätzen
def _handelszeiten(montag: date) -> list[str]:
    """Was in dieser Woche beim Handel anders ist als sonst. Leer in normalen Wochen."""
    woche = [montag + timedelta(days=i) for i in range(5)]
    hier, saetze = [t for t in woche if handelstag("DE", t)], []
    ende = hier[-1]
    for t in woche:
        if t < ende and t not in hier:
            saetze.append(f"Trade Republic hat am {TAGE[t.weekday()]} wahrscheinlich zu ({feiertag('DE', t)}).")
    if ende < woche[-1] or letzter_im_jahr(ende):
        saetze.append(f"In Trade Republic kannst du wahrscheinlich nur bis {TAGE[ende.weekday()]}{', 14 Uhr,' if letzter_im_jahr(ende) else ''} handeln.")
    for t in woche:
        if not handelstag("US", t):
            saetze.append(f"Die US-Börse hat am {TAGE[t.weekday()]} zu ({feiertag('US', t)}).")
        elif (zu := boersenschluss("US", t)) and zu < time(16, 0):
            saetze.append(f"Die US-Börse schließt am {TAGE[t.weekday()]} schon um {datetime.combine(t, zu, NEW_YORK).astimezone(BERLIN):%H} Uhr.")
    return saetze


def _zahlen(termine: list[dict]) -> str:
    """„Quartalszahlen kommen am Mittwoch von Meta, Microsoft und Tesla und am Donnerstag von Apple.“"""
    je_tag: dict[str, list[dict]] = {}
    for t in termine:
        if t["a"] == "z":
            je_tag.setdefault(t["d"], []).append(t)
    teile = [f"am {TAGE[date.fromisoformat(d).weekday()]} von {_und([t['n'] for t in liste])}" for d, liste in sorted(je_tag.items())]
    unsicher = teile and all(t.get("v") for liste in je_tag.values() for t in liste)
    return f"Quartalszahlen kommen {'voraussichtlich ' if unsicher else ''}{_und(teile)}." if teile else ""


def _grosser_termin(termine: list[dict]) -> str:
    """Der Termin, auf den der ganze Markt schaut: „Wichtigster Termin für alle Aktien: Arbeitsmarktbericht am Freitag um 14:30.“"""
    gross = sorted((t for t in termine if t["a"] == "w" and _rang(t["n"]) < GROSSE_TERMINE), key=lambda t: (_rang(t["n"]), t["d"]))
    if not gross:
        return ""
    t = gross[0]
    return f"Wichtigster Termin für alle Aktien: {t['n']} am {TAGE[date.fromisoformat(t['d']).weekday()]}{' um ' + t['u'] if t.get('u') else ''}."


def _als_naechstes(kal: Kalender, cfg: dict, ab: date) -> str:
    """Kommen in der Woche keine Zahlen: wer danach als Erstes dran ist."""
    namen = {a["symbol"]: a["name"] for a in cfg["watchlist"]}
    zahlen = sorted((t for t in kal.termine + kal.fern if t.art == "zahlen" and t.symbol in namen and t.tag >= ab), key=lambda t: t.datum)
    if not zahlen:
        return ""
    t = zahlen[0]
    gleich = _und([namen[x.symbol] for x in zahlen if x.datum == t.datum])
    return f"Keine deiner Aktien legt Quartalszahlen vor. Als Nächstes {'voraussichtlich ' if t.geschaetzt else ''}{gleich} am {WOCHENTAG_KURZ[t.tag.weekday()]} {t.tag:%d.%m.}"


def _tag(tag: date, termine: list[dict]) -> str:
    """„Mi 30.12.: ⚠️ Trade Republic wohl nur bis 14 Uhr · 14:30 Erstanträge auf Arbeitslosenhilfe“, an einem ruhigen Tag nichts."""
    zahlen: dict[str, list[str]] = {}
    for t in termine:
        if t["a"] == "z":
            zahlen.setdefault(" (voraussichtlich)" if t.get("v") else f" {t['z']}" if t.get("z") else "", []).append(t["n"])
    wirtschaft = [t for t in termine if t["a"] == "w"]
    behalten = sorted(sorted(wirtschaft, key=lambda t: _rang(t["n"]))[:JE_TAG], key=lambda t: t.get("u", ""))
    teile = [f"⚠️ {t['n']}" for t in termine if t["a"] == "b"] + [f"Zahlen von {_und(namen)}{wann}" for wann, namen in zahlen.items()]
    teile += [f"{t.get('u', '')} {t['n']}".strip() for t in behalten]
    if rest := len(wirtschaft) - len(behalten):
        teile.append(f"und {rest} weitere{'r' if rest == 1 else ''}")
    return f"{WOCHENTAG_KURZ[tag.weekday()]} {tag:%d.%m.}: {' · '.join(teile)}" if teile else ""


# ---------------------------------------------------------------- Rückblick und Wochenende
def letzte_woche(symbole: list[str], montag: date, laden: Callable = lade_kurse) -> dict[str, float]:
    """Wie weit jede Aktie in der Woche davor gegangen ist: vom letzten Schluss der Vorwoche bis zum letzten Schluss."""
    def einer(s: str) -> float | None:
        try:
            schluss = {t.date(): float(x) for t, x in laden(s, "3mo")["close"].dropna().items()}
        except (KeineDaten, KeyError, ValueError):
            return None
        davor, drin = [t for t in schluss if t < montag - timedelta(days=7)], [t for t in schluss if montag - timedelta(days=7) <= t < montag]
        return schluss[max(drin)] / schluss[max(davor)] - 1 if davor and drin else None

    with ThreadPoolExecutor(4) as pool:
        return {s: v for s, v in zip(symbole, pool.map(einer, symbole)) if v is not None}


def seit_boersenschluss(cfg: dict, jetzt: datetime, anzahl: int = 4) -> list[str]:
    """Die größten Nachrichten seit dem letzten US-Schluss, jede Aktie höchstens einmal."""
    stunden = (jetzt - letzter_us_schluss(jetzt)).total_seconds() / 3600
    quellen = eilnews.quellen_aus_config(cfg) + [q for q in eilnews.rueckblick_quellen(cfg["watchlist"], stunden) if q.name.endswith("groß")]
    namen = {a["symbol"]: a["name"] for a in cfg["watchlist"]}
    zeilen = []
    for symbol, m, e in eilnews.aktuelle_lage(quellen, cfg["watchlist"], stunden, 1, budget=25, jetzt=jetzt):
        if e.wirkung >= 2 and len(zeilen) < anzahl:
            wer = "" if isinstance(m, Beitrag) else f"{namen.get(symbol, 'Markt')}{'' if e.klasse in ('Nachricht', 'Kurs bewegt sich') else ', ' + e.klasse}: "
            zeilen.append(f"{'📈' if e.stimmung > 0.15 else '📉' if e.stimmung < -0.15 else '•'} {wer}{m.merktext} "
                          f"({m.quelle}, {WOCHENTAG_KURZ[m.zeit.astimezone(BERLIN).weekday()]})")
    return zeilen


# ---------------------------------------------------------------- Die Meldung
def bauen(kal: Kalender, cfg: dict, jetzt: datetime, bewegung: dict[str, float], nachrichten: list[str]) -> Nachricht:
    """bewegung: Wochenergebnis je Aktie und Index (letzte_woche) · nachrichten: fertige Zeilen (seit_boersenschluss). Beides darf leer sein."""
    montag, termine = wochentermine(kal, cfg, jetzt)
    tage, freitag = [montag + timedelta(days=i) for i in range(5)], montag + timedelta(days=4)
    zahlen = _zahlen(termine)
    kurz = [*_handelszeiten(montag), _grosser_termin(termine), zahlen or _als_naechstes(kal, cfg, freitag + timedelta(days=1))]
    z = [f"🗓 Deine Börsenwoche vom {montag:%d.%m.} bis {freitag:%d.%m.}", " ".join(s for s in kurz if s)]
    if plan := [zeile for t in tage if (zeile := _tag(t, [x for x in termine if x["d"] == t.isoformat()]))]:
        z += ["", *plan]

    namen, indizes = {a["symbol"]: a["name"] for a in cfg["watchlist"]}, cfg["markt"].get("update") or {}
    werte = sorted(((namen[s], v) for s, v in bewegung.items() if s in namen), key=lambda x: -x[1])
    oben = [(name, bewegung[s]) for name, s in indizes.items() if s in bewegung]
    if werte:
        stark, schwach = [w for w in werte[:3] if w[1] > 0], [w for w in werte[::-1][:3] if w[1] < 0]
        z += ["", "📊 Letzte Woche" + (": " + ", ".join(f"{n} {pm_prozent(v)}" for n, v in oben) if oben else "")]
        z += [f"{wort}: {', '.join(f'{n} {pm_prozent(v)}' for n, v in liste)}" for wort, liste in (("Stark", stark), ("Schwach", schwach)) if liste]
    if nachrichten:
        z += ["", "📰 Seit Börsenschluss:", *nachrichten]
    liste = ("Letzte Woche", f"{montag - timedelta(days=7):%d.%m.} bis {montag - timedelta(days=3):%d.%m.}", werte, oben) if len(werte) > 2 else None
    return Nachricht("\n".join(z), "bericht", liste=liste, daten={"w": montag.isoformat(),
                     "k": [{k: v for k, v in t.items() if k != "x"} for t in termine]})  # die Erklärungen stehen im Kalender der App


def erstellen(cfg: dict, jetzt: datetime, signale: list[dict] | None = None, log: Callable[[str], None] = print) -> tuple[Nachricht, dict]:
    """Sieht alles frisch nach. Was gerade nicht zu bekommen ist, fehlt in der Meldung, der Rest kommt trotzdem.
    signale: aus dem letzten Tagesbericht (daher kennt der Kalender die üblichen Bewegungen). Rückgabe: die Meldung und der Kalender für die App."""
    def versuch(worum: str, tun: Callable, sonst):
        try:
            return tun()
        except Exception as e:  # ein fehlender Teil hält die Meldung nicht auf
            log(f"Vorschau ohne {worum}: {type(e).__name__}")
            return sonst

    hinweise: list[str] = []
    kal = lade_kalender(cfg, jetzt, hinweise)
    for h in hinweise:
        log(h)
    symbole = [*(a["symbol"] for a in cfg["watchlist"]), *(cfg["markt"].get("update") or {}).values()]
    bewegung = versuch("die letzte Woche", lambda: letzte_woche(symbole, naechster_montag(jetzt.date())), {})
    nachrichten = versuch("Nachrichten", lambda: seit_boersenschluss(cfg, jetzt), [])
    gesprungen = versuch("Sprünge nach Zahlen", lambda: spruenge.lade(cfg, jetzt, log), {})
    return bauen(kal, cfg, jetzt, bewegung, nachrichten), kalender_daten(kal, cfg, jetzt, gesprungen, signale)
