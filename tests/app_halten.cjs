// „Behalten oder raus?“: die Regeln (mit Werten zum Nachrechnen von Hand), die Waage und die Seite in der App.
// Ohne Internet (tests/app_umgebung.py), Kurse, Scheine und Nachrichten sind ausgedacht.
//
//   node tests/app_halten.cjs [chromium|webkit] [Ordner für Bilder]
const { aufbau, kurs } = require("./app_hilfen.cjs");

const [art = "chromium", bilder = ""] = process.argv.slice(2);
let abbruch = () => {};
const um = (tag, uhr, zone = "+01:00") => Date.parse(`${tag}T${uhr}:00${zone}`) / 1000; // deutsche Winterzeit
const MO = "2026-12-28", sitzung = (tag, zone, zu = "22:00") => [um(tag, "15:30", zone), um(tag, "16:00", zone), um(tag, zu, zone)];
const JAHRESENDE = [{ d: "2026-12-30", a: "b", n: "Trade Republic wohl nur bis 14 Uhr" }, { d: "2026-12-31", a: "b", n: "Trade Republic wohl zu" }, { d: "2027-01-01", a: "b", n: "Börsen geschlossen" }];
/** Ein Kauf bei 100 mit Hebel 50. Der Knock-out liegt so, dass die Schwankung bis zum Schluss genau „stufen“ Mal hineinpasst (an einem ganzen Handelstag). */
const kauf = (stufen, dazu = {}) => ({ s: "NVDA", n: "Nvidia", r: "LONG", e: 100, h: 50, ko: 100 * Math.exp(-0.02 * stufen), z: 101, st: 99, k: 100, b: 50, t: um(MO, "15:31"), w: "$", ...dazu });
/** Eine Lage, in der sonst nichts zählt. Übliche Bewegung 3,5 % am Tag: Das sind während des Handels 2 % Schwankung (3,5 / 1,75). */
const lage = (dazu = {}, p = {}) => ({ p: kauf(1, p), kurs: 100, v: 0, vorher: 100, seit: "in der letzten Stunde", ueblich: 0.035, markt: [["S&P 500", 0], ["Nasdaq", 0]], meldungen: [], stufe: "normal", signal: "", bz: sitzung(MO),
  jetzt: um(MO, "15:30"), termine: [], spruenge: [], frisch: true, ...dazu });
const nachricht = (dazu) => ({ i: "n1", t: um(MO, "16:30"), a: "news", s: "NVDA", titel: "Testmeldung", gut: 1, ...dazu });
/** Dieselbe Lage spiegelverkehrt: Short statt Long, und alles, was gut war, ist schlecht. Es muss genau dasselbe herauskommen. */
const gespiegelt = (l) => {
  const dreh = (x) => 10000 / x, um = { LONG: "SHORT", SHORT: "LONG", "": "" }, v = (x) => 1 / (1 + x) - 1, p = l.p;
  return { ...l, p: { ...p, r: um[p.r], ko: dreh(p.ko), z: dreh(p.z), st: dreh(p.st), ...(p.mx ? { mx: dreh(p.mx) } : {}) }, kurs: dreh(l.kurs), v: v(l.v), vorher: l.vorher && dreh(l.vorher), markt: l.markt.map(([n, x]) => [n, v(x)]),
    meldungen: l.meldungen.map((m) => ({ ...m, gut: -m.gut, richtung: um[m.richtung || ""] })), signal: um[l.signal] };
};

(async () => {
  const probe = await aufbau(art, bilder);
  const { u, seite, bild, pruefe } = probe;
  abbruch = probe.abbruch;
  const bis = async (tun, sekunden = 6) => { for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await new Promise((r) => setTimeout(r, 50))) { const x = await tun(); if (x) return x; } return null; };
  const s = await seite("dark", { standalone: true, push: false });
  await s.goto(u.adresse + "#code=" + u.code);
  await s.getByRole("button", { name: /Später|Los geht/ }).click();
  await s.locator(".trade").first().waitFor();
  await bis(() => s.evaluate(() => Speicher.wert("kalender")));
  const glatt = (t) => t.replaceAll("\u00a0", " ").replaceAll("−", "-");
  /** Was die Regeln zu diesen Lagen sagen: [Urteil, Summe, { Art: [Punkte, Titel, Text] }, Gefahr, Satz] */
  const urteile = (lagen) => s.evaluate(async (alle) => {
    const { abwaegen, begruendung } = await import("./halten.js"), glatt = (t) => t.replaceAll("\u00a0", " ").replaceAll("−", "-");
    return alle.map((l) => { const x = abwaegen(l); return [x.urteil, x.summe, Object.fromEntries(x.gruende.map((g) => [g.art, [g.punkte, glatt(g.titel), glatt(g.text), g.link]])), x.gefahr, glatt(begruendung(x)), x.gruende.map((g) => Math.abs(g.punkte))]; });
  }, lagen);
  /** Mehrere Lagen auf einmal: [Name, Lage, was herauskommen muss (bekommt das Ergebnis)]. Jede muss auch spiegelverkehrt dieselben Punkte ergeben. */
  const alleLagen = [];
  const tafel = async (was, zeilen) => {
    const hier = await urteile(zeilen.map((z) => z[1])), dort = await urteile(zeilen.map((z) => gespiegelt(z[1])));
    alleLagen.push(...zeilen);
    const falsch = zeilen.map(([name, , soll], i) => (soll(hier[i][2], hier[i]) ? "" : `${name}: ${JSON.stringify(hier[i])}`)).filter(Boolean);
    const schief = zeilen.map(([name], i) => { const kurz = (x) => JSON.stringify([x[0], x[1], Object.entries(x[2]).map(([a, g]) => [a, g[0]]).sort()]); return kurz(hier[i]) === kurz(dort[i]) ? "" : `${name} als Short: ${kurz(dort[i])} statt ${kurz(hier[i])}`; }).filter(Boolean);
    pruefe(was, !falsch.length && !schief.length, [...falsch, ...schief].join("\n   "));
  };
  const punkte = (x, a) => x[a]?.[0], titel = (x, a) => x[a]?.[1] || "", text = (x, a) => x[a]?.[2] || "";

  // 1. Die Knock-out-Gefahr. Auf den Tafeln der Normalverteilung steht: 1 Schwankung 31,73 %, eine halbe 61,71 %, zwei 4,55 %, 1,2 sind 23,01 %, 1,5 sind 13,36 %
  const formel = await s.evaluate(async () => { const { gefahr } = await import("./halten.js"), e = Math.exp; return [gefahr(1 - e(-0.02), 0.02, false), gefahr(e(0.02) - 1, 0.02, true), gefahr(1 - e(-0.01), 0.02, false), gefahr(1 - e(-0.04), 0.02, false), gefahr(0, 0.02, false), gefahr(-0.01, 0.02, true), gefahr(0.01, 0, false), gefahr(1, 0.02, false)]; });
  pruefe("Knock-out-Gefahr wie in den Tafeln der Normalverteilung, Long und Short gleich", [0.317311, 0.317311, 0.617075, 0.0455, 1, 1, 0, 0].every((x, i) => Math.abs(x - formel[i]) < 2e-6), JSON.stringify(formel));
  await tafel("Je näher der Knock-out und je länger noch gehandelt wird, desto mehr zählt er", [
    ["halbe Schwankung", lage({}, { ko: 100 * Math.exp(-0.01) }), (x) => punkte(x, "ko") === -3 && titel(x, "ko") === "Knock-out sehr nah" && /^Er ist noch 1,0 % entfernt\. Schwankt Nvidia so wie sonst, ist der Schein bis 22:00 ungefähr in 6 von 10 Fällen wertlos\.$/.test(text(x, "ko"))],
    ["eine Schwankung", lage(), (x) => punkte(x, "ko") === -2 && titel(x, "ko") === "Knock-out nah" && /noch 2,0 % .* in 3 von 10 Fällen/.test(text(x, "ko"))],
    ["1,2 Schwankungen", lage({}, { ko: 100 * Math.exp(-0.024) }), (x) => punkte(x, "ko") === -1 && titel(x, "ko") === "Knock-out in Reichweite" && /in 2 von 10 Fällen/.test(text(x, "ko"))],
    ["1,5 Schwankungen", lage({}, { ko: 100 * Math.exp(-0.03) }), (x) => punkte(x, "ko") === 1 && titel(x, "ko") === "Knock-out weit genug weg" && /in 1 von 10 Fällen/.test(text(x, "ko"))],
    ["nur noch ein Viertel des Tages: halbe Schwankung", lage({ jetzt: um(MO, "22:00") - 6.5 * 900 }), (x, [, , , g]) => punkte(x, "ko") === 1 && Math.abs(g - 0.0455) < 1e-6 && /bis 22:00 fast nie wertlos/.test(text(x, "ko"))],
    ["zehn Minuten vor Schluss zählt die Nacht mit", lage({ jetzt: um(MO, "21:50") }), (x, [, , , g]) => punkte(x, "ko") === -2 && g > 0.41 && g < 0.43 && /Hältst du ihn über Nacht und schwankt Nvidia so wie sonst, ist der Schein bis zum Schluss am nächsten Handelstag ungefähr in 4 von 10/.test(text(x, "ko"))],
    ["morgens vor dem Start: Nacht und ganzer Tag", lage({ jetzt: um(MO, "09:00") }), (x, [, , , g]) => punkte(x, "ko") === -2 && Math.abs(g - 0.4171) < 0.001 && /bis 22:00 ungefähr in 4 von 10/.test(text(x, "ko"))],
    ["ohne bekannte Bewegung gelten 2 %", lage({ ueblich: 0 }), (x) => /in 1 von 10 Fällen/.test(text(x, "ko"))],
    ["berührt", lage({ kurs: 98 }), (x, [urteil, summe, gruende, , satz]) => urteil === "wertlos" && summe < 0 && !Object.keys(gruende).length && satz === "Der Kurs hat den Knock-out erreicht. Der Schein ist damit wertlos."],
    ["vorbörslich dahinter: gilt erst, wenn die US-Börse öffnet", lage({ kurs: 98, jetzt: um(MO, "09:00") }), (x, [urteil]) => urteil === "raus" && titel(x, "ko") === "Schon hinter dem Knock-out" && /Tut er das auch, wenn die US-Börse öffnet, ist der Schein wertlos/.test(text(x, "ko"))],
    ["kein frischer Kurs", lage({ frisch: false }), (x, [urteil, , , , satz]) => urteil === "unklar" && /keine Live-Kurse an\. Schau in Trade Republic nach/.test(satz)],
    ["nachts braucht es keinen frischen Kurs", lage({ frisch: false, jetzt: um(MO, "03:00") }), (x, [urteil]) => urteil !== "unklar"]]);
  const FERN = { ko: 90 }; // für alles Weitere: Der Knock-out liegt so weit weg, dass er immer mit +1 zählt
  await tafel("Dein Plan: Ziel und Stop gehen vor, danach der Gewinn-Wächter", [
    ["läuft", lage({}, FERN), (x, [urteil, summe]) => punkte(x, "plan") === 1 && text(x, "plan") === "Bis zum Ziel fehlen 1,0 %, bis zum Stop 1,0 %." && urteil === "behalten" && summe === 2],
    ["Ziel erreicht: immer „raus“, auch wenn sonst alles passt", lage({ kurs: 101.2, v: 0.02, vorher: 100, markt: [["Nasdaq", 0.01]], meldungen: [nachricht()] }, FERN), (x, [urteil, summe]) => punkte(x, "plan") === -3 && titel(x, "plan") === "Dein Ziel ist erreicht" && urteil === "raus" && summe === -2],
    ["Stop erreicht: immer „raus“", lage({ kurs: 98.9, v: 0.02, vorher: 98, markt: [["Nasdaq", 0.01]], meldungen: [nachricht()] }, FERN), (x, [urteil, summe]) => punkte(x, "plan") === -3 && /^Der Kurs ist unter deinem Stop$/.test(titel(x, "plan")) && urteil === "raus" && summe === -2],
    // Hebel 50, Spread 1,5 %: Bei 100,95 waren es +46 %, ein Drittel davon weg heißt ungefähr +31 % (Kurs 100,65)
    ["Gewinn schrumpft", lage({ kurs: 100.6 }, { ...FERN, mx: 100.95 }), (x) => punkte(x, "plan") === -2 && titel(x, "plan") === "Der Gewinn schrumpft" && /^Du warst schon \+4[56] % im Plus, jetzt sind es noch \+2[89] %\.$/.test(text(x, "plan"))],
    ["Gewinn noch fast ganz da", lage({ kurs: 100.7 }, { ...FERN, mx: 100.95 }), (x) => punkte(x, "plan") === 1],
    ["Wächter auf „Früh“: ein Viertel reicht", lage({ kurs: 100.7, stufe: "frueh" }, { ...FERN, mx: 100.95 }), (x) => punkte(x, "plan") === -2],
    ["Wächter aus: Hier zählt es trotzdem", lage({ kurs: 100.6, stufe: "aus" }, { ...FERN, mx: 100.95 }), (x) => punkte(x, "plan") === -2]]);
  await tafel("Trend und Markt: gemessen daran, was für die Aktie viel ist", [ // ein Viertel von 3,5 % sind 0,875 %, in einer Stunde reichen 0,525 %
    ["heute und in der letzten Stunde dafür", lage({ v: 0.009, vorher: 99.46 }, FERN), (x) => punkte(x, "trend") === 2 && titel(x, "trend") === "Der Trend ist auf deiner Seite" && text(x, "trend") === "Nvidia: heute +0,9 %, in der letzten Stunde +0,5 %."],
    ["beides knapp zu wenig", lage({ v: 0.0086, vorher: 99.49 }, FERN), (x) => punkte(x, "trend") === 0 && titel(x, "trend") === "Kein klarer Trend"],
    ["dagegen", lage({ v: -0.02, vorher: 101 }, FERN), (x) => punkte(x, "trend") === -2 && titel(x, "trend") === "Der Trend läuft gegen dich"],
    ["heute dafür, eben dagegen", lage({ v: 0.02, vorher: 101 }, FERN), (x) => punkte(x, "trend") === 0 && titel(x, "trend") === "Der Trend dreht gerade"],
    ["ohne Kurs von vorhin", lage({ v: 0.02, vorher: null }, FERN), (x) => punkte(x, "trend") === 1 && text(x, "trend") === "Nvidia: heute +2,0 %."],
    ["am Wochenende heißt es „zuletzt“", lage({ v: 0.02, vorher: null, jetzt: um("2026-12-27", "12:00") }, FERN), (x) => text(x, "trend") === "Nvidia: zuletzt +2,0 %."],
    ["Nasdaq hilft", lage({ markt: [["S&P 500", -0.01], ["Nasdaq", 0.0041]] }, FERN), (x) => punkte(x, "markt") === 1 && titel(x, "markt") === "Rückenwind vom Markt" && text(x, "markt") === "Nasdaq +0,4 %. Das zieht Nvidia meist mit."],
    ["Nasdaq bremst", lage({ markt: [["S&P 500", 0.01], ["Nasdaq", -0.0041]] }, FERN), (x) => punkte(x, "markt") === -1 && titel(x, "markt") === "Gegenwind vom Markt"],
    ["Nasdaq ruhig", lage({ markt: [["S&P 500", 0.01], ["Nasdaq", 0.0039]] }, FERN), (x) => punkte(x, "markt") === 0 && titel(x, "markt") === "Der Markt bewegt sich kaum"],
    ["JPMorgan geht mit dem S&P 500", lage({ markt: [["S&P 500", 0.01], ["Nasdaq", -0.01]] }, { ...FERN, s: "JPM", n: "JPMorgan" }), (x) => punkte(x, "markt") === 1 && /^S&P 500 \+1,0 %/.test(text(x, "markt"))]]);
  const ab17 = { jetzt: um(MO, "17:00") };
  await tafel("Nachrichten: die neueste zur Aktie und die neueste zum Markt, frische doppelt", [
    ["vor 30 Minuten", lage({ ...ab17, meldungen: [nachricht()] }, FERN), (x) => punkte(x, "news") === 2 && titel(x, "news") === "Eine Nachricht spricht für dich" && text(x, "news") === "16:30: Testmeldung. Das ist eher gut für Nvidia." && x.news[3] === "#m=n1"],
    ["vor zwei Stunden, schlecht", lage({ ...ab17, meldungen: [nachricht({ t: um(MO, "15:00"), gut: -1 })] }, FERN), (x) => punkte(x, "news") === -1 && titel(x, "news") === "Eine Nachricht spricht gegen dich" && /eher schlecht für Nvidia/.test(text(x, "news"))],
    ["die neueste gewinnt, ohne Urteil zählt nicht", lage({ ...ab17, meldungen: [nachricht({ t: um(MO, "16:50"), gut: 0 }), nachricht({ gut: -1, i: "neu" }), nachricht({ t: um(MO, "16:00") })] }, FERN), (x) => punkte(x, "news") === -2 && x.news[3] === "#m=neu"],
    ["zu einer anderen Aktie", lage({ ...ab17, meldungen: [nachricht({ s: "AAPL" })] }, FERN), (x) => punkte(x, "news") === 0 && titel(x, "news") === "Keine wichtige Nachricht"],
    ["Trump zum Markt", lage({ ...ab17, meldungen: [nachricht({ s: "", a: "trump", gut: -1 })] }, FERN), (x) => punkte(x, "marktnews") === -1 && titel(x, "marktnews") === "Ein Trump-Beitrag spricht gegen dich" && /eher schlecht für den Markt/.test(text(x, "marktnews")) && punkte(x, "news") === 0],
    ["nach sieben Stunden zählt sie nicht mehr", lage({ jetzt: um(MO, "21:00"), meldungen: [nachricht({ t: um(MO, "13:59") })] }, FERN), (x) => punkte(x, "news") === 0],
    ["nach gut fünf Stunden schon noch", lage({ jetzt: um(MO, "21:00"), meldungen: [nachricht({ t: um(MO, "15:10") })] }, FERN), (x) => punkte(x, "news") === 1],
    ["Montagfrüh zählt alles vom Wochenende", lage({ jetzt: um(MO, "09:00"), meldungen: [nachricht({ t: um("2026-12-26", "11:00") })] }, FERN), (x) => punkte(x, "news") === 1 && /^Sa 26\.12\., 11:00: Testmeldung/.test(text(x, "news"))],
    ["aber nicht, was der Kurs vom Freitag schon weiß", lage({ jetzt: um(MO, "09:00"), meldungen: [nachricht({ t: um("2026-12-25", "21:00") })] }, FERN), (x) => punkte(x, "news") === 0],
    ["war Freitag zu, zählt alles seit Donnerstagabend", lage({ jetzt: um(MO, "09:00"), termine: [{ d: "2026-12-25", a: "b", n: "Börsen geschlossen" }], meldungen: [nachricht({ t: um("2026-12-25", "21:00") })] }, FERN), (x) => punkte(x, "news") === 1]]);
  const verkauft = (dazu) => [nachricht({ a: "verkauf", gut: 0, richtung: "LONG", titel: "Jetzt Long verkaufen (Stop erreicht)", ...dazu })];
  await tafel("Was das System selbst sagt", [
    ["hält dasselbe", lage({ signal: "LONG" }, FERN), (x) => punkte(x, "signal") === 1],
    ["sagt das Gegenteil", lage({ signal: "SHORT" }, FERN), (x) => punkte(x, "signal") === -2 && titel(x, "signal") === "Das System sagt gerade Short" && x.signal[3] === "#aktie=NVDA"],
    ["ist nach deinem Kauf ausgestiegen", lage({ ...ab17, meldungen: verkauft() }, FERN), (x) => punkte(x, "signal") === -2 && text(x, "signal") === "16:30: Jetzt Long verkaufen (Stop erreicht)." && x.signal[3] === "#m=n1"],
    ["war schon vor deinem Kauf draußen", lage({ ...ab17, meldungen: verkauft({ t: um(MO, "15:20") }) }, FERN), (x) => !x.signal],
    ["hat etwas anderes verkauft", lage({ ...ab17, meldungen: verkauft({ s: "AAPL" }) }, FERN), (x) => !x.signal],
    ["hat die andere Richtung verkauft", lage({ ...ab17, meldungen: verkauft({ richtung: "SHORT" }) }, FERN), (x) => !x.signal]]);
  const zeit = (jetzt, dazu = {}) => lage({ jetzt, termine: JAHRESENDE, ...dazu }, FERN), MI = "2026-12-30", FR = "2027-01-08", SOMMER = "2027-07-01";
  await tafel("Uhrzeit: kurz vor Schluss, über Nacht, am Wochenende und an kurzen Tagen", [
    ["mitten am Tag", zeit(um(MO, "18:00")), (x) => !x.zeit],
    ["50 Minuten vor Schluss", zeit(um(MO, "21:10")), (x) => punkte(x, "zeit") === -1 && titel(x, "zeit") === "Bald ist Börsenschluss" && text(x, "zeit") === "Noch 50 Minuten. Weiter geht es erst morgen, und bis dahin kann der Kurs über den Knock-out springen."],
    ["20 Minuten vor Schluss", zeit(um(MO, "21:40")), (x) => punkte(x, "zeit") === -2 && titel(x, "zeit") === "Die Börse schließt gleich"],
    ["vor dem Wochenende zählt es mehr", zeit(um(FR, "21:40"), { bz: sitzung(FR) }), (x) => punkte(x, "zeit") === -3 && /Weiter geht es erst am Mo 11\.01\./.test(text(x, "zeit"))],
    ["morgens", zeit(um(MO, "09:00")), (x) => punkte(x, "zeit") === -1 && titel(x, "zeit") === "Die US-Börse ist gerade zu" && /^Sie öffnet um 15:30\./.test(text(x, "zeit"))],
    ["vor 8 Uhr", zeit(um(MO, "07:59")), (x) => punkte(x, "zeit") === 0 && text(x, "zeit") === "Trade Republic handelt Scheine wahrscheinlich erst wieder heute ab 8 Uhr. Die US-Börse öffnet um 15:30."],
    ["Sonntag", zeit(um("2026-12-27", "12:00")), (x) => punkte(x, "zeit") === 0 && /erst wieder morgen ab 8 Uhr\. Die US-Börse öffnet am Mo um 15:30\./.test(text(x, "zeit"))],
    ["abends nach 22 Uhr, der Stand kennt schon den nächsten Tag", zeit(um(MO, "22:10"), { bz: sitzung("2026-12-29") }), (x) => punkte(x, "zeit") === 0 && /erst wieder morgen ab 8 Uhr\. Die US-Börse öffnet am Di um 15:30\./.test(text(x, "zeit"))],
    ["ein alter Stand vom Montag, jetzt ist Dienstagmorgen", zeit(um("2026-12-29", "09:00")), (x) => punkte(x, "zeit") === -1 && /^Sie öffnet um 15:30\./.test(text(x, "zeit"))],
    ["ein Stand von Heiligabend, jetzt ist der zweite Feiertag", lage({ jetzt: um("2026-12-26", "12:00"), bz: sitzung("2026-12-24"), termine: [{ d: "2026-12-25", a: "b", n: "Börsen geschlossen" }] }, FERN), (x) => punkte(x, "zeit") === 0 && /erst wieder am Mo 28\.12\. ab 8 Uhr\. Die US-Börse öffnet am Mo um 15:30\./.test(text(x, "zeit"))],
    ["30.12. vormittags: heute noch raus", zeit(um(MI, "11:00"), { bz: sitzung(MI) }), (x, [urteil]) => urteil === "raus" && punkte(x, "zeit") === -3 && titel(x, "zeit") === "Trade Republic hat heute wohl nur bis 14 Uhr offen" && /erst am Mo 04\.01\. wieder verkaufen/.test(text(x, "zeit"))],
    ["30.12. nachmittags: zu spät", zeit(um(MI, "17:00"), { bz: sitzung(MI) }), (x) => punkte(x, "zeit") === 0 && text(x, "zeit") === "Trade Republic handelt Scheine wahrscheinlich erst wieder am Mo 04.01. ab 8 Uhr."],
    ["Sommerzeit", zeit(um(SOMMER, "21:35", "+02:00"), { bz: sitzung(SOMMER, "+02:00") }), (x) => punkte(x, "zeit") === -2 && /^Noch 25 Minuten\./.test(text(x, "zeit")) && /bis zum Schluss am nächsten/.test(text(x, "ko"))],
    ["ohne Zeiten vom System", zeit(um(MO, "18:00"), { bz: null }), (x, [urteil]) => !x.zeit && urteil === "behalten"]]);
  const zahlen = (d, z, dazu = {}) => [{ d, a: "z", s: "NVDA", n: "Nvidia", z, ...dazu }], SPRUNG = [["2026-11-18", "n", 50, -20, 70, 28], ["2026-08-26", "n", -10, -45, 0, -30], ["2026-05-20", "n", -10, -145, 0, -130]];
  const beide = (jetzt, termine, dazu = {}) => lage({ jetzt, termine, ...dazu }, FERN), raus = (x, y) => y[0] === "raus" && punkte(x, "zahlen") === -3 && titel(x, "zahlen") === "Quartalszahlen: Raus bis spätestens 22:00";
  await tafel("Quartalszahlen: Die letzte Gelegenheit davor zählt, nicht der Tag der Zahlen", [
    ["heute nach Schluss, noch vier Stunden", beide(um(MO, "18:00"), zahlen(MO, "nach Börsenschluss")), (x) => punkte(x, "zahlen") === -1 && titel(x, "zahlen") === "Quartalszahlen: Raus bis spätestens 22:00" && text(x, "zahlen") === "Heute nach Börsenschluss. Danach springt der Kurs oft weit."],
    ["heute nach Schluss, noch zwei Stunden: immer „raus“", beide(um(MO, "20:00"), zahlen(MO, "nach Börsenschluss"), { v: 0.02, vorher: 99 }), raus],
    ["morgen vor dem Start, abends", beide(um(MO, "20:00"), zahlen("2026-12-29", "vor Börsenöffnung")), (x, y) => raus(x, y) && /^Di 29\.12\. vor Börsenöffnung\./.test(text(x, "zahlen"))],
    ["Montag vor dem Start, am Freitagabend", beide(um(FR, "20:00"), zahlen("2027-01-11", "vor Börsenöffnung"), { bz: sitzung(FR) }), raus],
    ["morgen, Uhrzeit unbekannt: lieber vorher raus", beide(um(MO, "20:00"), zahlen("2026-12-29", "", { v: 1 })), (x, y) => raus(x, y) && /^Di 29\.12\. \(voraussichtlich\)\./.test(text(x, "zahlen"))],
    ["heute, Uhrzeit unbekannt, die Börse ist offen: also nach Schluss", beide(um(MO, "18:00"), zahlen(MO, "")), (x) => punkte(x, "zahlen") === -1],
    ["heute vor dem Start, morgens um neun", beide(um(MO, "09:00"), zahlen(MO, "vor Börsenöffnung")), (x, [urteil]) => urteil === "raus" && punkte(x, "zahlen") === -3 && titel(x, "zahlen") === "Vor dem Start kommen Quartalszahlen"],
    ["heute vor dem Start, nachmittags: vorbei", beide(um(MO, "18:00"), zahlen(MO, "vor Börsenöffnung")), (x) => !x.zahlen],
    ["morgen nach Schluss: nur ein Hinweis", beide(um(MO, "20:00"), zahlen("2026-12-29", "nach Börsenschluss")), (x) => punkte(x, "zahlen") === 0 && titel(x, "zahlen") === "Bald kommen Quartalszahlen"],
    ["am Jahresende: Montag nach Schluss ist am Mittwoch schon „bald“", beide(um(MI, "17:00"), [...JAHRESENDE, ...zahlen("2027-01-04", "nach Börsenschluss")], { bz: sitzung(MI) }), (x) => punkte(x, "zahlen") === 0],
    ["in drei Tagen: noch nichts", beide(um(MO, "20:00"), zahlen("2026-12-31", "nach Börsenschluss")), (x) => !x.zahlen],
    ["eine andere Aktie", beide(um(MO, "20:00"), [{ ...zahlen(MO, "nach Börsenschluss")[0], s: "AAPL" }]), (x) => !x.zahlen]]);
  // Der Knock-out liegt 10 % weg: Long hätte den Sturz um 14,5 % nicht überlebt, die anderen beiden schon
  const ueber = (await urteile([lage({ jetzt: um(MO, "18:00"), termine: zahlen(MO, "nach Börsenschluss"), spruenge: SPRUNG }, FERN), lage({ jetzt: um(MO, "18:00"), termine: zahlen(MO, "nach Börsenschluss"), spruenge: SPRUNG }, { ko: 80 }), lage({ jetzt: um(MO, "18:00"), termine: zahlen(MO, "nach Börsenschluss"), spruenge: SPRUNG }, { ko: 98.5 })])).map((x) => text(x[2], "zahlen"));
  pruefe("Dabei steht, wie oft dein Schein die letzten Zahlen überlebt hätte", /Nach den letzten 3 Zahlen hätte dein Schein nur 2 Mal überlebt\.$/.test(ueber[0]) && /hätte dein Schein jedes Mal überlebt\.$/.test(ueber[1]) && /wäre dein Schein jedes Mal wertlos gewesen\.$/.test(ueber[2]), JSON.stringify(ueber));
  const wirtschaft = (uhr, n) => ({ d: MO, a: "w", u: uhr, n });
  await tafel("Wirtschaftstermine: Kurz davor zählen sie, die großen früher und mehr", [
    ["Fed in 40 Minuten", beide(um(MO, "19:20"), [wirtschaft("20:00", "Fed-Zinsentscheid")]), (x) => punkte(x, "termin") === -2 && titel(x, "termin") === "Gleich kommt: Fed-Zinsentscheid" && /^Um 20:00, in 40 Minuten\./.test(text(x, "termin"))],
    ["Verbraucherstimmung in 40 Minuten", beide(um(MO, "15:40"), [wirtschaft("16:20", "USA: Verbraucherstimmung")]), (x) => punkte(x, "termin") === 0 && titel(x, "termin") === "Heute noch: Verbraucherstimmung"],
    ["Verbraucherstimmung in 15 Minuten", beide(um(MO, "16:05"), [wirtschaft("16:20", "USA: Verbraucherstimmung")]), (x) => punkte(x, "termin") === -1],
    ["Fed und eine kleine Zahl gleichzeitig: Die Fed steht da", beide(um(MO, "19:50"), [wirtschaft("20:00", "USA: Kleinkram"), wirtschaft("20:00", "Fed-Zinsentscheid")]), (x) => punkte(x, "termin") === -2 && /Fed/.test(titel(x, "termin"))],
    ["schon vorbei", beide(um(MO, "20:01"), [wirtschaft("20:00", "Fed-Zinsentscheid")]), (x) => !x.termin]]);
  const gesamt = await urteile(alleLagen.map((z) => z[1])), unstimmig = gesamt.filter(([urteil, summe, x, , satz, reihe]) => {
    const p = Object.values(x).map((g) => g[0]), summeHier = p.reduce((a, b) => a + b, 0);
    if (["wertlos", "unklar"].includes(urteil)) return p.length > 0;
    return urteil !== (summe >= 2 ? "behalten" : summe <= -2 ? "raus" : "offen") || (summe !== summeHier && !(summe === -2 && summeHier > -2)) || reihe.some((n, i) => i && n > reihe[i - 1]) || !/^[A-ZÄÖÜ].*(?:Behalten|Verkaufen|einer|nichts dagegen).*\.$/.test(satz) || /undefined|NaN/.test(JSON.stringify(x) + satz);
  });
  pruefe(`In allen ${gesamt.length} Lagen passen Urteil, Summe, Reihenfolge und Satz zusammen`, !unstimmig.length, JSON.stringify(unstimmig[0]));

  // 2. Die Waage selbst, mit festen Lagen: Sie bleibt dasselbe Element und geht mit jedem Kurs mit
  const waage = await s.evaluate(async ([dafuer, dagegen, kippe, wertlos, unklar]) => {
    const { Halten } = await import("./halten.js"), glatt = (t) => t.replaceAll("\u00a0", " ").replaceAll("−", "-"), warte = (ms) => new Promise((r) => setTimeout(r, ms));
    let jetzt = dafuer, still = false;
    const h = new Halten((s) => (s === "NVDA" ? jetzt : null), () => still), { oben, listen } = h.seite("NVDA"), kachel = h.kachel("NVDA"), kasten = document.body.appendChild(document.createElement("div"));
    kasten.className = "ganz";
    kasten.append(oben, ...listen, kachel);
    const lies = () => [oben, kachel].map((e) => {
      const w = e.querySelector(".waage"), n = (seite) => w.querySelectorAll(`.schale.${seite} .gewichte i`).length, wort = e.querySelector(".wort");
      return { wort: wort.textContent, farbe: wort.className, winkel: parseFloat(w.querySelector(".arm").style.getPropertyValue("--winkel")), raus: n("raus"), behalten: n("behalten"), urteil: w.dataset.urteil, name: w.getAttribute("aria-label") };
    }).concat({ kachel: glatt(kachel.innerText).split("\n").filter(Boolean), satz: glatt(oben.querySelector(".satz-dazu").textContent), wert: glatt(oben.querySelector(".jetzt-wert").textContent),
      listen: listen.map((l) => (l.hidden ? null : [...l.querySelectorAll(".grund")].map((g) => [g.querySelector("b").textContent, g.querySelectorAll(".staerke .an").length, g.dataset.seite, g.tagName]))) });
    const alles = [lies()];
    for (const l of [dagegen, kippe, wertlos, unklar]) { jetzt = l; h.auffrischen("NVDA"); alles.push(lies()); }
    // Wirklich gekippt? Gemessen, nicht nur eingestellt. Und die Schalen hängen dabei gerade
    jetzt = dagegen;
    h.auffrischen("NVDA");
    await warte(1100);
    const mitte = (seite) => { const e = oben.querySelector(`.schale.${seite}`), r = e.getBoundingClientRect(); return [r.top, r.width, e.offsetWidth]; }, schief = [mitte("raus"), mitte("behalten")];
    // Liegt ein Finger auf dem Bildschirm, tauscht nichts den Platz, die Zahlen stimmen trotzdem
    const vorher = listen.map((l) => l.textContent), zeilen = [...listen[1].querySelectorAll(".grund")];
    still = true;
    jetzt = dafuer;
    h.auffrischen("NVDA");
    const gehalten = [...listen[1].querySelectorAll(".grund")].every((z, i) => z === zeilen[i]) && listen.map((l) => l.hidden).join() === [false, false, listen[2].hidden].join(), neu = listen[1].textContent !== vorher[1];
    still = false;
    h.auffrischen("NVDA");
    const danach = lies(), dieselben = zeilen.filter((z) => z.isConnected).length;
    kasten.remove();
    return { alles, schief, gehalten, neu, danach, dieselben, fremd: (() => { try { h.auffrischen("AAPL"); return "still"; } catch (e) { return String(e); } })() };
  }, [lage({ ...ab17, v: 0.02, vorher: 99.2, markt: [["Nasdaq", 0.01]], meldungen: [nachricht()] }, FERN), lage({ ...ab17, v: -0.02, vorher: 100.8, markt: [["Nasdaq", -0.01]], meldungen: [nachricht({ gut: -1 })], kurs: 99.4 }, { ko: 98.6 }), lage({ ...ab17, meldungen: [nachricht({ gut: -1 })] }, FERN),
    lage({ ...ab17, kurs: 97 }), lage({ ...ab17, frisch: false })]);
  const [gut, schlecht, kippe, wertlos, unklar] = waage.alles, farben = (x) => [x[0].wort, x[0].farbe, x[0].urteil].join();
  // dafür: Knock-out 1, Plan 1, Trend 2, Markt 1, Nachricht 2 = 7 · dagegen: Nachricht −2, Trend −2, Markt −1, Knock-out je nach Abstand, nur der Plan läuft noch
  pruefe("Spricht alles dafür: „Eher behalten“, sieben Gewichte rechts, nichts links, die Waage neigt sich nach rechts", farben(gut) === "Eher behalten,wort hoch,behalten" && gut[0].behalten === 7 && gut[0].raus === 0 && gut[0].winkel === 14 && gut[2].satz === "Fünf Gründe sprechen fürs Behalten, keiner fürs Verkaufen. Am meisten zählt: Der Trend ist auf deiner Seite."
    && gut[2].listen[0].map((x) => x[1]).join() === "2,2,1,1,1" && gut[2].listen[0].every((x) => x[2] === "dafuer") && gut[2].listen[1] === null && gut[2].listen[0].find((x) => /Nachricht/.test(x[0]))[3] === "A", JSON.stringify(gut));
  pruefe("Spricht fast alles dagegen: „Eher raus“, die Waage neigt sich nach links", farben(schlecht) === "Eher raus,wort runter,raus" && schlecht[0].behalten === 1 && schlecht[0].raus === schlecht[2].listen[1].reduce((a, x) => a + x[1], 0) && schlecht[0].raus >= 7 && schlecht[0].winkel === -14 && /^Ein Grund spricht fürs Behalten, vier fürs Verkaufen\./.test(schlecht[2].satz), JSON.stringify(schlecht));
  pruefe("Gleich viel auf beiden Seiten: „Steht auf der Kippe“, die Waage steht gerade", farben(kippe) === "Steht auf der Kippe,wort warm,offen" && kippe[0].winkel === 0 && kippe[0].raus === 2 && kippe[0].behalten === 2 && kippe[2].listen[2].length === 2, JSON.stringify(kippe));
  pruefe("Knock-out erreicht: „Ausgeknockt“, keine Gründe mehr, kein Betrag", farben(wertlos) === "Ausgeknockt,wort runter,wertlos" && wertlos[0].winkel === -14 && wertlos[0].raus + wertlos[0].behalten === 0 && wertlos[2].listen.every((l) => l === null) && !wertlos[2].wert && wertlos[2].kachel[2] === "Der Knock-out ist erreicht.", JSON.stringify(wertlos));
  pruefe("Ohne frischen Kurs gibt es kein Urteil", farben(unklar) === "Kein frischer Kurs,wort ,unklar" && unklar[0].winkel === 0 && !unklar[2].wert && unklar[2].kachel[2] === "Schau in Trade Republic nach.", JSON.stringify(unklar));
  pruefe("Der Knopf beim Kauf sagt dasselbe wie die Seite, nur kürzer", waage.alles.every(([a, b]) => ["wort", "farbe", "winkel", "raus", "behalten", "urteil"].every((k) => a[k] === b[k])) && gut[2].kachel.join("|") === "Behalten oder raus?|Eher behalten|5 fürs Behalten, nichts fürs Verkaufen" && schlecht[2].kachel[2] === "1 fürs Behalten, 4 fürs Verkaufen"
    && gut[0].name === "Waage: 5 Gründe fürs Behalten, 0 fürs Verkaufen", JSON.stringify(waage.alles.map((x) => [x[1], x[2].kachel])));
  // Hebel 50, Spread 1,5 %: bei 100 sind von 50 € noch 49,25 € da, bei 99,4 noch 49,25 − 50 · 50 · 0,6 % = 34,25 €
  pruefe("Dabei steht, was du beim Verkaufen ungefähr bekommst", gut[2].wert === "Verkaufst du jetzt, bekommst du ungefähr 49 € (-1 €)." && schlecht[2].wert === "Verkaufst du jetzt, bekommst du ungefähr 34 € (-16 €).", `${gut[2].wert} ${schlecht[2].wert}`);
  pruefe("Die Waage kippt wirklich, und ihre Schalen hängen gerade", waage.schief[0][0] - waage.schief[1][0] > 30 && waage.schief.every(([, breite, gerade]) => Math.abs(breite - gerade) < 1), JSON.stringify(waage.schief));
  pruefe("Unter dem Finger tauscht keine Zeile den Platz, danach schon, und es bleiben dieselben Zeilen", waage.gehalten && waage.neu && JSON.stringify(waage.danach) === JSON.stringify(gut) && waage.dieselben === 4 && waage.fremd === "still", JSON.stringify([waage.gehalten, waage.neu, waage.dieselben, waage.fremd]));

  // 3. In der App: erst mit einem eigenen Kauf
  const reiter = async (name) => { await s.locator("#leiste a", { hasText: name }).click(); await s.waitForTimeout(350); }, kacheln = () => s.locator("#inhalt .waagkarte").count(), hin = (wo) => s.evaluate((h) => { location.hash = h; }, wo);
  const ohne = [await kacheln()];
  await reiter("Trades");
  ohne.push(await kacheln());
  await hin("#halten=NVDA");
  const leer = s.locator(".halten .leer:visible");
  await leer.waitFor();
  const leerText = glatt(await leer.innerText());
  await leer.getByRole("link", { name: "Zur Aktie" }).click();
  await s.locator(".aktie .preis").waitFor();
  pruefe("Ohne eigenen Kauf gibt es keinen Knopf, auch nicht bei einem Signal des Systems. Wer die Seite trotzdem öffnet, liest, dass nichts eingetragen ist", ohne.join() === "0,0" && /^Zu Nvidia ist gerade kein Kauf eingetragen\./.test(leerText) && (await kacheln()) === 0, `${ohne} ${leerText}`);
  await s.getByLabel("ISIN aus Trade Republic", { exact: true }).fill("DE000TEST017");
  await s.getByText("Nvidia Long von HSBC").waitFor();
  await bis(() => s.locator('.schein input[id^="ko-"]').inputValue());
  await s.getByRole("button", { name: "Ich bin drin" }).click();
  await s.locator(".mein-kauf .waagkarte").waitFor();
  const kaeufe = () => s.evaluate(async () => { const x = await Speicher.wert("stand"); return { kauf: x.dr.find((d) => d.s === "NVDA"), w: x.w.find((w) => w.s === "NVDA"), i: x.i }; });
  let { kauf: p } = await kaeufe();
  const wo = [];
  for (const [name, weg] of [["Aktie", null], ["Start", () => reiter("Signale")], ["Trades", () => reiter("Trades")], ["Börsenstart", async () => { await hin("#boersenstart"); await s.locator(".uhrwerk").first().waitFor(); }]]) {
    await weg?.();
    wo.push([name, await s.locator("#inhalt .trade + .waagkarte").count(), await s.locator("#inhalt .waagkarte").count(), glatt(await s.locator("#inhalt .waagkarte").first().innerText()).split("\n").filter(Boolean).slice(0, 2).join(" ")]);
  }
  pruefe("Der Knopf steht unter deinem Kauf: auf der Aktien-Seite, der Startseite, unter „Trades“ und beim Börsenstart", wo.every(([, a, b, t]) => a === 1 && b === 1 && t === wo[0][3]) && /^Behalten oder raus\? [A-Z]/.test(wo[0][3]), JSON.stringify(wo));
  await reiter("Trades");
  await s.locator(".waagkarte").evaluate((e) => e.scrollIntoView({ block: "center" }));
  await bild(s, "knopf");
  await s.locator(".waagkarte").click();
  await s.locator(".abwaegung h1").waitFor();
  const grund = (wort) => s.locator(".grund", { hasText: wort });
  const steht = () => s.evaluate(() => {
    const g = (t) => t.replaceAll("\u00a0", " ").replaceAll("−", "-"), l = [...document.querySelectorAll(".halten .grund")].map((e) => ({ titel: e.querySelector("b").textContent, text: g(e.querySelector("p").textContent), an: e.querySelectorAll(".staerke .an").length, seite: e.dataset.seite, link: e.getAttribute("href") }));
    const w = (seite) => document.querySelectorAll(`.abwaegung .schale.${seite} .gewichte i`).length;
    return { wort: document.querySelector(".abwaegung h1").textContent, wert: g(document.querySelector(".jetzt-wert").textContent), l, raus: w("raus"), behalten: w("behalten"), ergebnis: g(document.querySelector(".halten .trade .ergebnis")?.textContent || "") };
  });
  let zaehler = 0;
  const neuerKurs = async (sym, preis) => { await kurs(s, sym, preis, (zaehler += 1000)); await s.waitForTimeout(450); }; // die App sammelt Kurse 350 ms lang
  await neuerKurs("NVDA", 141.7);
  await neuerKurs("^IXIC", 23001.5);
  let x = await steht(), { w, i } = await kaeufe();
  const pz = (v) => `${v < 0 ? "-" : "+"}${Math.abs(100 * v).toFixed(1).replace(".", ",")} %`, heute = (preis) => ((1 + w.v) * preis) / w.k - 1, suche = (l, re) => l.find((g) => re.test(g.titel)) || { text: "" };
  pruefe("Auf der Seite stehen dein Abstand zum Knock-out, der Trend, der Markt und die Nachricht, mit den Zahlen aus der App", suche(x.l, /Knock-out/).text.startsWith(`Er ist noch ${(100 * (1 - p.ko / 141.7)).toFixed(1).replace(".", ",")} % entfernt.`)
    && suche(x.l, /Trend/).text === `Nvidia: heute ${pz(heute(141.7))}, in der letzten Stunde ${pz(141.7 / w.m.at(-5) - 1)}.` && suche(x.l, /Markt|wind/).text.startsWith(`Nasdaq ${pz(i[1][1])}.`) && suche(x.l, /Nachricht/).titel === "Eine Nachricht spricht gegen dich" && /^\d\d:\d\d: Exportregeln und Verbote\. Das ist eher schlecht für Nvidia\.$/.test(suche(x.l, /Nachricht/).text.replace(/^.*?(\d\d:\d\d: )/, "$1")), JSON.stringify([w, i, x]));
  const passt = (y) => { const summe = (seite) => y.l.filter((g) => g.seite === seite).reduce((a, g) => a + g.an, 0); return y.behalten === Math.min(9, summe("dafuer")) && y.raus === Math.min(9, summe("dagegen")); };
  const wert = (preis) => 50 * (1 + p.h * (preis / p.e - 1) - 0.015), betrag = (y) => Number(/ungefähr (\d+) €/.exec(y.wert)?.[1]);
  pruefe("Gewichte und Punkte in den Listen sind gleich viele, und der Betrag stimmt", passt(x) && betrag(x) === Math.round(wert(141.7)), JSON.stringify(x));
  await bild(s, "seite");
  await s.evaluate(() => scrollTo(0, 5000));
  await bild(s, "seite_unten");
  await s.evaluate(() => scrollTo(0, 0));

  // Live: Ein neuer Kurs reicht, auch vom Markt
  await s.evaluate(() => { document.querySelector(".abwaegung h1").merkmal = document.querySelector(".waage").merkmal = 1; });
  await neuerKurs("^IXIC", 23500);
  const nasdaq = (await steht()).l;
  await neuerKurs("NVDA", p.z + 0.1);
  const ziel = await steht();
  await bild(s, "ziel");
  await neuerKurs("NVDA", p.ko - 0.1);
  const aus = await steht();
  await bild(s, "ausgeknockt");
  await neuerKurs("NVDA", 142);
  const wieder = await steht(), dieselben = await s.evaluate(() => document.querySelector(".abwaegung h1").merkmal === 1 && document.querySelector(".waage").merkmal === 1);
  pruefe("Dreht der Nasdaq, steht da sofort „Rückenwind vom Markt“", suche(nasdaq, /wind/).titel === "Rückenwind vom Markt" && suche(nasdaq, /wind/).seite === "dafuer", JSON.stringify(nasdaq));
  pruefe("Erreicht der Kurs dein Ziel, heißt es sofort „Eher raus“", ziel.wort === "Eher raus" && suche(ziel.l, /Ziel/).titel === "Dein Ziel ist erreicht" && suche(ziel.l, /Ziel/).an === 3 && suche(ziel.l, /Ziel/).text === `Verkaufst du jetzt, sind es ungefähr +${Math.round(wert(p.z + 0.1) - 50)} €. So war es geplant.` && passt(ziel), JSON.stringify(ziel));
  pruefe("Am Knock-out steht „Ausgeknockt“ da, erholt sich der Kurs, geht es normal weiter. Die Seite wird dafür nicht neu gebaut", aus.wort === "Ausgeknockt" && !aus.l.length && wieder.l.length >= 4 && wieder.wort !== "Ausgeknockt" && betrag(wieder) === Math.round(wert(142)) && dieselben, JSON.stringify([aus, wieder, dieselben]));

  // Eine Nachricht antippen führt zu ihr, und zurück
  await grund("Exportregeln und Verbote").click();
  await s.locator(".ganz h1", { hasText: /Exportregeln/ }).waitFor();
  const beiMeldung = [await kacheln()];
  await bild(s, "meldung");
  await s.getByRole("button", { name: "Zurück" }).or(s.getByRole("link", { name: "Zurück" })).first().click();
  await s.locator(".abwaegung h1").waitFor();
  // Ein Trump-Beitrag gehört zu keiner Aktie. Steht deine aber im Text, zählt er als Nachricht zu ihr
  u.befehl("trump");
  const trump = await bis(async () => { const y = suche((await steht()).l, /Trump/); return y.titel && y; });
  pruefe("Trifft ein Beitrag von Trump deine Aktie, liegt er sofort auf der Waage, und ein Tipp öffnet ihn", trump?.titel === "Ein Trump-Beitrag spricht gegen dich" && trump.an === 2 && /Zoll von 100 % auf Chips angekündigt\. Das ist eher schlecht für Nvidia\.$/.test(trump.text) && /^#m=/.test(trump.link), JSON.stringify(trump));

  // Auch bei der Meldung selbst steht der Knopf, wenn sie einen eigenen Kauf betrifft. Beim Signal zu einer anderen Aktie nicht
  await grund("Trump-Beitrag").click();
  await s.locator(".ganz h1", { hasText: /Zoll von 100/ }).waitFor();
  beiMeldung.push(await kacheln());
  const fremd = await s.evaluate(async () => (await Speicher.alle()).find((m) => m.s && m.s !== "NVDA")?.i);
  await hin(`#m=${fremd}`);
  await bis(async () => !(await s.locator(".ganz h1", { hasText: /Zoll von 100/ }).count()));
  beiMeldung.push(await kacheln());
  await hin("#m=" + trump.link.slice(3));
  await s.locator(".ganz h1", { hasText: /Zoll von 100/ }).waitFor();
  await s.locator(".waagkarte").click();
  await s.locator(".abwaegung h1").waitFor();
  pruefe("Betrifft eine Meldung deinen Kauf, steht der Knopf auch dort und führt zur Waage", beiMeldung.join() === "1,1,0" && Boolean(fremd), `${beiMeldung} ${fremd}`);

  // Schmales Handy, große Schrift: Nichts ragt heraus
  const breite = [];
  for (const [b, schrift] of [[320, "100%"], [440, "140%"], [375, "170%"]]) {
    await s.setViewportSize({ width: b, height: 800 });
    await s.evaluate((g) => { document.documentElement.style.fontSize = g; }, schrift);
    await s.waitForTimeout(150);
    breite.push(await s.evaluate((b) => { // nicht mit innerWidth vergleichen: In Chromium wächst es mit
      const raus = [...document.querySelectorAll(".halten *")].filter((e) => e.offsetParent && !e.closest(".vorlesen") && e.getBoundingClientRect().right > b + 0.5);
      return `${document.documentElement.scrollWidth - b} ${raus.map((e) => e.className.baseVal ?? (e.className || `${e.tagName} in ${e.parentElement.className}`)).slice(0, 4)}`;
    }, b));
    if (b !== 440) await bild(s, `schmal_${b}`);
  }
  await s.evaluate(() => { document.documentElement.style.fontSize = ""; });
  await s.setViewportSize({ width: 440, height: 956 });
  pruefe("Auf einem schmalen Handy und mit großer Schrift ragt nichts heraus", breite.every((t) => t === "0 "), JSON.stringify(breite));

  // Das System schläft, und es kommen keine Kurse: kein Urteil. Kommt wieder einer, geht es weiter
  u.befehl("feierabend");
  await bis(() => s.evaluate(() => Speicher.wert("stand").then((y) => y.aus)));
  await s.reload();
  const stumm = await bis(async () => { const y = await steht().catch(() => null); return y?.wort === "Kein frischer Kurs" && y; });
  await neuerKurs("NVDA", 142);
  const weiter = await steht();
  pruefe("Schläft das System und kommt kein Kurs an, gibt es kein Urteil. Mit dem ersten Live-Kurs geht es weiter", stumm && !stumm.l.length && !stumm.wert && weiter.wort !== "Kein frischer Kurs" && weiter.l.length >= 4 && betrag(weiter) === Math.round(wert(142)), JSON.stringify([stumm, weiter]));
  u.befehl("stand");
  await bis(() => s.evaluate(() => Speicher.wert("stand").then((y) => !y.aus)));

  // Jeder für sich
  const zweites = await seite("dark", { standalone: true, push: false });
  await zweites.goto(u.adresse + "#code=" + u.code);
  await zweites.getByRole("button", { name: /Später|Los geht/ }).click();
  await zweites.locator(".trade").first().waitFor();
  await zweites.evaluate(() => { location.hash = "#halten=NVDA"; });
  await zweites.locator(".halten .leer:visible").waitFor();
  pruefe("Dein Freund sieht nichts von deinem Kauf", /kein Kauf eingetragen/.test(await zweites.locator(".halten").innerText()) && !(await zweites.locator(".abwaegung:visible").count()));
  await zweites.close();

  // Raus: Danach ist die Seite leer und der Knopf weg
  await s.locator(".halten").getByRole("button", { name: "Bin raus" }).click();
  const fertig = await leer.waitFor({ timeout: 8000 }).then(() => true, () => false);
  await reiter("Signale");
  pruefe("„Bin raus“ geht auch von hier, danach ist der Knopf überall weg", fertig && (await kacheln()) === 0);
  await probe.schluss();
})().catch(async (e) => {
  console.log("❌ Abbruch: " + (e?.stack || e));
  await abbruch();
  process.exit(1);
});
