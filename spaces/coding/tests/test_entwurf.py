"""Tests fuer die Annahme eines Entwurfs im Format ``vibemind.entwurf/1``."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import pytest

from spaces.coding import pipeline


@pytest.fixture(autouse=True)
def _ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CODING_PIPELINE_DIR", str(tmp_path / "auftraege"))
    monkeypatch.setenv("CODING_WORKSPACE_ROOT", str(tmp_path))
    return tmp_path


def _entwurf(offene_fragen: int = 0) -> Dict[str, Any]:
    return {
        "format": "vibemind.entwurf/1",
        "run_id": "lauf 42/../x",
        "titel": "Aufgabentafel",
        "aufgabe": "Bau mir eine Aufgabentafel.",
        "kontext": {"zusammenfassung": "Eine kleine Tafel fuer Aufgaben."},
        "anforderungen": [
            {"id": "REQ-001", "art": "funktional", "titel": "Aufgabe anlegen", "beschreibung": "Titel und Text.",
             "prioritaet": "muss", "annahmekriterien": ["Eine Aufgabe erscheint in der Liste."]},
            {"id": "REQ-002", "art": "funktional", "titel": "Aufgabe loeschen", "prioritaet": "soll", "annahmekriterien": ["x"]},
        ],
        "architektur": {"tech_stack": [{"bereich": "Sprache", "wahl": "Python", "grund": "einfach"}],
                        "bausteine": [{"id": "BST-01", "name": "Speicher", "aufgabe": "haelt Aufgaben"}]},
        "arbeitspakete": [
            {"id": "AP-01", "titel": "Speicher", "beschreibung": "Baue den Speicher fuer Aufgaben.",
             "anforderungen": ["REQ-001"], "bausteine": ["BST-01"], "haengt_ab_von": [],
             "annahmekriterien": ["Anlegen und Lesen sind getestet."]},
            {"id": "AP-02", "titel": "Loeschen", "beschreibung": "Baue das Loeschen.",
             "anforderungen": ["REQ-002"], "bausteine": ["BST-01"], "haengt_ab_von": ["AP-01"], "annahmekriterien": ["y"]},
        ],
        "pruefung": {"muss_gedeckt": True, "anforderungen_ohne_paket": [], "bausteine_ohne_paket": [],
                     "offene_fragen": offene_fragen},
    }


def test_arbeitspaket_wird_ein_auftrag(tmp_path: Path) -> None:
    sicht = pipeline.auftrag_starten(entwurf=_entwurf(offene_fragen=2), arbeitspaket="AP-01")

    assert sicht["herkunft"] == "entwurf"
    assert sicht["titel"] == "Aufgabentafel / AP-01 Speicher"
    assert sicht["arbeitspaket"] == "AP-01"
    assert sicht["hinweise"] == ["Der Entwurf hat 2 offene Frage(n)"]
    roh = pipeline._laden(sicht["auftrag"])
    assert roh["aufgabe"] == "Baue den Speicher fuer Aufgaben."
    assert roh["anforderungen"] == ["REQ-001 (muss): Aufgabe anlegen - Titel und Text."]
    assert roh["annahmekriterien"] == ["Anlegen und Lesen sind getestet."]
    assert roh["entwurf"]["run_id"] == "lauf 42/../x"
    text = pipeline._auftragstext(roh)
    assert "- Sprache: Python" in text and "- Eine kleine Tafel fuer Aufgaben." in text


def test_pakete_eines_entwurfs_teilen_den_projektordner_unter_der_wurzel(tmp_path: Path) -> None:
    eins = pipeline.auftrag_starten(entwurf=_entwurf(), arbeitspaket="AP-01")
    zwei = pipeline.auftrag_starten(entwurf=_entwurf(), arbeitspaket="AP-02")

    ordner: List[str] = [pipeline._laden(s["auftrag"])["zielordner"] for s in (eins, zwei)]
    assert ordner[0] == ordner[1]
    assert Path(ordner[0]).parent == tmp_path.resolve()
    assert Path(ordner[0]).name == "entwurf-lauf_42____x"


def test_arbeitspaket_fehlt_oder_unbekannt() -> None:
    with pytest.raises(pipeline.PipelineFehler, match="AP-01, AP-02"):
        pipeline.auftrag_starten(entwurf=_entwurf())
    with pytest.raises(pipeline.PipelineFehler, match="unbekannt"):
        pipeline.auftrag_starten(entwurf=_entwurf(), arbeitspaket="AP-99")


def test_einziges_paket_braucht_keine_kennung() -> None:
    entwurf = _entwurf()
    entwurf["arbeitspakete"] = entwurf["arbeitspakete"][:1]
    assert pipeline.auftrag_starten(entwurf=entwurf)["arbeitspaket"] == "AP-01"


def test_fremde_version_und_leerer_entwurf_werden_abgelehnt() -> None:
    neu = _entwurf()
    neu["format"] = "vibemind.entwurf/2"
    with pytest.raises(pipeline.PipelineFehler, match="Unbekanntes Entwurfsformat"):
        pipeline.auftrag_starten(entwurf=neu, arbeitspaket="AP-01")
    leer = _entwurf()
    leer["arbeitspakete"] = []
    with pytest.raises(pipeline.PipelineFehler, match="keine Arbeitspakete"):
        pipeline.auftrag_starten(entwurf=leer)
