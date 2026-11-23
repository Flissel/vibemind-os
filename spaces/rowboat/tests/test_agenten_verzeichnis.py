"""Agenten-Verzeichnis fuer Rowboat: jeder aktive Space mit Agent hat genau einen Eintrag, kein Eintrag ohne Space."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
import yaml

_ROWBOAT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROWBOAT / "scripts"))

import agenten_verzeichnis as av  # noqa: E402

REGISTRY = yaml.safe_load(av.REGISTRY.read_text(encoding="utf-8"))
GESCHRIEBEN = {p.name: p.read_text(encoding="utf-8") for p in av.AUSGABE.glob("*.md") if p.name != "README.md"}


def _kopf(text: str) -> dict:
    treffer = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert treffer, "YAML-Kopf fehlt"
    return yaml.safe_load(treffer.group(1))


def test_jeder_aktive_space_mit_agent_hat_genau_einen_eintrag_und_kein_eintrag_ohne_space():
    erwartet = {f"vibemind-{sid}.md" for sid, spec in REGISTRY["spaces"].items()
                if spec.get("enabled") is True and spec.get("agent")}
    assert erwartet, "Registry ohne aktive Spaces?"
    assert set(GESCHRIEBEN) == erwartet
    # Jeder Eintrag nennt genau den Agenten seines Space.
    for name, text in GESCHRIEBEN.items():
        sid = name.removeprefix("vibemind-").removesuffix(".md")
        assert f"`{REGISTRY['spaces'][sid]['agent']}`" in text


def test_ordner_ist_aktuell():
    assert av.erzeugen() == GESCHRIEBEN, "python spaces/rowboat/scripts/agenten_verzeichnis.py neu laufen lassen"


def test_eintrag_ist_rowboat_format_ohne_werkzeuge_schluessel_oder_adressen():
    for name, text in GESCHRIEBEN.items():
        kopf = _kopf(text)
        assert set(kopf) == {"name", "description"}, name  # keine tools, kein provider/model
        assert kopf["name"] == name.removesuffix(".md")
        assert "ausgeführt über OpenFang durch das Gehirn" in text
        assert not re.search(r"https?://|\b\d{1,3}(\.\d{1,3}){3}\b|localhost|sk-[a-z0-9-]{8,}|api[_-]?key",
                             text, re.I), name


def test_ohne_agent_oder_ausgeschaltet_kein_eintrag():
    registry = {"spaces": {"a": {"agent": "brain-x", "enabled": False}, "b": {"agent": None, "enabled": True},
                           "desktop": {"agent": "brain-desktop", "enabled": True, "events": {"desktop.blick": {}}}}}
    assert list(av.eintraege(registry, {})) == ["vibemind-desktop.md"]
    assert "Noch keine Beispielsätze" in av.eintraege(registry, {})["vibemind-desktop.md"]


def test_ohne_deutsche_rolle_bricht_der_erzeuger_ab():
    with pytest.raises(KeyError, match="neuer"):
        av.eintraege({"spaces": {"neuer": {"agent": "brain-neu", "enabled": True}}}, {})


def test_beispielsaetze_deutsch_zuerst_ohne_ausgeschaltete_faehigkeiten():
    faehigkeiten = [
        {"capability": "a", "anchor_phrases": ["open the editor", "öffne den Editor"]},
        {"capability": "b", "enabled": False, "anchor_phrases": ["geheim"]},
        {"capability": "c", "anchor_phrases": ["ohne space"]},
        {"capability": "a", "anchor_phrases": ["research.web battery", "lies https://example.org"]},
    ]
    saetze = av.saetze_je_space(faehigkeiten, lambda name, ziel: {"a": "desktop", "b": "desktop"}.get(name))
    assert saetze == {"desktop": ["öffne den Editor", "open the editor"]}
