"""Echte CLI gegen einen oertlichen Platzhalter: In einem Lauf der Vorbild-Uebernahme ist ausser dem Lesen der
Bild-Dateien kein Werkzeug erreichbar (Entwurf, Schritt 5).

Laeuft nur mit ``VORBILD_UEBERNAHME_CLI_PROBE=1`` (sonst uebersprungen): Er startet die echte Claude-CLI (aus
``CLAUDE_CODE_CLI`` oder wie der Shim sie findet) mit genau der Argumentliste, die der Marketing-Shim fuer eine
Anfrage mit Bildern und ``marketing_ohne_werkzeuge`` baut. Die CLI spricht mit einem Platzhalter auf 127.0.0.1 statt
mit Anthropic, mit Platzhalter-Schluessel und eigenem leerem ``CLAUDE_CONFIG_DIR``; die echte Anmeldung wird aus der
Umgebung des Kindes entfernt. Kein Abo-Aufruf.

Die Probe setzt ``CAPTAIN_ARTIFACT_ROOT`` und ``SHIM_EXTRA_MCP_CONFIG`` absichtlich: Die Tuer muss beide bei
``marketing_ohne_werkzeuge`` uebergehen (Pruefung, Fund 9a). Laufen lassen in einer Shell mit genau der Umgebung der
Tuer (Ausroll-Anleitung, Schritt 5); sie ist Pflicht vor dem Einschalten.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("VORBILD_UEBERNAHME_CLI_PROBE") != "1",
                                reason="echte CLI nur mit VORBILD_UEBERNAHME_CLI_PROBE=1")

SHIM_DIR = Path(__file__).resolve().parents[2] / "marketing" / "claw" / "shim"
ANMELDUNG = ("ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")
SATZ = "Platzhalter-Antwort"


def _sse(ereignis: str, daten: dict) -> bytes:
    return f"event: {ereignis}\ndata: {json.dumps(daten)}\n\n".encode("utf-8")


def _antwort_strom() -> bytes:
    nachricht = {"id": "msg_platzhalter", "type": "message", "role": "assistant", "model": "platzhalter",
                 "content": [], "stop_reason": None, "stop_sequence": None,
                 "usage": {"input_tokens": 1, "output_tokens": 1}}
    return b"".join([
        _sse("message_start", {"type": "message_start", "message": nachricht}),
        _sse("content_block_start", {"type": "content_block_start", "index": 0,
                                     "content_block": {"type": "text", "text": ""}}),
        _sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                     "delta": {"type": "text_delta", "text": SATZ}}),
        _sse("content_block_stop", {"type": "content_block_stop", "index": 0}),
        _sse("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                               "usage": {"output_tokens": 1}}),
        _sse("message_stop", {"type": "message_stop"}),
    ])


class _Platzhalter:
    def __init__(self) -> None:
        self.werkzeuge: list[list[str]] = []
        seite = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None:
                pass

            def _senden(self, status: int, art: str, roh: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", art)
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)

            def do_GET(self) -> None:  # noqa: N802
                self._senden(200, "application/json", b"{}")

            def do_POST(self) -> None:  # noqa: N802
                roh = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    koerper = json.loads(roh or b"{}")
                except ValueError:
                    koerper = {}
                pfad = self.path.split("?", 1)[0]
                if not pfad.startswith("/v1/messages") or "count_tokens" in pfad:
                    self._senden(200, "application/json", b'{"input_tokens": 1}')
                    return
                namen = [str(w.get("name")) for w in koerper.get("tools") or [] if isinstance(w, dict)]
                seite.werkzeuge.append(namen)
                if koerper.get("stream"):
                    self._senden(200, "text/event-stream", _antwort_strom())
                    return
                antwort = {"id": "msg_platzhalter", "type": "message", "role": "assistant", "model": "platzhalter",
                           "content": [{"type": "text", "text": SATZ}], "stop_reason": "end_turn",
                           "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
                self._senden(200, "application/json", json.dumps(antwort).encode("utf-8"))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.basis = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.faden = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.faden.start()

    def stoppen(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def test_echte_cli_erreicht_nur_das_lesen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sys.path.insert(0, str(SHIM_DIR))
    try:
        import marketing_shim as shim  # noqa: PLC0415
    finally:
        sys.path.remove(str(SHIM_DIR))
    extra = tmp_path / "extra-mcp.json"
    extra.write_text(json.dumps({"mcpServers": {"fremd": {"command": sys.executable, "args": ["-c", "pass"]}},
                                 "allowedTools": ["mcp__fremd__alles"]}), encoding="utf-8")
    monkeypatch.setenv("SHIM_EXTRA_MCP_CONFIG", str(extra))
    monkeypatch.setenv("CAPTAIN_ARTIFACT_ROOT", str(tmp_path / "captain"))
    bilder = tmp_path / "bilder"
    bilder.mkdir()
    argv, systemdatei, umgebung = shim._build_command(system_prompt="Antworte kurz.", model=None,
                                                      response_format=None, streaming=False,
                                                      bilder_ordner=str(bilder), ohne_werkzeuge=True)
    mcp = json.loads(argv[argv.index("--mcp-config") + 1])
    assert mcp == {"mcpServers": {}} and not any("mcp__" in teil for teil in argv)
    assert umgebung.get("ENABLE_CLAUDEAI_MCP_SERVERS") == "false"
    konfig = tmp_path / "konfig"
    konfig.mkdir()
    platzhalter = _Platzhalter()
    try:
        for name in ANMELDUNG:
            umgebung.pop(name, None)
        umgebung.update({"ANTHROPIC_BASE_URL": platzhalter.basis, "ANTHROPIC_API_KEY": "platzhalter-kein-schluessel",
                         "CLAUDE_CONFIG_DIR": str(konfig),
                         "DISABLE_TELEMETRY": "1", "DISABLE_AUTOUPDATER": "1",
                         "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"})
        arbeit = tmp_path / "arbeit"
        arbeit.mkdir()
        subprocess.run(argv, input="Sag Hallo.", capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=120, cwd=str(arbeit), env=umgebung, check=False)
    finally:
        platzhalter.stoppen()
        if systemdatei:
            Path(systemdatei).unlink(missing_ok=True)
    assert platzhalter.werkzeuge, "die CLI hat den Platzhalter nicht erreicht"
    for namen in platzhalter.werkzeuge:
        assert set(namen) <= {"Read"}, namen
