// „Was kommt nach so einem Start?“ Die Aktie eröffnet heute 3 % tiefer als gestern: Wie ging es nach den ähnlichsten Starts der letzten Jahre bis zum
// Abend weiter? Gezählt hat das System (statistik.js), hier steht, was es heißt, immer im Vergleich mit einem ganz gewöhnlichen Tag.
import { el, schiebbar, symbol } from "./ansicht.js";
import { prozent, zahl } from "./chart.js";
import { datum, hundertstel, zaehlung } from "./statistik.js";

/** Welche Stufe passt zu diesem Sprung (in Prozent)? −14 … 14, 0 = ohne Sprung. */
export function stufeZu(stufen, sprung) {
  const x = Math.abs(sprung), weit = (s) => Math.abs(Math.log(s / x));
  if (x < 0.35) return 0;
  return Math.sign(sprung) * (1 + stufen.reduce((a, s, i) => (weit(s) < weit(stufen[a]) ? i : a), 0));
}
export const faelle = (st, stufe) => zaehlung(stufe ? st[stufe < 0 ? "u" : "o"][Math.abs(stufe) - 1] : st.n);
/** Die Stufe, zu der es genug Fälle gibt und die dieser am nächsten liegt. */
const mitFaellen = (st, stufe) => { let i = stufe; while (i && !faelle(st, i)) i -= Math.sign(i); return i; };

/** −0,031 → „3,1 % tiefer“, 0,001 → „fast unverändert“ */
export const sprungWort = (sprung) => (Math.abs(sprung) < 0.0035 ? "fast unverändert" : `${zahl(100 * Math.abs(sprung), 1)}\u00a0% ${sprung < 0 ? "tiefer" : "höher"}`);
/** „ging es 29-mal wieder hoch“ */
const ging = (z, stufe) => `ging es bis zum Abend ${z.hoch}-mal ${stufe < 0 ? "wieder hoch" : stufe > 0 ? "noch weiter hoch" : "hoch"}`;

/** Ist das öfter als sonst? Bei 50 Fällen sind vier mehr oder weniger ganz gewöhnlich, auch acht kommen manchmal von selbst zustande. */
export function vergleich(z, alle) {
  const normal = Math.round((z.n * alle.hoch) / alle.n), mehr = ((z.hoch - (z.n * alle.hoch) / alle.n) * 50) / z.n, art = mehr > 0 ? "öfter" : "seltener";
  const wie = `An ganz normalen Tagen geht es ${normal} von ${z.n} Mal hoch.`;
  if (Math.abs(mehr) < 4) return [wie, "Das ist praktisch dasselbe. Der Start allein sagt also nichts darüber, wie der Tag endet."];
  if (Math.abs(mehr) < 8) return [wie, `Nach so einem Start passiert es also etwas ${art}. Das kann aber auch Zufall sein.`];
  return [wie, `Nach so einem Start passiert es also deutlich ${art}. Sicher ist es trotzdem nicht.`];
}

/** Lauter kleine Pfeile: so oft ging es hoch, so oft runter. */
const pfeile = (z) => el("div", { class: "pfeile", role: "img", "aria-label": `${z.hoch} von ${z.n} standen am Abend höher als beim Start` }, Array.from({ length: z.n }, (_, i) => el("i", { class: i < z.hoch ? "hoch" : "runter" })));

export class Starts {
  /** lage: zu(s) → die Zahlen aus statistik.js · daten() → stufen, hebel, bis · name(s) · schein(s) → { h, meiner } · start(s) → der letzte oder nächste
   *  Start: { sprung, art: „vor“ oder „offen“ oder „war“, wann: „heute“ oder „am Donnerstag“, danach: so weit ging es seitdem } oder null */
  constructor(lage) {
    Object.assign(this, { lage, s: "", stufe: null, hebel: 0, kartenTitel: el("b"), kartenText: el("p"), titel: el("h1"), dazu: el("p", { class: "satz-dazu" }), bild: el("div"), normal: el("p"), heisst: el("p"), wo: el("h2"), wieder: el("button", { type: "button", class: "zu-heute" }) });
    this.karteElement = el("a", { class: "karte tipp" }, symbol("sonne"), el("div", null, this.kartenTitel, this.kartenText), symbol("weiter", "symbol leise"));
    this.knauf = el("b");
    this.fuellung = el("i");
    this.marke = el("i", { class: "jetzt" });
    this.regler = el("input", { type: "range", step: 1, "aria-label": "Womit startet die Aktie?", oninput: () => this._stellen(this.stufen[Number(this.regler.value)]) });
    this.schieber = el("div", { class: "schieber startregler" }, el("div", { class: "schiene" }, this.fuellung), this.marke, this.knauf, this.regler);
    schiebbar(this.schieber, (wo) => this._stellen(this.stufen[Math.max(0, Math.min(this.stufen.length - 1, Math.round(wo * (this.stufen.length - 1))))]));
    this.wieder.addEventListener("click", () => { this.stufe = null; this.auffrischen(); });
    this.enden = [el("span"), el("span")];
    this.kacheln = el("div", { class: "daten zwei" });
    this.wahl = el("div", { class: "takte", role: "group", "aria-label": "Hebel" });
    this.scheine = el("div", { class: "anteile" });
    this.fuss = el("p", { class: "leise mitte" });
    this.teile = [el("section", { class: "abwaegung starts" }, el("p", { class: "leise" }, "Was kommt nach so einem Start?"), this.titel, this.dazu, this.bild),
      el("div", { class: "karte rat" }, this.normal, this.heisst),
      el("div", { class: "karte wenn" }, el("header", null, this.wo, this.wieder), this.schieber, el("div", { class: "enden" }, this.enden)),
      el("div", { class: "karte" }, el("h2", null, "So ging es bis zum Abend weiter"), this.kacheln),
      el("div", { class: "karte" }, el("h2", null, "Und ein Schein, gekauft beim Start?"), this.wahl, this.scheine, el("p", { class: "leise" }, "Auch wenn die Richtung am Abend stimmt: Unterwegs kann der Knock-out schon erreicht sein. Dann ist der Schein weg.")), this.fuss];
  }

  _st(s) { return this.lage.zu(s)?.st || null; }

  /** Für die Seite einer Aktie und den Börsenstart. null: keine Zahlen, oder der Start ist gerade nicht bekannt. */
  karte(s) {
    const st = this._st(s), start = st && this.lage.start(s);
    if (!start) return null;
    const stufe = mitFaellen(st, stufeZu(this.lage.daten().stufen, 100 * start.sprung)), z = faelle(st, stufe);
    if (!z) return null;
    this.karteElement.setAttribute("href", `#starts=${s}`);
    this.kartenTitel.textContent = this._satz(s, start);
    this.kartenText.textContent = `Nach ${z.n} solchen Starts ${ging(z, stufe)}.`;
    return this.karteElement;
  }

  /** „Nvidia ist heute 3,1 % tiefer gestartet“ */
  _satz(s, { sprung, art, wann }) {
    return art === "vor" ? `${this.lage.name(s)} würde gerade ${sprungWort(sprung)} starten` : `${this.lage.name(s)} ist ${wann} ${sprungWort(sprung)} gestartet`;
  }

  /** Die ganze Seite, null: noch keine Zahlen. */
  seite(s) {
    const st = this._st(s);
    if (!st) return null;
    if (s !== this.s || !this.titel.isConnected) Object.assign(this, { s, stufe: null, hebel: 0 });
    this.auffrischen();
    return this.teile;
  }

  _stellen(stufe) {
    this.stufe = stufe;
    this.auffrischen();
  }

  auffrischen() {
    const { s } = this, st = this._st(s), { stufen, hebel, bis } = this.lage.daten(), start = this.lage.start(s), alle = zaehlung(st.a), name = this.lage.name(s);
    this.stufen = Array.from({ length: 2 * stufen.length + 1 }, (_, i) => i - stufen.length).filter((i) => faelle(st, i));
    const heute = start ? mitFaellen(st, stufeZu(stufen, 100 * start.sprung)) : null, stufe = this.stufe ?? heute ?? 0, z = faelle(st, stufe), eigen = this.stufe === null || this.stufe === heute;
    const wort = stufe ? `${zahl(stufen[Math.abs(stufe) - 1], stufen[Math.abs(stufe) - 1] % 1 ? 2 : 0).replace(/(,\d)0$/, "$1")}\u00a0% ${stufe < 0 ? "tiefer" : "höher"}` : "ohne Sprung";
    this.titel.textContent = `Nach ${z.n} solchen Starts ${ging(z, stufe)}`;
    this.dazu.textContent = start && eigen ? `${this._satz(s, start)}.${start.art !== "vor" && start.danach !== null ? ` ${start.art === "war" ? "Danach ging es" : "Seitdem geht es"} ${Math.abs(start.danach) < 0.0005 ? "seitwärts" : `${zahl(100 * Math.abs(start.danach), 1)}\u00a0% ${start.danach > 0 ? "hoch" : "runter"}`}.` : ""}`
      : `Angenommen, ${name} startet ${stufe ? `${wort} als am Tag davor` : wort}.`;
    this.bild.replaceChildren(pfeile(z));
    [this.normal.textContent, this.heisst.textContent] = vergleich(z, alle);
    this._schieben(stufe, heute, wort, stufen);
    this.kacheln.replaceChildren(el("span", null, "Meistens zwischen", el("b", null, `${prozent(z.tief / 1e4)} und ${prozent(z.hochBis / 1e4)}`)), el("span", null, "Kurs von gestern wieder da", el("b", null, `${z.zurueck} von ${z.n} Mal`)));
    this._schein(z, hebel);
    this.fuss.textContent = `Gezählt sind die ${z.n} ähnlichsten Starts seit ${datum(this.lage.zu(s).seit)}, ${stufe ? `zwischen ${hundertstel(Math.min(Math.abs(z.von), Math.abs(z.bis)))} und ${hundertstel(Math.max(Math.abs(z.von), Math.abs(z.bis)))} ${stufe < 0 ? "tiefer" : "höher"}` : "alle fast ohne Sprung"}. Stand: ${datum(bis)}. Was früher war, muss nicht wieder so kommen.`;
  }

  _schieben(stufe, heute, wort, stufen) {
    const n = this.stufen.length - 1, ort = (i) => (100 * this.stufen.indexOf(i)) / n, mitte = ort(0), hier = ort(stufe), art = stufe < 0 ? "runter" : "hoch";
    this.wo.textContent = stufe === heute ? "Und bei einem anderen Start?" : stufe ? `Start ${wort}` : "Start ohne Sprung";
    this.wieder.textContent = heute === null ? "" : "Zurück";
    this.wieder.hidden = heute === null || stufe === heute;
    this.knauf.style.left = `${hier}%`;
    this.knauf.className = stufe ? art : "";
    this.fuellung.className = `fuellung ${art}`;
    this.fuellung.style.left = `${Math.min(mitte, hier)}%`;
    this.fuellung.style.right = `${100 - Math.max(mitte, hier)}%`;
    this.marke.hidden = heute === null || heute === stufe;
    if (heute !== null) this.marke.style.left = `${ort(heute)}%`;
    Object.assign(this.regler, { min: 0, max: n, value: this.stufen.indexOf(stufe) });
    this.regler.setAttribute("aria-valuetext", `Start ${wort}. ${this.titel.textContent}`);
    this.enden[0].textContent = `${zahl(stufen[-this.stufen[0] - 1], 0)} % tiefer`;
    this.enden[1].textContent = `${zahl(stufen[this.stufen[n] - 1], 0)} % höher`;
  }

  _schein(z, hebel) {
    const { h } = this.lage.schein(this.s), da = this.hebel || hebel.reduce((a, x) => (Math.abs(x - h) < Math.abs(a - h) ? x : a)), i = hebel.indexOf(da);
    if (!this.wahl.firstChild) this.wahl.append(...hebel.map((x) => el("button", { type: "button", onclick: () => { this.hebel = x; this.auffrischen(); } }, `${x}x`)));
    [...this.wahl.children].forEach((k, j) => k.setAttribute("aria-pressed", String(j === i)));
    this.scheine.replaceChildren(...[["Long", z.long[i]], ["Short", z.short[i]]].map(([was, weg]) => {
      const balken = el("i");
      balken.style.width = `${(100 * weg) / z.n}%`;
      return el("div", null, el("span", null, `${was} ${da}x`), el("div", { class: "anteil", "aria-hidden": "true" }, balken), el("b", null, `${weg} von ${z.n}`), el("small", null, weg ? "bis zum Abend wertlos" : "keiner wurde wertlos"));
    }));
  }
}
