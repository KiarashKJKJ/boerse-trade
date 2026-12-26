// Stimmungs-Anzeige: der Tacho auf der Startseite und seine Seite. Steht der Zeiger richtig, passen Wort und Zahlen dazu, bleibt alles lesbar?
// Ohne Internet (tests/app_umgebung.py), die Werte sind ausgedacht.
//
//   node tests/app_stimmung.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const glatt = (t) => t.replaceAll("\u00a0", " ").replaceAll("−", "-").replace(/\s*\n+\s*/g, " | ").trim();

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 8) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 50))) { const x = await tun(); if (x) return x; } return null; };
  const s = await seite("dark", { standalone: true, push: false });
  await s.goto(u.adresse + "#code=" + u.code);
  await s.getByRole("button", { name: /Später|Los geht/ }).click();
  const karte = s.locator(".stimmungskarte"), text = async (wo) => glatt(await s.locator(wo).innerText());
  await karte.waitFor();
  /** Wohin zeigt die Nadel wirklich? Gemessen an ihrer Spitze, 0 = ganz links, 100 = ganz rechts. */
  const nadel = (wo) => s.locator(wo + " .nadel").evaluate((n) => {
    const m = n.getScreenCTM(), punkt = (x, y) => new DOMPoint(x, y).matrixTransform(m), a = punkt(100, 100), b = punkt(100, 23.5);
    return Math.round((1 - Math.atan2(a.y - b.y, b.x - a.x) / Math.PI) * 1000) / 10;
  });
  const steht = (wo, wert) => bis(async () => Math.abs((await nadel(wo)) - wert) < 0.2, 4);

  // 1. Startseite
  pruefe("Startseite: Der Zeiger steht auf 68, daneben steht, was das heißt", (await steht(".stimmungskarte", 68)) && (await text(".stimmungskarte")) === "Angst | Gier | Stimmung an der Börse | Gier | Viele wollen kaufen."
    && (await karte.getAttribute("aria-label")) === "Stimmung an der Börse: Gier, 68 von 100. Viele wollen kaufen.", `${await nadel(".stimmungskarte")} ${await text(".stimmungskarte")}`);
  await karte.evaluate((k) => k.scrollIntoView({ block: "center" }));
  await bild(s, "stimmung_startseite");
  const zonen = await s.evaluate(async () => { const { zone } = await import("./stimmung.js"); return Array.from({ length: 101 }, (_, i) => zone(i).wort); });
  const stueck = (von, bis, wort) => zonen.slice(von, bis + 1).every((w) => w === wort);
  pruefe("Fünf Zonen, links und rechts gleich breit", stueck(0, 24, "Große Angst") && stueck(25, 44, "Angst") && stueck(45, 55, "Ausgeglichen") && stueck(56, 75, "Gier") && stueck(76, 100, "Große Gier"), zonen.join());

  // 2. Ein neuer Wert vom System
  const ruhig = () => s.waitForTimeout(1600); // so lange hält die App nach dem Öffnen einer Seite selbst fest, wo sie steht (springe in app.js)
  await ruhig();
  const gedreht = [];
  for (const [unten, wert, ende] of [[600, 12, "Große Angst | Fast alle haben Angst und verkaufen."], [0, 30, "Angst | Viele sind vorsichtig und verkaufen eher."], [600, 12, "Große Angst | Fast alle haben Angst und verkaufen."]]) {
    await s.evaluate((y) => { scrollTo(0, y); window.merke = document.querySelector(".stimmungskarte"); }, unten);
    u.befehl("stimmung " + wert);
    const da = [(await steht(".stimmungskarte", wert)) && wert, await text(".stimmungskarte"), await s.evaluate(() => window.merke.isConnected && scrollY)];
    gedreht.push(da[0] === wert && da[1].endsWith(ende) && da[2] === unten ? "" : da.join(" "));
  }
  pruefe("Ein neuer Stand dreht den Zeiger, oben auf der Seite und weiter unten, immer dieselbe Karte", !gedreht.some(Boolean), gedreht.filter(Boolean).join("\n   "));

  // 3. Die Seite dazu
  await karte.click();
  await s.locator(".stimmung h1").waitFor();
  const amAnfang = await nadel(".stimmung");
  pruefe("Beim Öffnen schwenkt der Zeiger von ganz links herein", amAnfang < 11 && (await steht(".stimmung", 12)), String(amAnfang));
  pruefe("Seite: Zahl, Wort und Satz", (await text(".stimmung")) === "Stimmung an der Börse | Angst | Gier | 12 von 100 | Große Angst | Fast alle haben Angst und verkaufen.", await text(".stimmung"));
  pruefe("Unten ist weiter „Signale“ ausgewählt, oben geht es zurück", (await s.locator('nav [aria-current="page"], nav .an').first().innerText()).includes("Signale") && (await s.locator(".zurueck").isVisible()));
  const rat = await text(".rat");
  // Der VIX ist im Test 40 − 12 × 0,32 = 36,2. Geteilt durch √252 = 15,87 sind das 2,3 % am Tag
  pruefe("„Was heißt das für dich?“ warnt bei Angst vor hohem Hebel und sagt, dass es kein Kaufsignal ist", /Bei Angst schwanken die Kurse stärker\. Ein Schein mit hohem Hebel ist dann schneller wertlos\./.test(rat) && /ungefähr 2,3 % Bewegung am Tag/.test(rat) && /Das ist kein Kaufsignal/.test(rat), rat);
  const zeilen = await s.locator(".gruende .grund").evaluateAll((alle) => alle.map((g) => { const k = g.querySelector(".skala").getBoundingClientRect(), p = g.querySelector(".skala i").getBoundingClientRect();
    return [g.querySelector("b").textContent, g.querySelector("p").textContent, Math.round(((p.left + p.width / 2 - k.left) / k.width) * 100), g.dataset.seite]; }));
  const soll = [["Angst-Barometer VIX: 36,2", "Unruhiger als an 74 von 100 Tagen im letzten Jahr.", 26, "dagegen"],
    ["S&P 500: 7,2 % unter seinem Schnitt", "Gemeint sind die letzten 125 Handelstage. Schwächer als an 93 von 100 Tagen im letzten Jahr.", 7, "dagegen"],
    ["2 von 16 Aktien stehen gut da", "Sie liegen über ihrem Schnitt der letzten 50 Tage. So wenige wie nie im letzten Jahr.", 0, "dagegen"],
    ["Staatsanleihen laufen besser als Aktien", "In den letzten 20 Handelstagen brachten sie 4,9 % mehr. Staatsanleihen kauft, wer es sicher haben will.", 12, "dagegen"],
    ["Riskante Anleihen sind unbeliebt", "In den letzten 20 Handelstagen brachten sie 1,1 % weniger als sichere. Riskante kauft nur, wer keine Angst hat.", 15, "dagegen"]];
  pruefe("Fünf Anzeiger, jeder mit Erklärung und dem Punkt an der richtigen Stelle", JSON.stringify(zeilen).replaceAll("\u00a0", " ") === JSON.stringify(soll), JSON.stringify(zeilen));
  await bild(s, "stimmung_angst");

  // 4. Die Linie der letzten Tage
  const linie = s.locator(".stimmungslinie"), wort = async () => glatt(await s.locator(".karte:has(.stimmungslinie) .leise").innerText());
  await linie.evaluate((l) => l.scrollIntoView({ block: "center" }));
  const verlauf = (await s.evaluate(() => Speicher.wert("stand"))).sm[5], kasten = await linie.boundingBox();
  pruefe("Die Linie sagt, wie es vor einer Woche und vor einem Monat war", (await wort()) === `Jetzt: 12. Vor einer Woche: ${verlauf[54]}. Vor einem Monat: ${verlauf[38]}.`, await wort());
  const zeigen = (tag) => linie.dispatchEvent("pointermove", { clientX: kasten.x + ((4 + (tag / 59) * 308) / 320) * kasten.width, clientY: kasten.y + 20, bubbles: true });
  await zeigen(49);
  const damals = await wort(), marke = await s.locator(".stimmungslinie circle").evaluate((c) => [Number(c.getAttribute("cx")), Number(c.getAttribute("cy"))]);
  pruefe("Mit dem Finger auf der Linie: der Wert von damals, der Punkt liegt dort", damals.startsWith(`Vor 10 Handelstagen: ${verlauf[49]}, `) && Math.abs(marke[0] - (4 + (49 / 59) * 308)) < 0.1 && Math.abs(marke[1] - (6 + (1 - verlauf[49] / 100) * 84)) < 0.1, `${damals} ${marke}`);
  await zeigen(58);
  const gestern = await wort();
  await linie.dispatchEvent("pointerleave");
  pruefe("Einzahl, und losgelassen gilt wieder das Jetzt", gestern.startsWith("Vor 1 Handelstag: ") && (await wort()).startsWith("Jetzt: 12."), gestern);

  // 5. Ein neuer Stand, während die Seite offen ist
  await ruhig();
  await s.evaluate(() => { scrollTo(0, 260); window.merke = document.querySelector(".stimmung .nadel"); });
  const vorher = await s.evaluate(() => scrollY);
  u.befehl("stimmung 90");
  await bis(async () => (await nadel(".stimmung")) > 20);
  const unterwegs = await nadel(".stimmung");
  const danach = [await steht(".stimmung", 90), await text(".stimmung"), await s.evaluate(() => window.merke.isConnected && scrollY)];
  pruefe("Die offene Seite geht mit: Der Zeiger schwenkt vom alten Wert hinüber, nichts springt", unterwegs > 12 && unterwegs < 100 && danach[0] && danach[1].endsWith("90 von 100 | Große Gier | Fast alle wollen kaufen.") && danach[2] === vorher, `${unterwegs} ${vorher} ${danach}`);
  const beiGier = (await s.locator(".gruende .grund").evaluateAll((alle) => alle.map((g) => `${g.querySelector("b").textContent}: ${g.querySelector("p").textContent} ${g.dataset.seite}`))).map(glatt);
  pruefe("Bei Gier passen auch die Sätze", /haben viele schon gekauft\. Kommt dann eine schlechte Nachricht, kann es schnell nach unten gehen/.test(await text(".rat")) && /So ruhig wie nie im letzten Jahr\. dafuer/.test(beiGier[0]) && beiGier[1].includes("8,4 % über seinem Schnitt")
    && beiGier[3].startsWith("Aktien laufen besser als Staatsanleihen") && beiGier[4].startsWith("Riskante Anleihen sind beliebt"), beiGier.join("\n   "));
  u.befehl("stimmung 50");
  await bis(async () => (await text(".stimmung h1")) === "Ausgeglichen");
  pruefe("Genau in der Mitte: weder Angst noch Gier, keine Farbe", (await steht(".stimmung", 50)) && (await s.locator(".stimmung h1").getAttribute("class")) === "" && /weder ängstlich noch übermütig/.test(await text(".rat"))
    && (await text(".gruende")).includes("Riskante Anleihen sind so beliebt wie sonst | In den letzten 20 Handelstagen brachten sie genauso viel wie sichere."), await text(".gruende"));

  // 6. Schmale Handys und große Schrift: nichts ragt hinaus, nichts wird zusammengedrückt
  const eng = [];
  for (const [breite, schrift] of [[320, 100], [375, 100], [375, 170], [320, 130], [440, 130]]) {
    await s.setViewportSize({ width: breite, height: 700 });
    await s.evaluate((x) => { document.documentElement.style.fontSize = `${x}%`; }, schrift);
    for (const ort of ["#start", "#stimmung"]) {
      await s.evaluate((o) => { location.hash = o; }, ort);
      await s.locator(ort === "#start" ? ".stimmungskarte" : ".stimmung h1").waitFor();
      const m = await s.evaluate(() => {
        const kasten = (e) => e.getBoundingClientRect(), karte = document.querySelector(".stimmungskarte"), t = karte?.querySelector(":scope > div:last-of-type"), g = karte?.querySelector(".tacho"), pfeil = karte?.querySelector(":scope > .symbol");
        const ueber = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
        return { breit: document.documentElement.scrollWidth, wort: karte ? Math.round(kasten(t).width / parseFloat(getComputedStyle(document.documentElement).fontSize) * 10) / 10 : 9, drueber: karte ? ueber(kasten(t), kasten(g)) || ueber(kasten(t), kasten(pfeil)) || ueber(kasten(g), kasten(pfeil)) : false,
          raus: [...document.querySelectorAll(":is(.stimmungskarte, article) :is(h1, h2, b, p, small, span)")].filter((e) => e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).display !== "inline").map((e) => e.textContent.slice(0, 30)) };
      });
      if (m.breit > breite || m.wort < 6 || m.drueber || m.raus.length) eng.push(`${breite} px, ${schrift} %, ${ort}: ${JSON.stringify(m)}`);
    }
    if (breite === 375 && schrift === 170) { await s.evaluate(() => { location.hash = "#start"; }); await karte.evaluate((k) => k.scrollIntoView({ block: "center" })); await bild(s, "stimmung_grosse_schrift"); }
  }
  pruefe("Passt auf schmale Handys und zu großer Schrift", !eng.length, eng.join("\n   "));
  await s.setViewportSize({ width: 440, height: 956 });
  await s.evaluate(() => { document.documentElement.style.fontSize = ""; location.hash = "#start"; });

  // 7. Nachts und mit einem System, das davon noch nichts weiß
  u.befehl("stimmung 31");
  await steht(".stimmungskarte", 31);
  u.befehl("feierabend");
  await bis(() => s.evaluate(async () => (await Speicher.wert("stand")).aus === 1));
  await s.reload();
  await karte.waitFor();
  pruefe("Schläft das System, steht der Zeiger auf dem letzten Wert", (await steht(".stimmungskarte", 31)) && /Angst \| Viele sind vorsichtig und verkaufen eher\.$/.test(await text(".stimmungskarte")), await text(".stimmungskarte"));
  u.befehl("stimmung weg");
  await bis(() => s.evaluate(async () => !(await Speicher.wert("stand")).sm));
  await bis(async () => !(await karte.count()));
  const leer = await karte.count();
  await s.evaluate(() => { location.hash = "#stimmung"; });
  await s.locator("#inhalt .leer").waitFor();
  pruefe("Ohne Werte gibt es keinen Tacho und die Seite sagt es", leer === 0 && !(await s.locator(".tacho").count()), String(leer));
  const kaputt = await s.evaluate(async () => { const { lesen } = await import("./stimmung.js"); return [undefined, null, 5, [], [1, 101, [], [], [], []], [1, null, [], [], [], []], [1, 50, [], []]].map(lesen); });
  pruefe("Unbrauchbare Daten zählen wie keine", kaputt.every((x) => x === null), JSON.stringify(kaputt));
  const teilweise = await s.evaluate(async () => { const { anzeiger, bedeutung, lesen } = await import("./stimmung.js"), d = lesen([1, 60, [-1, 70, 60, -1, 50], [null, 2, 60, null, 0.3], [9, 16], [60]]); return [anzeiger(d).map((x) => x[1]), bedeutung(d).length]; });
  pruefe("Fehlt ein Anzeiger, fehlt nur seine Zeile", glatt(JSON.stringify(teilweise)) === JSON.stringify([["S&P 500: 2,0 % über seinem Schnitt", "9 von 16 Aktien stehen gut da", "Riskante Anleihen sind so beliebt wie sonst"], 2]), JSON.stringify(teilweise));
  await probe.schluss();
})().catch(async (e) => {
  console.log("❌ Abbruch: " + (e.stack || e));
  await abbruch();
  process.exit(1);
});
