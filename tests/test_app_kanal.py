"""Verbindung zur eigenen App: Verschlüsselung, Push, Datenkanal, Rückweg, Anmeldung – mit gefälschten Diensten."""
from __future__ import annotations

import base64
import json
import shutil
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from hilfen import BERLIN, FakeAntwort
from signal_system import app_kanal, notify, push, rueckweg
from signal_system.app_kanal import AppKanal, push_inhalt
from signal_system.bilder import Linie, Marke
from signal_system.nachricht import Chart, Nachricht
from test_sofort import kerzen, um

CODE = "test-code-nur-fuer-tests"
ADRESSE = "https://beispiel.github.io/app/"


# ---------------------------------------------------------------- Verschlüsselung
def test_beispiel_aus_dem_standard():
    """RFC 8291, Abschnitt 5: exakt dasselbe Ergebnis wie im Standard."""
    absender = ec.derive_private_key(int.from_bytes(push.unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), push.KURVE)
    paket = push.verschluesseln(b"When I grow up, I want to be a watermelon",
                                "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                                "BTBZMqHH6r4Tts7J_aSIgg", absender, push.unb64("DGv6ra1nlYgDCS1FRnbzlw"))
    assert push.b64(paket) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_schluessel_haengen_nur_am_code():
    a, b = push.schluessel_aus_code(CODE), push.schluessel_aus_code("ein anderer Code")
    push.schluessel_aus_code.cache_clear()
    c = push.schluessel_aus_code(CODE)
    assert (a.kanal, a.thema_daten, a.vapid_oeffentlich, a.pruefwert) == (c.kanal, c.thema_daten, c.vapid_oeffentlich, c.pruefwert)
    assert len({a.kanal, a.speicher, b.kanal}) == 3 and a.thema_daten != a.thema_stand and a.absender != b.absender
    assert CODE not in a.thema_daten + a.thema_stand + a.absender + a.pruefwert + a.vapid_oeffentlich
    assert len(a.thema_daten) <= 64 and len(push.unb64(a.vapid_oeffentlich)) == 65


def test_datenkanal_hin_und_zurueck():
    s = push.schluessel_aus_code(CODE)
    daten = {"text": "🟢 Größe €", "n": [1, 2.5, None]}
    paket = push.einpacken(daten, s.kanal, "daten")
    assert push.auspacken(paket, s.kanal, "daten") == daten
    assert push.auspacken(paket, s.kanal, "eingang") is None, "gilt nur für seinen Zweck"
    assert push.auspacken(paket[:-1] + bytes([paket[-1] ^ 1]), s.kanal, "daten") is None, "verändert"
    assert push.auspacken(paket, s.speicher, "daten") is None and push.auspacken(b"kurz", s.kanal, "daten") is None
    assert push.auspacken(push.einpacken("x" * 50_000, s.kanal, "daten"), s.kanal, "daten", grenze=1000) is None, "Bombe"
    teile = push.in_teile(bytes(range(256)) * 40, "abc123")
    assert len(teile) == 4 and all(len(t.encode()) < 4096 for t in teile)
    assert push.unb64("".join(t.split(".", 3)[3] for t in teile)) == bytes(range(256)) * 40 and teile[0].startswith("abc123.1.4.")


def test_absender_ausweis(monkeypatch):
    monkeypatch.setattr(push, "_JWT", {})  # sonst gilt noch der Ausweis aus einem früheren Test
    s = push.schluessel_aus_code(CODE)
    kopf = push.vapid_kopf("https://web.push.apple.com/abc", s, jetzt=1_000_000)
    token = kopf.split("t=")[1].split(",")[0]
    inhalt = json.loads(push.unb64(token.split(".")[1]))
    assert inhalt == {"aud": "https://web.push.apple.com", "exp": 1_000_000 + 12 * 3600, "sub": "mailto:noreply@example.com"}
    roh = push.unb64(token.split(".")[2])
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    signatur = encode_dss_signature(int.from_bytes(roh[:32], "big"), int.from_bytes(roh[32:], "big"))
    s.vapid.public_key().verify(signatur, token.rsplit(".", 1)[0].encode(), ec.ECDSA(hashes.SHA256()))
    assert push.vapid_kopf("https://web.push.apple.com/xyz", s, jetzt=1_000_000 + 3600) == kopf, "stundenlang derselbe Ausweis"
    assert push.vapid_kopf("https://web.push.apple.com/xyz", s, jetzt=1_000_000 + 12 * 3600) != kopf


# ---------------------------------------------------------------- Handy-Nachbau
class Handy:
    """Ein Browser, der sich anmeldet und Push-Nachrichten entschlüsselt."""

    def __init__(self, adresse="https://web.push.apple.com/QGeraet1"):
        self.k = ec.generate_private_key(push.KURVE)
        self.auth = b"0123456789abcdef"
        self.abo = {"endpoint": adresse, "p256dh": push.b64(push._punkt(self.k.public_key())), "auth": push.b64(self.auth)}

    def lesen(self, paket: bytes) -> dict:
        salz, laenge = paket[:16], paket[20]
        absender = paket[21:21 + laenge]
        geheim = self.k.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(push.KURVE, absender))
        eigener = push._punkt(self.k.public_key())
        ikm = push._expand(push._hmac(self.auth, geheim), b"WebPush: info\0" + eigener + absender, 32)
        prk = push._hmac(salz, ikm)
        klar = AESGCM(push._expand(prk, b"Content-Encoding: aes128gcm\0", 16)).decrypt(
            push._expand(prk, b"Content-Encoding: nonce\0", 12), paket[21 + laenge:], None)
        return json.loads(klar.rstrip(b"\0")[:-1])


class Netz:
    """Fängt alles ab: ntfy (Datenkanal) und Push-Dienste."""

    def __init__(self, monkeypatch):
        self.kanal: list[dict] = []
        self.pushes: list[tuple[str, dict, bytes]] = []
        self.antworten: dict[str, list[int]] = {}
        monkeypatch.setattr(app_kanal.requests, "post", self.ntfy)
        monkeypatch.setattr(app_kanal.requests.Session, "post", self.push)
        monkeypatch.setattr(app_kanal.time, "sleep", lambda s: None)

    def ntfy(self, url, json=None, headers=None, timeout=None):
        self.kanal.append({**json, "kopf": headers})
        return FakeAntwort(200, {"id": "x"})

    def push(self, url, data=None, headers=None, timeout=None):
        self.pushes.append((url, headers, data))
        folge = self.antworten.get(url) or [201]
        return FakeAntwort(folge.pop(0) if len(folge) > 1 else folge[0], {"reason": "Test"})


@pytest.fixture
def aufbau(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNAL_ARBEITSORDNER", str(tmp_path))
    netz, protokoll = Netz(monkeypatch), []
    k = AppKanal(CODE, ADRESSE, log=protokoll.append)
    k._pool = Pool(8)
    return SimpleNamespace(k=k, netz=netz, protokoll=protokoll, pfad=tmp_path)


class Pool(ThreadPoolExecutor):
    """Damit die Tests auf alles warten können, was im Hintergrund läuft."""
    def __init__(self, n):
        super().__init__(n)
        self.offen = []

    def submit(self, *a, **k):
        self.offen.append(super().submit(*a, **k))
        return self.offen[-1]


def eintrag(k: AppKanal, inhalt: dict, kennung: str = "n1", fach: str = "x") -> dict:
    """Was die App bei den Relays ablegt (ohne Unterschrift)."""
    return {"id": kennung, "pubkey": k.s.absender, "created_at": int(inhalt.get("t", 0)), "kind": 30078, "tags": [["d", fach]],
            "content": push.b64(push.einpacken(inhalt, k.s.kanal, "eingang"))}


def anmelden(a, handy: Handy, kennung: str = "n1", **k) -> str:
    a.k._aufnehmen(eintrag(a.k, {"typ": "abo", "t": time.time(), "abo": handy.abo, "aus": [], **k}, kennung))
    a.k.fragen()
    wait(a.k._pool.offen)
    return next(iter(a.k.abos), "")


def chart_nachricht(text="⚡ Nvidia −1,2 % in 4 Minuten\nKurs 98,80 $") -> Nachricht:
    df = kerzen(um(17, 1))
    df["close"] = [100 + (i % 7) * 0.31 for i in range(len(df))]
    df["high"], df["low"] = df["close"] + 0.4, df["close"] - 0.35
    return Nachricht(text, "alarm", "NVDA", Chart(df, "NVDA", "Nvidia", linien=[Linie(101.0, "Ziel", "ziel")],
                                                  marken=[Marke(um(16, 31), "Nachricht 16:31")], veraenderung=-0.012), link="https://example.com/a")


# ---------------------------------------------------------------- Anmeldung
def test_anmelden_bestaetigen_und_verschluesselt_merken(aufbau):
    h = Handy()
    kennung = anmelden(aufbau, h, neu=True)
    assert len(aufbau.netz.pushes) == 1
    url, kopf, paket = aufbau.netz.pushes[0]
    assert url == h.abo["endpoint"] and kopf["TTL"] == "14400" and kopf["Urgency"] == "high" and kopf["Content-Encoding"] == "aes128gcm"
    d = h.lesen(paket)
    assert d["web_push"] == 8030 and d["mutable"] is True and d["notification"]["title"] == "✅ Verbunden!"
    assert d["notification"]["navigate"].startswith(ADRESSE + "#m=")
    datei = (aufbau.pfad / "data" / "app_handys.json").read_text(encoding="utf-8")
    assert "apple.com" not in datei and h.abo["p256dh"] not in datei, "steht nur verschlüsselt auf der Platte"
    neu = AppKanal(CODE, ADRESSE, log=lambda t: None)
    assert neu.abos[kennung]["endpoint"] == h.abo["endpoint"], "nach einem Neustart noch da"
    assert AppKanal("falscher code", ADRESSE, log=lambda t: None).abos == {}


def test_fremde_und_kaputte_nachrichten_fallen_weg(aufbau):
    k = aufbau.k
    for fremd in ({}, [], None, {"id": "1"}, {"id": "1", "content": "Hallo"}, {"id": "3", "content": 7},
                  {"id": "2", "content": push.b64(push.einpacken({"typ": "frage"}, b"x" * 32, "eingang"))}):
        k._aufnehmen(fremd)
    assert k.fragen() == []
    boese = Handy("https://boese.example.com/push")          # nur echte Push-Dienste
    k._aufnehmen(eintrag(k, {"typ": "abo", "t": time.time(), "abo": boese.abo}))
    alt = Handy()
    k._aufnehmen(eintrag(k, {"typ": "abo", "t": time.time() - 46 * 86400, "abo": alt.abo}, "n2"))
    assert k.fragen() == [] and k.abos == {} and aufbau.netz.pushes == []


def test_fragen_aus_der_app(aufbau):
    k = aufbau.k
    k._aufnehmen(eintrag(k, {"typ": "frage", "t": time.time(), "id": "h1", "name": "aktie", "arg": "NVDA"}, "a"))
    k._aufnehmen(eintrag(k, {"typ": "frage", "t": time.time(), "id": "h1", "name": "aktie", "arg": "NVDA"}, "a"))   # doppelt geliefert
    k._aufnehmen(eintrag(k, {"typ": "frage", "t": time.time() - 3600, "id": "h1", "name": "news"}, "b"))              # zu alt
    assert k.weckruf.is_set()
    assert k.fragen() == [{"von": "h1", "name": "aktie", "arg": "NVDA", "offen": False}] and not k.weckruf.is_set() and k.fragen() == []
    assert k.gebraucht() and k.gerade_geoeffnet, "jemand hat die App offen: gleich eine frische Startseite schicken"


def test_am_ende_steht_wie_lange_fragen_unterwegs_waren(aufbau):
    zeilen, k = [], aufbau.k
    k.log = zeilen.append
    for nr, weg in enumerate((1.0, 1.2, 8.0)):
        k._aufnehmen(eintrag(k, {"typ": "frage", "t": time.time() - weg, "id": "h1", "name": "aktie", "arg": "NVDA"}, f"w{nr}"))
    k.fragen()
    k.beenden()
    assert zeilen == ["Aus der App kamen 3 Fragen und Käufe: unterwegs meist 1.2 s, 1 davon länger als 5 s"], "ohne Inhalt: Das Protokoll ist öffentlich"


def test_dauerfeuer_an_fragen_wird_gebremst(aufbau):
    for i in range(40):
        aufbau.k._aufnehmen(eintrag(aufbau.k, {"typ": "frage", "t": time.time(), "id": "h1", "name": "jetzt"}, f"f{i}"))
    assert len(aufbau.k.fragen()) == app_kanal.FRAGEN_JE_MINUTE == 30


def test_dauerfeuer_bremst_weder_andere_handys_noch_den_eigenen_kauf(aufbau):
    """Blättert ein Freund wild durch die Aktien, darf dein Kauf nicht verloren gehen. Und seiner auch nicht."""
    for i in range(40):
        aufbau.k._aufnehmen(eintrag(aufbau.k, {"typ": "frage", "t": time.time(), "id": "freund", "name": "aktie", "arg": "NVDA"}, f"f{i}"))
    zeit = time.time()
    for wer in ("freund", "ich"):
        aufbau.k._aufnehmen(eintrag(aufbau.k, {"typ": "frage", "t": zeit, "id": wer, "name": "kauf", "arg": "NVDA LONG", "d": {"g": 50}}, "kauf" + wer))
    aufbau.k._aufnehmen(eintrag(aufbau.k, {"typ": "frage", "t": zeit, "id": "ich", "name": "aktie", "arg": "META"}, "meta"))
    *viele, seiner, meiner, meta = aufbau.k.fragen()
    assert len(viele) == 30 and seiner == {"von": "freund", "name": "kauf", "arg": "NVDA LONG", "offen": False, "d": {"g": 50}, "t": zeit}
    assert meiner["von"] == "ich" and meta == {"von": "ich", "name": "aktie", "arg": "META", "offen": False}


def test_antwort_bei_offener_app_ohne_push(aufbau):
    kennung = anmelden(aufbau, Handy())
    aufbau.netz.pushes.clear()
    n = Nachricht("🔎 Nvidia +1,0 %\nKurs 100 $", "antwort", "NVDA")
    assert aufbau.k.antworten({"von": kennung, "offen": True}, n) and aufbau.netz.pushes == []
    v = aufbau.netz.kanal[-1]
    assert v["topic"] == aufbau.k.s.thema_daten
    inhalt = push.auspacken(push.unb64(v["message"].split(".", 3)[3]), aufbau.k.s.kanal, "daten")[0]
    assert inhalt["an"] == kennung and inhalt["h"] == "🔎 Nvidia +1,0 %", "die anderen Handys zeigen die Antwort nicht an"
    assert aufbau.k.antworten({"von": kennung, "offen": False}, n) and len(aufbau.netz.pushes) == 1


def test_neue_kennung_nach_dem_wiedereinschalten(aufbau):
    """Mitteilungen aus und wieder an: Apple vergibt eine neue Adresse, die App nennt dazu ihre alte Kennung."""
    alt = anmelden(aufbau, Handy())
    k, neu = aufbau.k, Handy("https://web.push.apple.com/QNeu")
    k._aufnehmen(eintrag(k, {"typ": "abo", "t": time.time() + 1, "abo": neu.abo, "vorher": alt}, "n2"))
    umzug, = k.fragen()
    assert umzug["name"] == "umzug" and umzug["arg"] == alt and umzug["von"] in k.abos and umzug["von"] != alt
    k._aufnehmen(eintrag(k, {"typ": "abo", "t": time.time() - 60, "abo": neu.abo, "vorher": alt}, "n3"))
    assert k.fragen() == [], "ältere Fassung von einem anderen Relay"


def verlauf_lesen(a) -> list[dict]:
    """Was seit dem letzten Mal im Datenkanal gelandet ist, wieder zusammengesetzt und entschlüsselt."""
    teile: dict[str, list[str]] = {}
    for v in a.netz.kanal:
        kennung, *_, rest = v["message"].split(".", 3)
        teile.setdefault(kennung, []).append(rest)
    a.netz.kanal.clear()
    return [push.auspacken(push.unb64("".join(t)), a.k.s.kanal, "daten")[0] for t in teile.values()]


def test_eigener_kauf_geht_nur_an_ein_handy(aufbau):
    """Stand und Warnung zum eigenen Kauf: Push nur an dieses Handy, auch im Verlauf liest ihn kein anderes mit."""
    meins, freund = Handy(), Handy("https://web.push.apple.com/QFreund")
    ich = anmelden(aufbau, meins)
    anmelden(aufbau, freund, "n2")
    aufbau.netz.pushes.clear(); aufbau.netz.kanal.clear()
    assert len(aufbau.k.abos) == 2 and aufbau.k.nur_an(ich, chart_nachricht("💼 Nvidia Short: ca. +12 % (+6 €) seit 17:01\nKurs 98,80 $"))
    wait(aufbau.k._pool.offen)
    assert [url for url, *_ in aufbau.netz.pushes] == [meins.abo["endpoint"]]
    d, = verlauf_lesen(aufbau)
    assert d["an"] == ich and "fr" not in d and d["h"].startswith("💼 Nvidia Short")
    assert aufbau.k.nur_an("bFremdOhnePush", chart_nachricht()), "ohne Mitteilungen steht es wenigstens in der App"


def test_eigener_fokus_kommt_mit_der_anmeldung(aufbau):
    """Die Auswahl steht auf dem Handy und kommt bei jedem Öffnen mit. So kann niemand sie für andere ändern."""
    k = aufbau.k
    ich = anmelden(aufbau, Handy(), fokus={"dazu": ["TSLA", 7, "META", "AMD", "MU"], "weg": {"NVDA": "2026-12-22"}})
    freund = anmelden(aufbau, Handy("https://web.push.apple.com/QFreund"), "n2") and list(k.abos)[1]
    assert k.fokus() == {ich: {"dazu": ["TSLA", "META", "AMD"], "weg": {"NVDA": "2026-12-22"}}, freund: {"dazu": [], "weg": {}}}, "höchstens drei, Unsinn fällt weg"
    # Ohne Mitteilungen (etwa am Rechner) sagt es die App beim Öffnen
    k._aufnehmen(eintrag(k, {"typ": "hallo", "t": time.time() - 5, "id": "bRechner", "fokus": {"dazu": ["DIS"]}}, "n3"))
    k._aufnehmen(eintrag(k, {"typ": "hallo", "t": time.time() - 60, "id": "bRechner", "fokus": {"dazu": ["LLY"]}}, "n4"))
    assert k.fragen() == [] and k.fokus()["bRechner"] == {"dazu": ["DIS"], "weg": {}}, "die neuere Auswahl gilt"
    assert k.kennt(ich) and k.kennt("bRechner") and not k.kennt("bFremd")
    datei = (aufbau.pfad / "data" / "app_handys.json").read_text(encoding="utf-8")
    assert "TSLA" not in datei and "bRechner" not in datei
    neu = AppKanal(CODE, ADRESSE, log=lambda t: None)
    assert neu.fokus() == k.fokus(), "nach einem Neustart noch da"
    neu._ohne_push["bRechner"]["t"] -= app_kanal.OFFEN_S
    assert set(neu.fokus()) == {ich, freund} and not neu.kennt("bRechner"), "lange nicht geöffnet"
    for kaputt in ("NVDA", ["NVDA"], {"dazu": "NVDA", "weg": ["NVDA"]}, None):
        k._aufnehmen(eintrag(k, {"typ": "hallo", "t": time.time(), "id": "bAlt", "fokus": kaputt}, f"k{kaputt}"))
        assert k.fragen() == [] and k.fokus()["bAlt"] == {"dazu": [], "weg": {}}
        k._ohne_push.clear()


def test_stufe_des_gewinn_waechters_je_handy(aufbau):
    k = aufbau.k
    ich = anmelden(aufbau, Handy(), waechter="spaet")
    freund = anmelden(aufbau, Handy("https://web.push.apple.com/QFreund"), "n2") and list(k.abos)[1]
    k._aufnehmen(eintrag(k, {"typ": "hallo", "t": time.time() - 5, "id": "bRechner", "waechter": "aus"}, "n3"))
    k.fragen()
    for kanal in (k, AppKanal(CODE, ADRESSE, log=lambda t: None)):  # auch nach einem Neustart
        assert [kanal.waechter(x) for x in (ich, freund, "bRechner", "bFremd")] == ["spaet", "normal", "aus", "normal"], "ohne Angabe die mittlere"
    for kaputt in ("immer", 3, ["aus"], {"aus": 1}, None):
        k._aufnehmen(eintrag(k, {"typ": "hallo", "t": time.time(), "id": "bAlt", "waechter": kaputt}, f"k{kaputt}"))
        assert k.fragen() == [] and k.waechter("bAlt") == "normal"
        k._ohne_push.clear()


def test_anmeldung_auf_dem_handy_verloren_was_es_sagt_gilt_trotzdem(aufbau):
    """Das Handy weiß nichts mehr von seiner Anmeldung, das System schon noch. Fokus und Wächter lassen sich trotzdem weiter umstellen."""
    k, handy = aufbau.k, Handy()
    ich = anmelden(aufbau, handy, waechter="spaet", fokus={"dazu": ["TSLA"]})
    k.abos[ich]["t"] -= 60
    k._aufnehmen(eintrag(k, {"typ": "hallo", "t": time.time() - 5, "id": ich, "waechter": "aus", "fokus": {"dazu": ["DIS"]}}, "n2"))
    k._aufnehmen(eintrag(k, {"typ": "hallo", "t": time.time() - 20, "id": ich, "waechter": "frueh", "fokus": {"dazu": ["LLY"]}}, "n3"))
    assert k.fragen() == [] and k.waechter(ich) == "aus" and k.fokus() == {ich: {"dazu": ["DIS"], "weg": {}}}, "das Neueste zählt"
    assert k.abos[ich]["endpoint"] == handy.abo["endpoint"] and not k._ohne_push, "dasselbe Handy steht nicht zweimal da"
    anmelden(aufbau, handy, "n4", waechter="normal")
    assert k.waechter(ich) == "normal" and len(k.abos) == 1


def test_mitteilungen_an_und_der_fokus_zieht_mit(aufbau):
    k = aufbau.k
    k._aufnehmen(eintrag(k, {"typ": "hallo", "t": time.time() - 5, "id": "bNeu", "fokus": {"dazu": ["DIS"]}}, "n1"))
    k.fragen()
    ich = anmelden(aufbau, Handy(), "n2", vorher="bNeu", fokus={"dazu": ["DIS"]})
    assert list(k.fokus()) == [ich] and not k.kennt("bNeu"), "dasselbe Handy steht nicht zweimal da"


def test_zahlen_zum_eigenen_kauf_kommen_mit(aufbau):
    k = aufbau.k
    d = {"e": 181.2, "ko": 178, "h": 48.5, "g": 25, "w": "USD", "an": True, "lang": 1, "langer_name": 1, "nan": float("nan"), "x": [1], "t": "x" * 21}
    k._aufnehmen(eintrag(k, {"typ": "frage", "t": time.time(), "id": "h1", "name": "kauf", "arg": "NVDA LONG", "d": d}, "a"))
    k._aufnehmen(eintrag(k, {"typ": "frage", "t": time.time(), "id": "h1", "name": "kauf", "arg": "NVDA LONG", "d": "Unsinn"}, "b"))
    mit, ohne = k.fragen()
    assert mit["d"] == {"e": 181.2, "ko": 178, "h": 48.5, "g": 25, "w": "USD", "lang": 1} and "d" not in ohne


def test_wer_eine_eigene_meldung_hat_bekommt_die_gemeinsame_nicht(aufbau):
    """Handys mit eigenem Fokus: Der gemeinsame Zwischenstand klingelt dort nicht und fehlt auch in der Liste."""
    meins, freund = Handy(), Handy("https://web.push.apple.com/QFreund")
    ich = anmelden(aufbau, meins, aus=["start"])
    anmelden(aufbau, freund, "n2")
    k, netz = aufbau.k, aufbau.netz

    def ziele() -> tuple[list[str], dict]:
        wait(k._pool.offen)
        an = [url[-7:] for url, *_ in netz.pushes]
        netz.pushes.clear()
        return an, verlauf_lesen(aufbau)[0]

    ziele() if netz.kanal else netz.pushes.clear()
    assert k.senden(replace(chart_nachricht(), ohne=(ich,))) == 1
    an, d = ziele()
    assert an == ["QFreund"] and d["oh"] == [ich]
    assert k.senden(replace(chart_nachricht(), leise=True)) == 0
    an, d = ziele()
    assert an == [] and "oh" not in d and d["h"].startswith("⚡ Nvidia"), "leise: nur in der Liste"
    stand = replace(chart_nachricht("📊 Zwischenstand 16:30 – Tesla"), art="start")
    assert k.nur_an(ich, stand)
    an, d = ziele()
    assert an == [] and d["an"] == ich, "auf diesem Handy abgeschaltet: nur in der Liste"
    assert k.nur_an(ich, stand, immer=True)
    assert ziele()[0] == ["Geraet1"], "ein eigener Kauf klingelt trotzdem"


def test_antwort_mit_allen_kerzenlaengen(aufbau):
    """Der große Chart: fünf Kerzenlängen in höchstens drei ntfy-Nachrichten. In einen Push passen sie nicht, dort fehlen sie."""
    n = chart_nachricht("🔎 Nvidia +1,0 %\nKurs 100 $")
    zufall = [100 + (i * 7919 % 97) / 13 for i in range(140)]
    df = pd.DataFrame({"open": zufall, "high": [z + 0.7 for z in zufall], "low": [z - 0.6 for z in zufall], "close": [z + 0.2 for z in zufall],
                       "volume": [1000.0 + i * 37 % 991 for i in range(140)]}, index=pd.date_range("2026-12-01 09:30", periods=140, freq="15min", tz="America/New_York"))
    n.rahmen = [replace(n.chart, kerzen=df, minuten=m, linien=[], marken=[]) for m in (15, 60, 1440)]
    kennung = anmelden(aufbau, Handy())
    aufbau.netz.kanal.clear()
    assert aufbau.k.antworten({"von": kennung, "name": "aktie", "offen": True}, n)
    assert len(aufbau.netz.kanal) <= 3 and all(len(v["message"].encode()) <= 4096 for v in aufbau.netz.kanal), "ntfy erlaubt 250 Nachrichten am Tag"
    d, = verlauf_lesen(aufbau)
    assert [c["m"] for c in d["cc"]] == [15, 60, 1440] and d["c"]["m"] == 5 and d["fr"] == "aktie"
    assert [len(base64.b64decode(c["k"])) // 10 for c in [d["c"], *d["cc"]]] == [100, 110, 110, 110]
    roh = push_inhalt(n, ADRESSE)
    assert len(roh) <= push.PUSH_GRENZE and "cc" not in json.loads(roh)["notification"]["data"]


def test_abmelden(aufbau):
    kennung = anmelden(aufbau, Handy())
    aufbau.k._aufnehmen(eintrag(aufbau.k, {"typ": "ab", "id": kennung}, "z"))
    aufbau.k.fragen()
    assert aufbau.k.abos == {}


# ---------------------------------------------------------------- Versand
def test_push_mit_chart_und_verlauf(aufbau):
    h = Handy()
    anmelden(aufbau, h)
    aufbau.netz.pushes.clear(); aufbau.netz.kanal.clear()
    n = chart_nachricht()
    assert aufbau.k.senden(n) == 1
    d = h.lesen(aufbau.netz.pushes[0][2])
    meldung = d["notification"]
    assert meldung["title"] == "⚡ Nvidia −1,2 % in 4 Minuten" and meldung["body"] == "Kurs 98,80 $" and meldung["tag"] == n.id
    c = meldung["data"]["c"]
    assert c["n"] == "Nvidia" and c["l"] == [["ziel", "Ziel", 101.0]] and c["p"][0][1] == "Nachricht 16:31" and meldung["data"]["l"] == "https://example.com/a"
    # Kerzen lassen sich wieder auspacken
    roh = base64.b64decode(c["k"])
    letzte = struct.unpack(">BHHHHB", roh[-10:])
    preis = c["u"] + letzte[4] / 65535 * (c["o"] - c["u"])
    assert len(roh) == 720 and preis == pytest.approx(float(n.chart.kerzen["close"].iloc[-1]), abs=0.001)
    # Derselbe Inhalt verschlüsselt im Datenkanal, ohne dass die ntfy-App davon etwas merkt
    v = aufbau.netz.kanal[0]
    assert v["topic"] == aufbau.k.s.thema_daten and v["kopf"]["Firebase"] == "no" and "Nvidia" not in v["message"]
    kennung, nr, anzahl, rest = v["message"].split(".", 3)
    assert (kennung, nr, anzahl) == (n.id, "1", "1")
    assert push.auspacken(push.unb64(rest), aufbau.k.s.kanal, "daten")[0]["h"] == meldung["title"]


@pytest.mark.parametrize("laenge", [10, 1500, 6000])
def test_push_passt_immer_in_4_kb(laenge):
    n = chart_nachricht("📊 Überschrift mit Umlauten äöü\n" + "Zeile mit € und 🟢 Emojis\n" * (laenge // 25))
    roh = push_inhalt(n, ADRESSE)
    d = json.loads(roh)
    assert len(roh) <= push.PUSH_GRENZE and d["notification"]["title"].startswith("📊 Überschrift")
    assert d["notification"]["data"].get("k", 0) == (1 if laenge > 1500 else 0) or laenge == 1500
    assert "h" not in d["notification"]["data"] and "x" not in d["notification"]["data"], "Text nicht doppelt"


def test_abgemeldete_handys_und_zu_grosse_nachrichten(aufbau):
    weg, da = Handy("https://web.push.apple.com/weg"), Handy("https://fcm.googleapis.com/fcm/send/da")
    anmelden(aufbau, weg, "a"); anmelden(aufbau, da, "b")
    aufbau.netz.pushes.clear()
    aufbau.netz.antworten = {weg.abo["endpoint"]: [410], da.abo["endpoint"]: [413, 201]}
    assert aufbau.k.senden(chart_nachricht()) == 1
    assert [a["endpoint"] for a in aufbau.k.abos.values()] == [da.abo["endpoint"]], "410 = Mitteilungen abgeschaltet"
    letzte = [p for p in aufbau.netz.pushes if p[0] == da.abo["endpoint"]][-1]
    assert "c" not in da.lesen(letzte[2])["notification"]["data"], "beim zweiten Versuch ohne Chart"


def test_push_dienst_kennt_das_neue_handy_noch_nicht(aufbau):
    """Die Anmeldung ist in einer halben Sekunde hier, Google kennt die Adresse aber manchmal erst später."""
    h = Handy("https://fcm.googleapis.com/fcm/send/neu")
    aufbau.netz.antworten = {h.abo["endpoint"]: [410, 404, 201]}
    kennung = anmelden(aufbau, h, neu=True)
    assert len(aufbau.netz.pushes) == 3 and kennung in aufbau.k.abos, "gerade erst gemeldet: nicht gleich hinauswerfen"
    aufbau.k.abos[kennung]["t"] -= 3600
    aufbau.netz.antworten = {h.abo["endpoint"]: [410]}
    assert aufbau.k.senden(chart_nachricht()) == 0 and len(aufbau.netz.pushes) == 4 and aufbau.k.abos == {}


def test_ein_handy_mit_stoerung_haelt_die_anderen_nicht_auf(aufbau, monkeypatch):
    a, b = Handy("https://web.push.apple.com/haengt"), Handy("https://web.push.apple.com/gut")
    anmelden(aufbau, a, "a"); anmelden(aufbau, b, "b")
    frei = threading.Event()
    monkeypatch.setattr(app_kanal.push, "push_senden", lambda abo, *_, **k: (frei.wait(20) and 201, "") if "haengt" in abo["endpoint"] else (201, ""))
    monkeypatch.setattr(app_kanal, "wait", lambda f, timeout: wait(f, 0.3))
    t0 = time.monotonic()
    assert aufbau.k.senden(chart_nachricht()) == 1 and time.monotonic() - t0 < 5
    frei.set()


def test_kategorien_abschalten_und_kurze_stoerung(aufbau):
    h = Handy()
    anmelden(aufbau, h, aus=["markt", "gibt-es-nicht"])
    aufbau.netz.pushes.clear()
    assert aufbau.k.senden(Nachricht("📈 Marktupdate 16:00\nNasdaq +0,1 %", "markt")) == 0 and aufbau.netz.pushes == []
    aufbau.netz.antworten = {h.abo["endpoint"]: [503, 503, 201]}
    assert aufbau.k.senden(Nachricht("🟢 JETZT LONG KAUFEN: Nvidia (NVDA)\nx", "kauf")) == 1 and len(aufbau.netz.pushes) == 3


def test_neuer_lauf_begruesst_nicht_noch_einmal(aufbau):
    """Jeder neue Lauf bekommt die abgelegten Anmeldungen noch einmal."""
    h = Handy()
    t = time.time()
    kennung = anmelden(aufbau, h, neu=True, t=t - 5)
    anmelden(aufbau, h, "n2", neu=True, t=t - 5)
    assert len(aufbau.netz.pushes) == 1, "schon bekannt"
    anmelden(aufbau, h, "n3", neu=True, t=t, aus=["markt"])
    assert len(aufbau.netz.pushes) == 2 and aufbau.k.abos[kennung]["aus"] == ["markt"], "in der App gerade neu eingeschaltet: noch einmal bestätigen"
    aufbau.k.abos.clear()
    anmelden(aufbau, h, "n4", neu=True, t=t - 3 * 86400)
    assert len(aufbau.netz.pushes) == 2 and kennung in aufbau.k.abos, "vor Tagen angemeldet: übernehmen, aber nicht mehr begrüßen"


def test_veraltete_anmeldung_von_einem_anderen_relay(aufbau):
    """War ein Relay beim Abmelden nicht erreichbar, liegt dort noch die alte Anmeldung."""
    h, t = Handy(), time.time()
    kennung = anmelden(aufbau, h, "neu", t=t - 50, aus=["markt"])
    anmelden(aufbau, h, "alt", t=t - 900)
    assert aufbau.k.abos[kennung]["aus"] == ["markt"], "die neuere gilt"
    aufbau.k._aufnehmen(eintrag(aufbau.k, {"typ": "ab", "id": kennung, "t": t - 20}, "ab"))
    aufbau.k.fragen()
    neu = AppKanal(CODE, ADRESSE, log=lambda t: None)               # auch nach einem Neustart
    neu._aufnehmen(eintrag(neu, {"typ": "abo", "abo": h.abo, "t": t - 50}, "neu"))
    assert neu.fragen() == [] and neu.abos == {}, "abgemeldet bleibt abgemeldet"
    neu._aufnehmen(eintrag(neu, {"typ": "abo", "abo": h.abo, "t": t}, "wieder"))
    assert neu.fragen() == [] and list(neu.abos) == [kennung], "später wieder angemeldet"
    aufbau.netz.antworten = {h.abo["endpoint"]: [410]}
    neu.senden(Nachricht("📈 Test", "markt"))
    neu._aufnehmen(eintrag(neu, {"typ": "abo", "abo": h.abo, "t": t}, "noch mal von einem anderen Relay"))
    assert neu.fragen() == [] and neu.abos == {}, "Mitteilungen abgeschaltet: nicht bei jedem Start neu versuchen"


def test_rueckweg_liest_bei_mehreren_relays_mit(aufbau):
    """Ein Relay fehlt, eines hat die Anmeldung schon liegen, danach kommt eine Frage bei beiden an."""
    from relay_nachbau import Relay
    a, b = Relay(), Relay()
    h = Handy()
    k = AppKanal(CODE, ADRESSE, relays=["ws://localhost:9", a.adresse, b.adresse], log=aufbau.protokoll.append)
    a.ablegen(eintrag(k, {"typ": "abo", "t": time.time() - 2 * 86400, "abo": h.abo}, "e1", "abo"))
    fremd = push.schluessel_aus_code("anderer code").absender
    a.ablegen({**eintrag(k, {"typ": "frage", "t": time.time(), "id": "h", "name": "news"}, "e0"), "pubkey": fremd})
    k.starten()
    try:
        assert k.weckruf.wait(5) and k.fragen() == [] and len(k.abos) == 1, "am Wochenende angemeldet, am Montag dabei"
        ende = time.monotonic() + 5
        while len(k.rueckweg.verbunden) < 2 and time.monotonic() < ende:
            pass
        frage = eintrag(k, {"typ": "frage", "t": time.time(), "id": "h1", "name": "jetzt"}, "e2", "frage")
        for relay in (a, b):
            relay.ablegen(frage)
        assert k.weckruf.wait(5)
        gefragt = k.fragen()
        k.weckruf.wait(0.3)
        assert [f["name"] for f in gefragt + k.fragen()] == ["jetzt"], "von zwei Relays, aber nur einmal"
    finally:
        k.beenden(); a.beenden(); b.beenden()


def test_unterschrift_wie_im_standard():
    """BIP 340: das erste Beispiel aus dem Standard, dazu Stichproben mit einer unabhängigen Prüfung."""
    from relay_nachbau import grund_zur_ablehnung
    drei = ec.derive_private_key(3, ec.SECP256K1())
    assert rueckweg.unterschreiben(drei, bytes(32), bytes(32)).hex().upper() == (
        "E907831F80848D1069A5371B402410364BDF1C5F8307B0084C55F1CE2DCA8215" "25F66A4A85EA8B71E482A74F382D2CE5EBEEE8FDB2172F477DF4900D310536C0")
    for i in range(12):
        geheim = push.schluessel_aus_code(CODE).hinweg if i % 2 else ec.generate_private_key(ec.SECP256K1())
        assert grund_zur_ablehnung(rueckweg.eintrag(geheim, f"fach-{i}", "Inhalt mit „Umlauten“ äöü €", 600, int(time.time()))) == ""


@pytest.fixture
def mit_relays(aufbau):
    """Dasselbe System, mit zwei Relays verbunden."""
    from relay_nachbau import Relay
    a, b = Relay(), Relay()
    k = AppKanal(CODE, ADRESSE, relays=[a.adresse, b.adresse], log=aufbau.protokoll.append)
    k.starten()
    ende = time.monotonic() + 5
    while len(k.rueckweg.verbunden) < 2 and time.monotonic() < ende:
        threading.Event().wait(0.01)
    aufbau.k, aufbau.relays = k, (a, b)
    yield aufbau
    k.beenden(); a.beenden(); b.beenden()


def abgelegt(relay, k: AppKanal, zweck: str) -> dict:
    """Fach -> Inhalt, wie ihn die App dort liest."""
    alle = {e["tags"][0][1]: push.auspacken(push.unb64(e["content"]), k.s.kanal, zweck) for e in relay.eintraege.values()}
    return {fach: d for fach, d in alle.items() if d is not None}


def test_startseite_und_antworten_gehen_ueber_die_relays(mit_relays):
    """ntfy.sh nimmt nur 250 Nachrichten am Tag an. Am 23.12.2026 waren sie um 16:41 Uhr aufgebraucht, und 15 Minuten lang kam nichts mehr an."""
    k, netz, (a, b) = mit_relays.k, mit_relays.netz, mit_relays.relays
    for i in range(20):
        assert k.stand({"l": f"Stand {i}"})
        assert k.antworten({"von": "h1", "name": "aktie", "offen": True}, Nachricht(f"🔎 Nvidia +{i} %", "antwort", "NVDA"))
    for relay in (a, b):
        assert abgelegt(relay, k, "stand")["stand"]["l"] == "Stand 19", "auch mehrere in derselben Sekunde: Der neueste bleibt liegen"
        antworten = abgelegt(relay, k, "daten")
        assert set(antworten) == {f"antwort-{i}" for i in range(app_kanal.FAECHER)}, "alte werden überschrieben"
        offen = json.dumps(list(relay.eintraege.values()))
        assert not any(geheim in offen for geheim in (k.s.thema_daten, k.s.thema_stand, CODE)), "die Namen der ntfy-Themen gehen niemanden etwas an"
        assert {d[0]["h"] for d in antworten.values()} == {f"🔎 Nvidia +{i} %" for i in range(8, 20)} and all(d[0]["an"] == "h1" for d in antworten.values())
        assert relay.abgelehnt == []
    assert [v["topic"] for v in netz.kanal] == [k.s.thema_stand], "über ntfy geht nur alle 15 Minuten einer mit"
    k._stand_ntfy -= app_kanal.STAND_NTFY_S
    k.stand({"l": "nach einer Viertelstunde"})
    k.stand({"l": "Feierabend", "aus": 1})
    assert len(netz.kanal) == 3 and notify.KONTINGENT.app == 3
    letzter = next(e for e in a.eintraege.values() if e["tags"][0][1] == "stand")
    assert int(letzter["tags"][1][1]) - letzter["created_at"] == 4 * 86400, "den letzten vor Feierabend sieht die App noch nach dem Wochenende"
    # Meldungen bleiben im Verlauf bei ntfy: Dort holt die App nach, was sie in den letzten 12 Stunden verpasst hat
    k.senden(Nachricht("📰 Nvidia: Testmeldung", "news", "NVDA"))
    assert netz.kanal[-1]["topic"] == k.s.thema_daten


def test_kalender_liegt_zwei_wochen_auf_den_relays(mit_relays):
    """Die App soll ihn auch am Wochenende und über die Feiertage finden, wenn das System schläft. ntfy bekommt davon nichts mit."""
    k, netz, relays = mit_relays.k, mit_relays.netz, mit_relays.relays
    assert k.kalender({"t": 1, "k": [{"d": "2027-01-27", "a": "z", "n": "Meta"}]}) and k.kalender({"t": 2, "k": []}) and k.stand({"l": "x"})
    for relay in relays:
        eintrag_dort = next(e for e in relay.eintraege.values() if e["tags"][0][1] == "kalender")
        assert abgelegt(relay, k, "kalender") == {"kalender": {"t": 2, "k": []}} and "stand" in abgelegt(relay, k, "stand")
        assert int(eintrag_dort["tags"][1][1]) - eintrag_dort["created_at"] == 14 * 86400 and "Meta" not in json.dumps(eintrag_dort)
    assert [v["topic"] for v in netz.kanal] == [k.s.thema_stand]


def test_statistik_liegt_neben_dem_kalender(mit_relays):
    k, relays = mit_relays.k, mit_relays.relays
    assert k.kalender({"t": 1, "k": []}) and k.statistik({"t": 5, "aktien": {"NVDA": {}}})
    for relay in relays:
        assert abgelegt(relay, k, "statistik") == {"statistik": {"t": 5, "aktien": {"NVDA": {}}}} and "kalender" in abgelegt(relay, k, "kalender")
        dort = next(e for e in relay.eintraege.values() if e["tags"][0][1] == "statistik")
        assert int(dort["tags"][1][1]) - dort["created_at"] == 14 * 86400


def test_kalender_laesst_sich_ohne_dauerlauf_hinlegen(mit_relays, monkeypatch, capsys):
    """Neben dem laufenden System her: Es legt nur die Termine hin. Fragen und Anmeldungen der Handys rührt es nicht an, und niemand bekommt eine Mitteilung."""
    import quellentest
    monkeypatch.setenv("NTFY_THEMA", CODE)
    cfg = {"benachrichtigung": {"app_adresse": ADRESSE, "app_relays": [r.adresse for r in mit_relays.relays]}}
    daten = {"t": 3, "bis": "2027-04-03", "k": [{"d": "2027-01-27", "a": "z", "n": "Meta", "s": "META"}]}
    assert quellentest.kalender_hinlegen(cfg, daten)
    for relay in mit_relays.relays:
        assert abgelegt(relay, mit_relays.k, "kalender") == {"kalender": daten} and len(relay.eintraege) == 1
    assert not mit_relays.netz.kanal and CODE not in capsys.readouterr().out
    assert not quellentest.kalender_hinlegen({"benachrichtigung": {"app_adresse": ADRESSE, "app_relays": []}}, daten, 0.1), "ohne Relay sagt es das"
    monkeypatch.setenv("NTFY_THEMA", "")
    assert not quellentest.kalender_hinlegen(cfg, daten), "ohne Code gibt es keine App"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node ist nicht installiert")
@pytest.mark.parametrize("panne", ["", "keine Antwort", "Antwort an das falsche Handy", "kein Kalender"])
def test_probe_handys_bekommen_alles_ueber_die_relays(mit_relays, monkeypatch, capsys, panne):
    """Der Probelauf auf GitHub fragt mit dem Programm der App. Fehlt dort etwas, muss er es merken."""
    import quellentest
    monkeypatch.setattr(quellentest, "ZWEI_HANDYS", quellentest.ZWEI_HANDYS.replace("0000);", "000);"))  # nicht so lange auf etwas warten, das nie kommt
    k, zustand = mit_relays.k, {"drin_app": {}}

    class Engine:
        app, stand_daten = k, staticmethod(lambda jetzt: {"dr": [{"an": "handy1"}]})
        _tagesbewegung, warten = staticmethod(lambda s, jetzt: (180.0, 0.01)), staticmethod(lambda s: k.weckruf.wait(s))

        def puls(self):
            k.weckruf.clear()
            for f in k.fragen():
                if f["name"] == "kauf":
                    zustand["drin_app"].setdefault(f["von"], {})["NVDA"] = {"trade": {"einsatz": f["d"]["g"], "hebel": 33}}
                elif f["name"] == "schein" and panne != "keine Antwort":
                    k.antworten({**f, "von": "handy2"} if "falsch" in panne else f, Nachricht("Dein Schein", "antwort", "NVDA", daten={"s": "NVDA", "r": "LONG", "ko": 170.5, "b": 169, "hs": "HSBC"}))

    Engine.zustand = zustand
    assert k.stand({"l": "offen"}) and (panne == "kein Kalender" or k.kalender({"t": 1, "bis": "2027-04-03", "k": [{"d": "2027-01-27", "a": "w", "n": "Fed"}]}))
    fehler, aus = quellentest.zwei_handys(Engine(), CODE), capsys.readouterr().out
    assert fehler == bool(panne), aus
    assert ("NICHT OK" in aus) == bool(panne) and "170" not in aus and CODE not in aus, "Preise und Code gehören nicht ins Protokoll"
    assert not [v for v in mit_relays.netz.kanal if v["topic"] == k.s.thema_daten], "die Antwort geht nicht über ntfy"


def test_nehmen_die_relays_nichts_an_geht_es_ueber_ntfy(mit_relays):
    k, netz, b = mit_relays.k, mit_relays.netz, mit_relays.relays[1]
    b.voll = "rate-limited: you are noting too much"
    frage = {"von": "h1", "name": "jetzt", "offen": True}
    k.rueckweg.ablegen = lambda *x, ablegen=k.rueckweg.ablegen: ablegen(*x, frist=0.3)
    for _ in range(2):
        assert k.antworten(frage, Nachricht("📍 Stand jetzt 17:05", "antwort"))
    assert [v["topic"] for v in netz.kanal] == [k.s.thema_daten] * 2, "eines von zweien genügt nicht: Vielleicht erreicht die App gerade dieses nicht"
    assert [t for t in mit_relays.protokoll if "nimmt etwas nicht an" in t] == [f"App: {b.adresse} nimmt etwas nicht an (rate-limited)"], "einmal genügt"
    # Dann hebt es bei ntfy den Rest des Tageslimits für die Meldungen auf
    notify.KONTINGENT.meldungen = app_kanal.NTFY_FUER_DIE_APP
    assert not k.antworten(frage, Nachricht("📍 Stand jetzt 17:06", "antwort")) and not k.stand({"l": "x"}) and len(netz.kanal) == 2
    k.senden(Nachricht("📰 Nvidia: Testmeldung", "news", "NVDA"))
    k.stand({"l": "Feierabend", "aus": 1})
    assert [v["topic"] for v in netz.kanal[2:]] == [k.s.thema_daten, k.s.thema_stand]


def test_tageslimit_bei_ntfy_erreicht(mit_relays, monkeypatch):
    """Wer die App offen hat, bekommt trotzdem alles. Und es fragt nicht immer wieder vergeblich nach."""
    k, (a, _), versuche = mit_relays.k, mit_relays.relays, []

    def voll(url, json=None, headers=None, timeout=None):
        versuche.append(json["topic"])
        return FakeAntwort(429, {"code": 42908, "http": 429, "error": "limit reached: daily message quota reached"})

    monkeypatch.setattr(app_kanal.requests, "post", voll)
    k.senden(Nachricht("📰 Nvidia: Testmeldung", "news", "NVDA"))
    assert notify.KONTINGENT.leer and versuche == [k.s.thema_daten], "nicht noch einmal versuchen"
    assert [d[0]["h"] for d in abgelegt(a, k, "daten").values()] == ["📰 Nvidia: Testmeldung"]
    k._stand_ntfy = -1e9
    assert k.stand({"l": "x"}) and len(versuche) == 1
    assert "App-Datenkanal: HTTP 429, Tageslimit erreicht" in mit_relays.protokoll


def test_startseite_nur_im_datenkanal(aufbau):
    aufbau.k.gerade_geoeffnet = True
    aufbau.k.stand({"l": "US-Börse offen bis 22:00"})
    v = aufbau.netz.kanal[-1]
    assert v["topic"] == aufbau.k.s.thema_stand and aufbau.netz.pushes == [] and not aufbau.k.gerade_geoeffnet
    d = push.auspacken(push.unb64(v["message"]), aufbau.k.s.kanal, "stand")
    assert d["a"] == "stand" and d["l"].startswith("US-Börse") and abs(d["t"] - time.time()) < 5
    assert d["d"] == []
    kennung = anmelden(aufbau, Handy())
    aufbau.k.stand({})
    d = push.auspacken(push.unb64(aufbau.netz.kanal[-1]["message"]), aufbau.k.s.kanal, "stand")
    assert d["d"] == [kennung[:6]], "daran sieht die App, dass ihr Handy angemeldet ist"


def test_alter_stand_ueberholt_nie_den_neuen(aufbau):
    """Zwei Stände gehen fast gleichzeitig hinaus, jeder in seinem eigenen Thread. Sonst wäre ein gerade eingetragener Kauf plötzlich wieder weg."""
    t = time.time()
    for versatz, text in ((0.5, "mit dem Kauf"), (0.2, "von davor"), (0.51, "gleich danach")):
        assert aufbau.k.stand({"t": t + versatz, "l": text})
    da = [push.auspacken(push.unb64(v["message"]), aufbau.k.s.kanal, "stand")["l"] for v in aufbau.netz.kanal]
    assert da == ["mit dem Kauf", "gleich danach"]


def test_startseite_passt_immer_in_eine_nachricht(aufbau):
    """Auch mit vielen Aktien, offenen Trades und langen Texten (ntfy erlaubt 4096 Zeichen)."""
    import random
    r = random.Random(1)
    werte = [{"s": f"AKTIE{i}", "n": f"Lange Firma Nummer {i}", "k": round(r.uniform(50, 900), 2), "v": round(r.uniform(-.05, .05), 4),
              "m": [round(r.uniform(50, 900), 2) for _ in range(20)], "l": round(r.uniform(50, 900), 2), "h": round(r.uniform(50, 900), 2),
              "x": 75, "r": "LONG", "f": f"fehlt noch: Ausbruch über {r.uniform(50, 900):.2f} $, Rückenwind vom Gesamtmarkt", "z": 2}
             for i in range(24)]
    aufbau.k.stand({"l": "US-Börse offen bis 22:00", "w": werte})
    v = aufbau.netz.kanal[-1]
    assert len(v["message"]) <= 4000 and len(aufbau.netz.kanal) == 1
    d = push.auspacken(push.unb64(v["message"]), aufbau.k.s.kanal, "stand")
    assert [w["s"] for w in d["w"]] == [w["s"] for w in werte] and d["w"][0]["m"] in ([], werte[0]["m"][1::2], werte[0]["m"][3::4], werte[0]["m"])


# ---------------------------------------------------------------- ntfy mit Bild
def test_ntfy_schickt_den_chart_als_bild(monkeypatch):
    from signal_system import notify
    monkeypatch.setenv("NTFY_THEMA", "boersen-test")
    monkeypatch.setattr(notify.time, "sleep", lambda s: None)
    posts, status = [], [200]

    def post(url, json=None, data=None, headers=None, timeout=None):
        posts.append(SimpleNamespace(url=url, json=json, data=data, kopf=headers))
        return FakeAntwort(status[0] if data else 200, {"id": "x"})

    monkeypatch.setattr(notify.requests, "post", post)

    def klar(kopfzeile):
        assert kopfzeile.isascii() and kopfzeile.startswith("=?UTF-8?B?") and kopfzeile.endswith("?=")
        return base64.b64decode(kopfzeile[10:-2]).decode().replace("\\n", "\n")

    n = chart_nachricht("⚡ Nvidia −1,2 % in 4 Minuten\nKurs 98,80 $\nheute −1,4 %")
    assert notify.sende(n, {}) and len(posts) == 1
    p = posts[0]
    assert p.url == "https://ntfy.sh/boersen-test" and p.data.startswith(b"\x89PNG") and p.kopf["Filename"] == "chart.png"
    assert klar(p.kopf["Title"]) == "⚡ Nvidia −1,2 % in 4 Minuten" and klar(p.kopf["Message"]) == "Kurs 98,80 $\nheute −1,4 %"
    assert p.kopf["Priority"] == "4" and json.loads(p.kopf["Actions"])[0]["url"] == "https://example.com/a"

    posts.clear(); status[0] = 413  # Bild abgelehnt: Text kommt trotzdem
    assert notify.sende(n, {}) and len(posts) == 2 and posts[1].json["message"].startswith("Kurs 98,80 $") and posts[1].json["priority"] == 4

    posts.clear(); status[0] = 200  # langer Text: erster Teil am Bild, Rest danach, nichts geht verloren
    lang = "\n\n".join(f"Absatz {i}: " + "ä" * 300 for i in range(12))
    assert notify.sende(chart_nachricht("📊 Bericht\n" + lang), {}) and len(posts) > 2
    erster = klar(posts[0].kopf["Message"])
    assert len(erster.encode()) <= notify.MIT_BILD_GRENZE and max(len(v) for v in posts[0].kopf.values()) < 8000
    assert "\n\n".join([erster] + [x.json["message"] for x in posts[1:]]) == lang
    assert all(x.json["priority"] == 3 for x in posts[1:])


def test_uebersicht_als_bild_und_kaputtes_bild(monkeypatch, capsys):
    werte = [("Nvidia", 0.021), ("Apple", -0.004), ("Tesla", 0.0), ("Meta", -0.013)]
    n = Nachricht("📈 Marktupdate\nx", "markt", liste=("Marktupdate", "22.12. 16:00 · heute", werte, [("Nasdaq", 0.003)]))
    assert n.bild.startswith(b"\x89PNG") and not n.eilig
    assert n.fuer_app()["b"]["w"][0] == ["Nvidia", 0.021]
    kaputt = Nachricht("x\ny", "alarm", chart=SimpleNamespace(png=lambda: 1 / 0))
    assert kaputt.bild is None and "Bild nicht möglich" in capsys.readouterr().out


def test_app_adresse_aus_dem_repository():
    from signal_system.notify import app_adresse
    assert app_adresse({}, {"GITHUB_REPOSITORY": "MaxMuster/boerse"}) == "https://maxmuster.github.io/boerse/"
    assert app_adresse({}, {}) == "" and app_adresse({"benachrichtigung": {"app_adresse": "aus"}}, {"GITHUB_REPOSITORY": "a/b"}) == ""
    assert app_adresse({"benachrichtigung": {"app_adresse": "https://app.example.com"}}, {}) == "https://app.example.com/"
    assert datetime.now(timezone.utc).tzinfo and BERLIN


def test_staende_im_selben_augenblick_haben_eine_reihenfolge(monkeypatch):
    """Tragen zwei Handys gleichzeitig einen Kauf ein, gehen zwei Stände fast zugleich raus. Der ältere darf den neueren nie verdrängen."""
    monkeypatch.setattr(app_kanal, "_uhr", {"zuletzt": 0.0, "sperre": threading.Lock()})
    monkeypatch.setattr(app_kanal.time, "time", lambda: 1000.004)
    assert [app_kanal.jetzt_genau() for _ in range(3)] == [1000.0, 1000.01, 1000.02]
    monkeypatch.setattr(app_kanal.time, "time", lambda: 1001.0)
    assert app_kanal.jetzt_genau() == 1001.0
