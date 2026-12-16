"""Ablage der Video-Skills.

Der Ort kommt nur aus der Umgebungsvariable ``VIDEO_SKILL_ABLAGE``; es gibt keinen Vorgabepfad. Fehlt sie, ist sie
leer oder zeigt sie auf keinen Ordner, liefert ``ablage()`` ``None`` und Aufrufer arbeiten wie ohne Skills.

Layout: ``<Ablage>/skills/<name>/``, ``<Ablage>/katalog/<kuerzel>/``, ``<Ablage>/eingang/``,
``<Ablage>/zuordnung.json``.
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
