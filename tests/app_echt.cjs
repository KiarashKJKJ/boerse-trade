// Probe mit den echten Diensten (läuft auf GitHub): echter ntfy-Server, echte Live-Kurse von Yahoo, echter
// TradingView-Chart und ein echter verschlüsselter Push an Google Chrome. Alles mit einmaligem Zufalls-Code –
// deine Handys bekommen davon nichts.
//
//   xvfb-run -a node tests/app_echt.cjs [Ordner für Bilder]
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const readline = require("node:readline");
const { chromium } = require("playwright");

const bilder = process.argv[2] || "";
const ergebnis = [];
const pruefe = (was, ok, info = "") => { ergebnis.push(ok); console.log(`${ok ? "✅" : "❌"} ${was}${info ? "  " + info : ""}`); };
const warte = (ms) => new Promise((r) => setTimeout(r, ms));
let notfall = async () => {};
async function bis(tun, sekunden, pause = 100) {
  const ende = Date.now() + sekunden * 1000;
  for (;;) {
    const x = await tun().catch(() => null);
    if (x) return x;
    if (Date.now() > ende) return null;
    await warte(pause);
  }
}

(async () => {
  const kind = spawn("python3", [path.join(__dirname, "app_umgebung.py"), "0", "--echt"], { stdio: ["pipe", "pipe", "inherit"] });
  const zeilen = [];
  const bereit = new Promise((r) => readline.createInterface({ input: kind.stdout }).on("line", (z) => {
    if (z.startsWith("BEREIT ")) return r(z.split(" ").slice(1));
    zeilen.push(z);
    console.log("   " + z);
  }));
  const [adresse, code] = await bereit;
  // Push geht nur mit dauerhaftem Profil und echtem Google Chrome
  const profil = fs.mkdtempSync(path.join(os.tmpdir(), "app-echt-"));
  const k = await chromium.launchPersistentContext(profil, { channel: process.env.BROWSER || "chrome", headless: false, viewport: { width: 440, height: 956 },
    locale: "de-DE", timezoneId: "Europe/Berlin", colorScheme: "dark", permissions: ["notifications"],
    ignoreDefaultArgs: ["--disable-background-networking"] }); // darüber käme sonst kein Push an
  const s = k.pages()[0] || await k.newPage();
  s.setDefaultTimeout(20000);
  const fehler = [], kursleitungen = [];
  s.on("websocket", (w) => { if (w.url().includes("streamer.finance.yahoo")) kursleitungen.push(w); });
  s.on("pageerror", (e) => fehler.push(String(e)));
  s.on("console", (m) => { if (m.type() === "error") fehler.push(m.text()); });
  const bild = async (name) => { if (bilder) await s.screenshot({ path: path.join(bilder, name + ".jpg"), type: "jpeg", quality: 60 }).catch(() => {}); };

  notfall = async () => {
    console.log("Zu sehen war:\n" + (await s.locator("body").innerText()).slice(0, 600));
    console.log("Fehler im Browser: " + (fehler.join(" | ") || "keine"));
    await bild("abbruch");
  };

  await s.goto(adresse);
  await s.getByLabel("Dein Code").fill(code);
  await s.getByRole("button", { name: "Weiter" }).click();
  await s.getByRole("heading", { name: "Passt!" }).waitFor();
  const t0 = Date.now();
  await s.getByRole("button", { name: "Mitteilungen erlauben" }).click();
  await s.locator(".meldung").first().waitFor();
  pruefe("Verlauf über den echten ntfy-Server geladen und entschlüsselt", (await s.locator(".meldung").count()) >= 4);

  const mitteilungen = () => s.evaluate(async () => (await (await navigator.serviceWorker.ready).getNotifications()).map((n) => n.title));
  const verbunden = await bis(async () => (await mitteilungen()).includes("✅ Verbunden!"), 45);
  const abo = await s.evaluate(async () => (await (await navigator.serviceWorker.ready).pushManager.getSubscription())?.endpoint.split("/")[2] || "");
  pruefe("Anmeldung bis zur ersten echten Mitteilung", Boolean(verbunden), `${((Date.now() - t0) / 1000).toFixed(1)} s über ${abo || "keinen Push-Dienst"}`);

  // Neue Meldung mit Kerzen-Chart: Wie lange vom Absenden bis auf das Gerät?
  if (verbunden) {
    // Google nimmt bei ganz neuen Anmeldungen manchmal eine Mitteilung an und stellt sie nicht zu. Kommt dann die nächste?
    const alarme = async () => (await mitteilungen()).filter((t) => t.startsWith("⚡")).length;
    let da = null, gesendet = "", versuch = 0;
    while (!da && versuch < 3) {
      kind.stdin.write("neu\n");
      versuch += 1;
      gesendet = await bis(async () => zeilen.filter((z) => z.startsWith("GESENDET "))[versuch - 1], 10) || "";
      da = await bis(async () => (await alarme()) && Date.now() / 1000, 25, 50);
    }
    const [, anzahl, kennung, zeit] = gesendet.split(" ");
    await warte(versuch > 1 ? 3000 : 0);
    pruefe("Alarm als echter Push", Boolean(da) && anzahl === "1", (da ? `${(da - Number(zeit)).toFixed(2)} s nach dem Absenden` : "") +
      (versuch > 1 ? `, erst beim ${versuch}. Alarm (zu sehen sind jetzt ${await alarme()})` : ""));
    const mitChart = await s.evaluate(async (i) => { const m = (await Speicher.alle()).find((x) => x.i === i); return Boolean(m?.c?.k && m.x.includes("Kurs")); }, kennung);
    pruefe("Meldung samt Chart auf dem Gerät gespeichert", mitChart);
  }

  // Live-Kurse direkt von Yahoo. Nachts, am Wochenende und an Feiertagen handelt niemand: Dann kommen keine, und die Charts zeigen die letzten Kerzen
  kind.stdin.write("handel\n");
  const zu = await bis(async () => zeilen.find((z) => z.startsWith("HANDEL ")), 10) === "HANDEL zu";
  await s.goto(adresse + "#mehr");
  const kurse = await bis(async () => (await s.locator("dd").allInnerTexts()).some((t) => t.includes("verbunden")), zu ? 8 : 40, 500);
  pruefe(kurse || !zu ? "Live-Kurse von Yahoo kommen in der App an" : "Die Leitung für Live-Kurse von Yahoo steht (gerade handelt niemand)", Boolean(kurse) || (zu && kursleitungen.some((w) => !w.isClosed())));

  // Fragen an das System
  await s.goto(adresse + "#start");
  const t1 = Date.now();
  await s.getByRole("button", { name: "Stand jetzt" }).click();
  const antwortDa = await s.locator("#blatt").getByRole("heading", { name: "Stand jetzt" }).waitFor().then(() => true, () => false);
  pruefe("Antwort auf eine Frage über den echten Server", antwortDa, `${((Date.now() - t1) / 1000).toFixed(1)} s`);
  const weg = await bis(async () => (await s.evaluate(async () => (await Speicher.wert("stand"))?.weg)) === "relay", 20, 300);
  pruefe("Startseite kommt über die Relays, ntfy bleibt für die Meldungen frei", Boolean(weg));
  await bild("stand");
  await s.locator("#blatt").getByRole("button", { name: "Schließen" }).click();
  await bild("start");

  // Aktien-Seite: Der eigene Kerzen-Chart läuft mit den echten Kursen weiter
  await s.goto(adresse + "#aktie=NVDA");
  const zeile = s.locator(".ganz .chart-zeile").first(), lesen = async () => (await zeile.innerText()).replace(/\s+/g, " ");
  const laeuft = await bis(async () => (await lesen()).startsWith("Live"), zu ? 8 : 45, 300), steht = await lesen().catch(() => "kein Chart");
  pruefe(laeuft || !zu ? "Eigener Kerzen-Chart läuft mit echten Kursen live mit" : "Eigener Kerzen-Chart ist da (gerade handelt niemand)", Boolean(laeuft) || (zu && /Schluss \d/.test(steht)), steht);
  await bild("aktie");

  // Ein echter Schein: ISIN eintippen, das System fragt beim Herausgeber nach. Öffentliche Beispiele zu Nvidia, falls eines inzwischen beendet ist
  const feld = (name) => s.getByLabel(name, { exact: true }), knopf = (name) => s.locator("#inhalt").getByRole("button", { name, exact: true });
  let antwort = "", dauer = "", isin = "";
  for (isin of ["DE000HS4ZUK6", "DE000VM4S9K1"]) {
    const t2 = Date.now();
    await feld("ISIN aus Trade Republic").fill(isin);
    antwort = await s.locator(".schein .fund .text").waitFor({ timeout: 30000 }).then(() => s.locator(".schein .fund .text").innerText(), () => "");
    dauer = `${((Date.now() - t2) / 1000).toFixed(1)} s`;
    if (/ (Long|Short) von /.test(antwort)) break;
  }
  pruefe("Zu einer echten ISIN kommt eine Antwort", Boolean(antwort) && !/antwortet gerade nicht|Keine Verbindung/.test(antwort), `${dauer}, ${antwort.split("\n")[0] || "keine"}`);
  if (/ (Long|Short) von /.test(antwort)) {
    const zahl = async (name) => Number((await feld(name).inputValue()).replace(/\./g, "").replace(",", "."));
    const [ko, kurs, hebel] = [await zahl("Knock-out ($)"), await zahl("Aktienkurs beim Kauf ($)"), await zahl("Hebel (ungefähr)")];
    pruefe("Knock-out, Kurs und Hebel stehen von selbst im Formular", ko > 0 && kurs > ko && Math.abs(hebel * (kurs - ko) / kurs - 1) < 0.1, `${ko} · ${kurs} · ${hebel}x`);
    await feld("Einsatz (€)").fill("20");
    await knopf("Ich bin drin").click();
    const drin = await knopf("Bin raus").waitFor().then(() => s.locator("#inhalt").innerText(), () => "");
    pruefe("Eigener Kauf mit dem echten Schein eingetragen", /20\s€/.test(drin) && drin.includes(isin));
    await bild("schein");
    await knopf("Bin raus").click().catch(() => {});
    pruefe("… und wieder ausgetragen", await s.getByRole("heading", { name: "Dein Schein" }).waitFor().then(() => true, () => false));
  }

  // TradingView, zugeklappt unter dem eigenen Chart
  await s.locator("summary", { hasText: "TradingView" }).click();
  const rahmen = await bis(async () => s.frames().find((f) => f.url().includes("tradingview")), 15, 300);
  const gezeichnet = rahmen && await bis(async () => (await rahmen.locator("canvas").count()) > 2, 30, 500);
  await warte(2500);
  pruefe("Chart von TradingView lädt auf Wunsch", Boolean(gezeichnet), rahmen ? new URL(rahmen.url()).host : "kein Rahmen");
  await s.locator(".tv").scrollIntoViewIfNeeded().catch(() => {});
  await warte(500);
  await bild("tradingview");

  // Ein einzelner Relay darf ausfallen, dafür gibt es mehrere. Ob der Rückweg klappt, zeigen Anmeldung und Frage oben.
  const eigene = fehler.filter((f) => !/tradingview|Failed to load resource|policy violation: unload|WebSocket connection to 'wss:\/\/(?!streamer\.finance\.yahoo)/i.test(f));
  pruefe("Keine Fehler in der App", !eigene.length, eigene.slice(0, 4).join(" | "));
  await k.close();
  kind.stdin.write("ende\n");
  console.log(`${ergebnis.filter(Boolean).length} von ${ergebnis.length} Prüfungen bestanden`);
  process.exit(ergebnis.every(Boolean) ? 0 : 1);
})().catch(async (e) => {
  console.error("ABBRUCH", e);
  await Promise.race([notfall().catch(() => {}), warte(10000)]);
  process.exit(2);
});
