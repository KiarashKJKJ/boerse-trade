// Vorschau: Umgebung herrichten und alles nur im Arbeitsspeicher halten. Läuft vor der App.
{
  // Die Uhr steht immer auf 19:40, dann ist die US-Börse in der Vorschau geöffnet. Von da an läuft sie normal weiter.
  const echt = Date.now.bind(Date), teile = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit" }).format(echt()).split(":").map(Number);
  const versatz = (19 * 60 + 40 - teile[0] * 60 - teile[1]) * 60000;
  Date.now = () => echt() + versatz;

  const abo = { endpoint: "https://vorschau.invalid/handy", toJSON: () => ({ endpoint: abo.endpoint, keys: { p256dh: "", auth: "" } }), unsubscribe: async () => true };
  const reg = { pushManager: { getSubscription: async () => abo, subscribe: async () => abo }, showNotification: async () => {} };
  const setze = (ziel, name, value) => { try { Object.defineProperty(ziel, name, { value, configurable: true }); } catch { /* fest eingebaut */ } };
  setze(navigator, "serviceWorker", { controller: null, addEventListener() {}, register: async () => reg, ready: Promise.resolve(reg) });
  setze(globalThis, "BroadcastChannel", class { postMessage() {} close() {} });
}

globalThis.Speicher = (() => {
  const meldungen = new Map(), schluessel = { pruefwert: "vorschau", daten: "daten", stand: "stand" };
  const werte = new Map([["schluessel", schluessel], ["konfig", { server: "", relays: [], vapid: "", pruefwert: "vorschau", version: "Vorschau" }], ["letzte", "vorschau"]]);
  return {
    wert: async (name) => werte.get(name),
    setze: async (name, inhalt) => { werte.set(name, inhalt); },
    merken: async (m) => { const neu = !meldungen.has(m.i); meldungen.set(m.i, { ...meldungen.get(m.i), ...m }); return neu; },
    alle: async () => [...meldungen.values()].map((m) => ({ ...m })).sort((a, b) => b.t - a.t),
    gelesen: async (kennungen) => { for (const i of kennungen) if (meldungen.has(i)) meldungen.get(i).gelesen = 1; },
    aufraeumen: async () => {},
    allesLoeschen: async () => {},
  };
})();
