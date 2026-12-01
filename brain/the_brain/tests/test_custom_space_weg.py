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


@pytest.fixture(autouse=True)
def _eigene_ablagen(tmp_path, monkeypatch):
    """Die Tests fuehren echte Plaene aus. Tagebuch und Schatten-Weiche gehoeren nicht in data/."""
    monkeypatch.setenv("MULTIHOP_DIARY_QUEUE", str(tmp_path / "tagebuch.jsonl"))
    monkeypatch.setenv("WEICHE_SCHATTEN", "0")


@pytest.fixture
def attrappe(monkeypatch):
    a = _Attrappe()
    monkeypatch.setattr(capability_targets, "build_executor", a.bauen)
    return a


@pytest.fixture
def pe(tmp_path):
    return PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))


import time  # noqa: E402

from core import custom_space_ziel as zm  # noqa: E402


class _Leitung:
    """Steht fuer das Netz zum Custom Space: der echte Ausfuehrer laeuft, nur der HTTP-Aufruf nicht."""

    def __init__(self):
        self.anfragen, self.inhalt, self.status, self.roh = [], [], 200, None

    def __call__(self, inhalt, status=200):
        self.inhalt, self.status, self.roh = inhalt, status, None

    def holen(self, aufruf):
        self.anfragen.append(aufruf)
        if self.status >= 400:
            raise zm._Gescheitert(f"Status {self.status}", self.status, gesendet=True)
        return self.status, (self.roh if self.roh is not None else json.dumps(self.inhalt).encode("utf-8"))


@pytest.fixture
def space_antwortet(monkeypatch):
    leitung = _Leitung()
    monkeypatch.setattr(zm, "_holen", leitung.holen)
    return leitung



# ── Aufgabe 5: die Tore im Plan-Ausfuehrer ──────────────────────────────────────────────
# Seit dem Gegenlesen: Der Eingang stellt je Satz einen geheimen, einmaligen Beleg aus und haengt
# ihn an den Schritt. Der Ausfuehrer selbst loest ihn ein; ohne Beleg ruft er nichts.

def _plan(name="custom.belege_kosten.liste", angaben=None, getippt=True):
    return cs.plan_ausstellen("erfundener Satz", name, angaben or {}, getippt=getippt)


def test_ein_ausgestellter_plan_laeuft_ohne_agent(pe, attrappe, datei):  # noqa: F811
    plan = _plan(angaben={"monat": "2026-11"})
    ergebnis = pe.execute(plan, eingabe_herkunft="getippt")
    assert ergebnis["ok"] is True and attrappe.ziele == ["custom:belege_kosten:custom.belege_kosten.liste"]
    (arg, extra), = attrappe.argumente
    assert arg is None and set(extra) == {"_custom_beleg"} and extra["_custom_beleg"] == cs.beleg_von(plan.hops[0])


def test_der_beleg_steht_nicht_im_plan_und_laesst_sich_nicht_mitbringen(datei):  # noqa: F811
    plan = _plan()
    beleg = cs.beleg_von(plan.hops[0])
    assert isinstance(beleg, str) and len(beleg) >= 32
    assert beleg not in json.dumps(plan.to_dict(), ensure_ascii=False) and beleg not in plan.plan_id
    roh = plan.to_dict()
    roh["hops"][0]["_custom_beleg"] = beleg
    with pytest.raises(Exception):
        Plan.from_dict(roh)                                   # ein fremdes Feld am Schritt ist kein Plan


def test_zwei_plaene_in_derselben_millisekunde_haben_verschiedene_kennungen(datei, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cs.time, "time", lambda: 1796126400.123)
    kennungen = {_plan().plan_id for _ in range(50)}
    belege = {cs.beleg_von(_plan().hops[0]) for _ in range(50)}
    assert len(kennungen) == 50 and len(belege) == 50


def test_ein_beleg_gilt_einmal_und_nur_fuer_seine_faehigkeit(datei):  # noqa: F811
    plan = _plan("custom.belege_kosten.liste", {"monat": "2026-11"})
    beleg = cs.beleg_von(plan.hops[0])
    assert cs.einloesen(beleg, "custom.belege_kosten.anlegen") is None     # falsche Faehigkeit: verbraucht
    assert cs.einloesen(beleg, "custom.belege_kosten.liste") is None
    plan = _plan("custom.belege_kosten.liste", {"monat": "2026-11"})
    eintrag = cs.einloesen(cs.beleg_von(plan.hops[0]), "custom.belege_kosten.liste")
    assert (eintrag.name, eintrag.angaben, eintrag.getippt) == ("custom.belege_kosten.liste", {"monat": "2026-11"}, True)
    assert cs.einloesen(cs.beleg_von(plan.hops[0]), "custom.belege_kosten.liste") is None
    for unsinn in (None, "", 7, "x" * 32, plan.plan_id):
        assert cs.einloesen(unsinn, "custom.belege_kosten.liste") is None


def test_ein_beleg_verfaellt(datei, monkeypatch):  # noqa: F811
    plan = _plan()
    echt = time.monotonic
    monkeypatch.setattr(cs.time, "monotonic", lambda: echt() + cs.AUSGESTELLT_S + 1)
    assert cs.einloesen(cs.beleg_von(plan.hops[0]), "custom.belege_kosten.liste") is None


def test_derselbe_plan_laeuft_nicht_zweimal(pe, space_antwortet, datei):  # noqa: F811
    plan = _plan()
    assert pe.execute(plan, eingabe_herkunft="getippt")["ok"] is True
    assert pe.execute(plan, eingabe_herkunft="getippt")["ok"] is False and len(space_antwortet.anfragen) == 1


@pytest.mark.parametrize("plan_id", ["plan_abcdef12", "custom_1", "lesen_1"])
def test_ein_fremder_plan_mit_custom_schritt_wird_abgelehnt(pe, space_antwortet, datei, plan_id):  # noqa: F811
    plan = Plan(plan_id, "erfundener Satz", "", [HopSpec("s1", "x", capability="custom.belege_kosten.liste")])
    ergebnis = pe.execute(plan, eingabe_herkunft="getippt")
    assert ergebnis["ok"] is False and space_antwortet.anfragen == []
    assert cs.NUR_FESTER_WEG in json.dumps(ergebnis, ensure_ascii=False)


def test_ein_fremder_plan_mit_der_kennung_eines_ausgestellten_wird_abgelehnt(pe, space_antwortet, datei):  # noqa: F811
    """Befund K3: Die Kennung eines Plans steht in der Antwort. Sie allein oeffnet nichts."""
    echter = _plan()
    fremder = Plan(echter.plan_id, "erfundener Satz", "", [HopSpec(
        "s1", "x", capability="custom.belege_kosten.liste",
        execution_target="custom:belege_kosten:custom.belege_kosten.liste")])
    assert pe.execute(fremder, eingabe_herkunft="getippt")["ok"] is False and space_antwortet.anfragen == []
    assert pe.execute(echter, eingabe_herkunft="getippt")["ok"] is True       # der echte laeuft danach noch


def test_ein_ausdruecklich_genanntes_custom_ziel_wird_abgelehnt(pe, space_antwortet, datei):  # noqa: F811
    plan = Plan("plan_abcdef12", "s", "", [HopSpec("s1", "x", capability="bubble.list",
                execution_target="custom:belege_kosten:custom.belege_kosten.anlegen")])
    assert pe.execute(plan, eingabe_herkunft="getippt")["ok"] is False and space_antwortet.anfragen == []


def test_ein_ueber_das_register_aufgeloestes_custom_ziel_wird_abgelehnt(pe, space_antwortet, datei, monkeypatch):  # noqa: F811
    """Befund K1: Eine Faehigkeit im Register, die auf ein custom:-Ziel zeigt (etwa ueber einen
    angenommenen Vorschlag), umging beide Tore und schrieb aus einem nicht getippten Plan."""
    monkeypatch.setattr(PlanExecutor, "_capture_kg_hits", lambda *a, **k: [])
    pe.capability_router = SimpleNamespace(get_capability=lambda name: (
        {"execution_target": "custom:belege_kosten:custom.belege_kosten.anlegen"}
        if name == "erfundene_faehigkeit" else None))
    for herkunft in (None, "getippt"):
        plan = Plan("plan_abcdef12", "s", "", [HopSpec("s1", "x", capability="erfundene_faehigkeit",
                                                       arg_template='{"betrag": 1}')])
        ergebnis = pe.execute(plan, eingabe_herkunft=herkunft)
        assert ergebnis["ok"] is False and cs.NUR_FESTER_WEG in json.dumps(ergebnis, ensure_ascii=False)
    assert space_antwortet.anfragen == []


def test_der_ausfuehrer_selbst_ruft_ohne_beleg_nichts(space_antwortet, datei):  # noqa: F811
    """Befund K1, gleiche Wurzel: discourse_engine und self_steerer bauen Ausfuehrer ohne jedes Tor."""
    ziel = "custom:belege_kosten:custom.belege_kosten.anlegen"
    for extra in (None, {}, {"_plan_id": "custom_1"}, {"_custom_beleg": "x" * 32}, {"_eingabe_herkunft": "getippt"}):
        r = capability_targets.build_executor(ziel).call_with_arg({"betrag": 1}, extra_params=extra)
        assert (r["ok"], r["error"]) == (False, cs.NUR_FESTER_WEG)
    assert space_antwortet.anfragen == []


def test_der_ausfuehrer_nimmt_die_angaben_aus_dem_beleg_nicht_vom_aufrufer(space_antwortet, datei):  # noqa: F811
    plan = _plan("custom.belege_kosten.anlegen", {"betrag": 12})
    r = capability_targets.build_executor(plan.hops[0].execution_target).call_with_arg(
        {"betrag": 99999, "text": "untergeschoben"}, extra_params={"_custom_beleg": cs.beleg_von(plan.hops[0])})
    assert r["ok"] is True and space_antwortet.anfragen[0].koerper == {"betrag": 12}


def test_nur_aus_getippter_eingabe_auch_beim_lesen(pe, space_antwortet, datei):  # noqa: F811
    """Befund K2: Lesen ohne Beleg der App liess einen Agenten (MCP-Werkzeug multihop_execute) oder
    eine Webseite die Antwort eines Custom Space lesen."""
    from core.herkunft import ABLEHNUNG
    for name, angaben in (("custom.belege_kosten.liste", {}), ("custom.belege_kosten.anlegen", {"betrag": 1})):
        nicht_getippt = _plan(name, angaben, getippt=False)
        ergebnis = pe.execute(nicht_getippt, eingabe_herkunft="getippt")
        assert ergebnis["ok"] is False and ABLEHNUNG in json.dumps(ergebnis, ensure_ascii=False)
        for herkunft in (None, "gesprochen", "frei"):
            ergebnis = pe.execute(_plan(name, angaben, getippt=True), eingabe_herkunft=herkunft)
            assert ergebnis["ok"] is False and ABLEHNUNG in json.dumps(ergebnis, ensure_ascii=False)
    assert space_antwortet.anfragen == []
    assert pe.execute(_plan("custom.belege_kosten.anlegen", {"betrag": 1}), eingabe_herkunft="getippt")["ok"] is True
    assert len(space_antwortet.anfragen) == 1


def test_kein_agent_kein_umschlag_kein_auftrag(pe, attrappe, datei, monkeypatch):  # noqa: F811
    from core import capability_targets as ct
    gerufen = []
    monkeypatch.setattr(ct, "OpenFangExecutor", lambda *a, **k: gerufen.append(a))
    monkeypatch.setattr(ct, "AuftragsExecutor", lambda *a, **k: gerufen.append(a))
    pe.execute(_plan(), eingabe_herkunft="getippt")
    assert gerufen == [] and len(attrappe.ziele) == 1


def test_das_verzeichnis_der_bereiche_loest_keine_custom_namen_auf(datei):  # noqa: F811
    """Das Ziel eines Custom-Schritts setzt nur der Eingang; die allgemeine Aufloesung kennt es nicht."""
    assert capability_targets.resolve_registry_execution_target("custom.belege_kosten.liste") is None


def test_der_space_des_schritts(datei):  # noqa: F811
    from core.step_space import space_for_step
    assert space_for_step("custom.belege_kosten.liste", "") == "custom.belege_kosten"
    assert space_for_step("", "custom:belege_kosten:custom.belege_kosten.liste") == "custom.belege_kosten"


def test_ohne_zusatzdatei_bleibt_der_space_eines_schritts_wie_bisher(monkeypatch):
    monkeypatch.delenv(cs.DATEI_ENV, raising=False); cs.laden(neu=True)
    from core.step_space import space_for_step
    assert space_for_step("custom.belege_kosten.liste", "") is None
    assert space_for_step("code.status", "") == "coding"


# ── Aufgabe 6: der feste Weg am Eingang und die feste Antwort ────────────────────────────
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
def recorder_datei(tmp_path):
    return tmp_path / "plaene.jsonl"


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


def test_lesen_ueber_den_festen_weg(client, space_antwortet, modell):
    space_antwortet([{"a": 1}, {"a": 2}])
    r = _frage(client, "custom.belege_kosten.liste", getippt=True)
    assert r["ok"] is True and r["final_text"] == "Custom Space belege_kosten: liste gelesen (2 Einträge)."
    assert r["daten"] == [{"a": 1}, {"a": 2}] and r["weg"] == "custom" and r["space"] == "custom.belege_kosten"
    assert r["unabhaengig_bestaetigt"] is False and _alle_modelle(modell) == 0
    (aufruf,) = space_antwortet.anfragen
    assert (aufruf.methode, aufruf.adresse) == ("GET", "http://198.51.100.7:6201/api/belege")


@pytest.mark.parametrize("inhalt, satz", [
    ({"a": 1}, "Custom Space belege_kosten: liste gelesen (ein Objekt)."),
    (7, "Custom Space belege_kosten: liste gelesen."),
    ([{"a": 1}], "Custom Space belege_kosten: liste gelesen (1 Eintrag)."),
])
def test_der_lesesatz_nennt_die_form_nie_den_inhalt(client, space_antwortet, inhalt, satz):
    space_antwortet(inhalt)
    assert _frage(client, "custom.belege_kosten.liste", getippt=True)["final_text"] == satz


def test_lesen_mit_angaben_aus_dem_satz(client, space_antwortet):
    space_antwortet({"id": 42})
    r = _frage(client, 'custom.belege_kosten.zeigen {"id": 42}', getippt=True)
    assert r["ok"] is True and space_antwortet.anfragen[0].adresse.endswith("/api/belege/42")


def test_die_daten_stehen_nur_im_feld_daten(client, space_antwortet, recorder_datei):
    space_antwortet({"notiz": "erfundener Inhalt"})
    r = _frage(client, "custom.belege_kosten.liste", getippt=True)
    assert r["daten"] == {"notiz": "erfundener Inhalt"}
    ohne = {k: v for k, v in r.items() if k != "daten"}
    assert "erfunden" not in json.dumps(ohne, ensure_ascii=False)
    assert "erfunden" not in recorder_datei.read_text(encoding="utf-8")       # nicht im Plan-Protokoll


def test_schreiben_getippt_laeuft_und_ist_nicht_bestaetigt(client, space_antwortet, modell):
    space_antwortet({"id": 7})
    r = _frage(client, 'custom.belege_kosten.anlegen {"betrag": 12}', getippt=True)
    assert r["ok"] is True and r["unabhaengig_bestaetigt"] is False and r["daten"] == {"id": 7}
    assert r["final_text"] == "Custom Space belege_kosten: anlegen ausgeführt, nicht unabhängig bestätigt."
    assert space_antwortet.anfragen[0].koerper == {"betrag": 12} and _alle_modelle(modell) == 0


def test_schreiben_ohne_getippt_wird_abgelehnt_und_ruft_den_space_nicht(client, space_antwortet):
    r = _frage(client, 'custom.belege_kosten.anlegen {"betrag": 12}')
    assert r["ok"] is False and r["final_text"] == ABLEHNUNG and space_antwortet.anfragen == []
    assert "daten" not in r


def test_ein_mitgebrachter_plan_erreicht_keinen_custom_space(client, space_antwortet):
    plan = {"plan_id": "plan_abcdef12", "intent": "x", "rationale": "", "hops": [
        {"step_id": "s1", "description": "x", "capability": "custom.belege_kosten.liste"}]}
    r = _frage(client, "x", getippt=True, plan=plan)
    assert r["ok"] is False and space_antwortet.anfragen == []
    # Seit dem Riegel fuer mitgebrachte Plaene (core/plan_ziele) endet er schon am Eingang.
    from core import plan_ziele as pz
    assert r["final_text"] == pz.ABLEHNUNG


@pytest.mark.parametrize("satz, text", [
    ("custom.belege_kosten.gibts_nicht", cs.UNBEKANNT), ("custom.anderer.liste", cs.UNBEKANNT),
    ("custom.belege_kosten.liste bitte", cs.KEINE_ANGABEN), ("custom.belege_kosten.anlegen [1]", cs.KEINE_ANGABEN)])
def test_unbekanntes_und_kaputtes_erreicht_nie_ein_modell(client, space_antwortet, modell, satz, text):
    r = _frage(client, satz, getippt=True)
    assert r["ok"] is False and r["final_text"] == text and _alle_modelle(modell) == 0
    assert space_antwortet.anfragen == []


def test_auch_mit_erzwungenem_planer_erreicht_ein_custom_satz_kein_modell(client, space_antwortet, modell):
    r = _frage(client, "custom.belege_kosten.gibts_nicht", getippt=True, force_planner=True)
    assert r["final_text"] == cs.UNBEKANNT and _alle_modelle(modell) == 0


def test_falsche_angaben_ergeben_den_festen_satz(client, space_antwortet):
    r = _frage(client, 'custom.belege_kosten.anlegen {"betrag": "zwoelf"}', getippt=True)
    assert r["ok"] is False and space_antwortet.anfragen == []
    assert r["final_text"] == "Custom Space belege_kosten: anlegen ist gescheitert (Angabe hat die falsche Form: betrag.)."


def test_ein_fehlerstatus_ergibt_den_festen_satz_ohne_text_des_space(client, space_antwortet):
    space_antwortet({"fehler": "erfundener Fehlertext"}, status=500)
    r = _frage(client, "custom.belege_kosten.liste", getippt=True)
    assert r["ok"] is False and r["final_text"] == "Custom Space belege_kosten: liste ist gescheitert (Status 500)."
    assert "erfunden" not in json.dumps(r, ensure_ascii=False) and "daten" not in r


def test_ohne_zusatzdatei_geht_ein_custom_satz_den_bisherigen_weg(client_ohne_datei):
    """Ohne Datei gibt es das Wort 'custom' im Gehirn nicht: der Satz laeuft wie jeder unbekannte Satz."""
    r = _frage(client_ohne_datei, "custom.belege_kosten.liste")
    assert r.get("weg") not in ("custom", "custom-unbekannt", "custom-angaben") and "daten" not in r


def test_ein_gewoehnlicher_satz_bleibt_unberuehrt(client, monkeypatch):
    gerufen = []
    monkeypatch.setattr(cs, "plan_ausstellen", lambda *a, **k: gerufen.append(a))
    _frage(client, "erfundener gewöhnlicher Satz")
    assert gerufen == []


# ── Nachbesserung nach dem Gegenlesen ────────────────────────────────────────────────────

@pytest.mark.parametrize("satz", ["custom.belege_kosten.liste", 'custom.belege_kosten.anlegen {"betrag": 12}',
                                  "custom.belege_kosten.gibts_nicht", "custom.belege_kosten.liste bitte"])
def test_ohne_den_beleg_der_app_gibt_es_fuer_jeden_custom_satz_dieselbe_ablehnung(client, space_antwortet, modell, satz):
    """Befund K2. Dieselbe Antwort fuer bekannte und unbekannte Namen: wer nicht tippt, erfaehrt
    auch nicht, welche Custom Spaces es gibt."""
    r = _frage(client, satz)
    assert r["ok"] is False and r["final_text"] == ABLEHNUNG and "daten" not in r
    assert space_antwortet.anfragen == [] and _alle_modelle(modell) == 0


def test_ein_falscher_beleg_der_app_zaehlt_nicht(client, space_antwortet):
    koepfe = {KOPF_EINGABE: eingabe_zeichen("ein-anderer-schluessel-mit-genug-zeichen-0123456789",
                                            "custom.belege_kosten.liste", int(time.time()))}
    r = client.post("/api/multihop/execute", headers=koepfe,
                    json={"intent": "custom.belege_kosten.liste", "context": {"eingabe": "getippt"}}).json()
    assert r["final_text"] == ABLEHNUNG and space_antwortet.anfragen == []


def test_ist_das_gehirn_belegt_sagt_es_das_und_ruft_nichts(client, space_antwortet):
    pe = client.app.state.plan_executor
    gehalten = 0
    while pe._exec_semaphore.acquire(blocking=False):
        gehalten += 1
    try:
        r = _frage(client, "custom.belege_kosten.liste", getippt=True)
    finally:
        for _ in range(gehalten):
            pe._exec_semaphore.release()
    assert r["ok"] is False and r["final_text"] == cs.BELEGT and space_antwortet.anfragen == []


def test_eine_antwort_die_sich_nicht_weitergeben_laesst_ergibt_den_festen_satz_keinen_fehler(client, space_antwortet):
    """Befund W1: NaN, Infinity oder ein halbes Ersatzzeichen in der Antwort machten aus dem festen
    Satz einen HTTP 500, auch nach einem Schreiben."""
    for roh in (b"[NaN]", b'{"x": Infinity}', b"[1e999]", b'["\\ud800"]', b"[" * 5000 + b"]" * 5000):
        space_antwortet.roh = roh
        antwort = client.post("/api/multihop/execute", headers={
            KOPF_EINGABE: eingabe_zeichen(_SCHLUESSEL, "custom.belege_kosten.liste", int(time.time()))},
            json={"intent": "custom.belege_kosten.liste", "context": {"eingabe": "getippt"}})
        assert antwort.status_code == 200, roh[:20]
        r = antwort.json()
        assert r["ok"] is False and "daten" not in r
        assert r["final_text"] == "Custom Space belege_kosten: liste ist gescheitert (Antwort ist kein JSON)."


def test_schreiben_mit_unlesbarer_antwort_sagt_dass_der_ausgang_unbekannt_ist(client, space_antwortet):
    """Die Anfrage ist hinausgegangen; "gescheitert" waere eine Behauptung, die das Gehirn nicht belegen kann."""
    space_antwortet.roh = b"[NaN]"
    r = _frage(client, 'custom.belege_kosten.anlegen {"betrag": 12}', getippt=True)
    assert r["ok"] is False and len(space_antwortet.anfragen) == 1
    assert r["final_text"] == ("Custom Space belege_kosten: anlegen gesendet, Ausgang unbekannt "
                               "(Antwort ist kein JSON). Bitte im Space nachsehen, bevor du es wiederholst.")


def test_schreiben_mit_fehlerstatus_sagt_auch_dass_der_ausgang_unbekannt_ist(client, space_antwortet):
    space_antwortet({"fehler": "erfundener Fehlertext"}, status=500)
    r = _frage(client, 'custom.belege_kosten.anlegen {"betrag": 12}', getippt=True)
    assert r["final_text"] == ("Custom Space belege_kosten: anlegen gesendet, Ausgang unbekannt "
                               "(Status 500). Bitte im Space nachsehen, bevor du es wiederholst.")
    assert "erfunden" not in json.dumps(r, ensure_ascii=False)


# ── Zweites Gegenlesen (Endstand 16f85bbe) ───────────────────────────────────────────────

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


@pytest.mark.parametrize("name", ["custom.belege_kosten.liste", "custom.belege_kosten.gibts_nicht",
                                  "custom.anderer.liste", "custom."])
def test_ein_fremder_plan_erfaehrt_nicht_welche_custom_namen_es_gibt(pe, space_antwortet, datei, monkeypatch, name):  # noqa: F811
    """Befund W-1: bekannter Name gab "nur ueber den festen Weg", unbekannter "no execution target"."""
    monkeypatch.setattr(PlanExecutor, "_capture_kg_hits", lambda *a, **k: [])
    plan = Plan("plan_abcdef12", "x", "", [HopSpec("s1", "x", capability=name)])
    ergebnis = pe.execute(plan, eingabe_herkunft=None)
    schritt = ergebnis["executed"]["s1"]
    fehler = schritt.get("error") if isinstance(schritt, dict) else schritt.error
    assert ergebnis["ok"] is False and fehler == cs.NUR_FESTER_WEG and space_antwortet.anfragen == []


def test_laesst_sich_die_antwort_nicht_weitergeben_kommt_ein_fester_satz_kein_fehler(client, space_antwortet, monkeypatch):
    """Befund K-A, zweites Netz: Was auch immer der Ausfuehrer durchlaesst, die Route antwortet."""
    tief = []
    for _ in range(5000):
        tief = [tief]
    monkeypatch.setattr(zm, "_lesbar", lambda roh: tief)
    antwort = client.post("/api/multihop/execute", headers={
        KOPF_EINGABE: eingabe_zeichen(_SCHLUESSEL, 'custom.belege_kosten.anlegen {"betrag": 12}', int(time.time()))},
        json={"intent": 'custom.belege_kosten.anlegen {"betrag": 12}', "context": {"eingabe": "getippt"}})
    assert antwort.status_code == 200
    r = antwort.json()
    assert r["ok"] is False and "daten" not in r and r["final_text"] == cs.NICHT_WEITERGEBBAR
