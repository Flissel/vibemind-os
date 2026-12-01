"""Riegel fuer die Ziele von Plaenen im Planer und im Ausfuehrer (core/plan_ziele.py).

Ein Ziel mit freien Angaben (Adresse, Modul, Route, Workflow, Agent) gilt nur aus dem Verzeichnis
der Faehigkeiten, nie, weil ein Plan es nennt. Alle Beispiele sind erfunden.
"""
from types import SimpleNamespace

import pytest

from core import plan_ziele as pz
from core.plan_schema import HopSpec, Plan
from core.planner_llm import PlannerLLM
from test_plan_ziele import GESPERRTE_ZIELE  # noqa: E402  (derselbe Ordner)


# --- Aufgabe 3: der Planer -------------------------------------------------------------------

def _planer():
    return PlannerLLM(dispatcher=SimpleNamespace(), capability_router=None)


@pytest.mark.parametrize("ziel", GESPERRTE_ZIELE)
def test_ein_plan_des_planers_mit_gesperrtem_ziel_ist_ungueltig(ziel):
    plan = Plan("plan_0123456789", "erfundener Satz", "", [HopSpec("s1", "x", execution_target=ziel)])
    assert any("s1" in f for f in _planer()._validate(plan))


def test_ein_plan_des_planers_ohne_eigenes_ziel_bleibt_gueltig():
    plan = Plan("plan_0123456789", "erfundener Satz", "", [HopSpec("s1", "x", capability="bubble_list")])
    assert _planer()._validate(plan) == []


def test_ein_mcp_ziel_des_planers_bleibt_gueltig():
    plan = Plan("plan_0123456789", "erfundener Satz", "", [HopSpec("s1", "x", execution_target="mcp:a:b:c")])
    assert _planer()._validate(plan) == []


# --- Aufgabe 4: der Ausfuehrer ---------------------------------------------------------------

import json  # noqa: E402

from core import capability_targets  # noqa: E402
from core.plan_executor import PlanExecutor, PlanRecorder  # noqa: E402


class _Attrappe:
    """Ersetzt build_executor: zaehlt jedes Ziel, fuer das ein Ausfuehrer gebaut wird."""

    def __init__(self):
        self.ziele = []

    def __call__(self, ziel):
        self.ziele.append(ziel)
        return SimpleNamespace(call_with_arg=lambda *a, **k: {"success": True, "tasks": []})


@pytest.fixture
def attrappe(monkeypatch):
    a = _Attrappe()
    monkeypatch.setattr(capability_targets, "build_executor", a)
    return a


@pytest.fixture
def pe(tmp_path):
    return PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))


def _verzeichnis(ziel):
    return SimpleNamespace(get_capability=lambda name: {"execution_target": ziel})


@pytest.mark.parametrize("ziel", GESPERRTE_ZIELE + ["HTTP:GET:http://198.51.100.7/x", "unbekannt:x"])
def test_ein_ziel_mit_freien_angaben_aus_dem_plan_wird_nie_gebaut(pe, attrappe, ziel):
    plan = Plan("plan_0123456789", "erfundener Satz", "", [HopSpec("s1", "x", execution_target=ziel)])
    ergebnis = pe.execute(plan)
    assert ergebnis["ok"] is False and attrappe.ziele == []
    schritt = ergebnis["executed"]["s1"]
    assert schritt["error"] == pz.NUR_VERZEICHNIS and schritt["target"] is None
    assert "198.51" not in json.dumps({k: v for k, v in schritt.items() if k != "rendered_arg"}, default=str)


def test_auch_mit_einer_faehigkeit_gilt_das_ziel_des_plans_nicht(pe, attrappe):
    pe.capability_router = _verzeichnis("direct:spaces.schedule.execution:list_tasks")
    plan = Plan("plan_0123456789", "s", "", [HopSpec("s1", "x", capability="schedule_list",
                                                    execution_target="direct:os:getcwd")])
    assert pe.execute(plan)["ok"] is False and attrappe.ziele == []


def test_dasselbe_ziel_wie_im_verzeichnis_laeuft(pe, attrappe):
    ziel = "direct:spaces.schedule.execution:list_tasks"
    pe.capability_router = _verzeichnis(ziel)
    plan = Plan("plan_0123456789", "s", "", [HopSpec("s1", "x", capability="schedule_list", execution_target=ziel)])
    pe.execute(plan)
    assert attrappe.ziele == [ziel]


def test_ein_schritt_ohne_eigenes_ziel_laeuft_wie_bisher(pe, attrappe):
    pe.capability_router = _verzeichnis("direct:spaces.schedule.execution:list_tasks")
    pe.execute(Plan("plan_0123456789", "s", "", [HopSpec("s1", "x", capability="schedule_list")]))
    assert attrappe.ziele == ["direct:spaces.schedule.execution:list_tasks"]


def test_ein_kaputtes_verzeichnis_oeffnet_nichts(pe, attrappe):
    def kaputt(name):
        raise RuntimeError("erfundener Fehler")

    pe.capability_router = SimpleNamespace(get_capability=kaputt)
    plan = Plan("plan_0123456789", "s", "", [HopSpec("s1", "x", capability="schedule_list",
                                                    execution_target="direct:os:getcwd")])
    assert pe.execute(plan)["ok"] is False and attrappe.ziele == []


def test_wiederholte_schritte_erben_den_riegel(pe, attrappe):
    plan = Plan("plan_0123456789", "s", "", [HopSpec("s1", "x", execution_target="http:GET:http://198.51.100.7/{{item}}",
                                                    repeat={"items": ["a", "b"]})])
    assert pe.execute(plan)["ok"] is False and attrappe.ziele == []


def test_der_plan_rest_des_nachfassers_laeuft_durch_denselben_riegel(pe, attrappe):
    rest = {"plan": {"plan_id": "plan_0123456789", "intent": "erfundener Satz",
                     "hops": [{"step_id": "s2", "description": "x",
                               "execution_target": "http:GET:http://198.51.100.7/x"}]}}
    ergebnis = pe.execute(Plan.from_dict(rest["plan"]), start_state={}, antwortkanal={"art": "api"})
    assert ergebnis["ok"] is False and attrappe.ziele == []
