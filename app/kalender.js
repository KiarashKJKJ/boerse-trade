// Kalender: Quartalszahlen, US-Wirtschaftstermine und Tage mit anderen Börsenzeiten. Die Termine kommen fertig vom System (app_kalender.py):
// d Tag · u Uhrzeit · a Art (z, w, b) · n Titel oder Firma · s Kürzel · z Zusatz · x Erklärung · v 1 = Tag nur geschätzt
// Dabei liegt je Aktie: q Sprünge nach den letzten Quartalszahlen (spruenge.js) · i ISIN · m so weit bewegt sie sich an einem gewöhnlichen Tag
import { el, symbol } from "./ansicht.js";
import { zahl } from "./chart.js";
import { imSchnitt, schnitt, sprungBlock, urteil } from "./spruenge.js";
import { zahlentermine } from "./uszahlen.js";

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
  /** imFokus(s): Steht die Aktie gerade im Fokus? · schein(s): mit welchem Schein die Sprünge verglichen werden (siehe urteil in spruenge.js) */
  constructor(imFokus, schein) {
    Object.assign(this, { imFokus, schein, daten: null, art: "", monat: "", tag: "", anzahl: ZEILEN, offen: new Set(), innen: new Map(), balken: {}, element: el("div") });
  }

  isin(s) { return this.daten?.i?.[s] || ""; }
  /** So weit bewegt sich die Aktie an einem gewöhnlichen Tag (0,021 = 2,1 %). */
  ueblich(s) { return this.daten?.m?.[s] || 0; }
  /** Wie weit es nach den letzten Quartalszahlen ging (siehe spruenge.js). */
  spruenge(s) { return (s && this.daten?.q?.[s]) || []; }

  /** Neue Termine vom System. false: Die kennt die App schon. Fehlen dabei die Sprünge oder die üblichen Bewegungen (das System sucht sie nach
   *  einem Neustart erst zusammen), gelten die bisherigen weiter. */
  annehmen(daten) {
    const alt = this.daten;
    if (!Array.isArray(daten?.k) || daten.t <= (alt?.t || 0)) return false;
    this.daten = { ...daten };
    for (const x of ["q", "i", "m"]) if (!Object.keys(daten[x] || {}).length) this.daten[x] = alt?.[x] || {};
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

  /** Symbol, Name und was darunter steht */
  _kopf(t) {
    const zu = t.a === "b" && /(?:geschlossen|zu)$/.test(t.n), unter = t.s ? `Quartalszahlen${t.v ? ", voraussichtlich" : t.z ? " " + t.z : ""}` : t.z;
    return [symbol(zu ? "schloss" : BILD[t.a], `symbol art-${t.a}`), el("div", { class: "wer" }, el("b", null, t.n.replace(/(\d) (?=Uhr)/g, "$1\u00a0"), t.s && this.imFokus(t.s) && symbol("stern", "symbol stern-bild voll")), unter && el("small", null, unter))];
  }

  /** Für „Frag die App“: ein paar Termine mit ihrem Tag. Antippen führt zu diesem Tag im Kalender. */
  auszug(termine) {
    const [heute] = jetzt();
    return el("div", { class: "karte liste termine" }, termine.map((t) => el("a", { class: "zeile", href: `#kalender=${t.d}` }, ...this._kopf(t), el("div", { class: "was" }, el("time", null, kurz(t.d, heute)), t.u && el("small", { class: "leise" }, t.u)))));
  }

  _zeile(t) {
    const q = this.spruenge(t.s);
    const inhalt = [...this._kopf(t),
      t.u && el("time", null, t.u), q.length > 0 && el("span", { class: "schnitt" }, el("span", { class: "vorlesen" }, "Der Kurs sprang danach "), `±${zahl(100 * schnitt(q), 1)} % `, el("small", null, "im Schnitt"))];
    if (q.length) return this._klappe(t.d, t.s, "", el("summary", { class: "zeile" }, ...inhalt),
      [el("p", null, imSchnitt(q)), /^nach/.test(t.z) && el("p", null, "An dem Abend bleibt das System bis kurz vor Mitternacht wach und schreibt dir, ob die Zahlen gut oder schlecht sind.")].filter(Boolean), [el("a", { class: "knopf breit", href: `#aktie=${t.s}` }, `Zu ${t.n}`)]);
    if (t.s) return el("a", { class: "zeile", href: `#aktie=${t.s}` }, ...inhalt, symbol("weiter", "symbol leise"));
    const [zahl_] = zahlentermine([t]); // hat eine eigene Seite mit dem Countdown
    return t.x ? el("details", null, el("summary", { class: "zeile" }, ...inhalt), el("p", null, t.x), zahl_ && el("a", { class: "knopf breit", href: `#uszahlen=${zahl_.t}` }, symbol("uhr"), "Zum Countdown")) : el("div", { class: "zeile" }, ...inhalt);
  }

  /** Die Sprünge zum Aufklappen. Zeichnet sich die Seite neu, ist wieder offen, was offen war, und der angetippte Balken bleibt angetippt. */
  _klappe(wo, s, klasse, kopf, davor, danach) {
    const name = wo + s, schein = this.schein(s), stand = JSON.stringify([this.spruenge(s), schein.ab?.toFixed(3), schein.hebel, danach.map((x) => x.href)]);
    if (this.innen.get(name)?.stand !== stand) this.innen.set(name, { stand, e: el("div", { class: "innen" }) });
    const { e } = this.innen.get(name), bauen = () => { if (!e.firstChild) e.append(...davor, ...sprungBlock(this.spruenge(s), schein, (this.balken[name] ??= {})), ...danach); };
    if (this.offen.has(name)) bauen();
    return el("details", { class: `klappe ${klasse}`, open: this.offen.has(name), ontoggle: ({ target }) => {
      if (!target.open) return this.offen.delete(name);
      this.offen.add(name);
      bauen();
    } }, kopf, e);
  }

  // ------------------------------------------------------------ Sonntags-Vorschau
  /** Montag bis Freitag nebeneinander, mit Punkten für das, was ansteht. tun(tag): beim Antippen, ohne ist es nur ein Bild. */
  streifen(ab, termine, tun = null) {
    const [heute] = jetzt();
    return el("div", { class: "wochentage", ...(tun ? { role: "group", "aria-label": "Tage dieser Woche" } : { "aria-hidden": "true" }) }, [0, 1, 2, 3, 4].map((n) => {
      const tag = plus(ab, n), da = termine.filter((t) => t.d === tag), arten = ["b", "w", "z"].filter((a) => da.some((t) => t.a === a)), klasse = `${tag === heute ? "heute" : ""} ${da.length ? "" : "frei"}`;
      const inhalt = [el("small", null, WOCHE[n]), el("b", null, String(Number(tag.slice(8)))), el("span", null, arten.map((a) => el("i", { class: `art-${a}` })))];
      return tun ? el("button", { type: "button", class: klasse, disabled: !da.length, "aria-label": `${lang(tag, heute)}, ${da.length} ${da.length === 1 ? "Termin" : "Termine"}`, onclick: () => tun(tag) }, ...inhalt) : el("div", { class: klasse }, ...inhalt);
    }));
  }

  /** Jeder Tag der Woche mit seinen Terminen. Solange der Kalender den Termin noch kennt, mit dessen Erklärung dazu. */
  tage(ab, termine) {
    const [heute] = jetzt(), genauer = (t) => this.daten?.k.find((x) => x.d === t.d && x.a === t.a && x.n === t.n) || t;
    return [0, 1, 2, 3, 4].map((n) => plus(ab, n)).filter((tag) => termine.some((t) => t.d === tag)).map((tag) => [
      el("h3", { class: "tag", id: `tag-${tag}` }, tag < heute ? LANG.format(new Date(tag)) : lang(tag, heute)),
      el("div", { class: "karte liste termine" }, termine.filter((t) => t.d === tag).map((t) => this._zeile(genauer(t))))]).flat();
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

  /** Seite einer Aktie: Wann kommen die nächsten Zahlen, und wie weit ging es nach den letzten? Ab dem Handelstag davor mit Warnung. */
  zahlen(s) {
    const [heute] = jetzt(), t = this.daten?.k.find((x) => x.s === s && x.d >= heute), q = this.spruenge(s);
    if (!t && !q.length) return null;
    let davor = plus(t?.d || "2099-01-01", -1); // der Handelstag davor
    while (wochentag(davor) > 4) davor = plus(davor, -1);
    const bald = heute >= davor, wann = t && (t.d <= plus(heute, 1) ? kurz(t.d, heute).toLowerCase() : `am ${kurz(t.d, heute)}`), klasse = `karte tipp${bald ? " warnung" : ""}`;
    const unter = [t?.v && "Der Tag ist noch nicht bestätigt.", bald && "Danach springt der Kurs oft weit. Ein Schein mit hohem Hebel kann dann auf einen Schlag wertlos sein.",
      q.length > 0 && imSchnitt(q)].filter(Boolean).join(" ");
    const meiner = bald && q.length > 0 && this.schein(s).ab && el("span", { class: "nur-zu" }, ` ${urteil(q, this.schein(s))}`); // aufgeklappt steht es unter dem Chart
    const kopf = [symbol(bald ? "warnung" : "kalender"), el("div", null, el("b", null, t ? `Quartalszahlen ${wann}${t.z ? " " + t.z : ""}` : "Sprünge nach Quartalszahlen"), unter && el("p", null, unter, meiner))];
    if (!q.length) return el("a", { class: klasse, href: `#kalender=${t.d}` }, ...kopf);
    return this._klappe("", s, bald ? "karte warnung" : "karte", el("summary", { class: klasse.replace("karte ", "") }, ...kopf), [], t ? [el("a", { class: "knopf breit", href: `#kalender=${t.d}` }, "Im Kalender zeigen")] : []);
  }
}
