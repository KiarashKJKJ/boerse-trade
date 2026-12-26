// Eine Rangliste, die live mitläuft: oben steht, wer am stärksten steigt, unten, wer am stärksten fällt. Für „Börsenstart live“ und die US-Zahlen.
// Die Zahlen gehen sofort mit, die Plätze wechseln höchstens alle drei Sekunden und nie unter dem Finger.
import { el } from "./ansicht.js";
import { prozent } from "./chart.js";

const GANZ = 9, RAND = 4; // bis zu so vielen Aktien stehen alle da, sonst zuerst nur die vier stärksten und die vier schwächsten

export class Rennen {
  constructor() {
    Object.assign(this, { element: el("div", { class: "rennen" }), reihen: new Map(), alle: false, sortiert: 0, zuletzt: null });
    this.mehr = el("button", { type: "button", class: "rennen-mehr", onclick: () => { this.alle = !this.alle; this.zeigen(this.zuletzt[0], { ...this.zuletzt[1], sofort: true }); } });
  }

  /** Beim nächsten Mal gleich an den richtigen Platz, zum Beispiel wenn die Seite neu aufgeht. */
  neu() { this.sortiert = 0; }

  /** liste: [{ s, n, v: Bewegung oder null, dreht }], die stärkste zuerst. unter(x) → was unter dem Namen steht, spanne: So weit reichen die Balken
   *  mindestens, sofort: ohne zu warten umsortieren, still: Es liegt gerade ein Finger auf dem Bildschirm. */
  zeigen(liste, { unter = () => "", spanne = 0.01, sofort = false, still = false } = {}) {
    this.zuletzt = [liste, { unter, spanne }];
    const jetzt = Date.now() / 1000, namen = new Set(liste.map((x) => x.s)), weit = Math.max(spanne, ...liste.map((x) => Math.abs(x.v ?? 0)));
    for (const [s, r] of this.reihen) if (!namen.has(s)) { r.e.remove(); this.reihen.delete(s); }
    for (const x of liste) {
      if (!this.reihen.has(x.s)) {
        const r = { klein: el("small"), balken: el("i"), wert: el("b") };
        r.e = el("a", { class: "reihe", href: `#aktie=${x.s}` }, el("div", { class: "wer" }, el("b", null, x.n), r.klein), el("div", { class: "balkenfeld", "aria-hidden": "true" }, r.balken), r.wert);
        this.reihen.set(x.s, r);
        this.element.append(r.e);
        sofort = true;
      }
      const r = this.reihen.get(x.s), art = x.v === null || Math.abs(x.v) < 0.0005 ? "null" : x.v > 0 ? "hoch" : "runter", text = x.v === null ? "–" : prozent(x.v), klein = unter(x);
      if (r.wert.textContent !== text) r.wert.textContent = text;
      if (r.klein.textContent !== klein) r.klein.textContent = klein;
      r.wert.className = `pille ${art}`;
      r.balken.className = art;
      r.balken.style.width = `${((50 * Math.abs(x.v ?? 0)) / weit).toFixed(1)}%`;
      r.e.classList.toggle("dreht", Boolean(x.dreht));
    }
    if (!sofort && (still || jetzt - this.sortiert < 3)) return;
    this.sortiert = jetzt;
    const knapp = liste.length > GANZ && !this.alle, da = knapp ? [...liste.slice(0, RAND), null, ...liste.slice(-RAND)] : [...liste, ...(liste.length > GANZ ? [null] : [])];
    const platz = new Map(da.map((x, i) => [x?.s ?? "", i]));
    for (const [s, r] of this.reihen) {
      const zu = platz.has(s);
      r.e.classList.toggle("weg", !zu);
      r.e.inert = !zu;
      r.e.style.setProperty("--platz", String(platz.get(s) ?? RAND));
    }
    this.element.style.setProperty("--anzahl", String(da.length));
    this.element.hidden = !liste.length;
    if (liste.length > GANZ) {
      this.mehr.textContent = knapp ? `${liste.length - 2 * RAND} weitere dazwischen` : "Weniger zeigen";
      this.mehr.style.setProperty("--platz", String(platz.get("")));
      if (this.mehr.parentNode !== this.element) this.element.append(this.mehr);
    } else this.mehr.remove();
  }
}
