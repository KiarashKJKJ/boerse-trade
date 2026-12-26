// Trump-Alarm: Was nach seinen früheren Beiträgen zum selben Thema passiert ist. Der Satz kommt fertig vom System (signal_system/trumpeffekt.py),
// hier bekommt er ein Bild: je Beitrag ein Punkt, die farbigen sind eingetroffen, und ein Strich zeigt, wie viele es normal wären.
import { el } from "./ansicht.js";

const SATZ = /^📊 (Nach seinen letzten (\d+) Beiträgen .+? (\d+)-mal (gefallen|gestiegen)\. Normal wären (\d+)\b.*)\n?/mu;

/** Text einer Meldung -> [der Text ohne diesen Satz, die Karte dazu oder null] */
export function frueher(text) {
  const t = SATZ.exec(text);
  if (!t) return [text, null];
  const [satz, wort] = [t[1], t[4]], [n, mal, normal] = [t[2], t[3], t[5]].map(Number), ton = wort === "gefallen" ? "runter" : "hoch";
  const strich = el("u", null, el("small", null, "normal")), reihe = el("div", { class: "faelle", "aria-hidden": "true" }, Array.from({ length: n }, (_, i) => el("i", { class: i < mal && ton })), strich);
  reihe.style.width = `${Math.min(100, 5 * n)}%`; // ein Punkt ist immer gleich groß
  strich.style.left = `calc(${normal / n} * (100% + var(--luecke)) - var(--luecke) / 2)`; // genau zwischen zwei Punkten
  return [text.replace(t[0], "").trimEnd(), el("div", { class: "karte" }, el("h2", null, "Nach früheren Beiträgen"), reihe, el("p", null, satz),
    el("p", { class: "leise" }, "Gezählt aus den letzten zwei Jahren, mehrere Beiträge am selben Tag nur einmal. Das ist eine Statistik und keine Vorhersage."))];
}
