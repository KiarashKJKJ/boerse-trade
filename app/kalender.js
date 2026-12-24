// Kalender: Quartalszahlen, US-Wirtschaftstermine und Tage mit anderen Börsenzeiten. Die Termine kommen fertig vom System (app_kalender.py):
// d Tag · u Uhrzeit · a Art (z, w, b) · n Titel oder Firma · s Kürzel · z Zusatz · x Erklärung · v 1 = Tag nur geschätzt
import { el, symbol } from "./ansicht.js";

const ARTEN = { "": "Alles", z: "Zahlen", w: "Wirtschaft", b: "Börse" }, BILD = { z: "bilanz", w: "boerse", b: "uhr" };
const WOCHE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"], ZEILEN = 12; // so viele Termine stehen gleich da, der Rest auf Antippen
const utc = (o) => new Intl.DateTimeFormat("de-DE", { timeZone: "UTC", ...o }), MONAT = utc({ month: "long", year: "numeric" }), LANG = utc({ weekday: "long", day: "2-digit", month: "2-digit" });
const berlin = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });

// Tage sind Texte wie „2027-01-27“: Die lassen sich vergleichen und haben keine Zeitzone
const plus = (tag, tage) => new Date(Date.parse(tag) + tage * 864e5).toISOString().slice(0, 10);
const wochentag = (tag) => (new Date(tag).getUTCDay() + 6) % 7; // Montag ist 0
/** Heute in Deutschland und wie spät es dort ist: ["2026-12-24", "17:50"] */
function jetzt() {
  const t = Object.fromEntries(berlin.formatToParts(Date.now()).map((x) => [x.type, x.value]));
  return [`${t.year}-${t.month}-${t.day}`, `${t.hour}:${t.minute}`];
}
const kurz = (tag, heute) => (tag === heute ? "Heute" : tag === plus(heute, 1) ? "Morgen" : `${WOCHE[wochentag(tag)]} ${tag.slice(8)}.${tag.slice(5, 7)}.`);
const lang = (tag, heute) => (tag <= plus(heute, 1) ? kurz(tag, heute) : LANG.format(new Date(tag)));

export class Kalender {
  /** imFokus(s): Steht die Aktie gerade im Fokus? */
  constructor(imFokus) {
    Object.assign(this, { imFokus, daten: null, art: "", monat: "", tag: "", anzahl: ZEILEN, element: el("div") });
  }

  /** Neue Termine vom System. false: Die kennt die App schon. */
  annehmen(daten) {
    if (!Array.isArray(daten?.k) || daten.t <= (this.daten?.t || 0)) return false;
    this.daten = daten;
    return true;
  }

  /** Was noch kommt, auf Wunsch nur bis zu diesem Tag. */
  _kommend(bis = "9999") {
    const [heute, uhr] = jetzt();
    return (this.daten?.k || []).filter((t) => t.d <= bis && (t.d > heute || (t.d === heute && (t.u || "24") >= uhr)));
  }

  // ------------------------------------------------------------ Seite
  /** Diesen Tag zeigen, „“ = wieder ab heute. */
  waehlen(wunsch) {
    const tag = /^\d{4}-\d\d-\d\d$/.test(wunsch) ? wunsch : "";
    Object.assign(this, { tag, monat: (tag || jetzt()[0]).slice(0, 7), anzahl: ZEILEN });
    this.zeigen();
  }

  /** Über Nacht offen geblieben: „Heute“ ist inzwischen ein anderer Tag. */
  vonGestern() {
    return Boolean(this.daten) && this.gezeichnet !== jetzt()[0];
  }

  _blaettern(um) {
    const [heute] = jetzt(), ziel = plus(`${this.monat}-15`, um * 30).slice(0, 7);
    if (ziel < heute.slice(0, 7) || ziel > this.daten.bis.slice(0, 7)) return;
    Object.assign(this, { monat: ziel, tag: "", anzahl: ZEILEN });
    this.zeigen();
  }

  zeigen() {
    const [heute] = jetzt();
    if (!this.daten) return this.element;
    this.gezeichnet = heute;
    if (this.tag < heute || this.tag > this.daten.bis) this.tag = "";
    if (this.monat < heute.slice(0, 7) || this.monat > this.daten.bis.slice(0, 7)) this.monat = heute.slice(0, 7);
    const termine = this.daten.k.filter((t) => t.d >= heute && (!this.art || t.a === this.art));
    const fokus = document.activeElement?.closest?.("[data-tun]")?.dataset.tun; // wer mit Tastatur oder VoiceOver bedient, bleibt auf seinem Knopf
    this.element.replaceChildren(this._filter(), this._monat(termine, heute), ...this._liste(termine, heute));
    if (fokus) this.element.querySelector(`[data-tun="${fokus}"]`)?.focus({ preventScroll: true });
    return this.element;
  }

  _knopf(tun, attribute, was, ...inhalt) {
    return el("button", { type: "button", daten: { tun }, ...attribute, onclick: was }, ...inhalt);
  }

  _filter() {
    return el("div", { class: "filter", role: "group", "aria-label": "Termine filtern" }, Object.entries(ARTEN).map(([art, name]) =>
      this._knopf(`art${art}`, { "aria-pressed": String(art === this.art) }, () => { Object.assign(this, { art, anzahl: ZEILEN }); this.zeigen(); }, art && el("i", { class: `tupfen art-${art}` }), name)));
  }

  _monat(termine, heute) {
    const erster = `${this.monat}-01`, montag = plus(heute, -wochentag(heute)), ab = montag > erster ? montag : erster; // ganz vergangene Wochen braucht niemand mehr
    const tage = [], { bis } = this.daten, woran = new Map();
    for (const t of termine) woran.set(t.d, (woran.get(t.d) || new Set()).add(t.a));
    for (let tag = ab; tag.startsWith(this.monat); tag = plus(tag, 1)) {
      const arten = ["b", "w", "z"].filter((a) => woran.get(tag)?.has(a)), anzahl = arten.length && termine.filter((t) => t.d === tag).length;
      tage.push(this._knopf(tag, { class: tag === heute ? "heute" : wochentag(tag) > 4 ? "frei" : "", disabled: tag < heute || tag > bis, "aria-pressed": String(tag === this.tag),
        "aria-label": `${lang(tag, heute)}, ${anzahl ? `${anzahl} ${anzahl === 1 ? "Termin" : "Termine"}` : "kein Termin"}` }, () => this.waehlen(tag === this.tag ? "" : tag),
        el("b", null, String(Number(tag.slice(8)))), el("span", null, arten.map((a) => el("i", { class: `art-${a}` })))));
    }
    const pfeil = (um, wort, zu) => this._knopf(`um${um}`, { "aria-label": wort, disabled: zu }, () => this._blaettern(um), symbol(um < 0 ? "zurueck" : "weiter"));
    const gitter = el("div", { class: "tage" }, WOCHE.map((t) => el("small", { "aria-hidden": "true" }, t)), Array.from({ length: wochentag(ab) }, () => el("small")), tage);
    let finger = null; // damit blättern
    gitter.addEventListener("touchstart", (e) => { finger = e.touches.length === 1 ? e.touches[0] : null; }, { passive: true });
    gitter.addEventListener("touchend", (e) => {
      const x = finger ? e.changedTouches[0].clientX - finger.clientX : 0, y = finger ? e.changedTouches[0].clientY - finger.clientY : 0;
      if (Math.abs(x) > 45 && Math.abs(x) > 2 * Math.abs(y)) this._blaettern(x < 0 ? 1 : -1);
    }, { passive: true });
    return el("section", { class: "karte monat", "aria-label": "Monat" },
      el("header", null, el("h2", null, MONAT.format(new Date(erster))),
        (this.tag || this.monat !== heute.slice(0, 7)) && this._knopf("heute", { class: "zu-heute" }, () => this.waehlen(""), "Heute"),
        pfeil(-1, "Voriger Monat", this.monat === heute.slice(0, 7)), pfeil(1, "Nächster Monat", this.monat === bis.slice(0, 7))),
      gitter);
  }

  _liste(termine, heute) {
    const ab = this.tag || (this.monat > heute.slice(0, 7) ? `${this.monat}-01` : heute), nachTag = new Map(this.tag ? [[ab, []]] : []);
    for (const t of termine) if (t.d >= ab) nachTag.set(t.d, [...(nachTag.get(t.d) || []), t]);
    const teile = [];
    let gezeigt = 0, rest = 0;
    for (const [tag, liste] of nachTag) {
      if (gezeigt >= this.anzahl) { rest += 1; continue; }
      gezeigt += liste.length;
      teile.push(el("h3", { class: "tag" }, lang(tag, heute)), liste.length ? el("div", { class: "karte liste termine" }, liste.map((t) => this._zeile(t)))
        : el("p", { class: "karte leise" }, wochentag(tag) > 4 ? "Wochenende, die Börsen haben zu." : this.art ? "In dieser Auswahl ist an dem Tag nichts." : "An dem Tag ist nichts Besonderes."));
    }
    if (!teile.length) teile.push(el("p", { class: "karte leise abstand-oben" }, "In dieser Auswahl kommt vorerst nichts."));
    if (rest) teile.push(this._knopf("mehr", { class: "knopf breit" }, () => { this.anzahl += 24; this.zeigen(); }, "Mehr anzeigen"));
    return teile;
  }

  _zeile(t) {
    const zu = t.a === "b" && /(?:geschlossen|zu)$/.test(t.n), unter = t.s ? `Quartalszahlen${t.v ? ", voraussichtlich" : t.z ? " " + t.z : ""}` : t.z;
    const inhalt = [symbol(zu ? "schloss" : BILD[t.a], `symbol art-${t.a}`), el("div", { class: "wer" }, el("b", null, t.n, t.s && this.imFokus(t.s) && symbol("stern", "symbol stern-bild voll")), unter && el("small", null, unter)),
      t.u && el("time", null, t.u)];
    if (t.s) return el("a", { class: "zeile", href: `#aktie=${t.s}` }, ...inhalt, symbol("weiter", "symbol leise"));
    return t.x ? el("details", null, el("summary", { class: "zeile" }, ...inhalt), el("p", null, t.x)) : el("div", { class: "zeile" }, ...inhalt);
  }

  // ------------------------------------------------------------ Für die anderen Seiten
  /** Startseite: was in den nächsten sieben Tagen kommt, sonst nur das Nächste. */
  karte() {
    const [heute] = jetzt(), woche = this._kommend(plus(heute, 7)), liste = woche.length ? woche.slice(0, 3) : this._kommend().slice(0, 1), mehr = woche.length - liste.length;
    if (!liste.length) return null;
    return el("a", { class: "karte naechstes", href: "#kalender" }, el("h2", { class: "vorlesen" }, "Nächste Termine"), liste.map((t, i) => [
      el("span", null, t.d === liste[i - 1]?.d ? "" : kurz(t.d, heute)), el("b", null, el("i", { class: `tupfen art-${t.a}` }), t.s ? `Zahlen von ${t.n}` : t.n), el("span", null, t.u || "")]).flat(),
      mehr > 0 && el("small", null, `und ${mehr} ${mehr === 1 ? "weiterer" : "weitere"} bis ${kurz(plus(heute, 7), heute)}`));
  }

  /** Seite einer Aktie: Wann kommen die nächsten Zahlen? Ab dem Handelstag davor mit Warnung. */
  zahlen(s) {
    const [heute] = jetzt(), t = this.daten?.k.find((x) => x.s === s && x.d >= heute);
    if (!t) return null;
    let davor = plus(t.d, -1); // der Handelstag davor
    while (wochentag(davor) > 4) davor = plus(davor, -1);
    const bald = heute >= davor, wann = t.d <= plus(heute, 1) ? kurz(t.d, heute).toLowerCase() : `am ${kurz(t.d, heute)}`;
    return el("a", { class: `karte tipp${bald ? " warnung" : ""}`, href: `#kalender=${t.d}` }, symbol(bald ? "warnung" : "kalender"),
      el("div", null, el("b", null, `Quartalszahlen ${wann}${t.z ? " " + t.z : ""}`), (bald || t.v) && el("p", null, [t.v && "Der Tag ist noch nicht bestätigt.", bald && "Danach springt der Kurs oft weit. Ein Schein mit hohem Hebel kann dann auf einen Schlag wertlos sein."].filter(Boolean).join(" "))));
  }
}
