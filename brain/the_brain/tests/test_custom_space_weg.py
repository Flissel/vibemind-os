"""Custom Spaces im Gehirn (Stufe 5): die Tore im Plan-Ausfuehrer und der feste Weg am Eingang.

Alle Namen, Adressen und Inhalte sind erfunden. Kein Netz: der Ausfuehrer ist eine Attrappe.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import capability_targets  # noqa: E402
from core import custom_spaces as cs  # noqa: E402
from core.plan_executor import PlanExecutor, PlanRecorder  # noqa: E402
from core.plan_schema import HopSpec, Plan  # noqa: E402
from test_custom_spaces import DATEI, EINTRAG, HOST, datei  # noqa: E402,F401  (derselbe Ordner; datei ist eine Fixture)


class _Attrappe:
    """Steht fuer den Ausfuehrer: merkt sich Ziel und Angaben, ruft nichts."""

    def __init__(self):
        self.ziele, self.argumente, self.antwort = [], [], None

    def bauen(self, target):
        self.ziele.append(target)
        return self

    def call_with_arg(self, arg, arg_kwarg=None, extra_params=None):
        self.argumente.append((arg, extra_params))
        if self.antwort is not None:
            return dict(self.antwort, target=self.ziele[-1])
        schreibt = self.ziele[-1].endswith(".anlegen")
        return {"ok": True, "result": {"status": 200, "bytes": 2, "form": "liste", "anzahl": 0, "writes": schreibt},
                "elapsed_s": 0.0, "target": self.ziele[-1], "retryable": False}


@pytest.fixture
def attrappe(monkeypatch):
    a = _Attrappe()
    monkeypatch.setattr(capability_targets, "build_executor", a.bauen)
    return a


@pytest.fixture
def pe(tmp_path):
    return PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))



# ── Aufgabe 5: die Tore im Plan-Ausfuehrer ──────────────────────────────────────────────

def test_ein_ausgestellter_plan_laeuft_ohne_agent(pe, attrappe, datei):
    plan = cs.plan_ausstellen("custom.belege_kosten.liste", "custom.belege_kosten.liste", {"monat": "2026-11"})
    ergebnis = pe.execute(plan, eingabe_herkunft=None)
    assert ergebnis["ok"] is True and attrappe.ziele == ["custom:belege_kosten:custom.belege_kosten.liste"]
    assert attrappe.argumente == [({"monat": "2026-11"}, {"_plan_id": plan.plan_id})]


def test_derselbe_plan_laeuft_nicht_zweimal(pe, attrappe, datei):
    plan = cs.plan_ausstellen("s", "custom.belege_kosten.liste", {})
    pe.execute(plan); zweiter = pe.execute(plan)
    assert zweiter["ok"] is False and len(attrappe.ziele) == 1


@pytest.mark.parametrize("plan_id", ["plan_abcdef12", "custom_1", "lesen_1"])

def test_ein_fremder_plan_mit_custom_schritt_wird_abgelehnt(pe, attrappe, datei, plan_id):
    plan = Plan(plan_id, "erfundener Satz", "", [HopSpec("s1", "x", capability="custom.belege_kosten.liste")])
    ergebnis = pe.execute(plan, eingabe_herkunft="getippt")
    assert ergebnis["ok"] is False and attrappe.ziele == []
    assert cs.NUR_FESTER_WEG in json.dumps(ergebnis, ensure_ascii=False)


def test_ein_ausdruecklich_genanntes_custom_ziel_wird_abgelehnt(pe, attrappe, datei):
    plan = Plan("plan_abcdef12", "s", "", [HopSpec("s1", "x", capability="bubble.list",
                execution_target="custom:belege_kosten:custom.belege_kosten.anlegen")])
    assert pe.execute(plan, eingabe_herkunft="getippt")["ok"] is False and attrappe.ziele == []


def test_schreiben_nur_aus_getippter_eingabe(pe, attrappe, datei):
    from core.herkunft import ABLEHNUNG
    for herkunft in (None, "gesprochen", "frei"):
        plan = cs.plan_ausstellen("s", "custom.belege_kosten.anlegen", {"betrag": 1})
        ergebnis = pe.execute(plan, eingabe_herkunft=herkunft)
        assert ergebnis["ok"] is False and ABLEHNUNG in json.dumps(ergebnis, ensure_ascii=False)
    assert attrappe.ziele == []
    plan = cs.plan_ausstellen("s", "custom.belege_kosten.anlegen", {"betrag": 1})
    assert pe.execute(plan, eingabe_herkunft="getippt")["ok"] is True and len(attrappe.ziele) == 1


def test_kein_agent_kein_umschlag_kein_auftrag(pe, attrappe, datei, monkeypatch):
    from core import capability_targets as ct
    gerufen = []
    monkeypatch.setattr(ct, "OpenFangExecutor", lambda *a, **k: gerufen.append(a))
    monkeypatch.setattr(ct, "AuftragsExecutor", lambda *a, **k: gerufen.append(a))
    pe.execute(cs.plan_ausstellen("s", "custom.belege_kosten.liste", {}))
    assert gerufen == []


def test_der_space_des_schritts(datei):
    from core.step_space import space_for_step
    assert space_for_step("custom.belege_kosten.liste", "") == "custom.belege_kosten"
    assert space_for_step("", "custom:belege_kosten:custom.belege_kosten.liste") == "custom.belege_kosten"


def test_ohne_zusatzdatei_bleibt_der_space_eines_schritts_wie_bisher(monkeypatch):
    monkeypatch.delenv(cs.DATEI_ENV, raising=False); cs.laden(neu=True)
    from core.step_space import space_for_step
    assert space_for_step("custom.belege_kosten.liste", "") is None
    assert space_for_step("code.status", "") == "coding"
