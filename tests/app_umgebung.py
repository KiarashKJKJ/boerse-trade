"""Alles, was die App zum Testen im Browser braucht, ohne Internet: fertige Seite, Nachbauten von ntfy und einem Relay
und ein System, das Meldungen schickt und Fragen beantwortet. Die Kurse sind ausgedacht (Zufallszahlen).

    python tests/app_umgebung.py [Port] [Daten.json]
    python tests/app_umgebung.py 0 --echt     # echter ntfy-Server, echte Relays, Push-Dienste und Herausgeber der Scheine, mit einmaligem Zufalls-Code
    python tests/app_umgebung.py 0 --echt --https=signale.example.com   # dazu unter einem richtigen Namen (für das echte Android)

Befehle über die Eingabe: "neu" (Alarm mit Chart schicken), "alle" (jede Art Meldung einmal), "woche" (Sonntags-Vorschau), "trump" (Trump-Alarm), "wache", "wache trump" und "wache nasdaq" (große Nachricht nachts), "stand" (frische Startseite), "kurs NVDA 150", "getrennt" (Marktupdate
passend zum Fokus jedes Handys), "nacht", "feierabend", "lage" (was zuletzt angekommen und verschickt ist), "stimmung 12" (der Tacho zeigt große Angst), "zahlen DIS gut META ?" (Zahlen-Abend: die von Disney sind gut, die von Meta fehlen noch), "verlieren NVDA" (der nächste
Stand mit diesem Kauf geht verloren), "termin DIS" (im Kalender kommen Quartalszahlen dazu), "grund NVDA {…}" (warum sich die Aktie bewegt), "statistik neu" (eine neue Rechnung), "uszahlen 60" (US-Zahlen in einer Minute), "abreissen" (alle Leitungen), "github trödelt" und "github geht",
"niemand da" (vom System kommt nichts mehr) und "wieder da", "handel" (wird in New York gerade gehandelt?), "version neu2" (die App neu veröffentlichen), "ende".
Ausgabe: "BEREIT <Adresse> <Code>", danach für jede Push-Mitteilung "PUSH <Inhalt>" und "FOKUS <Handy: Aktien>", sobald sich etwas ändert.
"""
from __future__ import annotations

import json
import os
import random
import re
import secrets
import sys
import tempfile
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

WURZEL = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(WURZEL), str(WURZEL / "tests"), str(WURZEL / "werkzeuge")]
CODE = "testcode-1234567890"
AKTIEN = [("NVDA", "Nvidia", 141.7), ("AAPL", "Apple", 342.9), ("MSFT", "Microsoft", 497.8), ("AVGO", "Broadcom", 349.1), ("META", "Meta", 641.1),
          ("TSLA", "Tesla", 388.4), ("ORCL", "Oracle", 171.2), ("DIS", "Walt Disney", 104.3)]
KURSE = {a[0]: a[2] for a in AKTIEN}
# Ausgedachte Bewegung vor dem Börsenstart. „boersenstart … alle“ nimmt die übrigen Aktien der echten Liste dazu
VORHER = {"NVDA": 0.021, "AAPL": -0.003, "MSFT": 0.004, "AVGO": 0.013, "META": -0.024, "TSLA": 0.0, "ORCL": 0.007, "DIS": -0.011,
          "GOOGL": 0.002, "AMZN": -0.006, "NFLX": 0.0095, "AMD": 0.017, "PLTR": -0.0155, "MU": 0.031, "LLY": -0.0042, "JPM": 0.0012}


# Ausgedachte Scheine: Aktie, Richtung, Knock-out und Basispreis als Anteil vom Kurs, Herausgeber, Stand der Werte
SCHEINE = {"DE000TEST017": ("NVDA", "LONG", 0.98, 0.98, "HSBC", None), "DE000TEST025": ("NVDA", "SHORT", 1.02, 1.03, "UBS", date(2026, 11, 20)),
           "DE000TEST033": ("TSLA", "LONG", 0.97, 0.97, "Société Générale", None)}


# Ausgedachte Sprünge nach Quartalszahlen: Tag, vor oder nach der Börse, dann Eröffnung, Tief, Hoch und Schluss in Promille (siehe spruenge.messen)
SPRUENGE = {"NVDA": [["2025-02-26", "n", 12, -91, 28, -85], ["2025-05-28", "n", 52, 20, 61, 32], ["2025-08-27", "n", -6, -24, 11, -8], ["2025-11-19", "n", 48, -35, 53, -32],
                     ["2026-02-25", "n", 21, -4, 66, 58], ["2026-05-27", "n", -18, -29, 9, -11], ["2026-08-26", "n", 71, 44, 98, 90], ["2026-11-18", "n", -22, -47, -3, -31]],
            "TSLA": [["2026-04-22", "n", 34, 18, 102, 97], ["2026-07-22", "n", -52, -96, -40, -82], ["2026-10-21", "n", -21, -58, 23, 21]]}


# Für den iPhone-Simulator: Der Kurs-Strom von Yahoo bleibt stumm, denn echte Kurse passen nicht zu den ausgedachten Scheinen
OHNE_BOERSE = """(() => {
  const Echt = window.WebSocket;
  window.WebSocket = new Proxy(Echt, { construct: (_, [url]) => (String(url).includes("yahoo") ? Object.assign(new EventTarget(), { send() {}, close() {} }) : new Echt(url)) });
})();
"""


def ausgeben(text: str) -> None:
    """In einem Rutsch: Sonst schreiben zwei Threads gelegentlich in dieselbe Zeile."""
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def kerzen(kurs: float, saat: int, anzahl: int = 78, ende: datetime | None = None, minuten: int = 5) -> pd.DataFrame:
    """Ausgedachte Kerzen, die beim angegebenen Kurs enden. So passen Chart, Text und Liste zusammen."""
    zufall = np.random.default_rng(saat)
    ende = (ende or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
    zeiten = pd.date_range(end=pd.Timestamp(ende).floor(f"{minuten}min"), periods=anzahl, freq=f"{minuten}min")
    schluss = np.exp(np.cumsum(zufall.normal(0, 0.0016, anzahl)))
    schluss *= kurs / schluss[-1]
    auf = np.r_[schluss[0], schluss[:-1]]
    weit = np.abs(zufall.normal(0, 0.0011, (2, anzahl)))
    return pd.DataFrame({"open": auf, "high": np.maximum(auf, schluss) * (1 + weit[0]), "low": np.minimum(auf, schluss) * (1 - weit[1]),
                         "close": schluss, "volume": zufall.integers(1000, 9000, anzahl).astype(float)}, index=zeiten)


def meldungen():
    from signal_system.bilder import Linie, Marke
    from signal_system.nachricht import Chart, Nachricht
    jetzt = datetime.now(timezone.utc)
    d = kerzen(349.1, 4)
    kurs = float(d["close"].iloc[-1])
    linien = [Linie(kurs, "Kauf", "kauf"), Linie(kurs * 0.9933, "Ziel", "ziel"), Linie(kurs * 1.0067, "Stop", "stop"), Linie(kurs * 1.0133, "KO", "ko")]
    signal = Nachricht(
        "🔴 JETZT SHORT KAUFEN: Broadcom (AVGO)\n50 € · Short · ca. 75x · KO mindestens 353,75 $\n🛑 Stop 351,43 $ · 🎯 Ziel 346,77 $\n\nIn Trade Republic:\n"
        "1. Broadcom → Derivate → Knock-out → Short\n2. KO-Schwelle zwischen 353,75 und 356,08 $ (Hebel 50–75x) – das mit dem kleinsten Spread\n"
        "3. Für 50 € kaufen\n4. Sofort Stop-Loss-Order bei der Hälfte deines Kaufpreises (−25 €)\n\n"
        "Warum: Ausbruch unter 350,00 $ · Trend abwärts\n⚠️ Der Knock-out liegt nur 1,3 % entfernt: Die 50 € können in Minuten ganz weg sein.",
        "kauf", "AVGO", Chart(d, "AVGO", "Broadcom", "$", linien, [Marke(d.index[-1].to_pydatetime(), "Kauf 349,10", kurs)]), zeit=jetzt - timedelta(minutes=4))
    n = kerzen(141.71, 5)
    news = Nachricht(
        "📰 Nvidia: Exportregeln und Verbote – eher schlecht 📉\n„Testmeldung: Congress passes AI chip export restrictions“\nReuters, vor 2 Min\n"
        "Kurs 141,71 $ · seit der Meldung −0,5 %", "news", "NVDA", Chart(n, "NVDA", "Nvidia", "$", marken=[Marke(n.index[-3].to_pydatetime(), "Nachricht")]),
        link="https://example.com/artikel", zeit=jetzt - timedelta(minutes=22))
    markt = Nachricht("📈 Marktupdate 17:00\nS&P 500 −0,9 % · Nasdaq −1,5 %\nStark: Microsoft +0,3 % | Schwach: Broadcom −2,1 %", "markt",
                      liste=("Alle Aktien", "17:00 Uhr", [(a[1], round((i - 5) * 0.0061, 4)) for i, a in enumerate(AKTIEN)], [("Nasdaq", -0.0148), ("S&P 500", -0.0099)]),
                      zeit=jetzt - timedelta(minutes=50))
    gestern = Nachricht("🌙 Bilanz (Papierdepot)\nHeute 3 Trades: +22 €, −28 €, +22 €\n• Broadcom Short: Ziel erreicht", "bericht", zeit=jetzt - timedelta(hours=20))
    return [gestern, markt, news, signal]


# Ausgedacht: So viel Prozent bewegt sich die Aktie an einem gewöhnlichen Tag, und so wild geht es je halbe Stunde ab 10 Uhr zu (bei 2,1 % am Tag)
WILD = {"NVDA": 2.1, "AAPL": 1.3, "MSFT": 1.2, "AVGO": 2.6, "META": 1.9, "TSLA": 3.4, "ORCL": 2.2, "DIS": 1.4}
UHR = (14, 12, 12, 13, 12, 14, 16, 18, 22, 30, 34, 118, 92, 71, 60, 52, 45, 41, 38, 40, 44, 47, 52, 66)


def gezaehlt(jetzt: int, uhren: bool = True) -> dict:
    """Die Statistik je Aktie, wie sie am Sonntag aus alten Kursen entsteht (signal_system/statistik.py), hier mit festen, ausgedachten Zahlen."""
    from statistics import NormalDist

    from signal_system import statistik
    hoch = (26, 27, 25, 28, 27, 29, 29, 24, 23, 36, 26, 22, 27, 25)  # so oft von 50 ging es bis zum Abend hoch, je Stufe

    def zaehlung(n: int, davon: int, stufe: float, wild: float) -> list:
        weg = [min(n, round(2 * n * NormalDist(0, wild).cdf(-100 / h))) for h in statistik.HEBEL]
        return [n, davon, round(n * max(0.15, 0.8 - abs(stufe) / wild / 6)), round(stufe * 70), round(stufe * 135), round(-wild * 68), round(wild * 74), weg, [max(0, x - 2) for x in weg]]

    aktien = {}
    for i, (s, *_) in enumerate(AKTIEN):
        wild, da = WILD[s], [round(50 * min(1, 3 * WILD[s] / p / 2)) if p < 3.2 * WILD[s] else 0 for p in statistik.STUFEN]
        seite = {seite: [zaehlung(n, round(hoch[j % 14] * n / 50) - (seite == "o"), vz * p, wild) if n >= 10 else None for j, (p, n) in enumerate(zip(statistik.STUFEN, da))]
                 for seite, vz in (("u", -1), ("o", 1))}
        aktien[s] = {"st": {**seite, "n": zaehlung(50, 26, 0, wild), "a": zaehlung(2514, 1318, 0.8, wild)}, "seit": "2016-12-27",
                     "uh": [[0, 0] if s == "DIS" and nr < 6 else [round(x * wild / 2.1), round(x * wild / 2.1 * 2.2)] for nr, x in enumerate(UHR)] if uhren else None, "b": ["SPY" if s == "DIS" else "QQQ", round(wild / 1.4, 2)], "s": wild, "g": 0.9}
    gruppen = scheine_cfg()["gruppen"]
    return {"t": jetzt, "bis": (date.fromtimestamp(jetzt) - timedelta(days=1)).isoformat(), "stufen": list(statistik.STUFEN), "hebel": list(statistik.HEBEL), "aktien": aktien,
            "gruppen": [[name, list(x)] for name, x in gruppen.items()]}


def stimmung(wert: int | None) -> list | None:
    """Ausgedachte Werte für den Tacho. Die Linie endet beim angegebenen Wert."""
    if wert is None:
        return None
    wuerfel = random.Random(5)
    verlauf = [wert]
    while len(verlauf) < 60:
        verlauf.insert(0, max(4, min(96, verlauf[0] + wuerfel.choice((-7, -4, -2, 0, 2, 3, 6)) - (verlauf[0] > 80) * 4)))
    raenge = [max(0, min(100, wert + x)) for x in (14, -5, -12, 0, 3)]
    return [int(time.time()) - 120, wert, raenge, [round(40 - wert * 0.32, 1), round((wert - 48) * 0.2, 1), 68.8, round((wert - 50) * 0.13, 1), round((wert - 50) * 0.03, 1)],
            [round(wert * 0.16), 16], verlauf]


def stand(nr: int = 0) -> dict:
    werte = []
    for i, (s, name, kurs) in enumerate(AKTIEN):
        d = kerzen(kurs, 10 + i, 20)["close"].round(2)
        werte.append({"s": s, "n": name, "k": float(d.iloc[-1]) + nr * 0.1, "v": round(float(d.iloc[-1] / d.iloc[0] - 1), 4), "m": [float(x) for x in d],
                      "l": round(kurs * 1.006, 2), "h": round(kurs * 0.992, 2), "x": 100})
    werte[1] |= {"r": "LONG", "f": "fehlt noch: Ausbruch über 345,00 $", "z": 1}
    k = werte[3]["k"]
    return {"l": "US-Börse offen bis 22:00", "ph": "offen", "i": [["S&P 500", -0.0099, "^GSPC", 6803.1], ["Nasdaq", -0.0148, "^IXIC", 23001.5]], "w": werte,
            "p": [{"s": "AVGO", "n": "Broadcom", "r": "SHORT", "e": 351.0, "st": 353.34, "z": 348.66, "ko": 355.68, "h": 75.0, "k": k,
                   "p": round(-75 * (k / 351.0 - 1) - 0.015, 3), "u": round(50 * (-75 * (k / 351.0 - 1) - 0.015), 2), "t": int(time.time()) - 240, "w": "$", "b": 50.0}],
            "e": [["Tesla", "LONG", 22.3, "ziel"], ["Meta", "SHORT", -28.1, "stop"]], "te": [["16:00", "USA: Verbrauchervertrauen"]],
            "g": [82, 0.32, -13.0, 9], "rb": [716, 2493, 0.48, -3.16], "pa": False, "li": True, "sm": stimmung(68)}


def termine(heute: date, dazu: list[str], gleich: list):
    """Ausgedachte Termine, in Werktagen ab heute gezählt. Feiertage und andere Börsenzeiten rechnet das System selbst aus. gleich: siehe Befehl „uszahlen“"""
    from signal_system.kalender import Kalender, Termin

    def tag(anzahl: int) -> str:
        t = heute
        while anzahl:
            t += timedelta(days=1)
            anzahl -= t.weekday() < 5
        return t.isoformat()

    zahlen = [(1, "NVDA", "nach Börsenschluss"), (10, "TSLA", ""), (12, "AAPL", ""), (12, "MSFT", "nach Börsenschluss"), (40, "AVGO", ""), *((3, s, "vor Börsenöffnung") for s in dazu)]
    wirtschaft = [(5, "20:00", "Fed-Zinsentscheid", ""), (5, "14:30", "USA: Erstanträge Arbeitslosenhilfe", ""), (5, "14:30", "USA: Kerninflation (PCE)", "Prognose 0,2 %, zuletzt 0,3 %"),
                  *((n, "14:30", "USA: Arbeitsmarktbericht", "") for n in range(8, 60, 5))]
    alle = [Termin(tag(n), "zahlen", "Quartalszahlen", s, zusatz=z, geschaetzt=not z) for n, s, z in zahlen]
    alle += [Termin(tag(n), "makro", titel, zeit=datetime.fromisoformat(f"{tag(n)}T{um}").replace(tzinfo=ZoneInfo("Europe/Berlin")).isoformat(), land="USD", zusatz=z) for n, um, titel, z in wirtschaft]
    alle += [Termin(zeit.date().isoformat(), "makro", titel, zeit=zeit.isoformat(), land="USD", zusatz=z, original=original) for zeit, titel, z, original in gleich]
    return Kalender(alle, "", alle[-1:])


def wochenvorschau(jetzt: datetime):
    """Die Sonntags-Vorschau auf die nächste Woche: Aufbau und Texte vom echten System, Termine, Kurse und Schlagzeilen ausgedacht."""
    from signal_system import vorschau
    from signal_system.kalender import Kalender, Termin
    montag = vorschau.naechster_montag(jetzt.date() + timedelta(days=1))

    def termin(tag: int, titel: str, um: str = "", symbol: str | None = None, zusatz: str = "") -> Termin:
        t = montag + timedelta(days=tag)
        zeit = datetime.combine(t, datetime.strptime(um, "%H:%M").time(), jetzt.tzinfo).isoformat() if um else None
        return Termin(t.isoformat(), "zahlen" if symbol else "makro", titel, symbol, zeit=zeit, zusatz=zusatz, land="" if symbol else "USD", geschaetzt=bool(symbol) and not zusatz)

    alle = [termin(1, "USA: Verbraucherstimmung", "16:00"), termin(2, "USA: Fed-Zinsentscheid", "20:00"), termin(2, "Quartalszahlen", symbol="NVDA", zusatz="nach Börsenschluss"),
            termin(3, "Quartalszahlen", symbol="TSLA"), termin(3, "Quartalszahlen", symbol="AAPL"), termin(3, "USA: Kerninflation (PCE)", "14:30", zusatz="Prognose 0,2 %, zuletzt 0,3 %")]
    bewegung = {s: (4 - i) * 0.0113 for i, (s, *_) in enumerate(AKTIEN)} | {"^IXIC": 0.012, "^GSPC": -0.004}
    nachrichten = ["📈 Nvidia, Auftrag oder Partnerschaft: Testmeldung Großauftrag (Reuters, Sa)", "📉 Zölle: Testmeldung neue Abgaben (Truth Social, So)"]
    return vorschau.bauen(Kalender(alle, "", []), scheine_cfg(), datetime.combine(montag - timedelta(days=1), datetime.min.time(), jetzt.tzinfo), bewegung, nachrichten)


def nachschlagen(kurse: dict[str, float], isin: str, jetzt: datetime):
    """Statt der echten Herausgeber."""
    from signal_system import scheine
    time.sleep(0.4)
    if isin == "DE000TEST041":
        raise scheine.Beendet
    if isin == "DE000TEST066":
        raise requests.Timeout
    if isin not in SCHEINE:
        raise scheine.NichtGefunden
    s, r, ko, basis, haus, stand = SCHEINE[isin]
    basis_isin = next(a["isin"] for a in scheine_cfg()["watchlist"] if a["symbol"] == s)
    return scheine.Schein(isin, haus, r, round(kurse[s] * basis, 4), round(kurse[s] * ko, 4), basis_isin=basis_isin, verhaeltnis=0.1, waehrung="USD", stand=stand or jetzt.date())


def scheine_cfg() -> dict:
    from signal_system.config import lade_config
    return lade_config()


def system_bauen(kanal, daten: dict | None, echt: bool = False):
    """Beantwortet die App mit den echten Regeln für Fokus, eigene Käufe und Scheine (bedienung.py, sofort.py). Ausgedacht sind nur die Kurse,
    die Scheine und die Texte zu den übrigen Fragen. echt: Zu einer ISIN fragt es wirklich beim Herausgeber nach."""
    from signal_system import scheine
    from signal_system.app_kanal import jetzt_genau
    from signal_system.bedienung import Bedienung
    from signal_system.bilder import Linie
    from signal_system.nachricht import Chart, Nachricht
    from signal_system.sofort import Sofort

    def chart(aktie: str, minuten: int = 5, anzahl: int = 100) -> Chart:
        s, name, kurs = next((a for a in AKTIEN if a[0] == aktie), (aktie, aktie, 200.0))
        linien = [Linie(round(kurs * 1.006, 2), "Long", "long"), Linie(round(kurs * 0.992, 2), "Short", "short")] if minuten == 5 else []
        return Chart(kerzen(kurs, minuten, anzahl, minuten=minuten), s, name, "$", linien, minuten=minuten)

    class System(Bedienung, Sofort):
        def __init__(self):
            self.app, self.cfg, self.log, self.namen = kanal, scheine_cfg(), lambda t: ausgeben("# " + t), {a[0]: a[1] for a in AKTIEN}
            self.cfg["live"]["schwerpunkt"] = {"symbole": ["NVDA"], "bis": "2099-12-31"}  # für alle im Fokus, bis es jemand abwählt
            self.zustand, self._handy, self._auswahl, self._scheine, self._ungespeichert, self._stand_zeit = {"statistik": [0, ""], "uszahlen": {}}, "", {}, {}, False, 0.0
            self._schein_sperren, self._gebucht = {}, {}
            self._kalender_ab, self._kalender_liegt, self.dazu, self.vergesslich = 0.0, (None, 0.0), [], False
            self._statistik_ab, self.gruende, self.gerechnet = 0.0, {}, 0  # siehe Befehle „grund“ und „statistik“
            self.us: list[tuple] = []  # siehe Befehl „uszahlen“
            self.ticker, self.speicher, self.nr, self.kurse = None, object(), 0, dict(KURSE)
            self.boersenstart, self.alle, self.vor = int(time.time()) - 7200, False, 0  # wann die Börse aufmacht und wie viel die Uhr vorgeht, siehe Befehle „boersenstart“ und „uhr“
            self.laune = 68  # siehe Befehl „stimmung“
            self.abend: list[tuple[str, str]] = []  # siehe Befehl „zahlen“
            self._app_pool, self._schein_pool = ThreadPoolExecutor(4), ThreadPoolExecutor(2)
            self.depot = SimpleNamespace(offen_fuer=lambda s: next((
                SimpleNamespace(richtung=t["r"], einstieg=t["e"], ko=t["ko"], stop=t["st"], ziel=t["z"], hebel=t["h"]) for t in stand()["p"] if t["s"] == s), None))
            if not echt:
                scheine.nachschlagen = lambda isin, jetzt: nachschlagen(self.kurse, isin, jetzt)

        def bericht(self):
            return None if self.vergesslich else {"signale": [{"symbol": s, "kurs": kurs, "atr": kurs * 0.02} for s, _, kurs in AKTIEN]}

        def _tagesbewegung(self, symbol, jetzt):
            return None if echt else (self.kurse[symbol], 0.004)  # zu echten Scheinen passen keine ausgedachten Kurse, die App bekommt den echten

        def stand_daten(self, jetzt):
            if daten:
                return daten["staende"][-1]
            self.nr += 1
            beginn, d, sp, seit = jetzt_genau() + self.vor, stand(self.nr), self.cfg["live"]["schwerpunkt"], time.time() + self.vor - self.boersenstart
            d |= {"ph": "offen" if seit >= 0 else "vor", "bz": [self.boersenstart + s for s in (0, 1800, 23400)], "sm": stimmung(self.laune)}
            if self.laune is None:
                d.pop("sm")
            if self.alle:
                d["w"] += [{"s": a["symbol"], "n": a["name"], "k": 200.0, "v": 0.0, "m": [200.0, 200.0]} for a in self.cfg["watchlist"] if a["symbol"] not in KURSE]
            for w in d["w"]:
                s, anfang = w["s"], KURSE.get(w["s"], 200.0)
                w["k"] = self.kurse.get(s, anfang)
                if seit < 1800:  # vor dem Start und in den ersten 30 Minuten: noch keine Auslöse-Kurse, v zählt seit gestern
                    w["v"] = round(w["k"] / anfang * (1 + VORHER[s]) - 1, 4)
                    for k in "lhrfz":
                        w.pop(k, None)
                if seit >= 120:
                    w["o"] = anfang
            if self.abend:  # nach Börsenschluss, das System hat gerade kein Signal offen
                d |= {"ph": "nach", "l": "US-Börse öffnet am Mo um 15:30", "p": [], "za": [[s, KURSE[s], u] for s, u in self.abend]}
                for w in d["w"]:
                    w["v"] = round(w["k"] / KURSE.get(w["s"], 200.0) - 1, 4)
            if uz := self._uszahlen_stand(jetzt):
                d["uz"] = uz
            return {"t": beginn, **d, "sp": sp["symbole"], "spb": sp["bis"], "dr": self._eigene_daten(jetzt)}

        def kalender(self, jetzt):
            return termine(jetzt.date(), self.dazu, self.us)

        def _kerzen(self, symbol, jetzt):
            """Vor den US-Zahlen steht jede Aktie genau auf ihrem Anfangskurs. So ist die Bewegung danach im Test bekannt."""
            zeiten = pd.date_range(end=pd.Timestamp(jetzt).floor("5min"), periods=12, freq="5min")
            return pd.DataFrame({"close": KURSE.get(symbol, 500.0)}, index=zeiten), {}

        def zahlen_spruenge(self, jetzt):
            return {} if self.vergesslich else SPRUENGE

        def _aktie_nachricht(self, symbol, jetzt, titel="+0,4 %"):
            return Nachricht(f"🔎 {symbol} {titel}{TEXT}", "antwort", symbol, chart(symbol), rahmen=[chart(symbol, m, 110) for m in (15, 60, 1440)],
                             daten={"wa": self.gruende[symbol]} if symbol in self.gruende else {})

        def _minuten_chart(self, symbol):
            return Nachricht(f"{symbol}: 1-Minuten-Kerzen", "antwort", symbol, chart(symbol, 1))

        def _sicher_senden(self, weg, n):
            weg(n)

        def _uebersicht(self, jetzt, titel):
            return next(m.liste for m in meldungen() if m.liste)

        def _chart(self, symbol, jetzt, **_):
            return None

        def jetzt_text(self, jetzt):
            return "📍 Stand jetzt 17:05" + TEXT

        def bilanz_text(self, jetzt, woche=False):
            return "🌙 Bilanz (Papierdepot)" + TEXT

        def news_ueberblick_text(self, jetzt):
            return "📰 Wichtigste Nachrichten" + TEXT

    return System()


TEXT = "\nKurs 141,71 $ (heute)\n🟢 Long über 142,55 $ · 🔴 Short unter 140,57 $\nFehlt noch: Ausbruch über 142,55 $"


def aufbauen(port: int = 0, echt: bool = False, daten: dict | None = None, vorspann: str = "", rechner: str = "", zertifikat: Path | None = None):
    """Baut die Seite und startet Server und System. Rückgabe: (Adresse, Code, Befehl ausführen, ntfy-Nachbau).
    vorspann: JavaScript, das vor der App läuft (nur im iPhone-Simulator: OHNE_BOERSE und der Selbstlauf).
    rechner, zertifikat: Die App läuft unter https://<rechner> wie im echten Betrieb (siehe tls_davor.py)."""
    code = "probe-" + secrets.token_urlsafe(18) if echt else CODE
    ordner = Path(tempfile.mkdtemp(prefix="app-test-"))
    os.environ["SIGNAL_ARBEITSORDNER"] = str(ordner)
    from app_bauen import bauen
    from ntfy_nachbau import Nachbau, server
    from relay_nachbau import Relay
    from signal_system import app_kanal, waechter
    from signal_system.config import lade_config
    from signal_system.nachricht import Chart, Nachricht
    from signal_system.notify import app_relays
    from signal_system.sofort import handelsphase

    seite = ordner / "seite"
    nachbau = Nachbau(str(seite))
    adresse = f"http://localhost:{server(nachbau, port).server_address[1]}"
    relay = None if echt else Relay()
    ntfy, relays = ("https://ntfy.sh", app_relays(lade_config())) if echt else (adresse, [relay.adresse])
    aussen = [ntfy, *relays]  # so erreicht die App die Server
    if rechner and echt:  # Chrome bekommt gesagt, dass es den Namen hier findet
        from tls_davor import davor
        ausgeben(f"TLS {davor(int(adresse.rsplit(':', 1)[1]), zertifikat)}")
        adresse = "https://" + rechner
    elif rechner:
        from tls_davor import davor
        aussen = [f"{'https' if a.startswith('http') else 'wss'}://{rechner}:{davor(int(a.rsplit(':', 1)[1]), zertifikat)}" for a in aussen]
        adresse = aussen[0]
    bauen(seite, code, aussen[0], aussen[1:])
    if vorspann:
        (seite / "vorspann.js").write_text(vorspann, encoding="utf-8")
        html = (seite / "index.html").read_text(encoding="utf-8")
        (seite / "index.html").write_text(html.replace("  <script src=\"speicher.js\"", "  <script src=\"vorspann.js\"></script>\n  <script src=\"speicher.js\""),
                                          encoding="utf-8")

    def push_senden(abo, inhalt, schluessel, **_):
        ausgeben("PUSH " + inhalt.decode())
        return 201, ""

    if not echt:
        app_kanal.push.push_senden = push_senden
    if os.environ.get("DAUERPROBE"):
        app_kanal.FRAGEN_JE_MINUTE = 100_000
    kanal = app_kanal.AppKanal(code, adresse + "/", ntfy, relays, log=lambda t: ausgeben("# " + t))
    kanal.starten()
    system = system_bauen(kanal, daten, echt)
    if not echt:
        (ordner / "data").mkdir(exist_ok=True)
        (ordner / "data" / "statistik.json").write_text(json.dumps(gezaehlt(int(time.time()) - 86400)), encoding="utf-8")
    verschickt, gefragt, verlieren = deque(maxlen=8), deque(maxlen=16), []  # für die Fehlersuche (Befehl „lage“) und zum Üben eines Ausfalls
    # Dauerprobe mit Ausfällen: Nie gehen zwei Stände hintereinander verloren, und jeder Tipp höchstens einmal
    ausfaelle, stand_weg, tipp_weg = os.environ.get("DAUERPROBE") == "ausfaelle", [False], set()

    def stand_schicken(d: dict, weg=kanal.stand) -> bool:
        stand_weg[0] = ausfaelle and not stand_weg[0] and random.random() < 0.5
        if stand_weg[0] or verlieren and any(x["s"] == verlieren[0] for x in d.get("dr", [])):
            verlieren.clear()
            kanal.gerade_geoeffnet = False  # das System glaubt, er ist angekommen
            verschickt.append(f"{time.time() % 1000:.2f} unterwegs verloren")
            return True
        ok = weg(d)
        verschickt.append(f"{time.time() % 1000:.2f} {[x['an'] + ' ' + x['s'] for x in d.get('dr', [])]} {'' if ok else 'NICHT ANGEKOMMEN'}")
        return ok

    def kommt_an(f: dict) -> bool:
        tipp = (f["von"], f.get("t") or f["arg"])
        weg = ausfaelle and f["name"] in ("kauf", "tipp", "schein") and tipp not in tipp_weg and random.random() < 0.4
        if weg:
            tipp_weg.add(tipp)
        elif f["name"] == "schein":
            tipp_weg.discard(tipp)  # dieselbe ISIN kommt noch oft
        gefragt.append(f"{time.time() % 1000:.2f} {f['von'][:6]} {f['name']} {f['arg']}{' unterwegs verloren' if weg else ''}")
        return not weg

    def fragen_lesen(lesen=kanal.fragen) -> list[dict]:
        return [f for f in lesen() if kommt_an(f)]

    kanal.stand, kanal.fragen = stand_schicken, fragen_lesen

    def jetzt() -> datetime:
        return datetime.now(ZoneInfo("Europe/Berlin")) + timedelta(seconds=system.vor)

    def senden_stand():
        kanal.stand(system.stand_daten(jetzt()))

    if daten:
        versatz = int(time.time()) - daten["meldungen"][-1]["t"]
        for m in daten["meldungen"]:
            kanal.verlauf([{**m, "t": m["t"] + versatz}], m["i"])
        for s in daten["staende"]:
            s["t"] += versatz
        staende = [s for s in daten["staende"] if s["ph"] == "offen"]
        letzter = next((s for s in reversed(staende) if s["p"]), staende[-1])
        if not letzter["p"]:  # damit im Bild auch ein offener Trade zu sehen ist
            k = next(w for w in letzter["w"] if w["s"] == "AVGO")["k"]
            letzter["p"] = [{**stand()["p"][0], "k": k, "e": k * 1.0028, "st": k * 1.0095, "z": k * 0.9961, "ko": k * 1.0161, "p": 0.196}]
        letzter.pop("t")  # gilt ab jetzt als frisch
        daten["staende"] = [letzter]
    else:
        for n in meldungen():
            kanal.verlauf([n.fuer_app()], n.id)
    senden_stand()

    def fragen():
        fokus = "{}"
        while True:
            kanal.weckruf.wait(1)
            if kanal.gerade_geoeffnet:
                senden_stand()
            system._app_fragen(jetzt())
            if not system._kalender_liegt[0]:  # nicht erst in einer Minute noch einmal
                system._kalender_ab = 0.0
            system._app_kalender(jetzt())
            system._app_statistik(jetzt())
            neu = json.dumps({handy: sp["symbole"] if sp else [] for handy, sp in system._auswahl.items()})
            if neu != fokus:
                fokus = neu
                ausgeben("FOKUS " + neu)

    threading.Thread(target=fragen, daemon=True).start()

    def befehl(wort: str) -> None:
        if wort == "neu":
            n = next(m for m in meldungen() if m.art == "news")
            n.text, n.art, n.zeit = "⚡ Nvidia −1,2 % in 4 Minuten\nKurs 140,10 $ · heute −1,9 %\n📰 Kurz davor gemeldet: Testmeldung", "alarm", datetime.now(timezone.utc)
            t = time.time()
            ausgeben(f"GESENDET {kanal.senden(n)} {n.id} {t:.3f} {time.time() - t:.2f}")
        elif wort == "alle":
            for n in meldungen():
                n.zeit = datetime.now(timezone.utc)
                ausgeben(f"GESENDET {kanal.senden(n)} {n.text.splitlines()[0]}")
                time.sleep(3)
        elif wort == "woche":
            kanal.senden(wochenvorschau(jetzt()))
        elif wort == "trump":
            d = kerzen(141.71, 6)
            kanal.senden(Nachricht("🇺🇸 Zoll von 100 % auf Chips angekündigt – eher schlecht 📉\n„Testmeldung: We will be putting a tariff of 100% on semiconductors“\nDonald Trump auf Truth Social, vor 1 Min\n"
                                   "Nasdaq −0,4 % seit dem Beitrag\nTrifft vor allem: Nvidia, Broadcom\n📊 Nach seinen letzten 20 Beiträgen über neue Zölle und "
                                   "Handelsstreit ist der Nasdaq 100 bis US-Börsenschluss 14-mal gefallen. Normal wären 9.\n⚠️ Gegen deine offenen Signale: Meta Long", "trump", "", Chart(d, "QQQ", "Nasdaq-ETF", "$"), link="https://example.com/beitrag", dringend=True))
        elif wort.startswith("wache"):  # nachts oder am Wochenende: „wache“ = aus der Presse, „wache trump“ = ein Beitrag von ihm, „wache nasdaq“ = der Future fällt
            wieder = "\nKaufen und verkaufen kannst du wieder am Montag ab 8 Uhr, die US-Börse öffnet um 15:30 Uhr."
            texte = {"wache": "🌍 Markt: Zölle – eher schlecht 📉\n„Testmeldung: US to raise tariffs on Chinese goods to 100%“\nReuters und CNBC, vor 12 Min",
                     "wache trump": "🇺🇸 Trump kündigt Zölle an: 50 % auf die EU – eher schlecht 📉\n„Testmeldung: a straight 50% Tariff on the European Union“\nDonald Trump auf Truth Social, vor 9 Min",
                     "wache nasdaq": "📉 Nasdaq-Future −3,1 % seit Börsenschluss\nEr läuft auch nachts und zeigt, wo die US-Börse gerade öffnen würde."}
            kanal.senden(Nachricht(texte[wort] + wieder, "wache", link="" if "nasdaq" in wort else "https://example.com/wache"))
        elif wort == "stand":
            senden_stand()
        elif wort.startswith("boersenstart "):  # „boersenstart 600“ = in zehn Minuten macht die Börse auf, „boersenstart -60 alle“ = seit einer Minute offen, mit allen Aktien
            system.boersenstart, system.alle = int(time.time()) + system.vor + int(wort.split()[1]), wort.endswith("alle")
            senden_stand()
        elif wort.startswith("uhr "):  # „uhr 3600“: Beim System ist es eine Stunde später, das Handy im Test stellt seine Uhr selbst genauso vor
            system.vor = int(wort.split()[1])
            senden_stand()
        elif wort.startswith("stimmung "):  # „stimmung 12“ = große Angst, „stimmung weg“ = ein System, das davon noch nichts weiß
            system.laune = int(wort[9:]) if wort[9:].isdigit() else None
            senden_stand()
        elif wort.startswith("zahlen "):  # „zahlen DIS ?“ = heute Abend kommen die von Disney, „zahlen DIS gut META ?“ = die sind schon da, „DIS da“ = nur am Kurs zu sehen, „zahlen weg“
            teile = [] if wort.endswith("weg") else wort.split()[1:]
            system.abend = [(s, "" if u == "da" else u) for s, u in zip(teile[::2], teile[1::2])]
            senden_stand()
        elif wort.startswith("uszahlen "):  # „uszahlen 60“ = zur vollen Minute danach kommen Zahlen, „uszahlen 60 jobs“ = die vom Arbeitsmarkt, „uszahlen vorab“ = die Meldung
            # davor, „uszahlen jetzt“ = sie sind raus, „uszahlen da <Schlagzeile>“ = und das kam heraus, „uszahlen weg“
            from signal_system import konjunktur
            _, was, *rest = wort.split(" ", 2)
            if was.lstrip("-").isdigit() or was == "weg":
                zeit = was != "weg" and pd.Timestamp(jetzt() + timedelta(seconds=int(was))).ceil("min").to_pydatetime()
                system.us = [] if not zeit else [(zeit, "USA: Arbeitsmarktbericht", "Prognose 180 Tsd., zuletzt 172 Tsd.", "Non-Farm Employment Change")] if rest else [
                    (zeit, "USA: Kerninflation (PCE)", "Prognose 0,2 %, zuletzt 0,3 %", "Core PCE Price Index m/m"), (zeit, "USA: Bruttoinlandsprodukt", "Prognose 3,2 %, zuletzt 3,8 %", "Advance GDP q/q")]
                system.zustand["uszahlen"], system._kalender_ab = {}, 0.0
                senden_stand()
            elif was == "vorab":
                kanal.senden(Nachricht("⏰ In 15 Min: 2 wichtige US-Zahlen\n• Kerninflation (PCE) zum Vormonat: Prognose 0,2 %, zuletzt 0,3 %", "info", daten={"uz": int(system.us[0][0].timestamp())}))
            else:
                zahlen = konjunktur.lesen(rest[0], system._prognosen(jetzt())) if rest else []
                if was == "jetzt":
                    system._uszahlen(jetzt())
                else:
                    system._uszahlen_da(jetzt(), jetzt(), "" if zahlen else rest[0], zahlen)
                senden_stand()
        elif wort.startswith("grund "):  # „grund NVDA {"g": -0.021, …}“: Das kommt mit der nächsten Antwort zu dieser Aktie (Aufbau: signal_system/warum.py)
            _, s, inhalt = wort.split(" ", 2)
            system.gruende[s] = json.loads(inhalt)
        elif wort in ("statistik neu", "statistik ohne uhr"):  # eine neue Rechnung, beim zweiten Mal hatte Yahoo keine 5-Minuten-Kerzen
            system.gerechnet = max(int(time.time()), system.gerechnet + 1)  # Die App nimmt nur neuere, auch bei zwei Befehlen in derselben Sekunde
            (ordner / "data" / "statistik.json").write_text(json.dumps(gezaehlt(system.gerechnet, uhren=wort.endswith("neu"))), encoding="utf-8")
            system._statistik_ab = 0.0
        elif wort == "vorab":  # die Meldung 15 Minuten vorher
            bz = system.stand_daten(jetzt())["bz"]
            kanal.senden(Nachricht("🇺🇸 Um 15:30 startet die US-Börse: Nvidia +2,1 % · Meta −2,4 %\nNasdaq-Future −0,3 %\n🌅 Vorbörslich: Nvidia +2,1 %, Meta −2,4 %, Broadcom +1,3 %\n"
                                   "⏱ 15:30–16:00: keine neuen Einstiege", "start", daten={"bz": bz}))
        elif wort.startswith("verlieren "):  # der nächste Stand mit einem eigenen Kauf dieser Aktie kommt nirgends an
            verlieren.append(wort.split()[1])
        elif wort == "alles vergessen":  # wie nach einem Neustart ohne Gemerktes: Im nächsten Kalender fehlen die Sprünge
            system.vergesslich = True
        elif wort.startswith("termin "):
            system.dazu.append(wort.split()[1])
            system._kalender_ab = 0.0
        elif wort == "abreissen":  # alle Leitungen der App brechen ab, sie muss sich neu verbinden
            nachbau.abreissen()
            relay.abreissen()
        elif wort in ("github trödelt", "github geht"):  # die Einstellungen der App kommen erst nach 8 Sekunden
            nachbau.troedelt = {"konfig.json"} if wort == "github trödelt" else set()
            nachbau.fehlt = set()
        elif wort == "github fehlt":
            nachbau.fehlt = {"konfig.json"}
        elif wort in ("niemand da", "wieder da"):  # wie am Wochenende: Vom System kommt nichts
            nachbau.still = relay.still = wort == "niemand da"
        elif wort == "verstummen":  # wie „abreissen“, nur dass die App davon nichts merkt
            relay.verstummen()
        elif wort.startswith("version "):  # als wäre die App neu veröffentlicht: dieselbe App unter anderer Nummer, mit einem Merkmal zum Nachsehen
            nummer, teil, blatt = wort.split()[1], seite / "sw.js", seite / "stil.css"
            blatt.write_text(blatt.read_text(encoding="utf-8") + f"\n:root {{ --version: {nummer}; }}\n", encoding="utf-8")
            teil.write_text(re.sub(r'(VERSION = )"[^"]*"', rf'\1"{nummer}"', teil.read_text(encoding="utf-8")), encoding="utf-8")
        elif wort in ("ntfy voll", "ntfy geht"):  # wie am 23.12.2026: Das Tageslimit ist verbraucht
            nachbau.voll = wort == "ntfy voll"
            app_kanal.notify.KONTINGENT.leer = False
        elif wort == "lage":  # was ist beim System angekommen, was hat es geschickt?
            zuletzt = sorted((e["created_at"] % 1000, e["tags"][0][1][:12]) for e in list(relay.eintraege.values()))[-6:] if relay else []
            ueber_ntfy = [n["topic"] == kanal.s.thema_stand for n in nachbau.nachrichten if n["topic"] in (kanal.s.thema_stand, kanal.s.thema_daten)]
            ausgeben("LAGE " + json.dumps({"jetzt": round(time.time() % 1000, 2), "extra": relay.extra if relay else 0, "ntfy": {"stand": sum(ueber_ntfy), "daten": len(ueber_ntfy) - sum(ueber_ntfy)}, "gefragt": list(gefragt), "staende": list(verschickt), "relay": zuletzt,
                                           "abgelehnt": relay.abgelehnt[-3:] if relay else [], "kaeufe": {h[:6]: list(x) for h, x in system.zustand.get("drin_app", {}).items()}}, ensure_ascii=False))
        elif wort.startswith("hoch "):  # Gewinn-Wächter: „hoch NVDA 145“ = bester Kurs seit dem Kauf, „hoch NVDA 145 geklingelt“ = dazu hat er schon geklingelt
            for drin in system.zustand.get("drin_app", {}).values():
                if d := drin.get(wort.split()[1]):
                    d["hoch"] = float(wort.split()[2])
                    if wort.endswith("geklingelt"):
                        waechter.abhaken(d)
            senden_stand()
        elif wort == "stufen":  # was die Handys zum Gewinn-Wächter eingestellt haben
            ausgeben("STUFEN " + json.dumps({h[:6]: kanal.waechter(h) for h in {**kanal.abos, **kanal._ohne_push}}))
        elif wort == "handel":  # wird in New York gerade gehandelt? „vor“, „offen“, „nach“ oder „zu“
            ausgeben("HANDEL " + handelsphase(jetzt()))
        elif wort.startswith("kurs "):  # derselbe Kurs, den die Seite im Test von „Yahoo“ bekommt
            system.kurse[wort.split()[1]] = float(wort.split()[2])
            senden_stand()
        elif wort == "getrennt":  # wie _marktupdate im echten System: für alle ohne eigenen Fokus dasselbe, die anderen bekommen ihre eigene Fassung
            kanal.senden(Nachricht("📈 Marktupdate 18:00\nFür alle", "markt", ohne=frozenset(system._auswahl)))
            for handy in system._auswahl:
                kanal.nur_an(handy, Nachricht("📈 Marktupdate 18:00\n⭐ Mit deinem Fokus", "markt"))
        elif wort == "feierabend":
            kanal.stand({**system.stand_daten(jetzt()), "aus": 1})
        elif wort == "wochenende":  # wie am Samstag: Das System schläft seit dem Abend davor, weiter geht es am nächsten Montag. Zu jeder Aktie liegt das Letzte im Verlauf
            heute = jetzt().replace(hour=15, minute=30, second=0, microsecond=0)
            von, davor = heute + timedelta(days=7 - heute.weekday()), heute - timedelta(days={6: 2, 0: 3}.get(heute.weekday(), 1))
            st = system.stand_daten(jetzt())
            for w in st["w"]:
                sprung = round(w["v"] * 0.6, 4)
                system.gruende.setdefault(w["s"], {"g": w["v"], "t0": int(davor.timestamp()) - 63000, "n": 0, "m": -0.0148, "e": [sprung, round((1 + w["v"]) / (1 + sprung) - 1, 4), int(davor.timestamp())]})
                n = replace(system._aktie_nachricht(w["s"], jetzt(), ""), zeit=datetime.now(timezone.utc) - timedelta(hours=2))
                kanal.verlauf([{**n.fuer_app(), "fr": "aktie"}], n.id)
            kanal.stand({**st, "aus": 1, "ph": "zu", "p": [], "te": [], "l": "US-Börse öffnet am Mo um 15:30", "bz": [int((von + timedelta(minutes=m)).timestamp()) for m in (0, 30, 390)]})
        elif wort == "nacht":  # zum Feierabend legt das System zu jeder Aktie Stand und Charts in den Verlauf
            n = replace(system._aktie_nachricht("META", jetzt(), "+1,3 %"), zeit=datetime.now(timezone.utc) - timedelta(hours=2))
            kanal.verlauf([{**n.fuer_app(), "fr": "aktie"}], n.id)

    return adresse + "/", code, befehl, nachbau


def main() -> None:
    port, echt = int(sys.argv[1]) if len(sys.argv) > 1 else 0, "--echt" in sys.argv
    datei = next((a for a in sys.argv[2:] if not a.startswith("--")), "")
    daten = json.loads(Path(datei).read_text(encoding="utf-8")) if datei and not echt else None
    rechner = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--https=")), "")
    zertifikat = None
    if rechner:
        from tls_davor import zertifikate
        zertifikat = zertifikate(rechner, Path(tempfile.mkdtemp(prefix="app-tls-")))[1]
        ausgeben(f"ZERTIFIKAT {zertifikat}")
    adresse, code, befehl, _ = aufbauen(port, echt, daten, rechner=rechner, zertifikat=zertifikat)
    ausgeben(f"BEREIT {adresse} {code}")
    for zeile in sys.stdin:
        if zeile.strip() == "ende":
            break
        befehl(zeile.strip())


if __name__ == "__main__":
    main()
