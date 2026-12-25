// „Dein Schein“ auf der Seite einer Aktie: ISIN und Einsatz eintippen, Knock-out, Kurs und Hebel sucht das System heraus.
// Das Formular ist je Aktie immer dasselbe Element. Sonst wäre mit jedem frischen Stand weg, was gerade getippt wird.
import { el, symbol, textbild } from "./ansicht.js";
import { zahl } from "./chart.js";

const GEDULD = 25000; // ms: So lange dauert das Nachschlagen höchstens, meist sind es ein paar Sekunden
const NACHFRAGEN = 12000; // ms: Keine Antwort? Vielleicht ging sie verloren, dann noch einmal fragen

/** Ist der eingetragene Kauf p schon der, der zur Zeit t angetippt wurde? p.q ist die Quittung vom System. Fehlt sie, läuft es noch mit der
 *  Fassung von vorher: Dann müssen Einsatz und Knock-out stimmen. */
export function quittiert(p, { r, g, ko, t }) {
  if (p.r !== r) return false;
  return p.q === undefined ? (!g || Math.abs(p.b - g) < 0.01) && (!ko || Math.abs(p.ko - ko) < 0.01) : p.q >= t - 0.001;
}

/** „1.234,50“, „141.7“ oder „50 €“ als Zahl, null = keine. Ein Punkt vor genau drei Ziffern trennt die Tausender („1.234“), außer die
 *  Zahl läge damit viel weiter weg von der, die ungefähr zu erwarten ist. */
export function zahlAus(text, ungefaehr = null) {
  const t = String(text).replace(/[^\d.,]/g, "").replace(/^[.,]+|[.,]+$/g, "");
  if (!t) return null;
  const trenner = t.match(/[.,]/g) || [], stelle = Math.max(t.lastIndexOf(","), t.lastIndexOf("."));
  const ganz = Number(t.replace(/[.,]/g, "")), mitKomma = stelle < 0 ? ganz : Number(`${t.slice(0, stelle).replace(/[.,]/g, "")}.${t.slice(stelle + 1)}`);
  if (!/^[1-9]\d{0,2}([.,])\d{3}(\1\d{3})*$/.test(t) || (trenner.length === 1 && trenner[0] === ",")) return mitKomma;
  return ungefaehr && Math.abs(Math.log(mitKomma / ungefaehr)) < Math.abs(Math.log(ganz / ungefaehr)) ? mitKomma : ganz;
}

/** Die letzte Stelle einer ISIN. */
function pruefziffer(k) {
  const ziffern = [...[...k].map((z) => parseInt(z, 36)).join("")].reverse();
  const summe = ziffern.reduce((s, z, i) => { const x = z * (i % 2 ? 1 : 2); return s + (x > 9 ? x - 9 : x); }, 0);
  return String((10 - (summe % 10)) % 10);
}

/** Die ISIN aus dem, was jemand tippt oder einfügt, leer = keine gültige. Genau wie isin_aus in signal_system/scheine.py. */
export function isinAus(text) {
  const t = String(text).slice(0, 300).toUpperCase();
  for (let k of [...t.split(/[^A-Z0-9]+/).filter((x) => /^[A-Z]{2}.{10}$/.test(x)), t.replace(/[^A-Z0-9]/g, "")]) {
    const wkn = k.length === 6 && /\d/.test(k);
    if (wkn) k = "DE000" + k;
    if (k.startsWith("DE")) k = "DE" + k.slice(2).replace(/O/g, "0").replace(/I/g, "1"); // beides gibt es in deutschen Nummern nicht
    if (wkn) k += pruefziffer(k);
    if (/^[A-Z]{2}[A-Z0-9]{9}\d$/.test(k) && k.at(-1) === pruefziffer(k.slice(0, -1))) return k;
  }
  return "";
}

const alsText = { g: (x) => zahl(x, x % 1 ? 2 : 0), e: (x) => zahl(x), ko: (x) => zahl(x), h: (x) => zahl(x, x < 10 ? 1 : 0) };

export class Schein {
  /** app: was das Formular von der App braucht (siehe „Dein Schein“ in app.js). */
  constructor(s, app) {
    Object.assign(this, { s, app, kurs: null, p: null, selbst: new Set() });
    const w = app.waehrung(s), knopf = (klasse, tun, ...inhalt) => el("button", { type: "button", class: "knopf " + klasse, onclick: tun }, ...inhalt);
    const feld = (name, wahl) => (this[name] = el("input", { type: "text", id: `${name}-${s}`, autocomplete: "off", autocorrect: "off", spellcheck: "false", ...wahl }));
    const zahlfeld = (name, wort) => {
      const f = feld(name, { inputmode: "decimal", enterkeyhint: "done" });
      // Antippen leert das Feld, der alte Wert steht grau dahinter. Nur markieren reicht nicht: Das iPhone setzt danach oft noch die
      // Schreibmarke, und aus 50 würde 5020.
      f.addEventListener("focus", () => { f.placeholder = f.value; f.value = ""; });
      f.addEventListener("input", () => { f.placeholder = ""; this.getippt(name); });
      f.addEventListener("blur", () => {
        if (f.placeholder) f.value = f.placeholder; // nur angetippt, nichts geschrieben
        else if (!f.value.trim()) this.selbst.delete(name);
        f.placeholder = "";
        this.rechnen();
      });
      return el("div", { class: "feld" + (name === "g" ? "" : " mehr") }, el("label", { for: f.id }, wort), f);
    };
    feld("isin", { autocapitalize: "characters", enterkeyhint: "search", placeholder: "DE000…" });
    this.isin.addEventListener("input", (e) => this.isinGetippt(e.inputType === "insertFromPaste"));
    this.isin.addEventListener("change", () => this.isinGetippt(true));
    this.isin.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); this.isinGetippt(true); this.isin.blur(); } });

    this.titel = el("h2");
    this.marke = el("span", { class: "marke" });
    this.einleitung = el("p", { class: "leise" });
    this.antwortfeld = el("div", { class: "fund", role: "status" });
    this.wahl = el("div", { class: "takte zwei", role: "group", "aria-label": "Richtung" }, [["LONG", "hoch", "Long"], ["SHORT", "runter", "Short"]].map(([r, bild, wort]) =>
      el("button", { type: "button", daten: { r }, onclick: () => { this.r = r; this.rechnen(); this.sagen(this.richtung === r ? "" : this.falscheSeite()); } }, symbol(bild), wort)));
    this.fehler = el("p", { class: "fehler", role: "alert" });
    this.fertig = el("button", { type: "submit", class: "knopf haupt" });
    this.ohne = knopf("breit leise", () => { this.hand = true; this.zeichnen(); this.ko.focus(); }, "Ohne ISIN: Knock-out selbst eintippen");
    this.zurueck = knopf("breit leise", () => { this.leeren(); this.zeigen(this.p); }, "Abbrechen");
    this.fuss = el("p", { class: "leise mehr" }, "Zeigt Trade Republic etwas anderes, tippe es einfach über. Der Aktienkurs läuft mit, bis du ihn änderst.");
    this.element = el("form", { class: "karte schein", onsubmit: (e) => { e.preventDefault(); this.absenden(); } },
      el("header", null, this.titel, this.marke), this.einleitung,
      el("div", { class: "feld" }, el("label", { for: this.isin.id }, "ISIN aus Trade Republic"),
        el("div", { class: "mit-knopf" }, this.isin, navigator.clipboard?.readText && knopf("", () => this.einfuegen(), "Einfügen"))),
      this.antwortfeld,
      el("div", { class: "felder-paar" }, zahlfeld("g", "Einsatz (€)"), zahlfeld("ko", `Knock-out (${w})`), zahlfeld("e", `Aktienkurs beim Kauf (${w})`), zahlfeld("h", "Hebel (ungefähr)")),
      this.wahl, this.fehler, this.fertig, this.fuss, this.ohne, this.zurueck);
    this.leeren();
  }

  leeren() {
    clearTimeout(this.wecker);
    // schein: was das System gefunden hat · hand: auch ohne ISIN · fest: Werte vom eingetragenen Kauf · gefragt: die letzte ISIN
    // sucht/wartet: Die Antwort kommt gleich / sobald das System wach ist · fremd: Der Schein gehört zu dieser anderen Aktie
    Object.assign(this, { schein: null, hand: false, fest: {}, r: "", gefragt: "", sendet: null, offen: false });
    this.ergebnis();
    this.selbst.clear();
    this.isin.value = "";
    this.fehler.textContent = "";
  }

  // ------------------------------------------------------------ Was in den Feldern steht
  /** Der Wert eines Feldes: selbst getippt, vom eingetragenen Kauf, sonst von allein (Kurs live, Knock-out aus dem Schein, Hebel gerechnet). */
  wert(name) {
    if (this.selbst.has(name)) return zahlAus(this[name].value || this[name].placeholder, name === "ko" || name === "e" ? this.kurs : null);
    if (this.fest[name]) return this.fest[name];
    if (name === "g") return this.app.einsatz();
    if (name === "e") return this.kurs;
    if (name === "ko") return this.schein?.ko ?? null;
    const e = this.wert("e"), basis = (!this.selbst.has("ko") && this.schein?.b) || this.wert("ko"); // Der Schein ist so viel wert, wie der Kurs vom Basispreis weg ist
    return e && basis && e !== basis ? e / Math.abs(e - basis) : null;
  }

  get richtung() {
    const e = this.wert("e"), ko = this.wert("ko");
    return this.schein?.r || (ko && e && ko !== e ? (ko < e ? "LONG" : "SHORT") : this.r);
  }

  /** Neuer Kurs der Aktie. */
  tick(k) {
    this.kurs = k?.kurs ?? null;
    this.rechnen();
  }

  rechnen() {
    for (const name of ["g", "e", "ko", "h"]) {
      const f = this[name];
      if (this.selbst.has(name) || document.activeElement === f) continue;
      const x = this.wert(name), text = x ? alsText[name](x) : "";
      if (f.value !== text) f.value = text;
    }
    const r = this.richtung;
    this.marke.hidden = !r;
    this.marke.className = "marke " + (r === "SHORT" ? "runter" : "hoch");
    this.marke.textContent = r === "SHORT" ? "Short" : r ? "Long" : "";
    for (const k of this.wahl.children) k.setAttribute("aria-pressed", String(k.dataset.r === r));
    this.app.gerechnet(this.s);
  }

  getippt(name) {
    this.selbst.add(name);
    if (name === "e" || name === "ko") delete this.fest.h; // der Hebel folgt
    this.sagen("");
    this.rechnen();
  }

  sagen(text) { this.fehler.textContent = text; }

  falscheSeite() { return "Der Knock-out liegt auf der falschen Seite: bei Long unter dem Aktienkurs beim Kauf, bei Short darüber."; }

  // ------------------------------------------------------------ ISIN nachschlagen
  ergebnis(neu = {}) {
    clearTimeout(this.wecker);
    Object.assign(this, { sucht: "", wartet: "", langsam: false, text: "", fremd: "", nochmal: false, ...neu });
  }

  async einfuegen() {
    try { this.isin.value = (await navigator.clipboard.readText()).trim().slice(0, 300); } catch { /* nicht erlaubt: dann eben von Hand */ }
    if (this.isin.value) this.isinGetippt(true);
    else this.isin.focus();
  }

  /** fertig: eingefügt oder das Feld verlassen. Vorher könnten sechs Zeichen auch nur der Anfang einer ISIN sein und keine WKN. */
  isinGetippt(fertig) {
    const laenge = this.isin.value.replace(/[^\dA-Za-z]/g, "").length, isin = fertig || laenge >= 12 ? isinAus(this.isin.value) : "";
    if (isin && isin === this.gefragt) this.isin.value = isin; // steht schon da, nur ordentlich schreiben
    else if (isin) this.suchen(isin);
    else {
      Object.assign(this, { schein: null, gefragt: "" });
      this.ergebnis(laenge >= 12 || (fertig && laenge) ? { text: "🤔 Diese ISIN stimmt nicht\nSie hat 12 Zeichen. Prüfe sie noch einmal in Trade Republic." } : {});
      this.zeichnen();
    }
  }

  async suchen(isin) {
    Object.assign(this, { schein: null, gefragt: isin });
    this.isin.value = isin;
    for (const name of ["ko", "h"]) {
      delete this.fest[name];
      this.selbst.delete(name);
    }
    this.sagen("");
    this.ergebnis(this.app.laeuft() ? { sucht: isin } : { wartet: isin });
    this.zeichnen();
    if (!this.sucht) return;
    const nochDabei = (tun) => this.app.ohneFinger(() => { if (this.sucht === isin) { tun(); this.zeichnen(); } });
    this.wecker = setTimeout(nochDabei, GEDULD, () => { this.langsam = this.hand = true; });
    setTimeout(() => { if (this.sucht === isin) this.app.nachschlagen(this.s, isin).catch(() => {}); }, NACHFRAGEN);
    try {
      await this.app.nachschlagen(this.s, isin);
    } catch {
      nochDabei(() => this.ergebnis({ text: "📡 Keine Verbindung\nBist du online?", nochmal: true }));
    }
  }

  /** Antwort des Systems: m.d enthält die Zahlen, „f“ heißt, damit lässt sich kein Kauf ausfüllen. */
  antwort(m) {
    const d = m.d || {};
    if (!this.sucht || d.i !== this.sucht) return; // inzwischen steht etwas anderes im Feld
    this.ergebnis({ text: m.x ? `${m.h}\n${m.x}` : m.h, fremd: !d.f && d.s !== this.s ? d.s : "", nochmal: d.f === "stumm" });
    if (d.f) this.hand ||= d.f === "unbekannt" || d.f === "stumm"; // dann geht es noch von Hand
    else if (!this.fremd) this.schein = d;
    this.zeichnen();
  }

  /** Von der Seite einer anderen Aktie hierher geschickt, weil der Schein zu dieser gehört. */
  uebernehmen(isin, einsatz) {
    this.leeren();
    if (einsatz) {
      this.g.value = alsText.g(einsatz);
      this.selbst.add("g");
    }
    this.suchen(isin);
  }

  // ------------------------------------------------------------ Eintragen
  /** „Ändern“: alles vom eingetragenen Kauf, so wie es gerade gilt. */
  aendern() {
    const p = this.p, alt = this.app.gemerkt(this.s);
    this.leeren();
    Object.assign(this, { offen: true, hand: true, r: p.r, fest: { g: p.b, e: p.e, ko: p.ko, h: p.h }, schein: alt?.i ? { ...alt, r: p.r } : null, gefragt: alt?.i || "" });
    this.isin.value = this.gefragt;
    this.zeigen(p);
  }

  async absenden() {
    const [g, e, ko, h] = ["g", "e", "ko", "h"].map((name) => this.wert(name)), r = this.richtung, von = this.schein;
    if (this.fertig.hidden || this.fertig.disabled) return;
    if (!r) return this.sagen("Tippe den Knock-out ein oder wähle Long oder Short.");
    if (!g || g > 100000) return this.sagen("Wie viel Euro hast du eingesetzt?");
    if (ko && e && ko < e !== (r === "LONG")) return this.sagen(this.falscheSeite());
    document.activeElement?.blur?.();
    const basis = von?.b && !this.selbst.has("ko") ? von.b : null, eigenerHebel = this.selbst.has("h") || this.fest.h ? h : null;
    const kauf = Object.fromEntries(Object.entries({ g, e, ko, b: basis, h: eigenerHebel }).filter(([, x]) => x));
    clearTimeout(this.wecker);
    this.sucht = "";
    const vorher = this.app.gemerkt(this.s), t = Date.now() / 1000;
    this.sendet = { r, g, ko, t, vorher };
    this.app.merken(this.s, von?.i ? { i: von.i, hs: von.hs, b: basis } : {}); // schon jetzt: Der frische Stand kann schneller da sein als die Quittung vom Versand
    this.sagen("");
    this.zeichnen();
    const unterwegs = await this.app.eintragen(this.s, r, kauf, t);
    if (!this.sendet) return;
    if (unterwegs) this.wecker = setTimeout(this.app.ohneFinger, 15000, () => this.problem("Das dauert gerade länger. Steht dein Kauf in einer Minute noch nicht da, tippe noch einmal."));
    else {
      this.app.merken(this.s, vorher);
      this.sendet = null;
      this.zeichnen();
    }
  }

  /** Der Kauf wurde nicht angenommen (m = Antwort des Systems) oder es kommt nichts zurück. Rückgabe: Hat das Formular darauf gewartet? */
  problem(m) {
    if (!this.sendet) return false;
    clearTimeout(this.wecker);
    if (m.h) this.app.merken(this.s, this.sendet.vorher);
    this.sendet = null;
    this.sagen(m.h ? `${m.h}. ${m.x || ""}` : m);
    this.zeichnen();
    return true;
  }

  // ------------------------------------------------------------ Zeichnen
  /** Bei jedem Auffrischen der Seite. p: dein eingetragener Kauf zu dieser Aktie, null = keiner. */
  zeigen(p) {
    const s = this.sendet, vorher = this.p, verkauft = !s && vorher && !p;
    this.p = p;
    if (s && p && quittiert(p, s)) {
      this.leeren();
      this.app.eingetragen(p, Boolean(vorher));
    } else if (!s && Boolean(p) !== Boolean(vorher)) this.leeren(); // verkauft, oder beim Kaufsignal „Bin drin“ getippt
    if (p && !this.offen) this.fest = { g: p.b, e: p.e, ...(this.sendet ? this.fest : {}) };
    if (this.wartet && this.app.laeuft()) this.suchen(this.wartet);
    this.element.hidden = Boolean(p) && !this.offen && !this.sendet && Boolean(this.app.gemerkt(this.s));
    this.zeichnen();
    if (verkauft) this.app.ausgetragen(this.element);
  }

  zeichnen() {
    const { app, p } = this, voll = Boolean(this.schein) || this.hand;
    this.element.classList.toggle("voll", voll);
    this.titel.textContent = !p ? "Dein Schein" : this.offen ? "Kauf ändern" : "Welchen Schein hast du?";
    this.einleitung.textContent = app.nochUnklar() ? "Einen Moment, die App verbindet sich noch …" : !app.laeuft() ? `Das System schläft gerade. Käufe eintragen geht ${app.zeiten}.`
      : !p ? "Schon gekauft? Tippe ISIN und Einsatz ein. Knock-out, Aktienkurs und Hebel kommen dann von selbst."
        : this.offen ? "Mit einer neuen ISIN kommen Knock-out und Hebel wieder von selbst."
          : "Bis jetzt rechnet die App nur mit dem Plan vom Kaufsignal. Mit deiner ISIN stimmen Knock-out und Hebel genau.";
    this.antwortZeigen();
    this.wahl.hidden = !voll || Boolean(this.schein);
    this.fertig.hidden = !voll;
    this.fertig.disabled = Boolean(this.sendet || (this.sucht && !this.langsam));
    const wort = this.sendet ? "Einen Moment …" : p ? "Speichern" : "Ich bin drin";
    if (this.fertig.textContent !== wort) this.fertig.replaceChildren(...(this.sendet ? [el("span", { class: "dreher" })] : []), wort); // sonst verschluckt Safari den Klick, der gerade läuft
    this.fuss.textContent = "Zeigt Trade Republic etwas anderes, tippe es einfach über." + (p ? "" : " Der Aktienkurs läuft mit, bis du ihn änderst.");
    this.ohne.hidden = voll || Boolean(this.sucht);
    this.zurueck.hidden = !this.offen;
    this.rechnen();
  }

  antwortZeigen() {
    const inhalt = [this.sucht, this.langsam, this.text].join();
    if (inhalt === this.gezeigt) return; // sonst liest ein Bildschirmleser denselben Text immer wieder vor
    this.gezeigt = inhalt;
    const knopf = (wort, tun) => el("button", { type: "button", class: "knopf breit", onclick: tun }, wort);
    this.antwortfeld.replaceChildren(...(this.sucht ? [el("p", { class: "warten" }, el("span", { class: "dreher" }), this.langsam
      ? "Das dauert gerade länger. Du kannst den Knock-out auch selbst eintippen, er steht in Trade Republic beim Schein." : "Ich suche den Schein …")]
      : [this.text && textbild(this.text), this.nochmal && knopf("Noch einmal suchen", () => this.suchen(this.gefragt)),
        this.fremd && knopf(`Bei ${this.app.name(this.fremd)} eintragen`, () => this.app.zu(this.fremd, this.gefragt, this.wert("g")))]).filter(Boolean));
  }
}
