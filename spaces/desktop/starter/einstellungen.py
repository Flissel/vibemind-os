"""Einstellungen des Starters aus der Umgebung (``VIBEMIND_DESKTOP_STARTER_*``, ``VIBEMIND_DESKTOP_FREEFALL_*``).

Wie beim Sprachdienst: Ein falscher Wert beendet das Lesen mit ``EinstellungsFehler``. Die Meldung nennt den
Namen und was erlaubt ist, nie den Wert.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from ..sprache.einstellungen import FREMDE_PORTS, EinstellungsFehler, schluessel_lesen

PROGRAMM = "freefall-windows.exe"

_PORT = "VIBEMIND_DESKTOP_STARTER_PORT"
_GEHIRN_PORT = "VIBEMIND_DESKTOP_FREEFALL_PORT"
_ABO_URL = re.compile(r"http://127\.0\.0\.1:([0-9]{1,5})/v1")    # nur mit fullmatch
_MODELL = re.compile(r"[A-Za-z0-9._-]{1,60}")                    # nur mit fullmatch


@dataclass(frozen=True)
class Einstellungen:
    port: int
    gehirn_port: int
    exe: Path | None
    abo_url: str
    modell: str
    runden: int
    schluessel: str = field(repr=False)          # leer heißt: Es gilt keiner


def laden(umgebung: Mapping[str, str] | None = None) -> Einstellungen:
    u = os.environ if umgebung is None else umgebung

    def wert(name: str, vorgabe: str = "") -> str:
        return (u.get(name) or "").strip() or vorgabe

    port = _port(_PORT, wert(_PORT, "8183"))
    gehirn_port = _port(_GEHIRN_PORT, wert(_GEHIRN_PORT, "8184"))
    if port == gehirn_port:
        raise EinstellungsFehler(f"{_PORT} und {_GEHIRN_PORT}: erlaubt sind nur zwei verschiedene Ports.")
    return Einstellungen(
        port=port,
        gehirn_port=gehirn_port,
        exe=_exe(wert("VIBEMIND_DESKTOP_FREEFALL_EXE")),
        abo_url=_abo_url(wert("VIBEMIND_DESKTOP_FREEFALL_ABO_URL")),
        modell=_modell(wert("VIBEMIND_DESKTOP_FREEFALL_MODELL", "sonnet")),
        runden=_runden(wert("VIBEMIND_DESKTOP_FREEFALL_RUNDEN", "10")),
        schluessel=schluessel_lesen(wert("VIBEMIND_SPRACHE_SCHLUESSEL"), wert("VIBEMIND_SPRACHE_SCHLUESSEL_FILE")),
    )


def installation(exe: Path | None) -> str | None:
    """``None``, wenn das Programm und sein mitgeliefertes Gehirn da sind, sonst der Grund."""
    # Windows unterscheidet bei Dateinamen Groß und Klein nicht. ``os.path.isfile`` wirft auch ohne Zugriff nicht.
    if exe is None or exe.name.lower() != PROGRAMM or not os.path.isfile(exe):
        return "zweiter_nicht_eingerichtet"
    if not os.path.isfile(exe.parent / ".." / "brain" / "python" / "python.exe"):
        return "zweiter_unvollstaendig"
    return None


def _port(name: str, text: str) -> int:
    port = int(text) if re.fullmatch(r"[0-9]{1,5}", text) else 0
    if not 1024 <= port <= 65535 or port in FREMDE_PORTS:
        raise EinstellungsFehler(f"{name}: erlaubt ist eine Zahl von 1024 bis 65535, "
                                 "außer den beiden, auf denen fremde Dienste laufen.")
    return port


def _exe(text: str) -> Path | None:
    if not text:
        return None
    exe = Path(text)
    if not exe.is_absolute():
        raise EinstellungsFehler("VIBEMIND_DESKTOP_FREEFALL_EXE: erlaubt ist nur ein vollständiger Pfad, "
                                 "mit Laufwerk oder als Netzwerkpfad.")
    return exe


def _abo_url(text: str) -> str:
    # Auftrag und Bedienelemente der Ziel-App gehen dorthin: nur an diesen Rechner.
    treffer = _ABO_URL.fullmatch(text)
    if text and not (treffer and 1 <= int(treffer[1]) <= 65535):
        raise EinstellungsFehler("VIBEMIND_DESKTOP_FREEFALL_ABO_URL: erlaubt ist nur http://127.0.0.1:<Port>/v1, "
                                 "ohne Schrägstrich am Ende.")
    return text


def _modell(text: str) -> str:
    if not _MODELL.fullmatch(text):
        raise EinstellungsFehler("VIBEMIND_DESKTOP_FREEFALL_MODELL: erlaubt sind höchstens 60 Zeichen aus "
                                 "a-z, A-Z, Ziffern, Punkt, Unterstrich und Bindestrich.")
    return text


def _runden(text: str) -> int:
    runden = int(text) if re.fullmatch(r"[0-9]{1,2}", text) else 0
    if not 1 <= runden <= 30:
        raise EinstellungsFehler("VIBEMIND_DESKTOP_FREEFALL_RUNDEN: erlaubt ist eine Zahl von 1 bis 30.")
    return runden
