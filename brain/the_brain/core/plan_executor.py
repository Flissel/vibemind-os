"""Plan Executor — Phase 6 core.

Takes a validated Plan, walks the DAG topologically, runs each Hop via the
existing capability_router → capability_targets → capability_validator
pipeline, threads results through `pipeline_state` with `{{state.X}}`
substitution, and emits SSE-ready events for the UI.

Reuses Phase 1.5/4 (DirectExecutor + multi-protocol targets) and Phase 3
(validator). Does NOT reuse the older `multi_agent_executor.execute_pipeline`
because that one operates on registered tool-pools, not on capability-router
matches — different abstraction. We keep the same DAG ideas but on Phase 6
primitives.

Public surface:
    pe = PlanExecutor(capability_router, validator, dispatcher)
    result = pe.execute(plan)            # blocking; returns dict
    q = pe.subscribe()                   # asyncio.Queue of SSE events
    pe.unsubscribe(q)
    pe.recorder                          # PlanRecorder instance (Phase 6.12)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time
import weakref
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed, Future
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Deque, Dict, List, Optional, Set, Tuple

from .step_space import space_for_step
from .plan_schema import (
    HopResult, HopSpec, Plan, contract_pass_from,
    ON_FAIL_ABORT, ON_FAIL_CONTINUE, ON_FAIL_REPLAN,
)

if TYPE_CHECKING:
    from .schritt_waechter import Schatten

logger = logging.getLogger(__name__)


# Phase 11.N — accept both `{{state.ideas.0}}` (dot) and `{{state.ideas[0]}}`
# (bracket) syntaxes. The capture group is the path AFTER the leading
# `state.` prefix, possibly mixing `.` and `[N]` segments.
_TEMPLATE_RE = re.compile(r"\{\{\s*state\.([a-zA-Z_][\w.\[\]]*?)\s*\}\}")
_MAX_REPLANS = int(os.environ.get("PLAN_MAX_REPLANS", "1"))
_MAX_PARALLEL = int(os.environ.get("PLAN_MAX_PARALLEL", "4"))
# A failing diary enqueue means a permanently lost episode, so it must be
# loud — but a queue that is broken is broken for EVERY plan, so logging each
# one would be a log bomb. First failure + every Nth after it.
_DIARY_FAIL_LOG_EVERY = 50


def _canonical_space_event_agent(event_id: str) -> Optional[str]:
    """Return the enabled canonical Space owner for an event, if any.

    The Space registry is the routing authority. Agent YAMLs can add metadata,
    but must never make a canonical event fall back to its legacy executor.
    """
    if not event_id:
        return None
    from .space_contract import load_space_contract

    contract = load_space_contract()
    space_id = contract.event_space_map.get(event_id)
    if not space_id:
        return None
    space = contract.spaces.get(space_id)
    if not isinstance(space, dict) or not space.get("enabled", True):
        return None
    agent = space.get("agent")
    if not isinstance(agent, str) or not agent.strip():
        raise RuntimeError(
            f"canonical space '{space_id}' has no OpenFang agent for '{event_id}'"
        )
    return agent.strip()


def _space_des_plans(plan: Any) -> Optional[str]:
    """Space des ersten Schritts, der einem Space gehoert; ``None`` = allgemeine Aufgabe.

    Reist schon mit ``plan_started``, damit die App in den Space springen kann, bevor
    der erste Schritt startet. Wirft nie.
    """
    try:
        for hop in getattr(plan, "hops", None) or []:
            space = space_for_step(getattr(hop, "capability", "") or "",
                                   getattr(hop, "execution_target", "") or "")
            if space:
                return space
    except Exception:  # noqa: BLE001 - ein Ereignisfeld darf keinen Plan stoppen
        pass
    return None


def _self_prior_beobachtungen(plan: Any, hop_results: List[Any]) -> List[Tuple[str, bool]]:
    """Welche (capability, success)-Paare sollen das Selbstbild aktualisieren?

    Brain T1: nur verifizierte Schritte lehren das Selbstbild etwas.
    `contract_pass is None` heisst "niemand hat nachgesehen" - kein Signal,
    diese Hops werden uebersprungen. Jede Capability zaehlt hoechstens
    einmal (der erste verifizierte Treffer zaehlt). Testlaeufe
    (decision_outcome.is_test_run) liefern nichts, damit sie das
    Selbstbild nicht verzerren. Capabilities ohne Namen werden ignoriert.
    """
    from .decision_outcome import is_test_run, wirksamer_befund

    intent = getattr(plan, "intent", "") or ""
    trace_id = getattr(plan, "trace_id", "") or ""
    if is_test_run(intent, trace_id):
        return []

    beobachtungen: List[Tuple[str, bool]] = []
    seen_caps: Set[str] = set()
    for hop in hop_results or []:
        cap = getattr(hop, "capability", None) or ""
        if not cap or cap in seen_caps:
            continue
        befund = wirksamer_befund(hop)
        if befund is None:
            continue
        seen_caps.add(cap)
        beobachtungen.append((cap, befund is True))
    return beobachtungen


# ── Plan recording (Phase 6.12) ──────────────────────────────────────


class PlanRecorder:
    """Bounded in-memory ring + JSONL append. Survives Brain restart for
    history-replay UI."""

    def __init__(self, path: Optional[Path] = None, max_in_memory: int = 100) -> None:
        if path is None:
            path = Path(__file__).resolve().parent.parent / "data" / "multihop_history.jsonl"
        self.path = Path(path)
        self._recent: Deque[Dict[str, Any]] = deque(maxlen=max_in_memory)
        self._by_id: Dict[str, Dict[str, Any]] = {}
        # E2E-Trace (2026-06-09): trace_id-Index (Spiegel zu _by_id), damit auch
        # plan-lose Zweige (SoM/som-team/meta/easy/no-plan) per trace_id auffindbar
        # sind. GET /api/trace/{id} liest hier.
        self._by_trace: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        try:
            if self.path.exists():
                with self.path.open("r", encoding="utf-8") as f:
                    for line in f.readlines()[-100:]:
                        try:
                            d = json.loads(line)
                            if d.get("plan_id") or d.get("trace_id"):
                                self._recent.append(d)
                                if d.get("plan_id"):
                                    self._by_id[d["plan_id"]] = d
                                if d.get("trace_id"):
                                    self._by_trace[d["trace_id"]] = d
                        except Exception:
                            continue
        except Exception as e:
            logger.debug(f"[plan-recorder] load skipped: {e}")

    def record(self, snapshot: Dict[str, Any]) -> None:
        with self._lock:
            self._recent.append(snapshot)
            if snapshot.get("plan_id"):
                self._by_id[snapshot["plan_id"]] = snapshot
            if snapshot.get("trace_id"):
                self._by_trace[snapshot["trace_id"]] = snapshot
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(snapshot, ensure_ascii=False, default=str) + "\n")
            except Exception as e:
                logger.debug(f"[plan-recorder] persist failed: {e}")
            # 2026-05-19 — Approach B routing-matrix auto-train. Fire-and-
            # forget: feeds ONLY trustworthy shortcut+ok decisions to the
            # :5001 ProductionPlanner so the matrix learns organically from
            # live routing without cementing LLM-planner mistakes. Fully
            # best-effort — import + call are guarded so a missing/broken
            # hook can never disturb plan execution.
            try:
                from core.routing_matrix_autotrain import maybe_autotrain
                maybe_autotrain(snapshot)
            except Exception as e:
                logger.debug(f"[plan-recorder] autotrain skipped: {e}")
            # Baustein A — learn agent SEQUENCES per intent. Fire-and-forget;
            # no-op unless SEQUENCE_LEARNER_ENABLED. Uses ok=True (= verified
            # with Baustein D) as the success signal.
            try:
                from core.sequence_learner import maybe_observe
                maybe_observe(snapshot)
            except Exception as e:
                logger.debug(f"[plan-recorder] seq-learn skipped: {e}")

    def list(self, *, limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            items = list(self._recent)[-limit:][::-1]
            return [
                {
                    "plan_id": s.get("plan_id"),
                    "ts": s.get("ts"),
                    "intent": (s.get("intent") or "")[:200],
                    "hop_count": s.get("hop_count"),
                    "ok": s.get("ok"),
                    "elapsed_s": s.get("elapsed_s"),
                }
                for s in items
            ]

    def get(self, plan_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._by_id.get(plan_id)

    # ── E2E-Trace (2026-06-09) ────────────────────────────────────────────────
    def get_by_trace(self, trace_id: str) -> Optional[Dict[str, Any]]:
        """Volle Trace-Kette per trace_id (eingabe->...->ausgabe). Fuer
        GET /api/trace/{trace_id}."""
        with self._lock:
            return self._by_trace.get(trace_id)

    def attach_final(self, plan_id: str, text: str) -> None:
        """Haengt die AUSGABE (synthesis final_text) an einen schon recordeten
        Plan — bisher wurde final_text nie gespeichert. Patcht den in-memory-
        Snapshot + persistiert eine Patch-Zeile (best-effort)."""
        with self._lock:
            snap = self._by_id.get(plan_id)
            if snap is None:
                return
            snap["final_text"] = text
            try:
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"_patch": "final_text", "plan_id": plan_id,
                                        "trace_id": snap.get("trace_id"), "final_text": text},
                                       ensure_ascii=False, default=str) + "\n")
            except Exception as e:  # noqa: BLE001
                logger.debug(f"[plan-recorder] attach_final persist failed: {e}")

    def record_spur(self, trace_id: str, weg: str, ok: Any) -> bool:
        """Spur-Eintrag fuer einen Satz, der noch keinen hat (feste Wege ohne ``record_lite``).

        Ohne Satztext und ohne Antwort: nur trace_id, Weg, ok und Zeit (Lage-Abfrage
        scripts/brain_lage.py). Kein Training (anders als ``record``). True = geschrieben.
        """
        import time as _t
        if not trace_id:
            return False
        with self._lock:
            if trace_id in self._by_trace:
                return False
            snap = {"trace_id": trace_id, "intent": "", "routed_via": weg or "ohne-weg",
                    "ok": ok if isinstance(ok, bool) else None, "ts": _t.time(), "stages": [], "spur": True}
            self._recent.append(snap)
            self._by_trace[trace_id] = snap
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(snap, ensure_ascii=False) + "\n")
            except Exception as e:  # noqa: BLE001
                logger.debug(f"[plan-recorder] spur persist failed: {e}")
            return True

    def attach_weiche(self, trace_id: str, vorschlag: Dict[str, Any]) -> bool:
        """Haengt den Vorschlag der Weiche (Schattenbetrieb, core/weiche.py) an die Spur.

        Nur im Speicher: dauerhaft steht der Vorschlag in data/weiche_schatten.jsonl. Keine
        Patch-Zeile hier, denn ``_load`` naehme eine Zeile mit trace_id als ganzen Snapshot.
        True = an einen vorhandenen Snapshot gehaengt.
        """
        if not trace_id or not isinstance(vorschlag, dict):
            return False
        with self._lock:
            snap = self._by_trace.get(trace_id)
            if snap is None:
                return False
            snap["weiche"] = {k: v for k, v in vorschlag.items() if k != "trace_id"}
            return True

    def record_lite(self, trace_id: str, intent: str, routed_via: str,
                    final_text: str = "") -> None:
        """Mini-Snapshot fuer plan-lose Zweige (SoM/som-team/meta/easy/no-plan),
        damit auch sie im Trace auftauchen (trace_id + routed_via + Ausgabe).
        Per-Schritt-stages der SoM-Worker werden via append_stage gemerged."""
        import time as _t
        snap = {"trace_id": trace_id, "intent": (intent or "")[:500],
                "routed_via": routed_via, "final_text": final_text,
                "ts": _t.time(), "stages": [
                    {"stage": "eingabe", "component": "multihop_execute",
                     "ts": _t.time(), "outcome": "received"},
                    {"stage": "route", "component": "difficulty_router",
                     "ts": _t.time(), "outcome": routed_via},
                ], "ok": True}
        self.record(snap)

    def append_stage(self, trace_id: str, stage: str, component: str,
                     outcome: str = "") -> None:
        """Haengt ein Stage-Event an den Trace (von SoM-Workern via
        POST /api/trace/{id}/stage + intern). Legt einen leeren Trace an, falls
        die trace_id noch unbekannt ist (Race: Worker pusht vor record_lite)."""
        import time as _t
        with self._lock:
            snap = self._by_trace.get(trace_id)
            if snap is None:
                snap = {"trace_id": trace_id, "intent": "", "routed_via": "",
                        "stages": [], "ts": _t.time(), "ok": True}
                self._by_trace[trace_id] = snap
                self._recent.append(snap)
            snap.setdefault("stages", []).append(
                {"stage": stage, "component": component, "ts": _t.time(), "outcome": outcome})


# ── Plan executor ─────────────────────────────────────────────────────


def _auftraege_an() -> bool:
    """K1-Schalter defensiv lesen: Importproblem = aus (altes Verhalten)."""
    try:
        from core import agent_auftraege as _aa
        return bool(_aa.AGENT_AUFTRAEGE_ENABLED)
    except Exception:
        return False


# Schluessel eines vollstaendigen Brain-zu-OpenFang-Handoff-Bundles.
_BUNDLE_SCHLUESSEL = ("channel_intent", "brain_plan", "space_execution_contracts",
                      "lifecycle", "handoff")


# Ereignisse, die der Plan nie wiederholt: Eine verlorene Antwort kann auf eine schon
# angewandte Aenderung folgen. Bei "zurueck" naehme ein zweiter Versuch die
# naechstaeltere Aenderung zurueck.
_EINMAL_EREIGNISSE = frozenset({"bubble.create", "idea.aenderung_zurueck"})

# Ereignisse, die nie als Agenten-Auftrag laufen: der Agent hat kein Werkzeug dafuer.
_OHNE_AGENTENWEG = {
    "bubble.evaluate": "bubble.evaluate: kein Agentenweg; eine Urteilsfrage zur Bubble läuft als Einschätzen",
}


# Ereignisse und Werkzeuge, die nur der Rueckweg im Gehirn ruft (core/ideen_bewertung, direkt
# ueber den McpExecutor), nie ein Plan-Schritt. Geprueft wird das Ereignis UND jedes Ziel des
# Schritts, damit kein anderer Faehigkeitsname mit einem passenden Ziel durchrutscht.
NUR_RUECKWEG = frozenset({"idea.bewertung_speichern"})
NUR_RUECKWEG_WERKZEUGE = frozenset({"bubble_bewertung"})
ABHAKEN_WERKZEUG = "bewertung_todo"


def _werkzeug_des_ziels(ziel: Any) -> str:
    """Werkzeugname eines MCP-Ziels in jeder Schreibweise, die der McpExecutor annimmt, sonst ""."""
    if not isinstance(ziel, str) or not ziel.strip().lower().startswith("mcp:"):
        return ""
    teile = [t.strip() for t in ziel.strip().split(":", 1)[1].split(":", 2)]
    return teile[-1].lower().replace("-", "_") if len(teile) == 3 else ""


def _nur_ueber_rueckweg(event_id: Any, rendered_arg: Any, *ziele: Any) -> str:
    """Fehlertext, wenn ein Plan-Schritt den Bewertungs-Rueckweg umgehen wuerde, sonst "". Wirft nie."""
    try:
        werkzeuge = {_werkzeug_des_ziels(z) for z in ziele} - {""}
        if event_id in NUR_RUECKWEG or werkzeuge & NUR_RUECKWEG_WERKZEUGE:
            return f"{event_id or 'bubble_bewertung'}: nur über „Bewerte diese Bubble“, nie per Plan"
        if event_id == "idea.todo_abhaken" or ABHAKEN_WERKZEUG in werkzeuge:
            from . import ideen_dokument as _dm
            if _dm._argument(rendered_arg).get("durch") != "hand":
                return "idea.todo_abhaken: per Plan nur von Hand („To-do N erledigt“)"
    except Exception:  # noqa: BLE001
        return f"{event_id}: Argumente nicht lesbar, nicht ausgeführt"
    return ""


def _ereignis_von(capability: Any) -> str:
    """Kanonisches Ereignis einer Faehigkeit (bubble_evaluate -> bubble.evaluate). Wirft nie."""
    try:
        from .capability_targets import canonical_space_event_id
        return canonical_space_event_id(str(capability or "")) or ""
    except Exception:  # noqa: BLE001
        return ""


def _space_des_ereignisses(ereignis: str) -> Optional[str]:
    """Space eines Ereignisses aus dem Verzeichnis: eigenes Ereignis, sonst Praefix. Wirft nie."""
    if not ereignis:
        return None
    try:
        from .space_contract import load_space_contract
        vertrag = load_space_contract()
        if ereignis in vertrag.event_space_map:
            return vertrag.event_space_map[ereignis]
        for space_id, meta in vertrag.spaces.items():
            for praefix in (meta or {}).get("prefixes") or []:
                if isinstance(praefix, str) and praefix and ereignis.startswith(praefix):
                    return space_id
    except Exception:  # noqa: BLE001
        return None
    return None


def _ziel_des_plans(plan: Any, ok: bool, executed: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """(33) ``ziel`` fuer einen festen Ideen-Schreibaufruf (ein Schritt), sonst ``None``. Wirft nie."""
    try:
        if not ok or len(executed) != 1:
            return None
        from core.ideen_abkuerzung import ziel_fuer_schritt

        (hr,) = executed.values()
        hop = plan.hops[0] if getattr(plan, "hops", None) else None
        capability = getattr(hr, "capability", None) or getattr(hop, "capability", None)
        argumente = getattr(hr, "rendered_arg", None) or getattr(hop, "arg_template", "")
        bubble = getattr(plan, "ziel_bubble_id", "") or ""
        return ziel_fuer_schritt(capability, bool(getattr(hr, "ok", False)), argumente,
                                 getattr(hr, "result", None), {"bubble": {"id": bubble}} if bubble else None)
    except Exception:  # noqa: BLE001
        return None


def _abschluss_ereignis(plan_id: str, ok: bool, result: Dict[str, Any], executed: Dict[str, Any],
                        ziel: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Nutzlast von ``plan_completed`` fuer die App.

    - Angenommener Auftrag (pending): ``status: "angenommen"`` ohne Dauer. Die Dauer der
      Annahme ist nicht die des Laufs (Dritter Lauf: "fertig in 2,0 s" bei 165 s).
    - Hinweis oder Rueckfrage (bewusst nichts geaendert): ``hinweis``/``rueckfrage`` true,
      damit die App das nicht als ✕ zeigt.
    """
    if result.get("pending"):
        return {"plan_id": plan_id, "ok": True, "pending": True, "status": "angenommen",
                "fertig": False, "hop_count": len(executed)}
    nutzlast: Dict[str, Any] = {"plan_id": plan_id, "ok": ok, "elapsed_s": result.get("elapsed_s"),
                                "hop_count": len(executed)}
    if ok and ziel:
        nutzlast["ziel"] = ziel
    if not ok:
        try:
            from core.ideen_abkuerzung import fehlerart
            fehler = next((hr.error for hr in executed.values() if not hr.ok and not hr.pending and hr.error), "")
            art = fehlerart(fehler)
            if art:
                nutzlast[art] = True
        except Exception:  # noqa: BLE001
            pass
    return nutzlast


def _desktop_tagesrest() -> int:
    # Die Tagesgrenze gilt fuer den Agenten, der denkt (VIBEMIND_DESKTOP_AGENT); ohne Eintrag
    # in agent_budget.yaml ist der Rest 0 und die Schleife startet nicht.
    from .desktop_denker import denkender_agent
    from .desktop_tagesrest import tagesrest
    return tagesrest(denkender_agent())


def _aenderung_id_fuer(target: Any, plan_ctx: Optional[Dict[str, Any]]) -> str:
    """Plan-Kennung, unter der die Supabase die Schreibvorgaenge eines Plans gruppiert.

    Nur fuer ``supabase:``-Ziele: dort setzt der Client sie als Kopf
    ``X-Aenderung-Id``. Andere Ausfuehrer bekommen sie nicht in die Nutzlast.
    """
    if not isinstance(target, str) or not target.lower().startswith("supabase:"):
        return ""
    plan_id = (plan_ctx or {}).get("plan_id")
    return plan_id if isinstance(plan_id, str) else ""


def _auftragsweg(plan_ctx: Optional[Dict[str, Any]]) -> bool:
    """K1-Auftragsweg nur bei Flag an UND Nutzeranfrage (plan_ctx hat antwortkanal).

    Autonome Plaene (brain-loops, SelfSteerer, Discourse ...) setzen keinen
    antwortkanal und bleiben beim Verhalten vor K1 (OpenFangExecutor,
    Handoff-Gate fail-closed) - bis K4.
    """
    return _auftraege_an() and bool((plan_ctx or {}).get("antwortkanal"))


def _custom_normal(teil: str) -> str:
    """Normalisiert wie die Ausfuehrer: Leerraum raus, klein, ``-`` -> ``_``
    (McpExecutor._tool_namespace_component, OpenFangExecutor vergleicht Namen klein und ohne Rand)."""
    return re.sub(r"\s+", "", teil).lower().replace("-", "_")


def _nennt_custom_agent_oder_werkzeug(*texte: Any) -> bool:
    """Nennt ein Name oder Ziel den Agenten (``openfang:space-*``) oder ein Werkzeug (``mcp_custom_*``,
    Server ``custom-*``) eines Custom Space? Normalisiert genau wie die Ausfuehrer, damit keine
    Schreibweise (Gross/klein, Leerraum, ``-``/``_``) an der Sperre vorbeikommt. Wirft nie."""
    for text in texte:
        if not isinstance(text, str):
            continue
        normal = _custom_normal(text)
        if "mcp_custom_" in normal:
            return True
        art, _, rest = normal.partition(":")
        if art == "openfang" and rest.startswith("space_"):
            return True
        if art == "mcp":
            teile = rest.split(":", 2)
            # mcp:<agent>:<server>:<tool>; der Werkzeugname wird mcp_<server>_<tool>.
            if teile and teile[0].startswith("space_"):
                return True
            if len(teile) >= 2 and teile[1].startswith("custom_"):
                return True
    return False


class PlanExecutor:
    def __init__(
        self,
        capability_router: Any = None,
        validator: Any = None,
        dispatcher: Any = None,
        kg: Any = None,
        recorder: Optional[PlanRecorder] = None,
        schritt_waechter: Optional["Schatten"] = None,
    ) -> None:
        self.capability_router = capability_router
        self.validator = validator
        self.dispatcher = dispatcher
        self.kg = kg                               # for KG-hit capture per hop
        # Baustein D.2 — execution-log (RAG index over the trace). Lazy; no-op
        # unless EXECUTION_LOG_ENABLED + a KG is present.
        self._exec_log = None
        try:
            from core.execution_log import ExecutionLog
            self._exec_log = ExecutionLog(kg)
        except Exception:
            self._exec_log = None
        self.recorder = recorder or PlanRecorder()
        # Schritt-Waechter (Schatten). Eine Instanz je Executor; parallele
        # Schritte teilen sie (die Sperre gilt je Instanz). Ohne Angabe nur bei
        # SCHRITT_WAECHTER != "0". Ein Fehler hier laesst den Waechter aus.
        if schritt_waechter is None:
            try:
                from .schritt_waechter import Schatten, modus, vorgabe_pfad
                if modus() != "0":
                    schritt_waechter = Schatten(vorgabe_pfad())
            except Exception as exc:
                schritt_waechter = None
                self._schritt_waechter_warne("Bau", exc)
        self._schritt_waechter = schritt_waechter
        self._subscribers: "weakref.WeakSet[asyncio.Queue]" = weakref.WeakSet()
        self._publish_loop: Optional[asyncio.AbstractEventLoop] = None
        # Lauf 8 (Punkt 29): Jedes Ereignis traegt plan_id und trace_id SEINES Laufs. Jeder Satz
        # laeuft in einem eigenen Thread (asyncio.to_thread); hop_started/hop_completed hatten
        # gar keine plan_id, und die App ordnete Ereignisse ueberlappender Saetze nach Reihenfolge zu.
        self._lauf = threading.local()
        self._lock = threading.RLock()
        # Phase 11.U.A — multi-plan execution. Replaces the single-plan
        # mutex from Phase 6.14.1 with a bounded semaphore (N concurrent
        # plans) plus a tracking dict. Per-plan context (was instance
        # attrs) now flows as a parameter through _exec_hop.
        # Backward-compat: _exec_lock retained as Lock() for callers using
        # is_busy() during attach-phase, but no longer enforces serialisation.
        self._max_concurrent = int(os.environ.get("PLAN_MAX_CONCURRENT", "3"))
        self._exec_semaphore = threading.BoundedSemaphore(self._max_concurrent)
        self._exec_lock = threading.Lock()  # legacy, used only for is_busy reads
        self._active_plans: Dict[str, Dict[str, Any]] = {}
        self._active_plans_lock = threading.Lock()
        # Backward-compat shims read by stats / busy_status
        self._active_plan_id: Optional[str] = None
        self._active_plan_started_at: Optional[float] = None
        # Phase 6.14.2 — DiscourseEngine reference, set via attach_discourse_engine
        self._discourse_engine = None
        # Phase 6.14.3 — KG settle window (env-overridable)
        self._kg_settle_s = float(os.environ.get("MULTIHOP_KG_SETTLE_S", "0"))
        # Phase 6.14.4 — write plan + hop snapshots to brain-episodic
        self._episodic_enabled = os.environ.get(
            "MULTIHOP_EPISODIC_WRITE", "1",
        ) not in ("0", "false", "False")
        self.stats: Dict[str, Any] = {
            "plans_executed": 0,
            "hops_executed": 0,
            "hops_ok": 0,
            "hops_failed": 0,
            "replans_triggered": 0,
            "validator_blocks": 0,
            "total_elapsed_s": 0.0,
            "last_error": None,
            "rejected_busy": 0,
            "kg_settles": 0,
            "episodic_writes": 0,
            # Phase 1 diary queue. The queue is the ONLY path an executed plan
            # has to persistent memory, so a dropped enqueue is a permanently
            # lost episode. enqueue_plan never raises and only logs, which
            # makes "1 lost" and "10.000 lost" look identical — count them.
            "diary_enqueued": 0,
            "diary_enqueue_failures": 0,
        }

    # ── Pub/Sub for SSE (Phase 6.11) ───────────────────────────────

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Bind the FastAPI event-loop so background threads can publish."""
        self._publish_loop = loop

    def attach_discourse_engine(self, de) -> None:
        """Phase 6.14.2 — wire DiscourseEngine so plan execution can pause
        idle/response loops and avoid concurrent KG writes."""
        self._discourse_engine = de

    def attach_continuous_thinking(self, cte) -> None:
        """Phase 7.5 — wire ContinuousThinkingEngine so plan completions and
        rewards become meaningful seeds for the thought stream."""
        self._continuous_thinking = cte

    def attach_decision_graph(self, dg) -> None:
        """Phase 8.B — wire Neo4j decision graph so plans/hops are visible
        in the decision-theatre UI."""
        self._decision_graph = dg

    # Phase 7.3 — provider success tracker. Maps (capability, target_kind)
    # to {success, fail} counts. After each hop we update the score; the
    # planner can later read it to break ties when multiple targets are
    # available. Read via get_provider_scores().
    def record_provider_outcome(
        self, capability: Optional[str], target: Optional[str], ok: bool,
    ) -> None:
        if not target:
            return
        kind = target.split(":", 1)[0].lower() if ":" in target else target.lower()
        key = f"{capability or '_any_'}:{kind}"
        with self._lock:
            scores = getattr(self, "_provider_scores", None)
            if scores is None:
                scores = {}
                self._provider_scores = scores
            entry = scores.setdefault(key, {"success": 0, "fail": 0})
            if ok:
                entry["success"] += 1
            else:
                entry["fail"] += 1

    def get_provider_scores(self) -> Dict[str, Any]:
        with self._lock:
            scores = dict(getattr(self, "_provider_scores", {}) or {})
        out = {}
        for key, e in scores.items():
            total = e["success"] + e["fail"]
            rate = (e["success"] / total) if total else 0.0
            out[key] = {**e, "total": total, "rate": round(rate, 3)}
        return out

    def record_plan_reward(self, plan_id: str, delta: float, reason: str = "") -> Dict[str, Any]:
        """Phase 7.1 — attach a user-feedback reward to a recently-executed plan.
        Updates the recorder snapshot's `reward_score` field and best-effort
        re-upserts the plan_execution episodic node so downstream consolidation
        sees the score. Idempotent for the same (plan_id, reason) pair."""
        snap = self.recorder.get(plan_id)
        if snap is None:
            return {"ok": False, "error": f"plan {plan_id} not in recorder"}
        prev = float(snap.get("reward_score") or 0.0)
        new_score = max(-2.0, min(2.0, prev + float(delta)))
        snap["reward_score"] = round(new_score, 3)
        snap["reward_reason"] = reason
        snap["reward_ts"] = time.time()
        # Re-publish into episodic with updated score so cross-session
        # consolidation picks the better-rated plans up.
        if self._episodic_enabled:
            try:
                self._episodic_write(snap)
            except Exception as e:
                logger.debug(f"[plan-executor] reward episodic re-upsert failed: {e}")
        # Also fire an SSE event so any listening UI updates the history badge
        self._publish("plan_rewarded", {
            "plan_id": plan_id, "delta": delta,
            "reward_score": new_score, "reason": reason,
        })
        # Phase 7.5 — surface to ContinuousThinkingEngine
        cte = getattr(self, "_continuous_thinking", None)
        if cte is not None:
            try:
                cte.record_event("plan_rewarded", {
                    "plan_id": plan_id,
                    "intent": (snap.get("intent") or "")[:120],
                    "score": new_score,
                    "reason": reason,
                })
            except Exception:
                pass
        with self._lock:
            self.stats.setdefault("rewards_recorded", 0)
            self.stats["rewards_recorded"] += 1
        return {"ok": True, "plan_id": plan_id, "reward_score": new_score, "delta": delta}

    def is_busy(self) -> bool:
        """Phase 11.U.A — busy means: at the concurrency cap. Below the
        cap, more plans are still acceptable."""
        with self._active_plans_lock:
            return len(self._active_plans) >= self._max_concurrent

    def busy_status(self) -> Dict[str, Any]:
        with self._active_plans_lock:
            active_list = [
                {
                    "plan_id": pid,
                    "intent_preview": (info.get("intent") or "")[:80],
                    "active_for_s": round(time.time() - info["started_at"], 2),
                }
                for pid, info in self._active_plans.items()
            ]
            in_flight = len(active_list)
        return {
            # `busy` semantics now: at-cap (no more plans accepted)
            "busy": in_flight >= self._max_concurrent,
            "in_flight": in_flight,
            "max_concurrent": self._max_concurrent,
            "active_plans": active_list,
            # Back-compat fields (most-recent plan if any)
            "active_plan_id": active_list[0]["plan_id"] if active_list else None,
            "active_for_s": active_list[0]["active_for_s"] if active_list else None,
        }

    def _expand_repeat_hop(
        self, hop: HopSpec, state: Dict[str, Any], executed: Dict[str, "HopResult"],
    ) -> "Tuple[List[HopSpec], HopResult]":
        """Phase 6.15.1 — expand a repeat-hop into N sibling sub-hops.
        Returns (children, fallback_parent_summary). If items list is
        empty, children=[] and parent_summary describes the no-op."""
        cfg = hop.repeat or {}
        items: List[Any] = []

        # Inline list takes precedence
        explicit = cfg.get("items")
        if isinstance(explicit, list):
            items = list(explicit)

        # Pull from state
        from_path = cfg.get("items_from")
        if not items and isinstance(from_path, str) and from_path:
            # Strip leading "state." if planner wrote it that way
            path = from_path
            if path.startswith("state."):
                path = path[len("state."):]
            cur: Any = state.get(path.split(".", 1)[0])
            for p in path.split(".")[1:]:
                if isinstance(cur, dict):
                    cur = cur.get(p)
                else:
                    cur = None
                    break
            if isinstance(cur, list):
                items = list(cur)

        # count: shorthand for "0..N-1" placeholders when planner couldn't
        # invent items but knows how many it wants.
        if not items:
            n = cfg.get("count")
            if isinstance(n, int) and n > 0:
                items = list(range(int(n)))

        # Hard cap so a runaway plan can't generate 10k sub-hops
        max_items = int(os.environ.get("MULTIHOP_REPEAT_MAX", "50"))
        if len(items) > max_items:
            items = items[:max_items]

        if not items:
            # Emit a synthetic parent result so dependents can proceed
            return [], HopResult(
                step_id=hop.step_id, ok=True,
                result={"expanded_into": [], "child_count": 0,
                        "note": "repeat-hop had no items"},
                capability=hop.capability, target=hop.execution_target,
                elapsed_s=0.0,
            )

        children: List[HopSpec] = []
        for i, item in enumerate(items):
            child_id = f"{hop.step_id}.{i}"
            children.append(HopSpec(
                step_id=child_id,
                description=f"{hop.description} [{i+1}/{len(items)}]",
                capability=hop.capability,
                execution_target=hop.execution_target,
                arg_kwarg=hop.arg_kwarg,
                arg_template=hop.arg_template,
                # children depend on the parent's deps, not on the parent
                # itself (parent is a synthetic aggregator)
                depends_on=list(hop.depends_on),
                # children write into per-iteration output_var
                output_var=f"{hop.output_var}_{i}" if hop.output_var else "",
                on_fail=hop.on_fail,
                validator=hop.validator,
                timeout_s=hop.timeout_s,
                retries=hop.retries,
                repeat=None,  # children are leaves
            ))
            # Attach the iteration context so _exec_hop can render {{item}}
            children[-1].__dict__["_repeat_ctx"] = {
                "item": item, "index": i + 1, "index0": i, "value": item,
            }
        # Update children's depends_on to include parent so any hop that
        # depends on the parent will wait for ALL children
        return children, HopResult(
            step_id=hop.step_id, ok=True,
            result={"expanded_into": [c.step_id for c in children],
                    "child_count": len(children)},
            capability=hop.capability, target=hop.execution_target,
            elapsed_s=0.0,
        )

    def _exec_log_schritt(self, **felder: Any) -> None:
        """Eine Zeile ins Ausfuehrungsprotokoll, ohne den Satz aufzuhalten.

        Befund 30.11.2026: ``record_step`` bettet den Eintrag ein. Hing der Einbettungsdienst,
        wartete der Satz hier seine vollen 30 s - als einzige Stelle im Ausfuehrer ohne Frist
        (Leseprobe 27 bis 38 s, obwohl Vorlauf, Treffer und Nachlauf begrenzt waren).
        Geschrieben wird immer; bei langsamem Dienst nur spaeter im Hintergrund. Wirft nie."""
        try:
            protokoll = self._exec_log
            if protokoll is None or not protokoll.enabled:
                return
            from . import frist as _frist
            _frist.mit_frist(lambda: protokoll.record_step(**felder),
                             _frist.sekunden("PLAN_EXEC_LOG_ZEIT_S", 1.0),
                             name="plan_exec_log", immer=True)
        except Exception:  # noqa: BLE001
            pass

    def _episodic_write(self, snapshot: Dict[str, Any]) -> None:
        """Phase 6.14.4 — push a plan-execution summary into brain-episodic
        as a thought-shaped node so consolidation + cross-session recall
        find it. Best-effort; never raises.
        """
        if self.kg is None:
            return
        upsert = getattr(self.kg, "_upsert_point", None)
        if upsert is None:
            return
        plan_id = snapshot.get("plan_id") or "plan_unknown"
        intent = snapshot.get("intent") or ""
        ok = bool(snapshot.get("ok"))
        executed = snapshot.get("executed") or {}
        hop_lines: List[str] = []
        for sid, hr in executed.items():
            mark = "OK" if hr.get("ok") else "FAIL"
            cap = hr.get("capability") or hr.get("target") or "?"
            err = hr.get("error") or ""
            line = f"  - {sid} [{mark}] {cap}"
            if err:
                line += f" :: {err[:120]}"
            hop_lines.append(line)
        text = (
            f"Multi-hop plan {plan_id} for intent: {intent}\n"
            f"Ok={ok} hops={snapshot.get('hop_count')} "
            f"elapsed={snapshot.get('elapsed_s')}s replans={snapshot.get('replans')}\n"
            + "\n".join(hop_lines[:10])
        )
        payload = {
            "plan_id": plan_id,
            "intent": intent[:500],
            "rationale": (snapshot.get("rationale") or "")[:500],
            "hop_count": snapshot.get("hop_count"),
            "ok": ok,
            "elapsed_s": snapshot.get("elapsed_s"),
            "source": "multihop_plan_executor",
            "tags": ["multihop", "plan_summary"],
            "ts": snapshot.get("ts"),
            # Phase 7.1 — user-attributed reward, default 0 until feedback
            "reward_score": snapshot.get("reward_score") or 0.0,
            "reward_reason": snapshot.get("reward_reason") or "",
        }
        try:
            pid = upsert(plan_id, "plan_execution", text, payload)
            if pid:
                with self._lock:
                    self.stats["episodic_writes"] += 1
        except Exception as e:
            logger.debug(f"[plan-executor] episodic upsert failed: {e}")

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        try:
            self._subscribers.discard(q)
        except Exception:
            pass

    @staticmethod
    def _tappend(plan, stage: str, component: str, outcome: str = "") -> None:
        """E2E-Trace: ein Stage-Event an plan._stages haengen (landet im Recorder-
        Snapshot). NUR Liste-Append, KEIN I/O, try/except — kein Hot-Path-Risiko."""
        try:
            plan._stages.append({"stage": stage, "component": component,
                                 "ts": time.time(), "outcome": outcome})
        except Exception:  # noqa: BLE001
            pass

    def _desktop_spur(self, plan_ctx: Optional[Dict[str, Any]]) -> Optional[Callable[[str], None]]:
        """Je Desktop-Aktion eine Stufe ``desktop`` in der Spur des Satzes (GET /api/trace/{id})."""
        trace_id = str((plan_ctx or {}).get("trace_id") or "")
        recorder = getattr(self, "recorder", None)
        if not trace_id or recorder is None or not hasattr(recorder, "append_stage"):
            return None

        def spur(zeile: str) -> None:
            recorder.append_stage(trace_id, "desktop", "brain-desktop/desktop_task_step", zeile)
        return spur

    def _desktop_ende(self, plan_ctx: Optional[Dict[str, Any]], hop: Any) -> Callable[[Dict[str, Any]], None]:
        """Das Ende einer Desktop-Schleife im Hintergrund als zweites ``plan_completed`` mit
        ``berichtigt``: Die Standzeile ersetzt damit "angenommen" durch das echte Ergebnis
        (bei einem Trockenlauf: was er getan haette und dass nichts ausgefuehrt wurde)."""
        plan_id = str((plan_ctx or {}).get("plan_id") or "")
        trace_id = str((plan_ctx or {}).get("trace_id") or "")
        beginn = time.time()

        def ende(abschluss: Dict[str, Any]) -> None:
            # Zuerst die Leitstelle (Reihe und Bericht), auch fuer getippte Aufgaben und ohne Plan-Kennung.
            try:
                from .desktop_leitstelle import ende_melden
                ende_melden(abschluss)
            except Exception as e:  # noqa: BLE001 - die Meldung an den Nutzer haengt nicht daran
                logger.debug(f"[plan-executor] Leitstelle nicht benachrichtigt: {type(e).__name__}")
            if not plan_id:
                return
            zustand = abschluss.get("zustand")
            self._publish("plan_completed", {
                "plan_id": plan_id, "trace_id": trace_id, "berichtigt": True,
                "ok": zustand == "fertig", "space": "desktop",
                "capability": getattr(hop, "capability", "") or "",
                "final_text": str(abschluss.get("ergebnis") or ""),
                "elapsed_s": round(time.time() - beginn, 1),
                **({"error": str(abschluss.get("grund") or "")} if zustand != "fertig" else {}),
                **({"trocken": True} if abschluss.get("trocken") is True else {}),
            })
            self._desktop_spur_melden(trace_id, abschluss)
        return ende

    def _custom_schritt(self, hop: HopSpec, plan_ctx: Dict[str, Any], t0: float) -> Optional[HopResult]:
        """Ein Schritt an einen Custom Space, oder ``None``, wenn der Schritt keiner ist.

        Kein Plan erreicht einen Custom Space, gleich woher er kommt (Planer, Aufrufer, Register):
        Jeder Schritt mit einem Custom-Namen oder einem ``custom:``-Ziel endet mit ``NUR_FESTER_WEG``,
        und nichts wird gerufen. Einen Direktweg wie in Stufe 5 gibt es nicht mehr; ein Satz erreicht
        den Space nur ueber Weiche und Agent (core/custom_space_ziel.ablauf). Auch ein unbekannter Name,
        der mit "custom." beginnt, bekommt dieselbe Ablehnung: sonst liesse sich an der Fehlermeldung
        ablesen, welche Custom Spaces es gibt.

        Seit Stufe 6 nennen ``openfang:space-*`` den Agenten und ``mcp_custom_*`` die Werkzeuge eines
        Custom Space: auch solche Schritte enden hier (doppelte Absicherung; der Agent hat sonst keinen
        Weg ausser ueber custom_space_ziel.ablauf).
        """
        try:
            from . import custom_spaces as _cs

            ziel_text = hop.execution_target if isinstance(hop.execution_target, str) else ""
            if (_cs.faehigkeit(hop.capability) is None and not ziel_text.startswith(_cs.ZIEL_ART + ":")
                    and not _cs.sieht_aus_wie_custom(hop.capability)
                    and not _nennt_custom_agent_oder_werkzeug(hop.capability, ziel_text)):
                return None
        except Exception:  # noqa: BLE001 - ein Fehler hier darf keinen anderen Schritt stoeren
            return None
        return HopResult(
            step_id=hop.step_id, ok=False, error=_cs.NUR_FESTER_WEG, result=None,
            capability=hop.capability, target=ziel_text or None,
            rendered_arg=None, kg_hits=[], elapsed_s=time.time() - t0,
            contract_pass=False, reward=-1.0,
        )

    def _desktop_spur_melden(self, trace_id: str, abschluss: Any) -> None:
        """Baustufe B: was die Desktop-Schleife getan hat, als Bereichs-Spur unter den Satz
        (core/bereichs_spur.aus_desktop). Die Schleife gibt den Eintrag des Aufgabenbuchs unter
        ``aufgabe`` mit; fehlt er, bleiben Stand und Ergebnis, ohne Schritte. Meldungen der
        Schritte werden mitgespeichert (Entscheidung des Betreibers, 01.12.2026; sie koennen
        Programmnamen und Fenstertitel tragen und gehen nur in die lokale Ansicht).
        ``BEREICHS_SPUR_DESKTOP_MELDUNG=0`` schaltet das aus. Wartet hoechstens die Frist von
        ``bereichs_spur.melden`` und wirft nie."""
        try:
            from collections.abc import Mapping

            from core import bereichs_spur as _bs

            buch = abschluss.get("aufgabe")
            if not isinstance(buch, Mapping):
                buch = {"id": abschluss.get("task_id"), "zustand": abschluss.get("zustand"),
                        "ergebnis": abschluss.get("ergebnis")}
            # Ohne Einstellung an. Gesetzt gilt nur ein klares Ja; alles andere (auch "off", "aus",
            # ein Tippfehler) schaltet aus.
            schalter = os.environ.get("BEREICHS_SPUR_DESKTOP_MELDUNG", "").strip().lower()
            mit_meldung = schalter in ("", "1", "true", "ja", "an", "on", "yes")
            _bs.melden(getattr(self, "_decision_graph", None), trace_id,
                       _bs.aus_desktop(dict(buch), mit_meldung=mit_meldung, ausfuehrer=abschluss.get("ausfuehrer")))
        except Exception as e:  # noqa: BLE001
            logger.debug(f"[plan-executor] Desktop-Spur nicht gemeldet: {type(e).__name__}")

    def _publish(self, kind: str, payload: Dict[str, Any]) -> None:
        if not self._subscribers:
            return
        ids = getattr(getattr(self, "_lauf", None), "ids", None)
        if ids and isinstance(payload, dict):
            # Nie ueberschreiben: ein Ereignis, das seine Kennung selbst nennt, behaelt sie.
            payload = {**{k: v for k, v in ids.items() if v}, **payload}
        event = {"kind": kind, "payload": payload, "ts": time.time()}
        loop = self._publish_loop
        for q in list(self._subscribers):
            try:
                if loop and loop.is_running():
                    loop.call_soon_threadsafe(self._safe_put, q, event)
                else:
                    # Best-effort sync fallback (test environment without a loop)
                    try:
                        q.put_nowait(event)
                    except Exception:
                        pass
            except Exception:
                pass

    @staticmethod
    def _safe_put(q: asyncio.Queue, event: Dict[str, Any]) -> None:
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            try:
                _ = q.get_nowait()  # drop oldest
                q.put_nowait(event)
            except Exception:
                pass

    # ── Public execute ────────────────────────────────────────────

    def execute(
        self,
        plan: Plan,
        *,
        replanner: Optional[Callable[[Plan, HopResult], Optional[Plan]]] = None,
        confirmed_events: Optional[Set[str]] = None,
        openfang_handoff_bundle: Optional[Dict[str, Any]] = None,
        start_state: Optional[Dict[str, Any]] = None,
        antwortkanal: Optional[Dict[str, Any]] = None,
        eingabe_herkunft: Optional[str] = None,
        desktop_ausfuehrer: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Walk the DAG. Returns a dict with `executed` (step_id → HopResult),
        `state`, `plan`, `ok`, `elapsed_s`, `replans`.

        Desktop-family events listed as mutating in the canonical space registry
        run only when their exact event id is present in ``confirmed_events``.

        Phase 6.14.1 — single-plan-at-a-time: parallel callers get a
        `busy` envelope back instead of stomping on shared state.
        Phase 6.14.2 — pauses DiscourseEngine for the duration of the run
        so idle/response ticks don't compete for KG/Supabase writes.
        """
        # Phase 11.U.A — Plan-Concurrency: bounded semaphore. Up to N plans
        # may run concurrently (default 3, env PLAN_MAX_CONCURRENT). Beyond
        # the cap, callers receive a `busy` envelope so the UI knows.
        if not self._exec_semaphore.acquire(blocking=False):
            with self._lock:
                self.stats["rejected_busy"] += 1
            with self._active_plans_lock:
                in_flight = len(self._active_plans)
            return {
                "ok": False,
                "busy": True,
                "in_flight": in_flight,
                "max_concurrent": self._max_concurrent,
                "error": (
                    f"plan-executor at concurrency cap "
                    f"({in_flight}/{self._max_concurrent}) — try again shortly"
                ),
                "plan_id": plan.plan_id,
            }

        t0 = time.time()
        # Register this plan in the active-plans dict
        with self._active_plans_lock:
            self._active_plans[plan.plan_id] = {
                "started_at": t0,
                "intent": plan.intent or "",
            }
            # Maintain back-compat instance attrs (point to most recent plan)
            self._active_plan_id = plan.plan_id
            self._active_plan_started_at = t0
        with self._lock:
            self.stats["plans_executed"] += 1
        self._lauf.ids = {"plan_id": plan.plan_id, "trace_id": getattr(plan, "trace_id", "") or ""}

        # Phase 11.U.A — pause discourse only when *first* concurrent plan
        # arrives. Last-out resumes. With multi-plan execution we can't
        # rely on the de.is_paused() heuristic anymore — track ourselves.
        de = self._discourse_engine
        is_first_plan = False
        try:
            if de is not None:
                with self._active_plans_lock:
                    is_first_plan = len(self._active_plans) == 1
                if is_first_plan and not de.is_paused():
                    de.pause()
        except Exception:
            de = None  # broken engine — proceed without pause

        self._publish("plan_started", {**plan.to_dict(), "space": _space_des_plans(plan)})
        self._tappend(plan, "execution", "plan-executor", f"started {len(plan.hops)} hops")

        # ── Phase 10 — Self-Reflective pre-execution context ─────────
        # Fire decision-recall + self-prior + critic. All best-effort:
        # any failure here must NEVER block the actual execution.
        decision_context: Dict[str, Any] = {
            "recall": [], "self_prior": {}, "critic": {},
        }
        try:
            from . import decision_recall, decision_self_prior, plan_critic
            from . import frist as _frist
            if self.kg is not None:
                # Beide Suchen brauchen je einen Vektor vom Einbettungsdienst und haben ZUSAMMEN
                # ein Zeitlimit (PLAN_VORLAUF_ZEIT_S, Vorgabe 2 s). Am 30.11.2026 wartete ein
                # fester Einzelschritt hier 27,9 s. Was nicht rechtzeitig da ist, bleibt leer;
                # was schon da ist, zaehlt.
                gefunden: Dict[str, Any] = {}

                def _vorlauf() -> None:
                    try:
                        gefunden["recall"] = decision_recall.recall(
                            plan.intent or "", self.kg, k=5,
                        )
                    except Exception as e:
                        logger.debug(f"[plan-executor] recall failed: {e}")
                    try:
                        gefunden["self_prior"] = decision_self_prior.prior(
                            plan.intent or "", self.kg, k=8,
                        )
                    except Exception as e:
                        logger.debug(f"[plan-executor] self_prior failed: {e}")

                _, _vorlauf_fertig = _frist.mit_frist(
                    _vorlauf, _frist.sekunden("PLAN_VORLAUF_ZEIT_S", 2.0), name="plan_vorlauf")
                for _teil in ("recall", "self_prior"):
                    if _teil in gefunden:
                        decision_context[_teil] = gefunden[_teil]
                if not _vorlauf_fertig:
                    decision_context["vorlauf_zeit"] = True
            try:
                decision_context["critic"] = plan_critic.critique(
                    plan, plan.intent or "", self.dispatcher,
                )
            except Exception as e:
                logger.debug(f"[plan-executor] critic failed: {e}")
            self._publish("plan_context", {
                "plan_id": plan.plan_id,
                "recall_count": len(decision_context["recall"] or []),
                "self_prior_best": (decision_context.get("self_prior") or {}).get("best_capability"),
                "critic_recommend": (decision_context.get("critic") or {}).get("recommend"),
                "critic_score": (decision_context.get("critic") or {}).get("score", 0.0),
            })
        except Exception as e:
            logger.debug(f"[plan-executor] phase-10 pre-context failed: {e}")
        # End Phase 10 pre-context

        # Phase 11.U.A — context as a per-call dict instead of instance attrs.
        # Pre-11.U.A this lived on `self`, which clobbered if two plans ran
        # concurrently. Per-call context = race-free multi-plan execution.
        plan_ctx: Dict[str, Any] = {
            "decision_context": decision_context,
            "plan_intent": plan.intent or "",
            "plan_rationale": getattr(plan, "rationale", "") or "",
            "plan_id": plan.plan_id,
            "plan_revision": plan.plan_revision,
            "trace_id": getattr(plan, "trace_id", "") or "",
            "confirmed_events": set(confirmed_events or ()),
            "antwortkanal": antwortkanal,
            # Desktop-Schleife: nur der Aufrufer weiss, ob der Satz getippt wurde. Der Tagesrest
            # wird erst gelesen, wenn die Schleife ihn braucht.
            "eingabe_herkunft": eingabe_herkunft,
            "desktop_tagesrest": _desktop_tagesrest,
            # Womit die Desktop-Aufgabe faehrt: nur von der Leitstelle, sonst gilt der Schalter.
            "desktop_ausfuehrer": desktop_ausfuehrer,
        }
        if isinstance(openfang_handoff_bundle, dict):
            for key in (
                "channel_intent",
                "brain_plan",
                "space_execution_contracts",
                "lifecycle",
                "handoff",
            ):
                if key in openfang_handoff_bundle:
                    plan_ctx[key] = openfang_handoff_bundle[key]

        executed: Dict[str, HopResult] = {}
        state: Dict[str, Any] = dict(start_state or {})
        replan_count = 0

        all_hops_by_id: Dict[str, HopSpec] = {h.step_id: h for h in plan.hops}

        try:
            # Iterate until everyone is executed or we hit a dead-end.
            while len(executed) < len(all_hops_by_id):
                ready = [
                    h for h in all_hops_by_id.values()
                    if h.step_id not in executed
                    and all(d in executed for d in h.depends_on)
                ]
                if not ready:
                    # Either all blocked due to upstream failure, or weird state.
                    break

                # Skip steps whose dependencies failed AND on_fail says abort
                still_ready: List[HopSpec] = []
                for h in ready:
                    failed_deps = [d for d in h.depends_on if not executed[d].ok]
                    if failed_deps:
                        dependency_pending = any(executed[d].pending for d in failed_deps)
                        # Mark skipped — record a synthetic result
                        skipped = HopResult(
                            step_id=h.step_id,
                            ok=False,
                            error=f"dependency failed: {failed_deps}",
                            capability=h.capability,
                            target=h.execution_target,
                            contract_pass=(None if dependency_pending else False),
                            reward=(0.0 if dependency_pending else -1.0),
                        )
                        executed[h.step_id] = skipped
                        with self._lock:
                            self.stats["hops_failed"] += 1
                        self._publish("hop_completed", _hop_event(h, skipped))
                    else:
                        still_ready.append(h)

                # Phase 6.15.1 — expand repeat-hops into sub-hops at runtime.
                # We do this lazily so `repeat.items_from` can read state
                # produced by earlier hops in the same plan.
                expanded: List[HopSpec] = []
                for h in still_ready:
                    if not getattr(h, "repeat", None):
                        expanded.append(h)
                        continue
                    children, parent_summary = self._expand_repeat_hop(h, state, executed)
                    if not children:
                        # No items → mark parent as a no-op success and move on
                        executed[h.step_id] = parent_summary
                        with self._lock:
                            self.stats["hops_executed"] += 1
                            self.stats["hops_ok"] += 1
                        self._publish("hop_completed", _hop_event(h, parent_summary))
                        continue
                    # Add children to the master dict so future iterations see them
                    for c in children:
                        all_hops_by_id[c.step_id] = c
                    # Parent is replaced by aggregator — record it now so
                    # the loop doesn't reprocess
                    executed[h.step_id] = HopResult(
                        step_id=h.step_id,
                        ok=True,
                        result={"expanded_into": [c.step_id for c in children],
                                "child_count": len(children)},
                        capability=h.capability,
                        target=h.execution_target,
                        rendered_arg=h.arg_template,
                        elapsed_s=0.0,
                    )
                    with self._lock:
                        self.stats["hops_executed"] += 1
                        self.stats["hops_ok"] += 1
                    self._publish("hop_completed", _hop_event(h, executed[h.step_id]))
                    expanded.extend(children)
                still_ready = expanded

                if not still_ready:
                    continue

                # Baustein B — pre-execution contract gate. A hop with a
                # `start_when` contract is only allowed to run once its
                # conditions hold against executed-state. Fail-open: no-op unless
                # CONTRACT_ENFORCEMENT_ENABLED. Blocked hops become an explicit
                # failed result (never a silent hang).
                try:
                    from core.contract_gate import (
                        check_start_when, CONTRACT_ENFORCEMENT_ENABLED,
                    )
                    if CONTRACT_ENFORCEMENT_ENABLED:
                        allowed_ready = []
                        for h in still_ready:
                            dec = check_start_when(h, executed)
                            if dec.allowed:
                                allowed_ready.append(h)
                            else:
                                blocked = HopResult(
                                    step_id=h.step_id, ok=False,
                                    error=f"contract blocked: {dec.reason}",
                                    capability=h.capability,
                                    target=h.execution_target,
                                    contract_pass=False, reward=-1.0,
                                )
                                executed[h.step_id] = blocked
                                with self._lock:
                                    self.stats["hops_executed"] += 1
                                    self.stats.setdefault("contract_blocks", 0)
                                    self.stats["contract_blocks"] += 1
                                self._publish("hop_completed", _hop_event(h, blocked))
                        still_ready = allowed_ready
                        if not still_ready:
                            continue
                except Exception as _ce:
                    logger.debug(f"[plan-executor] contract gate skipped: {_ce}")

                # K1 (Auftragsweg): hoechstens EIN openfang:-Hop je Batch; weitere
                # openfang:-Hops warten und laufen in der naechsten Runde.
                if _auftragsweg(plan_ctx):
                    _of_gesehen = False
                    _batch = []
                    for h in still_ready:
                        if self._ist_openfang_hop(h):
                            if _of_gesehen:
                                continue
                            _of_gesehen = True
                        _batch.append(h)
                    still_ready = _batch

                # Run ready batch in parallel
                with ThreadPoolExecutor(max_workers=_MAX_PARALLEL) as pool:
                    futures: Dict[Future, HopSpec] = {
                        pool.submit(self._exec_hop, h, state, plan_ctx): h
                        for h in still_ready
                    }
                    self._publish_started(still_ready, state)
                    for f in as_completed(futures):
                        h = futures[f]
                        try:
                            hr: HopResult = f.result()
                        except Exception as e:
                            hr = HopResult(
                                step_id=h.step_id, ok=False,
                                error=f"executor crash: {type(e).__name__}: {e}",
                                capability=h.capability, target=h.execution_target,
                                contract_pass=False, reward=-1.0,
                            )
                        executed[h.step_id] = hr
                        with self._lock:
                            self.stats["hops_executed"] += 1
                            if hr.ok:
                                self.stats["hops_ok"] += 1
                            else:
                                self.stats["hops_failed"] += 1
                        if hr.ok and h.output_var:
                            state[h.output_var] = hr.result
                            # Phase 11.H — for repeat-block sub-hops (output_var
                            # like "ideas_0", "ideas_1", ...), also aggregate
                            # all results into a list under the parent's name
                            # ("ideas") so subsequent hops can use
                            # `repeat: { items_from: state.ideas }`.
                            try:
                                ov = h.output_var
                                # Detect "<base>_<int>" pattern
                                if "_" in ov and ov.rsplit("_", 1)[-1].isdigit():
                                    base = ov.rsplit("_", 1)[0]
                                    # Find ALL siblings, sort by index, build list
                                    sibling_keys = sorted(
                                        (k for k in state.keys()
                                         if k.startswith(base + "_")
                                         and k.rsplit("_", 1)[-1].isdigit()),
                                        key=lambda x: int(x.rsplit("_", 1)[-1]),
                                    )
                                    aggregated = []
                                    for k in sibling_keys:
                                        v = state[k]
                                        # Try to extract idea_id / bubble_id
                                        # from result-string or dict; otherwise
                                        # store raw result.
                                        if isinstance(v, str):
                                            import re as _re
                                            # Phase 11.H: prefer id= extraction for things like
                                            # bubble_create("Created bubble 'X' (id=abc)").
                                            m = _re.search(r"id=([^\s)]+)", v)
                                            if m:
                                                aggregated.append(m.group(1))
                                            else:
                                                # Phase 11.N: idea_add returns
                                                # "Added 'Idea N: title'" — extract the
                                                # quoted title so downstream format-hops
                                                # can address it by name (fuzzy match).
                                                tm = _re.search(
                                                    r"(?:Added|Created|Updated)\s+['\"]([^'\"]+)['\"]",
                                                    v,
                                                )
                                                aggregated.append(tm.group(1) if tm else v)
                                        elif isinstance(v, dict):
                                            aggregated.append(
                                                v.get("idea_id")
                                                or v.get("id")
                                                or v.get("bubble_id")
                                                or v.get("result")
                                                or v
                                            )
                                        else:
                                            aggregated.append(v)
                                    state[base] = aggregated
                            except Exception as _agg_err:
                                logger.debug(
                                    f"[plan-executor] sub-hop aggregation failed: {_agg_err}"
                                )
                        self._publish("hop_completed", _hop_event(h, hr))
                        self._tappend(plan, "execution",
                                     f"hop:{getattr(h,'capability','?')}",
                                     ("ok" if getattr(hr, "ok", False) else "fail")
                                     + f" ({getattr(h,'execution_target',None) or getattr(h,'capability','?')})")

                        # Replan trigger
                        if (
                            not hr.ok
                            and not hr.pending
                            and h.on_fail == ON_FAIL_REPLAN
                            and replanner is not None
                            and replan_count < _MAX_REPLANS
                        ):
                            replan_count += 1
                            with self._lock:
                                self.stats["replans_triggered"] += 1
                            new_plan = replanner(plan, hr)
                            if new_plan is not None:
                                # A replanned hop is a distinct runtime intent.
                                # Keep the plan identity but rotate its revision
                                # before any new hop can derive an invocation id.
                                plan.plan_revision += 1
                                new_plan.plan_revision = plan.plan_revision
                                plan_ctx["plan_revision"] = plan.plan_revision
                                # Merge: keep already-executed hops, replace remaining
                                done_ids = set(executed.keys())
                                fresh = [hs for hs in new_plan.hops if hs.step_id not in done_ids]
                                for hs in fresh:
                                    all_hops_by_id[hs.step_id] = hs
                                self._publish("plan_replanned", {
                                    "plan_id": plan.plan_id,
                                    "new_hops": [h.step_id for h in fresh],
                                    "trigger_step": h.step_id,
                                })

                # K1: Auftrag offen -> keine weiteren Hops einplanen.
                if _auftragsweg(plan_ctx) and any(
                        hr.pending and isinstance(hr.result, dict)
                        and hr.result.get("auftrag_id")
                        for hr in executed.values()):
                    break

            elapsed = time.time() - t0
            with self._lock:
                self.stats["total_elapsed_s"] += elapsed
            ok = all(hr.ok for hr in executed.values())
            # Kein Erfolg ohne Ergebnis (Rundgang 23.11.2026: "keine lesbare Antwort" mit ✓):
            # ein Schritt, dessen Ziel nichts Verwertbares geantwortet hat, ist kein Erfolg.
            if ok:
                try:
                    from core.verstehen import ohne_antwort
                    ok = not any(ohne_antwort(hr.result) for hr in executed.values()
                                 if hr.ok and not hr.pending)
                except Exception:  # noqa: BLE001
                    pass
            result = {
                "ok": ok,
                "plan": plan.to_dict(),
                "executed": {sid: asdict(hr) for sid, hr in executed.items()},
                "state": _safe_state_snapshot(state),
                "elapsed_s": round(elapsed, 2),
                "replans": replan_count,
                "decision_context": decision_context,
            }
            pending_hop = next((hr for hr in executed.values() if hr.pending), None)
            if pending_hop is not None:
                result.update({
                    "ok": False,
                    "pending": True,
                    "authority_status": pending_hop.authority_status,
                    "invocation_id": pending_hop.invocation_id,
                })
            self._publish("plan_completed", _abschluss_ereignis(plan.plan_id, ok, result, executed,
                                                                _ziel_des_plans(plan, ok, executed)))
            self._tappend(plan, "execution", "plan-executor",
                         f"completed ok={ok} in {result['elapsed_s']}s")

            # Pending approval is neither a failed execution nor a terminal
            # learning outcome.  Stop before graph/recall/self-prior updates;
            # the finally block also suppresses recorder/sequence ingestion.
            if pending_hop is not None:
                self._auftrag_plan_rest_speichern(
                    plan, pending_hop, executed, state, plan_ctx)
                # Baustufe B: die Uebergabe an den Bereich im Graph festhalten. Hier kehrt der
                # Ausfuehrer zurueck, bevor Plan und Schritte geschrieben werden; ohne diesen
                # Aufruf stand von einem angenommenen Auftrag nichts im Graph.
                self._uebergaben_melden(plan, executed)
                return result

            # Graph, Gedaechtnis und Selbsteinschaetzung als EIN Stueck Arbeit. Jeder Eintrag
            # braucht einen Vektor; die Antwort wartet hoechstens PLAN_NACHLAUF_ZEIT_S darauf.
            # Geschrieben wird immer - bei einem langsamen Dienst nur spaeter, im Hintergrund.
            def _nachbereiten() -> None:
                # Phase 8.B — sync to Neo4j decision graph
                dg = getattr(self, "_decision_graph", None)
                if dg is not None and dg.is_connected():
                    try:
                        dg.upsert_plan(
                            plan_id=plan.plan_id,
                            intent=plan.intent,
                            ok=ok,
                            hop_count=len(executed),
                            reward_score=0.0,
                        )
                        for sid, hr in executed.items():
                            dg.upsert_hop(
                                plan_id=plan.plan_id,
                                step_id=sid,
                                capability=hr.capability or "",
                                target=hr.target or "",
                                ok=bool(hr.ok),
                                elapsed_s=float(hr.elapsed_s or 0.0),
                            )
                            # Phase 9.0.2 — persist captured MCP tool-calls
                            if hr.tool_calls:
                                hop_node_id = f"{plan.plan_id}:{sid}"
                                # Phase 9.0.4 — annotate risk + approval status
                                try:
                                    from .approval_gate import annotate_tool_calls
                                    annotate_tool_calls(hr.tool_calls)
                                except Exception as e:
                                    logger.debug(f"[plan-executor] risk-annotate failed: {e}")
                                try:
                                    dg.upsert_tool_calls(hop_node_id, hr.tool_calls)
                                except Exception as e:
                                    logger.debug(f"[plan-executor] tool-calls upsert failed: {e}")
                    except Exception as e:
                        logger.debug(f"[plan-executor] decision-graph sync failed: {e}")

                # ── Phase 10 — persist decision_record + update self-prior ───
                # Best-effort. Decisions go to brain-decisions for recall, and
                # each capability used updates the self-model belief.
                try:
                    from . import decision_recall, decision_self_prior
                    hop_results_list = list(executed.values())
                    outcome = "success" if ok else (
                        "partial" if any(hr.ok for hr in hop_results_list) else "failure"
                    )
                    if self.kg is not None:
                        decision_recall.record(
                            plan_id=plan.plan_id,
                            intent=plan.intent or "",
                            plan=plan,
                            hop_results=hop_results_list,
                            outcome=outcome,
                            reward=None,  # explicit reward arrives later via /api/decisions/reward
                            kg=self.kg,
                            duration_ms=int(elapsed * 1000),
                        )
                        # Update self-model: one trait per capability used,
                        # taught only by verified outcomes (Brain T1).
                        for cap, success in _self_prior_beobachtungen(plan, hop_results_list):
                            decision_self_prior.update(
                                intent_text=plan.intent or "",
                                capability=cap,
                                success=success,
                                reward=None,
                                plan_id=plan.plan_id,
                                kg=self.kg,
                            )
                except Exception as e:
                    logger.debug(f"[plan-executor] phase-10 persist failed: {e}")

            try:
                from . import frist as _frist
                _frist.mit_frist(_nachbereiten, _frist.sekunden("PLAN_NACHLAUF_ZEIT_S", 2.0),
                                 name="plan_nachlauf", immer=True)
            except Exception as e:  # noqa: BLE001
                logger.debug(f"[plan-executor] nachlauf failed: {e}")

            # Phase 7.5 — push meaningful event to ContinuousThinkingEngine
            cte = getattr(self, "_continuous_thinking", None)
            if cte is not None:
                try:
                    cte.record_event("plan_completed", {
                        "plan_id": plan.plan_id,
                        "intent": plan.intent,
                        "ok": ok,
                        "hop_count": len(executed),
                        "elapsed_s": result["elapsed_s"],
                    })
                except Exception:
                    pass
            # Baustein D.2 — plan-level trace stage (finish | plan_aborted).
            try:
                self._exec_log_schritt(
                    plan_id=plan.plan_id, hop_k=None,
                    intent=plan.intent or "",
                    stage=("finish" if ok else "plan_aborted"),
                    source="executor", claimed_ok=ok, verified=None,
                    reason=f"{len(executed)} hops, {result.get('replans', 0)} replans",
                    trace_id=getattr(plan, "trace_id", "") or "",
                )
            except Exception:
                pass
            return result

        finally:
            elapsed_total = time.time() - t0
            snapshot = None
            try:
                snapshot = {
                    "plan_id": plan.plan_id,
                    "ts": time.time(),
                    "intent": plan.intent,
                    "rationale": plan.rationale,
                    "hop_count": len(plan.hops),
                    "hops": [asdict(h) for h in plan.hops],
                    "executed": {sid: asdict(hr) for sid, hr in executed.items()},
                    "state": _safe_state_snapshot(state),
                    "ok": all(hr.ok for hr in executed.values()) if executed else False,
                    "elapsed_s": round(elapsed_total, 2),
                    "replans": replan_count,
                    # E2E-Trace (2026-06-09): trace_id + per-stage events in den
                    # persistenten Snapshot, damit GET /api/trace/{id} die Kette zeigt.
                    "trace_id": getattr(plan, "trace_id", ""),
                    "routed_via": "plan-executor",
                    "stages": list(getattr(plan, "_stages", [])),
                }
                if not any(hr.pending for hr in executed.values()):
                    self.recorder.record(snapshot)
            except Exception as e:
                logger.debug(f"[plan-executor] record failed: {e}")

            # Phase 6.14.4 — also push plan summary into brain-episodic
            # so consolidation + cross-session recall can see plans.
            if snapshot and self._episodic_enabled and not any(
                hr.pending for hr in executed.values()
            ):
                try:
                    from . import frist as _frist
                    _frist.mit_frist(lambda: self._episodic_write(snapshot),
                                     _frist.sekunden("PLAN_NACHLAUF_ZEIT_S", 2.0),
                                     name="plan_episode", immer=True)
                except Exception as e:
                    logger.debug(f"[plan-executor] episodic write failed: {e}")

            # Phase 1 — episodisches Tagebuch: EINE Zeile pro Plan in die
            # geteilte Queue. NICHT direkt ins dual_graph: der HTTP-Prozess
            # (brain-core) hat N uvicorn-Worker und startet den
            # MemoryConsolidator nicht (BRAIN_BACKGROUND_LOOPS=0) — solche
            # Writes sind fluechtig und pro Worker verschieden. Der Drain im
            # Loop-Prozess (core/multihop_diary_drain.py) ist der einzige
            # Schreiber ins dual_graph, das persistiert wird.
            # enqueue_plan wirft nie.
            try:
                from core.multihop_kotlin_adapter import (
                    enqueue_plan, ingest_enabled,
                )
                if executed and not any(hr.pending for hr in executed.values()):
                    _tc = ""
                    if os.environ.get("TASK_CLASS_CLUSTERING", "0") in ("1", "true", "True"):
                        try:
                            from core.task_class_clusterer import TaskClassClusterer
                            _tc = TaskClassClusterer().cluster_id(plan.intent or "")
                        except Exception:
                            _tc = ""
                    _queued = enqueue_plan(
                        plan, executed,
                        trace_id=getattr(plan, "trace_id", "") or "",
                        task_class_id=_tc,
                    )
                    # A False here is only a FAILURE if we actually expected a
                    # write: `executed` is non-empty (checked above) and the
                    # ingest flag is on. A False from a flag-off ingest is a
                    # deliberate no-op, not a lost episode — do not count it.
                    if _queued:
                        with self._lock:
                            self.stats["diary_enqueued"] += 1
                    elif ingest_enabled():
                        with self._lock:
                            self.stats["diary_enqueue_failures"] += 1
                            _fails = self.stats["diary_enqueue_failures"]
                        # Loud on the FIRST failure (a broken queue = every
                        # future episode is lost, that must not hide in debug
                        # logs), then only every 50th — a persistent failure
                        # should be visible, not a log bomb.
                        if _fails == 1 or _fails % _DIARY_FAIL_LOG_EVERY == 0:
                            logger.warning(
                                "[plan-executor] diary enqueue FAILED for plan "
                                "%s — the episode is lost (the queue is the only "
                                "path to persistent memory). Running failures: %d",
                                plan.plan_id, _fails,
                            )
            except Exception as e:
                logger.debug(f"[plan-executor] diary enqueue skipped: {e}")

            # Phase 11.U.A — drop from active-plans dict, then resume
            # discourse only if this was the LAST plan running.
            is_last_plan = False
            with self._active_plans_lock:
                self._active_plans.pop(plan.plan_id, None)
                is_last_plan = len(self._active_plans) == 0
                # Update back-compat shims to point at remaining plan or None
                if self._active_plans:
                    pid, info = min(
                        self._active_plans.items(),
                        key=lambda kv: kv[1]["started_at"],
                    )
                    self._active_plan_id = pid
                    self._active_plan_started_at = info["started_at"]
                else:
                    self._active_plan_id = None
                    self._active_plan_started_at = None

            try:
                if de is not None and is_last_plan:
                    de.resume()
            except Exception:
                pass
            self._lauf.ids = None

            try:
                self._exec_semaphore.release()
            except Exception:
                pass

    def stats_dict(self) -> Dict[str, Any]:
        s = dict(self.stats)
        if s["plans_executed"] > 0:
            s["avg_hops_per_plan"] = round(
                s["hops_executed"] / s["plans_executed"], 2,
            )
            s["avg_elapsed_s"] = round(
                s["total_elapsed_s"] / s["plans_executed"], 2,
            )
        return s

    # ── Internals ──────────────────────────────────────────────

    def _exec_hop(
        self, hop: HopSpec, state: Dict[str, Any],
        plan_ctx: Optional[Dict[str, Any]] = None,
    ) -> HopResult:
        """Fuehrt den Schritt aus (_exec_hop_kern) und laesst danach den
        Schritt-Waechter jede Rueckgabe sehen, auch die fruehen. Das HopResult
        geht unveraendert zurueck; eine Ausnahme des Kerns geht unveraendert
        nach oben, ohne Waechter-Aufruf."""
        hr = self._exec_hop_kern(hop, state, plan_ctx)
        self._schritt_waechter_beurteile(hop, hr, plan_ctx)
        return hr

    def _schritt_waechter_beurteile(
        self, hop: HopSpec, hr: HopResult,
        plan_ctx: Optional[Dict[str, Any]],
    ) -> None:
        """Schritt-Waechter (Schatten): beurteilt den fertigen Schritt und
        schreibt eine Zeile in die Schatten-Datei. Nur beobachten: liest alles
        aus `hr` und veraendert es nicht. Nicht beurteilt werden Testlaeufe
        (decision_outcome.is_test_run) und pending-Ergebnisse (Schritt noch
        nicht fertig). Auffaellige step_id je Plan stehen in
        plan_ctx["_waechter_auffaellig"]; der Vorgaenger-Bezug laeuft nur ueber
        hop.depends_on. Ohne plan_ctx gilt kein Vorgaenger als auffaellig und
        plan_id ist leer. dauer_s ist die Zeit des Urteils, nicht die des
        Schritts. Kein Fehler hier darf die Ausfuehrung beruehren."""
        try:
            _waechter = getattr(self, "_schritt_waechter", None)
            if _waechter is None or hr.pending:
                return
            pc = plan_ctx if isinstance(plan_ctx, dict) else {}
            from .decision_outcome import is_test_run
            if is_test_run(pc.get("plan_intent", "") or "", pc.get("trace_id", "") or ""):
                return
            from .schritt_waechter import beurteile
            with self._lock:
                _auffaellig = pc.setdefault("_waechter_auffaellig", set())
                _vorgaenger = any(d in _auffaellig for d in hop.depends_on)
            _tw = time.perf_counter()
            _urteil = beurteile(
                ok=hr.ok, ergebnis=hr.result, fehler=hr.error,
                parameter=hr.rendered_arg, vorgaenger_auffaellig=_vorgaenger,
                frage=None,
            )
            _dauer = time.perf_counter() - _tw
            if _urteil.auffaellig is True:
                with self._lock:
                    _auffaellig.add(hr.step_id)
            _waechter.schreibe(
                plan_id=pc.get("plan_id", "") or "",
                step_id=hr.step_id, capability=hr.capability,
                urteil=_urteil, dauer_s=_dauer,
            )
        except Exception as exc:
            # never let the Schritt-Waechter break execution
            self._schritt_waechter_warne("Beurteilung", exc)

    def _schritt_waechter_warne(self, wo: str, exc: BaseException) -> None:
        """Einmal je Instanz warnen, danach still. Wirft nie."""
        try:
            if getattr(self, "_schritt_waechter_gewarnt", False):
                return
            self._schritt_waechter_gewarnt = True
            logger.warning("Schritt-Waechter (%s) ausgefallen: %s: %s",
                           wo, type(exc).__name__, exc)
        except Exception:
            pass

    def _exec_hop_kern(
        self, hop: HopSpec, state: Dict[str, Any],
        plan_ctx: Optional[Dict[str, Any]] = None,
    ) -> HopResult:
        """Resolve template, build executor, call, validate, capture KG hits.

        Phase 11.U.A — `plan_ctx` carries the per-plan info (decision_context,
        intent, rationale, plan_id) that used to live as instance attrs. Passing
        it explicitly makes multi-plan execution race-free.
        """
        plan_ctx = plan_ctx or {}
        t0 = time.time()
        # Custom Spaces (core/custom_spaces.py) haben ihren eigenen, kurzen Weg: kein Agent, kein
        # Umschlag, kein Vektor, kein Validator. Ohne Zusatzdatei ist das immer None.
        _custom = self._custom_schritt(hop, plan_ctx, t0)
        if _custom is not None:
            return _custom
        _ideen_rueckweg: Optional[Dict[str, Any]] = None  # Rueckweg eines Ideen-Modellauftrags
        _mirofish_exe: Any = None  # Bewertung durch MiroFish (core/ideen_bewertung_mirofish)
        repeat_ctx = getattr(hop, "_repeat_ctx", None)
        rendered_arg = _render_template(hop.arg_template, state, repeat_ctx=repeat_ctx)

        # KG-hit capture (cheap — top-3 semantic hits for the hop description)
        # Nur fuer die Anzeige, braucht aber einen Vektor: hoechstens PLAN_KG_TREFFER_ZEIT_S.
        try:
            from . import frist as _frist
            kg_hits, _ = _frist.mit_frist(
                lambda: self._capture_kg_hits(hop, rendered_arg),
                _frist.sekunden("PLAN_KG_TREFFER_ZEIT_S", 1.0), vorgabe=[], name="plan_kg_treffer")
            kg_hits = kg_hits if isinstance(kg_hits, list) else []
        except Exception:  # noqa: BLE001
            kg_hits = []

        # Resolve target — prefer explicit, else look up via capability_router
        target = hop.execution_target
        # Riegel (core/plan_ziele): Ein Ziel, das der Plan selbst nennt, gilt nur fuer Zielarten
        # ohne freie Angaben oder wenn es genau das Ziel der Faehigkeit im Verzeichnis ist. Sonst
        # wird kein Ausfuehrer gebaut; die Antwort nennt das Ziel nicht. Kein Schalter oeffnet ihn.
        # Dasselbe gilt fuer eine Pruefregel (validator), die der Plan selbst nennt: ``agent:`` oder
        # ``truth:`` mit eigener Abfrage gelten nur aus dem Verzeichnis.
        if target or hop.validator:
            from .plan_ziele import (NUR_VERZEICHNIS, PRUEFREGEL_NUR_VERZEICHNIS,
                                     pruefregel_aus_plan_erlaubt, ziel_aus_plan_erlaubt)
            im_verzeichnis: Dict[str, Any] = {}
            if hop.capability and self.capability_router is not None:
                try:
                    im_verzeichnis = self.capability_router.get_capability(hop.capability) or {}
                    if not isinstance(im_verzeichnis, dict):
                        im_verzeichnis = {}
                except Exception:  # noqa: BLE001 - ein kaputtes Verzeichnis oeffnet nichts
                    im_verzeichnis = {}
            abgelehnt = None
            if target and not ziel_aus_plan_erlaubt(target, im_verzeichnis.get("execution_target")):
                abgelehnt = NUR_VERZEICHNIS
            elif not pruefregel_aus_plan_erlaubt(hop.validator, im_verzeichnis.get("validator")):
                abgelehnt = PRUEFREGEL_NUR_VERZEICHNIS
            if abgelehnt:
                return HopResult(
                    step_id=hop.step_id, ok=False, error=abgelehnt,
                    capability=hop.capability, target=None,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )
        if not target and hop.capability and self.capability_router is not None:
            try:
                detail = self.capability_router.get_capability(hop.capability)
                if detail:
                    target = detail.get("execution_target")
                    if not hop.arg_kwarg:
                        hop.arg_kwarg = detail.get("arg_kwarg")
                    if not hop.validator and detail.get("validator"):
                        hop.validator = detail.get("validator")
            except Exception as e:
                # Phase 1 — hard failure: gate False (see contract_pass_from)
                return HopResult(
                    step_id=hop.step_id, ok=False,
                    error=f"capability lookup: {type(e).__name__}: {e}",
                    capability=hop.capability, target=None,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )

        # Canonical n8n events are declared in config/space_agent_registry.yml.
        # Resolve them without duplicating the registry's MCP tool names.
        if not target and hop.capability:
            try:
                from .capability_targets import resolve_registry_execution_target
                target = resolve_registry_execution_target(hop.capability)
            except Exception as e:
                if str(hop.capability).startswith("n8n."):
                    return HopResult(
                        step_id=hop.step_id, ok=False,
                        error=f"n8n registry lookup: {type(e).__name__}: {e}",
                        capability=hop.capability, target=None,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=-1.0,
                    )

        # Ein custom:-Ziel, das erst hier entsteht (aus dem Register der Faehigkeiten oder aus dem
        # Verzeichnis), ist nie der feste Weg: _custom_schritt oben haette den Schritt erkannt. Dasselbe
        # gilt fuer ein Ziel auf Agent (openfang:space-*) oder Werkzeug (mcp_custom_*) eines Custom Space.
        if isinstance(target, str) and (target.split(":", 1)[0].strip().lower() == "custom"
                                        or _nennt_custom_agent_oder_werkzeug(target)):
            from . import custom_spaces as _cs_spaet
            return HopResult(
                step_id=hop.step_id, ok=False, error=_cs_spaet.NUR_FESTER_WEG,
                capability=hop.capability, target=target,
                rendered_arg=None, kg_hits=kg_hits, elapsed_s=time.time() - t0,
                contract_pass=False, reward=-1.0,
            )

        single_plan_attempt = False
        strict_mcp_arguments = None
        strict_event_id = "idea.connect"

        # A canonical Space event routes through its assigned OpenFang agent.
        # Agent YAMLs remain metadata, while config/space_agent_registry.yml is
        # the authority. A missing/down agent must fail in OpenFangExecutor;
        # it must never re-enable the older direct execution target.
        try:
            from .agent_yaml_registry import get_registry
            from . import intent_envelope as _envelope_mod
            from .capability_targets import canonical_space_event_id
            event_id = canonical_space_event_id(hop.capability or "")
            desktop_route = None
            if hop.capability in ("desktop_skill", "browser_automation"):
                from .desktop_orchestration import DesktopOrchestration
                desktop_route = DesktopOrchestration.from_repository().resolve_capability(
                    hop.capability or "", plan_ctx.get("plan_intent", "") or hop.description
                )
                event_id = desktop_route.event_id
                confirmed = event_id in plan_ctx.get("confirmed_events", set())
                from .desktop_freigabe import bestaetigung_noetig
                if bestaetigung_noetig(desktop_route.requires_confirmation, confirmed,
                                       plan_ctx.get("eingabe_herkunft"),
                                       kanal=plan_ctx.get("antwortkanal")):
                    return HopResult(
                        step_id=hop.step_id,
                        ok=False,
                        error=f"confirmation required for mutating desktop event '{event_id}'",
                        capability=hop.capability,
                        target=target,
                        rendered_arg=rendered_arg,
                        kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False,
                        reward=-1.0,
                    )
            # Resolve deterministic MCP metadata after all capability-to-event
            # mapping (including the desktop route) has completed.  A declared
            # MCP target is canonical and must replace every legacy target.
            canonical_agent = _canonical_space_event_agent(event_id)
            deterministic_target = None
            if event_id == "idea.connect" and not canonical_agent:
                return HopResult(
                    step_id=hop.step_id, ok=False,
                    error="canonical idea.connect MCP routing: registry agent unavailable",
                    capability=hop.capability, target=target,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )
            if canonical_agent:
                try:
                    from .capability_targets import resolve_canonical_execution_target
                    _, deterministic_target = resolve_canonical_execution_target(event_id)
                except Exception as e:
                    return HopResult(
                        step_id=hop.step_id, ok=False,
                        error=f"canonical deterministic MCP routing: {type(e).__name__}: {e}",
                        capability=hop.capability, target=target,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=-1.0,
                    )
            if deterministic_target:
                expected_target_prefix = f"mcp:{canonical_agent}:"
                if not deterministic_target.startswith(expected_target_prefix):
                    return HopResult(
                        step_id=hop.step_id, ok=False,
                        error=(
                            "canonical deterministic MCP routing: agent scope drift "
                            f"for '{event_id}'"
                        ),
                        capability=hop.capability, target=target,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=-1.0,
                    )
                target = deterministic_target
            _nur_rueckweg = _nur_ueber_rueckweg(event_id, rendered_arg, target,
                                                getattr(hop, "execution_target", None))
            if _nur_rueckweg:
                # Stufe 1: einen Bewertungslauf speichert nur der Rueckweg nach "Bewerte diese Bubble",
                # ein To-do "durch agent" hakt nur der Rueckweg nach "Ja, erledigen" ab
                # (core/ideen_bewertung, direkt ueber McpExecutor). Ein Plan-Schritt koennte sonst
                # einen erfundenen Score ueber die Befoerdern-Schwelle schreiben.
                return HopResult(
                    step_id=hop.step_id, ok=False, error=_nur_rueckweg,
                    capability=hop.capability, target=target,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )
            from .recherche_bubble import NUR_GEHIRN as _RECHERCHE_NUR_GEHIRN, ist_recherche_ziel
            if (event_id in _RECHERCHE_NUR_GEHIRN or ist_recherche_ziel(target)
                    or ist_recherche_ziel(getattr(hop, "execution_target", None))):
                # Recherche zu einer Bubble kostet Web-Zugriffe und einen Agentenlauf: nur ueber
                # Vorschau und "Ja, recherchieren" im Gehirn (core/recherche_bubble), nie per Plan.
                return HopResult(
                    step_id=hop.step_id, ok=False,
                    error="recherche: nur über die Rückfrage im Gehirn, nie per Plan",
                    capability=hop.capability, target=target,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )
            from .idea_connect_contract import is_idea_connect_mcp_target
            if is_idea_connect_mcp_target(target) and event_id != "idea.connect":
                return HopResult(
                    step_id=hop.step_id, ok=False,
                    error="canonical Ideas MCP target is bound to idea.connect",
                    capability=hop.capability, target=target,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )
            if event_id == "idea.connect":
                from .idea_connect_contract import (
                    canonical_idea_connect_arguments,
                    canonical_idea_connect_validator_config,
                )
                strict_mcp_arguments, clarification = canonical_idea_connect_arguments(rendered_arg)
                if strict_mcp_arguments is None:
                    return HopResult(
                        step_id=hop.step_id, ok=False,
                        error=clarification,
                        capability=hop.capability, target=target,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=-1.0,
                    )
                rendered_arg = strict_mcp_arguments
                hop.arg_kwarg = None
                if self.validator is None:
                    return HopResult(
                        step_id=hop.step_id, ok=False,
                        error="canonical idea.connect validator unavailable",
                        capability=hop.capability, target=target,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=-1.0,
                    )
                hop.validator = canonical_idea_connect_validator_config()
            from .ideen_fest_contract import (
                EINMAL_EREIGNISSE as _IDEEN_EINMAL, feste_argumente,
                ist_fester_aufruf, validator_config as _ideen_validator_config,
            )
            if ist_fester_aufruf(event_id, deterministic_target):
                # Feste Aufrufe des Ideen-Space: nur ueber den Ideen-Server, nur mit
                # Kennungen, und (ausser beim Lesen) nur mit Nachpruefung am Zustand.
                # Gilt genau dann, wenn das Verzeichnis das Ereignis auf das Werkzeug
                # des Vertrags bindet; sonst bleibt der bisherige Weg.
                def _ideen_fehler(meldung: str) -> HopResult:
                    return HopResult(
                        step_id=hop.step_id, ok=False, error=meldung,
                        capability=hop.capability, target=target,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=-1.0,
                    )
                from . import loesch_bestaetigung as _lb
                if event_id in _lb.EREIGNISSE:
                    # Loeschen nur mit dem Schluessel aus "Ja, loeschen", genau einmal und nur fuer
                    # die Kennung der Rueckfrage; der Schluessel geht nicht an das Werkzeug.
                    _lb_arg = rendered_arg
                    if isinstance(_lb_arg, str):
                        try:
                            _lb_arg = json.loads(_lb_arg)
                        except ValueError:
                            _lb_arg = None
                    if not isinstance(_lb_arg, dict):
                        return _ideen_fehler(_lb.OHNE_SCHLUESSEL)
                    _lb_arg = dict(_lb_arg)
                    if not _lb.einloesen(_lb_arg.pop("bestaetigung", None), event_id, _lb_arg.get("id")):
                        return _ideen_fehler(_lb.OHNE_SCHLUESSEL)
                    rendered_arg = _lb_arg
                from . import befoerdern_bestaetigung as _bf
                if event_id == _bf.EREIGNIS:
                    # Befoerdern nur mit dem Schluessel aus "Ja" nach der Rueckfrage, genau einmal und
                    # nur fuer die Bubble der Rueckfrage; der Schluessel geht nicht an das Werkzeug.
                    _bf_arg = rendered_arg
                    if isinstance(_bf_arg, str):
                        try:
                            _bf_arg = json.loads(_bf_arg)
                        except ValueError:
                            _bf_arg = None
                    if not isinstance(_bf_arg, dict):
                        return _ideen_fehler(_bf.OHNE_SCHLUESSEL)
                    _bf_arg = dict(_bf_arg)
                    if not _bf.einloesen(_bf_arg.pop("bestaetigung", None), _bf_arg.get("bubble_id")):
                        return _ideen_fehler(_bf.OHNE_SCHLUESSEL)
                    rendered_arg = _bf_arg
                from . import prototyp_bestellung as _pb
                if event_id == _pb.EREIGNIS:
                    # Bestellen nur getippt und nur mit dem Schluessel des festen Satzes, genau einmal und
                    # nur fuer seine Bubble; der Schluessel geht nicht an das Werkzeug.
                    if plan_ctx.get("eingabe_herkunft") != "getippt":
                        return _ideen_fehler(_pb.NUR_GETIPPT)
                    _pb_arg = rendered_arg
                    if isinstance(_pb_arg, str):
                        try:
                            _pb_arg = json.loads(_pb_arg)
                        except ValueError:
                            _pb_arg = None
                    if not isinstance(_pb_arg, dict):
                        return _ideen_fehler(_pb.NUR_GETIPPT)
                    _pb_arg = dict(_pb_arg)
                    if not _pb.einloesen(_pb_arg.pop("bestaetigung", None), _pb_arg.get("bubble_id")):
                        return _ideen_fehler(_pb.NUR_GETIPPT)
                    rendered_arg = _pb_arg
                strict_mcp_arguments, clarification = feste_argumente(event_id, rendered_arg)
                if strict_mcp_arguments is None:
                    return _ideen_fehler(clarification)
                rendered_arg = strict_mcp_arguments
                hop.arg_kwarg = None
                hop.validator = _ideen_validator_config(event_id)
                if hop.validator is not None and self.validator is None:
                    return _ideen_fehler(f"canonical {event_id} validator unavailable")
                strict_event_id = event_id
                if event_id in _IDEEN_EINMAL:
                    single_plan_attempt = True
            if event_id == "bubble.create" and not deterministic_target:
                return HopResult(
                    step_id=hop.step_id, ok=False,
                    error=(
                        "canonical deterministic MCP routing: "
                        "missing MCP execution metadata for bubble.create"
                    ),
                    capability=hop.capability, target=target,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )
            if event_id in _EINMAL_EREIGNISSE:
                # A failed MCP response can follow an already-applied mutation.
                # Never replay deterministic bubble.create at the Plan layer.
                single_plan_attempt = True
            if event_id == "idea.aenderung_zurueck":
                from .aenderung_zurueck_contract import gruppe_aus_plan_argument
                _gruppe = gruppe_aus_plan_argument(
                    rendered_arg, plan_ctx.get("plan_intent", ""))
                if _gruppe is None:
                    return HopResult(
                        step_id=hop.step_id, ok=False,
                        error=("aenderung_zurueck: Die Anfrage nennt mehrere Kennungen; "
                               "es wurde nichts zurueckgenommen"),
                        capability=hop.capability, target=target,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=-1.0,
                    )
                # Ohne genannte Gruppe waehlt das Gehirn das Ziel: nie ein abgelehnter
                # Plan, und eine aeltere Aenderung erst nach Rueckfrage (zurueck_vorsicht).
                from . import zurueck_vorsicht as _vorsicht

                def _abgelehnt(gruppe: str) -> bool:
                    try:
                        snap = self.recorder.get(gruppe)
                    except Exception:  # noqa: BLE001
                        return False
                    return isinstance(snap, dict) and snap.get("ok") is False

                _wahl = _vorsicht.entscheiden(
                    _gruppe, plan_ctx.get("plan_intent", ""), ist_abgelehnt=_abgelehnt)
                if _wahl["aktion"] != "weiter":
                    return HopResult(
                        step_id=hop.step_id, ok=False,
                        error=_vorsicht.FRAGE_MARKE + _wahl["satz"],
                        capability=hop.capability, target=target,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=0.0,
                    )
                rendered_arg = _wahl["gruppe"]
            assigned_agent = None
            try:
                assigned_agent = get_registry().get_event_agent(event_id) if event_id else None
            except Exception as registry_error:
                logger.warning(
                    "[plan-executor] agent YAML registry unavailable for %s: %s",
                    event_id,
                    registry_error,
                )

            # Canonical Space ownership wins over Agent-YAML metadata. This
            # keeps a canonical event fail-closed when the auxiliary YAML
            # registry cannot load.
            if canonical_agent:
                assigned_agent = canonical_agent

            # Minibook targets return a structured, redacted truth envelope from
            # the external service. Re-routing them through an LLM agent would
            # discard that contract and could turn prose into apparent success.
            preserve_structured_target = event_id.startswith("minibook.")
            authoritative_target = isinstance(target, str) and target.startswith(
                ("openfang:", "mcp:", "n8n-mcp:", "coding-engine:")
            )
            from . import ideen_dokument as _dokument_mod
            from . import ideen_rueckweg as _rueckweg_mod
            from . import ideen_bewertung_mirofish as _mirofish_mod
            if (event_id == _mirofish_mod.EREIGNIS
                    and _mirofish_mod.ueber_mirofish(_dokument_mod._argument(rendered_arg))):
                # Bewertung durch MiroFish (26.11.2026, Entscheidung des Betreibers): kein Agentenauftrag;
                # das Gehirn gibt MiroFish die Bubble, der Nachfasser holt das Ergebnis und schreibt es
                # ueber den festen Rueckweg. Kein Ausweichen auf brain-ideas, auch nicht bei einem fest
                # genannten Ziel (der alte Agentenweg fuer idea.bewerten ist stillgelegt).
                _mf_fehler = None
                if not _auftragsweg(plan_ctx):
                    _mf_fehler = _mirofish_mod.AUFTRAGSWEG_AUS
                else:
                    try:
                        _mirofish_exe = _mirofish_mod.executor_bauen(
                            rendered_arg, lesen=_dokument_mod.DatenbankLesen(),
                            trace_id=str(plan_ctx.get("trace_id", "") or ""),
                            plan_id=str(plan_ctx.get("plan_id", "") or ""), hop_id=hop.step_id or "",
                            antwortkanal=plan_ctx.get("antwortkanal"))
                    except _rueckweg_mod.RueckwegFehler as e:
                        _mf_fehler = str(e)
                if _mf_fehler is not None:
                    return HopResult(
                        step_id=hop.step_id, ok=False, error=f"mirofish_bewertung: {_mf_fehler}",
                        capability=hop.capability, target=target,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=-1.0,
                    )
                target = _mirofish_mod.ZIEL
                hop.arg_kwarg = None
                logger.info(f"[plan-executor] {event_id}: Bewertung durch MiroFish")
            elif (assigned_agent and not authoritative_target
                    and (_rueckweg_mod.ist_modell_ereignis(event_id)
                         or _dokument_mod.ist_dokument_ereignis(event_id))):
                # Ideen-Modellauftrag mit Rueckweg: der Agent bekommt die Notiz als Daten und
                # die Antwortform, kein Werkzeug und kein bevorzugtes Werkzeug. Geschrieben
                # wird spaeter im Gehirn (Nachfasser -> ideen_rueckweg), mit Vertrag und
                # Nachpruefung. Ohne Auftragsweg gibt es keinen Rueckweg: dann nicht starten.
                def _rueckweg_fehler(meldung: str) -> HopResult:
                    return HopResult(
                        step_id=hop.step_id, ok=False, error=f"ideen_rueckweg: {meldung}",
                        capability=hop.capability, target=target,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=-1.0,
                    )
                if not _auftragsweg(plan_ctx):
                    return _rueckweg_fehler(
                        "Diese Modellfunktion läuft nur als Auftrag; der Auftragsweg ist hier aus.")
                if event_id == "idea.whitepaper":
                    # Nie direkt: nur mit dem Schluessel aus "Ja, erstellen" (einmal einloesbar).
                    from . import whitepaper_bestaetigung as _wp
                    if not _wp.einloesen(_dokument_mod._argument(rendered_arg).get("bestaetigung")):
                        return _rueckweg_fehler(_wp.OHNE_SCHLUESSEL)
                if event_id == "idea.todo_erledigen":
                    # Nie direkt: nur mit dem Schluessel aus "Ja, erledigen" (einmal einloesbar).
                    from . import todo_bestaetigung as _td
                    if not _td.einloesen(_dokument_mod._argument(rendered_arg).get("bestaetigung")):
                        return _rueckweg_fehler(_td.OHNE_SCHLUESSEL)
                try:
                    if _dokument_mod.ist_dokument_ereignis(event_id):
                        # Zusammenfassung / White Paper: Bubble lesen, Wurzel und Teile planen,
                        # Budget vor dem Start pruefen (core/ideen_dokument).
                        rendered_arg, _ideen_rueckweg = _dokument_mod.auftrag_vorbereiten(
                            event_id, rendered_arg, plan_ctx.get("plan_intent", ""),
                            lesen=_dokument_mod.DatenbankLesen())
                    else:
                        rendered_arg, _ideen_rueckweg = _rueckweg_mod.auftrag_vorbereiten(
                            event_id, rendered_arg, plan_ctx.get("plan_intent", ""),
                            lies_karte=_rueckweg_mod.lies_karte, suche_titel=_rueckweg_mod.suche_titel,
                            lies_nachbarn=_rueckweg_mod.lies_nachbarn)
                except _rueckweg_mod.RueckwegFehler as e:
                    return _rueckweg_fehler(str(e))
                target = f"openfang:{assigned_agent}"
                hop.arg_kwarg = None
                logger.info(f"[plan-executor] {event_id}: Modellauftrag mit Rueckweg via openfang:{assigned_agent}")
            elif (assigned_agent and not authoritative_target
                    and not preserve_structured_target):
                params = {}
                if isinstance(rendered_arg, dict):
                    params = rendered_arg
                elif isinstance(rendered_arg, str):
                    try:
                        params = json.loads(rendered_arg)
                        if not isinstance(params, dict):
                            params = {"value": params}
                    except Exception:
                        params = {"value": rendered_arg}
                dc = plan_ctx.get("decision_context") or {}
                envelope = _envelope_mod.build_envelope(
                    event_id=event_id,
                    params=params,
                    plan_intent=plan_ctx.get("plan_intent", ""),
                    plan_rationale=plan_ctx.get("plan_rationale", ""),
                    plan_id=plan_ctx.get("plan_id", ""),
                    step_id=hop.step_id,
                    preferred_tool=hop.capability or "",
                    decision_context=dc,
                    prev_outputs=state if state else {},
                )
                target = f"openfang:{assigned_agent}"
                rendered_arg = _envelope_mod.envelope_to_message(envelope)
                hop.arg_kwarg = None
                logger.info(
                    f"[plan-executor] canonical route: {event_id} via openfang:{assigned_agent}"
                )
        except Exception as e:
            return HopResult(
                step_id=hop.step_id, ok=False,
                error=f"canonical OpenFang routing: {type(e).__name__}: {e}",
                capability=hop.capability, target=target,
                rendered_arg=rendered_arg, kg_hits=kg_hits,
                elapsed_s=time.time() - t0,
                contract_pass=False, reward=-1.0,
            )

        if not target:
            # L4 — GapSentinel (the REAL multihop NO_TOOL point). A hop whose capability
            # resolves to NO execution_target = the brain has no tool to run it (the
            # planner referenced an unknown/unresolvable capability). This is the multihop
            # analog of the discourse route()->None signal, grounded in execution (not the
            # answer text). Flag-gated (CAPABILITY_GAP_ENABLED); fire-and-forget daemon
            # dispatch to the gap-filer agent (files ONE issue per capability, dedup'd).
            try:
                from core import capability_gap as _gap
                if _gap.ENABLED:
                    import threading
                    _pc = plan_ctx or {}
                    _g = _gap.make_gap(
                        _gap.NO_TOOL,
                        missing_capability=hop.capability or hop.description,
                        intent=hop.description,
                        failure_patterns=[f"no execution target for capability '{hop.capability}'"],
                        evidence=f"trace_id={_pc.get('trace_id', '') or ''}",
                    )
                    threading.Thread(
                        target=_gap.handle, args=(_g,),
                        kwargs=dict(live=False, dispatcher=_gap.default_dispatcher),
                        daemon=True,
                    ).start()
            except Exception:
                pass  # never let L4 break execution
            return HopResult(
                step_id=hop.step_id, ok=False,
                error=f"no execution target for capability '{hop.capability}'",
                capability=hop.capability, target=None,
                rendered_arg=rendered_arg, kg_hits=kg_hits,
                elapsed_s=time.time() - t0,
                contract_pass=False, reward=-1.0,
            )

        # Cognitive OpenFang dispatch is admitted only by the public Shared
        # handoff validator.
        #
        # K1, User-Entscheid 2026-10-09 (B): Mit AGENT_AUFTRAEGE_ENABLED und
        # einer Nutzeranfrage (plan_ctx hat antwortkanal; gesetzt von
        # /api/multihop/execute und brain_chat) stellt das Brain das
        # Handoff-Bundle SELBST aus, wenn der Aufrufer GAR KEINES mitgibt
        # (ein Teil-Bundle bleibt abgewiesen). Der Validator prueft dann nur
        # die Form; approval_ref/cost_ref sind Platzhalter, kein
        # Freigabe-Kanal. Schutz = Liste freigegebener Agenten im Ausfuehrer
        # (config/agent_budget.yaml) + Budget-Waechter. Ohne antwortkanal
        # (autonome Pfade) bleibt alles wie vor K1: OpenFangExecutor, Gate
        # fail-closed, keine Selbstausstellung - bis K4.
        _auftrag_uebergabe: Optional[Dict[str, Any]] = None
        if (isinstance(target, str) and target.startswith("openfang:")
                and _ereignis_von(hop.capability) in _OHNE_AGENTENWEG):
            # Lauf 7: eine Urteilsfrage fiel ueber den Planer auf bubble.evaluate, wurde ein
            # Auftrag an brain-bubbles (78 s, gebucht) und scheiterte am fehlenden Werkzeug.
            # Urteilsfragen laufen als Einschaetzen ueber den Rueckweg (core/ideen_abkuerzung).
            return HopResult(
                step_id=hop.step_id, ok=False,
                error=_OHNE_AGENTENWEG[_ereignis_von(hop.capability)],
                capability=hop.capability, target=target,
                rendered_arg=rendered_arg, kg_hits=kg_hits,
                elapsed_s=time.time() - t0,
                contract_pass=False, reward=-1.0,
            )
        _k1_auftrag = (isinstance(target, str) and target.startswith("openfang:")
                       and _auftragsweg(plan_ctx))
        if isinstance(target, str) and target.startswith("openfang:"):
            try:
                from vibemind_shared.contracts import (
                    validate_brain_openfang_handoff_bundle,
                )

                _ctx = plan_ctx
                if _k1_auftrag and not any(k in plan_ctx for k in _BUNDLE_SCHLUESSEL):
                    # K1: kein Bundle von brain_chat/cortex -> eigenes bauen
                    from core.handoff_bundle import baue_handoff_bundle
                    _space = None
                    try:
                        if self.capability_router is not None and hop.capability:
                            _d = self.capability_router.get_capability(hop.capability) or {}
                            _space = _d.get("space_id") or _d.get("space") or None
                    except Exception:
                        pass
                    # Lauf 7: ohne Space an der Faehigkeit stand "agentfarm" am Auftrag (auch an
                    # bubble.evaluate). Erst der Space des Ereignisses aus dem Verzeichnis.
                    _space = _space or _space_des_ereignisses(_ereignis_von(hop.capability)) or "agentfarm"
                    _auftrag_uebergabe = baue_handoff_bundle(
                        plan_id=plan_ctx.get("plan_id", ""),
                        trace_id=plan_ctx.get("trace_id", ""),
                        intent=plan_ctx.get("plan_intent", ""),
                        hop_id=hop.step_id, capability=hop.capability or "",
                        agent=target.split(":", 1)[1], space_id=_space)
                    _ctx = _auftrag_uebergabe

                validate_brain_openfang_handoff_bundle(
                    _ctx["channel_intent"],
                    _ctx["brain_plan"],
                    _ctx["space_execution_contracts"],
                    _ctx["lifecycle"],
                    _ctx["handoff"],
                )
            except Exception as e:
                logger.warning(
                    "[plan-executor] OpenFang handoff admission rejected: %s",
                    type(e).__name__,
                )
                return HopResult(
                    step_id=hop.step_id, ok=False,
                    error=f"OpenFang handoff admission rejected: {type(e).__name__}",
                    capability=hop.capability, target=target,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )

        if _ideen_rueckweg is not None:
            # Der Rueckweg reist in der Uebergabe des Auftrags; der Nachfasser liest ihn dort.
            _auftrag_uebergabe = {**(_auftrag_uebergabe or {}), "rueckweg": _ideen_rueckweg}

        # Fester App-Start ("Öffne den Editor"): mit VIBEMIND_DESKTOP_NUR_GETIPPT=1 nur aus einem
        # belegt getippten Satz. Abgelehnt wird VOR dem Aufruf: nichts geht an den Werkzeug-Dienst.
        # Erkannt wird jede Schreibung des Ziels und die Faehigkeit; die Funktion prueft zusaetzlich selbst.
        from .desktop_freigabe import APP_START_ABLEHNUNG, app_start_erlaubt, ist_app_start
        _app_start = ist_app_start(target, getattr(hop, "capability", None))
        if _app_start and not app_start_erlaubt(
                plan_ctx.get("eingabe_herkunft"), None, plan_ctx.get("antwortkanal")):
            return HopResult(
                step_id=hop.step_id, ok=False, error=APP_START_ABLEHNUNG,
                capability=hop.capability, target=target,
                rendered_arg=rendered_arg, kg_hits=kg_hits,
                elapsed_s=time.time() - t0,
                contract_pass=False, reward=-1.0,
            )

        # desktop.task: Der Auftragssatz kommt aus der getippten Absicht ("Desktop-Aufgabe: ..."),
        # ohne den Vorsatz, nie aus dem gerenderten Argument. Eine Aufgabe wird nie doppelt gestartet.
        from .desktop_schleife import ist_aufgabenstart as _ist_desktop_start
        if _ist_desktop_start(target):
            # Herkunft VOR dem Start: Nur mit eingeschaltetem Hauptschalter
            # (VIBEMIND_DESKTOP_RUECKFRAGE=1) braucht es "getippt"; sonst kein Aufruf am
            # Werkzeug-Dienst und damit auch kein Eintrag im Aufgabenbuch.
            from .desktop_freigabe import desktop_herkunft
            if desktop_herkunft(plan_ctx.get("eingabe_herkunft"),
                                kanal=plan_ctx.get("antwortkanal")) is None:
                return HopResult(
                    step_id=hop.step_id, ok=False,
                    error="desktop.task: nur aus getippter Eingabe",
                    capability=hop.capability, target=target,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )
            from .desktop_schleife_contract import auftrag_aus_absicht, auftrag_aus_satz
            _desktop_auftrag = auftrag_aus_absicht(plan_ctx.get("plan_intent", ""))
            if _desktop_auftrag is None and hop.capability == "desktop_skill":
                # Ueber desktop_skill ("Öffne Chrome") ist der ganze Satz der Auftrag; der Vorsatz
                # "Desktop-Aufgabe:" gilt nur fuer die Faehigkeit desktop_task_start. Nur der
                # eingegangene Satz, nie die Beschreibung, die ein Planer dem Hop gegeben hat.
                _desktop_auftrag = auftrag_aus_satz(plan_ctx.get("plan_intent", ""))
            if _desktop_auftrag is None:
                return HopResult(
                    step_id=hop.step_id, ok=False,
                    error='desktop.task: der Satz muss mit "Desktop-Aufgabe:" beginnen',
                    capability=hop.capability, target=target,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )
            rendered_arg = _desktop_auftrag
            hop.arg_kwarg = "task"
            single_plan_attempt = True

        from .recherche_bubble import ist_recherche_ziel as _ist_recherche_ziel
        if _ist_recherche_ziel(target):
            # Zweite Wache direkt vor dem Bau: auch ein spaeter umgeschriebenes Ziel erreicht
            # den Recherche-Server nie per Plan (core/recherche_bubble).
            return HopResult(
                step_id=hop.step_id, ok=False,
                error="recherche: nur über die Rückfrage im Gehirn, nie per Plan",
                capability=hop.capability, target=target,
                rendered_arg=rendered_arg, kg_hits=kg_hits,
                elapsed_s=time.time() - t0,
                contract_pass=False, reward=-1.0,
            )

        # Build the right executor for the target prefix (Phase 4)
        try:
            if _mirofish_exe is not None:
                exe = _mirofish_exe
            elif _k1_auftrag:
                # K1: nur hier (Plan-Executor, Nutzeranfrage) der Auftragsweg;
                # build_executor bleibt fuer alle anderen Aufrufer unveraendert.
                from .capability_targets import AuftragsExecutor
                exe = AuftragsExecutor(target.split(":", 1)[1])
            else:
                from .capability_targets import build_executor
                exe = build_executor(target)
        except Exception as e:
            return HopResult(
                step_id=hop.step_id, ok=False,
                error=f"executor build: {e}",
                capability=hop.capability, target=target,
                rendered_arg=rendered_arg, kg_hits=kg_hits,
                elapsed_s=time.time() - t0,
                contract_pass=False, reward=-1.0,
            )

        # Call with retry support
        last = None
        # Phase 11.P — pass plan intent + step description as `_intent`/`_description`
        # so tools can re-extract auxiliary args the planner couldn't fit
        # into a single (arg_kwarg, arg_template) pair (e.g. update_bubble
        # needs both source-name AND new-name).
        _extra = {
            "_intent": plan_ctx.get("plan_intent", "") or "",
            "_description": hop.description or "",
            "_step_id": hop.step_id or "",
            # Phase 11.U.H — supabase: idea.format / idea.llm serve 15 / 6
            # capability variants from one op; they read _capability to
            # pick the right one (idea_format_mindmap vs _swot, etc).
            "_capability": getattr(hop, "capability", "") or "",
        }
        if _auftrag_uebergabe is not None:
            _extra["_uebergabe"] = _auftrag_uebergabe
        if _app_start:
            # core.desktop_app.app prueft die Herkunft selbst; sie kommt nur von hier, nie aus dem Plan.
            _extra["_eingabe_herkunft"] = plan_ctx.get("eingabe_herkunft")
            _extra["_app_start_kanal"] = plan_ctx.get("antwortkanal")
        if not _k1_auftrag:
            _aenderung_id = _aenderung_id_fuer(target, plan_ctx)
            if _aenderung_id:
                _extra["_aenderung_id"] = _aenderung_id
        if _k1_auftrag:
            _extra["_trace_id"] = plan_ctx.get("trace_id", "") or ""
            _extra["_plan_id"] = plan_ctx.get("plan_id", "") or ""
            _extra["_antwortkanal"] = plan_ctx.get("antwortkanal")
        aufruf_arg = rendered_arg
        if isinstance(target, str) and target.startswith("mcp:"):
            try:
                from .capability_targets import find_registered_mcp_authority
                from .openfang_runtime_authority import (
                    RuntimeInvocationContext, runtime_invocation_id,
                )
                mcp_authority = find_registered_mcp_authority(
                    *target.split(":", 3)[1:],
                )
                if mcp_authority is None or not mcp_authority.space_id:
                    raise RuntimeError("registered MCP authority metadata unavailable")
                # Herkunft (Spec 8.3): ein Ereignis mit required_origin: betreiber laeuft nur aus
                # einem getippten Satz des Betreibers. Hier ist das Ziel endgueltig, fuer
                # Faehigkeit und ausdruecklich genanntes Ziel gleich; nichts geht an OpenFang.
                from .herkunft import ABLEHNUNG, tor_mcp
                _ziel_teile = target.split(":", 3)
                if not tor_mcp(plan_ctx.get("eingabe_herkunft"), _ziel_teile[2], _ziel_teile[3],
                               getattr(mcp_authority, "required_origin", "")):
                    return HopResult(
                        step_id=hop.step_id, ok=False, error=ABLEHNUNG,
                        capability=hop.capability, target=target,
                        rendered_arg=rendered_arg, kg_hits=kg_hits,
                        elapsed_s=time.time() - t0,
                        contract_pass=False, reward=-1.0,
                    )
                _extra = {"_runtime_authority": RuntimeInvocationContext(
                    correlation_id=plan_ctx.get("trace_id") or plan_ctx.get("plan_id", "standalone-plan"),
                    plan_id=plan_ctx.get("plan_id", "standalone-plan"),
                    plan_revision=plan_ctx.get("plan_revision", 1),
                    step_id=hop.step_id,
                    space_id=mcp_authority.space_id,
                    agent_name=mcp_authority.agent,
                    invocation_id=runtime_invocation_id(
                        plan_ctx.get("plan_id", "standalone-plan"),
                        plan_ctx.get("plan_revision", 1), hop.step_id,
                    ),
                    eingabe_herkunft=plan_ctx.get("eingabe_herkunft"),
                )}
                # desktop.task: Der Aufgabenstart traegt einen frischen Beleg des Gehirns fuer genau
                # diesen Auftragstext (nur mit VIBEMIND_DESKTOP_NUR_GETIPPT=1; die Herkunft ist oben
                # geprueft). Er reist als Angabe "beleg" zum Werkzeug und steht in keinem Protokoll.
                if _ist_desktop_start(target):
                    from .desktop_beleg import FELD as _beleg_feld, beleg_fuer as _beleg_fuer
                    _start_beleg = _beleg_fuer("desktop_task_start", {"task": rendered_arg})
                    if _start_beleg:
                        _extra[_beleg_feld] = _start_beleg
                if strict_event_id == "idea.prototyp":
                    # Der Ideen-Server bestellt nur mit dem Beleg des Gehirns. Er reist nur im Aufruf mit
                    # (aufruf_arg), nie im Ergebnis des Schritts.
                    from .ideen_rueckweg import mit_beleg as _mit_beleg
                    aufruf_arg = _mit_beleg("idea_prototyp", rendered_arg, plan_ctx.get("plan_id", "standalone-plan"))
            except Exception as e:
                return HopResult(
                    step_id=hop.step_id, ok=False,
                    error=f"runtime authority context: {type(e).__name__}: {e}",
                    capability=hop.capability, target=target,
                    rendered_arg=rendered_arg, kg_hits=kg_hits,
                    elapsed_s=time.time() - t0,
                    contract_pass=False, reward=-1.0,
                )
        elif strict_mcp_arguments is not None:
            _extra = {}
        # Dynamic tool scope (plans/dynamic-agent-tools-prompt.md, Phase 2):
        # Fuer openfang:-Agenten (skill-coordinator/desktop/brain-coder-*/...) waehlt
        # der ToolScopeSelector pro Intent SEMANTISCH die relevanten Tools + baut
        # einen Prompt-Focus, den OpenFangExecutor als message-Praefix setzt
        # (lenkt das Agent-LLM weg vom 71-Tool-Loop). Default-off via
        # DYNAMIC_TOOL_SCOPE; graceful — bei jedem Fehler bleibt _extra unveraendert
        # (= heutiges Verhalten). _tool_allowlist wird mitgegeben fuer den spaeteren
        # per-Request-Rust-Filter; heute wirkt nur _system_prompt_focus.
        if (os.environ.get("DYNAMIC_TOOL_SCOPE", "0") not in ("0", "false", "False")
                and isinstance(target, str) and target.startswith("openfang:")):
            try:
                from .tool_scope_selector import get_selector
                _agent = target.split(":", 1)[1].strip()
                _allow, _focus = get_selector().select_tools(
                    _extra["_intent"] or rendered_arg or "", agent_name=_agent)
                if _focus:
                    _extra["_system_prompt_focus"] = _focus
                if _allow:
                    _extra["_tool_allowlist"] = _allow
            except Exception as e:  # noqa: BLE001 — nie den Hop daran scheitern lassen
                logger.warning(f"[plan_exec] tool-scope skipped ({e})")
        plan_attempts = 1 if single_plan_attempt else max(1, hop.retries)
        for attempt in range(plan_attempts):
            try:
                if strict_mcp_arguments is not None and not (
                    isinstance(target, str) and target.startswith("mcp:")
                ):
                    last = exe.call_with_arg(rendered_arg)
                elif hop.arg_kwarg:
                    last = exe.call_with_arg(rendered_arg, arg_kwarg=hop.arg_kwarg,
                                             extra_params=_extra)
                else:
                    last = exe.call_with_arg(aufruf_arg, extra_params=_extra)
            except Exception as e:
                last = {
                    "ok": False,
                    "error": f"executor crash: {type(e).__name__}: {e}",
                    "elapsed_s": 0.0,
                    "target": target,
                }
            if (
                last.get("ok")
                or last.get("pending") is True
                or last.get("retryable") is False
            ):
                break

        ok = bool(last.get("ok"))
        result_payload = last.get("result")
        err = None if ok else (last.get("error") or "executor returned not ok")
        if ok:
            # desktop.task, Schritt 3: Nach dem festen Aufruf desktop_task_start fuehrt das
            # Gehirn die Schleife (sehen, Agent fragen, pruefen, ein Schritt). Alles Weitere
            # steht in desktop_schleife; ohne "getippt" und ohne Tagesrest bricht sie ab.
            from .desktop_ausfuehrer import fahrer
            from .desktop_freigabe import desktop_herkunft
            from .desktop_schleife import ist_aufgabenstart, nach_aufgabenstart
            if ist_aufgabenstart(target):
                # Der Hop antwortet sofort ("Aufgabe laeuft, Kennung ..."); die Schleife laeuft
                # im Hintergrund weiter, jeder ihrer festen Aufrufe mit eigenem Laufzeit-Kontext.
                ok, result_payload, err = nach_aufgabenstart(
                    result_payload,
                    herkunft=desktop_herkunft((plan_ctx or {}).get("eingabe_herkunft"),
                                              kanal=(plan_ctx or {}).get("antwortkanal")),
                    tagesrest=(plan_ctx or {}).get("desktop_tagesrest"),
                    laufzeit={
                        "plan_id": plan_ctx.get("plan_id", "standalone-plan"),
                        "plan_revision": plan_ctx.get("plan_revision", 1),
                        "correlation_id": plan_ctx.get("trace_id") or plan_ctx.get("plan_id", "standalone-plan"),
                        "step_id": hop.step_id,
                    },
                    hintergrund=True,
                    spur=self._desktop_spur(plan_ctx),
                    ende=self._desktop_ende(plan_ctx, hop),
                    fahrer=fahrer(plan_ctx.get("desktop_ausfuehrer")),
                )
        if last.get("pending") is True:
            # Ein angenommener Auftrag (K1) wartet auf den Agenten, nicht auf eine Freigabe:
            # kein Fehlertext, eigener Status. Nur ohne Auftrag ist es eine offene Freigabe.
            _angenommen = isinstance(result_payload, dict) and bool(result_payload.get("auftrag_id"))
            return HopResult(
                step_id=hop.step_id, ok=False, result=result_payload,
                error=None if _angenommen else "runtime authority approval pending",
                elapsed_s=round(time.time() - t0, 2), capability=hop.capability,
                target=target, rendered_arg=rendered_arg, kg_hits=kg_hits,
                authority_status="auftrag_angenommen" if _angenommen else "pending_approval",
                invocation_id=last.get("invocation_id"), pending=True,
                contract_pass=None, reward=0.0,
            )

        # Phase 9.0 — extract MCP tool-call trace from streaming OpenFang
        # responses. Other executor kinds (direct, brain, http) return
        # plain payloads without tool_calls — that's fine, list stays empty.
        captured_tool_calls: List[Dict[str, Any]] = []
        if isinstance(result_payload, dict):
            tcs = result_payload.get("tool_calls")
            if isinstance(tcs, list):
                captured_tool_calls = tcs

        # Validation (Phase 3)
        verdict = None
        if ok and hop.validator and self.validator is not None:
            try:
                _validator_cfg = hop.validator
                if isinstance(_validator_cfg, dict) and _validator_cfg.get("kind") == "truth:desktop_sicht":
                    # Der Blick braucht einen eigenen Laufzeit-Kontext; dafuer die Plan-Angaben.
                    from .desktop_sicht import laufzeit_aus_plan
                    _validator_cfg = {**_validator_cfg, "_laufzeit": laufzeit_aus_plan(plan_ctx, hop.step_id)}
                verdict = self.validator.validate(
                    _validator_cfg,
                    intent=hop.description,
                    arg=rendered_arg,
                    raw_result=result_payload,
                )
                if strict_mcp_arguments is not None:
                    if (not isinstance(verdict, dict)
                            or verdict.get("valid") is not True
                            or verdict.get("verified") is not True):
                        ok = False
                        err = f"validator blocked: canonical {strict_event_id} truth unverified"
                        with self._lock:
                            self.stats["validator_blocks"] += 1
                # on_fail=block converts to overall fail
                elif verdict and not verdict.get("valid") and verdict.get("on_fail") == "block":
                    ok = False
                    err = f"validator blocked: {verdict.get('reason')}"
                    with self._lock:
                        self.stats["validator_blocks"] += 1
            except Exception as e:
                logger.warning(f"[plan-executor] validator threw: {e}")
                # T2 Task 0b, Punkt C: ein abgestuerzter Pruefer ist nie ein
                # verifiziertes Scheitern. "verified": None markiert das explizit,
                # damit decision_outcome.wirksamer_befund den Hop als unverifiziert
                # zaehlt statt als verified_failure - auch wenn die Blockade
                # (ok=False) unter strict MCP als Policy-Entscheidung bestehen bleibt.
                verdict = {
                    "valid": False,
                    "reason": "validator error",
                    "kind": (
                        "unknown" if strict_mcp_arguments is None
                        else "truth:supabase_edge_ids" if strict_event_id == "idea.connect"
                        else "truth:supabase_ideen_fest"
                    ),
                    "on_fail": "block" if strict_mcp_arguments is not None else "report",
                    "verified": None,
                }
                if strict_mcp_arguments is not None:
                    ok = False
                    err = f"validator blocked: canonical {strict_event_id} validator error"
                    with self._lock:
                        self.stats["validator_blocks"] += 1

        # Baustein D.1 — ground-truth → thought-stream. If the validator ran a
        # `truth:` check, push the WORLD-observed verdict (not the claim) back
        # into the thinking loop as an event, so reflections are grounded in
        # what actually happened. Best-effort; never affects execution.
        if verdict is not None and ("verified" in verdict):
            v = verdict.get("verified")
            try:
                cte = getattr(self, "_continuous_thinking", None)
                if cte is not None:
                    kind = ("action_verified" if v is True
                            else "action_unverified" if v is None
                            else "action_refuted")
                    cte.record_event(kind, {
                        "intent": hop.description,
                        "capability": hop.capability,
                        "claimed_ok": bool(ok),
                        "verified": v,
                        "signal": verdict.get("verify_signal") or {},
                        "reason": verdict.get("reason", ""),
                    })
            except Exception:
                pass
            # Baustein D.2 — mirror the verified step into the execution-log
            # collection (claimed-vs-verified diff is queryable via RAG).
            try:
                pc = plan_ctx or {}
                self._exec_log_schritt(
                    plan_id=pc.get("plan_id", "") or "",
                    hop_k=getattr(hop, "step_id", None),
                    intent=hop.description, stage="verify",
                    capability=hop.capability, source="validator",
                    claimed_ok=bool(ok), verified=v,
                    verify_signal=verdict.get("verify_signal") or {},
                    reason=verdict.get("reason", ""),
                    trace_id=pc.get("trace_id", "") or "",
                )
            except Exception:
                pass

        # Phase 6.13 — Optional TriBE bio-grounding. Off by default; opt
        # in via MULTIHOP_TRIBE_GROUNDING=1. Captures Brain's 8 bridge
        # activations (cortex/limbic/defense/motor/visceral/social/
        # integration/memory) for the hop's result text. UI shows them
        # as bridge-bars on the hop card.
        bridges = self._maybe_tribe_bridges(hop, result_payload, ok)

        # Phase 6.14.3 — KG settle-fence. After a hop that writes into
        # KG/Supabase, wait briefly so downstream hops see the new state.
        # Fixed-window (env MULTIHOP_KG_SETTLE_S, default 0). Enabled
        # automatically for capabilities whose name suggests a write.
        if ok and self._kg_settle_s > 0 and _looks_like_kg_write(hop):
            time.sleep(self._kg_settle_s)
            with self._lock:
                self.stats["kg_settles"] += 1

        # Baustein D.2 — trace stage `hop_failed`. Capture every failed hop with
        # its error + source so failures (esp. planner-team) are RAG-queryable.
        if not ok:
            try:
                pc = plan_ctx or {}
                src = "planner" if "plan" in (hop.capability or "").lower() else "executor"
                self._exec_log_schritt(
                    plan_id=pc.get("plan_id", "") or "",
                    hop_k=getattr(hop, "step_id", None),
                    intent=hop.description, stage="hop_failed",
                    capability=hop.capability, source=src,
                    claimed_ok=False, verified=None,
                    reason=str(err or "hop failed")[:400],
                    trace_id=pc.get("trace_id", "") or "",
                )
            except Exception:
                pass

        # C2 — Timeout-Sentinel: a timed-out hop -> ONE GitHub issue per capability.
        # Flag-gated (CAPABILITY_TIMEOUT_ISSUE_ENABLED); fire-and-forget in a daemon
        # thread so the gh-subprocess filing never blocks plan execution. Filing is
        # OpenFang-free on purpose (a timeout is often OpenFang itself being down).
        if not ok:
            try:
                from core.timeout_sentinel import (
                    ENABLED as _TO_ENABLED, is_timeout as _is_to,
                    on_hop_timeout as _on_to,
                )
                if _TO_ENABLED and _is_to(err):
                    import threading
                    _pc = plan_ctx or {}
                    threading.Thread(
                        target=_on_to,
                        args=(hop.capability or "",),
                        kwargs=dict(
                            intent=hop.description, target=target,
                            trace_id=_pc.get("trace_id", "") or "",
                            elapsed_s=round(time.time() - t0, 2),
                            error=str(err or ""),
                        ),
                        daemon=True,
                    ).start()
            except Exception:
                pass  # never let C2 break execution

        # L4 — GapSentinel in the REAL execution path. The multihop planner is a
        # catch-all (it always plans *something*), so the clean NO_TOOL signal is not
        # route()->None but an EXECUTION failure that proves no tool exists: a hop that
        # fails because the capability/agent is genuinely unresolvable (planner
        # hallucinated a cap, no executor) — NOT a transient outage (C2 owns timeouts;
        # is_no_tool_error filters OpenFang-down/connection). Grounded in the failed
        # hop (D's verdict), never the answer text. Flag-gated (CAPABILITY_GAP_ENABLED),
        # fire-and-forget daemon dispatch to the gap-filer (files ONE issue, dedup'd).
        if not ok:
            try:
                from core import capability_gap as _gap
                if _gap.ENABLED and _gap.is_no_tool_error(err):
                    import threading
                    _pc = plan_ctx or {}
                    _g = _gap.make_gap(
                        _gap.NO_TOOL,
                        missing_capability=hop.capability or hop.description,
                        intent=hop.description,
                        failure_patterns=[str(err or "")[:200]],
                        evidence=f"trace_id={_pc.get('trace_id', '') or ''}",
                    )
                    threading.Thread(
                        target=_gap.handle, args=(_g,),
                        kwargs=dict(live=False, dispatcher=_gap.default_dispatcher),
                        daemon=True,
                    ).start()
            except Exception:
                pass  # never let L4 break execution

        # Phase 7.3 — record provider outcome for adaptive routing
        try:
            self.record_provider_outcome(hop.capability, target, ok)
        except Exception:
            pass

        # Phase 1 — gate-derived learning signal (outcome-gate semantics — UNVERIFIED
        # never trains positive). contract_pass mirrors the truth-validator verdict
        # when one ran; ok=False always fails the contract regardless of a validator.
        _cp = contract_pass_from(ok, verdict)
        return HopResult(
            step_id=hop.step_id, ok=ok, result=result_payload, error=err,
            elapsed_s=round(time.time() - t0, 2),
            validator_verdict=verdict,
            capability=hop.capability, target=target,
            rendered_arg=rendered_arg, kg_hits=kg_hits,
            retried=max(0, attempt),
            bridges=bridges,
            tool_calls=captured_tool_calls,
            contract_pass=_cp,
            reward=(1.0 if _cp is True else (-1.0 if _cp is False else 0.0)),
        )

    def _maybe_tribe_bridges(
        self, hop: HopSpec, result_payload: Any, ok: bool,
    ) -> Optional[Dict[str, float]]:
        """Phase 6.13 — gated TriBE call. Returns 8-bridge dict or None.
        Never raises (TriBE may be disabled, lazy-loading, or in dummy mode)."""
        if os.environ.get("MULTIHOP_TRIBE_GROUNDING", "0") not in ("1", "true", "True"):
            return None
        try:
            text = self._tribe_text(hop, result_payload, ok)
            if not text:
                return None
            from core.tribe_encoder import bridge_levels_for_text
            br = bridge_levels_for_text(text)
            if not br:
                return None
            # Truncate to known bridge keys + round for clean JSON
            return {k: round(float(v), 3) for k, v in br.items()}
        except Exception as e:
            logger.debug(f"[plan-executor] tribe hook failed: {e}")
            return None

    @staticmethod
    def _tribe_text(hop: HopSpec, result_payload: Any, ok: bool) -> str:
        """Pick a stimulus string for TriBE. Prefer the hop description +
        a short result preview — combined ~400 chars max so we don't
        burn TriBE-latency on huge structured payloads."""
        parts: List[str] = []
        if hop.description:
            parts.append(hop.description.strip())
        if ok and result_payload is not None:
            try:
                preview = repr(result_payload)
                if len(preview) > 240:
                    preview = preview[:240] + "..."
                parts.append(preview)
            except Exception:
                pass
        text = " | ".join(parts)
        return text[:400]

    def _capture_kg_hits(self, hop: HopSpec, rendered_arg: Any) -> List[Dict[str, Any]]:
        """Cheap KG-search using the rendered hop arg or hop description.
        Best-effort; never fails the hop. Returns a slim list for the UI."""
        if self.kg is None:
            return []
        try:
            query = str(rendered_arg) if rendered_arg else hop.description
            if not query:
                return []
            hits = []
            try:
                # QdrantKG.search(query, limit, score_threshold) — most flexible
                results = self.kg.search(query, limit=3, score_threshold=0.4)
            except TypeError:
                results = self.kg.search(query, limit=3)
            for h in results or []:
                if isinstance(h, dict):
                    hits.append({
                        "title": h.get("title") or h.get("payload", {}).get("title"),
                        "node_type": h.get("node_type") or h.get("payload", {}).get("node_type"),
                        "score": h.get("score"),
                        "collection": h.get("collection"),
                    })
            return hits[:3]
        except Exception as e:
            logger.debug(f"[plan-executor] kg capture failed: {e}")
            return []

    def _ist_openfang_hop(self, hop: HopSpec) -> bool:
        target = hop.execution_target
        if not target and hop.capability and self.capability_router is not None:
            try:
                target = (self.capability_router.get_capability(hop.capability)
                          or {}).get("execution_target")
            except Exception:
                target = None
        return isinstance(target, str) and target.startswith("openfang:")

    def _uebergaben_melden(self, plan: Plan, executed: Dict[str, "HopResult"]) -> None:
        """Je wartendem Schritt mit Auftragskennung eine offene Bereichs-Spur melden
        (core/bereichs_spur.py). Wartet nicht und wirft nie."""
        try:
            from core import bereichs_spur as _bs
            from core.antwort_ziel import _space_des_schritts, app_bereich

            graph = getattr(self, "_decision_graph", None)
            trace_id = getattr(plan, "trace_id", "") or ""
            for hr in executed.values():
                res = hr.result if isinstance(hr.result, dict) else None
                if not (hr.pending and res and res.get("auftrag_id")):
                    continue
                space = _space_des_schritts({"capability": hr.capability, "target": hr.target})
                _bs.uebergabe_melden(graph, trace_id, auftrag_id=str(res["auftrag_id"]),
                                     bereich=app_bereich(space) or space or "",
                                     agent=res.get("agent") or "",
                                     stand=_bs.stand_aus_auftrag(res.get("status")))
        except Exception as e:  # noqa: BLE001
            logger.debug(f"[plan-executor] Uebergabe nicht gemeldet: {type(e).__name__}")

    def _auftrag_plan_rest_speichern(
        self, plan: Plan, pending_hop: "HopResult",
        executed: Dict[str, "HopResult"], state: Dict[str, Any],
        plan_ctx: Dict[str, Any],
    ) -> None:
        """K1: Ist der pending Hop ein Agenten-Auftrag, den Plan-Rest im Auftrag
        ablegen. Wirft nie; ein Fehler wird nur als WARNING geloggt."""
        def _ist_auftrag(hr: "HopResult") -> bool:
            return bool(hr.pending and isinstance(hr.result, dict) and hr.result.get("auftrag_id"))

        if not _ist_auftrag(pending_hop):
            # Erster pending Hop ist evtl. kein Auftrag (z.B. Freigabe) -> Auftrag suchen.
            pending_hop = next((hr for hr in executed.values() if _ist_auftrag(hr)), None)
            if pending_hop is None:
                return
        res = pending_hop.result
        auftrag_id = str(res["auftrag_id"])
        try:
            import dataclasses
            from core import agent_auftraege as _aa

            # Nachfolger des pending Hops (transitiv ueber depends_on)
            nachfolger = {pending_hop.step_id}
            geaendert = True
            while geaendert:
                geaendert = False
                for h in plan.hops:
                    if h.step_id not in nachfolger and any(
                            d in nachfolger for d in h.depends_on):
                        nachfolger.add(h.step_id)
                        geaendert = True
            rest = [
                h for h in plan.hops
                if h.step_id != pending_hop.step_id
                and (h.step_id not in executed or h.step_id in nachfolger)
            ]
            # T4: Rest-Hops, die (transitiv) an einem schon gelaufenen und
            # fehlgeschlagenen Hop haengen, fallen weg - sonst liefen sie in der
            # Fortsetzung ohne dessen Eingabe.
            kaputt = {sid for sid, hr in executed.items() if not hr.ok and not hr.pending}
            verworfen: List[str] = []
            geaendert = True
            while geaendert:
                geaendert = False
                for h in rest:
                    if h.step_id not in verworfen and any(d in kaputt for d in h.depends_on):
                        verworfen.append(h.step_id)
                        kaputt.add(h.step_id)
                        geaendert = True
            if verworfen:
                logger.warning(
                    "[plan-executor] Auftrag %s: Rest-Hops %s verworfen "
                    "(Abhaengigkeit fehlgeschlagen)", auftrag_id, sorted(verworfen))
                rest = [h for h in rest if h.step_id not in verworfen]
            if not rest:
                # M1: immer schreiben; {} = kein Rest (NULL = noch nicht geschrieben).
                _aa.tabelle_aus_umgebung().plan_rest_setzen(auftrag_id, {})
                return
            ids = {h.step_id for h in rest}
            rest = [dataclasses.replace(
                h, depends_on=[d for d in h.depends_on if d in ids]) for h in rest]
            pending_spec = next(
                (h for h in plan.hops if h.step_id == pending_hop.step_id), None)
            plan_rest: Dict[str, Any] = {
                "plan": dataclasses.replace(plan, hops=rest).to_dict(),
                "pending_hop": pending_hop.step_id,
                "output_var": getattr(pending_spec, "output_var", "") or "",
                "antwortkanal": plan_ctx.get("antwortkanal"),
            }
            try:
                plan_rest["state"] = json.loads(json.dumps(state, default=str))
            except Exception as se:  # noqa: BLE001
                logger.warning(
                    "[plan-executor] state fuer Auftrag %s nicht serialisierbar, "
                    "Plan-Rest ohne state: %s: %s", auftrag_id, type(se).__name__, se)
            _aa.tabelle_aus_umgebung().plan_rest_setzen(auftrag_id, plan_rest)
        except Exception as e:  # noqa: BLE001 - Plan-Rest ist best effort
            logger.warning(
                "[plan-executor] plan_rest_setzen fuer Auftrag %s fehlgeschlagen: %s: %s",
                auftrag_id, type(e).__name__, e)

    def _publish_started(self, hops: List[HopSpec], state: Dict[str, Any]) -> None:
        from .ideen_standzeile import fuer_app
        for h in hops:
            self._publish("hop_started", fuer_app({
                "step_id": h.step_id,
                "description": h.description,
                "capability": h.capability,
                "execution_target": h.execution_target,
                # Space des Schritts (Registry); None = allgemeine Aufgabe. Die App wechselt danach.
                "space": space_for_step(h.capability, h.execution_target),
                "depends_on": list(h.depends_on),
                "rendered_arg": _render_template(
                    h.arg_template, state,
                    repeat_ctx=getattr(h, "_repeat_ctx", None),
                ),
            }))


# ── Helpers ───────────────────────────────────────────────────────────


# Phase 6.14.3 — capabilities whose results need a settle-fence so the
# next hop reads consistent KG/Supabase state. Match by name OR by the
# direct: target containing one of these substrings.
_KG_WRITE_HINTS = (
    "create", "add", "promote", "score", "update", "delete", "move",
    "_set", "save", "store", "register", "seed", "consolidate",
)


def _looks_like_kg_write(hop) -> bool:
    cap = (getattr(hop, "capability", None) or "").lower()
    tgt = (getattr(hop, "execution_target", None) or "").lower()
    for h in _KG_WRITE_HINTS:
        if h in cap or h in tgt:
            return True
    return False


_REPEAT_TOKEN_RE = re.compile(
    r"\{\{\s*(item|loop\.index0?|loop\.value)\s*\}\}",
)


def _render_template(
    tmpl: str,
    state: Dict[str, Any],
    repeat_ctx: Optional[Dict[str, Any]] = None,
) -> str:
    """Render a hop's arg_template:
       - `{{state.foo}}`    → state['foo']  (dotted path supported)
       - `{{item}}`         → repeat_ctx['item']
       - `{{loop.index}}`   → repeat_ctx['index'] (1-based)
       - `{{loop.index0}}`  → repeat_ctx['index0'] (0-based)
       - `{{loop.value}}`   → repeat_ctx['value']  (alias for item)
    """
    if not tmpl:
        return ""

    def state_repl(m):
        # Phase 11.N — Capture group has the leading `state.` already stripped
        # by the regex. Path can mix dot- and bracket-segments, e.g.
        # `ideas[0]`, `ideas.0`, `foo[2].bar`. Tokenize uniformly.
        raw = m.group(1)
        # Convert bracket-style `[N]` to dot-style `.N` so `re.split(r'\.')`
        # parses both forms identically.
        raw = re.sub(r"\[(\d+)\]", r".\1", raw).strip(".")
        path = [p for p in raw.split(".") if p]
        if not path:
            return ""
        cur: Any = state.get(path[0])
        for p in path[1:]:
            if isinstance(cur, dict):
                cur = cur.get(p)
            elif isinstance(cur, list):
                try:
                    idx = int(p)
                    cur = cur[idx] if -len(cur) <= idx < len(cur) else None
                except (ValueError, TypeError):
                    cur = None
                    break
            else:
                cur = None
                break
        if cur is None:
            return ""
        return str(cur)

    out = _TEMPLATE_RE.sub(state_repl, tmpl)

    if repeat_ctx is not None:
        def repeat_repl(m):
            tok = m.group(1)
            if tok == "item":
                return str(repeat_ctx.get("item", ""))
            if tok == "loop.index":
                return str(repeat_ctx.get("index", ""))
            if tok == "loop.index0":
                return str(repeat_ctx.get("index0", ""))
            if tok == "loop.value":
                return str(repeat_ctx.get("value", repeat_ctx.get("item", "")))
            return ""
        out = _REPEAT_TOKEN_RE.sub(repeat_repl, out)

    return out


def _safe_state_snapshot(state: Dict[str, Any]) -> Dict[str, Any]:
    """Truncate state values for record/UI so big payloads don't blow JSONL."""
    out: Dict[str, Any] = {}
    for k, v in state.items():
        try:
            s = repr(v)
        except Exception:
            s = "<unrepr>"
        if len(s) > 1500:
            s = s[:1500] + "...<truncated>"
        out[k] = s
    return out


def _hop_event(h: HopSpec, hr: HopResult) -> Dict[str, Any]:
    """Trim hop result for SSE event payload."""
    res = hr.result
    try:
        result_preview = repr(res)[:500]
    except Exception:
        result_preview = "<unrepr>"
    ereignis = {
        "step_id": hr.step_id,
        "description": h.description,
        "capability": hr.capability,
        "target": hr.target,
        "space": space_for_step(hr.capability, hr.target or h.execution_target),
        "ok": hr.ok,
        "pending": bool(getattr(hr, "pending", False)),
        "error": hr.error,
        "elapsed_s": hr.elapsed_s,
        "validator": hr.validator_verdict,
        "result_preview": result_preview,
        "rendered_arg": hr.rendered_arg,
        "kg_hits": hr.kg_hits,
        "retried": hr.retried,
        "bridges": hr.bridges,
    }
    # Standzeile der App: fuer Ideen-Schritte deutsche Saetze statt Rohtext (Arbeitslauf 2).
    from .ideen_standzeile import fuer_app
    return fuer_app(ereignis, ergebnis=res)
