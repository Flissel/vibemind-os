"""MCP server for the SWE-Design space: a requirement becomes a design in stages.

OpenFang starts this server over stdio.  It holds the stage machine and the
checks; it never calls a model.  The agent of the space does the thinking and
hands each stage result in through ``design_stufe_abgeben`` (or the brain does
it on the agent's behalf, see ``rueckweg.py``).  A run starts from a sentence or
from a promoted bubble; after the clarification a human releases the run when
questions are open; the finished design goes to the Project Space through the
local coding service (``design_uebergeben``).  State lives in
the existing tables ``swe_design_runs`` (one row per run, stages in
``manifest``) and ``swe_design_artifacts`` (one row per stage result and one
for the finished design).  No local defaults: the Supabase endpoint and the
service-role credential come from the process environment.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, Mapping


SERVER_NAME = "spaces-swedesign"
SERVER_VERSION = "1.1.0"
PROTOCOL_VERSION = "2024-11-05"
REQUEST_TIMEOUT_SECONDS = 15

RUN_FORMAT = "vibemind.entwurfslauf/1"
DESIGN_FORMAT = "vibemind.entwurf/1"

# Stage names shown by the app, in order.  The first and the last need no model.
STAGES = ("anforderung", "klaerung", "requirements", "architektur", "arbeitspakete", "entwurf")
SUBMITTABLE_STAGES = STAGES[1:5]
STAGE_LABELS = {
    "anforderung": "Anforderung aufgenommen",
    "klaerung": "Klärung: Kontext, Zielnutzer, Annahmen",
    "requirements": "Requirements mit Annahmekriterien",
    "architektur": "Architektur: Technik, Bausteine, Daten, Schnittstellen",
    "arbeitspakete": "Arbeitspakete mit Bezug zu den Requirements",
    "entwurf": "Entwurf geprüft und übergabebereit",
}
STATE_OPEN, STATE_RUNNING, STATE_DONE, STATE_CANCELLED = "wartet", "laeuft", "fertig", "abgebrochen"
# Stage and run states are the ones every pipeline space reports to the app.
# "fehlgeschlagen" is reserved: a refused hand-in leaves the stage running.
RUN_STATES = {
    "in_progress": STATE_RUNNING,
    "completed": STATE_DONE,
    "failed": "fehlgeschlagen",
    "cancelled": STATE_CANCELLED,
}

REQUIREMENT_KINDS =("funktional", "nicht_funktional")
PRIORITIES = ("muss", "soll", "kann")
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")
MAX_TEXT = 8000
MAX_ITEMS = 200
# One package becomes one coding order; more than this does not fit the
# coding agent's daily budget (agreed with the Coding space, 2026-11-23).
MAX_PACKAGES = 8

BUBBLE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_-]{0,127}$")
MAX_NOTES = 40
MAX_ANSWER = 2000
# The coding service of the Project Space (spaces/coding/dienst.py): local only.
CODING_URL_DEFAULT = "http://127.0.0.1:8163"
CODING_KEY_HEADER = "X-Coding-Schluessel"

_RUN_ID = {"type": "string", "minLength": 1, "maxLength": 64, "pattern": RUN_ID_PATTERN.pattern}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "design_start",
        "description": (
            "Start a design run from one requirement text or from one promoted bubble (exactly one of "
            "the two). A bubble that already has an open or finished run returns that run."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "anforderung": {"type": "string", "minLength": 10, "maxLength": MAX_TEXT},
                "bubble_id": {"type": "string", "minLength": 1, "maxLength": 128, "pattern": BUBBLE_ID_PATTERN.pattern},
                "titel": {"type": "string", "minLength": 1, "maxLength": 120},
            },
        },
    },
    {
        "name": "design_status",
        "description": "Stages and state of one run; without run_id the most recent run.",
        "inputSchema": {"type": "object", "properties": {"run_id": _RUN_ID}},
    },
    {
        "name": "design_liste",
        "description": "List the most recent design runs.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 50}},
        },
    },
    {
        "name": "design_stufe_lesen",
        "description": "Read the stored result of one finished stage of a run.",
        "inputSchema": {
            "type": "object",
            "properties": {"run_id": _RUN_ID, "stufe": {"type": "string", "enum": list(SUBMITTABLE_STAGES)}},
            "required": ["run_id", "stufe"],
        },
    },
    {
        "name": "design_stufe_abgeben",
        "description": (
            "Hand in the result of the running stage. The server checks it, assigns ids "
            "(REQ-, BST-, AP-), stores it and moves to the next stage. After 'arbeitspakete' "
            "the design is assembled and checked without a model."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": _RUN_ID,
                "stufe": {"type": "string", "enum": list(SUBMITTABLE_STAGES)},
                "ergebnis": {"type": "object"},
            },
            "required": ["run_id", "stufe", "ergebnis"],
        },
    },
    {
        "name": "design_stufe_freigeben",
        "description": (
            "Release a run that waits for a human after a stage (today: the clarification when it left "
            "questions open). Optional answers, one per open question in order; empty means unanswered."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": _RUN_ID,
                "stufe": {"type": "string", "enum": ["klaerung"]},
                "antworten": {"type": "array", "maxItems": MAX_ITEMS,
                              "items": {"type": "string", "maxLength": MAX_ANSWER}},
            },
            "required": ["run_id", "stufe"],
        },
    },
    {
        "name": "design_uebergeben",
        "description": (
            "Hand the finished design to the Project Space: one coding order through the local coding "
            "service, one epic per work package. Only once per run."
        ),
        "inputSchema": {"type": "object", "properties": {"run_id": _RUN_ID}, "required": ["run_id"]},
    },
    {
        "name": "design_abbrechen",
        "description": "Cancel a running design run. Finished stages stay readable.",
        "inputSchema": {"type": "object", "properties": {"run_id": _RUN_ID}, "required": ["run_id"]},
    },
    {
        "name": "design_entwurf_lesen",
        "description": f"Read the finished design of a run (format {DESIGN_FORMAT}).",
        "inputSchema": {"type": "object", "properties": {"run_id": _RUN_ID}, "required": ["run_id"]},
    },
]


class ToolError(Exception):
    """A refusal the caller may read word for word."""


# ----------------------------------------------------------------------
# Supabase (PostgREST)
# ----------------------------------------------------------------------

def _config(env: Mapping[str, str]) -> tuple[str, str]:
    url = (env.get("SUPABASE_URL") or "").strip().rstrip("/")
    key = (env.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    if not url or not key:
        raise ToolError("configuration_error: SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set")
    if not url.startswith(("http://", "https://")):
        raise ToolError("configuration_error: SUPABASE_URL must use http or https")
    return url, key


def _request(
    method: str,
    path: str,
    *,
    params: Mapping[str, str] | None = None,
    body: Any = None,
    prefer: str = "return=representation",
) -> Any:
    url, key = _config(os.environ)
    endpoint = f"{url}/rest/v1/{path.lstrip('/')}"
    if params:
        endpoint = f"{endpoint}?{urllib.parse.urlencode(params)}"
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=data,
        method=method,
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Prefer": prefer,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise ToolError(f"supabase_http_error: status={exc.code}") from exc
    except OSError as exc:
        raise ToolError("supabase_unreachable") from exc
    if not raw.strip():
        return []
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ToolError("supabase_invalid_response") from exc


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load_run(run_id: str) -> dict[str, Any]:
    rows = _request("GET", "swe_design_runs", params={"id": f"eq.{run_id}", "limit": "1"})
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise ToolError(f"lauf_unbekannt: {run_id}")
    run = rows[0]
    manifest = run.get("manifest")
    if not isinstance(manifest, dict) or manifest.get("format") != RUN_FORMAT:
        raise ToolError(f"lauf_unbekannt: {run_id}")
    return run


def _load_artifact(run_id: str, rel_path: str) -> Any:
    rows = _request(
        "GET",
        "swe_design_artifacts",
        params={"run_id": f"eq.{run_id}", "rel_path": f"eq.{rel_path}", "select": "content_json", "limit": "1"},
    )
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        return None
    return rows[0].get("content_json")


def _store_artifact(run_id: str, artifact_type: str, rel_path: str, content: Any, item_count: int) -> None:
    _request(
        "POST",
        "swe_design_artifacts",
        params={"on_conflict": "run_id,rel_path"},
        body={
            "run_id": run_id,
            "artifact_type": artifact_type,
            "name": rel_path.rsplit("/", 1)[-1],
            "rel_path": rel_path,
            "format": "json",
            "content_json": content,
            "item_count": item_count,
        },
        prefer="resolution=merge-duplicates,return=minimal",
    )


# ----------------------------------------------------------------------
# Argument and result checks
# ----------------------------------------------------------------------

def _only(arguments: Mapping[str, Any], allowed: set[str]) -> None:
    unknown = sorted(set(arguments) - allowed)
    if unknown:
        raise ToolError(f"invalid_arguments: unknown field '{unknown[0]}'")


def _run_id(arguments: Mapping[str, Any]) -> str:
    value = arguments.get("run_id")
    if not isinstance(value, str) or not RUN_ID_PATTERN.match(value):
        raise ToolError("invalid_arguments: 'run_id' must match " + RUN_ID_PATTERN.pattern)
    return value


def _bad(path: str, reason: str) -> ToolError:
    return ToolError(f"ergebnis_ungueltig: {path}: {reason}")


def _text(value: Any, path: str, *, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _bad(path, "Text fehlt")
    if len(value) > limit:
        raise _bad(path, f"laenger als {limit} Zeichen")
    return value.strip()


def _texts(value: Any, path: str, *, minimum: int = 0) -> list[str]:
    if value is None and minimum == 0:
        return []
    if not isinstance(value, list) or len(value) > MAX_ITEMS:
        raise _bad(path, "Liste erwartet")
    result = [_text(item, f"{path}[{index}]") for index, item in enumerate(value)]
    if len(result) < minimum:
        raise _bad(path, f"mindestens {minimum} Eintrag")
    return result


def _objects(value: Any, path: str, *, minimum: int = 0) -> list[Mapping[str, Any]]:
    if value is None and minimum == 0:
        return []
    if not isinstance(value, list) or len(value) > MAX_ITEMS or not all(isinstance(i, Mapping) for i in value):
        raise _bad(path, "Liste von Objekten erwartet")
    if len(value) < minimum:
        raise _bad(path, f"mindestens {minimum} Eintrag")
    return value


def _choice(value: Any, path: str, choices: tuple[str, ...]) -> str:
    if value not in choices:
        raise _bad(path, "erlaubt: " + ", ".join(choices))
    return value


def _refs(value: Any, path: str, known: set[str], *, minimum: int = 0) -> list[str]:
    refs = _texts(value, path, minimum=minimum)
    for ref in refs:
        if ref not in known:
            raise _bad(path, f"unbekannter Bezug {ref}")
    return list(dict.fromkeys(refs))


def _check_klaerung(result: Mapping[str, Any]) -> tuple[dict[str, Any], int]:
    clean = {
        "zusammenfassung": _text(result.get("zusammenfassung"), "zusammenfassung"),
        "zielnutzer": _texts(result.get("zielnutzer"), "zielnutzer", minimum=1),
        "annahmen": _texts(result.get("annahmen"), "annahmen"),
        "nicht_ziele": _texts(result.get("nicht_ziele"), "nicht_ziele"),
        "offene_fragen": _texts(result.get("offene_fragen"), "offene_fragen"),
    }
    return clean, len(clean["zielnutzer"])


def _check_requirements(result: Mapping[str, Any]) -> tuple[dict[str, Any], int]:
    items = []
    for index, raw in enumerate(_objects(result.get("anforderungen"), "anforderungen", minimum=1)):
        path = f"anforderungen[{index}]"
        items.append({
            "id": f"REQ-{index + 1:03d}",
            "art": _choice(raw.get("art"), f"{path}.art", REQUIREMENT_KINDS),
            "titel": _text(raw.get("titel"), f"{path}.titel", limit=200),
            "beschreibung": _text(raw.get("beschreibung"), f"{path}.beschreibung"),
            "prioritaet": _choice(raw.get("prioritaet"), f"{path}.prioritaet", PRIORITIES),
            "annahmekriterien": _texts(raw.get("annahmekriterien"), f"{path}.annahmekriterien", minimum=1),
        })
    return {"anforderungen": items}, len(items)


def _check_architektur(result: Mapping[str, Any]) -> tuple[dict[str, Any], int]:
    stack = [
        {
            "bereich": _text(raw.get("bereich"), f"tech_stack[{i}].bereich", limit=200),
            "wahl": _text(raw.get("wahl"), f"tech_stack[{i}].wahl", limit=200),
            "grund": _text(raw.get("grund"), f"tech_stack[{i}].grund"),
        }
        for i, raw in enumerate(_objects(result.get("tech_stack"), "tech_stack", minimum=1))
    ]
    blocks = [
        {
            "id": f"BST-{i + 1:02d}",
            "name": _text(raw.get("name"), f"bausteine[{i}].name", limit=200),
            "aufgabe": _text(raw.get("aufgabe"), f"bausteine[{i}].aufgabe"),
        }
        for i, raw in enumerate(_objects(result.get("bausteine"), "bausteine", minimum=1))
    ]
    model = []
    for i, raw in enumerate(_objects(result.get("datenmodell"), "datenmodell")):
        fields = [
            {
                "name": _text(field.get("name"), f"datenmodell[{i}].felder[{j}].name", limit=200),
                "typ": _text(field.get("typ"), f"datenmodell[{i}].felder[{j}].typ", limit=200),
            }
            for j, field in enumerate(_objects(raw.get("felder"), f"datenmodell[{i}].felder", minimum=1))
        ]
        model.append({"name": _text(raw.get("name"), f"datenmodell[{i}].name", limit=200), "felder": fields})
    interfaces = [
        {
            "name": _text(raw.get("name"), f"schnittstellen[{i}].name", limit=200),
            "art": _text(raw.get("art"), f"schnittstellen[{i}].art", limit=200),
            "beschreibung": _text(raw.get("beschreibung"), f"schnittstellen[{i}].beschreibung"),
        }
        for i, raw in enumerate(_objects(result.get("schnittstellen"), "schnittstellen"))
    ]
    clean = {"tech_stack": stack, "bausteine": blocks, "datenmodell": model, "schnittstellen": interfaces}
    return clean, len(blocks)


def _check_arbeitspakete(
    result: Mapping[str, Any], requirements: list[dict[str, Any]], blocks: list[dict[str, Any]]
) -> tuple[dict[str, Any], int]:
    requirement_ids = {item["id"] for item in requirements}
    block_ids = {item["id"] for item in blocks}
    packages: list[dict[str, Any]] = []
    raw_packages = _objects(result.get("arbeitspakete"), "arbeitspakete", minimum=1)
    if len(raw_packages) > MAX_PACKAGES:
        raise _bad("arbeitspakete", f"hoechstens {MAX_PACKAGES} Pakete, groeber schneiden")
    for index, raw in enumerate(raw_packages):
        path = f"arbeitspakete[{index}]"
        earlier = {package["id"] for package in packages}
        packages.append({
            "id": f"AP-{index + 1:02d}",
            "titel": _text(raw.get("titel"), f"{path}.titel", limit=200),
            "beschreibung": _text(raw.get("beschreibung"), f"{path}.beschreibung"),
            "anforderungen": _refs(raw.get("anforderungen"), f"{path}.anforderungen", requirement_ids, minimum=1),
            "bausteine": _refs(raw.get("bausteine"), f"{path}.bausteine", block_ids),
            # Only earlier packages: the list order is a valid build order.
            "haengt_ab_von": _refs(raw.get("haengt_ab_von"), f"{path}.haengt_ab_von", earlier),
            "annahmekriterien": _texts(raw.get("annahmekriterien"), f"{path}.annahmekriterien", minimum=1),
        })
    covered = {ref for package in packages for ref in package["anforderungen"]}
    missing = [item["id"] for item in requirements if item["prioritaet"] == "muss" and item["id"] not in covered]
    if missing:
        raise _bad("arbeitspakete", "Muss-Anforderung ohne Arbeitspaket: " + ", ".join(missing))
    return {"arbeitspakete": packages}, len(packages)


# ----------------------------------------------------------------------
# Runs
# ----------------------------------------------------------------------

def _slug(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:60] or "entwurf"


def _stage_rel_path(stage: str) -> str:
    return f"stufen/{stage}.json"


def _view(run: Mapping[str, Any]) -> dict[str, Any]:
    """What the app shows for a run: order, state and label of every stage."""
    manifest = run["manifest"]
    return {
        "run_id": run["id"],
        "titel": run.get("project_name"),
        "zustand": RUN_STATES.get(run.get("status"), run.get("status")),
        "aktuelle_stufe": manifest.get("aktuelle_stufe"),
        "stufe_nr": run.get("completed_stages"),
        "stufen_gesamt": len(STAGES),
        "stufen": manifest.get("stufen"),
        "begonnen_am": run.get("created_at"),
        "beendet_am": run.get("completed_at"),
        "anforderung": manifest.get("anforderung"),
        "antworten": manifest.get("antworten") or [],
        "herkunft": manifest.get("herkunft") or {"art": "satz"},
        "wartet_auf_freigabe": manifest.get("wartet_auf_freigabe"),
        "uebergabe": manifest.get("uebergabe"),
    }


def _bubble_requirement(bubble_id: str) -> tuple[str, str, dict[str, Any]]:
    """Requirement text, title and origin from one promoted top-level bubble and its notes."""
    rows = _request(
        "GET",
        "ideas",
        params={"select": "id,title,description,status,promoted_to_project_id", "id": f"eq.{bubble_id}",
                "parent_id": "is.null", "limit": "1"},
    )
    bubble = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None
    if bubble is None or bubble.get("id") != bubble_id:
        raise ToolError("bubble_unbekannt: " + bubble_id)
    if bubble.get("status") != "promoted":
        raise ToolError("bubble_nicht_befoerdert: erst befoerdern, dann entwerfen")
    title = str(bubble.get("title") or "").strip()
    if not title:
        raise ToolError("bubble_ungueltig: Titel fehlt")
    notes = _request(
        "GET",
        "canvas_nodes",
        params={"select": "title,content", "linked_idea_id": f"eq.{bubble_id}", "order": "id.asc",
                "limit": str(MAX_NOTES)},
    )
    note_lines = []
    for note in notes if isinstance(notes, list) else []:
        if not isinstance(note, dict):
            continue
        head, body = str(note.get("title") or "").strip(), str(note.get("content") or "").strip()
        if head or body:
            note_lines.append(f"- {head}: {body}" if head and body else f"- {head or body}")
    lines = [title]
    description = str(bubble.get("description") or "").strip()
    if description:
        lines.append(description)
    if note_lines:
        lines += ["Notizen der Bubble:", *note_lines]
    text = "\n".join(lines)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT].rstrip() + " …"
    if len(text) < 10:
        raise ToolError("bubble_ungueltig: zu wenig Text fuer eine Anforderung")
    origin = {"art": "bubble", "bubble_id": bubble_id, "projekt_id": bubble.get("promoted_to_project_id"),
              "notizen": len(note_lines)}
    return text, title[:120], origin


def _run_for_bubble(bubble_id: str) -> dict[str, Any] | None:
    """The newest run of this bubble that was not cancelled, if any."""
    rows = _request(
        "GET",
        "swe_design_runs",
        params={"manifest->herkunft->>bubble_id": f"eq.{bubble_id}", "status": "neq.cancelled",
                "order": "created_at.desc", "limit": "1"},
    )
    if isinstance(rows, list) and rows and isinstance(rows[0], dict) and isinstance(rows[0].get("manifest"), dict) \
            and rows[0]["manifest"].get("format") == RUN_FORMAT:
        return rows[0]
    return None


def _start(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _only(arguments, {"anforderung", "bubble_id", "titel"})
    if ("anforderung" in arguments) == ("bubble_id" in arguments):
        raise ToolError("invalid_arguments: exactly one of 'anforderung' or 'bubble_id' is required")
    origin: dict[str, Any] = {"art": "satz"}
    if "bubble_id" in arguments:
        bubble_id = arguments["bubble_id"]
        if not isinstance(bubble_id, str) or not BUBBLE_ID_PATTERN.match(bubble_id):
            raise ToolError("invalid_arguments: 'bubble_id' must match " + BUBBLE_ID_PATTERN.pattern)
        existing = _run_for_bubble(bubble_id)
        if existing is not None:
            return {**_view(existing), "schon_vorhanden": True}
        requirement, default_title, origin = _bubble_requirement(bubble_id)
    else:
        requirement = arguments.get("anforderung")
        if not isinstance(requirement, str) or not 10 <= len(requirement.strip()) <= MAX_TEXT:
            raise ToolError(f"invalid_arguments: 'anforderung' must be a text of 10 to {MAX_TEXT} characters")
        requirement = requirement.strip()
        default_title = requirement.splitlines()[0][:80]
    title = arguments.get("titel", default_title)
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120:
        raise ToolError("invalid_arguments: 'titel' must be a text of 1 to 120 characters")
    title = title.strip()
    now = _now()
    stages = [
        {"name": name, "bezeichnung": STAGE_LABELS[name], "zustand": STATE_OPEN, "begonnen_am": None, "beendet_am": None}
        for name in STAGES
    ]
    stages[0].update(zustand=STATE_DONE, begonnen_am=now, beendet_am=now)
    stages[1].update(zustand=STATE_RUNNING, begonnen_am=now)
    run_id = str(uuid.uuid4())
    rows = _request(
        "POST",
        "swe_design_runs",
        body={
            "id": run_id,
            "pipeline_id": run_id,
            "project_name": title,
            "slug": _slug(title),
            "status": "in_progress",
            "total_stages": len(STAGES),
            "completed_stages": 1,
            "manifest": {
                "format": RUN_FORMAT,
                "anforderung": requirement,
                "herkunft": origin,
                "aktuelle_stufe": STAGES[1],
                "wartet_auf_freigabe": None,
                "stufen": stages,
            },
        },
    )
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise ToolError("supabase_invalid_response")
    return _view(rows[0])


def _status(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _only(arguments, {"run_id"})
    if "run_id" in arguments:
        return _view(_load_run(_run_id(arguments)))
    runs = _list({"limit": 1})["laeufe"]
    if not runs:
        raise ToolError("lauf_unbekannt: es gibt noch keinen Lauf")
    return runs[0]


def _list(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _only(arguments, {"limit"})
    limit = arguments.get("limit", 10)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ToolError("invalid_arguments: 'limit' must be an integer from 1 to 50")
    rows = _request(
        "GET",
        "swe_design_runs",
        params={"manifest->>format": f"eq.{RUN_FORMAT}", "order": "created_at.desc", "limit": str(limit)},
    )
    if not isinstance(rows, list):
        raise ToolError("supabase_invalid_response")
    return {"laeufe": [_view(row) for row in rows if isinstance(row, dict) and isinstance(row.get("manifest"), dict)]}


def _stage_argument(arguments: Mapping[str, Any]) -> str:
    stage = arguments.get("stufe")
    if stage not in SUBMITTABLE_STAGES:
        raise ToolError("invalid_arguments: 'stufe' must be one of " + ", ".join(SUBMITTABLE_STAGES))
    return stage


def _read_stage(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _only(arguments, {"run_id", "stufe"})
    run_id, stage = _run_id(arguments), _stage_argument(arguments)
    _load_run(run_id)
    content = _load_artifact(run_id, _stage_rel_path(stage))
    if content is None:
        raise ToolError(f"stufe_nicht_fertig: {stage}")
    return {"run_id": run_id, "stufe": stage, "ergebnis": content}


def _stage_content(run_id: str, stage: str) -> dict[str, Any]:
    content = _load_artifact(run_id, _stage_rel_path(stage))
    if not isinstance(content, dict):
        raise ToolError(f"stufe_nicht_fertig: {stage}")
    return content


def _context_with_answers(context: Mapping[str, Any], answers: Any) -> dict[str, Any]:
    """Answered questions leave ``offene_fragen`` and join ``annahmen`` (format v1 keeps its fields)."""
    context = dict(context)
    answers = answers if isinstance(answers, list) else []
    still_open, settled = [], []
    for index, question in enumerate(context.get("offene_fragen") or []):
        answer = answers[index].strip() if index < len(answers) and isinstance(answers[index], str) else ""
        if answer:
            settled.append(f"Geklärt: {question} – {answer}")
        else:
            still_open.append(question)
    context["annahmen"] = [*(context.get("annahmen") or []), *settled]
    context["offene_fragen"] = still_open
    return context


def _build_design(run: Mapping[str, Any], parts: Mapping[str, dict[str, Any]]) -> dict[str, Any]:
    requirements = parts["requirements"]["anforderungen"]
    context = _context_with_answers(parts["klaerung"], run["manifest"].get("antworten"))
    packages = parts["arbeitspakete"]["arbeitspakete"]
    covered = {ref for package in packages for ref in package["anforderungen"]}
    used_blocks = {ref for package in packages for ref in package["bausteine"]}
    return {
        "format": DESIGN_FORMAT,
        "run_id": run["id"],
        "titel": run.get("project_name"),
        "aufgabe": run["manifest"].get("anforderung"),
        "erstellt_am": _now(),
        "kontext": context,
        "anforderungen": requirements,
        # Flat list for consumers that only need "what must be true at the end".
        "annahmekriterien": [
            {"id": f"AK-{number:03d}", "anforderung": requirement_id, "text": text}
            for number, (requirement_id, text) in enumerate(
                ((item["id"], text) for item in requirements for text in item["annahmekriterien"]), start=1
            )
        ],
        "architektur": parts["architektur"],
        "arbeitspakete": packages,
        "pruefung": {
            "muss_gedeckt": True,
            "anforderungen_ohne_paket": [item["id"] for item in requirements if item["id"] not in covered],
            "bausteine_ohne_paket": [
                item["id"] for item in parts["architektur"]["bausteine"] if item["id"] not in used_blocks
            ],
            "offene_fragen": len(context["offene_fragen"]),
        },
    }


def _submit_stage(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _only(arguments, {"run_id", "stufe", "ergebnis"})
    run_id, stage = _run_id(arguments), _stage_argument(arguments)
    result = arguments.get("ergebnis")
    if not isinstance(result, Mapping):
        raise ToolError("invalid_arguments: 'ergebnis' must be an object")
    run = _load_run(run_id)
    manifest = dict(run["manifest"])
    if run.get("status") != "in_progress":
        raise ToolError(f"lauf_beendet: {RUN_STATES.get(run.get('status'), run.get('status'))}")
    current = manifest.get("aktuelle_stufe")
    if manifest.get("wartet_auf_freigabe"):
        raise ToolError(f"wartet_auf_freigabe: {manifest['wartet_auf_freigabe']}")
    if stage != current:
        raise ToolError(f"falsche_stufe: erwartet {current}")

    parts: dict[str, dict[str, Any]] = {}
    if stage == "klaerung":
        clean, count = _check_klaerung(result)
    elif stage == "requirements":
        clean, count = _check_requirements(result)
    elif stage == "architektur":
        clean, count = _check_architektur(result)
    else:
        for earlier in SUBMITTABLE_STAGES[:3]:
            parts[earlier] = _stage_content(run_id, earlier)
        clean, count = _check_arbeitspakete(
            result, parts["requirements"]["anforderungen"], parts["architektur"]["bausteine"]
        )
    _store_artifact(run_id, f"stufe_{stage}", _stage_rel_path(stage), clean, count)

    now = _now()
    stages = [dict(entry) for entry in manifest.get("stufen") or []]
    by_name = {entry.get("name"): entry for entry in stages}
    by_name[stage].update(zustand=STATE_DONE, beendet_am=now)
    patch: dict[str, Any] = {}
    if stage == SUBMITTABLE_STAGES[-1]:
        # The last stage needs no model: assemble, check, store.
        parts[stage] = clean
        design = _build_design(run, parts)
        _store_artifact(run_id, "entwurf", "entwurf.json", design, len(design["arbeitspakete"]))
        by_name["entwurf"].update(zustand=STATE_DONE, begonnen_am=now, beendet_am=now)
        manifest["aktuelle_stufe"] = None
        patch = {"status": "completed", "completed_stages": len(STAGES), "completed_at": now}
    else:
        following = STAGES[STAGES.index(stage) + 1]
        manifest["aktuelle_stufe"] = following
        patch = {"completed_stages": STAGES.index(following)}
        if stage == "klaerung" and clean["offene_fragen"]:
            # Open questions go to a human first; the next stage starts on release.
            manifest["wartet_auf_freigabe"] = stage
        else:
            by_name[following].update(zustand=STATE_RUNNING, begonnen_am=now)
    manifest["stufen"] = stages
    patch["manifest"] = manifest
    rows = _request("PATCH", "swe_design_runs", params={"id": f"eq.{run_id}"}, body=patch)
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise ToolError("supabase_invalid_response")
    return {**_view(rows[0]), "abgegeben": {"stufe": stage, "ergebnis": clean}}


def _release(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _only(arguments, {"run_id", "stufe", "antworten"})
    run_id = _run_id(arguments)
    stage = arguments.get("stufe")
    if stage != "klaerung":
        raise ToolError("invalid_arguments: 'stufe' must be klaerung")
    answers = arguments.get("antworten", [])
    if not isinstance(answers, list) or len(answers) > MAX_ITEMS or not all(
        isinstance(answer, str) and len(answer) <= MAX_ANSWER for answer in answers
    ):
        raise ToolError(f"invalid_arguments: 'antworten' must be a list of texts up to {MAX_ANSWER} characters")
    run = _load_run(run_id)
    if run.get("status") != "in_progress":
        raise ToolError(f"lauf_beendet: {RUN_STATES.get(run.get('status'), run.get('status'))}")
    manifest = dict(run["manifest"])
    if manifest.get("wartet_auf_freigabe") != stage:
        raise ToolError(f"keine_freigabe_offen: {stage}")
    now = _now()
    stages = [dict(entry) for entry in manifest.get("stufen") or []]
    for entry in stages:
        if entry.get("name") == manifest.get("aktuelle_stufe"):
            entry.update(zustand=STATE_RUNNING, begonnen_am=now)
    manifest.update(stufen=stages, wartet_auf_freigabe=None,
                    antworten=[answer.strip() for answer in answers], freigegeben_am=now)
    rows = _request("PATCH", "swe_design_runs", params={"id": f"eq.{run_id}"}, body={"manifest": manifest})
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise ToolError("supabase_invalid_response")
    return _view(rows[0])


def _coding_order(design: Mapping[str, Any]) -> dict[str, Any]:
    """POST the design to the local coding service; the key never leaves this process."""
    base = (os.environ.get("CODING_DIENST_URL") or CODING_URL_DEFAULT).strip().rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ToolError("configuration_error: CODING_DIENST_URL must be a local http address")
    key = (os.environ.get("CODING_DIENST_SCHLUESSEL") or "").strip()
    if not key:
        raise ToolError("uebergabe_aus: CODING_DIENST_SCHLUESSEL is not set")
    body = json.dumps({"entwurf": design, "titel": design.get("titel")}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{base}/api/auftrag", data=body, method="POST",
        headers={"Content-Type": "application/json", CODING_KEY_HEADER: key},
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            answer = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            reason = json.loads(exc.read().decode("utf-8")).get("error")
        except (ValueError, AttributeError, OSError):
            reason = None
        suffix = f" {str(reason)[:200]}" if reason else ""
        raise ToolError(f"uebergabe_abgelehnt: status={exc.code}{suffix}") from exc
    except (OSError, ValueError) as exc:
        raise ToolError("coding_dienst_nicht_erreichbar") from exc
    order = answer.get("auftrag") if isinstance(answer, dict) else None
    if not isinstance(order, str) or not order:
        raise ToolError("coding_dienst_antwort_ungueltig")
    return answer


def _handover(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _only(arguments, {"run_id"})
    run_id = _run_id(arguments)
    run = _load_run(run_id)
    manifest = dict(run["manifest"])
    if manifest.get("uebergabe"):
        raise ToolError(f"schon_uebergeben: {manifest['uebergabe'].get('auftrag')}")
    design = _load_artifact(run_id, "entwurf.json")
    if run.get("status") != "completed" or not isinstance(design, dict):
        raise ToolError(f"entwurf_nicht_fertig: aktuelle Stufe {manifest.get('aktuelle_stufe')}")
    answer = _coding_order(design)
    manifest["uebergabe"] = {
        "auftrag": answer["auftrag"],
        "am": _now(),
        "pakete": len(design.get("arbeitspakete") or []),
        "angestossen": answer.get("angestossen") is True,
    }
    rows = _request("PATCH", "swe_design_runs", params={"id": f"eq.{run_id}"}, body={"manifest": manifest})
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        # The order exists; say so instead of inviting a second hand-over.
        raise ToolError(f"uebergeben_aber_nicht_vermerkt: {answer['auftrag']}")
    return _view(rows[0])


def _cancel(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _only(arguments, {"run_id"})
    run_id = _run_id(arguments)
    run = _load_run(run_id)
    if run.get("status") != "in_progress":
        raise ToolError(f"lauf_beendet: {RUN_STATES.get(run.get('status'), run.get('status'))}")
    now = _now()
    manifest = dict(run["manifest"])
    stages = [dict(entry) for entry in manifest.get("stufen") or []]
    for entry in stages:
        if entry.get("zustand") != STATE_DONE:
            entry["zustand"] = STATE_CANCELLED
            if entry.get("begonnen_am"):
                entry["beendet_am"] = now
    manifest["stufen"] = stages
    manifest["aktuelle_stufe"] = None
    manifest["wartet_auf_freigabe"] = None
    rows = _request(
        "PATCH",
        "swe_design_runs",
        params={"id": f"eq.{run_id}"},
        body={"status": "cancelled", "completed_at": now, "manifest": manifest},
    )
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise ToolError("supabase_invalid_response")
    return _view(rows[0])


def _read_design(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _only(arguments, {"run_id"})
    run_id = _run_id(arguments)
    run = _load_run(run_id)
    design = _load_artifact(run_id, "entwurf.json")
    if run.get("status") != "completed" or not isinstance(design, dict):
        raise ToolError(f"entwurf_nicht_fertig: aktuelle Stufe {run['manifest'].get('aktuelle_stufe')}")
    return design


_DISPATCH = {
    "design_start": _start,
    "design_status": _status,
    "design_liste": _list,
    "design_stufe_lesen": _read_stage,
    "design_stufe_abgeben": _submit_stage,
    "design_stufe_freigeben": _release,
    "design_uebergeben": _handover,
    "design_abbrechen": _cancel,
    "design_entwurf_lesen": _read_design,
}


def call_tool(name: str, arguments: Mapping[str, Any]) -> Any:
    """Call one explicit design operation; no arbitrary table access."""
    handler = _DISPATCH.get(name)
    if handler is None:
        raise ToolError(f"unknown_tool: {name}")
    return handler(arguments)


# ----------------------------------------------------------------------
# MCP over stdio
# ----------------------------------------------------------------------

def _tool_result(payload: Any, *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, sort_keys=True)}],
        "isError": is_error,
    }


def handle_message(message: Mapping[str, Any]) -> dict[str, Any] | None:
    """Handle the supported JSON-RPC MCP methods without writing to stdout."""
    request_id = message.get("id")
    method = message.get("method")
    if method == "notifications/initialized":
        return None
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
        params = message.get("params")
        name = params.get("name") if isinstance(params, Mapping) else None
        arguments = params.get("arguments", {}) if isinstance(params, Mapping) else None
        if not isinstance(name, str) or not isinstance(arguments, Mapping):
            payload = _tool_result({"error": "invalid_arguments: name and arguments are required"}, is_error=True)
            return {"jsonrpc": "2.0", "id": request_id, "result": payload}
        try:
            return {"jsonrpc": "2.0", "id": request_id, "result": _tool_result(call_tool(name, arguments))}
        except ToolError as exc:
            return {"jsonrpc": "2.0", "id": request_id, "result": _tool_result({"error": str(exc)}, is_error=True)}
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": "method not found"}}


def main() -> int:
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
            if not isinstance(message, Mapping):
                raise ValueError("request must be an object")
            response = handle_message(message)
        except (ValueError, json.JSONDecodeError):
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
