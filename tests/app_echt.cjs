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

/** Welche Wege zu ntfy erlaubt der Server einem Browser? Zeigt Status und Kopfzeilen, die JavaScript sonst nicht sieht. */
async function schreibwege(k, s) {
  const thema = "probe-" + Math.random().toString(36).slice(2) + Date.now(), n = "https://ntfy.sh/", j = JSON.stringify({ topic: thema, message: "x", priority: 1 });
  const wege = [["lesen", `${n}${thema}/json?poll=1`, { method: "GET" }], ["Thema", `${n}${thema}?priority=1&firebase=no`, { method: "POST", body: "x" }],
    ["Thema mit Kopfzeilen", n + thema, { method: "POST", headers: { Priority: "1", Firebase: "no" }, body: "x" }],
    ["JSON POST", n, { method: "POST", body: j }], ["JSON PUT", n, { method: "PUT", body: j }], ["GET publish", `${n}${thema}/publish?message=x&priority=1`, { method: "GET" }]];
  const kurz = (h) => JSON.stringify(Object.fromEntries(Object.entries(h).filter(([x]) => /^(access-control-allow-origin|server|content-type|location|retry-after)$/i.test(x))));
  for (const herkunft of ["", "http://localhost:5000", "https://example.github.io"]) {
    for (const [name, url, o] of wege) {
      const r = await fetch(url, { ...o, headers: { ...o.headers, ...(herkunft ? { Origin: herkunft } : {}) } }).catch((e) => ({ status: String(e), headers: new Map(), text: async () => "" }));
      console.log(`   ohne Browser, Herkunft „${herkunft}“, ${name}: ${r.status} ${kurz(Object.fromEntries(r.headers))} ${(await r.text()).slice(0, 90).replace(/\s+/g, " ")}`);
    }
  }
  const cdp = await k.newCDPSession(s), wer = new Map();
  cdp.on("Network.requestWillBeSent", (e) => wer.set(e.requestId, `${e.request.method} ${new URL(e.request.url).pathname.slice(0, 9)}`));
  cdp.on("Network.responseReceivedExtraInfo", (e) => console.log(`   im Browser: ${wer.get(e.requestId) || "?"} ${e.statusCode} ${kurz(e.headers)}`));
  cdp.on("Network.loadingFailed", (e) => console.log(`   im Browser gescheitert: ${wer.get(e.requestId) || "?"} ${e.errorText} ${JSON.stringify(e.corsErrorStatus || {})}`));
  await cdp.send("Network.enable");
  for (const [name, url, o] of wege) {
    const r = await s.evaluate(([u, x]) => fetch(u, x).then((a) => a.status, (e) => "abgelehnt: " + e.message), [url, o]);
    console.log(`   ${name}: ${r}`);
  }
  await cdp.detach();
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
    locale: "de-DE", timezoneId: "Europe/Berlin", colorScheme: "dark", permissions: ["notifications"] });
  const s = k.pages()[0] || await k.newPage();
  s.setDefaultTimeout(20000);
  const fehler = [];
  s.on("pageerror", (e) => fehler.push(String(e)));
  s.on("console", (m) => { if (m.type() === "error") fehler.push(m.text()); });
  const bild = async (name) => { if (bilder) await s.screenshot({ path: path.join(bilder, name + ".jpg"), type: "jpeg", quality: 60 }).catch(() => {}); };

  notfall = async () => {
    console.log("Zu sehen war:\n" + (await s.locator("body").innerText()).slice(0, 600));
    console.log("Fehler im Browser: " + (fehler.join(" | ") || "keine"));
    await bild("abbruch");
  };

  await s.goto(adresse);
  await schreibwege(k, s);
  fehler.length = 0;

  await s.getByLabel("Dein Code").fill(code);
  await s.getByRole("button", { name: "Weiter" }).click();
  await s.getByRole("heading", { name: "Passt!" }).waitFor();
  const t0 = Date.now();
  await s.getByRole("button", { name: "Mitteilungen erlauben" }).click();
  await s.locator(".meldung").first().waitFor();
  pruefe("Verlauf über den echten ntfy-Server geladen und entschlüsselt", (await s.locator(".meldung").count()) >= 4);

  const mitteilungen = () => s.evaluate(async () => (await (await navigator.serviceWorker.ready).getNotifications()).map((n) => n.title));
  const verbunden = await bis(async () => (await mitteilungen()).includes("✅ Verbunden!"), 25);
  const abo = await s.evaluate(async () => (await (await navigator.serviceWorker.ready).pushManager.getSubscription())?.endpoint.split("/")[2] || "");
  pruefe("Anmeldung bis zur ersten echten Mitteilung", Boolean(verbunden), `${((Date.now() - t0) / 1000).toFixed(1)} s über ${abo || "keinen Push-Dienst"}`);

  // Neue Meldung mit Kerzen-Chart: Wie lange vom Absenden bis auf das Gerät?
  if (verbunden) {
    kind.stdin.write("neu\n");
    const da = await bis(async () => (await mitteilungen()).find((t) => t.startsWith("⚡")) && Date.now() / 1000, 25, 50);
    const gesendet = await bis(async () => zeilen.find((z) => z.startsWith("GESENDET ")), 10);
    const [, anzahl, kennung, zeit] = (gesendet || "").split(" ");
    pruefe("Alarm als echter Push", Boolean(da) && anzahl === "1", da ? `${(da - Number(zeit)).toFixed(2)} s nach dem Absenden` : "");
    const mitChart = await s.evaluate(async (i) => { const m = (await Speicher.alle()).find((x) => x.i === i); return Boolean(m?.c?.k && m.x.includes("Kurs")); }, kennung);
    pruefe("Meldung samt Chart auf dem Gerät gespeichert", mitChart);
  }

  // Live-Kurse direkt von Yahoo
  await s.goto(adresse + "#mehr");
  const kurse = await bis(async () => (await s.locator("dd").allInnerTexts()).some((t) => t.includes("verbunden")), 40, 500);
  pruefe("Live-Kurse von Yahoo kommen in der App an", Boolean(kurse));

  // Fragen an das System
  await s.goto(adresse + "#start");
  const t1 = Date.now();
  await s.getByRole("button", { name: "Stand jetzt" }).click();
  await s.getByText("Stand jetzt 17:05").first().waitFor().catch(() => {});
  pruefe("Antwort auf eine Frage über den echten Server", (await s.getByText("Stand jetzt 17:05").count()) > 0, `${((Date.now() - t1) / 1000).toFixed(1)} s`);
  await bild("start");

  // TradingView
  await s.goto(adresse + "#aktie=NVDA");
  const rahmen = await bis(async () => s.frames().find((f) => f.url().includes("tradingview")), 15, 300);
  const gezeichnet = rahmen && await bis(async () => (await rahmen.locator("canvas").count()) > 2, 30, 500);
  await warte(2500);
  pruefe("Live-Chart von TradingView lädt in der App", Boolean(gezeichnet), rahmen ? new URL(rahmen.url()).host : "kein Rahmen");
  await s.locator(".tv").scrollIntoViewIfNeeded().catch(() => {});
  await warte(500);
  await bild("tradingview");

  const eigene = fehler.filter((f) => !/tradingview|Failed to load resource/i.test(f));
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
