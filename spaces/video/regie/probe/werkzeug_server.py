"""Probe-Werkzeug der Regie-Probe (Stufe 0): ein MCP-Server ueber stdio mit genau einem Werkzeug.

Die Probe misst, ob ein Agent ein MCP-Werkzeug wirklich aufruft. Dafuer liefert ``probe_echo`` den
Text zurueck, zusammen mit einer Zufallskennung, die nur dieser Dienst kennt (aus der Umgebung).
Jeder Aufruf haengt eine Zeile an eine JSONL-Datei an; so laesst sich unabhaengig von jeder
Modellantwort belegen, dass das Werkzeug lief.

Umgebung (beide Pflicht):
- ``VIDEO_REGIE_PROBE_KENNUNG``: die Zufallskennung.
- ``VIDEO_REGIE_PROBE_PROTOKOLL``: Pfad der JSONL-Datei.

stdout gehoert allein dem JSON-RPC; alles andere geht nach stderr. Kein Modell, kein Netz.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

SERVER_NAME = "video-regie-probe"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2024-11-05"
KENNUNG_VAR = "VIDEO_REGIE_PROBE_KENNUNG"
PROTOKOLL_VAR = "VIDEO_REGIE_PROBE_PROTOKOLL"
WERKZEUG = "probe_echo"

TOOLS: list[dict[str, Any]] = [
    {
        "name": WERKZEUG,
        "description": "Harmless probe: returns the given text unchanged together with this server's probe id.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Any text; it is echoed back."}},
            "required": ["text"],
        },
    },
]


class ToolError(Exception):
    """Fehler, dessen Text an den Aufrufer zurueck darf."""


def _umgebung(name: str) -> str:
    wert = os.environ.get(name, "").strip()
    if not wert:
        raise ToolError(f"konfiguration: {name} fehlt")
    return wert


def _protokollieren(text: str) -> None:
    zeile = {"zeit": datetime.now(timezone.utc).isoformat(), "werkzeug": WERKZEUG, "text": text}
    with Path(_umgebung(PROTOKOLL_VAR)).open("a", encoding="utf-8") as datei:
        datei.write(json.dumps(zeile, ensure_ascii=False) + "\n")


def call_tool(name: str, arguments: Mapping[str, Any]) -> dict[str, str]:
    if name != WERKZEUG:
        raise ToolError(f"werkzeug_unbekannt: {name}")
    text = arguments.get("text")
    if not isinstance(text, str):
        raise ToolError("eingabe_ungueltig: text muss Text sein")
    kennung = _umgebung(KENNUNG_VAR)
    try:
        _protokollieren(text)
    except OSError:
        raise ToolError("protokoll_unschreibbar: die Protokolldatei ist nicht schreibbar") from None
    return {"echo": text, "kennung": kennung}


def _tool_result(payload: Any, *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        "isError": is_error,
    }


def handle_message(nachricht: Mapping[str, Any]) -> dict[str, Any] | None:
    """Die unterstuetzten JSON-RPC-Methoden; schreibt nichts nach stdout."""
    if "id" not in nachricht:
        return None  # Benachrichtigung: nie eine Antwort
    request_id = nachricht.get("id")
    method = nachricht.get("method")
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "capabilities": {"tools": {}},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = nachricht.get("params")
        name = params.get("name") if isinstance(params, Mapping) else None
        arguments = params.get("arguments", {}) if isinstance(params, Mapping) else None
        if not isinstance(name, str) or not isinstance(arguments, Mapping):
            fehler = {"error": "eingabe_ungueltig: name und arguments sind noetig"}
            return {"jsonrpc": "2.0", "id": request_id, "result": _tool_result(fehler, is_error=True)}
        try:
            return {"jsonrpc": "2.0", "id": request_id, "result": _tool_result(call_tool(name, arguments))}
        except ToolError as exc:
            return {"jsonrpc": "2.0", "id": request_id, "result": _tool_result({"error": str(exc)}, is_error=True)}
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": "method not found"}}


def main() -> int:
    """JSON-RPC-Zeilen ueber stdio, bis die Eingabe endet.

    Ohne Kennung oder Protokollpfad startet der Dienst nicht (Rueckgabe 2, nichts auf stdout).
    Bytes rein, Bytes raus: Die Anfrage wird als UTF-8 gelesen und die Antwort als reines ASCII
    geschrieben, egal welche Codepage Windows fuer umgeleitete Ausgaben waehlt (sonst cp1252).
    """
    for name in (KENNUNG_VAR, PROTOKOLL_VAR):
        if not os.environ.get(name, "").strip():
            sys.stderr.write(f"{SERVER_NAME}: {name} fehlt, Dienst startet nicht\n")
            sys.stderr.flush()
            return 2
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    for raw_line in stdin:
        if not raw_line.strip():
            continue
        request_id = None
        try:
            nachricht = json.loads(raw_line.decode("utf-8"))
            if not isinstance(nachricht, Mapping):
                raise ValueError("request must be an object")
            request_id = nachricht.get("id")
            antwort = handle_message(nachricht)
        except (ValueError, UnicodeDecodeError):
            antwort = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        except Exception as exc:  # noqa: BLE001 - eine Anfrage darf den Dienst nie beenden
            sys.stderr.write(f"{SERVER_NAME}: interner Fehler {type(exc).__name__}\n")
            sys.stderr.flush()
            fehler = {"error": f"internal_error: {type(exc).__name__}"}
            antwort = {"jsonrpc": "2.0", "id": request_id, "result": _tool_result(fehler, is_error=True)}
        if antwort is not None:
            stdout.write(json.dumps(antwort, ensure_ascii=True).encode("ascii") + b"\n")
            stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
