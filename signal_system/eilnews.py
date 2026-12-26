"""Eilmeldungen: nur, was gerade passiert, zu deinen Aktien passt und Kurse bewegen kann.

Drei Schritte:
  1. NewsTicker   fragt schnelle Quellen im eigenen Takt ab (20 Sekunden bis 5 Minuten), im Hintergrund
  2. einordnen    wirft Werbung, Meinung und Rückblicke weg und erkennt, worum es geht (Zahlen, Prognose,
                  Hochstufung, Verbot, Auftrag …) und ob das für den Kurs eher gut oder schlecht ist
  3. NewsGedaechtnis   verhindert, dass dieselbe Geschichte von fünf Quellen fünfmal kommt

Ob eine Meldung wirklich zählt, entscheidet am Ende der Kurs (siehe live_engine: Kursreaktion).
"""
from __future__ import annotations

import html
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from itertools import zip_longest
from typing import Callable, Collection
from urllib.parse import quote_plus

import requests

from . import amtlich, chefs, firmenzahlen, konjunktur, marktnews, trump
from .config import FOKUS_VORGABE, schwerpunkt
from .data import USER_AGENT
from .news import Meldung, _passt, ist_feed, parse_rss, suchbegriff
from .sentiment import KRITISCH, bewerte_titel

# ---------------------------------------------------------------- 1. Aussortieren
_MUELL = re.compile("|".join((
    # Meinung, Ratgeber, Kaufempfehlungs-Artikel
    r"\bshould (you|i|investors)\b", r"\bis (it|now|this).{0,30}\b(buy|time to)\b", r"\bbuy(ing)?,? (sell|hold) or\b",
    r"\bbetter (buy|stock|artificial)\b", r"\b(top|best|cheap|bargain|magnificent|growth|dividend|ai) stocks?\b.{0,30}\b(to|for|now|buy|that)\b",
    r"\b\d+ .{0,40}\b(stocks?|aktien|reasons?|things|charts|gründe)\b", r"\bstocks? to (buy|watch|own|avoid)\b",
    r"\bhere'?s (why|what|how)\b", r"\bwhat (to know|you need|investors|it means|history)\b", r"\bhow (to|i|much|many)\b",
    r"\b(will|could|can|would) .{0,60}\bby (20[2-9]\d|the end)\b", r"\b(price )?predictions?\b", r"\bin (5|10|five|ten|20) years\b",
    r"\bif you('d| had)? (invested|bought|put)\b", r"(?<!: )\bi (put|bought|sold|own|have|am|'m|want)\b", r"\bmy (nephew|son|wife|husband|portfolio|401)",
    r"\b(motley fool|zacks)\b", r"\b(millionaire|retire(ment)? (rich|early)|billionaire)\b",
    r"\b(undervalued|overvalued|valuation|fair value|bull case|bear case|bullish or bearish)\b", r"\bopinion\b", r"^analysis:",
    r"^(?:i|my)(?:['’](?:m|ve|d|ll))?\s", r"\bbest\b.{0,40}\bto (?:buy|get|give|gift|watch|stream|play)\b", r"\bwe (?:tested|tried|reviewed|ranked)\b",
    r"\b(?:vs|versus)\b(?!\.?\s*(?:[a-z]+ ){0,2}(?:(?:est|exp|cons|fcst)\w*\.? |of )*(?:nt|hk|us)?[-+−$€£]*\d)", r"\bstock market today\b", r"\b(news|markets?|morning|evening|week(ly)?|daily) (recap|wrap|brief(ing)?|preview|bid|ahead)\b",
    r"\b(technical analysis|economic calendar|main events|key levels|futures analysis)\b",
    r"\bwinners and losers\b", r"\bmost active\b", r"\b(podcast|video|webinar|quiz|gift guide|deals? of the day|black friday)\b",
    r"\bfive charts\b", r"\bin charts\b", r"[”\"“]\s*[—–-]+\s*reacting to\b", r"\breacting to\b.*\|", r"\|.*\bis fearless\b", r"\?\s*$", r"\bbuy or goodbye\b", r"\bnext nvidia\b", r"\bmade .{0,20}\brich\b",
    r"^form \d", r"\bform 4\b", r"\b\d+ ?% off\b", r"\brelease notes\b", r"\bexercises options\b",
    r"\bfrom \$[\d,.]+ to\b", r"\$[\d,.]+ (investment|invested)\b", r"\bunderperforms? market\b", r"\boutperforms? (competitors|market)\b",
    r"\b(insider|institutional) (buying|selling|holdings)\b", r"\b(shares|stake) (sold|bought|acquired|purchased) by\b", r"\bposition in\b",
    # Deutsch: Ratgeber, Rechenbeispiele, Automaten-Texte
    r"\bso viel (gewinn|verlust|wäre|hätte)", r"\bhätte (ein|eine|man|anleger)", r"\binvestment in\b.{0,40}\b(abgeworfen|eingebracht|gebracht)",
    r"\blohnt sich\b", r"\b(jetzt )?(kaufen|verkaufen) oder\b", r"\bkaufen,? halten\b", r"\bdiese aktien?\b", r"\baktien-tipp\b",
    r"\bwas anleger (jetzt |nun )?wissen\b", r"\banleger sollten\b", r"\b(kommentar|meinung|ratgeber|gastbeitrag)\b", r"\bdas steckt dahinter\b",
    r"\bausblick:", r"\brückblick\b", r"\bso (bewegt|entwickelt|reagiert) sich\b", r"\b(im|am) (vormittags|nachmittags|montags|dienstags|mittwochs|donnerstags|freitags)?handel\b",
    r"\bwährend .{0,40}-aktie\b", r"\b(nasdaq|dow jones|s&p|dax)[\w &.-]*(-titel|-wert|-papier)\b", r"\baktie (aktuell|im fokus)\b",
    # Filme, Serien, Freizeitparks (Netflix, Disney)
    r"\b(thriller|sitcom|rom-?com|biopic|docuseries|k-drama|anime|episodes?|season (\d+|finale|premiere)|staffel|binge\w*|trailer|box office)\b",
    r"\b(netflix|disney|disney\+)[- ](serien?|film|show|series|movie|original)\b", r"\b(disneyland|disney world|new (on|to) (netflix|disney\+))\b",
    # Erklär- und Hintergrundstücke: Das Ereignis selbst kam schon vorher („Explainer-How a new US bill aims to …“)
    r"^(?:explainer|factbox|analysis|timeline|breakingviews|column|commentary|instant view|newsmaker|insight|focus|q&a|analyse|hintergrund|"
    r"chronologie|faktencheck|letters?|editorial|op-ed|viewpoint|leserbrief)\s*[-–—:|]", r"^(?:why|how|what|when|who|where|which|was|warum|wieso|weshalb|wie|wann|welche\w*)\b",
    r"\(rating (?:up|down)grade\)",
    # Tägliche Listen und Automaten-Texte
    r"\bhere are (?:the |these |\d+ )*(?:\w+ )?(?:top|biggest|key)\b", r"\btop \d+ (?:up|down)grades\b", r"\b(?:up|down)grades?\s?(?:/|&|and|und)\s?(?:up|down)grades?\b", r"\btop (?:wall street|analyst|\d+)\b.{0,30}\b(?:forecast\w*|calls|picks|analysts)\b",
    r"\b(?:yieldmax|direxion|graniteshares|t-rex|leverage shares|defiance|roundhill|rex shares)\b", r"\betfs?\b.{0,40}\b(?:declares?|dividend|distribution)\b",
    r"\bmost accurate analysts\b", r"\bcompared to competitors\b", r"\b(?:under|out)performs? (?:mon|tues|wednes|thurs|fri)day\b",
    # „Granola bars sold at Amazon recalled“: Da ruft ein Hersteller etwas zurück, nicht Amazon
    r"\bsold (?:at|on|by|through|via|in)\b.{0,50}\brecall|\brecall\w*\b.{0,80}\bsold (?:at|on|by|through|via|in)\b",
    # Kursseiten und Sonderangebote
    r"\bstock (?:forecasts?|quote)$", r"\b(?:all-time low|lowest) price\b", r"\blimited-time (?:deal|offer)\b",
    r"\b(?:price (?:cut|drop|slash)|discount(?:ed|s)?|on sale|cheaper)\b.{0,30}\b(?:on|at) amazon\b",
    r"\bprice (?:cut|drop)s?\b.{0,20}\$\d{1,3}(?:\.\d\d)?(?![\d,.])", r"\bprice(?:s|d)? (?:starts?|starting|in (?:india|nepal|pakistan|bangladesh|nigeria|kenya))\b",
    # Jahresrückblicke, „1.000 $ in Disney wären heute …“, Texte von Hobby-Autoren, Verbrechen ohne Bezug zur Firma
    r"\b(?:year|20\d\d) in review\b", r"\b(?:wild|eventful) 20\d\d\b", r"\bjahresrückblick\b", r"^\$[\d,.]+ in \w+", r"^in (?:a|the) (?:year|world|week|month) of\b",
    r"\bthe author\b", r"\binvestors (?:may|might|should|could|need to|have to)\b.{0,20}\b(?:chase|buy|sell|avoid|consider|wait|be patient|look|think|brace)\b", r"\bseeking alpha (?:analyst|author|contributor)\b", r"\b(?:bet on|buy|consider) these\b", r":\s*(?:how|what|warum|wieso|weshalb|darum|deshalb)\b", r"^(?:darum|deshalb|das ist der grund)\b", r":\s*why (?:the|its|this|shares|stocks?|investors|wall street|analysts|it|you)\b",
    r"^(?!.*\b(?:ceo|chief|founder|chef)\b).*\b(?:murder\w*|homicide|manslaughter|kidnapp\w*|stabbed|stabbing)\b",
)), re.IGNORECASE)
# Anwalts-Werbung: Kanzleien suchen nach jedem Kursrutsch Kläger, am liebsten über Pressedienste. Ermittelt eine Behörde, ist es dagegen eine Nachricht
_ANWALT = re.compile(r"\b(?:class action|law (?:firm|group|offices)|(?:shareholder|investor|investigation|securities|deadline|lawsuit|stock|loss) (?:alert|deadline|notice|reminder)|shareholder rights|lead plaintiff|"
                     r"securities (?:(?:fraud|law) )?(?:violations?|lawsuits?|investigation|litigation|claims?)|pomerantz|rosen|levi & korsinsky|bragar|glancy|faruqi|hagens berman|kirby mcinerney|"
                     r"portnoy|robbins geller|robbins llp|bernstein liebhard|bronstein|kessler topaz|berger montague|schall|howard g\.? smith|kahn swick|frank r\.? cruz|holzer|scott\+scott|block & leviton|"
                     r"reminds (?:investors|shareholders)|sued for securities|on behalf of (?:investors|shareholders)|(?:investors|shareholders) (?:who|with) (?:lost|suffered|purchased|bought|substantial|large|significant|losses)|"
                     r"opportunity to (?:lead|join)|secure counsel|encourages? (?:investors|shareholders))\b", re.IGNORECASE)
_ERMITTLER = re.compile(r"\b(?:sec|doj|ftc|fbi|justice department|u\.?s\.? attorney\w*|(?:federal )?prosecutors?|regulators?|grand jury|judge|court|jury|staatsanwalt\w*|bafin)\b", re.IGNORECASE)
_PRESSEDIENST = re.compile(r"wire\b|newsfile|presseportal|ots\b", re.IGNORECASE)
# „Warren Buffett loves this stock“ ist Unterhaltung, „Michael Burry bets against Palantir“ bewegt den Kurs
_PROMI = re.compile(r"\b(?:warren buffett|cathie wood|jim cramer|cramer|michael burry)\b", re.IGNORECASE)
_PROMI_HANDELT = re.compile(r"\b(?:discloses?|reveals?|takes?|opens?|builds?|dumps?|exits?)\b.{0,40}\b(?:stake|position|short)\b|\bbets? against\b", re.IGNORECASE)
_ANBIETER_WEG = re.compile(r"motley fool|zacks|simply wall|24/7 wall|insider monkey|gurufocus|trefis|tikr|stocktwits|tipranks|investorplace|"
                           r"marketbeat|defense world|yahoo finance video|benzinga private|stockstory|barchart|kiplinger|gobankingrates|"
                           r"moneywise|fool\.com|pluang|biggo|the ?street|aktiencheck|wallstreet-?online|der aktionär|finanzen\.net|finanznachrichten|"
                           r"boerse-express|sharedeals|börse online|ad hoc news|stock-world|investing cube|tradingview|"
                           r"collider|screen ?rant|\bcbr\b|movieweb|cinemablend|what'?s on netflix|gamesradar", re.IGNORECASE)
_ANBIETER_GUT = re.compile(r"reuters|bloomberg|cnbc|wall street journal|wsj|barron|marketwatch|mt newswires|associated press|\bap\b|"
                           r"financial times|seekingalpha|seeking alpha|business wire|globenewswire|pr newswire|benzinga|investing\.com|"
                           r"financialjuice|marketfeed|investinglive|yahoo finance|handelsblatt|dpa|tagesschau|the information|axios|new york times|"
                           r"notenbank|federal reserve|nikkei|^fortune|politico|\b(?:abc|nbc|cbs|sky|fox) (?:news|business)\b|\b(?:cnn|bbc|npr|afp|scmp|n-?tv|faz)\b|washington post|"
                           r"south china morning post|xinhua|punchbowl|the hill\b|semafor|the guardian|spiegel|techcrunch|truth social", re.IGNORECASE)
# „JPMorgan hebt Kursziel für Tesla“ ist keine Nachricht über JPMorgan
_BANK_ALS_ANALYST = re.compile(
    r"\b(?:jp ?morgan|j\.p\. morgan)\b.{0,25}\b(?:upgrad\w+|downgrad\w+|raises?|cuts?|lowers?|lifts?|hikes?|trims?|initiat\w+|starts?|reiterat\w+|"
    r"maintains?|keeps?|sees?|says?|expects?|estimates?|projects?|predicts?|analysts?|strategists?|hebt|senkt|belässt|bekräftigt|behält|empfiehlt|sieht|stuft|rät|erhöht|startet|bestätigt)\b|"
    r"\b(?:says?|according to|at|by|laut|von) (?:jp ?morgan|j\.p\. morgan)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Klasse:
    name: str       # so steht es in der Meldung
    wirkung: int    # 3 = bewegt den Kurs fast sicher, 2 = oft, 1 = nur, wenn der Kurs auch reagiert
    richtung: int   # +1 eher gut, −1 eher schlecht, 0 offen
    muster: re.Pattern | chefs.Muster


def _k(name: str, wirkung: int, richtung: int, muster: str) -> Klasse:
    return Klasse(name, wirkung, richtung, re.compile(muster, re.IGNORECASE))


_HOCH = r"(?:rais(?:es?|ed|ing)|lift(?:s|ed)?|boost(?:s|ed)?|hik(?:es?|ed)|up(?:s|ped)|increas(?:es?|ed)|hebt|erhöht|angehoben)"
_RUNTER = r"(?:cut(?:s|ting)?|lower(?:s|ed)?|slash(?:es|ed)?|trim(?:s|med)?|reduc(?:es?|ed)|withdraws?|suspends?|senkt|kappt|gesenkt|streicht)"
_PROGNOSE = r"(?:guidance|outlook|forecast|full[- ]year|fy\d* view|prognose|ausblick|jahresziele?)"
_ABSATZ = r"(?:sales|revenues?|deliveries|registrations|shipments|orders|demand)"
_ZIEL = r"(?:price target|target price|\bpt\b|kursziel)"
_ERWARTET = r"(?:estimates?|expectations?|consensus|views?|forecasts?|erwartungen|schätzungen|prognosen|analysts)"
# Regeln: „beschließt Exportkontrollen“ ist schlecht, „lockert Exportkontrollen“ und „genehmigt Exporte“ sind gut
_REGEL = r"(?:bills?|acts?|laws?|legislation|crackdown|curbs?|controls?|restrict\w*|ban|limits?|rules?|requir\w*)"
_NAMENWORTE = r"(?:(?!(?:amid|as|after|over|due|because|on|under|to|with|in|for|ahead|and|but|of|at|by|from|lower|higher)\b)[\w'’.&-]+\s+){0,5}"
_CHIPGESETZ = r"(?:(?:match|gain ai|chip security|ai overwatch) act|export controls?(?: moderni[sz]ation)? (?:act|bill|law|package|legislation))"  # die US-Gesetze gegen Chip-Verkäufe nach China
_GEGENMASSNAHME = r"(?:retaliat\w*|counter-?measures?|hits? back|gegenma(?:ß|ss)nahmen?|vergeltung\w*)"
_UEBERSTIMMT = r"\boverr(?:id|od)\w*\b.{0,60}\bveto|\bveto override\b|\bveto\b.{0,40}\büberstimm\w*|\büberstimm\w*\b.{0,40}\bveto\b"
_CHEF = r"(?:ceo|cfo|chief executive|chief financial officer|finanzchef\w*|konzernchef\w*|vorstandschef\w*)"
_ERLAUBT = r"(?:(?:allow|permit|clear|green-?light|restart)(?:s|ted|ed|ing|ting)?|(?:approv|resum|authori[sz])(?:es?|ed|ing))"
# „Nvidia can sell H200 chips to China“, „gets green light to sell …“: Das ist auch ohne „allow“ eine Erlaubnis
_UM_CHIPS = r"(?=.*\b(?:chips?|gpus?|h20|h200|b30a?|blackwell|nvidia|amd|semiconductors?|accelerators?|processors?)\b)"  # „Amazon lets sellers ship from China“ gehört nicht hierher
_REGIERUNG = r"(?=.*\b(?:trump|us|u\.s\.?|usa|white house|washington|commerce|lutnick|bessent|government|officials?)\b)"
_VERKAUFEN = r"(?:sell|ship|export|supply|deliver)"
_NACH_CHINA = r".{0,60}\b(?:china|chinese)\b"
_DARF = (rf"^{_UM_CHIPS}.*(?:\b(?:nvidia|amd|broadcom|intel|micron|chip ?makers?|companies|firms|it|they)\s+(?:can|may|(?:is|are) free to|will be able to)\s+(?:(?:now|again|soon|once again)\s+)?(?:{_VERKAUFEN}|resume|restart)\b"
         rf"(?!\s+(?:\$|\d|(?:(?:its|an?|the)\s+)?(?:stake|shares?|stock|bonds?|debt|unit|business|fewer|less|more|no|off|up to|about|only)\b)){_NACH_CHINA}|"
         rf"\blet(?:s|ting)?\s+(?:[\w.&-]+\s+){{1,3}}{_VERKAUFEN}\b{_NACH_CHINA}|"
         rf"\b(?:gives?|gave|gets?|got|wins?|won|receives?|received|grants?|granted|secures?|secured|obtains?)\b.{{0,40}}\b(?:green[- ]?light|go-?ahead|nod|permission|clearance|okay|blessing)\b.{{0,50}}\b(?:{_VERKAUFEN}|sales|shipments?|exports?)\b{_NACH_CHINA})")
# „Nvidia can't sell chips to China, so it courts Saudi Arabia“ ist Hintergrund. Neu ist es, wenn die Regierung es sagt oder die Firma aufhört
_DARF_NICHT = (rf"^{_UM_CHIPS}{_REGIERUNG}.*(?<!still )\b(?:can['’]?t|cannot|can not|unable to)\s+{_VERKAUFEN}\b{_NACH_CHINA}|"
               rf"^{_UM_CHIPS}.*(?:\b(?:may not|won['’]?t|will not|not (?:be )?(?:allowed|able|permitted) to|no longer(?: (?:allowed|able|permitted) to)?|forbidden (?:from|to)|barred from)\s+{_VERKAUFEN}\w*\b{_NACH_CHINA}|"
               rf"\b(?:won['’]?t|will not|would not|wouldn['’]?t|refus\w+ to|not (?:going )?to|never|does(?:n['’]?t| not))\s+(?:let|allow|permit|approve|authori[sz]e)\b.{{0,60}}\b(?:{_VERKAUFEN}\w*|sales|imports?|buy|purchases?|get|have|access)\b|"
               r"\bno\s+(?:[\w-]+\s+){0,3}(?:sales|shipments|exports)\s+to\s+china\b)")
_NICHT_ERLAUBT = re.compile(_DARF_NICHT, re.IGNORECASE)
_ABFINDUNG = (r"(?:\b(?:voluntary|employee|staff|worker|retirement) (?:buyout|exit|separation)s?\b|\bbuyouts?\b.{0,60}\b(?:employees|staff|workers|memo|packages?)\b|"
              r"\b(?:employees|staff|workers)\b.{0,60}\bbuyouts?\b)")
# „Nvidia to buy Hugging Face“ ist eine Übernahme – „helps shoppers to buy things“, „plan to buy 20 million books“ und „to buy $10 billion of AMD chips“ nicht
_FIRMENWORT = r"(?:maker|designer|startup|start-up|firm|company|unit|business|developer|producer|operator|provider|group|plant)"
_KAUFT = (r"".join(rf"(?<!\b{w} )" for w in ("shoppers", "users", "customers", "consumers", "people", "investors", "you", "reason", "reasons", "time", "place", "places", "ways", "way", "how", "able", "easier", "not", "stocks", "want", "wants")) +
          r"\bto buy\b(?!\s+(?:at|back|from|via|and|or|on|in|things?|stuff|gifts?|products?|goods|groceries|tickets?|the dip|now)\b)"
          rf"(?!(?:(?!\bstake\b).){{0,60}}\b(?:books?|vans?|trucks?|vehicles|cars|planes|(?:chips?|gpus?|processors?|accelerators?|power|electricity|energy|capacity)(?!\s?-?{_FIRMENWORT}))\b)")
_NICHT_REGEL = rf"(?:(?!\b(?:{_REGEL}|bans|tight\w*|strict\w*|block\w*|halt\w*|stop\w*|prevent\w*)\b).)"
_SIEHT = r"\b(?:sees?|forecasts?|expects?|projects?|guid(?:es|ed)|predicts?|signals?|flags?)\b"
_ANALYSTEN = rf"(?:{_ERWARTET}|wall street|street|targets?)"
_BEI = r"on (?:[\w-]+ ){0,2}(?:revenues?|sales|profits?|earnings|eps|results|both lines|(?:top|bottom)(?:[- ]and[- ](?:top|bottom))?(?:[- ]lines?)?)"  # „misses on revenue“
KLASSEN = (
    _k("Ausblick besser als erwartet", 3, 1, rf"{_SIEHT}(?:(?!\b(?:miss|below|cut)\w*\b)[^,;]){{0,60}}\b(?:above|ahead of|higher than|topping|beating|exceeding|better than)\b.{{0,25}}\b{_ANALYSTEN}\b|"
                                             rf"\b(?:strong|upbeat|bullish|robust|rosy|better[- ]than[- ]expected|blowout) (?:\w+ ){{0,2}}{_PROGNOSE}|{_PROGNOSE}\b.{{0,25}}\b(?:tops?|beats?|exceeds?|above)\b"),
    _k("Ausblick schlechter als erwartet", 3, -1, rf"{_SIEHT}(?:(?!\b(?:beat|above|rais)\w*\b)[^,;]){{0,60}}\b(?:below|short of|lower than|missing|under|worse than)\b.{{0,25}}\b{_ANALYSTEN}\b|"
                                                  rf"\b(?:weak(?:er)?|soft(?:er)?|downbeat|gloomy|disappointing|lacklust(?:er|re)|tepid|cautious|worse[- ]than[- ]expected) (?:\w+ ){{0,2}}{_PROGNOSE}|"
                                                  rf"{_PROGNOSE}\b.{{0,25}}\b(?:miss(?:es|ed)?|falls? short|disappoints?|below)\b"),
    _k("Gewinnwarnung", 3, -1, rf"profit warning|gewinnwarnung|{_RUNTER}\b.{{0,40}}{_PROGNOSE}|{_PROGNOSE}.{{0,25}}\b(?:cut|lowered|below|disappoint\w*|unter|gesenkt|gekappt)\b|"
                              rf"\bweak(?:er)? {_PROGNOSE}"),
    _k("Prognose erhöht", 3, 1, rf"{_HOCH}\b.{{0,40}}{_PROGNOSE}|{_PROGNOSE}.{{0,25}}\b(?:raised|above|tops?|beats?|über|erhöht|angehoben)\b|\bstrong {_PROGNOSE}"),
    _k("Kursziel erhöht", 1, 1, rf"{_HOCH}\b.{{0,60}}{_ZIEL}|{_ZIEL}\b.{{0,25}}\b(?:raised|hiked|lifted|upped|erhöht|angehoben|hoch)"),
    _k("Kursziel gesenkt", 1, -1, rf"{_RUNTER}\b.{{0,60}}{_ZIEL}|{_ZIEL}\b.{{0,25}}\b(?:cut|lowered|trimmed|gesenkt|runter)"),
    _k("Hochgestuft", 2, 1, r"\bupgrad(?:e[sd]?|ing)\b|hochgestuft|hochstufung|aufgestuft|\binitiat\w+\b.{0,50}\b(?:buy|overweight|outperform)\b"),
    _k("Herabgestuft", 2, -1, r"\bdowngrad(?:e[sd]?|ing)\b|(?:her)?abgestuft|abstufung|\binitiat\w+\b.{0,50}\b(?:sell|underweight|underperform)\b"),
    _k("Zahlen schlechter als erwartet", 3, -1, rf"\bmiss(?:es|ed)?\b.{{0,50}}{_ERWARTET}|\bmiss(?:es|ed)? {_BEI}\b|(?:earnings|results|revenue|sales|profit|eps|q[1-4]).{{0,30}}\b(?:miss(?:es|ed)?|fell short|disappoint\w*)\b|"
                                               rf"\bfalls? short of\b|\bworse[- ]than[- ]expected\b|verfehl\w+.{{0,40}}{_ERWARTET}|unter (?:den )?erwartungen|schlechter als erwartet|"
                                               rf"{_ERWARTET}\b.{{0,15}}\bverfehl\w+|\b(?:zahlen|umsatz|gewinn|auslieferungen|absatz)\b.{{0,20}}\benttäusch\w+"),
    _k("Zahlen besser als erwartet", 3, 1, rf"\b(?:beats?|tops|topped|delivers) {_BEI}\b|\b(?:(?:beat|exceed|surpass|crush|smash)(?:s|es|ed|ing)?|tops|topped|topping|"  # „Top Analyst Forecasts“ ist nur eine Liste
                                           rf"(?:earnings|results|revenues?|sales|profits?|eps|deliveries|bookings|orders|numbers|figures)(?: \w+ly)? top)\b.{{0,50}}{_ERWARTET}|(?:earnings|results|revenue|sales|profit|eps|q[1-4]).{{0,30}}\bbeats?\b|"
                                           rf"\bbetter[- ]than[- ]expected\b|übertr\w+.{{0,40}}{_ERWARTET}|über (?:den )?erwartungen|besser als erwartet|(?<!after )(?<!after a )(?<!after its )(?<!despite )(?<!despite a )\brecord (?:revenue|profit|quarter|sales)\b|rekordgewinn|rekordumsatz|{_ERWARTET}\b.{{0,15}}\bübertr\w+"),
    _k("Exportregeln und Verbote", 3, -1, r"\bexport\w*.{0,25}\b(?:controls?|curbs?|restrict\w+|ban(?:s|ned)?|licen[cs]\w+|rules?|limits?|bills?|crackdown)\b(?! compliance)|\bexport (?:law|act|legislation|package)\b|\bchip (?:curbs?|controls?|restrictions?|ban)\b|\b(?:ban(?:s|ned)?|bar(?:s|red)|block(?:s|ed)?)\b.{0,40}\b(?:chips?|sales?|exports?|imports?|app|iphones?|purchases?|deal)\b|"
                                          rf"\bblacklist\w*|\bsanction\w*|(?:export|ausfuhr)(?:verbot|kontroll|beschränk|regel|auflage|gesetz)\w*|\bverbiet(?:et|en)\b|{_DARF_NICHT}|"
                                          r"^(?=.*\b(?:trump\w*|us|usa|u\.s\.|(?:us-)?kongress|(?:us-)?senat|washington|weißes haus)\b)(?!.*\b(?:eu|europ\w*|brüssel)\b).*\bchip-?gesetz\w*|"
                                          r"\b(?:sign|pass|approv|clear|adopt|enact|advanc)\w*\b.{0,50}(?:\bchips? (?:[\w-]+ ){0,2}(?:bills?|legislation|laws?|crackdown)|\bexport (?:law|act|legislation)|"
                                          rf"\b{_CHIPGESETZ})\b|"
                                          r"\b(?:halt|stop|suspend|prohibit|restrict)\w*\b.{0,40}\b(?:exports?|shipments?|sales)\b.{0,30}\bchina\b|"
                                          r"\b(?:restrict|limit|curb|tighten|ban|block|halt|prohibit)\w*\s+(?:\w+\s+){0,2}(?:chips?|gpus?|semiconductors?)\s+(?:exports?|sales|shipments?)\b|"
                                          r"\brequir\w+\b.{0,30}(?<!driver )(?<!driver['’]s )\blicen[cs]\w+\b(?! plates?)|(?<!driver )(?<!driver['’]s )\blicen[cs]\w+ (?:requirements?|rules?)\b|"
                                          r"\bkeep\w*\b.{0,40}\b(?:chips?|gpus?)\b.{0,20}\bout of\b.{0,20}\b(?:china|chinese)\b|"
                                          r"\b(?:halt|stop|suspend|revok|rescind|cancel|freez|paus|den(?:y|ie[sd])|reject|pull)\w*\b.{0,40}\blicen[cs]es?\b|"
                                          rf"{_UEBERSTIMMT}|"
                                          rf"\b(?:trump|white house|president|weißes haus)\b.{{0,80}}\b(?:chips? (?:[\w-]+ ){{0,2}}(?:bills?|legislation|laws?|package)|{_CHIPGESETZ})\b|"
                                          rf"\b(?:china\w*|beijing|peking)\b.{{0,70}}\b{_GEGENMASSNAHME}|\b{_GEGENMASSNAHME}\b.{{0,60}}\b(?:china|beijing|peking)\b|"
                                          r"\b(?:new|tight\w+|strict\w+|weigh\w*|mull\w*|consider\w*|plan\w*|propos\w+)\b.{0,40}\b(?:curbs?|restrictions?|limits?|controls?|ban)\b.{0,40}\b(?:chips?|sales|exports?|china|ai)\b|"
                                          r"\bchina\w*\b.{0,40}\b(?:bans?|blocks?|halts?|bars?|discourag\w+|(?:urges?|tells?|orders?|asks?|warns?)\b.{0,40}\b(?:avoid|stop|halt|not to|against|cancel|limit|suspend|refrain|away from)\w*)\b.{0,50}"
                                          r"\b(?:chips?|purchas\w+|buying|h20|h200|gpus?|iphones?)\b|"
                                          # „China bans government officials from using iPhones“, „China bans Tesla cars from government compounds“
                                          r"\b(?:china|chinese|beijing|us|u\.s\.|eu|pentagon|white house|trump)\s(?:[\w-]+\s){0,3}?(?:ban(?:s|ned)?|bar(?:s|red))\b.{0,50}\b(?:iphones?|apple phones?|teslas?)\b|"
                                          r"\b(?:china|chinese|beijing|us|u\.s\.|eu|pentagon|white house|trump)\s(?:[\w-]+\s){0,3}?(?:broaden|expand|widen)\w*\s(?:iphone|apple|tesla) ban\b"),
    _k("Exportregeln gelockert", 3, 1, rf"\b(?:eas(?:es?|ed|ing)|lift(?:s|ed|ing)?|relax\w*|loosen\w*|roll\w* back)\b.{{0,50}}\b(?:export|curbs?|restrictions?|ban|shipments?)\b|"
                                         rf"^(?=.*\b(?:exports?|chips?|china|imports?|{_CHIPGESETZ})\b).*\b(?:drop|scrap|remov|revers|paus|suspend|delay|postpon|waiv|end|kill|veto)\w{{0,4}}\s+{_NAMENWORTE}{_REGEL}\b|"
                                         rf"\b(?:threat|promis|vow|plan)\w*\b.{{0,15}}\bveto\b|"
                                         rf"^(?=.*\b(?:exports?|chips?|{_CHIPGESETZ})\b).*\b(?:delay|postpon|declin|refus|hold)\w*\b.{{0,12}}\bsign(?:ing)?\b.{{0,60}}\b{_REGEL}\b|"
                                         rf"^(?=.*\b(?:exports?|chips?|china)\b).*\b{_ERLAUBT}\b{_NICHT_REGEL}{{0,60}}\b(?:exports?|sales|sell\w*|ship(?:s|ping|ments?)?|purchases?|licen[cs]es?)\b(?!\W+(?:\w+\W+)?{_REGEL}\b)|"
                                         rf"^(?!.*(?:streng|verschärf|schärfer)).*\b(?:locker[nt]\w*|erlaub\w+|genehmig\w+)\b.{{0,60}}(?:export|ausfuhr|chips?\b)|"
                                         r"\bchina\b.{0,20}\b(?:sales|shipments|exports)\b.{0,20}\b(?:resum\w+|restart\w*)\b|"
                                         rf"{_DARF}|"
                                         r"\b(?:china|beijing)\b.{0,40}\b(?:approv\w+|clear(?:s|ed)|allow\w*|permit\w*|lets|green[- ]?light\w*|(?:gives?|gave) .{0,15}\b(?:go-ahead|nod)|(?:can|may) (?:now )?(?:buy|order|import|prepare))\b"
                                         rf"{_NICHT_REGEL}{{0,60}}\b(?:imports?|importing|purchases?|buy(?:ing)?|orders?|sales?)\b.{{0,50}}\b(?:chips?|h20|h200|gpus?|semiconductors?)\b|"
                                         rf"^(?=.*\bchina\b).*\b(?:export|ausfuhr|verkauf|lieferung)\w*\b.{{0,60}}\b(?:erlaubt|genehmigt|freigegeben|gelockert)\b"),
    _k("Kartell, Klage oder Ermittlung", 2, -1, r"\bantitrust\b|\b(?:doj|ftc|sec|eu|european commission|justice department|federal reserve(?: board)?|occ|fdic|cfpb|cftc|finra)\b.{0,40}\b(?:sues?|sued|probes?|investigat\w+|examin(?:e|es|ed|ing)|cease[- ]and[- ]desist|charges?|fines?|fined|case|complaint|penalt\w+|scrutin\w+)\b|\bunder .{0,20}(?:safety review|investigation)\b|"
                                               r"\b(?:sues|sued (?:by|over)|lawsuit|investigat(?:es?|ed|ions?)|probe[sd]?(?! suspect)|(?:tax|vat) (?:crackdown|claims?|demand|evasion|dispute)|subpoena\w*|indict\w*|fined|raided)\b|kartell\w*|wettbewerbs(?:behörde|hüter)\w*|\bermittel\w+|\bermittlung\w*|\bklagt\b|\bverklagt\b|\bklage\b|razzia|\bbußgeld\b|milliardenstrafe|"
                                               r"\bfac(?:es|ed|ing)\b.{0,30}\b(?:review|scrutiny|probe|fine|charges|lawsuits?)\b|\b(?:senators?|lawmakers?|regulators?)\b.{0,50}\b(?:review|scrutini[sz]e|block)\b.{0,50}\b(?:deal|acquisition|purchase|merger)\b|"
                                               r"\b(?:eu|european commission|ftc|doj|cma|regulators?|watchdogs?)\b.{0,20}\b(?:reviews?|reviewing|scrutini[sz]\w+|vets|vetting|looks? into)\b.{0,50}\b(?:deal|acquisition|takeover|purchase|merger|investment|stake)\b"),
    _k("Vorwürfe gegen die Firma", 2, -1, r"\bcompliance (?:shortcuts?|workarounds?|failures?|violations?|lapses?|gaps?)\b|\bwhistle-?blowers?\b"),
    _k("Druck der Aktionäre", 1, 0, r"\b(?:shareholders?|activist\w*|investors?)\b.{0,30}\b(?:push\w*|demand\w*|calls? for|press\w*|urg\w+|seek\w*)\b.{0,40}\b(?:board\w*|chair\w*|ceo|governance|leadership)\b|\bproxy (?:fight|battle|war|contest)\b"),
    _k("Klage oder Ermittlung vom Tisch", 2, 1, rf"\b(?:dismiss(?:es|ed)|toss(?:es|ed)|throws? out|drops?|dropped|ends?|clos(?:es|ed)|settl(?:es|ed))\s+{_NAMENWORTE}(?:lawsuit|suit|case|probe|investigation)\b|"
                                                r"\b(?:lawsuit|suit|case|probe|investigation)\b.{0,25}\b(?:dismissed|dropped|tossed|closed|settled|thrown out)\b|"
                                                r"\bzieh\w*\b.{0,40}\bklage\b.{0,60}\bzurück\b|\bklage\b.{0,60}\bzurück(?:gezogen|genommen)\b|"
                                                r"\b(?:judge|court)\b.{0,40}\b(?:reject\w*|den(?:y|ies|ied)|spare[sd]?)\b.{0,40}\b(?:break-?up|divest\w*|injunction)\b|\bavoids? (?:a )?break-?up\b|"
                                                r"\b(?:judge|court)\b.{0,40}\b(?:declin\w+|refus\w+|won['’]t|stops? short of)\b.{0,20}\b(?:break(?:ing)?[- ]?up|order\w*|forc\w+|ban\w*|block\w*)\b|"
                                                r"\b(?:klage|verfahren|ermittlung\w*)\b.{0,30}\b(?:abgewiesen|eingestellt)\b"),
    _k("Übernahme oder Beteiligung", 3, 0, r"\bin talks (?:to (?:buy|acquire|merge|combine|purchase|invest|take)|over (?:a )?(?:merger|takeover|sale))\b|"
                                              r"\bin talks to sell\b.{0,40}\b(?:stake|unit|business|division|arm|assets|itself|company|studios?|networks?)\b|"
                                              r"\b(?:to acquire|acquir(?:es|ed|ing)(?! (?:shows?|series|titles?|films?|movies?|content|taste|rights)\b)|(?<!customer )(?<!talent )(?<!user )(?<!data )acquisition|merger|merge with|takeover(?! team)|buyout|agrees? to buy|(?:takes?|buys?) (?:\S+ ){0,4}stake|invests? \$?\d|(?:hostile|takeover|rival|sweetened|improved) (?:bid|offer))\b|"
                                              r"^(?!.*\b(?:upgrad|downgrad|rat(?:ed|ing)|reiterat|raised|lifted|initiat|analyst)).*" + _KAUFT + r"|übernimmt(?! (?:(?:die|den|das|als|vorübergehend|kommissarisch) )*(?:leitung|führung|chef\w*|vorsitz\w*|amt|ruder|posten|konzernspitze|geschäfte))|übernahme|\bfusion(?= (?:mit|von|zwischen|geplant|abgesagt|gescheitert|platzt|genehmigt|perfekt))|\bfusions(?:plän|gespräch|partner|vertrag)\w*|\bfusionier\w*|beteiligt sich|steigt (?:bei .{0,30} )?ein"),
    _k("Großanleger steigt ein", 2, 1, r"\b(?:discloses?|reveals?|unveils?|builds?)\b.{0,30}\bstake in\b"),
    _k("Großanleger steigt aus", 2, -1, r"\b(?:exits?|exited|dumps?|dumped|closes?|liquidates?|sells? (?:entire|all|out of))\s+(?:(?!short\b)[\w'’.&-]+\s+){0,4}(?:stake|position|holdings?)\b"),
    _k("Zulassung", 3, 1, r"\b(?:fda|ema|eu)\b.{0,40}\b(?:approv\w+|clears?|grants?)\b|\bapproved by the fda\b|zulassung (?:für|erhalten|erteilt)|erhält zulassung|\bpositive (?:trial|phase|data)|\bmeets? (?:primary )?endpoint"),
    _k("Studie oder Zulassung gescheitert", 3, -1, r"\b(?:trial|study|drug|studie)\b.{0,40}\b(?:fail(?:s|ed)?|halt(?:s|ed)?|disappoint\w*|gescheitert|abgebrochen)\b|\b(?:fda|ema)\b.{0,40}\b(?:reject\w*|declin\w+|warn\w*)"),
    _k("Handel ausgesetzt", 3, 0, r"\b(?:shares?|stock|trading|aktie)\b.{0,20}\b(?:halted|suspended|paused|ausgesetzt)\b|\btrading halt\b"),
    _k("Panne, Rückruf oder Hackerangriff", 2, -1, r"\brecall(?:s|ed|ing)?\b|rückruf\w*|\boutages?\b|\bservice disruption\b|\b(?:goes|go|went) down\b|\bhacked\b|\bhackers? (?:breach|st[eo]al|stole|attack|access|hit|leak)\w*|\bdata breach\b|\bcyber ?attack\b|datenleck|großstörung|\bhalts? production\b|\bproduction (?:halt|delay|cut)\w*|produktionsstopp|\bdelay(?:s|ed)?\b.{0,30}\b(?:launch|chip|product|shipment|rollout)\b"),
    _k("Bilanzprobleme gelöst", 2, 1, r"\bregain\w* (?:\w+ ){0,2}compliance\b|\bfil(?:es|ed|ing)\b.{0,20}\b(?:delayed|overdue|late)\b.{0,20}\b(?:10-?[kq]|reports?|filings?|results)\b|"
                                      r"\bremediat\w+\b.{0,30}\bweakness|\b(?:clears?|cleared)\b.{0,30}\baccounting\b"),
    _k("Probleme mit der Bilanz", 3, -1, r"\bmaterial weakness(?:es)?\b|\b(?:delay|postpon|push)\w*\b.{0,30}\b(?:10-?[kq]\b|annual report|quarterly (?:report|filing|results)|earnings (?:report|release)|financial (?:report|statements?|results))|"
                                         r"\b(?:late|overdue|miss\w*)\b.{0,20}\b(?:10-?[kq]\b|filing deadline|annual report|quarterly (?:report|filing))|\brestat(?:es?|ed|ing|ements?)\b.{0,40}\b(?:results?|earnings|financials?|accounts|revenues?|10-?[kq])\b|"
                                         r"\baccounting (?:irregularit\w+|probe|fraud|scandal|errors?|problems?|issues?|review)\b|\bauditors?\b.{0,30}\b(?:resign\w*|quits?|steps? down|dismiss\w*|walks? away)\b|\b(?:resigns?|quits?) as (?:\w+ ){0,3}auditor\b|"
                                         r"\bdelisting (?:notice|warning|risk)\b|\bnon-?compliance (?:notice|letter)\b|\bbilanz(?:fälsch|skandal|problem|betrug|korrektur|unregelmäßig)\w*|"
                                         r"\bverschiebt\b.{0,30}\b(?:quartalsbericht|jahresbericht|geschäftsbericht|quartalszahlen|bilanz)\b"),
    _k("Vorläufige Zahlen", 3, 0, r"\bpreliminary\b.{0,40}\b(?:results|revenues?|earnings|sales)\b|\bpre-?announc\w+\b|\bvorläufige\w*\b.{0,30}\b(?:zahlen|ergebnisse|umsatz)\b"),
    Klasse(chefs.AUSFALL, 3, -1, chefs.Muster(chefs.AUSFALL)),
    Klasse(chefs.ZURUECK, 2, 1, chefs.Muster(chefs.ZURUECK)),
    _k("Neue Führung", 2, 0, rf"\b(?:names?|appoints?|taps|hires?|picks?|ernennt|beruft)\b.{{0,50}}\b(?:as |to be |zum |zur )?(?:new |interim |next |neuen? )?{_CHEF}\b"),
    _k("Nachfolge an der Spitze", 1, 0, r"\b(?:interim|back-?up|emergency|contingency|stand-?in|caretaker)\b(?: (?:chief|operating|leadership|management|executive|takeover|ceo|succession)){0,3} team\b|"
                                        r"\btakeover team\b|(?<!\bin )\bsuccession\b(?! of\b)|\bnachfolge(?:plan|regelung|frage|lösung)\w*|\bersatz-?(?:team|führung)\b|"
                                        r"\b(?:in case|if)\b.{0,40}\b(?:can['’]t|cannot|can no longer|is unable to)\b.{0,12}\b(?:lead|serve|run)\b|"
                                        rf"\bsuccessor (?:to|for|as)\b.{{0,25}}\b{_CHEF}\b"),
    Klasse(chefs.GEHT, 2, -1, chefs.Muster(chefs.GEHT)),
    Klasse(chefs.SOLL, 2, -1, chefs.Muster(chefs.SOLL)),
    Klasse(chefs.KOENNTE, 2, -1, chefs.Muster(chefs.KOENNTE)),
    Klasse(chefs.BLEIBT, 1, 0, chefs.Muster(chefs.BLEIBT)),
    _k("Aktienverkauf oder Kapitalerhöhung", 2, -1, r"\b(?:share|stock|secondary|equity) (?:sale|offering)\b|kapitalerhöhung|\bconvertible (?:notes?|bonds?)\b|"
                                                   r"\b(?:sells?|sold|dumps?|offloads?|exits?)\b.{0,15}(?:\b(?:entire|whole|its)\b|\$[\d.,]+ ?(?:billion|bn)\b).{0,25}\b(?:stake|shares|holding|position)\b"),
    _k("Wette auf fallende Kurse", 2, -1, r"\bshort[- ]sellers?\b|\bshort (?:report|bet|position)\b|\b(?:re)?opens?\s+(?:[\w'’.&-]+\s+){0,4}short\b|\bgoes short\b|\bbet(?:s|ting)? against\b|\bleerverkäufer\w*|\bwette[nt]? (?:auf fallende|gegen)\b"),
    _k("Neue Schulden", 2, -1, r"\b(?:bond|debt) (?:sale|offering|deal)\b|\$[\d.,]+ ?(?:billion|bn)\b.{0,20}\b(?:bonds?|debt|loans?)\b"),
    _k("Aktienrückkauf, Split oder Dividende", 2, 1, r"\bbuybacks?\b|\bbuy(?:s|ing)? back\b.{0,40}\b(?:shares|stock)\b|\bshare repurchase\b|\bstock split\b|aktienrückkauf\w*|aktiensplit|\b(?:raises?|hikes?|initiates?|erhöht|hebt)\b.{0,20}\bdividend\w*"),
    _k("Auftrag oder Partnerschaft", 2, 1, rf"(?<!\bnot )\bto (?:buy|purchase|order)\b.{{0,50}}\b(?:chips?|gpus?|processors?|accelerators?)\b(?!\s?-?{_FIRMENWORT}\b)|" r"\b(?:win|land|secur|sign|ink|award|clinch|strike)(?:s|es|ed|ing)?\b.{0,60}\b(?:contract|deal|order|agreement|pact)\b|\b(?:multi)?billion[- ]dollar (?:deal|order|contract)\b|\$\d[\d.,]* ?(?:billion|bn|b)\b.{0,30}\b(?:deal|order|contract|agreement)\b|"
                                          r"\bpartner(?:s|ship)?\b.{0,20}\b(?:with|mit)\b|\bteams? up\b|großauftrag|\bauftrag\b.{0,20}\b(?:von|über|für)\b|partnerschaft mit|kooperation mit|liefervertrag|"
                                          r"\bin talks (?:to (?:sell|supply|use|rent|provide|license)|with\b.{0,40}\b(?:to (?:sell|supply|use|buy|build|license)|deal|partnership))\b"),
    _k("Investitionsplan geändert", 2, 0, rf"\b(?:{_HOCH}|{_RUNTER})\b.{{0,25}}\b(?:capex|capital (?:expenditures?|spending))\b|"
                                          rf"\b(?:capex|capital (?:expenditures?|spending)|spending) (?:plans? |targets? )?{_PROGNOSE}|{_PROGNOSE} (?:for|on) (?:\w+ ){{0,2}}(?:capex|spending)\b"),
    _k("Genehmigung", 2, 1, r"\b(?:win|get|receiv|secur|grant|gain|obtain)\w*\b.{0,30}\b(?:approval|clearance|permit|go-ahead|green light)\b|genehmigung (?:für|erhalten|erteilt)|erhält genehmigung"),
    _k("Preissenkung", 2, -1, r"\b(?:cuts?|cutting|slash(?:es|ed)?|lowers?|lowered|reduces?|reduced)\b.{0,25}\bprices?\b(?! (?:target|objective|goal))|\bprice cuts?\b|\bsenkt\b.{0,25}\bpreise?\b"),
    _k("Preiserhöhung", 2, 1, r"\b(?:raises?|raising|hikes?|hiking)\b.{0,25}\bprices?\b(?! (?:target|objective|goal))|\bprice (?:hikes?|increases?)\b|\berhöht\b.{0,25}\bpreise?\b"),
    _k("Mehr Absatz", 2, 1, rf"\b{_ABSATZ}\b.{{0,12}}\b(?:jump|surge|soar|climb|rise|grow|rebound|double|triple)(?:s|ed|d)?\b|\b{_ABSATZ}\b.{{0,12}}\b(?:rose|grew)\b|\babsatz\b.{{0,20}}\b(?:steigt|wächst|zieht an)\b"),
    _k("Weniger Aufträge, Absatz oder Produktion", 2, -1, rf"\b{_ABSATZ}\b.{{0,12}}\b(?:drop(?:s|ped)?|falls?|fell|plunge[sd]?|slump(?:s|ed)?|slides?|slid|tumble[sd]?|sinks?|sank|declin(?:es?|ed)|shr[ia]nks?)\b(?! short)|"
                                                          rf"\babsatz\b.{{0,20}}\b(?:sinkt|fällt|bricht ein|einbricht|schrumpft|eingebrochen)\b|"
                                                          rf"\b(?:cut(?:s|ting)?|lower(?:s|ed)?|slash(?:es|ed)?|trim(?:s|med)?|reduc(?:es?|ed)|scal(?:es?|ed) back|halv(?:es?|ed)|cancel(?:s|led)?)\b.{{0,45}}\b(?:production|orders?|output|shipments?|sales (?:targets?|quotas?|goals?)|deliver(?:y|ies) targets?)\b|"
                                                          r"\b(?:halts?|halted|stops?|stopped|paus(?:es|ed)|suspend(?:s|ed))\s+(?:[\w.-]+\s+){0,3}(?:production|output|shipments?|deliver(?:y|ies))\b|"
                                                          r"\b(?:weak|slowing|sluggish|falling|softer|poor) (?:demand|sales|orders)\b|\b(?:drosselt|kürzt|streicht)\b.{0,30}\b(?:produktion|aufträge|bestellungen)\b|\bschwache nachfrage\b|"
                                                          r"\b(?:stoppt|pausiert|unterbricht)\b.{0,40}\b(?:produktion|fertigung|bänder|werk|model [3sxy]|cybertruck)\b"),
    _k("Abgang im Management", 1, -1, chefs.MANAGER),
    _k("Stellenabbau", 1, 0, r"\blayoffs?\b|\blay(?:s|ing)? off\b|\bjob cuts?\b|\b(?:cut|shrink|slash|reduc|trim)\w*\b.{0,30}\b(?:jobs|workforce|staff|employees|headcount)\b|stellenabbau|streicht .{0,20}(?:stellen|jobs)|" + _ABFINDUNG),
    _k("Kurs bewegt sich", 1, 1, r"\b(?:stock|shares?|aktie)\b.{0,30}\b(?:surg\w+|soar\w*|jump\w*|rall(?:y|ies)|climb\w*|spring\w*|zieh\w* an|steig\w*|record high|rekordhoch|allzeithoch)\b|(?<!prices )(?<!price )\b(?:surges?|soars?|jumps?|rallies)\b"),
    _k("Kurs bewegt sich", 1, -1, r"\b(?:stock|shares?|aktie)\b.{0,30}\b(?:plung\w+|plummet\w*|tumbl\w+|slump\w*|sink\w*|slid\w*|slip\w*|drop\w*|fall(?:s|en|ing)?|wavers?|bricht ein|rutscht|sackt|fällt|verliert)\b|\b(?:plunges?|plummets?|tumbles?|slumps?)\b"),
    _k("Neues Produkt", 1, 1, r"\b(?:unveil|launch|introduc|(?<!trading )(?<!market )(?<!nasdaq )(?<!nasdaq-100 )(?<!nyse )(?<!stock )debut)(?:s|es|ed)?\b|\broll(?:s|ed)? out\b|\bannounces?\b.{0,40}\b(?:new|next[- ]gen\w*|platform|chip|model)\b|\bstellt\b.{0,40}\bvor\b|"
                                r"\bkündigt\b(?!.{0,40}\b(?:gegenma|vergeltung|klage|zölle|straf|sanktion|stellen|entlass|rücktritt|rückruf|verbot|widerstand|untersuchung|prüfung)).{0,40}\ban\b"),
)

_MARKT_WORTE = re.compile(r"\b(?:trump|white house|fed|powell|treasury|tariffs?|china|beijing|taiwan|iran|israel|russia|ukraine|opec|crude|missiles?|strikes?|war|"
                          r"nasdaq|s&p|futures?|wall street|yields?|inflation|cpi|payrolls|nvidia|openai|deepseek|ai|chips?|semiconductors?|shutdown|supreme court)\b", re.IGNORECASE)
_SCHNELL_MARKT = re.compile(r"financialjuice|marketfeed|investinglive|notenbank|statistikamt|arbeitsministerium|cnbc|reuters|bloomberg|trump|marketwatch", re.IGNORECASE)


@dataclass
class Einordnung:
    klasse: str        # z. B. „Prognose erhöht“
    wirkung: int       # 0–3
    stimmung: float    # −1 … +1
    kritisch: bool

    @property
    def lage(self) -> str:
        return "eher gut 📈" if self.stimmung > 0.15 else "eher schlecht 📉" if self.stimmung < -0.15 else "Richtung offen"


_STAERKE = {0: 0.0, 1: 0.45, 2: 0.7, 3: 0.9}
_OFFEN = {k.name for k in KLASSEN if k.richtung == 0}
# „USA lockern Exportregeln“ enthält auch die Wörter der strengeren Meldung – die genauere gewinnt
_GENAUER = {"Exportregeln und Verbote": "Exportregeln gelockert", "Probleme mit der Bilanz": "Bilanzprobleme gelöst"}
# Prüft die Behörde einen Kauf oder ist eine Klage erledigt, zählt das – nicht der Kauf oder die Klage an sich
_ZUERST = (*((lage, ("Kartell, Klage oder Ermittlung", "Exportregeln und Verbote")) for lage in (chefs.AUSFALL, chefs.GEHT, chefs.SOLL, chefs.KOENNTE)),  # „Nvidia fires CFO amid chip probe“
           ("Klage oder Ermittlung vom Tisch", ("Kartell, Klage oder Ermittlung",)),
           ("Kartell, Klage oder Ermittlung", ("Übernahme oder Beteiligung", "Auftrag oder Partnerschaft")),
           ("Investitionsplan geändert", ("Prognose erhöht", "Gewinnwarnung")))  # „hebt Ausgaben-Prognose“ ist keine bessere Geschäftsprognose
_VERKLAGT = re.compile(r"\b(?:sue[sd]?|lawsuit|fine[sd]?|charge[sd]?|antitrust|verklagt|klage)\b", re.IGNORECASE)
# „Senat lehnt Exportgesetz ab“: Widerstand gegen eine strengere Regel ist nicht schlecht
_GEGEN_REGEL = re.compile(rf"\b(?:block|reject|oppos|refus|fail|stall|criticiz|slam)\w*\s+{_NAMENWORTE}(?:{_REGEL}|(?:executive|trump(?:['’]s)?) order)\b", re.IGNORECASE)
_NOCH_OFFEN = re.compile(rf"\b(?:review\w*|undecided|declin\w+ to (?:comment|say)|no decision|weigh\w*|studying|looking at|considers? whether|yet to decide|(?:not|n['’]t|noch nicht) (?:yet )?(?:decided|said|entschieden))\b.{{0,60}}\b(?:bills?|legislation|package|{_CHIPGESETZ})\b|"
                         rf"\b(?:bills?|legislation|package|{_CHIPGESETZ})\b.{{0,60}}\b(?:undecided|under review|(?:not|n['’]t) (?:yet )?(?:decided|said))\b", re.IGNORECASE)
# „Trump says chip bill goes too far“, „Senator urges Trump to sign“: Entschieden ist nichts, die Richtung zeigt erst der Kurs
_PRAESIDENT_SPRICHT = re.compile(rf"^(?=.*\b(?:trump|white house|weißes haus)\b)(?=.*\b(?:chips? (?:[\w-]+ ){{0,2}}(?:bills?|legislation|laws?|package)|(?:bills?|legislation|laws?|package)\b.{{0,40}}\b(?:chips?|exports?)|(?:chip|export)\w*gesetz\w*|{_CHIPGESETZ})\b)"
                                 r"(?!.*\b(?:sign|signs|signed|signing|veto\w*|approv\w*|enact\w*|pass(?:es|ed)?|clear(?:s|ed)|vote[sd]?|adopt\w*|back(?:s|ed)|support\w*|endors\w*|heads? to|sen[dt]s?|awaits?)\b)", re.IGNORECASE)
_AUFFORDERUNG = re.compile(r"\b(?:urg(?:es?|ed|ing)|calls? on|asks?|press(?:es)?|push(?:es)?|wants?|tells?|begs?|fordert)\b.{0,30}\b(?:trump|president|congress|senate|house)\b.{0,20}\b(?:to|not to) \w+", re.IGNORECASE)
_FIRMA_SPRICHT = re.compile(r"\b(?:nvidia|amd|broadcom|micron|huang)\b(?:['’]s)?\s+(?:\w+\s+){0,3}?(?:responds?|says?|sees|expects?|comments?|reacts?|calls?)\b", re.IGNORECASE)
_EIGENE_KONTROLLE = re.compile(r"\bcompliance (?:overhaul|program\w*|push|team|plan|effort|measures?|changes?|chief|officer|unit)\b|"
                               r"\b(?:overhauls?|tightens?|strengthens?|steps? up|boosts?|bolsters?|beefs? up|revamps?|verschärft|verstärkt)\s+(?:[\w-]+\s+){0,3}(?:compliance|interne\w* kontrollen)\b", re.IGNORECASE)
# „Apple bans app from App Store“, „Meta blocks news in Canada“: Hier verbietet die Firma selbst etwas
_FIRMA_VERBIETET = re.compile(r"^(?:apple|meta|google|alphabet|amazon|microsoft|youtube|facebook|instagram|whatsapp|netflix|tesla|disney)\s+(?:to\s+)?(?:bans?|blocks?|bars?|restricts?|prohibits?)\b(?! (?:on|in|over|lifted|looms))", re.IGNORECASE)
# „Broadcom is co-signing OpenAI's chip bill“: Hier ist „bill“ die Rechnung, nicht das Gesetz
_RECHNUNG = re.compile(r"\bco-?sign\w*\b.{0,50}\bbill\b|\bfoot(?:s|ing)?\b.{0,40}\bbill\b|\b(?:openai|anthropic|xai|meta|microsoft|google|amazon|oracle|coreweave|customers?)['’]s? (?:\$?[\w.]+ ){0,3}chips? bill\b", re.IGNORECASE)
_STAAT = re.compile(r"\b(?:us|u\.s\.?|trump\w*|congress|house|senat\w*|commerce|washington|lawmakers?|chin\w+|beijing|eu|usa)\b", re.IGNORECASE)
_WIDERSTAND = re.compile(r"\b(?:block\w*|reject\w*|oppos\w*|refus\w*|against|fail\w*|unless)\b", re.IGNORECASE)
_VERNEINT = re.compile(r"\b(?:not|no|never|denies|denied|unlikely to|rules out|without|kein\w*|nicht|dementiert)\b", re.IGNORECASE)


# Trump und das Chip-Gesetz. „Veto“ allein sagt noch nichts: „weighs veto“ ist gut für Chip-Aktien, „won't veto“ schlecht, „sign or veto“ offen
_NICHT = r"(?:\b(?:will|would|does|do|did|is|may|might|could) not|n['’]t|\bnot)\s+(?:(?:going|plan\w*|want\w*|expected|likely|intend\w*|rush|about|ready) to\s+)?"
_VETO_OFFEN = re.compile(r"\bsign\w*,? or (?:to )?veto|\bveto\w*,? or (?:to )?sign|\bveto (?:deadline|window|powers?|pen|decision|question|option)\b|\b(?:whether|if|unless|ob)\b.{0,40}\bveto", re.IGNORECASE)
_KEIN_VETO = re.compile(rf"{_NICHT}veto|(?<!n't )(?<!n’t )(?<!not )\brul(?:es?|ed|ing) out\s+(?:\w+\s+){{0,3}}veto|\bunlikely to veto|\b(?:no|kein) veto|\bveto[- ]?proof|\bverzichtet auf (?:\w+ )?veto|"
                        r"\b(?:drops?|dropped|withdr\w+|abandon\w*|retreat\w* from|backs? (?:off|away from|down from|down on))\s+(?:[\w'’]+\s+){0,3}veto|"
                        r"\b(?:despite|def(?:y|ies|ying)|ignor\w+|over|trotz)\b.{0,40}\bveto(?: threat|-?drohung)", re.IGNORECASE)
_VETO_FEST = re.compile(r"\bvetoe[sd]\b|\b(?:trump|president|white house)['’]s veto\b(?! threat)|\b(?:on|after|following|nach) (?:trumps?|president\w*|white house) veto\b(?! threat)|"
                        r"\blegt\w*\b.{0,30}\bveto\b.{0,60}\bein\b|\bveto eingelegt\b", re.IGNORECASE)
_UNTERSCHREIBT_NICHT = re.compile(rf"(?:{_NICHT}|\b(?:unlikely|unwilling|reluctant|refus\w+|declin\w+|hesita\w+) to\s+)sign\b|\bhold\w* off (?:on )?signing\b|\bdelay\w* signing\b|"
                                  r"\bnicht unterschreiben\b|\bunterschreibt\b.{0,60}\bnicht\b", re.IGNORECASE)
_WIRD_GESETZ = re.compile(r"\bbec(?:omes?|ame|oming) law\b|\bwithout (?:his |a |trump['’]s |(?:the )?president['’]s )?signature\b|\bohne (?:trumps )?unterschrift\b", re.IGNORECASE)
_BEDINGT = re.compile(r"\b(?:could|would|may|might|if|unless|until|before|könnte|wenn|falls)\b", re.IGNORECASE)
_UNTERSCHRIEBEN = re.compile(r"\b(?:signs|(?<!be )signed|enacts|enacted|unterschreibt|unterschrieben|unterzeichnet)\b", re.IGNORECASE)
_FRAGE_OB = re.compile(r"\b(?:if|whether)\s+(?:he|trump|(?:the )?president)(?:['’]ll|\s+(?:will|would|plans? to|intends? to))\s+(?:\w+\s+)?sign\b", re.IGNORECASE)
_LAESST_OFFEN = re.compile(rf"\bwe(?:['’]ll| will) see\b|\b(?:wir werden|mal) sehen\b|\bnon-?committal\b|\bundecided\b|\bon the fence\b|\bunentschlossen\b|\b(?:has|have|is)(?: not|n['’]t) (?:yet )?(?:decided|made up|committed)\b|"
                           rf"n['’]t (?:commit|say)\b|\b(?:declin|refus)\w+ to (?:say|commit)\b|{_FRAGE_OB.pattern}", re.IGNORECASE)
_TRUMP_ZWEIFELT = re.compile(r"\b(?:trump\w*|president|white house)\b.{0,40}\b(?:s[kc]eptic\w*|skeptisch|skepsis|zweifel\w*|doubts?|doubtful|reservations|misgivings|unhappy|dislikes?|balks?|wary|opposes|opposed|"
                             r"not (?:a )?(?:fan|happy|thrilled|sure)|(?:does|do)(?:n['’]t| not) (?:like|love|want))\b.{0,40}\b(?:bills?|acts?|laws?|legislation|curbs?|controls?|\w*gesetz\w*|\w*regeln)\b", re.IGNORECASE)
_DOCH_NICHT = re.compile(r"\b(?:dismiss\w*|brush\w* off|no doubts?|shrugs? off|overcomes?)\b|\b(?:china|beijing)['’]s\s+(?:\w+\s+){0,3}(?:curbs?|controls?)\b", re.IGNORECASE)


def _gesetzeslage(titel: str) -> tuple[str, int] | None:
    """Wie steht es um das Chip-Gesetz? (Klasse, Richtung für die Chip-Aktien) – None, wenn die Schlagzeile dazu nichts Besonderes sagt."""
    if re.search(_UEBERSTIMMT, titel, re.IGNORECASE):
        haelt = re.search(r"\b(?:fails?|failed|failing|falls? short|unable|lacks?|cannot|can['’]t)\b", titel, re.IGNORECASE)  # „fails to override“: Das Veto hält
        return ("Exportregeln gelockert", 1) if haelt else ("Exportregeln und Verbote", -1)
    if re.search(r"\bveto", titel, re.IGNORECASE):
        if _KEIN_VETO.search(titel):
            return "Exportregeln und Verbote", -1
        if _VETO_OFFEN.search(titel):
            return "Exportregeln und Verbote", 0
        return ("Exportregeln gelockert" if _VETO_FEST.search(titel) else "Exportregeln wackeln"), 1
    if _WIRD_GESETZ.search(titel):
        return "Exportregeln und Verbote", 0 if _BEDINGT.search(titel) else -1
    if _UNTERSCHREIBT_NICHT.search(titel):
        return "Exportregeln wackeln", 1
    if _UNTERSCHRIEBEN.search(titel):
        return None
    if _TRUMP_ZWEIFELT.search(titel) and not _DOCH_NICHT.search(titel):
        return "Exportregeln wackeln", 1
    return ("Exportregeln und Verbote", 0) if _LAESST_OFFEN.search(titel) else None  # „We'll see“: Er lässt es offen


def ist_muell(titel: str, anbieter: str = "") -> bool:
    """Werbung, Ratgeber, Rückblicke, Rechenbeispiele, Anwalts-Aufrufe – nichts, worauf man handeln kann."""
    if anbieter and not re.search(r"[A-Za-z]", anbieter):
        return True  # Quellen in anderer Schrift
    titel = titel.replace("’", "'")
    if _ANWALT.search(titel) and (_PRESSEDIENST.search(anbieter) or not _ERMITTLER.search(titel)):
        return True
    if anbieter == "Seeking Alpha" and re.match(r"[^:]{2,40}: ", titel):
        return True  # „Broadcom: Forget Margin Fears“ sind Meinungsartikel. Die Meldungen von dort heißen bei mir „SeekingAlpha“
    if re.search(r"\((?:nasdaq|nyse|xetra)\s?:\s?[\w.]+\)", titel, re.IGNORECASE) and not _PRESSEDIENST.search(anbieter):
        return True  # „… And That's The Opportunity (NASDAQ:MU)“: So sehen Meinungsartikel und Automaten-Texte aus, außer in Pressemitteilungen
    if _PROMI.search(titel) and not (_PROMI_HANDELT.search(titel) and serioes(anbieter)):
        return True
    return len(titel) < 15 or bool(_ANBIETER_WEG.search(anbieter)) or bool(_MUELL.search(titel))


def serioes(anbieter: str) -> bool:
    return bool(_ANBIETER_GUT.search(anbieter))


_TECHNIK_UPGRADE = re.compile(r"\b(?:your|pcs?|windows|gaming|gamers?|games?|iphones?|ipads?|pencil|airpods|macbooks?|macos|ios|cameras?|software|firmware|battery|displays?|cycles?|"
                              r"model [sxy3]|cybertruck|autopilot|fsd|copilot|siri|gemini|features?|hardware|users?|owners?|customers?|servers?|free upgrade|20\d\d upgrade)\b", re.IGNORECASE)
_ANALYST = re.compile(r"\b(?:buy|overweight|outperform|hold|neutral|equal[- ]?weight|analysts?|ratings?|price target|shares?|stock)\b", re.IGNORECASE)
_SUBVENTION = re.compile(r"\b(?:subsid\w*|grants?|tax credits?|funding|subvention\w*|förder\w*)\b", re.IGNORECASE)


_HACKER_BERICHT = re.compile(r"^(?:microsoft|google|amazon|mandiant)\b(?! (?:hacked|breached|hit)).{0,30}\b(?:links?|warns?|finds?|tracks?|attributes?|uncovers?|disrupts?|address(?:es)?|says|spots?|details?|exposes?)\b"
                             r"(?!.*\b(?:its (?:own )?(?:systems?|network|servers?|cloud|employees|customers|source code)|outages?)\b).*\b(?:hack\w*|breach\w*|cyber ?attack\w*|ransomware)\b", re.IGNORECASE)


# „Democrats' agenda takes shape: Obamacare, DEI and Nvidia's $13B deal“: Politiker reden über einen Vertrag, sie schließen keinen
_POLITIKER = re.compile(r"^(?:(?:us|u\.s\.|top|key|some|more|two|three|several|house|senate) )*(?:democrat\w*|republicans?|gop|senators?|lawmakers?|congress\w*|"
                        r"sen\.|rep\.|elizabeth warren|warren|hawley)\b|\bagenda\b", re.IGNORECASE)
_POLITIK_HILFT = re.compile(r"\b(?:approv\w+|back(?:s|ed)?|support\w*|clear(?:s|ed)?|praise\w*|welcome\w*|award\w*)\b", re.IGNORECASE)


def _aus_klassen(titel: str, klassen: tuple[Klasse, ...]) -> Einordnung | None:
    treffer = [k for k in klassen if k.muster.search(titel)]
    if re.search(_ABFINDUNG, titel, re.IGNORECASE):  # „Voluntary Buyout“ meint hier die Mitarbeiter, nicht eine Firma
        treffer = [k for k in treffer if not k.name.startswith("Übernahme")]
    if _SUBVENTION.search(titel) and not re.search(r"export|curb|\bban|china", titel, re.IGNORECASE):
        treffer = [k for k in treffer if not k.name.startswith("Exportregeln")]  # „$52 billion chip subsidies bill“ ist Geld, kein Verbot
    if _RECHNUNG.search(titel):
        treffer = [k for k in treffer if not k.name.startswith("Exportregeln")]
    if _FIRMA_VERBIETET.search(titel) or (_EIGENE_KONTROLLE.search(titel) and not _STAAT.search(titel)):
        treffer = [k for k in treffer if not k.name.startswith("Exportregeln")]  # „Huang details compliance overhaul to curb export-control leaks“
    if _POLITIKER.search(titel) and not _POLITIK_HILFT.search(titel):
        treffer = [k for k in treffer if k.name != "Auftrag oder Partnerschaft"]
    if _TECHNIK_UPGRADE.search(titel) and not _ANALYST.search(titel):
        treffer = [k for k in treffer if k.name != "Hochgestuft"]
    if _HACKER_BERICHT.search(titel):
        treffer = [k for k in treffer if not k.name.startswith("Panne")]
    if not treffer:
        return None
    kritisch = any(w in titel.lower() for w in KRITISCH)
    if any(k.name.startswith("Exportregeln") for k in treffer) and (gesetz := _gesetzeslage(titel)):
        # „Huang urges Trump to veto chip bill“ ist nur ein Wunsch. Lässt Trump es offen, zählt es erst, wenn der Kurs reagiert (im Fokus sofort)
        wirkung = 1 if _AUFFORDERUNG.search(titel) else 3 if gesetz[1] else 2
        return Einordnung(gesetz[0], wirkung, round(gesetz[1] * _STAERKE[wirkung], 2), kritisch)
    if verboten := bool(_NICHT_ERLAUBT.search(titel)):  # „Trump won't let Nvidia sell …“ enthält auch die Erlaubnis
        treffer = [k for k in treffer if k.name != "Exportregeln gelockert"]
    if not _WIDERSTAND.search(titel):
        namen = {k.name for k in treffer}
        treffer = [k for k in treffer if _GENAUER.get(k.name) not in namen]
    for genau, allgemein in _ZUERST:
        if any(k.name == genau for k in treffer):
            treffer = [k for k in treffer if k.name not in allgemein]
    if any(k.name.startswith("Panne") for k in treffer) and not _VERKLAGT.search(titel):
        treffer = [k for k in treffer if not k.name.startswith("Kartell")]  # „outage under investigation“ ist keine Ermittlung gegen die Firma
    k = max(treffer, key=lambda x: x.wirkung)  # bei Gleichstand zählt die Reihenfolge oben
    richtung, wirkung = k.richtung, k.wirkung
    if k.name.startswith("Exportregeln") and _AUFFORDERUNG.search(titel):
        wirkung = 1  # „Senator urges Trump to sign chip bill“
    # „hebt Prognose, verfehlt aber Erwartungen“ oder „bestreitet Rückruf“: Richtung nicht raten
    unklar = any(x.wirkung == wirkung and x.richtung * richtung < 0 for x in treffer) or (bool(_VERNEINT.search(titel)) and k.name not in chefs.NAMEN and not verboten) \
        or (k.name == "Exportregeln und Verbote" and any(x.search(titel) for x in (_GEGEN_REGEL, _NOCH_OFFEN, _PRAESIDENT_SPRICHT, _AUFFORDERUNG, _FIRMA_SPRICHT)))
    if richtung == 0 or unklar:
        wort = bewerte_titel(titel).stimmung
        stimmung = 0.0 if unklar or abs(wort) < 0.3 or k.name == chefs.BLEIBT else max(-0.5, min(0.5, wort))
    else:
        stimmung = richtung * _STAERKE[wirkung]
    return Einordnung(k.name, wirkung, round(stimmung, 2), kritisch)


# „Nvidia-Chips“, „Tesla-Rückruf“: gehört zur Firma. „Apple-Zulieferer“ oder „Meta-Analyse“ nicht.
_ANHAENGSEL = r"-(?:chips?|aktien?|(?:finanz|konzern|vorstands)?chef(?:s|in)?|konzern|gründer|rückrufe?|verkäufe?|verkauf|absatz|produktion|gewinn|umsatz|zahlen|werke?|exporte?|autos?|fahrzeuge?|bonität|(?:kredit|bonitäts)?ratings?)\b"


# Obst, Regenwald, Krypto-Orakel, Flughafen Belgrad: klingt wie die Firma, ist sie aber nicht
_VERWECHSELT = {s: re.compile(m, re.IGNORECASE) for s, m in {
    "AMD": r"\bamd ?\d[\d.,]* ?(?:million|billion|mln|bln|thousand)\b|\b(?:million|billion|mln|bln|thousand) amd\b",
    "AAPL": r"\bapple hospitality\b|(?-i:\bapples?\b)|\bapple (?:growers?|orchards?|harvest\w*|cider|pies?|juice|sauce|farm\w*|crops?|trees?|pruning|producers? association|and (?:kiwi|pear|cherr|peach|orange)\w*)|\b(?:big|candy|fiona) apple\b",
    "AMZN": r"\b(?:brazilian|peruvian|colombian|ecuadorian|bolivian) amazon\b|(?-i:\bamazon\b)|\bamazon (?:rain ?forest|river|basin|jungle|region|fund|tribes?|deforestation|delta|forest)\b|\b(?:in|across|through|from) the amazon(?=\s*(?:$|[,.;:–-]))|\bcaf[eé] amazon\b",
    "TSLA": r"\bnikola tesla\b",
    "MU": r"\bmicron (?:solutions|industries)\b",
    "ORCL": r"\boracle (?:commodity|power corp|financial services software|red bull|park|arena)\b|(?-i:\boracles?\b)|\bprice oracles?\b|\boracle of (?:omaha|delphi)\b",
    "META": r"(?-i:\bmeta\b)|\bmeta[- ](?:analys\w+|stud(?:y|ies)|descriptions?|tags?|reviews?)\b",
}.items()}


def nennt(titel: str, aktie: dict) -> bool:
    """Geht es in der Schlagzeile wirklich um diese Aktie?"""
    if (falsch := _VERWECHSELT.get(aktie["symbol"])) and not titel.islower():
        titel = falsch.sub(" ", titel)
    namen = aktie["suche"] + aktie.get("auch", []) + [aktie["name"]]
    oder = "|".join(map(re.escape, namen))
    # „Revolgy, a Leading Google Cloud Partner, Is Acquired by Sela Cloud“ handelt vom Partner, nicht von Google
    titel = re.sub(rf"\b(?:an?|the) (?:[\w-]+ ){{0,3}}(?:{oder})(?: [\w-]+){{0,2}} (?:partner|reseller|integrator|consultancy)\b", " ", titel, flags=re.IGNORECASE)
    if not _passt(titel, namen) and not re.search(rf"(?<![\w-])(?:{oder}){_ANHAENGSEL}", titel, re.IGNORECASE):
        if not re.search(rf"\$?\b{re.escape(aktie['symbol'])}\b(?!-\w)", titel) or len(aktie["symbol"]) < 3 or (titel.isupper() and " " in titel.strip()):
            return False
    return not (aktie["symbol"] == "JPM" and _BANK_ALS_ANALYST.search(titel))


_CHIPREGEL = re.compile(rf"^(?=.*(?:\b(?:chips?|chipgesetz\w*|chip ?makers?|semiconductors?|gpus?|h20|h200|b30a?|blackwell|{_CHIPGESETZ})\b|halbleiter)).*\b(?:u\.?s\.?|usa|america\w*|trump|white house|commerce|congress|kongress|senate?|house|"
                        r"lawmakers?|china|chinese|beijing|netherlands|dutch|eu)\b", re.IGNORECASE)


# „European shares up, US stocks set to fall on US chip curbs“ erzählt vom Markt, nicht von der Regel
_MARKTBERICHT = re.compile(r"\b(?:(?:european?|u\.?s\.?|asian?|global|world|japan\w*|chinese|hong kong) (?:shares|stocks|markets|equities)|"
                           r"(?:asian?|asia[- ]pacific|european?|japan\w*|chinese|china|hong kong|(?:south )?korean?|taiwan\w*) (?:[\w-]+ ){1,3}(?:shares|stocks|equities)|wall street|"
                           # andere Branchen: „Rare earth stocks rally on U.S. chip curbs“
                           r"(?:rare[- ]earths?|mining|miners?|defen[cs]e|energy|oil|gold|silver|copper|steel|solar|uranium|nuclear|bank(?:ing)?|airline|shipping|crypto|retail|pharma|biotech|auto|value|small[- ]cap) (?:[\w-]+ )?(?:shares|stocks|equities)|"
                           r"(?:stock|nasdaq|s&p 500|dow)(?: \w+)? futures|stoxx|nikkei|hang seng)\b.{0,60}"
                           r"\b(?:up|down|falls?|fell|rises?|rose|slips?|drops?|gains?|mixed|higher|lower|set to|slides?|sinks?|climbs?|opens?|retreats?|advance[sd]?|jump(?:s|ed)?|surge[sd]?|rall(?:y|ies|ied)|tumble[sd]?|plunge[sd]?)\b", re.IGNORECASE)
# Rundumschläge: „Opening Bell: …; WTI, US-Renditen, Nvidia, AMD“, „Pre-Market Movers: …“
_SAMMELBERICHT = re.compile(r"^(?:(?:opening|closing) bell|pre-?market movers|(?:us |u\.s\. )?markets? (?:today|wrap|update|live|recap)|stocks? (?:market )?(?:today|to watch|news|wrap)|money matters|morning \w+|evening \w+|"
                            r"börsen? (?:heute|aktuell|am \w+)|marktbericht|aktien (?:new york|frankfurt|europa|asien)\w*)\b[^:]{0,25}:", re.IGNORECASE)
# Wer nur redet, ändert die Regel nicht: „China and EU criticise US move …“, „…, ASML warns“
_DRITTE_REDEN = re.compile(r"(?<!to )(?<!in )(?<!for )(?<!from )(?<!with )(?<!against )(?<!on )(?<!of )(?<!into )\b(?:china|beijing|peking|eu|europe|brussels|brüssel|asml|tsmc|samsung|sk hynix|arm|japan|south korea|taiwan|the netherlands|dutch|allies|analysts?|economists?|experts?|investors|critics|"
                           r"(?:chip|tech|semiconductor|industry|trade|business|lobby)[\w-]* (?:groups?|lobby|association|bodies|body|firms|industry|giants|makers|executives)|ministry|ministerium)\b(?:['’]s)?"
                           r"(?::|,? (?:(?!(?:trump|us|usa|white|nvidia|amd|huang|sources?|officials?|lutnick|bessent)\b)[\w'’-]+ ){0,4}?(?:criticis\w+|criticiz\w+|condemn\w*|rebuk\w+|slam\w*|blast\w*|decr(?:y|ies|ied)|denounc\w*|warn(?:s|ed)?|protest\w*|object\w*|push(?:es|ed)? back|oppos\w+|says?|said|fears?|"
                           r"lament\w*|kritisier\w+|warnt|verurteil\w+|beklagt)\b)", re.IGNORECASE)
_BESCHLUSS = re.compile(r"\b(?:us|u\.s\.?|usa|congress|house|senate|trump|white house|commerce(?: department)?|washington|lawmakers|china|beijing|dutch|netherlands|(?:us-)?kongress|repräsentantenhaus|us-regierung)\b(?!['’]s)(?: (?:to|will) \w+|(?: \w+){0,2}? "
                        r"(?:pass(?:es|ed)|approv(?:es|ed)|clear(?:s|ed)|sign(?:s|ed)|veto(?:es|ed)|restricts|restricted|bans|banned|tighten(?:s|ed)|blocks|blocked|halt(?:s|ed)|orders|ordered|impos(?:es|ed)|expand(?:s|ed)|add(?:s|ed)|extend(?:s|ed)|"
                        r"unveil(?:s|ed)|announc(?:es|ed)|plans|planned|propos(?:es|ed)|weigh(?:s|ed)|consider(?:s|ed)|mull(?:s|ed)|launch(?:es|ed)|summon(?:s|ed)|beschließt|verabschiedet|verschärft|verbietet|verhängt))\b", re.IGNORECASE)
# „China warns firms against buying Nvidia chips“ ist mehr als Gerede
_AN_FIRMEN = re.compile(r"\b(?:china|beijing|peking)\b.{0,40}\b(?:avoid|not to|to (?:stop|halt|cancel|suspend)|against (?:buying|using|purchas\w+|orders?))\b", re.IGNORECASE)
_NUR_BERICHT = {"Trump spricht", "Firma spricht", "China handelt", "gestoppt"}  # davon allein wird aus einem Bericht keine Neuigkeit


def _nur_erzaehlt(titel: str) -> str:
    """Steht in der Schlagzeile über Exportregeln gar nichts Neues? „bericht“: nur der Anlass für Kurse oder eine Aufzählung. „meinung“: Dritte äußern sich."""
    if _SAMMELBERICHT.search(titel):
        return "bericht"
    neu = _schritte(titel, "Exportregeln") - _NUR_BERICHT  # „Most Asian markets advance as Trump weighs chip bill veto“: Das Veto ist neu
    if _MARKTBERICHT.search(titel) and not neu and not _BESCHLUSS.search(titel):
        return "bericht"
    ohne = re.sub(r"\b(?:amid|inmitten)\b[^,;:]*", " ", titel, flags=re.IGNORECASE)
    if ohne != titel and not any(k.muster.search(ohne) for k in KLASSEN if k.name.startswith("Exportregeln")):
        return "bericht"  # „NVIDIA expands compliance amid tougher chip-export rules“
    if _DRITTE_REDEN.search(titel) and not _BESCHLUSS.search(titel) and not _AN_FIRMEN.search(titel) and not neu - {"beschlossen"} and not re.search(_GEGENMASSNAHME, titel, re.IGNORECASE):
        return "meinung"
    return ""



# „Wall St posts fourth day of gains as Alphabet, Meta climb“
_MARKT_ZUERST = re.compile(r"^(?:u\.?s\.? stocks|stocks|wall st(?:reet)?|(?:the )?(?:dow|nasdaq|s&p 500)(?: jones| composite| 100)?|stock market|(?:european|asian|world|global) (?:stocks|shares|markets))\b(?!['’]s\b)", re.IGNORECASE)
# „Chip stocks sink 5.6% as export bill nears Trump; AMD and Lam drop 7%“: die Kurse einer ganzen Branche, die Aktie ist nur ein Beispiel
_BRANCHE_ZUERST = re.compile(r"^(?:(?:u\.?s\.?|ai|big|megacap|mega-cap) )*(?:chip(?:maker)?s?|semiconductors?|tech(?:nology)?|ai|megacap|mega-cap|magnificent (?:seven|7)|chip- und \w+|(?:chip|tech|ki)-?)"
                             r"(?: (?:and|&) \w+)?[ -]?(?:stocks?|shares?|giants|aktien|werte)\b.{0,20}\b(?:s[aiu]nk\w*|slump\w*|slid\w*|fall\w*|fell|drop\w*|tumbl\w*|plung\w*|slip\w*|los\w+|retreat\w*|"
                             r"rall\w*|ris\w+|rose|jump\w*|climb\w*|gain\w*|surg\w*|soar\w*|rebound\w*|mixed|lower|higher|down|up|under pressure|unter druck|fallen|steigen|rutschen|brechen|verlieren|legen)\b", re.IGNORECASE)


def _marktbericht(titel: str) -> bool:
    """Erzählt nur, wie die Kurse laufen. Steht in einem Branchenbericht ein neuer Schritt („… as Trump signs …“, „… after US tightens …“), ist es eine Nachricht."""
    return bool(_MARKT_ZUERST.search(titel) or (_BRANCHE_ZUERST.search(titel) and not _schritte(titel, "Exportregeln und Verbote") and not _BESCHLUSS.search(titel)))


def chipregel(titel: str) -> bool:
    """Neue oder gelockerte Exportregeln für Chips: Das trifft zuerst Nvidia, auch wenn kein Firmenname dasteht."""
    return bool(_CHIPREGEL.search(titel)) and (not _MARKTBERICHT.search(titel) or bool(_BESCHLUSS.search(titel) or _schritte(titel, "Exportregeln") - _NUR_BERICHT)) \
        and any(k.muster.search(titel) for k in KLASSEN if k.name.startswith("Exportregeln"))


# Zulieferer und große Kunden: Ihre Zahlen und Pläne bewegen auch die eigenen Aktien – KI-Chips zuerst Nvidia, Speicher zuerst Micron
_BRANCHE = (("NVDA", re.compile(r"\b(?:tsmc|taiwan semiconductor|asml|coreweave|super ?micro|foxconn|hon hai|openai)\b", re.IGNORECASE)),
            ("MU", re.compile(r"\b(?:sk ?hynix|samsung|sandisk|western digital|seagate|kioxia)\b", re.IGNORECASE)))
_BRANCHE_KLASSEN = {"Gewinnwarnung", "Prognose erhöht", "Ausblick besser als erwartet", "Ausblick schlechter als erwartet", "Zahlen schlechter als erwartet", "Zahlen besser als erwartet", "Mehr Absatz",
                    "Weniger Aufträge, Absatz oder Produktion", "Investitionsplan geändert", "Panne, Rückruf oder Hackerangriff"}
_KEIN_CHIP = re.compile(r"\b(?:galaxy|phones?|smartphones?|tvs?|appliances|biologics|life|heavy|c&t|chatgpt|browser|union|strike)\b", re.IGNORECASE)
_DEEPSEEK = re.compile(r"\bdeepseek\b.{0,60}\b(?:launch|releas|unveil|introduc|debut)\w*|\b(?:launch|releas|unveil)\w*\b.{0,40}\bdeepseek\b|\bnew deepseek\b", re.IGNORECASE)


def branche(titel: str) -> tuple[str, Einordnung] | None:
    """„TSMC raises forecast“, „SK Hynix posts record profit“: (Aktie, die das zuerst bewegt, Einordnung). Der Kurs muss es immer bestätigen."""
    if _DEEPSEEK.search(titel):
        return "NVDA", Einordnung("Neues KI-Modell aus China", 2, 0.0, False)
    symbol = next((s for s, muster in _BRANCHE if (m := muster.search(titel)) and m.start() < 60), None)
    if symbol is None or _KEIN_CHIP.search(titel):
        return None
    if zahlen := firmenzahlen.lesen(titel):
        return symbol, Einordnung("Chip-Branche", 2, 0.5 * firmenzahlen.richtung(zahlen), False)
    e = _aus_klassen(titel, KLASSEN)
    if e is None or e.klasse not in _BRANCHE_KLASSEN:
        return None
    stimmung = e.stimmung
    if e.klasse == "Investitionsplan geändert":  # mehr Ausgaben für Chipfabriken und Rechenzentren heißt: Die Nachfrage ist da
        stimmung = 0.7 * (bool(re.search(rf"\b{_HOCH}\b", titel, re.IGNORECASE)) - bool(re.search(rf"\b{_RUNTER}\b", titel, re.IGNORECASE)))
    return symbol, Einordnung("Chip-Branche", 2, max(-0.5, min(0.5, stimmung)), False)


def betroffen(titel: str, watchlist: list[dict]) -> list[dict]:
    """Die Aktien, um die es in einer Schlagzeile geht."""
    if genannt := [a for a in watchlist if nennt(titel, a)]:
        return genannt
    symbol = "NVDA" if chipregel(titel) else (branche(titel) or ("",))[0]
    return [a for a in watchlist if a["symbol"] == symbol]


_KONKURRENZ = re.compile(r"\b(?:tak(?:es?|ing) on|challeng(?:es?|ing)|to rival|rival+ing|compet(?:es?|ing) with|threat to|tak(?:es?|ing) aim at|undercut(?:s|ting)?|"
                         r"alternatives? to|(?:reliance|dependence) on|instead of|replac(?:es?|ing)|overt(?:akes?|aking|ook)|surpass(?:es|ed|ing)?|outs(?:ells?|elling|old)|"
                         r"(?:gain|steal|tak)(?:s|es|ing)?\s+(?:market\s+)?(?:ground|share)\s+(?:on|from)|überholt|greift)\s+"
                         r"((?:(?!(?:for|with|in|at|by|from|as|after|amid|to|on|over|ahead|before|during)\b)[\w'’.&-]+,?(?:\s+|$)){1,6})", re.IGNORECASE)
_AUFGABE = re.compile(r"\b(?:roles?|jobs?|position|duties|responsibilit\w+|tasks?|projects?|trends?|debt|risks?)\b", re.IGNORECASE)  # „takes on expanded leadership role“
# „launches iPhone rival“, „$2.2B deal for Zepbound challenger“
_RIVALE = re.compile(r"\b(?:launch|unveil|introduc|debut|releas|boost|buy|bought|acquir|deal|invest|back|win|won|land|secur|strik|sign|approv|clear)\w*\b(?:[^,;]{0,80}?\s)??"
                     r"((?:[\w'’.&-]+\s+){1,2})(?:challengers?|rivals?|competitors?|killers?|alternatives?)\b", re.IGNORECASE)
_BEHOERDE = re.compile(r"\b(?:court|judge|eu|ftc|doj|sec|regulators?|commission)\b", re.IGNORECASE)
_BEHOERDE_KLAGT = re.compile(r"\b(?:doj|ftc|sec|eu|cfpb|justice department|states?|government|regulators?|prosecutors?|\w*behörde|kommission)\b", re.IGNORECASE)
_BOERSENWERT = re.compile(r"\bvaluable\b|market (?:cap|value)|wertvollste|börsenwert", re.IGNORECASE)  # „Nvidia overtakes Apple as most valuable company“ ist kein Angriff


# „Intel wins major China AI chip commitments as Nvidia falters“, „Nvidia loses ground in China“
_WEIL_SCHWACH = re.compile(r"\b(?:wins?|won|secures?|secured|lands?|landed|snags?|clinch\w*|bags|scores?|gains?|grabs?|takes?)\b.*\b(?:orders?|commitments?|deals?|contracts?|customers?|clients?|share|market|breakthrough|business|sales|approval)\b.*\b(?:as|while|after|amid)\s+((?:[\w'’.&-]+\s+){1,3}?)"
                           r"(?:falters?|stumbles?|struggles?|retreats?|loses|pulls? (?:back|out)|steps? back|(?:is )?shut out|exits?|faces?|halts?|pauses?|wanes?)\b", re.IGNORECASE)
_VERLIERT_BODEN = re.compile(r"((?:[\w'’.&-]+\s+){1,3}?)(?:is |are )?(?:loses?|losing|lost|cedes?|ceding)\s+(?:\w+\s+)?(?:ground|market share|dominance)\b", re.IGNORECASE)


def _verdraengt(titel: str, aktie: dict) -> bool:
    """Ein Konkurrent bekommt, was diese Firma verliert."""
    stelle = _WEIL_SCHWACH.search(titel)
    if stelle and nennt(stelle[1], aktie) and not nennt(titel[:stelle.start(1)], aktie):
        return True
    return any(nennt(x[1], aktie) for x in _VERLIERT_BODEN.finditer(titel))


# „Lawmakers take aim at Netflix's World Cup deal“ ist keine Konkurrenz
_POLITIK_VORN = re.compile(r"\b(?:lawmakers?|senat\w*|congress\w*|democrats?|republicans?|gop|politicians?|governors?|trump|white house|abgeordnete\w*|politiker\w*)\b[^,;:]*$", re.IGNORECASE)


def _gegen(titel: str, aktie: dict) -> str | None:
    """„AbbVie takes on Eli Lilly“: Hier greift ein Konkurrent an – oder die Politik."""
    stelle = _KONKURRENZ.search(titel) or _RIVALE.search(titel)
    if not stelle or _AUFGABE.search(stelle[0]) or _BEHOERDE.search(titel) or _BOERSENWERT.search(titel) or not nennt(stelle[1], aktie) or nennt(titel[:stelle.start(1)], aktie):
        return None
    return "Druck aus der Politik" if _POLITIK_VORN.search(titel[:stelle.start()]) else "Konkurrenz"


# Vor Gericht zählt, wer gewonnen hat: „Court sides with Epic Games in Apple App Store fight“ ist für Apple schlecht, „Judge rules against FTC in Meta case“ für Meta gut
_WER = (r"(?P<wer>(?:(?!(?:for|with|in|at|by|from|as|after|amid|to|on|over|against|of|im|gegen|bei|mit|vor|liable|guilty|must|is|was|are|did|does|has|not|can|cannot|may|\w+n['’]t)\b)"
        r"[\w'’.&$-]+(?:\s+|$|(?=[,;:]))){1,5})")
_RICHTER = r"\b(?:judges?|\w*courts?|jury|jurors?|tribunal|\w*gericht\w*|richter\w*|eugh|bgh)\b[^,;]{0,30}?\s"
_STRAFE = r"(?:fines?|penalt\w+|verdict|judge?ment|ruling|injunction|strafe|urteil|bußgeld)"
_KIPPT = r"(?:overturn|annul|scrap|void|quash|revers|toss|throws? out|slash|reduc|cancel|kippt|reduzier)\w*"
_PROZESS = r"(?:(?!\b(?:contract|order|deal|as|after|while|auftrag)\b)[^,;]){0,50}\b(?:appeals?|(?<!worst )(?<!best )(?<!bear )(?<!bull )case|court|lawsuit|trial|legal|antitrust|ruling|verdict|patent|dismissal|gericht\w*|prozess|klage|rechtsstreit|berufung)\b"
_URTEILT = r"(?:orders?|ordered|forces?|finds?|found|says?|rules?|ruled|holds?|blocks?|bars?|verurteilt|verpflichtet|zwingt)\s+(?:that\s+)?"
_URTEILE = tuple((re.compile(m, re.IGNORECASE), wo, genannt, sonst) for m, wo, genannt, sonst in (
    # (Muster, wo die Firma steht, Folge für die genannte Firma, Folge für die Gegenseite)
    (r"\brul\w+ in (?:its|their|his) favou?r\b", "egal", 1, 1),
    (rf"\b{_KIPPT}\b[^,;]{{0,50}}\bin favou?r of\s+{_WER}", "wer", -1, 1),
    (rf"{_RICHTER}{_KIPPT}\b[^,;]{{0,45}}?\b{_STRAFE}\b(?:\s+(?:against|gegen)\s+{_WER})?", "wer", 1, -1),
    (rf"\b{_STRAFE}\b(?:\s+(?:against|gegen)\s+{_WER})?[^,;]{{0,30}}?\b(?:overturned|annulled|scrapped|reversed|tossed|thrown out|gekippt|aufgehoben)\b", "wer", 1, -1),
    (rf"{_RICHTER}(?:reject\w*|den(?:y|ies|ied)|declin\w+ to hear|turns? (?:down|away)|refus\w+(?: to hear)?)\s+(?P<wer>(?:[\w'’.&-]+\s+){{1,4}}?)"
     r"(?:bid|appeal|request|motion|challenge|attempt|effort|plea|petition)\b", "wer", -1, 1),
    (rf"\b(?:sid(?:es?|ed|ing) with|in favou?r of)\s+{_WER}", "wer", 1, -1),
    (rf"{_RICHTER}(?:backs?|backed|favou?rs?)\s+{_WER}", "wer", 1, -1),
    (rf"\b(?:uphold|confirm|affirm|bestätig)\w*\b[^,;]{{0,45}}?\b{_STRAFE}\b(?:\s+(?:against|gegen)\s+{_WER})?", "wer", -1, 1),
    (rf"\b(?:rul(?:es?|ed|ing)|finds?|found|decid(?:es?|ed)|verdict|judge?ment|injunction|urteil)\s+(?:against|gegen)\s+{_WER}", "wer", -1, 1),
    (rf"\bgibt\s+{_WER}[^,;]{{0,50}}\brecht\b", "wer", 1, -1),
    (rf"{_RICHTER}weist\b[^,;]{{0,40}}\bklagen?\b[^,;]{{0,20}}\bgegen\s+{_WER}", "wer", 1, 0),
    (rf"\b(?:\w*gericht\w*|eugh|bgh)\b[^,;]{{0,25}}?\s{_WER}(?:gewinnt|siegt)\b", "wer", 1, -1),
    (rf"\b(?:\w*gericht\w*|eugh|bgh)\b[^,;]{{0,25}}?\s{_WER}(?:verliert|unterliegt|scheitert)\b", "wer", -1, 1),
    (rf"\b(?:wins?|won|prevails?|gewinnt|siegt)\b{_PROZESS}", "davor", 1, -1),
    (rf"\b(?:loses?|lost|verliert|unterliegt|scheitert)\b{_PROZESS}", "davor", -1, 1),
    (rf"{_RICHTER}clears?\s+{_WER}", "wer", 1, 0),
    (r"\bcleared (?:of|in|by)\b", "davor", 1, 0),
    (rf"{_RICHTER}(?:declin\w+ to|refus\w+ to|won['’]t|will not|does not|doesn['’]t|did not|didn['’]t)\s+(?:order|force|block|ban|bar|halt|stop|hold|fine|punish|require|make|break up)\s+{_WER}", "wer", 1, 0),
    (rf"{_RICHTER}{_URTEILT}{_WER}(?:(?:is|was|are|did|does|has)\s+not|\w+n['’]t|not|can|may)\b(?!['’])", "wer", 1, 0),
    (rf"{_RICHTER}{_URTEILT}{_WER}", "wer", -1, 0),
    (r"\b(?:ordered|forced|required) to\b|\bmust\b|\bfound (?:\w+ )?(?:liable|guilty)\b|\bfound to have\b|\b(?:violated|infring\w+|misled)\b|\bin contempt\b|\bverurteilt\b|\bmuss\b", "davor", -1, 0),
))
_VOR_GERICHT = re.compile(r"\b(?:ordered to pay|legal (?:victory|win|battle|fight|defeat|setback|blow)|judges?|\w*courts?|jury|jurors?|tribunal|appeals?|verdict|(?:law)?suits?|antitrust|trial|ruling|case|\w*gericht\w*|richter\w*|eugh|bgh|prozess|rechtsstreit)\b", re.IGNORECASE)
# „Nvidia asks judge to throw out lawsuit“, „Google to appeal ruling“: Entschieden ist noch nichts
_ANTRAG = re.compile(r"\b(?:asks?|asked|urges?|seeks?|wants?|petitions?|bittet|beantragt)\b[^,;]{0,25}\b(?:judge|court|\w*gericht)\b|"
                     r"\b(?:to|will|may|plans? to|vows? to) appeal\b|\bappeals\s+(?!court|panel|judge)(?:\S+\s+){0,4}(?:ruling|verdict|decision|fine|judge?ment)\b|\blegt\b[^,;]{0,25}\bberufung\b", re.IGNORECASE)
_MILLIONEN, _MILLIARDEN = re.compile(r"\b(?:million|mln|mio|millionen\w*)\b", re.IGNORECASE), re.compile(r"\b(?:billion|bn|mrd|milliarden\w*)\b", re.IGNORECASE)
_SIE_SELBST = re.compile(r"(?:it|its|them|(?:the )?(?:company|firm|konzern)|[\w-]+ (?:giant|maker))\b", re.IGNORECASE)


def _vor_gericht(titel: str, aktie: dict) -> Einordnung | None:
    """Gerichtsurteil: gut oder schlecht für diese Aktie? None = kein Urteil."""
    def partei(teil: str) -> bool:
        return nennt(teil, aktie) or bool(_SIE_SELBST.match(teil)) or (aktie["symbol"] == "TSLA" and "musk" in teil.lower())

    if not _VOR_GERICHT.search(titel):
        return None
    if s := _ANTRAG.search(titel):
        if partei(titel[:s.start()]):
            return Einordnung("Nachricht", 0, 0.0, False)
        return Einordnung("Kartell, Klage oder Ermittlung", 2 if _BEHOERDE_KLAGT.search(titel[:s.start()]) else 1, -0.7, False)
    for muster, wo, genannt, sonst in _URTEILE:
        if not (s := muster.search(titel)):
            continue
        teil = _satzteil(titel, s)
        if wo == "egal" or partei(titel[:s.start()] if wo == "davor" else s["wer"] or teil):
            folge = genannt
        else:
            folge = sonst if nennt(teil, aktie) else 0
        if folge or sonst:   # Gewinnt jemand ganz anderes („Trump wins court ruling on tariffs, Apple gains“), entscheidet der Kurs
            return Einordnung("Gerichtsurteil", 2, 0.7 * folge, False) if folge else Einordnung("Nachricht", 1, 0.0, False)
    return None


def _handelt(titel: str, aktie: dict, klasse: str) -> bool:
    """Steht die Firma vor dem Verb? „X-Energy jumps on Amazon deal“ sagt nichts über den Kurs von Amazon."""
    stellen = [s for k in KLASSEN if k.name == klasse and (s := k.muster.search(titel))]
    return any(nennt(titel[:s.end()], aktie) for s in stellen)


# „Tesla shares slide as BYD beats estimates“: zwei Firmen, zwei Aussagen – für Tesla zählt nur die erste
_TEILER = re.compile(r"[\s,]+(?:even\s+)?(?:as|while|whereas|after|following|amid|despite|because|but|während|nach|nachdem|weil|obwohl|trotz|aber)\s+", re.IGNORECASE)
# Hier handelt die Firma selbst („cuts outlook“) …
_SELBST = {"Gewinnwarnung", "Prognose erhöht", "Ausblick besser als erwartet", "Ausblick schlechter als erwartet", "Zahlen schlechter als erwartet", "Zahlen besser als erwartet", "Zulassung", "Studie oder Zulassung gescheitert",
           "Panne, Rückruf oder Hackerangriff", "Aktienverkauf oder Kapitalerhöhung", "Neue Schulden", "Aktienrückkauf, Split oder Dividende",
           "Genehmigung", "Probleme mit der Bilanz", "Bilanzprobleme gelöst", "Vorläufige Zahlen", "Neue Führung", "Nachfolge an der Spitze", "Preissenkung", "Preiserhöhung", "Mehr Absatz", "Weniger Aufträge, Absatz oder Produktion", "Investitionsplan geändert", "Abgang im Management", "Stellenabbau",
           "Neues Produkt", "Kurs bewegt sich"} | chefs.NAMEN
# … hier urteilt jemand über die Firma, die im selben Satzteil steht („upgrades AMD, cautious on Nvidia“) …
_URTEIL = {"Hochgestuft", "Herabgestuft", "Kursziel erhöht", "Kursziel gesenkt", "Wette auf fallende Kurse", "Großanleger steigt aus"}
_URTEIL_ANDERE = re.compile(r"^[^:]{2,40}:\s|(?i:target|rating|kursziel|\bpt)\b.{0,12}\b(?i:on|for|of|für|von)\s+(?!\$|\d)[A-ZÄÖÜ]")  # „Vistra Energy: BMO hebt Kursziel“, „price target on Vistra“
# … und hier eine Behörde: Das betrifft die Aktie auch, wenn ihr Kurs gerade in die andere Richtung läuft
_BEHOERDLICH = {"Exportregeln und Verbote", "Exportregeln gelockert", "Exportregeln wackeln", "Kartell, Klage oder Ermittlung", "Klage oder Ermittlung vom Tisch", "Gerichtsurteil"}
# „as it cuts outlook“, „after Q3 results miss estimates“, „despite raising forecast“ meint noch dieselbe Firma
_DIESELBE = re.compile(r"(?:its?|they|their|the|this|a|an|company|firm|[\w-]*maker|giant|q[1-4]|[$\d]\S*|first|second|third|fourth|quarter\w*|results?|earnings|eps|profits?|"
                       r"revenues?|sales|demand|outlook|guidance|forecasts?|shares?|stock|deliver\w+|margins?|orders?|strong\w*|weak\w*|solid|record|new|ai|cloud|data|ads?|"
                       r"advertising|iphones?|chips?|services?|subscribers?|holiday|annual|full-year|analysts?|ceo|cfo|chief|chin\w+|u\.?s\.?|global|europ\w+|\w+ing|"
                       r"umsatz|gewinn|absatz|prognose|starke[rs]?|schwache[rs]?|er|sie|es|der|die|das|konzern|fda|ema|eu|regulators?|wall street|report)\b", re.IGNORECASE)


def _stellen(titel: str, klasse: str) -> list[re.Match]:
    return [s for k in KLASSEN if k.name == klasse and (s := k.muster.search(titel))]


def _andere_firma(teil: str, klasse: str) -> bool:
    """Handelt dieser Satzteil von jemand anderem („BYD beats estimates“)? Im Zweifel ja: Dann muss der Kurs es bestätigen.
    „obesity drug trial meets endpoint“ beginnt klein, also ohne Namen: Das ist noch dieselbe Firma."""
    return any((davor := teil[:s.start()].strip()) and not davor[0].islower() and not _DIESELBE.match(davor) for s in _stellen(teil, klasse))


def _satzteil(titel: str, stelle: re.Match) -> str:
    """Der Teil der Schlagzeile zwischen den Kommas, in dem die Stelle steht."""
    davor, danach = re.split(r"[,;]", titel[:stelle.start()])[-1], re.split(r"[,;]", titel[stelle.end():])[0]
    return davor + stelle[0] + danach


def _nicht_gemeint(titel: str, aktie: dict, klasse: str) -> bool:
    """„Super Micro cuts forecast, dragging Nvidia lower“, „upgrades AMD, cautious on Nvidia“: Das Ereignis gehört zu einer anderen Firma."""
    if klasse in _SELBST:
        return not _handelt(titel, aktie, klasse) and _andere_firma(titel, klasse)
    if klasse in _URTEIL:  # „…, downgraded by Jefferies“ gehört dagegen zur Firma davor
        aktiv = [s for s in _stellen(titel, klasse) if not re.match(r"\w+ed\b", s[0])]
        return bool(aktiv) and not any(nennt(_satzteil(titel, s), aktie) for s in aktiv)
    return False


def _eigener_teil(titel: str, aktie: dict) -> tuple[str, list[str]]:
    """(was über diese Aktie gesagt wird, die übrigen Satzteile)"""
    teile = [t for t in _TEILER.split(titel) if t]
    eigen = [t for t in teile if nennt(t, aktie)]
    return " – ".join(eigen), [t for t in teile if t not in eigen]


_KURS_RUHIG = re.compile(r"\b(?:stocks?|shares?|aktien?)\b.{0,20}\b(?:stead(?:y|ies)|flat|(?:little|barely) changed|unchanged|stable|firm|resilient|shrugs? off|holds? up|unverändert|stabil)\b", re.IGNORECASE)
_CHIPFIRMEN = ("NVDA", "AMD", "AVGO", "MU")


def _nur_eigenes(e: Einordnung | None, eigen: str, rest: list[str], titel: str, aktie: dict) -> Einordnung | None:
    """Was über eine andere Firma gesagt wird, zählt nicht für diese Aktie. Reagiert ihr Kurs aber darauf, ist es eine Nachricht wert."""
    mein, wort = _vor_gericht(eigen, aktie) or _aus_klassen(eigen, KLASSEN), bewerte_titel(eigen)
    richtung = (mein.stimmung if mein else 0.0) or wort.stimmung
    if e is None:
        ganz = bewerte_titel(titel)
        stimmung = max(-0.5, min(0.5, wort.stimmung))  # sagt der eigene Teil nichts, entscheidet der Kurs die Richtung
        return Einordnung("Nachricht", 1 if max(abs(wort.stimmung), abs(ganz.stimmung)) >= 0.45 else 0, stimmung, wort.kritisch)
    if mein and mein.klasse == e.klasse:
        return mein
    if mein is None and e.klasse.startswith("Exportregeln") and aktie["symbol"] not in _CHIPFIRMEN and _KURS_RUHIG.search(eigen):
        return Einordnung("Nachricht", 0, 0.0, False)  # „Microsoft stock holds steady as chip stocks sink on export bill“
    if e.klasse in _URTEIL and not _stellen(eigen, e.klasse) and any(_stellen(t, e.klasse) and _URTEIL_ANDERE.search(t) for t in rest):
        return mein or Einordnung("Nachricht", 0, 0.0, wort.kritisch)  # „hebt Kursziel für Vistra nach Deal mit Amazon“: Das Urteil gilt Vistra
    if mein and mein.stimmung and mein.klasse in _BEHOERDLICH:
        return mein  # „China urges firms to avoid Nvidia chips after US lifts ban“: neu ist, was über die Aktie gesagt wird
    if mein is None and e.klasse == "Auftrag oder Partnerschaft" and any(_andere_firma(t, e.klasse) for t in rest):
        return Einordnung("Nachricht", 1, max(-0.5, min(0.5, wort.stimmung)), wort.kritisch)  # „Amazon strikes deal with Instinct after blocking Meta’s Muse“
    if richtung * e.stimmung < 0 and e.klasse in _BEHOERDLICH:
        return Einordnung(e.klasse, e.wirkung, 0.0, e.kritisch)
    if richtung * e.stimmung < 0 or (e.klasse in _SELBST and any(_andere_firma(t, e.klasse) for t in rest)):
        return mein or Einordnung("Nachricht", 1 if e.wirkung >= 2 or abs(wort.stimmung) >= 0.45 else 0, max(-0.5, min(0.5, wort.stimmung)), wort.kritisch)
    return e


# „Nvidia stock falls 3.9% premarket“ ist keine Nachricht: Den Kurs kennt das System selbst, und zwar schneller. Mit Grund („… after …“) zählt es.
_PROZENT_BEWEGT = re.compile(r"\b(?:falls?|fell|drops?|dropped|sinks?|sank|declines?|slides?|slips?|loses?|lost|tumbles?|plunges?|gains?|rises?|rose|jumps?|climbs?|adds?|surges?|soars?|"
                             r"up|down|fällt|steigt|verliert|gewinnt|gibt|legt)\b[^,;]{0,14}?\d(?:[.,]\d+)?\s?(?:%|percent\b|prozent\b)", re.IGNORECASE)
_AKTIENWORT = re.compile(r"\b(?:stocks?|shares?|premarket|pre-market|after-hours|\w*aktien?)\b", re.IGNORECASE)
_KURS_GRUND = re.compile(r"\b(?:after|following|amid|over|because|due to|despite|nach|wegen|weil|trotz|angesichts|während)\b|\bon (?!(?:mon|tues|wednes|thurs|fri)day\b)|"
                         r"\b(?:as|while) (?!(?:[\w'’&]+ ){0,3}(?:stocks?|shares?|markets?|sector|futures|nasdaq|nvidia|broadcom)\b)", re.IGNORECASE)


def _nur_kurs(titel: str, klasse: str) -> bool:
    if klasse not in ("Kurs bewegt sich", "Nachricht") or _KURS_GRUND.search(titel):
        return False
    return bool(_PROZENT_BEWEGT.search(titel) or (klasse == "Kurs bewegt sich" and _AKTIENWORT.search(titel)))


_VERKLAGT_WEN = re.compile(r"^(?P<wer>.*?)\b(?:sues|is suing|verklagt)\s+(?P<wen>.+?)(?=\s+(?:to|over|for|after|alleg\w+|claim\w+|accus\w+|say\w*|in|as|amid|wegen|auf)\b|[,;:]|$)", re.IGNORECASE)
_UNTERSUCHT_SELBST = re.compile(r"\b(?:investigat(?:es?|ing)|probes?|probing|looks? into|looking into)\b", re.IGNORECASE)
_STOERUNG = re.compile(r"\b(?:outages?|issues?|problems?|glitch\w*|sign-in|login|errors?|bugs?|crash\w*|disruptions?|störung\w*)\b", re.IGNORECASE)


_EIGENE_KLAGE = re.compile(r"^(?P<wer>.*?)\s+(?:(?:voluntarily|has|have|will|to|agrees to|quietly|freiwillig)\s+)*(?:dismiss(?:es|ed)?|drops?|dropped|withdr(?:aws?|ew)|abandons?|abandoned|zieht)\s+"
                           r"(?:[\w-]+\s+){0,4}?(?:lawsuit|suit|case|complaint|klage)\s+(?:against|gegen)\s+(?P<wen>.+)$|"
                           r"\b(?:dismiss|toss|reject|throw)\w*\s+(?:out\s+)?(?P<klaeger>[\w .&-]+?)['’]s?\s+(?:[\w-]+\s+){0,3}(?:lawsuit|suit|case|complaint)\s+against\b", re.IGNORECASE)


def _eigene_klage(titel: str, aktie: dict) -> bool:
    """„Google voluntarily dismisses lawsuit against SerpApi“: Google hatte selbst geklagt. Für die Aktie ist damit nichts vom Tisch."""
    if not (x := _EIGENE_KLAGE.search(titel)):
        return False
    return nennt(x["klaeger"], aktie) if x["klaeger"] else nennt(" ".join(x["wer"].split()[-2:]), aktie) and not nennt(x["wen"], aktie)


# Ein Preis, der den Konzern nicht bewegt: Zubehör und kleine Sparten, oder der Bezugspreis von Optionsscheinen
_NEBENSACHE_PREIS = re.compile(r"\b(?:pixel|nest|fitbit|chromecast|chromebooks?|quest|ray-ban|kindle|echo|fire (?:tv|tablets?)|airpods|homepod|surface|(?:exercise|strike|conversion) price)\b", re.IGNORECASE)


def _nur_am_rand(titel: str, aktie: dict) -> Einordnung | None:
    """Klagen und Untersuchungen, die nicht gegen diese Firma gehen."""
    if (x := _VERKLAGT_WEN.search(titel)) and not nennt(x["wen"], aktie):
        return Einordnung("Klage gegen andere", 1, 0.0, False) if nennt(x["wer"], aktie) else Einordnung("Nachricht", 0, 0.0, False)
    if (x := _UNTERSUCHT_SELBST.search(titel)) and nennt(titel[:x.start()], aktie) and not nennt(titel[x.end():], aktie):
        if _STOERUNG.search(titel):  # „Microsoft investigates Teams login issues“
            return Einordnung("Panne, Rückruf oder Hackerangriff", 1, -0.45, False)
        if not _ERMITTLER.search(titel) and not re.search(r"\bunder\b|\bfac(?:es|ing)\b|\bas\b|\bafter\b|\bamid\b", titel[:x.start()], re.IGNORECASE):
            return Einordnung("Nachricht", 0, 0.0, False)
    return None


# Ratingagenturen bewerten, wie sicher eine Firma ihre Schulden zurückzahlt: „S&P cuts Nvidia outlook to negative“ ist keine Gewinnwarnung
_AGENTUR = re.compile(r"\bs&p\b(?!\s?(?:\d|(?:mid|small)[- ]?cap|futures|index|dow\b))|\bmoody['’]?s\b|\bfitch\b|\bdbrs\b|\bratingagentur\w*|\b(?:credit|debt|bond) ratings?\b|\bcredit (?:down|up)grad\w*|\bkredit(?:rating|note)\w*|\bkreditwürdigkeit\b|\bbonität\w*", re.IGNORECASE)
# Eilmeldungen kommen zeilenweise: „S&P: Nvidia faces potential export-control violations“ ist die Begründung zum Urteil, keine neue Exportregel
_AGENTUR_SAGT = re.compile(r"^(?:[\w.& ]{2,25}: ?)?(?:s&p|moody['’]?s|fitch)(?: global)?(?: ratings)?(?::| says\b| sees\b)", re.IGNORECASE)
_NOTE = re.compile(r"\b(?:credit\w*|\w*ratings?|outlook|downgrad\w*|upgrad\w*|junk|investment[- ]grade|bonität\w*|kreditnote|kreditwürdigkeit|ausblick|stuft|\w+stufung)\b|(?-i:\b(?:AAA|AA|BBB|BB|Aaa|(?:Aa|Baa|Ba)[123])\b)", re.IGNORECASE)
_NOTE_BLEIBT = re.compile(r"\b(?:re)?(?:affirm\w*|confirm\w*)\b|\b(?:maintains?|keeps?|holds?|bestätigt|belässt)\b", re.IGNORECASE)
_NOTE_RUNTER = re.compile(r"\b(?:downgrad\w*|cuts?|lower(?:s|ed)?|slash\w*|los(?:es|t)|strip\w*|senkt|gesenkt|verliert|herab\w*|abstufung)\b|\bstuft\b.{0,60}\bab\b", re.IGNORECASE)
_NOTE_HOCH = re.compile(r"\b(?:upgrad\w*|rais(?:es|ed)|lift(?:s|ed)|hebt|angehoben|hochgestuft|hochstufung)\b|\bstuft\b.{0,60}\bhoch\b", re.IGNORECASE)
_AUSBLICK_RUNTER = re.compile(r"\b(?:to|on|auf|watch|creditwatch|outlook|ausblick)\b.{0,20}\bnegativ\w*|\bnegative (?:watch|outlook|implications?)\b|\b(?:review|watch|creditwatch)\b.{0,25}\b(?:downgrad\w*|cut)\b|\bdowngrade (?:watch|review)\b|"
                              r"\b(?:risks?|could|might|may|warns?)\b.{0,40}\b(?:cut|downgrad\w*|lower)\b(?!.*\banalysts?\b)|"
                              r"\b(?:cuts?|lower(?:s|ed)?|senkt)\b.{0,40}\b(?:outlook|ausblick)\b", re.IGNORECASE)
_AUSBLICK_HOCH = re.compile(r"\b(?:to|auf) (?:positiv\w*|stab\w+ from negative)|\bpositive (?:watch|outlook)\b|\breview\b.{0,20}\bupgrade\b|\b(?:raises?|lifts?|hebt)\b.{0,40}\b(?:outlook|ausblick)\b|"
                            r"\b(?:removes?|removed|takes?|off)\b.{0,50}\b(?:watch|creditwatch)\b", re.IGNORECASE)
_NOTE_VON = re.compile(r"\b(?i:downgrades?|cuts?|lowers?|upgrades?|raises?|affirms?|places?|puts?|stuft|senkt)\s+(?!(?:Credit|Rating|Outlook|Ausblick|Debt|To|Its|Unit|Kredit\w*|Bonität\w*|Note|A{1,3}|B{1,3})\b)([A-ZÄÖÜ][\w.&-]*(?:\s[A-ZÄÖÜ][\w.&-]*)?)")


def _kreditnote(titel: str, aktie: dict) -> Einordnung | None:
    """„S&P downgrades Nvidia to 'AA-'; outlook negative“: das Urteil einer Ratingagentur über diese Firma."""
    kopf = re.split(r"[,;] ", titel, maxsplit=1)[0]
    if kopf != titel and nennt(kopf, aktie) and (e := _kreditnote(kopf, aktie)) and e.klasse.endswith("gestuft"):
        return e  # „S&P cuts Nvidia's credit rating, warns of another downgrade“: Das Urteil steht vorn, die Warnung ist Beiwerk
    if not _AGENTUR.search(titel) or not _NOTE.search(titel) or ((x := _NOTE_VON.search(titel)) and not nennt(x[1], aktie)):
        return _agentur_begruendet(titel)
    note_neu = bool(re.search(r"\bdowngrad(?:es?|ed|ing)\b(?! (?:watch|review))|\bupgrad(?:es?|ed|ing)\b|\b\w*rating\b|\b(?:kredit|bonitäts)note\b|\bstuft\b|(?-i:\b(?:AAA|AA|BBB|BB|Aaa|(?:Aa|Baa|Ba)[123])\b)", titel, re.IGNORECASE)) \
        and not _NOTE_BLEIBT.search(titel) and not re.search(r"\b(?:review|watch|creditwatch|warns?|could|may|might)\b|\b(?:risks?|at risk of)\s+(?:a\s+)?(?:\w+\s+)?(?:downgrad|cut|losing)", titel, re.IGNORECASE)
    for runter, note, ausblick in ((True, _NOTE_RUNTER, _AUSBLICK_RUNTER), (False, _NOTE_HOCH, _AUSBLICK_HOCH)):
        if note_neu and note.search(titel) and not (runter and _NOTE_HOCH.search(titel)):
            return Einordnung("Kreditwürdigkeit herabgestuft" if runter else "Kreditwürdigkeit hochgestuft", 2, -_STAERKE[2] if runter else _STAERKE[2], False)
        if ausblick.search(titel) and not (runter and re.search(r"\b(?:remov\w+|takes?|taken|took|off)\b.{0,50}\b(?:watch|creditwatch)\b", titel, re.IGNORECASE)):
            return Einordnung("Kreditwürdigkeit in Gefahr" if runter else "Kreditausblick verbessert", 2, -_STAERKE[2] if runter else _STAERKE[2], False)
    return Einordnung("Nachricht", 0, 0.0, False) if _NOTE_BLEIBT.search(titel) else _agentur_begruendet(titel)


def _agentur_begruendet(titel: str) -> Einordnung | None:
    if not _AGENTUR_SAGT.search(titel):
        return None
    if re.search(r"\b(?:risks?|violations?|investigations?|downside|weak\w*|pressure|concerns?|governance)\b", titel, re.IGNORECASE):
        return Einordnung("Kreditwürdigkeit in Gefahr", 2, -_STAERKE[2], False)
    return Einordnung("Nachricht", 0, 0.0, False)


_GEWICHT = {k.name: k.wirkung for k in KLASSEN} | {"Konkurrenz": 2, "Exportregeln wackeln": 3, "Kreditwürdigkeit herabgestuft": 2, "Kreditwürdigkeit hochgestuft": 2,
                                                   "Kreditwürdigkeit in Gefahr": 2, "Kreditausblick verbessert": 2}
# „JPMorgan rolls out tool to fight fraud“ ist kein Betrugsfall
_SCHUTZ = re.compile(r"\b(?:fight\w*|prevent\w*|detect\w*|combat\w*|protect\w*|stop\w*|tackl\w*|curb\w*|against|warns?|victims?|anti-?)\b.{0,30}\b(?:fraud|betrug)|"
                     r"\bfraud\w*\b.{0,20}\b(?:detection|prevention|protection|tools?|fighting|losses|scams?|victims?)\b", re.IGNORECASE)


def einordnen(m: Meldung, aktie: dict | None) -> Einordnung | None:
    """None = uninteressant. aktie None = Meldung zum Gesamtmarkt."""
    if isinstance(m, trump.Beitrag):
        return _von_trump(m, aktie)
    e = _einordnen(m, aktie)
    if e and aktie and not serioes(m.quelle):
        e.kritisch = False
        if e.wirkung == 1 and _GEWICHT.get(e.klasse, 1) < 2:
            e.wirkung = 0  # Kleinigkeit aus unbekannter Quelle („iMac in Nepal vorgestellt“). Was den Kurs bewegt, steht Minuten später auch bei den großen
    if e and e.kritisch and _SCHUTZ.search(m.titel):
        e.kritisch = False
    if e and aktie and e.wirkung > 1 and e.klasse.startswith("Exportregeln") and (nur := _nur_erzaehlt(m.titel)):
        e.wirkung, e.stimmung = 1, 0.0 if nur == "meinung" else round(max(-_STAERKE[1], min(_STAERKE[1], e.stimmung)), 2)
    return e


def _von_trump(b: trump.Beitrag, aktie: dict | None) -> Einordnung | None:
    """Ein Beitrag über eine Firma zählt nur für sie, alles andere für den ganzen Markt."""
    l = b.lesart
    if l is None or (l.nur_aktie and (aktie is None or aktie["symbol"] not in l.aktien)):
        return None
    return Einordnung(l.klasse, l.wirkung, l.richtung * _STAERKE[l.wirkung], False)


def gemeint(m: Meldung, watchlist: list[dict]) -> list[dict]:
    """Um welche Aktien geht es? Bei „Zölle auf Chips“ von Trump auch ohne Firmennamen."""
    eigene = m.lesart.aktien if isinstance(m, trump.Beitrag) and m.lesart else ()
    return [a for a in watchlist if a["symbol"] in eigene] or betroffen(m.titel, watchlist)


def fuer_alle(m: Meldung) -> Einordnung | None:
    """Was die Schlagzeile für den ganzen Markt bedeutet, egal aus welcher Quelle."""
    x = marktnews.lesen(m.titel)
    return Einordnung(x[0], x[1], x[2] * _STAERKE[x[1]], False) if x else None


def _einordnen(m: Meldung, aktie: dict | None) -> Einordnung | None:
    if aktie and (serioes(m.quelle) or _SCHNELL_MARKT.search(m.quelle)) and (zahlen := firmenzahlen.lesen(m.titel)) and nennt(firmenzahlen.beginn(m.titel), aktie):
        return Einordnung(firmenzahlen.KLASSE, 3, 0.6 * firmenzahlen.richtung(zahlen), False)
    if ist_muell(m.titel, m.quelle):
        return None
    if aktie is None:
        return fuer_alle(m) if _SCHNELL_MARKT.search(m.quelle) else None
    if not nennt(m.titel, aktie) and not (aktie["symbol"] == "NVDA" and (_SCHNELL_MARKT.search(m.quelle) or serioes(m.quelle)) and chipregel(m.titel)):
        b = branche(m.titel) if serioes(m.quelle) and not _VERNEINT.search(m.titel) else None
        return b[1] if b and b[0] == aktie["symbol"] else None
    if _marktbericht(m.titel):  # Der Bericht über den ganzen Markt nennt die Aktie nur als Beispiel
        return None
    if kredit := _kreditnote(m.titel, aktie):
        kredit.wirkung = min(kredit.wirkung, 2 if serioes(m.quelle) else 1)
        return kredit
    if _verdraengt(m.titel, aktie):
        wirkung = 2 if serioes(m.quelle) else 1
        return Einordnung("Konkurrenz", wirkung, -_STAERKE[wirkung], False)
    if gegner := _gegen(m.titel, aktie):
        return Einordnung(gegner, 1, -0.45, False)
    e = _vor_gericht(m.titel, aktie) or _aus_klassen(m.titel, KLASSEN)
    if e and e.klasse == "Kartell, Klage oder Ermittlung" and (rand := _nur_am_rand(m.titel, aktie)):
        return rand
    if e and ((e.klasse == "Klage oder Ermittlung vom Tisch" and _eigene_klage(m.titel, aktie))
              or (e.klasse in ("Preissenkung", "Preiserhöhung") and _NEBENSACHE_PREIS.search(m.titel))):
        return Einordnung("Nachricht", 0, 0.0, False)
    eigen, rest = _eigener_teil(m.titel, aktie)
    if eigen and rest:
        e = _nur_eigenes(e, eigen, rest, m.titel, aktie)
    for trenner in (r"[,;]\s*", r"[,;]\s*|\s+(?:and|und)\s+"):  # „Citi downgrades Nvidia, upgrades AMD“: zwei Urteile, für jede Aktie gilt ihr eigenes
        if e and e.klasse in _URTEIL and not e.stimmung:
            urteil = _aus_klassen(", ".join(t for t in re.split(trenner, m.titel) if nennt(t, aktie)), KLASSEN)
            e = urteil if urteil and urteil.klasse in _URTEIL else e
    if e and e.klasse in ("Kurs bewegt sich", "Neues Produkt") and not _handelt(m.titel, aktie, e.klasse):
        return Einordnung("Nachricht", 0, 0.0, e.kritisch)
    if e and _nicht_gemeint(m.titel, aktie, e.klasse):  # „Burry exits Nvidia position, reopens Palantir short“: Für Palantir zählt der zweite Teil
        teil = ", ".join(t for t in re.split(r"[,;]\s*", m.titel) if nennt(t, aktie))
        e = _aus_klassen(teil, KLASSEN) if teil != m.titel else None
        if e is None or _nicht_gemeint(teil, aktie, e.klasse):
            return Einordnung("Nachricht", 1, 0.0, False)
    if _nur_kurs(m.titel, e.klasse if e else "Nachricht"):
        return None
    if e is None:
        b = bewerte_titel(m.titel)
        return Einordnung("Nachricht", 1 if abs(b.stimmung) >= 0.45 else 0, max(-0.5, min(0.5, b.stimmung)), b.kritisch)
    if e.klasse in _OFFEN and e.stimmung:  # Die Richtung kommt hier nur aus den Wörtern: Es zählen die über diese Aktie
        eigen = " ".join(t for t in re.split(r"[,;]", eigen or m.titel) if nennt(t, aktie))
        e.stimmung = max(-0.5, min(0.5, bewerte_titel(eigen).stimmung)) if eigen else 0.0
    if e.klasse in ("Kartell, Klage oder Ermittlung", "Gerichtsurteil") and _MILLIONEN.search(m.titel) and not _MILLIARDEN.search(m.titel):
        e.wirkung = min(e.wirkung, 1)  # 10 Millionen Strafe bewegen keinen Weltkonzern
    if e.wirkung >= 2 and not serioes(m.quelle):
        e.wirkung = max(1, e.wirkung - 1)  # unbekannte Quelle: Der Kurs muss es bestätigen
    if e.kritisch and serioes(m.quelle) and not _SCHUTZ.search(m.titel):
        e.wirkung = 3
    return e


# „US, China extend trade truce, delaying showdown over chip curbs“: Um das Abkommen geht es zuerst, um die Chips nur am Rand
_HANDEL = {"Handelsabkommen", "Handelsgespräche geplatzt", "Zölle", "Zölle gelockert"}
_HANDEL_ZUERST = re.compile(r"^(?:(?!\b(?:chips?|semiconductors?|export\w*)\b).)*\b(?:tariffs?|trade (?:deal|agreement|pact|truce|framework|accord|talks|negotiations))\b", re.IGNORECASE)


def einordnungen(m: Meldung, watchlist: list[dict], prognosen: dict[str, tuple[str, str]] | None = None) -> list[tuple[dict | None, Einordnung]]:
    """Für welche Aktien ist die Meldung wichtig (None = für den ganzen Markt)? Sammelmeldungen („Apple, Nvidia, Tesla und …“) zählen nicht je Aktie.
    „100 % Zölle auf Chips, Apple ausgenommen“ nennt zwar eine Aktie, trifft aber alle.
    Kurz nach US-Zahlen kommen die Prognosen aus dem Kalender dazu: Dann reicht der nackte Wert."""
    if isinstance(m, trump.Beitrag):  # „100 % Zölle auf Filme“ trifft Netflix und Disney: trotzdem nur eine Meldung
        aktie = next((a for a in gemeint(m, watchlist)), None) if m.lesart and m.lesart.nur_aktie else None
        return [(aktie, e)] if (e := _von_trump(m, aktie)) else []
    if prognosen and _SCHNELL_MARKT.search(m.quelle) and not ist_muell(m.titel, m.quelle) and konjunktur.lesen(m.titel, prognosen):
        return [(None, Einordnung(marktnews.DATEN, 3, 0.0, False))]
    aktien = betroffen(m.titel, watchlist)
    treffer = [(a, e) for a in (aktien if len(aktien) <= 3 else []) if (e := einordnen(m, a)) is not None]
    if not any(e.wirkung for _, e in treffer) and (e := einordnen(m, None)) is not None:
        return [(None, e)]
    if treffer and _HANDEL_ZUERST.search(m.titel) and not any(nennt(m.titel, a) for a in aktien) and (e := fuer_alle(m)) and e.klasse in _HANDEL:
        return [(None, e)] if _SCHNELL_MARKT.search(m.quelle) else []
    return treffer


def zahlenzeilen(titel: str, prognosen: dict[str, tuple[str, str]] | None = None) -> list[firmenzahlen.Zahl]:
    """Konjunktur- oder Quartalszahlen aus einer Schlagzeile, auf Deutsch."""
    return konjunktur.lesen(titel, prognosen) or firmenzahlen.lesen(titel)


def marktrelevant(m: Meldung) -> bool:
    """Meldung einer schnellen Marktquelle, die den ganzen Markt betreffen könnte (für „kurz davor gemeldet“)."""
    if isinstance(m, trump.Beitrag):
        return m.lesart is not None
    return bool(re.search(r"financialjuice|marketfeed|notenbank", m.quelle, re.IGNORECASE)) and not ist_muell(m.titel, m.quelle) \
        and bool(_MARKT_WORTE.search(m.titel))


# ---------------------------------------------------------------- 2. Doppelte Geschichten
_FUELL = set("the and for with from after over into that this its are was has have will says said amid than more der die das und für mit von nach "
             "über aus dem den des ein eine auf bei als ist wird sich stock shares share aktie aktien inc corp company".split())


def _woerter(titel: str) -> set[str]:
    return {w[:7] for w in re.findall(r"[a-zäöüß0-9$%.]{3,}", titel.lower()) if w not in _FUELL}


def aehnlich(a: str, b: str) -> bool:
    x, y = _woerter(a), _woerter(b)
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.6


# Eine Geschichte läuft oft den ganzen Tag weiter. Neu ist sie erst beim nächsten Schritt: „Trump unterschreibt“, „Veto“, „Nvidia stoppt Lieferungen“
_SCHRITTE = tuple((name, re.compile(muster, re.IGNORECASE)) for name, muster in (
    ("beschlossen", r"\b(?:pass(?:es|ed)?|approv\w*|clear(?:s|ed)|back(?:s|ed)|adopt\w*|beschließ\w*|beschlossen|genehmig\w*)\b"),
    # Ankündigung und Vollzug sind zwei Meldungen wert: erst „Trump says he will sign“, dann „Trump signs“
    ("will unterschreiben", r"(?:\b(?:will|shall)|['’]ll|\b(?:vows?|plans?|intends?|agrees?|promises?|ready|trump|president) to)\s+(?:\w+\s+)?sign\b|\bwill\b.{0,30}\bunterschreiben\b"),
    ("unterschrieben", r"\b(?:signs|(?<!be )signed|enacts|enacted|takes? effect|unterschreibt|unterschrieben|unterzeichnet|in kraft)\b"),
    ("Veto überstimmt", r"\boverrid(?:e|es|ing|den)\b|\boverrode\b|\büberstimm\w*"),
    ("Veto möglich", r"\b(?:weigh|consider|mull|float|hint|lean|eye|signal)\w*\b.{0,40}\bveto|\b(?:may|might|could)\s+(?:\w+\s+)?veto\b|\b(?:erwägt|prüft)\b.{0,40}\bveto\b"),
    ("Veto droht", r"(?:\b(?:will|shall|to)|['’]ll)\s+(?:\w+\s+)?veto\b|\bthreat\w*\b.{0,30}\bveto|\bveto threat\b|\bdroht\b.{0,30}\bveto\b"),
    ("kein Veto", _KEIN_VETO.pattern),
    ("unterschreibt nicht", _UNTERSCHREIBT_NICHT.pattern),
    ("wird Gesetz", _WIRD_GESETZ.pattern),
    ("abgelehnt", r"\b(?:vetoe[sd]|vetoing|reject\w*|blocks?|blocked|fails?|failed|strikes? down|ablehn\w*|abgelehnt|lehnt)\b"),
    ("Trump spricht", r"\b(?:trump|white house|weißes haus):|\b(?:trump|white house)\b:?\s+(?:\w+\s+)?(?:says?|warns?|tells?|calls?|signals?|considers?|weighs?|reviews?|slams?|blasts?|praises?|criticiz\w*|questions?|likes?|dislikes?|hints?|meets?|declines?|undecided|"
                      r"non-?committal|s[kc]eptical|casts?|expresses|voices|asked|won['’]t|not|looking|reviewing|i|i['’]m|we|sagt|skeptisch|"
                      r"kündigt|droht|setzt|nimmt|verlängert|ändert|lässt|meldet|bricht|wirft|greift|beruhigt|lobt|erlaubt|nennt|besetzt|feuert|will|spricht|schreibt)\b"),
    ("China handelt", r"\b(?:china|beijing|peking)\b.{0,50}\b(?:bans?|banned|blocks?|blocked|imposes?|imposed|restricts?|launch(?:es|ed)|opens?|orders?|verbietet|verhängt)\b"),
    ("gestoppt", r"\b(?:halts?|halted|stops?|stopped|suspend\w*|paus(?:es|ed)|stoppt|gestoppt|ausgesetzt)\b"),
    ("geeinigt", r"\b(?:agrees?|agreed|reach(?:es|ed)|settl\w*|complet\w*|clos(?:es|ed) deal|einig\w*)\b"),
    ("Antwort", rf"\b{_GEGENMASSNAHME}"),
    ("Firma spricht", r"\b(?:nvidia|amd|broadcom|micron|huang)\b(?:['’]s)?\s+(?:\w+\s+){0,3}?(?:responds?|says?|sees|expects?|comments?|reacts?|calls?|warns?)\b"),
    ("zurückgezogen", r"\b(?:withdraw\w*|scrap\w*|drops? (?:bid|plan|case|suit)|abandon\w*|cancel\w*|walks? away|zurückgezogen)\b"),
))


# „… bill that Congress passed“ und „asked if he will sign“ erzählen nur, worum es geht
_NEBENSATZ = re.compile(r"\b(?:that|which)\s+(?:the\s+)?(?:u\.?s\.?\s+)?(?:congress|house|senate|lawmakers)\s+(?:\w+\s+)?(?:pass|approv|clear)\w*", re.IGNORECASE)
_KEINE_ANTWORT = re.compile(rf"\b(?:daring|dares?|could|may|might|fears?|risks?|whether|könnte\w*)\b.{{0,30}}\b{_GEGENMASSNAHME}|\b{_GEGENMASSNAHME} (?:fears?|worries|concerns?|risks?|threats?)\b", re.IGNORECASE)


def _schritte(titel: str, klasse: str) -> set[str]:
    zahlen = re.findall(r"\d+(?:\.\d+)? ?%", titel) if klasse.startswith("Zölle") else []  # „erhöht Zölle auf 50 %“ ist nach „25 %“ neu
    chef = {x} if (x := chefs.lage(titel)) else set()  # erst „Trump demands Nvidia CEO resign“, dann „Nvidia CEO resigns“
    titel = _NEBENSATZ.sub(" ", _FRAGE_OB.sub(" ", _AUFFORDERUNG.sub(" ", titel)))
    schritte = {name for name, muster in _SCHRITTE if muster.search(titel)}
    if _KEINE_ANTWORT.search(titel):
        schritte.discard("Antwort")  # „curbs daring China to hit back“
    if schritte & {"Veto möglich", "Veto droht", "kein Veto"} and not re.search(r"\bvetoe[sd]\b", titel, re.IGNORECASE):
        schritte.discard("abgelehnt")  # „considers vetoing“ ist noch kein Veto
    if "Veto droht" in schritte and re.search(r"\bveto\b[^.!?]*\?", titel, re.IGNORECASE):
        schritte = schritte - {"Veto droht"} | {"Veto möglich"}
    if len(schritte) > 1:
        schritte.discard("Trump spricht")  # „Trump says he'll veto“ ist dasselbe wie „Trump vows to veto“
    return schritte | chef | {z.replace(" ", "") for z in zahlen}


def wiederholt(titel: str, klasse: str, andere: str) -> bool:
    """Erzählt `titel` nur, was schon in der anderen Schlagzeile stand? „Trump signs chip bill“ klingt fast wie
    „Trump says he will sign chip bill“, ist aber der nächste Schritt."""
    return aehnlich(titel, andere) and not _schritte(titel, klasse) - _schritte(andere, klasse)


_URTEIL_GILT = timedelta(hours=72)
_CHIPS = {"NVDA", "AMD", "AVGO", "MU"}  # Exportregeln treffen alle vier
_KURSBERICHT = re.compile(r"\b(?:falls?|fell|slides?|slid|slips?|slipped|slumps?|drops?|dropped|sinks?|sank|tumbles?|tumbled|plunges?|plunged|declines?|loses?|lost|sell-?off|under pressure|(?:move|head|trade)s? (?:lower|higher)|down \d|up \d|"
                          r"rises?|rose|jumps?|jumped|gains?|surges?|surged|climbs?|climbed|soars?|rebounds?|rall(?:y|ies|ied)|fällt|fallen|verliert|verlieren|rutscht|sinkt|sinken|unter druck|drück\w+|belaste\w*|steigt|steigen|springt|gewinnt|erholt)\b",
                          re.IGNORECASE)


def _neue_note(titel: str) -> str:
    """„lowered to 'AA-'“, „auf A+“ → die neue Note"""
    x = re.search(r"\b(?:to|auf)\s+[\W_]{0,2}(aaa|aa\d?|a\d|bbb|baa\d|bb|ba\d|[ab](?=[+-]))([+-]?)(?!\w)", titel, re.IGNORECASE)
    return (x[1] + x[2]).upper() if x else ""


class NewsGedaechtnis:
    """Merkt sich gesendete Geschichten (steht im Zustand, überlebt also einen Neustart)."""

    def __init__(self, eintraege: list[dict]):
        self.eintraege = eintraege

    def _gleiche(self, symbol: str, klasse: str, jetzt: datetime, minuten: float) -> list[str]:
        return [e["titel"] for e in self.eintraege if e["symbol"] == symbol and e["klasse"] == klasse
                and jetzt - datetime.fromisoformat(e["zeit"]) < timedelta(minutes=minuten)]

    def _agentur_schon(self, titel: str, symbol: str, klasse: str, jetzt: datetime) -> bool:
        """Eine Ratingagentur urteilt höchstens alle paar Tage über eine Firma – alles Weitere erzählt nur davon, auch am nächsten Morgen und nach dem
        Wochenende („Nvidia Just Lost Its AA Credit Rating“ kam 17 Stunden danach). Neu ist eine andere Agentur oder eine andere neue Note."""
        def wer(t: str) -> set[str]:
            return {x for x in ("s&p", "moody", "fitch", "dbrs") if x in t.lower()}
        if not klasse.startswith("Kredit"):
            return False
        for e in self.eintraege:
            alt, alter = e["titel"], jetzt - datetime.fromisoformat(e["zeit"])
            if e["symbol"] != symbol or alter >= _URTEIL_GILT or not _AGENTUR.search(alt) or not _NOTE.search(alt):
                continue
            dieselbe = not wer(titel) or bool(wer(titel) & wer(alt)) or (not wer(alt) and alter < timedelta(hours=12))
            if dieselbe and not (_neue_note(titel) and _neue_note(alt) and _neue_note(titel) != _neue_note(alt)):
                return True
        return False

    def erzaehlt(self, titel: str, symbol: str, klasse: str, jetzt: datetime, minuten: float = 720) -> bool:
        """Kam zu dieser Aktie schon eine Meldung derselben Art, und ist seitdem nichts Neues passiert?
        „AMD falls 7% as export bill passes“ ist nach der Nvidia-Meldung über das Gesetz auch nichts Neues: Dort stand schon, dass es AMD mitbewegt."""
        alte = self._gleiche(symbol, klasse, jetzt, minuten)
        if symbol in _CHIPS and klasse.startswith("Exportregeln") and _KURSBERICHT.search(titel):
            alte += [t for s in _CHIPS - {symbol} for t in self._gleiche(s, klasse, jetzt, minuten)]
        return bool(alte) and not _schritte(titel, klasse) - set().union(*(_schritte(t, klasse) for t in alte))

    def bekannt(self, titel: str, symbol: str, klasse: str, jetzt: datetime, wirkung: int = 1) -> bool:
        if self._agentur_schon(titel, symbol, klasse, jetzt) \
                or any(wiederholt(titel, klasse, e["titel"]) for e in self.eintraege if jetzt - datetime.fromisoformat(e["zeit"]) <= timedelta(hours=18)):
            return True
        # dieselbe Geschichte aus einer anderen Quelle, anders formuliert
        return self.erzaehlt(titel, symbol, klasse, jetzt, 60) if wirkung >= 3 else bool(self._gleiche(symbol, klasse, jetzt, 120))

    def gezeigt(self, titel: str, symbol: str, klasse: str, jetzt: datetime, wirkung: int) -> bool:
        """Für laufende Stände: Stand diese Schlagzeile dort schon, bei großen Themen auch mit anderen Worten?"""
        return any(wiederholt(titel, klasse, e["titel"]) for e in self.eintraege if jetzt - datetime.fromisoformat(e["zeit"]) <= timedelta(hours=18)) \
            or (wirkung >= 3 and self.erzaehlt(titel, symbol, klasse, jetzt)) \
            or self._agentur_schon(titel, symbol, klasse, jetzt)

    def merken(self, titel: str, symbol: str, klasse: str, jetzt: datetime) -> None:
        self.eintraege.append({"titel": titel[:200], "symbol": symbol, "klasse": klasse, "zeit": jetzt.isoformat()})
        self.eintraege[:] = [e for e in self.eintraege[-150:] if jetzt - datetime.fromisoformat(e["zeit"])
                             < (_URTEIL_GILT if _AGENTUR.search(e["titel"]) and _NOTE.search(e["titel"]) else timedelta(hours=18))]


# ---------------------------------------------------------------- 3. Schnelle Quellen
def lies_telegram(text: str, name: str) -> list[Meldung]:
    """Öffentliche Vorschau eines Telegram-Kanals (ohne Konto)."""
    ergebnis = []
    for teil in text.split('<div class="tgme_widget_message_wrap')[1:]:
        inhalt = re.search(r'<div class="tgme_widget_message_text[^>]*>(.*?)</div>', teil, flags=re.S)
        zeit = re.search(r'<time datetime="([^"]+)"', teil)
        post = re.search(r'data-post="([\w/]+)"', teil)
        if not inhalt or not zeit:
            continue
        zeilen = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", inhalt.group(1)))).strip().split("\n")
        zeilen = [z for z in (re.sub(r"\s+", " ", re.sub(r"\s*\|\s*FJ\w*\s*$", "", z)).strip(" *•-–") for z in zeilen) if len(z) >= 15]
        if zeilen:  # die erste Zeile ist die Schlagzeile – außer ein Beitrag enthält mehrere Zahlen untereinander
            zeile = "; ".join(zeilen[:6]) if any(zahlenzeilen(z) for z in zeilen[1:6]) else zeilen[0]
            ergebnis.append(Meldung(_schreibweise(zeile), f"https://t.me/{post.group(1)}" if post else "", name,
                                    datetime.fromisoformat(zeit.group(1)).astimezone(timezone.utc)))
    return ergebnis


_ANHANG = re.compile(r"^(?:Exclusive|EXCLUSIVE|UPDATE \d+|WRAPUP \d+|BREAKING)\s?[-–:]\s?|\s+(?:By|von) (?:Investing\.com|Reuters|Bloomberg)$|\s+[-–] [^()]{2,60}\((?:NASDAQ|NYSE)\w*: ?[\w.]+\)$|\s*\.\.\.$|\s+\$[A-Z]{1,5}(?=\s|$)")


def saeubern(titel: str, watchlist: list[dict] = ()) -> str:
    """„… By Investing.com“ und angehängte Kürzel wie „$META“ weglassen. Steht der Firmenname sonst nirgends, kommt er dazu."""
    kurz = re.sub(r"\s+", " ", _ANHANG.sub("", titel)).strip()
    fehlt = [a["name"] for a in watchlist if re.search(rf"\${re.escape(a['symbol'])}\b", titel) and not nennt(kurz, a)]
    return f"{kurz} ({', '.join(fehlt[:3])})" if fehlt else kurz


def _schreibweise(titel: str) -> str:
    """NUR GROSSBUCHSTABEN sind schwer zu lesen (und verwirren die Suche nach Firmennamen)."""
    buchstaben = [c for c in titel if c.isalpha()]
    if not buchstaben or sum(c.isupper() for c in buchstaben) / len(buchstaben) < 0.8:
        return titel
    gross = {"US", "U.S.", "EU", "UK", "UN", "CEO", "CFO", "AI", "FED", "FOMC", "CPI", "PPI", "PCE", "GDP", "ISM", "FDA", "FTC", "DOJ", "SEC", "ECB",
             "AMD", "IBM", "TSMC", "OPEC", "BPS", "Q1", "Q2", "Q3", "Q4", "EPS", "IPO", "ETF", "NATO", "ESTD", "USD", "EUR", "YOY", "MOM"}
    eigen = {"NVIDIA": "Nvidia", "APPLE": "Apple", "MICROSOFT": "Microsoft", "ALPHABET": "Alphabet", "GOOGLE": "Google", "AMAZON": "Amazon",
             "META": "Meta", "BROADCOM": "Broadcom", "TESLA": "Tesla", "ORACLE": "Oracle", "NETFLIX": "Netflix", "PALANTIR": "Palantir",
             "MICRON": "Micron", "DISNEY": "Disney", "ELI": "Eli", "LILLY": "Lilly", "JPMORGAN": "JPMorgan", "TRUMP": "Trump", "POWELL": "Powell",
             "CHINA": "China", "TAIWAN": "Taiwan", "IRAN": "Iran", "ISRAEL": "Israel", "RUSSIA": "Russia", "UKRAINE": "Ukraine", "JAPAN": "Japan",
             "OPENAI": "OpenAI", "ANTHROPIC": "Anthropic", "INTEL": "Intel", "MUSK": "Musk", "FED'S": "Fed's", "TRUMP'S": "Trump's", "CHINA'S": "China's",
             "JAPAN'S": "Japan's", "HOUSE": "House", "WHITE": "White", "TREASURY": "Treasury", "SENATE": "Senate"}
    worte = []
    for nr, w in enumerate(titel.split(" ")):
        kern = w.strip(".,:;()!?\"'")
        neu = kern if kern in gross or kern.startswith("$") or any(c.isdigit() for c in kern) else eigen.get(kern, kern.lower())
        if nr == 0 and neu:
            neu = neu[0].upper() + neu[1:]
        worte.append(w.replace(kern, neu, 1) if kern else w)
    return " ".join(worte)


def yahoo_aktiennews(symbol: str, anzahl: int = 10) -> list[Meldung]:
    """Neueste Meldungen zu einer Aktie von Yahoo Finance (Reuters, Bloomberg, MT Newswires …), meist mit Bild."""
    import yfinance as yf
    ergebnis = []
    if not (liste := yf.Ticker(symbol).get_news(count=anzahl)):
        raise KeinFeed
    for x in liste:
        c = x.get("content") or x
        titel, zeit = str(c.get("title") or "").strip(), str(c.get("pubDate") or "")
        if not titel or not zeit or c.get("contentType") == "VIDEO":
            continue
        bild = next((r.get("url", "") for r in (c.get("thumbnail") or {}).get("resolutions") or []
                     if 300 <= int(r.get("width") or 0) <= 1400), (c.get("thumbnail") or {}).get("originalUrl") or "")
        link = (c.get("canonicalUrl") or c.get("clickThroughUrl") or {}).get("url") or ""
        kuerzel = {t.get("symbol", "") for t in (c.get("finance") or {}).get("stockTickers") or []}
        try:
            wann = datetime.fromisoformat(zeit.replace("Z", "+00:00"))
        except ValueError:
            continue
        ergebnis.append(Meldung(titel, link, str((c.get("provider") or {}).get("displayName") or "Yahoo Finance"), wann,
                                bild=bild if bild.startswith("https://") else "", kuerzel=kuerzel))
    return ergebnis


@dataclass
class Quelle:
    name: str
    takt: float                                  # Sekunden zwischen zwei Abfragen
    holen: Callable[[], list[Meldung]]
    eilig: float = 0.0                           # Takt, wenn gerade wichtige Zahlen kommen (0 = wie sonst)
    aufsparen: bool = False                      # Antwortet nur alle `takt` Sekunden: vor wichtigen Zahlen nicht mehr fragen, dafür genau dann
    nur_bei: str = ""                            # Nur nach Terminen fragen, in deren Titel dieses Muster steht (Zahlen direkt vom Amt)
    neu: int = 0                                 # so viele neue Meldungen seit dem letzten Termin (nur mit nur_bei)
    faellig: float = 0.0
    zuletzt: float = 0.0
    fehler: int = 0                              # Fehler in Folge
    abgelehnt: bool = False                      # Der letzte Fehler kam von der Quelle selbst (HTTP 429, 403 …), nicht vom Netz
    gut: int = 0                                 # Antworten und Ausfälle seit dem letzten Protokoll (siehe NewsTicker.bericht)
    ausfaelle: dict[str, int] = field(default_factory=dict)
    antwort: tuple[float, list[Meldung]] | None = None

    def aktuell(self, max_alter_s: float = 0) -> list[Meldung]:
        """Die Meldungen der Quelle. Für Überblicke (max_alter_s > 0) reicht eine frische Antwort von eben: Wer zu oft fragt, wird ausgesperrt.
        Fällt die Quelle gerade aus, ist eine Antwort der letzten halben Stunde besser als keine."""
        alter = time.monotonic() - self.antwort[0] if self.antwort else float("inf")
        if alter > max_alter_s and not (max_alter_s and self.fehler and alter < 1800):
            self.antwort = (time.monotonic(), self.holen())
        return [replace(m) for m in self.antwort[1]]


class KeinFeed(Exception):
    """Die Quelle antwortet, aber ohne Meldungen (Sperrseite, Umbau) – das zählt als Ausfall."""


def _fehlername(e: Exception) -> str:
    antwort = getattr(e, "response", None)
    return f"HTTP {antwort.status_code}" if antwort is not None else type(e).__name__


def _wartezeit(e: Exception, takt: float, fehler: int) -> float:
    """Nach einem Fehler länger warten, jedes Mal doppelt so lang. Nennt die Quelle selbst eine Zeit (Retry-After), gilt die."""
    kopf = getattr(getattr(e, "response", None), "headers", None) or {}
    try:
        return min(900.0, max(takt, float(kopf["Retry-After"]) + 1))
    except (KeyError, ValueError, TypeError):
        return min(900.0, takt * 2 ** min(fehler, 6))


def _feed(url: str, name: str, versuche: int = 1) -> Callable[[], list[Meldung]]:
    def holen() -> list[Meldung]:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=8)
        r.raise_for_status()  # ein Fehler muss auffallen: Der Ticker wartet dann länger und protokolliert ihn
        meldungen = parse_rss(r.content, name)
        if not meldungen and not ist_feed(r.content):
            raise KeinFeed
        for m in meldungen:
            m.titel = re.sub(rf"^{re.escape(name)}:\s*", "", m.titel)
        return meldungen

    def mehrmals() -> list[Meldung]:
        for _ in range(versuche - 1):
            try:
                return holen()
            except (requests.RequestException, KeinFeed):
                time.sleep(1)
        return holen()
    return mehrmals


_GROSSE_SEITEN = " OR ".join(f"site:{s}" for s in ("reuters.com", "bloomberg.com", "cnbc.com", "wsj.com", "ft.com", "apnews.com"))


def rueckblick_quellen(aktien: list[dict], stunden: float) -> list[Quelle]:
    """Google News über einen längeren Zeitraum, nur für einen Überblick: Die laufenden Feeds reichen eine Stunde zurück, da fehlt
    mittags schon die Exklusivmeldung vom Morgen. Einmal nur große Redaktionen, einmal alle."""
    return [Quelle(f"Rückblick {a['symbol']} {art}", 300, _feed("https://news.google.com/rss/search?q=" + quote_plus(
                f'{suchbegriff(a)}{zusatz} when:{max(1, round(stunden))}h') + "&hl=en-US&gl=US&ceid=US:en", "Google News", versuche=3))
            for a in aktien for art, zusatz in (("groß", f" ({_GROSSE_SEITEN})"), ("alle", ""))]


def fokus_lage(quellen: list[Quelle], watchlist: list[dict], symbole: list[str], stunden: float, anzahl: int = 5, budget: float = 8,
               jetzt: datetime | None = None, rueckblick: dict[str, Quelle] | None = None) -> list[tuple[str, Meldung, Einordnung]]:
    """Das Wichtigste zu einzelnen Aktien: erst jedes Thema einmal (Chinas Antwort auf ein Gesetz ist ein eigenes), dann höchstens noch ein
    weiterer Schritt dazu. Mehrere Aktien sind abwechselnd dran: Sonst füllt eine mit vielen Meldungen alle Plätze.
    Ohne Bedeutung für den Kurs kommt etwas nur, wenn es sonst nichts gibt.
    rueckblick: merkt sich die Antworten für ein paar Minuten, wenn mehrere Handys nacheinander dieselbe Aktie im Fokus haben."""
    eigene = [q for q in quellen if not q.name.startswith(("Yahoo ", "Google ")) or q.name.split()[1] in symbole]
    if any(q.name.startswith("Google ") for q in eigene):
        gemerkt = {} if rueckblick is None else rueckblick
        eigene += [gemerkt.setdefault(f"{q.name} {round(stunden)}", q) for q in rueckblick_quellen([a for a in watchlist if a["symbol"] in symbole], stunden)]
    lage = [x for x in aktuelle_lage(eigene, watchlist, stunden, 12, budget=budget, jetzt=jetzt, genannt_zuerst=True) if x[0] in symbole]
    themen: dict[tuple, list] = {}
    for x in [x for x in lage if x[2].wirkung] or lage[:2]:
        themen.setdefault((x[0], x[2].klasse, bool(_schritte(x[1].titel, x[2].klasse) & {"China handelt", "Antwort"})), []).append(x)
    je_aktie = [[t[n] for n in (0, 1) for (s, *_), t in themen.items() if s == sym and len(t) > n] for sym in symbole]
    auswahl = [x for runde in zip_longest(*je_aktie) for x in runde if x][:anzahl]
    return sorted(auswahl, key=lambda x: -x[2].wirkung)


def quellen_aus_config(cfg: dict, wunsch: Collection[str] = ()) -> list[Quelle]:
    """Schnelle Quellen aus config.yaml (news → schnelle_quellen) plus Meldungen je Aktie.
    wunsch: Aktien, die jemand auf seinem Handy im Fokus hat. Sie werden öfter gefragt, aber je mehr es sind, desto seltener jede einzelne:
    Wer zu oft fragt, wird ausgesperrt."""
    def telegram(kanal: str, name: str):
        def holen() -> list[Meldung]:
            r = requests.get(f"https://t.me/s/{kanal}", headers={"User-Agent": USER_AGENT}, timeout=8)
            r.raise_for_status()
            if not (meldungen := lies_telegram(r.text, name)):
                raise KeinFeed
            return meldungen
        return holen

    def zugang(q: dict):
        if q.get("trump"):
            return trump.quelle(q)
        return amtlich.QUELLEN[q["amt"]] if q.get("amt") else telegram(q["telegram"], q["name"]) if q.get("telegram") else _feed(q["url"], q["name"])

    n = cfg.get("news") or {}
    ergebnis = [Quelle(f"Telegram {q['telegram']}" if q.get("telegram") else q["name"], float(q.get("sekunden", 45)), zugang(q),
                       eilig=float(q.get("eilig", 0)), aufsparen=bool(q.get("aufsparen")), nur_bei=q.get("nur_bei", ""))
                for q in n.get("schnelle_quellen") or []]
    sp = schwerpunkt(cfg) or {"symbole": []}
    eigene = {k: v * max(1.0, len(wunsch) / 4) for k, v in FOKUS_VORGABE["nachrichten"].items()}
    for a in cfg["watchlist"]:
        oefter = (sp.get("nachrichten") or {}) if a["symbol"] in sp["symbole"] else eigene if a["symbol"] in wunsch else {}  # Aktie des Tages
        takt_yahoo, takt_google = (float({**n, **oefter}.get(f"{name}_sekunden", sonst)) for name, sonst in (("yahoo", 60), ("google", 300)))
        if a.get("region") == "US" and takt_yahoo > 0:
            ergebnis.append(Quelle(f"Yahoo {a['symbol']}", takt_yahoo, lambda s=a["symbol"]: yahoo_aktiennews(s)))
        if takt_google > 0:
            q = quote_plus(f'{suchbegriff(a)} when:1h')
            for sprache in ("hl=de&gl=DE&ceid=DE:de", "hl=en-US&gl=US&ceid=US:en"):
                ergebnis.append(Quelle(f"Google {a['symbol']} {sprache[3:5]}", takt_google,
                                       _feed(f"https://news.google.com/rss/search?q={q}&{sprache}", "Google News")))
    return ergebnis


def aktuelle_lage(quellen: list[Quelle], watchlist: list[dict], stunden: float = 12, je_aktie: int = 2, budget: float = 20,
                  jetzt: datetime | None = None, genannt_zuerst: bool = False) -> list[tuple[str, Meldung, Einordnung]]:
    """Alle schnellen Quellen einmal abfragen: (Symbol oder "_MARKT", Meldung, Einordnung), das Wichtigste zuerst.
    Dieselbe Geschichte steht nur einmal darin (jeder ihrer Schritte zählt einzeln), je Aktie höchstens `je_aktie` Meldungen."""
    jetzt = jetzt or datetime.now(timezone.utc)
    pool = ThreadPoolExecutor(max_workers=12)
    laufend = [pool.submit(q.aktuell, max(90, q.takt)) for q in quellen if not q.nur_bei]  # was der Ticker gerade erst geholt hat, reicht
    wait(laufend, timeout=budget)
    pool.shutdown(wait=False, cancel_futures=True)
    meldungen = [m for f in laufend if f.done() and not f.cancelled() and not f.exception() for m in f.result()
                 if -0.2 <= m.alter_stunden(jetzt) <= stunden]
    treffer = []
    for m in meldungen:
        m.titel = m.merktext if isinstance(m, trump.Beitrag) else saeubern(m.titel, watchlist)
        treffer += [(a["symbol"] if a else "_MARKT", m, e) for a, e in einordnungen(m, watchlist) if a is None or serioes(m.quelle) or e.wirkung >= 3]
    namen = {a["symbol"]: a for a in watchlist} if genannt_zuerst else {}
    treffer.sort(key=lambda x: (x[2].wirkung, serioes(x[1].quelle), x[0] in namen and nennt(x[1].titel, namen[x[0]]), x[1].zeit), reverse=True)
    ergebnis: list[tuple[str, Meldung, Einordnung]] = []
    for symbol, m, e in treffer:
        erzaehlt = {schritt for s, x, y in ergebnis if s == symbol and y.klasse == e.klasse for schritt in {"", *_schritte(x.titel, y.klasse)}}
        gleich = any(wiederholt(m.titel, e.klasse, x.titel) for _, x, _ in ergebnis) or (bool(e.wirkung and erzaehlt) and not _schritte(m.titel, e.klasse) - erzaehlt)
        if not gleich and sum(s == symbol for s, _, _ in ergebnis) < je_aktie:
            ergebnis.append((symbol, m, e))
    return ergebnis


class NewsTicker:
    """Fragt alle Quellen im Hintergrund ab, jede in ihrem Takt. Eine hängende Quelle hält nichts auf."""

    def __init__(self, quellen: list[Quelle], log: Callable[[str], None] = print, uhr=lambda: datetime.now(timezone.utc),
                 max_alter_minuten: float = 45):
        self.quellen, self.log, self._uhr = quellen, log, uhr
        self._max_alter = timedelta(minutes=max_alter_minuten)
        self._sperre = threading.Lock()
        self._gesehen: dict[str, float] = {}
        self._neu: deque[Meldung] = deque(maxlen=500)
        self._letzte: deque[Meldung] = deque(maxlen=400)   # für „mögliche Gründe“ und den Überblick
        self._ende = threading.Event()
        self._faden: threading.Thread | None = None
        self._termin, self._worum = float("-inf"), ""

    def termin(self, sekunden: float, worum: str = "") -> None:
        """In so vielen Sekunden kommen wichtige Zahlen: Ab dann fragen die geeigneten Quellen vier Minuten lang öfter nach."""
        self._termin, self._worum = time.monotonic() + sekunden, worum

    def _dran(self, q: Quelle, jetzt: float) -> bool:
        seit = jetzt - self._termin
        if q.nur_bei:
            themen = set(re.findall(q.nur_bei, self._worum))
            if seit < 0:
                q.neu = 0
            if not themen or not 0 <= seit < 240 or (q.fehler and q.abgelehnt and jetzt < q.faellig):
                return False
            return q.neu < len(themen) and q.zuletzt + q.takt <= jetzt  # bis zu jedem Thema etwas da ist
        if q.aufsparen and -q.takt <= seit < 30:  # zehn Sekunden danach stehen die Zahlen im Feed: Genau dann muss die Antwort klappen
            return seit >= 10 and q.zuletzt < self._termin
        eilig = q.eilig and not (q.fehler and q.abgelehnt) and -5 <= seit < 240
        return q.faellig <= jetzt or bool(eilig and q.zuletzt + q.eilig <= jetzt)

    def takte_anpassen(self, cfg: dict, wunsch: Collection[str] = ()) -> None:
        """Andere Aktien im Fokus: Ihre Quellen ab jetzt öfter fragen, die übrigen wieder wie sonst."""
        neu = {q.name: q.takt for q in quellen_aus_config(cfg, wunsch)}
        for q in self.quellen:
            if (takt := neu.get(q.name, q.takt)) != q.takt:
                q.takt, q.faellig = takt, min(q.faellig, time.monotonic() + takt)

    def merke_gesehen(self, kennungen) -> None:
        with self._sperre:
            self._gesehen.update({k: time.time() for k in kennungen})

    def kennungen(self) -> list[str]:
        """Bereits gesehene Meldungen (für den Zustand, damit nach einem Neustart nichts doppelt kommt)."""
        with self._sperre:
            return sorted(self._gesehen, key=self._gesehen.get)[-1500:]

    def starten(self) -> None:
        if self._faden is None:
            self._verteilen()
            self._faden = threading.Thread(target=self._lauf, name="news", daemon=True)
            self._faden.start()

    def _verteilen(self) -> None:
        """Nicht alles im selben Moment abfragen. Die vielen Google-Feeds kommen von derselben Adresse und lehnen einen Schwung
        gleichzeitiger Anfragen teilweise ab (HTTP 429): Sie verteilen sich über ihren ganzen Takt, die häufigsten zuerst."""
        jetzt = time.monotonic()
        google = sorted((q for q in self.quellen if q.name.startswith("Google ")), key=lambda q: q.takt)
        for i, q in enumerate(q for q in self.quellen if q not in google):
            q.faellig = jetzt + (i % 10) * 0.7
        for takt in {q.takt for q in google}:
            gruppe = [q for q in google if q.takt == takt]
            for i, q in enumerate(gruppe):
                q.faellig = jetzt + 1 + i * takt / len(gruppe)

    def beenden(self) -> None:
        self._ende.set()

    def _lauf(self) -> None:
        with ThreadPoolExecutor(max_workers=10, thread_name_prefix="news") as pool:
            laufend: dict = {}
            naechster_bericht = time.monotonic() + 1800
            while not self._ende.is_set():
                jetzt = time.monotonic()
                if jetzt >= naechster_bericht:
                    naechster_bericht = jetzt + 1800
                    self.log(f"Nachrichtenquellen, letzte 30 Min: {self.bericht()}")
                for q in self.quellen:
                    if id(q) not in laufend and self._dran(q, jetzt):
                        laufend[id(q)] = pool.submit(self.abfragen, q)
                for k in [k for k, f in laufend.items() if f.done()]:
                    laufend.pop(k)
                self._ende.wait(1.0)

    def sofort(self, symbol: str, warten: float = 1.5) -> None:
        """Die Quellen zu einer Aktie jetzt gleich abfragen (nach einem Kurssprung), höchstens kurz darauf warten."""
        quellen = [q for q in self.quellen if q.name.split()[1:2] == [symbol]]
        if not quellen:
            return
        pool = ThreadPoolExecutor(max_workers=len(quellen))
        try:
            wait([pool.submit(self.abfragen, q) for q in quellen], timeout=warten)
        finally:
            pool.shutdown(wait=False)

    def alle_abfragen(self) -> None:
        """Ein Durchgang ohne Hintergrund-Faden (für einzelne Läufe)."""
        with ThreadPoolExecutor(max_workers=10) as pool:
            list(pool.map(self.abfragen, [q for q in self.quellen if not q.nur_bei]))

    def abfragen(self, q: Quelle) -> int:
        q.zuletzt = time.monotonic()
        q.faellig = q.zuletzt + q.takt
        try:
            meldungen = q.aktuell()
            q.fehler, q.gut = 0, q.gut + 1
        except Exception as e:  # jede Quelle kann einmal ausfallen
            grund = _fehlername(e)
            q.fehler, q.ausfaelle[grund] = q.fehler + 1, q.ausfaelle.get(grund, 0) + 1
            q.abgelehnt = getattr(e, "response", None) is not None or isinstance(e, KeinFeed)
            google = q.name.startswith("Google ")  # lehnt einzelne Anfragen zufällig ab: beim ersten Mal nach 30 Sekunden noch einmal fragen
            q.faellig = time.monotonic() + (_wartezeit(e, 15, 1) if google and q.fehler == 1 else _wartezeit(e, q.takt, q.fehler - google))
            if q.fehler in (1, 5):
                self.log(f"News {q.name}: {grund} (Versuch {q.fehler})")
            return 0
        neu = self.aufnehmen(meldungen)
        q.neu += neu
        return neu

    def bericht(self) -> str:
        """Welche Quellen seit dem letzten Bericht ausgefallen sind („FinancialJuice 41 gut, 3× HTTP 429“) – fürs Protokoll."""
        zeilen = []
        for q in self.quellen:
            if q.ausfaelle:
                zeilen.append(f"{q.name} {q.gut} gut, " + ", ".join(f"{n}× {grund}" for grund, n in q.ausfaelle.items()))
            q.gut, q.ausfaelle = 0, {}
        return " · ".join(zeilen) or f"alle {len(self.quellen)} ohne Ausfall"

    def aufnehmen(self, meldungen: list[Meldung]) -> int:
        jetzt, n = self._uhr(), 0
        with self._sperre:
            for m in meldungen:
                if m.id in self._gesehen:
                    continue
                self._gesehen[m.id] = time.time()
                if m.zeit > jetzt + timedelta(minutes=10) or jetzt - m.zeit > self._max_alter:
                    continue  # alte Meldung, die erst jetzt auftaucht: kein Alarm mehr
                self._neu.append(m)
                self._letzte.append(m)
                n += 1
            if len(self._gesehen) > 6000:
                self._gesehen = dict(sorted(self._gesehen.items(), key=lambda x: x[1])[-4000:])
        return n

    def neue(self) -> list[Meldung]:
        with self._sperre:
            ergebnis = sorted(self._neu, key=lambda m: m.zeit)
            self._neu.clear()
        return ergebnis

    def letzte(self, minuten: float = 30) -> list[Meldung]:
        grenze = self._uhr() - timedelta(minutes=minuten)
        with self._sperre:
            return sorted((m for m in self._letzte if m.zeit >= grenze), key=lambda m: m.zeit, reverse=True)
