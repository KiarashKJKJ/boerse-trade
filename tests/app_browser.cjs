// Probiert die App im Browser durch wie ein Mensch: Code eingeben, Mitteilungen erlauben, Meldung öffnen,
// Frage stellen, neue Meldung live, Push bei geschlossener App. Ohne Internet (tests/app_umgebung.py).
// Alles davor (Link, Installieren, wenn Mitteilungen nicht angehen) prüft app_einrichten.cjs.
//
//   node tests/app_browser.cjs [chromium|webkit] [Ordner für Bilder] [Daten.json]
const { aufbau, kurs } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = "", daten = ""] = process.argv.slice(2);
let abbruch = () => {}; // zeigt bei einem Abbruch, wie weit es gekommen ist

/** Scrollen wie mit dem Finger: Die App weiß dann, dass der Nutzer selbst scrollt. */
const rolle = (s, y) => s.evaluate((y) => { dispatchEvent(new Event("touchstart")); scrollTo(0, y); }, y);

(async () => {
  const probe = await aufbau(art, bilder, daten);
  const { u, seite, bild, pruefe, fehler } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 6) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 60))) { const x = await tun(); if (x) return x; } return null; };

  // 1. Installiert: Code, Mitteilungen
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
  pruefe("Kerzen-Chart im Kaufsignal, Licht unter den Kursen", (await s.locator(".meldung.kauf svg .kerze-hoch").count()) >= 1 && await s.evaluate(() => [".licht canvas", ".fokus canvas", ".meldung canvas"].every((x) => document.querySelector(x)?.width > 100)));
  const obenSteht = (seite) => seite.locator("h1.satz").innerText().then((t) => t.replace(/\s+/g, " ").trim()), licht = (seite) => seite.evaluate(() => document.body.dataset.licht);
  if (!daten) {
    const falsch = [];
    let nr = 0;
    for (const [preis, soll] of [[349, /^Broadcom Short läuft gut\. Mit 50 € wären es \+20,6\d €, bis zum Ziel fehlen 0,34 \$\. \[hoch\]$/], [352.5, /^Broadcom Short läuft schlecht\. Mit 50 € wären es −16,7\d €, bis zum Stop sind es 0,84 \$\. \[runter\]$/],
      [348.5, /ist am Ziel\. .*\[hoch\]$/], [353.5, /ist über dem Stop\. .*\[runter\]$/], [356, /ist ausgeknockt\. Der Schein ist damit wertlos\. \[runter\]$/], [349, /läuft gut\. .*\[hoch\]$/]]) {
      await kurs(s, "AVGO", preis, 1000 * (++nr));
      const da = async () => `${await obenSteht(s)} [${await licht(s)}]`;
      if (!(await bis(async () => soll.test(await da()), 4))) falsch.push(`${preis}: ${await da()}`);
    }
    pruefe("Der Satz oben sagt, wie es steht, und das Licht hat die Farbe dazu (Short: fallender Kurs ist gut)", !falsch.length, falsch.join("\n   "));
  }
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
    // iOS 26 rechnet die App nach dem Öffnen manchmal um den oberen Rand zu kurz: Licht, Leiste und Blatt gehen deshalb unten mindestens so weit weiter
    await cdp.send("Emulation.setSafeAreaInsetsOverride", { insets: { top: 62, topMax: 62, bottom: 34, bottomMax: 34 } });
    const rest = await s.evaluate(() => [parseFloat(getComputedStyle(document.body, "::before").height) - innerHeight, -parseFloat(getComputedStyle(document.getElementById("leiste"), "::before").bottom),
      Number(getComputedStyle(document.getElementById("blatt")).boxShadow.match(/rgb\(10, 15, 17\) 0px ([\d.]+)px/)?.[1])]);
    pruefe("Unten hört das Licht nicht auf, auch wenn das iPhone die App zu kurz rechnet", rest.every((x) => x >= 96), rest.join(" / "));
    await cdp.send("Emulation.setSafeAreaInsetsOverride", { insets: {} });
  }
  await s.getByRole("button", { name: "Zurück" }).click();
  await s.waitForTimeout(350);
  const wieder = await s.evaluate(() => scrollY);
  pruefe("Meldung beginnt oben, „Zurück“ führt an dieselbe Stelle", stelle > 200 && oben < 3 && Math.abs(wieder - stelle) < 3, `${stelle} → ${oben} → ${wieder} px`);

  // 5. Frage stellen (vorher nach oben wischen: Sonst scrollt die App nach „Zurück“ noch an die alte Stelle, während der Test schon tippt)
  await rolle(s, 0);
  const blatt = s.locator("#blatt"), wahl = (name) => blatt.getByRole("button", { name, exact: true });
  await s.getByRole("button", { name: "Stand jetzt" }).click();
  const t0 = Date.now();
  await blatt.getByRole("heading", { name: "Stand jetzt" }).waitFor();
  pruefe(`Antwort auf eine Frage nach ${((Date.now() - t0) / 1000).toFixed(1)} s`, Date.now() - t0 < 5000 && await blatt.locator(".kachel").count() >= 8);
  await s.waitForTimeout(300);
  await bild(s, "antwort");
  if (!daten) { // darin auch die News und die Bilanz, und man kommt auf jedem Weg wieder heraus
    const gesehen = [], zu = () => s.waitForFunction(() => !document.getElementById("blatt").open, null, { timeout: 2000 }).then(() => true, () => false), auf = () => s.getByRole("button", { name: "Stand jetzt" }).click();
    for (const [name, titel] of [["News", "Wichtigste Nachrichten"], ["Bilanz", "Bilanz (Papierdepot)"], ["Stand", "Stand jetzt"]]) {
      await wahl(name).click();
      gesehen.push(await blatt.getByRole("heading", { name: titel }).waitFor().then(() => wahl(name).getAttribute("aria-pressed"), () => "fehlt"));
    }
    const stelle = await s.evaluate(() => scrollY);
    await wahl("Schließen").click();
    gesehen.push(await zu());
    await auf();
    gesehen.push(await blatt.getByRole("heading", { name: "Stand jetzt" }).isVisible()); // die letzte Antwort steht sofort da
    await s.touchscreen.tap(200, 120); // daneben getippt
    gesehen.push(await zu());
    await auf();
    await s.keyboard.press("Escape");
    gesehen.push(await zu(), (await s.evaluate(() => scrollY)) === stelle && await s.evaluate(async () => (await Speicher.alle()).filter((m) => ["jetzt", "news", "bilanz"].includes(m.fr)).every((m) => m.gelesen)));
    pruefe("Der Knopf „Stand“ zeigt auch News und Bilanz und lässt sich überall schließen", gesehen.join() === "true,true,true,true,true,true,true,true", gesehen.join());
  } else await wahl("Schließen").click();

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
  await s.locator(".ganz .karte h2").getByText(/^(NVDA|Nvidia) [+−±]\d/).first().waitFor();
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
    pruefe("Unter dem Kurs kommen nur zwei Knöpfe, dann gleich der Chart, und beim Laden springt nichts", luecke < 80 && (!platz || Math.abs(platz - hoehe) < 12), `Lücke ${Math.round(luecke)} px, Platzhalter ${platz} px, Karte ${hoehe} px`);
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
    pruefe("Eigener Chart läuft live mit", mit.startsWith("151,25") && /Live.*Hoch\s+151,25/s.test(mit) && /Eröffnung\s+149,50.*Hoch\s+149,50/s.test(danach) && anzahl === vorher && spaeter === danach,
      `${mit} | ${danach} | ${vorher} → ${anzahl} Kerzen | ${spaeter}`.replace(/\n/g, " "));
    await bild(s, "aktie_live");
  }
  const knopfIn = (seite, name) => seite.locator("#inhalt").getByRole("button", { name, exact: true });
  const meinKauf = (seite, aktie) => seite.evaluate(async (aktie) => (await Speicher.wert("stand")).dr.find((d) => d.s === aktie), aktie);
  if (!daten) { // Dein Schein: ISIN und Einsatz eintippen, der Rest kommt vom System
    const knopf = (name) => knopfIn(s, name), feld = (name) => s.getByLabel(name, { exact: true }), schein = s.locator(".schein"), fund = schein.locator(".fund");
    const werte = async () => Object.fromEntries(await schein.locator("input").evaluateAll((l) => l.map((x) => [x.id.split("-")[0], x.value])));
    const gleich = async (soll) => { const ist = await werte(); return Object.entries(soll).every(([k, v]) => ist[k] === v) ? "" : JSON.stringify(ist); };
    let zeit = 6 * 60000; // Kurse kommen im Test nur der Reihe nach an
    const steht = async (aktie, preis) => { u.befehl(`kurs ${aktie} ${preis}`); await kurs(s, aktie, preis, zeit += 1000); await s.waitForTimeout(500); };
    await steht("NVDA", 150);
    pruefe("Formular auf der Aktien-Seite: ISIN und Einsatz, sonst noch nichts", await feld("ISIN aus Trade Republic").isVisible() && (await feld("Einsatz (€)").inputValue()) === "50" && !(await feld("Knock-out ($)").isVisible()) && !(await knopf("Ich bin drin").isVisible()));
    await s.locator(".schein").scrollIntoViewIfNeeded();
    await bild(s, "schein_leer");
    await feld("ISIN aus Trade Republic").pressSequentially("de000test018", { delay: 15 });
    await fund.getByText("Diese ISIN stimmt nicht").waitFor();
    await feld("ISIN aus Trade Republic").fill("");
    pruefe("Vertippt: Die App merkt es selbst", (await fund.innerText()) === "");
    await feld("ISIN aus Trade Republic").pressSequentially("de000test017", { delay: 15 });
    await fund.getByText("Nvidia Long von HSBC").waitFor();
    let falsch = await gleich({ isin: "DE000TEST017", g: "50", ko: "147,00", e: "150,00", h: "50" });
    pruefe("ISIN eingetippt: Knock-out, Kurs und Hebel stehen von selbst da", !falsch && (await schein.locator("header .marke").innerText()) === "Long", falsch);
    await steht("NVDA", 150.4);
    falsch = await gleich({ ko: "147,00", e: "150,40", h: "44" });
    pruefe("Der Aktienkurs läuft mit, der Hebel auch", !falsch, falsch);
    const einsatz = feld("Einsatz (€)"), getippt = [];
    await einsatz.tap();
    getippt.push(await einsatz.inputValue(), await einsatz.getAttribute("placeholder"));
    await feld("Hebel (ungefähr)").tap();
    getippt.push(await einsatz.inputValue());
    await einsatz.tap();
    await s.keyboard.type("20");
    await feld("Hebel (ungefähr)").tap();
    getippt.push(await einsatz.inputValue());
    await einsatz.tap();
    await einsatz.blur();
    getippt.push(await einsatz.inputValue());
    await einsatz.tap();
    await s.keyboard.type("7");
    await s.keyboard.press("Backspace");
    await einsatz.blur();
    getippt.push(await einsatz.inputValue());
    pruefe("Antippen und tippen ersetzt den alten Wert, nur antippen ändert nichts", getippt.join() === ",50,50,20,20,50" && !(await gleich({ ko: "147,00", e: "150,40", h: "44" })), getippt.join());
    await feld("Einsatz (€)").fill("75,50");
    u.befehl("stand");
    await s.waitForTimeout(700);
    pruefe("Ein frischer Stand lässt stehen, was gerade getippt wird", (await feld("Einsatz (€)").inputValue()) === "75,50" && await s.evaluate(() => document.activeElement.id === "g-NVDA"));
    await bild(s, "schein_gefunden");
    await knopf("Ich bin drin").evaluate((e) => { dispatchEvent(new Event("touchstart")); scrollBy(0, e.getBoundingClientRect().top - 150); }); // wie auf dem iPhone, wenn die Tastatur offen ist
    await knopf("Ich bin drin").click();
    await s.locator("#hinweis", { hasText: "Eingetragen" }).waitFor();
    await s.waitForTimeout(250);
    const lage1 = await s.evaluate(() => [".mein-kauf", "#kopf", "#leiste"].map((x) => { const r = document.querySelector(x).getBoundingClientRect(); return [Math.round(r.top), Math.round(r.bottom)]; }));
    pruefe("Der eingetragene Kauf steht ganz im Bild", lage1[0][0] >= lage1[1][1] && lage1[0][1] <= lage1[2][0], JSON.stringify(lage1));
    const k1 = await meinKauf(s, "NVDA"), text1 = await s.locator(".trade").first().innerText();
    pruefe("Eingetragen mit eigenen Zahlen", k1.r === "LONG" && k1.e === 150.4 && k1.ko === 147 && k1.b === 75.5 && Math.round(k1.h) === 44 && /Long, ca\. 44x[^]*Selbst gekauft um \d\d:\d\d für 75,50\s€[^]*HSBC, DE000TEST017/.test(text1), JSON.stringify(k1) + text1);
    pruefe("Danach ist das Formular weg", !(await schein.isVisible()));
    pruefe("Einstieg, Ziel, Stop und Knock-out stehen sofort im Chart", /Einstieg .*Ziel .*Stop .*KO /.test(await sichtbar(s).first().getAttribute("aria-label")), await sichtbar(s).first().getAttribute("aria-label"));
    await rolle(s, 0);
    await bild(s, "schein_eingetragen");
    if (bilder) { await rolle(s, 420); await bild(s, "schein_eingetragen_unten"); }
    await rolle(s, 0);
    const imBild = async () => { await s.waitForTimeout(250); const [oben, kopf, leiste] = await s.evaluate(() => ["#inhalt .schein", "#kopf", "#leiste"].map((x) => document.querySelector(x).getBoundingClientRect()[x === "#kopf" ? "bottom" : "top"])); return oben >= kopf && oben < leiste - 350 ? "" : `${oben} (Kopf bis ${kopf}, Leiste ab ${leiste})`; };
    await knopf("Ändern").click();
    falsch = await gleich({ isin: "DE000TEST017", g: "75,50", ko: "147,00", e: "150,40", h: "44" });
    pruefe("Ändern: Alles steht so da, wie es eingetragen ist", !falsch, falsch);
    falsch = await imBild();
    pruefe("Das Formular rückt von selbst ins Bild", !falsch, falsch);
    await feld("Hebel (ungefähr)").fill("40");
    await feld("Einsatz (€)").fill("1.100");
    await bild(s, "schein_aendern");
    await knopf("Speichern").click();
    await s.locator("#hinweis", { hasText: "Gespeichert" }).waitFor();
    const k2 = await meinKauf(s, "NVDA");
    pruefe("Hebel und Einsatz geändert, der Rest bleibt", k2.h === 40 && k2.b === 1100 && k2.e === 150.4 && k2.t === k1.t, JSON.stringify(k2));
    await steht("NVDA", 151.5);
    await s.locator("#leiste a", { hasText: "Signale" }).click();
    await s.getByText("Selbst gekauft um").waitFor();
    const mein = await obenSteht(s);
    pruefe("Startseite zeigt Fokus und eigenen Kauf, der Satz spricht davon", /Nvidia/.test(await s.locator(".fokus").innerText()) && (await s.locator(".trade").count()) === 2 && /^Nvidia\s/.test(await s.locator(".trade").first().innerText())
      && /^Nvidia läuft gut\. Du liegst \d+,\d\d € im Plus, bis zum Ziel fehlen \d,\d\d \$\.$/.test(mein) && (await s.locator("#leiste .zahl:visible").innerText()) === "2", `${mein} | ${await s.locator(".trade").first().innerText()} | ${await s.locator("#leiste .zahl:visible").allInnerTexts()}`);
    await rolle(s, 0);
    await bild(s, "start_eigen");
    await s.locator("#leiste a", { hasText: "Aktien" }).click();
    pruefe("Liste zeigt den eigenen Kauf", /Selbst gekauft: Long/.test(await s.locator(".zeile").filter({ hasText: "Nvidia" }).innerText()));
    await s.locator(".zeile .zu").first().click();
    const platz = (px) => s.evaluate((h) => { document.getElementById("inhalt").style.paddingBottom = h; }, px); // sonst stehen darunter noch Meldungen
    await platz("900px");
    await knopf("Bin raus").waitFor();
    await s.waitForTimeout(500); // solange die Seite hereingleitet, verschiebt Playwright sie beim Klicken von sich aus
    await knopf("Bin raus").evaluate((e) => { dispatchEvent(new Event("touchstart")); scrollBy(0, e.getBoundingClientRect().top - 190); }); // oben ist die Karte schon verdeckt
    await knopf("Bin raus").click();
    await s.locator("#hinweis", { hasText: "Nvidia beendet: ungefähr +" }).waitFor();
    await schein.waitFor();
    pruefe("Bin raus: Das Formular ist wieder da, mit dem letzten Einsatz", !(await gleich({ isin: "", g: "1.100" })) && !(await meinKauf(s, "NVDA")), JSON.stringify(await werte()));
    falsch = await imBild();
    pruefe("Und es steht ganz im Bild, nicht halb unter der Kopfzeile", !falsch, falsch);
    const leer = await feld("ISIN aus Trade Republic").boundingBox();
    await s.touchscreen.tap(leer.x + leer.width / 2, leer.y + leer.height / 2); // ein Finger auf diese Stelle: Läge etwas darüber, ginge der Tipp dorthin
    await s.keyboard.type("de000test025", { delay: 15 });
    const naechster = await fund.getByText("Nvidia Short von UBS").waitFor().then(() => true, () => false);
    falsch = await gleich({ isin: "DE000TEST025", g: "1.100", ko: "154,53", e: "151,50", h: "33" });
    pruefe("Gleich nach dem Verkauf die nächste ISIN eintippen: Alles steht da", naechster && !falsch, falsch);
    await feld("ISIN aus Trade Republic").fill("");
    await platz("");
    // Der Schein gehört zu einer anderen Aktie: Die App bringt einen hin
    await s.evaluate(() => { navigator.clipboard.readText = async () => "Tesla Long, ISIN: DE000TEST033"; });
    await feld("Einsatz (€)").fill("60");
    await knopf("Einfügen").click();
    await fund.getByText("Er gehört zu Tesla, nicht zu Nvidia.").waitFor();
    await bild(s, "schein_andere_aktie");
    await knopf("Bei Tesla eintragen").click();
    await s.locator(".aktie h1", { hasText: "Tesla" }).waitFor();
    await fund.getByText("Tesla Long von Société Générale").waitFor();
    falsch = await gleich({ isin: "DE000TEST033", g: "60" }) || await imBild();
    pruefe("Schein einer anderen Aktie: ein Tipp, und alles ist dort eingetragen", !falsch, falsch);
    // Was nicht geht
    const suche = async (isin, text) => { await feld("ISIN aus Trade Republic").fill(isin); return fund.getByText(text).waitFor().then(() => true, () => false); };
    pruefe("Schein ist schon ausgeknockt oder abgelaufen", await suche("DE000TEST041", "Diesen Schein gibt es nicht mehr") && !(await feld("Knock-out ($)").isVisible()));
    pruefe("Nichts gefunden: Dann geht es von Hand", await suche("DE000TEST058", "finde ich keinen Knock-out-Schein") && await feld("Knock-out ($)").isVisible());
    pruefe("Herausgeber antwortet nicht: noch einmal suchen", await suche("DE000TEST066", "antwortet gerade nicht") && await knopf("Noch einmal suchen").isVisible());
    await feld("ISIN aus Trade Republic").fill("");
    await steht("TSLA", 400);
    await feld("Knock-out ($)").fill("4000");
    await knopf("Ich bin drin").click();
    await schein.getByRole("alert").getByText("Das passt nicht zu Tesla").waitFor();
    pruefe("Unmögliche Zahl: Das System sagt, was nicht stimmt", !(await meinKauf(s, "TSLA")));
    await feld("Knock-out ($)").fill("408");
    pruefe("Ohne ISIN: Aus dem Knock-out ergeben sich Richtung und Hebel", (await feld("Hebel (ungefähr)").inputValue()) === "50" && (await knopf("Short").getAttribute("aria-pressed")) === "true");
    await bild(s, "schein_ohne_isin");
    await knopf("Long").click();
    pruefe("Falsche Seite: Die App erklärt es sofort", /unter dem Aktienkurs/.test(await schein.getByRole("alert").innerText()));
    await knopf("Ich bin drin").click();
    await s.locator(".trade").first().waitFor();
    const k3 = await meinKauf(s, "TSLA");
    pruefe("Auch ohne ISIN eingetragen", k3.r === "SHORT" && k3.ko === 408 && Math.round(k3.h) === 50 && k3.b === 60, JSON.stringify(k3));
    await knopf("Bin raus").click();
    await schein.waitFor();
    // Direkt am Kaufsignal: ein Tipp, die ISIN geht danach
    await s.locator("#leiste a", { hasText: "Signale" }).click();
    await rolle(s, 0);
    await s.locator(".meldung.runter").first().click();
    await knopf("Bin drin").click();
    await s.locator("#hinweis a").click();
    const offenSeit = Date.now();
    await s.getByRole("heading", { name: "Welchen Schein hast du?" }).waitFor();
    falsch = await imBild();
    pruefe("Der Hinweis führt direkt zum Formular", !falsch, falsch);
    const k4 = await meinKauf(s, "AVGO");
    pruefe("„Bin drin“ unter dem Kaufsignal nimmt dessen Plan und den letzten Einsatz", /Broadcom[^]*Short/.test(await s.locator(".trade").first().innerText()) && k4.ko === 355.68 && k4.st === 353.34 && k4.b === 60, JSON.stringify(k4));
    await bild(s, "schein_nach_signal");
    // Kommt ein frischer Stand, während der Finger auf dem Knopf liegt, darf der Tipp nicht verloren gehen
    const raus = knopf("Bin raus"), standZeit = async () => (await s.evaluate(() => Speicher.wert("stand"))).t;
    // Zeichnet sich die Seite genau jetzt neu, gibt es diesen Knopf schon nicht mehr und nichts scrollt: so lange, bis er wirklich unter der Maus liegt
    const kiste = await bis(async () => {
      await raus.evaluate((e) => { dispatchEvent(new Event("touchstart")); e.scrollIntoView({ block: "center" }); }); // selbst gescrollt: nicht unter die Kopfzeile
      const k = await raus.boundingBox();
      return k && await raus.evaluate((e, [x, y]) => e.contains(document.elementFromPoint(x, y)), [k.x + k.width / 2, k.y + k.height / 2]) ? k : null;
    }), vorher = await standZeit();
    await s.mouse.move(kiste.x + kiste.width / 2, kiste.y + kiste.height / 2);
    await s.mouse.down();
    u.befehl("stand");
    const kam = await bis(async () => (await standZeit()) > vorher);
    await s.waitForTimeout(50);
    await s.mouse.up();
    pruefe("Frischer Stand mitten im Tippen: Der Tipp zählt trotzdem", kam && await s.getByRole("heading", { name: "Dein Schein" }).waitFor().then(() => true, () => false));
    // 5 Sekunden nach dem Öffnen zeichnet sich die Seite einmal von selbst neu. Auch dann darf der Finger gerade auf einem Knopf liegen
    await s.waitForTimeout(Math.max(0, offenSeit + 4900 - Date.now()));
    await knopf("Noch einmal prüfen").click({ delay: 500 });
    pruefe("Die Seite zeichnet sich neu, während der Finger drauf liegt: Der Tipp zählt trotzdem", await s.evaluate(() => window.protokoll.some((z) => z.includes("click BUTTON Noch einmal"))));
    // Geht unterwegs etwas verloren, merkt die App es selbst
    u.befehl("verlieren AVGO");
    await knopf("Ohne ISIN: Knock-out selbst eintippen").click();
    await feld("Knock-out ($)").fill("355,68");
    await knopf("Ich bin drin").click();
    const nachgehakt = await knopf("Bin raus").waitFor().then(() => true, () => false), k5 = await meinKauf(s, "AVGO"), lage = await u.lage();
    pruefe("Quittung verloren: Die App schickt den Kauf noch einmal, gebucht wird er nur einmal", nachgehakt && k5.ko === 355.68 && /unterwegs verloren/.test(lage) && (lage.match(/ kauf AVGO SHORT/g) || []).length >= 2, lage);
    await knopf("Bin raus").click();
    await s.getByRole("heading", { name: "Dein Schein" }).waitFor();
    const davor = await standZeit();
    u.befehl("abreissen");
    u.befehl("stand");
    pruefe("Leitung abgerissen: Den verpassten Stand holt die App nach, sobald sie wieder verbunden ist", await bis(async () => (await standZeit()) > davor, 9));
    // Auch auf kleinen Handys passt alles nebeneinander
    await knopf("Ohne ISIN: Knock-out selbst eintippen").click();
    for (const [breite, schrift] of [[320, 17], [375, 17], [375, 21]]) { // zuletzt mit größerer Schrift (iPhone: Textgröße)
      await s.setViewportSize({ width: breite, height: 667 });
      await s.evaluate((px) => { document.documentElement.style.fontSize = px + "px"; }, schrift);
      const eng = await s.evaluate((breite) => [document.documentElement.scrollWidth - breite, // innerWidth wächst in Chromium mit
        ...[...document.querySelectorAll(".schein *, .aktie *")].filter((e) => e.scrollWidth > e.clientWidth + 1 && e.clientWidth && getComputedStyle(e).display !== "inline").map((e) => e.className || e.tagName)], breite);
      pruefe(`Formular passt auf ein Handy mit ${breite} Punkten Breite, Schrift ${schrift}`, eng[0] <= 0 && eng.length === 1, eng.join(" "));
      await bild(s, `schein_schmal_${breite}_${schrift}`);
    }
    const zuBreit = [];
    for (const ziel of ["start", "aktien", "trades", "mehr"]) {
      await s.evaluate((x) => { location.hash = "#" + x; }, ziel);
      await s.locator(`#leiste a[href="#${ziel}"][aria-current=page]`).waitFor();
      if (await s.evaluate(() => document.documentElement.scrollWidth) > 375) zuBreit.push(ziel);
      await bild(s, "schmal_" + ziel);
    }
    pruefe("Auch mit großer Schrift ragt auf keiner Seite etwas heraus", !zuBreit.length, zuBreit.join(" "));
    await s.evaluate(() => { document.documentElement.style.fontSize = ""; });
    await s.setViewportSize({ width: 440, height: 956 });
  }
  if (!daten) { // Fokus: Jedes Handy hat seinen eigenen
    const knopf = (name) => knopfIn(s, name), an = async (name) => (await knopf(name + " im Fokus").getAttribute("aria-pressed")) === "true", mein = async () => (await s.evaluate(() => Speicher.wert("kennung")));
    const kenntSystem = async (soll) => { const k = await mein(); return Boolean(await bis(() => (u.fokus.jetzt?.[k] || ["NVDA"]).join() === soll)); };
    await s.locator("#leiste a", { hasText: "Aktien" }).click();
    pruefe("Nvidia ist im Fokus (für alle voreingestellt)", await an("Nvidia") && !(await an("Tesla")));
    await knopf("Tesla im Fokus").click();
    await s.locator("#hinweis", { hasText: "Tesla ist jetzt in deinem Fokus, nur auf diesem Handy" }).waitFor();
    const oben = await s.locator(".zeile .wer").allInnerTexts();
    pruefe("Stern: Tesla kommt in den Fokus und steht oben", await an("Tesla") && /Nvidia/.test(oben[0]) && /Tesla/.test(oben[1]), oben.slice(0, 3).join(" | "));
    pruefe("Das System kennt den eigenen Fokus", await kenntSystem("NVDA,TSLA"), JSON.stringify(u.fokus.jetzt));
    await bild(s, "aktien_fokus");
    await knopf("Meta im Fokus").click();
    await knopf("Apple im Fokus").click();
    await s.locator("#hinweis", { hasText: "dafür Tesla nicht mehr" }).waitFor();
    pruefe("Höchstens drei: Der älteste Stern geht aus", !(await an("Tesla")) && await an("Meta") && await an("Apple") && await kenntSystem("NVDA,META,AAPL"), JSON.stringify(u.fokus.jetzt));
    await knopf("Nvidia im Fokus").click();
    pruefe("Auch die voreingestellte Aktie lässt sich abwählen", !(await an("Nvidia")) && await kenntSystem("META,AAPL"), JSON.stringify(u.fokus.jetzt));
    await s.locator(".zeile .zu").first().click();
    await s.locator(".merker[aria-pressed=true]", { hasText: "Im Fokus" }).waitFor();
    await bild(s, "aktie_im_fokus");
  }
  if (bilder) { await rolle(s, 720); await s.waitForTimeout(300); await bild(s, "aktie_unten"); }

  // 7. Trades und Einstellungen
  await s.locator("#leiste a", { hasText: "Trades" }).click();
  await s.getByText("Papierdepot").first().waitFor();
  await s.getByText("716 Handelstagen").waitFor();
  await bild(s, "trades");
  await kurs(s, "QQQ", 598.2);
  await s.locator("#leiste a", { hasText: "Mehr" }).click();
  await s.getByRole("heading", { name: "Mitteilungen" }).waitFor();
  await bild(s, "mehr");
  if (art === "chromium") {
    pruefe("Anmeldung vom System bestätigt", await s.getByText("Eingeschaltet. Das bekommst du:").count() === 1);
    await s.getByRole("switch", { name: "Marktupdates" }).click();
    await s.waitForTimeout(400);
    pruefe("Kategorie abgeschaltet und gemerkt", (await s.evaluate(() => Speicher.wert("aus"))).includes("markt"));
  }
  const neueLeitung = await s.evaluate(async () => {
    const alt = window.kursStrom;
    let zu = false;
    alt.close = () => { zu = true; };
    dispatchEvent(new Event("online"));
    await new Promise((r) => setTimeout(r, 300));
    return zu && window.kursStrom !== alt;
  });
  pruefe("Live-Kurse verbunden, nach einem Netzwechsel über eine neue Leitung", neueLeitung && (await s.locator("dd").allInnerTexts()).some((t) => t.includes("verbunden")));

  // 8. Neue Meldung, während die App offen ist
  await s.locator("#leiste a", { hasText: "Signale" }).click();
  await s.locator("h1.satz").waitFor();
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

  // 11. Ein Handy, das auf „hell“ steht: Die App bleibt dunkel
  const h = await seite("light", { standalone: true, push: true });
  await h.goto(u.adresse);
  await h.getByLabel("Dein Code").fill(u.code);
  await h.getByRole("button", { name: "Weiter" }).click();
  await h.getByRole("button", { name: /Später|Los geht/ }).click();
  await h.locator(".trade").first().waitFor();
  await h.waitForTimeout(500);
  await bild(h, "start_hell");
  const farben = await h.evaluate(() => [getComputedStyle(document.documentElement).backgroundColor, getComputedStyle(document.body).color, getComputedStyle(document.documentElement).colorScheme, document.querySelector("meta[name=theme-color]").content]);
  pruefe("Immer dunkel, auch wenn das Handy auf hell steht", farben.join() === "rgb(5, 7, 8),rgb(244, 248, 247),dark,#050708", farben.join(" | "));
  await h.evaluate(() => document.fonts.ready);
  pruefe("Die eigene Schrift ist da", await h.evaluate(() => [...document.fonts].some((f) => f.family.includes("Inter Tight") && f.status === "loaded")));
  const emojis = [];
  for (const ziel of ["start", "aktien", "aktie=NVDA", "trades", "mehr", "m=" + await h.evaluate(async () => (await Speicher.alle()).find((m) => m.a === "kauf").i)]) { // Mitteilungen auf dem Sperrbildschirm behalten ihre
    await h.goto(u.adresse + "#" + ziel);
    await h.waitForTimeout(ziel.startsWith("aktie=") ? 1500 : 350);
    const funde = (await h.locator("body").innerText()).match(/(?![©®™])\p{Extended_Pictographic}/gu);
    if (funde) emojis.push(`${ziel}: ${funde.join("")}`);
  }
  pruefe("Keine bunten Emojis mehr in der App", !emojis.length, emojis.join(" | "));
  const version = () => h.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--version").trim()).catch(() => ""), neu = [];
  const online = (nummer) => bis(() => h.evaluate((n) => fetch("sw.js", { cache: "no-store" }).then(async (a) => (await a.text()).includes(`"${n}"`)), nummer).catch(() => false)); // liegt sie schon auf dem Server?
  await h.goto(u.adresse + "#start");
  u.befehl("version neu2");
  await online("neu2");
  await h.reload();
  neu.push(await bis(async () => (await version()) === "neu2", 9));
  await h.waitForTimeout(2500); // kurz nach dem Laden sucht Chrome auch selbst, das soll nicht helfen
  u.befehl("version neu3"); // jetzt war die App nur im Hintergrund, zwei Stunden lang
  await online("neu3");
  await h.evaluate(() => { const echt = Date.now; Date.now = () => echt() + 7200e3; document.dispatchEvent(new Event("visibilitychange")); });
  neu.push(await bis(async () => (await version()) === "neu3", 9), await h.locator(".trade").first().waitFor().then(() => true, () => false));
  pruefe("Eine neue Version zeigt sich von selbst: beim Öffnen und wenn die App lange im Hintergrund war", neu.every(Boolean), neu.join());
  if (bilder) {
    await rolle(h, 800); await h.waitForTimeout(200); await bild(h, "start_hell_unten");
    await h.goto(u.adresse + "#aktien"); await h.waitForTimeout(400); await bild(h, "aktien_hell");
    await h.goto(u.adresse + "#mehr"); await h.waitForTimeout(400); await bild(h, "mehr_hell");
  }
  await h.goto(u.adresse + "#mehr"); // gleich nach dem Öffnen: Es kam noch kein Kurs
  await h.waitForTimeout(2500); // bis der frische Stand da ist: Dabei zeichnet die App die Seite neu, danach nicht mehr
  const vorErstemKurs = await h.locator("#strom").innerText();
  await kurs(h, "QQQ", 598.2);
  await h.waitForTimeout(700);
  const nachErstemKurs = await h.locator("#strom").innerText();
  pruefe("Kommt der erste Live-Kurs, steht das gleich auf der Seite „Mehr“", vorErstemKurs === "gerade keine" && nachErstemKurs === "verbunden", `${vorErstemKurs} → ${nachErstemKurs}`);
  // Freunde einladen: ein Link, in dem der Code schon steckt. Er kommt verschlüsselt mit der Seite, niemand muss ihn noch einmal eintippen
  await h.evaluate(() => { navigator.share = async (was) => { window.geteilt = { ...was, erlaubt: navigator.userActivation?.isActive !== false }; }; });
  await h.getByRole("button", { name: "Link zur App teilen" }).click();
  const einladung = await h.waitForFunction(() => window.geteilt).then((x) => x.jsonValue());
  await bild(h, "freunde_einladen");
  pruefe("Freunde einladen: Der Link bringt den Code mit", einladung.url === u.adresse + "#code=" + u.code && einladung.erlaubt, JSON.stringify(einladung));
  if (!daten) { // zweites Handy: Jeder hat seinen eigenen Bereich, derselbe Code hin oder her
    const freund = await seite("dark", { standalone: true, push: false }), knopf = knopfIn, feld = (seite, name) => seite.getByLabel(name, { exact: true });
    const nummer = (seite) => seite.evaluate(() => Speicher.wert("kennung")), an = async (seite, name) => (await knopf(seite, name + " im Fokus").getAttribute("aria-pressed")) === "true";
    const kaeufe = (seite, anzahl) => seite.waitForFunction(async (n) => (await Speicher.wert("stand")).dr?.length === n, anzahl).then(() => true, () => false);
    await freund.goto(einladung.url);
    await freund.getByRole("heading", { name: "Passt!" }).waitFor(); // ohne Eintippen
    await freund.getByRole("button", { name: /Später|Los geht/ }).click();
    await freund.locator(".trade").first().waitFor();
    await freund.goto(u.adresse + "#aktien");
    await knopf(freund, "Nvidia im Fokus").click();
    await knopf(freund, "Walt Disney im Fokus").click();
    const [ich, er] = [await nummer(h), await nummer(freund)];
    const gemeldet = await bis(() => u.fokus.jetzt?.[er]?.join() === "DIS");
    await h.goto(u.adresse + "#aktien");
    await h.locator(".zeile").first().waitFor();
    pruefe("Der Fokus eines Freundes bleibt auf seinem Handy", gemeldet && !(ich in u.fokus.jetzt) && await an(h, "Nvidia") && !(await an(h, "Walt Disney")) && !(await an(freund, "Nvidia")) && await an(freund, "Walt Disney"), JSON.stringify(u.fokus.jetzt));
    await freund.goto(u.adresse + "#aktie=NVDA");
    await feld(freund, "ISIN aus Trade Republic").fill("DE000TEST025");
    await freund.getByText("Nvidia Short von UBS").waitFor();
    await feld(freund, "Einsatz (€)").fill("20");
    await knopf(freund, "Ich bin drin").click();
    await knopf(freund, "Bin raus").waitFor();
    await h.goto(u.adresse + "#start"); // sein Stand kommt bei allen an
    const angekommen = await kaeufe(h, 1);
    pruefe("Der Kauf eines Freundes bleibt auf seinem Handy", angekommen && (await h.getByText("Selbst gekauft").count()) === 0);
    await h.goto(u.adresse + "#aktie=NVDA");
    await feld(h, "ISIN aus Trade Republic").fill("DE000TEST017");
    await h.getByText("Nvidia Long von HSBC").waitFor();
    await knopf(h, "Ich bin drin").click();
    await knopf(h, "Bin raus").waitFor();
    await kaeufe(freund, 2);
    await h.locator(".trade").getByText("HSBC").waitFor();
    const karten = [await h.locator(".trade").first().innerText(), await freund.locator(".trade").first().innerText()];
    pruefe("Beide haben gleichzeitig ihren eigenen Schein auf dieselbe Aktie", /Long, ca[^]*für 50\s€[^]*HSBC/.test(karten[0]) && /Short, ca[^]*für 20\s€[^]*UBS/.test(karten[1]) && (await h.locator(".trade").count()) === 1 && (await freund.locator(".trade").count()) === 1, karten.join(" | "));
    if (bilder) { await h.waitForTimeout(3600); await bild(h, "eigener_schein_hell"); await h.goto(u.adresse + "#trades"); await h.locator(".trade").first().waitFor(); await bild(h, "trades_hell"); await h.goto(u.adresse + "#aktie=NVDA"); }
    u.befehl("getrennt"); // Marktupdate: Wer einen eigenen Fokus hat, bekommt seine eigene Fassung und die gemeinsame nicht
    const texte = (seite) => bis(async () => { const l = await seite.evaluate(async () => (await Speicher.alle()).filter((m) => m.h?.includes("Marktupdate 18:00")).map((m) => m.x)); return l.length ? l : null; });
    await Promise.all([texte(h), texte(freund)]);
    await h.waitForTimeout(500);
    const [meine, seine] = [await texte(h), await texte(freund)];
    pruefe("Marktupdate: jeder die Fassung zu seinem Fokus, keiner beide", meine?.join() === "Für alle" && seine?.join() === "⭐ Mit deinem Fokus", `${meine} | ${seine}`);
    await knopf(h, "Bin raus").click();
    await h.getByRole("heading", { name: "Dein Schein" }).waitFor();
    pruefe("Verkauft wird nur auf dem eigenen Handy", await kaeufe(freund, 1) && await knopf(freund, "Bin raus").isVisible());
    await sichtbar(h).first().waitFor();
    await takt(h, "1 Std").click();
    await h.waitForTimeout(250);
    await h.goto("about:blank");
    await h.goto(u.adresse + "#aktie=NVDA");
    await sichtbar(h).first().waitFor();
    pruefe("Die App merkt sich die Kerzenlänge", /Stunden-Kerzen/.test(await sichtbar(h).first().getAttribute("aria-label")), await sichtbar(h).first().getAttribute("aria-label"));
    if (bilder) { await h.waitForTimeout(400); await bild(h, "aktie_hell"); }
    await knopf(freund, "Bin raus").click();
    await freund.getByRole("heading", { name: "Dein Schein" }).waitFor();
    await freund.context().close();
  }
  if (!daten) { // nach langer Pause direkt auf der Aktien-Seite: Sobald das System sich meldet, kommen frische Kerzen von selbst
    await h.evaluate(async () => { const st = await Speicher.wert("stand"); await Speicher.setze("stand", { ...st, t: st.t - 7200 }); });
    await h.goto("about:blank");
    await h.goto(u.adresse + "#aktie=AAPL");
    pruefe("Nach langer Pause holt die Aktien-Seite von selbst frische Kerzen", await h.locator(".ganz .chart svg:visible").first().waitFor().then(() => true, () => false));
  }
  if (!daten) { // gleich nach dem Öffnen getippt: Die Leitung steht noch nicht, der gespeicherte Stand ist zehn Minuten alt, und GitHub antwortet nicht
    const l = await seite("light", { standalone: true, push: false }), knopf = (name) => knopfIn(l, name);
    await l.goto(u.adresse);
    await l.getByLabel("Dein Code").fill(u.code);
    await l.getByRole("button", { name: "Weiter" }).click();
    await l.getByRole("button", { name: /Später|Los geht/ }).click();
    await l.locator(".trade").first().waitFor();
    await l.addInitScript(() => { // der Hintergrund-Teil meldet sich erst nach 1,5 Sekunden, bis dahin hat die App keine Leitung
      const ready = navigator.serviceWorker?.ready; // auf einer leeren Seite gibt es keinen
      if (ready) Object.defineProperty(navigator.serviceWorker, "ready", { value: ready.then((r) => new Promise((da) => setTimeout(da, 1500, r))) });
    });
    const oeffnen = async () => {
      await l.evaluate(async () => { const st = await Speicher.wert("stand"); await Speicher.setze("stand", { ...st, t: st.t - 600 }); });
      await l.goto("about:blank");
      await l.goto(u.adresse + "#aktie=NVDA");
    };
    u.befehl("github trödelt");
    await oeffnen();
    await l.getByLabel("ISIN aus Trade Republic", { exact: true }).fill("DE000TEST017");
    const satz = await l.locator(".schein p").first().innerText(), gefunden = await l.getByText("Nvidia Long von HSBC").waitFor({ timeout: 6000 }).then(() => true, () => false);
    pruefe("Gleich nach dem Öffnen getippt: Die Suche nach der ISIN wartet auf die Leitung", gefunden && /verbindet sich/.test(satz) && !(await l.getByText("Keine Verbindung").count()), satz);
    pruefe("Die App ist auch dann schnell verbunden, wenn GitHub trödelt", await l.locator(".zustand", { hasText: "Live" }).waitFor({ timeout: 500 }).then(() => true, () => false));
    await knopf("Ich bin drin").click();
    await knopf("Bin raus").waitFor();
    await oeffnen();
    await knopf("Bin raus").click({ timeout: 1200 });
    const handy = (await l.evaluate(() => Speicher.wert("kennung"))).slice(0, 6), verkauft = await bis(async () => !JSON.parse(await u.lage()).kaeufe[handy]?.length, 9); // beim System, nicht nur auf dem Bildschirm
    pruefe("Gleich nach dem Öffnen „Bin raus“: Das wartet auf den frischen Stand", verkauft && await l.getByRole("heading", { name: "Dein Schein" }).waitFor({ timeout: 6000 }).then(() => true, () => false)
      && !/Das geht nur/.test(await l.locator("#hinweis").innerText()), `${verkauft} · ${await l.locator("#hinweis").innerText()}`);
    u.befehl("github geht");
    // Am Wochenende meldet sich niemand: Das muss dann auch da stehen
    u.befehl("niemand da");
    await oeffnen();
    const einleitung = l.locator(".schein p").first();
    await einleitung.waitFor();
    pruefe("Meldet sich niemand, steht nach fünf Sekunden da, wann das System läuft", /verbindet sich/.test(await einleitung.innerText()) && await bis(async () => /schläft gerade.*Mo–Fr von 6:30 bis 22:20/.test(await einleitung.innerText()), 9), await einleitung.innerText());
    u.befehl("wieder da");
    // Der Code wurde geändert: Die App merkt es nebenher und fragt nach dem neuen
    await l.evaluate(async () => { const k = await Speicher.wert("schluessel"); await Speicher.setze("schluessel", { ...k, pruefwert: "früher" }); await Speicher.setze("konfig", { ...(await Speicher.wert("konfig")), pruefwert: "früher" }); });
    await l.goto("about:blank");
    await l.goto(u.adresse + "#start");
    pruefe("Der Code wurde geändert: Die App fragt nach dem neuen und nimmt ihn an", await l.locator("#hinweis", { hasText: "Der Code wurde geändert" }).waitFor().then(async () => {
      await l.getByLabel("Dein Code").fill(u.code);
      await l.getByRole("button", { name: "Weiter" }).click();
      await l.getByRole("button", { name: /Später|Los geht/ }).click();
      return l.locator(".zustand", { hasText: "Live" }).waitFor();
    }).then(() => true, () => false));
    await l.context().close();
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
    const lebt = await sichtbar(n).locator(".chart-zeile").filter({ hasText: "Live" }).waitFor().then(() => true, () => false);
    pruefe("Morgens läuft er von selbst wieder live", wach && lebt);
    // Ein eigener Kauf bleibt über Nacht stehen
    await n.evaluate(() => { location.hash = "aktie=NVDA"; });
    await n.getByLabel("ISIN aus Trade Republic").fill("DE000TEST017");
    await n.getByText("Nvidia Long von HSBC").waitFor();
    await knopfIn(n, "Ich bin drin").click();
    await knopfIn(n, "Bin raus").waitFor();
    const knockout = n.locator(".mein-kauf .trade p", { hasText: "Knock-out" });
    await kurs(n, "NVDA", 120);
    pruefe("Knock-out während der Börsenzeit: wertlos", await bis(async () => /erreicht, der Schein ist damit wertlos/.test(await knockout.innerText())), await knockout.innerText());
    u.befehl("feierabend");
    await n.locator(".zustand", { hasText: "Verbunden" }).waitFor();
    u.befehl("niemand da");
    await n.evaluate(async () => { const st = await Speicher.wert("stand"); await Speicher.setze("stand", { ...st, t: st.t - 10800 }); });
    await n.goto("about:blank");
    await n.goto(u.adresse + "#start");
    const oben = await n.getByText("Selbst gekauft").waitFor().then(() => n.locator(".trade").first().innerText(), () => ""), nachts = await obenSteht(n);
    await n.goto(u.adresse + "#aktie=NVDA");
    const nochDa = await knopfIn(n, "Bin raus").waitFor().then(() => true, () => false);
    pruefe("Nachts bleibt der eigene Kauf stehen", nochDa && /Nvidia[^]*Long, ca\. 34x[^]*50\s€/.test(oben) && !(await n.locator(".schein").isVisible()) && /^Die US-Börse ist zu\. Mit Nvidia liegst du \d+,\d\d € im (Plus|Minus)\.$/.test(nachts), `${oben} | ${nachts}`);
    await kurs(n, "NVDA", 120);
    pruefe("Außerhalb der Börsenzeit heißt es nicht gleich wertlos", await bis(async () => /Der Kurs steht gerade darunter\. Meist zählt/.test(await knockout.innerText())), await knockout.innerText());
    await bild(n, "eigener_kauf_nachts");
    await knopfIn(n, "Bin raus").click();
    pruefe("„Bin raus“ in der Nacht: Die App sagt, wann es geht", await n.locator("#hinweis", { hasText: "Das geht nur, wenn das System läuft" }).waitFor().then(() => true, () => false));
    u.befehl("wieder da");
    u.befehl("stand");
    await n.goto("about:blank");
    await n.goto(u.adresse + "#aktie=NVDA");
    await n.locator(".zustand", { hasText: "Live" }).waitFor();
    await knopfIn(n, "Bin raus").click();
    await n.getByRole("heading", { name: "Dein Schein" }).waitFor();
    await n.evaluate(() => { location.hash = "aktie=META"; });
    await sichtbar(n).first().waitFor();
    u.befehl("feierabend");
    pruefe("Feierabend: Die App weiß sofort, dass das System schläft", await n.locator(".zustand", { hasText: "Verbunden" }).waitFor().then(() => n.locator(".chartkarte > p.leise").isVisible(), () => false));
    await n.getByLabel("ISIN aus Trade Republic").fill("DE000TEST017");
    pruefe("Nachts sagt das Formular, wann Eintragen geht, der Fokus geht trotzdem", /schläft gerade.*Mo–Fr von 6:30 bis 22:20/.test(await n.locator(".schein").innerText())
      && !(await n.locator(".schein .dreher").count()) && await knopfIn(n, "Meta im Fokus").click().then(() => n.locator("#hinweis", { hasText: "in deinem Fokus" }).waitFor()).then(() => true, () => false));
    await bild(n, "schein_nacht");
    await n.context().close();
  }
  if (!daten) { // So war es am 23.12.2026: Das Tageslimit bei ntfy ist verbraucht. Startseite und Antworten kommen trotzdem, denn sie gehen über die Relays
    const w = await seite("light", { standalone: true, push: false }), standZeit = async () => (await w.evaluate(() => Speicher.wert("stand")))?.t || 0;
    u.befehl("ntfy voll");
    await w.goto(u.adresse + "#code=" + u.code);
    await w.getByRole("button", { name: /Später|Los geht/ }).click();
    await w.locator(".zustand", { hasText: "Live" }).waitFor();
    const vorher = await standZeit();
    u.befehl("stand");
    const frisch = await bis(async () => (await standZeit()) > vorher), weg = await w.evaluate(async () => (await Speicher.wert("stand")).weg);
    await w.getByRole("button", { name: "Stand jetzt" }).click();
    const geantwortet = await w.locator("#blatt").getByRole("heading", { name: "Stand jetzt" }).waitFor().then(() => true, () => false);
    await w.locator("#blatt").getByRole("button", { name: "Schließen" }).click();
    pruefe("Tageslimit bei ntfy verbraucht: Startseite und Antworten kommen trotzdem an", frisch && weg === "relay" && geantwortet, `${frisch} · ${weg} · ${geantwortet}`);
    u.befehl("ntfy geht");
    const { ntfy, extra } = JSON.parse(await u.lage());
    pruefe("Über ntfy gehen nur noch die Meldungen selbst, der erste Stand und der vor jedem Feierabend", ntfy.stand <= 4 && ntfy.daten < 40, JSON.stringify(ntfy));
    const aktie = async (name) => {
      const t = Date.now();
      await w.evaluate((x) => { location.hash = "aktie=" + x; }, name);
      return bis(async () => JSON.parse(await u.lage()).gefragt.some((f) => f.includes(name)) && (await sichtbar(w).first().isVisible())).then((da) => (da ? Date.now() - t : 0));
    };
    const direkt = await aktie("AVGO"), danach = JSON.parse(await u.lage()).extra;
    pruefe("Fragen gehen über die Leitung, die schon steht", direkt && danach === extra, `${direkt} ms, eigens aufgebaut: ${danach - extra}`);
    u.befehl("verstummen");
    const umweg = await aktie("MSFT"), lage = await u.lage();
    pruefe("Ist sie nach einem Netzwechsel tot, kommen Frage und Antwort über eine neue", umweg >= 1400 && JSON.parse(lage).extra > danach, `${umweg} ms\n   ${lage}`);
    await w.context().close();
  }
  const breite = await h.evaluate(() => document.documentElement.scrollWidth - Math.min(innerWidth, screen.width)); // innerWidth wächst in Chromium mit
  pruefe("Nichts ragt seitlich heraus", breite <= 0, `${breite} px`);
  await probe.schluss();
})().catch(async (e) => { console.error("ABBRUCH", e); await abbruch(); process.exit(2); });
