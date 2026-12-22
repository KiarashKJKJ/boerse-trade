// Probiert die App im Browser durch wie ein Mensch: Code eingeben, Mitteilungen erlauben, Meldung öffnen,
// Frage stellen, neue Meldung live, Push bei geschlossener App. Ohne Internet (tests/app_umgebung.py).
//
//   node tests/app_browser.cjs [chromium|webkit] [Ordner für Bilder] [Daten.json]
const { spawn } = require("node:child_process");
const path = require("node:path");
const readline = require("node:readline");
const playwright = require("playwright");

const [art = "chromium", bilder = "", daten = ""] = process.argv.slice(2);
const GERAET = { viewport: { width: 440, height: 956 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: "de-DE", timezoneId: "Europe/Berlin",
  userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1" };

const pruefungen = [];
/** Scrollen wie mit dem Finger: Die App weiß dann, dass der Nutzer selbst scrollt. */
const rolle = (s, y) => s.evaluate((y) => { dispatchEvent(new Event("touchstart")); scrollTo(0, y); }, y);
function pruefe(was, ok, info = "") {
  pruefungen.push(ok);
  console.log(`${ok ? "✅" : "❌"} ${was}${ok ? "" : "  " + info}`);
}

async function umgebung() {
  const kind = spawn("python3", [path.join(__dirname, "app_umgebung.py"), "0", ...(daten ? [daten] : [])], { stdio: ["pipe", "pipe", "inherit"] });
  const pushes = [], warten = [];
  let bereit;
  const start = new Promise((r) => { bereit = r; });
  readline.createInterface({ input: kind.stdout }).on("line", (z) => {
    if (z.startsWith("BEREIT ")) bereit(z.split(" ").slice(1));
    else if (z.startsWith("PUSH ")) { pushes.push(z.slice(5)); warten.splice(0).forEach((f) => f()); }
    else if (process.env.LAUT) console.log(z);
  });
  const [adresse, code] = await start;
  return { adresse, code, pushes, befehl: (b) => kind.stdin.write(b + "\n"),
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
  const Echt = window.WebSocket;
  window.WebSocket = new Proxy(Echt, { construct: (_, [url]) => (url.includes("yahoo") ? new Strom() : new Echt(url)) });
}

(async () => {
  const u = await umgebung();
  // „channel“: der vollständige Browser – die abgespeckte Variante kennt keine Mitteilungen
  const browser = await playwright[art].launch(art === "chromium" ? { channel: "chromium", args: ["--no-proxy-server"] } : {});
  const fehler = [];
  const seite = async (farbe, wahl) => {
    const k = await browser.newContext({ ...GERAET, colorScheme: farbe, ...(art === "chromium" ? { permissions: ["notifications"] } : {}) });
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
  const kurs = (s, symbol, preis, spaeter = 0) => s.evaluate(([sym, p, spaeter]) => { // protobuf wie bei Yahoo
    const zeit = BigInt(Date.now() + spaeter) * 2n, b = [10, sym.length, ...new TextEncoder().encode(sym), 21, ...new Uint8Array(new Float32Array([p]).buffer), 24];
    for (let z = zeit; ; z >>= 7n) { if (z < 128n) { b.push(Number(z)); break; } b.push(Number(z & 127n) | 128); }
    window.kursStrom.onmessage({ data: JSON.stringify({ type: "pricing", message: btoa(String.fromCharCode(...b)) }) });
  }, [symbol, preis, spaeter]);

  // 1. Im Browser geöffnet: Anleitung zum Installieren
  const s0 = await seite("light", { standalone: false, push: false });
  await s0.goto(u.adresse);
  await s0.getByRole("heading", { name: "Hol dir die App" }).waitFor();
  pruefe("Anleitung für den Home-Bildschirm", (await s0.locator(".schritte li").count()) === 4);
  await bild(s0, "installieren_hell");
  // … über den Link mit Code: Das Symbol auf dem Home-Bildschirm nimmt ihn mit
  await s0.goto("about:blank");
  await s0.goto(u.adresse + "#code=" + u.code);
  await s0.getByRole("heading", { name: "Hol dir die App" }).waitFor();
  const cookies = await s0.context().cookies(u.adresse);
  pruefe("Der Code aus dem Link kommt mit aufs Handy", cookies.length === 1 && cookies[0].value === u.code && cookies[0].expires < Date.now() / 1000 + 86500, JSON.stringify(cookies));
  await bild(s0, "installieren_mit_code");
  await s0.evaluate(() => { navigator.clipboard.writeText = async (t) => { window.kopiert = t; }; });
  await s0.getByRole("button", { name: /Code kopieren/ }).click();
  await s0.getByText("Kopiert.").waitFor();
  pruefe("Code lässt sich zur Sicherheit kopieren", (await s0.evaluate(() => window.kopiert)) === u.code);
  await s0.getByRole("button", { name: "Erst mal nur hier ansehen" }).click();
  await s0.getByRole("heading", { name: "Passt!" }).waitFor();
  await s0.context().close();

  // Neue App vom Home-Bildschirm: Safari gibt ihr nur die Cookies mit. Niemand muss tippen, auch beim zweiten Start nicht
  const sl = await seite("dark", { standalone: true, push: false });
  await sl.context().addCookies(cookies);
  await sl.goto(u.adresse);
  await sl.getByRole("heading", { name: "Passt!" }).waitFor();
  await sl.getByRole("button", { name: /Später|Los geht/ }).click();
  await sl.locator(".meldung").first().waitFor();
  await sl.goto("about:blank");
  await sl.goto(u.adresse);
  await sl.locator(".meldung").first().waitFor();
  pruefe("Neue App kennt den Code schon", (await sl.context().cookies(u.adresse)).length === 0 && (await sl.getByRole("heading", { name: "Passt!" }).count()) === 0, sl.url());
  await sl.evaluate(() => { location.hash = "code=falsch"; });
  await sl.waitForTimeout(1500);
  pruefe("Alter Link stört die eingerichtete App nicht", (await sl.locator(".meldung").count()) > 0 && !sl.url().includes("code="), sl.url());
  await sl.context().close();
  const sf = await seite("dark", { standalone: true, push: false });
  await sf.goto(u.adresse + "#code=gibtesnicht");
  await sf.getByRole("heading", { name: "Willkommen!" }).waitFor();
  pruefe("Falscher Code im Link: Die App fragt nach dem richtigen", (await sf.getByLabel("Dein Code").inputValue()) === "");
  await sf.evaluate((t) => { navigator.clipboard.readText = async () => t; }, `Hier ist er: ${u.adresse}#code=${u.code} `); // die ganze Nachricht kopiert
  await sf.getByRole("button", { name: "Kopierten Code einfügen" }).click();
  await sf.getByRole("heading", { name: "Passt!" }).waitFor();
  pruefe("Kopierter Link: ein Tipp genügt", true);
  await sf.context().close();

  // Das iPhone meldet „denied“, solange seine Frage noch auf dem Bildschirm steht (gesehen im Simulator, iOS 26.2)
  if (art === "chromium") { // Safari unter Linux kennt keine Mitteilungen
    const sw = await seite("dark", { standalone: true, push: true });
    await sw.addInitScript(() => {
      window.lage = "default";
      Object.defineProperty(Notification, "permission", { get: () => window.lage });
      PushManager.prototype.subscribe = () => { window.lage = "denied"; return new Promise((_, nein) => { window.ablehnen = () => nein(new DOMException("nein", "NotAllowedError")); }); };
    });
    await sw.clock.install();
    await sw.goto(u.adresse + "#code=" + u.code);
    await sw.getByRole("button", { name: "Mitteilungen erlauben" }).click();
    await sw.clock.runFor(60000);
    pruefe("Die App wartet, solange das Handy noch fragt", await sw.getByRole("heading", { name: "Passt!" }).isVisible());
    await sw.evaluate(() => { window.lage = "granted"; });
    await sw.clock.runFor(14000);
    const tipp = sw.locator("button.karte.tipp");
    pruefe("Erlaubt, aber Apple braucht lange: Es geht schon mal weiter", (await tipp.innerText()).includes("Einen Moment"), await tipp.innerText());
    await sw.clock.runFor(45000);
    pruefe("Keine Antwort von Apple: Die App sagt es und lässt noch einmal antippen", (await tipp.innerText()).includes("nur die Anmeldung bei Apple fehlt noch"), await tipp.innerText());
    await tipp.click();
    await sw.evaluate(() => window.ablehnen());
    await sw.clock.runFor(1000);
    pruefe("Abgelehnt: Die App sagt, wo man es wieder einschaltet", (await tipp.innerText()).includes("Einstellungen deines Handys"), await tipp.innerText());
    // Später doch erlaubt, in den Einstellungen des iPhones: Beim nächsten Öffnen meldet sich die App von selbst an
    await sw.clock.resume();
    await sw.context().addInitScript(() => { window.schonErlaubt = true; });
    const wieder = await sw.context().newPage(), vorher = u.pushes.length;
    wieder.setDefaultTimeout(9000);
    await wieder.goto(u.adresse);
    await wieder.locator(".meldung").first().waitFor();
    await u.naechsterPush(vorher).catch(() => {});
    pruefe("Erst in den Einstellungen erlaubt: Die App meldet sich beim Öffnen selbst an", u.pushes.length > vorher && (await wieder.locator("button.karte.tipp").count()) === 0, `${vorher} → ${u.pushes.length}`);
    await sw.context().close();
  }

  // 2. Installiert: Code, Mitteilungen
  const s = await seite("dark", { standalone: true, push: true });
  if (process.env.LAUT) s.on("console", (m) => console.log("  [Seite]", m.text()));
  await s.goto(u.adresse);
  await s.getByRole("heading", { name: "Willkommen!" }).waitFor();
  await s.getByLabel("Dein Code").fill("falsch");
  await s.getByRole("button", { name: "Weiter" }).click();
  await s.getByText("Der Code stimmt nicht").waitFor();
  await bild(s, "code");
  await s.getByLabel("Dein Code").fill("  https://ntfy.sh/" + u.code.toUpperCase() + " ");
  await s.evaluate(() => dispatchEvent(new Event("beforeinstallprompt", { cancelable: true }))); // Chrome bietet das Installieren an
  pruefe("Getippter Code bleibt stehen, wenn Chrome das Installieren anbietet", (await s.getByLabel("Dein Code").inputValue()).includes(u.code.toUpperCase()));
  await s.getByRole("button", { name: "Weiter" }).click();
  await s.getByRole("heading", { name: "Passt!" }).waitFor();
  pruefe("Code angenommen (auch als Link und groß geschrieben)", true);
  await bild(s, "passt");
  const vorher = u.pushes.length;
  if (art === "chromium") {
    await s.getByRole("button", { name: "Mitteilungen erlauben" }).click();
    const willkommen = JSON.parse(await u.naechsterPush(vorher));
    pruefe("Handy angemeldet, das System antwortet mit „Verbunden!“", willkommen.notification.title === "✅ Verbunden!", JSON.stringify(willkommen));
    pruefe("Push-Schlüssel richtig übergeben", await s.evaluate(() => window.pushWahl.sichtbar && window.pushWahl.laenge === 65));
  } else await s.getByRole("button", { name: /Später|Los geht/ }).click();

  // 3. Startseite mit Verlauf, offenem Trade und Live-Kurs
  await s.locator(".trade").first().waitFor();
  await s.locator(daten ? ".meldung" : ".meldung.runter, .meldung.hoch").first().waitFor();
  const sofort = await s.evaluate(() => { const f = [...document.querySelectorAll(".chart-flaeche")]; return [f.length, f.filter((x) => x.firstChild).length, getComputedStyle(document.getElementById("inhalt")).opacity]; });
  pruefe("Inhalt und Charts sind sofort da", sofort[0] > 0 && sofort[0] === sofort[1] && sofort[2] === "1", sofort.join(" / "));
  await s.waitForTimeout(400);
  pruefe("Meldungen im Verlauf", (await s.locator(".meldung").count()) >= 4);
  pruefe("Kerzen-Chart gezeichnet", (await s.locator(".meldung svg .kerze-hoch").count()) >= 2);
  pruefe("Live-Kurse abonniert", await s.evaluate(() => window.kursAbos.includes("NVDA") && window.kursAbos.includes("^IXIC") && window.kursAbos.includes("QQQ")));
  await bild(s, "start");
  const trade = s.locator(".trade").first(), alt = await trade.locator(".ergebnis").innerText();
  const symbol = (await trade.getAttribute("href")).split("=")[1];
  const { e, k } = await s.evaluate(async (sym) => (await Speicher.wert("stand")).p.find((p) => p.s === sym), symbol);
  await kurs(s, symbol, k + e * 0.002);
  await s.waitForTimeout(600);
  pruefe("Gewinn/Verlust läuft live mit", (await trade.locator(".ergebnis").innerText()) !== alt);
  const offen = await s.evaluate(async (sym) => (await Speicher.wert("stand")).p.find((p) => p.s === sym), symbol), gegen = offen.r === "SHORT" ? 1 : -1;
  pruefe("Knock-out: Abstand stimmt", /noch \d+,\d % entfernt/.test(await trade.innerText()), await trade.innerText());
  await kurs(s, symbol, offen.ko * (1 + gegen * 0.002));
  await s.waitForTimeout(600);
  pruefe("Knock-out erreicht: Die App sagt es klar", /erreicht, der Schein ist damit wertlos/.test(await trade.innerText()), await trade.innerText());
  await kurs(s, symbol, k + e * 0.002);
  if (bilder) { await rolle(s, 700); await s.waitForTimeout(200); await bild(s, "start_unten"); await rolle(s, 1700); await s.waitForTimeout(200); await bild(s, "start_tief"); await rolle(s, 0); }

  // 4. Meldung öffnen: großer Chart mit Fadenkreuz
  await rolle(s, 420);
  await s.waitForTimeout(100);
  const stelle = await s.evaluate(() => scrollY);
  await (daten ? s.locator(".meldung:has(.chart)") : s.locator(".meldung").filter({ hasText: "KAUFEN" })).first().evaluate((e) => e.click());
  await s.locator(".ganz .chart svg").waitFor();
  await s.waitForTimeout(350);
  const oben = await s.evaluate(() => scrollY);
  await bild(s, "signal");
  const flaeche = await s.locator(".chart-flaeche.fassbar").boundingBox(), werte = await s.locator(".chart-zeile").innerText();
  if (art === "chromium") {
    const cdp = await s.context().newCDPSession(s), ort = { x: flaeche.x + 120, y: flaeche.y + 120 };
    await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [ort] });
    await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: ort.x + 25, y: ort.y }] });
    await s.waitForTimeout(100);
    pruefe("Fadenkreuz zeigt die Kerze unter dem Finger", (await s.locator(".chart-zeile").innerText()) !== werte && await s.locator(".kreuz").getAttribute("visibility") === "visible");
    await bild(s, "fadenkreuz");
    await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  }
  await s.getByRole("button", { name: "Zurück" }).click();
  await s.waitForTimeout(350);
  const wieder = await s.evaluate(() => scrollY);
  pruefe("Meldung beginnt oben, „Zurück“ führt an dieselbe Stelle", stelle > 200 && oben < 3 && Math.abs(wieder - stelle) < 3, `${stelle} → ${oben} → ${wieder} px`);

  // 5. Frage stellen (vorher nach oben wischen: Sonst scrollt die App nach „Zurück“ noch an die alte Stelle, während der Test schon tippt)
  await rolle(s, 0);
  await s.getByRole("button", { name: "Stand jetzt" }).click();
  const t0 = Date.now();
  await s.getByText("Stand jetzt 17:05").first().waitFor();
  pruefe(`Antwort auf eine Frage nach ${((Date.now() - t0) / 1000).toFixed(1)} s`, Date.now() - t0 < 5000);
  await s.waitForTimeout(300);
  await bild(s, "antwort");

  // 6. Aktien und Detailseite
  await s.locator("#leiste a", { hasText: "Aktien" }).click();
  await s.locator(".zeile").first().waitFor();
  await bild(s, "aktien");
  await kurs(s, "NVDA", 150);
  await s.waitForTimeout(600);
  const nvda = s.locator(".zeile").filter({ hasText: "Nvidia" });
  pruefe("Live-Kurs in der Liste", (await nvda.innerText()).includes("150,00 $"), await nvda.innerText());
  await nvda.click();
  await s.locator(".ganz .preis.gross").waitFor();
  const platz = await s.locator(".chartkarte.warten").evaluate((e) => e.offsetHeight, null, { timeout: 1500 }).catch(() => 0);
  await s.getByText("🔎").or(s.getByText("NVDA +0,4 %")).first().waitFor();
  await s.waitForTimeout(500);
  pruefe("Aktien-Seite fragt das System von selbst", (await s.locator(".ganz .chart svg").count()) >= 1);
  await bild(s, "aktie");
  const takt = (seite, name) => seite.locator(".takte").getByRole("button", { name, exact: true }), sichtbar = (seite) => seite.locator(".chartkarte .chart:visible");
  if (!daten) { // alle Kerzenlängen laufen live mit, auch die gerade verdeckten. 1-Minuten-Kerzen holt die App erst, wenn man sie sehen will
    const gesehen = [];
    for (const [name, wort] of [["1 Min", "1-Minuten-Kerzen"], ["15 Min", "15-Minuten-Kerzen"], ["1 Std", "Stunden-Kerzen"], ["1 Tag", "Tages-Kerzen"], ["5 Min", "5-Minuten-Kerzen"]]) {
      await takt(s, name).click();
      await sichtbar(s).first().waitFor();
      await kurs(s, "NVDA", 150.5);
      await s.waitForTimeout(500);
      const kerzen = await sichtbar(s).evaluate((e) => e.querySelectorAll("path[class^=kerze]").length && [...e.querySelectorAll("path[class^=docht]")].map((p) => p.getAttribute("d").split("M").length - 1).reduce((a, b) => a + b));
      gesehen.push((await sichtbar(s).count()) === 1 && (await sichtbar(s).getAttribute("aria-label")).includes(` ${wort} von `) && (await sichtbar(s).locator(".t-kurs").textContent()) === "150,50"
        && (await takt(s, name).getAttribute("aria-pressed")) === "true" && kerzen >= 72 ? "ok" : `${name}: ${await sichtbar(s).count()} Charts, ${await sichtbar(s).first().getAttribute("aria-label")}, ${kerzen} Kerzen`);
      await bild(s, "kerzen_" + name.replace(" ", "").toLowerCase());
    }
    pruefe("Großer Chart: 1 Minute bis 1 Tag, alle live", gesehen.every((x) => x === "ok"), gesehen.join(" | "));
    const hoehe = await s.locator(".chartkarte").evaluate((e) => e.offsetHeight), luecke = await s.evaluate(() => document.querySelector(".chartkarte").getBoundingClientRect().top - document.querySelector(".aktie .preis").getBoundingClientRect().bottom);
    pruefe("Der Chart steht direkt unter dem Kurs, und beim Laden springt nichts", luecke < 60 && (!platz || Math.abs(platz - hoehe) < 12), `Lücke ${Math.round(luecke)} px, Platzhalter ${platz} px, Karte ${hoehe} px`);
    pruefe("TradingView lädt erst auf Wunsch", (await s.locator(".tv").count()) === 0 && await s.locator("summary", { hasText: "TradingView" }).isVisible());
  }
  if (!daten) { // der eigene Chart läuft mit dem Live-Kurs weiter, auch über einen frischen Stand hinweg
    const chart = s.locator(".ganz .chart").first(), kerzen = () => chart.evaluate((e) => e.querySelectorAll(".docht-hoch, .docht-runter").length && [...e.querySelectorAll("path[class^=docht]")].map((p) => p.getAttribute("d").split("M").length - 1).reduce((a, b) => a + b));
    const vorher = await kerzen();
    await kurs(s, "NVDA", 151.25);
    await s.waitForTimeout(500);
    const mit = `${await chart.locator(".t-kurs").textContent()} ${await chart.locator(".chart-zeile").innerText()}`;
    await kurs(s, "NVDA", 149.5, 5 * 60000);
    await s.waitForTimeout(500);
    const danach = await chart.locator(".chart-zeile").innerText(), anzahl = await kerzen();
    u.befehl("stand");
    await s.waitForTimeout(900);
    const spaeter = await s.locator(".ganz .chart-zeile").first().innerText();
    pruefe("Eigener Chart läuft live mit", mit.startsWith("151,25") && /● Live.*Hoch 151,25/s.test(mit) && /Eröffnung 149,50.*Hoch 149,50/s.test(danach) && anzahl === vorher && spaeter === danach,
      `${mit} | ${danach} | ${vorher} → ${anzahl} Kerzen | ${spaeter}`.replace(/\n/g, " "));
    await bild(s, "aktie_live");
  }
  if (!daten) { // Fokus und „Bin drin“: dieselben Tipps wie auf die Knöpfe in ntfy
    const knopf = (name) => s.locator("#inhalt").getByRole("button", { name, exact: true }), an = (k) => k.getAttribute("aria-pressed");
    pruefe("Nvidia ist schon im Fokus", (await an(knopf("Nvidia im Fokus"))) === "true");
    await knopf("Bin Long").click();
    await s.getByRole("heading", { name: "Welchen Hebel hat dein Schein?" }).waitFor();
    pruefe("Eigener Kauf gilt nur für dieses Handy", (await s.getByText("Nur für dein Handy").count()) === 1);
    pruefe("Einstieg, Ziel und Stop stehen sofort im Chart", /Einstieg .*Ziel .*Stop /.test(await sichtbar(s).first().getAttribute("aria-label")), await sichtbar(s).first().getAttribute("aria-label"));
    await bild(s, "bin_drin");
    if (bilder) { await rolle(s, 420); await bild(s, "bin_drin_unten"); await rolle(s, 0); }
    await knopf("100x").click();
    await s.locator(".hebel [aria-pressed=true]", { hasText: "100x" }).waitFor();
    pruefe("Eigener Hebel wird übernommen", (await s.locator(".hebel [aria-pressed=true]").count()) === 1 && /100x/.test(await s.locator(".trade").first().innerText()));
    await s.locator("#leiste a", { hasText: "Signale" }).click();
    await s.getByRole("heading", { name: "Selbst gekauft" }).waitFor();
    pruefe("Startseite zeigt Fokus und eigenen Kauf", /Nvidia/.test(await s.locator(".fokus").innerText()) && (await s.locator(".trade").count()) === 2);
    await rolle(s, 0);
    await bild(s, "start_eigen");
    await s.locator("#leiste a", { hasText: "Aktien" }).click();
    await knopf("Tesla im Fokus").click();
    await s.locator(".stern[aria-pressed=true]").nth(1).waitFor();
    const oben = await s.locator(".zeile .wer").allInnerTexts();
    pruefe("Stern: Tesla kommt in den Fokus und steht oben", /Nvidia/.test(oben[0]) && /Tesla/.test(oben[1]) && /Selbst gekauft: Long/.test(oben[0]), oben.slice(0, 3).join(" | "));
    await bild(s, "aktien_fokus");
    await s.locator(".zeile .zu").first().click();
    await knopf("❌ Bin raus").click();
    await knopf("Bin Short").waitFor();
    pruefe("Bin raus: die Position ist weg", (await s.locator(".hebel").count()) === 0);
    const reihe = await s.locator(".knoepfe .knopf").evaluateAll((l) => l.map((x) => Math.round(x.getBoundingClientRect().top)));
    pruefe("Fokus, Long und Short stehen in einer Reihe", reihe.length === 3 && new Set(reihe).size === 1, reihe.join(" "));
    await s.locator("#leiste a", { hasText: "Signale" }).click(); // auch direkt am Kaufsignal
    await rolle(s, 0);
    await s.locator(".meldung.runter").first().click();
    await knopf("✅ Bin drin").click();
    await s.locator("#hinweis a").click();
    await s.getByRole("heading", { name: "Welchen Hebel hat dein Schein?" }).waitFor();
    pruefe("„Bin drin“ unter dem Kaufsignal", /Broadcom[^]*SHORT/.test(await s.locator(".trade").first().innerText()));
    await knopf("❌ Bin raus").click();
    await knopf("Bin Short").waitFor();
  }
  if (bilder) { await rolle(s, 720); await s.waitForTimeout(300); await bild(s, "aktie_unten"); }

  // 7. Trades und Einstellungen
  await s.locator("#leiste a", { hasText: "Trades" }).click();
  await s.getByText("Papierdepot").first().waitFor();
  await s.getByText("716 Handelstagen").waitFor();
  await bild(s, "trades");
  await s.locator("#leiste a", { hasText: "Mehr" }).click();
  await s.getByRole("heading", { name: "Mitteilungen" }).waitFor();
  await bild(s, "mehr");
  if (art === "chromium") {
    pruefe("Anmeldung vom System bestätigt", await s.getByText("✅ Eingeschaltet auf diesem Gerät").count() === 1);
    await s.getByRole("switch", { name: "Marktupdates" }).click();
    await s.waitForTimeout(400);
    pruefe("Kategorie abgeschaltet und gemerkt", (await s.evaluate(() => Speicher.wert("aus"))).includes("markt"));
  }

  // 8. Neue Meldung, während die App offen ist
  await s.locator("#leiste a", { hasText: "Signale" }).click();
  await s.locator(".schnellreihe").waitFor();
  await s.waitForTimeout(100);
  await rolle(s, 900);
  await s.waitForTimeout(200);
  u.befehl("neu");
  await s.getByRole("button", { name: /1 neue Meldung/ }).waitFor();
  pruefe("Neue Meldung meldet sich, ohne beim Lesen zu stören", (await s.evaluate(() => scrollY)) > 500);
  await bild(s, "neue_meldung");
  await s.getByRole("button", { name: /1 neue Meldung/ }).click();
  await s.getByText("Nvidia −1,2 % in 4 Minuten").first().waitFor();

  // 9. Push bei geschlossener App (wie Android/Chrome; das iPhone zeigt dieselbe Nachricht selbst an)
  if (art === "chromium") {
    const inhalt = JSON.parse(u.pushes.at(-1));
    pruefe("Push enthält Titel, Text, Chart und Adresse", inhalt.notification.title.startsWith("⚡ Nvidia") && inhalt.notification.data.c && inhalt.notification.navigate.includes("#m="));
    inhalt.notification.data.i = "push-test"; inhalt.notification.title = "⚡ Test-Push"; inhalt.notification.navigate = u.adresse + "#m=push-test";
    const ctx = s.context(), steuerung = await ctx.newCDPSession(s);
    let kennung = "";
    steuerung.on("ServiceWorker.workerRegistrationUpdated", (r) => { kennung = r.registrations.at(-1)?.registrationId || kennung; });
    await steuerung.send("ServiceWorker.enable");
    await s.waitForTimeout(300);
    await steuerung.send("ServiceWorker.deliverPushMessage", { origin: new URL(u.adresse).origin, registrationId: kennung, data: JSON.stringify(inhalt) });
    await s.waitForTimeout(900);
    const gezeigt = await s.evaluate(async () => (await (await navigator.serviceWorker.ready).getNotifications()).map((n) => n.title));
    pruefe("Mitteilung wird angezeigt", gezeigt.includes("⚡ Test-Push"), JSON.stringify(gezeigt));
    await s.goto(u.adresse + "#m=push-test");
    await s.getByRole("heading", { name: "Test-Push" }).waitFor();
    pruefe("Antippen öffnet genau diese Meldung mit Chart", (await s.locator(".ganz .chart svg").count()) === 1);
  }

  // 10. Neustart: alles noch da, auch ohne Netz
  await s.waitForTimeout(300);
  await s.context().setOffline(true);
  await s.goto(u.adresse + "#start").catch(() => {});
  await s.reload().catch((x) => fehler.push("offline: " + x.message));
  await s.locator(".meldung").first().waitFor({ timeout: 8000 }).catch(() => {});
  pruefe("Startet ohne Netz und zeigt den Verlauf", (await s.locator(".meldung").count()) >= 4);
  await s.context().setOffline(false);
  await s.context().close();

  // 11. Helles Design
  const h = await seite("light", { standalone: true, push: true });
  await h.goto(u.adresse);
  await h.getByLabel("Dein Code").fill(u.code);
  await h.getByRole("button", { name: "Weiter" }).click();
  await h.getByRole("button", { name: /Später|Los geht/ }).click();
  await h.locator(".trade").first().waitFor();
  await h.waitForTimeout(500);
  await bild(h, "start_hell");
  if (bilder) {
    await rolle(h, 800); await h.waitForTimeout(200); await bild(h, "start_hell_unten");
    await h.goto(u.adresse + "#aktien"); await h.waitForTimeout(400); await bild(h, "aktien_hell");
    await h.goto(u.adresse + "#mehr"); await h.waitForTimeout(400); await bild(h, "mehr_hell");
  }
  if (!daten) { // zweites Handy: Was ein Freund in seiner App einträgt, taucht hier nicht auf
    const freund = await seite("dark", { standalone: true, push: false }), knopf = (seite, name) => seite.locator("#inhalt").getByRole("button", { name, exact: true });
    await freund.goto(u.adresse);
    await freund.getByLabel("Dein Code").fill(u.code);
    await freund.getByRole("button", { name: "Weiter" }).click();
    await freund.getByRole("button", { name: /Später|Los geht/ }).click();
    await freund.locator(".trade").first().waitFor();
    await freund.goto(u.adresse + "#aktie=NVDA");
    await knopf(freund, "Bin Long").click();
    await knopf(freund, "❌ Bin raus").waitFor();
    await h.goto(u.adresse + "#start"); // sein Stand kommt bei allen an
    const angekommen = await h.waitForFunction(async () => (await Speicher.wert("stand")).dr?.length === 1).then(() => true, () => false);
    await h.goto(u.adresse + "#aktie=NVDA");
    await knopf(h, "Bin Long").waitFor();
    pruefe("Der Kauf eines Freundes bleibt auf seinem Handy", angekommen && (await h.locator(".hebel").count()) === 0 && (await h.getByText("Selbst gekauft").count()) === 0);
    await sichtbar(h).first().waitFor();
    await takt(h, "1 Std").click();
    await h.waitForTimeout(250);
    await h.goto("about:blank");
    await h.goto(u.adresse + "#aktie=NVDA");
    await sichtbar(h).first().waitFor();
    pruefe("Die App merkt sich die Kerzenlänge", /Stunden-Kerzen/.test(await sichtbar(h).first().getAttribute("aria-label")), await sichtbar(h).first().getAttribute("aria-label"));
    if (bilder) { await h.waitForTimeout(400); await bild(h, "aktie_hell"); }
    await knopf(freund, "❌ Bin raus").click();
    await knopf(freund, "Bin Short").waitFor();
    await freund.context().close();
  }
  if (!daten) { // nach langer Pause direkt auf der Aktien-Seite: Sobald das System sich meldet, kommen frische Kerzen von selbst
    await h.evaluate(async () => { const st = await Speicher.wert("stand"); await Speicher.setze("stand", { ...st, t: st.t - 7200 }); });
    await h.goto("about:blank");
    await h.goto(u.adresse + "#aktie=AAPL");
    pruefe("Nach langer Pause holt die Aktien-Seite von selbst frische Kerzen", await h.locator(".ganz .chart svg:visible").first().waitFor().then(() => true, () => false));
  }
  if (!daten) { // nachts schläft das System: Dann stehen die eigenen Charts vom Feierabend da und nicht der verzögerte von TradingView
    u.befehl("nacht");
    const n = await seite("dark", { standalone: true, push: false });
    await n.addInitScript(() => { const uhr = Date.now, spaeter = location.hash.includes("code=") ? 3 * 3600e3 : 0; Date.now = () => uhr() + spaeter; });
    await n.goto(u.adresse + "#code=" + u.code);
    await n.getByRole("button", { name: /Später|Los geht/ }).click();
    await n.locator(".meldung").first().waitFor();
    await n.evaluate(() => { location.hash = "aktie=META"; });
    await sichtbar(n).first().waitFor();
    await takt(n, "1 Tag").click();
    const satz = await n.locator(".chartkarte > p.leise").innerText();
    pruefe("Nachts steht der eigene Chart vom Feierabend da", /^Stand: .*Live geht es weiter, sobald das System läuft/.test(satz) && (await n.locator(".tv").count()) === 0
      && /Tages-Kerzen/.test(await sichtbar(n).first().getAttribute("aria-label")), satz);
    await bild(n, "nacht");
    // Am Morgen geöffnet: Erst steht noch der Chart von gestern da, dann meldet sich das System
    await n.evaluate(async () => { const st = await Speicher.wert("stand"); await Speicher.setze("stand", { ...st, t: st.t - 7200 }); });
    await n.goto("about:blank");
    await n.goto(u.adresse + "#aktie=META");
    await sichtbar(n).first().waitFor();
    const wach = await n.locator(".chartkarte > p.leise").waitFor({ state: "hidden" }).then(() => true, () => false);
    await n.waitForTimeout(600);
    await kurs(n, "META", 641.5);
    const lebt = await sichtbar(n).locator(".chart-zeile").filter({ hasText: "● Live" }).waitFor().then(() => true, () => false);
    pruefe("Morgens läuft er von selbst wieder live", wach && lebt);
    u.befehl("feierabend");
    pruefe("Feierabend: Die App weiß sofort, dass das System schläft", await n.locator(".zustand", { hasText: "Verbunden" }).waitFor().then(() => n.locator(".chartkarte > p.leise").isVisible(), () => false));
    await n.context().close();
  }
  const breite = await h.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  pruefe("Nichts ragt seitlich heraus", breite <= 0, `${breite} px`);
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
})().catch((e) => { console.error("ABBRUCH", e); process.exit(2); });
