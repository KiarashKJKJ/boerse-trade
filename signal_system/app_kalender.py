"""Der Kalender in der App: Quartalszahlen, US-Wirtschaftstermine und Tage, an denen gar nicht oder zu anderen Zeiten gehandelt wird.

Jede Zeile hat kurze Schlüssel, weil alles verschlüsselt in einen Eintrag passen muss:
  d Tag · u Uhrzeit hier · a Art (z = Zahlen, w = Wirtschaft, b = Börse) · n Titel oder Firma · s Kürzel · z Zusatz · x Erklärung · v 1 = Tag nur geschätzt

Im selben Eintrag liegt, was sich zu den Aktien selten ändert (siehe kalender_daten).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from .kalender import BERLIN, WOCHENTAG_KURZ, Kalender, Termin
from .live_logik import NEW_YORK, boersenschluss, feiertag, handelstag, handelstag_nach, letzter_im_jahr

# Kommen mehrere Zahlen auf einmal, steht die oberste aus dieser Liste im Kalender: Anfang des Namens (ohne „USA: “), Erklärung
ERKLAERT = [
    ("Fed-Zinsentscheid", "Die US-Notenbank entscheidet über die Zinsen. Das ist der wichtigste Termin für den ganzen Markt, die Kurse springen dann oft hin und her."),
    ("Arbeitsmarktbericht", "So viele neue Jobs gab es in den USA. Der Bericht bewegt meist den ganzen Markt."),
    ("Inflationsdaten", "So stark sind die Preise in den USA gestiegen. Mehr als erwartet drückt meist die Kurse, weniger hilft ihnen."),
    ("Kerninflation (CPI)", "So stark sind die Preise in den USA gestiegen, ohne Energie und Essen. Mehr als erwartet drückt meist die Kurse."),
    ("Kerninflation (PCE)", "Auf diese Preise schaut die US-Notenbank am meisten. Steigen sie stärker als erwartet, drückt das meist die Kurse."),
    ("Bruttoinlandsprodukt", "So stark ist die US-Wirtschaft gewachsen. Wichtig ist, ob es mehr oder weniger ist als erwartet."),
    ("Fed-Pressekonferenz", "Der Chef der US-Notenbank erklärt die Entscheidung. Ein Halbsatz zu den nächsten Zinsen kann die Kurse drehen."),
    ("Rede des Fed-Chefs", "Sagt er etwas zu den nächsten Zinsen, bewegt das den ganzen Markt."),
    ("Rede von Präsident Trump", "Sagt er etwas zu Zöllen oder Firmen, springen die Kurse manchmal sofort."),
    ("Fed-Protokoll", "Das Protokoll der letzten Zinssitzung. Es bewegt die Kurse nur, wenn etwas Überraschendes darin steht."),
    ("Erzeugerpreise", "So stark sind die Preise ab Fabrik gestiegen. Oft ein Vorbote für die Inflation."),
    ("Einzelhandelsumsatz", "So viel haben die Leute in den USA eingekauft."),
    ("ISM", "Umfrage unter US-Firmen. Über 50 heißt, die Geschäfte wachsen, unter 50, sie schrumpfen."),
    ("Neue Jobs (Umfrage", "Ein Vorgeschmack auf den Arbeitsmarktbericht, der meist zwei Tage später kommt."),
    ("Offene Stellen", "So viele Stellen sind in den USA frei."),
    ("Verbraucher", "Umfrage: So gut ist die Stimmung bei den Leuten in den USA."),
    ("Erstanträge", "So viele haben sich in den USA neu arbeitslos gemeldet. Das kommt jede Woche."),
]
SONST = "Eine Zahl zur US-Wirtschaft. Weicht sie stark von der Prognose ab, springen die Kurse."


def _wann(tag: date) -> str:
    return f"{WOCHENTAG_KURZ[tag.weekday()]} {tag:%d.%m.}"


def _us_beginn(tag: date) -> time:
    """Wann die US-Börse an diesem Tag nach deutscher Zeit öffnet: 15:30 Uhr, ein paar Wochen im Jahr schon um 14:30."""
    return datetime.combine(tag, time(9, 30), NEW_YORK).astimezone(BERLIN).time()


def boersentag(tag: date) -> list[dict]:
    """Was an diesem Tag beim Handel anders ist als sonst. Leer an ganz normalen Tagen und am Wochenende."""
    if tag.weekday() >= 5:
        return []
    us, hier = feiertag("US", tag), feiertag("DE", tag)
    zu = boersenschluss("US", tag)
    ende = datetime.combine(tag, zu, NEW_YORK).astimezone(BERLIN) if zu else None
    offen = f"Die US-Börse hat bis {ende:%H} Uhr offen." if ende else ""
    if us and hier:
        return [{"n": "Börsen geschlossen", "z": f"{hier}. In den USA und wahrscheinlich auch bei Trade Republic."}]
    if hier:
        return [{"n": "Trade Republic wohl zu", "z": f"{hier}. {offen}",
                 "x": f"Kaufen und verkaufen geht wahrscheinlich erst wieder am {_wann(handelstag_nach('DE', tag))} Ausgeknockt werden kann dein Schein trotzdem, solange die US-Börse offen ist."}]
    if us:
        return [{"n": "US-Börse geschlossen", "z": us, "x": "An diesem Tag kommen keine Kaufsignale. Trade Republic hat normalerweise offen."}]
    zeilen = []
    if letzter_im_jahr(tag):
        zeilen.append({"n": "Trade Republic wohl nur bis 14 Uhr", "z": f"Letzter Handelstag des Jahres. {offen}",
                       "x": f"Danach kommst du wahrscheinlich bis {_wann(handelstag_nach('DE', tag))} aus keinem Schein mehr heraus. Ausgeknockt werden kann er trotzdem, solange die US-Börse offen ist."})
    if ende and zu < time(16, 0):
        zeilen.append({"n": f"US-Börse schließt schon um {ende:%H} Uhr", "x": "Kaufsignale kommen deshalb nur bis zum späten Nachmittag."})
    if _us_beginn(tag) < time(15, 30) and _us_beginn(_werktag_davor(tag)) >= time(15, 30):
        letzter = tag
        while _us_beginn(letzter + timedelta(days=1)) < time(15, 30):
            letzter += timedelta(days=1)
        while not handelstag("US", letzter):
            letzter -= timedelta(days=1)
        zeilen.append({"n": "US-Börse öffnet schon um 14:30", "z": f"So bleibt es bis {_wann(letzter)}",
                       "x": "In den USA wird die Uhr früher umgestellt als hier. Solange kommt alles rund um die US-Börse eine Stunde früher."})
    return zeilen


def _werktag_davor(tag: date) -> date:
    tag -= timedelta(days=1)
    while tag.weekday() >= 5:
        tag -= timedelta(days=1)
    return tag


def _wirtschaft(termine: list[Termin]) -> dict:
    """Alles, was zur selben Zeit kommt, in einer Zeile: das Wichtigste vorn, der Rest in der Erklärung."""
    def rang(t: Termin) -> int:
        name = t.titel.removeprefix("USA: ")
        return next((i for i, (anfang, _) in enumerate(ERKLAERT) if name.startswith(anfang)), len(ERKLAERT))

    namen = list(dict.fromkeys(t.titel for t in sorted(termine, key=rang)))
    erster = [t for t in termine if t.titel == namen[0]]
    haupt = next((t for t in erster if t.original.endswith("y/y")), erster[0])  # die Jahresrate sagt den meisten mehr als die Monatsrate
    text = ERKLAERT[rang(haupt)][1] if rang(haupt) < len(ERKLAERT) else SONST
    rest = [n.removeprefix("USA: ") for n in namen[1:]]
    return {"n": namen[0].removeprefix("USA: "), "z": haupt.zusatz, "x": text + (f" Zur selben Zeit: {', '.join(rest)}." if rest else "")}


def kalender_daten(kal: Kalender, cfg: dict, jetzt: datetime, spruenge: dict[str, list] | None = None, signale: list[dict] | None = None) -> dict:
    """Alles für die Kalender-Seite der App: {t: von wann, bis: letzter Tag, k: Zeilen nach Tag und Uhrzeit}, dazu je Aktie
    q: Sprünge nach den letzten Quartalszahlen (Zeilen aus spruenge.messen) · i: ISIN · m: so weit bewegt sie sich an einem gewöhnlichen Tag
    (0,021 = 2,1 %, aus den signalen des Tagesberichts)."""
    heute, namen = jetzt.date(), {a["symbol"]: a["name"] for a in cfg["watchlist"]}
    bis = heute + timedelta(days=cfg.get("termine", {}).get("app_tage", 100))
    tage = [heute + timedelta(days=i) for i in range((bis - heute).days + 1)]
    zeilen = [{"d": tag.isoformat(), "u": "", "a": "b", **z} for tag in tage for z in boersentag(tag)]
    gleich: dict[tuple[str, str], list[Termin]] = {}
    for t in kal.termine + kal.fern:
        if not heute <= t.tag <= bis:
            continue
        if t.art == "zahlen":
            if t.symbol in namen:
                zeilen.append({"d": t.datum, "u": "", "a": "z", "n": namen[t.symbol], "s": t.symbol, "z": t.zusatz, "v": int(t.geschaetzt)})
        else:
            gleich.setdefault((t.datum, f"{t.zeitpunkt.astimezone(BERLIN):%H:%M}" if t.zeitpunkt else ""), []).append(t)
    zeilen += [{"d": tag, "u": um, "a": "w", **_wirtschaft(termine)} for (tag, um), termine in gleich.items()]
    zeilen.sort(key=lambda z: (z["d"], "bwz".index(z["a"]), z["u"], z["n"]))
    return {"t": int(jetzt.timestamp()), "bis": bis.isoformat(), "k": [{k: v for k, v in z.items() if v} for z in zeilen],
            "q": {s: x for s, x in (spruenge or {}).items() if s in namen and x}, "i": {a["symbol"]: a["isin"] for a in cfg["watchlist"] if a.get("isin")},
            "m": {s["symbol"]: round(s["atr"] / s["kurs"], 3) for s in signale or [] if s["symbol"] in namen and s.get("atr") and s.get("kurs")}}
