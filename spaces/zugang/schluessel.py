"""Schluessel und Einladungswerte: erzeugen, Form pruefen, Hash.

Form wie beim Gateway: Vorsatz plus 43 Zeichen aus A-Za-z0-9_-. Gespeichert wird nur der
SHA-256-Hex; den Klartext gibt es genau einmal, beim Erzeugen.
"""
from __future__ import annotations

import hashlib
import re
import secrets

VORSATZ_STANDARD = "vmk_"
_RUMPF = re.compile(r"[A-Za-z0-9_-]{43}")


def hash_von(wert: str) -> str:
    return hashlib.sha256(wert.encode("utf-8")).hexdigest()


def _rumpf() -> str:
    # 32 Zufallsbytes ergeben in URL-sicherem Base64 ohne Fuellzeichen genau 43 Zeichen.
    return secrets.token_urlsafe(32)


def erzeugen(vorsatz: str = VORSATZ_STANDARD) -> tuple[str, str]:
    """Liefert (Klartext, SHA-256-Hex)."""
    klartext = vorsatz + _rumpf()
    return klartext, hash_von(klartext)


def form_gueltig(wert: object, vorsatz: str = VORSATZ_STANDARD) -> bool:
    if not isinstance(wert, str) or not wert.startswith(vorsatz):
        return False
    return _RUMPF.fullmatch(wert[len(vorsatz):]) is not None


def einladung_erzeugen() -> tuple[str, str]:
    """Einladungswert ohne Vorsatz: (Klartext, SHA-256-Hex)."""
    klartext = _rumpf()
    return klartext, hash_von(klartext)


def einladung_form_gueltig(wert: object) -> bool:
    return isinstance(wert, str) and _RUMPF.fullmatch(wert) is not None
