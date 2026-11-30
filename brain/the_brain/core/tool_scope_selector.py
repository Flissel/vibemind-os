"""Dynamische Tool- + System-Prompt-Vergabe für OpenFang-Agenten (Brain-seitig).

Problem: OpenFang-Agenten mit `tools=[]` bekommen ALLE ~71 Builtins (+ MCP) — gpt-5.5
verheddert sich im Tool-Loop (kein TASK_COMPLETE, Heartbeat-Crash). Statt statisch zu
kürzen wählt dieser Selector pro Intent SEMANTISCH die relevantesten Tools (Qwen-Cosine,
gleiches Embedder-Pattern wie difficulty_router) + baut einen fokussierten Prompt-Zusatz.

Architektur (plans/dynamic-agent-tools-prompt.md):
  select_tools(intent, agent_name) -> (tool_allowlist, prompt_focus)
  - tool_allowlist: Kern-Set (immer) + Top-N semantisch gewählte Tool-Namen.
  - prompt_focus: kurzer Prompt-Zusatz der die gewählten Tools auflistet (lenkt das LLM).

Die tool_allowlist wird vom Dispatch an OpenFang gegeben (per-Request, sobald der Rust-
Teil steht — bis dahin wirkt nur der prompt_focus via message-Präfix). Der Selector ist
unit-testbar: Embedder + Tool-Liste injizierbar (kein OpenFang/Modell nötig), wie
difficulty_router / som_team_runner.CapabilityTeamBuilder.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Callable, Optional

import numpy as np

logger = logging.getLogger("brain.tool_scope_selector")

# Kern-Set pro Agent: Tools die der Agent IMMER bekommt (damit er nie ohne
# Grundfähigkeit dasteht), unabhängig vom Intent. Bewusst minimal. Alles andere
# kommt semantisch. Agenten ohne Eintrag bekommen das generische Kern-Set.
_CORE_TOOLS: dict[str, list[str]] = {
    "skill-coordinator": [
        "skill_search", "skill_save_and_index", "vision_analyze",
        "app_launch_or_focus", "handoff_action",
    ],
    "desktop": [
        "handoff_action", "handoff_read_screen", "vision_analyze",
        "app_launch_or_focus",
    ],
    "openclaw-visible": [
        "handoff_action", "handoff_read_screen", "vision_analyze",
        "app_launch_or_focus",
    ],
    "_default": ["file_read", "memory_recall"],
}

_DEFAULT_TOP_N = int(os.environ.get("TOOL_SCOPE_TOP_N", "8"))
# /api/tools-Cache: einmal ziehen + embedden (328 Tools), dann gecacht. TTL EFFEKTIV
# EINMALIG pro Prozess (Default ~1 Jahr): das encode_batch(328) kostet auf der
# CPU-Maschine ~17 MIN (gemessen 2026-06-18, kein CUDA) — es darf NIE im Request
# laufen, sondern wird beim Startup vorgewärmt (brain_server _warm_embedder). Ein
# kurzer TTL (vorher 1800s) ließ den 17-min-Build alle 30 min im ersten Request
# nach Ablauf neu feuern → Hang. Tool-Defs ändern sich zur Laufzeit praktisch nie;
# ein Prozess-Neustart baut die Matrix ohnehin frisch.
_TOOLS_CACHE_TTL_S = int(os.environ.get("TOOL_SCOPE_CACHE_TTL_S", str(365 * 24 * 3600)))


def _zahl(name: str, vorgabe: int, mindestens: int, hoechstens: int) -> int:
    try:
        return min(hoechstens, max(mindestens, int(os.environ.get(name, str(vorgabe)))))
    except ValueError:
        return vorgabe


# Befund 30.11.2026: Der Bau schickte ALLE Werkzeugbeschreibungen in EINER Anfrage. Das
# Einbettungsmodell rechnet nacheinander; der Stapel belegte es minutenlang, die
# Gesundheitsprobe des Einbettungsdienstes kam nicht durch und der Dienst wurde beendet -
# nach jedem Start von brain-core. Der Bau scheiterte nach 30 s, die Matrix blieb leer, und
# jede Anfrage mit einem OpenFang-Schritt haette ihn erneut ausgeloest. Deshalb:
#   - kleine Stapel, dazwischen kommen andere Aufrufe an die Reihe,
#   - ein gestoerter Stapel wird nach einer Wartezeit wiederholt,
#   - eine Anfrage baut nie selbst; fehlt die Matrix, laeuft der Bau daneben und die
#     Anfrage bekommt nur den Kern (das dokumentierte Verhalten ohne Matrix),
#   - nach einem gescheiterten Bau fruehestens nach _NEUVERSUCH_S wieder.
_STAPEL = _zahl("TOOL_SCOPE_STAPEL", 8, 1, 16)
_STAPEL_VERSUCHE = 3
_STAPEL_WARTEN_S = 25.0
_NEUVERSUCH_S = _zahl("TOOL_SCOPE_NEUVERSUCH_S", 300, 30, 24 * 3600)


def _now() -> float:
    # Date.now-frei (für Test/Determinismus über time.monotonic-Wrapper).
    return time.monotonic()


class ToolScopeSelector:
    """Wählt intent-relevante Tools (Qwen-Cosine) + baut einen Prompt-Focus.

    embedder: Objekt mit encode(text)->vec + encode_batch(texts)->[vec]. None →
              lazy core.qdrant_kg.Embedder.get(). Injizierbar für Test.
    tools_fn: callable()->[{name, description}]. None → GET /api/tools (gecacht).
              Injizierbar für Test (kein OpenFang nötig).
    """

    def __init__(
        self,
        embedder: Any = None,
        tools_fn: Optional[Callable[[], list[dict]]] = None,
        core_tools: Optional[dict[str, list[str]]] = None,
    ) -> None:
        self._embedder = embedder
        self._embedder_tried = embedder is not None
        self._tools_fn = tools_fn
        self._core = core_tools if core_tools is not None else _CORE_TOOLS
        # Cache: (timestamp, [tool dicts], np.ndarray normierte embeddings, [names])
        self._cache: Optional[tuple[float, list[dict], np.ndarray, list[str]]] = None
        self._bau = threading.Lock()
        self._bau_faden: Optional[threading.Thread] = None
        self._letzter_versuch: Optional[float] = None
        self._schlaf: Callable[[float], None] = time.sleep
        self._stand: dict[str, Any] = {"versuche": 0, "gebaut": 0, "werkzeuge": 0, "stapel": 0,
                                       "fehler": "", "dauer_s": -1.0}

    # ── Embedder lazy (reuse difficulty_router/qdrant_kg) ─────────────────────
    def _get_embedder(self) -> Any:
        if self._embedder is not None:
            return self._embedder
        if self._embedder_tried:
            return None
        self._embedder_tried = True
        try:
            from core.qdrant_kg import Embedder
            self._embedder = Embedder.get()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[toolscope] Embedder nicht verfügbar ({e}), Fallback Kern-Set")
            self._embedder = None
        return self._embedder

    # ── Tool-Liste (von /api/tools, gecacht) ──────────────────────────────────
    def _fetch_tools(self) -> list[dict]:
        if self._tools_fn is not None:
            try:
                return self._tools_fn() or []
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[toolscope] tools_fn fehlgeschlagen ({e})")
                return []
        base = os.environ.get("OPENFANG_URL", "http://host.docker.internal:4200").rstrip("/")
        headers = {"Authorization": f"Bearer {os.environ.get('OPENFANG_API_KEY', '')}"}
        try:
            import requests
            r = requests.get(base + "/api/tools", headers=headers, timeout=5)
            d = r.json()
            tools = d if isinstance(d, list) else d.get("tools", d.get("data", []))
            return [t for t in tools if isinstance(t, dict) and t.get("name")]
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[toolscope] GET /api/tools fehlgeschlagen ({e})")
            return []

    @staticmethod
    def _norm(v: np.ndarray) -> np.ndarray:
        n = np.linalg.norm(v)
        return v / n if n > 0 else v

    _LEER: tuple[list[dict], np.ndarray, list[str]] = ([], np.zeros((0, 0), dtype=np.float32), [])

    def _gemerkt(self) -> Optional[tuple[list[dict], np.ndarray, list[str]]]:
        cache = self._cache
        if cache is not None and (_now() - cache[0]) < _TOOLS_CACHE_TTL_S:
            return cache[1], cache[2], cache[3]
        return None

    def stand(self) -> dict[str, Any]:
        """Zaehler des Baus (fuer die Stats und die Tests)."""
        return {**self._stand, "bau_laeuft": self._bau.locked(), "gemerkt": self._gemerkt() is not None}

    def warten(self, zeit_s: float = 2.0) -> bool:
        """Nur fuer Tests: wartet, bis kein Bau mehr laeuft."""
        ende = time.time() + zeit_s
        faden = self._bau_faden
        if faden is not None:
            faden.join(max(0.0, zeit_s))
        while time.time() < ende:
            if not self._bau.locked():
                return True
            time.sleep(0.01)
        return not self._bau.locked()

    def _tool_matrix(self, bauen: bool = True) -> tuple[list[dict], np.ndarray, list[str]]:
        """Tool-Defs + normierte Embeddings (gecacht). ([],empty,[]) wenn nichts.

        ``bauen=False`` ist der Weg der Anfrage: fehlt die Matrix, wird sie daneben gebaut
        und die Anfrage bekommt sofort ([],empty,[]). ``bauen=True`` baut im eigenen Faden
        des Aufrufers (Vorwaermen beim Start); laeuft schon ein Bau, kommt ([],empty,[])."""
        gemerkt = self._gemerkt()
        if gemerkt is not None:
            return gemerkt
        if not bauen:
            self._im_hintergrund_bauen()
            return self._LEER
        if not self._bau.acquire(blocking=False):
            return self._LEER
        try:
            gemerkt = self._gemerkt()
            if gemerkt is not None:
                return gemerkt
            return self._bauen()
        finally:
            self._bau.release()

    def _im_hintergrund_bauen(self) -> None:
        if self._bau.locked():
            return
        letzter = self._letzter_versuch
        if letzter is not None and (_now() - letzter) < _NEUVERSUCH_S:
            return
        self._letzter_versuch = _now()  # gleich setzen, damit nicht zwei Anfragen starten

        def lauf() -> None:
            try:
                self._tool_matrix()
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[toolscope] Bau im Hintergrund gescheitert ({type(e).__name__})")

        self._bau_faden = threading.Thread(target=lauf, daemon=True, name="toolscope-bau")
        self._bau_faden.start()

    def _bauen(self) -> tuple[list[dict], np.ndarray, list[str]]:
        beginn = time.monotonic()
        self._letzter_versuch = _now()
        self._stand["versuche"] += 1
        self._stand["fehler"] = ""
        tools = self._fetch_tools()
        self._stand["werkzeuge"] = len(tools)
        if not tools:
            return self._LEER
        embedder = self._get_embedder()
        if embedder is None:
            # Kein Embedder → kein Matrix; select_tools fällt auf Kern-Set + erste-N.
            self._cache = (_now(), tools, np.zeros((0, 0), dtype=np.float32),
                           [t["name"] for t in tools])
            return tools, self._cache[2], self._cache[3]
        texts = [f"{t.get('name','')} {t.get('description','')}" for t in tools]
        vektoren: list[Any] = []
        stapel = 0
        try:
            for start in range(0, len(texts), _STAPEL):
                vektoren.extend(self._stapel_einbetten(embedder, texts[start:start + _STAPEL]))
                stapel += 1
        except Exception as e:  # noqa: BLE001
            self._stand["fehler"] = type(e).__name__
            raise
        finally:
            self._stand["stapel"] = stapel
        mat = np.asarray(vektoren, dtype=np.float32)
        # zeilenweise normieren (Qwen ist normalisiert → Cosine = Dot, aber sicher)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        mat = mat / norms
        names = [t["name"] for t in tools]
        self._cache = (_now(), tools, mat, names)
        self._stand["gebaut"] += 1
        self._stand["dauer_s"] = round(time.monotonic() - beginn, 1)
        return tools, mat, names

    def _stapel_einbetten(self, embedder: Any, texte: list[str]) -> list[Any]:
        """Ein Stapel; ist der Dienst gestoert, nach einer Wartezeit noch einmal."""
        for versuch in range(1, _STAPEL_VERSUCHE + 1):
            try:
                vektoren = list(embedder.encode_batch(texte))
                if len(vektoren) != len(texte):
                    raise RuntimeError("Einbettungsdienst lieferte nicht je Text einen Vektor")
                return vektoren
            except Exception:  # noqa: BLE001
                if versuch >= _STAPEL_VERSUCHE:
                    raise
                self._schlaf(_STAPEL_WARTEN_S)
        return []  # unerreichbar

    # ── Öffentliche API ────────────────────────────────────────────────────────
    def select_tools(
        self, intent: str, agent_name: str = "_default", top_n: Optional[int] = None
    ) -> tuple[list[str], str]:
        """Top-N intent-relevante Tools (+ Kern-Set) + Prompt-Focus.

        Returns (tool_allowlist, prompt_focus). Bei fehlendem Embedder/Tools:
        nur Kern-Set + leerer Focus (sicherer Fallback — Dispatch nutzt dann das
        heutige Verhalten, sprich kein Filter / voller Tool-Satz).
        """
        n = top_n or _DEFAULT_TOP_N
        core = list(self._core.get(agent_name, self._core["_default"]))
        # Nie in der Anfrage bauen (bauen=False): fehlt die Matrix, laeuft der Bau daneben.
        tools, mat, names = self._tool_matrix(bauen=False)
        if not tools:
            return core, ""  # nichts abrufbar → nur Kern-Set, kein Focus

        chosen: list[str]
        if mat.size == 0:
            # Kein Embedder → Kern-Set + erste (top_n) als grobe Heuristik
            chosen = names[:n]
        else:
            embedder = self._get_embedder()
            try:
                qv = self._norm(np.asarray(embedder.encode(intent), dtype=np.float32))
                sims = mat @ qv  # normiert → Cosine
                order = np.argsort(-sims)[:n]
                chosen = [names[i] for i in order]
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[toolscope] Cosine fehlgeschlagen ({e}), erste-N")
                chosen = names[:n]

        # Kern-Set + gewählte, dedupliziert, Reihenfolge: Kern zuerst.
        allow: list[str] = []
        for t in core + chosen:
            if t not in allow:
                allow.append(t)

        focus = self._build_prompt_focus(allow, tools)
        logger.info(f"[toolscope] agent={agent_name} intent={intent[:40]!r} "
                    f"-> {len(allow)} Tools (core={len(core)}, dyn={len(chosen)})")
        return allow, focus

    def _build_prompt_focus(self, allow: list[str], tools: list[dict]) -> str:
        """Kurzer Prompt-Zusatz der die gewählten Tools nennt (lenkt das LLM auf
        die relevanten, auch wenn technisch mehr verfügbar sind)."""
        if not allow:
            return ""
        desc_by_name = {t["name"]: (t.get("description") or "")[:80] for t in tools}
        lines = [f"- {n}: {desc_by_name.get(n, '')}".rstrip(": ") for n in allow]
        return (
            "FÜR DIESE AUFGABE RELEVANTE WERKZEUGE (nutze NUR diese, ignoriere andere):\n"
            + "\n".join(lines)
        )


# Modul-Singleton (wie get_router im difficulty_router).
_SELECTOR: Optional[ToolScopeSelector] = None


def get_selector() -> ToolScopeSelector:
    global _SELECTOR
    if _SELECTOR is None:
        _SELECTOR = ToolScopeSelector()
    return _SELECTOR
