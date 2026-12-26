// „Warum bewegt sich die Aktie?“: Liegt es an ihr, an ihrer Gruppe oder am ganzen Markt? Stimmen die Balken, und steht nur eine Nachricht dabei, die dazu
// passt? Ohne Internet (tests/app_umgebung.py), Kurse und Schlagzeilen sind ausgedacht.
//
//   node tests/app_warum.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau, kurs } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const glatt = (t) => t.replaceAll("\u00a0", " ").replaceAll("−", "-").replace(/\s*\n+\s*/g, " | ").trim();
const j = Math.floor(Date.now() / 1000), uhr = (t) => new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit" }).format(t * 1000);

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 10) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 40))) { const x = await tun(); if (x) return x; } return null; };
  /** Das weiß das System zur Aktie (Aufbau: signal_system/warum.py) */
  const grund = (s, g, dazu) => u.befehl(`grund ${s} ${JSON.stringify({ g, t0: j - 70000, n: 0, m: -0.004, z: [j - 3600, j - 3000], b: 0.7 * g, a: "sprung", mz: -0.0012, s: null, u: null, e: [-0.009, -0.012, j - 7200], ...dazu })}`);
  const zoelle = ["Chip stocks slide as Trump threatens new semiconductor tariffs", "CNBC", j - 3650, "https://example.com/zoelle", "Zölle", 1, ""];
  const verbot = ['Nvidia falls as US weighs <img src="x" onerror="window.boese=1"> new curbs', "Reuters", j - 3700, "https://example.com/verbot", "Exportregeln und Verbote", 1, "NVDA"];
  grund("NVDA", -0.021, { s: verbot, u: null });
  grund("AVGO", -0.021, { s: null, u: zoelle, r: ["Chip-Aktien", [["NVDA", -0.019], ["AMD", -0.018], ["MU", -0.031]]] });
  grund("TSLA", 0.034, { u: zoelle, a: "verteilt" }); // Es liegt an Tesla selbst: Dann erklärt die Meldung zu den Zöllen nichts
  grund("META", -0.012, { u: ["US stocks tumble after hot inflation report", "Reuters", j - 3700, "javascript:alert(1)", "Inflation höher als erwartet", 0, ""], mz: null });
  grund("DIS", 0.001, { s: zoelle });

  const s = await seite("dark", { standalone: true, push: false });
  await s.goto(u.adresse + "#code=" + u.code);
  await s.getByRole("button", { name: /Später|Los geht/ }).click();
  await s.locator(".stimmungskarte").waitFor();
  u.befehl("boersenstart -7200 alle");
  await bis(() => s.evaluate(async () => (await Speicher.wert("stand"))?.w.length === 16 && (await Speicher.wert("statistik"))));
  const karte = s.locator("#inhalt .warum"), text = async () => glatt(await karte.innerText().catch(() => ""));
  let nr = 0;
  /** Kurse so setzen, dass die Aktien heute genau so weit im Plus oder Minus sind. */
  const setzen = async (werte) => {
    const stand = await s.evaluate(() => Speicher.wert("stand"));
    for (const [x, v] of Object.entries(werte)) {
      const w = stand.w.find((y) => y.s === x), i = stand.i.find((y) => y[2] === x);
      await kurs(s, x, w ? (w.k * (1 + v)) / (1 + w.v) : i ? (i[3] * (1 + v)) / (1 + i[1]) : 500 * (1 + v), 1000 * ++nr, 1, 100 * v);
    }
    await s.waitForTimeout(450);
  };
  const hin = async (x) => { await s.evaluate((z) => { location.hash = `#aktie=${z}`; }, x); await karte.waitFor(); };
  /** Die Reihen mit ihren Balken, gemessen von der Mitte aus: [Name, Wert, Balken in Bildpunkten (links ist minus), Farbe] */
  const reihen = () => karte.locator(".reihe").evaluateAll((alle) => alle.map((r) => {
    const feld = r.querySelector(".balkenfeld").getBoundingClientRect(), i = r.querySelector("i"), b = i.getBoundingClientRect(), mitte = feld.left + feld.width / 2;
    return [r.querySelector(".wer b").innerText, r.lastElementChild.innerText.replaceAll("\u00a0", " ").replaceAll("−", "-"), Math.round(b.right - mitte > mitte - b.left ? b.right - mitte : b.left - mitte), i.className, Math.round(feld.width / 2)];
  }));
  const balkenOk = async (soll) => {
    let ist = [];
    const ok = await bis(async () => {
      ist = await reihen();
      const max = Math.max(1, ...soll.map(([, v]) => Math.abs(v)));
      return ist.length === soll.length && soll.every(([name, v], i) => ist[i][0] === name && ist[i][1] === `${v > 0 ? "+" : v < 0 ? "-" : ""}${Math.abs(v).toFixed(1).replace(".", ",")} %` && Math.abs(ist[i][2] - (v / max) * ist[i][4]) <= 2 && ist[i][3] === (v > 0 ? "hoch" : "runter"));
    }, 4);
    return [Boolean(ok), JSON.stringify(ist)];
  };

  // 1. Die ganze Gruppe fällt
  await setzen({ "^IXIC": -0.004, QQQ: -0.004, NVDA: -0.021, AVGO: -0.021, AMD: -0.019, MU: -0.031 });
  await hin("NVDA");
  const sucht = await bis(async () => /Ich suche die passende Nachricht/.test(await text()), 3);
  const erst = await bis(async () => { const t = await text(); return /wegen dieser Nachricht/.test(t) && t; });
  pruefe("Beim Öffnen fragt die App das System nach der passenden Nachricht und sagt das auch", sucht && erst, await text());
  pruefe("Die ganze Gruppe fällt: Es liegt nicht an Nvidia", (erst || "").startsWith("Warum fällt Nvidia? | Es liegt nicht an Nvidia. Gerade fallen alle Chip-Aktien. |") && /Andere Chip-Aktien \| Broadcom, AMD, Micron \|/.test(erst), erst);
  pruefe("Die Balken passen zu den Zahlen: Nvidia, die anderen Chip-Aktien (der mittlere Wert), der Nasdaq", ...(await balkenOk([["Nvidia", -2.1], ["Andere Chip-Aktien", -2.1], ["Nasdaq", -0.4]])));
  pruefe("Die Nachricht dazu mit Quelle und Uhrzeit", erst?.includes(`Wahrscheinlich wegen dieser Nachricht | Exportregeln und Verbote | „Nvidia falls as US weighs <img src="x" onerror="window.boese=1"> new curbs“ | Reuters, heute um ${uhr(j - 3700)} Uhr | Artikel lesen | Auf Deutsch`)
    || /gestern um/.test(erst), erst);
  pruefe("Eine Schlagzeile ist immer nur Text, nie Teil der Seite", (await karte.locator("img").count()) === 0 && !(await s.evaluate(() => window.boese)));
  const links = await karte.locator("a").evaluateAll((alle) => alle.map((a) => [a.innerText, a.href, a.target, a.rel]));
  pruefe("„Artikel lesen“ führt zur Quelle, „Auf Deutsch“ zur Übersetzung, beide außerhalb der App", links.length === 2 && links[0][1] === "https://example.com/verbot" && /^https:\/\/translate\.google\.\w+\//.test(links[1][1]) && links.every((l) => l[2] === "_blank" && l[3] === "noopener noreferrer"), JSON.stringify(links));
  pruefe("Und wann am meisten passierte", erst?.endsWith(`Am meisten passierte zwischen ${uhr(j - 3600)} und ${uhr(j - 3000)} Uhr: 1,5 % runter. Beim Nasdaq waren es dabei 0,1 % runter.`), erst);
  await karte.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await bild(s, "warum_gruppe");

  // 2. Es geht live mit: Nvidia dreht ins Plus, die anderen fallen weiter
  await setzen({ NVDA: 0.018 });
  const dreht = await bis(async () => { const t = await text(); return /^Warum steigt Nvidia\?/.test(t) && !/wegen dieser Nachricht/.test(t) && t; });
  pruefe("Dreht Nvidia ins Plus, geht alles mit, und die schlechte Nachricht verschwindet", dreht && /\| Es liegt an Nvidia selbst\. Der Nasdaq fällt sogar\. \|/.test(dreht), dreht || (await text()));
  pruefe("Der Balken steht jetzt auf der anderen Seite", ...(await balkenOk([["Nvidia", 1.8], ["Andere Chip-Aktien", -2.1], ["Nasdaq", -0.4]])));

  // 3. Nur diese eine Aktie
  await setzen({ TSLA: 0.034 });
  await hin("TSLA");
  const allein = await bis(async () => { const t = await text(); return /nicht auf einen Schlag/.test(t) && t; });
  pruefe("Nur Tesla steigt: Es liegt an Tesla selbst, und die Meldung zu den Chips steht nicht dabei", allein?.startsWith("Warum steigt Tesla? | Es liegt an Tesla selbst. Der Nasdaq fällt sogar. |") && /\| Eine Nachricht, die dazu passt, habe ich nicht gefunden\. \| Es ging nach und nach, nicht auf einen Schlag\.$/.test(allein) && !/Zölle/.test(allein), allein || (await text()));
  await bild(s, "warum_allein");

  // 4. Der ganze Markt, die Nachricht dazu ist nicht sicher und hat eine unbrauchbare Adresse
  await setzen({ "^IXIC": -0.013, QQQ: -0.013, META: -0.012, AAPL: -0.011, MSFT: -0.012, GOOGL: -0.01, AMZN: -0.013 });
  await hin("META");
  const markt = await bis(async () => { const t = await text(); return /wegen dieser Nachricht/.test(t) && t; });
  pruefe("Alles fällt: Es liegt nicht an Meta, sondern am ganzen Markt", markt?.startsWith("Warum fällt Meta? | Es liegt nicht an Meta. Gerade fällt der ganze Markt. |") && /Vielleicht wegen dieser Nachricht \| Inflation höher als erwartet \|/.test(markt) && /Uhr: 0,8 % runter\.$/.test(markt), markt || (await text()));
  pruefe("Eine Adresse, die keine Webseite ist, wird kein Knopf", (await karte.locator("a").allInnerTexts()).join() === "Auf Deutsch" && !(await karte.innerHTML()).includes("javascript:"));

  // 5. Kaum bewegt
  await setzen({ SPY: 0.001, "^GSPC": 0.001, DIS: 0.001 });
  await hin("DIS");
  const kaum = await bis(async () => { const t = await text(); return /kaum/.test(t) && t; });
  await s.waitForTimeout(1500);
  pruefe("Kaum Bewegung: Dafür sucht sie keinen Grund", /^Walt Disney bewegt sich gerade kaum \| So kleine Bewegungen sind normal, dafür gibt es meistens keinen Grund\. \|/.test(kaum || "") && !/Nachricht|passierte/.test(await text()) && /S&P 500 \| die 500 größten US-Firmen/.test(await text()), await text());

  // 6. Am Wochenende: Es ist vorbei, der Grund bleibt lesbar
  u.befehl("wochenende");
  await bis(() => s.evaluate(async () => (await Speicher.wert("stand"))?.aus === 1));
  const letzte = (await s.evaluate(() => Speicher.wert("stand"))).w.filter((w) => !["NVDA", "AVGO", "TSLA", "META", "DIS"].includes(w.s)).sort((a, b) => Math.abs(b.v) - Math.abs(a.v))[0]; // Zu der hat das System nur den letzten Börsenstart
  await hin(letzte.s);
  const vorbei = await bis(async () => { const t = await text(); return new RegExp(`^Warum ist ${letzte.n} (?:am (?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag)|gestern) ${letzte.v > 0 ? "gestiegen" : "gefallen"}\\? \\| (?:Zum Teil lag es nicht|Es lag)`).test(t) && t; });
  pruefe("Am Wochenende steht da, warum sie sich am letzten Handelstag bewegt hat", Boolean(vorbei), `${letzte.s} ${letzte.v}: ${await text()}`);
  await karte.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await bild(s, "warum_wochenende");
  await s.evaluate(() => { const echt = Date.now.bind(Date); Date.now = () => echt() + 3 * 3600e3; }); // drei Stunden später: Das System schläft, nach Börsenschluss wird noch gehandelt
  await kurs(s, letzte.s, letzte.k * 1.002, 1000 * ++nr, 4, 0.2); // Yahoo zählt dann nur noch, was seit dem Schluss war
  const soll = 100 * ((1 + letzte.v) * 1.002 - 1), oben = () => s.locator("#inhalt .pille").first().innerText().then(glatt);
  pruefe("Auch nachts steht oben, wie weit sie sich seit dem Vortag bewegt hat, nicht nur seit Börsenschluss", Boolean(await bis(async () => (await oben()) === `${soll < 0 ? "-" : "+"}${Math.abs(soll).toFixed(1).replace(".", ",")} %`)), `${letzte.v} → ${soll}: ${await oben()}`);

  // 7. Schmales Handy mit großer Schrift: Nichts ragt heraus, nichts wird abgeschnitten
  await hin("AVGO");
  const lang = await bis(async () => /Andere Chip-Aktien .*wegen dieser Nachricht \| Zölle .*passierte zwischen/.test(await text()));
  await s.setViewportSize({ width: 320, height: 700 });
  await s.evaluate(() => { document.documentElement.style.fontSize = "27px"; });
  await s.waitForTimeout(500);
  const heraus = await karte.evaluate((k) => [...k.querySelectorAll("*")].filter((e) => { const r = e.getBoundingClientRect(), a = k.getBoundingClientRect(); return r.width && (r.right > a.right + 1 || r.left < a.left - 1 || (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX === "hidden")); }).map((e) => `${e.tagName}.${e.className}`));
  pruefe("Schmales Handy mit großer Schrift: Alles bleibt in der Karte", lang && !heraus.length, `${heraus.join(", ")} ${await text()}`);
  await karte.evaluate((e) => e.scrollIntoView({ block: "start" }));
  await bild(s, "warum_gross");
  await probe.schluss();
})().catch(async (e) => {
  console.error(e);
  await abbruch();
  process.exit(1);
});
