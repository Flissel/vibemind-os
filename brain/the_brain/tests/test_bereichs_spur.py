"""Die Bereichs-Spur: was der Agent des angesprochenen Bereichs aus einem Satz gemacht hat
(Entwurf 01.12.2026, Abschnitt 5.5, Baustufe B).

Alle Namen, Meldungen und Ergebnisse sind erfunden. Kein Netz, kein Neo4j.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import bereichs_spur as bs  # noqa: E402

SCHLUESSEL = {"auftrag_id", "bereich", "agent", "stand", "quelle", "begonnen", "beendet", "ergebnis",
              "ergebnis_laenge", "schritte", "schritte_gesamt"}


# ── Das Format ───────────────────────────────────────────────────────────────────────────

def test_spur_hat_genau_die_vereinbarten_schluessel():
    s = bs.spur(auftrag_id="a-1", bereich="coding", agent="coding-agent", stand="laeuft", quelle="coding_dienst")
    assert set(s) == SCHLUESSEL
    assert s["schritte"] is None and s["schritte_gesamt"] is None
    assert (s["ergebnis"], s["ergebnis_laenge"]) == (None, None)


def test_schritt_hat_genau_die_vereinbarten_schluessel():
    assert bs.schritt(1, "klick", zeit=101.0, ok=True, dauer_ms=90, meldung="erfundene Meldung") == {
        "nr": 1, "zeit": 101.0, "art": "klick", "ok": True, "dauer_ms": 90, "meldung": "erfundene Meldung"}
    assert bs.schritt(2, "tippen") == {"nr": 2, "zeit": None, "art": "tippen", "ok": None, "dauer_ms": None,
                                       "meldung": None}


@pytest.mark.parametrize("status, stand", [
    ("offen", "offen"), ("laeuft", "laeuft"), ("fertig", "fertig"), ("fehler", "gescheitert"),
    ("abgelehnt", "gescheitert"), ("abgelaufen", "gescheitert"), ("unsinn", "offen"), (None, "offen"),
])
def test_stand_aus_dem_status_der_auftragstabelle(status, stand):
    assert bs.stand_aus_auftrag(status) == stand


def test_unbekannter_stand_wird_offen():
    s = bs.spur(auftrag_id="a", bereich="b", agent="c", stand="erledigt", quelle="auftragstabelle")
    assert s["stand"] == "offen"


def test_schritte_ergebnis_und_meldung_werden_begrenzt_und_die_echten_zahlen_bleiben():
    viele = [bs.schritt(i, "klick", ok=True, dauer_ms=10, meldung="m" * 500) for i in range(1, 101)]
    s = bs.spur(auftrag_id="a", bereich="desktop", agent="x", stand="fertig", quelle="desktop_aufgabenbuch",
                ergebnis="e" * 2000, schritte=viele)
    assert len(s["schritte"]) == bs.MAX_SCHRITTE == 60 and s["schritte_gesamt"] == 100
    assert len(s["schritte"][0]["meldung"]) == bs.MAX_MELDUNG == 200
    assert len(s["ergebnis"]) == bs.MAX_ERGEBNIS == 600 and s["ergebnis_laenge"] == 2000


def test_leere_liste_ist_etwas_anderes_als_nicht_gemeldet():
    s = bs.spur(auftrag_id="a", bereich="b", agent="c", stand="fertig", quelle="auftragstabelle", schritte=[])
    assert s["schritte"] == [] and s["schritte_gesamt"] == 0


def test_zeit_aus_zahl_und_iso_text():
    assert bs.sekunden(1700000000) == 1700000000.0
    assert bs.sekunden("2026-12-01T12:00:00+00:00") == 1796126400.0
    assert bs.sekunden("2026-12-01T12:00:00Z") == 1796126400.0
    assert bs.sekunden("unsinn") is None and bs.sekunden(None) is None and bs.sekunden(True) is None


def test_zeiten_der_spur_sind_sekunden():
    s = bs.spur(auftrag_id="a", bereich="b", agent="c", stand="fertig", quelle="auftragstabelle",
                begonnen="2026-12-01T12:00:00+00:00", beendet=1796126460)
    assert s["beendet"] - s["begonnen"] == 60.0


def test_unbrauchbare_schritte_fallen_weg_und_nichts_wirft():
    s = bs.spur(auftrag_id="a", bereich="b", agent="c", stand="fertig", quelle="auftragstabelle",
                schritte=[None, "x", {"nr": 1, "art": "klick"}, bs.schritt(2, "tippen"), {"art": ""}, {"nr": "k"}])
    assert [x["nr"] for x in s["schritte"]] == [1, 2]
    assert set(s["schritte"][0]) == {"nr", "zeit", "art", "ok", "dauer_ms", "meldung"}


def test_kennungen_werden_getrimmt_und_begrenzt_und_fremde_felder_fallen_weg():
    s = bs.spur(auftrag_id="  a-1  ", bereich="x" * 200, agent=None, stand="fertig", quelle="unbekannte_quelle",
                schritte=[{"nr": 1, "art": "  klick ", "angaben": {"x": 1}, "ok": "ja", "dauer_ms": "viel",
                           "meldung": 7}])
    assert s["auftrag_id"] == "a-1" and len(s["bereich"]) == 80 and s["agent"] == ""
    assert s["quelle"] == "auftragstabelle"                      # unbekannte Quelle: die allgemeine
    (schritt,) = s["schritte"]
    assert schritt == {"nr": 1, "zeit": None, "art": "klick", "ok": None, "dauer_ms": None, "meldung": None}
    assert "angaben" not in json.dumps(s)


def test_spur_wirft_nie():
    s = bs.spur(auftrag_id=object(), bereich=3, agent=[], stand=None, quelle=None, begonnen="x", beendet={},
                ergebnis=5, schritte="kaputt")
    assert set(s) == SCHLUESSEL and s["schritte"] is None and s["ergebnis"] is None


# ── Die Uebergabe wird immer geschrieben ─────────────────────────────────────────────────
import time  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from core import decision_graph as dgmod  # noqa: E402
from core import frist  # noqa: E402
from core.plan_executor import PlanExecutor, PlanRecorder  # noqa: E402
from core.plan_schema import HopResult, HopSpec, Plan  # noqa: E402
from web.routers import introspection as intro  # noqa: E402


@pytest.fixture
def graph(monkeypatch):
    monkeypatch.setattr(dgmod, "ENABLED", False)
    return dgmod.DecisionGraph()


def test_uebergabe_melden_schreibt_eine_offene_spur(graph):
    bs.uebergabe_melden(graph, "a0000001", auftrag_id="a-1", bereich="rowboat", agent="rowboat-chat")
    assert frist.warten(2)
    (s,) = graph.bereichs_spuren("a0000001")
    assert (s["stand"], s["agent"], s["bereich"], s["quelle"], s["schritte"]) == (
        "offen", "rowboat-chat", "rowboat", "auftragstabelle", None)
    assert abs(s["begonnen"] - time.time()) < 5


def test_uebergabe_melden_ohne_graph_satz_oder_auftrag_tut_nichts_und_wirft_nicht(graph):
    bs.uebergabe_melden(None, "a0000001", auftrag_id="a-1", bereich="x", agent="y")
    bs.uebergabe_melden(graph, "", auftrag_id="a-1", bereich="x", agent="y")
    bs.uebergabe_melden(graph, "a0000001", auftrag_id="", bereich="x", agent="y")
    bs.uebergabe_melden(object(), "a0000001", auftrag_id="a-1", bereich="x", agent="y")
    assert frist.warten(2) and graph.bereichs_spuren("a0000001") is None


def test_ein_kaputter_graph_haelt_die_uebergabe_nicht_auf():
    class Kaputt:
        def upsert_bereichs_spur(self, *a, **k):
            raise RuntimeError("erfundener Fehler")

    bs.uebergabe_melden(Kaputt(), "a0000001", auftrag_id="a-1", bereich="x", agent="y")
    assert frist.warten(2)


def test_ein_wartender_schritt_hinterlaesst_die_uebergabe_im_graph(graph, monkeypatch, tmp_path):
    monkeypatch.setattr(PlanExecutor, "_exec_hop_kern", lambda self, hop, state, plan_ctx=None: HopResult(
        hop.step_id, False, result={"auftrag_id": "a-77", "agent": "rowboat-chat", "status": "offen"},
        capability=hop.capability, target="openfang:rowboat-chat", pending=True))
    pe = PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))
    pe.attach_decision_graph(graph)
    plan = Plan("plan_abcdef12", "erfundener Satz", "", [HopSpec("s1", "x", capability="rowboat_chat")],
                trace_id="a0000009")
    ergebnis = pe.execute(plan)
    assert ergebnis["pending"] is True and frist.warten(3)
    (s,) = graph.bereichs_spuren("a0000009")
    assert (s["auftrag_id"], s["stand"], s["agent"]) == ("a-77", "offen", "rowboat-chat")


@pytest.mark.parametrize("helfer, modul", [("_coding_starten", "coding_auftrag"), ("_recherche_starten", "recherche_bubble")])
def test_coding_und_recherche_start_melden_die_uebergabe(graph, monkeypatch, helfer, modul):
    import importlib

    from core import agent_auftraege

    m = importlib.import_module(f"core.{modul}")
    monkeypatch.setattr(agent_auftraege, "tabelle_aus_umgebung", lambda: object())
    monkeypatch.setattr(m, "starten", lambda offen, **k: {
        "ok": True, "pending": True, "status": "angenommen", "fertig": False, "space": "coding", "executed": {},
        "auftraege": [{"auftrag_id": "a-5", "agent": "erfundener-agent", "capability": "x"}], "final_text": "ok"})
    monkeypatch.setattr(intro, "_trace_lite", lambda *a, **k: None)
    antwort = getattr(intro, helfer)(SimpleNamespace(_decision_graph=graph), "a0000002", "erfundener Satz", {})
    assert antwort.status_code == 200 and frist.warten(2)
    (s,) = graph.bereichs_spuren("a0000002")
    assert (s["auftrag_id"], s["agent"], s["stand"]) == ("a-5", "erfundener-agent", "laeuft")


def test_ein_gescheiterter_start_meldet_keine_uebergabe(graph, monkeypatch):
    from core import agent_auftraege
    from core import coding_auftrag as ca

    def scheitert(offen, **k):
        raise ca.CodingFehler("erfundener Fehler")

    monkeypatch.setattr(agent_auftraege, "tabelle_aus_umgebung", lambda: object())
    monkeypatch.setattr(ca, "starten", scheitert)
    monkeypatch.setattr(intro, "_trace_lite", lambda *a, **k: None)
    intro._coding_starten(SimpleNamespace(_decision_graph=graph), "a0000003", "erfundener Satz", {})
    assert frist.warten(2) and graph.bereichs_spuren("a0000003") is None
