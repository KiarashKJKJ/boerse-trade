// Läuft in der Testseite im iPhone-Simulator mit (tests/app_iphone.py) und schreibt auf, was dort wirklich ankommt: Finger, Klicks,
// Tastatur, Scrollen, kurze Hinweise der App, ob Mitteilungen erlaubt sind, und wie lange eine Nachricht an das System braucht. Der Test von
// außen sieht nur Bilder und Stellen auf dem Bildschirm.
(() => {
  const zeilen = [], jetzt = () => new Date().toISOString().slice(14, 22);
  const schreibe = (text) => { if (zeilen.at(-1)?.text !== text) zeilen.push({ zeit: jetzt(), text }); };
  const wort = (e) => (e?.closest ? `${e.tagName.toLowerCase()} „${(e.closest("label, button, a")?.textContent || e.placeholder || e.textContent || "").trim().slice(0, 24)}“` : "Seite");
  const seite = () => { const v = visualViewport; return `Seite ${Math.round(scrollY)}, Bild ${Math.round(v.height)} ab ${Math.round(v.offsetTop)}`; };
  for (const art of ["touchstart", "touchend", "touchcancel"]) {
    addEventListener(art, (e) => { const t = e.changedTouches[0]; schreibe(`${art} ${Math.round(t.clientX)}/${Math.round(t.clientY)} ${wort(e.target)} · ${seite()}`); }, { capture: true, passive: true });
  }
  addEventListener("click", (e) => schreibe(`click ${wort(e.target)}`), { capture: true });
  addEventListener("focusin", (e) => schreibe(`Tastatur an ${wort(e.target)}`));
  addEventListener("focusout", (e) => schreibe(`Tastatur aus ${wort(e.target)}`));
  let leitungen = 0;
  const Vorher = window.WebSocket;
  window.WebSocket = new Proxy(Vorher, { construct(ziel, args) {
    const ws = Reflect.construct(ziel, args), nr = ++leitungen, t0 = performance.now();
    if (String(args[0]).includes("yahoo")) return ws; // Kurse, im Test ausgeschaltet
    schreibe(`Leitung ${nr} wird aufgebaut`);
    for (const [art, wort] of [["open", "steht"], ["message", "bestätigt"], ["error", "gestört"]]) {
      ws.addEventListener(art, () => schreibe(`Leitung ${nr} ${wort} nach ${Math.round(performance.now() - t0)} ms`), { once: true });
    }
    return ws;
  } });
  addEventListener("DOMContentLoaded", () => {
    const h = document.getElementById("hinweis");
    if (h) new MutationObserver(() => { if (!h.hidden) schreibe(`Hinweis „${h.textContent.trim()}“`); }).observe(h, { childList: true, attributes: true, attributeFilter: ["hidden"] });
  });
  const push = window.PushManager?.prototype, anmelden = push?.subscribe;
  if (anmelden) push.subscribe = function (...wahl) { // bleibt direkt aus dem Antippen heraus, sonst fragt das iPhone nicht
    const t0 = performance.now(), lauf = anmelden.apply(this, wahl), dauer = () => `nach ${Math.round(performance.now() - t0)} ms`;
    lauf.then(() => schreibe(`Anmeldung klappt ${dauer()}`), (e) => schreibe(`Anmeldung: ${e.name}, ${e.message} ${dauer()}`));
    return lauf;
  };
  let ruhe = 0, lage = "";
  const bewegt = () => { clearTimeout(ruhe); ruhe = setTimeout(() => schreibe(seite()), 150); };
  addEventListener("scroll", bewegt, { passive: true });
  visualViewport?.addEventListener("resize", bewegt);
  setInterval(() => {
    const neu = window.Notification?.permission || "";
    if (neu !== lage) schreibe(`Mitteilungen: ${(lage = neu)}`);
    if (!zeilen.length) return;
    const info = zeilen.splice(0).map((z) => `${z.zeit} ${z.text}`).join("\n");
    fetch("/fahrt", { method: "POST", body: info }).catch(() => {});
  }, 1000);
})();
