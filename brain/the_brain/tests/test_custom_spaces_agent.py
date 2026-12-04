"""Custom Spaces im Gehirn (Stufe 6): der Agent-Teil der Zusatzdatei (core/custom_spaces.py).

Alle Namen, Adressen und Inhalte sind erfunden. Kein Netz.
"""
from __future__ import annotations

import copy
import dataclasses
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import custom_spaces as cs  # noqa: E402

HOST = "198.51.100.7"
KENNUNG = "reisekasse"

EINTRAG = {
    "id": "custom.reisekasse", "kennung": KENNUNG, "prefix": "custom.reisekasse.",
    "basis": "http://198.51.100.7:6201",
    "capabilities": [
        {"name": "custom.reisekasse.liste", "writes": False, "methode": "GET", "pfad": "/api/ausgaben",
         "parameter": []},
        {"name": "custom.reisekasse.eintragen", "writes": True, "methode": "POST", "pfad": "/api/ausgaben",
         "parameter": [{"name": "betrag", "typ": "number", "pflicht": True},
                       {"name": "zweck", "typ": "string", "pflicht": False}]},
    ],
}

# So schreibt der Coding-Dienst den Agent-Teil (custom_ablage._agent_teil).
AGENT = {
    "agent": {
        "name": "Reisekasse-Helfer", "agent_name": "space-reisekasse", "agent_id": "00000000-0000-0000-0000-000000000000",
        "werkzeuge": [
            {"name": "liste", "voller_name": "mcp_custom_reisekasse_liste", "schreibt": False,
             "beschreibung": "Zeigt die erfassten Ausgaben.", "parameter": []},
            {"name": "eintragen", "voller_name": "mcp_custom_reisekasse_eintragen", "schreibt": True,
             "beschreibung": "Traegt eine Ausgabe ein.",
             "parameter": [{"name": "betrag", "typ": "number", "pflicht": True},
                           {"name": "zweck", "typ": "string", "pflicht": False}]},
        ],
    },
    "beispielsaetze": {
        "liste": [f"zeig mir die Ausgaben Nummer {i}" for i in range(5)],
        "eintragen": [f"trag {i} Euro fuer das Taxi ein" for i in range(5)],
    },
    "gegenbeispiele": [f"wie wird das Wetter an Tag {i}" for i in range(5)],
    "prueffaelle": [
        {"satz": "welche Ausgaben gibt es", "werkzeug": "liste"},
        {"satz": "zeig die Kasse", "werkzeug": "liste"},
        {"satz": "buch 12 Euro Taxi", "werkzeug": "eintragen"},
        {"satz": "trag 5 Euro Kaffee ein", "werkzeug": "eintragen"},
    ],
}


def _roh(**aenderung):
    roh = {**copy.deepcopy(EINTRAG), **copy.deepcopy(AGENT)}
    roh.update(aenderung)
    return roh


def _agent_aendern(fn):
    roh = _roh()
    fn(roh)
    return roh


def _space(roh):
    (space,) = cs.pruefen({"gehirn": [roh]}, host=HOST, lokal_erlaubt=False)
    return space


def test_gueltiger_agent_teil_wird_gelesen():
    space = _space(_roh())
    assert space.agent is not None
    assert space.agent.agent_name == "space-reisekasse"
    assert [w.wort for w in space.agent.werkzeuge] == ["liste", "eintragen"]
    assert space.agent.werkzeuge[1].voller_name == "mcp_custom_reisekasse_eintragen"
    assert space.agent.werkzeuge[1].faehigkeit.writes is True
    assert space.agent.werkzeuge[1].faehigkeit.name == "custom.reisekasse.eintragen"
    assert space.titel == "Reisekasse-Helfer"
    assert len(space.agent.beispielsaetze) == 10 and space.agent.beispielsaetze[0][0] == "liste"
    assert len(space.agent.gegenbeispiele) == 5
    assert space.agent.prueffaelle[2] == ("buch 12 Euro Taxi", "eintragen")
    assert space.werkzeug("eintragen") is space.werkzeug("mcp_custom_reisekasse_eintragen")
    assert space.werkzeug("eintragen").wort == "eintragen"
    assert space.werkzeug("gibts_nicht") is None and space.werkzeug(None) is None


def test_agent_id_aus_der_datei_wird_nicht_uebernommen():
    for klasse in (cs.AgentTeil, cs.Werkzeug, cs.CustomSpace):
        assert "agent_id" not in {f.name for f in dataclasses.fields(klasse)}
    assert "00000000-0000" not in repr(_space(_roh()))


def _falscher_agent_name(r): r["agent"]["agent_name"] = "space-andere"
def _werkzeug_nicht_im_vertrag(r):
    r["agent"]["werkzeuge"][0].update(name="loeschen", voller_name="mcp_custom_reisekasse_loeschen")
def _schreibt_abweichend(r): r["agent"]["werkzeuge"][0]["schreibt"] = True
def _parameter_abweichend(r): r["agent"]["werkzeuge"][1]["parameter"][0]["typ"] = "string"
def _falscher_voller_name(r): r["agent"]["werkzeuge"][1]["voller_name"] = "mcp_custom_andere_eintragen"
def _fremdes_pruefwerkzeug(r): r["prueffaelle"][0]["werkzeug"] = "loeschen"
def _zu_viele_beispiele(r): r["beispielsaetze"]["liste"] = [f"satz {i}" for i in range(21)]
def _zu_langer_satz(r): r["beispielsaetze"]["liste"][0] = "x" * 201
def _zu_viele_gegenbeispiele(r): r["gegenbeispiele"] = [f"satz {i}" for i in range(201)]
def _zu_viele_prueffaelle(r): r["prueffaelle"] = [{"satz": f"satz {i}", "werkzeug": "liste"} for i in range(301)]
def _beispiele_fremdes_werkzeug(r): r["beispielsaetze"]["loeschen"] = ["ein Satz"]
def _doppeltes_werkzeug(r): r["agent"]["werkzeuge"].append(dict(r["agent"]["werkzeuge"][0]))
def _kein_text_als_satz(r): r["gegenbeispiele"][0] = 7
def _agent_kein_dict(r): r["agent"] = "kaputt"
def _agent_name_fehlt(r): del r["agent"]["name"]


@pytest.mark.parametrize("aenderung", [
    _falscher_agent_name, _werkzeug_nicht_im_vertrag, _schreibt_abweichend, _parameter_abweichend,
    _falscher_voller_name, _fremdes_pruefwerkzeug, _zu_viele_beispiele, _zu_langer_satz,
    _zu_viele_gegenbeispiele, _zu_viele_prueffaelle, _beispiele_fremdes_werkzeug, _doppeltes_werkzeug,
    _kein_text_als_satz, _agent_kein_dict, _agent_name_fehlt,
])
def test_ungueltiger_agent_teil_laesst_den_space_ohne_agent(aenderung):
    space = _space(_agent_aendern(aenderung))
    assert space.agent is None
    assert [f.name for f in space.faehigkeiten] == ["custom.reisekasse.liste", "custom.reisekasse.eintragen"]


def test_beschreibung_wird_gekuerzt_und_bereinigt():
    roh = _roh()
    roh["agent"]["werkzeuge"][0]["beschreibung"] = "\x07" + "a" * 399
    beschreibung = _space(roh).agent.werkzeuge[0].beschreibung
    assert "\x07" not in beschreibung and len(beschreibung) == 300


def test_titel_ohne_steuerzeichen_und_gekuerzt():
    roh = _roh()
    roh["agent"]["name"] = "Kasse\x07" + "b" * 200
    titel = _space(roh).titel
    assert "\x07" not in titel and len(titel) <= 80 and titel.startswith("Kasse")


def test_fingerabdruck_aendert_sich_mit_saetzen_und_vertrag_nicht_mit_agent_id():
    basis = cs.fingerabdruck(_space(_roh()))
    assert len(basis) == 64 and basis == cs.fingerabdruck(_space(_roh()))

    def andere(fn):
        roh = _roh()
        fn(roh)
        return cs.fingerabdruck(_space(roh))

    assert andere(lambda r: r["beispielsaetze"]["liste"].append("noch ein Satz")) != basis
    assert andere(lambda r: r["gegenbeispiele"].append("noch ein Satz")) != basis
    assert andere(lambda r: r["prueffaelle"].append({"satz": "neu", "werkzeug": "liste"})) != basis
    assert andere(lambda r: r["capabilities"][0].update(pfad="/api/andere")) != basis
    assert andere(lambda r: r["agent"]["werkzeuge"][0].update(beschreibung="anders")) != basis
    assert andere(lambda r: r["agent"].update(agent_id="11111111-1111-1111-1111-111111111111")) == basis
    assert andere(lambda r: r.update(basis="http://198.51.100.7:6202")) == basis


def test_ohne_agent_teil_bleibt_der_eintrag_wie_in_stufe_5():
    space = _space(copy.deepcopy(EINTRAG))
    assert space.agent is None and space.titel == ""
    assert [f.name for f in space.faehigkeiten] == ["custom.reisekasse.liste", "custom.reisekasse.eintragen"]
    assert cs.fingerabdruck(space)


def test_namen_helfer():
    assert cs.agent_name("reisekasse") == "space-reisekasse"
    assert cs.voller_name("reisekasse", "eintragen") == "mcp_custom_reisekasse_eintragen"
    assert cs.voller_name("Rei-se", "Ein-tragen") == "mcp_custom_rei_se_ein_tragen"


def test_agent_teil_wirft_nie():
    space = _space(copy.deepcopy(EINTRAG))
    for muell in (None, 7, "x", [], {"agent": None}, {"agent": {"werkzeuge": 5}}, {"agent": {}, "prueffaelle": 3}):
        assert cs.agent_teil(muell, space) is None


# ── Nachbesserung nach dem Gegenlesen ────────────────────────────────────────────────────

def _surrogat_beispiel(r): r["beispielsaetze"]["liste"][0] = "a\ud800b"
def _surrogat_gegen(r): r["gegenbeispiele"][0] = "a\ud800b"
def _surrogat_pruefsatz(r): r["prueffaelle"][0]["satz"] = "a\ud800b"
def _liste_als_pruefwerkzeug(r): r["prueffaelle"][0]["werkzeug"] = ["liste"]


@pytest.mark.parametrize("aenderung", [_surrogat_beispiel, _surrogat_gegen, _surrogat_pruefsatz,
                                       _liste_als_pruefwerkzeug])
def test_surrogat_und_unsinnige_werte_werfen_nie_und_lassen_den_space_ohne_agent(aenderung):
    space = _space(_agent_aendern(aenderung))
    assert space.agent is None
    assert cs.fingerabdruck(space)


def test_surrogat_in_name_und_beschreibung_wird_bereinigt_und_fingerabdruck_geht():
    roh = _roh()
    roh["agent"]["name"] = "Kasse\ud800\u2028x"
    roh["agent"]["werkzeuge"][0]["beschreibung"] = "a\ud800b\u2029c"
    space = _space(roh)
    for text in (space.titel, space.agent.werkzeuge[0].beschreibung):
        text.encode("utf-8")
        assert "\u2028" not in text and "\u2029" not in text
    assert len(cs.fingerabdruck(space)) == 64


def test_genau_an_den_grenzen_wird_alles_angenommen():
    roh = _roh()
    roh["beispielsaetze"]["liste"] = [f"s{i}" for i in range(19)] + ["x" * 200]
    roh["gegenbeispiele"] = [f"g{i}" for i in range(200)]
    roh["prueffaelle"] = [{"satz": f"p{i}", "werkzeug": "liste"} for i in range(300)]
    space = _space(roh)
    assert space.agent is not None
    assert len(space.agent.gegenbeispiele) == 200 and len(space.agent.prueffaelle) == 300
    assert sum(1 for w, _ in space.agent.beispielsaetze if w == "liste") == 20
