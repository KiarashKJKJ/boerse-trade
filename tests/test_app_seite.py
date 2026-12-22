"""Die App (JavaScript) und das System (Python) müssen sich verstehen: gleiche Schlüssel, gleiches Chart-Format,
gleiche Kurs-Nachrichten. Dazu ein paar Prüfungen, ob alle Dateien der App zusammenpassen."""
import importlib.metadata
import importlib.util
import json
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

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
        gib({ daten: s.daten, stand: s.stand, eingang: s.eingang, pruefwert: s.pruefwert,
              gelesen: await auspacken(unb64(d.paket), s.kanal, "daten"), falsch: await auspacken(unb64(d.paket), s.kanal, "stand"),
              kaputt: await auspacken(unb64(d.paket).fill(0, 20, 21), s.kanal, "daten"),
              paket: b64(await einpacken({ typ: "frage", name: "Größe 🚀" }, s.kanal, "eingang")), kennung: await kennungAus("https://web.push.apple.com/abc") });
    """, code=CODE, paket=vom_system)
    assert (e["daten"], e["stand"], e["eingang"], e["pruefwert"]) == (s.thema_daten, s.thema_stand, s.thema_eingang, s.pruefwert)
    assert e["gelesen"] == [{"h": "🟢 Hallo äöü €", "x": "Zeile\nZwei"}] and e["falsch"] is None
    assert push.auspacken(push.unb64(e["paket"]), s.kanal, "eingang") == {"typ": "frage", "name": "Größe 🚀"}
    import hashlib
    assert e["kennung"] == hashlib.sha256(b"https://web.push.apple.com/abc").hexdigest()[:12]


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


@node
def test_live_kurse_werden_richtig_gelesen():
    # yfinance selbst ist in den Tests durch eine Attrappe ersetzt, die Beschreibung des Formats kommt direkt aus der Datei
    datei = next(f for f in importlib.metadata.files("yfinance") if f.name == "pricing_pb2.py")
    spec = importlib.util.spec_from_file_location("pricing_pb2", datei.locate())
    pb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pb)
    p = pb.PricingData(id="NVDA", price=141.75, time=1766422800123, market_hours=1, change_percent=-1.25, day_volume=123456789, change=-1.8)
    e = js('import { lies } from "./kurse.js";\ngib(lies(Uint8Array.from(d.roh)));', roh=list(p.SerializeToString()))
    assert e["symbol"] == "NVDA" and e["kurs"] == 141.75 and e["zeit"] == 1766422800123 and e["phase"] == 1 and e["prozent"] == -1.25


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
def test_dateien_ohne_tippfehler():
    for datei in APP.glob("*.js"):
        r = subprocess.run(["node", "--check", str(datei)], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, f"{datei.name}: {r.stderr[-800:]}"


def test_alle_dateien_da_und_eingetragen():
    seite, sw = (APP / "index.html").read_text(encoding="utf-8"), (APP / "sw.js").read_text(encoding="utf-8")
    offline = re.findall(r'"([^"]+)"', sw[sw.index("const DATEIEN"):sw.index("];")])
    for datei in [d for d in offline if d != "./"] + re.findall(r'(?:href|src)="([^":]+)"', seite):
        assert (APP / datei).is_file(), f"{datei} fehlt"
    for datei in APP.glob("*.js"):
        assert datei.name == "sw.js" or datei.name in offline, f"{datei.name} fehlt in sw.js – die App würde ohne Netz nicht starten"
        for modul in re.findall(r'from "\./([^"]+)"', datei.read_text(encoding="utf-8")):
            assert (APP / modul).is_file()
    m = json.loads((APP / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["display"] == "standalone" and m["start_url"] == "./"
    for bild in m["icons"]:
        kopf = (APP / bild["src"]).read_bytes()[:24]
        assert f"{struct.unpack('>II', kopf[16:24])[0]}x{struct.unpack('>II', kopf[16:24])[1]}" == bild["sizes"]


def test_seite_laesst_nur_bekannte_adressen_zu():
    seite = (APP / "index.html").read_text(encoding="utf-8")
    regel = re.search(r'Content-Security-Policy" content="([^"]+)"', seite)[1]
    assert "unsafe" not in regel and "script-src 'self';" in regel
    adressen = {a for a in re.findall(r"(?:https|wss)://[\w.-]+", regel)}
    assert adressen == {"https://ntfy.sh", "wss://streamer.finance.yahoo.com", "https://s.tradingview.com", "https://www.tradingview.com",
                        "https://www.tradingview-widget.com"}
    assert "innerHTML" not in "".join(p.read_text(encoding="utf-8") for p in APP.glob("*.js")), "fremder Text nur über textContent"


def test_bauen_ohne_geheimnis(tmp_path):
    from app_bauen import bauen
    k = bauen(tmp_path / "seite", CODE, "https://ntfy.sh")
    s = push.schluessel_aus_code(CODE)
    assert k["vapid"] == s.vapid_oeffentlich and k["pruefwert"] == s.pruefwert and k["server"] == "https://ntfy.sh"
    alles = b"".join(p.read_bytes() for p in (tmp_path / "seite").rglob("*") if p.is_file())
    for geheim in (CODE, s.thema_daten, s.thema_stand, s.thema_eingang, push.b64(s.kanal)):
        assert geheim.encode() not in alles
    assert b"__VERSION__" not in alles and k["version"].encode() in (tmp_path / "seite" / "sw.js").read_bytes()
    assert bauen(tmp_path / "noch-einmal", CODE, "https://ntfy.sh")["version"] == k["version"], "gleiche Dateien, gleiche Version"
