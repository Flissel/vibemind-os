"""Zeitlimits im Plan-Ausfuehrer (Befund 30.11.2026: 27,9 s Warten vor einem festen Einzelschritt).

Gegen Attrappen: kein Wissensspeicher, kein Einbettungsdienst. Alle Saetze sind erfunden.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import decision_recall, decision_self_prior, frist, plan_critic  # noqa: E402
from core import plan_executor as pemod  # noqa: E402
from core.plan_executor import PlanExecutor, PlanRecorder  # noqa: E402
from core.plan_schema import HopResult, HopSpec, Plan  # noqa: E402

SATZ = "Erfundener Satz zum Testen"


@pytest.fixture(autouse=True)
def _sauber(monkeypatch):
    for name in ("PLAN_VORLAUF_ZEIT_S", "PLAN_KG_TREFFER_ZEIT_S", "PLAN_NACHLAUF_ZEIT_S"):
        monkeypatch.delenv(name, raising=False)
    assert frist.warten(5)
    frist.zaehler.clear()
    yield
    assert frist.warten(8)


# ── mit_frist ─────────────────────────────────────────────────────────────

def test_schnelle_arbeit_liefert_ihr_ergebnis_wie_bisher():
    assert frist.mit_frist(lambda: 7, 1.0, name="a") == (7, True)
    assert frist.zaehler["a"]["fertig"] == 1 and frist.zaehler["a"]["letzte_ms"] >= 0


def test_langsame_arbeit_haelt_nicht_auf_und_laeuft_zu_ende():
    frei, getan = threading.Event(), []

    def langsam():
        frei.wait(5)
        getan.append(1)
        return "spaet"

    start = time.monotonic()
    assert frist.mit_frist(langsam, 0.05, vorgabe="leer", name="b") == ("leer", False)
    assert time.monotonic() - start < 1 and getan == []
    assert frist.zaehler["b"]["zeit"] == 1
    frei.set()
    assert frist.warten(3) and getan == [1]                    # nichts wird abgebrochen oder verworfen


def test_fehler_gilt_als_fertig_ohne_ergebnis():
    assert frist.mit_frist(lambda: 1 / 0, 1.0, vorgabe=[], name="c") == ([], True)
    assert frist.zaehler["c"]["fehler"] == 1


def test_haengen_alle_faeden_wird_nicht_mehr_nachgeschlagen_aber_weiter_geschrieben():
    frei, geschrieben = threading.Event(), []
    for _ in range(frist.FAEDEN):
        frist.mit_frist(lambda: frei.wait(5), 0.01, name="haengt")
    start = time.monotonic()
    assert frist.mit_frist(lambda: "nie gefragt", 5.0, vorgabe="leer", name="suche") == ("leer", False)
    assert time.monotonic() - start < 0.5 and frist.zaehler["suche"]["uebersprungen"] == 1
    # Schreiben wird trotzdem eingereiht und geht nicht verloren
    assert frist.mit_frist(lambda: geschrieben.append(1), 0.01, name="schreiben", immer=True)[1] is False
    frei.set()
    assert frist.warten(5) and geschrieben == [1]


@pytest.mark.parametrize("wert, erwartet", [("0.5", 0.5), ("unsinn", 2.0), ("0", 0.05), ("999", 30.0)])
def test_zeitlimit_aus_der_umgebung(monkeypatch, wert, erwartet):
    monkeypatch.setenv("PLAN_VORLAUF_ZEIT_S", wert)
    assert frist.sekunden("PLAN_VORLAUF_ZEIT_S", 2.0) == erwartet
    monkeypatch.delenv("PLAN_VORLAUF_ZEIT_S")
    assert frist.sekunden("PLAN_VORLAUF_ZEIT_S", 2.0) == 2.0


# ── Im Plan-Ausfuehrer ────────────────────────────────────────────────────

def plan(plan_id="fenster-1700000000000"):
    return Plan(plan_id, SATZ, "", [HopSpec("s1", "x", capability="desktop_screen_read")], trace_id="t-9")


class Graph:
    def __init__(self):
        self.plaene = []

    def is_connected(self):
        return True

    def upsert_plan(self, **kw):
        self.plaene.append(kw["plan_id"])

    def upsert_hop(self, **kw):
        pass


@pytest.fixture()
def lauf(monkeypatch, tmp_path):
    """Ein Ausfuehrer mit gezaehlten Aufrufen. ``frei`` laesst den Einbettungsdienst haengen."""
    z = {"recall": 0, "prior": 0, "record": 0}
    frei = threading.Event()
    frei.set()

    def recall(*a, **k):
        frei.wait(8)
        z["recall"] += 1
        return [{"plan_id": "p-alt"}]

    def prior(*a, **k):
        frei.wait(8)
        z["prior"] += 1
        return {"best_capability": "desktop_screen_read"}

    def record(*a, **k):
        frei.wait(8)
        z["record"] += 1

    monkeypatch.setattr(decision_recall, "recall", recall)
    monkeypatch.setattr(decision_recall, "record", record)
    monkeypatch.setattr(decision_self_prior, "prior", prior)
    monkeypatch.setattr(decision_self_prior, "update", lambda *a, **k: None)
    monkeypatch.setattr(plan_critic, "critique", lambda *a, **k: {})
    monkeypatch.setattr(PlanExecutor, "_exec_hop_kern",
                        lambda self, hop, state, plan_ctx=None: HopResult(hop.step_id, True, result="Gelesen.",
                                                                           capability=hop.capability))
    pe = PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))
    graph = Graph()
    pe.attach_decision_graph(graph)
    return SimpleNamespace(pe=pe, z=z, frei=frei, graph=graph)


def test_mit_schnellem_dienst_ist_alles_wie_bisher(lauf):
    ergebnis = lauf.pe.execute(plan())
    assert ergebnis["executed"]["s1"]["ok"] is True
    assert ergebnis["decision_context"]["recall"] == [{"plan_id": "p-alt"}]
    assert ergebnis["decision_context"]["self_prior"] == {"best_capability": "desktop_screen_read"}
    assert "vorlauf_zeit" not in ergebnis["decision_context"]
    # geschrieben, bevor die Antwort kam
    assert (lauf.z["recall"], lauf.z["prior"], lauf.z["record"]) == (1, 1, 1) and lauf.graph.plaene == [plan().plan_id]


def test_haengender_einbettungsdienst_haelt_den_schritt_nicht_auf(lauf, monkeypatch):
    monkeypatch.setenv("PLAN_VORLAUF_ZEIT_S", "0.1")
    monkeypatch.setenv("PLAN_NACHLAUF_ZEIT_S", "0.1")
    lauf.frei.clear()                                          # der Dienst antwortet nicht
    start = time.monotonic()
    ergebnis = lauf.pe.execute(plan())
    dauer = time.monotonic() - start
    assert dauer < 3, dauer                                    # vorher: so lange, wie der Dienst brauchte
    assert ergebnis["executed"]["s1"]["ok"] is True and ergebnis["ok"] is True
    assert ergebnis["decision_context"]["recall"] == [] and ergebnis["decision_context"]["self_prior"] == {}
    assert ergebnis["decision_context"]["vorlauf_zeit"] is True
    assert lauf.z["record"] == 0 and frist.zaehler["plan_vorlauf"]["zeit"] == 1
    lauf.frei.set()
    assert frist.warten(8)
    # nachgeholt: das Gedaechtnis bekommt den Eintrag trotzdem
    assert lauf.z["record"] == 1 and lauf.graph.plaene == [plan().plan_id]


def test_was_vom_vorlauf_schon_da_ist_zaehlt(lauf, monkeypatch):
    monkeypatch.setenv("PLAN_VORLAUF_ZEIT_S", "0.2")
    monkeypatch.setattr(decision_recall, "recall", lambda *a, **k: [{"plan_id": "p-alt"}])   # schnell
    lauf.frei.clear()                                                                          # prior haengt
    ergebnis = lauf.pe.execute(plan())
    assert ergebnis["decision_context"]["recall"] == [{"plan_id": "p-alt"}]
    assert ergebnis["decision_context"]["self_prior"] == {} and ergebnis["decision_context"]["vorlauf_zeit"] is True
    lauf.frei.set()


def test_wissenstreffer_im_schritt_haben_ein_eigenes_limit(monkeypatch):
    monkeypatch.setenv("PLAN_KG_TREFFER_ZEIT_S", "0.1")
    frei = threading.Event()

    def suche(*a, **k):
        frei.wait(8)
        return []

    pe = PlanExecutor(kg=SimpleNamespace(client=object(), search=suche))
    hop = HopSpec("s1", "x", capability="gibt_es_nicht", arg_template="Erfundener Text")
    start = time.monotonic()
    pe._exec_hop_kern(hop, {}, {"plan_id": "p", "trace_id": "t"})
    assert time.monotonic() - start < 3 and frist.zaehler["plan_kg_treffer"]["zeit"] == 1
    frei.set()


class Protokoll:
    """Ausfuehrungsprotokoll, dessen Schreiben am Einbettungsdienst haengen kann."""

    enabled = True

    def __init__(self):
        self.frei = threading.Event()
        self.frei.set()
        self.stufen = []

    def record_step(self, **felder):
        self.frei.wait(8)
        self.stufen.append(felder["stage"])


def test_das_ausfuehrungsprotokoll_schreibt_mit_schnellem_dienst_vor_der_antwort(lauf):
    lauf.pe._exec_log = Protokoll()
    lauf.pe.execute(plan())
    assert lauf.pe._exec_log.stufen == ["finish"]


def test_das_ausfuehrungsprotokoll_haelt_den_satz_nicht_auf(lauf, monkeypatch):
    # Befund 30.11.: die einzige Stelle ohne Frist, 30 s je Satz bei haengendem Dienst.
    monkeypatch.setenv("PLAN_EXEC_LOG_ZEIT_S", "0.1")
    protokoll = Protokoll()
    protokoll.frei.clear()
    lauf.pe._exec_log = protokoll
    start = time.monotonic()
    ergebnis = lauf.pe.execute(plan())
    assert time.monotonic() - start < 3
    assert ergebnis["ok"] is True and protokoll.stufen == []
    assert frist.zaehler["plan_exec_log"]["zeit"] == 1
    protokoll.frei.set()
    assert frist.warten(8)
    assert protokoll.stufen == ["finish"]                      # nachgeholt, nicht verworfen


def test_ein_abgeschaltetes_protokoll_wird_nicht_gefragt(lauf):
    protokoll = Protokoll()
    protokoll.enabled = False
    lauf.pe._exec_log = protokoll
    lauf.pe.execute(plan())
    assert protokoll.stufen == []


def test_die_naht_im_ausfuehrer_ist_da():
    quelle = Path(pemod.__file__).read_text(encoding="utf-8")
    for text in ('name="plan_vorlauf"', 'name="plan_kg_treffer"', 'name="plan_nachlauf", immer=True',
                 'name="plan_episode", immer=True', 'name="plan_exec_log", immer=True'):
        assert text in quelle, text
    # kein direkter Aufruf mehr am Protokoll vorbei
    assert quelle.count("record_step(") == 1
