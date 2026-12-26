"""Liest Schlagzeilen, die den ganzen Markt betreffen: Konjunkturzahlen, Notenbank, Zölle, Handel, Krieg, Regierung, Börse.

Große Meldungen (Wirkung 3) gehen sofort raus, ohne auf den Kurs zu warten. Deshalb zählt hier nur, was wirklich passiert
ist. „Könnte“, „fordert“ und „laut Umfrage“ zählen weniger oder gar nicht, Routine (tägliche Angriffe in der Ukraine)
braucht erst eine Kursreaktion, und ein Streik ist kein Angriff.
"""
from __future__ import annotations

import re

from . import konjunktur

Lesart = tuple[str, int, int]   # (Klasse, Wirkung 0–3, Richtung −1 schlecht / 0 offen / +1 gut für Aktien)


def _r(muster: str) -> re.Pattern:
    return re.compile(muster, re.IGNORECASE)


# Noch nichts passiert: Vermutung, Umfrage, Bedingung
_VAGE = _r(r"\b(?:if|could|would|might|may|should|must|whether|unless|expected to|likely|polls?|surveys?|economists?|analysts?|strategists?|odds|"
           r"pric(?:es?|ing|ed) in|bets?|preview|ahead of|scenario\w*|fears?|risks?|consider\w*|weigh\w*|mull\w*|plans? (?:to|new|more)|planning|prepar\w+|proposal|"
           r"close to|nears?|hopes?)\b")
# Jemand wünscht sich etwas: „China fordert Ende der Zölle“ ist kein Ende der Zölle
_WUNSCH = _r(r"\b(?:urg(?:es?|ed|ing)|call(?:s|ed|ing)? (?:on|for)|ask(?:s|ed|ing)?|demand(?:s|ed|ing)?|wants?|seek(?:s|ing)?|plead\w*|lobb\w+|"
             r"push(?:es|ed|ing)? (?:for|to)|press(?:es|ed)|must be|should be)\b")
# Wörter zwischen Verb und Hauptwort, aber kein neuer Satzteil: „senkt neue 25-%-Zölle“ ja, „senkt Prognose wegen der Zölle“ nein
_WORTE = (r"(?:(?!(?:amid|as|after|over|due|because|on|under|to|with|in|for|ahead|and|but|of|at|by|from|despite|since|citing|into)\b)"
          r"[\w'’.&%$-]+\s+){0,5}")


# Ohne die USA oder nur für Rindfleisch und Möbel: bewegt die großen US-Aktien kaum
_USA = _r(r"\bu\.s\.(?!\w)|\b(?:us|usa|america\w*|trump\w*|white house|washington|bessent|lutnick|greer|retaliat\w*|reciprocal)\b")
_LAND = _r(r"\b(?:canad\w+|mexic\w+|india\w*|japan\w*|korea\w*|eu|europ\w*|brazil\w*|turkey|vietnam\w*|indonesia\w*|uk|britain|china|chinese|beijing|russia\w*|switzerland|swiss|australia\w*)\b")
_NEBENSACHE = _r(r"\b(?:farm|soy\w*|beef|coffee|bananas?|furniture|lumber|timber|steel|alumini?um|copper|films?|movies|wines?|whisk\w*|canola|pork|dairy|trucks?|fertili[sz]er|toys)\b")


def _staerke(titel: str, wirkung: int) -> int:
    return wirkung - 1 if _VAGE.search(titel) else wirkung


def _handelsstaerke(titel: str, wirkung: int) -> int:
    fern = (_LAND.search(titel) and not _USA.search(titel)) or _NEBENSACHE.search(titel)
    return min(1, _staerke(titel, wirkung)) if fern else _staerke(titel, wirkung)


# ---------------------------------------------------------------- Konjunkturzahlen
DATEN = "US-Konjunkturdaten"


def _konjunktur(titel: str) -> Lesart | None:
    return (DATEN, 3, 0) if konjunktur.lesen(titel) else None


# ---------------------------------------------------------------- Notenbank
_FED = r"(?:the )?(?:us |u\.s\. )?(?:fed|fomc|federal reserve|us-notenbank)\b(?!['’]s| chair| gov| offic| minutes| pric| fund| pol| rate cut| pres| nomin| pick| cut\b)"
_ZINS = r"(?:\s+(?:its|the|key|benchmark|interest|policy|target|federal|funds|main|borrowing|short-term|den|die|ihren|us)){0,5}\s+(?:rates?|range|leitzins\w*|zinsen)\b"
_ENTSCHEID = _r(
    rf"^\W*(?:breaking\W+)?{_FED}(?:(?!\b(?:expected|seen|likely|may|might|could|should|will|would|to|can|won['’]t|not|if|when|whether)\b)[^,;:?]){{0,40}}"
    r"\b(?:cuts?|hikes?|raises?|lowers?|slashes|trims?|holds?|leaves?|keeps?|maintains?|senkt|erhöht|belässt|lässt|hebt)\b"
    rf"(?:{_ZINS}|.{{0,15}}\b\d+ ?(?:bps|basis points|basispunkte)\b|.{{0,20}}\b(?:quarter|half)[- ](?:percentage[- ])?point\b)|"
    r"^Fed decided to (?:maintain|keep|leave|hold|lower|reduce|raise|increase) the target range\b|"  # der Satz der Fed selbst, siehe amtlich.py
    rf"^\W*{_FED}.{{0,20}}\bdelivers?\b.{{0,40}}\brate (?:cut|hike)\b|\bemergency (?:fed )?rate (?:cut|hike)\b|^\W*(?:us )?fed (?:interest )?rate decision\b.{{0,20}}\bactual\b")
_KEIN_ENTSCHEID = _r(r"\b(?:polls?|surveys?|odds|traders?|bets?|economists?|goldman|jp ?morgan|morgan stanley|bofa|citi|ubs|barclays|if)\b")
_NEUER_CHEF = _r(r"\b(?:pick(?:s|ed)|nominat(?:es|ed)|nam(?:es|ed)|chooses|chose|tap(?:s|ped)|select(?:s|ed)|appoint(?:s|ed)|confirm(?:s|ed))\b.{0,60}"
                 r"\b(?:fed(?:eral reserve)? (?:chair\w*|chief|head)|to (?:lead|head|run) (?:the )?fed)\b")
_KEIN_CHEF = _r(r"\b(?:to|will|could|may|might|expected|likely|before)\b.{0,15}\b(?:name|pick|nominate|choose|select|announce)\w*|\b(?:finalists?|shortlist|candidates?|interview\w*|odds|bets?|if)\b")
_FED_STREIT = _r(r"\b(?:fir(?:es|ed|ing)|remov(?:es|ed|ing)|oust(?:s|ed|ing)?|dismiss(?:es|ed|ing)?|sack(?:s|ed|ing)?|indict\w*|subpoena\w*)\b.{0,50}"
                 r"\b(?:powell|warsh|lisa cook|fed(?:eral reserve)?(?:['’]s)? (?:chair\w*|governor|gov\b|cook))|\b(?:powell|warsh)\b.{0,25}\b(?:resigns?|resigned|fired|ousted|indicted|steps? down)\b|"
                 r"\b(?:criminal|doj|justice department)\b.{0,40}\b(?:probe|investigation|charges?)\b.{0,30}\b(?:powell|warsh|fed['’]s|fed chair)")
_KEIN_STREIT = _r(r"\b(?:block\w*|bar(?:s|red)|can(?:['’]t|not)|no|not|won['’]t|never|den(?:y|ies|ied)|could|should|may|might|would|if|whether|courts?|judges?|sues?|threat\w*)\b")
_FED_SAGT = _r(r"^(?!(?:trump|bessent|hassett|white house|senat\w+|vance)\b).*\b(?:powell|warsh|fed chair\w*|fed['’]s \w+|fed governor \w+|(?:fed|fomc) minutes)\b.{0,90}"
               r"\b(?:rates?|inflation|cuts?|hikes?|easing|policy|labor market|jobs market|tariffs?|economy)\b")
_KEIN_ZITAT = _r(r"\b(?:next|new|for|as|pick|nominee|candidates?|court|judges?) fed chair|\b(?:courts?|judges?|sues?)\b|\bfir(?:es|ed|ing)\b|^\W*(?:trump|white house)\b")


_RICHTUNG = _r(r"\b(?:(?P<runter>cuts?|lowers?|reduces?|slashes|trims?|senkt)|(?P<hoch>hikes?|raises?|increases?|erhöht|hebt)|(?P<gleich>holds?|leaves?|keeps?|maintains?|unchanged|belässt|lässt))\b")
_SCHRITT = _r(r"\b(?P<bp>\d{2,3}) ?(?:bps?|basis points|basispunkte)\b|\b(?P<punkte>[01]\.\d\d) percentage points?\b|\b(?P<wort>quarter|half)[- ](?:of )?(?:a[- ])?(?:percentage[- ])?point\b")
_SPANNE = _r(r"\b(\d(?:\.\d{1,2})?) ?%? ?(?:-|–|to|bis) ?(\d(?:\.\d{1,2})?) ?(?:%|percent|pct)")
_AKTUELL = _r(r"\bactual (?P<ist>\d\.\d+)%.*\bprevious (?P<vorher>\d\.\d+)%")


def _dezimal(titel: str) -> str:
    """„3-1/2 to 3-3/4 percent“ → „3.50 to 3.75 percent“: So schreibt es die Fed selbst."""
    return re.sub(r"\b(?:(\d)-)?([1-7])/([248])\b", lambda m: f"{int(m[1] or 0) + int(m[2]) / int(m[3]):.2f}", titel)


def _spanne(titel: str) -> tuple[float, float] | None:
    """„4 to 4.25 percent“. Die Fed nennt immer eine Viertelpunkt-Spanne: „by 0.25% to 3.75%“ ist keine."""
    paare = ((float(m[1]), float(m[2])) for m in _SPANNE.finditer(_dezimal(titel)))
    return next((p for p in paare if 0 < p[1] - p[0] <= 0.5), None)


def zins_oben(titel: str) -> float | None:
    """Das obere Ende der neuen Zinsspanne. Darauf bezieht sich die Prognose im Kalender."""
    if a := _AKTUELL.search(titel):
        return float(a["ist"])
    spanne = _spanne(titel)
    return spanne[1] if spanne else None


def zinsentscheid(titel: str) -> str:
    """„Fed senkt die Zinsen um 0,25 Punkte auf 3,25 bis 3,50 %, wie erwartet“ – nur, was in der Schlagzeile steht."""
    titel = _dezimal(titel)
    if a := _AKTUELL.search(titel):
        diff = float(a["ist"]) - float(a["vorher"])
        richtung = "gleich" if abs(diff) < 0.01 else "hoch" if diff > 0 else "runter"
        schritt = f"{abs(diff):.2f}".replace(".", ",")
    elif r := _RICHTUNG.search(titel):  # das erste Wort zählt: „Fed holds rates, signals one cut“
        s = _SCHRITT.search(titel)
        richtung = r.lastgroup
        schritt = "" if not s else f"{int(s['bp']) / 100:.2f}".replace(".", ",") if s["bp"] else s["punkte"].replace(".", ",") if s["punkte"] else \
            {"quarter": "0,25", "half": "0,50"}[s["wort"].lower()]
    else:
        return "Fed-Zinsentscheid"
    spanne = _spanne(titel)
    werte = f" {'bei' if richtung == 'gleich' else 'auf'} {spanne[0]:.2f} bis {spanne[1]:.2f} %".replace(".", ",") if spanne else ""
    text = "Fed lässt die Zinsen unverändert" if richtung == "gleich" else \
        f"Fed {'erhöht' if richtung == 'hoch' else 'senkt'} die Zinsen" + (f" um {schritt} Punkte" if schritt else "")
    erwartet = ", wie erwartet" if re.search(r"\b(?:as (?:widely )?(?:expected|anticipated|forecast)|in line with)\b", titel, re.IGNORECASE) else \
        ", überraschend" if re.search(r"\b(?:surpris\w+|unexpected\w*)\b", titel, re.IGNORECASE) else ""
    return text + werte + erwartet


def _notenbank(titel: str) -> Lesart | None:
    if _ENTSCHEID.search(titel) and not _KEIN_ENTSCHEID.search(titel):
        return "Zinsentscheid", 3, 0
    if _NEUER_CHEF.search(titel) and not _KEIN_CHEF.search(titel):
        return "Neue Führung der Notenbank", 2, 0
    if _FED_STREIT.search(titel) and not _KEIN_STREIT.search(titel):
        return "Streit um die Notenbank", 2, -1
    if _FED_SAGT.search(titel) and not _KEIN_ZITAT.search(titel):
        return "Aussage der Notenbank", 2, 0
    return None


# ---------------------------------------------------------------- Zölle und Handel
_ZOLL = r"(?:tariffs?|levies|levy|strafzölle|zölle)"
_ZOLL_WEITER = r"(?!\s+(?:hit|impact|exposure|costs?|bills?|burden|revenues?|dividend|refunds?|checks?|exemptions?|relief|pause|truce|waivers?|exclusions?|break|income|payments?)\b)"
_HEBT = (r"(?:(?:re)?impos(?:es?|ed|ing)|announc(?:es?|ed|ing)|unveil(?:s|ed|ing)?|introduc(?:es?|ed|ing)|slap(?:s|ped|ping)?|rais(?:es?|ed|ing)|hik(?:es?|ed|ing)|"
         r"doubl(?:es?|ed|ing)|tripl(?:es?|ed|ing)|increas(?:es?|ed|ing)|sign(?:s|ed)|order(?:s|ed)|put(?:s|ting)?|levied|enact(?:s|ed)?|approv(?:es?|ed)|adopt(?:s|ed)?|"
         r"reinstat(?:es?|ed|ing)|threaten(?:s|ed|ing)?|consider(?:s|ing)?|weigh(?:s|ing)?|mull(?:s|ing)?|plan(?:s|ning)?|prepar(?:es|ing)|expand(?:s|ed|ing)?|verhängt|erhöht|droht)")
_SENKT = (r"(?:cut(?:s|ting)?|lower(?:s|ed|ing)?|reduc(?:es?|ed|ing)|slash(?:es|ed|ing)?|halv(?:es?|ed|ing)|scrap(?:s|ped|ping)?|drop(?:s|ped|ping)?|remov(?:es?|ed|ing)|"
          r"lift(?:s|ed|ing)?|suspend(?:s|ed|ing)?|paus(?:es?|ed|ing)|delay(?:s|ed|ing)?|postpon(?:es?|ed|ing)|roll(?:s|ed|ing)? back|eas(?:es?|ed|ing)|end(?:s|ed|ing)?|"
          r"cancel(?:s|l?ed|l?ing)?|withdraw(?:s|n|ing)?|waiv(?:es?|ed|ing)|trim(?:s|med|ming)?|senkt|streicht|verschiebt)")
_ZOLL_HOCH = _r(
    rf"\b{_HEBT}\s+(?:(?!{_SENKT}\b)[\w'’.&%$-]+\s+){{0,5}}?(?<!to )(?<!on )(?<!by )(?<!in )(?<!for )(?<!over )(?<!with )(?<!from ){_ZOLL}\b{_ZOLL_WEITER}(?! on (?:hold|ice|pause))|"
    rf"\b{_ZOLL}\b[^,;:]{{0,60}}\b(?:takes? effect|go(?:es)? into effect|went into effect|kick(?:s|ed)? in|(?:will|to|set to) (?:start|begin|rise|increase|jump|double|go (?:up|to)|be (?:raised|imposed|increased|doubled))|"
    r"(?:raised|increased|hiked|doubled) to)\b|"
    rf"\b{_ZOLL}\b{_ZOLL_WEITER}[^,;:]{{0,30}}?\s(?:starts?|begins?|starting|(?:are |is )?coming)\b(?!\s+(?:down|off|under|to an end|to (?:hurt|bite|weigh|hit|show|affect)))|"
    rf"\blift(?:s|ed|ing)?\s+{_WORTE}{_ZOLL}\b.{{0,40}}\bto \d+|"
    rf"\b(?:end|scrap|cancel|remov|lift|eliminat|clos)\w*\s+{_WORTE}{_ZOLL}\s+(?:exemption|relief|pause|truce|waiver|exclusion|loophole)")
_ZOLL_ZAHL = _r(  # nur „China … 34 % Zölle“ ohne klares Verb: zählt, wenn nichts von einer Senkung dasteht
    rf"^(?:trump|white house|us|u\.s\.|bessent|lutnick|greer|navarro|china|beijing|eu|european commission|canada|mexico|japan|india)\b"
    rf"(?:(?!\b(?:after|since|despite|amid|due|because|under|over|as|keeps?|remains?|stays?)\b)[^;]){{0,70}}\b\d+(?:[.,]\d+)? ?%\s+{_WORTE}{_ZOLL}\b{_ZOLL_WEITER}")
_ZOLL_RUNTER = _r(
    rf"\b{_SENKT}\s+{_WORTE}{_ZOLL}\b{_ZOLL_WEITER}|"
    rf"\b{_ZOLL}\b(?:\s+(?!(?:and|but|as|while|after|could|may)\b)[\w'’-]+){{0,6}}?\s+(?:lowered|reduced|slashed|scrapped|removed|lifted|suspended|paused|delayed|postponed|rolled back|eased|cancell?ed|halved|waived|withdrawn)\b|"
    rf"\b{_ZOLL}\s+(?:\w+\s+){{0,4}}on (?:hold|pause|ice)\b|\b\d+-day (?:tariff )?(?:pause|reprieve|truce|extension)\b|"
    rf"\bextend(?:s|ed|ing)?\s+{_WORTE}{_ZOLL}\s+(?:pause|truce|deadline|exemption|relief|exclusion|waiver)|"
    rf"\bextend(?:s|ed|ing)?\s+(?:\w+\s+){{0,3}}(?:suspension|pause|exemption|truce|reprieve|exclusion)\b.{{0,30}}\b{_ZOLL}\b|"
    rf"\b{_ZOLL}\b[^,;]{{0,60}}[,;] (?:but )?(?:delay|postpone|pause)s?\b")
_ZOLL_AUSNAHME = _r(rf"\bexempt(?:s|ed|ing|ions?)?\b.{{0,60}}\b{_ZOLL}\b|\b{_ZOLL}\b.{{0,40}}\bexempt(?:s|ed|ions?)?\b")
_VON_NACH = (_r(r"\bto (?P<neu>\d+(?:\.\d+)?) ?%(?:\s+\w+){0,3}\s+from (?P<alt>\d+(?:\.\d+)?) ?%"), _r(r"\bfrom (?P<alt>\d+(?:\.\d+)?) ?%\s+to (?P<neu>\d+(?:\.\d+)?) ?%"))
_GROSS = _r(r"\b(?:china|chinese|beijing|eu|europ\w*|all|global|universal|worldwide|reciprocal|every|chips?|semiconductors?|japan\w*|iphones?|electronics|phones?|trading partners)\b")
_ZOLL_GERICHT = _r(r"\b(?:courts?|judges?|justices)\b")
_GERICHT_OFFEN = _r(r"\b(?:if|could|would|may|might|should|to (?:hear|decide|rule|weigh|review)|hear(?:s|ing|ings)?|argu\w+|ahead of|sues?|sued|lawsuits?|asks?|asked|appeals? to|skeptic\w*|refunds?|when|until|whether|awaits?|after|before|loss)\b")
_GERICHT_BLEIBT = _r(r"\b(?:uph(?:olds|eld)|sid(?:es|ed) with trump|(?:for|favor of) (?:the )?(?:trump|tariffs|administration)|allow(?:s|ed)?|reinstat\w+|back(?:s|ed)|lets?\b.{0,30}\bstand|leaves?\b.{0,30}\bin place|"
                     r"keeps?|(?:overturn|paus|stay|revers|suspend|lift|freez)\w*\b.{0,25}\b(?:ruling|decision|order|injunction|block))\b")
_GERICHT_KIPPT = _r(r"\b(?:strik(?:es|ing)|struck|rul(?:es|ed)\b.{0,60}\b(?:against|illegal|unlawful|unconstitutional|invalid|exceed\w*)|invalidat\w+|overturn\w*|void\w*|block(?:s|ed)?|halt(?:s|ed)?|vacat\w+|kills?|reject(?:s|ed))\b")

_ABKOMMEN = r"(?:trade|tariff) (?:deal|agreement|pact|truce|framework|accord)s?"
_HANDEL_GUT = _r(
    rf"\b(?:reach(?:es|ed)?|sign(?:s|ed)?|agree[sd]?|strikes?|struck|clinch(?:es|ed)?|seal(?:s|ed)?|finali[sz]e[sd]?|extend(?:s|ed)?|secur(?:es|ed)|announc(?:es|ed)|conclud(?:es|ed)|unveils?)\b.{{0,60}}\b{_ABKOMMEN}\b|"
    rf"\b{_ABKOMMEN}\b.{{0,40}}\b(?:reached|signed|agreed|done|struck|sealed|finali[sz]ed|extended|announced|clinched)\b|"
    r"\bdeal with (?:china|xi|beijing|the eu|europe|japan|india|canada|mexico)\b.{0,15}\b(?:done|reached|signed|agreed|complete)\b")
_HANDEL_SCHLECHT = _r(
    rf"\b(?:reject(?:s|ed)?|cancel(?:s|l?ed)?|ends?|ended|terminat(?:es|ed)|ending|breaks? off|broke off|walks? away|scrap(?:s|ped)?|halts?|suspend(?:s|ed)?|abandon(?:s|ed)?|kills?|violat(?:es|ed)|fail(?:s|ed)? to (?:reach|agree|sign|strike)|no|without)\b"
    rf".{{0,40}}\b(?:{_ABKOMMEN}|trade (?:talks|negotiations))\b|"
    rf"\b(?:{_ABKOMMEN}|trade (?:talks|negotiations))\b.{{0,30}}\b(?:collaps\w*|fail(?:s|ed)?|breaks? down|broke down|terminated|cancell?ed|rejected|off the table|dead|violat\w*|stall(?:s|ed)?)\b")
_CHINA_STREIT = _r(r"\b(?:china|beijing)\b.{0,60}\b(?:retaliat\w+|rare earths?|countermeasures?|export (?:ban|controls?|curbs?))\b|\btrade war\b.{0,40}\b(?:escalat\w+|widen\w*|new)\b")
_CHINA_RUHE = _r(r"\b(?:china|beijing)\b.{0,60}\b(?:suspend\w*|paus\w+|lift\w*|eas\w+|remov\w+|resum\w+)\b.{0,50}\b(?:export|controls?|curbs?|rare earths?|tariffs?|purchases?|buying)\b")


_NEBENSATZ = _r(r"\s(?:as|while|amid|after|ahead of|despite)\s.*$")


def _handel(titel: str) -> Lesart | None:
    gross = bool(_GROSS.search(titel))
    if _HANDEL_SCHLECHT.search(titel):
        return "Handelsgespräche geplatzt", 2 if gross else 1, -1
    if _HANDEL_GUT.search(titel):
        haupt = _NEBENSATZ.sub("", titel)  # „US, China extend trade truce as Trump weighs chip bill“: Was er noch überlegt, ist etwas anderes
        return "Handelsabkommen", _handelsstaerke(haupt if _HANDEL_GUT.search(haupt) else titel, 3 if gross else 2), 1
    if _CHINA_RUHE.search(titel) and not _WUNSCH.search(titel):
        return "Entspannung zwischen USA und China", 2, 1
    if _CHINA_STREIT.search(titel) and not _WUNSCH.search(titel):
        return "Streit zwischen USA und China", 2, -1
    return None


def _zoelle(titel: str) -> Lesart | None:
    if not re.search(rf"\b{_ZOLL}\b", titel, re.IGNORECASE):
        return None
    if _ZOLL_GERICHT.search(titel):
        if _GERICHT_OFFEN.search(titel):
            return None
        richtung = -1 if _GERICHT_BLEIBT.search(titel) else 1 if _GERICHT_KIPPT.search(titel) else 0
        return ("Gerichtsurteil zu Zöllen", 3 if re.search(r"\bsupreme\b", titel, re.IGNORECASE) and richtung else 2, richtung) \
            if richtung or re.search(r"\bruling|rules\b", titel, re.IGNORECASE) else None
    hoch, runter = bool(_ZOLL_HOCH.search(titel)), bool(_ZOLL_RUNTER.search(titel)) and not _WUNSCH.search(titel)
    wirkung = _handelsstaerke(titel, 3 if _GROSS.search(titel) else 2)
    if zahlen := next((m for r in _VON_NACH if (m := r.search(titel))), None):  # „auf 47 % von 57 %“
        alt, neu = float(zahlen["alt"]), float(zahlen["neu"])
        return ("Zölle", wirkung, -1) if neu > alt else ("Zölle gelockert", wirkung, 1) if neu < alt else None
    if hoch and runter:
        return "Zölle", min(wirkung, 2), 0
    if hoch or (_ZOLL_ZAHL.search(titel) and not runter):
        return "Zölle", wirkung, -1
    if runter or (_ZOLL_AUSNAHME.search(titel) and not _WUNSCH.search(titel)):
        return "Zölle gelockert", wirkung, 0 if re.search(r"\b(?:no|not|won['’]t|refus\w+|rul(?:es|ed) out|never|den(?:ies|ied))\b", titel, re.IGNORECASE) else 1
    return None


# ---------------------------------------------------------------- Krieg und Frieden
_HEISS = _r(r"\b(?:iran(?:ian)?s?|tehran|taiwan\w*|hormuz|nuclear (?:weapons?|strikes?|attacks?|war))\b(?!-(?:backed|aligned|allied))")
_ARBEITSKAMPF = r"\b(?:workers?|union\w*|walkouts?|pay|wages?|pilots?|teachers?|dock\w*|ports?|staff|employees|nurses|doctors|writers|actors|uaw|teamsters|drivers|rail\w*|crews?|baristas?|labou?r|attendants?|airlines?|airports?|trains?|transit|hospitals?|general strike|strike action)\b"
_ANGRIFF = _r(
    r"\b(?:launch(?:es|ed|ing)?|carr(?:y|ies|ied|ying) out|begins?|began|conduct(?:s|ed)?|complet(?:es?|ed)|starts?|started|resum(?:es?|ed)|order(?:s|ed)?|fires?|fired)\b.{0,40}"
    r"\b(?:airstrikes?|strikes?|attacks?|invasion|offensive|missiles?|bombing|military operations?|blockade)\b|"
    r"\b(?:strikes|struck|attacks|attacked|bombs|bombed|invades?|invaded|hits)\b.{0,40}\b(?:iran\w*|tehran|taiwan|israel|tel aviv|natanz|fordow|isfahan|saudi|qatar|uae|us (?:base|troop|warship)s?)\b|"
    r"\bdeclares? war\b|\b(?:clos(?:es|ed|ing)|block(?:s|ed|ades?)|mines|shuts?)\b.{0,20}\bhormuz\b|\bhormuz\b.{0,30}\b(?:closed|blocked|shut|mined|blockade)\b|"
    r"\bexplosions?\b.{0,30}\b(?:tehran|isfahan|tel aviv|taipei|doha|riyadh|dubai)\b|\bnuclear (?:strike|attack|test)\b|\bblockade\b")
_KEIN_ANGRIFF = _r(rf"{_ARBEITSKAMPF}|\bstrikes?\s+(?:(?:a|an|the|new|\w+)\s+){{0,3}}(?:deal|agreement|pact|accord|balance|tone|chord|down)\b|\bstrike (?:votes?|ballots?|funds?|notice|pay)\b|"
                   r"\battacks? on (?:fed|the fed|powell|media|judges?|critics|democrats|republicans|the press)|\b(?:fed|powell|media|judges?)\b.{0,20}\battack|"
                   r"\bhack\w*\b|\b(?:cyber\w*|heart|short[- ]seller|shark|ransomware) ?attacks?\b|\bno (?:strikes?|attacks?)\b|"
                   r"\b(?:(?:earth)?quakes?|magnitude|typhoons?|hurricanes?|cyclones?|tsunamis?|storms?|lightning|flood\w*|heat ?waves?|power (?:cuts?|outages?)|virus|outbreaks?)\b")
_ANGRIFF_GEPLANT = _r(r"\b(?:prepar\w+|plans?|planning|consider\w*|weigh\w*|mull\w*|threat\w+|warns?|ready|poised|set|could|may|might|would|likely|imminent|options?|vows?)\b.{0,50}"
                      r"\b(?:strikes?|attacks?|military action|invasion|invade)\b")
_ANGRIFF_MOEGLICH = _r(r"\b(?:will|would|may|might|could)\s+(?:\w+\s+){0,2}(?:strike|attack|bomb|invade)\b|\bmilitary (?:options?|action|strikes?)\b|\bexplosions?\b")
_GROSSER_KRIEG = _r(  # trifft alle, auch wenn keines der Länder oben darin vorkommt
    r"^(?!.*\b(?:could|may|might|would|if|fears?|risks?|warns?|threat\w*|drills?|exercises?|simulat\w*|anniversary|since|because|before|when|years?|ago|how|films?|movie|book|evs?|car ?makers?|cars|brands?|firms|companies|retailers|apps|imports|tourists|makers?)\b).*(?:"
    r"\b(?:russian?|chin(?:a|ese)|north korean?)\b(?:(?! says?\b).){0,25}\b(?:invades?|invaded|(?:launch|begin|began|start)\w*\b.{0,20}\binvasion)\b|"
    r"\b(?:invok|trigger|activat)(?:es?|ed|s)\b.{0,15}\barticle (?:5|five)\b|\bblockad(?:es|ed|ing)\b.{0,10}\btaiwan\b|"
    r"\b(?:missiles?|troops|soldiers)\b.{0,20}\b(?:hits?|strikes?|struck|enter(?:s|ed)?|cross(?:es|ed)? into|attack(?:s|ed)?|lands? in|landed in)\b.{0,15}\b(?:poland|polish|nato|estonian?|latvian?|lithuanian?|romanian?|finland)\b|"
    r"\bnuclear (?:weapon|bomb|warhead)s?\b.{0,20}\b(?:used|dropped|detonated|explodes?)\b|\b(?:uses?|drops?|detonates?)\b.{0,15}\bnuclear (?:weapon|bomb|warhead)s?\b|\bnuclear forces\b.{0,20}\balert\b)")
_TAIWAN = _r(r"\bchina\w*\b.{0,60}\b(?:drills?|exercises?|man(?:o?euv|euv)\w+)\b.{0,40}\btaiwan\b|\btaiwan\b.{0,60}\b(?:drills?|blockade|exercises?)\b")
_FRIEDEN = r"(?:ceasefire|cease-fire|truce|peace (?:deal|agreement|accord|plan)|waffenruhe)"
_FRIEDEN_GUT = _r(rf"\b(?:agree[sd]?|reach(?:es|ed)?|sign(?:s|ed)?|announc(?:es|ed)|accept(?:s|ed)?|declar(?:es|ed)|broker(?:s|ed)?|secur(?:es|ed)|strikes?|struck|extend(?:s|ed)?)\b.{{0,40}}\b{_FRIEDEN}\b|"
                  rf"\b{_FRIEDEN}\b.{{0,40}}\b(?:agreed|reached|signed|announced|begins?|takes? effect|in effect|accepted|extended)\b|\bhormuz\b.{{0,30}}\breopen\w*|\breopen\w*\b.{{0,30}}\bhormuz\b")
_FRIEDEN_SCHLECHT = _r(rf"\b(?:reject\w*|violat\w*|breaks?|broke|breach\w*|end(?:s|ed)|refus\w*|abandon\w*|withdraws?|no|without)\b.{{0,40}}\b{_FRIEDEN}\b|"
                       rf"\b{_FRIEDEN}\b.{{0,40}}\b(?:collaps\w*|violat\w*|breach\w*|fail\w*|falter\w*|ends?|ended|expir\w*|over|broken|rejected|in doubt|shattered)\b|"
                       r"\biran\w*\b.{0,30}\b(?:talks|negotiations)\b.{0,25}\b(?:collaps\w*|fail\w*|break down|broke down|stall\w*)\b")


def _krieg(titel: str) -> Lesart | None:
    heiss = bool(_HEISS.search(titel))
    if _FRIEDEN_SCHLECHT.search(titel):
        return "Waffenruhe in Gefahr", 2 if heiss else 1, -1
    if _FRIEDEN_GUT.search(titel) and not _WUNSCH.search(titel):
        return "Waffenruhe", _staerke(titel, 3 if heiss else 2 if re.search(r"\b(?:ukrain|russia|kyiv|moscow)", titel, re.IGNORECASE) else 1), 1
    if _GROSSER_KRIEG.search(titel) and not _KEIN_ANGRIFF.search(titel):
        return "Krieg und Angriffe", 3, -1
    if _TAIWAN.search(titel):
        return "Spannungen um Taiwan", 2, -1
    if _KEIN_ANGRIFF.search(titel):
        return None
    if heiss and (_ANGRIFF_GEPLANT.search(titel) or _ANGRIFF_MOEGLICH.search(titel)):
        return "Krieg und Angriffe", 2, -1
    if _ANGRIFF.search(titel):
        return "Krieg und Angriffe", 3 if heiss else 1, -1
    return None


# ---------------------------------------------------------------- Regierung, Banken, Börse
_REGELN: tuple[tuple[str, int, int, re.Pattern], ...] = (
    ("USA herabgestuft", 3, -1, _r(r"\b(?:moody['’]?s|fitch|s&p(?! ?500)(?: global)?)\b.{0,30}\b(?:downgrad\w*|cuts?|strips?|lowers?)\b.{0,40}\b(?:us|u\.s\.|united states)(?![\w-])"
                                   r"(?=\s*(?:$|[,;:–-]|\b(?:to|from|by|on|over|as|after|of)\b|(?:credit )?(?:rating|outlook)|sovereign|debt|government))|"
                                   r"^(?!.*\b(?:could|may|might|would|if|risks?|warns?|fears?)\b).*\b(?:us|u\.s\.|united states)(?:['’]s?)? (?:loses|lost|(?:is )?stripped of)\b.{0,30}\b(?:triple[- ]a|aaa|credit rating)\b|"
                                   r"^(?!.*\b(?:could|may|might|would|if|risks?|warns?|fears?)\b).*\b(?:us|u\.s\.|united states)(?:['’]s?)? (?:sovereign |government )?(?:credit|debt) rating\b.{0,20}\b(?:cut|downgraded|lowered|stripped)\b")),
    ("US-Shutdown vorbei", 2, 1, _r(r"\b(?:pass(?:es|ed)?|sign(?:s|ed)?|approv(?:es|ed)|vot(?:es|ed)|reach(?:es|ed)?|agree[sd]?|strikes?|clear(?:s|ed)?)\b.{0,60}\b(?:end|ending|avert|avoid|reopen)\b.{0,25}\b(?:shutdown|government)\b|"
                                    r"\bshutdown\b.{0,15}\b(?:ends|ended|over|averted)\b")),
    ("US-Shutdown", 2, -1, _r(r"\bgovernment shutdown\b.{0,30}\b(?:begins?|starts?|to begin|looms|imminent|underway)\b|\bgovernment shuts down\b")),
    ("Bankenkrise", 3, -1, _r(r"^(?=.*\b(?:bigg|larg)est\b|.*\b(?:systemic|contagion|since 2008|financial crisis)\b).*(?:\bbank failures?\b|\b(?:fdic|regulators?)\b.{0,30}\b(?:clos(?:es?|ed)|shuts?(?: down)?|seiz\w+|takes? over|took over)\b.{0,40}\bbank\b(?! (?:accounts?|branch\w*))|"
                              r"\bbank\b.{0,25}\b(?:shut down|closed|seized|taken over)\b.{0,15}\b(?:by|as)\b)")),
    ("Bankenkrise", 2, -1, _r(r"\b(?:banks?|lenders?)\b.{0,30}\b(?:collaps(?:es|ed)|fails?(?! to\b)|failed(?! to\b)|seized|goes under|insolven\w*)\b|\b(?:fdic|regulators?)\b.{0,30}\b(?:clos(?:es?|ed)|shuts?(?: down)?|seiz\w+|takes? over|took over)\b.{0,40}\bbank\b(?! (?:accounts?|branch\w*))|"
                              r"\bbank runs?\b|\brun on\b.{0,15}\bbanks?\b")),
    ("Streit zwischen USA und China", 2, -1, _r(r"\b(?:cancel(?:s|l?ed)?|calls? off|called off|scraps?|scrapped)\b.{0,30}\b(?:meeting|summit|talks|visit|trip)\b.{0,25}\b(?:xi|china|beijing)\b|"
                                                r"\b(?:cancel(?:s|l?ed)?|calls? off|called off)\b.{0,15}\bchina (?:trip|visit)\b")),
    # Trump angeschossen, im Krankenhaus oder tot. „Trump takes shot at Powell“, „Trump dead set against …“ und „shooting suspect“ sind etwas anderes
    ("Große Nachricht über Trump", 3, 0, _r(r"\btrump(?:\s+(?:is|was|has|been|being|reportedly|briefly)){0,3}\s+(?:shot(?!\s+(?:down|back|himself|for|to|in the)\b)(?!\s+at\s+(?!(?:(?:a|an|the|his)\s+)?(?:[\w-]+\s+)?(?:rally|event|speech|dinner)))|"
                                            r"(?:injured|wounded)(?!\s+by\s+(?!(?:an?\s+)?(?:gun\w*|shots?|bullet|shooter|sniper|attacker|blast|explosion)))|assassinated|hospitali[sz]ed|(?:taken|rushed|flown) to (?:a |the )?(?:hospital|walter reed)|rushed off (?:the )?stage|dies|died|dead(?=\W*$|\s+at\s+\d\d)|"
                                            r"test(?:s|ed) positive for|incapacitated|in (?:critical|serious) condition)\b(?!\s+(?:down|out)\b)|"
                                            r"^(?!.*\b(?:suspect|gunman|trial|anniversary|sentenc\w*|charged|guilty|hearing|reports?|probe|since|after|years?|months?|faces?|failures?|supporters?|officials?|voters?|jr)\b)"
                                            r".*\b(?:assassination attempt|attempt on|shots fired|gunshots?|shooting|gunfire)\b.{0,25}\b(?:at|on|against|near|during)\b.{0,15}\btrump(?:['’]s (?:life|rally|motorcade|speech)| rally)?\b(?!\s+(?:tower|hotel|international|plaza|golf|store|building))")),
    ("Handel ausgesetzt", 3, -1, _r(r"\b(?:s&p|nasdaq|nyse|wall street|us stocks)\b.*\bcircuit breakers?\b|\bcircuit breakers?\b.*\b(?:s&p|nasdaq|nyse|wall street|us stocks)\b|\bmarket-wide (?:trading )?halt\b|"
                                    r"\b(?:nyse|nasdaq|cme)\b.{0,20}\b(?:halts?|suspends?|pauses?|stops?)\b\s+(?:all |futures |equity |options |stock )?trading\b(?!\s+(?:in|of|for)\b)|"
                                    r"\b(?:all|futures|cme) trading (?:halted|suspended|paused)\b")),
    ("Handel ausgesetzt", 2, -1, _r(r"\bcircuit breakers?\b.{0,30}\b(?:trigger\w*|hit|tripped)\b|\b(?:trigger\w*|hits?|trips?)\b.{0,30}\bcircuit breakers?\b")),
)


def lesen(titel: str) -> Lesart | None:
    """Was bedeutet die Schlagzeile für den ganzen Markt? None = nichts, was ihn bewegt."""
    treffer = [x for f in (_konjunktur, _notenbank, _handel, _zoelle, _krieg) if (x := f(titel))]
    treffer += [(name, wirkung, richtung) for name, wirkung, richtung, muster in _REGELN if muster.search(titel)]
    return max(treffer, key=lambda x: x[1]) if treffer else None  # bei Gleichstand zählt die Reihenfolge oben
