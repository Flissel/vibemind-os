"""Einen Prototyp bestellt nur ein ausdruecklicher Satz des Betreibers ("Bestelle einen Prototyp").

Jede Bestellung verbraucht einen der wenigen Laeufe des Tages beim Entwurfsdienst. Darum traegt der Plan
des festen Satzes einen Schluessel, den der Plan-Ausfuehrer genau einmal und nur fuer diese Bubble
einloest. Ein Schritt ohne ihn (vom Planer, von einem Agenten, aus einem mitgebrachten Plan) laeuft
nicht. Dazu kommen ``required_origin: betreiber`` im Verzeichnis (nur getippt) und der Herkunftsbeleg,
ohne den der Ideen-Server nichts bestellt (``ideen_rueckweg.mit_beleg``).
"""
from __future__ import annotations

import secrets
import threading
import time
from typing import Any

from .ideen_abkuerzung import PROTOTYP_NUR_GETIPPT as NUR_GETIPPT

EREIGNIS = "idea.prototyp"
SCHLUESSEL_GILT_S = 120

_sperre = threading.Lock()
_schluessel: dict[str, tuple[str, float]] = {}   # Schluessel -> (Bubble, gilt bis)


def _jetzt() -> float:
    return time.time()


def mit_schluessel(argumente: dict[str, Any]) -> dict[str, Any]:
    """Die Argumente des festen Satzes mit einem frischen Schluessel. Nur der feste Satz ruft das."""
    jetzt, neu = _jetzt(), secrets.token_hex(8)
    with _sperre:
        for alt in [s for s, (_, bis) in _schluessel.items() if bis < jetzt]:
            del _schluessel[alt]
        _schluessel[neu] = (argumente["bubble_id"], jetzt + SCHLUESSEL_GILT_S)
    return {**argumente, "bestaetigung": neu}


def einloesen(schluessel: Any, bubble_id: Any) -> bool:
    """Genau einmal wahr, und nur fuer die Bubble des Satzes."""
    if not isinstance(schluessel, str):
        return False
    with _sperre:
        bubble, bis = _schluessel.pop(schluessel, (None, 0.0))
    return bubble is not None and bubble == bubble_id and bis >= _jetzt()
