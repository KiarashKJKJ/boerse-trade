// Datenkanal zum System: verpasste Meldungen nachladen und live mitlesen (über ntfy), Fragen stellen (rueckweg.js).
// Alles ist verschlüsselt; die Server dazwischen sehen nur Zeichensalat.
import { auspacken, b64, einpacken, unb64 } from "./krypto.js";

export class Kanal {
  /** beiDaten(meldungen, kennung), beiStand(stand), beiVerbindung(an): werden aufgerufen, sobald etwas ankommt. */
  constructor(server, relays, schluessel, { beiDaten, beiStand, beiVerbindung, letzte }) {
    Object.assign(this, { server: server.replace(/\/$/, ""), relays, s: schluessel, beiDaten, beiStand, beiVerbindung });
    this.letzte = letzte || "12h"; // ab hier nachladen (ntfy hebt Nachrichten 12 Stunden auf)
    this.teile = new Map();
    this.strom = null;
    this.gehoert = 0; // wann zuletzt ein Lebenszeichen vom Server kam
    this.pause = 5000;
  }

  async _holen(thema, since) {
    const r = await fetch(`${this.server}/${thema}/json?poll=1&since=${encodeURIComponent(since)}`, { cache: "no-store" });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    for (const zeile of (await r.text()).split("\n")) if (zeile) await this._annehmen(JSON.parse(zeile));
  }

  /** Live mitlesen und dabei alles Verpasste holen. */
  async verbinden() {
    this.trennen();
    const strom = (this.strom = new EventSource(`${this.server}/${this.s.daten},${this.s.stand}/sse`));
    const lebt = () => { this.gehoert = Date.now(); };
    lebt();
    strom.addEventListener("keepalive", lebt); // kommt alle 45 Sekunden
    strom.onopen = (e) => {
      lebt();
      if (e.data !== undefined) return; // ntfy schickt zusätzlich eine eigene Nachricht namens „open“
      this.pause = 5000;
      this.beiVerbindung(true);
      // Was zwischen dem ersten Nachladen und dem Start des Stroms kam, oder während die Leitung weg war
      this._holen(this.s.daten, this.letzte).catch(() => {});
      this._holen(this.s.stand, "latest").catch(() => {});
    };
    strom.onerror = () => {
      this.beiVerbindung(false);
      // Meist verbindet sich der Browser von selbst neu. Hat der Server abgelehnt (z. B. überlastet), müssen wir es tun.
      if (strom.readyState !== EventSource.CLOSED || this.strom !== strom) return;
      this.wecker = setTimeout(() => this.verbinden().catch(() => {}), this.pause);
      this.pause = Math.min(120_000, this.pause * 2);
    };
    strom.onmessage = (e) => {
      lebt();
      try { this._annehmen(JSON.parse(e.data)); } catch { /* fremde Zeile */ }
    };
    const ergebnis = await Promise.allSettled([this._holen(this.s.stand, "latest"), this._holen(this.s.daten, this.letzte)]);
    if (ergebnis.every((x) => x.status === "rejected")) throw ergebnis[0].reason;
  }

  trennen() {
    clearTimeout(this.wecker);
    this.strom?.close();
    this.strom = null;
  }

  /** Still abgerissene Verbindung (Netzwechsel, Ruhezustand) erkennen und erneuern. */
  pruefen() {
    if (this.strom && Date.now() - this.gehoert > 110_000) this.verbinden().catch(() => {});
  }

  async _annehmen(e) {
    if (e.event !== "message") return;
    const inhalt = String(e.message || "");
    if (e.topic === this.s.stand) {
      const stand = await auspacken(unb64(inhalt), this.s.kanal, "stand");
      if (stand) this.beiStand(stand);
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
    await ablegen(this.relays, this.s.rueckweg, fach, inhalt, gueltig);
  }
}
