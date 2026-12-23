"""Wegwerf-Heimordner der Regie-Probe: config.yaml und SOUL.md fuer genau einen Hermes-Lauf.

Geprueft wird nur das Geschriebene. Kein Hermes, kein Modell, kein Netz.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from spaces.video.regie.probe import hermes_heim
from spaces.video.regie.probe.werkzeug_server import KENNUNG_VAR, PROTOKOLL_VAR

ZUGANG = "http://127.0.0.1:8156/v1"


def _bauen(ziel: Path, **abweichung: Any) -> dict[str, Any]:
    argumente: dict[str, Any] = {
        "zugang_url": ZUGANG,
        "python": "python.exe",
        "server": ziel.parent / "werkzeug_server.py",
        "kennung": "k-123",
        "protokoll": ziel.parent / "protokoll.jsonl",
    }
    argumente.update(abweichung)
    assert hermes_heim.heim_bauen(ziel, **argumente) == ziel
    return yaml.safe_load((ziel / "config.yaml").read_text(encoding="utf-8"))


def test_config_zeigt_auf_lokalen_zugang_und_opus(tmp_path: Path) -> None:
    config = _bauen(tmp_path / "heim")
    assert config["model"]["default"] == "claude-code-opus" == hermes_heim.MODELL
    assert config["model"]["provider"] == "custom"
    assert config["model"]["base_url"] == "http://127.0.0.1:8156/v1"
    soul = (tmp_path / "heim" / "SOUL.md").read_text(encoding="utf-8")
    assert "Werkzeug" in soul and "Daten" in soul


def test_config_nennt_genau_einen_mcp_server(tmp_path: Path) -> None:
    config = _bauen(tmp_path / "heim", python="py.exe", kennung="k-xyz")
    assert list(config["mcp_servers"]) == ["probe"]
    probe = config["mcp_servers"]["probe"]
    assert probe["command"] == "py.exe"
    assert probe["args"] == [str(tmp_path / "werkzeug_server.py")]
    assert probe["env"] == {KENNUNG_VAR: "k-xyz", PROTOKOLL_VAR: str(tmp_path / "protokoll.jsonl")}
    assert probe["tools"]["include"] == ["probe_echo"]


def test_keine_eigenen_werkzeuge_von_hermes(tmp_path: Path) -> None:
    config = _bauen(tmp_path / "heim")
    # Leere Liste je Plattform: keine eingebauten Toolsets; MCP-Server nimmt Hermes trotzdem mit (kein no_mcp).
    assert config["platform_toolsets"] == {"cli": [], "api_server": []}
    gesperrt = set(config["agent"]["disabled_toolsets"])
    eigene = {"terminal", "file", "web", "browser", "code_execution", "delegation", "memory", "skills", "kanban"}
    assert eigene <= gesperrt
    probe = config["mcp_servers"]["probe"]
    assert probe["tools"]["resources"] is False and probe["tools"]["prompts"] is False
    assert probe["sampling"]["enabled"] is False


def test_gedaechtnis_und_titel_sind_aus(tmp_path: Path) -> None:
    config = _bauen(tmp_path / "heim")
    assert config["memory"]["memory_enabled"] is False
    assert config["memory"]["user_profile_enabled"] is False
    assert config["skills"]["creation_nudge_interval"] == 0
    assert config["plugins"]["enabled"] == []
    assert config["auxiliary"]["title_generation"]["enabled"] is False


def test_runden_und_wiederholung_begrenzt(tmp_path: Path) -> None:
    config = _bauen(tmp_path / "heim")
    assert config["agent"]["max_turns"] == 4 == hermes_heim.MAX_RUNDEN
    assert config["agent"]["api_max_retries"] == 1
    assert config["agent"]["verify_on_stop"] is False


@pytest.mark.parametrize("url", ["http://example.org/v1", "http://localhost:8156/v1", "127.0.0.1:8156/v1",
                                 "ftp://127.0.0.1:8156/v1"])
def test_fremder_host_wird_abgelehnt(tmp_path: Path, url: str) -> None:
    with pytest.raises(ValueError):
        _bauen(tmp_path / "heim", zugang_url=url)
    assert not (tmp_path / "heim" / "config.yaml").exists()


def test_pfade_mit_leerzeichen_und_backslash_bleiben_gueltiges_yaml(tmp_path: Path) -> None:
    python = "C:\\Program Files\\Py thon\\python.exe"
    server = tmp_path / "mit leer zeichen" / "werkzeug_server.py"
    protokoll = tmp_path / "a: b # c" / "protokoll.jsonl"
    config = _bauen(tmp_path / "heim mit leerzeichen", python=python, server=server, protokoll=protokoll,
                    kennung="k: #1 'x' \"y\"")
    probe = config["mcp_servers"]["probe"]
    assert probe["command"] == python
    assert probe["args"] == [str(server)]
    assert probe["env"] == {KENNUNG_VAR: "k: #1 'x' \"y\"", PROTOKOLL_VAR: str(protokoll)}
