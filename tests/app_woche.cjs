// Die Sonntags-Vorschau, der Trump-Alarm und die Wache in der App: in der Liste, geöffnet, als Mitteilung und mit dem Schalter dafür.
// Was dastehen muss, rechnet dieser Test aus der Meldung selbst aus, er läuft also an jedem Tag im Jahr.
// Ohne Internet (tests/app_umgebung.py), Termine, Kurse und Schlagzeilen sind ausgedacht.
//
//   node tests/app_woche.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const plus = (tag, tage) => new Date(Date.parse(tag) + tage * 864e5).toISOString().slice(0, 10);
const lang = new Intl.DateTimeFormat("de-DE", { timeZone: "UTC", weekday: "long", day: "2-digit", month: "2-digit" });

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const push = art === "chromium"; // WebKit hat hier keine Mitteilungen
  const bis = async (tun, sekunden = 6) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 50))) { const x = await tun(); if (x) return x; } return null; };
  const handy = async () => {
    const s = await seite("dark", { standalone: true, push });
    await s.addInitScript(() => { window.schonErlaubt = true; }); // nach dem Neuladen meldet sich die App von selbst wieder an
    await s.goto(u.adresse + "#code=" + u.code);
    await s.getByRole("button", { name: push ? "Mitteilungen erlauben" : /Später|Los geht/ }).click();
    await s.locator(".trade").first().waitFor();
    await bis(() => s.evaluate(() => Speicher.wert("kalender")));
    return s;
  };
  const mitteilung = (inhalt) => { const { title, body, data } = JSON.parse(inhalt).notification; return { h: title, x: body, a: data.a, k: data.k }; };
  const s = await handy(), alle = () => s.evaluate(async () => (await Speicher.alle())), finde = (wort) => bis(async () => (await alle()).find((m) => m.h?.includes(wort)));
  const reiter = async (name) => { await s.locator("#leiste a", { hasText: name }).click(); await s.waitForTimeout(350); };
  const insBild = async (was) => { await was.evaluate((e) => { dispatchEvent(new Event("touchstart")); e.scrollIntoView({ block: "center" }); }); await s.waitForTimeout(120); };
  if (push) await bis(async () => (await s.evaluate(() => Speicher.wert("angemeldet"))) && (await u.lage()).includes("abo"), 8);

  // 1. Sonntags-Vorschau: in der Liste kurz, mit der ganzen Woche auf einen Blick
  let schon = u.pushes.length;
  u.befehl("woche");
  const m = await finde("Deine Börsenwoche"), termine = m.d.k, [kurz, ...absaetze] = m.x.split("\n\n"), tage = [0, 1, 2, 3, 4].map((n) => plus(m.d.w, n)), am = (tag) => termine.filter((t) => t.d === tag);
  if (push) {
    const p = mitteilung(await u.naechsterPush(schon));
    pruefe("Die Vorschau kommt auch als Mitteilung", p.a === "bericht" && p.h === m.h && p.x.startsWith(kurz), JSON.stringify(p).slice(0, 300));
  }
  const karte = s.locator(".meldung", { hasText: "Deine Börsenwoche" });
  await karte.waitFor();
  /** Der Streifen mit den fünf Tagen: Tag, Punkte, ruhig */
  const streifen = (wo) => wo.locator(".wochentage > *").evaluateAll((l) => l.map((e) => [e.querySelector("b").textContent, [...e.querySelectorAll("i")].map((i) => i.className.slice(-1)).join(""), e.classList.contains("frei")]));
  const soll = JSON.stringify(tage.map((tag) => [String(Number(tag.slice(8))), ["b", "w", "z"].filter((a) => am(tag).some((t) => t.a === a)).join(""), !am(tag).length]));
  let text = await karte.innerText(), da = JSON.stringify(await streifen(karte));
  pruefe("In der Liste: das Wichtigste und die fünf Tage mit Punkten für die Termine", da === soll && text.includes(kurz.slice(0, 40)) && !/Letzte Woche|Seit Börsenschluss|\d\d:\d\d Fed/.test(text), `${da} statt ${soll} | ${text}`);
  await insBild(karte);
  await bild(s, "woche_liste");
  await karte.click();
  const ganz = s.locator(".ganz.woche");
  await ganz.waitFor();
  const liste = () => ganz.evaluate((g) => [...g.querySelectorAll("h3.tag")].map((h) => [h.textContent, [...h.nextElementSibling.querySelectorAll(".zeile")].map((z) => [z.querySelector("b").textContent.replaceAll("\u00a0", " "), z.querySelector("time")?.textContent || ""])]));
  const heute = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Berlin" }).format(Date.now()), wort = (tag) => (tag === heute ? "Heute" : tag === plus(heute, 1) ? "Morgen" : lang.format(new Date(tag)));
  const sollListe = JSON.stringify(tage.filter((t) => am(t).length).map((tag) => [wort(tag), am(tag).map((t) => [t.n, t.u || ""])]));
  da = JSON.stringify(await liste());
  pruefe("Geöffnet: jeder Tag mit allen Terminen und Uhrzeiten", da === sollListe && termine.length >= 6 && JSON.stringify(await streifen(ganz)) === soll, `${da} statt ${sollListe}`);
  text = (await ganz.innerText()).replaceAll("\u00a0", " ");
  pruefe("Oben steht das Wichtigste, und nichts steht doppelt da", text.includes(kurz) && !/(?:Mo|Di|Mi|Do|Fr) \d\d\.\d\d\.:/.test(text) && !text.includes("Stark:") && absaetze.some((a) => /^(?:Mo|Di|Mi|Do|Fr) \d\d/.test(a)), text);
  pruefe("Darunter die letzte Woche als Kacheln und die Nachrichten vom Wochenende", (await ganz.locator(".kachel").count()) === 10 && /Letzte Woche\s+\d\d\.\d\d\. bis \d\d\.\d\d\./.test(text) && /Seit Börsenschluss:\s+Nvidia, Auftrag oder Partnerschaft: Testmeldung Großauftrag \(Reuters, Sa\)/.test(text), text);
  await bild(s, "woche");
  // Einen Tag antippen: Die Seite rollt zu seinen Terminen. Ein ruhiger Tag lässt sich nicht antippen
  const ziel = tage.filter((t) => am(t).length).at(-1), knopf = ganz.locator(".wochentage button").nth(tage.indexOf(ziel));
  await knopf.click();
  const oben = await bis(async () => { const y = await s.locator(`#tag-${ziel}`).evaluate((e) => e.getBoundingClientRect().top); return y > 40 && y < 500 && y; }, 3);
  pruefe("Ein Tag im Streifen führt zu seinen Terminen", Boolean(oben) && (await ganz.locator(".wochentage button.frei:not(:disabled)").count()) === 0, String(oben));
  await bild(s, "woche_tag");
  const zu = ganz.locator("a.termin, a.zeile, details").first();
  await insBild(zu);
  await ganz.getByRole("link", { name: "Zum Kalender" }).click();
  await s.locator(".monat").waitFor();
  const gewaehlt = await s.locator(".tage button[aria-pressed=true]").getAttribute("data-tun").catch(() => "");
  pruefe("„Zum Kalender“ öffnet dort den Montag dieser Woche", gewaehlt === (m.d.w >= heute ? m.d.w : ""), gewaehlt);
  // Kurzfassung aus der Mitteilung (eine sehr volle Woche passt nicht in einen Push): Dann steht der Plan als Text da
  await s.evaluate(async (x) => { await Speicher.merken({ ...x, i: "kurzfassung1", h: "🗓 Deine Börsenwoche kurz", d: { w: x.d.w }, b: undefined, k: 1 });
    new BroadcastChannel("signale").postMessage({ typ: "neu" }); // so meldet es auch sw.js
    await new Promise((r) => setTimeout(r, 15));
    location.hash = "#start"; // und genau in diesem Moment wechselt jemand den Reiter
  }, m);
  const pille = await bis(async () => (await s.locator("#neues").isVisible()) && s.locator("#neues").innerText());
  await reiter("Signale");
  const gekuerzt = s.locator(".meldung", { hasText: "Deine Börsenwoche kurz" });
  pruefe("Kommt beim Wechsel des Reiters etwas an, steht „1 neue Meldung“ da, und ein Tipp auf den Reiter zeigt sie", pille === "1 neue Meldung" && Boolean(await bis(() => gekuerzt.count(), 2)), String(pille));
  const inListe = await gekuerzt.locator(".wochentage").count();
  await gekuerzt.click();
  await s.locator(".ganz h1", { hasText: "Deine Börsenwoche kurz" }).waitFor();
  text = (await s.locator(".ganz").innerText()).replaceAll("\u00a0", " ");
  pruefe("Kam nur die Kurzfassung an, stehen die Tage als Text da", !inListe && absaetze.find((a) => /^(?:Mo|Di|Mi|Do|Fr) \d\d/.test(a)).split("\n").every((z) => text.includes(z.replace("⚠️ ", "").slice(0, 10))) && /Der ganze Text kommt nach/.test(text), text);

  // 2. Trump-Alarm
  await reiter("Signale");
  await reiter("Signale");
  schon = u.pushes.length;
  u.befehl("trump");
  await finde("Zoll von 100 %");
  if (push) {
    const p = mitteilung(await u.naechsterPush(schon));
    pruefe("Trump-Alarm: Die Mitteilung nennt das Wichtigste auf Deutsch", p.a === "trump" && /^🇺🇸 Zoll von 100 % auf Chips angekündigt/.test(p.h), JSON.stringify(p).slice(0, 300));
  } else pruefe("Trump-Alarm: Ohne Mitteilungen meldet ihn die offene App", (await bis(async () => /Trump: Zoll von 100 % auf Chips angekündigt/.test((await s.locator("#hinweis").innerText()).replaceAll("\u00a0", " ")))) || false);
  const alarm = s.locator(".meldung", { hasText: "Zoll von" });
  await alarm.waitFor();
  text = (await alarm.innerText()).replaceAll("\u00a0", " ");
  pruefe("In der Liste sieht man sofort, von wem es kommt und ob es gut oder schlecht ist", /Trump, eher schlecht, um \d\d:\d\d/.test(text) && (await alarm.locator(".unter .symbol.runter").count()) === 1, text);
  const filter = async (name) => { await s.locator(".filter button", { hasText: name }).first().click(); await s.waitForTimeout(150); return alarm.count(); };
  const wo = [await filter("Signale"), await filter("Alarme"), await filter("News"), await filter("Alle")];
  pruefe("Er steht unter „News“", wo.join() === "0,0,1,1", wo.join());
  await insBild(alarm);
  await bild(s, "trump_liste");
  await alarm.click();
  await s.locator(".ganz h1", { hasText: "Zoll von" }).waitFor();
  text = (await s.locator(".ganz").innerText()).replaceAll("\u00a0", " ");
  const lesen = s.locator(".ganz a", { hasText: "Beitrag lesen" }), deutsch = s.locator(".ganz a", { hasText: "Auf Deutsch" });
  pruefe("Geöffnet: der Wortlaut, woher er kommt und welchen Chart man sieht", /Eher schlecht · Trump-Alarm · /.test(text) && /„Testmeldung: We will be putting/.test(text) && /Donald Trump auf Truth Social/.test(text) && /Nasdaq-ETF/.test(text), text);
  const danach = s.locator(".ganz .karte", { has: s.locator(".faelle") }), gemessen = await danach.locator(".faelle").evaluate((e) => {
    const ort = (x) => x.getBoundingClientRect(), punkte = [...e.querySelectorAll("i")], strich = ort(e.querySelector("u")), mitte = strich.left + strich.width / 2, wort = ort(e.querySelector("small")), satz = ort(e.nextElementSibling);
    return { punkte: punkte.length, rot: punkte.findLastIndex((x) => x.className === "runter") + 1, rund: punkte.every((x) => Math.abs(ort(x).width - ort(x).height) < 1 && ort(x).width > 5),
      davor: punkte.filter((x) => ort(x).right <= mitte).length, dahinter: punkte.filter((x) => ort(x).left >= mitte).length, frei: wort.width > 2 * wort.height && wort.bottom <= satz.top };
  });
  pruefe("Was nach früheren Beiträgen passiert ist, steht als Bild da: 14 von 20 Punkten sind rot, der Strich für „normal“ steht nach dem neunten", JSON.stringify(gemessen) === '{"punkte":20,"rot":14,"rund":true,"davor":9,"dahinter":11,"frei":true}'
    && /^Nach früheren Beiträgen\s+normal\s+Nach seinen letzten 20 Beiträgen über neue Zölle und Handelsstreit ist der Nasdaq 100 bis US-Börsenschluss 14-mal gefallen\. Normal wären 9\.\s+Gezählt aus/.test(await danach.innerText())
    && text.split("Nach seinen letzten").length === 2 && /Gegen deine offenen Signale: Meta Long/.test(text), `${JSON.stringify(gemessen)} ${await danach.innerText()}`);
  pruefe("Ein Knopf führt zum Beitrag, einer zur Übersetzung", (await lesen.getAttribute("href")) === "https://example.com/beitrag" && /tl=de.*Testmeldung%3A%20We%20will%20be%20putting/.test(await deutsch.getAttribute("href")));
  await bild(s, "trump");
  await insBild(danach);
  await bild(s, "trump_frueher");

  // 3. Der Schalter
  if (push) {
    await reiter("Mehr");
    const schalter = s.getByRole("switch", { name: "Trump-Alarm" }), aus = () => s.evaluate(() => Speicher.wert("aus"));
    await insBild(schalter);
    pruefe("„Mehr“ hat einen eigenen Schalter dafür, und er ist an", await schalter.isChecked());
    await bild(s, "trump_schalter");
    await schalter.click();
    await bis(async () => (await aus())?.includes("trump"));
    await s.waitForTimeout(1300); // das System sieht einmal je Sekunde nach
    schon = u.pushes.length;
    u.befehl("trump");
    await bis(async () => (await alle()).filter((x) => x.a === "trump").length === 2);
    await s.waitForTimeout(400);
    pruefe("Ausgeschaltet: keine Mitteilung mehr, in der App steht er trotzdem", u.pushes.length === schon && (await alle()).filter((x) => x.a === "trump").length === 2, u.pushes.slice(schon).join().slice(0, 200));
    await schalter.click();
    await bis(async () => !(await aus()).length);
    await s.waitForTimeout(1300);
    schon = u.pushes.length;
    u.befehl("trump");
    pruefe("Wieder eingeschaltet kommt er wieder", mitteilung(await u.naechsterPush(schon)).a === "trump");
    const wache = s.getByRole("switch", { name: "Große Nachrichten nachts und am Wochenende" }), an = await wache.isChecked();
    await insBild(wache);
    await bild(s, "wache_schalter");
    await wache.click();
    await bis(async () => (await aus()).includes("wache"));
    await s.waitForTimeout(1300);
    schon = u.pushes.length;
    u.befehl("wache nasdaq");
    await finde("Nasdaq-Future");
    await s.waitForTimeout(400);
    pruefe("Auch die Wache hat einen eigenen Schalter: ausgeschaltet klingelt nachts nichts", an && u.pushes.length === schon, u.pushes.slice(schon).join().slice(0, 200));
    // Die Einstellungen aus der Zeit vor dem Trump-Alarm: Wer keine Nachrichten wollte, will auch den nicht
    const nachUpdate = async (vorher) => {
      await s.evaluate(async (v) => { await Speicher.setze("aus", v); await Speicher.setze("kennt", undefined); }, vorher);
      await s.reload();
      await s.locator(".schalter").waitFor();
      return JSON.stringify([await aus(), await schalter.isChecked()]);
    };
    const [ohne, mit] = [await nachUpdate(["news"]), await nachUpdate(["markt"])];
    pruefe("Nach dem Update: Wer Nachrichten aus hatte, bekommt auch keinen Trump-Alarm und nachts nichts. Alle anderen schon", ohne === '[["news","trump","wache"],false]' && mit === '[["markt"],true]', `${ohne} ${mit}`);
    await nachUpdate(["news"]);
    await schalter.click();
    await bis(async () => !(await aus()).includes("trump"));
    await s.reload();
    await s.locator(".schalter").waitFor();
    pruefe("Danach gilt, was man selbst einstellt", (await schalter.isChecked()) && JSON.stringify(await aus()) === '["news","wache"]', JSON.stringify(await aus()));
    await wache.click();
    await bis(async () => (await aus()).join() === "news");
    await s.waitForTimeout(1300);
  }

  // 4. Die Wache: große Nachrichten nachts und am Wochenende
  schon = u.pushes.length;
  u.befehl("wache");
  await finde("Markt: Zölle");
  if (push) {
    const p = mitteilung(await u.naechsterPush(schon));
    pruefe("Nachts: Die Mitteilung nennt die Nachricht und wann man wieder handeln kann", p.a === "wache" && /^🌍 Markt: Zölle/.test(p.h) && /wieder am Montag ab 8 Uhr/.test(p.x), JSON.stringify(p).slice(0, 400));
  }
  u.befehl("wache trump");
  await finde("50 % auf die EU");
  u.befehl("wache nasdaq");
  await finde("Nasdaq-Future");
  await reiter("Signale");
  await reiter("Signale");
  await s.locator(".filter button", { hasText: "News" }).first().click();
  const nachts = (wort) => s.locator(".meldung", { hasText: wort }).first(), lies = async (e) => (await e.innerText()).replaceAll("\u00a0", " ");
  await nachts("Nasdaq-Future").waitFor();
  const zeilen = [await lies(nachts("Markt: Zölle")), await lies(nachts("50 % auf die EU")), await lies(nachts("Nasdaq-Future"))];
  pruefe("Unter „News“: Man sieht, ob es gut oder schlecht ist und ob es von Trump selbst kommt",
    /Eher schlecht, um \d\d:\d\d/.test(zeilen[0]) && !/Trump, /.test(zeilen[0]) && /Trump, eher schlecht, um/.test(zeilen[1]) && /−3,1 %/.test(zeilen[2]), zeilen.join(" | "));
  await insBild(nachts("Nasdaq-Future"));
  await bild(s, "wache_liste");
  const geoeffnet = async (wort) => {
    await nachts(wort).click();
    await s.locator(".ganz h1", { hasText: wort }).waitFor();
    const r = { text: await lies(s.locator(".ganz")), lesen: await s.locator(".ganz a.knopf", { hasText: "lesen" }).allInnerTexts(), deutsch: await s.locator(".ganz a", { hasText: "Auf Deutsch" }).count() };
    await bild(s, "wache_" + wort.slice(0, 6).trim().toLowerCase().replace(/\W/g, ""));
    await s.goBack();
    await nachts(wort).waitFor();
    return r;
  };
  const [presse, er, future] = [await geoeffnet("Markt: Zölle"), await geoeffnet("50 % auf die EU"), await geoeffnet("Nasdaq-Future")];
  pruefe("Geöffnet: von wem, mit Übersetzung und Link, ohne alten Kurs", /Eher schlecht · Große Nachricht · /.test(presse.text) && /Reuters und CNBC/.test(presse.text) && /Kaufen und verkaufen kannst du wieder/.test(presse.text)
    && presse.lesen.join().trim() === "Artikel lesen" && presse.deutsch === 1 && er.lesen.join().trim() === "Beitrag lesen" && !future.lesen.length, JSON.stringify([presse, er, future]));
  await reiter("Mehr");
  pruefe("„Mehr“ sagt, wann das System läuft und was sonst gilt", /Läuft\s+Mo–Fr von 6:30 bis 22:20 Uhr\s+Sonst\s+bei ganz großen Nachrichten und an Abenden mit Quartalszahlen/.test(await lies(s.locator("dl").first())), await lies(s.locator("dl").first()));
  await probe.schluss();
})().catch(async (e) => { console.error(e); await abbruch(); process.exit(1); });
