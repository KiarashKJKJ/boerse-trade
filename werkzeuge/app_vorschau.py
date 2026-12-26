"""Baut eine Vorschau der App zum Anklicken: dieselbe Oberfläche, aber mit ausgedachten Kursen und Meldungen, ohne Internet und ohne Code.

    python werkzeuge/app_vorschau.py _vorschau

Ersetzt werden nur drei Bausteine (werkzeuge/vorschau/): der Kanal zum System, der Kurs-Strom und der Speicher auf dem Handy.
Der Chart von TradingView fällt weg, weil er Internet braucht.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from signal_system.app_kalender import ERKLAERT  # noqa: E402
from signal_system.bilder import Linie, Marke  # noqa: E402
from signal_system.config import lade_config  # noqa: E402
from signal_system.nachricht import Chart, Nachricht  # noqa: E402

ENDE = datetime(2026, 12, 22, 18, 40, tzinfo=timezone.utc)  # die Vorschau verschiebt alles auf den Tag, an dem sie geöffnet wird
MINUTE = int(ENDE.timestamp()) // 60
BESCHREIBUNG = ("Vorschau einer Handy-App für Börsen-Signale zum Anklicken. Kurse, Meldungen und Trades darin sind ausgedacht. Man sieht Signale mit Kerzen-Chart, "
                "nimmt Aktien mit dem Stern in den Fokus und trägt einen eigenen Kauf mit ISIN und Einsatz ein. Dunkle, schlichte Oberfläche wie eine iPhone-App.")
# Kürzel, Name, Kurs, Tagesänderung, Richtung und was noch fehlt, Beispiel-Schlagzeile
AKTIEN = [
    ("NVDA", "Nvidia", 141.70, 0.0142, "LONG", "fehlt noch: Ausbruch über 142,40 $", "Beispiel: Großer Kunde bestellt mehr KI-Chips"),
    ("GOOGL", "Alphabet", 289.40, 0.0087, "", "", "Beispiel: Neues KI-Modell vorgestellt"),
    ("AMD", "AMD", 212.30, -0.0231, "SHORT", "fehlt noch: mehr Volumen", "Beispiel: Analyst senkt das Kursziel"),
    ("META", "Meta", 641.10, 0.0112, "", "", "Beispiel: Werbeumsatz wächst schneller"),
    ("TSLA", "Tesla", 388.40, -0.0064, "", "", "Beispiel: Absatz in Europa steigt"),
    ("AAPL", "Apple", 342.90, 0.0021, "LONG", "fehlt noch: Ausbruch über 343,60 $; mehr Volumen", "Beispiel: Neues iPhone gefragt"),
    ("MSFT", "Microsoft", 497.80, 0.0035, "", "", "Beispiel: Cloud-Vertrag verlängert"),
    ("AMZN", "Amazon", 271.90, 0.0068, "", "", "Beispiel: Rekord im Weihnachtsgeschäft"),
    ("AVGO", "Broadcom", 349.10, -0.0118, "SHORT", "fehlt noch: Ausbruch unter 347,90 $", "Beispiel: Zulieferer mit schwachen Zahlen"),
    ("DIS", "Walt Disney", 131.90, 0.0044, "", "", "Beispiel: Kinostart besser als erwartet"),
]
KURS = {a[0]: a[2] for a in AKTIEN}
NAME = {a[0]: a[1] for a in AKTIEN}
HEBEL = {"NVDA": 50, "GOOGL": 75, "AMD": 50, "META": 75, "TSLA": 50, "AAPL": 100, "MSFT": 100, "AMZN": 75, "AVGO": 50, "DIS": 100}
INDIZES = [["S&P 500", 0.0048, "^GSPC", 6803.1], ["Nasdaq", 0.0079, "^IXIC", 23001.5]]
QUARTALE = ["2025-02-26", "2025-05-28", "2025-08-27", "2025-11-19", "2026-02-25", "2026-05-27", "2026-08-26", "2026-11-18"]


def spruenge() -> dict[str, list]:
    """Ausgedachte Sprünge nach den letzten Quartalszahlen, Zeilen wie in signal_system/spruenge.py."""
    zufall, res = np.random.default_rng(12), {}
    for s in KURS:
        res[s] = []
        for tag in QUARTALE:
            auf, weiter, (runter, rauf) = zufall.normal(0, 45), zufall.normal(0, 18), np.abs(zufall.normal(0, 14, 2))
            res[s].append([tag, "n", *(round(float(x)) for x in (auf, min(auf, auf + weiter) - runter, max(auf, auf + weiter) + rauf, auf + weiter))])
    return res


def termine() -> list[tuple[int, dict]]:
    """Ausgedachte Termine für den Kalender: an welchem Werktag ab heute, und was dann ist."""
    wirtschaft = [(0, "20:00", "Fed-Protokoll", ""), (1, "14:30", "Erstanträge Arbeitslosenhilfe", "Prognose 220 Tsd., zuletzt 214 Tsd."), (5, "14:30", "Arbeitsmarktbericht", ""),
                  (9, "14:30", "Inflationsdaten (CPI)", ""), (17, "20:00", "Fed-Zinsentscheid", ""), (18, "14:30", "Kerninflation (PCE)", ""), (26, "14:30", "Arbeitsmarktbericht", ""),
                  (31, "14:30", "Inflationsdaten (CPI)", ""), (40, "14:30", "Kerninflation (PCE)", ""), (52, "20:00", "Fed-Zinsentscheid", "")]
    zahlen = [(2, "NVDA", "nach Börsenschluss"), (14, "TSLA", "nach Börsenschluss"), (15, "MSFT", ""), (15, "META", ""), (18, "AAPL", ""), (18, "AMZN", ""), (22, "GOOGL", ""), (23, "AMD", ""),
              (29, "DIS", ""), (46, "AVGO", "")]
    zeilen = [(tag, {"u": um, "a": "w", "n": n, "z": z, "x": next(text for anfang, text in ERKLAERT if n.startswith(anfang))}) for tag, um, n, z in wirtschaft]
    zeilen += [(tag, {"a": "z", "n": NAME[s], "s": s, "z": z, "v": int(not z)}) for tag, s, z in zahlen]
    zeilen.append((12, {"a": "b", "n": "US-Börse geschlossen", "z": "Beispiel für einen Feiertag", "x": "An diesem Tag kommen keine Kaufsignale. Trade Republic hat normalerweise offen."}))
    return sorted(zeilen, key=lambda z: (z[0], "bwz".index(z[1]["a"])))


def euro(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " $"


def zeiten(anzahl: int, minuten: int) -> pd.DatetimeIndex:
    """Wann die Kerzen beginnen: die kurzen ohne Lücke, die längeren nur zu den Handelszeiten in New York."""
    if minuten <= 5:
        return pd.date_range(end=ENDE, periods=anzahl, freq=f"{minuten}min")
    ende = pd.Timestamp(ENDE).tz_convert("America/New_York")
    if minuten >= 1440:
        return pd.bdate_range(end=ende.normalize(), periods=anzahl)
    alle = pd.date_range(end=ende.floor("30min"), periods=anzahl * 8, freq=f"{minuten}min")
    uhr = alle.hour * 60 + alle.minute
    return alle[(uhr >= 570) & (uhr < 960) & (alle.dayofweek < 5)][-anzahl:]


def kerzen(kurs: float, tag: float, saat: int, anzahl: int = 72, schub: float = 0.0, minuten: int = 5, durch: dict | None = None) -> pd.DataFrame:
    """Ausgedachte Kerzen, die beim angegebenen Kurs enden. schub: Bewegung in den letzten Kerzen. durch: {vor so vielen Kerzen: Kurs}"""
    zufall = np.random.default_rng(saat)
    weg = np.linspace(-tag, 0, anzahl) + np.r_[np.zeros(anzahl - 6), np.linspace(-schub, 0, 6)]
    wild = {1: 0.5, 5: 1.0, 15: 1.7, 60: 3.2, 1440: 9.0}[minuten]  # längere Kerzen schwanken stärker
    zappeln = np.cumsum(zufall.normal(0, 0.0011 * wild, anzahl))
    schluss = kurs * np.exp(weg + (zappeln - np.linspace(zappeln[0], zappeln[-1], anzahl)) * 1.2)
    if durch:  # so verschieben, dass der Verlauf durch diese Kurse geht
        orte = {0: 1.0, **{anzahl - 1 - vor: ziel / schluss[anzahl - 1 - vor] for vor, ziel in durch.items()}, anzahl - 1: 1.0}
        schluss = schluss * np.interp(np.arange(anzahl), sorted(orte), [orte[i] for i in sorted(orte)])
    auf = np.r_[schluss[0] * (1 - tag / anzahl), schluss[:-1]]
    weit = np.abs(zufall.normal(0, 0.0007 * wild, (2, anzahl)))
    menge = zufall.integers(1500, 7000, anzahl).astype(float)
    menge[-6:] *= 1.8 if schub else 1.0
    return pd.DataFrame({"open": auf, "high": np.maximum(auf, schluss) * (1 + weit[0]), "low": np.minimum(auf, schluss) * (1 - weit[1]), "close": schluss,
                         "volume": menge}, index=zeiten(anzahl, minuten))


def rahmen(s: str, kurs: float, minuten: int, tag: float, saat: int, durch: dict | None = None) -> dict:
    """Derselbe Kurs mit anders langen Kerzen, für den großen Chart."""
    return Chart(kerzen(kurs, tag, saat, 100, minuten=minuten, durch=durch), s, NAME[s], minuten=minuten).kompakt(100)


def chart(s: str, kurs: float | None = None, tag: float = 0.01, saat: int = 1, schub: float = 0.0, linien=(), marken=()) -> Chart:
    return Chart(kerzen(kurs or KURS[s], tag, saat, schub=schub), s, NAME[s], "$", list(linien), [Marke(ENDE - timedelta(minutes=m), n, p) for m, n, p in marken])


def meldung(kennung: str, vor: int, text: str, art: str, s: str = "", bild: Chart | None = None, liste=None) -> dict:
    d = Nachricht(text, art, s, bild, liste=liste, zeit=ENDE).fuer_app()
    return {**{k: v for k, v in d.items() if k != "t"}, "i": kennung, "vor": vor}


def kaufsignal() -> tuple[dict, dict]:
    """Ein offenes Long-Signal zu Alphabet samt Meldung (Marken wie im echten System: Ziel und Stop bei der Hälfte des Einsatzes)."""
    e, h = 288.60, 75
    st, z, ko = e * (1 - 0.5 / h), e * (1 + 0.5 / h), e * (1 - 1 / h)
    text = (f"🟢 JETZT LONG KAUFEN: Alphabet (GOOGL)\n50 € · Long · ca. {h}x · KO höchstens {euro(ko)}\n🛑 Stop {euro(st)} · 🎯 Ziel {euro(z)}\n\nIn Trade Republic:\n"
            f"1. Alphabet → Derivate → Knock-out → Long\n2. KO-Schwelle zwischen {euro(ko - 1.9)} und {euro(ko)} (Hebel 50–75x) – das mit dem kleinsten Spread\n"
            "3. Für 50 € kaufen\n4. Sofort Stop-Loss-Order bei der Hälfte deines Kaufpreises (−25 €)\n\n"
            f"Warum: Ausbruch über {euro(288.10)} · Trend aufwärts · mehr Volumen\n⚠️ Der Knock-out liegt nur 1,3 % entfernt: Die 50 € können in Minuten ganz weg sein.")
    bild = chart("GOOGL", e, 0.006, 21, 0.003, [Linie(e, "Kauf", "kauf"), Linie(z, "Ziel", "ziel"), Linie(st, "Stop", "stop"), Linie(ko, "KO", "ko")], [(0, "Kauf", e)])
    return ({"s": "GOOGL", "n": "Alphabet", "r": "LONG", "e": e, "st": round(st, 2), "z": round(z, 2), "ko": round(ko, 2), "h": h, "vor": 1080},
            meldung("kauf", 1080, text, "kauf", "GOOGL", bild))


def daten() -> dict:
    offen, kauf = kaufsignal()
    aktien = []
    for i, (s, n, k, v, r, f, schlagzeile) in enumerate(AKTIEN):
        c = chart(s, k, v, 40 + i, linien=[Linie(k * 1.005, "Long", "long"), Linie(k * 0.992, "Short", "short")])
        aktien.append({"s": s, "n": n, "k": k, "v": v, "m": [round(float(x), 2) for x in c.kerzen["close"].iloc[-60::3]], "l": round(k * 1.005, 2), "h": round(k * 0.992, 2),
                       "x": HEBEL[s], "c": c.kompakt(), "c1": rahmen(s, k, 1, v / 6, 60 + i, {17: offen["e"], 27: offen["e"] * 0.9985} if s == offen["s"] else None), "schlagzeile": schlagzeile,
                       "cc": [rahmen(s, k, m, t, 70 + i * 3 + j) for j, (m, t) in enumerate(((15, v * 2), (60, v * 3), (1440, 0.06 + v)))], **({"r": r, "f": f, "z": f.count(";") + 1} if f else {})})
    alle = [(n, v) for _, n, _, v, *_ in AKTIEN]
    kacheln = lambda titel: (titel, "19:00 Uhr", sorted(alle, key=lambda x: -x[1]), [(i[0], i[1]) for i in INDIZES])  # noqa: E731
    meldungen = [
        meldung("news", 260, "📰 Nvidia: Auftrag oder Partnerschaft – eher gut 📈\n„Beispiel: Großer Kunde bestellt mehr KI-Chips“\nBeispiel-Quelle, vor 1 Min\n"
                "Kurs 141,20 $ · seit der Meldung +0,4 %", "news", "NVDA", chart("NVDA", 141.20, 0.011, 31, 0.004, marken=[(10, "Nachricht", None)])),
        kauf,
        meldung("markt", 2400, "📈 Marktupdate 19:00\nS&P 500 +0,5 % · Nasdaq +0,8 %\n⭐ Dein Fokus: Nvidia +1,3 % · Alphabet +0,6 %\n📰 Warum: Nvidia – Auftrag oder Partnerschaft",
                "markt", liste=kacheln("Alle Aktien")),
        meldung("alarm", 5400, "⚡ AMD −1,3 % in 4 Minuten\nKurs 213,10 $ · heute −1,9 %\n📰 Kurz davor gemeldet: „Beispiel: Analyst senkt das Kursziel“", "alarm", "AMD",
                chart("AMD", 213.10, -0.006, 33, -0.013)),
        meldung("verkauf", 7300, "🎯 JETZT LONG VERKAUFEN (Ziel erreicht): Meta\nKurs 640,20 $ · Einstieg 636,10 $ um 16:48\nPapierdepot: +48 % auf den Einsatz = +24 €\n"
                "👉 Falls du beim Signal um 16:48 eingestiegen bist: JETZT in Trade Republic verkaufen.", "verkauf", "META",
                chart("META", 640.20, 0.012, 34, 0.002, [Linie(636.10, "Kauf", "kauf"), Linie(640.20, "Ziel", "ziel")], [(50, "Kauf", 636.10), (0, "Verkauf", 640.20)])),
        meldung("start", 14900, "🔔 US-Börsen sind offen: Nvidia\n🟢 Nvidia eröffnet bei 140,10 $ (+0,3 % zu gestern), jetzt 140,45 $\nKaufsignale frühestens ab 16:00.", "start", "NVDA",
                chart("NVDA", 140.45, 0.004, 35, 0.002)),
        meldung("bericht", 42900, "📊 Börsen-Signale heute\n🟢 Nvidia, Alphabet und Meta: eher Long\n🔴 AMD und Broadcom: eher Short\n\n📅 Termine:\n• 16:00 USA: Verbrauchervertrauen\n"
                "• 20:00 USA: Protokoll der Notenbank", "bericht"),
        meldung("bilanz", 79200, "🌙 Bilanz (Papierdepot)\nHeute 3 Trades: +22 €, −28 €, −26 €\n• Broadcom Short: Ziel erreicht\n• Tesla Long: Stop erreicht\n• Apple Long: Stop erreicht", "bericht"),
    ]
    antwort = lambda text, liste=None: {k: v for k, v in meldung("", 0, text, "antwort", liste=liste).items() if k in ("h", "x", "b")}  # noqa: E731
    return {
        "minute": MINUTE, "aktien": aktien, "indizes": INDIZES, "fokus": ["NVDA", "GOOGL"], "offen": [offen], "meldungen": meldungen, "termine": termine(),
        "spruenge": spruenge(), "isin": {a["symbol"]: a["isin"] for a in lade_config(WURZEL / "config.yaml")["watchlist"] if a["symbol"] in KURS}, "ueblich": {s: round(1 / h + 0.006, 3) for s, h in HEBEL.items()},
        # Der Tacho wie in signal_system/stimmung.py: Wert, Ränge und Werte der fünf Anzeiger, Aktien über ihrem Durchschnitt, die letzten 60 Tage
        "stimmung": [63, [77, 58, 51, 63, 66], [19.8, 3.0, 68.8, 1.7, 0.4], [10, 16], np.interp(range(60), [0, 6, 13, 19, 27, 34, 41, 47, 53, 59], [44, 52, 31, 37, 26, 49, 58, 74, 55, 63]).round().tolist()],
        "stand": {"l": "US-Börse offen bis 22:00", "ph": "offen", "e": [["Meta", "LONG", 24.0, "ziel"], ["Tesla", "SHORT", -27.0, "stop"]],
                  "te": [["20:00", "USA: Protokoll der Notenbank"]], "g": [82, 0.32, -13.0, 9], "rb": [716, 2493, 0.48, -3.16], "pa": False, "li": True},
        "spaeter": meldung("spaeter", 0, "⚡ Nvidia +1,1 % in 3 Minuten\nKurs 141,70 $ · heute +1,4 %\n📰 Kurz davor gemeldet: „Beispiel: Großer Kunde bestellt mehr KI-Chips“", "alarm", "NVDA",
                           chart("NVDA", 141.70, 0.006, 36, 0.011)),
        "antworten": {
            "jetzt": antwort("📍 Stand jetzt {uhr}\n🛒 Gerade kein neues Kaufsignal. Sobald es so weit ist, kommt sofort „🟢 JETZT …“.\n\n🎯 Kandidaten:\n"
                             "🟢 Nvidia Long · 50 € · ca. 50x · fehlt noch: Ausbruch über 142,40 $\n🔴 AMD Short · 50 € · ca. 50x · fehlt noch: mehr Volumen", kacheln("Stand jetzt")),
            "news": antwort("📰 Wichtigste Nachrichten der letzten 12 Stunden\n📈 Nvidia: Beispiel: Großer Kunde bestellt mehr KI-Chips\n📉 AMD: Beispiel: Analyst senkt das Kursziel\n"
                            "📈 Tesla: Beispiel: Absatz in Europa steigt"),
            "bilanz": antwort("🌙 Bilanz (Papierdepot)\nHeute 2 Trades: +24 €, −27 €\nDiese Woche: 5 Trades, 2 im Plus, −35 €"),
            "test": antwort("🔔 Test: So kommen deine Meldungen an.\nTippe drauf, dann öffnet sich die App."),
        },
    }


def bauen(ziel: Path) -> None:
    shutil.copytree(WURZEL / "app", ziel, dirs_exist_ok=True, ignore=shutil.ignore_patterns("sw.js", "manifest.webmanifest", "lib", "rueckweg.js"))
    for datei in (WURZEL / "werkzeuge" / "vorschau").iterdir():
        shutil.copy(datei, ziel / datei.name)
    (ziel / "daten.js").write_text("// Ausgedachte Kurse und Meldungen (werkzeuge/app_vorschau.py)\nexport default " + json.dumps(daten(), ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")
    (ziel / "konfig.json").write_text(json.dumps({"server": "", "relays": [], "vapid": "", "pruefwert": "vorschau", "version": "Vorschau"}), encoding="utf-8")
    html = (ziel / "index.html").read_text(encoding="utf-8")
    html = re.sub(r'  <meta http-equiv="Content-Security-Policy".*\n|  <link rel="(?:manifest|apple-touch-icon)".*\n|  <meta name="(?:robots|description)".*\n', "", html)
    for alt, neu in ((", viewport-fit=cover", ""), ("<title>Börsen-Signale</title>", f'<title>App-Vorschau Börsen-Signale</title>\n  <meta name="claude:search" content="{BESCHREIBUNG}">'),
                     ('<link rel="stylesheet" href="stil.css">', '<link rel="stylesheet" href="stil.css">\n  <link rel="stylesheet" href="vorschau.css">'),
                     ('<header id="kopf">', '<p id="vorschau">Vorschau: Alle Kurse und Meldungen sind ausgedacht</p>\n  <header id="kopf">')):
        if html.count(alt) != 1:
            raise SystemExit(f"index.html hat sich geändert: {alt}")
        html = html.replace(alt, neu)
    (ziel / "index.html").write_text(html, encoding="utf-8")
    skript = (ziel / "app.js").read_text(encoding="utf-8")
    if skript.count("const TRADINGVIEW = true;") != 1:
        raise SystemExit("app.js hat sich geändert: Schalter für TradingView nicht gefunden")
    (ziel / "app.js").write_text(skript.replace("const TRADINGVIEW = true;", "const TRADINGVIEW = false;"), encoding="utf-8")


if __name__ == "__main__":
    ordner = Path(sys.argv[1] if len(sys.argv) > 1 else "_vorschau")
    bauen(ordner)
    print(f"Vorschau gebaut: {ordner}, {sum(p.stat().st_size for p in ordner.rglob('*') if p.is_file()) // 1024} KB")
