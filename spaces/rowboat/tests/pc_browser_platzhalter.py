"""Platzhalter für das Browser-Programm der Brücke: spricht MCP über stdio (JSON-RPC 2.0, eine Zeile je Objekt).

Kennt ein Werkzeug ``browser`` mit dem Argument ``command``. Antworten je Befehl:
``tab new`` → ``tab 1 offen``; ``get title`` → ``Titel: Beispiel``; ``get gross`` → 50 000 mal ``x``;
``get haengen`` → antwortet nie; ``get sterben`` → beendet sich ohne Antwort; ``get fehler`` → ``isError``;
``get kein-text`` → nur ein Bild-Teil; alles andere → ``ok: <befehl>``.
Schreibt vor der ersten Antwort eine Meldung ohne ``id``. Mit ``--protokoll <datei>`` hängt es jeden empfangenen
Befehl als Zeile an die Datei an, bevor es antwortet. Nur für Tests.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

WERKZEUG = {
    "name": "browser",
    "description": "Platzhalter-Browser",
    "inputSchema": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
}


def _schreiben(objekt: dict[str, Any]) -> None:
    sys.stdout.buffer.write(json.dumps(objekt, ensure_ascii=False).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def _text(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}]}


def _werkzeug_ergebnis(befehl: str) -> dict[str, Any]:
    if befehl == "tab new":
        return _text("tab 1 offen")
    if befehl == "get title":
        return _text("Titel: Beispiel")
    if befehl == "get gross":
        return _text("x" * 50_000)
    if befehl == "get haengen":
        while True:
            time.sleep(3600)
    if befehl == "get sterben":
        sys.stdout.buffer.flush()
        raise SystemExit(0)
    if befehl == "get fehler":
        return {"content": [{"type": "text", "text": "Fehler im Platzhalter"}], "isError": True}
    if befehl == "get kein-text":
        return {"content": [{"type": "image", "data": "", "mimeType": "image/png"}]}
    return _text(f"ok: {befehl}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protokoll")
    args = parser.parse_args(argv)

    _schreiben({"jsonrpc": "2.0", "method": "notifications/message",
                "params": {"level": "info", "data": "Platzhalter bereit"}})
    for zeile in sys.stdin.buffer:
        try:
            nachricht = json.loads(zeile.decode("utf-8"))
        except ValueError:
            continue
        if not isinstance(nachricht, dict) or "id" not in nachricht:
            continue  # Benachrichtigungen wie notifications/initialized brauchen keine Antwort
        kennung = nachricht["id"]
        methode = nachricht.get("method")
        if methode == "initialize":
            _schreiben({"jsonrpc": "2.0", "id": kennung, "result": {
                "protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                "serverInfo": {"name": "pc-browser-platzhalter", "version": "1"}}})
        elif methode == "tools/list":
            _schreiben({"jsonrpc": "2.0", "id": kennung, "result": {"tools": [WERKZEUG]}})
        elif methode == "tools/call":
            params = nachricht.get("params") or {}
            befehl = str((params.get("arguments") or {}).get("command", ""))
            if args.protokoll:
                with open(args.protokoll, "a", encoding="utf-8") as datei:
                    datei.write(befehl + "\n")
            if params.get("name") != "browser":
                _schreiben({"jsonrpc": "2.0", "id": kennung,
                            "error": {"code": -32602, "message": "unbekanntes Werkzeug"}})
                continue
            _schreiben({"jsonrpc": "2.0", "id": kennung, "result": _werkzeug_ergebnis(befehl)})
        else:
            _schreiben({"jsonrpc": "2.0", "id": kennung, "error": {"code": -32601, "message": "unbekannte Methode"}})
    return 0


if __name__ == "__main__":
    sys.exit(main())
