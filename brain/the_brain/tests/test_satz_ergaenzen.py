"""Das Gehirn ergaenzt das Ereignis vor der Wahl (Gehirn-Plan, Schritt 2c).

Alles gegen Attrappen: kein Neo4j, keine Datenbank, kein Einbettungsmodell. Alle Saetze, Titel
und Kennungen sind erfunden.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import decision_graph as dgmod  # noqa: E402
from core import entscheidung_graph as eg  # noqa: E402
from core import satz_ergaenzen as se  # noqa: E402
from core.satz_ereignis import SatzEreignis  # noqa: E402

SATZ = "Erfundener Satz zum Testen"
JETZT = 1_000_000.0


def ereignis(**kontext):
    return SatzEreignis.aus_body({"intent": SATZ, "trace_id": "t-9",
                                  "context": {"space": "ideas", "sitzung": "s-1", **kontext}})


@pytest.fixture(autouse=True)
def _sauber(monkeypatch):
    monkeypatch.delenv("SATZ_ERGAENZEN", raising=False)
    monkeypatch.delenv("SATZ_ERGAENZEN_ZEIT_S", raising=False)
    se._BELEGT.clear()
    for z in se.zaehler.values():
        z.update({"da": 0, "zeit": 0, "fehler": 0, "belegt": 0, "letzte_ms": -1})
    yield
    se._BELEGT.clear()


# ── Ergaenzen mit Zeitgrenze ──────────────────────────────────────────────

def test_alle_fuenf_teile_kommen_ins_ereignis_und_zaehlen_als_wissen():
    e = se.ergaenzen(ereignis(), {
        "verlauf": lambda: [{"spur": "t-1", "vor_s": 12.5, "weg": "ideen", "bereich": "ideas", "ausgang": "erledigt"}],
        "offen": lambda: {"rueckfrage": "offen", "auftraege": {"coding": 2}},
        "zuletzt_geaendert": lambda: [{"karte_id": "k-1", "art": "geaendert", "vor_s": 40.0}],
        "kandidaten": lambda: [{"quelle": "weiche", "bereich": "ideas", "faehigkeit": "idea_create",
                                "punkte": 0.81, "rang": 1}],
        "erinnerung": lambda: [{"bereich": "ideas", "faehigkeit": "idea_create", "ausgang": "success", "naehe": 0.7}],
    }, zeit_s=2)
    assert e.hinweise == []
    assert (e.verlauf[0].weg, e.offen.auftraege, e.zuletzt_geaendert[0].karte_id) == ("ideen", {"coding": 2}, "k-1")
    assert (e.kandidaten[0].punkte, e.erinnerung[0].ausgang) == (0.81, "success")
    for teil in ("verlauf", "offen", "zuletzt_geaendert", "kandidaten", "erinnerung"):
        assert teil in e.gefuellt()
        assert se.zaehler[teil]["da"] == 1 and se.zaehler[teil]["letzte_ms"] >= 0
    assert set(eg.wusste_aus(e)["wusste"]) >= {"verlauf", "offen", "kandidaten", "erinnerung", "zuletzt_geaendert"}


def test_was_die_app_schickte_bleibt_unveraendert():
    vorher = ereignis(bubble={"id": "b-1", "title": "Thema A"})
    nachher = se.ergaenzen(vorher, {"offen": lambda: {"rueckfrage": None, "auftraege": {}}}, zeit_s=2)
    assert (nachher.satz, nachher.sitzung, nachher.ort.reiter, nachher.ort.bubble.id) == (SATZ, "s-1", "ideas", "b-1")
    assert vorher.offen.auftraege == {} and "offen" not in nachher.gefuellt()      # nichts offen ist kein Wissen


def test_text_aus_einer_quelle_kommt_nicht_ins_ereignis():
    e = se.ergaenzen(ereignis(), {
        "verlauf": lambda: [{"spur": "t-1", "weg": "ideen", "text": "Angebot Firma A", "satz": "Geheimer Satz"}],
        "kandidaten": lambda: [{"quelle": "weiche", "bereich": "Angebot Firma A", "intent": "Geheimer Satz"}],
        "erinnerung": lambda: [{"faehigkeit": "idea_create", "intent": "Geheimer Satz", "rationale": "Firma A"}],
        "offen": lambda: {"rueckfrage": "Angebot Firma A", "auftraege": {"Firma A": 3, "coding": "viele", "ideas": 1}},
    }, zeit_s=2)
    text = e.model_dump_json()
    for wort in ("Angebot", "Firma", "Geheimer"):
        assert wort not in text, wort
    assert e.kandidaten[0].bereich is None and e.offen.auftraege == {"ideas": 1} and e.offen.rueckfrage is None


def test_zu_langsame_quelle_haelt_den_satz_nicht_auf_und_wird_vermerkt():
    fertig = threading.Event()

    def langsam():
        fertig.wait(5)
        return [{"quelle": "weiche", "bereich": "ideas"}]

    start = time.monotonic()
    e = se.ergaenzen(ereignis(), {"kandidaten": langsam, "offen": lambda: {"rueckfrage": "offen"}}, zeit_s=0.05)
    assert time.monotonic() - start < 1
    assert e.hinweise == ["kandidaten.zeit"] and e.kandidaten == [] and e.offen.rueckfrage == "offen"
    assert se.zaehler["kandidaten"]["zeit"] == 1
    # solange der erste Aufruf laeuft, startet kein zweiter daneben
    e2 = se.ergaenzen(ereignis(), {"kandidaten": langsam}, zeit_s=0.05)
    assert e2.hinweise == ["kandidaten.belegt"] and se.zaehler["kandidaten"]["belegt"] == 1
    fertig.set()
    for _ in range(100):
        if "kandidaten" not in se._BELEGT:
            break
        time.sleep(0.01)
    e3 = se.ergaenzen(ereignis(), {"kandidaten": langsam}, zeit_s=2)
    assert e3.hinweise == [] and e3.kandidaten[0].bereich == "ideas"


def test_kaputte_quelle_wird_vermerkt_der_rest_bleibt():
    def kaputt():
        raise RuntimeError("x")

    e = se.ergaenzen(ereignis(), {"verlauf": kaputt, "zuletzt_geaendert": lambda: "unsinn",
                                  "offen": lambda: {"rueckfrage": "offen"}}, zeit_s=2)
    assert e.hinweise == ["verlauf.fehler"] and e.zuletzt_geaendert == [] and e.offen.rueckfrage == "offen"
    assert se.zaehler["verlauf"]["fehler"] == 1


def test_hinweise_der_app_bleiben_und_listen_sind_begrenzt():
    e0 = SatzEreignis.aus_body({"intent": SATZ, "context": {"space": "ideas", "blick": "unsinn"}})
    e = se.ergaenzen(e0, {"verlauf": lambda: [{"spur": f"t-{i}"} for i in range(20)],
                          "kandidaten": lambda: 1 / 0}, zeit_s=2)
    assert e.hinweise == ["blick", "kandidaten.fehler"] and len(e.verlauf) == se.VERLAUF_MAX


@pytest.mark.parametrize("quellen", [{}, {"unbekannt": lambda: 1}])
def test_ohne_quellen_oder_ereignis_bleibt_alles(quellen):
    e = ereignis()
    assert se.ergaenzen(e, quellen) is e
    assert se.ergaenzen(None, {"offen": lambda: {}}) is None


def test_schalter_und_zeitgrenze(monkeypatch):
    assert se.an() and se.zeitgrenze_s() == 0.3
    monkeypatch.setenv("SATZ_ERGAENZEN", "0")
    monkeypatch.setenv("SATZ_ERGAENZEN_ZEIT_S", "unsinn")
    assert not se.an() and se.zeitgrenze_s() == 0.3
    monkeypatch.setenv("SATZ_ERGAENZEN_ZEIT_S", "99")
    assert se.zeitgrenze_s() == 2.0


# ── Die Quellen ───────────────────────────────────────────────────────────

def _graph(monkeypatch):
    monkeypatch.setattr(dgmod, "ENABLED", False)
    return dgmod.DecisionGraph()


def test_verlauf_kommt_je_sitzung_aus_dem_graphen_ohne_text(monkeypatch):
    dg = _graph(monkeypatch)
    for i, (sitzung, weg, ok) in enumerate([("s-1", "ideen", True), ("s-2", "chat", True),
                                            ("s-1", "nicht-verstanden", False), ("s-1", "rueckfrage", None),
                                            ("s-1", "plan-executor", True)]):
        dg.upsert_entscheidung({"trace_id": f"t{i}", "ts": JETZT - 100 + i * 10, "weg": weg, "ok": ok,
                                "bereich": "ideas", "sitzung": sitzung, "text": "Angebot Firma A"})
    zeilen = dg.verlauf_der_sitzung("s-1", limit=3)
    assert [z["spur"] for z in zeilen] == ["t4", "t3", "t2"]            # juengste zuerst, nur diese Sitzung
    assert set(zeilen[0]) == {"spur", "ts", "weg", "ok", "bereich"}
    verlauf = se.verlauf_lesen(dg, "s-1", jetzt=JETZT)
    assert [(v["weg"], v["ausgang"], v["vor_s"]) for v in verlauf] == [
        ("plan-executor", "erledigt", 60.0), ("rueckfrage", "rueckfrage", 70.0), ("nicht-verstanden", "absage", 80.0)]
    assert "Angebot" not in json.dumps(verlauf)
    assert dg.verlauf_der_sitzung("s-9") == [] and dg.verlauf_der_sitzung("Angebot Firma A") == []
    assert dg.verlauf_der_sitzung(None) == []


def test_sitzung_steht_am_eintrag_nur_als_kennung(monkeypatch):
    eintrag = eg.eintrag_bauen({"trace_id": "t-9", "ok": True}, satz=SATZ, ereignis=ereignis())
    assert eintrag["sitzung"] == "s-1"
    assert eg.eintrag_bauen({"trace_id": "t-9"}, satz=SATZ)["sitzung"] is None
    dg = _graph(monkeypatch)
    dg.upsert_entscheidung({"trace_id": "t1", "sitzung": "Angebot Firma A"})
    assert list(dg._mem_entscheidungen)[-1]["sitzung"] is None
    assert "s.sitzung = $sitzung" in dgmod.DecisionGraph._ENTSCHEIDUNG_CYPHER


def test_offen_zaehlt_auftraege_je_bereich(monkeypatch):
    from core import hoeflichkeit, verstehen

    monkeypatch.setattr(hoeflichkeit, "etwas_offen", lambda: True)
    monkeypatch.setattr(verstehen, "faehigkeit_space", lambda f: {"idea_create": "ideas", "bauen": "coding"}.get(f))
    tabelle = SimpleNamespace(offene_faehigkeiten=lambda limit=50: [
        {"capability": "idea_create"}, {"capability": "bauen"}, {"capability": "bauen"}, {"capability": "x"}, "y"])
    assert se.offen_lesen(tabelle) == {"rueckfrage": "offen", "auftraege": {"ideas": 1, "coding": 2, "unbekannt": 2}}
    monkeypatch.setattr(hoeflichkeit, "etwas_offen", lambda: False)
    assert se.offen_lesen(SimpleNamespace(offene_faehigkeiten=lambda limit=50: []))["rueckfrage"] is None


def test_auftragstabelle_fragt_nur_die_faehigkeit_ab():
    from core.agent_auftraege import AuftragsTabelle

    gesehen = {}

    class Http:
        def request(self, methode, url, headers=None, params=None, json=None, timeout=None):
            gesehen.update(methode=methode, params=params)
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: [{"capability": "bauen"}])

    assert AuftragsTabelle("http://127.0.0.1:1", "k", http=Http()).offene_faehigkeiten(limit=7) == [{"capability": "bauen"}]
    assert gesehen == {"methode": "GET", "params": {"status": "in.(offen,laeuft)", "select": "capability", "limit": "7"}}


def test_aenderungen_holen_nur_karte_art_und_alter(monkeypatch):
    from core import config

    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:1")
    monkeypatch.setattr(config, "get_secret", lambda name: "erfundener-schluessel")
    gesehen = {}

    class Http:
        def get(self, url, params=None, headers=None, timeout=None, allow_redirects=None):
            gesehen.update(url=url, params=params, umleiten=allow_redirects)
            return SimpleNamespace(status_code=200, json=lambda: [
                {"erstellt_am": "1970-01-12T13:46:00+00:00", "vorgang": "UPDATE", "zeilen_id": "k-1",
                 "nachher": {"title": "Angebot Firma A"}},
                {"erstellt_am": None, "vorgang": "DROP", "zeilen_id": "k-2"}, "x"])

    zeilen = se.aenderungen_lesen("b-1", http=Http(), jetzt=JETZT)
    assert zeilen == [{"karte_id": "k-1", "art": "geaendert", "vor_s": 40.0},
                      {"karte_id": "k-2", "art": None, "vor_s": None}]
    assert gesehen["params"]["select"] == "erstellt_am,vorgang,zeilen_id"          # kein vorher, kein nachher
    assert gesehen["params"]["or"] == '(nachher->>linked_idea_id.eq."b-1",vorher->>linked_idea_id.eq."b-1")'
    assert gesehen["umleiten"] is False and "Angebot" not in json.dumps(zeilen)

    class Zu:
        def get(self, *a, **k):
            return SimpleNamespace(status_code=401, json=lambda: {})

    with pytest.raises(RuntimeError):
        se.aenderungen_lesen("b-1", http=Zu())
    monkeypatch.setenv("SUPABASE_URL", "http://nutzer@rechner-a.example")
    with pytest.raises(RuntimeError):
        se.aenderungen_lesen("b-1", http=Http())


def test_kandidaten_aus_name_und_weiche(monkeypatch):
    from core import verstehen

    monkeypatch.setattr(verstehen, "genannter_space", lambda satz: "sales")
    aufrufe = []

    class Weiche:
        def bewerten(self, satz, reiter):
            aufrufe.append((satz, reiter))
            return {"ergebnis": "waehlt", "kandidaten": [
                {"bereich": "ideas", "faehigkeit": f"f{i}", "punkte": 0.9 - i / 10} for i in range(8)]}

    k = se.kandidaten_lesen(SATZ, "ideas", weiche=Weiche())
    assert aufrufe == [(SATZ, "ideas")] and len(k) == 1 + se.WEICHE_MAX
    assert k[0] == {"quelle": "name", "bereich": "sales"}
    assert k[1] == {"quelle": "weiche", "bereich": "ideas", "faehigkeit": "f0", "punkte": 0.9, "rang": 1}
    monkeypatch.setattr(verstehen, "genannter_space", lambda satz: None)
    assert se.kandidaten_lesen(SATZ, None, weiche=SimpleNamespace(bewerten=lambda s, r: {"kandidaten": []})) == []


def test_kandidaten_ohne_weiche_wenn_sie_aus_ist(monkeypatch):
    from core import verstehen
    from core import weiche as weiche_modul

    monkeypatch.setattr(verstehen, "genannter_space", lambda satz: None)
    monkeypatch.setenv("WEICHE_SCHATTEN", "0")
    monkeypatch.setattr(weiche_modul, "schatten", lambda: 1 / 0)       # wird nicht angefasst
    assert se.kandidaten_lesen(SATZ, "ideas") == []


def test_erinnerung_ohne_den_satz_von_damals(monkeypatch):
    from core import decision_recall, verstehen

    monkeypatch.setattr(verstehen, "faehigkeit_space", lambda f: "ideas" if f == "idea_create" else None)
    monkeypatch.setattr(decision_recall, "recall", lambda satz, kg, k=5: [
        {"intent": "Geheimer Satz", "rationale": "Firma A", "capability_chain": ["idea_create", "x"],
         "outcome": "success", "score": 0.71234567},
        {"intent": "Geheimer Satz", "capability_chain": [], "outcome": "failure", "score": None}])
    r = se.erinnerung_lesen(SATZ, object())
    assert r == [{"faehigkeit": "idea_create", "bereich": "ideas", "ausgang": "success", "naehe": 0.7123},
                 {"faehigkeit": None, "bereich": None, "ausgang": "failure", "naehe": None}]
    assert "Geheimer" not in json.dumps(r)


def test_quellen_nur_wo_sie_sinn_haben(monkeypatch):
    dg = _graph(monkeypatch)
    kg = SimpleNamespace(client=object())
    # ohne eingerichtetes Aenderungsprotokoll wird nicht nachgeschlagen, und es gibt keinen Hinweis
    monkeypatch.setattr(se, "_protokoll_zugang", lambda: None)
    assert "zuletzt_geaendert" not in se.quellen_bauen(ereignis(bubble={"id": "b-1"}), graph=dg, kg=kg)
    monkeypatch.setattr(se, "_protokoll_zugang", lambda: ("http://127.0.0.1:1", "erfundener-schluessel"))
    assert set(se.quellen_bauen(ereignis(bubble={"id": "b-1"}), graph=dg, kg=kg)) == set(se.QUELLEN)
    assert set(se.quellen_bauen(ereignis(), graph=dg, kg=None)) == {"verlauf", "offen", "kandidaten", "muster"}
    ohne = SatzEreignis.aus_body({"context": {"space": "ideas"}})                  # kein Satz, keine Sitzung
    assert set(se.quellen_bauen(ohne, graph=dg, kg=kg)) == {"offen"}
    assert se.quellen_bauen(None) == {}


# ── Im Satz-Weg ───────────────────────────────────────────────────────────

def _anfrage(body, state=None):
    import asyncio

    async def json_():
        return body

    return SimpleNamespace(json=json_, headers={}, state=SimpleNamespace(),
                           app=SimpleNamespace(state=state or SimpleNamespace())), asyncio


def test_ereignis_entsteht_vor_der_wahl_und_haengt_an_der_anfrage(monkeypatch):
    from web.routers import introspection as intro

    gesehen = {}

    def quellen_bauen(e, *, graph=None, kg=None, kontext=None, router=None):
        gesehen.update(graph=graph, kg=kg, sitzung=e.sitzung)
        assert kontext == {"space": "ideas", "sitzung": "s-1"} and router == "router"
        return {"offen": lambda: {"rueckfrage": "offen"}}

    monkeypatch.setattr(se, "quellen_bauen", quellen_bauen)
    anfrage, asyncio = _anfrage({"intent": SATZ, "context": {"space": "ideas", "sitzung": "s-1"}},
                                SimpleNamespace(decision_graph="graph", qdrant_kg="kg", capability_router="router"))
    asyncio.run(intro._ereignis_vor_der_wahl(anfrage))
    e = anfrage.state.satz_ereignis
    assert (e.satz, e.offen.rueckfrage) == (SATZ, "offen") and gesehen == {"graph": "graph", "kg": "kg", "sitzung": "s-1"}


def test_schalter_aus_laesst_das_ereignis_ohne_ergaenzung(monkeypatch):
    from web.routers import introspection as intro

    monkeypatch.setenv("SATZ_ERGAENZEN", "0")
    monkeypatch.setattr(se, "quellen_bauen", lambda *a, **k: 1 / 0)
    anfrage, asyncio = _anfrage({"intent": SATZ, "context": {"space": "ideas"}})
    asyncio.run(intro._ereignis_vor_der_wahl(anfrage))
    assert anfrage.state.satz_ereignis.satz == SATZ and anfrage.state.satz_ereignis.hinweise == []


def test_kaputter_body_haelt_den_satz_nicht_auf():
    from web.routers import introspection as intro

    async def kaputt():
        raise ValueError("x")

    import asyncio
    anfrage = SimpleNamespace(json=kaputt, headers={}, state=SimpleNamespace(), app=SimpleNamespace(state=SimpleNamespace()))
    asyncio.run(intro._ereignis_vor_der_wahl(anfrage))
    assert anfrage.state.satz_ereignis is None
