// Live-Kurse direkt von Yahoo (derselbe Strom wie im System). Klappt das nicht, bleiben die Kurse aus dem
// letzten Stand des Systems stehen – die App funktioniert dann trotzdem.
const ADRESSE = "wss://streamer.finance.yahoo.com/?version=2";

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
    this.pause = 2000;
  }

  starten(symbole) {
    const dazu = symbole.filter((s) => !this.symbole.includes(s));
    this.symbole = symbole;
    this.an = true;
    if (!this.ws) this._verbinden();
    else if (this.offen && dazu.length) this.ws.send(JSON.stringify({ subscribe: dazu }));
  }

  _verbinden() {
    clearTimeout(this.wecker);
    this.offen = false;
    let ws;
    try { ws = this.ws = new WebSocket(ADRESSE); } catch { return; }
    ws.onopen = () => {
      if (this.ws !== ws) return;
      this.pause = 2000;
      this.offen = true;
      ws.send(JSON.stringify({ subscribe: this.symbole }));
    };
    ws.onmessage = (e) => {
      try {
        const roh = e.data[0] === "{" ? JSON.parse(e.data).message : e.data;
        const k = lies(Uint8Array.from(atob(roh), (z) => z.charCodeAt(0)));
        if (k.symbol && k.kurs > 0) this.beiKurs(k);
      } catch { /* andere Nachricht des Servers */ }
    };
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.ws = null;
      this.offen = false;
      if (this.an) this.wecker = setTimeout(() => this._verbinden(), this.pause = Math.min(60_000, this.pause * 2));
    };
  }

  beenden() {
    this.an = false;
    clearTimeout(this.wecker);
    const ws = this.ws;
    this.ws = null;
    ws?.close();
  }
}
