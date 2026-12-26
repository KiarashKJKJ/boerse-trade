// „Frag die App“: ausgedachte Fragen, sortiert nach dem Thema, das die App darin erkennen soll (siehe REGELN in app/fragen.js).
// Eine Frage je Zeile. Dahinter die Aktien, um die es geht, und was sonst noch verstanden sein muss: Frage | Aktien | {…}
// Versteht die App etwas falsch, gehört die Frage hier hinein: tests/app_fragen.cjs prüft jede einzelne.
const THEMEN = {
  behalten: `
Tesla jetzt verkaufen oder noch behalten? | TSLA
soll ich nvidia behalten | NVDA
Soll ich verkaufen?
Meta raus? | META
soll ich aus tesla raus | TSLA
behalten oder raus
Soll ich drin bleiben
wann soll ich aussteigen
soll ich gewinn mitnehmen
verkaufne oder halten
Soll ich meine Position halten
Hallo, soll ich Meta verkaufen? | META
Wann verkaufe ich Nvidia am besten? | NVDA
Wann kann ich verkaufen
Nvidialong verkaufen? | NVDA | {"r":"LONG"}
Sag mal was ist jetzt mit Meta, soll ich die behalten oder verkaufen | META
Ich hab Nvidia Long drin, was soll ich machen | NVDA
Kann ich jetzt bei Trade Republic verkaufen
Soll ich lieber mitnehmen
Halten oder verkaufen bei Tesla | TSLA
Raus aus Nvidia? | NVDA
Muss ich jetzt verkaufen
Sollte ich lieber raus aus Meta oder drinbleiben | META
Ist es zu spät zum Verkaufen
Kann ich Nvidia über Nacht halten | NVDA
Soll ich über Nacht drin bleiben
Soll ich das Wochenende über halten
Wann ist der beste Zeitpunkt zum Aussteigen
Wie weit kann Nvidia noch fallen bis ich raus bin | NVDA
Verkauf alles
Soll ich meinen Gewinn mitnehmen
Jetzt verkaufen oder warten
Lieber halten oder raus
Raus?
Verkaufen?
Halten?
Ich bin im Plus soll ich raus
Ich habe verkauft
Ich bin raus
Was heißt Gewinn mitnehmen
Verkauft die App automatisch
Kannst du mir mal kurz sagen, ob ich Nvidia jetzt noch behalten soll oder lieber raus gehen soll? | NVDA
Sollte ich mein Broadcom Short jetzt verkaufen oder noch ein bisschen warten | AVGO
Kann ich meinen Schein über das Wochenende behalten
Wie gefährlich ist es, einen Schein über Nacht zu halten
Soll ich vor den Zahlen lieber raus
Welche Aktien soll ich heute im Auge behalten
`,
  aktie: `
Wie findest du Oracle gerade | ORCL
Wie ist es mit Micron, eher Long oder Short? | MU | {"beide":true}
Und was mit APPLE | AAPL
Ich glaube, Palantir wird heute steigen | PLTR | {"zukunft":true}
nvidia long? | NVDA | {"r":"LONG"}
Soll ich Nvidia kaufen? | NVDA
Soll ich bei Apple Short gehen | AAPL | {"r":"SHORT"}
wird nvidia heute steigen | NVDA | {"zukunft":true}
Nvidia oder AMD? | NVDA,AMD
geht tesla noch hoch | TSLA | {"zukunft":true}
Fällt Nvidia? | NVDA
Invidia | NVDA
JP Morgan | JPM
was ist mit jp morgen | JPM
Eli Lilly | LLY
Walt Disney Long | DIS
googel | GOOGL
Alphabet Class A | GOOGL
Mikrosoft | MSFT
Tesler | TSLA
Palantier | PLTR
a m d | AMD
netflicks | NFLX
Micron | MU
MU | MU
orakel | ORCL
amazone | AMZN
Was hältst du von Tesla | TSLA
was meinst du zu amazon | AMZN
Wie sieht es bei Meta aus | META
Ist Nvidia gut | NVDA
Sollte ich in Palantir rein | PLTR
Kaufen oder warten bei AMD | AMD
Ist jetzt ein guter Zeitpunkt für Apple | AAPL
Lohnt sich Nvidia | NVDA
Wie hoch geht Nvidia heute | NVDA | {"zukunft":true}
Zeig mir den Chart von Nvidia | NVDA
Zeig mir Nvidia | NVDA
Meta short? | META | {"r":"SHORT"}
Jetzt Short auf Nvidia? | NVDA | {"r":"SHORT"}
Was macht Apple | AAPL
was läuft bei tesla | TSLA
Was hat Nvidia heute gemacht | NVDA
Wie war Nvidia heute | NVDA
Wie viel ist Nvidia gestiegen | NVDA
Ist Nvidia heute gefallen | NVDA
Wie nah ist Broadcom am Ziel | AVGO
Amazon ist heute auch wichtig | AMZN
Nur noch Apple und Netflix | AAPL,NFLX
Tesla-Position shorten | TSLA
Ist es sinnvoll jetzt noch bei Tesla einzusteigen | TSLA
Ist Long oder Short besser bei Tesla | TSLA
Ab wann lohnt sich Short bei Nvidia | NVDA
Was meinst du, steigt Meta noch | META
Wie viel Prozent ist Apple heute | AAPL
Was ist mit Google | GOOGL
Zu welcher Uhrzeit soll ich Tesla kaufen | TSLA
Nvidia ist im Minus gestartet | NVDA
Wie geht es Apple | AAPL
Meta | META
meta? | META
nvda | NVDA
Nvidia und Meta | NVDA,META
Vergleich Nvidia mit AMD | NVDA,AMD
Was ist besser, Nvidia oder Broadcom | NVDA,AVGO
Ist Nvidia überbewertet | NVDA
Ich will wissen ob sich Tesla heute noch lohnt | TSLA
Gib mir ein Update zu Nvidia | NVDA
Wie schaut es mit Apple aus | AAPL
Wie siehts bei Tesla aus | TSLA
Wie stehts um Microsoft | MSFT
Was geht bei Nvidia | NVDA
Was macht mein Nvidia | NVDA
Wenn Tesla 5 Dollar steigt was habe ich dann | TSLA
Wieviel Prozent muss Nvidia steigen damit ich verdopple | NVDA
Hat Apple was angekündigt | AAPL
Kannst du AMD dazu machen | AMD
Kauf mir Nvidia | NVDA
Was ist mit Eli Lily | LLY
Was macht JP Morgan Chase | JPM
nvdia long oder short | NVDA
aple kaufen? | AAPL
micrsoft | MSFT
Brodcom | AVGO
Tessla short | TSLA
palentir | PLTR
Orracle | ORCL
googl | GOOGL
alphabet a aktie | GOOGL
disny | DIS
Ist der Broadcom Trade noch gut | AVGO
Lohnt sich Broadcom noch | AVGO
Ist Broadcom Short noch aktuell | AVGO
Soll ich bei Broadcom noch rein | AVGO
Soll ich bei Nvidia einsteigen | NVDA
Kann ich jetzt Nvidia Long kaufen | NVDA
Ist Nvidia ein guter Kauf | NVDA
Ist jetzt ein guter Zeitpunkt für Tesla | TSLA
Wird Nvidia heute noch steigen | NVDA
Geht Nvidia noch hoch | NVDA
Wohin geht Tesla heute | TSLA
Was glaubst du macht Apple morgen | AAPL
Wie entwickelt sich Microsoft | MSFT
Deine Meinung zu Palantir | PLTR
Was hältst du von Disney | DIS
Erzähl mir was über Micron | MU
Bei wie viel Dollar ist Meta | META
Wieviel Prozent ist Nvidia im Plus | NVDA
Ist Nvidia im Minus | NVDA
Ist Tesla grün oder rot | TSLA
Wie viel hat Oracle heute verloren | ORCL
Soll ich bei Meta nachkaufen | META
Meta ist gefallen was jetzt | META
Ich weiß nicht, soll ich jetzt noch in Meta einsteigen oder ist es schon zu spät dafür | META
Und was ist mit Microsoft, lohnt sich das noch | MSFT
Wird Nvidia um 15:30 Uhr steigen oder fallen | NVDA
Wie wird Nvidia heute eröffnen | NVDA
Bitte nur kurz: Long oder Short bei AMD? | AMD
AMD long oder lieber short heute? | AMD
Was ist mit AMD und Micron heute | AMD,MU
Vergleich mal Nvidia und Broadcom | NVDA,AVGO
Was ist besser, Apple oder Microsoft | AAPL,MSFT
Welche ist stärker Meta oder Google | META,GOOGL
`,
  signal: `
Ich brauche schnell ein Signal, Long oder Short
Was wäre gleich interessant, wenn die Börse aufmacht
Zeig mir Kaufsignale und Nachrichten |  | {"dazu":"news"}
Was ist gerade Long und was Short
Gibt es ein Kaufsignal?
was soll ich kaufen
Was soll ich jetzt machen
hast du einen tipp
wo soll ich einsteigen
long oder short?
Wann kommt das nächste Signal?
warum kommt kein signal
Welche Aktie soll ich kaufen
Was ist heute interessant
Was ist dein Tipp für heute
Soll ich nachkaufen
Welche ist am nächsten dran
Ist heute ein guter Tag zum Traden
Kann ich heute noch was kaufen
Kommt heute noch ein Signal
Wieso kommen keine Signale
Welche Aktie hat gerade ein Signal
Zeig mir das letzte Signal
Gibt es was zu kaufen
Was würdest du machen
Was empfiehlst du
Gib mir einen Tipp für heute
Welche Aktie wird steigen
Welche Aktie soll ich shorten
Soll ich heute überhaupt traden
Lohnt es sich noch zu warten
Okay was denkst du soll ich heute noch irgendwas kaufen oder lieber warten
Und jetzt
Was nun
Sag mal lohnt sich gerade irgendwas
Gibts was Gutes
Gibt es heute noch eine Chance
Hast du noch einen Trade für mich
Wann kommt das nächste Signal
Wieso kommt kein Signal
Kam heute schon ein Signal
Welche Signale gab es heute
Zeig mir die Signale
Was ist das letzte Signal
Läuft noch ein Trade
Soll ich heute lieber gar nichts machen
Ist heute überhaupt ein guter Tag zum Traden
Welche Aktie hat gerade das größte Potenzial
`,
  markt: `
Glaubst du, der Nasdaq steigt oder fällt nach dem Start |  | {"zukunft":true}
Wie wird der Börsenstart?
Wie steht der Nasdaq?
wie läuft der markt
Wo steht der S&P 500?
was macht die börse
Steigt der Nasdaq morgen?
Wird die Börse morgen steigen |  | {"zukunft":true}
Geht der Nasdaq heute noch runter
Wie war der Tag
Wie steht der Dow
Wie steht die Nasdaq
Nasdaq
S&P
Markt
Wo steht der Nasdaq
Wie steht der S&P 500
Wie sieht der Markt aus
Steigt die Börse heute
Fällt der Markt
Ist der Markt grün
Wird es heute ein guter Tag
Wie wird die Börse morgen
`,
  fokus: `
Augen auf Telsa | TSLA
Fokus auf AMD, Micron und Apple | AMD,MU,AAPL
Wie stelle ich den Fokus ein
Fokus auf Nvidia | NVDA
Nvidia in den Fokus | NVDA
Nimm Meta aus dem Fokus | META
Setz Tesla in den Fokus | TSLA
Welche Aktien habe ich im Fokus
Wie ändere ich meinen Fokus
Meta soll in den Fokus | META
`,
  system: `
Es kam schon länger nichts mehr, ist das normal?
Ich habe heute keinen Bericht bekommen
Läuft das System?
warum kommt nichts
ist die app kaputt
Wie lange läuft das System
Seit einer Stunde ist nichts gekommen, ist das normal
Ist das System online
Ist das System gerade aus
Bist du noch da
Es kommt keine Nachricht mehr
Heute kam noch gar nichts, funktioniert das System überhaupt
`,
  news: `
Ich will mehr Nachrichten sehen
gibt es news
Gibt es Nachrichten zu Nvidia? | NVDA
nachichten
was gibt es neues
Tesla news | TSLA
gibts was neues zu meta | META
Welche Nachrichten gibt es zu Tesla | TSLA
Hat Nvidia schlechte Nachrichten | NVDA
Was sagen die Nachrichten
Letzte News
Top News
Ich will mehr Nachrichten zu Meta | META
Irgendwas Neues
Gibts Neuigkeiten
Irgendwelche News zu Google | GOOGL
Erzähl mir die Nachrichten
Zeig Nachrichten
Was schreibt die Presse über Tesla | TSLA
Wie schnell sind die Nachrichten
Gibt es irgendwelche schlechten Nachrichten zu Tesla heute | TSLA
`,
  kalender: `
Was kommt heute noch? |  | {"wann":"heute"}
Was kommt morgen? |  | {"wann":"morgen"}
was steht diese woche an |  | {"wann":"woche"}
Was kommt nächste Woche? |  | {"wann":"naechste"}
was ist am montag |  | {"wann":"1"}
termine
was ist heute wichtig |  | {"wann":"heute"}
Steht heute was an? |  | {"wann":"heute"}
Was wird heute passieren
Wann kommt die Wochenvorschau
Welcher Tag ist heute
Was passiert am 13. Januar
Was erwartet uns am Montag |  | {"wann":"1"}
Was passiert um 15:30 Uhr |  | {"um":"15:30"}
was ist um halb 4 |  | {"um":"15:30"}
Was kommt morgen um 14:30 |  | {"um":"14:30","wann":"morgen"}
Was kommt am 3. März |  | {"wann":"03-03"}
Was steht am 13.1. an |  | {"wann":"01-13"}
Was könnte um 8 Uhr interessant werden |  | {"um":"08:00"}
Wann ist der nächste Termin
Was steht im Kalender
Was passiert am Mittwoch
Was ist nächsten Freitag
Was passiert um 16 Uhr
Was kommt am 8. Januar
Ist diese Woche was Wichtiges
Was sollte ich diese Woche beachten
Worauf muss ich heute achten
Was muss ich heute wissen
Was gibts heute
Wie sind die Aussichten für morgen
Was erwartet uns morgen
Steht heute noch was an
Kommt heute noch was Wichtiges
Welche Termine gibt es nächste Woche
Was ist am Freitag los
Wann ist der nächste große Termin
Kommt heute noch irgendwas, worauf ich achten muss
Was denkst du, was heute um 15:30 Uhr passiert
Was kommt nächste Woche alles
Was steht am 13. Januar an
Ist im Januar was Wichtiges
`,
  mein: `
Wie steht mein Schein?
wie viel bin ich im plus
bin ich im minus?
Wie läuft mein Trade
Wie viel Geld habe ich gerade
wie läuft es bei mir
wie stehen meine aktien
Wo ist mein Stop
wann ist mein ziel erreicht
Hab ich Gewinn gemacht
Wie weit ist es noch bis zum Ziel
Bin ich noch drin
Zeig mir meine Trades
Was habe ich gekauft
Wie viel ist mein Nvidia Schein wert | NVDA
Wie viel habe ich heute verdient
Wie hoch ist mein Gewinn
Bin ich bei Nvidia noch im grünen Bereich | NVDA
Wie viel Verlust habe ich
Wie viel Minus hab ich mit Meta | META
Hat sich mein Trade gelohnt
Was ist wenn mein Schein auf null geht
Wie viel ist mein Schein wert
Wie stehts um meinen Kauf
Zeig mir meinen Trade
Wie läuft mein Meta Schein | META
Wie viel habe ich mit Meta gemacht | META
Was macht meine Position
Mein Schein ist im Minus was soll ich tun
Warum ist mein Schein im Minus obwohl die Aktie steigt
Warum bin ich gleich nach dem Kauf im Minus
Ist mein Geld sicher
Ich habe 50 Euro mit 100x auf Nvidia gesetzt, wie viel habe ich jetzt | NVDA
`,
  knockout: `
Wann bin ich ausgeknockt?
wie weit ist mein knock out weg
wo ist mein ko bei tesla | TSLA
Wie viel Luft habe ich noch bei Meta | META
Bei welchem Kurs bin ich raus
Wo liegt mein Knockout
Wann ist mein Schein wertlos
Ist mein Schein in Gefahr
Wie viel Luft habe ich noch
Bin ich nah am Knockout
Wie riskant ist ein Knockout mit 100x
Wie groß ist die Gefahr, dass Meta heute meinen Knock-out erreicht | META
Wo liegt mein Knock-out bei Meta | META
Bei wie viel Dollar ist mein Schein wertlos
Wie weit ist mein Knock-out weg
`,
  rechnen: `
Was wäre wenn Nvidia 2% steigt | NVDA | {"menge":0.02}
was wäre wenn tesla um 3 prozent fällt | TSLA | {"menge":-0.03}
Was ist mein Schein wert wenn Nvidia auf 145 steigt | NVDA | {"preis":145}
wie viel bekomme ich wenn meta 1,5 % steigt | META | {"menge":0.015}
was passiert bei 350 mit 100x short apple | AAPL | {"preis":350,"hebel":100,"r":"SHORT"}
Was wäre, wenn Nvidia 1 % steigt? | NVDA | {"menge":0.01}
Wie viel kann ich gewinnen
50 Euro auf Nvidia mit 100x Long, was passiert bei 1% | NVDA | {"hebel":100,"einsatz":50,"menge":0.01,"r":"LONG"}
Nvidia +2% | NVDA | {"menge":0.02}
wenn meta auf 650 geht | META | {"preis":650}
Nvidia 2 % runter | NVDA | {"menge":-0.02}
Was passiert, wenn Nvidia um 15 Prozent fällt | NVDA | {"um":"","menge":-0.15}
Wie viel verliere ich wenn Nvidia 1 Prozent fällt | NVDA
Was kriege ich raus wenn Tesla auf 400 steigt | TSLA
Was macht mein Schein wenn Nvidia 1% runter geht | NVDA
Wie viel sind 50 Euro mit 100x bei 1 Prozent
Rechne mal 100 Euro mit 50x auf Apple bei plus 1 Prozent | AAPL
Was wenn Nvidia 3% crasht | NVDA
Wieviel gewinn mache ich bei 2%
Wie viel würde ich verdienen, wenn Apple heute noch um 2 Prozent steigt | AAPL
Was passiert mit meinem Geld, wenn Meta jetzt um 1 % fällt | META
`,
  warum: `
Warum fällt Nvidia? | NVDA
wieso steigt apple so stark | AAPL
Warum fällt der Markt?
was ist mit tesla los | TSLA
was ist heute los an der börse
Warum ist Meta gefallen? | META
Was ist da los bei Oracle? | ORCL
warum bewegt sich Netflix | NFLX
Woran liegt es dass Nvidia fällt | NVDA
Warum fällt Nvidia um 2 %? | NVDA
Warum war gestern alles rot
Wieso ist der Nasdaq so im Minus
Was ist passiert
Was ist los
Was war heute los
Warum ist Tesla so abgestürzt | TSLA
Warum ist Nvidia heute im Minus | NVDA
Wieso geht Palantir so ab | PLTR
Was ist der Grund warum Apple steigt | AAPL
Weshalb sinkt Oracle | ORCL
Woher kommt der Anstieg bei Broadcom | AVGO
Warum springt Micron | MU
Wieso ist alles rot
Wieso ist der Markt heute so schlecht
Warum steigt grad alles
Was ist passiert mit Nvidia | NVDA
Was war bei Tesla los | TSLA
Gibt es einen Grund für den Absturz von Oracle | ORCL
Wer ist schuld dass Meta fällt | META
Warum antwortest du nicht
Sag mir mal bitte, warum die ganzen Chip-Aktien heute so stark fallen
Was ist denn heute mit Nvidia los, die fällt ja die ganze Zeit | NVDA
Ich verstehe nicht, warum Oracle heute so abgeht | ORCL
Wieso geht Amazon runter obwohl der Markt steigt | AMZN
Hat das einen Grund, dass Netflix so steigt | NFLX
`,
  zahlen: `
Wann kommen Zahlen von Nvidia? | NVDA
wann sind die quartalszahlen von netflix | NFLX
Welche Zahlen kommen als Nächstes?
Wer hat als nächstes Quartalszahlen
earnings meta | META
Welche Zahlen kommen im Januar
Kommen heute noch Zahlen
Wann kommen die Zahlen von Nvidia raus | NVDA
Wie sind die Zahlen von Netflix ausgefallen | NFLX
Waren die Zahlen gut
Wann berichtet Microsoft | MSFT
Wann legt Amazon Zahlen vor | AMZN
Wann sind die Earnings von Google | GOOGL
Welche Termine sind wichtig für Nvidia | NVDA
Kommen morgen wichtige Zahlen
Welche Firmen melden diese Woche
Wer meldet morgen Zahlen
Wann ist Nvidia dran mit Zahlen | NVDA
Hat Nvidia bald Zahlen | NVDA
Netfilx Zahlen | NFLX
Wann kommt Netflix mit den Zahlen | NFLX
Wann hat Apple Earnings | AAPL
Wie waren die Zahlen von Micron | MU
Welche Quartalszahlen kommen als nächstes
Hat JPMorgan schon Zahlen gebracht | JPM
Wie stark springt Netflix nach Zahlen | NFLX
Wann kommen die Zahlen von Nvidia und wie stark springt die Aktie dann meistens | NVDA
`,
  uszahlen: `
Wann kommen die nächsten US-Zahlen?
wann kommt die inflation
Wann ist der nächste Fed Entscheid
wann kommt der arbeitsmarktbericht
Wie war die Inflation heute
wann ist die nächste Zinsentscheidung
Was sind US-Zahlen
Wann ist die nächste Fed Sitzung
wann ist cpi
Was macht die Fed
Senkt die Fed die Zinsen
Wann redet Powell
Wann kommen die Inflationszahlen
Wann senkt die Fed die Zinsen
Wie war die Inflation
Kommen heute US Zahlen
Ich würde gerne wissen, wann die nächsten wichtigen Zahlen aus Amerika kommen
Wann ist der nächste Arbeitsmarktbericht
Waren die Inflationszahlen gut oder schlecht
Wann entscheidet die Fed über die Zinsen
`,
  offen: `
Wann öffnet die Börse?
ist die börse offen
wann macht trade republic auf
Hat die Börse heute auf?
wie lange hat die börse offen
wann schließt die börse
wann gehts los
Hat die Börse an Silvester offen
Wann ist der nächste Feiertag
Wann startet der Handel
ab wann kann ich traden
Kannst du mir sagen wann die Börse aufmacht
Um wie viel Uhr öffnet der Nasdaq
Sind die Börsen am Montag offen
Wann macht Trade Republic zu
Ist am 31. offen
Wann fängt der Handel an
Wie lange dauert es noch bis die Börse startet
Wie lange noch
Ist heute Börse
Ist heute offen
Haben wir heute Feiertag
Warum hat die Börse zu
Bis wann kann ich noch verkaufen
Wie lange hat die Börse heute offen
Hat die Börse am Montag offen
Kann ich am Samstag handeln
Handelt Trade Republic an Silvester
Könntest du mir sagen, wann heute die Börse aufmacht
Ab wann kann ich bei Trade Republic wieder Scheine kaufen
Hat Trade Republic zwischen Weihnachten und Neujahr offen
Ist am 31. Dezember Handel
`,
  kurs: `
Wo steht Nvidia | NVDA
kurs von apple | AAPL
wie hoch ist tesla | TSLA
Was kostet Meta gerade | META
Nvidias Kurs | NVDA
Wie hoch steht Nvidia | NVDA
Nvidia Kurs | NVDA
Preis von Tesla | TSLA
Wie viel kostet eine Apple Aktie | AAPL
`,
  staerkste: `
Welche Aktie ist am stärksten?
was steigt am meisten
Welche Aktie fällt am meisten?
wer ist der größte gewinner
was sind die flops
Was ist die beste Aktie
Welche Aktien sind im Plus
was ist grün
Welche Aktien fallen heute am stärksten
Wer gewinnt gerade
Welche KI Aktie ist am besten
Welche Aktie bewegt sich am meisten
Was läuft gerade am besten
Wer ist heute der Verlierer
Welche sind rot
Die besten Aktien heute
Welche Aktie findest du gerade am besten
Gib mir bitte die drei besten Aktien von heute
Welche von den Aktien ist heute am meisten gefallen
Welche Aktie ist heute am meisten gestiegen
Wo ist gerade am meisten Bewegung drin
Wer steigt heute am stärksten
Was sind die Verlierer des Tages
`,
  gruppe: `
Wie laufen die Chip-Aktien?
was machen die chips
Wie stehen die KI-Aktien
Wie laufen heute die KI-Chips
Sind Tech Aktien im Plus
Wie laufen die großen Tech Werte
`,
  uhr: `
Wann ist Nvidia am wildesten? | NVDA
wann bewegt sich tesla am stärksten | TSLA
wann ist die beste uhrzeit zum traden
Um wie viel Uhr ist es am ruhigsten
wie weit bewegt sich apple normalerweise | AAPL
Wann soll ich am besten kaufen
Wo ist die Börsen-Uhr
Wie stark schwankt Tesla | TSLA
Wie volatil ist Nvidia | NVDA
Wann ist Tesla ruhig | TSLA
Welche Aktie ist am wildesten
Was ist die Börsenuhr
Wann ist Tesla am wildesten | TSLA
Wann bewegt sich Meta am meisten | META
Um wie viel Uhr ist am meisten los
Welche Uhrzeit ist am gefährlichsten
Wann soll ich am besten handeln
Wann ist es ruhig
Wie sehr schwankt Tesla am Tag | TSLA
Wie viel bewegt sich Nvidia normalerweise | NVDA
Was ist die beste Uhrzeit, um Nvidia zu handeln | NVDA
Um welche Uhrzeit bewegt sich Tesla am stärksten | TSLA
`,
  starts: `
Was kommt nach so einem Start bei Meta? | META
Meta ist tiefer gestartet, gehts wieder hoch? | META
erholt sich nvidia wieder | NVDA
Wie oft geht Meta nach so einem Start wieder hoch | META
Wird die Lücke geschlossen bei Apple | AAPL
Wenn Nvidia tiefer startet geht es dann wieder hoch | NVDA
Was passiert wenn Apple mit Gap down aufmacht | AAPL
Erholt sich Tesla wieder | TSLA
Meta ist schwach gestartet | META
Was passiert nach so einem Start
Startet Tesla heute höher oder tiefer | TSLA
`,
  hebel: `
Welcher Hebel ist gefährlich?
ist 100x zu riskant |  | {"hebel":100}
welchen hebel soll ich bei nvidia nehmen | NVDA
wie oft ist ein schein wertlos
100x
Ist der Markt gerade gefährlich
Ist 150x zu viel
Lieber 50x oder 100x
Welcher Hebel für Tesla | TSLA
Wie wahrscheinlich ist es dass alles weg ist
Wie hoch ist das Risiko
Was meinst du mit Hebel
Ist 50x besser als 100x
Wie viel Hebel ist normal
Hebel 100 oder 150 bei Meta | META
Wie schnell bin ich mit 150x weg
Ist 100x zu viel
Welchen Hebel soll ich nehmen
Was ist der höchste Hebel
Welcher Hebel für Nvidia | NVDA
Ist 150x bei Tesla zu riskant | TSLA
Wie hoch ist mein Hebel
`,
  einsatz: `
Wie viel soll ich einsetzen
Soll ich mehr Geld einsetzen
Soll ich 100 Euro setzen
Wie viel Geld soll ich reinstecken
Worin soll ich 50 Euro stecken
Wie viel Geld soll ich nehmen
Reichen 50 Euro
`,
  stimmung: `
Wie ist die Stimmung?
angst oder gier
Was sagt die Stimmung
Ist die Börse nervös
Wie ist die Laune an der Börse
Haben alle Angst
Fear and Greed
Wie steht der Tacho
Was bedeutet Gier bei der Stimmung
Was ist die Stimmungsanzeige
Wie ist gerade die Stimmung am Markt
Sind die Leute gerade eher ängstlich oder gierig
`,
  trump: `
Was hat Trump gesagt?
hat trump was gepostet
Trump
Zölle
Hat Trump was über Zölle gesagt
Was macht Trump gerade
Gibt es neue Zölle
Liegt das an den Zöllen dass Nvidia fällt | NVDA
Hat Trump wieder was geschrieben
Was hat der Trump gemacht
Beeinflusst Trump gerade den Markt
Was hat Trump heute wieder gesagt
`,
  begriff: `
Was ist ein Knock-out?
was heißt short
Was ist ein Hebel
erklär mir spread
Was sind Quartalszahlen?
was ist die fed
was bedeutet long
was ist der nasdaq
Was ist eine ISIN
was ist der vix
Knockout
Was ist Short?
was ist inflation
was ist ein stop loss
Wie funktioniert der Gewinn-Wächter
Was ist ein Hebel von 100x
Was ist der Unterschied zwischen Long und Short
Was ist PCE
Was ist ein Knockout Zertifikat
Was bedeutet Stop
Was heißt KO
Was ist Volatilität
Was ist der S&P 500
Was ist PCE nochmal
Erklär mir wie das mit dem Hebel funktioniert
Was sind Arbeitsmarktdaten
Was ist die Vorbörse
Was ist Vorbörse
Wer ist Jerome Powell
Wie funktioniert Long
Wie funktioniert ein Knockout
Wozu ist der Stop da
Was heißt denn dieses Spread
Was macht der Gewinnwächter
Wie stelle ich den Gewinnwächter ein
Wo finde ich die ISIN
Was bedeutet Short
Was bedeutet KO
Was ist eigentlich ein Derivat
Erklär mir die Inflation
Was ist ein guter Spread
Ich habe eine Frage, was bedeutet eigentlich dieses Knock-out
`,
  ki: `
Bist du eine KI?
Bist du ChatGPT
Bist du ein Mensch
Wer bist du
Wie heißt du
Bist du künstliche Intelligenz
`,
  hilfe: `
Was kannst du?
hilfe
Was kann ich dich fragen
Was kann die App
Wie funktioniert die App
Was soll ich fragen
`,
  bilanz: `
Wie gut sind die Signale?
wie oft stimmen die signale
kann ich den signalen vertrauen
Wie oft gewinnt man
Wo finde ich die Bilanz
Zeig mir die Bilanz
Wie viel Gewinn machen die Signale
Wie oft gewinne ich mit 100x
Kann ich damit Geld verdienen
Verdiene ich damit wirklich Geld
Hat das System bisher Gewinn gemacht
Wie schlägt sich das System
Sind die Tipps gut
Taugen die Signale was
Wie oft haben die Signale diese Woche gestimmt
Haben die letzten Signale funktioniert
Wie viel Prozent der Signale waren richtig
Kann ich mich auf die Signale verlassen
`,
  mitteilungen: `
Wie schalte ich Mitteilungen ein
ich bekomme keine Mitteilungen
Wie schalte ich die Mitteilungen aus
Mein Handy klingelt nicht
Ich kriege keine Push mehr
Wie kann ich die Töne ausmachen
Zu viele Nachrichten
Kann ich weniger Meldungen bekommen
Ich bekomme irgendwie keine Benachrichtigungen mehr
Warum bekomme ich keine Mitteilungen auf meinem Handy
`,
  freunde: `
Wie lade ich Freunde ein?
Wie viele Freunde haben die App
Wie bekomme ich den Link für meine Freunde
Kann mein Freund sehen was ich kaufe
Sehen meine Freunde meine Trades
Wie teile ich die App
Mein Kumpel will die App auch
Wie kriegt mein Freund die App
Sieht mein Kumpel meine Käufe
Wie kann ich meinen Freunden die App schicken
Können meine Freunde sehen, was ich gekauft habe
`,
  live: `
sind die kurse live
Sind die Kurse in Echtzeit
Warum ist der Kurs anders als bei Trade Republic
Ist das in Echtzeit
`,
  handeln: `
Kannst du für mich kaufen
kannst du automatisch handeln
Kann die App für mich handeln
Wird das automatisch verkauft
Kannst du für mich automatisch verkaufen, wenn der Gewinn fällt
`,
  liste: `
Welche Aktien gibt es
Zeig mir alle Aktien
Welche Aktien hast du
Welche Aktien beobachtest du
Kann ich eine Aktie hinzufügen
Gibt es auch deutsche Aktien
`,
  eintragen: `
Ich habe Nvidia Long gekauft | NVDA
wo trage ich meinen kauf ein
DE000TEST017 |  | {"isin":"DE000TEST017"}
Wie trage ich meinen Kauf ein
Wo gebe ich die ISIN ein
Ich habe Nvidia gekauft | NVDA
Ich bin in Tesla long rein | TSLA
Also ich habe jetzt gerade Tesla Long gekauft und wollte fragen, was du davon hältst | TSLA
`,
  anleitung: `
wie kaufe ich einen knock out
Wie kaufe ich bei Trade Republic
Wie geht Short
`,
  hallo: `
hallo
Guten Morgen
Hey
Moin
Servus
Gute Nacht
Tschüss
Guten Abend
Na wie gehts
Hallo wie geht es dir
`,
  danke: `
danke
Okay super
super danke dir
Danke schön
Ok
Cool
Danke für die Hilfe
Vielen Dank
Alles klar danke
Du bist super
Okay
Ok danke dir
`,
  fremd: `
Was ist mit SAP |  | {"fremd":"sap"}
Wie steht Bitcoin
soll ich rheinmetall kaufen
Was macht der DAX
Was kostet Gold
Wie steht Siemens
Infineon
Bitcoin
Was ist mit Coinbase
Soll ich Intel kaufen
Kannst du Infineon hinzufügen
Ich will auch Bitcoin
Warum ist SAP nicht dabei
Soll ich Gold kaufen
Kommt Intel noch dazu
`,
  unklar: `
Wie wird das Wetter morgen?
asdf
Wie alt ist der Papst

Erzähl mir einen Witz
Was hat das mega Metall gemacht
iPhone 18
Ich muss mal googeln
Macron
wie spät ist es
Wer hat dich gemacht
Was bedeutet der runde Knopf
Wetter
Wie viel ist 5 mal 5
Wer wird Weltmeister
Bin ich reich
Mach mal
Los gehts
Was ist die Waage
Ist das hier Zockerei
Du bist dumm
Kannst du mich verstehen
Soll ich nachlegen
Was ist ein Limit
Test
Was ist das hier
Erzähl einen Witz
Wie wird das Wetter
Lass uns reden
`,
  verlust: `
Kann ich mehr als 50€ verlieren
Kann ich mehr als 50 Euro verlieren
Kann ich ins Minus rutschen
`,
  austragen: `
Wie lösche ich einen Kauf
Wie lösche ich meinen Kauf
`,
  lage: `
Wie steht es
Wie stehts
Stand
Update
was geht
Wie ist die Lage
Alles gut?
Wie läufts
`,
  rueckblick: `
Was war gestern los
Wie war die Woche
`,
  kosten: `
Kostet die App was
Kostet das was
Muss ich Steuern zahlen
Was kostet mich die App im Monat
`,
  verloren: `
Scheiße alles weg
Ich hab alles verloren
`,
  quellen: `
Woher kommen die Nachrichten
Woher hast du die Daten
`,
};

/** [[Frage, Thema, „NVDA,AMD“, { menge: 0.02 }] …] */
exports.FRAGEN = Object.entries(THEMEN).flatMap(([was, text]) => text.slice(1, -1).split("\n").map((zeile) => { const [frage, aktien = "", dazu = "{}"] = zeile.split(" | "); return [frage, was, aktien, JSON.parse(dazu)]; }));
