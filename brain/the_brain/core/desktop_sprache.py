"""Nachweis des örtlichen Sprachdienstes: "dieser Satz wurde gesprochen".

Der Sprachdienst zeichnet jeden Satz mit einem eigenen Schlüssel (``VIBEMIND_SPRACHE_SCHLUESSEL``,
nicht dem der App). Nur mit gültigem Zeichen bekommt der Satz die Herkunft ``GESPROCHEN``
(``desktop_freigabe``). Die bloße Angabe "gesprochen" eines Aufrufers belegt nichts.

Zwei Zeichen, beide "<zeit>.<hmac-sha256>", beide 60 s gültig:
- für einen Auftrag (``sprach_zeichen``): gilt für genau diesen Satz und genau einmal,
- zum Lesen des Sammelberichts (``lese_zeichen``): darf mehrfach gelten, Lesen verändert nichts.
Der Vorsatz im gezeichneten Text trennt sie voneinander und vom Zeichen der App
(``desktop_tagesrest.eingabe_zeichen``), auch bei versehentlich gleichem Schlüssel.

Welche Zeichen verbraucht sind, steht nur im Arbeitsspeicher dieses Prozesses.

Ohne Schlüssel, mit zu kurzem Schlüssel oder unlesbarer Schlüsseldatei (auch: nicht in UTF-8) gilt kein Zeichen.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import threading
import time
from typing import Callable, Mapping, Optional

from .desktop_freigabe import GESPROCHEN
from .desktop_tagesrest import SCHLUESSEL_MINDESTLAENGE, ZEICHEN_FENSTER_S
from .geheimnis import geheimnis

logger = logging.getLogger(__name__)

KOPF_SPRACHE = "X-Vibemind-Sprache"
SCHLUESSEL_NAME = "VIBEMIND_SPRACHE_SCHLUESSEL"

_VERBRAUCHT: dict[str, float] = {}
_VERBRAUCHT_SPERRE = threading.Lock()


def _zeichen(schluessel: str, vorsatz: str, zeit: int, text: str) -> str:
    stoff = f"{vorsatz}\n{int(zeit)}\n{text}".encode("utf-8")
    return f"{int(zeit)}." + hmac.new(schluessel.encode("utf-8"), stoff, hashlib.sha256).hexdigest()


def sprach_zeichen(schluessel: str, satz: str, zeit: int) -> str:
    """Zeichen des Sprachdienstes für genau diesen Satz zu genau dieser Zeit."""
    return _zeichen(schluessel, "sprache-v1", zeit, satz)


def lese_zeichen(schluessel: str, zeit: int) -> str:
    """Zeichen des Sprachdienstes zum Lesen des Sammelberichts; gilt nie als Auftrag."""
    return _zeichen(schluessel, "sprache-lesen-v1", zeit, "bericht")


def _schluessel(umgebung: Optional[Mapping[str, str]]) -> str:
    try:
        return geheimnis(SCHLUESSEL_NAME, umgebung)
    except UnicodeDecodeError:
        logger.warning("%s_FILE ist kein UTF-8", SCHLUESSEL_NAME)
        return ""


def _stimmt(zeichen: object, erwartet: Callable[[str, int], str], umgebung: Optional[Mapping[str, str]],
            jetzt: float) -> bool:
    """Passt das Zeichen zum Schlüssel, und liegt seine Zeit im Fenster? Verbraucht nichts."""
    schluessel = _schluessel(umgebung)
    # Nur ASCII: int() und compare_digest() werfen bei anderen Zeichen, und der Kopf kommt von außen.
    if len(schluessel) < SCHLUESSEL_MINDESTLAENGE or not isinstance(zeichen, str) or not zeichen.isascii():
        return False
    zeit_text, _, _ = zeichen.partition(".")
    if not zeit_text.isdigit() or len(zeit_text) > 12:
        return False
    if abs(jetzt - int(zeit_text)) > ZEICHEN_FENSTER_S:
        return False
    try:
        return hmac.compare_digest(zeichen, erwartet(schluessel, int(zeit_text)))
    except UnicodeEncodeError:      # einzelnes Surrogat im Satz: So etwas hat niemand gezeichnet
        return False


def gesprochen_pruefen(satz: str, zeichen: object, *, umgebung: Optional[Mapping[str, str]] = None,
                       jetzt_ts: Optional[float] = None) -> Optional[str]:
    """``GESPROCHEN``, wenn der Sprachdienst genau diesen Satz belegt; sonst ``None``.

    Jedes Zeichen gilt nur einmal. Ein abgelehntes Zeichen verbraucht nichts.
    """
    jetzt = time.time() if jetzt_ts is None else jetzt_ts
    if not satz or not _stimmt(zeichen, lambda s, zeit: sprach_zeichen(s, satz, zeit), umgebung, jetzt):
        return None
    with _VERBRAUCHT_SPERRE:
        for alt in [z for z, t in _VERBRAUCHT.items() if jetzt - t > 2 * ZEICHEN_FENSTER_S]:
            del _VERBRAUCHT[alt]
        if zeichen in _VERBRAUCHT:
            return None
        _VERBRAUCHT[zeichen] = jetzt
    return GESPROCHEN


def lesen_pruefen(zeichen: object, *, umgebung: Optional[Mapping[str, str]] = None,
                  jetzt_ts: Optional[float] = None) -> bool:
    """Darf der Absender den Sammelbericht lesen? Innerhalb des Fensters auch mehrfach."""
    return _stimmt(zeichen, lese_zeichen, umgebung, time.time() if jetzt_ts is None else jetzt_ts)
