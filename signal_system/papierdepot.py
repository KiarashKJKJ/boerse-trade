"""Papierdepot: Das System handelt jedes Live-Signal automatisch auf dem Papier mit.

So siehst du nach einigen Wochen schwarz auf weiß, ob die Signale "theoretisch
funktionieren" – mit Hebel, Knock-outs, Spread, Gebühren und Haltekosten.
Gespeichert in data/papierdepot.json.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime

from .config import ordner


@dataclass
class PapierTrade:
    id: str
    symbol: str
    name: str
    richtung: str
    region: str
    waehrung: str
    einstieg: float
    zeit: str
    hebel: float
    ko: float | None
    stop: float
    stop_start: float
    ziel: float
    einsatz: float
    haltetage: int
    status: str = "offen"
    einstand: bool = False
    ausstieg: float | None = None
    ausstieg_zeit: str | None = None
    grund: str | None = None
    rendite: float | None = None
    ergebnis_eur: float | None = None
    letzter_kurs: float | None = None
    letzter_check: str | None = None
    notizen: list[str] = field(default_factory=list)

    @property
    def vz(self) -> int:
        return 1 if self.richtung == "LONG" else -1

    def r_einheit(self) -> float:
        """1 R = Abstand Einstieg–ursprünglicher Stop (im Kurs der Aktie)."""
        return abs(self.einstieg - self.stop_start)


class Papierdepot:
    def __init__(self, trades: list[PapierTrade], pfad=None):
        self.trades = trades
        self.pfad = pfad or ordner("data") / "papierdepot.json"

    @classmethod
    def lade(cls) -> "Papierdepot":
        pfad = ordner("data") / "papierdepot.json"
        try:
            daten = json.loads(pfad.read_text(encoding="utf-8"))
            return cls([PapierTrade(**t) for t in daten.get("trades", [])], pfad)
        except (FileNotFoundError, json.JSONDecodeError, TypeError):
            return cls([], pfad)

    def speichern(self):
        self.pfad.write_text(json.dumps({"trades": [asdict(t) for t in self.trades]}, ensure_ascii=False, indent=1),
                             encoding="utf-8")

    # ------------------------------------------------------------ Abfragen
    def offene(self) -> list[PapierTrade]:
        return [t for t in self.trades if t.status == "offen"]

    def geschlossene(self, seit: str | None = None) -> list[PapierTrade]:
        return [t for t in self.trades if t.status == "geschlossen" and (seit is None or (t.ausstieg_zeit or "") >= seit)]

    def offen_fuer(self, symbol: str) -> PapierTrade | None:
        return next((t for t in self.offene() if t.symbol == symbol), None)

    # ------------------------------------------------------------ Rechnen
    @staticmethod
    def rendite(t: PapierTrade, kurs: float, zeit: datetime, cfg: dict, knockout: bool = False) -> float:
        """Rendite auf den Einsatz (Zertifikat) nach Spread und Haltekosten."""
        if knockout:
            return -1.0
        lc = cfg.get("live", {})
        start = datetime.fromisoformat(t.zeit)
        spread = lc.get("papier_spread", 0.004)
        if t.haltetage == 0:
            # Tages-Trade mit hohem Hebel: größerer Spread (relativ zum kleinen Zertifikatspreis),
            # Finanzierungskosten fallen nur über Nacht an
            spread = (lc.get("zock") or {}).get("spread", spread)
            tage = max(0, (zeit.date() - start.date()).days)
        else:
            tage = max(1, (zeit - start).days + 1)
        r = t.hebel * t.vz * (kurs / t.einstieg - 1)
        r -= spread + max(0.0, t.hebel - 1) * lc.get("finanzierung_pa", 0.07) * tage / 365
        return max(-1.0, r)

    def eroeffnen(self, sig: dict, kurs: float, pos, zeit: datetime) -> PapierTrade:
        t = PapierTrade(
            id=f"{sig['symbol']}-{zeit:%Y%m%d%H%M}", symbol=sig["symbol"], name=sig["name"],
            richtung=pos.richtung, region=sig.get("region", "DE"), waehrung=sig.get("waehrung", "€"),
            einstieg=round(kurs, 4), zeit=zeit.isoformat(timespec="seconds"), hebel=pos.hebel,
            ko=pos.ko_schwelle, stop=pos.stop, stop_start=pos.stop, ziel=pos.ziel, einsatz=pos.einsatz_eur,
            haltetage=pos.haltetage, letzter_kurs=kurs, letzter_check=zeit.isoformat(timespec="seconds"),
        )
        self.trades.append(t)
        return t

    def schliessen(self, t: PapierTrade, kurs: float, grund: str, zeit: datetime, cfg: dict) -> PapierTrade:
        gebuehren = 2 * cfg["konto"]["gebuehr_pro_order_eur"]
        t.rendite = round(self.rendite(t, kurs, zeit, cfg, knockout=(grund == "knockout")), 4)
        t.ergebnis_eur = round(t.einsatz * t.rendite - gebuehren, 2)
        t.ausstieg, t.ausstieg_zeit, t.grund, t.status = round(kurs, 4), zeit.isoformat(timespec="minutes"), grund, "geschlossen"
        return t

    def bilanz(self, seit: str | None = None, cfg: dict | None = None, jetzt: datetime | None = None) -> dict:
        zu = self.geschlossene(seit)
        ergebnisse = [t.ergebnis_eur or 0.0 for t in zu]
        gewinner = [e for e in ergebnisse if e > 0]
        verlierer = [e for e in ergebnisse if e <= 0]
        offen_eur = 0.0
        if cfg and jetzt:
            for t in self.offene():
                if t.letzter_kurs:
                    offen_eur += t.einsatz * self.rendite(t, t.letzter_kurs, jetzt, cfg)
        return {
            "trades": len(zu),
            "gewinner": len(gewinner),
            "trefferquote": len(gewinner) / len(zu) if zu else 0.0,
            "summe_eur": round(sum(ergebnisse), 2),
            "profit_faktor": round(sum(gewinner) / -sum(verlierer), 2) if verlierer and sum(verlierer) < 0 else None,
            "bester": max(ergebnisse) if ergebnisse else 0.0,
            "schlechtester": min(ergebnisse) if ergebnisse else 0.0,
            "knockouts": sum(t.grund == "knockout" for t in zu),
            "offen": len(self.offene()),
            "offen_eur": round(offen_eur, 2),
        }
