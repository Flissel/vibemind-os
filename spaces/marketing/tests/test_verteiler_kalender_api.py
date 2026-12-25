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



# ---------------------------------------------------------------- Task 6: Video, Newsletter, Vermerke, Einreichen

AID = "0123abcd-4444-4444-4444-444444444444"
VIDEO_ZEILE = {**PLAN_ZEILE, "art": "video", "titel": "Reel zum Herbst"}
NL_ZEILE = {**PLAN_ZEILE, "art": "newsletter", "titel": "Herbstbrief"}
MARKEN6 = {**MARKEN, "marke-a": {**MARKEN["marke-a"], "newsletter_vorlage": "herbst-vorlage"}}
NL_DOK = dict(kanaele.bildbeitrag_dokument("Herbstbrief", "Alles neu.", "1:1"))


def _gefuellt(dok: dict) -> dict:
    """Dasselbe Dokument mit eingesetztem Bild (kein leerer Bildplatz)."""
    import copy
    d = copy.deepcopy(dok)
    for b in d.values():
        if isinstance(b, dict) and b.get("type") == "Image":
            b["data"]["props"]["url"] = "medien:nl-0123abcd-bild.jpg"
    return d


KANDIDAT = {"id": IID, "mandant": "marke-a", "plan": PID, "notiz": "Notiz zum Beitrag", "fassung": 2,
            "format": "bloecke", "bloecke": _gefuellt(NL_DOK)}


def kal(c, art, pid=PID, **kw):
    return c.post(f"/api/verteiler/arbeiter/kalender/{pid}/{art}", headers=B, **kw)


@pytest.fixture
def bestellen(monkeypatch):
    monkeypatch.setenv("MARKETING_BESTELLEN", "an")


@pytest.mark.parametrize("pfad, rumpf", [(f"/kalender/{PID}/video", None), (f"/kalender/{PID}/newsletter", None),
                                         (f"/kalender/{PID}/vermerk", {"satz": "nicht_automatisch"}),
                                         ("/kalender/einreichen", None)])
def test_kalender_task6_ohne_bild_key_401(db, c, pfad, rumpf):
    kw = {"json": rumpf} if rumpf is not None else {}
    assert c.post("/api/verteiler/arbeiter" + pfad, **kw).status_code == 401
    assert db.sql == []


@pytest.mark.parametrize("art", ["video", "newsletter"])
def test_kalender_task6_schalter_aus(db, c, monkeypatch, bestellen, art):
    monkeypatch.setenv("MARKETING_KALENDER", "aus")
    assert kal(c, art).json() == {"ok": False, "grund": "aus"} and db.sql == []
    assert c.post("/api/verteiler/arbeiter/kalender/einreichen", headers=B).json() == {"ok": False, "grund": "aus"}
    assert kal(c, "vermerk", json={"satz": "nicht_automatisch"}).json() == {"ok": False, "grund": "aus"}
    assert db.sql == []


@pytest.mark.parametrize("wert", [None, "aus", "ja", ""])
def test_kalender_video_ohne_kostenschalter_legt_nichts_an(db, c, monkeypatch, wert):
    if wert is None:
        monkeypatch.delenv("MARKETING_BESTELLEN", raising=False)
    else:
        monkeypatch.setenv("MARKETING_BESTELLEN", wert)
    db.antworten = [[VIDEO_ZEILE], [{"auftrag": AID, "da": False, "s": "erledigt"}]]
    assert kal(c, "video").json() == {"ok": False, "grund": "kostenschalter"}
    assert db.sql == []                                        # kein SQL, also auch kein auftrag.anlegen


def test_kalender_video_ein_sql_mit_plan_sicherung(db, c, bestellen):
    db.antworten = [[VIDEO_ZEILE], [{"auftrag": AID, "da": False, "s": "erledigt"}]]
    r = kal(c, "video")
    assert r.status_code == 200 and r.json() == {"ok": True, "auftrag": AID}
    assert len(db.sql) == 2 and "p.art IN ('video')" in db.sql[0] and "p.inhalt IS NULL" in db.sql[0]
    sql = db.sql[1]
    assert sql.startswith("WITH n AS")
    assert sql.count("auftrag.anlegen(") == 1 and sql.count("marketing.plan_aendern(") == 1
    assert "auftrag.anlegen('marketing', 'marketing', 'marke-a', 'marke-a', 'reel', " in sql
    assert f"a.eingabe->>'plan' = '{PID}'" in sql
    assert f"marketing.plan_aendern('{PID}'::uuid, 'erledigt', NULL, NULL, " in sql
    assert "f.notiz = 'Notiz zum Beitrag'" in sql and "p.inhalt IS NULL" in sql and "e.status = 'erledigt'" in sql
    assert "Automatisch ausgefuehrt am" in sql
    eingabe = {"thema": "Reel zum Herbst\nNotiz zum Beitrag", "notiz": "Notiz zum Beitrag", "plan": PID}
    assert "'reel', " + lit(json.dumps(eingabe, ensure_ascii=False)) + "::jsonb" in sql
    assert "video_werke" not in sql and "werkbank" not in sql


def test_kalender_video_schon_da_und_nicht_faellig(db, c, bestellen):
    db.antworten = [[VIDEO_ZEILE], [{"auftrag": None, "da": True, "s": None}]]
    assert kal(c, "video").json() == {"ok": False, "grund": "schon_da"}
    db.sql.clear()
    db.antworten = [[VIDEO_ZEILE], [{"auftrag": None, "da": False, "s": None}]]
    assert kal(c, "video").json() == {"ok": False, "grund": "nicht_faellig"}
    db.sql.clear()
    db.antworten = [[]]
    assert kal(c, "video").json() == {"ok": False, "grund": "nicht_faellig"} and len(db.sql) == 1


def test_kalender_video_laden_und_mandant_aus_eintrag(db, c, bestellen):
    db.antworten = [[VIDEO_ZEILE], [{"auftrag": AID, "da": False, "s": "erledigt"}]]
    kal(c, "video", json={"marke": "marke-b", "laden": "fremd", "eingabe": {"plan": "x"}})
    assert "marke-b" not in db.sql[1] and "fremd" not in db.sql[1]


def test_kalender_video_reicht_tagesgrenze_des_auftragsbuchs_durch(db, c, bestellen):
    db.antworten = [[VIDEO_ZEILE]]
    db.fehler = [None, RuntimeError("psql failed: ERROR:  Tagesgrenze erreicht: hoechstens 5 Auftraege je Absender "
                                    "und Laden pro Tag")]
    r = kal(c, "video")
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["grund"].startswith("Tagesgrenze erreicht")


def test_kalender_video_unbekannte_kennung_404(db, c, bestellen):
    assert kal(c, "video", pid="kein-uuid").status_code == 404 and db.sql == []


class _Liste(list):
    ergebnis = None
    sql = None


@pytest.fixture
def nl(monkeypatch):
    """newsletter_anlegen und _chat_senden ohne DB; merkt sich die Aufrufe."""
    aufrufe = _Liste()
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(MARKEN6))
    aufrufe.ergebnis = IID                                 # None: die eine Anweisung hat nichts angelegt

    def anlegen(vorlage, titel, mandant, verknuepfen=None):
        aufrufe.append(("anlegen", vorlage, titel, mandant))
        aufrufe.sql = verknuepfen("marketing.pult_inhalt_aus_vorlage(X)") if verknuepfen else None
        return aufrufe.ergebnis
    monkeypatch.setattr(verteiler._pult, "newsletter_anlegen", anlegen)
    monkeypatch.setattr(verteiler._chat, "_chat_senden",
                        lambda i, nachricht, kontext: aufrufe.append(("chat", i, nachricht, kontext)) or
                        {"auftrag": "x", "status": "offen"})
    return aufrufe


def test_kalender_newsletter_ohne_vorlage(db, c, nl, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(MARKEN))
    db.antworten = [[NL_ZEILE]]
    assert kal(c, "newsletter").json() == {"ok": False, "grund": "keine_vorlage"}
    assert nl == [] and len(db.sql) == 1


def test_kalender_newsletter_vorlage_fehlt_in_der_db(db, c, monkeypatch, nl):
    def kaputt(*a, **k):
        raise verteiler.HTTPException(422, "Vorlage herbst-vorlage gibt es nicht oder sie ist nicht freigegeben")
    monkeypatch.setattr(verteiler._pult, "newsletter_anlegen", kaputt)
    db.antworten = [[NL_ZEILE]]
    assert kal(c, "newsletter").json() == {"ok": False, "grund": "keine_vorlage"}


def test_kalender_newsletter_legt_an_chattet_und_erledigt(db, c, nl):
    db.antworten = [[NL_ZEILE]]
    r = kal(c, "newsletter")
    assert r.status_code == 200 and r.json() == {"ok": True, "inhalt": IID}
    assert nl[0] == ("anlegen", "herbst-vorlage", "Herbstbrief", "marke-a")
    (_, i, nachricht, kontext) = nl[1]
    assert i == IID and kontext == {"von": "kalender", "plan": PID}
    assert "Herbstbrief" in nachricht and "Notiz zum Beitrag" in nachricht and "Kern" in nachricht
    assert len(nachricht) <= 2000


def test_kalender_newsletter_anlegen_und_verknuepfen_in_einer_anweisung(db, c, nl):
    """Behebungsrunde 6: Entwurf anlegen und Eintrag verknuepfen in EINER Anweisung. Scheitert das Verknuepfen,
    gibt es auch keinen Entwurf - der naechste Takt legt also nie einen zweiten an."""
    db.antworten = [[NL_ZEILE]]
    kal(c, "newsletter")
    sql = nl.sql
    assert sql.startswith("WITH p AS (SELECT p.id FROM marketing.kampagnen_plan p WHERE ")
    assert "p.inhalt IS NULL" in sql and "p.notiz = 'Notiz zum Beitrag'" in sql and "FOR UPDATE" in sql
    assert "p.status IN ('geplant', 'verschoben')" in sql
    assert "n AS (SELECT marketing.pult_inhalt_aus_vorlage(X) AS id FROM p)" in sql
    assert "marketing.plan_aendern(p.id, 'erledigt', NULL, NULL, " in sql and "n.id)" in sql
    assert len(db.sql) == 1                                    # nur das Lesen; Anlegen und Verknuepfen sind eins


def test_kalender_newsletter_zweimal_schon_da(db, c, nl):
    db.antworten = [[{**NL_ZEILE, "inhalt": IID}]]
    assert kal(c, "newsletter").json() == {"ok": False, "grund": "schon_da"} and nl == []
    nl.ergebnis = None                                         # inzwischen verknuepft: nichts angelegt, kein Chat
    db.antworten = [[NL_ZEILE]]
    assert kal(c, "newsletter").json() == {"ok": False, "grund": "schon_da"}
    assert [a[0] for a in nl] == ["anlegen"]


def test_kalender_newsletter_marke_aus_eintrag(db, c, nl):
    db.antworten = [[NL_ZEILE]]
    kal(c, "newsletter", json={"marke": "marke-b", "vorlage": "boese"})
    assert nl[0][1:] == ("herbst-vorlage", "Herbstbrief", "marke-a")


@pytest.mark.parametrize("satz", ["frei erfunden", "", None, 5, "schoenheit"])
def test_kalender_vermerk_nur_feste_saetze(db, c, satz):
    r = kal(c, "vermerk", json={"satz": satz})
    assert r.status_code == 422 and db.sql == []


def test_kalender_vermerk_schreibt_festen_satz(db, c):
    db.antworten = [[PLAN_ZEILE], [{"s": "geplant"}]]
    r = kal(c, "vermerk", json={"satz": "kostenschalter"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    sql = db.sql[1]
    assert f"marketing.plan_aendern(p.id, NULL, NULL, NULL, 'Notiz zum Beitrag\n{verteiler.VERMERKE['kostenschalter']}'" \
        in sql
    assert "p.notiz = 'Notiz zum Beitrag'" in sql and "p.status IN ('geplant', 'verschoben')" in sql


def test_kalender_vermerk_nur_einmal(db, c):
    notiz = "Notiz zum Beitrag\n" + verteiler.VERMERKE["kostenschalter"]
    db.antworten = [[{**PLAN_ZEILE, "notiz": notiz}]]
    assert kal(c, "vermerk", json={"satz": "kostenschalter"}).json() == {"ok": False, "grund": "schon_da"}
    assert len(db.sql) == 1


def test_kalender_vermerk_unbekannter_eintrag(db, c):
    db.antworten = [[]]
    assert kal(c, "vermerk", json={"satz": "kostenschalter"}).json() == {"ok": False, "grund": "nicht_faellig"}


def test_kalender_faellig_laesst_nicht_automatische_weg(db, c):
    db.antworten = [[]]
    c.get("/api/verteiler/arbeiter/kalender/faellig?limit=10", headers=B)
    assert f"strpos(p.notiz, {lit(verteiler.VERMERKE['nicht_automatisch'])}) = 0" in db.sql[0]


def einreichen(c):
    return c.post("/api/verteiler/arbeiter/kalender/einreichen", headers=B)


def test_kalender_einreichen_kandidat_nur_aus_dem_kalender(db, c):
    db.antworten = [[]]
    assert einreichen(c).json() == {"ok": False, "grund": "nicht_faellig"}
    sql = db.sql[0]
    for teil in ("i.art = 'newsletter'", "i.status = 'entwurf'", "i.eingereicht_am IS NULL",
                 "p.status = 'erledigt'", "p.art = 'newsletter'", "a.kontext->>'von' = 'kalender'",
                 "a.kontext->>'plan' = p.id::text", "a.status = 'fertig'", "a.fassung_nachher = f.fassung",
                 "a.status IN ('offen', 'in_arbeit', 'wartet')", "marketing.rueckmeldungen",
                 "i.mandant IN ('marke-a', 'marke-b')", "LIMIT 5", "x.seite",
                 "NOT EXISTS (SELECT 1 FROM marketing.bild_auftraege b WHERE b.inhalt = i.id "
                 "AND b.status IN ('offen', 'in_arbeit'))"):
        assert teil in sql, teil
    assert "strpos(p.notiz, 'Automatisch eingereicht am') = 0" in sql
    assert f"strpos(p.notiz, {lit(verteiler.VERMERKE['schoenheit'])}) = 0" in sql


EINGEREICHT = {"fassung": 2, "gesperrt": False, "s": "erledigt"}


def test_kalender_einreichen_bloecke_nach_schoenheitspruefung(db, c):
    db.antworten = [[KANDIDAT], [EINGEREICHT]]
    r = einreichen(c)
    assert r.status_code == 200 and r.json() == {"ok": True, "inhalt": IID, "fassung": 2}
    assert len(db.sql) == 2
    sql = db.sql[1]                       # Behebungsrunde 4a: Einreichen und Vermerk in EINER Anweisung
    assert sql.startswith("WITH p AS (SELECT p.id FROM marketing.kampagnen_plan p WHERE ")
    assert "p.notiz = 'Notiz zum Beitrag' FOR UPDATE" in sql
    assert f"marketing.pult_einreichen('{IID}'::uuid, 'kalender')" in sql
    assert "Automatisch eingereicht am" in sql
    # der Vermerk haengt am Ergebnis des Einreichens: ohne Fassung kein Vermerk
    assert "CASE WHEN g.fassung IS NOT NULL THEN (SELECT marketing.plan_aendern(p.id, NULL, NULL, NULL, " in sql
    assert sql.index("pult_einreichen") < sql.index("plan_aendern")
    # Haertung 3: nur die gepruefte Fassung (2): vorher die hoechste, danach das Ergebnis von pult_einreichen
    assert f"WHEN (SELECT max(x.fassung) FROM marketing.inhalt_fassungen x WHERE x.inhalt = '{IID}'::uuid) " \
           "IS DISTINCT FROM 2 THEN NULL" in sql
    assert "WHEN e.roh IS NULL OR e.roh = 2 THEN e.roh" in sql and "::int END AS fassung" in sql
    assert not any("pult_entscheiden" in s for s in db.sql)               # freigeben bleibt beim Menschen


def test_kalender_einreichen_scheitert_ohne_vermerk(db, c):
    """Behebungsrunde 4a: lehnt pult_einreichen ab, faellt die ganze Anweisung - es gibt keinen Vermerk, und der
    naechste Takt versucht es wieder."""
    db.antworten = [[KANDIDAT]]
    db.fehler = [None, RuntimeError("psql failed: ERROR:  Der Assistent arbeitet gerade")]
    assert einreichen(c).json() == {"ok": False, "grund": "Der Assistent arbeitet gerade"}
    assert len(db.sql) == 2 and not any("plan_aendern" in s and "pult_einreichen" not in s for s in db.sql)


def test_kalender_einreichen_wartet_auf_leere_bildplaetze(db, c):
    """Behebungsrunde 4b: ein leerer Bildplatz -> warten (kein Vermerk, kein Einreichen); ein Kandidat ohne leeren
    Platz dahinter wird genommen."""
    leer = {"root": {"type": "EmailLayout", "data": {"childrenIds": ["b"]}},
            "b": {"type": "Image", "data": {"style": {}, "props": {"url": "", "width": 600, "height": 300}}}}
    andere = "0123abcd-7777-7777-7777-777777777777"
    db.antworten = [[{**KANDIDAT, "bloecke": leer}]]
    assert einreichen(c).json() == {"ok": False, "grund": "nicht_faellig"} and len(db.sql) == 1
    db.sql.clear()
    db.antworten = [[{**KANDIDAT, "bloecke": leer}, {**KANDIDAT, "id": andere}], [EINGEREICHT]]
    assert einreichen(c).json() == {"ok": True, "inhalt": andere, "fassung": 2}
    assert f"pult_einreichen('{andere}'::uuid" in db.sql[1] and IID not in db.sql[1]


def test_kalender_einreichen_collage_wartet_auf_leere_ebene(db, c, monkeypatch):
    monkeypatch.setattr(verteiler.seite_mail_dienst, "einreichen_vorbereiten",
                        lambda i, n: pytest.fail("geprueft wird erst, wenn alle Plaetze gefuellt sind"))
    s = {"breite": 600, "hoehe": 800, "ebenen": [{"id": "m", "art": "bild", "breite": 600, "hoehe": 400, "url": ""}]}
    db.antworten = [[{**KANDIDAT, "format": "seite", "bloecke": None, "seite": s}]]
    assert einreichen(c).json() == {"ok": False, "grund": "nicht_faellig"} and len(db.sql) == 1


def test_kalender_einreichen_schoenheit_nicht_bestanden(db, c, monkeypatch):
    monkeypatch.setattr(verteiler.schoenheit, "bloecke_pruefen",
                        lambda dok: [{"schwere": "hart", "punkt": "kontrast", "satz": "t: zu blass"}])
    db.antworten = [[KANDIDAT], [{"s": "erledigt"}]]
    assert einreichen(c).json() == {"ok": False, "grund": "schoenheit"}
    assert verteiler.VERMERKE["schoenheit"] in db.sql[1]
    assert not any("pult_einreichen" in s for s in db.sql)


def test_kalender_einreichen_weich_reicht(db, c, monkeypatch):
    monkeypatch.setattr(verteiler.schoenheit, "bloecke_pruefen",
                        lambda dok: [{"schwere": "weich", "punkt": "x", "satz": "y"}])
    db.antworten = [[KANDIDAT], [EINGEREICHT]]
    assert einreichen(c).json()["ok"] is True


def test_kalender_einreichen_collage_ueber_ihre_pruefung(db, c, monkeypatch):
    gesehen = []
    monkeypatch.setattr(verteiler.seite_mail_dienst, "einreichen_vorbereiten", lambda i, n: gesehen.append((i, n)))
    db.antworten = [[{**KANDIDAT, "format": "seite", "bloecke": None}], [EINGEREICHT]]
    assert einreichen(c).json() == {"ok": True, "inhalt": IID, "fassung": 2}
    assert gesehen == [(IID, 2)]
    assert f"marketing.pult_seite_einreichen('{IID}'::uuid, 2, 'kalender')" in db.sql[1]
    assert "Automatisch eingereicht am" in db.sql[1] and len(db.sql) == 2


def test_kalender_einreichen_collage_harter_befund(db, c, monkeypatch):
    def hart(i, n):
        raise verteiler.HTTPException(422, "Kontrast zu schwach")
    monkeypatch.setattr(verteiler.seite_mail_dienst, "einreichen_vorbereiten", hart)
    db.antworten = [[{**KANDIDAT, "format": "seite", "bloecke": None}], [{"s": "erledigt"}]]
    assert einreichen(c).json() == {"ok": False, "grund": "schoenheit"}
    assert not any("pult_seite_einreichen" in s for s in db.sql)


def test_kalender_einreichen_notiz_inzwischen_geaendert(db, c):
    db.antworten = [[KANDIDAT], [{"fassung": None, "gesperrt": False, "s": None}]]
    assert einreichen(c).json() == {"ok": False, "grund": "nicht_faellig"}
    # pult_einreichen steht nur hinter der Bedingung "Eintrag noch unveraendert" in derselben Anweisung
    assert "WHEN NOT EXISTS (SELECT 1 FROM p) THEN NULL" in db.sql[1]


def test_verteiler_schreibt_nie_werkbank():
    import inspect
    quelle = inspect.getsource(verteiler)
    assert "video_werke" not in quelle and "werkbank" not in quelle.lower()
    assert "pult_entscheiden" not in quelle and "versand_beauftragen" not in quelle


def test_kalender_einreichen_abgelehnter_kandidat_blockiert_die_naechsten_nicht(db, c):
    """Behebungsrunde 4a: ohne Vermerk bleibt ein abgelehnter Newsletter Kandidat. Damit er die naechsten nicht auf
    Dauer aufhaelt, versucht derselbe Takt den naechsten bereiten Kandidaten."""
    andere = "0123abcd-7777-7777-7777-777777777777"
    db.antworten = [[KANDIDAT, {**KANDIDAT, "id": andere}], [EINGEREICHT]]
    db.fehler = [None, RuntimeError("psql failed: ERROR:  Der Assistent arbeitet gerade")]
    assert einreichen(c).json() == {"ok": True, "inhalt": andere, "fassung": 2}
    assert len(db.sql) == 3 and f"pult_einreichen('{andere}'::uuid" in db.sql[2]


def test_kalender_einreichen_blaettert_ueber_eine_volle_seite_hinaus(db, c):
    """Behebungsrunde 2/1: fuenf dauerhaft abgelehnte (oder wartende) Newsletter halten den sechsten nicht auf - das
    Einreichen blaettert weiter wie /stuecke, hoechstens SEITEN_MAX Seiten."""
    sechster = "0123abcd-7777-7777-7777-777777777777"
    abgelehnt = [{**KANDIDAT, "id": f"0123abcd-4444-4444-4444-{k:012x}"} for k in range(5)]
    db.antworten = [abgelehnt, [{**KANDIDAT, "id": sechster}], [EINGEREICHT]]
    db.fehler = [None] + [RuntimeError("psql failed: ERROR:  Der Assistent arbeitet gerade")] * 5
    assert einreichen(c).json() == {"ok": True, "inhalt": sechster, "fassung": 2}
    assert "OFFSET 5" in db.sql[6] and f"pult_einreichen('{sechster}'::uuid" in db.sql[7]


def test_kalender_einreichen_endet_nach_endlich_vielen_seiten(db, c):
    leer = {"root": {"type": "EmailLayout", "data": {"childrenIds": ["b"]}},
            "b": {"type": "Image", "data": {"style": {}, "props": {"url": "", "width": 600, "height": 300}}}}
    voll = [{**KANDIDAT, "id": f"0123abcd-4444-4444-4444-{k:012x}", "bloecke": leer} for k in range(5)]
    db.antworten = [voll] * (verteiler.SEITEN_MAX + 3)
    assert einreichen(c).json() == {"ok": False, "grund": "nicht_faellig"}
    assert len(db.sql) == verteiler.SEITEN_MAX
