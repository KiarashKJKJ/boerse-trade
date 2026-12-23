// Rückweg zum System: Anmeldung und Fragen aus der App. ntfy.sh lässt fremde Webseiten nur lesen, nicht schreiben.
// Deshalb legt die App ihre verschlüsselten Nachrichten auf mehreren öffentlichen Nostr-Relays ab. Die sind dafür
// gedacht, dass Apps im Browser dort eigene Daten speichern (NIP-78). Je Fach bleibt nur der neueste Eintrag liegen.
// Startseite und Antworten vom System liegen dort ebenso, gelesen werden sie in kanal.js.
import { schnorr, utils } from "./lib/secp256k1.js";

export const ART = 30078;
const text = new TextEncoder();
const hex = (bytes) => Array.from(bytes, (x) => x.toString(16).padStart(2, "0")).join("");
let zuletzt = 0;

/** Fertig unterschriebener Eintrag. saat: 48 Byte aus dem Code, daran erkennt das System seine eigenen Einträge. */
export async function eintrag(saat, fach, content, gueltig) {
  const geheim = utils.randomSecretKey(saat), pubkey = hex(schnorr.getPublicKey(geheim));
  const created_at = (zuletzt = Math.max(Math.floor(Date.now() / 1000), zuletzt + 1)); // der neueste ersetzt den alten
  const tags = [["d", fach], ["expiration", String(created_at + gueltig)]];
  const id = new Uint8Array(await crypto.subtle.digest("SHA-256", text.encode(JSON.stringify([0, pubkey, created_at, ART, tags, content]))));
  return { id: hex(id), pubkey, created_at, kind: ART, tags, content, sig: hex(await schnorr.signAsync(id, geheim)) };
}

/** Woran die App die Einträge des Systems erkennt: sein öffentlicher Schlüssel, errechnet wie in push.py. */
export async function systemAbsender(saat) {
  const hkdf = await crypto.subtle.importKey("raw", saat, "HKDF", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt: new Uint8Array(0), info: text.encode("hinweg") }, hkdf, 384);
  return hex(schnorr.getPublicKey(utils.randomSecretKey(new Uint8Array(bits))));
}

/** Bei einem Relay ablegen und die Bestätigung abwarten. */
export function ablegenBei(relay, e, frist = 8000) {
  return new Promise((ok, fehler) => {
    const ws = new WebSocket(relay);
    const wecker = setTimeout(() => ende("keine Antwort"), frist);
    const ende = (grund) => {
      clearTimeout(wecker);
      ws.close();
      if (grund) fehler(new Error(`${relay}: ${grund}`));
      else ok(relay);
    };
    ws.onopen = () => ws.send(JSON.stringify(["EVENT", e]));
    ws.onerror = ws.onclose = () => ende("keine Verbindung");
    ws.onmessage = ({ data }) => {
      let m = [];
      try { m = JSON.parse(data); } catch { /* fremde Zeile */ }
      if (m[0] === "OK" && m[1] === e.id) ende(m[2] ? "" : String(m[3] || "abgelehnt"));
    };
  });
}

/** An alle Relays gleichzeitig. Fertig, sobald das erste angenommen hat; die anderen laufen nebenher zu Ende.
 *  offen(relay, e): legt es über eine Leitung ab, die schon steht. Klappt das nicht gleich, nimmt es eine neue. */
export async function ablegen(relays, saat, fach, content, gueltig, offen) {
  const e = await eintrag(saat, fach, content, gueltig);
  return Promise.any(relays.map((r) => offen(r, e).catch(() => ablegenBei(r, e))));
}
