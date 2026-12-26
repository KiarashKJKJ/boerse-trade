// Börsen-Signale: die App. Zeigt Meldungen, Kerzen-Charts, Live-Kurse und offene Trades,
// nimmt Push-Mitteilungen an und stellt dem System Fragen.
import { aufDeutsch, el, schlicht, sicherer, symbol, textbild, ueberschrift, zeichenBild } from "./ansicht.js";
import { anteil, chartsZeichnen, entpacke, kerzenChart, kerzenTabelle, kurslinie, prozent, zahl } from "./chart.js";
import { frueher } from "./frueher.js";
import { Frageblatt } from "./frageblatt.js";
import { abwaegen, Halten, sitzung } from "./halten.js";
import { Handel } from "./handel.js";
import { Boersenstart } from "./boersenstart.js";
import { Boersenuhr } from "./boersenuhr.js";
import { Kalender } from "./kalender.js";
import { Kanal } from "./kanal.js";
import { auspacken, b64, kennungAus, schluesselAusCode, unb64 } from "./krypto.js";
import { LiveKurse } from "./kurse.js";
import { kleinesLicht, Licht, lichterMalen } from "./licht.js";
import { HEBEL, Rechner, rendite } from "./rechner.js";
import { phaseVon, satz, zahlenAbend } from "./satz.js";
import { quittiert, Schein } from "./schein.js";
import { Starts } from "./starts.js";
import { Statistik } from "./statistik.js";
import { Stimmung } from "./stimmung.js";
import { USZahlen } from "./uszahlen.js";
import { STUFEN, waechterKarte, wartetAuf } from "./waechter.js";
import { Warum } from "./warum.js";

const $ = (id) => document.getElementById(id);
const S = globalThis.Speicher;
const APPLE = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const INSTALLIERT = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const ANDROID = !APPLE && /Android/.test(navigator.userAgent), HANDY = APPLE || ANDROID;
// Chrome prüft auf Android jede Mitteilung auf Spam. Neun Warnungen in einer Woche, auf die niemand reagiert, und es entzieht die Erlaubnis.
const SPAM_TIPP = "Steht bei einer Mitteilung „Möglicherweise Spam“? Das ist der Filter von Chrome. Tippe dort auf „Benachrichtigung anzeigen“ und dann auf „Immer zulassen“. Sonst schaltet Chrome sie irgendwann ganz ab.";
// Der Link ging in einem Messenger auf (dort lässt sich nichts installieren) oder auf dem iPhone in Chrome (das gibt der neuen App den Code nicht mit)
const FREMD = APPLE ? !/Safari/.test(navigator.userAgent) || /(?:Cr|Fx|Edgi)OS/i.test(navigator.userAgent) : /; wv\)/.test(navigator.userAgent);
// Die drei Punkte von Safari gibt es seit iOS 27 nicht mehr: „Teilen“ steckt jetzt hinter den drei Strichen. Als iOS-Nummer meldet Safari seit
// iOS 26 immer 18, auf seine eigene Nummer ist Verlass.
const PUNKTE = Number(/Version\/(\d+)/.exec(navigator.userAgent)?.[1]) < 27;
const NYSE = new Set(["ORCL", "LLY", "JPM", "DIS"]);
const MAERKTE = [["S&P", null, "SPY"], ["Nasdaq", null, "QQQ"]]; // ETFs auf die Indizes: kommen auch vor der Börse live
const ZEITEN = "Mo–Fr von 6:30 bis 22:20 Uhr";
const TAKTE = [[1, "1 Min"], [5, "5 Min"], [15, "15 Min"], [60, "1 Std"], [1440, "1 Tag"]]; // so lang ist eine Kerze im großen Chart
const TRADINGVIEW = true;
// Der Code kann im Link mitkommen, dann muss ihn niemand eintippen. Auf dem iPhone reist er mit einem Cookie weiter (codeMitgeben).
const LINKCODE = location.hash.match(/^#code=([\w-]{1,64})$/)?.[1] || (INSTALLIERT && document.cookie.match(/(?:^|; )einrichten=([\w-]{1,64})(?:;|$)/)?.[1]) || "";
const ABO_GUELTIG = 45 * 86400; // Sekunden: so lange liegt die Anmeldung bereit (jedes Öffnen erneuert sie)

const FILTER = {
  alle: ["Alle"], signale: ["Signale", "kauf", "verkauf", "bald"], alarme: ["Alarme", "alarm"], news: ["News", "news", "trump", "wache"],
  markt: ["Markt", "start", "markt", "bericht"],
};
const ARTEN = {
  kauf: "Kaufsignale", verkauf: "Verkaufen", alarm: "Sofort-Alarme", news: "Nachrichten", trump: "Trump-Alarm", wache: "Große Nachrichten nachts und am Wochenende", bald: "Gleich interessant", start: "US-Start und Fokus",
  markt: "Marktupdates", bericht: "Tagesbericht, Bilanz, Vorschau", info: "Hinweise", antwort: "Antwort",
};
const EINZELN = { kauf: "Kaufsignal", verkauf: "Verkaufen", alarm: "Alarm", news: "Nachricht", trump: "Trump-Alarm", wache: "Große Nachricht", bald: "Gleich interessant", start: "US-Start", markt: "Marktupdate", bericht: "Bericht", info: "Hinweis", antwort: "Antwort" };
const istNachricht = (m) => ["news", "trump", "wache"].includes(m.a);
const vonTrump = (m) => m.a === "trump" || (m.a === "wache" && m.h.startsWith("🇺🇸")); // nachts und am Wochenende kommen auch seine Beiträge von der Wache
const FRAGEN = { jetzt: "Stand", news: "News", bilanz: "Bilanz" }; // was der runde Knopf unten rechts beantwortet

// ---------------------------------------------------------------- Zustand
const z = {
  konfig: null, reg: null, abo: null, schluessel: null, kanal: null, kennung: "", angemeldet: "", aus: [],
  meldungen: [], stand: null, kurse: new Map(), live: new Set(), geaendert: new Set(), fragen: new Map(),
  filter: "alle", anzahl: 25, verbunden: false, gescrollt: {}, neue: 0, schritte: 0, installieren: null, frischSeit: 0, linkPruefen: false, ausLink: null, tippt: "",
  takt: 5, minuten: new Map(), spur: new Map(), geoeffnet: Date.now(), standKam: 0, blatt: "",
  // Mitteilungen einschalten: der laufende Versuch (still = ohne Antippen), woran der letzte hing („stumm“, „weg“, „aus“, „dienst“) und was das Handy geantwortet hat
  fragt: null, still: false, hakt: "", protokoll: [],
  // gehört nur diesem Handy: Aktien im Fokus, der letzte Einsatz, ISIN und Herausgeber zu den eigenen Käufen, wie früh der Gewinn-Wächter klingelt
  fokus: { dazu: [], weg: {} }, einsatz: 50, scheine: {}, waechter: "normal", formulare: new Map(), rechner: new Map(), gehoert: new Set(),
};

// ---------------------------------------------------------------- Zeit und Kurse
const berlin = (o) => new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", ...o });
const uhr = berlin({ hour: "2-digit", minute: "2-digit" }), tagName = berlin({ weekday: "long", day: "2-digit", month: "2-digit" });
const tagSchluessel = berlin({ year: "numeric", month: "2-digit", day: "2-digit" }), wochentag = berlin({ weekday: "short" }), kurzerTag = berlin({ weekday: "short", day: "2-digit", month: "2-digit" }), wochentagLang = berlin({ weekday: "long" });
const tag = (t) => tagSchluessel.format(t * 1000);
const jetzt = () => Date.now() / 1000;

function tagWort(t) {
  return tag(t) === tag(jetzt()) ? "Heute" : tag(t) === tag(jetzt() - 86400) ? "Gestern" : tagName.format(t * 1000);
}
const wann = (t) => (tag(t) === tag(jetzt()) ? "" : tagWort(t) + ", ") + uhr.format(t * 1000);
/** „um 19:22“, „gestern um 19:22“, „am Montag, 21.12. um 19:22“ */
const umWann = (t) => ({ Heute: "", Gestern: "gestern " }[tagWort(t)] ?? `am ${tagWort(t)} `) + `um ${uhr.format(t * 1000)}`;
const standFrisch = () => z.stand && jetzt() - z.stand.t < 20 * 60;
const systemLaeuft = () => z.stand && !z.stand.aus && jetzt() - z.stand.t < 7 * 60; // aus: der letzte Stand vor Feierabend
const richtung = (v) => (Math.abs(v) < 0.0005 ? "null" : v > 0 ? "hoch" : "runter");
const waehrung = (s) => (/\.DE$/.test(s) ? "€" : "$");

const VORHANDEL = 19800, NACHHANDEL = 14400; // Sekunden: So lange wird in New York schon vor dem Start und noch nach dem Schluss gehandelt
/** Gehört ein Live-Kurs von dieser Zeit zum selben Handelstag wie der Stand? Dann zählt seine Veränderung ab demselben Schluss, auch wenn das System nachts schläft. */
function selberTag(zeit) {
  const [auf, , zu] = z.stand.bz || [];
  return auf ? (z.stand.t < auf - VORHANDEL ? zeit < auf - VORHANDEL : zeit < zu + NACHHANDEL) : standFrisch();
}

/** Aktueller Kurs: live, wenn da, sonst der letzte Stand des Systems. v = Veränderung (0,01 = 1 %). Yahoos eigene Zahl dazu gilt nachts nur seit Börsenschluss. */
function kursVon(s) {
  const aktie = z.stand?.w.find((w) => w.s === s), index = z.stand?.i.find((i) => i[2] === s), live = z.kurse.get(s);
  const alt = aktie ? { kurs: aktie.k, v: aktie.v } : index ? { kurs: index[3], v: index[1] } : null;
  // Der Stand trägt die Zeit des Absendens, seine Kurse können ein paar Sekunden älter sein: im Zweifel zählt der Live-Kurs
  if (!live || (alt && live.zeit / 1000 < z.stand.t - 15)) return alt;
  const v = alt?.kurs && selberTag(live.zeit / 1000) ? ((1 + alt.v) * live.kurs) / alt.kurs - 1 : (live.prozent || 0) / 100;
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
  if (z.blatt === "frage" && frageblatt.frage) frageblatt.auffrischen(); // Im Satz darf kein anderer Kurs stehen als in der Zeile darunter
  stromZeigen();
}

/** Der Verlauf, seit die App offen ist: alle 15 Sekunden ein Punkt, der letzte ist immer der neueste Kurs. */
function spurMerken({ symbol: s, kurs, zeit }) {
  if (!z.spur.has(s)) z.spur.set(s, []);
  const spur = z.spur.get(s);
  if (spur.length && zeit < spur.at(-1)[0]) return;
  if (spur.length > 1 && zeit - spur.at(-2)[0] < 15000) spur.pop();
  spur.push([zeit, kurs]);
  if (spur.length > 600) spur.shift();
}

const strom = new LiveKurse((k) => {
  z.kurse.set(k.symbol, k);
  spurMerken(k);
  boersenstart.gesehen(k);
  uszahlen.gesehen(k);
  z.geaendert.add(k.symbol);
  z.wecker ??= setTimeout(kurseZeigen, 350);
});

/** Kommen gerade Live-Kurse an? Die Zeile auf „Mehr“ geht mit, auch wenn dort sonst nichts neu gezeichnet wird. */
const stromWort = () => (strom.live ? "verbunden" : "gerade keine");
function stromZeigen() {
  const e = $("strom");
  if (e) e.textContent = stromWort();
}

const pille = (s, klasse = "") => live(el("span"), s, (e, k) => {
  e.className = `pille ${k ? richtung(k.v) : "null"} ${klasse}`;
  e.textContent = k ? prozent(k.v) : "–";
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

/** Gibt es zu dieser Meldung etwas, das seitdem passiert ist? */
const laeuftNach = (m) => m.c && m.s && !["antwort", "verkauf"].includes(m.a) && jetzt() - m.t < 26 * 3600;
const seither = (m, k, basis) => (!k || (!k.live && z.stand.t < m.t) ? null : k.kurs / basis - 1);

function seitdem(m) {
  if (!laeuftNach(m)) return null;
  const basis = ausgangskurs(m);
  return live(el("p", { class: "seitdem" }), m.s, (e, k) => {
    const v = seither(m, k, basis);
    e.replaceChildren(...(v === null ? [] : ["Jetzt ", el("b", null, `${zahl(k.kurs)} ${m.c.w}`), ", ", el("span", { class: richtung(v) }, prozent(v)), ` seit ${m.a === "kauf" ? "dem Signal" : "der Meldung"}`]));
  });
}

/** Das Zeichen vor der Zeile unter der Überschrift: bei Nachrichten, ob sie eher gut oder schlecht sind, sonst die Art. */
function artBild(m, emoji, urteil) {
  if (urteil) return urteil === "gut" ? symbol("hoch", "symbol hoch") : symbol("runter", "symbol runter");
  if (vonTrump(m)) return symbol("sprecher");
  const zahlen = m.a === "alarm" && /([+−])\d/.exec(m.h)?.[1];
  return zahlen ? symbol("blitz", `symbol ${zahlen === "+" ? "hoch" : "runter"}`) : (emoji && zeichenBild(emoji)) || symbol("glocke");
}

/** „Eher gut, Kurs seit 19:36 +0,4 %“, „Trump, eher schlecht, um 15:45“ */
function unterzeile(m, emoji, urteil) {
  const um = uhr.format(m.t * 1000), vorne = (vonTrump(m) ? "Trump, " : "") + (urteil ? `${vonTrump(m) ? "eher" : "Eher"} ${urteil}, ` : ""), e = el("p", { class: "unter" }, artBild(m, emoji, urteil)), text = el("span");
  e.append(text);
  const nurZeit = () => text.replaceChildren(vorne, el("time", null, `${vorne ? "um" : "Um"} ${um}`));
  if (!laeuftNach(m)) return nurZeit(), e;
  const basis = ausgangskurs(m);
  return live(e, m.s, (_, k) => {
    const v = seither(m, k, basis);
    if (v === null) nurZeit();
    else text.replaceChildren(vorne, "Kurs seit ", el("time", null, um), " ", el("span", { class: richtung(v) }, prozent(v)));
  });
}

/** Alle Aktien als Kacheln, eingefärbt nach Veränderung (das Vorzeichen steht immer dabei). */
function kacheln(b) {
  const stufe = (v) => (Math.abs(v) < 0.001 ? 0 : Math.min(4, 1 + Math.floor(Math.abs(v) / 0.0075)));
  const kachel = ([name, v], art) => el("div", { class: `kachel ${art} ${richtung(v)} s${stufe(v)}` }, el("span", null, name), el("b", null, prozent(v)));
  return el("div", { class: "kacheln" }, el("div", null, (b.o || []).map((x) => kachel(x, "index")), (b.w || []).map((x) => kachel(x, ""))));
}

function foto(m) {
  const adresse = sicherer(m.f);
  if (!adresse) return null;
  const bild = el("img", { class: "foto", src: adresse, alt: "", loading: "lazy", referrerpolicy: "no-referrer" });
  bild.addEventListener("error", () => bild.remove());
  return bild;
}

const farbeVon = (m) => (m.a === "kauf" ? (m.h.startsWith("🔴") ? "runter" : "hoch") : "");

/** Eckdaten eines Kaufsignals: „50 € · Short · ca. 75x“ als Zeile, Knock-out, Stop und Ziel als kleine Tabelle. */
function eckdaten(m) {
  if (m.a !== "kauf") return [[], m.x];
  const [oben, ...rest] = m.x.split("\n\n"), teile = oben.split("\n").flatMap((zeile) => zeile.split(" · ")).map((t) => schlicht(t).join("").trim());
  const werte = teile.map((t) => /^(\D+?)\s+([\d.,]+\s*[$€])$/.exec(t)), worte = teile.filter((_, i) => !werte[i]);
  return [[worte.length ? el("p", { class: "leise" }, worte.join(", ")) : null, el("div", { class: "daten" }, werte.filter(Boolean).map(([, name, wert]) => el("span", null, name, el("b", null, wert))))], rest.join("\n\n")];
}

/** Eine unlesbare Meldung zeigt nur ihren Text, statt die ganze Seite mitzureißen. blatt: Sie steht im Blatt und vielleicht zugleich auf der Seite darunter. */
function karte(m, blatt = false) {
  try {
    return karteBauen(m, blatt === true);
  } catch (fehler) {
    console.warn("Meldung nicht darstellbar", m.i, fehler);
    return el("div", { class: "karte meldung" }, el("h2", null, String(m.h)), el("p", null, String(m.x || "")));
  }
}

function karteBauen(m, blatt) {
  const { emoji, titel, urteil } = ueberschrift(m.h), farbe = farbeVon(m);
  let [daten, text] = eckdaten(m);
  if (m.b?.w?.length) text = text.split("\n").filter((t) => !/^(Stark: |Schwach: |S&P 500 |Nasdaq )/.test(t)).join("\n"); // steht in den Kacheln
  if (laeuftNach(m)) text = text.split("\n").filter((t) => !/^Kurs [\d.]+,\d+ /.test(t)).join("\n"); // der Kurs steht schon unter der Überschrift
  const woche = m.d?.w && m.d.k; // Sonntags-Vorschau. In der Kurzfassung aus der Mitteilung fehlen die Termine, dann bleibt es beim Text
  if (woche) text = text.split("\n\n")[0]; // nur das Wichtigste, die Tage zeigt der Streifen darunter
  const grafik = farbe && m.c ? kerzenChart(m.c, { hoehe: 170 }) : woche ? kalender.streifen(m.d.w, m.d.k) : m.b?.w?.length ? kacheln(m.b) : null;
  const licht = !grafik && m.c ? kleinesLicht((blatt ? "b" : "m") + m.i, entpacke(m.c).map((k) => k.zu), (m.c.v ?? 0) >= 0) : null;
  const inhalt = text && !farbe ? textbild(text, { zeilen: grafik || licht ? 2 : 5 }) : null;
  if (woche) inhalt?.classList.add("ausfuehrlich");
  return el("a", { class: `karte meldung ${farbe && `kauf ${farbe}`} ${licht ? "mit-licht" : ""} ${m.gelesen ? "" : "neu"}`, href: "#m=" + m.i },
    el("header", null, el("div", null, el("h2", null, titel), unterzeile(m, emoji, urteil)), m.gelesen ? null : el("span", { class: "punkt-neu" }, el("span", { class: "vorlesen" }, "neu"))),
    daten, inhalt, grafik, !grafik && !licht && foto(m), licht);
}

function ansichtMeldung(kennung) {
  const m = z.meldungen.find((x) => x.i === kennung);
  if (!m) return el("div", { class: "leer" }, el("p", null, "Diese Meldung ist noch unterwegs …"), el("p", { class: "leise" }, "Sie erscheint hier, sobald sie da ist."));
  if (!m.gelesen) { S.gelesen([m.i]); m.gelesen = 1; }
  if (m.d?.w && m.d.k) return ansichtWoche(m);
  if (m.d?.uz && jetzt() < m.d.uz + 5400) return ansichtUSZahlen(m.d.uz, m); // bis anderthalb Stunden nach der Zahl
  if (m.d?.bz && jetzt() < m.d.bz[2]) return ansichtBoersenstart(m); // solange die Börse an diesem Tag noch nicht geschlossen hat
  const { emoji, titel, urteil } = ueberschrift(m.h), [daten, text] = eckdaten(m), link = sicherer(m.l);
  const [haupttext, danach] = frueher(text); // Trump-Alarm: was nach seinen früheren Beiträgen passiert ist
  const bericht = istNachricht(m), englisch = bericht && /„([^“]{12,})“/.exec(m.x)?.[1], waagen = waagenZu(m);
  return el("article", { class: "ganz" },
    el("header", { class: "kopf" }, el("h1", null, titel), el("p", { class: "unter" }, artBild(m, emoji, urteil), `${urteil ? `Eher ${urteil} · ` : ""}${EINZELN[m.a] || "Meldung"} · ${wann(m.t)} Uhr`)),
    seitdem(m), daten.length > 0 && el("div", { class: "karte" }, daten), !bericht && waagen,
    m.c && el("div", { class: "karte" }, !m.s && m.c.n && el("p", { class: "leise" }, m.c.n), laufend(kerzenChart(m.c, { hoehe: 300, fassbar: true }), m.c.s)), // ohne Aktie in der Überschrift: was der Chart zeigt
    m.b?.w?.length && el("div", { class: "karte" }, el("p", { class: "leise" }, m.b.u), kacheln(m.b)),
    haupttext && el("div", { class: "karte" }, textbild(haupttext)), danach,
    foto(m),
    m.k && el("p", { class: "leise" }, "Der ganze Text kommt nach, sobald du online bist."), bericht && waagen,
    el("div", { class: "knoepfe" },
      m.a === "kauf" && !selbstDrin(m.s) && standFrisch() && z.stand.p.some((p) => p.s === m.s)
        && tippKnopf({ class: "knopf hoch" }, () => scheinMerken(m.s, null) || eintragen(m.s, farbeVon(m) === "runter" ? "SHORT" : "LONG", { g: z.einsatz }),
          "✅ Notiert. Tippe hier und trage noch die ISIN ein.", [symbol("haken"), "Bin drin"], "#schein=" + m.s),
      ["kauf", "verkauf", "alarm"].includes(m.a) && handel.knopf(isinFuer(m.s), "Trade Republic"),
      link && el("a", { class: "knopf", href: link, target: "_blank", rel: "noopener noreferrer" }, symbol("link"), vonTrump(m) ? "Beitrag lesen" : "Artikel lesen"),
      englisch && el("a", { class: "knopf", target: "_blank", rel: "noopener noreferrer", href: aufDeutsch(englisch) }, symbol("sprache"), "Auf Deutsch"),
      m.s && el("a", { class: "knopf", href: "#aktie=" + m.s }, symbol("start"), "Live-Chart")),
    handel.frage(),
    m.c && el("details", { class: "karte" }, el("summary", null, "Kerzen als Tabelle"), kerzenTabelle(m.c)));
}

/** Die Sonntags-Vorschau: oben das Wichtigste, dann der Wochenplan mit den Terminen wie im Kalender, darunter Rückblick und Nachrichten.
 *  Der Text der Meldung besteht aus Absätzen, die Zeilen der einzelnen Tage und die Liste der Aktien ersetzt hier die Zeichnung. */
function ansichtWoche(m) {
  const [kurz, ...rest] = m.x.split("\n\n"), tage = kalender.tage(m.d.w, m.d.k), knopf = el("a", { class: "knopf breit", href: `#kalender=${m.d.w}` }, symbol("kalender"), "Zum Kalender");
  const nochDa = rest.filter((absatz) => !/^(?:Mo|Di|Mi|Do|Fr) \d\d\.\d\d\.: /.test(absatz) && !(m.b && absatz.startsWith("📊")));
  const springen = (tag) => { const ziel = $(`tag-${tag}`); if (ziel) holen(ziel); };
  return el("article", { class: "ganz woche" },
    el("header", { class: "kopf" }, el("h1", null, ueberschrift(m.h).titel), el("p", { class: "unter" }, symbol("kalender"), `Vorschau · ${wann(m.t)} Uhr`)),
    el("div", { class: "karte" }, textbild(kurz), kalender.streifen(m.d.w, m.d.k, springen)),
    tage.length ? tage : el("p", { class: "karte leise" }, "In dieser Woche steht kein großer Termin an."), knopf,
    m.b?.w?.length && el("div", { class: "karte" }, el("header", null, el("h2", null, "Letzte Woche"), el("span", { class: "leise" }, m.b.u)), kacheln(m.b)),
    nochDa.map((absatz) => el("div", { class: "karte" }, textbild(absatz))));
}

// ---------------------------------------------------------------- Offene Trades
const euro = (x) => `${x < 0 ? "−" : "+"}${zahl(Math.abs(x))} €`;

function trade(p) {
  const schein = p.an ? z.scheine[p.s] : null, short = p.r === "SHORT", ergebnis = el("b", { class: "ergebnis" }), preis = el("span"), anteilig = el("span"), weit = p.ko ? el("p", { class: "leise" }) : null;
  const fuellung = el("i"), kauf = el("u"), punkt = el("b"), bahn = el("div", { class: "bahn" }, fuellung, kauf, punkt), ab = 100 * anteil(p.e, p.st, p.z);
  kauf.style.left = `${ab}%`;
  const karte = el("a", { class: "karte trade", href: "#aktie=" + p.s },
    el("header", null, el("h2", null, el("b", null, p.n), " ", el("span", null, `${short ? "Short" : "Long"}, ${p.an ? "ca. " : ""}${Math.round(p.h)}x`)), ergebnis),
    el("p", { class: "neben" }, preis, anteilig), bahn,
    el("div", { class: "bahn-text" }, el("span", null, "Stop ", el("b", null, zahl(p.st))), el("span", null, "Kauf ", el("b", null, zahl(p.e))), el("span", null, "Ziel ", el("b", null, zahl(p.z)))),
    weit, el("p", { class: "leise" }, p.an ? `Selbst gekauft ${umWann(p.t)} für ${zahl(p.b, p.b % 1 ? 2 : 0)} €, Ergebnis ungefähr` : `Signal ${tagWort(p.t) === "Heute" ? `von ${uhr.format(p.t * 1000)}` : umWann(p.t)}, gerechnet mit ${zahl(p.b || 50, 0)} €`),
    schein?.i && el("p", { class: "leise" }, `Dein Schein: ${[schein.hs, schein.i].filter(Boolean).join(", ")}`));
  return live(karte, p.s, (_, k) => {
    const kurs = k?.kurs ?? p.k, r = rendite(p, kurs), art = r < 0 ? "runter" : "hoch", hier = 100 * anteil(kurs, p.st, p.z);
    ergebnis.className = `ergebnis ${art}`;
    ergebnis.textContent = euro(r * (p.b || 50));
    preis.textContent = `Kurs ${zahl(kurs)}\u00a0${p.w}`;
    anteilig.className = art;
    anteilig.textContent = prozent(r, 0);
    bahn.classList.toggle("runter", hier < ab);
    punkt.style.left = `${hier}%`;
    fuellung.style.left = `${Math.min(ab, hier)}%`;
    fuellung.style.right = `${100 - Math.max(ab, hier)}%`;
    if (!weit) return;
    const weg = kurs / p.ko - 1, durch = short ? weg >= 0 : weg <= 0;
    weit.textContent = `Knock-out ${zahl(p.ko)}\u00a0${p.w}` + (!durch ? `, noch ${zahl(Math.abs(weg) * 100, 1)} % entfernt`
      : systemLaeuft() && z.stand.ph === "offen" ? " erreicht, der Schein ist damit wertlos"
        : `: Der Kurs steht gerade ${short ? "darüber" : "darunter"}. Meist zählt dafür nur die Zeit, in der die Börse offen hat.`);
  });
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
  const vorher = z.fragen.get(name + arg), anlass = name === "kerzen" ? "kerzen" : "fragen";
  const f = { name, arg, t: Date.now(), zustand: "laeuft", alt: vorher?.zustand === "da" ? vorher : vorher?.alt ?? (name === "aktie" ? gemerkt(arg) : null) };
  z.fragen.set(name + arg, f);
  neuZeichnen(anlass);
  try {
    await senden("frage/" + z.kennung, { typ: "frage", id: z.kennung, name, arg, offen: name !== "test" });
  } catch {
    f.zustand = "fehler";
    return neuZeichnen(anlass);
  }
  setTimeout(() => { if (f.zustand === "laeuft") { f.zustand = "stumm"; neuZeichnen(anlass); } }, 25000);
}

/** Die letzte Antwort zu einer Aktie (nach einem Neustart der App). Zum Feierabend legt das System zu jeder eine in den Verlauf:
 *  So ist der eigene Chart auch da, während es schläft. */
function gemerkt(s) {
  const m = z.meldungen.find((x) => x.fr === "aktie" && x.s === s && x.c && jetzt() - x.t < (systemLaeuft() ? 6 : 96) * 3600);
  return m ? { name: "aktie", arg: s, t: m.t * 1000, zustand: "da", id: m.i } : null;
}

/** Antwort zu einer Aktie. Der Chart dazu steht groß darüber. Die letzte bleibt stehen, bis die neue da ist. */
function antwort(f, laedt = false) {
  if (!f) return null;
  if (f.alt && f.zustand !== "da") return antwort(f.alt, f.zustand === "laeuft");
  if (f.zustand !== "da") return el("div", { class: "karte warten", role: "status" }, nochNichts(f));
  const m = z.meldungen.find((x) => x.i === f.id);
  return m ? el("div", { class: "karte" }, el("header", null, el("h2", null, ueberschrift(m.h).titel), laedt ? el("span", { class: "dreher" }) : el("time", null, wann(m.t))), textbild(m.x)) : null;
}

/** Was dasteht, solange es zu einer Frage keine Antwort gibt. */
function nochNichts(f) {
  if (f.zustand === "laeuft") return [el("span", { class: "dreher" }), "Einen Moment, das System schaut nach …"];
  if (f.zustand === "fehler") return ["Keine Verbindung. Bist du online?"];
  return [systemLaeuft() ? "Das dauert gerade länger. Die Antwort erscheint hier, sobald sie da ist." : `Das System antwortet gerade nicht. Es läuft ${ZEITEN}.`];
}

// ---------------------------------------------------------------- Das Blatt hinter dem runden Knopf: eigene Fragen, der Stand, die wichtigsten News und die Bilanz
/** Die letzte Antwort auf diese Frage, auch von vorhin. */
function letzteAntwort(name) {
  const f = z.fragen.get(name), id = f?.zustand === "da" ? f.id : f?.alt?.id;
  return z.meldungen.find((m) => m.i === id) || z.meldungen.find((m) => m.fr === name && jetzt() - m.t < 5 * 86400);
}

const blattWahl = Object.entries(FRAGEN).map(([name, wort]) => el("button", { type: "button", onclick: () => blattZeigen(name) }, wort)), blattInhalt = el("div", { class: "blattinhalt" });

function blattOeffnen(name = "jetzt") {
  const b = $("blatt");
  if (!b.firstChild) {
    b.append(el("div", { class: "blattkopf" }, el("div", { class: "takte", role: "group", "aria-label": "Was möchtest du wissen?" }, blattWahl),
      el("button", { type: "button", class: "schliessen", "aria-label": "Schließen", onclick: () => b.close() }, symbol("zu"))), frageblatt.formular, blattInhalt);
    b.addEventListener("click", (e) => {
      if (e.target === b && e.clientY < b.getBoundingClientRect().top) b.close(); // daneben getippt
      if (e.target.closest("a")?.getAttribute("href") === location.hash) b.close(); // Diese Seite steht schon darunter (sonst: wechsel)
    });
    b.addEventListener("close", () => { z.blatt = ""; frageblatt.feld.value = ""; neuZeichnen("fragen"); });
  }
  if (!b.open) b.showModal();
  blattZeigen(name);
}

function blattZeigen(name) {
  z.blatt = name;
  $("blatt").scrollTop = 0;
  $("blatt").classList.toggle("fragend", name === "frage"); // dann ist es immer hoch, damit das Feld über der Tastatur bleibt
  if (name === "frage") return blattZeichnen();
  const f = z.fragen.get(name), frisch = f && Date.now() - f.t < (f.zustand === "da" || f.zustand === "laeuft" ? 20000 : 0);
  if (!frisch && (systemLaeuft() || nochUnklar())) frage(name); // schläft es, bleibt die letzte Antwort stehen
  blattZeichnen();
}

function blattZeichnen() {
  if (!z.blatt) return;
  const name = z.blatt, f = z.fragen.get(name), m = letzteAntwort(name), laedt = f?.zustand === "laeuft", wach = systemLaeuft() || nochUnklar();
  blattWahl.forEach((k, i) => k.setAttribute("aria-pressed", String(Object.keys(FRAGEN)[i] === name)));
  if (name === "frage") {
    if (blattInhalt.firstChild !== frageblatt.element) blattInhalt.replaceChildren(frageblatt.element);
    return frageblatt.auffrischen();
  }
  if (m && !m.gelesen) { S.gelesen([m.i]); m.gelesen = 1; }
  const hinweis = !wach ? ["Das System schläft gerade. Es läuft " + ZEITEN + "." + (m ? " Das ist die letzte Antwort:" : "")] : f && f.zustand !== "da" && (!m || !laedt) ? nochNichts(f) : null;
  blattInhalt.replaceChildren(...[
    hinweis && el("p", { class: "warten", role: "status" }, hinweis),
    m && el("header", null, el("h2", null, ueberschrift(m.h).titel), laedt && !hinweis ? el("span", { class: "dreher" }) : el("time", null, wann(m.t))),
    m?.b?.w?.length && kacheln(m.b), m && textbild(m.x)].filter(Boolean));
}

// ---------------------------------------------------------------- Dein Fokus (steht nur auf diesem Handy, das System bekommt ihn mit jeder Anmeldung)
/** Deine Sterne, dazu die Aktien, die in den Einstellungen des Systems für alle im Fokus stehen (stand.sp bis zum Tag stand.spb), solange du sie nicht abwählst. */
function fokusListe() {
  const { sp = [], spb = "" } = z.stand || {};
  return [...sp.filter((s) => z.fokus.weg[s] !== spb), ...z.fokus.dazu.filter((s) => !sp.includes(s))];
}
const imFokus = (s) => fokusListe().includes(s);
const nameVon = (s) => (z.stand?.w.find((w) => w.s === s) || kalender.daten?.k.find((t) => t.s === s))?.n || s; // auf einem neuen Handy kommt der Stand oft als Letztes

/** Dem System sagen, was hier eingestellt ist. Wer schnell hintereinander tippt, schickt es nur einmal. */
let bescheidWecker = null;
function bescheid() {
  clearTimeout(bescheidWecker);
  bescheidWecker = setTimeout(() => hallo().catch(() => melde("Keine Verbindung – ich merke es mir und sage es dem System später.")), 500);
}

function fokusSetzen(s) {
  const { sp = [], spb = "" } = z.stand || {}, an = !imFokus(s), weg = Object.fromEntries(Object.entries(z.fokus.weg).filter(([x, bis]) => x !== s && bis === spb));
  z.fokus = { dazu: z.fokus.dazu.filter((x) => x !== s), weg };
  if (an && !sp.includes(s)) z.fokus.dazu.push(s);
  if (!an && sp.includes(s)) weg[s] = spb;
  const zuViel = fokusListe().length > Math.max(3, sp.length + 1) ? z.fokus.dazu.shift() : "";
  S.setze("fokus", z.fokus);
  melde(!an ? `${nameVon(s)} ist nicht mehr in deinem Fokus.` : zuViel ? `${nameVon(s)} ist jetzt in deinem Fokus, dafür ${nameVon(zuViel)} nicht mehr.` : `${nameVon(s)} ist jetzt in deinem Fokus, nur auf diesem Handy.`);
  neuZeichnen("tipp");
  bescheid();
}

const fokusKnopf = (s, klasse, ...inhalt) =>
  el("button", { type: "button", class: klasse, "aria-pressed": String(imFokus(s)), "aria-label": `${nameVon(s)} im Fokus`, onclick: () => fokusSetzen(s) }, ...inhalt);

/** Die Aktien im Fokus als Kacheln auf der Startseite. */
function fokusReihe() {
  if (!z.stand) return null;
  const aktien = fokusListe().map((s) => z.stand.w.find((w) => w.s === s)).filter(Boolean);
  const kachel = (w) => el("a", { class: `karte ${w.m?.[0] > w.k ? "faellt" : ""}`, href: "#aktie=" + w.s }, el("h2", null, w.n), pille(w.s), preis(w.s), w.m?.length ? kleinesLicht("f" + w.s, [...w.m, w.k], w.v >= 0) : null);
  return el("div", { class: "fokus" }, aktien.map(kachel), aktien.length < 2 && el("a", { class: "karte waehlen", href: "#aktien" }, symbol("stern"), aktien.length ? "Noch eine Aktie in den Fokus" : "Aktien für deinen Fokus wählen"));
}

// ---------------------------------------------------------------- Eigene Käufe (der Stand enthält die von allen Handys, „an“ sagt, zu welchem sie gehören)
// Auch aus einem alten Stand: Schläft das System, bist du ja trotzdem noch drin
const eigene = () => (z.stand?.dr || []).filter((x) => x.an && x.an === z.kennung.slice(0, 6));
const selbstDrin = (s) => eigene().find((x) => x.s === s) || null;
const neueste = (liste) => [...liste].sort((a, b) => b.t - a.t);
/** Was gerade offen ist: zuerst deine eigenen Käufe, dann die Signale. */
const offene = () => [...neueste(eigene()), ...(standFrisch() ? neueste(z.stand.p) : [])];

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
} }, ...[wort].flat());

/** ISIN und Herausgeber stehen nur auf dem Handy. daten = null: vergessen. */
function scheinMerken(s, daten) {
  if (daten) z.scheine[s] = daten;
  else delete z.scheine[s];
  S.setze("scheine", z.scheine);
}

/** Dein Kauf zu dieser Aktie. Steht noch keiner da, gibt es nur das Formular darunter. */
function selbst(s) {
  const p = selbstDrin(s), ergebnis = () => euro(rendite(p, kursVon(s)?.kurs ?? p.k) * p.b);
  return p && el("section", { class: "mein-kauf" }, mitWaage(p), el("div", { class: "knoepfe" },
    handel.knopf(z.scheine[s]?.i, "Schein in Trade Republic öffnen", "knopf breit", "kauf"),
    z.scheine[s] && el("button", { type: "button", class: "knopf", onclick: () => { formular(s).aendern(); zumSchein(s); } }, symbol("stift"), "Ändern"),
    tippKnopf({ class: "knopf" }, async () => (await austragen(s)) && (scheinMerken(s, null), true), () => `${p.n} beendet: ungefähr ${ergebnis()}.`, [symbol("raus"), "Bin raus"])),
  handel.frage("kauf"),
  waechterKarte(z.waechter, waechterSetzen, { stumm: !mitteilungenAn(), text: live(el("p"), s, (e, k) => { e.textContent = wartetAuf(z.waechter, p, k?.kurs); }) }));
}

function waechterSetzen(stufe) {
  if (stufe === z.waechter) return;
  S.setze("waechter", (z.waechter = stufe));
  neuZeichnen("tipp");
  bescheid();
}

// ---------------------------------------------------------------- Zu Trade Republic (handel.js)
const handel = new Handel({ merken: (weg) => S.setze("handel", weg), melde, neu: () => neuZeichnen("tipp") });
/** Wohin der Knopf führt: zu deinem Schein, sonst zur Aktie. */
const isinFuer = (s) => (selbstDrin(s) && z.scheine[s]?.i) || kalender.isin(s);

// ---------------------------------------------------------------- Behalten oder raus? (halten.js)
/** Eine Nachricht, wie sie auf die Waage kommt. Bei einem Trump-Beitrag steht im Text, welche Aktien er trifft. */
function bewertet(m, p) {
  const { titel, urteil } = ueberschrift(m.h), trifft = vonTrump(m) && /^Trifft (?:vor allem|auch): (.*)$/m.exec(m.x)?.[1].split(", ").includes(p.n);
  const gegenlaeufig = /andersherum als erwartet/.test(m.x); // es zählt der Kurs, und der liegt schon mit dem Trend auf der Waage
  return { i: m.i, t: m.t, a: vonTrump(m) ? "trump" : m.a, s: trifft ? p.s : m.s || "", titel: titel.replace(/^(?:Markt|[^:]{2,24}): (?=\S)/, ""), gut: gegenlaeufig ? 0 : { gut: 1, schlecht: -1 }[urteil] || 0, richtung: /JETZT (LONG|SHORT) VERKAUFEN/.exec(m.h)?.[1] || "" };
}

function aufDieWaage(s) {
  const p = selbstDrin(s), k = kursVon(s), stand = z.stand, w = stand?.w.find((x) => x.s === s), [auf] = stand?.bz || [], stunde = auf && stand.t - auf >= 3600;
  return p && { p, kurs: k?.kurs ?? p.k, v: k?.v ?? 0, vorher: (auf && standFrisch() && jetzt() >= auf && (stunde ? w?.m?.at(-5) : w?.o)) || null, seit: stunde ? "in der letzten Stunde" : "seit dem Start",
    ueblich: kalender.ueblich(s), markt: (stand.i || []).map(([name, v, sym]) => [name, kursVon(sym)?.v ?? v]), meldungen: z.meldungen.filter((m) => istNachricht(m) || m.a === "verkauf").map((m) => bewertet(m, p)),
    stufe: z.waechter, signal: (standFrisch() && stand.p.find((x) => x.s === s)?.r) || "", bz: stand.bz, jetzt: jetzt(), termine: kalender.daten?.k || [], spruenge: kalender.spruenge(s),
    frisch: Boolean(systemLaeuft() || (k?.live && Date.now() - k.live < 600000)) };
}
const halten = new Halten(aufDieWaage, () => Date.now() < finger.bis);

/** Bei jedem neuen Kurs der Aktie und des Marktes neu abwägen. */
function mitKursen(e, s, waage = halten) {
  for (const l of z.live) if (l.e === e) z.live.delete(l);
  for (const sym of new Set([s, ...(z.stand?.i || []).map((i) => i[2])])) z.live.add({ e, s: sym, tun: () => waage.auffrischen(s) });
  return e;
}

/** Der Knopf „Behalten oder raus?“ */
const waagknopf = (p) => mitKursen(halten.kachel(p.s), p.s);
/** Ein offener Trade, bei deinem eigenen Kauf mit dem Knopf darunter. */
const mitWaage = (p) => (p.an ? [trade(p), waagknopf(p)] : [trade(p)]);
/** Die Knöpfe zu den eigenen Käufen, um die es in einer Meldung geht. */
const waagenZu = (m) => eigene().filter((p) => bewertet(m, p).s === p.s).map(waagknopf);

function ansichtHalten(s) {
  const { oben, listen } = halten.seite(s), karte = el("div"), griffe = el("div"), ohne = el("div", { class: "leer" });
  const erklaert = el("details", { class: "karte" }, el("summary", null, "So rechnet die App"),
    el("p", null, "Jeder Grund legt ein bis drei Gewichte auf die Waage. Liegen auf einer Seite mindestens zwei mehr, gibt es ein Urteil. „Eher raus“ heißt es immer, wenn dein Ziel oder dein Stop erreicht ist, wenn gleich Quartalszahlen kommen oder wenn Trade Republic früher schließt."),
    el("p", null, "Die Gefahr beim Knock-out ist geschätzt: Die App nimmt an, dass die Aktie so schwankt wie in den letzten Wochen und dabei keine Richtung hat."));
  const mit = el("div", null, oben, karte, listen, griffe, el("p", { class: "leise mitte" }, "Das sind feste Regeln und keine Vorhersage. Ob sie Geld bringen, ist nicht mit alten Kursen geprüft. Entscheiden musst du selbst."), erklaert);
  const diese = z.haltenAuffrischen = () => {
    const p = selbstDrin(s), ergebnis = () => euro(rendite(p, kursVon(s)?.kurs ?? p.k) * p.b);
    ohne.hidden = Boolean(p);
    mit.hidden = !p;
    if (!p) return ohne.replaceChildren(...(z.stand ? [el("p", null, `Zu ${nameVon(s)} ist gerade kein Kauf eingetragen.`), el("a", { class: "knopf breit", href: "#aktie=" + s }, symbol("start"), "Zur Aktie")] : [el("p", null, "Warte auf das System …")]));
    halten.auffrischen(s);
    karte.replaceChildren(trade(p));
    return griffe.replaceChildren(el("div", { class: "knoepfe" }, handel.knopf(z.scheine[s]?.i, "Schein in Trade Republic öffnen", "knopf breit", "halten"),
      el("a", { class: "knopf", href: "#aktie=" + s }, symbol("start"), "Live-Chart"),
      tippKnopf({ class: "knopf" }, async () => (await austragen(s)) && (scheinMerken(s, null), true), () => `${p.n} beendet: ungefähr ${ergebnis()}.`, [symbol("raus"), "Bin raus"])), handel.frage("halten") || "");
  };
  diese();
  mitKursen(oben, s);
  return el("article", { class: "halten" }, ohne, mit);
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
  gerechnet: (s) => wennZeigen(s),
};

function formular(s) {
  if (!z.formulare.has(s)) z.formulare.set(s, new Schein(s, amSchein));
  return z.formulare.get(s);
}

// ---------------------------------------------------------------- Was wäre wenn? (rechner.js)
function rechner(s) {
  if (!z.rechner.has(s)) z.rechner.set(s, new Rechner(waehrung(s)));
  return z.rechner.get(s);
}

/** Gerechnet wird mit deinem Kauf, sonst mit dem Schein aus dem Formular, sonst mit einem Beispiel, das zu heute passt. Bei jedem neuen Kurs. */
function wennZeigen(s) {
  const f = z.formulare.get(s), kurs = kursVon(s)?.kurs, kauf = selbstDrin(s), w = z.stand?.w.find((x) => x.s === s), signal = standFrisch() && z.stand.p.find((p) => p.s === s);
  const r = f.richtung, h = f.wert("h"), ko = f.wert("ko"), e = f.selbst.has("e") ? f.wert("e") : 0, wunsch = signal?.h || w?.x || 50;
  rechner(s).zeigen(kurs, { kauf, schein: !kauf && r && h && ko && ko < (e || kurs) === (r === "LONG") ? { r, h, ko, e } : null, b: kauf?.b || f.wert("g") || z.einsatz, ueblich: kalender.ueblich(s),
    richtung: signal?.r || w?.r || "LONG", hebel: HEBEL.reduce((a, x) => (Math.abs(x - wunsch) < Math.abs(a - wunsch) ? x : a)) });
}

/** Womit der Kalender die Sprünge nach Zahlen vergleicht: mit deinem Knock-out, sonst mit dem kleinsten Hebel, den du nimmst. */
function scheinFuer(s) {
  const p = selbstDrin(s), kurs = p?.ko && (kursVon(s)?.kurs ?? p.k), ab = kurs ? p.ko / kurs - 1 : 0;
  return ab && ab < 0 === (p.r === "LONG") ? { ab } : { hebel: HEBEL[0] };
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

/** Der Satz oben auf der Startseite und das Licht darunter. Beides bleibt stehen, wenn sich die Seite auffrischt, und geht mit jedem Kurs mit. */
const oben = { satz: el("h1", { class: "satz" }), licht: new Licht(), text: "", form: "" };

/** Passt eine Zeile nicht ganz, wird die Schrift etwas kleiner, statt umzubrechen: Sonst spränge die Seite, sobald ein Betrag eine Stelle mehr hat. */
function satzEinpassen() {
  const e = oben.satz;
  if (!e.clientWidth) return;
  oben.breite = e.clientWidth;
  e.style.fontSize = "";
  e.classList.remove("umbruch");
  const platz = Math.ceil(e.clientWidth - parseFloat(getComputedStyle(e).paddingLeft)), mass = platz / Math.max(1, ...[...e.children].map((zeile) => zeile.scrollWidth));
  if (mass < 0.78) e.classList.add("umbruch");
  else if (mass < 1) e.style.fontSize = `${Math.floor(parseFloat(getComputedStyle(e).fontSize) * mass * 10) / 10}px`;
}
new ResizeObserver(() => requestAnimationFrame(() => { if (oben.satz.clientWidth !== oben.breite) satzEinpassen(); })).observe(oben.satz); // Handy gedreht. Erst im nächsten Bild: Die Höhe ändert sich dabei auch
document.fonts?.ready.then(satzEinpassen);

const standVonHeute = () => Boolean(z.stand) && tag(z.stand.t) === tag(jetzt());

/** Worum es da geht: dein neuester Kauf, abends die Aktie mit den Quartalszahlen, sonst das neueste Signal, sonst die erste Aktie in deinem Fokus. */
function hauptsache() {
  const p = offene()[0] || null, da = (s) => z.stand?.w.some((w) => w.s === s), [abends] = zahlenAbend(z.stand, standVonHeute());
  if (abends && !p?.an) return { p: null, aktie: abends.s };
  return { p, aktie: p?.s || fokusListe().find(da) || z.stand?.w[0]?.s || "" };
}

/** Der Kursverlauf zu einer Aktie: 1-Minuten-Kerzen, wenn sie da sind, sonst die groben Werte vom System, dahinter alles, was seitdem live kam. */
function verlaufVon(s, kaufzeit) {
  const w = z.stand?.w.find((x) => x.s === s), k = kursVon(s), m = z.minuten.get(s), alter = kaufzeit ? jetzt() - kaufzeit : 0;
  const genau = m?.c && alter < 110 * 60 ? entpacke(m.c).map((x) => [Math.min(x.zeit + 60000, m.t * 1000), x.zu]) : [];
  const werte = w?.m || [], schritt = werte.length > 10 ? 15 : werte.length > 5 ? 30 : 60; // Minuten, siehe stand_daten in signal_system/sofort.py
  let reihe = genau.length > 10 ? genau : werte.map((x, i) => [(z.stand.t - 600 - (werte.length - 1 - i) * schritt * 60) * 1000, x]);
  if (genau.length > 10 && alter) reihe = reihe.filter(([t]) => t > Date.now() - Math.max(45 * 60, alter * 1.35) * 1000);
  const dazu = (punkt) => { if (!reihe.length || punkt[0] > reihe.at(-1)[0]) reihe.push(punkt); };
  (z.spur.get(s) || []).forEach(dazu);
  if (k && reihe.length) dazu([Math.max(k.live || z.stand.t * 1000, reihe.at(-1)[0] + 1), k.kurs]);
  return reihe;
}

/** Wo auf der Linie gekauft wurde. Passt der Kaufkurs nicht zum Verlauf, fehlt die Markierung lieber. */
function kaufpunkt(p, reihe) {
  const zeit = p.t * 1000, i = reihe.findIndex(([t]) => t >= zeit);
  if (i < 1) return null;
  const [[t0, k0], [t1, k1]] = [reihe[i - 1], reihe[i]], dort = k0 + ((k1 - k0) * (zeit - t0)) / (t1 - t0 || 1);
  const kurse = reihe.map(([, k]) => k), hoehe = Math.max(...kurse) - Math.min(...kurse);
  return Math.abs(p.e - dort) < Math.max(hoehe * 0.2, p.e * 0.0003) ? { zeit, kurs: p.e, wort: `${p.an ? "Kauf" : "Signal"} ${uhr.format(zeit)}` } : null;
}

/** „Mo“ … „So“ */
const heuteKurz = () => wochentag.format(Date.now()).slice(0, 2);
/** „vor“, „offen“, „nach“, „zu“, „verbinden“ oder „stumm“ (siehe satz.js) */
function phaseJetzt() {
  const { stand } = z, heute = heuteKurz(), um = uhr.format(Date.now());
  return phaseVon({ stand, laeuft: systemLaeuft(), wartet: nochUnklar(), alter: stand ? jetzt() - stand.t : 0, heute, betrieb: !/S[ao]/.test(heute) && um > "06:40" && um < "22:20" });
}

function obenZeigen() {
  const { p, aktie } = hauptsache(), { stand } = z, heute = heuteKurz(), phase = phaseJetzt();
  const { zeilen } = satz({ phase, stand, eigene: neueste(eigene()), signale: offene().filter((x) => !x.an), abend: zahlenAbend(stand, standVonHeute()), aktie, name: nameVon, kurs: kursVon, rendite, heute, vonHeute: standVonHeute(), wann, zeiten: ZEITEN });
  const text = JSON.stringify(zeilen), k = aktie && kursVon(aktie);
  if (text !== oben.text) {
    oben.text = text;
    oben.satz.replaceChildren(...zeilen.map((zeile) => el("span", null, zeile.map((x) => (x.dick ? el("b", null, x.dick) : x)), " ")));
    const form = text.replace(/\d/g, "0"); // alle Ziffern sind gleich breit
    if (form !== oben.form) satzEinpassen();
    oben.form = form;
  }
  const reihe = k ? verlaufVon(aktie, p?.t) : [], gut = p ? rendite(p, k?.kurs ?? p.k) >= 0 : (k?.v ?? 0) >= 0, da = reihe.length > 2;
  const kurs = da && `${zahl(k.kurs)} ${waehrung(aktie)}`;
  oben.licht.zeigen(da ? { reihe, gut, wort: text.includes(nameVon(aktie)) ? kurs : `${nameVon(aktie)} ${kurs}`, kauf: p && kaufpunkt(p, reihe) } : null);
  document.body.dataset.licht = !da ? "" : gut ? "hoch" : "runter";
  const gefragt = z.fragen.get(`kerzen${aktie} 1`);
  if (aktie && systemLaeuft() && !z.minuten.has(aktie) && Date.now() - (gefragt?.t || 0) > 60000) minutenHolen(aktie, true);
}

function ansichtStart() {
  const [, ...arten] = FILTER[z.filter];
  const liste = z.meldungen.filter((m) => (arten.length ? arten.includes(m.a) : m.fr !== "aktie")); // die stehen auf der Seite der Aktie
  const strecke = el("div", { class: "strecke" });
  let letzter = "";
  for (const m of liste.slice(0, z.anzahl)) {
    if (tagWort(m.t) !== letzter) strecke.append(el("h3", { class: "tag" }, (letzter = tagWort(m.t))));
    strecke.append(karte(m));
  }
  return el("div", null, oben.satz, oben.licht.element, fragezeile, hinweisMitteilungen(),
    z.stand?.pa && el("p", { class: "karte warnung" }, symbol("pause"), "Signale sind gerade pausiert."),
    boersenstart.karte(), uszahlen.karte(), offene().flatMap(mitWaage), fokusReihe(), stimmung.karte(), kalender.karte(),
    el("div", { class: "filter", role: "group", "aria-label": "Meldungen filtern" }, Object.entries(FILTER).map(([k, [name]]) =>
      el("button", { "aria-pressed": String(k === z.filter), onclick: () => { z.filter = k; z.anzahl = 25; zeichne(); } }, name))),
    strecke,
    !liste.length && el("div", { class: "leer" }, el("p", null, z.meldungen.length ? "In dieser Auswahl ist noch nichts gekommen." : "Noch keine Meldungen."), el("p", { class: "leise" }, `Das System läuft ${ZEITEN}.`)),
    liste.length > z.anzahl && el("button", { class: "knopf breit", onclick: () => { z.anzahl += 40; zeichne(); } }, "Ältere anzeigen"));
}

/** „Für Long fehlt noch: Ausbruch über 142,40 $“ oder „Short: gesperrt, heute Quartalszahlen“ */
const wasFehlt = ({ r, f }) => (/^fehlt noch: /.test(f) ? `Für ${r === "SHORT" ? "Short" : "Long"} ${f}` : `${r === "SHORT" ? "Short" : "Long"}: ${f}`);

/** Eine Zeile zum Stand einer Aktie: offen, fast so weit, oder ab welchem Kurs es losgeht. */
function lage(w) {
  const p = z.stand.p.find((x) => x.s === w.s), d = selbstDrin(w.s), wort = (r) => (r === "SHORT" ? "Short" : "Long"), tupfen = (r) => el("i", { class: `tupfen ${r === "SHORT" ? "runter" : "hoch"}` });
  if (d) return el("span", null, tupfen(d.r), `Selbst gekauft: ${wort(d.r)}`);
  if (p) return el("span", null, tupfen(p.r), `${wort(p.r)} offen`);
  if (z.stand.ph !== "offen" || !w.l) return null;
  if (w.nur === "-") return el("span", null, "Heute kein Signal mehr");
  if (w.f) return el("span", null, wasFehlt(w));
  return el("span", { class: "paar" }, w.nur !== "SHORT" && el("span", null, `Long ab ${zahl(w.l)}`), " ", w.nur !== "LONG" && el("span", null, `Short ab ${zahl(w.h)}`));
}

const sternBild = () => symbol("stern", "symbol stern-bild");

const titel = (wort) => el("h1", { class: "seite" }, wort);

function ansichtAktien() {
  if (!z.stand) return leererStand("Aktien");
  const werte = [...z.stand.w];
  if (z.sortierung === "bewegung") werte.sort((a, b) => (kursVon(b.s)?.v ?? 0) - (kursVon(a.s)?.v ?? 0));
  else werte.sort((a, b) => imFokus(b.s) - imFokus(a.s));
  const wahl = (k, name) => el("button", { "aria-pressed": String((z.sortierung || "liste") === k), onclick: () => { z.sortierung = k; zeichne(); } }, name);
  return el("div", null, titel("Aktien"), boersenstart.immer(), boersenuhr.karte(hauptsache().aktie), el("div", { class: "filter", role: "group", "aria-label": "Sortieren" }, wahl("liste", "Meine Liste"), wahl("bewegung", "Nach Bewegung")),
    el("div", { class: "karte liste" }, werte.map((w) => el("div", { class: "zeile" }, fokusKnopf(w.s, "stern", sternBild()),
      el("a", { class: "zu", href: "#aktie=" + w.s }, el("div", { class: "wer" }, el("b", null, w.n), el("small", null, lage(w) || w.s)),
        kurslinie(w.m, w.v >= 0), el("div", { class: "was" }, preis(w.s), pille(w.s)))))),
    el("p", { class: "leise mitte" }, `Kurse ${z.kurse.size ? "live von Yahoo" : "vom System, " + wann(z.stand.t)}. Aktie antippen: Chart und dein eigener Schein. Stern antippen: dein Fokus, höchstens drei Aktien und nur auf deinem Handy.`));
}

function tradingview(s) {
  const wahl = new URLSearchParams({
    symbol: /\.DE$/.test(s) ? "XETR:" + s.slice(0, -3) : (NYSE.has(s) ? "NYSE:" : "NASDAQ:") + s, interval: "5", theme: "dark",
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
    w.f && (!w.nur || w.nur === w.r) && el("p", null, wasFehlt(w)),
    w.x && el("p", { class: "leise" }, `Passender Hebel heute: ca. ${w.x}x`));
}

/** Die Karte „Warum fällt Nvidia?“ geht mit jedem Kurs mit: dem der Aktie, ihrer Gruppe und des Marktes. */
function grundZeigen(s, karte) {
  for (const l of z.live) if (l.e === karte.element) z.live.delete(l);
  for (const x of [s, statistik.zu(s)?.b[0] || "QQQ", ...(statistik.gruppe(s)?.[1] || [])]) z.live.add({ e: karte.element, s: x, tun: () => karte.auffrischen() });
  karte.auffrischen();
}

function ansichtAktie(s) {
  const wort = el("h1"), stern = fokusKnopf(s, "merker"), werte = el("div", { class: "was" }), griffe = el("div", { class: "griffe" }, stern);
  const kopf = el("header", { class: "aktie" }, wort, werte, griffe);
  const chart = el("div"), grund = new Warum(s, amGrund), zahlen = el("div"), kauf = el("div"), schein = el("div"), gezaehlt = el("div"), check = el("div"), antworten = el("div"), wenn = rechner(s).zurueck().element, mehr = TRADINGVIEW ? tvAufWunsch(s) : el("div");
  const sonst = { warten: el("div", { class: "karte chartkarte warten", role: "status" }, el("span", { class: "dreher" }), "Der Live-Chart kommt …") };
  const diese = z.aktieAuffrischen = () => { // direkt geöffnet kommen Name und Kurs erst mit dem Stand
    const alt = !systemLaeuft() && !z.fragen.has("aktie" + s) && gemerkt(s);
    if (alt) z.fragen.set("aktie" + s, alt);
    const bekannt = Boolean(z.stand?.w.some((x) => x.s === s)), name = bekannt ? nameVon(s) : z.meldungen.find((m) => m.s === s)?.c?.n || s;
    wort.replaceChildren(name, name === s ? "" : el("span", { class: "leise" }, ` ${s}`));
    werte.replaceChildren(preis(s, "preis gross"), pille(s));
    stern.hidden = !bekannt;
    stern.setAttribute("aria-pressed", String(imFokus(s)));
    stern.setAttribute("aria-label", `${name} im Fokus`);
    const knopfwort = imFokus(s) ? "Im Fokus" : "In den Fokus";
    if (stern.textContent !== knopfwort) stern.replaceChildren(sternBild(), knopfwort);
    griffe.replaceChildren(...[stern, handel.knopf(kalender.isin(s), "Trade Republic", "merker", "kopf"), handel.frage("kopf")].filter(Boolean));
    const karteOben = chartKarte(s, sonst);
    if (chart.firstChild !== karteOben) chart.replaceChildren(karteOben || ""); // sonst reißt ein frischer Stand den Finger vom Chart
    chartsZeichnen(chart);
    mehr.hidden = !karteOben || karteOben === sonst.tv;
    grundZeigen(s, grund);
    zahlen.replaceChildren(kalender.zahlen(s) || "");
    if (bekannt) { // Das Formular bleibt stehen, sonst wäre weg, was gerade getippt wird
      const f = formular(s);
      kauf.replaceChildren(selbst(s) || "");
      if (schein.firstChild !== f.element) schein.replaceChildren(f.element);
      f.zeigen(selbstDrin(s));
      liveEinmal(f.element, s, (_, k) => f.tick(k));
    }
    gezaehlt.replaceChildren(...[starts.karte(s), boersenuhr.karte(s)].filter(Boolean));
    check.replaceChildren(pruefung(s) || "");
    const f = z.fragen.get("aktie" + s);
    antworten.replaceChildren(...[karteOben !== sonst.warten && antwort(f), (!f || f.zustand !== "laeuft") && el("button", { class: "knopf breit", onclick: () => frage("aktie", s) }, symbol("lupe"), f ? "Noch einmal prüfen" : `Was sagt das System zu ${name}?`)].filter(Boolean));
  };
  z.aktieAuffrischen();
  setTimeout(() => { if (z.aktieAuffrischen === diese) neuZeichnen("tipp"); }, 5100); // meldet sich das System nicht, dann doch TradingView
  const dazu = z.meldungen.filter((m) => m.s === s && m.a !== "antwort").slice(0, 8);
  return el("article", { class: "ganz" },
    kopf, chart, grund.element, zahlen, kauf, schein, wenn, gezaehlt, check, antworten,
    dazu.length ? el("section", null, el("h3", { class: "tag" }, "Meldungen dazu"), dazu.map((m) => karte(m))) : null, mehr);
}

const kalender = new Kalender(imFokus, scheinFuer);
/** Er kommt über die Relays und bleibt auf dem Handy: So ist er auch nachts, am Wochenende und ohne Netz da. */
function ansichtKalender() {
  if (!kalender.daten) return el("div", null, titel("Kalender"), el("div", { class: "leer" }, el("p", null, "Die Termine kommen, sobald das System läuft."), el("p", { class: "leise" }, `Das ist ${ZEITEN}. Danach siehst du sie hier immer, auch ohne Internet.`)));
  return el("div", null, titel("Kalender"), uszahlen.immer(), kalender.zeigen(),
    el("p", { class: "leise mitte" }, "Kaufsignale machen Pause: bei Quartalszahlen an dem Tag und am Handelstag davor, bei Wirtschaftsterminen 30 Minuten vorher und nachher. Bei „voraussichtlich“ hat die Firma den Tag noch nicht bestätigt."),
    el("p", { class: "leise mitte" }, `Termine können sich verschieben. Stand: ${wann(kalender.daten.t)} Uhr.`));
}

const leererStand = (wort) => el("div", null, titel(wort), el("div", { class: "leer" }, el("p", null, z.verbunden ? "Warte auf das System …" : "Verbinde …"), el("p", { class: "leise" }, `Es läuft ${ZEITEN}. Danach siehst du hier den letzten Stand.`)));

const GRUND = { ziel: "Ziel erreicht", stop: "Stop", knockout: "Knock-out", zeit: "Zeit um", schluss: "Börsenschluss", signal: "Signal gedreht" };
function ansichtTrades() {
  if (!z.stand) return leererStand("Trades");
  const [anzahl, quote, summe, ko] = z.stand.g, vz = (x) => `${x < 0 ? "−" : x > 0 ? "+" : "±"}${zahl(Math.abs(x), 0)} €`;
  const feld = (name, wert) => el("div", null, el("b", null, wert), el("span", null, name));
  return el("div", null, titel("Trades"), neueste(eigene()).flatMap(mitWaage),
    el("a", { class: "karte tipp", href: "#aktien" }, symbol("dazu"), el("div", null, el("b", null, "Eigenen Kauf eintragen"), el("p", null, "Aktie antippen, dann ISIN und Einsatz eingeben."))),
    el("h3", { class: "tag" }, "Offene Signale"),
    z.stand.p.length ? neueste(z.stand.p).map(trade) : el("p", { class: "karte leise" }, "Kein offenes Signal."),
    el("h3", { class: "tag" }, `Abgeschlossen am ${berlin({ day: "2-digit", month: "2-digit" }).format(z.stand.t * 1000)}`),
    z.stand.e.length ? el("div", { class: "karte liste" }, z.stand.e.map(([name, r, euro, grund]) => el("div", { class: "zeile" },
      el("div", { class: "wer" }, el("b", null, name), el("small", null, `${r === "SHORT" ? "Short" : "Long"}, ${GRUND[grund] || grund}`)),
      el("span", { class: "pille " + richtung(euro) }, vz(euro))))) : el("p", { class: "karte leise" }, "Noch nichts."),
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
    const zeile = (bild, ton, text) => el("p", { class: "mit-symbol" }, symbol(bild, `symbol ${ton}`), el("span", null, text));
    mitteilungen.append(bestaetigt ? zeile("gut", "hoch", "Eingeschaltet. Das bekommst du:")
      : z.angemeldet === z.kennung ? zeile("uhr", "", `Angemeldet. Das System übernimmt es, sobald es läuft (${ZEITEN}). Das bekommst du dann:`)
      : zeile("warnung", "warm", "Erlaubt, aber das System weiß es noch nicht. Öffne die App noch einmal, wenn du online bist."),
      el("div", { class: "schalter" }, Object.entries(ARTEN).filter(([k]) => !["info", "antwort"].includes(k)).map(([k, name]) => el("label", null, el("span", null, name),
        el("input", { type: "checkbox", role: "switch", checked: !z.aus.includes(k), onchange: (e) => artSchalten(k, e.target.checked) })))),
      el("p", { class: "leise" }, "Zu Aktien in deinem Fokus und zu deinen eigenen Käufen kommt mehr. Beides stellst du bei der Aktie ein."),
      ANDROID ? el("p", { class: "leise" }, SPAM_TIPP) : "",
      el("button", { class: "knopf breit", onclick: (e) => { frage("test"); melde("Test angefordert – schließ die App, dann siehst du die Mitteilung."); e.target.disabled = true; } }, symbol("glocke"), "Testmitteilung schicken"));
  } else {
    mitteilungen.append(...[hinweisMitteilungen() || el("p", { class: "leise" }, "Dieser Browser kann keine Mitteilungen empfangen.")]);
  }
  return el("div", null, titel("Mehr"), mitteilungen, waechterKarte(z.waechter, waechterSetzen, { stumm: !mitteilungenAn() }), handel.einstellung(),
    el("div", { class: "karte" }, el("h2", null, "System"),
      el("dl", null, el("dt", null, "Zustand"), el("dd", null, systemLaeuft() ? [el("i", { class: "tupfen hoch" }), "läuft"] : "schläft gerade"),
        el("dt", null, "Letzter Stand"), el("dd", null, z.stand ? wann(z.stand.t) + " Uhr" : "–"),
        el("dt", null, "Live-Kurse"), el("dd", { id: "strom" }, stromWort()),
        el("dt", null, "Läuft"), el("dd", null, ZEITEN),
        el("dt", null, "Sonst"), el("dd", null, "bei ganz großen Nachrichten und an Abenden mit Quartalszahlen"))),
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
    ["teilen", `Tippe unten ${PUNKTE ? "rechts auf •••" : "in der Adressleiste ganz links auf ≡"} und dann auf „Teilen“. Siehst du unten schon dieses Zeichen, tippe direkt darauf.`],
    ["dazu", "Wähle „Zum Home-Bildschirm“. Nicht zu sehen? Wisch das Menü nach oben oder tippe auf „Mehr anzeigen“."],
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

const logo = () => el("img", { class: "logo", src: "icons/ausbruch-256.png", alt: "", width: 84, height: 84 });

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

/** Fragen kann das iPhone erst, wenn die App ganz geladen ist. Beim ersten Öffnen dauert das bei langsamem Netz ein paar Sekunden. */
const kannFragen = () => !APPLE || Boolean(z.reg && z.konfig), NICHT_GEFRAGT = "Dein Handy hat nicht gefragt. Tippe bitte noch einmal.";

function ansichtFertig() {
  const kann = "PushManager" in window, dazu = el("p", { class: "leise", role: "status" }), knopf = el("button", { class: "knopf haupt" });
  const frei = (ja) => {
    knopf.disabled = !ja;
    knopf.replaceChildren(...(ja ? [symbol("glocke"), "Mitteilungen erlauben"] : [el("span", { class: "dreher" }), "Einen Moment …"]));
  };
  let versuche = 0;
  knopf.addEventListener("click", async () => {
    if (!kannFragen()) return melde("Dein Netz ist gerade langsam. Tippe gleich noch einmal.");
    frei(false);
    dazu.textContent = FRAGE_KOMMT;
    if (APPLE) warte(20000).then(() => { if (z.fragt && Notification.permission !== "granted") dazu.textContent = "Keine Frage zu sehen? Schließ die App ganz und öffne sie neu."; });
    // Solange das Handy noch fragt, bleibt diese Seite stehen. Dauert danach die Anmeldung bei Apple oder Google zu lange,
    // geht es schon mal weiter. Sie läuft im Hintergrund zu Ende. Kam gar keine Frage, zeigt die nächste Seite den Weg.
    await Promise.race([pushEinschalten(), erlaubt().then(() => {
      if (Notification.permission === "granted") dazu.textContent = MELDET_AN;
      return z.hakt || warte(12000);
    })]);
    versuche += 1;
    if (APPLE && !z.abo && !z.fragt && Notification.permission === "default" && versuche < 3) { // weder Ja noch Nein: Das iPhone hat gar nicht gefragt
      frei(true);
      dazu.textContent = NICHT_GEFRAGT;
    } else if (ort()[0] === "fertig") geheZu((z.hakt && z.hakt !== "dienst") || (ANDROID && mitteilungenAn()) ? "mitteilungen" : "start");
  });
  frei(kannFragen());
  if (!kannFragen()) (async () => {
    for (let nr = 0; nr < 150 && !kannFragen(); nr += 1) await warte(200);
    frei(true);
  })();
  return el("div", { class: "einrichten" }, logo(), el("h1", null, "Passt!"),
    el("p", null, kann ? "Noch ein Schritt: Erlaube Mitteilungen, damit Signale sofort auf deinem Handy erscheinen – auch wenn die App zu ist." : "Du kannst jetzt alles lesen. Mitteilungen gehen nur, wenn du die App auf dem Handy installierst."),
    kann && knopf, el("button", { class: "knopf breit leise", onclick: () => geheZu("start") }, kann ? "Später" : "Los geht’s"), dazu);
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
  const text = gleich ? MELDET_AN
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

// ---------------------------------------------------------------- Börsenstart live
/** Worum es in der neuesten Nachricht zu einer Aktie geht: „Exportregeln und Verbote“ */
function neuestesThema(s) {
  const m = z.meldungen.find((x) => x.a === "news" && x.s === s && jetzt() - x.t < 18 * 3600);
  return m ? ueberschrift(m.h).titel.replace(/^[^:]+: /, "") : "";
}

const boersenstart = new Boersenstart(() => ({
  stand: z.stand, kurs: kursVon, still: Date.now() < finger.bis,
  unter: (s) => { const p = selbstDrin(s); return p ? `Dein Kauf: ${p.r === "SHORT" ? "Short" : "Long"}` : boersenstart.teil === "vor" ? neuestesThema(s) : ""; },
  marken: (w, hoch) => (w.nur === "-" || w.nur === (hoch ? "SHORT" : "LONG") ? "" : hoch ? `Long ab ${zahl(w.l)}` : `Short ab ${zahl(w.h)}`),
}));

/** m: Die Seite wurde über die Mitteilung geöffnet, dann steht deren Text unten. */
function ansichtBoersenstart(m = null) {
  const { oben: uhrwerk, liste } = boersenstart.teile(), termine = z.stand?.te || [], werte = z.stand?.i || [], markt = werte.find(([name]) => /Nasdaq/.test(name)) || werte[0];
  boersenstart.markt.replaceChildren(...(markt ? [`${markt[0]} `, pille(markt[2])] : []));
  return el("article", { class: "boersenstart" }, el("h1", { class: "vorlesen" }, "Börsenstart live"), uhrwerk, neueste(eigene()).flatMap(mitWaage), liste, starts.karte(hauptsache().aktie),
    termine.length > 0 && el("div", { class: "karte" }, el("h2", null, "Heute noch"), el("dl", { class: "heute-noch" }, termine.map(([um, was]) => [el("dt", null, um), el("dd", null, was.replace(/^USA: /, ""))]).flat())),
    m?.x && el("div", { class: "karte" }, el("h2", null, `Die Lage um ${uhr.format(m.t * 1000)} Uhr`), textbild(m.x)));
}

// ---------------------------------------------------------------- US-Zahlen: der Countdown, danach gut oder schlecht (uszahlen.js)
const uszahlen = new USZahlen(() => ({
  termine: kalender.daten?.k, stand: z.stand, kurs: kursVon, still: Date.now() < finger.bis,
  unter: (s) => { const p = selbstDrin(s); return p ? `Dein Kauf: ${p.r === "SHORT" ? "Short" : "Long"}` : ""; },
}));

/** wahl: Zeitpunkt eines Termins, 0 = der nächste. m: Die Seite wurde über die Mitteilung geöffnet, dann steht deren Text unten. */
function ansichtUSZahlen(wahl = 0, m = null) {
  const teile = uszahlen.seite(wahl);
  if (!teile) return el("div", null, titel("US-Zahlen"), el("div", { class: "leer" }, el("p", null, "Die Termine kommen, sobald das System läuft."), el("p", { class: "leise" }, `Das ist ${ZEITEN}.`)));
  const gewaehlt = uszahlen.gewaehlt(), heute = tag(gewaehlt.t) === tag(jetzt());
  return el("article", { class: "boersenstart uszahlen" }, el("h1", { class: "vorlesen" }, "US-Zahlen"),
    !m && auswahl("Termin wählen", uszahlen.termine().slice(0, 8).map((x) => [x.t, `${tag(x.t) === tag(jetzt()) ? uhr.format(x.t * 1000) : kurzerTag.format(x.t * 1000)} ${x.n}`]), gewaehlt.t, (t) => waehlen("uszahlen", t)),
    teile.oben, heute && neueste(eigene()).flatMap(mitWaage), teile.werte, teile.liste, teile.davor,
    m?.x && el("div", { class: "karte" }, el("h2", null, `Die Meldung um ${uhr.format(m.t * 1000)} Uhr`), textbild(m.x)));
}

/** Eine Reihe zum Antippen, die seitlich weitergeht. liste: [[Wert, Wort] …] */
function auswahl(wort, liste, gewaehlt, tun) {
  const reihe = el("div", { class: "filter aktienwahl", role: "group", "aria-label": wort }, liste.map(([wert, name]) => el("button", { type: "button", "aria-pressed": String(wert === gewaehlt), onclick: () => tun(wert) }, name)));
  requestAnimationFrame(() => { const k = reihe.querySelector("[aria-pressed=true]"); if (k) reihe.scrollLeft = k.offsetLeft - (reihe.clientWidth - k.offsetWidth) / 2; });
  return reihe;
}
/** Auf derselben Seite etwas anderes zeigen: „Zurück“ führt trotzdem dorthin, wo man herkam. */
function waehlen(name, wert) {
  history.replaceState(null, "", `#${name}=${wert}`);
  hier = location.hash;
  zeichne();
}

// ---------------------------------------------------------------- Aus alten Kursen gezählt: Börsen-Uhr und „Was kommt nach so einem Start?“
const statistik = new Statistik();
/** Der Hebel, mit dem gerechnet wird: der von deinem Kauf, sonst der, den das System heute für diese Aktie nimmt. */
const hebelVon = (s) => { const p = selbstDrin(s); return p ? { h: p.h, meiner: true } : { h: z.stand?.w.find((w) => w.s === s)?.x || 75, meiner: false }; };
const heuteHandel = () => { const [auf] = z.stand?.bz || []; return Boolean(auf) && tag(auf) === tag(jetzt()); };
/** Die letzte Antwort zu dieser Aktie, in der steht, was das System über ihre Bewegung herausgefunden hat (signal_system/warum.py). */
const mitGrund = (s) => z.meldungen.find((m) => m.fr === "aktie" && m.s === s && m.d?.wa && jetzt() - m.t < 96 * 3600);
const damals = (t) => ({ Heute: "heute", Gestern: "gestern" }[tagWort(t)] ?? `am ${wochentagLang.format(t * 1000)}`);

/** Womit die Aktie heute startet oder zuletzt gestartet ist (siehe starts.js). null: Der Eröffnungskurs ist noch nicht da. */
function startVon(s) {
  const w = z.stand?.w.find((x) => x.s === s), k = kursVon(s), [auf] = z.stand?.bz || [], o = w?.o || boersenstart.erste.get(s);
  if (!w || !k) return null;
  if (heuteHandel() && jetzt() < auf) return { sprung: k.v, art: "vor", wann: "heute", danach: null };
  if (heuteHandel() && (o || jetzt() < auf + 600)) return o ? { sprung: (o * (1 + w.v)) / w.k - 1, art: "offen", wann: "heute", danach: k.kurs / o - 1 } : null;
  const [sprung, danach, t] = mitGrund(s)?.d.wa.e || [];
  return t ? { sprung, danach, art: "war", wann: damals(t) } : null;
}

const handelLaeuft = () => Boolean(standFrisch()) && ["vor", "offen"].includes(z.stand.ph);
/** So weit steht der Markt heute: solange gehandelt wird live am ETF gemessen (QQQ oder SPY), sonst am Index aus dem Stand. */
const marktVon = (etf) => ((handelLaeuft() && kursVon(etf)) || kursVon(z.stand?.i.find(([wort]) => (etf === "SPY" ? /S&P/ : /Nasdaq/).test(wort))?.[2]))?.v;
/** Für „Warum fällt Nvidia?“: Solange gehandelt wird, zählen die Live-Kurse. Abends und am Wochenende steht da, was das System zuletzt festgehalten hat. */
function bewegung(s) {
  const a = statistik.zu(s), [index = "QQQ", b = 1] = a?.b || [], [gruppenName = "", andere = []] = statistik.gruppe(s) || [], m = mitGrund(s), wa = m?.d.wa, { ph, bz: [auf] = [] } = z.stand || {};
  const fest = { marktName: index === "SPY" ? "S&P 500" : "Nasdaq", gruppenName, b, g: a?.g ?? 1, ueblich: a ? a.s / 100 : kalender.ueblich(s) || 0.02, sucht: z.fragen.get("aktie" + s)?.zustand === "laeuft" };
  if (!handelLaeuft()) return wa ? { ...fest, v: wa.g, war: true, wann: wa.n || !wa.e ? "nach Börsenschluss" : damals(wa.e[2]), markt: wa.m, gruppenName: wa.r?.[0] || "", gruppe: wa.r?.[1] || [], wa } : null;
  const k = kursVon(s), passt = wa && (ph === "offen" ? m.t >= auf : tag(m.t) === tag(jetzt())); // die Antwort von gestern erklärt nichts von heute
  return k && { ...fest, v: k.v, war: false, markt: marktVon(index) ?? (passt ? wa.m : undefined), gruppe: andere.map((x) => [x, kursVon(x)?.v]).filter(([, v]) => v !== undefined), wa: passt ? wa : null };
}
const amGrund = { bewegung, name: nameVon, uhr: (t) => uhr.format(t * 1000), tag: damals, ohneFinger: (tun) => ohneFinger(tun) };

const mitStatistik = { zu: (s) => statistik.zu(s), daten: () => statistik.daten, name: nameVon, schein: hebelVon, heute: heuteHandel, start: startVon };
const boersenuhr = new Boersenuhr(mitStatistik), starts = new Starts(mitStatistik);

/** Eine Seite mit den gezählten Zahlen, oben die Auswahl der Aktie. Sie bleibt stehen, wenn eine andere gewählt wird. */
function ansichtGezaehlt(name, seite, s) {
  const alle = z.stand?.w || Object.keys(statistik.daten?.aktien || {}).map((a) => ({ s: a, n: nameVon(a) })), aktie = alle.some((w) => w.s === s) ? s : hauptsache().aktie, teile = seite.seite(aktie);
  return el("article", { class: "gezaehlt" }, auswahl("Aktie wählen", [...alle].sort((a, b) => imFokus(b.s) - imFokus(a.s)).map((w) => [w.s, w.n]), aktie, (x) => waehlen(name, x)), teile || el("div", { class: "leer" }, el("p", null, "Die Zahlen dazu sind noch nicht da."),
    el("p", { class: "leise" }, "Das System rechnet sie jeden Sonntag aus alten Kursen aus und legt sie dann in die App.")));
}

const stimmung = new Stimmung(() => z.stand, wann);
const ansichtStimmung = () => el("article", null, stimmung.seite() || leererStand("Stimmung an der Börse"));

// ---------------------------------------------------------------- Frag die App (fragen.js, antworten.js, frageblatt.js)
/** Alles, was die App gerade weiß. Daraus kommen die Antworten, das System wird dafür nicht gefragt. */
function frageLage() {
  const { stand } = z, um = jetzt(), termine = kalender.daten?.k || [], boerse = termine.filter((t) => t.a === "b"), zeit = sitzung(stand?.bz, um, boerse);
  const gestartet = Math.max(0, ...(stand?.w || []).map((w) => mitGrund(w.s)?.d.wa.e?.[2] || 0));
  return {
    jetzt: um, stand, phase: phaseJetzt(), wach: Boolean(systemLaeuft()), unklar: nochUnklar(), zeiten: ZEITEN, aktien: stand?.w || [], aktie: hauptsache().aktie, kurs: kursVon, name: nameVon,
    eigene: neueste(eigene()), signale: standFrisch() ? neueste(stand.p) : [], imFokus, einsatz: z.einsatz, mitteilungen: mitteilungenAn(),
    termine, spruenge: (s) => kalender.spruenge(s), us: uszahlen.termine(), uz: uszahlen.uz, seitdem: (t) => uszahlen.seitdem("QQQ", t),
    zeit, danach: zeit && sitzung([zeit.auf, 0, zeit.zu], zeit.zu + 60, boerse), zuletzt: gestartet || zeit?.davor || 0, // davor kennt vergangene Feiertage nicht, das System schon
    statistik, hebel: hebelVon, start: startVon, bewegung, sucht: (s) => z.fragen.get("aktie" + s)?.zustand === "laeuft", markt: marktVon,
    waage: (s) => { const l = aufDieWaage(s); return { x: abwaegen(l), l }; },
    meldungen: z.meldungen, istNachricht, vonTrump, gut: (m) => ({ gut: 1, schlecht: -1 })[ueberschrift(m.h).urteil] || 0,
  };
}

/** Eigene Stücke für die Antworten: Ein Element kann nicht zugleich im Blatt und auf der Seite darunter stehen. */
const imBlatt = { halten: new Halten(aufDieWaage, () => Date.now() < finger.bis), uhr: new Boersenuhr(mitStatistik), starts: new Starts(mitStatistik), stimmung: new Stimmung(() => z.stand, wann), warum: new Map() };
/** Eine Aktie in einer Zeile. text: was statt der Kurslinie dabeisteht */
function aktienzeile(s, text = "") {
  const w = z.stand?.w.find((x) => x.s === s);
  return w && el("a", { class: "zeile", href: `#aktie=${s}` }, el("div", { class: "wer" }, el("b", null, w.n), el("small", null, text || lage(w) || s)), !text && kurslinie(w.m, w.v >= 0), el("div", { class: "was" }, preis(s), pille(s)));
}

const frageblatt = new Frageblatt({
  lage: frageLage, ohneFinger: (tun) => ohneFinger(tun),
  fassung: () => [z.stand?.t, uhr.format(Date.now()), z.meldungen.length, z.meldungen[0]?.i, fokusListe(), [...z.fragen].map(([k, f]) => k + f.zustand)],
  auf: () => { if (z.blatt !== "frage") { frageblatt.leeren(); blattZeigen("frage"); } },
  news: () => blattZeigen("news"),
  gezeichnet: (e) => { chartsZeichnen(e); lichterMalen(e); },
  /** Warum sie sich bewegt, weiß nur das System. Läuft es, fragt die App dort nach, und die Antwort ergänzt sich von selbst. */
  gefragt: (f) => {
    if (z.blatt !== "frage") blattZeigen("frage");
    $("blatt").scrollTop = 0;
    if (!systemLaeuft() || !["aktie", "warum", "starts"].includes(f.was)) return;
    for (const s of f.s.slice(0, 2)) if (!(Date.now() - z.fragen.get("aktie" + s)?.t < 90000)) frage("aktie", s);
  },
  karten: {
    zeile: aktienzeile,
    trade: (s) => { const p = selbstDrin(s); return p && trade(p); },
    signal: (s) => { const p = z.stand?.p.find((x) => x.s === s); return p && trade(p); },
    waage: (s) => selbstDrin(s) && mitKursen(imBlatt.halten.kachel(s), s, imBlatt.halten),
    gruende: (s) => selbstDrin(s) && mitKursen(imBlatt.halten.auszug(s), s, imBlatt.halten),
    warum: (s) => {
      if (!imBlatt.warum.has(s)) imBlatt.warum.set(s, new Warum(s, amGrund));
      grundZeigen(s, imBlatt.warum.get(s));
      return imBlatt.warum.get(s).element;
    },
    termine: (liste) => kalender.auszug(liste),
    meldungen: (ids) => ids.map((i) => z.meldungen.find((m) => m.i === i)).filter(Boolean).map((m) => karte(m, true)),
    uhr: (s) => imBlatt.uhr.karte(s),
    starts: (s) => imBlatt.starts.karte(s),
    stimmung: () => imBlatt.stimmung.karte(),
    fokus: (s) => fokusKnopf(s, "knopf breit", sternBild(), imFokus(s) ? `${nameVon(s)} ist im Fokus` : `${nameVon(s)} in den Fokus`),
    naechste: (liste) => el("div", { class: "karte liste" }, liste.map(([s, text]) => aktienzeile(s, text))),
    hebel: (liste) => el("div", { class: "karte" }, el("div", { class: "anteile" }, liste.map(([x, n, gewaehlt]) => {
      const balken = el("i");
      balken.style.width = `${n}%`;
      return el("div", { class: gewaehlt ? "hier" : "" }, el("span", null, `${x}x`), el("div", { class: "anteil", "aria-hidden": "true" }, balken), el("b", null, `${n} von 100`));
    }))),
  },
});
/** Der Weg dorthin auf der Startseite. Die Tastatur geht nur auf, wenn das Feld noch beim Antippen den Fokus bekommt. */
const fragezeile = el("button", { type: "button", class: "fragezeile", onclick: () => {
  frageblatt.leeren();
  blattOeffnen("frage");
  frageblatt.feld.focus();
} }, symbol("frage"), "Frag die App …");

// ---------------------------------------------------------------- Zeichnen und Navigation
const TABS = { start: ["Signale", "start", ansichtStart], aktien: ["Aktien", "aktien", ansichtAktien], trades: ["Trades", "trades", ansichtTrades], kalender: ["Kalender", "kalender", ansichtKalender], mehr: ["Mehr", "mehr", ansichtMehr] };
const EXTRA = { m: ansichtMeldung, aktie: ansichtAktie, halten: ansichtHalten, boersenstart: () => ansichtBoersenstart(), uszahlen: (t) => ansichtUSZahlen(t), stimmung: ansichtStimmung, uhr: (s) => ansichtGezaehlt("uhr", boersenuhr, s), starts: (s) => ansichtGezaehlt("starts", starts, s), installieren: ansichtInstallieren, code: ansichtCode, moment: ansichtMoment, fertig: ansichtFertig, mitteilungen: ansichtMitteilungen };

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

const kurz = { "S&P 500": "S&P" };
/** „Feiertag: Weihnachten · US-Börse öffnet am Mo um 15:30“ -> „US-Börse ab Mo 15:30“: So passt es in eine Zeile, den Rest sagt der Satz darunter. */
const boersenzeile = (l) => l.replace(/^.*US-Börse öffnet am (\S+) um (\d\d:\d\d)$/, "US-Börse ab $1 $2");
function kopfZeichnen() {
  const [name] = ort(), innen = z.schluessel && !["installieren", "code", "fertig", "mitteilungen"].includes(name), wach = Boolean(z.verbunden && systemLaeuft());
  document.body.dataset.ort = innen ? "innen" : "einrichten";
  document.body.dataset.system = systemLaeuft() ? "laeuft" : "schlaeft";
  if (!innen) return;
  const neuerStand = z.stand && jetzt() - z.stand.t < 40 * 60, werte = neuerStand && z.stand.i.length ? z.stand.i : MAERKTE;
  const offline = !z.verbunden && Date.now() - z.geoeffnet > 4000, letzter = z.stand && `${wann(z.stand.t)} Uhr`; // direkt nach dem Öffnen verbindet sie sich noch
  const zustand = (klasse) => el("span", { class: `zustand ${z.verbunden ? "an" : ""} ${klasse}` }, z.verbunden ? (wach ? "Live" : "Verbunden") : offline ? "Offline" : "Verbinde …");
  $("kopf").replaceChildren(el("div", { class: "kopfzeile" }, ...(TABS[name] ? [
    el("p", { class: `boerse ${wach ? "an" : ""}` }, offline ? (letzter ? `Offline, Stand von ${letzter}` : "Offline") : neuerStand ? boersenzeile(z.stand.l) : letzter ? `Letzter Stand: ${letzter}` : "Einen Moment …"), zustand("vorlesen"),
    el("div", { class: "werte" }, werte.map(([wort, , s]) => el("span", null, kurz[wort] || wort, " ", pille(s))))]
    : [el("button", { class: "zurueck", onclick: zurueck }, symbol("zurueck"), "Zurück"), zustand("")])));
}

/** Die Leiste unten bleibt immer dieselbe. Neu gebaut ginge ein Tipp verloren, der gerade läuft. */
const reiter = Object.entries(TABS).map(([k, [wort, bild]]) =>
  el("a", { href: "#" + k, onclick: () => {
    if (k !== ort()[0]) return;
    if (k === "kalender") kalender.waehlen("");
    if (!$("neues").hidden) zeichne(); // „1 neue Meldung“ steht da: auch gleich zeigen
    scrollTo({ top: 0, behavior: "smooth" });
  } }, symbol(bild), el("span", null, wort), el("i", { class: "zahl", hidden: true })));
function leisteZeichnen() {
  if (!$("leiste").firstChild) {
    $("leiste").append(el("div", { class: "reiter" }, reiter), el("button", { type: "button", class: "standknopf", "aria-label": "Stand jetzt", onclick: () => blattOeffnen() }, symbol("stand"), el("span", null, "Stand")));
  }
  const [name] = ort(), aktiv = ["aktie", "uhr", "starts"].includes(name) ? "aktien" : ["m", "boersenstart", "stimmung"].includes(name) ? "start" : name === "halten" ? "trades" : name === "uszahlen" ? "kalender" : name, offen = offene().length;
  Object.keys(TABS).forEach((k, i) => {
    if (k === aktiv) reiter[i].setAttribute("aria-current", "page");
    else reiter[i].removeAttribute("aria-current");
    if (k !== "trades") return;
    reiter[i].lastChild.hidden = !offen;
    reiter[i].lastChild.textContent = String(offen);
  });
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
  lichterMalen($("inhalt"));
  if (name !== "start") { document.body.dataset.licht = ""; return; }
  obenZeigen();
  satzEinpassen(); // der Satz kann sich geändert haben, während die Seite nicht zu sehen war
  for (const l of z.live) if (l.e === oben.satz) z.live.delete(l);
  for (const s of new Set(["^IXIC", hauptsache().aktie, ...offene().map((p) => p.s), ...zahlenAbend(z.stand, standVonHeute()).map((x) => x.s)])) z.live.add({ e: oben.satz, s, tun: obenZeigen });
}

/** Nach neuen Daten auffrischen. Liegt gerade ein Finger auf dem Bildschirm, wartet das einen Moment: Würde genau dann der Knopf darunter
 *  ersetzt, ginge der Tipp verloren. anlass: "tipp" = immer, "stand", "meldungen", "kopf" = nur die Kopfzeile, "kerzen" = 1-Minuten-Kerzen, "kalender". */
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
  blattZeichnen();
  if (!z.schluessel || ["installieren", "code", "fertig"].includes(name) || (name === "mitteilungen" && anlass !== "abo")) return;
  if (anlass === "kopf") {
    halten.sichtbare(); // auch die Uhrzeit liegt auf der Waage
    boersenuhr.sichtbare();
    return kopfZeichnen();
  }
  if (anlass === "kerzen" && name !== "aktie") return name === "start" ? obenZeigen() : undefined;
  if (name === "kalender" && !["kalender", "tipp"].includes(anlass) && !kalender.vonGestern()) return kopfZeichnen();
  if (anlass === "kalender" && !["kalender", "start", "aktie", "halten", "uszahlen"].includes(name)) return;
  if (name === "aktie") {
    kopfZeichnen();
    return z.aktieAuffrischen?.();
  }
  if (name === "halten") {
    kopfZeichnen();
    return z.haltenAuffrischen?.();
  }
  if (name === "boersenstart" && !["stand", "tipp"].includes(anlass)) return kopfZeichnen(); // die Kurse gehen von selbst mit
  if (name === "uszahlen" && !["kalender", "tipp"].includes(anlass) && uszahlen.oben.isConnected) {
    uszahlen.auffrischen();
    return kopfZeichnen();
  }
  if (["uhr", "starts"].includes(name) && anlass !== "statistik" && $("inhalt").querySelector(".aktienwahl")?.childElementCount) { // Sie bleibt stehen, nur die Zahlen gehen mit
    if (name === "starts" && starts.titel.isConnected) starts.auffrischen();
    boersenuhr.sichtbare();
    return kopfZeichnen();
  }
  if (name === "stimmung" && (anlass !== "stand" || (stimmung.oben.isConnected && stimmung.seite()))) return kopfZeichnen(); // der Zeiger schwenkt zum neuen Wert, statt neu anzufangen
  if (name === "m" && anlass !== "tipp" && !(anlass === "meldungen" && $("inhalt").querySelector(".leer"))) return;
  if (name === "start" && anlass === "meldungen" && scrollY > 250) {
    kopfZeichnen();
    $("neues").replaceChildren(symbol("zurueck", "symbol auf"), z.neue === 1 ? "1 neue Meldung" : `${z.neue} neue Meldungen`);
    $("neues").hidden = !z.neue;
    return;
  }
  if (name === "start" && anlass === "stand") stimmung.karte(); // der Zeiger geht auch mit, wenn die Seite unten sonst stehen bleibt
  if (name === "start" && ["stand", "kalender"].includes(anlass) && scrollY > 250) return kopfZeichnen();
  if (name === "mehr" && document.activeElement?.closest("#inhalt details, #inhalt .schalter")) return kopfZeichnen();
  const auf = "details:not(.klappe)", offen = [...$("inhalt").querySelectorAll(auf)].map((d) => d.open), hoehe = scrollY; // die Klappen im Kalender merken es sich selbst
  zeichne();
  $("inhalt").querySelectorAll(auf).forEach((d, i) => { d.open = offen[i] || false; });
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
  if ($("blatt").open) $("blatt").close();
  if (name !== "aktie") z.aktieAuffrischen = null;
  if (name !== "halten") z.haltenAuffrischen = null;
  if (name === "kalender" && s) kalender.waehlen(s);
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
  if (!systemLaeuft()) return;
  if (name === "start" && hauptsache().aktie) minutenHolen(hauptsache().aktie, true); // für das Licht unter dem Satz
  if (name !== "aktie") return;
  if (!f || Date.now() - f.t > 90000) frage("aktie", s);
  minutenHolen(s);
}

/** 1-Minuten-Kerzen lädt das System erst, wenn sie jemand sehen will. */
function minutenHolen(s, immer = false) {
  const f = z.fragen.get(`kerzen${s} 1`);
  if ((immer || z.takt === 1) && systemLaeuft() && (!f || ["stumm", "fehler"].includes(f.zustand) || Date.now() - f.t > 60000)) frage("kerzen", s + " 1");
}

function zurueck() {
  if (z.schritte > 1) history.back();
  else location.replace("#start");
}

let wegMit = 0;
function melde(text, ziel = "") {
  const h = $("hinweis");
  const { emoji, titel: wort } = ueberschrift(text), inhalt = [emoji && zeichenBild(emoji), el("span", null, wort)];
  h.replaceChildren(ziel ? el("a", { href: ziel, onclick: () => { h.hidden = true; } }, inhalt) : el("div", null, inhalt));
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
      neuZeichnen("kerzen");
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
    if (z.frischSeit && m.t > z.frischSeit && !mitteilungenAn()) melde(vonTrump(m) ? m.h.replace(/^\S+ /, "🗣 Trump: ") : m.h, "#m=" + m.i);
  }
  if (kennung) await S.setze("letzte", kennung);
  meldungenLaden(neu, anlass);
}

let ladeWecker = null, ladeAnlass = "", ladeNeue = 0;
function meldungenLaden(neu = 0, anlass = "meldungen") {
  ladeNeue += neu; // zählt erst mit der neuen Liste: Wechselt gerade jemand den Reiter, zeichnet der noch die alte
  if (ladeAnlass !== "fragen") ladeAnlass = anlass;
  ladeWecker ??= setTimeout(async () => { // viele auf einmal: nur einmal zeichnen
    ladeWecker = null;
    anlass = ladeAnlass;
    neu = ladeNeue;
    [ladeAnlass, ladeNeue] = ["", 0];
    const alt = new Set(z.meldungen.filter((m) => !m.gelesen).map((m) => m.i));
    z.meldungen = (await S.alle()).filter((m) => m.h);
    for (const m of z.meldungen) if (alt.has(m.i)) m.gelesen = 0; // „neu“ bleibt stehen, solange die App offen ist
    z.neue += neu;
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

function statistikAnnehmen(daten) {
  if (!statistik.annehmen(daten)) return;
  S.setze("statistik", statistik.daten);
  if (z.blatt === "frage" || ["aktie", "aktien", "uhr", "starts", "boersenstart"].includes(ort()[0])) neuZeichnen("statistik");
}

function kalenderAnnehmen(daten) {
  if (!kalender.annehmen(daten)) return;
  S.setze("kalender", kalender.daten);
  neuZeichnen("kalender");
}

const stromStarten = () => strom.starten([...new Set([...(z.stand?.w || []).map((w) => w.s), ...(z.stand?.i || []).map((i) => i[2]), ...MAERKTE.map((m) => m[2])])]);

/** Auf der Startseite müsste ein Countdown dazukommen oder verschwinden. */
const countdownFaellig = () => ort()[0] === "start" && (boersenstart.faellig() || uszahlen.faellig());

async function sichtbar() {
  if (!z.kanal || !z.schluessel || document.hidden) return;
  z.geoeffnet = Date.now();
  if (countdownFaellig()) neuZeichnen("stand"); // Das Handy war länger in der Tasche
  navigator.clearAppBadge?.().catch(() => {});
  z.frischSeit = jetzt() - 5;
  stromStarten();
  meldungenLaden();
  hallo().catch(() => {}); // klappt es nicht, dann beim nächsten Öffnen
  setTimeout(() => neuZeichnen(systemLaeuft() ? "kopf" : "stand"), 5050); // jetzt ist es klar (nochUnklar): Es schläft, oder es fehlt das Netz
  pushNachholen();
  aktieFragen(); // war die App länger zu, fehlen im Chart sonst Kerzen
  if (Date.now() - z.versionGesucht > 3600e3) { // lange im Hintergrund: Gibt es inzwischen eine neue Version?
    z.versionGesucht = Date.now();
    z.reg?.update?.().catch(() => {});
  }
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
  const { fokus, waechter } = z;
  if (!z.abo) return z.kanal.senden("hallo/" + z.kennung, { typ: "hallo", id: z.kennung, fokus, waechter });
  const j = z.abo.toJSON();
  await z.kanal.senden("abo/" + z.kennung, { typ: "abo", neu, aus: z.aus, kennt: Object.keys(ARTEN), fokus, waechter, ...(z.vorher ? { vorher: z.vorher } : {}), abo: { endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth } }, ABO_GUELTIG);
  if (z.angemeldet !== z.kennung) {
    z.angemeldet = z.kennung;
    S.setze("angemeldet", z.kennung);
    neuZeichnen("abo");
  }
}

// ---------------------------------------------------------------- Mitteilungen
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

const DIENST = APPLE ? "Apple" : "Google", MELDET_AN = `Erlaubt. ${DIENST} meldet dein Handy gerade an.`, FRAGE_KOMMT = APPLE ? "Dein Handy fragt gleich nach. Tippe dann auf „Erlauben“."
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

/** Bei Google hakt es oft nur kurz. Und das iPhone sagt gleich nach „Erlauben“ manchmal noch „nicht erlaubt“ (gesehen im Simulator, iOS 26.5).
 *  Ist es erlaubt, braucht ein neuer Versuch auch dort kein Antippen mehr. */
async function anmeldenMitGeduld() {
  const seit = Date.now();
  for (let nr = 1; ; nr += 1) {
    try {
      const abo = await anmelden();
      notiere("Anmeldung", "klappt", seit);
      return abo;
    } catch (e) {
      notiere("Anmeldung", `${e.name}, ${e.message}`, seit);
      if (nr === 3 || Notification.permission !== "granted") throw e;
      if (e.name === "InvalidStateError") await (await z.reg.pushManager.getSubscription())?.unsubscribe(); // alte Anmeldung mit anderem Schlüssel
      else await warte(nr * 1500);
    }
  }
}

/** Android und Computer: erst die Frage, dann die Anmeldung bei Google. Getrennt, damit klar ist, was von beidem hängt. */
async function fragenUndAnmelden() {
  const seit = Date.now();
  if (Notification.permission !== "granted") {
    const wort = await Notification.requestPermission();
    notiere("Frage", wort, seit);
    if (wort !== "granted") throw new DOMException(wort, "NotAllowedError");
  }
  z.reg ||= await navigator.serviceWorker.ready;
  if (!z.konfig) await z.nachgesehen;
  return anmeldenMitGeduld();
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
  const frage = (APPLE ? anmeldenMitGeduld() : fragenUndAnmelden()).then(async (abo) => {
    z.hakt = "";
    if (z.abo?.endpoint === abo.endpoint) { // ein früherer Versuch hat es doch noch geschafft, oder sie waren nur im Handy ausgeschaltet
      if (!still && !warenAn) melde("✅ Mitteilungen sind an.");
      return;
    }
    await aboMerken(abo);
    const laut = !still || !z.still;
    if (laut) melde("✅ Mitteilungen sind an.");
    if (laut) z.reg.showNotification("✅ Mitteilungen sind an", { body: "Ab jetzt kommen Signale, Alarme und News direkt hier an.", icon: "icons/ausbruch-256.png", badge: "icons/ausbruch-zeichen.png", tag: "einrichtung", data: { url: "./#start" } }).catch(() => {});
    neuZeichnen("abo");
    await hallo(!still || !z.angemeldet).catch(() => melde("Mitteilungen sind erlaubt. Die Anmeldung schicke ich ab, sobald du wieder online bist."));
  }).catch(async (e) => {
    if (z.still || z.fragt !== frage) return; // der Hinweis zum Antippen steht noch da
    if (e.name === "InvalidStateError") { // alte Anmeldung mit anderem Schlüssel
      await (await z.reg.pushManager.getSubscription())?.unsubscribe();
      melde("Bitte noch einmal tippen.");
    } else if (e.name === "NotAllowedError" && Notification.permission !== "granted") {
      const lage = Notification.permission;
      z.hakt = APPLE ? "" : lage === "default" ? "weg" : lage === "denied" && Date.now() - seit < 1000 ? "aus" : ""; // so schnell tippt niemand: Das Handy hat gar nicht gefragt
      if (!APPLE || lage !== "default") melde("Mitteilungen wurden nicht erlaubt.");
      else if (ort()[0] !== "fertig") melde(NICHT_GEFRAGT); // dort steht es unter dem Knopf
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
    letzte, beiDaten: aufnehmen, beiStand: standAnnehmen, beiKalender: kalenderAnnehmen, beiStatistik: statistikAnnehmen, beiVerbindung: (an) => { if (z.verbunden !== an) { z.verbunden = an; neuZeichnen("kopf"); } },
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
  addEventListener("scroll", () => $("kopf").classList.toggle("fest", scrollY > 6), { passive: true });
  setInterval(() => {
    if (!z.schluessel || document.hidden) return;
    neuZeichnen(countdownFaellig() ? "stand" : "kopf");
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

  const [schluessel, stand, aus, kennung, vorher, angemeldet, takt, fokus, einsatz, scheine, waechter, weg, konfig, termine, gezaehlt, kennt] = await Promise.all(
    ["schluessel", "stand", "aus", "kennung", "vorher", "angemeldet", "takt", "fokus", "einsatz", "scheine", "waechter", "handel", "konfig", "kalender", "statistik", "kennt"].map((n) => S.wert(n).catch(() => null)));
  Object.assign(z, { stand: stand || null, aus: aus || [], kennung: kennung || "", vorher: vorher || "", angemeldet: angemeldet || "", takt: takt || 5,
    fokus: fokus || z.fokus, einsatz: einsatz || z.einsatz, scheine: scheine || {}, waechter: STUFEN[waechter] ? waechter : z.waechter, konfig });
  handel.weg = weg || "";
  // Diese Schalter kamen später dazu: Wer keine Nachrichten will, will auch das nicht (so hält es auch das System, siehe _anmelden)
  const dazu = ["trump", "wache"].filter((art) => !kennt?.includes(art));
  if (z.aus.includes("news") && dazu.length) S.setze("aus", (z.aus = [...new Set([...z.aus, ...dazu])]));
  if (kennt?.length !== Object.keys(ARTEN).length) S.setze("kennt", Object.keys(ARTEN));
  if (schluessel) z.schluessel = schluessel; // sofort den letzten Stand zeigen
  else z.linkPruefen = Boolean(LINKCODE) && (!HANDY || INSTALLIERT);
  kalender.annehmen(termine);
  statistik.annehmen(gezaehlt);
  if (ort()[0] === "kalender") kalender.waehlen(ort()[1]);
  z.meldungen = schluessel ? (await S.alle()).filter((m) => m.h) : [];
  zeichne();
  // Die Leitung steht sofort, mit den zuletzt geladenen Adressen. Ob sich daran etwas geändert hat, sieht die App nebenher nach (auch wenn GitHub trödelt)
  z.nachgesehen = konfigLaden().then((k) => { z.konfig = k; }, () => {}); // offline: mit dem gespeicherten Schlüssel weiter
  if (z.linkPruefen) ausLink(); // rechnet schon, während der Rest lädt

  if ("serviceWorker" in navigator) {
    let schonDa = Boolean(navigator.serviceWorker.controller);
    z.versionGesucht = Date.now();
    navigator.serviceWorker.addEventListener("controllerchange", () => { // eine neue Version hat übernommen: gleich zeigen, außer es wird gerade getippt
      if (schonDa && Date.now() - z.versionGesucht < 20000 && !document.activeElement?.matches("input")) location.reload();
      schonDa = true;
    });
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
