"""Trump-Alarm: Beiträge von Donald Trump auf Truth Social. Gemeldet wird nur, was Kurse bewegen kann.

Truth Social hat keine öffentliche Schnittstelle. Gelesen werden deshalb öffentliche Spiegel: Konten auf Bluesky, die jeden Beitrag
übernehmen (über die offizielle, freie Schnittstelle von Bluesky), und der Feed des Archivs trumpstruth.org.

Er schreibt bis zu 30-mal am Tag. Das meiste ist Lob, Wahlkampf, ein Link oder Eigenlob („Tariffs are making our Country rich“).
`lesen` sucht Sätze, in denen er etwas ankündigt, droht, beendet oder zurücknimmt, und macht daraus eine deutsche Überschrift.
Ausgemessen an allen Beiträgen seit Januar 2025 aus einem öffentlichen Archiv. Gut 230 schwierige davon sind einzeln beurteilt, auch solche, die eine
frühere Fassung übersehen oder verkehrt herum gelesen hatte. `run_trumpeffekt.py` schreibt jede Woche ins Protokoll, wie die neuesten gelesen wurden.
"""
from __future__ import annotations

import hashlib
import html
import re
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Callable
from zoneinfo import ZoneInfo

import requests

from .data import USER_AGENT
from .news import Meldung

QUELLE = "Truth Social"
BLUESKY = "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed"  # die freie Schnittstelle, ohne Konto


@dataclass
class Beitrag(Meldung):
    """Ein Beitrag. `titel` ist der Satz, auf den es ankommt (im Original), `text` der ganze Beitrag."""
    text: str = ""
    nummer: str = ""      # bei Truth Social
    ganz: bool = True     # Bluesky erlaubt nur 300 Zeichen: Der Rest kommt später über das Archiv
    lesart: Lesart | None = None   # None = nichts für die Börse

    @property
    def spur(self) -> str:
        """Derselbe Beitrag sieht bei jedem Spiegel gleich aus: Der Anfang des Textes genügt."""
        anfang = re.sub(r"[^a-z0-9]+", "", unicodedata.normalize("NFKC", _LINK.sub(" ", self.text)).lower())[:60]
        return hashlib.sha1((anfang or self.nummer).encode()).hexdigest()[:12]

    @property
    def id(self) -> str:
        return f"trump-{self.spur}-{'ganz' if self.ganz else 'teil'}"

    @property
    def merktext(self) -> str:
        return self.lesart.titel if self.lesart else self.titel


@dataclass(frozen=True)
class Lesart:
    klasse: str                    # wie in marktnews, damit spätere Schlagzeilen darüber als bekannt gelten
    wirkung: int                   # 3 = sofort melden, 2 = nur, wenn der Kurs reagiert, 1 = Randnotiz
    richtung: int                  # −1 schlecht für die Kurse, 0 offen, +1 gut
    titel: str                     # „Trump droht mit Zöllen: 100 % auf China“
    satz: str                      # die Stelle im Original
    aktien: tuple[str, ...] = ()   # besonders betroffen
    nur_aktie: bool = False        # betrifft nur diese Firma, nicht den ganzen Markt
    klassen: tuple[str, ...] = ()  # alles, was darin steckt: Auch darüber schreiben gleich die anderen


def _r(muster: str) -> re.Pattern:
    return re.compile(muster, re.IGNORECASE)


# ---------------------------------------------------------------- Text aufräumen
_LINK = _r(r"(?:https?://|\bwww\.)\S+|\b(?:[a-z0-9-]+\.)+(?:com|org|net|gov|edu|tv|co|us|uk|news|app|be|ly)/\S*")  # auch gekürzt, wie Bluesky sie zeigt
_FLOSKEL = _r(r"\bthank you for (?:your|you) attention to this matter\b\W*|\bpresident (?:donald j\.? trump|djt)\b\W*$|\bdonald j\.? trump,?\s*(?:the )?(?:\d+\w+ )?president of the united states(?: of america)?\W*|"
              r"\b(?:make america great again|maga)\b\W*$")
_SATZANFANG = (r"(?=\s+(?:The|This|That|These|Those|We|I|They|It|Thank|If|In|Our|He|She|But|However|Therefore|Additionally|Likewise|As|For|There|Not|And|All|With|Any|No|Based|On|By|At|Now|You|Nobody|Everyone|Only|When|While|"
               r"After|Before|So|Please|Let|Just|What|Who|Because|Since|Once|My|His|Her|Their|Your|Mexico|Canada|China|Japan|Iran|Starting|Effective)\b)")
_FREMDZITAT = re.compile(r"\"(?:[^\"\s]+\s+){6,}[^\"\s]+\"")  # ab sieben Wörtern ist es ein Zitat, darunter nur ein Wort in Anführungszeichen


def glatt(text: str) -> str:
    """Schreibweisen vereinheitlichen, Links, Grußformeln und fremde Zitate weglassen."""
    t = unicodedata.normalize("NFKC", text)
    t = re.sub(r"[“”„‟«»]", '"', re.sub(r"[‘’‚‛`´]", "'", t)).replace("…", "...")
    t = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", t)
    t = re.sub(r"\bU\.\s?S\.\s?A\.", "USA" + ".", t)
    t = re.sub(r"\bUSA\.(?!" + _SATZANFANG + r"|\s*$)", "USA", t)
    t = re.sub(r"\bU\.\s?S\." + _SATZANFANG, "US.", t)
    t = re.sub(r"\bU\.\s?S\.", "US", t)
    t = re.sub(r"\b([ap])\.\s?m\.", r"\1m", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(D)\.\s?(C)\.|\b(E)\.\s?(U)\.", lambda m: "".join(x or "" for x in m.groups()), t)
    t = re.sub(r"\b(Mr|Mrs|Ms|Dr|Sen|Gov|Rep|St|Inc|Corp|Jr|No|vs)\.(?=\s)", r"\1", t)
    t = re.sub(r"\(([^()]{1,60})[.!?]+\)", r"(\1)", t)  # „all "Heavy (Big!) Trucks"“ ist ein Satz
    t = _FREMDZITAT.sub(" ", _LINK.sub(" ", t))
    for _ in range(3):
        t = _FLOSKEL.sub(" ", t).strip()
    return re.sub(r"\s+", " ", t).strip()


def saetze(text: str) -> list[str]:
    """Einzelne Sätze. Er lässt nach dem Punkt oft das Leerzeichen weg („Nations.Based on the fact …“)."""
    return [s.strip() for s in re.split(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9“])|(?<=[a-z)][.!?])(?=[A-Z][a-z])", glatt(text)) if len(s.strip()) > 3]


# ---------------------------------------------------------------- Länder, Waren, Firmen
# (Muster, „auf …“, „mit/aus …“, bewegt es den ganzen Markt?)
_LAENDER = tuple((_r(m), auf, mit, gross) for m, auf, mit, gross in (
    (r"\b(?:china|chinese|beijing|(?:president|chairman) xi)\b(?! central)", "China", "China", True),
    (r"\beuropean (?:union|commission|countries|nations)\b|\beu\b|\beurope\b|\bvon der leyen\b", "die EU", "der EU", True),
    (r"\bcanad\w+", "Kanada", "Kanada", True),
    (r"\bmexic\w+|\bsheinbaum\b", "Mexiko", "Mexiko", True),
    (r"\bjapan\w*", "Japan", "Japan", True),
    (r"\bkorea\w*", "Südkorea", "Südkorea", True),
    (r"\btaiwan\w*", "Taiwan", "Taiwan", True),
    (r"\bbrics\b", "die BRICS-Staaten", "den BRICS-Staaten", False),
    (r"\bindian?\b", "Indien", "Indien", False),
    (r"\bvietnam\w*", "Vietnam", "Vietnam", False),
    (r"\bswitzerland\b|\bswiss\b", "die Schweiz", "der Schweiz", False),
    (r"\bunited kingdom\b|\buk\b|\bgreat britain\b|\bbritish\b", "Großbritannien", "Großbritannien", False),
    (r"\bgermany\b|\bgerman\b", "Deutschland", "Deutschland", False),
    (r"\bfrance\b|\bfrench\b", "Frankreich", "Frankreich", False),
    (r"\bspain\b|\bspanish\b", "Spanien", "Spanien", False),
    (r"\bdenmark\b|\bdanish\b", "Dänemark", "Dänemark", False),
    (r"\bnorway\b", "Norwegen", "Norwegen", False),
    (r"\bsweden\b", "Schweden", "Schweden", False),
    (r"\bnetherlands\b", "die Niederlande", "den Niederlanden", False),
    (r"\bfinland\b", "Finnland", "Finnland", False),
    (r"\bbrazil\w*", "Brasilien", "Brasilien", False),
    (r"\brussian?\b|\bputin\b", "Russland", "Russland", False),
    (r"\bindonesian?\b", "Indonesien", "Indonesien", False),
    (r"\bphilippines\b", "die Philippinen", "den Philippinen", False),
    (r"\bthailand\b", "Thailand", "Thailand", False),
    (r"\bcolombian?\b", "Kolumbien", "Kolumbien", False),
    (r"\bvenezuelan?\b", "Venezuela", "Venezuela", False),
    (r"\bsouth african?\b", "Südafrika", "Südafrika", False),
    (r"\bsaudi\b", "Saudi-Arabien", "Saudi-Arabien", False),
    (r"\biraq\w*", "den Irak", "dem Irak", False),
    (r"\biran\w*", "den Iran", "dem Iran", False),
))
_ALLE = _r(r"\b(?:all|every|any|other|various|many|75|\d+) (?:other |single )?(?:countr(?:y|ies)|nations?)\b|\bcountries (?:from )?(?:all )?(?:around|over|throughout)\b|\bworld-?wide\b|\bglobal\b|\bentire world\b|\brest of the world\b|"
           r"\breciprocal\b|\bbaseline\b|\buniversal\b|\bcountries\b.{0,40}\bdigital\b")
_WAREN = tuple((_r(m), name, aktien, wirkung) for m, name, aktien, wirkung in (
    (r"\bsemi-?conductors?\b|\b(?:computer |micro)?chips?\b", "Chips", ("NVDA", "AVGO", "AMD", "MU"), 3),
    (r"\belectronics?\b|\bsmart ?phones?\b|\bi-?phones?\b|\bcomputers\b", "Elektronik", ("AAPL",), 3),
    (r"\bpharma\w*|\bprescription drugs?\b|\bmedicines?\b", "Medikamente", ("LLY",), 3),
    (r"\bmovies?\b|\bfilms?\b", "Filme", ("NFLX", "DIS"), 3),
    (r"\bcars\b|\bautos?\b|\bautomobiles?\b|\bvehicles\b", "Autos", ("TSLA",), 3),
    (r"\btrucks\b", "Lastwagen", (), 1),
    (r"\bsteel\b", "Stahl", (), 2),
    (r"\balumini?um\b", "Aluminium", (), 2),
    (r"\bcopper\b", "Kupfer", (), 2),
    (r"\blumber\b|\btimber\b|\bfurniture\b|\bcabinets?\b|\bvanities\b", "Holz und Möbel", (), 1),
    (r"\bwines?\b|\bchampagnes?\b|\balcohol\w*|\bwhisk\w+|\bbourbon\b|\bbeef\b|\bcattle\b|\bsoy\w*|\bdairy\b|\bcoffee\b|\bfertili[sz]er\b|\bagricultur\w+|\bfarm products?\b|\btomatoes\b", "Lebensmittel", (), 1),
    (r"\bgold\b(?!en)", "Gold", (), 1),
    (r"\bcoal\b|\banthracite\b", "Kohle", (), 1),
    (r"\bdrones?\b", "Drohnen", (), 1),
    (r"\btoys?\b", "Spielzeug", (), 1),
    (r"\bsolar (?:panels?|cells?|products?)\b|\bpolysilicon\b", "Solarmodule", (), 1),
    (r"\b(?:medical|surgical) (?:devices?|equipment|supplies)\b", "Medizintechnik", (), 1),
    (r"\bshoes\b|\bsneakers\b|\bapparel\b|\bclothing\b|\btextiles?\b", "Kleidung", (), 1),
    (r"\bbatter(?:y|ies)\b", "Batterien", ("TSLA",), 2),
    (r"\baircrafts?\b|\bairplanes?\b|\bjet engines?\b", "Flugzeuge", (), 2),
    (r"\brobots?\b|\brobotics\b|\bindustrial machinery\b", "Roboter und Maschinen", (), 2),
))
CHIPS = ("NVDA", "AVGO", "AMD", "MU")
_CHINA_AKTIEN = ("NVDA", "AAPL", "TSLA", "AVGO", "MU")
# Namen, unter denen er über die Firmen der Beobachtungsliste schreibt. „AMD“ ist bei ihm meist ein Tippfehler für „and“
_FIRMEN = tuple((symbol, name, _r(m)) for symbol, name, m in (
    ("NVDA", "Nvidia", r"\bnvidia\b|\bjensen\b"),
    ("AAPL", "Apple", r"(?<!rotten )(?<!bad )(?<!big )\bapple\b(?! pie| cider| orchard)|\btim (?:cook|apple)\b|\bi-?phones?\b"),
    ("TSLA", "Tesla", r"\btesla\b|\bmusk\b|\belon\b"),
    ("MSFT", "Microsoft", r"\bmicrosoft\b|\bsatya\b"),
    ("GOOGL", "Google", r"\bgoogle\b|\balphabet inc\b|\byoutube\b"),
    ("AMZN", "Amazon", r"\bamazon\b(?! (?:river|rainforest|prime|best))|\b(?:jeff )?bezos\b"),
    ("META", "Meta", r"\bfacebook\b|\bzuckerberg\b|\bzuckerbucks\b|\bMeta\b(?= (?:platforms|ceo|is|has|will|and mark))|\binstagram\b"),
    ("AVGO", "Broadcom", r"\bbroadcom\b"),
    ("ORCL", "Oracle", r"\boracle\b|\blarry ellison\b"),
    ("NFLX", "Netflix", r"\bnetflix\b"),
    ("AMD", "AMD", r"\bA\.?M\.?D\.?\b(?=.{0,60}\b(?:chips?|semiconductors?|lisa su|processors?|gpus?)\b)|\badvanced micro\b|\blisa su\b"),
    ("PLTR", "Palantir", r"\bpalantir\b|\balex karp\b"),
    ("MU", "Micron", r"\bmicron\b(?! technology center)"),
    ("LLY", "Eli Lilly", r"\beli lilly\b|\blilly\b|\bzepbound\b|\bmounjaro\b"),
    ("JPM", "JPMorgan", r"\bjp ?morgan\b|\bj\.p\. morgan\b|\b(?:jamie )?dimon\b"),
    ("DIS", "Disney", r"\bdisney\b|\bbob iger\b|\babc\b(?=.{0,80}\blicen[cs]e)"),
))
_MONATE = {m: n for n, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"), 1)}
_MONAT_DE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")
_AB = _r(rf"\b(?:starting|effective|beginning|as of|from|on|until|until|by|to)\s+(?:on\s+)?(?:\w+day,?\s+)?(?P<monat>{'|'.join(_MONATE)})\s+(?P<tag>\d{{1,2}}|first)(?:st|nd|rd|th)?\b")
_SOFORT = _r(r"\beffective immediately\b|\bimmediately (?:increas|rais|impos|charg|be hit)\w*|\bhereby\b")


def _liste(worte: list[str]) -> str:
    return " und ".join(x for x in (", ".join(worte[:-1]), worte[-1]) if x) if worte else ""


def _laender(satz: str, partner: bool = False) -> list[tuple[str, str, bool]]:
    """partner: nur, mit wem er redet – „a meeting with China, in Switzerland“ meint China."""
    if partner:
        satz = re.sub(r"\b[Ii]n (?:the )?(?:[A-Z][a-z]+)\b", " ", satz)
    gefunden = sorted((x.start(), auf, mit, gross) for m, auf, mit, gross in _LAENDER if (x := m.search(satz)))
    return [(auf, mit, gross) for _, auf, mit, gross in gefunden]


def _waren(satz: str) -> list[tuple[str, tuple[str, ...], int]]:
    gefunden = sorted((x.start(), name, aktien, wirkung) for m, name, aktien, wirkung in _WAREN if (x := m.search(satz)))
    return [(name, aktien, wirkung) for _, name, aktien, wirkung in gefunden]


def _datum(satz: str) -> str:
    if x := _AB.search(satz):
        return f"ab {x['tag'] if x['tag'].isdigit() else 1}. {_MONAT_DE[_MONATE[x['monat'].lower()] - 1]}"
    return "ab sofort" if _SOFORT.search(satz) else ""


# ---------------------------------------------------------------- Zölle
_Z = r"tariff(?:s|ed|ing)?"
_ERHOEHT = _r(rf"\bfrom \d{{1,3}} ?(?:%|percent) to (\d{{1,3}}(?:\.\d+)?) ?(?:%|percent)|\b(?:rais|increas)\w+ the \d{{1,3}} ?(?:%|percent) (?:\w+ ){{0,3}}{_Z}\b[^.;!?]{{0,220}}?\bto (?:the |an? )?(?:[\w-]+,? ){{0,6}}(\d{{1,3}}(?:\.\d+)?) ?(?:%|percent)")
_PROZENT = (_r(rf"\b(\d{{1,3}}(?:\.\d+)?) ?(?:%|percent)\s+(?:(?!\bof\b)[\w'-]+\s+){{0,5}}{_Z}\b"),
            _r(rf"\b{_Z}\b(?:(?!\b(?:billion|trillion|down|from)\b)[^.%]){{0,130}}?\b(?:of|to|by|at|at least|rate of|placed on \w+ of|additional)\s+(?:an? )?(?:additional |at least )?(\d{{1,3}}(?:\.\d+)?) ?(?:%|percent)"),
            _r(r"\btariffed\b[^.;!?%]{0,90}?\b(\d{1,3}(?:\.\d+)?) ?(?:%|percent)"))
_TUT = (r"(?:impos(?:e|ed|ing)|implement(?:ed|ing)?|put(?:ting)?|plac(?:e|ed|ing)|charg(?:e|ed|ing)|rais(?:e|ed|ing)|increas(?:e|ed|ing)|add(?:ed|ing)?|institut(?:e|ed|ing)|announc(?:e|ed|ing)|"
        r"recommend(?:ed|ing)?|sign(?:ed|ing)?|doubl(?:e|ed|ing)|set(?:ting)?|levy(?:ing)?|enact(?:ed|ing)?|hit)")
_WIR = r"(?:i|we|the (?:us|usa|united states(?: of america)?)|i have|my administration|president trump)"
_HOCH_FEST = _r(  # er selbst (oder die USA) tut es
    rf"\b{_WIR}(?:'m|'re|'ll)?\s*,?\s*(?:(?!\b(?:not|never|won't|if|because)\b)[^.;!?]){{0,90}}?\b(?:will|shall|am|are|is|have|has|hereby|just|also|therefore|today|'m|'ll|'re|going to|directed|instructed|authorized|decided|must|be|to)\b"
    rf"(?:(?!\b(?:not|never)\b)[^.;!?]){{0,60}}?\b{_TUT}\b(?:(?!\b(?:ship|help|out|end|end to)\b)[^.;!?]){{0,140}}?\b{_Z}\b|"
    rf"\b(?:additional|new|higher|secondary|massive increase (?:of|in)|large scale)\s+(?:[\w%]+\s+){{0,3}}{_Z}\b(?:(?!\b(?:ended|removed|paused)\b)[^.;!?]){{0,60}}\b(?:on|against|effective|starting|will be)\b|"
    rf"\b\d+ ?% (?:[\w'-]+ ){{0,5}}{_Z}\b[^.;!?]{{0,120}}\b(?:effective|starting|beginning|as of|will be (?:charged|placed|imposed))\b|"
    rf"\b(?:effective|starting|beginning|as of)\b[^.;!?]{{0,200}}\b(?:\d+ ?% (?:[\w'-]+ ){{0,5}}{_Z}|{_Z} of \d+ ?%)|"
    rf"\b(?:will|shall) (?:therefore )?(?:be |immediately |indeed, )*(?:tariffed|hit with|subject to|charged|met with|forced to pay|placed|start|raised|increased|increase)\b[^.;!?]{{0,60}}(?:\b{_Z}\b|\b(?:to|by|at)\b.{{0,20}}\d+ ?%)|\bwill be (?:\w+ )?tariffed\b[^.;!?]{{0,90}}\d ?%|"
    rf"\b{_Z}\b[^.;!?]{{0,30}}\b(?:will|would) (?:\w+ )?(?:jump|go up|skyrocket|rise)\b[^.;!?]{{0,30}}\b(?:higher|levels?|to)\b|"
    rf"\b{_Z}\b(?:(?!\b(?:because|due|billion|billions|trillion|trillions|money)\b)[^.;!?]){{0,90}}?\b(?:will|shall|to|are|is|take|go|goes)\b[^.;!?]{{0,25}}\b(?:be (?:immediately |further |also |hereby )?(?:raised|increased|imposed|doubled|charged|placed|put|levied|implemented|applied|added)|go(?:ing|es)? into effect|take effect|start being paid|increase|rise|double|go on)\b|"
    rf"\btoday,? (?:i|we) (?:have )?{_TUT}\b[^.;!?]{{0,60}}\b{_Z}\b|"
    rf"\b(?:tariffed) at (?:the rate|a rate)\b|\bincreas(?:e|ing) (?:of |the |our )?{_Z}\b")
_HOCH_ZAHLEN = _r(rf"\bplacing \d+% (?:to \d+% )?{_Z} on\b|\b(?:will|must|to)\b[^.;!?]{{0,30}}\b(?:pay(?:ing)?|paid)\b[^.;!?]{{0,60}}\b{_Z}\b|\b{_Z}\b[^.;!?]{{0,60}}\b(?:must|will) be paid\b|\b(?:will|would) face\b[^.;!?]{{0,40}}\b{_Z}\b|\bsay hello to {_Z}\b|\b\d+% {_Z} on \w+ seems right\b")
_BEDINGT = _r(r"^\W*(?:therefore,? |so,? |but |and )?if\b|\bif (?:they|this|that|it|china|canada|mexico|the)\b|\bunless (?:they|these|this|it|that|china|the)\b|\b(?:consider(?:ing)?|calculating|looking (?:very )?strongly|recommend\w*|may|might|could|seriously|threaten(?:ing)? to|prepared to|"
              r"subject to negotiation|play games)\b|\bor (?:else |they )|\bor,? unfortunately\b|\bput all countries\b")
_KEIN_ZOLL_HOCH = _r(  # Eigenlob, Rückblick, fremde Zölle gegen die USA
    rf"\bbecause of (?:my |the |our |these )?(?:\w+ )?{_Z}\b|\b{_Z} (?:are|have|has|is|were) (?:making|bringing|been|flowing|only|very|necessary|working|the|filling|had|having|caused|pouring|now flowing|still)\b|"
    rf"\b(?:money|revenues?|income|billions?|trillions?|dollars|deficit|surplus|record numbers)\b[^.;!?]{{0,60}}\b(?:from|in|of|on|because of)\b[^.;!?]{{0,25}}\b{_Z}\b|\b{_Z} (?:money|income|revenue|related money|policy|policies|dividend|strategy|power)\b|"
    r"\b(?:charg(?:e|es|ed|ing)|against|on) (?:us|our (?:farmers|products|companies|country)|the (?:us|usa|united states)(?: of america)?)\b|\b(?:tariffs? )?against us\b|\b(?:their|its) (?:\w+ ){0,3}tariffs?\b|\bretaliatory tariffs?\b|"
    r"\bsoon,? tariffs? will be paid\b|\bavoid(?:ing)? (?:paying|(?:the |these )?tariffs?)\b|\b(?:don't|doesn't|won't|not) (?:want|have) to pay\b|\b(?:courts?|judges?|supreme|appeals|reagan|wall street journal|fake news|cbo|critici\w+|lobby|analysts?|economists?)\b|\b(?:would (?:be|have)|used to|for (?:many |\w+ )?(?:years|decades))\b|\bwithout tariffs?\b|\bcattle ranchers\b")
# Eindeutig er selbst, auch wenn im selben Satz von den Zöllen der anderen die Rede ist
_DOCH_ZOLL = _r(r"\b(?:hereby|will be, effective immediately|will be met with|would immediately|will be (?:\w+ )?doubled|will (?:shortly )?impose|i will charge|will immediately increase|will be (?:imposing|charged|increasing|placed)|i am (?:increasing|raising)|i will be (?:increasing|raising|imposing)|instructed)\b")
_RUNTER = _r(
    rf"\b(?:paus(?:e|ed|ing)|suspend(?:ed|ing)?|suspension|delay(?:ed|ing)?|postpon(?:e|ed|ing)|lower(?:ed|ing)?|reduc(?:e|ed|ing|tion)|remov(?:e|ed|ing)|eliminat(?:e|ed|ing)|exempt(?:ed|ing|ions?)?|withdraw\w*|cancel\w*|cut(?:ting)?|terminat(?:e|ed|ing)|waiv(?:e|ed|ing)|rescind\w*)\b"
    rf"(?:(?!\b(?:because|if|unless|against us|will|impos\w+|additional|increas\w+|rais\w+|interest rates?|rates? (?:as|while|and|now))\b)[^.;!?]){{0,110}}?\b{_Z}\b|"
    rf"\b{_Z}\b(?:(?!\b(?:because|if|unless|tax(?:es)?|income|deficit|prices?|costs?|people\w*|after|ha(?:s|ve) (?!(?:\w+ )?been\b))\b)[^.;!?]){{0,110}}?\b(?:paused|suspended|delayed|postponed|lowered|reduced|removed|eliminated|cancell?ed|withdrawn|terminated|waived|on hold)\b|"
    rf"\b(?:not|never|no longer) (?:be )?(?:required to pay|imposing|implementing|charged|impose|paying|have to pay|tariffed|putting)\b[^.;!?]{{0,60}}(?:\b{_Z}\b|(?<=tariffed))|\bwill not be tariffed\b|"
    rf"\b\d+[- ]day pause\b|\bextend\w*\b[^.;!?]{{0,60}}\b(?:{_Z} (?:suspension|pause|truce|deadline)|(?:suspension|pause|period|deadline|truce)\b[^.;!?]{{0,60}}\b(?:{_Z}|deal|china|mexico|canada|eu)\b)|"
    rf"\b(?:agreed|agree) to (?:the|an) extension\b|\bextension\b[^.;!?]{{0,80}}\b{_Z}\b|\b{_Z}\b[^.;!?]{{0,60}}\bextension\b|\bsubstantially lowered\b[^.;!?]{{0,20}}\b{_Z}\b")
_RUNTER_FREMD = _r(r"\bplacing\b|\bin each of\b|\bacted (?:\w+ )?to\b|\bput all countries\b|\b(?:their|its|his) (?:\w+ ){0,3}(?:tariffs?|trade barriers?|non)|\bnon[- ](?:monetary )?tariff\b|\b(?:should|must|courts?|judges?|ruled|democrats?|if|wants?|offered|offer|only lower)\b")
_KEINE_WERBUNG = _r(rf"\b(?:no|zero) {_Z}\b(?! (?:on|for) (?:china|mexico|canada|japan|the eu))|\bthere are no\b|\b{_Z} of zero\b")  # „Baut in den USA, dann gibt es keine Zölle“


# Steht keine bekannte Ware da, sagen es seine eigenen Worte: „… Tariff on Rare Earth Magnets“
_GEGENSTAND = re.compile(rf"(?i:\b{_Z}\b[^.;!?]{{0,40}}?\bon\s+(?:(?:all|any|every|foreign|imported|imports of|the|these|those|certain|other)\s+)*)(?!(?i:{'|'.join(_MONATE)}|\w+day|imports?|products?|goods|countr\w+|nations?|top|it|them)\b)"
                         r"([A-Z][\w'-]*(?:\s+(?:(?:and|of|&)\s+)?(?!(?:Imports?|IMPORTS?)\b)[A-Z][\w'-]*){0,4})")


def _prozente(satz: str) -> str:
    muster = (_ERHOEHT,) if _ERHOEHT.search(satz) else _PROZENT  # „from 15% to 25%“: Es gilt nur der neue Satz
    werte = {float(z) for m in muster for x in m.finditer(satz) for z in x.groups() if z}
    if not werte:
        return ""
    return ("bis zu " if len(werte) > 1 else "") + f"{max(werte):g} %".replace(".", ",")


# „Any Country doing business with Iran“: Dann treffen die Zölle nicht den Iran, sondern seine Kunden
_WER_AUCH = _r(r"\b(?:any|an?|every|all|those|other|these) (?:other )?(?:country|countries|nations?)\b[^.;!?]{0,12}?\b(?:that|which|who|with|supplying|doing|buying|purchasing|helping|selling|sending|trading|imposing|charging)\b")


def _ziel(satz: str, laender: list, waren: list, alle: bool, post: str = "") -> str:
    """„Autos und Lastwagen aus der EU“, „China“, „alle Länder“, „Länder, die mit dem Iran handeln“"""
    if _DIGITAL.search(satz) or (_DIGITAL.search(post) and _r(r"\bsuch (?:an? )?tax\b").search(satz)):
        return "Länder mit Digitalsteuern"
    if (x := _WER_AUCH.search(satz)) and not _r(r"\bbrics\b").search(satz):
        partner = next(((auf, mit) for auf, mit, _ in _laender(satz[x.end():]) if auf in ("den Iran", "Russland", "Venezuela", "Kuba")), None)
        if partner:
            return f"Länder, die Waffen an {partner[0]} liefern" if _r(r"\b(?:weapons?|arms|missiles?)\b").search(satz) else f"Länder, die mit {partner[1]} handeln"
        if _r(r"\bgames\b").search(satz):
            return "Länder, die sich nicht an Absprachen halten"
    if waren:
        aus = f" aus {_liste([mit for _, mit, _ in laender[:2]])}" if laender else ""
        einfach, doppelt = [n for n, _, _ in waren[:3] if " und " not in n], [n for n, _, _ in waren[:3] if " und " in n]  # „Autos und Medikamente sowie Holz und Möbel“
        return " sowie ".join(t for t in (_liste(einfach), *doppelt) if t) + aus
    if len(laender) >= 4:
        return f"{len(laender)} Länder"
    return _liste([auf for auf, _, _ in laender[:3]]) or ("alle Länder" if alle else "")


# ---------------------------------------------------------------- Abkommen und Gespräche
_ABKOMMEN = r"(?:(?:trade |tariff )?(?:deal|agreement|framework|pact)|trade (?:deal|agreement|talks|negotiations|discussions|meeting))"
_DEAL = _r(
    r"\b(?:reached|made|completed|concluded|agreed(?: to)?|signed|finali[sz]ed|struck|announce[ds]?|deliver|approved|have|formed)\b[^.;!?]{0,90}\b(?:trade deal|trade agreement|deal with|agreement with|framework|massive deal|deal, whereby)\b|"
    r"\b(?:deal|agreement) with [\w ]{2,40} (?:is|has been|was) (?:now )?(?:done|complete\w*|signed|reached|agreed|made|finali[sz]ed)\b|\bdeal was (?:also )?reached\b|\bconcluded our trade deal\b|\bhas agreed to (?:a )?(?:full|complete)\b[^.;!?]{0,40}\bdeal\b|"
    r"\bannounces? (?:a )?(?:landmark|historic)?\s?trade deal\b")
_KEIN_DEAL = _r(r"\b(?:want(?:s|ed)?|hop(?:e|ing)|try(?:ing)?|should|could|must|if|need|goal|working on|very soon|in the hopper|hard to|years ago|last|bad|terrible|worst|waiting|fulfill?|deliver their|obama|biden|nafta|never|violat\w+|not (?:complying|honor\w*))\b")
_GESPRAECH_GUT = _r(
    r"\b(?:very |extremely |really |most )?(?:good|great|productive|excellent|positive|successful|friendly|fantastic|wonderful|terrific|amazing|constructive)(?: and \w+)?\s+(?:\w+\s+){0,2}(?:call|meeting|conversation|talks?|discussions?|negotiations?|progress)\b|"
    r"\b(?:call|meeting|conversation|talks|discussions|negotiations)\b[^.;!?]{0,90}\b(?:went|gone|going|was|were) (?:a )?(?:very |extremely |really |so )?(?:well|good|great|productive|successful)\b|"
    r"\b(?:talks|trade|negotiat\w+)\b[^.;!?]{0,60}\bprogress\b|\bprogress\b[^.;!?]{0,60}\b(?:talks|trade|negotiat\w+)\b|\bshould go (?:very )?well\b|\btotal reset\b|\brelationship (?:is|remains)\b[^.;!?]{0,20}\b(?:good|excellent|strong|great)\b|\bdon't worry about china\b|\bwants? to help china\b|\bit will all be fine\b")
_GESPRAECH_SCHLECHT = _r(
    r"\b(?:terminat\w+|cancel\w+|end(?:ed|ing)?|suspend\w*|break\w* off|call\w* off|stop(?:ped|ping)?|halt\w*)\b[^.;!?]{0,40}\b(?:discussions?|negotiations?|talks|meetings?|business|trade)\b[^.;!?]{0,30}\b(?:with|on|between)\b|"
    r"\b(?:discussions?|negotiations?|talks|meetings?)\b[^.;!?]{0,60}\b(?:(?:are|will be|is|have been|has been) (?:hereby |immediately )*(?:terminated|cancell?ed|suspended|over|ended)|going nowhere)\b|"
    r"\bno (?:reason|longer any reason|need) to (?:meet|talk|negotiate)\b|\bno reason to do so\b|\b(?:violat\w+|broke\w*|not (?:complying|compliant|honor\w*|living up))\b[^.;!?]{0,40}\b(?:deal|agreement|with us)\b|"
    r"\b(?:hostile|aggressive) (?:position|act|move|letter|order)\b|\b(?:very|becoming|extremely) hostile\b|\bextremely hard to make a deal\b|\beconomically hostile\b|\bretribution\b")
_ERWEITERT = _r(r"\bextend\w*\b|\bextension\b")
_TELEFONAT = _r(r"\b(?:phone |telephone )?(?:call|conversation|meeting)\b")
_GESCHAEFT = _r(r"\b(?:deal|trade|agreement|business)(?: \w+)? with (?:the )?[A-Z][a-z]+\b")  # „If Canada makes a deal with China, …“: Die Zölle treffen Kanada
_UNTERWEGS = re.compile(r"(?i:\b(?:heading|headed|going|travell?ing|flying|leaving|on (?:my|our) way|see you)\b(?: back| now)? (?i:to|for|in)) (?:the )?[A-Z][a-z]+")  # Dort ist er noch gar nicht
_LETZTES_WORT = _r(r"\b(?:our recent|years ago|decades|obama|biden|crooked|sleepy joe|when i was)\b")

# ---------------------------------------------------------------- Chips, Exporte
_EXPORT_AUF = _r(r"\b(?:allow(?:ed|ing)?|permit(?:ted|ting)?|let(?:ting)?|approv(?:e|ed|ing)|authori[sz](?:e|ed|ing)|lift(?:ed|ing)?|remov(?:e|ed|ing))\b[^.;!?]{0,80}\b(?:nvidia|amd|intel|chips?|semiconductors?|h20|h200|blackwell|export (?:controls?|restrictions?|ban))\b"
                 r"[^.;!?]{0,120}\b(?:china|ship\w*|sell|sale|sales|export\w*)\b")
_EXPORT_ZU = _r(r"\b(?:impos\w+|institut\w+|plac\w+|tighten\w*|new|add\w*|implement\w*)\b[^.;!?]{0,140}\bexport (?:controls?|restrictions?|bans?|curbs?)\b|"
                r"\b(?:not|never|won't|no longer|stop|ban|block|prohibit)\b[^.;!?]{0,50}\b(?:allow\w*|let|sell\w*|ship\w*|export\w*|sales?)\b[^.;!?]{0,60}\b(?:chips?|semiconductors?|blackwell|nvidia|gpus?|software)\b")
_EXPORT_FREMD = _r(r"\b(?:they (?:want|were|are)|china (?:has|is|was)|sending|stating that they)\b")  # „China will Export Controls verhängen“
_UNTERSUCHUNG = _r(r"\b(?:national security|section (?:232|301)|tariff)\b[^.;!?]{0,60}\b(?:investigations?|proceeding)\b|\bstart(?:ing)? (?:a )?section 301\b")

# ---------------------------------------------------------------- Notenbank
_FED = _r(r"\b(?:powell|warsh|hassett|federal reserve|the fed|fed (?:chair\w*|governor|board)|lisa cook|cook (?:must|should)|chair(?:man)? of the (?:board of governors|fed))\b|\"too late\"")
_FED_NEU = _r(r"\b(?:nominat\w+|appoint\w+|pleased to announce|chosen|choos\w+|select\w+|naming|named|pick(?:ed)?)\b[^.;!?]{0,140}\b(?:chair(?:man|woman)?\b[^.;!?]{0,60}\bfed(?:eral reserve)?|fed(?:eral reserve)?(?:'s)?\b[^.;!?]{0,40}\bchair\w*|board of governors)\b")
_FED_RAUS = _r(r"\b(?:fir(?:e|ed|ing)|remov(?:e|ed|al|ing)|terminat(?:e|ed|ion|ing)|resign(?:ed|s|ation)?|for cause|dismiss\w*|replac(?:e|ed|ing)|lawsuit|sue|sued|put \"out to pasture\")\b")
_FED_FEST = _r(r"\b(?:hereby|effective immediately|have (?:fired|removed|terminated)|is fired|has (?:resigned|been (?:fired|removed)))\b")

# ---------------------------------------------------------------- Krieg und Frieden
# Wo es brennt, wie es in der Überschrift heißt („…: Iran“, „mit dem Iran“) und ob es den ganzen Markt bewegt
_SCHAUPLATZ = tuple((_r(m), name, mit, heiss) for m, name, mit, heiss in (
    (r"\b(?:iran\w*|tehran|hormuz|khamenei|kharg)\b", "Iran", "dem Iran", True),
    (r"\btaiwan\w*\b", "Taiwan", "Taiwan", True),
    (r"\b(?:russian?|putin)\b.*\b(?:ukrain\w+|zelensk\w+)\b|\b(?:ukrain\w+|zelensk\w+)\b.*\b(?:russian?|putin)\b", "Russland und Ukraine", "Russland und der Ukraine", False),
    (r"\b(?:russian?|putin)\b", "Russland", "Russland", False),
    (r"\b(?:ukrain\w+|zelensk\w+)\b", "Ukraine", "der Ukraine", False),
    (r"\bvenezuela\w*\b", "Venezuela", "Venezuela", False),
    (r"\bisrael\w*\b", "Israel", "Israel", False),
    (r"\bnorth korea\w*\b", "Nordkorea", "Nordkorea", False),
    (r"\bcuban?\b", "Kuba", "Kuba", False),
))
_SEITE = (r"(?:we|i|the (?:us|usa|united states)(?: of america)?(?: (?:military|navy|air force|(?:central|southern) command))?|(?:us|american|united states|our(?: \w+){0,3}) (?:military|navy|army|air force|forces|troops|aircraft|planes|bombers|destroyers)|"
          r"(?:us |united states )?central command|israel)")
_TREFFEN = (r"(?:hit(?:s|ting)?|str(?:ikes?|iking|uck)|attack(?:s|ed|ing)?|bomb(?:s|ed|ing)?|destroy(?:s|ed|ing)?|obliterat\w+|decimat\w+|annihilat\w+|blow(?:s|n|ing)? (?:up|out|a hole)|tak(?:e|es|ing) out|taken out|knock(?:s|ed|ing)? out|"
            r"s[au]nk|shoot(?:ing)?|shot down|captured?)")
_NUR = r"(?:(?!\b(?:not|never|no longer|stop|when|they|who|which|that|why|if|because|would|could|should|help|until)\b)[^.;!?])"  # bis zum Verb darf kein neuer Satzteil anfangen
_STRIKE_DEAL = _r(r"\bstr(?:ikes?|uck|iking) (?:up )?(?:an? |the |any )?(?:[\w']+ ){0,3}?(?:deals?|agreements?|bargain|balance)\b")  # „strike a deal“ ist kein Angriff
_ZITIERT = r"should there be|fake news|cnn|msnbc|new york times|wall street journal|washington post|axios|reporters?|hoax|witch hunt|biden|obama|jcpoa|if i were|(?<!that )would have|never would|poll|voters|democrats?|dumocrats?"
_ERZAEHLT = _r(rf"\b(?:{_ZITIERT}|nobel|remember|(?<!did )last (?:week|weekend|month|year)|(?:years?|months?) ago|october 7|(?:were|was) (?:totally |completely )?(?:destroyed|obliterated)|"
               r"nothing to do with|pleased to report that, in addition|must (?:immediately )?stop|hamas|gaza|hostages?|congratulat\w+|book|interview|ambassador|narco\w*|drug\w*|cartels?|antifa|portland|chicago|soldier|heroes|anniversary|jason|biggest story)\b")
_WENN = r"if|should|must|would|could|unless|considering|possible|want(?:s|ed)?|hope(?:fully)?|expect|not|never"
_EBEN = _r(r"\b(?:just|(?:moments?|minutes?|hours?|a short time) ago|as we speak|today|tonight|this (?:morning|afternoon|evening)|last night|currently|right now|at my direction|successful\w*|large[- ]scale)\b")
_GUT_GEREDET = r"(?:good|productive|great|strong|excellent|constructive|positive|serious)(?: and \w+)? (?:talks|conversations?|discussions?|negotiations?)"
# Von oben nach unten, die erste passende Regel gilt: (Muster, muss auch im Satz stehen, darf bis dahin nicht im Satz stehen, Wirkung im Iran/Taiwan, Wirkung anderswo, Richtung, Klasse, Überschrift)
_KRIEG = tuple((_r(m), auch, _r(rf"\b(?:{nicht})\b") if nicht else None, heiss, warm, richtung, klasse, titel) for m, auch, nicht, heiss, warm, richtung, klasse, titel in (
    # Es ist schon passiert: „US aircraft just struck … for violating the Cease Fire“
    (rf"\b{_SEITE}(?:'ve)?\b{_NUR}{{0,90}}?\b(?:{_TREFFEN}|(?:execut|launch|carr[yi]|conduct|complet|deliver)\w+\b[^.;!?]{{0,70}}\b(?:strikes?|attacks?|raids?|bombings?|operations?))\b|\btr(?:y|ied) to get past our\b", _EBEN, _ZITIERT + r"|already|years|months|yesterday|will|we'll|i'll|hold|suspend\w*|cancel\w*|paus\w+|postpon\w+", 3, 2, -1, "Krieg und Angriffe",
     "Trump meldet Militäreinsatz{wer}"),
    # Eine Einigung zerbricht
    (r"\b(?:cease ?-?fire|truce)\b[^.;!?]{0,40}\b(?:is|are) (?:now |officially )?(?:over|dead|ended|finished|terminated|broken)\b", None, "", 3, 2, -1, "Waffenruhe in Gefahr", "Trump: Waffenruhe {mit} ist vorbei"),
    (r"\b(?:cease ?-?fire|truce|deal|agreement|proposal|plan|response)\b[^.;!?]{0,60}\b(?:violat\w+|reject\w+|broken|unacceptable|not (?:be )?acceptable|dead|terminated|cancell?ed)\b|"
     r"\b(?:violat\w+|reject\w+|broke|can't imagine)\b[^.;!?]{0,60}\b(?:cease ?-?fire|truce|deal|agreement|acceptable)\b", None, "", 3, 2, -1, "Waffenruhe in Gefahr", "Trump: Einigung {mit} wackelt"),
    (r"\bcancel\w*\b[^.;!?]{0,60}\b(?:trip|visit|meeting|talks|negotiations)\b", None, "", 3, 2, -1, "Waffenruhe in Gefahr", "Trump sagt Gespräche {mit} ab"),
    (r"\bno (?:talks|conversations|negotiations|discussions)\b[^.;!?]{0,60}\b(?:going on|scheduled|planned)\b", None, "", 3, 0, -1, "Waffenruhe in Gefahr", "Trump: Keine Gespräche {mit}"),
    (r"\bthere will be no deal\b", None, "or|either|if|unless", 3, 0, -1, "Waffenruhe in Gefahr", "Trump lehnt Abkommen {mit} ab"),
    # Es wird ruhiger
    (r"\bblockade\b[^.;!?]{0,50}\b(?:be |been |is )(?:\w+ )?(?:lifted|removed|ended)\b|\b(?:lift\w*|remov\w+|no further)\b[^.;!?]{0,70}\bblockade\b", None, _WENN + "|until", 3, 1, 1, "Waffenruhe", "Trump hebt Seeblockade auf{wer}"),
    (r"\b(?:postpon\w+|paus(?:e|ed|ing)|suspend\w*|hold(?:ing)? (?:off|our|any)|call(?:ed|ing)? off|cancel\w*|extend\w*)\b[^.;!?]{0,90}\b(?:attacks?|strikes?|bombings?|destruction|deadline)\b", None,
     r"(?:will|do|did|does|have|has|are|is) not|won't|never", 3, 2, 1, "Waffenruhe", "Trump meldet Entspannung{wer}"),
    (r"\b(?:not (?:going to|be)|will not|won't|no longer) (?:be )?(?:attack|strike|bomb|hit)\w*\b|\bturn around and head home\b", None, "if|unless|they will not", 3, 2, 1, "Waffenruhe", "Trump meldet Entspannung{wer}"),
    (r"\b(?:negotiations|talks)\b[^.;!?]{0,30}\b(?:cease ?-?fire|truce)\b", None, "if|not|never|no", 3, 2, 1, "Waffenruhe", "Trump meldet Gespräche über Waffenruhe{wer}"),
    (r"\b(?:agree\w*|extend\w*|begin\w*|start(?:s|ed)?|announce|there (?:is|will be)|accept(?:s|ed)?|signed|reached)\b[^.;!?]{0,110}\b(?:cease ?-?fire|truce)\b(?! (?:period|basis|violation))|"
     r"\b(?:cease ?-?fire|truce)\b[^.;!?]{0,110}\b(?:agreed|extended|in effect|begins?|start(?:s|ed)?|holding|reached|signed|accepted)\b", None, _WENN + r"|violat\w*|basis|period|over", 3, 2, 1, "Waffenruhe", "Trump meldet Waffenruhe{wer}"),
    (r"\b(?:asked|requested|looking (?:to do|for)|wants?|begging)\b[^.;!?]{0,70}\b(?:cease ?-?fire|truce)\b", None, "if|unless|not|never|reporters?", 3, 0, 1, "Waffenruhe", "Trump stellt Waffenruhe in Aussicht{wer}"),
    (r"\biran\w*\b[^.;!?]{0,30}\b(?:asked|requested)\b[^.;!?]{0,40}\b(?:a meeting|for talks|to (?:talk|meet))\b", None, "if|not|never", 3, 0, 1, "Waffenruhe", "Trump: Iran bittet um Gespräche"),
    (r"\b(?:deal|agreement|transaction)\b[^.;!?]{0,70}\b(?:is (?:now )?(?:fully )?(?:complete|completed|done|signed|agreed)|has been (?:largely |fully )?(?:negotiated|reached|signed|agreed|completed)|(?:scheduled to (?:get|be)|will be|to be) signed)\b|"
     r"\b(?:reached|signed|concluded|completed)\b[^.;!?]{0,50}\b(?:peace (?:deal|agreement)|(?:deal|agreement) with (?:the islamic republic of )?iran)\b", None, _WENN + "|until|worst|before", 3, 3, 1, "Waffenruhe", "Trump meldet Einigung{wer}"),
    (r"\bstrait\b[^.;!?]{0,40}\b(?:is|be) (?:now )?(?:fully|completely|totally|officially) (?:and \w+ )?open\b|\ballow\b[^.;!?]{0,40}\bstrait\b[^.;!?]{0,30}\bopen\b|\bauthori[sz]e\b[^.;!?]{0,40}\bopening of the strait\b|\bstrait\b[^.;!?]{0,20}\bwill be opened\b|"
     r"\bnever close the strait\b", None, _WENN.replace("|never", "") + "|until|when|soon", 3, 0, 1, "Waffenruhe", "Trump: Straße von Hormus ist offen"),
    (r"\bwinding down\b[^.;!?]{0,60}\bmilitary\b|\bend our military operations?\b|\bepic fury will be at an end\b|\bwar (?:is|has) (?:now )?(?:officially )?(?:over|ended)\b", None, _WENN + r"|as soon as|when|once|after|until", 3, 2, 1, "Waffenruhe", "Trump stellt Kriegsende in Aussicht{wer}"),
    (r"\bprogress\b[^.;!?]{0,60}\b(?:agreement|deal|peace)\b|\b(?:very |so |extremely )close to (?:an? |the )?(?:\w+ ){0,3}(?:deal|agreement|peace)\b|"
     r"\b(?:talks|negotiations|discussions|conversations)\b[^.;!?]{0,60}\b(?:proceeding|continuing|going|moving)\b[^.;!?]{0,40}\b(?:nicely|well|rapid|rapidly|orderly|constructive|smoothly)\b|\b" + _GUT_GEREDET + r"\b", None, _WENN + "|but|until", 3, 0, 1, "Waffenruhe",
     "Trump lobt Gespräche {mit}"),
    (r"\biran\w*\b[^.;!?]{0,20}\bha(?:s|ve) (?:just |fully |completely |and |also |now )*agreed to\b|\b(?:sanctions?|tariff)\b[^.;!?]{0,20}\brelief\b|\bnegotiations with iran continue\b", None, "if|untrue|story|dropped", 2, 0, 1, "Waffenruhe", "Trump meldet Bewegung in den Gesprächen {mit}"),
    # Es wird ernst
    (r"\b(?:begin\w*|start\w*|reinstat\w+|order\w+|impos\w+|announc\w+|have a full)\b[^.;!?]{0,70}\bblockad\w+|\bto blockade\b|\bblockading\b", None, "should it|not|no", 3, 2, -1, "Krieg und Angriffe", "Trump kündigt Seeblockade an{wer}"),
    (rf"\b{_SEITE},?(?:'ll| will| shall| are going to| is going to| is about to)\b{_NUR}{{0,110}}?\b{_TREFFEN}\b|\b(?:they|iran|iranians?)\b[^.;!?]{{0,30}}\bwill be (?:\w+ ){{0,2}}(?:hit|attacked|struck|bombed|destroyed|obliterated)\b|"
     r"\bordered\b[^.;!?]{0,60}\b(?:shoot|strike|attack|bomb|destroy)\b|\ball hell\b|\bfire,? and fury\b|\bwhole civili[sz]ation\b|\bliving in hell\b|\bpower plant day\b|\bbombing starts\b|\bshould (?:immediately )?evacuate\b|\bbombing\b[^.;!?]{0,30}\bwill continue\b|\b(?:they|iran) will (?:now )?have to pay the price\b", None, _ZITIERT, 3, 2, -1, "Krieg und Angriffe",
     "Trump droht mit Angriff{wer}"),
    (r"\biran\w*\b[^.;!?]{0,70}(?<!been )\b(?:shot (?:down|at)|fire bullets|fired (?:at|on|upon|\w+ missiles?)|taken (?:some )?shots at|launched)\b|\bunder fire\b", None, _ZITIERT + "|last week|years", 3, 0, -1, "Krieg und Angriffe", "Trump meldet Beschuss{wer}"),
    (r"\btargets have been (?:\w+ ){0,2}(?:taken out|hit|struck|destroyed)\b|\bthis massive strike\b|\bbridge\b[^.;!?]{0,30}\btumbling down\b|\b(?:in )?(?:retribution|retaliation) for\b|\bkhamenei\b[^.;!?]{0,60}\bis dead\b", None, _ZITIERT, 3, 0, -1, "Krieg und Angriffe",
     "Trump meldet Militäreinsatz{wer}"),
    # Drohgebärden und Geschäfte: nur, wenn der Kurs reagiert
    (r"\bcrushing economic\b|\beconomic (?:warfare|consequences|d-day)\b|\bsecondary sanctions\b|\b(?:new|additional|massive|major|severe|(?:large scale|banking)) (?:\w+ )?sanctions\b", None, _ZITIERT + "|relief", 2, 2, -1, "Krieg und Angriffe", "Trump droht mit Sanktionen{wer}"),
    (r"\b(?:will be met with|full strength|will come down|secondary tariffs?|ultimatum|(?:time is|is) running out|clock is ticking|last chance|final warning|severe consequences|unconditional surrender|will be subject to|(?:nothing|anything) left of|consequences\b[^.;!?]{0,60}\bnever (?:been )?seen before|"
     r"before it is too late|no turning back|locked and loaded|pay (?:the|a \w+(?: \w+)?) price|shootin'? starts|get (?:their act together|smart|serious|moving)|hasn't even started|armada|ordered (?:\w+ ){1,4}submarines?|not the (?:agreement|deal) we)\b", None, _ZITIERT, 2, 0, -1, "Krieg und Angriffe",
     "Trump droht im Streit {mit}"),
    (r"\bairspace\b[^.;!?]{0,60}\bclosed\b", None, "", 2, 2, -1, "Krieg und Angriffe", "Trump erklärt Luftraum für gesperrt{wer}"),
    (r"\b(?:escort\w*|guide)\b[^.;!?]{0,40}\b(?:tankers?|ships?)\b", None, "not", 2, 0, 1, "Waffenruhe", "Trump will Schiffe in der Straße von Hormus schützen"),
    (r"\b(?:re)?open\w*\b[^.;!?]{0,40}\bhormuz\b|\bhormuz\b[^.;!?]{0,60}\b(?:closed|(?:re)?open\w*|blockad\w*|mines?|toll)\b", None, _ZITIERT, 2, 0, 0, "Krieg und Angriffe", "Trump schreibt über die Straße von Hormus"),
))
_ANTWORT = _r(r"\b(?:response|proposal|plan|offer|answer|letter|terms)\b")
_UNANNEHMBAR = _r(r"\b(?:totally |completely |absolutely )?unacceptable\b|\bdon't like it\b")
_REDET_MIT = _r(r"\b(?:talks?|conversations?|discussions?|meetings?|negotiations?|call)\b[^.;!?]{0,25}\bwith\b\s+([^.;!?]{0,70})")

# ---------------------------------------------------------------- Rest
_KAUFEN = _r(r"\b(?:great|good|perfect|best|right) time to buy\b(?! (?:a|an|your|our|the) (?:house|home|car|book))|\btime to buy stocks?\b|\bbuy (?:the dip|stocks now)\b")
_RUHE = _r(r"^\W*(?:be cool|hang tough|don't panic|be strong, courageous)\b")
_AUFTRITT = _r(r"\b(?:news|press) conference\b|\baddress (?:to )?the nation\b|\b(?:big|major|very important) announcement\b|\bwill be (?:making|giving|holding)\b[^.;!?]{0,40}\b(?:statement|announcement|speech|address)\b")
_AUFTRITT_THEMA = (("Zölle und Handel", _r(r"\btariffs?\b|\btrade\b|\bliberation day\b")), ("Notenbank", _r(r"\bfed(?:eral reserve)?\b|\bpowell\b|\binterest rates?\b")), ("Iran", _r(r"\biran\w*\b|\bhormuz\b")),
                   ("China", _r(r"\bchina\b|\bpresident xi\b")), ("Medikamentenpreise", _r(r"\bdrug prices?\b|\bpharma\w*\b|\bmost favored\b")), ("Chips und KI", _r(r"\bchips?\b|\bsemiconductors?\b|\bartificial intelligence\b|\bA\.?I\.?\b")))
_UHR = _r(r"\b(\d{1,2})(?::(\d\d))?\s?(am|pm)\b")
_ARZNEI = _r(r"\b(?:prescription drugs?|drug prices?|pharmaceuticals?(?:/drug)?|most favored nations?)\b")
_ARZNEI_RUNTER = _r(r"\b(?:will be|to be|be|are) (?:cut|reduced|slashed|lowered)\b|\b(?:reduced?|cut|slash\w*|lower\w*)\b[^.;!?]{0,80}\b(?:by|from|up to) \d+ ?%|\bexecutive order\b|\bgoing down\b[^.;!?]{0,40}\d+ ?%")
_KREDITKARTE = _r(r"\bcredit cards?\b[^.;!?]{0,120}\b(?:\d+ ?%|cap|interest)\b|\bcap\b[^.;!?]{0,40}\bcredit card\b")
_DIGITAL = _r(r"\bdigital (?:tax\w*|services? (?:tax|legislation)|markets? (?:act|regulations?))\b")
_KI_REGELN = _r(r"\b(?:artificial intelligence|A\.?I\.?)\b[^.;!?]{0,140}\b(?:executive order|federal standard|one rule|moratorium|ban|licen[cs]e|pay their (?:own|fair)|own (?:power|electricity))\b|\bexecutive order\b[^.;!?]{0,100}\b(?:artificial intelligence|A\.?I\.?)\b|"
                r"\bdata cent(?:er|re)s?\b[^.;!?]{0,120}\b(?:pay|electricity bills?|own power)\b")
_SHUTDOWN_VORBEI = _r(r"\bshutdown\b[^.;!?]{0,40}\b(?:is over|has ended|ended|over)\b|\b(?:ended|signed|signing)\b[^.;!?]{0,60}\bshutdown\b|\bgovernment\b[^.;!?]{0,30}\bre-?open(?:ed|s)?\b")
_FIRMA_SCHLECHT_FEST = _r(r"\b(?:terminat\w+|cancel\w*|revok\w+|licen[cs]e|subsid(?:y|ies|ized?)|contracts?|investigat\w+|section 301|sanction\w*|ban(?:ned)?|sue|sued|suing|lawsuit|antitrust|monopol\w+|break up|broken up|tax(?:ed)?|penalt\w+|fined?|must (?:resign|pay|stop|be)|"
                          r"should (?:immediately )?(?:terminate|fire|resign|pay|be (?:fired|investigated|terminated))|boycott)\b")
# „Europe today hit another great American company, Google, with a fine“: Da nimmt er die Firma in Schutz
_FIRMA_SCHUTZ = _r(r"\b(?:(?:should|must) be allowed to|should not have been|shouldn't have been|(?:get )?their money back|unfair(?:ly)?|discriminat\w+|another great american company|radical left lunatics|attack and do harm|forced to pay|otherwise go to american)\b")
_BESTREITET = _r(r"^\W*(?:this is not (?:so|true)|not (?:so|true)|wrong|false|fake)\b")
_FIRMA_SCHLECHT = _r(r"\b(?:shame|disgrace\w*|terrible|crazy|train wreck|bad|corrupt|rip(?:ping)? off|gouging|dishonest|disappointed|conflicted|stupid|loser|horrible|radical left)\b")
_FIRMA_GUT_FEST = _r(r"\b(?:approv\w+|allow\w*|permit(?:s|ted)?|(?:correct|right|proper)(?: and \w+)? decision|partnership|stake|contract (?:awarded|with)|deal with|exempt\w*|dropp(?:ed|ing) (?:the )?(?:case|lawsuit|investigation))\b")
_FIRMA_GUT = _r(r"\b(?:great (?:american )?compan\w+|congratulations|thank you|invest\w*|commit\w*|amazing|incredible|fantastic|terrific|show of confidence|thrive|genius|great job|record)\b")
# Er schreibt über das, was die Presse über ihn schreibt: „The Failing New York Times …“
_PRESSE = _r(r"^.{0,140}\b(?:failing|fake news|corrupt|third rate|disgusting|crooked)\b[^.!?]{0,60}\b(?:new york times|cnn|wall street journal|washington post|media|abc|nbc|cbs|axios|reporters?)\b|^.{0,60}\b(?:new york times|cnn|wall street journal|washington post|axios)\b")
_KRIEGSGEBIET = ("den Iran", "Russland", "Venezuela", "Kuba")  # Mit denen geht es nicht um Handel
_NICHT_SEINS = _r(r"\bcomplete and total endorsement\b|^\s*RT\b|\bget out and vote\b|\bendorse(?:d|ment)?\b.{0,80}\b(?:senate|congress|governor|district)\b")


@dataclass(frozen=True)
class _Fund:
    art: str
    klasse: str
    wirkung: int
    richtung: int
    titel: str
    satz: str
    stelle: int = 0
    aktien: tuple[str, ...] = ()
    nur_aktie: bool = False
    kurz: str = ""


def _woertlich(text: str, satz: str) -> str:
    """Die Stelle so, wie er sie geschrieben hat: Zum Suchen wurde „U.S.“ zu „US“ und „P.M.“ zu „pm“."""
    def zeichen(t: str) -> tuple[str, list[int]]:
        paare = [(c, i) for i, z in enumerate(t) for c in unicodedata.normalize("NFKC", z).lower() if c.isalnum()]
        return "".join(c for c, _ in paare), [i for _, i in paare]
    vorn, hinten = satz.startswith("… "), satz.endswith(" …")
    kern, (alles, wo) = zeichen(satz)[0], zeichen(text)
    if not kern or (anfang := alles.find(kern)) < 0:
        return satz
    von, bis = wo[anfang], wo[anfang + len(kern) - 1] + 1
    while von and text[von - 1] in "$“\"(":
        von -= 1
    bis = bis if hinten else bis + len(re.match(r"[%.!?)”\"'’]*", text[bis:])[0])
    return ("… " if vorn else "") + re.sub(r"\s+", " ", text[von:bis]) + (" …" if hinten else "")


def _stelle(satz: str, wo: int, laenge: int = 230) -> str:
    """Die Stelle im Satz, um die es geht. Seine Sätze sind oft 400 Zeichen lang."""
    if len(satz) <= laenge:
        return satz
    anfang = 0
    if wo > laenge * 0.45:
        grenzen = [m.end() for m in re.finditer(r"[,;:–—-]\s+", satz[:wo])]
        anfang = next((g for g in grenzen if wo - g <= laenge * 0.45), max(0, satz.rfind(" ", 0, max(1, wo - 60)) + 1))
    teil = satz[anfang:]
    if len(teil) > laenge:
        teil = teil[:teil.rfind(" ", 0, laenge - 1)].rstrip(" ,;:–-") + " …"
    return ("… " if anfang else "") + teil


def _dauer(satz: str) -> str:
    """„for another 90 days“ → „90 Tage“"""
    x = _r(r"\b(\d+|one|two|three|five|a)[- ](day|week|month|year)s?\b").search(satz)
    if not x:
        return ""
    zahl = {"one": "1", "a": "1", "two": "2", "three": "3", "five": "5"}.get(x[1].lower(), x[1])
    einzahl, mehrzahl = {"day": ("Tag", "Tage"), "week": ("Woche", "Wochen"), "month": ("Monat", "Monate"), "year": ("Jahr", "Jahre")}[x[2].lower()]
    return f"{zahl} {einzahl if zahl == '1' else mehrzahl}"


def _zoelle(satz: str, davor: str, danach: str, post: str) -> _Fund | None:
    if not _r(rf"\b{_Z}\b|\b\d+[- ]day pause\b|\bagreed to the extension\b|\bextend\b.{{0,60}}\bdeal\b").search(satz):
        return None
    laender, waren, alle = _laender(_GESCHAEFT.sub(" ", satz)) or _laender(satz), _waren(satz), bool(_ALLE.search(satz) or _WER_AUCH.search(satz))
    if not laender and not waren and not alle:
        laender = _laender(davor)
    elif not laender and waren and len(rundum := _laender(post)) == 1:  # „Cars will be charged 50%“ in einem Beitrag, in dem es nur um Kanada geht
        laender = rundum
    if x := _r(r"\b(?:charged|paid) (?:to|by) (?:the )?([\w ]{3,20}?) (?:by|to) the (?:united states|usa?)\b").search(satz):
        laender = _laender(x[1]) or laender
    gross = any(g for _, _, g in laender) or (alle and not laender) or len(laender) >= 4
    wirkung = max((w for _, _, w in waren), default=3 if gross else 2)
    if waren and laender and not gross:
        wirkung = min(wirkung, 2)
    aktien = tuple(dict.fromkeys(s for _, a, _ in waren for s in a)) or (_CHINA_AKTIEN if any(a == "China" for a, _, _ in laender) else ())
    ziel = _ziel(satz, laender, waren, alle, post)
    if ziel.startswith("Länder") and "Iran" in ziel:
        gross, wirkung = True, 3  # Chinas Fabriken kaufen dort ihr Öl
    if not ziel and (x := _GEGENSTAND.search(satz)):
        ziel = f"‚{x[1]}‘"

    if (m := _RUNTER.search(satz)) and not _RUNTER_FREMD.search(satz) and not _KEINE_WERBUNG.search(satz):
        erweitert, zeit = _ERWEITERT.search(m[0]), _dauer(satz)
        pause = erweitert or _r(r"\bpaus\w+|\bsuspen\w+|\bdelay\w*|\bpostpon\w+|\bhold\b").search(m[0])
        if erweitert:  # „Mexico will continue to pay …, 25% Tariff on Cars“ zählt nur auf, was gleich bleibt
            ziel = _ziel(satz, laender, [], alle)
        fuer = f" für {ziel}" if ziel else ""
        titel = f"Trump verlängert die Zoll-Pause{fuer}" if erweitert else f"Trump setzt Zölle{fuer} aus" if pause else f"Trump nimmt Zölle{fuer} zurück"
        wirkung = max(wirkung, 3) if gross or not ziel else wirkung
        return _Fund("runter", "Zölle gelockert", wirkung, 1, titel + (f": {zeit}" if zeit else ""), satz, m.start(), aktien, kurz=(f"{zeit} Pause" if zeit else "Pause" if pause else "weniger") + fuer)

    m = _HOCH_FEST.search(satz)
    zahlt = None if m else _HOCH_ZAHLEN.search(satz)
    if not (m or zahlt) or _KEINE_WERBUNG.search(satz):
        return None
    if _KEIN_ZOLL_HOCH.search(satz) and not _DOCH_ZOLL.search(satz):
        return None
    prozent = _prozente(satz) or (_prozente(danach) if re.search(rf"\b{_Z}\b", danach, re.IGNORECASE) and not _KEIN_ZOLL_HOCH.search(danach) else "")
    droht = bool(_BEDINGT.search(satz))
    ab = _datum(satz) if not droht or _AB.search(satz) else ""
    stelle = (m or zahlt).start()
    if (z := _r(rf"\b{_Z}\b").search(satz, stelle)):
        stelle = max(stelle, z.start() - 60)
    firma = next(((s, n) for s, n, muster in _FIRMEN if (x := muster.search(satz)) and _r(r"\b(?:paid by|on|against|from)\b.{0,12}$").search(satz[:x.start()])), None)
    doppelt = not prozent and _r(r"\bdoubl(?:e|ed|ing)\b").search(satz)
    kern = ", ".join(t for t in (" ".join(t for t in (prozent, f"auf {ziel}" if ziel else "") if t), ab) if t)
    if firma:
        return _Fund("hoch", "Zölle", 3, -1, f"Trump droht {firma[1]} mit Zöllen" + (f": {prozent}" if prozent else ""), satz, stelle, (firma[0],), True)
    greifbar = prozent or _AB.search(satz) or _r(r"\b(?:massive|hereby|immediately|effective|implement\w+|signed|substantial\w*|much higher|large scale|instructed|decided)\b").search(satz)
    if not greifbar or (zahlt and not droht):
        wirkung = min(wirkung, 2)
    elif wirkung == 1 and gross and any(int(x) >= 100 for x in re.findall(r"\b(\d{3}) ?%", satz)):
        wirkung = 2  # „200 % auf Wein aus der EU“ ist ein Handelsstreit, nicht nur Wein
    titel = ("Trump droht mit doppelten Zöllen" if doppelt and droht else "Trump verdoppelt Zölle" if doppelt else "Trump droht mit Zöllen" if droht else "Trump kündigt Zölle an") + (f": {kern}" if kern else "")
    filme = [n for n, _, _ in waren] == ["Filme"]
    return _Fund("zahlt" if zahlt else "hoch", "Zölle", wirkung, -1, titel, satz, stelle, aktien, filme, kurz=" ".join(t for t in (prozent, f"auf {ziel}" if ziel else "") if t) or "neue Zölle")


def _handel(satz: str, davor: str, post: str) -> _Fund | None:
    satz_ohne = _UNTERWEGS.sub(" ", satz)
    laender = [l for l in _laender(satz_ohne, True) or _laender(davor, True) if l[0] not in _KRIEGSGEBIET or _r(r"\btrade\b|\btariffs?\b").search(satz)]
    if not laender or _LETZTES_WORT.search(satz) or _PRESSE.search(satz):
        return None
    gross, china = any(g for _, _, g in laender), any(a == "China" for a, _, _ in laender)
    mit, auf = ("China", "China") if china else (_liste([m for _, m, _ in laender[:2]]), _liste([a for a, _, _ in laender[:2]]))
    aktien = _CHINA_AKTIEN if china else ()
    handel = bool(_r(r"\btrade\b|\btariffs?\b|\bdeal\b|\bmarkets?\b").search(post))
    if m := _GESPRAECH_SCHLECHT.search(satz):
        abbruch = _r(r"\bterminat|\bcancel|\bend|\bsuspend|\bbreak|\bcall|\bstop|\bhalt|\bno (?:reason|need)|\bgoing nowhere").search(m[0])
        erwaegt = _r(r"\bconsidering\b|\bif\b").search(satz)
        if (_r(r"\bwar\b").search(m[0]) and not handel) or not (handel or china):
            return None
        titel = (f"Trump droht {mit} mit Abbruch der Gespräche" if abbruch and erwaegt else f"Trump bricht Gespräche mit {mit} ab" if abbruch else
                 f"Trump wirft {mit} Vertragsbruch vor" if _r(r"violat|broke|not ").search(m[0]) else f"Trump greift {auf} an")
        return _Fund("schlecht", "Handelsgespräche geplatzt" if abbruch or not china else "Streit zwischen USA und China", 3 if gross and not erwaegt else 2, -1, titel, satz, m.start(), aktien)
    gut = _GESPRAECH_GUT.search(satz)
    if (m := _DEAL.search(satz)) and handel and not _KEIN_DEAL.search(satz) and not (gut and _TELEFONAT.search(gut[0])):
        if _r(r"\b(?:iran|ukrain\w+|israel|hamas|gaza|cease ?fire|peace|hostages?|minerals?)\b").search(satz):
            return None
        return _Fund("deal", "Handelsabkommen", 3 if gross else 2, 1, f"Trump meldet Handelsabkommen mit {mit}", satz, m.start(), aktien)
    if gut and (china or handel) and not _r(r"\b(?:ukraine|fentanyl|years ago)\b").search(satz):
        beruhigt = _r(r"don't worry|help china|be fine").search(gut[0])
        nochmal = _r(r"\bshould go\b").search(gut[0]) or _r(r"^\W*my\b[^.;!?]{0,60}\bwas an?\b").search(satz)  # „My meeting … was a great one“ schreibt er Tage danach
        return _Fund("gut", "Entspannung zwischen USA und China" if china else "Handelsgespräche", (2 if nochmal else 3) if china else 2 if gross else 1, 1,
                     "Trump beruhigt im Streit mit China" if beruhigt else f"Trump lobt Gespräche mit {mit}", satz, gut.start(), aktien)
    return None


def _technik(satz: str) -> _Fund | None:
    if (m := _EXPORT_AUF.search(satz)) and not _r(r"\bnot (?:be )?(?:allow|permit|let|approv)|\b(?:should|must) be allowed\b").search(satz):
        return _Fund("chips", "Exportregeln gelockert", 3, 1, "Trump erlaubt Chip-Verkäufe" + (" nach China" if _r(r"\bchina|chinese\b").search(satz) else ""), satz, m.start(), CHIPS)
    if (m := _EXPORT_ZU.search(satz)) and not (_EXPORT_FREMD.search(satz) and not _r(r"\bwe will\b|\bwill impose\b").search(satz)):
        ware = "Software" if _r(r"\bsoftware\b").search(satz) and not _r(r"\bchips?\b").search(satz) else "Chips"
        titel = f"Trump droht mit Export-Verboten für {ware}" if _BEDINGT.search(satz) else f"Trump kündigt Export-Verbote für {ware} an"
        return _Fund("chips", "Exportregeln und Verbote", 3, -1, titel, satz, m.start(), ("MSFT", "ORCL") if ware == "Software" else CHIPS)
    if (m := _UNTERSUCHUNG.search(satz)) and (waren := _waren(satz)):
        return _Fund("hoch", "Zölle", max(w for _, _, w in waren), -1, f"Trump lässt Zölle prüfen: auf {_liste([n for n, _, _ in waren[:3]])}", satz, m.start(),
                     tuple(dict.fromkeys(s for _, a, _ in waren for s in a)), kurz="Prüfung")
    return None


def _notenbank(satz: str) -> _Fund | None:
    if not _FED.search(satz):
        return None
    if (m := _FED_NEU.search(satz)) and not _r(r"\b(?:speculation|was going to|would have been|will be announcing)\b").search(satz):
        chef = _r(r"\bchair\w*\b(?! of supervision)").search(satz) and not _r(r"\bvice chair|council of economic|current chairman").search(satz)
        x = _r(r"\b(?:nominat\w+|appoint\w+|that|naming|named|choose|chosen|select\w*|pick(?:ed)?)\s+").search(satz)
        name = re.match(r"(?:(?:[A-Z][a-z]+|[A-Z]\.) ){1,3}[A-Z][a-z]+(?:-[A-Z][a-z]+)?", satz[x.end():]) if x else None
        wer = f": {name[0]}" if name and not _r(r"\bfederal|reserve|chair").search(name[0]) else ""
        return _Fund("fed", "Neue Führung der Notenbank", 3 if chef else 2, 0, f"Trump {'nennt neuen Notenbank-Chef' if chef else 'besetzt Posten bei der Notenbank'}{wer}", satz, m.start())
    if (m := _FED_RAUS.search(satz)) and not _r(r"\b(?:wall street journal|untruthful|not (?:planning|going) to fire|just like|typically)\b").search(satz):
        fest = bool(_FED_FEST.search(satz))
        return _Fund("fed", "Streit um die Notenbank", 3 if fest else 2, -1, "Trump feuert Mitglied der Notenbank-Spitze" if fest else "Trump will Wechsel an der Notenbank-Spitze", satz, m.start())
    return None


def _krieg(satz: str, davor: str, danach: str, post: str) -> _Fund | None:
    """Wer tut was? „We will hit Iran“ ist eine Drohung, „strike a deal“ nicht. Um welches Land es geht, steht oft nur in einem anderen Satz."""
    satz = _STRIKE_DEAL.sub(" ", satz)
    rundum = post if len(post) < 900 else f"{davor} {danach}"  # In einem langen Beitrag über alles Mögliche gehört „Iran“ nicht zu jedem Satz
    hier = next((x for x in _SCHAUPLATZ if x[0].search(satz)), None)
    ort = hier or next((x for x in _SCHAUPLATZ if x[0].search(rundum)), None)
    if ort is None:
        return None
    _, name, mit, heiss = ort
    einsetzen = {"wer": f": {name}", "mit": f"mit {mit}"}
    if heiss and _UNANNEHMBAR.search(satz) and _ANTWORT.search(davor) and not _ERZAEHLT.search(davor):
        return _Fund("krieg", "Waffenruhe in Gefahr", 3, -1, f"Trump: Einigung mit {mit} wackelt", satz)
    for muster, auch, nicht, im_iran, anderswo, richtung, klasse, titel in _KRIEG:
        wirkung = im_iran if heiss else anderswo
        if not wirkung or not (m := muster.search(satz)) or (auch and not auch.search(satz)) or (nicht and nicht.search(satz[:m.end()])):
            continue
        if _ERZAEHLT.search(satz) and "Luftraum" not in titel:
            continue
        if titel.startswith("Trump lobt") and (name != "Iran" or (not hier and not _r(r"\b(?:deal|agreement|peace|negotiat\w+)\b").search(m[0])) or ((x := _REDET_MIT.search(satz)) and not _r(r"\biran|\bregime\b").search(x[1]))):
            continue  # Ein gutes Gespräch mit dem Premier von Katar ist keines mit dem Iran
        if richtung == 0 and _PRESSE.search(post):
            continue
        if not heiss and name != "Russland" and _r(r"\blarge[- ]scale\b|\bcaptured\b|\binva(?:ded|sion)\b").search(satz) and "Militäreinsatz" in titel:
            wirkung = 3
        if "Sanktionen" in titel and name == "Russland und Ukraine":
            einsetzen["wer"] = ": Russland"
        return _Fund("krieg" if richtung < 0 else "frieden" if richtung > 0 else "thema", klasse, wirkung, richtung, titel.format(**einsetzen), satz, m.start(), kurz=name)
    if heiss and hier:
        return _Fund("thema", "Krieg und Angriffe", 1, 0, f"Trump schreibt über {'den Iran' if name == 'Iran' else name}", satz, hier[0].search(satz).start())
    return None


def _sonstiges(satz: str, davor: str, zeit: datetime | None) -> _Fund | None:
    if m := _KAUFEN.search(satz):
        return _Fund("kaufen", "Trump zum Aktienmarkt", 3, 1, "Trump: „Jetzt ist eine gute Zeit zum Kaufen“", satz, m.start())
    if m := _RUHE.search(satz):
        return _Fund("kaufen", "Trump zum Aktienmarkt", 2, 1, "Trump beruhigt die Anleger", satz, m.start())
    if m := _AUFTRITT.search(satz):
        thema = next((name for name, muster in _AUFTRITT_THEMA if muster.search(satz)), "")
        if thema and not _r(r"\b(?:yesterday|was|watch|greatest|one of|ever seen|this morning announcing|prior to)\b").search(satz):
            return _Fund("auftritt", "Trump kündigt Auftritt an", 3, 0, f"Trump spricht{_uhrzeit(satz, zeit)} über {thema}", satz, m.start())
    if (m := _ARZNEI_RUNTER.search(satz)) and (_ARZNEI.search(satz) or (_ARZNEI.search(davor) and len(satz) > 40)) and not _r(rf"\b{_Z}\b").search(satz):
        return _Fund("arznei", "Medikamentenpreise", 3 if _r(r"\d+ ?%|\bexecutive order\b").search(satz) else 2, -1, "Trump will Medikamentenpreise senken", satz, m.start(), ("LLY",), True)
    if m := _KREDITKARTE.search(satz):
        return _Fund("bank", "Zinsdeckel für Kreditkarten", 3, -1, "Trump will Kreditkarten-Zinsen deckeln", satz, m.start(), ("JPM",), True)
    if (m := _KI_REGELN.search(satz) or (_r(r"\bAI\b|\bartificial intelligence\b").search(davor) and _r(r"\bone rule\b[^.;!?]{0,30}\bexecutive order\b").search(satz))):
        return _Fund("ki", "KI-Regeln", 2, 0, "Trump kündigt Regeln für KI an", satz, m.start(), ("NVDA", "MSFT", "GOOGL", "META", "AMZN"))
    if (m := _DIGITAL.search(satz)) and (_laender(davor + " " + satz) or _r(r"\bcountr(?:y|ies)\b|\bnations?\b|\bamerican? (?:\w+ )?(?:tech|compan)").search(davor + " " + satz)):  # Die von Virginia betrifft niemanden
        return _Fund("digital", "Streit um Digitalsteuern", 2, 0, "Trump greift Digitalsteuern an", satz, m.start(), ("GOOGL", "META", "AMZN", "AAPL"))
    if (m := _SHUTDOWN_VORBEI.search(satz)) and not _r(r"\b(?:democrats?|must|should|want|if)\b").search(satz):
        return _Fund("shutdown", "US-Shutdown vorbei", 2, 1, "Trump: Der Shutdown ist vorbei", satz, m.start())
    if (m := _r(r"\bfire\b[^.;!?]{0,80}\b(?:immediately|appointee|commissioner)\b").search(satz)) and _r(r"\blabor statistics\b|\bjobs? numbers?\b").search(davor + satz):
        return _Fund("daten", "Streit um US-Daten", 2, -1, "Trump feuert Chefin der US-Statistik", satz, m.start())
    return None


def _uhrzeit(satz: str, zeit: datetime | None) -> str:
    """„10:00 P.M.“ in Washington → „ um 04:00 Uhr“ bei uns"""
    x = _UHR.search(satz)
    if not x or not 1 <= int(x[1]) <= 12:
        return ""
    jetzt = zeit or datetime.now(timezone.utc)
    dort = jetzt.astimezone(ZoneInfo("America/New_York")) + timedelta(days=1 if _r(r"\btomorrow\b").search(satz) else 0)
    hier = dort.replace(hour=int(x[1]) % 12 + (12 if x[3].lower() == "pm" else 0), minute=int(x[2] or 0), second=0, microsecond=0).astimezone(ZoneInfo("Europe/Berlin"))
    tage = (hier.date() - jetzt.astimezone(ZoneInfo("Europe/Berlin")).date()).days
    return {0: f" heute um {hier:%H:%M} Uhr", 1: f" morgen um {hier:%H:%M} Uhr"}.get(tage, "")


def _firma(satz: str, danach: str) -> _Fund | None:
    """Er schreibt über eine Firma aus der Beobachtungsliste. Ob das den Kurs bewegt, zeigt meist erst der Kurs."""
    genannt = sorted((x.start(), s, n) for s, n, muster in _FIRMEN if (x := muster.search(satz)))
    if not genannt or len(genannt) > 2 or (satz.count(",") > 7 and len(satz) < 30 * satz.count(",")):
        return None  # „Hyundai, Amazon, Siemens, Pratt …“: eine Aufzählung sagt nichts über die einzelne
    wo, symbol, name = genannt[0]
    if _r(r"\b(?:order your copy|book|number one on|jail|terrorist|thugs|fbi|birthday|astronauts|fake concept|fake news)\b").search(satz):
        return None
    aktien = tuple(s for _, s, _ in genannt)
    fest, schlecht = _FIRMA_SCHLECHT_FEST.search(_r(r"\bcontinue (?:its|their) (?:\w+ ){0,3}investigations?\b").sub(" ", satz)), _FIRMA_SCHLECHT.search(satz)
    gut_fest, gut = _FIRMA_GUT_FEST.search(satz), _FIRMA_GUT.search(satz)
    if _FIRMA_SCHUTZ.search(satz):
        return _Fund("firma", "Trump über die Firma", 2, 0, f"Trump nimmt {name} in Schutz", satz, wo, aktien, True)
    if _BESTREITET.search(danach):  # „Everyone is stating that I will destroy Elon's companies. This is not so!“
        return _Fund("firma", "Trump über die Firma", 2, 0, f"Trump schreibt über {name}", satz, wo, aktien, True)
    if fest and not gut_fest:
        eigen = _r(r"\b(?:i will|we will|i am|i was going to|easiest way|hereby|will be forced|should|must|terminate|cancel|revoke)\b").search(satz)
        return _Fund("firma", "Kritik von Trump", 3 if eigen and symbol != "DIS" else 2, -1, f"Trump greift {name} an", satz, wo, aktien, True)
    if gut_fest and not fest:
        return _Fund("firma", "Lob von Trump", 2, 1, f"Trump über {name}: gute Nachricht", satz, wo, aktien, True)
    if schlecht and not gut:
        return _Fund("firma", "Kritik von Trump", 2, -1, f"Trump greift {name} an", satz, wo, aktien, True)
    if gut and not schlecht:
        return _Fund("firma", "Lob von Trump", 1, 1, f"Trump lobt {name}", satz, wo, aktien, True)
    if len(satz.split()) < 5:  # nur der Name, etwa unter einem Bild
        return None
    return _Fund("firma", "Trump über die Firma", 1, 0, f"Trump schreibt über {name}", satz, wo, aktien, True)


def funde(text: str, zeit: datetime | None = None) -> list[_Fund]:
    """Alles, was in einem Beitrag für die Börse zählen könnte."""
    if _NICHT_SEINS.search(text):
        return []
    teile, ergebnis = saetze(text), []
    post = " ".join(teile)
    for nr, satz in enumerate(teile):
        davor, danach = (teile[nr - 1] if nr else ""), (teile[nr + 1] if nr + 1 < len(teile) else "")
        ergebnis += [f for f in (_zoelle(satz, davor, danach, post), _handel(satz, davor, post), _technik(satz), _notenbank(satz), _krieg(satz, davor, danach, post),
                                 _sonstiges(satz, davor, zeit), _firma(satz, danach)) if f]
    if any(f.art in ("deal", "gut") or (f.art == "runter" and f.wirkung == 3) for f in ergebnis):
        ergebnis = [f for f in ergebnis if f.art != "zahlt" and not (f.art == "hoch" and f.wirkung < 3)]  # „Japan will pay Tariffs of 15%“ ist Teil des Abkommens, keine neue Drohung
    return ergebnis


# Steht in einem Beitrag mehreres, zählt das Greifbarste: erst Zölle und Abkommen, dann Drohgebärden
_RANG = {"hoch": 6, "runter": 6, "deal": 6, "chips": 5, "krieg": 5, "frieden": 5, "fed": 5, "kaufen": 5, "schlecht": 4, "gut": 4, "thema": 0}


# „US allies need to get a grip: https://nypost.com/…“ ist die Überschrift einer Zeitung, keine Ansage von ihm. Anders bei Dokumenten der Regierung
_GETEILT = re.compile(r"^\s*[^\n]{10,260}?:\s*(?:https?://)?(?:www\.)?(?!\S*(?:\.gov\b|truthsocial\.com))[\w.-]+\.[a-z]{2,}/\S*\s*$")


def lesen(text: str, zeit: datetime | None = None) -> Lesart | None:
    """Was bedeutet der Beitrag für die Börse? None = nichts."""
    alles = funde(text, zeit)
    if _GETEILT.match(text):
        alles = [replace(f, wirkung=1) for f in alles]
    if not alles:
        return None
    haupt = max(alles, key=lambda f: (f.wirkung, not f.nur_aktie, _RANG.get(f.art, 3), f.kurz.count("%")))
    gleich = [f for f in alles if f.wirkung == haupt.wirkung]
    richtung, titel = haupt.richtung, haupt.titel
    hoch, runter = next((f for f in gleich if f.art == "hoch"), None), next((f for f in gleich if f.art == "runter"), None)
    if hoch and runter:  # „China 125 %, für alle anderen 90 Tage Pause“
        haupt, richtung, titel = hoch, 0, f"Trump ändert Zölle: {hoch.kurz}, {runter.kurz}"
    elif {f.richtung for f in gleich if f.nur_aktie == haupt.nur_aktie} >= {1, -1}:
        richtung = 0
        if {"krieg", "frieden"} <= {f.art for f in gleich}:  # „Serious discussions … but if not, we will blow up their Power Plants“
            titel = f"Trump verhandelt und droht zugleich: {next(f.kurz for f in gleich if f.art == 'krieg')}"
        elif haupt.art == "firma":
            titel = f"Trump schreibt über {next(n for s, n, _ in _FIRMEN if s == haupt.aktien[0])}"
    aktien = tuple(dict.fromkeys(s for f in ([haupt] if haupt.nur_aktie else gleich) for s in f.aktien))[:6]
    return Lesart(haupt.klasse, haupt.wirkung, richtung, titel, _woertlich(text, _stelle(haupt.satz, haupt.stelle)), aktien, haupt.nur_aktie,
                  tuple(dict.fromkeys((haupt.klasse, *(f.klasse for f in alles if f.wirkung >= 2 and f.nur_aktie == haupt.nur_aktie)))))


# ---------------------------------------------------------------- Quellen
_NUMMER = re.compile(r"truthsocial\.com/[^\s\"'<>]*?/(\d{15,20})\b")


def zeit_aus_nummer(nummer: str) -> datetime | None:
    """In der Nummer eines Beitrags steckt der genaue Zeitpunkt (Millisekunden seit 1970, um 16 Stellen verschoben)."""
    sekunden = (int(nummer) >> 16) / 1000 if re.fullmatch(r"\d{15,20}", nummer or "") else 0
    return datetime.fromtimestamp(sekunden, timezone.utc) if 1.64e9 < sekunden < 2.2e9 else None  # 2022 bis 2039, sonst ist es keine solche Nummer


def _beitrag(text: str, nummer: str, zeit: datetime, link: str, ganz: bool, bild: str = "") -> Beitrag:
    if "â\x80" in text:  # zweimal verschlüsselt: aus „’“ wurde „â\x80\x99“
        text = re.sub(r"[\x80-\xff]{2,}", lambda m: m[0].encode("latin-1").decode("utf-8", "replace"), text)
    text = re.sub(r"[ \t]+", " ", text).strip()
    return Beitrag(titel=text[:300], link=f"https://truthsocial.com/@realDonaldTrump/{nummer}" if nummer.isdigit() else link, quelle=QUELLE,
                   zeit=zeit_aus_nummer(nummer) or zeit, bild=bild, text=text, nummer=nummer, ganz=ganz)


def _wann(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


_VORN = re.compile(r"^\s*[(\[]?(\d{1,2})/(\d{1,2})[)\]]?[:.]?\s+")
_HINTEN = re.compile(r"\s*[(\[]?\b(\d{1,2})/(\d{1,2})[)\]]?[\s.…🧵⬇\ufe0f]*$")


def _teil(text: str, allein: bool) -> tuple[int, int, str]:
    """„(2/4) …“ oder „… 2/4“: der wievielte Teil von wie vielen, dazu der Text ohne diesen Vermerk. Allein kann nur der erste Teil stehen („9/11“ ist keiner)."""
    for muster in (_VORN, _HINTEN):
        if (x := muster.search(text)) and 1 <= (nr := int(x[1])) <= (von := int(x[2])) and von > 1 and (nr == 1 or not allein):
            return nr, von, (text[:x.start()] + text[x.end():]).strip()
    return 0, 0, text.strip()


_KOMMAZAHL = _r(r"(?<![\d.,])((?:\b[a-z]+ )?)(\$\d{1,3}\. (?=\d{1,2}\b)|\d{1,3}\. (?=\d{1,3}\s?(?:%|percent\b|(?:[mb]|tr)illion\b)))")


def _ohne_luecken(text: str) -> str:
    """Der schnelle Spiegel setzt hinter jedes Satzzeichen ein Leerzeichen: „U. S. A. , “, „upon my request! ) “, „! ! !“, „12. 5%“."""
    text = re.sub(r"(?<=\S)[ \t]+(?=[,;:!?)\]”]|\.(?:\s|$))|(?<=[.!?])[ \t]+(?=[\"'’](?:[\s,;:.!?)]|$))", "", text)
    text = _KOMMAZAHL.sub(lambda m: m[0] if m[1].strip().lower() in _MONATE else m[0].rstrip(), text)
    return re.sub(r"\b([A-Z]\.) (?=[A-Z]\.)", r"\1", text)


def lies_bluesky(antwort: dict) -> list[Beitrag]:
    """Antwort von app.bsky.feed.getAuthorFeed. Lange Beiträge verteilt der Spiegel auf mehrere Antworten unter dem ersten Teil."""
    faeden: dict[str, list[tuple[datetime, str, str, str]]] = {}
    for eintrag in antwort.get("feed") or []:
        post = eintrag.get("post") or {}
        r = post.get("record") or {}
        if eintrag.get("reason") or not post.get("uri") or not r.get("createdAt"):
            continue  # weiterverbreitet, nicht von ihm
        e = r.get("embed") or {}
        extern = e.get("external") or (e.get("media") or {}).get("external") or {}
        links = [f.get("uri", "") for x in r.get("facets") or [] for f in x.get("features") or []] + [extern.get("uri", "")]
        text = r.get("text") or ""
        bilder = [b.get("alt", "") for b in (e.get("images") or (e.get("media") or {}).get("images") or [])]
        laengster = max([text, *(b for b in bilder if len(b) > 60), *([extern.get("description") or ""] if "truthsocial.com" in extern.get("uri", "") else [])], key=len)
        nummer = next((x[1] for t in (*links, text) if (x := _NUMMER.search(t or ""))), "")
        wurzel = ((r.get("reply") or {}).get("root") or {}).get("uri") or post["uri"]
        faeden.setdefault(wurzel, []).append((_wann(r["createdAt"]), laengster, nummer, post["uri"]))
    ergebnis = []
    for wurzel, teile in faeden.items():
        if all(uri != wurzel for *_, uri in teile):
            continue  # der Anfang ist schon aus der Antwort gerutscht: Mitten im Satz sähe er aus wie ein neuer Beitrag
        stuecke = sorted((nr, zeit, uri, von, t) for zeit, roh, _, uri in teile for nr, von, t in [_teil(roh, len(teile) == 1)])
        text = " ".join(re.sub(r"^(?:\.\.\.|…)\s*|(?:\s*(?:\.\.\.|…|🧵|⬇️))+\s*$", "", t) for *_, t in stuecke)
        text = _ohne_luecken(re.sub(r"\s*(?:https?://)?truthsocial\.com/\S+", "", text).strip())
        nummer = next((n for *_, n, _ in teile if n), "") or wurzel.rsplit("/", 1)[-1]
        letzter, gesamt = stuecke[-1][4], max(von for *_, von, _ in stuecke)
        ganz = len({nr for nr, *_ in stuecke} - {0}) >= gesamt if gesamt else not _LINK.sub("", letzter).rstrip().endswith(("…", "...")) and len(letzter) < 285
        ergebnis.append(_beitrag(text, nummer, min(zeit for zeit, *_ in teile), "", ganz))
    return [b for b in ergebnis if len(b.text) > 3]


def _klartext(roh: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>|</p>", "\n", roh))).strip()


def lies_archiv(eintraege: list[dict], ab: datetime) -> list[Beitrag]:
    """Das große Archiv, das CNN offen ins Netz stellt: alle Beiträge seit 2022 mit ganzem Text. Hier nur die seit `ab`."""
    eigene = [(x, _wann(x["created_at"])) for x in eintraege if x.get("content") and not re.match(r"RT\b", x["content"])]
    return [_beitrag(_klartext(x["content"]), str(x.get("id") or ""), zeit, x.get("url") or "", True) for x, zeit in eigene if zeit >= ab]


def lies_feed(xml: bytes) -> list[Beitrag]:
    """RSS des Archivs trumpstruth.org: ganzer Text, dafür ein paar Minuten später."""
    ergebnis = []
    for item in ET.fromstring(xml).iter("item"):
        feld = {k.tag.rsplit("}", 1)[-1]: (k.text or "").strip() for k in item}
        if re.search(r"re-?(?:truth|post|blog|tweet)|share", feld.get("postType", ""), re.IGNORECASE):
            continue  # weiterverbreitet, nicht von ihm
        roh = re.sub(r"<a\b[^>]*>\s*View (?:image|video|media|attachment)\w*\s*</a>", "", feld.get("description", ""), flags=re.IGNORECASE)
        text = _klartext(roh) or re.sub(r"^\[No Title\].*$", "", feld.get("title", ""))
        nummer = feld.get("originalId", "") or next((x[1] for t in (feld.get("originalUrl", ""), feld.get("link", "")) if (x := _NUMMER.search(t))), "")
        try:
            zeit = parsedate_to_datetime(feld.get("pubDate", "")).astimezone(timezone.utc)
        except (TypeError, ValueError):
            continue
        bild = next((k.get("url", "") for k in item if k.tag.endswith("}content") and k.get("medium") == "image"), "")
        if text and not re.match(r"RT\b|RT:|@\w+ RT", text):
            ergebnis.append(_beitrag(text, nummer, zeit, feld.get("link", ""), True, bild))
    return ergebnis


def quelle(q: dict) -> Callable[[], list[Beitrag]]:
    """Zugang für config.yaml: `trump: bluesky:<Konto>` oder `trump: archiv`.
    verzug = so viele Sekunden zu spät ist die Zeitangabe des Spiegels, wenn die Nummer des Originals fehlt."""
    art, _, konto = str(q["trump"]).partition(":")
    verzug = timedelta(seconds=float(q.get("verzug", 0)))

    def holen() -> list[Beitrag]:
        if art == "bluesky":
            r = requests.get(BLUESKY, params={"actor": konto, "limit": "40", "filter": "posts_and_author_threads"},
                             headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=8)
            r.raise_for_status()
            return einordnen_alle([b if zeit_aus_nummer(b.nummer) else replace(b, zeit=b.zeit - verzug) for b in lies_bluesky(r.json())])
        r = requests.get(q.get("url") or "https://trumpstruth.org/feed", headers={"User-Agent": USER_AGENT}, timeout=10)
        r.raise_for_status()
        return einordnen_alle(lies_feed(r.content))
    return holen


def zitat(satz: str) -> str:
    """Zum Einsetzen in „…“: Seine eigenen Anführungszeichen werden zu halben, sonst endete das Zitat schon dort."""
    return satz.replace("“", "‚").replace("”", "‘").replace("„", "‚")


def einordnen_alle(beitraege: list[Beitrag]) -> list[Beitrag]:
    """Den Satz heraussuchen, auf den es ankommt: Er steht als Zitat in der Meldung."""
    return [replace(b, titel=l.satz, lesart=l) if (l := lesen(b.text, b.zeit)) else b for b in beitraege]
