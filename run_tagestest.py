#!/usr/bin/env python3
"""Tagestest: Wie wären die „JETZT LONG/SHORT KAUFEN“-Signale in den letzten Wochen gelaufen?

    python run_tagestest.py            # 5-Minuten-Kerzen (etwa 60 Tage) und 1-Minuten-Kerzen (etwa 4 Wochen)

Es gelten dieselben Regeln wie live (config.yaml): Ausbruch aus der Eröffnungsspanne, Tagesdurchschnitt, Trend, Markt,
Volumen, höchstens ein Trade pro Aktie und Tag, 50 € mit hohem Hebel, Verkauf spätestens 45 Minuten vor Börsenschluss.
Gekauft wird erst zur nächsten Kerze; liegen Stop und Ziel in derselben Kerze, zählt der Stop. Kosten sind abgezogen.
Nicht enthalten: Nachrichten, Quartalszahlen und Wirtschaftstermine (dafür gibt es keine verlässlichen alten Daten).
"""
from __future__ import annotations

import copy
import heapq
import itertools
import sys
from dataclasses import dataclass, replace
from datetime import date, timedelta

import numpy as np
import pandas as pd

from signal_system import konsole_utf8
from signal_system.config import lade_config
from signal_system.data import KeineDaten, lade_kurse
from signal_system.indicators import berechne_alle
from signal_system.live_logik import boersenschluss
from signal_system.risk import zock_position
from signal_system.strategy import bewerte_aktie, markt_scores

NEW_YORK = "America/New_York"
AUF = 9 * 60 + 30     # Börsenstart in Minuten nach Mitternacht (New York)
VORTAGE = 4           # so viele Tage davor kennt auch der Live-Modus (Volumenvergleich)
LAUFEN = 5000.0       # Ziel in %, das nie erreicht wird: laufen lassen bis kurz vor Schluss


@dataclass(frozen=True)
class Regeln:
    spanne: int = 30              # Eröffnungsspanne in Minuten
    ziel: float = 50              # Gewinnziel in % des Zertifikats
    stop: float = 50
    volumen: str = "tag"          # verglichen mit: tag = Tagesschnitt (wie live) | uhrzeit = bis zur gleichen Uhrzeit | aus
    min_volumen: float = 1.0
    herkunft: str = "beide"       # Richtung aus: signal = Morgenbericht | markt = Markttrend | beide (wie live) | immer
    markt: float = -0.6           # so viel % muss der Index mindestens in Trade-Richtung stehen
    schluss: int = 90             # letzter Einstieg so viele Minuten vor Börsenschluss
    warten: int = 0               # so viele Minuten nach dem Signal wird gekauft
    abstand: float = 0.3          # KO-Abstand mindestens so viel Mal die Tagesschwankung
    umgekehrt: bool = False       # Gegenprobe: genau andersherum handeln


class Kerzen:
    """Alle Kurse als Würfel [Tag, Aktie, Kerze] und daraus dieselben Kennzahlen wie intraday.kennzahlen()."""

    def __init__(self, aktien: dict[str, pd.DataFrame], index: pd.DataFrame, takt: int):
        self.symbole, self.takt, self.block = list(aktien), takt, 5 // takt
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
                self.rel["tag"][t] = kum[t] / (je_kerze[:, None] * (n // self.block + 1))
                self.rel["uhrzeit"][t] = kum[t] / davor.mean(axis=0)
        self.trend = self._ema(9) - self._ema(21)

    def _wuerfel(self, df: pd.DataFrame) -> dict[str, np.ndarray]:
        minute = df.index.hour * 60 + df.index.minute - AUF
        df = df[(minute >= 0) & (minute < 390)]
        zeile = pd.Index(self.tage).get_indexer(df.index.date)
        kerze = (df.index.hour * 60 + df.index.minute - AUF) // self.takt
        werte = {}
        for k in ("close", "open", "high", "low", "volume"):
            a = np.full((len(self.tage), 390 // self.takt), np.nan)
            a[zeile[zeile >= 0], kerze[zeile >= 0]] = df[k].to_numpy(float)[zeile >= 0]
            for t, ende in enumerate(self.dauer // self.takt):   # Lücken: letzter Kurs gilt weiter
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
             ziel: float) -> tuple[int, float, str] | None:
    """Wie live_logik.pruefe_position, nur für alle Kerzen auf einmal: (Kerze, Kurs, Grund) oder None."""
    def erste(maske: np.ndarray, ab: int = 0) -> int:
        i = int(np.argmax(maske[ab:])) if len(maske) > ab else 0
        return ab + i if len(maske) > ab and maske[ab + i] else len(maske)

    gut, schlecht = (h, l) if vz == 1 else (l, h)
    i_ziel = erste(vz * (gut - ziel) >= 0)
    i_stop = erste(vz * (schlecht - stop) <= 0)
    i_einstand = erste(vz * (gut - (2 * einstieg - stop)) >= 0)     # +1R erreicht: Stop auf den Einstieg …
    if i_einstand < min(i_stop, i_ziel):
        stop, i_stop = einstieg, erste(vz * (schlecht - einstieg) <= 0, i_einstand + 1)   # … ab der nächsten Kerze
    i = min(i_stop, i_ziel)
    if i == len(o):
        return None
    if i == i_stop:
        if vz * (o[i] - ko) <= 0:
            return i, ko, "knockout"
        return i, o[i] if vz * (o[i] - stop) <= 0 else stop, "stop"
    return i, max(ziel, o[i]) if vz == 1 else min(ziel, o[i]), "ziel"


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
        grenze = k.h[:, :, :n].max(axis=2) if vz == 1 else k.l[:, :, :n].min(axis=2)
        ruhig = np.ones(k.c.shape, bool) if r.volumen == "aus" else k.rel[r.volumen] >= r.min_volumen
        morgens = (self.richtung == vz)[:, :, None]
        aus_markt = (vz * k.markt >= float(lc["trend"]["markt_prozent"]) / 100)[:, None, :]
        fest = morgens & ~self.kandidat[:, :, None]
        with np.errstate(invalid="ignore"):
            herkunft = {"signal": fest | morgens & ruhig, "markt": aus_markt & ruhig, "immer": ruhig,
                        "beide": fest | (morgens | aus_markt) & ruhig}[r.herkunft]
            return (herkunft & (vz * (k.c - grenze[:, :, None]) > 0) & (vz * (k.c - k.vwap) > 0) & (vz * k.trend > 0)
                    & (np.abs(k.c - k.vwap) <= lc["max_abstand_vwap_atr"] * self.atr[:, :, None])
                    & (vz * k.markt > r.markt / 100)[:, None, :] & (minute >= r.spanne)
                    & (minute + k.takt < (k.dauer - r.schluss)[:, None])[:, None, :])

    def laufen(self, r: Regeln) -> list[Trade]:
        k = self.k
        cfg = {"live": {"zock": {**self.cfg["live"]["zock"], "ziel_prozent": r.ziel, "stop_prozent": r.stop, "min_abstand_atr": r.abstand}}}
        spread, gebuehr = float(cfg["live"]["zock"]["spread"]), 2 * float(self.cfg["konto"]["gebuehr_pro_order_eur"])
        gleiche = int(self.cfg["live"].get("max_gleiche_in_10_minuten", 2))
        an = {vz: self.signale(r, vz) for vz in (1, -1)}
        trades = []
        for t in range(VORTAGE, len(k.tage)):
            zeit = int(k.dauer[t] - 45) // k.takt     # ab dieser Kerze wird alles verkauft
            warteschlange = []
            for s in range(len(k.symbole)):
                for vz in (1, -1):
                    if (treffer := np.flatnonzero(an[vz][t, s])).size:
                        rang = (bool(self.richtung[t, s] != vz), bool(self.kandidat[t, s]), -abs(self.score[t, s]))
                        warteschlange.append((int(treffer[0]), rang, s, vz))
            heapq.heapify(warteschlange)
            fertig, zuletzt = set(), {1: [], -1: []}
            while warteschlange:
                i, rang, s, vz = heapq.heappop(warteschlange)
                if s in fertig:
                    continue
                juengste = [j for j in zuletzt[vz] if (i - j) * k.takt < 10]
                if len(juengste) >= gleiche:   # zu viele gleiche Wetten auf einmal: später noch einmal prüfen
                    spaeter = np.flatnonzero(an[vz][t, s][i + 1:])
                    if spaeter.size:
                        heapq.heappush(warteschlange, (i + 1 + int(spaeter[0]), rang, s, vz))
                    continue
                fertig.add(s)
                zuletzt[vz].append(i)
                ab = i + 1 + r.warten // k.takt
                if ab >= zeit:
                    continue
                richtung, kauf = -vz if r.umgekehrt else vz, float(k.o[t, s, ab])
                pos, _ = zock_position("LONG" if richtung == 1 else "SHORT", kauf, float(self.atr[t, s]), cfg)
                stueck = slice(ab, zeit)
                ende = ausstieg(k.o[t, s, stueck], k.h[t, s, stueck], k.l[t, s, stueck], richtung, kauf, pos.ko_schwelle, pos.stop, pos.ziel)
                j, kurs, grund = ende or (zeit - ab, float(k.o[t, s, zeit]), "zeit")
                rendite = -1.0 if grund == "knockout" else max(-1.0, pos.hebel * richtung * (kurs / kauf - 1) - spread)
                trades.append(Trade(t, k.symbole[s], richtung, ab * k.takt, j * k.takt, pos.hebel, grund, pos.einsatz_eur * rendite - gebuehr))
        return trades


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
    """Alte Kerzen von Yahoo: 5 Minuten für etwa 60 Tage, 1 Minute nur für knapp 30 (in Stücken von 7 Tagen)."""
    import yfinance as yf
    heute = date.today()
    stuecke = [{"period": "60d"}] if takt == 5 else [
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
    vix = lade_kurse(cfg["markt"]["vix"], "2y")["close"]
    markt = markt_scores(berechne_alle(lade_kurse(cfg["markt"]["indizes"]["US"], "2y")), vix, cfg)
    res = [[None] * len(symbole) for _ in tage]
    for s, sym in enumerate(symbole):
        ind = berechne_alle(lade_kurse(sym, "2y"))
        for t, tag in enumerate(tage):
            bis = ind[ind.index < pd.Timestamp(tag)]
            letzter = bis.index[-1]
            res[t][s] = bewerte_aktie(aktien[sym], bis, {"anzahl": 0, "stimmung": 0.0}, float(markt.asof(letzter)),
                                      float(vix.asof(letzter)), cfg).als_dict()
    return res


def varianten(live: Regeln, takt: int) -> dict[str, Regeln]:
    v = {
        "WIE LIVE": live,
        "Gegenprobe: genau andersherum": replace(live, umgekehrt=True),
        "Eröffnungsspanne 15 Minuten": replace(live, spanne=15),
        "Eröffnungsspanne 60 Minuten": replace(live, spanne=60),
        "Ziel +30 %, Stop −50 %": replace(live, ziel=30),
        "Ziel +75 %": replace(live, ziel=75),
        "Ziel +100 %": replace(live, ziel=100),
        "ohne Ziel, bis kurz vor Schluss": replace(live, ziel=LAUFEN),
        "Ziel +30 %, Stop −30 %": replace(live, ziel=30, stop=30),
        "Ziel +90 %, Stop −90 %": replace(live, ziel=90, stop=90),
        "ohne Volumenfilter": replace(live, volumen="aus"),
        "Volumen zur Uhrzeit ab 1,0x": replace(live, volumen="uhrzeit"),
        "Volumen zur Uhrzeit ab 1,3x": replace(live, volumen="uhrzeit", min_volumen=1.3),
        "nur Richtung aus dem Morgenbericht": replace(live, herkunft="signal"),
        "nur Richtung aus dem Markttrend": replace(live, herkunft="markt"),
        "Richtung egal, jeder Ausbruch zählt": replace(live, herkunft="immer"),
        "Markt muss in die gleiche Richtung laufen": replace(live, markt=0.0),
        "Markt mindestens 0,5 % in die gleiche Richtung": replace(live, markt=0.5),
        "nur Einstiege bis 18 Uhr": replace(live, schluss=240),
        "halber Hebel": replace(live, abstand=2 * live.abstand),
    }
    if takt == 1:
        v |= {f"{m} Minuten später gekauft": replace(live, warten=m) for m in (1, 2, 5, 10, 20)}
    return v


def auswahl_pruefen(test: Tagestest, live: Regeln, tage: range) -> None:
    """Ehrliche Gegenprobe: die beste Mischung auf der ersten Hälfte aussuchen und auf der zweiten nachsehen, was sie taugt."""
    mitte = (tage.start + tage.stop) // 2
    a, b = range(tage.start, mitte), range(mitte, tage.stop)
    liste = []
    for spanne, ziel, (vol, ab), herkunft, markt in itertools.product(
            (15, 30, 60), (50, 100, LAUFEN), (("aus", 0), ("uhrzeit", 1.0), ("uhrzeit", 1.3)), ("signal", "markt", "beide", "immer"), (-0.6, 0.0, 0.5)):
        r = replace(live, spanne=spanne, ziel=ziel, volumen=vol, min_volumen=ab, herkunft=herkunft, markt=markt)
        trades = test.laufen(r)
        if (eins := bilanz(trades, a))["n"] >= 30:
            liste.append((eins, bilanz(trades, b), r))
    if len(liste) < 3:
        return
    e1, e2 = (np.array([x[i]["je_trade"] for x in liste]) for i in (0, 1))
    rang = float(np.corrcoef(e1.argsort().argsort(), e2.argsort().argsort())[0, 1])
    print(f"\n{len(liste)} Mischungen: im Schnitt {e1.mean():+.2f} € je Trade in der 1. Hälfte, {e2.mean():+.2f} € in der 2. "
          f"({(e2 > 0).mean():.0%} davon im Plus). Zusammenhang der Hälften: {rang:+.2f} (nahe 0 = Zufall)")
    print("Die besten 5 der 1. Hälfte und was sie in der 2. gebracht hätten:")
    for eins, zwei, r in sorted(liste, key=lambda x: -x[0]["je_trade"])[:5]:
        ziel = "ohne Ziel" if r.ziel == LAUFEN else f"Ziel {r.ziel} %"
        print(f"  {eins['je_trade']:+6.2f} € ({eins['n']}) → {zwei['je_trade']:+6.2f} € ({zwei['n']}, sicher {zwei['sicher']:+.1f})  "
              f"Spanne {r.spanne}, {ziel}, Volumen {r.volumen} {r.min_volumen}, Richtung {r.herkunft}, Markt {r.markt:+.1f} %")


def main() -> int:
    konsole_utf8()
    cfg = lade_config()
    lc, symbole, index = cfg["live"], [a["symbol"] for a in cfg["watchlist"]], cfg["markt"]["indizes"]["US"]
    live = Regeln(spanne=int(lc["eroeffnungsspanne_minuten"]), ziel=lc["zock"]["ziel_prozent"], stop=lc["zock"]["stop_prozent"],
                  min_volumen=lc["kandidat_min_relvolumen"], markt=-lc["markt_filter_prozent"],
                  schluss=lc["zock"]["letzter_einstieg_vor_schluss_minuten"], abstand=lc["zock"]["min_abstand_atr"])
    for takt in (5, 1):
        try:
            kurse = lade_kerzen([*symbole, index], takt)
            da = [s for s in symbole if len(kurse[s]) > 100]
            kerzen = Kerzen({s: kurse[s] for s in da}, kurse[index], takt)
            test = Tagestest(kerzen, tagessignale(da, kerzen.tage, cfg), cfg)
        except (KeineDaten, KeyError, ValueError, IndexError) as e:
            print(f"❌ {takt}-Minuten-Kerzen: {type(e).__name__}: {e}")
            continue
        tage = range(VORTAGE, len(kerzen.tage))
        print(f"\n===== {takt}-Minuten-Kerzen: {len(da)} Aktien, {len(tage)} Handelstage vom {kerzen.tage[tage.start]:%d.%m.} bis {kerzen.tage[-1]:%d.%m.%Y} =====")
        print(KOPF)
        for name, r in varianten(live, takt).items():
            trades = test.laufen(r)
            print(zeile(name, trades, tage), flush=True)
            if name == "WIE LIVE":
                grund = copy.copy(trades)
        print("\nWie live, aufgeteilt:")
        teile = {"Long": lambda x: x.vz == 1, "Short": lambda x: x.vz == -1, "Einstieg bis 17 Uhr": lambda x: x.minute < 90,
                 "Einstieg 17 bis 18:30 Uhr": lambda x: 90 <= x.minute < 180, "Einstieg ab 18:30 Uhr": lambda x: x.minute >= 180}
        teile |= {f"Hebel {h:.0f}": (lambda x, h=h: x.hebel == h) for h in sorted({x.hebel for x in grund})}
        teile |= {s: (lambda x, s=s: x.symbol == s) for s in da}
        for name, passt in teile.items():
            print(zeile("  " + name, [x for x in grund if passt(x)], tage))
        gruende = {g: sum(x.grund == g for x in grund) for g in ("ziel", "stop", "knockout", "zeit")}
        print(f"  Ausgang: {gruende}, im Mittel nach {np.mean([x.dauer for x in grund]):.0f} Minuten")
        if takt == 5:
            auswahl_pruefen(test, live, tage)
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
