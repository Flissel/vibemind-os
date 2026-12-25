"""Einstellungen des Sprachdienstes aus der Umgebung (``VIBEMIND_SPRACHE_*``).

Ein falscher Wert beendet das Lesen mit ``EinstellungsFehler``, statt still auf die Vorgabe zu
fallen. Die Meldung nennt den Namen und was erlaubt ist, nie den Wert: In einer Adresse könnten
Zugangsdaten stehen.
"""
from __future__ import annotations

import logging
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

LOG = logging.getLogger("desktop.sprache.einstellungen")

MODELLE = ("tiny", "base", "small", "medium", "large-v3", "large-v3-turbo")
# Auswahl der Sprachen, die das Modell kennt. Eine unbekannte ließe sonst jeden Satz scheitern.
SPRACHEN = ("de", "en", "fr", "es", "it", "pt", "nl", "pl", "tr", "ru", "uk", "ar")
RATEN = "raten"
AUS = "aus"
SCHNELL = (AUS, "trocken", "an")
PROZESSOR, GRAFIKKARTE, AUTOMATISCH = GERAETE = ("prozessor", "grafikkarte", "automatisch")
LOKAL, DIENST = ERKENNUNGEN = ("lokal", "dienst")    # wo aus Ton ein Satz wird: hier oder bei einem Dienst
TASTEN = {"strg_rechts": 0xA3, "pause": 0x13, "f8": 0x77, "f9": 0x78}    # virtuelle Tastencodes von Windows
FREMDE_PORTS = (8765, 8766)              # dort laufen andere Dienste
SCHLUESSEL_MINDESTLAENGE = 32            # wie im Brain: Ein kürzerer gilt dort nicht

_BRAIN_URL = re.compile(r"http://(?:127\.0\.0\.1|localhost|\[::1\])(?::([0-9]{1,5}))?")    # nur mit fullmatch
# Die Aufnahme und der Schlüssel gehen dorthin: verschlüsselt, ohne Zugangsdaten, Abfrage oder Anker in der Adresse.
# Unverschlüsselt nur zu diesem Rechner, für eine Attrappe. Nur mit fullmatch.
_NAME = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_DIENST_URL = re.compile(
    rf"(?:https://{_NAME}(?:\.{_NAME})*|http://(?:127\.0\.0\.1|localhost|\[::1\]))(?::([0-9]{{1,5}}))?"
    r"/[A-Za-z0-9._~%/-]*")
_DIENST_MODELL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


class EinstellungsFehler(Exception):
    """Ein Wert in der Umgebung ist nicht erlaubt; der Text darf angezeigt werden."""


@dataclass(frozen=True)
class Einstellungen:
    port: int
    brain_url: str
    modell: str
    mikrofon: bool
    taste: str
    taste_code: int
    bedenkzeit_s: float
    schluessel: str = field(repr=False)
    sprache: str | None         # bevorzugt, wenn die gesprochene nicht klar ist; None: immer raten
    protokoll: Path | None      # Zeiten und Ausgang je Satz; None: aus
    schnell: str                # einer aus SCHNELL: ob der Dienst klare Befehle selbst ausführt
    geraet: str = PROZESSOR     # einer aus GERAETE: wo die Spracherkennung rechnet
    erkennung: str = LOKAL      # einer aus ERKENNUNGEN; bei DIENST verlässt jede Aufnahme den PC
    dienst_url: str = ""
    dienst_modell: str = ""
    dienst_schluessel_datei: Path | None = None     # erst beim Satz gelesen; fehlt sie, erkennt der PC selbst
    dienst_frist_s: float = 3.0                     # so lange wartet ein Satz auf den Dienst, danach erkennt der PC


def laden(umgebung: Mapping[str, str] | None = None) -> Einstellungen:
    u = os.environ if umgebung is None else umgebung

    def wert(name: str, vorgabe: str = "") -> str:
        return (u.get(f"VIBEMIND_SPRACHE_{name}") or "").strip() or vorgabe

    taste = wert("TASTE", "f9")
    erkennung = _erkennung(wert("ERKENNUNG", LOKAL))
    if taste not in TASTEN:
        raise EinstellungsFehler(f"VIBEMIND_SPRACHE_TASTE: erlaubt sind {', '.join(TASTEN)}.")
    return Einstellungen(
        port=_port(wert("PORT", "8182")),
        brain_url=_brain_url(wert("BRAIN_URL", "http://127.0.0.1:5000")),
        modell=_modell(wert("MODELL", "small")),
        mikrofon=wert("MIKROFON") == "1",
        taste=taste,
        taste_code=TASTEN[taste],
        bedenkzeit_s=_bedenkzeit(wert("BEDENKZEIT", "1.5")),
        schluessel=schluessel_lesen(wert("SCHLUESSEL"), wert("SCHLUESSEL_FILE")),
        sprache=_sprache(wert("SPRACHE", "de")),
        protokoll=_protokoll(wert("PROTOKOLL"), (u.get("LOCALAPPDATA") or "").strip()),
        schnell=_schnell(wert("SCHNELL", AUS)),
        geraet=_geraet(wert("GERAET", PROZESSOR)),
        erkennung=erkennung,
        dienst_url=_dienst_url(wert("DIENST_URL"), pflicht=erkennung == DIENST),
        dienst_modell=_dienst_modell(wert("DIENST_MODELL"), pflicht=erkennung == DIENST),
        dienst_schluessel_datei=_dienst_schluessel_datei(wert("DIENST_SCHLUESSEL_FILE")),
        dienst_frist_s=_dienst_frist(wert("DIENST_FRIST", "3")),
    )


def _port(text: str) -> int:
    port = int(text) if re.fullmatch(r"[0-9]{1,5}", text) else 0
    if not 1024 <= port <= 65535 or port in FREMDE_PORTS:
        raise EinstellungsFehler("VIBEMIND_SPRACHE_PORT: erlaubt ist eine Zahl von 1024 bis 65535, "
                                 "außer 8765 und 8766.")
    return port


def _brain_url(text: str) -> str:
    # Der Satz und sein Zeichen gehen dorthin: nur an diesen Rechner.
    treffer = _BRAIN_URL.fullmatch(text)
    if not treffer or (treffer[1] and not 1 <= int(treffer[1]) <= 65535):
        raise EinstellungsFehler("VIBEMIND_SPRACHE_BRAIN_URL: erlaubt ist http:// mit 127.0.0.1, localhost "
                                 "oder [::1], dazu ein Port, ohne Pfad und ohne Schrägstrich am Ende.")
    return text


def _modell(text: str) -> str:
    if text not in MODELLE and not Path(text).is_dir():
        raise EinstellungsFehler(f"VIBEMIND_SPRACHE_MODELL: erlaubt sind {', '.join(MODELLE)} "
                                 "oder ein vorhandener Ordner.")
    return text


def _sprache(text: str) -> str | None:
    if text == RATEN:
        return None
    if text not in SPRACHEN:
        raise EinstellungsFehler(f"VIBEMIND_SPRACHE_SPRACHE: erlaubt sind {', '.join(SPRACHEN)} oder {RATEN}.")
    return text


def _bedenkzeit(text: str) -> float:
    try:
        sekunden = float(text)
    except ValueError:
        sekunden = math.nan
    if not 0 <= sekunden <= 10:          # auch nan und unendlich fallen hier durch
        raise EinstellungsFehler("VIBEMIND_SPRACHE_BEDENKZEIT: erlaubt sind 0 bis 10 Sekunden, etwa 1.5.")
    return sekunden


def _protokoll(text: str, daten: str) -> Path | None:
    if text == AUS:
        return None
    if not text:
        return Path(daten, "VibeMind", "desktop-sprache", "protokoll.jsonl") if daten else None
    if not Path(text).is_absolute():
        raise EinstellungsFehler(f"VIBEMIND_SPRACHE_PROTOKOLL: erlaubt ist {AUS} oder ein voller Pfad zu einer Datei.")
    return Path(text)


def _schnell(text: str) -> str:
    if text not in SCHNELL:
        raise EinstellungsFehler(f"VIBEMIND_SPRACHE_SCHNELL: erlaubt sind {', '.join(SCHNELL)}.")
    return text


def _geraet(text: str) -> str:
    if text not in GERAETE:
        raise EinstellungsFehler(f"VIBEMIND_SPRACHE_GERAET: erlaubt sind {', '.join(GERAETE)}.")
    return text


def _erkennung(text: str) -> str:
    if text not in ERKENNUNGEN:
        raise EinstellungsFehler(f"VIBEMIND_SPRACHE_ERKENNUNG: erlaubt sind {', '.join(ERKENNUNGEN)}.")
    return text


def _dienst_url(text: str, *, pflicht: bool) -> str:
    """Beim lokalen Erkenner geprüft, wenn angegeben: Sonst fiele eine falsche Adresse erst beim Umschalten auf."""
    if not text and not pflicht:
        return ""
    treffer = _DIENST_URL.fullmatch(text)
    if not treffer or (treffer[1] and not 1 <= int(treffer[1]) <= 65535):
        raise EinstellungsFehler("VIBEMIND_SPRACHE_DIENST_URL: erlaubt ist https:// mit Rechnername, Port nach Wunsch "
                                 "und Pfad, ohne Zugangsdaten, ohne ? und #; http:// nur zu 127.0.0.1, localhost "
                                 f"oder [::1]. Pflicht bei VIBEMIND_SPRACHE_ERKENNUNG={DIENST}.")
    return text


def _dienst_modell(text: str, *, pflicht: bool) -> str:
    if not text and not pflicht:
        return ""
    if not _DIENST_MODELL.fullmatch(text):
        raise EinstellungsFehler("VIBEMIND_SPRACHE_DIENST_MODELL: erlaubt sind bis zu 64 Buchstaben, Ziffern, Punkt, "
                                 "Unterstrich und Bindestrich, vorne ein Buchstabe oder eine Ziffer. "
                                 f"Pflicht bei VIBEMIND_SPRACHE_ERKENNUNG={DIENST}.")
    return text


def _dienst_schluessel_datei(text: str) -> Path | None:
    """Nur der Pfad. Die Datei liest erst der Erkenner, je Satz: So wirkt ein neuer Schlüssel ohne Neustart."""
    if not text:
        return None
    if not Path(text).is_absolute():
        raise EinstellungsFehler("VIBEMIND_SPRACHE_DIENST_SCHLUESSEL_FILE: erlaubt ist ein voller Pfad zu einer Datei.")
    return Path(text)


def _dienst_frist(text: str) -> float:
    try:
        sekunden = float(text)
    except ValueError:
        sekunden = math.nan
    if not 0.5 <= sekunden <= 10:        # auch nan und unendlich fallen hier durch
        raise EinstellungsFehler("VIBEMIND_SPRACHE_DIENST_FRIST: erlaubt sind 0.5 bis 10 Sekunden, etwa 3.")
    return sekunden


def schluessel_lesen(schluessel: str, datei: str) -> str:
    """Die Datei geht vor. Ist sie nicht lesbar, gibt es keinen Schlüssel: nie still auf die Umgebung
    ausweichen, sonst wirkte ein vergessener alter Wert weiter (wie ``geheimnis`` im Brain)."""
    quelle = "VIBEMIND_SPRACHE_SCHLUESSEL"
    if datei:
        quelle = "VIBEMIND_SPRACHE_SCHLUESSEL_FILE"
        try:
            schluessel = Path(datei).read_text(encoding="utf-8").strip()
        except (OSError, ValueError):    # ValueError: falsche Kodierung oder unmöglicher Pfad
            LOG.warning("VIBEMIND_SPRACHE_SCHLUESSEL_FILE nicht lesbar, es gilt kein Schlüssel")
            return ""
        if schluessel.startswith("\ufeff"):
            # Hier fällt sie weg, dort nicht: Ohne diese Zeile schlüge jedes Zeichen ohne Grund fehl.
            LOG.warning("Schlüsseldatei beginnt mit einer Bytereihenfolge-Marke; das Gehirn liest sie mit. "
                        "Datei als UTF-8 ohne BOM speichern.")
            schluessel = schluessel[1:].strip()
    if schluessel and len(schluessel) < SCHLUESSEL_MINDESTLAENGE:
        LOG.warning("%s hat unter %d Zeichen, es gilt kein Schlüssel", quelle, SCHLUESSEL_MINDESTLAENGE)
        return ""
    return schluessel
