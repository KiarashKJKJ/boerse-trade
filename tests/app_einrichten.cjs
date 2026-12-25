// Die App einrichten: Link öffnen, installieren (iPhone, Android, aus einem Messenger), Mitteilungen einschalten, auch wenn
// das Handy, Apple oder Google dabei nie antwortet. Ohne Internet (tests/app_umgebung.py).
//
//   node tests/app_einrichten.cjs [chromium|webkit] [Ordner für Bilder]
const { ANDROID, GERAET, attrappen, aufbau } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {}; // zeigt bei einem Abbruch, wie weit es gekommen ist

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;

  // Im Browser geöffnet: Anleitung zum Installieren
  const s0 = await seite("light", { standalone: false, push: false });
  await s0.goto(u.adresse);
  await s0.getByRole("heading", { name: "Hol dir die App" }).waitFor();
  pruefe("Anleitung für den Home-Bildschirm", (await s0.locator(".schritte li").count()) === 4);
  const s27 = await seite("dark", { standalone: false, push: false, browser: GERAET.userAgent.replace("Version/26", "Version/27") });
  await s27.goto(u.adresse);
  const erste = (s) => s.locator(".schritte li").first().innerText(), [neu, alt] = [await erste(s27), await erste(s0)];
  pruefe("Sie nennt den Knopf, den Safari wirklich hat: ab iOS 27 ≡, davor •••", neu.includes("≡") && !neu.includes("•••") && alt.includes("•••") && !alt.includes("≡"), `${neu} / ${alt}`);
  await bild(s27, "installieren_ios27");
  await s27.context().close();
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

  // Kurz nach dem Veröffentlichen kann auf dem Server eine Datei fehlen. Gespeichert ist beim ersten Öffnen noch nichts
  const sg = await seite("dark", { standalone: true, push: false });
  u.befehl("github fehlt");
  await u.lage(); // der Befehl davor ist damit erledigt
  await sg.goto(u.adresse + "#code=" + u.code);
  await sg.waitForTimeout(2000);
  const wartet = await sg.getByText("Einen Moment …").isVisible();
  u.befehl("github geht");
  pruefe("Beim ersten Öffnen fehlt kurz eine Datei: Die App gibt nicht auf", wartet && await sg.getByRole("heading", { name: "Passt!" }).waitFor().then(() => true, () => false));
  await sg.context().close();

  // Android: derselbe Link. Chrome installiert die App auf Knopfdruck, und sie hat denselben Speicher wie Chrome
  const sa = await seite("light", { standalone: false, push: false, android: true });
  await sa.goto(u.adresse + "#code=" + u.code);
  await sa.getByRole("heading", { name: "Hol dir die App" }).waitFor();
  await sa.evaluate(async () => { while (!(await Speicher.wert("schluessel"))) await new Promise((r) => setTimeout(r, 50)); });
  pruefe("Android: drei Schritte, und der Code steht nicht mehr in der Adresse", (await sa.locator(".schritte li").count()) === 3 && !sa.url().includes("code="), sa.url());
  await bild(sa, "android_schritte");
  await sa.evaluate(() => dispatchEvent(Object.assign(new Event("beforeinstallprompt"), { prompt: () => { window.gefragt = true; } })));
  await sa.getByRole("button", { name: "App installieren" }).click();
  pruefe("Android: „App installieren“ ist nur ein Tipp", await sa.evaluate(() => window.gefragt === true));
  await bild(sa, "android_knopf");
  const eigene = await sa.context().newPage(); // vom Startbildschirm geöffnet
  eigene.setDefaultTimeout(15000);
  await eigene.addInitScript(attrappen, { standalone: true, push: true });
  if (art === "chromium") await eigene.addInitScript(() => Object.defineProperty(Notification, "permission", { get: () => (window.schonGefragt ? "granted" : "default") }));
  await eigene.goto(u.adresse);
  if (art === "chromium") { // Safari unter Linux kennt keine Mitteilungen
    await eigene.getByRole("heading", { name: "Passt!" }).waitFor();
    const vorher = u.pushes.length;
    await eigene.getByRole("button", { name: "Mitteilungen erlauben" }).click();
    await eigene.evaluate(() => { window.schonGefragt = true; });
    await u.naechsterPush(vorher).catch(() => {});
    pruefe("Android: Beim ersten Öffnen fehlt nur noch „Mitteilungen erlauben“", u.pushes.length > vorher && (await eigene.locator("button.karte.tipp").count()) === 0, `${vorher} → ${u.pushes.length}`);
    await eigene.getByRole("heading", { name: "Geschafft!" }).waitFor();
    pruefe("… und danach steht da, was bei „Möglicherweise Spam“ hilft", /Benachrichtigung anzeigen[^]*Immer zulassen/.test(await eigene.locator("#inhalt").innerText()));
    await bild(eigene, "android_spam");
    await eigene.getByRole("button", { name: "Los geht’s" }).click();
    await eigene.reload(); // die Frage kommt nur einmal
  }
  await eigene.locator(".meldung").first().waitFor();
  pruefe("Android: Die App kennt den Code nach dem Installieren schon", (await eigene.getByLabel("Dein Code").count()) === 0 && (await eigene.getByRole("heading", { name: "Passt!" }).count()) === 0 && (await eigene.locator("#leiste a").count()) === 5, eigene.url());
  await sa.context().close();

  // Der Link ging in einem Messenger auf statt im richtigen Browser: Die Seite sagt es, und der Code bleibt in der Adresse, damit er mitkommt
  for (const [wo, wahl] of [["Safari", { browser: GERAET.userAgent.replace(/ Version.*? Mobile/, " Mobile").replace(/ Safari.*/, "") }],
    ["Chrome", { android: true, browser: ANDROID.userAgent.replace("K)", "SM-S931B Build/AP3A; wv)") }]]) {
    const sm = await seite("light", { standalone: false, push: false, ...wahl });
    await sm.goto(u.adresse + "#code=" + u.code);
    await sm.getByRole("heading", { name: "Hol dir die App" }).waitFor();
    const hinweis = sm.getByText(`Öffne diese Seite zuerst in ${wo}`);
    pruefe(`Link in einem Messenger geöffnet: Es geht in ${wo} weiter`, (await hinweis.count()) === 1 && (await hinweis.boundingBox()).y < (await sm.locator(".schritte").boundingBox()).y && sm.url().endsWith("#code=" + u.code), sm.url());
    if (wo === "Chrome") await bild(sm, "messenger");
    await sm.context().close();
  }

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
    pruefe("Die App wartet, solange das Handy noch fragt", await sw.getByRole("heading", { name: "Passt!" }).isVisible() && await sw.getByText("Keine Frage zu sehen?").isVisible());
    await sw.evaluate(() => { window.lage = "granted"; });
    await sw.clock.runFor(14000);
    const tipp = sw.locator("button.karte.tipp");
    pruefe("Erlaubt, aber Apple braucht lange: Es geht schon mal weiter", (await tipp.innerText()).includes("Einen Moment"), await tipp.innerText());
    await sw.clock.runFor(45000);
    pruefe("Keine Antwort von Apple: Die App sagt es und lässt noch einmal antippen", (await tipp.innerText()).includes("nur die Anmeldung bei Apple fehlt noch"), await tipp.innerText());
    await tipp.click();
    await sw.getByRole("heading", { name: "Mitteilungen einschalten" }).waitFor();
    pruefe("… und zeigt dabei, was hilft", (await sw.locator(".schritte li").count()) === 3 && (await sw.locator(".dreher").count()) === 1, await sw.locator("#inhalt").innerText());
    await sw.evaluate(() => window.ablehnen());
    await sw.clock.runFor(1000);
    pruefe("Abgelehnt: Die App zeigt den Weg in die Einstellungen", (await sw.locator(".schritte li").count()) === 3 && /iPhone-Einstellungen/.test(await sw.locator(".schritte").innerText()) && (await sw.locator(".dreher").count()) === 0, await sw.locator("#inhalt").innerText());
    await sw.getByRole("button", { name: "Zur App" }).click();
    await sw.clock.runFor(1000);
    pruefe("… und erinnert auf der Startseite daran", (await tipp.innerText()).includes("Einstellungen deines Handys"), await tipp.innerText());
    // Später doch erlaubt, in den Einstellungen des iPhones: Beim nächsten Öffnen meldet sich die App von selbst an
    await sw.clock.resume();
    await sw.context().addInitScript(() => { window.schonErlaubt = true; });
    const wieder = await sw.context().newPage(), vorher = u.pushes.length;
    wieder.setDefaultTimeout(15000);
    await wieder.goto(u.adresse);
    await wieder.locator(".meldung").first().waitFor();
    await u.naechsterPush(vorher).catch(() => {});
    pruefe("Erst in den Einstellungen erlaubt: Die App meldet sich beim Öffnen selbst an", u.pushes.length > vorher && (await wieder.locator("button.karte.tipp").count()) === 0, `${vorher} → ${u.pushes.length}`);
    await sw.context().close();

    // Langsames Netz beim ersten Öffnen: Fragen kann das iPhone erst, wenn die App ganz geladen ist. Und ein paar Mal fragt es dann trotzdem nicht
    const lahm = async (stumm, erlaubt = false) => {
      const x = await seite("dark", { standalone: true, push: true });
      await x.addInitScript(({ oft, erlaubt }) => {
        const da = navigator.serviceWorker.ready, spaet = new Promise((r) => { window.geladen = () => da.then(r); }), anmelden = PushManager.prototype.subscribe;
        Object.defineProperty(navigator.serviceWorker, "ready", { get: () => spaet });
        window.lage = "default";
        window.versuche = 0;
        Object.defineProperty(Notification, "permission", { get: () => window.lage });
        PushManager.prototype.subscribe = function (...a) {
          window.versuche += 1;
          if (erlaubt) window.lage = "granted";
          if (window.versuche <= oft) return Promise.reject(new DOMException("ohne Frage", "NotAllowedError"));
          window.lage = "granted";
          return anmelden.apply(this, a);
        };
        window.hinweise = [];
        document.addEventListener("DOMContentLoaded", () => {
          const h = document.getElementById("hinweis");
          new MutationObserver(() => window.hinweise.push(h.textContent)).observe(h, { childList: true });
        });
      }, { oft: stumm, erlaubt });
      await x.clock.install();
      await x.goto(u.adresse + "#code=" + u.code);
      await x.clock.runFor(6000); // so lange wartet die App höchstens, bevor es weitergeht
      await x.getByRole("heading", { name: "Passt!" }).waitFor();
      return { x, knopf: x.locator(".knopf.haupt"), tippen: () => x.getByRole("button", { name: "Mitteilungen erlauben" }).click(), noch: x.getByText("Dein Handy hat nicht gefragt. Tippe bitte noch einmal.") };
    };
    const l1 = await lahm(1), zuerst = [await l1.knopf.innerText(), await l1.knopf.isDisabled()];
    await bild(l1.x, "laedt_noch");
    await l1.x.evaluate(() => window.geladen());
    await l1.x.getByRole("button", { name: "Mitteilungen erlauben" }).waitFor();
    pruefe("Langsames Netz: „Mitteilungen erlauben“ geht erst, wenn die App fertig geladen ist", zuerst[0].trim() === "Einen Moment …" && zuerst[1] && !(await l1.knopf.isDisabled()), zuerst.join(" "));
    await l1.tippen();
    await l1.noch.waitFor();
    await bild(l1.x, "nicht_gefragt");
    pruefe("Das iPhone fragt nicht: Die Seite bleibt da, und der Knopf geht wieder", !(await l1.knopf.isDisabled()) && await l1.x.getByRole("heading", { name: "Passt!" }).isVisible() && await l1.x.locator("#hinweis").isHidden(), await l1.x.locator("#hinweis").innerText());
    await l1.tippen();
    await l1.x.locator(".meldung").first().waitFor();
    pruefe("… beim zweiten Mal klappt es", (await l1.x.locator("button.karte.tipp").count()) === 0 && (await l1.x.evaluate(() => window.versuche)) === 2);
    await l1.x.context().close();
    const l3 = await lahm(9);
    await l3.x.evaluate(() => window.geladen());
    for (let nr = 0; nr < 2; nr += 1) {
      await l3.tippen();
      await l3.x.waitForFunction((n) => window.versuche === n && !document.querySelector(".knopf.haupt").disabled, nr + 1);
    }
    await l3.tippen();
    await l3.x.locator("button.karte.tipp").waitFor();
    pruefe("Es fragt nie: Nach dem dritten Mal geht es ohne weiter, und die Startseite erinnert daran", (await l3.x.locator("button.karte.tipp").innerText()).includes("Mitteilungen einschalten"), await l3.x.locator("button.karte.tipp").innerText());
    await l3.x.context().close();

    // Gleich nach „Erlauben“ meldet das iPhone manchmal noch „nicht erlaubt“ (gesehen im Simulator, iOS 26.5): Die App versucht es selbst weiter
    const l5 = await lahm(2, true);
    await l5.x.evaluate(() => window.geladen());
    await l5.tippen();
    await l5.x.getByText("Erlaubt. Apple meldet dein Handy gerade an.").waitFor();
    await bild(l5.x, "meldet_an");
    await l5.x.clock.runFor(6000);
    await l5.x.locator(".meldung").first().waitFor();
    const gesagt = await l5.x.evaluate(() => window.hinweise);
    pruefe("Erlaubt, aber die Anmeldung hakt kurz: Die App versucht es selbst noch einmal", (await l5.x.evaluate(() => window.versuche)) === 3 && (await l5.x.locator("button.karte.tipp").count()) === 0 && gesagt.length === 1 && gesagt[0].includes("Mitteilungen sind an"), gesagt.join(" / "));
    await l5.x.context().close();
    const l6 = await lahm(99, true);
    await l6.x.evaluate(() => window.geladen());
    await l6.tippen();
    await l6.x.clock.runFor(6000);
    await l6.x.locator("button.karte.tipp").waitFor();
    const [sagt, karte] = [await l6.x.evaluate(() => window.hinweise), await l6.x.locator("button.karte.tipp").innerText()];
    pruefe("… klappt es dreimal nicht, sagt sie, woran es liegt, und nicht „nicht erlaubt“", sagt.length === 1 && sagt[0].includes("Apple konnte dein Handy nicht anmelden") && karte.includes("Fast geschafft"), `${sagt.join(" / ")} · ${karte}`);
    await l6.x.context().close();
  }

  // Android (gemeldet von einem Freund: „Es lädt die ganze Zeit“): Chrome bekommt auf seine Frage manchmal nie eine Antwort, und auch Googles
  // Anmeldung kann hängen. Die App dreht sich dann nicht ewig, sondern zeigt, was hilft
  if (art === "chromium") {
    const android = async (farbe, vorher) => {
      const x = await seite(farbe, { standalone: true, push: true, android: true });
      await x.addInitScript(() => {
        window.lage = "default";
        window.fragen = [];
        window.schonErlaubt = true;
        Object.defineProperty(Notification, "permission", { get: () => window.lage });
        Notification.requestPermission = () => new Promise((ja) => {
          if (window.lage !== "default") return ja(window.lage);
          const antworten = (wort) => { window.lage = wort; ja(wort); };
          window.fragen.push(antworten);
          if (window.sofort) antworten(window.sofort);
          return null;
        });
        const frage = navigator.permissions.query.bind(navigator.permissions), anmelden = PushManager.prototype.subscribe;
        navigator.permissions.query = async (was) => (window.merker = await frage(was));
        PushManager.prototype.subscribe = function subscribe(wahl) {
          window.versuche = (window.versuche || 0) + 1;
          if (window.google === "stumm") return new Promise((ja) => { window.nachreichen = () => ja(anmelden.call(this, wahl)); });
          if (window.google === "fehler") return Promise.reject(new DOMException("Registration failed - push service error", "AbortError"));
          return anmelden.call(this, wahl);
        };
      });
      await x.addInitScript(vorher || (() => {}));
      await x.clock.install();
      await x.goto(u.adresse + "#code=" + u.code);
      await x.getByRole("heading", { name: "Passt!" }).waitFor();
      return x;
    };
    const inhalt = (x) => x.locator("#inhalt").innerText(), dreht = async (x) => (await x.locator(".dreher").count()) > 0;
    const weg = (x) => x.getByRole("heading", { name: "Mitteilungen einschalten" }), geschafft = (x) => x.getByRole("heading", { name: "Geschafft!" });

    const sh = await android("light");
    await sh.getByRole("button", { name: "Mitteilungen erlauben" }).click();
    await sh.clock.runFor(4000);
    pruefe("Android: Die App sagt, worauf man gleich tippen soll", /zweimal[^]*„Zulassen“ oder „Erlauben“/.test(await inhalt(sh)) && await dreht(sh), await inhalt(sh));
    await sh.clock.runFor(6000);
    await weg(sh).waitFor();
    pruefe("Android fragt nicht: Nach ein paar Sekunden steht da, was hilft, statt endlos zu laden", (await sh.locator(".schritte li").count()) === 3 && /App-Info[^]*Benachrichtigungen[^]*neu/.test(await inhalt(sh)) && !(await dreht(sh)), await inhalt(sh));
    await bild(sh, "android_keine_frage");
    await sh.getByRole("button", { name: "Noch einmal versuchen" }).click();
    pruefe("Ein neuer Versuch ist sofort möglich", (await sh.evaluate(() => window.fragen.length)) === 2 && await dreht(sh));
    await sh.clock.runFor(10000);
    pruefe("… und auch der hört wieder auf", !(await dreht(sh)) && await sh.getByRole("button", { name: "Noch einmal versuchen" }).isVisible(), await inhalt(sh));
    await sh.getByText("Es klappt trotzdem nicht").click();
    const bericht = await sh.locator(".bericht").innerText();
    pruefe("Prüfbericht: sagt, woran es hängt, und verrät den Code nicht", bericht.split("Frage: keine Antwort").length === 3 && bericht.includes("Erlaubnis: default") && bericht.includes("Hintergrund-Teil: läuft") && !bericht.includes(u.code), bericht);
    await bild(sh, "android_bericht");
    await sh.getByRole("button", { name: "Zur App" }).click();
    await sh.clock.runFor(1000);
    const zeile = sh.locator("button.karte.tipp");
    pruefe("Startseite: Der Hinweis führt wieder zur Hilfe", (await zeile.innerText()).includes("hat nicht gefragt"), await zeile.innerText());
    await zeile.click();
    await weg(sh).waitFor();
    let schonDa = u.pushes.length;
    await sh.evaluate(() => window.fragen[0]("granted")); // die allererste Frage wird doch noch beantwortet
    await sh.clock.runFor(1000);
    await geschafft(sh).waitFor();
    await u.naechsterPush(schonDa).catch(() => {});
    pruefe("Kommt die Antwort doch noch, gilt sie", u.pushes.length > schonDa, `${schonDa} → ${u.pushes.length}`);
    await bild(sh, "android_geschafft");
    await sh.context().close();

    // In den Einstellungen eingeschaltet und die App neu geöffnet: Android sagt der App das erst nach ein paar Sekunden
    const se = await android("dark");
    await se.getByRole("button", { name: "Später" }).click();
    await se.locator("button.karte.tipp").waitFor();
    schonDa = u.pushes.length;
    await se.evaluate(() => { window.lage = "granted"; window.merker.dispatchEvent(new Event("change")); });
    await se.clock.runFor(1000);
    await u.naechsterPush(schonDa).catch(() => {});
    pruefe("Android: In den Einstellungen erlaubt, die App meldet sich von selbst an", u.pushes.length > schonDa && (await se.locator("button.karte.tipp").count()) === 0 && (await se.evaluate(() => window.fragen.length)) === 0, `${schonDa} → ${u.pushes.length}`);
    await se.context().close();

    // Erlaubt, aber Google antwortet nicht oder lehnt ab
    const sg = await android("dark", () => { window.sofort = "granted"; window.google = "stumm"; });
    await sg.getByRole("button", { name: "Mitteilungen erlauben" }).click();
    await sg.clock.runFor(13000);
    const karte = sg.locator("button.karte.tipp");
    await karte.waitFor();
    pruefe("Google braucht lange: Es geht schon mal weiter", (await karte.innerText()).includes("Einen Moment"), await karte.innerText());
    await sg.clock.runFor(9000);
    pruefe("Google antwortet nicht: Die App sagt es", (await karte.innerText()).includes("nur die Anmeldung bei Google fehlt noch"), await karte.innerText());
    await karte.click();
    await weg(sg).waitFor();
    pruefe("… zeigt, was hilft, und versucht es dabei noch einmal", /VPN[^]*Play Store/.test(await inhalt(sg)) && await dreht(sg) && (await sg.evaluate(() => window.versuche)) === 2, await inhalt(sg));
    await sg.clock.runFor(21000);
    await sg.evaluate(() => { window.google = "fehler"; });
    await sg.getByRole("button", { name: "Noch einmal versuchen" }).click();
    for (let i = 0; i < 8; i++) await sg.clock.runFor(1000);
    pruefe("Google lehnt ab: drei Versuche, dann eine klare Ansage", (await sg.evaluate(() => window.versuche)) === 5 && !(await dreht(sg)) && (await sg.locator("#hinweis").innerText()).includes("Google konnte dein Handy nicht anmelden"), await sg.locator("#hinweis").innerText());
    await bild(sg, "android_google");
    await sg.evaluate(() => { window.google = ""; });
    schonDa = u.pushes.length;
    await sg.getByRole("button", { name: "Noch einmal versuchen" }).click();
    await sg.clock.runFor(1000);
    await geschafft(sg).waitFor();
    await u.naechsterPush(schonDa).catch(() => {});
    await sg.getByRole("button", { name: "Los geht’s" }).click();
    await sg.locator(".meldung").first().waitFor();
    pruefe("Danach klappt es ohne Neustart", u.pushes.length > schonDa && (await karte.count()) === 0, `${schonDa} → ${u.pushes.length}`);

    // Später im Handy ausgeschaltet: Die Anmeldung bleibt, nur sieht niemand mehr etwas davon
    const umschalten = (wort) => sg.evaluate((w) => { window.lage = w; window.merker.dispatchEvent(new Event("change")); }, wort);
    await umschalten("denied");
    await sg.clock.runFor(1000);
    const startseite = await karte.innerText();
    await sg.locator('nav a[href="#mehr"]').click();
    await sg.clock.runFor(500);
    pruefe("Später im Handy ausgeschaltet: Die App sagt es, statt weiter „eingeschaltet“ zu behaupten", startseite.includes("ausgeschaltet") && (await karte.innerText()).includes("ausgeschaltet") && !(await inhalt(sg)).includes("Eingeschaltet auf diesem Gerät"), startseite);
    await umschalten("default"); // darf noch einmal fragen
    await sg.evaluate(() => { window.sofort = "granted"; });
    await sg.clock.runFor(500);
    await karte.click();
    await sg.clock.runFor(1500);
    const gemeldet = await sg.locator("#hinweis").innerText();
    await geschafft(sg).waitFor();
    pruefe("… und ein Tipp schaltet sie wieder ein", (await inhalt(sg)).includes("Immer zulassen") && gemeldet.includes("Mitteilungen sind an"), `${gemeldet} · ${(await inhalt(sg)).slice(0, 120).replace(/\n+/g, " | ")}`);
    await sg.evaluate(() => { location.hash = "#mehr"; });
    for (let i = 0; i < 20 && !(await inhalt(sg)).includes("Das bekommst du"); i++) { await sg.clock.runFor(500); await new Promise((r) => setTimeout(r, 100)); }
    pruefe("Unter „Mehr“ steht, was bei „Möglicherweise Spam“ hilft", (await karte.count()) === 0 && /Das bekommst du[^]*Möglicherweise Spam/.test(await inhalt(sg)), (await inhalt(sg)).slice(0, 120).replace(/\n+/g, " | "));
    await sg.context().close();

    // Das Handy lehnt ab, ohne überhaupt zu fragen
    const sn = await android("light", () => { window.sofort = "denied"; });
    await sn.getByRole("button", { name: "Mitteilungen erlauben" }).click();
    await sn.clock.runFor(1000);
    await weg(sn).waitFor();
    pruefe("Sofort abgelehnt: gleich der Weg in die Einstellungen", (await inhalt(sn)).includes("für diese App ausgeschaltet") && (await sn.locator(".schritte li").count()) === 3 && (await sn.getByRole("button", { name: "Noch einmal versuchen" }).count()) === 0, await inhalt(sn));
    await sn.context().close();
  }

  await probe.schluss();
})().catch(async (e) => { console.error("ABBRUCH", e); await abbruch(); process.exit(2); });
