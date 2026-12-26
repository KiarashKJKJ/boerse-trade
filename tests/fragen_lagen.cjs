// „Frag die App“: ausgedachte Lagen (vor dem Start, mitten im Handel, mit eigenem Kauf, am Wochenende …), in denen jede Frage aus fragen_liste.cjs beantwortet
// wird. alleAntworten läuft in der Seite selbst, damit auch Safari die Muster und Sätze ausrechnet. Alle Kurse und Zahlen sind ausgedacht.
exports.AKTIEN = [["NVDA", "Nvidia", 141.7, 0.021, 75], ["AAPL", "Apple", 342.9, -0.004, 100], ["MSFT", "Microsoft", 497.8, 0.003, 150], ["GOOGL", "Alphabet", 312.4, 0.011, 100], ["AMZN", "Amazon", 226.1, -0.012, 100], ["META", "Meta", 641.1, -0.017, 75],
  ["AVGO", "Broadcom", 349.1, 0.034, 50], ["TSLA", "Tesla", 388.4, -0.026, 50], ["ORCL", "Oracle", 171.2, 0.0002, 75], ["NFLX", "Netflix", 94.3, 0.006, 75], ["AMD", "AMD", 214.6, 0.028, 50], ["PLTR", "Palantir", 187.9, -0.008, 50], ["MU", "Micron", 254.3, 0.019, 50],
  ["LLY", "Eli Lilly", 1012.5, 0.001, 100], ["JPM", "JPMorgan", 311.2, -0.003, 150], ["DIS", "Disney", 104.3, -0.009, 100]].map(([s, n, k, v, x]) => ({ s, n, k, v, x }));

exports.TERMINE = [{ d: "2026-12-28", u: "16:00", a: "w", n: "Verbrauchervertrauen", z: "Prognose 98, zuletzt 97", x: "Umfrage" }, { d: "2026-12-30", a: "b", n: "Trade Republic wohl nur bis 14 Uhr", z: "Letzter Handelstag des Jahres.", x: "Danach kommst du wahrscheinlich bis Mo 04.01. aus keinem Schein mehr heraus." },
  { d: "2026-12-31", a: "b", n: "Trade Republic wohl zu", z: "Silvester. Die US-Börse hat bis 22 Uhr offen." }, { d: "2027-01-01", a: "b", n: "Börsen geschlossen", z: "Neujahr." }, { d: "2027-01-08", u: "14:30", a: "w", n: "Arbeitsmarktbericht", x: "So viele neue Jobs" },
  { d: "2027-01-13", u: "14:30", a: "w", n: "Inflationsdaten (CPI)", x: "So stark" }, { d: "2027-01-14", a: "z", n: "JPMorgan", s: "JPM", z: "vor Börsenstart" }, { d: "2027-01-21", a: "z", n: "Netflix", s: "NFLX", z: "nach Börsenschluss" }, { d: "2027-01-27", u: "20:00", a: "w", n: "Fed-Zinsentscheid", x: "Die Fed" },
  { d: "2027-01-27", a: "z", n: "Meta", s: "META", z: "nach Börsenschluss", v: 1 }, { d: "2027-01-28", u: "14:30", a: "w", n: "Kerninflation (PCE)", x: "Preise" }, { d: "2027-02-24", a: "z", n: "Nvidia", s: "NVDA", z: "nach Börsenschluss", v: 1 }];

/** um: deutsche Uhrzeit · stand: von wann der letzte Stand ist · bz: der Handelstag, um den es gerade geht (oder der nächste) */
exports.LAGEN = {
  samstag: { um: "2026-12-26T13:20", stand: "2026-12-24T22:20", phase: "zu", wach: false, tag: "2026-12-28" }, samstagKauf: { um: "2026-12-26T13:20", stand: "2026-12-24T22:20", phase: "zu", wach: false, tag: "2026-12-28", kauf: 1 }, sonntag: { um: "2026-12-27T19:20", stand: "2026-12-24T22:20", phase: "zu", wach: false, tag: "2026-12-28" },
  morgens: { um: "2026-12-28T07:10", phase: "zu" }, vor: { um: "2026-12-28T14:50", phase: "vor" }, frueh: { um: "2026-12-28T15:41", phase: "offen", frueh: 1 }, offen: { um: "2026-12-28T17:05", phase: "offen" }, offenKauf: { um: "2026-12-28T17:05", phase: "offen", kauf: 1, signal: 1 }, ruhig: { um: "2026-12-28T17:05", phase: "offen", ruhig: 1 },
  fertig: { um: "2026-12-28T21:30", phase: "offen", fertig: 1 }, nach: { um: "2026-12-28T22:10", phase: "nach", tag: "2026-12-29" }, stumm: { um: "2026-12-28T17:05", stand: "2026-12-28T16:20", phase: "stumm", wach: false }, neu: { um: "2026-12-26T13:20", phase: "stumm", wach: false, tag: "2026-12-28", leer: 1 }, silvester: { um: "2026-12-30T15:00", phase: "vor", kauf: 1 },
};

/** Läuft in der Seite. genau: [[Lage, Frage] …], deren Antworten ganz zurückkommen */
exports.alleAntworten = async ({ AKTIEN, TERMINE, LAGEN, FRAGEN, genau }) => {
  const [{ verstehen }, { antworten, beispiele }, { abwaegen, sitzung }, { Statistik }, { zahlentermine }] = await Promise.all(["fragen", "antworten", "halten", "statistik", "uszahlen"].map((x) => import(`./${x}.js`)));
  const T = (text) => Date.parse(`${text}:00+01:00`) / 1000, zaehlung = (n, h) => [n, h, 20, 80, 160, -150, 160, [4, 9, 16, 24, 32], [5, 10, 17, 25, 34]], uh = Array.from({ length: 24 }, (_, i) => { const x = { 11: 92, 12: 71 }[i] || (i > 12 ? 40 : 8 + i); return [x, 2 * x]; });
  const gezaehlt = { t: T("2026-12-20T10:20"), bis: "2026-12-18", stufen: [0.5, 0.75, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8, 10], hebel: [30, 50, 75, 100, 150], gruppen: [["Chip-Aktien", ["NVDA", "AVGO", "AMD", "MU"]], ["Tech-Riesen", ["AAPL", "MSFT", "GOOGL", "AMZN", "META"]], ["KI-Aktien", ["ORCL", "PLTR", "NVDA", "AVGO", "MSFT"]]],
    aktien: Object.fromEntries(AKTIEN.map(({ s }) => [s, { st: { u: Array(14).fill(zaehlung(50, 27)), n: zaehlung(50, 26), o: Array(14).fill(zaehlung(50, 24)), a: zaehlung(50, 26) }, seit: "2016-12-27", uh, b: ["QQQ", 1.2], s: 2.4, g: 1 }])) };
  const name = (s) => AKTIEN.find((x) => x.s === s)?.n || s;

  /** Alles, was die App in dieser Lage weiß: dieselben Schlüssel wie frageLage in app.js */
  const lage = (g) => {
    const jetzt = T(g.um), tag = g.tag || g.um.slice(0, 10), bz = ["15:30", "16:00", "22:00"].map((u) => T(`${tag}T${u}`)), ruht = !["vor", "offen"].includes(g.phase), boerse = TERMINE.filter((t) => t.a === "b"), zu = !["vor", "offen", "nach"].includes(g.phase);
    const w = AKTIEN.map((x) => ({ ...x, v: g.ruhig ? x.v / 50 : x.v, m: [], ...(g.frueh ? {} : { l: x.k * 1.006, h: x.k * 0.991 }), ...(g.fertig || x.s === "JPM" ? { nur: "-" } : x.s === "TSLA" ? { nur: "SHORT", r: "SHORT", f: "gesperrt, morgen Quartalszahlen" } : x.s === "AAPL" ? { r: "LONG", f: "fehlt noch: Ausbruch über 345,00 $" } : {}) }));
    const eigene = g.kauf ? [{ s: "META", n: "Meta", r: "LONG", e: 636, st: 630.5, z: 648, ko: 629.6, h: 100, k: 641.1, p: 0.8, t: jetzt - 3600, w: "$", b: 50 }] : [], signale = g.signal ? [{ s: "AVGO", n: "Broadcom", r: "SHORT", e: 351, st: 353.6, z: 345.8, ko: 355.7, h: 75, k: 349.1, p: 0.4, t: jetzt - 9000, w: "$", b: 50 }] : [];
    const stand = g.leer ? null : { t: T(g.stand || g.um), ph: g.phase === "stumm" ? "offen" : g.phase, bz, i: [], w, p: signale, e: [], te: [], g: [41, 0.44, -61, 9], rb: [716, 2493, 0.48, -3.16], sm: [jetzt, 68, [71, 66, 58, 74, 62], [15.8, 6.1, 0, 2.4, 0.9], [11, 16], [60, 62, 64, 63, 68]] };
    const statistik = new Statistik(), kurs = (s) => { const x = w.find((y) => y.s === s); return g.leer || !x ? null : { kurs: x.k, v: x.v }; }, markt = (x) => (g.leer ? undefined : g.ruhig ? 0.0001 : x === "SPY" ? 0.004 : 0.009);
    if (!g.leer) statistik.annehmen(gezaehlt);
    const meldungen = g.leer ? [] : [{ i: "n1", t: jetzt - 1500, a: "news", s: "NVDA", h: "🔴 Nvidia: Exportregeln und Verbote – eher schlecht" }, { i: "n2", t: jetzt - 7200, a: "news", s: "", h: "🟢 Markt: Zölle werden verschoben – eher gut" }, { i: "k1", t: jetzt - 9000, a: "kauf", s: "AVGO", h: "🔴 JETZT SHORT KAUFEN: Broadcom" }, { i: "b1", t: jetzt - 83400, a: "bericht", s: "", h: "🌙 Bilanz (Papierdepot)" }];
    return { jetzt, stand, phase: g.phase, wach: g.wach !== false, unklar: false, zeiten: "Mo–Fr von 6:30 bis 22:20 Uhr", aktien: g.leer ? [] : w, aktie: g.leer ? "" : "NVDA", kurs, name, eigene, signale, imFokus: (s) => s === "META", einsatz: 50, mitteilungen: true, uz: null, termine: g.leer ? [] : TERMINE, spruenge: () => [],
      us: g.leer ? [] : zahlentermine(TERMINE).filter((x) => x.t > jetzt - 5400), seitdem: () => -0.008, zeit: stand && sitzung(bz, jetzt, boerse), danach: stand && sitzung(bz, bz[2] + 60, boerse), zuletzt: g.leer ? 0 : g.phase === "nach" ? T("2026-12-28T15:30") : T("2026-12-24T15:30"), statistik, sucht: () => false, markt, meldungen,
      hebel: (s) => (eigene.some((p) => p.s === s) ? { h: 100, meiner: true } : { h: w.find((x) => x.s === s)?.x || 75, meiner: false }), start: (s) => (g.leer ? null : { sprung: w.find((x) => x.s === s).v * 0.6, art: ruht ? "war" : g.phase, wann: ruht ? "am Donnerstag" : "heute", danach: 0.004 }),
      bewegung: (s) => { const k = kurs(s); return k && { v: k.v, war: ruht, wann: g.phase === "nach" ? "nach Börsenschluss" : "am Donnerstag", markt: 0.009, marktName: "Nasdaq", gruppe: [["AVGO", 0.034], ["AMD", 0.028]], gruppenName: "Chip-Aktien", b: 1.2, g: 1, ueblich: 0.022, wa: null, sucht: false }; },
      waage: (s) => { const p = eigene.find((x) => x.s === s), e = { p, kurs: kurs(s)?.kurs ?? p.k, v: kurs(s)?.v ?? 0, vorher: null, seit: "in der letzten Stunde", ueblich: 0.022, markt: [["S&P 500", 0.004], ["Nasdaq", 0.009]], meldungen: [], stufe: "normal", signal: "", bz, jetzt, termine: TERMINE, spruenge: [], frisch: !zu }; return { x: abwaegen(e), l: e }; },
      istNachricht: (m) => m.a === "news", vonTrump: () => false, gut: (m) => (/eher gut/.test(m.h) ? 1 : /eher schlecht/.test(m.h) ? -1 : 0) };
  };

  // 1. Wird jede Frage richtig verstanden?
  const falsch = [];
  for (const [frage, was, s, dazu] of FRAGEN) {
    const f = verstehen(frage, AKTIEN), anders = Object.entries(dazu).filter(([k, x]) => f[k] !== x).map(([k, x]) => `${k} ${f[k]} statt ${x}`);
    if (f.was !== was || f.s.join() !== s || anders.length) falsch.push(`„${frage}“: ${f.was} [${f.s}] statt ${was} [${s}] ${anders.join(", ")}`);
  }
  // 2. Jede Frage und jeder Vorschlag in jeder Lage: Steht nirgends Unsinn, führt jeder Knopf irgendwohin?
  const ORTE = new Set(["start", "aktien", "trades", "kalender", "mehr", "stimmung", "boersenstart", "uszahlen", "halten", "aktie", "uhr", "starts", "schein", "mitteilungen", "?news"]), probleme = new Map();
  let anzahl = 0;
  const melde = (was, wo) => { if (!probleme.has(was)) probleme.set(was, []); probleme.get(was).push(wo); };
  for (const [wo, g] of Object.entries(LAGEN)) {
    const l = lage(g), aktien = l.aktien.length ? l.aktien : AKTIEN, vorschlaege = new Map(beispiele(l).map((x) => [x, null]));
    const beantworte = (frage, davor = null) => {
      anzahl += 1;
      const f = verstehen(frage, aktien, davor);
      let a;
      try { a = antworten(f, l); } catch (e) { melde(`Absturz: ${e.message}`, `${wo}: ${frage}`); return [f, null]; }
      const saetze = [a.satz, ...a.texte, a.leise].filter(Boolean), text = saetze.join(" ¶ "), merke = (was, dazu = "") => melde(was, `${wo}: ${frage} → ${dazu || text.slice(0, 160)}`);
      if (!a.satz) merke("kein Satz");
      if (/undefined|NaN|null|\[object|Infinity| {2}|\.\.|,,| [.,]|\?\?|:\./.test(text)) merke("Unsinn im Text");
      if (/\bwird (?:heute |morgen |bald )?(?:steigen|fallen|sinken)\b/.test(text)) merke("Vorhersage");
      if (saetze.some((x) => !/[.!?:]$/.test(x.trim()) || /^[a-zäöü]/.test(x))) merke("kein ganzer Satz");
      if (new Set(saetze).size !== saetze.length) merke("doppelter Satz");
      if (a.satz.length > 95) merke("erster Satz zu lang");
      if ([a.satz, ...a.texte].some((x, i, alle) => x.endsWith(":") && !(i === 0 && alle.length > 1) && (i < alle.length - 1 || !a.teile.length)) && f.was !== "unklar") merke("Doppelpunkt, aber nichts danach");
      if (a.wege.some(([wort, ziel]) => !wort || !ORTE.has(ziel.split("=")[0]))) merke("Knopf ins Leere", JSON.stringify(a.wege));
      if (new Set(a.mehr).size !== a.mehr.length || a.mehr.includes(frage)) merke("Vorschlag doppelt", a.mehr.join(" | "));
      return [f, a];
    };
    for (const [frage] of FRAGEN) { const [f, a] = beantworte(frage); a?.mehr.forEach((x) => { if (!vorschlaege.has(x)) vorschlaege.set(x, f); }); }
    for (const [frage, davor] of vorschlaege) { const [f, a] = beantworte(frage, davor); if (["unklar", "fremd"].includes(f.was) || !(a?.texte.length || a?.teile.length)) melde("Vorschlag bringt nichts", `${wo}: ${frage}`); }
  }
  // 3. Einzelne Antworten im Wortlaut
  const einzeln = genau.map(([wo, ...fragen]) => { const l = lage(LAGEN[wo]); let davor = null; return fragen.map((x) => { davor = verstehen(x, l.aktien.length ? l.aktien : AKTIEN, davor); const a = antworten(davor, l); return [[a.satz, ...a.texte, a.leise].filter(Boolean).join(" | ").replaceAll("\u00a0", " ").replaceAll("−", "-"), a.teile, a.wege]; }).at(-1); });
  return { falsch, anzahl, probleme: [...probleme].map(([was, wo]) => `${was} (${wo.length}x), zum Beispiel ${wo.slice(0, 2).join(" · ")}`), einzeln };
};
