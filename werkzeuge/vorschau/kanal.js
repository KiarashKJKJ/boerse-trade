// Vorschau: spielt das System nach, ohne Internet. Dieselbe Schnittstelle wie der echte Kanal.
import daten from "./daten.js";
import { KURSE } from "./kurse.js";

const jetzt = () => Math.floor(Date.now() / 1000), warte = (ms) => new Promise((r) => setTimeout(r, ms));
const zahl = (x, n = 2) => x.toLocaleString("de-DE", { minimumFractionDigits: n, maximumFractionDigits: n });
const vorzeichen = (x, n = 0) => (x < 0 ? "−" : "+") + zahl(Math.abs(x), n);
const uhr = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit" });
const aktie = (s) => daten.aktien.find((a) => a.s === s), veraenderung = (a) => (KURSE.get(a.s) / a.k) * (1 + a.v) - 1;
/** Chart so verschieben, dass die letzte Kerze von jetzt ist (oder von damals, als die Meldung kam: vor so vielen Sekunden). */
function verschoben(c, vor = 0) {
  if (!c) return c;
  const um = Math.floor((Date.now() / 60000 - vor / 60 - daten.minute) / c.m) * c.m;
  return { ...c, t: c.t + um, z: c.z.map(([i, t]) => [i, t + um]), p: c.p.map(([t, ...rest]) => [t + um, ...rest]) };
}

/** Von allein ausgedacht, aber zur selben ISIN immer derselbe Schein. */
function beispielschein(s, isin) {
  const wuerfel = [...isin].reduce((x, z) => (x * 31 + z.charCodeAt(0)) % 9973, 7), r = isin.at(-1) % 2 ? "LONG" : "SHORT", vz = r === "LONG" ? 1 : -1;
  const ko = KURSE.get(s) * (1 - vz * (0.012 + (wuerfel % 13) / 1000));
  return { i: isin, s, r, ko, b: ko, hs: ["HSBC", "Société Générale", "UBS", "Vontobel"][wuerfel % 4] };
}

/** Die ausgedachten Termine auf die Werktage ab heute verteilen. */
function termine() {
  const tage = [];
  for (let t = Date.now(); tage.length < 70; t += 864e5) if (new Date(t).getUTCDay() % 6) tage.push(new Date(t).toISOString().slice(0, 10));
  return { t: jetzt(), bis: tage.at(-1), k: daten.termine.map(([tag, t]) => ({ d: tage[tag], ...t })), q: daten.spruenge, i: daten.isin, m: daten.ueblich };
}

/** So sieht eine Mitteilung auf dem Handy aus: kommt von oben herein und führt zur Meldung. */
export function mitteilung(titel, text, ziel) {
  document.getElementById("mitteilung")?.remove();
  const zeile = (name, inhalt) => Object.assign(document.createElement(name), { textContent: inhalt });
  const a = Object.assign(document.createElement("a"), { id: "mitteilung", href: ziel }), bild = Object.assign(document.createElement("img"), { src: "icons/ausbruch-256.png", alt: "" }), inhalt = document.createElement("div");
  inhalt.append(zeile("small", "SIGNALE · jetzt"), zeile("b", titel), zeile("p", text));
  a.append(bild, inhalt);
  a.addEventListener("click", () => a.remove());
  document.body.append(a);
  setTimeout(() => a.remove(), 7000);
}

export class Kanal {
  constructor(server, relays, schluessel, { beiDaten, beiStand, beiKalender, beiVerbindung }) {
    Object.assign(this, { beiDaten, beiStand, beiKalender, beiVerbindung, selbst: [], signale: daten.offen.map((p) => ({ ...p, t: jetzt() - p.vor })), nr: 0, kennung: "" });
  }

  async verbinden() {
    this.beiVerbindung(true);
    this.stand();
    clearInterval(this.takt);
    this.takt = setInterval(() => this.stand(), 15000);
    if (this.da) return;
    this.da = true;
    this.beiKalender(termine());
    await this.beiDaten(daten.meldungen.map((m) => ({ ...m, t: jetzt() - m.vor, c: verschoben(m.c, m.vor), gelesen: m.vor > 600 ? 1 : 0 })), "");
    await warte(14000);
    const m = { ...daten.spaeter, i: "spaeter", t: jetzt(), c: verschoben(daten.spaeter.c) };
    await this.beiDaten([m], "");
    mitteilung(m.h, m.x.split("\n")[0], "#m=spaeter");
  }

  trennen() { clearInterval(this.takt); }
  pruefen() {}

  gewinn(p) {
    const kurs = KURSE.get(p.s), r = Math.max(-1, p.h * (p.r === "SHORT" ? -1 : 1) * (kurs / p.e - 1) - 0.015);
    return { ...p, k: kurs, p: r, u: r * (p.b || 50), w: "$", b: p.b || 50 };
  }

  stand() {
    for (const p of this.selbst) p.mx = (p.r === "SHORT" ? Math.min : Math.max)(p.mx ?? p.e, KURSE.get(p.s)); // bester Kurs seit dem Kauf, für den Gewinn-Wächter
    const w = daten.aktien.map((a) => ({ ...a, k: KURSE.get(a.s), v: veraenderung(a), m: [...a.m.slice(0, -1), KURSE.get(a.s)] }));
    this.beiStand({ ...daten.stand, t: jetzt(), sm: [jetzt() - 300, ...daten.stimmung], w, i: daten.indizes, sp: daten.fokus, spb: "2099-12-31", p: this.signale.map((p) => this.gewinn(p)), dr: this.selbst.map((p) => ({ ...this.gewinn(p), an: this.kennung.slice(0, 6) })), d: [this.kennung.slice(0, 6)] });
  }

  async senden(fach, d) {
    this.kennung = d.id || fach.split("/")[1] || this.kennung;
    if (d.typ === "frage") this.antworten(d);
    else if (!this.gemeldet) { this.gemeldet = true; setTimeout(() => this.stand(), 300); }
  }

  async antworten(d) {
    await warte(900);
    if (d.name === "tipp") return this.raus(d.arg.split(" ")[1]);
    if (d.name === "kauf") return this.kauf(...d.arg.split(" "), d.d);
    if (d.name === "schein") return this.schein(d.id, ...d.arg.split(" "));
    if (d.name === "kerzen") return this.beiDaten([{ i: `antwort${++this.nr}`, t: jetzt(), a: "antwort", an: d.id, fr: "kerzen", s: d.arg.split(" ")[0], h: "1-Minuten-Kerzen", c: verschoben(aktie(d.arg.split(" ")[0]).c1) }], "");
    const a = aktie(d.arg), fertig = { ...(d.name === "aktie" ? this.details(a) : daten.antworten[d.name]) };
    const m = { i: `antwort${++this.nr}`, t: jetzt(), a: "antwort", an: d.id, fr: d.name, ...fertig, h: fertig.h.replace("{uhr}", uhr.format(Date.now())), c: verschoben(fertig.c), ...(fertig.cc ? { cc: fertig.cc.map((c) => verschoben(c)) } : {}) };
    if (d.name === "test") return mitteilung(m.h, m.x, "#start");
    this.beiDaten([m], "");
  }

  details(a) {
    const kurs = KURSE.get(a.s), offen = this.signale.find((p) => p.s === a.s);
    const x = offen ? `💼 Offenes Signal: ${offen.r === "SHORT" ? "Short" : "Long"}, Zertifikat ca. ${vorzeichen(this.gewinn(offen).p * 100)} %\nStop ${zahl(offen.st)} $ · Ziel ${zahl(offen.z)} $`
      : `🟢 Long über ${zahl(a.l)} $ · 🔴 Short unter ${zahl(a.h)} $` + (a.f ? `\nFür ${a.r === "SHORT" ? "Short" : "Long"} ${a.f}` : "");
    return { h: `🔎 ${a.n} ${vorzeichen(veraenderung(a) * 100, 1)} %`, x: `Kurs ${zahl(kurs)} $ (heute)\n${x}\n📰 ${a.schlagzeile}`, s: a.s, c: a.c, cc: a.cc };
  }

  schein(an, s, isin) {
    const d = beispielschein(s, isin);
    this.beiDaten([{ i: `antwort${++this.nr}`, t: jetzt(), a: "antwort", an, fr: "schein", s, h: `✅ ${aktie(s).n} ${d.r === "LONG" ? "Long" : "Short"} von ${d.hs} (Beispiel)`,
      x: "In dieser Vorschau sind die Zahlen ausgedacht. In der echten App sucht das System sie heraus.", d }], "");
  }

  /** „Ich bin drin“ mit eigenen Zahlen, ganz ohne oder als Änderung. Gerechnet wird wie in signal_system/bedienung.py. */
  kauf(s, r, { e, ko, b, h, g } = {}) {
    const a = aktie(s), alt = this.selbst.find((p) => p.s === s), vz = r === "SHORT" ? -1 : 1;
    e ||= KURSE.get(s);
    h ||= ko ? e / Math.abs(e - (b || ko)) : a.x;
    ko ||= e * (1 - vz / h);
    this.selbst = [...this.selbst.filter((p) => p !== alt), { s, n: a.n, r, e, h, ko, t: alt?.t ?? jetzt(), b: g || alt?.b, st: e * (1 - vz * Math.min(0.5 / h, 0.5 * Math.abs(1 - ko / e))), z: e * (1 + (vz * 0.5) / h) }];
    if (!alt) setTimeout(() => this.zwischenstand(s), 15000);
    this.stand();
  }

  raus(s) {
    this.selbst = this.selbst.filter((p) => p.s !== s);
    this.stand();
  }

  /** Den Stand zur eigenen Position gibt es im echten Betrieb alle 5 Minuten, hier zum Zeigen schon nach ein paar Sekunden. */
  zwischenstand(s) {
    const p = this.selbst.find((x) => x.s === s), g = p && this.gewinn(p);
    if (p) mitteilung(`💼 ${p.n} ${p.r === "SHORT" ? "Short" : "Long"}: ca. ${vorzeichen(g.p * 100)} % (${vorzeichen(g.u)} €)`, `Kurs ${zahl(g.k)} $ · Knock-out etwa ${zahl(p.ko)} $: noch ${zahl(Math.abs(g.k / p.ko - 1) * 100, 1)} %`, "#aktie=" + s);
  }
}
