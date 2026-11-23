"""Tests: Aufgabendateien der Engine aus einem Entwurf.

Der Abgleich mit dem Quelltext der Engine laeuft nur, wenn ``CODING_ENGINE_PATH``
auf ein ausgechecktes Submodul zeigt; er liest die Dateien nur (``ast``), er
fuehrt nichts aus.
"""

from __future__ import annotations

import ast
import fnmatch
import json
import os
from pathlib import Path
from typing import Any, Dict, Set

import pytest

from spaces.coding import engine_aufgaben, pipeline


@pytest.fixture(autouse=True)
def _ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CODING_PIPELINE_DIR", str(tmp_path / "auftraege"))
    monkeypatch.setenv("CODING_WORKSPACE_ROOT", str(tmp_path))
    return tmp_path


def _entwurf() -> Dict[str, Any]:
    return {
        "format": "vibemind.entwurf/1",
        "run_id": "lauf-42",
        "titel": "Aufgabentafel",
        "erstellt_am": "2026-11-23T10:00:00+00:00",
        "anforderungen": [
            {"id": "REQ-001", "titel": "Aufgabe anlegen", "beschreibung": "Titel und Text.", "prioritaet": "muss"},
            {"id": "REQ-002", "titel": "Aufgabe loeschen", "beschreibung": "", "prioritaet": "soll"},
        ],
        "architektur": {
            "tech_stack": [{"bereich": "Sprache", "wahl": "TypeScript", "grund": "x"}],
            "bausteine": [{"id": "BST-01", "name": "Speicher", "aufgabe": "haelt Aufgaben"}],
        },
        "arbeitspakete": [
            {"id": "AP-01", "titel": "Speicher", "beschreibung": "Baue den Speicher.", "anforderungen": ["REQ-001"],
             "bausteine": ["BST-01"], "haengt_ab_von": [], "annahmekriterien": ["Anlegen ist getestet."]},
            {"id": "AP-02", "titel": "Loeschen", "beschreibung": "Baue das Loeschen.", "anforderungen": ["REQ-002"],
             "bausteine": ["BST-01"], "haengt_ab_von": ["AP-01"], "annahmekriterien": ["Loeschen ist getestet."]},
        ],
    }


def test_je_arbeitspaket_eine_datei_die_der_erzeuger_findet() -> None:
    dateien = engine_aufgaben.aufgabendateien(_entwurf())

    assert list(dateien) == ["epic-001-tasks.json", "epic-002-tasks.json"]
    for name, inhalt in dateien.items():
        # run_generation.py sucht mit tasks_dir.glob("epic-*-tasks.json")
        assert fnmatch.fnmatch(name, "epic-*-tasks.json")
        # und der Orchestrator oeffnet f"{epic_id.lower()}-tasks.json"
        assert name == f"{inhalt['epic_id'].lower()}-tasks.json"
        assert inhalt["total_tasks"] == len(inhalt["tasks"])
        json.dumps(inhalt)
    assert dateien["epic-001-tasks.json"]["epic_name"] == "AP-01 Speicher"


def test_aufgaben_haben_nur_felder_und_arten_der_engine() -> None:
    bekannt = engine_aufgaben.ARTEN_MIT_MODELL | engine_aufgaben.ARTEN_OHNE_MODELL
    for inhalt in engine_aufgaben.aufgabendateien(_entwurf()).values():
        kennungen = [a["id"] for a in inhalt["tasks"]]
        assert len(kennungen) == len(set(kennungen))
        for stelle, aufgabe in enumerate(inhalt["tasks"]):
            assert set(aufgabe) <= engine_aufgaben.AUFGABEN_FELDER
            assert aufgabe["type"] in bekannt
            assert aufgabe["status"] == "pending"
            assert aufgabe["epic_id"] == inhalt["epic_id"]
            # Abhaengigkeiten zeigen nur auf fruehere Aufgaben desselben Epics.
            assert set(aufgabe["dependencies"]) <= set(kennungen[:stelle])


def test_reihenfolge_und_inhalt_der_aufgaben() -> None:
    dateien = engine_aufgaben.aufgabendateien(_entwurf())
    erste = [a["type"] for a in dateien["epic-001-tasks.json"]["tasks"]]
    zweite = [a["type"] for a in dateien["epic-002-tasks.json"]["tasks"]]

    assert erste == ["setup_project", "setup_deps", "api_service", "test_unit", "verify_build", "verify_unit"]
    assert zweite == ["api_service", "test_unit", "verify_build", "verify_unit"]
    code = dateien["epic-001-tasks.json"]["tasks"][2]
    assert code["related_requirements"] == ["REQ-001"]
    assert code["success_criteria"] == "Anlegen ist getestet."
    for erwartet in ("Baue den Speicher.", "REQ-001: Aufgabe anlegen. Titel und Text.", "Speicher: haelt Aufgaben",
                     "Sprache: TypeScript", "- Anlegen ist getestet."):
        assert erwartet in code["description"]


def test_untergrenze_der_modellaufrufe() -> None:
    dateien = engine_aufgaben.aufgabendateien(_entwurf())
    # Epic 1: Projekt, Code, Tests. Epic 2: Code, Tests.
    assert engine_aufgaben.modellaufrufe_mindestens(dateien) == 5


def test_schreiben_nur_unter_der_arbeitswurzel(tmp_path: Path) -> None:
    geschrieben = engine_aufgaben.schreiben(_entwurf(), "entwurf-lauf-42")

    assert [Path(p).name for p in geschrieben] == ["epic-001-tasks.json", "epic-002-tasks.json", "user_stories.md"]
    # Ohne diese Datei startet die Engine nicht; ihr Parser sucht "# EPIC-001: Name".
    stories = (tmp_path / "entwurf-lauf-42" / "user_stories" / "user_stories.md").read_text(encoding="utf-8")
    assert "# EPIC-001: AP-01 Speicher" in stories and "# EPIC-002: AP-02 Loeschen" in stories
    assert Path(geschrieben[0]).parent == (tmp_path / "entwurf-lauf-42" / "tasks").resolve()
    assert json.loads(Path(geschrieben[0]).read_text(encoding="utf-8"))["epic_id"] == "EPIC-001"
    with pytest.raises(pipeline.PipelineFehler, match="Arbeitswurzel"):
        engine_aufgaben.schreiben(_entwurf(), "../draussen")
    assert not (tmp_path.parent / "draussen").exists()


def test_falsches_format_und_leerer_entwurf() -> None:
    with pytest.raises(pipeline.PipelineFehler, match="vibemind.entwurf/1"):
        engine_aufgaben.aufgabendateien({"format": "vibemind.entwurf/2", "arbeitspakete": [{}]})
    leer = _entwurf()
    leer["arbeitspakete"] = []
    with pytest.raises(pipeline.PipelineFehler, match="keine Arbeitspakete"):
        engine_aufgaben.aufgabendateien(leer)


# ── Abgleich mit dem Quelltext der Engine (nur lesend) ─────────────────────

_ENGINE = os.environ.get("CODING_ENGINE_PATH", "")
_HOST = Path(_ENGINE) / "mcp_plugins" / "servers" / "grpc_host" if _ENGINE else None
ohne_engine = pytest.mark.skipif(
    _HOST is None or not (_HOST / "epic_task_generator.py").is_file(),
    reason="CODING_ENGINE_PATH zeigt auf kein ausgechecktes Submodul",
)


def _baum(datei: str) -> ast.Module:
    assert _HOST is not None
    return ast.parse((_HOST / datei).read_text(encoding="utf-8"))


@ohne_engine
def test_felder_stimmen_mit_der_task_klasse_der_engine() -> None:
    klasse = next(k for k in ast.walk(_baum("epic_task_generator.py")) if isinstance(k, ast.ClassDef) and k.name == "Task")
    felder: Set[str] = {
        z.target.id for z in klasse.body if isinstance(z, ast.AnnAssign) and isinstance(z.target, ast.Name)
    }
    assert felder == set(engine_aufgaben.AUFGABEN_FELDER)


@ohne_engine
def test_arten_stehen_in_der_zuordnung_der_engine() -> None:
    zuordnung: Dict[str, str] = {}
    for knoten in ast.walk(_baum("task_executor.py")):
        if isinstance(knoten, ast.Dict):
            for schluessel, wert in zip(knoten.keys, knoten.values):
                if (isinstance(schluessel, ast.Constant) and isinstance(schluessel.value, str)
                        and isinstance(wert, ast.Tuple) and wert.elts
                        and isinstance(wert.elts[0], ast.Constant) and isinstance(wert.elts[0].value, str)):
                    zuordnung[schluessel.value] = wert.elts[0].value

    for art in engine_aufgaben.ARTEN_OHNE_MODELL:
        assert zuordnung[art] == "BashExecutor"
    for art in engine_aufgaben.ARTEN_MIT_MODELL:
        assert art in zuordnung and zuordnung[art] != "BashExecutor"
