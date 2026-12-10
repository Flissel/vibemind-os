"""Kaestchen je Unterlage, Stilprofil und Marken-Schalter ueber die API (Plan 2026-12-10 Unterlagen als Stilvorlage,
Task 6): Meldung des Arbeiters, Liste mit Kaestchen und Kurzfassung, umhaken, Schalter, "Stilprofil neu erstellen".
Falsche DB und Ablage wie test_marke_unterlagen_api (Fixture umg); dazu EIN Live-Test der Abfragen gegen einen
Wegwerf-Postgres (nur mit MARKETING_TEST_PG_BIN, nie gegen eine echte Datenbank). Nur erfundene Daten."""
import json
import os
import re
from pathlib import Path

import pytest

from spaces.marketing.api import marke
from spaces.marketing.api.pult import lit
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres
from spaces.marketing.tests.test_marke_unterlagen_api import (AUFTRAG, H, HB, PDF_PLATTE, PNG_PLATTE, U1, U2,
                                                             _db_fehler, umg)  # noqa: F401 - umg ist die Fixture
from spaces.marketing.tests import test_migration_113 as m113

U3 = "77777777-7777-7777-7777-777777777777"
FREMD_PLATTE = "unt-" + "b" * 32 + ".pdf"

TEIL = {"folien": {"grund_art": "hell", "titel_lage": "oben_links"}, "ton": "sachlich, duzt", "hooks": 4,
        "fakten": 18, "bilder": 9, "avatar": False}


def _zeile(id_=U1, anzeige="leitfaden.pdf", art="pdf", zwecke=(), von="", frage=None, teil=None):
    """Zeile der Liste, wie die Datenbank sie liefert (teil = Teil der Kurzfassung zum Dateinamen, sonst None)."""
    return {"id": id_, "anzeigename": anzeige, "art": art, "groesse": 1234, "angelegt_am": "2026-12-10 10:00:00+01",
            "angelegt_von": "Anna", "gegeben_am": None, "zwecke": list(zwecke), "zwecke_von": von, "frage": frage,
            "teil": teil}


def _spiegel(aktiv=True, erstellt="2026-12-10T09:00:00", hinweise=(), hat=True):
    return [{"stil_aktiv": aktiv, "erstellt_am": erstellt, "hinweise": None if hinweise is None else list(hinweise),
             "hat_stil": hat}]


# ─── Meldung des Arbeiters ──────────────────────────────────────────────


def _melden(c, koerper=None, kopf=HB):
    koerper = koerper if koerper is not None else {
        "mandant": "blumen", "stil": {"erstellt_am": "2026-12-10T09:00:00", "teile": {PDF_PLATTE: TEIL},
                                      "hinweise": []},
        "zwecke": [{"dateiname": PDF_PLATTE, "zwecke": ["ton", "hooks"], "frage": None}]}
    return c.post("/api/marke/arbeiter/stil", headers=kopf, json=koerper)


def test_arbeiter_stil_ohne_schluessel_401(umg):
    f, _, c = umg
    for kopf in ({}, {"X-Bild-Key": "falsch"}, H):
        assert _melden(c, kopf=kopf).status_code == 401
        assert c.get("/api/marke/arbeiter/unterlagen_namen?mandant=blumen", headers=kopf).status_code == 401
    assert f.sql == []


def test_arbeiter_stil_meldet(umg):
    f, _, c = umg
    f.antworten.append([{"n": 1}])
    r = _melden(c)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "zwecke": 1}
    assert len(f.sql) == 1
    stil = {"erstellt_am": "2026-12-10T09:00:00", "teile": {PDF_PLATTE: TEIL}, "hinweise": []}
    zwecke = [{"dateiname": PDF_PLATTE, "zwecke": ["ton", "hooks"], "frage": None}]
    assert f.sql[0] == (f"SELECT marketing.pult_marke_stil_melden('blumen', "
                        f"{lit(json.dumps(stil, ensure_ascii=False))}::jsonb, "
                        f"{lit(json.dumps(zwecke, ensure_ascii=False))}::jsonb) AS n")


def test_arbeiter_stil_zu_gross(umg):
    """Gleicher Status wie arbeiter_spiegeln bei zu grossem Koerper (413, _json_gekappt)."""
    f, _, c = umg
    gross = {"mandant": "blumen", "stil": {"hinweise": ["x" * marke.STIL_KOERPER_MAX]}, "zwecke": []}
    r = _melden(c, gross)
    assert r.status_code == 413
    spiegel = c.post("/api/marke/arbeiter/spiegeln", headers=HB,
                     json={"mandant": "blumen", "gestalt": {"x": "y" * marke.SPIEGEL_KOERPER_MAX}, "stand": ""})
    assert spiegel.status_code == r.status_code
    assert f.sql == []


@pytest.mark.parametrize("zwecke", [
    [{"dateiname": "../geheim.pdf", "zwecke": ["ton"], "frage": None}],
    [{"dateiname": "unt-zzz.pdf", "zwecke": ["ton"], "frage": None}],
    [{"dateiname": PDF_PLATTE + ".exe", "zwecke": [], "frage": None}],
    [{"dateiname": 5, "zwecke": [], "frage": None}],
    [{"zwecke": ["ton"]}],
    ["kein-objekt"],
    "keine-liste",
    [{"dateiname": PDF_PLATTE, "zwecke": "ton", "frage": None}],
    [{"dateiname": PDF_PLATTE, "zwecke": [5], "frage": None}],
    [{"dateiname": PDF_PLATTE, "zwecke": [], "frage": 5}],
], ids=["pfad", "kein_hash", "endung", "zahl", "ohne", "kein_objekt", "keine_liste", "zwecke_text", "zwecke_zahl",
        "frage_zahl"])
def test_arbeiter_stil_falscher_dateiname_422(umg, zwecke):
    f, _, c = umg
    r = _melden(c, {"mandant": "blumen", "stil": {"teile": {}}, "zwecke": zwecke})
    assert r.status_code == 422
    assert f.sql == []


def test_arbeiter_stil_falsche_form_und_saetze_der_datenbank(umg):
    f, _, c = umg
    assert _melden(c, {"mandant": "blumen", "stil": [], "zwecke": []}).status_code == 422
    assert _melden(c, {"mandant": "../x", "stil": {}, "zwecke": []}).status_code == 422
    assert f.sql == []
    for satz in ("Diese Marke gibt es nicht.", "Das Stilprofil muss ein Objekt sein."):
        f.fehler.append(_db_fehler(satz))
        r = _melden(c, {"mandant": "blumen", "stil": {}, "zwecke": []})
        assert r.status_code == 422 and r.json()["detail"] == satz
    f.fehler.append(RuntimeError("db weg"))
    assert _melden(c, {"mandant": "blumen", "stil": {}, "zwecke": []}).status_code == 503


def test_arbeiter_unterlagen_namen(umg):
    f, _, c = umg
    f.antworten.append([{"dateiname": PDF_PLATTE}, {"dateiname": PNG_PLATTE}, {"dateiname": "kaputt"}])
    r = c.get("/api/marke/arbeiter/unterlagen_namen?mandant=blumen", headers=HB)
    assert r.status_code == 200, r.text
    assert r.json() == {"namen": [PDF_PLATTE, PNG_PLATTE]}
    assert "FROM marketing.marken_unterlagen WHERE mandant = 'blumen'" in f.sql[0]
    assert c.get("/api/marke/arbeiter/unterlagen_namen?mandant=../x", headers=HB).status_code == 422
    assert c.get("/api/marke/arbeiter/unterlagen_namen", headers=HB).status_code == 422
    assert len(f.sql) == 1


# ─── Liste mit Kaestchen und Stilprofil ─────────────────────────────────


def test_liste_mit_zwecken_und_stil(umg):
    f, _, c = umg
    f.antworten += [[_zeile(zwecke=["ton", "hooks"], von="assistent", frage="Gilt das auch für Videos?", teil=TEIL),
                     _zeile(U2, "figur.png", "bild", zwecke=["avatar"], von="betreiber")],
                    _spiegel(hinweise=["Ein Hinweis."])]
    r = c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H)
    assert r.status_code == 200, r.text
    aus = r.json()
    erst, zweit = aus["unterlagen"]
    assert (erst["zwecke"], erst["zwecke_von"], erst["frage"]) == (["ton", "hooks"], "assistent",
                                                                    "Gilt das auch für Videos?")
    assert (zweit["zwecke"], zweit["zwecke_von"], zweit["frage"]) == (["avatar"], "betreiber", None)
    assert "teil" not in erst
    assert aus["stil"] == {"kurz": {"erstellt_am": "2026-12-10T09:00:00", "teile": {U1: TEIL},
                                    "hinweise": ["Ein Hinweis."]},
                           "aktiv": True, "veraltet": ["figur.png"]}
    assert PDF_PLATTE not in r.text and "dateiname" not in r.text
    assert len(f.sql) == 2 and "FROM marketing.marken_spiegel WHERE mandant = 'blumen'" in f.sql[1]


def test_liste_ohne_spiegel_und_ohne_stil(umg):
    """Fehlt die Zeile in marken_spiegel: Schalter an, keine Kurzfassung. Eine Zeile ohne stil (nur der Schalter,
    von pult_stil_aktiv angelegt): keine Kurzfassung, der Schalter wie gespeichert."""
    f, _, c = umg
    f.antworten += [[_zeile()], []]
    aus = c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H).json()
    assert aus["stil"] == {"kurz": None, "aktiv": True, "veraltet": []}
    assert aus["unterlagen"][0]["zwecke"] == [] and aus["unterlagen"][0]["zwecke_von"] == ""
    for aus_wert in (False, "f", "false"):
        f.antworten += [[_zeile(zwecke=["ton"])], _spiegel(aktiv=aus_wert, erstellt=None, hinweise=None, hat=None)]
        aus = c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H).json()
        assert aus["stil"] == {"kurz": None, "aktiv": False, "veraltet": ["leitfaden.pdf"]}


def test_veraltet_ohne_entfernte(umg):
    """veraltet = Unterlagen mit Kaestchen ohne Teil. Teile entfernter Unterlagen kommen gar nicht erst an (die Liste
    fragt den Teil je vorhandener Unterlage ab); Hinweise nennen nie einen Plattennamen."""
    f, _, c = umg
    f.antworten += [[_zeile(U1, "alt.pdf", zwecke=["ton"], teil=TEIL),
                     _zeile(U2, "neu.pdf", zwecke=["inhalt"]),
                     _zeile(U3, "ohne.txt", "text")],
                    _spiegel(hinweise=[f"{FREMD_PLATTE}: kein lesbarer Inhalt.", 5])]
    r = c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H)
    stil = r.json()["stil"]
    assert stil["veraltet"] == ["neu.pdf"]
    assert stil["kurz"]["teile"] == {U1: TEIL}
    assert stil["kurz"]["hinweise"] == ["eine Unterlage: kein lesbarer Inhalt."]
    assert FREMD_PLATTE not in r.text
    # der Teil je Unterlage kommt aus marken_spiegel.stil->'teile' unter ihrem Dateinamen
    assert "stil->'teile'->u.dateiname" in f.sql[0]


def test_liste_frage_ohne_plattennamen(umg):
    """Zweite Verteidigungslinie: eine frage mit Plattennamen (der Arbeiter ersetzt ihn schon) erreicht die Seite nie
    damit, wie die Hinweise der Kurzfassung."""
    f, _, c = umg
    f.antworten += [[_zeile(zwecke=["ton"], von="assistent", frage=f"Ist {FREMD_PLATTE} euer Ton?")], _spiegel()]
    r = c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H)
    assert r.json()["unterlagen"][0]["frage"] == "Ist eine Unterlage euer Ton?"
    assert FREMD_PLATTE not in r.text


def test_liste_teil_nur_bekannte_felder(umg):
    f, _, c = umg
    f.antworten += [[_zeile(zwecke=["ton"], teil={**TEIL, "datei": "bilder/x.png", "folien": "kaputt"}),
                     _zeile(U2, "b.pdf", zwecke=["ton"], teil="kein-objekt")], _spiegel()]
    stil = c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H).json()["stil"]
    assert stil["kurz"]["teile"] == {U1: {**TEIL, "folien": {}}}
    assert stil["veraltet"] == ["b.pdf"]


# ─── Umhaken ────────────────────────────────────────────────────────────


def _zwecke(c, zwecke, id_=U1, mandant="blumen", von="Anna"):
    return c.post("/api/pult/marke/unterlagen/zwecke", headers=H,
                  json={"mandant": mandant, "id": id_, "zwecke": zwecke, "von": von})


def test_zwecke_setzt(umg):
    f, _, c = umg
    f.antworten.append([{"ok": True}])
    r = _zwecke(c, ["ton", "hooks"])
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert f.sql == [f"SELECT marketing.pult_unterlage_zwecke('blumen', '{U1}'::uuid, ARRAY['ton', 'hooks']::text[], "
                     "'Anna') AS ok"]
    f.antworten.append([{"ok": "t"}])
    assert _zwecke(c, []).status_code == 200
    assert "ARRAY[]::text[]" in f.sql[-1]


def test_zwecke_unbekannt_422(umg):
    f, _, c = umg
    for satz in ("Unbekanntes Kästchen.", "Avatar geht nur bei Bildern."):
        f.fehler.append(_db_fehler(satz))
        r = _zwecke(c, ["fantasie"] if satz.startswith("Unb") else ["avatar"])
        assert r.status_code == 422 and r.json()["detail"] == satz
    n = len(f.sql)
    for falsch in ("ton", None, [5], [None], ["x" * 100], ["ton"] * 50):
        r = _zwecke(c, falsch)
        assert r.status_code == 422 and r.json()["detail"] == marke.KAESTCHEN_UNBEKANNT
    assert _zwecke(c, ["ton"], von="").status_code == 422
    assert _zwecke(c, ["ton"], mandant="../x").status_code == 422
    assert len(f.sql) == n


def test_zwecke_fremde_unterlage_404(umg):
    f, _, c = umg
    for ergebnis in (False, "f"):
        f.antworten.append([{"ok": ergebnis}])
        r = _zwecke(c, ["ton"], mandant="werkstatt")
        assert r.status_code == 404 and r.json()["detail"] == marke.UNTERLAGE_UNBEKANNT
    n = len(f.sql)
    for boese in ("x", "", None, 5):
        assert _zwecke(c, ["ton"], id_=boese).status_code == 404
    assert len(f.sql) == n
    f.antworten.append([])
    assert _zwecke(c, ["ton"]).status_code == 503


# ─── Schalter ───────────────────────────────────────────────────────────


def _schalter(c, aktiv, mandant="blumen", von="Anna"):
    return c.post("/api/pult/marke/stil/aktiv", headers=H, json={"mandant": mandant, "aktiv": aktiv, "von": von})


def test_stil_aktiv_aus(umg):
    f, _, c = umg
    f.antworten.append([{"ok": True}])
    r = _schalter(c, False)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert f.sql == ["SELECT marketing.pult_stil_aktiv('blumen', false) AS ok"]
    f.antworten.append([{"ok": True}])
    assert _schalter(c, True).status_code == 200
    assert f.sql[-1] == "SELECT marketing.pult_stil_aktiv('blumen', true) AS ok"


def test_stil_aktiv_unbekannte_marke_und_falsche_form(umg):
    f, _, c = umg
    f.antworten.append([{"ok": False}])
    r = _schalter(c, False, mandant="werkstatt")
    assert r.status_code == 404 and r.json()["detail"] == "Unbekannter Mandant"
    n = len(f.sql)
    for falsch in (None, "false", 0, 1, []):
        r = _schalter(c, falsch)
        assert r.status_code == 422 and r.json()["detail"] == marke.SCHALTER_FEHLT
    assert _schalter(c, True, von="").status_code == 422
    assert len(f.sql) == n
    f.fehler.append(_db_fehler("Der Schalter braucht an oder aus."))
    r = _schalter(c, True)
    assert r.status_code == 422 and r.json()["detail"] == "Der Schalter braucht an oder aus."


# ─── Stilprofil neu erstellen ───────────────────────────────────────────


def _neu(c, mandant="blumen", von="Anna"):
    return c.post("/api/pult/marke/stil/neu", headers=H, json={"mandant": mandant, "von": von})


def test_stil_neu_ohne_kaestchen_422(umg):
    f, _, c = umg
    f.antworten.append([])
    r = _neu(c)
    assert r.status_code == 422 and r.json()["detail"] == marke.STIL_KEINE
    assert len(f.sql) == 1 and not any("pult_unterlagen_geben" in s for s in f.sql)
    assert "cardinality(zwecke) > 0" in f.sql[0]


def test_stil_neu_waehlt_ohne_teil_zuerst(umg, monkeypatch):
    f, _, c = umg
    geprueft = []
    echt = marke._nachricht_und_kontext
    monkeypatch.setattr(marke, "_nachricht_und_kontext", lambda p: geprueft.append(p) or echt(p))
    f.antworten += [[{"id": U2}, {"id": U1}],
                    [{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf", "anzeigename": "alt.pdf"},
                     {"id": U2, "dateiname": PNG_PLATTE, "art": "bild", "anzeigename": "neu.png"}],
                    [{"ergebnis": AUFTRAG}]]
    r = _neu(c)
    assert r.status_code == 200, r.text
    assert r.json() == {"auftrag": AUFTRAG}
    auswahl = f.sql[0]
    # zuerst die ohne Teil im Stilprofil (false vor true), dann die neuesten; hoechstens je Lauf
    assert "WHERE mandant = 'blumen' AND cardinality(zwecke) > 0" in auswahl
    assert re.search(r"ORDER BY coalesce\(jsonb_typeof\(.*\) = 'object', false\), angelegt_am DESC, id", auswahl)
    assert auswahl.endswith(f"LIMIT {marke.ANHAENGE_MAX}")
    assert geprueft[0]["nachricht"] == marke.STILPROFIL_AUFTRAG
    assert [a["name"] for a in geprueft[0]["kontext"]["anhaenge"]] == [PNG_PLATTE, PDF_PLATTE]
    assert f.sql[2] == (f"SELECT marketing.pult_unterlagen_geben('blumen', ARRAY['{U2}'::uuid, '{U1}'::uuid]::uuid[], "
                        f"{lit(marke.STILPROFIL_AUFTRAG)}) AS ergebnis")


def test_stil_neu_falsche_eingaben_und_ablage(umg, monkeypatch):
    f, _, c = umg
    assert _neu(c, von="").status_code == 422
    assert _neu(c, mandant="../x").status_code == 422
    monkeypatch.delenv("MARKETING_FIRMEN_ABLAGE")
    r = _neu(c)
    assert r.status_code == 422 and r.json()["detail"] == marke.UNTERLAGEN_ABLAGE_FEHLT
    assert f.sql == []


def test_stil_neu_assistent_arbeitet_422(umg):
    f, _, c = umg
    f.antworten += [[{"id": U1}], [{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf", "anzeigename": "a.pdf"}]]
    f.fehler += [None, None, _db_fehler("Der Assistent arbeitet gerade")]
    r = _neu(c)
    assert r.status_code == 422 and r.json()["detail"] == "Der Assistent arbeitet gerade"


@pytest.mark.parametrize("methode,pfad", [("post", "/api/pult/marke/unterlagen/zwecke"),
                                          ("post", "/api/pult/marke/stil/aktiv"),
                                          ("post", "/api/pult/marke/stil/neu")])
def test_pult_routen_ohne_schluessel_401(umg, methode, pfad):
    f, _, c = umg
    body = {"mandant": "blumen", "id": U1, "zwecke": ["ton"], "aktiv": True, "von": "Anna"}
    for kopf in ({}, {"X-Pult-Key": "falsch"}, HB):
        assert c.post(pfad, headers=kopf, json=body).status_code == 401
    assert f.sql == []


def test_saetze():
    assert marke.STIL_KEINE == "Hake zuerst bei mindestens einer Unterlage an, wofür sie Vorbild ist."
    assert marke.STIL_KOERPER_MAX == 64 * 1024
    assert marke.STILPROFIL_AUFTRAG == "Erstelle das Stilprofil aus diesen Unterlagen."
    assert marke.KAESTCHEN_UNBEKANNT == m113.UNBEKANNT
    assert marke.SCHALTER_FEHLT == m113.SCHALTER


# ─── Live: die Abfragen gegen einen Wegwerf-Postgres ────────────────────


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg113api") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (m113.UNTERBAU, m113.M107, m113.M108, m113.M110, m113.UNTERBAU_113, m113.M113):
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p


def _ergebnis(pg, vorher: str, sql: str) -> list:
    """sql in einer Transaktion mit ROLLBACK nach `vorher` ausfuehren; Zeilen als JSON (wie _db.query_via_docker)."""
    aus = pg.ausfuehren(f"BEGIN;\n{vorher}\nSELECT 'ERG:' || coalesce(jsonb_agg(t)::text, '[]') "
                        f"FROM ({sql}) t;\nROLLBACK;\n")
    return json.loads(re.search(r"ERG:(.*)", aus).group(1).strip())


def test_abfragen_gegen_wegwerf_postgres(umg, pg):
    """Liste und Auswahl fuer "neu erstellen", wie die API sie baut, gegen das Schema aus 108/113: der Teil kommt
    unter dem Dateinamen, Unterlagen ohne Teil zuerst, nur mit Kaestchen, jsonb-null zaehlt nicht als Teil."""
    f, _, c = umg
    vorher = (m113.FIRMEN.replace("firma-a", "blumen")
              + "".join(m113._unterlage(n, "blumen").replace("now()", f"now() - interval '{i} hours'")
                        for i, n in enumerate(("eins", "zwei", "drei", "vier")))
              + "UPDATE marketing.marken_unterlagen SET zwecke = '{ton}' WHERE anzeigename <> 'vier.pptx';\n"
              + "INSERT INTO marketing.marken_spiegel (mandant, stil) VALUES ('blumen', jsonb_build_object("
                "'erstellt_am', '2026-12-10', 'teile', jsonb_build_object("
                "'unt-' || md5('eins') || '.pptx', '{\"hooks\": 2}'::jsonb, "
                "'unt-' || md5('drei') || '.pptx', 'null'::jsonb, 'unt-weg.pdf', '{}'::jsonb)));\n")
    f.antworten += [[], []]
    c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H)
    _neu(c)
    liste, auswahl = f.sql[0], f.sql[2]
    zeilen = {z["anzeigename"]: z for z in _ergebnis(pg, vorher, liste)}
    assert list(zeilen) == ["eins.pptx", "zwei.pptx", "drei.pptx", "vier.pptx"]
    assert zeilen["eins.pptx"]["teil"] == {"hooks": 2} and zeilen["eins.pptx"]["zwecke"] == ["ton"]
    assert zeilen["zwei.pptx"]["teil"] is None and zeilen["vier.pptx"]["zwecke"] == []
    assert zeilen["vier.pptx"]["zwecke_von"] == "" and zeilen["vier.pptx"]["frage"] is None
    assert "dateiname" not in zeilen["eins.pptx"]
    spiegel = _ergebnis(pg, vorher, f.sql[1])
    assert spiegel == [{"stil_aktiv": True, "erstellt_am": "2026-12-10", "hinweise": None, "hat_stil": True}]
    gewaehlt = [z["id"] for z in _ergebnis(pg, vorher, auswahl)]
    ids = {n: z["id"] for n, z in zeilen.items()}
    assert gewaehlt == [ids["zwei.pptx"], ids["drei.pptx"], ids["eins.pptx"]]
    # ohne Zeile in marken_spiegel: kein Teil, nichts faellt aus der Auswahl
    ohne = vorher.split("INSERT INTO marketing.marken_spiegel")[0]
    assert [z["id"] for z in _ergebnis(pg, ohne, auswahl)] == [ids["eins.pptx"], ids["zwei.pptx"], ids["drei.pptx"]]
    assert _ergebnis(pg, ohne, f.sql[1]) == []
