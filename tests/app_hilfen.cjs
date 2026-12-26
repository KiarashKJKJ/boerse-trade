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
  const pushes = [], warten = [], fokus = {}, lagen = [], stufen = [];
  let bereit;
  const start = new Promise((r) => { bereit = r; });
  readline.createInterface({ input: kind.stdout }).on("line", (z) => {
    if (z.startsWith("BEREIT ")) bereit(z.split(" ").slice(1));
    else if (z.startsWith("PUSH ")) { pushes.push(z.slice(5)); warten.splice(0).forEach((f) => f()); }
    else if (z.startsWith("FOKUS ")) fokus.jetzt = JSON.parse(z.slice(6)); // Handy → seine Aktien, so wie das System sie kennt
    else if (z.startsWith("LAGE ")) lagen.splice(0).forEach((f) => f(z.slice(5)));
    else if (z.startsWith("STUFEN ")) stufen.splice(0).forEach((f) => f(JSON.parse(z.slice(7))));
    else if (process.env.LAUT) console.log(z);
  });
  const [adresse, code] = await start;
  return { adresse, code, pushes, fokus, befehl: (b) => kind.stdin.write(b + "\n"),
    lage: () => new Promise((r) => { lagen.push(r); kind.stdin.write("lage\n"); setTimeout(() => r("keine Antwort"), 3000); }), // was beim System angekommen ist
    stufen: () => new Promise((r) => { stufen.push(r); kind.stdin.write("stufen\n"); setTimeout(() => r({}), 3000); }), // Handy → wie früh sein Gewinn-Wächter klingelt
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

/** Ein neuer Live-Kurs, verpackt wie bei Yahoo (protobuf). spaeter: so viele Millisekunden nach jetzt, denn Kurse zählen nur der Reihe nach.
 *  phase: 1 = richtiger Handel, sonst steht bei Yahoo nichts da (vor dem Start). prozent: So weit steht sie laut Yahoo heute im Plus oder Minus */
const kurs = (s, symbol, preis, spaeter = 0, phase = 0, prozent = null) => s.evaluate(async ([sym, p, spaeter, phase, prozent]) => {
  for (let i = 0; i < 100 && !window.kursStrom?.onmessage; i++) await new Promise((r) => setTimeout(r, 50)); // die App verbindet sich noch
  const zeit = BigInt(Date.now() + spaeter) * 2n, b = [10, sym.length, ...new TextEncoder().encode(sym), 21, ...new Uint8Array(new Float32Array([p]).buffer), 24];
  for (let z = zeit; ; z >>= 7n) { if (z < 128n) { b.push(Number(z)); break; } b.push(Number(z & 127n) | 128); }
  if (phase) b.push(56, phase);
  if (prozent !== null) b.push(69, ...new Uint8Array(new Float32Array([prozent]).buffer));
  window.kursStrom.onmessage({ data: JSON.stringify({ type: "pricing", message: btoa(String.fromCharCode(...b)) }) });
}, [symbol, preis, spaeter, phase, prozent]);

/** So viele Sekunden muss die Uhr vorgehen, damit es in Deutschland gerade so spät ist (0 bis 24 Stunden). Ein Handy stellt damit vorstellen() vor, das System der Befehl „uhr“. */
function sekundenBis(stunde, minute) {
  const da = (t) => Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).formatToParts(t).map((x) => [x.type, Number(x.value)]));
  const fehlt = (t) => 3600 * (stunde - da(t).hour) + 60 * (minute - da(t).minute) - da(t).second, jetzt = Date.now(), vor = (fehlt(jetzt) + 86400) % 86400;
  return vor + fehlt(jetzt + 1000 * vor); // dazwischen kann die Zeit umgestellt werden
}
/** Vor dem Laden der Seite: Ihre Uhr geht so viele Sekunden vor. Ändern: vorstellen(s, sekunden) noch einmal aufrufen. */
const vorstellen = async (s, sekunden) => {
  const stellen = (n) => { if (!window.echteUhr) { window.echteUhr = Date.now.bind(Date); Date.now = () => window.echteUhr() + 1000 * window.uhrVor; } window.uhrVor = n; };
  await s.addInitScript(stellen, sekunden);
  await s.evaluate(stellen, sekunden);
};

/** Sprünge nach Quartalszahlen: Passt die Zeichnung zu den Zahlen? Alles gemessen in Bildpunkten je Promille, von der Nulllinie aus.
 *  linien: wo eine Knock-out-Linie sein muss. Leer = alles richtig */
async function falschGezeichnet(chart, zeilen, linien) {
  const m = await chart.evaluate((c) => {
    const kasten = (e) => { const r = e.getBoundingClientRect(); return [r.top, r.bottom]; }, mitte = (e) => (kasten(e)[0] + kasten(e)[1]) / 2;
    return { null: mitte(c.querySelector(".null")), ko: [...c.querySelectorAll(".ko")].map(mitte), balken: [...c.querySelectorAll("button")].map((b) => [kasten(b.querySelector("u")), kasten(b.querySelector("i")), b.querySelector("i").className]) };
  });
  const [oben, unten] = m.balken.map((b) => b[0]).reduce(([a, b], [c, d]) => [Math.min(a, c), Math.max(b, d)], [1e9, -1e9]), je = (unten - oben) / (Math.max(...zeilen.map((z) => z[4])) - Math.min(...zeilen.map((z) => z[3])));
  const soll = (x) => m.null - x * je, nah = (a, b) => Math.abs(a - b) < 1;
  return [...zeilen.map(([tag, , , tief, hoch, zu], i) => {
    const [[o, w], [a, b], farbe] = m.balken[i];
    return nah(o, soll(hoch)) && nah(w, soll(tief)) && nah(a, soll(Math.max(zu, 0))) && nah(b, soll(Math.min(zu, 0))) && farbe === (zu < 0 ? "runter" : "hoch") ? "" : `${tag}: ${m.balken[i]}`;
  }), m.ko.length === linien.length && linien.every((x) => m.ko.some((y) => nah(y, soll(x)))) ? "" : `Knock-out: ${m.ko} statt ${linien.map(soll)}`].filter(Boolean).join(" ");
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
    s.setDefaultTimeout(15000);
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
    // eine echte Sperre kann es also nicht sein). „closed before …“: Eine Leitung, die sich gerade aufbaut, legt die App selbst wieder auf
    const echte = fehler.filter((f) => !/WebSocket is closed before the connection is established|ERR_INTERNET_DISCONNECTED|Failed to load resource|offline|network connection was lost|TypeError: (Load failed|Failed to fetch)|cannot load .*localhost:\d+\/.*access control checks/i.test(f)
      && !(art === "webkit" && f.startsWith("Refused to apply a stylesheet")));
    pruefe("Keine Fehler im Browser", !echte.length, echte.join("\n   "));
    console.log(`${pruefungen.filter(Boolean).length} von ${pruefungen.length} Prüfungen bestanden`);
    process.exit(pruefungen.every(Boolean) ? 0 : 1);
  };
  return { u, browser, seite, bild, pruefe, fehler, abbruch, schluss };
}

module.exports = { ANDROID, GERAET, attrappen, aufbau, falschGezeichnet, kurs, lageZeigen, sekundenBis, umgebung, vorstellen };
