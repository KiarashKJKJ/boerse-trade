"""Liest US-Konjunkturzahlen aus den Schlagzeilen der schnellen Quellen und vergleicht sie mit der Prognose.

Jede Quelle schreibt anders: „US CPI YoY Actual 3.1% (Forecast 2.9%, Previous 2.8%)“, „US NOV CORE PCE PRICE INDEX +0.2 PCT
(CONSENSUS +0.3 PCT) VS OCT +0.2 PCT“ oder „US economy grew at 4.3% rate in third quarter, above 3.3% estimate“. Deshalb wird
der Text zuerst vereinheitlicht. Dann bekommt jede Zahl eine Rolle: neuer Wert, Prognose oder letzter Wert.
"""
from __future__ import annotations

import re

from .firmenzahlen import Zahl
from .firmenzahlen import richtung as firmen_richtung
from .kalender import zahl_deutsch

_USA = re.compile(r"^\W*(?:(?:breaking|just in|flash|update|alert)\W+)*(?:the )?(?:u\.s\.|(?:us|usa|america['’]?s?|american)\b)|"
                  r"\b(?:non-?farm payrolls|jolts|ism (?:manufacturing|services|non)|michigan consumer|umich|core pce|pce price|pce inflation|"
                  r"fed['’]s (?:preferred|favou?rite) inflation|inflation \w+ (?:watched|favou?red|preferred) by (?:the )?fed)\b", re.IGNORECASE)
# Vorschau, Schätzmodell oder Prognose einer Bank: Da ist noch nichts veröffentlicht
_KEINE_ZAHLEN = re.compile(
    r"\b(?:expected to|forecast to|likely|seen (?:at|rising|falling|up|down)|preview|due(?! to)|what to (?:expect|know|watch)|ahead of|before|polls?|economists? "
    r"(?:see|expect|predict|say|project)s?|gdp-?now|nowcast\w*|tracking|atlanta fed|cleveland fed|goldman|morgan|barclays|citi|bofa|ubs|deutsche bank|imf|oecd|"
    r"world bank|cbo|sees|projects|outlook|(?:could|would|may|might) (?:be|have|rise|fall|show|come|see|slow|drop|grow|ease|cool|jump|signal|lead|keep|push|force|prompt|mean)|if|options?|traders?|bets?)\b|\?", re.IGNORECASE)

# (Muster, deutscher Name, höher als die Prognose ist für Aktien eher: −1 schlecht, 0 offen). Name None: zählt nicht, damit
# sich etwa der BIP-Preisindex oder „ohne Autos“ nicht für die Hauptzahl ausgibt.
_OHNE = r",? (?:ex\b|excluding|less)(?:[- ]?(?:food|energy|autos?|transport\w*|defen[cs]e|and|&|,))*"
_PREISE = r"(?: price\w*| index| inflation| rate| gauge)*"
_GROESSEN = tuple((re.compile(muster), name, richtung) for muster, name, richtung in (
    (r"\bcore (?:retail sales|durable goods)\b|\bpayrolls? (?:benchmark )?revisions?\b|\bbenchmark (?:payrolls?|revisions?)\b", None, 0),
    (r"\bgdp[- ](?:price\w*|deflator|sales|chain\w*|consumer\w*)|inflation expectations?|expectations? index|current conditions|real (?:pce|consumer spending)|pce spending", None, 0),
    (rf"\bcore pce\b{_PREISE}|\bpce core\b{_PREISE}|\bpce{_PREISE}{_OHNE}|\bcore inflation \w+ (?:watched|favou?red|preferred) by|fed['’]s (?:preferred|favou?rite) core inflation",
     "Kerninflation (PCE)", -1),
    (rf"\bpce\b{_PREISE}|fed['’]s (?:preferred|favou?rite) inflation|\binflation \w+ (?:watched|favou?red|preferred) by", "Inflation (PCE)", -1),
    (rf"\bcore (?:cpi|inflation|consumer prices?)\b{_PREISE}|\bcpi core\b|\bcpi{_PREISE}{_OHNE}", "Kerninflation (CPI)", -1),
    (rf"\bcore (?:ppi|producer prices?)\b{_PREISE}|\bppi core\b|\bppi{_PREISE}{_OHNE}", "Erzeugerpreise ohne Energie und Essen", -1),
    (rf"\bppi\b{_PREISE}|\bproducer prices?\b{_PREISE}|\bwholesale (?:prices?|inflation)\b", "Erzeugerpreise", -1),
    (r"\bcpi\b|\bconsumer prices?\b|\binflation\b", "Inflation (CPI)", -1),
    (r"\bhourly (?:earnings|wages)\b|\bwage growth\b", "Stundenlöhne", -1),
    (r"\badp\b(?:.{0,20}\b(?:payrolls?|employment|jobs)\b)?|\bprivate (?:payrolls|employers|sector)\b", "Neue Jobs (Umfrage von ADP)", 0),
    (r"\bnon-? ?farm\b|\bnfp\b|\bpayrolls?\b", "Neue Jobs", 0),
    (r"\b(?:unemployment|jobless) rate\b", "Arbeitslosenquote", 0),
    (r"\bcontinu(?:ing|ed) (?:jobless |unemployment )?claims\b", "Arbeitslose mit laufender Hilfe", 0),
    (r"\b(?:jobless|unemployment|initial) claims\b", "Neue Anträge auf Arbeitslosenhilfe", 0),
    (r"\bgdp\b|\beconomy (?:grew|grows|expand(?:s|ed)|shr[aiu]nks?|contract(?:s|ed))\b|\beconomic growth\b", "Wirtschaftswachstum (BIP, aufs Jahr gerechnet)", 0),
    (rf"\bretail sales(?:{_OHNE}| control)", None, 0), (r"\bretail sales\b", "Einzelhandelsumsätze", 0),
    (r"\bism\b.{0,25}\b(?:prices|employment|new orders)\b", None, 0), (r"\bism (?:manufacturing|mfg)\b|\bmanufacturing ism\b", "Stimmung der Industrie (ISM)", 0),
    (r"\bism (?:services|non)|\bservices ism\b", "Stimmung der Dienstleister (ISM)", 0), (r"\bconsumer confidence\b", "Verbrauchervertrauen", 0),
    (r"\bmichigan\b|\bumich\b|\bconsumer sentiment\b", "Verbraucherstimmung (Uni Michigan)", 0), (r"\bjolts\b|\bjob openings\b", "Offene Stellen (JOLTS)", 0),
    (rf"\bdurables?(?: goods)?(?: orders)?{_OHNE}", None, 0), (r"\bdurable goods\b|\bdurables\b", "Bestellungen langlebiger Güter", 0),
))
_MONAT = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_GLEICHMACHEN = tuple((re.compile(muster), neu) for muster, neu in (
    (r"[−–]", "-"), (r"\b(?:unchanged|flat)\b(?! (?:at|from|on)\b)", " 0.0% "), (r"(?<=\d)\s?(?:pct\b\.?|percent\b|per cent\b)", "%"),
    (r"\b(?:qtr/qtr|qoq|q-o-q|qq|quarter[- ](?:on|over)[- ]quarter|annuali[sz]ed|saar|q[1-4]|[1-4]q|(?:first|second|third|fourth)[- ]quarter)\b", " q/q "),
    (r"\b(?:yr/yr|yoy|y-o-y|yy|year[- ](?:on|over)[- ]year|on[- ]year|annual(?:ly)?|12[- ]month|(?:from|than) (?:a year|the year) (?:ago|earlier|before))\b", " y/y "),
    (r"\b(?:mth/mth|mom|m-o-m|mm|month[- ](?:on|over)[- ]month|on[- ]month|monthly|from (?:the )?(?:prior|previous) month)\b", " m/m "),
    (rf"\b{_MONAT}\b\.?(?:\s(?:[12]?\d|3[01])\b(?!\s?[%kmb.,\d]))?", " "), (r"\b20\d\d\b|\b\d+(?:st|nd|rd|th)\b|\b\d+[- ](?:year|month|week|day)s?\b", " "),
))
_ZAHL = re.compile(r"(?<![\w.,/$])(?P<z>[-+]?\d+(?:,\d{3})*(?:\.\d+)?)\s?(?P<e>%|(?:[kmb]|thousand|million|billion)\b(?!/))?(?![\w])")
_ERWARTET = r"(?:est(?:imate[sd]?|d)?\b\.?|exp(?:ected|ectations?)?\b\.?|cons(?:ensus)?\b\.?|fcst\b\.?|f/?cast\b|forecasts?\b|survey\b|projected\b|anticipated\b)"
_SOLL_VOR = re.compile(rf"\b{_ERWARTET}(?:\s(?:of|for|at|an?|the|was|were|is))*[\s:(=]*$")
_ART = r"(?:rate|pace|growth|gain|rise|increase|drop|decline|fall|decrease|contraction|jobs)"
_SOLL_NACH = re.compile(rf"^\s?(?:{_ART}\s)?(?:that\s|as\s)?(?:(?:had|was|were|been|economists|analysts|wall street|dow jones)\s)*{_ERWARTET}")
_ZULETZT_VOR = re.compile(r"\b(?:prev(?:ious(?:ly)?)?\b\.?|prior|from|last|revised from)(?:\s(?:of|at|was|the|a|month|week|quarter|reading))*[\s:(=]*$")
_FRUEHER_VOR = re.compile(r"\b(?:prelim(?:inary)?\b\.?|advance|flash|was)[\s:(=]*$")   # steht auch vor dem neuen Wert: „Sentiment prelim 53.3“
_ZULETZT_NACH = re.compile(r"^\s?(?:(?:in|the|a|month|week|quarter|reading)\s)*(?:prev(?:ious(?:ly)?)?|prior|last|earlier)\b")
_KORRIGIERT = re.compile(r"\brev(?:ised)?\b\.?[\s:(=]*$")
_MINUS_VOR = re.compile(r"\b(?:fell|falls?|drop(?:s|ped)?|declin(?:es|ed)|down|slid(?:es)?|slip(?:s|ped)|shr[aiu]nks?|contract(?:s|ed)|decreas(?:es|ed)|plung(?:es|ed)|tumbl(?:es|ed)|"
                        r"sheds?|lost|loses?|cuts?)\s(?:(?:by|an?|about|at|unexpectedly)\s)*$")
_MINUS_NACH = re.compile(r"^\s?(?:drop|decline|fall|decrease|contraction)\b")
_MEHR = re.compile(rf"\b(?:above|(?:higher|hotter|more|stronger|better|faster)[- ]than|beat(?:s|ing)?|tops?|topping|exceed(?:s|ing)?)\b[\w\s'’-]{{0,20}}?\b{_ERWARTET}")
_WENIGER = re.compile(rf"\b(?:below|(?:lower|cooler|less|weaker|softer|worse|fewer|slower)[- ]than|miss(?:es|ing)?|under|short of)\b[\w\s'’-]{{0,20}}?\b{_ERWARTET}")
_GLEICH = re.compile(rf"\b(?:in[- ]line with|as|match(?:es|ing)?|meets?)\b[\w\s'’-]{{0,20}}?\b{_ERWARTET}")
_JOBS_VOR = re.compile(r"\b(?:add(?:s|ed)|creat(?:es|ed)|gain(?:s|ed)|sheds?|lost|loses?|cuts?)\s(?:(?:by|an?|about|just|only|unexpectedly)\s)*$")
_JOBS_NACH = re.compile(r"\s?(?:(?:new|net|more|non-?farm)\s)*jobs\b")
_KERN = {"Inflation (CPI)": "Kerninflation (CPI)", "Inflation (PCE)": "Kerninflation (PCE)", "Erzeugerpreise": "Erzeugerpreise ohne Energie und Essen"}
# Was den Markt am ehesten bewegt, zuerst. Alles andere (Anträge auf Arbeitslosenhilfe, langlebige Güter …) ist Beiwerk.
_RANG = ("Kerninflation", "Inflation", "Neue Jobs", "Arbeitslosenquote", "Stundenlöhne", "Erzeugerpreise", "Wirtschaftswachstum", "Einzelhandel", "Stimmung der")
_TAKT = {"y/y": " zum Vorjahr", "m/m": " zum Vormonat", "q/q": " im Quartal"}
_MIT_TAKT = ("Kerninflation", "Inflation", "Erzeugerpreise", "Stundenlöhne", "Einzelhandel", "Bestellungen")
# Hilft der Terminkalender mit der Prognose aus, darf zwischen Messgröße und Wert nur stehen, was zum Wert gehört:
# „GDP consumer spending 3.5%“ ist nicht das Wirtschaftswachstum
_DIREKT = re.compile(r"(?:\W|[ymq]/[ymq]|\b(?:price|prices|index|inflation|rate|growth|gauge|sa|nsa|actual|final|prelim\w*|advance|estimate|reading|[tpfr]|was|is|came|comes|in|at|by|to|the|of|"
                     r"a|an|pace|rose|rises?|rising|fell|falls?|up|down|increas\w+|decreas\w+|declin\w+|grew|grows?|expand\w+|gain\w*|climb\w*|accelerat\w+|slow\w*|cool\w*|eas\w+)\b)*")
_EINHEIT = {"%": 1.0, "k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9, "": 1.0}


def _wert(m: re.Match, vor: str, nach: str) -> tuple[float, str, str]:
    """(Wert, Einheit, auf Deutsch): „214.0k“ -> (214000.0, "k", „214 Tsd.“)"""
    zahl, einheit = m["z"], (m["e"] or "").lower()
    if zahl[0] not in "+-" and (_MINUS_VOR.search(vor) or _MINUS_NACH.search(nach)):
        zahl = "-" + zahl
    zahl = zahl.lstrip("+")
    kurz = {"thousand": "K", "million": "M", "billion": "B"}.get(einheit, einheit.upper())
    if kurz == "K" and abs(tausend := float(zahl.replace(",", ""))) >= 1000:
        zahl, kurz = f"{tausend / 1000:.3f}", "M"  # „1923K“ -> 1,923 Mio.
    if kurz in ("K", "M", "B") and "." in zahl:
        zahl = zahl.rstrip("0").rstrip(".")
    return float(zahl.replace(",", "")) * _EINHEIT[einheit], einheit, zahl_deutsch(zahl + kurz)


def _gerundet(wert: tuple[float, str, str], stellen: int) -> tuple[float, str, str]:
    """„3,413079 %“ -> „3,4 %“: Manche Quelle schreibt alle Stellen hin. Amtliche Zahl und Prognose haben nur eine."""
    zahl, einheit, text = wert
    if einheit != "%" or len(text.partition(",")[2].rstrip(" %")) <= stellen:
        return wert
    zahl = round(zahl, stellen) + 0.0
    return zahl, einheit, zahl_deutsch(f"{zahl:.{stellen}f}%")


def _rolle(vor: str, nach: str, naechste_ist_soll: bool, hat_wert: bool) -> str:
    """Ist diese Zahl der neue Wert, die Prognose oder der letzte Wert? Das sagen die Wörter direkt davor und dahinter."""
    if _KORRIGIERT.search(vor) and hat_wert:
        return "egal"
    if _SOLL_VOR.search(vor):
        return "soll"
    if _ZULETZT_VOR.search(vor) or (hat_wert and _FRUEHER_VOR.search(vor)):
        return "zuletzt"
    if _SOLL_NACH.search(nach) and (hat_wert or not naechste_ist_soll):
        return "soll"
    if _ZULETZT_NACH.search(nach) and hat_wert:
        return "zuletzt"
    return "vs" if re.search(r"\b(?:vs|versus|against)\b\.?\s*$", vor) else "ist"


def _gleich(titel: str) -> str:
    t = titel.lower()
    for muster, neu in _GLEICHMACHEN:
        t = muster.sub(neu, t)
    return t


def _groesse(text: str) -> tuple[int, str | None, int] | None:
    """Die letzte Messgröße im Text: (wo sie endet, deutscher Name oder None, Richtung)."""
    stellen, rest = [], text
    for muster, name, richtung in _GROESSEN:  # das Genauere zuerst; was schon gefunden ist, zählt nicht noch einmal
        stellen += [(s.end(), name, richtung) for s in muster.finditer(rest)]
        rest = muster.sub(lambda s: " " * len(s[0]), rest)
    return max(stellen, key=lambda s: s[0]) if stellen else None


def messwert(titel: str) -> str:
    """So heißt eine Größe aus dem Wirtschaftskalender hier: „Core PCE Price Index m/m“ → „Kerninflation (PCE) zum Vormonat“. Leer = unbekannt."""
    t = _gleich(titel)
    g, takt = _groesse(t), re.findall(r"[ymq]/[ymq]", t)
    if not g or not g[1]:
        return ""
    return g[1] + (_TAKT[takt[-1]] if g[1].startswith(_MIT_TAKT) and takt else "")


def _saetze(t: str) -> list[dict]:
    """Zerlegt den vereinheitlichten Text in Datensätze {name, richtung, takt, ist, soll, zuletzt}."""
    treffer, saetze, ende = list(_ZAHL.finditer(t)), [], 0
    name, neu, direkt_bis = None, True, False
    for i, m in enumerate(treffer):
        vor, nach = t[ende:m.start()], t[m.end():treffer[i + 1].start() if i + 1 < len(treffer) else len(t)]
        ende = m.end()
        groesse = _groesse(vor)
        if groesse:
            name, neu = groesse[1:], True
        elif _JOBS_VOR.search(vor) and _JOBS_NACH.match(nach):  # „employers added 64,000 jobs“
            name, neu = ("Neue Jobs", 0), True
        elif name and name[0] in _KERN and re.search(r"\bcore\b", vor):  # „CPI +2.7%, est. 3.1%; core +2.6%, est. 3.0%“
            name, neu = (_KERN[name[0]], -1), True
        am_stueck = bool(_DIREKT.fullmatch(vor[groesse[0]:] if groesse else vor)) and (groesse is not None or direkt_bis)
        direkt_bis = False
        if re.fullmatch(r"\s?(?:points?\s)?to\s*", nach) and not _ZULETZT_VOR.search(vor):
            direkt_bis = am_stueck
            continue  # „fell by 10,000 to 214,000“: Der neue Wert kommt erst
        satz = saetze[-1] if saetze else None
        takte = re.findall(r"[ymq]/[ymq]", vor)
        if not neu and satz and "ist" in satz and takte and ("soll" in satz or "zuletzt" in satz):
            neu = True  # „M/M 0.2% (EST 0.2%); Y/Y 2.8%“: dieselbe Größe, anderer Zeitraum
        rolle = _rolle(vor, nach, i + 1 < len(treffer) and bool(_SOLL_VOR.search(nach)), not neu and bool(satz) and "ist" in satz)
        if neu and name and not (rolle == "soll" and satz and "ist" in satz and "soll" not in satz):
            direkt = re.match(r"\s{0,3}([ymq]/[ymq])", nach)
            satz = {"name": name[0], "richtung": name[1], "takt": direkt[1] if direkt else takte[-1] if takte else "",
                    "direkt": am_stueck}
            saetze.append(satz)
        neu = False
        if satz is None:
            continue
        if rolle == "vs":  # „… (Consensus 0.2%) vs Oct 0.3%“: Die Prognose steht schon da, also ist das der letzte Wert
            rolle = "zuletzt" if "soll" in satz else "egal" if "ist" in satz else "ist"
        if rolle not in satz:
            satz[rolle] = _wert(m, vor, nach)
    return saetze


_MENGEN = {"Neue Jobs": "neue Jobs", "Neue Anträge auf Arbeitslosenhilfe": "Anträge auf Arbeitslosenhilfe", "Offene Stellen": "offene Stellen",
           "Arbeitslose mit laufender Hilfe": "Arbeitslose mit laufender Hilfe"}


def _rang(z: Zahl) -> int:
    if z.name.endswith(" im Quartal"):  # steht im Bericht zum BIP, die Monatszahlen dazu kennt der Markt schon
        return len(_RANG)
    return next((i for i, anfang in enumerate(_RANG) if z.name.startswith(anfang)), len(_RANG))


def wichtig(z: Zahl) -> bool:
    """Lohnt diese Zahl kurz nach der ersten Meldung noch eine eigene? Beiwerk nicht, Artikel ohne Prognose auch nicht."""
    return _rang(z) < len(_RANG) and ", erwartet " in z.text


def schon_gesagt(namen) -> set[str]:
    """Größen ohne Zeitraum. Nach der Kernrate ist auch die Gesamtrate nichts Neues mehr: Der Markt schaut auf die Kernrate."""
    groessen = {n.split(" zum ")[0] for n in namen}
    return groessen | {gesamt for gesamt, kern in _KERN.items() if kern in groessen}


def geordnet(zahlen: list[Zahl]) -> list[Zahl]:
    return sorted(zahlen, key=_rang)


def _arbeitsmarkt(z: Zahl) -> bool:
    return z.name.startswith(("Neue Jobs", "Arbeitslosenquote"))


def richtung(zahlen: list[Zahl]) -> int:
    """+1 gut, −1 schlecht für Aktien, 0 offen. Beim Arbeitsmarkt entscheidet der Kurs: Viele Jobs heißen gute Wirtschaft, aber auch höhere Zinsen."""
    return 0 if any(_arbeitsmarkt(z) for z in zahlen) else firmen_richtung(zahlen)


def ueberschrift(zahlen: list[Zahl]) -> str:
    """Das Wichtigste in einem Satz: „Kerninflation höher als erwartet“. Eine Abweichung zählt mehr als „wie erwartet“."""
    z = min(zahlen, key=lambda z: (z.wirkung == 0 and not _arbeitsmarkt(z), _rang(z), z.text.endswith("wie erwartet")))
    name, wort = re.split(r" \(| zum ", z.name)[0] + (" im Quartal" if z.name.endswith(" im Quartal") else ""), z.text.rsplit("→ ", 1)[1]
    if name in _MENGEN and wort != "wie erwartet":
        return f"{wort.split()[0].title()} {_MENGEN[name]} als erwartet"  # „Mehr neue Jobs als erwartet“
    return f"{name} {wort}"


def _aus_kalender(wert: str) -> tuple[float, str, str] | None:
    m = _ZAHL.search(f" {wert.lower()}")
    return _wert(m, "", "") if m else None


def lesen(titel: str, prognosen: dict[str, tuple[str, str]] | None = None) -> list[Zahl]:
    """Alle US-Konjunkturzahlen mit Prognose in einer Schlagzeile, auf Deutsch. Leer = keine.
    Nennt die Schlagzeile keine Prognose, hilft der Kalender: {Messwert: („0.2%“, zuletzt „0.3%“)}, siehe `messwert`."""
    if not _USA.search(titel) or _KEINE_ZAHLEN.search(titel):
        return []
    t = _gleich(titel)
    ergebnis: dict[str, Zahl] = {}
    saetze = [s for s in _saetze(t) if s["name"] and "ist" in s]
    for s in saetze:
        (ist, einheit, text), soll, name = s["ist"], s.get("soll"), s["name"]
        if name.startswith(_MIT_TAKT):
            teuerung = not name.startswith(("Einzelhandel", "Bestellungen"))
            quartal = "(PCE)" in name and "q/q" in t  # kommt zusammen mit dem BIP
            name += _TAKT[s["takt"] or ("q/q" if quartal else "y/y" if teuerung and abs(ist) >= 1.5 else "m/m")]
        if not soll and prognosen and name in prognosen and s["direkt"]:
            soll = _aus_kalender(prognosen[name][0])
            if "zuletzt" not in s and (alt := _aus_kalender(prognosen[name][1])):
                s["zuletzt"] = alt
        stellen = max(1, len(soll[2].partition(",")[2].rstrip(" %"))) if soll and soll[1] == "%" else 2
        ist, einheit, text = _gerundet(s["ist"], stellen)
        if "zuletzt" in s:
            s["zuletzt"] = _gerundet(s["zuletzt"], stellen)
        if soll:
            groesser, kleiner = max(abs(ist), abs(soll[0])), min(abs(ist), abs(soll[0]))
            if {einheit, soll[1]} >= {"%", "k"} or (groesser > 20 and groesser > 25 * max(kleiner, 1e-9) and "%" not in (einheit, soll[1])):
                continue  # Prozent gegen Tausend: falsch gelesen
            lage = 0 if abs(ist - soll[0]) < 1e-9 * max(1.0, groesser) else 1 if ist > soll[0] else -1
        elif len(saetze) > 1:
            continue
        elif _GLEICH.search(t):
            lage = 0
        elif mehr := _MEHR.search(t) or _WENIGER.search(t):
            lage = 1 if _MEHR.search(t) else -1
            if name.startswith(("Arbeitslose", "Neue Anträge")) and (wertung := re.match(r"better|stronger|beat|worse|weaker|miss", mehr[0])):
                lage = 1 if wertung[0] in ("worse", "weaker", "miss") else -1  # „besser als erwartet“ heißt hier: weniger
        else:
            continue
        menge = name.split(" (")[0] in _MENGEN
        wort = {1: f"{'mehr' if menge else 'höher'} als erwartet", -1: f"{'weniger' if menge else 'niedriger'} als erwartet", 0: "wie erwartet"}[lage]
        zeile = f"{name}: {text}" + (f", erwartet {soll[2]}" if soll else "") + (f", zuletzt {s['zuletzt'][2]}" if "zuletzt" in s else "") + f" → {wort}"
        ergebnis.setdefault(name, Zahl(name, zeile, s["richtung"] * lage))
    return list(ergebnis.values())
