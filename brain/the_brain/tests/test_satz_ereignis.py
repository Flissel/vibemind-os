"""Ein Ereignis je Satz (Gehirn-Plan Schritt 2a): der Vertrag. Alle Saetze und Titel sind erfunden."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import satz_ereignis as se  # noqa: E402
from core.satz_ereignis import Entscheidung, SatzEreignis  # noqa: E402
from web.routers import introspection as intro  # noqa: E402

SATZ = "Leg eine Notiz zu Thema A an"
TITEL = "Sommerfest Einkauf"

# So schickt der Ideen-Chat heute (Feldnamen wie in der App).
HEUTE = {
    "intent": SATZ, "trace_id": "tr_ab12cd",
    "context": {
        "space": "ideas", "bubble": {"id": "b-17", "title": TITEL},
        "cards": [{"id": "k1", "title": "Getränke", "format": "note", "score": 3},
                  {"id": "k2", "title": "Bühne", "format": "todo", "score": None}],
        "cards_total": 2, "selection": ["k1"], "last_id": "k2", "new_id": "n-9",
        "bubbles": [{"id": "b-17", "title": TITEL}, {"id": "b-18", "title": "Thema B"}],
        "eingabe": "getippt", "trace_id": "tr_ab12cd",
    },
}


def test_heutiger_aufruf_ergibt_ein_volles_ereignis():
    e = SatzEreignis.aus_body(HEUTE, beleg_geprueft=True)
    assert e.hinweise == []
    assert (e.spur, e.satz, e.ort.reiter) == ("tr_ab12cd", SATZ, "ideas")
    assert (e.ort.bubble.id, e.ort.bubble.titel, e.ort.auswahl) == ("b-17", TITEL, ["k1"])
    assert (e.eingabe.art, e.eingabe.beleg_geprueft) == ("getippt", True)
    assert [(k.id, k.titel, k.format, k.punkte) for k in e.im_blick.karten] == [
        ("k1", "Getränke", "note", 3.0), ("k2", "Bühne", "todo", None)]
    assert (e.im_blick.karten_gesamt, e.im_blick.zuletzt_id, e.im_blick.neu_id) == (2, "k2", "n-9")
    assert len(e.im_blick.bubbles) == 2
    assert e.gefuellt() == ["satz", "eingabe", "reiter", "bubble", "auswahl", "karten"]


def test_neue_felder_der_app_werden_gelesen():
    body = {"intent": "Mach weiter", "context": {
        "space": "projects", "sitzung": "s-0a1b2c", "ansicht": "wizard", "vorheriger_reiter": "ideas",
        "eingabe": "gesprochen", "abschrift": "mach mal weiter bitte", "frage_id": "f-3"}}
    e = SatzEreignis.aus_body(body)
    assert e.hinweise == []
    assert (e.sitzung, e.ort.ansicht, e.ort.vorheriger_reiter) == ("s-0a1b2c", "wizard", "ideas")
    assert (e.eingabe.art, e.eingabe.abschrift, e.eingabe.beleg_geprueft) == ("gesprochen", "mach mal weiter bitte", False)
    assert e.im_blick.frage_id == "f-3"
    assert {"sitzung", "abschrift", "ansicht", "vorheriger_reiter"} <= set(e.gefuellt())


def test_sprache_von_heute_kommt_nur_mit_kennung():
    e = SatzEreignis.aus_body({"intent": "Zeig mir die offene Liste", "context": {"trace_id": "sprache-0a1b2c3d"}})
    assert e.spur == "sprache-0a1b2c3d" and e.hinweise == []
    assert e.gefuellt() == ["satz"]              # so blind ist das Gehirn heute bei Sprache
    assert e.eingabe.art == "unbekannt" and e.ort.reiter is None


# ── Blick (EyeTerm, Stufe E3a) ────────────────────────────────────────────

def _mit_blick(blick):
    return SatzEreignis.aus_body({"intent": "Mach das hier zu", "context": {"space": "desktop", "blick": blick}})


def test_blick_wird_gelesen_und_zaehlt_als_wissen():
    e = _mit_blick({"programm": "editor.exe", "monitor": 1, "in_vibemind": False, "alter_ms": 240})
    assert e.hinweise == []
    assert (e.blick.programm, e.blick.monitor, e.blick.in_vibemind, e.blick.alter_ms) == ("editor.exe", 1, False, 240)
    assert "blick" in e.gefuellt()


def test_ohne_blick_bleibt_alles_wie_bisher():
    e = SatzEreignis.aus_body(HEUTE, beleg_geprueft=True)
    assert not e.blick.da() and "blick" not in e.gefuellt() and e.hinweise == []


@pytest.mark.parametrize("blick", [
    {"programm": "editor.exe", "alter_ms": se.MAX_BLICK_ALTER_MS + 1},    # zu alt
    {"programm": "editor.exe"},                                           # Alter fehlt
    {"programm": "editor.exe", "alter_ms": -5},
    {"programm": "editor.exe", "alter_ms": True},
])
def test_alter_oder_unbelegter_blick_zaehlt_nicht(blick):
    e = _mit_blick(blick)
    assert not e.blick.da() and "blick" not in e.gefuellt()
    assert e.hinweise == ["blick.alt"]


@pytest.mark.parametrize("blick", ["editor", 7, ["editor.exe"]])
def test_fremder_blick_wird_weggelassen(blick):
    e = _mit_blick(blick)
    assert not e.blick.da() and e.hinweise == ["blick"] and e.ort.reiter == "desktop"


def test_fenstertitel_als_programm_kommt_nicht_durch():
    # Ein Titel hat Leerzeichen und ist keine Kennung; ein Feld "titel" kennt der Vertrag nicht.
    e = _mit_blick({"programm": "Angebot Firma A - Textprogramm", "titel": "Angebot Firma A",
                    "x": 812, "y": 440, "in_vibemind": False, "alter_ms": 10})
    assert e.blick.programm is None and e.hinweise == ["blick.programm"]
    assert e.blick.da()                                   # in_vibemind bleibt als Wissen
    assert "Angebot" not in e.model_dump_json()
    assert set(e.blick.model_dump()) == {"programm", "monitor", "in_vibemind", "alter_ms", "element"}


def test_blick_ohne_text_nennt_das_programm_nicht():
    e = _mit_blick({"programm": "editor.exe", "monitor": 0, "in_vibemind": True, "alter_ms": 90})
    kurz = e.ohne_text()
    assert kurz["blick"] == {"programm": True, "monitor": 0, "in_vibemind": True, "alter_ms": 90,
                             "element": False}
    assert "editor" not in json.dumps(kurz)


# ── Element unter dem Blick (EyeTerm, Stufe E3b) ──────────────────────────

_ELEMENT = {"art": "button", "x": -1200, "y": 300, "breite": 96, "hoehe": 32, "abstand": 0}


def _mit_element(element, **blick):
    return _mit_blick({"programm": "editor.exe", "in_vibemind": False, "alter_ms": 90,
                       "element": element, **blick})


def test_element_wird_mit_art_und_rechteck_gelesen():
    e = _mit_element(_ELEMENT)
    assert e.hinweise == []
    assert e.blick.element.model_dump() == _ELEMENT          # auch links vom ersten Monitor
    assert "blick_element" in e.gefuellt() and "blick" in e.gefuellt()


def test_name_und_text_des_elements_kennt_der_vertrag_nicht():
    e = _mit_element({**_ELEMENT, "name": "Angebot Firma A senden", "text": "Sehr geehrte",
                      "automation_id": "btnSenden"})
    assert set(e.blick.element.model_dump()) == {"art", "x", "y", "breite", "hoehe", "abstand"}
    for wort in ("Angebot", "Firma", "geehrte", "btnSenden"):
        assert wort not in e.model_dump_json()


@pytest.mark.parametrize("element", [
    "button", 7, ["button"],                                  # kein Objekt
    {"art": "button"},                                        # ohne Rechteck
    {**_ELEMENT, "art": "Schaltflaeche Senden an Firma A"},   # ein Name statt einer Art
    {**_ELEMENT, "breite": 0}, {**_ELEMENT, "hoehe": -4}, {**_ELEMENT, "x": "links"},
])
def test_unvollstaendiges_element_zaehlt_nicht_der_blick_bleibt(element):
    e = _mit_element(element)
    assert e.blick.element is None and e.hinweise == ["blick.element"]
    assert e.blick.programm == "editor.exe" and "blick_element" not in e.gefuellt()
    assert "Firma" not in e.model_dump_json()


def test_element_ohne_frischen_blick_zaehlt_nicht():
    e = _mit_element(_ELEMENT, alter_ms=se.MAX_BLICK_ALTER_MS + 1)
    assert e.blick.element is None and not e.blick.da() and e.hinweise == ["blick.alt"]


def test_element_steht_ohne_text_und_am_eintrag_nur_als_ja_oder_wort():
    from core.entscheidung_graph import wusste_aus
    e = _mit_element(_ELEMENT)
    assert e.ohne_text()["blick"]["element"] is True
    w = wusste_aus(e)
    assert "blick_element" in w["wusste"]
    for wort in ("button", "1200", "96"):
        assert wort not in json.dumps(w) and wort not in json.dumps(e.ohne_text()["blick"])


def test_blick_steht_am_eintrag_nur_als_wort():
    from core.entscheidung_graph import wusste_aus
    e = _mit_blick({"programm": "editor.exe", "in_vibemind": False, "alter_ms": 90})
    w = wusste_aus(e)
    assert "blick" in w["wusste"] and "editor" not in json.dumps(w)


@pytest.mark.parametrize("body", [None, "", 7, [], {}, {"context": None}])
def test_leerer_oder_fremder_body_wirft_nie(body):
    e = SatzEreignis.aus_body(body)
    assert isinstance(e, SatzEreignis) and e.satz is None
    assert e.schema_ == se.SCHEMA


def test_kaputte_felder_werden_weggelassen_und_vermerkt():
    body = {"intent": 12345, "trace_id": "hat leer zeichen", "context": {
        "space": "kein gültiger name!", "bubble": "nur text", "cards": "keine liste",
        "selection": "k1", "bubbles": {"a": 1}, "eingabe": "geschrien", "sitzung": ["x"],
        "ansicht": 3.5, "cards_total": "viele"}}
    e = SatzEreignis.aus_body(body)
    assert e.hinweise == sorted(["satz", "spur", "sitzung", "ort.reiter", "ort.ansicht", "ort.bubble",
                                 "ort.auswahl", "im_blick.karten", "im_blick.bubbles", "eingabe.art"])
    assert (e.satz, e.spur, e.ort.reiter, e.ort.bubble, e.eingabe.art) == (None, None, None, None, "unbekannt")
    assert e.im_blick.karten == [] and e.im_blick.karten_gesamt is None


def test_ein_kaputtes_feld_laesst_den_rest_stehen():
    body = json.loads(json.dumps(HEUTE))
    body["context"]["bubble"] = 42
    e = SatzEreignis.aus_body(body)
    assert e.hinweise == ["ort.bubble"]
    assert e.ort.reiter == "ideas" and e.ort.bubble is None and len(e.im_blick.karten) == 2


def test_zu_lange_texte_und_listen_werden_gekappt():
    body = {"intent": "a" * 5000, "context": {
        "space": "ideas", "bubble": {"id": "b1", "title": "t" * 2000},
        "cards": [{"id": f"k{i}", "title": "Karte"} for i in range(300)],
        "bubbles": [{"id": f"b{i}", "title": "Bubble"} for i in range(500)],
        "selection": [f"k{i}" for i in range(200)], "abschrift": "w" * 5000}}
    e = SatzEreignis.aus_body(body)
    assert len(e.satz) == se.MAX_SATZ and len(e.ort.bubble.titel) == se.MAX_TITEL
    assert len(e.im_blick.karten) == se.MAX_KARTEN and len(e.im_blick.bubbles) == se.MAX_BUBBLES
    assert len(e.ort.auswahl) == se.MAX_AUSWAHL and len(e.eingabe.abschrift) == se.MAX_SATZ
    assert e.hinweise == []


def test_kennungen_nehmen_zahlen_und_weisen_text_mit_leerzeichen_ab():
    e = SatzEreignis.aus_body({"context": {"space": "ideas", "selection": ["k1", 5, "nicht ok!", None, True]}})
    assert e.ort.auswahl == ["k1", "5"]


def test_unbekannte_felder_werden_uebergangen():
    body = json.loads(json.dumps(HEUTE))
    body["context"]["ganz_neu"] = {"x": 1}
    body["noch_was"] = 3
    assert SatzEreignis.aus_body(body).hinweise == []


def test_fassung_ohne_text_traegt_nur_kennungen_und_zahlen():
    body = json.loads(json.dumps(HEUTE))
    body["context"].update({"eingabe": "gesprochen", "abschrift": "leg mal eine Notiz an zu Thema A"})
    e = SatzEreignis.aus_body(body)
    kurz = e.ohne_text()
    roh = json.dumps(kurz, ensure_ascii=False)
    for inhalt in (SATZ, TITEL, "Getränke", "Bühne", "Thema B", "leg mal eine Notiz"):
        assert inhalt not in roh, inhalt
    assert kurz["satz_laenge"] == len(SATZ)
    assert kurz["ort"] == {"reiter": "ideas", "ansicht": None, "vorheriger_reiter": None, "bubble": True, "auswahl": 1}
    assert kurz["im_blick"] == {"karten": 2, "karten_gesamt": 2, "bubbles": 2}
    assert kurz["eingabe"] == {"art": "gesprochen", "beleg_geprueft": False, "abschrift": True}
    assert kurz["gefuellt"] == e.gefuellt()


def test_ereignis_haelt_was_das_gehirn_ergaenzt():
    e = SatzEreignis.aus_body(HEUTE)
    e.kandidaten = [se.Kandidat(quelle="weiche", bereich="ideas", faehigkeit="idea.create", punkte=0.81, rang=1),
                    se.Kandidat(quelle="muster", bereich="sales", faehigkeit="sales.auftrag_lesen")]
    e.verlauf = [se.VerlaufEintrag(spur="tr_vorher", vor_s=42.0, weg="ideen-fest", bereich="ideas", ausgang="erledigt")]
    e.offen = se.Offen(rueckfrage="loeschen", auftraege={"projects": 1})
    assert {"verlauf", "kandidaten", "offen"} <= set(e.gefuellt())
    kurz = e.ohne_text()
    assert kurz["kandidaten"][0] == {"quelle": "weiche", "bereich": "ideas", "faehigkeit": "idea.create",
                                     "punkte": 0.81, "rang": 1}
    assert kurz["offen"] == {"rueckfrage": "loeschen", "auftraege": {"projects": 1}}
    # und geht verlustfrei durch JSON (so wird es spaeter gespeichert)
    wieder = SatzEreignis.model_validate_json(e.model_dump_json(by_alias=True))
    assert wieder == e


# ── Art der Eingabe (Schritt 2b) ──────────────────────────────────────────

@pytest.mark.parametrize("kontext, art", [
    ({"eingabe_art": "gesprochen"}, "gesprochen"),
    ({"eingabe_art": "knopf"}, "knopf"),
    ({"eingabe_art": "getippt", "eingabe": "getippt"}, "getippt"),
    ({"eingabe": "getippt"}, "getippt"),                  # App von heute, ohne eingabe_art
    ({"eingabe_art": "gesprochen", "eingabe": "getippt"}, "gesprochen"),
    ({}, "unbekannt"),
])
def test_art_der_eingabe(kontext, art):
    e = SatzEreignis.aus_body({"intent": "Mach weiter", "context": {"space": "ideas", **kontext}})
    assert e.eingabe.art == art and e.hinweise == []


def test_unbekannte_art_wird_vermerkt():
    e = SatzEreignis.aus_body({"intent": "Mach weiter", "context": {"eingabe_art": "geschrien"}})
    assert e.eingabe.art == "unbekannt" and e.hinweise == ["eingabe.art"]


# ── Beispiele der App (Schritt 2b-4) ──────────────────────────────────────

def _beispiele():
    datei = se.SCHEMA_DATEI.parent / "kontext_beispiele.v1.json"
    return json.loads(datei.read_text(encoding="utf-8"))["beispiele"]


@pytest.mark.parametrize("beispiel", _beispiele(), ids=lambda b: b["name"])
def test_kontext_der_app_ergibt_ein_ereignis_ohne_vermerk(beispiel):
    """Dieselbe Datei liegt in der App (voice: electron-app/vertrag/); dort prueft ein Test, dass
    die App genau diese Kontexte baut. Hier: Das Gehirn liest jeden davon vollstaendig."""
    e = SatzEreignis.aus_body({"context": beispiel["context"]})
    assert e.hinweise == []
    assert e.gefuellt() == beispiel["gefuellt"]
    assert e.eingabe.art == beispiel["eingabe_art"]
    assert e.sitzung == beispiel["context"]["sitzung"]


def test_beispiele_decken_getippt_und_gesprochen_ab():
    arten = {b["eingabe_art"] for b in _beispiele()}
    assert {"getippt", "gesprochen"} <= arten


# ── Was das Gehirn wusste (Schritt 2b-0) ──────────────────────────────────

def test_wusste_aus_dem_ereignis_traegt_nur_feldnamen():
    from core import entscheidung_graph as eg

    body = json.loads(json.dumps(HEUTE))
    body["context"]["bubble"] = 42                       # kaputtes Feld -> Hinweis
    w = eg.wusste_aus(SatzEreignis.aus_body(body))
    assert w == {"wusste": ["satz", "eingabe", "reiter", "auswahl", "karten"], "eingabe_art": "getippt",
                 "kontext_hinweise": ["ort.bubble"]}
    assert eg.wusste_aus(None) == {"wusste": None, "eingabe_art": None, "kontext_hinweise": None}
    assert eg.wusste_aus("kaputt")["wusste"] is None


def test_satz_haelt_fest_was_das_gehirn_wusste(monkeypatch, tmp_path):
    """Ende zu Ende ueber den Satz-Endpunkt: der Eintrag fuer den Graphen traegt die Feldnamen,
    die Antwort an die App bleibt unveraendert."""
    from types import SimpleNamespace

    from fastapi.responses import JSONResponse

    from core import decision_graph as dgmod
    from core import entscheidung_graph as eg
    from core.plan_executor import PlanRecorder

    monkeypatch.setenv("ENTSCHEIDUNG_GRAPH", "1")
    monkeypatch.setattr(dgmod, "ENABLED", False)
    eg._SCHREIBER.clear()
    dg = dgmod.DecisionGraph()

    async def ablauf(request):
        return JSONResponse({"ok": True, "trace_id": "tr_ab12cd", "plan_id": "ideen_1764000000000",
                             "space": "ideas", "final_text": "Notiert.", "executed": {}})

    monkeypatch.setattr(intro, "_multihop_execute", ablauf)
    app = FastAPI()
    app.include_router(intro.router)
    app.state.plan_executor = SimpleNamespace(recorder=PlanRecorder(path=tmp_path / "h.jsonl"))
    app.state.decision_graph = dg
    body = json.loads(json.dumps(HEUTE))
    body["context"].update({"eingabe_art": "gesprochen", "sitzung": "s-0a1b2c", "ansicht": "bubble"})
    antwort = TestClient(app).post("/api/multihop/execute", json=body)
    assert antwort.json()["final_text"] == "Notiert."
    assert "wusste" not in antwort.json()
    assert eg.schreiber_fuer(dg).warten(2.0)
    eg._SCHREIBER.clear()

    ent = next(n["data"] for n in dg.query_subgraph(50, 0.05)["nodes"] if n["data"]["type"] == "entscheidung")
    assert ent["eingabe_art"] == "gesprochen"
    assert {"satz", "sitzung", "reiter", "ansicht", "bubble", "karten", "auswahl", "eingabe"} <= set(ent["wusste"])
    assert ent["kontext_hinweise"] == []
    # auch ohne Text gehen die Feldnamen hinaus, und nichts vom Inhalt
    sicher = intro._ohne_text(dg.query_subgraph(50, 0.05))
    kurz = next(n["data"] for n in sicher["nodes"] if n["data"]["type"] == "entscheidung")
    assert kurz["wusste"] == ent["wusste"] and kurz["eingabe_art"] == "gesprochen"
    assert SATZ not in str(sicher) and TITEL not in str(sicher)


def test_alter_satz_ohne_ereignis_gilt_als_nicht_erfasst():
    from core import decision_graph as dgmod

    nodes, edges = [], []
    dgmod.DecisionGraph._entscheidung_teil(
        [{"eid": "ent_aa11bb22", "trace_id": "aa11bb22", "weg": "hoeflichkeit", "stufe": "hoeflichkeit", "ts": 1.0}],
        nodes, edges)
    ent = next(n["data"] for n in nodes if n["data"]["type"] == "entscheidung")
    assert ent["wusste"] is None and ent["eingabe_art"] is None


# ── Entscheidung ──────────────────────────────────────────────────────────

def test_entscheidung_aus_dem_heutigen_eintrag():
    fest = Entscheidung.aus_eintrag({"trace_id": "tr_ab12cd", "weg": "plan-executor", "stufe": "ideen-fest",
                                     "ok": True, "bereich": "ideas", "faehigkeit": "idea.create", "dauer_ms": 812.4})
    assert (fest.bahn, fest.etage, fest.ausgang, fest.dauer_ms) == ("schnell", "muster", "erledigt", 812)
    assert (fest.sicherheit, fest.begruendung, fest.agent, fest.risiko) == (None, None, None, None)
    planer = Entscheidung.aus_eintrag({"trace_id": "tr_x", "weg": "plan-executor", "stufe": "planer", "ok": False})
    assert (planer.bahn, planer.etage, planer.ausgang) == ("gruendlich", "planung", "fehler")


@pytest.mark.parametrize("eintrag", [None, "kaputt", {}, {"dauer_ms": "lang", "ok": "ja"}])
def test_entscheidung_wirft_nie(eintrag):
    assert isinstance(Entscheidung.aus_eintrag(eintrag), Entscheidung)


def test_entscheidung_prueft_sicherheit_und_risiko():
    assert Entscheidung(sicherheit=0.9, risiko="umkehrbar").risiko == "umkehrbar"
    with pytest.raises(Exception):
        Entscheidung(sicherheit=1.7)
    with pytest.raises(Exception):
        Entscheidung(risiko="egal")


# ── Schema ────────────────────────────────────────────────────────────────

def test_schema_datei_passt_zu_den_modellen():
    """Die Datei fuer die App darf nicht von den Modellen abweichen. Neu schreiben mit:
    python -m core.satz_ereignis (im Ordner brain/the_brain)."""
    assert se.SCHEMA_DATEI.is_file()
    assert se.SCHEMA_DATEI.read_text(encoding="utf-8") == se.schema_text()


def test_schema_nennt_die_felder_des_vertrags():
    s = se.schema()
    assert s["schema"] == "vibemind.satz.v1"
    assert {"schema", "spur", "sitzung", "satz", "eingabe", "ort", "im_blick", "kandidaten", "hinweise"} <= set(
        s["ereignis"]["properties"])
    assert {"bereich", "agent", "faehigkeit", "bahn", "sicherheit", "begruendung", "risiko"} <= set(
        s["entscheidung"]["properties"])


def test_abruf_liefert_das_schema():
    app = FastAPI()
    app.include_router(intro.router)
    r = TestClient(app).get("/api/satz/schema")
    assert r.status_code == 200 and r.json() == json.loads(se.schema_text())


def test_beispiele_im_schema_und_test_sind_erfunden():
    """Im Vertrag stehen keine Inhalte, nur Feldnamen und Beschreibungen."""
    roh = se.SCHEMA_DATEI.read_text(encoding="utf-8")
    assert SATZ not in roh and TITEL not in roh
