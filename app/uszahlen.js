// „US-Zahlen“: der Countdown bis zur nächsten Inflationszahl, zum Arbeitsmarktbericht oder zum Zinsentscheid. Danach groß, ob sie gut oder schlecht
// war und welche Aktien seitdem laufen. Die Termine stehen im Kalender (kalender.js). Was herauskam, schickt das System im Stand (sofort.py) als „uz“:
//   t wann · n was · b { Kürzel: Kurs davor } · sobald die Werte da sind: h Überschrift, r +1 gut, −1 schlecht, 0 der Kurs entscheidet, w die Werte in Worten
import { el, symbol } from "./ansicht.js";
import { dauer } from "./boersenstart.js";
import { prozent } from "./chart.js";
import { Rennen } from "./rennen.js";

const OHNE = /\bRede\b|konferenz|Protokoll|EZB|Euro/; // Termine ohne eine US-Zahl, nach der alle Kurse auf einmal springen (wie NUR_REDEN in sofort.py)
const FED = /^Fed-Zinsentscheid/, JOBS = /^(?:Arbeitsmarktbericht|Neue Jobs)/, PREISE = /^(?:Inflationsdaten|Kerninflation|Erzeugerpreise)/, GROSS = /^(?:Fed-Zinsentscheid|Arbeitsmarktbericht|Inflationsdaten|Kerninflation)/;
const VORHER = { gross: 6 * 3600, sonst: 3600 }, NACHHER = 90 * 60; // Sekunden: so lange davor und danach steht die Karte auf der Startseite
const RING = 3600; // in der letzten Stunde füllt sich der Ring
const DEUTLICH = 0.0025; // ab dieser Bewegung im Nasdaq gilt: Der Markt hat sich entschieden
const FRISCH = 45; // so alt darf der letzte eigene Kurs vor der Zahl höchstens sein, sonst zählt der vom System
const KOMMT = 20 * 60; // so lange heißt es „Die Zahlen kommen gerade“, danach entscheidet auch ohne sie der Kurs

const berlin = (wie) => { const f = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", ...wie }); return (t) => f.format(t * 1000); };
const uhrzeit = berlin({ hour: "2-digit", minute: "2-digit" }), datum = berlin({ year: "numeric", month: "2-digit", day: "2-digit" }), langerTag = berlin({ weekday: "long", day: "2-digit", month: "2-digit" });
const genau = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Berlin", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

/** „2027-01-13“ und „14:30“ in Deutschland → Sekunden seit 1970 */
export function zeitpunkt(tag, um) {
  const roh = Date.parse(`${tag}T${um}:00Z`), t = Object.fromEntries(genau.formatToParts(roh).map((x) => [x.type, Number(x.value)]));
  return (2 * roh - Date.UTC(t.year, t.month - 1, t.day, t.hour, t.minute)) / 1000;
}

/** Die US-Zahlen aus den Zeilen des Kalenders: t wann, n was, x Erklärung, soll und zuletzt aus „Prognose 0,2 %, zuletzt 0,3 %“, gross: bewegt den ganzen Markt. */
export function zahlentermine(zeilen = []) {
  return zeilen.filter((z) => z.a === "w" && z.u && !OHNE.test(z.n)).map((z) => {
    const [, soll = "", zuletzt = ""] = /^(?:Prognose (.+?))?(?:(?:, |^)zuletzt (.+))?$/.exec(z.z || "") || [];
    return { t: zeitpunkt(z.d, z.u), n: z.n, x: z.x || "", soll, zuletzt, gross: GROSS.test(z.n) };
  });
}

/** „in 14:59“, „in 5:10 Std“, ab einem Tag „in 6 Tagen“ */
export const bis = (sekunden) => { const tage = Math.floor(sekunden / 86400); return `in ${!tage ? dauer(sekunden) : tage === 1 ? "einem Tag" : `${tage} Tagen`}`; };
const fest = (text) => text.replace(/ (?=%|Tsd|Mio|Uhr)/g, "\u00a0").replace(/\bum /g, "um\u00a0"); // „0,2 %“ und „um 14:30 Uhr“ nicht in zwei Zeilen

/** Wie man die Zahl liest: [[„hoch“ oder „runter“, was herauskommt, was das meistens heißt] …], dahinter ein Satz. */
export function lesart(n, soll) {
  if (PREISE.test(n)) return [[["runter", soll ? `Mehr als ${soll}` : "Mehr als erwartet", "eher schlecht für Long"], ["hoch", soll ? `Weniger als ${soll}` : "Weniger als erwartet", "eher gut für Long"]], "Steigen die Preise stark, bleiben die Zinsen länger hoch. Das mag die Börse nicht."];
  if (FED.test(n)) return [[["hoch", "Zinsen runter", "eher gut für Long"], ["runter", "Zinsen rauf", "eher schlecht für Long"]], "Rechnen alle schon damit, zählt mehr, was der Fed-Chef eine halbe Stunde später dazu sagt."];
  if (JOBS.test(n)) return [[], "Hier ist vorher nicht klar, was gut ist: Viele neue Jobs zeigen, dass die Wirtschaft läuft. Dann bleiben aber auch die Zinsen länger hoch. Deshalb entscheidet der Kurs."];
  return [[], "Hier ist vorher nicht klar, was gut ist. Je weiter die Zahl von der Prognose weg liegt, desto stärker springen die Kurse."];
}

/** „Kerninflation (PCE) zum Vormonat: 0,4 %, erwartet 0,2 %, zuletzt 0,3 % → höher als erwartet“ → [Name, Wert, „erwartet 0,2 %, zuletzt 0,3 %“, Urteil] */
export function wert(text) {
  const [vorn, urteil = ""] = text.split(" → "), [, name, zahl, rest = ""] = /^(.*?): (.*?)(?:, ((?:erwartet|zuletzt) .*))?$/.exec(vorn) || [];
  return name ? [name, zahl, rest, urteil] : [vorn, "", "", urteil];
}

/** Was herauskam, in einem Wort und zwei Sätzen: { art: „gut“, „schlecht“, „offen“ oder „wartet“, wort, dazu, saetze }. uz: siehe oben, markt: So weit ging der Nasdaq seitdem. */
export function ergebnis(uz, markt, seit) {
  const da = Number.isFinite(markt), klar = da && Math.abs(markt) >= DEUTLICH, weg = da && prozent(markt), richtung = markt > 0 ? "steigt" : "fällt";
  if (!uz?.h && seit < KOMMT && !klar) return { art: "wartet", wort: "Jetzt", dazu: "Die Zahlen kommen gerade", saetze: ["Gleich steht hier, ob sie gut oder schlecht sind."] };
  const nasdaq = !da ? "" : klar ? `Der Nasdaq ${richtung} seitdem: ${weg}.` : `Der Nasdaq bewegt sich seitdem kaum: ${weg}.`, kopf = uz?.h ? `${uz.h}.` : seit < KOMMT ? "Die Zahlen kommen gerade, der Kurs ist schon schneller." : "";
  if (uz?.r) return { art: uz.r > 0 ? "gut" : "schlecht", wort: uz.r > 0 ? "Gut" : "Schlecht", dazu: "für Long", saetze: [kopf, klar && markt * uz.r < 0 ? `Aber der Nasdaq ${richtung} trotzdem: ${weg}. Es zählt der Kurs.` : nasdaq] };
  return { art: klar ? (markt > 0 ? "gut" : "schlecht") : "offen", wort: klar ? (markt > 0 ? "Steigt" : "Fällt") : "Ruhig", dazu: klar ? "der ganze Markt" : "noch keine klare Richtung", saetze: [kopf, nasdaq] };
}

export class USZahlen {
  /** lage(): { termine: Zeilen aus dem Kalender, stand, kurs(s) → { kurs }, unter(s) → was unter dem Namen steht (eigener Kauf), still: Es liegt ein Finger auf dem Bildschirm } */
  constructor(lage) {
    Object.assign(this, { lage, wahl: 0, rennen: new Rennen(), davor: { t: 0, kurse: new Map() }, alle: [], von: null, wecker: 0, sichtbar: false, art: "", gesagt: "", gezeigt: "" });
    const ring = () => el("i", { "aria-hidden": "true" });
    Object.assign(this, { zeit: el("b"), wort: el("span"), satz: el("p", { class: "startsatz" }), markt: el("span", { class: "leise" }), titel: el("h2"), hinweis: el("p", { class: "leise" }), kartenTitel: el("b"), kartenText: el("p"), davorTeil: el("div"), werte: el("div") });
    this.uhr = el("div", { class: "uhrwerk", role: "timer" }, ring(), this.zeit, this.wort);
    this.kleineUhr = el("div", { class: "uhrwerk klein", "aria-hidden": "true" }, ring());
    this.oben = el("section", { "aria-label": "US-Zahlen" }, this.uhr, this.satz);
    this.liste = el("section", { class: "karte" }, el("header", null, this.titel, this.markt), this.rennen.element, this.hinweis);
    this.karteElement = el("a", { class: "karte tipp startkarte", href: "#uszahlen" }, this.kleineUhr, el("div", null, this.kartenTitel, this.kartenText), symbol("weiter", "symbol leise"));
  }

  get uz() { const uz = this.lage().stand?.uz; return uz && Date.now() / 1000 - uz.t < 12 * 3600 ? uz : null; }

  /** Alle Termine, die noch kommen, und davor der letzte, solange es dazu etwas zu sehen gibt. */
  termine(jetzt = Date.now() / 1000) {
    const { termine } = this.lage(), { uz } = this;
    if (termine !== this.von) Object.assign(this, { von: termine, alle: zahlentermine(termine) });
    const liste = uz && !this.alle.some((x) => Math.abs(x.t - uz.t) < 90) ? [...this.alle, { t: uz.t, n: uz.n, x: "", soll: "", zuletzt: "", gross: true }].sort((a, b) => a.t - b.t) : this.alle;
    const letzter = liste.findLast((x) => x.t <= jetzt);
    return liste.filter((x) => x.t > jetzt || (x === letzter && (jetzt - x.t < NACHHER || Math.abs(x.t - uz?.t) < 90)));
  }

  /** Der Termin, um den es gerade geht: 90 Minuten lang der letzte, sonst der nächste. */
  aktuell(jetzt = Date.now() / 1000) { return this.termine(jetzt).find((x) => jetzt - x.t < NACHHER) || null; }

  /** Jeder neue Kurs kommt hier vorbei: der letzte, bevor die Zahl da ist, ist die Null für die Rangliste. */
  gesehen({ symbol: s, kurs, zeit }) {
    const t = this.kommt || 0, rest = t - zeit / 1000;
    if (rest <= 0 || rest > FRISCH) return;
    if (this.davor.t !== t) this.davor = { t, kurse: new Map() };
    this.davor.kurse.set(s, kurs);
  }

  /** So weit ging es seit der Zahl. null: Einer der beiden Kurse fehlt. */
  seitdem(s, t) {
    const vorher = (this.davor.t === t && this.davor.kurse.get(s)) || (Math.abs((this.uz?.t || 0) - t) < 90 && this.uz.b?.[s]), k = this.lage().kurs(s);
    return vorher && k ? k.kurs / vorher - 1 : null;
  }

  dran(jetzt = Date.now() / 1000) {
    const x = this.aktuell(jetzt);
    return Boolean(x) && x.t - jetzt < (x.gross ? VORHER.gross : VORHER.sonst);
  }

  /** Seit dem letzten Zeichnen der Startseite ist die Karte dazugekommen oder weggefallen. */
  faellig() { return this.dran() !== this.sichtbar; }

  /** Für die Startseite: nur am Tag der Zahl, sonst null. */
  karte() {
    this.sichtbar = this.dran();
    return this.sichtbar ? this.immer() : null;
  }

  /** Für den Kalender: immer, mit dem nächsten Termin. */
  immer() {
    if (!this.aktuell()) return null;
    this._los(this.oben.isConnected);
    return this.karteElement;
  }

  /** Die Teile der Seite. wahl: Zeitpunkt eines Termins, 0 = um den es gerade geht. null: Der Kalender ist noch nicht da. */
  seite(wahl = 0) {
    this.wahl = Number(wahl) || 0;
    if (!this.gewaehlt()) return null;
    this._los(true);
    return { oben: this.oben, davor: this.davorTeil, werte: this.werte, liste: this.liste };
  }

  gewaehlt() { return this.termine().find((x) => x.t === this.wahl) || this.aktuell(); }

  _los(seite) {
    this.rennen.neu();
    this.auffrischen(false, seite);
    clearTimeout(this.wecker);
    this.wecker = setTimeout(() => this._takt(), 60);
  }

  _takt() {
    if (![this.oben, this.karteElement].some((e) => e.isConnected)) return; // niemand sieht hin
    if (!document.hidden) this.auffrischen();
    this.wecker = setTimeout(() => this._takt(), 1010 - (Date.now() % 1000));
  }

  auffrischen(sofort = false, seite = this.oben.isConnected) {
    const jetzt = Date.now() / 1000, dran = this.aktuell(jetzt), x = this.gewaehlt();
    this.kommt = this.termine(jetzt).find((y) => y.t > jetzt)?.t || 0;
    if (dran) this._karte(dran, jetzt);
    if (x && seite) this._seite(x, jetzt, sofort);
  }

  _stand(x, jetzt) {
    const rest = x.t - jetzt, uz = Math.abs((this.uz?.t || 0) - x.t) < 90 ? this.uz : null, markt = rest > 0 ? null : this.seitdem("QQQ", x.t);
    return { rest, uz, markt, aus: rest > 0 ? null : ergebnis(uz, markt ?? NaN, -rest), grad: rest <= 0 ? 360 : 360 * Math.max(0, 1 - rest / RING) };
  }

  _ring(e, { grad, aus }) {
    e.style.setProperty("--grad", `${grad.toFixed(1)}deg`);
    for (const art of ["gut", "schlecht", "offen", "wartet"]) e.classList.toggle(art, aus?.art === art);
  }

  _karte(x, jetzt) {
    const setzen = (e, text) => { if (e.textContent !== text) e.textContent = text; }, stand = this._stand(x, jetzt), { rest, aus } = stand, heute = datum(x.t) === datum(jetzt);
    this._ring(this.kleineUhr, stand);
    if (!aus) {
      setzen(this.kartenTitel, fest(`${x.n} ${bis(Math.ceil(rest))}`));
      return setzen(this.kartenText, fest(`${heute ? "Heute" : langerTag(x.t)} um ${uhrzeit(x.t)} Uhr.${x.soll ? ` Erwartet ${x.soll}${x.zuletzt && `, zuletzt ${x.zuletzt}`}.` : ""}`));
    }
    const liste = this._rangliste(x.t), vorne = liste.length > 1 ? [liste[0], liste.at(-1)].sort((a, b) => Math.abs(b.v) - Math.abs(a.v)).map((a) => `${a.n} ${prozent(a.v)}`).join(", ") : "";
    setzen(this.kartenTitel, aus.art === "wartet" ? `${x.n}: Die Zahlen kommen gerade` : stand.uz?.h || `${x.n}: ${aus.wort === "Ruhig" ? "kaum Bewegung" : `Der Markt ${aus.wort.toLowerCase()}`}`);
    setzen(this.kartenText, fest([stand.uz?.r ? `${aus.wort} für Long.` : "", vorne ? `Seitdem: ${vorne}` : "Hier siehst du, wer losläuft."].filter(Boolean).join(" ")));
  }

  _rangliste(t) {
    return (this.lage().stand?.w || []).map((w) => ({ s: w.s, n: w.n, v: this.seitdem(w.s, t) })).filter((a) => a.v !== null).sort((a, b) => b.v - a.v);
  }

  _seite(x, jetzt, sofort) {
    const { unter, still } = this.lage(), setzen = (e, text) => { if (e.textContent !== text) e.textContent = text; }, stand = this._stand(x, jetzt), { rest, uz, markt, aus } = stand, heute = datum(x.t) === datum(jetzt);
    this._ring(this.uhr, stand);
    const art = `${x.t} ${aus?.art || "vor"}`;
    if (this.art.startsWith(`${x.t} `) && art !== this.art && !/ vor$/.test(art)) { // jetzt ist sie da, oder jetzt steht fest, wie sie war
      this.uhr.classList.add("los");
      setTimeout(() => this.uhr.classList.remove("los"), 2600);
      sofort = true;
    }
    this.art = art;
    const zeit = aus ? aus.wort : dauer(Math.ceil(rest));
    setzen(this.zeit, zeit);
    this.uhr.classList.toggle("lang", !aus && zeit.length > 5);
    this.uhr.classList.toggle("wort", Boolean(aus));
    setzen(this.wort, fest(aus ? aus.dazu : `bis ${heute ? "heute" : langerTag(x.t)} um ${uhrzeit(x.t)}`));
    const saetze = [uz?.h ? "" : x.n, ...(aus?.saetze || [])].filter(Boolean), schluessel = JSON.stringify(saetze); // das Wichtigste zuerst: was es ist oder was herauskam
    if (schluessel !== this.gesagt) {
      this.gesagt = schluessel;
      this.satz.replaceChildren(...saetze.map((z, i) => el("span", null, i ? fest(z) : el("b", null, z), " ")));
    }
    this._davor(x, aus);
    this._werte(uz);
    this.liste.hidden = !aus;
    if (!aus) return;
    const liste = this._rangliste(x.t);
    setzen(this.titel, `Seit ${uhrzeit(x.t)} Uhr`);
    setzen(this.markt, markt === null ? "" : `Nasdaq ${prozent(markt)}`);
    setzen(this.hinweis, liste.length ? "In den ersten Minuten drehen die Kurse oft noch einmal. Kaufsignale machen bis eine halbe Stunde nach den Zahlen Pause." : "Die Kurse dazu kommen gleich.");
    this.rennen.zeigen(liste, { unter: (a) => unter(a.s), sofort, still });
  }

  /** Vor der Zahl: worum es geht, was erwartet wird und wie man sie liest. */
  _davor(x, aus) {
    const schluessel = aus ? "" : JSON.stringify(x);
    if (schluessel === this.gezeigt) return;
    this.gezeigt = schluessel;
    if (aus) return this.davorTeil.replaceChildren();
    const [zeilen, satz] = lesart(x.n, x.soll), feld = (wort, zahl) => el("div", null, el("small", null, wort), el("b", null, zahl));
    this.davorTeil.replaceChildren(
      el("div", { class: "karte" }, x.x && el("p", null, x.x), x.soll ? el("div", { class: "daten zwei" }, feld("Erwartet", x.soll), x.zuletzt && feld("Zuletzt", x.zuletzt)) : el("p", { class: "leise" }, FED.test(x.n) ? "Was erwartet wird, steht meistens ein paar Tage vorher hier." : "Die Prognose steht meistens erst in der Woche davor hier.")),
      el("div", { class: "karte lesart" }, el("h2", null, "So liest du die Zahl"), zeilen.map(([art, was, heisst]) => el("p", null, el("i", { class: `tupfen ${art}` }), el("b", null, was), ` ist ${heisst}.`)), el("p", { class: "leise" }, satz)),
      el("div", { class: "karte warnung" }, symbol("warnung"), el("p", null, "In der Sekunde springen die Kurse oft stark. Ein Schein mit hohem Hebel kann sofort wertlos sein, auch wenn du die Zahl richtig geraten hast.")));
  }

  /** Die Werte, sobald sie da sind. */
  _werte(uz) {
    const zeilen = (uz?.w || []).map(wert), schluessel = JSON.stringify(zeilen);
    if (this.werte.dataset.stand === schluessel) return;
    this.werte.dataset.stand = schluessel;
    this.werte.replaceChildren(...(zeilen.length ? [el("div", { class: "karte liste" }, zeilen.map(([name, zahl, rest, urteil]) => el("div", { class: "zeile" }, el("div", { class: "wer" }, el("b", null, name), rest && el("small", null, rest)),
      el("div", { class: "was" }, zahl && el("b", null, zahl), urteil && el("small", null, urteil)))))] : []));
  }
}
