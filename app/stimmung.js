// Stimmungs-Anzeige: ein Tacho. Ganz links haben alle Angst und verkaufen, ganz rechts wollen alle kaufen. Die Zahl von 0 bis 100 rechnet das
// System aus echten Kursen (signal_system/stimmung.py), hier steht, was sie heißt. Der Zeiger bleibt derselbe und schwenkt zum neuen Wert.
import { el, symbol } from "./ansicht.js";
import { zahl } from "./chart.js";

const ZONEN = [ // bis zu diesem Wert
  [24, "Große Angst", "Fast alle haben Angst und verkaufen.", "runter"], [44, "Angst", "Viele sind vorsichtig und verkaufen eher.", "runter"],
  [55, "Ausgeglichen", "Nicht mehr Angst und nicht mehr Gier als sonst.", ""], [75, "Gier", "Viele wollen kaufen.", "hoch"], [100, "Große Gier", "Fast alle wollen kaufen.", "hoch"],
];
export const zone = (wert) => { const [, wort, satz, ton] = ZONEN.find(([bis]) => wert <= bis); return { wort, satz, ton }; };
const SEITE = { hoch: "dafuer", runter: "dagegen", "": "" }; // grüne, rote oder graue Zeile

/** Was das System schickt: [Zeit, Wert, Ränge, Werte, [Aktien darüber, von], Verlauf]. Alles andere (auch ein älteres System) heißt: noch nichts da. */
export function lesen(sm) {
  if (!Array.isArray(sm) || !Number.isFinite(sm[1]) || sm[1] < 0 || sm[1] > 100 || !Array.isArray(sm[5])) return null;
  const [zeit, wert, raenge, werte, [darueber, von], verlauf] = sm;
  return { zeit, wert, raenge, werte, darueber, von, verlauf };
}

const prozent = (x) => `${zahl(Math.abs(x), 1)} %`;
const imJahr = (rang, [mehr, viel], [weniger, wenig]) => (rang >= 100 ? `So ${viel} wie nie im letzten Jahr.` : rang <= 0 ? `So ${wenig} wie nie im letzten Jahr.`
  : rang >= 50 ? `${mehr} als an ${rang} von 100 Tagen im letzten Jahr.` : `${weniger} als an ${100 - rang} von 100 Tagen im letzten Jahr.`);
const brachten = (x) => (Math.abs(x) < 0.05 ? "genauso viel wie" : `${prozent(x)} ${x < 0 ? "weniger" : "mehr"} als`);

/** Die fünf Anzeiger in Worten: [Symbol, Überschrift, Satz, Rang]. Ein fehlender (Rang −1) fällt weg. */
export function anzeiger({ raenge, werte, darueber, von }) {
  const [vix, trend, , anleihen, risiko] = werte;
  return [
    () => ["stand", `Angst-Barometer VIX: ${zahl(vix, 1)}`, imJahr(raenge[0], ["Ruhiger", "ruhig"], ["Unruhiger", "unruhig"])],
    () => ["aktien", `S&P 500: ${prozent(trend)} ${trend < 0 ? "unter" : "über"} seinem Schnitt`, `Gemeint sind die letzten 125 Handelstage. ${imJahr(raenge[1], ["Stärker", "stark"], ["Schwächer", "schwach"])}`],
    () => ["bilanz", `${darueber} von ${von} Aktien stehen gut da`, `Sie liegen über ihrem Schnitt der letzten 50 Tage. ${imJahr(raenge[2], ["Mehr", "viele"], ["Weniger", "wenige"])}`],
    () => ["schild", anleihen < 0 ? "Staatsanleihen laufen besser als Aktien" : "Aktien laufen besser als Staatsanleihen", `In den letzten 20 Handelstagen brachten sie ${prozent(anleihen)} mehr. Staatsanleihen kauft, wer es sicher haben will.`],
    () => ["wuerfel", `Riskante Anleihen sind ${{ hoch: "beliebt", runter: "unbeliebt", "": "so beliebt wie sonst" }[zone(raenge[4]).ton]}`, `In den letzten 20 Handelstagen brachten sie ${brachten(risiko)} sichere. Riskante kauft nur, wer keine Angst hat.`],
  ].map((zeile, i) => (raenge[i] >= 0 ? [...zeile(), raenge[i]] : null)).filter(Boolean);
}

/** „Was heißt das für dich?“ */
export function bedeutung({ wert, werte: [vix], raenge }) {
  const { ton } = zone(wert), saetze = [];
  if (ton === "runter") saetze.push("Bei Angst schwanken die Kurse stärker. Ein Schein mit hohem Hebel ist dann schneller wertlos.");
  else if (ton === "hoch") saetze.push("Bei Gier haben viele schon gekauft. Kommt dann eine schlechte Nachricht, kann es schnell nach unten gehen.");
  else saetze.push("Gerade nichts Besonderes: Die Börse ist weder ängstlich noch übermütig.");
  if (raenge[0] >= 0 && vix) saetze.push(`Nach dem VIX rechnen die Profis beim S&P 500 mit ungefähr ${zahl(vix / Math.sqrt(252), 1)} % Bewegung am Tag. Einzelne Aktien schwanken noch mehr.`);
  return [...saetze, "Das ist kein Kaufsignal. Die Stimmung kann wochenlang so bleiben."];
}

const SVG = "http://www.w3.org/2000/svg";
const s = (name, attribute = {}, ...kinder) => { const e = document.createElementNS(SVG, name); for (const [k, v] of Object.entries(attribute)) e.setAttribute(k, v); e.append(...kinder); return e; };
const ort = (wert, r) => { const w = Math.PI * (1 - wert / 100); return `${(100 + r * Math.cos(w)).toFixed(2)} ${(100 - r * Math.sin(w)).toFixed(2)}`; };
const bogen = (von, bis, r) => `M${ort(von, r)}A${r} ${r} 0 0 1 ${ort(bis, r)}`;

let nr = 0;
/** Halbkreis mit Skala und Zeiger. klein: für die Karte auf der Startseite. */
function tacho(klein) {
  const farbe = `skala${nr++}`, verlauf = s("linearGradient", { id: farbe, gradientUnits: "userSpaceOnUse", x1: 10, y1: 0, x2: 190, y2: 0 });
  verlauf.append(...[[0, "#ff7d72"], [0.3, "#ffb9b1"], [0.5, "#dfe7e6"], [0.7, "#a9f5dd"], [1, "#4fe0b4"]].map(([wo, ton]) => s("stop", { offset: wo, "stop-color": ton })));
  const striche = (jeder, r) => Array.from({ length: 100 / jeder + 1 }, (_, i) => `M${ort(i * jeder, 75)}L${ort(i * jeder, r)}`).join("");
  const zeiger = s("g", { class: "zeiger" }, s("path", { class: "nadel", d: "M100 23.5L102.6 100a2.6 2.6 0 0 1-5.2 0z" }));
  const bild = s("svg", { viewBox: "0 0 200 110", "aria-hidden": "true" }, s("defs", {}, verlauf), s("path", { class: "bogen", d: bogen(0, 100, 87), stroke: `url(#${farbe})` }),
    ...(klein ? [] : [s("path", { class: "strich", d: striche(5, 70.5) })]), s("path", { class: "strich gross", d: striche(25, klein ? 64 : 66) }), zeiger, s("circle", { class: "nabe", cx: 100, cy: 100, r: klein ? 8 : 6 }));
  const e = el("div", { class: `tacho ${klein ? "klein" : ""}`, "aria-hidden": "true" }, bild, el("div", { class: "enden" }, el("span", null, "Angst"), el("span", null, "Gier")));
  return { e, zeigen(wert) { zeiger.style.transform = `rotate(${(1.8 * wert - 90).toFixed(1)}deg)`; } };
}

/** Die letzten Handelstage als Linie. Mit dem Finger darauf steht darüber der Wert von damals. */
function linie(verlauf) {
  const breite = 320, hoehe = 96, letzter = verlauf.length - 1, x = (i) => 4 + (i / letzter) * (breite - 12), y = (w) => 6 + (1 - w / 100) * (hoehe - 12);
  const marke = s("circle", { r: 4.5, cx: x(letzter), cy: y(verlauf[letzter]) }), strich = s("path", { class: "lot", d: "" }), wort = el("p", { class: "leise", "aria-live": "off" });
  const farbe = `verlauf${nr++}`, ton = s("linearGradient", { id: farbe, gradientUnits: "userSpaceOnUse", x1: 0, y1: y(100), x2: 0, y2: y(0) });
  ton.append(...[[0, "#4fe0b4"], [0.42, "#dfe7e6"], [0.58, "#dfe7e6"], [1, "#ff7d72"]].map(([wo, f]) => s("stop", { offset: wo, "stop-color": f })));
  const bild = s("svg", { viewBox: `0 0 ${breite} ${hoehe}`, "aria-hidden": "true" }, s("defs", {}, ton), s("path", { class: "mitte", d: `M0 ${y(50)}H${breite}` }), strich,
    s("path", { class: "kurve", d: `M${verlauf.map((w, i) => `${x(i).toFixed(1)} ${y(w).toFixed(1)}`).join("L")}`, stroke: `url(#${farbe})` }), marke);
  const zeigen = (i) => {
    const w = verlauf[i], her = letzter - i;
    marke.setAttribute("cx", x(i)); marke.setAttribute("cy", y(w));
    strich.setAttribute("d", her ? `M${x(i)} 0V${hoehe}` : "");
    wort.textContent = her ? `Vor ${her} ${her === 1 ? "Handelstag" : "Handelstagen"}: ${w}, ${zone(w).wort}` : `Jetzt: ${w}. ${letzter >= 5 ? `Vor einer Woche: ${verlauf[letzter - 5]}. ` : ""}${letzter >= 21 ? `Vor einem Monat: ${verlauf[letzter - 21]}.` : ""}`;
  };
  const feld = el("div", { class: "stimmungslinie", onpointermove: (e) => { const r = feld.getBoundingClientRect(); zeigen(Math.max(0, Math.min(letzter, Math.round((((e.clientX - r.left) / r.width) * breite - 4) / (breite - 12) * letzter)))); },
    onpointerleave: () => zeigen(letzter), onpointercancel: () => zeigen(letzter) }, bild);
  zeigen(letzter);
  return el("div", { class: "karte" }, el("h2", null, `Die letzten ${verlauf.length} Handelstage`), wort, feld, el("div", { class: "enden" }, el("span", null, letzter >= 55 ? "vor 3 Monaten" : `vor ${letzter} Tagen`), el("span", null, "jetzt")));
}

export class Stimmung {
  /** lage(): der Stand vom System · wann(t): „Heute“ oder „Do, 22:00“ */
  constructor(lage, wann) {
    Object.assign(this, { lage, wann, klein: tacho(true), gross: tacho(false), wort: el("b"), satz: el("p"), titel: el("h1"), zahl: el("p", { class: "stimmungszahl" }), dazu: el("p", { class: "satz-dazu" }), unten: el("div"), fuss: el("p", { class: "leise mitte" }), stand: "" });
    this.karteElement = el("a", { class: "karte tipp stimmungskarte", href: "#stimmung" }, this.klein.e, el("div", null, el("small", null, "Stimmung an der Börse"), this.wort, this.satz), symbol("weiter", "symbol leise"));
    this.oben = el("section", { class: "abwaegung stimmung" }, el("p", { class: "leise" }, "Stimmung an der Börse"), this.gross.e, this.zahl, this.titel, this.dazu);
  }

  /** Am Anfang schwenkt der Zeiger ganz von links hinüber, danach vom letzten Wert zum neuen. */
  _einstellen(teil, wert, anfang) {
    teil.wert = wert;
    teil.e.dataset.ton = zone(wert).ton;
    if (!anfang) return teil.zeigen(wert);
    teil.zeigen(0);
    requestAnimationFrame(() => requestAnimationFrame(() => teil.zeigen(teil.wert)));
  }

  /** Für die Startseite. null: Es gibt noch keine Werte. */
  karte() {
    const d = lesen(this.lage()?.sm);
    if (!d) return null;
    const { wort, satz, ton } = zone(d.wert);
    this._einstellen(this.klein, d.wert, this.klein.wert === undefined);
    this.wort.textContent = wort;
    this.wort.className = ton;
    this.satz.textContent = satz;
    this.karteElement.setAttribute("aria-label", `Stimmung an der Börse: ${wort}, ${d.wert} von 100. ${satz}`);
    return this.karteElement;
  }

  /** Die ganze Seite, null: Es gibt noch keine Werte. Die Elemente bleiben dieselben: Ist sie gerade offen, bringt derselbe Aufruf sie auf den neuen Stand. */
  seite() {
    const d = lesen(this.lage()?.sm);
    if (!d) return null;
    const { wort, satz, ton } = zone(d.wert), stand = JSON.stringify(d);
    this._einstellen(this.gross, d.wert, !this.oben.isConnected);
    if (stand !== this.stand) {
      this.stand = stand;
      this.titel.textContent = wort;
      this.titel.className = ton;
      this.zahl.replaceChildren(el("b", null, String(d.wert)), " von 100");
      this.dazu.textContent = satz;
      const teile = anzeiger(d).map(([bild, titel, text, rang]) => {
        const punkt = el("i");
        punkt.style.left = `${rang}%`;
        return el("div", { class: "grund", "data-seite": SEITE[zone(rang).ton] }, el("span", { class: "merkmal" }, symbol(bild)), el("div", null, el("b", null, titel), el("p", null, text), el("div", { class: "skala", role: "img", "aria-label": `${rang} von 100` }, punkt)));
      });
      this.unten.replaceChildren(el("div", { class: "karte rat" }, el("h2", null, "Was heißt das für dich?"), bedeutung(d).map((x) => el("p", null, x))),
        ...(d.verlauf.length > 5 ? [linie(d.verlauf)] : []),
        el("div", { class: "karte" }, el("h2", null, "Daraus wird die Zahl gerechnet"), el("div", { class: "gruende" }, teile)));
    }
    this.fuss.textContent = `50 ist ein ganz normaler Tag. Das System rechnet das selbst aus echten Kursen aus, verglichen mit dem letzten Jahr. Stand: ${this.wann(d.zeit)}\u00a0Uhr.`;
    return [this.oben, this.unten, this.fuss];
  }
}
