// Zeichnet das Logo der App („Ausbruch“: Der Kurs bricht aus dem leuchtenden Ring aus) nach app/icons.
// Nur nötig, wenn sich das Aussehen ändern soll:
//
//   node werkzeuge/app_icons.cjs [anderer Ordner]
//
// Ein neues Aussehen braucht neue Dateinamen (NAME). Chrome auf Android hält ein Symbol mit gleicher Adresse für unverändert
// und bietet das neue sonst nie an.
const fs = require("fs"), path = require("path"), { chromium } = require("playwright");

const NAME = "ausbruch", ZIEL = process.argv[2] || path.join(__dirname, "..", "app", "icons");
const BILDER = [
  ["iphone", 512, { form: "eckig" }], // das iPhone rundet selbst ab
  ["256", 256, { form: "rund" }], // in der App, im Browser und neben Mitteilungen auf Android
  ["512", 512, { form: "rund" }], // auf Android beim Öffnen der App
  ["android", 512, { form: "eckig", mass: 0.84 }], // Android schneidet einen Kreis aus: Alles Wichtige liegt in der Mitte
  ["zeichen", 96, { form: "zeichen" }], // oben in der Statusleiste von Android: Dort zählt nur, was durchsichtig ist und was nicht
];

/** Läuft im Browser: malt ein Bild und gibt es als PNG zurück. */
function malen(groesse, { form, mass = 1 }) {
  const G = 1024, BLAU = [46, 70, 190], MEER = [22, 126, 190], TEE = [34, 196, 178], MINT = [140, 247, 214], HELL = [240, 255, 249];
  const rgb = (f, a = 1) => `rgba(${f.join()},${a})`;
  const neu = (g = G) => { const c = document.createElement("canvas"); c.width = c.height = g; return [c, c.getContext("2d")]; };
  const [bild, g] = neu(), einfarbig = form === "zeichen";
  const ring = einfarbig ? { x: 452, y: 572, aussen: 408, innen: 292 } : { x: 480, y: 552, aussen: 356, innen: 0 };
  const kurs = einfarbig ? { punkte: [[290, 652], [410, 532], [510, 632], [936, 166]], dick: 100, luft: 212 }
    : { punkte: [[322, 618], [440, 500], [534, 594], [846, 252]], dick: 64, luft: 138 };
  const zug = (k, punkte, dick) => {
    Object.assign(k, { lineJoin: "round", lineCap: "round", lineWidth: dick });
    k.beginPath();
    punkte.forEach(([x, y], i) => (i ? k.lineTo(x, y) : k.moveTo(x, y)));
    k.stroke();
  };

  if (!einfarbig) { // Hintergrund: fast schwarz, oben rechts grünliches Licht, unten links blaues
    const v = g.createLinearGradient(0, 0, 0, G);
    v.addColorStop(0, "#080c0f");
    v.addColorStop(1, "#04070a");
    g.fillStyle = v;
    g.fillRect(0, 0, G, G);
    g.globalCompositeOperation = "lighter";
    for (const [x, y, r, farbe, kraft] of [[780, 280, 640, TEE, 0.34], [200, 880, 640, BLAU, 0.55]]) {
      const l = g.createRadialGradient(x, y, 0, x, y, r);
      for (let i = 0; i <= 16; i++) l.addColorStop(i / 16, rgb(farbe, kraft * (1 - i / 16) ** 2.2));
      g.fillStyle = l;
      g.fillRect(0, 0, G, G);
    }
  }
  g.translate((G / 2) * (1 - mass), (G / 2) * (1 - mass));
  g.scale(mass, mass);

  // Der Ring, wie beim Knopf „Stand“ in der App: Er läuft innen weich aus. Wo der Kurs ausbricht, bleibt Luft
  const [licht, k] = neu(), { x, y, aussen, innen } = ring, farben = k.createConicGradient((135 * Math.PI) / 180, x, y);
  for (const [ort, f] of [[0, BLAU], [0.14, MEER], [0.32, TEE], [0.5, MINT], [0.6, HELL], [0.68, MINT], [0.84, TEE], [1, BLAU]]) farben.addColorStop(ort, rgb(f));
  k.fillStyle = einfarbig ? "#fff" : farben;
  k.beginPath();
  k.arc(x, y, aussen, 0, 2 * Math.PI);
  k.fill();
  if (einfarbig) {
    k.globalCompositeOperation = "destination-out";
    k.beginPath();
    k.arc(x, y, innen, 0, 2 * Math.PI);
    k.fill();
  } else {
    const weich = k.createRadialGradient(x, y, 0, x, y, aussen);
    for (const [ort, kraft] of [[0, 0], [0.56, 0], [0.66, 0.1], [0.76, 0.38], [0.86, 0.8], [0.93, 1], [1, 1]]) weich.addColorStop(ort, `rgba(0,0,0,${kraft})`);
    k.globalCompositeOperation = "destination-in";
    k.fillStyle = weich;
    k.fillRect(0, 0, G, G);
    k.globalCompositeOperation = "destination-out";
  }
  k.strokeStyle = "#000";
  zug(k, kurs.punkte.slice(2), kurs.luft);

  // Der Kurs selbst, weiß. Beides leuchtet: dasselbe Bild noch einmal, unscharf darunter
  const [linie, n] = neu();
  n.strokeStyle = "#fff";
  zug(n, kurs.punkte, kurs.dick);
  const schein = (was, stufen) => {
    g.globalCompositeOperation = "lighter";
    for (const [unscharf, kraft] of stufen) { g.filter = `blur(${unscharf * mass}px)`; g.globalAlpha = kraft; g.drawImage(was, 0, 0); }
    Object.assign(g, { filter: "none", globalAlpha: 1, globalCompositeOperation: "source-over" });
  };
  if (!einfarbig) schein(licht, [[90, 0.5], [34, 0.4]]);
  g.globalCompositeOperation = "source-over";
  g.drawImage(licht, 0, 0);
  if (!einfarbig) schein(linie, [[30, 0.32]]);
  g.drawImage(linie, 0, 0);

  // In Schritten verkleinern, das bleibt am schärfsten. Abgerundet wird erst ganz am Ende
  let klein = bild;
  while (klein.width > groesse) {
    const [c, z] = neu(Math.max(groesse, klein.width / 2));
    z.imageSmoothingQuality = "high";
    z.drawImage(klein, 0, 0, c.width, c.height);
    klein = c;
  }
  if (form === "rund") {
    const z = klein.getContext("2d"), h = groesse / 2;
    z.globalCompositeOperation = "destination-in";
    z.beginPath();
    for (let i = 0; i < 720; i++) { // dieselbe Form wie die Symbole auf dem iPhone
      const w = (i / 360) * Math.PI, [c, s] = [Math.cos(w), Math.sin(w)];
      z.lineTo(h + h * Math.sign(c) * Math.abs(c) ** 0.4, h + h * Math.sign(s) * Math.abs(s) ** 0.4);
    }
    z.fill();
  }
  return klein.toDataURL("image/png").split(",")[1];
}

(async () => {
  const b = await chromium.launch(), s = await b.newPage();
  fs.mkdirSync(ZIEL, { recursive: true });
  for (const [name, groesse, wie] of BILDER) {
    const datei = path.join(ZIEL, `${NAME}-${name}.png`);
    fs.writeFileSync(datei, Buffer.from(await s.evaluate(`(${malen})(${groesse}, ${JSON.stringify(wie)})`), "base64"));
    console.log(`${path.basename(datei)}: ${groesse} × ${groesse}, ${Math.round(fs.statSync(datei).size / 1024)} KB`);
  }
  await b.close();
})();
