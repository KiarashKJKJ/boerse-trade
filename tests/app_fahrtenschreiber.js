// Läuft in der Testseite im iPhone-Simulator mit (tests/app_iphone.py, Teil „einrichten“) und schreibt auf, was dort wirklich ankommt:
// Finger, Klicks, Tastatur, Scrollen. Der Test von außen sieht nur Bilder und Stellen auf dem Bildschirm.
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
  let ruhe = 0;
  const bewegt = () => { clearTimeout(ruhe); ruhe = setTimeout(() => schreibe(seite()), 150); };
  addEventListener("scroll", bewegt, { passive: true });
  visualViewport?.addEventListener("resize", bewegt);
  setInterval(() => {
    if (!zeilen.length) return;
    const info = zeilen.splice(0).map((z) => `${z.zeit} ${z.text}`).join("\n");
    fetch("/fahrt", { method: "POST", body: info }).catch(() => {});
  }, 1000);
})();
