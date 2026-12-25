"""Video-Setup je Marke (Plan 2026-12-16-video-setup-je-marke, Aufgaben 2 und 3): Lesen, Speichern, Melden, Figuren
hochladen, Hoerprobe durchreichen, ohne echte DB - FalscheDB wie test_video_api. Nie ein echter Abruf: die Hoerprobe
bekommt ein nachgebautes oeffnen."""
import hashlib
import io
import json
import logging
import os
import re
import struct
import urllib.error
import urllib.request
import urllib.response
import zlib
from email.message import Message

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from starlette.routing import Match

from spaces.marketing.api import medienablage, server, video_setup
from spaces.marketing.sync import _db
from spaces.marketing.tests.test_pult_api import FalscheDB

BK, PK = "bild-k", "pult-k"
ARB = "/api/marke/arbeiter/video-setup"           # Arbeiter-Wege, eingehaengt ueber marke.arbeiter_router
B, P = {"X-Bild-Key": BK}, {"X-Pult-Key": PK}
VID = "0123abcd-4444-4444-4444-444444444444"
SETUP = {"foliensatz": "erklaer", "figur": {"kennung": "tux", "name": "Tux", "schild": "KI-Figur", "nennung": "",
                                            "quelle": "haus", "fassung": "", "bilder": 3},
         "ohne_figur": False, "stimme": None, "bild_ordner": ["bilder_a"], "code_ordner": [], "skills": {},
         "hinweise": [], "figuren_gesperrt": []}
NICHT_LESBAR = {"nicht_lesbar": True}
FIGUREN ={"eigene": [], "waehlbar": [{"kennung": "tux", "name": "Tux"}], "vorschlaege": []}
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

# Jede Arbeiter-Route des Video-Setups. /api/marke/arbeiter/ ist in server.py vom X-API-Key ausgenommen, der eigene
# Schluessel der Route ist der einzige Schutz. test_marke_api.test_arbeiter_praefix_vollstaendig verlangt, dass jede
# Route unter diesem Praefix in dieser Tabelle oder in test_marke_api.ARBEITER_ROUTEN steht.
ARBEITER_ROUTEN = [
    ("post", f"{ARB}/konto-stimmen"),
    ("post", f"{ARB}/ordner"),
    ("post", f"{ARB}/foliensaetze"),
    ("get", f"{ARB}/marke/vibemind"),
    ("post", f"{ARB}/marke/vibemind/skill"),
    ("post", f"{ARB}/figur-vorschlag"),
    ("get", f"{ARB}/figuren/eule/zu"),
    ("get", f"{ARB}/figuren/eule/clip"),
    ("get", f"{ARB}/personen"),
    ("post", f"{ARB}/clip-figur"),
]


MIDDLEWARE_401 = {"error": "invalid api key"}        # Antwort der Middleware in server.py ohne X-API-Key


@pytest.mark.parametrize("methode, pfad", ARBEITER_ROUTEN)
def test_arbeiter_routen_ohne_schluessel_401(db, c, monkeypatch, methode, pfad):
    monkeypatch.setattr(server, "API_KEY", "api-k")
    anfrage = c.get if methode == "get" else (lambda p, **kw: c.post(p, json={}, **kw))
    # 401 kaeme auch von der Middleware; der Koerper zeigt, dass der eigene Schluessel der Route abgelehnt hat
    for kopf in ({}, {"X-Bild-Key": "falsch"}, P):          # P: der Pult-Schluessel ist kein Bild-Schluessel
        r = anfrage(pfad, headers=kopf)
        assert r.status_code == 401 and r.json() != MIDDLEWARE_401, kopf
    assert not db.sql


@pytest.mark.parametrize("methode, pfad", ARBEITER_ROUTEN)
def test_arbeiter_routen_mit_schluessel_ohne_api_key(db, monkeypatch, methode, pfad):
    """Die Ausnahme vom X-API-Key gilt wirklich: API_KEY gesetzt, richtiger X-Bild-Key, KEIN X-API-Key -> die Route
    antwortet selbst (was sie mit dem leeren Koerper macht, ist hier gleich), nie die Middleware."""
    monkeypatch.setattr(server, "API_KEY", "api-k")
    c = TestClient(server.app, raise_server_exceptions=False)
    r = c.get(pfad, headers=B) if methode == "get" else c.post(pfad, headers=B, json={})
    assert r.status_code != 401 and MIDDLEWARE_401["error"] not in r.text


def test_pult_ohne_schluessel_401(db, c, monkeypatch):
    monkeypatch.setattr(server, "API_KEY", "api-k")
    for kopf in ({}, B, {"X-Pult-Key": "falsch"}):
        for r in (c.get("/api/pult/video-setup/vibemind", headers=kopf),
                  c.post("/api/pult/video-setup/vibemind", headers=kopf, json={"von": "Betreiber"})):
            assert r.status_code == 401 and r.json() != MIDDLEWARE_401, kopf
    assert not db.sql


def test_pult_mit_schluessel_ohne_api_key(db, c, monkeypatch):
    """Dasselbe fuer die Markenseite: /api/pult/ ist ausgenommen, der X-Pult-Key genuegt."""
    monkeypatch.setattr(server, "API_KEY", "api-k")
    r = c.get("/api/pult/video-setup/vibemind", headers=P)
    assert r.status_code != 401 and MIDDLEWARE_401["error"] not in r.text


@pytest.mark.parametrize("methode, pfad", [
    ("POST", f"{ARB}/konto-stimmen"), ("POST", f"{ARB}/ordner"),
    ("POST", f"{ARB}/foliensaetze"), ("GET", f"{ARB}/marke/vibemind"),
    ("POST", f"{ARB}/figur-vorschlag"),
    ("POST", f"{ARB}/marke/vibemind/skill"),
    ("GET", "/api/pult/video-setup/vibemind"), ("POST", "/api/pult/video-setup/vibemind"),
    ("GET", f"{ARB}/figuren/eule/zu"),
    ("GET", f"{ARB}/figuren/eule/clip"),
    ("GET", f"{ARB}/personen"),
    ("POST", f"{ARB}/clip-figur"),
])
def test_jeder_weg_trifft_dieses_modul(methode, pfad):
    # eingehaengt ueber die Router von marke.py (dort /{aid}/...-Muster): der erste volle Treffer in der echten App
    # muss hier liegen
    route = _erster_treffer(methode, pfad)
    assert route is not None and route.endpoint.__module__ == video_setup.__name__, (pfad, route)


def _erster_treffer(methode: str, pfad: str):
    scope = {"type": "http", "method": methode, "path": pfad, "root_path": "", "query_string": b"", "headers": []}
    return next((r for r in server.app.routes if r.matches(scope)[0] == Match.FULL), None)


def test_marke_und_video_setup_verdecken_einander_nicht():
    # jede Route aus marke.py und aus diesem Modul, mit Beispielwerten fuer die Parameter, trifft sich selbst zuerst
    from spaces.marketing.api import marke
    geprueft = 0
    for route in server.app.routes:
        if getattr(route, "endpoint", None) is None or route.endpoint.__module__ not in (marke.__name__,
                                                                                        video_setup.__name__):
            continue
        pfad = re.sub(r"\{[^}]+\}", "probe1", route.path)
        for methode in route.methods:
            treffer = _erster_treffer(methode, pfad)
            assert treffer is route, (methode, route.path, getattr(treffer, "path", None))
            geprueft += 1
    assert geprueft > 40
    assert server.app.url_path_for("figur_bild", kennung="eule", bild="zu") == f"{ARB}/figuren/eule/zu"
    assert server.app.url_path_for("setup_ohne_werk", mandant="vibemind") == f"{ARB}/marke/vibemind"
    assert server.app.url_path_for("personen") == f"{ARB}/personen"


# --- Melden -----------------------------------------------------------------------------------------------

def test_konto_stimmen_melden_ruft_gemeldet_setzen(db, c):
    db.antworten = [[{"n": 2}]]
    r = c.post(f"{ARB}/konto-stimmen", headers=B, json={"stimmen": [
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
    r = c.post(f"{ARB}/konto-stimmen", headers=B,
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
    r = c.post(f"{ARB}/{pfad}", headers=B, json=body)
    assert r.status_code == 422 and not db.sql


def test_ordner_melden_filtert_nach_muster(db, c, caplog):
    db.antworten = [[{"bild": 1, "code": 1}]]
    with caplog.at_level(logging.INFO):
        r = c.post(f"{ARB}/ordner", headers=B,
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
    r = c.post(f"{ARB}/ordner", headers=B, json=body)
    assert r.status_code == 422 and not db.sql


def test_ordner_leere_listen_erlaubt(db, c):
    db.antworten = [[{"bild": 0, "code": 0}]]
    r = c.post(f"{ARB}/ordner", headers=B, json={"bild": [], "code": []})
    assert r.status_code == 200 and r.json() == {"ok": True, "bild": 0, "code": 0}
    assert _eintraege(db.sql[0], "bild_ordner") == [] and _eintraege(db.sql[0], "code_ordner") == []


# --- Figur am Clip (Video-Setup-Anschluss, Teil 5) ---------------------------------------------------------------

@pytest.mark.parametrize("figur, sql_figur", [("eule", "'eule'"), (None, "NULL")])
def test_clip_figur_setzt_die_figur(db, c, figur, sql_figur):
    db.antworten = [[{"ok": True}]]
    r = c.post(f"{ARB}/clip-figur", headers=B, json={"szene": VID, "variante": 3, "figur": figur})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert db.sql == [f"SELECT marketing.video_clip_figur_setzen('{VID}'::uuid, 3, {sql_figur}) AS ok"]


def test_clip_figur_nicht_gesetzt_ok_false(db, c):
    db.antworten = [[{"ok": False}]]
    r = c.post(f"{ARB}/clip-figur", headers=B, json={"szene": VID, "variante": 0, "figur": "eule"})
    assert r.status_code == 200 and r.json() == {"ok": False}


@pytest.mark.parametrize("body", [
    {"szene": "keine-uuid", "variante": 1, "figur": "eule"},
    {"szene": VID, "variante": True, "figur": "eule"},
    {"szene": VID, "variante": -1, "figur": "eule"},
    {"szene": VID, "variante": "1", "figur": "eule"},
    {"szene": VID, "variante": 1, "figur": "Eule"},
    {"szene": VID, "variante": 1, "figur": "../x"},
    {"szene": VID, "variante": 1, "figur": 5},
    {"szene": VID, "variante": 1},
    {"szene": 5, "variante": 1, "figur": None},
    {},
])
def test_clip_figur_form_422_ohne_sql(db, c, body):
    r = c.post(f"{ARB}/clip-figur", headers=B, json=body)
    assert r.status_code == 422 and not db.sql


def test_clip_figur_kaputte_antwort_503(db, c):
    db.antworten = [[{"ok": "ja"}]]
    r = c.post(f"{ARB}/clip-figur", headers=B, json={"szene": VID, "variante": 1, "figur": None})
    assert r.status_code == 503


def test_foliensaetze_melden(db, c):
    db.antworten = [[{"n": 2}]]
    r = c.post(f"{ARB}/foliensaetze", headers=B, json={"saetze": [
        {"name": "erklaer_kurz", "format": "erklaervideo", "fuehrt_zu": "Ein Erklärvideo mit drei Teilen",
         "mandant": "allgemein"},
        {"name": "reel-hell", "format": "reel", "mandant": "vibemind"}]})
    assert r.status_code == 200 and r.json() == {"ok": True, "anzahl": 2}
    assert _eintraege(db.sql[0], "foliensatz") == [
        {"kennung": "erklaer_kurz",
         "angaben": {"format": "erklaervideo", "fuehrt_zu": "Ein Erklärvideo mit drei Teilen",
                     "mandant": "allgemein"}},
        {"kennung": "reel-hell", "angaben": {"format": "reel", "mandant": "vibemind"}}]


@pytest.mark.parametrize("mandant", [None, "", "Marke B", "markeb\n", "-vorn", "m" * 42, 5, ["vibemind"]])
def test_foliensatz_meldung_verlangt_mandant(db, c, mandant):
    # mandant ist Pflicht: allgemein oder eine Kennung wie die einer Marke; sonst geht die ganze Meldung zurueck
    satz = {"name": "satz_b", "format": "reel"}
    if mandant is not None:
        satz["mandant"] = mandant
    r = c.post(f"{ARB}/foliensaetze", headers=B,
               json={"saetze": [{"name": "gut", "format": "reel", "mandant": "allgemein"}, satz]})
    assert r.status_code == 422 and r.json()["detail"] == "Meldung: Ungültiger Eintrag."
    assert not db.sql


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
    if isinstance(satz, dict):
        satz = {"mandant": "allgemein", **satz}          # abgelehnt aus dem Grund des Falls, nicht wegen mandant
    r = c.post(f"{ARB}/foliensaetze", headers=B,
               json={"saetze": [{"name": "gut", "format": "reel", "mandant": "allgemein"}, satz]})
    assert r.status_code == 422 and r.json()["detail"] == "Meldung: Ungültiger Eintrag."
    assert not db.sql


def test_meldung_satz_der_datenbank_422(db, c):
    db.fehler = [RuntimeError("psql failed: ERROR:  Meldung: Ungültiger Eintrag.\nCONTEXT:  PL/pgSQL function x")]
    r = c.post(f"{ARB}/konto-stimmen", headers=B, json={"stimmen": [{"kennung": "kurz"}]})
    assert r.status_code == 422 and r.json()["detail"] == "Meldung: Ungültiger Eintrag."


# --- Setup ohne Werk, Skill, Vorschlag (Arbeiter) ---------------------------------------------------------

def test_setup_ohne_werk(db, c):
    db.antworten = [[{"s": SETUP}]]
    r = c.get(f"{ARB}/marke/vibemind", headers=B)
    assert r.status_code == 200 and r.json() == {"setup": SETUP}
    assert "marketing.video_setup_lesen('vibemind')" in db.sql[0]


def test_setup_ohne_werk_reicht_gesperrte_figuren_durch(db, c):
    setup = {**SETUP, "figur": None, "figuren_gesperrt": ["anker", "tux"], "hinweise": ["stimme_nicht_gemeldet"]}
    db.antworten = [[{"s": setup}]]
    r = c.get(f"{ARB}/marke/vibemind", headers=B)
    assert r.status_code == 200 and r.json() == {"setup": setup}


def test_setup_ohne_werk_ohne_117(db, c):
    """117 fehlt (dieselbe Probe wie lesen): {"setup": null} wie heute."""
    db.fehler = [RuntimeError("psql failed: ERROR:  function marketing.video_setup_lesen(unknown) does not exist")]
    db.antworten = [[{"da": False}]]
    r = c.get(f"{ARB}/marke/vibemind", headers=B)
    assert r.status_code == 200 and r.json() == {"setup": None}
    assert "to_regprocedure('marketing.video_setup_lesen(text)')" in db.sql[1]


@pytest.mark.parametrize("fehler, antworten", [
    ([RuntimeError("psql failed: could not connect to server")], [[{"da": True}]]),     # 117 da, Lesen scheitert
    ([RuntimeError("psql failed: x"), RuntimeError("psql failed: y")], []),           # auch die Probe scheitert
    ([], [[{"s": "kein Objekt"}], [{"da": True}]]),                                    # kaputte Antwort
    ([], [[], [{"da": True}]]),                                                        # keine Zeile
])
def test_setup_ohne_werk_nicht_lesbar_503(db, c, fehler, antworten):
    """Fix-Welle W1: ein Setup, das sich nicht lesen laesst, ist kein leeres Setup. Die Route antwortet 503 statt
    {"setup": null}; der PC laesst das Werk warten."""
    db.fehler, db.antworten = fehler, antworten
    r = c.get(f"{ARB}/marke/vibemind", headers=B)
    assert r.status_code == 503 and r.json() == {"detail": video_setup._NICHT_ERREICHBAR}
    assert "psql" not in r.text and "vibemind" not in r.text


def test_setup_ohne_werk_ungueltige_marke_422(db, c):
    r = c.get(f"{ARB}/marke/Vibe Mind", headers=B)
    assert r.status_code == 422 and not db.sql


def test_skill_setzen(db, c):
    db.antworten = [[{"s": {**SETUP, "skills": {"reel": "reel_kurz"}}}], [{"s": SETUP}]]
    r = c.post(f"{ARB}/marke/vibemind/skill", headers=B,
               json={"format": "reel", "skill": "reel_kurz"})
    assert r.status_code == 200 and r.json()["setup"]["skills"] == {"reel": "reel_kurz"}
    assert "marketing.video_setup_skill_setzen('vibemind', 'reel', 'reel_kurz', " in db.sql[0]
    # ohne Skill: der Eintrag des Formats wird geloescht
    r = c.post(f"{ARB}/marke/vibemind/skill", headers=B, json={"format": "reel", "skill": None})
    assert r.status_code == 200 and "video_setup_skill_setzen('vibemind', 'reel', NULL, " in db.sql[1]


def test_skill_satz_der_datenbank_422(db, c):
    db.fehler = [RuntimeError("psql failed: ERROR:  Video-Setup: Ungültiger Skill-Name.")]
    r = c.post(f"{ARB}/marke/vibemind/skill", headers=B,
               json={"format": "reel", "skill": "standard"})
    assert r.status_code == 422 and r.json()["detail"] == "Video-Setup: Ungültiger Skill-Name."


def test_skill_fremd_oder_nicht_gemeldet_422(db, c):
    """Der Skill muss vorher gemeldet und fuer die Marke sichtbar sein (eigen oder allgemein); der Docstring sagt es."""
    db.fehler = [RuntimeError("psql failed: ERROR:  Video-Setup: Unbekannter Foliensatz.")]
    r = c.post(f"{ARB}/marke/vibemind/skill", headers=B, json={"format": "reel", "skill": "satz_b"})
    assert r.status_code == 422 and r.json()["detail"] == "Video-Setup: Unbekannter Foliensatz."
    doku = " ".join(video_setup.skill_setzen.__doc__.split())
    assert ("vorher gemeldet und fuer die Marke sichtbar sein (eigen oder allgemein), sonst 422 "
            '("Unbekannter Foliensatz.")') in doku


def test_vorschlag_anlegen(db, c):
    db.antworten = [[{"id": VID}]]
    r = c.post(f"{ARB}/figur-vorschlag", headers=B, json={
        "mandant": "vibemind", "beschreibung": "Eine freundliche Eule als Sprecherin",
        "wozu": "für Erklärvideos", "preis_hinweis": "etwa 20 Credits"})
    assert r.status_code == 200 and r.json() == {"id": VID}
    assert ("marketing.video_figur_vorschlag_anlegen('vibemind', 'Eine freundliche Eule als Sprecherin', "
            "'für Erklärvideos', 'etwa 20 Credits', ") in db.sql[0]


def test_vorschlag_ohne_beschreibung_422_ohne_sql(db, c):
    r = c.post(f"{ARB}/figur-vorschlag", headers=B, json={"mandant": "vibemind"})
    assert r.status_code == 422 and not db.sql


# --- Speichern ----------------------------------------------------------------------------------------------

def test_speichern_ruft_funktion(db, c):
    db.antworten = [[{"s": SETUP}]]
    r = c.post("/api/pult/video-setup/vibemind", headers=P, json={
        "foliensatz": "erklaer", "figur": "tux", "ohne_figur": False, "stimme": "", "von": "Betreiber"})
    assert r.status_code == 200 and r.json() == {"setup": SETUP}
    assert "marketing.video_setup_speichern('vibemind', 'erklaer', 'tux', FALSE, NULL, 'Betreiber') AS s" in db.sql[0]


@pytest.mark.parametrize("werte", [{"bild_ordner": ["bilder_a"]}, {"code_ordner": []},
                                   {"foliensatz": "erklaer", "bild_ordner": []}])
def test_speichern_ordner_schluessel_422(db, c, werte):
    # die Ordner teilt nur der Ausroll-Weg zu (video_setup_ordner_zuteilen); die Markenseite kann sie nicht setzen
    with pytest.raises(HTTPException) as e:
        video_setup.speichern("vibemind", werte, "Betreiber")
    assert e.value.status_code == 422 and not db.sql
    r = c.post("/api/pult/video-setup/vibemind", headers=P, json={**werte, "von": "Betreiber"})
    assert r.status_code == 422 and not db.sql
    assert not any("zuteilen" in getattr(route, "path", "") for route in server.app.routes)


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
        "auswahl": {"stimmen": [], "foliensaetze": []}, "eingerichtet": False}
    assert len(db.sql) == 1 and "to_regprocedure('marketing.video_setup_lesen(text)')" in db.sql[0]


def test_lesen_eingerichtet_ohne_adresse_der_hoerprobe(db, c):
    zeile = {"setup": SETUP, "figuren": FIGUREN,
             "stimmen": [{"kennung": "AbCdEfGh1234", "name": "Sprecherin Eins", "art": "premade", "sprache": "de",
                          "hoerprobe": True, "probe": "https://storage.googleapis.com/probe/eins.mp3"},
                         {"kennung": "ZyXwVu987654", "name": "Zwei", "art": None, "sprache": None,
                          "hoerprobe": False}],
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
                    "foliensaetze": [{"name": "erklaer_kurz", "format": "erklaervideo", "fuehrt_zu": "Erklärvideo"}]},
        "eingerichtet": True}
    # die Adresse der Hoerprobe verlaesst die API nie, auch nicht im SQL der Auswahl
    assert "https" not in r.text
    assert "marketing.video_setup_lesen('vibemind')" in db.sql[1]
    assert "marketing.video_figuren_fuer('vibemind')" in db.sql[1]
    assert "angaben->>'probe'" in db.sql[1] and "'probe', angaben" not in db.sql[1]
    # die gemeldeten Ordner aller Marken verlassen die API nie; die zugeteilten stehen im Setup
    assert "bild_ordner" not in db.sql[1] and "code_ordner" not in db.sql[1]


def test_lesen_nennt_keine_fremde_marke(db):
    # die Datenbank filtert die Auswahl schon (Bedingung in der Abfrage); was sie an Feldern mitgaebe, reicht die API
    # nicht weiter
    zeile = {"setup": SETUP, "figuren": {"eigene": [], "waehlbar": [{"kennung": "eule", "name": "Eule",
                                                                      "eigen": False}], "vorschlaege": []},
             "stimmen": [],
             "foliensaetze": [{"name": "satz_alle", "format": "reel", "fuehrt_zu": "", "mandant": "markeb"}]}
    db.antworten = [[{"da": True}], [zeile]]
    antwort = video_setup.lesen("vibemind")
    assert "markeb" not in json.dumps(antwort)
    assert antwort["auswahl"]["foliensaetze"] == [{"name": "satz_alle", "format": "reel", "fuehrt_zu": ""}]
    assert "marketing.video_foliensatz_sichtbar('vibemind', kennung)" in db.sql[1]


def test_fuer_arbeit_none_ohne_117(db, caplog):
    db.fehler = [RuntimeError("psql failed: ERROR:  function marketing.video_setup_lesen(unknown) does not exist\n"
                              "LINE 1: SELECT marketing.video_setup_lesen('vibemind') AS s")]
    db.antworten = [[{"da": False}]]
    with caplog.at_level(logging.INFO):
        assert video_setup.fuer_arbeit("vibemind") is None
    assert caplog.records and "vibemind" not in caplog.text
    assert "to_regprocedure('marketing.video_setup_lesen(text)')" in db.sql[1]


def test_fuer_arbeit_liest_setup(db):
    db.antworten = [[{"s": SETUP}]]
    assert video_setup.fuer_arbeit("vibemind") == SETUP
    assert len(db.sql) == 1                                    # gelesen: keine Probe


@pytest.mark.parametrize("zugeteilt", [True, False])
def test_fuer_arbeit_sagt_ob_ordner_zugeteilt(db, zugeteilt):
    """Video-Setup-Anschluss, Teil 2: im selben Lesen steht, ob der Marke je Ordner zugeteilt wurden (ordner_am, auch
    leer zugeteilt). Ohne Zeile in video_setup: False."""
    db.antworten = [[{"s": SETUP, "zugeteilt": zugeteilt}]]
    assert video_setup.fuer_arbeit("vibemind") == {**SETUP, "ordner_zugeteilt": zugeteilt}
    assert len(db.sql) == 1
    assert "marketing.video_setup_lesen('vibemind') AS s" in db.sql[0]
    assert ("EXISTS (SELECT 1 FROM marketing.video_setup WHERE mandant = 'vibemind' AND ordner_am IS NOT NULL) "
            "AS zugeteilt") in db.sql[0]


@pytest.mark.parametrize("wert", [None, "ja", 1])
def test_fuer_arbeit_ohne_lesbares_zugeteilt_ohne_feld(db, wert):
    """Kommt kein Wahrheitswert zurueck, fehlt das Feld (der Arbeiter liest das wie nie zugeteilt); das Setup selbst
    bleibt lesbar wie bisher."""
    db.antworten = [[{"s": SETUP, "zugeteilt": wert}]]
    assert video_setup.fuer_arbeit("vibemind") == SETUP


def test_fuer_arbeit_reicht_gesperrte_figuren_durch(db):
    setup = {**SETUP, "figuren_gesperrt": ["tux"]}
    db.antworten = [[{"s": setup}]]
    assert video_setup.fuer_arbeit("vibemind") == setup


@pytest.mark.parametrize("mandant, fehler, antwort", [
    ("vibemind", [], [[{"s": "kein Objekt"}]]),
    ("vibemind", [], []),
    ("vibemind", [RuntimeError("psql failed: could not connect")], [[{"da": True}]]),
    ("vibemind", [RuntimeError("psql failed: x"), RuntimeError("psql failed: y")], []),
    ("vibemind", [HTTPException(503, "x")], [[{"da": "ja"}]]),
    ("Vibe Mind", [], []),
    (None, [], []),
    ("vi\x00be", [], []),
])
def test_fuer_arbeit_nicht_lesbar(db, caplog, mandant, fehler, antwort):
    """Fix-Welle W1: jeder Fehler ausser einer fehlenden 117 wird die Marke {"nicht_lesbar": True} (nie None, nie
    ein leeres Setup); wirft nie, die Logzeile nennt keine Marke."""
    db.fehler, db.antworten = fehler, antwort
    with caplog.at_level(logging.INFO):
        assert video_setup.fuer_arbeit(mandant) == NICHT_LESBAR
    assert "vibemind" not in caplog.text and "psql failed" not in caplog.text


def test_fuer_arbeit_marke_ungueltig_ohne_117_none(db):
    db.antworten = [[{"da": False}]]
    assert video_setup.fuer_arbeit("Vibe Mind") is None
    assert len(db.sql) == 1 and "to_regprocedure" in db.sql[0]   # nur die Probe, nie die Kennung im SQL


def test_fuer_arbeit_gibt_jedesmal_ein_neues_zeichen(db):
    erstes = video_setup.fuer_arbeit("Vibe Mind")
    erstes["nicht_lesbar"] = False                             # ein Aufrufer, der es veraendert, aendert nichts weiter
    assert video_setup.fuer_arbeit("Vibe Mind") == NICHT_LESBAR


# --- Figuren hochladen (Aufgabe 3) -------------------------------------------------------------------------------------

FASSUNG = re.compile(r"[0-9a-f]{64}")


def _png(kante: int = 800, hoehe: int | None = None, farbe=(200, 30, 30, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (kante, hoehe or kante), farbe).save(buf, "PNG")
    return buf.getvalue()


def _jpg_mit_exif() -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "Probekamera"                 # Hersteller
    exif[0x0110] = "Modell Ortungsfoto"          # Modell
    buf = io.BytesIO()
    Image.new("RGB", (700, 700), (10, 120, 200)).save(buf, "JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _bild(roh: bytes) -> Image.Image:
    bild = Image.open(io.BytesIO(roh))
    bild.load()
    return bild


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    wurzel = tmp_path / "ablage"
    wurzel.mkdir()
    monkeypatch.setenv(medienablage.ENV, str(wurzel))
    for name in medienablage.FLACHE_ENVS:
        monkeypatch.delenv(name, raising=False)
    return wurzel


def _anlegen_sql(sql: str) -> list[str]:
    treffer = re.search(r"marketing\.video_figur_anlegen\((.*)\) AS k", sql)
    assert treffer, sql
    return [t.strip() for t in treffer.group(1).split(", ")]


def test_figur_drei_bilder(db, ablage):
    roh = [_png(farbe=(i * 80, 10, 10, 255)) for i in range(3)]
    db.antworten = [[], [{"k": "eule"}]]
    f = video_setup.figur_anlegen("vibemind", "Eule", roh, "Betreiber")
    assert f["kennung"] == "eule" and f["bilder"] == 3 and FASSUNG.fullmatch(f["fassung"])
    ordner = ablage / "_figuren" / "eule"
    dateien = [(ordner / f"{teil}.png").read_bytes() for teil in ("zu", "halb", "offen")]
    for datei in dateien:
        bild = _bild(datei)
        assert bild.format == "PNG" and bild.size == (640, 640)
    assert len(set(dateien)) == 3
    # Fassung = SHA-256 ueber die drei Dateien in der Reihenfolge zu, halb, offen
    assert f["fassung"] == hashlib.sha256(b"".join(dateien)).hexdigest()
    assert sorted(p.name for p in ordner.iterdir()) == ["halb.png", "offen.png", "zu.png"]
    assert _anlegen_sql(db.sql[1]) == ["'eule'", "'Eule'", "'vibemind'", "3::smallint", f"'{f['fassung']}'", "NULL",
                                       "'Betreiber'"]
    # die Belegung wurde vorher gelesen (Kennung und ihre Nachfolger)
    assert "marketing.video_figuren" in db.sql[0] and "'eule'" in db.sql[0] and "'eule_2'" in db.sql[0]


def test_figur_ein_bild_dreimal(db, ablage):
    db.antworten = [[], [{"k": "eule"}]]
    f = video_setup.figur_anlegen("vibemind", "Eule", [_png()], "Betreiber")
    ordner = ablage / "_figuren" / "eule"
    dateien = [(ordner / f"{teil}.png").read_bytes() for teil in ("zu", "halb", "offen")]
    assert dateien[0] == dateien[1] == dateien[2] and f["bilder"] == 1
    assert f["fassung"] == hashlib.sha256(dateien[0] * 3).hexdigest()
    assert _anlegen_sql(db.sql[1])[3] == "1::smallint"


@pytest.mark.parametrize("name, belegt, kennung", [
    ("Eule Ärmel!", [], "eule_aermel"),
    ("Eule", [{"kennung": "eule"}, {"kennung": "eule_2"}], "eule_3"),
    ("Tux", [{"kennung": "tux"}], "tux_2"),
    ("★ ★", [], "figur"),
    ("E" * 60, [{"kennung": "e" * 30}], "e" * 28 + "_2"),
])
def test_figur_kennung_aus_dem_namen(db, ablage, name, belegt, kennung):
    db.antworten = [belegt, [{"k": kennung}]]
    assert video_setup.figur_anlegen("vibemind", name, [_png()], "Betreiber")["kennung"] == kennung
    assert (ablage / "_figuren" / kennung / "zu.png").is_file()


def test_figur_vorhandener_ordner_wird_nie_ueberschrieben(db, ablage):
    # ein Ordner ohne Zeile (etwa von einem abgebrochenen Lauf) gilt als belegt; seine Dateien bleiben
    alt = ablage / "_figuren" / "eule"
    alt.mkdir(parents=True)
    (alt / "zu.png").write_bytes(b"alt")
    db.antworten = [[], [{"k": "eule_2"}]]
    assert video_setup.figur_anlegen("vibemind", "Eule", [_png()], "Betreiber")["kennung"] == "eule_2"
    assert (alt / "zu.png").read_bytes() == b"alt"


@pytest.mark.parametrize("bilder", [[], [b""], [_png(), _png()], [_png()] * 4, "kein Bild", [_png(), b"", _png()]])
def test_figur_leer_422(db, ablage, bilder):
    with pytest.raises(HTTPException) as e:
        video_setup.figur_anlegen("vibemind", "Eule", bilder, "Betreiber")
    assert e.value.status_code == 422 and e.value.detail.startswith("Figuren: ")
    assert not db.sql and not (ablage / "_figuren").exists()


def test_figur_kein_bild_422(db, ablage):
    # Text, der sich als PNG ausgibt (Name endet auf .png): erkannt wird am Inhalt
    text_png = "zu.png: das ist nur Text".encode()
    for roh in (text_png, b"\x89PNG\r\n\x1a\n" + b"kaputt" * 20, _png()[:200], b"GIF89a" + b"\x00" * 50):
        with pytest.raises(HTTPException) as e:
            video_setup.figur_bild_pruefen(roh)
        assert e.value.status_code == 422
    with pytest.raises(HTTPException):
        video_setup.figur_anlegen("vibemind", "Eule", [text_png], "Betreiber")
    assert not db.sql and not (ablage / "_figuren").exists()


def test_figur_nicht_quadratisch_422(db, ablage):
    with pytest.raises(HTTPException) as e:
        video_setup.figur_bild_pruefen(_png(1000, 970))
    assert e.value.status_code == 422
    # bis 2 % Abweichung gilt als quadratisch
    assert _bild(video_setup.figur_bild_pruefen(_png(1000, 985))).size == (640, 640)
    # drei Bilder muessen gleich gross sein
    with pytest.raises(HTTPException) as e:
        video_setup.figur_anlegen("vibemind", "Eule", [_png(800), _png(800), _png(900)], "Betreiber")
    assert e.value.status_code == 422 and not db.sql


def test_figur_zu_gross_422(db, ablage):
    assert video_setup.FIGUR_BYTES_MAX == 4 * 1024 * 1024 and video_setup.FIGUR_KANTE_MAX == 4096
    assert video_setup.FIGUR_KANTE == 640
    for roh in (_png()[:-12] + b"\x00" * video_setup.FIGUR_BYTES_MAX, _png(4097)):
        with pytest.raises(HTTPException) as e:
            video_setup.figur_bild_pruefen(roh)
        assert e.value.status_code == 422
    assert _bild(video_setup.figur_bild_pruefen(_png(4096))).size == (640, 640)


def test_figur_ohne_aufnahmedaten(db, ablage):
    roh = _jpg_mit_exif()
    assert b"Probekamera" in roh and _bild(roh).getexif()
    neu = video_setup.figur_bild_pruefen(roh)
    bild = _bild(neu)
    assert bild.format == "PNG" and bild.size == (640, 640)
    assert not bild.getexif() and "exif" not in bild.info
    assert b"Probekamera" not in neu and b"Ortungsfoto" not in neu and b"eXIf" not in neu
    # nur der Bildinhalt, keine Text-Bloecke
    assert set(bild.info) <= {"dpi"}


@pytest.mark.parametrize("fehler, status", [
    (RuntimeError("psql failed: ERROR:  Figuren: Höchstens 20 eigene Figuren je Marke."), 422),
    (RuntimeError("psql failed: ERROR:  relation marketing.video_figuren does not exist"), 503),
    (RuntimeError("psql failed: connection refused"), 503),
])
def test_figur_db_fehler_raeumt_dateien(db, ablage, fehler, status):
    db.fehler = [None, fehler]
    with pytest.raises(HTTPException) as e:
        video_setup.figur_anlegen("vibemind", "Eule", [_png()] * 3, "Betreiber")
    assert e.value.status_code == status
    if status == 422:
        assert e.value.detail == "Figuren: Höchstens 20 eigene Figuren je Marke."
    assert list((ablage / "_figuren").iterdir()) == []


def test_figur_db_mehrdeutig_logzeile(db, ablage, caplog):
    # 503 nach moeglichem Commit: die Dateien gehen trotzdem, eine Logzeile ohne Inhalte der Marke sagt es
    db.fehler = [None, RuntimeError("psql failed: connection reset")]
    with caplog.at_level(logging.WARNING), pytest.raises(HTTPException):
        video_setup.figur_anlegen("vibemind", "Eule", [_png()], "Betreiber")
    assert "ohne Bilder" in caplog.text
    assert "vibemind" not in caplog.text and "eule" not in caplog.text.lower()
    caplog.clear()
    # eine klare Ablehnung der Datenbank ist nicht mehrdeutig: keine solche Zeile
    db.fehler = [None, RuntimeError("psql failed: ERROR:  Figuren: Höchstens 20 eigene Figuren je Marke.")]
    with caplog.at_level(logging.WARNING), pytest.raises(HTTPException):
        video_setup.figur_anlegen("vibemind", "Eule", [_png()], "Betreiber")
    assert "ohne Bilder" not in caplog.text


def test_figur_kennung_vor_dem_pfad_geprueft(db, ablage, monkeypatch):
    # nur Kennungen nach dem Muster gehen in einen Pfad, auch wenn die Ableitung aus dem Namen einmal irrt
    monkeypatch.setattr(video_setup, "_figur_kandidaten", lambda name: ["../aussen", "eule"])
    db.antworten = [[]]
    with pytest.raises(HTTPException) as e:
        video_setup.figur_anlegen("vibemind", "Eule", [_png()], "Betreiber")
    assert e.value.status_code == 422 and e.value.detail == video_setup.FIGUR_KENNUNG
    assert not (ablage / "aussen").exists() and list((ablage / "_figuren").iterdir()) == []
    assert len(db.sql) == 1                                  # kein Anlegen in der Datenbank


def _chunk(art: bytes, daten: bytes) -> bytes:
    return len(daten).to_bytes(4, "big") + art + daten + zlib.crc32(art + daten).to_bytes(4, "big")


def test_figur_verfaelschte_idat_pruefsumme_422(db):
    roh = bytearray(_png())
    i = roh.index(b"IDAT")
    laenge = int.from_bytes(roh[i - 4:i], "big")
    roh[i + 4 + laenge] ^= 0xFF                              # erstes Byte der Pruefsumme
    with pytest.raises(HTTPException) as e:
        video_setup.figur_bild_pruefen(bytes(roh))
    assert e.value.status_code == 422 and e.value.detail == video_setup.FIGUR_KAPUTT


def test_figur_kaputtes_exif_422(db):
    # PNG mit kaputtem eXIf-Block: Pillow wirft beim Drehen nach den Aufnahmedaten SyntaxError ("not a TIFF file")
    png = _png()
    i = png.index(b"IDAT") - 4
    with pytest.raises(HTTPException) as e:
        video_setup.figur_bild_pruefen(png[:i] + _chunk(b"eXIf", b"kein TIFF, nur Unsinn") + png[i:])
    assert e.value.status_code == 422 and e.value.detail == video_setup.FIGUR_KAPUTT


def test_figur_jpeg_mit_kaputtem_exif_nie_500(db, monkeypatch):
    # Ein JPEG mit kaputtem Exif nimmt Pillow (11.3) hin: das Bild kommt sauber heraus, der Unsinn nicht
    jpg = io.BytesIO()
    Image.new("RGB", (700, 700), (10, 120, 200)).save(jpg, "JPEG")
    app1 = b"Exif\x00\x00kein TIFF, nur Unsinn"
    roh = jpg.getvalue()[:2] + b"\xff\xe1" + (len(app1) + 2).to_bytes(2, "big") + app1 + jpg.getvalue()[2:]
    neu = video_setup.figur_bild_pruefen(roh)
    assert _bild(neu).size == (640, 640) and b"Unsinn" not in neu
    # wirft Pillow an dieser Stelle doch (andere Fassung, anderes Exif): ein beschaedigtes Bild, nie eine rohe Ausnahme
    from PIL import ImageOps
    for fehler in (SyntaxError("not a TIFF file"), struct.error("unpack requires a buffer"), KeyError(274)):
        def drehen(bild, fehler=fehler):
            raise fehler
        monkeypatch.setattr(ImageOps, "exif_transpose", drehen)
        with pytest.raises(HTTPException) as e:
            video_setup.figur_bild_pruefen(roh)
        assert e.value.status_code == 422 and e.value.detail == video_setup.FIGUR_KAPUTT


def test_figur_mehrbild_jpeg_gilt_als_jpeg(db):
    # ein JPEG mit MPF-Kopf (Mehrbild, etwa von Handys) oeffnet Pillow als MPO; genommen wird das erste Bild
    buf = io.BytesIO()
    erstes, zweites = Image.new("RGB", (700, 700), (200, 10, 10)), Image.new("RGB", (700, 700), (10, 200, 10))
    erstes.save(buf, "MPO", save_all=True, append_images=[zweites])
    roh = buf.getvalue()
    assert roh.startswith(b"\xff\xd8\xff") and _bild(roh).format == "MPO"
    neu = _bild(video_setup.figur_bild_pruefen(roh))
    assert neu.size == (640, 640) and neu.getpixel((320, 320))[0] > 150      # rot: das erste Bild


def test_figur_ohne_ablage_503(db, monkeypatch):
    monkeypatch.delenv(medienablage.ENV, raising=False)
    with pytest.raises(HTTPException) as e:
        video_setup.figur_anlegen("vibemind", "Eule", [_png()], "Betreiber")
    assert e.value.status_code == 503 and not db.sql


@pytest.mark.parametrize("mandant, name, von", [
    ("Vibe Mind", "Eule", "Betreiber"), ("vibemind", "", "Betreiber"), ("vibemind", "   ", "Betreiber"),
    ("vibemind", "x" * 61, "Betreiber"), ("vibemind", 5, "Betreiber"), ("vibemind", "Eule", ""),
])
def test_figur_angaben_422_ohne_sql(db, ablage, mandant, name, von):
    with pytest.raises(HTTPException) as e:
        video_setup.figur_anlegen(mandant, name, [_png()], von)
    assert e.value.status_code == 422 and not db.sql and not (ablage / "_figuren").exists()


def test_figur_freigabe(db):
    db.antworten = [[{"n": 2}]]
    assert video_setup.figur_freigabe("vibemind", "eule", False, "Betreiber") == 2
    assert "marketing.video_figur_freigabe_setzen('eule', 'vibemind', FALSE, 'Betreiber') AS n" in db.sql[0]
    for kennung, freigegeben in (("../x", True), ("Eule", True), ("eule", "ja"), ("eule", None)):
        with pytest.raises(HTTPException) as e:
            video_setup.figur_freigabe("vibemind", kennung, freigegeben, "Betreiber")
        assert e.value.status_code == 422
    assert len(db.sql) == 1


def test_figur_freigabe_satz_der_datenbank(db):
    db.fehler = [RuntimeError("psql failed: ERROR:  Figuren: Unbekannte Figur oder nicht die eigene.")]
    with pytest.raises(HTTPException) as e:
        video_setup.figur_freigabe("markeb", "eule", True, "Betreiber")
    assert e.value.status_code == 422 and e.value.detail == "Figuren: Unbekannte Figur oder nicht die eigene."


def test_figur_loeschen_entfernt_ordner_nach_der_datenbank(db, ablage):
    ordner = ablage / "_figuren" / "eule"
    ordner.mkdir(parents=True)
    (ordner / "zu.png").write_bytes(_png())
    # die Datenbank lehnt ab: der Ordner bleibt
    db.fehler = [RuntimeError("psql failed: ERROR:  Figuren: Unbekannte Figur oder nicht die eigene.")]
    with pytest.raises(HTTPException) as e:
        video_setup.figur_loeschen("markeb", "eule", "Betreiber")
    assert e.value.status_code == 422 and ordner.is_dir()
    db.antworten = [[{"n": 1}]]
    assert video_setup.figur_loeschen("vibemind", "eule", "Betreiber") == 1
    assert "marketing.video_figur_loeschen('eule', 'vibemind', 'Betreiber') AS n" in db.sql[1]
    assert not ordner.exists() and (ablage / "_figuren").is_dir()


@pytest.mark.parametrize("kennung", ["../eule", "..", "", "Eule", "eule/zu", "e" * 31, None])
def test_figur_loeschen_ungueltige_kennung_ohne_sql(db, ablage, kennung):
    nachbar = ablage / "_figuren" / "eule"
    nachbar.mkdir(parents=True)
    with pytest.raises(HTTPException) as e:
        video_setup.figur_loeschen("vibemind", kennung, "Betreiber")
    assert e.value.status_code == 422 and not db.sql and nachbar.is_dir()


def test_vorschlag_stand(db):
    db.antworten = [[{"ok": True}], [{"ok": False}]]
    assert video_setup.vorschlag_stand("vibemind", VID, "verworfen", "Betreiber") is True
    assert (f"marketing.video_figur_vorschlag_stand('{VID}'::uuid, 'vibemind', 'verworfen', 'Betreiber') AS ok"
            in db.sql[0])
    assert video_setup.vorschlag_stand("vibemind", VID, "verworfen", "Betreiber") is False
    with pytest.raises(HTTPException) as e:
        video_setup.vorschlag_stand("vibemind", "keine-uuid", "verworfen", "Betreiber")
    assert e.value.status_code == 422 and len(db.sql) == 2


# --- Figur-Ordner einer geloeschten Marke (Aufgabe 3b, D) --------------------------------------------------------------

def _figur_ordner(ablage, *namen):
    for name in namen:
        (ablage / "_figuren" / name).mkdir(parents=True)
        (ablage / "_figuren" / name / "zu.png").write_bytes(b"png")


def test_figuren_der_marke(db, ablage):
    _figur_ordner(ablage, "eule")
    db.antworten = [[{"kennung": "eule"}, {"kennung": "fuchs"}, {"kennung": "../x"}, "kaputt"]]
    assert video_setup.figuren_der_marke("markeb") == ["eule", "fuchs"]
    assert ("besitzer = 'markeb'" in db.sql[0] and "quelle = 'ablage'" in db.sql[0]
            and "marketing.video_figuren" in db.sql[0])


def test_figuren_der_marke_ohne_ordner_ohne_abfrage(db, ablage, monkeypatch):
    # ohne Ordner _figuren (oder ohne Ablage) gibt es nichts zu entfernen: keine Abfrage
    assert video_setup.figuren_der_marke("markeb") == [] and not db.sql
    monkeypatch.delenv(medienablage.ENV)
    assert video_setup.figuren_der_marke("markeb") == [] and not db.sql


def test_figuren_der_marke_fehler_leer(db, ablage, caplog):
    _figur_ordner(ablage, "eule")
    db.fehler = [RuntimeError("psql failed: connection refused")]
    with caplog.at_level(logging.INFO):
        assert video_setup.figuren_der_marke("markeb") == []
        assert video_setup.figuren_der_marke("Marke B") == []
    assert len(db.sql) == 1 and len(caplog.records) == 2 and "markeb" not in caplog.text


def test_entfernen_nur_genannte(db, ablage):
    _figur_ordner(ablage, "eule", "eule_2", "fuchs", "tux")
    assert video_setup.figuren_ordner_entfernen(["eule", "eule_2", "gibt_es_nicht"]) == 2
    rest = sorted(p.name for p in (ablage / "_figuren").iterdir())
    assert rest == ["fuchs", "tux"] and (ablage / "_figuren" / "tux" / "zu.png").is_file()
    assert video_setup.figuren_ordner_entfernen([]) == 0 and not db.sql


def test_entfernen_ohne_ablage(db, monkeypatch):
    monkeypatch.delenv(medienablage.ENV, raising=False)
    assert video_setup.figuren_ordner_entfernen(["eule"]) == 0


def test_entfernen_prueft_pfad(db, ablage, caplog):
    _figur_ordner(ablage, "eule")
    (ablage / "geheim").mkdir()
    (ablage / "geheim" / "a.txt").write_bytes(b"x")
    (ablage / "_figuren" / "a").mkdir()
    (ablage / "_figuren" / "a" / "b").mkdir()
    with caplog.at_level(logging.INFO):
        assert video_setup.figuren_ordner_entfernen(
            ["..", "../geheim", "a/b", "a\\b", "Eule", "EULE", "", ".", None, 5, "e" * 31]) == 0
    assert (ablage / "_figuren" / "eule" / "zu.png").is_file() and (ablage / "geheim" / "a.txt").is_file()
    assert (ablage / "_figuren" / "a" / "b").is_dir() and (ablage / "_figuren").is_dir()
    assert caplog.records and "geheim" not in caplog.text


def test_entfernen_ueberspringt_verknuepfung(db, ablage, tmp_path, caplog):
    ziel = tmp_path / "fremd"
    ziel.mkdir()
    (ziel / "zu.png").write_bytes(b"fremd")
    (ablage / "_figuren").mkdir()
    link = ablage / "_figuren" / "eule"
    try:
        os.symlink(ziel, link, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            pytest.skip("Das Betriebssystem laesst im Test keine Verknuepfung anlegen")
        import _winapi
        _winapi.CreateJunction(str(ziel), str(link))     # Windows ohne Recht fuer Symlinks: eine Junction
    with caplog.at_level(logging.INFO):
        assert video_setup.figuren_ordner_entfernen(["eule"]) == 0
    assert (ziel / "zu.png").read_bytes() == b"fremd" and os.path.lexists(link)
    assert caplog.records


# --- Arbeiter: Figurbild --------------------------------------------------------------------------------------------

def test_figur_bild_route_nur_ablage(db, c, ablage):
    ordner = ablage / "_figuren" / "eule"
    ordner.mkdir(parents=True)
    (ordner / "halb.png").write_bytes(_png(640))
    db.antworten = [[{"quelle": "ablage"}]]
    r = c.get(f"{ARB}/figuren/eule/halb", headers=B)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content == (ordner / "halb.png").read_bytes()
    assert "marketing.video_figuren" in db.sql[0] and "'eule'" in db.sql[0]
    # eine Figur des Hauses kommt aus dem Repository, nie ueber diese Route
    db.antworten = [[{"quelle": "haus"}]]
    assert c.get(f"{ARB}/figuren/tux/zu", headers=B).status_code == 404
    # unbekannte Figur, fehlende Datei
    db.antworten = [[], [{"quelle": "ablage"}]]
    assert c.get(f"{ARB}/figuren/gibtsnicht/zu", headers=B).status_code == 404
    assert c.get(f"{ARB}/figuren/eule/zu", headers=B).status_code == 404
    gefragt = len(db.sql)
    # ungueltige Kennung oder Bildname: 404 ohne SQL
    for pfad in ("..%2Fx/zu", "Eule/zu", "eule/mund", "eule/zu.png", "eule/..%2Fzu", "eule/ZU"):
        assert c.get(f"{ARB}/figuren/{pfad}", headers=B).status_code == 404, pfad
    for kennung, bild in (("../x", "zu"), ("eule", "../zu"), ("", "zu")):
        with pytest.raises(HTTPException) as e:
            video_setup.figur_bild(kennung, bild, x_bild_key=BK)
        assert e.value.status_code == 404
    assert len(db.sql) == gefragt


def test_figur_bild_route_ohne_schluessel_401(db, c, ablage):
    for kopf in ({}, P, {"X-Bild-Key": "falsch"}):
        assert c.get(f"{ARB}/figuren/eule/zu", headers=kopf).status_code == 401
    assert not db.sql


# --- Personen (Plan 2026-12-24-avatar-lippen, Aufgabe 2) --------------------------------------------------------------

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
PERSON = "sprecherin"


def _person_sql(sql: str) -> list[str]:
    treffer = re.search(r"marketing\.video_figur_person_anlegen\((.*)\) AS k", sql)
    assert treffer, sql
    return [t.strip() for t in treffer.group(1).split(", ")]


def _nichts_gespeichert(ablage) -> bool:
    figuren = ablage / "_figuren"
    return not figuren.exists() or not any(figuren.iterdir())


def test_person_werte():
    assert video_setup.PERSON_BYTES_MAX == 48 * 1024 * 1024 and video_setup.PERSON_DATEI == "clip.mp4"
    assert video_setup.PERSON_ARTEN == ("eigene", "schriftlich")
    assert video_setup.AUSSCHNITTE == ("anfang", "mitte", "ende")


def test_person_anlegen_legt_clip_und_zeile_an(db, ablage):
    db.antworten = [[], [{"k": PERSON}]]
    aus = video_setup.person_anlegen("vibemind", "Sprecherin", MP4, "Person A", "eigene", True, "mitte", "pult")
    assert aus == {"kennung": PERSON, "name": "Sprecherin", "fassung": hashlib.sha256(MP4).hexdigest(),
                   "art": "person"}
    ordner = ablage / "_figuren" / aus["kennung"]
    assert (ordner / "clip.mp4").read_bytes() == MP4
    assert [p.name for p in ordner.iterdir()] == ["clip.mp4"]           # kein Bild, keine halbe Datei
    assert "video_figur_person_anlegen" in db.sql[-1]
    assert _person_sql(db.sql[-1]) == [f"'{PERSON}'", "'Sprecherin'", "'vibemind'", f"'{aus['fassung']}'",
                                       "'Person A'", "'eigene'", "'mitte'", "'pult'"]
    # die Belegung der Kennung wurde vorher gelesen, wie bei einer Bildfigur
    assert "marketing.video_figuren" in db.sql[0] and f"'{PERSON}'" in db.sql[0]


def test_person_anlegen_mov_schriftlich_ende(db, ablage):
    mov = b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 64
    db.antworten = [[], [{"k": PERSON}]]
    aus = video_setup.person_anlegen("vibemind", " Sprecherin ", mov, " Person A ", "schriftlich", True, "ende", "pult")
    assert aus["name"] == "Sprecherin" and (ablage / "_figuren" / PERSON / "clip.mp4").read_bytes() == mov
    assert _person_sql(db.sql[-1])[4:7] == ["'Person A'", "'schriftlich'", "'ende'"]


@pytest.mark.parametrize("clip,person,art,bestaetigt,ausschnitt,satz", [
    (b"", "Person A", "eigene", True, "mitte", video_setup.PERSON_LEER),
    (None, "Person A", "eigene", True, "mitte", video_setup.PERSON_LEER),
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "Person A", "eigene", True, "mitte", video_setup.PERSON_KEIN_VIDEO),
    (b"ftyp" + b"\x00" * 64, "Person A", "eigene", True, "mitte", video_setup.PERSON_KEIN_VIDEO),
    (MP4, "", "eigene", True, "mitte", video_setup.PERSON_NAME),
    (MP4, "   ", "eigene", True, "mitte", video_setup.PERSON_NAME),
    (MP4, "x" * 81, "eigene", True, "mitte", video_setup.PERSON_NAME),
    (MP4, None, "eigene", True, "mitte", video_setup.PERSON_NAME),
    (MP4, "Person A", "eigene", False, "mitte", video_setup.PERSON_EINWILLIGUNG),
    (MP4, "Person A", "eigene", "ja", "mitte", video_setup.PERSON_EINWILLIGUNG),
    (MP4, "Person A", "eigene", 1, "mitte", video_setup.PERSON_EINWILLIGUNG),
    (MP4, "Person A", "muendlich", True, "mitte", video_setup.PERSON_EINWILLIGUNG),
    (MP4, "Person A", None, True, "mitte", video_setup.PERSON_EINWILLIGUNG),
    (MP4, "Person A", "eigene", True, "oben", video_setup.PERSON_AUSSCHNITT),
    (MP4, "Person A", "eigene", True, None, video_setup.PERSON_AUSSCHNITT),
])
def test_person_anlegen_lehnt_ab_und_speichert_nichts(ablage, db, clip, person, art, bestaetigt, ausschnitt, satz):
    with pytest.raises(HTTPException) as f:
        video_setup.person_anlegen("vibemind", "Sprecherin", clip, person, art, bestaetigt, ausschnitt, "pult")
    assert f.value.status_code == 422 and f.value.detail == satz
    assert _nichts_gespeichert(ablage)
    assert not db.sql


def test_person_anlegen_name_der_figur_wie_bildfigur(db, ablage):
    for name in ("", "  ", "x" * 61, None):
        with pytest.raises(HTTPException) as f:
            video_setup.person_anlegen("vibemind", name, MP4, "Person A", "eigene", True, "mitte", "pult")
        assert f.value.status_code == 422 and f.value.detail == video_setup.FIGUR_NAME
    assert _nichts_gespeichert(ablage) and not db.sql


@pytest.mark.parametrize("clip, name, person, art, bestaetigt, ausschnitt, satz", [
    # ab der genannten Stufe ist alles falsch, davor alles richtig: es gilt der erste Grund in der Reihenfolge
    (b"", "", "", "muendlich", False, "oben", video_setup.PERSON_LEER),
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "", "", "muendlich", False, "oben", video_setup.PERSON_KEIN_VIDEO),
    (MP4, "", "", "muendlich", False, "oben", video_setup.FIGUR_NAME),
    (MP4, "Sprecherin", "", "muendlich", False, "oben", video_setup.PERSON_NAME),
    (MP4, "Sprecherin", "Person A", "muendlich", False, "oben", video_setup.PERSON_EINWILLIGUNG),
    (MP4, "Sprecherin", "Person A", "eigene", True, "oben", video_setup.PERSON_AUSSCHNITT),
])
def test_person_anlegen_reihenfolge_der_pruefungen(db, ablage, clip, name, person, art, bestaetigt, ausschnitt, satz):
    with pytest.raises(HTTPException) as f:
        video_setup.person_anlegen("vibemind", name, clip, person, art, bestaetigt, ausschnitt, "pult")
    assert f.value.status_code == 422 and f.value.detail == satz
    assert _nichts_gespeichert(ablage) and not db.sql


def test_person_zu_gross(db, ablage):
    gross = MP4 + b"\x00" * (video_setup.PERSON_BYTES_MAX + 1 - len(MP4))
    assert len(gross) == video_setup.PERSON_BYTES_MAX + 1
    # zu gross kommt vor jedem spaeteren Grund (kein Video, Name, Person, Einwilligung, Ausschnitt)
    for clip, name, person in ((gross, "Sprecherin", "Person A"), (b"\x00" * len(gross), "", "")):
        with pytest.raises(HTTPException) as f:
            video_setup.person_anlegen("vibemind", name, clip, person, "eigene", True, "mitte", "pult")
        assert f.value.status_code == 422 and f.value.detail == video_setup.PERSON_ZU_GROSS
    assert _nichts_gespeichert(ablage) and not db.sql
    # genau an der Grenze geht es
    db.antworten = [[], [{"k": PERSON}]]
    grenze = gross[:-1]
    assert video_setup.person_anlegen("vibemind", "Sprecherin", grenze, "Person A", "eigene", True, "mitte",
                                      "pult")["kennung"] == PERSON
    assert (ablage / "_figuren" / PERSON / "clip.mp4").stat().st_size == video_setup.PERSON_BYTES_MAX


@pytest.mark.parametrize("fehler, status, satz", [
    (RuntimeError("psql failed: connection refused"), 503, None),
    (RuntimeError("psql failed: ERROR:  Figuren: Höchstens 20 eigene Figuren je Marke."), 422,
     "Figuren: Höchstens 20 eigene Figuren je Marke."),
    (RuntimeError("psql failed: ERROR:  Unbekannte oder inaktive Marke"), 422, "Unbekannte oder inaktive Marke"),
    (RuntimeError("psql failed: ERROR:  relation marketing.video_figuren does not exist"), 503, None),
])
def test_person_db_scheitert_raeumt_datei(db, ablage, fehler, status, satz):
    db.fehler = [None, fehler]
    with pytest.raises(HTTPException) as f:
        video_setup.person_anlegen("vibemind", "Sprecherin", MP4, "Person A", "eigene", True, "mitte", "pult")
    assert f.value.status_code == status
    if satz is not None:
        assert f.value.detail == satz
    assert "video_figur_person_anlegen" in db.sql[-1]
    assert not (ablage / "_figuren" / PERSON).exists() and list((ablage / "_figuren").iterdir()) == []


def test_person_db_mehrdeutig_logzeile_ohne_inhalte(db, ablage, caplog):
    db.fehler = [None, RuntimeError("psql failed: connection reset")]
    with caplog.at_level(logging.INFO), pytest.raises(HTTPException):
        video_setup.person_anlegen("vibemind", "Sprecherin", MP4, "Person A", "eigene", True, "mitte", "pult")
    assert "ohne Clip" in caplog.text
    for geheim in ("vibemind", PERSON, "Person A", str(ablage)):
        assert geheim.lower() not in caplog.text.lower()


def test_person_falsche_antwort_raeumt_datei(db, ablage):
    db.antworten = [[], [{"k": "andere"}]]
    with pytest.raises(HTTPException) as f:
        video_setup.person_anlegen("vibemind", "Sprecherin", MP4, "Person A", "eigene", True, "mitte", "pult")
    assert f.value.status_code == 503 and list((ablage / "_figuren").iterdir()) == []


def test_person_ohne_ablage_503(db, monkeypatch):
    monkeypatch.delenv(medienablage.ENV, raising=False)
    with pytest.raises(HTTPException) as f:
        video_setup.person_anlegen("vibemind", "Sprecherin", MP4, "Person A", "eigene", True, "mitte", "pult")
    assert f.value.status_code == 503 and not db.sql


def _person_ordner(ablage, kennung: str = PERSON, clip: bytes = MP4):
    ordner = ablage / "_figuren" / kennung
    ordner.mkdir(parents=True)
    (ordner / "clip.mp4").write_bytes(clip)
    return ordner


def test_clip_route(db, c, ablage):
    _person_ordner(ablage)
    db.antworten = [[{"quelle": "ablage", "art": "person"}]]
    r = c.get(f"{ARB}/figuren/{PERSON}/clip", headers=B)
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4" and r.content == MP4
    assert "marketing.video_figuren" in db.sql[0] and f"'{PERSON}'" in db.sql[0]
    # ohne Schluessel wie figur_bild heute: 401 ohne Abfrage
    gefragt = len(db.sql)
    for kopf in ({}, P, {"X-Bild-Key": "falsch"}):
        assert c.get(f"{ARB}/figuren/{PERSON}/clip", headers=kopf).status_code == 401
    assert len(db.sql) == gefragt
    # unbekannte Kennung, Bildfigur der Ablage (auch mit einer Datei clip.mp4), Figur des Hauses: 404
    eule = ablage / "_figuren" / "eule"
    eule.mkdir()
    (eule / "clip.mp4").write_bytes(MP4)
    db.antworten = [[], [{"quelle": "ablage", "art": "mundbilder"}], [{"quelle": "haus", "art": "mundbilder"}]]
    assert c.get(f"{ARB}/figuren/gibtsnicht/clip", headers=B).status_code == 404
    assert c.get(f"{ARB}/figuren/eule/clip", headers=B).status_code == 404
    assert c.get(f"{ARB}/figuren/tux/clip", headers=B).status_code == 404
    # Person ohne Datei: 404
    db.antworten = [[{"quelle": "ablage", "art": "person"}]]
    (ablage / "_figuren" / PERSON / "clip.mp4").unlink()
    assert c.get(f"{ARB}/figuren/{PERSON}/clip", headers=B).status_code == 404
    # ungueltige Kennung oder Name: 404 ohne Abfrage
    gefragt = len(db.sql)
    for pfad in (f"{PERSON}/clip.mp4", f"{PERSON}/CLIP", "Sprecherin/clip", "..%2Fx/clip"):
        assert c.get(f"{ARB}/figuren/{pfad}", headers=B).status_code == 404, pfad
    assert len(db.sql) == gefragt


def test_clip_route_datenbank_weg_503(db, c, ablage):
    _person_ordner(ablage)
    db.fehler = [RuntimeError("psql failed: connection refused")]
    assert c.get(f"{ARB}/figuren/{PERSON}/clip", headers=B).status_code == 503


def test_bild_route_person(db, c, ablage):
    ordner = _person_ordner(ablage)
    (ordner / "zu.png").write_bytes(_png(640))
    for bild in ("zu", "halb", "offen"):
        db.antworten = [[{"quelle": "ablage", "art": "person"}]]
        assert c.get(f"{ARB}/figuren/{PERSON}/{bild}", headers=B).status_code == 404, bild
    # eine Bildfigur bekommt ihr Bild weiter
    db.antworten = [[{"quelle": "ablage", "art": "mundbilder"}]]
    r = c.get(f"{ARB}/figuren/{PERSON}/zu", headers=B)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"


def test_personen_route(db, c):
    liste = [{"kennung": "person_b", "fassung": "a" * 64}, {"kennung": PERSON, "fassung": "0f" * 32}]
    db.antworten = [[{"personen": liste}]]
    r = c.get(f"{ARB}/personen", headers=B)
    assert r.status_code == 200 and r.json() == {"personen": liste}
    assert "marketing.video_figuren_personen()" in db.sql[0]
    db.antworten = [[{"personen": []}]]
    assert c.get(f"{ARB}/personen", headers=B).json() == {"personen": []}
    # Datenbank nicht erreichbar: 503, nie eine leere Liste (der Arbeiter raeumte sonst seinen Zwischenspeicher)
    db.fehler = [RuntimeError("psql failed: connection refused")]
    assert c.get(f"{ARB}/personen", headers=B).status_code == 503


@pytest.mark.parametrize("antwort", [
    [], [{"personen": None}], [{"personen": "[]"}], [{"personen": {"kennung": PERSON}}],
    [{"personen": [{"kennung": PERSON}]}], [{"personen": [{"kennung": "../x", "fassung": "a" * 64}]}],
    [{"personen": [{"kennung": PERSON, "fassung": "A" * 64}]}], [{"personen": ["sprecherin"]}],
])
def test_personen_route_kaputte_antwort_503(db, c, antwort):
    db.antworten = [antwort]
    assert c.get(f"{ARB}/personen", headers=B).status_code == 503


def test_personen_route_ohne_schluessel_401(db, c):
    for kopf in ({}, P, {"X-Bild-Key": "falsch"}):
        assert c.get(f"{ARB}/personen", headers=kopf).status_code == 401
    assert not db.sql


def test_figur_loeschen_entfernt_clip(db, ablage):
    ordner = _person_ordner(ablage)
    db.antworten = [[{"n": 0}]]
    assert video_setup.figur_loeschen("vibemind", PERSON, "Betreiber") == 0
    assert f"marketing.video_figur_loeschen('{PERSON}', 'vibemind', 'Betreiber') AS n" in db.sql[0]
    assert not (ordner / "clip.mp4").exists() and not ordner.exists() and (ablage / "_figuren").is_dir()


# --- Schluss-Fix F3: Loeschen sagt, ob der Ordner hier lag und weg ist -------------------------------------------

def test_figur_loeschen_mit_ordner_meldet_entfernt(db, ablage):
    ordner = _person_ordner(ablage)
    db.antworten = [[{"n": 0}]]
    assert video_setup.figur_loeschen_mit_ordner("vibemind", PERSON, "Betreiber") == (0, video_setup.ORDNER_ENTFERNT)
    assert f"marketing.video_figur_loeschen('{PERSON}', 'vibemind', 'Betreiber') AS n" in db.sql[0]
    assert not ordner.exists()


def test_figur_loeschen_mit_ordner_ordner_fehlt_hier(db, ablage):
    (ablage / "_figuren").mkdir()
    db.antworten = [[{"n": 0}]]
    assert video_setup.figur_loeschen_mit_ordner("vibemind", PERSON, "Betreiber") == (0, video_setup.ORDNER_NICHT_HIER)
    assert len(db.sql) == 1                                                 # die Datenbank hat geloescht


def test_figur_loeschen_mit_ordner_ohne_ablage(db, monkeypatch):
    monkeypatch.delenv(medienablage.ENV, raising=False)
    for name in medienablage.FLACHE_ENVS:
        monkeypatch.delenv(name, raising=False)
    assert medienablage.wurzel() is None
    db.antworten = [[{"n": 2}]]
    assert video_setup.figur_loeschen_mit_ordner("vibemind", PERSON, "Betreiber") == (2, video_setup.ORDNER_NICHT_HIER)


def test_figur_loeschen_mit_ordner_entfernen_scheitert(db, ablage, monkeypatch, caplog):
    """Schluss-Fix B5: der Ordner lag hier und blieb liegen - nicht "liegt nicht hier"."""
    caplog.set_level(logging.WARNING)
    ordner = _person_ordner(ablage)
    monkeypatch.setattr(video_setup.shutil, "rmtree", lambda pfad, ignore_errors=False: None)   # bleibt liegen
    db.antworten = [[{"n": 0}]]
    assert video_setup.figur_loeschen_mit_ordner("vibemind", PERSON, "Betreiber") == (0, video_setup.ORDNER_BLIEB)
    assert ordner.is_dir()
    assert [r.levelname for r in caplog.records] == ["ERROR"] and PERSON not in caplog.text


def test_figur_loeschen_mit_ordner_entfernen_wirft(db, ablage, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    ordner = _person_ordner(ablage)

    def rmtree(pfad, ignore_errors=False):
        raise PermissionError("gesperrt")
    monkeypatch.setattr(video_setup.shutil, "rmtree", rmtree)
    db.antworten = [[{"n": 1}]]
    assert video_setup.figur_loeschen_mit_ordner("vibemind", PERSON, "Betreiber") == (1, video_setup.ORDNER_BLIEB)
    assert ordner.is_dir()
    assert [r.levelname for r in caplog.records] == ["ERROR"] and "PermissionError" in caplog.text
    assert PERSON not in caplog.text and "vibemind" not in caplog.text and str(ablage) not in caplog.text


def test_figur_loeschen_mit_ordner_verknuepfung_bleibt(db, ablage, tmp_path, caplog):
    """Eine Verknuepfung an der Stelle des Ordners wird nie betreten und nie entfernt: sie bleibt (ORDNER_BLIEB)."""
    caplog.set_level(logging.WARNING)
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    (fremd / "clip.mp4").write_bytes(MP4)
    (ablage / "_figuren").mkdir()
    try:
        os.symlink(fremd, ablage / "_figuren" / PERSON, target_is_directory=True)
    except OSError:
        pytest.skip("Verknuepfungen sind hier nicht erlaubt")
    db.antworten = [[{"n": 0}]]
    assert video_setup.figur_loeschen_mit_ordner("vibemind", PERSON, "Betreiber") == (0, video_setup.ORDNER_BLIEB)
    assert (fremd / "clip.mp4").is_file()
    assert [r.levelname for r in caplog.records] == ["ERROR"]


def test_figur_loeschen_bleibt_eine_zahl(db, ablage):
    (ablage / "_figuren").mkdir()
    db.antworten = [[{"n": 3}]]
    assert video_setup.figur_loeschen("vibemind", PERSON, "Betreiber") == 3


# --- Schluss-Fix F12: gibt es die Funktion aus 121? -----------------------------------------------------------------

def test_personen_eingerichtet(db):
    db.antworten = [[{"da": True}]]
    assert video_setup.personen_eingerichtet() is True
    assert len(db.sql) == 1
    assert f"to_regprocedure('{video_setup.PERSON_FUNKTION}') IS NOT NULL AS da" in db.sql[0]
    assert video_setup.PERSON_FUNKTION == ("marketing.video_figur_person_anlegen(text, text, text, text, text, text, "
                                           "text, text)")


@pytest.mark.parametrize("fehler, antworten", [
    ([], [[{"da": False}]]),
    ([], [[]]),
    ([], [[{"da": "ja"}]]),
    ([RuntimeError("psql failed: could not connect")], []),
    ([HTTPException(503, "x")], []),
])
def test_personen_nicht_eingerichtet(db, fehler, antworten):
    db.fehler, db.antworten = fehler, antworten
    assert video_setup.personen_eingerichtet() is False


# --- Hoerprobe ----------------------------------------------------------------------------------------------------

STIMME = "AbCdEfGh1234"


class FalscheAntwort:
    def __init__(self, roh: bytes = b"ID3-ton", typ: str | None = "audio/mpeg", status: int = 200):
        self.roh, self.status = roh, status
        self.headers = {"Content-Type": typ} if typ is not None else {}
        self.gelesen = None

    def read(self, n: int = -1) -> bytes:
        self.gelesen = n
        return self.roh if n < 0 else self.roh[:n]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FalschesOeffnen:
    """Nachgebautes oeffnen: merkt sich jeden Aufruf, ruft nie das Netz."""
    def __init__(self, antwort=None, fehler: Exception | None = None):
        self.antwort, self.fehler, self.aufrufe = antwort or FalscheAntwort(), fehler, []

    def __call__(self, req, timeout=None):
        self.aufrufe.append((req.full_url, req.get_method(), timeout))
        if self.fehler is not None:
            raise self.fehler
        return self.antwort


def _probe(db, adresse: str | None, oeffnen: FalschesOeffnen, kennung: str = STIMME):
    db.antworten = [[{"probe": adresse}]] if adresse is not None else [[]]
    return video_setup.stimmprobe_holen(kennung, oeffnen=oeffnen)


def _probe_404(db, adresse, oeffnen, kennung: str = STIMME) -> None:
    with pytest.raises(HTTPException) as e:
        _probe(db, adresse, oeffnen, kennung)
    assert e.value.status_code == 404


def test_stimmprobe_hosts(monkeypatch):
    monkeypatch.delenv("MARKETING_STIMMPROBE_HOSTS", raising=False)
    assert video_setup.stimmprobe_hosts() == frozenset({"storage.googleapis.com"})
    monkeypatch.setenv("MARKETING_STIMMPROBE_HOSTS", " Probe.Example.org , ,cdn.example.org")
    assert video_setup.stimmprobe_hosts() == frozenset({"probe.example.org", "cdn.example.org"})
    assert video_setup.STIMMPROBE_MAX == 2 * 1024 * 1024


def test_probe_durchgereicht(db, monkeypatch):
    monkeypatch.delenv("MARKETING_STIMMPROBE_HOSTS", raising=False)
    oeffnen = FalschesOeffnen(FalscheAntwort(b"ID3-ton", "audio/mpeg; charset=binary"))
    assert _probe(db, "https://storage.googleapis.com/probe/eins.mp3", oeffnen) == (b"ID3-ton", "audio/mpeg")
    assert oeffnen.aufrufe == [("https://storage.googleapis.com/probe/eins.mp3", "GET", 10)]
    assert f"'{STIMME}'" in db.sql[0] and "art = 'stimme'" in db.sql[0] and "angaben->>'probe'" in db.sql[0]
    assert oeffnen.antwort.gelesen == video_setup.STIMMPROBE_MAX + 1


def test_probe_eingestellter_rechner(db, monkeypatch):
    monkeypatch.setenv("MARKETING_STIMMPROBE_HOSTS", "cdn.example.org")
    oeffnen = FalschesOeffnen()
    assert _probe(db, "https://cdn.example.org/eins.mp3", oeffnen)[1] == "audio/mpeg"
    _probe_404(db, "https://storage.googleapis.com/probe/eins.mp3", oeffnen)
    assert len(oeffnen.aufrufe) == 1


@pytest.mark.parametrize("adresse", [
    "https://example.org/eins.mp3",
    "https://storage.googleapis.com.example.org/eins.mp3",
    "https://example.org/storage.googleapis.com/eins.mp3",
    "https://example.org/?storage.googleapis.com",
    "https://storage.googleapis.com@example.org/eins.mp3",
    "https://nutzer:geheim@storage.googleapis.com/eins.mp3",
    "https://nutzer@storage.googleapis.com/eins.mp3",
    "https://storage.googleapis.com:443/eins.mp3",
    "https://storage.googleapis.com:8443/eins.mp3",
    "https://storage.googleapis.com:/eins.mp3",
    "https://storage.googleapis.com:x/eins.mp3",
    "https://STORAGE.googleapis.com./eins.mp3",
    "https://127.0.0.1/eins.mp3",
    "https:///eins.mp3",
    "//storage.googleapis.com/eins.mp3",
    "storage.googleapis.com/eins.mp3",
    "https://storage.googleapis.com/eins mp3",
    "https://storage.googleapis.com\\@example.org/eins.mp3",
])
def test_probe_fremder_rechner_404(db, monkeypatch, adresse):
    monkeypatch.delenv("MARKETING_STIMMPROBE_HOSTS", raising=False)
    oeffnen = FalschesOeffnen()
    _probe_404(db, adresse, oeffnen)
    assert oeffnen.aufrufe == []


@pytest.mark.parametrize("adresse", ["http://storage.googleapis.com/eins.mp3", "ftp://storage.googleapis.com/eins.mp3",
                                     "file:///etc/passwd", "javascript:alert(1)"])
def test_probe_http_404(db, adresse):
    oeffnen = FalschesOeffnen()
    _probe_404(db, adresse, oeffnen)
    assert oeffnen.aufrufe == []


def test_probe_umleitung_404(db):
    # der Abruf liefert eine Umleitung (als Antwort oder als Fehler): 404, ihr Ziel wird nie gerufen
    adresse = "https://storage.googleapis.com/probe/eins.mp3"
    for oeffnen in (FalschesOeffnen(FalscheAntwort(status=302)),
                    FalschesOeffnen(fehler=urllib.error.HTTPError(adresse, 302, "Found", {"Location": "https://x"},
                                                                  None))):
        _probe_404(db, adresse, oeffnen)
        assert [a[0] for a in oeffnen.aufrufe] == [adresse]
    # die Vorgabe folgt keiner Umleitung
    assert video_setup._KeineUmleitung().redirect_request(None, None, 302, "Found", {}, "https://x") is None


def _netz_nachbauen(monkeypatch) -> list[str]:
    """https_open des echten Oeffners liefert ohne Netz: erst eine 302 auf einen fremden Rechner, danach Ton.
    Gibt die Liste der wirklich angefragten Adressen zurueck."""
    angefragt: list[str] = []

    def https_open(self, req):
        angefragt.append(req.full_url)
        kopf = Message()
        if len(angefragt) == 1:
            kopf["Location"] = "https://fremd.example.org/umgeleitet.mp3"
            antwort = urllib.response.addinfourl(io.BytesIO(b""), kopf, req.full_url, code=302)
            antwort.msg = "Found"
        else:
            kopf["Content-Type"] = "audio/mpeg"
            antwort = urllib.response.addinfourl(io.BytesIO(b"ID3-ton"), kopf, req.full_url, code=200)
            antwort.msg = "OK"
        return antwort
    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", https_open)
    for name in ("https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    return angefragt


def test_probe_vorgabe_folgt_keiner_umleitung_ohne_netz(db, monkeypatch):
    monkeypatch.delenv("MARKETING_STIMMPROBE_HOSTS", raising=False)
    adresse = "https://storage.googleapis.com/probe/eins.mp3"
    # Gegenprobe: ein gewoehnlicher Oeffner folgt der Umleitung (der Nachbau greift also wirklich)
    angefragt = _netz_nachbauen(monkeypatch)
    with urllib.request.build_opener().open(adresse, timeout=1) as r:
        assert r.read() == b"ID3-ton"
    assert angefragt == [adresse, "https://fremd.example.org/umgeleitet.mp3"]
    # der wirkliche Oeffner des Moduls (oeffnen=None): eine Anfrage, keine Folgeanfrage, 404
    angefragt.clear()
    db.antworten = [[{"probe": adresse}]]
    with pytest.raises(HTTPException) as e:
        video_setup.stimmprobe_holen("AbCdEfGh1234")
    assert e.value.status_code == 404 and angefragt == [adresse]


@pytest.mark.parametrize("antwort", [FalscheAntwort(typ="text/html"), FalscheAntwort(typ=None),
                                     FalscheAntwort(typ="audio"), FalscheAntwort(typ="application/audio/mpeg"),
                                     FalscheAntwort(typ="audio/mpeg\r\nX-Mehr: 1"), FalscheAntwort(status=500)])
def test_probe_kein_ton_404(db, antwort):
    oeffnen = FalschesOeffnen(antwort)
    _probe_404(db, "https://storage.googleapis.com/probe/eins.mp3", oeffnen)
    assert len(oeffnen.aufrufe) == 1


def test_probe_zu_gross_404(db):
    oeffnen = FalschesOeffnen(FalscheAntwort(b"x" * (video_setup.STIMMPROBE_MAX + 1)))
    _probe_404(db, "https://storage.googleapis.com/probe/eins.mp3", oeffnen)
    assert len(oeffnen.aufrufe) == 1
    genau = FalschesOeffnen(FalscheAntwort(b"x" * video_setup.STIMMPROBE_MAX))
    assert len(_probe(db, "https://storage.googleapis.com/probe/eins.mp3", genau)[0]) == video_setup.STIMMPROBE_MAX


@pytest.mark.parametrize("fehler", [urllib.error.URLError("weg"), TimeoutError(), ConnectionResetError()])
def test_probe_netzfehler_404(db, fehler):
    oeffnen = FalschesOeffnen(fehler=fehler)
    _probe_404(db, "https://storage.googleapis.com/probe/eins.mp3", oeffnen)
    assert len(oeffnen.aufrufe) == 1


def test_probe_unbekannte_kennung_404(db):
    oeffnen = FalschesOeffnen()
    _probe_404(db, None, oeffnen)                         # keine gemeldete Stimme mit dieser Kennung
    _probe_404(db, "", oeffnen)                           # Stimme ohne Hoerprobe
    assert len(db.sql) == 2
    for kennung in ("kurz", "../AbCdEfGh1234", "AbCdEfGh1234/x", "konto:AbCdEfGh1234", "", None):
        with pytest.raises(HTTPException) as e:
            video_setup.stimmprobe_holen(kennung, oeffnen=oeffnen)
        assert e.value.status_code == 404
    assert len(db.sql) == 2 and oeffnen.aufrufe == []
