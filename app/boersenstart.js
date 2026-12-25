// „Börsenstart live“: ab 15 Minuten vor dem US-Start ein Countdown und wer vorher schon stark läuft, danach wer seit dem Start steigt und fällt.
// Die Zeiten (bz: Start, ab wann Kaufsignale kommen, Schluss) und die Eröffnungskurse (o) schickt das System, die Kurse kommen live.
import { el, symbol } from "./ansicht.js";
import { prozent } from "./chart.js";

const VORHER = 15 * 60, NACHHER = 60 * 60; // Sekunden: so lange davor und danach steht die Karte auf der Startseite
const GANZ = 9, RAND = 4; // bis zu so vielen Aktien stehen alle da, sonst zuerst nur die vier stärksten und die vier schwächsten
const WIRKLICH = { vor: 0.01, offen: 0.004 }; // ab dieser Bewegung steht eine Aktie im Satz unter der Uhr
const VORBOERSE = 5.5 * 3600; // so lange vor dem Start wird schon gehandelt (ab 10 Uhr)

const zwei = (x) => String(x).padStart(2, "0"), dick = (text) => ({ dick: text });
const berlin = (wie) => { const f = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", ...wie }); return (t) => f.format(t * 1000); };
const uhrzeit = berlin({ hour: "2-digit", minute: "2-digit" }), wochentag = berlin({ weekday: "long" }), datum = berlin({ dateStyle: "short" });

/** 872 → „14:32“, 4020 → „1:07 Std“, 190000 → „2 Tage 4 Std“ */
export function dauer(sekunden) {
  const s = Math.max(0, Math.floor(sekunden)), std = Math.floor(s / 3600), tage = Math.floor(std / 24);
  if (!std) return `${Math.floor(s / 60)}:${zwei(s % 60)}`;
  return tage ? `${tage} ${tage === 1 ? "Tag" : "Tage"} ${std % 24} Std` : `${std}:${zwei(Math.floor(s / 60) % 60)} Std`;
}

/** „vor“ dem Start, „offen“ oder „“ (die Zeiten sind noch nicht da). */
export const abschnitt = ([auf, , zu] = [], jetzt) => (!auf || jetzt >= zu ? "" : jetzt < auf ? "vor" : "offen");

/** Jede Aktie mit ihrer Bewegung v, die stärkste zuerst. Vor dem Start zählt sie ab dem Schluss von gestern, danach ab dem ersten Kurs des Tages.
 *  start: womit sie eröffnet hat, dreht: seitdem läuft sie in die andere Richtung. erste: Eröffnungskurse, die die App selbst gesehen hat, bis der
 *  vom System da ist. */
export function rangliste(aktien, kurs, teil, erste = new Map()) {
  const zeilen = aktien.map((w) => {
    const k = kurs(w.s), o = w.o || erste.get(w.s), zeile = { s: w.s, n: w.n, w, v: null, start: null, dreht: false };
    if (teil === "vor") return { ...zeile, v: k?.v ?? null };
    if (!o || !k) return zeile;
    const v = k.kurs / o - 1, start = (o * (1 + w.v)) / w.k - 1; // w.k / (1 + w.v) war der Schlusskurs von gestern
    return { ...zeile, v, start, dreht: Math.abs(start) >= 0.005 && Math.abs(v) >= 0.003 && start * v < 0 };
  });
  return zeilen.sort((a, b) => (b.v ?? -9) - (a.v ?? -9));
}

/** Der Satz unter der Uhr, in Zeilen. liste: siehe rangliste, leer = noch keine Kurse. */
export function startsatz(teil, liste, rest) {
  const da = liste.filter((x) => x.v !== null), grenze = WIRKLICH[teil], oben = da[0], unten = da.at(-1);
  if (teil === "vor") {
    const los = rest <= 60 ? "Gleich geht es los." : rest <= VORHER ? `In ${Math.ceil(rest / 60)} Minuten geht es los.` : "Bald geht es los.";
    if (!da.length) return [[los]];
    const x = Math.abs(unten.v) > Math.abs(oben.v) ? unten : oben;
    return [[los], Math.abs(x.v) < grenze ? ["Vorher bewegt sich kaum etwas."] : [dick(x.n), x.v > 0 ? " steigt schon: " : " fällt schon: ", dick(prozent(x.v)), "."]];
  }
  if (!da.length) return [["Die Börse ist offen."], ["Die ersten Kurse kommen gerade."]];
  const zeilen = [oben.v >= grenze && [dick(oben.n), " zieht los: ", dick(prozent(oben.v)), "."], unten.v <= -grenze && [dick(unten.n), " fällt: ", dick(prozent(unten.v)), "."]].filter(Boolean);
  return zeilen.length ? zeilen : [["Ruhiger Start."], ["Noch zieht keine Aktie los."]];
}

export class Boersenstart {
  /** lage(): was die Seite braucht. { stand, kurs(s) → { kurs, v }, unter(s) → was unter dem Namen steht (eigener Kauf, Grund aus den Nachrichten),
   *  marken(w, hoch) → ab welchem Kurs ein Signal nach oben oder unten käme, still → es liegt gerade ein Finger auf dem Bildschirm } */
  constructor(lage) {
    Object.assign(this, { lage, tag: 0, erste: new Map(), alle: false, reihen: new Map(), folge: [], sortiert: 0, teil: "", wecker: 0, sichtbar: false });
    const ring = () => el("i", { "aria-hidden": "true" });
    Object.assign(this, { zeit: el("b"), wort: el("span"), satz: el("p", { class: "startsatz" }), titel: el("h2"), markt: el("span", { class: "leise" }), hinweis: el("p", { class: "leise" }),
      rennen: el("div", { class: "rennen" }), kartenTitel: el("b"), kartenText: el("p") });
    this.mehr = el("button", { type: "button", class: "rennen-mehr", onclick: () => { this.alle = !this.alle; this.auffrischen(true); } });
    this.uhr = el("div", { class: "uhrwerk", role: "timer" }, ring(), this.zeit, this.wort);
    this.kleineUhr = el("div", { class: "uhrwerk klein", "aria-hidden": "true" }, ring());
    this.oben = el("section", { "aria-label": "Börsenstart" }, this.uhr, this.satz);
    this.liste = el("section", { class: "karte" }, el("header", null, this.titel, this.markt), this.rennen, this.hinweis);
    this.karteElement = el("a", { class: "karte tipp startkarte", href: "#boersenstart" }, this.kleineUhr, el("div", null, this.kartenTitel, this.kartenText), symbol("weiter", "symbol leise"));
  }

  get bz() { return this.lage().stand?.bz; }

  /** Jeder neue Kurs kommt hier vorbei. War die App beim Start schon offen, ist der erste aus dem richtigen Handel (Phase 1) der Eröffnungskurs. */
  gesehen({ symbol: s, kurs, zeit, phase }) {
    const [auf] = this.bz || [];
    if (auf !== this.tag) { this.tag = auf; this.erste.clear(); }
    const danach = zeit / 1000 - auf;
    if (phase === 1 && danach >= 0 && danach < 20 && !this.erste.has(s)) this.erste.set(s, kurs);
  }

  /** Gehört die Karte jetzt auf die Startseite? */
  dran(jetzt = Date.now() / 1000) {
    const [auf] = this.bz || [];
    return abschnitt(this.bz, jetzt) !== "" && jetzt >= auf - VORHER && jetzt < auf + NACHHER;
  }

  /** Seit dem letzten Zeichnen der Startseite ist die Karte dazugekommen oder weggefallen. */
  faellig() { return this.dran() !== this.sichtbar; }

  /** Für die Startseite, sonst null. */
  karte() {
    this.sichtbar = this.dran();
    return this.sichtbar ? this.immer() : null;
  }

  /** Für die Seite „Aktien“: den ganzen Tag. */
  immer() {
    if (!this.bz) return null;
    this._los();
    return this.karteElement;
  }

  /** Die Teile der Seite. Sie bleiben dieselben und frischen sich jede Sekunde selbst auf. */
  teile() {
    this._los();
    return { oben: this.oben, liste: this.liste };
  }

  _los() {
    this.sortiert = 0;
    this.auffrischen();
    clearTimeout(this.wecker);
    this.wecker = setTimeout(() => this._takt(), 60);
  }

  _takt() {
    if (![this.oben, this.karteElement].some((e) => e.isConnected)) return; // niemand sieht hin
    if (!document.hidden) this.auffrischen();
    this.wecker = setTimeout(() => this._takt(), 1010 - (Date.now() % 1000));
  }

  auffrischen(sofort = false) {
    const { stand, kurs, still } = this.lage(), jetzt = Date.now() / 1000, bz = stand?.bz || [], [auf, ab] = bz, teil = abschnitt(bz, jetzt);
    const handel = teil === "offen" || (teil === "vor" && stand.ph === "vor"), liste = handel ? rangliste(stand.w, kurs, teil, this.erste) : [], rest = auf - jetzt;
    const grad = !teil ? 0 : 360 * Math.min(1, Math.max(0, teil === "vor" ? 1 - rest / VORHER : (jetzt - auf) / (ab - auf)));
    if (teil === "offen" && this.teil === "vor") { // jetzt geht es los
      for (const e of [this.uhr, this.kleineUhr]) { e.classList.add("los"); setTimeout(() => e.classList.remove("los"), 2600); }
      sofort = true;
    }
    this.teil = teil;
    for (const e of [this.uhr, this.kleineUhr]) e.style.setProperty("--grad", `${grad.toFixed(1)}deg`);
    const setzen = (e, text) => { if (e.textContent !== text) e.textContent = text; };
    const wann = !auf ? "" : datum(auf) === datum(jetzt) ? `um ${uhrzeit(auf)}` : `am ${wochentag(auf)} um ${uhrzeit(auf)}`, zeit = !teil ? "–:––" : dauer(teil === "vor" ? Math.ceil(rest) : jetzt - auf);
    setzen(this.zeit, zeit);
    this.uhr.classList.toggle("lang", zeit.length > 5);
    setzen(this.wort, !teil ? "Warte auf das System" : teil === "vor" ? `bis zum Start ${wann}` : "seit dem Start");
    const saetze = teil ? startsatz(teil, liste, rest) : [], schluessel = JSON.stringify(saetze);
    if (schluessel !== this.gesagt) {
      this.gesagt = schluessel;
      this.satz.replaceChildren(...saetze.map((zeile) => el("span", null, zeile.map((x) => (x.dick ? el("b", null, x.dick) : x)), " ")));
    }
    const da = liste.filter((x) => x.v !== null), vorne = da.length ? [da[0], da.at(-1)].sort((a, b) => Math.abs(b.v) - Math.abs(a.v)).map((x) => `${x.n} ${prozent(x.v)}`).join(", ") : "";
    const nah = this.dran(jetzt);
    setzen(this.kartenTitel, teil === "offen" ? (nah ? `Die US-Börse läuft seit ${zeit}` : "Seit dem Börsenstart") : nah ? `Börsenstart in ${zeit}` : `Börsenstart ${wann}`);
    setzen(this.kartenText, vorne ? `${teil === "vor" ? "Vorher am stärksten: " : nah ? "Seit dem Start: " : ""}${vorne}` : teil === "offen" ? "Die ersten Kurse kommen gerade." : "Hier siehst du dann live, wer losläuft.");
    setzen(this.titel, teil === "offen" ? "Seit dem Start" : "Vor dem Start");
    setzen(this.hinweis, !handel && teil === "vor" ? `Ab ${uhrzeit(auf - VORBOERSE)} siehst du hier, welche Aktien schon vor dem Start laufen.`
      : teil && jetzt < ab ? `Kaufsignale kommen erst ab ${uhrzeit(ab)}. In den ersten Minuten springen die Kurse am wildesten, ein Schein mit hohem Hebel ist dann schnell wertlos.`
        : teil ? "Kaufsignale sind jetzt möglich. Sie kommen wie immer als Mitteilung." : "");
    this._reihen(liste, { teil, sofort, still, ab: jetzt >= ab, jetzt });
  }

  /** Die Rangliste. Die Balken gehen jede Sekunde mit, die Plätze wechseln höchstens alle drei Sekunden und nie unter dem Finger. */
  _reihen(liste, { teil, sofort, still, ab, jetzt }) {
    const { unter, marken } = this.lage(), namen = new Set(liste.map((x) => x.s));
    for (const [s, r] of this.reihen) if (!namen.has(s)) { r.e.remove(); this.reihen.delete(s); }
    const spanne = Math.max(teil === "offen" ? 0.01 : 0.02, ...liste.map((x) => Math.abs(x.v ?? 0)));
    for (const x of liste) {
      if (!this.reihen.has(x.s)) {
        const r = { klein: el("small"), balken: el("i"), wert: el("b") };
        r.e = el("a", { class: "reihe", href: `#aktie=${x.s}` }, el("div", { class: "wer" }, el("b", null, x.n), r.klein), el("div", { class: "balkenfeld", "aria-hidden": "true" }, r.balken), r.wert);
        this.reihen.set(x.s, r);
        this.rennen.append(r.e);
        sofort = true;
      }
      const r = this.reihen.get(x.s), art = x.v === null || Math.abs(x.v) < 0.0005 ? "null" : x.v > 0 ? "hoch" : "runter", breite = `${((50 * Math.abs(x.v ?? 0)) / spanne).toFixed(1)}%`;
      const text = x.v === null ? "–" : prozent(x.v), klein = [unter(x.s), x.dreht ? `Start ${prozent(x.start)}, dreht` : (ab && x.w.l && marken(x.w, x.v >= 0)) || (x.start !== null && `Start ${prozent(x.start)}`)].filter(Boolean).slice(0, teil === "vor" ? 1 : 2).join(" · ");
      if (r.wert.textContent !== text) r.wert.textContent = text;
      if (r.klein.textContent !== klein) r.klein.textContent = klein;
      r.wert.className = `pille ${art}`;
      r.balken.className = art;
      r.balken.style.width = breite;
      r.e.classList.toggle("dreht", x.dreht);
    }
    if (!sofort && (still || jetzt - this.sortiert < 3)) return;
    this.sortiert = jetzt;
    const knapp = liste.length > GANZ && !this.alle, zeigen = knapp ? [...liste.slice(0, RAND), null, ...liste.slice(-RAND)] : [...liste, ...(liste.length > GANZ ? [null] : [])];
    const platz = new Map(zeigen.map((x, i) => [x?.s ?? "", i]));
    for (const [s, r] of this.reihen) {
      const da = platz.has(s);
      r.e.classList.toggle("weg", !da);
      r.e.inert = !da;
      r.e.style.setProperty("--platz", String(platz.get(s) ?? RAND));
    }
    this.rennen.style.setProperty("--anzahl", String(zeigen.length));
    this.rennen.hidden = !liste.length;
    if (liste.length > GANZ) {
      this.mehr.textContent = knapp ? `${liste.length - 2 * RAND} weitere dazwischen` : "Weniger zeigen";
      this.mehr.style.setProperty("--platz", String(platz.get("")));
      if (!this.mehr.isConnected || this.mehr.parentNode !== this.rennen) this.rennen.append(this.mehr);
    } else this.mehr.remove();
  }
}
