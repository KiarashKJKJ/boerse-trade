// Bausteine für die Oberfläche: Elemente, Symbole und das Aufbereiten der Meldungstexte.
// Fremder Text (Schlagzeilen!) wird immer nur als Text eingesetzt, nie als HTML.

export function el(name, attribute, ...kinder) {
  const e = document.createElement(name);
  for (const [k, v] of Object.entries(attribute || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "daten") Object.assign(e.dataset, v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kinder.flat().filter((x) => x !== null && x !== undefined && x !== false));
  return e;
}

const PFADE = {
  start: "M5 9v9M5 6v3M5 18v1.5M12 5v8M12 3v2M12 13v5M19 10v6M19 7.5V10M19 16v4.5",
  aktien: "M3 17l5.5-6 4 3.5L21 6M15.5 6H21v5.5",
  trades: "M4 8.5h16v10.5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1zM8.5 8.5V6a1.5 1.5 0 0 1 1.5-1.5h4A1.5 1.5 0 0 1 15.5 6v2.5M4 13h16",
  mehr: "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.8a2.2 2.2 0 1 1 0 4.4 2.2 2.2 0 0 1 0-4.4zM9 14.8a2.2 2.2 0 1 1 0 4.4 2.2 2.2 0 0 1 0-4.4z",
  punkte: "M12 4.4a.6.6 0 1 1 0 1.2.6.6 0 0 1 0-1.2zM12 11.4a.6.6 0 1 1 0 1.2.6.6 0 0 1 0-1.2zM12 18.4a.6.6 0 1 1 0 1.2.6.6 0 0 1 0-1.2z",
  zurueck: "M14.5 5l-7 7 7 7",
  weiter: "M9.5 5l7 7-7 7",
  teilen: "M12 15V3.5M8 7l4-3.8L16 7M7.5 10.5H6a1 1 0 0 0-1 1V20a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-8.5a1 1 0 0 0-1-1h-1.5",
  dazu: "M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM12 8.5v7M8.5 12h7",
  haken: "M5 12.5l4.5 4.5L19 7.5",
  glocke: "M6 17h12l-1.4-2.2V10.5a4.6 4.6 0 0 0-9.2 0v4.3zM10 19.5a2.2 2.2 0 0 0 4 0",
  link: "M14 5h5v5M19 5l-8 8M17 14v4.5a.5.5 0 0 1-.5.5h-11a.5.5 0 0 1-.5-.5v-11a.5.5 0 0 1 .5-.5H10",
  sprache: "M4 6h9M8.5 4v2M11 6c-.8 4-3.5 6.5-6.5 8M6.5 9c1 2.2 3 4 5.5 5M13 20l3.8-9 3.8 9M14.3 17h5",
  chart: "M4 19.5h16M7 15v-4M7 9V7.5M12 13V7M12 5V3.5M17 15.5v-5M17 8.5V7",
  lupe: "M10.5 4.5a6 6 0 1 1 0 12 6 6 0 0 1 0-12zM15 15l5 5",
  zeitung: "M5 5h11v13.5a1.5 1.5 0 0 0 1.5 1.5H6.5A1.5 1.5 0 0 1 5 18.5zM16 9h3v9.5a1.5 1.5 0 0 1-3 0M8 9h5M8 12.5h5M8 16h3",
  bilanz: "M5 20V11M12 20V4M19 20v-6",
  schild: "M12 3.5l7 2.6v5.4c0 4.3-2.9 7.5-7 9-4.1-1.5-7-4.7-7-9V6.1z",
  zu: "M6 6l12 12M18 6L6 18",
};

export function symbol(name, klasse = "symbol") {
  const ns = "http://www.w3.org/2000/svg", bild = document.createElementNS(ns, "svg"), pfad = document.createElementNS(ns, "path");
  bild.setAttribute("viewBox", "0 0 24 24");
  bild.setAttribute("class", klasse);
  bild.setAttribute("aria-hidden", "true");
  pfad.setAttribute("d", PFADE[name]);
  bild.append(pfad);
  return bild;
}

const EMOJI = /^((?:\p{Regional_Indicator}{2}|\p{Extended_Pictographic}(?:\uFE0F|\u200D|\p{Emoji_Modifier}|\p{Extended_Pictographic})*))\s*/u;

/** „🔴 JETZT …“ -> ["🔴", "JETZT …"] */
export function mitEmoji(text) {
  const t = EMOJI.exec(text);
  return t ? [t[1], text.slice(t[0].length)] : ["", text];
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
      const [zeichen, rest] = mitEmoji((schritt || punkt).at(-1));
      liste.append(el("li", null, zeichen ? zeichen + " " + rest : rest));
      continue;
    }
    liste = null;
    const [zeichen, rest] = mitEmoji(zeile);
    let e;
    if (zeichen.startsWith("⚠")) e = el("p", { class: "warnung" }, el("span", { class: "emoji" }, zeichen), el("span", null, rest));
    else if (zeichen) e = el("p", { class: "mit-emoji" }, el("span", { class: "emoji" }, zeichen), el("span", null, rest));
    else if (/^[^.!?]{3,40}:$/.test(zeile)) e = el("h3", null, zeile);
    else e = el("p", null, zeile);
    if (luecke && kasten.childElementCount) e.classList.add("abstand");
    luecke = false;
    kasten.append(e);
  }
  return kasten;
}

export const sicherer = (link) => (/^https?:\/\//i.test(link || "") ? link : "");
