// Vorschau: ausgedachte Kurse, die sich ein wenig bewegen. Dieselbe Schnittstelle wie der echte Kurs-Strom.
import daten from "./daten.js";

export const KURSE = new Map([...daten.aktien.map((a) => [a.s, a.k]), ...daten.indizes.map(([, , s, k]) => [s, k]), ["QQQ", 598.2], ["SPY", 678.4]]);
const BASIS = new Map(KURSE);

function bewegen(s) {
  const mitte = BASIS.get(s), weg = KURSE.get(s) / mitte - 1; // nie weit weg vom Ausgangskurs
  KURSE.set(s, KURSE.get(s) * (1 + (Math.random() - 0.5) * 0.0007 - weg * 0.03));
}

export class LiveKurse {
  constructor(beiKurs) { this.beiKurs = beiKurs; }

  get live() { return Boolean(this.takt); }

  starten() {
    this.takt ??= setInterval(() => {
      for (const s of KURSE.keys()) {
        if (Math.random() < 0.6) continue;
        bewegen(s);
        this.beiKurs({ symbol: s, kurs: KURSE.get(s), zeit: Date.now(), prozent: 0 });
      }
    }, 1100);
  }

  beenden() {
    clearInterval(this.takt);
    this.takt = null;
  }
}
