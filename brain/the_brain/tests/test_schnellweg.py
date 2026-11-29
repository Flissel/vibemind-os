"""Schneller Weg fuer feste Saetze (Gehirn-Plan, Schritt 4c).

Gegen Attrappen: kein Wissensspeicher, kein Graph, kein Modell. Alle Saetze sind erfunden.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import decision_recall, decision_self_prior, plan_critic  # noqa: E402
from core import plan_executor as pemod  # noqa: E402
from core import schnellweg as sw  # noqa: E402
from core.plan_executor import PlanExecutor, PlanRecorder  # noqa: E402
from core.plan_schema import HopResult, HopSpec, Plan  # noqa: E402

SATZ = "Erfundener Satz zum Testen"


def plan(plan_id="ideen_1700000000000", schritte=1):
    return Plan(plan_id, SATZ, "", [HopSpec(f"s{i + 1}", "x", capability="idea.create") for i in range(schritte)],
                trace_id="t-9")


class Graph:
    def __init__(self):
        self.plaene, self.schritte = [], []

    def is_connected(self):
        return True

    def upsert_plan(self, **kw):
        self.plaene.append(kw["plan_id"])

    def upsert_hop(self, **kw):
        self.schritte.append((kw["plan_id"], kw["step_id"]))


@pytest.fixture()
def lauf(monkeypatch, tmp_path):
    """Ein Ausfuehrer mit gezaehlten Aufrufen. ``frei`` haelt das Schreiben ins Gedaechtnis an."""
    monkeypatch.delenv("SCHNELLWEG", raising=False)
    monkeypatch.setattr(sw, "_NACHLAUF", None)
    z = {"recall": 0, "prior": 0, "critic": 0, "record": 0, "update": 0}
    frei = threading.Event()
    frei.set()

    def zaehle(name, wert):
        def f(*a, **k):
            z[name] += 1
            return wert
        return f

    def record(*a, **k):
        frei.wait(5)
        z["record"] += 1

    monkeypatch.setattr(decision_recall, "recall", zaehle("recall", []))
    monkeypatch.setattr(decision_recall, "record", record)
    monkeypatch.setattr(decision_self_prior, "prior", zaehle("prior", {}))
    monkeypatch.setattr(decision_self_prior, "update", zaehle("update", None))
    monkeypatch.setattr(plan_critic, "critique", zaehle("critic", {}))
    monkeypatch.setattr(PlanExecutor, "_exec_hop_kern",
                        lambda self, hop, state, plan_ctx=None: HopResult(hop.step_id, True, result="Notiert.",
                                                                           capability=hop.capability))
    pe = PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))
    graph = Graph()
    pe.attach_decision_graph(graph)
    return SimpleNamespace(pe=pe, z=z, frei=frei, graph=graph)


# ── Wann der schnelle Weg gilt ────────────────────────────────────────────

@pytest.mark.parametrize("plan_id, schritte, fest", [
    ("ideen_1", 1, True), ("shortcut_1", 1, True), ("lesen_1", 1, True), ("sales_1", 1, True),
    ("plan_1", 1, False),                 # der Planer hat entschieden
    ("recherche_1", 1, False), ("fenster-1", 1, False), ("unbekannt", 1, False), ("", 1, False),
    ("ideen_1", 2, False), ("ideen_1", 0, False),
])
def test_nur_feste_saetze_mit_genau_einem_schritt(monkeypatch, plan_id, schritte, fest):
    assert sw.fester_satz(plan(plan_id, schritte)) is fest
    monkeypatch.setenv("SCHNELLWEG", "1")
    assert sw.gilt(plan(plan_id, schritte)) is fest
    monkeypatch.setenv("SCHNELLWEG", "0")
    assert sw.gilt(plan(plan_id, schritte)) is False


def test_schalter_ist_in_der_vorgabe_aus(monkeypatch):
    monkeypatch.delenv("SCHNELLWEG", raising=False)
    assert sw.an() is False and sw.gilt(plan()) is False
    assert sw.fester_satz(None) is False and sw.fester_satz(SimpleNamespace(hops="x", plan_id="ideen_1")) is False


# ── Der Nachlauf ──────────────────────────────────────────────────────────

def test_nachlauf_arbeitet_spaeter_und_zaehlt():
    n = sw.Nachlauf()
    frei, getan = threading.Event(), []
    assert n.nachher(lambda: (frei.wait(5), getan.append(1))) is True
    assert n.nachher(lambda: getan.append(2)) is True
    assert getan == []                                         # die Antwort waere schon unterwegs
    frei.set()
    assert n.warten(3) and getan == [1, 2]
    assert (n.zaehler["gemeldet"], n.zaehler["erledigt"], n.zaehler["fehler"]) == (2, 2, 0)


def test_volle_schlange_schreibt_sofort_und_verliert_nichts():
    n = sw.Nachlauf(maxsize=1)
    frei, getan = threading.Event(), []
    n.nachher(lambda: frei.wait(5))                            # belegt den Faden
    time.sleep(0.05)
    assert n.nachher(lambda: getan.append("schlange")) is True
    assert n.nachher(lambda: getan.append("sofort")) is False  # voll: laeuft an Ort und Stelle
    assert getan == ["sofort"] and n.zaehler["sofort"] == 1
    frei.set()
    assert n.warten(3) and getan == ["sofort", "schlange"]


def test_fehler_im_nachlauf_wird_gezaehlt_und_haelt_nichts_auf():
    n = sw.Nachlauf()
    getan = []
    n.nachher(lambda: 1 / 0)
    n.nachher(lambda: getan.append(1))
    assert n.warten(3) and getan == [1] and n.zaehler["fehler"] == 1 and n.zaehler["erledigt"] == 1


# ── Im Ausfuehrer ─────────────────────────────────────────────────────────

def test_ohne_schalter_bleibt_alles_wie_bisher(lauf):
    ergebnis = lauf.pe.execute(plan())
    assert ergebnis["executed"]["s1"]["ok"] is True
    assert (lauf.z["recall"], lauf.z["prior"], lauf.z["critic"], lauf.z["record"]) == (1, 1, 1, 1)
    assert lauf.graph.plaene == ["ideen_1700000000000"]        # schon geschrieben, als die Antwort kam
    assert sw._NACHLAUF is None                                # der Nachlauf wurde nie gebraucht


def test_fester_satz_sucht_vorher_nichts_und_schreibt_im_hintergrund(lauf, monkeypatch):
    monkeypatch.setenv("SCHNELLWEG", "1")
    ereignisse = []
    monkeypatch.setattr(lauf.pe, "_publish", lambda art, daten: ereignisse.append((art, daten)))
    lauf.frei.clear()                                          # das Gedaechtnis ist langsam
    start = time.monotonic()
    ergebnis = lauf.pe.execute(plan())
    assert time.monotonic() - start < 2                        # die Antwort wartet nicht darauf
    assert ergebnis["executed"]["s1"]["ok"] is True
    assert (lauf.z["recall"], lauf.z["prior"], lauf.z["critic"]) == (0, 0, 0)
    assert lauf.z["record"] == 0
    kontext = [d for art, d in ereignisse if art == "plan_context"]
    assert kontext == [{"plan_id": "ideen_1700000000000", "recall_count": 0, "self_prior_best": None,
                        "critic_recommend": None, "critic_score": 0.0, "schnellweg": True}]
    lauf.frei.set()
    assert sw.nachlauf().warten(3)
    # nachgeholt: Graph und Gedaechtnis sind vollstaendig
    assert lauf.z["record"] == 1 and lauf.graph.plaene == ["ideen_1700000000000"]
    assert lauf.graph.schritte == [("ideen_1700000000000", "s1")]
    assert sw.zaehler()["an"] is True and sw.zaehler()["erledigt"] >= 1


@pytest.mark.parametrize("anderer", [plan("plan_1700000000000"), plan("ideen_1700000000000", schritte=2)])
def test_planer_und_ketten_laufen_auch_mit_schalter_wie_bisher(lauf, monkeypatch, anderer):
    monkeypatch.setenv("SCHNELLWEG", "1")
    lauf.pe.execute(anderer)
    assert (lauf.z["recall"], lauf.z["prior"], lauf.z["critic"], lauf.z["record"]) == (1, 1, 1, 1)
    assert sw._NACHLAUF is None


def test_wissenstreffer_fuer_die_anzeige_entfallen_nur_auf_dem_schnellen_weg():
    suchen = []
    pe = PlanExecutor(kg=SimpleNamespace(client=object(), search=lambda *a, **k: suchen.append(a) or []))
    hop = HopSpec("s1", "x", capability="gibt_es_nicht", arg_template="Erfundener Text")
    pe._exec_hop_kern(hop, {}, {"plan_id": "p", "trace_id": "t", "schnellweg": True})
    assert suchen == []
    pe._exec_hop_kern(hop, {}, {"plan_id": "p", "trace_id": "t"})
    assert len(suchen) == 1


def test_die_naht_im_ausfuehrer_ist_da():
    quelle = Path(pemod.__file__).read_text(encoding="utf-8")
    assert "def _nachbereiten() -> None:" in quelle and "_schnellweg.nachher(_nachbereiten)" in quelle
    assert 'kg_hits = [] if plan_ctx.get("schnellweg") else self._capture_kg_hits(hop, rendered_arg)' in quelle
