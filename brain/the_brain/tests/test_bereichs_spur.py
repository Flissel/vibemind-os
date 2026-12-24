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


# ── Spur aus der Auftragstabelle: am Ende gespeichert, laufend frisch ────────────────────
ZEILE = {"id": "a-1", "trace_id": "a0000001", "capability": "rowboat_chat", "agent": "rowboat-chat",
         "status": "fertig", "angelegt": "2026-12-01T12:00:00+00:00", "begonnen": "2026-12-01T12:00:05+00:00",
         "beendet": "2026-12-01T12:01:05+00:00", "ergebnis": "erfundenes Ergebnis", "fehler": None, "grund": None,
         "pruefung": None, "uebergabe": None}


def test_spur_aus_einer_auftragszeile():
    s = bs.aus_auftrag(ZEILE, bereich="rowboat")
    assert (s["auftrag_id"], s["stand"], s["agent"], s["bereich"], s["ergebnis"], s["schritte"], s["quelle"]) == (
        "a-1", "fertig", "rowboat-chat", "rowboat", "erfundenes Ergebnis", None, "auftragstabelle")
    assert s["beendet"] - s["begonnen"] == 60.0


def test_ohne_beginn_zaehlt_das_anlegen():
    s = bs.aus_auftrag({**ZEILE, "begonnen": None, "status": "offen", "beendet": None}, bereich="rowboat")
    assert s["begonnen"] == bs.sekunden(ZEILE["angelegt"]) and s["beendet"] is None


@pytest.mark.parametrize("status, feld", [("fehler", "fehler"), ("abgelehnt", "grund"), ("abgelaufen", "grund")])
def test_gescheiterte_auftraege_nennen_den_grund(status, feld):
    s = bs.aus_auftrag({**ZEILE, "status": status, "ergebnis": None, feld: "erfundener Grund"}, bereich="x")
    assert s["stand"] == "gescheitert" and s["ergebnis"] == "erfundener Grund"


def test_die_meldung_der_pruefung_ist_das_ergebnis_wenn_keines_da_ist():
    s = bs.aus_auftrag({**ZEILE, "ergebnis": None, "pruefung": {"meldung": "erfundene Meldung"}}, bereich="x")
    assert s["ergebnis"] == "erfundene Meldung"


def test_das_feld_pruefung_ist_kein_ort_fuer_schritte():
    """Ein nicht leeres ``pruefung`` heisst in der Tabelle ueberall "schon geprueft" (zu_pruefen,
    beendete_ohne_meldung). Legte ein Bereich dort Schritte ab, wuerde sein Auftrag nie geprueft."""
    s = bs.aus_auftrag({**ZEILE, "pruefung": {"schritte": [{"nr": 1, "art": "kontakt_suchen"}]}}, bereich="x")
    assert s["schritte"] is None


def test_uebergebene_schritte_werden_genommen():
    s = bs.aus_auftrag(ZEILE, bereich="x", schritte=[bs.schritt(1, "neu")], quelle="coding_dienst")
    assert [x["art"] for x in s["schritte"]] == ["neu"] and s["quelle"] == "coding_dienst"


@pytest.mark.parametrize("pruefung, stand", [
    ({"verified": False, "meldung": "erfundene Ablehnung"}, "gescheitert"),
    ({"verified": None, "rueckweg": "fehler", "meldung": "erfundene Ablehnung"}, "gescheitert"),
    ({"verified": None, "rueckweg": "abgebrochen", "meldung": "erfundene Ablehnung"}, "gescheitert"),
    ({"verified": True, "rueckweg": "geschrieben", "meldung": "erfundene Meldung"}, "fertig"),
    ({"verified": None, "reason": "kein Pruefer"}, "fertig"),
    (None, "fertig"),
])
def test_fertig_ist_nur_was_die_pruefung_nicht_abgelehnt_hat(pruefung, stand):
    s = bs.aus_auftrag({**ZEILE, "pruefung": pruefung}, bereich="x")
    assert s["stand"] == stand
    if stand == "gescheitert":
        assert s["ergebnis"] == "erfundene Ablehnung"      # der Grund geht dem Ergebnis des Agenten vor
    assert bs.stand_aus_auftrag("fehler", {"verified": True}) == "gescheitert"   # ein Fehler bleibt einer
    assert bs.stand_aus_auftrag("laeuft", {"verified": False}) == "laeuft"


def test_der_bereich_kommt_sonst_aus_der_faehigkeit():
    assert isinstance(bs.aus_auftrag(ZEILE)["bereich"], str)             # wirft nicht, auch ohne Verzeichnis
    assert bs.aus_auftrag({"id": "a-9"})["stand"] == "offen"


def test_frischer_stand_ueberschreibt_den_gespeicherten():
    alt = [bs.spur(auftrag_id="a-1", bereich="rowboat", agent="rowboat-chat", stand="offen", quelle="auftragstabelle")]
    (s,) = bs.frisch(alt, [ZEILE])
    assert s["stand"] == "fertig" and s["ergebnis"] == "erfundenes Ergebnis" and s["bereich"] == "rowboat"


def test_frisch_behaelt_gespeicherte_schritte_und_ergaenzt_unbekannte_auftraege():
    alt = [bs.spur(auftrag_id="a-1", bereich="coding", agent="x", stand="laeuft", quelle="coding_dienst",
                   begonnen=100.0, schritte=[bs.schritt(1, "plan_schreiben", ok=True)])]
    spuren = bs.frisch(alt, [{**ZEILE, "status": "laeuft"}, {**ZEILE, "id": "a-2", "status": "offen",
                                                             "angelegt": "2026-12-01T13:00:00+00:00",
                                                             "begonnen": None}])
    assert [s["auftrag_id"] for s in spuren] == ["a-1", "a-2"]
    assert len(spuren[0]["schritte"]) == 1 and spuren[0]["quelle"] == "coding_dienst"


def test_frisch_laesst_spuren_ohne_zeile_stehen_und_vertraegt_nichts():
    desktop = bs.spur(auftrag_id="dt-1", bereich="desktop", agent="desktop-schleife", stand="fertig",
                      quelle="desktop_aufgabenbuch", begonnen=50.0, schritte=[])
    assert [s["auftrag_id"] for s in bs.frisch([desktop], [ZEILE])] == ["dt-1", "a-1"]
    assert bs.frisch(None, []) == [] and bs.frisch(None, None) == [] and bs.frisch([desktop], "kaputt") == [desktop]


# Nachfasser: Spuren am Ende eines Auftrags
from core.nachfasser import Nachfasser  # noqa: E402


class Tabelle:
    """Attrappe der Auftragstabelle. Mit ``filtert`` gilt das Zeitfenster wie in der echten."""
    def __init__(self, zeilen=(), wirft=False, filtert=False):
        self.zeilen, self.wirft, self.filtert, self.seit = list(zeilen), wirft, filtert, []

    def zu_pruefen(self, limit=20): return []
    def beendete_ohne_meldung(self, limit=20): return []
    def abgelaufene_markieren(self, jetzt_iso=None): return 0

    def geaenderte_seit(self, seit_iso, limit=100):
        self.seit.append(seit_iso)
        if self.wirft:
            raise RuntimeError("erfundener Fehler")
        if not self.filtert:
            return list(self.zeilen)
        ab = bs.sekunden(seit_iso)
        return [z for z in self.zeilen
                if any((bs.sekunden(z.get(f)) or 0) >= ab for f in ("angelegt", "begonnen", "beendet"))]


T0 = bs.sekunden("2026-12-01T12:01:05+00:00")          # Ende von ZEILE


def _nachfasser(tabelle, graph, uhr=None):
    return Nachfasser(tabelle, validator=None, router=None,
                      plan_executor=SimpleNamespace(_decision_graph=graph), jetzt=uhr or time.time)


class Graph:
    """Attrappe des Graphen: scheitert die ersten ``fehler`` Male, merkt sich die Spuren."""
    def __init__(self, fehler=0, nur_spiegel=0):
        self.fehler, self.nur_spiegel, self.aufrufe, self.spuren, self.verbunden = fehler, nur_spiegel, 0, {}, 0

    def wieder_verbinden(self, jetzt=None):
        self.verbunden += 1
        if self.verbunden > self.nur_spiegel:        # nach so vielen Runden ist Neo4j wieder da
            self.nur_spiegel = 0
        return self.nur_spiegel <= 0

    def wartet_auf_neo4j(self):
        return self.nur_spiegel > 0

    def upsert_bereichs_spur(self, trace_id, spur, timeout_s=2.0, **k):
        self.aufrufe += 1
        if self.fehler > 0:
            self.fehler -= 1
            raise RuntimeError("erfundener Fehler")
        if self.nur_spiegel > 0:
            return False
        self.spuren[spur["auftrag_id"]] = spur
        return True


def test_nachfasser_schreibt_die_spur_am_ende(graph):
    z = _nachfasser(Tabelle([ZEILE]), graph).runde()
    (s,) = graph.bereichs_spuren("a0000001")
    assert s["stand"] == "fertig" and s["ergebnis"] == "erfundenes Ergebnis" and z["spuren"] == 1


def test_nachfasser_schreibt_dieselbe_zeile_nicht_in_jeder_runde(graph):
    n = _nachfasser(Tabelle([ZEILE]), graph)
    assert (n.runde()["spuren"], n.runde()["spuren"]) == (1, 0)
    assert graph.stats_counters["writes_spuren"] == 1


def test_nachfasser_sieht_jede_runde_eine_viertelstunde_zurueck(graph):
    uhr = {"t": 1796126400.0}
    t = Tabelle([])
    n = _nachfasser(t, graph, uhr=lambda: uhr["t"])
    n.runde()
    uhr["t"] += 30
    n.runde()
    erste, zweite = (bs.sekunden(x) for x in t.seit)
    assert erste == 1796126400.0 - 3600                       # beim Start eine Stunde zurueck
    assert zweite == 1796126430.0 - Nachfasser.SPUR_ZURUECK_S == 1796126430.0 - 900


def test_nachfasser_ohne_graph_ohne_leser_und_bei_fehlern_laeuft_weiter(graph):
    assert "spuren" in _nachfasser(Tabelle([ZEILE]), None).runde()
    alt = SimpleNamespace(zu_pruefen=lambda limit=20: [], beendete_ohne_meldung=lambda limit=20: [],
                          abgelaufene_markieren=lambda jetzt_iso=None: 0)
    assert _nachfasser(alt, graph).runde()["spuren"] == 0
    assert _nachfasser(Tabelle([ZEILE], wirft=True), graph).runde()["fehler"] == 1


def test_nachfasser_versucht_eine_gescheiterte_spur_in_der_naechsten_runde_wieder():
    g = Graph(fehler=1)
    n = _nachfasser(Tabelle([ZEILE]), g)
    erste, zweite = n.runde(), n.runde()
    assert (erste["spuren"], erste["fehler"], zweite["spuren"]) == (0, 1, 1)


def test_ein_langer_ausfall_des_graphen_verliert_keine_spur():
    """Das Fenster rueckt nicht vor, solange ein Schreiben offen ist (Befund aus dem Gegenlesen:
    vorher ging nach 60 s alles verloren, was in der Zeit endete)."""
    uhr = {"t": T0 + 60}
    g = Graph(fehler=3)
    tabelle = Tabelle([ZEILE], filtert=True)
    n = _nachfasser(tabelle, g, uhr=lambda: uhr["t"])
    for _ in range(3):
        assert n.runde()["spuren"] == 0
        uhr["t"] += 20 * 60                                   # drei Runden ueber eine Stunde
    assert n.runde()["spuren"] == 1 and "a-1" in g.spuren
    uhr["t"] += 60
    n.runde()
    assert bs.sekunden(tabelle.seit[-1]) == uhr["t"] - 900    # danach wieder das uebliche Fenster


def test_ein_ausfall_der_tabelle_haelt_das_fenster_auch():
    uhr = {"t": T0 + 60}
    g = Graph()
    tabelle = Tabelle([ZEILE], wirft=True, filtert=True)
    n = _nachfasser(tabelle, g, uhr=lambda: uhr["t"])
    n.runde()
    uhr["t"] += 40 * 60
    tabelle.wirft = False
    assert n.runde()["spuren"] == 1


def test_das_fenster_reicht_hoechstens_sechs_stunden_zurueck():
    uhr = {"t": T0 + 60}
    tabelle = Tabelle([ZEILE], filtert=True)
    n = _nachfasser(tabelle, Graph(fehler=99), uhr=lambda: uhr["t"])
    n.runde()
    uhr["t"] += 8 * 3600
    n.runde()
    assert bs.sekunden(tabelle.seit[-1]) == uhr["t"] - Nachfasser.SPUR_MAX_ZURUECK_S == uhr["t"] - 6 * 3600


def test_nach_dem_ersten_fehler_hoert_die_runde_auf_zu_schreiben():
    """Haengt Neo4j, darf nicht jede Zeile ihre eigene Zeitgrenze abwarten."""
    g = Graph(fehler=99)
    zeilen = [{**ZEILE, "id": f"a-{i}"} for i in range(5)]
    z = _nachfasser(Tabelle(zeilen), g).runde()
    assert g.aufrufe == 1 and z["fehler"] == 1 and z["spuren"] == 0


def test_nur_im_spiegel_gilt_nicht_als_geschrieben():
    """brain-loops ohne Verbindung: der Spiegel dort wird von niemandem gelesen."""
    g = Graph(nur_spiegel=1)
    n = _nachfasser(Tabelle([ZEILE]), g)
    erste = n.runde()
    assert (erste["spuren"], erste["spuren_offen"]) == (0, 1) and g.verbunden == 1
    assert n.runde()["spuren"] == 1 and g.verbunden == 2


def test_ein_graph_ohne_neo4j_schreibt_in_den_spiegel_und_das_zaehlt(graph):
    """Ist Neo4j ausgeschaltet, gibt es nur den Spiegel; dann ist er das Ziel."""
    assert graph.wartet_auf_neo4j() is False
    assert _nachfasser(Tabelle([ZEILE]), graph).runde()["spuren"] == 1


def test_wartet_auf_neo4j_nur_eingeschaltet_und_unverbunden(graph, monkeypatch):
    monkeypatch.setattr(dgmod, "ENABLED", True)
    assert graph.wartet_auf_neo4j() is True
    graph._connected = True
    assert graph.wartet_auf_neo4j() is False


def test_kommt_die_pruefung_spaeter_wird_die_spur_neu_geschrieben():
    g = Graph()
    tabelle = Tabelle([ZEILE])
    n = _nachfasser(tabelle, g)
    n.runde()
    assert g.spuren["a-1"]["stand"] == "fertig"
    tabelle.zeilen = [{**ZEILE, "pruefung": {"verified": False, "meldung": "erfundene Ablehnung"}}]
    assert n.runde()["spuren"] == 1
    assert (g.spuren["a-1"]["stand"], g.spuren["a-1"]["ergebnis"]) == ("gescheitert", "erfundene Ablehnung")
    assert n.runde()["spuren"] == 0


def test_folgeauftraege_desselben_satzes_stehen_schon_offen_im_graph(graph):
    """Teile eines White Papers legt der Nachfasser unter demselben Satz an, ohne Uebergabe.
    Ohne das zeigte Stufe 2 zwischen zwei Teilen "fertig"."""
    folge = {**ZEILE, "id": "a-2", "status": "offen", "angelegt": "2026-12-01T12:02:00+00:00",
             "begonnen": None, "beendet": None, "ergebnis": None}
    assert _nachfasser(Tabelle([ZEILE, folge]), graph).runde()["spuren"] == 2
    assert [s["stand"] for s in graph.bereichs_spuren("a0000001")] == ["fertig", "offen"]
    assert graph.satz_baum("a0000001") is None                # ohne Entscheidung kein Baum, aber:
    assert graph._stand_im_spiegel("a0000001") == "offen"


def test_zeile_ohne_satz_kennung_wird_uebersprungen(graph):
    assert _nachfasser(Tabelle([{**ZEILE, "trace_id": None}]), graph).runde()["spuren"] == 0


def test_die_tabelle_fragt_nach_allem_was_sich_geaendert_hat():
    from core.agent_auftraege import AuftragsTabelle

    tabelle = AuftragsTabelle.__new__(AuftragsTabelle)
    gefragt = []
    tabelle._req = lambda methode, **k: gefragt.append((methode, k)) or [ZEILE]
    assert tabelle.geaenderte_seit("2026-12-01T12:00:00Z") == [ZEILE]
    (methode, k), = gefragt
    params = k["params"]
    assert methode == "GET" and params["trace_id"] == "not.is.null"
    assert params["or"] == ("(angelegt.gte.2026-12-01T12:00:00Z,begonnen.gte.2026-12-01T12:00:00Z,"
                            "beendet.gte.2026-12-01T12:00:00Z)")
    assert params["limit"] == "100" and "auftrag" not in params["select"].split(",")
    assert not hasattr(tabelle, "beendete_seit")


def test_der_stand_eines_satzes_kommt_mit_den_juengsten_auftraegen():
    from core.agent_auftraege import AuftragsTabelle

    tabelle = AuftragsTabelle.__new__(AuftragsTabelle)
    gefragt = []
    tabelle._req = lambda methode, **k: gefragt.append(k["params"]) or []
    tabelle.zu_satz("a0000001")
    assert gefragt[0]["order"] == "angelegt.desc" and gefragt[0]["limit"] == "20"


# ── Schritte vom Desktop (Aufgabenbuch) ──────────────────────────────────────────────────
AUFGABE = {"id": "dt-1", "space": "desktop", "aufgabe": "erfundene Aufgabe", "zustand": "fertig", "trocken": False,
           "begonnen": 100.0, "beendet": 130.0, "ergebnis": "erfundenes Ergebnis", "blick": {"titel": "erfundener Titel"},
           "schritte": [{"nr": 1, "zeit": 101.0, "art": "fenster_holen", "angaben": {"titel": "erfundener Titel"},
                         "ok": True, "echt": True, "meldung": "erfundene Meldung mit Titel", "dauer_ms": 320},
                        {"nr": 2, "zeit": 104.0, "art": "klick", "angaben": {"x": 1, "y": 2}, "ok": False,
                         "echt": True, "meldung": "erfundene Meldung", "dauer_ms": 90}]}


def test_desktop_schritte_ohne_angaben_und_ohne_meldung():
    s = bs.aus_desktop(AUFGABE)
    assert (s["auftrag_id"], s["bereich"], s["agent"], s["quelle"], s["stand"]) == (
        "dt-1", "desktop", "desktop-schleife", "desktop_aufgabenbuch", "fertig")
    assert [(x["nr"], x["art"], x["ok"], x["dauer_ms"], x["meldung"]) for x in s["schritte"]] == [
        (1, "fenster_holen", True, 320, None), (2, "klick", False, 90, None)]
    assert (s["begonnen"], s["beendet"], s["ergebnis"]) == (100.0, 130.0, "erfundenes Ergebnis")
    text = json.dumps(s, ensure_ascii=False)
    assert "Titel" not in text and "erfundene Aufgabe" not in text and "angaben" not in text


def test_desktop_meldung_nur_mit_ausdruecklichem_schalter():
    assert bs.aus_desktop(AUFGABE, mit_meldung=True)["schritte"][1]["meldung"] == "erfundene Meldung"


@pytest.mark.parametrize("zustand, stand", [("laeuft", "laeuft"), ("fertig", "fertig"), ("fehlgeschlagen", "gescheitert"),
                                            ("abgebrochen", "gescheitert"), ("abgelaufen", "gescheitert"), (None, "offen")])
def test_desktop_zustand_wird_zum_stand(zustand, stand):
    assert bs.aus_desktop({**AUFGABE, "zustand": zustand})["stand"] == stand


def test_desktop_ohne_buch_meldet_keine_schritte():
    s = bs.aus_desktop({"id": "dt-2", "zustand": "fertig", "ergebnis": "erfundenes Ergebnis"})
    assert s["schritte"] is None and s["stand"] == "fertig"
    assert bs.aus_desktop(None)["auftrag_id"] == ""


def test_desktop_ende_schreibt_die_spur_mit_den_schritten_des_buchs(graph, tmp_path):
    pe = PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))
    pe.attach_decision_graph(graph)
    ende = pe._desktop_ende({"plan_id": "fenster-1-1", "trace_id": "a0000004"}, SimpleNamespace(capability="desktop_task"))
    ende({"task_id": "dt-1", "zustand": "fertig", "ergebnis": "erfundenes Ergebnis", "aufgabe": AUFGABE})
    assert frist.warten(2)
    (s,) = graph.bereichs_spuren("a0000004")
    assert s["auftrag_id"] == "dt-1" and [x["art"] for x in s["schritte"]] == ["fenster_holen", "klick"]
    # Vorgabe seit der Entscheidung des Betreibers vom 01.12.2026: die Meldungen werden gespeichert.
    assert [x["meldung"] for x in s["schritte"]] == ["erfundene Meldung mit Titel", "erfundene Meldung"]
    assert "angaben" not in json.dumps(s, ensure_ascii=False) and "erfundene Aufgabe" not in json.dumps(s, ensure_ascii=False)


def test_desktop_ende_mit_schalter_speichert_die_meldungen(graph, tmp_path, monkeypatch):
    monkeypatch.setenv("BEREICHS_SPUR_DESKTOP_MELDUNG", "1")
    pe = PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))
    pe.attach_decision_graph(graph)
    pe._desktop_ende({"plan_id": "fenster-1-1", "trace_id": "a0000004"}, SimpleNamespace(capability="x"))(
        {"task_id": "dt-1", "zustand": "fertig", "ergebnis": "e", "aufgabe": AUFGABE})
    assert frist.warten(2)
    assert graph.bereichs_spuren("a0000004")[0]["schritte"][1]["meldung"] == "erfundene Meldung"


@pytest.mark.parametrize("wert, an", [(None, True), ("", True), ("  ", True),
                                      ("1", True), ("true", True), ("ja", True), ("AN", True), ("on", True),
                                      ("0", False), ("FALSE", False), ("off", False), ("aus", False),
                                      ("no", False), ("nein", False), ("irgendwas", False)])
def test_der_schalter_fuer_desktop_meldungen(graph, tmp_path, monkeypatch, wert, an):
    """Ohne Einstellung werden die Meldungen gespeichert (Entscheidung des Betreibers, 01.12.2026).
    Gesetzt gilt nur ein klares Ja; "off", "aus", "no", "FALSE" und jeder Tippfehler schalten aus -
    die Meldungen koennen Fenstertitel tragen."""
    if wert is None:
        monkeypatch.delenv("BEREICHS_SPUR_DESKTOP_MELDUNG", raising=False)
    else:
        monkeypatch.setenv("BEREICHS_SPUR_DESKTOP_MELDUNG", wert)
    pe = PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))
    pe.attach_decision_graph(graph)
    pe._desktop_ende({"plan_id": "fenster-1-1", "trace_id": "a0000004"}, SimpleNamespace(capability="x"))(
        {"task_id": "dt-1", "zustand": "fertig", "ergebnis": "e", "aufgabe": AUFGABE})
    assert frist.warten(2)
    meldung = graph.bereichs_spuren("a0000004")[0]["schritte"][1]["meldung"]
    assert (meldung == "erfundene Meldung") is an and (meldung is None) is not an


def test_desktop_ende_ohne_buch_schreibt_stand_und_ergebnis(graph, tmp_path):
    pe = PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))
    pe.attach_decision_graph(graph)
    pe._desktop_ende({"plan_id": "fenster-1-1", "trace_id": "a0000005"}, SimpleNamespace(capability="x"))(
        {"task_id": "dt-3", "zustand": "abgebrochen", "grund": "not_aus", "ergebnis": "erfundenes Ergebnis"})
    assert frist.warten(2)
    (s,) = graph.bereichs_spuren("a0000005")
    assert (s["auftrag_id"], s["stand"], s["schritte"]) == ("dt-3", "gescheitert", None)


@pytest.mark.parametrize("ausfuehrer, agent", [
    ("zweiter", "desktop-zweiter"), ("schleife", "desktop-schleife"), (None, "desktop-schleife"),
    ("ganz neu", "desktop-schleife"), (["zweiter"], "desktop-schleife")])
def test_desktop_spur_nennt_den_der_fuhr(graph, tmp_path, ausfuehrer, agent):
    assert bs.aus_desktop(AUFGABE, ausfuehrer=ausfuehrer) == {**bs.aus_desktop(AUFGABE), "agent": agent}
    pe = PlanExecutor(kg=SimpleNamespace(client=object()), recorder=PlanRecorder(path=tmp_path / "plaene.jsonl"))
    pe.attach_decision_graph(graph)
    ende = pe._desktop_ende({"plan_id": "fenster-1-1", "trace_id": "a0000006"}, SimpleNamespace(capability="x"))
    ohne_buch = {"task_id": "dt-4", "zustand": "fehlgeschlagen", "ergebnis": "e", "ausfuehrer": ausfuehrer}
    ende({**ohne_buch, "task_id": "dt-1", "aufgabe": AUFGABE})
    ende(ohne_buch)
    assert frist.warten(2)
    assert {s["auftrag_id"]: s["agent"] for s in graph.bereichs_spuren("a0000006")} == {"dt-1": agent, "dt-4": agent}


# ── Stufen des Coding-Dienstes und Aenderungen der Ideen ─────────────────────────────────
STAND = {"auftrag": "c-20261201-0123abcd", "zustand": "fehlgeschlagen", "stufen": [
    {"stufe": "annahme", "zustand": "fertig", "dauer_s": 0.0, "fehler": None},
    {"stufe": "plan", "zustand": "fertig", "dauer_s": 41.0, "fehler": None},
    {"stufe": "bau", "zustand": "fertig", "dauer_s": 192.0, "fehler": None},
    {"stufe": "pruefung", "zustand": "fehlgeschlagen", "dauer_s": 66.0, "fehler": "erfundener Fehler in erfundene_datei.py"},
    {"stufe": "abschluss", "zustand": "wartet", "dauer_s": None, "fehler": None}]}
AUFGABEN = {"gesamt": 12, "fertig": 10, "laeuft": 0, "fehlgeschlagen": 1,
            "pakete": [{"name": "p", "aufgaben": [{"art": "datei", "zustand": "fertig",
                                                    "dateien": ["erfundene_datei.py"], "befehl": "erfundener befehl"}]}]}
CODING_ZEILE = {**ZEILE, "id": "a-7", "capability": "coding.auftrag", "agent": "brain-coder", "status": "fehler",
                "ergebnis": None, "fehler": "erfundener Fehler",
                "uebergabe": {"coding": {"satz": "erfundener Satz", "auftrag": "c-20261201-0123abcd"}}}


def test_coding_stufen_werden_schritte_und_die_aufgaben_eine_zeile():
    schritte = bs.coding_schritte(STAND, AUFGABEN)
    assert [(s["nr"], s["art"], s["ok"], s["dauer_ms"]) for s in schritte[:5]] == [
        (1, "annahme", True, 0), (2, "plan", True, 41000), (3, "bau", True, 192000),
        (4, "pruefung", False, 66000), (5, "abschluss", None, None)]
    assert (schritte[5]["art"], schritte[5]["meldung"]) == ("aufgaben", "10 von 12 Aufgaben fertig, 1 fehlgeschlagen")
    # Der Fehlertext einer Stufe kann Dateinamen tragen und kommt nicht mit; der Grund des
    # Scheiterns steht als Ergebnis am Auftrag.
    assert all(s["meldung"] is None for s in schritte[:5])
    text = json.dumps(schritte, ensure_ascii=False)
    assert "erfundene_datei" not in text and "erfundener befehl" not in text


@pytest.mark.parametrize("zustand, ok", [("fertig", True), ("fehlgeschlagen", False), ("abgebrochen", False),
                                         ("fehler", False), ("laeuft", None), ("wartet", None), ("ungeprueft", None)])
def test_coding_zustaende_des_dienstes(zustand, ok):
    (s,) = bs.coding_schritte({"stufen": [{"stufe": "bau", "zustand": zustand}]}, None)
    assert s["ok"] is ok


def test_coding_ohne_aufgaben_oder_ohne_stufen():
    assert len(bs.coding_schritte(STAND, None)) == 5
    assert bs.coding_schritte({"zustand": "fertig"}, None) == [] and bs.coding_schritte(None, None) is None


def test_nachfasser_holt_die_stufen_eines_coding_auftrags(graph, monkeypatch):
    from core import coding_auftrag as ca

    monkeypatch.setattr(ca, "stand_abfragen", lambda kennung: (200, STAND))
    monkeypatch.setattr(ca, "aufgaben_abfragen", lambda kennung: (200, AUFGABEN))
    _nachfasser(Tabelle([CODING_ZEILE]), graph).runde()
    (s,) = graph.bereichs_spuren("a0000001")
    assert s["quelle"] == "coding_dienst" and s["stand"] == "gescheitert" and len(s["schritte"]) == 6
    assert s["bereich"] == "coding"       # die Faehigkeit coding.auftrag steht nicht im Verzeichnis der Bereiche
    assert "erfundener Satz" not in json.dumps(s, ensure_ascii=False)


def test_ist_der_coding_dienst_nicht_erreichbar_bleiben_die_schritte_nicht_gemeldet(graph, monkeypatch):
    from core import coding_auftrag as ca

    def weg(kennung):
        raise ca.CodingFehler("erfundener Fehler")

    monkeypatch.setattr(ca, "stand_abfragen", weg)
    _nachfasser(Tabelle([CODING_ZEILE]), graph).runde()
    (s,) = graph.bereichs_spuren("a0000001")
    assert s["schritte"] is None and s["quelle"] == "auftragstabelle" and s["stand"] == "gescheitert"
    assert s["bereich"] == "coding"


def test_coding_aufgaben_abfragen_fragt_den_dienst_nach_dem_auftrag(monkeypatch):
    from core import coding_auftrag as ca

    gefragt = []
    monkeypatch.setattr(ca, "_anfrage", lambda methode, pfad, *a, **k: gefragt.append((methode, pfad)) or (200, {}))
    ca.aufgaben_abfragen("c-20261201-0123abcd")
    assert gefragt == [("GET", "/api/aufgaben?auftrag=c-20261201-0123abcd")]


AENDERUNGEN = [
    {"id": 1, "erstellt_am": "2026-12-01T12:00:00+00:00", "tabelle": "ideas", "vorgang": "insert",
     "zurueckgenommen_am": None, "vorher": None, "nachher": {"title": "erfundener Titel"}},
    {"id": 2, "erstellt_am": "2026-12-01T12:00:01+00:00", "tabelle": "edges", "vorgang": "insert",
     "zurueckgenommen_am": "2026-12-01T12:05:00+00:00"}]


def test_ideen_aenderungen_werden_schritte_ohne_inhalt():
    s = bs.aus_ideen("ideen_1700000000000", AENDERUNGEN)
    assert (s["auftrag_id"], s["bereich"], s["agent"], s["quelle"], s["stand"]) == (
        "ideen:ideen_1700000000000", "ideas", "ideen-werkzeuge", "ideen_aenderungen", "fertig")
    assert [(x["nr"], x["art"], x["ok"], x["meldung"]) for x in s["schritte"]] == [
        (1, "insert ideas", True, None), (2, "insert edges", True, "zurückgenommen")]
    assert s["begonnen"] == bs.sekunden("2026-12-01T12:00:00+00:00")
    assert "Titel" not in json.dumps(s, ensure_ascii=False)


def test_ohne_aenderungen_entsteht_keine_spur():
    assert bs.aus_ideen("ideen_1", []) is None and bs.aus_ideen("ideen_1", None) is None and bs.aus_ideen("", AENDERUNGEN) is None


def test_bei_vielen_ideen_aenderungen_stimmt_die_gesamtzahl():
    """Der Leser holte hoechstens 60 Zeilen; "die ersten 60 von N" konnte nie erscheinen."""
    import inspect

    from core import zurueck_vorsicht

    assert inspect.signature(zurueck_vorsicht.aenderungen_der_gruppe).parameters["limit"].default == 500
    viele = [{"id": i, "erstellt_am": "2026-12-01T12:00:00+00:00", "tabelle": "ideas", "vorgang": "insert"}
             for i in range(70)]
    s = bs.aus_ideen("ideen_1700000000000", viele)
    assert len(s["schritte"]) == 60 and s["schritte_gesamt"] == 70


# ── Herkunft und MiroFish-Schritte ───────────────────────────────────────────────────────

def test_herkunft_je_quelle():
    s = lambda q, schritte: bs.spur(auftrag_id="a-1", bereich="x", agent="y", stand="fertig", quelle=q, schritte=schritte)
    assert bs.herkunft(s("coding_dienst", [])) == "beobachtet"
    assert bs.herkunft(s("mirofish_dienst", [{"nr": 1, "art": "rolle 1"}])) == "beobachtet"
    assert bs.herkunft(s("desktop_aufgabenbuch", [])) == "aufgezeichnet"
    assert bs.herkunft(s("ideen_aenderungen", [])) == "aufgezeichnet"
    assert bs.herkunft(s("coding_dienst", None)) == "nicht_gemeldet"
    assert bs.herkunft(None) == "nicht_gemeldet"
    assert bs.herkunft_aus("coding_dienst", None) == "nicht_gemeldet"
    assert bs.herkunft_aus(None, True) == "aufgezeichnet"


def test_mirofish_rollen_wie_im_modul():
    from core import ideen_bewertung_mirofish as m
    assert bs.MIROFISH_ROLLEN == m.ROLLEN


@pytest.mark.parametrize("sicht, arten, oks", [
    ({"status": "pending"}, [], []),
    ({"status": "processing", "message": "Rolle 2 von 5 fertig"}, ["rolle 1", "rolle 2", "rolle 3"], [True, True, None]),
    ({"status": "completed"}, ["rolle 1", "rolle 2", "rolle 3", "rolle 4", "rolle 5"], [True] * 5),
    ({"status": "failed", "message": "Rolle 1 von 5"}, ["rolle 1", "rolle 2"], [True, False]),
    ({"status": "failed", "error": "erfundener Fehler"}, ["rolle 1"], [False]),
])
def test_mirofish_schritte(sicht, arten, oks):
    schritte = bs.mirofish_schritte(sicht)
    assert [s["art"] for s in schritte] == arten and [s["ok"] for s in schritte] == oks
    assert [s["nr"] for s in schritte] == list(range(1, len(arten) + 1))


def test_mirofish_aufrufe_als_letzter_schritt_nur_als_zahl():
    schritte = bs.mirofish_schritte({"status": "completed", "aufrufe": 7})
    assert schritte[-1] == bs.schritt(6, "aufrufe", meldung="7 Abo-Aufrufe")


def test_mirofish_text_landet_nie_in_der_spur():
    sicht = {"status": "processing", "message": "Rolle 9 von 5 GEHEIMER-INHALT", "error": "GEHEIMER-INHALT"}
    schritte = bs.mirofish_schritte(sicht)
    assert "GEHEIMER" not in repr(schritte)
    assert len([s for s in schritte if s["art"].startswith("rolle")]) <= bs.MIROFISH_ROLLEN


@pytest.mark.parametrize("sicht", [None, "x", {}, {"status": "unbekannt"}])
def test_mirofish_schritte_ohne_brauchbaren_stand(sicht):
    assert bs.mirofish_schritte(sicht) is None


def test_mirofish_processing_mit_unlesbarer_meldung_beginnt_bei_rolle_1():
    assert bs.mirofish_schritte({"status": "processing", "message": 5}) == [bs.schritt(1, "rolle 1")]


# ── MiroFish-Bewertung: Rollen als Schritte ──────────────────────────────────────────────

MIROFISH_ZEILE = {**ZEILE, "id": "a-8", "capability": "idea.bewerten", "agent": "mirofish-bewertung",
                  "status": "laeuft", "beendet": None, "ergebnis": None,
                  "uebergabe": {"mirofish_bewertung": {"task_id": "abcdef12"}}}


def _sicht_patchen(monkeypatch, antworten):
    """Gepatchtes ``sicht_lesen``: gibt nacheinander die ``antworten`` zurueck (der Rest wiederholt die letzte)."""
    from core import ideen_bewertung_mirofish as mfb

    aufrufe = []

    def lesen(zeile, *, stand=None):
        aufrufe.append(zeile.get("id"))
        return antworten[min(len(aufrufe) - 1, len(antworten) - 1)]

    monkeypatch.setattr(mfb, "sicht_lesen", lesen)
    return aufrufe


def test_mirofish_auftrag_bekommt_schritte_vom_dienst(graph, monkeypatch):
    _sicht_patchen(monkeypatch, [{"status": "processing", "message": "Rolle 2 von 5"}])
    _nachfasser(Tabelle([MIROFISH_ZEILE]), graph).runde()
    (s,) = graph.bereichs_spuren("a0000001")
    assert s["quelle"] == "mirofish_dienst" and s["stand"] == "laeuft" and len(s["schritte"]) == 3


def test_mirofish_fortschritt_wird_neu_geschrieben_obwohl_der_status_gleich_bleibt(graph, monkeypatch):
    aufrufe = _sicht_patchen(monkeypatch, [{"status": "processing", "message": "Rolle 1 von 5"},
                                           {"status": "processing", "message": "Rolle 2 von 5"}])
    n = _nachfasser(Tabelle([MIROFISH_ZEILE]), graph)
    assert (n.runde()["spuren"], n.runde()["spuren"]) == (1, 1)
    assert graph.stats_counters["writes_spuren"] == 2 and len(aufrufe) == 2


def test_gleicher_mirofish_stand_wird_nicht_doppelt_geschrieben(graph, monkeypatch):
    aufrufe = _sicht_patchen(monkeypatch, [{"status": "processing", "message": "Rolle 1 von 5"}])
    n = _nachfasser(Tabelle([MIROFISH_ZEILE]), graph)
    assert (n.runde()["spuren"], n.runde()["spuren"]) == (1, 0)
    assert graph.stats_counters["writes_spuren"] == 1 and len(aufrufe) == 2   # gelesen jede Runde, nicht geschrieben


def test_mirofish_nicht_erreichbar_gibt_spur_ohne_schritte(graph, monkeypatch):
    _sicht_patchen(monkeypatch, [None])
    _nachfasser(Tabelle([MIROFISH_ZEILE]), graph).runde()
    (s,) = graph.bereichs_spuren("a0000001")
    assert s["quelle"] == "auftragstabelle" and s["schritte"] is None


def test_beendeter_mirofish_auftrag_liest_den_stand_einmal(graph, monkeypatch):
    aufrufe = _sicht_patchen(monkeypatch, [{"status": "completed"}])
    n = _nachfasser(Tabelle([{**MIROFISH_ZEILE, "status": "fertig"}]), graph)
    n.runde()
    n.runde()
    (s,) = graph.bereichs_spuren("a0000001")
    assert s["quelle"] == "mirofish_dienst" and len(s["schritte"]) == 5 and len(aufrufe) == 1


def test_andere_auftraege_fragen_mirofish_nicht(graph, monkeypatch):
    aufrufe = _sicht_patchen(monkeypatch, [{"status": "processing"}])
    _nachfasser(Tabelle([{**MIROFISH_ZEILE, "capability": "rowboat_chat"}]), graph).runde()
    assert aufrufe == []


@pytest.mark.parametrize("wo", ["sicht_lesen", "aus_auftrag"])
def test_wirft_der_bau_einer_laufenden_mirofish_spur_laeuft_die_runde_weiter(graph, monkeypatch, wo):
    from core import ideen_bewertung_mirofish as mfb

    kaputt = {**MIROFISH_ZEILE, "id": "a-9", "trace_id": "a0000009"}
    heil = {**ZEILE, "id": "a-10", "trace_id": "a0000010"}
    if wo == "sicht_lesen":
        def lesen(zeile, *, stand=None):
            raise RuntimeError("erfundener Fehler")
        monkeypatch.setattr(mfb, "sicht_lesen", lesen)
        monkeypatch.setattr(bs, "aus_auftrag", lambda a, **k: (_ for _ in ()).throw(RuntimeError("erfunden"))
                            if a["id"] == "a-9" else bs.spur(auftrag_id=a["id"], bereich="x", agent="y",
                                                              stand="fertig", quelle="auftragstabelle"))
    else:
        monkeypatch.setattr(mfb, "sicht_lesen", lambda zeile, *, stand=None: None)
        orig = bs.aus_auftrag
        monkeypatch.setattr(bs, "aus_auftrag", lambda a, **k: (_ for _ in ()).throw(RuntimeError("erfunden"))
                            if a["id"] == "a-9" else orig(a, **k))
    z = _nachfasser(Tabelle([kaputt, heil]), graph).runde()         # wirft nicht
    assert z["fehler"] == 1 and z["spuren"] == 1
    assert graph.bereichs_spuren("a0000010") and not graph.bereichs_spuren("a0000009")
