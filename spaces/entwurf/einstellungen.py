"""Einstellungen des Entwurfsdienstes aus der Umgebung. Ist etwas unbrauchbar, startet der Dienst nicht.

Fehlertexte nennen immer den Namen der Einstellung und nie ihren Wert, auch nicht den Pfad einer Datei.
"""
from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from spaces.entwurf.aussehen import MARKE
from spaces.entwurf.werkzeug import Werkzeug

LOG = logging.getLogger(__name__)

_SCHLUESSEL = re.compile(r"[\x21-\x7e]{16,}")  # er reist in einem Kopf
_PORT = re.compile(r"[0-9]{1,5}")


class EinstellungsFehler(Exception):
    """Eine Einstellung fehlt oder ist unbrauchbar."""


@dataclass(frozen=True)
class Einstellungen:
    schluessel: str = field(repr=False)
    werkzeug_token: str = field(repr=False)
    werkzeug_url: str
    daten: Path
    port_steuerung: int
    port_auslieferung: int
    marke: str
    marketing_url: str
    aussehen_schluessel: str = field(repr=False)


def lesen(umgebung: Mapping[str, str]) -> Einstellungen:
    schluessel = _geheimnis(umgebung, "ENTWURF_SCHLUESSEL")
    if not _SCHLUESSEL.fullmatch(schluessel):
        raise EinstellungsFehler("ENTWURF_SCHLUESSEL braucht mindestens 16 ASCII-Zeichen ohne Leerzeichen")
    token = _geheimnis(umgebung, "OD_API_TOKEN")
    werkzeug_url = _wert(umgebung, "ENTWURF_WERKZEUG_URL", "http://127.0.0.1:7456")
    _werkzeug_pruefen(werkzeug_url, token)
    ports = _port(umgebung, "ENTWURF_PORT", 8180), _port(umgebung, "ENTWURF_AUSLIEFERUNG_PORT", 8181)
    if ports[0] == ports[1]:
        raise EinstellungsFehler("ENTWURF_PORT und ENTWURF_AUSLIEFERUNG_PORT muessen verschieden sein")
    einstellungen = Einstellungen(
        schluessel=schluessel,
        werkzeug_token=token,
        werkzeug_url=werkzeug_url,
        daten=_daten(umgebung),
        port_steuerung=ports[0],
        port_auslieferung=ports[1],
        marke=_marke(umgebung),
        marketing_url=_wert(umgebung, "MARKETING_API_URL", "http://127.0.0.1:5510"),
        aussehen_schluessel=_wert(umgebung, "MARKETING_AUSSEHEN_KEY"),
    )
    # os.path.isfile statt Path.is_file: Das wirft bei fehlenden Rechten, und hier soll es nur warnen.
    if not os.path.isfile(_wert(umgebung, "VIBEMIND_BUDGET_MODUL")):
        LOG.warning("VIBEMIND_BUDGET_MODUL nennt keine erreichbare Datei: Ohne Tageszaehler wird nichts gebaut")
    return einstellungen


def _wert(umgebung: Mapping[str, str], name: str, vorgabe: str = "") -> str:
    return umgebung.get(name, "").strip() or vorgabe


def _geheimnis(umgebung: Mapping[str, str], name: str) -> str:
    """Wert aus <NAME>_FILE oder <NAME>. Ist eine Datei genannt, gilt nur sie."""
    datei = _wert(umgebung, f"{name}_FILE")
    if datei:
        try:
            # utf-8-sig: Unter Windows schreiben manche Programme ein BOM an den Anfang.
            wert = Path(datei).read_text(encoding="utf-8-sig").strip()
        except (OSError, ValueError):  # ValueError: kein UTF-8
            raise EinstellungsFehler(f"{name}_FILE nennt keine lesbare UTF-8-Datei") from None
        if not wert:
            raise EinstellungsFehler(f"{name}_FILE nennt eine leere Datei")
        return wert
    wert = _wert(umgebung, name)
    if not wert:
        raise EinstellungsFehler(f"{name} fehlt")
    return wert


def _werkzeug_pruefen(url: str, token: str) -> None:
    """Was gilt, weiss nur `Werkzeug`. Erst mit einem Probe-Token, damit klar ist, woran es liegt."""
    try:
        Werkzeug(url, "probe")
    except ValueError:
        raise EinstellungsFehler("ENTWURF_WERKZEUG_URL muss http://127.0.0.1:<port> sein,"
                                 " ohne Schraegstrich am Ende") from None
    try:
        Werkzeug(url, token)
    except ValueError:
        raise EinstellungsFehler("OD_API_TOKEN darf nur ASCII-Zeichen ohne Leerzeichen enthalten") from None


def _port(umgebung: Mapping[str, str], name: str, vorgabe: int) -> int:
    angabe = _wert(umgebung, name, str(vorgabe))
    if not _PORT.fullmatch(angabe) or not 0 < int(angabe) < 65536:
        raise EinstellungsFehler(f"{name} muss eine Zahl von 1 bis 65535 sein")
    return int(angabe)


def _daten(umgebung: Mapping[str, str]) -> Path:
    if ordner := _wert(umgebung, "ENTWURF_DATEN"):
        return Path(ordner)
    if basis := _wert(umgebung, "LOCALAPPDATA"):
        return Path(basis) / "VibeMind" / "entwurf"
    raise EinstellungsFehler("ENTWURF_DATEN fehlt, und LOCALAPPDATA fuer die Vorgabe auch")


def _marke(umgebung: Mapping[str, str]) -> str:
    """Vorgabe fuer Bestellungen ohne Marke; "" heisst neutral. Auch ein leeres ENTWURF_MARKE gilt."""
    name = "ENTWURF_MARKE" if "ENTWURF_MARKE" in umgebung else "MARKETING_MANDANT"
    marke = _wert(umgebung, name)
    if marke and not MARKE.fullmatch(marke):
        raise EinstellungsFehler(f"{name} ist keine gueltige Kennung einer Marke")
    return marke
