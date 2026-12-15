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


# ---------------------------------------------------------------- Hoher Hebel mit festem Einsatz
def zock_einstellungen(cfg: dict) -> dict:
    return ((cfg or {}).get("live") or {}).get("zock") or {}


def zock_haupt(cfg: dict) -> bool:
    """Dein Stil als Hauptplan: fester Einsatz (z. B. 50 €), immer der höchste noch passende Hebel
    (30x–150x), noch am selben Tag wieder verkaufen – statt kleiner Hebel über mehrere Tage."""
    z = zock_einstellungen(cfg)
    return bool(z.get("aktiv", True) and z.get("haupt", False))


def zock_plan(lang: bool, kurs: float, atr_anteil: float, cfg: dict) -> dict:
    """Höchster Hebel aus der Liste, dessen KO-Abstand (1/Hebel) noch mindestens `min_abstand_atr`
    der typischen Tagesschwankung (ATR) beträgt – sonst der kleinste (wild=True).

    Ein Knock-out bewegt sich genau Hebel x Aktie (Wert ~ Kurs − KO-Schwelle): −50 % beim
    Zertifikat = die Aktie hat den halben Weg zur KO-Schwelle zurückgelegt. Stop und Ziel werden
    deshalb in Prozent des Zertifikats festgelegt (stop_prozent / ziel_prozent)."""
    z = zock_einstellungen(cfg)
    liste = sorted({h for h in z.get("hebel", [150, 100, 50])}, reverse=True)
    grenze = float(z.get("min_abstand_atr", 0.3)) * max(0.0, atr_anteil)
    passend = [h for h in liste if 1 / h >= grenze]
    hebel = passend[0] if passend else liste[-1]
    # Suchbereich für das Produkt: bis zu 1/3 weniger Hebel (aber nicht unter den kleinsten der Liste)
    sicher = max(liste[-1], hebel / 1.5)
    if sicher >= hebel:
        sicher = hebel / 1.25
    vz = 1 if lang else -1
    abstand = 1 / hebel
    stop_p = float(z.get("stop_prozent", 50)) / 100
    ziel_p = float(z.get("ziel_prozent", 50)) / 100
    return {
        "hebel": hebel, "abstand": abstand, "wild": not passend, "atr_anteil": atr_anteil,
        "ko": kurs * (1 - vz * abstand), "ko_sicher": kurs * (1 - vz / sicher), "hebel_sicher": sicher,
        "stop": kurs * (1 - vz * abstand * stop_p), "ziel": kurs * (1 + vz * abstand * ziel_p),
        "stop_prozent": stop_p, "ziel_prozent": ziel_p, "einsatz": float(z.get("einsatz_eur", 50)),
    }


def zock_position(richtung: str, kurs: float, atr: float, cfg: dict) -> tuple[Position, dict]:
    """Position für den Hauptplan mit hohem Hebel: fester Einsatz, KO-Schwelle 1/Hebel vom Kurs,
    Stop/Ziel in Prozent des Zertifikats, Haltedauer 0 = noch heute verkaufen."""
    p = zock_plan(richtung == "LONG", kurs, atr / kurs if kurs else 0.0, cfg)
    einsatz = p["einsatz"]
    pos = Position(
        richtung=richtung, produkt="Knock-out", hebel=float(p["hebel"]), kurs=round(kurs, 4),
        ko_schwelle=round(p["ko"], 4), stop=round(p["stop"], 4), ziel=round(p["ziel"], 4),
        stop_abstand=round(p["abstand"] * p["stop_prozent"], 6), einsatz_eur=einsatz,
        verlust_bei_stop_eur=round(einsatz * p["stop_prozent"], 2),
        gewinn_bei_ziel_eur=round(einsatz * p["ziel_prozent"], 2),
        max_verlust_eur=einsatz, hinweise=[], haltetage=0,
    )
    return pos, p
