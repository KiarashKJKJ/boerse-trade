// Bausteine für die Oberfläche: Elemente, Symbole und das Aufbereiten der Meldungstexte.
// Fremder Text (Schlagzeilen!) wird immer nur als Text eingesetzt, nie als HTML.
import { PFADE, STATT_EMOJI } from "./symbole.js";

/** „50 €“ und „1,4 %“ bleiben beisammen, auch am Ende einer Zeile. */
const beisammen = (x) => (typeof x === "string" ? x.replace(/(\d) (?=[€$%])/g, "$1\u00a0") : x);

export function el(name, attribute, ...kinder) {
  const e = document.createElement(name);
  for (const [k, v] of Object.entries(attribute || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "daten") Object.assign(e.dataset, v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kinder.flat().filter((x) => x !== null && x !== undefined && x !== false).map(beisammen));
  return e;
}

export const symbol = (name, klasse = "symbol") => svg("svg", { viewBox: "0 0 24 24", class: klasse, "aria-hidden": "true" }, svg("path", { d: PFADE[name] }));

const SVG = "http://www.w3.org/2000/svg";
/** Ein Element in einer Zeichnung: svg("circle", { cx: 5, cy: 5, r: 2 }) */
export function svg(name, attribute = {}, ...kinder) {
  const e = document.createElementNS(SVG, name);
  for (const [k, v] of Object.entries(attribute)) e.setAttribute(k, v);
  e.append(...kinder);
  return e;
}

/** Mit dem Finger oder der Maus waagerecht schieben, irgendwo auf der Fläche: tun(0 links … 1 rechts). Mit dem Finger erst, wenn klar ist, dass er
 *  nicht nur scrollen will. Rückgabe: { zieht }, solange er liegt. */
export function schiebbar(e, tun, darf = () => true) {
  const griff = { zieht: null }, zu = (ev) => { const r = e.getBoundingClientRect(); tun((ev.clientX - r.left) / r.width); };
  e.addEventListener("pointerdown", (ev) => {
    if (ev.button || !darf()) return;
    e.setPointerCapture?.(ev.pointerId);
    griff.zieht = { x: ev.clientX, los: ev.pointerType === "mouse" };
    if (griff.zieht.los) zu(ev);
  });
  e.addEventListener("pointermove", (ev) => {
    if (!griff.zieht) return;
    griff.zieht.los ||= Math.abs(ev.clientX - griff.zieht.x) > 4;
    if (griff.zieht.los) zu(ev);
  });
  e.addEventListener("pointerup", (ev) => { if (griff.zieht && !griff.zieht.los) zu(ev); griff.zieht = null; }); // nur angetippt
  e.addEventListener("pointercancel", () => { griff.zieht = null; });
  return griff;
}

const EMOJI = /^((?:\p{Regional_Indicator}{2}|\p{Extended_Pictographic}(?:\uFE0F|\u200D|\p{Emoji_Modifier}|\p{Extended_Pictographic})*))\s*/u;

/** „🔴 JETZT …“ -> ["🔴", "JETZT …"] */
export function mitEmoji(text) {
  const t = EMOJI.exec(text);
  return t ? [t[1], text.slice(t[0].length)] : ["", text];
}

/** Das Symbol zu einem Emoji, null = keines bekannt. */
export function zeichenBild(emoji) {
  const [name, ton = ""] = STATT_EMOJI.get(emoji.replace(/\uFE0F/g, "")) || [];
  return name ? symbol(name, `symbol ${ton}`) : null;
}

const EMOJIS = /(\p{Regional_Indicator}{2}|(?![©®™])\p{Extended_Pictographic}(?:\uFE0F|\u200D|\p{Emoji_Modifier}|\p{Extended_Pictographic})*)\s?/gu;

/** „JETZT LONG KAUFEN“ -> „Jetzt Long kaufen“: Auf dem Sperrbildschirm soll es auffallen, in der App soll es sich gut lesen. */
const ruhig = (text) => text.replace(/\bJETZT(?: (LONG|SHORT) (KAUFEN|VERKAUFEN)\b)?/g, (_, r, was) => (r ? `Jetzt ${r === "LONG" ? "Long" : "Short"} ${was.toLowerCase()}` : "Jetzt"));

/** Text ohne Emojis: Grün und Rot werden kleine Punkte, die übrigen fallen weg. */
export function schlicht(text) {
  return ruhig(text.replace(/„(?:🟢|🔴) JETZT/gu, "„JETZT")).split(EMOJIS).map((teil, i) => (!(i % 2) ? teil : teil === "🟢" || teil === "🔴" ? el("i", { class: `tupfen ${teil === "🟢" ? "hoch" : "runter"}` }) : "")).filter(Boolean);
}

/** Überschrift einer Meldung: „📰 Nvidia: Herabgestuft – eher schlecht 📉“ -> { emoji, titel: "Nvidia: Herabgestuft", urteil: "schlecht" } und
 *  „🔴 JETZT SHORT KAUFEN: Broadcom (AVGO)“ -> „Jetzt Short kaufen: Broadcom“. Die Uhrzeit steht schon darunter. */
export function ueberschrift(text) {
  const [emoji, rest] = mitEmoji(text), t = rest.replace(EMOJIS, "").trim(), [, titel, urteil = ""] = /^(.*?)(?:\s+–\s+eher (gut|schlecht))?$/s.exec(t);
  return { emoji, urteil, titel: ruhig(titel).replace(/^(Marktupdate|Stand jetzt) \d\d:\d\d/, "$1").replace(/^KNOCK-OUT\b/, "Knock-out").replace(/ \([A-Z]{1,5}(?:\.[A-Z]{1,2})?\)$/, "") };
}

/** Meldungstext in Absätze, Listen, nummerierte Schritte und Warnkästen umsetzen. */
export function textbild(text, { zeilen = Infinity } = {}) {
  const kasten = el("div", { class: "text" });
  let liste = null, luecke = false, anzahl = 0;
  for (const roh of text.split("\n")) {
    const zeile = roh.trim();
    if (!zeile) { liste = null; luecke = true; continue; }
    if (++anzahl > zeilen) break;
    const schritt = /^(\d+)\.\s+(.*)/.exec(zeile), punkt = /^•\s+(.*)/.exec(zeile);
    if (schritt || punkt) {
      const art = schritt ? "ol" : "ul";
      if (liste?.tagName.toLowerCase() !== art) { liste = el(art); kasten.append(liste); }
      liste.append(el("li", null, schlicht((schritt || punkt).at(-1))));
      continue;
    }
    liste = null;
    const beides = /(?:🟢|🔴).*(?:🟢|🔴)/u.test(zeile), [emoji, rest] = beides ? ["", zeile] : mitEmoji(zeile), bild = emoji && zeichenBild(emoji); // „🟢 Long über … · 🔴 Short unter …“
    let e;
    if (emoji.startsWith("⚠")) e = el("p", { class: "warnung" }, bild, el("span", null, schlicht(rest)));
    else if (bild) e = el("p", { class: "mit-symbol" }, bild, el("span", null, schlicht(rest)));
    else if (/^[^.!?]{3,40}:$/.test(rest)) e = el("h3", null, rest);
    else e = el("p", null, schlicht(rest));
    if (luecke && kasten.childElementCount) e.classList.add("abstand");
    luecke = false;
    kasten.append(e);
  }
  return kasten;
}

export const sicherer = (link) => (/^https?:\/\//i.test(link || "") ? link : "");
/** Eine englische Schlagzeile beim Übersetzer von Google öffnen. */
export const aufDeutsch = (text) => `https://translate.google.com/?sl=auto&tl=de&op=translate&text=${encodeURIComponent(text)}`;
