"""Verschlüsselung für die eigene App: Web-Push direkt an Apple/Google und der Datenkanal über ntfy.

Alles wird aus dem Code abgeleitet, den du in der App eingibst (= der Name des ntfy-Themas). Es braucht
also kein weiteres Geheimnis. Öffentlich sichtbar ist nur der öffentliche Schlüssel für den Push-Versand.

  Code ──PBKDF2 (600.000 Runden)──► Hauptschlüssel ──HKDF──► Kanal, Speicher, Push-Schlüssel, Themen-Namen

Standards: RFC 8291/8188 (Inhalt verschlüsseln), RFC 8292 (VAPID, Absender ausweisen), RFC 8030 (Versand).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import struct
import time
import zlib
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlsplit

import requests
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF, HKDFExpand

SALZ = b"boersen-signal/app/v1"
RUNDEN = 600_000
KURVE = ec.SECP256R1()
ORDNUNG = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
ORDNUNG_K1 = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141  # Kurve secp256k1 (Relays)
# Kontaktangabe, die der Standard verlangt – bewusst allgemein, keine persönlichen Daten
KONTAKT = "mailto:noreply@example.com"
PUSH_GRENZE = 3990  # Klartext je Push-Nachricht (4096 minus Verschlüsselung)
TEIL = 3900         # Zeichen je ntfy-Nachricht im Datenkanal (Grenze dort: 4096 Bytes)
# Nur echte Push-Dienste der Browser anschreiben, nie eine beliebige Adresse aus einer Anmeldung
PUSH_HOSTS = re.compile(r"(?:[\w-]+\.)*(?:push\.apple\.com|fcm\.googleapis\.com|push\.services\.mozilla\.com|"
                        r"notify\.windows\.com)")


def b64(daten: bytes) -> str:
    return base64.urlsafe_b64encode(daten).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hkdf(schluessel: bytes, zweck: str, laenge: int = 32) -> bytes:
    return HKDF(hashes.SHA256(), laenge, salt=None, info=zweck.encode()).derive(schluessel)


@dataclass(frozen=True)
class Schluessel:
    kanal: bytes            # Nachrichten im Datenkanal (App <-> System)
    speicher: bytes         # angemeldete Handys im Zustand (das Repository ist öffentlich)
    vapid: ec.EllipticCurvePrivateKey
    vapid_oeffentlich: str
    thema_daten: str        # ntfy-Thema: System -> App (Verlauf)
    thema_stand: str        # ntfy-Thema: System -> App (Startseite, nur der neueste Stand zählt)
    absender: str           # damit unterschreibt die App ihre Einträge für das System (Anmeldung, Fragen)
    hinweg: ec.EllipticCurvePrivateKey  # damit unterschreibt das System, was es für die App auf den Relays bereitlegt
    pruefwert: str          # damit die App einen Tippfehler im Code sofort erkennt


@lru_cache(maxsize=4)
def schluessel_aus_code(code: str) -> Schluessel:
    haupt = hashlib.pbkdf2_hmac("sha256", code.encode(), SALZ, RUNDEN)
    vapid = ec.derive_private_key(int.from_bytes(_hkdf(haupt, "vapid", 48), "big") % (ORDNUNG - 1) + 1, KURVE)
    saat = _hkdf(haupt, "rueckweg", 48)  # aus ihr errechnet die App auch, woran sie das System erkennt (rueckweg.js)
    app, system = (ec.derive_private_key(int.from_bytes(s, "big") % (ORDNUNG_K1 - 1) + 1, ec.SECP256K1()) for s in (saat, _hkdf(saat, "hinweg", 48)))
    return Schluessel(kanal=_hkdf(haupt, "kanal"), speicher=_hkdf(haupt, "speicher"), vapid=vapid,
                      vapid_oeffentlich=b64(_punkt(vapid.public_key())),
                      thema_daten="bs-" + b64(_hkdf(haupt, "thema-daten", 18)),
                      thema_stand="bs-" + b64(_hkdf(haupt, "thema-stand", 18)),
                      absender=f"{app.public_key().public_numbers().x:064x}", hinweg=system,
                      pruefwert=b64(_hkdf(haupt, "pruefwert", 9)))


def _punkt(k: ec.EllipticCurvePublicKey) -> bytes:
    return k.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


# ---------------------------------------------------------------- Datenkanal (AES-256-GCM)
def einpacken(daten, schluessel: bytes, zweck: str) -> bytes:
    """JSON -> komprimiert -> verschlüsselt. `zweck` verhindert, dass eine Nachricht woanders gilt."""
    roh = json.dumps(daten, ensure_ascii=False, separators=(",", ":")).encode()
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)
    nonce = os.urandom(12)
    return nonce + AESGCM(schluessel).encrypt(nonce, packer.compress(roh) + packer.flush(), zweck.encode())


def auspacken(paket: bytes, schluessel: bytes, zweck: str, grenze: int = 200_000):
    """Gegenstück zu einpacken. None, wenn die Nachricht nicht mit unserem Schlüssel gemacht wurde."""
    try:
        roh = AESGCM(schluessel).decrypt(paket[:12], paket[12:], zweck.encode())
        entpacker = zlib.decompressobj(-15)
        text = entpacker.decompress(roh, grenze)
        return None if entpacker.unconsumed_tail else json.loads(text)
    except (InvalidTag, ValueError, zlib.error):
        return None


def in_teile(paket: bytes, kennung: str) -> list[str]:
    """ntfy nimmt höchstens 4096 Bytes je Nachricht: lange Inhalte als „kennung.nr.anzahl.inhalt“."""
    text = b64(paket)
    stuecke = [text[i:i + TEIL] for i in range(0, len(text), TEIL)] or [""]
    return [f"{kennung}.{nr}.{len(stuecke)}.{s}" for nr, s in enumerate(stuecke, 1)]


# ---------------------------------------------------------------- Web-Push
def _expand(schluessel: bytes, info: bytes, laenge: int) -> bytes:
    return HKDFExpand(hashes.SHA256(), laenge, info).derive(schluessel)


def _hmac(schluessel: bytes, daten: bytes) -> bytes:
    h = hmac.HMAC(schluessel, hashes.SHA256())
    h.update(daten)
    return h.finalize()


def verschluesseln(inhalt: bytes, p256dh: str, auth: str, absender: ec.EllipticCurvePrivateKey | None = None,
                   salz: bytes | None = None) -> bytes:
    """Inhalt so verschlüsseln, dass nur das eine Handy ihn lesen kann (RFC 8291, aes128gcm)."""
    empfaenger = unb64(p256dh)
    absender = absender or ec.generate_private_key(KURVE)
    salz = salz or os.urandom(16)
    eigener = _punkt(absender.public_key())
    geheim = absender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(KURVE, empfaenger))
    ikm = _expand(_hmac(unb64(auth), geheim), b"WebPush: info\0" + empfaenger + eigener, 32)
    prk = _hmac(salz, ikm)
    cek = _expand(prk, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _expand(prk, b"Content-Encoding: nonce\0", 12)
    return salz + struct.pack(">LB", 4096, len(eigener)) + eigener + AESGCM(cek).encrypt(nonce, inhalt + b"\x02", None)


_JWT: dict[tuple[str, str], tuple[float, str]] = {}


def vapid_kopf(endpunkt: str, s: Schluessel, jetzt: float | None = None) -> str:
    """Ausweis des Absenders. Wird je Push-Dienst mehrere Stunden wiederverwendet (Apple verlangt das)."""
    teile = urlsplit(endpunkt)
    ziel = f"{teile.scheme}://{teile.netloc}"
    jetzt = time.time() if jetzt is None else jetzt
    bis, token = _JWT.get((ziel, s.vapid_oeffentlich), (0.0, ""))
    if jetzt > bis - 3600:
        bis = jetzt + 12 * 3600
        kopf = b64(b'{"typ":"JWT","alg":"ES256"}')
        inhalt = b64(json.dumps({"aud": ziel, "exp": int(bis), "sub": KONTAKT}, separators=(",", ":")).encode())
        r, sig = decode_dss_signature(s.vapid.sign(f"{kopf}.{inhalt}".encode(), ec.ECDSA(hashes.SHA256())))
        token = f"{kopf}.{inhalt}.{b64(r.to_bytes(32, 'big') + sig.to_bytes(32, 'big'))}"
        _JWT[(ziel, s.vapid_oeffentlich)] = (bis, token)
    return f"vapid t={token}, k={s.vapid_oeffentlich}"


def gueltiges_abo(abo: dict) -> bool:
    """Prüft eine Anmeldung aus der App, bevor sie gespeichert wird."""
    try:
        teile = urlsplit(str(abo["endpoint"]))
        punkt, auth = unb64(str(abo["p256dh"])), unb64(str(abo["auth"]))
        ec.EllipticCurvePublicKey.from_encoded_point(KURVE, punkt)
    except (KeyError, TypeError, ValueError):
        return False
    return (teile.scheme == "https" and bool(PUSH_HOSTS.fullmatch(teile.netloc)) and len(auth) == 16
            and len(str(abo["endpoint"])) < 1500)


def push_senden(abo: dict, inhalt: bytes, s: Schluessel, eilig: bool = True, ttl: int = 4 * 3600,
                sitzung: requests.Session | None = None) -> tuple[int, str]:
    """Schickt eine Push-Nachricht. Rückgabe: (Statuscode, Grund bei Fehler); 201 = angenommen, 0 = keine Verbindung."""
    kopf = {"Authorization": vapid_kopf(abo["endpoint"], s), "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream", "TTL": str(ttl), "Urgency": "high" if eilig else "normal"}
    try:
        r = (sitzung or requests).post(abo["endpoint"], data=verschluesseln(inhalt, abo["p256dh"], abo["auth"]),
                                       headers=kopf, timeout=15)
    except requests.RequestException as e:
        return 0, type(e).__name__
    grund = ""
    if r.status_code >= 300:
        try:
            grund = str(r.json().get("reason") or "")          # Apple
        except (ValueError, AttributeError):
            grund = re.sub(r"<[^>]*>|\s+", " ", r.text).strip()  # Google
    return r.status_code, grund[:80]
