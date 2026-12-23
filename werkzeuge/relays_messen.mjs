#!/usr/bin/env node
// Misst, welche Nostr-Relays zwischen App und System taugen: Annehmen sie unsere Einträge, kommen die beim
// Mitleser sofort an, und liegen sie danach noch da? Legt je Relay nur einen Zufalls-Eintrag ab: erst so groß wie eine
// Anmeldung, dann so groß wie eine Antwort mit allen Kerzen. Gelesen wird wie im System (Absender) und wie in der App (Fach).
//
//   node werkzeuge/relays_messen.mjs                    die eingestellten Relays (config.yaml)
//   node werkzeuge/relays_messen.mjs --alle             dazu bekannte andere, falls mal eins ersetzt werden muss
//   node werkzeuge/relays_messen.mjs wss://a wss://b    genau diese
import { randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import { ablegenBei, ART, eintrag } from "../app/rueckweg.js";

const BEKANNT = ["relay.damus.io", "nos.lol", "relay.primal.net", "relay.nostr.band", "nostr.mom", "relay.snort.social", "offchain.pub",
  "nostr.oxtr.dev", "nostr.einundzwanzig.space", "relay.nostr.net", "nostr-pub.wellorder.net", "nostr.bitcoiner.social", "relay.fountain.fm",
  "relay.mostr.pub", "purplerelay.com", "relay.0xchat.com", "nostr.data.haus", "relay.angor.io", "relay.ditto.pub", "relay.guggero.org",
  "relay.minibolt.info", "relay.mostro.network", "relay.nostr.com", "relay.wavlake.com", "nostr.azzamo.net", "nostr.hifish.org",
  "nostr.overmind.lol", "nostr.sathoarder.com", "nostrelay.circum.space", "relay.notoshi.win", "soloco.nl", "yabu.me"].map((n) => "wss://" + n);

let relays = process.argv.slice(2).filter((a) => a.startsWith("ws"));
if (!relays.length) relays = readFileSync(new URL("../config.yaml", import.meta.url), "utf8").match(/wss:\/\/[\w./-]+/g) || [];
if (process.argv.includes("--alle")) relays = [...new Set([...relays, ...BEKANNT])];
const saat = new Uint8Array(randomBytes(48)), fach = "messung-" + randomBytes(9).toString("base64url");
const inhalt = (bytes) => randomBytes(bytes).toString("base64url");
const mitFrist = (p, ms, was) => Promise.race([p, new Promise((_, f) => setTimeout(() => f(new Error(was)), ms))]);

async function messen(relay) {
  const e = { relay, verbunden: "", angenommen: "", live: "", liegt: "", hinweis: "" };
  let ws;
  try {
    const erster = await eintrag(saat, fach, inhalt(360), 900), zweiter = await eintrag(saat, fach, inhalt(5200), 900);
    let t = Date.now();
    ws = new WebSocket(relay);
    const gelesen = [], warten = new Set();
    ws.onmessage = ({ data }) => {
      let m = [];
      try { m = JSON.parse(data); } catch { return; }
      if (m[0] === "CLOSED" || m[0] === "NOTICE") e.hinweis = `${m[0]} ${String(m.at(-1)).slice(0, 70)}`;
      if (m[0] === "EVENT") gelesen.push(m);
      for (const w of [...warten]) w(m);
    };
    const bis = (pruefe, ms, was) => mitFrist(new Promise((ok) => { const w = (m) => { if (pruefe(m)) { warten.delete(w); ok(m); } }; warten.add(w); }), ms, was);
    await mitFrist(new Promise((ok, f) => { ws.onopen = ok; ws.onerror = () => f(new Error("keine Verbindung")); }), 8000, "verbindet nicht");
    e.verbunden = Date.now() - t;
    const bereit = bis((m) => m[0] === "EOSE" && m[1] === "a", 6000, "Abfrage wird nicht beantwortet");
    ws.send(JSON.stringify(["REQ", "a", { authors: [erster.pubkey], kinds: [ART] }]));
    await bereit;
    for (const x of [erster, zweiter]) {
      const da = bis((m) => m[0] === "EVENT" && m[1] === "a" && m[2].id === x.id, 8000, "kommt beim Mitleser nicht an");
      da.catch(() => {});
      t = Date.now();
      await ablegenBei(relay, x);
      e.angenommen = Date.now() - t;
      await da;
      e.live = Date.now() - t;
    }
    await new Promise((r) => setTimeout(r, 1500));
    const fertig = bis((m) => m[0] === "EOSE" && m[1] === "b", 6000, "zweite Abfrage wird nicht beantwortet");
    ws.send(JSON.stringify(["REQ", "b", { kinds: [ART], "#d": [fach] }]));
    await fertig;
    const da = gelesen.filter((m) => m[1] === "b").map((m) => m[2].id);
    e.liegt = da.length === 1 && da[0] === zweiter.id ? "ja" : `${da.length} Einträge${da.includes(zweiter.id) ? "" : ", neuester fehlt"}`;
  } catch (fehler) {
    e.hinweis = `${fehler.message.replace(relay + ": ", "")} ${e.hinweis}`.trim();
  }
  ws?.close();
  return e;
}

const ergebnis = await Promise.all(relays.map((r) => mitFrist(messen(r), 40000, "zu langsam").catch((f) => ({ relay: r, hinweis: f.message }))));
const gut = (e) => e.liegt === "ja";
ergebnis.sort((a, b) => gut(b) - gut(a) || (a.live || 1e9) - (b.live || 1e9));
for (const e of ergebnis) console.log(`${gut(e) ? "✅" : "❌"} ${e.relay.padEnd(44)} verbunden ${e.verbunden} ms · angenommen ${e.angenommen} ms · beim Mitleser ${e.live} ms · liegt danach: ${e.liegt || "–"} ${e.hinweis || ""}`);
console.log(`${ergebnis.filter(gut).length} von ${relays.length} Relays taugen`);
process.exit(ergebnis.filter(gut).length >= 2 ? 0 : 1);
