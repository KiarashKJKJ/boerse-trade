// „Warum fällt Nvidia?“ Zuerst: Fällt nur sie, ihre ganze Gruppe oder der ganze Markt? Das zeigen die Kurse, live. Dann: Welche Nachricht passt dazu?
// Die hat das System herausgesucht (signal_system/warum.py), sie kommt mit der Antwort zu einer Aktie:
//   g so weit ging es, seit t0, n 1 = nach Börsenschluss · m der Markt, r [Gruppe, [[Kürzel, Veränderung] …]] · z [von, bis] der Abschnitt, in dem am
//   meisten passierte, b wie viel, a „sprung“, „pause“ oder „verteilt“, mz der Markt in dieser Zeit · s Schlagzeile zur Aktie, u zum Markt oder zur Gruppe:
//   [Titel, Quelle, Zeit, Link, Thema, 1 = wahrscheinlich, Kürzel der Aktie, um die es darin geht] · e der letzte Börsenstart (starts.js)
import { aufDeutsch, el, sicherer } from "./ansicht.js";
import { prozent, zahl } from "./chart.js";

const RUHIG = 0.0005; // weniger als 0,05 %: praktisch unverändert

/** Der mittlere Wert: Ein einzelner Ausreißer macht noch keine Bewegung der ganzen Gruppe. */
export function mitte(werte) {
  const w = [...werte].sort((a, b) => a - b), i = w.length >> 1;
  return w.length % 2 ? w[i] : (w[i - 1] + w[i]) / 2;
}

/** Wer zieht hier? v, markt und gruppe (Liste) sind Veränderungen (0,01 = 1 %). b und g: So stark macht die Aktie es sonst mit, wenn sich der Markt
 *  oder ihre Gruppe bewegt. ueblich: ihre gewöhnliche Tagesbewegung. Rückgabe: [„kaum“, „markt“, „gruppe“ oder „allein“, erklärt das nur einen Teil?] */
export function ursache({ v, markt, gruppe = [], b = 1, g = 1, ueblich = 0.02 }) {
  if (Math.abs(v) < Math.max(0.003, 0.3 * ueblich)) return ["kaum", false];
  const vomMarkt = Number.isFinite(markt) ? (b * markt) / v : 0, vonGruppe = gruppe.length ? (g * mitte(gruppe)) / v : 0;
  if (vomMarkt >= 0.6) return ["markt", false];
  if (vonGruppe >= 0.6) return ["gruppe", false];
  if (Math.max(vomMarkt, vonGruppe) >= 0.35) return [vomMarkt > vonGruppe ? "markt" : "gruppe", true];
  return ["allein", false];
}

/** Der Satz dazu. war: Die Bewegung ist vorbei, zum Beispiel am Wochenende. */
export function erklaerung([art, teils], { name, v, markt, marktName, gruppe, gruppenName, war }) {
  const hoch = v > 0, wort = (auf) => (auf ? ["steigt", "steigen", "gestiegen"] : ["fällt", "fallen", "gefallen"]), [eine, viele, vorbei] = wort(hoch);
  if (art === "kaum") return "So kleine Bewegungen sind normal, dafür gibt es meistens keinen Grund.";
  const mit = gruppe.filter((x) => x * v > 0 && Math.abs(x) >= 0.001).length, wer = `${mit === gruppe.length ? "alle" : mit > gruppe.length / 2 ? "die meisten" : "viele"} ${gruppenName}`;
  const denn = art === "markt" ? (war ? `der ganze Markt ist ${vorbei}` : `der ganze Markt ${eine}`) : war ? `${wer} sind ${vorbei}` : `${wer} ${viele}`;
  if (teils) return `Zum Teil ${war ? "lag" : "liegt"} es nicht an ${name}, denn ${denn}. ${name} ${war ? "ging" : "geht"} aber stärker mit als sonst.`;
  if (art === "markt") return war ? `Es lag nicht an ${name}. Der ganze Markt ist ${vorbei}.` : `Es liegt nicht an ${name}. Gerade ${eine} der ganze Markt.`;
  if (art === "gruppe") return war ? `Es lag nicht an ${name}. ${wer[0].toUpperCase()}${wer.slice(1)} sind ${vorbei}.` : `Es liegt nicht an ${name}. Gerade ${viele} ${wer}.`;
  const [dagegen, , dagegenVorbei] = wort(!hoch), gegen = Number.isFinite(markt) && markt * v < 0 && Math.abs(markt) >= 0.002, alle = gruppe.length ? `Der ${marktName} und die anderen ${gruppenName}` : `Der ${marktName}`;
  return `Es ${war ? "lag" : "liegt"} an ${name} selbst. ${gegen ? `Der ${marktName} ${war ? `ist sogar ${dagegenVorbei}` : `${dagegen} sogar`}.`
    : `${alle} ${gruppe.length ? (war ? "haben" : "machen") : war ? "hat" : "macht"} das nicht ${war ? "mitgemacht" : "mit"}.`}`;
}

/** Welche Schlagzeile gehört dazu? Bewegt sich nur diese Aktie, kann es nur die über sie sein, beim ganzen Markt nur die über alle. Sonst geht die
 *  wahrscheinlichere vor. */
export function schlagzeile([art, teils], { s = null, u = null }) {
  if (art === "kaum") return null;
  if (!teils && art !== "gruppe") return art === "allein" ? s : u;
  return (teils ? [s, u] : [u, s]).filter(Boolean).sort((a, b) => b[5] - a[5])[0] || null;
}

const weit = (x) => (Math.abs(x) < RUHIG ? "kaum verändert" : `${zahl(100 * Math.abs(x), 1)}\u00a0% ${x > 0 ? "hoch" : "runter"}`);

export class Warum {
  /** lage: bewegung(s) → { v, war, wann, markt, marktName, gruppe: [[Kürzel, Veränderung] …], gruppenName, b, g, ueblich, wa oder null, sucht: Die Antwort ist noch
   *  unterwegs } oder null (keine Kurse) · name(s) · uhr(t) · tag(t) → „heute“, „gestern“ oder „am Donnerstag“ · ohneFinger(tun) */
  constructor(s, lage) {
    Object.assign(this, { s, lage, titel: el("h2"), satz: el("p"), reihen: el("div", { class: "vergleich" }), nachricht: el("div"), abschnitt: el("p", { class: "leise" }), balken: new Map(), stand: "" });
    this.element = el("section", { class: "karte warum", hidden: true }, this.titel, this.satz, this.reihen, this.nachricht, this.abschnitt);
  }

  auffrischen() {
    const { s, lage } = this, d = lage.bewegung(s), name = lage.name(s);
    this.element.hidden = !d;
    if (!d) return;
    const werte = d.gruppe.map(([, x]) => x), art = ursache({ ...d, gruppe: werte }), hoch = d.v > 0, breit = d.marktName === "Nasdaq" ? "die großen Technikfirmen" : "die 500 größten US-Firmen";
    const setzen = (e, text) => { if (e.textContent !== text) e.textContent = text; };
    setzen(this.titel, art[0] === "kaum" ? (d.war ? `${name} hat sich ${d.wann} kaum bewegt` : `${name} bewegt sich gerade kaum`)
      : d.war ? `Warum ist ${name} ${d.wann} ${hoch ? "gestiegen" : "gefallen"}?` : `Warum ${hoch ? "steigt" : "fällt"} ${name}?`);
    setzen(this.satz, erklaerung(art, { ...d, name, gruppe: werte }));
    this._vergleich([[name, "", d.v], werte.length && [`Andere ${d.gruppenName}`, d.gruppe.map(([x]) => lage.name(x)).join(", "), mitte(werte)], Number.isFinite(d.markt) && [d.marktName, breit, d.markt]].filter(Boolean));
    this._grund(art, d);
  }

  _vergleich(zeilen) {
    const spanne = Math.max(0.01, ...zeilen.map(([, , x]) => Math.abs(x)));
    for (const [name, r] of this.balken) if (!zeilen.some((z) => z[0] === name)) { r.e.remove(); this.balken.delete(name); }
    zeilen.forEach(([name, unter, x], i) => {
      if (!this.balken.has(name)) {
        const r = { klein: el("small"), balken: el("i"), wert: el("b") };
        r.e = el("div", { class: "reihe" }, el("div", { class: "wer" }, el("b", null, name), r.klein), el("div", { class: "balkenfeld", "aria-hidden": "true" }, r.balken), r.wert);
        this.balken.set(name, r);
      }
      const r = this.balken.get(name), art = Math.abs(x) < RUHIG ? "null" : x > 0 ? "hoch" : "runter";
      if (r.klein.textContent !== unter) r.klein.textContent = unter;
      if (r.wert.textContent !== prozent(x)) r.wert.textContent = prozent(x);
      r.wert.className = `pille ${art}`;
      r.balken.className = art;
      r.balken.style.width = `${((50 * Math.abs(x)) / spanne).toFixed(1)}%`;
      if (this.reihen.children[i] !== r.e) this.reihen.insertBefore(r.e, this.reihen.children[i] || null);
    });
  }

  /** Die Nachricht dazu und wann am meisten passiert ist. Das kommt vom System und passt nur, solange es noch in dieselbe Richtung geht. */
  _grund(art, d) {
    const { lage } = this, wa = art[0] !== "kaum" && d.wa?.g * d.v > 0 ? d.wa : null, m = wa && schlagzeile(art, wa), sucht = !wa && art[0] !== "kaum" && d.sucht;
    const stand = JSON.stringify([m, wa?.z, wa?.b, sucht, d.marktName]);
    if (stand === this.stand) return;
    lage.ohneFinger(() => { // sonst ginge ein Tipp auf den Artikel verloren
      this.stand = stand;
      this.nachricht.replaceChildren(...(m ? [this._artikel(m)] : sucht ? [el("p", { class: "warten", role: "status" }, el("span", { class: "dreher" }), "Ich suche die passende Nachricht …")]
        : wa ? [el("p", { class: "leise" }, "Eine Nachricht, die dazu passt, habe ich nicht gefunden.")] : []));
      this.abschnitt.textContent = wa?.z ? this._abschnitt(wa, d.marktName) : "";
      this.abschnitt.hidden = !this.abschnitt.textContent;
    });
  }

  _artikel([titel, quelle, zeit, link, thema, sicher, aktie]) {
    const { lage } = this, adresse = sicherer(link), aussen = { target: "_blank", rel: "noopener noreferrer" };
    return el("div", { class: "deswegen" }, el("small", null, `${sicher ? "Wahrscheinlich" : "Vielleicht"} wegen dieser Nachricht`), el("b", null, `${aktie && aktie !== this.s ? `${lage.name(aktie)}: ` : ""}${thema || "Nachricht"}`), el("p", null, `„${titel}“`),
      el("small", null, `${quelle}, ${lage.tag(zeit)} um ${lage.uhr(zeit)} Uhr`),
      el("div", { class: "knoepfe" }, adresse && el("a", { class: "merker", href: adresse, ...aussen }, "Artikel lesen"), el("a", { class: "merker", href: aufDeutsch(titel), ...aussen }, "Auf Deutsch")));
  }

  /** „Am meisten passierte zwischen 16:05 und 16:15 Uhr: 1,4 % runter. Der Nasdaq war in der Zeit kaum verändert.“ */
  _abschnitt({ z: [von, bis], b, a, mz }, marktName) {
    const { uhr } = this.lage, markt = mz === null || mz === undefined ? "" : Math.abs(mz) < RUHIG ? ` Der ${marktName} hat sich dabei kaum bewegt.` : ` Beim ${marktName} waren es dabei ${weit(mz)}.`;
    if (a === "verteilt") return "Es ging nach und nach, nicht auf einen Schlag.";
    return `${a === "pause" ? "Am meisten passierte, während die Börse zu war" : `Am meisten passierte zwischen ${uhr(von)} und ${uhr(bis)} Uhr`}: ${weit(b)}.${markt}`;
  }
}
