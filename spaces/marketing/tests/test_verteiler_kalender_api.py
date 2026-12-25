"""Kalender-Ausfuehrung und Bildbeitrag (Kanaele beliefern, Stufe A, Task 4 und 6) ohne echte DB - FalscheDB."""
import json

import pytest
from fastapi.testclient import TestClient

from spaces.marketing.api import medien_mandant, server, verteiler
from spaces.marketing.api.pult import lit
from spaces.marketing.claw import kanaele
from spaces.marketing.sync import _db
from spaces.marketing.tests.test_bilder_api import FalschePsql
from spaces.marketing.tests.test_pult_api import FalscheDB

BK, AK = "bild-k", "api-k"
B = {"X-Bild-Key": BK}
PID = "0123abcd-6666-6666-6666-666666666666"
IID = "0123abcd-8888-8888-8888-888888888888"
BAID = "0123abcd-9999-9999-9999-999999999999"
MARKEN = {
    "marke-a": {"kanaele": ["bluesky_post", "mastodon_post"], "link": "https://example.invalid/a", "bild": "4:5"},
    "marke-b": {"kanaele": ["bluesky_post"]},
}
PLAN_ZEILE = {"id": PID, "mandant": "marke-a", "datum": "2026-12-25", "art": "post", "titel": "Titel",
              "notiz": "Notiz zum Beitrag", "inhalt": None, "kampagne": "Herbst", "kernbotschaft": "Kern"}
BILD = f"nl-{BAID[:8]}-bild.jpg"
FERTIG = dict(kanaele.bildbeitrag_dokument("Titel", "Text", "4:5"))
FERTIG["bild"] = {"type": "Image", "data": {"style": {}, "props": {"url": "medien:" + BILD, "alt": "", "width": 480,
                                                                    "height": 600}}}
BEITRAG_ZEILE = {"id": IID, "mandant": "marke-a", "titel": "Titel", "notiz": "Notiz zum Beitrag",
                 "kampagne": "Herbst", "kernbotschaft": "Kern", "bloecke": FERTIG}


@pytest.fixture
def db(monkeypatch, tmp_path):
    f = FalscheDB()
    f.psql = FalschePsql(f)
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setattr(_db, "_run_psql", f.psql)
    monkeypatch.setenv("MARKETING_BILD_KEY", BK)
    monkeypatch.setenv("MARKETING_BILD_ORDNER", str(tmp_path))
    monkeypatch.delenv("MARKETING_MEDIEN_ORDNER", raising=False)
    monkeypatch.setattr(server, "API_KEY", AK)
    f.sichten = {}
    monkeypatch.setattr(medien_mandant, "sicht", lambda m: f.sichten.get(m) or {      # das Bild gehoert marke-a
        "name": m, "eigene": {BILD} if m == "marke-a" else set(), "gemeinsam": set(), "fremde": set()})
    monkeypatch.setenv("MARKETING_VERTEILER", "an")
    monkeypatch.setenv("MARKETING_KALENDER", "an")
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(MARKEN))
    monkeypatch.setenv("MARKETING_VERTEILER_AB", "2026-12-24T00:00:00+01:00")
    monkeypatch.delenv("MARKETING_VERTEILER_TAG_JE_MARKE", raising=False)
    f.ordner = tmp_path
    return f


@pytest.fixture
def c():
    return TestClient(server.app)


def bild(c, pid=PID):
    return c.post(f"/api/verteiler/arbeiter/kalender/{pid}/bild", headers=B)


EINGERICHTET = [{"da": True}]


# ---------------------------------------------------------------- Schluessel

@pytest.mark.parametrize("methode, pfad", [("get", "/api/verteiler/arbeiter/kalender/faellig"),
                                           ("post", f"/api/verteiler/arbeiter/kalender/{PID}/bild")])
def test_kalender_ohne_bild_key_401(db, c, methode, pfad):
    assert getattr(c, methode)(pfad).status_code == 401
    assert getattr(c, methode)(pfad, headers={"X-Bild-Key": "falsch"}).status_code == 401
    assert db.sql == []


# ---------------------------------------------------------------- POST /kalender/{pid}/bild (Task 4)

@pytest.mark.parametrize("wert", [None, "aus", "AN ", "ja"])
def test_kalender_bild_schalter_aus(db, c, monkeypatch, wert):
    if wert is None:
        monkeypatch.delenv("MARKETING_KALENDER", raising=False)
    else:
        monkeypatch.setenv("MARKETING_KALENDER", wert)
    r = bild(c)
    assert r.status_code == 200 and r.json() == {"ok": False, "grund": "aus"} and db.sql == []


def test_kalender_bild_unbekannte_kennung_404(db, c):
    assert bild(c, "kein-plan").status_code == 404 and db.sql == []


def test_kalender_bild_ohne_migration_nicht_eingerichtet(db, c):
    db.antworten = [[{"da": False}]]
    r = bild(c)
    assert r.json() == {"ok": False, "grund": "nicht_eingerichtet"}
    assert len(db.sql) == 1 and "to_regprocedure" in db.sql[0]
    assert "marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid)" in db.sql[0]


def test_kalender_bild_nicht_faellig(db, c):
    db.antworten = [EINGERICHTET, []]
    assert bild(c).json() == {"ok": False, "grund": "nicht_faellig"}
    assert len(db.sql) == 2 and "verteiler_bildbeitrag_anlegen(" not in db.sql[1]


def test_kalender_bild_nur_marken_mit_bild(db, c):
    db.antworten = [EINGERICHTET, []]
    bild(c)
    lesen = db.sql[1]
    assert "'marke-a'" in lesen and "'marke-b'" not in lesen
    assert "p.art IN ('post')" in lesen and "p.inhalt IS NULL" in lesen


def test_kalender_bild_ohne_marke_mit_bild_liest_nichts(db, c, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps({"marke-b": {"kanaele": ["bluesky_post"]}}))
    db.antworten = [EINGERICHTET]
    assert bild(c).json() == {"ok": False, "grund": "nicht_faellig"} and len(db.sql) == 1


def test_kalender_bild_ein_sql_mit_faelligkeit(db, c):
    db.antworten = [EINGERICHTET, [PLAN_ZEILE], [{"inhalt": IID, "s": "erledigt"}]]
    r = bild(c)
    assert r.status_code == 200 and r.json() == {"ok": True, "inhalt": IID}
    assert len(db.sql) == 3
    schreiben = db.sql[2]
    assert schreiben.count("marketing.verteiler_bildbeitrag_anlegen(") == 1
    assert schreiben.count("marketing.plan_aendern(") == 1
    # Faelligkeit, Tagesgrenze und unveraenderte Notiz in DERSELBEN Anweisung
    for teil in ("p.status IN ('geplant', 'verschoben')", "k.status IN ('geplant', 'laeuft')",
                 "p.inhalt IS NULL", "e.status = 'erledigt'", "f.notiz = 'Notiz zum Beitrag'", "Europe/Berlin"):
        assert teil in schreiben, teil
    assert "'erledigt'" in schreiben and "Automatisch ausgefuehrt am" in schreiben
    assert schreiben.lstrip().startswith("WITH n AS")


def test_kalender_bild_marke_und_titel_aus_eintrag(db, c):
    db.antworten = [EINGERICHTET, [PLAN_ZEILE], [{"inhalt": IID, "s": "erledigt"}]]
    c.post(f"/api/verteiler/arbeiter/kalender/{PID}/bild", headers=B, json={"marke": "marke-b", "titel": "X"})
    schreiben = db.sql[2]
    assert "anlegen('marke-a', 'Titel', " in schreiben and "marke-b" not in schreiben


def test_kalender_bild_dokument_aus_bildbeitrag_dokument(db, c):
    db.antworten = [EINGERICHTET, [PLAN_ZEILE], [{"inhalt": IID, "s": "erledigt"}]]
    bild(c)
    erwartet = kanaele.bildbeitrag_dokument("Titel", "Notiz zum Beitrag\n\nKern", "4:5")
    assert lit(json.dumps(erwartet, ensure_ascii=False)) + "::jsonb" in db.sql[2]


def test_kalender_bild_vermerk_nennt_keine_eigenen_vermerke_im_text(db, c):
    zeile = {**PLAN_ZEILE, "notiz": "Notiz\n" + verteiler.VERMERKE["bild_nicht_eingerichtet"]}
    db.antworten = [EINGERICHTET, [zeile], [{"inhalt": IID, "s": "erledigt"}]]
    bild(c)
    dok_teil = db.sql[2].split("::jsonb", 1)[0]
    assert verteiler.VERMERKE["bild_nicht_eingerichtet"] not in dok_teil


def test_kalender_bild_inzwischen_geaendert(db, c):
    db.antworten = [EINGERICHTET, [PLAN_ZEILE], [{"inhalt": None, "s": None}]]
    assert bild(c).json() == {"ok": False, "grund": "nicht_faellig"}


def test_kalender_bild_db_grund_422(db, c):
    db.antworten = [EINGERICHTET, [PLAN_ZEILE]]
    db.fehler = [None, None, RuntimeError("psql failed: ERROR:  Bildbeitrag: Der Eintrag hat schon einen Inhalt")]
    r = bild(c)
    assert r.status_code == 422 and "schon einen Inhalt" in r.json()["detail"]


# ---------------------------------------------------------------- GET /kalender/faellig

def test_kalender_faellig_schalter_aus_leer(db, c, monkeypatch):
    monkeypatch.setenv("MARKETING_KALENDER", "aus")
    r = c.get("/api/verteiler/arbeiter/kalender/faellig", headers=B)
    assert r.status_code == 200 and r.json() == {"eintraege": []} and db.sql == []


def test_kalender_faellig_ohne_post_ohne_bild(db, c):
    db.antworten = [[PLAN_ZEILE]]
    r = c.get("/api/verteiler/arbeiter/kalender/faellig?limit=3", headers=B)
    assert r.json() == {"eintraege": [{"id": PID, "marke": "marke-a", "datum": "2026-12-25", "art": "post",
                                       "titel": "Titel", "notiz": "Notiz zum Beitrag", "kampagne": "Herbst",
                                       "bild": "4:5"}]}
    sql = db.sql[0]
    assert "NOT (p.art = 'post' AND p.mandant IN ('marke-b'))" in sql
    assert "p.inhalt IS NULL" in sql and "LIMIT 3" in sql
    for art in ("newsletter", "post", "podcast", "video", "aktion", "sales", "sonstiges"):
        assert f"'{art}'" in sql


# ---------------------------------------------------------------- Leser bildbeitrag (Task 4)

def _datei(db, name=BILD, groesse=2048):
    (db.ordner / name).write_bytes(b"\xff" * groesse)


def stuecke(c):
    return c.get("/api/verteiler/arbeiter/stuecke?limit=1", headers=B)


@pytest.fixture
def nur_bild(monkeypatch):
    monkeypatch.setattr(verteiler, "REIHENFOLGE", ("bildbeitrag",))


def test_stuecke_bildbeitrag_erst_nach_fertigem_bildauftrag(db, c, nur_bild):
    _datei(db)
    db.antworten = [[BEITRAG_ZEILE], []]
    r = stuecke(c)
    sql = db.sql[0]
    assert "i.art = 'post'" in sql and "b.status = 'fertig'" in sql
    assert "b.geaendert_am > '2026-12-24T00:00:00+01:00'::timestamptz" in sql
    assert "ORDER BY b.erstellt_am DESC" in sql                     # nur der letzte Bildauftrag zaehlt
    assert "k.status IN ('geplant', 'laeuft')" in sql and "'marke-a'" in sql
    (st,) = r.json()["stuecke"]
    assert st["art"] == "bildbeitrag" and st["kennung"] == IID and st["marke"] == "marke-a"
    assert st["medium"] == {"name": BILD, "art": "bild", "bytes": 2048}
    assert [k["kanal"] for k in st["kanaele"]] == ["bluesky_post", "mastodon_post"]
    assert all(k["mit_medium"] for k in st["kanaele"])
    assert st["texte"]["titel"] == "Titel" and "Notiz zum Beitrag" in st["texte"]["text_lang"]


def test_stuecke_bildbeitrag_bildpruefung_fehler_kein_stueck(db, c, nur_bild):
    """Die Bildpruefung lehnt ab -> der letzte Bildauftrag steht auf fehler; die Abfrage verlangt fertig."""
    _datei(db)
    db.antworten = [[]]
    assert stuecke(c).json() == {"stuecke": []}
    assert "b.status = 'fertig'" in db.sql[0]


def test_stuecke_bildbeitrag_ohne_datei_kein_medium_kein_stueck(db, c, nur_bild):
    db.antworten = [[BEITRAG_ZEILE]]
    assert stuecke(c).json() == {"stuecke": []}
    assert len(db.sql) == 1                                         # kein Blick in die Versandauftraege


def test_stuecke_bildbeitrag_noch_platzhalter_kein_stueck(db, c, nur_bild):
    _datei(db)
    db.antworten = [[{**BEITRAG_ZEILE, "bloecke": kanaele.bildbeitrag_dokument("Titel", "Text", "4:5")}]]
    assert stuecke(c).json() == {"stuecke": []}


def test_stuecke_bildbeitrag_fremdes_bild_geht_nicht_mit(db, c, nur_bild):
    _datei(db)
    db.sichten["marke-a"] = {"name": "marke-a", "eigene": set(), "gemeinsam": set(), "fremde": {BILD}}
    db.antworten = [[BEITRAG_ZEILE]]
    assert stuecke(c).json() == {"stuecke": []}


def test_stuecke_bildbeitrag_niemandem_zugeordnet_geht_nicht_mit(db, c, nur_bild):
    _datei(db)
    db.sichten["marke-a"] = {"name": "marke-a", "eigene": set(), "gemeinsam": set(), "fremde": set()}
    db.antworten = [[BEITRAG_ZEILE]]
    assert stuecke(c).json() == {"stuecke": []}


def test_stuecke_bildbeitrag_ungueltiger_name_kein_stueck(db, c, nur_bild):
    zeile = json.loads(json.dumps(BEITRAG_ZEILE))
    zeile["bloecke"]["bild"]["data"]["props"]["url"] = "medien:../x.jpg"
    db.antworten = [[zeile]]
    assert stuecke(c).json() == {"stuecke": []}


def test_stuecke_bildbeitrag_ohne_stichtag_liest_nicht(db, c, nur_bild, monkeypatch):
    monkeypatch.delenv("MARKETING_VERTEILER_AB")
    assert stuecke(c).json() == {"stuecke": []} and db.sql == []


def test_bildbeitrag_leser_ohne_stichtag_none(db, monkeypatch):
    monkeypatch.delenv("MARKETING_VERTEILER_AB")
    assert verteiler.LESER["bildbeitrag"](IID) is None and db.sql == []


def test_bildbeitrag_leser_nennt_kennung(db):
    _datei(db)
    db.antworten = [[BEITRAG_ZEILE]]
    st = verteiler.LESER["bildbeitrag"](IID)
    assert st is not None and st["kennung"] == IID and f"i.id = '{IID}'::uuid" in db.sql[0]


def test_abgeben_bildbeitrag_traegt_die_datei(db, c):
    _datei(db)
    db.antworten = [[BEITRAG_ZEILE], [{"r": {"ok": True, "id": "x", "wiederholung": False}}]]
    r = c.post("/api/verteiler/arbeiter/abgeben", headers=B, json={
        "art": "bildbeitrag", "kennung": IID, "kanal": "bluesky_post", "nachricht": "Kurz.", "betreff": "Titel"})
    assert r.json()["ok"] is True
    assert f"medien_datei = '{BILD}'" in db.sql[1] and f"'verteiler:marke-a:bildbeitrag:{IID}'" in db.sql[1]


def test_kennung_mit_zeilenende_404(db, c):
    r = c.post("/api/verteiler/arbeiter/abgeben", headers=B, json={
        "art": "bildbeitrag", "kennung": IID + "\n", "kanal": "bluesky_post", "nachricht": "x", "betreff": "y"})
    assert r.status_code == 404 and db.sql == []

