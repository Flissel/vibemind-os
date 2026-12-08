"""Testhilfen fuer TLS ohne Netz: eine kleine Kette, je Testlauf neu erzeugt, und ein https-Dienst auf 127.0.0.1.

Die Kette stellt den Fall vom 08.12.2026 nach:

    Wurzel A (gilt)  <-  Stelle B (Querzertifikat, von A unterschrieben)  <-  Blatt fuer 127.0.0.1

Vom Querzertifikat gibt es zwei Ausgaben mit demselben Namen und demselben Schluessel: eine gueltige,
die der Dienst mitschickt, und eine abgelaufene, wie Windows sie im Speicher CA ablegt. Liegt die
abgelaufene im Vertrauensspeicher, nimmt OpenSSL 1.1 sie statt der mitgeschickten.

Nichts davon liegt im Repo: Schluessel und Zertifikate entstehen im Speicher, der Dienst bekommt sie
in den Ordner des Tests. `windows_nachstellen` ersetzt `sys.platform` und `ssl.enum_certificates`,
damit die Tests auf jedem System dasselbe pruefen.
"""
from __future__ import annotations

import contextlib
import datetime
import http.server
import ipaddress
import ssl
import sys
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

SERVER = "1.3.6.1.5.5.7.3.1"   # Zweck "Server-Anmeldung", wie ssl.Purpose.SERVER_AUTH.oid
MAIL = "1.3.6.1.5.5.7.3.4"     # Zweck "Mail-Schutz": gilt nicht fuer einen Server

Eintrag = tuple[bytes, str, Any]   # wie ssl.enum_certificates: (Zertifikat, Kodierung, Vertrauen)


@dataclass(frozen=True)
class Kette:
    wurzel: bytes            # DER: Wurzel A, gilt
    quer_gueltig: bytes      # DER: Stelle B von A unterschrieben, gilt
    quer_abgelaufen: bytes   # DER: Stelle B von A unterschrieben, abgelaufen (gleicher Name, gleicher Schluessel)
    alte_wurzel: bytes       # DER: eine eigene Wurzel, abgelaufen
    fremde_wurzel: bytes     # DER: eine eigene Wurzel, gilt, hat nichts hiervon unterschrieben
    dienst_pem: bytes        # PEM: Blatt und gueltiges Querzertifikat, so schickt der Dienst sie
    schluessel_pem: bytes    # PEM: Schluessel des Blatts


def kette_bauen() -> Kette:
    """Erzeugt die Kette. Ohne das Paket `cryptography` wird der Test uebersprungen."""
    pytest.importorskip("cryptography")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    jetzt = datetime.datetime.now(datetime.timezone.utc)
    tag = datetime.timedelta(days=1)
    gilt = (jetzt - tag, jetzt + 30 * tag)
    vorbei = (jetzt - 400 * tag, jetzt - 30 * tag)

    def name(text: str) -> x509.Name:
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])

    def ausstellen(wer: str, schluessel: ec.EllipticCurvePrivateKey, von_wem: str,
                   mit: ec.EllipticCurvePrivateKey, zeit: tuple[datetime.datetime, datetime.datetime],
                   stelle: bool) -> x509.Certificate:
        bau = (x509.CertificateBuilder()
               .subject_name(name(wer)).issuer_name(name(von_wem))
               .public_key(schluessel.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(zeit[0]).not_valid_after(zeit[1])
               .add_extension(x509.BasicConstraints(ca=stelle, path_length=None), critical=True)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(schluessel.public_key()), critical=False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(mit.public_key()), critical=False)
               .add_extension(x509.KeyUsage(
                   digital_signature=not stelle, content_commitment=False, key_encipherment=False,
                   data_encipherment=False, key_agreement=False, key_cert_sign=stelle, crl_sign=stelle,
                   encipher_only=False, decipher_only=False), critical=True))
        if not stelle:
            bau = (bau.add_extension(x509.SubjectAlternativeName(
                       [x509.IPAddress(ipaddress.ip_address("127.0.0.1")), x509.DNSName("localhost")]), critical=False)
                   .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False))
        return bau.sign(mit, hashes.SHA256())

    def neu() -> ec.EllipticCurvePrivateKey:
        return ec.generate_private_key(ec.SECP256R1())

    def der(zertifikat: x509.Certificate) -> bytes:
        return zertifikat.public_bytes(serialization.Encoding.DER)

    def pem(zertifikat: x509.Certificate) -> bytes:
        return zertifikat.public_bytes(serialization.Encoding.PEM)

    a, b, blatt, alt, fremd = neu(), neu(), neu(), neu(), neu()
    quer_gueltig = ausstellen("Test Stelle B", b, "Test Wurzel A", a, gilt, stelle=True)
    return Kette(
        wurzel=der(ausstellen("Test Wurzel A", a, "Test Wurzel A", a, gilt, stelle=True)),
        quer_gueltig=der(quer_gueltig),
        quer_abgelaufen=der(ausstellen("Test Stelle B", b, "Test Wurzel A", a, vorbei, stelle=True)),
        alte_wurzel=der(ausstellen("Test Alte Wurzel", alt, "Test Alte Wurzel", alt, vorbei, stelle=True)),
        fremde_wurzel=der(ausstellen("Test Fremde Wurzel", fremd, "Test Fremde Wurzel", fremd, gilt, stelle=True)),
        dienst_pem=pem(ausstellen("127.0.0.1", blatt, "Test Stelle B", b, gilt, stelle=False)) + pem(quer_gueltig),
        schluessel_pem=blatt.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()),
    )


def eintrag(zertifikat: bytes, vertrauen: Any = True, kodierung: str = "x509_asn") -> Eintrag:
    """Ein Eintrag, wie `ssl.enum_certificates` ihn liefert. `vertrauen` ist True (gilt fuer alles) oder eine
    Menge von Zwecken."""
    return (zertifikat, kodierung, vertrauen)


def windows_nachstellen(monkeypatch: pytest.MonkeyPatch, *, root: Sequence[Eintrag] | BaseException,
                        ca: Sequence[Eintrag] = ()) -> list[str]:
    """Stellt Windows mit zwei Zertifikatsspeichern nach. Zurueck kommt die Liste der Speicher, die danach
    abgefragt wurden (sie waechst mit). Ist `root` eine Ausnahme, wirft die Abfrage von ROOT sie."""
    gefragt: list[str] = []

    def aufzaehlen(speicher: str) -> list[Eintrag]:
        gefragt.append(speicher)
        inhalt = {"ROOT": root, "CA": ca}.get(speicher, ())
        if isinstance(inhalt, BaseException):
            raise inhalt
        return list(inhalt)

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ssl, "enum_certificates", aufzaehlen, raising=False)
    return gefragt


class _Seite(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        self.server.gesehen.append((self.path, self.headers.get("Authorization")))  # type: ignore[attr-defined]
        koerper: bytes = self.server.koerper  # type: ignore[attr-defined]
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(koerper)))
        self.end_headers()
        self.wfile.write(koerper)

    def log_message(self, *_: object) -> None:
        return


@dataclass
class HttpsDienst:
    adresse: str                           # https://127.0.0.1:<port>
    gesehen: list[tuple[str, str | None]]  # (Weg, Authorization) je Anfrage, die den Dienst erreicht hat


@contextlib.contextmanager
def https_dienst(kette: Kette, ordner: Path, koerper: bytes = b'{"ok": true}') -> Iterator[HttpsDienst]:
    """Ein https-Dienst auf 127.0.0.1, der Blatt und gueltiges Querzertifikat schickt und auf jedes GET mit 200
    und `koerper` antwortet."""
    ordner.mkdir(parents=True, exist_ok=True)
    zertifikat, schluessel = ordner / "dienst.pem", ordner / "dienst.key"
    zertifikat.write_bytes(kette.dienst_pem)
    schluessel.write_bytes(kette.schluessel_pem)
    seite = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    seite.load_cert_chain(str(zertifikat), str(schluessel))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Seite)
    server.daemon_threads = True
    server.gesehen, server.koerper = [], koerper  # type: ignore[attr-defined]
    server.socket = seite.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield HttpsDienst(f"https://127.0.0.1:{server.server_address[1]}", server.gesehen)  # type: ignore[attr-defined]
    finally:
        server.shutdown()
        server.server_close()
