"""Alles, was die App zum Testen im Browser braucht, ohne Internet: fertige Seite, Nachbauten von ntfy und einem Relay
und ein System, das Meldungen schickt und Fragen beantwortet. Die Kurse sind ausgedacht (Zufallszahlen).

    python tests/app_umgebung.py [Port] [Daten.json]
    python tests/app_umgebung.py 0 --echt     # echter ntfy-Server, echte Relays und Push-Dienste, mit einmaligem Zufalls-Code

Befehle über die Eingabe: "neu" (Alarm mit Chart schicken), "stand" (frische Startseite), "ende".
Ausgabe: "BEREIT <Adresse> <Code>", danach für jede Push-Mitteilung "PUSH <Inhalt>".
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

WURZEL = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(WURZEL), str(WURZEL / "tests"), str(WURZEL / "werkzeuge")]
CODE = "testcode-1234567890"
AKTIEN = [("NVDA", "Nvidia", 141.7), ("AAPL", "Apple", 342.9), ("MSFT", "Microsoft", 497.8), ("AVGO", "Broadcom", 349.1), ("META", "Meta", 641.1),
          ("TSLA", "Tesla", 388.4), ("ORCL", "Oracle", 171.2), ("DIS", "Walt Disney", 104.3)]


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
            "g": [82, 0.32, -13.0, 9], "rb": [716, 2493, 0.48, -3.16], "pa": False, "li": True}


def aufbauen(port: int = 0, echt: bool = False, daten: dict | None = None, vorspann: str = "", rechner: str = "", zertifikat: Path | None = None):
    """Baut die Seite und startet Server und System. Rückgabe: (Adresse, Code, Befehl ausführen, ntfy-Nachbau).
    vorspann: JavaScript, das vor der App läuft (nur im Test, für den Selbstlauf im iPhone-Simulator).
    rechner, zertifikat: Die App läuft unter https://<rechner> wie im echten Betrieb (siehe tls_davor.py)."""
    code = "probe-" + secrets.token_urlsafe(18) if echt else CODE
    ordner = Path(tempfile.mkdtemp(prefix="app-test-"))
    os.environ["SIGNAL_ARBEITSORDNER"] = str(ordner)
    from app_bauen import bauen
    from ntfy_nachbau import Nachbau, server
    from relay_nachbau import Relay
    from signal_system import app_kanal
    from signal_system.bilder import Linie
    from signal_system.config import lade_config
    from signal_system.nachricht import Chart, Nachricht
    from signal_system.notify import app_relays

    seite = ordner / "seite"
    nachbau = Nachbau(str(seite))
    adresse = f"http://localhost:{server(nachbau, port).server_address[1]}"
    ntfy, relays = ("https://ntfy.sh", app_relays(lade_config())) if echt else (adresse, [Relay().adresse])
    aussen = [ntfy, *relays]  # so erreicht die App die Server
    if rechner:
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
    kanal = app_kanal.AppKanal(code, adresse + "/", ntfy, relays, log=lambda t: ausgeben("# " + t))
    kanal.starten()
    nr, eigen = [0], {"sp": ["NVDA"], "dr": []}

    def senden_stand():
        nr[0] += 1
        kanal.stand(daten["staende"][-1] if daten else {**stand(nr[0]), **eigen})

    def getippt(text: str, von: str) -> None:
        """Fokus und „Bin drin“ wie im echten System (bedienung.py), nur ohne Meldung."""
        name, aktie, zusatz = (text.split() + [""])[:3]
        eigen["sp"] = [s for s in eigen["sp"] if s != aktie or name not in ("fokus", "fokus-aus")] + ([aktie] if name == "fokus" else [])
        alt = next((d for d in eigen["dr"] if d["s"] == aktie), None)
        if name == "raus":
            eigen["dr"].remove(alt)
        elif name in ("drin", "hebel"):
            w = next(w for w in stand()["w"] if w["s"] == aktie)
            r, h = zusatz if name == "drin" else alt["r"], int(zusatz) if name == "hebel" else 50
            vz = 1 if r == "LONG" else -1
            eigen["dr"] = [d for d in eigen["dr"] if d is not alt] + [
                {"s": aktie, "n": w["n"], "r": r, "e": w["k"], "st": w["k"] * (1 - vz / h / 2), "z": w["k"] * (1 + vz / h / 2), "ko": w["k"] * (1 - vz / h),
                 "h": h, "k": w["k"], "p": -0.02, "u": -1.0, "t": int(time.time()), "w": "$", "b": 50.0, "an": von[:6]}]

    def chart(aktie: str, minuten: int = 5, anzahl: int = 100) -> Chart:
        s, name, kurs = next(a for a in AKTIEN if a[0] == aktie)
        linien = [Linie(round(kurs * 1.006, 2), "Long", "long"), Linie(round(kurs * 0.992, 2), "Short", "short")] if minuten == 5 else []
        return Chart(kerzen(kurs, minuten, anzahl, minuten=minuten), s, name, "$", linien, minuten=minuten)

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
        while True:
            kanal.weckruf.wait(1)
            if kanal.gerade_geoeffnet:
                senden_stand()
            for f in kanal.fragen():
                time.sleep(0.2)
                if f["name"] == "tipp":
                    getippt(f["arg"], f["von"])
                    senden_stand()
                    continue
                if f["name"] == "umzug":  # neue Kennung nach dem Einschalten der Mitteilungen
                    for d in eigen["dr"]:
                        d["an"] = f["von"][:6] if d["an"] == f["arg"][:6] else d["an"]
                    senden_stand()
                    continue
                if f["name"] == "kerzen":
                    s = f["arg"].split()[0]
                    kanal.antworten(f, Nachricht(f"{s}: 1-Minuten-Kerzen", "antwort", s, chart(s, 1)))
                    continue
                aktie = f["arg"] if f["name"] == "aktie" else ""
                titel = {"aktie": f"🔎 {f['arg']} +0,4 %", "jetzt": "📍 Stand jetzt 17:05", "bilanz": "🌙 Bilanz (Papierdepot)", "news": "📰 Wichtigste Nachrichten",
                         "test": "🔔 Test: So kommen deine Meldungen an."}[f["name"]]
                kanal.antworten(f, Nachricht(titel + "\nKurs 141,71 $ (heute)\n🟢 Long über 142,55 $ · 🔴 Short unter 140,57 $\nFehlt noch: Ausbruch über 142,55 $", "antwort",
                                             aktie, chart(aktie) if aktie else None, rahmen=[chart(aktie, m, 110) for m in (15, 60, 1440)] if aktie else [],
                                             liste=next(m.liste for m in meldungen() if m.liste) if f["name"] == "jetzt" else None))

    threading.Thread(target=fragen, daemon=True).start()

    def befehl(wort: str) -> None:
        if wort == "neu":
            n = next(m for m in meldungen() if m.art == "news")
            n.text, n.art, n.zeit = "⚡ Nvidia −1,2 % in 4 Minuten\nKurs 140,10 $ · heute −1,9 %\n📰 Kurz davor gemeldet: Testmeldung", "alarm", datetime.now(timezone.utc)
            t = time.time()
            ausgeben(f"GESENDET {kanal.senden(n)} {n.id} {t:.3f} {time.time() - t:.2f}")
        elif wort == "stand":
            senden_stand()
        elif wort == "feierabend":
            kanal.stand({**stand(nr[0]), **eigen, "aus": 1})
        elif wort == "nacht":  # zum Feierabend legt das System zu jeder Aktie Stand und Charts in den Verlauf
            n = Nachricht("🔎 Meta +1,3 %\nKurs 641,10 $ (heute)", "antwort", "META", chart("META"), rahmen=[chart("META", m, 110) for m in (15, 60, 1440)],
                          zeit=datetime.now(timezone.utc) - timedelta(hours=2))
            kanal.verlauf([{**n.fuer_app(), "fr": "aktie"}], n.id)

    return adresse + "/", code, befehl, nachbau


def main() -> None:
    port, echt = int(sys.argv[1]) if len(sys.argv) > 1 else 0, "--echt" in sys.argv
    daten = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")) if len(sys.argv) > 2 and not echt else None
    adresse, code, befehl, _ = aufbauen(port, echt, daten)
    ausgeben(f"BEREIT {adresse} {code}")
    for zeile in sys.stdin:
        if zeile.strip() == "ende":
            break
        befehl(zeile.strip())


if __name__ == "__main__":
    main()
