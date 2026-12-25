// Gewinn-Wächter: Bist du gut im Plus und der Kurs dreht, klingelt es, bevor der Gewinn wieder weg ist. Das macht das System
// (signal_system/waechter.py), auch wenn die App zu ist. Hier steht, worauf er gerade wartet, und hier stellst du ein, wie früh er sich meldet.
// Stufen und Rechnung sind dieselben wie dort.
import { el, symbol } from "./ansicht.js";
import { prozent, zahl } from "./chart.js";
import { kursBei, rendite } from "./rechner.js";

/** Stufe → [Name, ab welchem Höchststand er aufpasst (0,4 = 40 % im Plus), welcher Teil davon weg sein muss, derselbe Teil in Worten] */
export const STUFEN = { frueh: ["Früh", 0.25, 0.25, "ein Viertel"], normal: ["Normal", 0.4, 1 / 3, "ein Drittel"], spaet: ["Spät", 0.5, 0.5, "die Hälfte"], aus: ["Aus"] };
const WIEDER = 0.2; // Danach passt er erst wieder auf, wenn der Höchststand noch einmal so viel höher liegt

/** Wie lage() im System. p: dein Kauf (mx = bester Kurs seitdem, gk = [bester Kurs, als er zuletzt geklingelt hat, welcher Teil da weg war]).
 *  hoch: dein Höchststand · ab: von diesem Höchststand an passt er auf · grenze: der Kurs, an dem er klingelt, null = er passt noch nicht auf */
export function lage(stufe, p) {
  const [, von, weg] = STUFEN[stufe] || STUFEN.normal, bester = p.mx ?? p.e, hoch = rendite(p, bester);
  if (!weg) return { hoch, ab: null, grenze: null };
  const ab = p.gk && weg <= p.gk[1] + 0.001 ? Math.max(von, rendite(p, p.gk[0]) + WIEDER) : von; // ein Drittel kommt als 0,3333 an
  return { hoch, ab, grenze: hoch >= ab ? bester - ((p.r === "SHORT" ? -1 : 1) * hoch * weg * p.e) / p.h : null };
}

/** Worauf er gerade wartet. kurs: der Kurs jetzt, vielleicht ist das ein neuer Höchststand, den das System noch nicht gemeldet hat. */
export function wartetAuf(stufe, p, kurs) {
  if (stufe === "aus") return "Ausgeschaltet. Gemeldet werden nur Ziel, Stop und ein naher Knock-out.";
  const besser = p.r === "SHORT" ? Math.min : Math.max, l = lage(stufe, { ...p, mx: besser(p.mx ?? p.e, kurs ?? p.k) }), preis = (k) => `${zahl(k)}\u00a0${p.w}`;
  if (l.grenze === null) return `${p.gk ? "Hat schon geklingelt. Er passt wieder auf" : "Er passt auf"}, sobald du ${zahl(100 * l.ab, 0)}\u00a0% im Plus bist, also bei etwa ${preis(kursBei(p, l.ab))}.`;
  return `Dein Höchststand: ${prozent(l.hoch, 0)}. Er klingelt bei etwa ${preis(l.grenze)}, dann sind noch rund ${prozent(rendite(p, l.grenze), 0)} da.`;
}

/** text: das Element mit dem Satz dazu, worauf er wartet. Fehlt es, steht da nur, was er macht. stumm: Auf diesem Handy sind die Mitteilungen aus */
export function waechterKarte(stufe, setzen, { text = null, stumm = false } = {}) {
  const [name, ab, , teil] = STUFEN[stufe];
  return el("section", { class: "karte waechter" }, el("h2", null, symbol("glocke"), "Gewinn-Wächter"),
    text || el("p", null, "Du bist gut im Plus und der Kurs dreht? Dann klingelt es, bevor der Gewinn wieder weg ist. Das gilt für die Käufe, die du in der App einträgst."),
    el("div", { class: "takte vier", role: "group", "aria-label": "Wie früh soll er klingeln?" }, Object.entries(STUFEN).map(([k, [wort]]) =>
      el("button", { type: "button", "aria-pressed": String(k === stufe), onclick: () => setzen(k) }, wort))),
    stumm && stufe !== "aus" && el("p", { class: "mit-symbol" }, symbol("warnung", "symbol warm"), el("span", null, "Klingeln kann er nur, wenn auf diesem Handy die Mitteilungen eingeschaltet sind.")),
    el("p", { class: "leise" }, stufe === "aus" ? "Solange er aus ist, warnt dich niemand, wenn ein Gewinn wieder schrumpft."
      : `${name}: Er passt auf, sobald du ${zahl(100 * ab, 0)} % im Plus warst, und klingelt, wenn ${teil} davon wieder weg ist. Ob es danach noch einmal besser wird, weiß niemand.`));
}
