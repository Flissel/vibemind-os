"""View service of the SWE-Design space: the stage view, a read API and two actions.

Serves the stage view (one page) and a small API for it.  Bound to 127.0.0.1.

- Read (GET): ``/`` (page), ``/health`` (no database), ``/api/laeufe``, ``/api/lauf``,
  ``/api/projekte`` and ``/api/projekt`` (promoted projects and their starting point).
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
import hashlib
import hmac
import importlib.util
import json
import os
import re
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


def _load_tore():
    spec = importlib.util.spec_from_file_location("spaces_swedesign_tore", HERE / "tore.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("tore.py not found next to ansicht_server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tore = _load_tore()
KENNUNG = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_KARTEN = 600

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


# ── Promoted projects (read only) ──────────────────────────────────────
# The starting point of a design: the bubble a project was promoted from, with
# white paper, cards, connections and rating.  A fixed snapshot in
# projects.metadata["uebergabe"] wins; without one the live bubble is shown and
# marked as such.  The gate check is always recomputed here, never taken from
# the snapshot, so a stored "passed" cannot vouch for itself.

def _get(table: str, params: Any) -> list:
    rows = core._request("GET", table, params=dict(params))
    return rows if isinstance(rows, list) else []


def _projects() -> dict[str, Any]:
    # Only the snapshot's version, not the snapshot: a list must not carry up to 600 000 characters per row.
    rows = _get("projects", {"select": "id,name,status,created_at,from_idea_id,"
                                       "stand_version:metadata->uebergabe->>version",
                             "from_idea_id": "not.is.null", "order": "created_at.desc", "limit": str(LIST_LIMIT)})
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        out.append({"project_id": row.get("id"), "name": row.get("name"), "status": row.get("status"),
                    "angelegt_am": row.get("created_at"), "bubble_id": row.get("from_idea_id"),
                    "fester_stand": row.get("stand_version") is not None})
    return {"projekte": out}


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def checksum_state(stand: dict[str, Any]) -> str:
    """'stimmt', 'falsch' or 'fehlt': sha256 over canonical JSON without am/pruefsumme (befoerdern-uebergabe.md)."""
    stored = stand.get("pruefsumme")
    if not isinstance(stored, str) or not stored.startswith("sha256:"):
        return "fehlt"
    body = {k: v for k, v in stand.items() if k not in ("am", "pruefsumme")}
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "stimmt" if hmac.compare_digest(stored, "sha256:" + hashlib.sha256(canonical).hexdigest()) else "falsch"


def _from_snapshot(stand: dict[str, Any]) -> tuple[list, list, Any, dict | None]:
    """Snapshot format (befoerdern-uebergabe.md) back into card/edge rows for the gate check."""
    cards = []
    for k in stand.get("karten") or []:
        if not isinstance(k, dict) or not k.get("id"):
            continue
        art = k.get("art")
        # art: notiz | dokument | white_paper | gruppe (befoerdern-uebergabe.md, "Gebaut").
        meta: dict[str, Any] = {"gruppen_kopf": True} if art == "gruppe" else {"art": "white_paper"} \
            if art == "white_paper" else {}
        cards.append({"id": str(k.get("id")), "node_type": "dokument" if art in ("dokument", "white_paper") else "note",
                      "title": _text(k.get("titel")), "content": _text(k.get("text")), "metadata": meta,
                      "gruppe": k.get("gruppe") if isinstance(k.get("gruppe"), str) else None})
    edges = [{"from_node_id": str(e.get("von")), "to_node_id": str(e.get("nach")), "edge_type": _text(e.get("art"))}
             for e in (stand.get("kanten") or []) if isinstance(e, dict)]
    wp = stand.get("white_paper") if isinstance(stand.get("white_paper"), dict) else None
    paper = {"titel": _text(wp.get("titel")), "text": _text(wp.get("text"))} if wp else None
    cards = cards[:MAX_KARTEN]
    if wp:
        # As a document card, so the gate check counts its coverage like for a live bubble.
        sources = [str(q) for q in (wp.get("quellen") or []) if q]
        cards.append({"id": str(wp.get("node_id") or "white_paper"), "node_type": "dokument", "title": paper["titel"],
                      "content": paper["text"], "metadata": {"art": "white_paper", "quellen": sources}})
    return cards, edges, stand.get("bewertung"), paper


def rating_of(bubble: dict[str, Any]) -> dict[str, Any] | None:
    """The bubble's rating as the promote tool builds it (spaces/ideas/mcp_server.py ``_bewertung``, F2b).

    ``ideas.score`` defaults to 0.0, so a bare 0 without any reason counts as never rated.  Kept word for
    word with the ideas tool; once that rule moves into spaces/_contract/kartenregeln.py, load it from there.
    """
    metadata = bubble.get("metadata") if isinstance(bubble.get("metadata"), dict) else {}
    reasons = metadata.get("bewertungen") if isinstance(metadata.get("bewertungen"), list) else []
    score = bubble.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        score = None
    if (score is None or score == 0) and not reasons:
        return None
    return {"score": score, "begruendungen": len(reasons)}


def _from_live(bubble: dict[str, Any], cards: list, edges: list) -> tuple[list, list, Any, dict | None]:
    rating = rating_of(bubble)
    heads = {k.get("id"): _text(k.get("title")) for k in cards if tore.ist_gruppenkopf(k)}
    group_of = {e.get("to_node_id"): heads[e.get("from_node_id")] for e in edges if e.get("from_node_id") in heads}
    for k in cards:
        k["gruppe"] = group_of.get(k.get("id"))
    papers = [k for k in cards if tore.ist_white_paper(k)]
    newest = max(papers, key=lambda k: str(k.get("updated_at") or "")) if papers else None
    paper = {"titel": _text(newest.get("title")), "text": _text(newest.get("content"))} if newest else None
    return cards[:MAX_KARTEN], edges, rating, paper


def _project_detail(project_id: str | None) -> tuple[int, dict[str, Any]]:
    if not project_id or not KENNUNG.match(project_id):
        return 400, {"error": "invalid_arguments: project_id"}
    rows = _get("projects", {"select": "id,name,status,created_at,from_idea_id,metadata",
                             "id": f"eq.{project_id}", "limit": "1"})
    if not rows or not isinstance(rows[0], dict):
        return 404, {"error": "projekt_unbekannt"}
    row = rows[0]
    meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    bubble_id = row.get("from_idea_id")
    head = {"project_id": row.get("id"), "name": row.get("name"), "status": row.get("status"),
            "angelegt_am": row.get("created_at"), "bubble_id": bubble_id}
    stand = meta.get("uebergabe")
    checksum = None
    if isinstance(stand, dict):
        if stand.get("version") != 1:
            return 200, {"projekt": head, "quelle": "format_unbekannt", "version": stand.get("version")}
        cards, edges, rating, paper = _from_snapshot(stand)
        source, stand_am, bubble_view = "fester_stand", stand.get("am"), None
        checksum = checksum_state(stand)
    else:
        if not isinstance(bubble_id, str) or not KENNUNG.match(bubble_id):
            return 200, {"projekt": head, "quelle": "bubble_fehlt"}
        try:
            bubble, cards, edges = tore.lade_bubble(bubble_id, get=_get)
        except LookupError:
            return 200, {"projekt": head, "quelle": "bubble_fehlt"}
        cards, edges, rating, paper = _from_live(bubble, cards, edges)
        source, stand_am = "lebend", None
        bubble_view = {"titel": bubble.get("title"), "status": bubble.get("status")}
    notes = [k for k in cards if tore.ist_notiz(k)]
    known = {k.get("id") for k in notes}
    return 200, {
        "projekt": head,
        "quelle": source,
        "stand_am": stand_am,
        "pruefsumme": checksum,
        "bubble": bubble_view,
        "bewertung": rating,
        "white_paper": paper,
        "karten": [{"id": k.get("id"), "titel": _text(k.get("title")), "text": _text(k.get("content")),
                    "gruppe": k.get("gruppe")} for k in notes],
        "kanten": [{"von": e.get("from_node_id"), "nach": e.get("to_node_id"), "art": e.get("edge_type")}
                   for e in edges if e.get("from_node_id") in known and e.get("to_node_id") in known],
        "pruefung": tore.sinnpruefung(cards, edges, rating),
    }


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
        if route == "/api/projekte":
            return _json(200, _projects())
        if route == "/api/projekt":
            ids = query.get("project_id")
            return _json(*_project_detail(ids[0] if ids else None))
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
