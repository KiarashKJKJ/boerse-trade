"""Stellt eine https-Adresse mit eigenem Namen vor einen Server auf diesem Rechner. Der iPhone-Simulator braucht das: Für
„localhost“ gelten in Safari Sonderregeln, zum Beispiel bei Cookies. Im echten Betrieb liegt die App unter einem richtigen Namen."""
from __future__ import annotations

import asyncio
import ssl
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def zertifikate(rechner: str, ordner: Path) -> tuple[Path, Path]:
    """Zertifikat für den Namen, unterschrieben von einer eigenen Stelle. Beides entsteht bei jedem Test neu.
    Rückgabe: (Stelle, der das Gerät vertrauen soll, Zertifikat samt Schlüssel für den Server)"""
    jetzt = datetime.now(timezone.utc)

    def ausstellen(name: str, schluessel, aussteller, unterschrift, ist_stelle: bool, *zusatz):
        bau = (x509.CertificateBuilder().subject_name(name := x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
               .issuer_name(aussteller or name).public_key(schluessel.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(jetzt - timedelta(days=1)).not_valid_after(jetzt + timedelta(days=30))
               .add_extension(x509.BasicConstraints(ca=ist_stelle, path_length=None), critical=True))
        for z in zusatz:
            bau = bau.add_extension(z, critical=False)
        return bau.sign(unterschrift, hashes.SHA256())

    k_stelle, k_server = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    stelle = ausstellen("Nur für den Test", k_stelle, None, k_stelle, True, x509.SubjectKeyIdentifier.from_public_key(k_stelle.public_key()))
    server = ausstellen(rechner, k_server, stelle.subject, k_stelle, False, x509.SubjectAlternativeName([x509.DNSName(rechner)]),
                        x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), x509.AuthorityKeyIdentifier.from_issuer_public_key(k_stelle.public_key()))
    pem = serialization.Encoding.PEM
    (ordner / "stelle.pem").write_bytes(stelle.public_bytes(pem))
    (ordner / "server.pem").write_bytes(server.public_bytes(pem) + k_server.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return ordner / "stelle.pem", ordner / "server.pem"


async def _reichen(von: asyncio.StreamReader, an: asyncio.StreamWriter) -> None:
    try:
        while daten := await von.read(65536):
            an.write(daten)
            await an.drain()
    except (OSError, ssl.SSLError):
        pass  # eine Seite hat aufgelegt
    finally:
        an.close()


def davor(port: int, zertifikat: Path) -> int:
    """Nimmt verschlüsselte Verbindungen an und reicht sie an den Port weiter (Webseiten, Datenströme, WebSockets). Rückgabe: neuer Port"""
    kontext = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    kontext.load_cert_chain(zertifikat)
    schleife, bereit, ergebnis = asyncio.new_event_loop(), threading.Event(), []

    async def annehmen(l_aussen, s_aussen):
        try:
            l_innen, s_innen = await asyncio.open_connection("localhost", port)
        except OSError:
            return s_aussen.close()
        await asyncio.gather(_reichen(l_aussen, s_innen), _reichen(l_innen, s_aussen))

    async def starten():
        server = await asyncio.start_server(annehmen, "127.0.0.1", 0, ssl=kontext)
        ergebnis.append(server.sockets[0].getsockname()[1])
        bereit.set()
        await server.serve_forever()

    threading.Thread(target=schleife.run_until_complete, args=(starten(),), daemon=True).start()
    if not bereit.wait(10):
        raise RuntimeError("Der verschlüsselte Zugang startet nicht")
    return ergebnis[0]
