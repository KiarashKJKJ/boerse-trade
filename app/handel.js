// Der Knopf zu Trade Republic. Jede Aktie und jeder Schein hat dort eine eigene Seite. Ob das Handy dafür gleich die App öffnet oder nur die Website,
// steht nirgends geschrieben. Deshalb fragt die App nach dem ersten Antippen einmal nach. Geht nur die Website auf, kopiert der Knopf ab dann die
// ISIN: Damit findet die Suche in Trade Republic jeden Schein.
import { el, symbol } from "./ansicht.js";

export const adresse = (isin) => `https://app.traderepublic.com/instrument/${isin}`;
const kopieren = async (isin) => { try { await navigator.clipboard.writeText(isin); return true; } catch { return false; } };

export class Handel {
  /** weg: „“ = noch nie benutzt, „offen“ = angetippt, aber noch keine Antwort, „app“ = öffnet die App, „isin“ = lieber nur kopieren
   *  wo: neben welchem Knopf die Frage steht · app: { merken(weg), melde(text), neu() = Seite neu zeichnen } */
  constructor(app) { Object.assign(this, { app, weg: "", wo: "kopf", kopiert: false }); }

  setzen(weg) {
    this.weg = weg;
    this.app.merken(weg);
  }

  knopf(isin, wort, klasse = "knopf", wo = "kopf") {
    if (!isin) return null;
    if (this.weg === "isin") {
      return el("button", { type: "button", class: klasse, onclick: async () => this.app.melde((await kopieren(isin)) ? "ISIN kopiert. Füge sie in Trade Republic in die Suche ein." : `Suche in Trade Republic nach ${isin}.`) }, symbol("kopie"), "ISIN kopieren");
    }
    return el("a", { class: klasse, href: adresse(isin), target: "_blank", rel: "noopener noreferrer", onclick: () => {
      if (this.weg === "app") return;
      this.wo = wo;
      kopieren(isin).then((klappt) => { this.kopiert = klappt; }); // falls nur die Website aufgeht
      this.setzen("offen");
      setTimeout(() => this.app.neu(), 1200); // erst, wenn der Link auf ist: Würde der Knopf jetzt ersetzt, ginge das Antippen verloren
    } }, symbol("link"), wort);
  }

  /** Steht unter dem Knopf, bis sie beantwortet ist. */
  frage(wo = this.wo) {
    if (this.weg !== "offen" || wo !== this.wo) return null;
    const antwort = (wort, weg, danke) => el("button", { type: "button", class: "knopf", onclick: () => { this.setzen(weg); this.app.melde(danke); this.app.neu(); } }, wort);
    return el("div", { class: "karte handel", role: "group", "aria-label": "Trade Republic" }, el("b", null, "Ging gerade die App von Trade Republic auf?"),
      el("div", { class: "knoepfe" }, antwort("Ja", "app", "✅ Super, dann bleibt es so."), antwort("Nein, nur die Website", "isin", "Ab jetzt kopiert der Knopf die ISIN. Ändern kannst du das unter „Mehr“.")),
      this.kopiert && el("p", { class: "leise" }, "Die ISIN ist schon kopiert. Du kannst sie dort in die Suche einfügen."));
  }

  /** Für „Mehr“: umstellen, was der Knopf macht. */
  einstellung() {
    const nurIsin = this.weg === "isin", wahl = (wort, an, weg) => el("button", { type: "button", "aria-pressed": String(an), onclick: () => { if (!an) { this.setzen(weg); this.app.neu(); } } }, wort);
    return el("div", { class: "karte" }, el("h2", null, "Knopf zu Trade Republic"),
      el("div", { class: "takte zwei", role: "group", "aria-label": "Was der Knopf macht" }, wahl("Direkt öffnen", !nurIsin, "app"), wahl("ISIN kopieren", nurIsin, "isin")),
      el("p", { class: "leise" }, nurIsin ? "Der Knopf kopiert die ISIN. Füge sie in Trade Republic in die Suche ein." : "Der Knopf öffnet bei Trade Republic gleich die Aktie oder deinen Schein. Geht bei dir nur die Website auf, nimm „ISIN kopieren“."));
  }
}
