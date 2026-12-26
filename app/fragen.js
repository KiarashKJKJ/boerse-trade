// „Frag die App“, erster Teil: Worum geht es in der Frage? Feste Regeln, keine KI: Was hier nicht vorkommt, versteht die App nicht, und dann sagt sie das.
// Was du eintippst, verlässt dein Handy nicht. Die Antworten stehen in antworten.js, gezeichnet wird in frageblatt.js.
/** Kleine Buchstaben, ohne Umlaute und Satzzeichen: „Fällt Nvidia?“ und „faellt nvidia“ sind dasselbe. Alle Muster unten sind genauso geschrieben. */
export const schreibweise = (text) => ` ${text.toLowerCase().replace(/ß/g, "ss").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/([^aeioquy]|^)([aou])e(?!ll|rst)/g, "$1$2")
  .replace(/(\d)[-–−](?=\d)/g, "$1 ").replace(/[-–−](?=\d)/g, " -").replace(/(\d)\.(?=\d{3}(?!\d))/g, "$1").replace(/(\d),(?=\d)/g, "$1.")
  .replace(/[^a-z0-9%$€.:+-]+/g, " ").replace(/[.:+](?!\d)|-(?!\d)/g, " ").trim().replace(/ +/g, " ")} `;

// So schreiben oder diktieren Leute die Namen. Kleine Tippfehler verzeiht namenSuchen von selbst.
const NAMEN = {
  NVDA: "nvidia nvda invidia envidia nvdia nvida", AAPL: "apple aapl epple aple appel apel", MSFT: "microsoft msft mikrosoft", GOOGL: "google alphabet googl goog", AMZN: "amazon amzn", META: "meta facebook instagram fb metta",
  AVGO: "broadcom avgo brotcom", TSLA: "tesla tsla tesler", ORCL: "oracle orcl orakel", NFLX: "netflix nflx netflicks", AMD: "amd", PLTR: "palantir pltr palantier", MU: "micron mikron", LLY: "lilly lly", JPM: "jpmorgan jpm", DIS: "disney",
};
const ZUSAMMEN = [ // aus mehreren Wörtern eins
  [/ (?:the )?walt disney(?= )/g, " disney"], [/ (?:eli|ely|elli) lill?y(?= )/g, " lilly"], [/ j ?p ?morg[ae]n(?: chase)?(?= )/g, " jpmorgan"], [/ j p m(?= )/g, " jpm"], [/ a m d(?= )/g, " amd"],
  [/ alphabet (?:class )?[abc](?= )/g, " google"], [/ meta platforms(?= )/g, " meta"], [/ broad com(?= )/g, " broadcom"], [/ net flix(?= )/g, " netflix"], [/ s p 500(?= )| s p(?= )/g, " sp500"], [/ knock ?outs?(?= )| k ?o(?= )/g, " knockout"],
];
const ANHANG = /^(.{2,}?)(s|long|short|call|put|aktien?|schein|position|kurs|zahlen|chart)$/; // „metalong“, „nvidias“
const KEINE_AKTIE = new Set(["macron", "willy", "billy"]);
// Häufige Wörter, bei denen sich Tippfehler lohnen: „verkaufne“, „nachichten“
const WOERTER = ["verkaufen", "behalten", "nachrichten", "kaufsignal", "inflation", "quartalszahlen", "stimmung", "kalender", "einsteigen", "aussteigen", "arbeitsmarkt", "mitteilungen", "schwachste", "starkste"];
// Andere bekannte Werte: Dazu sagt die App, dass sie nicht dabei sind
const ANDERE = /\b(dax|bitcoin|btc|ethereum|krypto|gold|silber|ol|oel|sap|infineon|aixtron|axtron|siemens|rheinmetall|bmw|vw|volkswagen|mercedes|porsche|telekom|allianz|bayer|basf|adidas|lufthansa|commerzbank|intel|gamestop|coinbase|paypal|smci|supermicro|arm|asml|tsmc|qualcomm|marvell|salesforce|adobe|nike|boeing|visa|mastercard|walmart|costco|mcdonalds|pfizer|biontech|spacex|openai|byd|alibaba|nio|xiaomi|samsung|microstrategy|robinhood|snowflake|crowdstrike|ibm|cisco)\b/;

/** So viele Tippfehler liegen zwischen zwei Wörtern. Zwei vertauschte Buchstaben zählen als einer. */
function tippfehler(a, b) {
  let davor = [], vorher = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i += 1) {
    const hier = [i];
    for (let j = 1; j <= b.length; j += 1) {
      hier[j] = Math.min(vorher[j] + 1, hier[j - 1] + 1, vorher[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) hier[j] = Math.min(hier[j], davor[j - 2] + 1);
    }
    [davor, vorher] = [vorher, hier];
  }
  return vorher[b.length];
}
const aehnlich = (wort, ziel) => wort.length >= 5 && ziel.length >= 5 && (wort[0] === ziel[0] || wort.length > 6) && tippfehler(wort, ziel) <= (wort.length > 7 ? 2 : 1);

/** Welche Aktien kommen vor? Rückgabe: [Text mit „§“ an Stelle der Namen, Kürzel in der Reihenfolge der Frage]. aktien: [{ s, n } …] aus dem Stand */
function namenSuchen(text, roh, aktien) {
  const kennt = new Map(Object.entries(NAMEN).flatMap(([s, worte]) => worte.split(" ").map((w) => [w, s]))), gefunden = [];
  for (const { s, n } of aktien) for (const w of [s, n]) if (!NAMEN[s]) kennt.set(schreibweise(w).trim(), s);
  const zu = (w) => kennt.get(w) || (/^(?:dis|mu)$/.test(w) && new RegExp(`\\b${w.toUpperCase()}\\b`).test(roh) ? w.toUpperCase() : "") || (w.length > 4 && !KEINE_AKTIE.has(w) && [...kennt].find(([name]) => aehnlich(w, name))?.[1]) || "";
  let t = text;
  for (const [muster, wort] of ZUSAMMEN) t = t.replace(muster, wort);
  t = ` ${t.trim().split(" ").map((w) => {
    const [, vorn, hinten] = ANHANG.exec(w) || [], s = zu(w) || (vorn && kennt.get(vorn)) || "";
    if (!s) return w.length > 6 ? WOERTER.find((x) => x !== w && aehnlich(w, x)) || w : w;
    if (!gefunden.includes(s)) gefunden.push(s);
    return !kennt.has(w) && kennt.get(vorn) && hinten !== "s" ? `§ ${hinten}` : "§";
  }).join(" ")} `;
  return [t, gefunden];
}

const TAG = { montag: 1, dienstag: 2, mittwoch: 3, donnerstag: 4, freitag: 5, samstag: 6, sonntag: 7 };
const MONATE = ["januar", "februar", "marz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember"];
/** „am 13. Januar“ und „am 13.1.“ → „01-13“ */
function datum(t) {
  const wort = new RegExp(` (\\d{1,2}) (${MONATE.join("|")})(?= )`).exec(t), zahl = / (?:am|vom|zum|bis|der|den) (\d{1,2})\.(\d{1,2})(?:\.\d+)?(?= (?!uhr))/.exec(t);
  const [tag, monat] = wort ? [Number(wort[1]), MONATE.indexOf(wort[2]) + 1] : zahl ? [Number(zahl[1]), Number(zahl[2])] : [0, 0];
  return tag > 0 && tag < 32 && monat > 0 && monat < 13 ? `${String(monat).padStart(2, "0")}-${String(tag).padStart(2, "0")}` : "";
}
/** „um 15:30 Uhr“, „um 15 Uhr 30“ und „um halb 4“ → „15:30“ */
function uhrzeit(t) {
  const [, halb, stunde, nach, dahinter] = /\bum (halb )?(\d{1,2})(?:[.:](\d\d))?(?: uhr)?(?: (\d\d)(?= ))?(?![\d.:]| ?(?:%|prozent|€|euro|dollar|punkte))/.exec(t) || [];
  if (!stunde) return "";
  const minute = halb ? "30" : nach || dahinter || "00", um = Number(stunde) - (halb ? 1 : 0), h = um < 8 && !/morgens|nachts|fruh/.test(t) ? um + 12 : um; // „um 4“ meint an der Börse den Nachmittag
  return h >= 0 && h < 24 && minute < 60 ? `${String(h).padStart(2, "0")}:${minute}` : "";
}
/** Um welche Zeit geht es? „heute“, „morgen“, „uebermorgen“, „gestern“, „woche“, „naechste“, „1“ … „7“ (Wochentag), „01-13“ (13. Januar) oder „“ */
function wann(t) {
  if (datum(t)) return datum(t);
  if (/uber ?morgen/.test(t)) return "uebermorgen";
  if (/\bmorgen\b/.test(t) && !/guten morgen|heute morgen/.test(t)) return "morgen";
  if (/\bgestern\b/.test(t)) return "gestern";
  if (/(?:nachste|kommende)[nr]? (?:woche|tage)/.test(t)) return "naechste";
  if (/\bwoche\b|nachsten tagen/.test(t)) return "woche";
  const tag = Object.keys(TAG).find((x) => t.includes(` ${x} `));
  return tag ? String(TAG[tag]) : /\bheute\b|\bjetzt\b|\bgerade\b|\bnoch\b|\bgleich\b|\bnachher\b/.test(t) ? "heute" : "";
}

// Diese Wörter erklärt die App: Muster, das Wort, ein Satz, mehr dazu, wohin
export const BEGRIFFE = [
  [/knockout|ausgeknockt|liquidier/, "Knock-out", "Der Knock-out ist die Grenze, an der dein Schein sofort wertlos wird.", "Bei Long liegt sie unter dem Kurs, bei Short darüber. Berührt die Aktie sie auch nur kurz, ist der ganze Einsatz weg. Je höher der Hebel, desto näher liegt sie."],
  [/\bhebel/, "Hebel", "Der Hebel sagt, wie viel stärker sich dein Schein bewegt als die Aktie.", "Bei 100x macht 1 % Bewegung ungefähr 100 % aus: Dein Einsatz verdoppelt sich, oder er ist weg."],
  [/stop ?loss|\bstop\b|\bstopp\b/, "Stop", "Der Stop ist der Kurs, bei dem du mit Verlust aussteigst.", "So bleibt etwas vom Einsatz übrig, bevor der Knock-out erreicht ist. In Trade Republic kannst du dafür gleich nach dem Kauf eine Stop-Loss-Order anlegen."],
  [/kursziel|\bziel\b/, "Ziel", "Das Ziel ist der Kurs, bei dem du den Gewinn mitnimmst.", "Das System setzt es bei jedem Kaufsignal gleich mit fest."],
  [/\bspread/, "Spread", "Der Spread ist der Unterschied zwischen Kaufpreis und Verkaufspreis.", "Direkt nach dem Kauf bist du deshalb immer erst ein bisschen im Minus. Die App rechnet mit 1,5 %."],
  [/\bshort\b/, "Short", "Short heißt: Du verdienst, wenn die Aktie fällt.", "Steigt sie, verlierst du. Short und Long sind also genau das Gegenteil voneinander."],
  [/\blong\b/, "Long", "Long heißt: Du verdienst, wenn die Aktie steigt.", "Fällt sie, verlierst du. Das Gegenteil davon ist Short."],
  [/vorborse|vorborslich|pre ?market/, "Vorbörse", "In der Vorbörse wird schon vor 15:30 Uhr gehandelt, aber nur wenig.", "Die Kurse zeigen, wie eine Aktie starten könnte. Bis zum Start kann sich das noch drehen."],
  [/nachborse|nachborslich|after ?hours/, "Nachbörse", "In der Nachbörse wird in den USA nach 22 Uhr noch weitergehandelt.", "Viele Quartalszahlen kommen genau dann. Deinen Schein kannst du um die Zeit bei Trade Republic wahrscheinlich nicht verkaufen."],
  [/kerninflation|\bpce\b/, "Kerninflation", "Die Kerninflation sagt, wie stark die Preise steigen, ohne Essen und Energie.", "Auf sie schaut die US-Notenbank am meisten. Steigt sie stärker als erwartet, drückt das meistens die Aktien."],
  [/inflation|\bcpi\b|verbraucherpreis/, "Inflation", "Inflation heißt: Die Preise steigen.", "Steigen sie stärker als erwartet, bleiben die Zinsen länger hoch. Das drückt meistens die Aktien."],
  [/arbeitsmarkt|payroll/, "Arbeitsmarktbericht", "Der Arbeitsmarktbericht sagt, wie viele neue Jobs es in den USA gab.", "Er kommt meistens am ersten Freitag im Monat um 14:30 Uhr. Danach springen oft alle Kurse auf einmal."],
  [/\bfed\b|notenbank|powell/, "Fed", "Die Fed ist die US-Notenbank. Sie bestimmt die Zinsen in den USA.", "Sinken die Zinsen, ist das meistens gut für Aktien. Steigen sie, ist es meistens schlecht."],
  [/quartalszahl|earnings|geschaftszahl/, "Quartalszahlen", "Viermal im Jahr sagt jede Firma, wie viel sie verdient hat.", "Danach springt der Kurs oft weit. Mit hohem Hebel kann ein Schein dann auf einen Schlag wertlos sein."],
  [/nasdaq/, "Nasdaq", "Der Nasdaq ist die US-Börse mit den großen Technikfirmen.", "Meistens ist der Index gemeint: Er zeigt, wie es all diesen Firmen zusammen geht. Nvidia, Apple und viele andere bewegen sich oft mit ihm."],
  [/sp500/, "S&P 500", "Der S&P 500 zeigt, wie es den 500 größten US-Firmen zusammen geht.", "Steigt er, geht es dem ganzen Markt gut."],
  [/\bvix\b|angst ?barometer/, "VIX", "Der VIX zeigt, wie nervös die Börse ist.", "Ist er hoch, rechnen die Profis mit starken Sprüngen. Dann ist ein hoher Hebel besonders gefährlich."],
  [/\bisin\b|\bwkn\b/, "ISIN", "Die ISIN ist die Nummer deines Scheins. Sie hat zwölf Zeichen.", "Du findest sie in Trade Republic auf der Seite des Scheins. Trägst du sie hier bei der Aktie ein, kommen Knock-out und Hebel von selbst."],
  [/derivat|zertifikat|knockout ?schein|\bscheine?\b|optionsschein/, "Schein", "Ein Schein ist eine Wette darauf, ob eine Aktie steigt oder fällt.", "Er bewegt sich viel stärker als die Aktie selbst. Erreicht der Kurs den Knock-out, ist er wertlos."],
  [/\bfokus/, "Fokus", "Zu Aktien in deinem Fokus bekommst du mehr Meldungen.", "Tippe dafür bei der Aktie auf den Stern. Höchstens drei gehen auf einmal, und es gilt nur auf deinem Handy."],
  [/papierdepot/, "Papierdepot", "Im Papierdepot spielt das System seine Signale ohne echtes Geld durch.", "So siehst du ehrlich, was sie gebracht hätten."],
  [/gewinn ?wachter|\bwachter/, "Gewinn-Wächter", "Der Gewinn-Wächter klingelt, wenn dein Gewinn wieder schrumpft.", "Er passt auf jeden Kauf auf, den du in der App einträgst. Wie früh er klingelt, stellst du unter „Mehr“ ein."],
  [/volatil/, "Volatil", "Volatil heißt: Der Kurs springt stark hin und her.", "Je volatiler eine Aktie ist, desto schneller ist ein Schein mit hohem Hebel wertlos."],
  [/\bgap\b|kurslucke/, "Gap", "Ein Gap ist ein Sprung über Nacht.", "Die Aktie startet dann deutlich höher oder tiefer, als sie am Tag davor aufgehört hat."],
  [/ausbruch/, "Ausbruch", "Ausbruch heißt: Der Kurs läuft aus der Spanne der ersten halben Stunde heraus.", "Steigt er darüber, spricht das für Long. Fällt er darunter, spricht das für Short. Darauf wartet das System bei jedem Kaufsignal."],
  [/dividende/, "Dividende", "Eine Dividende ist Geld, das eine Firma ihren Aktionären auszahlt.", "Mit einem Knock-out-Schein bekommst du sie nicht."],
  [/\betf\b/, "ETF", "Ein ETF ist ein Korb aus vielen Aktien, den man wie eine einzelne kaufen kann.", ""],
  [/\bindex\b|indizes/, "Index", "Ein Index fasst viele Aktien zu einer Zahl zusammen.", "Der Nasdaq zeigt die großen Technikfirmen, der S&P 500 die 500 größten US-Firmen."],
];
const ERKLAER = /erklar|\bwozu\b|\bwofur\b|\bwer (?:ist|sind)\b|bedeut|definition|versteh|wie funktioniert |unterschied|was heisst|\bwas (?:ist|sind)(?: denn| eigentlich| genau| nochmal| noch mal| mit| das| die| der| den| dem| ein| eine| einen| einem| so| wort)*(?= )/;

const BEHALTEN = /behalt|\bhalten\b|verkauf|\braus\b|rausgeh|rausnehm|aussteig|ausstieg|drin ?bleib|abstoss|mitnehmen|gewinn sichern|loswerden|position schliess/;
const US = /us zahlen|(?:zahlen|daten) aus (?:amerika|den usa|usa)|amerikanische\w* (?:zahlen|daten)|inflation|\bcpi\b|\bpce\b|verbraucherpreis|arbeitsmarkt|\bjobs?\b|jobdaten|payroll|\bfed\b|notenbank|\bzins|leitzins|powell|wirtschaftsdaten|wirtschaftszahlen|konjunktur|arbeitslos|erzeugerpreis|einzelhandel/;
const WARUM = /\bwarum\b|\bwieso\b|weshalb|weswegen|\bwoher\b|wodurch|\bursache|\bschuld\b|woran l(?:ag|ieg)|\bgrund\b|was ist (?:da |denn |gerade |heute |bei |mit |§ |der borse |dem markt )*(?:los|passiert)|was war (?:da |bei |§ |heute )*los/;
const FOKUS = /\bfokus|augen? auf|im auge|konzentrier|schwerpunkt/;
const ANLEITUNG = /(?:wie|wo) (?:kauf|find|geh|bekomm|komm|mach|hol)\w* .{0,30}(?:schein|knockout|derivat|short|long)/;
const HILFE = /was kannst du(?: alles| so| noch| mir)*(?: machen| beantworten| sagen)? $|was (?:kann|soll|darf) (?:ich|man) (?:dich |hier |alles |so )*fragen|was kann (?:die app|das hier|man (?:hier|damit))|wie (?:funktioniert|geht|benutz\w*|bedien\w*) (?:die app|diese app|das hier|das) $|welche fragen|^ hilfe|hilf mir|wie funktionierst du/;
/** „Wann kommen die Zahlen raus?“, „Was kriege ich raus, wenn …?“: Hier geht es nicht ums Aussteigen. */
const HERAUS = /\b(?:krieg|bekomm|spring|hol)\w* .{0,25}\braus\b|\b(?:kommt|kommen|kam|kamen|sind|gibt|gab) .{0,40}\braus\b/;
const RICHTUNG = /steig|fall|sink|\bhoch\b|\brunter\b|\brauf\b|entwickel/;
/** Von oben nach unten, das erste Muster zählt. Dahinter: 1 = nur mit einer Aktie, 0 = nur ohne. */
const REGELN = [
  ["ki", /bist du (?:eine? |ne |ein echter )?(?:ki|roboter|bot|mensch|echt|chat ?gpt|claude|computer)|chat ?gpt|kunstliche intelligenz|wer bist du|wie heisst du/],
  ["handeln", /(?:kannst|kann) (?:du|die app|das system|ein roboter|ein bot|man).{0,40}(?:fur mich|automatisch|von selbst|alleine?).{0,20}(?:kauf|handel|trad)|automatisch (?:ver)?(?:kauf|handel|trad)|kaufe? .{0,20}fur mich/],
  ["hilfe", HILFE],
  ["mitteilungen", /mitteilung|benachrichtig|\bpush|klingel|\btone?\b|lautlos|(?:weniger|zu viele?) .{0,15}(?:meldung|nachricht)/],
  ["freunde", /\bfreund|kumpel|einlad|\bteil(?:e|en)\b .{0,20}\bapp\b|link .{0,12}(?:schick|teil)|app (?:teilen|schicken|weitergeben)/],
  ["quellen", /(?:woher|\bquellen?\b).{0,30}(?:nachricht|news|meldung|daten|kurse|\binfos?|informationen|\bdas\b|weisst)|welche quellen|wo (?:hast|kriegst|bekommst|nimmst|holst) du .{0,30}\b(?:her|daten|news|nachrichten|infos?)\b/],
  ["live", /\bkurse? .{0,25}(?:anders|falsch|abweich|stimmt? nicht|stimmen nicht)|anders als (?:bei|in|auf) |(?:kurse?|preise?|daten)\b.{0,20}(?:\blive\b|aktuell|verzogert|echtzeit)|(?:live|aktuelle|echte) ?(?:kurse|preise|daten)|verzogerung|echtzeit/],
  ["fokus", FOKUS, 1],
  ["austragen", /(?:losch|entfern|austrag|beend)\w* .{0,40}(?:kauf|position|trade|schein|eintrag)|(?:kauf|position|trade|schein|eintrag)\w* .{0,30}(?:losch|entfern|austrag|beend)/],
  ["verloren", /^(?!.*(?:wahrscheinlich|\bwann\b|wie oft|wie schnell|\bkann\b)).*(?:(?:alles|geld|einsatz|\d+ ?(?:€|euro)) .{0,15}(?:verlor|verzockt|\bweg\b|futsch)|\bich\b .{0,30}(?:verloren|verzockt)|(?:position|schein|kauf|trade|\u00a7)\w* (?:wurde|ist|war) .{0,15}(?:ausgeknockt|liquidiert|wertlos|weg) $|\bscheisse|\bmist $|verdammt)/],
  ["verlust", /mehr als .{0,30}verlier|nachschuss|schulden|(?:kann|konnte) (?:ich|man) .{0,20}ins minus|(?:kann|konnte) ich .{0,30}(?:alles |ganz\w* )?verlier|totalverlust/],
  ["kosten", /kostet (?:die app|das|es|dich|mich)\b|gratis|kostenlos|umsonst|steuer/],
  ["anleitung", /wie (?:kauf|verkauf)\w* (?:ich|man)|wie geht .{0,15}(?:kauf|verkauf)/, 0],
  ["behalten", BEHALTEN],
  ["mein", /\bbin ich .{0,20}\bdrin\b|\bbin ich .{0,30}(?:\bgrun|\broten)|was hab\w* ich .{0,20}(?:gekauft|offen|laufen|drin)|welche (?:scheine|aktien|positionen|trades|kaufe) hab\w* ich(?!.*fokus)|\bhab\w* ich .{0,20}(?:gewinn|verlust|verdient|plus|minus)|bis (?:zum|zu meinem) (?:ziel|stop)/],
  ["eintragen", /eintrag|eingeb|\b(?:trag|geb|gib|tipp)\w* .{0,40}\bein $|\bhabe? .{0,40}(?:gekauft|geholt)|\bbin .{0,40}(?:eingestiegen|reingegangen|\bdrin\b|\brein\b)/],
  ["mein", /\bmein(?:e[nmrs]?)?\b.{0,30}(?:schein|position|trade|kauf|gewinn|verlust|depot|stand\b|plus|minus|aktien|\bziel|\bstop)|wie (?:steh|lieg)e? ich|(?:bin|lieg|steh)e? ich.{0,30}(?:plus|minus|gewinn|verlust)|wie ?viel (?:geld |euro |gewinn |verlust |plus |minus |prozent )?(?:hab|bin|verdien|mach|lieg|steh)e? ich|wie lauft (?:mein|es bei mir)|mein geld/],
  ["signal", /\bwarten\b|^ und (?:jetzt|nun) $|lohnt (?:sich|es) .{0,20}(?:\bwas\b|irgendwas|etwas|heute|gerade|jetzt|noch)|was gutes|soll\w* ich .{0,30}(?:nichts|nix|etwas|irgendwas|\bwas) .{0,12}(?:mach|\btun\b|kauf)|poten[tz]ial/, 0],
  ["bilanz", /signal\w* .{0,20}(?:gewinn|gewonnen|verdien|bring|gebracht)|(?:gewinn|verdien\w*|bring\w*) .{0,25}signal|wie gut (?:sind|ist|lauf)|treffer|\bbilanz|geld verdien|verdien\w* .{0,30}\bgeld\b|(?:system|app|roboter) .{0,20}(?:gewinn|verdien|gebracht)|schlagt sich|\btaug|(?:tipps?|signale?) .{0,12}(?:\bgut\b|schlecht|\bwas $)|erfolgreich|erfolgsquote|lohnt (?:sich|es)|bringt (?:das|es|mir|die)|verlasslich|zuverlassig|vertrau|\btrauen|gewinnchance|wie oft .{0,45}(?:stimm|richtig|gewinn|treff|recht)|signale? .{0,25}(?:funktioniert|gestimmt|geklappt|richtig|falsch|getroffen|verlassen)|papierdepot/, 0],
  ["signal", /signal|interessant|was (?:soll|sollte|kann|konnte|wurde|wurdest) (?:ich|du) .{0,30}(?:kauf|nehm|trad|mach|tun\b)|was (?:jetzt|nun) $|long oder short|short oder long|was .{0,12}kaufen|nachkauf|nachsten dran|kurz davor/, 0],
  ["warum", WARUM],
  ["trump", /trump|truth social|\bzoll/],
  ["uszahlen", US],
  ["zahlen", /quartal|earnings|geschaftszahl|\bzahlen\b|\bergebnisse?\b|\bberichtet\b|berichtssaison|(?:firm\w*|unternehmen|\bwer\b) .{0,15}(?:meldet|melden|berichten)/],
  ["zahlen", /termin|kalender/, 1],
  ["uhr", /borsen ?uhr|schwank|(?:wann|uhrzeit|welcher? zeit|um wie ?viel uhr).{0,60}(?:wild|stark|bewegt|gefahrlich|ruhig|handeln|traden|am besten|beste|am meisten)|beste (?:uhr)?zeit|wie (?:weit|viel|stark) (?:bewegt|geht)|wildeste/],
  ["uhr", /volatil/, 1],
  ["starts", /\blucke|\bgap\b/, 1],
  ["starts", /(?:nach|bei) (?:so )?(?:einem |einer )?(?:solche[nmr]? |diesem )?(?:start|eroffnung)|(?:start|eroffn)\w* .{0,30}(?:tiefer|hoher|schwach|stark)|(?:tiefer|hoher|schwach|stark)\w* .{0,12}(?:gestartet|start|eroffn)|erhol|wieder hoch/],
  ["stimmung", /stimmung|\blaune|\btacho|\bangst|\bgier|\bfear|\bgreed|nervos|panik/],
  ["einsatz", /wie ?viel (?:geld |euro |€ )?(?:soll|sollte|kann|muss|setz|einsetz|investier)|\beinsatz|einsetzen/],
  ["einsatz", /(?:soll|sollte|kann) ich .{0,15}\d+ ?(?:€|euro)|\d+ ?(?:€|euro) .{0,15}(?:setz|investier|nehm|reinsteck|\breich|genug|zu ?(?:viel|wenig))|\breich\w* .{0,15}\d+ ?(?:€|euro)/, 0],
  ["hebel", /hebel|riskant|risiko|gefahrlich|wertlos|wahrscheinlich .{0,40}(?:\bweg\b|verlier)|(?:wie oft|wie schnell|wann) .{0,20}alles weg|\b\d{2,3} ?x\b/],
  ["liste", /welche aktien .{0,30}(?:gibt|beobacht|hast|kennst|schaust|dabei|verfolg)|aktien? .{0,20}(?:dazu|hinzu|erganz)|(?:alle|andere|mehr|deutsche|europaische) aktien|aktienliste/],
  ["anleitung", ANLEITUNG],
  ["signal", /einsteig|einstieg|\bkaufen\b|\btipps?\b|empf[ei]\w*hl|\bshorten\b|welche\w* aktien? .{0,12}(?:wird|werden|soll|konnte)|\btraden?\b|chance|gute (?:aktie|gelegenheit)|\blong\b|\bshort\b/, 0],
  ["staerkste", /(?:welche|was|wer|die) .{0,25}(?:starkste|schwachste|am meisten|am starksten|am schwachsten|am besten|beste|schlechteste|steigt|fallt|lauft|verlier|gewinn|grun|\brot|im plus|im minus)|wo .{0,25}bewegung|\btop\b(?! ?(?:news|nachricht|meldung|thema))|\bflop|gewinner|verlierer|rangliste/, 0],
  ["news", /news|nachricht|\bpresse|zeitung|gerucht|neuigkeit|schlagzeile|neues|was ist neu|meldung/],
  ["kurs", /\bkurse?\b|\bpreis|wo steht|kostet|wie hoch (?:ist|steht)|punkte/],
  ["gruppe", /\bchips?\b|chipaktien|halbleiter|\btech\b|techaktien|tech ?riesen|\b(?:ki|ai) ?aktien|\bki\b|\bai\b/, 0],
  ["fokus", FOKUS, 0],
  ["kalender", /was (?:kommt|steht|erwartet)|termin|kalender|steht .{0,25}\ban\b|wichtig|ausblick|aussicht|vorschau|was (?:passiert|ist|wird|geht) (?:heute|morgen|am|diese|nachste)|was (?:passiert|kommt|ist|gibt es) .{0,12}\bum (?:halb )?\d|\bwas .{0,40}\bum (?:halb )?\d.{0,20}passiert|(?:was|worauf) .{0,30}(?:beacht|\bachten|wissen|aufpass)/, 0],
  ["rueckblick", /wie (?:war|lief) .{0,12}\bwoche\b/, 0],
  ["markt", /wie (?:war|lief) .{0,12}(?:tag|handel)\b|(?:gut|schlecht)\w* tag\b(?!.*danke)/, 0],
  ["markt", /nasdaq|sp500|\bmarkt|\bborse|\bdow\b|wall ?street|\baktien\b/, 0],
  ["aktie", /./, 1],
  ["lage", /^ (?:stand|update|lage|uberblick|status|und|los) $|wie (?:ist|sieht) .{0,20}(?:lage|aus)|wie steht ?e?s\b|was geht|live update|wie lauft|alles gut/],
  ["danke", /^ (?:vielen |lieben )?(?:danke?|dankeschon|merci|super|perfekt|cool|top|nice|okay|ok|passt|alles klar|sehr gut|geil|klasse|genial)(?: .{0,20})? $|du bist .{0,12}(?:super|toll|klasse|beste|gut|cool|geil|genial)/],
  ["hallo", /^ (?:hallo|hi|hey|moin|servus|na|guten (?:morgen|tag|abend)|gute nacht|tschuss|ciao)(?: .{0,20})? $/],
];
const SYSTEM = /\b(?:kein\w*|nichts|nix) .{0,30}\b(?:bekomm\w*|gekommen|erhalten|angekommen)\b|(?:kommt|kam|kommen|kamen|krieg|bekomm|erhalt|hor|seh)\w* .{0,30}\b(?:nichts|keine|nix|wenig)\b|\b(?:nichts|nix) mehr|lauft (?:das system|die app|alles|noch alles)|(?:system|app) .{0,20}(?:\ban\b|\baus\b|kaputt|\btot\b|offline|schlaft|lauft|hangt)|ist das (?:jetzt )?(?:auch )?normal|ist es .{0,12}normal|funktionier|schlaf(?:t|st)\b|bist du (?:noch )?(?:da|wach|online)|(?:system|app) .{0,12}(?:online|offline)/;
const ISIN = /\b[A-Z]{2}[A-Z0-9]{9}\d\b/i, MENGE = /([+-]?\d+(?:\.\d+)?) ?(?:%|prozent)/, PREIS = / (?:auf|bei|uber|unter|erreicht|steht|kurs) (\d{2,5}(?:\.\d+)?)(?= (?!x\b|fach|%|prozent|uhr|min|stund|tag|er hebel|euro einsatz))/;
const WENN = /\bwenn\b|\bfalls\b|angenommen|\bwaren?\b|passiert|wie ?viel|\bwert\b|bekomm|bring|\bbei\b|steig|fall|sink|\bgeht\b/;
/** Bei diesen Fragen ist mit „und Apple?“ dasselbe zu einer anderen Aktie gemeint und mit „warum?“ die Aktie von eben. */
const ZUR_AKTIE = new Set(["aktie", "warum", "behalten", "zahlen", "uhr", "starts", "news", "kurs", "hebel", "rechnen", "knockout"]);

/**
 * Worum geht es? aktien: [{ s, n } …] aus dem Stand, letzte: was davor gefragt wurde.
 * Rückgabe: { was: siehe ANTWORTEN, s: Kürzel, r: „LONG“, „SHORT“ oder „“, beide: Long oder Short?, kauf: Es geht ums Kaufen, wann, um: „15:30“, zukunft: Das kann niemand wissen, begriff: Nummer in
 *             BEGRIFFE, menge: 0,02 = 2 % rauf, preis, hebel, einsatz, fremd: ein Wert, den das System nicht beobachtet, isin, dazu: „news“,
 *             tun: „Was soll ich machen?“, grund: „Warum …?“ }
 */
export function verstehen(roh, aktien = [], letzte = null) {
  const heraus = (x) => (HERAUS.test(x) && !/\bich\b(?! raus wenn)(?!.*\bwenn\b)/.test(x) ? x.replace(/ raus(?= )/g, "") : x);
  const isin = ISIN.exec(roh.replace(/ /g, "").length === 12 ? roh.replace(/ /g, "") : roh)?.[0].toUpperCase() || "", [roherText, alle] = namenSuchen(schreibweise(roh), roh, aktien), t = heraus(roherText), hat = (muster) => muster.test(t);
  const da = aktien.length ? alle.filter((s) => aktien.some((a) => a.s === s)) : alle, long = hat(/\blong\b|\bcall\b/), short = hat(/\bshort\b|\bput\b/), worte = t.trim().split(" ").length;
  const f = { was: "", s: da, kauf: long || short || hat(/kauf|signal|einsteig|einstieg|\brein\b|tipp|zeitpunkt|lohnt/), r: long === short ? "" : long ? "LONG" : "SHORT", beide: long && short, wann: wann(t), um: uhrzeit(t), grund: hat(WARUM), zukunft: hat(/\bwird\b|\bwerden\b|sinken|(?:steigen|fallen|hoch|long|rauf) oder|wie hoch geht|glaub|denkst|prognose|vorhersag|meinst|geht .{0,20}(?:hoch|runter|rauf|weiter)|noch (?:steigen|fallen|hoch|runter)|(?:steigt|fallt) §|entwickel|wie hoch kann|kann §/),
    begriff: BEGRIFFE.findIndex(([muster]) => hat(muster)), menge: null, preis: 0, hebel: Number(/\b(\d{2,3}) ?(?:x\b|fach|er hebel)/.exec(t)?.[1]) || 0, einsatz: Number(/(\d+(?:\.\d+)?) ?(?:€|euro)/.exec(t)?.[1]) || 0,
    fremd: !da.length ? ANDERE.exec(t)?.[1] || (/\bUber\b(?! \w)/.test(roh) && "uber") || (alle.length ? alle[0] : "") : "", isin, dazu: "", tun: hat(/was (?:soll|sollte|kann|konnte|wurde\w*) (?:ich|du) .{0,25}(?:mach|\btun\b)|(?:was|und) (?:jetzt|nun) $|\bwarten\b/), text: roh.trim() };
  const menge = MENGE.exec(t), preis = PREIS.exec(t), minus = hat(/fall|sink|runter|minus|tiefer|verlier|weniger/);
  if (menge) f.menge = (Math.abs(Number(menge[1])) / 100) * (minus || menge[1].startsWith("-") ? -1 : 1);
  if (preis) f.preis = Number(preis[1]);
  if (isin) f.was = "eintragen";
  else if (BEGRIFFE[f.begriff]?.[1] === "Gewinn-Wächter") f.was = "begriff";
  else if (f.begriff >= 0 && !da.length && ((worte < 3 && !hat(/^ (?:der |die )?(?:nasdaq|sp500) $/)) || (hat(ERKLAER) && !hat(/ (?:heute|gerade|jetzt|los|mein\w*|wann|hochste\w*|beste\w*|richtige\w*)(?= )/)) || hat(/\bwo\b.{0,30}\b(?:isin|wkn)\b(?!.*\bein\b)/))) f.was = "begriff";
  else if (!hat(BEHALTEN) && !hat(WARUM) && !hat(US) && (hat(WENN) || (da.length && worte < 6)) && !hat(/gefallen|gestiegen/) && (f.menge !== null || (preis && (da.length || hat(/schein|position|mein/))))) f.was = "rechnen";
  else if (hat(/(?:position|schein|kauf|trade|§)\w* wurde .{0,15}(?:ausgeknockt|liquidiert)/)) f.was = "verloren";
  else if (hat(/knockout|ausgeknockt|liquidier|(?:wie ?viel|noch) (?:luft|puffer|abstand)|(?:wann|welchem kurs|wo) bin ich .{0,10}raus|\bmein\w* .{0,25}(?:wertlos|in gefahr|gefahrdet)/) && !hat(ANLEITUNG)) f.was = "knockout";
  else if (hat(HILFE)) f.was = "hilfe";
  else if (hat(SYSTEM) && !hat(/signal|mitteilung|benachrichtig|\bpush/) && !da.length) f.was = "system";
  else if (hat(/offen|offnet|offnung|aufmach|(?:macht|hat) .{0,25}\bauf\b|geschlossen|schliesst|zumach|macht .{0,20}\bzu\b|\bzu ?(?:haben|hat)|hat .{0,20}\bzu\b|\bgeht?s?\b.{0,15}\blos\b|borsenschluss|wann .{0,20}borsenstart|wann (?:startet|beginnt|fangt)|wie lange (?:noch|dauert|muss).{0,40}(?:borse|handel|start|auf ?mach|losgeht)|^ wie lange noch $|\bist (?:heute|morgen|am .{1,14}) (?:borse|handel)\b|ab wann .{0,20}(?:trad|handel|kauf)|kann (?:ich|man) .{0,20}(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|nachts|abends|morgens|fruh) .{0,20}(?:handel|trad|kauf)|feiertag|handelszeit|feierabend|silvester|neujahr|weihnacht|wochenende/) && !hat(RICHTUNG) && !hat(/behalt|\bhalten\b/) && !hat(/interessant|signal|kauf|\blong\b|\bshort\b/) && !da.length) f.was = "offen";
  else if (hat(/(?:ab|bis) wann .{0,50}(?:handel|trad|kauf)/) && !hat(/signal/) && !da.length) f.was = "offen";
  else f.was = REGELN.find(([, muster, mit]) => hat(muster) && (mit === undefined || Boolean(mit) === Boolean(da.length)))?.[0] || "";
  if (f.was === "kurs" && !da.length) f.was = f.fremd ? "" : "markt";
  if (hat(/(?:wie ?viel|was) kann ich .{0,20}(?:gewinn|verdien)/)) Object.assign(f, { was: "rechnen", menge: f.menge ?? 0.01 });
  if (f.was === "signal" && hat(/news|nachricht/)) f.dazu = "news";
  if (f.was === "aktie" && f.tun && hat(/\bdrin\b|gekauft|\bhab/)) f.was = "behalten"; // „Ich habe Nvidia Long, was soll ich machen?“
  if (f.fremd && ["", "warum", "markt", "news", "zahlen", "signal", "behalten"].includes(f.was)) f.was = "fremd";
  // Weiter im Gespräch: „und Apple?“, „warum?“, „und morgen?“
  const weiter = /^ (?:und|oder|aber) /.test(t);
  if (letzte && f.was === "aktie" && worte <= 3 && weiter && ZUR_AKTIE.has(letzte.was)) f.was = letzte.was;
  if (letzte?.s.length && !da.length && ZUR_AKTIE.has(f.was) && (weiter || (worte < 3 && f.was !== "news") || hat(/ (?:sie|ihn|ihr|er|da|dort|dazu|davon|die aktie)(?= )/)) && !hat(/\bmarkt|\bborse|nasdaq/)) f.s = letzte.s;
  if ((!f.was && f.wann && (worte <= 4 || f.wann.includes("-"))) || (["", "signal"].includes(f.was) && f.um && !da.length && hat(/passier|interessant|\blos\b|wichtig/))) f.was = "kalender";
  if (f.was === "kalender" && f.wann === "gestern") f.was = "rueckblick";
  return { ...f, was: f.was || "unklar" };
}
