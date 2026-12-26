// Zahlen-Abend: Kommen heute nach Börsenschluss noch Quartalszahlen, steht das oben auf der Startseite. Danach steht da, was die Aktie daraus macht.
// Ohne Internet (tests/app_umgebung.py), Zahlen und Kurse sind ausgedacht.
//
//   node tests/app_abend.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau, kurs } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const glatt = (t) => t.replaceAll("\u00a0", " ").replaceAll("−", "-").replace(/\s+/g, " ").trim();

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 8) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 50))) { const x = await tun(); if (x) return x; } return null; };
  const s = await seite("dark", { standalone: true, push: false });
  await s.goto(u.adresse + "#code=" + u.code);
  await s.getByRole("button", { name: /Später|Los geht/ }).click();
  await s.locator(".trade").first().waitFor();
  const satz = async () => glatt(await s.locator("h1.satz").innerText()), steht = (soll) => bis(async () => (await satz()) === soll);
  const licht = () => s.evaluate(() => [document.body.dataset.licht, document.querySelector("#inhalt .licht")?.innerText.trim() || ""].join(" ")).then(glatt);

  // 1. Es kommt noch etwas
  u.befehl("zahlen DIS ?");
  pruefe("Nach Börsenschluss steht oben, wessen Zahlen heute noch kommen", await steht("Heute Abend kommen noch die Zahlen von Walt Disney."), await satz());
  pruefe("Dazu der Kurs dieser Aktie", /104,30 \$/.test(await licht()), await licht());
  await bild(s, "abend_wartet");

  // 2. Die Zahlen sind da, der Kurs läuft live mit
  u.befehl("kurs DIS 98.9");
  u.befehl("zahlen DIS gut");
  pruefe("Gute Zahlen, und die Aktie fällt trotzdem", (await steht("Walt Disney fällt nach guten Zahlen um 5,2 %.")) && /^runter 98,90 \$/.test(await licht()), `${await satz()} ${await licht()}`);
  await bild(s, "abend_da");
  await kurs(s, "DIS", 108.5, 1000);
  pruefe("Der Satz geht mit dem Live-Kurs mit", await steht("Walt Disney steigt nach guten Zahlen um 4,0 %."), await satz());
  await kurs(s, "DIS", 104.6, 2000);
  pruefe("Bewegt sich kaum etwas, steht das da", await steht("Walt Disney bewegt sich nach guten Zahlen kaum."), await satz());

  // 3. Alle Fälle
  const faelle = await s.evaluate(async () => {
    const { satz, zahlenAbend } = await import("./satz.js"), namen = { DIS: "Walt Disney", META: "Meta", TSLA: "Tesla", MSFT: "Microsoft" };
    const text = (za, kurse, { ph = "nach", phase = ph, vonHeute = true, signale = [], eigene = [], e = [] } = {}) => {
      const stand = { za, ph, l: "US-Börse öffnet am Mo um 15:30", t: Date.now() / 1000, e, w: [] };
      return satz({ phase, stand, eigene, signale, abend: zahlenAbend(stand, vonHeute), aktie: "", name: (x) => namen[x], kurs: (x) => (kurse[x] ? { kurs: kurse[x], v: 0.1, live: 1 } : null), rendite: () => 0.1, heute: "Fr", vonHeute, wann: () => "21:40", zeiten: "" })
        .zeilen.map((z) => z.map((x) => x.dick || x).join("")).join(" ");
    };
    const kauf = { s: "META", n: "Meta", r: "LONG", e: 100, st: 90, z: 120, ko: 80, k: 105, b: 50, w: "$" };
    return [
      text([["META", 100, "?"], ["TSLA", 100, "?"]], {}), text([["META", 100, "?"], ["TSLA", 100, "?"], ["MSFT", 100, "?"]], {}),
      text([["META", 100, "schlecht"]], { META: 93 }), text([["META", 100, "gemischt"]], { META: 93 }), text([["META", 100, "erwartet"]], { META: 103 }), text([["META", 100, ""]], { META: 103 }),
      text([["MSFT", 100, "?"], ["META", 100, "gut"], ["TSLA", 100, "schlecht"]], { META: 104, TSLA: 94 }), text([["MSFT", 100, "?"], ["TSLA", 100, "?"], ["META", 100, "gut"]], { META: 104 }),
      text([["META", 100, "gut"]], {}), // ohne neuen Kurs
      text([["META", 100, "gut"]], { META: 104 }, { signale: [kauf] }), text([["META", 100, "gut"]], { META: 104 }, { eigene: [kauf] }),
      text([["META", 100, "gut"]], { META: 104 }, { phase: "zu" }), text([["META", 100, "?"]], { META: 100 }, { phase: "zu" }), text([["META", 100, "gut"]], { META: 104 }, { phase: "stumm" }),
      text([["META", 100, "gut"]], { META: 104 }, { vonHeute: false }), text([["META", 100, "?"]], {}, { ph: "offen" })];
  });
  const soll = ["Heute Abend kommen noch die Zahlen von Meta und Tesla.", "Heute Abend kommen noch die Zahlen von 3 Firmen.",
    "Meta fällt nach schlechten Zahlen um 7,0 %.", "Meta fällt nach gemischten Zahlen um 7,0 %.", "Meta steigt nach den Zahlen um 3,0 %.", "Meta steigt nach den Zahlen um 3,0 %.",
    "Nach den Zahlen: Meta +4,0 % Tesla -6,0 % Microsoft kommt noch.", "Meta steigt nach guten Zahlen um 4,0 %. Microsoft und Tesla kommen noch.",
    "Meta bewegt sich nach guten Zahlen kaum.",
    "Meta steigt nach guten Zahlen um 4,0 %.", "Meta läuft gut. Du liegst 5,00 € im Plus, bis zum Ziel fehlen 16,00 $.",
    "Meta steigt nach guten Zahlen um 4,0 %.", "Die US-Börse ist zu. Sie öffnet am Montag um 15:30.", "Das System meldet sich gerade nicht. Letzter Stand 21:40.",
    "Die US-Börse ist zu. Sie öffnet am Montag um 15:30.", "Gerade kein Kaufsignal."];
  const falsch = faelle.map((f, i) => (glatt(f) === soll[i] ? "" : `${glatt(f)} statt ${soll[i]}`)).filter(Boolean);
  pruefe("Alle Fälle: noch nichts, gut, schlecht, gemischt, mehrere Firmen, eigener Kauf, Feierabend", faelle.length === soll.length && !falsch.length, falsch.join("\n   "));

  // 4. Mehrere Firmen, lesbar auf jedem Handy
  u.befehl("kurs META 602.6");
  u.befehl("zahlen DIS gut META schlecht MSFT ?");
  pruefe("Mehrere Firmen stehen untereinander, was noch fehlt, darunter", await steht("Nach den Zahlen: Walt Disney +0,3 % Meta -6,0 % Microsoft kommt noch."), await satz());
  const eng = [];
  for (const [breite, schrift] of [[320, 100], [320, 130], [375, 170], [440, 100]]) {
    await s.setViewportSize({ width: breite, height: 900 });
    await s.evaluate((p) => { document.documentElement.style.fontSize = p === 100 ? "" : `${p}%`; }, schrift);
    const messen = () => s.evaluate(() => { const h = document.querySelector("h1.satz"); return [document.scrollingElement.scrollWidth, h.scrollWidth - h.clientWidth]; });
    await s.waitForTimeout(250);
    await bis(async () => { const [seite, satz] = await messen(); return seite <= breite && satz <= 1; }, 4); // eingepasst wird im nächsten Bild, und das kann auf einem langsamen Rechner dauern
    const [raus, abgeschnitten] = await messen();
    if (raus > breite || abgeschnitten > 1) eng.push(`${breite} px, ${schrift} %: Seite ${raus} px, Satz ${abgeschnitten} px zu breit`);
  }
  pruefe("Passt auf schmale Handys und zu großer Schrift", !eng.length, eng.join("\n   "));
  await s.evaluate(() => { document.documentElement.style.fontSize = ""; });
  await s.setViewportSize({ width: 440, height: 956 });
  await bild(s, "abend_mehrere");

  // 5. Nach Mitternacht schläft das System: Der letzte Stand bleibt stehen, solange er von heute ist
  u.befehl("zahlen DIS gut");
  await steht("Walt Disney bewegt sich nach guten Zahlen kaum.");
  u.befehl("feierabend");
  await bis(() => s.evaluate(async () => (await Speicher.wert("stand")).aus === 1));
  await s.reload();
  pruefe("Schläft das System, bleibt das Ergebnis des Abends stehen", await steht("Walt Disney fällt nach guten Zahlen um 5,2 %."), await satz());
  u.befehl("zahlen weg");
  pruefe("Am nächsten Tag ist alles wie sonst", Boolean(await bis(async () => !/Zahlen/.test(await satz()))), await satz());

  // 6. Im Kalender steht, was an dem Abend passiert
  await s.evaluate(() => { location.hash = "#kalender"; });
  const klappen = s.locator("details.klappe"), inhalt = async (firma) => { const k = klappen.filter({ hasText: firma }).first(); await k.locator("summary").click(); await k.locator(".urteil").waitFor(); return glatt(await k.innerText()); };
  await klappen.first().waitFor();
  const wach = /An dem Abend bleibt das System bis kurz vor Mitternacht wach und schreibt dir, ob die Zahlen gut oder schlecht sind\./;
  const nvidia = await inhalt("Nvidia"), tesla = await inhalt("Tesla");
  pruefe("Kalender: Bei Zahlen nach Börsenschluss steht es dabei, sonst nicht", wach.test(nvidia) && /im Schnitt um/.test(tesla) && !wach.test(tesla), `${nvidia}\n   ${tesla}`);
  await probe.schluss();
})().catch(async (e) => {
  console.log("❌ Abbruch: " + (e.stack || e));
  await abbruch();
  process.exit(1);
});
