// Wie weit ging es nach den letzten Quartalszahlen, und hätte ein Schein das überlebt? Die Zeilen kommen fertig vom System (spruenge.py):
// [Tag der Zahlen, v oder n (vor oder nach der Börse), Eröffnung, Tief, Hoch, Schluss], alles in Promille gegenüber dem letzten Schlusskurs davor.
import { el } from "./ansicht.js";
import { prozent, zahl } from "./chart.js";

const AUF = 2, TIEF = 3, HOCH = 4, ZU = 5;
const utc = (o) => new Intl.DateTimeFormat("de-DE", { timeZone: "UTC", ...o }), LANG = utc({ month: "long", year: "numeric" }), KURZ = utc({ month: "short" });

/** So weit ging es im Schnitt, egal ob hoch oder runter (0,056 = 5,6 %). */
export const schnitt = (zeilen) => zeilen.reduce((summe, z) => summe + Math.abs(z[ZU]), 0) / zeilen.length / 1000;
/** Wie oft hätte ein Schein das überlebt? ab: so weit ist der Knock-out vom Kurs weg, −0,02 = 2 % darunter (Long), 0,02 = 2 % darüber (Short) */
export const ueberlebt = (zeilen, ab) => zeilen.filter((z) => (ab < 0 ? z[TIEF] > ab * 1000 : z[HOCH] < ab * 1000)).length;

const mal = (n) => (n === 0 ? "keinmal" : n === 1 ? "einmal" : `${n}-mal`);

/** Ein Satz dazu. schein: { ab } dein eigener, { hebel } = so hoch wäre der Hebel heute ungefähr */
export function urteil(zeilen, { ab, hebel }) {
  const n = zeilen.length;
  if (ab) {
    const gut = ueberlebt(zeilen, ab), weit = `Dein ${ab < 0 ? "Long" : "Short"}-Schein (Knock-out ${zahl(Math.abs(ab) * 100, 1)} % entfernt)`;
    return gut === n ? `${weit} hätte das jedes Mal überlebt.` : gut ? `${weit} hätte das nur ${mal(gut)} von ${n} überlebt.` : `${weit} wäre jedes Mal wertlos gewesen.`;
  }
  const [lang, kurz] = [-1 / hebel, 1 / hebel].map((x) => n - ueberlebt(zeilen, x)), was = `Mit ${hebel}x Hebel wäre ein Schein`;
  if (lang === n && kurz === n) return `${was} jedes Mal wertlos gewesen, egal ob Long oder Short.`;
  if (!lang && !kurz) return `Mit ${hebel}x Hebel hätte ein Schein das jedes Mal überlebt, egal ob Long oder Short.`;
  return `${was} bei Long ${mal(lang)} und bei Short ${mal(kurz)} von ${n} wertlos gewesen.`;
}

/** Je Quartal ein Balken bis zum Schlusskurs, dazu als Strich, wie weit es an dem Tag nach unten und oben ging. Antippen zeigt die Zahlen genau.
 *  wahl.tag: der angetippte Balken. Er bleibt es auch, wenn sich der Chart neu zeichnet. */
export function sprungChart(zeilen, { ab, hebel }, wahl = {}) {
  const linien = ab ? [ab * 1000] : [-1000 / hebel, 1000 / hebel], alle = [0, ...zeilen.flatMap((z) => z.slice(AUF)), ...linien.filter((x) => Math.abs(x) < 400)];
  const rand = (Math.max(...alle) - Math.min(...alle)) * 0.04 || 1, oben = Math.max(...alle) + rand, unten = Math.min(...alle) - rand, ort = (x) => (100 * (oben - x)) / (oben - unten);
  const genau = el("p", { class: "leise genau", role: "status" }), legende = "Balken: Schlusskurs am ersten Tag danach. Strich: tiefster und höchster Kurs an dem Tag. Tippe einen an.";
  const texte = zeilen.map((z) => {
    const p = (x) => prozent(x / 1000);
    return `${LANG.format(new Date(z[0]))}: Eröffnung ${p(z[AUF])}, tiefster Kurs ${p(z[TIEF])}, höchster ${p(z[HOCH])}, Schluss ${p(z[ZU])}.`;
  });
  const zeigen = () => {
    spalten.forEach((s, i) => s.setAttribute("aria-pressed", String(zeilen[i][0] === wahl.tag)));
    genau.textContent = texte[zeilen.findIndex((z) => z[0] === wahl.tag)] || legende;
  };
  const strecke = (e, a, b) => { e.style.top = `${Math.min(ort(a), ort(b))}%`; e.style.height = `${Math.abs(ort(a) - ort(b))}%`; return e; };
  const spalten = zeilen.map((z, i) => {
    const tag = new Date(z[0]);
    return el("button", { type: "button", "aria-label": texte[i], onclick: () => { wahl.tag = wahl.tag === z[0] ? "" : z[0]; zeigen(); } }, el("span", { class: "balken" }, strecke(el("u"), z[HOCH], z[TIEF]), strecke(el("i", { class: z[ZU] < 0 ? "runter" : "hoch" }), z[ZU], 0)),
    el("b", null, prozent(z[ZU] / 1000, 0).replace(/\s%$/, "")), el("small", null, KURZ.format(tag).replace(".", "")), el("small", null, !i || tag.getUTCMonth() < new Date(zeilen[i - 1][0]).getUTCMonth() ? String(tag.getUTCFullYear()) : "\u00a0"));
  });
  zeigen();
  const quer = (x, klasse) => { const e = el("div", { class: `quer ${klasse}` }); e.style.top = `${ort(x)}%`; return e; }, zuSehen = linien.filter((x) => x < oben && x > unten);
  return el("div", { class: "sprung" }, zuSehen.length > 0 && el("p", { class: "legende" }, el("i"), ab ? "Dein Knock-out" : `Knock-out bei ${hebel}x Hebel`),
    el("div", { class: "sprung-chart", role: "group", "aria-label": "Sprünge nach den letzten Quartalszahlen" }, el("div", { class: "quere", "aria-hidden": "true" }, quer(0, "null"), zuSehen.map((x) => quer(x, "ko"))), spalten), genau);
}

/** Der Satz dazu, wie weit es im Schnitt ging. */
export const imSchnitt = (zeilen) => (zeilen.length > 1 ? `Nach den letzten ${zeilen.length} Quartalszahlen ging es im Schnitt um ${zahl(schnitt(zeilen) * 100, 1)} % hoch oder runter.`
  : `Nach den letzten Quartalszahlen ging es um ${zahl(schnitt(zeilen) * 100, 1)} % ${zeilen[0][ZU] < 0 ? "runter" : "hoch"}.`);

/** Alles zusammen, für den Kalender und die Seite einer Aktie. */
export function sprungBlock(zeilen, schein, wahl) {
  const groesster = zeilen.reduce((a, z) => (Math.abs(z[ZU]) > Math.abs(a[ZU]) ? z : a));
  return [zeilen.length > 1 && el("p", null, `Am weitesten ging es im ${LANG.format(new Date(groesster[0]))}: ${prozent(groesster[ZU] / 1000)}.`), sprungChart(zeilen, schein, wahl), el("p", { class: "urteil" }, urteil(zeilen, schein)),
    el("p", { class: "leise" }, "Der Sprung kommt auf einen Schlag, da hilft auch schnelles Verkaufen nicht mehr. Beim nächsten Mal kann es ganz anders sein.")].filter(Boolean);
}
