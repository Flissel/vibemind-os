"""Probe-Werkzeug der Regie-Probe: ein MCP-Server mit genau einem harmlosen Werkzeug.

Die Kennung kommt aus der Umgebung und geht nur ueber den Werkzeugaufruf hinaus; das Protokoll
belegt unabhaengig von jeder Modellantwort, dass das Werkzeug wirklich lief.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from spaces.video.regie.probe import werkzeug_server


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    monkeypatch.setenv("VIDEO_REGIE_PROBE_KENNUNG", "k-123")
    monkeypatch.setenv("VIDEO_REGIE_PROBE_PROTOKOLL", str(tmp_path / "protokoll.jsonl"))
    return werkzeug_server


def _aufruf(server: Any, name: str, argumente: dict[str, Any]) -> dict[str, Any]:
    antwort = server.handle_message(
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": name, "arguments": argumente}}
    )
    assert antwort is not None and antwort["id"] == 7
    return antwort


def test_tools_list_nennt_genau_probe_echo(server: Any) -> None:
    antwort = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    werkzeuge = antwort["result"]["tools"]
    assert len(werkzeuge) == 1
    assert werkzeuge[0]["name"] == "probe_echo"
    assert werkzeuge[0]["inputSchema"]["required"] == ["text"]


def test_aufruf_liefert_echo_und_kennung(server: Any, tmp_path: Path) -> None:
    ergebnis = _aufruf(server, "probe_echo", {"text": "hallo"})["result"]
    assert ergebnis.get("isError") is not True
    assert json.loads(ergebnis["content"][0]["text"]) == {"echo": "hallo", "kennung": "k-123"}


def test_aufruf_schreibt_protokollzeile(server: Any, tmp_path: Path) -> None:
    _aufruf(server, "probe_echo", {"text": "hallo"})
    zeilen = (tmp_path / "protokoll.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(zeilen) == 1
    eintrag = json.loads(zeilen[0])
    assert eintrag["werkzeug"] == "probe_echo"
    assert eintrag["text"] == "hallo"
    assert isinstance(eintrag["zeit"], str) and eintrag["zeit"]


def test_unbekanntes_werkzeug_ist_fehler_ohne_protokoll(server: Any, tmp_path: Path) -> None:
    antwort = _aufruf(server, "rm_rf", {"text": "hallo"})
    assert "error" in antwort or antwort["result"]["isError"] is True
    protokoll = tmp_path / "protokoll.jsonl"
    assert not protokoll.exists() or protokoll.read_text(encoding="utf-8") == ""


def test_fehlender_text_ist_fehler(server: Any) -> None:
    antwort = _aufruf(server, "probe_echo", {})
    assert "error" in antwort or antwort["result"]["isError"] is True


def test_ohne_kennung_startet_nicht(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                    capsysbinary: pytest.CaptureFixture[bytes]) -> None:
    monkeypatch.delenv("VIDEO_REGIE_PROBE_KENNUNG", raising=False)
    monkeypatch.setenv("VIDEO_REGIE_PROBE_PROTOKOLL", str(tmp_path / "protokoll.jsonl"))
    anfrage = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n"
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(anfrage.encode("utf-8")), encoding="utf-8"))
    assert werkzeug_server.main() != 0
    assert capsysbinary.readouterr().out == b""


def test_benachrichtigung_ohne_id_gibt_keine_antwort(server: Any) -> None:
    assert server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
