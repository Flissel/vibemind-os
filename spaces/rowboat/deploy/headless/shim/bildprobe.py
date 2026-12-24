"""Bild-Probe fuer den Rowboat-Shim: nimmt die CLI hier ein Bild an - ohne Abo-Aufruf?

Startet einen HTTP-Platzhalter auf 127.0.0.1 (freier Port), der /v1/messages mit einem festen Satz
beantwortet und sich merkt, ob ein image-Block mit genau den gesendeten Daten ankam. Die CLI laeuft
mit --input-format stream-json gegen diesen Platzhalter (ANTHROPIC_BASE_URL), mit Platzhalter-
Schluessel und eigenem leerem CLAUDE_CONFIG_DIR. Die echte Anmeldung (ANTHROPIC_AUTH_TOKEN,
CLAUDE_CODE_OAUTH_TOKEN) wird aus der Umgebung des Kindes entfernt: sie darf nie an den Platzhalter.

Nur Standardbibliothek. Aufruf im Shim-Container:
    python3 bildprobe.py            CLI aus CLAUDE_CODE_CLI, sonst 'claude'
Ausgabe eine Zeile: 'BILD KOMMT AN (CLI <Fassung>)' und Ende 0, sonst 'BILD KOMMT NICHT AN: <Grund>'
und Ende 1.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Mapping

# 1x1-PNG, dieselben Bytes wie in der ersten Messung mit der CLI.
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
SATZ = "Platzhalter-Antwort"
ZEITLIMIT_S = 90
PLATZHALTER_SCHLUESSEL = "platzhalter-kein-echter-schluessel"
ANMELDUNG = ("ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")


class Platzhalter:
    """Lokaler Ersatz fuer die Anthropic-Schnittstelle; zaehlt Anfragen und erkennt das Bild."""

    def __init__(self, bild_b64: str) -> None:
        self.bild_b64 = bild_b64
        self.anfragen = 0
        self.bild_angekommen = False
        self.fremdes_bild = False
        self.user_agent = ""
        self._sperre = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._faden: threading.Thread | None = None
        self.basis_url = ""

    def anfrage_sehen(self, koerper: Any, user_agent: str) -> None:
        with self._sperre:
            self.anfragen += 1
            self.user_agent = user_agent or self.user_agent
            for nachricht in (koerper.get("messages") or []) if isinstance(koerper, dict) else []:
                inhalt = nachricht.get("content") if isinstance(nachricht, dict) else None
                for teil in inhalt if isinstance(inhalt, list) else []:
                    if not isinstance(teil, dict) or teil.get("type") != "image":
                        continue
                    quelle = teil.get("source") or {}
                    if isinstance(quelle, dict) and quelle.get("data") == self.bild_b64:
                        self.bild_angekommen = True
                    else:
                        self.fremdes_bild = True

    def stoppen(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._faden is not None:
            self._faden.join(timeout=5)


def _sse(ereignis: str, daten: dict) -> bytes:
    return f"event: {ereignis}\ndata: {json.dumps(daten)}\n\n".encode("utf-8")


def _sse_antwort() -> bytes:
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


def _handler_fuer(platzhalter: Platzhalter) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003 - Probe bleibt still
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
            laenge = int(self.headers.get("Content-Length") or 0)
            roh = self.rfile.read(laenge) if laenge else b""
            try:
                koerper = json.loads(roh or b"{}")
            except ValueError:
                koerper = {}
            pfad = self.path.split("?", 1)[0]
            if not pfad.startswith("/v1/messages") or "count_tokens" in pfad:
                self._senden(200, "application/json", json.dumps({"input_tokens": 1}).encode("utf-8"))
                return
            platzhalter.anfrage_sehen(koerper, self.headers.get("User-Agent") or "")
            if isinstance(koerper, dict) and koerper.get("stream"):
                self._senden(200, "text/event-stream", _sse_antwort())
                return
            antwort = {"id": "msg_platzhalter", "type": "message", "role": "assistant", "model": "platzhalter",
                       "content": [{"type": "text", "text": SATZ}], "stop_reason": "end_turn",
                       "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
            self._senden(200, "application/json", json.dumps(antwort).encode("utf-8"))

    return Handler


def platzhalter_starten(bild_b64: str = PNG) -> Platzhalter:
    platzhalter = Platzhalter(bild_b64)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler_fuer(platzhalter))
    server.daemon_threads = True
    platzhalter._server = server
    platzhalter.basis_url = f"http://127.0.0.1:{server.server_address[1]}"
    platzhalter._faden = threading.Thread(target=server.serve_forever, name="bildprobe-platzhalter", daemon=True)
    platzhalter._faden.start()
    return platzhalter


def kind_umgebung(umgebung: Mapping[str, str], basis_url: str, ordner: Any) -> dict[str, str]:
    """Umgebung der CLI: Platzhalter statt Anthropic, eigener Konfig-Ordner, KEINE echte Anmeldung."""
    kind = dict(umgebung)
    for name in ANMELDUNG:
        kind.pop(name, None)
    kind.update({
        "ANTHROPIC_BASE_URL": basis_url,
        "ANTHROPIC_API_KEY": PLATZHALTER_SCHLUESSEL,
        "CLAUDE_CONFIG_DIR": str(ordner),
        "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
        "DISABLE_TELEMETRY": "1",
        "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    })
    return kind


def nachricht(bild_b64: str) -> str:
    """Die eine stream-json-Zeile, wie die Shim-Huelle sie der CLI gibt."""
    zeile = {"type": "user", "message": {"role": "user", "content": [
        {"type": "text", "text": "Was steht im Bild?"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": bild_b64}},
    ]}}
    return json.dumps(zeile, ensure_ascii=False) + "\n"


def cli_argv(cli: str) -> list[str]:
    return [cli, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {}}),
            "--setting-sources", "", "--tools", "", "--no-session-persistence"]


def cli_starten(argv: list[str], eingabe: str, umgebung: dict[str, str], ordner: Any, zeitlimit: float) -> Any:
    return subprocess.run(argv, input=eingabe, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=zeitlimit, cwd=str(ordner), env=umgebung, check=False)


def fassung_lesen(ausgabe: str, user_agent: str) -> str:
    """CLI-Fassung aus der init-Zeile der Ausgabe, sonst aus dem User-Agent der Anfrage."""
    for zeile in str(ausgabe or "").splitlines():
        try:
            objekt = json.loads(zeile)
        except ValueError:
            continue
        if isinstance(objekt, dict) and isinstance(objekt.get("claude_code_version"), str):
            return objekt["claude_code_version"]
    treffer = re.search(r"claude-cli/([0-9][0-9A-Za-z.\-+]*)", user_agent or "")
    return treffer.group(1) if treffer else "unbekannt"


def _kurz(text: Any) -> str:
    return " ".join(str(text or "").split())[:200]


def main(argv: list[str] | None = None,
         starter: Callable[[list[str], str, dict[str, str], Any, float], Any] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Nimmt die Claude-CLI hier ein Bild an? (ohne Abo-Aufruf)")
    parser.add_argument("--cli", default="", help="Pfad zur CLI (Vorgabe: CLAUDE_CODE_CLI, sonst claude)")
    args = parser.parse_args(argv)
    cli = args.cli.strip() or os.environ.get("CLAUDE_CODE_CLI", "").strip() or "claude"
    cli = shutil.which(cli) or cli
    starter = starter or cli_starten

    platzhalter = platzhalter_starten(PNG)
    ordner = Path(tempfile.mkdtemp(prefix="claude-bildprobe-"))
    ergebnis: Any = None
    grund = ""
    try:
        try:
            ergebnis = starter(cli_argv(cli), nachricht(PNG), kind_umgebung(os.environ, platzhalter.basis_url, ordner),
                               ordner, ZEITLIMIT_S)
        except FileNotFoundError:
            grund = f"CLI nicht gefunden ({cli})"
        except subprocess.TimeoutExpired:
            grund = f"Zeitlimit {ZEITLIMIT_S} s ueberschritten"
    finally:
        platzhalter.stoppen()
        shutil.rmtree(ordner, ignore_errors=True)

    if platzhalter.bild_angekommen:
        fassung = fassung_lesen(getattr(ergebnis, "stdout", ""), platzhalter.user_agent)
        print(f"BILD KOMMT AN (CLI {fassung})")
        return 0
    if not grund:
        if platzhalter.fremdes_bild:
            grund = "Bild kam mit veraenderten Daten an"
        elif platzhalter.anfragen:
            grund = f"{platzhalter.anfragen} Anfrage(n) am Platzhalter, aber ohne Bild-Block"
        else:
            rc = getattr(ergebnis, "returncode", "?")
            fehler = _kurz(getattr(ergebnis, "stderr", "")) or _kurz(getattr(ergebnis, "stdout", ""))
            grund = f"keine Anfrage am Platzhalter (CLI Ende {rc}{': ' + fehler if fehler else ''})"
    print(f"BILD KOMMT NICHT AN: {grund}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
