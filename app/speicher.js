// Lokaler Speicher auf dem Handy (IndexedDB): Meldungen und Einstellungen.
// Kein Modul, damit auch der Hintergrund-Teil (sw.js) dieselbe Datei benutzen kann.
globalThis.Speicher = (() => {
  const TAGE = 14, HOECHSTENS = 400;
  let verbindung = null;

  function oeffnen() {
    verbindung ??= new Promise((gut, schlecht) => {
      const a = indexedDB.open("signale", 1);
      a.onupgradeneeded = () => {
        a.result.createObjectStore("meldungen", { keyPath: "i" });
        a.result.createObjectStore("werte");
      };
      a.onsuccess = () => {
        a.result.onversionchange = () => { a.result.close(); verbindung = null; };
        a.result.onclose = () => { verbindung = null; };
        gut(a.result);
      };
      a.onerror = () => { verbindung = null; schlecht(a.error); };
    });
    return verbindung;
  }

  /** Eine Aktion im Speicher. tun(lager) darf eine Anfrage zurückgeben, deren Ergebnis kommt dann heraus. */
  async function mit(lager, art, tun) {
    const db = await oeffnen();
    return new Promise((gut, schlecht) => {
      const v = db.transaction(lager, art), anfrage = tun(v.objectStore(lager));
      v.oncomplete = () => gut(anfrage?.result);
      v.onerror = v.onabort = () => schlecht(v.error);
    });
  }

  const wert = (name) => mit("werte", "readonly", (l) => l.get(name));
  const setze = (name, inhalt) => mit("werte", "readwrite", (l) => { l.put(inhalt, name); });

  /** Meldung merken. Kommt sie doppelt (Push und Datenkanal), gewinnt die vollständige. Ergebnis: Ist sie neu? */
  async function merken(m) {
    let neu = false;
    await mit("meldungen", "readwrite", (l) => {
      const alt = l.get(m.i);
      alt.onsuccess = () => {
        const a = alt.result;
        neu = !a;
        if (!a) l.put(m);
        else if (!m.k) {  // k = im Push gekürzt
          const { k, ...ganz } = { ...a, ...m };
          l.put({ ...ganz, gelesen: a.gelesen || m.gelesen });
        }
      };
    });
    return neu;
  }

  async function alle() {
    const liste = (await mit("meldungen", "readonly", (l) => l.getAll())) || [];
    return liste.sort((a, b) => b.t - a.t);
  }

  const gelesen = (kennungen) => mit("meldungen", "readwrite", (l) => {
    for (const i of kennungen) {
      const a = l.get(i);
      a.onsuccess = () => { if (a.result && !a.result.gelesen) l.put({ ...a.result, gelesen: 1 }); };
    }
  });

  async function aufraeumen() {
    const grenze = Date.now() / 1000 - TAGE * 86400;
    const weg = (await alle()).filter((m, nr) => nr >= HOECHSTENS || m.t < grenze).map((m) => m.i);
    if (weg.length) await mit("meldungen", "readwrite", (l) => { for (const i of weg) l.delete(i); });
  }

  async function allesLoeschen() {
    await mit("meldungen", "readwrite", (l) => { l.clear(); });
    await mit("werte", "readwrite", (l) => { l.clear(); });
  }

  return { wert, setze, merken, alle, gelesen, aufraeumen, allesLoeschen };
})();
