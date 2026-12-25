#!/usr/bin/env python3
"""Tagestest: Wie wären die „JETZT LONG/SHORT KAUFEN“-Signale in den letzten Wochen gelaufen?

    python run_tagestest.py            # deine Einstellungen und einzelne Änderungen daran, mit Kursen in 5-Minuten-Kerzen
                                       # (etwa 60 Tage), Stundenkerzen (etwa 2 Jahre) und 1-Minuten-Kerzen (4 Wochen)
    python run_tagestest.py --suche    # alle Einstellungen gegeneinander: Was hilft über 2 Jahre UND in den letzten 60 Tagen?
    python run_tagestest.py --waechter # ab wann der Gewinn-Wächter klingeln sollte (1-Minuten-Kerzen, 4 Wochen)

Es gelten dieselben Regeln wie live (config.yaml): Ausbruch aus der Eröffnungsspanne, Tagesdurchschnitt, Trend, Markt,
Volumen, höchstens ein Trade pro Aktie und Tag, 50 € mit hohem Hebel, Verkauf spätestens 45 Minuten vor Börsenschluss.
Gekauft wird erst zur nächsten Kerze; liegen Stop und Ziel in derselben Kerze, zählt der Stop. Kosten sind abgezogen.
Stundenkerzen sind gröber (Eröffnungsspanne = erste Stunde, kein kurzer Trend), dafür zeigen sie, ob etwas über Jahre hält.
Nicht enthalten: Nachrichten, Quartalszahlen und Wirtschaftstermine (dafür gibt es keine verlässlichen alten Daten).
"""
from __future__ import annotations

import argparse
import heapq
import itertools
import json
import sys
from dataclasses import dataclass, replace
from datetime import date, timedelta

import numpy as np
import pandas as pd

from signal_system import konsole_utf8, waechter
from signal_system.config import lade_config, ordner
from signal_system.data import KeineDaten, lade_kurse
from signal_system.indicators import berechne_alle
from signal_system.live_logik import boersenschluss
from signal_system.risk import zock_position
from signal_system.strategy import bewerte_aktie, markt_scores

NEW_YORK = "America/New_York"
AUF = 9 * 60 + 30     # Börsenstart in Minuten nach Mitternacht (New York)
VORTAGE = 4           # so viele Tage davor kennt auch der Live-Modus (Volumenvergleich)
RAUSCHTAGE = 14       # „übliche Bewegung bis zu dieser Uhrzeit“: Durchschnitt so vieler Tage
LAUFEN = 5000.0       # Ziel in %, das nie erreicht wird: laufen lassen bis kurz vor Schluss


@dataclass(frozen=True)
class Regeln:
    spanne: int = 30              # Eröffnungsspanne in Minuten; 0 = Ausbruch aus der üblichen Bewegung bis zu dieser Uhrzeit
    ziel: float = 50              # Gewinnziel in % des Zertifikats
    stop: float = 50
    volumen: str = "tag"          # verglichen mit: tag = Tagesschnitt (wie live) | uhrzeit = bis zur gleichen Uhrzeit | aus
    min_volumen: float = 1.0
    herkunft: str = "beide"       # Richtung aus: signal = Morgenbericht | markt = Markttrend | beide (wie live) | immer
    markt: float = -0.6           # so viel % muss der Index mindestens in Trade-Richtung stehen
    schluss: int = 90             # letzter Einstieg so viele Minuten vor Börsenschluss
    warten: int = 0               # so viele Minuten nach dem Signal wird gekauft
    abstand: float = 0.3          # KO-Abstand mindestens so viel Mal die Tagesschwankung
    einstand: bool = True         # ab +1R (Gewinn so groß wie das Risiko) den Stop auf den Einstieg setzen
    nachziehen: float = 0         # Stop folgt dem besten Kurs mit so viel % des Zertifikats Abstand (0 = aus)
    staerke: bool = False         # nur Aktien, die sich heute stärker bewegen als der Markt
    umgekehrt: bool = False       # Gegenprobe: genau andersherum handeln


class Kerzen:
    """Alle Kurse als Würfel [Tag, Aktie, Kerze] und daraus dieselben Kennzahlen wie intraday.kennzahlen()."""

    def __init__(self, aktien: dict[str, pd.DataFrame], index: pd.DataFrame, takt: int):
        self.symbole, self.takt, self.block = list(aktien), takt, max(1, 5 // takt)
        self.kerzen = -(-390 // takt)
        ny = {s: df.tz_convert(NEW_YORK) for s, df in {**aktien, "": index}.items()}
        zu = {t: boersenschluss("US", t) for t in sorted(set(ny[""].index.date))}
        dauer = {t: z.hour * 60 + z.minute - AUF for t, z in zu.items() if z}
        letzte = ny[""].index[-1]   # ein angebrochener letzter Tag zählt nicht mit
        self.tage = [t for t in dauer if t < letzte.date() or letzte.hour * 60 + letzte.minute + takt >= AUF + dauer[t]]
        self.dauer = np.array([dauer[t] for t in self.tage])
        wuerfel = [self._wuerfel(ny[s]) for s in self.symbole]
        self.o, self.h, self.l, self.c, self.v = (np.stack([w[k] for w in wuerfel], axis=1) for k in ("open", "high", "low", "close", "volume"))
        markt = self._wuerfel(ny[""])["close"]
        self.markt = np.full_like(markt, np.nan)
        for t in range(1, len(self.tage)):
            self.markt[t] = markt[t] / markt[t - 1][~np.isnan(markt[t - 1])][-1] - 1
        n = np.arange(self.c.shape[2])
        kum = np.cumsum(self.v, axis=2)
        typisch = np.nan_to_num((self.h + self.l + self.c) / 3)
        with np.errstate(all="ignore"):
            self.vwap = np.cumsum(typisch * self.v, axis=2) / kum
            self.rel = {"tag": np.full_like(kum, np.nan), "uhrzeit": np.full_like(kum, np.nan)}
            for t in range(VORTAGE, len(self.tage)):
                davor = kum[t - VORTAGE:t]
                je_kerze = davor[:, :, -1].sum(axis=0) / (self.dauer[t - VORTAGE:t].sum() / 5)
                self.rel["tag"][t] = kum[t] / (je_kerze[:, None] * np.ceil((n + 1) * takt / 5))
                self.rel["uhrzeit"][t] = kum[t] / davor.mean(axis=0)
        self.trend = self._ema(9) - self._ema(21) if takt <= 5 else self.c - self.vwap
        letzter = np.stack([np.take_along_axis(self.c[t], np.full((len(self.symbole), 1), -(-self.dauer[t] // takt) - 1), 1)
                            for t in range(len(self.tage))])
        vortag = np.concatenate([np.full_like(letzter[:1], np.nan), letzter[:-1]])
        self.heute = self.c / vortag - 1      # Veränderung zum Vortag
        start = self.o[:, :, :1]
        bewegung, self.ueblich = np.abs(self.c / start - 1), np.full_like(self.c, np.nan)
        for t in range(RAUSCHTAGE, len(self.tage)):
            self.ueblich[t] = np.nanmean(bewegung[t - RAUSCHTAGE:t], axis=0)
        self.oben = np.fmax(start, vortag) * (1 + self.ueblich)     # samt Kurslücke über Nacht
        self.unten = np.fmin(start, vortag) * (1 - self.ueblich)

    def _wuerfel(self, df: pd.DataFrame) -> dict[str, np.ndarray]:
        minute = df.index.hour * 60 + df.index.minute - AUF
        df = df[(minute >= 0) & (minute < 390)]
        zeile = pd.Index(self.tage).get_indexer(df.index.date)
        kerze = (df.index.hour * 60 + df.index.minute - AUF) // self.takt
        werte = {}
        for k in ("close", "open", "high", "low", "volume"):
            a = np.full((len(self.tage), self.kerzen), np.nan)
            a[zeile[zeile >= 0], kerze[zeile >= 0]] = df[k].to_numpy(float)[zeile >= 0]
            for t, ende in enumerate(-(-self.dauer // self.takt)):   # Lücken: letzter Kurs gilt weiter
                a[t, ende:] = np.nan
                if k == "volume":
                    a[t] = np.nan_to_num(a[t])
                elif k == "close":
                    a[t, :ende] = pd.Series(a[t, :ende]).ffill().bfill()
                else:
                    a[t, :ende] = np.where(np.isnan(a[t, :ende]), werte["close"][t, :ende], a[t, :ende])
            werte[k] = a
        return werte

    def _ema(self, n: int) -> np.ndarray:
        """Durchschnitt über 5-Minuten-Kerzen; die laufende Kerze zählt wie live schon mit."""
        a, fertig = 2 / (n + 1), self.c[:, :, self.block - 1::self.block]
        e = fertig.copy()
        for i in range(1, e.shape[2]):
            e[:, :, i] = a * fertig[:, :, i] + (1 - a) * e[:, :, i - 1]
        davor = np.repeat(np.concatenate([np.full_like(e[:, :, :1], np.nan), e[:, :, :-1]], axis=2), self.block, axis=2)
        return np.where(np.isnan(davor), self.c, a * self.c + (1 - a) * davor)


@dataclass
class Trade:
    tag: int
    symbol: str
    vz: int
    minute: int       # Einstieg, Minuten nach Börsenstart
    dauer: int        # Minuten
    hebel: float
    grund: str
    euro: float


def ausstieg(o: np.ndarray, h: np.ndarray, l: np.ndarray, vz: int, einstieg: float, ko: float, stop: float,
             ziel: float, einstand: bool = True, nachziehen: float = 0.0) -> tuple[int, float, str] | None:
    """Wie live_logik.pruefe_position, nur für alle Kerzen auf einmal: (Kerze, Kurs, Grund) oder None."""
    gut, schlecht = (h, l) if vz == 1 else (l, h)
    bestes = vz * np.maximum.accumulate(np.r_[vz * einstieg, vz * gut])[:-1]     # bester Kurs bis zur Kerze davor
    stops = np.full(len(o), stop)
    if einstand:
        stops[vz * (bestes - (2 * einstieg - stop)) >= 0] = einstieg
    if nachziehen:
        stops = vz * np.maximum(vz * stops, vz * bestes - nachziehen)
    am_stop, am_ziel = vz * (schlecht - stops) <= 0, vz * (gut - ziel) >= 0
    i = int(np.argmax(am_stop | am_ziel)) if len(o) else 0
    if not len(o) or not (am_stop[i] or am_ziel[i]):
        return None
    if not am_stop[i]:
        return i, max(ziel, o[i]) if vz == 1 else min(ziel, o[i]), "ziel"
    if vz * (o[i] - ko) <= 0:
        return i, ko, "knockout"
    return i, o[i] if vz * (o[i] - stops[i]) <= 0 else stops[i], "stop"


class Tagestest:
    def __init__(self, kerzen: Kerzen, tagessignale: list[list[dict | None]], cfg: dict):
        """tagessignale[Tag][Aktie]: Signal aus dem Morgenbericht (Kurse nur bis zum Vortag)."""
        self.k, self.cfg = kerzen, cfg
        form = (len(kerzen.tage), len(kerzen.symbole))
        self.richtung, self.kandidat = np.zeros(form, int), np.zeros(form, bool)
        self.score, self.atr = np.zeros(form), np.full(form, np.nan)
        for (t, s), sig in ((i, tagessignale[i[0]][i[1]]) for i in np.ndindex(form)):
            if not sig or not sig["atr"]:
                continue
            self.score[t, s], self.atr[t, s] = sig["score"], sig["atr"]
            if sig["aktion"] != "ABWARTEN":
                self.richtung[t, s] = 1 if sig["aktion"] == "LONG" else -1
            elif not sig["warnungen"] and abs(sig["score"]) >= cfg["live"]["kandidat_schwelle"]:
                self.richtung[t, s], self.kandidat[t, s] = np.sign(sig["score"]), True

    def signale(self, r: Regeln, vz: int) -> np.ndarray:
        """Wo live_logik.pruefe_einstieg in Richtung vz ja sagt: [Tag, Aktie, Kerze]."""
        k, lc = self.k, self.cfg["live"]
        n, minute = r.spanne // k.takt, np.arange(k.c.shape[2]) * k.takt
        if r.spanne:
            grenze = (k.h[:, :, :n].max(axis=2) if vz == 1 else k.l[:, :, :n].min(axis=2))[:, :, None]
        else:
            grenze = k.oben if vz == 1 else k.unten
        ruhig = np.ones(k.c.shape, bool) if r.volumen == "aus" else k.rel[r.volumen] >= r.min_volumen
        morgens = (self.richtung == vz)[:, :, None]
        aus_markt = (vz * k.markt >= float(lc["trend"]["markt_prozent"]) / 100)[:, None, :]
        fest = morgens & ~self.kandidat[:, :, None]
        with np.errstate(invalid="ignore"):
            herkunft = {"signal": fest | morgens & ruhig, "markt": aus_markt & ruhig, "immer": ruhig,
                        "beide": fest | (morgens | aus_markt) & ruhig}[r.herkunft]
            if r.staerke:
                herkunft = herkunft & (vz * k.heute > np.maximum(0, vz * k.markt)[:, None, :])
            return (herkunft & (vz * (k.c - grenze) > 0) & (vz * (k.c - k.vwap) > 0) & (vz * k.trend > 0)
                    & (np.abs(k.c - k.vwap) <= lc["max_abstand_vwap_atr"] * self.atr[:, :, None])
                    & (vz * k.markt > r.markt / 100)[:, None, :] & (minute + k.takt >= max(r.spanne + k.takt, 30))
                    & (minute + k.takt < (k.dauer - r.schluss)[:, None])[:, None, :])

    def einstiege(self, r: Regeln, ab_tag: int = VORTAGE) -> list[tuple[int, int, int, int]]:
        """Alle Käufe als (Tag, Aktie, Richtung, Signalkerze): ein Trade pro Aktie und Tag, nie zu viele gleiche auf einmal."""
        k, gleiche = self.k, int(self.cfg["live"].get("max_gleiche_in_10_minuten", 2))
        an = {vz: self.signale(r, vz) for vz in (1, -1)}
        res = []
        for t in range(ab_tag, len(k.tage)):
            warteschlange = []
            for s, vz in zip(*np.nonzero(np.stack([an[1][t].any(axis=1), an[-1][t].any(axis=1)], axis=1))):
                vz = 1 if vz == 0 else -1
                rang = (bool(self.richtung[t, s] != vz), bool(self.kandidat[t, s]), -abs(self.score[t, s]))
                warteschlange.append((int(np.argmax(an[vz][t, s])), rang, int(s), vz))
            heapq.heapify(warteschlange)
            fertig, zuletzt = set(), {1: [], -1: []}
            while warteschlange:
                i, rang, s, vz = heapq.heappop(warteschlange)
                if s in fertig:
                    continue
                if sum((i - j) * k.takt < 10 for j in zuletzt[vz]) >= gleiche:   # später noch einmal prüfen
                    spaeter = np.flatnonzero(an[vz][t, s][i + 1:])
                    if spaeter.size:
                        heapq.heappush(warteschlange, (i + 1 + int(spaeter[0]), rang, s, vz))
                    continue
                fertig.add(s)
                zuletzt[vz].append(i)
                res.append((t, s, vz, i))
        return res

    def abrechnen(self, einstiege: list[tuple[int, int, int, int]], r: Regeln) -> list[Trade]:
        """Käufe bis zum Verkauf durchspielen: Stop, Ziel, Knock-out oder kurz vor Börsenschluss."""
        k = self.k
        cfg = {"live": {"zock": {**self.cfg["live"]["zock"], "ziel_prozent": r.ziel, "stop_prozent": r.stop, "min_abstand_atr": r.abstand}}}
        spread, gebuehr = float(cfg["live"]["zock"]["spread"]), 2 * float(self.cfg["konto"]["gebuehr_pro_order_eur"])
        trades = []
        for t, s, vz, i in einstiege:
            ab, zeit = i + 1 + r.warten // k.takt, -(-int(k.dauer[t] - 45) // k.takt)     # ab `zeit` wird alles verkauft
            if ab >= zeit:
                continue
            vz = -vz if r.umgekehrt else vz
            kauf, stueck = float(k.o[t, s, ab]), slice(ab, zeit)
            pos, _ = zock_position("LONG" if vz == 1 else "SHORT", kauf, float(self.atr[t, s]), cfg)
            ende = ausstieg(k.o[t, s, stueck], k.h[t, s, stueck], k.l[t, s, stueck], vz, kauf, pos.ko_schwelle, pos.stop, pos.ziel,
                            r.einstand, r.nachziehen / 100 * abs(kauf - pos.ko_schwelle))
            j, kurs, grund = ende or (zeit - ab, float(k.o[t, s, zeit]), "zeit")
            rendite = -1.0 if grund == "knockout" else max(-1.0, pos.hebel * vz * (kurs / kauf - 1) - spread)
            trades.append(Trade(t, k.symbole[s], vz, ab * k.takt, j * k.takt, pos.hebel, grund, pos.einsatz_eur * rendite - gebuehr))
        return trades

    def laufen(self, r: Regeln, ab_tag: int = VORTAGE) -> list[Trade]:
        return self.abrechnen(self.einstiege(r, ab_tag), r)


def bilanz(trades: list[Trade], tage: range) -> dict:
    """Kennzahlen; `sicher` = Durchschnitt pro Tag geteilt durch seinen Zufallsfehler (unter 2 kann es reiner Zufall sein)."""
    e = np.array([x.euro for x in trades if x.tag in tage])
    je_tag = np.zeros(len(tage))
    for x in trades:
        if x.tag in tage:
            je_tag[x.tag - tage.start] += x.euro
    if not len(e):
        return {"n": 0, "treffer": 0.0, "je_trade": 0.0, "summe": 0.0, "faktor": 0.0, "sicher": 0.0}
    streuung = je_tag.std(ddof=1) / np.sqrt(len(je_tag)) if len(je_tag) > 1 else 0.0
    return {"n": len(e), "treffer": float((e > 0).mean()), "je_trade": float(e.mean()), "summe": float(e.sum()),
            "faktor": float(e[e > 0].sum() / max(1e-9, -e[e <= 0].sum())), "sicher": float(je_tag.mean() / streuung) if streuung else 0.0}


def zeile(name: str, trades: list[Trade], tage: range) -> str:
    b, mitte = bilanz(trades, tage), (tage.start + tage.stop) // 2
    h1, h2 = bilanz(trades, range(tage.start, mitte)), bilanz(trades, range(mitte, tage.stop))
    return (f"{name:<46}{b['n']:>5} {b['treffer']:>5.0%} {b['je_trade']:>+7.2f} € {b['summe']:>+7.0f} € {b['faktor']:>5.2f} {b['sicher']:>+5.1f}   "
            f"{h1['je_trade']:>+6.2f} / {h2['je_trade']:>+6.2f}")


KOPF = f"{'':<46}{'Trades':>5} {'Treff':>5} {'je Trade':>8} {'Summe':>9} {'PF':>6} {'sicher':>6} {'1. / 2. Hälfte je Trade':>17}"


def lade_kerzen(symbole: list[str], takt: int) -> dict[str, pd.DataFrame]:
    """Alte Kerzen von Yahoo: Stunden für zwei Jahre, 5 Minuten für etwa 60 Tage, 1 Minute für 28 Tage (in Stücken)."""
    import yfinance as yf
    heute = date.today()
    stuecke = [{"period": "730d" if takt == 60 else "60d"}] if takt > 1 else [
        {"start": heute - timedelta(days=ab), "end": heute - timedelta(days=ab - 7)} for ab in (28, 21, 14, 7)]
    teile = [yf.download(symbole, interval=f"{takt}m", group_by="ticker", auto_adjust=False, prepost=False, threads=True,
                         progress=False, **s) for s in stuecke]
    res = {}
    for s in symbole:
        df = pd.concat([t[s] for t in teile if s in t.columns.get_level_values(0)])
        df.columns = [str(c).lower() for c in df.columns]
        df = df.dropna(subset=["close"])
        res[s] = df[~df.index.duplicated(keep="last")].sort_index()
    return res


def tagessignale(symbole: list[str], tage: list[date], cfg: dict) -> list[list[dict | None]]:
    """Was der Morgenbericht an jedem Tag gesagt hätte (ohne Nachrichten): Kurse nur bis zum Vortag."""
    aktien = {a["symbol"]: a for a in cfg["watchlist"]}
    vix = lade_kurse(cfg["markt"]["vix"], "5y")["close"]
    markt = markt_scores(berechne_alle(lade_kurse(cfg["markt"]["indizes"]["US"], "5y")), vix, cfg)
    res = [[None] * len(symbole) for _ in tage]
    for s, sym in enumerate(symbole):
        ind = berechne_alle(lade_kurse(sym, "5y"))
        for t, tag in enumerate(tage):
            bis = ind[ind.index < pd.Timestamp(tag)].iloc[-300:]
            letzter = bis.index[-1]
            res[t][s] = bewerte_aktie(aktien.get(sym) or {"symbol": sym, "name": sym, "region": "US"}, bis, {"anzahl": 0, "stimmung": 0.0},
                                      float(markt.asof(letzter)), float(vix.asof(letzter)), cfg).als_dict()
    return res


def varianten(live: Regeln, takt: int) -> dict[str, Regeln]:
    v = {
        "WIE LIVE": live,
        "Gegenprobe: genau andersherum": replace(live, umgekehrt=True),
        "Eröffnungsspanne 15 Minuten": replace(live, spanne=15),
        "Eröffnungsspanne 60 Minuten": replace(live, spanne=60),
        "Ausbruch aus der üblichen Bewegung": replace(live, spanne=0),
        "Ziel +100 %": replace(live, ziel=100),
        "ohne Ziel, bis kurz vor Schluss": replace(live, ziel=LAUFEN),
        "ohne Ziel, Stop folgt mit 50 % Abstand": replace(live, ziel=LAUFEN, nachziehen=50),
        "Ziel +90 %, Stop −90 %": replace(live, ziel=90, stop=90),
        "ohne Volumenfilter": replace(live, volumen="aus"),
        "Volumen zur Uhrzeit ab 1,0x": replace(live, volumen="uhrzeit"),
        "Volumen zur Uhrzeit ab 1,3x": replace(live, volumen="uhrzeit", min_volumen=1.3),
        "nur Richtung aus dem Morgenbericht": replace(live, herkunft="signal"),
        "nur Richtung aus dem Markttrend": replace(live, herkunft="markt"),
        "Richtung egal, jeder Ausbruch zählt": replace(live, herkunft="immer"),
        "Markt mindestens 0,5 % in die gleiche Richtung": replace(live, markt=0.5),
        "nur Aktien, die stärker laufen als der Markt": replace(live, staerke=True),
        "nur Einstiege bis 18 Uhr": replace(live, schluss=240),
        "halber Hebel": replace(live, abstand=2 * live.abstand),
    }
    if takt == 1:
        v |= {f"{m} Minuten später gekauft": replace(live, warten=m) for m in (1, 2, 5, 10, 20)}
    if takt == 60:   # eine Stunde ist die kleinste Eröffnungsspanne
        v = {name: replace(r, spanne=60 if r.spanne else 0) for name, r in v.items() if "Spanne" not in name and "spanne" not in name}
    return v


AUSSTIEGE = {
    "Ziel 50, Stop 50": {}, "Ziel 100, Stop 50": {"ziel": 100}, "Ziel 200, Stop 50": {"ziel": 200}, "Ziel 90, Stop 90": {"ziel": 90, "stop": 90},
    "laufen, Stop 50 → Einstieg": {"ziel": LAUFEN}, "laufen, Stop 50 bleibt": {"ziel": LAUFEN, "einstand": False},
    "laufen, Stop folgt mit 50": {"ziel": LAUFEN, "nachziehen": 50}, "laufen, Stop folgt mit 90": {"ziel": LAUFEN, "stop": 90, "einstand": False, "nachziehen": 90},
    "laufen, Stop 90 bleibt": {"ziel": LAUFEN, "stop": 90, "einstand": False},
}


def suche(tests: dict[int, Tagestest], live: Regeln) -> None:
    """Alle Einstellungen gegeneinander. Verlässlich ist nur, was in jeder Spalte hilft: erste und zweite Hälfte der
    Stundenkerzen (die Tage vor den 5-Minuten-Kerzen) und danach die letzten 60 Tage mit 5-Minuten-Kerzen."""
    neu = tests[5].k.tage[RAUSCHTAGE]
    alt = sum(t < neu for t in tests[60].k.tage)
    spalten = [(60, range(RAUSCHTAGE, (RAUSCHTAGE + alt) // 2)), (60, range((RAUSCHTAGE + alt) // 2, alt)), (5, range(RAUSCHTAGE, len(tests[5].k.tage)))]
    faktoren = {
        "Ausbruch": {"Spanne 15": {"spanne": 15}, "Spanne 30": {"spanne": 30}, "Spanne 60": {"spanne": 60}, "übliche Bewegung": {"spanne": 0}},
        "Markt": {"egal": {"markt": -99}, "nicht dagegen": {"markt": 0.0}, "ab 0,3 %": {"markt": 0.3}, "ab 0,5 %": {"markt": 0.5}, "ab 1 %": {"markt": 1.0}},
        "Volumen": {"egal": {"volumen": "aus"}, "ab 1,0x": {"min_volumen": 1.0}, "ab 1,3x": {"min_volumen": 1.3}, "ab 1,6x": {"min_volumen": 1.6}},
        "Stärke": {"egal": {}, "stärker als der Markt": {"staerke": True}},
        "Verkauf": AUSSTIEGE,
    }
    basis = replace(live, herkunft="immer", volumen="uhrzeit")
    werte = {}
    for takt, test in tests.items():
        for ein in itertools.product(*[list(faktoren[f]) for f in list(faktoren)[:-1]]):
            r = basis
            for f, name in zip(faktoren, ein):
                r = replace(r, **faktoren[f][name])
            if takt == 60 and 0 < r.spanne < 60:
                continue
            kaeufe = test.einstiege(r, RAUSCHTAGE)
            for aus, x in AUSSTIEGE.items():
                trades = test.abrechnen(kaeufe, replace(r, **x))
                for i, (tk, tage) in enumerate(spalten):
                    if tk == takt:
                        werte.setdefault((*ein, aus), [None] * 3)[i] = bilanz(trades, tage)
    namen = ["2 Jahre, 1. Hälfte", "2 Jahre, 2. Hälfte", "letzte 60 Tage"]
    print(f"\n===== SUCHE: {len(werte)} Einstellungen, je Trade in € (Trades pro Tag) =====")
    print(f"{'':<44}" + "".join(f"{n:>24}" for n in namen))
    for nr, (f, liste) in enumerate(faktoren.items()):
        for name in liste:
            text = f"{f + ': ' + name:<44}"
            for i, (_, tage) in enumerate(spalten):
                b = [w[i] for k, w in werte.items() if k[nr] == name and w[i] and w[i]["n"] >= 25]
                text += f"{np.mean([x['je_trade'] for x in b]):>+14.2f} € ({np.mean([x['n'] for x in b]) / len(tage):>4.1f})" if b else f"{'–':>24}"
            print(text)
    voll = {k: w for k, w in werte.items() if all(w) and min(x["n"] for x in w) >= 25}
    if len(voll) < 10:
        return
    e = np.array([[x["je_trade"] for x in w] for w in voll.values()])
    rang = np.corrcoef(e.argsort(axis=0).argsort(axis=0).T)
    print(f"Zusammenhang der Spalten (0 = Zufall, 1 = gleiche Reihenfolge): 1–2 {rang[0, 1]:+.2f}, 1–3 {rang[0, 2]:+.2f}, 2–3 {rang[1, 2]:+.2f}")

    def zeigen(titel: str, wert) -> None:
        print(titel)
        for k, w in sorted(voll.items(), key=lambda x: -wert(x[1]))[:12]:
            print(f"  {' · '.join(k):<96}" + "".join(f"{x['je_trade']:>+8.2f} € ({x['n'] / len(t):>4.1f}, {x['sicher']:>+4.1f})" for x, (_, t) in zip(w, spalten)))

    zeigen("Nach der 1. Spalte ausgesucht (die anderen beiden sind die Prüfung):", lambda w: w[0]["je_trade"])
    zeigen("In allen drei Spalten am besten (schlechteste Spalte zählt):", lambda w: min(x["je_trade"] for x in w))


# ---------------------------------------------------------------- Gewinn-Wächter: Wann soll er klingeln?
def pfad(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Vier Kurse je Kerze in der wahrscheinlichsten Reihenfolge: Steigt sie, kommt erst das Tief und dann das Hoch, sonst umgekehrt."""
    steigt = c >= o
    return np.stack([o, np.where(steigt, l, h), np.where(steigt, h, l), c], axis=1).ravel()


def klingelt(r: np.ndarray, ab: float, weg: float, neu: float) -> list[int]:
    """Wo der Wächter klingelt. r: Gewinn im Verlauf (0,5 = +50 %) · ab: so hoch muss der Gewinn schon gewesen sein · weg: dieser Teil davon ist
    wieder verloren · neu: So viel höher als beim letzten Klingeln muss er danach steigen, bevor er noch einmal klingelt."""
    hoch, stellen, grenze, i = np.maximum.accumulate(r), [], ab, 0
    while True:
        an = (hoch[i:] >= grenze) & (r[i:] <= hoch[i:] * (1 - weg))
        j = int(np.argmax(an))
        if not an[j]:
            return stellen
        i += j
        stellen.append(i)
        grenze = hoch[i] + neu


def waechter_messen(test: Tagestest) -> None:
    """Alle 15 Minuten ein gedachter Kauf je Aktie, Long und Short, mit dem Hebel, den auch ein Kaufsignal nähme. Zeigt nur Anteile und Durchschnitte."""
    k, cfg = test.k, test.cfg
    spread, wege = float(cfg["live"]["zock"]["spread"]), []
    for t, s in np.ndindex(len(k.tage), len(k.symbole)):
        ende = int(k.dauer[t]) - 1
        if np.isnan(test.atr[t, s]) or np.isnan(k.c[t, s, 0]):
            continue
        for ab in range(15, ende - 75, 15):
            kauf = float(k.o[t, s, ab])
            h = zock_position("LONG", kauf, float(test.atr[t, s]), cfg)[0].hebel
            kurse = pfad(*(x[t, s, ab:ende] for x in (k.o, k.h, k.l, k.c)))
            for vz in (1, -1):
                r = h * vz * (kurse / kauf - 1)
                aus = np.flatnonzero(r <= -1)
                r = np.r_[r[:aus[0]], -1.0] if aus.size else r
                wege.append((h, np.maximum(-1.0, r - spread)))
    print(f"\n===== GEWINN-WÄCHTER: {len(wege)} gedachte Käufe an {len(k.tage)} Tagen, je 50 €, gehalten bis kurz vor Börsenschluss =====")
    hoechste = np.array([r.max() for _, r in wege])
    print("So viele waren irgendwann im Plus mit mindestens " + ", ".join(f"{g} %: {np.mean(hoechste >= g / 100):.0%}" for g in (20, 30, 40, 50, 75, 100, 150)))
    print(f"Am Ende im Schnitt {50 * np.mean([r[-1] for _, r in wege]):+.2f} € je Kauf, Knock-out bei {np.mean([r[-1] == -1 for _, r in wege]):.0%}")
    print(f"\n{'ab':>4} {'weg':>4} {'neu':>4} | {'klingelt':>8} {'je Kauf':>7} {'9 von 10':>8} {'Minuten':>7} | {'Gewinn da':>9} {'1 Min später':>12} | {'neues Hoch':>10} "
          f"{'fast alles weg':>14} {'keins':>6} | {'verkauft':>9} {'gehalten':>9}")
    for ab, weg, neu in itertools.product((0.2, 0.3, 0.4, 0.5), (0.25, 1 / 3, 0.4, 0.5), (0.1, 0.25)):
        je, minuten, da, spaeter, danach, verkauft, gehalten = [], [], [], [], [], [], []
        for _, r in wege:
            if not (an := klingelt(r, ab, weg, neu)):
                continue
            i = an[0]
            hoch = r[:i + 1].max()
            je.append(len(an))
            minuten.append((i - int(np.argmax(r[:i + 1]))) / 4)
            da.append(r[i] / hoch)
            spaeter.append(r[min(i + 4, len(r) - 1)])
            rest = r[i:]
            rauf, runter = np.flatnonzero(rest > hoch), np.flatnonzero(rest <= 0.03)
            danach.append(0 if rauf.size and (not runter.size or rauf[0] < runter[0]) else 1 if runter.size else 2)
            verkauft.append(spaeter[-1])
            gehalten.append(r[-1])
        n, was = len(je), np.bincount(danach, minlength=3) / max(1, len(danach))
        if n and (neu == 0.1 or weg in (1 / 3, 0.4)):
            print(f"{ab:>4.0%} {weg:>4.0%} {neu:>4.0%} | {n / len(wege):>8.0%} {np.mean(je):>7.2f} {np.quantile(je, 0.9):>8.0f} {np.median(minuten):>7.1f} | {np.mean(da):>9.0%} "
                  f"{np.mean(spaeter):>+12.0%} | {was[0]:>10.0%} {was[1]:>14.0%} {was[2]:>6.0%} | {50 * np.mean(verkauft):>+7.2f} € {50 * np.mean(gehalten):>+7.2f} €", flush=True)
    print("\nDie Stufen in der App, nach Hebel:")
    for (name, stufe), h in itertools.product(waechter.STUFEN.items(), sorted({h for h, _ in wege})):
        teil = [r for x, r in wege if x == h]
        if stufe and (an := [(r, a) for r in teil if (a := klingelt(r, *stufe, waechter.WIEDER))]):
            print(f"  {name:<6} {h:>4.0f}x: {len(teil):>5} Käufe, klingelt bei {len(an) / len(teil):.0%}, je Kauf {np.mean([len(a) for _, a in an]):.2f} Mal, "
                  f"{np.median([(a[0] - int(np.argmax(r[:a[0] + 1]))) / 4 for r, a in an]):.1f} Minuten nach dem Höchststand")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Tagestest der Live-Signale")
    ap.add_argument("--suche", action="store_true", help="alle Einstellungen gegeneinander")
    ap.add_argument("--waechter", action="store_true", help="ausmessen, ab wann der Gewinn-Wächter klingeln sollte")
    args = ap.parse_args(argv)
    konsole_utf8()
    cfg = lade_config()
    lc, symbole, index = cfg["live"], [a["symbol"] for a in cfg["watchlist"]], cfg["markt"]["indizes"]["US"]
    live = Regeln(spanne=int(lc["eroeffnungsspanne_minuten"]), ziel=lc["zock"]["ziel_prozent"], stop=lc["zock"]["stop_prozent"],
                  min_volumen=lc["kandidat_min_relvolumen"], markt=-lc["markt_filter_prozent"],
                  schluss=lc["zock"]["letzter_einstieg_vor_schluss_minuten"], abstand=lc["zock"]["min_abstand_atr"])
    if args.waechter:
        kurse = lade_kerzen([*symbole, index], 1)
        kerzen = Kerzen({s: kurse[s] for s in symbole if len(kurse[s]) > 100}, kurse[index], 1)
        waechter_messen(Tagestest(kerzen, tagessignale(kerzen.symbole, kerzen.tage, cfg), cfg))
        return 0
    gruppen = {"Aktien": symbole, "Nasdaq 100 und S&P 500 (QQQ, SPY)": ["QQQ", "SPY"]}
    tests: dict[str, dict[int, Tagestest]] = {g: {} for g in gruppen}
    for takt in (5, 60) if args.suche else (5, 60, 1):
        try:
            kurse = lade_kerzen([*symbole, "QQQ", "SPY", index], takt)
            for gruppe, werte in gruppen.items():
                kerzen = Kerzen({s: kurse[s] for s in werte if len(kurse[s]) > 100}, kurse[index], takt)
                tests[gruppe][takt] = Tagestest(kerzen, tagessignale(kerzen.symbole, kerzen.tage, cfg), cfg)
        except (KeineDaten, KeyError, ValueError, IndexError) as e:
            print(f"❌ {takt}-Minuten-Kerzen: {type(e).__name__}: {e}")
    if args.suche:
        for gruppe, x in tests.items():
            if len(x) == 2:
                print(f"\n########## {gruppe} ##########")
                suche(x, live)
        return 0
    rueckblick: dict = {}
    for takt, test in tests["Aktien"].items():
        tage = range(RAUSCHTAGE if takt > 1 else VORTAGE, len(test.k.tage))
        print(f"\n===== {takt}-Minuten-Kerzen: {len(test.k.symbole)} Aktien, {len(tage)} Handelstage vom {test.k.tage[tage.start]:%d.%m.%Y} bis {test.k.tage[-1]:%d.%m.%Y} =====")
        print(KOPF)
        for name, r in varianten(live, takt).items():
            trades = test.laufen(r, tage.start)
            print(zeile(name, trades, tage), flush=True)
            if name == "WIE LIVE":
                grund = trades
        print("\nWie live, aufgeteilt:")
        teile = {"Long": lambda x: x.vz == 1, "Short": lambda x: x.vz == -1, "Einstieg bis 17 Uhr": lambda x: x.minute < 90,
                 "Einstieg 17 bis 18:30 Uhr": lambda x: 90 <= x.minute < 180, "Einstieg ab 18:30 Uhr": lambda x: x.minute >= 180}
        teile |= {s: (lambda x, s=s: x.symbol == s) for s in test.k.symbole}
        for name, passt in teile.items():
            print(zeile("  " + name, [x for x in grund if passt(x)], tage))
        gruende = {g: sum(x.grund == g for x in grund) for g in ("ziel", "stop", "knockout", "zeit")}
        print(f"  Ausgang: {gruende}, im Mittel nach {np.mean([x.dauer for x in grund]):.0f} Minuten")
        if len(tage) > rueckblick.get("tage", 0):
            b = bilanz(grund, tage)
            rueckblick = {"stand": date.today().isoformat(), "tage": len(tage), "trades": b["n"], "treffer": round(b["treffer"], 3),
                          "je_trade": round(b["je_trade"], 2)}
    if rueckblick:   # steht in der App unter „Trades“
        (ordner("data") / "tagestest.json").write_text(json.dumps(rueckblick), encoding="utf-8")
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
