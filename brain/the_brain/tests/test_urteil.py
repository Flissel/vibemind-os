"""Messlatte (Gehirn-Plan Schritt 1): Urteil je Satz und die Zahlen dazu.

Gegen Attrappen und eine Datei im Testordner: kein echtes Neo4j. Alle Saetze sind erfunden.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import decision_graph as dgmod  # noqa: E402
from core import urteil  # noqa: E402
from web.routers import introspection as intro  # noqa: E402

SATZ = "Schreib einen Entwurf an den Musterkunden"
ANSICHT = {"host": "127.0.0.1:5000", "sec-fetch-site": "same-origin"}


@pytest.fixture(autouse=True)
def _datei(monkeypatch, tmp_path):
    monkeypatch.setenv("URTEILE_PFAD", str(tmp_path / "urteile.jsonl"))
    monkeypatch.delenv("URTEILE_MAX_BYTES", raising=False)
    monkeypatch.delenv("DECISION_GRAPH_HOSTS", raising=False)
    yield


# ── Pruefen ───────────────────────────────────────────────────────────────

def test_pruefen_laesst_gueltiges_durch():
    assert urteil.pruefen("tr_ab12cd", "richtig") == {
        "trace_id": "tr_ab12cd", "urteil": "richtig", "soll_bereich": None, "soll_faehigkeit": None}
    falsch = urteil.pruefen("sprache-0a1b2c", "falsch", "sales", "sales.auftrag_lesen", bereiche=["ideas", "sales"])
    assert (falsch["soll_bereich"], falsch["soll_faehigkeit"]) == ("sales", "sales.auftrag_lesen")
    assert urteil.pruefen("tr_ab12cd", "")["urteil"] == ""
    assert urteil.pruefen("tr_ab12cd", None)["urteil"] == ""


def test_soll_gibt_es_nur_zu_falsch():
    assert urteil.pruefen("tr_ab12cd", "richtig", "sales")["soll_bereich"] is None


@pytest.mark.parametrize("spur, wert, soll, feld", [
    ("", "richtig", None, "trace_id"),
    ("x", "richtig", None, "trace_id"),
    ("tr mit leer", "richtig", None, "trace_id"),
    (None, "richtig", None, "trace_id"),
    ("tr_ab12cd", "vielleicht", None, "urteil"),
    ("tr_ab12cd", True, None, "urteil"),
    ("tr_ab12cd", "falsch", "gibt es nicht", "soll_bereich"),
    ("tr_ab12cd", "falsch", "keller", "soll_bereich"),
])
def test_pruefen_weist_ab(spur, wert, soll, feld):
    with pytest.raises(urteil.Ungueltig, match=feld):
        urteil.pruefen(spur, wert, soll, bereiche=["ideas", "sales"])


# ── Datei ─────────────────────────────────────────────────────────────────

def test_das_letzte_urteil_gilt_und_leer_nimmt_zurueck():
    urteil.speichern(urteil.pruefen("tr_eins11", "richtig"), {"bereich": "ideas", "stufe": "ideen-fest", "text": SATZ})
    urteil.speichern(urteil.pruefen("tr_zwei22", "richtig"))
    urteil.speichern(urteil.pruefen("tr_eins11", "falsch", "sales"), {"bereich": "ideas", "stufe": "ideen-fest"})
    stand = urteil.lesen()
    assert stand["tr_eins11"]["urteil"] == "falsch" and stand["tr_eins11"]["soll_bereich"] == "sales"
    assert stand["tr_zwei22"]["urteil"] == "richtig"
    urteil.speichern(urteil.pruefen("tr_zwei22", ""))
    assert "tr_zwei22" not in urteil.lesen()


def test_datei_haelt_den_schnappschuss_fuer_den_katalog():
    urteil.speichern(urteil.pruefen("tr_eins11", "falsch", "sales"),
                     {"bereich": "ideas", "stufe": "ideen-fest", "weg": "plan-executor", "ok": True,
                      "dauer_ms": 800, "reiter": "ideas", "text": SATZ, "fremd": "bleibt draussen"})
    zeile = json.loads(urteil.pfad().read_text(encoding="utf-8").splitlines()[0])
    assert zeile["entscheidung"]["text"] == SATZ and zeile["entscheidung"]["bereich"] == "ideas"
    assert "fremd" not in zeile["entscheidung"]


def test_datei_bleibt_unter_der_groessengrenze(monkeypatch):
    monkeypatch.setenv("URTEILE_MAX_BYTES", "10000")
    for i in range(400):
        urteil.speichern(urteil.pruefen(f"tr_{i:06d}", "richtig"), {"bereich": "ideas", "text": SATZ})
    assert urteil.pfad().stat().st_size <= 10000 + 400
    stand = urteil.lesen()
    assert "tr_000399" in stand and "tr_000000" not in stand


def test_kaputte_zeilen_werden_uebergangen():
    urteil.speichern(urteil.pruefen("tr_eins11", "richtig"))
    with urteil.pfad().open("a", encoding="utf-8") as f:
        f.write("kein json\n[1,2]\n")
    assert list(urteil.lesen()) == ["tr_eins11"]


def test_ohne_datei_ist_nichts_beurteilt():
    assert urteil.lesen() == {}


# ── Zahlen ────────────────────────────────────────────────────────────────

def test_zahlen_trefferquote_verwechslung_und_zeiten():
    urteil.speichern(urteil.pruefen("tr_eins11", "richtig"), {"bereich": "ideas", "stufe": "ideen-fest", "weg": "plan-executor"})
    urteil.speichern(urteil.pruefen("tr_zwei22", "richtig"), {"bereich": "ideas", "stufe": "ideen-fest", "weg": "plan-executor"})
    urteil.speichern(urteil.pruefen("tr_drei33", "falsch", "sales"), {"bereich": "ideas", "stufe": "planer", "weg": "plan-executor", "text": SATZ})
    urteil.speichern(urteil.pruefen("tr_vier44", "falsch"))
    entscheidungen = [
        {"weg": "plan-executor", "stufe": "ideen-fest", "ok": True, "dauer_ms": 800,
         "stufen_etage": ["eingang", "muster", "ausfuehrung", "ergebnis"], "stufen_ms": [1, 7, 790, 2]},
        {"weg": "plan-executor", "stufe": "ideen-fest", "ok": True, "dauer_ms": 1200,
         "stufen_etage": ["eingang", "muster", "ausfuehrung", "pruefung", "ergebnis"], "stufen_ms": [1, 9, 1180, -1, 4]},
        {"weg": "plan-executor", "stufe": "planer", "ok": False, "dauer_ms": 9000, "stufen_etage": [], "stufen_ms": []},
        {"weg": "meta-reject", "stufe": "meta-reject", "ok": True, "dauer_ms": None},
        "kaputt",
    ]
    z = urteil.zahlen(urteil.lesen(), entscheidungen)
    assert (z["beurteilt"], z["richtig"], z["falsch"], z["quote"]) == (4, 2, 2, 0.5)
    assert z["je_bereich"] == {"ideas": {"richtig": 2, "falsch": 1}, "ohne": {"richtig": 0, "falsch": 1}}
    assert z["je_art"]["muster"] == {"richtig": 2, "falsch": 0} and z["je_art"]["planung"] == {"richtig": 0, "falsch": 1}
    assert z["verwechslungen"] == [{"ist": "ideas", "soll": "sales", "anzahl": 1}]
    assert z["saetze"] == 4 and z["mit_stufen_protokoll"] == 2
    assert z["ausgaenge"] == {"absage": 1, "erledigt": 2, "fehler": 1}
    assert z["zeit_je_art_ms"]["muster"] == {"mittel": 1000, "anzahl": 2}
    assert z["zeit_je_etage_ms"]["muster"] == {"mittel": 8, "anzahl": 2}
    assert "pruefung" not in z["zeit_je_etage_ms"]            # -1 = nicht gemessen zaehlt nicht
    assert SATZ not in json.dumps(z, ensure_ascii=False)


def test_zahlen_ohne_urteile_haben_keine_quote():
    z = urteil.zahlen({}, [])
    assert z["quote"] is None and z["beurteilt"] == 0 and z["saetze"] == 0


def test_zahlen_nur_urteile_im_zeitraum():
    urteil.speichern(urteil.pruefen("tr_eins11", "richtig"))
    stand = urteil.lesen()
    stand["tr_eins11"]["ts"] = 100.0
    assert urteil.zahlen(stand, [], seit_ts=200.0)["beurteilt"] == 0


# ── Graph (Spiegel im Speicher) ───────────────────────────────────────────

def _graph(monkeypatch) -> dgmod.DecisionGraph:
    monkeypatch.setattr(dgmod, "ENABLED", False)
    dg = dgmod.DecisionGraph()
    dg.upsert_entscheidung({"trace_id": "aa11bb22", "weg": "plan-executor", "stufe": "ideen-fest", "ok": True,
                            "bereich": "ideas", "reiter": "ideas", "dauer_ms": 800, "text": SATZ,
                            "stufen_etage": ["eingang", "muster", "ergebnis"],
                            "stufen_station": ["ideas", "ideen-fest", "ideas"], "stufen_ms": [1, 7, 2]})
    return dg


def test_graph_liest_die_entscheidung_und_zeigt_das_urteil(monkeypatch):
    dg = _graph(monkeypatch)
    gelesen = dg.entscheidung_lesen("aa11bb22")
    assert gelesen["bereich"] == "ideas" and gelesen["text"] == SATZ
    assert dg.entscheidung_lesen("gibt-es-nicht") is None
    assert dg.urteil_setzen("aa11bb22", "falsch", "sales") is False      # nur Spiegel, kein Neo4j
    ent = next(n["data"] for n in dg.query_subgraph(50, 0.05)["nodes"] if n["data"]["type"] == "entscheidung")
    assert (ent["urteil"], ent["soll_bereich"]) == ("falsch", "sales")
    dg.urteil_setzen("aa11bb22", "", None)
    ent = next(n["data"] for n in dg.query_subgraph(50, 0.05)["nodes"] if n["data"]["type"] == "entscheidung")
    assert (ent["urteil"], ent["soll_bereich"]) == ("", "")


def test_zeilen_fuer_die_zahlen_tragen_keinen_text(monkeypatch):
    dg = _graph(monkeypatch)
    out = dg.entscheidungen_messlatte(0.0)
    assert out["quelle"] == "spiegel" and len(out["zeilen"]) == 1
    assert set(out["zeilen"][0]) == set(dgmod.DecisionGraph._MESS_FELDER)
    assert SATZ not in str(out) and "aa11bb22" not in str(out)


def test_urteil_geht_auch_ohne_text_hinaus(monkeypatch):
    dg = _graph(monkeypatch)
    dg.urteil_setzen("aa11bb22", "falsch", "sales")
    sicher = intro._ohne_text(dg.query_subgraph(50, 0.05))
    ent = next(n["data"] for n in sicher["nodes"] if n["data"]["type"] == "entscheidung")
    assert (ent["urteil"], ent["soll_bereich"]) == ("falsch", "sales")
    assert SATZ not in str(sicher)


# ── Abrufe ────────────────────────────────────────────────────────────────

def _client(dg) -> TestClient:
    app = FastAPI()
    app.include_router(intro.router)
    app.state.decision_graph = dg
    return TestClient(app)


def test_urteil_nur_aus_der_ansicht(monkeypatch):
    client = _client(_graph(monkeypatch))
    for koepfe in ({}, {"host": "127.0.0.1:5000"}, {"host": "127.0.0.1:5000", "sec-fetch-site": "cross-site"},
                   {"host": "fremd.example:5000", "sec-fetch-site": "same-origin"}):
        r = client.post("/api/entscheidung/aa11bb22/urteil", json={"urteil": "richtig"}, headers=koepfe)
        assert r.status_code == 403, koepfe
    assert urteil.lesen() == {}


def test_urteil_wird_gespeichert_und_die_antwort_traegt_keinen_text(monkeypatch):
    dg = _graph(monkeypatch)
    client = _client(dg)
    r = client.post("/api/entscheidung/aa11bb22/urteil", json={"urteil": "falsch", "soll_bereich": "sales"},
                    headers=ANSICHT)
    assert r.status_code == 200
    assert r.json() == {"ok": True, "urteil": "falsch", "soll_bereich": "sales",
                        "entscheidung_bekannt": True, "am_knoten": False}
    stand = urteil.lesen()["aa11bb22"]
    assert stand["soll_bereich"] == "sales" and stand["entscheidung"]["text"] == SATZ
    assert SATZ not in r.text
    # unbekannter Satz: das Urteil wird trotzdem gehalten, ohne Schnappschuss
    r = client.post("/api/entscheidung/tr_unbekannt/urteil", json={"urteil": "richtig"}, headers=ANSICHT)
    assert r.status_code == 200 and r.json()["entscheidung_bekannt"] is False
    assert "entscheidung" not in urteil.lesen()["tr_unbekannt"]


@pytest.mark.parametrize("body", [{"urteil": "vielleicht"}, {"urteil": "falsch", "soll_bereich": "keller"},
                                  ["richtig"]])
def test_urteil_mit_falscher_eingabe(monkeypatch, body):
    client = _client(_graph(monkeypatch))
    r = client.post("/api/entscheidung/aa11bb22/urteil", json=body, headers=ANSICHT)
    assert r.status_code == 400 and urteil.lesen() == {}


def test_messlatte_zeigt_zahlen_und_bereiche(monkeypatch):
    dg = _graph(monkeypatch)
    client = _client(dg)
    client.post("/api/entscheidung/aa11bb22/urteil", json={"urteil": "richtig"}, headers=ANSICHT)
    r = client.get("/api/messlatte")
    z = r.json()
    assert r.status_code == 200
    assert (z["saetze"], z["beurteilt"], z["richtig"], z["quote"]) == (1, 1, 1, 1.0)
    assert z["zeit_je_etage_ms"]["muster"] == {"mittel": 7, "anzahl": 1}
    assert z["quelle"] == "spiegel" and "ideas" in z["bereiche"] and "sales" in z["bereiche"]
    assert SATZ not in r.text and "aa11bb22" not in r.text


def test_messlatte_ohne_graph():
    r = _client(None).get("/api/messlatte")
    assert r.status_code == 200 and r.json()["saetze"] == 0 and r.json()["quelle"] == "keine"
