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
