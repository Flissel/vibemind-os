"""Die zwei Abfragen der Etagen-Ansicht (Entwurf 01.12.2026, Baustufe A).

    GET /api/decision_graph/etagen            je Satz eine Zeile, Zeitfenster bis sieben Tage
    GET /api/decision_graph/satz/{trace_id}   ein Satz mit Plan, Schritten und Werkzeugaufrufen

Gegen den Spiegel im Speicher, ohne Neo4j. Der Abfragetext fuer Neo4j ist nur gegen den echten
Graphen pruefbar; das steht in der Uebergabe. Alle Saetze und Namen sind erfunden.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import bereichs_spur as bs  # noqa: E402
from core import decision_graph as dgmod  # noqa: E402
from core import entscheidung_graph as eg  # noqa: E402
from web.routers import introspection as intro  # noqa: E402

ANSICHT = {"Sec-Fetch-Site": "same-origin"}
SCHLUESSEL = {
    "trace_id", "ts", "reiter", "laenge", "text", "weg", "stufe", "etage", "ausgang", "ok", "dauer_ms",
    "bereich", "bereich_quelle", "faehigkeit", "schritte", "stufen_etage", "stufen_station", "stufen_ms",
    "urteil", "soll_bereich", "wusste", "eingabe_art", "kontext_hinweise", "rueckmeldung",
    "rueckmeldung_laenge", "plan_id", "hop_anzahl", "hop_ms",
    # Baustufe B: Stand des Bereichs (festes Wort) aus der Bereichs-Spur
    "bereich_stand",
}


@pytest.fixture(autouse=True)
def _ohne_neo4j(monkeypatch):
    monkeypatch.delenv("DECISION_GRAPH_TEXT", raising=False)
    monkeypatch.delenv("DECISION_GRAPH_HOSTS", raising=False)
    monkeypatch.setattr(dgmod, "ENABLED", False)


def _eintrag(spur: str, ts: float, **mehr):
    e = eg.eintrag_bauen({"trace_id": spur, "final_text": "erfundene Antwort", "ok": True, "weg": "ideen"},
                         satz="erfundener Satz " + spur, reiter="ideas", laenge=24, dauer_ms=800)
    e["ts"] = ts
    e.update(mehr)
    return e


def _dg_mit(*eintraege) -> dgmod.DecisionGraph:
    dg = dgmod.DecisionGraph()
    for e in eintraege:
        dg.upsert_entscheidung(e)
    return dg


def _client(dg, host: str = "localhost:5000") -> TestClient:
    app = FastAPI()
    app.include_router(intro.router)
    app.state.decision_graph = dg
    return TestClient(app, base_url=f"http://{host}")


# ── Zeilen aus dem Graphen ───────────────────────────────────────────────────────────────

def test_zeilen_haben_genau_die_vereinbarten_schluessel():
    zeile = _dg_mit(_eintrag("a0000001", time.time())).etagen_zeilen(0.0)["zeilen"][0]
    assert set(zeile) == SCHLUESSEL


def test_zeile_traegt_etage_ausgang_bereich_ohne_vorsatz_und_rueckmeldung():
    zeile = _dg_mit(_eintrag("a0000001", time.time(), bereich="ideas")).etagen_zeilen(0.0)["zeilen"][0]
    assert zeile["trace_id"] == "a0000001" and zeile["bereich"] == "ideas"
    assert zeile["etage"] == eg.etage_aus(zeile["stufe"], zeile["weg"])
    assert zeile["ausgang"] == eg.ausgang_aus(zeile["weg"], zeile["ok"])
    assert (zeile["rueckmeldung"], zeile["rueckmeldung_laenge"]) == ("erfundene Antwort", 17)
    assert zeile["text"] == "erfundener Satz a0000001"


def test_fenster_und_reihenfolge():
    jetzt = time.time()
    dg = _dg_mit(_eintrag("a0000001", jetzt - 7200), _eintrag("a0000002", jetzt - 60),
                 _eintrag("a0000003", jetzt - 600))
    assert [z["trace_id"] for z in dg.etagen_zeilen(jetzt - 3600)["zeilen"]] == ["a0000002", "a0000003"]


def test_spiegel_nennt_keine_gesamtzahl():
    out = _dg_mit(_eintrag("a0000001", time.time())).etagen_zeilen(0.0)
    assert out["quelle"] == "spiegel" and out["gesamt"] is None


def test_limit_behaelt_die_neuesten():
    jetzt = time.time()
    dg = _dg_mit(*[_eintrag(f"a000001{i}", jetzt - i) for i in range(5)])
    assert [z["trace_id"] for z in dg.etagen_zeilen(0.0, limit=2)["zeilen"]] == ["a0000010", "a0000011"]


def test_schritte_eines_alten_satzes_kommen_als_summe():
    dg = _dg_mit(_eintrag("a0000001", time.time(), plan_id="plan_abcdef12"))
    dg.upsert_plan("plan_abcdef12", "erfundener Satz", ok=True, hop_count=2)
    dg.upsert_hop("plan_abcdef12", "s1", capability="kontakt_suchen", target="mcp:x", ok=True, elapsed_s=0.4)
    dg.upsert_hop("plan_abcdef12", "s2", capability="mail_entwurf", target="mcp:x", ok=True, elapsed_s=0.9)
    zeile = dg.etagen_zeilen(0.0)["zeilen"][0]
    assert (zeile["hop_anzahl"], zeile["hop_ms"]) == (2, 1300)


def test_ohne_plan_gibt_es_keine_schritt_summe():
    zeile = _dg_mit(_eintrag("a0000001", time.time())).etagen_zeilen(0.0)["zeilen"][0]
    assert (zeile["hop_anzahl"], zeile["hop_ms"]) == (0, None)


# ── Antwort der Route ────────────────────────────────────────────────────────────────────

def test_antwort_ohne_texterlaubnis_hat_weder_satz_noch_rueckmeldung():
    daten = _dg_mit(_eintrag("a0000001", time.time())).etagen_zeilen(0.0)
    out = intro.etagen_antwort(daten, darf_text=False, fenster_s=86400, verbunden=False)
    assert out["text_ausgeblendet"] is True
    assert "erfunden" not in json.dumps(out, ensure_ascii=False)
    assert out["zeilen"][0]["rueckmeldung_laenge"] == 17 and out["zeilen"][0]["laenge"] == 24
    assert set(out["zeilen"][0]) == SCHLUESSEL


def test_antwort_mit_texterlaubnis_zeigt_beides_und_zaehlt_ehrlich():
    zeilen = _dg_mit(_eintrag("a0000001", time.time())).etagen_zeilen(0.0)["zeilen"]
    out = intro.etagen_antwort({"quelle": "neo4j", "gesamt": 6120, "zeilen": zeilen},
                               darf_text=True, fenster_s=604800, verbunden=True)
    assert (out["gesamt"], out["geliefert"], out["connected"], out["quelle"]) == (6120, 1, True, "neo4j")
    assert out["text_ausgeblendet"] is False and out["fenster_s"] == 604800
    assert out["zeilen"][0]["text"].startswith("erfundener Satz")
    assert out["zeilen"][0]["rueckmeldung"] == "erfundene Antwort"


def test_kennung_mit_inhalt_wird_ausserhalb_undurchsichtig():
    daten = _dg_mit(_eintrag("Kunde Mustermann", time.time())).etagen_zeilen(0.0)
    out = intro.etagen_antwort(daten, darf_text=False, fenster_s=86400, verbunden=False)
    assert "Mustermann" not in json.dumps(out, ensure_ascii=False)


def test_antwort_vertraegt_kaputte_daten():
    out = intro.etagen_antwort(None, darf_text=True, fenster_s=3600, verbunden=False)
    assert out["zeilen"] == [] and out["geliefert"] == 0 and out["gesamt"] is None


def test_route_liefert_mit_ansicht_kopf_den_text():
    r = _client(_dg_mit(_eintrag("a0000001", time.time()))).get("/api/decision_graph/etagen", headers=ANSICHT)
    assert r.status_code == 200
    daten = r.json()
    assert daten["fenster_s"] == 86400 and daten["geliefert"] == 1 and daten["connected"] is False
    assert daten["zeilen"][0]["text"] == "erfundener Satz a0000001"


@pytest.mark.parametrize("anfrage, fenster", [
    ("seit_s=99999999&limit=999999", 604800), ("seit_s=1", 60), ("seit_s=3600", 3600), ("seit_s=unsinn", 86400),
])
def test_route_begrenzt_fenster_und_limit(anfrage, fenster):
    r = _client(_dg_mit(_eintrag("a0000001", time.time()))).get(f"/api/decision_graph/etagen?{anfrage}",
                                                                headers=ANSICHT)
    assert r.status_code == 200 and r.json()["fenster_s"] == fenster


def test_route_ohne_ansicht_kopf_blendet_text_aus():
    r = _client(_dg_mit(_eintrag("a0000001", time.time()))).get("/api/decision_graph/etagen")
    assert r.json()["text_ausgeblendet"] is True and "erfunden" not in r.text


def test_route_von_fremdem_host_blendet_text_aus():
    r = _client(_dg_mit(_eintrag("a0000001", time.time())), host="fremd.example:5000").get(
        "/api/decision_graph/etagen", headers=ANSICHT)
    assert "erfunden" not in r.text


def test_route_meldet_einen_fehler_ohne_inhalt(monkeypatch):
    def kaputt(*_a, **_k):
        raise RuntimeError("erfundener Satz im Fehlertext")

    monkeypatch.setattr(dgmod.DecisionGraph, "etagen_zeilen", kaputt)
    r = _client(_dg_mit(_eintrag("a0000001", time.time()))).get("/api/decision_graph/etagen", headers=ANSICHT)
    assert r.status_code == 503 and "erfunden" not in r.text


def test_route_ohne_graph():
    app = FastAPI()
    app.include_router(intro.router)
    r = TestClient(app, base_url="http://localhost:5000").get("/api/decision_graph/etagen", headers=ANSICHT)
    assert r.status_code == 200 and r.json()["zeilen"] == [] and r.json()["connected"] is False


def test_messlatte_zaehlt_saetze_mit_entscheidung():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    assert len(dg.entscheidungen_messlatte(0.0)["zeilen"]) == 1
    assert "(s:Satz)-[:ENTSCHIEDEN_DURCH]->(e:Entscheidung)" in _quelltext_messlatte()


def _quelltext_messlatte() -> str:
    import inspect

    return inspect.getsource(dgmod.DecisionGraph.entscheidungen_messlatte)


# ── Ein Satz mit seinem Baum ─────────────────────────────────────────────────────────────

def _dg_mit_plan() -> dgmod.DecisionGraph:
    dg = _dg_mit(_eintrag("a0000001", time.time(), plan_id="plan_abcdef12"))
    dg.upsert_plan("plan_abcdef12", "erfundener Satz", ok=False, hop_count=2)
    dg.upsert_hop("plan_abcdef12", "s2", capability="mail_entwurf", target="mcp:x", ok=False, elapsed_s=0.9)
    dg.upsert_hop("plan_abcdef12", "s1", capability="kontakt_suchen", target="mcp:x", ok=True, elapsed_s=0.4)
    dg.upsert_tool_calls("plan_abcdef12:s2", [
        {"seq": 0, "tool": "entwurf_schreiben", "elapsed_ms": 700, "incomplete": True,
         "approval_status": "requested", "risk_level": "heikel",
         "input": {"an": "erfundener Empfaenger"}, "result": {"text": "erfundener Entwurf"}}])
    return dg


def test_baum_eines_satzes_mit_plan_und_schritten_in_reihenfolge():
    baum = _dg_mit_plan().satz_baum("a0000001")
    assert set(baum) == {"zeile", "plan", "schritte", "bereichs_spur", "bereichs_spur_gesamt"}
    assert baum["zeile"]["trace_id"] == "a0000001" and set(baum["zeile"]) == SCHLUESSEL
    assert baum["plan"] == {"id": "plan_abcdef12", "ok": False, "hop_count": 2, "ts": baum["plan"]["ts"]}
    assert [(s["step_id"], s["capability"], s["ok"]) for s in baum["schritte"]] == [
        ("s1", "kontakt_suchen", True), ("s2", "mail_entwurf", False)]
    assert baum["schritte"][0]["elapsed_s"] == 0.4 and baum["schritte"][0]["werkzeuge"] == []
    assert baum["bereichs_spur"] is None


def test_werkzeuge_nur_mit_gespeicherten_kennzahlen_nie_mit_eingabe_oder_ergebnis():
    (werkzeug,) = _dg_mit_plan().satz_baum("a0000001")["schritte"][1]["werkzeuge"]
    assert set(werkzeug) == {"tool", "kind", "mcp_server", "elapsed_ms", "incomplete", "approval_status",
                             "risk_level"}
    assert (werkzeug["tool"], werkzeug["incomplete"], werkzeug["approval_status"], werkzeug["risk_level"]) == (
        "entwurf_schreiben", True, "requested", "heikel")
    assert "erfunden" not in json.dumps(werkzeug, ensure_ascii=False)


def test_baum_ohne_plan_hat_keine_schritte():
    baum = _dg_mit(_eintrag("a0000002", time.time())).satz_baum("a0000002")
    assert baum["plan"] is None and baum["schritte"] == []


def test_unbekannter_satz():
    assert dgmod.DecisionGraph().satz_baum("a0000009") is None


@pytest.mark.parametrize("kennung, status", [
    ("a0000001", 200), ("a0000009", 404), ("x" * 80, 400), ("Kunde%20Mustermann", 400), ("a..b0001", 400),
    # Ein Schraegstrich in der Kennung trifft gar keine Route: 404 vom Rahmenwerk, ohne Inhalt.
    ("..%2F..", 404),
])
def test_route_satz_status(kennung, status):
    r = _client(_dg_mit_plan()).get(f"/api/decision_graph/satz/{kennung}", headers=ANSICHT)
    assert r.status_code == status


def test_route_satz_mit_ansicht_kopf_zeigt_text_und_rueckmeldung():
    daten = _client(_dg_mit_plan()).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert daten["text_ausgeblendet"] is False
    assert daten["zeile"]["text"] == "erfundener Satz a0000001"
    assert daten["zeile"]["rueckmeldung"] == "erfundene Antwort"
    assert [s["capability"] for s in daten["schritte"]] == ["kontakt_suchen", "mail_entwurf"]


def test_route_satz_ohne_ansicht_kopf_hat_keinen_text():
    r = _client(_dg_mit_plan()).get("/api/decision_graph/satz/a0000001")
    assert r.status_code == 200 and r.json()["text_ausgeblendet"] is True
    assert "erfunden" not in r.text


def test_route_satz_meldet_einen_fehler_ohne_inhalt(monkeypatch):
    def kaputt(*_a, **_k):
        raise RuntimeError("erfundener Satz im Fehlertext")

    monkeypatch.setattr(dgmod.DecisionGraph, "satz_baum", kaputt)
    r = _client(_dg_mit_plan()).get("/api/decision_graph/satz/a0000001", headers=ANSICHT)
    assert r.status_code == 503 and "erfunden" not in r.text


def test_route_satz_ohne_graph():
    app = FastAPI()
    app.include_router(intro.router)
    r = TestClient(app, base_url="http://localhost:5000").get("/api/decision_graph/satz/a0000001", headers=ANSICHT)
    assert r.status_code == 404


# ── Nachbesserung nach dem Gegenlesen (01.12.2026): ausserhalb der Ansicht nur Erlaubtes ──

def test_bereich_reiter_und_soll_mit_inhalt_gehen_ausserhalb_nicht_hinaus():
    daten = _dg_mit(_eintrag("a0000001", time.time(), bereich="Erfundener Name GmbH",
                             reiter="Kunde Mustermann")).etagen_zeilen(0.0)
    daten["zeilen"][0]["soll_bereich"] = "Noch ein Name"
    out = intro.etagen_antwort(daten, darf_text=False, fenster_s=86400, verbunden=False)
    zeile = out["zeilen"][0]
    assert (zeile["bereich"], zeile["reiter"], zeile["soll_bereich"]) == (None, None, "")
    assert "Name" not in json.dumps(out, ensure_ascii=False) and "Mustermann" not in json.dumps(out, ensure_ascii=False)
    assert set(zeile) == SCHLUESSEL


def test_kennungen_in_der_ueblichen_form_bleiben_ausserhalb_erhalten():
    daten = _dg_mit(_eintrag("a0000001", time.time(), bereich="ideas")).etagen_zeilen(0.0)
    zeile = intro.etagen_antwort(daten, darf_text=False, fenster_s=86400, verbunden=False)["zeilen"][0]
    assert (zeile["bereich"], zeile["reiter"]) == ("ideas", "ideas")


def test_unbekannte_felder_einer_zeile_gehen_ausserhalb_nicht_hinaus():
    daten = _dg_mit(_eintrag("a0000001", time.time())).etagen_zeilen(0.0)
    daten["zeilen"][0]["spaeter_dazugekommen"] = "erfundener Inhalt"
    zeile = intro.etagen_antwort(daten, darf_text=False, fenster_s=86400, verbunden=False)["zeilen"][0]
    assert set(zeile) == SCHLUESSEL


def test_schritt_kennungen_werden_ausserhalb_immer_ersetzt():
    dg = _dg_mit(_eintrag("a0000001", time.time(), plan_id="plan_abcdef12"))
    dg.upsert_plan("plan_abcdef12", "erfundener Satz", ok=True, hop_count=2)
    dg.upsert_hop("plan_abcdef12", "mail_an_mustermann", capability="mail_entwurf", target="mcp:x", ok=True, elapsed_s=0.4)
    dg.upsert_hop("plan_abcdef12", "s2", capability="kontakt_suchen", target="mcp:x", ok=True, elapsed_s=0.2)
    out = intro.satz_antwort(dg.satz_baum("a0000001"), darf_text=False)
    assert sorted(s["step_id"] for s in out["schritte"]) == ["s1", "s2"]
    assert "mustermann" not in json.dumps(out, ensure_ascii=False)


def test_baum_ausserhalb_hat_nur_bekannte_schluessel_und_keine_bereichs_spur():
    baum = _dg_mit_plan().satz_baum("a0000001")
    baum["bereichs_spur"] = {"schritte": [{"meldung": "erfundene Meldung des Agenten"}]}
    baum["spaeter_dazugekommen"] = "erfundener Inhalt"
    out = intro.satz_antwort(baum, darf_text=False)
    assert set(out) == {"zeile", "plan", "schritte", "bereichs_spur", "spur_hinweis", "text_ausgeblendet"}
    assert out["bereichs_spur"] is None and "erfunden" not in json.dumps(out, ensure_ascii=False)
    assert set(out["schritte"][0]) == {"step_id", "capability", "target", "ok", "elapsed_s", "werkzeuge"}
    assert set(out["schritte"][1]["werkzeuge"][0]) == {"tool", "kind", "mcp_server", "elapsed_ms", "incomplete",
                                                       "approval_status", "risk_level"}


def test_baum_in_der_ansicht_bleibt_vollstaendig():
    baum = _dg_mit_plan().satz_baum("a0000001")
    baum["bereichs_spur"] = {"stand": "fertig"}
    out = intro.satz_antwort(baum, darf_text=True)
    assert out["bereichs_spur"] == {"stand": "fertig"} and out["schritte"][0]["step_id"] == "s1"


def test_kennung_mit_zeilenende_ist_keine_gueltige_form():
    assert intro._SPUR_FORM.fullmatch("a0000001\n") is None


# ── Baustufe B: die Bereichs-Spur unter der Entscheidung ─────────────────────────────────

def _spur(auftrag_id="a-1", stand="fertig", begonnen=100.0):
    return bs.spur(auftrag_id=auftrag_id, bereich="coding", agent="coding-agent", stand=stand,
                   quelle="coding_dienst", begonnen=begonnen, beendet=begonnen + 60, ergebnis="erfundenes Ergebnis",
                   schritte=[bs.schritt(1, "plan_schreiben", ok=True, dauer_ms=41000),
                             bs.schritt(2, "tests_laufen", ok=False, dauer_ms=66000, meldung="erfundene Meldung")])


def test_spur_haengt_am_satz_und_kommt_im_baum_zurueck():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    assert dg.upsert_bereichs_spur("a0000001", _spur()) is False          # nicht verbunden: nur Spiegel
    (spur,) = dg.satz_baum("a0000001")["bereichs_spur"]
    assert spur["stand"] == "fertig" and spur["agent"] == "coding-agent"
    assert [s["art"] for s in spur["schritte"]] == ["plan_schreiben", "tests_laufen"]
    assert spur["schritte"][1]["meldung"] == "erfundene Meldung"
    assert set(spur) == {"auftrag_id", "bereich", "agent", "stand", "quelle", "begonnen", "beendet", "ergebnis",
                         "ergebnis_laenge", "schritte", "schritte_gesamt", "herkunft"}


def test_ohne_spur_bleibt_der_platz_leer():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    assert dg.satz_baum("a0000001")["bereichs_spur"] is None and dg.bereichs_spuren("a0000001") is None


def test_erneutes_schreiben_ersetzt_stand_und_schritte():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", _spur(stand="laeuft"))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="coding", agent="coding-agent",
                                                stand="gescheitert", quelle="coding_dienst", schritte=[]))
    (spur,) = dg.bereichs_spuren("a0000001")
    assert spur["stand"] == "gescheitert" and spur["schritte"] == []


def test_nicht_gemeldete_schritte_bleiben_nicht_gemeldet():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="rowboat", agent="rowboat-chat",
                                                stand="offen", quelle="auftragstabelle"))
    (spur,) = dg.bereichs_spuren("a0000001")
    assert spur["schritte"] is None and spur["schritte_gesamt"] is None


def test_spaeter_nicht_gemeldet_loescht_gemeldete_schritte_nicht():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="ideas", agent="mirofish",
        stand="laeuft", quelle="mirofish_dienst", schritte=[{"nr": 1, "art": "rolle 1", "ok": True}]))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="ideas", agent="mirofish",
        stand="fertig", quelle="auftragstabelle", schritte=None))
    (spur,) = dg.bereichs_spuren("a0000001")
    assert spur["stand"] == "fertig" and [s["art"] for s in spur["schritte"]] == ["rolle 1"]
    assert spur["quelle"] == "mirofish_dienst" and spur["herkunft"] == "beobachtet"


def test_neue_schritte_ersetzen_alte():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    for art in ("alt", "neu"):
        dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="coding", agent="coding-agent",
            stand="laeuft", quelle="coding_dienst", schritte=[{"nr": 1, "art": art, "ok": True}]))
    (spur,) = dg.bereichs_spuren("a0000001")
    assert [s["art"] for s in spur["schritte"]] == ["neu"]


def test_gelesene_spur_traegt_die_herkunft():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", _spur("a-1", begonnen=100.0))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-2", bereich="rowboat", agent="rowboat-chat",
                                                stand="offen", quelle="auftragstabelle", begonnen=200.0))
    a1, a2 = dg.bereichs_spuren("a0000001")
    assert a1["herkunft"] == "beobachtet" and a2["herkunft"] == "nicht_gemeldet"
    assert [s["herkunft"] for s in dg.satz_baum("a0000001")["bereichs_spur"]] == ["beobachtet", "nicht_gemeldet"]


def test_cypher_ersetzt_schritte_nur_wenn_gemeldet():
    c = dgmod.DecisionGraph._SPUR_SCHREIBEN_CYPHER
    assert "$gemeldet" in c and "coalesce(a.schritte_gemeldet" in c
    assert "WHERE schreiben AND $gemeldet" in c and "WHEN schreiben AND $gemeldet THEN $schritte" in c


def test_zwei_auftraege_an_einem_satz_in_der_reihenfolge_des_beginns():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", _spur("a-2", begonnen=300.0))
    dg.upsert_bereichs_spur("a0000001", _spur("a-1", begonnen=100.0))
    assert [s["auftrag_id"] for s in dg.bereichs_spuren("a0000001")] == ["a-1", "a-2"]


def test_hoechstens_acht_spuren_je_satz():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    for i in range(12):
        dg.upsert_bereichs_spur("a0000001", _spur(f"a-{i}", begonnen=100.0 + i))
    assert len(dg.bereichs_spuren("a0000001")) == 8


def test_die_zeile_traegt_den_stand_der_zuletzt_begonnenen_spur():
    dg = _dg_mit(_eintrag("a0000001", time.time()), _eintrag("a0000002", time.time() - 5))
    dg.upsert_bereichs_spur("a0000001", _spur("a-1", stand="fertig", begonnen=100.0))
    dg.upsert_bereichs_spur("a0000001", _spur("a-2", stand="laeuft", begonnen=300.0))
    zeilen = {z["trace_id"]: z for z in dg.etagen_zeilen(0.0)["zeilen"]}
    assert zeilen["a0000001"]["bereich_stand"] == "laeuft" and zeilen["a0000002"]["bereich_stand"] == ""
    assert dg.satz_baum("a0000001")["zeile"]["bereich_stand"] == "laeuft"


def test_ausserhalb_der_ansicht_geht_nur_der_stand_hinaus():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", _spur())
    zeile = intro.etagen_antwort(dg.etagen_zeilen(0.0), darf_text=False, fenster_s=86400, verbunden=False)["zeilen"][0]
    assert zeile["bereich_stand"] == "fertig"
    out = intro.satz_antwort(dg.satz_baum("a0000001"), darf_text=False)
    assert out["bereichs_spur"] is None and "erfunden" not in json.dumps(out, ensure_ascii=False)
    assert out["zeile"]["bereich_stand"] == "fertig"


def test_spur_ohne_satz_und_kaputte_spur_schaden_nicht():
    dg = dgmod.DecisionGraph()
    assert dg.upsert_bereichs_spur("", _spur()) is False
    assert dg.upsert_bereichs_spur("a0000001", None) is False
    assert dg.upsert_bereichs_spur("a0000001", {"auftrag_id": ""}) is False
    assert dg.bereichs_spuren("a0000009") is None


def test_der_spiegel_haelt_hoechstens_200_saetze():
    dg = dgmod.DecisionGraph()
    for i in range(205):
        dg.upsert_bereichs_spur(f"a{1000000 + i}", _spur())
    assert len(dg._mem_spuren) == 200 and dg.bereichs_spuren("a1000000") is None
    assert dg.bereichs_spuren("a1000204") is not None


def test_die_abfragetexte_der_spur_sind_da_und_lesen_keine_werkzeug_inhalte():
    schreiben, lesen = dgmod.DecisionGraph._SPUR_SCHREIBEN_CYPHER, dgmod.DecisionGraph._SPUR_LESEN_CYPHER
    assert "UEBERGIBT" in schreiben and "HAT_SCHRITT" in schreiben and "bereich_stand" in schreiben
    assert "UEBERGIBT" in lesen and "LIMIT 8" in lesen
    assert "input_json" not in schreiben + lesen and "result_json" not in schreiben + lesen
    assert "bereich_stand" in dgmod.DecisionGraph._ETAGEN_CYPHER and "bereich_stand" in dgmod.DecisionGraph._SATZ_CYPHER


# ── Baustufe B: laufende Staende frisch aus der Auftragstabelle ──────────────────────────

class _Tabelle:
    def __init__(self, zeilen=(), haengt=False):
        self.zeilen, self.haengt, self.aufrufe = list(zeilen), haengt, 0

    def zu_satz(self, trace_id, limit=8):
        self.aufrufe += 1
        if self.haengt:
            time.sleep(5)
        return [z for z in self.zeilen if z.get("trace_id") == trace_id]


_AUFTRAG = {"id": "a-1", "trace_id": "a0000001", "capability": "rowboat_chat", "agent": "rowboat-chat",
            "status": "fertig", "angelegt": "2026-12-01T12:00:00+00:00", "begonnen": "2026-12-01T12:00:05+00:00",
            "beendet": "2026-12-01T12:01:05+00:00", "ergebnis": "erfundenes Ergebnis"}


def _offener_satz():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="rowboat", agent="rowboat-chat",
                                                stand="offen", quelle="auftragstabelle", begonnen=100.0))
    return dg


def _mit_tabelle(monkeypatch, tabelle):
    from core import agent_auftraege

    monkeypatch.setattr(agent_auftraege, "tabelle_aus_umgebung", lambda: tabelle)
    return tabelle


def test_satz_route_holt_einen_laufenden_stand_frisch(monkeypatch):
    _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG]))
    daten = _client(_offener_satz()).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert daten["bereichs_spur"][0]["stand"] == "fertig" and daten["spur_hinweis"] == ""
    assert daten["bereichs_spur"][0]["ergebnis"] == "erfundenes Ergebnis"
    assert daten["zeile"]["bereich_stand"] == "fertig"


def test_satz_route_speichert_den_frischen_stand_nicht(monkeypatch):
    _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG]))
    dg = _offener_satz()
    _client(dg).get("/api/decision_graph/satz/a0000001", headers=ANSICHT)
    assert dg.bereichs_spuren("a0000001")[0]["stand"] == "offen"


def test_satz_route_ohne_erreichbare_tabelle_sagt_es(monkeypatch):
    monkeypatch.setattr(intro, "_SPUR_FRISCH_ZEIT_S", 0.2)
    _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG], haengt=True))
    r = _client(_offener_satz()).get("/api/decision_graph/satz/a0000001", headers=ANSICHT)
    assert r.status_code == 200 and r.json()["spur_hinweis"] == "Stand nicht frisch abrufbar"
    assert r.json()["bereichs_spur"][0]["stand"] == "offen"


def test_satz_route_ohne_eingerichtete_tabelle_sagt_es(monkeypatch):
    from core import agent_auftraege

    def fehlt():
        raise RuntimeError("erfundener Fehler")

    monkeypatch.setattr(agent_auftraege, "tabelle_aus_umgebung", fehlt)
    daten = _client(_offener_satz()).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert daten["spur_hinweis"] == "Stand nicht frisch abrufbar" and "erfunden" not in daten["spur_hinweis"]


def test_satz_route_fragt_die_tabelle_nicht_fuer_spuren_die_nicht_aus_ihr_kommen(monkeypatch):
    tabelle = _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG]))
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="dt-1", bereich="desktop", agent="desktop-schleife",
                                                stand="fertig", quelle="desktop_aufgabenbuch", schritte=[]))
    daten = _client(dg).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert tabelle.aufrufe == 0 and daten["spur_hinweis"] == ""


def test_satz_route_findet_folgeauftraege_auch_wenn_der_erste_fertig_ist(monkeypatch):
    """Teile eines White Papers laufen unter demselben Satz weiter, wenn der erste Auftrag fertig ist."""
    folge = {**_AUFTRAG, "id": "a-2", "status": "laeuft", "angelegt": "2026-12-01T12:02:00+00:00",
             "begonnen": "2026-12-01T12:02:05+00:00", "beendet": None, "ergebnis": None}
    tabelle = _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG, folge]))
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", bs.aus_auftrag(_AUFTRAG, bereich="rowboat"))     # gespeichert: fertig
    daten = _client(dg).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert tabelle.aufrufe == 1
    assert [(s["auftrag_id"], s["stand"]) for s in daten["bereichs_spur"]] == [("a-1", "fertig"), ("a-2", "laeuft")]
    assert daten["zeile"]["bereich_stand"] == "laeuft" and daten["bereichs_spur_gesamt"] == 2


def test_bei_mehr_als_acht_auftraegen_zeigt_die_route_die_juengsten_und_sagt_wie_viele(monkeypatch):
    zeilen = [{**_AUFTRAG, "id": f"a-{i:02d}", "begonnen": f"2026-12-01T12:{i:02d}:05+00:00",
               "beendet": f"2026-12-01T12:{i:02d}:45+00:00"} for i in range(10)]
    _mit_tabelle(monkeypatch, _Tabelle(zeilen))
    dg = _dg_mit(_eintrag("a0000001", time.time(), weg="angenommen", ok=None))
    daten = _client(dg).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert [s["auftrag_id"] for s in daten["bereichs_spur"]] == [f"a-{i:02d}" for i in range(2, 10)]
    assert daten["spur_hinweis"] == "Nur die jüngsten 8 von 10 Aufträgen" and daten["bereichs_spur_gesamt"] == 10


def test_die_gesamtzahl_aus_dem_graph_reicht_fuer_den_hinweis(monkeypatch):
    _mit_tabelle(monkeypatch, _Tabelle([]))
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    for i in range(12):
        dg.upsert_bereichs_spur("a0000001", _spur(f"a-{i}", begonnen=100.0 + i))
    daten = _client(dg).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert len(daten["bereichs_spur"]) == 8 and daten["spur_hinweis"] == "Nur die jüngsten 8 von 12 Aufträgen"


def test_ausserhalb_der_ansicht_geht_auch_die_zahl_der_auftraege_nicht_hinaus(monkeypatch):
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    for i in range(12):
        dg.upsert_bereichs_spur("a0000001", _spur(f"a-{i}", begonnen=100.0 + i))
    daten = _client(dg).get("/api/decision_graph/satz/a0000001").json()
    assert "bereichs_spur_gesamt" not in daten and daten["spur_hinweis"] == "" and daten["bereichs_spur"] is None


def test_angenommener_satz_ohne_spur_wird_in_der_tabelle_gesucht(monkeypatch):
    tabelle = _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG]))
    dg = _dg_mit(_eintrag("a0000001", time.time(), weg="angenommen", ok=None))
    daten = _client(dg).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert tabelle.aufrufe == 1 and daten["bereichs_spur"][0]["auftrag_id"] == "a-1"


def test_satz_route_liest_die_tabelle_ausserhalb_der_ansicht_nicht(monkeypatch):
    tabelle = _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG]))
    daten = _client(_offener_satz()).get("/api/decision_graph/satz/a0000001").json()
    assert tabelle.aufrufe == 0 and daten["bereichs_spur"] is None and daten["spur_hinweis"] == ""


# ── Baustufe B: Aenderungen der Ideen an der Datenbank, beim Oeffnen gelesen ─────────────

def _ideen_satz():
    return _dg_mit(_eintrag("a0000001", time.time(), plan_id="ideen_1700000000000", bereich="ideas"))


_AENDERUNGEN = [{"id": 1, "erstellt_am": "2026-12-01T12:00:00+00:00", "tabelle": "ideas", "vorgang": "insert",
                 "zurueckgenommen_am": None}]


def test_satz_route_zeigt_die_aenderungen_der_ideen(monkeypatch):
    from core import zurueck_vorsicht

    gefragt = []
    monkeypatch.setattr(zurueck_vorsicht, "aenderungen_der_gruppe", lambda g, limit=60: gefragt.append(g) or _AENDERUNGEN)
    daten = _client(_ideen_satz()).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert [s["quelle"] for s in daten["bereichs_spur"]] == ["ideen_aenderungen"]
    assert daten["bereichs_spur"][0]["schritte"][0]["art"] == "insert ideas" and daten["spur_hinweis"] == ""
    assert gefragt == ["ideen_1700000000000"]


def test_satz_ohne_aenderungen_bekommt_keine_leere_spur(monkeypatch):
    from core import zurueck_vorsicht

    monkeypatch.setattr(zurueck_vorsicht, "aenderungen_der_gruppe", lambda g, limit=60: [])
    daten = _client(_ideen_satz()).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert daten["bereichs_spur"] is None and daten["spur_hinweis"] == ""


def test_nicht_lesbares_aenderungsprotokoll_wird_gesagt(monkeypatch):
    from core import zurueck_vorsicht

    monkeypatch.setattr(zurueck_vorsicht, "aenderungen_der_gruppe", lambda g, limit=60: None)
    daten = _client(_ideen_satz()).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert daten["bereichs_spur"] is None and daten["spur_hinweis"] == "Änderungen der Ideen nicht abrufbar"


def test_saetze_anderer_bereiche_fragen_das_aenderungsprotokoll_nicht(monkeypatch):
    from core import zurueck_vorsicht

    gefragt = []
    monkeypatch.setattr(zurueck_vorsicht, "aenderungen_der_gruppe", lambda g, limit=60: gefragt.append(g) or [])
    dg = _dg_mit(_eintrag("a0000001", time.time(), plan_id="sales_1700000000000", bereich="sales"))
    _client(dg).get("/api/decision_graph/satz/a0000001", headers=ANSICHT)
    _client(_ideen_satz()).get("/api/decision_graph/satz/a0000001")          # ausserhalb der Ansicht
    assert gefragt == []


# ── Baustufe B, Nachbesserung nach dem Gegenlesen ────────────────────────────────────────

class _Ergebnis:
    def single(self):
        return {"n": 0}

    def consume(self):
        return None

    def data(self):
        return []


class _Sitzung:
    def __init__(self, texte):
        self.texte = texte

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def run(self, abfrage, **werte):
        self.texte.append((getattr(abfrage, "text", abfrage), werte))
        return _Ergebnis()


class _Treiber:
    """Attrappe des Neo4j-Treibers: merkt sich Abfragetext und Werte, liefert nichts."""
    def __init__(self):
        self.texte = []

    def session(self):
        return _Sitzung(self.texte)


def _verbunden() -> tuple:
    dg = dgmod.DecisionGraph()
    treiber = _Treiber()
    dg._driver, dg._connected = treiber, True
    return dg, treiber


def test_aufraeumen_nimmt_auftraege_und_ihre_schritte_mit():
    """Ergebnis und Meldungen tragen Wortlaut; sie duerfen die Entscheidung nicht ueberleben."""
    dg, treiber = _verbunden()
    dg.prune(older_than_s=3600)
    texte = [t for t, _w in treiber.texte]
    alte = [t for t in texte if "(a:Auftrag)" in t and "a.ts < $cutoff" in t]
    assert alte and all("Agentenschritt" in t and "DELETE" in t for t in alte)
    verwaist = [t for t in texte if "(a:Auftrag)" in t and "NOT (:Entscheidung)-[:UEBERGIBT]->(a)" in t]
    assert verwaist and all("Agentenschritt" in t and "DELETE" in t for t in verwaist)
    assert any("(s:Agentenschritt)" in t and "NOT (:Auftrag)-[:HAT_SCHRITT]->(s)" in t for t in texte)
    # Erst die Entscheidungen, dann die verwaisten Auftraege: sonst bleiben sie eine Runde laenger.
    assert texte.index(verwaist[0]) > max(i for i, t in enumerate(texte) if "(n:Entscheidung)" in t)


def test_uebergabe_ueberschreibt_keine_vorhandene_spur():
    """Die Uebergabe laeuft im Hintergrund und kann nach dem Ende ankommen."""
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", _spur(stand="fertig"))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="coding", agent="coding-agent",
                                                stand="offen", quelle="auftragstabelle"), nur_neu=True)
    (spur,) = dg.bereichs_spuren("a0000001")
    assert spur["stand"] == "fertig" and len(spur["schritte"]) == 2
    assert "$nur_neu" in dgmod.DecisionGraph._SPUR_SCHREIBEN_CYPHER


def test_uebergabe_legt_eine_neue_spur_an():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="coding", agent="coding-agent",
                                                stand="offen", quelle="auftragstabelle"), nur_neu=True)
    assert dg.bereichs_spuren("a0000001")[0]["stand"] == "offen"


def test_leerer_bereich_und_agent_ueberschreiben_keinen_bekannten():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", _spur(stand="laeuft"))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="", agent="", stand="fertig",
                                                quelle="coding_dienst"))
    (spur,) = dg.bereichs_spuren("a0000001")
    assert spur["stand"] == "fertig" and spur["bereich"] == "coding" and spur["agent"] == "coding-agent"
    schreiben = dgmod.DecisionGraph._SPUR_SCHREIBEN_CYPHER
    assert "CASE WHEN $bereich = ''" in schreiben and "CASE WHEN $agent = ''" in schreiben


def test_bei_mehr_als_acht_spuren_die_neuesten_und_die_gesamtzahl():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    for i in range(12):
        dg.upsert_bereichs_spur("a0000001", _spur(f"a-{i}", begonnen=100.0 + i))
    assert [s["auftrag_id"] for s in dg.bereichs_spuren("a0000001")] == [f"a-{i}" for i in range(4, 12)]
    baum = dg.satz_baum("a0000001")
    assert baum["bereichs_spur_gesamt"] == 12 and len(baum["bereichs_spur"]) == 8
    assert dg.satz_baum("a0000001")["zeile"]["bereich_stand"] == "fertig"
    lesen = dgmod.DecisionGraph._SPUR_LESEN_CYPHER
    assert "DESC LIMIT 8" in lesen and "gesamt" in lesen


def test_ohne_spur_ist_die_gesamtzahl_null():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    assert dg.satz_baum("a0000001")["bereichs_spur_gesamt"] == 0


def test_ein_unbekannter_stand_wird_beim_schreiben_offen():
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", {"auftrag_id": "a-1", "stand": "<b>erfunden</b>"})
    assert dg.bereichs_spuren("a0000001")[0]["stand"] == "offen"
    assert dg.satz_baum("a0000001")["zeile"]["bereich_stand"] == "offen"


def test_wieder_verbinden_versucht_es_hoechstens_alle_paar_minuten(monkeypatch):
    dg = dgmod.DecisionGraph()
    versuche = []
    monkeypatch.setattr(dgmod, "ENABLED", True)
    monkeypatch.setattr(dg, "_connect", lambda: versuche.append(1))
    assert dg.wieder_verbinden(jetzt=1000.0) is False and len(versuche) == 1
    assert dg.wieder_verbinden(jetzt=1100.0) is False and len(versuche) == 1      # zu frueh
    assert dg.wieder_verbinden(jetzt=1000.0 + dg.WIEDER_VERBINDEN_S) is False and len(versuche) == 2
    dg._connected = True
    assert dg.wieder_verbinden(jetzt=9999.0) is True and len(versuche) == 2       # verbunden: kein Versuch


def test_wieder_verbinden_wirft_nicht_und_tut_ausgeschaltet_nichts(monkeypatch):
    dg = dgmod.DecisionGraph()

    def kaputt():
        raise RuntimeError("erfundener Fehler")

    monkeypatch.setattr(dg, "_connect", kaputt)
    monkeypatch.setattr(dgmod, "ENABLED", False)
    assert dg.wieder_verbinden(jetzt=1.0) is False
    monkeypatch.setattr(dgmod, "ENABLED", True)
    assert dg.wieder_verbinden(jetzt=2.0) is False


# ── Die Kennungen, die das Gehirn selbst vergibt (Befund nach dem Ausrollen, 01.12.2026) ──
# Gezaehlt im echten Graph: 416 von 668 Saetzen der Woche (98 von 108 des Tages) tragen die
# Kennung, die das Gehirn selbst erzeugt: "tr_" und zwoelf Hex-Zeichen (web/routers/
# introspection.py, multihop_execute). Die Satz-Route liess nur die UUID der App durch und
# antwortete fuer alle anderen mit 400; Stufe 3 konnte ihren Baum nicht laden.
EIGENE = "tr_0123456789ab"


def test_die_satz_route_kennt_die_kennungen_des_gehirns():
    dg = _dg_mit(_eintrag(EIGENE, time.time()))
    dg.upsert_bereichs_spur(EIGENE, _spur())
    r = _client(dg).get(f"/api/decision_graph/satz/{EIGENE}", headers=ANSICHT)
    assert r.status_code == 200
    assert r.json()["zeile"]["trace_id"] == EIGENE and r.json()["bereichs_spur"][0]["auftrag_id"] == "a-1"


def test_die_kennung_des_gehirns_bleibt_ausserhalb_der_ansicht_erhalten():
    """Sie ist nach ihrer Form inhaltsfrei. Wuerde sie ersetzt, koennte niemand ausserhalb der
    Ansicht den Satz zu einer Zeile abfragen (die Ersatzkennung kennt die Satz-Route nicht)."""
    dg = _dg_mit(_eintrag(EIGENE, time.time()))
    zeile = intro.etagen_antwort(dg.etagen_zeilen(0.0), darf_text=False, fenster_s=86400, verbunden=False)["zeilen"][0]
    assert zeile["trace_id"] == EIGENE
    r = _client(dg).get(f"/api/decision_graph/satz/{zeile['trace_id']}")
    assert r.status_code == 200 and r.json()["zeile"]["trace_id"] == EIGENE and r.json()["text_ausgeblendet"] is True


@pytest.mark.parametrize("kennung", ["tr_0123456789ab\n", "tr_0123456789abc", "tr_0123456789a", "tr_0123456789ag",
                                     "TR_0123456789ab", "tr_", "xx_0123456789ab", "tr_0123-56789ab",
                                     "tr_erfundenerNam"])
def test_nur_die_genaue_form_gilt_als_kennung_des_gehirns(kennung):
    assert intro._SPUR_FORM.fullmatch(kennung) is None


def test_eine_kennung_mit_inhalt_wird_ausserhalb_weiter_ersetzt():
    dg = _dg_mit(_eintrag("tr_erfundenerNam", time.time()))
    zeile = intro.etagen_antwort(dg.etagen_zeilen(0.0), darf_text=False, fenster_s=86400, verbunden=False)["zeilen"][0]
    assert "erfunden" not in zeile["trace_id"] and zeile["trace_id"] != "tr_erfundenerNam"


def test_die_form_der_kennung_ist_dieselbe_wie_beim_erzeugen():
    """Aendert jemand das Erzeugen der Kennung, soll dieser Test es merken, nicht erst die Ansicht."""
    quelle = Path(intro.__file__).read_text(encoding="utf-8")
    assert '"tr_" + _uuid.uuid4().hex[:12]' in quelle
    import uuid

    assert intro._SPUR_FORM.fullmatch("tr_" + uuid.uuid4().hex[:12])
    assert intro._SPUR_FORM.fullmatch(str(uuid.uuid4()))            # die Kennung, die die App mitschickt


# ── Stufe 1: Abdeckung der Schritte je Bereich ───────────────────────────────────────────

def _abdeckungs_spur(auftrag_id, bereich, quelle, begonnen, mit_schritten):
    return bs.spur(auftrag_id=auftrag_id, bereich=bereich, agent="erfundener-agent", stand="fertig",
                   quelle=quelle, begonnen=begonnen, beendet=begonnen + 5, ergebnis="ERFUNDENER-TEXT",
                   schritte=[bs.schritt(1, "plan_schreiben", ok=True, dauer_ms=10)] if mit_schritten else None)


def _dg_mit_abdeckung(jetzt: float) -> dgmod.DecisionGraph:
    dg = dgmod.DecisionGraph()
    dg.upsert_bereichs_spur("s0000001", _abdeckungs_spur("a-1", "coding", "coding_dienst", jetzt - 100, True))
    dg.upsert_bereichs_spur("s0000001", _abdeckungs_spur("a-2", "coding", "auftragstabelle", jetzt - 90, False))
    dg.upsert_bereichs_spur("s0000002", _abdeckungs_spur("a-3", "ideas", "mirofish_dienst", jetzt - 80, True))
    dg.upsert_bereichs_spur("s0000003", _abdeckungs_spur("a-4", "", "auftragstabelle", jetzt - 70, False))
    dg.upsert_bereichs_spur("s0000004", _abdeckungs_spur("a-5", "coding", "coding_dienst", jetzt - 5000, True))
    return dg


def test_abdeckung_zaehlt_je_bereich_und_herkunft():
    jetzt = time.time()
    a = _dg_mit_abdeckung(jetzt).spur_abdeckung(seit_ts=jetzt - 1000)
    assert a["quelle"] == "spiegel"
    assert a["bereiche"] == [
        {"bereich": "coding", "auftraege": 2, "beobachtet": 1, "aufgezeichnet": 0, "nicht_gemeldet": 1},
        {"bereich": "ideas", "auftraege": 1, "beobachtet": 1, "aufgezeichnet": 0, "nicht_gemeldet": 0},
        {"bereich": "unbekannt", "auftraege": 1, "beobachtet": 0, "aufgezeichnet": 0, "nicht_gemeldet": 1}]


def test_abdeckung_zaehlt_aufgezeichnete_schritte_getrennt():
    jetzt = time.time()
    dg = dgmod.DecisionGraph()
    dg.upsert_bereichs_spur("s0000001", _abdeckungs_spur("a-1", "ideas", "auftragstabelle", jetzt - 10, True))
    (z,) = dg.spur_abdeckung(seit_ts=jetzt - 100)["bereiche"]
    assert (z["beobachtet"], z["aufgezeichnet"], z["nicht_gemeldet"]) == (0, 1, 0)


def test_abdeckung_cypher_zaehlt_nur_im_fenster():
    c = dgmod.DecisionGraph._ABDECKUNG_CYPHER
    assert "$seit" in c and "schritte_gemeldet" in c and "ergebnis" not in c


class _KaputteSitzung:
    def session(self):
        raise RuntimeError("erfundener Fehlertext")


def test_abdeckung_bei_neo4j_fehler_wirft_statt_den_spiegel_zu_zeigen():
    jetzt = time.time()
    dg = _dg_mit_abdeckung(jetzt)
    dg._driver, dg._connected = _KaputteSitzung(), True
    vorher = dg.stats_counters["errors"]
    with pytest.raises(RuntimeError):
        dg.spur_abdeckung(seit_ts=jetzt - 1000)
    assert dg.stats_counters["errors"] == vorher + 1


def test_route_abdeckung_verbunden_aber_abfrage_scheitert_gibt_503():
    dg = _dg_mit_abdeckung(time.time())
    dg._driver, dg._connected = _KaputteSitzung(), True
    r = _client(dg).get("/api/decision_graph/abdeckung", headers=ANSICHT)
    assert r.status_code == 503 and r.json() == {"error": "Abfrage gescheitert"} and "erfunden" not in r.text


def test_abdeckung_cypher_laeuft_mit_zeitgrenze():
    gesehen = []

    class _Sitzung:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def run(self, abfrage, **werte):
            gesehen.append((abfrage, werte))

            class _Ergebnis:
                def data(self):
                    return [{"bereich": "coding", "quelle": "coding_dienst", "gemeldet": True, "n": 2}]

            return _Ergebnis()

    class _Treiber:
        def session(self):
            return _Sitzung()

    dg = dgmod.DecisionGraph()
    dg._driver, dg._connected = _Treiber(), True
    a = dg.spur_abdeckung(seit_ts=123.0)
    (abfrage, werte), = gesehen
    assert getattr(abfrage, "text", None) == dgmod.DecisionGraph._ABDECKUNG_CYPHER
    assert getattr(abfrage, "timeout", None) == 2.0 and werte == {"seit": 123.0}
    assert a["quelle"] == "neo4j" and a["bereiche"][0]["beobachtet"] == 2


def test_route_abdeckung_unendliches_fenster_ist_kein_500():
    r = _client(_dg_mit_abdeckung(time.time())).get("/api/decision_graph/abdeckung?seit_s=inf", headers=ANSICHT)
    assert r.status_code == 200 and r.json()["fenster_s"] == 604800

def test_route_abdeckung_hat_nur_namen_und_zahlen():
    r = _client(_dg_mit_abdeckung(time.time())).get("/api/decision_graph/abdeckung", headers=ANSICHT)
    assert r.status_code == 200
    daten = r.json()
    assert set(daten) == {"connected", "quelle", "fenster_s", "bereiche"}
    assert daten["fenster_s"] == 604800 and daten["quelle"] == "spiegel" and daten["connected"] is False
    assert "ERFUNDENER-TEXT" not in r.text and len(daten["bereiche"]) == 3


def _dg_mit_satz_als_bereich(jetzt: float) -> dgmod.DecisionGraph:
    """Wie _dg_mit_abdeckung, dazu ein Bereich, den ein Aufrufer als Satz mitgeschickt hat."""
    dg = _dg_mit_abdeckung(jetzt)
    dg.upsert_bereichs_spur("s0000005", _abdeckungs_spur("a-6", "Schreib dem erfundenen Kunden", "auftragstabelle",
                                                         jetzt - 60, True))
    return dg


@pytest.mark.parametrize("host, kopf", [
    ("localhost:5000", {}),                          # Programm ohne Sec-Fetch-Site
    ("localhost:5000", {"Sec-Fetch-Site": "cross-site"}),
    ("brain.example:5000", ANSICHT),                 # fremder Host-Kopf
])
def test_route_abdeckung_ohne_texterlaubnis_nur_kennungen(host, kopf):
    r = _client(_dg_mit_satz_als_bereich(time.time()), host=host).get("/api/decision_graph/abdeckung", headers=kopf)
    assert r.status_code == 200 and "erfunden" not in r.text
    bereiche = r.json()["bereiche"]
    assert all(intro._KENNUNG_FORM.fullmatch(b["bereich"]) for b in bereiche)
    # Was danach gleich heisst, wird zusammengezaehlt: der Satz und der leere Bereich sind ein Eintrag.
    namen = [b["bereich"] for b in bereiche]
    assert sorted(namen) == ["coding", "ideas", "unbekannt"]
    (unbekannt,) = [b for b in bereiche if b["bereich"] == "unbekannt"]
    assert unbekannt["auftraege"] == 2 and unbekannt["aufgezeichnet"] + unbekannt["beobachtet"] == 1
    assert unbekannt["nicht_gemeldet"] == 1


def test_route_abdeckung_mit_texterlaubnis_zeigt_den_namen():
    r = _client(_dg_mit_satz_als_bereich(time.time())).get("/api/decision_graph/abdeckung", headers=ANSICHT)
    assert "Schreib dem erfundenen Kunden" in [b["bereich"] for b in r.json()["bereiche"]]


def test_abdeckung_ohne_text_faengt_kaputte_eintraege_ab():
    roh = [{"bereich": "coding", "auftraege": 2, "beobachtet": 0, "aufgezeichnet": 2, "nicht_gemeldet": 0},
           "kein dict", {"bereich": None, "auftraege": 1, "beobachtet": 0, "aufgezeichnet": 0, "nicht_gemeldet": 1},
           {"bereich": "coding", "auftraege": 1, "beobachtet": "x", "aufgezeichnet": 1, "nicht_gemeldet": 0}]
    assert intro._abdeckung_ohne_text(roh) == [
        {"bereich": "coding", "auftraege": 3, "beobachtet": 0, "aufgezeichnet": 3, "nicht_gemeldet": 0},
        {"bereich": "unbekannt", "auftraege": 1, "beobachtet": 0, "aufgezeichnet": 0, "nicht_gemeldet": 1}]


@pytest.mark.parametrize("anfrage, fenster", [
    ("seit_s=999999999", 604800), ("seit_s=x", 604800), ("seit_s=3600", 3600), ("seit_s=1", 60),
])
def test_route_abdeckung_begrenzt_das_fenster(anfrage, fenster):
    r = _client(_dg_mit_abdeckung(time.time())).get(f"/api/decision_graph/abdeckung?{anfrage}", headers=ANSICHT)
    assert r.status_code == 200 and r.json()["fenster_s"] == fenster


def test_route_abdeckung_ohne_graph():
    app = FastAPI()
    app.include_router(intro.router)
    r = TestClient(app, base_url="http://localhost:5000").get("/api/decision_graph/abdeckung", headers=ANSICHT)
    assert r.status_code == 200
    assert r.json() == {"connected": False, "quelle": "keine", "fenster_s": 604800, "bereiche": []}


def test_route_abdeckung_fehler_ohne_inhalt(monkeypatch):
    def kaputt(*_a, **_k):
        raise RuntimeError("erfundener Satz im Fehlertext")

    monkeypatch.setattr(dgmod.DecisionGraph, "spur_abdeckung", kaputt)
    r = _client(_dg_mit_abdeckung(time.time())).get("/api/decision_graph/abdeckung", headers=ANSICHT)
    assert r.status_code == 503 and r.json() == {"error": "Abfrage gescheitert"} and "erfunden" not in r.text


def test_satz_route_haelt_mirofish_spuren_frisch(monkeypatch):
    tabelle = _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG]))
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="ideas", agent="mirofish",
        stand="laeuft", quelle="mirofish_dienst", schritte=[{"nr": 1, "art": "rolle 1", "ok": True}]))
    daten = _client(dg).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert tabelle.aufrufe == 1 and daten["bereichs_spur"][0]["stand"] == "fertig"
    assert daten["bereichs_spur"][0]["quelle"] == "mirofish_dienst"


def test_satz_route_sagt_bei_mirofish_spur_ohne_tabelle_nicht_frisch(monkeypatch):
    monkeypatch.setattr(intro, "_SPUR_FRISCH_ZEIT_S", 0.2)
    _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG], haengt=True))
    dg = _dg_mit(_eintrag("a0000001", time.time()))
    dg.upsert_bereichs_spur("a0000001", bs.spur(auftrag_id="a-1", bereich="ideas", agent="mirofish",
        stand="laeuft", quelle="mirofish_dienst", schritte=[{"nr": 1, "art": "rolle 1", "ok": True}]))
    daten = _client(dg).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert daten["spur_hinweis"] == "Stand nicht frisch abrufbar"


def test_in_der_route_gebaute_spuren_tragen_die_herkunft(monkeypatch):
    from core import zurueck_vorsicht

    monkeypatch.setattr(zurueck_vorsicht, "aenderungen_der_gruppe", lambda g, limit=60: _AENDERUNGEN)
    ideen = _client(_ideen_satz()).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert ideen["bereichs_spur"][0]["quelle"] == "ideen_aenderungen"
    assert ideen["bereichs_spur"][0]["herkunft"] == bs.herkunft(ideen["bereichs_spur"][0])


def test_frische_zeile_ohne_gespeicherte_spur_traegt_die_herkunft(monkeypatch):
    _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG]))
    dg = _dg_mit(_eintrag("a0000001", time.time(), weg="angenommen", ok=None))
    daten = _client(dg).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert daten["bereichs_spur"][0]["herkunft"] == "nicht_gemeldet"


def test_gespeicherte_herkunft_wird_in_der_route_nicht_ueberschrieben(monkeypatch):
    _mit_tabelle(monkeypatch, _Tabelle([_AUFTRAG]))
    daten = _client(_offener_satz()).get("/api/decision_graph/satz/a0000001", headers=ANSICHT).json()
    assert daten["bereichs_spur"][0]["herkunft"] == "nicht_gemeldet"