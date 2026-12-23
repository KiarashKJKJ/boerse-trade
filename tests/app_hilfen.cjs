// Was die Browser-Tests gemeinsam haben: das System im Hintergrund starten (app_umgebung.py), ein Handy nachstellen, und
// wenn etwas nicht klappt, zeigen, wie weit es gekommen ist.
const { spawn } = require("node:child_process");
const path = require("node:path");
const readline = require("node:readline");
const playwright = require("playwright");

const GERAET = { viewport: { width: 440, height: 956 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: "de-DE", timezoneId: "Europe/Berlin",
  userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1" };

const ANDROID = { ...GERAET, viewport: { width: 412, height: 915 }, userAgent: "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36" }; // so meldet sich Chrome auf jedem Android-Handy

async function umgebung(daten) {
  const kind = spawn("python3", [path.join(__dirname, "app_umgebung.py"), "0", ...(daten ? [daten] : [])], { stdio: ["pipe", "pipe", "inherit"] });
  const pushes = [], warten = [], fokus = {}, lagen = [];
  let bereit;
  const start = new Promise((r) => { bereit = r; });
  readline.createInterface({ input: kind.stdout }).on("line", (z) => {
    if (z.startsWith("BEREIT ")) bereit(z.split(" ").slice(1));
    else if (z.startsWith("PUSH ")) { pushes.push(z.slice(5)); warten.splice(0).forEach((f) => f()); }
    else if (z.startsWith("FOKUS ")) fokus.jetzt = JSON.parse(z.slice(6)); // Handy → seine Aktien, so wie das System sie kennt
    else if (z.startsWith("LAGE ")) lagen.splice(0).forEach((f) => f(z.slice(5)));
    else if (process.env.LAUT) console.log(z);
  });
  const [adresse, code] = await start;
  return { adresse, code, pushes, fokus, befehl: (b) => kind.stdin.write(b + "\n"),
    lage: () => new Promise((r) => { lagen.push(r); kind.stdin.write("lage\n"); setTimeout(() => r("keine Antwort"), 3000); }), // was beim System angekommen ist
    naechsterPush: async (ab) => { while (pushes.length <= ab) await Promise.race([new Promise((r) => warten.push(r)), new Promise((_, n) => setTimeout(() => n(new Error("kein Push")), 8000))]); return pushes[ab]; } };
}

/** Im Test gibt es weder Apple noch Yahoo: Push-Anmeldung und Kurs-Strom werden nachgestellt. */
function attrappen({ standalone, push }) {
  if (standalone) {
    Object.defineProperty(navigator, "standalone", { value: true });
    const echt = window.matchMedia.bind(window);
    window.matchMedia = (f) => (f.includes("display-mode") ? { matches: true, addEventListener() {} } : echt(f));
  }
  if (push && window.PushManager) {
    let abo = null;
    const b64 = (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    PushManager.prototype.getSubscription = async () => abo;
    PushManager.prototype.subscribe = async function subscribe(wahl) {
      if (!navigator.userActivation?.isActive && !window.schonErlaubt) throw new DOMException("ohne Antippen", "NotAllowedError"); // die Frage gibt es nur nach einem Antippen
      const k = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, false, ["deriveBits"]);
      window.pushWahl = { sichtbar: wahl.userVisibleOnly, laenge: wahl.applicationServerKey.length };
      const daten = { endpoint: "https://web.push.apple.com/Test" + Date.now(), keys: { p256dh: b64(await crypto.subtle.exportKey("raw", k.publicKey)), auth: b64(crypto.getRandomValues(new Uint8Array(16))) } };
      abo = { endpoint: daten.endpoint, toJSON: () => daten, unsubscribe: async () => { abo = null; return true; } };
      return abo;
    };
  }
  class Strom extends EventTarget {
    constructor() { super(); window.kursStrom = this; setTimeout(() => this.onopen?.(), 20); }
    send(t) { window.kursAbos = [...(window.kursAbos || []), ...JSON.parse(t).subscribe]; }
    close() {}
  }
  // Was zuletzt passiert ist, für die Fehlersuche (siehe lageZeigen)
  const protokoll = (window.protokoll = []), merke = (was) => { protokoll.push(`${((Date.now() / 1000) % 1000).toFixed(2)} ${was}`); if (protokoll.length > 40) protokoll.shift(); };
  for (const art of ["pointerdown", "click", "submit"]) addEventListener(art, (e) => merke(`${art} ${e.target?.tagName} ${String(e.target?.textContent || "").slice(0, 16)}`), true);
  addEventListener("unhandledrejection", (e) => merke("Fehler: " + e.reason));
  addEventListener("error", (e) => { if (/ResizeObserver/.test(e.message)) console.error(e.message); }); // Safari zählt das als Fehler, Chrome verschweigt es
  const lauschen = (x, name) => { for (const art of ["open", "message", "error", "close"]) x.addEventListener(art, (e) => merke(`${name} ${art} ${String(e.data ?? "").replace(/"message": ?"[^"]*"/, "").slice(0, 90)}`)); return x; };
  const Echt = window.WebSocket, Quelle = window.EventSource;
  window.WebSocket = new Proxy(Echt, { construct: (_, [url]) => (url.includes("yahoo") ? new Strom() : lauschen(new Echt(url), "Relay")) });
  window.EventSource = new Proxy(Quelle, { construct: (_, [url]) => lauschen(new Quelle(url), "ntfy") });
}

/** Alle offenen Seiten und das System: Wie weit ist es gekommen? */
async function lageZeigen(browser, u) {
  console.log("   System: " + (await u.lage()));
  for (const s of browser.contexts().flatMap((k) => k.pages())) {
    const da = await Promise.race([s.evaluate(async () => {
      const wert = async (name) => { try { return await Speicher.wert(name); } catch (e) { return String(e); } }, stand = (await wert("stand")) || {};
      return { ort: location.hash, jetzt: ((Date.now() / 1000) % 1000).toFixed(2), handy: String(await wert("kennung")).slice(0, 6), stand: ((stand.t || 0) % 1000).toFixed(2), kaeufe: (stand.dr || []).map((x) => `${x.an} ${x.s} ${x.r} ${x.ko} ${x.b}`),
        hinweis: document.getElementById("hinweis")?.innerText, schein: document.querySelector("#inhalt .schein")?.innerText.replace(/\s*\n+\s*/g, " | "), protokoll: window.protokoll };
    }), new Promise((r) => setTimeout(r, 3000, "antwortet nicht"))]).catch(String);
    if (typeof da !== "object") { console.log("   Seite: " + da); continue; }
    const { protokoll = [], ...rest } = da;
    console.log("   Seite: " + JSON.stringify(rest) + protokoll.map((z) => "\n      " + z).join(""));
  }
}

/** System und Browser starten. seite: ein Handy mit eigenem Speicher, bild: ein Bildschirmfoto, schluss: Ergebnis und Ende. */
async function aufbau(art, bilder, daten = "") {
  const u = await umgebung(daten), pruefungen = [], fehler = [];
  // „channel“: der vollständige Browser – die abgespeckte Variante kennt keine Mitteilungen
  const browser = await playwright[art].launch(art === "chromium" ? { channel: "chromium", args: ["--no-proxy-server"] } : {});
  const pruefe = (was, ok, info = "") => {
    pruefungen.push(ok);
    console.log(`${ok ? "✅" : "❌"} ${was}${ok ? "" : "  " + info}`);
  };
  const seite = async (farbe, wahl) => {
    const k = await browser.newContext({ ...(wahl.android ? ANDROID : GERAET), ...(wahl.browser && { userAgent: wahl.browser }), colorScheme: farbe, ...(art === "chromium" ? { permissions: ["notifications"] } : {}) });
    await k.addInitScript(attrappen, wahl);
    await k.route(/tradingview\.com/, (r) => r.fulfill({ contentType: "text/html", body: "<body style='margin:0;background:#888'>TradingView (im Test nicht geladen)" }));
    const s = await k.newPage();
    s.setDefaultTimeout(9000);
    s.on("pageerror", (e) => fehler.push(String(e)));
    s.on("console", (m) => { if (m.type() === "error" && !m.text().includes("incognito mode")) fehler.push(m.text()); }); // Testfenster sind „inkognito“, dort gibt es kein Push
    return s;
  };
  let nr = 0;
  const bild = async (s, name) => { if (bilder) await s.waitForTimeout(260), await s.screenshot({ path: path.join(bilder, `${String(++nr).padStart(2, "0")}_${name}.png`) }); };
  const abbruch = () => { fehler.forEach((f) => console.log("   Fehler: " + f)); return lageZeigen(browser, u); };
  const schluss = async () => {
    await browser.close();
    u.befehl("ende");
    // Für Bildschirmfotos schiebt Playwright in WebKit selbst einen <style> in die Seite. Den lehnt unsere Seite zu Recht ab.
    // „access control checks“: So meldet WebKit alles, was beim Neuladen der Seite noch lief (hier ist alles derselbe Server,
    // eine echte Sperre kann es also nicht sein)
    const echte = fehler.filter((f) => !/ERR_INTERNET_DISCONNECTED|Failed to load resource|offline|network connection was lost|TypeError: (Load failed|Failed to fetch)|cannot load .*localhost:\d+\/.*access control checks/i.test(f)
      && !(art === "webkit" && f.startsWith("Refused to apply a stylesheet")));
    pruefe("Keine Fehler im Browser", !echte.length, echte.join("\n   "));
    console.log(`${pruefungen.filter(Boolean).length} von ${pruefungen.length} Prüfungen bestanden`);
    process.exit(pruefungen.every(Boolean) ? 0 : 1);
  };
  return { u, browser, seite, bild, pruefe, fehler, abbruch, schluss };
}

module.exports = { ANDROID, GERAET, attrappen, aufbau, lageZeigen, umgebung };
