// Echtes Android (werkzeuge/android_starten.sh): den Link mit Code in Chrome öffnen, die App installieren, vom Startbildschirm starten,
// Mitteilungen erlauben und eine echte Mitteilung bekommen. Danach der Umweg über die Einstellungen, den die App bei Problemen empfiehlt.
// Tippt wie ein Finger auf das, was zu lesen ist, auch in den Fenstern von Android, und schreibt deren Wortlaut ins Protokoll.
//
//   node tests/app_android.cjs <Ordner für Bilder>
const { execFileSync, spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const readline = require("node:readline");

const [bilder = ""] = process.argv.slice(2);
const CHROME = "com.android.chrome", TOR = 9333, beginn = Date.now();
const warte = (ms) => new Promise((r) => setTimeout(r, ms));
const adb = (...a) => execFileSync("adb", a.map(String), { encoding: "utf8", maxBuffer: 1e8, timeout: 45000, stdio: ["ignore", "pipe", "pipe"] });
const versuche = (tun, sonst = "") => { try { return tun(); } catch { return sonst; } };
const sage = (text) => console.log(`${((Date.now() - beginn) / 1000).toFixed(0).padStart(4)} s  ${text}`);
const pruefungen = [];
function pruefe(was, ok, info = "") {
  pruefungen.push(Boolean(ok));
  sage(`${ok ? "✅" : "❌"} ${was}${info ? "  · " + info : ""}`);
  return ok;
}
async function bis(tun, sekunden, pause = 500) {
  for (const ende = Date.now() + sekunden * 1000; ; await warte(pause)) {
    const x = await Promise.resolve().then(tun).catch(() => null);
    if (x || Date.now() > ende) return x || null;
  }
}

// ---------------------------------------------------------------- Der Bildschirm: lesen und tippen
let nr = 0;
function bild(name) {
  if (bilder) versuche(() => fs.writeFileSync(path.join(bilder, `${String(++nr).padStart(2, "0")}_${name}.png`), execFileSync("adb", ["exec-out", "screencap", "-p"], { maxBuffer: 1e8, timeout: 30000 })));
}
const klartext = (t) => t.replace(/&#(\d+);/g, (_, n) => String.fromCodePoint(n)).replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&").trim();
function lesen() {
  versuche(() => adb("shell", "uiautomator", "dump", "/sdcard/sicht.xml"));
  return [...versuche(() => adb("exec-out", "cat", "/sdcard/sicht.xml")).matchAll(/<node [^>]*>/g)].map(([k]) => {
    const was = (name) => (k.match(new RegExp(` ${name}="([^"]*)"`)) || [])[1] || "", [x1, y1, x2, y2] = (was("bounds").match(/\d+/g) || [0, 0, 0, 0]).map(Number);
    return { text: klartext(was("text") || was("content-desc")), wer: was("package"), an: was("checked") === "true", schalter: was("checkable") === "true", x: (x1 + x2) >> 1, y: (y1 + y2) >> 1 };
  });
}
const worte = (liste, wer) => liste.filter((k) => k.text && (!wer || wer.test(k.wer))).map((k) => k.text).join(" | ").slice(0, 900);
const antippen = (k) => adb("shell", "input", "tap", k.x, k.y);
/** Wartet, bis etwas davon auf dem Bildschirm steht, und tippt darauf. */
async function tippe(muster, sekunden = 20, wer = null) {
  const k = await bis(() => lesen().find((x) => muster.test(x.text) && (!wer || wer.test(x.wer))), sekunden);
  if (k) antippen(k);
  return k;
}

// ---------------------------------------------------------------- Die Seite in Chrome (Fernwartung über USB)
class Seite {
  constructor(ws) { this.ws = ws; this.nr = 0; this.offen = new Map(); ws.onmessage = (e) => { const m = JSON.parse(e.data); this.offen.get(m.id)?.(m); this.offen.delete(m.id); }; }
  static async an(ziel) {
    const ws = new WebSocket(ziel.webSocketDebuggerUrl.replace(/ws:\/\/[^/]*/, `ws://127.0.0.1:${TOR}`));
    await new Promise((ja, nein) => { ws.onopen = ja; ws.onerror = () => nein(new Error("keine Verbindung zur Seite")); });
    return new Seite(ws);
  }
  rufe(methode, daten = {}) {
    const id = ++this.nr;
    this.ws.send(JSON.stringify({ id, method: methode, params: daten }));
    return Promise.race([new Promise((r) => this.offen.set(id, r)), warte(20000).then(() => ({ error: { message: methode + ": keine Antwort" } }))]).then((m) => { if (m.error) throw new Error(m.error.message); return m.result; });
  }
  async wert(ausdruck) {
    const r = await this.rufe("Runtime.evaluate", { expression: ausdruck, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  }
  text() { return this.wert("document.body.innerText.replace(/\\s*\\n+\\s*/g, ' | ')"); }
  /** Mit dem Finger auf einen Knopf der Seite. */
  async tippe(wort) {
    const p = await this.wert(`(() => { const k = [...document.querySelectorAll("button, a, summary")].find((x) => x.innerText.includes(${JSON.stringify(wort)})); if (!k) return null; k.scrollIntoView({ block: "center" }); const r = k.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })()`);
    if (!p) return false;
    await this.rufe("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [p] });
    await this.rufe("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    return true;
  }
  zu() { this.ws.close(); }
}
async function seite(adresse, installiert, sekunden = 40) {
  return bis(async () => {
    const ziele = await (await fetch(`http://127.0.0.1:${TOR}/json`)).json();
    for (const ziel of ziele.filter((x) => x.type === "page" && x.url.startsWith(adresse))) {
      const s = await Seite.an(ziel);
      if ((await s.wert('matchMedia("(display-mode: standalone)").matches')) === installiert && (await s.wert("document.visibilityState")) === "visible") return s;
      s.zu();
    }
    return null;
  }, sekunden);
}
const pakete = () => versuche(() => adb("shell", "pm", "list", "packages")).split("\n").map((z) => z.replace("package:", "").trim());
const starten = (paket) => adb("shell", "monkey", "-p", paket, "-c", "android.intent.category.LAUNCHER", "1");
const mitteilungen = () => versuche(() => adb("shell", "dumpsys", "notification", "--noredact")).split("\n").filter((z) => /android\.title=/.test(z)).map((z) => z.replace(/.*android\.title=\w* ?\(?/, "").replace(/\)$/, "").trim());

(async () => {
  const kind = spawn("python3", [path.join(__dirname, "app_umgebung.py"), "0", "--echt"], { stdio: ["pipe", "pipe", "inherit"] });
  const [adresse, code] = await new Promise((r) => readline.createInterface({ input: kind.stdout }).on("line", (z) => { if (z.startsWith("BEREIT ")) r(z.split(" ").slice(1)); }));
  const tor = new URL(adresse).port;
  adb("reverse", `tcp:${tor}`, `tcp:${tor}`);
  adb("shell", "echo 'chrome --disable-fre --no-first-run --no-default-browser-check' > /data/local/tmp/chrome-command-line");
  adb("shell", "am", "set-debug-app", "--persistent", CHROME);
  adb("shell", "settings", "put", "system", "screen_off_timeout", "1800000");
  const stand = (paket) => (versuche(() => adb("shell", "dumpsys", "package", paket)).match(/versionName=(\S+)/) || [])[1] || "fehlt";
  sage(`Android ${adb("shell", "getprop", "ro.build.version.release").trim()} · Chrome ${stand(CHROME)} · Play Store ${stand("com.android.vending")} · Google-Dienste ${stand("com.google.android.gms")}`);

  // 1. Der Link in Chrome
  adb("shell", `am start -n ${CHROME}/com.google.android.apps.chrome.Main -a android.intent.action.VIEW -d '${adresse}#code=${code}'`);
  adb("forward", `tcp:${TOR}`, "localabstract:chrome_devtools_remote");
  const s = await seite(adresse, false, 90);
  if (!s) { bild("keine_seite"); sage("Zu sehen: " + worte(lesen())); throw new Error("Chrome zeigt die Seite nicht"); }
  pruefe("Link in Chrome: Die App lädt zum Installieren ein", await bis(async () => (await s.text()).includes("Hol dir die App"), 20));
  await bis(() => s.wert('Speicher.wert("schluessel").then(Boolean)'), 20);
  bild("link");
  const knopf = await bis(async () => (await s.text()).includes("App installieren"), 15);
  sage(`Knopf „App installieren“: ${knopf ? "da" : "fehlt"} · ${(await s.text()).slice(0, 300)}`);
  sage("Fenster beim Öffnen: " + worte(lesen(), /android|chrome/));

  // 2. Installieren
  const vorher = pakete();
  if (knopf) await s.tippe("App installieren");
  else { await tippe(/^(Google Chrome anpassen|Weitere Optionen|Customi[sz]e|More options)/i, 10); await tippe(/Startbildschirm|App installieren|Home screen|Install app/i, 10); }
  await warte(1500);
  sage("Frage beim Installieren: " + worte(lesen(), /android|chrome/));
  bild("installieren");
  await tippe(/^(Installieren|Hinzufügen|Install|Add)$/i, 15);
  const neu = await bis(() => pakete().find((p) => !vorher.includes(p)), 90);
  sage("Neue App auf dem Handy: " + (neu || "keine, nur eine Verknüpfung") + " · zu sehen: " + worte(lesen(), /android|chrome/));
  bild("installiert");

  // 3. Vom Startbildschirm öffnen
  adb("shell", "input", "keyevent", "HOME");
  await warte(1500);
  if (neu) starten(neu);
  else { await tippe(/^Signale$/, 15); }
  const a = await seite(adresse, true, 60);
  bild("geoeffnet");
  if (!pruefe("Vom Startbildschirm geöffnet, ohne Leiste vom Browser", a)) { sage("Zu sehen: " + worte(lesen())); throw new Error("Die installierte App geht nicht auf"); }
  pruefe("Beim ersten Öffnen fehlt nur noch „Mitteilungen erlauben“", await bis(async () => (await a.text()).includes("Mitteilungen erlauben"), 25), (await a.text()).slice(0, 160));
  sage("Erlaubnis vorher: " + (await a.wert("Notification.permission")));

  // 4. Die Frage von Android
  await a.wert("window.angemeldet = 0; navigator.serviceWorker.ready.then((r) => { const t = Date.now(); const n = setInterval(async () => { if (await r.pushManager.getSubscription()) { window.angemeldet = Date.now() - t; clearInterval(n); } }, 200); }); 1");
  const los = Date.now();
  await a.tippe("Mitteilungen erlauben");
  const frage = await bis(() => { const k = lesen(); return k.some((x) => /^(Zulassen|Allow)$/i.test(x.text)) && k; }, 25, 200);
  pruefe("Android fragt nach den Mitteilungen", frage, frage ? `${((Date.now() - los) / 1000).toFixed(1)} s · ${worte(frage)}` : `Zu sehen: ${worte(lesen())}`);
  bild("frage");
  if (frage) antippen(frage.find((x) => /^(Zulassen|Allow)$/i.test(x.text)));
  const getippt = Date.now();
  const erlaubt = await bis(async () => (await a.wert("Notification.permission")) === "granted", 15, 200);
  pruefe("Erlaubt", erlaubt, `${((Date.now() - getippt) / 1000).toFixed(1)} s nach „Zulassen“`);
  const abo = await bis(() => a.wert("navigator.serviceWorker.ready.then((r) => r.pushManager.getSubscription()).then((x) => x && x.endpoint.split('/')[2])"), 60);
  pruefe("Google hat das Handy angemeldet", abo, abo ? `${((Date.now() - getippt) / 1000).toFixed(1)} s, über ${abo}` : (await a.text()).slice(0, 300));
  const da = await bis(() => mitteilungen().find((t) => t.includes("Verbunden!")), 60);
  pruefe("Echte Mitteilung ist angekommen", da, da ? `${((Date.now() - getippt) / 1000).toFixed(1)} s nach „Zulassen“` : `Auf dem Handy: ${mitteilungen().join(" | ") || "keine"}`);
  await warte(1500);
  sage("Seite danach: " + (await a.text()).slice(0, 200));
  bild("danach");
  adb("shell", "cmd", "statusbar", "expand-notifications");
  await warte(1500);
  bild("mitteilung");
  adb("shell", "cmd", "statusbar", "collapse");

  // 5. Der Weg über die Einstellungen: Erlaubnis weg, von Hand wieder einschalten, App neu öffnen
  if (neu && abo) {
    a.zu();
    adb("shell", "am", "force-stop", CHROME);
    versuche(() => adb("shell", "pm", "revoke", neu, "android.permission.POST_NOTIFICATIONS"));
    versuche(() => adb("shell", "pm", "clear-permission-flags", neu, "android.permission.POST_NOTIFICATIONS", "user-set", "user-fixed"));
    starten(neu);
    const b = await seite(adresse, true, 60);
    await warte(6000);
    sage(`Ohne Erlaubnis geöffnet: ${await b.wert("Notification.permission")} · ${(await b.text()).slice(0, 220)}`);
    b.zu();
    adb("shell", "am", "start", "-a", "android.settings.APPLICATION_DETAILS_SETTINGS", "-d", `package:${neu}`);
    await warte(2500);
    sage("App-Info: " + worte(lesen(), /settings/));
    bild("app_info");
    const zeile = await tippe(/^(Benachrichtigungen|Notifications)$/, 10);
    await warte(2500);
    const liste = lesen(), schalter = liste.find((x) => x.schalter);
    sage("Benachrichtigungen: " + worte(liste, /settings/));
    bild("einstellungen");
    pruefe("Einstellungen: „App-Info“ → „Benachrichtigungen“ hat einen Schalter", zeile && schalter && !schalter.an);
    if (schalter) antippen(schalter);
    await warte(1500);
    bild("eingeschaltet");
    adb("shell", "input", "keyevent", "HOME");
    adb("shell", "am", "force-stop", CHROME);
    starten(neu);
    const c = await seite(adresse, true, 60), auf = Date.now();
    const wieder = c && await bis(() => c.wert("navigator.serviceWorker.ready.then((r) => r.pushManager.getSubscription()).then(Boolean)"), 40);
    pruefe("Neu geöffnet: Die App meldet sich von selbst an", wieder, `${((Date.now() - auf) / 1000).toFixed(1)} s · ${c ? (await c.text()).slice(0, 160) : "geht nicht auf"}`);
    bild("wieder_da");
  }
  kind.stdin.write("ende\n");
  console.log(`${pruefungen.filter(Boolean).length} von ${pruefungen.length} Prüfungen bestanden`);
  process.exit(pruefungen.every(Boolean) ? 0 : 1);
})().catch((e) => { console.error("ABBRUCH", e); bild("abbruch"); process.exit(2); });
