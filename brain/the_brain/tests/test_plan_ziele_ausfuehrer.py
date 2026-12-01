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
