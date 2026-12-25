"""Gewinn-Wächter: klingelt, wenn von einem guten Gewinn zu viel wieder weg ist, und zwar bevor er ganz weg ist.

Zu jedem eigenen Kauf merkt er sich den besten Kurs seitdem. War der Schein damit weit genug im Plus und ist ein Teil dieses Gewinns wieder weg,
kommt sofort eine Meldung. Wie früh, stellt jeder auf seinem Handy ein. Ob der Kurs danach weiter fällt oder noch einmal steigt, weiß er nicht.

Was er sich merkt, steht beim Kauf (siehe Bedienung._drin):
  hoch       bester Kurs der Aktie seit dem Kauf (bei Short der tiefste)
  geklingelt [bester Kurs, als er zuletzt geklingelt hat, welcher Teil des Gewinns da weg war]
  zuvor      [Kurs, wann] vom letzten Nachsehen
  stufe      zuletzt eingestellte Stufe
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from .papierdepot import PapierTrade
from .report import eur, pm_eur, pm_prozent

# Stufe -> (ab welchem Höchststand er aufpasst: 0,4 = 40 % im Plus, welcher Teil davon weg sein muss, bis er klingelt). Dieselben Zahlen stehen in
# app/waechter.js. Mit Zufallskursen klingelt „normal“ bei gut jedem zweiten Kauf, meist zwei, drei Minuten nach dem Höchststand.
STUFEN = {"frueh": (0.25, 0.25), "normal": (0.40, 1 / 3), "spaet": (0.50, 0.50), "aus": None}
WIEDER = 0.20                  # Danach passt er erst wieder auf, wenn der Höchststand noch einmal so viel höher liegt
Gewinn = Callable[[float], float]   # Kurs der Aktie -> was der Schein bringt (0,4 = 40 % im Plus)


def besser(t: PapierTrade, a: float, b: float) -> float:
    """Der Kurs, bei dem der Schein mehr wert ist: bei Long der höhere, bei Short der tiefere."""
    return max(a, b) if t.vz > 0 else min(a, b)


def anfang(t: PapierTrade, kurs: float, jetzt: datetime, alt: dict | None = None) -> dict:
    """Merkzettel für einen neuen Kauf. alt: der bisherige Eintrag. Ist darin nur etwas berichtigt, gilt sein bester Kurs weiter; ein anderer
    Kaufkurs heißt neuer Schein."""
    bisher = alt if alt and alt["trade"]["einstieg"] == t.einstieg else {}
    return {"hoch": besser(t, t.einstieg, kurs), "zuvor": [kurs, jetzt.isoformat(timespec="seconds")], **{k: bisher[k] for k in ("hoch", "geklingelt", "stufe") if k in bisher}}


def lage(d: dict, t: PapierTrade, gewinn: Gewinn) -> tuple[float, float | None]:
    """(Höchststand, Kurs, an dem er klingelt). None statt des Kurses: Er passt (noch) nicht auf. Dieselbe Rechnung wie lage() in app/waechter.js."""
    bester, stufe = d.get("hoch", t.einstieg), STUFEN.get(d.get("stufe"), STUFEN["normal"])
    hoch = gewinn(bester)
    if stufe is None:
        return hoch, None
    (ab, weg), zuletzt = stufe, d.get("geklingelt")
    if zuletzt and weg <= zuletzt[1]:  # Auf einer Stufe, die mehr Spiel lässt, war er für diesen Höchststand noch nicht dran
        ab = max(ab, gewinn(zuletzt[0]) + WIEDER)
    return hoch, bester - t.vz * hoch * weg * t.einstieg / t.hebel if hoch >= ab else None


def abhaken(d: dict) -> None:
    """Zu diesem Höchststand ist alles gesagt, von ihm oder vom Verkaufssignal."""
    d["geklingelt"] = [d.get("hoch", d["trade"]["einstieg"]), (STUFEN.get(d.get("stufe"), STUFEN["normal"]) or (0, 1))[1]]


def nachsehen(d: dict, t: PapierTrade, kurs: float, stufe: str, jetzt: datetime, gewinn: Gewinn, takt: float = 0.0) -> float | None:
    """Bei jedem Kurs: den besten merken und nachsehen, ob zu viel vom Gewinn wieder weg ist. Rückgabe: der Höchststand, wenn er jetzt klingeln
    soll. Erst der zweite Kurs hintereinander zählt, ein einzelner Ausreißer löst also nichts aus. takt: so viele Sekunden liegen die beiden
    mindestens auseinander."""
    zuvor = d.get("zuvor") or [kurs, ""]
    if zuvor[1] and (jetzt - datetime.fromisoformat(zuvor[1])).total_seconds() < takt:
        return None
    d["zuvor"] = [kurs, jetzt.isoformat(timespec="seconds")]
    guter = besser(t, kurs, zuvor[0])
    d["hoch"] = besser(t, d.get("hoch", t.einstieg), kurs if guter == zuvor[0] else zuvor[0])
    umgestellt, d["stufe"] = d.get("stufe", stufe) != stufe, stufe
    hoch, grenze = lage(d, t, gewinn)
    if grenze is None or t.vz * (guter - grenze) > 0:
        return None
    abhaken(d)
    return None if umgestellt else hoch  # Wer ihn gerade umstellt, sieht den Stand ja vor sich


def text(t: PapierTrade, kurs: float, hoch: float, gewinn: Gewinn) -> str:
    def betrag(r: float) -> str:
        return f"ca. {pm_prozent(r, 0)} ({pm_eur(t.einsatz * r)})"

    name, r = f"{t.name} {t.richtung.title()}", gewinn(kurs)
    bestes = f"Dein Höchststand war {betrag(hoch)}. Kurs {eur(kurs, symbol=t.waehrung)}."
    if r <= 0.02:
        return f"🔔 {name}: Der Gewinn ist schon wieder weg, {betrag(r)}\n{bestes}\nDer Kurs ist so schnell gedreht, dass keine frühere Warnung möglich war."
    return f"🔔 {name}: Der Kurs dreht, noch {betrag(r)}\n{bestes}\nJetzt verkaufen sichert den Rest. Ob es noch einmal besser wird, weiß niemand."
