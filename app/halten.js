// „Behalten oder raus?“: Was spricht bei deinem Kauf gerade fürs Behalten, was fürs Verkaufen? Feste Regeln, die jeder nachlesen kann: Trend, Markt,
// Nachrichten, Knock-out, dein Plan, Uhrzeit und Termine. Jeder Grund legt ein bis drei Gewichte auf die Waage. Eine Vorhersage ist das nicht.
// Gerechnet wird nur hier auf dem Handy, bei jedem neuen Kurs.
import { el, symbol } from "./ansicht.js";
import { prozent, zahl } from "./chart.js";
import { rendite } from "./rechner.js";
import { ueberlebt } from "./spruenge.js";
import { lage as waechterLage } from "./waechter.js";

const KLAR = 2; // ab so vielen Gewichten Unterschied neigt sich die Waage deutlich genug für ein Urteil
const GLEICH = 30; // Minuten vor Börsenschluss: Ab dann geht es um die Frage, ob du den Schein über Nacht hältst
const UEBLICH = 0.02; // So weit bewegt sich eine große Aktie an einem Tag, falls der Kalender es noch nicht genauer weiß
// Aus der üblichen Tagesbewegung (vom höchsten zum tiefsten Kurs) wird die Schwankung: während des Handels und über einen ganzen Tag samt Nacht.
// Mit Zufallskursen ausgemessen: Die Knock-out-Gefahr unten trifft damit auf wenige Prozentpunkte genau.
const HANDEL = 1.75, TAG = 1.42;
const FRISCH = 6 * 3600; // Sekunden: So lange zählt eine Nachricht
const BREIT = new Set(["LLY", "JPM", "DIS"]); // hängen eher am breiten Markt als am Nasdaq
const GROSS = /Zinsentscheid|Pressekonferenz|Arbeitsmarkt|Inflation/; // diese Termine bewegen den ganzen Markt

const teile = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", weekday: "short", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
/** Sekunden seit 1970 → { tag: „2026-12-28“, um: „15:30“, wort: „Mo“ } in Deutschland */
function uhr(t) {
  const x = Object.fromEntries(teile.formatToParts(t * 1000).map((y) => [y.type, y.value]));
  return { tag: `${x.year}-${x.month}-${x.day}`, um: `${x.hour}:${x.minute}`, wort: x.weekday.replace(".", "") };
}
const plus = (tag, tage) => new Date(Date.parse(tag) + tage * 864e5).toISOString().slice(0, 10);
const wochenende = (tag) => [0, 6].includes(new Date(tag).getUTCDay());
const datum = (tag) => `${["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"][new Date(tag).getUTCDay()]} ${tag.slice(8)}.${tag.slice(5, 7)}.`;

/** Verteilungsfunktion der Normalverteilung, auf sieben Stellen genau. */
function phi(x) {
  const t = 1 / (1 + 0.3275911 * (Math.abs(x) / Math.SQRT2)), e = Math.exp((-x * x) / 2);
  const rest = 0.5 * e * t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))));
  return x < 0 ? rest : 1 - rest;
}

/** Wie wahrscheinlich berührt der Kurs den Knock-out, wenn er nur zufällig schwankt? Dieselbe Formel wie barriere_formel in risikomodell.py.
 *  weg: so weit ist er entfernt (0,013 = 1,3 %) · schwankung: so stark schwankt der Kurs bis dahin (Standardabweichung) */
export function gefahr(weg, schwankung, short) {
  if (weg <= 0) return 1;
  if (schwankung <= 0 || (!short && weg >= 1)) return 0;
  return Math.min(1, 2 * phi((short ? -Math.log(1 + weg) : Math.log(1 - weg)) / schwankung));
}

/** „ungefähr in 3 von 10 Fällen“ */
const faelle = (x) => (x >= 0.95 ? "fast immer" : x < 0.05 ? "fast nie" : `ungefähr in ${Math.round(x * 10) || 1} von 10 Fällen`);
/** „1,3 %“, unter einem Prozent „0,62 %“ */
const stellen = (x) => `${zahl(100 * x, x < 0.0095 ? 2 : 1)}\u00a0%`;
const geld = (x) => `${x < 0 ? "−" : "+"}${zahl(Math.abs(x), 0)}\u00a0€`;

/** Wie es mit dem Handel weitergeht. bz: [Start, ab wann Kaufsignale kommen, Schluss] der laufenden oder nächsten US-Sitzung · boerse: die Zeilen aus dem
 *  Kalender zu Feiertagen und kurzen Tagen. Scheine handelt Trade Republic meist von 8 bis 22 Uhr, auch wenn die US-Börse zu ist.
 *  rest: dieser Teil der Sitzung kommt noch · davor: Schluss der Sitzung davor · weiter: Dann lässt sich nach der Sitzung wieder verkaufen, lang: dazwischen
 *  liegt mehr als eine Nacht · bis: so lange hat Trade Republic heute nur offen · wieder: Es hat gerade zu, dann geht es weiter */
export function sitzung(bz, jetzt, boerse) {
  if (!bz) return null;
  const steht = (tag, wort) => wochenende(tag) || boerse.some((b) => b.d === tag && wort.test(b.n)), dort = (tag) => steht(tag, /^(US-Börse|Börsen) geschlossen/);
  const hier = (tag) => steht(tag, /^(Trade Republic wohl zu|Börsen geschlossen)/), naechster = (tag, schritt = 1, ruht = hier) => { do tag = plus(tag, schritt); while (ruht(tag)); return tag; };
  const abstand = (von, nach) => (Date.parse(nach) - Date.parse(von)) / 1000;
  let [auf, , zu] = bz;
  while (jetzt >= zu) { // Der Stand ist alt, weil das System schläft: Dann geht es um die nächste Sitzung
    const tag = uhr(auf).tag;
    auf += abstand(tag, naechster(tag, 1, dort));
    zu = auf + 6.5 * 3600;
  }
  const heute = uhr(jetzt), start = uhr(auf), schluss = uhr(zu), offen = jetzt >= auf, danach = naechster(schluss.tag), kurz = /^Trade Republic wohl nur bis (\d+) Uhr/.exec(boerse.find((b) => b.d === heute.tag && /nur bis/.test(b.n))?.n || "")?.[1] || "";
  const frueh = !hier(heute.tag) && heute.um < "08:00", dicht = frueh || hier(heute.tag) || heute.um >= (kurz ? `${kurz}:00` : "22:00"), am = (tag) => (tag === plus(heute.tag, 1) ? "morgen" : `am ${datum(tag)}`);
  return { auf, zu, offen, heute, naechster, rest: offen ? (zu - jetzt) / (zu - auf) : 1, minuten: (zu - jetzt) / 60, schluss: schluss.um, tag: schluss.tag, start: start.tag === heute.tag ? `um ${start.um}` : `am ${start.wort} um ${start.um}`,
    davor: auf - 17.5 * 3600 - abstand(naechster(start.tag, -1, dort), start.tag) + 864e2, weiter: am(danach), lang: danach > plus(schluss.tag, 1), bis: dicht ? "" : kurz, wieder: !dicht ? "" : `${frueh ? "heute" : am(naechster(heute.tag))} ab 8 Uhr` };
}

/**
 * Alle Gründe und das Urteil.
 * l: { p: dein Kauf, kurs, v: Bewegung am Tag (0,01 = 1 %), vorher: Kurs vor einer Stunde oder beim Start, seit: „in der letzten Stunde“ …, ueblich: so weit
 *      bewegt sich die Aktie an einem gewöhnlichen Tag, markt: [[Name, v], …], meldungen: neueste zuerst { i, t, a, s, titel, gut: 1 | −1 | 0, richtung }, stufe:
 *      vom Gewinn-Wächter, signal: „LONG“, „SHORT“ oder „“, bz, jetzt (Sekunden), termine: Zeilen aus dem Kalender, spruenge: nach den letzten Zahlen,
 *      frisch: Kommen gerade Kurse an? }
 * Ergebnis: { urteil: „behalten“ | „raus“ | „offen“ | „wertlos“ | „unklar“, summe, gruende: [{ art, punkte, titel, text, link, bild }], gefahr, zeit }
 * punkte > 0 spricht fürs Behalten, < 0 fürs Verkaufen, 0 = spielt gerade keine Rolle
 */
export function abwaegen(l) {
  const { p, kurs, jetzt } = l, short = p.r === "SHORT", vz = short ? -1 : 1, gruende = [], dazu = (art, punkte, bild, titel, text, link = "") => gruende.push({ art, punkte, bild, titel, text, link });
  const ueblich = l.ueblich || UEBLICH, termine = l.termine || [], zeit = sitzung(l.bz, jetzt, termine.filter((t) => t.a === "b")), offen = zeit?.offen ?? false;
  const r = rendite(p, kurs), weg = p.ko ? vz * (1 - p.ko / kurs) : 1, damals = (t) => { const x = uhr(t); return x.tag === uhr(jetzt).tag ? x.um : `${datum(x.tag)}, ${x.um}`; };
  if (offen && l.frisch === false) return { urteil: "unklar", summe: 0, gruende: [], gefahr: 0, zeit }; // mit einem alten Kurs wäre das Urteil geraten
  if (p.ko && weg <= 0 && offen) return { urteil: "wertlos", summe: -4, gruende: [], gefahr: 1, zeit };

  // Knock-out: Wie oft wird er bis zum Schluss berührt, wenn die Aktie so schwankt wie sonst? Kurz vor Schluss zählt die Nacht und der Tag danach mit
  const nacht = offen && zeit.minuten <= GLEICH, g = p.ko ? gefahr(weg, Math.hypot(offen ? (ueblich / HANDEL) * Math.sqrt(zeit.rest) : 0, !offen || nacht ? ueblich / TAG : 0), short) : 0;
  if (p.ko) {
    const wann = nacht ? "bis zum Schluss am nächsten Handelstag" : zeit && (offen || zeit.tag === zeit.heute.tag) ? `bis ${zeit.schluss}` : "bis zum nächsten Börsenschluss";
    dazu("ko", g >= 0.5 ? -3 : g >= 0.3 ? -2 : g >= 0.15 ? -1 : 1, "knall", weg <= 0 ? "Schon hinter dem Knock-out" : g >= 0.5 ? "Knock-out sehr nah" : g >= 0.3 ? "Knock-out nah" : g >= 0.15 ? "Knock-out in Reichweite" : "Knock-out weit genug weg",
      weg <= 0 ? `Der Kurs steht gerade ${short ? "darüber" : "darunter"}. Tut er das auch, wenn die US-Börse öffnet, ist der Schein wertlos.`
        : `Er ist noch ${stellen(weg)} entfernt. ${nacht ? "Hältst du ihn über Nacht und schwankt" : "Schwankt"} ${p.n} so wie sonst, ist der Schein ${wann} ${faelle(g)} wertlos.`);
  }

  // Dein Plan: Ziel, Stop und Gewinn-Wächter
  const fehlt = (x) => stellen(Math.abs(x / kurs - 1)), ziel = vz * (kurs - p.z) >= 0, stop = vz * (kurs - p.st) <= 0, bester = short ? Math.min(p.mx ?? p.e, kurs) : Math.max(p.mx ?? p.e, kurs);
  const w = waechterLage(l.stufe === "aus" ? "normal" : l.stufe, { ...p, mx: bester, gk: null });
  if (ziel) dazu("plan", -3, "ziel", "Dein Ziel ist erreicht", `Verkaufst du jetzt, sind es ungefähr ${geld(r * p.b)}. So war es geplant.`);
  else if (stop) dazu("plan", -3, "stopp", `Der Kurs ist ${short ? "über" : "unter"} deinem Stop`, "Nach deinem Plan wärst du schon draußen. Jetzt verkaufen rettet, was noch da ist.");
  else if (w.grenze !== null && vz * (kurs - w.grenze) <= 0) dazu("plan", -2, "glocke", "Der Gewinn schrumpft", `Du warst schon ${prozent(w.hoch, 0)} im Plus, jetzt sind es noch ${prozent(r, 0)}.`);
  else dazu("plan", 1, "ziel", "Dein Plan läuft noch", `Bis zum Ziel fehlen ${fehlt(p.z)}, bis zum Stop ${fehlt(p.st)}.`);

  // Trend: heute und in der letzten Stunde, gemessen daran, was für diese Aktie viel ist
  const zug = (x, ab) => (x === null || Math.abs(x) < ab ? 0 : Math.sign(x) * vz), stunde = l.vorher ? kurs / l.vorher - 1 : null, heute = zug(l.v, 0.25 * ueblich), eben = zug(stunde, 0.15 * ueblich), trend = heute + eben;
  const beide = [`${offen ? "heute" : "zuletzt"} ${prozent(l.v)}`, stunde !== null && `${l.seit} ${prozent(stunde)}`].filter(Boolean).join(", ");
  dazu("trend", trend, trend * vz < 0 || (!trend && l.v < 0) ? "faellt" : "aktien", trend > 0 ? "Der Trend ist auf deiner Seite" : trend < 0 ? "Der Trend läuft gegen dich" : heute ? "Der Trend dreht gerade" : "Kein klarer Trend", `${p.n}: ${beide}.`);

  // Der ganze Markt zieht die einzelne Aktie meist mit
  const markt = l.markt?.find(([name]) => (BREIT.has(p.s) ? /S&P/ : /Nasdaq/).test(name)) || l.markt?.[0], wind = markt ? zug(markt[1], 0.004) : 0;
  if (markt) dazu("markt", wind, "globus", wind > 0 ? "Rückenwind vom Markt" : wind < 0 ? "Gegenwind vom Markt" : "Der Markt bewegt sich kaum", `${markt[0]} ${prozent(markt[1])}.${wind ? ` Das zieht ${p.n} meist mit.` : ""}`);

  // Nachrichten: die neueste zur Aktie und die neueste zum ganzen Markt, frische zählen doppelt
  const ab = Math.min(jetzt - FRISCH, zeit && jetzt < zeit.auf + 3600 ? zeit.davor : jetzt), frisch = l.meldungen.filter((m) => m.gut && m.t > ab); // vor dem Start zählt alles seit dem letzten Schluss
  for (const [art, m, wen] of [["news", frisch.find((x) => x.s === p.s), p.n], ["marktnews", frisch.find((x) => !x.s), "den Markt"]]) {
    if (!m) continue;
    const dafuer = m.gut * vz > 0, wer = m.a === "trump" ? "Ein Trump-Beitrag" : "Eine Nachricht";
    dazu(art, (dafuer ? 1 : -1) * (jetzt - m.t < 3600 && art === "news" ? 2 : 1), m.a === "trump" ? "sprecher" : "zeitung", `${wer} spricht ${dafuer ? "für" : "gegen"} dich`, `${damals(m.t)}: ${m.titel}. Das ist eher ${m.gut > 0 ? "gut" : "schlecht"} für ${wen}.`, `#m=${m.i}`);
  }
  if (!frisch.some((x) => x.s === p.s)) dazu("news", 0, "zeitung", "Keine wichtige Nachricht", `In den letzten Stunden kam nichts zu ${p.n}, das den Kurs klar bewegt.`);

  // Was das System selbst sagt
  const verkauft = l.meldungen.find((m) => m.a === "verkauf" && m.s === p.s && m.t > p.t && m.richtung === p.r);
  if (l.signal && l.signal !== p.r) dazu("signal", -2, "stand", `Das System sagt gerade ${short ? "Long" : "Short"}`, `Es hat ein Kaufsignal in die andere Richtung offen.`, `#aktie=${p.s}`);
  else if (l.signal) dazu("signal", 1, "stand", "Das Signal des Systems läuft noch", `Es hält ${p.n} ${short ? "Short" : "Long"} ebenfalls noch.`);
  else if (verkauft) dazu("signal", -2, "stand", "Das System ist schon draußen", `${damals(verkauft.t)}: ${verkauft.titel}.`, `#m=${verkauft.i}`);

  // Uhrzeit: Über Nacht kann der Kurs springen, und niemand kann etwas tun
  if (zeit) {
    if (zeit.wieder) dazu("zeit", 0, "uhr", "Verkaufen geht gerade nicht", `Trade Republic handelt Scheine wahrscheinlich erst wieder ${zeit.wieder}.${offen ? "" : ` Die US-Börse öffnet ${zeit.start}.`}`);
    else if (zeit.bis) dazu("zeit", -3, "uhr", `Trade Republic hat heute wohl nur bis ${zeit.bis} Uhr offen`, `Danach kannst du wahrscheinlich erst ${zeit.weiter} wieder verkaufen. Die US-Börse handelt so lange weiter, und der Knock-out gilt.`);
    else if (offen && zeit.minuten <= 60) {
      dazu("zeit", (nacht ? -2 : -1) - (zeit.lang ? 1 : 0), "uhr", nacht ? "Die Börse schließt gleich" : "Bald ist Börsenschluss",
        `Noch ${Math.max(1, Math.round(zeit.minuten))} Minuten. Weiter geht es erst ${zeit.weiter}, und bis dahin kann der Kurs über den Knock-out springen.`);
    } else if (!offen) dazu("zeit", -1, "uhr", "Die US-Börse ist gerade zu", `Sie öffnet ${zeit.start}. Springt der Kurs dann über den Knock-out, ist der Schein sofort wertlos.`);
  }

  // Quartalszahlen: Der Sprung kommt, wenn die Börse zu ist. letzter = an diesem Tag kommst du zuletzt noch davor heraus. Ohne Uhrzeit gilt der frühere
  let hart = ziel || stop || Boolean(zeit?.bis); // dann heißt es immer „Eher raus“
  const zahlen = zeit && termine.find((t) => t.a === "z" && t.s === p.s && t.d >= zeit.tag && !(t.d === zeit.tag && offen && /^vor/.test(t.z || "")));
  if (zahlen) {
    const letzter = /^nach/.test(zahlen.z || "") || (!zahlen.z && offen && zahlen.d === zeit.tag) ? zahlen.d : zeit.naechster(zahlen.d, -1), q = l.spruenge || [], gut = q.length && p.ko && weg > 0 ? ueberlebt(q, p.ko / kurs - 1) : -1;
    const spaet = letzter < zeit.tag || (letzter === zeit.tag && zeit.minuten <= 180);
    hart ||= spaet;
    if (letzter <= zeit.naechster(zeit.tag)) {
      dazu("zahlen", spaet ? -3 : letzter === zeit.tag ? -1 : 0, "bilanz", letzter < zeit.tag ? "Vor dem Start kommen Quartalszahlen" : letzter === zeit.tag ? `Quartalszahlen: Raus bis spätestens ${zeit.schluss}` : "Bald kommen Quartalszahlen",
        `${zahlen.d === zeit.heute.tag ? "Heute" : datum(zahlen.d)}${zahlen.z ? ` ${zahlen.z}` : ""}${zahlen.v ? " (voraussichtlich)" : ""}. ${gut < 0 ? "Danach springt der Kurs oft weit." : `Nach den letzten ${q.length} Zahlen ${gut ? `hätte dein Schein ${gut === q.length ? "jedes" : `nur ${gut}`} Mal überlebt.` : "wäre dein Schein jedes Mal wertlos gewesen."}`}`);
    }
  }
  // Wirtschaftstermine von heute: kurz davor ist es ein Glücksspiel
  if (zeit) {
    const minuten = (um) => (Number(um.slice(0, 2)) - Number(zeit.heute.um.slice(0, 2))) * 60 + Number(um.slice(3)) - Number(zeit.heute.um.slice(3));
    const heutige = termine.filter((t) => t.a === "w" && t.d === zeit.heute.tag && t.u && minuten(t.u) > 0), gleich = heutige.filter((t) => minuten(t.u) <= (GROSS.test(t.n) ? 60 : 20)).sort((a, b) => GROSS.test(b.n) - GROSS.test(a.n))[0], x = gleich || heutige[0];
    if (x) dazu("termin", gleich ? (GROSS.test(x.n) ? -2 : -1) : 0, "kalender", `${gleich ? "Gleich kommt" : "Heute noch"}: ${x.n.replace("USA: ", "")}`, gleich ? `Um ${x.u}, in ${minuten(x.u)} Minuten. Dann springen die Kurse oft hin und her.` : `Um ${x.u}. Kurz davor zählt das hier mit.`);
  }

  const summe = gruende.reduce((s, x) => s + x.punkte, 0);
  gruende.sort((a, b) => Math.abs(b.punkte) - Math.abs(a.punkte));
  return { urteil: hart || summe <= -KLAR ? "raus" : summe >= KLAR ? "behalten" : "offen", summe: hart ? Math.min(summe, -KLAR) : summe, gruende, gefahr: g, zeit };
}

const WORT = { behalten: "Eher behalten", raus: "Eher raus", offen: "Steht auf der Kippe", wertlos: "Ausgeknockt", unklar: "Kein frischer Kurs" }, TON = { behalten: "hoch", raus: "runter", offen: "warm", wertlos: "runter", unklar: "" };
const ZAHL = ["", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun"], gross = (text) => text[0].toUpperCase() + text.slice(1);

/** Ein Satz unter dem Urteil. */
export function begruendung({ urteil, gruende }) {
  if (urteil === "wertlos") return "Der Kurs hat den Knock-out erreicht. Der Schein ist damit wertlos.";
  if (urteil === "unklar") return "Das System meldet sich gerade nicht, und es kommen keine Live-Kurse an. Schau in Trade Republic nach.";
  const dafuer = gruende.filter((x) => x.punkte > 0).length, dagegen = gruende.filter((x) => x.punkte < 0).length, wichtig = gruende.find((x) => (urteil === "behalten" ? x.punkte > 0 : x.punkte < 0));
  const sagen = (n) => `${gross(ZAHL[n])} ${n === 1 ? "Grund spricht" : "Gründe sprechen"}`, halten = "fürs Behalten", raus = "fürs Verkaufen";
  const satz = !dafuer && !dagegen ? "Gerade spricht nichts dafür und nichts dagegen." : !dafuer ? `${sagen(dagegen)} ${raus}, keiner ${halten}.` : `${sagen(dafuer)} ${halten}, ${!dagegen ? "keiner" : dagegen === 1 ? "einer" : ZAHL[dagegen]} ${raus}.`;
  return `${satz}${wichtig ? ` Am meisten zählt: ${wichtig.titel}.` : ""}`;
}

/** Was der Schein gerade wert ist und ob du ihn loswirst. l: was abwaegen bekommt, x: was dabei herauskam. „“ = nichts mehr, oder es ist nicht bekannt. */
export function erloes(l, x) {
  const r = x.gruende.length ? rendite(l.p, l.kurs) : -1, wert = `ungefähr ${zahl(l.p.b * (1 + r), 0)}\u00a0€`, plus = `(${geld(l.p.b * r)})`;
  return r <= -1 ? "" : x.zeit?.wieder ? `Dein Schein ist gerade ${wert} wert ${plus}. Verkaufen kannst du ihn wahrscheinlich erst wieder ${x.zeit.wieder}.` : `Verkaufst du jetzt, bekommst du ${wert} ${plus}.`;
}

/** Die Waage und die Listen darunter. Sie bleiben dieselben Elemente und gehen mit jedem Kurs mit. */
export class Halten {
  /** lage(s): was abwaegen braucht, null = zu dieser Aktie gibt es keinen Kauf · still(): Es liegt gerade ein Finger auf dem Bildschirm */
  constructor(lage, still) {
    Object.assign(this, { lage, still, seiten: new Map(), kacheln: new Map(), auszuege: new Map() });
  }

  _waage(klein) {
    const schale = (seite, wort) => { const gewichte = el("div", { class: "gewichte" }); return [gewichte, el("div", { class: `schale ${seite}` }, symbol("schale", "schnur"), gewichte, !klein && el("span", null, wort))]; };
    const [raus, links] = schale("raus", "Raus"), [halten, rechts] = schale("behalten", "Behalten"), arm = el("div", { class: "arm" }, links, rechts);
    return { raus, halten, arm, e: el("div", { class: `waage ${klein ? "klein" : ""}`, ...(klein ? { "aria-hidden": "true" } : { role: "img" }) }, el("i", { class: "fuss" }), arm) };
  }

  _wiegen(waage, { summe, gruende, urteil }) {
    waage.arm.style.setProperty("--winkel", `${Math.max(-14, Math.min(14, summe * 3.5)).toFixed(1)}deg`);
    waage.e.dataset.urteil = urteil;
    for (const [e, seite] of [[waage.raus, -1], [waage.halten, 1]]) {
      const n = Math.min(9, gruende.filter((x) => x.punkte * seite > 0).reduce((s, x) => s + Math.abs(x.punkte), 0));
      while (e.childElementCount > n) e.lastChild.remove();
      while (e.childElementCount < n) e.append(el("i"));
    }
  }

  /** Der Knopf beim Kauf: das Urteil in einer Zeile, Antippen zeigt die Gründe. */
  kachel(s) {
    if (!this.kacheln.has(s)) {
      const waage = this._waage(true), wort = el("b"), text = el("p");
      this.kacheln.set(s, { waage, wort, text, e: el("a", { class: "karte tipp waagkarte", href: `#halten=${s}` }, waage.e, el("div", null, el("small", null, "Behalten oder raus?"), wort, text), symbol("weiter", "symbol leise")) });
    }
    this.auffrischen(s);
    return this.kacheln.get(s).e;
  }

  /** Für „Frag die App“: die Gründe von beiden Seiten, die am meisten zählen. */
  auszug(s) {
    if (!this.auszuege.has(s)) this.auszuege.set(s, { zeilen: new Map(), folge: "", e: el("div", { class: "karte gruende", hidden: true }) });
    this.auffrischen(s);
    return this.auszuege.get(s).e;
  }

  /** Die Teile der Seite: oben Waage und Urteil, darunter die Listen. */
  seite(s) {
    if (!this.seiten.has(s)) {
      const waage = this._waage(false), wort = el("h1"), satz = el("p", { class: "satz-dazu" }), geldwert = el("p", { class: "jetzt-wert" });
      const block = (klasse, titel) => { const liste = el("div", { class: "gruende" }); return { liste, e: el("section", { class: `karte ${klasse}`, hidden: true }, el("h2", null, titel), liste), folge: "" }; };
      const listen = [block("dafuer", "Spricht fürs Behalten"), block("dagegen", "Spricht fürs Verkaufen"), block("egal", "Spielt gerade keine Rolle")];
      this.seiten.set(s, { waage, wort, satz, geldwert, listen, zeilen: new Map(), oben: el("section", { class: "abwaegung" }, el("p", { class: "leise" }, "Behalten oder raus?"), waage.e, wort, satz, geldwert) });
    }
    this.auffrischen(s);
    const { oben, listen } = this.seiten.get(s);
    return { oben, listen: listen.map((b) => b.e) };
  }

  /** Alles, was gerade zu sehen ist. */
  sichtbare() {
    for (const [s, k] of this.kacheln) if (k.e.isConnected) this.auffrischen(s);
    for (const [s, x] of this.seiten) if (x.oben.isConnected) this.auffrischen(s);
    for (const [s, x] of this.auszuege) if (x.e.isConnected && !this.kacheln.get(s)?.e.isConnected) this.auffrischen(s);
  }

  auffrischen(s) {
    const l = this.lage(s), da = [this.kacheln.get(s), this.seiten.get(s)], auszug = this.auszuege.get(s);
    if (!l || (!da.some(Boolean) && !auszug)) return;
    const x = abwaegen(l), setzen = (e, text) => { if (e.textContent !== text) e.textContent = text; };
    const [kachel, seite] = da, dafuer = x.gruende.filter((g) => g.punkte > 0).length, dagegen = x.gruende.filter((g) => g.punkte < 0).length;
    for (const teil of da) {
      if (!teil) continue;
      this._wiegen(teil.waage, x);
      setzen(teil.wort, WORT[x.urteil]);
      teil.wort.className = `wort ${TON[x.urteil]}`;
    }
    if (kachel) setzen(kachel.text, x.gruende.length ? `${dafuer || "Nichts"} fürs Behalten, ${dagegen || "nichts"} fürs Verkaufen` : x.urteil === "wertlos" ? "Der Knock-out ist erreicht." : "Schau in Trade Republic nach.");
    if (auszug) this._einsetzen(auszug, auszug.e, auszug.e, x.gruende.filter((g) => g.punkte).slice(0, 4), auszug.zeilen);
    if (!seite) return;
    setzen(seite.satz, begruendung(x));
    setzen(seite.geldwert, erloes(l, x));
    seite.waage.e.setAttribute("aria-label", `Waage: ${dafuer} Gründe fürs Behalten, ${dagegen} fürs Verkaufen`);
    const auswahl = [(g) => g.punkte > 0, (g) => g.punkte < 0, (g) => !g.punkte];
    seite.listen.forEach((b, i) => this._einsetzen(b, b.liste, b.e, x.gruende.filter(auswahl[i]), seite.zeilen));
  }

  /** Diese Gründe in die Liste. block.folge: welche gerade dastehen. */
  _einsetzen(block, liste, karte, gruende, zeilen) {
    const folge = gruende.map((g) => g.art).join();
    gruende.forEach((g) => this._zeile(zeilen, g));
    if (folge === block.folge || (block.folge && this.still())) return; // unter dem Finger tauscht nichts den Platz
    block.folge = folge;
    liste.replaceChildren(...gruende.map((g) => zeilen.get(g.art).e));
    karte.hidden = !gruende.length;
  }

  /** Eine Zeile je Grund. Sie bleibt dieselbe, auch wenn sich die Zahlen darin ändern oder der Grund die Seite wechselt. */
  _zeile(zeilen, g) {
    const art = g.link ? "a" : "div";
    if (zeilen.get(g.art)?.art !== art) {
      const z = { art, bild: el("span", { class: "merkmal" }), titel: el("b"), text: el("p"), staerke: el("span", { class: "staerke" }), was: "" };
      z.e = el(art, { class: "grund" }, z.bild, el("div", null, z.titel, z.text), z.staerke);
      zeilen.get(g.art)?.e.replaceWith(z.e);
      zeilen.set(g.art, z);
    }
    const z = zeilen.get(g.art), was = `${g.bild} ${g.punkte}`;
    if (z.titel.textContent !== g.titel) z.titel.textContent = g.titel;
    if (z.text.textContent !== g.text) z.text.textContent = g.text;
    if (g.link && z.e.getAttribute("href") !== g.link) z.e.setAttribute("href", g.link);
    if (z.was === was) return;
    z.was = was;
    z.bild.replaceChildren(symbol(g.bild));
    z.e.dataset.seite = g.punkte > 0 ? "dafuer" : g.punkte < 0 ? "dagegen" : "egal";
    const n = Math.min(3, Math.abs(g.punkte));
    z.staerke.replaceChildren(...(n ? [...[1, 2, 3].map((i) => el("i", { class: i <= n ? "an" : "" })), el("span", { class: "vorlesen" }, ["", "zählt etwas", "zählt viel", "zählt sehr viel"][n])] : []));
  }
}
