"""Ein Verzeichnis der Bereiche (Gehirn-Plan, Schritt 3a): Waechter gegen das Auseinanderlaufen.

Vier Tabellen im Code widersprachen sich bis zum 30.11.2026. Sie lesen jetzt alle aus
``config/space_agent_registry.yml`` (core/bereiche.py). Diese Tests schlagen an, sobald jemand
wieder eine eigene Tabelle anlegt, ein Gebiet ohne Reiter-Angabe eintraegt oder eine Faehigkeit
ohne Bereich.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import antwort_ziel, bereiche, intent_envelope, space_contract, verstehen  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
DATEI = ROOT / "config" / "space_agent_registry.yml"
ROH = yaml.safe_load(DATEI.read_text(encoding="utf-8"))
V = bereiche.laden(DATEI)
FAEHIGKEITEN = yaml.safe_load((ROOT / "brain" / "the_brain" / "data" / "capabilities.yaml").read_text(encoding="utf-8"))

# Gebiete, die bewusst keinen Reiter haben, und Reiter, hinter denen kein Gebiet steht. Wer hier
# etwas aendert, hat entschieden - nicht vergessen.
GEBIETE_OHNE_REITER = {"minibook", "n8n", "musik"}
REITER_OHNE_GEBIET = {"clawport", "swedesign", "marketing"}
# Faehigkeiten ohne Bereich: ohne Ziel (Altlast, Entscheidung offen in Schritt 3d) oder
# uebergreifend (das Planer-Team arbeitet ueber alle Bereiche).
OHNE_BEREICH = {"security_scan", "incident_response", "log_analysis", "knowledge_query", "site_check",
                "chitchat", "architecture_question", "som_plan", "som_resume", "som_execute"}


# ── Das Verzeichnis selbst ────────────────────────────────────────────────

def test_jedes_gebiet_nennt_seinen_reiter_ausdruecklich():
    ohne_angabe = [g for g, e in ROH["spaces"].items() if "reiter" not in e]
    assert ohne_angabe == []
    assert {g for g, r in V.gebiete.items() if r is None} == GEBIETE_OHNE_REITER
    assert all(r in V.reiter for r in V.gebiete.values() if r is not None)


def test_jeder_reiter_hat_ein_gebiet_oder_steht_auf_der_liste():
    belegt = {r for r in V.gebiete.values() if r}
    assert set(V.reiter) - belegt == REITER_OHNE_GEBIET


def test_die_abschrift_entspricht_der_datei():
    # Nach einer Aenderung am Verzeichnis: python -m core.bereiche
    assert bereiche.STAND_DATEI.read_text(encoding="utf-8") == bereiche.stand_text(V)
    v2 = bereiche.aus_rohdaten(bereiche.als_stand(V))
    assert (v2.reiter, v2.ohne_weg, v2.reiter_von, v2.gebiet_von, v2.gebiete) == (
        V.reiter, V.ohne_weg, V.reiter_von, V.gebiet_von, V.gebiete)


def test_ohne_die_datei_gilt_die_abschrift(monkeypatch, tmp_path):
    def nicht_da(start=None):
        raise space_contract.RegistryNotFound("x")

    monkeypatch.setattr(space_contract, "resolve_registry_path", nicht_da)
    v = bereiche.laden()
    assert v.quelle.endswith("bereiche_stand.json") and v.reiter_von == V.reiter_von and v.reiter == V.reiter
    assert bereiche.laden(tmp_path / "fehlt.yml").quelle.endswith("bereiche_stand.json")


@pytest.mark.parametrize("aendern, meldung", [
    (lambda d: d["spaces"]["coding"].update(reiter="gibt_es_nicht"), "unbekannter Reiter"),
    (lambda d: d["reiter"]["sales"].update(aliases=["ideen"]), "steht schon fuer"),
    (lambda d: d["reiter"]["sales"].update(aliases=["ideas"]), "ist selbst ein Reiter"),
    (lambda d: d["spaces"]["sales"].update(aliases=["shuttles"]), "steht schon fuer"),
    (lambda d: d["spaces"]["sales"].update(aliases=["coding"]), "ist selbst ein Gebiet"),
    (lambda d: d["spaces"]["sales"].update(aliases=["orders"]), "ist ein anderer Reiter"),
    (lambda d: d["reiter"]["sales"].pop("name"), "name fehlt"),
    (lambda d: d["reiter"]["sales"].update(beispiele="ein Satz"), "Liste von Namen"),
    (lambda d: d.pop("reiter"), "ohne Abschnitt reiter"),
])
def test_ein_widerspruch_im_verzeichnis_wird_laut(aendern, meldung):
    import copy

    daten = copy.deepcopy(ROH)
    aendern(daten)
    with pytest.raises(ValueError, match=meldung):
        bereiche.aus_rohdaten(daten)


# ── Die vier Tabellen lesen aus dem Verzeichnis ───────────────────────────

def test_verstehen_fuehrt_keine_eigene_tabelle_mehr():
    assert list(verstehen.SPACES) == list(V.reiter)                       # auch die Reihenfolge
    for kennung, space in verstehen.SPACES.items():
        r = V.reiter[kennung]
        assert (space.name, space.beispiele, space.faehigkeiten) == (r["name"], r["beispiele"], r["faehigkeiten"])
    assert verstehen._ALIASE == dict(V.reiter_von) and verstehen.OHNE_WEG == V.ohne_weg


def test_die_anderen_drei_lesen_dasselbe():
    for name in list(V.reiter_von) + list(V.reiter) + ["unbekannt"]:
        assert antwort_ziel.app_bereich(name) == V.reiter_von.get(name, name)
    assert antwort_ziel.app_bereich(" Coding ") == "projects" and antwort_ziel.app_bereich(None) is None
    assert space_contract.CANONICAL_ALIASES == dict(V.gebiet_von)
    for name, gebiet in V.gebiet_von.items():
        assert intent_envelope.normalize_space_id(name.upper()) == gebiet
    assert intent_envelope.normalize_space_id("bubble") == "bubble"


def test_im_code_steht_keine_zweite_tabelle():
    core = Path(verstehen.__file__).resolve().parent
    for datei, verboten in (("verstehen.py", ("SPACES: Dict[str, Space] = {", "_ALIASE = {", "OHNE_WEG = frozenset({")),
                            ("antwort_ziel.py", ("_APP_BEREICH",)),
                            ("intent_envelope.py", ("_SPACE_INPUT_ALIASES",)),
                            ("space_contract.py", ("CANONICAL_ALIASES: Dict[str, str] = {",))):
        quelle = (core / datei).read_text(encoding="utf-8")
        for text in verboten:
            assert text not in quelle, f"{datei}: {text}"


# ── Nichts von dem, was vorher galt, ist verloren ─────────────────────────

VORHER_ALIASE = {
    "ideen": "ideas", "bubbles": "ideas", "coding": "projects", "project": "projects",
    "rowboat": "roarboot", "dashboard": "clawport", "bluerose": "flowzen", "wellness": "flowzen",
    "lernen": "learning", "auftraege": "orders", "aufträge": "orders", "schedule": "orders",
    "event-management": "events", "swe_design": "swedesign", "swe-design": "swedesign",
}
VORHER_APP_BEREICH = {"rowboat": "roarboot", "coding": "projects", "bubbles": "ideas", "research": "ideas",
                      "recherche": "ideas", "ideen": "ideas", "project": "projects"}
VORHER_KANONISCH = {"autogen": "agentfarm", "roarboot": "rowboat", "shuttles": "bubbles"}
VORHER_OHNE_WEG = {"swedesign", "projects", "learning", "events", "marketing", "agentfarm"}
VORHER_REITER = ["ideas", "projects", "desktop", "swedesign", "roarboot", "clawport", "video", "agentfarm",
                 "thebrain", "flowzen", "mirofish", "sales", "marketing", "learning", "events", "orders"]


def test_alle_frueheren_zuordnungen_gelten_weiter():
    assert VORHER_ALIASE.items() <= verstehen._ALIASE.items()
    assert all(antwort_ziel.app_bereich(n) == z for n, z in VORHER_APP_BEREICH.items())
    assert VORHER_KANONISCH.items() <= space_contract.CANONICAL_ALIASES.items()
    assert intent_envelope.normalize_space_id("shuttles") == "bubbles"
    assert verstehen.OHNE_WEG == VORHER_OHNE_WEG and list(verstehen.SPACES) == VORHER_REITER


def test_was_sich_durch_den_umzug_aendert_ist_genau_das():
    # Neu bekannt sind nur Namen, die schon im Verzeichnis standen, vom Zuordnen aber
    # uebergangen wurden. Kommt hier etwas dazu oder faellt weg, ist das eine Entscheidung.
    assert set(verstehen._ALIASE) - set(VORHER_ALIASE) == {
        "shuttles", "research", "recherche", "the_brain", "autogen", "captain_cook",
        "festival", "orga", "veranstaltung", "learn", "course", "quiz"}
    assert set(space_contract.CANONICAL_ALIASES) - set(VORHER_KANONISCH) == {
        "the_brain", "captain_cook", "festival", "orga", "veranstaltung", "learn", "course", "quiz"}
    # der Sprung in einen Reiter, in dem man schon ist, entfaellt jetzt auch hier:
    assert antwort_ziel.app_bereich("schedule") == "orders" == antwort_ziel.app_bereich("orders")
    assert antwort_ziel.app_bereich("event-management") == "events"


def test_bekannte_wege_des_zuordnens_bleiben():
    assert verstehen.faehigkeit_space("idea.create") == "ideas"
    assert verstehen.faehigkeit_space("bubble_list") == "ideas"
    assert verstehen.faehigkeit_space("schedule_list") == "orders"
    assert verstehen.faehigkeit_space("coding_stand") == "projects"
    assert verstehen.faehigkeit_space("rowboat_status") == "roarboot"
    assert verstehen.faehigkeit_space("gibt_es_nicht") is None
    assert verstehen.space_aus_kontext({"space": "coding"}) == "projects"
    assert verstehen.space_aus_kontext({"space": "ideas", "bubble": {"id": "b-1"}}) == "ideas"
    assert verstehen.space_aus_kontext({"space": "ideas"}) is None          # ohne Beleg gilt Ideen nicht
    assert verstehen.space_aus_kontext({"space": "research"}) is None       # neuer Name, gleiche Vorsicht
    assert verstehen.space_aus_kontext({"space": "gibt_es_nicht"}) is None
    assert verstehen.space_name("orders") == "Aufträge"


# ── Jede Faehigkeit gehoert zu einem Bereich ──────────────────────────────

def test_jede_faehigkeit_hat_einen_reiter_ein_gebiet_oder_steht_auf_der_liste():
    ohne = set()
    for eintrag in FAEHIGKEITEN:
        name, gebiet = eintrag["capability"], eintrag.get("space")
        if verstehen.faehigkeit_space(name):
            continue
        if isinstance(gebiet, str) and (gebiet in V.gebiete or gebiet in V.reiter):
            continue
        ohne.add(name)
    assert ohne == OHNE_BEREICH


def test_das_feld_space_einer_faehigkeit_nennt_immer_einen_bekannten_bereich():
    fremd = {e["capability"]: e["space"] for e in FAEHIGKEITEN
             if e.get("space") is not None and e["space"] not in V.gebiete and e["space"] not in V.reiter}
    assert fremd == {}
