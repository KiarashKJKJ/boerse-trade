"""Hebel, Knock-out-Schwelle, Stop-Loss und Positionsgröße.

Knock-out-Zertifikate (Turbos) bei Trade Republic: Der Hebel ergibt sich aus dem
Abstand der Knock-out-Schwelle zum Kurs:  Hebel ≈ 1 / Abstand.
  Beispiel: Kurs 100 €, KO-Schwelle 80 € -> Abstand 20 % -> Hebel ≈ 5.
Wird die Schwelle berührt (auch über Nacht durch eine Kurslücke), ist das
eingesetzte Geld praktisch komplett weg. Deshalb gilt hier:
  1. Stop-Loss liegt immer deutlich VOR der KO-Schwelle.
  2. Der Einsatz ist so klein, dass auch ein Totalverlust verkraftbar bleibt.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass


@dataclass
class Position:
    richtung: str              # LONG oder SHORT
    produkt: str               # "Knock-out" oder "Aktie direkt"
    hebel: float
    kurs: float
    ko_schwelle: float | None
    stop: float
    ziel: float
    stop_abstand: float        # in % vom Kurs (Basiswert)
    einsatz_eur: float
    verlust_bei_stop_eur: float
    gewinn_bei_ziel_eur: float
    max_verlust_eur: float     # bei Knock-out (Totalverlust)
    hinweise: list[str]
    haltetage: int = 10        # spätestens nach so vielen Handelstagen schließen

    def als_dict(self) -> dict:
        return asdict(self)


def _abrunden(x: float, schritt: float = 0.5) -> float:
    return math.floor(x / schritt) * schritt


def berechne_position(richtung: str, kurs: float, atr: float, konfidenz: float, cfg: dict,
                      max_hebel: float | None = None, haltetage: int | None = None) -> Position | None:
    """Gibt None zurück, wenn kein sinnvoller Hebel-Trade möglich ist (nur bei SHORT).

    max_hebel: zusätzliche Obergrenze (z. B. vom Risikomodell bei erhöhtem Risiko)."""
    r, k = cfg["risiko"], cfg["konto"]
    kapital = k["kapital_eur"]
    gebuehren = 2 * k["gebuehr_pro_order_eur"]
    hinweise: list[str] = []

    stop_abstand = r["stop_atr_faktor"] * atr / kurs
    ko_min_abstand = max((r["stop_atr_faktor"] + r["ko_puffer_atr_faktor"]) * atr / kurs, r["min_ko_abstand"])

    # Hebel: je sicherer das Signal, desto näher an max_hebel – aber nie so hoch,
    # dass die KO-Schwelle zu nah am Kurs liegt.
    hebel_wunsch = k["min_hebel"] + (k["max_hebel"] - k["min_hebel"]) * max(0.0, min(1.0, konfidenz))
    obergrenze = min(k["max_hebel"], max_hebel) if max_hebel else k["max_hebel"]
    hebel = _abrunden(min(hebel_wunsch, obergrenze, 1 / ko_min_abstand))

    if hebel < k["min_hebel"]:
        if richtung == "SHORT":
            return None
        hebel = 1.0
        hinweise.append("Zu schwankungsreich für einen sicheren Hebel – wenn überhaupt, Aktie direkt kaufen.")

    vz = 1 if richtung == "LONG" else -1
    if hebel > 1:
        produkt = "Knock-out"
        ko_schwelle = kurs * (1 - vz / hebel)
    else:
        produkt = "Aktie direkt"
        ko_schwelle = None

    stop = kurs * (1 - vz * stop_abstand)
    ziel = kurs * (1 + vz * r["ziel_rr"] * stop_abstand)

    # Positionsgröße: Verlust bis zum Stop = risiko_pro_trade des Kapitals
    verlust_anteil_bei_stop = hebel * stop_abstand  # Anteil des Einsatzes
    einsatz = kapital * k["risiko_pro_trade"] / verlust_anteil_bei_stop
    if produkt == "Knock-out":
        deckel = kapital * k["max_totalverlust_pro_position"]
        if einsatz > deckel:
            einsatz = deckel
            hinweise.append("Einsatz begrenzt, damit ein Knock-out (Totalverlust) verkraftbar bleibt.")
    else:
        einsatz = min(einsatz, kapital * 0.25)
    einsatz = math.floor(einsatz / 10) * 10

    if einsatz < 25:
        hinweise.append("Sehr kleiner Einsatz – 2 € Gebühren (Kauf + Verkauf) fallen stark ins Gewicht.")

    return Position(
        richtung=richtung,
        produkt=produkt,
        hebel=hebel,
        kurs=round(kurs, 2),
        ko_schwelle=round(ko_schwelle, 2) if ko_schwelle else None,
        stop=round(stop, 2),
        ziel=round(ziel, 2),
        stop_abstand=round(stop_abstand, 4),
        einsatz_eur=einsatz,
        verlust_bei_stop_eur=round(einsatz * verlust_anteil_bei_stop + gebuehren, 2),
        gewinn_bei_ziel_eur=round(einsatz * hebel * r["ziel_rr"] * stop_abstand - gebuehren, 2),
        max_verlust_eur=round(einsatz + gebuehren, 2),
        hinweise=hinweise,
        haltetage=haltetage if haltetage is not None else r["max_haltedauer_tage"],
    )


def skaliere_position(pos: Position, faktor: float, cfg: dict, hinweis: str | None = None) -> Position:
    """Einsatz verkleinern (z. B. Klumpenrisiko oder KI-Bedenken); Hebel, Stop und KO bleiben."""
    k, r = cfg["konto"], cfg["risiko"]
    gebuehren = 2 * k["gebuehr_pro_order_eur"]
    pos.einsatz_eur = math.floor(pos.einsatz_eur * faktor / 10) * 10
    pos.verlust_bei_stop_eur = round(pos.einsatz_eur * pos.hebel * pos.stop_abstand + gebuehren, 2)
    pos.gewinn_bei_ziel_eur = round(pos.einsatz_eur * pos.hebel * r["ziel_rr"] * pos.stop_abstand - gebuehren, 2)
    pos.max_verlust_eur = round(pos.einsatz_eur + gebuehren, 2)
    if hinweis:
        pos.hinweise.append(hinweis)
    return pos
