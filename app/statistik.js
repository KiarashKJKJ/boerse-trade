// Was das System aus alten Kursen gezählt hat (signal_system/statistik.py), einmal in der Woche frisch. Es liegt auf den Relays und bleibt auf dem
// Handy: So sind die Börsen-Uhr, „Was kommt nach so einem Start?“ und „Warum bewegt sie sich?“ auch nachts und ohne Netz da. Aufbau je Aktie:
//   st  { u: je Stufe eine Zählung (Start tiefer), n: Start ohne Sprung, o: je Stufe (Start höher), a: alle Tage zusammen }, siehe zaehlung · seit: ab wann
//   uh  24 halbe Stunden, die erste beginnt um 4 Uhr New Yorker Zeit: [so weit läuft sie normalerweise, an einem von zehn Tagen mehr als das], [0, 0] = kaum Handel
//   b   [Vergleich für den Markt, so stark geht sie mit] · g so stark geht sie mit ihrer Gruppe mit · s ihre übliche Tagesbewegung in Prozent
// Kursangaben darin stehen in Hundertstel Prozent.
import { zahl } from "./chart.js";

/** 120 → „1,2 %“ */
export const hundertstel = (x, stellen = 1) => `${zahl(Math.abs(x) / 100, stellen)}\u00a0%`;
/** „24.12.2026“ */
export const datum = (tag) => `${tag.slice(8)}.${tag.slice(5, 7)}.${tag.slice(0, 4)}`;

/** Eine Zählung zum Lesen: n Starts, davon hoch am Abend höher als zur Eröffnung, zurueck so oft wurde der Schluss von gestern wieder erreicht, von und bis
 *  der Sprung, tief und hochBis wo sie am Abend meistens stand, long und short wertlose Scheine je Hebel. null: zu selten vorgekommen. */
export function zaehlung(z) {
  if (!Array.isArray(z)) return null;
  const [n, hoch, zurueck, von, bis, tief, hochBis, long, short] = z;
  return { n, hoch, zurueck, von, bis, tief, hochBis, long, short };
}

export class Statistik {
  constructor() { this.daten = null; }

  /** false: Die kennt die App schon, oder es ist etwas anderes. */
  annehmen(d) {
    if (!d || typeof d.aktien !== "object" || !Array.isArray(d.stufen) || !Array.isArray(d.hebel) || d.t <= (this.daten?.t || 0)) return false;
    this.daten = d;
    return true;
  }

  zu(s) { return this.daten?.aktien?.[s] || null; }

  /** [Name der Gruppe, die anderen darin] oder null. Steht sie in mehreren, zählt die erste. */
  gruppe(s) {
    const [name, liste] = this.daten?.gruppen?.find(([, x]) => x.includes(s)) || [];
    return name ? [name, liste.filter((x) => x !== s)] : null;
  }
}
