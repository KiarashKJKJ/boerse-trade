"""Signal-Logik: Teilsignale berechnen, gewichten und daraus
LONG / SHORT / ABWARTEN ableiten.

Alle Teilsignale liegen zwischen -1 (bärisch) und +1 (bullisch).
Dieselben Funktionen nutzt auch der Backtest – so testet er genau die Logik,
die du täglich bekommst (ohne News, weil es keine historischen gibt).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .risk import Position, berechne_position


def technische_scores(ind: pd.DataFrame) -> pd.DataFrame:
    c = ind["close"]
    a = ind["atr14"].replace(0, np.nan)
    # Stufenlos statt Ja/Nein: knapp über der 200-Tage-Linie zählt wenig, deutlich darüber viel.
    # Maßstab ist die ATR (typische Tagesschwankung der Aktie).
    trend = (
        0.4 * np.tanh((c - ind["sma200"]) / (3 * a))
        + 0.3 * np.tanh((ind["sma50"] - ind["sma200"]) / (3 * a))
        + 0.3 * np.tanh((ind["sma50"] - ind["sma50"].shift(10)) / a)
    )
    vol = ind["vola_tag"].replace(0, np.nan)
    z126 = ind["rendite_126_5"] / (vol * math.sqrt(121))
    z21 = ind["rendite_21"] / (vol * math.sqrt(21))
    momentum = 0.5 * np.tanh(z126) + 0.3 * np.tanh(z21) + 0.2 * np.tanh(ind["macd_hist"] / (0.25 * a))
    r = ind["rsi14"]
    ueberhitzung = pd.Series(0.0, index=ind.index)
    ueberhitzung = ueberhitzung.where(r <= 70, -(r - 70) / 30).where(r >= 30, (30 - r) / 30).clip(-1, 1)
    out = pd.DataFrame({"trend": trend, "momentum": momentum, "ueberhitzung": ueberhitzung})
    out.loc[ind["sma200"].isna() | ind["rendite_126_5"].isna(), :] = np.nan
    return out


def markt_scores(index_ind: pd.DataFrame, vix: pd.Series | None, cfg: dict) -> pd.Series:
    c = index_ind["close"]
    s = 0.5 * np.sign(c - index_ind["sma200"]) + 0.25 * np.sign(index_ind["sma50"] - index_ind["sma200"])
    if vix is not None:
        ruhig, angst = cfg["signal"]["vix_ruhig"], cfg["signal"]["vix_angst"]
        v = vix.reindex(s.index).ffill()
        # +0.25 bei ruhigem Markt, linear bis -0.5 bei Panik
        vix_teil = (0.25 - 0.75 * (v - ruhig) / (angst - ruhig)).clip(-0.5, 0.25)
        s = s + vix_teil.fillna(0)
    return s.clip(-1, 1)


@dataclass(eq=False)  # Vergleich per Identität
class Signal:
    symbol: str
    name: str
    aktion: str                 # LONG, SHORT, ABWARTEN
    score: float
    konfidenz: float
    risiko: str                 # niedrig / mittel / hoch
    kurs: float
    teil: dict
    gruende: list[str] = field(default_factory=list)
    warnungen: list[str] = field(default_factory=list)
    news: dict = field(default_factory=dict)
    position: Position | None = None
    waehrung: str = "€"
    region: str = "DE"
    risiko_score: int = 0
    risiko_details: dict = field(default_factory=dict)
    naechste_zahlen: str = ""   # z. B. "Do 11.12. Quartalszahlen (nach Börsenschluss)"
    atr: float = 0.0
    tiefenanalyse: dict | None = None
    historie: dict | None = None  # Backtest-Kennzahlen dieser Aktie, falls vorhanden

    @property
    def kandidat(self) -> bool:
        """ABWARTEN nur wegen zu schwachem Score (nicht wegen eines Filters) – für den Live-Modus."""
        return self.aktion == "ABWARTEN" and not self.warnungen and self.score != 0.0

    def als_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "position"}
        d["position"] = self.position.als_dict() if self.position else None
        return d


def entscheide(
    score: float, teil: dict, letzte: pd.Series, news: dict, markt: float, vix: float | None, cfg: dict,
    zahlen_sperre: str = "",
) -> tuple[str, float, list[str]]:
    """Grundentscheidung plus Sicherheitsfilter. Gibt (aktion, konfidenz, warnungen) zurück."""
    s = cfg["signal"]
    warnungen: list[str] = []
    aktion = "ABWARTEN"
    if score >= s["schwelle_long"]:
        aktion = "LONG"
    elif score <= s["schwelle_short"]:
        aktion = "SHORT"

    if aktion == "ABWARTEN":
        return aktion, 0.0, warnungen

    schwelle = abs(s["schwelle_long"] if aktion == "LONG" else s["schwelle_short"])
    konfidenz = min(1.0, (abs(score) - schwelle) / (1 - schwelle))

    vola = letzte.get("vola_jahr", np.nan)
    stimmung = news.get("stimmung", 0.0)
    if not np.isnan(vola) and vola > cfg["risiko"]["max_volatilitaet"]:
        warnungen.append(f"Extrem schwankungsreich ({vola * 100:.0f} % pro Jahr) – kein Hebel-Trade.")
        return "ABWARTEN", 0.0, warnungen
    if zahlen_sperre:
        warnungen.append(f"{zahlen_sperre} – Kurssprung-Gefahr, erst danach neu bewerten.")
        return "ABWARTEN", 0.0, warnungen
    if news.get("ereignis"):
        warnungen.append("Termin mit Kurssprung-Gefahr (z. B. Quartalszahlen) – erst danach neu bewerten.")
        return "ABWARTEN", 0.0, warnungen
    if aktion == "LONG":
        if news.get("kritisch"):
            warnungen.append("Kritische Nachricht (z. B. Gewinnwarnung/Ermittlungen) – kein Long.")
            return "ABWARTEN", 0.0, warnungen
        if stimmung <= -0.5:
            warnungen.append("Nachrichten widersprechen dem Chartbild – abwarten.")
            return "ABWARTEN", 0.0, warnungen
        if vix is not None and vix >= s["vix_angst"] and score < s["schwelle_long"] + 0.15:
            warnungen.append(f"Panik am Gesamtmarkt (VIX {vix:.0f}) – Long-Signal zu schwach.")
            return "ABWARTEN", 0.0, warnungen
    else:
        if stimmung >= 0.5:
            warnungen.append("Nachrichten widersprechen dem Chartbild – abwarten.")
            return "ABWARTEN", 0.0, warnungen
        if markt >= 0.75 and score > s["schwelle_short"] - 0.15:
            warnungen.append("Short gegen einen starken Gesamtmarkt – Signal zu schwach.")
            return "ABWARTEN", 0.0, warnungen
    return aktion, round(konfidenz, 2), warnungen


def _de(text: str) -> str:
    """Dezimalpunkt -> Komma (deutsche Schreibweise)."""
    return text.replace(".", ",")


def gruende_text(letzte: pd.Series, teil: dict, news: dict, markt: float, vix: float | None) -> list[str]:
    g: list[str] = []
    c, s200 = letzte["close"], letzte["sma200"]
    g.append(
        f"Kurs {'über' if c > s200 else 'unter'} der 200-Tage-Linie ({_de(f'{c / s200 - 1:+.1%}')})"
        f"{', Trend klar aufwärts' if teil['trend'] > 0.5 else ', Trend klar abwärts' if teil['trend'] < -0.5 else ''}"
    )
    g.append(_de(f"Momentum: 6 Monate {letzte['rendite_126_5']:+.1%}, 1 Monat {letzte['rendite_21']:+.1%}"))
    rsi = letzte["rsi14"]
    if rsi > 70:
        g.append(f"RSI {rsi:.0f}: überkauft – Rücksetzer-Gefahr")
    elif rsi < 30:
        g.append(f"RSI {rsi:.0f}: überverkauft – Gegenbewegung möglich")
    else:
        g.append(f"RSI {rsi:.0f}: neutral")
    if news.get("anzahl"):
        quelle = "KI" if news.get("quelle") == "claude" else "Wortliste"
        stimmung = _de(f"{news['stimmung']:+.2f}")
        g.append(f"News ({news['anzahl']} Meldungen, {quelle}): Stimmung {stimmung}")
    else:
        g.append("Keine aktuellen Nachrichten gefunden")
    markt_txt = "freundlich" if markt > 0.3 else "schwach" if markt < -0.3 else "gemischt"
    g.append(f"Gesamtmarkt {markt_txt}" + (_de(f", VIX {vix:.1f}") if vix is not None else ""))
    return g


def bewerte_aktie(
    aktie: dict, ind: pd.DataFrame, news: dict, markt: float, vix: float | None, cfg: dict,
    kalender=None, vix_aenderung: float | None = None, makro_text: str = "",
) -> Signal:
    """Bewertet eine Aktie vollständig: Score, Filter, Termine, Hebel/Einsatz, Risiko 1–10."""
    from .risikomodell import bewerte_risiko  # spät importiert (Kreisbezug vermeiden)

    tech = technische_scores(ind).iloc[-1]
    letzte = ind.iloc[-1]
    kurs = float(letzte["close"])
    waehrung = aktie.get("waehrung") or ("$" if aktie.get("region") == "US" else "€")
    if tech.isna().any():
        return Signal(aktie["symbol"], aktie["name"], "ABWARTEN", 0.0, 0.0, "unbekannt", kurs,
                      {}, warnungen=["Zu wenig Kurshistorie (mind. ~1 Jahr nötig)."], news=news,
                      waehrung=waehrung, region=aktie.get("region", "DE"))

    # Quartalszahlen im geplanten Haltezeitraum?
    max_halten = cfg["risiko"]["max_haltedauer_tage"]
    zahlen_status, haltetage, termin = ("frei", max_halten, None)
    if kalender is not None:
        zahlen_status, haltetage, termin = kalender.zahlen_regel(aktie["symbol"], max_halten)
        if zahlen_status == "kuerzen" and haltetage < 2:
            zahlen_status = "sperre"
        if news.get("nur_zahlen") and kalender.termine:  # „Meta to report …“ in einer Schlagzeile: Wann es wirklich Zahlen gibt,
            news = dict(news, ereignis=False)            # weiß der Kalender (leer = Abruf fehlgeschlagen, dann lieber vorsichtig)
    zahlen_text = termin.kurz() if termin else ""

    w = cfg["signal"]["gewichte"]
    teil = {
        "trend": float(tech["trend"]),
        "momentum": float(tech["momentum"]),
        "ueberhitzung": float(tech["ueberhitzung"]),
        "news": float(news.get("stimmung", 0.0)),
        "markt": float(markt),
    }
    score = sum(w[k] * teil[k] for k in w)
    sperre = zahlen_text if zahlen_status == "sperre" else ""
    aktion, konfidenz, warnungen = entscheide(score, teil, letzte, news, markt, vix, cfg, zahlen_sperre=sperre)
    if sperre and not warnungen:  # auch schwache Signale markieren (kein Live-Kandidat)
        warnungen.append(f"{sperre} – Kurssprung-Gefahr, erst danach neu bewerten.")

    sig = Signal(
        symbol=aktie["symbol"], name=aktie["name"], aktion=aktion, score=round(score, 3),
        konfidenz=konfidenz, risiko="", kurs=round(kurs, 2),
        teil={k: round(v, 2) for k, v in teil.items()},
        gruende=gruende_text(letzte, teil, news, markt, vix), warnungen=warnungen, news=news,
        waehrung=waehrung, region=aktie.get("region", "DE"), naechste_zahlen=zahlen_text,
        atr=round(float(letzte["atr14"]), 4),
    )

    def risiko_fuer(pos):
        ko_abst = abs(pos.kurs - pos.ko_schwelle) / pos.kurs if pos and pos.ko_schwelle else None
        return bewerte_risiko(
            ind, sig.aktion if pos else None, ko_abst, pos.stop_abstand if pos else None,
            pos.haltetage if pos else max_halten, pos.hebel if pos else 1.0,
            zahlen_status, zahlen_text, makro_text, vix, vix_aenderung, news, cfg,
        )

    pos = None
    if aktion in ("LONG", "SHORT"):
        pos = berechne_position(aktion, kurs, float(letzte["atr14"]), konfidenz, cfg, haltetage=haltetage)
        if pos is None:
            sig.warnungen.append("Zu schwankungsreich für einen Short mit sicherem Abstand zur KO-Schwelle.")
            sig.aktion, sig.konfidenz = "ABWARTEN", 0.0
    risiko = risiko_fuer(pos)

    r = cfg["risiko"]
    if pos is not None:
        # Erhöhtes Risiko: Hebel auf das Minimum begrenzen und neu bewerten
        if risiko.score >= r.get("hebel_reduzieren_ab", 6) and pos.hebel > cfg["konto"]["min_hebel"]:
            kleiner = berechne_position(aktion, kurs, float(letzte["atr14"]), konfidenz, cfg,
                                        max_hebel=cfg["konto"]["min_hebel"], haltetage=haltetage)
            if kleiner is not None:
                kleiner.hinweise.append(f"Hebel wegen erhöhtem Risiko ({risiko.score}/10) begrenzt.")
                pos = kleiner
                risiko = risiko_fuer(pos)
        if risiko.score > r.get("max_risiko_score_trade", 7):
            haupt = risiko.faktoren[0].rsplit(" (+", 1)[0] if risiko.faktoren else ""
            sig.warnungen.append(f"Risiko zu hoch ({risiko.score}/10){': ' + haupt if haupt else ''}.")
            sig.aktion, sig.konfidenz, pos = "ABWARTEN", 0.0, None
            risiko = risiko_fuer(None)
        elif zahlen_status == "kuerzen" and termin:
            pos.hinweise.append(f"Quartalszahlen {zahlen_text}: spätestens nach {haltetage} Handelstag(en) schließen.")
    if pos is not None:
        sig.position = pos
        sig.warnungen.extend(pos.hinweise)
    sig.risiko, sig.risiko_score, sig.risiko_details = risiko.stufe, risiko.score, risiko.als_dict()
    return sig


def news_zusammenfassen(aktie: dict, meldungen: list, claude, halbwertszeit_h: float) -> dict:
    """Verdichtet die Meldungen einer Aktie zu Stimmung, kritisch, ereignis."""
    from .sentiment import bewerte_titel

    if not meldungen:
        return {"anzahl": 0, "stimmung": 0.0, "kritisch": False, "ereignis": False, "schlagzeilen": []}

    bewertungen = [(m, bewerte_titel(m.titel)) for m in meldungen]
    schlagzeilen = [
        {"titel": m.titel, "quelle": m.quelle, "link": m.link, "alter_h": round(m.alter_stunden(), 1),
         "stimmung": b.stimmung}
        for m, b in bewertungen[:8]
    ]
    ki = claude.bewerte(aktie, meldungen) if claude else None
    if ki:
        relevant = len(ki.get("relevante_ids") or []) or len(meldungen)
        # Wenige Meldungen -> schwächeres Signal
        stimmung = ki["stimmung_wert"] * ki["auswirkung_faktor"] * min(1.0, relevant / 2)
        return {
            "anzahl": len(meldungen), "quelle": "claude", "stimmung": round(stimmung, 3),
            "kritisch": bool(ki["kritisch"]), "ereignis": bool(ki["ereignis_risiko"]),
            "zusammenfassung": ki.get("zusammenfassung", ""), "schlagzeilen": schlagzeilen,
        }

    gewichte = [0.5 ** (m.alter_stunden() / halbwertszeit_h) for m, _ in bewertungen]
    summe = sum(gewichte) or 1.0
    mittel = sum(g * b.stimmung for g, (_, b) in zip(gewichte, bewertungen)) / summe
    stimmung = mittel * min(1.0, len(meldungen) / 3)
    return {
        "anzahl": len(meldungen), "quelle": "wortliste", "stimmung": round(stimmung, 3),
        "kritisch": any(b.kritisch for _, b in bewertungen if _.alter_stunden() < 48),
        "ereignis": any(b.ereignis for _, b in bewertungen if _.alter_stunden() < 48),
        "nur_zahlen": not any(b.ereignis and not b.nur_zahlen for _, b in bewertungen if _.alter_stunden() < 48),
        "zusammenfassung": "", "schlagzeilen": schlagzeilen,
    }
