"""Eine Anmeldung der Supabase an der Unterschrift pruefen.

Angenommen wird nur ES256 mit einem Schluessel aus dem JWKS der Supabase. Das gemeinsame
Geheimnis (HS256), das die Supabase daneben noch kennt, wird hier bewusst nicht akzeptiert:
Andere Dienste besitzen es und koennten sonst Anmeldungen selbst ausstellen.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable

import jwt

_SPIEL_SEKUNDEN = 30
_HOLEN_ABSTAND_SEKUNDEN = 60
_MAX_LAENGE = 8192
_KENNUNG = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class AnmeldungUngueltig(Exception):
    """Die Anmeldung ist unbekannt, abgelaufen oder falsch unterschrieben."""


@dataclass(frozen=True)
class Konto:
    kennung: str
    ablauf: int
    mail: str | None


class Pruefer:
    def __init__(self, aussteller: str, zielgruppe: str, schluessel_holen: Callable[[], dict],
                 uhr: Callable[[], float] = time.time) -> None:
        self._aussteller = aussteller
        self._zielgruppe = zielgruppe
        self._schluessel_holen = schluessel_holen
        self._uhr = uhr
        self._schluessel: dict[str, object] = {}
        self._zuletzt_geholt: float | None = None

    def _holen(self) -> None:
        jetzt = self._uhr()
        if self._zuletzt_geholt is not None and jetzt - self._zuletzt_geholt < _HOLEN_ABSTAND_SEKUNDEN:
            return
        self._zuletzt_geholt = jetzt
        try:
            daten = self._schluessel_holen()
            eintraege = daten.get("keys", []) if isinstance(daten, dict) else []
        except Exception:  # noqa: BLE001 - jede Stoerung beim Holen heisst nur: keine neuen Schluessel
            return
        neu: dict[str, object] = {}
        for eintrag in eintraege:
            if not isinstance(eintrag, dict) or eintrag.get("kty") != "EC" or eintrag.get("crv") != "P-256":
                continue
            kid = eintrag.get("kid")
            if not isinstance(kid, str) or not kid:
                continue
            try:
                neu[kid] = jwt.PyJWK(eintrag, algorithm="ES256").key
            except Exception:  # noqa: BLE001 - ein kaputter Eintrag macht die anderen nicht ungueltig
                continue
        if neu:
            self._schluessel = neu

    def pruefen(self, token: object) -> Konto:
        if not isinstance(token, str) or not token or len(token) > _MAX_LAENGE:
            raise AnmeldungUngueltig()
        try:
            kopf = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise AnmeldungUngueltig() from None
        kid = kopf.get("kid")
        if kopf.get("alg") != "ES256" or not isinstance(kid, str):
            raise AnmeldungUngueltig()
        schluessel = self._schluessel.get(kid)
        if schluessel is None:
            self._holen()
            schluessel = self._schluessel.get(kid)
        if schluessel is None:
            raise AnmeldungUngueltig()
        try:
            angaben = jwt.decode(
                token, schluessel, algorithms=["ES256"], audience=self._zielgruppe,
                issuer=self._aussteller, leeway=_SPIEL_SEKUNDEN,
                # Der Ablauf wird unten mit der eigenen Uhr geprueft.
                options={"require": ["exp", "sub", "iss", "aud"], "verify_exp": False},
            )
        except jwt.PyJWTError:
            raise AnmeldungUngueltig() from None
        ablauf = angaben.get("exp")
        kennung = angaben.get("sub")
        if isinstance(ablauf, bool) or not isinstance(ablauf, (int, float)):
            raise AnmeldungUngueltig()
        if self._uhr() > ablauf + _SPIEL_SEKUNDEN:
            raise AnmeldungUngueltig()
        # Die Kennung geht als uuid an die Datenbank und als Text in die Regeln: nur die eine Form.
        if not isinstance(kennung, str) or not _KENNUNG.fullmatch(kennung.lower()):
            raise AnmeldungUngueltig()
        kennung = kennung.lower()
        mail = angaben.get("email")
        return Konto(kennung=kennung, ablauf=int(ablauf), mail=mail if isinstance(mail, str) and mail else None)
