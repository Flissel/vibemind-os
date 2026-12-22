"""Testhilfe (kein Test): ein Lauf der Video-Regie in einem Arbeitsordner unter ``tmp_path``.

Nur fuer Tests; kein Produktmodul importiert diese Datei.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from spaces.video.regie.werkzeuge.lauf import ARBEIT_VAR, Auftragsdaten, Lauf

MANDANT = "firma-a"
AUFTRAG: dict[str, Any] = {"thema": "Wie eine Übergabe gelingt", "zielgruppe": "Teams im Schichtbetrieb",
                           "minuten": 3}


def lauf_anlegen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **auftragsdaten: Any) -> Lauf:
    """Ein frischer Lauf unter ``tmp_path/arbeit``; ``VIDEO_REGIE_ARBEIT`` zeigt danach dorthin. Ohne
    ``konzept_pfad`` traegt er den Auftrag ``AUFTRAG``, jede Angabe laesst sich ueberschreiben."""
    wurzel = tmp_path / "arbeit"
    wurzel.mkdir(exist_ok=True)
    monkeypatch.setenv(ARBEIT_VAR, str(wurzel))
    vorgabe = {} if auftragsdaten.get("konzept_pfad") is not None else AUFTRAG
    return Lauf.anlegen(Auftragsdaten(**({"mandant": MANDANT} | vorgabe | auftragsdaten)))
