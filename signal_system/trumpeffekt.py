"""Was der Nasdaq 100 nach früheren Trump-Beiträgen gemacht hat: „Nach seinen letzten 20 Beiträgen über neue Zölle … ist er 14-mal gefallen.“

Einmal in der Woche (run_trumpeffekt.py, am Sonntag mit dem Backtest) kommen alle seine Beiträge der letzten zwei Jahre aus einem öffentlichen
Archiv. Dieselben Regeln wie beim Trump-Alarm suchen die heraus, die den ganzen Markt betreffen. Stundenkurse des Nasdaq-Futures, der auch nachts
läuft, zeigen, wo er davor stand und wo beim nächsten US-Börsenschluss. Mehrere Beiträge zum selben Thema vor demselben Schluss zählen einmal.

Gespeichert werden nur Anzahlen (data/trumpeffekt.json). In der Meldung steht immer dabei, was normal wäre: An fast jedem zweiten Tag fällt der
Nasdaq auch ohne ihn. Es sind wenige Fälle, also ist das eine Statistik und keine Vorhersage.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Iterable

import numpy as np
import pandas as pd
import requests

from . import trump
from .config import ordner
from .data import USER_AGENT
from .live_logik import us_handelstag

ARCHIV = "https://ix.cnn.io/data/truth-social/truth_archive.json"  # eine Datei mit allen Beiträgen, alle fünf Minuten neu
FUTURE = "NQ=F"
ZURUECK = timedelta(days=725)     # so weit reichen die Stundenkurse von Yahoo
ANZAHL, MINDESTENS = 20, 8        # so viele Fälle stehen in der Meldung, mit weniger als acht steht dort nichts
GILT = timedelta(days=45)         # älter sagen wir nichts mehr: Dann ist die Rechnung am Sonntag mehrmals ausgefallen
STUNDE = timedelta(hours=1)
THEMEN = {  # Kürzel: (Beiträge über …, erwartete Richtung, was in trump.py dazugehört)
    "streit": ("neue Zölle und Handelsstreit", -1, {"Zölle", "Streit zwischen USA und China", "Handelsgespräche geplatzt", "Exportregeln und Verbote"}),
    "handel": ("weniger Zölle und Handelsabkommen", 1, {"Zölle gelockert", "Handelsabkommen", "Entspannung zwischen USA und China", "Handelsgespräche",
                                                        "Exportregeln gelockert"}),
    "krieg": ("Krieg und Angriffe", -1, {"Krieg und Angriffe", "Waffenruhe in Gefahr"}),
    "ruhe": ("Waffenruhe und Entspannung", 1, {"Waffenruhe"}),
    "fed": ("die Notenbank", -1, {"Streit um die Notenbank"}),
    "boerse": ("den Aktienmarkt", 1, {"Trump zum Aktienmarkt"}),
}


def thema(klasse: str, richtung: float) -> str:
    return next((k for k, (_, r, klassen) in THEMEN.items() if klasse in klassen and r * richtung > 0), "")


# ---------------------------------------------------------------- Rechnen
def _schluss(zeit: datetime) -> datetime:
    """Der US-Börsenschluss, bis zu dem wir schauen. Eine Stunde Zeit soll die Börse mindestens haben, sonst zählt der nächste."""
    return us_handelstag(zeit + STUNDE)[1]


def faelle(beitraege: Iterable[tuple[datetime, str]]) -> dict[str, list[datetime]]:
    """Je Thema, wann er darüber schrieb. Gezählt wird, was auch der Alarm meldet: Ankündigungen für den ganzen Markt, keine Randnotizen."""
    gefunden: dict[str, dict[datetime, datetime]] = {}
    for zeit, text in sorted(beitraege):
        l = trump.lesen(text, zeit)
        if l and l.wirkung >= 2 and not l.nur_aktie and (k := thema(l.klasse, l.richtung)):
            gefunden.setdefault(k, {}).setdefault(_schluss(zeit), zeit)
    return {k: list(v.values()) for k, v in gefunden.items()}


class Verlauf:
    """Stundenkerzen, die auch nachts laufen."""

    def __init__(self, kerzen: pd.DataFrame):
        self.ende = np.array([t.timestamp() + 3600 for t in kerzen.index])  # der Zeitstempel einer Kerze ist ihr Anfang
        self.preis = kerzen["close"].to_numpy(float)

    def ausgang(self, zeit: datetime) -> tuple[float, float] | None:
        """Wie weit ging es bis zum Börsenschluss: ab dem letzten Kurs vor dem Beitrag und ab der ersten vollen Stunde danach? None = Kurse fehlen."""
        zu = _schluss(zeit)
        i, j = np.searchsorted(self.ende, zeit.timestamp(), side="right"), np.searchsorted(self.ende, zu.timestamp(), side="right") - 1
        if not 0 < i <= j or zeit.timestamp() - self.ende[i - 1] > 4 * 86400 or zu.timestamp() - self.ende[j] > 7200:
            return None
        return float(self.preis[j] / self.preis[i - 1] - 1), float(self.preis[j] / self.preis[i] - 1)

    def faellt_sonst(self) -> float:
        """Anteil: Wie oft steht der Kurs bis zum Schluss tiefer, wenn man irgendwann hinsieht?"""
        alle = [x[0] for e in self.ende if (x := self.ausgang(datetime.fromtimestamp(e, timezone.utc)))]
        return sum(x < 0 for x in alle) / len(alle) if alle else 0.0


def _auffaellig(mal: int, n: int, normal: float) -> float:
    """Wie weit liegt die Anzahl neben dem Üblichen? Zwischen −2 und 2 kommt das auch durch Zufall ständig vor."""
    return (mal - n * normal) / (n * normal * (1 - normal)) ** 0.5 if n and 0 < normal < 1 else 0.0


def rechne(beitraege: Iterable[tuple[datetime, str]], kerzen: pd.DataFrame) -> dict:
    v = Verlauf(kerzen)
    faellt, themen = v.faellt_sonst(), {}
    for k, zeiten in faelle(beitraege).items():
        richtung = THEMEN[k][1]
        normal = faellt if richtung < 0 else 1 - faellt
        wege = [x for t in zeiten if (x := v.ausgang(t))]
        ganz, spaeter = [bool(a * richtung > 0) for a, _ in wege], [bool(b * richtung > 0) for _, b in wege]
        letzte = ganz[-ANZAHL:]
        weit, danach = _auffaellig(sum(ganz), len(ganz), normal), _auffaellig(sum(spaeter), len(spaeter), normal)
        klar = abs(weit) >= 2 and weit * (sum(letzte) - normal * len(letzte)) > 0
        themen[k] = {"n": len(letzte), "mal": sum(letzte), "normal": round(normal * len(letzte)), "klar": klar, "gleich": klar and weit > 0 and danach < 1,
                     "alle": len(ganz), "alle_mal": sum(ganz), "spaeter_mal": sum(spaeter), "schnitt": round(100 * float(np.mean([a for a, _ in wege])), 2) if wege else 0.0}
    return {"faellt": round(faellt, 3), "themen": themen}


# ---------------------------------------------------------------- Holen
def _von_bluesky(konto: str, ab: datetime) -> list[trump.Beitrag]:
    """Seite für Seite zurück bis `ab`. Die Teile eines langen Beitrags können auf zwei Seiten stehen: erst alles holen, dann lesen."""
    eintraege, weiter = [], ""
    for _ in range(500):
        r = requests.get(trump.BLUESKY, params={"actor": konto, "limit": "100", "filter": "posts_and_author_threads"} | ({"cursor": weiter} if weiter else {}),
                         headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=20)
        r.raise_for_status()
        d = r.json()
        seite, weiter = d.get("feed") or [], d.get("cursor") or ""
        eintraege += seite
        if not seite or not weiter or datetime.fromisoformat(seite[-1]["post"]["indexedAt"].replace("Z", "+00:00")) < ab:
            break
        time.sleep(0.3)
    return [b for b in trump.lies_bluesky({"feed": eintraege}) if b.zeit >= ab]


def hole(cfg: dict, ab: datetime, log=print) -> list[tuple[datetime, str]]:
    """Alle Beiträge seit `ab`: aus dem Archiv von CNN, und wenn das nicht antwortet, vom schnellen Spiegel des Trump-Alarms."""
    try:
        r = requests.get(ARCHIV, headers={"User-Agent": USER_AGENT}, timeout=90)
        r.raise_for_status()
        if gefunden := trump.lies_archiv(r.json(), ab):
            log(f"Trump-Effekt: {len(gefunden)} Beiträge aus dem Archiv, {len(r.content) / 1e6:.0f} MB")
            return [(b.zeit, b.text) for b in gefunden]
        log("Trump-Effekt: Das Archiv ist leer")
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as f:
        log(f"Trump-Effekt: Archiv nicht lesbar ({type(f).__name__})")
    konto = next(q["trump"].partition(":")[2] for q in cfg["news"]["schnelle_quellen"] if str(q.get("trump", "")).startswith("bluesky:"))
    gefunden = _von_bluesky(konto, ab)
    log(f"Trump-Effekt: {len(gefunden)} Beiträge von Bluesky")
    return [(b.zeit, b.text) for b in gefunden]


# ---------------------------------------------------------------- Gemerkt
def _datei():
    return ordner("data") / "trumpeffekt.json"


def merke(d: dict, jetzt: datetime) -> None:
    _datei().write_text(json.dumps(d | {"stand": jetzt.isoformat(timespec="seconds")}, ensure_ascii=False, indent=1), encoding="utf-8")


def satz(klasse: str, richtung: float, jetzt: datetime) -> str:
    """Die Zeile für die Meldung oder „“."""
    k = thema(klasse, richtung)
    try:
        d = json.loads(_datei().read_text(encoding="utf-8")) if k else {}
        t = d.get("themen", {}).get(k)
        if not t or t["n"] < MINDESTENS or jetzt - datetime.fromisoformat(d["stand"]) > GILT:
            return ""
        n, mal, normal = t["n"], t["mal"], t["normal"]
        if abs(mal - normal) <= 1:
            dazu = f"Normal wären {normal}, also {'kein' if mal == normal else 'kaum ein'} Unterschied."
        elif not t["klar"]:
            dazu = f"Normal wären {normal}, der Unterschied kann Zufall sein."
        else:
            dazu = f"Normal wären {normal}." + (" Meist war das nach der ersten Stunde schon vorbei." if t["gleich"] else "")
        return (f"📊 Nach seinen letzten {n} Beiträgen über {THEMEN[k][0]} ist der Nasdaq 100 bis US-Börsenschluss {mal}-mal "
                f"{'gefallen' if THEMEN[k][1] < 0 else 'gestiegen'}. {dazu}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""
