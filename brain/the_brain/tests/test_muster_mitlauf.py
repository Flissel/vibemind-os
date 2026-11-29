"""Mitlauf der Muster (Gehirn-Plan, Schritt 4a): alle festen Wege, die auf einen Satz passen.

Nur befragt, nie ausgefuehrt. Alle Saetze, Titel und Kennungen sind erfunden.
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import capability_router as crmod  # noqa: E402
from core import entscheidung_graph as eg  # noqa: E402
from core import ideen_abkuerzung as ia  # noqa: E402
from core import muster_mitlauf as mm  # noqa: E402
from core import satz_ergaenzen as se  # noqa: E402
from core import verstehen  # noqa: E402
from core.satz_ereignis import SatzEreignis  # noqa: E402

IDEEN = {"space": "ideas", "bubble": {"id": "b-1", "title": "Thema A"},
         "cards": [{"id": "k-1", "title": "Karte Eins"}], "selection": []}
BEGRUENDUNG = "Begründung: erfundener Grund zum Testen"


class Router:
    def __init__(self, *faehigkeiten):
        self.faehigkeiten = list(faehigkeiten)
        self.aufrufe = []

    def regex_treffer(self, satz, limit=5):
        self.aufrufe.append((satz, limit))
        return self.faehigkeiten[:limit]


@pytest.fixture(autouse=True)
def _sauber(monkeypatch):
    monkeypatch.delenv("VERSTEHEN_ROUTING", raising=False)
    monkeypatch.delenv("SATZ_ERGAENZEN", raising=False)
    ia._OFFEN.clear()
    se._BELEGT.clear()
    for z in se.zaehler.values():
        z.update({k: (-1 if k == "letzte_ms" else 0) for k in z})
    yield
    ia._OFFEN.clear()
    se._BELEGT.clear()


# ── Nur nachsehen ─────────────────────────────────────────────────────────

def test_fester_ideen_satz_wird_erkannt_ohne_etwas_zu_merken_oder_zu_aendern():
    kontext = copy.deepcopy(IDEEN)
    schluessel = ia._offen_schluessel(kontext)
    offen = {"satz": "frueherer Satz", "wahl": {"ersetzen": {}, "ergaenzen": {}}, "frage": "?", "zeit": ia._jetzt()}
    ia._OFFEN[schluessel] = dict(offen)

    t = ia.wuerde_greifen(BEGRUENDUNG, kontext)
    # ein Treffer ist auch die Rueckfrage, die das Muster stellen wuerde (hier: zu welcher Karte)
    assert isinstance(t, dict) and (t.get("capability") or t.get("rueckfrage") is True)
    assert kontext == IDEEN                                   # der Kontext der App bleibt, wie er war
    assert ia._OFFEN == {schluessel: offen}                   # die offene Rueckfrage bleibt unberuehrt

    assert ia.wuerde_greifen("Erfundener Satz ohne jedes Muster xyz", kontext) is None
    assert ia.wuerde_greifen(BEGRUENDUNG, {"space": "sales"}) is None
    assert ia.wuerde_greifen(None, kontext) is None and ia.wuerde_greifen(BEGRUENDUNG, None) is None


def test_der_echte_weg_haette_die_offene_rueckfrage_verworfen():
    # Gegenprobe: ``loese`` raeumt die offene Rueckfrage ab, ``wuerde_greifen`` nicht.
    kontext = copy.deepcopy(IDEEN)
    schluessel = ia._offen_schluessel(kontext)
    ia._OFFEN[schluessel] = {"satz": "x", "name": "karte", "kandidaten": [{"id": "k-1", "title": "Karte Eins"}],
                             "frage": "?", "zeit": ia._jetzt(), "zeilen": None}
    ia.wuerde_greifen(BEGRUENDUNG, kontext)
    assert schluessel in ia._OFFEN
    ia.loese(BEGRUENDUNG, kontext)
    assert schluessel not in ia._OFFEN


def test_router_nennt_alle_passenden_faehigkeiten_ohne_zaehler():
    def faehigkeit(name, *muster):
        return SimpleNamespace(capability=name, patterns=[re.compile(m, re.I) for m in muster], coding_provider=None)

    router = SimpleNamespace(
        _capabilities=[faehigkeit("erste", r"\berfunden"), faehigkeit("keine", r"\bnie\b"),
                       faehigkeit("zweite", r"satz", r"erfunden"), faehigkeit("dritte", r"testen")],
        _provider_allows=crmod.CapabilityRouter._provider_allows, _stats={"matches": 0, "no_match": 0})
    treffer = crmod.CapabilityRouter.regex_treffer(router, "Erfundener   Satz zum Testen")
    assert treffer == ["erste", "zweite", "dritte"]           # alle, in der Reihenfolge von route
    assert crmod.CapabilityRouter.regex_treffer(router, "Erfundener Satz zum Testen", limit=2) == ["erste", "zweite"]
    assert crmod.CapabilityRouter.regex_treffer(router, "  ") == []
    assert router._stats == {"matches": 0, "no_match": 0}
    assert crmod.CapabilityRouter.regex_treffer(SimpleNamespace(), "x") == []      # kaputter Router: leer


# ── Alle Stufen in der Reihenfolge der Kette ──────────────────────────────

def test_mehrere_muster_auf_einem_satz_in_der_reihenfolge_der_kette(monkeypatch):
    monkeypatch.setattr(verstehen, "faehigkeit_space", lambda f: {"bubble_list": "ideas", "sales.x": "sales"}.get(f))
    router = Router("bubble_list", "sales.x")
    kontext = copy.deepcopy(IDEEN)
    t = mm.treffer(BEGRUENDUNG, kontext, router)
    assert t[0]["stufe"] == "ideen" and t[0]["bereich"] == "ideas" and t[0]["faehigkeit"]
    assert t[1:] == [{"stufe": "router", "bereich": "ideas", "faehigkeit": "bubble_list"},
                     {"stufe": "router", "bereich": "sales", "faehigkeit": "sales.x"}]
    assert router.aufrufe == [(BEGRUENDUNG, mm.ROUTER_MAX)]
    assert kontext == IDEEN


def test_jede_stufe_einzeln(monkeypatch):
    from core import coding_auftrag as ca
    from core import sales_saetze

    monkeypatch.setattr(verstehen, "faehigkeit_space", lambda f: "rowboat" if f == "wissen_lesen" else None)
    monkeypatch.setattr(sales_saetze, "loese", lambda s, k: {"capability": "sales.kontakte"})
    monkeypatch.setattr(ca, "ist_bauauftrag", lambda s, space=None: True)
    monkeypatch.setattr(verstehen, "feste_lesefrage", lambda s, space: {"capability": "wissen_lesen"})
    monkeypatch.setattr(verstehen, "bereichsfrage", lambda s: {"wort": "x", "space": "events"})
    monkeypatch.setattr(verstehen, "ideen_satz_von_aussen", lambda s: True)
    t = mm.treffer("Erfundener Satz", {"space": "sales"}, None)
    assert [(x["stufe"], x["bereich"], x["faehigkeit"]) for x in t] == [
        ("sales", "sales", "sales.kontakte"), ("coding", ca.SPACE, "bauauftrag"),
        ("lesen", "rowboat", "wissen_lesen"), ("bereichsfrage", "events", "bereichsfrage"),
        ("ideen-aussen", "ideas", "ideen-von-aussen")]
    # Sales-Saetze gelten nur im Sales-Reiter
    assert "sales" not in [x["stufe"] for x in mm.treffer("Erfundener Satz", {"space": "video"}, None)]
    # "noch nicht" ist auch ein Treffer der Lese-Stufe
    monkeypatch.setattr(verstehen, "feste_lesefrage", lambda s, space: {"antwort": "geht noch nicht"})
    assert ("lesen", "video", "noch-nicht") in [(x["stufe"], x["bereich"], x["faehigkeit"])
                                                for x in mm.treffer("Erfundener Satz", {"space": "video"}, None)]


def test_kaputte_stufe_kostet_die_anderen_nicht(monkeypatch):
    from core import coding_auftrag as ca

    def kaputt(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(ca, "ist_bauauftrag", kaputt)
    monkeypatch.setattr(verstehen, "feste_lesefrage", kaputt)
    monkeypatch.setattr(verstehen, "faehigkeit_space", lambda f: None)
    t = mm.treffer("Erfundener Satz ohne jedes Muster xyz", {"space": "video"}, Router("eine"))
    assert t == [{"stufe": "router", "bereich": None, "faehigkeit": "eine"}]
    assert mm.treffer(None) == [] and mm.treffer("  ") == [] and mm.treffer("x", "kein kontext", object()) is not None


def test_schalter_der_regeln_gilt_auch_im_mitlauf(monkeypatch):
    monkeypatch.setattr(verstehen, "bereichsfrage", lambda s: {"wort": "x", "space": "events"})
    monkeypatch.setattr(verstehen, "ideen_satz_von_aussen", lambda s: True)
    monkeypatch.setenv("VERSTEHEN_ROUTING", "0")
    assert [x["stufe"] for x in mm.treffer("Erfundener Satz ohne jedes Muster xyz", {"space": "video"}, None)] == []


# ── Im Ereignis und am Eintrag ────────────────────────────────────────────

def _ereignis():
    return SatzEreignis.aus_body({"intent": BEGRUENDUNG, "trace_id": "t-9", "context": copy.deepcopy(IDEEN)})


def test_muster_stehen_vor_der_weiche_und_bleiben_wenn_sie_zu_spaet_kommt():
    import threading

    fertig = threading.Event()

    def langsam():
        fertig.wait(5)
        return [{"quelle": "weiche", "bereich": "ideas"}]

    muster = lambda: [{"quelle": "muster", "bereich": "ideas", "faehigkeit": "idea_begruenden", "rang": 1},  # noqa: E731
                      {"quelle": "muster", "bereich": "sales", "faehigkeit": "sales.x", "rang": 2}]
    e = se.ergaenzen(_ereignis(), {"muster": muster, "kandidaten": langsam}, zeit_s=0.05)
    assert [(k.quelle, k.bereich) for k in e.kandidaten] == [("muster", "ideas"), ("muster", "sales")]
    assert e.hinweise == ["kandidaten.zeit"] and se.zaehler["muster"]["mehrfach"] == 1
    fertig.set()
    for _ in range(100):
        if "kandidaten" not in se._BELEGT:
            break
        __import__("time").sleep(0.01)
    e = se.ergaenzen(_ereignis(), {"muster": muster, "kandidaten": langsam}, zeit_s=2)
    assert [k.quelle for k in e.kandidaten] == ["muster", "muster", "weiche"]
    # kein Muster und keine Kandidaten: das Feld bleibt leer und zaehlt nicht als Wissen
    e = se.ergaenzen(_ereignis(), {"muster": lambda: []}, zeit_s=2)
    assert e.kandidaten == [] and "kandidaten" not in e.gefuellt()
    assert se.zaehler["muster"]["mehrfach"] == 2


def test_quelle_bekommt_eine_kopie_des_kontexts(monkeypatch):
    gesehen = {}

    def treffer(satz, kontext, router):
        gesehen.update(satz=satz, kontext=kontext, router=router)
        kontext["veraendert"] = True
        return [{"stufe": "router", "bereich": "ideas", "faehigkeit": "bubble_list"}]

    monkeypatch.setattr(mm, "treffer", treffer)
    kontext = copy.deepcopy(IDEEN)
    quellen = se.quellen_bauen(_ereignis(), kontext=kontext, router="router")
    kontext["bubble"]["title"] = "spaeter geaendert"          # die Kette aendert den Kontext unterwegs
    assert quellen["muster"]() == [{"quelle": "muster", "bereich": "ideas", "faehigkeit": "bubble_list", "rang": 1}]
    assert gesehen["kontext"]["bubble"]["title"] == "Thema A" and gesehen["router"] == "router"
    assert "veraendert" not in kontext


def test_am_eintrag_stehen_die_muster_nur_als_kennungen(monkeypatch):
    e = se.ergaenzen(_ereignis(), {"muster": lambda: [
        {"quelle": "muster", "bereich": "ideas", "faehigkeit": "idea_begruenden", "rang": 1},
        {"quelle": "muster", "bereich": None, "faehigkeit": "bauauftrag", "rang": 2},
        {"quelle": "muster", "bereich": "Angebot Firma A", "faehigkeit": "Geheimer Satz", "rang": 3}],
        "kandidaten": lambda: [{"quelle": "weiche", "bereich": "sales", "faehigkeit": "sales.x"}]}, zeit_s=2)
    assert eg.muster_aus(e) == ["ideas:idea_begruenden", "-:bauauftrag", "-:-"]
    eintrag = eg.eintrag_bauen({"trace_id": "t-9", "ok": True}, satz=BEGRUENDUNG, ereignis=e)
    assert eintrag["muster"] == ["ideas:idea_begruenden", "-:bauauftrag", "-:-"]
    assert "Angebot" not in str(eintrag["muster"]) and "Geheimer" not in str(eintrag["muster"])
    assert eg.muster_aus(None) == [] and eg.eintrag_bauen({"trace_id": "t-9"}, satz="x")["muster"] == []

    from core import decision_graph as dgmod

    monkeypatch.setattr(dgmod, "ENABLED", False)
    dg = dgmod.DecisionGraph()
    dg.upsert_entscheidung(eintrag)
    dg.upsert_entscheidung({"trace_id": "t-10", "muster": "unsinn"})
    gespeichert = list(dg._mem_entscheidungen)
    assert gespeichert[-2]["muster"] == eintrag["muster"] and gespeichert[-1]["muster"] == []
    assert "e.muster = $muster" in dgmod.DecisionGraph._ENTSCHEIDUNG_CYPHER
