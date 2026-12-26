// Hintergrund-Teil der App: nimmt Mitteilungen an, auch wenn die App geschlossen ist,
// und hält die App-Dateien bereit, damit sie sofort (und ohne Netz) startet.
importScripts("speicher.js");

const VERSION = "__VERSION__";
const DATEIEN = ["./", "stil.css", "app.js", "ansicht.js", "antworten.js", "chart.js", "frageblatt.js", "fragen.js", "frueher.js", "halten.js", "handel.js", "boersenstart.js", "boersenuhr.js", "kalender.js", "kanal.js", "krypto.js", "kurse.js", "licht.js", "rechner.js", "rennen.js", "rueckweg.js", "satz.js", "schein.js", "speicher.js",
  "spruenge.js", "starts.js", "statistik.js", "stimmung.js", "symbole.js", "uszahlen.js", "waechter.js", "warum.js",
  "lib/secp256k1.js", "schrift/inter-tight.woff2", "korn.png", "manifest.webmanifest", "icons/ausbruch-256.png", "icons/ausbruch-zeichen.png"];
const PFADE = new Map(DATEIEN.map((d) => [new URL(d, registration.scope).pathname, d]));

self.addEventListener("install", (e) => e.waitUntil((async () => {
  const lager = await caches.open("app-" + VERSION);
  await lager.addAll(DATEIEN.map((d) => new Request(d, { cache: "reload" })));
  await self.skipWaiting();
})()));

self.addEventListener("activate", (e) => e.waitUntil((async () => {
  for (const name of await caches.keys()) if (name.startsWith("app-") && name !== "app-" + VERSION) await caches.delete(name);
  await self.clients.claim();
})()));

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (PFADE.has(url.pathname) || url.pathname.endsWith("/index.html")) e.respondWith(ausLager(e.request, PFADE.get(url.pathname) || "./"));
});

async function ausLager(anfrage, datei) {
  const lager = await caches.open("app-" + VERSION);
  return (await lager.match(new URL(datei, registration.scope).href, { ignoreSearch: true })) || fetch(anfrage);
}

self.addEventListener("push", (e) => e.waitUntil(annehmen(e)));

/** iPhone (Declarative Web Push): Das System zeigt die Mitteilung selbst, hier wird sie nur gemerkt.
 *  Andere Browser: Mitteilung hier anzeigen. */
async function annehmen(e) {
  let n = e.notification, zeigen = null;
  if (!n) {
    let d = null;
    try { d = e.data?.json(); } catch { /* unlesbar */ }
    n = d?.notification || { title: "Börsen-Signale", body: "Neue Meldung – tippe zum Öffnen." };
    zeigen = self.registration.showNotification(n.title, { body: n.body, tag: n.tag, icon: "icons/ausbruch-256.png", badge: "icons/ausbruch-zeichen.png", lang: "de",
      data: { url: n.navigate || "./", ...n.data } });
  }
  const daten = n.data || {};
  const merken = (async () => {
    if (!daten.i) return;
    await Speicher.merken({ ...daten, url: undefined, h: n.title, x: n.body || "" });
    const ungelesen = (await Speicher.alle()).filter((m) => !m.gelesen && m.a !== "antwort").length;
    await self.navigator.setAppBadge?.(ungelesen);
    new BroadcastChannel("signale").postMessage({ typ: "neu", i: daten.i });
  })();
  await Promise.allSettled([zeigen, merken]);
}

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || "./", registration.scope).href;
  e.waitUntil((async () => {
    const [fenster] = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (!fenster) return self.clients.openWindow(url);
    new BroadcastChannel("signale").postMessage({ typ: "oeffnen", url });
    return fenster.focus();
  })());
});
