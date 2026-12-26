// Probe mit der veröffentlichten App und dem laufenden System (auf GitHub, nach jedem Veröffentlichen), im Kern von Safari.
// Sie liest nur mit und stellt eine Frage. Die Antwort geht allein an diese Probe: Auf euren Handys erscheint davon nichts.
// Der Code kommt aus dem Secret NTFY_THEMA und nie ins Protokoll.
//
//   NTFY_THEMA=… node tests/app_veroeffentlicht.cjs <Adresse der App> [webkit|chromium]
const playwright = require("playwright");

const [adresse, art = "webkit"] = process.argv.slice(2), code = (process.env.NTFY_THEMA || "").trim();
const ohneCode = (t) => (code ? String(t).replaceAll(code, "***").replaceAll(code.toLowerCase(), "***") : String(t));
const ergebnis = [], fehlten = [];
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
  const b = await playwright[art].launch(), fehler = [];
  const handy = async () => {
    const k = await b.newContext({ viewport: { width: 440, height: 956 }, isMobile: true, hasTouch: true, locale: "de-DE", timezoneId: "Europe/Berlin",
      userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1" });
    await k.addInitScript(() => { // wie vom Home-Bildschirm geöffnet
      Object.defineProperty(navigator, "standalone", { value: true });
      const echt = window.matchMedia.bind(window);
      window.matchMedia = (f) => (f.includes("display-mode") ? { matches: true, addEventListener() {} } : echt(f));
    });
    const s = await k.newPage();
    s.setDefaultTimeout(20000);
    return s;
  };
  const s = await handy();
  // Kommt eine Datei der App nicht an, steht das am Ende dabei (nur Pfad und Status)
  const eigenerPfad = (r) => (r.url().startsWith(adresse) ? new URL(r.url()).pathname : "");
  s.on("response", (r) => { if (r.status() >= 400 && eigenerPfad(r)) fehlten.push(`${r.status()} ${eigenerPfad(r)}`); });
  s.on("requestfailed", (r) => { if (eigenerPfad(r)) fehlten.push(`abgebrochen ${eigenerPfad(r)}`); });
  let beiNtfy = -1; // so viele Teile von Meldungen hat die App dort bekommen
  s.on("response", async (r) => { if (r.ok() && /\/json\?poll=1/.test(r.url())) beiNtfy = (await r.text().catch(() => "")).split(/"event": ?"message"/).length - 1; });
  s.on("pageerror", (e) => fehler.push(String(e)));
  s.on("console", (m) => { if (m.type() === "error") fehler.push(m.text()); });
  const oeffne = (ort) => s.evaluate((ort) => { location.hash = ort; }, ort);

  let t = Date.now();
  await s.goto(adresse + "#code=" + code);
  await s.getByRole("heading", { name: "Passt!" }).waitFor();
  pruefe("Die App lädt und nimmt den Code an", true, seit(t));
  await s.getByRole("button", { name: /Später|Los geht/ }).click();
  t = Date.now();
  if (await bis(async () => (await s.locator(".meldung").count()) > 0, 20)) pruefe("Verlauf entschlüsselt", true, `${await s.locator(".meldung").count()} Meldungen nach ${seit(t)}`);
  else { // an Feiertagen und am Wochenende normal: Zwölf Stunden lang kam keine Meldung. Die Charts vom Feierabend liegen trotzdem da, die Startseite zeigt sie nicht
    const da = await s.evaluate(async () => (await Speicher.alle()).map((m) => m.fr === "aktie"));
    pruefe("Verlauf ist leer, weil zwölf Stunden lang keine Meldung kam", da.every(Boolean) && (da.length > 0) === (beiNtfy > 0) && await s.locator(".leer").isVisible(), `bei ntfy liegen ${beiNtfy}, davon Charts zu ${da.length} Aktien`);
  }
  await oeffne("mehr"); // „Freunde einladen“: Der Link geht nur an ein zweites Handy in dieser Probe
  await s.evaluate(() => { navigator.share = async (was) => { window.geteilt = was.url; }; });
  await s.getByRole("button", { name: "Link zur App teilen" }).click();
  const einladung = await bis(() => s.evaluate(() => window.geteilt), 5) || "";
  pruefe("Der Link für Freunde bringt den Code mit und bleibt beim Verschicken ganz", /#code=[\w-]*[A-Za-z0-9]$/.test(einladung)); // auf „-“ am Ende achten Messenger nicht
  const freund = await handy();
  await freund.goto(einladung || adresse);
  pruefe("Ein Freund ist damit eingerichtet, ohne etwas einzutippen", await freund.getByRole("heading", { name: "Passt!" }).waitFor().then(() => true, () => false));
  await freund.context().close();
  await oeffne("start");
  const wach = await bis(async () => (await s.locator(".zustand").innerText()) === "Live", 60);
  if (!wach) {
    console.log("Das System schläft gerade (es läuft Mo–Fr von 6:30 bis 22:20 Uhr, mit Quartalszahlen am Abend bis 23:55 Uhr): ohne Frage und Stand");
    const aktien = await s.evaluate(async () => [...new Set((await Speicher.alle()).filter((m) => m.fr === "aktie" && m.c && !m.an).map((m) => m.s))]);
    console.log(`Charts vom Feierabend: ${aktien.length} Aktien`); // liegen 12 Stunden bereit, am Wochenende also nicht mehr
    if (aktien.length) {
      await oeffne("aktie=" + aktien[0]);
      const tag = await bis(async () => { await s.locator(".takte").getByRole("button", { name: "1 Tag", exact: true }).click(); return (await s.locator(".chartkarte .chart:visible").first().getAttribute("aria-label")).includes(" Tages-Kerzen von "); }, 15);
      pruefe("Nachts steht der eigene Chart da", tag && (await s.locator(".tv").count()) === 0, (await s.locator(".chartkarte > p.leise").innerText()).split(". ")[0]);
    }
  } else {
    pruefe("Stand vom laufenden System", true, `${seit(t)}, über ${await s.evaluate(async () => (await Speicher.wert("stand")).weg)}`);
    t = Date.now();
    await s.getByRole("button", { name: "Stand jetzt" }).click();
    const blatt = s.locator("#blatt"), da = await bis(async () => (await blatt.locator("h2").filter({ hasText: "Stand jetzt" }).count()) > 0 && (await blatt.locator(".dreher").count()) === 0, 25);
    pruefe("Das System beantwortet eine Frage aus der App", da, seit(t));
    await blatt.getByRole("button", { name: "Schließen" }).click();
    await oeffne("mehr");
    const aktien = await s.evaluate(async () => { const x = await Speicher.wert("stand"); return { aktien: x.w.map((w) => w.s), handys: x.d.length, handel: x.ph !== "zu" }; });
    if (aktien.handel) pruefe("Live-Kurse von Yahoo", await bis(async () => (await s.locator("dd").allInnerTexts()).some((x) => x.includes("verbunden")), 40), seit(t));
    else console.log("In New York handelt gerade niemand (früh am Morgen oder Feiertag): Die Charts zeigen die letzten Kerzen, live läuft nichts");
    console.log("Angemeldete Handys: " + aktien.handys);
    await oeffne("aktie=" + aktien.aktien[0]);
    const lebt = () => bis(async () => (aktien.handel ? /^Live/ : /Schluss\s*\d/).test(await s.locator(".chartkarte .chart:visible .chart-zeile").first().innerText()), 45);
    pruefe(aktien.handel ? "Eigener Kerzen-Chart läuft live mit" : "Eigener Kerzen-Chart ist da", await lebt(), aktien.aktien[0]);
    if (!(await s.locator(".takte").count())) console.log("Das laufende System schickt noch keine anderen Kerzenlängen (das kann erst der nächste Lauf)");
    else for (const [name, wort] of [["1 Min", "1-Minuten"], ["15 Min", "15-Minuten"], ["1 Std", "Stunden"], ["1 Tag", "Tages"]]) {
      t = Date.now();
      await s.locator(".takte").getByRole("button", { name, exact: true }).click();
      const da = await bis(async () => (await s.locator(".chartkarte .chart:visible").first().getAttribute("aria-label")).includes(` ${wort}-Kerzen von `), 25), nach = seit(t), live = da && await lebt();
      const kerzen = da ? await s.locator(".chartkarte .chart:visible").first().evaluate((e) => [...e.querySelectorAll("path[class^=docht]")].reduce((n, p) => n + p.getAttribute("d").split("M").length - 1, 0)) : 0;
      pruefe(`Großer Chart: ${name}`, live && kerzen >= 60, `${kerzen} Kerzen nach ${nach}${live || !aktien.handel ? "" : ", läuft nicht live"}`);
    }
    pruefe("Fokus und das Formular für den eigenen Schein sind da", await s.locator("button.merker[aria-pressed]").isVisible() && await s.locator(".schein").isVisible());
    t = Date.now(); // ein öffentliches Beispiel von HSBC, dasselbe wie in quellentest.py. Eingetragen wird nichts
    await s.getByLabel("ISIN aus Trade Republic").fill("DE000HS4ZUK6");
    const antwort = s.locator(".schein .fund .text"), gefunden = await antwort.waitFor({ timeout: 26000 }).then(() => antwort.innerText(), () => "");
    pruefe("Zu einer ISIN antwortet das System", Boolean(gefunden) && !/stimmt nicht|Keine Verbindung/.test(gefunden), seit(t));
    await s.locator("summary", { hasText: "TradingView" }).click();
    const rahmen = await bis(async () => s.frames().find((f) => f.url().includes("tradingview")), 15);
    pruefe("Chart von TradingView auf Wunsch", rahmen && await bis(async () => (await rahmen.locator("canvas").count()) > 2, 30));
  }
  // Der Kalender liegt zwei Wochen lang auf den Relays, also auch nachts. Nur ganz am Anfang fehlt er, bis das System ihn das erste Mal hingelegt hat
  await oeffne("kalender");
  const termine = await bis(() => s.evaluate(async () => { const k = await Speicher.wert("kalender"); return k && { anzahl: k.k.length, bis: k.bis, alter: Math.round(Date.now() / 1000 - k.t) }; }), 6);
  if (termine) pruefe("Kalender mit Terminen", await bis(async () => (await s.locator(".tage button").count()) > 0 && (await s.locator(".termine .zeile").count()) > 0, 6), `${termine.anzahl} bis ${termine.bis}, ${(termine.alter / 3600).toFixed(1)} Stunden alt`);
  else console.log("Kalender: noch keine Termine da, das System legt sie erst hin");
  // Was neben den Terminen liegt: ISIN (Knopf zu Trade Republic), gewöhnliche Tagesbewegung („Was wäre wenn?“) und die Sprünge nach Zahlen. Ins Protokoll kommen nur Anzahlen
  const neben = await s.evaluate(async () => { const { q = {}, i = {}, m = {} } = (await Speicher.wert("kalender")) || {}; return { q, i: Object.keys(i).length, m: Object.keys(m).length }; }), mitSprung = Object.keys(neben.q);
  if (!mitSprung.length) console.log("Sprünge nach Zahlen: noch keine da, das System legt sie erst hin");
  else {
    const je = Object.values(neben.q).map((zeilen) => zeilen.length);
    pruefe("ISIN, gewöhnlicher Tag und Sprünge nach Zahlen sind dabei", neben.i && neben.m && Math.min(...je) > 0, `zu ${neben.i}, ${neben.m} und ${je.length} Aktien, je ${Math.min(...je)} bis ${Math.max(...je)} Berichte`);
    // Zwei Kursstürze standen in jeder Zeitung: Meta −11,3 % am 30.10.2025, Netflix −10,1 % am 22.10.2025, jeweils am Tag nach den Zahlen
    const bekannt = [["META", "2025-10-29", -113], ["NFLX", "2025-10-21", -101]].map(([a, tag, soll]) => [neben.q[a]?.find((z) => z[0] === tag), soll]).filter(([z]) => z);
    if (bekannt.length) pruefe("Die Sprünge stimmen mit dem überein, was in der Zeitung stand", bekannt.every(([z, soll]) => z[1] === "n" && Math.abs(z[5] - soll) <= 4), `${bekannt.length} von 2 nachgesehen`);
    await s.getByRole("button", { name: "Zahlen", exact: true }).click();
    const klappe = s.locator(".termine details.klappe").first();
    await klappe.locator("summary").click().catch(() => {});
    pruefe("Im Kalender klappen sie auf", await bis(async () => (await klappe.locator(".sprung-chart button").count()) > 0 && /Hebel|Schein/.test(await klappe.locator(".urteil").innerText()), 6));
    await oeffne("aktie=" + mitSprung[0]);
    pruefe(`Auf der Seite der Aktie: Knopf zu Trade Republic${wach ? " und „Was wäre wenn?“" : ""}`, await bis(async () => /traderepublic\.com\/instrument\/[A-Z]{2}\w{10}$/.test(await s.locator(".griffe a").getAttribute("href")) && (!wach || await s.locator(".wenn .schieber").isVisible()), 8));
  }
  // Börsenstart live: Die Zeiten schickt das System mit jedem Stand
  const bz = await s.evaluate(async () => (await Speicher.wert("stand"))?.bz);
  if (!bz) console.log("Börsenstart live: Das laufende System schickt die Zeiten noch nicht mit");
  else {
    await oeffne("aktien");
    await s.locator(".startkarte").click().catch(() => {});
    const uhr = await bis(async () => { const x = await s.locator(".uhrwerk > b").first().innerText(); return /^\d/.test(x) && x; }, 6), vorher = Date.now() / 1000 < bz[0];
    pruefe("Börsenstart live: Uhr und Zeiten", uhr && bz[0] < bz[1] && bz[1] < bz[2] && Date.now() / 1000 < bz[2], `${vorher ? "noch" : "seit"} ${uhr}, ${await s.locator(".reihe").count()} Aktien`);
  }
  const stimmung = await s.evaluate(async () => (await Speicher.wert("stand"))?.sm?.[1]);
  if (stimmung === undefined) console.log("Stimmungs-Anzeige: Das System hat noch keinen Wert hingelegt");
  else {
    await oeffne("start");
    pruefe("Stimmungs-Anzeige auf der Startseite", await bis(async () => (await s.locator(".stimmungskarte").getAttribute("aria-label")).includes(` ${stimmung} von 100`), 6), `${stimmung} von 100`);
  }
  // Was die Sonntagsrechnung gezählt hat, liegt wie der Kalender zwei Wochen lang bereit. Ins Protokoll kommen nur Anzahlen
  const gezaehlt = await bis(() => s.evaluate(async () => {
    const g = await Speicher.wert("statistik"), mit = (was) => Object.keys(g.aktien).filter((a) => g.aktien[a][was]);
    return g && { alle: Object.keys(g.aktien).length, uhr: mit("uh"), starts: mit("st"), tage: Math.round((Date.now() / 1000 - g.t) / 86400) };
  }), 4);
  if (!gezaehlt) console.log("Börsen-Uhr und Starts: noch keine Zahlen da, das System legt sie erst hin");
  else {
    await oeffne("uhr=" + gezaehlt.uhr[0]);
    const strahlen = await bis(async () => (await s.locator(".uhrseite .strahlen rect").evaluateAll((e) => e.filter((x) => x.getBBox().height > 0).length)) || null, 6);
    pruefe("Börsen-Uhr", strahlen === 24 && /am wildesten$/.test(await s.locator(".uhrseite h1").innerText()), `zu ${gezaehlt.uhr.length} von ${gezaehlt.alle} Aktien, vor ${gezaehlt.tage} Tagen gerechnet`);
    await oeffne("starts=" + gezaehlt.starts[0]);
    const pfeile = await bis(async () => (await s.locator(".starts .pfeile i").count()) || null, 6), titel = await s.locator(".starts h1").innerText().catch(() => "");
    pruefe("„Was kommt nach so einem Start?“", pfeile > 9 && Number(/^Nach (\d+) /.exec(titel)?.[1]) === pfeile, `zu ${gezaehlt.starts.length} Aktien, ein Pfeil für jeden der ${pfeile} Starts`);
  }
  if (termine) {
    await oeffne("uszahlen");
    pruefe("Countdown für US-Zahlen", await bis(async () => /\d/.test(await s.locator(".uszahlen .uhrwerk b").first().innerText()) || /^(?:Jetzt|Gut|Schlecht|Steigt|Fällt|Ruhig|Gemischt)$/.test(await s.locator(".uszahlen .uhrwerk b").first().innerText()), 6));
  }
  const kennt = await s.evaluate(async () => (await Speicher.alle()).filter((m) => m.fr === "aktie" && !m.an).map((m) => [m.s, Boolean(m.d?.wa)])), mitGrund = kennt.filter(([, wa]) => wa);
  if (!mitGrund.length) console.log(`Warum bewegt sich die Aktie?: Zu ${kennt.length} Aktien liegen Charts bereit, aber noch keine Erklärung`);
  else {
    await oeffne("aktie=" + mitGrund[0][0]);
    pruefe("„Warum bewegt sich die Aktie?“ auf der Seite der Aktie", await bis(async () => (await s.locator("#inhalt .warum h2").innerText()).length > 3, 8), `Erklärung zu ${mitGrund.length} von ${kennt.length} Aktien`);
  }
  // Frag die App: Die Antwort rechnet das Handy selbst aus, auch wenn das System schläft
  await oeffne("start");
  await s.getByRole("button", { name: "Frag die App" }).click();
  await s.getByLabel("Deine Frage").fill("Wann öffnet die Börse?");
  await s.getByLabel("Deine Frage").press("Enter");
  pruefe("Frag die App: „Wann öffnet die Börse?“", await bis(async () => /^Die US-Börse (?:öffnet .*\d|hat gerade offen, noch bis \d|hat Montag bis Freitag offen)/.test(await s.locator(".antwort > h2").innerText()), 6));
  await s.locator("#blatt").getByRole("button", { name: "Schließen" }).click();
  const logo = await s.evaluate(async () => {
    const b = await createImageBitmap(await (await fetch(document.querySelector('link[rel="apple-touch-icon"]').href)).blob());
    return `${b.width} × ${b.height}`;
  }).catch(String);
  pruefe("Das Logo für den Home-Bildschirm lädt", logo === "512 × 512", logo);
  const bereich = await s.evaluate(async () => (await navigator.serviceWorker?.getRegistration())?.scope || "");
  pruefe("Hintergrund-Teil für Mitteilungen eingerichtet", bereich === adresse, bereich);
  // Ein einzelner Relay darf ausfallen, dafür gibt es mehrere
  const eigene = fehler.filter((f) => !/tradingview|Failed to load resource|policy violation: unload|WebSocket|Refused to apply a stylesheet/i.test(f));
  pruefe("Keine Fehler in der App", !eigene.length, eigene.slice(0, 4).join(" | "));
  await b.close();
  console.log(`${ergebnis.filter(Boolean).length} von ${ergebnis.length} Prüfungen bestanden`);
  process.exit(ergebnis.every(Boolean) ? 0 : 1);
})().catch((e) => {
  console.error("ABBRUCH", ohneCode(e.stack || e).slice(0, 900), `\nNicht geladen: ${ohneCode(fehlten.slice(0, 12).join(" · ")) || "nichts"}`);
  process.exit(2);
});
