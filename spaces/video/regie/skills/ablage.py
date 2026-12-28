"""Ablage der Video-Skills.

Der Ort kommt nur aus der Umgebungsvariable ``VIDEO_SKILL_ABLAGE``; es gibt keinen Vorgabepfad. Fehlt sie, ist sie
leer oder zeigt sie auf keinen Ordner, liefert ``ablage()`` ``None`` und Aufrufer arbeiten wie ohne Skills.

Layout: ``<Ablage>/skills/<name>/``, ``<Ablage>/katalog/<kuerzel>/``, ``<Ablage>/eingang/``,
``<Ablage>/zuordnung.json``, ``<Ablage>/freigaben.json``, ``<Ablage>/fachquellen.json``,
``<Ablage>/bildpruefung/<name>/<marke>/``, ``<Ablage>/werkbuch/<marke>.jsonl``.

``bildpruefung/`` gehoert dem Programm und dem Betreiber, nicht dem Skill: Dort liegen Ergebnis und Standbilder der
Bildpruefung je Skill und Marke. ``freigaben.json`` ist das Freigabe-Register: Nur ``freigabe.py`` schreibt es, auf
den Befehl des Betreibers (``freigabe_befehl``). Ein Skill-Ordner ist fremde Eingabe (aus Modellausgabe geschrieben
oder hereinkopiert); was in ihm liegt, entscheidet nie ueber seine Freigabe. ``werkbuch/`` schreibt nur
``werkzeuge/werkbuch.py``: je Marke die Befunde ihrer Laeufe und die Urteile des Betreibers.
``fachquellen.json`` ist das Quellenregister: Nur ``quellenregister.py`` schreibt es, auf den Befehl des Betreibers
(``quellen_befehl``). Die Quellen selbst liegen nicht hier, sondern im Markenordner.
"""

from __future__ import annotations

import os
from pathlib import Path

ABLAGE_VAR = "VIDEO_SKILL_ABLAGE"


def ablage() -> Path | None:
    """Ordner der Ablage aus der Umgebung oder ``None``. Wirft nie."""
    wert = os.environ.get(ABLAGE_VAR, "").strip()
    if not wert:
        return None
    try:
        pfad = Path(wert)
        return pfad if pfad.is_dir() else None
    except (OSError, ValueError):
        return None


def skills_ordner(wurzel: Path) -> Path:
    return wurzel / "skills"


def katalog_ordner(wurzel: Path) -> Path:
    return wurzel / "katalog"


def eingang_ordner(wurzel: Path) -> Path:
    return wurzel / "eingang"


def zuordnung_datei(wurzel: Path) -> Path:
    return wurzel / "zuordnung.json"


def bildpruefung_ordner(wurzel: Path) -> Path:
    return wurzel / "bildpruefung"


def werkbuch_ordner(wurzel: Path) -> Path:
    return wurzel / "werkbuch"


def freigaben_datei(wurzel: Path) -> Path:
    """``<wurzel>/freigaben.json``: das Freigabe-Register. Lesen und schreiben nur ueber ``freigabe.py``."""
    return wurzel / "freigaben.json"


def fachquellen_datei(wurzel: Path) -> Path:
    """``<wurzel>/fachquellen.json``: das Quellenregister. Lesen und schreiben nur ueber ``quellenregister.py``."""
    return wurzel / "fachquellen.json"
