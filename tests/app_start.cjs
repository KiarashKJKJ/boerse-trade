// „Börsenstart live“ in der App: die Karte auf der Startseite, der Countdown, die Rangliste vor und nach dem Start und die Mitteilung dazu.
// Ohne Internet (tests/app_umgebung.py), Kurse und Zeiten sind ausgedacht: Die Börse macht auf, wann der Test es sagt.
//
//   node tests/app_start.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau, kurs } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const VORHER = { Nvidia: 2.1, Broadcom: 1.3, Oracle: 0.7, Microsoft: 0.4, Tesla: 0, Apple: -0.3, "Walt Disney": -1.1, Meta: -2.4 }; // wie in app_umgebung.py
const KURSE = { NVDA: 141.7, AAPL: 342.9, MSFT: 497.8, AVGO: 349.1, META: 641.1, TSLA: 388.4, ORCL: 171.2, DIS: 104.3 };
const REGULAER = 1; // Handelsphase im Kurs-Strom

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 6) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 50))) { const x = await tun(); if (x) return x; } return null; };
  const s = await seite("dark", { standalone: true, push: false });
  await s.goto(u.adresse + "#code=" + u.code);
  await s.getByRole("button", { name: /Später|Los geht/ }).click();
  await s.locator(".trade").first().waitFor();
  const text = async (wo) => (await s.locator(wo).first().innerText()).replaceAll("\u00a0", " ").replaceAll("−", "-");
  const reiter = async (name) => { await s.locator("#leiste a", { hasText: name }).click(); await s.waitForTimeout(350); };
  /** Die sichtbaren Reihen von oben nach unten: [Name, Prozent, was darunter steht, Balken in Prozent der halben Breite mit Vorzeichen] */
  const reihen = () => s.locator(".rennen").evaluate((r) => [...r.querySelectorAll(".reihe:not(.weg)")].map((e) => {
    const b = e.querySelector(".balkenfeld i"), feld = b.parentElement.getBoundingClientRect(), i = b.getBoundingClientRect(), mitte = feld.left + feld.width / 2, zahl = e.querySelector(".pille").textContent.replace("−", "-").replace(",", ".").replace("±", "");
    return { platz: Number(e.style.getPropertyValue("--platz")), name: e.querySelector(".wer b").textContent, v: zahl === "–" ? null : parseFloat(zahl), klein: e.querySelector("small").textContent.replaceAll("\u00a0", " ").replaceAll("−", "-"),
      balken: b.className === "null" ? 0 : ((b.className === "hoch" ? i.right : i.left) - mitte) / (feld.width / 2) };
  }).sort((a, b) => a.platz - b.platz));
  const folge = async () => (await reihen()).map((r) => r.name).join();
  const sekunden = async (wo = ".uhrwerk > b") => { const [m, sek] = (await text(wo)).split(":").map(Number); return m * 60 + sek; };

  // 1. Die reinen Rechenregeln, mit Werten zum Nachrechnen von Hand
  const regeln = await s.evaluate(async () => {
    const { abschnitt, dauer, rangliste, startsatz } = await import("./boersenstart.js"), glatt = (z) => z.map((t) => t.map((x) => x.dick ?? x).join("")).join(" ").replaceAll("\u00a0", " ").replaceAll("−", "-");
    const w = [{ s: "A", n: "A", k: 102, v: 0.02, o: 101 }, { s: "B", n: "B", k: 97, v: -0.03 }, { s: "C", n: "C", k: 50, v: 0 }], preis = { A: { kurs: 99.99, v: -0.0001 }, B: { kurs: 98, v: -0.02 }, C: null };
    const kurz = (l) => l.map((x) => `${x.s} ${x.v === null ? "–" : (x.v * 100).toFixed(2)} ${x.start === null ? "–" : (x.start * 100).toFixed(2)} ${x.dreht}`).join(" | ");
    return { dauer: [0, 59.9, 60, 899, 3599, 3600, 4020, 86399, 86400, 190000, -5].map(dauer), teile: [99, 100, 199, 200].map((t) => abschnitt([100, 150, 200], t)).join() + abschnitt(undefined, 5),
      vor: kurz(rangliste(w, (s) => preis[s], "vor")), offen: kurz(rangliste(w, (s) => preis[s], "offen", new Map([["B", 100]]))),
      saetze: [startsatz("vor", [{ n: "A", v: 0.021 }, { n: "B", v: -0.024 }], 520), startsatz("vor", [{ n: "A", v: 0.004 }, { n: "B", v: -0.004 }], 30), startsatz("vor", [], 5000), startsatz("offen", [], 0),
        startsatz("offen", [{ n: "A", v: 0.0125 }, { n: "B", v: -0.0091 }], 0), startsatz("offen", [{ n: "A", v: 0.002 }, { n: "B", v: -0.0091 }], 0), startsatz("offen", [{ n: "A", v: 0.002 }, { n: "B", v: -0.002 }], 0)].map(glatt) };
  });
  pruefe("Zeiten: 0:59, 14:59, 1:07 Std, 2 Tage 4 Std", regeln.dauer.join() === "0:00,0:59,1:00,14:59,59:59,1:00 Std,1:07 Std,23:59 Std,1 Tag 0 Std,2 Tage 4 Std,0:00" && regeln.teile === "vor,offen,offen,", JSON.stringify(regeln));
  // A: gestern 100, Eröffnung 101 (+1 %), jetzt 99,99: seit dem Start −1 %, also gedreht. B: gestern 100, die App hat die Eröffnung bei 100 selbst gesehen
  pruefe("Vor dem Start zählt seit gestern, danach seit dem ersten Kurs. Wer die Richtung wechselt, „dreht“", regeln.vor === "A -0.01 – false | B -2.00 – false | C – – false" && regeln.offen === "A -1.00 1.00 true | B -2.00 0.00 false | C – – false", `${regeln.vor} || ${regeln.offen}`);
  pruefe("Der Satz darunter sagt das Wichtigste", JSON.stringify(regeln.saetze) === JSON.stringify(["In 9 Minuten geht es los. B fällt schon: -2,4 %.", "Gleich geht es los. Vorher bewegt sich kaum etwas.", "Bald geht es los.", "Die Börse ist offen. Die ersten Kurse kommen gerade.",
    "A zieht los: +1,3 %. B fällt: -0,9 %.", "B fällt: -0,9 %.", "Ruhiger Start. Noch zieht keine Aktie los."]), JSON.stringify(regeln.saetze));

  // 2. Die Karte: auf der Startseite nur rund um den Start, auf „Aktien“ immer
  const karte = s.locator(".startkarte"), vorherKeine = await karte.count();
  await reiter("Aktien");
  const spaeter = await text(".startkarte");
  await reiter("Signale");
  u.befehl("boersenstart 7200");
  await bis(() => s.evaluate(() => Speicher.wert("stand").then((x) => x.ph === "vor")));
  await s.waitForTimeout(300);
  const zuFrueh = await karte.count();
  u.befehl("boersenstart 600");
  await karte.waitFor();
  const jetzt = await text(".startkarte");
  pruefe("Zwei Stunden nach dem Start und zwei Stunden davor steht keine Karte auf der Startseite, zehn Minuten vorher schon", !vorherKeine && !zuFrueh && /^Börsenstart in (?:10:00|9:5\d)\s+Vorher am stärksten: Meta -2,4 %, Nvidia \+2,1 %$/.test(jetzt), jetzt);
  pruefe("Auf „Aktien“ steht sie den ganzen Tag", /^Seit dem Börsenstart\s/.test(spaeter), spaeter);
  await karte.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await bild(s, "karte");

  // 3. Geöffnet, vor dem Start
  await karte.click();
  await s.locator(".reihe").first().waitFor();
  await s.waitForTimeout(600);
  let r = await reihen();
  const soll = Object.entries(VORHER).map(([n, v]) => `${n} ${v}`).join();
  pruefe("Rangliste vor dem Start: jede Aktie mit ihrer Bewegung seit gestern, die stärkste oben", r.map((x) => `${x.name} ${x.v}`).join() === soll && r.every((x, i) => x.platz === i) && /Vor dem Start/.test(await text(".rennen >> xpath=..")), JSON.stringify(r));
  pruefe("Die Balken passen zu den Zahlen: nach rechts Plus, nach links Minus", r.every((x) => Math.abs(x.balken - x.v / 2.4) < 0.03), JSON.stringify(r.map((x) => [x.v, x.balken])));
  pruefe("Unter Nvidia steht, worum es in der Nachricht dazu geht", r[0].klein === "Exportregeln und Verbote" && r.slice(1).every((x) => !x.klein), JSON.stringify(r.map((x) => x.klein)));
  const eins = await sekunden();
  await s.waitForTimeout(2100);
  const zwei = await sekunden(), oben = await text("article.boersenstart > section");
  pruefe("Der Countdown läuft im Sekundentakt", eins - zwei >= 2 && eins - zwei <= 3 && /bis zum Start um \d\d:\d\d/.test(oben) && /In 10 Minuten geht es los\.\s+Meta fällt schon: -2,4 %\./.test(oben), `${eins} ${zwei} ${oben}`);
  const grad = () => s.locator(".uhrwerk").first().evaluate((e) => parseFloat(e.style.getPropertyValue("--grad")));
  const ring = await grad(), restlich = await sekunden();
  pruefe("Der Ring füllt sich in den letzten 15 Minuten", Math.abs(ring - 360 * (1 - restlich / 900)) < 1, `${ring} bei ${restlich} s`);
  let seitentext = await text("article.boersenstart");
  pruefe("Darunter: ab wann Kaufsignale kommen, der Nasdaq und was heute noch ansteht", /Kaufsignale kommen erst ab \d\d:\d\d\./.test(seitentext) && /Nasdaq -1,5 %/.test(seitentext) && /Heute noch\s+16:00\s+Verbrauchervertrauen/.test(seitentext), seitentext);
  await bild(s, "vorher");
  await kurs(s, "TSLA", KURSE.TSLA * 1.05);
  await bis(async () => (await folge()).startsWith("Tesla,Nvidia"), 5);
  await s.waitForTimeout(600); // die Balken gleiten
  r = await reihen();
  pruefe("Ein neuer Kurs zieht die Aktie nach oben", r[0].name === "Tesla" && r[0].v === 5 && r[0].platz === 0 && Math.abs(r[1].balken - 2.1 / 5) < 0.03, JSON.stringify(r.slice(0, 3)));
  await kurs(s, "TSLA", KURSE.TSLA);
  // Mit allen Aktien der Liste: zuerst nur die stärksten und die schwächsten
  u.befehl("boersenstart 500 alle");
  const mehr = s.locator(".rennen-mehr");
  await mehr.waitFor();
  await s.waitForTimeout(500);
  r = await reihen();
  const knapp = [r.map((x) => x.name).join(), await mehr.innerText(), await s.locator(".rennen").evaluate((e) => Math.round(e.offsetHeight / e.querySelector(".reihe").offsetHeight))];
  await mehr.click();
  await s.waitForTimeout(500);
  const alle = (await reihen()).map((x) => x.v), wieder = await mehr.innerText();
  await bild(s, "vorher_alle");
  await mehr.click();
  await s.waitForTimeout(300);
  pruefe("Bei 16 Aktien stehen zuerst die vier stärksten und die vier schwächsten da, ein Tipp zeigt alle", knapp.join() === "Micron,Nvidia,AMD,Broadcom,Amazon,Walt Disney,Palantir,Meta,8 weitere dazwischen,9" && alle.length === 16 && alle.every((v, i) => !i || v <= alle[i - 1]) && wieder === "Weniger zeigen"
    && (await reihen()).length === 8, `${knapp} ${alle} ${wieder}`);

  // 4. Der Start: Der erste richtige Kurs jeder Aktie ist die Null
  u.befehl("boersenstart 4");
  await bis(async () => (await sekunden()) <= 3);
  await kurs(s, "NVDA", 150, 0, REGULAER); // vor dem Start zählt er nicht als Eröffnungskurs
  const los = await bis(async () => /seit dem Start/.test(await text(".uhrwerk")) && s.locator(".uhrwerk").first().evaluate((e) => e.classList.contains("los")), 7);
  seitentext = await text("article.boersenstart > section");
  pruefe("Um Punkt springt die Uhr um, der Ring leuchtet auf, und noch hat keine Aktie einen Kurs", los && /0:0\d\s+seit dem Start\s+Die Börse ist offen\.\s+Die ersten Kurse kommen gerade\./.test(seitentext) && (await reihen()).every((x) => x.v === null && !x.balken), seitentext);
  await kurs(s, "NVDA", 139.99); // ohne „richtiger Handel“: noch ein Kurs von vor dem Start
  for (const [x, k] of Object.entries(KURSE)) await kurs(s, x, k, 1, REGULAER);
  await bis(async () => (await reihen()).every((x) => x.v === 0));
  const null_ = await reihen();
  for (const [x, f] of Object.entries({ NVDA: 1.0125, META: 1.006, AVGO: 0.991, TSLA: 1.0044, ORCL: 1.0021, AAPL: 1.0012, MSFT: 0.9995, DIS: 0.9981 })) await kurs(s, x, KURSE[x] * f, 2, REGULAER);
  await bis(async () => (await folge()).startsWith("Nvidia,Meta,Tesla"), 5);
  r = await reihen();
  seitentext = await text("article.boersenstart > section");
  pruefe("Danach zählt jede Aktie ab ihrem ersten Kurs, die Reihenfolge ordnet sich neu", null_.every((x) => x.v === 0) && r.map((x) => `${x.name} ${x.v}`).join() === "Nvidia 1.3,Meta 0.6,Tesla 0.4,Oracle 0.2,Apple 0.1,Microsoft -0.1,Walt Disney -0.2,Broadcom -0.9"
    && /Nvidia zieht los: \+1,3 %\.\s+Broadcom fällt: -0,9 %\./.test(seitentext), JSON.stringify(r) + seitentext);
  const klein = Object.fromEntries(r.map((x) => [x.name, x.klein]));
  pruefe("Man sieht, womit jede Aktie eröffnet hat, und wer seitdem dreht", klein.Nvidia === "Start +2,1 %" && klein.Meta === "Start -2,4 %, dreht" && klein.Broadcom === "Start +1,3 %, dreht" && klein.Tesla === "Start ±0,0 %" && (await s.locator(".reihe.dreht").count()) === 2, JSON.stringify(klein));
  await bild(s, "nachher");
  // Liegt ein Finger auf dem Bildschirm, bleibt die Reihenfolge stehen, die Zahlen gehen weiter
  const vorm = await folge();
  await s.waitForTimeout(3100);
  await s.evaluate(() => dispatchEvent(new Event("pointerdown")));
  await kurs(s, "DIS", KURSE.DIS * 1.03, 3, REGULAER);
  await s.waitForTimeout(1150);
  const waehrend = await reihen();
  const danach = await bis(async () => (await folge()).startsWith("Walt Disney"), 5);
  pruefe("Unter dem Finger wechselt keine Reihe den Platz, danach schon", waehrend.map((x) => x.name).join() === vorm && waehrend.find((x) => x.name === "Walt Disney").v === 3 && danach, `${vorm} ${JSON.stringify(waehrend.map((x) => [x.name, x.v]))}`);
  // Auf eine Aktie tippen
  await s.locator(".reihe", { hasText: "Nvidia" }).click();
  await s.locator("h1", { hasText: "Nvidia" }).waitFor();
  await s.goBack();
  await s.locator(".reihe").first().waitFor();
  pruefe("Ein Tipp auf eine Reihe öffnet die Aktie, „Zurück“ führt wieder hierher", (await folge()).startsWith("Walt Disney,Nvidia") && (await sekunden()) > 0);

  // 5. Zwei Minuten später kennt das System die Eröffnungskurse: Sie gelten auch, wenn die App beim Start zu war
  u.befehl("boersenstart -130");
  await bis(async () => (await sekunden()) >= 130);
  await bis(async () => (await reihen()).some((x) => x.v));
  r = await reihen();
  pruefe("Mit den Eröffnungskursen vom System sieht man es auch nachträglich", r.every((x) => x.v !== null) && r[0].v !== 0, JSON.stringify(r));
  // 6. Nach 30 Minuten: ab welchem Kurs ein Kaufsignal käme
  u.befehl("boersenstart -1900");
  await bis(async () => /Kaufsignale sind jetzt möglich/.test(await text("article.boersenstart")));
  await s.waitForTimeout(1200);
  r = await reihen();
  pruefe("Nach 30 Minuten steht da, ab welchem Kurs ein Kaufsignal käme, passend zur Richtung", r.find((x) => x.name === "Tesla").klein === "Long ab 390,73" && r.find((x) => x.name === "Microsoft").klein === "Short ab 493,82" && (await grad()) === 360, JSON.stringify(r.map((x) => [x.name, x.klein])));

  // 7. Die Mitteilung 15 Minuten vorher führt direkt hierher, mit ihrem Text darunter
  u.befehl("boersenstart 890");
  await bis(async () => (await sekunden()) > 800);
  u.befehl("vorab");
  await reiter("Signale");
  const meldung = s.locator(".meldung", { hasText: "startet die US-Börse" });
  await meldung.waitFor();
  await meldung.click();
  await s.locator(".uhrwerk > b").first().waitFor();
  await s.waitForTimeout(300);
  seitentext = await text("article.boersenstart");
  pruefe("Die Mitteilung von 15:15 öffnet den Countdown, ihr Text steht darunter", (await sekunden()) > 800 && /Die Lage um \d\d:\d\d Uhr/.test(seitentext) && /Nasdaq-Future -0,3 %/.test(seitentext), seitentext);
  await bild(s, "aus_der_mitteilung");
  await s.evaluate(async () => { // am nächsten Tag
    const m = (await Speicher.alle()).find((x) => x.d?.bz);
    await Speicher.merken({ ...m, i: "gestern", h: m.h.replace("startet", "startete"), t: m.t - 90000, d: { bz: m.d.bz.map((t) => t - 90000) } });
    new BroadcastChannel("signale").postMessage({ typ: "neu" });
    await new Promise((r) => setTimeout(r, 400)); // erst laden lassen: Wer auf der Startseite weiter unten steht, bekommt sonst nur „1 neue Meldung“ zu sehen
  });
  await reiter("Signale");
  const alt = s.locator(".meldung", { hasText: "startete die US-Börse" });
  await alt.waitFor();
  await alt.click();
  await s.locator(".ganz h1").waitFor();
  pruefe("Am nächsten Tag ist sie wieder eine gewöhnliche Meldung", (await s.locator(".uhrwerk").count()) === 0 && /Nasdaq-Future -0,3 %/.test(await text(".ganz")));
  // 8. Am Wochenende
  u.befehl("boersenstart 250000");
  await reiter("Aktien");
  await bis(async () => /^Börsenstart am /.test(await text(".startkarte")));
  await karte.click();
  await s.locator(".uhrwerk.lang").waitFor();
  const wochentag = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", weekday: "long" }).format(Date.now() + 250000e3);
  seitentext = await text(".uhrwerk");
  const passt = await s.locator(".uhrwerk > b").evaluate((b) => { const e = document.createRange(); e.selectNodeContents(b); return e.getBoundingClientRect().width / b.parentElement.getBoundingClientRect().width; });
  pruefe("Am Wochenende steht da, an welchem Tag und in wie vielen Tagen es losgeht", seitentext.replace(/\s+/g, " ").startsWith(`2 Tage 21 Std bis zum Start am ${wochentag} um `) && passt < 0.8, `${seitentext} ${passt}`);
  await bild(s, "wochenende");
  await probe.schluss();
})().catch(async (e) => { console.error(e); await abbruch(); process.exit(1); });
