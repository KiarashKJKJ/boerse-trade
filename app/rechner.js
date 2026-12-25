// Was bringt ein Schein, wenn die Aktie bei einem bestimmten Kurs steht? Und „Was wäre wenn?“: den Aktienkurs mit dem Finger hin und her
// schieben und sehen, was dann aus dem Einsatz wird. Das Element bleibt je Aktie dasselbe, sonst risse ein frischer Stand den Finger vom Regler.
import { el } from "./ansicht.js";
import { prozent, zahl } from "./chart.js";

const SPREAD = 0.015; // Unterschied zwischen Kauf- und Verkaufspreis, derselbe Wert wie live.zock.spread in config.yaml
export const HEBEL = [30, 50, 75, 100, 150]; // zur Auswahl, solange noch kein Schein eingetragen ist
const vz = (p) => (p.r === "SHORT" ? -1 : 1);
const knapp = (x) => prozent(x, [0, 1].find((stellen) => { const y = 100 * x * 10 ** stellen; return Math.abs(y - Math.round(y)) < 1e-6; }) ?? 2); // 0,01 → „+1 %“, 0,005 → „+0,5 %“

/** Von welchem Kurs aus gerechnet wird, und was der Schein dort bringt: vom letzten Stand des Systems. Steht der schon jenseits vom Knock-out
 *  (−100 %, tiefer geht es nicht), verrät er nichts mehr. Dann geht es vom Kaufkurs aus. */
const basis = (p) => (p.p > -1 ? [p.k, p.p] : [p.e, -SPREAD]);
/** Rendite eines Kaufs p, wenn die Aktie bei kurs steht: letzter Stand plus Kursänderung seitdem mal Hebel (0,4 = 40 % im Plus). */
export const rendite = (p, kurs) => { const [k, r] = basis(p); return Math.max(-1, r + (p.h * vz(p) * (kurs - k)) / p.e); };
/** Umgekehrt: Bei welchem Kurs bringt er so viel? */
export const kursBei = (p, wieviel) => { const [k, r] = basis(p); return k + ((wieviel - r) * p.e) / (p.h * vz(p)); };
/** Dasselbe am Regler: Ist der Knock-out erreicht, ist alles weg. */
const amRegler = (p, kurs) => (p.ko && vz(p) * (kurs - p.ko) <= 0 ? -1 : rendite(p, kurs));
/** Ein Schein, den es noch nicht als Kauf gibt: als hättest du ihn eben zum Kurs e gekauft. */
export const gedacht = ({ r, h, b, e, ko }) => ({ r, h, b, e, k: e, p: -SPREAD, ko: ko || e * (1 - vz({ r }) / h) });

/** Mit zwei Schritten davon ist man ungefähr am Knock-out: 0,01 = 1 % */
export const schrittweite = (p, kurs) => [0.05, 0.03, 0.02, 0.01, 0.005, 0.0025, 0.002, 0.001].find((x) => 2 * x <= Math.abs(kurs / p.ko - 1) * 1.15) || 0.001;

/** Von wo bis wo der Regler geht: knapp über den Knock-out hinaus, auf der guten Seite gut doppelt so weit und mindestens bis zum Ziel. Zwei
 *  Schritte vom Kurs jetzt aus passen immer hinein, in beide Richtungen. */
export function spanne(p, kurs) {
  const weit = Math.max(Math.abs(kurs - p.ko), Math.abs(p.e - p.ko)), gut = Math.max(2.2 * weit, p.z ? 1.08 * vz(p) * (p.z - p.ko) : 0), schritte = 2.3 * schrittweite(p, kurs);
  const enden = [p.ko - vz(p) * 0.07 * weit, p.ko + vz(p) * gut, kurs * (1 - schritte), kurs * (1 + schritte)];
  return [Math.min(...enden), Math.max(...enden)];
}

export class Rechner {
  /** w: Währung der Aktie */
  constructor(w) {
    // wahl: wohin der Regler gestellt ist, { kurs } oder { schritt } vom Kurs jetzt aus, null = er läuft mit dem Kurs mit · r, h: im Beispiel gewählt
    // grenzen: von wo bis wo er geht · womit: Kauf, Schein oder Beispiel · zieht: Da ist gerade ein Finger
    Object.assign(this, { w, wahl: null, r: "", h: 0, daten: null, grenzen: null, fuer: "", womit: "", zieht: null });
    const block = (oben) => { const teile = [el("small", null, oben), el("b"), el("small")]; return [el("div", null, teile), ...teile]; };
    [this.wo, , this.kursfeld, this.weg] = block("Steht die Aktie bei");
    [this.dann, this.aus, this.wert, this.plus] = block("");
    this.regler = el("input", { type: "range", "aria-label": "Aktienkurs", oninput: () => this.stellen(Number(this.regler.value), 0) });
    this.tot = el("i", { class: "tot" });
    this.ueblich = el("i", { class: "ueblich" });
    this.fuellung = el("i", { class: "fuellung" });
    this.jetzt = el("u", { class: "jetzt" });
    this.knauf = el("b");
    this.striche = el("div", { class: "striche" });
    this.schieber = el("div", { class: "schieber" }, this.regler, this.ueblich, el("div", { class: "schiene" }, this.tot, this.fuellung), this.striche, this.jetzt, this.knauf);
    this.schritte = el("div", { class: "takte", role: "group", "aria-label": "Schnell einstellen" }, [-2, -1, 0, 1, 2].map((n) =>
      el("button", { type: "button", onclick: () => { this.wahl = n ? { schritt: n * this.schritt } : null; this.zeichnen(); } })));
    const waehlen = (name, werte, wort) => werte.map((x) => el("button", { type: "button", daten: { [name]: x }, onclick: () => { this[name] = x; this.zeichnen(); } }, wort(x)));
    this.richtungen = el("div", { class: "takte zwei", role: "group", "aria-label": "Richtung" }, waehlen("r", ["LONG", "SHORT"], (r) => (r === "LONG" ? "Long" : "Short")));
    this.hebel = el("div", { class: "takte", role: "group", "aria-label": "Hebel" }, waehlen("h", HEBEL, (h) => `${h}x`));
    this.beispiel = el("div", { class: "beispiel" }, this.richtungen, this.hebel);
    this.fuss = el("p", { class: "leise" });
    this.element = el("section", { class: "karte wenn", hidden: true, "aria-label": "Was wäre wenn?" }, el("h2", null, "Was wäre wenn?"),
      el("div", { class: "dann" }, this.wo, this.dann), this.schieber, this.schritte, this.beispiel, this.fuss);
    this._anfassen();
  }

  /** Bei jedem neuen Kurs und jedem frischen Stand. kauf: dein eingetragener Kauf · schein: { r, h, ko, e } aus dem Formular (e nur, wenn selbst
   *  getippt) · hebel, richtung: für das Beispiel, solange es beides nicht gibt · b: Einsatz · ueblich: so weit bewegt sie sich an einem Tag */
  zeigen(kurs, daten) {
    const womit = daten.kauf ? `Kauf ${daten.kauf.t}` : daten.schein ? "Schein" : "Beispiel";
    if (womit !== this.womit) this.wahl = null; // eben erst gekauft oder eingetippt: wieder vom Kurs jetzt aus
    Object.assign(this, { kurs, daten, womit });
    this.zeichnen();
  }

  /** Die Seite wird neu geöffnet: Der Regler steht wieder auf dem Kurs jetzt. */
  zurueck() {
    this.wahl = null;
    return this;
  }

  _womit() {
    const { kauf, schein, richtung, hebel, b } = this.daten, { kurs } = this;
    if (kauf) return kauf.ko ? kauf : { ...kauf, ko: kursBei(kauf, -1) };
    return schein ? gedacht({ ...schein, b, e: schein.e || kurs }) : gedacht({ r: this.r || richtung, h: this.h || hebel, b, e: kurs });
  }

  /** Der Kurs, auf dem der Regler gerade steht. */
  _hier() {
    const { wahl, kurs } = this;
    return !wahl ? kurs : wahl.schritt ? kurs * (1 + wahl.schritt) : wahl.kurs;
  }

  /** Auf diesen Kurs stellen. Nah an einer Marke rastet er ein (mit der Tastatur nicht, sonst käme er dort nicht mehr weg). */
  stellen(x, fang = 0.009) {
    const [von, bis] = this.grenzen, nah = (bis - von) * fang, { p } = this;
    const marke = [this.kurs, p.e, p.z, p.st, p.ko].find((m) => m && Math.abs(m - x) < nah);
    this.wahl = marke === this.kurs ? null : { kurs: marke ?? Math.round(Math.min(bis, Math.max(von, x)) * 100) / 100 };
    this.zeichnen();
  }

  _anfassen() {
    const s = this.schieber, zu = (e) => {
      const r = s.getBoundingClientRect(), [von, bis] = this.grenzen;
      this.stellen(von + ((e.clientX - r.left) / r.width) * (bis - von));
    };
    s.addEventListener("pointerdown", (e) => {
      if (e.button || !this.grenzen) return;
      s.setPointerCapture?.(e.pointerId);
      this.zieht = { x: e.clientX, los: e.pointerType === "mouse" }; // mit dem Finger erst, wenn klar ist, dass er nicht nur scrollen will
      if (this.zieht.los) zu(e);
    });
    s.addEventListener("pointermove", (e) => {
      if (!this.zieht) return;
      this.zieht.los ||= Math.abs(e.clientX - this.zieht.x) > 4;
      if (this.zieht.los) zu(e);
    });
    s.addEventListener("pointerup", (e) => { if (this.zieht && !this.zieht.los) zu(e); this.zieht = null; }); // nur angetippt
    s.addEventListener("pointercancel", () => { this.zieht = null; });
  }

  // ------------------------------------------------------------ Zeichnen
  zeichnen() {
    const { kurs, daten, w } = this;
    this.element.hidden = !kurs || !daten;
    if (this.element.hidden) return;
    const p = (this.p = this._womit()), nurBeispiel = !daten.kauf && !daten.schein;
    this._skala(p, nurBeispiel);
    if (this._hier() < this.grenzen[0] || this._hier() > this.grenzen[1]) this.wahl = null; // so weit reicht er mit diesem Hebel nicht
    const x = this._hier(), r = amRegler(p, x), art = r < 0 ? "runter" : "hoch", geld = (wert) => zahl(wert, p.b < 20 ? 2 : 0), aus = `${geld(p.b)}\u00a0€`;
    const weg = x / kurs - 1, tot = r <= -1;
    this.kursfeld.textContent = `${zahl(x)}\u00a0${w}`;
    this.weg.textContent = this.wahl ? `${prozent(weg, Math.abs(weg) < 0.01 ? 2 : 1)} von jetzt aus` : "Das ist der Kurs jetzt";
    this.aus.textContent = daten.kauf ? `sind deine ${aus} dann` : `werden aus ${aus}`;
    this.wert.textContent = `${geld(p.b * (1 + r))}\u00a0€`;
    this.wert.className = art;
    const betrag = geld(Math.abs(p.b * r)), mehr = `${/[1-9]/.test(betrag) ? (r < 0 ? "−" : "+") : "±"}${betrag}\u00a0€`;
    this.plus.textContent = tot ? "Knock-out, alles weg" : !this.wahl && p.e === kurs && !daten.kauf ? `${mehr} durch den Spread` : `${mehr}, ${prozent(r, 0)}`;
    this._regler(p, x, r, art);
    Object.assign(this.regler, { min: this.grenzen[0], max: this.grenzen[1], step: (this.grenzen[1] - this.grenzen[0]) / 100, value: x });
    this.regler.setAttribute("aria-valuetext", `${this.kursfeld.textContent}, ${this.weg.textContent}. Aus ${aus} werden ${this.wert.textContent}`);
    this.schritt = schrittweite(p, kurs);
    [...this.schritte.children].forEach((k, i) => {
      const n = i - 2, wort = n ? knapp(n * this.schritt) : "Jetzt";
      if (k.textContent !== wort) k.textContent = wort; // sonst verschluckt Safari den Klick, der gerade läuft
      k.setAttribute("aria-pressed", String(n ? this.wahl?.schritt === n * this.schritt : !this.wahl));
    });
    this.beispiel.hidden = !nurBeispiel;
    for (const k of this.richtungen.children) k.setAttribute("aria-pressed", String(k.dataset.r === p.r));
    for (const k of this.hebel.children) k.setAttribute("aria-pressed", String(Number(k.dataset.h) === p.h));
    const womit = daten.kauf ? "Gerechnet mit deinem Kauf" : daten.schein ? "Gerechnet mit dem Schein aus dem Formular, als hättest du ihn gerade gekauft" : "Ein Beispiel, als würdest du jetzt kaufen";
    this.fuss.textContent = `${this._tag(p)}${womit}. Geschätzt, ohne Gebühren.`;
  }

  /** So weit bewegt sich die Aktie an den meisten Tagen, und wie nah ist dagegen der Knock-out? */
  _tag(p) {
    const { kurs, grenzen: [von, bis], daten: { ueblich } } = this, weit = `${zahl(100 * ueblich, 1)}\u00a0%`, weg = vz(p) * (1 - p.ko / kurs);
    if (!ueblich) return "";
    const passt = kurs * (1 - ueblich) > von || kurs * (1 + ueblich) < bis;
    this.ueblich.hidden = !passt;
    return (passt ? `Im hellen Bereich bleibt die Aktie an den meisten Tagen, das sind ${weit} rauf oder runter. ` : `An einem normalen Tag kann die Aktie bis zu ${weit} steigen oder fallen. `)
      + (weg > 0 && weg < ueblich ? `Der Knock-out ist nur ${zahl(100 * weg, 1)}\u00a0% weg. ` : "");
  }

  /** Die Skala bleibt stehen, solange der Kurs nicht an den Rand läuft: Sonst wackelten die Marken mit jedem neuen Kurs. */
  _skala(p, nurBeispiel) {
    const fuer = [p.r, p.h, p.ko, p.z, p.b, this.daten.kauf?.t].join(), { kurs, grenzen } = this, zwei = 2 * schrittweite(p, kurs);
    const passt = fuer === this.fuer && grenzen && kurs * (1 - zwei) >= grenzen[0] && kurs * (1 + zwei) <= grenzen[1];
    if (nurBeispiel || !(passt || this.zieht)) Object.assign(this, { fuer, grenzen: spanne(p, kurs) });
  }

  _regler(p, x, r, art) {
    const [von, bis] = this.grenzen, { kurs, daten } = this, ort = (k) => Math.min(100, Math.max(0, (100 * (k - von)) / (bis - von)));
    const strecke = (e, a, b) => { e.style.left = `${Math.min(ort(a), ort(b))}%`; e.style.right = `${100 - Math.max(ort(a), ort(b))}%`; };
    strecke(this.tot, p.ko, vz(p) > 0 ? von : bis);
    strecke(this.fuellung, kursBei(p, 0), x);
    this.fuellung.className = `fuellung ${art}`;
    this.ueblich.hidden = !daten.ueblich;
    if (daten.ueblich) strecke(this.ueblich, kurs * (1 - daten.ueblich), kurs * (1 + daten.ueblich));
    this.knauf.style.left = `${ort(x)}%`;
    this.knauf.className = art;
    this.jetzt.style.left = `${ort(kurs)}%`;
    this.jetzt.hidden = !this.wahl;
    // Beschriftet werden die wichtigsten Marken zuerst. Ist neben einer kein Platz mehr, bekommt sie kein Wort. Ein Buchstabe ist etwa 0,39 rem breit.
    // Am Rand rückt das Wort nur so weit zur Seite, wie es muss
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize), breite = this.schieber.clientWidth || innerWidth - 4.4 * rem;
    const eigen = daten.kauf || daten.schein?.e, marken = [["Knock-out", p.ko], (this.wahl || !eigen) && ["Jetzt", kurs], eigen && ["Kauf", p.e], ["Ziel", p.z], ["Stop", p.st]].filter((m) => m && m[1] >= von && m[1] <= bis), belegt = [];
    this.striche.replaceChildren(...marken.flatMap(([wort, k]) => {
      const halb = (wort.length * 0.39 * rem) / 2, mitte = Math.min(breite - halb, Math.max(halb, (ort(k) * breite) / 100)), frei = belegt.every(([m, h]) => Math.abs(m - mitte) > h + halb + 0.5 * rem);
      const strich = wort !== "Jetzt" && el("u", { class: k === p.ko ? "ko" : "" }), schild = frei && el("span", null, wort); // den Kurs jetzt zeigt schon der Knauf oder der Ring
      if (strich) strich.style.left = `${ort(k)}%`;
      if (schild) schild.style.left = `clamp(${halb}px, ${ort(k)}%, calc(100% - ${halb}px))`;
      if (frei) belegt.push([mitte, halb]);
      return [strich, schild].filter(Boolean);
    }));
  }
}
