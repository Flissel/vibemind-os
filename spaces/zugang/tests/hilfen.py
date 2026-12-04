"""Gemeinsame Hilfen der Tests: Test-Schluesselpaar, Token bauen, Speicher im Gedaechtnis."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

AUSSTELLER = "https://anmeldung.example.invalid/auth/v1"
ZIELGRUPPE = "authenticated"
KID = "test-kid-1"


class Schluesselpaar:
    """Ein P-256-Paar samt JWKS, wie es die Supabase veroeffentlicht."""

    def __init__(self, kid: str = KID) -> None:
        self.kid = kid
        self.privat = ec.generate_private_key(ec.SECP256R1())
        jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(self.privat.public_key()))
        jwk.update({"kid": kid, "alg": "ES256", "use": "sig"})
        self.jwks = {"keys": [jwk]}
        self.oeffentlich_pem = self.privat.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def token(self, sub: str = "11111111-1111-4111-8111-111111111111", *, ablauf_in: float = 3600,
              jetzt: float | None = None, kid: str | None = None, weglassen: tuple[str, ...] = (),
              **angaben: object) -> str:
        jetzt = time.time() if jetzt is None else jetzt
        inhalt: dict = {"sub": sub, "iss": AUSSTELLER, "aud": ZIELGRUPPE, "exp": int(jetzt + ablauf_in),
                        "email": "person@example.invalid", "role": "authenticated"}
        inhalt.update(angaben)
        for name in weglassen:
            inhalt.pop(name, None)
        return jwt.encode(inhalt, self.privat, algorithm="ES256", headers={"kid": kid or self.kid})


def _b64(daten: bytes) -> str:
    return base64.urlsafe_b64encode(daten).rstrip(b"=").decode("ascii")


def roh_token(kopf: dict, inhalt: dict, geheimnis: bytes | None) -> str:
    """Baut ein Token von Hand: mit HMAC-SHA256 ueber `geheimnis` oder ohne Unterschrift."""
    teil = _b64(json.dumps(kopf).encode()) + "." + _b64(json.dumps(inhalt).encode())
    if geheimnis is None:
        return teil + "."
    return teil + "." + _b64(hmac.new(geheimnis, teil.encode("ascii"), hashlib.sha256).digest())


def gueltiger_inhalt(sub: str = "11111111-1111-4111-8111-111111111111") -> dict:
    return {"sub": sub, "iss": AUSSTELLER, "aud": ZIELGRUPPE, "exp": int(time.time()) + 3600}
