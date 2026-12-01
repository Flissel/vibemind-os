"""Custom Spaces im Gehirn (Stufe 5): die Zusatzdatei lesen und pruefen, nachschlagen, den Satz
erkennen und die Angaben pruefen (core/custom_spaces.py).

Alle Namen, Adressen und Inhalte sind erfunden (Adressen aus den Bereichen fuer Dokumentation).
Kein Netz.
"""
from __future__ import annotations

import dataclasses
import json
import sys
import urllib.parse
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import custom_spaces as cs  # noqa: E402

EINTRAG = {"id": "custom.belege_kosten", "kennung": "belege_kosten", "prefix": "custom.belege_kosten.",
           "beschreibung": "erfundene Beschreibung", "basis": "http://198.51.100.7:6201",
           "capabilities": [
               {"name": "custom.belege_kosten.liste", "writes": False, "methode": "GET", "pfad": "/api/belege",
                "parameter": [{"name": "monat", "typ": "string", "pflicht": False}]},
               {"name": "custom.belege_kosten.zeigen", "writes": False, "methode": "GET", "pfad": "/api/belege/{id}",
                "parameter": [{"name": "id", "typ": "integer", "pflicht": True}]},
               {"name": "custom.belege_kosten.anlegen", "writes": True, "methode": "POST", "pfad": "/api/belege",
                "parameter": [{"name": "betrag", "typ": "number", "pflicht": True},
                              {"name": "text", "typ": "string", "pflicht": False}]}]}
DATEI = {"version": 1, "gehirn": [EINTRAG]}
HOST = "198.51.100.7"


# ── Aufgabe 1: die Zusatzdatei pruefen ───────────────────────────────────────────────────

def test_ein_gueltiger_eintrag_wird_gelesen():
    (space,) = cs.pruefen(DATEI, host=HOST, lokal_erlaubt=False)
    assert (space.id, space.kennung, space.prefix, space.basis) == (
        "custom.belege_kosten", "belege_kosten", "custom.belege_kosten.", "http://198.51.100.7:6201")
    assert [f.name for f in space.faehigkeiten] == [
        "custom.belege_kosten.liste", "custom.belege_kosten.zeigen", "custom.belege_kosten.anlegen"]
    anlegen = space.faehigkeiten[2]
    assert (anlegen.writes, anlegen.methode, anlegen.pfad, anlegen.space_id) == (True, "POST", "/api/belege", "custom.belege_kosten")
    assert anlegen.parameter == (cs.Parameter("betrag", "number", True), cs.Parameter("text", "string", False))
    assert not hasattr(space, "beschreibung")


@pytest.mark.parametrize("roh", [None, "", 7, [], {}, {"version": 1}, {"gehirn": "kaputt"}, {"gehirn": [None, 3, "x"]}])

def test_kaputte_oder_leere_datei_ergibt_nichts_und_wirft_nicht(roh):
    assert cs.pruefen(roh, host=HOST, lokal_erlaubt=False) == ()


@pytest.mark.parametrize("aenderung", [
    {"kennung": "Be"}, {"kennung": "belege-kosten"}, {"id": "custom.andere"}, {"prefix": "custom.belege_kosten"},
    {"basis": "https://198.51.100.7:6201"}, {"basis": "http://198.51.100.7:6200"}, {"basis": "http://198.51.100.7:6204"},
    {"basis": "http://198.51.100.7:6201/x"}, {"basis": "http://nutzer@198.51.100.7:6201"},
    {"basis": "http://203.0.113.9:6201"}, {"basis": "http://127.0.0.1:6201"}, {"basis": "http://198.51.100.7"},
    {"capabilities": []}, {"capabilities": "kaputt"},
])

def test_ein_eintrag_der_eine_regel_verletzt_faellt_weg(aenderung):
    assert cs.pruefen({"gehirn": [{**EINTRAG, **aenderung}]}, host=HOST, lokal_erlaubt=False) == ()


@pytest.mark.parametrize("faehigkeit", [
    {"name": "andere.liste"}, {"writes": "ja"}, {"writes": False, "methode": "POST"}, {"writes": True, "methode": "GET"},
    {"methode": "TRACE", "writes": True}, {"pfad": "/belege"}, {"pfad": "/api/../x"}, {"pfad": "/api/belege?x=1"},
    {"pfad": "/api//belege"}, {"pfad": "/api/belege/{fehlt}"}, {"pfad": "/api/" + "a" * 200},
    {"parameter": [{"name": "Monat", "typ": "string", "pflicht": False}]},
    {"parameter": [{"name": "monat", "typ": "datum", "pflicht": False}]},
    {"parameter": [{"name": "monat", "typ": "string", "pflicht": "nein"}]},
    {"parameter": [{"name": f"p{i}", "typ": "string", "pflicht": False} for i in range(11)]},
    {"parameter": [{"name": "monat", "typ": "string", "pflicht": False}] * 2},
])

def test_eine_faehigkeit_die_eine_regel_verletzt_verwirft_den_eintrag(faehigkeit):
    kaputt = {**EINTRAG, "capabilities": [{**EINTRAG["capabilities"][0], **faehigkeit}]}
    assert cs.pruefen({"gehirn": [kaputt]}, host=HOST, lokal_erlaubt=False) == ()


def test_platzhalter_braucht_einen_pflichtparameter_als_text_oder_ganze_zahl():
    def mit(parameter):
        f = {"name": "custom.belege_kosten.zeigen", "writes": False, "methode": "GET", "pfad": "/api/belege/{id}",
             "parameter": parameter}
        return cs.pruefen({"gehirn": [{**EINTRAG, "capabilities": [f]}]}, host=HOST, lokal_erlaubt=False)
    assert mit([{"name": "id", "typ": "integer", "pflicht": True}]) and mit([{"name": "id", "typ": "string", "pflicht": True}])
    assert mit([{"name": "id", "typ": "integer", "pflicht": False}]) == ()
    assert mit([{"name": "id", "typ": "number", "pflicht": True}]) == () and mit([]) == ()


def test_mehr_als_30_faehigkeiten_und_mehr_als_drei_spaces():
    viele = [{"name": f"custom.belege_kosten.f{i}", "writes": False, "methode": "GET", "pfad": "/api/x"} for i in range(31)]
    assert cs.pruefen({"gehirn": [{**EINTRAG, "capabilities": viele}]}, host=HOST, lokal_erlaubt=False) == ()
    def eintrag(k):
        return {"id": f"custom.{k}", "kennung": k, "prefix": f"custom.{k}.", "basis": "http://198.51.100.7:6202",
                "capabilities": [{"name": f"custom.{k}.liste", "writes": False, "methode": "GET", "pfad": "/api/x"}]}
    vier = cs.pruefen({"gehirn": [eintrag(k) for k in ("aaa", "bbb", "ccc", "ddd")]}, host=HOST, lokal_erlaubt=False)
    assert [s.kennung for s in vier] == ["aaa", "bbb", "ccc"]


def test_doppelte_kennung_gilt_nur_einmal():
    assert len(cs.pruefen({"gehirn": [EINTRAG, EINTRAG]}, host=HOST, lokal_erlaubt=False)) == 1


def test_lokaler_host_nur_wenn_erlaubt():
    lokal = {**EINTRAG, "basis": "http://127.0.0.1:6201"}
    assert cs.pruefen({"gehirn": [lokal]}, host="", lokal_erlaubt=True)
    assert cs.pruefen({"gehirn": [lokal]}, host="", lokal_erlaubt=False) == ()
    assert cs.pruefen(DATEI, host="", lokal_erlaubt=True) == ()          # ohne Host-Angabe kein fremder Host


@pytest.mark.parametrize("vergeben", [{"custom.belege_kosten"}, {"custom.belege_kosten."}, {"custom."},
                                      {"custom.belege_kosten.liste"}])

def test_die_hauptdatei_gewinnt(vergeben):
    assert cs.pruefen(DATEI, host=HOST, lokal_erlaubt=False, vergeben=vergeben) == ()


def test_fremde_felder_werden_nicht_uebernommen():
    boese = {**EINTRAG, "agent": "erfundener-agent", "mcp_servers": ["x"], "system_prompt_hint": "erfundener Text"}
    (space,) = cs.pruefen({"gehirn": [boese]}, host=HOST, lokal_erlaubt=False)
    assert "erfunden" not in repr(space)


# ── Aufgabe 2: laden und nachschlagen ───────────────────────────────────────────────────

@pytest.fixture
def datei(tmp_path, monkeypatch):
    pfad = tmp_path / "custom-spaces.json"
    pfad.write_text(json.dumps(DATEI), encoding="utf-8")
    monkeypatch.setenv(cs.DATEI_ENV, str(pfad)); monkeypatch.setenv(cs.HOST_ENV, HOST)
    monkeypatch.setattr(cs, "_im_container", lambda: True)
    cs.laden(neu=True)
    yield pfad
    monkeypatch.delenv(cs.DATEI_ENV); cs.laden(neu=True)


def test_ohne_variable_gibt_es_keine_custom_spaces(monkeypatch):
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    assert cs.laden(neu=True) == () and cs.faehigkeit("custom.belege_kosten.liste") is None
    assert cs.ziel("custom.belege_kosten.liste") is None and cs.space_von("custom.belege_kosten.liste") is None


def test_nachschlagen(datei):
    assert cs.faehigkeit("custom.belege_kosten.anlegen").writes is True
    assert cs.ziel("custom.belege_kosten.liste") == "custom:belege_kosten:custom.belege_kosten.liste"
    assert cs.aus_ziel("custom:belege_kosten:custom.belege_kosten.liste").pfad == "/api/belege"
    assert cs.space_von("custom.belege_kosten.liste") == "custom.belege_kosten"
    assert cs.space_von("custom:belege_kosten:custom.belege_kosten.liste") == "custom.belege_kosten"
    for unbekannt in ("custom.belege_kosten.gibts_nicht", "custom.belege_kosten", "bubble.list", "", None, 7):
        assert cs.faehigkeit(unbekannt) is None and cs.ziel(unbekannt) is None
    for kaputt in ("custom:andere:custom.belege_kosten.liste", "custom:belege_kosten", "mcp:a:b:c", None):
        assert cs.aus_ziel(kaputt) is None


def test_geladen_wird_einmal_je_prozess(datei):
    datei.write_text(json.dumps({"gehirn": []}), encoding="utf-8")
    assert cs.faehigkeit("custom.belege_kosten.liste") is not None         # erst nach Neustart sichtbar
    assert cs.laden(neu=True) == ()


@pytest.mark.parametrize("inhalt", ["", "{", "[1,2", "\x00\x01", json.dumps(DATEI)[:80]])

def test_halb_geschriebene_datei_ergibt_nichts(datei, inhalt):
    datei.write_text(inhalt, encoding="utf-8")
    assert cs.laden(neu=True) == ()


def test_zu_grosse_datei_wird_nicht_gelesen(datei):
    datei.write_text(json.dumps({**DATEI, "fuell": "x" * 300_000}), encoding="utf-8")
    assert cs.laden(neu=True) == ()


def test_im_container_ohne_host_gilt_kein_eintrag(datei, monkeypatch, caplog):
    monkeypatch.delenv(cs.HOST_ENV)
    with caplog.at_level("WARNING"):
        assert cs.laden(neu=True) == ()
    assert "belege" not in caplog.text and "198.51" not in caplog.text    # die Warnung traegt keinen Inhalt


@pytest.mark.parametrize("host", ["198.51.100.7:6201", "http://198.51.100.7", "a b", "x" * 300, "../etc"])

def test_ein_host_in_falscher_form_gilt_nicht(datei, monkeypatch, host):
    monkeypatch.setenv(cs.HOST_ENV, host)
    assert cs.laden(neu=True) == ()


def test_ein_name_der_registry_kann_nicht_ueberschrieben_werden(datei):
    from core.space_contract import load_space_contract
    echtes = next(iter(load_space_contract().event_space_map))
    vorsilbe = echtes.split(".")[0]
    dieb = {"id": f"custom.{vorsilbe}xx", "kennung": f"{vorsilbe}xx", "prefix": f"custom.{vorsilbe}xx.",
            "basis": "http://198.51.100.7:6201",
            "capabilities": [{"name": echtes, "writes": False, "methode": "GET", "pfad": "/api/x"}]}
    datei.write_text(json.dumps({"gehirn": [dieb, EINTRAG]}), encoding="utf-8")
    assert [s.kennung for s in cs.laden(neu=True)] == ["belege_kosten"]


def test_ohne_lesbare_registry_gilt_kein_custom_space(datei, monkeypatch):
    from core import space_contract
    def kaputt(*a, **k): raise RuntimeError("erfundener Fehler")
    monkeypatch.setattr(space_contract, "load_space_contract", kaputt)
    assert cs.laden(neu=True) == ()


def test_die_registry_bleibt_unberuehrt(datei):
    from core.space_contract import load_space_contract
    from core import space_routing_head
    vertrag = load_space_contract()
    assert not any(k.startswith("custom") for k in vertrag.spaces)
    assert not any(e.startswith("custom.") for e in vertrag.event_space_map)
    assert not any(n.startswith("custom") for n in space_routing_head.SPACE_NAMES)
