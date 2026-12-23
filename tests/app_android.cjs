// Echtes Android (werkzeuge/android_starten.sh): den Link mit Code in Chrome öffnen, die App installieren, vom Startbildschirm starten,
// die Frage nach den Mitteilungen wegwischen, erlauben und ablehnen, eine echte Mitteilung bekommen und den Weg über die Einstellungen gehen,
// den die App bei Problemen empfiehlt. Tippt wie ein Finger auf das, was zu lesen ist, auch in den Fenstern von Android, und schreibt deren
// Wortlaut ins Protokoll.
//
//   node tests/app_android.cjs <Ordner für Bilder>
const { execFileSync, spawn } = require("node:child_process");
const { X509Certificate, createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const readline = require("node:readline");

const [bilder = ""] = process.argv.slice(2);
const CHROME = "com.android.chrome", RECHNER = "signale.example.com", TOR = 9333, beginn = Date.now(); // für „localhost“ baut Chrome keine richtige App
const JA = /^(Zulassen|Erlauben|Allow)$/i, NEIN = /^(Nicht zulassen|Nicht erlauben|Blockieren|Don.t allow|Block)$/i;
const warte = (ms) => new Promise((r) => setTimeout(r, ms));
const adb = (...a) => execFileSync("adb", a.map(String), { encoding: "utf8", maxBuffer: 1e8, timeout: 45000, stdio: ["ignore", "pipe", "pipe"] });
const versuche = (tun, sonst = "") => { try { return tun(); } catch { return sonst; } };
const sage = (text) => console.log(`${((Date.now() - beginn) / 1000).toFixed(0).padStart(4)} s  ${text}`);
const seitWann = (t) => `${((Date.now() - t) / 1000).toFixed(1)} s`;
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
  const roh = versuche(() => adb("exec-out", "rm -f /sdcard/sicht.xml; uiautomator dump /sdcard/sicht.xml > /dev/null 2>&1; cat /sdcard/sicht.xml"));
  return [...roh.matchAll(/<node [^>]*>/g)].map(([k]) => {
    const was = (name) => (k.match(new RegExp(` ${name}="([^"]*)"`)) || [])[1] || "", [x1, y1, x2, y2] = (was("bounds").match(/\d+/g) || [0, 0, 0, 0]).map(Number);
    return { text: klartext(was("text") || was("content-desc")), wer: was("package"), an: was("checked") === "true", schalter: was("checkable") === "true", x: (x1 + x2) >> 1, y: (y1 + y2) >> 1 };
  });
}
const worte = (liste, wer) => liste.filter((k) => k.text && (!wer || wer.test(k.wer))).map((k) => k.text).join(" | ").slice(0, 700);
const antippen = (k) => adb("shell", "input", "tap", k.x, k.y);
const taste = (name) => adb("shell", "input", "keyevent", name);
/** Wartet, bis etwas davon auf dem Bildschirm steht, und tippt darauf. */
async function tippe(muster, sekunden = 15) {
  const k = await bis(() => lesen().find((x) => muster.test(x.text)), sekunden);
  if (k) antippen(k);
  return k;
}

// ---------------------------------------------------------------- Die Seite in Chrome (Fernwartung über USB)
class Seite {
  constructor(ws) { this.ws = ws; this.nr = 0; this.offen = new Map(); ws.onmessage = (e) => { const m = JSON.parse(e.data); this.offen.get(m.id)?.(m); this.offen.delete(m.id); }; }
  static async an(ziel) {
    const ws = new WebSocket(ziel.webSocketDebuggerUrl.replace(/ws:\/\/[^/]*/, `ws://127.0.0.1:${TOR}`));
    await Promise.race([new Promise((ja, nein) => { ws.onopen = ja; ws.onerror = () => nein(new Error("keine Verbindung zur Seite")); }), warte(3000).then(() => { throw new Error("keine Verbindung zur Seite"); })]);
    return new Seite(ws);
  }
  rufe(methode, daten = {}, geduld = 8000) {
    const id = ++this.nr;
    this.ws.send(JSON.stringify({ id, method: methode, params: daten }));
    return Promise.race([new Promise((r) => this.offen.set(id, r)), warte(geduld).then(() => ({ error: { message: methode + ": keine Antwort" } }))]).then((m) => { if (m.error) throw new Error(m.error.message); return m.result; });
  }
  async wert(ausdruck, geduld) {
    const r = await this.rufe("Runtime.evaluate", { expression: ausdruck, awaitPromise: true, returnByValue: true }, geduld);
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  }
  text() { return this.wert("document.body.innerText.replace(/\\s*\\n+\\s*/g, ' | ')").catch((e) => `(${e.message})`); }
  erlaubnis() { return this.wert("Notification.permission").catch((e) => `(${e.message})`); }
  angemeldet() { return this.wert("navigator.serviceWorker.ready.then((r) => r.pushManager.getSubscription()).then((x) => x && x.endpoint.split('/')[2])"); }
  /** Mit dem Finger auf einen Knopf der Seite. */
  async tippe(wort) {
    const p = await this.wert(`(() => { const k = [...document.querySelectorAll("button, a, summary")].find((x) => x.innerText.includes(${JSON.stringify(wort)})); if (!k) return null; k.scrollIntoView({ block: "center" }); const r = k.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })()`);
    if (!p) return false;
    await this.rufe("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [p] });
    await this.rufe("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    return true;
  }
  /** Was die App selbst aufgeschrieben hat: ihr Prüfbericht ohne Code. */
  async bericht() {
    await this.wert('location.hash = "#mitteilungen"');
    return (await bis(() => this.wert('document.querySelector(".bericht")?.textContent'), 5)) || this.text();
  }
  zu() { this.ws.close(); }
}
async function seite(adresse, installiert, sekunden = 40) {
  return bis(async () => {
    const ziele = await (await fetch(`http://127.0.0.1:${TOR}/json`, { signal: AbortSignal.timeout(4000) })).json();
    for (const ziel of ziele.filter((x) => x.type === "page" && x.url.startsWith(adresse))) {
      const s = await Seite.an(ziel).catch(() => null);
      if (s && await s.wert(`matchMedia("(display-mode: standalone)").matches === ${installiert} && document.visibilityState === "visible"`, 2500).catch(() => false)) return s;
      s?.zu();
    }
    return null;
  }, sekunden);
}
const pakete = () => versuche(() => adb("shell", "pm", "list", "packages")).split("\n").map((z) => z.replace("package:", "").trim());
const mitteilungen = () => versuche(() => adb("shell", "dumpsys", "notification", "--noredact")).split("\n").filter((z) => /android\.title=/.test(z)).map((z) => z.replace(/.*android\.title=\w* ?\(?/, "").replace(/\)$/, "").trim());

/** Das Symbol „Signale“ auf dem Startbildschirm, notfalls auf einer weiteren Seite oder in der Liste aller Apps. */
async function symbol() {
  taste("HOME");
  await warte(1500);
  for (const wohin of ["Startbildschirm", "nächste Seite", "Liste aller Apps"]) {
    const k = lesen().find((x) => x.text === "Signale");
    if (k) return { ...k, wo: wohin };
    if (wohin === "Startbildschirm") adb("shell", "input", "swipe", 900, 1100, 150, 1100, 200);
    else { taste("HOME"); await warte(800); adb("shell", "input", "swipe", 540, 1900, 540, 500, 200); }
    await warte(1500);
  }
  return null;
}
async function oeffnen(adresse) {
  const k = await symbol();
  if (!k) return null;
  antippen(k);
  return seite(adresse, true, 40);
}
/** Auf die Frage von Android warten: was dort steht und wie lange es gedauert hat. */
async function frage(sekunden = 15) {
  const seit = Date.now(), liste = await bis(() => { const l = lesen(); return l.some((x) => JA.test(x.text)) && l; }, sekunden, 200);
  return liste && { ja: liste.find((x) => JA.test(x.text)), nein: liste.find((x) => NEIN.test(x.text)), wer: [...new Set(liste.map((x) => x.wer))].join(", "), text: `${seitWann(seit)} · ${worte(liste)}` };
}
const vorn = () => (versuche(() => adb("shell", "dumpsys", "window")).match(/mCurrentFocus=(.*)/) || [])[1] || "?";
/** „Zulassen“ antippen, auch noch einmal: Als Verknüpfung fragt erst die Seite und dann Chrome für sich selbst. */
async function zulassen(f, s) {
  for (let nummer = 1; f && nummer <= 3; nummer += 1) {
    antippen(f.ja);
    await warte(2000);
    bild("nach_zulassen");
    sage(`Nach „Zulassen“ vorn: ${vorn()} · Erlaubnis: ${await s.erlaubnis()}`);
    f = await frage(4);
    if (f) sage(`Noch eine Frage (${f.wer}): ${f.text}`);
  }
  if ((await s.erlaubnis()) !== "granted") sage(`Noch nicht erlaubt. Vorn: ${vorn()} · zu lesen: ${worte(lesen()) || "nichts"} · Seite: ${(await s.text()).slice(0, 200)}`);
}

const SPAM = /^(Möglicherweise Spam|Possible spam)/;
/** Chrome prüft auf Android jede Mitteilung mit einem eigenen Filter. Hier der Weg, den die App nennt: „Benachrichtigung anzeigen“ → „Immer zulassen“. */
async function spamErlauben() {
  adb("shell", "cmd", "statusbar", "expand-notifications");
  await warte(2000);
  bild("spam");
  for (const [nummer, wort] of [/^(Benachrichtigung(en)? anzeigen|Show notifications?)$/i, /^(Immer zulassen|Always allow)$/i].entries()) {
    let knopf = null;
    for (let i = 0; i < 6 && !knopf; i += 1) {
      const l = lesen();
      knopf = l.find((x) => wort.test(x.text));
      if (knopf) break;
      if (i === 0) sage(`Mitteilungen: ${worte(l)}`);
      // zugeklappt: erst die Gruppe öffnen, dann die einzelne Mitteilung
      const ziel = l.find((x) => SPAM.test(x.text)), auf = l.filter((x) => /^(Maximieren|Erweitern|Expand)/i.test(x.text)).sort((a, b) => Math.abs(a.y - (ziel?.y || 0)) - Math.abs(b.y - (ziel?.y || 0)))[0];
      if (auf) antippen(auf); else if (ziel) adb("shell", "input", "swipe", ziel.x, ziel.y, ziel.x, ziel.y + 500, 300);
      await warte(1500);
    }
    bild(nummer ? "immer_zulassen" : "spam_aufgeklappt");
    if (!knopf) { sage(`Knopf fehlt: ${wort} · zu lesen: ${worte(lesen())}`); break; }
    antippen(knopf);
    sage(`„${knopf.text}“ angetippt`);
    await warte(2500);
    if (nummer) { bild("danach_erlaubt"); sage(`Danach: ${worte(lesen())}`); adb("shell", "cmd", "statusbar", "collapse"); return true; }
  }
  adb("shell", "cmd", "statusbar", "collapse");
  return false;
}
const logcat = (muster, zeilen = 25) => versuche(() => adb("logcat", "-d", "-v", "time")).split("\n").filter((z) => muster.test(z)).slice(-zeilen).map((z) => "    " + z.slice(0, 260)).join("\n");

(async () => {
  const kind = spawn("python3", [path.join(__dirname, "app_umgebung.py"), "0", "--echt", "--https=" + RECHNER], { stdio: ["pipe", "pipe", "inherit"] }), weiss = {};
  const [adresse, code] = await new Promise((r) => readline.createInterface({ input: kind.stdout }).on("line", (z) => {
    const [wort, ...rest] = z.split(" ");
    if (wort === "TLS" || wort === "ZERTIFIKAT") weiss[wort] = rest[0];
    if (wort === "BEREIT") r(rest);
  }));
  const kennung = createHash("sha256").update(new X509Certificate(fs.readFileSync(weiss.ZERTIFIKAT)).publicKey.export({ type: "spki", format: "der" })).digest("base64");
  adb("reverse", `tcp:${weiss.TLS}`, `tcp:${weiss.TLS}`);
  adb("shell", `echo 'chrome --disable-fre --no-first-run --no-default-browser-check --host-resolver-rules="MAP ${RECHNER}:443 127.0.0.1:${weiss.TLS}" --ignore-certificate-errors-spki-list=${kennung}' > /data/local/tmp/chrome-command-line`);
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
  const knopf = await bis(async () => (await s.text()).includes("App installieren"), 15);
  sage(`Knopf „App installieren“: ${knopf ? "da" : "fehlt"} · ${(await s.text()).slice(0, 300)}`);

  // 2. Installieren. Ein frisches Chrome will vorher für sich selbst Benachrichtigungen: „Nein, danke“, denn das darf unserer App nicht schaden.
  // Manchmal kommt die Frage erst, wenn „Installieren“ schon angetippt ist, und wirft es weg. Dann noch einmal.
  const vorher = pakete(), KEINE = /^(Nein, danke|No thanks)$/i;
  for (let runde = 1; runde <= 3; runde += 1) {
    if (knopf) await s.tippe("App installieren");
    else { await tippe(/^(Google Chrome anpassen|Weitere Optionen|Customi[sz]e|More options)/i, 10); await tippe(/Startbildschirm|App installieren|Home screen|Install app/i, 10); }
    const getippt = await bis(() => {
      const l = lesen(), eigene = l.find((x) => KEINE.test(x.text)), ja = l.find((x) => /^(Installieren|Hinzufügen|Install|Add)$/i.test(x.text));
      if (eigene || ja) { sage("Fenster beim Installieren: " + worte(l)); bild(eigene ? "chrome_fragt" : "installieren"); antippen(eigene || ja); }
      return ja;
    }, 45, 1000);
    if (!getippt) { bild("kein_installieren"); sage("Zu sehen: " + worte(lesen())); }
    const quer = getippt && await bis(() => lesen().find((x) => KEINE.test(x.text)), 8, 1000);
    if (!quer) break;
    sage(`Chrome wirbt dazwischen für sich selbst (${runde}. Mal)`);
    antippen(quer);
    await warte(1500);
  }
  const los = Date.now(), neu = await bis(() => pakete().find((p) => !vorher.includes(p)), 90, 1500);
  sage(neu ? `Als richtige App installiert nach ${seitWann(los)}: ${neu}` : "Keine richtige App, höchstens eine Verknüpfung · zu sehen: " + worte(lesen()));
  if (!neu) console.log(logcat(/webapk/i));
  bild("installiert");
  await tippe(/^(Automatisch hinzufügen|Zum Startbildschirm hinzufügen|Add automatically|Add to home screen)$/i, neu ? 1 : 5);

  // 3. Vom Startbildschirm öffnen
  const icon = await symbol();
  bild("startbildschirm");
  if (!pruefe("Das Symbol „Signale“ ist auf dem Handy", icon, icon ? icon.wo : worte(lesen()))) throw new Error("Kein Symbol");
  antippen(icon);
  let a = await seite(adresse, true, 60);
  if (!pruefe("Vom Symbol aus geöffnet, ohne Leiste vom Browser", a)) { sage("Zu sehen: " + worte(lesen())); throw new Error("Die installierte App geht nicht auf"); }
  pruefe("Beim ersten Öffnen fehlt nur noch „Mitteilungen erlauben“", await bis(async () => (await a.text()).includes("Mitteilungen erlauben"), 25), `${await a.erlaubnis()} · ${(await a.text()).slice(0, 160)}`);
  bild("geoeffnet");

  // 4. Die Frage von Android wegwischen: Das darf nicht endlos laden
  await a.tippe("Mitteilungen erlauben");
  let f = await frage();
  pruefe("Android fragt nach den Mitteilungen", f, f ? `${f.wer} · ${f.text}` : `Zu sehen: ${worte(lesen())}`);
  bild("frage");
  if (f) {
    taste("BACK");
    const t = Date.now(), ruhig = await bis(async () => !(await a.wert('document.querySelector(".dreher")?.checkVisibility()')), 25);
    await warte(1000);
    pruefe("Frage weggewischt: Es dreht sich nichts mehr", ruhig, `${seitWann(t)} · ${await a.erlaubnis()} · ${(await a.text()).slice(0, 260)}`);
    bild("weggewischt");
    sage("Prüfbericht: " + (await a.bericht()).replace(/\n/g, " | "));
    await warte(500);
    bild("hilfe");

    // 5. Noch einmal, jetzt erlauben
    sage("Knöpfe: " + await a.wert('[...document.querySelectorAll("button")].map((x) => x.innerText.trim()).join(" | ")'));
    await a.tippe("Mitteilungen erlauben") || await a.tippe("Noch einmal versuchen");
    f = await frage();
    pruefe("Zweiter Versuch: Android fragt wieder", f, f ? f.text : `Zu sehen: ${worte(lesen())}`);
  }
  await zulassen(f, a);
  const erlaubt = Date.now(), abo = await bis(() => a.angemeldet(), 60);
  pruefe("Google hat das Handy angemeldet", abo, abo ? `${seitWann(erlaubt)} nach „Zulassen“, über ${abo}` : `${await a.erlaubnis()} · ${(await a.text()).slice(0, 300)}`);
  const da = await bis(() => mitteilungen().find((t) => t.includes("Verbunden!") || SPAM.test(t)), 60);
  pruefe("Echte Mitteilung ist angekommen", da, da ? `${seitWann(erlaubt)} nach „Zulassen“: ${da}` : `Auf dem Handy: ${mitteilungen().join(" | ") || "keine"}`);
  sage("Seite danach: " + (await a.text()).slice(0, 420));
  bild("geschafft");
  kind.stdin.write("alle\n");
  await warte(20000);
  sage("Jede Art Meldung einmal geschickt. Auf dem Handy: " + mitteilungen().filter(Boolean).join(" | "));
  if (mitteilungen().some((t) => SPAM.test(t))) {
    pruefe("Chrome hält etwas für Spam: „Benachrichtigung anzeigen“ und „Immer zulassen“ sind da", await spamErlauben());
    const vorherig = mitteilungen().filter((t) => SPAM.test(t)).length;
    kind.stdin.write("alle\n");
    await warte(20000);
    const jetzt = mitteilungen().filter(Boolean);
    pruefe("Danach versteckt Chrome nichts mehr", jetzt.filter((t) => SPAM.test(t)).length <= vorherig && jetzt.some((t) => t.includes("JETZT SHORT KAUFEN")), `${vorherig} vorher · ${jetzt.join(" | ")}`);
  } else sage("Chrome hat in diesem Lauf nichts für Spam gehalten (der Filter wird nach dem ersten Start erst geladen)");
  adb("shell", "cmd", "statusbar", "expand-notifications");
  await warte(2000);
  bild("mitteilungen");
  adb("shell", "cmd", "statusbar", "collapse");

  // 6. Später im Handy ausgeschaltet: Die App sagt es, sobald sie es erfährt. Dann der Weg, den sie zeigt:
  //    Symbol gedrückt halten → App-Info → Benachrichtigungen → einschalten → neu öffnen
  if (abo) {
    const traeger = neu || CHROME; // als Verknüpfung zeigt Chrome die Mitteilungen an
    a.zu();
    taste("HOME");
    adb("shell", "am", "force-stop", CHROME);
    adb("shell", "pm", "revoke", traeger, "android.permission.POST_NOTIFICATIONS");
    versuche(() => adb("shell", "pm", "clear-permission-flags", traeger, "android.permission.POST_NOTIFICATIONS", "user-set", "user-fixed"));
    a = await oeffnen(adresse);
    await warte(5000);
    const start = await a.text();
    // Als Verknüpfung verrät Chrome der Seite nicht, dass Android seine Mitteilungen gesperrt hat: „granted“, obwohl nichts zu sehen ist
    if ((await a.erlaubnis()) === "granted") sage("Später ausgeschaltet: Davon erfährt die App hier nichts");
    else {
      pruefe("Später ausgeschaltet: Die App sagt es gleich auf der Startseite", start.includes("Mitteilungen einschalten"), `${await a.erlaubnis()} · ${start.slice(0, 260)}`);
      bild("ausgeschaltet");
      await a.tippe("Mitteilungen einschalten");
      f = await frage(12);
      sage(f ? `Frage (${f.wer}): ${f.text}` : "Keine Frage · zu sehen: " + worte(lesen()));
      if (f) antippen(f.nein);
      await warte(2500);
      if (!/App-Info/.test(await a.text())) await a.tippe("Mitteilungen einschalten"); // von der Startseite aus führt der Hinweis zur Hilfe
      await warte(1000);
      const hilfe = await a.text();
      pruefe("Abgelehnt: Die App zeigt den Weg über die Einstellungen", hilfe.includes("App-Info"), `${await a.erlaubnis()} · ${hilfe.slice(0, 330)}`);
      bild("hilfe_danach");
    }
    a.zu();
    const k = await symbol();
    adb("shell", "input", "swipe", k.x, k.y, k.x, k.y, 1200);
    await warte(1500);
    sage("Symbol gedrückt halten: " + worte(lesen()));
    bild("gedrueckt");
    const info = await tippe(/^(App-Info|App info)$/i, 6);
    await warte(2500);
    sage("App-Info: " + worte(lesen()));
    bild("app_info");
    const zeile = await tippe(/^(Benachrichtigungen|Notifications)$/, 8);
    await warte(2500);
    const liste = lesen(), schalter = liste.find((x) => x.schalter);
    sage("Benachrichtigungen: " + worte(liste));
    bild("einstellungen");
    pruefe("Wie beschrieben: gedrückt halten → „App-Info“ → „Benachrichtigungen“ → Schalter", info && zeile && schalter && !schalter.an);
    if (schalter) antippen(schalter);
    await warte(1500);
    bild("eingeschaltet");
    const b = await oeffnen(adresse), auf = Date.now();
    const wieder = b && await bis(async () => (await b.erlaubnis()) === "granted" && !(await b.wert('location.hash = "#start"; document.body.innerText.includes("Mitteilungen einschalten")')) && b.angemeldet(), 45);
    pruefe("Neu geöffnet: Mitteilungen sind wieder an", wieder, `${seitWann(auf)} · ${b ? `${await b.erlaubnis()} · ${(await b.text()).slice(0, 200)}` : "geht nicht auf"}`);
    bild("wieder_da");
    kind.stdin.write("neu\n");
    const alarm = Date.now(), kam = await bis(() => mitteilungen().find((t) => t.includes("Nvidia")), 45);
    pruefe("Der nächste Alarm kommt an", kam, kam ? `${seitWann(alarm)} · ${kam}` : `Auf dem Handy: ${mitteilungen().join(" | ") || "keine"}`);
    taste("HOME");
    adb("shell", "cmd", "statusbar", "expand-notifications");
    await warte(2500);
    bild("alarm");
    adb("shell", "cmd", "statusbar", "collapse");
  }
  kind.stdin.write("ende\n");
  console.log(logcat(/NotificationPermission|webapk.*(?:permission|notif)/i, 12));
  console.log(`${pruefungen.filter(Boolean).length} von ${pruefungen.length} Prüfungen bestanden`);
  process.exit(pruefungen.every(Boolean) ? 0 : 1);
})().catch((e) => { console.error("ABBRUCH", e); bild("abbruch"); process.exit(2); });
