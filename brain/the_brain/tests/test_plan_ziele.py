"""Riegel fuer die Ziele von Plaenen (core/plan_ziele.py): die reinen Pruefungen.

Ein mitgebrachter Plan (Feld ``plan`` an /api/multihop/execute) darf nur freigegebene Faehigkeiten
nennen und kein eigenes Ziel; das Gehirn stellt ihn aus den erlaubten Feldern neu aus. Ein Ziel aus
einem Plan gilt im Ausfuehrer nur fuer Zielarten ohne freie Angaben. Alle Beispiele sind erfunden.
"""
import json
import re

import pytest

from core import plan_ziele as pz
from core.plan_schema import HopSpec, Plan

APP_PLAN = {"plan_id": "auftraege-0a1b2c", "intent": "", "rationale": "Anzeige im Eintrag Auftraege",
            "hops": [{"step_id": "s1", "description": "schedule_list", "capability": "schedule_list",
                      "arg_template": "", "retries": 1}]}


def mit_schritt(**aenderung):
    """Der Plan der App mit einem geaenderten Schritt."""
    return {**APP_PLAN, "hops": [{**APP_PLAN["hops"][0], **aenderung}]}


GESPERRTE_ZIELE = ["http:GET:http://198.51.100.7:9/x", "direct:os:getcwd", "brain:POST:/api/x",
                   "n8n:erfunden", "coding-engine:POST:/api/v1/jobs", "openfang:erfundener-agent"]


def test_der_plan_der_app_wird_neu_ausgestellt():
    plan, grund = pz.mitgebracht_ausstellen(APP_PLAN)
    assert grund == "" and plan.plan_id == "auftraege-0a1b2c" and plan.intent == ""
    (schritt,) = plan.hops
    assert (schritt.step_id, schritt.capability, schritt.execution_target, schritt.arg_template) == (
        "s1", "schedule_list", None, "")
    assert plan.final_synthesis_prompt == "" and "Anzeige" not in plan.rationale


@pytest.mark.parametrize("ziel", GESPERRTE_ZIELE + ["mcp:a:b:c", "supabase:bubble.delete", "custom:x:y", " ", "x",
                                                    7, ["http:GET:x"]])
def test_ein_eigenes_ziel_wird_abgelehnt_gleich_welcher_art(ziel):
    assert pz.mitgebracht_ausstellen(mit_schritt(execution_target=ziel)) == (None, "ziel")


@pytest.mark.parametrize("leer", [None, ""])
def test_ein_leeres_zielfeld_ist_kein_eigenes_ziel(leer):
    assert pz.mitgebracht_ausstellen(mit_schritt(execution_target=leer))[0] is not None


@pytest.mark.parametrize("name", ["bubble.delete", "Schedule_list", "schedule_list ", "", None, 7, "schedule_create"])
def test_nur_freigegebene_faehigkeiten(name):
    assert pz.mitgebracht_ausstellen(mit_schritt(capability=name)) == (None, "faehigkeit")


@pytest.mark.parametrize("roh", [None, "text", 7, [], {}, {"hops": []}, {"hops": "x"}, {"hops": [None]},
                                 {"hops": [APP_PLAN["hops"][0]] * 4}])
def test_falsche_form_wird_abgelehnt_und_wirft_nicht(roh):
    assert pz.mitgebracht_ausstellen(roh) == (None, "form")


@pytest.mark.parametrize("aenderung", [{"step_id": "S 1"}, {"step_id": ""}, {"arg_template": "x" * 2001},
                                       {"arg_template": {"a": 1}}, {"validator": {"kind": "agent:erfunden"}},
                                       {"repeat": {"items": ["a"]}}])
def test_schritt_in_falscher_form(aenderung):
    assert pz.mitgebracht_ausstellen(mit_schritt(**aenderung)) == (None, "form")


def test_doppelte_schritt_kennung():
    doppelt = {**APP_PLAN, "hops": APP_PLAN["hops"] * 2}
    assert pz.mitgebracht_ausstellen(doppelt) == (None, "form")


def test_kein_feld_des_aufrufers_kommt_durch():
    boese = {**mit_schritt(timeout_s=9999, retries=50, on_fail="continue", arg_kwarg="erfunden",
                           depends_on=["x"], start_when=["x.ok"], output_var="erfunden",
                           description="erfundener Text"),
             "intent": "erfundener Satz", "final_synthesis_prompt": "erfundener Auftrag", "estimated_cost_usd": 5,
             "trace_id": "erfunden", "plan_revision": 7}
    plan, _ = pz.mitgebracht_ausstellen(boese)
    (s,) = plan.hops
    assert (s.timeout_s, s.retries, s.on_fail, s.arg_kwarg, s.depends_on, s.start_when, s.output_var) == (
        60.0, 1, "abort", None, [], [], "")
    assert "erfunden" not in json.dumps(plan.to_dict()) and plan.plan_revision == 1


@pytest.mark.parametrize("kennung, bleibt", [("auftraege-0a1b2c", True), ("custom_1764600000000", False),
                                             ("app-1764600000000-0001", False), ("plan_0123456789", False),
                                             ("../x", False), ("", False), (None, False), ("x" * 80, False)])
def test_die_kennung_bleibt_nur_in_der_form_der_app(kennung, bleibt):
    plan, _ = pz.mitgebracht_ausstellen({**APP_PLAN, "plan_id": kennung})
    assert (plan.plan_id == kennung) is bleibt
    assert re.match(r"^(plan_[0-9a-f]{10}|[a-z]{3,20}-[0-9a-f]{6,12})$", plan.plan_id)


@pytest.mark.parametrize("ziel, art", [("http:GET:http://198.51.100.7/x", "http"), ("HTTP:GET:x", "http"),
                                       ("coding-engine:GET:/x", "coding-engine"), ("mcp:a:b:c", "mcp"),
                                       (" http:GET:x", ""), ("http :GET:x", ""), ("ohne-doppelpunkt", ""),
                                       (":x", ""), ("", ""), (None, ""), (7, ""), (["http:x"], "")])
def test_zielart(ziel, art):
    assert pz.zielart(ziel) == art


@pytest.mark.parametrize("ziel", GESPERRTE_ZIELE + ["HTTP:GET:x", " direct:a:b", "unbekannt:x", "ohne", "", None, 7])
def test_ein_ziel_mit_freien_angaben_gilt_nicht_aus_dem_plan(ziel):
    assert pz.ziel_aus_plan_erlaubt(ziel, None) is False
    assert pz.ziel_aus_plan_erlaubt(ziel, "direct:anderes:ziel") is False


@pytest.mark.parametrize("ziel", ["mcp:a:b:c", "n8n-mcp:n8n.list", "supabase:idea.list", "mirofish:status",
                                  "custom:x:custom.x.y"])
def test_zielarten_ohne_freie_angaben_gelten_aus_dem_plan(ziel):
    assert pz.ziel_aus_plan_erlaubt(ziel, None) is True


def test_ein_recherche_ziel_gilt_nur_aus_dem_verzeichnis():
    # research: schickt den freien Text des Schritts an einen Agenten mit Netz und Dateien.
    assert pz.ziel_aus_plan_erlaubt("research:web", None) is False
    assert pz.ziel_aus_plan_erlaubt("research:web", "research:scrape") is False
    assert pz.ziel_aus_plan_erlaubt("research:web", "research:web") is True


def test_dasselbe_ziel_wie_im_verzeichnis_gilt():
    ziel = "direct:spaces.schedule.execution:list_tasks"
    assert pz.ziel_aus_plan_erlaubt(ziel, ziel) is True
    assert pz.ziel_aus_plan_erlaubt(ziel, ziel + " ") is False


def test_planer_fehler_nennt_jeden_schritt_mit_gesperrtem_ziel():
    plan = Plan("plan_0123456789", "erfundener Satz", "", [
        HopSpec("s1", "x", capability="bubble_list"),
        HopSpec("s2", "x", execution_target="http:GET:http://198.51.100.7/x"),
        HopSpec("s3", "x", execution_target="mcp:a:b:c")])
    (fehler,) = pz.planer_fehler(plan)
    assert "s2" in fehler and "198.51" not in fehler            # der Satz nennt die Art, nie die Adresse
