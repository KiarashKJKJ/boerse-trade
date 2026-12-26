// Börsen-Uhr: ein Zifferblatt von 10 bis 22 Uhr, genau einmal herum. Für jede halbe Stunde steht da ein Strahl: So weit läuft die Aktie dann an einem
// normalen Tag. Je länger er ist, desto schneller ist ein Schein mit hohem Hebel wertlos. Die Zahlen kommen aus statistik.js.
import { el, svg, symbol } from "./ansicht.js";
import { zahl } from "./chart.js";
import { hundertstel } from "./statistik.js";

const HALBE = 24, BOERSE = 11; // so viele halbe Stunden, und in dieser öffnet die US-Börse (bei uns 15:30 Uhr)
const MITTE = 120, INNEN = 74, LANG = 40; // Zifferblatt in einem Feld von 240 × 240

const stundeIn = (zone, t) => Number(new Intl.DateTimeFormat("en-GB", { timeZone: zone, hour: "2-digit", hourCycle: "h23" }).format(t));
/** Um wie viel Uhr beginnt bei uns die erste halbe Stunde? 4 Uhr in New York ist hier 10 Uhr, in den Wochen zwischen den beiden Zeitumstellungen 9 Uhr. */
export const ersteStunde = (t = Date.now()) => 4 + ((stundeIn("Europe/Berlin", t) - stundeIn("America/New_York", t) + 24) % 24);
/** Halbe Stunde Nr. 11, die erste beginnt um 10 Uhr → „15:30“ */
export const beginn = (nr, ab) => `${ab + Math.floor(nr / 2)}:${nr % 2 ? "30" : "00"}`;
/** In welcher halben Stunde sind wir gerade? −1: vor 10 oder nach 22 Uhr */
export function geradeNr(ab, t = Date.now()) {
  const nr = 2 * (stundeIn("Europe/Berlin", t) - ab) + (new Date(t).getUTCMinutes() >= 30 ? 1 : 0);
  return nr >= 0 && nr < HALBE ? nr : -1;
}

/** Die wildeste und die ruhigste Zeit im Handel: [erste, letzte halbe Stunde]. Nachbarn zählen mit, wenn sie fast genauso stark oder schwach sind. */
export function spitzen(uh) {
  const dabei = (nr, passt) => {
    let [von, bis] = [nr, nr];
    while (von > BOERSE && passt(uh[von - 1][0])) von -= 1;
    while (bis < HALBE - 1 && passt(uh[bis + 1][0])) bis += 1;
    return [von, bis];
  };
  const nummern = Array.from({ length: HALBE - BOERSE }, (_, i) => i + BOERSE), stark = nummern.reduce((a, i) => (uh[i][0] > uh[a][0] ? i : a)), schwach = nummern.reduce((a, i) => (uh[i][0] < uh[a][0] ? i : a));
  return { wild: dabei(stark, (x) => x >= 0.7 * uh[stark][0]), ruhig: dabei(schwach, (x) => x <= 1.12 * uh[schwach][0]) };
}
/** [11, 12] → „von 15:30 bis 16:30 Uhr“ */
export const zeitraum = ([von, bis], ab) => `von ${beginn(von, ab)} bis ${beginn(bis + 1, ab)} Uhr`;

/** Wie wild ist diese halbe Stunde, gemessen an der wildesten? 0: Vor der Börse gibt es zu manchen Aktien kaum Kurse, zum Beispiel zu Disney. */
export function wort(uh, nr) {
  const anteil = uh[nr][0] / Math.max(...uh.map(([x]) => x));
  return !anteil ? "kaum Handel" : anteil >= 0.999 ? "am wildesten" : anteil >= 0.6 ? "wild" : anteil >= 0.3 ? "normal" : "ruhig";
}

/** Was das für einen Schein heißt. */
export function folge([normal, wild], { h, meiner }) {
  const wer = meiner ? `Bei deinem Schein mit ${Math.round(h)}x` : `Bei einem Schein mit ${Math.round(h)}x`, anteil = (normal / 1e4) * h;
  if (anteil >= 0.95) return `${wer} reicht das, um ihn ganz wertlos zu machen, wenn es in die falsche Richtung geht. Und das an einem normalen Tag.`;
  const viel = `${wer} sind das ${zahl(100 * anteil, 0)} % deines Einsatzes, rauf oder runter.`;
  return (wild / 1e4) * h >= 0.95 ? `${viel} An einem wilden Tag kann er in dieser halben Stunde ganz wertlos werden.` : viel;
}

const grad = (nr, ab) => 30 * (ab + (nr + 0.5) / 2); // Mitte der halben Stunde, wie auf jeder Uhr: 12 Uhr ist oben
const stelle = (winkel, r) => { const w = (winkel * Math.PI) / 180; return [MITTE + r * Math.sin(w), MITTE - r * Math.cos(w)]; };

/** Das Zifferblatt. klein: für Karten, ohne Ziffern und ohne Antippen. */
export function zifferblatt(klein = false, waehlen = null) {
  const breite = klein ? 11 : 9.5, spuren = svg("g", { class: "spuren" }), strahlen = svg("g", { class: "strahlen" }), ziffern = svg("g", { class: "ziffern" });
  const zeiger = svg("g", { class: "stundenzeiger" }, svg("path", { d: `M${MITTE} ${MITTE + 11}V${MITTE - (klein ? 58 : 46)}` })), nabe = svg("circle", { class: "nabe", cx: MITTE, cy: MITTE, r: klein ? 8 : 5 });
  const strahl = (nr, ab, laenge) => svg("rect", { x: MITTE - breite / 2, y: MITTE - INNEN - laenge, width: breite, height: laenge, rx: breite / 2, transform: `rotate(${grad(nr, ab)} ${MITTE} ${MITTE})` });
  const bild = svg("svg", { viewBox: "0 0 240 240", "aria-hidden": "true" }, spuren, strahlen, ziffern, zeiger, nabe), e = el("div", { class: `boersenuhr ${klein ? "klein" : ""}` }, bild);
  let stand = "", balken = [];
  if (waehlen) {
    bild.addEventListener("click", (ev) => { // Jede Stelle zählt, nicht nur der schmale Strahl
      const r = bild.getBoundingClientRect(), x = ((ev.clientX - r.left) / r.width) * 240 - MITTE, y = ((ev.clientY - r.top) / r.height) * 240 - MITTE;
      if (Math.hypot(x, y) > 40) waehlen(((Math.atan2(x, -y) * 180) / Math.PI + 360) % 360);
    });
  }
  return { e,
    /** uh: die Zahlen, ab: erste Stunde, wahl: hervorgehobene halbe Stunde (−1 keine), t: So spät ist es, null = kein Zeiger */
    zeigen({ uh, ab, wahl = -1, t = null }) {
      const neu = JSON.stringify([uh, ab]);
      if (neu !== stand) {
        stand = neu;
        const max = Math.max(...uh.map(([x]) => x)) || 1;
        balken = uh.map(([x], nr) => { const b = strahl(nr, ab, Math.max(breite, LANG * (x / max))); b.style.opacity = x ? (0.3 + 0.7 * (x / max)).toFixed(2) : "0.12"; return b; });
        spuren.replaceChildren(...uh.map((_, nr) => strahl(nr, ab, LANG)));
        strahlen.replaceChildren(...balken);
        ziffern.replaceChildren(...(klein ? [] : Array.from({ length: 12 }, (_, i) => {
          const stunde = i + ab < 12 ? i + ab : ((i + ab - 12) % 12) + 12, gross = stunde % 3 === 0, [x, y] = stelle(30 * stunde, gross ? 58 : 61);
          return gross ? svg("text", { x, y: y + 5 }, String(stunde)) : svg("circle", { cx: x, cy: y, r: 1.4 });
        })));
      }
      balken.forEach((b, nr) => b.classList.toggle("gewaehlt", nr === wahl));
      zeiger.style.display = nabe.style.display = t === null ? "none" : "";
      if (t !== null) zeiger.setAttribute("transform", `rotate(${30 * (stundeIn("Europe/Berlin", t) + new Date(t).getUTCMinutes() / 60)} ${MITTE} ${MITTE})`);
    } };
}

export class Boersenuhr {
  /** lage: zu(s) → die Zahlen aus statistik.js · name(s) · schein(s) → { h: Hebel, meiner: aus dem eigenen Kauf } · heute() → Wird heute gehandelt? */
  constructor(lage) {
    Object.assign(this, { lage, klein: zifferblatt(true), gross: zifferblatt(false, (winkel) => this._bei(winkel)), s: "", wahl: null, kartenWort: el("small"), kartenTitel: el("b"), kartenText: el("p") });
    this.karteElement = el("a", { class: "karte tipp uhrkarte" }, this.klein.e, el("div", null, this.kartenWort, this.kartenTitel, this.kartenText), symbol("weiter", "symbol leise"));
    Object.assign(this, { titel: el("h1"), dazu: el("p", { class: "satz-dazu" }), zeit: el("h2"), wie: el("span", { class: "leise" }), text: el("p"), folge: el("p"), fuss: el("p", { class: "leise mitte" }), tabelle: el("tbody") });
    this.regler = el("input", { type: "range", class: "vorlesen", min: 0, max: HALBE - 1, step: 1, "aria-label": "Halbe Stunde wählen", oninput: () => { this.wahl = Number(this.regler.value); this.auffrischen(); } });
    this.oben = el("section", { class: "abwaegung uhrseite" }, el("p", { class: "leise" }, "Börsen-Uhr"), this.titel, this.dazu, this.gross.e, this.regler);
    this.unten = el("section", { class: "karte", "aria-live": "polite" }, el("header", null, this.zeit, this.wie), this.text, this.folge);
    this.alle = el("details", { class: "karte" }, el("summary", null, "Alle Uhrzeiten als Tabelle"), el("table", { class: "werte" }, el("thead", null, el("tr", null, ["Ab", "Normaler Tag", "Wilder Tag"].map((x) => el("th", null, x)))), this.tabelle));
  }

  _uh(s) { return this.lage.zu(s)?.uh || null; }

  /** Auf die Uhr getippt: Welche halbe Stunde liegt dort? */
  _bei(winkel) {
    this.wahl = Math.floor(((winkel - 30 * ersteStunde() + 720) % 360) / 15);
    this.auffrischen();
  }

  /** Für die Seite einer Aktie. null: Dazu gibt es noch keine Zahlen. */
  karte(s) {
    if (!this._uh(s)) return null;
    this.karteElement.setAttribute("href", `#uhr=${s}`);
    this.kartenAktie = s;
    this._karteAuffrischen();
    return this.karteElement;
  }

  _karteAuffrischen() {
    const uh = this._uh(this.kartenAktie), ab = ersteStunde(), { wild } = spitzen(uh), heute = this.lage.heute(), nr = heute ? geradeNr(ab) : -1;
    this.klein.zeigen({ uh, ab, t: nr >= 0 ? Date.now() : null });
    this.kartenWort.textContent = `Börsen-Uhr für ${this.lage.name(this.kartenAktie)}`;
    this.kartenTitel.textContent = `Am wildesten ${zeitraum(wild, ab)}`;
    this.kartenText.textContent = nr >= 0 && !uh[nr][0] ? `Gerade wird ${this.lage.name(this.kartenAktie)} noch kaum gehandelt.` : nr >= 0 ? `Gerade ${{ "am wildesten": "ist es am wildesten", wild: "ist es wild", normal: "geht es normal zu", ruhig: "ist es ruhig" }[wort(uh, nr)]}: meist bis zu ${hundertstel(uh[nr][0])} in einer halben Stunde.`
      : `Dann läuft ${this.lage.name(this.kartenAktie)} oft bis zu ${hundertstel(uh[wild[0]][0])} weg. Ein hoher Hebel ist dann am gefährlichsten.`;
  }

  /** Die ganze Seite, null: noch keine Zahlen. Bei einer anderen Aktie beginnt sie wieder bei jetzt oder bei der wildesten Zeit. */
  seite(s) {
    if (!this._uh(s)) return null;
    if (s !== this.s || !this.oben.isConnected) Object.assign(this, { s, wahl: null });
    this.auffrischen();
    return [this.oben, this.unten, this.alle, this.fuss];
  }

  auffrischen() {
    const { s } = this, uh = this._uh(s), name = this.lage.name(s), ab = ersteStunde(), { wild, ruhig } = spitzen(uh), jetzt = this.lage.heute() ? geradeNr(ab) : -1, nr = this.wahl ?? (jetzt >= 0 ? jetzt : wild[0]), w = uh[nr];
    this.gross.zeigen({ uh, ab, wahl: nr, t: jetzt >= 0 ? Date.now() : null });
    this.titel.textContent = `${name} ist ${zeitraum(wild, ab)} am wildesten`;
    this.dazu.textContent = `Am ruhigsten ist es im Handel ${zeitraum(ruhig, ab)}.`;
    this.zeit.textContent = `${beginn(nr, ab)} bis ${beginn(nr + 1, ab)} Uhr`;
    this.wie.textContent = nr === jetzt ? `jetzt, ${wort(uh, nr)}` : wort(uh, nr);
    this.wie.className = ["wild", "am wildesten"].includes(wort(uh, nr)) ? "warm" : "leise";
    this.text.replaceChildren(...(w[0] ? [`An einem normalen Tag läuft ${name} in dieser halben Stunde bis zu `, el("b", null, hundertstel(w[0])), " weg, rauf oder runter. An jedem zehnten Tag sind es mehr als ", el("b", null, hundertstel(w[1])), "."]
      : [`So früh wird ${name} in den USA kaum gehandelt. Für diese halbe Stunde gibt es deshalb zu wenige Kurse.`]));
    this.folge.textContent = w[0] ? folge(w, this.lage.schein(s)) : "";
    this.folge.hidden = !w[0];
    Object.assign(this.regler, { value: nr });
    this.regler.setAttribute("aria-valuetext", `${this.zeit.textContent}, ${this.wie.textContent}`);
    this.tabelle.replaceChildren(...uh.map((x, i) => el("tr", { class: i === nr ? "hier" : "" }, el("td", null, `${beginn(i, ab)} Uhr`), ...x.map((y) => el("td", null, x[0] ? hundertstel(y) : "–")))));
    this.fuss.textContent = `Gezählt aus den echten Kursen der letzten Wochen. Kommen Quartalszahlen oder US-Zahlen, kann es zu jeder Zeit viel wilder werden.`;
  }

  /** Die Zeit geht weiter: Zeiger und „gerade“ auffrischen, wenn sie jemand sieht. */
  sichtbare() {
    if (this.karteElement.isConnected && this._uh(this.kartenAktie)) this._karteAuffrischen();
    if (this.oben.isConnected && this._uh(this.s)) this.auffrischen();
  }
}
