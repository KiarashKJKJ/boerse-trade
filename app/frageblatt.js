// „Frag die App“, dritter Teil: das Feld zum Eintippen und die Antwort darunter. Was eine Frage bedeutet, steht in fragen.js, was die App dazu weiß, in
// antworten.js. Die Antwort bleibt stehen und geht mit: Kommt ein neuer Kurs oder ein neuer Stand, ändern sich nur die Stellen, die anders sind.
import { el, symbol } from "./ansicht.js";
import { antworten, beispiele } from "./antworten.js";
import { verstehen } from "./fragen.js";

const setzen = (e, text) => { if (e.textContent !== text) e.textContent = text; };

export class Frageblatt {
  /** lage(): was die App gerade weiß (siehe antworten.js) · karten: Art → (Wert) => Element oder null, dieselbe Karte darf wiederkommen ·
   *  fassung(): ändert sich, sobald in den Karten etwas anderes stehen könnte · auf(): Das Feld wird gebraucht, die Vorschläge sollen zu sehen sein ·
   *  gefragt(f): Es gibt eine neue Antwort · news(): „Überblick“ angetippt · gezeichnet(): Es stehen neue Karten da · ohneFinger(tun) */
  constructor(aussen) {
    Object.assign(this, aussen, { frage: null, zuletzt: [], stand: {} });
    this.feld = el("input", { type: "text", enterkeyhint: "send", autocomplete: "off", maxlength: 200, placeholder: "Frag die App …", "aria-label": "Deine Frage", onfocus: () => this.auf() });
    this.formular = el("form", { class: "fragefeld", onsubmit: (e) => { e.preventDefault(); this.fragen(this.feld.value); } }, symbol("frage"), this.feld, el("button", { type: "submit", "aria-label": "Fragen" }, symbol("pfeil")));
    Object.assign(this, { gefragtWort: el("p", { class: "leise" }), satz: el("h2", { tabindex: -1 }), texte: el("div", { class: "texte" }), teile: el("div", { class: "teile" }), wege: el("div", { class: "knoepfe" }), leise: el("p", { class: "leise" }), mehrWort: el("p", { class: "leise" }), mehr: el("div", { class: "vorschlaege" }) });
    this.element = el("div", { class: "antwort" }, this.gefragtWort, this.satz, this.texte, this.teile, this.wege, this.leise, this.mehrWort, this.mehr);
  }

  /** Noch keine Frage: nur das Feld und Vorschläge zum Antippen, zuerst die eigenen letzten Fragen. */
  leeren() {
    Object.assign(this, { frage: null, stand: {} });
    this.auffrischen();
  }

  fragen(text) {
    const roh = text.trim();
    if (!roh) return this.feld.focus();
    const l = this.lage();
    this.frage = { text: roh, f: verstehen(roh, l.aktien.length ? l.aktien : undefined, this.letzte) };
    this.letzte = this.frage.f;
    if (this.frage.f.was !== "unklar") this.zuletzt = [roh, ...this.zuletzt.filter((x) => x !== roh)].slice(0, 2);
    this.feld.value = "";
    this.feld.blur(); // sonst verdeckt die Tastatur die Antwort
    this.stand = {};
    this.auffrischen();
    this.satz.focus({ preventScroll: true }); // Vorleseprogramme lesen hier weiter
    this.gefragt(this.frage.f);
  }

  /** Alles auf den neuesten Stand bringen. */
  auffrischen() {
    const l = this.lage(), { frage } = this;
    const a = frage ? antworten(frage.f, l) : { satz: "Was möchtest du wissen?", texte: [], teile: [], wege: [], leise: "", mehr: [...new Set([...this.zuletzt, ...beispiele(l)])].slice(0, 7) };
    this.element.dataset.art = frage?.f.was || "";
    setzen(this.gefragtWort, frage ? `„${frage.text}“` : "");
    setzen(this.satz, a.satz);
    setzen(this.leise, a.leise);
    setzen(this.mehrWort, !a.mehr.length ? "" : !frage ? "Tipp etwas ein oder auf eine Frage:" : frage.f.was === "unklar" ? "Versuch es mal so:" : "Weiterfragen:");
    this._neu("texte", a.texte, () => a.texte.map((x) => el("p", null, x)));
    this._neu("teile", [a.teile, a.teile.length ? this.fassung() : ""], () => this._karten(a.teile), () => this.gezeichnet(this.teile));
    this._neu("wege", a.wege, () => a.wege.map(([wort, ziel, bild]) => (ziel === "?news" ? el("button", { type: "button", class: "knopf", onclick: () => this.news() }, symbol(bild), wort) : el("a", { class: "knopf", href: `#${ziel}` }, symbol(bild), wort))));
    this._neu("mehr", a.mehr, () => a.mehr.map((x) => el("button", { type: "button", onclick: () => this.fragen(x) }, this.zuletzt.includes(x) && !frage && symbol("kreislauf"), x)));
  }

  /** Einen Teil nur dann neu zeichnen, wenn darin etwas anderes steht. Unter dem Finger wartet das, sonst ginge ein Tipp verloren. */
  _neu(teil, inhalt, bauen, danach = null) {
    const stand = JSON.stringify(inhalt), alt = this.stand, neu = alt[teil] === undefined;
    if (alt[teil] === stand) return;
    alt[teil] = stand;
    const zeichnen = () => { this[teil].replaceChildren(...bauen()); danach?.(); };
    if (neu) return zeichnen();
    this.ohneFinger(() => { if (this.stand === alt && alt[teil] === stand) zeichnen(); }); // in der Zwischenzeit kam nichts Neueres
  }

  /** Mehrere Zeilen hintereinander stehen zusammen in einer Karte. */
  _karten(teile) {
    const raus = [];
    let liste = null;
    for (const [art, wert] of teile) {
      const e = this.karten[art]?.(wert);
      if (!e) continue;
      if (art !== "zeile") { liste = null; raus.push(...[e].flat()); continue; }
      if (!liste) raus.push(liste = el("div", { class: "karte liste" }));
      liste.append(e);
    }
    return raus;
  }
}
