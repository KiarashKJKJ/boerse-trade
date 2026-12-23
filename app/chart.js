// Kerzen-Charts, kleine Kurslinien und die Skala Stop–Ziel, alles als SVG selbst gezeichnet.
import { unb64 } from "./krypto.js";

const SVG = "http://www.w3.org/2000/svg";
const ZEICHNER = new WeakMap(); // Zeichenfläche → „passe dich an deine Breite an“
const uhr = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit" });
const tagKurz = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", weekday: "short", day: "2-digit", month: "2-digit" });
const tagMonat = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", day: "numeric", month: "numeric" });
const monat = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", month: "short" });
const nyTeile = new Intl.DateTimeFormat("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit" });

export function zahl(x, stellen = 2) {
  return x.toLocaleString("de-DE", { minimumFractionDigits: stellen, maximumFractionDigits: stellen });
}

export function prozent(x, stellen = 1) {
  const p = x * 100, null_ = Math.abs(p) < 0.5 * 10 ** -stellen;
  return `${null_ ? "±" : p > 0 ? "+" : "−"}${zahl(Math.abs(p), stellen)} %`;
}

function s(name, attribute = {}, ...kinder) {
  const e = document.createElementNS(SVG, name);
  for (const [k, v] of Object.entries(attribute)) e.setAttribute(k, v);
  e.append(...kinder);
  return e;
}

/** Kompaktes Kerzen-Format aus signal_system/nachricht.py auspacken (10 Bytes je Kerze). */
export function entpacke(c) {
  const roh = unb64(c.k), sicht = new DataView(roh.buffer), spruenge = new Map((c.z || []).map(([i, t]) => [i, t]));
  const kerzen = [];
  let zeit = c.t;
  for (let i = 0; i * 10 < roh.length; i++) {
    if (i) zeit = spruenge.get(i) ?? zeit + c.m;
    const preis = (o) => c.u + (sicht.getUint16(i * 10 + o) / 65535) * (c.o - c.u);
    kerzen.push({ zeit: zeit * 60000, auf: preis(1), hoch: preis(3), tief: preis(5), zu: preis(7), vol: sicht.getUint8(i * 10 + 9) / 255 });
  }
  return kerzen;
}

function schritte(tief, hoch, anzahl) {
  const grob = (hoch - tief) / anzahl, basis = 10 ** Math.floor(Math.log10(grob));
  const schritt = [1, 2, 2.5, 5, 10].map((f) => f * basis).find((x) => x >= grob);
  const stellen = Math.max(0, Math.min(2, Math.ceil(-Math.log10(schritt) + (schritt / basis === 2.5 ? 1 : 0))));
  const werte = [];
  for (let w = Math.ceil(tief / schritt) * schritt; w <= hoch; w += schritt) werte.push(w);
  return { werte, stellen };
}

const vorboerse = (zeit) => {
  const [h, m] = nyTeile.format(zeit).split(":").map(Number);
  return h * 60 + m < 570 || h * 60 + m >= 960;
};

const laenge = (m) => (m >= 1440 ? "Tages-Kerzen" : m === 60 ? "Stunden-Kerzen" : `${m}-Minuten-Kerzen`);
const zeitpunkt = (zeit, m) => (m >= 1440 ? tagKurz.format(zeit) : `${tagKurz.format(zeit)} ${uhr.format(zeit)}`);

/** Beginnt mit dieser Kerze ein neuer Tag, bei Stundenkerzen eine neue Woche, bei Tageskerzen ein neuer Monat? Dann dessen Name. */
function abschnitt(vorher, zeit, m) {
  const wort = m >= 1440 ? monat.format(zeit) : m >= 60 ? tagMonat.format(zeit) : tagKurz.format(zeit), woche = (t) => Math.floor((t / 86400000 + 3) / 7);
  if (vorher === undefined) return wort;
  return (m >= 1440 ? monat.format(vorher) !== wort : m >= 60 ? woche(vorher) !== woche(zeit) : tagKurz.format(vorher) !== wort) ? wort : "";
}

/**
 * Kerzen-Chart in ein Element zeichnen.
 * c: kompaktes Format, optionen: { hoehe, fassbar (Fadenkreuz) }. Mit element.neuerKurs(preis, zeit) läuft er live weiter, element.marken(linien) tauscht die Linien aus.
 */
export function kerzenChart(c, { hoehe = 190, fassbar = false } = {}) {
  const kerzen = entpacke(c), n = kerzen.length, dollar = c.w === "$";
  const huelle = document.createElement("div");
  huelle.className = "chart";
  huelle.setAttribute("role", "img");
  let letzte = kerzen[n - 1], laeuft = false, finger = false, breite = 0;
  const beschriften = () => huelle.setAttribute("aria-label", `Kerzen-Chart ${c.n}, ${laenge(c.m)} von ${zeitpunkt(kerzen[0].zeit, c.m)} bis ${zeitpunkt(letzte.zeit, c.m)}, `
    + `letzter Kurs ${zahl(letzte.zu)} ${c.w}. ${(c.l || []).map(([, name, p]) => `${name} ${zahl(p)}`).join(", ")}`);
  beschriften();
  const zeile = document.createElement("div");
  if (fassbar) {
    zeile.className = "chart-zeile";
    huelle.append(zeile);
  }
  const zeigeWerte = (k) => {
    if (!fassbar) return;
    zeile.replaceChildren();
    const live = laeuft && k === letzte, tag = tagKurz.format(k.zeit), [wochentag, datum] = tag.split(", "), tage = c.m >= 1440;
    for (const [name, wert] of [[live ? "Live" : tage ? wochentag : tag, tage ? datum : uhr.format(k.zeit)], ["Eröffnung", zahl(k.auf)], ["Hoch", zahl(k.hoch)], ["Tief", zahl(k.tief)], ["Schluss", zahl(k.zu)]]) {
      const t = document.createElement("div"), kopf = document.createElement("small"), b = document.createElement("b");
      if (name === "Live") kopf.className = "live";
      kopf.textContent = name;
      b.textContent = wert;
      t.append(kopf, b);
      zeile.append(t);
    }
  };
  zeigeWerte(letzte);
  const flaeche = document.createElement("div");
  flaeche.className = "chart-flaeche";
  flaeche.style.height = hoehe + "px";
  huelle.append(flaeche);

  let masse = null;
  function zeichnen(breite) {
    const beschriftung = (name, p) => (name ? name + " " : "") + zahl(p); // Schild rechts: „Stop 351,43“
    const laengste = Math.max(0, ...(c.l || []).map(([, name, p]) => beschriftung(name, p).length));
    const axe = Math.min(breite * 0.34, Math.max(58, 13 + 5.9 * laengste)), links = 2, rechts = breite - axe;
    const oben = 16, unten = hoehe - 22, volHoehe = Math.round(hoehe * 0.13), unten2 = unten - volHoehe - 6;
    let tief = Math.min(...kerzen.map((k) => k.tief)), hoch = Math.max(...kerzen.map((k) => k.hoch));
    const spanne = Math.max(hoch - tief, letzte.zu * 0.002);
    const linien = (c.l || []).filter(([, , p]) => p >= tief - spanne * 1.2 && p <= hoch + spanne * 1.2);
    for (const [, , p] of linien) { tief = Math.min(tief, p); hoch = Math.max(hoch, p); }
    const rand = (hoch - tief) * 0.06;
    tief -= rand; hoch += rand;
    const y = (p) => unten2 - ((p - tief) / (hoch - tief)) * (unten2 - oben);
    const slot = (rechts - links) / Math.max(n, 30), x = (i) => rechts - (n - i - 0.5) * slot;
    const bild = s("svg", { width: breite, height: hoehe, viewBox: `0 0 ${breite} ${hoehe}`, "aria-hidden": "true" });
    const strich = (x1, y1, x2, y2, klasse) => s("line", { x1, y1, x2, y2, class: klasse });
    const wort = (inhalt, xx, yy, klasse, anker = "start") => {
      const t = s("text", { x: xx, y: yy, class: klasse, "text-anchor": anker });
      t.textContent = inhalt;
      return t;
    };

    // Schilder rechts: Marken und letzter Kurs, ohne sich zu überdecken
    const schilder = linien.map(([art, name, p]) => ({ art, name, p, y: y(p) }));
    const doppelt = schilder.find((q) => Math.abs(q.p - letzte.zu) < 0.005 && q.art === "kauf");
    if (!doppelt) schilder.push({ art: "kurs", name: "", p: letzte.zu, y: y(letzte.zu) });
    schilder.sort((a, b) => a.y - b.y);
    for (let runde = 0; runde < 6; runde++) {
      for (let i = 1; i < schilder.length; i++) {
        const eng = 17 - (schilder[i].y - schilder[i - 1].y);
        if (eng > 0) { schilder[i - 1].y -= eng / 2; schilder[i].y += eng / 2; }
      }
      for (const q of schilder) q.y = Math.min(Math.max(q.y, oben), unten - 4);
    }

    // Gitter und Preisachse
    const { werte, stellen } = schritte(tief, hoch, Math.max(3, Math.round((unten2 - oben) / 44)));
    for (const w of werte) {
      bild.append(strich(links, y(w), rechts, y(w), "gitter"));
      if (schilder.every((q) => Math.abs(q.y - y(w)) > 14)) bild.append(wort(zahl(w, stellen), rechts + 6, y(w) + 4, "achse"));
    }

    // Gewinn- und Verlustzone eines Signals
    const nach = Object.fromEntries(linien.map(([art, , p]) => [art, p]));
    if (nach.kauf !== undefined) {
      const kauf = (c.p || []).find((p) => p[2] !== undefined && String(p[1]).startsWith("Kauf"));
      const ab = kauf ? Math.max(links, x(Math.max(0, kerzen.filter((k) => k.zeit <= kauf[0] * 60000).length - 1))) : x(n - 1) - slot * 3;
      for (const art of ["ziel", "stop"]) {
        if (nach[art] === undefined) continue;
        const [a, b] = [y(nach.kauf), y(nach[art])].sort((p, q) => p - q);
        bild.append(s("rect", { x: ab, y: a, width: rechts - ab, height: b - a, class: `zone-${art}` }));
      }
    }

    // Senkrechte Linien: neuer Tag und US-Start, bei längeren Kerzen neuer Tag, neue Woche oder neuer Monat (dann steht der Name unten)
    const belegt = [], lang = c.m >= 15;
    const frei = (a, b) => belegt.every(([l, r]) => a > r + 8 || b < l - 8);
    for (let i = n - 1; lang && i >= 0; i--) { // von rechts: Der angeschnittene erste Abschnitt links bekommt nur einen Namen, wenn Platz ist
      const was = abschnitt(kerzen[i - 1]?.zeit, kerzen[i].zeit, c.m), xx = x(i) - slot / 2, breit = was.length * 5.6;
      if (!was) continue;
      if (i) bild.append(strich(xx, oben - 2, xx, unten + 4, "trenner"));
      if (xx + breit <= rechts + 4 && frei(xx + 3, xx + 3 + breit)) { bild.append(wort(was, xx + 3, hoehe - 6, "achse")); belegt.push([xx + 3, xx + 3 + breit]); }
    }
    for (let i = 1; !lang && i < n; i++) {
      let was = "";
      if (dollar && vorboerse(kerzen[i - 1].zeit) && !vorboerse(kerzen[i].zeit)) was = `US-Start ${uhr.format(kerzen[i].zeit)}`;
      else if (tagKurz.format(kerzen[i].zeit) !== tagKurz.format(kerzen[i - 1].zeit)) was = tagKurz.format(kerzen[i].zeit);
      if (!was) continue;
      const xx = x(i) - slot / 2, halb = was.length * 2.9;
      bild.append(strich(xx, oben - 2, xx, unten, "trenner"));
      const xt = Math.min(Math.max(links + halb, xx), rechts - halb);
      if (frei(xt - halb, xt + halb)) { bild.append(wort(was, xt, oben - 6, "klein", "middle")); belegt.push([xt - halb, xt + halb]); }
    }

    // Waagerechte Marken (Kauf, Stop, Ziel, Knock-out, Auslöser) unter den Kerzen
    for (const [art, , p] of linien) bild.append(strich(links, y(p), rechts, y(p), `marke m-${art}`));

    // Kerzen: vier Pfade statt vieler Einzelteile
    const pfad = { hoch: ["", "", ""], runter: ["", "", ""] }, halb = Math.max(0.8, Math.min(5, slot * 0.36));
    kerzen.forEach((k, i) => {
      const q = pfad[k.zu >= k.auf ? "hoch" : "runter"], xx = x(i);
      const a = Math.min(y(k.auf), y(k.zu)), h = Math.max(1, Math.abs(y(k.auf) - y(k.zu)));
      q[0] += `M${xx.toFixed(1)} ${y(k.hoch).toFixed(1)}V${y(k.tief).toFixed(1)}`;
      q[1] += `M${(xx - halb).toFixed(1)} ${a.toFixed(1)}h${(2 * halb).toFixed(1)}v${h.toFixed(1)}h${(-2 * halb).toFixed(1)}z`;
      const v = k.vol * volHoehe;
      if (v >= 0.5) q[2] += `M${(xx - halb).toFixed(1)} ${unten}h${(2 * halb).toFixed(1)}v${(-v).toFixed(1)}h${(-2 * halb).toFixed(1)}z`;
    });
    for (const [farbe, [dochte, koerper, volumen]] of Object.entries(pfad)) {
      bild.append(s("path", { d: volumen, class: `vol-${farbe}` }), s("path", { d: dochte, class: `docht-${farbe}` }), s("path", { d: koerper, class: `kerze-${farbe}` }));
    }

    // Ereignisse (Kauf, Nachricht): Pfeil an der Kerze oder senkrechte Linie
    for (const [minute, name, preis] of c.p || []) {
      const i = kerzen.filter((k) => k.zeit <= minute * 60000).length - 1;
      if (i < 0) continue;
      const xx = x(i);
      if (preis === undefined) bild.append(strich(xx, oben, xx, unten2, "ereignis"));
      else bild.append(s("circle", { cx: xx, cy: y(preis), r: 4.5, class: "punkt" }));
      if (linien.some(([, wort]) => wort === name)) continue; // steht schon rechts am Schild
      const breit = name.length * 3.1, xt = Math.min(Math.max(links + breit, xx), rechts - breit);
      const yt = preis === undefined ? oben + 9 : y(preis) + (y(preis) > (oben + unten2) / 2 ? -10 : 18);
      if (preis === undefined || frei(xt - breit, xt + breit)) bild.append(wort(name, xt, yt, "name", "middle"));
    }

    // Schilder zeichnen (zuletzt, damit sie obenauf liegen)
    for (const q of schilder) {
      bild.append(s("rect", { x: rechts + 2, y: q.y - 8, width: axe - 3, height: 16, rx: 8, class: `schild s-${q.art}` }), wort(beschriftung(q.name, q.p), rechts + 2 + (axe - 3) / 2, q.y + 3.8, `schild-text t-${q.art}`, "middle"));
    }

    // Zeitachse
    const stunden = [];
    if (!lang) kerzen.forEach((k, i) => { if ((uhr.format(k.zeit).endsWith(":00") || (c.m === 1 && uhr.format(k.zeit).endsWith(":30"))) && (!i || k.zeit - kerzen[i - 1].zeit === c.m * 60000)) stunden.push(i); });
    let ende = -99;
    for (const i of stunden) {
      if (x(i) - 16 < Math.max(links, ende + 14) || x(i) + 16 > rechts + 6) continue;
      bild.append(wort(uhr.format(kerzen[i].zeit), x(i), hoehe - 6, "achse", "middle"));
      ende = x(i) + 16;
    }

    const kreuz = s("g", { class: "kreuz", visibility: "hidden" }, strich(0, oben, 0, unten, ""), strich(links, 0, rechts, 0, ""));
    bild.append(kreuz);
    flaeche.replaceChildren(bild);
    masse = { x, y, slot, rechts, kreuz };
  }

  if (fassbar) {
    const zeigen = (e) => {
      if (!masse) return;
      finger = true; // solange bleibt der Chart stehen
      const r = flaeche.getBoundingClientRect();
      const i = Math.min(n - 1, Math.max(0, Math.round(n - 0.5 - (masse.rechts - (e.clientX - r.left)) / masse.slot)));
      const [senkrecht, waagrecht] = masse.kreuz.children;
      senkrecht.setAttribute("x1", masse.x(i)); senkrecht.setAttribute("x2", masse.x(i));
      waagrecht.setAttribute("y1", masse.y(kerzen[i].zu)); waagrecht.setAttribute("y2", masse.y(kerzen[i].zu));
      masse.kreuz.setAttribute("visibility", "visible");
      zeigeWerte(kerzen[i]);
    };
    const weg = () => {
      if (!finger) return;
      finger = false;
      zeigeWerte(letzte);
      zeichnen(breite);
    };
    flaeche.classList.add("fassbar");
    flaeche.addEventListener("pointerdown", (e) => { flaeche.setPointerCapture?.(e.pointerId); zeigen(e); });
    flaeche.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse" || e.buttons) zeigen(e); });
    for (const art of ["pointerup", "pointercancel", "pointerleave"]) flaeche.addEventListener(art, weg);
  }

  /** Die letzte Kerze wächst mit dem Live-Kurs mit, nach c.m Minuten beginnt die nächste.
   *  Fehlen dazwischen schon mehrere Kerzen, bleibt der Chart, wie er ist: Eine Lücke soll nicht wie ein Kursverlauf aussehen. */
  huelle.neuerKurs = (kurs, zeit) => {
    const takt = c.m * 60000, nr = Math.floor((zeit - letzte.zeit) / takt);
    if (nr < 0) return;
    if (nr > (c.m >= 1440 ? 5 : 3)) { // über ein langes Wochenende fehlt bei Tageskerzen nichts
      if (laeuft) { laeuft = false; if (!finger) zeigeWerte(letzte); }
      return;
    }
    if (nr) {
      kerzen.push((letzte = { zeit: letzte.zeit + nr * takt, auf: kurs, hoch: kurs, tief: kurs, zu: kurs, vol: 0 }));
      kerzen.shift();
    }
    Object.assign(letzte, { hoch: Math.max(letzte.hoch, kurs), tief: Math.min(letzte.tief, kurs), zu: kurs });
    laeuft = true;
    if (!flaeche.offsetParent) breite = 0; // gerade nicht zu sehen: Beim Zeigen wird neu gezeichnet
    if (finger || !breite) return;
    zeigeWerte(letzte);
    zeichnen(breite);
  };

  /** Andere waagerechte Linien, z. B. Einstieg, Ziel und Stop, sobald du einen Kauf einträgst. */
  huelle.marken = (neu) => {
    if (JSON.stringify(neu) === JSON.stringify(c.l)) return;
    c.l = neu;
    beschriften();
    if (breite && !finger) zeichnen(breite);
  };

  const anpassen = () => {
    const neu = Math.floor(flaeche.getBoundingClientRect().width);
    if (neu > 80 && neu !== breite) zeichnen((breite = neu));
  };
  ZEICHNER.set(flaeche, anpassen);
  new ResizeObserver(() => requestAnimationFrame(anpassen)).observe(flaeche); // Handy gedreht, Schrift vergrößert
  return huelle;
}

/** Alle Charts in einem Element sofort zeichnen – nicht erst, wenn der Browser das nächste Bild malt. */
export function chartsZeichnen(element) {
  for (const f of element.querySelectorAll(".chart-flaeche")) ZEICHNER.get(f)?.();
}

/** Tabelle zum Chart (zum Nachlesen und für Vorlese-Programme). */
export function kerzenTabelle(c) {
  const t = document.createElement("table");
  t.className = "werte";
  const zeile = (zellen, art) => {
    const r = t.insertRow();
    for (const z of zellen) {
      const e = document.createElement(art);
      e.textContent = z;
      r.append(e);
    }
  };
  zeile(["Zeit", "Eröffnung", "Hoch", "Tief", "Schluss"], "th");
  for (const k of entpacke(c).reverse()) zeile([uhr.format(k.zeit), zahl(k.auf), zahl(k.hoch), zahl(k.tief), zahl(k.zu)], "td");
  return t;
}

/** Kleine Kurslinie für die Aktien-Liste. */
export function kurslinie(werte, aufwaerts, breite = 72, hoehe = 30) {
  const bild = s("svg", { width: breite, height: hoehe, viewBox: `0 0 ${breite} ${hoehe}`, class: `linie ${aufwaerts ? "hoch" : "runter"}`, "aria-hidden": "true" });
  if (werte.length < 2) return bild;
  const tief = Math.min(...werte), spanne = Math.max(...werte) - tief || 1;
  const punkte = werte.map((w, i) => `${((i / (werte.length - 1)) * (breite - 6) + 2).toFixed(1)} ${(hoehe - 4 - ((w - tief) / spanne) * (hoehe - 8)).toFixed(1)}`);
  const [px, py] = punkte.at(-1).split(" ");
  bild.append(s("path", { d: `M${punkte.join("L")}` }), s("circle", { cx: px, cy: py, r: 2.4 }));
  return bild;
}

/** Wo steht der Kurs zwischen Stop (links) und Ziel (rechts)? Ergebnis 0…1. */
export function anteil(kurs, stop, ziel) {
  return Math.min(1, Math.max(0, (kurs - stop) / (ziel - stop)));
}
