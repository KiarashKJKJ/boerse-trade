// Der Kurs als Lichtquelle: eine helle Linie, von der farbiges Licht nach unten fällt. Groß auf der Startseite, klein in Kacheln und Meldungen.
// Im Plus leuchtet es grünlich, im Minus rötlich. Alles selbst gemalt, ohne ctx.filter (das kann Safari nicht).
const PLUS = { streifen: [[0, [46, 70, 190]], [0.3, [22, 126, 190]], [0.58, [34, 196, 178]], [0.84, [104, 240, 202]], [1, [178, 255, 228]]], schein: "143,240,207", hof: "214,255,242", linie: ["132,160,255", "150,240,220"] };
const MINUS = { streifen: [[0, [46, 70, 190]], [0.3, [104, 58, 186]], [0.58, [206, 58, 130]], [0.84, [255, 104, 104]], [1, [255, 196, 176]]], schein: "255,143,134", hof: "255,226,216", linie: ["132,160,255", "255,178,190"] };
const ENDE = 32; // so weit läuft das Licht rechts neben dem letzten Kurs aus

// Fester „Zufall“: Dieselbe Stelle leuchtet immer gleich stark, sonst würde es bei jedem neuen Kurs flackern
const wuerfel = (i, saat) => { const x = Math.sin(i * 127.1 + saat * 311.7) * 43758.5453; return x - Math.floor(x); };
const rauschen = (x, saat) => { const i = Math.floor(x), f = x - i, u = f * f * (3 - 2 * f); return wuerfel(i, saat) * (1 - u) + wuerfel(i + 1, saat) * u; };

/** Arbeitsflächen, je Zweck immer dieselbe: Safari gibt den Speicher weggeworfener Flächen erst spät wieder frei. */
const FLAECHEN = {};
function flaeche(zweck, breite, hoehe) {
  const c = (FLAECHEN[zweck] ??= document.createElement("canvas"));
  c.width = Math.max(1, Math.round(breite)); // leert sie zugleich
  c.height = Math.max(1, Math.round(hoehe));
  return c;
}

/** Wie ein Lichtstreifen nach unten schwächer wird. Rechts neben dem letzten Kurs fängt er sanft an, dort ist keine Linie mehr. */
function verlauf(sanft) {
  const zweck = sanft ? "sanft" : "voll";
  if (FLAECHEN[zweck]) return FLAECHEN[zweck];
  const c = flaeche(zweck, 1, 256), g = c.getContext("2d"), v = g.createLinearGradient(0, 0, 0, 256);
  for (const [ort, kraft] of [[0, sanft ? 0.35 : 0.95], [0.12, 0.55], [0.45, 0.2], [1, 0]]) v.addColorStop(ort, `rgba(255,255,255,${kraft})`);
  g.fillStyle = v;
  g.fillRect(0, 0, 1, 256);
  return c;
}

/**
 * Malt die Kurslinie und ihr Licht. punkte: [[x, y], …] in Bildpunkten der Leinwand, von links nach rechts.
 * laenge: wie weit das Licht fällt · staerke: wie hell · dick: Dicke der Linie · punkt: heller Punkt am letzten Kurs
 */
export function malen(leinwand, { breite, hoehe, punkte, gut, laenge, staerke, dick, punkt = false }) {
  const d = Math.min(3, devicePixelRatio || 1), farben = gut ? PLUS : MINUS, ende = punkte.at(-1)[0], anfang = punkte[0][0];
  leinwand.width = Math.round(breite * d);
  leinwand.height = Math.round(hoehe * d);
  // 1. Die Streifen, zwei je Bildpunkt: erst nur die Helligkeit, dann die Farbe darüber
  const fein = 2, streifen = flaeche("streifen", breite * fein, hoehe), g = streifen.getContext("2d");
  let nr = 0;
  g.globalCompositeOperation = "lighter";
  for (let i = Math.floor(anfang * fein); i < Math.min(breite, ende + (punkt ? ENDE : 0)) * fein; i++) {
    const x = i / fein, t = Math.min(1, Math.max(0, (x - anfang) / (ende - anfang || 1)));
    while (nr < punkte.length - 2 && x > punkte[nr + 1][0]) nr++;
    const [[x0, y0], [x1, y1]] = [punkte[nr], punkte[nr + 1] || punkte[nr]], y = x >= ende ? punkte.at(-1)[1] : y0 + ((y1 - y0) * (x - x0)) / (x1 - x0 || 1);
    const kraft = 0.3 + 0.42 * rauschen(x / 19, 1) + 0.34 * rauschen(x / 6.5, 2) * rauschen(x / 31, 3) + 0.22 * rauschen(x / 2.1, 4);
    const daneben = x > ende ? (1 - (x - ende) / ENDE) ** 2 * 0.8 : 1;
    g.globalAlpha = Math.min(1, staerke * daneben * kraft * (0.42 + 0.58 * t));
    g.drawImage(verlauf(x > ende), 0, 0, 1, 256, i, y, 1, laenge * (0.55 + 0.75 * rauschen(x / 27, 5)));
  }
  g.globalAlpha = 1;
  g.globalCompositeOperation = "source-in";
  const bunt = g.createLinearGradient(anfang * fein, 0, ende * fein, 0);
  for (const [ort, [rot, gruen, blau]] of farben.streifen) bunt.addColorStop(ort, `rgb(${rot},${gruen},${blau})`);
  g.fillStyle = bunt;
  g.fillRect(0, 0, streifen.width, streifen.height);
  if (punkt) { // Das große läuft unten aus, nirgends eine Kante
    const unten = g.createLinearGradient(0, hoehe * 0.72, 0, hoehe);
    unten.addColorStop(0, "#000");
    unten.addColorStop(1, "transparent");
    g.globalCompositeOperation = "destination-in";
    g.fillStyle = unten;
    g.fillRect(0, 0, streifen.width, streifen.height);
  }
  // 2. Weiches Leuchten: dasselbe Bild erst winzig, dann wieder groß
  const klein = flaeche("klein", breite / 8, hoehe / 8), k = klein.getContext("2d"), mittel = flaeche("mittel", breite / 2, hoehe / 2), m = mittel.getContext("2d");
  for (const f of [k, m]) f.imageSmoothingQuality = "high";
  m.drawImage(streifen, 0, 0, mittel.width, mittel.height);
  k.drawImage(mittel, 0, 0, klein.width, klein.height);
  const z = leinwand.getContext("2d");
  z.globalCompositeOperation = "lighter";
  z.imageSmoothingQuality = "high";
  z.globalAlpha = 0.55;
  z.drawImage(klein, 0, 0, leinwand.width, leinwand.height);
  z.globalAlpha = 0.9;
  z.drawImage(streifen, 0, 0, leinwand.width, leinwand.height);
  // 3. Die Linie selbst, zweimal: einmal mit Schein, einmal scharf
  z.globalAlpha = 1;
  z.scale(d, d);
  const farbe = z.createLinearGradient(anfang, 0, ende, 0);
  farbe.addColorStop(0, `rgba(${farben.linie[0]},.45)`);
  farbe.addColorStop(0.5, `rgba(${farben.linie[1]},.9)`);
  farbe.addColorStop(1, "#fff");
  Object.assign(z, { lineJoin: "round", lineCap: "round", strokeStyle: farbe, lineWidth: dick, shadowColor: `rgba(${farben.schein},.9)`, shadowBlur: 14 * d });
  z.beginPath();
  punkte.forEach(([x, y], i) => z[i ? "lineTo" : "moveTo"](x, y));
  z.stroke();
  z.shadowBlur = 0;
  z.stroke();
  if (!punkt) return;
  const [px, py] = punkte.at(-1), hof = z.createRadialGradient(px, py, 0, px, py, 58);
  for (const [ort, ton] of [[0, "rgba(255,255,255,.85)"], [0.12, `rgba(${farben.hof},.5)`], [0.4, `rgba(${farben.schein},.16)`], [1, `rgba(${farben.schein},0)`]]) hof.addColorStop(ort, ton);
  z.fillStyle = hof;
  z.fillRect(px - 60, py - 60, 120, 120);
  z.fillStyle = "#fff";
  z.beginPath();
  z.arc(px, py, 5, 0, 7);
  z.fill();
}

/** Kurse [[Zeit, Kurs], …] auf Bildpunkte umrechnen. Bewegt sich fast nichts, bleibt die Linie flach: Sonst sähe Zittern wie ein Kurssprung aus. */
export function umrechnen(reihe, { links = 0, rechts, oben, nutz, mindestens = 0.0035 }) {
  const kurse = reihe.map(([, k]) => k), tief = Math.min(...kurse), hoch = Math.max(...kurse), von = reihe[0][0], bis = reihe.at(-1)[0];
  const spanne = Math.max(hoch - tief, hoch * mindestens), unten = (hoch + tief - spanne) / 2;
  return reihe.map(([t, k]) => [links + ((t - von) / (bis - von || 1)) * (rechts - links), oben + (1 - (k - unten) / spanne) * nutz]);
}

/** Kleines Licht für Kacheln und Meldungen. Je Schlüssel bleibt es dasselbe Element, solange sich die Kurse nicht ändern: Beim Auffrischen
 *  der Seite ist dann nichts neu zu malen, und nichts blitzt. Gemalt wird erst, was zu sehen ist (lichterMalen). */
const KLEINE = new Map();
const waechter = "IntersectionObserver" in globalThis ? new IntersectionObserver((alle) => alle.forEach((e) => e.isIntersecting && jetztMalen(e.target)), { rootMargin: "400px" }) : null;

export function kleinesLicht(schluessel, kurse, gut) {
  if (kurse.length < 3) return null;
  const inhalt = `${gut} ${kurse.join()}`, alt = KLEINE.get(schluessel);
  KLEINE.delete(schluessel); // das zuletzt gezeigte steht am Ende
  const e = alt || document.createElement("canvas");
  if (e.inhalt !== inhalt) Object.assign(e, { className: "kleines-licht", inhalt, daten: { reihe: kurse.map((k, i) => [i, k]), gut }, gemalt: "" });
  e.setAttribute("aria-hidden", "true");
  KLEINE.set(schluessel, e);
  for (const [name, x] of KLEINE) {
    if (KLEINE.size <= 80) break;
    if (!x.isConnected) { x.width = x.height = 0; KLEINE.delete(name); }
  }
  return e;
}

function jetztMalen(e) {
  const { width: breite, height: hoehe } = e.getBoundingClientRect(), mass = `${breite} ${hoehe}`;
  if (e.gemalt === mass || breite < 40 || !hoehe) return;
  e.gemalt = mass;
  waechter?.unobserve(e);
  const nutz = Math.min(26, hoehe * 0.42), oben = Math.max(3, hoehe - nutz - 18);
  malen(e, { breite, hoehe, gut: e.daten.gut, laenge: hoehe * 0.56, staerke: 0.5, dick: 1.6, punkte: umrechnen(e.daten.reihe, { rechts: breite, oben, nutz, mindestens: 0.004 }) });
}

/** Nach dem Einsetzen: Was zu sehen ist, sofort malen, den Rest erst beim Hinscrollen. */
export function lichterMalen(element) {
  for (const e of element.querySelectorAll(".kleines-licht")) {
    const { top, bottom } = e.getBoundingClientRect();
    if (!waechter || (bottom > -100 && top < innerHeight + 100)) jetztMalen(e);
    else if (!e.gemalt) waechter.observe(e);
  }
}

/** Das große Licht auf der Startseite. Es ist immer dasselbe Element und malt sich höchstens einmal je Sekunde neu. */
export class Licht {
  constructor() {
    const e = (name, klasse) => Object.assign(document.createElement(name), { className: klasse });
    this.element = e("div", "licht");
    this.leinwand = e("canvas", "");
    this.ring = e("i", "ring");
    this.kauf = e("span", "am-kauf");
    this.kurs = e("span", "am-kurs");
    this.leinwand.setAttribute("aria-hidden", "true");
    this.element.append(this.leinwand, this.ring, this.kauf, this.kurs);
    new ResizeObserver(() => this.malen(true)).observe(this.element);
    if (waechter) new IntersectionObserver((alle) => alle.at(-1).isIntersecting && this.offen && this.malen(true)).observe(this.element);
  }

  /** reihe: [[Zeit in ms, Kurs], …], gut: Farbe, wort: steht am letzten Kurs, kauf: { zeit, kurs, wort } oder null */
  zeigen(daten) {
    this.daten = daten;
    this.element.hidden = !daten;
    if (daten) this.malen();
  }

  malen(sofort = false) {
    const { width: breite, height: hoehe, top, bottom } = this.leinwand.getBoundingClientRect(), { daten } = this;
    if (!daten || !breite || !hoehe) return;
    this.offen = bottom < -20 || top > innerHeight + 20; // weggescrollt: erst wieder malen, wenn man es sieht
    if (this.offen) return;
    const seit = Date.now() - (this.zuletzt || 0), gleich = `${breite} ${hoehe} ${daten.gut} ${daten.reihe[0][0]}`;
    if (!sofort && gleich === this.gleich && seit < 1000) { // Kurse kommen oft mehrmals je Sekunde
      this.wecker ??= setTimeout(() => { this.wecker = null; this.malen(true); }, 1000 - seit);
      return;
    }
    Object.assign(this, { zuletzt: Date.now(), gleich });
    // Der Kauf ist ein eigener Punkt auf der Linie. Was fast zur selben Zeit war, fällt dafür weg, sonst gäbe es dort eine Zacke.
    const { kauf } = daten, neben = kauf && daten.reihe.filter(([t], i) => i === 0 || i === daten.reihe.length - 1 || Math.abs(t - kauf.zeit) > 50000);
    const rechts = breite - ENDE, reihe = kauf ? [...neben, [kauf.zeit, kauf.kurs]].sort((a, b) => a[0] - b[0]) : daten.reihe;
    const punkte = umrechnen(reihe, { rechts, oben: Math.max(hoehe * 0.215, 42 - this.leinwand.offsetTop), nutz: hoehe * 0.32 }), // darüber ist noch Platz für den Kurs
       [ex, ey] = punkte.at(-1), alt = this.gemalt;
    this.kurs.textContent = daten.wort;
    // Hat sich kein Punkt sichtbar bewegt, bleibt das Bild stehen. Das schont den Akku.
    if (!sofort && alt?.gleich === gleich && alt.punkte.length === punkte.length && punkte.every(([x, y], i) => Math.abs(x - alt.punkte[i][0]) < 1 && Math.abs(y - alt.punkte[i][1]) < 0.6)) return;
    this.gemalt = { gleich, punkte };
    malen(this.leinwand, { breite, hoehe, punkte, gut: daten.gut, laenge: hoehe * 0.63, staerke: 0.92, dick: 2.2, punkt: true });
    // Beide Schilder stehen über der Linie, dort ist es dunkel. rechts: ihre rechte Kante, abstand: wie weit über dem Punkt
    const setzen = (e, kante, y, abstand) => {
      const links = kante - e.offsetWidth - 6, hoechste = Math.min(y, ...punkte.filter(([x]) => x > links && x < kante + 6).map((p) => p[1]));
      e.style.right = `${breite - kante}px`;
      e.style.top = `${hoechste - abstand}px`;
    };
    setzen(this.kurs, Math.min(breite - 20, ex + 12), ey, 38);
    const am = kauf && punkte[reihe.findIndex(([t, k]) => t === kauf.zeit && k === kauf.kurs)];
    this.ring.hidden = this.kauf.hidden = !am || ex - am[0] < 14; // gerade erst gekauft: Da läge er auf dem Punkt für den Kurs
    if (this.ring.hidden) return;
    this.ring.style.left = `${am[0]}px`;
    this.ring.style.top = `${am[1]}px`;
    this.kauf.textContent = kauf.wort;
    const lang = this.kauf.offsetWidth;
    setzen(this.kauf, am[0] - lang > 16 ? am[0] - 4 : am[0] + 10 + lang, am[1], 30); // links über dem Ring, ganz am Rand rechts daneben
    this.kauf.hidden = this.kauf.getBoundingClientRect().right > this.kurs.getBoundingClientRect().left - 6; // käme es dem Kurs in die Quere, bleibt es weg
  }
}
