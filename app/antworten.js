// „Frag die App“, zweiter Teil: Aus einer verstandenen Frage (fragen.js) werden ein großer Satz, ein paar kleine und die Karten, die dazu passen.
// Hier steht nur, was die App wirklich weiß: aus dem letzten Stand, den Kursen, dem Kalender und den gezählten alten Kursen. Ob etwas steigen oder
// fallen wird, sagt sie nie. Gezeichnet wird in frageblatt.js.
import { ersteStunde, folge, spitzen, zeitraum } from "./boersenuhr.js";
import { prozent, zahl } from "./chart.js";
import { BEGRIFFE, schreibweise } from "./fragen.js";
import { begruendung, erloes } from "./halten.js";
import { gedacht, rendite } from "./rechner.js";
import { imSchnitt } from "./spruenge.js";
import { zaehlung } from "./statistik.js";
import { bedeutung, lesen, zone } from "./stimmung.js";
import { ergebnis, lesart } from "./uszahlen.js";
import { mitte, ursache } from "./warum.js";

const SPAET = 90 * 60; // Sekunden vor Börsenschluss: Danach kommen keine Kaufsignale mehr (letzter_einstieg_vor_schluss_minuten in config.yaml)
const FRISCH = 60000; // Millisekunden: so alt darf ein Kurs höchstens sein, um „live“ zu heißen

// ---------------------------------------------------------------- Zeit und Zahlen in Worten
const berlin = (wie, sprache = "de-DE") => { const form = new Intl.DateTimeFormat(sprache, { timeZone: "Europe/Berlin", ...wie }); return (t) => form.format(t * 1000); };
const uhrzeit = berlin({ hour: "2-digit", minute: "2-digit" }), tagVon = berlin({ year: "numeric", month: "2-digit", day: "2-digit" }, "en-CA");
const WOCHENTAGE = ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"];
const plus = (tag, tage) => new Date(Date.parse(tag) + tage * 864e5).toISOString().slice(0, 10), nummer = (tag) => new Date(tag).getUTCDay();
/** „heute“, „morgen“, „gestern“, „am Montag“, ab einer Woche „am Mittwoch, 13.01.“ */
export function tagWort(tag, heute) {
  const abstand = Math.round((Date.parse(tag) - Date.parse(heute)) / 864e5), name = WOCHENTAGE[nummer(tag)];
  return { "-1": "gestern", 0: "heute", 1: "morgen" }[abstand] || (Math.abs(abstand) < 7 ? `am ${name}` : `am ${name}, ${tag.slice(8)}.${tag.slice(5, 7)}.`);
}
/** Welcher Tag ist in der Frage gemeint? h: heute. Ein Datum ohne Jahr meint das nächste, kurz danach noch das gerade vergangene. */
function tagAus(f, h) {
  if (/^[1-7]$/.test(f.wann)) return plus(h, (Number(f.wann) - (nummer(h) || 7) + 7) % 7);
  if (!f.wann.includes("-")) return { heute: h, morgen: plus(h, 1), uebermorgen: plus(h, 2) }[f.wann] || "";
  const [monat, tag] = f.wann.split("-").map(Number), am = (jahr) => new Date(Date.UTC(jahr, monat - 1, tag)).toISOString().slice(0, 10), jahr = Number(h.slice(0, 4));
  return am(jahr) < plus(h, -60) ? am(jahr + 1) : am(jahr);
}
const heute = (l) => tagVon(l.jetzt), wannGenau = (l, t) => `${tagWort(tagVon(t), heute(l))} um ${uhrzeit(t)} Uhr`;
const lang = (r) => (r === "SHORT" ? "Short" : "Long"), gross = (text) => text && text[0].toUpperCase() + text.slice(1);
const reihe = (worte) => (worte.length > 1 ? `${worte.slice(0, -1).join(", ")} und ${worte.at(-1)}` : worte[0] || "");
const euro = (x) => `${x < 0 ? "−" : "+"}${zahl(Math.abs(x), 0)} €`, weit = (x) => `${zahl(100 * Math.abs(x), 1)} %`;
/** „2 %“ und „um 16:00 Uhr“ kommen nie in zwei Zeilen */
const fest = (text) => text.replace(/(\d\.)\.(?= |$)/g, "$1").replace(/(\d) (?=%|€|\$|Uhr\b)/g, "$1\u00a0").replace(/\bum (?=\d)/g, "um\u00a0");

// ---------------------------------------------------------------- Die Lage in Worten. l: alles, was die App gerade weiß (frageLage in app.js)
const HANDEL = ["vor", "offen", "nach"];
/** Geht es um einen Tag, der schon vorbei ist? */
const ruht = (l) => !HANDEL.includes(l.phase);
/** Von welchem Tag sind die Kurse? „heute“, am Wochenende „am Donnerstag“ */
const vonWann = (l) => (!ruht(l) || !l.zuletzt || (l.phase === "stumm" && tagVon(l.stand.t) === heute(l) && HANDEL.includes(l.stand.ph)) ? "heute" : tagWort(tagVon(l.zuletzt), heute(l)));
/** „Nvidia steigt um 2,1 %“, vorher „steht vor dem Start bei +2,1 %“, danach „ist heute 2,1 % gestiegen“ */
function bewegt(l, n, v, wann = "") {
  const kaum = Math.abs(v) < 0.0005, hoch = v > 0;
  if (l.phase === "vor") return `${n} steht vor dem Start bei ${prozent(v)}`;
  if (l.phase === "offen") return kaum ? `${n} bewegt sich gerade kaum` : `${n} ${hoch ? "steigt" : "fällt"} um ${weit(v)}`;
  return kaum ? `${n} hat sich ${wann || vonWann(l)} kaum bewegt` : `${n} ist ${wann || vonWann(l)} ${weit(v)} ${hoch ? "gestiegen" : "gefallen"}`;
}
const boerse = (l) => (!l.zeit ? "" : l.zeit.offen ? `Die US-Börse hat gerade offen, noch bis ${uhrzeit(l.zeit.zu)} Uhr.` : `Die US-Börse ist ${l.phase === "vor" ? "noch " : ""}zu. Sie öffnet ${wannGenau(l, l.zeit.auf)}.`);
/** Eine halbe Stunde nach dem Start kommen die ersten Kaufsignale. */
const signalAb = (l, zeit = l.zeit) => zeit.auf + l.stand.bz[1] - l.stand.bz[0];
const nachStart = (l) => (l.zeit ? `${boerse(l)} Kaufsignale kommen frühestens ab ${uhrzeit(signalAb(l))} Uhr.` : "");
const naechstesSignal = (l, zeit = l.zeit) => (zeit ? `Das nächste kann frühestens ${wannGenau(l, signalAb(l, zeit))} kommen.` : "");
const spaet = (l) => l.phase === "offen" && Boolean(l.zeit) && l.jetzt > l.zeit.zu - SPAET;
/** Das System müsste laufen, meldet sich aber nicht. */
const stumm = (l) => (l.stand ? `Es meldet sich gerade nicht. Der letzte Stand ist von ${tagVon(l.stand.t) === heute(l) ? "" : `${tagWort(tagVon(l.stand.t), heute(l)).replace(/^am /, "")}, `}${uhrzeit(l.stand.t)} Uhr.` : `Es hat sich auf diesem Handy noch nicht gemeldet. Es läuft ${l.zeiten}.`);
/** Die Frage nach den nächsten Terminen, die gerade passt */
const waskommt = (l) => (l.phase === "nach" ? "Was kommt morgen?" : ruht(l) ? "Was kommt nächste Woche?" : "Was kommt heute noch?");
const nurWach = (l) => `Das geht nur, solange das System läuft: ${l.zeiten}.`;
/** Die App ist neu, oder das System hat sich lange nicht gemeldet. */
const nochNichts = (l) => ({ satz: "Dazu habe ich noch keine Daten.", texte: [l.unklar ? "Einen Moment, die App verbindet sich gerade." : `Sie kommen, sobald das System läuft: ${l.zeiten}.`] });
const NICHT_GEZAEHLT = { satz: "Diese Zahlen sind noch nicht da.", texte: ["Das System zählt sie jeden Sonntag aus alten Kursen."] };
const REGELN = "Das sind feste Regeln und keine Vorhersage. Entscheiden musst du selbst.", STERN = "Zu Aktien im Fokus bekommst du mehr Meldungen, höchstens drei auf einmal. Das gilt nur auf diesem Handy.";

/** Ab wann es bei einer Aktie ein Kaufsignal geben kann. r: nur diese Richtung */
function abWann(w, kurs, r) {
  const seite = (wort, grenze, hoch) => { const weg = (hoch ? 1 : -1) * (grenze / kurs - 1); return weg > 0 ? `${wort} erst ${hoch ? "über" : "unter"} ${zahl(grenze)} $, noch ${weit(weg)}.` : `Für ${wort} ist der Kurs schon weit genug.`; };
  const teile = [w.nur !== "SHORT" && r !== "SHORT" && seite("Long", w.l, true), w.nur !== "LONG" && r !== "LONG" && seite("Short", w.h, false)].filter(Boolean);
  if (!teile.length) return `Ein ${lang(r)}-Signal kommt dort heute nicht mehr.`;
  const fehlt = w.f && (!r || r === w.r) && (!w.nur || w.nur === w.r) ? (/^fehlt noch: /.test(w.f) ? ` Für ${lang(w.r)} ${w.f}.` : ` ${lang(w.r)}: ${w.f}.`) : "";
  return teile.join(" ") + fehlt;
}

/** Kommen bald Quartalszahlen, steht das immer dabei. */
function zahlenBald(l, s) {
  const t = l.termine.find((x) => x.s === s && x.d >= heute(l));
  return t && t.d <= plus(heute(l), 7) ? `Achtung: ${gross(tagWort(t.d, heute(l)))} kommen ${t.v ? "voraussichtlich " : ""}Quartalszahlen${t.z ? `, ${t.z}` : ""}. Danach springt der Kurs oft weit.` : "";
}

const meinKauf = (l, s) => l.eigene.find((p) => p.s === s) || null, signalZu = (l, s) => l.signale.find((p) => p.s === s) || null;
const gewinn = (l, p) => rendite(p, l.kurs(p.s)?.kurs ?? p.k) * (p.b || 50);
const URTEIL = { behalten: "eher behalten", raus: "eher raus", offen: "auf der Kippe", wertlos: "ausgeknockt", unklar: "kein frischer Kurs" };
/** Die Aktie aus der Frage, sonst die deines Kaufs, sonst die von der Startseite. */
const hauptaktie = (f, l) => f.s[0] || l.eigene[0]?.s || l.aktie;
const nachKurs = (l) => l.aktien.filter((w) => l.kurs(w.s)).sort((a, b) => l.kurs(b.s).v - l.kurs(a.s).v);
/** Die n stärksten und die n schwächsten Aktien */
function rang(l, n) {
  const liste = nachKurs(l).map((w) => w.s);
  return (liste.length <= 2 * n ? liste : [...liste.slice(0, n), ...liste.slice(-n)]).map((s) => ["zeile", s]);
}
/** Die neuesten Nachrichten, auf Wunsch nur zu diesen Aktien */
const neueste = (l, n, aktien = []) => l.meldungen.filter((m) => l.istNachricht(m) && l.jetzt - m.t < 4 * 86400 && (!aktien.length || aktien.includes(m.s))).slice(0, n).map((m) => m.i);

/** Welche Aktien sind am nächsten an einem Kaufsignal? [[Kürzel, Text] …] */
function naechste(l) {
  return l.aktien.filter((w) => w.l && w.nur !== "-" && l.kurs(w.s) && !meinKauf(l, w.s)).flatMap((w) => {
    const { kurs } = l.kurs(w.s);
    return [w.nur !== "SHORT" && [w.s, "Long", w.l, w.l / kurs - 1, "über"], w.nur !== "LONG" && [w.s, "Short", w.h, 1 - w.h / kurs, "unter"]].filter(Boolean);
  }).filter(([, , , weg]) => weg > 0).sort((a, b) => a[3] - b[3]).filter((x, i, alle) => alle.findIndex((y) => y[0] === x[0]) === i).slice(0, 3).map(([s, wort, grenze, weg, wo]) => [s, `${wort} ${wo} ${zahl(grenze)} $, noch ${weit(weg)}`]);
}

// ---------------------------------------------------------------- Die Antworten, nach der Art der Frage (siehe REGELN in fragen.js)
const ANTWORTEN = {
  // ------------------------------------------------------------ Dein Kauf
  behalten(f, l) {
    const drin = (f.s.length ? f.s : l.eigene.map((p) => p.s)).filter((s) => meinKauf(l, s));
    const nachts = /nacht|wochenende|feiertag/.test(schreibweise(f.text)) && "Nachts und am Wochenende kannst du nicht verkaufen. Startet die Aktie danach weit auf der falschen Seite, ist der Schein sofort wertlos.";
    if (!drin.length) return f.s.length ? ohneKauf(f, l) : { satz: "Du hast gerade keinen Kauf eingetragen.", texte: [nachts, "Trag ihn mit ISIN und Einsatz bei der Aktie ein. Dann sage ich dir, was fürs Behalten und was fürs Verkaufen spricht.", !l.wach && nurWach(l)], wege: [["Aktie aussuchen", "aktien", "aktien"]] };
    if (drin.length > 1) return { satz: `Du hast ${drin.length} Käufe offen.`, texte: [`${drin.map((s) => `${l.name(s)} ${lang(meinKauf(l, s).r)}: ${URTEIL[l.waage(s).x.urteil]}`).join(". ")}.`], teile: drin.map((s) => ["waage", s]), leise: REGELN };
    const [s] = drin, p = meinKauf(l, s), { x, l: lage } = l.waage(s), wer = `${p.n} ${lang(p.r)}`;
    const satz = { behalten: `${wer}: eher behalten.`, raus: `${wer}: eher raus.`, offen: `${wer} steht auf der Kippe.`, wertlos: `${wer} ist ausgeknockt.`, unklar: `Zu ${wer} habe ich keinen frischen Kurs.` }[x.urteil];
    return { satz, texte: [begruendung(x), erloes(lage, x), nachts], teile: x.gruende.length ? [["gruende", s]] : [], wege: [["Zur großen Waage", `halten=${s}`, "waage"]], leise: x.gruende.length ? REGELN : "",
      mehr: ["Wann bin ich ausgeknockt?", `Was wäre, wenn ${p.n} 1 % ${p.r === "SHORT" ? "fällt" : "steigt"}?`, `Warum bewegt sich ${p.n}?`] };
  },

  mein(f, l) {
    const liste = f.s.length ? l.eigene.filter((p) => f.s.includes(p.s)) : l.eigene, t = schreibweise(f.text), spread = f.grund && /minus|verlust/.test(t);
    if (!liste.length) return spread ? erklaeren(BEGRIFFE.findIndex(([, wort]) => wort === "Spread"), l) : ANTWORTEN.behalten(f, l);
    const [p] = liste, was = /\bziel/.test(t) ? "z" : /\bstop/.test(t) ? "st" : "", kurs = l.kurs(p.s)?.kurs ?? p.k;
    if (liste.length === 1 && was && p[was]) { // „Wie weit ist es noch bis zum Ziel?“
      const weg = (p.r === "SHORT" ? -1 : 1) * (was === "z" ? 1 : -1) * (p[was] / kurs - 1), der = was === "z" ? "Das Ziel" : "Der Stop";
      return { satz: weg > 0 ? `Bis zum ${der.slice(4)} sind es noch ${weit(weg)}.` : `${der} ist erreicht.`, texte: [`${was === "z" ? "Es" : "Er"} liegt bei ${zahl(p[was])} $. ${p.n} steht ${l.phase === "offen" ? "gerade" : "zuletzt"} bei ${zahl(kurs)} $.`], teile: [["trade", p.s]], wege: [["Zur großen Waage", `halten=${p.s}`, "waage"]], mehr: ["Soll ich verkaufen?", "Wann bin ich ausgeknockt?"] };
    }
    const summe = liste.reduce((a, p) => a + gewinn(l, p), 0), wo = `${zahl(Math.abs(summe), 0)} € im ${summe < 0 ? "Minus" : "Plus"}`;
    return { satz: liste.length > 1 ? `Zusammen liegst du ungefähr ${wo}.` : `Mit ${liste[0].n} liegst du ungefähr ${wo}.`, texte: [ruht(l) && boerse(l), spread && summe < 0 && "Direkt nach dem Kauf bist du immer erst im Minus: Der Kaufpreis liegt etwas über dem Verkaufspreis."], teile: liste.flatMap((p) => [["trade", p.s], ["waage", p.s]]), leise: "Den genauen Preis zeigt Trade Republic.", mehr: ["Soll ich verkaufen?", "Wann bin ich ausgeknockt?"] };
  },

  knockout(f, l) {
    const s = f.s.find((x) => meinKauf(l, x)) || (!f.s.length && l.eigene[0]?.s), p = s && meinKauf(l, s);
    if (!p?.ko) return erklaeren(BEGRIFFE.findIndex(([muster]) => muster.test("knockout")), l);
    const grund = l.waage(s).x.gruende.find((g) => g.art === "ko");
    if (!grund) return ANTWORTEN.behalten({ ...f, s: [s] }, l);
    const bei = `${p.n} auf ${zahl(p.ko)} $ ${p.r === "SHORT" ? "steigt" : "fällt"}`, direkt = /\bwann\b|welche|\bwo\b|wie ?viel dollar/.test(schreibweise(f.text)), abstand = weit(p.ko / (l.kurs(s)?.kurs ?? p.k) - 1);
    return { satz: /^Schon/.test(grund.titel) ? "Der Kurs steht schon hinter deinem Knock-out." : direkt ? `Wenn ${bei}.` : `Bis zum Knock-out sind es noch ${abstand}.`, texte: [direkt ? grund.text.replace(/^Er ist/, "Dein Knock-out ist") : grund.text.replace(/^Er ist noch [\d,]+\s%[^.]*\./, `Erreicht ist er, wenn ${bei}.`)], teile: [["trade", s]],
      wege: [["Zur großen Waage", `halten=${s}`, "waage"]], leise: "Das ist geschätzt: Die App nimmt an, dass die Aktie so schwankt wie in den letzten Wochen.", mehr: ["Soll ich verkaufen?", "Was ist ein Knock-out?"] };
  },

  eintragen(f, l) {
    const [s] = f.s;
    if (s && meinKauf(l, s) && !f.isin) return ANTWORTEN.mein(f, l);
    return { satz: f.isin ? "Das ist die Nummer eines Scheins." : s ? `Trag deinen Kauf bei ${l.name(s)} ein.` : "Trag deinen Kauf bei der Aktie ein.",
      texte: [`${f.isin ? `Trag sie bei ${s ? l.name(s) : "der Aktie"} ein.` : "Du brauchst nur die ISIN und deinen Einsatz."} Knock-out und Hebel kommen dann von selbst.`, !l.wach && nurWach(l)],
      wege: [s ? ["Jetzt eintragen", `schein=${s}`, "stift"] : ["Aktie aussuchen", "aktien", "aktien"]], mehr: ["Was ist eine ISIN?"] };
  },

  austragen(f, l) {
    const p = meinKauf(l, hauptaktie(f, l));
    return p ? { satz: "Tippe bei deinem Kauf auf „Bin raus“.", texte: ["Dann ist er hier beendet. Verkaufen musst du den Schein selbst in Trade Republic."], teile: [["trade", p.s]], wege: [["Zum Kauf", `halten=${p.s}`, "raus"]] }
      : { satz: "Du hast gerade keinen Kauf eingetragen.", wege: [["Zu den Trades", "trades", "trades"]] };
  },

  rechnen(f, l) {
    const s = hauptaktie(f, l), k = s && l.kurs(s)?.kurs;
    if (!k) return nochNichts(l);
    const n = l.name(s), kauf = meinKauf(l, s), meiner = kauf && !f.hebel && (!f.r || f.r === kauf.r) ? kauf : null, ziel = f.preis || k * (1 + f.menge), hoch = ziel >= k, ueblich = l.statistik.zu(s)?.s;
    const p = meiner || gedacht({ r: f.r || (hoch ? "LONG" : "SHORT"), h: f.hebel || l.hebel(s).h, b: f.einsatz || l.einsatz, e: k }), andere = { ...gedacht({ r: p.r === "LONG" ? "SHORT" : "LONG", h: p.h, b: p.b, e: k }) };
    const wert = (q) => (q.ko && (q.r === "SHORT" ? ziel >= q.ko : ziel <= q.ko) ? 0 : q.b * (1 + rendite(q, ziel))), am = wert(p), gegen = wert(andere), wenn = `${hoch ? "Steigt" : "Fällt"} ${n} ${f.preis ? `auf ${zahl(ziel)} $` : `um ${zahl(100 * Math.abs(f.menge), Number((100 * f.menge).toFixed(4)) % 1 ? 1 : 0)} %`}`;
    return { satz: am < 0.5 ? `${wenn}, ist ${meiner ? "dein" : "der"} Schein wertlos.` : `${wenn}, werden aus ${zahl(p.b, p.b % 1 ? 2 : 0)} € ungefähr ${zahl(am, 0)} €.`,
      texte: [`${meiner ? `Gerechnet mit deinem Kauf: ${lang(p.r)} mit ${Math.round(p.h)}x.` : `Gerechnet mit ${lang(p.r)} und ${Math.round(p.h)}x, jetzt gekauft.`} ${f.preis ? `Bis dahin fehlen ${weit(ziel / k - 1)}.` : `${n} wäre dann bei ${zahl(ziel)} $.`}`,
        !meiner && !f.r && `Mit ${lang(andere.r)} ${gegen < 0.5 ? "wäre er dagegen wertlos" : `wären es dagegen ${zahl(gegen, 0)} €`}.`, ueblich && `Zum Vergleich: An einem normalen Tag bewegt sich ${n} um ungefähr ${zahl(ueblich, 1)} %.`],
      wege: [["Selbst ausprobieren", `aktie=${s}`, "wuerfel"]], leise: "Ungefähr gerechnet. Den genauen Preis macht der Herausgeber.", mehr: ["Welcher Hebel ist gefährlich?"] };
  },

  // ------------------------------------------------------------ Eine Aktie, ein Signal
  aktie(f, l) {
    if (f.s.length > 1) return vergleich(f, l);
    const [s] = f.s, w = l.aktien.find((x) => x.s === s), k = l.kurs(s), n = l.name(s), p = meinKauf(l, s), signal = signalZu(l, s);
    if (!w || !k) return nochNichts(l);
    const achtung = zahlenBald(l, s), rest = { teile: [["zeile", s], ["warum", s]], wege: [["Chart und mehr", `aktie=${s}`, "start"]], leise: f.zukunft ? `Ob ${n} steigt oder fällt, kann niemand sicher sagen.` : "", mehr: [`Wann ist ${n} am wildesten?`, `Wann kommen Zahlen von ${n}?`, `Gibt es Nachrichten zu ${n}?`] };
    if (p) {
      const { x } = l.waage(s);
      return { ...rest, satz: `Du bist bei ${n} ${lang(p.r)} drin, ungefähr ${euro(gewinn(l, p))}.`, texte: [`Behalten oder raus? ${gross(URTEIL[x.urteil])}. ${begruendung(x)}`, achtung], teile: [["waage", s], ["warum", s]], mehr: ["Soll ich verkaufen?", "Wann bin ich ausgeknockt?", rest.mehr[0]] };
    }
    if (signal) return { ...rest, satz: `Bei ${n} läuft gerade ein ${lang(signal.r)}-Signal.`, texte: [`Es kam ${wannGenau(l, signal.t)} bei ${zahl(signal.e)} $. Mit 50 € wären es bis jetzt ${euro(gewinn(l, signal))}.`, achtung], teile: [["signal", s], ["warum", s]] };
    if (l.phase === "offen") {
      const nichts = w.nur === "-" || spaet(l), grenzen = nichts ? "" : !w.l ? `Die ersten kommen ab ${uhrzeit(signalAb(l))} Uhr. Vorher springen die Kurse zu wild.` : abWann(w, k.kurs, f.r);
      const kein = nichts ? `Bei ${n} kommt heute kein Kaufsignal mehr.` : !w.l ? `Für ein Signal bei ${n} ist es noch zu früh.` : `${f.beide ? "Weder noch: " : ""}Bei ${n} gibt es gerade kein ${f.r ? `${lang(f.r)}-Signal` : "Kaufsignal"}.`;
      return f.kauf ? { ...rest, satz: kein, texte: [grenzen, achtung] } : { ...rest, satz: `${bewegt(l, n, k.v)}.`, texte: [`${kein} ${grenzen}`, achtung] };
    }
    const d = l.bewegung(s), eigener = l.phase !== "vor" && d?.war && d.wann !== "nach Börsenschluss"; // was nach Börsenschluss kam, erklärt die Karte darunter
    return { ...rest, satz: `${bewegt(l, n, eigener ? d.v : k.v, eigener ? d.wann : "")}.`, texte: [l.phase === "stumm" ? `Mehr sagt das System gerade nicht. ${stumm(l)}` : nachStart(l), achtung] };
  },

  signal(f, l) {
    if (!l.stand) return nochNichts(l);
    const { rb, pa } = l.stand, news = f.dazu ? neueste(l, 2) : [], dazu = news.length ? [["meldungen", news]] : [], rest = { mehr: ["Wie gut sind die Signale?", "Welche Aktie ist am stärksten?", waskommt(l)],
      leise: rb?.[3] < 0 ? `Ehrlich: Solche Signale haben beim Nachrechnen im Schnitt ${zahl(-rb[3], 2)} € pro 50-€-Kauf verloren.` : "" };
    if (l.signale.length) {
      const [p] = l.signale;
      return { ...rest, satz: l.signale.length > 1 ? `Gerade laufen ${l.signale.length} Kaufsignale.` : `Gerade läuft ein Kaufsignal: ${p.n} ${lang(p.r)}.`, texte: [`${l.signale.length > 1 ? "Das neueste" : "Es"} kam ${wannGenau(l, p.t)}. Seitdem kann der Kurs schon weit gelaufen sein.`], teile: [...l.signale.slice(0, 3).map((x) => ["signal", x.s]), ...dazu] };
    }
    const glocke = l.mitteilungen ? "Kommt eins, meldet sich dein Handy sofort." : "Schalte die Mitteilungen ein, dann meldet sich dein Handy sofort.", wege = l.mitteilungen ? [] : [["Mitteilungen einschalten", "mitteilungen", "glocke"]];
    if (l.phase === "stumm") return { ...rest, satz: "Gerade gibt es kein Kaufsignal.", texte: [`Das System sollte laufen. ${stumm(l)}`], teile: dazu };
    if (pa) return { ...rest, satz: "Kaufsignale sind gerade pausiert.", texte: ["So ist es im System eingestellt."], teile: dazu };
    if (l.phase === "offen") {
      if (spaet(l) || (l.aktien.length && l.aktien.every((w) => w.nur === "-"))) return { ...rest, satz: "Heute kommt kein Kaufsignal mehr.", texte: [naechstesSignal(l, l.danach)], teile: dazu };
      if (!l.aktien.some((w) => w.l)) return { ...rest, satz: "Noch gibt es kein Kaufsignal.", texte: [`Die ersten kommen ab ${uhrzeit(signalAb(l))} Uhr. ${glocke}`], wege: [["Wer läuft los?", "boersenstart", "start"], ...wege], teile: dazu };
      const nah = naechste(l);
      return { ...rest, satz: "Gerade gibt es kein Kaufsignal.", texte: [glocke, nah.length > 0 && "Am nächsten dran:"], teile: [...(nah.length ? [["naechste", nah]] : []), ...dazu], wege };
    }
    if (l.phase === "vor") return { ...rest, satz: "Noch gibt es kein Kaufsignal.", texte: [`${nachStart(l)} ${glocke}`, "Vor dem Start bewegen sich diese am meisten:"], teile: [...rang(l, 2), ...dazu], wege: [["Börsenstart live", "boersenstart", "start"], ...wege] };
    return { ...rest, satz: "Gerade gibt es kein Kaufsignal.", texte: [`Die US-Börse ist zu. ${naechstesSignal(l)}`, glocke], teile: dazu, wege };
  },

  kurs(f, l) {
    if (f.s.length > 1) return vergleich(f, l);
    const [s] = f.s, k = l.kurs(s), n = l.name(s);
    if (!k) return nochNichts(l);
    return { satz: `${n} ${ruht(l) ? "stand zuletzt" : "steht"} bei ${zahl(k.kurs)} $.`, texte: [`${bewegt(l, n, k.v)}.${k.live && l.jetzt * 1000 - k.live < FRISCH ? " Der Kurs ist live." : ""}`, ruht(l) && boerse(l)], teile: [["zeile", s]], wege: [["Chart und mehr", `aktie=${s}`, "start"]],
      mehr: [`Warum bewegt sich ${n}?`, `Was ist mit ${n}, Long oder Short?`] };
  },

  warum(f, l) {
    const [s] = f.s;
    if (!s) return warumMarkt(f, l);
    const d = l.bewegung(s), n = l.name(s), wege = [["Chart und mehr", `aktie=${s}`, "start"]], mehr = [`Gibt es Nachrichten zu ${n}?`, `Wann ist ${n} am wildesten?`, ...(meinKauf(l, s) ? [`Soll ich ${n} behalten?`] : [])];
    if (!d) return { satz: l.sucht(s) ? "Einen Moment, das System schaut nach …" : `Das weiß ich zu ${n} gerade nicht.`, texte: [l.sucht(s) ? "" : l.wach ? "Mir fehlen gerade die Kurse." : `Das System schläft. Es läuft ${l.zeiten}.`], wege, mehr };
    const kaum = ursache({ ...d, gruppe: d.gruppe.map(([, x]) => x) })[0] === "kaum";
    return { satz: d.war ? `${bewegt({ ...l, phase: "zu" }, n, d.v, d.wann)}.` : kaum ? `${n} bewegt sich gerade kaum: ${prozent(d.v)}.` : `${bewegt(l, n, d.v)}.`, teile: [["warum", s]], wege, mehr };
  },

  zahlen(f, l) {
    const kommend = l.termine.filter((t) => t.a === "z" && t.d >= heute(l) && (!f.s.length || f.s.includes(t.s))), [t] = kommend, zum = [["Zum Kalender", "kalender", "kalender"]];
    if (!l.termine.length) return nochNichts(l);
    if (!t) return { satz: `Zu ${reihe(f.s.map(l.name))} ist noch kein Termin bekannt.`, texte: ["Sobald einer feststeht, steht er im Kalender."], wege: zum };
    if (f.s.length !== 1) return { satz: "Diese Quartalszahlen kommen als Nächstes.", teile: [["termine", kommend.slice(0, 6)]], wege: zum, leise: kommend.slice(0, 6).some((x) => x.v) ? "Bei „voraussichtlich“ hat die Firma den Tag noch nicht bestätigt." : "", mehr: ["Was sind Quartalszahlen?"] };
    const q = l.spruenge(t.s);
    return { satz: `${t.n}: ${t.v ? "voraussichtlich " : ""}${tagWort(t.d, heute(l))}${t.z ? `, ${t.z}` : ""}.`, texte: [t.v && "Den Tag hat die Firma noch nicht bestätigt.", q.length ? imSchnitt(q) : "Danach springt der Kurs oft weit.", "An dem Tag und am Handelstag davor kommen keine Kaufsignale."],
      wege: [["Im Kalender zeigen", `kalender=${t.d}`, "kalender"], ["Zur Aktie", `aktie=${t.s}`, "start"]], mehr: ["Welche Zahlen kommen als Nächstes?", "Was sind Quartalszahlen?"] };
  },

  uhr(f, l) {
    const s = hauptaktie(f, l), a = s && l.statistik.zu(s), n = s && l.name(s);
    if (!a?.uh) return NICHT_GEZAEHLT;
    const ab = ersteStunde(l.jetzt * 1000), { wild, ruhig } = spitzen(a.uh), nr = a.uh.reduce((x, y, i) => (y[0] > a.uh[x][0] ? i : x), 0);
    return { satz: `${n} bewegt sich am stärksten ${zeitraum(wild, ab)}.`, texte: [folge(a.uh[nr], l.hebel(s)), `Am ruhigsten ist es ${zeitraum(ruhig, ab)}. Am ganzen Tag geht es normalerweise um ${zahl(a.s, 1)} % rauf oder runter.`], teile: [["uhr", s]], mehr: ["Welcher Hebel ist gefährlich?", `Was kommt nach so einem Start bei ${n}?`] };
  },

  starts(f, l) {
    const s = hauptaktie(f, l), n = s && l.name(s);
    if (!s || !l.statistik.zu(s)) return NICHT_GEZAEHLT;
    const start = l.start(s);
    return { satz: f.zukunft || !start ? "Sicher sagen kann das niemand." : "So war es nach solchen Starts bisher.", texte: [start ? "Gezählt sind die ähnlichsten Starts der letzten Jahre." : `Mit welchem Kurs ${n} zuletzt gestartet ist, weiß ich gerade nicht. Such dir auf der Seite einen Start aus.`], teile: start ? [["starts", s]] : [], wege: [["Alle Starts ansehen", `starts=${s}`, "sonne"]], mehr: [`Warum bewegt sich ${n}?`, `Wann ist ${n} am wildesten?`] };
  },

  hebel(f, l) {
    const s = hauptaktie(f, l), a = s && l.statistik.zu(s), alle = a && zaehlung(a.st?.a), { hebel } = l.statistik.daten || {}, seite = f.r === "SHORT" ? "short" : "long";
    if (!alle?.[seite] || !hebel) return { satz: "Je höher der Hebel, desto schneller ist alles weg.", texte: ["Bei 100x reicht schon 1 % in die falsche Richtung, bei 30x sind es ungefähr 3 %."], mehr: ["Was ist ein Hebel?", "Was ist ein Knock-out?"] };
    const p = /\bmein/.test(schreibweise(f.text)) && meinKauf(l, s); // „Wie hoch ist mein Hebel?“
    if (p) return { ...ANTWORTEN.hebel({ ...f, text: "", s: [s], r: p.r, hebel: Math.round(p.h) }, l), satz: `Dein Schein auf ${p.n} hatte beim Kauf ${Math.round(p.h)}x.` };
    const von100 = alle[seite].map((x) => Math.round((100 * x) / alle.n)), i = f.hebel ? hebel.reduce((x, y, j) => (Math.abs(y - f.hebel) < Math.abs(hebel[x] - f.hebel) ? j : x), 0) : -1;
    return { satz: i >= 0 ? `Mit ${hebel[i]}x war der Schein an ${von100[i]} von 100 Tagen wertlos.` : "Je höher der Hebel, desto öfter ist alles weg.", texte: [`Gerechnet mit ${lang(f.r)} auf ${l.name(s)}, gekauft beim Börsenstart. An so vielen von 100 Tagen war der Schein bis zum Abend wertlos:`], teile: [["hebel", hebel.map((x, j) => [x, von100[j], j === i])]],
      leise: "Gezählt aus echten Kursen der letzten Jahre.", mehr: [`Wann ist ${l.name(s)} am wildesten?`, "Was ist ein Knock-out?", "Wie viel soll ich einsetzen?"] };
  },

  einsatz: (f, l) => ({ satz: "Nur so viel, wie du ganz verlieren kannst.", texte: ["Mit 30x bis 150x kann der ganze Einsatz in Minuten weg sein. Das ist keine Ausnahme, es passiert oft.", l.stand?.rb?.[3] < 0 && `Beim Nachrechnen haben die Kaufsignale im Schnitt ${zahl(-l.stand.rb[3], 2)} € pro 50-€-Kauf verloren.`], mehr: ["Welcher Hebel ist gefährlich?", "Wie gut sind die Signale?"] }),
  verloren: () => ({ satz: "Das ist ärgerlich.", texte: ["Bei 100x reicht dafür 1 % in die falsche Richtung. Das geht oft in Minuten.", "Gleich mehr nachzulegen, macht es meistens nur schlimmer."], mehr: ["Welcher Hebel ist gefährlich?", "Wie viel soll ich einsetzen?", "Wie gut sind die Signale?"] }),
  verlust: () => ({ satz: "Höchstens deinen Einsatz.", texte: ["Mehr als das kannst du mit einem Knock-out-Schein nicht verlieren. Der ganze Einsatz kann aber in Minuten weg sein."], mehr: ["Welcher Hebel ist gefährlich?", "Was ist ein Knock-out?"] }),

  // ------------------------------------------------------------ Der Markt
  markt(f, l) {
    const breit = /sp500/.test(schreibweise(f.text).replace(/ s p(?: 500)?(?= )/g, " sp500")) && !/nasdaq/i.test(f.text), beide = [["Der Nasdaq", l.markt("QQQ")], ["Der S&P 500", l.markt("SPY")]], [[n, v], [n2, v2]] = breit ? [...beide].reverse() : beide;
    if (v === undefined || !l.stand) return nochNichts(l);
    const hoch = l.aktien.filter((w) => (l.kurs(w.s)?.v ?? 0) > 0).length, satz = `${bewegt(l, n, v)}.`;
    const texte = [`${v2 !== undefined ? `${n2.replace("Der ", "")}: ${prozent(v2)}. ` : ""}${l.aktien.length ? `Im Plus ${ruht(l) || l.phase === "nach" ? "waren" : "sind"} ${hoch} von ${l.aktien.length} Aktien.` : ""}`, l.phase !== "offen" && boerse(l)];
    const rest = { teile: [["stimmung"], ...rang(l, 2)], mehr: ["Warum bewegt sich der Markt?", waskommt(l), "Gibt es ein Kaufsignal?"], wege: l.phase === "vor" ? [["Börsenstart live", "boersenstart", "start"]] : [] };
    return f.zukunft ? { ...rest, satz: "Das kann niemand sicher sagen.", texte: [`${satz}${l.phase === "vor" ? " Beim Start kann sich das noch drehen." : ""}`, ...texte] } : { ...rest, satz, texte };
  },

  lage: (f, l) => (l.eigene.length ? ANTWORTEN.mein(f, l) : l.signale.length ? ANTWORTEN.signal(f, l) : ANTWORTEN.markt(f, l)),

  gruppe(f, l) {
    const t = schreibweise(f.text), [name, liste] = (l.statistik.daten?.gruppen || []).find(([x]) => (/chip|halbleiter/.test(t) ? /Chip/ : /tech/.test(t) ? /Tech/ : /KI/).test(x)) || [], da = (liste || []).filter((s) => l.kurs(s));
    if (!da.length) return ANTWORTEN.staerkste(f, l);
    const v = mitte(da.map((s) => l.kurs(s).v)), war = ruht(l) || l.phase === "nach", kaum = Math.abs(v) < 0.001;
    return { satz: kaum ? `Die ${name} ${war ? `haben sich ${vonWann(l)} kaum bewegt` : "bewegen sich kaum"}.` : war ? `Die ${name} sind ${vonWann(l)} ${v > 0 ? "gestiegen" : "gefallen"}.` : l.phase === "vor" ? `Die ${name} stehen vor dem Start im ${v > 0 ? "Plus" : "Minus"}.` : `Die ${name} ${v > 0 ? "steigen" : "fallen"} gerade.`,
      texte: [`In der Mitte liegen sie bei ${prozent(v)}, der Nasdaq bei ${prozent(l.markt("QQQ") ?? 0)}.`], teile: [...da].sort((a, b) => l.kurs(b).v - l.kurs(a).v).map((s) => ["zeile", s]), mehr: ["Warum bewegt sich der Markt?", "Gibt es ein Kaufsignal?"] };
  },

  staerkste(f, l) {
    const liste = nachKurs(l), schwach = /schwach|fallt|verlier|flop|schlecht|\brot|minus/.test(schreibweise(f.text)), erste = schwach ? liste.at(-1) : liste[0];
    if (!erste) return nochNichts(l);
    return { satz: `Am ${schwach ? "schwächsten" : "stärksten"} ${ruht(l) || l.phase === "nach" ? "war" : "ist"} ${l.phase === "vor" ? "vor dem Start" : vonWann(l)} ${erste.n} mit ${prozent(l.kurs(erste.s).v)}.`, texte: [l.phase !== "offen" && boerse(l)], teile: rang(l, 3), wege: [["Alle Aktien", "aktien", "aktien"]], mehr: [`Warum bewegt sich ${erste.n}?`, "Gibt es ein Kaufsignal?"] };
  },

  liste: (f, l) => ({ satz: `Das System beobachtet ${l.aktien.length || 16} große US-Aktien.`, texte: ["Bis zu drei davon kannst du in deinen Fokus nehmen, dann bekommst du zu ihnen mehr."], teile: l.aktien.map((w) => ["zeile", w.s]), wege: [["Alle Aktien", "aktien", "aktien"]] }),

  stimmung(f, l) {
    const d = lesen(l.stand?.sm);
    if (!d) return nochNichts(l);
    const { wort, satz } = zone(d.wert);
    return { satz: `${wort}: ${d.wert} von 100.`, texte: [satz, bedeutung(d)[0]], teile: [["stimmung"]], leise: "Das ist kein Kaufsignal. Die Stimmung kann wochenlang so bleiben.", mehr: ["Wie steht der Nasdaq?"] };
  },

  news(f, l) {
    const liste = neueste(l, 3, f.s), wen = f.s.length ? ` zu ${reihe(f.s.map(l.name))}` : "", wege = [["Überblick", "?news", "zeitung"]], mehr = f.s.length ? [`Warum bewegt sich ${l.name(f.s[0])}?`] : ["Was hat Trump gesagt?", "Gibt es ein Kaufsignal?"];
    if (!liste.length) return { satz: `In den letzten Tagen kam keine wichtige Nachricht${wen}.`, texte: ["Kommt eine, meldet sich dein Handy."], wege, mehr };
    return { satz: `${liste.length > 1 ? "Das sind die neuesten Nachrichten" : "Das ist die neueste Nachricht"}${wen}.`, teile: [["meldungen", liste]], wege, mehr };
  },

  trump(f, l) {
    const liste = l.meldungen.filter((m) => l.vonTrump(m) && l.jetzt - m.t < 7 * 86400).slice(0, 2).map((m) => m.i), klingelt = "Schreibt er etwas, das die Börse bewegt, meldet sich dein Handy meist nach ungefähr zwei Minuten. Nachts und am Wochenende dauert es länger.";
    return liste.length ? { satz: "Das hat Trump zuletzt zur Börse geschrieben.", texte: [klingelt], teile: [["meldungen", liste]] } : { satz: "In den letzten Tagen kam nichts von Trump, das die Börse bewegt.", texte: [klingelt], mehr: ["Gibt es Nachrichten?"] };
  },

  // ------------------------------------------------------------ Termine und Zeiten
  kalender(f, l) {
    if (!l.termine.length) return nochNichts(l);
    const h = heute(l), wt = nummer(h) || 7, um = uhrzeit(l.jetzt), frei = wt > 5, ab = f.wann === "naechste" ? plus(h, 8 - wt) : tagAus(f, h) || h, ende = l.termine.reduce((x, t) => (t.d > x ? t.d : x), h);
    if (ab < h) return { satz: "Dieser Tag ist schon vorbei.", texte: ["Der Kalender zeigt nur, was noch kommt."], wege: [["Zum Kalender", "kalender", "kalender"]], mehr: ["Was kommt nächste Woche?"] };
    if (ab > ende) return { satz: "So weit reicht der Kalender noch nicht.", texte: [`Der letzte bekannte Termin ist ${tagWort(ende, h)}`.replace(/\.?$/, ".")], wege: [["Zum Kalender", "kalender", "kalender"]], mehr: ["Was kommt nächste Woche?"] };
    if (f.um) return umDieZeit(f, l, ab);
    const woche = ["woche", "naechste"].includes(f.wann);
    const bis = f.wann === "naechste" ? plus(ab, 4) : f.wann === "woche" ? plus(h, frei ? 12 - wt : 5 - wt) : f.wann ? ab : plus(h, 7), heutig = ab === h && !woche && Boolean(f.wann), am = nummer(ab);
    const liste = l.termine.filter((t) => t.d >= ab && t.d <= bis && (t.d > h || !t.u || t.u > um)), danach = l.termine.find((t) => t.d > bis), wo = gross(!f.wann ? "in den nächsten Tagen" : woche ? (f.wann === "naechste" || frei ? "nächste Woche" : "diese Woche") : tagWort(ab, h));
    const texte = [!woche && f.wann && (am === 0 || am === 6) ? `${wo} ist ${WOCHENTAGE[am]}, die Börsen haben zu.`.replace(/^Am \S+ ist \S+, /, "Am Wochenende: ") : heutig && l.zeit && tagVon(l.zeit.auf) === h ? (l.phase === "vor" ? nachStart(l) : boerse(l)) : "",
      heutig && wt === 7 && um < "18:00" && "Um 18 Uhr kommt die Vorschau auf die neue Woche."], mehr = [f.wann === "naechste" ? "Wann kommen die nächsten US-Zahlen?" : "Was kommt nächste Woche?", "Wann öffnet die Börse?"];
    if (!liste.length) return { satz: `${wo} steht nichts Großes${heutig ? " mehr" : ""} an.`, texte: [...texte, danach && "Das kommt als Nächstes:"], teile: danach ? [["termine", l.termine.filter((t) => t.d === danach.d).slice(0, 3)]] : [], wege: [["Zum Kalender", "kalender", "kalender"]], mehr };
    return { satz: liste.length > 1 ? `${wo} ${heutig ? "kommen noch" : "stehen"} ${liste.length} Termine${heutig ? "" : " an"}.` : `${wo}${heutig ? " kommt noch" : ""}: ${liste[0].s ? `Quartalszahlen von ${liste[0].n}` : liste[0].n}.`, texte, teile: [["termine", liste.slice(0, 8)]],
      wege: [["Zum Kalender", f.wann && ab !== h ? `kalender=${woche ? liste[0].d : ab}` : "kalender", "kalender"]], mehr };
  },

  /** „Was war gestern los?“ */
  rueckblick(f, l) {
    const tag = plus(heute(l), -1), da = l.meldungen.filter((m) => !m.fr && tagVon(m.t) === tag), wichtig = [da.find((m) => m.a === "bericht"), ...da.filter(l.istNachricht)].filter(Boolean).slice(0, 3).map((m) => m.i), mehr = ["Was kommt nächste Woche?", "Welche Aktie ist am stärksten?"];
    if (wichtig.length && f.wann === "gestern") return { satz: "Das war gestern wichtig:", teile: [["meldungen", wichtig]], mehr };
    const letzter = l.meldungen.find((m) => m.a === "bericht" && !m.fr), am = nummer(tag);
    if (f.wann !== "gestern") return letzter ? { satz: "Das ist der letzte Bericht:", teile: [["meldungen", [letzter.i]]], wege: [["Alle Trades", "trades", "trades"]], mehr } : ANTWORTEN.bilanz(f, l);
    return { satz: am === 0 || am === 6 ? `Gestern war ${WOCHENTAGE[am]}, die Börsen hatten zu.` : "Gestern kam nichts Wichtiges.", texte: [letzter && "Das ist der letzte Bericht:"], teile: letzter ? [["meldungen", [letzter.i]]] : [], mehr };
  },

  uszahlen(f, l) {
    const t = schreibweise(f.text), passt = /inflation|cpi|pce|preis/.test(t) ? /nflation|preise/ : /arbeits|job|payroll/.test(t) ? /Arbeitsmarkt|Jobs/ : /fed|zins|notenbank|powell/.test(t) ? /^Fed-Zins/ : /./, { uz } = l;
    const davor = l.us.findLast((y) => y.t <= l.jetzt && passt.test(y.n)), x = l.us.find((y) => y.t > l.jetzt && passt.test(y.n)), da = uz?.h && l.jetzt - uz.t < 12 * 3600 && passt.test(uz.n) ? uz : null, letzte = da || (davor?.gross && l.jetzt - davor.t < 5400 ? davor : null);
    if (letzte && !/\bwann\b|nachste/.test(t)) { // die Zahl von eben oder von heute
      const e = ergebnis(da, l.seitdem(letzte.t), l.jetzt - letzte.t), satz = { Gut: "Die Zahlen sind gut für Long.", Schlecht: "Die Zahlen sind schlecht für Long.", Steigt: "Der ganze Markt steigt seitdem.", Fällt: "Der ganze Markt fällt seitdem.", Ruhig: "Noch gibt es keine klare Richtung.", Jetzt: "Die Zahlen kommen gerade." }[e.wort];
      return { satz, texte: [e.saetze.filter(Boolean).join(" "), ...(da?.w || []).map((w) => `${w}.`)], wege: [["Rangliste ansehen", `uszahlen=${letzte.t}`, "bilanz"]], mehr: ["Wann kommen die nächsten US-Zahlen?"] };
    }
    if (!l.termine.length) return nochNichts(l);
    if (!x) return { satz: "Dazu ist gerade kein Termin bekannt.", wege: [["Zum Kalender", "kalender", "kalender"]], mehr: ["Wann kommen die nächsten US-Zahlen?"] };
    const [zeilen, dazu] = lesart(x.n, x.soll);
    return { satz: `${x.n}: ${wannGenau(l, x.t)}.`, texte: [zeilen.length ? `${zeilen.map(([, was, heisst]) => `${was}: ${heisst}`).join(". ")}.` : dazu, "Eine halbe Stunde davor und danach kommen keine Kaufsignale."], wege: [["Zum Countdown", `uszahlen=${x.t}`, "uhr"]], mehr: ["Was kommt nächste Woche?", "Was ist die Fed?", "Was ist Inflation?"] };
  },

  offen(f, l) {
    const h = heute(l), tag = tagAus(f, h), we = /wochenende/.test(schreibweise(f.text));
    if (we || (tag > h && l.termine.length)) { // „Hat die Börse am Montag offen?“
      const am = nummer(tag || h), wo = gross(tagWort(tag || h, h)), anders = l.termine.filter((t) => t.a === "b" && t.d === tag), mehr = ["Wann öffnet die Börse?", "Was kommt nächste Woche?"];
      if (we || am === 0 || am === 6) return { satz: `${we ? "Am Wochenende" : wo} sind die Börsen zu.`, texte: [boerse(l)], mehr };
      if (anders.length) return { satz: `${wo} ist es anders:`, teile: [["termine", anders]], mehr };
      const [auf, zu] = boersenzeit(tag);
      return { satz: `${wo} hat die US-Börse von ${auf} bis ${zu} Uhr offen.`, texte: ["Scheine handelt Trade Republic meist von 8 bis 22 Uhr."], mehr };
    }
    if (!l.zeit) return { satz: "Die US-Börse hat Montag bis Freitag offen, von 15:30 bis 22 Uhr.", texte: ["Scheine handelt Trade Republic meist von 8 bis 22 Uhr."], mehr: ["Was ist die Vorbörse?"] };
    const { zeit } = l, tage = l.termine.filter((t) => t.a === "b" && t.d >= heute(l) && t.d <= plus(heute(l), 10));
    return { satz: zeit.offen ? `Die US-Börse hat gerade offen, noch bis ${uhrzeit(zeit.zu)} Uhr.` : `Die US-Börse öffnet ${wannGenau(l, zeit.auf)}.`,
      texte: [`${zeit.wieder ? `Bei Trade Republic geht es wahrscheinlich ${zeit.wieder.replace(/^am Mo (?=\d)/, "am Montag, ")} weiter.` : `Scheine handelt Trade Republic meist von 8 bis 22 Uhr${zeit.bis ? `, heute aber wohl nur bis ${zeit.bis} Uhr` : ""}.`}${zeit.offen ? "" : ` Kaufsignale kommen frühestens ab ${uhrzeit(signalAb(l))} Uhr.`}`, tage.length > 0 && "An diesen Tagen ist es anders:"],
      teile: tage.length ? [["termine", tage]] : [], wege: l.phase === "vor" ? [["Zum Countdown", "boersenstart", "uhr"]] : [], mehr: ["Was kommt nächste Woche?", "Gibt es ein Kaufsignal?"] };
  },

  // ------------------------------------------------------------ Die App selbst
  bilanz(f, l) {
    const [anzahl, quote, summe] = l.stand?.g || [], rb = l.stand?.rb;
    if (!anzahl && !rb) return nochNichts(l);
    const schlecht = rb ? rb[3] < 0 : summe < 0;
    return { satz: schlecht ? "Ehrlich: Auf Dauer verlieren die Kaufsignale Geld." : "Bisher waren die Kaufsignale im Plus.", texte: [rb && `Nachgerechnet mit echten Kursen aus ${rb[0]} Handelstagen: ${Math.round(100 * rb[2])} % Treffer, im Schnitt ${rb[3] < 0 ? "−" : "+"}${zahl(Math.abs(rb[3]), 2)} € pro 50-€-Kauf.`,
      anzahl > 0 && `Seit das System läuft: ${anzahl} ${anzahl === 1 ? "Signal" : "Signale"}, ${Math.round(100 * quote)} % Treffer, zusammen ${euro(summe)}.`, schlecht && "Sieh sie als Spaß und nimm nur Geld, das du nicht brauchst."], wege: [["Alle Trades", "trades", "trades"]], mehr: ["Welcher Hebel ist gefährlich?", "Wie viel soll ich einsetzen?"] };
  },

  system(f, l) {
    const letzte = l.meldungen.find((m) => m.a !== "antwort" && !m.fr), kam = letzte ? `Die letzte Meldung kam ${wannGenau(l, letzte.t)}.` : "", rest = { wege: l.mitteilungen ? [] : [["Mitteilungen einschalten", "mitteilungen", "glocke"]], mehr: ["Gibt es ein Kaufsignal?", "Wann öffnet die Börse?"] }, stille = !l.mitteilungen && "Auf diesem Handy sind die Mitteilungen aus.";
    if (l.wach) return { ...rest, satz: "Das System läuft.", texte: [`Kommt eine Weile nichts, ist das normal: Es meldet sich nur, wenn etwas Wichtiges passiert. ${kam}`, stille], teile: letzte ? [["meldungen", [letzte.i]]] : [] };
    if (l.unklar) return { ...rest, satz: "Einen Moment, die App verbindet sich gerade.", texte: [kam, stille] };
    if (l.phase === "stumm") return { ...rest, satz: l.stand ? "Das System meldet sich gerade nicht." : "Das System hat sich noch nicht gemeldet.", texte: [l.stand ? `Es müsste laufen. ${stumm(l).replace("Es meldet sich gerade nicht. ", "")}` : `Es läuft ${l.zeiten}.`, kam, stille] };
    return { ...rest, satz: "Das System schläft gerade. Das ist normal.", texte: [`Es läuft ${l.zeiten}. Nachts und am Wochenende schaut es ungefähr einmal in der Stunde nach ganz großen Nachrichten.`, kam, stille] };
  },

  mitteilungen: (f, l) => (l.mitteilungen ? { satz: "Auf diesem Handy sind die Mitteilungen an.", texte: ["Unter „Mehr“ kannst du auswählen, was du bekommst, und eine Testmitteilung schicken. Kommt sie nicht an, steht dort auch, was hilft."], wege: [["Einstellungen öffnen", "mehr", "mehr"]] }
    : { satz: "Auf diesem Handy sind die Mitteilungen aus.", texte: ["Ohne sie siehst du Signale erst, wenn du die App öffnest."], wege: [["Einschalten", "mitteilungen", "glocke"]] }),
  freunde: () => ({ satz: "Schick ihnen einfach deinen Link.", texte: ["Du findest ihn unter „Mehr“. Er geht auf iPhone und Android, und der Code steckt schon darin. Fokus und Käufe sieht jeder nur auf dem eigenen Handy."], wege: [["Link teilen", "mehr", "teilen"]] }),
  live: (f) => (/anders|falsch|abweich|stimm/.test(schreibweise(f.text)) ? { satz: "Die App zeigt den Kurs in Dollar von der US-Börse.", texte: ["Trade Republic zeigt die Aktie in Euro, von einer anderen Börse. Deshalb sind die Zahlen nie genau gleich.", "Vor einem Kauf zählt immer der Preis in Trade Republic."] } : { satz: "Ja, die Kurse kommen live von Yahoo.", texte: ["Nur der Chart von TradingView hinkt 15 Minuten hinterher. Vor einem Kauf zählt immer der Preis in Trade Republic."] }),
  quellen: () => ({ satz: "Die Kurse kommen live von Yahoo.", texte: ["Die Nachrichten kommen von Seiten wie CNBC, MarketWatch und Google News, dazu direkt von der US-Notenbank und anderen US-Behörden.", "Das System liest sie mit und ordnet sie nach festen Regeln ein. Dabei kann es sich auch mal irren."], mehr: ["Gibt es Nachrichten?", "Sind die Kurse live?"] }),
  kosten: () => ({ satz: "Die App kostet nichts.", texte: ["Gebühren und Steuern fallen nur bei Trade Republic an, wenn du dort handelst."] }),
  handeln: () => ({ satz: "Nein, kaufen und verkaufen kannst nur du selbst.", texte: ["Die App hat keinen Zugriff auf dein Konto bei Trade Republic. Sie sagt dir nur Bescheid."], mehr: ["Gibt es ein Kaufsignal?"] }),
  ki: (f, l) => ({ satz: "Nein, ich bin keine KI.", texte: ["Ich kenne feste Fragen und suche die Antwort in den Daten deiner App. Was du hier eintippst, bleibt auf deinem Handy."], mehr: beispiele(l).slice(0, 3) }),
  anleitung: (f) => (/verkauf/.test(schreibweise(f.text)) ? { satz: "Verkaufen geht nur in Trade Republic.", texte: ["Öffne dort deinen Schein und tippe auf „Verkaufen“. Das geht meist von 8 bis 22 Uhr.", "Danach tippst du hier bei deinem Kauf auf „Bin raus“."], mehr: ["Soll ich verkaufen?", "Wann öffnet die Börse?"] } : { satz: "In Trade Republic geht das so:", texte: ["Öffne die Aktie, tippe auf „Derivate“, dann auf „Knock-out“ und wähle Long oder Short. Nimm einen Schein, dessen Knock-out zu deinem Hebel passt, und achte auf einen kleinen Spread.", "Danach trägst du ISIN und Einsatz hier bei der Aktie ein."], mehr: ["Was ist ein Knock-out?", "Was ist der Spread?", "Welcher Hebel ist gefährlich?"] }),
  fokus(f, l) {
    if (!f.s.length) return { satz: "Tippe bei einer Aktie auf den Stern.", texte: [STERN], wege: [["Aktien ansehen", "aktien", "stern"]] };
    const neu = f.s.filter((s) => !l.imFokus(s)), wer = (liste) => reihe(liste.map(l.name));
    return { satz: !neu.length ? `${wer(f.s)} ${f.s.length > 1 ? "sind" : "ist"} in deinem Fokus.` : `${neu.length > 1 ? "Sollen" : "Soll"} ${wer(neu)} in deinen Fokus?`, texte: [STERN], teile: f.s.slice(0, 3).map((s) => ["fokus", s]) };
  },
  begriff: (f, l) => erklaeren(f.begriff, l),
  hilfe: (f, l) => ({ satz: "Frag mich etwas zu deinen Aktien.", texte: ["Zum Beispiel, ob es ein Kaufsignal gibt, warum eine Aktie fällt, was heute noch kommt oder was ein Wort bedeutet."], mehr: beispiele(l) }),
  hallo: (f, l) => (/nacht|tschuss|ciao/.test(schreibweise(f.text)) ? { satz: "Bis bald!" } : { satz: "Hallo! Was möchtest du wissen?", mehr: beispiele(l) }),
  danke: (f, l) => ({ satz: "Gern!", mehr: beispiele(l).slice(0, 3) }),
  fremd: (f, l) => ({ satz: `${/^(?:sap|bmw|vw|dax|btc|asml|tsmc|basf|smci|byd|nio|arm|ibm)$/.test(f.fremd) ? f.fremd.toUpperCase() : gross(f.fremd.replace(/^o(?=l$)/, "ö"))} beobachtet das System nicht.`, texte: [`Es schaut nur auf ${l.aktien.length || 16} große US-Aktien${l.aktien.length ? `: ${reihe(l.aktien.map((w) => w.n))}` : ""}.`], mehr: ["Welche Aktie ist am stärksten?", "Gibt es ein Kaufsignal?"] }),
  unklar: (f, l) => ({ satz: "Das habe ich nicht verstanden.", texte: ["Ich bin keine KI und kenne nur einfache Fragen zu Börse und Aktien."], mehr: beispiele(l) }),
};

/** Von wann bis wann hat die US-Börse an diesem Tag offen? Im März und im Herbst verschiebt sich das, weil die USA die Uhr an anderen Tagen umstellen. */
const boersenzeit = (tag) => { const erste = ersteStunde(Date.parse(`${tag}T12:00Z`)); return [`${erste + 5}:30`, erste + 12]; };

/** „Was passiert um 15:30 Uhr?“ tag: an welchem Tag */
function umDieZeit(f, l, tag) {
  const h = heute(l), [auf, zu] = boersenzeit(tag), sagt = f.um.replace(/^0/, "").replace(":00", ""), wege = [["Zum Kalender", "kalender", "kalender"]], mehr = [waskommt(l), "Wann öffnet die Börse?"];
  const da = l.termine.filter((t) => t.u === f.um && (f.wann ? t.d === tag : t.d >= tag && t.d <= plus(tag, 6)) && (t.d > h || t.u >= uhrzeit(l.jetzt)));
  const immer = f.um === auf ? [`Um ${auf} Uhr öffnet die US-Börse.`, "Dann springen die Kurse am wildesten. Kaufsignale kommen erst eine halbe Stunde später."] : f.um === `${zu}:00` ? [`Um ${zu} Uhr schließt die US-Börse.`, "Auch Trade Republic handelt Scheine meist nur bis 22 Uhr."] : f.um === "08:00" ? ["Ab 8 Uhr handelt Trade Republic wieder Scheine.", "Die US-Börse ist dann noch zu. Kaufsignale kommen erst am Nachmittag."] : null;
  if (immer) return { satz: immer[0], texte: [immer[1], da.length > 0 && "Dazu kommt noch:"], teile: da.length ? [["termine", da.slice(0, 3)]] : [], wege: f.um === auf ? [["Börsenstart live", "boersenstart", "start"]] : wege, mehr };
  if (da.length) return { satz: `${gross(tagWort(da[0].d, h))} um ${sagt} Uhr: ${da[0].n}.`, teile: [["termine", da.slice(0, 3)]], wege, mehr };
  return { satz: `Um ${sagt} Uhr steht ${f.wann ? tagWort(tag, h) : "in den nächsten Tagen"} nichts im Kalender.`.replace(/\.( nichts)/, "$1"), wege, mehr };
}

function erklaeren(nr, l) {
  const [, wort, satz, mehr] = BEGRIFFE[nr], fed = wort === "Fed" && l.us.find((x) => x.t > l.jetzt && /^Fed-Zins/.test(x.n));
  return { satz, texte: [mehr, fed && `Die nächste Entscheidung kommt ${wannGenau(l, fed.t)}.`], wege: { ISIN: [["Aktie aussuchen", "aktien", "aktien"]], "Gewinn-Wächter": [["Einstellen", "mehr", "glocke"]], Fokus: [["Aktien ansehen", "aktien", "stern"]], Fed: fed ? [["Zum Countdown", `uszahlen=${fed.t}`, "uhr"]] : [] }[wort] || [],
    mehr: { "Knock-out": ["Was ist ein Hebel?", "Welcher Hebel ist gefährlich?"], Hebel: ["Was ist ein Knock-out?", "Welcher Hebel ist gefährlich?"], Long: ["Was ist Short?", "Was ist ein Hebel?"], Short: ["Was ist Long?", "Was ist ein Hebel?"], Schein: ["Was ist ein Knock-out?", "Was ist ein Hebel?"], Inflation: ["Wann kommt die nächste Inflationszahl?"], Kerninflation: ["Wann kommt die nächste Inflationszahl?"], Arbeitsmarktbericht: ["Wann kommt der nächste Arbeitsmarktbericht?"], Quartalszahlen: ["Welche Zahlen kommen als Nächstes?"], VIX: ["Wie ist die Stimmung?"], Nasdaq: ["Wie steht der Nasdaq?"], "S&P 500": ["Wie steht der S&P 500?"] }[wort] || [] };
}

/** „Soll ich Meta behalten?“, aber es ist gar kein Kauf eingetragen. */
function ohneKauf(f, l) {
  const [s] = f.s, n = l.name(s), signal = signalZu(l, s);
  return { satz: `Zu ${n} hast du keinen Kauf eingetragen.`, texte: [signal && `Das Kaufsignal vom System (${lang(signal.r)}) läuft noch, mit ${euro(gewinn(l, signal))} bei 50 €.`, `Trag deinen mit ISIN und Einsatz ein. Dann sage ich dir, was fürs Behalten und was fürs Verkaufen spricht.${l.wach ? "" : ` ${nurWach(l)}`}`,
    l.eigene.length > 0 && `Eingetragen ist gerade: ${reihe(l.eigene.map((p) => `${p.n} ${lang(p.r)}`))}.`], teile: [["zeile", s], ["warum", s]], wege: [["Kauf eintragen", `schein=${s}`, "stift"]], mehr: [`Was ist mit ${n}, Long oder Short?`, `Warum bewegt sich ${n}?`] };
}

/** Zwei oder mehr Aktien nebeneinander */
function vergleich(f, l) {
  const da = f.s.filter((s) => l.kurs(s)).sort((a, b) => l.kurs(b).v - l.kurs(a).v), wie = (s) => { const p = meinKauf(l, s), x = signalZu(l, s); return `${l.name(s)}: ${p ? `dein ${lang(p.r)}-Kauf, ungefähr ${euro(gewinn(l, p))}` : `${lang(x.r)}-Signal läuft`}`; };
  if (da.length < 2) return da.length ? ANTWORTEN.aktie({ ...f, s: da }, l) : nochNichts(l);
  const mit = da.filter((s) => meinKauf(l, s) || signalZu(l, s));
  return { satz: `${l.name(da[0])} ${ruht(l) || l.phase === "nach" ? "lief" : "läuft"} ${l.phase === "vor" ? "vor dem Start" : vonWann(l)} besser als ${reihe(da.slice(1).map(l.name))}.`, texte: [mit.length ? `${mit.map(wie).join(". ")}.` : "Ein Kaufsignal gibt es bei keiner davon.", l.phase !== "offen" && l.phase !== "stumm" && nachStart(l)],
    teile: da.map((s) => ["zeile", s]), leise: f.zukunft ? "Wie es weitergeht, kann niemand sicher sagen." : "", mehr: da.slice(0, 2).map((s) => `Warum bewegt sich ${l.name(s)}?`) };
}

/** Warum fällt der ganze Markt? Dazu die neuesten Nachrichten, die in dieselbe Richtung gehen. */
function warumMarkt(f, l) {
  const a = ANTWORTEN.markt({ ...f, zukunft: false }, l), v = l.markt("QQQ"), seit = l.jetzt - (ruht(l) ? 96 : 20) * 3600;
  if (v === undefined || !l.stand) return a;
  const passt = Math.abs(v) < 0.002 ? [] : l.meldungen.filter((m) => l.istNachricht(m) && !m.s && m.t > seit && l.gut(m) * v > 0).slice(0, 2).map((m) => m.i);
  return { ...a, texte: [...a.texte, Math.abs(v) < 0.002 ? "So kleine Bewegungen sind normal, dafür gibt es meistens keinen Grund." : passt.length ? "Diese Nachrichten passen dazu:" : "Eine große Nachricht, die dazu passt, kam nicht."], teile: [...(passt.length ? [["meldungen", passt]] : []), ...rang(l, 2)], mehr: ["Was kommt nächste Woche?", "Wie ist die Stimmung?", "Gibt es ein Kaufsignal?"] };
}

/** Fragen zum Antippen, die gerade passen */
export function beispiele(l) {
  if (!l.stand) return ["Wann öffnet die Börse?", "Was ist ein Knock-out?", "Was ist ein Hebel?", "Wie kaufe ich einen Schein?"];
  const [p] = l.eigene, s = p?.s || l.aktie, n = s ? l.name(s) : "Nvidia", d = s && l.bewegung(s), liste = [];
  if (p) liste.push(`Soll ich ${n} behalten?`, `Was wäre, wenn ${n} 1 % ${p.r === "SHORT" ? "fällt" : "steigt"}?`);
  liste.push(l.phase === "offen" ? "Gibt es ein Kaufsignal?" : l.phase === "vor" ? "Wie wird der Börsenstart?" : "Wann öffnet die Börse?");
  if (d && Math.abs(d.v) >= 0.005) liste.push(`Warum ${d.war ? `ist ${n} ${d.v > 0 ? "gestiegen" : "gefallen"}` : `${d.v > 0 ? "steigt" : "fällt"} ${n}`}?`);
  else liste.push(`Was ist mit ${n}?`);
  liste.push(waskommt(l), `Wann ist ${n} am wildesten?`, "Welcher Hebel ist gefährlich?", "Was ist ein Knock-out?");
  return liste.slice(0, 6);
}

/** f: von verstehen (fragen.js) · l: was die App gerade weiß (frageLage in app.js).
 *  Rückgabe: { satz: die Antwort in einem Satz, texte: was dazugehört, teile: Karten [[Art, Wert] …] (siehe frageblatt.js), wege: Knöpfe [[Wort, wohin, Symbol] …],
 *              leise: Hinweis, mehr: Fragen zum Antippen } */
export function antworten(f, l) {
  const was = f.tun && /^(?:aktie|signal)$/.test(f.was) && l.eigene.some((p) => !f.s.length || f.s.includes(p.s)) ? "behalten" : f.was; // „Was soll ich machen?“ mit einem offenen Kauf
  const a = { texte: [], teile: [], wege: [], leise: "", mehr: [], ...(ANTWORTEN[was] || ANTWORTEN.unklar)(f, l) };
  return { ...a, satz: fest(a.satz), leise: fest(a.leise), texte: a.texte.filter(Boolean).map((x) => fest(x.trim())).filter(Boolean) };
}
