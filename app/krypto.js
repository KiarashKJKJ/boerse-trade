// Schlüssel aus dem Code ableiten, Nachrichten ver- und entschlüsseln.
// Gegenstück zu signal_system/push.py – beide Seiten müssen zueinander passen (tests/test_app_seite.py prüft das).
const text = new TextEncoder();
const SALZ = text.encode("boersen-signal/app/v1");
const RUNDEN = 600_000;

export function b64(daten) {
  const bytes = new Uint8Array(daten);
  let roh = "";
  for (let i = 0; i < bytes.length; i += 8192) roh += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(roh).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function unb64(t) {
  return Uint8Array.from(atob(t.replace(/-/g, "+").replace(/_/g, "/")), (z) => z.charCodeAt(0));
}

export async function schluesselAusCode(code) {
  const s = crypto.subtle;
  const basis = await s.importKey("raw", text.encode(code), "PBKDF2", false, ["deriveBits"]);
  const haupt = await s.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: SALZ, iterations: RUNDEN }, basis, 256);
  const hkdf = await s.importKey("raw", haupt, "HKDF", false, ["deriveBits"]);
  const ab = (zweck, laenge) =>
    s.deriveBits({ name: "HKDF", hash: "SHA-256", salt: new Uint8Array(0), info: text.encode(zweck) }, hkdf, laenge * 8);
  const thema = async (zweck) => "bs-" + b64(await ab(zweck, 18));
  return {
    // nicht auslesbar: Der Schlüssel bleibt im Browser, auch wenn jemand den Speicher ansieht
    kanal: await s.importKey("raw", await ab("kanal", 32), "AES-GCM", false, ["encrypt", "decrypt"]),
    daten: await thema("thema-daten"),
    stand: await thema("thema-stand"),
    rueckweg: new Uint8Array(await ab("rueckweg", 48)), // damit unterschreibt die App ihre Einträge für das System
    pruefwert: b64(await ab("pruefwert", 9)),
  };
}

/** Direkt hineinschreiben, nicht über ein Blob: Dessen Inhalt lädt Safari wie eine Datei und bricht das manchmal ab. */
async function durch(bytes, umwandler) {
  const eingang = umwandler.writable.getWriter();
  for (const schritt of [eingang.write(new Uint8Array(bytes)), eingang.close()]) schritt.catch(() => {}); // Fehler meldet schon der Ausgang
  return new Uint8Array(await new Response(umwandler.readable).arrayBuffer());
}

export async function einpacken(daten, kanal, zweck) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const klein = await durch(text.encode(JSON.stringify(daten)), new CompressionStream("deflate-raw"));
  const geheim = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: text.encode(zweck) }, kanal, klein));
  const paket = new Uint8Array(12 + geheim.length);
  paket.set(iv);
  paket.set(geheim, 12);
  return paket;
}

/** null, wenn die Nachricht nicht mit unserem Schlüssel gemacht oder verändert wurde. */
export async function auspacken(paket, kanal, zweck) {
  try {
    const roh = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: paket.subarray(0, 12), additionalData: text.encode(zweck) }, kanal, paket.subarray(12));
    return JSON.parse(new TextDecoder().decode(await durch(roh, new DecompressionStream("deflate-raw"))));
  } catch {
    return null;
  }
}

/** Kennung dieses Handys: dieselbe Rechnung wie im System (Anfang der Prüfsumme der Push-Adresse). */
export async function kennungAus(adresse) {
  const h = new Uint8Array(await crypto.subtle.digest("SHA-256", text.encode(adresse)));
  return [...h.subarray(0, 6)].map((x) => x.toString(16).padStart(2, "0")).join("");
}
