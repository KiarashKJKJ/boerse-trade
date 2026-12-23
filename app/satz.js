// Der Satz oben auf der Startseite: Er sagt in zwei, drei Zeilen, wie du gerade stehst. Feste Regeln, sonst nichts.
import { prozent, zahl } from "./chart.js";

const TAGE = { Mo: "Montag", Di: "Dienstag", Mi: "Mittwoch", Do: "Donnerstag", Fr: "Freitag", Sa: "Samstag", So: "Sonntag" };
const dick = (text) => ({ dick: text });
const geld = (x, stellen = 2) => dick(`${zahl(Math.abs(x), stellen)}\u00a0€`);
const mitVorzeichen = (x, stellen = 2) => dick(`${Math.abs(x) < 0.5 * 10 ** -stellen ? "±" : x > 0 ? "+" : "−"}${zahl(Math.abs(x), stellen)}\u00a0€`);

/** Wann die US-Börse wieder öffnet, aus der Zeile des Systems („Feiertag: Weihnachten · US-Börse öffnet am Mo um 15:30“). */
export function oeffnung(zeile = "") {
  const [, tag = "", um = ""] = /öffnet (?:am (\S+) )?um (\d\d:\d\d)/.exec(zeile) || [];
  return { tag, um, feiertag: /^Feiertag/.test(zeile) };
}

/** Wie ist die Lage? „vor“, „offen“, „nach“ und „zu“ kommen vom System. Dazu kommt „verbinden“ (die App ist gerade erst aufgegangen)
 *  und „stumm“: Das System müsste laufen, meldet sich aber nicht. alter: so viele Sekunden ist der Stand alt. heute: „Mo“ … „So“,
 *  betrieb: Läuft das System um diese Zeit sonst? */
export function phaseVon({ stand, laeuft, wartet, alter, heute, betrieb }) {
  if (!stand) return wartet ? "verbinden" : "stumm";
  if (laeuft) return stand.ph || "zu";
  if (stand.aus) return alter > 5 * 86400 || (betrieb && !wartet && alter > 3600 && oeffnung(stand.l).tag === heute) ? "stumm" : "zu";
  if (wartet) return alter < 2400 ? stand.ph || "zu" : "verbinden";
  return "stumm";
}

/** Ein offener Kauf (eigen) oder ein offenes Signal des Systems in Worten. */
function position(p, eigen, { phase, kurs, rendite, stand, wann }) {
  const k = kurs(p.s), preis = k?.kurs ?? p.k, r = rendite(p, preis), euro = r * (p.b || 50), short = p.r === "SHORT", wer = p.n + (short ? " Short" : "");
  const drueber = (grenze) => (short ? preis <= grenze : preis >= grenze), strecke = (grenze) => dick(`${zahl(Math.abs(preis - grenze))}\u00a0${p.w || "$"}`);
  const ton = euro < 0 ? "runter" : "hoch", seite = euro < 0 ? "Minus" : "Plus";
  const betrag = (ende) => (eigen ? ["Du liegst ", geld(euro), ` im ${seite}${ende}`] : ["Mit 50\u00a0€ wären es ", mitVorzeichen(euro), ende]);
  if (phase === "zu" || (phase === "stumm" && !k?.live)) {
    return { ton, zeilen: [phase === "zu" ? ["Die US-Börse ist zu."] : ["Letzter Stand ", dick(wann(stand.t)), ":"],
      eigen ? [`Mit ${wer} liegst du`] : [`${wer} mit 50\u00a0€:`], eigen ? [geld(euro), ` im ${seite}.`] : [mitVorzeichen(euro), "."]] };
  }
  if (p.ko && !(short ? preis < p.ko : preis > p.ko) && phase === "offen") return { ton: "runter", zeilen: [[`${wer} ist ausgeknockt.`], ["Der Schein ist damit wertlos."]] };
  if (drueber(p.z)) return { ton, zeilen: [[`${wer} ist am Ziel.`], betrag(".")] };
  if (!drueber(p.st)) return { ton, zeilen: [[`${wer} ist ${short ? "über" : "unter"} dem Stop.`], betrag(".")] };
  const lauf = r >= 0.05 ? "läuft gut" : r > -0.05 ? "bewegt sich kaum" : eigen ? "läuft gegen dich" : "läuft schlecht";
  return { ton, zeilen: [[`${wer} ${lauf}.`], betrag(","), euro < 0 ? ["bis zum Stop sind es ", strecke(p.st), "."] : ["bis zum Ziel fehlen ", strecke(p.z), "."]] };
}

/** Mehrere auf einmal: nur die Summe. */
function mehrere(liste, eigen, { kurs, rendite }) {
  const euro = liste.reduce((summe, p) => summe + rendite(p, kurs(p.s)?.kurs ?? p.k) * (p.b || 50), 0), ton = euro < 0 ? "runter" : "hoch";
  return { ton, zeilen: eigen ? [["Du hast ", dick(`${liste.length} Käufe`), " offen."], ["Zusammen ", geld(euro), ` im ${euro < 0 ? "Minus" : "Plus"}.`]]
    : [["Es laufen ", dick(`${liste.length} Signale`), "."], ["Mit je 50\u00a0€ wären es ", mitVorzeichen(euro), "."]] };
}

/**
 * lage: { phase, stand, eigene, signale (offene, die neuesten zuerst), aktie (Kürzel, zu dem es ohne Kauf etwas zu sagen gibt), name(s),
 *         kurs(s) → { kurs, v, live } | null, rendite(p, kurs), heute („Mo“ … „So“), vonHeute (ist der Stand von heute?), wann(t), zeiten }
 * Ergebnis: { zeilen: [[Text, { dick: Text }, …], …], ton: „hoch“, „runter“ oder „“ }
 */
export function satz(lage) {
  const { phase, stand, eigene, signale, aktie, name, kurs, heute, vonHeute, wann, zeiten } = lage;
  if (phase === "verbinden") return { ton: "", zeilen: [["Einen Moment,"], ["die App verbindet sich."]] };
  if (!stand) return { ton: "", zeilen: [["Warte auf das System."], [`Es läuft ${zeiten}.`]] };
  if (eigene.length) return eigene.length > 1 ? mehrere(eigene, true, lage) : position(eigene[0], true, lage);
  if (signale.length && phase !== "stumm") return signale.length > 1 ? mehrere(signale, false, lage) : position(signale[0], false, lage);
  if (phase === "stumm") return { ton: "", zeilen: [["Das System meldet sich"], ["gerade nicht."], ["Letzter Stand ", dick(wann(stand.t)), "."]] };

  const k = aktie && kurs(aktie), nasdaq = kurs("^IXIC"), ton = !k || Math.abs(k.v) < 0.0005 ? "" : k.v < 0 ? "runter" : "hoch";
  const werte = [k && [`${name(aktie)} steht `, dick(prozent(k.v)), nasdaq ? "," : "."], nasdaq && [k ? "der Nasdaq " : "Der Nasdaq steht ", dick(prozent(nasdaq.v)), "."]].filter(Boolean);
  if (phase === "offen") {
    const vorbei = stand.w.length > 0 && stand.w.every((w) => w.nur === "-");
    return { ton, zeilen: [[vorbei ? "Heute kommt kein Signal mehr." : "Gerade kein Kaufsignal."], ...werte] };
  }
  const { tag, um, feiertag } = oeffnung(stand.l), gleich = !tag || tag === heute;
  if (feiertag && vonHeute) return { ton, zeilen: [["Feiertag in den USA."], ["Die Börse öffnet am"], [dick(`${TAGE[tag] || tag} um ${um}`), "."]] };
  if (vonHeute && (phase === "nach" || (phase === "zu" && tag && !gleich && stand.e?.length))) {
    const summe = (stand.e || []).reduce((s, [, , euro]) => s + euro, 0);
    return { ton: stand.e?.length ? (summe < 0 ? "runter" : "hoch") : ton, zeilen: [["Für heute ist Schluss."], ...(stand.e?.length ? [["Mit je 50\u00a0€ pro Signal"], ["wären es ", mitVorzeichen(summe, 0), "."]] : [["Heute gab es kein Signal."]])] };
  }
  if (!um) return { ton, zeilen: [["Die US-Börse ist zu."], ...werte] };
  if (gleich) return { ton, zeilen: [["Die US-Börse öffnet"], ["heute um ", dick(um), "."], ...(k && phase === "vor" ? [[`${name(aktie)} steht `, dick(prozent(k.v)), "."]] : [])] };
  return { ton, zeilen: [["Die US-Börse ist zu."], [`Sie öffnet am ${TAGE[tag] || tag}`], ["um ", dick(um), "."]] };
}
