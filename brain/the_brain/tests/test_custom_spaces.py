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
    monkeypatch.delenv(cs.DATEI_ENV, raising=False); cs.laden(neu=True)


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


def test_geaenderte_datei_wird_ohne_neustart_neu_gelesen(datei):
    assert cs.faehigkeit("custom.belege_kosten.liste") is not None
    datei.write_text(json.dumps({"gehirn": []}), encoding="utf-8")         # andere Groesse: Stand aendert sich
    assert cs.faehigkeit("custom.belege_kosten.liste") is None
    assert cs.laden() == () and cs.laden(neu=True) == ()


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


# ── Aufgabe 3: Satz erkennen und Angaben pruefen ────────────────────────────────────────

def test_der_satz_ist_genau_der_name(datei):
    assert cs.aus_satz("custom.belege_kosten.liste") == ("custom.belege_kosten.liste", {})
    assert cs.aus_satz("  custom.belege_kosten.liste  ") == ("custom.belege_kosten.liste", {})
    assert cs.aus_satz('custom.belege_kosten.anlegen {"betrag": 12.5}') == ("custom.belege_kosten.anlegen", {"betrag": 12.5})


@pytest.mark.parametrize("satz", ["Custom.belege_kosten.liste", "zeig custom.belege_kosten.liste", "custom.belege_kosten.list",
                                  "custom.belege_kosten.gibts_nicht", "custom.belege_kosten.liste bitte", "", None, 7,
                                  "custom.belege_kosten.liste " + "x" * 5000])

def test_alles_andere_ist_kein_custom_satz_oder_traegt_keine_angaben(datei, satz):
    ergebnis = cs.aus_satz(satz)
    assert ergebnis is None or ergebnis[1] is None


@pytest.mark.parametrize("rest", ['[1, 2]', '"text"', '7', '{"a": ', 'bitte'])

def test_angaben_die_kein_objekt_sind(datei, rest):
    assert cs.aus_satz("custom.belege_kosten.anlegen " + rest) == ("custom.belege_kosten.anlegen", None)

def _f(name): return cs.faehigkeit("custom.belege_kosten." + name)
BASIS = "http://198.51.100.7:6201"


def test_lesen_geht_in_die_abfrage_schreiben_in_den_koerper(datei):
    a = cs.aufruf(_f("liste"), BASIS, {"monat": "2026-11", "fremd": "weg", "_intent": "erfunden"})
    assert (a.methode, a.adresse, a.abfrage, a.koerper) == ("GET", BASIS + "/api/belege", {"monat": "2026-11"}, None)
    b = cs.aufruf(_f("anlegen"), BASIS, {"betrag": 12, "text": "erfundener Text", "fremd": {"x": 1}})
    assert (b.methode, b.adresse, b.abfrage, b.koerper) == ("POST", BASIS + "/api/belege", {}, {"betrag": 12, "text": "erfundener Text"})


def test_platzhalter_im_pfad(datei):
    assert cs.aufruf(_f("zeigen"), BASIS, {"id": 42}).adresse == BASIS + "/api/belege/42"


@pytest.mark.parametrize("wert", ["x?y=1", "x#y", "a b", "%2e%2e", "a.b", "ä€", "a:b@c"])

def test_ein_wert_im_pfad_kann_die_route_nicht_aendern(datei, wert):
    f = dataclasses.replace(_f("zeigen"), parameter=(cs.Parameter("id", "string", True),))
    adresse = cs.aufruf(f, BASIS, {"id": wert}).adresse
    abschnitte = adresse[len(BASIS):].split("/")
    assert abschnitte[:3] == ["", "api", "belege"] and len(abschnitte) == 4
    assert abschnitte[3] == urllib.parse.quote(wert, safe="").replace(".", "%2E") and "." not in abschnitte[3]
    assert "?" not in adresse[len(BASIS):] and "#" not in adresse[len(BASIS):]


@pytest.mark.parametrize("wert", ["", "x" * 101, ".", "..", "..."])

def test_leerer_zu_langer_oder_reiner_punkt_wert_im_pfad_ist_falsche_form(datei, wert):
    f = dataclasses.replace(_f("zeigen"), parameter=(cs.Parameter("id", "string", True),))
    with pytest.raises(cs.AngabeFehler):
        cs.aufruf(f, BASIS, {"id": wert})


@pytest.mark.parametrize("angaben, grund", [
    ({}, "Angabe fehlt: betrag."), ({"betrag": "12"}, "Angabe hat die falsche Form: betrag."),
    ({"betrag": True}, "Angabe hat die falsche Form: betrag."), ({"betrag": float("nan")}, "Angabe hat die falsche Form: betrag."),
    ({"betrag": 1, "text": 5}, "Angabe hat die falsche Form: text."), ({"betrag": 1, "text": "x" * 501}, "Angabe hat die falsche Form: text."),
    ({"betrag": {"x": 1}}, "Angabe hat die falsche Form: betrag."), (None, "Die Angaben sind kein JSON-Objekt."),
    ("text", "Die Angaben sind kein JSON-Objekt."),
])

def test_falsche_angaben_werden_mit_einem_klaren_satz_abgelehnt(datei, angaben, grund):
    with pytest.raises(cs.AngabeFehler) as fehler:
        cs.aufruf(_f("anlegen"), BASIS, angaben)
    assert fehler.value.grund == grund


def test_ganze_zahl_ist_keine_kommazahl_und_kein_wahrheitswert(datei):
    for falsch in (4.5, True, "4", ""):
        with pytest.raises(cs.AngabeFehler):
            cs.aufruf(_f("zeigen"), BASIS, {"id": falsch})


def test_wahrheitswerte_in_der_abfrage(datei):
    f = dataclasses.replace(_f("liste"), parameter=(cs.Parameter("offen", "boolean", False),))
    assert cs.aufruf(f, BASIS, {"offen": True}).abfrage == {"offen": "true"}


# ── Nachbesserung nach dem Gegenlesen ────────────────────────────────────────────────────

def test_derselbe_platzhalter_zweimal_im_pfad_verwirft_den_eintrag():
    f = {"name": "custom.belege_kosten.zeigen", "writes": False, "methode": "GET", "pfad": "/api/a/{id}/b/{id}",
         "parameter": [{"name": "id", "typ": "integer", "pflicht": True}]}
    assert cs.pruefen({"gehirn": [{**EINTRAG, "capabilities": [f]}]}, host=HOST, lokal_erlaubt=False) == ()


def test_ein_halbes_ersatzzeichen_im_pfadwert_ist_falsche_form(datei):
    f = dataclasses.replace(_f("zeigen"), parameter=(cs.Parameter("id", "string", True),))
    with pytest.raises(cs.AngabeFehler) as fehler:
        cs.aufruf(f, BASIS, {"id": "a\ud800b"})
    assert fehler.value.grund == "Angabe hat die falsche Form: id."


# ── Zweites Gegenlesen ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("wert", ["a/b", "..%2f", "a\\b", "x/../admin"])
def test_ein_schraegstrich_im_pfadwert_ist_falsche_form(datei, wert):
    """Kodiert kaeme er als %2F an; ein Space, der vor dem Zuordnen dekodiert, saehe einen anderen Pfad."""
    f = dataclasses.replace(_f("zeigen"), parameter=(cs.Parameter("id", "string", True),))
    if "/" in wert or "\\" in wert:
        with pytest.raises(cs.AngabeFehler) as fehler:
            cs.aufruf(f, BASIS, {"id": wert})
        assert fehler.value.grund == "Angabe hat die falsche Form: id."
    else:
        assert cs.aufruf(f, BASIS, {"id": wert}).adresse.count("/") == 5


@pytest.mark.parametrize("name, angaben", [("liste", {"monat": "a\ud800b"}), ("anlegen", {"betrag": 1, "text": "a\ud800b"})])
def test_ein_halbes_ersatzzeichen_ist_ueberall_falsche_form(datei, name, angaben):
    """Im Pfad war das behoben, in Abfrage und Koerper nicht: dort hiess es 'nicht erreichbar'."""
    with pytest.raises(cs.AngabeFehler):
        cs.aufruf(_f(name), BASIS, angaben)


def test_adressen_der_custom_spaces_werden_erkannt(datei):
    """Seit der Sicherheitspruefung zaehlt der Port, nicht der Name: 6201 bis 6203 auf jedem Host."""
    for ja in ("http://198.51.100.7:6201/api/belege", "http://198.51.100.7:6203/x", "HTTP://198.51.100.7:6202",
               "198.51.100.7:6201/api", "http://nutzer@198.51.100.7:6201/", "http://203.0.113.9:6201/",
               "http://beispiel.invalid:6202/", "http://[::1]:6203/", "http://2130706433:6201/"):
        assert cs.ist_adresse_eines_custom_space(ja) is True, ja
    for nein in ("http://198.51.100.7:6200/", "http://198.51.100.7:6204/", "http://198.51.100.7/",
                 "https://198.51.100.7/", "http://198.51.100.7:80/api", "http://198.51.100.7/api:6201/"):
        assert cs.ist_adresse_eines_custom_space(nein) is False, nein
    for unsinn in ("", None, 7):
        assert cs.ist_adresse_eines_custom_space(unsinn) is False


def test_ohne_zusatzdatei_ist_keine_adresse_die_eines_custom_space(monkeypatch):
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)
    assert cs.ist_adresse_eines_custom_space("http://198.51.100.7:6201/api/belege") is False
