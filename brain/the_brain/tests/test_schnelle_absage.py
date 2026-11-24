"""Schnelle Absage (24.11.2026): Unsinn ohne Modell in unter 2 s, Planer nur ueber mehrere Bereiche.

Befund der Pruefung: ein Unsinnssatz im Ideen-Reiter brauchte 17 s fuer "nicht verstanden"
(Klassifikator "easy", Chat-Weg rief brain-writer, Antwort verworfen). Nur Attrappen, Namen erfunden.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import verstehen as v  # noqa: E402
from core.plan_schema import HopSpec, Plan  # noqa: E402
from web.routers.introspection import router  # noqa: E402

UNSINN = "Blau quietscht der Donnerstag über dem Kartoffelmond"
MEHR = "Leg im Rowboat einen Agenten für die Druckerei an"
IDEEN = {"space": "ideas", "bubbles": []}


class _Recorder:
    def attach_final(self, *a, **k):
        pass

    def record_lite(self, *a, **k):
        pass

    def append_stage(self, *a, **k):
        pass


class _Ausfuehrer:
    recorder = _Recorder()

    def __init__(self):
        self.plaene = []

    def execute(self, plan, **kw):
        self.plaene.append(plan)
        return {"ok": True, "plan": plan.to_dict(),
                "executed": {"s1": {"ok": True, "result": {"ok": True}, "error": None}},
                "state": {}, "elapsed_s": 0.01, "replans": 0}


class _Planer:
    def __init__(self):
        self.aufrufe = 0

    async def aplan(self, intent, context=None):
        self.aufrufe += 1
        return Plan(plan_id="planer_1", intent=intent, rationale="", final_synthesis_prompt="",
                    estimated_cost_usd=0.0,
                    hops=[HopSpec(step_id="s1", description="x", capability="rowboat_spaces", arg_template="")])


class _Synth:
    async def asynthesize(self, **kw):
        return "Erledigt."


class _Klassierer:
    def __init__(self, cls):
        self.cls = cls
        self.aufrufe = 0

    def classify(self, intent):
        self.aufrufe += 1
        return dict(self.cls)


class _Chat:
    """Steht fuer den Chat-Weg (brain-writer); zaehlt Aufrufe."""

    def __init__(self):
        self.aufrufe = 0

    def send(self, msg):
        self.aufrufe += 1
        return {"text": "Sure, here is what I found."}


def _client(monkeypatch, cls):
    import core.difficulty_router as dr

    klassierer = _Klassierer(cls)
    monkeypatch.setattr(dr, "get_router", lambda: klassierer)
    monkeypatch.setenv("SOM_NOPLAN_FALLBACK", "0")
    monkeypatch.setenv("MULTI_VERB_ROUTING", "0")
    app = FastAPI()
    app.include_router(router)
    app.state.plan_executor = _Ausfuehrer()
    app.state.multihop_planner = _Planer()
    app.state.final_synthesizer = _Synth()
    app.state.brain_chat = _Chat()
    return TestClient(app), app.state, klassierer


EASY = {"level": "easy", "score": 0.81, "method": "qwen-cosine", "reason": "x"}
MEDIUM = {"level": "medium", "score": 0.83, "method": "qwen-cosine", "reason": "x"}


# ── Bausteine ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("satz,erwartet", [
    (UNSINN, set()),
    (MEHR, {"roarboot"}),
    ("Schreib die Bubble Stadtfest ins Dashboard", {"ideas", "clawport"}),
    ("Was steht im Marketing-Bereich und in den Events?", {"marketing", "events"}),
    (None, set()),
])
def test_genannte_spaces(satz, erwartet) -> None:
    assert v.genannte_spaces(satz) == erwartet


@pytest.mark.parametrize("satz,space,erwartet", [
    (UNSINN, "ideas", False),
    (UNSINN, None, False),
    (MEHR, "desktop", True),
    (MEHR, "roarboot", False),           # nur ein Bereich
    (MEHR, None, False),
    ("Schreib die Bubble Stadtfest ins Dashboard", None, True),
    ("Rowboat Ideen", "desktop", False),  # Kurztext
])
def test_mehrere_bereiche(satz, space, erwartet) -> None:
    assert v.mehrere_bereiche(satz, space) is erwartet


# ── Ende-zu-Ende ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("cls", [EASY, MEDIUM], ids=["easy", "medium"])
def test_unsinn_im_ideen_reiter_sofort_ohne_modell(monkeypatch, cls) -> None:
    client, state, klassierer = _client(monkeypatch, cls)
    beginn = time.monotonic()
    body = client.post("/api/multihop/execute", json={"intent": UNSINN, "context": IDEEN}).json()
    dauer = time.monotonic() - beginn
    assert klassierer.aufrufe == 0, "kein Klassifikator"
    assert state.brain_chat.aufrufe == 0, "kein Chat-Weg (brain-writer)"
    assert state.multihop_planner.aufrufe == 0 and state.plan_executor.plaene == []
    assert body["weg"] == "nicht-verstanden" and body["ok"] is False
    assert body["final_text"].startswith("Das habe ich nicht verstanden. In Ideen kann ich z. B. „")
    assert dauer < 2.0


def test_freie_frage_in_einem_bereich_geht_nicht_mehr_an_den_planer(monkeypatch) -> None:
    """Bewusste Aenderung: frueher ging freie Sprache im Ideen-Reiter an den Planer."""
    client, state, _ = _client(monkeypatch, MEDIUM)
    body = client.post("/api/multihop/execute",
                       json={"intent": "Welche Notizen zum Thema Bühne habe ich schon", "context": IDEEN}).json()
    assert state.multihop_planner.aufrufe == 0
    assert body["final_text"].startswith("Das habe ich nicht verstanden. In Ideen kann ich z. B. „")


def test_unsinn_ohne_kontext_ohne_modell(monkeypatch) -> None:
    client, state, klassierer = _client(monkeypatch, EASY)
    body = client.post("/api/multihop/execute", json={"intent": UNSINN}).json()
    assert klassierer.aufrufe == 0 and state.brain_chat.aufrufe == 0 and state.multihop_planner.aufrufe == 0
    assert body["final_text"] == "Das habe ich nicht verstanden."


@pytest.mark.parametrize("cls", [EASY, MEDIUM], ids=["easy", "medium"])
def test_mehrere_bereiche_gehen_an_den_planer_nicht_an_den_chat(monkeypatch, cls) -> None:
    client, state, _ = _client(monkeypatch, cls)
    client.post("/api/multihop/execute", json={"intent": MEHR, "context": {"space": "desktop"}})
    assert state.brain_chat.aufrufe == 0
    assert state.multihop_planner.aufrufe == 1
    assert [h.capability for p in state.plan_executor.plaene for h in p.hops] == ["rowboat_spaces"]


def test_force_planner_bleibt(monkeypatch) -> None:
    client, state, _ = _client(monkeypatch, MEDIUM)
    client.post("/api/multihop/execute",
                json={"intent": UNSINN, "context": IDEEN, "force_planner": True})
    assert state.multihop_planner.aufrufe == 1


def test_schalter_aus_altes_verhalten(monkeypatch) -> None:
    monkeypatch.setenv("SCHNELLE_ABSAGE", "0")
    client, state, klassierer = _client(monkeypatch, EASY)
    body = client.post("/api/multihop/execute", json={"intent": UNSINN, "context": IDEEN}).json()
    assert klassierer.aufrufe == 1 and state.brain_chat.aufrufe == 1
    # Die englische Chat-Antwort wird wie bisher verworfen.
    assert body["final_text"].startswith("Das habe ich nicht verstanden.")
