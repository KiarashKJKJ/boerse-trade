// Countdown für US-Zahlen: Läuft er auf die Sekunde richtig, springt er um, stimmt die Rangliste seit der Zahl, und wird sie richtig herum gelesen?
// Ohne Internet (tests/app_umgebung.py), Kurse und Werte sind ausgedacht. Die Uhren von Handy und System gehen im Test vor, damit niemand warten muss.
//
//   node tests/app_uszahlen.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau, kurs, sekundenBis, vorstellen } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const glatt = (t) => t.replaceAll("\u00a0", " ").replaceAll("−", "-").replace(/\s*\n+\s*/g, " | ").trim();
const KURSE = { NVDA: 141.7, AAPL: 342.9, MSFT: 497.8, AVGO: 349.1, META: 641.1, TSLA: 388.4, ORCL: 171.2, DIS: 104.3, QQQ: 500 }, NAMEN = { NVDA: "Nvidia", AAPL: "Apple", MSFT: "Microsoft", AVGO: "Broadcom", META: "Meta", TSLA: "Tesla", ORCL: "Oracle", DIS: "Walt Disney" };

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 8) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 40))) { const x = await tun(); if (x) return x; } return null; };
  let vor = sekundenBis(14, 27); // Im Test ist es kurz vor halb drei, die US-Börse macht in einer Stunde auf
  const jetzt = () => Date.now() / 1000 + vor;
  /** Beide Uhren weiterstellen. Zurück geht es nie, sonst hielte die App alles Neue für veraltet. */
  const springe = async (sekunden, ...seiten) => { vor = Math.round(vor + sekunden); for (const x of seiten) await vorstellen(x, vor); u.befehl(`uhr ${vor}`); };
  const handy = async () => {
    const x = await seite("dark", { standalone: true, push: false });
    await vorstellen(x, vor);
    await x.goto(u.adresse + "#code=" + u.code);
    await x.getByRole("button", { name: /Später|Los geht/ }).click();
    await bis(() => x.evaluate(async () => (await Speicher.wert("stand")) && (await Speicher.wert("kalender"))));
    return x;
  };
  u.befehl(`uhr ${vor}`);
  u.befehl("boersenstart 3780");
  const s = await handy(), hin = (ort, x = s) => x.evaluate((o) => { location.hash = o; }, ort), text = async (e) => ((await e.count()) ? glatt(await e.innerText().catch(() => "")) : "");
  const uhr = s.locator(".uhrwerk:not(.klein)"), gesagt = async () => (await text(s.locator(".startsatz"))).replaceAll(" | ", " "), karte = s.locator('#inhalt a.startkarte[href="#uszahlen"]');
  const reihen = (x = s) => x.locator(".rennen").evaluate((r) => [...r.querySelectorAll(".reihe:not(.weg)")].sort((a, b) => a.style.getPropertyValue("--platz") - b.style.getPropertyValue("--platz")).map((e) => `${e.querySelector(".wer b").innerText} ${e.lastElementChild.innerText}`).join().replaceAll("\u00a0", " ").replaceAll("−", "-"));
  /** Alle Kurse so weit bewegen, in Prozent seit der Zahl. */
  const bewegen = async (weit, x = s) => { for (const [k, preis] of Object.entries(KURSE)) await kurs(x, k, preis * (1 + (weit[k] ?? 0) / 100), 0, 4, weit[k] ?? 0); };
  const rangliste = (weit) => Object.entries(weit).filter(([k]) => NAMEN[k]).sort(([, a], [, b]) => b - a).map(([k, v]) => `${NAMEN[k]} ${v > 0 ? "+" : ""}${v.toFixed(1).replace(".", ",")} %`).join();

  // 1. Tage vorher
  const { n: naechster, t: dann } = await s.evaluate(async () => { const { zahlentermine } = await import("./uszahlen.js"); return zahlentermine((await Speicher.wert("kalender")).k).find((x) => x.t > Date.now() / 1000); });
  pruefe("Tage vorher ist auf der Startseite noch nichts zu sehen", (await karte.count()) === 0 && dann - jetzt() > 86400, `${naechster} ${dann}`);
  await hin("#uszahlen");
  await uhr.waitFor();
  const rest = dann - jetzt(), tage = Math.floor(rest / 86400), std = Math.floor((rest % 86400) / 3600);
  pruefe("Auf der Seite dazu läuft der Countdown bis zum nächsten Termin", (await text(uhr)).startsWith(`${tage} ${tage === 1 ? "Tag" : "Tage"} ${std} Std | bis `) && (await gesagt()) === naechster, `${tage} ${std}: ${await text(uhr)} ${await gesagt()}`);

  // 2. Kurz vorher
  await hin("#start");
  u.befehl("uszahlen 60");
  await karte.waitFor();
  const t = await s.evaluate(async () => { const { zahlentermine } = await import("./uszahlen.js"); return zahlentermine((await Speicher.wert("kalender")).k).find((x) => x.t > Date.now() / 1000).t; });
  const zeigt = async () => { const [, m, sek] = /in (\d+):(\d\d)/.exec(await text(karte)) || []; return [60 * m + Number(sek), t - jetzt()]; };
  const [erst, soll] = await zeigt();
  await s.waitForTimeout(2100);
  const [spaeter, sollSpaeter] = await zeigt();
  pruefe("Kurz vorher steht der Countdown auf der Startseite und geht auf die Sekunde genau", Math.abs(erst - soll) < 1.6 && Math.abs(spaeter - sollSpaeter) < 1.6 && spaeter < erst && /^Kerninflation \(PCE\) in \d:\d\d \| Heute um 14:\d\d Uhr\. Erwartet 0,2 %, zuletzt 0,3 %\.$/.test(await text(karte)), `${erst} ${soll} · ${spaeter} ${sollSpaeter}: ${await text(karte)}`);
  await bild(s, "uszahlen_startseite");
  await karte.click();
  await uhr.waitFor();
  const lesart = await text(s.locator(".lesart")), grad = parseFloat(await uhr.evaluate((e) => e.style.getPropertyValue("--grad")));
  pruefe("Ein Tipp öffnet die Seite: So liest du die Zahl", /^So liest du die Zahl \| Mehr als 0,2 % ist eher schlecht für Long\. \| Weniger als 0,2 % ist eher gut für Long\. \| Steigen die Preise stark, bleiben die Zinsen länger hoch\./.test(lesart) && /wertlos sein, auch wenn du die Zahl richtig geraten hast/.test(await text(s.locator(".karte.warnung").first())), lesart);
  pruefe("Der Ring füllt sich in der letzten Stunde", Math.abs(grad - 360 * (1 - (t - jetzt()) / 3600)) < 1, `${grad}`);
  await bild(s, "uszahlen_vorher");
  u.befehl("uszahlen vorab");
  const meldung = await bis(() => s.evaluate(async () => (await Speicher.alle()).find((m) => m.d?.uz)?.i));
  await hin(`#m=${meldung}`);
  pruefe("Die Meldung 15 Minuten vorher öffnet denselben Countdown", Boolean(await bis(async () => /^\d:\d\d \| bis heute um 14:\d\d$/.test(await text(uhr)) && /Die Meldung um \d\d:\d\d Uhr/.test(await text(s.locator("#inhalt"))))), await text(s.locator("#inhalt")));
  await hin("#kalender");
  await s.locator(".termine details", { hasText: "Kerninflation (PCE)" }).first().locator("summary").click();
  await s.locator(".termine").getByRole("link", { name: "Zum Countdown" }).first().click();
  pruefe("Auch vom Kalender führt ein Knopf dorthin", Boolean(await bis(async () => (await s.evaluate(() => location.hash)) === `#uszahlen=${t}` && /^\d:\d\d \| bis heute um 14:\d\d$/.test(await text(uhr)))), await s.evaluate(() => location.hash));

  // 3. Die Zahl kommt
  await springe(t - jetzt() - 4.5, s);
  await bewegen({});
  const zuletzt = await bis(async () => { const x = await text(uhr); return /^0:0[1-3] \|/.test(x) && x; });
  const los = await bis(async () => { const x = await text(uhr); return /^Jetzt \|/.test(x) && x; });
  pruefe("Die letzten Sekunden, dann springt die Uhr um", zuletzt && los === "Jetzt | Die Zahlen kommen gerade" && Math.abs(t - jetzt()) < 1.6 && (await uhr.getAttribute("class")).includes("los"), `${zuletzt} · ${los} · ${t - jetzt()}`);
  await s.waitForTimeout(1000);
  const runter = { NVDA: -1.3, AVGO: -1.6, META: -0.7, MSFT: -0.4, AAPL: -0.5, TSLA: -1.1, ORCL: -0.9, DIS: 0.2, QQQ: -0.8 };
  await bewegen(runter);
  pruefe("Sind die Kurse schneller als die Zahl, zählen die Kurse", Boolean(await bis(async () => /^Fällt \| der ganze Markt$/.test(await text(uhr)) && (await gesagt()) === "Kerninflation (PCE) Die Zahlen kommen gerade, der Kurs ist schon schneller. Der Nasdaq fällt seitdem: -0,8 %.")), `${await text(uhr)}: ${await gesagt()}`);
  pruefe("Die Rangliste zeigt, wer seit der Zahl läuft", (await bis(async () => (await reihen()) === rangliste(runter))) && /Seit 14:\d\d Uhr \| Nasdaq -0,8 %/.test(await text(s.locator("section.karte", { has: s.locator(".rennen") }))), `${rangliste(runter)} statt ${await reihen()}`);
  u.befehl("uszahlen da US Core PCE Price Index M/M Actual 0.4% (Forecast 0.2%, Previous 0.3%)");
  const schlecht = await bis(async () => /^Schlecht \| für Long$/.test(await text(uhr)) && (await gesagt()));
  pruefe("Dann steht groß da, ob sie gut oder schlecht war", /höher als erwartet\. Der Nasdaq fällt seitdem: -0,8 %\.$/.test(schlecht || "") && (await uhr.getAttribute("class")).includes("schlecht"), `${await text(uhr)}: ${await gesagt()}`);
  pruefe("Mit dem Wert, der Prognose und dem letzten Mal", /Kerninflation \(PCE\)[^|]* \| erwartet 0,2 %, zuletzt 0,3 % \| 0,4 % \| höher als erwartet/.test(await text(s.locator("#inhalt"))), await text(s.locator("#inhalt")));
  await s.waitForTimeout(600);
  await bild(s, "uszahlen_schlecht");
  const hoch = { ...runter, NVDA: 1.3, AVGO: 0.6, META: 0.7, MSFT: 0.4, TSLA: 1.1, ORCL: 0.9, QQQ: 0.6 };
  await bewegen(hoch);
  pruefe("Dreht der Markt trotzdem ins Plus, steht das dabei: Es zählt der Kurs", Boolean(await bis(async () => /Aber der Nasdaq steigt trotzdem: \+0,6 %\. Es zählt der Kurs\.$/.test(await gesagt()) && (await reihen()) === rangliste(hoch))), `${await gesagt()} ${await reihen()}`);
  await hin("#start");
  pruefe("Auf der Startseite steht es kurz und knapp", Boolean(await bis(async () => /höher als erwartet \| Schlecht für Long\. Seitdem: Nvidia \+1,3 %, Apple -0,5 %$/.test(await text(karte)))), await text(karte));

  // 4. Ein Handy, das erst danach geöffnet wird, kennt die Kurse vor der Zahl nur vom System
  const zweites = await handy();
  await hin("#uszahlen", zweites);
  await zweites.locator(".rennen").waitFor();
  await bewegen(hoch, zweites);
  pruefe("Wer die App erst danach öffnet, sieht dieselbe Rangliste", Boolean(await bis(async () => (await reihen(zweites)) === rangliste(hoch))), await reihen(zweites));
  await zweites.setViewportSize({ width: 320, height: 700 });
  await zweites.evaluate(() => { document.documentElement.style.fontSize = "27px"; });
  await zweites.waitForTimeout(500);
  const heraus = await zweites.locator("#inhalt").evaluate((k) => [...k.querySelectorAll("*")].filter((e) => { const r = e.getBoundingClientRect(); return r.width && (r.right > innerWidth + 1 || r.left < -1) && !e.closest(".filter"); }).map((e) => `${e.tagName}.${e.className}`).slice(0, 5).join(", "));
  pruefe("Schmales Handy mit großer Schrift: Nichts ragt heraus", !heraus, heraus);
  await bild(zweites, "uszahlen_gross");
  await zweites.close();

  // 5. Anderthalb Stunden später
  await springe(5500, s);
  await s.evaluate(() => document.dispatchEvent(new Event("visibilitychange"))); // wieder aus der Tasche geholt
  pruefe("Nach anderthalb Stunden verschwindet die Karte von der Startseite", Boolean(await bis(async () => (await karte.count()) === 0, 12)), await text(karte));
  await hin("#uszahlen");
  await uhr.waitFor();
  const wieder = s.locator("#inhalt .filter button").first();
  pruefe("Die Seite zählt dann bis zum nächsten Termin", (await text(uhr)).includes(" Std | bis ") && (await gesagt()) === naechster, `${await text(uhr)} ${await gesagt()}`);
  await wieder.click();
  pruefe("Was heute herauskam, steht weiter vorn in der Reihe", Boolean(await bis(async () => /^Schlecht \| für Long$/.test(await text(uhr)))), `${await text(wieder)}: ${await text(uhr)}`);

  // 6. Beim Arbeitsmarkt ist vorher nicht klar, was gut ist
  u.befehl("uszahlen 60 jobs");
  await hin("#start");
  await karte.waitFor();
  await karte.click();
  pruefe("Arbeitsmarkt: Hier entscheidet der Kurs, das steht vorher da", Boolean(await bis(async () => /^So liest du die Zahl \| Hier ist vorher nicht klar, was gut ist: Viele neue Jobs zeigen/.test(await text(s.locator(".lesart"))))), await text(s.locator(".lesart")));
  const jobs = await s.evaluate(async () => { const { zahlentermine } = await import("./uszahlen.js"); return zahlentermine((await Speicher.wert("kalender")).k).find((x) => x.t > Date.now() / 1000).t; });
  await springe(jobs - jetzt() - 3, s);
  await bewegen(hoch); // Von hier aus zählt es jetzt
  await bis(async () => /^Jetzt \|/.test(await text(uhr)));
  await s.waitForTimeout(1000);
  u.befehl("uszahlen da US Non-Farm Payrolls Actual 254K (Forecast 180K, Previous 172K)");
  pruefe("Mehr Jobs als erwartet und kaum Bewegung: noch keine klare Richtung", Boolean(await bis(async () => /^Ruhig \| noch keine klare Richtung$/.test(await text(uhr)) && /Der Nasdaq bewegt sich seitdem kaum: ±0,0 %\.$/.test(await gesagt()))), `${await text(uhr)}: ${await gesagt()}`);
  await kurs(s, "QQQ", 500 * 1.006 * 1.005, 0, 4, 1.1);
  pruefe("Steigt der Markt, steht genau das da", Boolean(await bis(async () => /^Steigt \| der ganze Markt$/.test(await text(uhr)) && /Der Nasdaq steigt seitdem: \+0,5 %\.$/.test(await gesagt()))), `${await text(uhr)}: ${await gesagt()}`);
  await bild(s, "uszahlen_jobs");
  await probe.schluss();
})().catch(async (e) => {
  console.error(e);
  await abbruch();
  process.exit(1);
});
