// Datenkanal zum System: verpasste Meldungen nachladen und live mitlesen (über ntfy), Startseite und Antworten (über Relays, ersatzweise
// auch ntfy), Kalender (nur über Relays), Fragen stellen (rueckweg.js). Alles ist verschlüsselt; die Server dazwischen sehen nur Zeichensalat.
import { auspacken, b64, einpacken, unb64 } from "./krypto.js";

const FAECHER = 12; // so viele Antworten liegen auf den Relays nebeneinander (wie in app_kanal.py)

/** Eine Leitung zu einem Relay: liest mit, was das System dort ablegt, bringt Fragen hin und verbindet sich von selbst neu. */
class Leitung {
  constructor(adresse, frage, beiEintrag, beiZustand) {
    Object.assign(this, { adresse, frage, beiEintrag, beiZustand, da: false, pause: 1000, wartet: new Map() });
    this.auf();
  }

  auf() {
    let ws;
    try { ws = this.ws = new WebSocket(this.adresse); } catch { return; }
    ws.onopen = () => { ws.send(this.frage()); this._ist(true); };
    ws.onmessage = ({ data }) => {
      let m = [];
      try { m = JSON.parse(data); } catch { /* fremde Zeile */ }
      if (m[0] === "EVENT" && m[2]) this.beiEintrag(m[2]);
      else if (m[0] === "OK") this.wartet.get(m[1])?.(m[2]);
      else if (m[0] === "EOSE") this.pause = 1000; // es nimmt uns an. Wer das nicht tut, wird immer seltener gefragt
      else if (m[0] === "CLOSED") ws.close();
    };
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this._ist(false);
      this.wecker = setTimeout(() => this.auf(), this.pause);
      this.pause = Math.min(120_000, this.pause * 2);
    };
  }

  _ist(da) {
    this.da = da;
    if (!da) this._aufgeben();
    this.beiZustand();
  }

  _aufgeben() {
    for (const ende of [...this.wartet.values()]) ende(false);
  }

  /** Etwas ablegen und die Bestätigung abwarten. Kommt keine, ist die Leitung still abgerissen: gleich neu aufbauen, sonst fehlt auch die Antwort. */
  ablegen(e, frist = 1500) {
    return new Promise((ok, fehler) => {
      const wecker = setTimeout(() => { this.zu(); this.auf(); }, frist);
      const ende = (angenommen) => {
        clearTimeout(wecker);
        this.wartet.delete(e.id);
        if (angenommen) ok(this.adresse);
        else fehler(new Error(`${this.adresse}: nicht angenommen`));
      };
      if (!this.da) return ende(false);
      this.wartet.set(e.id, ende);
      this.ws.send(JSON.stringify(["EVENT", e]));
    });
  }

  zu() {
    clearTimeout(this.wecker);
    const ws = this.ws;
    this.ws = null;
    this.da = false;
    this._aufgeben();
    ws?.close();
  }
}

export class Kanal {
  /** beiDaten(meldungen, kennung), beiStand(stand, weg), beiKalender(termine), beiStatistik(zahlen), beiVerbindung(an): werden aufgerufen, sobald etwas ankommt. */
  constructor(server, relays, schluessel, { beiDaten, beiStand, beiKalender, beiStatistik, beiVerbindung, letzte }) {
    Object.assign(this, { server: server.replace(/\/$/, ""), relays, s: schluessel, beiDaten, beiVerbindung, faecher: { stand: beiStand, kalender: beiKalender, statistik: beiStatistik } });
    this.letzte = letzte || "12h"; // ab hier nachladen (ntfy hebt Nachrichten 12 Stunden auf)
    this.teile = new Map();
    this.strom = null;
    this.gehoert = 0; // wann zuletzt ein Lebenszeichen vom Server kam
    this.pause = 5000;
    this.leitungen = [];
    this.gesehen = new Set();
  }

  async _holen(thema, since) {
    const r = await fetch(`${this.server}/${thema}/json?poll=1&since=${encodeURIComponent(since)}`, { cache: "no-store" });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    for (const zeile of (await r.text()).split("\n")) if (zeile) await this._annehmen(JSON.parse(zeile));
  }

  /** Bei allen Relays mitlesen. Dasselbe kommt also mehrfach, dafür darf fast jedes davon ausfallen. */
  async _mitlesen() {
    const lauf = (this.lauf = {});
    this.erneuert = Date.now();
    const { ART, systemAbsender } = await import("./rueckweg.js"); // erst hier: Die App startet dadurch schneller
    this.system ||= await systemAbsender(this.s.rueckweg);
    if (this.lauf !== lauf) return; // inzwischen getrennt oder neu begonnen
    for (const l of this.leitungen) l.zu();
    const von = { authors: [this.system], kinds: [ART] };
    const frage = () => JSON.stringify(["REQ", "app", { ...von, "#d": Object.keys(this.faecher) }, // Antworten nur, wenn sie eben erst kamen
      { ...von, "#d": Array.from({ length: FAECHER }, (_, i) => `antwort-${i}`), since: Math.floor(Date.now() / 1000) - 120, limit: 4 }]);
    this.leitungen = this.relays.map((r) => new Leitung(r, frage, (e) => this._vomRelay(e).catch(() => {}), () => this._zustand()));
  }

  async _vomRelay(e) {
    if (this.gesehen.has(e.id)) return;
    this.gesehen.add(e.id);
    if (this.gesehen.size > 300) this.gesehen = new Set([...this.gesehen].slice(-150));
    this.erneuert = Date.now();
    const [, fach] = e.tags.find((t) => t[0] === "d") || [];
    if (this.faecher[fach]) {
      const daten = await auspacken(unb64(e.content), this.s.kanal, fach);
      if (daten) this.faecher[fach](daten, "relay");
      return;
    }
    const liste = await auspacken(unb64(e.content), this.s.kanal, "daten");
    if (Array.isArray(liste)) await this.beiDaten(liste);
  }

  _zustand() {
    this.beiVerbindung(Boolean(this.ntfyDa) || this.leitungen.some((l) => l.da));
  }

  /** Live mitlesen und dabei alles Verpasste holen. */
  async verbinden() {
    this.trennen();
    this._mitlesen().catch(() => {});
    await this._ntfy();
  }

  async _ntfy() {
    this.strom?.close();
    const strom = (this.strom = new EventSource(`${this.server}/${this.s.daten},${this.s.stand}/sse`));
    const lebt = () => { this.gehoert = Date.now(); };
    lebt();
    strom.addEventListener("keepalive", lebt); // kommt alle 45 Sekunden
    strom.onopen = (e) => {
      lebt();
      if (e.data !== undefined) return; // ntfy schickt zusätzlich eine eigene Nachricht namens „open“
      this.pause = 5000;
      this.ntfyDa = true;
      this._zustand();
      // Was zwischen dem ersten Nachladen und dem Start des Stroms kam, oder während die Leitung weg war
      this._holen(this.s.daten, this.letzte).catch(() => {});
      this._holen(this.s.stand, "latest").catch(() => {});
    };
    strom.onerror = () => {
      this.ntfyDa = false;
      this._zustand();
      // Meist verbindet sich der Browser von selbst neu. Hat der Server abgelehnt (z. B. überlastet), müssen wir es tun.
      if (strom.readyState !== EventSource.CLOSED || this.strom !== strom) return;
      this.wecker = setTimeout(() => this._ntfy().catch(() => {}), this.pause);
      this.pause = Math.min(120_000, this.pause * 2);
    };
    strom.onmessage = (e) => {
      lebt();
      try { this._annehmen(JSON.parse(e.data)); } catch { /* fremde Zeile */ }
    };
    const ergebnis = await Promise.allSettled([this._holen(this.s.stand, "latest"), this._holen(this.s.daten, this.letzte)]);
    if (ergebnis.every((x) => x.status === "rejected") && !this.leitungen.some((l) => l.da)) throw ergebnis[0].reason;
  }

  trennen() {
    clearTimeout(this.wecker);
    this.strom?.close();
    this.strom = null;
    this.ntfyDa = false;
    this.lauf = null;
    for (const l of this.leitungen) l.zu();
    this.leitungen = [];
  }

  /** Still abgerissene Verbindung (Netzwechsel, Ruhezustand) erkennen und erneuern. */
  pruefen() {
    if (this.strom && Date.now() - this.gehoert > 110_000) this.verbinden().catch(() => {});
    else if (this.strom && Date.now() - this.erneuert > 330_000) this._mitlesen().catch(() => {}); // alle vier Minuten käme sonst ein neuer Stand
  }

  async _annehmen(e) {
    if (e.event !== "message") return;
    const inhalt = String(e.message || "");
    if (e.topic === this.s.stand) {
      const stand = await auspacken(unb64(inhalt), this.s.kanal, "stand");
      if (stand) this.faecher.stand(stand, "ntfy");
      return;
    }
    const [kennung, nr, anzahl] = inhalt.split(".", 3);
    if (!anzahl) return;
    const n = Number(anzahl), teile = this.teile.get(kennung) || {};
    teile[nr] = inhalt.slice(kennung.length + nr.length + anzahl.length + 3);
    this.teile.set(kennung, teile);
    if (Object.keys(teile).length < n) return;
    this.teile.delete(kennung);
    const roh = Array.from({ length: n }, (_, i) => teile[i + 1] || "").join("");
    const liste = await auspacken(unb64(roh), this.s.kanal, "daten");
    this.letzte = e.id;
    if (Array.isArray(liste)) await this.beiDaten(liste, e.id);
  }

  /** Nachricht an das System. Je Fach liegt nur die neueste bereit, bis das System sie liest (höchstens `gueltig` Sekunden). */
  async senden(fach, daten, gueltig = 600) {
    const { ablegen } = await import("./rueckweg.js"); // wird erst hier gebraucht: Die App startet dadurch schneller
    const inhalt = b64(await einpacken({ t: Date.now() / 1000, ...daten }, this.s.kanal, "eingang")); // auch zwei in derselben Sekunde haben eine Reihenfolge
    const offen = async (relay, e) => this.leitungen.find((l) => l.adresse === relay).ablegen(e); // ohne Leitung ein Fehler: Dann nimmt es eine neue
    await ablegen(this.relays, this.s.rueckweg, fach, inhalt, gueltig, offen);
  }
}
