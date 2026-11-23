"""View service of the SWE-Design space: the stage view, a read API and two actions.

Serves the stage view (one page) and a small API for it.  Bound to 127.0.0.1.

- Read (GET): ``/`` (page), ``/health`` (no database), ``/api/laeufe``, ``/api/lauf``.
- Act (POST): ``/api/freigeben`` (release a run after the clarification) and
  ``/api/uebergeben`` (hand the finished design to the Project Space).  Only from
  this page: the browser's ``Origin`` must be this service's own address, the
  request must carry the page token (``X-Seite``), the body JSON.  The token is
  random per process and only ever written into the served page, so a request
  needs the page itself, not just a forged header.  Both call the fixed tools of ``mcp_server``; nothing else is writable.

The Supabase credential and the coding key stay in this process (taken from the
environment by ``mcp_server``) and never appear in a response.

Start:  python spaces/shuttles/ansicht_server.py [--port 8162]
"""

from __future__ import annotations

import argparse
import hmac
import importlib.util
import json
import os
import secrets
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
HOST = "127.0.0.1"
DEFAULT_PORT = 8162
PAGE_PATH = HERE / "ansicht.html"
PAGE_TOKEN = secrets.token_urlsafe(32)
TOKEN_PLACEHOLDER = b"__SEITEN_TOKEN__"
TOKEN_HEADER = "X-Seite"
LIST_LIMIT = 20
MAX_BODY = 64 * 1024


def _load_core():
    spec = importlib.util.spec_from_file_location("spaces_swedesign_mcp_server", HERE / "mcp_server.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("mcp_server.py not found next to ansicht_server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


core = _load_core()

JSON = "application/json; charset=utf-8"
HTML = "text/html; charset=utf-8"
CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; form-action 'none'"


def _json(status: int, payload: Any) -> tuple[int, str, bytes]:
    return status, JSON, json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _run_detail(run_id: str | None) -> dict[str, Any]:
    """One run with everything the page shows: stages, stage results, design."""
    ready = bool((os.environ.get("CODING_DIENST_SCHLUESSEL") or "").strip())
    if run_id is None:
        runs = core.call_tool("design_liste", {"limit": 1})["laeufe"]
        if not runs:
            return {"lauf": None, "ergebnisse": {}, "entwurf": None, "uebergabe_bereit": ready}
        view = runs[0]
    else:
        view = core.call_tool("design_status", {"run_id": run_id})
    rows = core._request(
        "GET",
        "swe_design_artifacts",
        params={"run_id": f"eq.{view['run_id']}", "select": "rel_path,content_json"},
    )
    by_path = {
        row.get("rel_path"): row.get("content_json")
        for row in (rows if isinstance(rows, list) else [])
        if isinstance(row, dict)
    }
    results = {
        stage: by_path[f"stufen/{stage}.json"]
        for stage in core.SUBMITTABLE_STAGES
        if isinstance(by_path.get(f"stufen/{stage}.json"), dict)
    }
    design = by_path.get("entwurf.json")
    return {"lauf": view, "ergebnisse": results, "entwurf": design if isinstance(design, dict) else None,
            "uebergabe_bereit": ready}


def _status_for(message: str) -> int:
    if message.startswith("lauf_unbekannt"):
        return 404
    if message.startswith(("invalid_arguments", "keine_freigabe_offen", "schon_uebergeben", "entwurf_nicht_fertig",
                           "lauf_beendet", "uebergabe_aus")):
        return 409 if not message.startswith("invalid_arguments") else 400
    return 502


def respond(path: str) -> tuple[int, str, bytes]:
    """Answer one GET.  Pure apart from the reads; the handler only transports."""
    parsed = urllib.parse.urlsplit(path)
    query = urllib.parse.parse_qs(parsed.query)
    route = parsed.path.rstrip("/") or "/"
    if route == "/":
        try:
            return 200, HTML, PAGE_PATH.read_bytes().replace(TOKEN_PLACEHOLDER, PAGE_TOKEN.encode("ascii"))
        except OSError:
            return _json(500, {"error": "seite_fehlt"})
    if route == "/health":
        # Liveness only: no database call, so the app's health probe stays cheap.
        return _json(200, {"status": "ok", "service": "swedesign-ansicht", "stufen": list(core.STAGES)})
    try:
        if route == "/api/laeufe":
            return _json(200, core.call_tool("design_liste", {"limit": LIST_LIMIT}))
        if route == "/api/lauf":
            run_ids = query.get("run_id")
            return _json(200, _run_detail(run_ids[0] if run_ids else None))
    except core.ToolError as exc:
        return _json(_status_for(str(exc)), {"error": str(exc)})
    return _json(404, {"error": "unbekannter_pfad"})


def act(path: str, body: bytes) -> tuple[int, str, bytes]:
    """Answer one POST from the page: exactly two fixed actions."""
    route = urllib.parse.urlsplit(path).path.rstrip("/")
    try:
        data = json.loads(body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return _json(400, {"error": "kein_json"})
    if not isinstance(data, dict):
        return _json(400, {"error": "kein_json_objekt"})
    try:
        if route == "/api/freigeben":
            arguments = {"run_id": data.get("run_id"), "stufe": "klaerung"}
            if "antworten" in data:
                arguments["antworten"] = data["antworten"]
            return _json(200, core.call_tool("design_stufe_freigeben", arguments))
        if route == "/api/uebergeben":
            return _json(200, core.call_tool("design_uebergeben", {"run_id": data.get("run_id")}))
    except core.ToolError as exc:
        return _json(_status_for(str(exc)), {"error": str(exc)})
    return _json(404, {"error": "unbekannter_pfad"})


def host_allowed(host_header: str | None, port: int) -> bool:
    """Only the local address, so another site cannot reach the service by name tricks."""
    return host_header in {f"{HOST}:{port}", f"localhost:{port}"}


def origin_allowed(origin: str | None, port: int) -> bool:
    """A POST must come from this page itself; a browser always sends Origin on POST."""
    return origin in {f"http://{HOST}:{port}", f"http://localhost:{port}"}


def token_ok(token: str | None) -> bool:
    """The POST carries the token written into the served page (constant-time compare)."""
    return token is not None and hmac.compare_digest(token.encode("utf-8"), PAGE_TOKEN.encode("ascii"))


class Handler(BaseHTTPRequestHandler):
    server_version = "swedesign-ansicht/2"

    def _send(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 (name set by http.server)
        if not host_allowed(self.headers.get("Host"), self.server.server_address[1]):
            return self._send(*_json(403, {"error": "fremder_host"}))
        self._send(*respond(self.path))

    def do_POST(self) -> None:  # noqa: N802
        port = self.server.server_address[1]
        if not host_allowed(self.headers.get("Host"), port):
            return self._send(*_json(403, {"error": "fremder_host"}))
        if not origin_allowed(self.headers.get("Origin"), port):
            return self._send(*_json(403, {"error": "nur_von_dieser_seite"}))
        if not token_ok(self.headers.get(TOKEN_HEADER)):
            return self._send(*_json(403, {"error": "seite_unbekannt"}))
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._send(*_json(415, {"error": "nur_json"}))
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            return self._send(*_json(413, {"error": "koerper_zu_gross"}))
        self._send(*act(self.path, self.rfile.read(length)))

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return  # quiet: the page polls every two seconds


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage view of the SWE-Design space")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    port = parser.parse_args().port
    server = ThreadingHTTPServer((HOST, port), Handler)
    print(f"swedesign-ansicht ready on http://{HOST}:{port}", file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
