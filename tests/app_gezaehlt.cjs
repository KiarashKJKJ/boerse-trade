// Aus alten Kursen gezählt: die Börsen-Uhr und „Was kommt nach so einem Start?“. Passen Zeichnung, Sätze und Regler zu den Zahlen vom System?
// Ohne Internet (tests/app_umgebung.py), alle Zahlen sind ausgedacht (gezaehlt() dort).
//
//   node tests/app_gezaehlt.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau, sekundenBis, vorstellen } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const glatt = (t) => t.replaceAll("\u00a0", " ").replaceAll("−", "-").replace(/\s*\n+\s*/g, " | ").trim();
const komma = (x) => new Intl.NumberFormat("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(x);

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 8) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 50))) { const x = await tun(); if (x) return x; } return null; };
  const s = await seite("dark", { standalone: true, push: false });
  const vor = sekundenBis(17, 10), auf = Date.now() / 1000 + vor - 6000; // Im Test ist es 17:10 Uhr, die Börse hat seit 15:30 Uhr offen
  await vorstellen(s, vor);
  u.befehl(`uhr ${vor}`);
  u.befehl("boersenstart -6000");
  await s.goto(u.adresse + "#code=" + u.code);
  await s.getByRole("button", { name: /Später|Los geht/ }).click();
  await bis(() => s.evaluate(async (t) => Math.abs((await Speicher.wert("stand"))?.bz[0] - t) < 5 && (await Speicher.wert("statistik")), auf));
  const daten = await s.evaluate(() => Speicher.wert("statistik")), { uh, st } = daten.aktien.NVDA, hebel = (await s.evaluate(() => Speicher.wert("stand"))).w.find((w) => w.s === "NVDA").x || 75;
  const inhalt = s.locator("#inhalt"), text = async (e = inhalt) => glatt(await e.innerText()), hin = (ort) => s.evaluate((o) => { location.hash = o; }, ort);

  // 1. Die Börsen-Uhr
  await hin("#aktie=NVDA");
  const uhrkarte = inhalt.locator(".uhrkarte");
  await uhrkarte.waitFor();
  pruefe("Auf der Seite einer Aktie: wann sie am wildesten ist und wie es gerade zugeht", (await text(uhrkarte)) === `Börsen-Uhr für Nvidia | Am wildesten von 15:30 bis 16:30 Uhr | Gerade geht es normal zu: meist bis zu ${komma(uh[14][0] / 100)} % in einer halben Stunde.`, await text(uhrkarte));
  await uhrkarte.click();
  const blatt = inhalt.locator(".uhrseite"), karte = inhalt.locator("section.karte"), wort = () => text(karte);
  await blatt.waitFor();
  pruefe("Ein Tipp darauf öffnet die große Uhr", (await s.evaluate(() => location.hash)) === "#uhr=NVDA" && (await text(blatt)).startsWith("Börsen-Uhr | Nvidia ist von 15:30 bis 16:30 Uhr am wildesten | Am ruhigsten ist es im Handel von 18:30 bis 20:00 Uhr. |"), await text(blatt));
  /** Strahlen und Zeiger, wie sie auf dem Bildschirm liegen: [Winkel wie auf einer Uhr, Länge] */
  const gezeichnet = () => blatt.locator("svg").evaluate((bild) => {
    const f = bild.getBoundingClientRect(), mitte = [f.left + f.width / 2, f.top + f.height / 2];
    const messen = (e) => { const r = e.getBBox(), p = new DOMPoint(r.x + r.width / 2, r.y).matrixTransform(e.getScreenCTM()); return [((Math.atan2(p.x - mitte[0], mitte[1] - p.y) * 180) / Math.PI + 360) % 360, r.height].map((x) => Math.round(x * 10) / 10); };
    const zeiger = bild.querySelector(".stundenzeiger");
    return { strahlen: [...bild.querySelectorAll(".strahlen rect")].map(messen), zeiger: getComputedStyle(zeiger).display === "none" ? null : messen(zeiger.firstChild)[0] };
  });
  const { strahlen, zeiger } = await gezeichnet(), max = Math.max(...uh.map(([x]) => x));
  const schief = uh.map(([x], i) => [i, (30 * (10 + (i + 0.5) / 2)) % 360, Math.max(9.5, (40 * x) / max)]).filter(([i, winkel, lang]) => Math.abs(strahlen[i][0] - winkel) > 0.6 || Math.abs(strahlen[i][1] - lang) > 0.3);
  pruefe("24 Strahlen, jeder an seiner Uhrzeit und so lang wie die Bewegung", strahlen.length === 24 && !schief.length, JSON.stringify([schief, strahlen]));
  pruefe("Der Zeiger steht auf 17:10 Uhr", zeiger !== null && Math.abs(zeiger - ((30 * (17 + 10 / 60)) % 360)) < 1, String(zeiger));
  pruefe("Zuerst steht da, wie es jetzt ist", (await wort()).startsWith(`17:00 bis 17:30 Uhr | jetzt, normal | An einem normalen Tag läuft Nvidia in dieser halben Stunde bis zu ${komma(uh[14][0] / 100)} % weg, rauf oder runter. An jedem zehnten Tag sind es mehr als ${komma(uh[14][1] / 100)} %.`), await wort());
  await bild(s, "uhr");
  const flaeche = await blatt.locator("svg").boundingBox(), w = ((30 * 21.25) % 360) * (Math.PI / 180);
  await s.touchscreen.tap(flaeche.x + flaeche.width * (0.5 + 0.38 * Math.sin(w)), flaeche.y + flaeche.height * (0.5 - 0.38 * Math.cos(w)));
  pruefe("Auf 21 Uhr getippt: Die halbe Stunde dort wird erklärt", Boolean(await bis(async () => (await wort()).startsWith("21:00 bis 21:30 Uhr |"))) && (await s.getByLabel("Halbe Stunde wählen").inputValue()) === "22" && (await blatt.locator(".gewaehlt").count()) === 1, await wort());
  const stellen = (e, wert) => e.evaluate((r, x) => { r.value = x; r.dispatchEvent(new Event("input", { bubbles: true })); }, wert);
  await stellen(s.getByLabel("Halbe Stunde wählen"), 11);
  const anteil = (uh[11][0] / 1e4) * hebel, folge = anteil >= 0.95 ? `Bei einem Schein mit ${hebel}x reicht das, um ihn ganz wertlos zu machen` : `Bei einem Schein mit ${hebel}x sind das ${Math.round(100 * anteil)} % deines Einsatzes, rauf oder runter.`;
  pruefe("Mit dem Regler auf die wildeste Zeit: was das für einen Schein heißt", (await wort()).startsWith("15:30 bis 16:00 Uhr | am wildesten |") && (await wort()).includes(folge), `${folge}: ${await wort()}`);
  await inhalt.locator("details summary").click();
  const zeilen = await inhalt.locator("details tbody tr").allInnerTexts();
  pruefe("Alle Uhrzeiten auch als Tabelle", zeilen.length === 24 && uh.every(([a, b], i) => glatt(zeilen[i]).replace(/\s+/g, " ") === `${10 + Math.floor(i / 2)}:${i % 2 ? "30" : "00"} Uhr ${komma(a / 100)} % ${komma(b / 100)} %`), zeilen.slice(0, 3).join(" | "));
  await inhalt.getByRole("button", { name: "Tesla" }).click();
  pruefe("Eine andere Aktie wählen", Boolean(await bis(async () => /^Tesla ist von 15:30 bis 16:30 Uhr am wildesten$/.test(await text(blatt.locator("h1"))))) && (await s.evaluate(() => location.hash)) === "#uhr=TSLA", await text(blatt.locator("h1")));
  await inhalt.getByRole("button", { name: "Walt Disney" }).click();
  await stellen(s.getByLabel("Halbe Stunde wählen"), 0);
  const frueh = [await wort(), glatt(await inhalt.locator("details tbody tr").first().innerText()).replace(/\s+/g, " "), (await gezeichnet()).strahlen.length, await s.evaluate(async () => {
    const { Boersenuhr } = await import("./boersenuhr.js"), uh = Array.from({ length: 24 }, (_, i) => (i < 11 ? [0, 0] : [50, 90]));
    uh[14] = [0, 0]; // im Test ist es 17:10 Uhr
    return new Boersenuhr({ zu: () => ({ uh }), name: () => "Disney", schein: () => ({ h: 75 }), heute: () => true }).karte("DIS").querySelector("p").textContent;
  })];
  pruefe("Wird eine Aktie morgens kaum gehandelt, steht das da statt einer Null", frueh.join(" ~ ") === "10:00 bis 10:30 Uhr | kaum Handel | So früh wird Walt Disney in den USA kaum gehandelt. Für diese halbe Stunde gibt es deshalb zu wenige Kurse. ~ 10:00 Uhr – – ~ 24 ~ Gerade wird Disney noch kaum gehandelt.", frueh.join(" ~ "));
  await bild(s, "uhr_frueh");
  const module = await s.evaluate(async () => {
    const { ersteStunde, geradeNr, beginn } = await import("./boersenuhr.js"), t = (x) => Date.parse(x);
    return [ersteStunde(t("2027-01-13T12:00:00Z")), ersteStunde(t("2027-03-15T12:00:00Z")), ersteStunde(t("2027-07-01T12:00:00Z")), beginn(11, 9), geradeNr(10, t("2027-01-13T14:30:00Z")), geradeNr(10, t("2027-01-13T21:00:00Z")), geradeNr(10, t("2027-01-13T08:59:00Z"))].join();
  });
  pruefe("In den Wochen zwischen den Zeitumstellungen beginnt alles eine Stunde früher", module === "10,9,10,14:30,11,-1,-1", module);

  // 2. Was kommt nach so einem Start?
  const zaehlung = (stufe) => (stufe ? st[stufe < 0 ? "u" : "o"][Math.abs(stufe) - 1] : st.n);
  await hin("#aktie=NVDA");
  const startkarte = inhalt.locator('a[href="#starts=NVDA"]').first();
  await startkarte.waitFor();
  const lage = (await s.evaluate(() => Speicher.wert("stand"))).w.find((x) => x.s === "NVDA"), sprung = 100 * ((lage.o * (1 + lage.v)) / lage.k - 1);
  const nah = daten.stufen.reduce((a, x, i) => (Math.abs(Math.log(x / Math.abs(sprung))) < Math.abs(Math.log(daten.stufen[a] / Math.abs(sprung))) ? i : a), 0) + 1, heute = Math.abs(sprung) < 0.35 ? 0 : Math.sign(sprung) * nah, z = zaehlung(heute);
  const ging = (x, stufe) => `Nach ${x[0]} solchen Starts ging es bis zum Abend ${x[1]}-mal ${stufe < 0 ? "wieder hoch" : stufe > 0 ? "noch weiter hoch" : "hoch"}`;
  pruefe("Auf der Seite einer Aktie: so ist sie heute gestartet, und so ging es sonst weiter", (await text(startkarte)) === `Nvidia ist heute ${komma(Math.abs(sprung))} % ${sprung < 0 ? "tiefer" : "höher"} gestartet | ${ging(z, heute)}.`, `${sprung}: ${await text(startkarte)}`);
  await startkarte.click();
  const kopf = inhalt.locator(".starts");
  await kopf.waitFor();
  const pfeile = async () => { const e = kopf.locator(".pfeile i"); return [await e.count(), await kopf.locator(".pfeile i.hoch").count()].join(); };
  pruefe("Die Seite dazu: ein Pfeil je Start", (await text(kopf.locator("h1"))) === ging(z, heute) && (await pfeile()) === `${z[0]},${z[1]}`, `${await text(kopf)} ${await pfeile()}`);
  const alle = st.a, normal = Math.round((z[0] * alle[1]) / alle[0]);
  pruefe("Und der ehrliche Vergleich mit ganz normalen Tagen", (await text(inhalt.locator(".rat"))).startsWith(`An ganz normalen Tagen geht es ${normal} von ${z[0]} Mal hoch. |`), await text(inhalt.locator(".rat")));
  await bild(s, "start");
  const regler = s.getByLabel("Womit startet die Aktie?"), moeglich = [...daten.stufen.map((_, i) => -i - 1).reverse(), 0, ...daten.stufen.map((_, i) => i + 1)].filter((i) => zaehlung(i)), drei = -daten.stufen.indexOf(3) - 1;
  await stellen(regler, moeglich.indexOf(drei));
  pruefe("Mit dem Regler auf 3 % tiefer", (await text(kopf)).startsWith(`Was kommt nach so einem Start? | ${ging(zaehlung(drei), drei)} | Angenommen, Nvidia startet 3 % tiefer als am Tag davor.`) && (await pfeile()) === zaehlung(drei).slice(0, 2).join(), await text(kopf));
  await regler.evaluate((e) => e.closest(".karte").scrollIntoView({ block: "center" }));
  await s.waitForTimeout(100);
  const bahn = await regler.boundingBox();
  await s.mouse.click(bahn.x + bahn.width - 3, bahn.y + bahn.height / 2);
  pruefe("Ganz nach rechts getippt: der höchste Start, zu dem es genug Fälle gibt", (await text(kopf.locator("h1"))) === ging(zaehlung(moeglich.at(-1)), 1), await text(kopf.locator("h1")));
  await inhalt.getByRole("button", { name: "150x" }).click();
  const [long, short] = [7, 8].map((i) => zaehlung(moeglich.at(-1))[i][daten.hebel.indexOf(150)]), n = zaehlung(moeglich.at(-1))[0], scheine = await inhalt.locator(".anteile > div").evaluateAll((e) => e.map((x) => [x.innerText, parseFloat(x.querySelector(".anteil i").style.width)]));
  pruefe("Mit 150x: So oft war der Schein bis zum Abend wertlos, der Balken passt dazu", [["Long", long], ["Short", short]].every(([was, weg], i) => glatt(scheine[i][0]).replaceAll(" | ", " ").startsWith(`${was} 150x ${weg} von ${n}`) && Math.abs(scheine[i][1] - (100 * weg) / n) < 0.1), JSON.stringify([long, short, n, scheine]));
  await inhalt.getByRole("button", { name: "Zurück", exact: true }).last().click();
  pruefe("„Zurück“ führt wieder zum Start von heute", (await text(kopf.locator("h1"))) === ging(z, heute), await text(kopf.locator("h1")));
  const urteile = await s.evaluate(async () => { const { vergleich } = await import("./starts.js"); return [26, 31, 36, 20, 15].map((hoch) => vergleich({ n: 50, hoch }, { n: 1000, hoch: 520 })[1]); });
  pruefe("Kleine Unterschiede heißen auch so", /praktisch dasselbe/.test(urteile[0]) && /etwas öfter\. Das kann aber auch Zufall sein/.test(urteile[1]) && /deutlich öfter\. Sicher ist es trotzdem nicht/.test(urteile[2]) && /etwas seltener/.test(urteile[3]) && /deutlich seltener/.test(urteile[4]), urteile.join(" | "));

  // 3. Vor dem Start
  u.befehl("boersenstart 600");
  await hin("#aktie=NVDA");
  const vorher = await bis(async () => /^Nvidia würde gerade \d+,\d % (?:tiefer|höher) starten \|/.test(await text(startkarte).catch(() => "")));
  pruefe("Vor dem Börsenstart: womit sie gerade starten würde", Boolean(vorher), await text(startkarte).catch(String));

  // 4. Yahoo hatte keine 5-Minuten-Kerzen: Dann gibt es keine Uhr, aber die Starts
  u.befehl("statistik ohne uhr");
  await hin("#uhr=NVDA");
  pruefe("Gibt es zur Uhr keine Zahlen, steht da, wann sie kommen", Boolean(await bis(async () => /Die Zahlen dazu sind noch nicht da\. \| Das System rechnet sie jeden Sonntag aus alten Kursen aus/.test(await text()))), await text());
  await hin("#aktie=NVDA");
  await startkarte.waitFor();
  pruefe("Auf der Seite einer Aktie fehlt dann nur die Uhr", (await uhrkarte.count()) === 0);
  u.befehl("statistik neu");
  pruefe("Mit der nächsten Rechnung ist sie wieder da, ohne neu zu laden", Boolean(await bis(async () => (await uhrkarte.count()) === 1)));

  // 5. Am Wochenende: der letzte Start, ohne Zeiger
  u.befehl("wochenende");
  await bis(() => s.evaluate(async () => (await Speicher.wert("stand"))?.aus === 1));
  const war = await bis(async () => /^Nvidia ist (?:gestern|am (?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag)) \d+,\d % (?:tiefer|höher) gestartet \|/.test(await text(startkarte).catch(() => "")));
  pruefe("Am Wochenende steht da der letzte Start", Boolean(war), await text(startkarte).catch(String));
  await hin("#uhr=NVDA");
  await blatt.waitFor();
  const amWochenende = await gezeichnet();
  pruefe("Und die Uhr hat keinen Zeiger, sie zeigt die wildeste Zeit", amWochenende.zeiger === null && (await wort()).startsWith("15:30 bis 16:00 Uhr | am wildesten |"), `${amWochenende.zeiger} ${await wort()}`);

  // 6. Schmales Handy mit großer Schrift
  await s.setViewportSize({ width: 320, height: 700 });
  await s.evaluate(() => { document.documentElement.style.fontSize = "27px"; });
  const zuBreit = () => inhalt.evaluate((k) => [...k.querySelectorAll("*")].filter((e) => { const r = e.getBoundingClientRect(); return r.width && (r.right > innerWidth + 1 || r.left < -1) && !e.closest(".filter, .aktienwahl"); }).map((e) => `${e.tagName}.${e.className}`).slice(0, 5).join(", "));
  await s.waitForTimeout(400);
  const uhrBreit = await zuBreit();
  await bild(s, "uhr_gross");
  await hin("#starts=NVDA");
  await kopf.waitFor();
  await s.waitForTimeout(400);
  const startBreit = await zuBreit();
  await bild(s, "start_gross");
  pruefe("Schmales Handy mit großer Schrift: Nichts ragt heraus", !uhrBreit && !startBreit, `Uhr: ${uhrBreit} · Starts: ${startBreit}`);

  // 7. Ein neues Handy, auf dem noch kein Stand ankam: Die Zahlen liegen trotzdem bereit, die Namen stehen im Kalender
  u.befehl("niemand da");
  await s.evaluate(() => Speicher.setze("stand", null));
  await s.reload();
  await hin("#uhr=NVDA");
  await blatt.waitFor();
  const neuesHandy = [await text(blatt.locator("h1")), await inhalt.getByRole("button", { name: "Apple", exact: true }).count(), await s.evaluate(() => Speicher.wert("stand"))];
  await inhalt.getByRole("button", { name: "Apple", exact: true }).click();
  neuesHandy.push(await bis(async () => /^Apple ist von/.test(await text(blatt.locator("h1")))));
  await hin("#starts=NVDA");
  await kopf.waitFor();
  neuesHandy.push(await text(kopf.locator("h1")));
  pruefe("Auch ohne Stand vom System sind beide Seiten da", neuesHandy[0] === "Nvidia ist von 15:30 bis 16:30 Uhr am wildesten" && neuesHandy[1] === 1 && neuesHandy[2] === null && neuesHandy[3] && neuesHandy[4] === ging(st.n, 0), JSON.stringify(neuesHandy));
  await probe.schluss();
})().catch(async (e) => {
  console.error(e);
  await abbruch();
  process.exit(1);
});
