// Börsen-Signale: die App. Zeigt Meldungen, Kerzen-Charts, Live-Kurse und offene Trades,
// nimmt Push-Mitteilungen an und stellt dem System Fragen.
import { el, mitEmoji, sicherer, symbol, textbild } from "./ansicht.js";
import { anteil, chartsZeichnen, entpacke, kerzenChart, kerzenTabelle, kurslinie, prozent, zahl } from "./chart.js";
import { Kanal } from "./kanal.js";
import { auspacken, b64, kennungAus, schluesselAusCode, unb64 } from "./krypto.js";
import { LiveKurse } from "./kurse.js";
import { quittiert, Schein } from "./schein.js";

const $ = (id) => document.getElementById(id);
const S = globalThis.Speicher;
const APPLE = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const INSTALLIERT = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const ANDROID = !APPLE && /Android/.test(navigator.userAgent), HANDY = APPLE || ANDROID;
// Chrome prüft auf Android jede Mitteilung auf Spam. Neun Warnungen in einer Woche, auf die niemand reagiert, und es entzieht die Erlaubnis.
const SPAM_TIPP = "Steht bei einer Mitteilung „Möglicherweise Spam“? Das ist der Filter von Chrome. Tippe dort auf „Benachrichtigung anzeigen“ und dann auf „Immer zulassen“. Sonst schaltet Chrome sie irgendwann ganz ab.";
// Der Link ging in einem Messenger auf (dort lässt sich nichts installieren) oder auf dem iPhone in Chrome (das gibt der neuen App den Code nicht mit)
const FREMD = APPLE ? !/Safari/.test(navigator.userAgent) || /(?:Cr|Fx|Edgi)OS/i.test(navigator.userAgent) : /; wv\)/.test(navigator.userAgent);
const NYSE = new Set(["ORCL", "LLY", "JPM", "DIS"]);
const MAERKTE = [["Nasdaq 100", null, "QQQ"], ["S&P 500", null, "SPY"]]; // ETFs auf die Indizes: kommen auch vor der Börse live
const ZEITEN = "Mo–Fr von 6:30 bis 22:20 Uhr";
const TAKTE = [[1, "1 Min"], [5, "5 Min"], [15, "15 Min"], [60, "1 Std"], [1440, "1 Tag"]]; // so lang ist eine Kerze im großen Chart
const TRADINGVIEW = true;
// Der Code kann im Link mitkommen, dann muss ihn niemand eintippen. Auf dem iPhone reist er mit einem Cookie weiter (codeMitgeben).
const LINKCODE = location.hash.match(/^#code=([\w-]{1,64})$/)?.[1] || (INSTALLIERT && document.cookie.match(/(?:^|; )einrichten=([\w-]{1,64})(?:;|$)/)?.[1]) || "";
const ABO_GUELTIG = 45 * 86400; // Sekunden: so lange liegt die Anmeldung bereit (jedes Öffnen erneuert sie)

const FILTER = {
  alle: ["Alle"], signale: ["Signale", "kauf", "verkauf", "bald"], alarme: ["Alarme", "alarm"], news: ["News", "news"],
  markt: ["Markt", "start", "markt", "bericht"],
};
const ARTEN = {
  kauf: "Kaufsignale", verkauf: "Verkaufen", alarm: "Sofort-Alarme", news: "Nachrichten", bald: "Gleich interessant", start: "US-Start und Fokus",
  markt: "Marktupdates", bericht: "Tagesbericht und Bilanz", info: "Hinweise", antwort: "Antwort",
};

// ---------------------------------------------------------------- Zustand
const z = {
  konfig: null, reg: null, abo: null, schluessel: null, kanal: null, kennung: "", angemeldet: "", aus: [],
  meldungen: [], stand: null, kurse: new Map(), live: new Set(), geaendert: new Set(), fragen: new Map(),
  filter: "alle", anzahl: 25, verbunden: false, gescrollt: {}, neue: 0, schritte: 0, installieren: null, frischSeit: 0, linkPruefen: false, ausLink: null, tippt: "",
  takt: 5, minuten: new Map(), geoeffnet: Date.now(), standKam: 0,
  // Mitteilungen einschalten: der laufende Versuch (still = ohne Antippen), woran der letzte hing („stumm“, „weg“, „aus“, „dienst“) und was das Handy geantwortet hat
  fragt: null, still: false, hakt: "", protokoll: [],
  // gehört nur diesem Handy: Aktien im Fokus, der letzte Einsatz, ISIN und Herausgeber zu den eigenen Käufen
  fokus: { dazu: [], weg: {} }, einsatz: 50, scheine: {}, formulare: new Map(), gehoert: new Set(),
};

// ---------------------------------------------------------------- Zeit und Kurse
const berlin = (o) => new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", ...o });
const uhr = berlin({ hour: "2-digit", minute: "2-digit" }), tagName = berlin({ weekday: "long", day: "2-digit", month: "2-digit" });
const tagSchluessel = berlin({ year: "numeric", month: "2-digit", day: "2-digit" });
const tag = (t) => tagSchluessel.format(t * 1000);
const jetzt = () => Date.now() / 1000;

function tagWort(t) {
  return tag(t) === tag(jetzt()) ? "Heute" : tag(t) === tag(jetzt() - 86400) ? "Gestern" : tagName.format(t * 1000);
}
const wann = (t) => (tag(t) === tag(jetzt()) ? "" : tagWort(t) + ", ") + uhr.format(t * 1000);
const standFrisch = () => z.stand && jetzt() - z.stand.t < 20 * 60;
const systemLaeuft = () => z.stand && !z.stand.aus && jetzt() - z.stand.t < 7 * 60; // aus: der letzte Stand vor Feierabend
const pfeil = (v) => (Math.abs(v) < 0.0005 ? "" : v > 0 ? "▲ " : "▼ ");
const richtung = (v) => (Math.abs(v) < 0.0005 ? "null" : v > 0 ? "hoch" : "runter");
const waehrung = (s) => (/\.DE$/.test(s) ? "€" : "$");

/** Aktueller Kurs: live, wenn da, sonst der letzte Stand des Systems. v = Veränderung (0,01 = 1 %). */
function kursVon(s) {
  const aktie = z.stand?.w.find((w) => w.s === s), index = z.stand?.i.find((i) => i[2] === s), live = z.kurse.get(s);
  const alt = aktie ? { kurs: aktie.k, v: aktie.v } : index ? { kurs: index[3], v: index[1] } : null;
  // Der Stand trägt die Zeit des Absendens, seine Kurse können ein paar Sekunden älter sein: im Zweifel zählt der Live-Kurs
  if (!live || (alt && live.zeit / 1000 < z.stand.t - 15)) return alt;
  const v = alt?.kurs && standFrisch() ? ((1 + alt.v) * live.kurs) / alt.kurs - 1 : (live.prozent || 0) / 100;
  return { kurs: live.kurs, v, live: live.zeit };
}

/** Element, das sich bei jedem neuen Kurs selbst auffrischt. */
function live(e, s, tun) {
  tun(e, kursVon(s));
  z.live.add({ e, s, tun });
  return e;
}

function kurseZeigen() {
  z.wecker = null;
  for (const l of z.live) {
    if (!l.e.isConnected) z.live.delete(l);
    else if (z.geaendert.has(l.s)) l.tun(l.e, kursVon(l.s));
  }
  z.geaendert.clear();
  stromZeigen();
}

const strom = new LiveKurse((k) => {
  z.kurse.set(k.symbol, k);
  z.geaendert.add(k.symbol);
  z.wecker ??= setTimeout(kurseZeigen, 350);
});

/** Kommen gerade Live-Kurse an? Die Zeile auf „Mehr“ geht mit, auch wenn dort sonst nichts neu gezeichnet wird. */
const stromWort = () => (strom.live ? "🟢 verbunden" : "gerade keine");
function stromZeigen() {
  const e = $("strom");
  if (e) e.textContent = stromWort();
}

const pille = (s, klasse = "") => live(el("span"), s, (e, k) => {
  e.className = `pille ${k ? richtung(k.v) : "null"} ${klasse}`;
  e.textContent = k ? pfeil(k.v) + prozent(k.v) : "–";
});

const preis = (s, klasse = "preis") => live(el("span", { class: klasse }), s, (e, k) => {
  const alt = Number(e.dataset.kurs);
  e.textContent = k ? `${zahl(k.kurs)} ${waehrung(s)}` : "–";
  if (k && alt && alt !== k.kurs) {
    e.classList.remove("blitz-hoch", "blitz-runter");
    void e.offsetWidth; // Animation neu starten
    e.classList.add(k.kurs > alt ? "blitz-hoch" : "blitz-runter");
  }
  if (k) e.dataset.kurs = k.kurs;
});

/** Wie live, für Elemente, die beim Auffrischen wieder eingesetzt werden: nicht doppelt anmelden. */
function liveEinmal(e, s, tun) {
  for (const l of z.live) if (l.e === e) z.live.delete(l);
  return live(e, s, tun);
}

/** Den Chart mit dem Live-Kurs weiterlaufen lassen. */
const laufend = (chart, s) => liveEinmal(chart, s, (e, k) => { if (k?.live) e.neuerKurs(k.kurs, k.live); });

// ---------------------------------------------------------------- Meldungen
/** Kurs, ab dem „seitdem“ zählt: der Kaufkurs im Signal, sonst die letzte Kerze im Chart. */
function ausgangskurs(m) {
  return (m.c.l || []).find(([art]) => art === "kauf")?.[2] ?? entpacke(m.c).at(-1).zu;
}

function seitdem(m) {
  if (!m.c || !m.s || ["antwort", "verkauf"].includes(m.a) || jetzt() - m.t > 26 * 3600) return null;
  const basis = ausgangskurs(m);
  return live(el("p", { class: "seitdem" }), m.s, (e, k) => {
    if (!k || (!k.live && z.stand.t < m.t)) { e.replaceChildren(); return; }
    const v = k.kurs / basis - 1;
    e.replaceChildren("Jetzt ", el("b", null, `${zahl(k.kurs)} ${m.c.w}`), " · ", el("span", { class: "vor " + richtung(v) }, pfeil(v)),
      `${prozent(v)} seit ${m.a === "kauf" ? "dem Signal" : "der Meldung"}`);
  });
}

/** Alle Aktien als Kacheln, eingefärbt nach Veränderung (das Vorzeichen steht immer dabei). */
function kacheln(b) {
  const stufe = (v) => (Math.abs(v) < 0.001 ? 0 : Math.min(4, 1 + Math.floor(Math.abs(v) / 0.0075)));
  const kachel = ([name, v], art) => el("div", { class: `kachel ${art} ${richtung(v)} s${stufe(v)}` }, el("span", null, name), el("b", null, prozent(v)));
  return el("div", { class: "kacheln" }, (b.o || []).map((x) => kachel(x, "index")), (b.w || []).map((x) => kachel(x, "")));
}

function foto(m) {
  const adresse = sicherer(m.f);
  if (!adresse) return null;
  const bild = el("img", { class: "foto", src: adresse, alt: "", loading: "lazy", referrerpolicy: "no-referrer" });
  bild.addEventListener("error", () => bild.remove());
  return bild;
}

const farbeVon = (m) => (m.a === "kauf" ? (m.h.startsWith("🔴") ? "runter" : "hoch") : ["alarm", "verkauf"].includes(m.a) ? m.a : "");

/** Eckdaten eines Kaufsignals („50 € · Short · ca. 75x …“) als kleine Schilder. */
function eckdaten(m) {
  if (m.a !== "kauf") return [null, m.x];
  const [oben, ...rest] = m.x.split("\n\n");
  const teile = oben.split("\n").flatMap((zeile) => zeile.split(" · "));
  return [el("div", { class: "schilder" }, teile.map((t) => el("span", null, t))), rest.join("\n\n")];
}

/** Eine unlesbare Meldung zeigt nur ihren Text, statt die ganze Seite mitzureißen. */
function karte(m) {
  try {
    return karteBauen(m);
  } catch (fehler) {
    console.warn("Meldung nicht darstellbar", m.i, fehler);
    return el("div", { class: "karte meldung" }, el("h2", null, String(m.h)), el("p", null, String(m.x || "")));
  }
}

function karteBauen(m) {
  const [zeichen, titel] = mitEmoji(m.h);
  let [schilder, text] = eckdaten(m);
  if (m.b?.w?.length) text = text.split("\n").filter((t) => !/^(Stark: |Schwach: |S&P 500 |Nasdaq )/.test(t)).join("\n"); // steht in den Kacheln
  const grafik = m.c ? kerzenChart(m.c, { hoehe: 170 }) : m.b?.w?.length ? kacheln(m.b) : foto(m);
  return el("a", { class: `karte meldung ${farbeVon(m)} ${m.gelesen ? "" : "neu"}`, href: "#m=" + m.i },
    el("header", null, el("span", { class: "zeichen", "aria-hidden": "true" }, zeichen || "🔔"),
      el("div", null, el("h2", null, titel), el("time", null, uhr.format(m.t * 1000), m.gelesen ? null : el("span", { class: "punkt-neu" }, "neu")))),
    schilder, text && textbild(text, { zeilen: m.a === "kauf" ? 0 : grafik ? 4 : 7 }), grafik, seitdem(m));
}

function ansichtMeldung(kennung) {
  const m = z.meldungen.find((x) => x.i === kennung);
  if (!m) return el("div", { class: "leer" }, el("p", null, "Diese Meldung ist noch unterwegs …"), el("p", { class: "leise" }, "Sie erscheint hier, sobald sie da ist."));
  if (!m.gelesen) { S.gelesen([m.i]); m.gelesen = 1; }
  const [zeichen, titel] = mitEmoji(m.h), [schilder, text] = eckdaten(m), link = sicherer(m.l);
  const englisch = m.a === "news" && /„([^“]{12,})“/.exec(m.x)?.[1];
  return el("article", { class: "ganz " + farbeVon(m) },
    el("header", null, el("span", { class: "zeichen gross", "aria-hidden": "true" }, zeichen || "🔔"),
      el("div", null, el("h1", null, titel), el("p", { class: "leise" }, `${ARTEN[m.a] || "Meldung"} · ${wann(m.t)} Uhr`))),
    schilder, seitdem(m),
    m.c && el("div", { class: "karte" }, laufend(kerzenChart(m.c, { hoehe: 300, fassbar: true }), m.c.s)),
    m.b?.w?.length && el("div", { class: "karte" }, el("p", { class: "leise" }, m.b.u), kacheln(m.b)),
    text && el("div", { class: "karte" }, textbild(text)),
    foto(m),
    m.k && el("p", { class: "leise" }, "Der ganze Text kommt nach, sobald du online bist."),
    el("div", { class: "knoepfe" },
      m.a === "kauf" && !selbstDrin(m.s) && standFrisch() && z.stand.p.some((p) => p.s === m.s)
        && tippKnopf({ class: "knopf hoch" }, () => scheinMerken(m.s, null) || eintragen(m.s, farbeVon(m) === "runter" ? "SHORT" : "LONG", { g: z.einsatz }),
          "✅ Notiert. Tippe hier und trage noch die ISIN ein.", "✅ Bin drin", "#schein=" + m.s),
      link && el("a", { class: "knopf", href: link, target: "_blank", rel: "noopener noreferrer" }, symbol("link"), "Artikel lesen"),
      englisch && el("a", { class: "knopf", target: "_blank", rel: "noopener noreferrer",
        href: `https://translate.google.com/?sl=auto&tl=de&op=translate&text=${encodeURIComponent(englisch)}` }, symbol("sprache"), "Auf Deutsch"),
      m.s && el("a", { class: "knopf", href: "#aktie=" + m.s }, symbol("chart"), "Live-Chart")),
    m.c && el("details", { class: "karte" }, el("summary", null, "Kerzen als Tabelle"), kerzenTabelle(m.c)));
}

// ---------------------------------------------------------------- Offene Trades
/** Rendite des Zertifikats: letzter Stand des Systems plus Kursänderung seitdem mal Hebel. */
function rendite(p, kurs) {
  return Math.max(-1, p.p + (p.h * (p.r === "SHORT" ? -1 : 1) * (kurs - p.k)) / p.e);
}

const euro = (x) => `${x < 0 ? "−" : "+"}${zahl(Math.abs(x))} €`;

function trade(p) {
  const schein = p.an ? z.scheine[p.s] : null, was = p.an ? `${zahl(p.b, p.b % 1 ? 2 : 0)} € · ca. ${Math.round(p.h)}x · seit ${wann(p.t)}` : `seit ${wann(p.t)} · ${Math.round(p.h)}x`;
  const kopf = el("header", null, el("div", null, el("h2", null, p.n), el("p", { class: "leise" }, was)),
    el("span", { class: `marke ${p.r === "SHORT" ? "runter" : "hoch"}` }, p.r === "SHORT" ? "SHORT" : "LONG"));
  const ergebnis = live(el("p", { class: "ergebnis" }), p.s, (e, k) => {
    const r = rendite(p, k?.kurs ?? p.k);
    e.replaceChildren(el("b", { class: richtung(r) }, euro(r * (p.b || 50))), el("span", { class: "leise" }, ` ${prozent(r, 0)} · Kurs ${zahl(k?.kurs ?? p.k)}\u00a0${p.w}`));
  });
  const zeiger = live(el("i"), p.s, (e, k) => { e.style.left = `${100 * anteil(k?.kurs ?? p.k, p.st, p.z)}%`; });
  const kauf = el("em");
  kauf.style.left = `${100 * anteil(p.e, p.st, p.z)}%`;
  return el("a", { class: "karte trade", href: "#aktie=" + p.s }, kopf, ergebnis,
    el("div", { class: "skala" }, kauf, zeiger),
    el("div", { class: "skala-text" }, el("span", null, "Stop ", el("b", null, zahl(p.st))), el("span", null, "Kauf ", el("b", null, zahl(p.e))), el("span", null, "Ziel ", el("b", null, zahl(p.z)))),
    p.ko ? live(el("p", { class: "leise" }), p.s, (e, k) => {
      const weg = (k?.kurs ?? p.k) / p.ko - 1, durch = p.r === "SHORT" ? weg >= 0 : weg <= 0;
      e.textContent = `Knock-out bei ${zahl(p.ko)} ${p.w} – ` + (!durch ? `noch ${zahl(Math.abs(weg) * 100, 1)} % entfernt`
        : systemLaeuft() && z.stand.ph === "offen" ? "erreicht, der Schein ist damit wertlos"
          : `der Kurs steht gerade ${p.r === "SHORT" ? "darüber" : "darunter"}. Meist zählt dafür nur die Zeit, in der die Börse offen hat.`);
    }) : null,
    schein?.i && el("p", { class: "leise" }, `Dein Schein: ${[schein.hs, schein.i].filter(Boolean).join(" · ")}`));
}

// ---------------------------------------------------------------- Fragen an das System
/** Nachricht an das System. Gleich nach dem Öffnen steht die Leitung noch nicht (siehe los): Wer da schon tippt, dessen Nachricht wartet kurz. */
const leitung = new Promise((da) => { z.leitungDa = da; });
async function senden(...nachricht) {
  await Promise.race([leitung, warte(10000)]);
  if (!z.kanal) throw new Error("keine Leitung");
  return z.kanal.senden(...nachricht);
}

/** Läuft das System? Gleich nach dem Öffnen ist der frische Stand noch unterwegs, erst mit ihm (oder mit dem letzten vor Feierabend) ist das klar. */
const nochUnklar = () => !systemLaeuft() && Date.now() - z.geoeffnet < 5000 && !(z.stand?.aus && z.standKam >= z.geoeffnet);
async function systemDa() {
  while (nochUnklar()) await warte(100);
  return systemLaeuft();
}

async function frage(name, arg = "") {
  const vorher = z.fragen.get(name + arg);
  const f = { name, arg, t: Date.now(), zustand: "laeuft", alt: vorher?.zustand === "da" ? vorher : vorher?.alt ?? (name === "aktie" ? gemerkt(arg) : null) };
  z.fragen.set(name + arg, f);
  neuZeichnen("fragen");
  try {
    await senden("frage/" + z.kennung, { typ: "frage", id: z.kennung, name, arg, offen: name !== "test" });
  } catch {
    f.zustand = "fehler";
    return neuZeichnen("fragen");
  }
  setTimeout(() => { if (f.zustand === "laeuft") { f.zustand = "stumm"; neuZeichnen("fragen"); } }, 25000);
}

/** Die letzte Antwort zu einer Aktie (nach einem Neustart der App). Zum Feierabend legt das System zu jeder eine in den Verlauf:
 *  So ist der eigene Chart auch da, während es schläft. */
function gemerkt(s) {
  const m = z.meldungen.find((x) => x.fr === "aktie" && x.s === s && x.c && jetzt() - x.t < (systemLaeuft() ? 6 : 96) * 3600);
  return m ? { name: "aktie", arg: s, t: m.t * 1000, zustand: "da", id: m.i } : null;
}

function antwort(f, { gross = false, laedt = false } = {}) {
  if (!f) return null;
  if (gross && f.alt && f.zustand !== "da") return antwort(f.alt, { gross, laedt: f.zustand === "laeuft" }); // die letzte Antwort bleibt stehen, bis die neue da ist
  if (f.zustand === "laeuft") return el("div", { class: "karte warten", role: "status" }, el("span", { class: "dreher" }), "Einen Moment, das System schaut nach …");
  if (f.zustand === "fehler") return el("div", { class: "karte warten" }, "Keine Verbindung. Bist du online?");
  if (f.zustand === "stumm") {
    return el("div", { class: "karte warten" }, el("span", null, systemLaeuft() ? "Das dauert gerade länger. Die Antwort erscheint hier, sobald sie da ist."
      : `Das System antwortet gerade nicht. Es läuft ${ZEITEN}.`));
  }
  const m = z.meldungen.find((x) => x.i === f.id);
  if (!m) return null;
  if (!gross) return karte(m);
  const [, titel] = mitEmoji(m.h); // der Chart dazu steht groß darüber
  return el("div", { class: "karte" }, el("header", null, el("h2", null, titel), laedt ? el("span", { class: "dreher" }) : el("time", null, wann(m.t))), textbild(m.x));
}

// ---------------------------------------------------------------- Dein Fokus (steht nur auf diesem Handy, das System bekommt ihn mit jeder Anmeldung)
/** Deine Sterne, dazu die Aktien, die in den Einstellungen des Systems für alle im Fokus stehen (stand.sp bis zum Tag stand.spb), solange du sie nicht abwählst. */
function fokusListe() {
  const { sp = [], spb = "" } = z.stand || {};
  return [...sp.filter((s) => z.fokus.weg[s] !== spb), ...z.fokus.dazu.filter((s) => !sp.includes(s))];
}
const imFokus = (s) => fokusListe().includes(s);
const nameVon = (s) => z.stand?.w.find((w) => w.s === s)?.n || s;

let fokusWecker = null;
function fokusSetzen(s) {
  const { sp = [], spb = "" } = z.stand || {}, an = !imFokus(s), weg = Object.fromEntries(Object.entries(z.fokus.weg).filter(([x, bis]) => x !== s && bis === spb));
  z.fokus = { dazu: z.fokus.dazu.filter((x) => x !== s), weg };
  if (an && !sp.includes(s)) z.fokus.dazu.push(s);
  if (!an && sp.includes(s)) weg[s] = spb;
  const zuViel = fokusListe().length > Math.max(3, sp.length + 1) ? z.fokus.dazu.shift() : "";
  S.setze("fokus", z.fokus);
  melde(!an ? `${nameVon(s)} ist nicht mehr in deinem Fokus.` : zuViel ? `⭐ ${nameVon(s)} ist jetzt in deinem Fokus, dafür ${nameVon(zuViel)} nicht mehr.` : `⭐ ${nameVon(s)} ist jetzt in deinem Fokus, nur auf diesem Handy.`);
  neuZeichnen("tipp");
  clearTimeout(fokusWecker);
  fokusWecker = setTimeout(() => hallo().catch(() => melde("Keine Verbindung – ich merke es mir und sage es dem System später.")), 500);
}

const fokusKnopf = (s, klasse, ...inhalt) =>
  el("button", { type: "button", class: klasse, "aria-pressed": String(imFokus(s)), "aria-label": `${nameVon(s)} im Fokus`, onclick: () => fokusSetzen(s) }, ...inhalt);

/** Die Aktien im Fokus, oben auf der Startseite. */
function fokusReihe() {
  if (!z.stand) return null;
  const aktien = fokusListe().filter((s) => z.stand.w.some((w) => w.s === s));
  return el("div", { class: "filter fokus" }, aktien.map((s) => el("a", { href: "#aktie=" + s }, `⭐ ${nameVon(s)} `, pille(s))),
    aktien.length < 3 && el("a", { href: "#aktien" }, aktien.length ? "☆ noch eine" : "☆ Fokus wählen"));
}

// ---------------------------------------------------------------- Eigene Käufe (der Stand enthält die von allen Handys, „an“ sagt, zu welchem sie gehören)
// Auch aus einem alten Stand: Schläft das System, bist du ja trotzdem noch drin
const eigene = () => (z.stand?.dr || []).filter((x) => x.an && x.an === z.kennung.slice(0, 6));
const selbstDrin = (s) => eigene().find((x) => x.s === s) || null;
const selbstGekauft = () => (eigene().length ? el("section", null, el("h3", { class: "tag" }, "Selbst gekauft"), eigene().map(trade)) : null);

/** Kauf oder Verkauf an das System, je Aktie zählt nur das Neueste. Gleich danach kommt ein frischer Stand. Bleibt er aus, ging unterwegs
 *  etwas verloren: Dann schickt die App dasselbe noch einmal. An t erkennt das System es wieder und bucht es nur einmal. Rückgabe: Ist es unterwegs? */
const unterwegs = new Map(); // Aktie → der Tipp, auf dessen Quittung die App gerade wartet
async function buchen(s, inhalt, t, erledigt) {
  if (!(await systemDa())) return melde(`Das geht nur, wenn das System läuft: ${ZEITEN}.`);
  const schicken = () => senden(`kauf/${z.kennung}/${s}`, { typ: "frage", id: z.kennung, offen: true, t, ...inhalt });
  const dies = Symbol(s), nachhaken = (noch, seit = Date.now()) => setTimeout(() => {
    if (unterwegs.get(s) !== dies || erledigt(selbstDrin(s)) || Date.now() - seit > 8000) return; // viel zu spät: Die App war zwischendurch zu, dann lieber nicht mehr
    schicken().catch(() => {});
    if (noch) nachhaken(noch - 1);
  }, 5000);
  unterwegs.set(s, dies);
  try {
    await schicken();
  } catch {
    return melde("Keine Verbindung. Bist du online?");
  }
  nachhaken(1);
  return true;
}
const eintragen = (s, r, d, t = Date.now() / 1000) => buchen(s, { name: "kauf", arg: `${s} ${r}`, d }, t, (p) => p && quittiert(p, { ...d, r, t }));
const austragen = (s) => buchen(s, { name: "tipp", arg: `raus ${s}` }, Date.now() / 1000, (p) => !p);

/** Ein Knopf, der etwas einträgt. Danach sind alle solchen Knöpfe gesperrt, bis der frische Stand da ist. */
const tippKnopf = (attribute, tun, danke, wort, ziel = "") => el("button", { type: "button", disabled: Boolean(z.tippt), ...attribute, onclick: async () => {
  const nr = (z.tippt = String(Date.now())), fertig = () => { if (z.tippt === nr) { z.tippt = ""; neuZeichnen("tipp"); } };
  neuZeichnen("tipp");
  if (!(await tun())) return fertig();
  melde(typeof danke === "string" ? danke : danke(), ziel);
  setTimeout(fertig, 12000);
} }, wort);

/** ISIN und Herausgeber stehen nur auf dem Handy. daten = null: vergessen. */
function scheinMerken(s, daten) {
  if (daten) z.scheine[s] = daten;
  else delete z.scheine[s];
  S.setze("scheine", z.scheine);
}

/** Dein Kauf zu dieser Aktie. Steht noch keiner da, gibt es nur das Formular darunter. */
function selbst(s) {
  const p = selbstDrin(s), ergebnis = () => euro(rendite(p, kursVon(s)?.kurs ?? p.k) * p.b);
  return p && el("section", { class: "mein-kauf" }, trade(p), el("div", { class: "knoepfe" },
    z.scheine[s] && el("button", { type: "button", class: "knopf", onclick: () => { formular(s).aendern(); zumSchein(s); } }, "✏️ Ändern"),
    tippKnopf({ class: "knopf" }, async () => (await austragen(s)) && (scheinMerken(s, null), true), () => `${p.n} beendet: ungefähr ${ergebnis()}.`, "❌ Bin raus")));
}

// ---------------------------------------------------------------- Dein Schein (das Formular dazu: schein.js)
const amSchein = {
  waehrung, name: nameVon, laeuft: () => Boolean(systemLaeuft()), nochUnklar, einsatz: () => z.einsatz, gemerkt: (s) => z.scheine[s], merken: scheinMerken, zeiten: ZEITEN,
  ohneFinger: (tun) => ohneFinger(tun),
  nachschlagen: (s, isin) => senden("schein/" + z.kennung, { typ: "frage", id: z.kennung, name: "schein", arg: `${s} ${isin}`, offen: true }),
  eintragen: (s, r, d, t) => { S.setze("einsatz", (z.einsatz = d.g)); return eintragen(s, r, d, t); },
  eingetragen: (p, geaendert) => {
    melde(geaendert ? "✅ Gespeichert." : "✅ Eingetragen. Alle 5 Minuten kommt der Stand, nur auf dein Handy.");
    const karte = $("inhalt").querySelector(".mein-kauf"); // Er steht jetzt da, wo eben noch das lange Formular anfing
    if (karte?.getBoundingClientRect().top < $("kopf").offsetHeight) holen(karte);
  },
  ausgetragen: (e) => { // Hier steht wieder das leere Formular. Fängt es unter der Kopfzeile an, wäre das ISIN-Feld verdeckt
    const { top, bottom } = e.getBoundingClientRect(), kopf = $("kopf").offsetHeight;
    if (top < kopf && bottom > kopf) holen(e); // wer schon weiter unten liest, bleibt dort
  },
  zu: (s, isin, einsatz) => { formular(s).uebernehmen(isin, einsatz); geheZu("schein=" + s); },
};

function formular(s) {
  if (!z.formulare.has(s)) z.formulare.set(s, new Schein(s, amSchein));
  return z.formulare.get(s);
}

/** Antwort zu deinem Schein: gehört ins Formular. Nur wenn das gerade niemand sieht, sagt es ein Hinweis. */
function scheinAntwort(m) {
  if (Date.now() < finger.bis) return ohneFinger(() => scheinAntwort(m));
  if (m.fr === "schein") return z.formulare.get(m.s)?.antwort(m);
  z.tippt = "";
  unterwegs.delete(m.s); // die Antwort ist da
  if (!z.formulare.get(m.s)?.problem(m) || ort().join() !== `aktie,${m.s}`) melde(m.h);
  neuZeichnen("tipp");
}

// ---------------------------------------------------------------- Ansichten
function hinweisMitteilungen() {
  if (mitteilungenAn() || !z.schluessel) return null;
  if (!("PushManager" in window)) {
    return HANDY && !INSTALLIERT ? el("a", { class: "karte tipp", href: "#installieren" }, symbol("dazu"), el("div", null, el("b", null, "Als App aufs Handy holen"), el("p", null, "Erst dann kommen die Mitteilungen direkt aufs Handy."))) : null;
  }
  const lage = Notification.permission, laeuft = z.fragt && !z.still, fast = !laeuft && lage === "granted"; // erlaubt, aber Apple oder Google hat die Anmeldung noch nicht bestätigt
  const tippen = () => {
    if (laeuft) return;
    const hilfe = lage === "denied" || z.hakt; // beim ersten Mal ging es nicht: Diese Seite zeigt den Weg
    if (!hilfe || fast) pushEinschalten().then(() => { if (ANDROID && !hilfe && mitteilungenAn() && ["start", "mehr"].includes(ort()[0])) geheZu("mitteilungen"); }); // dort steht der SPAM_TIPP
    if (hilfe) geheZu("mitteilungen");
  };
  return el("button", { class: "karte tipp", onclick: tippen }, symbol("glocke"),
    el("div", null, el("b", null, fast ? "Fast geschafft" : "Mitteilungen einschalten"), el("p", null, laeuft ? (lage === "granted" ? "Einen Moment …" : FRAGE_KOMMT)
      : fast ? `Erlaubt sind die Mitteilungen schon, nur die Anmeldung bei ${DIENST} fehlt noch. Tippe hier.`
        : lage === "denied" ? "Sie sind in den Einstellungen deines Handys ausgeschaltet. Tippe hier, dann zeige ich dir den Weg."
          : z.hakt ? "Dein Handy hat nicht gefragt? Tippe hier, dann zeige ich dir den Weg." : "Damit Signale und Alarme sofort auf deinem Handy erscheinen.")));
}

function ansichtStart() {
  const [, ...arten] = FILTER[z.filter];
  const liste = z.meldungen.filter((m) => (arten.length ? arten.includes(m.a) : m.fr !== "aktie")); // die stehen auf der Seite der Aktie
  const frage1 = [...z.fragen.values()].filter((f) => !["aktie", "kerzen", "test"].includes(f.name) && Date.now() - f.t < 600000).at(-1);
  const strecke = el("div", { class: "strecke" });
  let letzter = "";
  for (const m of liste.filter((x) => !(frage1?.id === x.i)).slice(0, z.anzahl)) {
    if (tagWort(m.t) !== letzter) strecke.append(el("h3", { class: "tag" }, (letzter = tagWort(m.t))));
    strecke.append(karte(m));
  }
  const knopf = (name, zeichen, text) => el("button", { class: "schnell", onclick: () => frage(name) }, symbol(zeichen), text);
  return el("div", null, hinweisMitteilungen(),
    z.stand?.pa && el("p", { class: "karte warnung" }, "⏸ Signale sind gerade pausiert."),
    fokusReihe(), selbstGekauft(),
    standFrisch() && z.stand.p.length ? el("section", null, el("h3", { class: "tag" }, "Offene Signale"), z.stand.p.map(trade)) : null,
    el("div", { class: "schnellreihe" }, knopf("jetzt", "lupe", "Stand jetzt"), knopf("news", "zeitung", "News"), knopf("bilanz", "bilanz", "Bilanz")),
    antwort(frage1),
    el("div", { class: "filter", role: "group", "aria-label": "Meldungen filtern" }, Object.entries(FILTER).map(([k, [name]]) =>
      el("button", { "aria-pressed": String(k === z.filter), onclick: () => { z.filter = k; z.anzahl = 25; zeichne(); } }, name))),
    strecke,
    !liste.length && el("div", { class: "leer" }, el("p", null, z.meldungen.length ? "In dieser Auswahl ist noch nichts gekommen." : "Noch keine Meldungen."), el("p", { class: "leise" }, `Das System läuft ${ZEITEN}.`)),
    liste.length > z.anzahl && el("button", { class: "knopf breit", onclick: () => { z.anzahl += 40; zeichne(); } }, "Ältere anzeigen"));
}

/** Eine Zeile zum Stand einer Aktie: offen, fast so weit, oder ab welchem Kurs es losgeht. */
function lage(w) {
  const p = z.stand.p.find((x) => x.s === w.s), d = selbstDrin(w.s);
  if (d) return el("span", null, `✅ Selbst gekauft: ${d.r === "SHORT" ? "Short" : "Long"}`);
  if (p) return el("span", null, `💼 ${p.r === "SHORT" ? "Short" : "Long"} offen`);
  if (z.stand.ph !== "offen" || !w.l) return null;
  if (w.nur === "-") return el("span", null, "Heute kein Signal mehr");
  if (w.f) return el("span", null, `${w.r === "SHORT" ? "🔴" : "🟢"} ${w.r === "SHORT" ? "Short" : "Long"} – ${w.f}`);
  return el("span", { class: "paar" }, w.nur !== "SHORT" && el("span", null, `Long ab ${zahl(w.l)}`), " ", w.nur !== "LONG" && el("span", null, `Short ab ${zahl(w.h)}`));
}

function ansichtAktien() {
  if (!z.stand) return leererStand();
  const werte = [...z.stand.w];
  if (z.sortierung === "bewegung") werte.sort((a, b) => (kursVon(b.s)?.v ?? 0) - (kursVon(a.s)?.v ?? 0));
  else werte.sort((a, b) => imFokus(b.s) - imFokus(a.s));
  const wahl = (k, name) => el("button", { "aria-pressed": String((z.sortierung || "liste") === k), onclick: () => { z.sortierung = k; zeichne(); } }, name);
  return el("div", null, el("div", { class: "filter", role: "group", "aria-label": "Sortieren" }, wahl("liste", "Meine Liste"), wahl("bewegung", "Nach Bewegung")),
    el("div", { class: "karte liste" }, werte.map((w) => el("div", { class: "zeile" }, fokusKnopf(w.s, "stern", imFokus(w.s) ? "★" : "☆"),
      el("a", { class: "zu", href: "#aktie=" + w.s }, el("div", { class: "wer" }, el("b", null, w.n), el("small", null, lage(w) || w.s)),
        kurslinie(w.m, w.v >= 0), el("div", { class: "was" }, preis(w.s), pille(w.s)))))),
    el("p", { class: "leise mitte" }, `Kurse ${z.kurse.size ? "live von Yahoo" : "vom System, " + wann(z.stand.t)}. Aktie antippen: Chart und dein eigener Schein. Stern antippen: dein Fokus, höchstens drei Aktien und nur auf deinem Handy.`));
}

function tradingview(s) {
  const dunkel = matchMedia("(prefers-color-scheme: dark)").matches;
  const wahl = new URLSearchParams({
    symbol: /\.DE$/.test(s) ? "XETR:" + s.slice(0, -3) : (NYSE.has(s) ? "NYSE:" : "NASDAQ:") + s, interval: "5", theme: dunkel ? "dark" : "light",
    style: "1", locale: "de_DE", timezone: "Europe/Berlin", hidesidetoolbar: "1", symboledit: "0", saveimage: "0", withdateranges: "1", extended_hours: "1",
  });
  return el("iframe", { class: "tv", src: "https://s.tradingview.com/widgetembed/?" + wahl, title: `Live-Chart ${s} von TradingView`, loading: "eager",
    referrerpolicy: "origin", allow: "fullscreen" });
}

const tvKarte = (s) => el("div", { class: "karte tv-rahmen" }, tradingview(s));

/** TradingView nur auf Wunsch: Für Live-Kurse müsste jede Website die Börsen bezahlen, deshalb hinkt er hinterher. */
function tvAufWunsch(s) {
  const e = el("details", { class: "karte" }, el("summary", null, "Chart von TradingView (15 Minuten verzögert)"), el("p", { class: "leise" }, "Zum Zoomen und Zeichnen. Live ist nur der Chart oben."));
  e.addEventListener("toggle", () => e.append(tvKarte(s)), { once: true });
  return e;
}

/** Der große Live-Chart mit allen Kerzenlängen. Auch die gerade nicht sichtbaren laufen mit, so fehlt beim Umschalten nichts. */
function grosserChart(s, m) {
  const charts = new Map(), karte = el("div", { class: "karte chartkarte" });
  const warten = el("p", { class: "warten", role: "status" }), schlaeft = el("p", { class: "leise" }, `Stand: ${wann(m.t)}. Live geht es weiter, sobald das System läuft: ${ZEITEN}.`);
  const dazu = (c) => {
    charts.get(c.m)?.remove();
    charts.set(c.m, kerzenChart({ ...c, l: [] }, { hoehe: 320, fassbar: true }));
    schlaeft.before(charts.get(c.m));
  };
  const knoepfe = m.cc ? TAKTE.map(([t, wort]) => el("button", { type: "button", onclick: () => { S.setze("takt", (z.takt = t)); minutenHolen(s); karte.zeigen(); } }, wort)) : [];
  if (knoepfe.length) karte.append(el("div", { class: "takte", role: "group", "aria-label": "So lang ist eine Kerze" }, knoepfe));
  karte.append(warten, schlaeft);
  for (const c of [m.c, ...(m.cc || [])]) dazu(c);
  let minute = null;
  karte.zeigen = () => {
    const neu = z.minuten.get(s), f = z.fragen.get(`kerzen${s} 1`);
    if (neu?.c && neu !== minute) dazu((minute = neu).c);
    const takt = charts.has(z.takt) || (z.takt === 1 && m.cc) ? z.takt : 5;
    const p = selbstDrin(s), linien = p ? [["kauf", "Einstieg", p.e], ["ziel", "Ziel", p.z], ["stop", "Stop", p.st], ...(p.ko ? [["ko", "KO", p.ko]] : [])] : m.c.l;
    for (const [t, chart] of charts) {
      if (t <= 15) chart.marken(linien); // bei längeren Kerzen lägen sie alle aufeinander
      laufend(chart, s).hidden = t !== takt;
    }
    knoepfe.forEach((k, i) => k.setAttribute("aria-pressed", String(TAKTE[i][0] === takt)));
    schlaeft.hidden = Boolean(systemLaeuft());
    warten.hidden = charts.has(takt);
    if (!warten.hidden) {
      warten.replaceChildren(...(f?.zustand === "laeuft" ? [el("span", { class: "dreher" }), "Einen Moment …"]
        : [systemLaeuft() ? "Die 1-Minuten-Kerzen kommen gerade nicht. Tippe noch einmal auf „1 Min“." : "1-Minuten-Kerzen gibt es nur, solange das System läuft."]));
    }
    chartsZeichnen(karte);
  };
  return karte;
}

/** Oben auf der Aktien-Seite: der eigene Live-Chart. Schläft das System, springt solange TradingView ein. */
function chartKarte(s, sonst) {
  const f = z.fragen.get("aktie" + s), da = f?.zustand === "da" ? f : f?.alt, m = da && z.meldungen.find((x) => x.i === da.id);
  if (m?.c) {
    da.gross ??= grosserChart(s, m);
    da.gross.zeigen();
    return da.gross;
  }
  if (f?.zustand === "laeuft" || Date.now() - z.geoeffnet < 5000) return sonst.warten;
  return TRADINGVIEW && (sonst.tv ??= el("div", { class: "ersatz" }, tvKarte(s), el("p", { class: "leise mitte" }, `Der Live-Chart braucht das System, es läuft ${ZEITEN}. Solange zeigt hier TradingView den Kurs, etwa 15 Minuten verzögert.`)));
}

function pruefung(s) {
  const w = z.stand?.w.find((x) => x.s === s), p = z.stand?.p.find((x) => x.s === s);
  if (p && standFrisch()) return el("section", null, el("h3", { class: "tag" }, "Offenes Signal"), trade(p));
  if (!w?.l || z.stand.ph !== "offen") return null;
  const feld = (art, grenze, wort) => live(el("div", { class: "grenze " + art }), s, (e, k) => {
    const weg = k ? (grenze / k.kurs - 1) * (art === "hoch" ? 1 : -1) : 0;
    e.replaceChildren(el("span", null, wort), el("b", null, `${zahl(grenze)} $`), el("small", null, weg > 0 ? `noch ${zahl(weg * 100, 1)} %` : "schon durch"));
  });
  if (w.nur === "-") return el("div", { class: "karte" }, el("h2", null, "Kaufsignal"), el("p", { class: "leise" }, "Heute kommt hier kein Kaufsignal mehr."));
  return el("div", { class: "karte" }, el("h2", null, "Ab wann es ein Signal gibt"),
    el("div", { class: "grenzen" }, w.nur !== "SHORT" && feld("hoch", w.l, "Long über"), w.nur !== "LONG" && feld("runter", w.h, "Short unter")),
    w.f && (!w.nur || w.nur === w.r) && el("p", null, `${w.r === "SHORT" ? "🔴 Short" : "🟢 Long"}: ${w.f}`),
    w.x && el("p", { class: "leise" }, `Passender Hebel heute: ca. ${w.x}x`));
}

function ansichtAktie(s) {
  const titel = el("h1"), stern = fokusKnopf(s, "merker"), rechts = el("div", { class: "was" });
  const kopf = el("header", { class: "aktie" }, el("div", null, titel, el("div", { class: "unter" }, el("span", { class: "leise" }, s), stern)), rechts);
  const chart = el("div"), kauf = el("div"), schein = el("div"), check = el("div"), antworten = el("div"), mehr = TRADINGVIEW ? tvAufWunsch(s) : el("div");
  const sonst = { warten: el("div", { class: "karte chartkarte warten", role: "status" }, el("span", { class: "dreher" }), "Der Live-Chart kommt …") };
  const diese = z.aktieAuffrischen = () => { // direkt geöffnet kommen Name und Kurs erst mit dem Stand
    const alt = !systemLaeuft() && !z.fragen.has("aktie" + s) && gemerkt(s);
    if (alt) z.fragen.set("aktie" + s, alt);
    const bekannt = Boolean(z.stand?.w.some((x) => x.s === s)), name = bekannt ? nameVon(s) : z.meldungen.find((m) => m.s === s)?.c?.n || s;
    titel.textContent = name;
    rechts.replaceChildren(preis(s, "preis gross"), pille(s));
    stern.hidden = !bekannt;
    stern.setAttribute("aria-pressed", String(imFokus(s)));
    stern.setAttribute("aria-label", `${name} im Fokus`);
    stern.textContent = imFokus(s) ? "★ Im Fokus" : "☆ In den Fokus";
    const oben = chartKarte(s, sonst);
    if (chart.firstChild !== oben) chart.replaceChildren(oben || ""); // sonst reißt ein frischer Stand den Finger vom Chart
    chartsZeichnen(chart);
    mehr.hidden = !oben || oben === sonst.tv;
    if (bekannt) { // Das Formular bleibt stehen, sonst wäre weg, was gerade getippt wird
      const f = formular(s);
      kauf.replaceChildren(selbst(s) || "");
      if (schein.firstChild !== f.element) schein.replaceChildren(f.element);
      f.zeigen(selbstDrin(s));
      liveEinmal(f.element, s, (_, k) => f.tick(k));
    }
    check.replaceChildren(pruefung(s) || "");
    const f = z.fragen.get("aktie" + s);
    antworten.replaceChildren(...[oben !== sonst.warten && antwort(f, { gross: true }), (!f || f.zustand !== "laeuft") && el("button", { class: "knopf breit", onclick: () => frage("aktie", s) }, symbol("lupe"), f ? "Noch einmal prüfen" : `Was sagt das System zu ${name}?`)].filter(Boolean));
  };
  z.aktieAuffrischen();
  setTimeout(() => { if (z.aktieAuffrischen === diese) neuZeichnen("tipp"); }, 5100); // meldet sich das System nicht, dann doch TradingView
  const dazu = z.meldungen.filter((m) => m.s === s && m.a !== "antwort").slice(0, 8);
  return el("article", { class: "ganz" },
    kopf, chart, kauf, schein, check, antworten,
    dazu.length ? el("section", null, el("h3", { class: "tag" }, "Meldungen dazu"), dazu.map(karte)) : null, mehr);
}

const leererStand = () => el("div", { class: "leer" }, el("p", null, z.verbunden ? "Warte auf das System …" : "Verbinde …"), el("p", { class: "leise" }, `Es läuft ${ZEITEN}. Danach siehst du hier den letzten Stand.`));

const GRUND = { ziel: "Ziel erreicht", stop: "Stop", knockout: "Knock-out", zeit: "Zeit um", schluss: "Börsenschluss", signal: "Signal gedreht" };
function ansichtTrades() {
  if (!z.stand) return leererStand();
  const [anzahl, quote, summe, ko] = z.stand.g, vz = (x) => `${x < 0 ? "−" : x > 0 ? "+" : "±"}${zahl(Math.abs(x), 0)} €`;
  const feld = (name, wert) => el("div", null, el("b", null, wert), el("span", null, name));
  return el("div", null, selbstGekauft(),
    el("a", { class: "karte tipp", href: "#aktien" }, symbol("dazu"), el("div", null, el("b", null, "Eigenen Kauf eintragen"), el("p", null, "Aktie antippen, dann ISIN und Einsatz eingeben."))),
    el("h3", { class: "tag" }, "Offene Signale"),
    z.stand.p.length ? z.stand.p.map(trade) : el("p", { class: "karte leise" }, "Kein offenes Signal."),
    el("h3", { class: "tag" }, `Abgeschlossen am ${berlin({ day: "2-digit", month: "2-digit" }).format(z.stand.t * 1000)}`),
    z.stand.e.length ? el("div", { class: "karte liste" }, z.stand.e.map(([name, r, euro, grund]) => el("div", { class: "zeile" },
      el("div", { class: "wer" }, el("b", null, name), el("small", null, `${r === "SHORT" ? "Short" : "Long"} · ${GRUND[grund] || grund}`)),
      el("span", { class: "pille " + richtung(euro) }, (euro ? pfeil(euro) : "") + vz(euro))))) : el("p", { class: "karte leise" }, "Noch nichts."),
    el("h3", { class: "tag" }, "Alle Signale bisher"),
    el("div", { class: "karte" }, el("div", { class: "felder" }, feld("Trades", String(anzahl)), feld("Treffer", `${Math.round(quote * 100)} %`), feld("Ergebnis", vz(summe)), feld("Knock-outs", String(ko))),
      el("p", { class: "leise" }, "Das ist das Papierdepot: So wäre es mit je 50 € pro Signal gelaufen. Kein echtes Geld, und kein Versprechen für die Zukunft.")),
    z.stand.rb && rueckblick(...z.stand.rb));
}

/** Ehrlicher Blick zurück: dieselben Regeln über Jahre mit echten Kursen nachgerechnet. */
function rueckblick(tage, trades, treffer, jeTrade) {
  const punkte = (n) => n.toLocaleString("de-DE"), schnitt = `${jeTrade < 0 ? "−" : "+"}${zahl(Math.abs(jeTrade), 2)} €`;
  return el("div", null, el("h3", { class: "tag" }, "Ehrlich nachgerechnet"),
    el("div", { class: "karte" }, el("p", null, `Mit echten Kursen aus ${punkte(tage)} Handelstagen hätte es ${punkte(trades)} solche Kaufsignale gegeben. ${Math.round(treffer * 100)} % waren Treffer, im Schnitt `,
      el("b", null, schnitt), " pro Trade, Gebühren und Spread schon abgezogen."),
      jeTrade < 0 && el("p", { class: "leise" }, "Auf Dauer verlierst du damit also Geld. Sieh die Signale als Spaß und nimm nur Geld, das du nicht brauchst.")));
}

function ansichtMehr() {
  const link = einladungsLink(); // schon jetzt: Das Teilen geht nur direkt nach dem Antippen auf
  const mitteilungen = el("div", { class: "karte" }, el("h2", null, "Mitteilungen"));
  if (mitteilungenAn()) {
    const bestaetigt = z.stand?.d?.includes(z.kennung.slice(0, 6));
    mitteilungen.append(el("p", null, bestaetigt ? "✅ Eingeschaltet auf diesem Gerät. Das bekommst du:"
      : z.angemeldet === z.kennung ? `⏳ Angemeldet. Das System übernimmt es, sobald es läuft (${ZEITEN}). Das bekommst du dann:`
      : "⚠️ Erlaubt, aber das System weiß es noch nicht. Öffne die App noch einmal, wenn du online bist."),
      el("div", { class: "schalter" }, Object.entries(ARTEN).filter(([k]) => !["info", "antwort"].includes(k)).map(([k, name]) => el("label", null, el("span", null, name),
        el("input", { type: "checkbox", role: "switch", checked: !z.aus.includes(k), onchange: (e) => artSchalten(k, e.target.checked) })))),
      el("p", { class: "leise" }, "Zu Aktien in deinem Fokus und zu deinen eigenen Käufen kommt mehr. Beides stellst du bei der Aktie ein."),
      ANDROID ? el("p", { class: "leise" }, SPAM_TIPP) : "",
      el("button", { class: "knopf breit", onclick: (e) => { frage("test"); melde("Test angefordert – schließ die App, dann siehst du die Mitteilung."); e.target.disabled = true; } }, symbol("glocke"), "Testmitteilung schicken"));
  } else {
    mitteilungen.append(...[hinweisMitteilungen() || el("p", { class: "leise" }, "Dieser Browser kann keine Mitteilungen empfangen.")]);
  }
  return el("div", null, mitteilungen,
    el("div", { class: "karte" }, el("h2", null, "System"),
      el("dl", null, el("dt", null, "Zustand"), el("dd", null, systemLaeuft() ? "🟢 läuft" : "💤 schläft gerade"),
        el("dt", null, "Letzter Stand"), el("dd", null, z.stand ? wann(z.stand.t) + " Uhr" : "–"),
        el("dt", null, "Live-Kurse"), el("dd", { id: "strom" }, stromWort()),
        el("dt", null, "Läuft"), el("dd", null, ZEITEN))),
    el("div", { class: "karte einladen" }, el("h2", null, "Freunde einladen"),
      el("p", null, z.konfig?.einladung ? "Schick ihnen diesen Link. Er geht auf iPhone und Android, und der Code steckt schon darin: Sie müssen nichts eintippen."
        : "Schick ihnen den Link zur App. Beim ersten Start brauchen sie denselben Code wie du."),
      el("p", { class: "leise" }, "Jeder hat seinen eigenen Bereich: Fokus, eigene Käufe und Mitteilungen gelten nur auf dem eigenen Handy. Niemand kann bei den anderen etwas ändern. Nur die Kaufsignale sind für alle gleich."),
      z.konfig?.einladung && el("p", { class: "leise" }, "Wer den Link hat, kann alle Signale mitlesen. Schick ihn also nur Leuten, die das dürfen."),
      el("button", { class: "knopf breit", onclick: () => teilen(link) }, symbol("teilen"), "Link zur App teilen")),
    el("div", { class: "karte" }, el("h2", null, "Hilfe"),
      el("details", null, el("summary", null, "Es kommen keine Mitteilungen"), el("p", null, "iPhone: Einstellungen → Mitteilungen → „Signale“ → „Mitteilungen erlauben“ einschalten. Android: Einstellungen → Apps → „Signale“ → Benachrichtigungen erlauben, dasselbe bei „Chrome“. Prüfe auch, ob ein Fokus wie „Nicht stören“ an ist. Danach hier eine Testmitteilung schicken."),
        !HANDY || APPLE ? null : el("p", null, "Kommen sie zu spät: Einstellungen → Apps → „Chrome“ → Akku → „Nicht eingeschränkt“."),
        !mitteilungenAn() && el("button", { class: "knopf breit", onclick: () => geheZu("mitteilungen") }, "Schritt für Schritt einschalten")),
      el("details", null, el("summary", null, "Ich bekomme alles doppelt"), el("p", null, "Dann meldet sich auch noch die ntfy-App. Wenn hier alles klappt, schalte ihre Mitteilungen aus. iPhone: Einstellungen → Mitteilungen → „ntfy“. Android: das Thema in der ntfy-App stummschalten.")),
      el("details", null, el("summary", null, "Woher kommen die Kurse?"), el("p", null, "Direkt live von Yahoo, auch der große Chart. Nur der Chart von TradingView hinkt 15 Minuten hinterher: Für Live-Kurse müsste jede Website einzeln die Börsen bezahlen. Vor einem Kauf immer den Kurs in Trade Republic prüfen.")),
      el("details", null, el("summary", null, "Wie riskant ist das?"), el("p", null, "Sehr. Bei 30- bis 150-fachem Hebel sind die 50 € oft in Minuten weg. Setz nur Geld ein, das du ganz verlieren kannst."))),
    el("button", { class: "knopf breit leise", onclick: abmelden }, "Von diesem Gerät abmelden"),
    el("p", { class: "leise mitte" }, `Version ${z.konfig?.version || "–"}`));
}

function ansichtInstallieren() {
  const schritt = (nr, zeichen, text) => el("li", null, el("span", { class: "zeichen" }, symbol(zeichen)), el("p", null, text));
  const weiter = el("button", { class: "knopf breit leise", onclick: async () => {
    const s = !z.schluessel && LINKCODE && (await ausLink());
    if (s) starten(s, true);
    else geheZu(z.schluessel ? "start" : "code");
  } }, "Erst mal nur hier ansehen");
  if (z.installieren) {
    return el("div", { class: "einrichten" }, logo(), el("h1", null, "Hol dir die App"), el("p", null, "Kostenlos, ohne App Store. Dauert nur einen Moment."),
      el("button", { class: "knopf haupt", onclick: () => z.installieren.prompt() }, "App installieren"), weiter);
  }
  const schritte = APPLE ? [
    ["teilen", "Tippe unten rechts auf ••• und dann auf „Teilen“. Siehst du unten schon dieses Zeichen, tippe direkt darauf."],
    ["dazu", "Wähle „Zum Home-Bildschirm“. Nicht zu sehen? Wisch das Menü nach oben oder tippe auf „Mehr“."],
    ["haken", "Tippe oben auf „Hinzufügen“. „Als Web-App öffnen“ muss an sein."],
    ["glocke", "Öffne ab jetzt immer das neue Symbol „Signale“ auf deinem Home-Bildschirm."],
  ] : [["punkte", "Öffne das Menü deines Browsers (die drei Punkte)."], ["dazu", "Tippe auf „Zum Startbildschirm hinzufügen“ und dann auf „Installieren“. Steht dort gleich „App installieren“, nimm das."], ["glocke", "Öffne danach das neue Symbol „Signale“."]];
  return el("div", { class: "einrichten" }, logo(), el("h1", null, "Hol dir die App"), el("p", null, "Kostenlos, ohne App Store. Vier kleine Schritte:".replace("Vier", APPLE ? "Vier" : "Drei")),
    FREMD && el("p", { class: "karte warnung" }, `Du bist gerade in einer anderen App. Öffne diese Seite zuerst in ${APPLE ? "Safari" : "Chrome"}, meist über die drei Punkte: Nur dort klappt alles von selbst.`),
    el("ol", { class: "schritte" }, schritte.map(([zeichen, text], i) => schritt(i + 1, zeichen, text))),
    LINKCODE ? el("button", { class: "knopf breit", onclick: codeKopieren }, "Code kopieren, falls die App danach fragt")
      : el("button", { class: "knopf breit", onclick: () => teilen() }, symbol("link"), "Link kopieren oder teilen"), weiter);
}

const codeKopieren = () => navigator.clipboard.writeText(LINKCODE).then(
  () => melde("Kopiert. Tippe in der neuen App auf „Kopierten Code einfügen“."), () => melde("Das Kopieren hat nicht geklappt."));

const logo = () => el("img", { class: "logo", src: "icons/icon-192.png", alt: "", width: 84, height: 84 });

function ansichtCode() {
  const feld = el("input", { type: "text", id: "code", value: z.konfig ? "" : LINKCODE, name: "code", placeholder: "dein geheimer Code", autocapitalize: "none", autocorrect: "off", autocomplete: "off", spellcheck: "false", enterkeyhint: "go", "aria-describedby": "code-hilfe" });
  const fehler = el("p", { class: "fehler", role: "alert" }), knopf = el("button", { class: "knopf haupt", type: "submit" }, "Weiter");
  const absenden = async (e) => {
    e.preventDefault();
    if (!feld.value.trim()) return feld.focus();
    knopf.disabled = true;
    knopf.textContent = "Prüfe …";
    fehler.textContent = "";
    const s = await schluesselPruefen(feld.value).catch(() => null);
    knopf.disabled = false;
    knopf.textContent = "Weiter";
    if (s) return starten(s, true);
    fehler.textContent = z.konfig ? "Der Code stimmt nicht. Achte auf jeden Buchstaben und jede Zahl." : "Keine Verbindung. Bist du online?";
    feld.select();
  };
  const einfuegen = async () => {
    try { feld.value = (await navigator.clipboard.readText()).trim(); } catch { /* nicht erlaubt: dann eben von Hand */ }
    if (feld.value) knopf.click();
    else feld.focus();
  };
  return el("form", { class: "einrichten", onsubmit: absenden }, logo(), el("h1", null, "Willkommen!"),
    el("p", { id: "code-hilfe" }, "Gib einmal deinen Code ein. Das ist der geheime Name deines Themas in der ntfy-App. Du findest ihn dort in der Liste und oben über den Meldungen."),
    el("label", { for: "code" }, "Dein Code"), feld, fehler, knopf,
    navigator.clipboard?.readText && el("button", { class: "knopf breit", type: "button", onclick: einfuegen }, "Kopierten Code einfügen"),
    el("p", { class: "leise" }, "Der Code bleibt auf deinem Handy. Zeig ihn nur Freunden, die mitlesen dürfen."));
}

/** Der Code aus dem Link wird gerade geprüft. */
const ansichtMoment = () => el("div", { class: "einrichten" }, logo(), el("p", { class: "warten", role: "status" }, el("span", { class: "dreher" }), "Einen Moment …"));

function ansichtFertig() {
  const kann = "PushManager" in window, dazu = el("p", { class: "leise", role: "status" });
  return el("div", { class: "einrichten" }, logo(), el("h1", null, "Passt!"),
    el("p", null, kann ? "Noch ein Schritt: Erlaube Mitteilungen, damit Signale sofort auf deinem Handy erscheinen – auch wenn die App zu ist." : "Du kannst jetzt alles lesen. Mitteilungen gehen nur, wenn du die App auf dem Handy installierst."),
    kann && el("button", { class: "knopf haupt", onclick: async (e) => {
      e.currentTarget.replaceChildren(el("span", { class: "dreher" }), "Einen Moment …");
      e.currentTarget.disabled = true;
      dazu.textContent = FRAGE_KOMMT;
      if (APPLE) warte(20000).then(() => { if (z.fragt) dazu.textContent = "Keine Frage zu sehen? Schließ die App ganz und öffne sie neu."; });
      // Solange das Handy noch fragt, bleibt diese Seite stehen. Dauert danach die Anmeldung bei Apple oder Google zu lange,
      // geht es schon mal weiter. Sie läuft im Hintergrund zu Ende. Kam gar keine Frage, zeigt die nächste Seite den Weg.
      await Promise.race([pushEinschalten(), erlaubt().then(() => z.hakt || warte(12000))]);
      if (ort()[0] === "fertig") geheZu((z.hakt && z.hakt !== "dienst") || (ANDROID && mitteilungenAn()) ? "mitteilungen" : "start");
    } }, symbol("glocke"), "Mitteilungen erlauben"),
    el("button", { class: "knopf breit leise", onclick: () => geheZu("start") }, kann ? "Später" : "Los geht’s"), dazu);
}

/** Mitteilungen gehen nicht an: was los ist, was hilft, ein neuer Versuch und ein Prüfbericht zum Weiterschicken. */
function ansichtMitteilungen() {
  const seite = (titel, text, ...rest) => el("div", { class: "einrichten" }, logo(), el("h1", null, titel), el("p", null, text), ...rest);
  const zurApp = (wort, art = "breit leise") => el("button", { class: "knopf " + art, onclick: () => geheZu("start") }, wort);
  if (mitteilungenAn()) {
    return seite("Geschafft!", "Mitteilungen sind an. Signale, Alarme und News kommen jetzt direkt auf dein Handy.",
      ANDROID && el("ol", { class: "schritte" }, el("li", null, el("span", { class: "zeichen" }, symbol("schild")), el("p", null, SPAM_TIPP))), zurApp("Los geht’s", "haupt"));
  }
  if (!("PushManager" in window)) {
    return seite("Mitteilungen", HANDY && !INSTALLIERT ? "Sie gehen nur, wenn du die App auf dem Startbildschirm hast." : "Dieser Browser kann keine Mitteilungen empfangen.",
      HANDY && !INSTALLIERT && el("button", { class: "knopf haupt", onclick: () => geheZu("installieren") }, "Zeig mir, wie"), zurApp("Zur App"));
  }
  const laeuft = z.fragt && !z.still, da = Notification.permission === "granted", aus = Notification.permission === "denied" && !laeuft; // das iPhone meldet auch „denied“, solange seine Frage noch dasteht
  const gleich = laeuft && da && z.hakt !== "dienst"; // eben erst erlaubt, das dauert nur einen Moment
  const text = gleich ? `Erlaubt. ${DIENST} meldet dein Handy gerade an.`
    : da ? `Erlaubt sind sie schon. Nur ${DIENST} hat dein Handy noch nicht angemeldet. Das hilft meistens:`
    : aus ? "Sie sind für diese App ausgeschaltet. So schaltest du sie ein:"
      : z.hakt === "stumm" ? "Dein Handy hat dich nicht gefragt. Das kommt vor. So schaltest du sie selbst ein:" : "Dein Handy fragt dich einmal. Kommt keine Frage, schaltest du sie so ein:";
  const neu = ["haken", "Schließ die App ganz und öffne sie neu. Sie meldet sich dann selbst an."];
  const schritte = gleich ? [] : da ? [
    navigator.brave && ["glocke", "Du benutzt Brave: Such in den Brave-Einstellungen nach „Push“ und erlaube dort die Google-Dienste."],
    ["schild", "Benutzt du ein VPN, einen Werbeblocker oder „Privates DNS“? Schalte das kurz aus."],
    !APPLE && ["dazu", "Lade im Play Store das Update für „Chrome“ (oder für den Browser, mit dem du die App geholt hast)."],
    ["haken", "Starte dein Handy einmal neu und öffne die App wieder."],
  ] : APPLE ? [["punkte", "Öffne die iPhone-Einstellungen und tippe auf „Mitteilungen“."], ["glocke", "Wähle „Signale“ und schalte „Mitteilungen erlauben“ ein."], neu]
    : !HANDY ? [["glocke", "Klick links neben der Adresse auf das Symbol und erlaube „Benachrichtigungen“. Lade die Seite danach neu."]]
      : INSTALLIERT ? [["punkte", "Halte das Symbol „Signale“ auf deinem Startbildschirm gedrückt. Tippe dann auf „App-Info“ oder das ⓘ."], ["glocke", "Tippe auf „Benachrichtigungen“ und schalte sie ein."], neu]
        : [["dazu", "Öffne die App über das Symbol „Signale“ auf deinem Startbildschirm, nicht hier im Browser."], ["glocke", "Kommt auch dort keine Frage: Handy-Einstellungen → Apps → „Signale“ → Benachrichtigungen einschalten. Dasselbe bei „Chrome“."], neu];
  const bericht = pruefbericht(), zettel = el("pre", { class: "bericht" });
  bericht.then((t) => { zettel.textContent = t; });
  return seite("Mitteilungen einschalten", text, el("ol", { class: "schritte" }, schritte.filter(Boolean).map(([zeichen, wort]) => el("li", null, el("span", { class: "zeichen" }, symbol(zeichen)), el("p", null, wort)))),
    aus ? null : laeuft ? el("button", { class: "knopf haupt", disabled: true }, el("span", { class: "dreher" }), "Einen Moment …")
      : el("button", { class: "knopf haupt", onclick: () => pushEinschalten() }, symbol("glocke"), z.hakt || da ? "Noch einmal versuchen" : "Mitteilungen erlauben"),
    zurApp("Zur App"), el("p", { class: "leise" }, "Bis es klappt, lass die ntfy-App an: Dort kommen alle Meldungen weiter an."),
    el("details", { class: "karte" }, el("summary", null, "Es klappt trotzdem nicht"),
      el("p", null, "Schick diesen Prüfbericht an den Freund, der dich eingeladen hat. Darin steht, welches Handy und welchen Browser du hast und was beim Einschalten passiert ist. Dein Code steht nicht darin."), zettel,
      el("button", { class: "knopf breit", onclick: async () => {
        const inhalt = await bericht;
        try {
          if (navigator.share) return await navigator.share({ text: inhalt });
          await navigator.clipboard.writeText(inhalt);
          melde("Prüfbericht kopiert.");
        } catch { /* abgebrochen */ }
      } }, symbol("teilen"), "Prüfbericht teilen")));
}

/** Was das Handy geantwortet hat, ohne Code und ohne Käufe. */
async function pruefbericht() {
  const g = await navigator.userAgentData?.getHighEntropyValues(["platformVersion", "model", "fullVersionList"]).catch(() => null);
  const browser = (g?.fullVersionList || []).filter((b) => !/not.*brand/i.test(b.brand)).map((b) => `${b.brand} ${b.version}`).join(", ");
  return ["Prüfbericht Signale-App", `Version: ${z.konfig?.version || "?"}`, `Handy: ${g ? [g.platform, g.platformVersion, g.model].filter(Boolean).join(" ") : navigator.userAgent}`, browser && `Browser: ${browser}`,
    `Installiert: ${INSTALLIERT ? "ja" : "nein"}`, `Erlaubnis: ${Notification.permission}`, `Hintergrund-Teil: ${z.reg?.active ? "läuft" : "fehlt"}`, `Angemeldet: ${z.abo ? "ja" : "nein"}`, ...z.protokoll].filter(Boolean).join("\n");
}

// ---------------------------------------------------------------- Zeichnen und Navigation
const TABS = { start: ["Signale", "start", ansichtStart], aktien: ["Aktien", "aktien", ansichtAktien], trades: ["Trades", "trades", ansichtTrades], mehr: ["Mehr", "mehr", ansichtMehr] };
const EXTRA = { m: ansichtMeldung, aktie: ansichtAktie, installieren: ansichtInstallieren, code: ansichtCode, moment: ansichtMoment, fertig: ansichtFertig, mitteilungen: ansichtMitteilungen };

function ort() {
  let hash = location.hash.slice(1);
  try { hash = decodeURIComponent(hash); } catch { /* unlesbare Adresse: so nehmen, wie sie ist */ }
  const [name, wert = ""] = hash.split("=", 2);
  if (name === "schein" && z.schluessel) return ["aktie", wert]; // die Aktien-Seite, gleich beim Formular geöffnet (siehe wechsel)
  if (name === "code" && wert) return ["installieren", ""]; // Link mit Code im Safari auf dem iPhone oder in einem Messenger (sonst ist er schon aus der Adresse verschwunden)
  if (!z.schluessel && z.linkPruefen) return ["moment", ""];
  if (!z.schluessel) return [name === "installieren" || (!name && HANDY && !INSTALLIERT) ? "installieren" : "code", ""];
  return TABS[name] || EXTRA[name] ? [name, wert] : ["start", ""];
}

function geheZu(name) {
  if (location.hash === "#" + name) zeichne();
  else location.hash = name;
}

function kopfZeichnen() {
  const [name] = ort(), innen = z.schluessel && !["installieren", "code", "fertig", "mitteilungen"].includes(name);
  document.body.dataset.ort = innen ? "innen" : "einrichten";
  if (!innen) return;
  const offenerStand = z.stand && jetzt() - z.stand.t < 40 * 60, werte = offenerStand && z.stand.i.length ? z.stand.i : MAERKTE;
  $("kopf").replaceChildren(el("div", { class: "kopfzeile" },
    TABS[name] ? el("h1", null, TABS[name][0]) : el("button", { class: "zurueck", onclick: zurueck }, symbol("zurueck"), "Zurück"),
    el("span", { class: "zustand " + (z.verbunden ? "an" : "") }, z.verbunden ? (systemLaeuft() ? "Live" : "Verbunden") : "Offline")),
    TABS[name] ? el("div", { class: "marktzeile" }, el("p", null, offenerStand ? z.stand.l : z.stand ? `Letzter Stand: ${wann(z.stand.t)} Uhr` : "Einen Moment …"),
      el("div", { class: "werte" }, werte.map(([wort, , s]) => el("span", null, wort, " ", pille(s, "klein"))))) : "");
}

function leisteZeichnen() {
  const [name] = ort(), aktiv = name === "aktie" ? "aktien" : name === "m" ? "start" : name;
  $("leiste").replaceChildren(...Object.entries(TABS).map(([k, [wort, zeichen]]) =>
    el("a", { href: "#" + k, "aria-current": k === aktiv ? "page" : null, onclick: () => { if (k === name) scrollTo({ top: 0, behavior: "smooth" }); } }, symbol(zeichen), el("span", null, wort),
      k === "trades" && standFrisch() && z.stand.p.length ? el("i", { class: "zahl" }, String(z.stand.p.length)) : null)));
}

function zeichne() {
  const [name, wert] = ort();
  z.neue = 0;
  $("neues").hidden = true;
  kopfZeichnen();
  leisteZeichnen();
  $("inhalt").replaceChildren((TABS[name]?.[2] || EXTRA[name])(wert));
  $("inhalt").dataset.ort = name;
  chartsZeichnen($("inhalt"));
}

/** Nach neuen Daten auffrischen. Liegt gerade ein Finger auf dem Bildschirm, wartet das einen Moment: Würde genau dann der Knopf darunter
 *  ersetzt, ginge der Tipp verloren. anlass: "tipp" = immer, "stand", "meldungen", "kopf" = nur die Kopfzeile. */
const finger = { bis: 0, wecker: 0 }, faellig = new Set();
const ohneFinger = (tun) => (Date.now() < finger.bis ? setTimeout(ohneFinger, 100, tun) : tun());
function neuZeichnen(anlass) {
  faellig.add(anlass);
  clearTimeout(finger.wecker);
  if (Date.now() < finger.bis) {
    finger.wecker = setTimeout(neuZeichnen, 100, anlass);
    return;
  }
  const alle = faellig.has("tipp") ? ["tipp"] : [...faellig];
  faellig.clear();
  alle.forEach(auffrischen);
}

/** Zeigt die neuen Daten, ohne den Leser zu stören. */
function auffrischen(anlass) {
  const [name] = ort();
  if (!z.schluessel || ["installieren", "code", "fertig"].includes(name) || (name === "mitteilungen" && anlass !== "abo")) return;
  if (anlass === "kopf") return kopfZeichnen();
  if (name === "aktie") {
    kopfZeichnen();
    return z.aktieAuffrischen?.();
  }
  if (name === "m" && anlass !== "tipp" && !(anlass === "meldungen" && $("inhalt").querySelector(".leer"))) return;
  if (name === "start" && anlass === "meldungen" && scrollY > 250) {
    kopfZeichnen();
    $("neues").textContent = "↑ " + (z.neue === 1 ? "1 neue Meldung" : `${z.neue} neue Meldungen`);
    $("neues").hidden = !z.neue;
    return;
  }
  if (name === "start" && anlass === "stand" && scrollY > 250) return kopfZeichnen();
  if (name === "mehr" && document.activeElement?.closest("#inhalt details, #inhalt .schalter")) return kopfZeichnen();
  const offen = [...$("inhalt").querySelectorAll("details")].map((d) => d.open), hoehe = scrollY;
  zeichne();
  $("inhalt").querySelectorAll("details").forEach((d, i) => { d.open = offen[i] || false; });
  if (Math.abs(scrollY - hoehe) > 2) scrollTo(0, hoehe);
}

/** Safari verschluckt einen Sprung, wenn sich im selben Moment der Inhalt ändert. Deshalb kurz nachfassen, bis er sitzt.
 *  Wer selbst scrollt, hat Vorrang (siehe los). */
let sprung = 0;
function springe(ziel) {
  const nr = ++sprung, ende = Date.now() + 1500;
  scrollTo(0, ziel());
  const nachsehen = () => {
    if (nr !== sprung || Date.now() > ende) return;
    const y = ziel();
    if (Math.abs(scrollY - y) > 2 && y <= document.documentElement.scrollHeight - innerHeight) scrollTo(0, y);
    setTimeout(nachsehen, 50);
  };
  setTimeout(nachsehen, 50);
}

/** Etwas direkt unter die Kopfzeile holen, sonst steht es darunter oder unter dem Chart und niemand sieht es. */
const holen = (e) => springe(() => Math.min(scrollY + e.getBoundingClientRect().top - $("kopf").offsetHeight - 12, document.documentElement.scrollHeight - innerHeight));
const zumSchein = (s) => holen(formular(s).element);

let hier = "";
function wechsel() {
  if (/^#code=./.test(location.hash)) return location.reload(); // Link mit Code, während die App schon offen ist
  z.gescrollt[hier] = scrollY;
  const [name, s] = ort();
  z.schritte += 1;
  hier = location.hash;
  if (name !== "aktie") z.aktieAuffrischen = null;
  zeichne();
  if (hier.startsWith("#schein=")) zumSchein(s);
  else springe(() => (TABS[name] ? z.gescrollt[hier] || 0 : 0));
  $("inhalt").classList.remove("auftritt");
  void $("inhalt").offsetWidth;
  $("inhalt").classList.add("auftritt");
  aktieFragen();
}

/** Aktien-Seite: von selbst nachfragen, wenn es noch keine Antwort gibt oder die letzte zu alt ist. */
function aktieFragen() {
  const [name, s] = ort(), f = z.fragen.get("aktie" + s);
  if (name !== "aktie" || !systemLaeuft()) return;
  if (!f || Date.now() - f.t > 90000) frage("aktie", s);
  minutenHolen(s);
}

/** 1-Minuten-Kerzen lädt das System erst, wenn sie jemand sehen will. */
function minutenHolen(s) {
  const f = z.fragen.get(`kerzen${s} 1`);
  if (z.takt === 1 && systemLaeuft() && (!f || ["stumm", "fehler"].includes(f.zustand) || Date.now() - f.t > 60000)) frage("kerzen", s + " 1");
}

function zurueck() {
  if (z.schritte > 1) history.back();
  else location.replace("#start");
}

let wegMit = 0;
function melde(text, ziel = "") {
  const h = $("hinweis");
  h.replaceChildren(ziel ? el("a", { href: ziel, onclick: () => { h.hidden = true; } }, text) : el("span", null, text));
  h.hidden = false;
  clearTimeout(wegMit);
  wegMit = setTimeout(() => { h.hidden = true; }, ziel ? 6000 : 3500);
}

// ---------------------------------------------------------------- Daten annehmen
async function aufnehmen(liste, kennung) {
  let neu = 0, anlass = "meldungen";
  for (const m of liste) {
    if (!m || typeof m.i !== "string" || typeof m.h !== "string" || (m.an && m.an !== z.kennung)) continue;
    if (m.oh?.includes(z.kennung)) continue; // dieses Handy bekommt dazu eine eigene Meldung, passend zu seinem Fokus
    if (m.fr === "kerzen") { // nur für den offenen Chart, gehört nicht in die Meldungen
      const f = z.fragen.get(`kerzen${m.s} 1`);
      if (f) f.zustand = m.c ? "da" : "stumm";
      if (m.c && jetzt() - m.t < 120) z.minuten.set(m.s, m);
      neuZeichnen("fragen");
      continue;
    }
    if (["schein", "kauf", "tipp"].includes(m.fr)) { // gehört ins Formular. Nach einem Neuverbinden kommt dasselbe noch einmal
      if (jetzt() - m.t < 120 && !z.gehoert.has(m.i)) scheinAntwort(m);
      z.gehoert.add(m.i);
      continue;
    }
    const unbekannt = await S.merken({ ...m, x: String(m.x || ""), ...(z.erstesMal && jetzt() - m.t > 900 ? { gelesen: 1 } : {}) });
    if (m.fr) {
      const f = z.fragen.get(m.fr + (m.fr === "aktie" ? m.s : ""));
      if (f && f.zustand !== "da") { Object.assign(f, { zustand: "da", id: m.i, alt: null }); anlass = "fragen"; }
      continue;
    }
    if (unbekannt) neu += 1;
    if (z.frischSeit && m.t > z.frischSeit && !mitteilungenAn()) melde(m.h, "#m=" + m.i);
  }
  if (kennung) await S.setze("letzte", kennung);
  meldungenLaden(neu, anlass);
}

let ladeWecker = null, ladeAnlass = "";
function meldungenLaden(neu = 0, anlass = "meldungen") {
  z.neue += neu;
  if (ladeAnlass !== "fragen") ladeAnlass = anlass;
  ladeWecker ??= setTimeout(async () => { // viele auf einmal: nur einmal zeichnen
    ladeWecker = null;
    anlass = ladeAnlass;
    ladeAnlass = "";
    const alt = new Set(z.meldungen.filter((m) => !m.gelesen).map((m) => m.i));
    z.meldungen = (await S.alle()).filter((m) => m.h);
    for (const m of z.meldungen) if (alt.has(m.i)) m.gelesen = 0; // „neu“ bleibt stehen, solange die App offen ist
    neuZeichnen(anlass);
  }, 60);
}

function standAnnehmen(stand, weg) {
  if (!Array.isArray(stand.w) || (z.stand && stand.t < z.stand.t)) return;
  const schlief = !systemLaeuft();
  if (stand.t === z.stand?.t && z.standKam >= z.geoeffnet) return; // derselbe kam schon auf dem anderen Weg
  z.stand = { i: [], p: [], e: [], g: [0, 0, 0, 0], ...stand, weg };
  z.standKam = Date.now();
  const getippt = z.tippt;
  z.tippt = "";
  S.setze("stand", z.stand);
  stromStarten();
  neuZeichnen(getippt ? "tipp" : "stand");
  if (schlief) aktieFragen();
}

const stromStarten = () => strom.starten([...new Set([...(z.stand?.w || []).map((w) => w.s), ...(z.stand?.i || []).map((i) => i[2]), ...MAERKTE.map((m) => m[2])])]);

async function sichtbar() {
  if (!z.kanal || !z.schluessel || document.hidden) return;
  z.geoeffnet = Date.now();
  navigator.clearAppBadge?.().catch(() => {});
  z.frischSeit = jetzt() - 5;
  stromStarten();
  meldungenLaden();
  hallo().catch(() => {}); // klappt es nicht, dann beim nächsten Öffnen
  setTimeout(() => { if (!systemLaeuft()) neuZeichnen("stand"); }, 5050); // jetzt ist es klar (nochUnklar): Es schläft
  pushNachholen();
  aktieFragen(); // war die App länger zu, fehlen im Chart sonst Kerzen
  try {
    await z.kanal.verbinden();
  } catch {
    z.verbunden = false;
    neuZeichnen("kopf");
  }
}

function versteckt() {
  z.kanal?.trennen();
  strom.beenden();
  S.gelesen(z.meldungen.filter((m) => !m.gelesen).map((m) => m.i));
  for (const m of z.meldungen) m.gelesen = 1;
}

/** Dem System sagen, dass die App offen ist: Es schickt dann sofort einen frischen Stand. Sind Mitteilungen an, ist das
 *  zugleich die Anmeldung. Sie liegt wochenlang bereit, falls das System gerade nicht läuft. */
async function hallo(neu = false) {
  await leitung;
  const { fokus } = z;
  if (!z.abo) return z.kanal.senden("hallo/" + z.kennung, { typ: "hallo", id: z.kennung, fokus });
  const j = z.abo.toJSON();
  await z.kanal.senden("abo/" + z.kennung, { typ: "abo", neu, aus: z.aus, fokus, ...(z.vorher ? { vorher: z.vorher } : {}), abo: { endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth } }, ABO_GUELTIG);
  if (z.angemeldet !== z.kennung) {
    z.angemeldet = z.kennung;
    S.setze("angemeldet", z.kennung);
    neuZeichnen("abo");
  }
}

// ---------------------------------------------------------------- Mitteilungen
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

const DIENST = APPLE ? "Apple" : "Google", FRAGE_KOMMT = APPLE ? "Dein Handy fragt gleich nach. Tippe dann auf „Erlauben“."
  : HANDY ? "Dein Handy fragt gleich nach, manchmal zweimal. Tippe jedes Mal auf „Zulassen“ oder „Erlauben“." : "Dein Browser fragt gleich nach. Tippe dann auf „Zulassen“.";

/** Angemeldet und erlaubt. Schaltet jemand die Mitteilungen später im Handy aus, bleibt die Anmeldung bestehen, nur sieht niemand mehr etwas davon.
 *  Android meldet dann „default“ oder „denied“, das iPhone „denied“. */
const mitteilungenAn = () => Boolean(z.abo) && (APPLE ? Notification.permission !== "denied" : Notification.permission === "granted");

/** Wartet, bis die Frage des Handys beantwortet ist oder feststeht, dass keine Antwort kommt. */
async function erlaubt() {
  while (z.fragt && Notification.permission !== "granted") await warte(300);
}

/** Erlaubt, aber nicht angemeldet: Das Handy hat die Anmeldung verloren, du hast Mitteilungen erst in den Einstellungen erlaubt oder
 *  Apple hat beim ersten Mal nicht geantwortet. Das holt die App beim Öffnen selbst nach (ohne Frage braucht es dafür kein Antippen). */
async function pushNachholen() {
  if (z.abo || z.fragt || !z.konfig || !z.reg?.pushManager || ort()[0] === "fertig" || Notification.permission !== "granted" || Date.now() - (z.nachgeholt || 0) < 60000) return;
  z.nachgeholt = Date.now();
  await pushEinschalten(true);
}

/** Für den Prüfbericht: Wer hat was geantwortet, und nach welcher Zeit? */
function notiere(was, antwort, seit) {
  z.protokoll.push(`${uhr.format(Date.now())} ${was}: ${antwort} (${zahl((Date.now() - seit) / 1000, 1)} s)`);
  z.protokoll.splice(0, z.protokoll.length - 12);
}

// Wichtig: Beim iPhone fragt genau dieser Aufruf nach der Erlaubnis. Er muss ohne Umweg direkt aus dem Antippen heraus kommen, sonst lehnt es ab.
const anmelden = () => z.reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: unb64(z.konfig.vapid) });

/** Android und Computer: erst die Frage, dann die Anmeldung bei Google. Getrennt, damit klar ist, was von beidem hängt. */
async function fragenUndAnmelden() {
  let seit = Date.now();
  if (Notification.permission !== "granted") {
    const wort = await Notification.requestPermission();
    notiere("Frage", wort, seit);
    if (wort !== "granted") throw new DOMException(wort, "NotAllowedError");
    seit = Date.now();
  }
  z.reg ||= await navigator.serviceWorker.ready;
  if (!z.konfig) await z.nachgesehen;
  for (let nr = 1; ; nr += 1) {
    try {
      const abo = await anmelden();
      notiere("Anmeldung", "klappt", seit);
      return abo;
    } catch (e) {
      notiere("Anmeldung", `${e.name}, ${e.message}`, seit);
      if (nr === 3) throw e;
      if (e.name === "InvalidStateError") await (await z.reg.pushManager.getSubscription())?.unsubscribe(); // alte Anmeldung mit anderem Schlüssel
      else await warte(nr * 1500); // bei Google hakt es oft nur kurz
    }
  }
}

/** Kein Versuch dreht sich ewig. Auf Android gibt Chrome die Frage an die installierte App weiter, und wenn die sich nicht meldet, erfährt diese
 *  Seite es nie. Auch Apple und Google antworten manchmal nicht. Dann sagt die App, was hilft, und ein neuer Versuch ist möglich. Kommt die Antwort
 *  doch noch, gilt sie trotzdem. Nach einer Minute ohne Antwort steht die Frage wahrscheinlich noch da: Dann behauptet die App nicht, es kam keine. */
async function aufpassen(versuch) {
  const seit = Date.now();
  let stumm = 0;
  while (z.fragt === versuch && Notification.permission !== "granted") {
    await warte(300);
    if (document.hasFocus()) stumm += 300; // sonst steht die Frage gerade davor
    if (!APPLE && (stumm > 8000 || Date.now() - seit > 60000)) return aufgeben(versuch, stumm > 8000 ? "stumm" : "weg", seit);
  }
  await warte(APPLE ? 45000 : 20000);
  aufgeben(versuch, "dienst", seit);
}

function aufgeben(versuch, grund, seit) {
  if (z.fragt !== versuch) return;
  notiere(grund === "dienst" ? "Anmeldung" : "Frage", "keine Antwort", seit);
  z.hakt = grund;
  z.fragt = null;
  neuZeichnen("abo");
}

function pushEinschalten(still = false) {
  if (z.fragt) { // die Frage steht noch auf dem Bildschirm (das iPhone meldet so lange schon „denied“)
    if (z.still && !still) {
      z.still = false; // jetzt hat jemand getippt und will sehen, was herauskommt
      neuZeichnen("abo");
    }
    return z.fragt;
  }
  if (Notification.permission === "denied") {
    if (!still) geheZu("mitteilungen"); // hier hilft nur noch der Weg über die Einstellungen
    return Promise.resolve();
  }
  if (APPLE && (!z.reg || !z.konfig)) {
    melde("Einen Moment noch – gleich noch einmal tippen.");
    return Promise.resolve();
  }
  const seit = Date.now(), warenAn = mitteilungenAn();
  const fehlschlag = (e) => { notiere("Anmeldung", `${e.name}, ${e.message}`, seit); throw e; };
  const frage = (APPLE ? anmelden().catch(fehlschlag) : fragenUndAnmelden()).then(async (abo) => {
    z.hakt = "";
    if (z.abo?.endpoint === abo.endpoint) { // ein früherer Versuch hat es doch noch geschafft, oder sie waren nur im Handy ausgeschaltet
      if (!still && !warenAn) melde("✅ Mitteilungen sind an.");
      return;
    }
    await aboMerken(abo);
    const laut = !still || !z.still;
    if (laut) melde("✅ Mitteilungen sind an.");
    if (laut) z.reg.showNotification("✅ Mitteilungen sind an", { body: "Ab jetzt kommen Signale, Alarme und News direkt hier an.", icon: "icons/icon-192.png", tag: "einrichtung", data: { url: "./#start" } }).catch(() => {});
    neuZeichnen("abo");
    await hallo(!still || !z.angemeldet).catch(() => melde("Mitteilungen sind erlaubt. Die Anmeldung schicke ich ab, sobald du wieder online bist."));
  }).catch(async (e) => {
    if (z.still || z.fragt !== frage) return; // der Hinweis zum Antippen steht noch da
    if (e.name === "InvalidStateError") { // alte Anmeldung mit anderem Schlüssel
      await (await z.reg.pushManager.getSubscription())?.unsubscribe();
      melde("Bitte noch einmal tippen.");
    } else if (e.name === "NotAllowedError") {
      const lage = Notification.permission;
      z.hakt = APPLE ? "" : lage === "default" ? "weg" : lage === "denied" && Date.now() - seit < 1000 ? "aus" : ""; // so schnell tippt niemand: Das Handy hat gar nicht gefragt
      melde("Mitteilungen wurden nicht erlaubt.");
    } else {
      z.hakt = "dienst";
      melde(`${DIENST} konnte dein Handy nicht anmelden. Bist du online?`);
    }
  }).finally(() => { if (z.fragt === frage) { z.fragt = null; neuZeichnen("abo"); } });
  z.fragt = frage;
  z.still = still;
  aufpassen(frage);
  neuZeichnen("abo");
  return frage;
}

async function aboMerken(abo) {
  const vorher = z.kennung;
  z.abo = abo;
  if (abo) z.kennung = await kennungAus(abo.endpoint);
  else z.kennung ||= "b" + b64(crypto.getRandomValues(new Uint8Array(8))).replace(/[-_]/g, "x");
  if (vorher && vorher !== z.kennung) await S.setze("vorher", (z.vorher = vorher)); // unter der stehen beim System noch die eigenen Käufe
  await S.setze("kennung", z.kennung);
}

async function artSchalten(art, an) {
  z.aus = an ? z.aus.filter((a) => a !== art) : [...z.aus, art];
  await S.setze("aus", z.aus);
  await hallo().catch(() => melde("Keine Verbindung – ich merke es mir und sage es dem System später."));
}

// ---------------------------------------------------------------- Einrichten
async function schluesselPruefen(eingabe) {
  await z.nachgesehen;
  z.konfig ||= await konfigLaden();
  // auch der ganze Link zum Einrichten oder zum Thema ist recht
  const code = eingabe.match(/#code=([\w-]{1,64})/)?.[1] || eingabe.trim().replace(/^(\w+:\/\/)?(www\.)?ntfy\.sh\//i, "").split(/[/?#\s]/)[0];
  for (const c of new Set([code, code.toLowerCase()])) {
    const s = await schluesselAusCode(c);
    if (s.pruefwert !== z.konfig.pruefwert) continue;
    codeMitgeben(c);
    return s;
  }
  return null;
}

/** Adressen der Server und öffentliche Schlüssel. Ohne Netz gelten die zuletzt geladenen. */
async function konfigLaden() {
  try {
    const r = await fetch("konfig.json", { cache: "no-cache", signal: AbortSignal.timeout(6000) });
    if (!r.ok) throw new Error("konfig");
    const konfig = await r.json();
    await S.setze("konfig", konfig);
    return konfig;
  } catch (fehler) {
    const alt = await S.wert("konfig").catch(() => null);
    if (alt) return alt;
    throw fehler;
  }
}

async function starten(schluessel, neu = false) {
  z.schluessel = schluessel;
  if (!z.kennung) await aboMerken(null);
  if (neu) {
    await S.setze("schluessel", schluessel);
    navigator.storage?.persist?.().catch(() => {});
  }
  const letzte = await S.wert("letzte");
  z.erstesMal = !letzte; // beim allerersten Start ist der ganze Verlauf unbekannt, aber nicht „neu“
  z.kanal = z.konfig && new Kanal(z.konfig.server, z.konfig.relays, schluessel, {
    letzte, beiDaten: aufnehmen, beiStand: standAnnehmen, beiVerbindung: (an) => { if (z.verbunden !== an) { z.verbunden = an; neuZeichnen("kopf"); } },
  });
  z.leitungDa();
  await S.aufraeumen();
  z.meldungen = (await S.alle()).filter((m) => m.h);
  // Auf Android kam der Schlüssel schon in Chrome an. Die neue App fragt beim ersten Öffnen trotzdem einmal nach den Mitteilungen, so wie auf dem iPhone
  const erstesOeffnen = INSTALLIERT && z.erstesMal && globalThis.Notification?.permission === "default" && !(await S.wert("begruesst"));
  if (neu || erstesOeffnen) {
    await S.setze("begruesst", true);
    geheZu("fertig");
  } else neuZeichnen("tipp"); // liegt schon ein Finger auf dem Bildschirm, wartet das
  sichtbar();
}

async function abmelden() {
  if (!confirm("App auf diesem Gerät abmelden? Du brauchst dann wieder den Code.")) return;
  if (z.abo) {
    await senden("abo/" + z.kennung, { typ: "ab", id: z.kennung }, ABO_GUELTIG).catch(() => {});
    await z.abo.unsubscribe().catch(() => {});
  }
  versteckt();
  await S.allesLoeschen();
  location.hash = "";
  location.reload();
}

/** Der Link für Freunde. Der Code steckt darin: Er kommt verschlüsselt mit der Konfiguration, und nur eingerichtete Handys können ihn lesen. */
async function einladungsLink() {
  const adresse = location.origin + location.pathname, paket = z.schluessel && z.konfig?.einladung;
  const [code] = (paket && (await auspacken(unb64(paket), z.schluessel.kanal, "einladung"))) || [];
  return code ? `${adresse}#code=${code}` : adresse;
}

async function teilen(link = einladungsLink()) {
  const url = await link;
  try {
    if (navigator.share) return await navigator.share({ title: "Börsen-Signale", url });
    await navigator.clipboard.writeText(url);
    melde("Link kopiert.");
  } catch { /* abgebrochen */ }
}

/** iPhone: Die App auf dem Home-Bildschirm hat einen eigenen, leeren Speicher. Nur die Cookies der Seite gibt Safari ihr beim
 *  Hinzufügen mit (seit iOS 17.2). So kennt sie den Code schon, und niemand muss ihn eintippen. Sie löscht ihn dann gleich. */
function codeMitgeben(code) {
  if (APPLE && !INSTALLIERT) cookie(code, 86400);
}
const cookie = (code, sekunden) => {
  document.cookie = `einrichten=${code}; max-age=${sekunden}; path=${new URL("./", location.href).pathname}; samesite=strict` + (location.protocol === "https:" ? "; secure" : "");
};

/** Die Schlüssel zum Code aus dem Link, null = er stimmt nicht (oder das Netz fehlt). Beim ersten Öffnen ist noch nichts gespeichert,
 *  und direkt nach einem Update fehlt auf dem Server manchmal kurz eine Datei: nicht gleich aufgeben. */
const ausLink = () => (z.ausLink ??= (async () => {
  for (const pause of [1000, 2000, 4000, 8000, 0]) {
    try { return await schluesselPruefen(LINKCODE); } catch { if (pause) await new Promise((r) => setTimeout(r, pause)); }
  }
  return null;
})());

/** Den Code aus dem Link übernehmen. false = er stimmt nicht. */
async function linkUebernehmen(veraltet) {
  const s = await ausLink();
  z.linkPruefen = false;
  if (INSTALLIERT && z.konfig) cookie("", 0); // geprüft, also nicht mehr nötig
  if (z.schluessel && !veraltet) return true; // inzwischen schon auf „Erst mal nur hier ansehen“ getippt
  if (s && (!HANDY || INSTALLIERT)) return starten(s, true).then(() => true);
  z.schluessel = null; // im Browser auf dem Handy: zuerst installieren
  if (s && !APPLE) await S.setze("schluessel", s); // Android: Die installierte App hat denselben Speicher wie der Browser
  zeichne();
  if (!s) melde(z.konfig ? "Der Code in diesem Link gilt nicht mehr. Du brauchst den neuen." : "Keine Verbindung. Bist du online? Dann tippe auf „Weiter“.");
  return Boolean(s);
}

async function los() {
  if (LINKCODE) codeMitgeben(LINKCODE);
  // Sonst bliebe er in der Adresse stehen. In einem Messenger muss er das: „In Chrome öffnen“ nimmt nur die Adresse mit
  if (LINKCODE && (INSTALLIERT || !(APPLE || FREMD))) history.replaceState(null, "", new URL("./", location.href));
  history.scrollRestoration = "manual"; // wohin gescrollt wird, merkt sich die App selbst (wechsel)
  for (const art of ["touchstart", "pointerdown", "wheel", "keydown"]) addEventListener(art, () => { sprung += 1; }, { capture: true, passive: true });
  // Finger drauf: kurz nichts neu zeichnen (siehe neuZeichnen). Nach dem Loslassen kommt gleich der Klick
  for (const [art, ms] of [["pointerdown", 1500], ["pointerup", 400], ["pointercancel", 0], ["click", 0]]) {
    addEventListener(art, () => { finger.bis = Date.now() + ms; }, { capture: true, passive: true });
  }
  addEventListener("hashchange", wechsel);
  addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    z.installieren = e;
    if (ort()[0] === "installieren") zeichne(); // sonst verschwindet der Code, der gerade getippt wird
  });
  document.addEventListener("visibilitychange", () => (document.hidden ? versteckt() : sichtbar()));
  addEventListener("online", () => { strom.beenden(); sichtbar(); }); // anderes Netz: Die alte Leitung merkt oft lange nicht, dass sie tot ist
  $("neues").addEventListener("click", () => { scrollTo({ top: 0 }); zeichne(); });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (ort()[0] !== "code") zeichne(); });
  setInterval(() => {
    if (!z.schluessel || document.hidden) return;
    neuZeichnen("kopf");
    stromZeigen();
    z.kanal?.pruefen();
    if (!z.hakt && !z.nachgeholt) pushNachholen(); // gerade erst in den Einstellungen erlaubt
  }, 30000);
  // In den Einstellungen des Handys erlaubt: Android merkt das erst ein paar Sekunden nach dem Öffnen
  navigator.permissions?.query({ name: "notifications" }).then((p) => p.addEventListener("change", () => { neuZeichnen("abo"); pushNachholen(); }), () => {});
  new BroadcastChannel("signale").onmessage = (e) => {
    if (e.data?.typ === "neu") meldungenLaden(1);
    if (e.data?.typ === "oeffnen") location.hash = new URL(e.data.url, location.href).hash || "#start";
  };
  hier = location.hash;

  const [schluessel, stand, aus, kennung, vorher, angemeldet, takt, fokus, einsatz, scheine, konfig] = await Promise.all(
    ["schluessel", "stand", "aus", "kennung", "vorher", "angemeldet", "takt", "fokus", "einsatz", "scheine", "konfig"].map((n) => S.wert(n).catch(() => null)));
  Object.assign(z, { stand: stand || null, aus: aus || [], kennung: kennung || "", vorher: vorher || "", angemeldet: angemeldet || "", takt: takt || 5,
    fokus: fokus || z.fokus, einsatz: einsatz || z.einsatz, scheine: scheine || {}, konfig });
  if (schluessel) z.schluessel = schluessel; // sofort den letzten Stand zeigen
  else z.linkPruefen = Boolean(LINKCODE) && (!HANDY || INSTALLIERT);
  z.meldungen = schluessel ? (await S.alle()).filter((m) => m.h) : [];
  zeichne();
  // Die Leitung steht sofort, mit den zuletzt geladenen Adressen. Ob sich daran etwas geändert hat, sieht die App nebenher nach (auch wenn GitHub trödelt)
  z.nachgesehen = konfigLaden().then((k) => { z.konfig = k; }, () => {}); // offline: mit dem gespeicherten Schlüssel weiter
  if (z.linkPruefen) ausLink(); // rechnet schon, während der Rest lädt

  if ("serviceWorker" in navigator) {
    const schonDa = Boolean(navigator.serviceWorker.controller), beginn = Date.now();
    navigator.serviceWorker.addEventListener("controllerchange", () => { if (schonDa && Date.now() - beginn < 20000) location.reload(); });
    navigator.serviceWorker.register("sw.js", { updateViaCache: "none" }).catch(() => {});
    z.reg = await Promise.race([navigator.serviceWorker.ready, new Promise((r) => setTimeout(r, 5000))]);
    navigator.serviceWorker.ready.then((r) => { z.reg = r; });
  }
  if (!z.konfig || LINKCODE) await z.nachgesehen;
  await aboMerken((await z.reg?.pushManager?.getSubscription().catch(() => null)) || null);
  const veraltet = () => Boolean(schluessel && z.konfig && z.konfig.pruefwert !== schluessel.pruefwert);
  if (LINKCODE && (!z.schluessel || veraltet()) && (await linkUebernehmen(veraltet()))) return;
  if (!schluessel) return;
  if (!veraltet()) await starten(schluessel);
  await z.nachgesehen;
  if (veraltet()) { // der Code wurde geändert
    versteckt();
    z.schluessel = null;
    zeichne();
    return melde("Der Code wurde geändert. Bitte gib den neuen ein.");
  }
  if (z.kanal && z.konfig) z.kanal.relays = z.konfig.relays;
}

los();
