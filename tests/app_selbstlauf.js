// Läuft in der Testseite im iPhone-Simulator (tests/app_iphone.py): bedient die App selbst und meldet jeden Schritt.
// Echtes Safari lässt sich dort nicht von außen fernsteuern wie Chrome, deshalb steckt die Steuerung in der Seite.
(() => {
  const warte = (ms) => new Promise((r) => setTimeout(r, ms));
  const melde = (was, ok = true, info = "") => fetch("/bericht", { method: "POST", body: JSON.stringify({ was, ok, info: String(info).slice(0, 900) }) });
  const fehler = [];
  addEventListener("error", (e) => fehler.push(e.message || "Datei nicht geladen: " + (e.target?.src || e.target?.href)), true);
  addEventListener("unhandledrejection", (e) => fehler.push("Promise: " + (e.reason?.stack || e.reason)));
  const alt = console.error;
  console.error = (...x) => { fehler.push(x.join(" ")); alt(...x); };
  if (location.hash !== "#nur-ansehen") Object.defineProperty(navigator, "standalone", { value: true });

  const finde = (wahl, text = "") => [...document.querySelectorAll(wahl)].find((e) => e.textContent.includes(text) && e.getBoundingClientRect().height > 0);
  async function bis(tun, was, sekunden = 60) {   // der Simulator rechnet sehr langsam
    for (const ende = Date.now() + sekunden * 1000; Date.now() < ende; await warte(100)) {
      const x = tun();
      if (x) return x;
    }
    throw new Error("nicht gekommen: " + was);
  }
  const tippe = async (wahl, text = "") => (await bis(() => finde(wahl, text), `${wahl} „${text}“`)).click();

  /** Wie bewegt sich die Seite nach einem Tipp? Jede Änderung mit Zeitpunkt: „120ms:498/1310/790“ = Stelle/Höhe der Seite/Höhe des Bildschirms. */
  function verfolge() {
    const t0 = performance.now(), spur = [];
    let alt = "";
    (function takt() {
      const jetzt = `${Math.round(scrollY)}/${document.documentElement.scrollHeight}/${innerHeight}`;
      if (jetzt !== alt) spur.push(`${Math.round(performance.now() - t0)}ms:${jetzt}`);
      alt = jetzt;
      if (performance.now() - t0 < 15000) setTimeout(takt, 5);
    })();
    return spur;
  }

  let fotos = 0;
  /** Bildschirmfoto anfordern und warten, bis es gemacht ist. */
  async function foto(name) {
    await warte(2500);   // der Simulator zeichnet hinterher
    fotos += 1;
    await melde("FOTO " + name);
    for (let i = 0; i < 150; i++) {
      const antwort = await (await fetch("/weiter/json?poll=1&since=all", { cache: "no-store" })).text();
      if (antwort.split("\n").filter((z) => z.includes('"message"')).length >= fotos) return;
      await warte(200);
    }
  }

  async function lauf() {
    await melde("Browser", true, navigator.userAgent);
    await melde("Kann alles, was die App braucht", Boolean(window.CompressionStream && window.EventSource && crypto.subtle && indexedDB && window.BroadcastChannel && navigator.serviceWorker),
      `Mitteilungen: ${"PushManager" in window ? "ja" : "erst auf dem Home-Bildschirm"}`);
    const feld = await bis(() => document.getElementById("code"), "Code-Feld");
    await foto("code");
    feld.value = "https://ntfy.sh/testcode-1234567890";
    const t0 = performance.now();
    await tippe("button", "Weiter");
    await bis(() => finde("h1", "Passt!"), "Code angenommen", 120);
    await melde("Code angenommen", true, `${Math.round(performance.now() - t0)} ms`);
    await tippe("button.leise");
    await bis(() => document.querySelectorAll(".meldung").length >= 4, "Verlauf");
    await melde("Verlauf entschlüsselt und gezeigt");
    await melde("Kerzen-Chart gezeichnet", document.querySelectorAll(".meldung.kauf svg .kerze-hoch").length >= 1);
    await melde("Licht unter dem Kurs gemalt", [".licht canvas", ".fokus canvas"].every((x) => document.querySelector(x)?.width > 100), document.querySelector(".satz")?.textContent);
    await bis(() => finde(".trade"), "offener Trade");
    await foto("start");
    scrollTo(0, 640);
    await foto("start_unten");
    const vorher = scrollY;
    let spur = verfolge();
    await tippe(".meldung", "kaufen:");
    await bis(() => document.querySelector(".ganz .chart svg"), "großer Chart");
    await foto("signal");
    await melde("Geöffnete Meldung beginnt oben", scrollY < 5, `${Math.round(scrollY)} px · ${spur.join(" ")}`);
    spur = verfolge();
    await tippe("button", "Zurück");
    await bis(() => finde("h1.satz"), "wieder auf der Startseite");
    await warte(2500);
    await melde("Zurück an dieselbe Stelle", Math.abs(scrollY - vorher) < 5, `${Math.round(vorher)} → ${Math.round(scrollY)} px · ${spur.join(" ")}`);
    await tippe("button.standknopf", "Stand");
    const t1 = performance.now();
    await bis(() => finde("#blatt h2", "Stand jetzt"), "Antwort", 60);   // der Simulator hat manchmal Aussetzer
    await melde("Antwort auf eine Frage", true, `${((performance.now() - t1) / 1000).toFixed(1)} s`);
    await foto("stand");
    await tippe("#blatt .schliessen");
    await tippe("#leiste a", "Aktien");
    await bis(() => finde(".zeile"), "Aktien-Liste");
    await foto("aktien");
    await tippe(".zeile a", "Nvidia");
    await bis(() => document.querySelector(".ganz .chart svg"), "Aktien-Seite");
    await foto("aktie");
    // „Dein Schein“: ISIN und Einsatz eintippen, den Rest sucht das System heraus
    const eingabe = (name) => document.getElementById(`${name}-NVDA`);
    const schreibe = (name, text) => {
      eingabe(name).focus();
      eingabe(name).value = text;
      eingabe(name).dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText" }));
      eingabe(name).blur();
    };
    schreibe("isin", "DE000TEST017");
    const t2 = performance.now();
    await bis(() => eingabe("ko").value, "Knock-out zur ISIN");
    const [ko, kurs, hebel] = ["ko", "e", "h"].map((name) => eingabe(name).value);
    await melde("ISIN eingetippt: Der Rest kommt von selbst", ko === "138,87" && kurs === "141,70" && hebel === "50", `${((performance.now() - t2) / 1000).toFixed(1)} s · KO ${ko} · Kurs ${kurs} · Hebel ${hebel}`);
    schreibe("g", "20");
    eingabe("g").scrollIntoView({ block: "center" });
    await foto("schein");
    await tippe("button.haupt", "Ich bin drin");
    await bis(() => finde("button", "Bin raus"), "Kauf eingetragen");
    await melde("Eigener Kauf steht da", /Nvidia/.test(finde(".trade")?.textContent), finde(".trade")?.textContent.slice(0, 60));
    finde(".trade").scrollIntoView({ block: "center" });
    await foto("schein_drin");
    await tippe("button", "Bin raus");
    await bis(() => finde("h2", "Dein Schein"), "Formular wieder da");
    await warte(2500);   // die App rückt das leere Formular ins Bild
    const { left, top, width, height } = eingabe("isin").getBoundingClientRect(), dort = document.elementFromPoint(left + width / 2, top + height / 2);
    await melde("Kauf wieder ausgetragen, das leere ISIN-Feld lässt sich gleich antippen", dort === eingabe("isin") && !eingabe("isin").value,
      `${Math.round(top)} bis ${Math.round(top + height)} px von ${innerHeight}, dort liegt ${dort?.id || dort?.className || dort?.tagName || "nichts"}`);
    await foto("schein_danach");
    schreibe("isin", "DE000TEST025");
    await bis(() => eingabe("ko").value, "Knock-out zur zweiten ISIN");
    await melde("Zweite ISIN direkt nach dem Verkauf", eingabe("ko").value === "144,53", `KO ${eingabe("ko").value} · Hebel ${eingabe("h").value}`);
    const tv = document.querySelector(".tv");
    tv?.scrollIntoView();
    await warte(7000);
    await foto("tradingview");
    spur = verfolge();
    await tippe("#leiste a", "Trades");
    await foto("trades");
    await melde("Neuer Bereich beginnt oben", scrollY < 5, `${Math.round(scrollY)} px · ${spur.join(" ")}`);
    await tippe("#leiste a", "Mehr");
    await foto("mehr");
    await melde("Nichts ragt seitlich heraus", document.documentElement.scrollWidth <= innerWidth, `${document.documentElement.scrollWidth} von ${innerWidth}`);
    const reg = await navigator.serviceWorker.ready;
    await melde("Hintergrund-Teil läuft", Boolean(reg.active), "für den Start ohne Netz");
    await melde("Zeit bis zum ersten Bild", true, `${Math.round(performance.getEntriesByType("paint").at(-1)?.startTime || 0)} ms`);
  }

  addEventListener("load", async () => {
    try { await lauf(); } catch (e) { await foto("abbruch"); await melde("Durchlauf", false, e.message); }
    await melde("Keine Fehler in der App", !fehler.length, fehler.join(" | "));
    await melde("ENDE");
  });
})();
