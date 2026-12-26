// „Frag die App“: Versteht sie die Fragen, passen die Antworten in jeder Lage, geht die Antwort mit den Kursen mit, und bleibt alles auf dem Handy?
// Ohne Internet (tests/app_umgebung.py), Kurse, Nachrichten und Käufe sind ausgedacht. Die Fragen stehen in fragen_liste.cjs, die Lagen in fragen_lagen.cjs.
//
//   node tests/app_fragen.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau, kurs } = require("./app_hilfen.cjs");
const { AKTIEN, LAGEN, TERMINE, alleAntworten } = require("./fragen_lagen.cjs");
const { FRAGEN } = require("./fragen_liste.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const glatt = (t) => t.replaceAll("\u00a0", " ").replaceAll("−", "-").replace(/\s*\n+\s*/g, " | ").trim();
/** [[Lage, Frage, (Frage danach)], so beginnt die Antwort, diese Karten gehören dazu, dorthin führen die Knöpfe] */
const GENAU = [
  [["offenKauf", "Soll ich Meta behalten?"], "Meta Long: eher behalten. | Drei Gründe sprechen fürs Behalten, einer fürs Verkaufen. Am meisten zählt: Knock-out weit genug weg. | Verkaufst du jetzt, bekommst du ungefähr 90 € (+40 €).", "gruende", "halten=META"],
  [["offenKauf", "Was soll ich jetzt machen?"], "Meta Long: eher behalten.", "gruende", "halten=META"],
  [["offen", "Soll ich Tesla verkaufen?"], "Zu Tesla hast du keinen Kauf eingetragen.", "zeile,warum", "schein=TSLA"],
  [["offenKauf", "Wann bin ich ausgeknockt?"], "Wenn Meta auf 629,60 $ fällt. | Dein Knock-out ist noch 1,8 % entfernt.", "trade", "halten=META"],
  [["offenKauf", "Ist mein Schein in Gefahr?"], "Bis zum Knock-out sind es noch 1,8 %. | Erreicht ist er, wenn Meta auf 629,60 $ fällt.", "trade", "halten=META"],
  [["offenKauf", "Wie weit ist es noch bis zum Ziel?"], "Bis zum Ziel sind es noch 1,1 %. | Es liegt bei 648,00 $. Meta steht gerade bei 641,10 $.", "trade", "halten=META"],
  [["offenKauf", "Wie viel bin ich im Plus?"], "Mit Meta liegst du ungefähr 40 € im Plus.", "trade,waage", ""],
  [["offenKauf", "Was wäre, wenn Meta 1 % fällt?"], "Fällt Meta um 1 %, werden aus 50 € ungefähr 40 €. | Gerechnet mit deinem Kauf: Long mit 100x. Meta wäre dann bei 634,69 $.", "", "aktie=META"],
  [["offenKauf", "Was wäre, wenn Meta 2 % fällt?"], "Fällt Meta um 2 %, ist dein Schein wertlos.", "", "aktie=META"],
  [["offenKauf", "Wie hoch ist mein Hebel?"], "Dein Schein auf Meta hatte beim Kauf 100x.", "hebel", ""],
  [["offen", "Soll ich Apple kaufen?"], "Bei Apple gibt es gerade kein Kaufsignal. | Long erst über 344,96 $, noch 0,6 %. Short erst unter 339,81 $, noch 0,9 %. Für Long fehlt noch: Ausbruch über 345,00 $.", "zeile,warum", "aktie=AAPL"],
  [["frueh", "Soll ich Nvidia kaufen?"], "Für ein Signal bei Nvidia ist es noch zu früh. | Die ersten kommen ab 16:00 Uhr.", "zeile,warum", "aktie=NVDA"],
  [["fertig", "Gibt es ein Kaufsignal?"], "Heute kommt kein Kaufsignal mehr. | Das nächste kann frühestens morgen um 16:00 Uhr kommen. | Ehrlich: Solche Signale haben beim Nachrechnen im Schnitt 3,16 € pro 50-€-Kauf verloren.", "", ""],
  [["samstag", "Gibt es ein Kaufsignal?"], "Gerade gibt es kein Kaufsignal. | Die US-Börse ist zu. Das nächste kann frühestens am Montag um 16:00 Uhr kommen.", "", ""],
  [["offen", "Wird Nvidia heute noch steigen?"], "Nvidia steigt um 2,1 %. | Bei Nvidia gibt es gerade kein Kaufsignal. Long erst über 142,55 $, noch 0,6 %. Short erst unter 140,42 $, noch 0,9 %. | Ob Nvidia steigt oder fällt, kann niemand sicher sagen.", "zeile,warum", "aktie=NVDA"],
  [["vor", "Wie wird der Börsenstart?"], "Das kann niemand sicher sagen. | Der Nasdaq steht vor dem Start bei +0,9 %. Beim Start kann sich das noch drehen.", "stimmung,zeile,zeile,zeile,zeile", "boersenstart"],
  [["samstag", "Wann öffnet die Börse?"], "Die US-Börse öffnet am Montag um 15:30 Uhr.", "termine", ""],
  [["samstag", "Hat die Börse am Donnerstag offen?"], "Am Donnerstag ist es anders:", "termine", ""],
  [["samstag", "Hat die Börse am Montag offen?"], "Am Montag hat die US-Börse von 15:30 bis 22 Uhr offen.", "", ""],
  [["samstag", "Wann macht die Börse am 15. März auf?"], "Am Montag, 15.03. hat die US-Börse von 14:30 bis 21 Uhr offen.", "", ""], // in den USA ist dann schon Sommerzeit
  [["offen", "Wann kommt die nächste Inflationszahl?"], "Inflationsdaten (CPI): am Mittwoch, 13.01. um 14:30 Uhr. | Mehr als erwartet: eher schlecht für Long. Weniger als erwartet: eher gut für Long.", "", `uszahlen=${Date.parse("2027-01-13T14:30:00+01:00") / 1000}`],
  [["offen", "Wann kommen Zahlen von Nvidia?", "und Netflix?"], "Netflix: am Donnerstag, 21.01., nach Börsenschluss.", "", "kalender=2027-01-21,aktie=NFLX"],
  [["offen", "Was kommt am 8. Januar?"], "Am Freitag, 08.01.: Arbeitsmarktbericht.", "termine", "kalender=2027-01-08"],
  [["offen", "Was kommt am 5. Mai?"], "So weit reicht der Kalender noch nicht.", "", "kalender"],
  [["samstag", "Was passiert um 16 Uhr?"], "Am Montag um 16 Uhr: Verbrauchervertrauen.", "termine", "kalender"],
  [["vor", "Was passiert um 15:30 Uhr?"], "Um 15:30 Uhr öffnet die US-Börse. | Dann springen die Kurse am wildesten.", "", "boersenstart"],
  [["offen", "Was kommt heute noch?"], "Heute steht nichts Großes mehr an. | Die US-Börse hat gerade offen, noch bis 22:00 Uhr. | Das kommt als Nächstes:", "termine", "kalender"],
  [["offen", "Ist 150x bei Tesla zu riskant?"], "Mit 150x war der Schein an 64 von 100 Tagen wertlos.", "hebel", ""],
  [["offen", "Wie gut sind die Signale?"], "Ehrlich: Auf Dauer verlieren die Kaufsignale Geld. | Nachgerechnet mit echten Kursen aus 716 Handelstagen: 48 % Treffer, im Schnitt -3,16 € pro 50-€-Kauf.", "", "trades"],
  [["offen", "Wie laufen die Chip-Aktien?"], "Die Chip-Aktien steigen gerade. | In der Mitte liegen sie bei +2,5 %, der Nasdaq bei +0,9 %.", "zeile,zeile,zeile,zeile", ""],
  [["stumm", "Läuft das System?"], "Das System meldet sich gerade nicht. | Es müsste laufen. Der letzte Stand ist von 16:20 Uhr.", "", ""],
  [["neu", "Gibt es ein Kaufsignal?"], "Dazu habe ich noch keine Daten.", "", ""],
  [["offen", "Wie steht Bitcoin?"], "Bitcoin beobachtet das System nicht.", "", ""],
  [["offen", "Bist du eine KI?"], "Nein, ich bin keine KI. | Ich kenne feste Fragen und suche die Antwort in den Daten deiner App. Was du hier eintippst, bleibt auf deinem Handy.", "", ""],
];

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 8) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 50))) { const x = await tun(); if (x) return x; } return null; };
  const s = await seite("dark", { standalone: true, push: false }), protokoll = [], hinaus = [];
  s.on("console", (m) => protokoll.push(m.text()));
  s.on("request", (r) => hinaus.push(`${r.url()} ${r.postData() || ""}`));
  s.on("websocket", (w) => w.on("framesent", (x) => hinaus.push(String(x.payload))));
  await s.goto(u.adresse + "#code=" + u.code);
  await s.getByRole("button", { name: /Später|Los geht/ }).click();
  await s.locator(".trade").first().waitFor();
  await bis(() => s.evaluate(() => Speicher.wert("kalender")));

  // 1. Verstehen und Antworten, ausgerechnet in der Seite selbst
  const x = await s.evaluate(alleAntworten, { AKTIEN, TERMINE, LAGEN, FRAGEN, genau: GENAU.map(([g]) => g) });
  pruefe(`Alle ${FRAGEN.length} Fragen richtig verstanden`, !x.falsch.length, x.falsch.slice(0, 8).join("\n   "));
  pruefe(`${Object.keys(LAGEN).length} Lagen, jede Frage und jeder Vorschlag: ganze Sätze, keine Vorhersage, kein Knopf ins Leere`, x.anzahl > 10000 && !x.probleme.length, `${x.anzahl}\n   ${x.probleme.join("\n   ")}`);
  const anders = GENAU.map(([g, soll, karten, wege], i) => { const [text, teile, ziele] = x.einzeln[i]; return text.startsWith(soll) && teile.map((t) => t[0]).join() === karten && ziele.map((w) => w[1]).join() === wege ? "" : `${g.join(" / ")}: ${text} [${teile.map((t) => t[0])}] → ${ziele.map((w) => w[1])}`; }).filter(Boolean);
  pruefe(`${GENAU.length} Antworten im Wortlaut, mit den richtigen Karten und Knöpfen`, !anders.length, anders.join("\n   "));

  // 2. Von der Startseite aus fragen
  const blatt = s.locator("#blatt"), feld = s.getByLabel("Deine Frage"), antwort = s.locator(".antwort"), satz = antwort.locator("> h2"), text = async (e = antwort) => glatt(await e.innerText());
  const frage = async (was) => { await feld.fill(was); await feld.press("Enter"); };
  await s.locator(".fragezeile").click();
  pruefe("Ein Tipp auf „Frag die App …“: Das Feld ist bereit zum Tippen, darunter stehen Vorschläge", (await blatt.isVisible()) && (await feld.evaluate((f) => f === document.activeElement)) && (await text(satz)) === "Was möchtest du wissen?" && (await s.locator(".vorschlaege button").count()) >= 5, await text());
  pruefe("Stand, News und Bilanz sind im selben Blatt", (await blatt.locator(".blattkopf .takte button").allInnerTexts()).join() === "Stand,News,Bilanz" && (await blatt.getByRole("button", { name: "Schließen" }).isVisible()));
  await bild(s, "fragen_leer");
  await frage("wie hoch steht nvidia grad");
  const da = await bis(async () => (await antwort.getAttribute("data-art")) === "kurs" && (await text()));
  pruefe("Eintippen und Enter: Oben steht die Frage, darunter die Antwort, das Feld ist wieder leer und die Tastatur zu", /^„wie hoch steht nvidia grad“ \| Nvidia/.test(da || "") && (await feld.inputValue()) === "" && (await feld.evaluate((f) => f !== document.activeElement)) && (await blatt.evaluate((b) => b.scrollTop)) === 0, da);

  // 3. Die Antwort geht mit
  const vorher = await text(satz);
  await kurs(s, "NVDA", 150.25, 1000);
  const danach = await bis(async () => { const t = await text(); return t.includes("150,25") && t; });
  pruefe("Ein neuer Kurs ändert die Antwort, die schon dasteht: im Satz und in der Zeile darunter zugleich", (danach || "").split("150,25 $").length === 3 && !danach.includes("141,70"), `${vorher} → ${danach}`);
  await frage("und apple?");
  pruefe("„und apple?“ fragt dasselbe zu Apple", Boolean(await bis(async () => /^Apple/.test(await text(satz)))) && (await antwort.getAttribute("data-art")) === "kurs", await text());
  const vorschlag = s.locator(".vorschlaege button").first(), wort = await vorschlag.innerText();
  await vorschlag.click();
  pruefe("Ein Tipp auf einen Vorschlag stellt genau diese Frage", Boolean(await bis(async () => (await text(antwort.locator("> .leise").first())) === `„${glatt(wort)}“`)), `${wort}: ${await text()}`);
  await frage("sdfg jklö");
  pruefe("Unverständliches gibt sie zu und schlägt etwas vor", /„sdfg jklö“ \| Das habe ich nicht verstanden\. \| Ich bin keine KI .* \| Versuch es mal so:/.test(await text()) && (await s.locator(".vorschlaege button").count()) >= 5, await text());

  // 4. Weiter in die App
  await frage("Gibt es Nachrichten zu Nvidia?");
  await antwort.getByRole("button", { name: "Überblick" }).click();
  pruefe("„Überblick“ zeigt alle News im selben Blatt", Boolean(await bis(async () => (await blatt.locator('.blattkopf [aria-pressed="true"]').allInnerTexts()).join() === "News" && !(await antwort.isVisible()))));
  await frage("Wann ist Nvidia am wildesten?");
  await antwort.locator(".uhrkarte").waitFor();
  await bild(s, "fragen_uhr");
  await frage("Was ist mit Tesla?");
  await antwort.getByRole("link", { name: "Chart und mehr" }).click();
  pruefe("Ein Knopf führt auf die Seite dazu, das Blatt geht zu", Boolean(await bis(async () => !(await blatt.isVisible()) && (await s.evaluate(() => location.hash)) === "#aktie=TSLA")), await s.evaluate(() => location.hash));
  await s.getByRole("button", { name: "Stand jetzt" }).click();
  await feld.click();
  const zuletzt = (await s.locator(".vorschlaege button").allInnerTexts()).slice(0, 2).join(" | ");
  pruefe("Beim nächsten Mal stehen die letzten beiden Fragen ganz vorn", zuletzt === "Was ist mit Tesla? | Wann ist Nvidia am wildesten?", zuletzt);

  // 5. Dieselbe Karte auf der Seite und im Blatt
  await s.getByRole("button", { name: "Schließen" }).click();
  await s.evaluate(() => { location.hash = "#aktie=NVDA"; });
  await s.locator("#inhalt .uhrkarte").waitFor();
  await s.getByRole("button", { name: "Stand jetzt" }).click();
  await frage("Wann ist Nvidia am wildesten?");
  pruefe("Steht die Börsen-Uhr schon auf der Seite, zeigt das Blatt eine eigene, und keine verschwindet", Boolean(await bis(async () => (await s.locator("#inhalt .uhrkarte").count()) === 1 && (await blatt.locator(".uhrkarte").count()) === 1)), `${await s.locator("#inhalt .uhrkarte").count()} ${await blatt.locator(".uhrkarte").count()}`);

  // 6. Mit eigenem Kauf
  await s.getByRole("button", { name: "Schließen" }).click();
  await s.evaluate(() => { location.hash = "#schein=NVDA"; });
  await s.getByLabel("ISIN aus Trade Republic", { exact: true }).fill("DE000TEST017");
  await s.waitForFunction(() => document.querySelector('.schein input[id^="ko-"]')?.value);
  await s.getByRole("button", { name: "Ich bin drin" }).click();
  await s.locator(".mein-kauf .waagkarte").waitFor();
  await s.evaluate(() => { location.hash = "#halten=NVDA"; });
  await s.locator(".waage").first().waitFor();
  const gross = await text(s.locator("#inhalt h1").first());
  await s.getByRole("button", { name: "Stand jetzt" }).click();
  await frage("Soll ich verkaufen?");
  const urteil = await bis(async () => /^Nvidia Long: eher (behalten|raus)\.$|^Nvidia Long steht auf der Kippe\.$/.exec(await text(satz)));
  pruefe("„Soll ich verkaufen?“ sagt dasselbe wie die große Waage", urteil && gross.toLowerCase().includes(urteil[1] ? urteil[1] : "kippe") && (await antwort.locator(".gruende .grund").count()) >= 1, `${gross} | ${await text()}`);
  await bild(s, "fragen_behalten");

  // 7. Was eingetippt wird, bleibt auf dem Handy
  await frage("Soll ich die geheime Nvidia 4711 behalten?");
  await frage("Was ist mit Nvidia 4711 geheim");
  await s.waitForTimeout(900);
  const system = await u.lage(), gespeichert = await s.evaluate(async () => {
    const raus = [location.href, document.title, JSON.stringify(history.state), JSON.stringify({ ...localStorage }), JSON.stringify({ ...sessionStorage })];
    for (const { name } of await indexedDB.databases()) {
      const db = await new Promise((r, n) => { const a = indexedDB.open(name); a.onsuccess = () => r(a.result); a.onerror = () => n(a.error); });
      for (const lager of db.objectStoreNames) raus.push(JSON.stringify(await new Promise((r) => { const a = db.transaction(lager).objectStore(lager).getAll(); a.onsuccess = () => r(a.result); })));
      db.close();
    }
    return raus.join("\n");
  });
  const verraten = Object.entries({ system, gespeichert, protokoll: protokoll.join("\n"), hinaus: hinaus.join("\n") }).filter(([, t]) => /4711|geheim/i.test(t)).map(([n]) => n);
  pruefe("Was du eintippst, kommt weder beim System noch im Protokoll noch im Speicher an", /"gefragt"/.test(system) && gespeichert.length > 500 && hinaus.length > 3 && !verraten.length, `${verraten} ${system.slice(0, 200)}`);

  // 8. Am Wochenende: Das System schläft, die Antworten kommen trotzdem
  await s.getByRole("button", { name: "Schließen" }).click();
  u.befehl("wochenende");
  await s.evaluate(() => { location.hash = "#start"; });
  await s.locator(".fragezeile").click();
  await frage("Gibt es ein Kaufsignal?");
  const zu = await bis(async () => { const t = await text(); return /Gerade gibt es kein Kaufsignal\. \| Die US-Börse ist zu\. Das nächste kann frühestens (?:am Montag(?:, \d\d\.\d\d\.)?|morgen) um 16:00 Uhr kommen\./.test(t) && t; });
  pruefe("Am Wochenende: Sie sagt, wann das nächste Signal frühestens kommt", Boolean(zu), await text());
  await frage("Warum fällt Nvidia?");
  pruefe("Und warum sich eine Aktie am letzten Handelstag bewegt hat", Boolean(await bis(async () => (await antwort.getAttribute("data-art")) === "warum" && /Nvidia/.test(await text()) && (await antwort.locator(".vergleich, .karte").count()) >= 1)), await text());
  await bild(s, "fragen_wochenende");
  await s.evaluate(() => { const echt = Date.now.bind(Date); Date.now = () => echt() + 3 * 3600e3; }); // drei Stunden später
  await kurs(s, "QQQ", 500, 1000, 4, 0.02); // Beim Nasdaq-ETF meldet Yahoo dann nur noch, was seit dem Schluss war
  await s.waitForTimeout(450);
  await frage("Wie läuft der Markt?");
  pruefe("Auch nachts zählt beim Markt der letzte Handelstag", Boolean(await bis(async () => /^Der Nasdaq ist (?:gestern|am \S+) 1,5 % gefallen\.$/.test(await text(satz)))), await text());
  await probe.schluss();
})().catch(async (e) => {
  console.error(e);
  await abbruch();
  process.exit(1);
});
