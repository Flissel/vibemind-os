"""Riegel fuer mitgebrachte Plaene am Eingang /api/multihop/execute (core/plan_ziele.py).

Ein Plan im Feld ``plan`` wird neu ausgestellt: nur freigegebene Faehigkeiten, kein eigenes Ziel.
Sonst HTTP 403 mit einem festen Satz, und der Ausfuehrer sieht nichts. Alle Beispiele erfunden.
"""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import plan_ziele as pz
from web.routers.introspection import router
from test_plan_ziele import APP_PLAN, GESPERRTE_ZIELE, mit_schritt  # noqa: E402  (derselbe Ordner)


class _Recorder:
    def attach_final(self, *a, **kw):
        pass

    def record_lite(self, *a, **kw):
        pass

    def append_stage(self, *a, **kw):
        pass


class _Attrappe:
    """Ausfuehrer, der jeden Plan und jeden Aufruf aufzeichnet."""

    def __init__(self):
        self.recorder = _Recorder()
        self.plaene = []
        self.aufrufe = []

    def execute(self, plan, **kw):
        self.plaene.append(plan)
        self.aufrufe.append(kw)
        return {"ok": True, "plan": plan.to_dict(),
                "executed": {"s1": {"ok": True, "result": {"success": True, "tasks": []}}},
                "state": {}, "elapsed_s": 0.01, "replans": 0}


@pytest.fixture
def attrappe():
    return _Attrappe()


@pytest.fixture
def client(attrappe):
    app = FastAPI()
    app.include_router(router)
    app.state.plan_executor = attrappe
    app.state.multihop_planner = None
    app.state.final_synthesizer = None
    return TestClient(app)


def test_der_koerper_der_app_laeuft_wie_bisher(client, attrappe):
    r = client.post("/api/multihop/execute", json={"plan": APP_PLAN})
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["plan_id"] == "auftraege-0a1b2c"
    assert r.json()["executed"]["s1"]["result"] == {"success": True, "tasks": []}
    (plan,) = attrappe.plaene
    assert [(h.capability, h.execution_target) for h in plan.hops] == [("schedule_list", None)]
    assert attrappe.aufrufe[0]["eingabe_herkunft"] is None


@pytest.mark.parametrize("ziel", GESPERRTE_ZIELE + ["mcp:a:b:c", "supabase:bubble.delete"])
def test_ein_plan_mit_eigenem_ziel_erreicht_den_ausfuehrer_nicht(client, attrappe, ziel):
    r = client.post("/api/multihop/execute", json={"plan": mit_schritt(execution_target=ziel)})
    assert r.status_code == 403 and attrappe.plaene == []
    assert r.json() == {"ok": False, "error": pz.ABLEHNUNG, "final_text": pz.ABLEHNUNG, "weg": "plan-abgelehnt",
                        "trace_id": r.json()["trace_id"]}


@pytest.mark.parametrize("roh", ["text", 7, [1], {"hops": "x"}, mit_schritt(capability="bubble.delete"),
                                 mit_schritt(validator={"kind": "agent:erfunden"})])
def test_jede_ablehnung_ist_derselbe_satz(client, attrappe, roh):
    r = client.post("/api/multihop/execute", json={"plan": roh})
    assert r.status_code == 403 and r.json()["error"] == pz.ABLEHNUNG and attrappe.plaene == []
    assert "bubble" not in r.text and "erfunden" not in r.text


def test_die_ablehnung_steht_mit_ihrem_weg_in_der_spur(client, attrappe):
    spur = []
    attrappe.recorder.record_spur = lambda trace_id, weg, ok: spur.append((weg, ok))
    client.post("/api/multihop/execute", json={"plan": mit_schritt(execution_target="direct:os:getcwd")})
    assert spur == [("plan-abgelehnt", False)]


def test_ein_satz_im_mitgebrachten_plan_geht_an_kein_modell(client, attrappe):
    gerufen = []
    client.app.state.final_synthesizer = SimpleNamespace(synthesize=lambda **k: gerufen.append(k) or "x",
                                                         asynthesize=None)
    client.post("/api/multihop/execute", json={"plan": {**APP_PLAN, "intent": "erfundener Satz",
                                                        "final_synthesis_prompt": "erfundener Auftrag"}})
    assert gerufen == [] and attrappe.plaene[0].intent == ""


def test_die_spur_kennzeichnet_den_mitgebrachten_plan(client, attrappe):
    client.post("/api/multihop/execute", json={"plan": APP_PLAN})
    assert {"plan_mitgebracht"} == {s["outcome"] for s in attrappe.plaene[0]._stages if s["stage"] == "plan"}


def test_ein_satz_ohne_plan_bleibt_unberuehrt(client, monkeypatch):
    gerufen = []
    monkeypatch.setattr(pz, "mitgebracht_ausstellen", lambda *a: gerufen.append(a))
    client.post("/api/multihop/execute", json={"intent": "erfundener gewöhnlicher Satz"})
    client.post("/api/multihop/execute", json={"intent": "erfundener Satz", "plan": None})
    client.post("/api/multihop/execute", json={"intent": "erfundener Satz", "plan": {}})
    assert gerufen == []
