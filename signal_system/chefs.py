"""Der Chef in Schlagzeilen: Geht er, bleibt er, soll er gehen, fällt er aus oder kommt er zurück?

Die Wörter allein sagen es nicht: „Nvidia CEO leaves door open“, „CEO meets Commerce Department“ und „CEO says returns on AI
are strong“ sind kein Wechsel, „refuses to resign“ ist das Gegenteil davon. Und meist steht der Titel hinten:
„Jensen Huang steps down as Nvidia CEO“.
"""
from __future__ import annotations

import re

GEHT, BLEIBT, SOLL, KOENNTE, AUSFALL, ZURUECK = (
    "Wechsel an der Spitze", "Chef bleibt im Amt", "Rücktritt des Chefs gefordert", "Rücktritt des Chefs möglich", "Chef fällt aus", "Chef kehrt zurück")
NAMEN = {GEHT, BLEIBT, SOLL, KOENNTE, AUSFALL, ZURUECK}

_FIRMA = (r"(?:nvidia|apple|microsoft|alphabet|google|amazon|meta|broadcom|tesla|oracle|netflix|amd|palantir|micron|(?:eli\s+)?lilly|"
          r"jp\s?morgan(?:\s+chase)?|disney)")
_PERSON = (r"(?:(?:jensen\s+)?huang|(?:tim\s+)?cook|(?:john\s+)?ternus|(?:satya\s+)?nadella|(?:sundar\s+)?pichai|(?:andy\s+)?jassy|(?:mark\s+)?zuckerberg|hock\s+tan|"
           r"(?:elon\s+)?musk|magouyrk|sicilia|(?:safra\s+)?catz|sarandos|greg\s+peters|lisa\s+su|(?:alex\s+)?karp|mehrotra|(?:dave\s+|david\s+)?ricks|"
           r"(?:jamie\s+)?dimon|(?:josh\s+)?d['’]amaro|(?:bob\s+)?iger)")
# „Nvidia chief“ ist der Chef, „Meta chief AI officer“ nicht
_TITEL = (rf"(?:\b(?:ceo|cfo)s?\b|\bchief\s+executive(?:\s+officer)?\b|\bchief\s+financial\s+officer\b|\bfinance\s+chief\b|\bchair(?:man|woman)\b|"
          rf"\bfinanzchef\w*|\bkonzernchef\w*|\bvorstandschef\w*|\b(?!(?:vize|ex|ki|co|fed|ezb)-)[\w.&]+-(?:finanz|konzern|vorstands)?chef(?:in)?\b|\bchef(?:in)?(?=\s+{_PERSON}\b)|"
          rf"\b{_FIRMA}(?:['’]s)?\s+(?:boss|chief)\b(?!\s+(?:\w+\s+){{0,2}}(?:officer|scientist|architect|engineer|economist|strategist|analyst|counsel)\b))")

# Was zwischen Titel und Verb stehen darf: Namen, aber kein zweites Verb („CEO says 14,000 workers fired“)
_ANDERES = (r"(?:says?|said|tells?|told|warns?|warned|sees?|meets?|met|wants?|expects?|thinks?|believes?|asks?|calls?|touts?|hails?|defends?|declares?|declared|insists?|"
            r"pronounces?|promises?|urges?|lays?|not|never|no|on|in|at|of|for|with|about|and|or|won['’]t|unlikely)")
_WORT = rf"(?!{_ANDERES}\b)[\w.'’&-]+"
_NAME = rf"(?:\s+{_WORT}){{0,3}}?(?:,\s*\d\d,)?"
_LUECKE = r"(?:(?!\b(?:says?(?!\s+(?:he|she|they)\b)|said(?!\s+to\b)|tells?|warns?|meets?|asks?)\b)[^,;:]|:(?=\s*\W?i\b)|,\s*\d\d,){0,60}?"  # „CEO HUANG: I HAVE NO PLANS TO RETIRE“
_WORTE = r"(?:(?!(?:his|her|their|its|my)\b)[\w.&'’-]+\s+){0,3}?"

# Nach „leaves“, „out“ oder „retires“ muss der Satz zu Ende sein oder passend weitergehen („leaves company“, „out after 13 years“) – nicht „leaves door open“
_MONAT = r"(?:january|february|march|april|may|june|july|august|september|october|november|december|20\d\d|q[1-4]|early|late|mid|surprise|shock|shake-?up)"
_ENDE = (rf"(?=\s*(?:$|[;:.!?|(–—]|,|-\s|(?:(?:the|its|his|her|den|das|die)\s+)?(?:company|firm|post|role|job|helm|top\s+job|board|\w*maker|bank|konzern|unternehmen|firma|posten|{_FIRMA})\b(?!\s+(?:investors?|shareholders?|fans|staff|employees|workers|with|in\s+the))|"
         rf"(?:at\s+(?:the\s+)?(?:end|year)|by|after|amid|next|this\s+(?:year|month|week|summer|fall|spring)|following|as|effective|immediately|suddenly|abruptly|unexpectedly|over|due\s+to|"
         rf"in\s+(?:an?\s+|the\s+)?{_MONAT}|for\s+(?:rival|personal|health|family|medical|another|an?\s+new)|to\s+join|nach|wegen|zum|im)\b))")

_JETZT = (r"(?:steps\s+(?:down|aside)|stepped\s+(?:down|aside)|resigns|resigned|quits|ousted|(?:placed|put)\s+on\s+(?:\w+\s+)?leave|takes\s+(?:an?\s+)?(?:medical|temporary|indefinite)\s+leave|"
          r"(?:is|was|been|gets)\s+(?:fired|dismissed|removed|replaced|suspended)|abgelöst|zurückgetreten|tritt\b[^,;:]{0,30}\bzurück|legt\s+(?:\w+\s+)?amt\s+nieder|(?:wird|wurde)\s+(?:entlassen|gefeuert)|"
          r"geht\s+(?:in\s+(?:rente|den\s+ruhestand)|von\s+bord))\b")
_JETZT_OFFEN = r"(?:leaves|left|departs|departed|retires|retired|fired|dismissed|removed|replaced|out|exits|verlässt|hört\s+auf)\b"
_DANN = r"(?:step(?:ping)?\s+(?:down|aside)|resign(?:ing|ation)?|quit(?:ting)?|ouster|oust\s+(?:him|her)|rücktritt|zurücktreten)\b"  # „considers stepping down“ ist noch nichts
_DANN_OFFEN = r"(?:leav(?:e|ing)|depart(?:ing)?|retir(?:e|ing)|exit(?:ing)?|go|be\s+(?:fired|ousted|removed|replaced|dismissed|suspended))\b"
_ALS_HAUPTWORT = r"(?:departure(?!\s+(?:from\s+(?:tradition|norms?|the\s+past|past)|time)\b)|retirement(?!\s+(?:savings?|accounts?|age|funds?|benefits?|products?|homes?|income|plans?\s+for)\b))"
_SETZT_AB = r"(?<!\bto )(?:ousts?|fires|removes|sacks|dismisses|suspends|replaces|axes|feuert|entlässt|parts\s+ways\s+with)"
_WEN = (r"(?:(?!(?:from|against|case|suit|lawsuits?|claims?|charges?|complaints?|talks?|calls?|rumou?rs|reports?|concerns?|critici\w+|of|at|by|in|on|over|after|with|for|back|off|up|shots?|warnings?)\b)"
        r"[\w.&'’-]+\s+){0,4}?")
_ER_SELBST = r"(?!(?:\s+[\w.-]+){0,2}['’]s\b)(?!\s+(?:pay|compensation|award|bonus|package|post|tweet|claims?|bid|appeal|lawsuit|remarks|comments|vote)\b)"  # „dismisses Tesla CEO Musk's appeal“
_ALS = rf"\s+as\s+{_WORTE}{_TITEL}(?!\s+{_PERSON}\b)(?:\s+(?:of|at)\s+[\w.&-]+)?"  # „engineer quits as CEO Huang cuts jobs“ meint etwas anderes
_AMT = r"\s+(?:(?:his|her|the|their)\s+)?(?:post|role|job|position|title)"

# Es ist so weit (oder angekündigt): „CEO resigns“, „steps down as Nvidia CEO“, „Nvidia ousts CEO“, „Huang leaves Nvidia“
_FAKT = (rf"{_TITEL}{_LUECKE}\b{_JETZT}|{_TITEL}{_NAME}\s+(?:is\s+|has\s+|was\s+|abruptly\s+|suddenly\s+)*{_JETZT_OFFEN}{_ENDE}|"
         rf"\b(?:{_JETZT}|{_JETZT_OFFEN}){_ALS}|\b(?:leaves|leaving|left|quits|exits|relinquishes|gives\s+up|vacates){_AMT}{_ALS}|"
         rf"\b{_SETZT_AB}\s+{_WEN}{_TITEL}{_ER_SELBST}|\bboard\s+{_SETZT_AB}\s+{_PERSON}\b|"
         rf"\b{_FIRMA}['’]s\s+(?:ceo\s+)?{_PERSON}\s+{_JETZT}|\b{_PERSON}\s+(?:is\s+)?(?:{_JETZT}\s+from|{_JETZT_OFFEN}|quits)\s+{_FIRMA}\b{_ENDE}")
# Ein Wort fürs Gehen, aber noch ohne Aussage, ob es dazu kommt: „CEO to resign“, „calls on CEO to resign“, „won't step down as CEO“
_WORT_DAFUER = (rf"{_TITEL}{_LUECKE}\b(?:{_DANN}|{_ALS_HAUPTWORT})|{_TITEL}{_LUECKE}\b{_DANN_OFFEN}{_ENDE}|\b(?:{_DANN}|{_DANN_OFFEN})(?:{_AMT})?{_ALS}|"
                rf"\b(?:resignation|ouster|removal|departure|firing|ousting|rücktritt|abgang)\s+(?:of|as|von)\s+{_WORTE}{_TITEL}|"
                rf"\b(?:oust|fire|remove|sack|replace|ousting|firing|removing|sacking|replacing)\s+{_WEN}{_TITEL}{_ER_SELBST}|"
                rf"\b{_FIRMA}['’]s\s+(?:ceo\s+)?{_PERSON}\s+(?:to\s+)?(?:{_DANN}|{_DANN_OFFEN}{_ENDE})|\b{_PERSON}\s+(?:to\s+)?(?:{_DANN}\s+from|{_DANN_OFFEN})\s+{_FIRMA}\b{_ENDE}")
_GEHEN = (r"\b(?:step(?:s|ping|ped)?\s+(?:down|aside)|resign\w*|quit\w*|leav(?:e|es|ing)|retir(?:e|es|ing|ement)|depart(?:s|ing|ure)?|exit\w*|go|oust\w*|fir(?:e|ed|ing)|"
          r"remov(?:e|ed|al|ing)|replac(?:e|ed|ing|ement)|rücktritt|zurücktreten|abgang|gehen)\b")
_BIS_DAHIN = r"(?:(?!\band\b)[^,;:]){0,60}?"

_JA = re.compile(_FAKT, re.IGNORECASE)
_STELLE = re.compile(f"{_FAKT}|{_WORT_DAFUER}", re.IGNORECASE)
_NEIN = re.compile(rf"\b(?:refus\w+|declin\w+|won['’]?t|(?:will|would|is|was|has|did)\s+not|wouldn['’]?t|isn['’]?t|not|never|no\s+(?:plans?|intentions?|intent|need|reason)|rul(?:es|ed|ing)\s+out|"
                   rf"reject(?:s|ed|ing)?|dismiss(?:es|ed)\s+(?:calls?|talk|rumou?rs?|speculation|reports?|demands?|idea)|den(?:y|ies|ied)|resists?|survives?|brushes\s+off|shrugs\s+off|keine\w*)\b{_BIS_DAHIN}{_GEHEN}|"
                   r"\b(?:schließt|lehnt)\b[^,;:]{0,40}\b(?:rücktritt|abgang)\b[^,;:]{0,20}\b(?:aus|ab)\b", re.IGNORECASE)
_FORDERUNG = re.compile(rf"\b(?:calls?|calling|urg(?:es?|ed|ing)|demand(?:s|ed|ing)?|push(?:es|ed|ing)?|press(?:es|ed|ure[sd]?|ing)?|wants?|must|should|needs?\s+to|has\s+to|ought\s+to|fac(?:es?|ing)|seeks?|bid|"
                        rf"tells?|told|asks?|asked|campaign\w*|fordert|fordern|forderung\w*|verlangt|verlangen|drängt|drängen)\b{_BIS_DAHIN}{_GEHEN}", re.IGNORECASE)
_VIELLEICHT = re.compile(rf"\b(?:could|might|may|consider\w*|mull\w*|weigh\w*|ponder\w*|rumou?r\w*|speculation|threat\w*|if|whether|likely|offers?|könnte|erwägt)\b{_BIS_DAHIN}{_GEHEN}", re.IGNORECASE)

_FAELLT_AUS = re.compile(rf"{_TITEL}{_NAME}\s+(?:is\s+|was\s+|has\s+been\s+|has\s+)?(?:found\s+dead|dies|died|dead|hospitali[sz]ed|arrested|detained|in\s+(?:a\s+|an\s+)?(?:hospital|intensive\s+care|coma|custody)|"
                         r"incapacitated|gestorben|stirbt|verhaftet|festgenommen|im\s+krankenhaus)\b", re.IGNORECASE)
_WIEDER_DA = re.compile(
    rf"\b(?:reinstat|rehir)\w*\b[^,;:]{{0,50}}{_TITEL}|{_TITEL}{_NAME}\s+(?:is\s+|was\s+|to\s+be\s+)?reinstated\b|"
    rf"{_TITEL}{_NAME}\s+(?:to\s+return|returns|returning|is\s+back|back)\s+(?:(?:to|at|in)\s+(?:(?:the|his|her)\s+)?(?:helm|work|job|role|post|position|company|firm|charge|duty|top\s+job)\b|"
    r"to\s+(?:lead|run|head)\b|(?:from|after)\s+(?:\w+\s+){0,3}?(?:leave|absence|illness|surgery|hospital\w*|retirement|suspension|ouster)\b)|"
    rf"{_TITEL}(?:\s+{_PERSON})?\s+returns\s*(?=$|[,;:.!])|\b(?:returns?|returning|is\s+back|comes\s+back|coming\s+back){_ALS}|"
    rf"\bbrings?\s+back\b[^,;:]{{0,40}}?{_ALS}|\bbrings?\s+back\s+(?:(?:its|the)\s+)?(?:former|ex|old|retired|ousted)[\s-]+(?:[\w.&'’-]+\s+)?{_TITEL}|"
    rf"{_TITEL}{_NAME}\s+kehrt\s+(?:(?:an|in|auf|zu)\s+(?:die|den|das|seinen|ihren|seine|ihre)\s+(?:spitze|chefsessel|posten|amt|unternehmen|konzern|firma|arbeit)\s+)?zurück\b", re.IGNORECASE)

# „Nvidia executive resigns“, aber nicht „President Trump leaves door open to chip sales“
MANAGER = (rf"\b(?:chief|head\s+of|president|co-?founder|executive|top\s+engineer|manager)\b(?:{_LUECKE}\b(?:{_JETZT}|{_DANN}|departure\b)|"
           rf"{_NAME}\s+(?:is\s+|to\s+|will\s+)*(?:{_JETZT_OFFEN}|{_DANN_OFFEN}){_ENDE})")


def lage(titel: str) -> str | None:
    """Was die Schlagzeile über den Chef sagt – oder None, wenn sie dazu nichts sagt."""
    if _FAELLT_AUS.search(titel):
        return AUSFALL
    if _WIEDER_DA.search(titel):
        return ZURUECK
    if not _STELLE.search(titel):
        return None
    if _NEIN.search(titel) and not _ohne_verneinung(titel):
        return BLEIBT
    if _JA.search(titel):
        return GEHT
    return SOLL if _FORDERUNG.search(titel) else KOENNTE if _VIELLEICHT.search(titel) else GEHT


def _ohne_verneinung(titel: str) -> bool:
    """„Huang resigns after refusing to …“: Der Abgang steht vor dem Nein, dann gilt er."""
    nein, ja = _NEIN.search(titel), _JA.search(titel)
    return bool(ja and nein and ja.end() <= nein.start())


class Muster:
    """Sieht für eilnews aus wie ein regulärer Ausdruck, trifft aber nur, wenn genau diese Lage gemeint ist."""

    def __init__(self, name: str):
        self.name = name

    def search(self, titel: str) -> re.Match | None:
        if lage(titel) != self.name:
            return None
        return (_FAELLT_AUS if self.name == AUSFALL else _WIEDER_DA if self.name == ZURUECK else _STELLE).search(titel)
