// Der Kalender in der App: Die Termine kommen vom System über ein Relay, dann wird darin geblättert, getippt und gefiltert wie mit
// dem Finger. Was auf der Seite stehen muss, rechnet dieser Test aus den Terminen selbst aus, er läuft also an jedem Tag im Jahr.
// Ohne Internet (tests/app_umgebung.py), die Termine sind ausgedacht.
//
//   node tests/app_kalender.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau, falschGezeichnet } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const berlin = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Berlin", dateStyle: "short", timeStyle: "short" });
const plus = (tag, tage) => new Date(Date.parse(tag) + tage * 864e5).toISOString().slice(0, 10), wochenende = (tag) => new Date(tag).getUTCDay() % 6 === 0;
const kurz = (tag) => `${tag.slice(8)}.${tag.slice(5, 7)}.`;

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 6) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 60))) { const x = await tun(); if (x) return x; } return null; };
  const handy = async () => {
    const s = await seite("dark", { standalone: true, push: false });
    await s.goto(u.adresse);
    await s.getByLabel("Dein Code").fill(u.code);
    await s.getByRole("button", { name: "Weiter" }).click();
    await s.getByRole("button", { name: /Später|Los geht/ }).click();
    await s.locator(".trade").first().waitFor();
    await s.waitForTimeout(900); // gleich nach dem Einrichten kommt noch ein frischer Stand, dann zeichnet sich die Seite neu
    return s;
  };
  const s = await handy(), [heute, uhr] = berlin.format(Date.now()).split(" "), daten = await bis(() => s.evaluate(() => Speicher.wert("kalender")));
  const alle = daten?.k || [], kommt = alle.filter((t) => t.d > heute || (t.u || "24") >= uhr), am = (tag, liste = alle) => liste.filter((t) => t.d === tag), ab = (tag, liste = alle) => liste.filter((t) => t.d >= tag);
  const nvda = alle.find((t) => t.s === "NVDA"), tsla = alle.find((t) => t.s === "TSLA"), fed = alle.find((t) => t.n === "Fed-Zinsentscheid");
  pruefe("Die Termine kommen vom System aufs Handy", alle.length > 20 && nvda && tsla?.v && fed?.u === "20:00", JSON.stringify(daten).slice(0, 300));
  // Auf der Seite: Überschriften und Zeilen der Liste, der Monat als Blatt
  const liste = () => s.evaluate(() => [...document.querySelectorAll("#inhalt h3.tag")].map((h) => [h.textContent, h.nextElementSibling.matches(".termine") ? [...h.nextElementSibling.querySelectorAll(".zeile b")].map((b) => b.textContent.replaceAll("\u00a0", " ")) : h.nextElementSibling.textContent]));
  const blatt = () => s.evaluate(() => ({ monat: document.querySelector(".monat h2").textContent, tage: Object.fromEntries([...document.querySelectorAll(".tage button")].map((b) => [b.dataset.tun,
    { zahl: b.querySelector("b").textContent, arten: [...b.querySelectorAll("i")].map((i) => i.className.slice(-1)).join(""), zu: b.disabled, an: b.getAttribute("aria-pressed") === "true", heute: b.classList.contains("heute") }])) }));
  const punkte = (tag, termine) => ["b", "w", "z"].filter((a) => am(tag, termine).some((t) => t.a === a)).join("");
  /** Stimmt das Monatsblatt mit den Terminen überein? Leer = ja */
  const falschImBlatt = async (monat, termine = alle) => {
    const b = await blatt(), falsch = [];
    if (b.monat !== new Intl.DateTimeFormat("de-DE", { timeZone: "UTC", month: "long", year: "numeric" }).format(new Date(monat + "-01"))) falsch.push(b.monat);
    const erster = Object.keys(b.tage)[0], letzter = Object.keys(b.tage).at(-1), montag = plus(heute, -((new Date(heute).getUTCDay() + 6) % 7));
    if (erster !== (montag > monat + "-01" ? montag : monat + "-01") || plus(letzter, 1).slice(0, 7) === monat) falsch.push(`von ${erster} bis ${letzter}`);
    for (const [tag, x] of Object.entries(b.tage)) if (x.zahl !== String(Number(tag.slice(8))) || x.arten !== (tag < heute ? "" : punkte(tag, termine)) || x.zu !== (tag < heute || tag > daten.bis) || x.heute !== (tag === heute)) falsch.push(`${tag}: ${JSON.stringify(x)}`);
    return falsch.join(" ");
  };
  const tag = (t) => s.locator(`.tage button[data-tun="${t}"]`), knopf = (tun) => s.locator(`#inhalt [data-tun="${tun}"]`), monat = (m) => bis(async () => (await falschImBlatt(m)) === "", 3);
  const steht = async (ersterTag, termine = alle) => { const l = await liste(), n = l.flatMap(([, x]) => (Array.isArray(x) ? x : [])); return n.length >= Math.min(12, ab(ersterTag, termine).length) && n.every((x, i) => x === ab(ersterTag, termine)[i].n); };

  // 1. Startseite: was als Nächstes kommt, von dort in den Kalender
  const naechstes = s.locator("a.naechstes"), woche = ab(heute, kommt).filter((t) => t.d <= plus(heute, 7)), dort = await naechstes.innerText();
  pruefe("Startseite: Das Nächste steht da, höchstens drei Termine", (await naechstes.locator("b").count()) === Math.max(1, Math.min(3, woche.length)) && dort.includes(kommt[0].n)
    && (woche.length <= 3 || dort.includes(`und ${woche.length - 3} weitere`)), dort);
  await naechstes.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await bild(s, "kalender_start");
  await naechstes.click();
  await s.locator("#leiste a[href='#kalender'][aria-current=page]").waitFor();
  let falsch = await falschImBlatt(heute.slice(0, 7));
  pruefe("Das Monatsblatt zeigt jeden Tag mit den richtigen Punkten, vorbei ist vorbei", !falsch, falsch);
  pruefe("Darunter stehen die Termine der Reihe nach, „Heute“ und „Morgen“ in Worten", await steht(heute) && (await liste()).every(([wort]) => (/^(Heute|Morgen)$/.test(wort) || /^[A-Z][a-z]+tag|^Mittwoch/.test(wort))), JSON.stringify(await liste()).slice(0, 400));
  await bild(s, "kalender");

  // 2. Aufklappen: Was heißt das? Alles zur selben Zeit steht in einer Zeile
  await knopf("um1").click(); // so stehen Fed und die Zahlen auch dann in den ersten Zeilen, wenn heute viel los ist
  await s.locator("#leiste a", { hasText: "Kalender" }).click(); // und ein Tipp auf den Reiter führt zurück zu heute
  pruefe("Noch einmal auf „Kalender“ getippt: wieder ab heute", await monat(heute.slice(0, 7)) && await steht(heute));
  const viertel = s.locator("details", { hasText: "Kerninflation (PCE)" }).first(); // am selben Tag wie der Zinsentscheid
  await viertel.locator("summary").click();
  await bis(() => viertel.evaluate((d) => d.open));
  pruefe("Angetippt steht da, was der Termin bedeutet und was gleichzeitig kommt", /14:30/.test(await viertel.locator("summary").innerText()) && /Prognose 0,2\s%, zuletzt 0,3\s%/.test(await viertel.innerText()) && /drückt das meist die Kurse\. Zur selben Zeit: Erstanträge Arbeitslosenhilfe\./.test(await viertel.locator("p").innerText()), await viertel.innerText());
  await viertel.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await bild(s, "kalender_offen");
  // Kommen neue Kurse, bleibt die Seite, wie sie ist: nichts klappt zu, nichts wird neu gebaut
  await viertel.evaluate((d) => { d.merkmal = 1; });
  u.befehl("stand");
  await s.waitForTimeout(900);
  pruefe("Ein frischer Stand lässt die Seite in Ruhe", await viertel.evaluate((d) => d.open && d.merkmal === 1));

  // 3. Ein Tag, der nächste, ein leerer
  await s.evaluate(() => scrollTo(0, 0));
  const zumTag = async (t) => { while ((await blatt()).monat !== new Intl.DateTimeFormat("de-DE", { timeZone: "UTC", month: "long", year: "numeric" }).format(new Date(t))) await knopf("um1").click(); };
  await zumTag(fed.d);
  await tag(fed.d).click();
  let l = await liste();
  pruefe("Tag angetippt: Die Liste beginnt dort", (await blatt()).tage[fed.d].an && (await steht(fed.d)) && (l[0][0].includes(kurz(fed.d)) || fed.d <= plus(heute, 1)) && l[0][1].join() === am(fed.d).map((t) => t.n).join(), JSON.stringify(l[0]));
  await bild(s, "kalender_tag");
  await tag(fed.d).click();
  pruefe("Noch einmal angetippt: wieder die ganze Liste", !(await blatt()).tage[heute]?.an && Object.values((await blatt()).tage).every((x) => !x.an) && await steht(heute));
  const leer = [], tage = Array.from({ length: 60 }, (_, i) => plus(heute, i + 1)).filter((t) => !am(t).length);
  for (const [t, satz] of [[tage.find(wochenende), "Wochenende, die Börsen haben zu."], [tage.find((x) => !wochenende(x)), "An dem Tag ist nichts Besonderes."]]) {
    await zumTag(t);
    await tag(t).click();
    l = await liste();
    leer.push(l[0][1] === satz && l[1][1].join() === am(ab(t)[0].d).map((x) => x.n).join() ? "ok" : JSON.stringify(l.slice(0, 2)));
    await knopf("heute").click();
  }
  pruefe("Ein Tag ohne Termin sagt das, darunter geht es mit dem nächsten weiter", leer.join() === "ok,ok", leer.join(" | "));

  // 4. Auswahl nach Art
  const nurZahlen = alle.filter((t) => t.a === "z");
  await knopf("artz").click();
  falsch = await falschImBlatt(heute.slice(0, 7), nurZahlen);
  pruefe("Nur Quartalszahlen: Liste und Punkte passen dazu", !falsch && await steht(heute, nurZahlen) && (await s.locator("#inhalt .termine .zeile").count()) === nurZahlen.length && (await knopf("artz").getAttribute("aria-pressed")) === "true", falsch);
  await bild(s, "kalender_zahlen");
  const voraus = await s.locator(".termine .zeile", { hasText: "Tesla" }).innerText();
  pruefe("Nicht bestätigte Tage heißen „voraussichtlich“", /Quartalszahlen, voraussichtlich/.test(voraus) && /Quartalszahlen nach Börsenschluss/.test(await s.locator(".termine .zeile", { hasText: "Nvidia" }).innerText()), voraus);

  // 5. Wie weit sprang der Kurs nach den letzten Zahlen? Aufklappen und einen Balken antippen
  const klappe = (name) => s.locator(".termine details.klappe", { hasText: name }), tz = klappe("Tesla"), balken = tz.locator(".sprung-chart button"), zugeklappt = await tz.innerText();
  await tz.locator("summary").click();
  await balken.first().waitFor();
  const offen = await tz.innerText();
  pruefe("In der Zeile steht, wie weit der Kurs im Schnitt sprang, aufgeklappt jedes Quartal", /±6,7\s%\s+im Schnitt/.test(zugeklappt) && !/Am weitesten/.test(zugeklappt) && (await balken.count()) === 3
    && /Nach den letzten 3 Quartalszahlen ging es im Schnitt um 6,7\s% hoch oder runter\./.test(offen) && /Am weitesten ging es im April 2026: \+9,7\s%\./.test(offen) && /\+10\s+Apr\s+2026\s+−8\s+Jul\s+\+2\s+Okt/.test(offen)
    && /Mit 30x Hebel wäre ein Schein bei Long 2 von 3 Mal und bei Short 1 von 3 Mal wertlos gewesen\./.test(offen), `${zugeklappt} | ${offen}`);
  falsch = await falschGezeichnet(tz.locator(".sprung-chart"), daten.q.TSLA, [-1000 / 30, 1000 / 30]);
  pruefe("Balken, Striche und Knock-out-Linien sind genau so lang, wie die Zahlen es sagen", !falsch, falsch);
  const genau = () => tz.locator(".genau").innerText(), erklaerung = await genau();
  await balken.nth(1).click();
  const angetippt = await genau(), markiert = () => balken.evaluateAll((alle) => alle.map((e) => e.getAttribute("aria-pressed")).join());
  await knopf("art").click(); // die ganze Liste zeichnet sich zweimal neu
  await knopf("artz").click();
  const bleibt = (await genau()) + (await markiert());
  await tz.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await bild(s, "kalender_spruenge");
  await balken.nth(1).click();
  pruefe("Balken angetippt: die genauen Zahlen, auch wenn sich die Seite neu zeichnet. Noch einmal: wieder die Erklärung", /^Juli 2026: Eröffnung −5,2\s%, tiefster Kurs −9,6\s%, höchster −4,0\s%, Schluss −8,2\s%\.$/.test(angetippt)
    && bleibt === `${angetippt}false,true,false` && (await markiert()) === "false,false,false" && (await genau()) === erklaerung && /Schlusskurs am ersten Tag danach/.test(erklaerung), [erklaerung, angetippt, bleibt, await genau()].join(" | "));

  // Zur Aktie und zurück
  await tz.locator("a", { hasText: "Zu Tesla" }).click();
  await s.locator(".aktie h1", { hasText: "Tesla" }).waitFor();
  const satz = (seite) => seite.locator("#inhalt .tipp", { hasText: "Quartalszahlen" });
  await satz(s).waitFor();
  const tesla = await satz(s).innerText(), gelb = (seite) => satz(seite).evaluate((e) => e.classList.contains("warnung"));
  pruefe("Seite der Aktie: Dort steht, wann die Zahlen kommen", tesla.includes(`Quartalszahlen am `) && tesla.includes(kurz(tsla.d)) && /noch nicht bestätigt/.test(tesla) && !/wertlos/.test(tesla) && !(await gelb(s)), tesla);
  await s.getByRole("button", { name: "Zurück" }).click();
  await s.locator(".monat").waitFor();
  pruefe("„Zurück“ führt an dieselbe Stelle im Kalender, Auswahl und Aufgeklapptes bleiben", (await knopf("artz").getAttribute("aria-pressed")) === "true" && await steht(heute, nurZahlen) && await balken.first().isVisible());
  await s.locator(".termine a.zeile", { hasText: "Apple" }).click();
  await s.locator(".aktie h1", { hasText: "Apple" }).waitFor();
  const apple = alle.find((t) => t.s === "AAPL");
  await satz(s).click();
  await s.locator(".monat").waitFor();
  pruefe("Sind keine Sprünge bekannt, führt die Zeile direkt zur Aktie und der Satz dort direkt zum Tag", (await blatt()).tage[apple.d]?.an && (await liste())[0][1].includes("Apple"), JSON.stringify((await liste())[0]));
  await knopf("art").click();
  await s.evaluate(() => { location.hash = "#aktie=NVDA"; });
  await s.locator(".aktie h1", { hasText: "Nvidia" }).waitFor();
  const nvidia = await satz(s).innerText();
  pruefe("Am Handelstag vor den Zahlen warnt die Seite", (await gelb(s)) && /nach Börsenschluss/.test(nvidia) && /Ein Schein mit hohem Hebel kann dann auf einen Schlag wertlos sein/.test(nvidia) && !/noch nicht bestätigt/.test(nvidia), nvidia);
  await satz(s).click();
  const nv = s.locator("#inhalt details.klappe", { hasText: "Quartalszahlen" });
  await nv.locator(".sprung-chart button").nth(7).waitFor();
  falsch = await falschGezeichnet(nv.locator(".sprung-chart"), daten.q.NVDA, [-1000 / 30, 1000 / 30]);
  pruefe("Auch dort lassen sich die Sprünge aufklappen", !falsch && /im Schnitt um 4,3\s%/.test(nvidia) && /Am weitesten ging es im August 2026: \+9,0\s%\./.test(await nv.innerText()), falsch || await nv.innerText());
  await nv.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await bild(s, "kalender_aktie");
  await nv.locator("a", { hasText: "Im Kalender zeigen" }).click();
  await s.locator(".monat").waitFor();
  pruefe("Der Satz führt genau zu diesem Tag", (await blatt()).tage[nvda.d]?.an && (await liste())[0][1].includes("Nvidia"), JSON.stringify((await liste())[0]));
  await s.evaluate(() => { location.hash = "#aktie=ORCL"; });
  await s.locator(".aktie h1", { hasText: "Oracle" }).waitFor();
  pruefe("Ohne bekannten Termin steht dort nichts", (await satz(s).count()) === 0);

  // 6. Blättern mit Pfeilen und mit dem Finger, bis zum letzten Monat
  await s.locator("#leiste a", { hasText: "Kalender" }).click();
  await s.locator(".monat").waitFor();
  await s.locator("#leiste a", { hasText: "Kalender" }).click();
  const monate = [];
  for (let m = heute.slice(0, 7); m <= daten.bis.slice(0, 7); m = plus(m + "-28", 5).slice(0, 7)) monate.push(m);
  const gewischt = [], wische = (dx) => s.locator(".tage").evaluate(async (e, dx) => {
    const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + 90, finger = (art, x) => e.dispatchEvent(Object.assign(new Event(art, { bubbles: true }), { touches: art === "touchend" ? [] : [{ clientX: x, clientY: y }], changedTouches: [{ clientX: x, clientY: y }] }));
    finger("touchstart", x);
    finger("touchmove", x + dx / 2);
    finger("touchend", x + dx);
  }, dx);
  gewischt.push(await knopf("um-1").isDisabled());
  for (const m of monate.slice(1)) {
    await (m === monate[1] ? wische(-120) : knopf("um1").click());
    gewischt.push(await monat(m) && await steht(`${m}-01`) ? true : `${m}: ${await falschImBlatt(m)} ${JSON.stringify((await liste())[0])}`);
    if (m === monate[1]) await bild(s, "kalender_naechster_monat");
  }
  gewischt.push(await knopf("um1").isDisabled());
  await wische(120);
  gewischt.push(await monat(monate.at(-2)));
  await wische(-20); // zu kurz: Das war nur ein Zittern beim Tippen
  gewischt.push(await monat(monate.at(-2)));
  pruefe("Mit Pfeil und Finger durch alle Monate, jeder stimmt, vorn und hinten ist Schluss", monate.length >= 4 && gewischt.every((x) => x === true), gewischt.join(" | "));
  if (art === "chromium") { // dasselbe mit echten Berührungen
    const cdp = await s.context().newCDPSession(s), feld = await s.locator(".tage").boundingBox(), davor = (await blatt()).monat, wo = (x) => [{ x: feld.x + x, y: feld.y + 90 }];
    await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: wo(120) });
    for (const x of [150, 200, 260]) await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: wo(x) });
    await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    pruefe("Auch ein echter Wisch blättert um", Boolean(await bis(async () => (await blatt()).monat !== davor, 3)) && await monat(monate.at(-3)), (await blatt()).monat);
  }
  await knopf("heute").click();
  for (let i = 0; i < 9 && await knopf("mehr").count(); i++) await knopf("mehr").click();
  pruefe("„Mehr anzeigen“ holt den Rest", (await s.locator("#inhalt .termine .zeile").count()) === alle.length && !(await knopf("mehr").count()), `${await s.locator("#inhalt .termine .zeile").count()} von ${alle.length}`);

  // 7. Neue Termine erscheinen von selbst, ohne beim Lesen zu stören
  await s.evaluate(() => { dispatchEvent(new Event("touchstart")); scrollTo(0, 500); });
  await s.waitForTimeout(200);
  u.befehl("alles vergessen"); // diesmal kommen nur die Termine, die Sprünge sucht das System gerade erst zusammen
  u.befehl("termin DIS");
  const neu = await bis(async () => (await s.locator(".termine .zeile", { hasText: "Disney" }).count()) === 1, 9), hoehe = await s.evaluate(() => scrollY);
  pruefe("Ein neuer Termin steht von selbst da, die Seite springt nicht", neu && Math.abs(hoehe - 500) < 3, `${neu} · ${hoehe} px`);
  const gemerkt = await s.evaluate(() => Speicher.wert("kalender"));
  pruefe("Kommen einmal keine Sprünge mit, gelten die bisherigen weiter", gemerkt.k.some((t) => t.s === "DIS") && JSON.stringify([gemerkt.q, gemerkt.m]) === JSON.stringify([daten.q, daten.m]) && /±4,3\s%/.test(await klappe("Nvidia").locator("summary").innerText()), JSON.stringify([gemerkt.q, gemerkt.m]));

  // 8. Kleine Handys und große Schrift. Vorher dreht sich das Handy, während der große Satz und die Kurslinie auf der Startseite nicht zu sehen sind
  await s.evaluate(() => { location.hash = "#start"; });
  await s.locator("a.naechstes").waitFor();
  await s.evaluate(() => { dispatchEvent(new Event("touchstart")); scrollTo(0, 900); });
  await s.waitForTimeout(300);
  await s.evaluate(() => { const punkt = document.querySelector(".ring"); punkt.hidden = false; punkt.style.left = "371px"; }); // von selbst steht der Kaufpunkt nur da, wenn der Kaufkurs zum Verlauf passt
  await s.setViewportSize({ width: 320, height: 667 });
  const gedreht = await s.evaluate(async () => { // vom ersten Bild an: Ragt etwas auch nur kurz hinaus, zoomt das Handy heraus und wieder hinein
    const seite = document.documentElement, beginn = performance.now();
    let breite = 0;
    while (performance.now() < beginn + (breite ? 400 : 4000)) {
      if (seite.clientWidth === 320) breite = Math.max(breite, seite.scrollWidth); // in WebKit ist die neue Größe manchmal erst nach ein paar Bildern da
      await new Promise((r) => requestAnimationFrame(r));
    }
    return [breite, scrollY, document.querySelector(".ring").style.left];
  });
  pruefe("Handy gedreht: Die Seite wird keinen Moment zu breit", gedreht[0] === 320 && gedreht[1] > 500 && gedreht[2] === "371px", gedreht.join(" "));
  const zuBreit = [];
  await s.evaluate(() => { location.hash = "#kalender"; }); // aufgeklappt, denn acht Balken nebeneinander brauchen Platz
  if (!(await klappe("Nvidia").evaluate((d) => d.open))) await klappe("Nvidia").locator("summary").click();
  await klappe("Nvidia").locator(".sprung-chart button").nth(7).waitFor();
  for (const [breite, schrift] of [[320, 17], [360, 17], [375, 21]]) {
    await s.setViewportSize({ width: breite, height: 667 });
    await s.evaluate((px) => { document.documentElement.style.fontSize = px + "px"; }, schrift);
    for (const ort of ["kalender", "start", "aktie=NVDA"]) {
      await s.evaluate((x) => { location.hash = "#" + x; }, ort);
      await s.locator({ kalender: ".monat", start: "a.naechstes", "aktie=NVDA": "#inhalt summary.tipp" }[ort]).waitFor();
      const eng = await s.evaluate((breite) => [document.documentElement.scrollWidth - breite, // innerWidth wächst in Chromium mit
        ...[...document.querySelectorAll("#inhalt *")].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > breite + 1 && !e.closest(".filter, .licht"); }).map((e) => `${e.getAttribute("class") || e.tagName} ragt heraus`),
        ...[...document.querySelectorAll(".monat, .monat h2, .tage, .tage button, .termine .zeile, .naechstes, .naechstes b, .tipp, .klappe, .innen, .legende, .sprung-chart, .sprung-chart button")].filter((e) => e.scrollWidth > e.clientWidth + 1 && e.clientWidth).map((e) => e.className || e.tagName + " " + e.textContent.slice(0, 20)),
        ...[...document.querySelectorAll("#leiste .reiter a")].filter((a) => { const wort = a.querySelector("span"), r = wort.getBoundingClientRect(); return r.width > a.getBoundingClientRect().width + 1 || r.height > 1.8 * parseFloat(getComputedStyle(wort).fontSize); }).map((a) => "Reiter " + a.textContent)], breite);
      if (eng[0] > 0 || eng.length > 1) zuBreit.push(`${breite}/${schrift} ${ort}: ${eng.join(" ")}`);
      if (ort === "aktie=NVDA") await s.locator("#inhalt .klappe").evaluate((e) => { dispatchEvent(new Event("touchstart")); e.scrollIntoView({ block: "center" }); });
      await bild(s, `kalender_schmal_${breite}_${schrift}_${ort.slice(0, 8)}`);
    }
  }
  pruefe("Passt auf kleine Handys, auch mit großer Schrift", !zuBreit.length, zuBreit.join("\n   "));
  await s.evaluate(() => { document.documentElement.style.fontSize = ""; });
  await s.setViewportSize({ width: 440, height: 956 });

  // 9. Ohne Netz neu geöffnet: Der Kalender liegt auf dem Handy
  await s.waitForTimeout(300);
  await s.context().setOffline(true);
  await s.goto(u.adresse + "#kalender=" + tsla.d).catch(() => {});
  await s.reload().catch(() => {});
  pruefe("Auch ohne Netz da, ein Link führt direkt zum Tag", await s.locator(`.tage button[data-tun="${tsla.d}"][aria-pressed=true]`).waitFor().then(liste).then((l) => l[0][1].includes("Tesla"), () => false));
  await s.context().setOffline(false);
  await s.context().close();

  // 10. Das System schläft: Ein neues Handy bekommt den Kalender trotzdem, er liegt auf dem Relay. Und über Nacht wird aus „Morgen“ „Heute“
  const n = await seite("dark", { standalone: true, push: false });
  await n.clock.install({ time: new Date() });
  await n.goto(u.adresse + "#code=" + u.code);
  await n.getByRole("button", { name: /Später|Los geht/ }).click();
  await n.locator("#leiste a", { hasText: "Kalender" }).click();
  await n.locator(".tage button.heute").waitFor();
  const davor = await n.locator(".tage button.heute").getAttribute("data-tun");
  await n.clock.fastForward(24 * 3600 * 1000);
  pruefe("Bleibt die App über Nacht offen, ist der Kalender am nächsten Tag von selbst weiter", davor === heute && Boolean(await bis(async () => (await n.locator(".tage button.heute").getAttribute("data-tun")) === plus(heute, 1), 9)), await n.locator(".tage button.heute").getAttribute("data-tun"));
  await n.context().close();
  u.befehl("niemand da");
  const w = await seite("dark", { standalone: true, push: false });
  await w.goto(u.adresse + "#code=" + u.code);
  await w.getByRole("button", { name: /Später|Los geht/ }).click();
  await w.locator("#leiste a", { hasText: "Kalender" }).click();
  pruefe("Noch keine Termine da: Die Seite sagt, wann sie kommen", await bis(async () => /Die Termine kommen, sobald das System läuft\.[^]*Mo–Fr von 6:30 bis 22:20/.test(await w.locator("#inhalt").innerText())), await w.locator("#inhalt").innerText());
  await bild(w, "kalender_leer");
  u.befehl("wieder da");
  await probe.schluss();
})().catch(async (e) => {
  console.error("ABBRUCH", e);
  await abbruch();
  process.exit(2);
});
