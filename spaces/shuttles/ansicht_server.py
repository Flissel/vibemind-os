"""Read-only view service of the SWE-Design space.

Serves the stage view (one page) and a small read API for it.  Bound to
127.0.0.1 only, GET only, writes nothing.  The Supabase credential stays in
this process (taken from the environment by ``mcp_server``) and never appears
in a response.

Start:  python spaces/shuttles/ansicht_server.py [--port 8162]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
HOST = "127.0.0.1"
DEFAULT_PORT = 8162
PAGE_PATH = HERE / "ansicht.html"
LIST_LIMIT = 20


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


def _json(status: int, payload: Any) -> tuple[int, str, bytes]:
    return status, JSON, json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _run_detail(run_id: str | None) -> dict[str, Any]:
    """One run with everything the page shows: stages, stage results, design."""
    if run_id is None:
        runs = core.call_tool("design_liste", {"limit": 1})["laeufe"]
        if not runs:
            return {"lauf": None, "ergebnisse": {}, "entwurf": None}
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
    return {"lauf": view, "ergebnisse": results, "entwurf": design if isinstance(design, dict) else None}


def respond(path: str) -> tuple[int, str, bytes]:
    """Answer one GET.  Pure apart from the reads; the handler only transports."""
    parsed = urllib.parse.urlsplit(path)
    query = urllib.parse.parse_qs(parsed.query)
    route = parsed.path.rstrip("/") or "/"
    if route == "/":
        try:
            return 200, HTML, PAGE_PATH.read_bytes()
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
        message = str(exc)
        status = 404 if message.startswith("lauf_unbekannt") else 400 if message.startswith("invalid_arguments") else 502
        return _json(status, {"error": message})
    return _json(404, {"error": "unbekannter_pfad"})


def host_allowed(host_header: str | None, port: int) -> bool:
    """Only the local address, so another site cannot reach the service by name tricks."""
    return host_header in {f"{HOST}:{port}", f"localhost:{port}"}


class Handler(BaseHTTPRequestHandler):
    server_version = "swedesign-ansicht/1"

    def do_GET(self) -> None:  # noqa: N802 (name set by http.server)
        if not host_allowed(self.headers.get("Host"), self.server.server_address[1]):
            status, content_type, body = _json(403, {"error": "fremder_host"})
        else:
            status, content_type, body = respond(self.path)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'",
        )
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return  # quiet: the page polls every two seconds


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only stage view of the SWE-Design space")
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
