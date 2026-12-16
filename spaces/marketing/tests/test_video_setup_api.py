"""Video-Setup je Marke (Plan 2026-12-16-video-setup-je-marke, Aufgabe 2): Lesen, Speichern, Melden, ohne echte DB -
FalscheDB wie test_video_api."""
import json
import logging
import re

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.routing import Match

from spaces.marketing.api import server, video_setup
from spaces.marketing.sync import _db
from spaces.marketing.tests.test_pult_api import FalscheDB

BK, PK = "bild-k", "pult-k"
B, P = {"X-Bild-Key": BK}, {"X-Pult-Key": PK}
VID = "0123abcd-4444-4444-4444-444444444444"
SETUP = {"foliensatz": "erklaer", "figur": {"kennung": "tux", "name": "Tux", "schild": "KI-Figur", "nennung": "",
                                            "quelle": "haus", "fassung": "", "bilder": 3},
         "ohne_figur": False, "stimme": None, "bild_ordner": ["bilder_a"], "code_ordner": [], "skills": {},
         "hinweise": []}
FIGUREN = {"eigene": [], "waehlbar": [{"kennung": "tux", "name": "Tux"}], "vorschlaege": []}
FIGUR_SATZ = "Video-Setup: Diese Figur ist für die Marke nicht wählbar."


@pytest.fixture
def db(monkeypatch):
    f = FalscheDB()
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setenv("MARKETING_BILD_KEY", BK)
    monkeypatch.setenv("MARKETING_PULT_KEY", PK)
    return f


@pytest.fixture
def c():
    return TestClient(server.app)


def _eintraege(sql: str, art: str) -> list:
    """Die Eintraege, die video_gemeldet_setzen(<art>, ...) im SQL bekommt."""
    treffer = re.search(rf"video_gemeldet_setzen\('{art}', '(.*?)'::jsonb\)", sql)
    assert treffer, sql
    return json.loads(treffer.group(1).replace("''", "'"))


# --- Schluessel -------------------------------------------------------------------------------------------

def test_arbeiter_ohne_schluessel_401(db, c):
    for kopf in ({}, P, {"X-Bild-Key": "falsch"}):
        assert c.post("/api/werkbank/arbeiter/konto-stimmen", headers=kopf, json={"stimmen": []}).status_code == 401
        assert c.post("/api/werkbank/arbeiter/ordner", headers=kopf, json={"bild": [], "code": []}).status_code == 401
        assert c.post("/api/werkbank/arbeiter/foliensaetze", headers=kopf, json={"saetze": []}).status_code == 401
        assert c.get("/api/werkbank/arbeiter/video-setup/vibemind", headers=kopf).status_code == 401
        assert c.post("/api/werkbank/arbeiter/figur-vorschlag", headers=kopf,
                      json={"mandant": "vibemind", "beschreibung": "x"}).status_code == 401
        assert c.post("/api/werkbank/arbeiter/video-setup/vibemind/skill", headers=kopf,
                      json={"format": "reel", "skill": "kurz"}).status_code == 401
    assert not db.sql


def test_pult_ohne_schluessel_401(db, c):
    for kopf in ({}, B, {"X-Pult-Key": "falsch"}):
        assert c.get("/api/pult/video-setup/vibemind", headers=kopf).status_code == 401
        assert c.post("/api/pult/video-setup/vibemind", headers=kopf, json={"von": "Betreiber"}).status_code == 401
    assert not db.sql


@pytest.mark.parametrize("methode, pfad", [
    ("POST", "/api/werkbank/arbeiter/konto-stimmen"), ("POST", "/api/werkbank/arbeiter/ordner"),
    ("POST", "/api/werkbank/arbeiter/foliensaetze"), ("GET", "/api/werkbank/arbeiter/video-setup/vibemind"),
    ("POST", "/api/werkbank/arbeiter/figur-vorschlag"),
    ("POST", "/api/werkbank/arbeiter/video-setup/vibemind/skill"),
    ("GET", "/api/pult/video-setup/vibemind"), ("POST", "/api/pult/video-setup/vibemind"),
])
def test_jeder_weg_trifft_dieses_modul(methode, pfad):
    # gleiches prefix wie werkbank.arbeiter_router: der erste volle Treffer in der echten App muss hier liegen
    scope = {"type": "http", "method": methode, "path": pfad, "root_path": "", "query_string": b"", "headers": []}
    route = next((r for r in server.app.routes if r.matches(scope)[0] == Match.FULL), None)
    assert route is not None and route.endpoint.__module__ == video_setup.__name__, (pfad, route)


# --- Melden -----------------------------------------------------------------------------------------------

def test_konto_stimmen_melden_ruft_gemeldet_setzen(db, c):
    db.antworten = [[{"n": 2}]]
    r = c.post("/api/werkbank/arbeiter/konto-stimmen", headers=B, json={"stimmen": [
        {"kennung": "AbCdEfGh1234", "name": "Sprecherin Eins", "art": "premade", "sprache": "de",
         "probe": "https://storage.googleapis.com/probe/eins.mp3"},
        {"kennung": "ZyXwVu987654", "name": "n" * 80, "art": "", "sprache": None}]})
    assert r.status_code == 200 and r.json() == {"ok": True, "anzahl": 2}
    assert len(db.sql) == 1
    eins, zwei = _eintraege(db.sql[0], "stimme")
    assert eins == {"kennung": "AbCdEfGh1234", "name": "Sprecherin Eins",
                    "angaben": {"art": "premade", "sprache": "de",
                                "probe": "https://storage.googleapis.com/probe/eins.mp3"}}
    # Name auf 60 Zeichen gekuerzt (die Datenbank lehnte sonst die ganze Meldung ab), leere Angaben weggelassen
    assert zwei == {"kennung": "ZyXwVu987654", "name": "n" * 60, "angaben": {}}


def test_konto_stimmen_ohne_namen_gilt_die_kennung(db, c):
    db.antworten = [[{"n": 1}]]
    r = c.post("/api/werkbank/arbeiter/konto-stimmen", headers=B,
               json={"stimmen": [{"kennung": "AbCdEfGh1234", "name": "   "}]})
    assert r.status_code == 200
    assert _eintraege(db.sql[0], "stimme") == [{"kennung": "AbCdEfGh1234", "angaben": {}}]


@pytest.mark.parametrize("pfad, body", [
    ("konto-stimmen", {"stimmen": "AbCdEfGh1234"}),
    ("konto-stimmen", {"stimmen": ["AbCdEfGh1234"]}),
    ("konto-stimmen", {"stimmen": [{"kennung": "AbCdEfGh1234", "art": 5}]}),
    ("konto-stimmen", {"stimmen": [{"kennung": "AbCdEfGh1234", "name": ["x"]}]}),
    ("konto-stimmen", {"stimmen": [{"kennung": f"AbCdEfGh{i:04d}"} for i in range(501)]}),
    ("ordner", {"bild": "bilder_a", "code": []}),
    ("ordner", {"bild": ["bilder_a"] * 201, "code": []}),
    ("foliensaetze", {"saetze": {"name": "erklaer_kurz"}}),
    ("foliensaetze", {"saetze": [{"name": f"satz_{i}", "format": "reel"} for i in range(101)]}),
])
def test_meldung_form_422_ohne_sql(db, c, pfad, body):
    r = c.post(f"/api/werkbank/arbeiter/{pfad}", headers=B, json=body)
    assert r.status_code == 422 and not db.sql


def test_ordner_melden_filtert_nach_muster(db, c, caplog):
    db.antworten = [[{"bild": 1, "code": 1}]]
    with caplog.at_level(logging.INFO):
        r = c.post("/api/werkbank/arbeiter/ordner", headers=B,
                   json={"bild": ["bilder_a", "Bilder A", "../x", 5, "bilder_a"], "code": ["code_a"]})
    assert r.status_code == 200 and r.json() == {"ok": True, "bild": 1, "code": 1}
    # beide Arten in EINER Anweisung: eine Meldung ersetzt beide Listen oder keine
    assert len(db.sql) == 1
    assert _eintraege(db.sql[0], "bild_ordner") == [{"kennung": "bilder_a"}]
    assert _eintraege(db.sql[0], "code_ordner") == [{"kennung": "code_a"}]
    assert "Bilder A" not in caplog.text and "../x" not in caplog.text


@pytest.mark.parametrize("body", [
    {"code": ["code_a"]},
    {"bild": ["bilder_a"]},
    {"bild": None, "code": ["code_a"]},
    {"bild": ["bilder_a"], "code": "code_a"},
    {},
])
def test_ordner_beide_arten_pflicht(db, c, body):
    # eine falsch geformte Meldung leerte frueher still beide Listen; jetzt aendert sie nichts
    r = c.post("/api/werkbank/arbeiter/ordner", headers=B, json=body)
    assert r.status_code == 422 and not db.sql


def test_ordner_leere_listen_erlaubt(db, c):
    db.antworten = [[{"bild": 0, "code": 0}]]
    r = c.post("/api/werkbank/arbeiter/ordner", headers=B, json={"bild": [], "code": []})
    assert r.status_code == 200 and r.json() == {"ok": True, "bild": 0, "code": 0}
    assert _eintraege(db.sql[0], "bild_ordner") == [] and _eintraege(db.sql[0], "code_ordner") == []


def test_foliensaetze_melden(db, c):
    db.antworten = [[{"n": 2}]]
    r = c.post("/api/werkbank/arbeiter/foliensaetze", headers=B, json={"saetze": [
        {"name": "erklaer_kurz", "format": "erklaervideo", "fuehrt_zu": "Ein Erklärvideo mit drei Teilen"},
        {"name": "reel-hell", "format": "reel"}]})
    assert r.status_code == 200 and r.json() == {"ok": True, "anzahl": 2}
    assert _eintraege(db.sql[0], "foliensatz") == [
        {"kennung": "erklaer_kurz",
         "angaben": {"format": "erklaervideo", "fuehrt_zu": "Ein Erklärvideo mit drei Teilen"}},
        {"kennung": "reel-hell", "angaben": {"format": "reel"}}]


@pytest.mark.parametrize("satz", [
    {"name": "standard", "format": "reel"},
    {"name": "erklaer", "format": "erklaervideo"},
    {"name": "Gross", "format": "reel"},
    {"name": "-vorn", "format": "reel"},
    {"name": "x" * 41, "format": "reel"},
    {"name": 7, "format": "reel"},
    {"name": "ohne_format"},
    {"name": "film", "format": "film"},
    {"name": "lang", "format": "podcast", "fuehrt_zu": "z" * 201},
    {"name": "objekt", "format": "podcast", "fuehrt_zu": {"ergebnis": "x"}},
    "erklaer_kurz",
])
def test_foliensatz_ungueltig_lehnt_ganze_meldung_ab(db, c, satz):
    r = c.post("/api/werkbank/arbeiter/foliensaetze", headers=B,
               json={"saetze": [{"name": "gut", "format": "reel"}, satz]})
    assert r.status_code == 422 and r.json()["detail"] == "Meldung: Ungültiger Eintrag."
    assert not db.sql


def test_meldung_satz_der_datenbank_422(db, c):
    db.fehler = [RuntimeError("psql failed: ERROR:  Meldung: Ungültiger Eintrag.\nCONTEXT:  PL/pgSQL function x")]
    r = c.post("/api/werkbank/arbeiter/konto-stimmen", headers=B, json={"stimmen": [{"kennung": "kurz"}]})
    assert r.status_code == 422 and r.json()["detail"] == "Meldung: Ungültiger Eintrag."


# --- Setup ohne Werk, Skill, Vorschlag (Arbeiter) ---------------------------------------------------------

def test_setup_ohne_werk(db, c):
    db.antworten = [[{"s": SETUP}]]
    r = c.get("/api/werkbank/arbeiter/video-setup/vibemind", headers=B)
    assert r.status_code == 200 and r.json() == {"setup": SETUP}
    assert "marketing.video_setup_lesen('vibemind')" in db.sql[0]


def test_setup_ohne_werk_ohne_117(db, c):
    db.fehler = [RuntimeError("psql failed: ERROR:  function marketing.video_setup_lesen(unknown) does not exist")]
    r = c.get("/api/werkbank/arbeiter/video-setup/vibemind", headers=B)
    assert r.status_code == 200 and r.json() == {"setup": None}


def test_setup_ohne_werk_ungueltige_marke_422(db, c):
    r = c.get("/api/werkbank/arbeiter/video-setup/Vibe Mind", headers=B)
    assert r.status_code == 422 and not db.sql


def test_skill_setzen(db, c):
    db.antworten = [[{"s": {**SETUP, "skills": {"reel": "reel_kurz"}}}], [{"s": SETUP}]]
    r = c.post("/api/werkbank/arbeiter/video-setup/vibemind/skill", headers=B,
               json={"format": "reel", "skill": "reel_kurz"})
    assert r.status_code == 200 and r.json()["setup"]["skills"] == {"reel": "reel_kurz"}
    assert "marketing.video_setup_skill_setzen('vibemind', 'reel', 'reel_kurz', " in db.sql[0]
    # ohne Skill: der Eintrag des Formats wird geloescht
    r = c.post("/api/werkbank/arbeiter/video-setup/vibemind/skill", headers=B, json={"format": "reel", "skill": None})
    assert r.status_code == 200 and "video_setup_skill_setzen('vibemind', 'reel', NULL, " in db.sql[1]


def test_skill_satz_der_datenbank_422(db, c):
    db.fehler = [RuntimeError("psql failed: ERROR:  Video-Setup: Ungültiger Skill-Name.")]
    r = c.post("/api/werkbank/arbeiter/video-setup/vibemind/skill", headers=B,
               json={"format": "reel", "skill": "standard"})
    assert r.status_code == 422 and r.json()["detail"] == "Video-Setup: Ungültiger Skill-Name."


def test_vorschlag_anlegen(db, c):
    db.antworten = [[{"id": VID}]]
    r = c.post("/api/werkbank/arbeiter/figur-vorschlag", headers=B, json={
        "mandant": "vibemind", "beschreibung": "Eine freundliche Eule als Sprecherin",
        "wozu": "für Erklärvideos", "preis_hinweis": "etwa 20 Credits"})
    assert r.status_code == 200 and r.json() == {"id": VID}
    assert ("marketing.video_figur_vorschlag_anlegen('vibemind', 'Eine freundliche Eule als Sprecherin', "
            "'für Erklärvideos', 'etwa 20 Credits', ") in db.sql[0]


def test_vorschlag_ohne_beschreibung_422_ohne_sql(db, c):
    r = c.post("/api/werkbank/arbeiter/figur-vorschlag", headers=B, json={"mandant": "vibemind"})
    assert r.status_code == 422 and not db.sql


# --- Speichern ----------------------------------------------------------------------------------------------

def test_speichern_ruft_funktion(db, c):
    db.antworten = [[{"s": SETUP}]]
    r = c.post("/api/pult/video-setup/vibemind", headers=P, json={
        "foliensatz": "erklaer", "figur": "tux", "ohne_figur": False, "stimme": "",
        "bild_ordner": ["bilder_a"], "code_ordner": [], "von": "Betreiber"})
    assert r.status_code == 200 and r.json() == {"setup": SETUP}
    assert ("marketing.video_setup_speichern('vibemind', 'erklaer', 'tux', FALSE, NULL, ARRAY['bilder_a']::text[], "
            "ARRAY[]::text[], 'Betreiber')") in db.sql[0]


def test_speichern_422_mit_satz_der_datenbank(db, c):
    db.fehler = [RuntimeError("psql failed: ERROR:  Video-Setup: Unbekannter Foliensatz.\n"
                              "CONTEXT:  PL/pgSQL function marketing.video_setup_speichern line 12")]
    r = c.post("/api/pult/video-setup/vibemind", headers=P, json={"foliensatz": "fremd", "von": "Betreiber"})
    assert r.status_code == 422 and r.json()["detail"] == "Video-Setup: Unbekannter Foliensatz."
    db.fehler = [RuntimeError("psql failed: ERROR:  Unbekannte oder inaktive Marke")]
    with pytest.raises(HTTPException) as e:
        video_setup.speichern("markeb", {}, "Betreiber")
    assert e.value.status_code == 422 and e.value.detail == "Unbekannte oder inaktive Marke"


def test_speichern_fremdschluessel_der_figur_wird_satz(db, c):
    # eine Marke speichert eine Figur, die im selben Augenblick geloescht wird (23503)
    db.fehler = [RuntimeError('psql failed: ERROR:  insert or update on table "video_setup" violates foreign key '
                              'constraint "video_setup_figur_fkey"\nDETAIL:  Key (figur)=(eule) is not present in '
                              'table "video_figuren".')]
    r = c.post("/api/pult/video-setup/vibemind", headers=P, json={"figur": "eule", "von": "Betreiber"})
    assert r.status_code == 422 and r.json()["detail"] == FIGUR_SATZ


def test_speichern_roher_fehler_nie_nach_aussen(db, c):
    db.fehler = [RuntimeError("psql failed: ERROR:  function marketing.video_setup_speichern(text) does not exist")]
    r = c.post("/api/pult/video-setup/vibemind", headers=P, json={"von": "Betreiber"})
    assert r.status_code == 503 and "function" not in r.json()["detail"]


@pytest.mark.parametrize("body", [
    {"von": ""},
    {},
    {"von": "Betreiber", "ohne_figur": "ja"},
    {"von": "Betreiber", "bild_ordner": "bilder_a"},
    {"von": "Betreiber", "code_ordner": [5]},
    {"von": "Betreiber", "figur": 5},
    {"von": "Betreiber", "stimme": ["a"]},
])
def test_speichern_form_422_ohne_sql(db, c, body):
    r = c.post("/api/pult/video-setup/vibemind", headers=P, json=body)
    assert r.status_code == 422 and not db.sql


@pytest.mark.parametrize("werte", [
    {"foliensatz": "erklaer", "figurr": "tux"},
    {"Stimme": "standard"},
    {"von": "Betreiber"},
])
def test_speichern_unbekannter_schluessel_422_ohne_sql(db, werte):
    # ein Tippfehler der Markenseite setzte sonst still einen Wert auf die Vorgabe zurueck
    with pytest.raises(HTTPException) as e:
        video_setup.speichern("vibemind", werte, "Betreiber")
    assert e.value.status_code == 422 and not db.sql


def test_speichern_route_unbekannter_schluessel_422_ohne_sql(db, c):
    r = c.post("/api/pult/video-setup/vibemind", headers=P, json={"von": "Betreiber", "bildordner": ["bilder_a"]})
    assert r.status_code == 422 and not db.sql


def test_speichern_ungueltige_marke_422_ohne_sql(db, c):
    r = c.post("/api/pult/video-setup/Vibe Mind", headers=P, json={"von": "Betreiber"})
    assert r.status_code == 422 and not db.sql


# --- Lesen und fuer_arbeit ----------------------------------------------------------------------------------

def test_lesen_nicht_eingerichtet(db):
    db.antworten = [[{"da": False}]]
    assert video_setup.lesen("vibemind") == {
        "setup": None, "figuren": {"eigene": [], "waehlbar": [], "vorschlaege": []},
        "auswahl": {"stimmen": [], "bild_ordner": [], "code_ordner": [], "foliensaetze": []},
        "eingerichtet": False}
    assert len(db.sql) == 1 and "to_regprocedure('marketing.video_setup_lesen(text)')" in db.sql[0]


def test_lesen_eingerichtet_ohne_adresse_der_hoerprobe(db, c):
    zeile = {"setup": SETUP, "figuren": FIGUREN,
             "stimmen": [{"kennung": "AbCdEfGh1234", "name": "Sprecherin Eins", "art": "premade", "sprache": "de",
                          "hoerprobe": True, "probe": "https://storage.googleapis.com/probe/eins.mp3"},
                         {"kennung": "ZyXwVu987654", "name": "Zwei", "art": None, "sprache": None,
                          "hoerprobe": False}],
             "bild_ordner": ["bilder_a", 5], "code_ordner": [],
             "foliensaetze": [{"name": "erklaer_kurz", "format": "erklaervideo", "fuehrt_zu": "Erklärvideo"}]}
    db.antworten = [[{"da": True}], [zeile]]
    r = c.get("/api/pult/video-setup/vibemind", headers=P)
    assert r.status_code == 200
    assert r.json() == {
        "setup": SETUP, "figuren": FIGUREN,
        "auswahl": {"stimmen": [{"kennung": "AbCdEfGh1234", "name": "Sprecherin Eins", "art": "premade",
                                 "sprache": "de", "hoerprobe": True},
                                {"kennung": "ZyXwVu987654", "name": "Zwei", "art": "", "sprache": "",
                                 "hoerprobe": False}],
                    "bild_ordner": ["bilder_a"], "code_ordner": [],
                    "foliensaetze": [{"name": "erklaer_kurz", "format": "erklaervideo", "fuehrt_zu": "Erklärvideo"}]},
        "eingerichtet": True}
    # die Adresse der Hoerprobe verlaesst die API nie, auch nicht im SQL der Auswahl
    assert "https" not in r.text
    assert "marketing.video_setup_lesen('vibemind')" in db.sql[1]
    assert "marketing.video_figuren_fuer('vibemind')" in db.sql[1]
    assert "angaben->>'probe'" in db.sql[1] and "'probe', angaben" not in db.sql[1]


def test_fuer_arbeit_none_ohne_117(db, caplog):
    db.fehler = [RuntimeError("psql failed: ERROR:  function marketing.video_setup_lesen(unknown) does not exist\n"
                              "LINE 1: SELECT marketing.video_setup_lesen('vibemind') AS s")]
    with caplog.at_level(logging.INFO):
        assert video_setup.fuer_arbeit("vibemind") is None
    assert caplog.records and "vibemind" not in caplog.text


def test_fuer_arbeit_liest_setup(db):
    db.antworten = [[{"s": SETUP}]]
    assert video_setup.fuer_arbeit("vibemind") == SETUP


@pytest.mark.parametrize("mandant, antwort", [
    ("vibemind", [[{"s": "kein Objekt"}]]),
    ("vibemind", []),
    ("Vibe Mind", []),
    (None, []),
    ("vi\x00be", []),
])
def test_fuer_arbeit_wirft_nie(db, mandant, antwort):
    db.antworten = antwort
    assert video_setup.fuer_arbeit(mandant) is None
