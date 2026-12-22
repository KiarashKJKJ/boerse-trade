// Börsen-Signale: die App. Zeigt Meldungen, Kerzen-Charts, Live-Kurse und offene Trades,
// nimmt Push-Mitteilungen an und stellt dem System Fragen.
import { el, mitEmoji, sicherer, symbol, textbild } from "./ansicht.js";
import { anteil, chartsZeichnen, entpacke, kerzenChart, kerzenTabelle, kurslinie, prozent, zahl } from "./chart.js";
import { Kanal } from "./kanal.js";
import { b64, kennungAus, schluesselAusCode, unb64 } from "./krypto.js";
import { LiveKurse } from "./kurse.js";

const $ = (id) => document.getElementById(id);
const S = globalThis.Speicher;
const APPLE = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const INSTALLIERT = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const HANDY = APPLE || /Android/.test(navigator.userAgent);
const NYSE = new Set(["ORCL", "LLY", "JPM", "DIS"]);
const MAERKTE = [["Nasdaq 100", null, "QQQ"], ["S&P 500", null, "SPY"]]; // ETFs auf die Indizes: kommen auch vor der Börse live
const ZEITEN = "Mo–Fr von 6:30 bis 22:20 Uhr";
const HEBEL = [30, 50, 75, 100, 150];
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
  kauf: "Kaufsignale", verkauf: "Verkaufen", alarm: "Sofort-Alarme", news: "Nachrichten", bald: "Gleich interessant", start: "US-Start",
  markt: "Marktupdates", bericht: "Tagesbericht und Bilanz", info: "Hinweise", antwort: "Antwort",
};

// ---------------------------------------------------------------- Zustand
const z = {
  konfig: null, reg: null, abo: null, schluessel: null, kanal: null, kennung: "", angemeldet: "", aus: [],
  meldungen: [], stand: null, kurse: new Map(), live: new Set(), geaendert: new Set(), fragen: new Map(),
  filter: "alle", anzahl: 25, verbunden: false, gescrollt: {}, neue: 0, schritte: 0, installieren: null, frischSeit: 0, linkPruefen: false, ausLink: null, tippt: "",
  takt: 5, minuten: new Map(), geoeffnet: Date.now(),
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
}

const strom = new LiveKurse((k) => {
  z.kurse.set(k.symbol, k);
  z.geaendert.add(k.symbol);
  z.wecker ??= setTimeout(kurseZeigen, 350);
});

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

/** Den Chart mit dem Live-Kurs weiterlaufen lassen. */
function laufend(chart, s) {
  for (const l of z.live) if (l.e === chart) z.live.delete(l); // derselbe Chart wird beim Auffrischen wieder eingesetzt
  return live(chart, s, (e, k) => { if (k?.live) e.neuerKurs(k.kurs, k.live); });
}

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
        && tippKnopf(`drin ${m.s} ${farbeVon(m) === "runter" ? "SHORT" : "LONG"}`, "✅ Notiert. Tippe hier und stell deinen Hebel ein.", { class: "knopf hoch" }, "✅ Bin drin"),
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

function trade(p) {
  const kopf = el("header", null, el("div", null, el("h2", null, p.n), el("p", { class: "leise" }, `seit ${wann(p.t)} · ${Math.round(p.h)}x`)),
    el("span", { class: `marke ${p.r === "SHORT" ? "runter" : "hoch"}` }, p.r === "SHORT" ? "SHORT" : "LONG"));
  const ergebnis = live(el("p", { class: "ergebnis" }), p.s, (e, k) => {
    const r = rendite(p, k?.kurs ?? p.k), euro = r * (p.b || 50);
    e.replaceChildren(el("b", { class: richtung(r) }, `${r < 0 ? "−" : "+"}${zahl(Math.abs(euro))} €`), el("span", { class: "leise" }, ` ${prozent(r, 0)} · Kurs ${zahl(k?.kurs ?? p.k)} ${p.w}`));
  });
  const zeiger = live(el("i"), p.s, (e, k) => { e.style.left = `${100 * anteil(k?.kurs ?? p.k, p.st, p.z)}%`; });
  const kauf = el("em");
  kauf.style.left = `${100 * anteil(p.e, p.st, p.z)}%`;
  return el("a", { class: "karte trade", href: "#aktie=" + p.s }, kopf, ergebnis,
    el("div", { class: "skala" }, kauf, zeiger),
    el("div", { class: "skala-text" }, el("span", null, "Stop ", el("b", null, zahl(p.st))), el("span", null, "Kauf ", el("b", null, zahl(p.e))), el("span", null, "Ziel ", el("b", null, zahl(p.z)))),
    p.ko ? live(el("p", { class: "leise" }), p.s, (e, k) => {
      const weg = (k?.kurs ?? p.k) / p.ko - 1, durch = p.r === "SHORT" ? weg >= 0 : weg <= 0;
      e.textContent = `Knock-out bei ${zahl(p.ko)} ${p.w} – ` + (durch ? "erreicht, der Schein ist damit wertlos" : `noch ${zahl(Math.abs(weg) * 100, 1)} % entfernt`);
    }) : null);
}

// ---------------------------------------------------------------- Fragen an das System
async function frage(name, arg = "") {
  const vorher = z.fragen.get(name + arg);
  const f = { name, arg, t: Date.now(), zustand: "laeuft", alt: vorher?.zustand === "da" ? vorher : vorher?.alt ?? (name === "aktie" ? gemerkt(arg) : null) };
  z.fragen.set(name + arg, f);
  neuZeichnen("fragen");
  try {
    await z.kanal.senden("frage/" + z.kennung, { typ: "frage", id: z.kennung, name, arg, offen: name !== "test" });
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

// ---------------------------------------------------------------- Fokus und eigene Käufe
const imFokus = (s) => Boolean(z.stand?.sp?.includes(s));
/** Eigene Käufe: die von diesem Handy, dazu die gemeinsamen, die jemand in ntfy angetippt hat. Was Freunde in ihrer App eintragen, gehört nur ihnen. */
function eigene() {
  const alle = standFrisch() ? z.stand.dr || [] : [], meine = alle.filter((x) => x.an && x.an === z.kennung.slice(0, 6));
  return [...meine, ...alle.filter((x) => !x.an && !meine.some((m) => m.s === x.s))];
}
const selbstDrin = (s) => eigene().find((x) => x.s === s) || null;

/** Derselbe Tipp wie auf die Knöpfe in ntfy („fokus NVDA“, „drin NVDA LONG“). Gleich danach kommt ein frischer Stand. */
async function tippe(befehl, danke) {
  if (!systemLaeuft()) return melde(`Das geht nur, wenn das System läuft: ${ZEITEN}.`);
  z.tippt = befehl;
  neuZeichnen("tipp");
  const fertig = () => { if (z.tippt === befehl) { z.tippt = ""; neuZeichnen("tipp"); } };
  try {
    await z.kanal.senden("tipp/" + z.kennung, { typ: "frage", id: z.kennung, name: "tipp", arg: befehl, offen: true });
    const [was, s] = befehl.split(" ");
    melde(danke, was === "drin" && ort()[0] !== "aktie" ? "#aktie=" + s : "");
    setTimeout(fertig, 12000); // so lange warten die Knöpfe auf den frischen Stand
  } catch {
    fertig();
    melde("Keine Verbindung. Bist du online?");
  }
}

const tippKnopf = (befehl, danke, attribute, ...inhalt) =>
  el("button", { type: "button", disabled: Boolean(z.tippt), ...attribute, onclick: () => tippe(befehl, danke) }, ...inhalt);

const fokusKnopf = (s, name, klasse, an, aus) => tippKnopf(`${imFokus(s) ? "fokus-aus" : "fokus"} ${s}`,
  imFokus(s) ? `${name} ist für alle nicht mehr im Fokus.` : `⭐ ${name} kommt für alle in den Fokus.`, { class: klasse, "aria-pressed": String(imFokus(s)), "aria-label": `${name} im Fokus` }, imFokus(s) ? an : aus);

/** Was du selbst zu einer Aktie sagst: in den Fokus, „Bin drin“, mein Hebel, wieder raus. */
function selbst(s, name) {
  if (!z.stand) return null;
  const p = selbstDrin(s), fokus = fokusKnopf(s, name, "knopf merker", "★ Im Fokus", "☆ In den Fokus");
  const drin = (r, wort) => tippKnopf(`drin ${s} ${r}`, "✅ Notiert. Stell gleich noch deinen Hebel ein.", { class: `knopf ${r === "SHORT" ? "runter" : "hoch"}` }, wort);
  if (!p) return el("div", { class: "knoepfe" }, fokus, ["vor", "offen"].includes(z.stand.ph) && [drin("LONG", "Bin Long"), drin("SHORT", "Bin Short")]);
  return el("section", null, trade(p),
    el("div", { class: "karte" }, el("h2", null, "Welchen Hebel hat dein Schein?"),
      el("div", { class: "hebel" }, HEBEL.map((h) => tippKnopf(`hebel ${s} ${h}`, `Rechnet jetzt mit ${h}x Hebel.`, { class: "knopf", "aria-pressed": String(Math.round(p.h) === h) }, `${h}x`))),
      el("p", { class: "leise" }, "Nur dann stimmen Gewinn und Knock-out-Warnung. Alle 5 Minuten kommt der Stand aufs Handy."),
      el("p", { class: "leise" }, p.an ? "🔒 Nur für dein Handy. In der App deiner Freunde steht es nicht." : "👥 In ntfy eingetragen, deshalb gilt es für alle.")),
    el("div", { class: "knoepfe" }, fokus, tippKnopf(`raus ${s}`, `${name}: beendet.`, { class: "knopf" }, "❌ Bin raus")));
}

/** Die Aktien im Fokus, oben auf der Startseite. */
function fokusReihe() {
  if (!standFrisch()) return null;
  const aktien = (z.stand.sp || []).filter((s) => z.stand.w.some((w) => w.s === s));
  return el("div", { class: "filter fokus" }, aktien.map((s) => el("a", { href: "#aktie=" + s }, `⭐ ${z.stand.w.find((w) => w.s === s).n} `, pille(s))),
    aktien.length < 3 && el("a", { href: "#aktien" }, aktien.length ? "☆ noch eine" : "☆ Fokus wählen"));
}

const selbstGekauft = () => (eigene().length ? el("section", null, el("h3", { class: "tag" }, "Selbst gekauft"), eigene().map(trade)) : null);

// ---------------------------------------------------------------- Ansichten
function hinweisMitteilungen() {
  if (z.abo || !z.schluessel) return null;
  if (!("PushManager" in window)) {
    return HANDY && !INSTALLIERT ? el("a", { class: "karte tipp", href: "#installieren" }, symbol("dazu"), el("div", null, el("b", null, "Als App aufs Handy holen"), el("p", null, "Erst dann kommen die Mitteilungen direkt aufs Handy."))) : null;
  }
  const fast = !z.fragt && Notification.permission === "granted"; // erlaubt, aber Apple oder Google hat die Anmeldung noch nicht bestätigt
  return el("button", { class: "karte tipp", onclick: () => pushEinschalten() }, symbol("glocke"),
    el("div", null, el("b", null, fast ? "Fast geschafft" : "Mitteilungen einschalten"), el("p", null, z.fragt ? "Einen Moment …"
      : fast ? `Erlaubt sind die Mitteilungen schon, nur die Anmeldung bei ${APPLE ? "Apple" : "Google"} fehlt noch. Tippe hier.`
        : Notification.permission === "denied" ? "Sie sind in den Einstellungen deines Handys ausgeschaltet." : "Damit Signale und Alarme sofort auf deinem Handy erscheinen.")));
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
    el("div", { class: "karte liste" }, werte.map((w) => el("div", { class: "zeile" }, fokusKnopf(w.s, w.n, "stern", "★", "☆"),
      el("a", { class: "zu", href: "#aktie=" + w.s }, el("div", { class: "wer" }, el("b", null, w.n), el("small", null, lage(w) || w.s)),
        kurslinie(w.m, w.v >= 0), el("div", { class: "was" }, preis(w.s), pille(w.s)))))),
    el("p", { class: "leise mitte" }, `Kurse ${z.kurse.size ? "live von Yahoo" : "vom System, " + wann(z.stand.t)}. Zum Chart antippen, mit dem Stern kommt eine Aktie in den Fokus (höchstens drei, gilt für alle).`));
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
  if (p && standFrisch()) return trade(p);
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
  const kopf = el("header", { class: "aktie" }), chart = el("div"), check = el("div"), antworten = el("div"), mehr = TRADINGVIEW ? tvAufWunsch(s) : el("div");
  const sonst = { warten: el("div", { class: "karte chartkarte warten", role: "status" }, el("span", { class: "dreher" }), "Der Live-Chart kommt …") };
  z.aktieAuffrischen = () => { // direkt geöffnet kommen Name und Kurs erst mit dem Stand
    const alt = !systemLaeuft() && !z.fragen.has("aktie" + s) && gemerkt(s);
    if (alt) z.fragen.set("aktie" + s, alt);
    const name = z.stand?.w.find((x) => x.s === s)?.n || z.meldungen.find((m) => m.s === s)?.c?.n || s;
    kopf.replaceChildren(el("div", null, el("h1", null, name), el("p", { class: "leise" }, s)), el("div", { class: "was" }, preis(s, "preis gross"), pille(s)));
    const oben = chartKarte(s, sonst);
    if (chart.firstChild !== oben) chart.replaceChildren(oben || ""); // sonst reißt ein frischer Stand den Finger vom Chart
    chartsZeichnen(chart);
    mehr.hidden = !oben || oben === sonst.tv;
    check.replaceChildren(...[selbst(s, name), pruefung(s)].filter(Boolean));
    const f = z.fragen.get("aktie" + s);
    antworten.replaceChildren(...[oben !== sonst.warten && antwort(f, { gross: true }), (!f || f.zustand !== "laeuft") && el("button", { class: "knopf breit", onclick: () => frage("aktie", s) }, symbol("lupe"), f ? "Noch einmal prüfen" : `Was sagt das System zu ${name}?`)].filter(Boolean));
  };
  z.aktieAuffrischen();
  setTimeout(() => z.aktieAuffrischen?.(), 5100); // meldet sich das System nicht, dann doch TradingView
  const dazu = z.meldungen.filter((m) => m.s === s && m.a !== "antwort").slice(0, 8);
  return el("article", { class: "ganz" },
    kopf, chart, check, antworten,
    dazu.length ? el("section", null, el("h3", { class: "tag" }, "Meldungen dazu"), dazu.map(karte)) : null, mehr);
}

const leererStand = () => el("div", { class: "leer" }, el("p", null, z.verbunden ? "Warte auf das System …" : "Verbinde …"), el("p", { class: "leise" }, `Es läuft ${ZEITEN}. Danach siehst du hier den letzten Stand.`));

const GRUND = { ziel: "Ziel erreicht", stop: "Stop", knockout: "Knock-out", zeit: "Zeit um", schluss: "Börsenschluss", signal: "Signal gedreht" };
function ansichtTrades() {
  if (!z.stand) return leererStand();
  const [anzahl, quote, summe, ko] = z.stand.g, vz = (x) => `${x < 0 ? "−" : x > 0 ? "+" : "±"}${zahl(Math.abs(x), 0)} €`;
  const feld = (name, wert) => el("div", null, el("b", null, wert), el("span", null, name));
  return el("div", null, selbstGekauft(),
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
  const mitteilungen = el("div", { class: "karte" }, el("h2", null, "Mitteilungen"));
  if (z.abo) {
    const bestaetigt = z.stand?.d?.includes(z.kennung.slice(0, 6));
    mitteilungen.append(el("p", null, bestaetigt ? "✅ Eingeschaltet auf diesem Gerät. Das bekommst du:"
      : z.angemeldet === z.kennung ? `⏳ Angemeldet. Das System übernimmt es, sobald es läuft (${ZEITEN}). Das bekommst du dann:`
      : "⚠️ Erlaubt, aber das System weiß es noch nicht. Öffne die App noch einmal, wenn du online bist."),
      el("div", { class: "schalter" }, Object.entries(ARTEN).filter(([k]) => !["info", "antwort"].includes(k)).map(([k, name]) => el("label", null, el("span", null, name),
        el("input", { type: "checkbox", role: "switch", checked: !z.aus.includes(k), onchange: (e) => artSchalten(k, e.target.checked) })))),
      el("button", { class: "knopf breit", onclick: (e) => { frage("test"); melde("Test angefordert – schließ die App, dann siehst du die Mitteilung."); e.target.disabled = true; } }, symbol("glocke"), "Testmitteilung schicken"));
  } else {
    mitteilungen.append(...[hinweisMitteilungen() || el("p", { class: "leise" }, "Dieser Browser kann keine Mitteilungen empfangen.")]);
  }
  return el("div", null, mitteilungen,
    el("div", { class: "karte" }, el("h2", null, "System"),
      el("dl", null, el("dt", null, "Zustand"), el("dd", null, systemLaeuft() ? "🟢 läuft" : "💤 schläft gerade"),
        el("dt", null, "Letzter Stand"), el("dd", null, z.stand ? wann(z.stand.t) + " Uhr" : "–"),
        el("dt", null, "Live-Kurse"), el("dd", null, z.kurse.size ? "🟢 verbunden" : "gerade keine"),
        el("dt", null, "Läuft"), el("dd", null, ZEITEN))),
    el("div", { class: "karte einladen" }, el("h2", null, "Freunde einladen"), el("p", null, "Schick ihnen den Link zur App. Beim ersten Start brauchen sie denselben Code wie du."),
      el("p", { class: "leise" }, "Ihr lest dieselben Meldungen. Was du unter „Bin Long“ oder „Bin Short“ einträgst und welche Mitteilungen du willst, gilt nur für dein Handy. Nur der Fokus gilt für alle."),
      el("button", { class: "knopf breit", onclick: teilen }, symbol("teilen"), "Link zur App teilen")),
    el("div", { class: "karte" }, el("h2", null, "Hilfe"),
      el("details", null, el("summary", null, "Es kommen keine Mitteilungen"), el("p", null, "iPhone: Einstellungen → Mitteilungen → „Signale“ → „Mitteilungen erlauben“ einschalten. Prüfe auch, ob ein Fokus wie „Nicht stören“ an ist. Danach hier eine Testmitteilung schicken.")),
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
  ] : [["mehr", "Öffne das Menü deines Browsers (die drei Punkte)."], ["dazu", "Tippe auf „App installieren“ oder „Zum Startbildschirm hinzufügen“."], ["glocke", "Öffne danach das neue Symbol „Signale“."]];
  return el("div", { class: "einrichten" }, logo(), el("h1", null, "Hol dir die App"), el("p", null, "Kostenlos, ohne App Store. Vier kleine Schritte:".replace("Vier", APPLE ? "Vier" : "Drei")),
    el("ol", { class: "schritte" }, schritte.map(([zeichen, text], i) => schritt(i + 1, zeichen, text))),
    APPLE && !/Safari/.test(navigator.userAgent) && el("p", { class: "karte warnung" }, "Du bist gerade in einer anderen App. Öffne den Link am besten in Safari."),
    LINKCODE ? el("button", { class: "knopf breit", onclick: codeKopieren }, "Code kopieren, falls die App danach fragt")
      : el("button", { class: "knopf breit", onclick: teilen }, symbol("link"), "Link kopieren oder teilen"), weiter);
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
  const kann = "PushManager" in window;
  return el("div", { class: "einrichten" }, logo(), el("h1", null, "Passt!"),
    el("p", null, kann ? "Noch ein Schritt: Erlaube Mitteilungen, damit Signale sofort auf deinem Handy erscheinen – auch wenn die App zu ist." : "Du kannst jetzt alles lesen. Mitteilungen gehen nur, wenn du die App auf dem Handy installierst."),
    kann && el("button", { class: "knopf haupt", onclick: async (e) => {
      e.currentTarget.replaceChildren(el("span", { class: "dreher" }), "Einen Moment …");
      e.currentTarget.disabled = true;
      // Solange das Handy noch fragt, bleibt diese Seite stehen. Dauert danach die Anmeldung bei Apple oder Google zu lange,
      // geht es schon mal weiter. Sie läuft im Hintergrund zu Ende.
      await Promise.race([pushEinschalten(), erlaubt().then(() => warte(12000))]);
      if (ort()[0] === "fertig") geheZu("start");
    } }, symbol("glocke"), "Mitteilungen erlauben"),
    el("button", { class: "knopf breit leise", onclick: () => geheZu("start") }, kann ? "Später" : "Los geht’s"));
}

// ---------------------------------------------------------------- Zeichnen und Navigation
const TABS = { start: ["Signale", "start", ansichtStart], aktien: ["Aktien", "aktien", ansichtAktien], trades: ["Trades", "trades", ansichtTrades], mehr: ["Mehr", "mehr", ansichtMehr] };
const EXTRA = { m: ansichtMeldung, aktie: ansichtAktie, installieren: ansichtInstallieren, code: ansichtCode, moment: ansichtMoment, fertig: ansichtFertig };

function ort() {
  let hash = location.hash.slice(1);
  try { hash = decodeURIComponent(hash); } catch { /* unlesbare Adresse: so nehmen, wie sie ist */ }
  const [name, wert = ""] = hash.split("=", 2);
  if (name === "code" && wert) return ["installieren", ""]; // Link mit Code im Safari auf dem iPhone (sonst ist er schon aus der Adresse verschwunden)
  if (!z.schluessel && z.linkPruefen) return ["moment", ""];
  if (!z.schluessel) return [name === "installieren" || (!name && HANDY && !INSTALLIERT) ? "installieren" : "code", ""];
  return TABS[name] || EXTRA[name] ? [name, wert] : ["start", ""];
}

function geheZu(name) {
  if (location.hash === "#" + name) zeichne();
  else location.hash = name;
}

function kopfZeichnen() {
  const [name] = ort(), innen = z.schluessel && !["installieren", "code", "fertig"].includes(name);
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

/** Nach neuen Daten auffrischen, ohne den Leser zu stören. */
function neuZeichnen(anlass) {
  const [name] = ort();
  if (!z.schluessel || ["installieren", "code", "fertig"].includes(name)) return;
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
function springe(y) {
  const nr = ++sprung, ende = Date.now() + 1500;
  scrollTo(0, y);
  const nachsehen = () => {
    if (nr !== sprung || Date.now() > ende) return;
    if (Math.abs(scrollY - y) > 2 && y <= document.documentElement.scrollHeight - innerHeight) scrollTo(0, y);
    setTimeout(nachsehen, 50);
  };
  setTimeout(nachsehen, 50);
}

let hier = "";
function wechsel() {
  if (/^#code=./.test(location.hash)) return location.reload(); // Link mit Code, während die App schon offen ist
  z.gescrollt[hier] = scrollY;
  const [name] = ort();
  z.schritte += 1;
  hier = location.hash;
  if (name !== "aktie") z.aktieAuffrischen = null;
  zeichne();
  springe(TABS[name] ? z.gescrollt[hier] || 0 : 0);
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
    if (m.fr === "kerzen") { // nur für den offenen Chart, gehört nicht in die Meldungen
      const f = z.fragen.get(`kerzen${m.s} 1`);
      if (f) f.zustand = m.c ? "da" : "stumm";
      if (m.c && jetzt() - m.t < 120) z.minuten.set(m.s, m);
      neuZeichnen("fragen");
      continue;
    }
    if (m.fr === "tipp") { // das Wichtigste zum eigenen Kauf, z. B. „Die US-Börse ist zu“
      if (jetzt() - m.t < 60) melde(m.h);
      continue;
    }
    const unbekannt = await S.merken({ ...m, x: String(m.x || ""), ...(z.erstesMal && jetzt() - m.t > 900 ? { gelesen: 1 } : {}) });
    if (m.fr) {
      const f = z.fragen.get(m.fr + (m.fr === "aktie" ? m.s : ""));
      if (f && f.zustand !== "da") { Object.assign(f, { zustand: "da", id: m.i, alt: null }); anlass = "fragen"; }
      continue;
    }
    if (unbekannt) neu += 1;
    if (z.frischSeit && m.t > z.frischSeit && !z.abo) melde(m.h, "#m=" + m.i);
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

function standAnnehmen(stand) {
  if (!Array.isArray(stand.w) || (z.stand && stand.t < z.stand.t)) return;
  const schlief = !systemLaeuft();
  z.stand = { i: [], p: [], e: [], g: [0, 0, 0, 0], ...stand };
  const getippt = z.tippt;
  z.tippt = "";
  S.setze("stand", z.stand);
  stromStarten();
  neuZeichnen(getippt ? "tipp" : "stand");
  if (schlief) aktieFragen();
}

const stromStarten = () => strom.starten([...new Set([...(z.stand?.w || []).map((w) => w.s), ...(z.stand?.i || []).map((i) => i[2]), ...MAERKTE.map((m) => m[2])])]);

async function sichtbar() {
  if (!z.schluessel || document.hidden) return;
  z.geoeffnet = Date.now();
  navigator.clearAppBadge?.().catch(() => {});
  z.frischSeit = jetzt() - 5;
  stromStarten();
  meldungenLaden();
  hallo().catch(() => {}); // klappt es nicht, dann beim nächsten Öffnen
  pushNachholen();
  aktieFragen(); // war die App länger zu, fehlen im Chart sonst Kerzen
  try {
    await z.kanal.verbinden();
  } catch {
    z.verbunden = false;
    kopfZeichnen();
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
  if (!z.abo) return z.kanal.senden("hallo/" + z.kennung, { typ: "hallo", id: z.kennung });
  const j = z.abo.toJSON();
  await z.kanal.senden("abo/" + z.kennung, { typ: "abo", neu, aus: z.aus, ...(z.vorher ? { vorher: z.vorher } : {}), abo: { endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth } }, ABO_GUELTIG);
  if (z.angemeldet !== z.kennung) {
    z.angemeldet = z.kennung;
    S.setze("angemeldet", z.kennung);
    neuZeichnen("abo");
  }
}

// ---------------------------------------------------------------- Mitteilungen
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

/** Wartet, bis die Frage des Handys beantwortet ist. */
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

// Wichtig: subscribe() muss ohne Umweg direkt aus dem Antippen heraus aufgerufen werden, sonst lehnt das iPhone ab.
function pushEinschalten(still = false) {
  if (z.fragt) return z.fragt; // die Frage steht noch auf dem Bildschirm (das iPhone meldet so lange schon „denied“)
  if (Notification.permission === "denied") {
    melde(APPLE ? "iPhone-Einstellungen → Mitteilungen → „Signale“ → erlauben" : "Erlaube Mitteilungen in den Einstellungen deines Browsers.");
    return Promise.resolve();
  }
  if (!z.reg || !z.konfig) {
    melde("Einen Moment noch – gleich noch einmal tippen.");
    return Promise.resolve();
  }
  const fertig = () => { if (z.fragt === frage) { z.fragt = null; neuZeichnen("abo"); } };
  const frage = z.reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: unb64(z.konfig.vapid) }).then(async (abo) => {
    await aboMerken(abo);
    if (!still) melde("✅ Mitteilungen sind an.");
    if (!still) z.reg.showNotification("✅ Mitteilungen sind an", { body: "Ab jetzt kommen Signale, Alarme und News direkt hier an.", icon: "icons/icon-192.png", tag: "einrichtung", data: { url: "./#start" } }).catch(() => {});
    neuZeichnen("abo");
    await hallo(!still || !z.angemeldet).catch(() => melde("Mitteilungen sind erlaubt. Die Anmeldung schicke ich ab, sobald du wieder online bist."));
  }).catch(async (e) => {
    if (still) return; // der Hinweis zum Antippen steht noch da
    if (e.name === "InvalidStateError") { // alte Anmeldung mit anderem Schlüssel
      await (await z.reg.pushManager.getSubscription())?.unsubscribe();
      melde("Bitte noch einmal tippen.");
    } else melde(e.name === "NotAllowedError" ? "Mitteilungen wurden nicht erlaubt." : `Das hat nicht geklappt (${e.name}). Bist du online?`);
  }).finally(fertig);
  z.fragt = frage;
  erlaubt().then(() => warte(45000)).then(fertig); // keine Antwort von Apple oder Google: Dann geht es mit neuem Antippen weiter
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
    letzte, beiDaten: aufnehmen, beiStand: standAnnehmen, beiVerbindung: (an) => { if (z.verbunden !== an) { z.verbunden = an; kopfZeichnen(); } },
  });
  await S.aufraeumen();
  z.meldungen = (await S.alle()).filter((m) => m.h);
  if (neu) geheZu("fertig");
  else zeichne();
  sichtbar();
}

async function abmelden() {
  if (!confirm("App auf diesem Gerät abmelden? Du brauchst dann wieder den Code.")) return;
  if (z.abo) {
    await z.kanal.senden("abo/" + z.kennung, { typ: "ab", id: z.kennung }, ABO_GUELTIG).catch(() => {});
    await z.abo.unsubscribe().catch(() => {});
  }
  versteckt();
  await S.allesLoeschen();
  location.hash = "";
  location.reload();
}

async function teilen() {
  const url = location.origin + location.pathname;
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

/** Die Schlüssel zum Code aus dem Link, null = er stimmt nicht (oder das Netz fehlt). */
const ausLink = () => (z.ausLink ??= schluesselPruefen(LINKCODE).catch(() => null));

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
  if (!s && z.konfig) melde("Der Code in diesem Link gilt nicht mehr. Du brauchst den neuen.");
  return Boolean(s);
}

async function los() {
  if (LINKCODE) codeMitgeben(LINKCODE);
  if (LINKCODE && (!APPLE || INSTALLIERT)) history.replaceState(null, "", new URL("./", location.href)); // sonst bliebe er in der Adresse stehen
  history.scrollRestoration = "manual"; // wohin gescrollt wird, merkt sich die App selbst (wechsel)
  for (const art of ["touchstart", "wheel", "keydown"]) addEventListener(art, () => { sprung += 1; }, { passive: true });
  addEventListener("hashchange", wechsel);
  addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    z.installieren = e;
    if (ort()[0] === "installieren") zeichne(); // sonst verschwindet der Code, der gerade getippt wird
  });
  document.addEventListener("visibilitychange", () => (document.hidden ? versteckt() : sichtbar()));
  addEventListener("online", sichtbar);
  $("neues").addEventListener("click", () => { scrollTo({ top: 0 }); zeichne(); });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (ort()[0] !== "code") zeichne(); });
  setInterval(() => {
    if (!z.schluessel || document.hidden) return;
    kopfZeichnen();
    z.kanal?.pruefen();
  }, 30000);
  new BroadcastChannel("signale").onmessage = (e) => {
    if (e.data?.typ === "neu") meldungenLaden(1);
    if (e.data?.typ === "oeffnen") location.hash = new URL(e.data.url, location.href).hash || "#start";
  };
  hier = location.hash;

  const [schluessel, stand, aus, kennung, vorher, angemeldet, takt] = await Promise.all(["schluessel", "stand", "aus", "kennung", "vorher", "angemeldet", "takt"].map((n) => S.wert(n).catch(() => null)));
  Object.assign(z, { stand: stand || null, aus: aus || [], kennung: kennung || "", vorher: vorher || "", angemeldet: angemeldet || "", takt: takt || 5 });
  if (schluessel) z.schluessel = schluessel; // sofort den letzten Stand zeigen
  else z.linkPruefen = Boolean(LINKCODE) && (!HANDY || INSTALLIERT);
  z.meldungen = schluessel ? (await S.alle()).filter((m) => m.h) : [];
  zeichne();
  if (z.linkPruefen) ausLink(); // rechnet schon, während der Rest lädt

  if ("serviceWorker" in navigator) {
    const schonDa = Boolean(navigator.serviceWorker.controller), beginn = Date.now();
    navigator.serviceWorker.addEventListener("controllerchange", () => { if (schonDa && Date.now() - beginn < 20000) location.reload(); });
    navigator.serviceWorker.register("sw.js", { updateViaCache: "none" }).catch(() => {});
    z.reg = await Promise.race([navigator.serviceWorker.ready, new Promise((r) => setTimeout(r, 5000))]);
    navigator.serviceWorker.ready.then((r) => { z.reg = r; });
  }
  try { z.konfig = await konfigLaden(); } catch { /* offline: mit dem gespeicherten Schlüssel weiter */ }
  await aboMerken((await z.reg?.pushManager?.getSubscription().catch(() => null)) || null);
  const veraltet = schluessel && z.konfig && z.konfig.pruefwert !== schluessel.pruefwert;
  if (LINKCODE && (!z.schluessel || veraltet) && (await linkUebernehmen(veraltet))) return;
  if (!schluessel) return;
  if (veraltet) { // der Code wurde geändert
    z.schluessel = null;
    zeichne();
    return melde("Der Code wurde geändert. Bitte gib den neuen ein.");
  }
  await starten(schluessel);
}

los();
