"""Feste Aufrufe des Ideen-Space im Plan-Ausfuehrer (laedt plan_executor, also torch)."""

from __future__ import annotations

from pathlib import Path
import copy
import importlib.util
import json
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "brain" / "the_brain"))

from core.capability_targets import McpExecutor, resolve_registry_execution_target
from core.capability_validator import CapabilityValidator
from core.plan_executor import PlanExecutor
from core.plan_schema import HopSpec
from core import world_observer


def _kartenregeln():
    """Ueber den Pfad geladen, damit der Test nicht vom Startordner abhaengt."""
    spec = importlib.util.spec_from_file_location(
        "kartenregeln_unter_test", ROOT / "spaces" / "_contract" / "kartenregeln.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _quittung(inhalt):
    return {"content": [{"type": "text", "text": json.dumps(inhalt)}], "isError": False}


class _Executor:
    def __init__(self, result=None) -> None:
        self.calls = []
        self.result = {} if result is None else result

    def call_with_arg(self, arg, arg_kwarg=None, extra_params=None):
        self.calls.append((arg, arg_kwarg))
        return {"ok": True, "result": self.result}

    def is_resolvable(self) -> bool:
        return True


class _Validator:
    def __init__(self, *, verified=True, raises=False) -> None:
        self.calls = []
        self.verified = verified
        self.raises = raises

    def validate(self, config, **kwargs):
        self.calls.append((copy.deepcopy(config), kwargs.get("arg")))
        if self.raises:
            raise RuntimeError("sensitive validator failure")
        return {"valid": self.verified is True, "kind": config["kind"],
                "on_fail": "block", "verified": self.verified}


def _hop(event_id: str, argumente, **kwargs) -> HopSpec:
    return HopSpec(
        step_id="s1", description=event_id, capability=event_id,
        arg_template=argumente if isinstance(argumente, str) else json.dumps(argumente), **kwargs,
    )


def _lauf(monkeypatch, hop, *, executor=None, validator=None, plan_ctx=None):
    built = []
    executor = executor or _Executor(_quittung([{"id": "n1"}]))
    monkeypatch.setattr("core.plan_executor.PlanExecutor._capture_kg_hits", lambda *args: [])
    monkeypatch.setattr("core.capability_targets.build_executor",
                        lambda target: built.append(target) or executor)
    result = PlanExecutor(validator=validator)._exec_hop(hop, {}, **({"plan_ctx": plan_ctx} if plan_ctx else {}))
    return result, built, executor


@pytest.mark.parametrize("event_id, agent, werkzeug", [
    ("idea.create", "brain-ideas", "idea_create"),
    ("idea.update", "brain-ideas", "idea_update"),
    ("idea.list", "brain-ideas", "idea_list"),
    ("idea.format", "brain-ideas", "idea_format"),
    ("idea.arrange", "brain-ideas", "idea_arrange"),
    ("idea.auto_link", "brain-ideas", "idea_auto_link"),
    ("idea.rate", "brain-ideas", "idea_rate"),
    ("idea.rate_reason", "brain-ideas", "bewertung_begruenden"),
    ("idea.rate_reason_delete", "brain-ideas", "bewertung_entfernen"),
    ("idea.delete", "brain-ideas", "idea_delete"),
    ("idea.einordnen", "brain-ideas", "bubble_einordnung"),
    ("idea.prototyp", "brain-ideas", "idea_prototyp"),
    ("idea.verweis", "brain-ideas", "idea_verweis"),
    ("bubble.rate", "brain-bubbles", "bubble_rate"),
    ("bubble.delete", "brain-bubbles", "bubble_delete"),
    ("bubble.promote", "brain-bubbles", "bubble_promote"),
])
def test_verzeichnis_bindet_jedes_ereignis_an_den_ideen_server(event_id, agent, werkzeug) -> None:
    assert resolve_registry_execution_target(event_id) == f"mcp:{agent}:spaces-ideas:{werkzeug}"


def test_aelterer_weg_bleibt_unveraendert() -> None:
    assert resolve_registry_execution_target("idea.connect") == "mcp:brain-ideas:spaces-ideas:idea_connect"
    assert resolve_registry_execution_target("idea.aenderung_zurueck") == (
        "mcp:brain-ideas:spaces-ideas:aenderung_zurueck")
    assert resolve_registry_execution_target("bubble.create") == "mcp:brain-bubbles:spaces-ideas:bubble_create"


def test_schreibender_schritt_schickt_nur_kennungen_und_wird_nachgeprueft(monkeypatch) -> None:
    validator = _Validator()
    argumente = {"id": "n1", "score": 80}

    result, built, executor = _lauf(
        monkeypatch, _hop("idea.rate", argumente, execution_target="supabase:idea.rate", arg_kwarg="idea_name"),
        validator=validator)

    assert result.ok is True
    assert built == ["mcp:brain-ideas:spaces-ideas:idea_rate"]
    assert executor.calls == [(argumente, None)]
    assert validator.calls == [({
        "kind": "truth:supabase_ideen_fest", "on_fail": "block", "require_verified": True,
        "postcondition": {"check": "supabase_ideen_fest", "ereignis": "idea.rate"},
    }, argumente)]


@pytest.mark.parametrize("einordnung", ["marketing", ""])
def test_einordnung_kommt_auch_leer_beim_werkzeug_an(monkeypatch, einordnung) -> None:
    validator = _Validator()
    argumente = {"bubble_id": "bub1", "einordnung": einordnung}

    result, built, executor = _lauf(monkeypatch, _hop("idea.einordnen", argumente), validator=validator,
                                    executor=_Executor(_quittung(argumente)))

    assert result.ok is True, result.error
    assert built == ["mcp:brain-ideas:spaces-ideas:bubble_einordnung"]
    assert executor.calls == [(argumente, None)]
    assert validator.calls[0][1] == argumente


def _befoerdern_bestaetigt(bubble_id: str) -> dict:
    """Wie nach "Befördere diese Bubble" und "Ja": Argumente mit dem Schluessel der Rueckfrage."""
    from core import befoerdern_bestaetigung as bf
    bf.fragen({"bubble_id": bubble_id}, "")
    return bf.satz_pruefen("Ja")["argumente"]


def test_bubble_ereignis_laeuft_im_namen_des_bubble_agenten(monkeypatch) -> None:
    result, built, executor = _lauf(
        monkeypatch, _hop("bubble.promote", _befoerdern_bestaetigt("bub1")), validator=_Validator(),
        executor=_Executor(_quittung({"id": "p1", "from_idea_id": "bub1"})))

    assert result.ok is True
    assert built == ["mcp:brain-bubbles:spaces-ideas:bubble_promote"]
    assert executor.calls == [({"bubble_id": "bub1"}, None)]      # der Schluessel geht nicht ans Werkzeug


@pytest.mark.parametrize("argumente", [
    {"bubble_id": "bub1"},                                   # Planer ohne Rueckfrage
    {"bubble_id": "bub1", "bestaetigung": "0123456789abcdef"},  # erfundener Schluessel
    "",
])
def test_befoerdern_ohne_schluessel_laeuft_nicht(monkeypatch, argumente) -> None:
    from core import befoerdern_bestaetigung as bf
    result, built, executor = _lauf(monkeypatch, _hop("bubble.promote", argumente), validator=_Validator())

    assert result.ok is False and bf.OHNE_SCHLUESSEL in result.error
    assert executor.calls == []


def test_befoerdern_schluessel_gilt_nur_fuer_seine_bubble_und_nur_einmal(monkeypatch) -> None:
    from core import befoerdern_bestaetigung as bf
    fremd = {**_befoerdern_bestaetigt("bub1"), "bubble_id": "bub2"}
    result, _built, executor = _lauf(monkeypatch, _hop("bubble.promote", fremd), validator=_Validator())
    assert result.ok is False and executor.calls == []

    argumente = _befoerdern_bestaetigt("bub1")
    erst, _b, _e = _lauf(monkeypatch, _hop("bubble.promote", argumente), validator=_Validator(),
                         executor=_Executor(_quittung({"id": "p1", "from_idea_id": "bub1"})))
    noch_mal, _b, executor = _lauf(monkeypatch, _hop("bubble.promote", argumente), validator=_Validator())
    assert erst.ok is True
    assert noch_mal.ok is False and bf.OHNE_SCHLUESSEL in noch_mal.error and executor.calls == []


# ── Prototyp bestellen: getippt, mit dem Schluessel des festen Satzes, mit Beleg ──

GETIPPT = {"plan_id": "ideen_1795000000000", "eingabe_herkunft": "getippt"}
KARTE = "c" * 32
BESTELLT = {"bubble_id": "bub1", "karte": KARTE, "auftrag": "abcdefgh12345678", "stand": "wartet"}


def _bestellen(monkeypatch, argumente, plan_ctx=GETIPPT, executor=None):
    monkeypatch.setenv("VIBEMIND_RUECKWEG_SECRET", "testschluessel-stadtfest")
    return _lauf(monkeypatch, _hop("idea.prototyp", argumente, retries=3), validator=_Validator(), plan_ctx=plan_ctx,
                 executor=executor or _Executor(_quittung(BESTELLT)))


@pytest.mark.parametrize("marke", [{}, {"marke": "stadtfest"}])
def test_bestellung_traegt_den_beleg_nur_zum_werkzeug(monkeypatch, marke) -> None:
    from core.prototyp_bestellung import mit_schluessel
    regeln = _kartenregeln()
    argumente = {"bubble_id": "bub1", **marke}

    result, built, executor = _bestellen(monkeypatch, mit_schluessel(argumente))

    assert result.ok is True, result.error
    assert built == ["mcp:brain-ideas:spaces-ideas:idea_prototyp"]
    [(gesendet, kwarg)] = executor.calls
    beleg = gesendet.pop("beleg")
    assert (gesendet, kwarg) == (argumente, None)          # ohne den Schluessel des Satzes
    assert regeln.beleg_pruefen("testschluessel-stadtfest", beleg, "idea_prototyp", argumente,
                                "ideen_1795000000000", time.time()) == ""
    assert result.rendered_arg == argumente and "beleg" not in str(vars(result))


@pytest.mark.parametrize("argumente", [
    {"bubble_id": "bub1"},                                       # Planer ohne den festen Satz
    {"bubble_id": "bub1", "bestaetigung": "0123456789abcdef"},   # erfundener Schluessel
    {"bubble_id": "bub1", "bestaetigung": None},
    [], "", "Stadtfest",
])
def test_bestellen_ohne_schluessel_laeuft_nicht(monkeypatch, argumente) -> None:
    from core.prototyp_bestellung import NUR_GETIPPT
    result, _built, executor = _bestellen(monkeypatch, argumente)
    assert result.ok is False and result.error == NUR_GETIPPT
    assert executor.calls == []


@pytest.mark.parametrize("herkunft", [None, "", "gesprochen_belegt", "unbekannt", True])
def test_bestellen_nur_getippt(monkeypatch, herkunft) -> None:
    from core.prototyp_bestellung import NUR_GETIPPT, mit_schluessel
    result, _built, executor = _bestellen(monkeypatch, mit_schluessel({"bubble_id": "bub1"}),
                                          {**GETIPPT, "eingabe_herkunft": herkunft})
    assert result.ok is False and result.error == NUR_GETIPPT
    assert executor.calls == []


def test_das_verzeichnis_verlangt_den_betreiber_auch_ohne_plan_ausfuehrer() -> None:
    from core.capability_targets import find_registered_mcp_authority
    from core.herkunft import tor_mcp
    instanz = find_registered_mcp_authority("brain-ideas", "spaces-ideas", "idea_prototyp")
    assert instanz.required_origin == "betreiber"
    assert tor_mcp(None, "spaces-ideas", "idea_prototyp", instanz.required_origin) is False
    assert find_registered_mcp_authority("brain-ideas", "spaces-ideas", "idea_verweis").required_origin == ""


def test_schluessel_der_bestellung_gilt_einmal_kurz_und_nur_fuer_seine_bubble(monkeypatch) -> None:
    from core import prototyp_bestellung as pb
    argumente = pb.mit_schluessel({"bubble_id": "bub1"})
    fremd, _b, executor = _bestellen(monkeypatch, {**argumente, "bubble_id": "bub2"})
    assert fremd.error == pb.NUR_GETIPPT and executor.calls == []

    argumente = pb.mit_schluessel({"bubble_id": "bub1"})
    assert _bestellen(monkeypatch, argumente)[0].ok is True
    noch_mal, _b, executor = _bestellen(monkeypatch, argumente)
    assert noch_mal.error == pb.NUR_GETIPPT and executor.calls == []

    argumente = pb.mit_schluessel({"bubble_id": "bub1"})
    spaeter = time.time() + pb.SCHLUESSEL_GILT_S + 1
    monkeypatch.setattr(pb, "_jetzt", lambda: spaeter)
    abgelaufen, _b, executor = _bestellen(monkeypatch, argumente)
    assert abgelaufen.error == pb.NUR_GETIPPT and executor.calls == []


def test_ohne_beleg_schluessel_im_gehirn_geht_nichts_hinaus(monkeypatch) -> None:
    from core import ideen_abkuerzung as abk
    from core.prototyp_bestellung import mit_schluessel
    monkeypatch.setattr("core.config.get_secret", lambda name, *a, **k: None)
    result, _built, executor = _bestellen(monkeypatch, mit_schluessel({"bubble_id": "bub1"}))
    assert result.ok is False and "herkunft_unbelegt: schluessel_fehlt" in result.error
    assert executor.calls == []
    assert abk.fehlersatz(result.error, "idea.prototyp") == "Der Auftrag kam ohne gültigen Beleg an; geändert ist nichts."


def test_eine_gescheiterte_bestellung_wird_nicht_wiederholt(monkeypatch) -> None:
    from core.prototyp_bestellung import mit_schluessel

    class Scheitert(_Executor):
        def call_with_arg(self, arg, arg_kwarg=None, extra_params=None):
            self.calls.append(arg)
            return {"ok": False, "error": "timed out"}

    result, _built, executor = _bestellen(monkeypatch, mit_schluessel({"bubble_id": "bub1"}), executor=Scheitert())
    assert result.ok is False and len(executor.calls) == 1


@pytest.mark.parametrize("event_id, argumente", [
    ("idea.rate", "Preise"),                                   # Name statt Kennung
    ("idea.rate", {"id": "", "score": 80}),                    # leere Kennung
    ("idea.rate", {"idea_name": "Preise", "score": 80}),
    ("idea.format", {"id": "n1"}),
    ("idea.create", {"title": "Preise"}),
])
def test_ohne_kennung_gibt_es_eine_rueckfrage_und_keinen_aufruf(monkeypatch, event_id, argumente) -> None:
    result, built, executor = _lauf(monkeypatch, _hop(event_id, argumente), validator=_Validator())

    assert result.ok is False
    assert result.error.startswith("clarification required")
    assert built == [] and executor.calls == []


def test_schreiben_ohne_pruefer_wird_nicht_ausgefuehrt(monkeypatch) -> None:
    result, built, _ = _lauf(monkeypatch, _hop("idea.rate", {"id": "n1", "score": 80}), validator=None)

    assert result.ok is False
    assert result.error == "canonical idea.rate validator unavailable"
    assert built == []


def test_lesen_braucht_keinen_pruefer(monkeypatch) -> None:
    result, built, executor = _lauf(
        monkeypatch, _hop("idea.list", {"bubble_id": "bub1"}), validator=None,
        executor=_Executor(_quittung([{"id": "n1", "title": "Preise"}])))

    assert result.ok is True
    assert built == ["mcp:brain-ideas:spaces-ideas:idea_list"]
    assert executor.calls == [({"bubble_id": "bub1"}, None)]


@pytest.mark.parametrize("validator, meldung", [
    (_Validator(verified=False), "validator blocked: canonical idea.rate truth unverified"),
    (_Validator(verified=None), "validator blocked: canonical idea.rate truth unverified"),
    (_Validator(raises=True), "validator blocked: canonical idea.rate validator error"),
])
def test_nicht_bestaetigter_zustand_blockiert_den_schritt(monkeypatch, validator, meldung) -> None:
    result, _, executor = _lauf(monkeypatch, _hop("idea.rate", {"id": "n1", "score": 80}), validator=validator)

    assert len(executor.calls) == 1
    assert result.ok is False
    assert result.error == meldung
    assert "sensitive" not in str(result.error)


def test_pruefer_liest_den_zustand_mit_den_kennungen_der_quittung(monkeypatch) -> None:
    gesehen = []

    def beobachte(pc):
        gesehen.append(pc)
        return type("V", (), {"verified_ok": True, "verdict": "VERIFIED", "reason": "ok", "signal": {}})()

    monkeypatch.setattr(world_observer, "observe", beobachte)
    verdict = CapabilityValidator().validate(
        {"kind": "truth:supabase_ideen_fest", "on_fail": "block",
         "postcondition": {"check": "supabase_ideen_fest", "ereignis": "idea.update"}},
        intent="x", arg={"id": "n1", "title": "Neu {mit Klammer}"},
        raw_result=_quittung([{"id": "n1"}]),
    )

    assert verdict["valid"] is True and verdict["verified"] is True
    assert gesehen == [{"check": "supabase_ideen_fest", "erwartet": {
        "art": "zeile", "tabelle": "canvas_nodes", "id": "n1", "felder": {"title": "Neu {mit Klammer}"},
    }}]


def test_pruefer_bestaetigt_nichts_bei_fehlertext_in_der_quittung(monkeypatch) -> None:
    monkeypatch.setattr(world_observer, "observe", lambda pc: pytest.fail("darf nicht lesen"))
    verdict = CapabilityValidator().validate(
        {"kind": "truth:supabase_ideen_fest", "on_fail": "block",
         "postcondition": {"check": "supabase_ideen_fest", "ereignis": "idea.rate"}},
        intent="x", arg={"id": "n1", "score": 80}, raw_result=_quittung({"error": "idea_not_found"}),
    )

    assert verdict["valid"] is False and verdict["verified"] is None


def test_satz_mit_kontext_laeuft_als_ein_fester_schritt_durch(monkeypatch) -> None:
    """Abkuerzung -> Plan-Schritt -> Ideen-Server, ohne Planer und ohne Modell."""
    from core.ideen_abkuerzung import arg_vorlage, loese

    # Kennungen in der Form der Datenbank: seit ist_kennung (23.11.2026) ruft die Abkuerzung
    # mit "bub1" nie auf, sondern fragt zurueck (die App hatte die lokale Zahl "1" geschickt).
    neu = "7f3a0000-0000-4000-8000-000000000001"
    kontext = {"space": "ideas", "bubble": {"id": "b0b1e001", "title": "Messe"},
               "cards": [{"id": "a0000001", "title": "Preise"}], "new_id": neu}
    treffer = loese("Halt fest: Preis {{state.x}} klaeren", kontext)
    hop = HopSpec(step_id="s1", description="x", capability=treffer["capability"],
                  arg_template=arg_vorlage(treffer["argumente"]))

    result, built, executor = _lauf(
        monkeypatch, hop, validator=_Validator(),
        executor=_Executor(_quittung([{"id": neu}])))

    assert result.ok is True
    assert built == ["mcp:brain-ideas:spaces-ideas:idea_create"]
    assert executor.calls == [(
        {"bubble_id": "b0b1e001", "title": "Preis {{state.x}} klaeren", "id": neu}, None)]
    # Mit einer Kennung ausserhalb der Datenbank-Form: Rueckfrage statt Aufruf.
    assert "rueckfrage" in loese("Halt fest: x", {**kontext, "bubble": {"id": "bub1", "title": "Messe"}})


def test_plan_started_nennt_den_space_des_ersten_schritts() -> None:
    from core.plan_executor import _space_des_plans
    from core.plan_schema import Plan

    def plan(*faehigkeiten):
        return Plan(plan_id="p1", intent="x", rationale="x",
                    hops=[HopSpec(step_id=f"s{i}", description=f, capability=f)
                          for i, f in enumerate(faehigkeiten)])

    assert _space_des_plans(plan("idea.rate")) == "ideas"
    assert _space_des_plans(plan("bubble.promote")) == "bubbles"
    assert _space_des_plans(plan("gibt_es_nicht", "idea.format")) == "ideas"
    assert _space_des_plans(plan("gibt_es_nicht")) is None
    assert _space_des_plans(None) is None


def test_ausfuehrer_haengt_die_plan_kennung_an_die_neuen_schreibenden_werkzeuge() -> None:
    for werkzeug in ("idea_format", "idea_arrange", "idea_auto_link", "idea_rate", "bewertung_begruenden",
                     "bubble_einordnung", "idea_prototyp", "idea_verweis"):
        executor = McpExecutor(f"mcp:brain-ideas:spaces-ideas:{werkzeug}")
        assert executor._mit_aenderung_id({"id": "n1"}, "plan_7")["aenderung_id"] == "plan_7"
    assert "aenderung_id" not in McpExecutor("mcp:brain-ideas:spaces-ideas:idea_list")._mit_aenderung_id({}, "plan_7")
    assert "aenderung_id" not in McpExecutor("mcp:brain-ideas:spaces-ideas:idea_connect")._mit_aenderung_id(
        {"from_id": "a", "to_id": "b"}, "plan_7")
