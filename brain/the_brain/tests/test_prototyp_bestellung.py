"""Prototyp bestellen per festem Satz (idea.prototyp) und Verweis-Karten (idea.verweis). Ohne Netz; Namen erfunden."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import coding_auftrag, custom_spaces, prototyp_bestellung, verstehen  # noqa: E402
from core import ideen_abkuerzung as abk  # noqa: E402
from core.ideen_fest_contract import feste_argumente, nachpruefung  # noqa: E402

BUBBLE, ANDERE, KARTE = "b0b1e001", "b0b1e002", "c" * 32
KONTEXT = {"space": "ideas", "bubble": {"id": BUBBLE, "title": "Stadtfest"},
           "bubbles": [{"id": ANDERE, "title": "Sommerfest"}],
           "cards": [{"id": "a0000001", "title": "Prototyp"}, {"id": "a0000002", "title": "Sponsoren"}],
           "selection": ["a0000002"], "last_id": "a0000001"}
QUITTUNG = {"bubble_id": BUBBLE, "karte": KARTE, "auftrag": "abcdefgh12345678", "stand": "wartet", "fehler": "",
            "ohne_markenaussehen": False, "neu_bestellt": True, "ausgelassene_karten": 0, "hinweise": 0,
            "bewertung_veraltet": False}
VERWEIS = {"bubble_id": BUBBLE, "art": "video", "dienst": "werkbank", "kennung": "0a1b2c3d", "stand": "laeuft",
           "titel": "Stadtfest"}
SAETZE = ["Bestelle einen Prototyp", "bestell mir bitte einen Prototypen.", "Bitte baue einen klickbaren Prototyp!",
          "Bau mir einen Prototyp", "Erstelle einen Prototyp aus dieser Idee", "Mach einen Prototyp zu dieser Bubble",
          "Entwirf einen Prototyp für die Bubble", "Bestelle den Prototyp neu", "Bestelle den Prototyp noch einmal",
          "Bestelle einen neuen Prototyp", "Erstelle einen Prototyp zur Bubble bitte"]


@pytest.fixture(autouse=True)
def _leer():
    abk._OFFEN.clear()
    yield
    abk._OFFEN.clear()


def _antwort(inhalt):
    return {"content": [{"type": "text", "text": json.dumps(inhalt)}], "isError": False}


@pytest.mark.parametrize("satz", SAETZE)
def test_fester_satz_bestellt_fuer_die_offene_bubble(satz) -> None:
    treffer = abk.loese(satz, KONTEXT)
    assert (treffer["ereignis"], treffer["argumente"]) == ("idea.prototyp", {"bubble_id": BUBBLE})
    # Nichts, was der Router vor den Ideen-Saetzen prueft, faengt den Satz ab.
    assert coding_auftrag.ist_bauauftrag(satz, "ideas") is False
    assert not verstehen.feste_lesefrage(satz, "ideas")
    assert verstehen.bubble_aus_dem_satz(satz) is False


def test_genannte_bubble_wird_getroffen_oder_erfragt() -> None:
    treffer = abk.loese("Bestelle einen Prototyp für die Bubble „Sommerfest“", KONTEXT)
    assert treffer["argumente"] == {"bubble_id": ANDERE}
    treffer = abk.loese("Bestelle einen Prototyp für die Bubble Winterfest", KONTEXT)
    assert set(treffer) == {"rueckfrage"} and "Winterfest" in treffer["rueckfrage"]


@pytest.mark.parametrize("titel, bubble_id", [
    (["Aufbau neu"], "b0b1e100"),               # "neu" gehoert zum Titel
    (["Aufbau"], "b0b1e100"),                   # "neu" gehoert zum Befehl
    (["Aufbau", "Aufbau neu"], None),           # beides moeglich: fragen, nie raten
])
def test_neu_am_ende_gehoert_zum_titel_oder_zum_befehl(titel, bubble_id) -> None:
    bubbles = [{"id": f"b0b1e10{i}", "title": t} for i, t in enumerate(titel)]
    treffer = abk.loese("Bestelle einen Prototyp für die Bubble Aufbau neu", {**KONTEXT, "bubbles": bubbles})
    if bubble_id is None:
        assert set(treffer) == {"rueckfrage"} and "Aufbau neu" in treffer["rueckfrage"]
    else:
        assert treffer["argumente"] == {"bubble_id": bubble_id}


@pytest.mark.parametrize("bubble", [None, {"id": "1", "title": "Stadtfest"}])
def test_ohne_offene_bubble_kein_aufruf(bubble) -> None:
    assert set(abk.loese("Bestelle einen Prototyp", {**KONTEXT, "bubble": bubble})) == {"rueckfrage"}


@pytest.mark.parametrize("satz", [
    "Bestelle keinen Prototyp", "Bestelle den Prototyp nicht", "Soll ich einen Prototyp bestellen?",
    "Bestelle einen Prototyp?", "Wie weit ist der Prototyp?", "Was kostet ein Prototyp",
    "Wie ist der Stand des Prototyps", "Zeig mir den Prototyp", "Der Prototyp ist schön", "Prototyp",
    "Bestelle einen Prototyp und lösche danach die Bubble", "Bestelle einen Prototyp für Sponsoren",
    "Bestelle einen Prototyp für die Idee Sponsoren", "Wir könnten einen Prototyp bestellen",
])
def test_alles_andere_bestellt_nicht(satz) -> None:
    assert (abk.loese(satz, KONTEXT) or {}).get("ereignis") != "idea.prototyp"


def test_festhalten_und_loeschen_gehen_vor() -> None:
    assert abk.loese("Halt fest: Bestelle einen Prototyp", KONTEXT)["ereignis"] == "idea.create"
    assert abk.loese("Lösche die Karte Prototyp", KONTEXT)["ereignis"] == "idea.delete"


# ── Der Router stellt den Schluessel aus und gibt die Marke der Anfrage mit ──

def _plan(satz, org=custom_spaces.ORG_VORGABE):
    from web.routers import introspection
    alt = custom_spaces._ANFRAGE_ORG.set(org)
    try:
        return introspection._try_ideen_abkuerzung(satz, KONTEXT)
    finally:
        custom_spaces._ANFRAGE_ORG.reset(alt)


@pytest.mark.parametrize("org, marke", [(custom_spaces.ORG_VORGABE, {}), ("stadtfest", {"marke": "stadtfest"})])
def test_plan_traegt_einen_einloesbaren_schluessel_und_die_marke(org, marke) -> None:
    plan, frage, _ = _plan("Bestelle einen Prototyp", org)
    assert frage is None and [h.capability for h in plan.hops] == ["idea.prototyp"]
    argumente = json.loads(plan.hops[0].arg_template)
    schluessel = argumente.pop("bestaetigung")
    assert argumente == {"bubble_id": BUBBLE, **marke}
    assert feste_argumente("idea.prototyp", argumente) == (argumente, "")
    assert prototyp_bestellung.einloesen(schluessel, BUBBLE) is True
    assert prototyp_bestellung.einloesen(schluessel, BUBBLE) is False


def test_unklare_marke_bestellt_nicht() -> None:
    plan, frage, _ = _plan("Bestelle einen Prototyp", None)
    assert plan is None and "bestellt ist nichts" in frage


# ── Saetze im Chat ──

@pytest.mark.parametrize("anders, teile", [
    ({}, ["Der Prototyp ist bestellt.", "einen Lauf des Tages"]),
    ({"ausgelassene_karten": 1}, ["1 Karte passte nicht mehr"]),
    ({"ausgelassene_karten": 3, "bewertung_veraltet": True}, ["3 Karten passten nicht mehr", "veraltet"]),
    ({"neu_bestellt": False}, ["wartet noch", "Neu bestellt habe ich nichts"]),
    ({"neu_bestellt": False, "stand": "baut"}, ["wird gerade gebaut", "Neu bestellt habe ich nichts"]),
    ({"neu_bestellt": False, "stand": "fertig", "ohne_markenaussehen": True},
     ["schon einen fertigen Prototyp", "Neu bestellt habe ich nichts", "ohne das Aussehen der Marke"]),
    ({"neu_bestellt": False, "stand": "fehler", "fehler": "Die Tagesgrenze ist erreicht."},
     ["nicht fertig geworden: Die Tagesgrenze ist erreicht. Sag"]),
    ({"neu_bestellt": False, "stand": "abgebrochen"}, ["nicht fertig geworden. Sag"]),
])
def test_satz_sagt_ob_bestellt_wurde(anders, teile) -> None:
    satz = abk.antwort_fuer_schritt("idea.prototyp", True, _antwort({**QUITTUNG, **anders}), None, "", KONTEXT)
    assert all(teil in satz for teil in teile), satz
    assert ("ist bestellt. Das" in satz) is ({**QUITTUNG, **anders}["neu_bestellt"])
    assert KARTE not in satz and QUITTUNG["auftrag"] not in satz


@pytest.mark.parametrize("name, teil, art", [
    ("prototyp_kein_white_paper", "zuerst ein White Paper", "hinweis"),
    ("idea_prototyp_conflict", "von anderer Stelle geändert", None),
    ("idea_prototyp_not_written", "zurückgezogen", None),
    ("idea_prototyp_order_open: supabase_http_error", "läuft womöglich weiter", None),
    ("entwurfsdienst_unreachable", "antwortet gerade nicht", None),
    ("entwurfsdienst_error", "abgelehnt", None),
    ("entwurfsdienst_invalid_response", "unlesbar", None),
    ("herkunft_unbelegt", "ohne gültigen Beleg", None),
    ("configuration_error", "Entwurfsdienst", None),
])
def test_fehlersaetze(name, teil, art) -> None:
    from core.ideen_fest_contract import fehler_aus_ergebnis
    fehler = fehler_aus_ergebnis(_antwort({"error": f"{name}: status=500"}))
    assert teil in abk.fehlersatz(fehler, "idea.prototyp")
    assert abk.fehlerart(fehler) == art


def test_ablehnung_ohne_festen_satz_ist_ein_ruhiger_hinweis() -> None:
    satz = prototyp_bestellung.NUR_GETIPPT
    assert abk.fehlersatz(f"s1: {satz}", "idea.prototyp") == satz and abk.fehlerart(satz) == "hinweis"
    assert abk.loese("Bestelle einen Prototyp", KONTEXT)["ereignis"] == "idea.prototyp"   # der Satz, den er nennt


# ── Vertrag und Nachpruefung ──

@pytest.mark.parametrize("ereignis, argumente", [
    ("idea.prototyp", {}), ("idea.prototyp", {"bubble_id": ""}), ("idea.prototyp", {"bubble_id": BUBBLE, "marke": ""}),
    ("idea.prototyp", {"bubble_id": BUBBLE, "marke": "../x"}), ("idea.prototyp", {"bubble_id": BUBBLE, "beleg": "x"}),
    ("idea.verweis", {**VERWEIS, "stand": "baut"}), ("idea.verweis", {**VERWEIS, "fassung": 0}),
    ("idea.verweis", {**VERWEIS, "dienst": "anderer"}), ("idea.verweis", {**VERWEIS, "titel": " "}),
    ("idea.verweis", {k: v for k, v in VERWEIS.items() if k != "kennung"}),
])
def test_vertrag_lehnt_andere_argumente_ab(ereignis, argumente) -> None:
    assert feste_argumente(ereignis, argumente)[0] is None


@pytest.mark.parametrize("ereignis, argumente, quittung", [
    ("idea.prototyp", {"bubble_id": BUBBLE}, {"bubble_id": ANDERE}),
    ("idea.prototyp", {"bubble_id": BUBBLE}, {"karte": None}),
    ("idea.prototyp", {"bubble_id": BUBBLE}, {"auftrag": "zu-kurz"}),
    ("idea.verweis", VERWEIS, {"art": "konzept", "stand": "laeuft"}),
    ("idea.verweis", VERWEIS, {"art": "video", "stand": "fertig"}),
])
def test_unpassende_quittung_ist_kein_erfolg(ereignis, argumente, quittung) -> None:
    assert nachpruefung(ereignis, argumente, _antwort({**QUITTUNG, **quittung}))[0] is None


def test_verweis_dienste_und_staende_wie_im_ideen_dienst() -> None:
    import importlib.util
    from core import ideen_fest_contract as vertrag
    pfad = Path(__file__).resolve().parents[3] / "spaces" / "ideas" / "mcp_server.py"
    spec = importlib.util.spec_from_file_location("ideen_server_verweis_gleichstand", pfad)
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    assert vertrag.VERWEIS_DIENSTE == server.REFERENCE_KINDS
    assert vertrag.VERWEIS_STAENDE == server.REFERENCE_STATES


def test_die_app_springt_auf_die_karte() -> None:
    assert abk.ziel_fuer_schritt("idea.prototyp", True, {"bubble_id": BUBBLE}, _antwort(QUITTUNG), KONTEXT) == {
        "space": "ideas", "bubble_id": BUBBLE, "node_id": KARTE}


# ── Der ganze Weg durch die Route: nur der getippte Satz bestellt ──

@pytest.fixture
def senden(monkeypatch):
    """``senden(satz, kontext, getippt)`` -> (Antwort der Route, Zahl der Aufrufe am Werkzeug)."""
    import test_ideen_feste_aufrufe_route as route
    import test_loesch_bestaetigung as gemeinsam
    from core.desktop_tagesrest import eingabe_zeichen
    from core.plan_executor import PlanExecutor
    from web.routers import introspection

    schluessel = "k" * 40
    monkeypatch.setenv("VIBEMIND_EINGABE_SCHLUESSEL", schluessel)
    monkeypatch.setenv("VIBEMIND_RUECKWEG_SECRET", "testschluessel-stadtfest")
    client, pe = gemeinsam._client(monkeypatch)
    werkzeug = route._Executor(_antwort(QUITTUNG))
    monkeypatch.setattr(PlanExecutor, "_capture_kg_hits", lambda *a: [])
    monkeypatch.setattr("core.capability_targets.build_executor", lambda ziel: werkzeug)

    def execute(plan, antwortkanal=None, eingabe_herkunft=None):
        hop = PlanExecutor(validator=route._Validator())._exec_hop(
            plan.hops[0], {}, plan_ctx={"plan_id": plan.plan_id, "eingabe_herkunft": eingabe_herkunft})
        return {"ok": hop.ok, "plan": plan.to_dict(), "state": {}, "elapsed_s": 0.01, "replans": 0,
                "executed": {"s1": {"ok": hop.ok, "result": hop.result, "error": hop.error,
                                    "rendered_arg": hop.rendered_arg}}}

    async def suchen(name):
        return [{"id": BUBBLE, "title": "Stadtfest"}, {"id": ANDERE, "title": "Stadtfest"}] if name == "Stadtfest" else []

    pe.execute = execute
    monkeypatch.setattr(introspection, "_bubbles_suchen", suchen)
    verstehen._bubble_offen.clear()

    def los(satz, kontext, getippt):
        vorher, koepfe = len(werkzeug.calls), {}
        if getippt:
            kontext = {**kontext, "eingabe": "getippt"}
            koepfe = {"X-Vibemind-Eingabe": eingabe_zeichen(schluessel, satz, int(time.time()))}
        antwort = client.post("/api/multihop/execute", json={"intent": satz, "context": kontext}, headers=koepfe).json()
        return antwort, len(werkzeug.calls) - vorher

    yield los
    verstehen._bubble_offen.clear()


def test_route_bestellt_nur_getippt(senden) -> None:
    antwort, aufrufe = senden("Bestelle einen Prototyp", KONTEXT, True)
    assert aufrufe == 1 and "Der Prototyp ist bestellt." in antwort["final_text"]
    antwort, aufrufe = senden("Bestelle einen Prototyp", KONTEXT, False)
    assert aufrufe == 0 and antwort["final_text"] == abk.PROTOTYP_NUR_GETIPPT


@pytest.mark.parametrize("getippt", [False, True])
@pytest.mark.parametrize("wahl, kontext", [("die erste", {"space": "rowboat"}), ("2", KONTEXT)])
def test_getippte_wahl_loest_keinen_gemerkten_bestellsatz_ein(senden, getippt, wahl, kontext) -> None:
    """Der gemerkte Satz kann gesprochen gewesen sein; "die erste" macht ihn nicht zum getippten."""
    antwort, aufrufe = senden("Bestelle einen Prototyp für die Bubble Stadtfest", {"space": "rowboat"}, getippt)
    assert aufrufe == 0 and "Es gibt 2 Bubbles" in antwort["final_text"]
    antwort, aufrufe = senden(wahl, kontext, True)
    assert aufrufe == 0 and "Bestellt ist nichts" in antwort["final_text"]
