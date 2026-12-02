"""Phase 8.B — Decision Graph (Neo4j-backed).

Persistent graph of Brain's decision history that the Cytoscape frontend
visualises in Mirofish-style. Reuses the existing Neo4j instance on
bolt://127.0.0.1:7688 (Mirofish's docker-compose).

Schema:

  (:Cluster {id, label, activation, fire_count, last_fired_ts, dominant_topic})
  (:Thought {id, content, category, ts})
  (:Plan {id, intent, ok, hop_count, reward_score, ts})
  (:Hop {id, plan_id, step_id, capability, target, ok, elapsed_s})
  (:Dispatch {id, ts, capability, target, ok, summary})

  (:Satz {id=trace_id, ts, reiter, laenge, text})           -- text wie Plan.intent, max 300
  (:Entscheidung {id, weg, stufe, faehigkeit, schritte, ok, dauer_ms, bereich_quelle, ts})
  (:Bereich {id})

Relationships:
  (Cluster)-[:CO_ACTIVATED {weight, ts}]->(Cluster)
  (Cluster)-[:CONTAINS]->(Thought)
  (Cluster)-[:FIRED]->(Dispatch)
  (Plan)-[:HAS_HOP]->(Hop)
  (Satz)-[:ENTSCHIEDEN_DURCH]->(Entscheidung)    (core/entscheidung_graph.py, jeder Satz)
  (Satz)-[:IM_REITER]->(Bereich)
  (Entscheidung)-[:WAEHLT]->(Bereich)
  (Entscheidung)-[:FUEHRT_ZU]->(Plan)

Stand 24.11.2026 (Routing-Papier): ``upsert_thought`` hat keinen Aufrufer, es gibt also
keine Thought-Knoten und kein CONTAINS. Die frueher hier genannten Kanten GENERATED
(Plan->Thought), HOP_OF_TARGET (Hop->Dispatch) und PRODUCED (Dispatch->Thought) wurden nie
geschrieben, und die Daten dafuer fehlen: Gedanken entstehen im Prozess brain-loops ohne
Plan-Kennung, Dispatch-Knoten nur beim Selbststeuern ohne Plan. Sie stehen deshalb nicht
mehr im Schema.

Public API:
  upsert_cluster(state)
  upsert_thought(thought_id, content, category, cluster_id)
  upsert_plan(plan_id, intent, ok, hop_count, reward_score)
  upsert_hop(plan_id, step_id, capability, target, ok, elapsed_s)
  upsert_dispatch(dispatch_id, cluster_id, capability, target, ok, summary)
  upsert_co_activation(a_id, b_id, weight)
  query_subgraph(limit=200) -> {nodes, edges}    # for the UI
  prune(older_than_s=86400)
  stats() -> counts per label
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from collections import OrderedDict, deque
from typing import Any, Deque, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

NEO4J_URI = os.environ.get("DECISION_GRAPH_NEO4J_URI", "bolt://127.0.0.1:7688")
NEO4J_USER = os.environ.get("DECISION_GRAPH_NEO4J_USER", "neo4j")
NEO4J_PASS = os.environ.get("DECISION_GRAPH_NEO4J_PASS", "mirofish")
ENABLED = os.environ.get("DECISION_GRAPH_ENABLED", "1") not in ("0", "false", "False")
NODE_TTL_S = float(os.environ.get("DECISION_GRAPH_TTL_S", "604800"))  # 7 days
_SPUR_STAENDE = ("offen", "laeuft", "fertig", "gescheitert")           # wie core/bereichs_spur.STAENDE


class DecisionGraph:
    """Neo4j-backed persistent decision history. Lazy-connect, fail-soft."""

    def __init__(self) -> None:
        self._driver = None
        self._connected = False
        self._connect_error: Optional[str] = None
        # In-memory mirror — used when Neo4j is offline so the UI still
        # sees decisions. Same shape as what query_subgraph would return.
        self._mem_clusters: Dict[str, Dict[str, Any]] = {}
        self._mem_plans: Dict[str, Dict[str, Any]] = {}
        self._mem_hops: Dict[str, Dict[str, Any]] = {}      # hop_id -> hop
        self._mem_dispatches: Dict[str, Dict[str, Any]] = {}
        self._mem_tool_calls: Dict[str, Dict[str, Any]] = {}
        self._mem_co_pairs: Dict[tuple, float] = {}          # (a,b) -> weight
        self._mem_fired: List[Dict[str, Any]] = []           # cluster→dispatch edges
        self._mem_used_tool: List[Dict[str, Any]] = []       # hop→toolcall edges
        # Routing-Papier 24.11.2026: jeder Satz als Entscheidung (begrenzt, neueste zuletzt).
        self._mem_entscheidungen: Deque[Dict[str, Any]] = deque(maxlen=200)
        # Schritt 2: Vorschlaege der Weiche im Schattenbetrieb (begrenzt).
        self._mem_weiche: Deque[Dict[str, Any]] = deque(maxlen=200)
        # Baustufe B: Bereichs-Spuren je Satz (trace_id -> auftrag_id -> Spur), hoechstens 200 Saetze.
        self._mem_spuren: "OrderedDict[str, Dict[str, Dict[str, Any]]]" = OrderedDict()
        self.stats_counters: Dict[str, int] = {
            "writes_clusters": 0,
            "writes_thoughts": 0,
            "writes_plans": 0,
            "writes_hops": 0,
            "writes_dispatches": 0,
            "writes_co_activations": 0,
            "writes_tool_calls": 0,
            "writes_entscheidungen": 0,
            "writes_weiche": 0,
            "writes_spuren": 0,
            "errors": 0,
        }
        self._connect()

    def _connect(self) -> None:
        if not ENABLED:
            return
        try:
            from neo4j import GraphDatabase
            self._driver = GraphDatabase.driver(
                NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS),
            )
            with self._driver.session() as s:
                s.run("RETURN 1").single()
            self._connected = True
            logger.info(f"[decision-graph] connected to {NEO4J_URI}")
            self._ensure_constraints()
        except Exception as e:
            self._connect_error = f"{type(e).__name__}: {e}"
            self._connected = False
            logger.warning(f"[decision-graph] connect failed: {e}")

    WIEDER_VERBINDEN_S = 300.0

    def wieder_verbinden(self, jetzt: Optional[float] = None) -> bool:
        """Verbunden? Wenn nicht, hoechstens alle ``WIEDER_VERBINDEN_S`` einen neuen Versuch.

        Bis 01.12.2026 blieb ein Prozess, der beim Start kein Neo4j fand, fuer immer beim Spiegel.
        Fuer brain-loops heisst das: jede Bereichs-Spur des Nachfassers landet in einem Spiegel,
        den niemand liest. Der Nachfasser ruft das vor dem Schreiben. Wirft nie."""
        if self._connected:
            return True
        if not ENABLED:
            return False
        jetzt = time.time() if jetzt is None else float(jetzt)
        zuletzt = getattr(self, "_verbinden_versucht", None)
        if zuletzt is not None and jetzt - zuletzt < self.WIEDER_VERBINDEN_S:
            return False
        self._verbinden_versucht = jetzt
        try:
            self._connect()
        except Exception as e:  # noqa: BLE001
            logger.debug(f"[decision-graph] wieder_verbinden failed: {type(e).__name__}")
        return bool(self._connected)

    def wartet_auf_neo4j(self) -> bool:
        """Neo4j ist eingeschaltet, aber nicht verbunden: was jetzt geschrieben wird, landet nur
        im Spiegel dieses Prozesses. Ist Neo4j ausgeschaltet, ist der Spiegel das Ziel (False)."""
        return bool(ENABLED and not self._connected)

    def _ensure_constraints(self) -> None:
        """Create unique-constraints once on init. Idempotent."""
        if not self._connected:
            return
        try:
            with self._driver.session() as s:
                for label, key in [
                    ("Cluster", "id"),
                    ("Thought", "id"),
                    ("Plan", "id"),
                    ("Hop", "id"),
                    ("Dispatch", "id"),
                    ("ToolCall", "id"),
                    ("Satz", "id"),
                    ("Entscheidung", "id"),
                    ("Bereich", "id"),
                    ("Weichenvorschlag", "id"),
                    ("Auftrag", "id"),
                    ("Agentenschritt", "id"),
                ]:
                    s.run(
                        f"CREATE CONSTRAINT IF NOT EXISTS "
                        f"FOR (n:{label}) REQUIRE n.id IS UNIQUE"
                    )
        except Exception as e:
            logger.debug(f"[decision-graph] constraint setup failed: {e}")

    def is_connected(self) -> bool:
        # ALWAYS report True — we use in-memory mirror when Neo4j is down,
        # so callers (engines, endpoints) keep writing/reading. Real Neo4j
        # state is observable via stats().neo4j_connected.
        return True

    def _neo4j_alive(self) -> bool:
        return self._connected

    # ── Upserts ────────────────────────────────────────────────────────

    def upsert_cluster(self, cluster: Dict[str, Any]) -> None:
        # In-memory mirror first (always)
        cid = cluster.get("cluster_id")
        if cid:
            self._mem_clusters[cid] = {
                "id": cid,
                "label": cluster.get("label") or cid,
                "activation": float(cluster.get("activation") or 0.0),
                "topic": cluster.get("dominant_topic") or "",
                "member_count": int(cluster.get("member_count") or 0),
                "fire_count": int(cluster.get("fire_count") or 0),
                "last_fired_ts": float(cluster.get("last_dispatch_ts") or 0.0),
            }
            self.stats_counters["writes_clusters"] += 1
        if not self._connected:
            return
        try:
            with self._driver.session() as s:
                s.run(
                    """
                    MERGE (c:Cluster {id: $id})
                    SET c.label = $label,
                        c.activation = $activation,
                        c.dominant_topic = $dominant_topic,
                        c.member_count = $member_count,
                        c.fire_count = $fire_count,
                        c.last_seen_ts = $last_seen_ts,
                        c.last_fired_ts = $last_fired_ts,
                        c.center_x = $cx,
                        c.center_y = $cy
                    """,
                    id=cluster.get("cluster_id"),
                    label=cluster.get("label") or cluster.get("cluster_id"),
                    activation=float(cluster.get("activation") or 0.0),
                    dominant_topic=cluster.get("dominant_topic") or "",
                    member_count=int(cluster.get("member_count") or 0),
                    fire_count=int(cluster.get("fire_count") or 0),
                    last_seen_ts=float(cluster.get("last_seen_ts") or 0.0),
                    last_fired_ts=float(cluster.get("last_dispatch_ts") or 0.0),
                    cx=float(cluster.get("center_x") or 0.0),
                    cy=float(cluster.get("center_y") or 0.0),
                )
        except Exception as e:
            self.stats_counters["errors"] += 1
            logger.debug(f"[decision-graph] upsert_cluster failed: {e}")

    def upsert_thought(
        self,
        thought_id: str,
        content: str,
        category: str = "",
        cluster_id: Optional[str] = None,
    ) -> None:
        if not self._connected:
            return
        try:
            with self._driver.session() as s:
                s.run(
                    """
                    MERGE (t:Thought {id: $id})
                    SET t.content = $content,
                        t.category = $category,
                        t.ts = coalesce(t.ts, $ts)
                    """,
                    id=thought_id,
                    content=(content or "")[:300],
                    category=category,
                    ts=time.time(),
                )
                if cluster_id:
                    s.run(
                        """
                        MERGE (c:Cluster {id: $cid})
                        WITH c
                        MATCH (t:Thought {id: $tid})
                        MERGE (c)-[:CONTAINS]->(t)
                        """,
                        cid=cluster_id, tid=thought_id,
                    )
            self.stats_counters["writes_thoughts"] += 1
        except Exception as e:
            self.stats_counters["errors"] += 1
            logger.debug(f"[decision-graph] upsert_thought failed: {e}")

    def upsert_plan(
        self,
        plan_id: str,
        intent: str,
        ok: bool = True,
        hop_count: int = 0,
        reward_score: float = 0.0,
    ) -> None:
        # In-memory mirror
        if plan_id:
            self._mem_plans[plan_id] = {
                "id": plan_id,
                "intent": (intent or "")[:300],
                "ok": bool(ok),
                "hop_count": int(hop_count),
                "reward_score": float(reward_score),
                "ts": time.time(),
            }
            self.stats_counters["writes_plans"] += 1
        if not self._connected:
            return
        try:
            with self._driver.session() as s:
                s.run(
                    """
                    MERGE (p:Plan {id: $id})
                    SET p.intent = $intent,
                        p.ok = $ok,
                        p.hop_count = $hop_count,
                        p.reward_score = $reward,
                        p.ts = coalesce(p.ts, $ts)
                    """,
                    id=plan_id,
                    intent=(intent or "")[:300],
                    ok=bool(ok),
                    hop_count=int(hop_count),
                    reward=float(reward_score),
                    ts=time.time(),
                )
        except Exception as e:
            self.stats_counters["errors"] += 1
            logger.debug(f"[decision-graph] upsert_plan failed: {e}")

    def upsert_hop(
        self,
        plan_id: str,
        step_id: str,
        capability: str = "",
        target: str = "",
        ok: bool = True,
        elapsed_s: float = 0.0,
    ) -> None:
        hop_node_id = f"{plan_id}:{step_id}"
        # Mem mirror
        self._mem_hops[hop_node_id] = {
            "id": hop_node_id,
            "step_id": step_id,
            "plan_id": plan_id,
            "capability": capability or "",
            "target": target or "",
            "ok": bool(ok),
            "elapsed_s": float(elapsed_s),
        }
        self.stats_counters["writes_hops"] += 1
        if not self._connected:
            return
        try:
            with self._driver.session() as s:
                s.run(
                    """
                    MERGE (h:Hop {id: $id})
                    SET h.step_id = $step,
                        h.plan_id = $plan,
                        h.capability = $cap,
                        h.target = $target,
                        h.ok = $ok,
                        h.elapsed_s = $elapsed,
                        h.ts = coalesce(h.ts, $ts)
                    WITH h
                    MERGE (p:Plan {id: $plan})
                    MERGE (p)-[:HAS_HOP]->(h)
                    """,
                    id=hop_node_id, step=step_id, plan=plan_id,
                    cap=capability, target=target,
                    ok=bool(ok), elapsed=float(elapsed_s),
                    ts=time.time(),
                )
        except Exception as e:
            self.stats_counters["errors"] += 1
            logger.debug(f"[decision-graph] upsert_hop failed: {e}")

    def upsert_tool_calls(
        self,
        hop_node_id: str,
        tool_calls: List[Dict[str, Any]],
    ) -> int:
        """Phase 9.0.2 — link MCP-tool-call traces to a Hop. Each entry is a
        ToolCall node; (Hop)-[:USED_TOOL {seq}]->(ToolCall).

        Tool-call shape (from OpenFangExecutor._call_streaming):
            {seq, tool, input, result, ts_start, ts_end, elapsed_ms,
             approval_status?: 'none'|'requested'|'approved'|'denied'}
        """
        if not tool_calls:
            return 0
        import json as _json
        written = 0
        # In-memory mirror first (always, even if Neo4j down)
        for tc in tool_calls:
            if not tc.get("tool"):
                continue
            seq = int(tc.get("seq") or 0)
            tool = str(tc.get("tool") or "unknown")
            tc_id = f"{hop_node_id}::{seq}::{tool}"
            self._mem_tool_calls[tc_id] = {
                "id": tc_id,
                "tool": tool,
                "seq": seq,
                "elapsed_ms": float(tc.get("elapsed_ms") or 0.0),
                "tool_kind": self._classify_tool(tool),
                "mcp_server": self._guess_mcp_server(tool),
                "input_json": _json.dumps(tc.get("input"))[:2000] if tc.get("input") is not None else "",
                "result_json": _json.dumps(tc.get("result"))[:2000] if tc.get("result") is not None else "",
                "approval_status": str(tc.get("approval_status") or "none"),
                "risk_level": str(tc.get("risk_level") or "none"),
                "incomplete": bool(tc.get("incomplete") or False),
            }
            self._mem_used_tool.append({
                "source": hop_node_id, "target": tc_id, "seq": seq,
            })
            written += 1
        self.stats_counters["writes_tool_calls"] += written
        if not self._connected:
            return written
        try:
            with self._driver.session() as s:
                for tc in tool_calls:
                    if not tc.get("tool"):
                        continue
                    seq = int(tc.get("seq") or 0)
                    tool = str(tc.get("tool") or "unknown")
                    # Stable id so re-syncs don't duplicate
                    tc_id = f"{hop_node_id}::{seq}::{tool}"
                    s.run(
                        """
                        MERGE (tc:ToolCall {id: $id})
                        SET tc.tool = $tool,
                            tc.seq = $seq,
                            tc.input_json = $input_json,
                            tc.result_json = $result_json,
                            tc.ts_start = $ts_start,
                            tc.ts_end = $ts_end,
                            tc.elapsed_ms = $elapsed_ms,
                            tc.incomplete = $incomplete,
                            tc.approval_status = coalesce(tc.approval_status, $approval),
                            tc.risk_level = $risk_level,
                            tc.mcp_server = $mcp_server,
                            tc.tool_kind = $tool_kind
                        WITH tc
                        MATCH (h:Hop {id: $hop_id})
                        MERGE (h)-[r:USED_TOOL]->(tc)
                        SET r.seq = $seq
                        """,
                        id=tc_id,
                        tool=tool,
                        seq=seq,
                        input_json=_json.dumps(tc.get("input"))[:2000] if tc.get("input") is not None else "",
                        result_json=_json.dumps(tc.get("result"))[:2000] if tc.get("result") is not None else "",
                        ts_start=float(tc.get("ts_start") or 0.0),
                        ts_end=float(tc.get("ts_end") or 0.0),
                        elapsed_ms=float(tc.get("elapsed_ms") or 0.0),
                        incomplete=bool(tc.get("incomplete") or False),
                        approval=str(tc.get("approval_status") or "none"),
                        risk_level=str(tc.get("risk_level") or "none"),
                        mcp_server=self._guess_mcp_server(tool),
                        tool_kind=self._classify_tool(tool),
                        hop_id=hop_node_id,
                    )
        except Exception as e:
            self.stats_counters["errors"] += 1
            logger.debug(f"[decision-graph] upsert_tool_calls failed: {e}")
        return written

    @staticmethod
    def _guess_mcp_server(tool_name: str) -> str:
        """Heuristic: map tool name prefix → MCP server. Not authoritative
        (the actual MCP routing is OpenFang-side) but good enough for UI
        grouping."""
        t = (tool_name or "").lower()
        prefix_map = [
            ("handoff_", "desktop-automation"),
            ("clawdbot_", "desktop-automation"),
            ("vision_", "desktop-automation"),
            ("claude_cli_", "desktop-automation"),
            ("n8n_", "n8n"),
            ("vibemind_", "vibemind"),
            ("fungus_", "fungus-search"),
            ("brain_", "brain-core"),
        ]
        for p, srv in prefix_map:
            if t.startswith(p):
                return srv
        return "unknown"

    @staticmethod
    def _classify_tool(tool_name: str) -> str:
        """Tag tool by intent class for color-coding in the UI."""
        t = (tool_name or "").lower()
        if any(k in t for k in ("file_write", "doc_apply", "file_create", "edit", "write")):
            return "write"
        if any(k in t for k in ("shell", "exec", "process_kill", "execute")):
            return "shell"
        if any(k in t for k in ("browser", "fetch", "scrape", "navigate", "search")):
            return "web"
        if any(k in t for k in ("read", "scan", "inspect", "list", "view")):
            return "read"
        if any(k in t for k in ("email", "gmail", "send_message")):
            return "comms"
        if any(k in t for k in ("calendar", "event")):
            return "schedule"
        return "other"

    def upsert_dispatch(
        self,
        cluster_id: str,
        capability: str,
        target: str,
        ok: bool,
        summary: str = "",
    ) -> str:
        """Create a Dispatch node + FIRED edge from cluster. Returns the
        dispatch_id (the caller can use it to link a result thought)."""
        dispatch_id = f"disp_{uuid.uuid4().hex[:10]}"
        # Mem mirror first
        self._mem_dispatches[dispatch_id] = {
            "id": dispatch_id,
            "ts": time.time(),
            "capability": capability or "",
            "target": target or "",
            "ok": bool(ok),
            "summary": (summary or "")[:300],
        }
        if cluster_id:
            self._mem_fired.append({
                "source": cluster_id, "target": dispatch_id, "ts": time.time(),
            })
        self.stats_counters["writes_dispatches"] += 1
        if not self._connected:
            return dispatch_id
        try:
            with self._driver.session() as s:
                s.run(
                    """
                    MERGE (d:Dispatch {id: $id})
                    SET d.ts = $ts,
                        d.capability = $cap,
                        d.target = $target,
                        d.ok = $ok,
                        d.summary = $summary
                    WITH d
                    MERGE (c:Cluster {id: $cid})
                    MERGE (c)-[r:FIRED]->(d)
                    SET r.ts = $ts
                    """,
                    id=dispatch_id, ts=time.time(),
                    cap=capability, target=target,
                    ok=bool(ok), summary=(summary or "")[:300],
                    cid=cluster_id,
                )
            return dispatch_id
        except Exception as e:
            self.stats_counters["errors"] += 1
            logger.debug(f"[decision-graph] upsert_dispatch failed: {e}")
            return dispatch_id  # mem mirror still has it

    _ENTSCHEIDUNG_CYPHER = """
        MERGE (s:Satz {id: $trace_id})
        SET s.ts = coalesce(s.ts, $ts), s.reiter = $reiter, s.laenge = $laenge, s.text = $text,
            s.sitzung = $sitzung
        MERGE (e:Entscheidung {id: $eid})
        SET e.weg = $weg, e.stufe = $stufe, e.ok = $ok, e.dauer_ms = $dauer_ms,
            e.bereich_quelle = $bereich_quelle, e.ts = coalesce(e.ts, $ts),
            e.faehigkeit = $faehigkeit, e.schritte = $schritte,
            e.stufen_etage = $stufen_etage, e.stufen_station = $stufen_station,
            e.stufen_ms = $stufen_ms,
            e.wusste = $wusste, e.eingabe_art = $eingabe_art,
            e.kontext_hinweise = $kontext_hinweise,
            e.rueckmeldung = $rueckmeldung, e.rueckmeldung_laenge = $rueckmeldung_laenge
        MERGE (s)-[:ENTSCHIEDEN_DURCH]->(e)
        FOREACH (_ IN CASE WHEN $bereich IS NULL THEN [] ELSE [1] END |
            MERGE (b:Bereich {id: $bereich})
            MERGE (e)-[:WAEHLT]->(b))
        FOREACH (_ IN CASE WHEN $reiter IS NULL THEN [] ELSE [1] END |
            MERGE (r:Bereich {id: $reiter})
            MERGE (s)-[:IM_REITER]->(r))
        FOREACH (_ IN CASE WHEN $plan_id IS NULL THEN [] ELSE [1] END |
            MERGE (p:Plan {id: $plan_id})
            ON CREATE SET p.ts = $ts
            MERGE (e)-[:FUEHRT_ZU]->(p))
        """

    @staticmethod
    def _stufen_listen(quelle: Any) -> Dict[str, List[Any]]:
        """Das Stufen-Protokoll (core/stufen_protokoll.py) als drei gleich lange Listen:
        Etage und Station als Text, Dauer als ganze Zahl. Passt etwas nicht, sind alle drei
        leer - eine halbe Liste wuerde die Ansicht falsch zuordnen."""
        leer: Dict[str, List[Any]] = {"stufen_etage": [], "stufen_station": [], "stufen_ms": []}
        try:
            etagen = quelle.get("stufen_etage")
            stationen = quelle.get("stufen_station")
            dauern = quelle.get("stufen_ms")
            if not (isinstance(etagen, list) and isinstance(stationen, list) and isinstance(dauern, list)):
                return leer
            if not etagen or not (len(etagen) == len(stationen) == len(dauern)) or len(etagen) > 32:
                return leer
            if not all(isinstance(e, str) for e in etagen) or not all(isinstance(s, str) for s in stationen):
                return leer
            if not all(isinstance(d, int) and not isinstance(d, bool) for d in dauern):
                return leer
            return {"stufen_etage": list(etagen), "stufen_station": list(stationen),
                    "stufen_ms": list(dauern)}
        except Exception:  # noqa: BLE001
            return leer

    @staticmethod
    def _wusste(quelle: Any) -> Dict[str, Any]:
        """Was das Gehirn ueber den Satz wusste (entscheidung_graph.wusste_aus): Listen aus
        Feldnamen und die Art der Eingabe. ``wusste`` None = nicht erfasst (aelterer Satz)."""
        def namen(wert: Any) -> Optional[List[str]]:
            if not isinstance(wert, list):
                return None
            return [str(x) for x in wert if isinstance(x, str)][:32]

        try:
            art = quelle.get("eingabe_art")
            return {"wusste": namen(quelle.get("wusste")),
                    "eingabe_art": art if isinstance(art, str) and art else None,
                    "kontext_hinweise": namen(quelle.get("kontext_hinweise"))}
        except Exception:  # noqa: BLE001
            return {"wusste": None, "eingabe_art": None, "kontext_hinweise": None}

    @staticmethod
    def _sitzung(wert: Any) -> Optional[str]:
        """Die Sitzung als Kennung (Buchstaben, Ziffern, ``_ . : -``, hoechstens 80), sonst None."""
        import re

        return wert if isinstance(wert, str) and re.match(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{0,79}$", wert) else None

    _VERLAUF_FELDER = ("spur", "ts", "weg", "ok", "bereich")

    def verlauf_der_sitzung(self, sitzung: Any, limit: int = 3, timeout_s: float = 0.3) -> List[Dict[str, Any]]:
        """Die letzten Saetze einer Sitzung, juengste zuerst: Kennung, Zeit, Weg, ok, Bereich.
        OHNE Satztext: die Abfrage holt ``s.text`` gar nicht erst (core/satz_ergaenzen.py).
        Ohne Neo4j aus dem Spiegel im Speicher. Wirft bei einem Neo4j-Fehler."""
        sitzung = self._sitzung(sitzung)
        if sitzung is None:
            return []
        limit = max(1, min(int(limit), 20))
        if self._connected:
            from neo4j import Query

            with self._driver.session() as s:
                return s.run(Query(
                    """
                    MATCH (s:Satz {sitzung: $sitzung})-[:ENTSCHIEDEN_DURCH]->(e:Entscheidung)
                    OPTIONAL MATCH (e)-[:WAEHLT]->(b:Bereich)
                    RETURN s.id AS spur, e.ts AS ts, e.weg AS weg, e.ok AS ok, b.id AS bereich
                    ORDER BY e.ts DESC LIMIT $limit
                    """, timeout=float(timeout_s)), sitzung=sitzung, limit=limit).data()
        zeilen = [{"spur": w.get("trace_id"), "ts": w.get("ts"), "weg": w.get("weg"), "ok": w.get("ok"),
                   "bereich": w.get("bereich")}
                  for w in list(self._mem_entscheidungen) if w.get("sitzung") == sitzung]
        return sorted(zeilen, key=lambda z: -(z.get("ts") or 0))[:limit]

    def upsert_entscheidung(self, eintrag: Dict[str, Any], timeout_s: float = 2.0) -> bool:
        """Ein Satz und seine Entscheidung (core/entscheidung_graph.py). Satzanfang wie
        Plan.intent (hoechstens 300 Zeichen). Seit 01.12.2026 (Entscheidung des Betreibers) auch
        die Rueckmeldung an den Nutzer, aber nur das Feld ``rueckmeldung`` des Eintrags - kein
        anderes Feld der Antwort.

        Wirft bei einem Neo4j-Fehler, damit der Schreiber zaehlen kann; der Spiegel im
        Speicher ist dann schon geschrieben. Zeitgrenze je Transaktion: ``timeout_s``.
        True = Neo4j hat die Transaktion bestaetigt; False = nur im Spiegel (nicht verbunden).
        """
        trace_id = str(eintrag.get("trace_id") or "")
        if not trace_id:
            return False
        werte = {
            "trace_id": trace_id,
            "eid": f"ent_{trace_id}",
            "ts": float(eintrag.get("ts") or time.time()),
            "reiter": eintrag.get("reiter"),
            "laenge": eintrag.get("laenge"),
            "weg": str(eintrag.get("weg") or ""),
            "stufe": str(eintrag.get("stufe") or ""),
            "ok": eintrag.get("ok"),
            "dauer_ms": eintrag.get("dauer_ms"),
            "bereich": eintrag.get("bereich"),
            "bereich_quelle": str(eintrag.get("bereich_quelle") or ""),
            "plan_id": eintrag.get("plan_id"),
            "text": eintrag.get("text") if isinstance(eintrag.get("text"), str) else None,
            "faehigkeit": eintrag.get("faehigkeit"),
            "schritte": eintrag.get("schritte"),
            "rueckmeldung": (eintrag.get("rueckmeldung")
                             if isinstance(eintrag.get("rueckmeldung"), str) else None),
            "rueckmeldung_laenge": (eintrag.get("rueckmeldung_laenge")
                                    if isinstance(eintrag.get("rueckmeldung_laenge"), int)
                                    and not isinstance(eintrag.get("rueckmeldung_laenge"), bool)
                                    and eintrag.get("rueckmeldung_laenge") >= 0 else None),
            # Schritt 2c: die Sitzung der App (neu mit jedem Start), fuer den Verlauf je Sitzung.
            "sitzung": self._sitzung(eintrag.get("sitzung")),
            **self._stufen_listen(eintrag),
            **self._wusste(eintrag),
        }
        self._mem_entscheidungen.append(dict(werte))
        self.stats_counters["writes_entscheidungen"] += 1
        if not self._connected:
            return False
        try:
            from neo4j import Query

            with self._driver.session() as s:
                s.run(Query(self._ENTSCHEIDUNG_CYPHER, timeout=float(timeout_s)), **werte).consume()
            return True
        except Exception:
            self.stats_counters["errors"] += 1
            raise

    # Routing-Papier Schritt 2: der Vorschlag der Weiche im Schattenbetrieb (core/weiche.py).
    # Die Entscheidung kann noch fehlen (eigener Faden) - MERGE legt sie dann leer an, ihr
    # Schreiber fuellt sie nach.
    _WEICHE_CYPHER = """
        MERGE (e:Entscheidung {id: $eid})
        ON CREATE SET e.ts = $ts
        MERGE (w:Weichenvorschlag {id: $wid})
        SET w.ts = $ts, w.ergebnis = $ergebnis, w.regel = $regel, w.bereich = $bereich,
            w.faehigkeit = $faehigkeit, w.punkte = $punkte, w.abstand = $abstand,
            w.dauer_ms = $dauer_ms, w.gleich_wie_heute = $gleich_wie_heute,
            w.kandidaten = $kandidaten, w.kandidaten_punkte = $kandidaten_punkte
        MERGE (e)-[:SCHATTEN]->(w)
        FOREACH (k IN $bereiche |
            MERGE (b:Bereich {id: k.bereich})
            MERGE (w)-[r:KANDIDAT]->(b)
            SET r.rang = k.rang, r.punkte = k.punkte, r.verworfen = k.verworfen)
        """

    def upsert_weichenvorschlag(self, vorschlag: Dict[str, Any], timeout_s: float = 2.0) -> bool:
        """Vorschlag der Weiche zu einem Satz. Ohne Satztext; wirft bei Neo4j-Fehlern.
        True = Neo4j hat bestaetigt; False = nur im Spiegel (nicht verbunden)."""
        trace_id = str(vorschlag.get("trace_id") or "")
        if not trace_id:
            return False
        kandidaten = [k for k in (vorschlag.get("kandidaten") or []) if isinstance(k, dict)]
        bereiche = [
            {"bereich": str(b.get("bereich")), "rang": int(b.get("rang") or 0),
             "punkte": float(b.get("punkte") or 0.0), "verworfen": bool(b.get("verworfen"))}
            for b in (vorschlag.get("bereiche") or []) if isinstance(b, dict) and b.get("bereich")
        ]
        werte = {
            "eid": f"ent_{trace_id}",
            "wid": f"wei_{trace_id}",
            "ts": float(vorschlag.get("ts") or time.time()),
            "ergebnis": str(vorschlag.get("ergebnis") or ""),
            "regel": str(vorschlag.get("regel") or ""),
            "bereich": vorschlag.get("bereich"),
            "faehigkeit": vorschlag.get("faehigkeit"),
            "punkte": vorschlag.get("punkte"),
            "abstand": vorschlag.get("abstand"),
            "dauer_ms": vorschlag.get("dauer_ms"),
            "gleich_wie_heute": vorschlag.get("gleich_wie_heute"),
            "kandidaten": [str(k.get("faehigkeit")) for k in kandidaten],
            "kandidaten_punkte": [float(k.get("punkte") or 0.0) for k in kandidaten],
            "bereiche": bereiche,
        }
        self._mem_weiche.append(dict(werte, trace_id=trace_id))
        self.stats_counters["writes_weiche"] += 1
        if not self._connected:
            return False
        try:
            from neo4j import Query

            with self._driver.session() as s:
                s.run(Query(self._WEICHE_CYPHER, timeout=float(timeout_s)), **werte).consume()
            return True
        except Exception:
            self.stats_counters["errors"] += 1
            raise

    def upsert_co_activation(self, a_id: str, b_id: str, weight: float) -> None:
        # Mem mirror
        if a_id and b_id:
            key = (a_id, b_id) if a_id < b_id else (b_id, a_id)
            self._mem_co_pairs[key] = float(weight)
            self.stats_counters["writes_co_activations"] += 1
        if not self._connected:
            return
        try:
            with self._driver.session() as s:
                s.run(
                    """
                    MERGE (a:Cluster {id: $a})
                    MERGE (b:Cluster {id: $b})
                    MERGE (a)-[r:CO_ACTIVATED]->(b)
                    SET r.weight = $w, r.ts = $ts
                    """,
                    a=a_id, b=b_id, w=float(weight), ts=time.time(),
                )
        except Exception as e:
            self.stats_counters["errors"] += 1
            logger.debug(f"[decision-graph] upsert_co_activation failed: {e}")

    # ── Query ──────────────────────────────────────────────────────────

    @staticmethod
    def _entscheidung_teil(
        zeilen: List[Dict[str, Any]],
        nodes: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
    ) -> int:
        """Haengt Satz, Entscheidung, Bereich und ihre Kanten an (Cytoscape-Form):
        Satz -entschieden_durch-> Entscheidung -waehlt-> Bereich, Entscheidung -fuehrt_zu->
        Plan. Die Kante zum Plan nur, wenn der Plan schon im Bild ist (sonst zeigt sie ins
        Leere). Gibt die Anzahl der Entscheidungen zurueck."""
        from core.entscheidung_graph import ausgang_aus, beschriftung, etage_aus

        vorhanden = {n["data"]["id"] for n in nodes}
        bereiche = set()
        for z in zeilen:
            eid = z.get("eid") or z.get("id")
            if not eid or eid in vorhanden:
                continue
            trace_id = z.get("trace_id") or (eid[4:] if str(eid).startswith("ent_") else None)
            if trace_id:
                sid = f"satz:{trace_id}"
                text = z.get("text") if isinstance(z.get("text"), str) else ""
                if sid not in vorhanden:
                    nodes.append({"data": {
                        "id": sid,
                        "label": (text[:36] or "Satz"),
                        "type": "satz",
                        "intent": text,
                        "trace_id": trace_id,
                        "reiter": z.get("reiter") or "",
                        "laenge": z.get("laenge"),
                        "ts": z.get("ts") or 0,
                    }})
                    vorhanden.add(sid)
                edges.append({"data": {"id": f"entschieden_{eid}", "source": sid, "target": eid,
                                       "type": "entschieden_durch"}})
            nodes.append({"data": {
                "id": eid,
                "label": beschriftung(z.get("stufe") or z.get("weg"), z.get("faehigkeit"),
                                      z.get("schritte"))[:48],
                "type": "entscheidung",
                "faehigkeit": z.get("faehigkeit") or "",
                "schritte": z.get("schritte"),
                "ok": z.get("ok") if isinstance(z.get("ok"), bool) else None,
                "weg": z.get("weg") or "",
                "stufe": z.get("stufe") or "",
                # Etagen-Ansicht: entscheidende Etage und Ausgang, aus Stufe/Weg/ok abgeleitet.
                "etage": etage_aus(z.get("stufe"), z.get("weg")),
                "ausgang": ausgang_aus(z.get("weg"), z.get("ok")),
                # Baustufe B: der Weg durch die Etagen mit Dauer je Stufe (leer bei alten Saetzen).
                **DecisionGraph._stufen_listen(z),
                # Schritt 2b-0: was das Gehirn ueber den Satz wusste (None = nicht erfasst).
                **DecisionGraph._wusste(z),
                # Messlatte: Urteil des Betreibers ("richtig"/"falsch"/"") und Soll-Bereich.
                "urteil": z.get("urteil") if z.get("urteil") in ("richtig", "falsch") else "",
                "soll_bereich": z.get("soll_bereich") or "",
                # Rueckmeldung an den Nutzer (01.12.2026); ausserhalb der Ansicht nur die Laenge.
                "rueckmeldung": z.get("rueckmeldung") if isinstance(z.get("rueckmeldung"), str) else "",
                "rueckmeldung_laenge": z.get("rueckmeldung_laenge"),
                "reiter": z.get("reiter") or "",
                "bereich_quelle": z.get("bereich_quelle") or "",
                "dauer_ms": z.get("dauer_ms"),
                "ts": z.get("ts") or 0,
            }})
            vorhanden.add(eid)
            bereich = z.get("bereich")
            if bereich:
                bid = f"bereich:{bereich}"
                if bid not in vorhanden and bid not in bereiche:
                    nodes.append({"data": {"id": bid, "label": str(bereich)[:24], "type": "bereich"}})
                    bereiche.add(bid)
                edges.append({"data": {"id": f"waehlt_{eid}", "source": eid, "target": bid,
                                       "type": "waehlt"}})
            plan_id = z.get("plan_id")
            if plan_id and plan_id in vorhanden:
                edges.append({"data": {"id": f"fuehrtzu_{eid}", "source": eid, "target": plan_id,
                                       "type": "fuehrt_zu"}})
        return len(zeilen)

    def _query_subgraph_mem(self, limit: int, min_activation: float) -> Dict[str, Any]:
        """Phase 9 — in-memory subgraph for when Neo4j is offline.
        Same Cytoscape shape as query_subgraph()."""
        nodes: List[Dict[str, Any]] = []
        edges: List[Dict[str, Any]] = []
        # Active clusters
        active_clusters = [
            c for c in self._mem_clusters.values()
            if c.get("activation", 0) >= min_activation
        ]
        active_clusters.sort(key=lambda c: -c.get("activation", 0))
        for c in active_clusters[:limit]:
            nodes.append({
                "data": {
                    "id": c["id"],
                    "label": c.get("label") or c["id"],
                    "type": "cluster",
                    "activation": c.get("activation", 0.0),
                    "topic": c.get("topic", ""),
                    "size": int(c.get("member_count") or 0),
                    "fire_count": int(c.get("fire_count") or 0),
                }
            })
        for d in list(self._mem_dispatches.values())[-50:]:
            nodes.append({
                "data": {
                    "id": d["id"],
                    "label": (d.get("capability") or "?")[:24],
                    "type": "dispatch",
                    "ok": bool(d.get("ok")),
                    "capability": d.get("capability") or "",
                    "target": d.get("target") or "",
                    "summary": (d.get("summary") or "")[:120],
                    "ts": d.get("ts") or 0,
                }
            })
        for p in list(self._mem_plans.values())[-30:]:
            nodes.append({
                "data": {
                    "id": p["id"],
                    "label": (p.get("intent") or p["id"])[:36],
                    "type": "plan",
                    "ok": bool(p.get("ok")),
                    "hop_count": int(p.get("hop_count") or 0),
                    "reward_score": float(p.get("reward_score") or 0.0),
                    "ts": p.get("ts") or 0,
                }
            })
        for h in list(self._mem_hops.values())[-200:]:
            nodes.append({
                "data": {
                    "id": h["id"],
                    "label": (h.get("capability") or h.get("step_id") or "?")[:18],
                    "type": "hop",
                    "ok": bool(h.get("ok")),
                    "capability": h.get("capability") or "",
                    "target": h.get("target") or "",
                    "elapsed_s": float(h.get("elapsed_s") or 0.0),
                }
            })
        for tc in list(self._mem_tool_calls.values())[-300:]:
            nodes.append({
                "data": {
                    "id": tc["id"],
                    "label": (tc.get("tool") or "?")[:14],
                    "type": "toolcall",
                    "tool": tc.get("tool") or "",
                    "kind": tc.get("tool_kind") or "other",
                    "mcp_server": tc.get("mcp_server") or "",
                    "elapsed_ms": float(tc.get("elapsed_ms") or 0.0),
                    "input_preview": (tc.get("input_json") or "")[:160],
                    "result_preview": (tc.get("result_json") or "")[:160],
                    "approval_status": tc.get("approval_status") or "none",
                    "risk_level": tc.get("risk_level") or "none",
                    "incomplete": bool(tc.get("incomplete") or False),
                }
            })
        # Edges
        for f in self._mem_fired[-100:]:
            edges.append({
                "data": {
                    "id": f"fired_{f['source']}_{f['target']}",
                    "source": f["source"], "target": f["target"],
                    "type": "fired",
                }
            })
        for (a, b), w in list(self._mem_co_pairs.items())[:200]:
            if w < 0.1:
                continue
            edges.append({
                "data": {
                    "id": f"coact_{a}_{b}",
                    "source": a, "target": b,
                    "type": "co_activated",
                    "weight": float(w),
                }
            })
        for h in self._mem_hops.values():
            edges.append({
                "data": {
                    "id": f"hashop_{h['plan_id']}_{h['id']}",
                    "source": h["plan_id"], "target": h["id"],
                    "type": "has_hop",
                }
            })
        for ut in self._mem_used_tool[-300:]:
            edges.append({
                "data": {
                    "id": f"usedtool_{ut['source']}_{ut['target']}",
                    "source": ut["source"], "target": ut["target"],
                    "type": "used_tool",
                    "seq": int(ut.get("seq") or 0),
                }
            })
        entscheidungen = self._entscheidung_teil(list(self._mem_entscheidungen)[-50:], nodes, edges)
        return {
            "connected": True,
            "neo4j_connected": False,  # Hint that this is mem-only
            "nodes": nodes,
            "edges": edges,
            "stats": {
                "clusters": len(active_clusters),
                "dispatches": len(self._mem_dispatches),
                "plans": len(self._mem_plans),
                "hops": len(self._mem_hops),
                "tool_calls": len(self._mem_tool_calls),
                "entscheidungen": entscheidungen,
            },
        }

    def query_subgraph(
        self,
        limit: int = 200,
        min_activation: float = 0.05,
    ) -> Dict[str, Any]:
        """Return the active subgraph for visualisation. Filters out cold
        clusters + ancient nodes so the UI stays readable.

        Phase 9 fix — when Neo4j is offline, falls back to in-memory
        mirror so the UI still sees decisions that were made."""
        if not self._connected:
            return self._query_subgraph_mem(limit, min_activation)

        try:
            with self._driver.session() as s:
                # Active clusters
                clusters = s.run(
                    """
                    MATCH (c:Cluster)
                    WHERE c.activation >= $min_act
                    RETURN c.id AS id, c.label AS label,
                           c.activation AS activation,
                           c.dominant_topic AS topic,
                           c.member_count AS member_count,
                           c.fire_count AS fire_count,
                           c.last_fired_ts AS last_fired_ts
                    ORDER BY c.activation DESC LIMIT $limit
                    """,
                    min_act=float(min_activation), limit=int(limit),
                ).data()

                # Recent dispatches (last 24h)
                cutoff = time.time() - 86400
                dispatches = s.run(
                    """
                    MATCH (d:Dispatch)
                    WHERE d.ts >= $cutoff
                    RETURN d.id AS id, d.capability AS capability,
                           d.target AS target, d.ok AS ok,
                           d.summary AS summary, d.ts AS ts
                    ORDER BY d.ts DESC LIMIT 50
                    """,
                    cutoff=float(cutoff),
                ).data()

                # Recent plans (last 24h)
                plans = s.run(
                    """
                    MATCH (p:Plan)
                    WHERE p.ts >= $cutoff
                    RETURN p.id AS id, p.intent AS intent,
                           p.ok AS ok, p.hop_count AS hop_count,
                           p.reward_score AS reward_score, p.ts AS ts
                    ORDER BY p.ts DESC LIMIT 30
                    """,
                    cutoff=float(cutoff),
                ).data()

                # Recent hops belonging to those plans
                hops = s.run(
                    """
                    MATCH (p:Plan)-[:HAS_HOP]->(h:Hop)
                    WHERE p.ts >= $cutoff
                    RETURN h.id AS id, h.step_id AS step_id,
                           h.plan_id AS plan_id, h.capability AS capability,
                           h.target AS target, h.ok AS ok,
                           h.elapsed_s AS elapsed_s
                    LIMIT 200
                    """,
                    cutoff=float(cutoff),
                ).data()

                # Phase 9.0.2 — ToolCalls of recent hops
                tool_calls = s.run(
                    """
                    MATCH (p:Plan)-[:HAS_HOP]->(h:Hop)-[:USED_TOOL]->(tc:ToolCall)
                    WHERE p.ts >= $cutoff
                    RETURN tc.id AS id, tc.tool AS tool, tc.seq AS seq,
                           tc.elapsed_ms AS elapsed_ms,
                           tc.tool_kind AS kind,
                           tc.mcp_server AS mcp_server,
                           tc.input_json AS input_json,
                           tc.result_json AS result_json,
                           tc.approval_status AS approval_status,
                           tc.risk_level AS risk_level,
                           tc.incomplete AS incomplete
                    LIMIT 300
                    """,
                    cutoff=float(cutoff),
                ).data()

                # Edges
                fired = s.run(
                    """
                    MATCH (c:Cluster)-[r:FIRED]->(d:Dispatch)
                    WHERE r.ts >= $cutoff
                    RETURN c.id AS source, d.id AS target, r.ts AS ts
                    """, cutoff=float(cutoff),
                ).data()
                co_acts = s.run(
                    """
                    MATCH (a:Cluster)-[r:CO_ACTIVATED]->(b:Cluster)
                    WHERE r.weight >= 0.1
                    RETURN a.id AS source, b.id AS target,
                           r.weight AS weight
                    """,
                ).data()
                has_hop = s.run(
                    """
                    MATCH (p:Plan)-[:HAS_HOP]->(h:Hop)
                    WHERE p.ts >= $cutoff
                    RETURN p.id AS source, h.id AS target
                    LIMIT 200
                    """, cutoff=float(cutoff),
                ).data()
                used_tool = s.run(
                    """
                    MATCH (p:Plan)-[:HAS_HOP]->(h:Hop)-[r:USED_TOOL]->(tc:ToolCall)
                    WHERE p.ts >= $cutoff
                    RETURN h.id AS source, tc.id AS target, r.seq AS seq
                    LIMIT 300
                    """, cutoff=float(cutoff),
                ).data()
                # Routing-Papier 24.11.2026: die Entscheidungen je Satz.
                entscheidung_zeilen = s.run(
                    """
                    MATCH (s:Satz)-[:ENTSCHIEDEN_DURCH]->(e:Entscheidung)
                    WHERE e.ts >= $cutoff
                    OPTIONAL MATCH (e)-[:WAEHLT]->(b:Bereich)
                    OPTIONAL MATCH (e)-[:FUEHRT_ZU]->(p:Plan)
                    RETURN e.id AS eid, e.weg AS weg, e.stufe AS stufe, e.ok AS ok,
                           e.dauer_ms AS dauer_ms, e.bereich_quelle AS bereich_quelle,
                           e.ts AS ts, s.reiter AS reiter, b.id AS bereich, p.id AS plan_id,
                           s.id AS trace_id, s.text AS text, s.laenge AS laenge,
                           e.faehigkeit AS faehigkeit, e.schritte AS schritte,
                           e.stufen_etage AS stufen_etage, e.stufen_station AS stufen_station,
                           e.stufen_ms AS stufen_ms,
                           e.urteil AS urteil, e.soll_bereich AS soll_bereich,
                           e.wusste AS wusste, e.eingabe_art AS eingabe_art,
                           e.kontext_hinweise AS kontext_hinweise,
                           e.rueckmeldung AS rueckmeldung,
                           e.rueckmeldung_laenge AS rueckmeldung_laenge
                    ORDER BY e.ts DESC LIMIT 50
                    """, cutoff=float(cutoff),
                ).data()

            # Cytoscape format
            nodes: List[Dict[str, Any]] = []
            for c in clusters:
                nodes.append({
                    "data": {
                        "id": c["id"],
                        "label": c.get("label") or c["id"],
                        "type": "cluster",
                        "activation": c.get("activation", 0.0),
                        "topic": c.get("topic") or "",
                        "size": int(c.get("member_count") or 0),
                        "fire_count": int(c.get("fire_count") or 0),
                    }
                })
            for d in dispatches:
                nodes.append({
                    "data": {
                        "id": d["id"],
                        "label": (d.get("capability") or "?")[:24],
                        "type": "dispatch",
                        "ok": bool(d.get("ok")),
                        "capability": d.get("capability") or "",
                        "target": d.get("target") or "",
                        "summary": (d.get("summary") or "")[:120],
                        "ts": d.get("ts") or 0,
                    }
                })
            for p in plans:
                nodes.append({
                    "data": {
                        "id": p["id"],
                        "label": (p.get("intent") or p["id"])[:36],
                        "type": "plan",
                        "ok": bool(p.get("ok")),
                        "hop_count": int(p.get("hop_count") or 0),
                        "reward_score": float(p.get("reward_score") or 0.0),
                        "ts": p.get("ts") or 0,
                    }
                })
            for h in hops:
                nodes.append({
                    "data": {
                        "id": h["id"],
                        "label": (h.get("capability") or h.get("step_id") or "?")[:18],
                        "type": "hop",
                        "ok": bool(h.get("ok")),
                        "capability": h.get("capability") or "",
                        "target": h.get("target") or "",
                        "elapsed_s": float(h.get("elapsed_s") or 0.0),
                    }
                })
            for tc in tool_calls:
                nodes.append({
                    "data": {
                        "id": tc["id"],
                        "label": (tc.get("tool") or "?")[:14],
                        "type": "toolcall",
                        "tool": tc.get("tool") or "",
                        "kind": tc.get("kind") or "other",
                        "mcp_server": tc.get("mcp_server") or "",
                        "elapsed_ms": float(tc.get("elapsed_ms") or 0.0),
                        "input_preview": (tc.get("input_json") or "")[:160],
                        "result_preview": (tc.get("result_json") or "")[:160],
                        "approval_status": tc.get("approval_status") or "none",
                        "risk_level": tc.get("risk_level") or "none",
                        "incomplete": bool(tc.get("incomplete") or False),
                    }
                })

            edges: List[Dict[str, Any]] = []
            for f in fired:
                edges.append({
                    "data": {
                        "id": f"fired_{f['source']}_{f['target']}",
                        "source": f["source"], "target": f["target"],
                        "type": "fired",
                    }
                })
            for ca in co_acts:
                edges.append({
                    "data": {
                        "id": f"coact_{ca['source']}_{ca['target']}",
                        "source": ca["source"], "target": ca["target"],
                        "type": "co_activated",
                        "weight": float(ca.get("weight") or 0.0),
                    }
                })
            for hh in has_hop:
                edges.append({
                    "data": {
                        "id": f"hashop_{hh['source']}_{hh['target']}",
                        "source": hh["source"], "target": hh["target"],
                        "type": "has_hop",
                    }
                })
            for ut in used_tool:
                edges.append({
                    "data": {
                        "id": f"usedtool_{ut['source']}_{ut['target']}",
                        "source": ut["source"], "target": ut["target"],
                        "type": "used_tool",
                        "seq": int(ut.get("seq") or 0),
                    }
                })
            entscheidungen = self._entscheidung_teil(entscheidung_zeilen, nodes, edges)

            return {
                "connected": True,
                "neo4j_connected": True,  # die Ansicht zeigt "Neo4j verbunden" nur hierauf
                "nodes": nodes,
                "edges": edges,
                "stats": {
                    "clusters": len(clusters),
                    "dispatches": len(dispatches),
                    "plans": len(plans),
                    "hops": len(hops),
                    "entscheidungen": entscheidungen,
                },
            }
        except Exception as e:
            logger.warning(f"[decision-graph] query_subgraph failed: {e}")
            return {"connected": True, "neo4j_connected": True, "abfrage_fehler": True,
                    "nodes": [], "edges": [], "error": str(e)}

    def stats(self) -> Dict[str, Any]:
        out = {
            "connected": self._connected,
            "uri": NEO4J_URI,
            "connect_error": self._connect_error,
            **self.stats_counters,
        }
        if not self._connected:
            return out
        try:
            with self._driver.session() as s:
                rec = s.run(
                    """
                    OPTIONAL MATCH (c:Cluster) WITH count(c) AS clusters
                    OPTIONAL MATCH (t:Thought) WITH clusters, count(t) AS thoughts
                    OPTIONAL MATCH (p:Plan) WITH clusters, thoughts, count(p) AS plans
                    OPTIONAL MATCH (h:Hop) WITH clusters, thoughts, plans, count(h) AS hops
                    OPTIONAL MATCH (d:Dispatch) WITH clusters, thoughts, plans, hops, count(d) AS dispatches
                    RETURN clusters, thoughts, plans, hops, dispatches
                    """
                ).single()
                if rec:
                    out["counts"] = {
                        "clusters": rec["clusters"],
                        "thoughts": rec["thoughts"],
                        "plans": rec["plans"],
                        "hops": rec["hops"],
                        "dispatches": rec["dispatches"],
                    }
        except Exception as e:
            out["count_error"] = str(e)
        return out

    # ── Messlatte (core/urteil.py, Gehirn-Plan Schritt 1) ───────────────────────────────

    _LESE_FELDER = ("ts", "weg", "stufe", "ok", "dauer_ms", "bereich", "bereich_quelle", "reiter",
                    "faehigkeit", "schritte", "text")

    def entscheidung_lesen(self, trace_id: str) -> Optional[Dict[str, Any]]:
        """Die Entscheidung zu einem Satz (mit Satzanfang) fuer den lokalen Katalog der Messlatte,
        ``None`` wenn unbekannt. Erst der Spiegel, dann Neo4j. Wirft nie."""
        eid = f"ent_{trace_id}"
        for w in reversed(list(self._mem_entscheidungen)):
            if w.get("eid") == eid:
                return {k: w.get(k) for k in self._LESE_FELDER}
        if not self._connected:
            return None
        try:
            with self._driver.session() as s:
                rec = s.run(
                    """
                    MATCH (s:Satz)-[:ENTSCHIEDEN_DURCH]->(e:Entscheidung {id: $eid})
                    OPTIONAL MATCH (e)-[:WAEHLT]->(b:Bereich)
                    RETURN e.ts AS ts, e.weg AS weg, e.stufe AS stufe, e.ok AS ok,
                           e.dauer_ms AS dauer_ms, b.id AS bereich,
                           e.bereich_quelle AS bereich_quelle, s.reiter AS reiter,
                           e.faehigkeit AS faehigkeit, e.schritte AS schritte, s.text AS text
                    LIMIT 1
                    """, eid=eid,
                ).single()
            return dict(rec) if rec else None
        except Exception as e:
            self.stats_counters["errors"] += 1
            logger.debug(f"[decision-graph] entscheidung_lesen failed: {type(e).__name__}")
            return None

    def urteil_setzen(self, trace_id: str, urteil: str, soll_bereich: Optional[str] = None) -> bool:
        """Urteil des Betreibers am Entscheidungsknoten, nur zur Anzeige (die Quelle ist die
        Datei in core/urteil.py). Legt keinen Knoten an. True = Neo4j hat bestaetigt."""
        eid = f"ent_{trace_id}"
        for w in self._mem_entscheidungen:
            if w.get("eid") == eid:
                w["urteil"], w["soll_bereich"] = urteil or "", soll_bereich
        if not self._connected:
            return False
        try:
            with self._driver.session() as s:
                s.run(
                    "MATCH (e:Entscheidung {id: $eid}) "
                    "SET e.urteil = $urteil, e.soll_bereich = $soll, e.urteil_ts = $ts",
                    eid=eid, urteil=urteil or "", soll=soll_bereich, ts=time.time(),
                ).consume()
            return True
        except Exception as e:
            self.stats_counters["errors"] += 1
            logger.debug(f"[decision-graph] urteil_setzen failed: {type(e).__name__}")
            return False

    # ── Etagen-Ansicht: Zeilen je Satz und der Baum eines Satzes (Entwurf 01.12.2026) ─────
    # Die alte Abfrage (query_subgraph) liefert hoechstens die 50 neuesten Saetze der letzten
    # 24 Stunden. Ein Weg, an dem viele Saetze scheitern, sah dadurch kleiner aus, als er ist.

    _ETAGEN_CYPHER = """
        MATCH (s:Satz)-[:ENTSCHIEDEN_DURCH]->(e:Entscheidung)
        WHERE e.ts >= $seit
        WITH s, e ORDER BY e.ts DESC LIMIT $limit
        OPTIONAL MATCH (e)-[:WAEHLT]->(b:Bereich)
        WITH s, e, head(collect(b.id)) AS bereich
        OPTIONAL MATCH (e)-[:FUEHRT_ZU]->(p:Plan)
        WITH s, e, bereich, head(collect(p)) AS p
        OPTIONAL MATCH (p)-[:HAS_HOP]->(h:Hop)
        WITH s, e, bereich, p, count(h) AS hop_anzahl, sum(h.elapsed_s) AS hop_s
        RETURN s.id AS trace_id, e.ts AS ts, s.reiter AS reiter, s.laenge AS laenge, s.text AS text,
               e.weg AS weg, e.stufe AS stufe, e.ok AS ok, e.dauer_ms AS dauer_ms,
               bereich, e.bereich_quelle AS bereich_quelle,
               e.faehigkeit AS faehigkeit, e.schritte AS schritte,
               e.stufen_etage AS stufen_etage, e.stufen_station AS stufen_station,
               e.stufen_ms AS stufen_ms,
               e.urteil AS urteil, e.soll_bereich AS soll_bereich,
               e.wusste AS wusste, e.eingabe_art AS eingabe_art,
               e.kontext_hinweise AS kontext_hinweise,
               e.rueckmeldung AS rueckmeldung, e.rueckmeldung_laenge AS rueckmeldung_laenge,
               e.bereich_stand AS bereich_stand,
               p.id AS plan_id, hop_anzahl, hop_s
        ORDER BY ts DESC
        """
    # Freigabe-Staende der Werkzeugaufrufe werden hier nicht geholt: im Graph gibt es keinen
    # einzigen Werkzeugaufruf (gezaehlt am 01.12.2026, die Kante USED_TOOL existiert nicht).
    _ETAGEN_ZAHL_CYPHER = """
        MATCH (s:Satz)-[:ENTSCHIEDEN_DURCH]->(e:Entscheidung)
        WHERE e.ts >= $seit
        RETURN count(e) AS n
        """

    @staticmethod
    def _etagen_zeile(z: Dict[str, Any], hop_anzahl: Any, hop_s: Any) -> Dict[str, Any]:
        """Eine Zeile der Etagen-Ansicht, immer mit denselben Schluesseln."""
        from core.entscheidung_graph import ausgang_aus, etage_aus

        def ganze(wert: Any) -> Optional[int]:
            return int(wert) if isinstance(wert, (int, float)) and not isinstance(wert, bool) else None

        ok = z.get("ok") if isinstance(z.get("ok"), bool) else None
        weg, stufe = str(z.get("weg") or ""), str(z.get("stufe") or "")
        anzahl = ganze(hop_anzahl) or 0
        return {
            "trace_id": str(z.get("trace_id") or ""),
            "ts": float(z.get("ts") or 0),
            "reiter": z.get("reiter") or None,
            "laenge": ganze(z.get("laenge")),
            "text": z.get("text") if isinstance(z.get("text"), str) and z.get("text") else None,
            "weg": weg,
            "stufe": stufe,
            "etage": etage_aus(stufe, weg),
            "ausgang": ausgang_aus(weg, ok),
            "ok": ok,
            "dauer_ms": ganze(z.get("dauer_ms")),
            "bereich": z.get("bereich") or None,
            "bereich_quelle": str(z.get("bereich_quelle") or ""),
            "faehigkeit": str(z.get("faehigkeit") or ""),
            "schritte": ganze(z.get("schritte")) or 0,
            **DecisionGraph._stufen_listen(z),
            "urteil": z.get("urteil") if z.get("urteil") in ("richtig", "falsch") else "",
            "soll_bereich": str(z.get("soll_bereich") or ""),
            **DecisionGraph._wusste(z),
            "rueckmeldung": (z.get("rueckmeldung")
                             if isinstance(z.get("rueckmeldung"), str) and z.get("rueckmeldung") else None),
            "rueckmeldung_laenge": ganze(z.get("rueckmeldung_laenge")),
            "plan_id": z.get("plan_id") or None,
            # Baustufe B: Stand des Bereichs aus der zuletzt begonnenen Bereichs-Spur ("" = keine).
            "bereich_stand": z.get("bereich_stand") if z.get("bereich_stand") in _SPUR_STAENDE else "",
            "hop_anzahl": anzahl,
            "hop_ms": (int(round(float(hop_s) * 1000))
                       if anzahl and isinstance(hop_s, (int, float)) and not isinstance(hop_s, bool) else None),
        }

    def etagen_zeilen(self, seit_ts: float, limit: int = 2000) -> Dict[str, Any]:
        """Je Satz mit Entscheidung eine Zeile, neueste zuerst, mit Satzanfang und Rueckmeldung
        (die Route blendet beides ausserhalb der Ansicht aus).

        ``{"quelle": "neo4j" | "spiegel", "gesamt": Anzahl im Fenster oder None, "zeilen": [...]}``.
        Verbunden und die Abfrage scheitert: wirft - die Ansicht soll den Fehler zeigen und nicht
        still die hoechstens 200 Saetze des Spiegels fuer alles halten. Nicht verbunden: Spiegel,
        ``gesamt`` ist dann unbekannt."""
        limit = max(1, min(int(limit), 5000))
        if self._connected:
            try:
                with self._driver.session() as s:
                    roh = s.run(self._ETAGEN_CYPHER, seit=float(seit_ts), limit=limit).data()
                    gesamt = s.run(self._ETAGEN_ZAHL_CYPHER, seit=float(seit_ts)).single()["n"]
            except Exception:
                self.stats_counters["errors"] += 1
                raise
            zeilen = [self._etagen_zeile(z, z.get("hop_anzahl"), z.get("hop_s")) for z in roh]
            return {"quelle": "neo4j", "gesamt": int(gesamt), "zeilen": zeilen}
        hops: Dict[str, List[float]] = {}
        for h in list(self._mem_hops.values()):
            hops.setdefault(str(h.get("plan_id")), []).append(float(h.get("elapsed_s") or 0.0))
        zeilen = []
        for w in list(self._mem_entscheidungen):
            if (w.get("ts") or 0) < seit_ts:
                continue
            dauern = hops.get(str(w.get("plan_id")), []) if w.get("plan_id") else []
            mit_stand = dict(w, bereich_stand=self._stand_im_spiegel(str(w.get("trace_id") or "")))
            zeilen.append(self._etagen_zeile(mit_stand, len(dauern), sum(dauern) if dauern else None))
        zeilen.sort(key=lambda z: z["ts"], reverse=True)
        return {"quelle": "spiegel", "gesamt": None, "zeilen": zeilen[:limit]}

    _SATZ_CYPHER = """
        MATCH (s:Satz {id: $trace_id})-[:ENTSCHIEDEN_DURCH]->(e:Entscheidung)
        OPTIONAL MATCH (e)-[:WAEHLT]->(b:Bereich)
        WITH s, e, head(collect(b.id)) AS bereich
        OPTIONAL MATCH (e)-[:FUEHRT_ZU]->(p:Plan)
        WITH s, e, bereich, head(collect(p)) AS p
        RETURN s.id AS trace_id, e.ts AS ts, s.reiter AS reiter, s.laenge AS laenge, s.text AS text,
               e.weg AS weg, e.stufe AS stufe, e.ok AS ok, e.dauer_ms AS dauer_ms,
               bereich, e.bereich_quelle AS bereich_quelle,
               e.faehigkeit AS faehigkeit, e.schritte AS schritte,
               e.stufen_etage AS stufen_etage, e.stufen_station AS stufen_station,
               e.stufen_ms AS stufen_ms,
               e.urteil AS urteil, e.soll_bereich AS soll_bereich,
               e.wusste AS wusste, e.eingabe_art AS eingabe_art,
               e.kontext_hinweise AS kontext_hinweise,
               e.rueckmeldung AS rueckmeldung, e.rueckmeldung_laenge AS rueckmeldung_laenge,
               e.bereich_stand AS bereich_stand,
               p.id AS plan_id, p.ok AS plan_ok, p.hop_count AS plan_hop_count, p.ts AS plan_ts
        LIMIT 1
        """
    # Eingabe und Ergebnis der Werkzeugaufrufe (input_json, result_json) werden nie gelesen.
    _SATZ_SCHRITTE_CYPHER = """
        MATCH (p:Plan {id: $plan_id})-[:HAS_HOP]->(h:Hop)
        OPTIONAL MATCH (h)-[r:USED_TOOL]->(tc:ToolCall)
        WITH h, r, tc ORDER BY r.seq
        RETURN h.step_id AS step_id, h.capability AS capability, h.target AS target, h.ok AS ok,
               h.elapsed_s AS elapsed_s,
               collect(CASE WHEN tc IS NULL THEN null ELSE {
                   tool: tc.tool, kind: tc.tool_kind, mcp_server: tc.mcp_server,
                   elapsed_ms: tc.elapsed_ms, incomplete: tc.incomplete,
                   approval_status: tc.approval_status, risk_level: tc.risk_level} END) AS werkzeuge
        """

    @staticmethod
    def _schritt_rang(step_id: Any) -> tuple:
        """Reihenfolge der Schritte: nach der Zahl in der Kennung (s2 vor s10), dann nach Namen."""
        text = str(step_id or "")
        ziffern = "".join(c for c in text if c.isdigit())
        return (int(ziffern) if ziffern else 10 ** 9, text)

    @staticmethod
    def _werkzeug(w: Dict[str, Any]) -> Dict[str, Any]:
        dauer = w.get("elapsed_ms")
        return {
            "tool": str(w.get("tool") or ""),
            "kind": str(w.get("kind") or w.get("tool_kind") or ""),
            "mcp_server": str(w.get("mcp_server") or ""),
            "elapsed_ms": float(dauer) if isinstance(dauer, (int, float)) and not isinstance(dauer, bool) else None,
            "incomplete": bool(w.get("incomplete") or False),
            "approval_status": str(w.get("approval_status") or "none"),
            "risk_level": str(w.get("risk_level") or "none"),
        }

    @classmethod
    def _schritt(cls, h: Dict[str, Any], werkzeuge: List[Dict[str, Any]]) -> Dict[str, Any]:
        dauer = h.get("elapsed_s")
        return {
            "step_id": str(h.get("step_id") or ""),
            "capability": str(h.get("capability") or ""),
            "target": str(h.get("target") or ""),
            "ok": h.get("ok") if isinstance(h.get("ok"), bool) else None,
            "elapsed_s": float(dauer) if isinstance(dauer, (int, float)) and not isinstance(dauer, bool) else None,
            "werkzeuge": [cls._werkzeug(w) for w in werkzeuge if isinstance(w, dict)],
        }

    @classmethod
    def _baum(cls, zeile_roh: Dict[str, Any], plan: Optional[Dict[str, Any]],
              schritte: List[Dict[str, Any]], spuren: Optional[List[Dict[str, Any]]] = None,
              spuren_gesamt: int = 0) -> Dict[str, Any]:
        schritte = sorted(schritte, key=lambda s: cls._schritt_rang(s.get("step_id")))
        dauern = [s["elapsed_s"] for s in schritte if isinstance(s.get("elapsed_s"), float)]
        zeile = cls._etagen_zeile(zeile_roh, len(schritte), sum(dauern) if dauern else None)
        if spuren:
            letzter = spuren[-1].get("stand")                # die zuletzt begonnene
            zeile["bereich_stand"] = letzter if letzter in _SPUR_STAENDE else ""
        return {
            "zeile": zeile,
            "plan": plan,
            "schritte": schritte,
            # Baustufe B: was der Agent des Bereichs getan hat (core/bereichs_spur.py).
            # None = der Bereich hat nichts zurueckgemeldet; sonst die Spuren nach Beginn.
            "bereichs_spur": spuren or None,
            # Wie viele Auftraege der Satz insgesamt hat; gezeigt werden die juengsten acht.
            "bereichs_spur_gesamt": max(int(spuren_gesamt or 0), len(spuren or [])),
        }

    def satz_baum(self, trace_id: str) -> Optional[Dict[str, Any]]:
        """Ein Satz mit Entscheidung, Plan, Schritten und Werkzeugaufrufen, ``None`` wenn
        unbekannt. Erst der Spiegel, dann Neo4j. Wirft bei einem Neo4j-Fehler."""
        trace_id = str(trace_id or "")
        if not trace_id:
            return None
        eid = f"ent_{trace_id}"
        for w in reversed(list(self._mem_entscheidungen)):
            if w.get("eid") != eid:
                continue
            plan_id = w.get("plan_id")
            mem_plan = self._mem_plans.get(plan_id) if plan_id else None
            plan = ({"id": plan_id, "ok": mem_plan.get("ok"), "hop_count": mem_plan.get("hop_count"),
                     "ts": mem_plan.get("ts")} if mem_plan else None)
            zu_hop: Dict[str, List[Dict[str, Any]]] = {}
            for kante in sorted(list(self._mem_used_tool), key=lambda k: int(k.get("seq") or 0)):
                aufruf = self._mem_tool_calls.get(kante.get("target"))
                if aufruf:
                    zu_hop.setdefault(str(kante.get("source")), []).append(aufruf)
            schritte = [self._schritt(h, zu_hop.get(str(h.get("id")), []))
                        for h in list(self._mem_hops.values()) if plan_id and h.get("plan_id") == plan_id]
            return self._baum(w, plan, schritte, *self._bereichs_spuren(trace_id))
        if not self._connected:
            return None
        try:
            with self._driver.session() as s:
                rec = s.run(self._SATZ_CYPHER, trace_id=trace_id).single()
                if not rec:
                    return None
                zeile = dict(rec)
                plan, schritte = None, []
                if zeile.get("plan_id"):
                    plan = {"id": zeile["plan_id"], "ok": zeile.get("plan_ok"),
                            "hop_count": zeile.get("plan_hop_count"), "ts": zeile.get("plan_ts")}
                    schritte = [self._schritt(h, h.get("werkzeuge") or [])
                                for h in s.run(self._SATZ_SCHRITTE_CYPHER, plan_id=zeile["plan_id"]).data()]
            return self._baum(zeile, plan, schritte, *self._bereichs_spuren(trace_id))
        except Exception:
            self.stats_counters["errors"] += 1
            raise

    # ── Bereichs-Spur (Entwurf 01.12.2026, Abschnitt 5.5): was der Agent des Bereichs tat ──
    #   (Entscheidung)-[:UEBERGIBT]->(Auftrag)-[:HAT_SCHRITT]->(Agentenschritt)
    # Geschrieben wird bei der Uebergabe (brain-core) und am Ende eines Auftrags (Nachfasser,
    # brain-loops). Deshalb liest brain-core die Spur aus Neo4j, nicht aus seinem Spiegel:
    # der kennt die Spuren des anderen Prozesses nicht.
    SPUREN_JE_SATZ = 8
    _SPUR_SCHREIBEN_CYPHER = """
        MERGE (e:Entscheidung {id: $eid})
        ON CREATE SET e.ts = $ts
        MERGE (a:Auftrag {id: $aid})
        WITH e, a, (a.stand IS NULL OR NOT $nur_neu) AS schreiben
        FOREACH (_ IN CASE WHEN schreiben THEN [1] ELSE [] END |
            SET a.trace_id = $trace_id, a.stand = $stand,
                a.bereich = CASE WHEN $bereich = '' THEN coalesce(a.bereich, '') ELSE $bereich END,
                a.agent = CASE WHEN $agent = '' THEN coalesce(a.agent, '') ELSE $agent END,
                a.quelle = CASE WHEN $gemeldet OR coalesce(a.quelle, '') = '' THEN $quelle ELSE a.quelle END,
                a.begonnen = $begonnen, a.beendet = $beendet,
                a.ergebnis = $ergebnis, a.ergebnis_laenge = $ergebnis_laenge,
                a.schritte_gemeldet = CASE WHEN $gemeldet THEN true ELSE coalesce(a.schritte_gemeldet, false) END,
                a.schritte_gesamt = CASE WHEN $gemeldet THEN $schritte_gesamt ELSE a.schritte_gesamt END,
                a.ts = $ts)
        MERGE (e)-[:UEBERGIBT]->(a)
        WITH e, a, schreiben
        OPTIONAL MATCH (a)-[:HAT_SCHRITT]->(alt:Agentenschritt) WHERE schreiben AND $gemeldet
        DETACH DELETE alt
        WITH DISTINCT e, a, schreiben
        FOREACH (s IN CASE WHEN schreiben AND $gemeldet THEN $schritte ELSE [] END |
            MERGE (n:Agentenschritt {id: a.id + '::' + toString(s.nr)})
            SET n.nr = s.nr, n.zeit = s.zeit, n.art = s.art, n.ok = s.ok,
                n.dauer_ms = s.dauer_ms, n.meldung = s.meldung
            MERGE (a)-[:HAT_SCHRITT]->(n))
        WITH e
        MATCH (e)-[:UEBERGIBT]->(x:Auftrag)
        WITH e, x ORDER BY coalesce(x.begonnen, x.ts) DESC
        WITH e, head(collect(x.stand)) AS letzter
        SET e.bereich_stand = letzter, e.bereich_stand_ts = $ts
        """
    _SPUR_LESEN_CYPHER = """
        MATCH (e:Entscheidung {id: $eid})-[:UEBERGIBT]->(alle:Auftrag)
        WITH e, count(alle) AS gesamt
        MATCH (e)-[:UEBERGIBT]->(a:Auftrag)
        WITH gesamt, a ORDER BY coalesce(a.begonnen, a.ts) DESC LIMIT 8
        OPTIONAL MATCH (a)-[:HAT_SCHRITT]->(s:Agentenschritt)
        WITH gesamt, a, s ORDER BY s.nr
        WITH gesamt, a, collect(CASE WHEN s IS NULL THEN null ELSE {
            nr: s.nr, zeit: s.zeit, art: s.art, ok: s.ok, dauer_ms: s.dauer_ms, meldung: s.meldung} END) AS schritte
        RETURN a.id AS auftrag_id, a.bereich AS bereich, a.agent AS agent, a.stand AS stand,
               a.quelle AS quelle, a.begonnen AS begonnen, a.beendet AS beendet,
               a.ergebnis AS ergebnis, a.ergebnis_laenge AS ergebnis_laenge,
               a.schritte_gemeldet AS gemeldet, a.schritte_gesamt AS schritte_gesamt, a.ts AS ts, schritte, gesamt
        ORDER BY coalesce(a.begonnen, a.ts) ASC
        """
    _SPUR_FELDER = ("auftrag_id", "bereich", "agent", "stand", "quelle", "begonnen", "beendet", "ergebnis",
                    "ergebnis_laenge", "schritte", "schritte_gesamt")

    @staticmethod
    def _spur_rang(spur: Dict[str, Any]) -> float:
        wert = spur.get("begonnen") if spur.get("begonnen") is not None else spur.get("ts")
        return float(wert) if isinstance(wert, (int, float)) and not isinstance(wert, bool) else 0.0

    def _spuren_im_spiegel(self, trace_id: str) -> Optional[List[Dict[str, Any]]]:
        je_auftrag = self._mem_spuren.get(trace_id)
        if not je_auftrag:
            return None
        spuren = sorted(list(je_auftrag.values()), key=self._spur_rang)[-self.SPUREN_JE_SATZ:]
        return [self._mit_herkunft({k: s.get(k) for k in self._SPUR_FELDER}) for s in spuren]

    @staticmethod
    def _mit_herkunft(spur: Dict[str, Any]) -> Dict[str, Any]:
        # Herkunft wird beim Lesen berechnet (core/bereichs_spur.herkunft), nie gespeichert.
        from core import bereichs_spur

        spur["herkunft"] = bereichs_spur.herkunft(spur)
        return spur

    def _stand_im_spiegel(self, trace_id: str) -> str:
        spuren = self._spuren_im_spiegel(trace_id)
        return spuren[-1]["stand"] if spuren else ""

    def upsert_bereichs_spur(self, trace_id: str, spur: Any, timeout_s: float = 2.0, *,
                             nur_neu: bool = False) -> bool:
        """Haengt eine Bereichs-Spur (core/bereichs_spur.spur) unter die Entscheidung des Satzes.
        Dieselbe ``auftrag_id`` noch einmal: Stand, Zeiten, Ergebnis und alle Schritte werden
        ersetzt; ein leerer Bereich oder Agent ersetzt keinen bekannten. Eine Spur ohne Liste
        (``schritte=None``, "nicht gemeldet") ersetzt keine schon gemeldeten Schritte: Schritte,
        ``schritte_gesamt`` und ``quelle`` der frueheren Meldung bleiben (Stand und Zeiten gelten
        trotzdem neu); nur eine Liste (auch eine leere) ersetzt sie. ``nur_neu`` (die
        Uebergabe): nur anlegen, nie ueberschreiben - sie laeuft im Hintergrund und kann nach dem
        Ende des Auftrags ankommen. True = Neo4j hat bestaetigt; False = nur im Spiegel oder
        nichts geschrieben. Wirft bei einem Neo4j-Fehler, damit der Aufrufer zaehlen kann."""
        trace_id = str(trace_id or "")
        if not trace_id or not isinstance(spur, dict) or not spur.get("auftrag_id"):
            return False
        jetzt = time.time()
        schritte = spur.get("schritte")
        stand = spur.get("stand") if spur.get("stand") in _SPUR_STAENDE else "offen"
        je_auftrag = self._mem_spuren.setdefault(trace_id, {})
        alt = je_auftrag.get(str(spur["auftrag_id"]))
        if alt is None or not nur_neu:
            neu = dict({k: spur.get(k) for k in self._SPUR_FELDER}, ts=jetzt, stand=stand)
            for feld in ("bereich", "agent"):
                if not neu.get(feld) and alt:
                    neu[feld] = alt.get(feld)
            if alt and not isinstance(schritte, list) and isinstance(alt.get("schritte"), list):
                for feld in ("schritte", "schritte_gesamt", "quelle"):
                    neu[feld] = alt.get(feld)
            je_auftrag[str(spur["auftrag_id"])] = neu
        self._mem_spuren.move_to_end(trace_id)
        while len(self._mem_spuren) > 200:
            self._mem_spuren.popitem(last=False)
        self.stats_counters["writes_spuren"] += 1
        if not self._connected:
            return False
        try:
            from neo4j import Query

            werte = {
                "eid": f"ent_{trace_id}", "trace_id": trace_id, "ts": jetzt,
                "aid": str(spur["auftrag_id"]), "bereich": spur.get("bereich") or "",
                "agent": spur.get("agent") or "", "stand": stand, "nur_neu": bool(nur_neu),
                "quelle": spur.get("quelle") or "", "begonnen": spur.get("begonnen"),
                "beendet": spur.get("beendet"), "ergebnis": spur.get("ergebnis"),
                "ergebnis_laenge": spur.get("ergebnis_laenge"),
                "gemeldet": isinstance(schritte, list), "schritte_gesamt": spur.get("schritte_gesamt"),
                "schritte": [s for s in (schritte or []) if isinstance(s, dict) and s.get("nr") is not None],
            }
            with self._driver.session() as s:
                s.run(Query(self._SPUR_SCHREIBEN_CYPHER, timeout=float(timeout_s)), **werte).consume()
            return True
        except Exception:
            self.stats_counters["errors"] += 1
            raise

    def bereichs_spuren(self, trace_id: str) -> Optional[List[Dict[str, Any]]]:
        """Die Bereichs-Spuren eines Satzes nach Beginn (die juengsten 8), ``None`` wenn es keine
        gibt. Verbunden: aus Neo4j (auch die Spuren des Nachfassers); sonst aus dem Spiegel.
        Wirft nie: ein Neo4j-Fehler wird gezaehlt und der Spiegel gefragt."""
        return self._bereichs_spuren(trace_id)[0]

    def _bereichs_spuren(self, trace_id: str) -> Tuple[Optional[List[Dict[str, Any]]], int]:
        """Wie ``bereichs_spuren``, dazu die Zahl aller Auftraege des Satzes."""
        trace_id = str(trace_id or "")
        if not trace_id:
            return None, 0
        if self._connected:
            try:
                with self._driver.session() as s:
                    zeilen = s.run(self._SPUR_LESEN_CYPHER, eid=f"ent_{trace_id}").data()
                spuren, gesamt = [], 0
                for z in zeilen:
                    spur = {k: z.get(k) for k in self._SPUR_FELDER}
                    spur["schritte"] = list(z.get("schritte") or []) if z.get("gemeldet") else None
                    spuren.append(self._mit_herkunft(spur))
                    if isinstance(z.get("gesamt"), int):
                        gesamt = max(gesamt, z["gesamt"])
                return spuren or None, max(gesamt, len(spuren))
            except Exception as e:
                self.stats_counters["errors"] += 1
                logger.debug(f"[decision-graph] bereichs_spuren failed: {type(e).__name__}")
        return self._spuren_im_spiegel(trace_id), len(self._mem_spuren.get(trace_id) or {})

    # Stufe 1: wie viele Auftraege im Fenster Schritte gemeldet haben - nur Bereich, Quelle und
    # Zahlen, kein Ergebnis und kein Text.
    _ABDECKUNG_CYPHER = """
        MATCH (a:Auftrag) WHERE coalesce(a.begonnen, a.ts) >= $seit
        RETURN coalesce(a.bereich, '') AS bereich, a.quelle AS quelle,
               a.schritte_gemeldet AS gemeldet, count(a) AS n
        """

    def spur_abdeckung(self, seit_ts: float) -> Dict[str, Any]:
        """Je Bereich: wie viele Auftraege (Beginn, sonst Schreibzeit >= ``seit_ts``) ihre Schritte
        beobachtet, aufgezeichnet oder nicht gemeldet haben (core/bereichs_spur.herkunft_aus).
        ``{"quelle": "neo4j" | "spiegel", "bereiche": [{bereich, auftraege, beobachtet,
        aufgezeichnet, nicht_gemeldet}]}``, nach Bereich sortiert; ein leerer Bereich heisst
        "unbekannt". Verbunden und die Abfrage scheitert: zaehlt den Fehler und wirft (wie
        ``etagen_zeilen``) - der Spiegel kennt die Spuren der Nachfass-Schleife nicht, seine Zahlen
        saehen plausibel aus und waeren falsch. Nicht verbunden: Spiegel."""
        from core import bereichs_spur

        seit = float(seit_ts)
        je_bereich: Dict[str, Dict[str, Any]] = {}

        def zaehlen(bereich: Any, quelle: Any, gemeldet: Any, n: int) -> None:
            name = bereich if isinstance(bereich, str) and bereich else "unbekannt"
            z = je_bereich.setdefault(name, {"bereich": name, "auftraege": 0, "beobachtet": 0,
                                             "aufgezeichnet": 0, "nicht_gemeldet": 0})
            z["auftraege"] += n
            z[bereichs_spur.herkunft_aus(quelle, gemeldet)] += n

        quelle_der_zahlen = "spiegel"
        if self._connected:
            from neo4j import Query

            try:
                with self._driver.session() as s:
                    zeilen = s.run(Query(self._ABDECKUNG_CYPHER, timeout=2.0), seit=seit).data()
                for z in zeilen:
                    zaehlen(z.get("bereich"), z.get("quelle"), z.get("gemeldet"), int(z.get("n") or 0))
                quelle_der_zahlen = "neo4j"
            except Exception as e:
                self.stats_counters["errors"] += 1
                logger.debug(f"[decision-graph] spur_abdeckung failed: {type(e).__name__}")
                raise
        if quelle_der_zahlen == "spiegel":
            for je_auftrag in list(self._mem_spuren.values()):
                for spur in list(je_auftrag.values()):
                    if self._spur_rang(spur) >= seit:
                        zaehlen(spur.get("bereich"), spur.get("quelle"),
                                isinstance(spur.get("schritte"), list), 1)
        return {"quelle": quelle_der_zahlen, "bereiche": [je_bereich[k] for k in sorted(je_bereich)]}

    _MESS_FELDER = ("ts", "weg", "stufe", "ok", "dauer_ms", "bereich", "stufen_etage", "stufen_ms")

    def entscheidungen_messlatte(self, seit_ts: float, limit: int = 5000) -> Dict[str, Any]:
        """Je Satz eine Zeile fuer die Zahlen der Messlatte, OHNE Satztext und ohne Kennung des
        Satzes. Ohne Neo4j aus dem Spiegel im Speicher. Gezaehlt werden Saetze mit Entscheidung,
        dieselbe Menge wie in ``etagen_zeilen`` (seit 01.12.2026; vorher alle Entscheidungen)."""
        if self._connected:
            try:
                with self._driver.session() as s:
                    zeilen = s.run(
                        """
                        MATCH (s:Satz)-[:ENTSCHIEDEN_DURCH]->(e:Entscheidung)
                        WHERE e.ts >= $seit
                        OPTIONAL MATCH (e)-[:WAEHLT]->(b:Bereich)
                        RETURN e.ts AS ts, e.weg AS weg, e.stufe AS stufe, e.ok AS ok,
                               e.dauer_ms AS dauer_ms, b.id AS bereich,
                               e.stufen_etage AS stufen_etage, e.stufen_ms AS stufen_ms
                        ORDER BY e.ts DESC LIMIT $limit
                        """, seit=float(seit_ts), limit=int(limit),
                    ).data()
                return {"quelle": "neo4j", "zeilen": zeilen}
            except Exception as e:
                self.stats_counters["errors"] += 1
                logger.debug(f"[decision-graph] entscheidungen_messlatte failed: {type(e).__name__}")
        zeilen = [{k: w.get(k) for k in self._MESS_FELDER}
                  for w in list(self._mem_entscheidungen) if (w.get("ts") or 0) >= seit_ts]
        return {"quelle": "spiegel", "zeilen": zeilen}

    _ZAHLEN_FELDER = ("ts", "weg", "stufe", "ok", "dauer_ms", "bereich", "reiter", "laenge",
                      "trace_id")

    def entscheidungen_zahlen(self, seit_ts: float, limit: int = 5000) -> Dict[str, Any]:
        """Je Satz eine Zeile fuer Zaehlungen (Blue Rose, core/blue_rose.py), OHNE Satztext:
        die Abfrage holt ``s.text`` gar nicht erst. Ohne Neo4j aus dem Spiegel im Speicher."""
        if self._connected:
            try:
                with self._driver.session() as s:
                    zeilen = s.run(
                        """
                        MATCH (s:Satz)-[:ENTSCHIEDEN_DURCH]->(e:Entscheidung)
                        WHERE e.ts >= $seit
                        OPTIONAL MATCH (e)-[:WAEHLT]->(b:Bereich)
                        RETURN e.ts AS ts, e.weg AS weg, e.stufe AS stufe, e.ok AS ok,
                               e.dauer_ms AS dauer_ms, b.id AS bereich, s.reiter AS reiter,
                               s.laenge AS laenge, s.id AS trace_id
                        ORDER BY e.ts DESC LIMIT $limit
                        """, seit=float(seit_ts), limit=int(limit),
                    ).data()
                return {"quelle": "neo4j", "zeilen": zeilen}
            except Exception as e:
                self.stats_counters["errors"] += 1
                logger.debug(f"[decision-graph] entscheidungen_zahlen failed: {type(e).__name__}")
        zeilen = [{k: w.get(k) for k in self._ZAHLEN_FELDER}
                  for w in list(self._mem_entscheidungen) if (w.get("ts") or 0) >= seit_ts]
        return {"quelle": "spiegel", "zeilen": zeilen}

    def prune(self, older_than_s: float = NODE_TTL_S) -> Dict[str, int]:
        """Drop ancient nodes so the graph doesn't grow forever."""
        if not self._connected:
            return {"pruned": 0}
        cutoff = time.time() - older_than_s
        pruned = 0
        try:
            with self._driver.session() as s:
                # Bereichs-Spur (Baustufe B): Auftraege tragen das Ergebnis, ihre Schritte die
                # Meldungen des Agenten. Beides ist Wortlaut und lebt nicht laenger als die
                # Entscheidung. Schritte haben keine eigene Zeit und gehen mit ihrem Auftrag.
                rec = s.run(
                    "MATCH (a:Auftrag) WHERE a.ts < $cutoff WITH a LIMIT 500 "
                    "OPTIONAL MATCH (a)-[:HAT_SCHRITT]->(s:Agentenschritt) "
                    "WITH a, collect(s) AS schritte "
                    "FOREACH (x IN schritte | DETACH DELETE x) "
                    "DETACH DELETE a RETURN count(a) AS n",
                    cutoff=float(cutoff),
                ).single()
                if rec:
                    pruned += int(rec["n"])
                # Bereich-Knoten bleiben: es gibt nur eine Handvoll, und sie tragen keine Zeit.
                for label in ("Dispatch", "Plan", "Hop", "Thought", "Satz", "Entscheidung",
                              "Weichenvorschlag"):
                    rec = s.run(
                        f"MATCH (n:{label}) WHERE n.ts < $cutoff "
                        f"WITH n LIMIT 500 DETACH DELETE n RETURN count(n) AS n",
                        cutoff=float(cutoff),
                    ).single()
                    if rec:
                        pruned += int(rec["n"])
                # Was eben seine Entscheidung verloren hat (der Auftrag endete spaeter als der
                # Satz), geht sofort mit; ebenso Schritte ohne Auftrag.
                rec = s.run(
                    "MATCH (a:Auftrag) WHERE NOT (:Entscheidung)-[:UEBERGIBT]->(a) WITH a LIMIT 500 "
                    "OPTIONAL MATCH (a)-[:HAT_SCHRITT]->(s:Agentenschritt) "
                    "WITH a, collect(s) AS schritte "
                    "FOREACH (x IN schritte | DETACH DELETE x) "
                    "DETACH DELETE a RETURN count(a) AS n",
                ).single()
                if rec:
                    pruned += int(rec["n"])
                rec = s.run(
                    "MATCH (s:Agentenschritt) WHERE NOT (:Auftrag)-[:HAT_SCHRITT]->(s) "
                    "WITH s LIMIT 500 DETACH DELETE s RETURN count(s) AS n",
                ).single()
                if rec:
                    pruned += int(rec["n"])
        except Exception as e:
            logger.debug(f"[decision-graph] prune failed: {e}")
        return {"pruned": pruned}

    def close(self) -> None:
        try:
            if self._driver:
                self._driver.close()
        except Exception:
            pass
