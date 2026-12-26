"""Die App (JavaScript) und das System (Python) müssen sich verstehen: gleiche Schlüssel, gleiches Chart-Format,
gleiche Kurs-Nachrichten. Dazu ein paar Prüfungen, ob alle Dateien der App zusammenpassen."""
import base64
import importlib.metadata
import importlib.util
import json
import random
import re
import shutil
import struct
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml
from hilfen import BERLIN
from PIL import Image

from signal_system import push

WURZEL = Path(__file__).resolve().parent.parent
APP = WURZEL / "app"
sys.path.insert(0, str(WURZEL / "werkzeuge"))
node = pytest.mark.skipif(shutil.which("node") is None, reason="Node ist nicht installiert")
CODE = "Mein-Code_äö 123"


def js(programm: str, **daten):
    """Führt ein Stück JavaScript mit den Modulen der App aus. „d“ enthält die Daten, gib({…}) liefert das Ergebnis."""
    text = f"const d = {json.dumps(daten)};\nconst gib = (x) => process.stdout.write(JSON.stringify(x));\n{programm}"
    r = subprocess.run(["node", "--input-type=module", "-e", text], capture_output=True, text=True, cwd=APP, timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


@node
def test_gleiche_schluessel_und_gegenseitig_lesbar():
    s = push.schluessel_aus_code(CODE)
    vom_system = push.b64(push.einpacken([{"h": "🟢 Hallo äöü €", "x": "Zeile\nZwei"}], s.kanal, "daten"))
    e = js("""
        import { schluesselAusCode, auspacken, einpacken, unb64, b64, kennungAus } from "./krypto.js";
        const s = await schluesselAusCode(d.code);
        gib({ daten: s.daten, stand: s.stand, pruefwert: s.pruefwert,
              gelesen: await auspacken(unb64(d.paket), s.kanal, "daten"), falsch: await auspacken(unb64(d.paket), s.kanal, "stand"),
              kaputt: await auspacken(unb64(d.paket).fill(0, 20, 21), s.kanal, "daten"),
              paket: b64(await einpacken({ typ: "frage", name: "Größe 🚀" }, s.kanal, "eingang")), kennung: await kennungAus("https://web.push.apple.com/abc") });
    """, code=CODE, paket=vom_system)
    assert (e["daten"], e["stand"], e["pruefwert"]) == (s.thema_daten, s.thema_stand, s.pruefwert)
    assert e["gelesen"] == [{"h": "🟢 Hallo äöü €", "x": "Zeile\nZwei"}] and e["falsch"] is None
    assert push.auspacken(push.unb64(e["paket"]), s.kanal, "eingang") == {"typ": "frage", "name": "Größe 🚀"}
    import hashlib
    assert e["kennung"] == hashlib.sha256(b"https://web.push.apple.com/abc").hexdigest()[:12]


@node
def test_app_unterschreibt_wie_ein_relay_es_verlangt():
    """Kennung und Unterschrift prüft jedes Relay. Der Absender muss der sein, den das System aus dem Code berechnet."""
    sys.path.insert(0, str(WURZEL / "tests"))
    from relay_nachbau import grund_zur_ablehnung, unterschrift_stimmt
    vektor = [bytes.fromhex(x) for x in ("F9308A019258C31049344F85F89D5229B531C845836F99B08601F113BCE036F9",  # BIP 340, Beispiel 0
              "E907831F80848D1069A5371B402410364BDF1C5F8307B0084C55F1CE2DCA821525F66A4A85EA8B71E482A74F382D2CE5EBEEE8FDB2172F477DF4900D310536C0")]
    assert unterschrift_stimmt(bytes(32), *vektor) and not unterschrift_stimmt(bytes(31) + b"\1", *vektor)
    e = js("""
        import { schluesselAusCode } from "./krypto.js";
        import { eintrag, systemAbsender } from "./rueckweg.js";
        const s = await schluesselAusCode(d.code);
        gib([await eintrag(s.rueckweg, "abo/x", "Inhalt-1", 600), await eintrag(s.rueckweg, "abo/x", "Inhalt_2", 600), await systemAbsender(s.rueckweg)]);
    """, code=CODE)
    from signal_system import rueckweg
    system = rueckweg.eintrag(push.schluessel_aus_code(CODE).hinweg, "stand", "x", 600, 1_800_000_000)["pubkey"]
    assert e.pop() == system != e[0]["pubkey"], "daran erkennt die App, was wirklich vom System kommt"
    assert [grund_zur_ablehnung(x) for x in e] == ["", ""] and {x["pubkey"] for x in e} == {push.schluessel_aus_code(CODE).absender}
    assert e[0]["tags"][0] == ["d", "abo/x"] and int(e[0]["tags"][1][1]) == e[0]["created_at"] + 600
    assert e[1]["created_at"] > e[0]["created_at"], "auch in derselben Sekunde ersetzt der neue Eintrag den alten"
    assert grund_zur_ablehnung({**e[0], "content": "x"}) and grund_zur_ablehnung({**e[0], "sig": e[1]["sig"]})


@node
def test_kerzen_kommen_genau_an():
    sys.path.insert(0, str(WURZEL / "tests"))
    from app_umgebung import kerzen

    from signal_system.nachricht import Chart
    d = kerzen(141.0, 3, 90)
    d = d.drop(d.index[40:52])  # Lücke wie über Nacht
    e = js('import { entpacke } from "./chart.js";\ngib(entpacke(d.c));', c=Chart(d, "NVDA", "Nvidia").kompakt(72))
    d = d.iloc[-72:]
    assert len(e) == 72 and [k["zeit"] // 1000 for k in e] == [int(t.timestamp()) for t in d.index]
    for name, spalte in (("auf", "open"), ("hoch", "high"), ("tief", "low"), ("zu", "close")):
        assert [k[name] for k in e] == pytest.approx(list(d[spalte]), abs=0.001)


def _kursmeldung(**felder) -> bytes:
    """Eine Kursmeldung, wie Yahoo sie schickt."""
    # yfinance selbst ist in den Tests durch eine Attrappe ersetzt, die Beschreibung des Formats kommt direkt aus der Datei
    datei = next(f for f in importlib.metadata.files("yfinance") if f.name == "pricing_pb2.py")
    spec = importlib.util.spec_from_file_location("pricing_pb2", datei.locate())
    pb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pb)
    return pb.PricingData(**felder).SerializeToString()


@node
def test_live_kurse_werden_richtig_gelesen():
    roh = _kursmeldung(id="NVDA", price=141.75, time=1766422800123, market_hours=1, change_percent=-1.25, day_volume=123456789, change=-1.8)
    e = js('import { lies } from "./kurse.js";\ngib(lies(Uint8Array.from(d.roh)));', roh=list(roh))
    assert e["symbol"] == "NVDA" and e["kurs"] == 141.75 and e["zeit"] == 1766422800123 and e["phase"] == 1 and e["prozent"] == -1.25


@node
def test_live_kurse_halten_die_leitung():
    """Hängt die Verbindung zu Yahoo oder verstummt sie, kommt von selbst eine neue. Nachts gibt es keine Kurse, dann immer seltener."""
    e = js("""
        let uhr = 1e12, nr = 0;
        const wecker = new Map(), leitungen = [], kurse = [], neu = () => leitungen.at(-1);
        const stellen = (f, ms, alle) => { wecker.set(++nr, { f, um: uhr + ms, alle }); return nr; };
        Date.now = () => uhr;
        globalThis.setTimeout = (f, ms) => stellen(f, ms);
        globalThis.setInterval = (f, ms) => stellen(f, ms, ms);
        globalThis.clearTimeout = globalThis.clearInterval = (n) => wecker.delete(n);
        const vor = (sekunden, dabei = () => {}) => {
          for (const ziel = uhr + sekunden * 1000; ;) {
            const [n, w] = [...wecker].sort((a, b) => a[1].um - b[1].um)[0] || [];
            if (!w || w.um > ziel) { uhr = ziel; return; }
            uhr = w.um;
            if (w.alle) w.um += w.alle; else wecker.delete(n);
            w.f();
            dabei();
          }
        };
        globalThis.WebSocket = class { constructor() { this.abos = []; leitungen.push(this); } send(t) { this.abos.push(JSON.parse(t).subscribe.join()); } close() { this.zu = true; } };
        const { LiveKurse } = await import("./kurse.js");
        const k = new LiveKurse((x) => kurse.push(x.symbol)), erg = {}, kommt = (l) => l.onmessage({ data: d.kurs });

        k.starten(["NVDA"]);
        vor(9);                                     // die erste hängt beim Verbinden
        erg.haengt = [leitungen.length, leitungen[0].zu];
        neu().onopen();
        vor(20);
        k.starten(["NVDA", "TSLA"]);
        k.starten(["NVDA", "TSLA"]);
        erg.abos = [...neu().abos];
        kommt(neu());
        erg.kurs = [kurse.length, k.live];
        for (let i = 0; i < 20; i++) { vor(30); kommt(neu()); }
        erg.stabil = leitungen.length;          // zehn Minuten mit Kursen: dieselbe Leitung
        const stumm = neu();
        vor(62);                                    // Netzwechsel: Es kommt nichts mehr, auch kein Ende
        erg.stumm = [leitungen.length, stumm.zu, k.live];
        kommt(stumm);
        erg.alt = kurse.length;                 // die abgehängte Leitung hat nichts mehr zu sagen
        neu().onopen();
        kommt(neu());
        neu().onclose();                            // richtig abgerissen
        vor(1);
        erg.riss = leitungen.length;
        const bisher = leitungen.length;
        neu().onopen();
        vor(6 * 3600, () => { if (neu().onopen && !neu().abos.length) neu().onopen(); });
        erg.nacht = leitungen.length - bisher;
        k.beenden();
        erg.ende = [wecker.size, neu().zu];
        k.starten(["NVDA"]);
        erg.wieder = leitungen.length - bisher - erg.nacht;
        gib(erg);
    """, kurs=base64.b64encode(_kursmeldung(id="NVDA", price=141.7)).decode())
    assert e["haengt"] == [2, True] and e["abos"] == ["NVDA", "NVDA", "NVDA,TSLA"] and e["kurs"] == [1, True]
    assert e["stabil"] == 2 and e["stumm"] == [3, True, False] and e["alt"] == 21 and e["riss"] == 4
    assert 30 < e["nacht"] < 45 and e["ende"] == [0, True] and e["wieder"] == 1


@node
def test_meldungstext_und_zahlen():
    e = js("""
        import { mitEmoji } from "./ansicht.js";
        import { anteil, prozent, zahl } from "./chart.js";
        gib({ a: ["🔴 JETZT SHORT", "🇺🇸 US-Start", "⚠️ Achtung", "Ohne", "1. Schritt"].map(mitEmoji), p: [0.0123, -0.0004, -0.05].map((x) => prozent(x)),
              z: zahl(1234.5), s: [anteil(100, 90, 110), anteil(100, 110, 90), anteil(80, 90, 110)] });
    """)
    assert e["a"] == [["🔴", "JETZT SHORT"], ["🇺🇸", "US-Start"], ["⚠️", "Achtung"], ["", "Ohne"], ["", "1. Schritt"]]
    assert e["p"] == ["+1,2 %", "±0,0 %", "−5,0 %"] and e["z"] == "1.234,50" and e["s"] == [0.5, 0.5, 0]


@node
def test_isin_liest_die_app_genau_wie_das_system():
    """Sonst sagt die eine „stimmt nicht“, und die andere sucht schon."""
    from signal_system.scheine import isin_aus
    texte = ["DE000TEST017", " de000 test 017 ", "DEOOOTESTOI7", "TEST01", "test01 ", "ISIN: DE000TEST017 · WKN: TEST01", "Nvidia Long (DE000TEST017)", "US67066G1040", "us 67066g 1040",
             "NVIDIA", "DE000TEST018", "DE000TEST01", "DE000TEST0177", "", "   ", "50 €", "123456", "ABCDEF", "ß" * 12, "🚀 DE000TEST017", "x" * 400 + "DE000TEST017"]
    zufall, zeichen = random.Random(3), "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    texte += ["DE000" + "".join(zufall.choices(zeichen, k=6)) + str(zufall.randrange(10)) for _ in range(300)] + ["".join(zufall.choices(zeichen, k=6)) for _ in range(100)]
    python = [isin_aus(t) for t in texte]
    assert js('import { isinAus } from "./schein.js";\ngib(d.texte.map(isinAus));', texte=texte) == python
    assert python[:8] == ["DE000TEST017"] * 7 + ["US67066G1040"] and python[9:13] == [""] * 4 and 15 < sum(map(bool, python[21:321])) < 60, "darunter sind gültige und ungültige"


@node
def test_getippte_zahlen():
    """Komma oder Punkt, mit oder ohne Tausender: Aus „1.100“ Euro dürfen nie 1,10 werden, aus „141.705“ Dollar nie 141.705."""
    faelle = [("50", None, 50), ("50 €", None, 50), ("75,50", None, 75.5), ("75.5", None, 75.5), ("1.100", None, 1100), ("1.100,50", None, 1100.5), ("1,100.50", None, 1100.5),
              ("12.345.678", None, 12345678), ("1 234,5", None, 1234.5), ("141,705", 142, 141.705), ("141.705", 142, 141.705), ("1.234", 1250, 1234), ("1.234", 1.2, 1.234),
              ("147.", 150, 147), (",", None, None), ("", None, None), ("abc", None, None)]
    assert js('import { zahlAus } from "./schein.js";\ngib(d.f.map(([t, u]) => zahlAus(t, u)));', f=[f[:2] for f in faelle]) == [f[2] for f in faelle]


def _kaeufe(anzahl: int, saat: int):
    """Zufällige eigene Käufe: wie das System damit rechnet und was davon in der App ankommt (siehe _trade_daten in sofort.py)."""
    from signal_system.papierdepot import Papierdepot, PapierTrade
    zufall, cfg, jetzt = random.Random(saat), {"live": {"zock": {"spread": 0.015}}}, datetime(2026, 12, 28, 17, 0, tzinfo=BERLIN)
    for _ in range(anzahl):
        vz, h, e = zufall.choice([1, -1]), zufall.uniform(28, 160), round(zufall.uniform(8, 900), 4)
        t = PapierTrade(id="x", symbol="X", name="X", richtung="LONG" if vz > 0 else "SHORT", region="US", waehrung="$", einstieg=e, zeit=(jetzt - timedelta(days=zufall.choice([0, 0, 1, 3]))).isoformat(),
                        hebel=h, ko=e * (1 - vz / h), stop=e * (1 - vz / 2 / h), stop_start=0, ziel=e * (1 + vz / 2 / h), einsatz=50, haltetage=0)
        k = round(e * (1 + vz * zufall.uniform(-1.4, 1.6) / h), 4)
        gewinn = lambda kurs, t=t: Papierdepot.rendite(t, kurs, jetzt, cfg)  # noqa: E731
        p = {"r": t.richtung, "e": e, "st": t.stop, "z": t.ziel, "ko": t.ko, "h": h, "k": k, "p": round(gewinn(k), 3), "w": "$", "b": 50}
        # So genau muss es stimmen. Stand die Aktie schon jenseits vom Knock-out, kennt die App nur den Spread und nicht die Kosten für die Nächte
        yield zufall, t, gewinn, p, 0.0006 if p["p"] > -1 else 0.092


@node
def test_gewinn_waechter_rechnet_wie_das_system():
    """Sonst nennt die App einen anderen Kurs als den, bei dem es dann wirklich klingelt."""
    from signal_system import waechter
    faelle, soll = [], []
    for zufall, t, gewinn, p, genau in _kaeufe(600, 5):
        d = {"hoch": waechter.besser(t, p["k"], t.einstieg * (1 + t.vz * zufall.uniform(0, 1.5) / t.hebel)), "stufe": zufall.choice(list(waechter.STUFEN))}
        if zufall.random() < 0.4:  # hat schon einmal geklingelt, auf irgendeiner Stufe
            d["geklingelt"] = [t.einstieg * (1 + t.vz * zufall.uniform(0.3, 1.2) / t.hebel), zufall.choice([0.25, 1 / 3, 0.5, 1])]
        hoch, grenze = waechter.lage(d, t, gewinn)
        faelle.append([d["stufe"], {**p, "mx": round(d["hoch"], 4), **({"gk": [round(x, 4) for x in d["geklingelt"]]} if "geklingelt" in d else {})}])
        soll.append((hoch, grenze, t, genau))
    ist = js("""
        import { STUFEN, lage } from "./waechter.js";
        gib({ stufen: Object.fromEntries(Object.entries(STUFEN).map(([k, [, ab, weg]]) => [k, ab ? [ab, weg] : null])), lagen: d.faelle.map(([stufe, p]) => lage(stufe, p)) });
    """, faelle=faelle)
    assert ist["stufen"] == {k: list(x) if x else None for k, x in waechter.STUFEN.items()}
    scharf = 0
    for (stufe, p), (hoch, grenze, t, genau), x in zip(faelle, soll, ist["lagen"]):
        assert x["hoch"] == pytest.approx(hoch, abs=2 * genau), (stufe, p)
        if x["ab"] is None or abs(x["hoch"] - x["ab"]) > 2 * genau:  # genau an der Schwelle entscheidet das Runden
            assert (x["grenze"] is None) == (grenze is None), (stufe, p, x, grenze)
            scharf += grenze is not None
            assert grenze is None or abs(x["grenze"] - grenze) * t.hebel / t.einstieg < 2 * genau, (stufe, p, x, grenze)
    assert 150 < scharf < 450, "darunter sind scharfe und wartende"


@node
def test_der_regler_rechnet_wie_das_system():
    """„Was wäre wenn?“: Bei jedem Kurs kommt dasselbe heraus wie später beim System, und die Skala reicht immer weit genug."""
    faelle, soll = [], []
    for zufall, t, gewinn, p, genau in _kaeufe(400, 6):
        kurs = t.einstieg * (1 + t.vz * zufall.uniform(-0.9, 2.5) / t.hebel)
        faelle.append([p, kurs])
        soll.append((gewinn(kurs), genau))
    e = js("""
        import { HEBEL, gedacht, kursBei, rendite, schrittweite, spanne } from "./rechner.js";
        const passt = (p, kurs) => {
          const [von, bis] = spanne(p, kurs), zwei = 2 * schrittweite(p, kurs), drin = (x) => x > von && x < bis, wo = (x) => (x - von) / (bis - von);
          return drin(p.ko) && drin(kurs) && (!p.z || drin(p.z)) && drin(kurs * (1 - zwei)) && drin(kurs * (1 + zwei)) && Math.min(wo(p.ko), 1 - wo(p.ko)) < 0.16;
        };
        const beispiele = HEBEL.flatMap((h) => ["LONG", "SHORT"].map((r) => gedacht({ r, h, b: 50, e: 200 })));
        gib({ rendite: d.faelle.map(([p, kurs]) => rendite(p, kurs)), zurueck: d.faelle.map(([p]) => rendite(p, kursBei(p, 0.4))), skala: d.faelle.filter(([p, kurs]) => !passt(p, kurs)).length,
              beispiele: beispiele.map((p) => [p.r, p.h, p.ko, rendite(p, 200), rendite(p, 200 * (p.r === "LONG" ? 1.01 : 0.99)), passt(p, 200)]), schein: gedacht({ r: "LONG", h: 60, b: 20, e: 100, ko: 98.2 }) });
    """, faelle=faelle)
    assert [f for f, ist, (r, genau) in zip(faelle, e["rendite"], soll) if abs(ist - r) > genau] == []
    assert e["zurueck"] == pytest.approx([0.4] * len(faelle)) and e["skala"] == 0
    for r, h, ko, jetzt, eins, passt in e["beispiele"]:  # frisch gekauft: nur der Spread ist weg. 1 % Kursgewinn sind Hebel mal 1 %
        assert ko == pytest.approx(200 * (1 - (1 if r == "LONG" else -1) / h)) and jetzt == -0.015 and eins == pytest.approx(h / 100 - 0.015) and passt
    assert e["schein"] == {"r": "LONG", "h": 60, "b": 20, "e": 100, "k": 100, "p": -0.015, "ko": 98.2}, "mit dem echten Knock-out, wenn es ihn gibt"
    config = (WURZEL / "config.yaml").read_text(encoding="utf-8")
    assert re.search(r"^    spread: ([\d.]+)", config[config.index("\n  zock:"):], re.M)[1] == "0.015" == re.search(r"SPREAD = ([\d.]+)", (APP / "rechner.js").read_text(encoding="utf-8"))[1]


@node
def test_haette_der_schein_die_zahlen_ueberlebt():
    """Entscheidend ist der tiefste Kurs am Tag danach (bei Short der höchste), nicht der Schlusskurs."""
    q = [["2026-02-25", "n", 21, -4, 66, 58], ["2026-05-27", "n", -18, -29, 9, -11], ["2026-08-26", "n", 71, 44, 98, 90], ["2026-11-18", "n", -22, -47, -3, -31]]
    faelle = [(q, {"hebel": 30}, "Mit 30x Hebel wäre ein Schein bei Long 1 von 4 Mal und bei Short 2 von 4 Mal wertlos gewesen."),  # 3,3 %: Tief −4,7 % / Hoch +6,6 % und +9,8 %
              (q, {"hebel": 10}, "Mit 10x Hebel hätte ein Schein das jedes Mal überlebt, egal ob Long oder Short."),
              (q, {"hebel": 500}, "Mit 500x Hebel wäre ein Schein bei Long 3 von 4 Mal und bei Short 3 von 4 Mal wertlos gewesen."),
              (q[3:], {"hebel": 50}, "Mit 50x Hebel wäre ein Schein bei Long jedes Mal und bei Short kein einziges Mal wertlos gewesen."),
              (q, {"ab": -0.03}, "Dein Long-Schein (Knock-out 3,0 % entfernt) hätte das nur 3 von 4 Mal überlebt."),
              (q, {"ab": -0.029}, "Dein Long-Schein (Knock-out 2,9 % entfernt) hätte das nur 2 von 4 Mal überlebt."),  # genau berührt heißt ausgeknockt
              (q, {"ab": -0.05}, "Dein Long-Schein (Knock-out 5,0 % entfernt) hätte das jedes Mal überlebt."),
              (q, {"ab": 0.01}, "Dein Short-Schein (Knock-out 1,0 % entfernt) hätte das nur 2 von 4 Mal überlebt."),
              (q[2:3], {"ab": 0.02}, "Dein Short-Schein (Knock-out 2,0 % entfernt) wäre jedes Mal wertlos gewesen.")]
    e = js("""import { imSchnitt, schnitt, urteil } from "./spruenge.js";
        gib({ urteile: d.faelle.map(([q, schein]) => urteil(q, schein)), schnitt: schnitt(d.q), saetze: [d.q, d.q.slice(3), d.q.slice(2, 3)].map(imSchnitt) });""", faelle=[f[:2] for f in faelle], q=q)
    assert e["urteile"] == [f[2] for f in faelle] and e["schnitt"] == pytest.approx(0.0475)
    assert e["saetze"] == ["Nach den letzten 4 Quartalszahlen ging es im Schnitt um 4,8 % hoch oder runter.", "Nach den letzten Quartalszahlen ging es um 3,1 % runter.", "Nach den letzten Quartalszahlen ging es um 9,0 % hoch."]


@node
def test_der_satz_oben_sagt_wie_es_steht():
    """Der Satz auf der Startseite: für jede Lage der richtige Text und das richtige Licht (hoch = grünlich, runter = rötlich)."""
    alphabet = dict(s="GOOGL", n="Alphabet", r="LONG", e=288.6, st=286.68, z=290.52, ko=284.75, h=75, k=289.44, p=0, w="$", b=50, t=1)
    broadcom = dict(s="AVGO", n="Broadcom", r="SHORT", e=351, st=353.34, z=348.66, ko=355.68, h=75, k=349.1, p=0, w="$", b=50, t=2)
    stand = dict(t=1, ph="offen", l="US-Börse offen bis 22:00", w=[{"s": "NVDA"}], e=[], p=[])
    morgen, do, mo = ({**stand, "aus": 1, "l": x} for x in ("US-Börse öffnet um 15:30", "US-Börse öffnet am Do um 15:30", "US-Börse öffnet am Mo um 15:30"))
    meins, signal = {"eigene": [alphabet]}, {"signale": [broadcom]}
    faelle = [  # Lage, Kurs der Position, soll
        (meins, 289.44, "hoch|Alphabet läuft gut.|Du liegst *10,91 €* im Plus,|bis zum Ziel fehlen *1,08 $*."),
        (meins, 287.4, "runter|Alphabet läuft gegen dich.|Du liegst *15,59 €* im Minus,|bis zum Stop sind es *0,72 $*."),
        (meins, 288.65, "hoch|Alphabet bewegt sich kaum.|Du liegst *0,65 €* im Plus,|bis zum Ziel fehlen *1,87 $*."),
        (meins, 290.6, "hoch|Alphabet ist am Ziel.|Du liegst *25,99 €* im Plus."),
        (meins, 286, "runter|Alphabet ist unter dem Stop.|Du liegst *33,78 €* im Minus."),
        (meins, 284, "runter|Alphabet ist ausgeknockt.|Der Schein ist damit wertlos."),
        ({**meins, "phase": "nach"}, 284, "runter|Alphabet ist unter dem Stop.|Du liegst *50,00 €* im Minus."),  # nach Börsenschluss knockt der US-Kurs nicht mehr aus
        ({**meins, "phase": "zu"}, 289.44, "hoch|Die US-Börse ist zu.|Mit Alphabet liegst du|*10,91 €* im Plus."),
        ({**meins, "phase": "stumm"}, 289.44, "hoch|Letzter Stand *17:05*:|Mit Alphabet liegst du|*10,91 €* im Plus."),
        (signal, 349.1, "hoch|Broadcom Short läuft gut.|Mit 50 € wären es *+20,30 €*,|bis zum Ziel fehlen *0,44 $*."),
        (signal, 352.5, "runter|Broadcom Short läuft schlecht.|Mit 50 € wären es *−16,03 €*,|bis zum Stop sind es *0,84 $*."),
        (signal, 354, "runter|Broadcom Short ist über dem Stop.|Mit 50 € wären es *−32,05 €*."),
        ({**meins, **signal}, 289.44, "hoch|Alphabet läuft gut.|Du liegst *10,91 €* im Plus,|bis zum Ziel fehlen *1,08 $*."),  # der eigene Kauf geht vor
        ({"eigene": [alphabet, {**broadcom, "b": 20}]}, None, "hoch|Du hast *2 Käufe* offen.|Zusammen *19,03 €* im Plus."),
        ({"signale": [broadcom, alphabet]}, None, "hoch|Es laufen *2 Signale*.|Mit je 50 € wären es *+31,21 €*."),
        ({}, None, "hoch|Gerade kein Kaufsignal.|Nvidia steht *+1,4 %*,|der Nasdaq *−0,8 %*."),
        ({"stand": {**stand, "w": [{"nur": "-"}]}}, None, "hoch|Heute kommt kein Signal mehr.|Nvidia steht *+1,4 %*,|der Nasdaq *−0,8 %*."),
        ({"phase": "vor", "stand": morgen}, None, "hoch|Die US-Börse öffnet|heute um *15:30*.|Nvidia steht *+1,4 %*."),
        ({"phase": "nach", "stand": {**do, "e": [["x", "LONG", 22.3, "ziel"], ["y", "SHORT", -50.1, "ko"]]}}, None, "runter|Für heute ist Schluss.|Mit je 50 € pro Signal|wären es *−28 €*."),
        ({"phase": "nach", "stand": do}, None, "hoch|Für heute ist Schluss.|Heute gab es kein Signal."),
        ({"phase": "zu", "stand": do, "heute": "Do", "vonHeute": False}, None, "hoch|Die US-Börse öffnet|heute um *15:30*."),
        ({"phase": "zu", "stand": mo, "heute": "Sa", "vonHeute": False}, None, "hoch|Die US-Börse ist zu.|Sie öffnet am Montag|um *15:30*."),
        ({"phase": "zu", "stand": {**stand, "l": "Feiertag: Weihnachten · US-Börse öffnet am Mo um 15:30"}, "heute": "Fr"}, None, "hoch|Feiertag in den USA.|Die Börse öffnet am|*Montag um 15:30*."),
        ({"phase": "stumm"}, None, "|Das System meldet sich|gerade nicht.|Letzter Stand *17:05*."),
        ({"phase": "verbinden"}, None, "|Einen Moment,|die App verbindet sich."),
        ({"phase": "stumm", "stand": None}, None, "|Warte auf das System.|Es läuft Mo–Fr von 6:30 bis 22:20 Uhr."),
    ]
    ist = js("""
        import { satz } from "./satz.js";
        const v = { NVDA: 0.0142, "^IXIC": -0.0079 };
        const rendite = (p, kurs) => Math.max(-1, (p.h * (p.r === "SHORT" ? -1 : 1) * (kurs - p.e)) / p.e);
        gib(d.faelle.map(([lage, preis]) => {
          const s = satz({ phase: "offen", stand: d.stand, eigene: [], signale: [], aktie: "NVDA", name: () => "Nvidia", rendite, heute: "Mi", vonHeute: true,
            wann: () => "17:05", zeiten: "Mo–Fr von 6:30 bis 22:20 Uhr", kurs: (k) => (v[k] ? { kurs: 100, v: v[k] } : preis ? { kurs: preis } : null), ...lage });
          return [s.ton, ...s.zeilen.map((z) => z.map((x) => (typeof x === "string" ? x : `*${x.dick}*`)).join(""))].join("|").replaceAll("\u00a0", " ");
        }));
    """, faelle=[f[:2] for f in faelle], stand=stand)
    for (lage, preis, soll), text in zip(faelle, ist):
        assert text == soll, (lage, preis)


@node
def test_welche_lage_gilt():
    """„stumm“ heißt es nur, wenn das System laufen müsste. Nachts, am Wochenende und in den Sekunden nach dem Öffnen ist Ruhe normal."""
    offen, aus = {"ph": "offen", "l": "US-Börse offen bis 22:00"}, {"ph": "zu", "aus": 1, "l": "US-Börse öffnet am Do um 15:30"}
    faelle = [({"stand": None, "wartet": True}, "verbinden"), ({"stand": None}, "stumm"), ({"stand": offen, "laeuft": True, "alter": 20}, "offen"),
              ({"stand": offen, "wartet": True, "alter": 100}, "offen"), ({"stand": offen, "wartet": True, "alter": 9000}, "verbinden"), ({"stand": offen, "alter": 900}, "stumm"),
              ({"stand": aus, "alter": 20000, "heute": "Do", "betrieb": False}, "zu"),  # nachts
              ({"stand": aus, "alter": 40000, "heute": "Do", "betrieb": True}, "stumm"),  # Donnerstagvormittag, aber nichts kommt
              ({"stand": aus, "alter": 40000, "heute": "Do", "betrieb": True, "wartet": True}, "zu"),
              ({"stand": aus, "alter": 40000, "heute": "Mi", "betrieb": True}, "zu"),  # Feiertag: erst am Do geht es weiter
              ({"stand": aus, "alter": 6 * 86400, "heute": "Mi", "betrieb": False}, "stumm")]
    ist = js("""import { phaseVon } from "./satz.js"; gib(d.lagen.map(phaseVon));""", lagen=[x for x, _ in faelle])
    assert ist == [soll for _, soll in faelle]


def test_antworten_nennen_dieselben_zeiten_wie_das_system():
    """„Kommt heute noch ein Signal?“ beantwortet die App selbst. Ändert jemand die Einstellungen, muss der Satz dort mitgehen."""
    antworten, cfg = (APP / "antworten.js").read_text(encoding="utf-8"), yaml.safe_load((WURZEL / "config.yaml").read_text(encoding="utf-8"))
    assert int(re.search(r"const SPAET = (\d+) \* 60;", antworten)[1]) == cfg["live"]["zock"]["letzter_einstieg_vor_schluss_minuten"]
    assert "Eine halbe Stunde davor und danach kommen keine Kaufsignale." in antworten and cfg["termine"]["makro_sperre_minuten"] == 30
    assert "Kaufsignale kommen erst eine halbe Stunde später." in antworten and cfg["live"]["eroeffnungsspanne_minuten"] == 30


@node
def test_dateien_ohne_tippfehler():
    for datei in APP.glob("*.js"):
        r = subprocess.run(["node", "--check", str(datei)], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, f"{datei.name}: {r.stderr[-800:]}"


def test_alle_dateien_da_und_eingetragen():
    seite, sw = (APP / "index.html").read_text(encoding="utf-8"), (APP / "sw.js").read_text(encoding="utf-8")
    offline = re.findall(r'"([^"]+)"', sw[sw.index("const DATEIEN"):sw.index("];")])
    for datei in [d for d in offline if d != "./"] + re.findall(r'(?:href|src)="([^":]+)"', seite):
        assert (APP / datei).is_file(), f"{datei} fehlt"
    for datei in APP.rglob("*.js"):
        name = datei.relative_to(APP).as_posix()
        assert name == "sw.js" or name in offline, f"{name} fehlt in sw.js – die App würde ohne Netz nicht starten"
        for modul in re.findall(r'(?:from |import\()"\./([^"]+)"', datei.read_text(encoding="utf-8")):
            assert (APP / modul).is_file()
    m = json.loads((APP / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["display"] == "standalone" and m["start_url"] == "./"
    for bild in m["icons"]:
        kopf = (APP / bild["src"]).read_bytes()[:24]
        assert f"{struct.unpack('>II', kopf[16:24])[0]}x{struct.unpack('>II', kopf[16:24])[1]}" == bild["sizes"]


def test_logo_passt_auf_jedes_handy():
    quellen = {p.name: p.read_text(encoding="utf-8") for p in (*APP.glob("*.js"), APP / "index.html", APP / "manifest.webmanifest")}
    benutzt = {name for t in quellen.values() for name in re.findall(r"icons/([\w-]+\.png)", t)}
    assert benutzt == {p.name for p in (APP / "icons").iterdir()}, "jede Datei wird gebraucht, und keine fehlt"

    def bild(muster: str, datei: str) -> np.ndarray:
        return np.asarray(Image.open(APP / "icons" / re.search(muster, quellen[datei])[1]).convert("RGBA"), dtype=int)

    iphone = bild(r'apple-touch-icon" href="icons/([^"]+)"', "index.html")
    assert iphone.shape[0] == iphone.shape[1] >= 180 and iphone[..., 3].min() == 255, "Durchsichtiges macht das iPhone schwarz"
    android = bild(r'icons/([^"]+)", "sizes": "512x512", "type": "image/png", "purpose": "maskable"', "manifest.webmanifest")
    y, x = np.indices(android.shape[:2]) - (len(android) - 1) / 2
    assert android[..., 3].min() == 255 and android[np.hypot(x, y) > 0.4 * len(android)].max(axis=0)[:3].max() < 125, "Android schneidet einen Kreis aus. Außerhalb liegt nur Hintergrund"
    for datei in ("sw.js", "app.js"):  # in der Statusleiste von Android zählt nur, was durchsichtig ist: Ein volles Bild wäre dort ein weißes Viereck
        zeichen = bild(r'badge: "icons/([^"]+)"', datei)[..., 3]
        assert zeichen[0, 0] == zeichen[-1, -1] == 0 and 0.15 < (zeichen > 200).mean() < 0.6


def test_seite_laesst_nur_bekannte_adressen_zu(tmp_path):
    from app_bauen import bauen
    bauen(tmp_path / "s", CODE, "https://ntfy.sh", ["wss://relay-a.example", "wss://relay-b.example"])
    seite = (tmp_path / "s" / "index.html").read_text(encoding="utf-8")
    regel = re.search(r'Content-Security-Policy" content="([^"]+)"', seite)[1]
    assert "unsafe" not in regel and "script-src 'self';" in regel
    adressen = {a for a in re.findall(r"(?:https|wss)://[\w.-]+", regel)}
    assert adressen == {"https://ntfy.sh", "wss://relay-a.example", "wss://relay-b.example", "wss://streamer.finance.yahoo.com",
                        "https://s.tradingview.com", "https://www.tradingview.com", "https://www.tradingview-widget.com"}
    assert "innerHTML" not in "".join(p.read_text(encoding="utf-8") for p in APP.glob("*.js")), "fremder Text nur über textContent"


def test_bauen_ohne_geheimnis(tmp_path):
    from app_bauen import bauen
    k = bauen(tmp_path / "seite", CODE, "https://ntfy.sh", ["wss://relay-a.example"])
    s = push.schluessel_aus_code(CODE)
    assert k["vapid"] == s.vapid_oeffentlich and k["pruefwert"] == s.pruefwert and k["server"] == "https://ntfy.sh" and k["relays"] == ["wss://relay-a.example"]
    alles = b"".join(p.read_bytes() for p in (tmp_path / "seite").rglob("*") if p.is_file())
    for geheim in (CODE, s.thema_daten, s.thema_stand, s.absender, push.b64(s.kanal)):
        assert geheim.encode() not in alles
    assert b"__VERSION__" not in alles and b"__SERVER__" not in alles and k["version"].encode() in (tmp_path / "seite" / "sw.js").read_bytes()
    assert bauen(tmp_path / "noch-einmal", CODE, "https://ntfy.sh", [])["version"] == k["version"], "gleiche Dateien, gleiche Version"


def test_einladung_liest_nur_wer_den_code_schon_hat():
    """Für „Freunde einladen“ liegt der Code verschlüsselt in der öffentlichen Seite."""
    from app_bauen import einladung
    paket = push.unb64(einladung(CODE))
    kanal = push.schluessel_aus_code(CODE).kanal
    assert push.auspacken(paket, kanal, "einladung")[0] == CODE
    assert push.auspacken(paket, push.schluessel_aus_code(CODE + "x").kanal, "einladung") is None, "falscher Code"
    assert push.auspacken(paket, kanal, "stand") is None, "gilt nur als Einladung"
    laengen = [len(einladung(c)) for c in ("kurz-x7", "boersen-k2v9x4w7q1zt", "Qm3v9x-Tz7Lw2_Kr8Ny5Bd4Hf6Gj1Pc0SaUeXiZoVtWqRbMgDhFkJlCnEyAs")]
    assert max(laengen) - min(laengen) <= 6, f"die Länge verrät nichts über den Code: {laengen}"


def test_link_zum_einrichten(monkeypatch):
    """Der Link in der ntfy-App bringt den Code mit – niemand muss ihn abtippen."""
    from signal_system import notify
    gesendet = []
    monkeypatch.setattr(notify, "_ntfy_post", lambda server, daten: gesendet.append((server, daten)) or True)
    monkeypatch.setenv("NTFY_THEMA", "mein-thema-123")
    cfg = {"benachrichtigung": {"app_adresse": "https://beispiel.github.io/app"}}
    assert notify.app_link(cfg) == "https://beispiel.github.io/app/#code=mein-thema-123"
    assert notify.sende_app_link(cfg)
    [(server, daten)] = gesendet
    assert daten["topic"] == "mein-thema-123" and daten["click"] == notify.app_link(cfg) == daten["actions"][0]["url"]
    assert "mein-thema-123" not in daten["title"] + daten["message"], "der Code steht nicht offen im Text"
    monkeypatch.delenv("NTFY_THEMA")
    assert notify.app_link(cfg) == "" and not notify.sende_app_link(cfg) and len(gesendet) == 1


def test_vorschau_laesst_sich_bauen_und_verraet_nichts(tmp_path):
    """Die Vorschau zum Anklicken: alle Bausteine da, nur ausgedachte Daten, keine Verbindung nach draußen."""
    subprocess.run([sys.executable, str(WURZEL / "werkzeuge" / "app_vorschau.py"), str(tmp_path)], check=True, capture_output=True, timeout=60)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Alle Kurse und Meldungen sind ausgedacht" in html and "Content-Security-Policy" not in html and "manifest" not in html
    skripte = {p.name: p.read_text(encoding="utf-8") for p in tmp_path.glob("*.js")}
    for name, inhalt in skripte.items():
        for datei in re.findall(r'from "\./([^"]+)"', inhalt):
            assert datei in skripte, f"{name} braucht {datei}"
    assert "WebSocket" not in "".join(skripte[n] for n in ("kanal.js", "kurse.js", "speicher.js")) and "const TRADINGVIEW = false;" in skripte["app.js"]
    assert "http" not in skripte["daten.js"] and "Beispiel" in skripte["daten.js"]
