// Rund um den eigenen Kauf: „Was wäre wenn?“ (der Schieberegler), der Gewinn-Wächter und der Knopf zu Trade Republic, bedient wie mit dem
// Finger. Was herauskommen muss, rechnet dieser Test selbst aus. Ohne Internet (tests/app_umgebung.py), Kurse und Scheine sind ausgedacht.
//
//   node tests/app_kauf.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau, falschGezeichnet, kurs } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const SPREAD = 0.015, SCHEIN = "DE000TEST017"; // Nvidia Long, Knock-out 2 % unter dem Kurs
const vz = (p) => (p.r === "SHORT" ? -1 : 1), nah = (a, b, um) => Math.abs(a - b) <= um;
/** Was ein Schein bringt, wenn die Aktie bei k steht (0,4 = 40 % im Plus). Am Knock-out ist alles weg. */
const bringt = (p, k) => (vz(p) * (k - p.ko) <= 0 ? -1 : Math.max(-1, p.h * vz(p) * (k / p.e - 1) - SPREAD));
/** „−1.100,50 €“ → −1100.5 */
const lies = (text) => { const m = /([−+±]?)([\d.]+(?:,\d+)?)/.exec(text); return m ? Number(m[2].replaceAll(".", "").replace(",", ".")) * (m[1] === "−" ? -1 : 1) : NaN; };

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 6) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 50))) { const x = await tun(); if (x) return x; } return null; };
  const handy = async (wahl) => {
    const s = await seite("dark", { standalone: true, push: art === "chromium", ...wahl });
    await s.addInitScript(() => { navigator.clipboard.writeText = async (t) => { window.kopiert = t; }; });
    await s.context().route(/traderepublic\.com/, (r) => r.fulfill({ contentType: "text/html", body: "Trade Republic (im Test nicht geladen)" }));
    await s.goto(u.adresse + "#code=" + u.code);
    await s.getByRole("button", { name: art === "chromium" && wahl?.push !== false ? "Mitteilungen erlauben" : /Später|Los geht/ }).click();
    await s.locator(".trade").first().waitFor();
    await bis(() => s.evaluate(() => Speicher.wert("kalender")));
    return s;
  };
  const s = await handy(), wenn = s.locator(".wenn"), schieber = s.locator(".schieber"), regler = schieber.locator("input"), knopf = (wort) => wenn.getByRole("button", { name: wort, exact: true });
  /** Was gerade auf der Karte steht */
  const steht = () => s.evaluate(() => {
    const w = document.querySelector(".wenn"), t = (e) => e.textContent.replaceAll("\u00a0", " "), [links, rechts] = [...w.querySelectorAll(".dann > div")].map((d) => [...d.children].map(t)), i = w.querySelector("input");
    return { kurs: links[1], weg: links[2], aus: rechts[0], wert: rechts[1], plus: rechts[2], fuss: t(w.querySelector(".leise")), beispiel: !w.querySelector(".beispiel").hidden, an: [...w.querySelectorAll("[aria-pressed=true]")].map(t).join(" "),
      marken: [...w.querySelectorAll(".striche span")].map(t), von: Number(i.min), bis: Number(i.max), hier: Number(i.value), gesagt: i.getAttribute("aria-valuetext").replaceAll("\u00a0", " "), farbe: w.querySelector(".schieber > b").className };
  });
  /** Passt das, was da steht, zu diesem Schein? Auf ganze Euro gerundet. Leer = ja */
  const falschGerechnet = (x, p) => {
    const r = bringt(p, lies(x.kurs)), geld = p.b * (1 + r), grob = (p.h / p.e) * 0.006 * p.b + 0.5; // Der Kurs steht dort auf Cent gerundet
    const stimmt = nah(lies(x.wert), geld, grob) && (r <= -1 ? x.plus === "Knock-out, alles weg" && lies(x.wert) === 0 : nah(lies(x.plus), p.b * r, grob) && (/^−1 € durch den Spread$/.test(x.plus) ? lies(x.kurs) === p.e : nah(lies(x.plus.split(",").at(-1)), 100 * r, 1 + 2 * grob)))
      && x.farbe === (r < 0 ? "runter" : "hoch") && x.gesagt.startsWith(x.kurs) && x.gesagt.endsWith(`werden ${x.wert}`);
    return stimmt ? "" : `${JSON.stringify(x)} soll ${geld.toFixed(2)} €`;
  };
  let zeit = 0; // Kurse zählen nur der Reihe nach
  /** Neuer Kurs, beim System und live in der App */
  const neuerKurs = async (preis, ...seiten) => {
    u.befehl(`kurs NVDA ${preis}`);
    for (const x of [s, ...seiten]) await kurs(x, "NVDA", preis, (zeit += 1000));
    await bis(() => s.evaluate((soll) => document.querySelector(".aktie .preis")?.textContent.replaceAll("\u00a0", " ") === soll, `${preis.toFixed(2).replace(".", ",")} $`), 4);
    await s.waitForTimeout(150);
  };
  const insBild = async (was) => { await was.evaluate((e) => { dispatchEvent(new Event("touchstart")); e.scrollIntoView({ block: "center" }); }); await s.waitForTimeout(120); };

  // 1. Noch nichts gekauft: ein Beispiel, mit jedem Hebel und in beide Richtungen
  await s.evaluate(() => { location.hash = "#aktie=NVDA"; });
  await s.locator(".aktie .preis").waitFor();
  await neuerKurs(142);
  let x = await steht();
  const isin = await s.evaluate(async () => (await Speicher.wert("kalender")).i.NVDA);
  pruefe("„Was wäre wenn?“ steht auf jeder Aktien-Seite, am Anfang auf dem Kurs jetzt", x.kurs === "142,00 $" && x.weg === "Das ist der Kurs jetzt" && x.aus === "werden aus 50 €" && x.beispiel && x.an === "Jetzt Long 100x" && x.plus === "−1 € durch den Spread"
    && /Ein Beispiel, als würdest du jetzt kaufen\. Geschätzt, ohne Gebühren\.$/.test(x.fuss) && !falschGerechnet(x, { r: "LONG", h: 100, b: 50, e: 142, ko: 142 * 0.99 }), JSON.stringify(x));
  await insBild(wenn);
  await bild(s, "wenn_beispiel");
  const falsch = [];
  for (const r of ["Long", "Short"]) {
    await knopf(r).click();
    for (const h of [30, 50, 75, 100, 150]) {
      await knopf(`${h}x`).click();
      const p = { r: r.toUpperCase(), h, b: 50, e: 142, ko: 142 * (1 - (r === "Long" ? 1 : -1) / h) }, wege = [];
      for (let i = 0; i < 5; i++) {
        await wenn.locator(".takte").first().locator("button").nth(i).click();
        x = await steht();
        wege.push(lies(x.kurs));
        const wort = x.an.split(" ").slice(0, -2).join(" ");
        falsch.push(falschGerechnet(x, p), i === 2 ? (wort === "Jetzt" ? "" : wort) : nah(lies(wort) / 100, lies(x.kurs) / 142 - 1, 0.0005) ? "" : `${wort}: ${x.kurs}`);
      }
      if (!(wege[0] < wege[1] && wege[1] < wege[2] && wege[2] < wege[3] && wege[3] < wege[4]) || x.von >= wege[0] || x.bis <= wege[4]) falsch.push(`${r} ${h}x: ${wege} auf ${x.von}–${x.bis}`);
    }
  }
  pruefe("Jeder Hebel, beide Richtungen, alle fünf Schritte: Der Betrag stimmt auf den Euro", !falsch.some(Boolean), falsch.filter(Boolean).slice(0, 4).join("\n   "));
  await bild(s, "wenn_short");

  // 2. Mit dem Finger: antippen, schieben, einrasten. Und beim Scrollen über den Regler hinweg darf nichts verrutschen
  await knopf("Long").click();
  await knopf("50x").click();
  await knopf("Jetzt").click();
  const beispiel = { r: "LONG", h: 50, b: 50, e: 142, ko: 142 * 0.98 }, kasten = () => schieber.boundingBox(), mitte = () => schieber.locator("> b").evaluate((e) => { const r = e.getBoundingClientRect(); return (r.left + r.right) / 2; });
  let k = await kasten();
  const y = k.y + (await schieber.locator(".schiene").evaluate((e) => { const r = e.getBoundingClientRect(); return (r.top + r.bottom) / 2; })) - k.y, wo = (preis) => k.x + (k.width * (preis - x.von)) / (x.bis - x.von);
  x = await steht();
  const getroffen = [];
  for (const teil of [0.93, 0.68, 0.27]) {
    await s.touchscreen.tap(k.x + k.width * teil, y);
    x = await steht();
    getroffen.push(nah(lies(x.kurs), x.von + teil * (x.bis - x.von), 0.02) && nah(await mitte(), k.x + k.width * teil, 1.5) && !falschGerechnet(x, beispiel) && /^[−+]\d,\d+ % von jetzt aus$/.test(x.weg) ? "ok" : `${teil}: ${JSON.stringify(x)}`);
  }
  await s.touchscreen.tap(k.x + 2, y);
  x = await steht();
  pruefe("Auf den Regler getippt: Der Knopf springt genau unter den Finger, der Betrag passt dazu", getroffen.every((t) => t === "ok"), getroffen.join("\n   "));
  pruefe("Ganz am Rand ist der Knock-out: 0 €, alles weg", x.wert === "0 €" && x.plus === "Knock-out, alles weg" && !falschGerechnet(x, beispiel), JSON.stringify(x));
  await bild(s, "wenn_knockout");
  const cdp = art === "chromium" ? await s.context().newCDPSession(s) : null; // echte Berührungen gibt es nur dort, in WebKit übernimmt die Maus
  const finger = { runter: (x, y) => (cdp ? cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] }) : s.mouse.move(x, y).then(() => s.mouse.down())),
    zieh: (x, y) => (cdp ? cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y }] }) : s.mouse.move(x, y)), hoch: () => (cdp ? cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }) : s.mouse.up()) };
  await knopf("Jetzt").click();
  await finger.runter(await mitte(), y);
  const spur = [];
  await schieber.evaluate((e) => { e.merkmal = 1; });
  for (const teil of [0.6, 0.7, 0.8]) { await finger.zieh(k.x + k.width * teil, y + 3); await s.waitForTimeout(40); spur.push(lies((await steht()).kurs)); } // Der Browser meldet Bewegungen einmal je Bild
  u.befehl("stand"); // mittendrin kommt ein frischer Stand
  await s.waitForTimeout(700);
  await finger.zieh(k.x + k.width * 0.9, y + 3);
  await s.waitForTimeout(40);
  x = await steht();
  await finger.hoch();
  pruefe("Mit dem Finger geschoben, läuft alles mit, auch wenn dabei ein frischer Stand kommt", spur[0] < spur[1] && spur[1] < spur[2] && nah(lies(x.kurs), x.von + 0.9 * (x.bis - x.von), 0.02) && !falschGerechnet(x, beispiel)
    && await schieber.evaluate((e) => e.merkmal === 1) && nah(await mitte(), k.x + k.width * 0.9, 1.5), `${spur} ${JSON.stringify(x)}`);
  await finger.runter(k.x + k.width * 0.9, y);
  for (const teil of [0.8, 0.6]) await finger.zieh(k.x + k.width * teil, y);
  await finger.zieh(wo(142) + 2, y);
  await finger.hoch();
  x = await steht();
  pruefe("Zurück auf den Kurs jetzt: Dort rastet er ein", x.weg === "Das ist der Kurs jetzt" && /^Jetzt /.test(x.an), JSON.stringify(x));
  if (cdp) {
    const davor = await s.evaluate(() => scrollY);
    await finger.runter(k.x + k.width * 0.8, y);
    for (const dy of [12, 40, 90, 150]) { await finger.zieh(k.x + k.width * 0.8 + 2, y - dy); await s.waitForTimeout(20); }
    await finger.hoch();
    await s.waitForTimeout(500);
    x = await steht();
    pruefe("Beim Scrollen mit dem Finger auf dem Regler scrollt die Seite, der Regler bleibt stehen", (await s.evaluate(() => scrollY)) - davor > 60 && x.weg === "Das ist der Kurs jetzt", `${davor} → ${await s.evaluate(() => scrollY)} ${x.weg}`);
  }
  const haengt = [];
  await knopf("30x").click();
  for (const r of ["Short", "Long"]) {
    for (const [taste, hin] of [["ArrowLeft", -1], ["ArrowRight", 1]]) {
      await knopf(r).click();
      await knopf("Jetzt").click();
      await regler.focus();
      const tasten = [142];
      for (let i = 0; i < 4; i++) { await s.keyboard.press(taste); tasten.push(lies((await steht()).kurs)); }
      if (!tasten.every((t, i) => !i || hin * (t - tasten[i - 1]) > 0)) haengt.push(`${r} ${taste}: ${tasten}`);
    }
  }
  pruefe("Auch mit Tastatur und VoiceOver zu bedienen, er bleibt nirgends hängen", !haengt.length && /^\d+,\d\d \$, \+\d,\d+ % von jetzt aus\. Aus 50 € werden \d+ €$/.test((await steht()).gesagt), `${haengt.join(" | ")} ${(await steht()).gesagt}`);
  await knopf("50x").click();
  const fest = lies((await steht()).kurs);
  await neuerKurs(142.5);
  x = await steht();
  const bleibtFest = nah(lies(x.kurs), fest, 0.001) && nah(lies(x.weg), 100 * (fest / 142.5 - 1), 0.06) && !falschGerechnet(x, { ...beispiel, e: 142.5, ko: 142.5 * 0.98 });
  await knopf("+1 %").click();
  await neuerKurs(141.5);
  x = await steht();
  const schrittWandert = nah(lies(x.kurs), 141.5 * 1.01, 0.011) && /^\+1 % /.test(x.an);
  await knopf("Jetzt").click();
  await neuerKurs(142);
  x = await steht();
  pruefe("Kommt ein neuer Kurs, bleibt der gewählte Kurs stehen, ein gewählter Schritt und „Jetzt“ laufen mit", bleibtFest && schrittWandert && x.kurs === "142,00 $" && x.weg === "Das ist der Kurs jetzt", `${bleibtFest} ${schrittWandert} ${JSON.stringify(x)}`);

  // 3. Dein Schein: erst aus dem Formular, dann als Kauf
  await s.getByLabel("ISIN aus Trade Republic", { exact: true }).fill(SCHEIN);
  await s.getByText("Nvidia Long von HSBC").waitFor();
  await bis(async () => !(await steht()).beispiel);
  x = await steht();
  const feld = async (n) => lies(await s.locator(`.schein input[id^="${n}-"]`).inputValue()), form = { r: "LONG", h: await feld("h"), b: 50, e: 142, ko: await feld("ko") };
  pruefe("ISIN eingetippt: Der Regler rechnet gleich mit diesem Schein", /Gerechnet mit dem Schein aus dem Formular/.test(x.fuss) && !x.beispiel && !falschGerechnet(x, form) && nah(form.ko, 139.16, 0.01), `${JSON.stringify(form)} ${JSON.stringify(x)}`);
  // Bei manchen Scheinen ist schon vor dem Basispreis Schluss: Der Knock-out liegt dann näher, als der Hebel es sagt
  const eingaben = ["ko", "h"].map((n) => s.locator(`.schein input[id^="${n}-"]`)), vorher = await Promise.all(eingaben.map((e) => e.inputValue()));
  await eingaben[0].fill("140,50");
  await eingaben[1].fill("50");
  await bis(async () => nah((await steht()).von, 140.5, 0.5));
  const frueher = { r: "LONG", h: 50, b: 50, e: 142, ko: 140.5 }, beide = [];
  for (const preis of [140.8, 140.45]) {
    x = await steht();
    k = await kasten();
    await s.touchscreen.tap(wo(preis), k.y + k.height * 0.3);
    beide.push(await steht());
  }
  pruefe("Liegt der Knock-out näher, als der Hebel sagt, ist trotzdem dort alles weg", beide.every((t) => !falschGerechnet(t, frueher)) && lies(beide[0].wert) > 20 && beide[1].plus === "Knock-out, alles weg", JSON.stringify(beide));
  for (const i of [0, 1]) await eingaben[i].fill(vorher[i]);
  await knopf("Jetzt").click();
  await s.getByRole("button", { name: "Ich bin drin" }).click();
  await s.locator(".mein-kauf").waitFor();
  await bis(async () => /deinem Kauf/.test((await steht()).fuss));
  const kauf = await s.evaluate(async () => (await Speicher.wert("stand")).dr.find((d) => d.s === "NVDA")), satz = () => s.locator(".mein-kauf .waechter > p").first().innerText().then((t) => t.replaceAll("\u00a0", " "));
  const kursBei = (r) => kauf.e * (1 + (r + SPREAD) / kauf.h), prozent = (r) => `${r < 0 ? "−" : "+"}${Math.round(Math.abs(100 * r))} %`;
  x = await steht();
  const karte = (await s.locator(".mein-kauf .trade .ergebnis").innerText()).replaceAll("\u00a0", " ");
  pruefe("Nach dem Kauf rechnet er damit, und bei „Jetzt“ steht dasselbe wie auf der Karte deines Kaufs", x.aus === "sind deine 50 € dann" && /Gerechnet mit deinem Kauf/.test(x.fuss) && !falschGerechnet(x, kauf) && nah(lies(karte), 50 * bringt(kauf, 142), 0.03)
    && x.marken.join() === "Knock-out,Kauf,Ziel,Stop", `${karte} ${JSON.stringify(x)}`);
  await insBild(wenn);
  await bild(s, "wenn_kauf");
  const laeuft = [];
  for (const preis of [143.3, 144.6, 141.2, 140.1, 142.8]) { // bei jedem Kurs kommt man mit beiden Schritten ans Ziel, auch wenn die Skala dafür wachsen muss
    await neuerKurs(preis);
    for (const i of [4, 0, 2]) {
      await wenn.locator(".takte").first().locator("button").nth(i).click();
      x = await steht();
      const wort = x.an.split(" ")[0];
      laeuft.push(falschGerechnet(x, kauf) || ((i === 2 ? x.kurs === `${preis.toFixed(2).replace(".", ",")} $` && wort === "Jetzt" : nah(lies(x.kurs) / preis - 1, lies(wort) / 100, 0.0005) && lies(wort) * (i - 2) > 0) ? "" : `${preis} Schritt ${i}: ${JSON.stringify(x)}`));
    }
  }
  pruefe("Läuft der Kurs weit, reichen die Schritte in beide Richtungen immer noch", !laeuft.some(Boolean), laeuft.filter(Boolean).slice(0, 3).join("\n   "));

  // Hätte dein Schein die letzten Quartalszahlen überlebt? Verglichen wird mit deinem Knock-out, so weit wie er gerade vom Kurs weg ist
  const sprung = s.locator("#inhalt details.klappe", { hasText: "Quartalszahlen" }), q = (await s.evaluate(() => Speicher.wert("kalender"))).q.NVDA, urteile = [];
  const urteil = (preis) => { const gut = q.filter((z) => z[3] / 1000 > kauf.ko / preis - 1).length; return `Dein Long-Schein (Knock-out ${(100 * (1 - kauf.ko / preis)).toFixed(1).replace(".", ",")} % entfernt) hätte das nur ${gut} von 8 Mal überlebt.`; };
  for (const preis of [144.5, 142]) {
    await neuerKurs(preis);
    urteile.push((await bis(async () => (await sprung.innerText()).replaceAll("\u00a0", " ").includes(urteil(preis)))) ? "ok" : `${urteil(preis)} / ${await sprung.innerText()}`);
  }
  await sprung.locator("summary").click();
  await sprung.locator(".sprung-chart button").nth(7).waitFor();
  const offen = (await sprung.innerText()).replaceAll("\u00a0", " "), schief = await falschGezeichnet(sprung.locator(".sprung-chart"), q, [1000 * (kauf.ko / 142 - 1)]);
  await insBild(sprung);
  await bild(s, "sprung_mein_schein");
  pruefe("Die Sprünge nach Quartalszahlen werden mit deinem eigenen Knock-out verglichen", urteile.join() === "ok,ok" && urteil(142) !== urteil(144.5) && !schief && /Dein Knock-out/.test(offen) && offen.split(urteil(142)).length === 2, `${urteile.join(" | ")} ${schief} ${offen}`);
  await s.evaluate(() => { location.hash = "#kalender"; });
  const zeile = s.locator(".termine details.klappe", { hasText: "Nvidia" });
  await zeile.locator("summary").click();
  await zeile.locator(".urteil").waitFor();
  const imKalender = (await zeile.locator(".urteil").innerText()).replaceAll("\u00a0", " ");
  pruefe("Im Kalender steht dazu dasselbe", imKalender === urteil(142), imKalender);
  await s.evaluate(() => { location.hash = "#aktie=NVDA"; });
  await s.locator(".mein-kauf").waitFor();

  // 4. Gewinn-Wächter: Er sagt immer, worauf er gerade wartet. Klingeln tut das System (tests/test_bedienung.py), auch wenn die App zu ist
  const stufe = (wort, wo = ".mein-kauf") => s.locator(`${wo} .waechter`).getByRole("button", { name: wort, exact: true }), saetze = [], soll = [];
  const merke = async (erwartet) => { await bis(async () => (await satz()) === erwartet, 3); saetze.push(await satz()); soll.push(erwartet); };
  const preis = (p) => `${p.toFixed(2).replace(".", ",")} $`, hoechst = 144.6, oben = (k) => Math.max(-1, kauf.h * (k / kauf.e - 1) - SPREAD);
  const scharf = (k, weg) => `Dein Höchststand: ${prozent(oben(k))}. Er klingelt bei etwa ${preis(k - (oben(k) * weg * kauf.e) / kauf.h)}, dann sind noch rund ${prozent(oben(k) * (1 - weg))} da.`;
  u.befehl(`hoch NVDA ${hoechst}`); // Beim Hin und Her eben war die Aktie schon so weit oben
  await merke(scharf(hoechst, 1 / 3));
  u.befehl(`hoch NVDA ${kauf.e}`);
  await neuerKurs(142.1);
  await merke(`Er passt auf, sobald du 40 % im Plus bist, also bei etwa ${preis(kursBei(0.4))}.`);
  await insBild(s.locator(".mein-kauf .waechter"));
  await bild(s, "waechter_wartet");
  await kurs(s, "NVDA", 144, (zeit += 1000)); // nur live in der App, das System hat es noch nicht gemeldet
  await merke(scharf(144, 1 / 3));
  await bild(s, "waechter_scharf");
  await stufe("Früh").click();
  await merke(scharf(144, 1 / 4));
  await stufe("Spät").click();
  await merke(scharf(144, 1 / 2));
  await stufe("Normal").click();
  await neuerKurs(143.2);
  u.befehl("hoch NVDA 144.5 geklingelt");
  await merke(`Hat schon geklingelt. Er passt wieder auf, sobald du ${Math.round(100 * (oben(144.5) + 0.2))} % im Plus bist, also bei etwa ${preis(kursBei(oben(144.5) + 0.2))}.`);
  await bild(s, "waechter_geklingelt");
  await stufe("Aus").click();
  await merke("Ausgeschaltet. Gemeldet werden nur Ziel, Stop und ein naher Knock-out.");
  pruefe("Der Gewinn-Wächter sagt in jeder Lage richtig, worauf er wartet", saetze.join("|") === soll.join("|"), saetze.map((t, i) => (t === soll[i] ? "" : `${t} statt ${soll[i]}`)).filter(Boolean).join("\n   "));
  const hinweis = s.locator(".mein-kauf .waechter", { hasText: "nur, wenn auf diesem Handy die Mitteilungen eingeschaltet sind" }), ohneHinweis = (await hinweis.count()) === 0;
  await stufe("Früh").click();
  pruefe("Sind die Mitteilungen aus, steht das dabei", ohneHinweis && (await hinweis.count()) === (art === "chromium" ? 0 : 1));

  // Die Einstellung gilt für dieses Handy, das eines Freundes bleibt, wie es ist
  const f = await handy({ push: false, standalone: true, android: true }), kennung = async (seite) => String(await seite.evaluate(() => Speicher.wert("kennung"))).slice(0, 6), [ich, freund] = [await kennung(s), await kennung(f)];
  await f.evaluate(() => { location.hash = "#mehr"; });
  await f.locator(".waechter").getByRole("button", { name: "Spät", exact: true }).click();
  const beim = await bis(async () => { const l = await u.stufen(); return l[ich] === "frueh" && l[freund] === "spaet" && l; }, 8);
  pruefe("Das System kennt die Einstellung von jedem Handy einzeln", Boolean(beim), JSON.stringify([ich, freund, await u.stufen()]));
  pruefe("Beim Freund steht, was der Wächter macht und dass er dafür Mitteilungen braucht", /Du bist gut im Plus und der Kurs dreht\?[^]*Spät: Er passt auf, sobald du 50\s% im Plus warst, und klingelt, wenn die Hälfte davon wieder weg ist/.test(await f.locator(".waechter").innerText())
    && /nur, wenn auf diesem Handy die Mitteilungen eingeschaltet sind/.test(await f.locator(".waechter").innerText()), await f.locator(".waechter").innerText());
  await s.reload();
  await s.locator(".mein-kauf .waechter").waitFor();
  const nachher = await stufe("Früh").getAttribute("aria-pressed");
  await s.evaluate(() => { location.hash = "#mehr"; });
  await s.locator("#inhalt > * > .waechter").waitFor();
  const dort = await stufe("Früh", "#inhalt").getAttribute("aria-pressed");
  await stufe("Normal", "#inhalt").click();
  const zurueck = await bis(async () => (await u.stufen())[await kennung(s)] === "normal", 8), beimFreund = (await u.stufen())[freund]; // Im Test meldet sich das Handy nach dem Neustart neu an und heißt dann anders
  pruefe("Nach dem Neustart ist sie noch da, unter „Mehr“ lässt sie sich genauso ändern", nachher === "true" && dort === "true" && zurueck && beimFreund === "spaet", `${nachher} ${dort} ${zurueck} ${beimFreund} ${ich} → ${await kennung(s)} ${JSON.stringify(await u.stufen())}`);
  await insBild(s.locator("#inhalt .waechter"));
  await bild(s, "mehr_waechter");

  // 5. Zu Trade Republic: oben auf der Seite zur Aktie, bei deinem Kauf zum Schein. Nach dem ersten Mal fragt die App einmal nach
  await s.evaluate(() => { location.hash = "#aktie=NVDA"; });
  await s.locator(".mein-kauf").waitFor();
  const link = (wo) => s.locator(`${wo} a[href*="traderepublic"]`), frage = s.locator(".handel"), wohin = (e) => e.evaluate((a) => [a.href, a.target, a.rel].join(" "));
  const tippe = async (e) => { await insBild(e); await s.waitForTimeout(250); const [neu] = await Promise.all([s.context().waitForEvent("page", { timeout: 5000 }).catch(() => null), e.click()]); await neu?.waitForURL(/traderepublic/, { timeout: 4000 }).catch(() => {}); const ort = neu?.url(); await neu?.close(); return ort; };
  const ziele = [await wohin(link(".griffe")), await wohin(link(".mein-kauf"))], adresse = (x) => `https://app.traderepublic.com/instrument/${x}`;
  pruefe("Der Knopf führt genau zur Aktie, bei deinem Kauf genau zu deinem Schein", /^US\w{10}$/.test(isin) && ziele.join() === [isin, SCHEIN].map((x) => `${adresse(x)} _blank noopener noreferrer`).join(), ziele.join());
  const erste = await tippe(link(".mein-kauf"));
  const gefragt = await frage.waitFor({ timeout: 4000 }).then(() => frage.innerText(), () => ""), kopiert = await s.evaluate(() => window.kopiert);
  pruefe("Angetippt geht Trade Republic auf, danach fragt die App einmal, ob das die App war. Die ISIN ist schon kopiert", erste === adresse(SCHEIN) && kopiert === SCHEIN && /Ging gerade die App von Trade Republic auf\?[^]*Ja[^]*Nein, nur die Website[^]*Die ISIN ist schon kopiert/.test(gefragt)
    && (await frage.count()) === 1 && (await s.locator(".griffe .handel").count()) === 0, `${erste} ${kopiert} ${gefragt}`);
  await insBild(frage);
  await bild(s, "handel_frage");
  await s.reload(); // solange niemand geantwortet hat, steht sie noch da
  await s.locator(".aktie .handel").waitFor();
  await frage.getByRole("button", { name: "Ja" }).click();
  await bis(async () => (await frage.count()) === 0);
  await s.evaluate(() => { window.kopiert = ""; });
  const zweite = await tippe(link(".griffe"));
  await s.waitForTimeout(1500);
  pruefe("Mit „Ja“ beantwortet, kommt sie nie wieder, und kopiert wird nichts mehr", zweite === adresse(isin) && (await frage.count()) === 0 && (await s.evaluate(() => window.kopiert)) === "", `${zweite} ${await frage.count()}`);
  await s.evaluate(() => { location.hash = "#mehr"; });
  const wahl = s.locator(".karte", { hasText: "Knopf zu Trade Republic" });
  await wahl.getByRole("button", { name: "ISIN kopieren" }).click();
  await wahl.locator("[aria-pressed=true]", { hasText: "ISIN kopieren" }).waitFor();
  await insBild(wahl);
  await bild(s, "mehr_handel");
  await s.reload();
  await wahl.locator("[aria-pressed=true]", { hasText: "ISIN kopieren" }).waitFor();
  await s.evaluate(() => { location.hash = "#aktie=NVDA"; });
  await s.locator(".mein-kauf").getByRole("button", { name: "ISIN kopieren" }).click();
  const hinweisDa = await s.locator("#hinweis", { hasText: "ISIN kopiert. Füge sie in Trade Republic in die Suche ein." }).waitFor().then(() => true, () => false), vomSchein = await s.evaluate(() => window.kopiert);
  await s.locator(".griffe").getByRole("button", { name: "ISIN kopieren" }).click();
  pruefe("Unter „Mehr“ auf „ISIN kopieren“ gestellt: Der Knopf kopiert, was dazugehört, auch nach einem Neustart", hinweisDa && vomSchein === SCHEIN && (await s.evaluate(() => window.kopiert)) === isin && (await link("#inhalt").count()) === 0, `${hinweisDa} ${vomSchein}`);
  await s.evaluate(() => { location.hash = "#mehr"; });
  await wahl.getByRole("button", { name: "Direkt öffnen" }).click();
  const signal = await s.evaluate(async () => (await Speicher.alle()).find((m) => m.a === "kauf")), dazu = await s.evaluate(async (x) => (await Speicher.wert("kalender")).i[x], signal.s);
  await s.evaluate((i) => { location.hash = "#m=" + i; }, signal.i);
  await link("#inhalt").waitFor();
  pruefe("Auch unter einem Kaufsignal geht es direkt zur Aktie", (await wohin(link("#inhalt"))).startsWith(adresse(dazu)) && /^US\w{10}$/.test(dazu) && dazu !== isin, await wohin(link("#inhalt")));
  await insBild(link("#inhalt"));
  await bild(s, "signal_handel");
  await f.evaluate(() => { location.hash = "#aktie=NVDA"; });
  await tippeBei(f);
  pruefe("Beim Freund fragt die App selbst nach, und mit „Nein“ kopiert der Knopf ab dann die ISIN", await f.locator(".handel").getByRole("button", { name: "Nein, nur die Website" }).click().then(() => f.locator(".griffe").getByRole("button", { name: "ISIN kopieren" }).waitFor()).then(() => true, () => false)
    && !(await f.locator(".handel").count()) && !(await f.locator(".mein-kauf").count()));

  // 6. Kleine Handys und große Schrift
  const zuBreit = [];
  for (const [breite, schrift] of [[320, 17], [360, 17], [375, 21]]) {
    await s.setViewportSize({ width: breite, height: 667 });
    await s.evaluate((px) => { document.documentElement.style.fontSize = px + "px"; }, schrift);
    for (const [ort, da] of [["aktie=NVDA", ".mein-kauf"], ["aktie=AVGO", ".wenn .beispiel"], ["mehr", ".waechter"], ["m=" + signal.i, "a[href*=traderepublic]"]]) {
      await s.evaluate((x) => { location.hash = "#" + x; }, ort);
      await s.locator("#inhalt " + da).first().waitFor();
      if (ort === "aktie=AVGO") await knopf("150x").click(); // „+0,25 %“ sind die längsten Wörter auf den Knöpfen
      const eng = await s.evaluate((breite) => [...(document.documentElement.scrollWidth > breite ? ["Seite breiter als das Handy"] : []),
        ...[...document.querySelectorAll("#inhalt *")].filter((e) => { const r = e.getBoundingClientRect(); return r.width && (r.right > breite + 1 || r.left < -1) && !e.closest(".licht"); }).map((e) => `${e.getAttribute("class") || e.tagName} ragt heraus`),
        ...[...document.querySelectorAll(".wenn *, .waechter *, .handel *, .griffe *, .knoepfe *, .takte button")].filter((e) => e.clientWidth && e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== "inline" && !e.matches(".beispiel, .striche")).map((e) => `${e.className || e.tagName} „${e.textContent.slice(0, 24)}“ abgeschnitten`),
        ...[...document.querySelectorAll(".wenn .takte button, .waechter .takte button")].filter((e) => { const r = document.createRange(); r.selectNodeContents(e); return r.getClientRects().length > 1; }).map((e) => `„${e.textContent}“ bricht um`),
        ...[...document.querySelectorAll(".striche span")].flatMap((e, i, alle) => alle.slice(i + 1).filter((a) => { const [p, q] = [e, a].map((x) => x.getBoundingClientRect()); return p.right > q.left - 5 && q.right > p.left - 5; }).map((a) => `„${e.textContent}“ klebt an „${a.textContent}“`)),
        ...[...document.querySelectorAll(".striche u + span")].filter((e) => { // jedes Wort mitten unter seinem Strich, am Rand so weit daneben wie nötig
          const [p, q, r] = [e, e.previousElementSibling, e.closest(".schieber")].map((x) => x.getBoundingClientRect()), daneben = (p.left + p.right - q.left - q.right) / 2;
          return Math.abs(daneben) > 1.5 && !(daneben > 0 ? Math.abs(p.left - r.left) < 2 : Math.abs(p.right - r.right) < 2);
        }).map((e) => `„${e.textContent}“ steht nicht bei seinem Strich`)], breite);
      if (eng.length) zuBreit.push(`${breite}/${schrift} ${ort.slice(0, 10)}: ${eng.slice(0, 6).join(", ")}`);
      await insBild(s.locator({ "aktie=NVDA": ".mein-kauf .waechter", "aktie=AVGO": ".wenn", mehr: ".waechter" }[ort] || "#inhalt .knoepfe").first());
      await bild(s, `kauf_schmal_${breite}_${schrift}_${ort.slice(0, 2)}${ort.slice(6, 8)}`);
    }
  }
  pruefe("Passt auf kleine Handys, auch mit großer Schrift", !zuBreit.length, zuBreit.join("\n   "));
  await probe.schluss();

  /** Auf einem zweiten Handy auf den Knopf zu Trade Republic tippen */
  async function tippeBei(seite) {
    const e = seite.locator(".griffe a[href*=traderepublic]");
    await e.waitFor();
    await seite.waitForTimeout(400);
    const [neu] = await Promise.all([seite.context().waitForEvent("page", { timeout: 5000 }).catch(() => null), e.click()]);
    await neu?.close();
    await seite.locator(".handel").waitFor();
  }
})().catch(async (e) => {
  console.error("ABBRUCH", e);
  await abbruch();
  process.exit(2);
});
