// Probe mit der veröffentlichten App und dem laufenden System (auf GitHub, nach jedem Veröffentlichen), im Kern von Safari.
// Sie liest nur mit und stellt eine Frage. Die Antwort geht allein an diese Probe: Auf euren Handys erscheint davon nichts.
// Der Code kommt aus dem Secret NTFY_THEMA und nie ins Protokoll.
//
//   NTFY_THEMA=… node tests/app_veroeffentlicht.cjs <Adresse der App> [webkit|chromium]
const playwright = require("playwright");

const [adresse, art = "webkit"] = process.argv.slice(2), code = (process.env.NTFY_THEMA || "").trim();
const ohneCode = (t) => (code ? String(t).replaceAll(code, "***").replaceAll(code.toLowerCase(), "***") : String(t));
const ergebnis = [];
const pruefe = (was, ok, info = "") => { ergebnis.push(Boolean(ok)); console.log(`${ok ? "✅" : "❌"} ${was}${info ? "  " + ohneCode(info) : ""}`); };
const seit = (t) => `${((Date.now() - t) / 1000).toFixed(1)} s`;
async function bis(tun, sekunden) {
  for (const ende = Date.now() + sekunden * 1000; ;) {
    const x = await tun().catch(() => null);
    if (x || Date.now() > ende) return x || null;
    await new Promise((r) => setTimeout(r, 150));
  }
}

(async () => {
  if (!code || !adresse) throw new Error("Adresse oder Secret NTFY_THEMA fehlt");
  const b = await playwright[art].launch(), k = await b.newContext({ viewport: { width: 440, height: 956 }, isMobile: true, hasTouch: true, locale: "de-DE", timezoneId: "Europe/Berlin",
    userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1" });
  await k.addInitScript(() => { // wie vom Home-Bildschirm geöffnet
    Object.defineProperty(navigator, "standalone", { value: true });
    const echt = window.matchMedia.bind(window);
    window.matchMedia = (f) => (f.includes("display-mode") ? { matches: true, addEventListener() {} } : echt(f));
  });
  const s = await k.newPage(), fehler = [];
  s.setDefaultTimeout(20000);
  s.on("pageerror", (e) => fehler.push(String(e)));
  s.on("console", (m) => { if (m.type() === "error") fehler.push(m.text()); });
  const oeffne = (ort) => s.evaluate((ort) => { location.hash = ort; }, ort);

  let t = Date.now();
  await s.goto(adresse + "#code=" + code);
  await s.getByRole("heading", { name: "Passt!" }).waitFor();
  pruefe("Die App lädt und nimmt den Code an", true, seit(t));
  await s.getByRole("button", { name: /Später|Los geht/ }).click();
  t = Date.now();
  await s.locator(".meldung").first().waitFor();
  pruefe("Verlauf entschlüsselt", true, `${await s.locator(".meldung").count()} Meldungen nach ${seit(t)}`);
  const wach = await bis(async () => (await s.locator(".zustand").innerText()) === "Live", 60);
  if (!wach) console.log("Das System schläft gerade (es läuft Mo–Fr von 6:30 bis 22:20 Uhr): ohne Frage und Stand");
  else {
    pruefe("Stand vom laufenden System", true, seit(t));
    t = Date.now();
    await s.locator(".schnell", { hasText: "Stand jetzt" }).click();
    const da = await bis(async () => (await s.locator(".meldung").filter({ hasText: /Stand jetzt \d\d:\d\d/ }).count()) > 0 && (await s.locator(".karte.warten").count()) === 0, 25);
    pruefe("Das System beantwortet eine Frage aus der App", da, seit(t));
    await oeffne("mehr");
    pruefe("Live-Kurse von Yahoo", await bis(async () => (await s.locator("dd").allInnerTexts()).some((x) => x.includes("verbunden")), 40), seit(t));
    const aktien = await s.evaluate(async () => { const x = await Speicher.wert("stand"); return { aktien: x.w.map((w) => w.s), handys: x.d.length }; });
    console.log("Angemeldete Handys: " + aktien.handys);
    await oeffne("aktie=" + aktien.aktien[0]);
    const zeile = s.locator(".ganz .chart-zeile").first();
    pruefe("Eigener Kerzen-Chart läuft live mit", await bis(async () => (await zeile.innerText()).startsWith("● Live"), 45), aktien.aktien[0]);
    pruefe("Fokus, Bin Long und Bin Short sind da", (await s.locator(".knopf.merker").count()) === 1 && (await s.locator(".knopf.hoch, .hebel").count()) >= 1);
    const rahmen = await bis(async () => s.frames().find((f) => f.url().includes("tradingview")), 15);
    pruefe("Großer Chart von TradingView", rahmen && await bis(async () => (await rahmen.locator("canvas").count()) > 2, 30));
  }
  const bereich = await s.evaluate(async () => (await navigator.serviceWorker?.getRegistration())?.scope || "");
  pruefe("Hintergrund-Teil für Mitteilungen eingerichtet", bereich === adresse, bereich);
  // Ein einzelner Relay darf ausfallen, dafür gibt es mehrere
  const eigene = fehler.filter((f) => !/tradingview|Failed to load resource|policy violation: unload|WebSocket|Refused to apply a stylesheet/i.test(f));
  pruefe("Keine Fehler in der App", !eigene.length, eigene.slice(0, 4).join(" | "));
  await b.close();
  console.log(`${ergebnis.filter(Boolean).length} von ${ergebnis.length} Prüfungen bestanden`);
  process.exit(ergebnis.every(Boolean) ? 0 : 1);
})().catch((e) => {
  console.error("ABBRUCH", ohneCode(e.stack || e).slice(0, 900));
  process.exit(2);
});
