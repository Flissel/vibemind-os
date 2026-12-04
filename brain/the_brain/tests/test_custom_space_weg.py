"""Custom Spaces im Gehirn: kein Direktweg mehr (Stufe 5 ist abgeschaltet).

Ein Plan, ein Register-Eintrag oder ein getippter Satz erreicht einen Custom Space nie direkt.
Was bleibt: die Tore im Plan-Ausfuehrer, die Ablehnung am Eingang und der Hinweis auf normale Saetze.
Alle Namen, Adressen und Inhalte sind erfunden. Kein Netz: ein Waechter merkt sich jeden Versuch.
"""
from __future__ import annotations

import json
import socket
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import capability_targets  # noqa: E402
from core import custom_spaces as cs  # noqa: E402
from core.plan_executor import PlanExecutor, PlanRecorder  # noqa: E402
from core.plan_schema import HopSpec, Plan  # noqa: E402
from test_custom_spaces import DATEI, EINTRAG, HOST, datei  # noqa: E402,F401  (derselbe Ordner; datei ist eine Fixture)


@pytest.fixture(autouse=True)
def _eigene_ablagen(tmp_path, monkeypatch):
    """Die Tests fuehren echte Plaene aus. Tagebuch und Schatten-Weiche gehoeren nicht in data/."""
    monkeypatch.setenv("MULTIHOP_DIARY_QUEUE", str(tmp_path / "tagebuch.jsonl"))
    monkeypatch.setenv("WEICHE_SCHATTEN", "0")


@pytest.fixture
def pe(tmp_path):
    return PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))


class _Waechter:
    """Merkt sich jeden Versuch, ueber ein Netz zu gehen. Der Custom Space waere nur so erreichbar."""

    def __init__(self):
        self.anfragen = []


@pytest.fixture
def netz_waechter(monkeypatch):
    import requests

    w = _Waechter()

    def gesperrt(*a, **k):
        w.anfragen.append(a)
        raise AssertionError("Netz gerufen")

    monkeypatch.setattr(socket, "create_connection", gesperrt)
    monkeypatch.setattr(requests, "request", gesperrt)
    return w


# ── Die Tore im Plan-Ausfuehrer ─────────────────────────────────────────────────────────
# Kein Plan erreicht einen Custom Space: jeder Schritt mit Custom-Namen oder custom:-Ziel endet mit
# NUR_FESTER_WEG, nichts wird gerufen. Der Weg zum Space fuehrt ueber den Agenten (custom_space_ziel.ablauf).

@pytest.mark.parametrize("plan_id", ["plan_abcdef12", "custom_1", "lesen_1"])
def test_ein_fremder_plan_mit_custom_schritt_wird_abgelehnt(pe, netz_waechter, datei, plan_id):  # noqa: F811
    plan = Plan(plan_id, "erfundener Satz", "", [HopSpec("s1", "x", capability="custom.reisekasse.liste")])
    ergebnis = pe.execute(plan, eingabe_herkunft="getippt")
    assert ergebnis["ok"] is False and netz_waechter.anfragen == []
    assert cs.NUR_FESTER_WEG in json.dumps(ergebnis, ensure_ascii=False)


def test_ein_ausdruecklich_genanntes_custom_ziel_wird_abgelehnt(pe, netz_waechter, datei):  # noqa: F811
    plan = Plan("plan_abcdef12", "s", "", [HopSpec("s1", "x", capability="bubble.list",
                execution_target="custom:reisekasse:custom.reisekasse.anlegen")])
    assert pe.execute(plan, eingabe_herkunft="getippt")["ok"] is False and netz_waechter.anfragen == []


def test_ein_ueber_das_register_aufgeloestes_custom_ziel_wird_abgelehnt(pe, netz_waechter, datei, monkeypatch):  # noqa: F811
    """Befund K1: Eine Faehigkeit im Register, die auf ein custom:-Ziel zeigt (etwa ueber einen
    angenommenen Vorschlag), umging beide Tore und schrieb aus einem nicht getippten Plan."""
    monkeypatch.setattr(PlanExecutor, "_capture_kg_hits", lambda *a, **k: [])
    pe.capability_router = SimpleNamespace(get_capability=lambda name: (
        {"execution_target": "custom:reisekasse:custom.reisekasse.anlegen"}
        if name == "erfundene_faehigkeit" else None))
    for herkunft in (None, "getippt"):
        plan = Plan("plan_abcdef12", "s", "", [HopSpec("s1", "x", capability="erfundene_faehigkeit",
                                                       arg_template='{"betrag": 1}')])
        ergebnis = pe.execute(plan, eingabe_herkunft=herkunft)
        assert ergebnis["ok"] is False and cs.NUR_FESTER_WEG in json.dumps(ergebnis, ensure_ascii=False)
    assert netz_waechter.anfragen == []


@pytest.mark.parametrize("schritt", [
    # Name aus dem Register, ohne Ziel
    {"capability": "custom.reisekasse.liste"},
    {"capability": "custom.reisekasse.anlegen", "arg_template": '{"betrag": 1}'},
    # ausdruecklich ein custom:-Ziel, mit und ohne passenden Namen
    {"capability": "custom.reisekasse.liste", "execution_target": "custom:reisekasse:custom.reisekasse.liste"},
    {"capability": "irgendwas", "execution_target": "custom:reisekasse:custom.reisekasse.anlegen"},
])
@pytest.mark.parametrize("herkunft", [None, "getippt"])
def test_kein_plan_erreicht_einen_custom_space(pe, netz_waechter, datei, herkunft, schritt):  # noqa: F811
    plan = Plan("plan_abcdef12", "erfundener Satz", "", [HopSpec("s1", "x", **schritt)])
    ergebnis = pe.execute(plan, eingabe_herkunft=herkunft)
    s = ergebnis["executed"]["s1"]
    fehler = s.get("error") if isinstance(s, dict) else s.error
    assert ergebnis["ok"] is False and fehler == cs.NUR_FESTER_WEG and netz_waechter.anfragen == []


@pytest.mark.parametrize("schritt", [
    # Seit Stufe 6 nennen openfang:space-* den Agenten und mcp_custom_* die Werkzeuge eines Custom Space.
    {"capability": "irgendwas", "execution_target": "openfang:space-reisekasse"},
    {"capability": "irgendwas", "execution_target": " OpenFang:Space-gibtsnicht "},
    {"capability": "mcp_custom_reisekasse_liste"},
    {"capability": "irgendwas", "execution_target": "mcp:space-reisekasse:openfang:mcp_custom_reisekasse_liste"},
    {"capability": "irgendwas", "execution_target": "mcp:brain-desktop:openfang:MCP_CUSTOM_x_y"},
    # Schreibweisen, die die Ausfuehrer erst normalisieren (lower, Leerraum, - -> _):
    {"capability": "irgendwas", "execution_target": "mcp:x:custom-abc:werkzeug"},
    {"capability": "irgendwas", "execution_target": "mcp:x:CUSTOM_abc:werkzeug"},
    {"capability": "irgendwas", "execution_target": "mcp:x: custom-abc :werkzeug"},
    {"capability": "irgendwas", "execution_target": "openfang: space-abc"},
    {"capability": "irgendwas", "execution_target": "openfang:SPACE_abc"},
])
@pytest.mark.parametrize("herkunft", [None, "getippt"])
def test_kein_plan_erreicht_agent_oder_werkzeug_eines_custom_space(pe, netz_waechter, datei, monkeypatch,  # noqa: F811
                                                                    herkunft, schritt):
    monkeypatch.setattr(PlanExecutor, "_capture_kg_hits", lambda *a, **k: [])
    plan = Plan("plan_abcdef12", "erfundener Satz", "", [HopSpec("s1", "x", **schritt)])
    ergebnis = pe.execute(plan, eingabe_herkunft=herkunft)
    s = ergebnis["executed"]["s1"]
    fehler = s.get("error") if isinstance(s, dict) else s.error
    assert ergebnis["ok"] is False and fehler == cs.NUR_FESTER_WEG and netz_waechter.anfragen == []


@pytest.mark.parametrize("ziel", ["openfang:space-reisekasse",
                                  "mcp:space-reisekasse:openfang:mcp_custom_reisekasse_liste",
                                  "mcp:x:Custom-reisekasse:liste",
                                  "openfang: SPACE_reisekasse"])
def test_ein_register_ziel_auf_agent_oder_werkzeug_eines_custom_space_wird_abgelehnt(
        pe, netz_waechter, datei, monkeypatch, ziel):  # noqa: F811
    monkeypatch.setattr(PlanExecutor, "_capture_kg_hits", lambda *a, **k: [])
    pe.capability_router = SimpleNamespace(get_capability=lambda name: (
        {"execution_target": ziel} if name == "erfundene_faehigkeit" else None))
    plan = Plan("plan_abcdef12", "s", "", [HopSpec("s1", "x", capability="erfundene_faehigkeit", arg_template="{}")])
    ergebnis = pe.execute(plan, eingabe_herkunft="getippt")
    s = ergebnis["executed"]["s1"]
    fehler = s.get("error") if isinstance(s, dict) else s.error
    assert ergebnis["ok"] is False and fehler == cs.NUR_FESTER_WEG and netz_waechter.anfragen == []


def test_die_zielart_custom_gibt_es_nicht_mehr(datei):  # noqa: F811
    """Der Ausfuehrer der Stufe 5 ist weg: auch wer ihn selbst baut (Hintergrundschleife, Register),
    bekommt keinen."""
    for ziel in ("custom:reisekasse:custom.reisekasse.liste", "custom:x:y"):
        with pytest.raises(ValueError):
            capability_targets.build_executor(ziel)
    assert "custom" not in capability_targets.supported_kinds()


def test_die_funktionen_der_stufe_5_gibt_es_nicht_mehr():
    from core import custom_space_ziel as zm

    for name in ("aus_satz", "aufruf", "plan_ausstellen", "beleg_von", "einloesen", "antwort", "ziel", "aus_ziel",
                 "Beleg", "Aufruf", "BELEG_FELD"):
        assert not hasattr(cs, name), name
    for name in ("CustomSpaceZiel", "daten_abholen"):
        assert not hasattr(zm, name), name
    assert cs.NORMALE_SAETZE == "Custom Spaces sprichst du jetzt mit normalen Sätzen an."


def test_das_verzeichnis_der_bereiche_loest_keine_custom_namen_auf(datei):  # noqa: F811
    """Das Ziel eines Custom-Schritts setzt nur der Eingang; die allgemeine Aufloesung kennt es nicht."""
    assert capability_targets.resolve_registry_execution_target("custom.reisekasse.liste") is None


def test_der_space_des_schritts(datei):  # noqa: F811
    from core.step_space import space_for_step
    assert space_for_step("custom.reisekasse.liste", "") == "custom.reisekasse"
    # Nur noch ueber den Namen; ein custom:-Ziel allein kennt niemand mehr.
    assert space_for_step("", "custom:reisekasse:custom.reisekasse.liste") is None


def test_ohne_zusatzdatei_bleibt_der_space_eines_schritts_wie_bisher(monkeypatch):
    monkeypatch.delenv(cs.DATEI_ENV, raising=False); cs.laden(neu=True)
    from core.step_space import space_for_step
    assert space_for_step("custom.reisekasse.liste", "") is None
    assert space_for_step("code.status", "") == "coding"


# ── Der Eingang: Hinweis auf normale Saetze, Ablehnung ohne Beleg ───────────────────────
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from core.desktop_tagesrest import KOPF_EINGABE, SCHLUESSEL_NAME, eingabe_zeichen  # noqa: E402
from core.herkunft import ABLEHNUNG  # noqa: E402
from web.routers.introspection import router  # noqa: E402

SCHWACH = {"level": "medium", "score": 0.44, "method": "qwen-cosine", "reason": "x"}
_SCHLUESSEL = "erfundener-testschluessel-mit-genug-zeichen-0123456789"


class _Planer:
    """Zaehlt, ob der Planer (ein Modell) gefragt wurde; liefert nie einen Plan."""

    def __init__(self):
        self.aufrufe = 0

    async def aplan(self, intent, context=None):
        self.aufrufe += 1
        return None


class _Klassierer:
    def classify(self, intent):
        return dict(SCHWACH)


@pytest.fixture
def modell(monkeypatch):
    """Alles, was ein Modell ist: der Planer und das Chat-Modell. ``aufrufe`` zaehlt beide."""
    from core import chat_ereignis

    zaehler = SimpleNamespace(aufrufe=0, planer=_Planer())

    async def chat(*a, **k):
        zaehler.aufrufe += 1
        return None

    monkeypatch.setattr(chat_ereignis, "antwort", chat)
    return zaehler


def _client_bauen(monkeypatch, tmp_path, modell):
    import core.difficulty_router as dr

    monkeypatch.setattr(dr, "get_router", lambda: _Klassierer())
    monkeypatch.setenv("SOM_NOPLAN_FALLBACK", "0")
    monkeypatch.setenv("MULTI_VERB_ROUTING", "0")
    monkeypatch.setenv(SCHLUESSEL_NAME, _SCHLUESSEL)
    app = FastAPI()
    app.include_router(router)
    app.state.plan_executor = PlanExecutor(kg=SimpleNamespace(client=object()),
                                           recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))
    app.state.multihop_planner = modell.planer
    app.state.final_synthesizer = None
    return TestClient(app)


@pytest.fixture
def client(monkeypatch, tmp_path, modell, datei):  # noqa: F811
    return _client_bauen(monkeypatch, tmp_path, modell)


@pytest.fixture
def client_ohne_datei(monkeypatch, tmp_path, modell):
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)
    return _client_bauen(monkeypatch, tmp_path, modell)


def _frage(client, satz, *, getippt=False, **mehr):
    """Ein Satz an den Eingang. ``getippt``: mit dem Beleg der App fuer genau diesen Satz."""
    koerper = {"intent": satz, **mehr}
    koepfe = {}
    if getippt:
        koerper["context"] = {"eingabe": "getippt"}
        koepfe[KOPF_EINGABE] = eingabe_zeichen(_SCHLUESSEL, satz, int(time.time()))
    return client.post("/api/multihop/execute", json=koerper, headers=koepfe).json()


def _alle_modelle(modell) -> int:
    return modell.aufrufe + modell.planer.aufrufe


@pytest.mark.parametrize("satz", ["custom.reisekasse.liste", 'custom.reisekasse.anlegen {"betrag": 12}',
                                  "custom.reisekasse.gibts_nicht", "custom.reisekasse.liste bitte"])
def test_genauer_custom_satz_getippt_bekommt_den_hinweis(client, netz_waechter, modell, satz):
    """Hier steht spaeter der Weg ueber Weiche und Agent. Bis dahin: ein fester Satz, nichts gerufen,
    kein Modell. Bekannte und unbekannte Namen bekommen denselben Satz."""
    r = _frage(client, satz, getippt=True)
    assert r["ok"] is False and r["final_text"] == cs.NORMALE_SAETZE and "daten" not in r
    assert netz_waechter.anfragen == [] and _alle_modelle(modell) == 0


def test_auch_mit_erzwungenem_planer_erreicht_ein_custom_satz_kein_modell(client, netz_waechter, modell):
    r = _frage(client, "custom.reisekasse.liste", getippt=True, force_planner=True)
    assert r["final_text"] == cs.NORMALE_SAETZE and _alle_modelle(modell) == 0


@pytest.mark.parametrize("satz", ["custom.reisekasse.liste", 'custom.reisekasse.anlegen {"betrag": 12}',
                                  "custom.reisekasse.gibts_nicht", "custom.reisekasse.liste bitte"])
def test_genauer_custom_satz_ohne_beleg_bekommt_die_ablehnung(client, netz_waechter, modell, satz):
    """Befund K2. Dieselbe Antwort fuer bekannte und unbekannte Namen: wer nicht tippt, erfaehrt
    auch nicht, welche Custom Spaces es gibt."""
    r = _frage(client, satz)
    assert r["ok"] is False and r["final_text"] == ABLEHNUNG and "daten" not in r
    assert netz_waechter.anfragen == [] and _alle_modelle(modell) == 0


def test_ein_falscher_beleg_der_app_zaehlt_nicht(client, netz_waechter):
    koepfe = {KOPF_EINGABE: eingabe_zeichen("ein-anderer-schluessel-mit-genug-zeichen-0123456789",
                                            "custom.reisekasse.liste", int(time.time()))}
    r = client.post("/api/multihop/execute", headers=koepfe,
                    json={"intent": "custom.reisekasse.liste", "context": {"eingabe": "getippt"}}).json()
    assert r["final_text"] == ABLEHNUNG and netz_waechter.anfragen == []


def test_ein_mitgebrachter_plan_erreicht_keinen_custom_space(client, netz_waechter):
    plan = {"plan_id": "plan_abcdef12", "intent": "x", "rationale": "", "hops": [
        {"step_id": "s1", "description": "x", "capability": "custom.reisekasse.liste"}]}
    r = _frage(client, "x", getippt=True, plan=plan)
    assert r["ok"] is False and netz_waechter.anfragen == []
    # Seit dem Riegel fuer mitgebrachte Plaene (core/plan_ziele) endet er schon am Eingang.
    from core import plan_ziele as pz
    assert r["final_text"] == pz.ABLEHNUNG


def test_ohne_zusatzdatei_geht_ein_custom_satz_den_bisherigen_weg(client_ohne_datei):
    """Ohne Datei gibt es das Wort 'custom' im Gehirn nicht: der Satz laeuft wie jeder unbekannte Satz."""
    r = _frage(client_ohne_datei, "custom.reisekasse.liste")
    assert r.get("weg") not in ("custom", "custom-abgelehnt", "custom-hinweis") and "daten" not in r
    assert r.get("final_text") not in (cs.NORMALE_SAETZE, ABLEHNUNG)


def test_ein_gewoehnlicher_satz_bleibt_unberuehrt(client):
    r = _frage(client, "erfundener gewöhnlicher Satz")
    assert r.get("final_text") != cs.NORMALE_SAETZE and r.get("weg") not in ("custom", "custom-hinweis")


# ── Der Riegel im allgemeinen HTTP-Ziel (Zweites Gegenlesen, Endstand 16f85bbe) ──────────

@pytest.mark.parametrize("ziel", ["http:GET:http://198.51.100.7:6201/api/belege",
                                  "http:POST:http://198.51.100.7:6201/api/belege",
                                  "http:GET:198.51.100.7:6202/api/x"])
def test_das_allgemeine_http_ziel_erreicht_keinen_custom_space(pe, datei, monkeypatch, ziel):  # noqa: F811
    """Befund K-B: Ein mitgebrachter Plan mit http:-Ziel rief den Custom Space ohne Beleg und ohne
    "getippt"; die Antwort stand im Plan-Protokoll und waere in eine Synthese gegangen."""
    import requests

    gerufen = []
    monkeypatch.setattr(requests, "request", lambda *a, **k: gerufen.append(a) or (_ for _ in ()).throw(AssertionError("gerufen")))
    monkeypatch.setattr(PlanExecutor, "_capture_kg_hits", lambda *a, **k: [])
    # Seit dem Riegel core/plan_ziele endet ein http:-Ziel nur aus dem Plan schon davor. Damit hier
    # weiter die Sperre im HTTP-Ziel geprueft wird, steht das Ziel im Verzeichnis (wie aus capabilities.yaml).
    from verzeichnis_attrappe import Verzeichnis
    pe.capability_router = Verzeichnis({"testziel_http": ziel}, darunter=pe.capability_router)
    plan = Plan("plan_abcdef12", "x", "", [HopSpec("s1", "x", capability="testziel_http", execution_target=ziel,
                                                   arg_template="{}")])
    ergebnis = pe.execute(plan, eingabe_herkunft="getippt")
    assert ergebnis["ok"] is False and gerufen == []
    assert cs.NUR_FESTER_WEG in json.dumps(ergebnis, ensure_ascii=False)


@pytest.mark.parametrize("ziel", ["http:GET:http://198.51.100.7:6201/api/belege",
                                  "http:GET:198.51.100.7:6202/api/x"])
def test_ein_http_ziel_nur_aus_dem_plan_endet_am_riegel(pe, datei, monkeypatch, ziel):  # noqa: F811
    import requests
    from core import plan_ziele as pz

    gerufen = []
    monkeypatch.setattr(requests, "request", lambda *a, **k: gerufen.append(a) or (_ for _ in ()).throw(AssertionError("gerufen")))
    monkeypatch.setattr(PlanExecutor, "_capture_kg_hits", lambda *a, **k: [])
    plan = Plan("plan_abcdef12", "x", "", [HopSpec("s1", "x", execution_target=ziel, arg_template="{}")])
    ergebnis = pe.execute(plan, eingabe_herkunft="getippt")
    assert ergebnis["ok"] is False and gerufen == []
    assert ergebnis["executed"]["s1"]["error"] == pz.NUR_VERZEICHNIS


def test_ohne_zusatzdatei_bleibt_das_allgemeine_http_ziel_wie_es_war(monkeypatch):
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)
    import requests

    gerufen = []

    class _Antwort:
        headers = {"content-type": "application/json"}

        def raise_for_status(self): pass
        def json(self): return {"ok": True}

    monkeypatch.setattr(requests, "request", lambda *a, **k: gerufen.append(a) or _Antwort())
    r = capability_targets.build_executor("http:GET:http://198.51.100.7:6201/api/belege").call_with_arg({})
    assert r["ok"] is True and len(gerufen) == 1


@pytest.mark.parametrize("name", ["custom.reisekasse.liste", "custom.reisekasse.gibts_nicht",
                                  "custom.anderer.liste", "custom."])
def test_ein_fremder_plan_erfaehrt_nicht_welche_custom_namen_es_gibt(pe, netz_waechter, datei, monkeypatch, name):  # noqa: F811
    """Befund W-1: bekannter Name gab "nur ueber den festen Weg", unbekannter "no execution target"."""
    monkeypatch.setattr(PlanExecutor, "_capture_kg_hits", lambda *a, **k: [])
    plan = Plan("plan_abcdef12", "x", "", [HopSpec("s1", "x", capability=name)])
    ergebnis = pe.execute(plan, eingabe_herkunft=None)
    schritt = ergebnis["executed"]["s1"]
    fehler = schritt.get("error") if isinstance(schritt, dict) else schritt.error
    assert ergebnis["ok"] is False and fehler == cs.NUR_FESTER_WEG and netz_waechter.anfragen == []
