// Live-Kurse direkt von Yahoo (derselbe Strom wie im System). Klappt das nicht, bleiben die Kurse aus dem
// letzten Stand des Systems stehen – die App funktioniert dann trotzdem.
const ADRESSE = "wss://streamer.finance.yahoo.com/?version=2";
const OEFFNEN = 8000, ERNEUERN = 15_000, STILLE = 45_000; // ms: So lange darf das Verbinden dauern · so oft das Abo erneuern · so lange darf nichts kommen

/** Kleiner Leser für das Datenformat „protobuf“: nur die Felder, die wir brauchen. */
export function lies(bytes) {
  const sicht = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), aus = {};
  let i = 0;
  const varint = () => {
    let wert = 0, faktor = 1, b;
    do {
      b = bytes[i++];
      wert += (b & 127) * faktor;
      faktor *= 128;
    } while (b & 128 && i < bytes.length);
    return wert;
  };
  while (i < bytes.length) {
    const kopf = varint(), feld = Math.floor(kopf / 8), art = kopf & 7;
    let wert;
    if (art === 0) wert = varint();
    else if (art === 5) { wert = sicht.getFloat32(i, true); i += 4; }
    else if (art === 1) i += 8;
    else if (art === 2) { const n = varint(); wert = bytes.subarray(i, i + n); i += n; }
    else break;
    if (feld === 1) aus.symbol = new TextDecoder().decode(wert);
    else if (feld === 2) aus.kurs = wert;
    else if (feld === 3) aus.zeit = Math.floor(wert / 2); // „zickzack“-kodiert, immer positiv
    else if (feld === 7) aus.phase = wert;
    else if (feld === 8) aus.prozent = wert;
  }
  return aus;
}

export class LiveKurse {
  constructor(beiKurs) {
    this.beiKurs = beiKurs;
    this.symbole = [];
    this.zuletzt = 0; // wann der letzte Kurs kam
    this._vonVorn();
  }

  /** Kam in der letzten Minute ein Kurs? */
  get live() { return Date.now() - this.zuletzt < 60_000; }

  starten(symbole) {
    const dazu = symbole.some((s) => !this.symbole.includes(s));
    this.symbole = symbole;
    if (!this.ws) this._verbinden();
    else if (this.offen && dazu) this._abonnieren();
  }

  _vonVorn() { Object.assign(this, { pause: 1000, geduld: STILLE }); }

  _abonnieren() { this.ws.send(JSON.stringify({ subscribe: this.symbole })); }

  _verbinden() {
    this._trennen();
    let ws, gehoert;
    try { ws = this.ws = new WebSocket(ADRESSE); } catch { return; }
    const gilt = (tun) => (e) => { if (this.ws === ws) tun(e); };
    this.wecker = setTimeout(() => this._nochmal(), OEFFNEN);
    ws.onopen = gilt(() => {
      clearTimeout(this.wecker);
      gehoert = Date.now();
      this.offen = true;
      this._abonnieren();
      this.puls = setInterval(() => {
        if (Date.now() - gehoert < this.geduld) return this._abonnieren(); // Yahoo erwartet das Abo regelmäßig
        this.geduld = Math.min(600_000, this.geduld * 2); // nachts und am Wochenende kommt stundenlang kein Kurs
        this._nochmal();
      }, ERNEUERN);
    });
    ws.onmessage = gilt((e) => {
      let k = {};
      try {
        const roh = e.data[0] === "{" ? JSON.parse(e.data).message : e.data;
        k = lies(Uint8Array.from(atob(roh), (z) => z.charCodeAt(0)));
      } catch { /* andere Nachricht des Servers */ }
      if (!k.symbol || !(k.kurs > 0)) return;
      this.zuletzt = gehoert = Date.now();
      this._vonVorn();
      this.beiKurs(k);
    });
    ws.onclose = gilt(() => this._nochmal());
  }

  /** Abgerissen, hängt beim Verbinden oder verstummt (Netzwechsel): gleich eine neue Verbindung, mit immer längeren Pausen. */
  _nochmal() {
    this._trennen();
    this.wecker = setTimeout(() => this._verbinden(), this.pause);
    this.pause = Math.min(60_000, this.pause * 2);
  }

  _trennen() {
    clearTimeout(this.wecker);
    clearInterval(this.puls);
    this.offen = false;
    const ws = this.ws;
    this.ws = null;
    ws?.close();
  }

  beenden() {
    this._trennen();
    this._vonVorn();
  }
}
