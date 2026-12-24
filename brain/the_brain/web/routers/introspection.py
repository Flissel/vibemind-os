"""
Introspection Router -- FastAPI endpoints for brain self-monitoring (Default Mode Network).

Extracted from the old brain_dashboard_server.py (~30+ routes).  Covers:
  - Brain state / gates / activation / strategies
  - Emotional / homeostatic / memory state (graceful fallback)
  - Cognitive loop / agent loop state (graceful fallback)
  - Health sub-endpoints (components, dependencies, readiness, liveness)
  - Frequency controller
  - Monitoring / observability (metrics, audit trail, loop traces, error rates, heatmap)
  - Goals / evolution / CTM / cognitive status
  - Causal / meta / federated subsystems
  - LLM stats
  - Heartbeat / consciousness / neuromodulation proxies
  - Conversation monitoring / simulation
  - Advanced learning health
  - Sensory extract / predict path

All state lives on ``request.app.state.<module>`` attributes.
Every route gracefully handles ``module is None`` (testing mode) —
no HTTP proxying to localhost:5003.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

from core.openfang_agent_manifest import extract_mcp_servers, load_mcp_servers

logger = logging.getLogger(__name__)
router = APIRouter()

_OPENFANG_AGENTS_DIR = "C:/Users/User/Desktop/Vibemind_V1/vibemind-os/openfang/agents"


def _load_openfang_agents(agents_dir: str | None = None) -> list[dict[str, object]]:
    """Load static OpenFang agent inventory records from agent manifests."""
    agent_dir = agents_dir or _OPENFANG_AGENTS_DIR
    if not os.path.isdir(agent_dir):
        return []

    agents: list[dict[str, object]] = []
    for sub in sorted(os.listdir(agent_dir)):
        toml_path = os.path.join(agent_dir, sub, "agent.toml")
        if not os.path.isfile(toml_path):
            continue
        try:
            with open(toml_path, "rb") as handle:
                manifest = tomllib.load(handle)
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            continue

        tags = manifest.get("tags", [])
        tags = tags if isinstance(tags, list) else []
        string_tags = [tag for tag in tags if isinstance(tag, str)]
        name = manifest.get("name")
        description = manifest.get("description")
        model = manifest.get("model")
        if isinstance(model, dict):
            model = model.get("model")
        spaces_in_tags = [tag for tag in string_tags if tag.startswith("space:")]
        agents.append({
            "name": name if isinstance(name, str) else sub,
            "description": description if isinstance(description, str) else "",
            "tags": string_tags,
            "spaces": [space.replace("space:", "") for space in spaces_in_tags],
            "mcp_servers": extract_mcp_servers(manifest),
            "model": model if isinstance(model, str) else "",
        })
    return agents


def _trace_lite(pe, trace_id: str, intent: str, routed_via: str, final_text: str = "") -> None:
    """E2E-Trace (2026-06-09): plan-lose Zweige (meta/easy/som/som-team/no-plan) in
    den Trace schreiben, damit GET /api/trace/{id} JEDE Anfrage zeigt — nicht nur
    die mit PlanExecutor-Plan. Best-effort, nie blockierend/500."""
    try:
        rec = getattr(pe, "recorder", None)
        if rec is not None:
            rec.record_lite(trace_id, intent, routed_via, final_text)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[trace] record_lite skipped: {e}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def convert_numpy(obj: Any) -> Any:
    """Convert NumPy types to native Python types for JSON serialisation."""
    try:
        import numpy as np
    except ImportError:
        return obj

    if isinstance(obj, np.ndarray):
        return obj.tolist()
    elif isinstance(obj, (np.integer,)):
        return int(obj)
    elif isinstance(obj, (np.floating,)):
        return float(obj)
    elif isinstance(obj, (np.bool_,)):
        return bool(obj)
    elif isinstance(obj, dict):
        return {k: convert_numpy(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [convert_numpy(i) for i in obj]
    return obj



# ===================================================================
# Group 1 — Brain State  (meta_router, brain_monitor, strategy_lib)
# ===================================================================

@router.get("/api/brain/state")
async def brain_state(request: Request):
    """Current brain routing state."""
    mr = request.app.state.meta_router
    if mr is None:
        return JSONResponse({
            "state": None,
            "message": "meta_router not initialized",
            "timestamp": time.time(),
        })
    try:
        state = mr.get_state()
        return JSONResponse({
            "state": convert_numpy(state),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "state": None,
            "error": str(exc),
            "timestamp": time.time(),
        })


@router.get("/api/brain/gates")
async def brain_gates(request: Request):
    """Current gate values from BrainActivityMonitor."""
    bm = request.app.state.brain_monitor
    if bm is None:
        return JSONResponse({
            "gates": None,
            "message": "brain_monitor not initialized",
            "timestamp": time.time(),
        })
    try:
        gates = bm.get_gates()
        return JSONResponse({
            "gates": convert_numpy(gates),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "gates": None,
            "error": str(exc),
            "timestamp": time.time(),
        })


@router.get("/api/brain/activation")
async def brain_activation(request: Request):
    """Activation map from BrainActivityMonitor."""
    bm = request.app.state.brain_monitor
    if bm is None:
        return JSONResponse({
            "activation": None,
            "message": "brain_monitor not initialized",
            "timestamp": time.time(),
        })
    try:
        activation = bm.get_activation()
        return JSONResponse({
            "activation": convert_numpy(activation),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "activation": None,
            "error": str(exc),
            "timestamp": time.time(),
        })


@router.get("/api/brain/strategies")
async def brain_strategies(request: Request):
    """Available strategies from StrategyLibrary."""
    sl = request.app.state.strategy_lib
    if sl is None:
        return JSONResponse({
            "strategies": None,
            "message": "strategy_lib not initialized",
            "timestamp": time.time(),
        })
    try:
        strategies = sl.list_strategies()
        return JSONResponse({
            "strategies": convert_numpy(strategies),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "strategies": None,
            "error": str(exc),
            "timestamp": time.time(),
        })


@router.get("/api/brain/interventions")
async def brain_interventions(request: Request):
    """Recent interventions from LiveBrainMonitor."""
    lm = request.app.state.live_monitor
    if lm is None:
        return JSONResponse({
            "interventions": [],
            "message": "live_monitor not initialized",
            "timestamp": time.time(),
        })
    try:
        interventions = lm.get_interventions()
        return JSONResponse({
            "interventions": convert_numpy(interventions),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "interventions": [],
            "error": str(exc),
            "timestamp": time.time(),
        })


# ===================================================================
# Group 2 — Proxy-replacement routes (graceful fallbacks)
# ===================================================================

@router.get("/api/brain/cognitive_loop")
async def cognitive_loop(request: Request):
    """Cognitive loop state — graceful fallback when unified brain is not wired."""
    return JSONResponse({
        "enabled": False,
        "state": None,
        "message": "cognitive loop not connected to unified brain",
        "timestamp": time.time(),
    })


@router.get("/api/brain/agent_loop_state")
async def agent_loop_state(request: Request):
    """Agent loop state — reads live AgentLoop if wired, else graceful fallback."""
    al = getattr(request.app.state, "agent_loop", None)
    if al is None:
        return JSONResponse({
            "enabled": False,
            "state": None,
            "message": "agent loop not connected to unified brain",
            "timestamp": time.time(),
        })
    try:
        get_state = getattr(al, "get_state", None) or getattr(al, "state", None)
        if callable(get_state):
            state_snapshot = get_state()
        else:
            state_snapshot = {
                "state": getattr(al, "_state", None) or str(getattr(al, "state", "unknown")),
                "tick_count": getattr(al, "_tick_count", None),
                "has_radial": getattr(al, "radial_network", None) is not None,
                "has_seed_encoder": getattr(al, "seed_encoder", None) is not None,
                "has_experience_buffer": getattr(al, "experience_buffer", None) is not None,
            }
        return JSONResponse({
            "enabled": True,
            "state": convert_numpy(state_snapshot),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "enabled": True,
            "state": None,
            "error": str(exc),
            "timestamp": time.time(),
        })


@router.post("/api/brain/agent_loop/submit")
async def agent_loop_submit(request: Request):
    """Submit task to agent loop — 503 until unified brain is wired."""
    return JSONResponse(
        {"error": "agent loop not initialized", "timestamp": time.time()},
        status_code=503,
    )


@router.get("/api/brain/emotional_state")
async def emotional_state(request: Request):
    """Emotional state — graceful fallback."""
    return JSONResponse({
        "enabled": False,
        "state": None,
        "message": "emotional state not connected to unified brain",
        "timestamp": time.time(),
    })


@router.get("/api/brain/homeostatic_state")
async def homeostatic_state(request: Request):
    """Homeostatic state — graceful fallback."""
    return JSONResponse({
        "enabled": False,
        "state": None,
        "message": "homeostatic state not connected to unified brain",
        "timestamp": time.time(),
    })


@router.get("/api/brain/memory_state")
async def memory_state(request: Request):
    """Memory state — graceful fallback."""
    return JSONResponse({
        "enabled": False,
        "state": None,
        "message": "memory state not connected to unified brain",
        "timestamp": time.time(),
    })


@router.get("/api/brain/heartbeat_status")
async def heartbeat_status(request: Request):
    """Heartbeat status — graceful fallback."""
    return JSONResponse({
        "active": False,
        "message": "heartbeat not connected to unified brain",
        "timestamp": time.time(),
    })


@router.post("/api/brain/sensory_extract")
async def sensory_extract(request: Request):
    """Sensory extract — graceful fallback."""
    return JSONResponse({
        "enabled": False,
        "message": "sensory extract not connected to unified brain",
        "timestamp": time.time(),
    })


@router.get("/api/brain/goal_graph_state")
async def goal_graph_state(request: Request):
    """Goal graph state — graceful fallback."""
    return JSONResponse({
        "enabled": False,
        "state": None,
        "message": "goal graph not connected to unified brain",
        "timestamp": time.time(),
    })


@router.get("/api/brain/neuromodulation_state")
async def neuromodulation_state(request: Request):
    """Neuromodulation state — graceful fallback."""
    return JSONResponse({
        "enabled": False,
        "state": None,
        "message": "neuromodulation not connected to unified brain",
        "timestamp": time.time(),
    })


@router.get("/api/brain/consciousness_state")
async def consciousness_state(request: Request):
    """Consciousness state — graceful fallback."""
    return JSONResponse({
        "enabled": False,
        "state": None,
        "message": "consciousness module not connected to unified brain",
        "timestamp": time.time(),
    })


# ===================================================================
# Group 3 — Monitoring & Observability
# ===================================================================

@router.get("/api/brain/metrics")
async def brain_metrics(request: Request):
    """Prometheus-style metrics — returns plain text."""
    return PlainTextResponse(
        "# Metrics unavailable — unified brain not connected\n",
        media_type="text/plain",
    )


@router.get("/api/brain/metrics_json")
async def brain_metrics_json(request: Request):
    """JSON metrics — graceful fallback."""
    return JSONResponse({
        "error": "metrics unavailable",
        "timestamp": time.time(),
    })


@router.get("/api/brain/audit_trail")
async def audit_trail(request: Request):
    """Recent audit trail entries."""
    return JSONResponse({
        "recent": [],
        "stats": {},
        "timestamp": time.time(),
    })


@router.get("/api/brain/loop_traces")
async def loop_traces(request: Request):
    """Cognitive loop traces."""
    return JSONResponse({
        "recent_traces": [],
        "phase_stats": {},
        "total_traces": 0,
        "timestamp": time.time(),
    })


@router.get("/api/brain/error_rates")
async def error_rates(request: Request):
    """Error rates by component."""
    return JSONResponse({
        "error_rates": {},
        "recent_errors": [],
        "timestamp": time.time(),
    })


@router.get("/api/brain/heatmap")
async def heatmap(request: Request):
    """Modality activation heatmap data."""
    return JSONResponse({
        "heatmap": {
            "modalities": [],
            "matrix": [],
        },
        "modality_averages": {},
        "timestamp": time.time(),
    })


# ===================================================================
# Group 4 — Frequency Controller
# ===================================================================

@router.get("/api/brain/frequency")
async def brain_frequency(request: Request):
    """Current brain frequency state."""
    fc = request.app.state.frequency_controller
    if fc is None:
        return JSONResponse({
            "frequency": None,
            "message": "frequency_controller not initialized",
            "timestamp": time.time(),
        })
    try:
        state = fc.get_state()
        return JSONResponse({
            "frequency": convert_numpy(state),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "frequency": None,
            "error": str(exc),
            "timestamp": time.time(),
        })


@router.post("/api/brain/frequency/set")
async def brain_frequency_set(request: Request):
    """Set brain frequency parameters."""
    fc = request.app.state.frequency_controller
    if fc is None:
        return JSONResponse({
            "ok": False,
            "message": "frequency_controller not initialized",
            "timestamp": time.time(),
        })
    try:
        body = await request.json()
        # Whitelist accepted keys to avoid parameter injection
        allowed = {"mode", "band", "target_hz", "ramp_time", "activation", "suppress_others"}
        filtered = {k: v for k, v in body.items() if k in allowed}
        result = fc.set_frequency(**filtered)
        return JSONResponse({
            "ok": True,
            "result": convert_numpy(result),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "ok": False,
            "error": str(exc),
            "timestamp": time.time(),
        })


@router.get("/api/brain/frequency/bands")
async def brain_frequency_bands(request: Request):
    """Available frequency bands."""
    fc = request.app.state.frequency_controller
    if fc is None:
        return JSONResponse({
            "bands": None,
            "message": "frequency_controller not initialized",
            "timestamp": time.time(),
        })
    try:
        bands = fc.get_bands()
        return JSONResponse({
            "bands": convert_numpy(bands),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "bands": None,
            "error": str(exc),
            "timestamp": time.time(),
        })


@router.get("/api/brain/frequency/markers")
async def brain_frequency_markers(request: Request):
    """Frequency event markers."""
    fc = request.app.state.frequency_controller
    if fc is None:
        return JSONResponse({
            "markers": None,
            "message": "frequency_controller not initialized",
            "timestamp": time.time(),
        })
    try:
        markers = fc.get_markers()
        return JSONResponse({
            "markers": convert_numpy(markers),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "markers": None,
            "error": str(exc),
            "timestamp": time.time(),
        })


# ===================================================================
# Group 5 — Health (system-level)
# ===================================================================

@router.get("/api/health/space-registry")
def space_registry_health():
    """Canonical space/event/executor catalog consistency (no live fallback)."""
    import yaml

    from core.space_contract import registry_health

    capabilities_path = Path(__file__).resolve().parents[2] / "data" / "capabilities.yaml"
    capabilities = yaml.safe_load(capabilities_path.read_text(encoding="utf-8")) or []
    return JSONResponse(registry_health(capabilities=capabilities))

@router.get("/api/health/components")
async def health_components(request: Request):
    """Health of individual brain components."""
    state = request.app.state
    components = {
        "meta_router": state.meta_router is not None,
        "brain_monitor": state.brain_monitor is not None,
        "strategy_lib": state.strategy_lib is not None,
        "live_monitor": state.live_monitor is not None,
        "path_planner": state.path_planner is not None,
        "llm_router": state.llm_router is not None,
        "frequency_controller": state.frequency_controller is not None,
        "oscillator": state.oscillator is not None,
        "checkpoint_manager": state.checkpoint_manager is not None,
        "swarm_orchestrator": state.swarm_orchestrator is not None,
    }
    total = len(components)
    healthy = sum(1 for v in components.values() if v)
    return JSONResponse({
        "components": components,
        "healthy": healthy,
        "total": total,
        "status": "healthy" if healthy == total else ("degraded" if healthy > 0 else "not_initialized"),
        "timestamp": time.time(),
    })


@router.get("/api/health/dependencies")
async def health_dependencies(request: Request):
    """External dependency health."""
    return JSONResponse({
        "dependencies": {
            "unified_brain": False,
            "memory_api": False,
            "llm_service": False,
        },
        "message": "dependency checks not yet wired",
        "timestamp": time.time(),
    })


@router.get("/api/health/readiness")
async def health_readiness(request: Request):
    """Kubernetes-style readiness probe."""
    return JSONResponse({
        "ready": True,
        "timestamp": time.time(),
    })


@router.get("/api/health/liveness")
async def health_liveness(request: Request):
    """Kubernetes-style liveness probe."""
    return JSONResponse({
        "alive": True,
        "timestamp": time.time(),
    })


# ===================================================================
# Group 6 — LLM Stats
# ===================================================================

@router.get("/api/llm/probe")
async def llm_probe(request: Request):
    """Diagnostic probe: is MicroAgentPool wired + can it call LLM?"""
    state = request.app.state
    pool = getattr(state, "micro_agent_pool", None)
    init_error = getattr(state, "micro_agent_pool_error", None)
    bc = getattr(state, "brain_chat", None)
    bc_pool = getattr(bc, "_micro_agent_pool", None) if bc else None

    result = {
        "state_pool_present": pool is not None,
        "brain_chat_pool_present": bc_pool is not None,
        "pool_same_instance": (pool is bc_pool) if (pool and bc_pool) else False,
        "init_error": init_error,
    }
    if pool is not None:
        result["pool_router_present"] = pool._router is not None
        result["pool_agents"] = list(pool._agents.keys()) if hasattr(pool, "_agents") else []
        result["pool_total_runs"] = getattr(pool, "_total_runs", None)
        result["pool_total_failures"] = getattr(pool, "_total_failures", None)
        # Try a live call with the responder
        try:
            txt = pool._call_agent("responder", "Say the word PONG and nothing else.")
            result["live_responder_call"] = txt[:200] if txt else None
            result["live_ok"] = bool(txt)
        except Exception as exc:
            result["live_responder_call"] = None
            result["live_ok"] = False
            result["live_error"] = str(exc)
    return JSONResponse(result)


@router.get("/api/llm/stats")
async def llm_stats(request: Request):
    """LLM routing statistics."""
    lr = request.app.state.llm_router
    if lr is None:
        return JSONResponse(
            {"error": "llm_router not initialized", "timestamp": time.time()},
            status_code=503,
        )
    try:
        stats = lr.get_statistics()
        # Phase 11.T.5 — surface concurrency state alongside call counts.
        try:
            from core.multi_llm_router import get_llm_concurrency_stats
            stats["concurrency"] = get_llm_concurrency_stats()
        except Exception:
            pass
        return JSONResponse({
            "stats": convert_numpy(stats),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "stats": None,
            "error": str(exc),
            "timestamp": time.time(),
        })


# ===================================================================
# Group 6b — Knowledge Graph (Qdrant-backed unified KG)
# ===================================================================

@router.get("/api/kg/stats")
async def kg_stats(request: Request):
    """Stats about the unified knowledge graph."""
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse(
            {"error": "qdrant_kg not initialized", "timestamp": time.time()},
            status_code=503,
        )
    try:
        from core.qdrant_kg import COLLECTIONS
        per_coll: Dict[str, Any] = {}
        total = 0
        for logical, name in COLLECTIONS.items():
            try:
                info = kg.client.get_collection(name)
                per_coll[logical] = {
                    "qdrant_name": name,
                    "points_count": info.points_count,
                }
                total += info.points_count
            except Exception as e:
                per_coll[logical] = {
                    "qdrant_name": name,
                    "points_count": 0,
                    "error": str(e),
                }
        return JSONResponse({
            "collections": per_coll,
            "total_points": total,
            "stats": convert_numpy(dict(kg.stats)),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "error": str(exc), "timestamp": time.time(),
        }, status_code=500)


@router.get("/api/kg/search")
async def kg_search(
    request: Request, q: str, node_type: str = "", collection: str = "",
    limit: int = 10, threshold: float = 0.0,
):
    """Semantic kNN search across cognitive collections.

    Query params:
        q: text query (multilingual via Qwen)
        node_type: optional filter (thought/response/bubble/idea/space/event/snapshot)
        collection: optional logical collection name
            (episodic|semantic|procedural|state|artifacts). If empty,
            searches all cognitive collections and merges by score.
        limit: max hits
        threshold: min cosine score
    """
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse(
            {"error": "qdrant_kg not initialized", "timestamp": time.time()},
            status_code=503,
        )
    try:
        from core.qdrant_kg import erlaubte_sammlung, erlaubte_sammlung_fuer_node_type
        nt = node_type or None
        coll = collection or None
        # Positivliste wie in QdrantKG.search(): ein nicht erlaubter Name ergibt die
        # Antwort "keine Treffer" (gleiche Form), ohne dass gesucht wird.
        if ((coll is not None and erlaubte_sammlung(coll) is None)
                or (nt is not None and erlaubte_sammlung_fuer_node_type(nt) is None)):
            hits = []
        else:
            # Phase 11.U.B — kg.search hits a sync embedder + sync Qdrant client.
            # Run in a thread so the FastAPI event loop stays responsive.
            hits = await asyncio.to_thread(
                kg.search, q, node_type=nt, collection=coll,
                limit=int(limit), score_threshold=float(threshold),
            )
        return JSONResponse({
            "query": q, "node_type": nt, "collection": coll,
            "count": len(hits),
            "hits": convert_numpy(hits), "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "error": str(exc), "timestamp": time.time(),
        }, status_code=500)


@router.get("/api/kg/route")
async def kg_route(
    request: Request, q: str, limit: int = 3, threshold: float = 0.3,
):
    """Replace space_routing_head.pt / event_routing_head.pt with graph
    kNN search.

    Returns top-k spaces AND top-k events with scores. Brain can blend
    these into its Thalamus routing priors. Every successful route can
    later bump activation_strength on the chosen space/event point,
    yielding usage-weighted routing without gradient descent.
    """
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse(
            {"error": "qdrant_kg not initialized", "timestamp": time.time()},
            status_code=503,
        )
    try:
        # Phase 11.U.B — both kg.search calls offloaded to threads. They run
        # in parallel via asyncio.gather to keep total latency unchanged.
        spaces, events = await asyncio.gather(
            asyncio.to_thread(
                kg.search, q, node_type="space", limit=int(limit),
                score_threshold=float(threshold),
            ),
            asyncio.to_thread(
                kg.search, q, node_type="event", limit=int(limit),
                score_threshold=float(threshold),
            ),
        )
        # Normalize: show only id, score, title for a clean routing payload
        def _trim(hits, id_key):
            return [{
                "id": h["payload"].get(id_key) or h["id"],
                "score": h["score"],
                "title": h["payload"].get("title", ""),
                "target_space": h["payload"].get("target_space"),
            } for h in hits]
        return JSONResponse({
            "query": q,
            "spaces": _trim(spaces, "space_id"),
            "events": _trim(events, "event_id"),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "error": str(exc), "timestamp": time.time(),
        }, status_code=500)


@router.post("/api/kg/confirm_route")
async def kg_confirm_route(request: Request):
    """Bump activation_strength on a chosen space/event after a route
    actually worked. Body: {"kind": "space|event", "id": "<external_id>",
    "delta": 1.0}. No gradient descent — just usage-weighted priors that
    rise over time and make future kNN searches gravitate toward
    historically successful choices.
    """
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse(
            {"error": "qdrant_kg not initialized"}, status_code=503,
        )
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    kind = body.get("kind") or ""
    ext_id = body.get("id") or ""
    delta = float(body.get("delta", 1.0))
    if kind not in ("space", "event") or not ext_id:
        return JSONResponse({
            "error": "need kind=space|event and id",
        }, status_code=400)
    try:
        import hashlib, uuid as _uuid
        # Spaces + events both live in the procedural collection.
        coll_name = kg.collection_for(kind)
        pid = str(_uuid.UUID(
            hashlib.sha256(ext_id.encode("utf-8")).hexdigest()[:32]
        ))
        rec = kg.client.retrieve(
            collection_name=coll_name, ids=[pid], with_payload=True,
        )
        if not rec:
            return JSONResponse({
                "error": f"no point for {kind}:{ext_id} in {coll_name}",
            }, status_code=404)
        payload = rec[0].payload or {}
        current = float(payload.get("activation_strength", 0.0) or 0.0)
        new_val = current + delta
        kg.client.set_payload(
            collection_name=coll_name,
            payload={"activation_strength": new_val},
            points=[pid],
        )
        return JSONResponse({
            "kind": kind, "id": ext_id, "collection": coll_name,
            "prev": current, "new": new_val, "delta": delta,
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "error": str(exc), "timestamp": time.time(),
        }, status_code=500)


@router.get("/api/kg/related")
async def kg_related(request: Request, point_id: str):
    """Return the linked.* edges of a point by its Qdrant UUID."""
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse(
            {"error": "qdrant_kg not initialized", "timestamp": time.time()},
            status_code=503,
        )
    try:
        from core.qdrant_kg import COLLECTIONS, erlaubte_qdrant_namen, erlaubte_sammlung
        # Scan all cognitive collections until we find the point.
        # Nur Sammlungen aus der Positivliste (Archive wie bisher eingeschlossen);
        # abgeschirmte (Karten der Suche nach Bedeutung) nicht: ihr Inhalt geht nur an
        # core/ideen_dokument.QdrantIndex.
        erlaubt = erlaubte_qdrant_namen(mit_archiv=True)
        rec = None
        found_coll = None
        for logical in list(COLLECTIONS):
            name = erlaubte_sammlung(logical)
            if name is None or name not in erlaubt:
                continue
            try:
                r = kg.client.retrieve(
                    collection_name=name, ids=[point_id], with_payload=True,
                )
                if r:
                    rec = r
                    found_coll = logical
                    break
            except Exception:
                continue
        if not rec:
            return JSONResponse({
                "point_id": point_id, "found": False,
                "timestamp": time.time(),
            })
        payload = rec[0].payload or {}
        return JSONResponse({
            "collection": found_coll,
            "point_id": point_id, "found": True,
            "node_type": payload.get("node_type"),
            "content": (payload.get("content") or "")[:500],
            "linked": payload.get("linked") or {},
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "error": str(exc), "timestamp": time.time(),
        }, status_code=500)


@router.post("/api/brain/subagent")
async def brain_subagent(request: Request):
    """Dispatch a focused subtask to an LLM subagent (Claude or Groq).

    Body: {
      "tool": "claude_subagent" | "groq_subagent" (default: claude_subagent)
      "prompt": "<the actual task>",
      "system": "<optional system prompt>",
      "model": "<override model id>",
      "max_tokens": <int>,
      "temperature": <float>
    }

    Returns: {ok, tool, model, text, latency_ms, error?}
    """
    disp = getattr(request.app.state, "subagent_dispatcher", None)
    if disp is None:
        return JSONResponse(
            {"error": "subagent_dispatcher not available"}, status_code=503,
        )
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    tool = body.get("tool") or "claude_subagent"
    prompt = body.get("prompt") or ""
    if not prompt:
        return JSONResponse({"error": "prompt required"}, status_code=400)
    kwargs = {k: v for k, v in body.items() if k not in ("tool",)}
    try:
        result = disp.dispatch(tool, **kwargs)
        return JSONResponse(result)
    except Exception as exc:
        return JSONResponse({
            "ok": False, "tool": tool, "error": str(exc),
        }, status_code=500)


@router.get("/api/brain/subagent/stats")
async def brain_subagent_stats(request: Request):
    """Stats about subagent dispatcher (calls per tool, failures, etc.)."""
    disp = getattr(request.app.state, "subagent_dispatcher", None)
    if disp is None:
        return JSONResponse(
            {"enabled": False, "message": "subagent_dispatcher not running"},
        )
    return JSONResponse({
        "enabled": True,
        "stats": convert_numpy(dict(disp.stats)),
        "timestamp": time.time(),
    })


@router.post("/api/brain/dispatch")
async def brain_dispatch(request: Request):
    """Dispatch a task to one or more Minibook agents.

    Body: {
      "project_id": "<uuid, optional - default VibeMind Collaboration>",
      "agents": ["vibemind_ideas", ...],
      "intent": "what should they do",
      "task_spec": {...optional structured payload...}
    }

    Returns: {post_id, project_id, agents, online, ts}
    Brain can later poll comments via the same minibook_client.
    """
    DEFAULT_PROJECT = "46daa2f8-6f39-4cde-87c3-c95235bfb557"  # VibeMind Collaboration
    mb = getattr(request.app.state, "minibook_client", None)
    if mb is None:
        al = getattr(request.app.state, "agent_loop", None)
        mb = getattr(al, "minibook_client", None) if al is not None else None
    if mb is None:
        return JSONResponse(
            {"error": "minibook_client not available"}, status_code=503,
        )
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    project_id = body.get("project_id") or DEFAULT_PROJECT
    agents = body.get("agents") or []
    intent = body.get("intent") or ""
    task_spec = body.get("task_spec")
    if not agents or not intent:
        return JSONResponse({
            "error": "need agents (list) and intent (str)",
        }, status_code=400)
    try:
        post_id = mb.dispatch_task(
            project_id=project_id,
            target_agents=agents,
            intent=intent,
            task_spec=task_spec,
        )
        return JSONResponse({
            "post_id": post_id,
            "project_id": project_id,
            "agents": agents,
            "online": getattr(mb, "is_online", None),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "error": str(exc), "timestamp": time.time(),
        }, status_code=500)


@router.get("/api/brain/dispatch/{post_id}/comments")
async def brain_dispatch_comments(request: Request, post_id: str):
    """Retrieve agent replies on a previously dispatched task."""
    mb = getattr(request.app.state, "minibook_client", None)
    if mb is None:
        al = getattr(request.app.state, "agent_loop", None)
        mb = getattr(al, "minibook_client", None) if al is not None else None
    if mb is None:
        return JSONResponse(
            {"error": "minibook_client not available"}, status_code=503,
        )
    try:
        comments = mb.get_comments(post_id)
        return JSONResponse({
            "post_id": post_id,
            "count": len(comments),
            "comments": comments,
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "error": str(exc), "timestamp": time.time(),
        }, status_code=500)


@router.post("/api/kg/consolidate")
async def kg_consolidate_now(request: Request):
    """Trigger one consolidation pass (episodic -> semantic). Returns summary."""
    ce = getattr(request.app.state, "consolidation_engine", None)
    if ce is None:
        return JSONResponse(
            {"error": "consolidation_engine not running"}, status_code=503,
        )
    try:
        summary = ce.run_once()
        return JSONResponse({
            "ok": True,
            "summary": convert_numpy(summary),
            "stats": convert_numpy(dict(ce.stats)),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "ok": False, "error": str(exc), "timestamp": time.time(),
        }, status_code=500)


@router.get("/api/kg/consolidation_stats")
async def kg_consolidation_stats(request: Request):
    """Stats about the consolidation engine."""
    ce = getattr(request.app.state, "consolidation_engine", None)
    if ce is None:
        return JSONResponse(
            {"enabled": False, "message": "consolidation_engine not running"},
        )
    return JSONResponse({
        "enabled": True,
        "stats": convert_numpy(dict(ce.stats)),
        "timestamp": time.time(),
    })


@router.post("/api/kg/snapshot")
async def kg_snapshot_now(request: Request):
    """Capture one Brain self-state snapshot into brain-state. Returns snapshot_id."""
    se = getattr(request.app.state, "snapshot_engine", None)
    if se is None:
        return JSONResponse(
            {"error": "snapshot_engine not running"}, status_code=503,
        )
    try:
        sid = se.snapshot_now()
        return JSONResponse({
            "ok": sid is not None,
            "snapshot_id": sid,
            "stats": convert_numpy(dict(se.stats)),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "ok": False, "error": str(exc), "timestamp": time.time(),
        }, status_code=500)


@router.get("/api/kg/snapshot_stats")
async def kg_snapshot_stats(request: Request):
    """Stats about the snapshot engine."""
    se = getattr(request.app.state, "snapshot_engine", None)
    if se is None:
        return JSONResponse(
            {"enabled": False, "message": "snapshot_engine not running"},
        )
    return JSONResponse({
        "enabled": True,
        "stats": convert_numpy(dict(se.stats)),
        "timestamp": time.time(),
    })


@router.get("/api/kg/snapshots")
async def kg_list_snapshots(request: Request, limit: int = 20):
    """List recent snapshots (newest first), payload-only (no vectors)."""
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse({"error": "qdrant_kg not available"}, status_code=503)
    try:
        from core.qdrant_kg import COLLECTIONS
        from qdrant_client.http import models as qm
        coll = COLLECTIONS["state"]
        limit = max(1, min(200, int(limit)))
        # Scroll, then sort by created_at desc client-side
        batch, _ = kg.client.scroll(
            collection_name=coll, limit=500, with_payload=True, with_vectors=False,
        )
        rows = []
        for rec in batch:
            p = rec.payload or {}
            if p.get("node_type") != "snapshot":
                continue
            rows.append({
                "point_id": str(rec.id),
                "snapshot_id": p.get("snapshot_id"),
                "ts": p.get("ts"),
                "created_at": p.get("created_at"),
                "content": p.get("content", "")[:300],
                "modulation": p.get("modulation"),
                "state_summary": p.get("state_summary"),
            })
        rows.sort(key=lambda r: r.get("ts") or 0, reverse=True)
        return JSONResponse({
            "count": len(rows[:limit]),
            "total": len(rows),
            "snapshots": rows[:limit],
        })
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.post("/api/tribe/predict")
async def tribe_predict(request: Request):
    """TriBE v2 text -> cortical activation -> bridge levels.

    Body: {"text": "<some text>"}
    Returns: {ok, text, rois, bridges, shape, latency_ms}

    If TriBE weights aren't available (gated Llama-3.2-3B still
    awaiting Meta approval) and TRIBE_DUMMY=1, a deterministic
    pseudo-vector is used so downstream wiring stays testable.
    """
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    text = (body.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "need 'text'"}, status_code=400)
    try:
        from core.tribe_encoder import TribeEncoder
        enc = TribeEncoder.get()
        t0 = time.time()
        vec = enc.predict(text)
        dt = (time.time() - t0) * 1000
        if vec is None:
            return JSONResponse({
                "ok": False,
                "error": enc.stats.get("last_error")
                         or enc._load_error
                         or "predict returned None",
                "status": enc.status(),
            }, status_code=503)
        rois = enc.aggregate_roi(vec)
        bridges = enc.bridge_levels(vec)
        return JSONResponse({
            "ok": True,
            "text": text[:500],
            "shape": [int(vec.shape[0])],
            "rois": {k: round(float(v), 6) for k, v in rois.items()},
            "bridges": {k: round(float(v), 6) for k, v in bridges.items()},
            "latency_ms": round(dt, 2),
            "mode": enc.stats.get("last_mode", "real"),
        })
    except Exception as exc:
        return JSONResponse({
            "ok": False, "error": str(exc),
        }, status_code=500)


@router.get("/api/tribe/status")
async def tribe_status(request: Request):
    """Diagnostic: is TriBE loaded / what's the last error / stats."""
    try:
        from core.tribe_encoder import TribeEncoder
        enc = TribeEncoder.get()
        return JSONResponse(enc.status())
    except Exception as exc:
        return JSONResponse({"enabled": False, "error": str(exc)})


@router.get("/api/kg/thought/{thought_id}/profile")
async def kg_thought_profile(thought_id: str, request: Request):
    """Interpretation: the stored TriBE bridge-profile for a thought.

    Returns the 8-bridge activation levels plus a human-readable summary
    ("high social + memory, low defense"). Populated only when thoughts were
    ingested with TRIBE_PROFILE_ENABLED=1.
    """
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse({"error": "knowledge graph unavailable"}, status_code=503)
    try:
        prof = kg.get_thought_profile(thought_id)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)
    if prof is None:
        return JSONResponse({"error": "thought not found"}, status_code=404)
    if not prof.get("bridge_levels"):
        prof["note"] = "no neural profile stored (TRIBE_PROFILE_ENABLED off at ingest?)"
    return JSONResponse(prof)


@router.get("/api/execution-log/search")
async def execution_log_search(request: Request, q: str = "", diff: str = "",
                               source: str = "", limit: int = 20):
    """RAG over the execution trace (Baustein D.2).

    Query params:
      q      — semantic query (free text); empty → recent/any
      diff   — filter MATCH | MISMATCH | UNVERIFIED (claimed-vs-verified)
      source — filter planner | executor | validator
      limit  — max hits

    Example: /api/execution-log/search?diff=MISMATCH → actions that claimed
    success but the world didn't confirm. Only populated with EXECUTION_LOG_ENABLED=1.
    """
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse({"error": "knowledge graph unavailable"}, status_code=503)
    try:
        from core.execution_log import ExecutionLog, EXECUTION_LOG_ENABLED
        if not EXECUTION_LOG_ENABLED:
            return JSONResponse({
                "enabled": False,
                "note": "set EXECUTION_LOG_ENABLED=1 to record + query the execution trace",
                "results": [],
            })
        log = ExecutionLog(kg)
        hits = log.search(q or "execution step", diff=diff or None,
                          source=source or None, limit=limit)
        return JSONResponse({
            "enabled": True,
            "query": {"q": q, "diff": diff, "source": source, "limit": limit},
            "count": len(hits),
            "results": hits,
        })
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.get("/api/sequence-learner/status")
async def sequence_learner_status(request: Request, intent: str = "", task_type: str = ""):
    """Baustein A — learned agent-sequence stats + optional suggestion.

    Pass ?intent=... or ?task_type=... to see what sequence the learner would
    suggest. Empty → just the learner state. Populated with SEQUENCE_LEARNER_ENABLED=1.
    """
    try:
        from core.sequence_learner import get_learner, SEQUENCE_LEARNER_ENABLED
        learner = get_learner()
        out = {"enabled": SEQUENCE_LEARNER_ENABLED, "state": learner.get_state()}
        if intent or task_type:
            out["suggestion"] = learner.suggest(intent=intent, task_type=task_type)
        return JSONResponse(out)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.get("/api/brain/auto_dispatch_stats")
async def auto_dispatch_stats(request: Request):
    """Stats about Phase F.4 AutoDispatcher (BrainChat -> Minibook)."""
    ad = getattr(request.app.state, "auto_dispatcher", None)
    if ad is None:
        return JSONResponse(
            {"enabled": False, "message": "auto_dispatcher not wired"},
        )
    return JSONResponse({
        "enabled": True,
        "stats": convert_numpy(dict(ad.stats)),
        "timestamp": time.time(),
    })


# ──────────────────────────────────────────────────────────────────────
# Ideas-Space proxy (Phase O.1) — Brain forwards to local Ideas HTTP
# wrapper at port 5102 via state.ideas_client.
# ──────────────────────────────────────────────────────────────────────


def _ideas(request: Request):
    return getattr(request.app.state, "ideas_client", None)


@router.get("/api/ideas/health")
async def ideas_health(request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse(
            {"enabled": False, "message": "ideas_client not wired"},
            status_code=503,
        )
    return JSONResponse(ic.health())


@router.get("/api/ideas/list")
async def ideas_list(
    request: Request,
    limit: int = 20,
    query: str = "",
    parent_id: str = "",
):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    return JSONResponse(ic.list_ideas(
        limit=limit,
        query=query or None,
        parent_id=parent_id if parent_id != "" else None,
    ))


@router.post("/api/ideas/create")
async def ideas_create(request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON"}, status_code=400)
    title = (body.get("title") or "").strip()
    if not title:
        return JSONResponse({"error": "title required"}, status_code=400)
    return JSONResponse(ic.create_idea(
        title=title,
        content=body.get("content") or body.get("description") or "",
        tags=body.get("tags"),
        parent_id=body.get("parent_id"),
        source=body.get("source") or "brain",
    ))


@router.post("/api/ideas/search")
async def ideas_search(request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON"}, status_code=400)
    q = (body.get("query") or "").strip()
    if not q:
        return JSONResponse({"error": "query required"}, status_code=400)
    return JSONResponse(ic.search_ideas(
        query=q,
        limit=int(body.get("limit") or 10),
        min_score=float(body.get("min_score") or 0.3),
    ))


@router.post("/api/ideas/{idea_id}/expand")
async def ideas_expand(idea_id: str, request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        body = {}
    return JSONResponse(ic.expand_idea(
        idea_id=idea_id,
        prompt=body.get("prompt"),
        count=int(body.get("count") or 3),
    ))


# Bubbles (Block 1)


@router.get("/api/bubbles/list")
async def bubbles_list(request: Request, limit: int = 50):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    return JSONResponse(ic.list_bubbles(limit=limit))


@router.post("/api/bubbles/create")
async def bubbles_create(request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON"}, status_code=400)
    title = (body.get("title") or "").strip()
    if not title:
        return JSONResponse({"error": "title required"}, status_code=400)
    return JSONResponse(ic.create_bubble(
        title=title,
        description=body.get("description") or body.get("content") or "",
        tags=body.get("tags"),
        source=body.get("source") or "brain",
    ))


@router.delete("/api/bubbles/{bubble_id}")
async def bubbles_delete(request: Request, bubble_id: str, force: bool = False):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    return JSONResponse(ic.delete_bubble(bubble_id, force=force))


@router.post("/api/ideas/{idea_id}/move")
async def ideas_move(idea_id: str, request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON"}, status_code=400)
    parent_id = body.get("parent_id")
    if parent_id == "":
        parent_id = None
    return JSONResponse(ic.move_idea(idea_id=idea_id, parent_id=parent_id))


# Phase Q.5 — Brain-side proxies for Ideas mini-brain endpoints


@router.get("/api/ideas/kg_stats")
async def ideas_kg_stats(request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    return JSONResponse(ic.kg_stats())


@router.post("/api/ideas/kg_search")
async def ideas_kg_search(request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON"}, status_code=400)
    q = (body.get("query") or "").strip()
    if not q:
        return JSONResponse({"error": "query required"}, status_code=400)
    return JSONResponse(ic.kg_search(
        query=q,
        limit=int(body.get("limit") or 10),
        threshold=float(body.get("threshold") or 0.3),
        node_type=body.get("node_type"),
    ))


@router.get("/api/ideas/state")
async def ideas_state(request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    return JSONResponse(ic.state())


@router.post("/api/ideas/sync_full")
async def ideas_sync_full(request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    return JSONResponse(ic.sync_full())


@router.post("/api/ideas/consolidate")
async def ideas_consolidate(request: Request):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    return JSONResponse(ic.consolidate_now())


@router.get("/api/ideas/consolidate/suggestions")
async def ideas_consolidate_suggestions(
    request: Request, status: str = "pending", limit: int = 20,
):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    return JSONResponse(ic.consolidate_suggestions(status=status, limit=limit))


@router.post("/api/ideas/consolidate/suggestions/{suggestion_id}/accept")
async def ideas_consolidate_accept(request: Request, suggestion_id: str):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    return JSONResponse(ic.consolidate_accept(suggestion_id))


@router.post("/api/ideas/consolidate/suggestions/{suggestion_id}/reject")
async def ideas_consolidate_reject(request: Request, suggestion_id: str):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    return JSONResponse(ic.consolidate_reject(suggestion_id))


@router.post("/api/ideas/{idea_id}/reward")
async def ideas_reward(request: Request, idea_id: str):
    ic = _ideas(request)
    if ic is None:
        return JSONResponse({"error": "ideas_client not wired"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON"}, status_code=400)
    return JSONResponse(ic.record_reward(
        idea_id=idea_id,
        delta=float(body.get("delta") or 0.0),
        reason=body.get("reason") or "",
    ))


# ─────────────────────────────────────────────────────────────────────
# Phase R — Self-Discourse + Aggregator + Mirofish-KG-Sync
# ─────────────────────────────────────────────────────────────────────


@router.get("/api/discourse/stats")
async def discourse_stats(request: Request):
    de = getattr(request.app.state, "discourse_engine", None)
    if de is None:
        return JSONResponse({"enabled": False, "message": "discourse_engine not running"})
    return JSONResponse(de.stats_dict())


@router.post("/api/discourse/tick_now")
async def discourse_tick_now(request: Request):
    de = getattr(request.app.state, "discourse_engine", None)
    if de is None:
        return JSONResponse({"error": "discourse_engine not running"}, status_code=503)
    return JSONResponse(de.tick_once())


@router.post("/api/discourse/pause")
async def discourse_pause(request: Request):
    """Pause idle + response loops. Intent on-demand still works.
    Useful while Mirofish-Sim is being set up to stop interview-poll spam."""
    de = getattr(request.app.state, "discourse_engine", None)
    if de is None:
        return JSONResponse({"error": "discourse_engine not running"}, status_code=503)
    de.pause()
    return JSONResponse({"ok": True, "paused": True})


@router.post("/api/discourse/resume")
async def discourse_resume(request: Request):
    de = getattr(request.app.state, "discourse_engine", None)
    if de is None:
        return JSONResponse({"error": "discourse_engine not running"}, status_code=503)
    de.resume()
    return JSONResponse({"ok": True, "paused": False})


@router.get("/api/discourse/aggregate_stats")
async def discourse_agg_stats(request: Request):
    agg = getattr(request.app.state, "discourse_aggregator", None)
    if agg is None:
        return JSONResponse({"enabled": False, "message": "aggregator not running"})
    return JSONResponse(agg.stats_dict())


@router.post("/api/discourse/aggregate_now")
async def discourse_aggregate_now(request: Request):
    agg = getattr(request.app.state, "discourse_aggregator", None)
    if agg is None:
        return JSONResponse({"error": "aggregator not running"}, status_code=503)
    return JSONResponse(agg.tick_once())


@router.get("/api/mirofish/sync_stats")
async def mirofish_sync_stats(request: Request):
    mfs = getattr(request.app.state, "mirofish_kg_sync", None)
    if mfs is None:
        return JSONResponse({"enabled": False, "message": "mirofish_kg_sync not running"})
    return JSONResponse(mfs.stats_dict())


@router.post("/api/mirofish/sync_now")
async def mirofish_sync_now(request: Request):
    mfs = getattr(request.app.state, "mirofish_kg_sync", None)
    if mfs is None:
        return JSONResponse({"error": "mirofish_kg_sync not running"}, status_code=503)
    return JSONResponse(mfs.tick_once())


# ─────────────────────────────────────────────────────────────────────
# Phase S.4 — Self-Awareness Watcher
# ─────────────────────────────────────────────────────────────────────


@router.get("/api/self_awareness/manifest_stats")
async def self_awareness_stats(request: Request):
    saw = getattr(request.app.state, "self_awareness_watcher", None)
    if saw is None:
        return JSONResponse({"enabled": False, "message": "watcher not running"})
    return JSONResponse(saw.stats_dict())


@router.post("/api/self_awareness/reseed")
async def self_awareness_reseed(request: Request):
    """Trigger an immediate self-awareness reseed pass.
    Returns {checked, unchanged, updated, added, removed}."""
    saw = getattr(request.app.state, "self_awareness_watcher", None)
    if saw is None:
        return JSONResponse({"error": "watcher not running"}, status_code=503)
    return JSONResponse(saw.tick_once())


# ─────────────────────────────────────────────────────────────────────
# Phase S.5 — Discourse Memory Consolidator (cross-session)
# ─────────────────────────────────────────────────────────────────────


@router.get("/api/discourse/meta_stats")
async def discourse_meta_stats(request: Request):
    dmc = getattr(request.app.state, "discourse_memory_consolidator", None)
    if dmc is None:
        return JSONResponse({"enabled": False, "message": "consolidator not running"})
    return JSONResponse(dmc.stats_dict())


@router.post("/api/discourse/meta_consolidate_now")
async def discourse_meta_consolidate_now(request: Request):
    """Force one cross-session meta-consolidation pass over aggregated-kg.
    Clusters topics, synthesises meta_topics. Returns delta-dict."""
    dmc = getattr(request.app.state, "discourse_memory_consolidator", None)
    if dmc is None:
        return JSONResponse({"error": "consolidator not running"}, status_code=503)
    return JSONResponse(dmc.run_once())


@router.post("/api/self_awareness/recall")
async def self_awareness_recall(request: Request):
    """Recall meta_topics + topics from aggregated-kg matching the query.
    Body: {"query": "...", "days": 7, "limit": 10}"""
    dmc = getattr(request.app.state, "discourse_memory_consolidator", None)
    if dmc is None:
        return JSONResponse({"error": "consolidator not running"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        body = {}
    query = body.get("query") or ""
    days = int(body.get("days") or 7)
    limit = int(body.get("limit") or 10)
    if not query.strip():
        return JSONResponse({"error": "query required"}, status_code=400)
    return JSONResponse(dmc.recall(query, days=days, limit=limit))


@router.get("/api/fungus/stats")
async def fungus_stats(request: Request):
    """Phase S.3 — fungus client status: online flag, doc count, query
    counter, last error."""
    fc = getattr(request.app.state, "fungus_client", None)
    if fc is None:
        return JSONResponse({"online": False, "message": "fungus_client not initialised"})
    return JSONResponse(fc.stats_dict())


@router.get("/api/capabilities/stats")
async def capability_stats(request: Request):
    """Phase 1 — capability router state: registry size, match counters,
    list of loaded capabilities."""
    cr = getattr(request.app.state, "capability_router", None)
    if cr is None:
        return JSONResponse({
            "loaded": False,
            "message": "capability_router not initialised",
        })
    return JSONResponse({"loaded": True, **cr.stats_dict()})


@router.get("/api/capabilities/list")
async def capability_list(request: Request):
    """Phase 1 — show all loaded capabilities with their primary/supporting
    agents and execution targets, useful for debugging registry-rot."""
    cr = getattr(request.app.state, "capability_router", None)
    if cr is None:
        return JSONResponse({"loaded": False, "capabilities": []})
    return JSONResponse({"loaded": True, "capabilities": cr.list_capabilities()})


@router.get("/api/capabilities/by_name/{name}")
async def capability_detail(name: str, request: Request):
    """Show full detail of a single capability — its patterns, anchor
    phrases, agents, execution target, embedding status. Useful when
    debugging why an intent did or didn't match a specific capability.

    Path uses /by_name/ prefix to avoid clashing with literal sub-routes
    like /api/capabilities/targets, /api/capabilities/validator/stats etc."""
    cr = getattr(request.app.state, "capability_router", None)
    if cr is None:
        return JSONResponse({"error": "capability_router not loaded"}, status_code=503)
    detail = cr.get_capability(name)
    if detail is None:
        return JSONResponse({"error": f"capability '{name}' not found"}, status_code=404)
    return JSONResponse(detail)


@router.post("/api/capabilities/reload")
async def capability_reload(request: Request):
    """Phase 1+2 — re-read data/capabilities.yaml without restarting Brain.
    Re-builds embeddings if the embedder is wired. Useful for iterating on
    YAML pattern + description tuning.

    Phase 11.M — `cr.reload()` is sync and CPU-heavy (re-embeds 100+ anchors
    via SentenceTransformer). Running it inline blocks the asyncio event
    loop for 30-60s on first reload, freezing every other endpoint. Move it
    to a worker thread so other requests keep flowing.
    """
    import asyncio
    cr = getattr(request.app.state, "capability_router", None)
    if cr is None:
        return JSONResponse({"error": "capability_router not loaded"}, status_code=503)
    try:
        await asyncio.to_thread(cr.reload)
        return JSONResponse({"ok": True, **cr.stats_dict()})
    except Exception as e:
        return JSONResponse(
            {"ok": False, "error": f"{type(e).__name__}: {e}"},
            status_code=500,
        )


@router.post("/api/capabilities/test")
async def capability_test(request: Request):
    """Phase 1 — test the router without running discourse. Body:
    {"intent": "..."}. Returns the match (or no-match) so the YAML
    registry can be debugged without hitting the full discourse stack.

    Phase 5 — also feeds the curator's telemetry so /test can be used
    to populate the cluster pool from outside DiscourseEngine."""
    cr = getattr(request.app.state, "capability_router", None)
    if cr is None:
        return JSONResponse({"error": "capability_router not loaded"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    intent = (body.get("intent") or body.get("message") or "").strip()
    if not intent:
        return JSONResponse({"error": "intent required"}, status_code=400)
    m = cr.route(intent)

    # Phase 5 — record into curator if wired
    cur = getattr(request.app.state, "capability_curator", None)
    if cur is not None:
        try:
            cur.record_intent(
                intent,
                matched=bool(m),
                capability=m.capability if m else None,
                match_method=m.match_method if m else None,
            )
        except Exception:
            pass

    if m is None:
        return JSONResponse({"matched": False, "intent": intent})
    return JSONResponse({
        "matched": True,
        "intent": intent,
        "capability": m.capability,
        "description": m.description,
        "primary": m.primary_names,
        "supporting": m.supporting_names,
        "matched_pattern": m.matched_pattern,
        "match_method": m.match_method,
        "is_direct": m.is_direct,
        "execution_target": m.execution_target,
        "validator": m.validator,
    })


# ── Phase 3: Validator endpoints ──────────────────────────────────────


@router.get("/api/capabilities/validator/stats")
async def validator_stats(request: Request):
    """Phase 3 — validator activity counters."""
    cv = getattr(request.app.state, "capability_validator", None)
    if cv is None:
        return JSONResponse({"loaded": False, "message": "validator not initialised"})
    return JSONResponse({"loaded": True, **cv.stats_dict()})


@router.post("/api/capabilities/validator/test")
async def validator_test(request: Request):
    """Phase 3 — test a validator config without running discourse. Body:
        {"validator": {...}, "intent": "...", "raw_result": {...}}
    Returns the verdict envelope (valid, reason, kind, on_fail, elapsed_s).
    """
    cv = getattr(request.app.state, "capability_validator", None)
    if cv is None:
        return JSONResponse({"error": "validator not loaded"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    validator_cfg = body.get("validator") or {}
    intent = (body.get("intent") or "").strip()
    raw_result = body.get("raw_result")
    arg = body.get("arg")
    if not validator_cfg or not isinstance(validator_cfg, dict):
        return JSONResponse({"error": "validator config required"}, status_code=400)
    verdict = cv.validate(validator_cfg, intent=intent, arg=arg, raw_result=raw_result)
    return JSONResponse(verdict)


# ── Phase 4: Execution-targets introspection ──────────────────────────


@router.get("/api/capabilities/targets")
async def capability_targets(request: Request):
    """Phase 4 — show which target kinds are supported and per-target stats
    for any executors that have been instantiated so far."""
    try:
        from core.capability_targets import supported_kinds
        kinds = supported_kinds()
    except Exception as e:
        return JSONResponse({"error": f"targets module unavailable: {e}"}, status_code=503)
    de = getattr(request.app.state, "discourse_engine", None)
    cache = {}
    if de is not None and hasattr(de, "_executor_cache") and de._executor_cache:
        for tgt, exe in de._executor_cache.items():
            if exe is None:
                cache[tgt] = {"target": tgt, "resolvable": False}
                continue
            try:
                cache[tgt] = exe.stats_dict()
            except Exception as e:
                cache[tgt] = {"target": tgt, "error": str(e)}
    return JSONResponse({
        "supported_kinds": kinds,
        "instantiated_executors": list(cache.values()),
    })


# ── Phase 5: Curator endpoints ────────────────────────────────────────


@router.get("/api/capabilities/curator/stats")
async def curator_stats(request: Request):
    """Phase 5 — curator counters: intents logged, no-matches, suggestions
    generated/accepted/rejected, last cluster run."""
    cur = getattr(request.app.state, "capability_curator", None)
    if cur is None:
        return JSONResponse({"loaded": False, "message": "curator not initialised"})
    return JSONResponse({"loaded": True, **cur.stats_dict()})


@router.post("/api/capabilities/curator/suggest")
async def curator_suggest(request: Request):
    """Phase 5 — run a clustering pass over no-match intents and produce
    suggestions for new capabilities. Body (optional):
        {"max_suggestions": 5, "min_age_s": 0}
    Returns the list of pending suggestion dicts."""
    cur = getattr(request.app.state, "capability_curator", None)
    if cur is None:
        return JSONResponse({"error": "curator not loaded"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        body = {}
    max_n = int(body.get("max_suggestions") or 5)
    min_age = float(body.get("min_age_s") or 0)
    suggestions = cur.suggest(max_suggestions=max_n, min_age_s=min_age)
    return JSONResponse({
        "ok": True,
        "generated": len(suggestions),
        "suggestions": suggestions,
    })


@router.get("/api/capabilities/curator/suggestions")
async def curator_list_suggestions(request: Request):
    """Phase 5 — list all suggestions, optional ?status=pending|accepted|rejected."""
    cur = getattr(request.app.state, "capability_curator", None)
    if cur is None:
        return JSONResponse({"error": "curator not loaded"}, status_code=503)
    status_filter = request.query_params.get("status")
    items = cur.list_suggestions(status=status_filter)
    return JSONResponse({"count": len(items), "suggestions": items})


@router.post("/api/capabilities/curator/suggestions/{suggestion_id}/accept")
async def curator_accept(suggestion_id: str, request: Request):
    """Phase 5 — accept a suggestion. Optional body lets the user pin
    agent names or an execution target before the YAML write:
        {"agents_primary": [...], "agents_supporting": [...],
         "execution_target": "...", "reason": "..."}"""
    cur = getattr(request.app.state, "capability_curator", None)
    if cur is None:
        return JSONResponse({"error": "curator not loaded"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    # Riegel (core/plan_ziele): Ein Ziel kommt nie aus der Anfrage ins Verzeichnis. Sonst koennte
    # jeder, der den Eingang erreicht, eine Adresse oder ein Modul als Ziel einer Faehigkeit setzen.
    if body.get("execution_target") not in (None, ""):
        return JSONResponse({"ok": False, "error": "execution_target wird nicht aus der Anfrage übernommen"},
                            status_code=400)
    out = cur.accept(
        suggestion_id,
        agents_primary=body.get("agents_primary"),
        agents_supporting=body.get("agents_supporting"),
        reason=body.get("reason"),
    )
    code = 200 if out.get("ok") else 400
    return JSONResponse(out, status_code=code)


@router.post("/api/capabilities/curator/suggestions/{suggestion_id}/reject")
async def curator_reject(suggestion_id: str, request: Request):
    """Phase 5 — reject a suggestion."""
    cur = getattr(request.app.state, "capability_curator", None)
    if cur is None:
        return JSONResponse({"error": "curator not loaded"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        body = {}
    out = cur.reject(suggestion_id, reason=body.get("reason"))
    code = 200 if out.get("ok") else 400
    return JSONResponse(out, status_code=code)


# ── Phase 6: Multi-hop endpoints ──────────────────────────────────────


@router.get("/api/multihop/provider_scores")
async def multihop_provider_scores(request: Request):
    """Phase 7.3 — per-(capability, target-kind) success rate. Adaptive
    Routing reads this to break ties when multiple providers can serve a
    capability."""
    pe = getattr(request.app.state, "plan_executor", None)
    if pe is None:
        return JSONResponse({"loaded": False, "scores": {}})
    return JSONResponse({"loaded": True, "scores": pe.get_provider_scores()})


@router.post("/api/multihop/plan/{plan_id}/reward")
async def multihop_plan_reward(plan_id: str, request: Request):
    """Phase 7.1 — manually attach a reward delta to a plan. Body: {delta, reason}."""
    pe = getattr(request.app.state, "plan_executor", None)
    if pe is None:
        return JSONResponse({"error": "plan_executor not loaded"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        body = {}
    delta = float(body.get("delta") or 0.0)
    reason = body.get("reason") or "manual"
    out = pe.record_plan_reward(plan_id, delta, reason=reason)
    code = 200 if out.get("ok") else 404
    return JSONResponse(out, status_code=code)


# ── Phase 8: Cluster Engine endpoints ───────────────────────────────


@router.get("/api/clusters/activations")
async def clusters_activations(request: Request):
    """Phase 8.1 — per-cluster activation snapshot used by Galaxy UI
    + Self-Steerer."""
    ce = getattr(request.app.state, "cluster_engine", None)
    if ce is None:
        return JSONResponse({"loaded": False, "clusters": []})
    return JSONResponse({"loaded": True, "clusters": ce.get_activations()})


@router.get("/api/clusters/co_activations")
async def clusters_co_activations(request: Request):
    """Phase 8.1 — pairs of clusters that co-activated recently
    (renders as edges in the galaxy UI)."""
    ce = getattr(request.app.state, "cluster_engine", None)
    if ce is None:
        return JSONResponse({"loaded": False, "pairs": []})
    return JSONResponse({"loaded": True, "pairs": ce.get_co_activations()})


@router.get("/api/clusters/stats")
async def clusters_stats(request: Request):
    """Phase 8.1 — engine ticker / decay / running state."""
    ce = getattr(request.app.state, "cluster_engine", None)
    if ce is None:
        return JSONResponse({"loaded": False})
    return JSONResponse({"loaded": True, **ce.stats_dict()})


@router.post("/api/clusters/bump")
async def clusters_bump(request: Request):
    """Phase 8.1 — manually nudge a cluster's activation. Used by smoke
    tests and a 'fire cluster' button in the UI. Body: {cluster_id, delta}."""
    ce = getattr(request.app.state, "cluster_engine", None)
    if ce is None:
        return JSONResponse({"error": "cluster_engine not loaded"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    cid = (body.get("cluster_id") or "").strip()
    delta = float(body.get("delta") or 0.0)
    if not cid:
        return JSONResponse({"error": "cluster_id required"}, status_code=400)
    out = ce.bump(cid, delta)
    code = 200 if out.get("ok") else 404
    return JSONResponse(out, status_code=code)


@router.post("/api/clusters/tick_now")
async def clusters_tick_now(request: Request):
    """Phase 8.1 — manual one-shot tick (for tests; usually runs auto every 60s)."""
    ce = getattr(request.app.state, "cluster_engine", None)
    if ce is None:
        return JSONResponse({"error": "cluster_engine not loaded"}, status_code=503)
    import asyncio as _asyncio
    loop = _asyncio.get_running_loop()
    out = await loop.run_in_executor(None, ce.tick_once)
    return JSONResponse(out)


# ── Phase 8.B: Decision-Graph endpoints (Neo4j) ──────────────────────


@router.get("/api/decision_graph/query")
async def decision_graph_query(request: Request, limit: int = 200, min_activation: float = 0.05):
    """Phase 8.B — Cytoscape-formatted subgraph for the decision-theatre UI.

    Filters by min_activation (only show clusters above this threshold).
    Returns recent plans/hops/dispatches from the last 24h."""
    dg = getattr(request.app.state, "decision_graph", None)
    if dg is None:
        return JSONResponse({"connected": False, "nodes": [], "edges": []})
    import asyncio as _asyncio
    loop = _asyncio.get_running_loop()
    out = await loop.run_in_executor(
        None, dg.query_subgraph, int(limit), float(min_activation),
    )
    if not _ansicht_darf_text(request):
        out = _ohne_text(out)
    return JSONResponse(out)


# Erlaubnisliste je Knotenart: ausserhalb der Ansicht gehen NUR diese Felder hinaus
# (Kennungen, Zahlen, Faehigkeits- und Werkzeugnamen). Alles andere faellt weg, auch Felder,
# die spaeter dazukommen. Die Beschriftung wird aus erlaubten Feldern neu gebaut.
_SICHERE_FELDER: Dict[str, tuple] = {
    "cluster": ("activation", "size", "fire_count"),
    "dispatch": ("ok", "capability", "target", "ts"),
    "plan": ("ok", "hop_count", "reward_score", "ts"),
    "hop": ("ok", "capability", "target", "elapsed_s"),
    "toolcall": ("tool", "kind", "mcp_server", "elapsed_ms", "approval_status", "risk_level",
                 "incomplete"),
    "satz": ("trace_id", "reiter", "laenge", "ts"),
    "entscheidung": ("ok", "weg", "stufe", "etage", "ausgang", "faehigkeit", "schritte", "reiter",
                     "bereich_quelle", "dauer_ms", "ts",
                     # Stufen-Protokoll: nur Kennungen und Zahlen (core/stufen_protokoll.kennung).
                     "stufen_etage", "stufen_station", "stufen_ms",
                     # Messlatte: Urteil und Soll-Bereich sind feste Woerter und Kennungen.
                     "urteil", "soll_bereich",
                     # Schritt 2b-0: Feldnamen des Ereignisses und die Art der Eingabe.
                     "wusste", "eingabe_art", "kontext_hinweise",
                     # Rueckmeldung an den Nutzer (01.12.2026): hinaus geht nur ihre Laenge.
                     "rueckmeldung_laenge"),
    "bereich": (),
}
_SICHERE_KANTENFELDER = ("id", "source", "target", "type", "weight", "seq")
_ERLAUBTE_HOSTS = ("localhost", "127.0.0.1", "[::1]")


def _sichere_beschriftung(typ: Any, daten: Dict[str, Any]) -> str:
    """Beschriftung nur aus erlaubten Feldern, nie aus Inhalt."""
    if typ in ("dispatch", "hop"):
        return str(daten.get("capability") or "?")[:24]
    if typ == "toolcall":
        return str(daten.get("tool") or "?")[:14]
    if typ == "entscheidung":
        from core.entscheidung_graph import beschriftung

        return beschriftung(daten.get("stufe") or daten.get("weg"), daten.get("faehigkeit"),
                            daten.get("schritte"))[:48]
    if typ == "bereich":
        return str(daten.get("id") or "").replace("bereich:", "", 1)[:24]
    return {"cluster": "Cluster", "plan": "Plan", "satz": "Satz"}.get(str(typ), "?")


def _host_ist_lokal(request: Request) -> bool:
    """Host-Kopf zeigt auf diesen Rechner (gegen DNS-Rebinding: eine fremde Seite, deren Name
    auf 127.0.0.1 zeigt, schickt ihren eigenen Namen im Host-Kopf).

    Die Huelle laedt /brain ueber ``http://localhost:${BRAIN_PORT}/brain`` (Vorgabe 5000,
    voice/electron-app/brain-manager.js), die Ereignisbruecke nutzt 127.0.0.1. Der Port wird
    nicht geprueft: BRAIN_PORT ist einstellbar, und fuer Rebinding zaehlt nur der Name.
    Weitere Namen: DECISION_GRAPH_HOSTS (kommagetrennt)."""
    host = request.headers.get("host", "").strip().lower()
    if host.startswith("["):
        name = host.split("]", 1)[0] + "]"
    else:
        name = host.rsplit(":", 1)[0] if ":" in host else host
    weitere = tuple(h.strip().lower() for h in os.environ.get("DECISION_GRAPH_HOSTS", "").split(",")
                    if h.strip())
    return bool(name) and name in _ERLAUBTE_HOSTS + weitere


def _ansicht_darf_text(request: Request) -> bool:
    """Satztexte nur fuer die Brain-Ansicht selbst (Sicherheitsbefunde 24.11.2026).

    Zwei Bedingungen, beide noetig:
      1. Host-Kopf ist localhost / 127.0.0.1 / [::1] (``_host_ist_lokal``);
      2. ``Sec-Fetch-Site: same-origin``: die Ansicht laedt ihre Daten mit relativem Pfad vom
         selben Ursprung. Fremde Webseiten (wegen ``allow_origins=["*"]`` sonst lesend)
         bekommen ``cross-site``; Programme ohne den Kopf bekommen keinen Text.
    Keine der beiden ist allein ein Zugriffsschutz; die Ursache (CORS fuer jeden Ursprung) ist
    offen. Die Herkunftsadresse taugt nicht: im Container kommt alles von der Docker-Bruecke.
    ``DECISION_GRAPH_TEXT=immer`` schaltet die Pruefung ab, ``nie`` blendet immer aus.
    """
    modus = os.environ.get("DECISION_GRAPH_TEXT", "ansicht").strip().lower()
    if modus == "immer":
        return True
    if modus == "nie":
        return False
    return (_host_ist_lokal(request)
            and request.headers.get("sec-fetch-site", "").lower() == "same-origin")


# Kennungen, deren Form im Code nachweislich inhaltsfrei ist (Sicherheitsbefund 24.11.2026,
# Kennungen koennen Inhalt tragen, etwa Cluster "topic:<Thema>"). Nur diese gehen ausserhalb der
# Ansicht unveraendert hinaus; alle anderen werden durch undurchsichtige ersetzt.
#   Plan:     plan_<hex> (action_systems), shortcut_/ideen_/lesen_/sales_/recherche_<ms>
#             (introspection, recherche_bubble), fenster-/augen-<ms>-<nr> (desktop_*);
#             recherche_<job_id> nur, wenn job_id selbst hex/Ziffern ist.
#   Dispatch: disp_<hex10> (DecisionGraph.upsert_dispatch)
#   Satz/Entscheidung: satz:<trace_id>, ent_<trace_id> (DecisionGraph._entscheidung_teil),
#             nur wenn trace_id aus hex, Ziffern und Bindestrichen besteht
#   Bereich:  bereich:<App-Kennung> (entscheidung_graph._kennung, Registry-Kennungen)
# Cluster, Hops (<plan>:<step_id>), Werkzeugaufrufe (<hop>::<seq>::<tool>) und alle
# Kanten-Kennungen werden immer ersetzt.
# Die Kennung eines Satzes hat zwei Formen, beide inhaltsfrei: die UUID, die die App mitschickt,
# und "tr_" mit zwoelf Hex-Zeichen, die multihop_execute selbst vergibt, wenn keine mitkommt.
# Bis 01.12.2026 stand hier nur die erste; die Satz-Route antwortete dann fuer zwei von drei
# Saetzen mit 400, und ausserhalb der Ansicht wurden deren Kennungen ersetzt.
_SPUR = r"(?:tr_[0-9a-f]{12}|[0-9a-f][0-9a-f-]{5,63})"
_INHALTSFREIE_KENNUNG = re.compile(
    r"^(?:"
    r"plan_[0-9a-f]{8,32}"
    r"|(?:shortcut_|ideen_|lesen_|sales_|recherche_)[0-9]{6,16}"
    r"|(?:fenster|augen)-[0-9]{1,16}-[0-9]{1,6}"
    r"|disp_[0-9a-f]{10}"
    r"|satz:" + _SPUR + r"|ent_" + _SPUR +
    r"|bereich:[a-z][a-z0-9_-]{0,31}"
    r")$"
)
_KENNUNG_SCHLUESSEL = secrets.token_bytes(16)  # je Prozess: stabil zwischen Abfragen


def _undurchsichtig(kennung: Any) -> str:
    """Kennung unveraendert, wenn ihre Form inhaltsfrei ist, sonst ein kurzer HMAC (stabil
    innerhalb des Prozesses, damit die Ansicht Knoten ueber Abfragen hinweg wiedererkennt)."""
    text = str(kennung if kennung is not None else "")
    if _INHALTSFREIE_KENNUNG.match(text):
        return text
    return "k" + hmac.new(_KENNUNG_SCHLUESSEL, text.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def _ohne_text(out: Any) -> Any:
    """Die Antwort nur mit erlaubten Feldern je Knotenart; Beschriftungen neu gebaut;
    Kennungen mit moeglichem Inhalt durch undurchsichtige ersetzt (Kanten entsprechend)."""
    if not isinstance(out, dict):
        return {"connected": False, "nodes": [], "edges": [], "text_ausgeblendet": True}
    knoten = []
    for n in out.get("nodes") or []:
        roh = n.get("data") if isinstance(n, dict) and isinstance(n.get("data"), dict) else {}
        typ = roh.get("type")
        daten: Dict[str, Any] = {"id": roh.get("id"), "type": typ}
        for feld in _SICHERE_FELDER.get(str(typ), ()):
            if feld in roh:
                daten[feld] = roh[feld]
        daten["label"] = _sichere_beschriftung(typ, daten)
        neu = _undurchsichtig(daten["id"])
        if neu != daten["id"] and typ == "bereich":
            daten["label"] = "Bereich"
        daten["id"] = neu
        if "trace_id" in daten:
            spur = str(daten["trace_id"])
            daten["trace_id"] = spur if re.fullmatch(_SPUR, spur) else _undurchsichtig(spur)
        knoten.append({"data": daten})
    kanten = []
    for e in out.get("edges") or []:
        roh = e.get("data") if isinstance(e, dict) and isinstance(e.get("data"), dict) else {}
        kante = {k: roh[k] for k in _SICHERE_KANTENFELDER if k in roh}
        if "id" in kante:
            kante["id"] = "e" + _undurchsichtig("kante\x00" + str(kante["id"]))[1:]
        for seite in ("source", "target"):
            if seite in kante:
                kante[seite] = _undurchsichtig(kante[seite])
        kanten.append({"data": kante})
    erlaubt = {k: out[k] for k in ("connected", "neo4j_connected", "abfrage_fehler", "stats") if k in out}
    return {**erlaubt, "nodes": knoten, "edges": kanten, "text_ausgeblendet": True}

# ── Ein Ereignis je Satz (Gehirn-Plan Schritt 2a): der Vertrag ────────────────────────────

# ── Etagen-Ansicht: Zeilen je Satz (Entwurf 01.12.2026, Baustufe A) ───────────────────────
_SPUR_FORM = re.compile(_SPUR)       # immer mit fullmatch: "$" liesse ein Zeilenende am Schluss durch
_ETAGEN_FENSTER_S = (60, 604800)      # eine Minute bis sieben Tage (so lange lebt ein Knoten)
_ETAGEN_LIMIT = (1, 5000)


def _ganze_zahl(wert: Any, vorgabe: int, grenzen: tuple) -> int:
    try:
        return max(grenzen[0], min(int(float(wert)), grenzen[1]))
    except (TypeError, ValueError, OverflowError):
        return vorgabe


# Erlaubnisliste fuer eine Zeile ausserhalb der Ansicht: nur diese Felder gehen unveraendert
# hinaus (Zahlen, feste Woerter, Kennungen des Gehirns - dieselben wie in _SICHERE_FELDER).
# Alles andere faellt weg, auch Felder, die spaeter dazukommen.
_ZEILE_SICHER = ("ts", "laenge", "weg", "stufe", "etage", "ausgang", "ok", "dauer_ms", "bereich_quelle",
                 "faehigkeit", "schritte", "stufen_etage", "stufen_station", "stufen_ms", "urteil",
                 "wusste", "eingabe_art", "kontext_hinweise", "rueckmeldung_laenge", "hop_anzahl", "hop_ms",
                 # Baustufe B: Stand des Bereichs, ein festes Wort (offen, laeuft, fertig, gescheitert).
                 "bereich_stand")
# Bereich und Reiter koennen ein Name sein, den der Aufrufer mitgeschickt hat (unbekannte Namen
# reicht core/bereiche.py durch). Hinaus gehen sie nur in der Form einer Kennung.
_KENNUNG_FORM = re.compile(r"[a-z][a-z0-9_-]{0,31}")
_WERKZEUG_SICHER = ("tool", "kind", "mcp_server", "elapsed_ms", "incomplete", "approval_status", "risk_level")


def _nur_kennung(wert: Any) -> Optional[str]:
    return wert if isinstance(wert, str) and _KENNUNG_FORM.fullmatch(wert) else None


def _zeile_ohne_text(zeile: Dict[str, Any]) -> Dict[str, Any]:
    """Dieselben Schluessel, aber nur Erlaubtes: ohne Satzanfang und Rueckmeldung; Bereich, Reiter
    und Soll-Bereich nur in der Form einer Kennung; die Kennung des Satzes und des Plans
    undurchsichtig, wenn ihre Form Inhalt tragen koennte."""
    sicher: Dict[str, Any] = {k: zeile.get(k) for k in _ZEILE_SICHER}
    sicher["text"] = None
    sicher["rueckmeldung"] = None
    sicher["reiter"] = _nur_kennung(zeile.get("reiter"))
    sicher["bereich"] = _nur_kennung(zeile.get("bereich"))
    sicher["soll_bereich"] = _nur_kennung(zeile.get("soll_bereich")) or ""
    spur = str(zeile.get("trace_id") or "")
    sicher["trace_id"] = spur if _SPUR_FORM.fullmatch(spur) else _undurchsichtig(spur)
    plan = zeile.get("plan_id")
    sicher["plan_id"] = _undurchsichtig(plan) if plan else None
    return sicher


def etagen_antwort(daten: Any, *, darf_text: bool, fenster_s: int, verbunden: bool) -> Dict[str, Any]:
    """Die Antwort von /api/decision_graph/etagen aus ``DecisionGraph.etagen_zeilen``.

    ``gesamt`` = Saetze im Fenster (None, wenn unbekannt), ``geliefert`` = Zeilen in der Antwort.
    Ohne Texterlaubnis gehen weder Satzanfang noch Rueckmeldung hinaus, nur ihre Laengen."""
    roh = daten.get("zeilen") if isinstance(daten, dict) and isinstance(daten.get("zeilen"), list) else []
    zeilen = [z for z in roh if isinstance(z, dict)]
    if not darf_text:
        zeilen = [_zeile_ohne_text(z) for z in zeilen]
    gesamt = daten.get("gesamt") if isinstance(daten, dict) else None
    return {
        "connected": bool(verbunden),
        "quelle": (daten.get("quelle") if isinstance(daten, dict) else None) or "keine",
        "gesamt": gesamt if isinstance(gesamt, int) and not isinstance(gesamt, bool) else None,
        "geliefert": len(zeilen),
        "fenster_s": int(fenster_s),
        "text_ausgeblendet": not darf_text,
        "zeilen": zeilen,
    }


@router.get("/api/decision_graph/etagen")
async def decision_graph_etagen(request: Request, seit_s: str = "86400", limit: str = "2000"):
    """Je Satz eine Zeile fuer die Etagen-Ansicht, bis sieben Tage zurueck.

    Anders als /api/decision_graph/query (hoechstens die 50 neuesten Saetze von heute) nennt
    die Antwort, wie viele Saetze das Fenster hat und wie viele geliefert sind."""
    fenster = _ganze_zahl(seit_s, 86400, _ETAGEN_FENSTER_S)
    grenze = _ganze_zahl(limit, 2000, _ETAGEN_LIMIT)
    darf_text = _ansicht_darf_text(request)
    dg = getattr(request.app.state, "decision_graph", None)
    if dg is None:
        return JSONResponse(etagen_antwort(None, darf_text=darf_text, fenster_s=fenster, verbunden=False))
    import asyncio as _asyncio

    try:
        daten = await _asyncio.get_running_loop().run_in_executor(
            None, dg.etagen_zeilen, time.time() - fenster, grenze)
    except Exception as e:  # noqa: BLE001 - der Fehlertext kann Inhalt tragen und geht nicht hinaus
        logger.warning(f"[etagen] Abfrage gescheitert: {type(e).__name__}")
        return JSONResponse({"error": "Abfrage gescheitert"}, status_code=503)
    return JSONResponse(etagen_antwort(daten, darf_text=darf_text, fenster_s=fenster,
                                       verbunden=bool(getattr(dg, "_connected", False))))


_ABDECKUNG_ZAHLEN = ("auftraege", "beobachtet", "aufgezeichnet", "nicht_gemeldet")


def _abdeckung_ohne_text(bereiche: Any) -> List[Dict[str, Any]]:
    """Die Abdeckung ohne Texterlaubnis: Bereichsnamen nur in der Form einer Kennung, sonst
    ``unbekannt`` (wie Bereich und Reiter in /etagen). Eintraege, die danach gleich heissen,
    werden zusammengezaehlt: die Leiste zeigt je Name genau einen Eintrag. Reihenfolge wie geliefert."""
    zusammen: Dict[str, Dict[str, Any]] = {}
    for b in bereiche if isinstance(bereiche, list) else []:
        if not isinstance(b, dict):
            continue
        name = _nur_kennung(b.get("bereich")) or "unbekannt"
        ziel = zusammen.setdefault(name, {"bereich": name, **{k: 0 for k in _ABDECKUNG_ZAHLEN}})
        for k in _ABDECKUNG_ZAHLEN:
            wert = b.get(k)
            if isinstance(wert, int) and not isinstance(wert, bool):
                ziel[k] += wert
    return list(zusammen.values())


@router.get("/api/decision_graph/abdeckung")
async def decision_graph_abdeckung(request: Request, seit_s: str = "604800"):
    """Stufe 1: je Bereich, wie viele Auftraege im Fenster Schritte gemeldet haben (beobachtet,
    aufgezeichnet, nicht gemeldet). Nur Bereichsnamen und Zahlen. Ein Bereich kann aber ein Name
    sein, den der Aufrufer mitgeschickt hat: ohne Texterlaubnis geht er nur als Kennung hinaus
    (``_abdeckung_ohne_text``)."""
    fenster = _ganze_zahl(seit_s, 604800, _ETAGEN_FENSTER_S)
    darf_text = _ansicht_darf_text(request)
    dg = getattr(request.app.state, "decision_graph", None)
    if dg is None:
        return JSONResponse({"connected": False, "quelle": "keine", "fenster_s": fenster, "bereiche": []})
    import asyncio as _asyncio

    try:
        daten = await _asyncio.get_running_loop().run_in_executor(None, dg.spur_abdeckung, time.time() - fenster)
    except Exception as e:  # noqa: BLE001 - der Fehlertext kann Inhalt tragen und geht nicht hinaus
        logger.warning(f"[abdeckung] Abfrage gescheitert: {type(e).__name__}")
        return JSONResponse({"error": "Abfrage gescheitert"}, status_code=503)
    bereiche = daten.get("bereiche") or []
    return JSONResponse({"connected": bool(getattr(dg, "_connected", False)),
                         "quelle": daten.get("quelle") or "keine", "fenster_s": fenster,
                         "bereiche": bereiche if darf_text else _abdeckung_ohne_text(bereiche)})


_SPUR_FRISCH_ZEIT_S = 2.0
_SPUR_NICHT_FRISCH = "Stand nicht frisch abrufbar"


def _spur_frisch(baum: Dict[str, Any], trace_id: str) -> str:
    """Baustufe B: Hat der Satz Auftraege in der Auftragstabelle (oder wurde er angenommen und hat
    noch keine Spur), ihren Stand jetzt aus der Tabelle holen und in ``baum`` zeigen - auch wenn
    alle gespeicherten Spuren fertig sind: ein White Paper legt unter demselben Satz weitere
    Auftraege an. Gespeichert wird hier nichts; das tut der Nachfasser. Wartet hoechstens
    ``_SPUR_FRISCH_ZEIT_S``. Gibt den Hinweis fuer die Ansicht zurueck ("" = frisch oder nicht noetig)."""
    spuren = baum.get("bereichs_spur")
    zeile = baum.get("zeile") or {}
    aus_tabelle = any(s.get("quelle") in ("auftragstabelle", "coding_dienst", "mirofish_dienst")
                      for s in spuren or [] if isinstance(s, dict))
    if not aus_tabelle and not (spuren is None and zeile.get("ausgang") == "angenommen"):
        return ""
    try:
        from core import agent_auftraege, bereichs_spur
        from core import frist as _frist

        tabelle = agent_auftraege.tabelle_aus_umgebung()
        if tabelle is None or not hasattr(tabelle, "zu_satz"):
            return _SPUR_NICHT_FRISCH

        def lesen():
            try:
                return tabelle.zu_satz(trace_id)
            except Exception:  # noqa: BLE001 - der Fehlertext geht nicht hinaus
                return None

        zeilen, fertig = _frist.mit_frist(lesen, _SPUR_FRISCH_ZEIT_S, vorgabe=None, name="spur_frisch")
        if not fertig or not isinstance(zeilen, list):
            return _SPUR_NICHT_FRISCH
        frische = bereichs_spur.frisch(spuren, zeilen)
        baum["bereichs_spur"] = frische or None
        if frische:
            letzter = frische[-1].get("stand")
            zeile["bereich_stand"] = letzter if letzter in bereichs_spur.STAENDE else ""
        return ""
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[etagen] frischer Stand nicht gelesen: {type(e).__name__}")
        return _SPUR_NICHT_FRISCH


_SPUR_IDEEN_FEHLEN = "Änderungen der Ideen nicht abrufbar"


def _spur_ideen(baum: Dict[str, Any]) -> str:
    """Baustufe B: Hat der Satz ueber die Werkzeuge der Ideen gearbeitet, die Aenderungen an der
    Datenbank lesen (Tabelle ideen_aenderungen, Gruppe = Plan-Kennung) und als Spur zeigen. Nur
    Vorgang und Tabelle, kein Inhalt. Gespeichert wird nichts. Ohne Aenderungen keine Spur."""
    zeile = baum.get("zeile") or {}
    plan_id = zeile.get("plan_id")
    if not isinstance(plan_id, str) or not plan_id:
        return ""
    if not (plan_id.startswith(("ideen_", "shortcut_")) or zeile.get("bereich") == "ideas"):
        return ""
    spuren = baum.get("bereichs_spur") or []
    if any(isinstance(s, dict) and s.get("quelle") == "ideen_aenderungen" for s in spuren):
        return ""
    try:
        from core import bereichs_spur, zurueck_vorsicht
        from core import frist as _frist
        from core.supabase_ideas_client import SupabaseIdeasClient

        gruppe = SupabaseIdeasClient._aenderung_id_sauber(plan_id)
        if not gruppe:
            return ""
        zeilen, fertig = _frist.mit_frist(lambda: zurueck_vorsicht.aenderungen_der_gruppe(gruppe),
                                          _SPUR_FRISCH_ZEIT_S, vorgabe=None, name="spur_ideen")
        if not fertig or zeilen is None:
            return _SPUR_IDEEN_FEHLEN
        neu = bereichs_spur.aus_ideen(plan_id, zeilen)
        if neu is not None:
            alle = [s for s in spuren if isinstance(s, dict)] + [neu]
            alle.sort(key=lambda s: s.get("begonnen") if isinstance(s.get("begonnen"), (int, float)) else 0.0)
            baum["bereichs_spur"] = alle
        return ""
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[etagen] Aenderungen der Ideen nicht gelesen: {type(e).__name__}")
        return _SPUR_IDEEN_FEHLEN


_SPUREN_GEZEIGT = 8


def _spur_kappen(baum: Dict[str, Any]) -> str:
    """Gezeigt werden die juengsten ``_SPUREN_GEZEIGT`` Spuren. Hat der Satz mehr Auftraege, sagt
    der Hinweis, wie viele es sind (nur Zahlen)."""
    spuren = [s for s in baum.get("bereichs_spur") or [] if isinstance(s, dict)]
    bekannt = baum.get("bereichs_spur_gesamt")
    gesamt = max(bekannt if isinstance(bekannt, int) and not isinstance(bekannt, bool) else 0, len(spuren))
    baum["bereichs_spur_gesamt"] = gesamt
    if len(spuren) > _SPUREN_GEZEIGT:
        baum["bereichs_spur"] = spuren[-_SPUREN_GEZEIGT:]
    gezeigt = min(len(spuren), _SPUREN_GEZEIGT)
    return f"Nur die jüngsten {gezeigt} von {gesamt} Aufträgen" if gesamt > gezeigt else ""


def _spur_ergaenzen(baum: Dict[str, Any], trace_id: str) -> str:
    """Staende frisch aus der Tabelle, die Aenderungen der Ideen und die Zahl der Auftraege; die
    Hinweise aller drei, mit " · "."""
    hinweise = [_spur_frisch(baum, trace_id), _spur_ideen(baum)]
    try:
        hinweise.append(_spur_kappen(baum))
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[etagen] Spuren nicht gezaehlt: {type(e).__name__}")
    # Spuren, die erst hier gebaut wurden (Ideen, frische Tabellenzeilen), haben noch keine
    # Herkunft; eine aus gespeicherten Daten berechnete bleibt, wie sie ist.
    try:
        from core import bereichs_spur

        for s in baum.get("bereichs_spur") or []:
            if isinstance(s, dict) and "herkunft" not in s:
                s["herkunft"] = bereichs_spur.herkunft(s)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[etagen] Herkunft nicht gesetzt: {type(e).__name__}")
    return " · ".join(h for h in hinweise if h)


def satz_antwort(baum: Dict[str, Any], *, darf_text: bool, spur_hinweis: str = "") -> Dict[str, Any]:
    """Die Antwort von /api/decision_graph/satz/{trace_id} aus ``DecisionGraph.satz_baum``.
    Ohne Texterlaubnis: Zeile ohne Satzanfang und Rueckmeldung, Kennungen undurchsichtig."""
    if darf_text:
        out = dict(baum)
        out["text_ausgeblendet"] = False
        out["spur_hinweis"] = spur_hinweis
        return out
    # Ausserhalb der Ansicht wird die Antwort aus Erlaubtem neu gebaut; unbekannte Schluessel des
    # Baums fallen weg. Die Kennung eines Schritts waehlt das Planer-Modell und kann Inhalt tragen,
    # sie wird immer durch die Nummer ersetzt. Die Spur des Bereichs (Baustufe B) traegt Meldungen
    # des Agenten und geht ausserhalb nie hinaus.
    plan = baum.get("plan")
    return {
        "zeile": _zeile_ohne_text(baum.get("zeile") or {}),
        "plan": ({"id": _undurchsichtig(plan.get("id")), "ok": plan.get("ok"),
                  "hop_count": plan.get("hop_count"), "ts": plan.get("ts")} if isinstance(plan, dict) else None),
        "schritte": [
            {"step_id": f"s{nr}", "capability": s.get("capability"), "target": s.get("target"),
             "ok": s.get("ok"), "elapsed_s": s.get("elapsed_s"),
             "werkzeuge": [{k: w.get(k) for k in _WERKZEUG_SICHER}
                           for w in (s.get("werkzeuge") or []) if isinstance(w, dict)]}
            for nr, s in enumerate((x for x in (baum.get("schritte") or []) if isinstance(x, dict)), start=1)],
        "bereichs_spur": None,
        "spur_hinweis": "",
        "text_ausgeblendet": True,
    }


@router.get("/api/decision_graph/satz/{trace_id}")
async def decision_graph_satz(request: Request, trace_id: str):
    """Ein Satz mit seinem Baum (Entscheidung, Plan, Schritte, Werkzeugaufrufe) fuer die flache
    Ansicht. 400 bei einer Kennung in falscher Form, 404 wenn unbekannt, 503 bei einem Fehler."""
    if not _SPUR_FORM.fullmatch(trace_id or ""):
        return JSONResponse({"error": "Kennung in falscher Form"}, status_code=400)
    dg = getattr(request.app.state, "decision_graph", None)
    if dg is None:
        return JSONResponse({"error": "unbekannt"}, status_code=404)
    import asyncio as _asyncio

    try:
        baum = await _asyncio.get_running_loop().run_in_executor(None, dg.satz_baum, trace_id)
    except Exception as e:  # noqa: BLE001 - der Fehlertext kann Inhalt tragen und geht nicht hinaus
        logger.warning(f"[etagen] Satz-Abfrage gescheitert: {type(e).__name__}")
        return JSONResponse({"error": "Abfrage gescheitert"}, status_code=503)
    if baum is None:
        return JSONResponse({"error": "unbekannt"}, status_code=404)
    darf_text = _ansicht_darf_text(request)
    hinweis = ""
    if darf_text:       # ausserhalb der Ansicht geht die Spur nicht hinaus, also wird auch nicht gelesen
        hinweis = await _asyncio.get_running_loop().run_in_executor(None, _spur_ergaenzen, baum, trace_id)
    return JSONResponse(satz_antwort(baum, darf_text=darf_text, spur_hinweis=hinweis))


@router.get("/api/satz/schema")
async def satz_schema():
    """Der Vertrag fuer Ereignis und Entscheidung als JSON-Schema (core/satz_ereignis.py).
    Dieselbe Fassung liegt als Datei unter vertrag/satz_ereignis.v1.json fuer die App."""
    from core import satz_ereignis as _se

    return JSONResponse(_se.schema())


# ── Messlatte (Gehirn-Plan Schritt 1): Urteil je Satz und die Zahlen dazu ─────────────────

def _messlatte_bereiche() -> list:
    """Die Bereiche, die als Soll waehlbar sind: dieselben, die das Zuordnen kennt."""
    try:
        from core.verstehen import SPACES

        return sorted(SPACES)
    except Exception:  # noqa: BLE001
        return []


@router.post("/api/entscheidung/{trace_id}/urteil")
async def entscheidung_urteil(trace_id: str, request: Request):
    """Der Betreiber markiert einen Satz als richtig oder falsch (core/urteil.py).

    Body: {urteil: "richtig" | "falsch" | "", soll_bereich?, soll_faehigkeit?}. Leeres Urteil
    nimmt es zurueck. Schreibt nur aus der Brain-Ansicht selbst: lokaler Rechnername und
    gleicher Ursprung, wie beim Satztext (``_host_ist_lokal``) - sonst 403. Die Antwort
    enthaelt nie Text.
    """
    from core import urteil as _urteil

    if not (_host_ist_lokal(request)
            and request.headers.get("sec-fetch-site", "").lower() == "same-origin"):
        return JSONResponse({"ok": False, "error": "nur aus der Brain-Ansicht"}, status_code=403)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "invalid JSON body"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"ok": False, "error": "invalid JSON body"}, status_code=400)
    try:
        geprueft = _urteil.pruefen(trace_id, body.get("urteil"), body.get("soll_bereich"),
                                   body.get("soll_faehigkeit"), bereiche=_messlatte_bereiche() or None)
    except _urteil.Ungueltig as e:
        return JSONResponse({"ok": False, "error": f"ungueltig: {e}"}, status_code=400)
    dg = getattr(request.app.state, "decision_graph", None)
    import asyncio as _asyncio

    def _schreiben() -> Dict[str, Any]:
        entscheidung = dg.entscheidung_lesen(trace_id) if dg is not None else None
        _urteil.speichern(geprueft, entscheidung)
        am_knoten = bool(dg.urteil_setzen(trace_id, geprueft["urteil"], geprueft["soll_bereich"])) \
            if dg is not None else False
        return {"ok": True, "urteil": geprueft["urteil"], "soll_bereich": geprueft["soll_bereich"],
                "entscheidung_bekannt": entscheidung is not None, "am_knoten": am_knoten}

    try:
        return JSONResponse(await _asyncio.to_thread(_schreiben))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[messlatte] Urteil nicht gespeichert: {type(e).__name__}")
        return JSONResponse({"ok": False, "error": "nicht gespeichert"}, status_code=500)


@router.get("/api/messlatte")
async def messlatte(request: Request, tage: float = 7.0):
    """Die Tafel der Messlatte: Trefferquote aus den Urteilen, Ausgaenge und Zeiten je Etage aus
    den Entscheidungen der letzten ``tage`` Tage. Nur Zaehlungen und Kennungen, kein Text."""
    from core import urteil as _urteil

    tage = max(0.04, min(float(tage), 90.0))
    seit = time.time() - tage * 86400
    dg = getattr(request.app.state, "decision_graph", None)
    import asyncio as _asyncio

    def _rechnen() -> Dict[str, Any]:
        quelle = dg.entscheidungen_messlatte(seit) if dg is not None else {"quelle": "keine", "zeilen": []}
        out = _urteil.zahlen(_urteil.lesen(), quelle.get("zeilen") or [], seit_ts=seit)
        out.update({"tage": tage, "quelle": quelle.get("quelle"), "bereiche": _messlatte_bereiche()})
        return out

    try:
        return JSONResponse(await _asyncio.to_thread(_rechnen))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[messlatte] Zahlen nicht berechnet: {type(e).__name__}")
        return JSONResponse({"error": "nicht berechnet"}, status_code=500)


@router.get("/api/decision_graph/stats")
async def decision_graph_stats(request: Request):
    """Phase 8.B — counts per label + connection state."""
    dg = getattr(request.app.state, "decision_graph", None)
    if dg is None:
        return JSONResponse({"connected": False})
    out = dg.stats()
    # Routing-Papier 24.11.2026: Schreiber je Satz (gemeldet/geschrieben/verworfen/fehler).
    from core.entscheidung_graph import zaehler as _entscheidung_zaehler

    out["entscheidung_schreiber"] = _entscheidung_zaehler(dg)
    from core import weiche as _weiche

    out["weiche_schatten"] = dict(_weiche._SCHATTEN.zaehler) if _weiche._SCHATTEN is not None else {}
    # Schritt 2c: je Teil des Ereignisses, wie oft er da war, zu spaet kam oder scheiterte.
    from core import satz_ergaenzen as _ergaenzen

    out["satz_ergaenzen"] = {"an": _ergaenzen.an(), "zeit_s": _ergaenzen.zeitgrenze_s(),
                             "teile": {t: dict(z) for t, z in _ergaenzen.zaehler.items()}}
    # Zeitlimits im Plan-Ausfuehrer (core/frist.py): je Stelle fertig, zu spaet, uebersprungen.
    from core import frist as _frist

    out["fristen"] = {name: dict(z) for name, z in _frist.zaehler.items()}
    # Schutzschalter des Einbettungs-Zugangs und Stand der Werkzeug-Matrix. Nur lesen:
    # es wird hier weder ein Zugang angelegt noch ein Bau angestossen.
    try:
        from core import qdrant_kg as _kg_modul
        from core import tool_scope_selector as _tss

        _zugang = _kg_modul.Embedder._instance
        out["einbetten"] = _zugang.stand() if _zugang is not None else {}
        _auswahl = _tss._SELECTOR
        out["werkzeug_matrix"] = _auswahl.stand() if _auswahl is not None else {}
    except Exception:  # noqa: BLE001
        out["einbetten"], out["werkzeug_matrix"] = {}, {}
    return JSONResponse(out)


@router.get("/api/weiche/vergleich")
async def weiche_vergleich(seit_h: Optional[float] = None, beispiele: int = 10):
    """Routing-Papier Schritt 2: Wo weicht die Weiche (Schattenbetrieb) vom heutigen Weg ab?

    Liest data/weiche_schatten.jsonl. Nur Zaehlungen, Kennungen und Punkte, kein Satztext.
    """
    from core import weiche as _weiche

    seit_ts = time.time() - float(seit_h) * 3600 if seit_h and seit_h > 0 else None
    return JSONResponse(_weiche.bericht(seit_ts=seit_ts, beispiele=max(0, min(int(beispiele), 100))))


# ── Phase 9.0.4: Approval-Gate endpoints ──────────────────────────


@router.post("/api/approvals/{tool_call_id}")
async def approve_tool_call(tool_call_id: str, request: Request):
    """Phase 9.0.4 — user clicks Approve/Deny in the UI modal. Body:
        {"decision": "approve" | "deny"}
    Stores decision in-memory + writes approval_status to Neo4j ToolCall."""
    ag = getattr(request.app.state, "approval_gate", None)
    if ag is None:
        return JSONResponse({"error": "approval_gate not loaded"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        body = {}
    decision = (body.get("decision") or "").strip().lower()
    if decision not in ("approve", "deny"):
        return JSONResponse({"error": "decision must be 'approve' or 'deny'"}, status_code=400)
    out = ag.submit(tool_call_id, decision)
    return JSONResponse(out)


@router.get("/api/approvals/stats")
async def approvals_stats(request: Request):
    """Phase 9.0.4 — counts of approved/denied/requested decisions."""
    ag = getattr(request.app.state, "approval_gate", None)
    if ag is None:
        return JSONResponse({"loaded": False})
    return JSONResponse({"loaded": True, **ag.stats_dict()})


@router.post("/api/decision_graph/prune")
async def decision_graph_prune(request: Request, older_than_s: float = 604800):
    """Phase 8.B — drop ancient nodes. Default TTL 7d."""
    dg = getattr(request.app.state, "decision_graph", None)
    if dg is None:
        return JSONResponse({"error": "decision_graph not loaded"}, status_code=503)
    import asyncio as _asyncio
    loop = _asyncio.get_running_loop()
    out = await loop.run_in_executor(None, dg.prune, float(older_than_s))
    return JSONResponse(out)


# ── Phase 8.3: Self-Steerer endpoints ───────────────────────────────


@router.get("/api/self_steer/stats")
async def self_steer_stats(request: Request):
    """Phase 8.3 — autonomous-dispatch counters + last decision."""
    ss = getattr(request.app.state, "self_steerer", None)
    if ss is None:
        return JSONResponse({"loaded": False})
    return JSONResponse({"loaded": True, **ss.stats_dict()})


@router.post("/api/self_steer/tick_now")
async def self_steer_tick_now(request: Request):
    """Phase 8.3 — manual scan-and-dispatch (skip 30s wait)."""
    ss = getattr(request.app.state, "self_steerer", None)
    if ss is None:
        return JSONResponse({"error": "self_steerer not loaded"}, status_code=503)
    import asyncio as _asyncio
    loop = _asyncio.get_running_loop()
    out = await loop.run_in_executor(None, ss.tick_once)
    return JSONResponse(out)


@router.post("/api/self_steer/reload_mappings")
async def self_steer_reload(request: Request):
    """Phase 8.3 — reload cluster_capabilities.yaml live (no Brain restart)."""
    ss = getattr(request.app.state, "self_steerer", None)
    if ss is None:
        return JSONResponse({"error": "self_steerer not loaded"}, status_code=503)
    n = ss.reload_mappings()
    return JSONResponse({"ok": True, "mappings_loaded": n})


@router.get("/api/multihop/busy")
async def multihop_busy(request: Request):
    """Phase 6.14.1 — is a plan currently running? UI uses this to
    enable/disable the Plan+Execute button. Cheap check."""
    pe = getattr(request.app.state, "plan_executor", None)
    if pe is None:
        return JSONResponse({"loaded": False, "busy": False})
    return JSONResponse({"loaded": True, **pe.busy_status()})


@router.get("/api/multihop/stats")
async def multihop_stats(request: Request):
    """Phase 6 — combined counters from advisor, planner, executor, synthesizer."""
    state = request.app.state
    out: Dict[str, Any] = {"loaded": False}
    parts: Dict[str, Any] = {}
    adv = getattr(state, "multihop_advisor", None)
    if adv is not None:
        parts["advisor"] = adv.stats_dict()
    pl = getattr(state, "multihop_planner", None)
    if pl is not None:
        parts["planner"] = pl.stats_dict()
    pe = getattr(state, "plan_executor", None)
    if pe is not None:
        parts["executor"] = pe.stats_dict()
    syn = getattr(state, "final_synthesizer", None)
    if syn is not None:
        parts["synthesizer"] = syn.stats_dict()
    if parts:
        out = {"loaded": True, **parts}
    return JSONResponse(out)


@router.post("/api/multihop/plan")
async def multihop_plan_only(request: Request):
    """Phase 6 — produce a plan without executing it. Body: {intent}."""
    pl = getattr(request.app.state, "multihop_planner", None)
    if pl is None:
        return JSONResponse({"error": "planner not loaded"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    intent = (body.get("intent") or body.get("message") or "").strip()
    if not intent:
        return JSONResponse({"error": "intent required"}, status_code=400)

    # Phase 11.T.4 — prefer the async path so we don't burn a threadpool
    # worker on the LLM round-trip. Falls back to threadpool wrapper only
    # if planner instance predates the aplan() addition.
    aplan = getattr(pl, "aplan", None)
    if aplan is not None:
        plan = await aplan(intent)
    else:
        import asyncio as _asyncio
        loop = _asyncio.get_running_loop()
        plan = await loop.run_in_executor(None, pl.plan, intent)
    if plan is None:
        return JSONResponse({"ok": False, "error": pl.stats_dict().get("last_error")})
    return JSONResponse({"ok": True, "plan": plan.to_dict()})


# ─── Phase 11.Q2 — Capability-Router shortcut helper ───────────────────

# Multi-action signal: count distinct command-verbs. Two+ verbs = LLM path
# (multi-hop plan). One verb = single-action, eligible for shortcut.
_SHORTCUT_VERB_RE = re.compile(
    # Note: "format" is BOTH a verb and a common noun ("table-format",
    # "the format of"). Excluded from multi-action detection — better
    # to under-count and shortcut more often than to over-count and
    # send everything to LLM.
    r"\b(create|delete|remove|add|update|find|search|list|show|"
    r"connect|disconnect|trenne|verbinde|wandle|mach(?:e)?|"
    r"erstelle|leg(?:e)?|loesche|lösche|"
    r"benenne|umbenenne|geh|enter|verlasse|exit|"
    r"explain|erklaere|erkläre|expand|erweitere|"
    r"score|rate|bewerte|evaluate|analyze|analysiere|untersuche|"
    r"rebuild|regenerate|reindex)\b",
    re.IGNORECASE,
)


def _looks_like_multi_action(intent_lower: str) -> bool:
    """Heuristic: ≥2 distinct command-verbs → multi-action (use LLM).
    Note: 'und' between items (e.g. 'trenne A und B') is single-action,
    so we count verbs, not 'und' occurrences."""
    # E3 (task-brain-0019): präzise Multi-Verb-Erkennung (Kommando-Position +
    # Sequenz-Ellipse, core/multi_verb) ZUSÄTZLICH zu den alten Heuristiken —
    # strikt konservativer: es wird nur MEHR an den Planner deferiert, nie
    # weniger. Ab zwei unabhängigen Verben darf der 1-Hop-Shortcut nie greifen.
    try:
        from core.multi_verb import is_multi_verb
        if is_multi_verb(intent_lower):
            return True
    except Exception as e:  # noqa: BLE001 — Gate darf den Shortcut nie 500'en
        logger.debug(f"[shortcut] multi_verb check failed: {e}")
    verbs = set(_SHORTCUT_VERB_RE.findall(intent_lower))
    if len(verbs) >= 2:
        return True
    if " then " in intent_lower or " dann " in intent_lower:
        return True
    if intent_lower.count(",") >= 2:  # "A, B, C" style batch
        return True
    if ";" in intent_lower:
        return True
    return False


def _extract_arg_template(intent: str, capability: str) -> str:
    """Extract the most plausible argument from the intent string.
    Quoted spans win; otherwise prefer last capitalised/identifier-like
    token. Returns empty string when we can't find a candidate."""
    # 1. Quoted span ("foo bar" or 'foo bar')
    qm = re.search(r"['\"]([^'\"]+)['\"]", intent)
    if qm:
        return qm.group(1).strip()
    # 2. Last capitalised or underscore-containing token
    tokens = re.findall(r"\b[\w_-]+\b", intent)
    if not tokens:
        return ""
    for tok in reversed(tokens):
        if tok and (tok[0].isupper() or "_" in tok):
            # Skip stop-words even if capitalised
            if tok.lower() in {"a", "an", "the", "und", "and", "die", "der", "das"}:
                continue
            return tok
    # 3. Fall back to last token
    return tokens[-1]


OFFENE_BUBBLE_OHNE_WEG = object()  # Marke: zustandsabhaengig, Bubble offen, kein fester Weg


def _try_capability_shortcut(state, intent: str, kontext: Any = None):
    """Phase 11.Q2 — try to short-circuit the LLM planner for trivial
    single-action intents.

    Returns a `Plan` object on success, `None` to fall through to the
    LLM planner. Never raises (wraps everything in try/except).

    Strategy:
      - Multi-action intents (verb count ≥ 2) → None (use LLM)
      - Capability-Router regex match + is_direct → 1-hop plan
      - Anything else → None (LLM gets a chance to disambiguate)
    """
    cr = getattr(state, "capability_router", None)
    if cr is None:
        return None

    intent_lower = intent.lower()
    if _looks_like_multi_action(intent_lower):
        logger.debug(f"[shortcut] multi-action intent, deferring to LLM: {intent!r}")
        return None

    # Route via capability-router
    try:
        m = cr.route(intent)
    except Exception as e:
        logger.warning(f"[shortcut] cr.route crashed: {e}")
        return None
    if m is None:
        return None

    # Only accept regex matches (deterministic). Semantic-pull is too
    # noisy for the shortcut — let the LLM disambiguate those.
    method = getattr(m, "match_method", "")
    if method != "regex":
        logger.debug(f"[shortcut] non-regex match ({method}), deferring to LLM")
        return None

    # Phase 11.U.C — multi-arg caps the shortcut can't extract correctly.
    # Shortcut grabs ONE token from the intent; these need TWO+ (source+target,
    # bubble+name, etc.) and must go through the LLM planner.
    _MULTI_ARG_CAPS = {
        "idea_connect", "idea_disconnect", "idea_connect_multi",
        "bubble_update",  # needs old_name + new_name
        "idea_move",      # needs idea + target_bubble
        "idea_add",       # Phase 11.U.D — needs (title, bubble_name)
        "idea_create",    # same
    }
    if m.capability in _MULTI_ARG_CAPS:
        logger.debug(f"[shortcut] {m.capability!r} is multi-arg, deferring to LLM")
        return None

    # Phase 11.U.K — state-dependent caps. These read voice-process-local
    # `_current_bubble_db_id`, so the MCP-direct dispatch path won't see the
    # bubble context. We must let the LLM planner produce a `bubble_enter`-
    # first multi-hop plan, OR if the intent already names a bubble, the
    # planner emits a 2-hop plan (bubble_enter, then the operation).
    # Single-hop shortcut → empty bubble state → "Please enter a Space first."
    _STATE_DEPENDENT_CAPS = {
        # idea-formatters all call _get_current_bubble_id() internally
        "idea_format_table", "idea_format_note", "idea_format_action_list",
        "idea_format_pros_cons", "idea_format_hierarchy", "idea_format_specs",
        "idea_format_kanban", "idea_format_mindmap", "idea_format_swot",
        "idea_format_user_story", "idea_format_flowchart",
        "idea_convert_format", "idea_format_revert",
        "idea_format_get", "idea_format_list",
        # content-tools that work on "the idea in the current bubble"
        "idea_explain", "idea_classify", "idea_expand", "idea_update",
        "idea_find", "idea_count", "idea_list", "idea_delete",
        "idea_link_to_root",
        # analysis-tools that scan current bubble
        "idea_auto_link", "idea_analyze_links",
        "bubble_generate_embeddings",
        # bubble lifecycle inside-context
        "bubble_exit",
    }
    # State-dependent caps need a bubble context. If the intent already names
    # a bubble OR a specific idea, defer to the LLM planner — it'll produce
    # bubble_enter (or idea_find→bubble) as the first hop. Otherwise we'd
    # dispatch into an empty voice-process bubble state and get "Please
    # enter a Space first."
    intent_lower = intent.lower()
    # Bubble mentions: cover dative + accusative + English
    mentions_bubble = any(
        kw in intent_lower for kw in (
            "bubble ", "space ", "raum ", "blase ",
            "geh in", "geh zur", "betrete", "go to ", "enter ",
        )
    )
    # Idea mentions: "die idee X", "formatiere X", "expand idea X", etc.
    # An all-caps or PascalCase token (≥ 2 chars + at least 1 underscore OR
    # uppercase letter) is a strong signal that the intent names a specific idea.
    import re as _re
    has_named_idea = bool(
        _re.search(r"\b[A-Z][A-Za-z0-9_]*[_A-Z][A-Za-z0-9_]*\b", intent)
        or any(kw in intent_lower for kw in ("die idee ", "the idea ", "idea "))
    )
    if m.capability in _STATE_DEPENDENT_CAPS and (mentions_bubble or has_named_idea):
        if _ziel_bubble(kontext):
            # Prueflauf 24.11.2026: "Loesche die Karte X" bei offener Bubble lief als
            # "bubble=False ... deferring to LLM" an den Planer und scheiterte nach 15 s.
            # Die offene Bubble zaehlt als genannt; was die festen Wege davor nicht kennen,
            # bekommt einen ruhigen Satz statt eines Planer-Laufs.
            logger.info(
                f"[shortcut] {m.capability!r} is state-dependent, bubble open in app context — "
                "no planner, honest answer"
            )
            return OFFENE_BUBBLE_OHNE_WEG
        logger.info(
            f"[shortcut] {m.capability!r} is state-dependent and intent mentions "
            f"bubble={mentions_bubble} named_idea={has_named_idea} — deferring to LLM"
        )
        return None

    # Must have a registered execution_target so an executor can run the hop
    # without the LLM planner. Phase 11.Q2 originally restricted this to
    # `direct:` (in-process Python) caps; but `openfang:`, `coding-engine:`,
    # `http:`, `n8n:`, `mcp:` executors resolve their own targets just as well
    # (e.g. OpenFangExecutor looks up the agent via /api/agents). Restricting
    # to is_direct sent every openfang:/openclaw cap to the LLM planner, which
    # then hallucinated bubble-creation plans out of a recall saturated with
    # old bubble_create plans. Accept any registered execution-target kind.
    if not getattr(m, "has_execution_target", False):
        return None

    # Look up arg_kwarg from the registry (arg_template gets extracted
    # from intent text). Use empty defaults if anything fails.
    arg_kwarg = None
    try:
        cap_detail = cr.get_capability(m.capability)
        if cap_detail:
            arg_kwarg = cap_detail.get("arg_kwarg")
    except Exception as e:
        logger.debug(f"[shortcut] get_capability failed: {e}")

    arg_template = ""
    if arg_kwarg and m.capability == "bubble_list":
        # "Welche Bubbles habe ich im Ideenbereich?" nahm das letzte grossgeschriebene
        # Wort als Suchwort und fand nichts. Eine Liste sucht nur nach dem, was der
        # Mensch in Anfuehrungszeichen setzt.
        from core.ideen_abkuerzung import listen_suchwort
        arg_template = listen_suchwort(intent)
    elif arg_kwarg and m.capability == "bubble_create":
        # Lauf 7: das letzte grossgeschriebene Wort wurde zum Titel ("X (Prüfung)" -> "Prüfung").
        # Der Titel kommt Wort fuer Wort aus dem Satz; ohne erkennbaren Titel entscheidet der Planer.
        from core.ideen_abkuerzung import bubble_titel
        arg_template = bubble_titel(intent)
        if not arg_template:
            return None
    elif arg_kwarg:
        try:
            arg_template = _extract_arg_template(intent, m.capability)
        except Exception as e:
            logger.debug(f"[shortcut] arg extraction failed: {e}")
            arg_template = ""

    # Build a clean 1-hop plan
    from core.plan_schema import Plan as _Plan, HopSpec as _HopSpec
    try:
        plan = _Plan(
            plan_id=f"shortcut_{int(time.time() * 1000)}",
            intent=intent,
            rationale=f"single-cap shortcut: {m.capability} (regex)",
            hops=[_HopSpec(
                step_id="s1",
                description=f"{m.capability} via shortcut",
                capability=m.capability,
                arg_kwarg=arg_kwarg,
                arg_template=arg_template,
            )],
            final_synthesis_prompt="",
            estimated_cost_usd=0.0,
        )
    except Exception as e:
        logger.warning(f"[shortcut] plan build failed: {e}")
        return None

    logger.info(
        f"[shortcut] {m.capability!r} arg_kwarg={arg_kwarg!r} "
        f"arg={arg_template!r} (regex)"
    )
    return plan


def _try_ideen_abkuerzung(intent: str, kontext: Any, kg: Any = None):
    """Feste Saetze des Ideen-Space ohne Planer und ohne Modell.

    ``kontext`` ist der Kontext der App aus dem Anfragekoerper (offene Bubble, sichtbare
    Karten, Auswahl; siehe spaces/ideas/ANZEIGE.md). ``kg`` ist die laufende Qdrant-Instanz
    (``app.state.qdrant_kg``) fuer die Suche nach Bedeutung; ohne sie sucht das Gehirn nach dem
    Wort. Rueckgabe:
      (None, None, "")        kein fester Satz -> der bisherige Weg entscheidet
      (None, frage, "")       Rueckfrage an den Menschen, kein Aufruf
      (plan, None, antwort)   Plan mit genau einem festen Aufruf und fertigem Antworttext
      (None, None, antwort)   im Gehirn erledigt (White Paper abbrechen), nur die Antwort
    Wirft nie.
    """
    try:
        from core.ideen_abkuerzung import arg_vorlage, loese
        from core.plan_schema import Plan as _Plan, HopSpec as _HopSpec

        treffer = loese(intent, kontext)
        if not treffer:
            return None, None, ""
        if "rueckfrage" in treffer:
            logger.info("[ideen-abkuerzung] Rueckfrage statt Aufruf")
            return None, str(treffer["rueckfrage"]), ""
        if treffer.get("ereignis") == "idea.whitepaper_abbrechen":
            # Kein Werkzeug: das Gehirn haelt die eigenen Auftraege an (core/ideen_dokument).
            from core.agent_auftraege import tabelle_aus_umgebung
            from core.ideen_dokument import abbrechen

            try:
                tabelle = tabelle_aus_umgebung()
            except Exception:  # noqa: BLE001
                return None, None, "Das Abbrechen geht gerade nicht: die Auftragstabelle ist nicht erreichbar."
            logger.info("[ideen-abkuerzung] White Paper abbrechen (lokal)")
            return None, None, abbrechen(treffer["argumente"].get("bubble_id"), tabelle=tabelle)
        if treffer.get("ereignis") == "idea.ueberblick":
            # Kein Werkzeug, kein Modell: das Gehirn liest und antwortet selbst (core/ideen_dokument).
            from core.ideen_dokument import DatenbankLesen, ueberblick
            from core.ideen_rueckweg import RueckwegFehler

            logger.info("[ideen-abkuerzung] Ueberblick (lokal, nur lesen)")
            try:
                return None, None, ueberblick(treffer["argumente"], lesen=DatenbankLesen())
            except RueckwegFehler as e:
                return None, None, str(e)
        if treffer.get("ereignis") == "idea.whitepaper_lesen":
            # Kein Werkzeug, kein Modell: Gliederung oder ein Teil des neuesten White Papers.
            from core.ideen_dokument import DatenbankLesen, white_paper_gliederung, white_paper_teil
            from core.ideen_rueckweg import RueckwegFehler

            logger.info("[ideen-abkuerzung] White Paper lesen (lokal, nur lesen)")
            lies = white_paper_teil if "teil" in treffer["argumente"] else white_paper_gliederung
            try:
                return None, None, lies(treffer["argumente"], lesen=DatenbankLesen())
            except RueckwegFehler as e:
                return None, None, str(e)
        if treffer.get("ereignis") == "idea.suchen":
            # Kein Werkzeug, kein Modell: Karte nach Bedeutung, Index im vorhandenen Qdrant, ohne ihn
            # die Wortsuche (core/ideen_dokument.suchen). "die zweite" zeigt danach den Inhalt.
            from core.ideen_abkuerzung import merke_suchtreffer
            from core.ideen_dokument import DatenbankLesen, QdrantIndex, suchen
            from core.ideen_rueckweg import RueckwegFehler

            logger.info("[ideen-abkuerzung] Suche nach Bedeutung (lokal, nur lesen)")
            try:
                satz, karten = suchen(treffer["argumente"], lesen=DatenbankLesen(),
                                      index=QdrantIndex(kg) if kg is not None else None)
            except RueckwegFehler as e:
                return None, None, str(e)
            merke_suchtreffer(kontext, karten)
            return None, None, satz
        if treffer.get("bestaetigen"):
            # White Paper: nie direkt. Erst der Umfang als Rueckfrage, "Ja, erstellen" startet.
            return None, _white_paper_rueckfrage(treffer["argumente"]), ""
        if treffer.get("todo_bestaetigen"):
            # To-do der Bewertung: nie direkt. Erst das To-do als Rueckfrage, "Ja, erledigen" startet.
            from core import todo_bestaetigung as _td
            return None, _td.rueckfrage(treffer["argumente"]), ""
        if isinstance(treffer.get("loeschen"), dict):
            # Loeschen: nie direkt. Erst die Rueckfrage mit dem Titel, "Ja, loeschen" loest aus
            # (core/loesch_bestaetigung).
            from core import loesch_bestaetigung as _lb
            loeschen = treffer["loeschen"]
            _lb.fragen(treffer["ereignis"], treffer["argumente"], str(treffer.get("antwort") or ""),
                       str(loeschen.get("bubble_id") or ""))
            logger.info(f"[ideen-abkuerzung] {treffer['ereignis']!r}: Rueckfrage vor dem Loeschen")
            if loeschen.get("art") == "bubble":
                karten = loeschen.get("karten")
                return None, _lb.frage_bubble(str(loeschen.get("titel") or ""),
                                              karten if isinstance(karten, int) else None), ""
            return None, _lb.frage_karte(str(loeschen.get("titel") or "")), ""
        if treffer.get("befoerdern") is True:
            # Befoerdern: nie direkt. Erst pruefen (gemeinsame Kartenregeln), dann die Rueckfrage
            # mit Kartenzahl und White Paper; "Ja" loest aus (core/befoerdern_bestaetigung).
            from core import befoerdern_bestaetigung as _bf
            geprueft = _bf.lesen_und_pruefen(str(treffer["argumente"].get("bubble_id") or ""))
            if geprueft.get("bestaetigbar"):
                _bf.fragen(treffer["argumente"], str(treffer.get("antwort") or ""))
            else:
                _bf.verwerfen()
            logger.info("[ideen-abkuerzung] bubble.promote: Rueckfrage vor dem Befoerdern")
            return None, str(geprueft.get("satz") or _bf.NICHT_LESBAR), ""
        if isinstance(treffer.get("recherche"), dict):
            # Recherche zu einer Bubble: erst die Vorschau (kein Lauf), "Ja, recherchieren" startet.
            from core import recherche_bubble as _rb
            return None, _rb.vorschau(treffer["recherche"]), ""
        if treffer.get("ereignis") == "idea.prototyp":
            # Bestellen: nur dieser feste Satz stellt den Schluessel aus (core/prototyp_bestellung). Eine
            # andere Marke als die Vorgabe reist mit; ohne sie gilt die Vorgabe des Entwurfsdienstes.
            from core.custom_spaces import ORG_VORGABE, anfrage_org
            from core.prototyp_bestellung import mit_schluessel
            if kontext.get("gemerkter_satz"):
                # "Die erste" ist getippt, der gemerkte Satz davor vielleicht nicht: daraus nie bestellen.
                return None, ("Einen Prototyp bestelle ich nur auf den ganzen Satz. Öffne die gemeinte Bubble im "
                              "Ideen-Bereich und tippe dort „Bestelle einen Prototyp“. Bestellt ist nichts."), ""
            marke = anfrage_org()
            if marke is None:
                return None, "Zu welcher Marke der Prototyp gehört, ist unklar; bestellt ist nichts.", ""
            argumente = dict(treffer["argumente"])
            if marke != ORG_VORGABE:
                argumente["marke"] = marke
            treffer = {**treffer, "argumente": mit_schluessel(argumente)}
        if isinstance(treffer.get("lies"), dict) and isinstance(kontext, dict):
            # "Was steht bei X?": die Antwort zeigt nur diese Karte (antwort_fuer_schritt).
            kontext["_lies_karte"] = treffer["lies"]
        if isinstance(treffer.get("kartenfrage"), dict) and isinstance(kontext, dict):
            # "Wie viele Karten ...?", "Welche Karten handeln von X?": Zahl/Treffer ohne Modell.
            kontext["_kartenfrage"] = treffer["kartenfrage"]
        plan = _Plan(
            plan_id=f"ideen_{int(time.time() * 1000)}",
            intent=intent,
            rationale=f"Ideen-Abkuerzung: {treffer['ereignis']} (fester Aufruf)",
            hops=[_HopSpec(
                step_id="s1",
                description=f"{treffer['ereignis']} via Ideen-Abkuerzung",
                capability=treffer["capability"],
                arg_template=arg_vorlage(treffer["argumente"]),
            )],
            final_synthesis_prompt="",
            estimated_cost_usd=0.0,
        )
        logger.info(f"[ideen-abkuerzung] {treffer['ereignis']!r} (fester Aufruf)")
        return plan, None, str(treffer.get("antwort") or "")
    except Exception as e:  # noqa: BLE001 - nie die Anfrage daran scheitern lassen
        logger.warning(f"[ideen-abkuerzung] uebersprungen: {type(e).__name__}: {e}")
        return None, None, ""


def _try_sales_abkuerzung(intent: str, kontext: Any):
    """Feste Lesesaetze des Sales-Space (core/sales_saetze), ohne Planer und ohne Modell.

    Rueckgabe: (None, None) kein fester Satz, (None, frage) Rueckfrage ohne Aufruf,
    (plan, None) Plan mit genau einem festen Aufruf ``sales.<art>``. Wirft nie.
    """
    try:
        from core.ideen_abkuerzung import arg_vorlage
        from core.plan_schema import HopSpec as _HopSpec, Plan as _Plan
        from core.sales_saetze import loese

        treffer = loese(intent, kontext)
        if not treffer:
            return None, None
        if "rueckfrage" in treffer:
            logger.info("[sales-saetze] Rueckfrage statt Aufruf")
            return None, str(treffer["rueckfrage"])
        plan = _Plan(
            plan_id=f"sales_{int(time.time() * 1000)}",
            intent=intent,
            rationale=f"Sales-Satz: {treffer['ereignis']} (fester Aufruf)",
            hops=[_HopSpec(
                step_id="s1",
                description=f"{treffer['ereignis']} via festen Sales-Satz",
                capability=treffer["capability"],
                arg_template=arg_vorlage(treffer["argumente"]),
            )],
            final_synthesis_prompt="",
            estimated_cost_usd=0.0,
        )
        # Nur die Art ins Protokoll, nie die Eingabe (Suchtext).
        logger.info(f"[sales-saetze] {treffer['ereignis']!r} (fester Aufruf)")
        return plan, None
    except Exception as e:  # noqa: BLE001 - nie die Anfrage daran scheitern lassen
        logger.warning(f"[sales-saetze] uebersprungen: {type(e).__name__}")
        return None, None


def _sales_antwort(plan, exec_result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Antwortfelder nach einem festen Sales-Aufruf (core/sales_antwort); nie Rohtext. Wirft nie."""
    try:
        from core.sales_antwort import antwort_fuer_aufruf

        hops = getattr(plan, "hops", None) or []
        if len(hops) != 1:
            return None
        schritt = (exec_result.get("executed") or {}).get(hops[0].step_id) or {}
        if not isinstance(schritt, dict):
            schritt = {}
        ok = bool(exec_result.get("ok")) and bool(schritt.get("ok", True))
        felder = antwort_fuer_aufruf(hops[0].capability or "", ok, schritt.get("result"), schritt.get("error"))
        if not felder.get("ok"):
            # Der Werkzeugtext bleibt im Plan-Schnappschuss, nicht in der Antwort.
            felder["fehler"] = "sales_auftrag_nicht_angelegt"
        return felder
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[sales-antwort] uebersprungen: {type(e).__name__}")
        return None


def _uebergaben_melden(pe, trace_id: str, felder: Dict[str, Any]) -> None:
    """Baustufe B: Recherche- und Coding-Starts laufen nicht ueber den Plan-Ausfuehrer und tragen
    keine Plan-Kennung; von ihnen stand bisher nichts im Graph. Je angelegtem Auftrag wird die
    Uebergabe als Bereichs-Spur gemeldet (Stand ``laeuft``: beide Zeilen werden so angelegt).
    Wartet nicht und wirft nie."""
    try:
        from core import bereichs_spur as _bs
        from core.antwort_ziel import app_bereich

        graph = getattr(pe, "_decision_graph", None)
        space = felder.get("space")
        for auftrag in felder.get("auftraege") or []:
            if isinstance(auftrag, dict) and auftrag.get("auftrag_id"):
                _bs.uebergabe_melden(graph, trace_id, auftrag_id=str(auftrag["auftrag_id"]),
                                     bereich=app_bereich(space) or space or "",
                                     agent=auftrag.get("agent") or "", stand="laeuft")
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[bereichs-spur] Uebergabe nicht gemeldet: {type(e).__name__}")


def _recherche_starten(pe, trace_id: str, intent: str, offen: Dict[str, Any]) -> JSONResponse:
    """"Ja, recherchieren": Zeile anlegen, Lauf starten, als angenommen antworten (core/recherche_bubble)."""
    from core import recherche_bubble as _rb

    try:
        from core.agent_auftraege import tabelle_aus_umgebung
        tabelle = tabelle_aus_umgebung()
    except Exception:  # noqa: BLE001
        _trace_lite(pe, trace_id, intent, "recherche-fehler", _rb.TABELLE_FEHLT)
        return JSONResponse({"ok": False, "space": "ideas", "executed": {}, "final_text": _rb.TABELLE_FEHLT,
                             "trace_id": trace_id})
    try:
        felder = _rb.starten(offen, tabelle=tabelle, trace_id=trace_id)
    except _rb.RechercheFehler as e:
        _trace_lite(pe, trace_id, intent, "recherche-fehler", str(e))
        return JSONResponse({"ok": False, "space": "ideas", "executed": {}, "final_text": str(e),
                             "trace_id": trace_id})
    _trace_lite(pe, trace_id, intent, "recherche-gestartet", felder["final_text"])
    _uebergaben_melden(pe, trace_id, felder)
    return JSONResponse({**felder, "trace_id": trace_id})


def _coding_starten(pe, trace_id: str, intent: str, offen: Dict[str, Any]) -> JSONResponse:
    """"Ja, bauen": Zeile anlegen, Bau beim Project Space starten, als angenommen antworten."""
    from core import coding_auftrag as _ca

    try:
        from core.agent_auftraege import tabelle_aus_umgebung
        tabelle = tabelle_aus_umgebung()
    except Exception:  # noqa: BLE001
        _trace_lite(pe, trace_id, intent, "coding-fehler", _ca.TABELLE_FEHLT)
        return JSONResponse({"ok": False, "space": _ca.SPACE, "executed": {}, "final_text": _ca.TABELLE_FEHLT,
                             "trace_id": trace_id})
    try:
        felder = _ca.starten(offen, tabelle=tabelle, trace_id=trace_id)
    except _ca.CodingFehler as e:
        _trace_lite(pe, trace_id, intent, "coding-fehler", str(e))
        return JSONResponse({"ok": False, "space": _ca.SPACE, "executed": {}, "final_text": str(e),
                             "trace_id": trace_id})
    _trace_lite(pe, trace_id, intent, "coding-gestartet", felder["final_text"])
    _uebergaben_melden(pe, trace_id, felder)
    return JSONResponse({**felder, "trace_id": trace_id})


def _white_paper_rueckfrage(argumente: Dict[str, Any]) -> str:
    """Umfang des White Papers als Rueckfrage (nur lesen); merkt sie fuer "Ja, erstellen"."""
    from core import whitepaper_bestaetigung as _wp
    from core.ideen_dokument import DatenbankLesen, white_paper_frage
    from core.ideen_rueckweg import RueckwegFehler

    try:
        satz, bestaetigbar = white_paper_frage(argumente, lesen=DatenbankLesen())
    except RueckwegFehler as e:
        _wp.verwerfen()
        return str(e)
    if bestaetigbar:
        _wp.fragen(argumente)
    else:
        _wp.verwerfen()
    return satz


def _loesch_plan(intent: str, bestaetigt: Dict[str, Any]):
    """Der bestaetigte Loesch-Plan: ein fester Aufruf mit Schluessel (core/loesch_bestaetigung)."""
    from core.ideen_abkuerzung import arg_vorlage
    from core.plan_schema import Plan as _Plan, HopSpec as _HopSpec

    ereignis = bestaetigt["ereignis"]
    return _Plan(
        plan_id=f"ideen_{int(time.time() * 1000)}",
        intent=intent,
        rationale=f"Ideen-Abkuerzung: {ereignis} (bestaetigt)",
        hops=[_HopSpec(step_id="s1", description=f"{ereignis} via Bestaetigung",
                       capability=ereignis, arg_template=arg_vorlage(bestaetigt["argumente"]))],
        final_synthesis_prompt="",
        estimated_cost_usd=0.0,
    )


def _todo_plan(intent: str, argumente: Dict[str, Any]):
    """Der bestaetigte To-do-Plan: ein Modellauftrag mit Schluessel (core/todo_bestaetigung)."""
    from core.ideen_abkuerzung import arg_vorlage
    from core.plan_schema import Plan as _Plan, HopSpec as _HopSpec

    return _Plan(
        plan_id=f"ideen_{int(time.time() * 1000)}",
        intent=intent,
        rationale="Ideen-Abkuerzung: idea.todo_erledigen (bestaetigt)",
        hops=[_HopSpec(step_id="s1", description="idea.todo_erledigen via Bestaetigung",
                       capability="idea.todo_erledigen", arg_template=arg_vorlage(argumente))],
        final_synthesis_prompt="",
        estimated_cost_usd=0.0,
    )


def _white_paper_plan(intent: str, argumente: Dict[str, Any]):
    """Der bestaetigte White-Paper-Plan: ein fester Aufruf mit Schluessel."""
    from core.ideen_abkuerzung import arg_vorlage
    from core.plan_schema import Plan as _Plan, HopSpec as _HopSpec

    return _Plan(
        plan_id=f"ideen_{int(time.time() * 1000)}",
        intent=intent,
        rationale="Ideen-Abkuerzung: idea.whitepaper (bestaetigt)",
        hops=[_HopSpec(step_id="s1", description="idea.whitepaper via Bestaetigung",
                       capability="idea_whitepaper", arg_template=arg_vorlage(argumente))],
        final_synthesis_prompt="",
        estimated_cost_usd=0.0,
    )


def _planer_fehler_ideen(hops, exec_result) -> Optional[Dict[str, Any]]:
    """Gescheiterter Planer-Plan aus Ideen-Faehigkeiten: fester deutscher Satz statt Rohtext.

    Ohne das stand im Chat "Multi-hop plan: 0/1 steps succeeded ..." oder
    "RuntimeError ... too_many_ideas" (Arbeitslauf 23.11.2026). Nur wenn alle Schritte
    Ideen-Faehigkeiten sind und der Plan gescheitert ist; sonst ``None``. Wirft nie.
    """
    try:
        from core.ideen_abkuerzung import fehlersatz, ist_ideen_faehigkeit

        if not hops or exec_result.get("ok") or exec_result.get("pending"):
            return None
        if not all(ist_ideen_faehigkeit(getattr(h, "capability", "") or "") for h in hops):
            return None
        ausgefuehrt = exec_result.get("executed") or {}
        for hop in hops:
            schritt = ausgefuehrt.get(hop.step_id)
            if isinstance(schritt, dict) and not schritt.get("ok"):
                fehler = str(schritt.get("error") or "")
                return {"final_text": fehlersatz(fehler, hop.capability), "space": "ideas", "fehler": fehler}
        return {"final_text": "Das hat nicht geklappt.", "space": "ideas", "fehler": ""}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[planer-fehler-ideen] uebersprungen: {type(e).__name__}: {e}")
        return None


def _ziel_bubble(kontext: Any) -> str:
    """Kennung der offenen oder im Satz genannten Bubble aus dem Kontext, sonst ''. Wirft nie."""
    bubble = kontext.get("bubble") if isinstance(kontext, dict) else None
    kennung = bubble.get("id") if isinstance(bubble, dict) else None
    return kennung if isinstance(kennung, str) else ""


def _titel_aus_argument(argument: Any) -> str:
    """Bubble-Titel aus dem ausgefuehrten Argument (dict, JSON-Text oder blanker Text), sonst ''."""
    if isinstance(argument, str):
        text = argument.strip()
        if text.startswith("{"):
            try:
                argument = json.loads(text)
            except ValueError:
                return ""
        else:
            argument = text
    if isinstance(argument, dict):
        argument = argument.get("title")
    if not isinstance(argument, str):
        return ""
    titel = argument.strip()
    if not titel or len(titel) > 200 or "\n" in titel or "\r" in titel:
        return ""
    return titel


def _bubble_angelegt(hop, exec_result) -> Optional[Dict[str, Any]]:
    """Fester Satz fuer ein bestaetigtes ``bubble_create`` aus dem Planer-Plan, sonst ``None``.

    Aufnahme G (04.12.2026): Die Bubble war angelegt und der Pruefer meldete VERIFIED, die
    Synthese schrieb trotzdem "Ich kann nicht bestaetigen ...". Nur wenn der Lauf gelang und
    der Pruefer ausdruecklich ``verified: True`` meldet; sonst bleibt es bei der Synthese.
    """
    from core.plan_schema import contract_pass_from

    if not exec_result.get("ok") or exec_result.get("pending"):
        return None
    schritt = (exec_result.get("executed") or {}).get(hop.step_id)
    if not isinstance(schritt, dict) or not schritt.get("ok"):
        return None
    if contract_pass_from(True, schritt.get("validator_verdict")) is not True:
        return None
    titel = _titel_aus_argument(schritt.get("rendered_arg"))
    text = f"Bubble „{titel}“ angelegt." if titel else "Die Bubble ist angelegt."
    return {"final_text": text, "space": "bubbles"}


def _feste_antwort(plan, exec_result, ideen_fest: bool, vorgabe: str, kontext: Any) -> Optional[Dict[str, Any]]:
    """Antwortfelder fuer einen festen Ein-Schritt-Plan, oder ``None`` (dann Synthese wie bisher).

    Liefert ``final_text`` (deutscher Satz, ohne Kennungen), ``space`` und bei einem
    Fehler ``fehler`` (technischer Text). Bei einem Fehler nie eine Erfolgsmeldung. Wirft nie.
    """
    try:
        from core.ideen_abkuerzung import antwort_fuer_schritt

        hops = getattr(plan, "hops", None) or []
        if len(hops) != 1:
            return _planer_fehler_ideen(hops, exec_result)
        capability = hops[0].capability or ""
        if capability.startswith("desktop_"):
            from core.desktop_antwort import UNLESBAR as DESKTOP_UNLESBAR, antwort_fuer_desktop
            # Desktop: fester Satz aus dem Werkzeug-Ergebnis, Space "desktop", nie Rohtext.
            schritt = (exec_result.get("executed") or {}).get(hops[0].step_id) or {}
            if not isinstance(schritt, dict):
                schritt = {}
            ok = bool(exec_result.get("ok"))
            text = antwort_fuer_desktop(capability, ok, schritt.get("result"), schritt.get("error"))
            if text is None:
                return None
            antwort_desktop: Dict[str, Any] = {"final_text": text, "space": "desktop"}
            if ok and text == DESKTOP_UNLESBAR:
                # Rundgang 23.11.2026: "keine lesbare Antwort" stand mit ✓ da. Ohne Ergebnis
                # kein Erfolg.
                ok = False
                antwort_desktop["ok"] = False
            if not ok:
                antwort_desktop["fehler"] = str(schritt.get("error") or "")
            return antwort_desktop
        alt = (str(getattr(plan, "plan_id", "")).startswith("shortcut_")
               and capability in ("aenderung_zurueck", "bubble_list", "bubble_create"))
        if not ideen_fest and not alt:
            if capability == "bubble_create":
                angelegt = _bubble_angelegt(hops[0], exec_result)
                if angelegt is not None:
                    return angelegt
            return _planer_fehler_ideen(hops, exec_result)
        if alt and capability == "bubble_create":
            # Lauf 7: nach dem Anlegen kam keine Antwort. Der Satz nennt den Titel aus dem Satz.
            titel = str(hops[0].arg_template or "").strip()
            vorgabe = f"Bubble „{titel}“ angelegt." if titel else "Die Bubble ist angelegt."
        schritt = (exec_result.get("executed") or {}).get(hops[0].step_id) or {}
        if not isinstance(schritt, dict):
            schritt = {}
        ok = bool(exec_result.get("ok"))
        text = antwort_fuer_schritt(
            capability, ok, schritt.get("result"), schritt.get("error"), vorgabe, kontext)
        if text is None:
            return None
        antwort: Dict[str, Any] = {
            "final_text": text,
            "space": "bubbles" if capability in ("bubble_list", "bubble_create") else "ideas",
        }
        if not ok:
            antwort["fehler"] = str(schritt.get("error") or "")
        elif ideen_fest:
            # (33) Wohin die App springt: Bubble und Karte, in die der Aufruf geschrieben hat.
            from core.ideen_abkuerzung import ziel_fuer_schritt

            ziel = ziel_fuer_schritt(capability, ok, schritt.get("rendered_arg") or hops[0].arg_template,
                                     schritt.get("result"), kontext)
            if ziel:
                antwort["ziel"] = ziel
        return antwort
    except Exception as e:  # noqa: BLE001 - dann lieber die bisherige Synthese
        logger.warning(f"[feste-antwort] uebersprungen: {type(e).__name__}: {e}")
        return None


@router.get("/api/beispielsaetze")
async def beispielsaetze(space: str = ""):
    """Beispielsätze für das „?“ eines Bereichs (core/beispielsaetze): höchstens fünf, nur
    Sätze mit festem Weg (ohne Modell), belegt durch tests/test_beispielsaetze.py."""
    from core.beispielsaetze import antwort as _beispiel_antwort

    return JSONResponse(_beispiel_antwort(space))


@router.get("/api/agent-auftraege/{auftrag_id}/stand")
async def agent_auftrag_stand(auftrag_id: str):
    """Stand eines angenommenen Auftrags fuer die App (core/auftrag_stand), nur lesen.

    Die App fragt das fuer jede Auftrags-Nr. aus ``auftraege`` ab, solange die Standzeile
    "arbeitet ..." zeigt: ``stand`` (laeuft | fertig | vorschlag | abgebrochen | wartet |
    fehler | unbekannt), ``meldung`` (deutscher Satz), ``dauer_s`` erst beim Abschluss,
    ``hinweis`` bei Vorschlag/Abbruch, ``saetze`` (feste Saetze zum Weitermachen).
    """
    from core.auftrag_stand import stand

    try:
        from core.agent_auftraege import tabelle_aus_umgebung
        tabelle = tabelle_aus_umgebung()
    except Exception:  # noqa: BLE001
        return JSONResponse({"stand": "unbekannt", "ok": False, "auftrag_id": auftrag_id,
                             "meldung": "Die Auftragstabelle ist nicht erreichbar."})
    return JSONResponse(await asyncio.to_thread(stand, auftrag_id, tabelle.lesen))


def _vorschlag_behandeln(art: str, intent: str, kontext: Any):
    """"Vorschlag zeigen/übernehmen/verwerfen" (core/ideen_vorschlag).

    Rueckgabe (plan, antwort, felder): ``plan`` mit genau einem festen Aufruf beim
    Uebernehmen, sonst ``None`` und ``antwort`` als fertiger Satz. Wirft nie.
    """
    from core import ideen_vorschlag as _vs

    try:
        from core.agent_auftraege import tabelle_aus_umgebung
        tabelle = tabelle_aus_umgebung()
        bubble = kontext.get("bubble") if isinstance(kontext, dict) and isinstance(kontext.get("bubble"), dict) else {}
        bubble_id = bubble.get("id") if isinstance(bubble.get("id"), str) else None
        zeile = tabelle.letzter_vorschlag(_vs.seit_iso(), bubble_id)
        if zeile is None and bubble_id is not None:
            zeile = tabelle.letzter_vorschlag(_vs.seit_iso())
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[vorschlag] nicht lesbar: {type(e).__name__}")
        return None, _vs.NICHT_LESBAR, {"hinweis": True}
    def _schon_erledigt():
        # Lauf 7: kein offener Vorschlag mehr, der letzte ist aber schon uebernommen/verworfen.
        try:
            erledigte = tabelle.letzter_erledigter_vorschlag(_vs.seit_iso(), bubble_id)
            if erledigte is None and bubble_id is not None:
                erledigte = tabelle.letzter_erledigter_vorschlag(_vs.seit_iso())
        except Exception:  # noqa: BLE001
            return None
        return _vs.schon_erledigt(art, erledigte)

    if zeile is None and art != "zeigen":
        satz = _schon_erledigt()
        if satz is not None:
            return None, satz, {"hinweis": True}
    if art == "zeigen" or zeile is None:
        return None, _vs.zeigen(zeile), ({} if zeile is not None else {"hinweis": True})
    if art == "verwerfen":
        if tabelle.vorschlag_erledigen(zeile, "verworfen"):
            return None, _vs.verworfen_satz(zeile), {}
        return None, (_schon_erledigt() or _vs.KEINER), {"hinweis": True}
    aufrufe, satz = _vs.uebernehmen(zeile)
    if not aufrufe:
        return None, satz, {"hinweis": True}
    if art == "uebernehmen" and _vs.ueberschreibt(zeile):
        # Lauf 5: ueberschrieb die Aenderung des Menschen ohne Warnung. Erst warnen, nichts schreiben.
        return None, _vs.warnung(zeile), {"hinweis": True}
    # Erst als erledigt markieren (kein doppeltes Uebernehmen), dann der feste Aufruf.
    if not tabelle.vorschlag_erledigen(zeile, "uebernommen"):
        return None, _vs.KEINER, {"hinweis": True}
    from core.ideen_abkuerzung import arg_vorlage
    from core.plan_schema import Plan as _Plan, HopSpec as _HopSpec

    ereignis, argumente = aufrufe[0]
    plan = _Plan(plan_id=f"ideen_{int(time.time() * 1000)}", intent=intent,
                 rationale=f"Vorschlag uebernehmen: {ereignis} (fester Aufruf)",
                 hops=[_HopSpec(step_id="s1", description=f"{ereignis} via Vorschlag", capability=ereignis,
                                arg_template=arg_vorlage(argumente))],
                 final_synthesis_prompt="", estimated_cost_usd=0.0)
    return plan, satz, {}


@router.post("/api/multihop/execute")
async def multihop_execute(request: Request):
    """Siehe ``_multihop_execute``. Danach: Hinweise und Rueckfragen tragen ein eigenes Feld
    (``hinweis``/``rueckfrage``), und der Ausgang des Satzes zaehlt fuer "Zurück"
    (core/zurueck_vorsicht.satz_merken)."""
    beginn = time.monotonic()
    # Stufen-Protokoll (core/stufen_protokoll.py): welche Etagen der Satz beruehrt und wie lange.
    # Nur Marken mit Uhrenwert; wirft nie und haelt den Satz nicht auf.
    from core import stufen_protokoll as _sp

    def _stufen(funktion, *argumente):
        # Zweiter Riegel um das Protokoll: was auch immer dort schiefgeht, der Satz laeuft weiter.
        try:
            return funktion(*argumente)
        except Exception:  # noqa: BLE001
            return None

    _stufen(_sp.beginnen)
    # Schritt 2c: das Ereignis des Satzes entsteht vor der Wahl und wird ergaenzt
    # (core/satz_ergaenzen.py). Es haengt an ``request.state.satz_ereignis``; am Zuordnen
    # aendert es noch nichts. Die Zeit dafuer zaehlt zur Etage "eingang".
    await _ereignis_vor_der_wahl(request)
    try:
        antwort = await _multihop_execute(request)
    except BaseException:
        _stufen(_sp.abholen)
        raise
    _stufen(_sp.marke, "ergebnis")
    _spur_je_satz(request, antwort)
    kontext_space = await _kontext_space(request)
    fertig = _nachbereiten(antwort, kontext_space)
    await _entscheidung_melden(request, fertig, kontext_space, (time.monotonic() - beginn) * 1000,
                               stufen=_stufen(_sp.abholen))
    return fertig


async def _ereignis_bauen(request: Request) -> Any:
    """Das Ereignis des Satzes aus dem Body (core/satz_ereignis.py), oder ``None``. Der Beleg
    "getippt" wird wie im Ausfuehrer geprueft (core/desktop_tagesrest.herkunft_pruefen)."""
    try:
        from core.desktop_tagesrest import KOPF_EINGABE, herkunft_pruefen
        from core.satz_ereignis import SatzEreignis

        body = await request.json()
        intent = body.get("intent") if isinstance(body, dict) else None
        kontext = body.get("context") if isinstance(body, dict) else None
        beleg = herkunft_pruefen(kontext, intent if isinstance(intent, str) else "",
                                 request.headers.get(KOPF_EINGABE),
                                 plan_vom_aufrufer=isinstance(body, dict) and body.get("plan") is not None)
        return SatzEreignis.aus_body(body, beleg_geprueft=beleg == "getippt")
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[ereignis] nicht gebaut: {type(e).__name__}")
        return None


async def _ereignis_vor_der_wahl(request: Request) -> None:
    """Baut das Ereignis, laesst das Gehirn es ergaenzen (Verlauf, Offenes, letzte Aenderungen,
    Kandidaten, Erinnerung) und haengt es an ``request.state.satz_ereignis``. Wartet hoechstens
    die Zeitgrenze von core/satz_ergaenzen. Wirft nie; ohne Ereignis bleibt alles wie bisher."""
    try:
        ereignis = await _ereignis_bauen(request)
        request.state.satz_ereignis = ereignis
        if ereignis is None:
            return
        from core import satz_ergaenzen as _se

        if not _se.an():
            return
        pe = getattr(request.app.state, "plan_executor", None)
        quellen = _se.quellen_bauen(
            ereignis, graph=getattr(request.app.state, "decision_graph", None),
            kg=getattr(request.app.state, "qdrant_kg", None) or getattr(pe, "kg", None))
        request.state.satz_ereignis = await asyncio.to_thread(_se.ergaenzen, ereignis, quellen)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[ereignis] vor der Wahl uebersprungen: {type(e).__name__}")


async def _entscheidung_melden(request: Request, antwort: Any, kontext_space: Optional[str],
                               dauer_ms: float, stufen: Any = None) -> None:
    """Jeder Satz als Entscheidung in den Neo4j-Graphen (core/entscheidung_graph.py).

    Kennung, Satzanfang (wie Plan.intent), Reiter, Laenge, Weg, Stufe, ok, Dauer, Bereich und
    Plan; nie die Antwort.
    Legt den Eintrag nur in eine Warteschlange; der Satz wartet nie auf Neo4j. Wirft nie.

    Schritt 2: Derselbe Eintrag geht mit dem Satz an die Weiche im Schattenbetrieb
    (core/weiche.py). Sie bewertet nach der Antwort in eigenem Faden und entscheidet nichts.
    """
    try:
        from core import entscheidung_graph as _eg
        from core import weiche as _weiche

        dg = getattr(request.app.state, "decision_graph", None)
        graph_an = dg is not None and _eg.an()
        weiche_an = _weiche.an()
        if not graph_an and not weiche_an:
            return
        daten = json.loads(antwort.body) if isinstance(getattr(antwort, "body", None), bytes) else None
        if not isinstance(daten, dict):
            return
        laenge = None
        intent = None
        ereignis = None
        try:
            body = await request.json()
            intent = body.get("intent") if isinstance(body, dict) else None
            laenge = len(intent) if isinstance(intent, str) else None
        except Exception:  # noqa: BLE001
            body = None
            laenge = None
        # Schritt 2b-0 und 2c: das Ereignis des Satzes (core/satz_ereignis.py), wie es vor der
        # Wahl gebaut und ergaenzt wurde (_ereignis_vor_der_wahl). Hier wird festgehalten, was
        # bekannt war. Fehlt es (Aufruf an der Route vorbei), wird es ohne Ergaenzung gebaut.
        ereignis = getattr(request.state, "satz_ereignis", None)
        if ereignis is None:
            ereignis = await _ereignis_bauen(request)
        routed_via = None
        pe = getattr(request.app.state, "plan_executor", None)
        recorder = getattr(pe, "recorder", None)
        if recorder is not None and isinstance(daten.get("trace_id"), str):
            snap = recorder.get_by_trace(daten["trace_id"])
            routed_via = snap.get("routed_via") if isinstance(snap, dict) else None
        # Custom Spaces (Spec 6.7): statt Satz und Antwort nur die festen Texte der Stufe; die Daten
        # des Space fallen weg. Ohne gemerkte Texte steht nur der Weg da. Die Weiche im Schatten
        # bekommt solche Saetze gar nicht.
        custom_weg = daten.get("weg") in CUSTOM_WEGE
        if custom_weg:
            fest = getattr(request.state, "custom_protokoll", None)
            fest = fest if isinstance(fest, dict) else {}
            intent = fest.get("satz") or CUSTOM_PLATZHALTER
            daten = {k: v for k, v in daten.items() if k not in ("final_text", "daten", "hinweis", "error")}
            daten["final_text"] = fest.get("rueckmeldung") or str(daten.get("weg"))
            weiche_an = False
        eintrag = _eg.eintrag_bauen(daten, satz=intent, reiter=kontext_space, laenge=laenge,
                                    dauer_ms=dauer_ms, routed_via=routed_via,
                                    status_code=getattr(antwort, "status_code", 200), stufen=stufen,
                                    ereignis=ereignis)
        if graph_an:
            _eg.melden(dg, eintrag)
        if weiche_an:
            _weiche.melden(intent, eintrag, graph=dg if graph_an else None, recorder=recorder)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[entscheidung] uebersprungen: {type(e).__name__}: {e}")


async def _kontext_space(request: Request) -> Optional[str]:
    """``context.space`` des Satzes (der Body ist schon gelesen und zwischengespeichert)."""
    try:
        body = await request.json()
        kontext = body.get("context") if isinstance(body, dict) else None
        space = kontext.get("space") if isinstance(kontext, dict) else None
        return space if isinstance(space, str) and space.strip() else None
    except Exception:  # noqa: BLE001
        return None


def _spur_je_satz(request: Request, antwort: Any) -> None:
    """Jeder Satz hinterlaesst einen Spur-Eintrag (GET /api/trace, scripts/brain_lage.py).

    Feste Wege ohne ``_trace_lite`` (Hoeflichkeit, Bestaetigungen, Rueckfragen ...) standen
    bisher nirgends; Lage-Abfrage 24.11.2026. Nur trace_id, Weg, ok und Zeit, nie der Satz
    oder die Antwort. Hat der Satz schon einen Eintrag, bleibt der. Wirft nie.
    """
    try:
        daten = json.loads(antwort.body) if isinstance(getattr(antwort, "body", None), bytes) else None
        if not isinstance(daten, dict) or not isinstance(daten.get("trace_id"), str):
            return
        pe = getattr(request.app.state, "plan_executor", None)
        recorder = getattr(pe, "recorder", None)
        if recorder is None or not hasattr(recorder, "record_spur"):
            return
        weg = daten.get("weg")
        if not isinstance(weg, str) or not weg:
            weg = ("rueckfrage" if daten.get("rueckfrage") else "hinweis" if daten.get("hinweis")
                   else "angenommen" if daten.get("pending") else "fehler" if getattr(antwort, "status_code", 200) >= 400
                   else "ohne-weg")
        recorder.record_spur(daten["trace_id"], weg[:60], daten.get("ok"))
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[spur] uebersprungen: {type(e).__name__}: {e}")


def _nachbereiten(antwort, kontext_space: Optional[str] = None):
    """Antwort eines Satzes kennzeichnen und merken. Wirft nie; im Zweifel unveraendert."""
    try:
        if getattr(antwort, "status_code", 200) >= 400 or not isinstance(getattr(antwort, "body", None), bytes):
            return antwort
        daten = json.loads(antwort.body)
        if not isinstance(daten, dict) or "final_text" not in daten:
            return antwort
        from core import zurueck_vorsicht as _vorsicht
        from core.ideen_abkuerzung import fehlerart

        if daten.get("ok") is False and not daten.get("pending") and not daten.get("rueckfrage"):
            art = fehlerart(daten.get("fehler") or _erster_fehler(daten.get("executed")))
            if art:
                daten[art] = True
        _vorsicht.satz_merken(_vorsicht.art_der_antwort(daten))
        # Routing 24.11.2026: jede gelungene Antwort aus einem anderen Bereich bekommt ziel {space}.
        from core.antwort_ziel import ziel_ergaenzen

        ziel_ergaenzen(daten, kontext_space=kontext_space)
        return JSONResponse(daten, status_code=antwort.status_code)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[nachbereiten] uebersprungen: {type(e).__name__}: {e}")
        return antwort


def _erster_fehler(executed: Any) -> str:
    if not isinstance(executed, dict):
        return ""
    for schritt in executed.values():
        if isinstance(schritt, dict) and not schritt.get("ok") and schritt.get("error"):
            return str(schritt["error"])
    return ""


# Custom Spaces im Chat (Stufe 6): Zeitgrenze fuer das Erkennen durch die Weiche, in Sekunden.
# Modulweit, damit Tests sie kuerzen koennen.
CUSTOM_ERKENNEN_ZEIT_S = 3.0

# Wege der Custom Spaces: Planprotokoll, Entscheidungsgraph und Weiche im Schatten bekommen dort nie
# Satz, Angaben oder Daten (Spec 6.7), nur die festen Texte aus request.state.custom_protokoll.
CUSTOM_WEGE = ("custom-agent", "custom-hinweis", "custom-abgelehnt")
CUSTOM_PLATZHALTER = "custom-satz"


def _custom_protokoll_setzen(request: Request, satz: str, rueckmeldung: str) -> None:
    """Merkt die festen Texte (ohne Inhalt des Satzes) fuer _entscheidung_melden. Wirft nie."""
    try:
        request.state.custom_protokoll = {"satz": satz, "rueckmeldung": rueckmeldung}
    except Exception:  # noqa: BLE001
        pass


def organisation_der_anfrage(request: Request) -> Optional[str]:
    """Die Marke, fuer die die Anfrage Custom Spaces sieht: Kopf ``X-VibeMind-Organisation``. Ohne Kopf
    ``vibemind`` (wie heute), ein ungueltiger oder doppelter Kopf ``None`` (dann keine Custom Spaces).

    Das Gehirn hat keinen Einlass; den Kopf schickt die App (ab Welle 3). Er waehlt nur, welche Custom
    Spaces die Anfrage sieht; erreicht wird ein Space weiter nur mit dem Beleg "getippt" der App. Wirft nie."""
    from core import custom_spaces as _cs

    try:
        return _cs.org_aus_kopf(request.headers.getlist(_cs.KOPF_ORGANISATION))
    except Exception:  # noqa: BLE001
        return None


def _custom_erkennen(satz: str, karten: Any) -> Dict[str, Any]:
    """Bewertet den Satz mit der Weiche fuer Custom Spaces: alle eingebauten Karten und die Karten
    ALLER geladenen Spaces der Marke der Anfrage mit Agent-Teil (dieselbe Menge wie beim Aufnehmen,
    routing._custom_aufnehmen), nicht nur der freien. Laeuft in eigenem Faden; Fehler (auch des
    Einbettens) gehen nach oben."""
    from core import weiche as _weiche

    return _weiche.custom_weiche().bewerten_mit(satz, karten)


async def _custom_space_stufe(request: Request, pe: Any, trace_id: str, intent: str,
                              body: Dict[str, Any]) -> Optional[JSONResponse]:
    """Neue Stufe im Chat-Weg (Stufe 6): ein getippter Satz fuer einen freien Custom Space geht ueber
    die Weiche zum Agenten (core/custom_space_ziel.ablauf). Sonst ``None``: der Satz laeuft unveraendert
    weiter. Vorbedingungen: kein mitgebrachter Plan, mindestens ein freier Space der Marke der Anfrage,
    Beleg "getippt" der App. Ohne Beleg erfaehrt der Satz nicht, ob es Custom Spaces gibt. Jedes andere
    Ergebnis der Weiche, jede Ausnahme und die Zeitgrenze fuehren auf den normalen Weg. Logs nennen nie
    den Satz. Spaces anderer Marken gibt es hier nicht: weder als Ziel noch als Karte im Vergleich."""
    if body.get("plan") is not None:
        return None
    from core import custom_spaces as _cs

    org = organisation_der_anfrage(request)
    frei = _cs.freie_spaces(org)                   # wirft nie; ohne gueltige Marke leer
    if not frei:
        return None
    # Verglichen wird mit den Karten aller geladenen Spaces dieser Marke mit Agent-Teil, wie beim
    # Aufnehmen: sonst landete ein Gegenbeispiel von X, das dort beim nicht freien Y lag, im Chat bei X.
    # Gehandelt wird nur, wenn der gewaehlte Bereich ein freier Space ist.
    try:
        from core import weiche as _weiche

        karten = [_cs.zusatzkarte(s) for s in _cs.der_marke(_cs.laden(), org) if s.agent is not None]
        # Kalte Weiche oder neue Fassung einer Karte: im Hintergrund aufwaermen; dieser Satz geht den
        # normalen Weg. In die Zeitgrenze unten zaehlen nur Einbetten des Satzes und Bewerten.
        if not _weiche.custom_bereit(karten):
            logger.info("[custom-chat] Weiche wird aufgewaermt: normaler Weg")
            return None
    except Exception as e:  # noqa: BLE001
        logger.info("[custom-chat] Karten nicht bereit (%s): normaler Weg", type(e).__name__)
        return None
    try:
        from core.desktop_tagesrest import KOPF_EINGABE as _kopf, herkunft_pruefen as _herkunft

        if _herkunft(body.get("context"), intent, request.headers.get(_kopf), plan_vom_aufrufer=False) != "getippt":
            return None
    except Exception as e:  # noqa: BLE001
        logger.debug("[custom-chat] Beleg nicht pruefbar: %s", type(e).__name__)
        return None
    try:
        vorschlag = await asyncio.wait_for(asyncio.to_thread(_custom_erkennen, intent, karten),
                                           CUSTOM_ERKENNEN_ZEIT_S)
    except asyncio.TimeoutError:
        logger.info("[custom-chat] Erkennen dauerte zu lange (%.1f s): normaler Weg", CUSTOM_ERKENNEN_ZEIT_S)
        return None
    except Exception as e:  # noqa: BLE001 - auch ein gestoertes Einbetten fuehrt auf den normalen Weg
        logger.info("[custom-chat] Erkennen fehlgeschlagen (%s): normaler Weg", type(e).__name__)
        return None
    if not isinstance(vorschlag, dict) or vorschlag.get("ergebnis") != "waehlt":
        return None
    space = next((s for s in frei if s.id == vorschlag.get("bereich")), None)
    wort = vorschlag.get("faehigkeit")
    if space is None or space.werkzeug(wort) is None:
        return None                                # eingebauter Bereich, nicht freier Space oder unbekanntes Werkzeug
    from core import custom_space_ziel as _csz

    ergebnis = await asyncio.to_thread(_csz.ablauf, intent, space, wort, trace_id=trace_id)
    antwort: Dict[str, Any] = dict(ergebnis) if isinstance(ergebnis, dict) else {
        "ok": False, "final_text": _csz.SATZ_NICHT_ERREICHBAR.format(kennung=space.kennung),
        "weg": _csz.WEG_AGENT, "space": space.id, "unabhaengig_bestaetigt": False}
    # Ins Plan-Protokoll (Spec 6.7) nur Kennung, Wort der Weiche und Ausgang; nie der getippte Satz
    # (kann Angaben tragen), nie Antwortsatz oder Daten. Rueckfrage zuerst; ok nur mit Daten.
    if antwort.get("rueckfrage"):
        ausgang = "rueckfrage"
    elif antwort.get("ok") is True and "daten" in antwort:
        ausgang = "ok"
    else:
        ausgang = "nicht-ok"
    _platzhalter = f"{_csz.WEG_AGENT}: {space.kennung}"
    _fest = f"{_csz.WEG_AGENT}: {space.kennung}/{wort} {ausgang}"
    _trace_lite(pe, trace_id, _platzhalter, _csz.WEG_AGENT, _fest)
    _custom_protokoll_setzen(request, _platzhalter, _fest)
    antwort.setdefault("executed", {})
    antwort["trace_id"] = trace_id
    return JSONResponse(antwort)


async def _multihop_execute(request: Request):
    """Phase 6 — full intent → plan → execute → synth pipeline. Body:
        {intent}                  produce plan + execute
        {plan: {...}}             execute a hand-built plan (skip planner)
    Returns the executed plan summary plus optional final synthesis."""
    import os  # modulweit nicht importiert in dieser Datei — für SoM-Merge-Routing
    from core import verstehen as _verstehen
    from core import stufen_protokoll as _sp   # Marken je Etage; wirft nie (Baustufe B)
    state = request.app.state
    pe = getattr(state, "plan_executor", None)
    pl = getattr(state, "multihop_planner", None)
    syn = getattr(state, "final_synthesizer", None)
    if pe is None:
        return JSONResponse({"error": "plan_executor not loaded"}, status_code=503)

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)

    plan_dict = body.get("plan")
    intent = (body.get("intent") or body.get("message") or "").strip()
    skip_shortcut = bool(body.get("force_planner"))
    from core import chat_ereignis as _chat_ereignis
    _chat_ereignis.kontext_setzen(body.get("context"))
    # Marke der Anfrage fuer die Custom Spaces (Kopf X-VibeMind-Organisation, ohne Kopf vibemind). Auch
    # fuer Wege ohne die Anfrage (Space eines Plan-Schritts in den Ereignissen): to_thread nimmt sie mit.
    from core import custom_spaces as _cs_marke
    _org = organisation_der_anfrage(request)
    _cs_marke.anfrage_org_setzen(_org)

    # E2E-Trace (2026-06-09): EINE durchgaengige Correlation-ID am Eingang. Faedelt
    # durch ALLE Zweige (auch SoM/som-team/no-plan, die kein plan_id haben) - sie
    # steht in jeder Response + (wo ein Plan existiert) in plan.trace_id, sodass
    # GET /api/trace/{trace_id} die ganze Kette eingabe->...->ausgabe zeigt.
    import uuid as _uuid
    requested_trace_id = body.get("trace_id")
    trace_id = (
        requested_trace_id.strip()
        if isinstance(requested_trace_id, str) and requested_trace_id.strip()
        else "tr_" + _uuid.uuid4().hex[:12]
    )
    _routed_via = None   # wird je Zweig gesetzt (groq/som/som-team/no-plan/easy/meta)

    from core.plan_schema import Plan as _Plan
    plan = None
    _ideen_fest = False     # Plan stammt aus der Ideen-Abkuerzung (ein fester Aufruf)
    _sales_fest = False     # Plan stammt aus den festen Sales-Saetzen (core/sales_saetze)
    _ideen_antwort = ""
    _fest_lesen = ""        # fester Lesesatz eines Space (core/verstehen), z. B. schedule_list
    _space = None           # Space der App aus context.space, None wenn nicht gesendet
    _planer_plan = False    # Plan stammt vom LLM-Planer (nur dort gilt die Mehrdeutigkeits-Pruefung)
    _planer_versucht = False  # der LLM-Planer wurde gefragt (auch wenn er keinen Plan lieferte)
    _bezug = None
    _ideen_kontext = None  # Ideen-Kontext fuer einen festen Ideen-Satz aus einem anderen Reiter
    _mitgebracht = False    # Plan kam im Feld "plan" vom Aufrufer (core/plan_ziele)
    if plan_dict:
        # Ein mitgebrachter Plan wird aus erlaubten Feldern neu ausgestellt: nur freigegebene
        # Faehigkeiten, kein eigenes Ziel. Sonst ein fester Satz; der Grund steht nur als Kennwort
        # im Protokoll, nie ein Inhalt des Plans.
        from core import plan_ziele as _pz
        plan, _grund = _pz.mitgebracht_ausstellen(plan_dict)
        if plan is None:
            logger.warning("[plan-ziele] mitgebrachter Plan abgelehnt: %s", _grund)
            return JSONResponse({"ok": False, "error": _pz.ABLEHNUNG, "final_text": _pz.ABLEHNUNG,
                                 "weg": _pz.WEG_ABGELEHNT, "trace_id": trace_id}, status_code=403)
        _mitgebracht = True
    elif intent:
        _sp.marke("gespraech")
        # Gruss, Dank, blosses ja/ok (core/hoeflichkeit): ob eine Rueckfrage offen war, vor dem
        # Verwerfen unten ablesen; die Antwort kommt nach den Bestaetigungen.
        from core import hoeflichkeit as _hf
        _hf_satz = _hf.antwort(intent, offen=_hf.etwas_offen()) if not skip_shortcut else None
        # White Paper: "Ja, erstellen" gilt nur direkt nach der Rueckfrage mit dem Umfang;
        # jeder andere Satz verwirft sie (core/whitepaper_bestaetigung).
        from core import whitepaper_bestaetigung as _wp
        _wp_antwort = _wp.satz_pruefen(intent)
        # To-do der Bewertung: "Ja, erledigen" gilt nur direkt nach der Rueckfrage mit dem To-do
        # (core/todo_bestaetigung); jeder andere Satz verwirft sie.
        from core import todo_bestaetigung as _td
        _td_antwort = _td.satz_pruefen(intent)
        # Recherche zu einer Bubble: "Ja, recherchieren" gilt nur direkt nach der Vorschau
        # (core/recherche_bubble); jeder andere Satz verwirft sie.
        from core import recherche_bubble as _rb
        _rb_antwort = _rb.satz_pruefen(intent)
        if _rb_antwort and _rb_antwort.get("satz"):
            _trace_lite(pe, trace_id, intent, "recherche-rueckfrage", _rb_antwort["satz"])
            return JSONResponse({"ok": False, "rueckfrage": True, "space": "ideas", "executed": {},
                                 "final_text": _rb_antwort["satz"], "trace_id": trace_id})
        if _rb_antwort and _rb_antwort.get("offen"):
            return await asyncio.to_thread(_recherche_starten, pe, trace_id, intent, _rb_antwort["offen"])
        # Bau im Project Space: "Ja, bauen" gilt nur fuer die eigene Rueckfrage (context.frage_id),
        # vom eigenen Rechner, mit dem Zeichen der App ueber "coding-bauen <frage_id>"
        # (core/coding_auftrag, K8). Andere Saetze lassen die Rueckfrage stehen.
        from core import coding_auftrag as _ca
        from core.desktop_tagesrest import KOPF_EINGABE as _KOPF_EINGABE_CA
        _ca_kontext = body.get("context") if isinstance(body.get("context"), dict) else {}
        _ca_antwort = _ca.satz_pruefen(intent, frage_id=_ca_kontext.get("frage_id"),
                                       zeichen=request.headers.get(_KOPF_EINGABE_CA),
                                       riegel=_ca.riegel_offen(request.headers))
        if _ca_antwort and _ca_antwort.get("satz"):
            _trace_lite(pe, trace_id, intent, "coding-rueckfrage", _ca_antwort["satz"])
            _ca_aus = {"ok": False, "rueckfrage": True, "space": _ca.SPACE, "executed": {},
                       "final_text": _ca_antwort["satz"], "trace_id": trace_id}
            if _ca_antwort.get("grund"):
                _ca_aus["grund"] = _ca_antwort["grund"]
            return JSONResponse(_ca_aus)
        if _ca_antwort and _ca_antwort.get("offen"):
            return await asyncio.to_thread(_coding_starten, pe, trace_id, intent, _ca_antwort["offen"])
        # Antwort auf die Frage nach einer von mehreren gleichnamigen Bubbles (core/verstehen);
        # jeder andere Satz laesst sie verfallen.
        _bubble_wahl = _verstehen.bubble_antwort(intent)
        if _wp_antwort and _wp_antwort.get("satz"):
            _trace_lite(pe, trace_id, intent, "ideen-rueckfrage", _wp_antwort["satz"])
            return JSONResponse({"ok": False, "rueckfrage": True, "space": "ideas", "executed": {},
                                 "final_text": _wp_antwort["satz"], "trace_id": trace_id})
        if _wp_antwort and _wp_antwort.get("argumente"):
            plan = _white_paper_plan(intent, _wp_antwort["argumente"])
            _ideen_fest = True
        if _td_antwort and _td_antwort.get("satz"):
            _trace_lite(pe, trace_id, intent, "ideen-rueckfrage", _td_antwort["satz"])
            return JSONResponse({"ok": False, "rueckfrage": True, "space": "ideas", "executed": {},
                                 "final_text": _td_antwort["satz"], "trace_id": trace_id})
        if _td_antwort and _td_antwort.get("argumente") and plan is None:
            plan = _todo_plan(intent, _td_antwort["argumente"])
            _ideen_fest = True
        # Loeschen: "Ja, loeschen" gilt nur direkt nach der Rueckfrage mit dem Titel; jeder andere
        # Satz verwirft sie (core/loesch_bestaetigung).
        from core import loesch_bestaetigung as _lb
        _lb_antwort = _lb.satz_pruefen(intent)
        if _lb_antwort and _lb_antwort.get("satz"):
            _trace_lite(pe, trace_id, intent, "ideen-rueckfrage", _lb_antwort["satz"])
            return JSONResponse({"ok": False, "rueckfrage": True, "space": "ideas", "executed": {},
                                 "final_text": _lb_antwort["satz"], "trace_id": trace_id})
        if _lb_antwort and _lb_antwort.get("argumente") and plan is None:
            plan = _loesch_plan(intent, _lb_antwort)
            plan.ziel_bubble_id = str(_lb_antwort.get("bubble_id") or "")
            _ideen_fest = True
            _ideen_antwort = str(_lb_antwort.get("antwort") or "")
        # Befoerdern: "Ja" gilt nur direkt nach der Rueckfrage mit Kartenzahl und White Paper;
        # jeder andere Satz verwirft sie (core/befoerdern_bestaetigung).
        from core import befoerdern_bestaetigung as _bf
        _bf_antwort = _bf.satz_pruefen(intent)
        if _bf_antwort and _bf_antwort.get("abgelehnt"):
            _trace_lite(pe, trace_id, intent, "abgelehnt", _bf_antwort["satz"])
            return JSONResponse({"ok": True, "executed": {}, "space": "ideas", "weg": "abgelehnt",
                                 "final_text": _bf_antwort["satz"], "trace_id": trace_id})
        if _bf_antwort and _bf_antwort.get("satz"):
            _trace_lite(pe, trace_id, intent, "ideen-rueckfrage", _bf_antwort["satz"])
            return JSONResponse({"ok": False, "rueckfrage": True, "space": "ideas", "executed": {},
                                 "final_text": _bf_antwort["satz"], "trace_id": trace_id})
        if _bf_antwort and _bf_antwort.get("argumente") and plan is None:
            plan = _loesch_plan(intent, _bf_antwort)      # derselbe feste Ein-Schritt-Plan
            plan.ziel_bubble_id = str(_bf_antwort.get("bubble_id") or "")
            _ideen_fest = True
            _ideen_antwort = str(_bf_antwort.get("antwort") or "")
        if _hf_satz and plan is None:
            # Lauf 22: sonst "Das habe ich nicht verstanden. ..." auf "Danke", "ok", "Hallo".
            _trace_lite(pe, trace_id, intent, "hoeflichkeit", _hf_satz)
            _hf_antwort: Dict[str, Any] = {"ok": True, "executed": {}, "final_text": _hf_satz,
                                           "trace_id": trace_id, "weg": "hoeflichkeit"}
            _hf_space = _verstehen.space_aus_kontext(body.get("context"))
            if _hf_space:
                _hf_antwort["space"] = _hf_space
            return JSONResponse(_hf_antwort)
        # Custom Spaces (core/custom_spaces.py): Ein Satz, der mit "custom." beginnt, erreicht nie den
        # Planer, auch nicht mit force_planner, und nie einen Custom Space ueber einen Direktweg
        # (Stufe 5 ist abgeschaltet). Ohne den Beleg der App fuer genau diesen Satz bekommt jeder
        # solche Satz die Ablehnung, fuer bekannte und unbekannte Namen dieselbe: wer nicht tippt,
        # erfaehrt nicht, welche Custom Spaces es gibt. Mit dem Beleg: ein fester Hinweis auf normale
        # Saetze. Danach Stufe 6 (_custom_space_stufe): ein getippter Satz fuer einen freien Custom
        # Space geht ueber die Weiche zum Agenten; alles andere laeuft unveraendert weiter.
        # Ohne Zusatzdatei trifft nichts davon zu, und der Satz laeuft wie bisher. Dasselbe gilt, wenn die
        # Marke der Anfrage keinen Custom Space hat: Spaces anderer Marken sind fuer sie nicht vorhanden.
        if plan is None:
            from core import custom_spaces as _cs
            if _cs.sieht_aus_wie_custom(intent, _org):
                from core.desktop_tagesrest import KOPF_EINGABE as _cs_kopf, herkunft_pruefen as _cs_herkunft
                from core.herkunft import ABLEHNUNG as _cs_ablehnung
                # Ins Plan-Protokoll ein fester Platzhalter statt des Satzes: custom.x.y {...} kann
                # Angaben tragen (Spec 6.7). Mit chat=False nutzt _ehrlich den Satz sonst nicht.
                if _cs_herkunft(body.get("context"), intent, request.headers.get(_cs_kopf),
                                plan_vom_aufrufer=False) != "getippt":
                    _custom_protokoll_setzen(request, CUSTOM_PLATZHALTER, _cs_ablehnung)
                    return await _ehrlich(pe, trace_id, CUSTOM_PLATZHALTER, "custom-abgelehnt", _cs_ablehnung, None,
                                          chat=False)
                _custom_protokoll_setzen(request, CUSTOM_PLATZHALTER, _cs.NORMALE_SAETZE)
                return await _ehrlich(pe, trace_id, CUSTOM_PLATZHALTER, "custom-hinweis", _cs.NORMALE_SAETZE, None,
                                      chat=False)
            # force_planner ueberspringt diese Stufe absichtlich nicht: Spec 6.1 nennt genau drei Vorbedingungen.
            if not _mitgebracht:
                _cs_antwort = await _custom_space_stufe(request, pe, trace_id, intent, body)
                if _cs_antwort is not None:
                    return _cs_antwort
        # Vorschlag bei geaenderter Karte: zeigen, uebernehmen, verwerfen (aus jedem Reiter).
        from core.ideen_vorschlag import satz_art as _vorschlag_art
        _vs_art = _vorschlag_art(intent) if plan is None and not skip_shortcut else None
        if _vs_art:
            plan, _ideen_antwort, _vs_felder = await asyncio.to_thread(
                _vorschlag_behandeln, _vs_art, intent, body.get("context"))
            if plan is None:
                _trace_lite(pe, trace_id, intent, "ideen-vorschlag", _ideen_antwort)
                return JSONResponse({"ok": not _vs_felder.get("hinweis"), "space": "ideas", "executed": {},
                                     "final_text": _ideen_antwort, "trace_id": trace_id, **_vs_felder})
            _ideen_fest = True
        # Space der App (context.space) als Signal: feste Lesesaetze aller Spaces zuerst, egal
        # welcher Reiter (core/verstehen); ehrliche Saetze fuer Spaces ohne laufenden Weg.
        # Ein fester Satz laeuft ohne Planer.
        _sp.marke("muster")
        _space = _verstehen.space_aus_kontext(body.get("context"))
        # Sales-Space: feste Lesesaetze als Auftrag ins Auftragsbuch (core/sales_saetze), ohne
        # Planer und ohne Modell. Nur lesende Arten; freigegeben und versendet wird nur bei Sales.
        if not skip_shortcut and plan is None and not _bubble_wahl and _space == "sales":
            plan, _sales_frage = _try_sales_abkuerzung(intent, body.get("context"))
            if _sales_frage:
                _trace_lite(pe, trace_id, intent, "sales-rueckfrage", _sales_frage)
                return JSONResponse({"ok": False, "rueckfrage": True, "space": "sales", "executed": {},
                                     "final_text": _sales_frage, "trace_id": trace_id, "weg": "sales"})
            _sales_fest = plan is not None
        # "Bau mir ...": erst die Rueckfrage, gebaut wird erst nach "Ja, bauen" (core/coding_auftrag).
        if not skip_shortcut and plan is None and not _bubble_wahl and _ca.ist_bauauftrag(intent, _space):
            # Nur vom eigenen Rechner und nicht aus einer Webseite (K8); sonst gar keine Rueckfrage.
            if not _ca.riegel_offen(request.headers):
                _trace_lite(pe, trace_id, intent, "coding-rueckfrage", _ca.NUR_AUS_DER_APP)
                return JSONResponse({"ok": False, "rueckfrage": True, "space": _ca.SPACE, "executed": {},
                                     "final_text": _ca.NUR_AUS_DER_APP, "trace_id": trace_id, "weg": "coding",
                                     "grund": "nur_aus_der_app"})
            _ca_frage = await asyncio.to_thread(_ca.rueckfrage, intent)
            _trace_lite(pe, trace_id, intent, "coding-rueckfrage", _ca_frage["satz"])
            _ca_aus = {"ok": False, "rueckfrage": True, "space": _ca.SPACE, "executed": {},
                       "final_text": _ca_frage["satz"], "trace_id": trace_id, "weg": "coding"}
            if _ca_frage.get("frage_id"):
                _ca_aus["frage_id"] = _ca_frage["frage_id"]
            return JSONResponse(_ca_aus)
        if not skip_shortcut and plan is None and not _bubble_wahl:
            _lesen = _verstehen.feste_lesefrage(intent, _space)
            if _lesen and _lesen.get("antwort"):
                return await _ehrlich(pe, trace_id, intent, "noch-nicht", _lesen["antwort"], _space)
            if _lesen and _lesen.get("capability"):
                # Geht der Weg sicher nicht (Rowboat ohne Karten), gleich der genaue Satz:
                # kein Plan, also kein plan_started und kein Sprung in den Space (Lauf 17).
                _vorher = _verstehen.FESTE_VORPRUEFUNGEN.get(_lesen["capability"])
                _vorher_satz = None
                if _vorher is not None:
                    try:
                        _vorher_satz = _vorher()
                    except Exception:  # noqa: BLE001
                        _vorher_satz = None
                if _vorher_satz:
                    _trace_lite(pe, trace_id, intent, "lesen-fehlt", _vorher_satz)
                    _vorher_antwort: Dict[str, Any] = {"ok": False, "executed": {}, "final_text": _vorher_satz,
                                                       "trace_id": trace_id, "weg": "lesen-fehlt"}
                    if _space:
                        _vorher_antwort["space"] = _space
                    return JSONResponse(_vorher_antwort)
                plan = _fester_leseplan(intent, _lesen["capability"])
                _fest_lesen = _lesen["capability"] if plan is not None else ""
        # Ideen-Space: feste Saetze laufen ohne Planer und ohne Modell. Die App gibt
        # dafuer ihren Kontext mit; Namen werden daraus aufgeloest, nie geraten.
        # "Halt fest: X in der Bubble Y": die Bubble kommt aus dem Satz, nicht aus mitgeschicktem
        # (womoeglich altem) Kontext; der Satz laeuft unten ueber die Bubble-Liste.
        _bubble_im_satz = _verstehen.regel_an() and _verstehen.bubble_aus_dem_satz(intent)
        if (plan is None and not _bubble_wahl and not skip_shortcut and not _bubble_im_satz
                and isinstance(body.get("context"), dict)):
            # In einem Faden: die Suche nach Bedeutung bettet bis zu 60 Karten ein (blockiert sonst die Schleife).
            plan, _ideen_frage, _ideen_antwort = await asyncio.to_thread(
                _try_ideen_abkuerzung, intent, body.get("context"), getattr(state, "qdrant_kg", None))
            if _ideen_frage:
                _trace_lite(pe, trace_id, intent, "ideen-rueckfrage", _ideen_frage)
                return JSONResponse({
                    "ok": False, "rueckfrage": True, "space": "ideas", "executed": {},
                    "final_text": _ideen_frage, "trace_id": trace_id,
                })
            if plan is None and _ideen_antwort:
                # Im Gehirn erledigt, ohne Plan und ohne Werkzeug (White Paper abbrechen).
                # "status: abgebrochen" sagt der App: die Standzeile "arbeitet ..." ist zu Ende.
                _trace_lite(pe, trace_id, intent, "ideen-lokal", _ideen_antwort)
                return JSONResponse({
                    "ok": True, "space": "ideas", "executed": {}, "status": "abgebrochen",
                    "final_text": _ideen_antwort, "trace_id": trace_id,
                })
            _ideen_fest = plan is not None
            if _ideen_fest:
                plan.ziel_bubble_id = _ziel_bubble(body.get("context"))
        # Lesefrage nach einem Bereich ("Was steht in meinem Journal?", "Welche Events stehen
        # an?"): kein Kartentitel und kein fremder Muster-Treffer (Nachmessung: Events liefen zu
        # den Auftraegen), sondern ein ehrlicher Satz. Eine Karte genau dieses Namens hat oben
        # schon gegriffen.
        if not skip_shortcut and plan is None and not _bubble_wahl and _verstehen.regel_an():
            _bereich = _verstehen.bereichsfrage(intent)
            if _bereich:
                _bereich_space = _bereich["space"] or _space
                return await _ehrlich(pe, trace_id, intent, "nicht-verstanden",
                                _verstehen.nicht_verstanden(_bereich_space), _bereich_space)
        # Phase 11.Q2 — Capability-Router shortcut. If the router has a
        # high-confidence regex match for a single-action intent, skip
        # the LLM planner and build a 1-hop plan directly. Wrapped in
        # try/except so any bug here falls through to the LLM path
        # instead of 500'ing the whole request.
        if not skip_shortcut and plan is None:
            try:
                plan = _try_capability_shortcut(state, intent,
                                                None if _bubble_im_satz else body.get("context"))
            except Exception as e:
                logger.exception(f"[multihop] shortcut crashed for intent={intent!r}: {e}")
                plan = None  # fall through to LLM
            if plan is OFFENE_BUBBLE_OHNE_WEG:
                return await _ehrlich(pe, trace_id, intent, "nicht-verstanden",
                                _verstehen.nicht_verstanden("ideas"), "ideas")

        # Feste Ideen-Saetze aus einem anderen Reiter (z. B. "Halt fest: ... in der Bubble X" aus
        # Video): sie gehoeren zum Ideen-Bereich und laufen dort, mit Sprung. Nur wenn der Satz
        # eine Bubble oder den Ideen-Bereich nennt, damit "Zurück" in Rowboat nicht ins Ideen-
        # Canvas greift.
        if not skip_shortcut and plan is None and (_bubble_wahl or _bubble_im_satz or (
                _space != "ideas" and _verstehen.regel_an() and _verstehen.ideen_satz_von_aussen(intent))):
            _ideen_kontext = {"space": "ideas"}
            _ideen_satz = intent
            _bubble_name, _rest = (None, intent) if _bubble_wahl else _verstehen.bubble_name_im_satz(intent)
            if _bubble_wahl:
                # Antwort auf "Es gibt 2 Bubbles mit dem Titel ...": der gemerkte Satz laeuft
                # in der gewaehlten Bubble.
                _ideen_kontext["bubble"] = _bubble_wahl["bubble"]
                _ideen_kontext["gemerkter_satz"] = True
                _ideen_satz = _bubble_wahl["rest"]
            elif _bubble_name:
                # "in der Bubble X": vor dem Aufruf ueber die Bubble-Liste lesen (kein Modell);
                # genau ein Titel -> diese Bubble gilt als offen, sonst Rueckfrage.
                _zeilen = await _bubbles_suchen(_bubble_name)
                _gewaehlt, _frage = _verstehen.bubble_waehlen(_bubble_name, _zeilen)
                if _gewaehlt is None:
                    _verstehen.bubble_frage_merken(_rest, _bubble_name, _zeilen)
                    _trace_lite(pe, trace_id, intent, "ideen-rueckfrage", _frage)
                    return JSONResponse({"ok": False, "rueckfrage": True, "space": "ideas", "executed": {},
                                         "final_text": _frage, "trace_id": trace_id, "weg": "ideen"})
                _ideen_kontext["bubble"] = _gewaehlt
                _ideen_satz = _rest
            plan, _ideen_frage, _ideen_antwort = await asyncio.to_thread(
                _try_ideen_abkuerzung, _ideen_satz, _ideen_kontext, getattr(state, "qdrant_kg", None))
            if _ideen_frage:
                _trace_lite(pe, trace_id, intent, "ideen-rueckfrage", _ideen_frage)
                return JSONResponse({"ok": False, "rueckfrage": True, "space": "ideas", "executed": {},
                                     "final_text": _ideen_frage, "trace_id": trace_id, "weg": "ideen"})
            if plan is None and _ideen_antwort:
                _trace_lite(pe, trace_id, intent, "ideen-lokal", _ideen_antwort)
                return JSONResponse({"ok": True, "space": "ideas", "executed": {}, "status": "abgebrochen",
                                     "final_text": _ideen_antwort, "trace_id": trace_id})
            _ideen_fest = plan is not None
            if _ideen_fest:
                plan.ziel_bubble_id = _ziel_bubble(_ideen_kontext)
            if not _ideen_fest:
                _ideen_kontext = None

        # Space beim Namen: starkes Signal vor dem Planer (feste Saetze und Muster-Treffer haben
        # schon gegriffen und gelten immer, mit Sprung). Nennt der Satz einen Space ohne
        # laufenden Weg, kommt "Im Bereich ... kann ich das noch nicht" statt eines fremden
        # Ergebnisses (Rundgang: "Wie ist der Stand im SWE Design?" -> Ideen-Statistik).
        if plan is None:
            _sp.marke("einordnung")
        _genannt = _verstehen.genannter_space(intent) if plan is None else None
        if plan is None and _genannt in _verstehen.OHNE_WEG and _verstehen.regel_an():
            return await _ehrlich(pe, trace_id, intent, "kein-weg", _verstehen.kein_weg(_genannt), _genannt)
        # Fuer Beispiele im "nicht verstanden"-Satz: der genannte Space vor dem der App.
        _bezug = _genannt or _space

        # Phase A (2026-06-08): SEMANTISCHES schwierigkeits-basiertes Routing.
        # Ersetzt das fragile Verb-Zählen (_looks_like_multi_action) durch einen
        # Qwen-Cosine-Klassifikator (difficulty_router): easy→Chat, medium→
        # Shortcut/Groq, hard→SoM, insane→AutoGen(Phase B; bis dahin SoM). Löst
        # den Fall "erstelle Excel" (1 Verb, aber komplex → hard → SoM) der am
        # Verb-Zählen vorbeirutschte. Kill-Switch DIFFICULTY_ROUTING=0 → altes
        # Multi-Action-Verhalten. Klassifikation ist robust gekapselt (Fehler →
        # Heuristik), darf den Handler nie 500'en.
        som_route = False
        if plan is None:
            use_som = os.environ.get("SOM_AS_PLANNER", "1") not in ("0", "false", "False")
            diff_on = os.environ.get("DIFFICULTY_ROUTING", "1") not in ("0", "false", "False")
            level = None
            cls = None
            _unverstanden = False
            if diff_on:
                try:
                    from core.difficulty_router import get_router, handler_for
                    # classify() macht einen Qwen-Embedding-Forward-Pass (CPU-schwer)
                    # + beim ersten Call den ~148s-Modell-Cold-Load. SYNC auf dem
                    # async Event-Loop wuerde das ALLE Requests blockieren (jeder
                    # classify pegte einen Core + starvte HTTP — root-caused 2026-06-08).
                    # In den Threadpool offloaden, wie die SoM/som-team-Dispatches.
                    import asyncio as _asyncio
                    _loop = _asyncio.get_running_loop()
                    cls = await _loop.run_in_executor(None, get_router().classify, intent)
                    level = cls.get("level")
                    _sp.station("einordnung", level)
                    _unverstanden = _verstehen.unter_schwelle(cls)
                    handler = handler_for(level)
                    logger.info(f"[multihop] difficulty={level} handler={handler} "
                                f"({cls.get('method')}, {cls.get('reason')}) intent={intent[:60]!r}")
                except Exception as e:  # noqa: BLE001 — Klassifikation darf nie 500'en
                    logger.warning(f"[multihop] difficulty classify failed ({e}), Verb-Heuristik")
                    level = None

            if level == "meta":
                # System-/Meta-Nachricht (Konversations-Summary, zurückgespielter
                # Transcript) — KEIN planbarer Intent. NIE an SoM/Groq geben (war
                # Root-Cause des SoM-Run-Storms 2026-06-08). Höflich abweisen.
                logger.info(f"[multihop] meta-Nachricht abgewiesen (kein Plan): {intent[:60]!r}")
                _trace_lite(pe, trace_id, intent, "meta-reject", "")
                return JSONResponse({
                    "ok": True, "difficulty": "meta", "executed": {}, "skipped": True,
                    "final_text": "", "trace_id": trace_id,
                })

            if level not in ("easy", "meta") and _verstehen.planer_nur_mit_weg():
                # Regel "Planer nur im Space mit Weg" (core/verstehen): der Cosinus entscheidet
                # nicht, solange er Sinn und Unsinn kaum trennt (Eichung 23.11.2026).
                if not _verstehen.planer_erlaubt(_space, intent):
                    logger.info(f"[verstehen] kein Planer: space={_space} bezug={_bezug} "
                                f"cos={cls.get('score', 0.0) if isinstance(cls, dict) else 0.0:.2f} "
                                f"intent={intent[:60]!r}")
                    return await _ehrlich(pe, trace_id, intent, "nicht-verstanden",
                                    _verstehen.nicht_verstanden(_bezug), _bezug)
                _unverstanden = False

            if _unverstanden:
                # Zu weit vom naechsten Anker: nicht raten, keinen Planer und keinen Agenten
                # starten (Rundgang 23.11.2026: cos 0,35-0,72 ging an den Planer).
                logger.info(f"[verstehen] nicht verstanden: cos={cls.get('score', 0.0):.2f} "
                            f"< {_verstehen.schwelle():.2f} anker={cls.get('anchor')!r} "
                            f"space={_bezug} intent={intent[:60]!r}")
                return await _ehrlich(pe, trace_id, intent, "nicht-verstanden",
                                _verstehen.nicht_verstanden(_bezug), _bezug)

            if level == "easy" and _verstehen.regel_an() and _verstehen.kurztext(intent):
                # Kurztext ("hmm") ist keine Frage: nicht an den Chat-Handler, dessen
                # Auffangtext englisch zurueckkam (Nachmessung 23.11.2026).
                return await _ehrlich(pe, trace_id, intent, "nicht-verstanden",
                                _verstehen.nicht_verstanden(_bezug), _bezug)

            if level == "easy":
                # einfache Frage/Smalltalk → direkte Chat-Antwort, KEIN Planer.
                # brain_chat.send(msg) -> BrainChatResponse (.to_dict()), sync →
                # im Threadpool, damit der Event-Loop frei bleibt.
                _sp.marke("planung", "easy-chat")
                bc = getattr(state, "brain_chat", None)
                reply = None
                if bc is not None:
                    try:
                        import asyncio as _asyncio
                        loop = _asyncio.get_running_loop()
                        resp = await loop.run_in_executor(None, bc.send, intent)
                        d = resp.to_dict() if hasattr(resp, "to_dict") else (resp or {})
                        if isinstance(d, dict):
                            reply = d.get("text") or d.get("reply") or d.get("response") or d.get("message")
                        elif isinstance(d, str):
                            reply = d
                    except Exception as e:  # noqa: BLE001
                        logger.warning(f"[multihop] easy-chat failed ({e})")
                _final = (reply.strip() if isinstance(reply, str) and reply.strip() else "Alles klar.")
                if _verstehen.regel_an() and (_verstehen.englisch(_final) or _verstehen.rohtext(_final)):
                    # Englische oder rohe Auffangtexte des Chat-Handlers verlassen das Gehirn nie.
                    logger.info(f"[verstehen] Chat-Antwort nicht deutsch/roh verworfen: {_final[:80]!r}")
                    return await _ehrlich(pe, trace_id, intent, "nicht-verstanden",
                                    _verstehen.nicht_verstanden(_bezug), _bezug, chat=False)
                _trace_lite(pe, trace_id, intent, "easy-chat", _final)
                return JSONResponse({
                    "ok": True, "difficulty": "easy", "executed": {},
                    "final_text": _final, "trace_id": trace_id,
                })

            if level == "insane" and os.environ.get("INSANE_AUTOGEN", "0") in ("1", "true", "True"):
                # Phase B: vage/explorative Intents → dynamisches AutoGen-Capability-
                # Team (SelectorGroupChat). async wie SoM (Ergebnis per Telegram).
                # Default AUS (INSANE_AUTOGEN=0) → insane fällt unten auf SoM zurück
                # (sicher, solange das Team-Geschütz nicht breit verifiziert ist).
                _sp.marke("planung", "som-team")
                try:
                    from core.capability_targets import build_executor
                    ex = build_executor("openfang:som-team")
                    # call_with_arg ist SYNC (requests.post an OpenFang). Auf dem
                    # async Event-Loop wuerde das ALLE Requests blockieren
                    # (Handler-Starvation, root-caused 2026-06-08) → in den
                    # Threadpool offloaden, wie der easy/SoM-Pfad.
                    import asyncio as _asyncio
                    _loop = _asyncio.get_running_loop()
                    # _trace_id mitgeben (Phase 2b): der som-team-Worker pusht seine
                    # Stage-Events unter derselben trace_id zurueck an den Trace.
                    res = await _loop.run_in_executor(
                        None, lambda: ex.call_with_arg(intent, extra_params={"_intent": intent, "_trace_id": trace_id}))
                    reply = ""
                    if isinstance(res, dict):
                        reply = res.get("response") or res.get("final_text") or ""
                    _final = (reply.strip() if isinstance(reply, str) and reply.strip()
                              else "An das Multi-Agent-Team übergeben — das Ergebnis kommt per Telegram.")
                    _trace_lite(pe, trace_id, intent, "som-team", _final)
                    return JSONResponse({
                        "ok": True, "difficulty": "insane", "autogen": True, "executed": {},
                        "final_text": _final, "trace_id": trace_id,
                    })
                except Exception as e:  # noqa: BLE001 — Team-Dispatch-Fehler → SoM-Fallback
                    logger.warning(f"[multihop] som-team dispatch failed ({e}), Fallback SoM")

            if use_som and (level in ("hard", "insane") or
                            (level is None and _looks_like_multi_action(intent.lower())) or
                            pl is None):
                # hard → SoM; insane → SoM-Fallback (wenn INSANE_AUTOGEN aus/fehlgeschlagen).
                # level None (Klassifikation aus/fehlgeschlagen) → alte Verb-Heuristik.
                som_route = True  # -> SoM-Dispatch unten, KEIN Groq-Versuch
            else:
                # medium (1 klare Aktion) → Shortcut hat schon gegriffen oder
                # Groq-Multihop versuchen (wie bisher).
                if pl is None:
                    return JSONResponse({"error": "planner not loaded — pass a 'plan' instead"}, status_code=503)
                # Baustein A — inject the learned agent-sequence as a planner prior
                # (no-op unless SEQUENCE_LEARNER_ENABLED). The LLM stays in control;
                # this only hints the proven decomposition.
                _plan_ctx = None
                try:
                    from core.sequence_learner import suggest_sequence
                    _sug = suggest_sequence(intent=intent)
                    if _sug and _sug.get("sequence"):
                        _seq = " → ".join(_sug["sequence"])
                        _plan_ctx = {"hint": (
                            f"A similar intent succeeded {_sug['ok']}x with this agent "
                            f"sequence: {_seq}. Prefer it unless the intent clearly differs."
                        )}
                except Exception:
                    _plan_ctx = None
                # Phase 11.T.4 — async planning path; falls back to threadpool
                _sp.marke("planung", "planer")
                aplan_fn = getattr(pl, "aplan", None)
                if aplan_fn is not None:
                    plan = await (aplan_fn(intent, context=_plan_ctx) if _plan_ctx else aplan_fn(intent))
                else:
                    import asyncio as _asyncio
                    loop = _asyncio.get_running_loop()
                    if _plan_ctx:
                        plan = await loop.run_in_executor(None, lambda: pl.plan(intent, context=_plan_ctx))
                    else:
                        plan = await loop.run_in_executor(None, pl.plan, intent)
                _planer_plan = plan is not None
                _planer_versucht = True
    else:
        return JSONResponse({"error": "intent or plan required"}, status_code=400)

    # Nachmessung nach Lauf 19 (55): Unter der Regel "Planer nur im Space mit Weg" ist ein Planer
    # ohne Plan kein Fall fuer den SoM-Planer (Budget, Telegram), sondern "nicht verstanden".
    if plan is None and _planer_versucht and _verstehen.planer_nur_mit_weg():
        logger.info(f"[verstehen] Planer ohne Plan: space={_bezug} intent={intent[:60]!r}")
        return await _ehrlich(pe, trace_id, intent, "nicht-verstanden", _verstehen.nicht_verstanden(_bezug), _bezug)

    # SoM-Dispatch: einheitlicher Pfad für (a) mehrstufige Intents (som_route)
    # und (b) Groq-Multihop-Versagen ("no plan", SOM_NOPLAN_FALLBACK=1 default).
    # som-planner ist async (antwortet sofort, Ergebnis kommt per Telegram) —
    # blockiert diesen Handler nicht. Reuse build_executor (self-healing gg
    # OpenFang-Agent-respawns).
    if plan is None and intent and (
        som_route or os.environ.get("SOM_NOPLAN_FALLBACK", "1") not in ("0", "false", "False")
    ):
        _sp.marke("planung", "som-planner")
        try:
            from core.capability_targets import build_executor
            ex = build_executor("openfang:som-planner")
            # SYNC call_with_arg (requests.post) → in den Threadpool, sonst
            # blockiert es den Event-Loop + starvt alle anderen Requests
            # (Handler-Starvation, root-caused 2026-06-08).
            import asyncio as _asyncio
            _loop = _asyncio.get_running_loop()
            res = await _loop.run_in_executor(
                None, lambda: ex.call_with_arg(intent, extra_params={"_intent": intent, "_trace_id": trace_id}))
            reply = ""
            if isinstance(res, dict):
                reply = res.get("response") or res.get("final_text") or ""
            _final = (reply.strip() if isinstance(reply, str) and reply.strip()
                      else "An den SoM-Planner übergeben — das Ergebnis kommt per Telegram, sobald der Plan fertig ist.")
            _trace_lite(pe, trace_id, intent, "som-planner", _final)
            return JSONResponse({
                "ok": True, "som": True, "executed": {},
                "final_text": _final, "trace_id": trace_id,
            })
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[multihop] som-planner dispatch failed for intent={intent!r}: {e}")
            # fällt durch auf den "no plan"-Pfad unten

    if plan is None:
        _trace_lite(pe, trace_id, intent, "no-plan", "")
        return JSONResponse({"ok": False, "error": "planner returned no plan", "trace_id": trace_id,
                             "final_text": _verstehen.nicht_verstanden(_space)})

    # Space der App ist ein Gewicht, keine Grenze: Ein Planer-Plan, der eindeutig in einem
    # anderen Space liegt, laeuft (mit Sprung). Trifft er mehrere Spaces etwa gleich gut,
    # ist die Zuordnung unsicher: dann kein Lauf, sondern der ehrliche Satz mit Beispielen
    # aus dem aktuellen Space. Mitgebrachte, feste und Muster-Plaene sind ausgenommen.
    if (_planer_plan and _verstehen.regel_an()
            and _verstehen.gemischter_plan([h.capability for h in (plan.hops or [])])):
        logger.info(f"[verstehen] Plan trifft mehrere Spaces "
                    f"{sorted(_verstehen.plan_spaces(h.capability for h in plan.hops))}, "
                    f"space={_space} intent={intent[:60]!r}")
        return await _ehrlich(pe, trace_id, intent, "mehrdeutig", _verstehen.nicht_verstanden(_space), _space)

    # Nachmessung nach Lauf 19 (55): Ein Planer-Plan mit einem Schritt ohne bekannte Faehigkeit
    # ("unknown") lief 18 s, buchte eine Pruefung und endete mit dem Fehlersatz. Das ist kein
    # Auftrag: ruhige Rueckfrage, nichts ausfuehren.
    if _planer_plan and _verstehen.planer_nur_mit_weg():
        _register = None
        try:
            _cr = getattr(state, "capability_router", None)
            if _cr is not None:
                _register = {c["capability"] for c in _cr.list_capabilities()}
        except Exception:  # noqa: BLE001 - ohne Register zaehlt nur der leere Name
            _register = None
        if _verstehen.plan_ohne_faehigkeit([h.capability for h in (plan.hops or [])], _register):
            logger.info(f"[verstehen] Planer-Plan ohne bekannte Faehigkeit "
                        f"{[h.capability for h in (plan.hops or [])]}, space={_bezug} intent={intent[:60]!r}")
            return await _ehrlich(pe, trace_id, intent, "nicht-verstanden", _verstehen.nicht_verstanden(_bezug), _bezug)

    # Run executor in a thread so FastAPI's main loop is free to handle
    # any nested HTTP calls (brain:GET:/api/X targets recurse into us).
    # NOTE: pe.execute remains sync (ThreadPoolExecutor + thread-mutexes
    # internally) — wrapping it in to_thread is the right call.
    import asyncio as _asyncio
    # E2E-Trace: trace_id auf den Plan setzen, bevor der Executor laeuft — so landet
    # sie im PlanRecorder-Snapshot (plan_executor finally) + stages[] tragen sie.
    try:
        plan.trace_id = trace_id
        plan._stages.append({"stage": "plan", "component": "multihop_execute",
                             "ts": __import__("time").time(),
                             "outcome": "plan_mitgebracht" if _mitgebracht else "plan_ready"})
    except Exception:  # noqa: BLE001
        pass
    # K1: Antwortkanal nur aus der festen Whitelist (nie ein Zustellziel vom Aufrufer
    # uebernehmen, keine chat_id durchreichen).
    _kanal_roh = body.get("antwortkanal")
    _art = _kanal_roh.get("art") if isinstance(_kanal_roh, dict) else None
    antwortkanal = {"art": _art if isinstance(_art, str) and _art in ("api", "telegram", "dashboard") else "api"}
    # "getippt" behauptet nicht der Aufrufer: Die App belegt es je Satz mit einem Zeichen aus dem
    # gemeinsamen Schluessel. Ein mitgebrachter Plan gilt nie als getippt.
    from core.desktop_tagesrest import KOPF_EINGABE as _KOPF_EINGABE, herkunft_pruefen as _herkunft_pruefen
    _sp.marke("ausfuehrung")
    exec_result = await _asyncio.to_thread(
        pe.execute, plan, antwortkanal=antwortkanal,
        eingabe_herkunft=_herkunft_pruefen(
            body.get("context"), str(body.get("intent") or body.get("message") or "").strip(),
            request.headers.get(_KOPF_EINGABE),
            plan_vom_aufrufer=body.get("plan") is not None,
        ),
    )
    _sp.marke("ergebnis")
    # MH-5a (Phase 0) — top-level plan_id: the reward-capable correlate.
    # POST /api/multihop/plan/{plan_id}/reward and /api/decisions/reward both
    # key on plan_id; the voice bridge reads data.get("plan_id") — nested-only
    # (plan.plan_id) meant a voice-side reward could never fire.
    out: Dict[str, Any] = {
        "ok": exec_result.get("ok"),
        "trace_id": trace_id,
        "plan_id": plan.plan_id,
        **exec_result,
    }
    # Augen des Desktop-Space: Saetze mit Fenstertitel nur fuer Chat und Standzeile. Sie stehen
    # nur in dieser Antwort, nie im Plan-Schnappschuss (dort nur Wahrheitswerte).
    try:
        from core.desktop_sicht import saetze_fuer_plan
        _sicht = saetze_fuer_plan(plan.plan_id)
        if _sicht:
            out["sicht"] = _sicht
    except Exception:  # noqa: BLE001
        pass

    # K1: wartet ein Agenten-Auftrag, sofort quittieren - keine LLM-Synthese.
    from core.agent_auftraege import offene_auftraege, quittung
    _auftraege = offene_auftraege(exec_result)
    if _auftraege:
        out["auftraege"] = _auftraege
        out["final_text"] = quittung(_auftraege)
        # Angenommen ist nicht gescheitert: der Plan steht auf ok=False/pending=True, weil
        # das Ergebnis noch aussteht. Die App las daraus "✕ fehlgeschlagen" (Arbeitslauf
        # 23.11.2026). Nach aussen: angenommen, arbeitet.
        out["ok"] = True
        out["pending"] = True
        out["status"] = "angenommen"
        # Angenommen ist auch nicht fertig: kein "✓ fertig", bis der Abschluss kommt.
        out["fertig"] = False
        # Die Dauer bis zur Annahme ist nicht die des Laufs; sie kommt mit dem Abschluss.
        out.pop("elapsed_s", None)
        try:
            pe.recorder.attach_final(plan.plan_id, out["final_text"])
        except Exception:  # noqa: BLE001
            pass
        return JSONResponse(out)

    # Fester Aufruf: der Antworttext steht fest, ein Modell formuliert nichts. Das gilt
    # fuer Plaene der Ideen-Abkuerzung und fuer die aelteren Ein-Schritt-Abkuerzungen
    # "zurueck" und "zeige meine Bubbles" (deren Rohtext stand sonst im Chat).
    # Ein-Schritt-Plan auf eine Faehigkeit mit festem Lesesatz, der nicht ueber den Satz kam
    # (alte Abkuerzung, Planer): dieselbe Antwort wie der feste Satz. Sonst stand bei success
    # True "nicht lesbar" und der Plan auf fehlgeschlagen (Lauf 17, desktop_fenster aus Ideen).
    if not _fest_lesen and not _ideen_fest:
        try:
            _hops = list(getattr(plan, "hops", None) or [])
            if len(_hops) == 1 and _hops[0].capability in _verstehen.FESTE_ANTWORTEN:
                _fest_lesen = _hops[0].capability
        except Exception:  # noqa: BLE001
            pass
    if not _sales_fest:
        # Ein Ein-Schritt-Plan auf sales.auftrag_lesen (Planer) antwortet mit dem festen Satz,
        # nie mit einer Synthese (core/sales_antwort, Ergebnis schon im Ausfuehrer gekuerzt).
        try:
            _sh = list(getattr(plan, "hops", None) or [])
            _sales_fest = len(_sh) == 1 and _sh[0].capability == "sales.auftrag_lesen"
        except Exception:  # noqa: BLE001
            _sales_fest = False
    if _sales_fest:
        _fest = _sales_antwort(plan, exec_result)
    elif _fest_lesen:
        _fest = _lese_antwort(plan, exec_result, _fest_lesen, intent)
    else:
        _fest = _feste_antwort(plan, exec_result, _ideen_fest, _ideen_antwort,
                               _ideen_kontext if _ideen_kontext is not None else body.get("context"))
    if _fest is not None:
        _protokoll = _fest.pop("_protokoll", None)
        out.update(_fest)
        if _verstehen.schritte_ohne_antwort(out.get("executed")):
            out["ok"] = False
        try:
            pe.recorder.attach_final(plan.plan_id, _protokoll or out["final_text"])
        except Exception:  # noqa: BLE001
            pass
        _abschluss_berichtigen(pe, plan, exec_result, out)
        return JSONResponse(out)

    # Nachmessung (55), 24.11.2026: Ein Planer-Plan (kein fester Satz, keine Bubble im Satz), von
    # dem kein Schritt gelingt, ist unter der Regel "Planer nur im Space mit Weg" kein Fehlschlag
    # eines Auftrags, sondern ein nicht verstandener Satz: ruhige Rueckfrage statt Fehlersatz,
    # keine Synthese. Der technische Grund bleibt im Plan-Schnappschuss. Nur ohne offene Bubble:
    # Mit offener Bubble hat der Satz einen Gegenstand, ein Scheitern bleibt ein Fehler.
    _kontext_roh = body.get("context")
    _ohne_bubble = not (isinstance(_kontext_roh, dict) and _kontext_roh.get("bubble"))
    if (_planer_plan and _ohne_bubble and _verstehen.planer_nur_mit_weg() and not exec_result.get("ok")
            and _verstehen.kein_schritt_gelungen(exec_result.get("executed"))):
        logger.info(f"[verstehen] Planer-Plan ohne gelungenen Schritt "
                    f"{[h.capability for h in (plan.hops or [])]}, space={_bezug} intent={intent[:60]!r}")
        _satz = _verstehen.nicht_verstanden(_bezug)
        try:
            pe.recorder.attach_final(plan.plan_id, _satz)
        except Exception:  # noqa: BLE001
            pass
        return await _ehrlich(pe, trace_id, intent, "nicht-verstanden", _satz, _bezug, chat=False)  # Plan lief schon: fest

    # Optional final synthesis — Phase 11.T.4 uses asynthesize() so the
    # synth LLM call doesn't burn a threadpool worker.
    # Riegel (core/plan_ziele): Ein mitgebrachter Plan geht an kein Modell, auch nicht mit einem
    # Satz im Koerper daneben; der Aufrufer liest ``executed``.
    if syn is not None and not _mitgebracht and (intent or plan.intent):
        try:
            asynth = getattr(syn, "asynthesize", None)
            if asynth is not None:
                text = await asynth(
                    intent=intent or plan.intent,
                    plan=plan,
                    executed=exec_result.get("executed", {}),
                    state=exec_result.get("state", {}),
                    custom_prompt=plan.final_synthesis_prompt or None,
                )
            else:
                text = await _asyncio.to_thread(
                    syn.synthesize,
                    intent=intent or plan.intent,
                    plan=plan,
                    executed=exec_result.get("executed", {}),
                    state=exec_result.get("state", {}),
                    custom_prompt=plan.final_synthesis_prompt or None,
                )
            out["final_text"] = text
            # E2E-Trace: die Ausgabe (synthesis) zurueck an den Recorder haengen —
            # bisher wurde final_text NICHT gespeichert (Recon-Befund 2026-06-09).
            try:
                pe.recorder.attach_final(plan.plan_id, text)
            except Exception:  # noqa: BLE001
                pass
        except Exception as e:
            out["synthesis_error"] = f"{type(e).__name__}: {e}"

    out = _auffangnetz(out)
    _abschluss_berichtigen(pe, plan, exec_result, out)
    return JSONResponse(out)


def _abschluss_berichtigen(pe, plan, exec_result: Dict[str, Any], out: Dict[str, Any]) -> None:
    """Hat das Gehirn nach dem Lauf auf ok=False gestellt (keine Antwort, nicht lesbar), steht im
    Strom noch ``plan_completed`` mit ok=True. Dann ein zweites ``plan_completed`` mit ok=False
    und ``berichtigt``, damit die Standzeile keinen Haken zeigt. Wirft nie."""
    try:
        if not exec_result.get("ok") or out.get("ok") or exec_result.get("pending"):
            return
        veroeffentlichen = getattr(pe, "_publish", None)
        if not callable(veroeffentlichen):
            return
        nutzlast: Dict[str, Any] = {"plan_id": plan.plan_id, "trace_id": getattr(plan, "trace_id", "") or "",
                                    "ok": False, "berichtigt": True,
                                    "hop_count": len(exec_result.get("executed") or {})}
        if out.get("nicht_lesbar"):
            nutzlast["nicht_lesbar"] = True
        veroeffentlichen("plan_completed", nutzlast)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[auffangnetz] Abschluss nicht berichtigt: {type(e).__name__}")


def _auffangnetz(out: Dict[str, Any]) -> Dict[str, Any]:
    """Kein Rohtext im Chat, kein Erfolg ohne Ergebnis - fuer jeden Space. Wirft nie.

    "Multi-hop plan: ...", Python-Dicts, Zeitueberschreitungen verlassen das Gehirn nicht;
    der technische Text bleibt in ``fehler`` fuer die Spur.
    """
    try:
        from core import verstehen as _verstehen

        if _verstehen.schritte_ohne_antwort(out.get("executed")):
            out["ok"] = False
        text = out.get("final_text")
        if _verstehen.rohtext(text) or _verstehen.englisch(text):
            if isinstance(text, str) and text.strip():
                out["fehler"] = text[:2000]
            out["final_text"] = (_verstehen.FEHLERSATZ if not out.get("ok")
                                 else _verstehen.ROH_ERFOLG_SATZ)
            # "Nicht lesbar" ist kein Erfolg: kein Haken in der App (Nachmessung 23.11.2026).
            # Ohne Text und ohne Synthese (mitgebrachter Plan, der Aufrufer liest executed)
            # bleibt ok, wie es ist.
            lesbar_versucht = (isinstance(text, str) and text.strip()) or out.get("synthesis_error")
            if lesbar_versucht and out.get("ok"):
                out["nicht_lesbar"] = True
                out["ok"] = False
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[auffangnetz] uebersprungen: {type(e).__name__}: {e}")
    return out


async def _bubbles_suchen(name: str):
    """Bubbles mit aehnlichem Titel lesen (Supabase, nur lesen); ``None`` wenn nicht lesbar."""
    try:
        from core.supabase_ideas_client import SupabaseIdeasClient

        zeilen = await SupabaseIdeasClient().find_bubbles_like(name, limit=10)
        return [{"id": z.get("id"), "title": z.get("title")} for z in (zeilen or []) if isinstance(z, dict)]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[ideen-von-aussen] Bubble-Liste nicht lesbar: {type(e).__name__}")
        return None


async def _ehrlich(pe, trace_id: str, intent: str, weg: str, satz: str, space: Optional[str],
                   *, chat: bool = True) -> JSONResponse:
    """Ehrlicher Satz statt Planer-Lauf: kein Aufruf, nichts geaendert, als Rueckfrage markiert.

    Einzige Umschaltung aufs Ereignis "Chat" (core/chat_ereignis.py, Schalter CHAT_STATT_ABSAGE,
    Vorgabe aus): Wege "nicht-verstanden"/"mehrdeutig" bekommen eine Antwort des Chat-Modells
    ohne Werkzeuge. ``chat=False`` an Ausgaengen, an denen schon etwas lief.
    """
    if chat:
        from core import chat_ereignis as _chat

        _antwort = await _chat.antwort(intent, weg, space)
        if _antwort is not None:
            _trace_lite(pe, trace_id, intent, "chat", _antwort["final_text"])
            _antwort["trace_id"] = trace_id
            return JSONResponse(_antwort)
    _trace_lite(pe, trace_id, intent, weg, satz)
    antwort: Dict[str, Any] = {"ok": False, "rueckfrage": True, "verstanden": False, "executed": {},
                               "final_text": satz, "trace_id": trace_id, "weg": weg}
    if space:
        antwort["space"] = space
    return JSONResponse(antwort)


def _fester_leseplan(intent: str, capability: str):
    """Ein-Schritt-Plan fuer einen festen Lesesatz eines Space; ``None`` bei Fehler."""
    try:
        from core.plan_schema import Plan as _Plan, HopSpec as _HopSpec
        return _Plan(
            plan_id=f"lesen_{int(time.time() * 1000)}",
            intent=intent,
            rationale=f"fester Lesesatz: {capability}",
            hops=[_HopSpec(step_id="s1", description=f"{capability} via festen Lesesatz",
                           capability=capability, arg_template="")],
            final_synthesis_prompt="",
            estimated_cost_usd=0.0,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[fester-lesesatz] Plan nicht gebaut: {type(e).__name__}: {e}")
        return None


def _lese_antwort(plan, exec_result, capability: str, frage: str = "") -> Dict[str, Any]:
    """Deutscher Satz fuer einen festen Lesesatz; nie Rohtext, nie Erfolg ohne Ergebnis."""
    from core import verstehen as _verstehen
    schritt: Any = {}
    try:
        hops = getattr(plan, "hops", None) or []
        schritt = (exec_result.get("executed") or {}).get(hops[0].step_id) or {} if hops else {}
    except Exception:  # noqa: BLE001
        schritt = {}
    if not isinstance(schritt, dict):
        schritt = {}
    satz = None
    if exec_result.get("ok") and schritt.get("ok"):
        formatierer = _verstehen.FESTE_ANTWORTEN.get(capability)
        satz = formatierer(schritt.get("result")) if formatierer else None
    if satz:
        satz += _verstehen.lese_zusatz(frage, capability)
        # Traegt der Satz Bildschirminhalt (Fenstertitel), bekommt der Plan-Verlauf einen eigenen
        # Satz ohne ihn (core/feste_lesesaetze.py, protokolle).
        protokoll = _verstehen.FESTE_PROTOKOLLE.get(capability)
        if protokoll is not None:
            return {"final_text": satz, "ok": True,
                    "_protokoll": protokoll(schritt.get("result")) or "Antwort nur an die App."}
        return {"final_text": satz, "ok": True}
    # Genauer Satz, wenn der Weg sagen kann, was fehlt (Dienst aus, Freigabe fehlt, Karten fehlen).
    genau = None
    fehlersatz = getattr(_verstehen, "FESTE_FEHLERSAETZE", {}).get(capability)
    if fehlersatz is not None:
        try:
            genau = fehlersatz(schritt.get("result"), schritt.get("error"))
        except Exception:  # noqa: BLE001
            genau = None
    return {"final_text": genau or _verstehen.FEHLERSATZ, "ok": False,
            "fehler": str(schritt.get("error") or "keine lesbare Antwort")[:2000]}


@router.get("/api/multihop/history")
async def multihop_history(request: Request, limit: int = 20):
    """Phase 6.12 — last N plans (compact). Use /plan/{plan_id} for detail."""
    pe = getattr(request.app.state, "plan_executor", None)
    if pe is None:
        return JSONResponse({"plans": []})
    return JSONResponse({"plans": pe.recorder.list(limit=int(limit))})


# ─── E2E-Trace (2026-06-09): eingabe -> plan -> approval -> execution -> ausgabe ─
@router.get("/api/trace/{trace_id}")
async def trace_get(trace_id: str, request: Request):
    """Volle Nachvollziehbarkeit einer Anfrage: welcher App-Teil (component) hat
    in welcher Stufe (stage) wann (ts) was (outcome) gemacht, plus routed_via +
    final_text (Ausgabe). Funktioniert fuer ALLE Zweige (PlanExecutor + SoM/team
    via Push). 404 wenn unbekannt, nie 500."""
    pe = getattr(request.app.state, "plan_executor", None)
    if pe is None:
        return JSONResponse({"error": "plan_executor not loaded"}, status_code=503)
    try:
        snap = pe.recorder.get_by_trace(trace_id)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)[:200]}, status_code=500)
    if snap is None:
        return JSONResponse({"error": f"trace '{trace_id}' not found"}, status_code=404)
    # stages chronologisch sortieren (PlanExecutor + SoM-Push koennen verzahnt sein)
    stages = sorted(snap.get("stages", []), key=lambda s: s.get("ts", 0))
    return JSONResponse({
        "trace_id": trace_id,
        "intent": snap.get("intent", ""),
        "routed_via": snap.get("routed_via", ""),
        "plan_id": snap.get("plan_id"),
        "ok": snap.get("ok"),
        "elapsed_s": snap.get("elapsed_s"),
        "stages": stages,
        "executed": snap.get("executed"),
        "final_text": snap.get("final_text", ""),
    })


@router.post("/api/trace/{trace_id}/stage")
async def trace_append_stage(trace_id: str, request: Request):
    """Stage-Push von den detached SoM/som-team-Workern (Phase 2b): {stage,
    component, outcome}. So landen die per-Schritt-Stufen der HEAVY-Kette
    (planner/executor/validator/matrix) unter derselben trace_id im Trace."""
    pe = getattr(request.app.state, "plan_executor", None)
    if pe is None:
        return JSONResponse({"error": "plan_executor not loaded"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    stage = (body.get("stage") or "").strip()
    component = (body.get("component") or "").strip() or "som"
    if not stage:
        return JSONResponse({"error": "stage required"}, status_code=400)
    try:
        pe.recorder.append_stage(trace_id, stage, component, body.get("outcome", ""))
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": str(e)[:200]})
    return JSONResponse({"ok": True})


@router.get("/api/trace")
async def trace_list(request: Request, limit: int = 20):
    """Letzte N Traces (trace-zentriert, mit routed_via). Detail via /api/trace/{id}."""
    pe = getattr(request.app.state, "plan_executor", None)
    if pe is None:
        return JSONResponse({"traces": []})
    try:
        with pe.recorder._lock:
            items = [s for s in list(pe.recorder._recent) if s.get("trace_id")][-int(limit):][::-1]
        return JSONResponse({"traces": [
            {"trace_id": s.get("trace_id"), "intent": (s.get("intent") or "")[:120],
             "routed_via": s.get("routed_via"), "ok": s.get("ok"),
             "n_stages": len(s.get("stages", [])), "ts": s.get("ts")}
            for s in items]})
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"traces": [], "error": str(e)[:200]})


@router.get("/api/multihop/plan/{plan_id}")
async def multihop_plan_detail(plan_id: str, request: Request):
    """Phase 6.12 — full plan snapshot incl. per-hop results + state. For
    UI replay."""
    pe = getattr(request.app.state, "plan_executor", None)
    if pe is None:
        return JSONResponse({"error": "plan_executor not loaded"}, status_code=503)
    p = pe.recorder.get(plan_id)
    if p is None:
        return JSONResponse({"error": f"plan '{plan_id}' not found"}, status_code=404)
    return JSONResponse(p)


# ── Phase C — SoM/Team Progress (Push-Modell, Container-Boundary-sicher) ──────
# Die Detached-SoM/Team-Runner POSTen Phasen-Fortschritt hierher (sie sehen den
# Brain via BRAIN_URL/:5000); GET liefert das Live-Dashboard. Kein Mount, kein
# Minibook-Revival nötig — siehe core/som_progress.SomProgressRegistry.
@router.post("/api/som/progress")
async def som_progress_push(request: Request):
    """Runner meldet eine Status-Transition: {run_id, status, intent?, source?}."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    run_id = (body.get("run_id") or "").strip()
    status = (body.get("status") or "").strip()
    if not run_id or not status:
        return JSONResponse({"error": "run_id and status required"}, status_code=400)
    try:
        from core.som_progress import get_registry
        get_registry().record(run_id, status,
                              intent=body.get("intent"), source=body.get("source"))
    except Exception as e:  # noqa: BLE001 — Progress darf nie 500'en
        logger.warning(f"[som-progress] record failed: {e}")
        return JSONResponse({"ok": False, "error": str(e)[:200]})
    return JSONResponse({"ok": True})


@router.get("/api/som/runs")
async def som_runs_dashboard(request: Request):
    """Live-Dashboard: laufende + zuletzt fertige SoM/Team-Runs (Push-Registry)."""
    try:
        from core.som_progress import get_registry
        return JSONResponse(get_registry().snapshot())
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"runs": [], "active": [], "done": [], "error": str(e)[:200]})


@router.get("/api/multihop/stream")
async def multihop_stream(request: Request):
    """Phase 6.11 — Server-Sent Events stream. Subscribers get plan/hop
    progress in real time. Events:
      plan_started   payload: full Plan dict
      hop_started    payload: hop spec + rendered_arg
      hop_completed  payload: HopResult preview (incl. kg_hits, validator)
      plan_replanned payload: trigger_step + new_hop_ids
      plan_completed payload: ok + elapsed_s + plan_id
    Connect via JS:  new EventSource('/api/multihop/stream')
    """
    import asyncio as _asyncio
    import json as _json

    pe = getattr(request.app.state, "plan_executor", None)
    if pe is None:
        return JSONResponse({"error": "plan_executor not loaded"}, status_code=503)

    # Bind FastAPI's running loop so background-thread publishes can reach
    # the queue safely. attach_loop() is idempotent.
    loop = _asyncio.get_running_loop()
    if hasattr(pe, "attach_loop"):
        pe.attach_loop(loop)

    q = pe.subscribe()

    async def gen():
        try:
            yield ":connected\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await _asyncio.wait_for(q.get(), timeout=15)
                except _asyncio.TimeoutError:
                    yield ":keepalive\n\n"
                    continue
                kind = event.get("kind", "message")
                payload = event.get("payload", {})
                yield f"event: {kind}\ndata: {_json.dumps(payload, default=str)}\n\n"
        finally:
            try:
                pe.unsubscribe(q)
            except Exception:
                pass

    from fastapi.responses import StreamingResponse
    return StreamingResponse(gen(), media_type="text/event-stream")


@router.get("/api/self_awareness/state")
async def self_awareness_state(request: Request):
    """One-shot snapshot of Brain's self-awareness layer:
    - substrate (S.1): how many concepts in brain-semantic with self_awareness=True
    - watcher (S.4): tick stats + manifest size
    - aggregated (S.5 input): topics/findings/decisions counts
    - meta_topics (S.5 output): how many cross-session themes exist
    - last self-aware tweet preview from DiscourseEngine
    """
    out: Dict[str, Any] = {"timestamp": time.time()}

    # 1. Substrate count via Qdrant
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is not None:
        try:
            from qdrant_client.http import models as qm
            from core.qdrant_kg import COLLECTIONS
            sem_coll = COLLECTIONS.get("semantic")
            agg_coll = COLLECTIONS.get("aggregated")

            substrate = kg.client.count(
                collection_name=sem_coll,
                count_filter=qm.Filter(must=[
                    qm.FieldCondition(
                        key="self_awareness", match=qm.MatchValue(value=True),
                    ),
                ]),
                exact=True,
            ).count
            out["substrate_concepts"] = substrate

            # 2. Aggregated counts per node-type
            for nt in ("topic", "finding", "decision", "meta_topic"):
                try:
                    c = kg.client.count(
                        collection_name=agg_coll,
                        count_filter=qm.Filter(must=[
                            qm.FieldCondition(
                                key="node_type", match=qm.MatchValue(value=nt),
                            ),
                        ]),
                        exact=True,
                    ).count
                    out[f"aggregated_{nt}_count"] = c
                except Exception:
                    out[f"aggregated_{nt}_count"] = None
        except Exception as e:
            out["kg_error"] = str(e)

    # 3. Watcher stats (S.4)
    saw = getattr(request.app.state, "self_awareness_watcher", None)
    if saw is not None:
        out["watcher"] = saw.stats_dict()
    else:
        out["watcher"] = {"enabled": False}

    # 4. Meta-consolidator stats (S.5)
    dmc = getattr(request.app.state, "discourse_memory_consolidator", None)
    if dmc is not None:
        out["meta_consolidator"] = dmc.stats_dict()
    else:
        out["meta_consolidator"] = {"enabled": False}

    # 5. Last self-aware discourse tweet
    de = getattr(request.app.state, "discourse_engine", None)
    if de is not None:
        s = de.stats_dict()
        out["discourse_engine"] = {
            "running": s.get("running"),
            "ticks": s.get("ticks"),
            "tweets_posted": s.get("tweets_posted"),
            "last_tweet_preview": s.get("last_tweet_preview"),
            "agents_loaded": s.get("agents_loaded"),
        }

    # 6. Manifest path + last seed time
    try:
        from pathlib import Path
        import json as _json
        mf = (Path(__file__).resolve().parent.parent.parent
              / "data" / "self_awareness_manifest.json")
        if mf.exists():
            data = _json.loads(mf.read_text(encoding="utf-8"))
            out["manifest"] = {
                "path": str(mf),
                "last_full_seed_at": data.get("last_full_seed_at"),
                "last_checked_at": data.get("last_checked_at"),
                "source_count": len(data.get("sources") or {}),
            }
    except Exception as e:
        out["manifest_error"] = str(e)

    return JSONResponse(out)


# ─────────────────────────────────────────────────────────────────────
# Phase R+ — Three-Mode Discourse (Intent + Response triggers)
# ─────────────────────────────────────────────────────────────────────


@router.post("/api/discourse/intent")
async def discourse_intent(request: Request):
    """Trigger an Intent-Mode discourse round.

    Body: {"message": "...", "context": {...}, "auto_dispatch": true}

    Runs all 26 phi3-clones in parallel against the user intent. Returns
    the aggregator's decision JSON. If `auto_dispatch=true` (default) AND
    the decision confidence ≥ threshold, also fires a real OpenFang call
    to the chosen primary agent and includes its answer in the response.

    Returns:
        {
          "decision": {primary, supporting, risks, confidence, reasoning},
          "tweet_count": int,
          "high_confidence": bool,
          "dispatched": {agent_id, agent_name, response, ...} | null,
        }
    """
    de = getattr(request.app.state, "discourse_engine", None)
    if de is None:
        return JSONResponse({"error": "discourse_engine not running"},
                            status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON"}, status_code=400)
    msg = (body.get("message") or "").strip()
    if not msg:
        return JSONResponse({"error": "message required"}, status_code=400)
    auto = bool(body.get("auto_dispatch", True))
    ctx = body.get("context") or {}

    # Phase 11.U.B — tick_intent is synchronous and can take 30-60s
    # (parallel agent calls + groq aggregator). Offload to thread so the
    # FastAPI event loop keeps serving /api/health, SSE streams, etc.
    discourse = await asyncio.to_thread(de.tick_intent, msg, ctx)

    out = {
        "ok":              bool(discourse.get("ok", True)),
        "decision":        discourse.get("decision") or {},
        "tweets":          discourse.get("tweets") or [],
        "tweet_count":     discourse.get("tweet_count", 0),
        "high_confidence": bool(discourse.get("high_confidence")),
        "dispatched":      None,
        # Phase 1 capability routing fields — None when no match
        "capability":      discourse.get("capability"),
        "matched_pattern": discourse.get("matched_pattern"),
        "agents_targeted": discourse.get("agents_targeted"),
        "agents_total":    discourse.get("agents_total"),
        # Phase 1.5 direct-execution fields — None for normal broadcast path
        "is_direct":        discourse.get("is_direct"),
        "direct_target":    discourse.get("direct_target"),
        "direct_elapsed_s": discourse.get("direct_elapsed_s"),
        "direct_error":     discourse.get("direct_error"),
        "result":           discourse.get("result"),
    }

    # Confidence-aware dispatch (R+.8) — Mode A in plan
    # Phase 11.U.B — also off-thread; the OpenFang call has timeout=600s
    if auto and discourse.get("high_confidence"):
        decision = discourse.get("decision") or {}
        primary = decision.get("primary")
        if primary:
            dispatched = await asyncio.to_thread(
                _dispatch_to_openfang, primary, msg, decision,
            )
            out["dispatched"] = dispatched

    return JSONResponse(out)


def _dispatch_to_openfang(
    agent_name: str, task: str, decision: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Find the agent in OpenFang by name (resolve UUID), POST the task,
    return the agent's response payload."""
    import os
    import requests
    of_url = os.environ.get("OPENFANG_URL", "http://127.0.0.1:4200").rstrip("/")
    of_headers = {"Authorization": f"Bearer {os.environ.get('OPENFANG_API_KEY', '')}"}
    try:
        r = requests.get(f"{of_url}/api/agents", headers=of_headers, timeout=10)
        agents = r.json() if r.ok else []
        # Prefer non-phi3 (Sonnet) for actual execution
        target = None
        norm = (agent_name or "").lower().rstrip("-phi3")
        for a in agents:
            n = (a.get("name") or "").lower()
            if n == norm or n == agent_name.lower():
                target = a
                break
        if target is None:
            return {"error": f"agent '{agent_name}' not found in OpenFang"}
        agent_id = target.get("id")
        # Compose context: include supporting + risks for the agent
        supporting = decision.get("supporting") or []
        risks = decision.get("risks") or []
        context_parts = [f"Task: {task[:1500]}"]
        if supporting:
            context_parts.append(f"Supporting agents flagged: {', '.join(supporting)}")
        if risks:
            context_parts.append(
                "Risks raised by other agents:\n" +
                "\n".join(f"  - {r}" for r in risks[:5])
            )
        composed = "\n\n".join(context_parts)
        r = requests.post(
            f"{of_url}/api/agents/{agent_id}/message",
            json={"message": composed[:60000], "sender_name": "Brain"},
            headers=of_headers,
            timeout=600,
        )
        if not r.ok:
            return {"error": f"openfang HTTP {r.status_code}",
                    "body": r.text[:300]}
        return {
            "agent_id":  agent_id,
            "agent_name": target.get("name"),
            "response":  ((r.json() or {}).get("response") or "")[:5000],
            "input_tokens":  (r.json() or {}).get("input_tokens"),
            "output_tokens": (r.json() or {}).get("output_tokens"),
            "iterations":    (r.json() or {}).get("iterations"),
            "cost_usd":      (r.json() or {}).get("cost_usd"),
        }
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


@router.post("/api/discourse/response")
async def discourse_response(request: Request):
    """Manually queue a Brain-response for the next Mode-3 tick.

    Body: {"response_text": "..."}
    Returns: {"queued": true, "queue_depth": N}
    """
    de = getattr(request.app.state, "discourse_engine", None)
    if de is None:
        return JSONResponse({"error": "discourse_engine not running"},
                            status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON"}, status_code=400)
    text = (body.get("response_text") or "").strip()
    if not text:
        return JSONResponse({"error": "response_text required"}, status_code=400)
    de.queue_response(text, body.get("context") or {})
    return JSONResponse({
        "queued": True,
        "queue_depth": len(getattr(de, "_response_queue", []) or []),
    })


@router.post("/api/discourse/response_tick_now")
async def discourse_response_tick_now(request: Request):
    """Force one Mode-3 tick. Pulls oldest from queue (if any) and asks
    3-5 random agents to assess."""
    de = getattr(request.app.state, "discourse_engine", None)
    if de is None:
        return JSONResponse({"error": "discourse_engine not running"},
                            status_code=503)
    return JSONResponse(de.tick_response())


@router.get("/api/discourse/intent_decisions")
async def discourse_intent_decisions(request: Request, limit: int = 10):
    """Last N intent-mode decisions (in-memory ring buffer)."""
    de = getattr(request.app.state, "discourse_engine", None)
    if de is None:
        return JSONResponse({"error": "discourse_engine not running"},
                            status_code=503)
    return JSONResponse({
        "count": len(de.intent_decisions(limit)) if hasattr(de, "intent_decisions") else 0,
        "decisions": de.intent_decisions(limit) if hasattr(de, "intent_decisions") else [],
    })


@router.get("/api/kg/mcmp_stats")
async def kg_mcmp_stats(request: Request):
    """Stats about the MCMP gardener (random walker + pruner)."""
    g = getattr(request.app.state, "mcmp_gardener", None)
    if g is None:
        return JSONResponse(
            {"enabled": False, "message": "mcmp_gardener not running"},
        )
    return JSONResponse({
        "enabled": True,
        "stats": convert_numpy(dict(g.stats)),
        "config": {
            "tick_interval_s": float(__import__("core.mcmp_gardener", fromlist=["TICK_INTERVAL_S"]).TICK_INTERVAL_S),
        },
        "timestamp": time.time(),
    })


# ===================================================================
# Group 7 — Goals / Evolution / CTM / Cognitive Status
# ===================================================================

@router.get("/api/brain/goals")
async def brain_goals(request: Request):
    """Current goals — graceful fallback."""
    return JSONResponse({
        "goals": [],
        "enabled": False,
        "message": "goal system not connected to unified brain",
        "timestamp": time.time(),
    })


@router.post("/api/brain/goals/add")
async def brain_goals_add(request: Request):
    """Add a goal — 503 until wired."""
    return JSONResponse(
        {"error": "goal system not initialized", "timestamp": time.time()},
        status_code=503,
    )


@router.post("/api/brain/goals/{goal_id}/complete")
async def brain_goals_complete(goal_id: str, request: Request):
    """Mark goal complete — 503 until wired."""
    return JSONResponse(
        {"error": "goal system not initialized", "goal_id": goal_id, "timestamp": time.time()},
        status_code=503,
    )


@router.post("/api/brain/goals/{goal_id}/fail")
async def brain_goals_fail(goal_id: str, request: Request):
    """Mark goal failed — 503 until wired."""
    return JSONResponse(
        {"error": "goal system not initialized", "goal_id": goal_id, "timestamp": time.time()},
        status_code=503,
    )


@router.get("/api/brain/evolution")
async def brain_evolution(request: Request):
    """Evolution state — graceful fallback."""
    return JSONResponse({
        "evolution": None,
        "enabled": False,
        "message": "evolution system not connected to unified brain",
        "timestamp": time.time(),
    })


@router.post("/api/brain/evolution/evolve")
async def brain_evolution_evolve(request: Request):
    """Trigger evolution step — 503 until wired."""
    return JSONResponse(
        {"error": "evolution system not initialized", "timestamp": time.time()},
        status_code=503,
    )


@router.get("/api/brain/ctm_health")
async def ctm_health(request: Request):
    """CTM health — graceful fallback."""
    return JSONResponse({
        "ctm_health": None,
        "enabled": False,
        "message": "CTM not connected to unified brain",
        "timestamp": time.time(),
    })


@router.get("/api/brain/cognitive_status")
async def cognitive_status(request: Request):
    """Cognitive status summary — graceful fallback."""
    return JSONResponse({
        "cognitive_status": None,
        "enabled": False,
        "message": "cognitive status not connected to unified brain",
        "timestamp": time.time(),
    })


# ===================================================================
# Group 8 — Causal / Meta / Federated / Advanced Learning
# ===================================================================

@router.get("/api/causal/status")
async def causal_status(request: Request):
    """Causal reasoning status — not yet wired."""
    return JSONResponse(
        {"error": "causal reasoning not available", "timestamp": time.time()},
        status_code=503,
    )


@router.get("/api/causal/graph")
async def causal_graph(request: Request):
    """Causal graph — not yet wired."""
    return JSONResponse(
        {"error": "causal reasoning not available", "timestamp": time.time()},
        status_code=503,
    )


@router.post("/api/causal/analyze")
async def causal_analyze(request: Request):
    """Causal analysis — not yet wired."""
    return JSONResponse(
        {"error": "causal reasoning not available", "timestamp": time.time()},
        status_code=503,
    )


@router.get("/api/meta/status")
async def meta_status(request: Request):
    """Meta-learning status — not yet wired."""
    return JSONResponse(
        {"error": "meta-learning not available", "timestamp": time.time()},
        status_code=503,
    )


@router.post("/api/meta/adapt")
async def meta_adapt(request: Request):
    """Meta-learning adapt — not yet wired."""
    return JSONResponse(
        {"error": "meta-learning not available", "timestamp": time.time()},
        status_code=503,
    )


@router.get("/api/federated/status")
async def federated_status(request: Request):
    """Federated learning status — not yet wired."""
    return JSONResponse(
        {"error": "federated learning not available", "timestamp": time.time()},
        status_code=503,
    )


@router.get("/api/federated/nodes")
async def federated_nodes(request: Request):
    """Federated learning nodes — not yet wired."""
    return JSONResponse(
        {"error": "federated learning not available", "timestamp": time.time()},
        status_code=503,
    )


@router.get("/api/federated/rounds")
async def federated_rounds(request: Request):
    """Federated learning rounds — not yet wired."""
    return JSONResponse(
        {"error": "federated learning not available", "timestamp": time.time()},
        status_code=503,
    )


@router.get("/api/advanced_learning/health")
async def advanced_learning_health(request: Request):
    """Advanced learning health — not yet wired."""
    return JSONResponse(
        {"error": "advanced learning not available", "timestamp": time.time()},
        status_code=503,
    )


# ===================================================================
# Group 9 — Conversation Monitoring & Simulation
# ===================================================================

@router.get("/api/conversation/active")
async def conversation_active(request: Request):
    """Active conversations from LiveBrainMonitor."""
    lm = request.app.state.live_monitor
    if lm is None:
        return JSONResponse({
            "conversations": [],
            "message": "live_monitor not initialized",
            "timestamp": time.time(),
        })
    try:
        convos = lm.get_active_conversations()
        return JSONResponse({
            "conversations": convert_numpy(convos),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "conversations": [],
            "error": str(exc),
            "timestamp": time.time(),
        })


@router.get("/api/conversation/history")
async def conversation_history(request: Request):
    """Conversation history."""
    lm = request.app.state.live_monitor
    if lm is None:
        return JSONResponse({
            "history": [],
            "message": "live_monitor not initialized",
            "timestamp": time.time(),
        })
    try:
        history = lm.get_conversation_history()
        return JSONResponse({
            "history": convert_numpy(history),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "history": [],
            "error": str(exc),
            "timestamp": time.time(),
        })


@router.post("/api/simulate/conversation")
async def simulate_conversation(request: Request):
    """Simulate a conversation for testing — 503 until wired."""
    return JSONResponse(
        {"error": "simulation not available", "timestamp": time.time()},
        status_code=503,
    )


# ===================================================================
# Group 10 — Predict Path
# ===================================================================

@router.post("/api/predict/path")
async def predict_path(request: Request):
    """Predict conversation path using ConversationPathPlanner."""
    pp = request.app.state.path_planner
    if pp is None:
        return JSONResponse({
            "path": None,
            "message": "path_planner not initialized",
            "timestamp": time.time(),
        })
    try:
        body = await request.json()
        task = body.get("task", "")
        if not task:
            return JSONResponse({"error": "task is required"}, status_code=400)
        result = pp.predict_path(task)
        return JSONResponse({
            "path": convert_numpy(result),
            "timestamp": time.time(),
        })
    except Exception as exc:
        return JSONResponse({
            "path": None,
            "error": str(exc),
            "timestamp": time.time(),
        })


# ===================================================================
# Phase 10 — Self-Reflective Decision Loop endpoints
# ===================================================================

@router.get("/api/decisions/recall")
async def decisions_recall(request: Request, q: str = "", k: int = 5) -> JSONResponse:
    """Recall past decisions for an intent. ?q=<intent>&k=5"""
    kg = getattr(request.app.state, "qdrant_kg", None)
    if not q.strip() or kg is None:
        return JSONResponse({"hits": [], "count": 0})
    try:
        from core import decision_recall
        hits = decision_recall.recall(q, kg, k=k)
        return JSONResponse({
            "hits": hits, "count": len(hits), "query": q, "timestamp": time.time(),
        })
    except Exception as e:
        return JSONResponse({"hits": [], "error": str(e)}, status_code=500)


@router.post("/api/decisions/reward")
async def decisions_reward(request: Request) -> JSONResponse:
    """Attach an explicit reward to a past decision and propagate to self-model.
    Body: {plan_id, reward: -1..1, comment?}"""
    body = await request.json()
    plan_id = (body or {}).get("plan_id", "")
    reward = float((body or {}).get("reward", 0.0))
    if not plan_id:
        return JSONResponse({"ok": False, "error": "plan_id required"}, status_code=400)
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse({"ok": False, "error": "kg unavailable"}, status_code=503)
    try:
        # Update decision_record reward field
        from core.qdrant_kg import _point_id
        ext_id = f"decision::{plan_id}"
        pid = _point_id(ext_id)
        recs = kg.client.retrieve(
            collection_name="brain-decisions", ids=[pid],
            with_payload=True, with_vectors=False,
        )
        if not recs:
            return JSONResponse({"ok": False, "error": "decision not found"}, status_code=404)
        existing = dict(recs[0].payload or {})
        existing["reward"] = reward
        existing["reward_comment"] = (body or {}).get("comment", "")[:300]
        # Re-upsert via plain payload-set (no re-embed needed)
        from qdrant_client.http.models import PointStruct  # type: ignore
        kg.client.set_payload(
            collection_name="brain-decisions",
            payload=existing, points=[pid],
        )
        # Propagate to self-model: update each capability used. M2 (Schluss-
        # pruefung T1): ein Testlauf darf das Selbstbild nicht einspeisen, auch
        # wenn ihm nachtraeglich ein Reward gegeben wird - das reward-Feld auf
        # dem Datensatz selbst wird oben trotzdem gesetzt.
        capabilities_updated = 0
        if existing.get("is_test") is not True:
            from core import decision_self_prior
            intent = existing.get("intent", "")
            for cap in (existing.get("capability_chain") or []):
                decision_self_prior.update(
                    intent_text=intent, capability=cap,
                    success=(reward > 0), reward=reward,
                    plan_id=plan_id, kg=kg,
                )
                capabilities_updated += 1
        return JSONResponse({
            "ok": True, "plan_id": plan_id, "reward": reward,
            "capabilities_updated": capabilities_updated,
        })
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/self/prior")
async def self_prior(request: Request, q: str = "", k: int = 8) -> JSONResponse:
    """Get capability-confidence prior for an intent. ?q=<intent>&k=8"""
    kg = getattr(request.app.state, "qdrant_kg", None)
    if not q.strip() or kg is None:
        return JSONResponse({"capabilities": [], "best_capability": None})
    try:
        from core import decision_self_prior
        return JSONResponse(decision_self_prior.prior(q, kg, k=k))
    except Exception as e:
        return JSONResponse({"capabilities": [], "error": str(e)}, status_code=500)


@router.get("/api/self/snapshot")
async def self_snapshot(request: Request, limit: int = 200) -> JSONResponse:
    """Full self-model dump (sorted by n_observations desc)."""
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse({"traits": [], "count": 0})
    try:
        from core import decision_self_prior
        traits = decision_self_prior.snapshot(kg, limit=limit)
        return JSONResponse({
            "traits": traits, "count": len(traits), "timestamp": time.time(),
        })
    except Exception as e:
        return JSONResponse({"traits": [], "error": str(e)}, status_code=500)


@router.post("/api/critic/preview")
async def critic_preview(request: Request) -> JSONResponse:
    """Run plan_critic on an arbitrary intent without executing.
    Body: {intent} -> generates a quick plan via planner then critiques it."""
    body = await request.json()
    intent = (body or {}).get("intent", "")
    if not intent.strip():
        return JSONResponse({"ok": False, "error": "intent required"}, status_code=400)
    pe = getattr(request.app.state, "plan_executor", None)
    planner = getattr(request.app.state, "multihop_planner", None) or \
              getattr(request.app.state, "plan_generator", None)
    if pe is None or planner is None:
        return JSONResponse({"ok": False, "error": "planner unavailable"}, status_code=503)
    try:
        plan = planner.plan(intent) if hasattr(planner, "plan") else None
        if plan is None:
            return JSONResponse({"ok": False, "error": "plan generation failed"}, status_code=500)
        from core import plan_critic
        verdict = plan_critic.critique(plan, intent, pe.dispatcher)
        return JSONResponse({
            "ok": True, "intent": intent,
            "plan_id": getattr(plan, "plan_id", None),
            "verdict": verdict,
            "plan": plan.to_dict() if hasattr(plan, "to_dict") else None,
        })
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


# ===================================================================
# Phase 11.C — Event Mapping (Event → Agent → MCP-Tool)
# ===================================================================

@router.get("/api/events/mapping")
async def events_mapping(request: Request) -> JSONResponse:
    """Join all events with their claiming agents and MCP-tools.

    Phase 11.D — uses two new sources:
      - AgentYamlRegistry (configs/agents/*.yaml) for explicit event->agent
        mappings. Auto-seeded from namespace-defaults on first call.
      - McpDiscovery (data/mcp_tools_cache.json) for live tool inventory.

    Returns per event: {event_id, namespace, agent, agent_source,
                        tool, tool_description, tool_args, coverage}
    Plus: per-namespace stats, full agent list, full tool inventory.
    """
    kg = getattr(request.app.state, "qdrant_kg", None)
    if kg is None:
        return JSONResponse({"events": [], "agents": [], "tools": [],
                             "namespaces": {}, "error": "kg unavailable"})

    try:
        from core.agent_yaml_registry import get_registry
        from core.mcp_discovery import get_discovery
        registry = get_registry()
        discovery = get_discovery()
        registry.reload_if_changed()
        # 1. Pull all 137 events from procedural collection
        events = []
        try:
            recs, _ = kg.client.scroll(
                collection_name="brain-procedural",
                limit=400,
                with_payload=True, with_vectors=False,
            )
            for r in recs or []:
                p = dict(r.payload or {})
                if p.get("node_type") == "event":
                    eid = p.get("event_id") or p.get("title") or ""
                    if not eid:
                        continue
                    ns = eid.split(".", 1)[0] if "." in eid else "(other)"
                    events.append({
                        "event_id": eid,
                        "namespace": ns,
                        "title": p.get("title", eid),
                        "description": (p.get("description") or "")[:200],
                    })
        except Exception as e:
            return JSONResponse({"events": [], "error": f"kg scroll: {e}"},
                                status_code=500)

        # 2. Read OpenFang agent manifests from filesystem
        try:
            agents = _load_openfang_agents()
        except Exception:
            agents = []

        # 3. Compute namespace -> default agent (legacy heuristic) for fallback.
        # Events use singular namespaces (bubble.create) but agents use plural
        # space tags (space:bubbles). Strip trailing 's' on space tag for match.
        def _normalize_ns(ns: str) -> list:
            """Return possible normalisations: ['bubbles', 'bubble'] etc."""
            out = [ns]
            if ns.endswith("s") and len(ns) > 2:
                out.append(ns[:-1])
            return out
        ns_to_agent_default = {}
        for a in agents:
            for s in a.get("spaces", []):
                for variant in _normalize_ns(s):
                    ns_to_agent_default.setdefault(variant, []).append(a["name"])
            n = a["name"].replace("brain-", "").replace("-phi3", "")
            if n:
                for variant in _normalize_ns(n):
                    if variant not in ns_to_agent_default:
                        ns_to_agent_default.setdefault(variant, []).append(a["name"])

        # 4. Auto-seed registry from namespace defaults (idempotent)
        events_by_ns: Dict[str, list] = {}
        for ev in events:
            events_by_ns.setdefault(ev["namespace"], []).append(ev["event_id"])
        # Pick first agent per namespace as the default for seeding
        ns_to_agent_seed = {
            ns: agents_list[0] for ns, agents_list in ns_to_agent_default.items()
            if agents_list
        }
        if registry.stats_dict().get("events_total", 0) == 0:
            registry.auto_seed(ns_to_agent_seed, events_by_ns)

        # 5. Build per-event mapping using registry (explicit) + discovery (tool)
        mapped = []
        agent_lookup = {a["name"]: a for a in agents}
        for ev in events:
            ns = ev["namespace"]
            # 5a. Resolve agent: explicit YAML claim > namespace default
            assigned_agent = registry.get_event_agent(ev["event_id"])
            agent_source = "yaml" if assigned_agent else None
            if not assigned_agent:
                claims = ns_to_agent_default.get(ns, [])
                if claims:
                    assigned_agent = claims[0]
                    agent_source = "namespace_default"

            # 5b. Resolve tool via live discovery using agent's mcp_servers.
            tool_info = None
            if assigned_agent and assigned_agent in agent_lookup:
                mcp_srv = agent_lookup[assigned_agent].get("mcp_servers", [])
                tool_info = discovery.find_tool_for_event(ev["event_id"], mcp_srv)

            tool = ""
            tool_desc = ""
            tool_args = {}
            if tool_info:
                tool = f"{tool_info['server']}/{tool_info['tool']}"
                tool_desc = tool_info.get("description", "")
                tool_args = tool_info.get("input_schema", {})

            coverage = "full" if (assigned_agent and tool) else (
                "partial" if assigned_agent else "none"
            )
            mapped.append({
                "event_id": ev["event_id"],
                "namespace": ns,
                "title": ev["title"],
                "description": ev["description"],
                "agents_claiming": ns_to_agent_default.get(ns, []),
                "agent": assigned_agent or "",
                "agent_source": agent_source or "",
                "tool": tool,
                "tool_description": tool_desc,
                "tool_args": tool_args,
                "coverage": coverage,
            })

        # 6. Aggregate stats
        ns_stats = {}
        for m in mapped:
            ns = m["namespace"]
            ns_stats.setdefault(ns, {"total": 0, "full": 0, "partial": 0, "none": 0})
            ns_stats[ns]["total"] += 1
            ns_stats[ns][m["coverage"]] += 1

        return JSONResponse({
            "ok": True,
            "events_count": len(mapped),
            "agents_count": len(agents),
            "events": mapped,
            "agents": agents,
            "mcp_servers": discovery.list_servers(),
            "namespaces": ns_stats,
            "registry_stats": registry.stats_dict(),
            "discovery_stats": discovery.stats_dict(),
            "timestamp": time.time(),
        })

    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.post("/api/events/assign")
async def events_assign(request: Request) -> JSONResponse:
    """Move an event from one agent to another.
    Body: {event_id, to_agent, from_agent? (auto-resolved if missing)}
    """
    try:
        from core.agent_yaml_registry import get_registry
        body = await request.json()
        event_id = (body or {}).get("event_id", "").strip()
        to_agent = (body or {}).get("to_agent", "").strip()
        from_agent = (body or {}).get("from_agent", "").strip()
        if not event_id or not to_agent:
            return JSONResponse(
                {"ok": False, "error": "event_id and to_agent required"},
                status_code=400,
            )
        registry = get_registry()
        if not from_agent:
            from_agent = registry.get_event_agent(event_id) or ""
        result = registry.move_event(event_id, from_agent, to_agent)
        return JSONResponse(result)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.post("/api/events/unassign")
async def events_unassign(request: Request) -> JSONResponse:
    """Remove an event's claim from an agent.
    Body: {event_id, from_agent}
    """
    try:
        from core.agent_yaml_registry import get_registry
        body = await request.json()
        event_id = (body or {}).get("event_id", "").strip()
        from_agent = (body or {}).get("from_agent", "").strip()
        if not event_id or not from_agent:
            return JSONResponse(
                {"ok": False, "error": "event_id and from_agent required"},
                status_code=400,
            )
        registry = get_registry()
        return JSONResponse(registry.remove_event(event_id, from_agent))
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/agents/yaml/list")
async def agents_yaml_list(request: Request) -> JSONResponse:
    """List all agent-YAML manifests with their claimed events."""
    try:
        from core.agent_yaml_registry import get_registry
        registry = get_registry()
        registry.reload_if_changed()
        return JSONResponse({
            "ok": True,
            "agents": registry.list_agents(),
            "stats": registry.stats_dict(),
        })
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/agents/{agent_name}/tools")
async def agent_tools(request: Request, agent_name: str) -> JSONResponse:
    """Detailed tool list for one agent: all tools from all servers in
    that agent's mcp_servers list. Used by UI to show 'alternative tools
    available' when default tool-resolution doesn't pick the right one.
    """
    try:
        # Read agent.toml to get mcp_servers.
        if (
            not agent_name
            or agent_name in {".", ".."}
            or "/" in agent_name
            or "\\" in agent_name
            or os.path.isabs(agent_name)
        ):
            return JSONResponse({"ok": False, "error": "agent not found"},
                                status_code=404)
        agents_root = Path(_OPENFANG_AGENTS_DIR).resolve()
        agent_dir = (agents_root / agent_name).resolve()
        if agent_dir.parent != agents_root:
            return JSONResponse({"ok": False, "error": "agent not found"},
                                status_code=404)
        toml_path = agent_dir / "agent.toml"
        if not os.path.isfile(toml_path):
            return JSONResponse({"ok": False, "error": "agent not found"},
                                status_code=404)
        mcp_servers = load_mcp_servers(toml_path)
        from core.mcp_discovery import get_discovery
        discovery = get_discovery()
        tools_by_server = {}
        for srv in mcp_servers:
            tools_by_server[srv] = discovery.list_tools(srv)
        return JSONResponse({
            "ok": True,
            "agent": agent_name,
            "mcp_servers": mcp_servers,
            "tools_by_server": tools_by_server,
        })
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.post("/api/mcp/discover")
async def mcp_discover(request: Request) -> JSONResponse:
    """Trigger fresh MCP-tool discovery (parallel spawn all servers).
    Takes 5-15s depending on server count. Updates cache."""
    try:
        from core.mcp_discovery import get_discovery
        discovery = get_discovery()
        result = discovery.discover_all()
        return JSONResponse(result)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/events/mapping.xlsx")
async def events_mapping_xlsx(request: Request):
    """Phase 11.E — Excel export of the full event-mapping inventory.

    Returns a 4-sheet workbook:
      Sheet 1 'Events'   — all 137 events × namespace × agent × tool × coverage
      Sheet 2 'Agents'   — all OpenFang agents (name, model, tags, mcp_servers)
      Sheet 3 'Tools'    — all discovered MCP tools (server, name, description, args)
      Sheet 4 'Coverage' — pivot summary per namespace
    """
    from fastapi.responses import Response
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    except Exception:
        return JSONResponse({"ok": False, "error": "openpyxl not installed"},
                            status_code=500)
    try:
        from core.agent_yaml_registry import get_registry
        from core.mcp_discovery import get_discovery
        registry = get_registry()
        discovery = get_discovery()
        registry.reload_if_changed()

        # Re-fetch the same data the JSON endpoint produces
        # (simplified: we call ourselves internally via direct python calls)
        kg = getattr(request.app.state, "qdrant_kg", None)
        if kg is None:
            return JSONResponse({"ok": False, "error": "kg unavailable"},
                                status_code=503)

        # 1. Events
        events = []
        recs, _ = kg.client.scroll(
            collection_name="brain-procedural", limit=400,
            with_payload=True, with_vectors=False,
        )
        for r in recs or []:
            p = dict(r.payload or {})
            if p.get("node_type") == "event":
                eid = p.get("event_id") or p.get("title") or ""
                if not eid:
                    continue
                ns = eid.split(".", 1)[0] if "." in eid else "(other)"
                events.append({
                    "event_id": eid, "namespace": ns,
                    "title": p.get("title", eid),
                    "description": (p.get("description") or "")[:200],
                })

        # 2. Agents from OpenFang manifests
        agents = _load_openfang_agents()

        agent_lookup = {a["name"]: a for a in agents}

        # Build agent-resolution like events_mapping does
        def _normalize_ns(ns: str) -> list:
            out = [ns]
            if ns.endswith("s") and len(ns) > 2:
                out.append(ns[:-1])
            return out
        ns_to_agent_default = {}
        for a in agents:
            for tag in a.get("tags", []):
                if tag.startswith("space:"):
                    s = tag.replace("space:", "")
                    for variant in _normalize_ns(s):
                        ns_to_agent_default.setdefault(variant, []).append(a["name"])
            n = a["name"].replace("brain-", "").replace("-phi3", "")
            if n:
                for variant in _normalize_ns(n):
                    if variant not in ns_to_agent_default:
                        ns_to_agent_default.setdefault(variant, []).append(a["name"])

        # ── Build the workbook ──────────────────────────────────────
        wb = openpyxl.Workbook()
        # Styling helpers
        HEADER_FILL = PatternFill(start_color="0F1923", end_color="0F1923", fill_type="solid")
        HEADER_FONT = Font(bold=True, color="4FC3F7", size=11)
        FULL_FILL = PatternFill(start_color="1B4D2A", end_color="1B4D2A", fill_type="solid")
        PARTIAL_FILL = PatternFill(start_color="4D3D14", end_color="4D3D14", fill_type="solid")
        NONE_FILL = PatternFill(start_color="4D1A1A", end_color="4D1A1A", fill_type="solid")
        thin = Side(border_style="thin", color="2A3F54")
        BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)

        def _style_header_row(ws, row=1):
            for cell in ws[row]:
                cell.fill = HEADER_FILL
                cell.font = HEADER_FONT
                cell.alignment = Alignment(horizontal="left", vertical="center")
                cell.border = BORDER
            ws.freeze_panes = "A2"

        # ─── Sheet 1: Events ─────────────────────────────────────────
        ws_events = wb.active
        ws_events.title = "Events"
        ws_events.append([
            "Namespace", "Event ID", "Event Description",
            "Agent", "Agent Source", "MCP Server", "MCP Tool",
            "Tool Description", "Tool Args (JSON)", "Coverage",
        ])
        _style_header_row(ws_events)
        col_widths = [14, 32, 50, 22, 18, 18, 28, 60, 40, 12]
        for i, w in enumerate(col_widths, start=1):
            ws_events.column_dimensions[
                openpyxl.utils.get_column_letter(i)
            ].width = w

        full_count = partial_count = none_count = 0
        for ev in sorted(events, key=lambda e: (e["namespace"], e["event_id"])):
            assigned_agent = registry.get_event_agent(ev["event_id"])
            agent_source = "yaml" if assigned_agent else None
            if not assigned_agent:
                claims = ns_to_agent_default.get(ev["namespace"], [])
                if claims:
                    assigned_agent = claims[0]
                    agent_source = "namespace_default"

            tool_info = None
            if assigned_agent and assigned_agent in agent_lookup:
                mcp_srv = agent_lookup[assigned_agent].get("mcp_servers", [])
                tool_info = discovery.find_tool_for_event(
                    ev["event_id"], mcp_srv,
                )

            mcp_server = tool_info["server"] if tool_info else ""
            tool_name = tool_info["tool"] if tool_info else ""
            tool_desc = (tool_info or {}).get("description", "")
            tool_args = (tool_info or {}).get("input_schema", {})
            try:
                tool_args_str = json.dumps(tool_args, ensure_ascii=False)[:500]
            except Exception:
                tool_args_str = ""

            coverage = "full" if (assigned_agent and tool_name) else (
                "partial" if assigned_agent else "none"
            )
            if coverage == "full":
                full_count += 1
            elif coverage == "partial":
                partial_count += 1
            else:
                none_count += 1

            row = [
                ev["namespace"], ev["event_id"], ev["description"],
                assigned_agent or "", agent_source or "",
                mcp_server, tool_name, tool_desc[:300], tool_args_str,
                coverage,
            ]
            ws_events.append(row)
            # Color the coverage cell
            row_idx = ws_events.max_row
            cov_cell = ws_events.cell(row=row_idx, column=10)
            cov_cell.fill = (
                FULL_FILL if coverage == "full" else
                PARTIAL_FILL if coverage == "partial" else NONE_FILL
            )
            cov_cell.font = Font(bold=True, color="FFFFFF")
            cov_cell.alignment = Alignment(horizontal="center")

        ws_events.auto_filter.ref = ws_events.dimensions

        # ─── Sheet 2: Agents ─────────────────────────────────────────
        ws_agents = wb.create_sheet("Agents")
        ws_agents.append([
            "Agent Name", "Description", "Model",
            "Tags", "MCP Servers Allowed",
            "Events Claimed (from YAML)", "Events Count",
        ])
        _style_header_row(ws_agents)
        for i, w in enumerate([28, 50, 30, 35, 35, 60, 12], start=1):
            ws_agents.column_dimensions[
                openpyxl.utils.get_column_letter(i)
            ].width = w
        for a in sorted(agents, key=lambda x: x["name"]):
            claimed = registry.get_agent_events(a["name"])
            ws_agents.append([
                a["name"], a.get("description", ""), a.get("model", ""),
                ", ".join(a.get("tags") or []),
                ", ".join(a.get("mcp_servers") or []),
                ", ".join(claimed),
                len(claimed),
            ])
        ws_agents.auto_filter.ref = ws_agents.dimensions

        # ─── Sheet 3: Tools ──────────────────────────────────────────
        ws_tools = wb.create_sheet("Tools")
        ws_tools.append([
            "MCP Server", "Tool Name", "Description", "Args Schema (JSON)",
        ])
        _style_header_row(ws_tools)
        for i, w in enumerate([22, 32, 70, 50], start=1):
            ws_tools.column_dimensions[
                openpyxl.utils.get_column_letter(i)
            ].width = w
        all_tools = discovery.all_tools_flat()
        for t in sorted(all_tools, key=lambda x: (x.get("server", ""), x.get("name", ""))):
            try:
                args_str = json.dumps(t.get("input_schema") or {}, ensure_ascii=False)[:500]
            except Exception:
                args_str = ""
            ws_tools.append([
                t.get("server", ""), t.get("name", ""),
                (t.get("description") or "")[:400],
                args_str,
            ])
        ws_tools.auto_filter.ref = ws_tools.dimensions

        # ─── Sheet 4: Coverage Pivot ────────────────────────────────
        ws_cov = wb.create_sheet("Coverage")
        ws_cov.append(["Namespace", "Total", "Full", "Partial", "None", "Coverage %"])
        _style_header_row(ws_cov)
        for i, w in enumerate([16, 10, 10, 10, 10, 14], start=1):
            ws_cov.column_dimensions[
                openpyxl.utils.get_column_letter(i)
            ].width = w
        ns_stats: Dict[str, Dict[str, int]] = {}
        for ev in events:
            ns = ev["namespace"]
            assigned_agent = registry.get_event_agent(ev["event_id"])
            if not assigned_agent:
                claims = ns_to_agent_default.get(ns, [])
                if claims:
                    assigned_agent = claims[0]
            tool_info = None
            if assigned_agent and assigned_agent in agent_lookup:
                tool_info = discovery.find_tool_for_event(
                    ev["event_id"], agent_lookup[assigned_agent].get("mcp_servers", []),
                )
            cov = "full" if (assigned_agent and tool_info) else (
                "partial" if assigned_agent else "none"
            )
            ns_stats.setdefault(ns, {"total": 0, "full": 0, "partial": 0, "none": 0})
            ns_stats[ns]["total"] += 1
            ns_stats[ns][cov] += 1

        for ns in sorted(ns_stats.keys()):
            s = ns_stats[ns]
            pct = round(100 * s["full"] / max(1, s["total"]), 1)
            row_idx = ws_cov.max_row + 1
            ws_cov.append([ns, s["total"], s["full"], s["partial"], s["none"], pct])
            # Color full cell green, partial yellow, none red
            ws_cov.cell(row=row_idx, column=3).fill = FULL_FILL
            ws_cov.cell(row=row_idx, column=4).fill = PARTIAL_FILL
            ws_cov.cell(row=row_idx, column=5).fill = NONE_FILL
            for c in range(3, 6):
                ws_cov.cell(row=row_idx, column=c).font = Font(bold=True, color="FFFFFF")
                ws_cov.cell(row=row_idx, column=c).alignment = Alignment(horizontal="center")
        # Totals row
        total_row = ws_cov.max_row + 1
        ws_cov.append(["TOTAL", len(events), full_count, partial_count, none_count,
                       round(100 * full_count / max(1, len(events)), 1)])
        for c in range(1, 7):
            cell = ws_cov.cell(row=total_row, column=c)
            cell.font = Font(bold=True, color="4FC3F7")
            cell.fill = HEADER_FILL

        # ─── Stream as binary ───────────────────────────────────────
        from io import BytesIO
        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)
        from datetime import datetime
        fname = f"vibemind_event_mapping_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
        return Response(
            content=buf.read(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    except Exception as e:
        import traceback
        return JSONResponse(
            {"ok": False, "error": str(e), "trace": traceback.format_exc()[:1000]},
            status_code=500,
        )


@router.post("/api/ui/refresh-bubbles")
async def ui_refresh_bubbles(request: Request) -> JSONResponse:
    """Phase 11.U — force the UI to re-fetch bubbles from the source of
    truth. Useful after external mutations (direct DB wipe, supabase
    UI delete, manual rowboat manifest cleanup) where no per-bubble
    bubble.delete event was emitted.

    Publishes a single `ui.refresh_bubbles` space-event. The Electron
    brain-event-bridge maps this to an IPC `force_resync_bubbles`
    message which the renderer responds to by calling
    `vibemind.requestBubbles()`. The Voice subprocess then re-loads
    from Supabase (Phase 11.P force_reload=True) and ships back
    `bubbles_sync` to the renderer."""
    try:
        from core.space_event_bus import get_bus
        bus = get_bus()
        if bus._publish_loop is None:
            try:
                bus.attach_loop(asyncio.get_running_loop())
            except Exception:
                pass
        return JSONResponse(bus.publish({
            "event_id": "ui.refresh_bubbles",
            "params": {},
            "ok": True,
            "result": "force resync requested",
            "source": "api/ui/refresh-bubbles",
        }))
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.post("/api/events/publish")
async def events_publish(request: Request) -> JSONResponse:
    """Phase 11.F — receive an event from a tool (in any process).
    Body: {event_id, params?, result?, ok?, source?, agent?, plan_id?, context?}
    """
    try:
        from core.space_event_bus import get_bus
        body = await request.json()
        bus = get_bus()
        if bus._publish_loop is None:
            try:
                bus.attach_loop(asyncio.get_running_loop())
            except Exception:
                pass
        return JSONResponse(bus.publish(body or {}))
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/events/stream")
async def events_stream(request: Request):
    """Phase 11.F — SSE stream of all space-events (bubble.*, idea.*, etc).
    First message is the recent ring (last 30); subsequent are live."""
    from fastapi.responses import StreamingResponse
    from core.space_event_bus import get_bus

    bus = get_bus()
    try:
        bus.attach_loop(asyncio.get_running_loop())
    except Exception:
        pass
    q = bus.subscribe()

    async def gen():
        try:
            recent = bus.recent(30)
            yield f"event: recent\ndata: {json.dumps(recent)}\n\n"
            yield "event: ready\ndata: {}\n\n"
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=20.0)
                    yield f"event: space_event\ndata: {json.dumps(ev)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        except asyncio.CancelledError:
            raise
        finally:
            bus.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


@router.get("/api/events/recent")
async def events_recent(request: Request, limit: int = 50) -> JSONResponse:
    try:
        from core.space_event_bus import get_bus
        return JSONResponse({
            "ok": True,
            "events": get_bus().recent(limit=limit),
            "stats": get_bus().stats_dict(),
        })
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/mcp/discovery_stats")
async def mcp_discovery_stats(request: Request) -> JSONResponse:
    try:
        from core.mcp_discovery import get_discovery
        return JSONResponse({
            "ok": True,
            "stats": get_discovery().stats_dict(),
            "servers": get_discovery().list_servers(),
        })
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


# ===================================================================
# UI page
# ===================================================================

@router.get("/ui/brain", response_class=HTMLResponse)
async def brain_ui(request: Request) -> HTMLResponse:
    """Render brain dashboard."""
    return request.app.state.templates.TemplateResponse(
        request, "brain_dashboard.html"
    )


def _count_complete_lines(path, start_offset: int = 0) -> int:
    """Count COMPLETE (newline-terminated) lines in `path` from byte
    `start_offset` to EOF, without loading the file into memory — seek, then
    stream 1 MB chunks counting b'\\n'. A trailing partial line (no
    terminating '\\n', i.e. an in-flight write) is deliberately NOT counted:
    we tally newlines seen, not "lines" in the naive splitlines() sense, so a
    dangling fragment after the last '\\n' never contributes."""
    count = 0
    with open(path, "rb") as f:
        if start_offset > 0:
            f.seek(start_offset)
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            count += chunk.count(b"\n")
    return count


def _diary_queue_block() -> Dict[str, Any]:
    """Worker-independent queue/drain snapshot — reads the shared-volume
    FILES (queue + drain state), never in-memory state, so it reflects
    reality regardless of which brain-core worker process answers this
    request. Degrades to zeros on any failure; never raises.

    `pending` is derived from the drain's byte OFFSET, not from
    `enqueued - episodes_drained`. Those two counters do NOT reconcile: the
    drain advances the offset past corrupt / structurally-unusable /
    backstop-abandoned lines (they are consumed and gone) but never counts
    them as drained. Subtracting would therefore overstate the backlog by the
    number of permanently-skipped lines and never reach 0 even when the drain
    is fully caught up. The offset is the authoritative "how far consumed"
    marker, so the exact, skip-immune backlog is the number of complete lines
    in [offset, EOF) — which is also cheaper, since we only scan the
    un-drained tail.
    """
    try:
        from core.multihop_kotlin_adapter import resolve_queue_path
        from core.multihop_diary_drain import _default_state_path

        q_path = resolve_queue_path()
        if not q_path.exists():
            return {
                "episodes_enqueued": 0, "episodes_drained": 0, "skipped": 0,
                "pending": 0, "last_plan_id": None, "path": str(q_path),
            }

        enqueued = _count_complete_lines(q_path)

        # Missing OR corrupt state file -> offset 0: we cannot prove anything
        # was drained, so everything in the queue counts as pending. Honest
        # under-confidence beats a fabricated number.
        offset = 0
        drained = 0
        skipped = 0
        last_plan_id = None
        state_path = _default_state_path(q_path)
        if state_path.exists():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if isinstance(state, dict):
                    offset = int(state.get("offset", 0) or 0)
                    # NOTE: `episodes_drained` = episodes actually REPLAYED
                    # (incl. idempotent duplicates). It is informative, but it
                    # is NOT the complement of `pending` — do not re-derive
                    # pending from it (see the docstring). `skipped` is what
                    # makes the books balance:
                    #     enqueued ≈ drained + skipped + pending
                    drained = int(state.get("episodes_drained", 0) or 0)
                    skipped = int(state.get("lines_skipped", 0) or 0)
                    last_plan_id = state.get("last_plan_id") or None
            except Exception:
                pass

        size = q_path.stat().st_size
        if offset < 0 or offset > size:
            # Rotation/truncation: mirror the drain's own reset rule rather
            # than counting backwards into a negative pending.
            offset = 0
        pending = _count_complete_lines(q_path, start_offset=offset)

        return {
            "episodes_enqueued": enqueued,
            "episodes_drained": drained,
            "skipped": skipped,
            "pending": pending,
            "last_plan_id": last_plan_id,
            "path": str(q_path),
        }
    except Exception:
        return {
            "episodes_enqueued": 0,
            "episodes_drained": 0,
            "skipped": 0,
            "pending": 0,
            "last_plan_id": None,
            "path": "",
        }


def _diary_enqueue_block(request: Request) -> Dict[str, Any]:
    """plan_executor's diary_enqueued/diary_enqueue_failures counters — a
    failed enqueue is a silently dropped episode, so this is the last place
    to notice that data loss. Degrades to zeros on any failure."""
    try:
        pe = getattr(request.app.state, "plan_executor", None)
        if pe is None:
            return {"ok": 0, "failures": 0}
        stats = pe.stats_dict() or {}
        return {
            "ok": int(stats.get("diary_enqueued", 0) or 0),
            "failures": int(stats.get("diary_enqueue_failures", 0) or 0),
        }
    except Exception:
        return {"ok": 0, "failures": 0}


@router.get("/api/diary/stats")
async def diary_stats(request: Request):
    """Phase 1 — Read-only Blick ins episodische Tagebuch (KotlinGraph).
    Grundlage für den Live-Beweis: schreibt der Multihop-Ingest real?

    brain-core no longer writes episodes into its own in-memory dual_graph
    (2 uvicorn workers, never persists) — it appends to a shared queue that
    a separate drain process replays. So `multihop_events` etc. below stay
    honestly empty on brain-core; the `queue`/`enqueue` blocks are the
    worker-independent, file-based signal that actually shows episodes
    flowing."""
    dg = getattr(request.app.state, "dual_graph", None)
    if dg is None:
        return JSONResponse({"error": "dual_graph not loaded"}, status_code=503)
    try:
        kg = dg.kotlingraph
        multihop = sum(
            1 for e in kg.events
            if (getattr(e, "metadata", None) or {}).get("source") == "multihop"
        )
        last = kg.events[-1] if kg.events else None
        return JSONResponse({
            "total_events": kg.stats.get("total_events", 0),
            "total_episodes": kg.stats.get("total_episodes", 0),
            "multihop_events": multihop,
            "current_episode_id": kg.current_episode_id,
            "last_event": ({
                "action": last.action,
                "done": last.done,
                "reward": last.reward,
                "plan_id": (last.metadata or {}).get("plan_id"),
                "episode_success": (last.metadata or {}).get("episode_success"),
            } if last else None),
            "queue": _diary_queue_block(),
            "enqueue": _diary_enqueue_block(request),
        })
    except Exception as e:  # noqa: BLE001 — Introspection darf nie crashen
        return JSONResponse({"error": str(e)[:200]}, status_code=500)


@router.get("/api/toolscope")
async def toolscope_debug(intent: str, agent: str = "skill-coordinator", top_n: int = 8):
    """Debug/Verifikation der dynamischen Tool-Auswahl (plans/dynamic-agent-tools-prompt.md).

    Ruft den ToolScopeSelector mit dem WARMEN Prozess-Embedder (uvicorn hat ihn
    geladen) und gibt die gewaehlten Tools + Prompt-Focus sofort zurueck — umgeht
    den langsamen openfang-/execute-Roundtrip. Read-only, kein Seiteneffekt.
    Beantwortet: 'waehlt der Selektor live sinnvolle Tools fuer diesen Intent?'.
    """
    import time as _t
    t0 = _t.time()
    try:
        from core.tool_scope_selector import get_selector
        # Embedder im Threadpool ziehen, falls (auf diesem Worker) noch kalt —
        # blockiert dann nicht den Event-Loop.
        import asyncio as _a
        loop = _a.get_running_loop()
        allow, focus = await loop.run_in_executor(
            None, lambda: get_selector().select_tools(intent, agent_name=agent, top_n=top_n))
        return JSONResponse({
            "intent": intent, "agent": agent, "top_n": top_n,
            "tool_count": len(allow), "tools": allow,
            "prompt_focus": focus,
            "elapsed_s": round(_t.time() - t0, 2),
        })
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({
            "intent": intent, "agent": agent, "error": str(exc),
            "elapsed_s": round(_t.time() - t0, 2),
        }, status_code=500)
