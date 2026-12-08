"""Reels und Folgen loeschen (Pult-Wege, Migration 105) ohne echte DB - FalscheDB wie test_video_api.

Loeschen ist endgueltig: hier nur erfundene Dateien unter tmp_path (Ablage der Laeden und eigene Ablage je Firma)
und eine falsche Datenbank. Firmen und Dateinamen sind erfunden."""
from __future__ import annotations

import json
import os

import pytest
from fastapi.testclient import TestClient

from spaces.marketing.api import loeschen, medienablage, server
from spaces.marketing.sync import _db
from spaces.marketing.tests.test_pult_api import FalscheDB

PK = "pult-k"
P = {"X-Pult-Key": PK}
AID = "0123abcd-5555-4555-8555-555555555555"
FIRMA = "alpha"
MP4, JPG, MP3 = "vid-0123abcd-probe.mp4", "vid-0123abcd-probe.jpg", "pod-0123abcd-probe.mp3"
MP4_B, JPG_B = "vid-4567cdef-probe-zwei.mp4", "vid-4567cdef-probe-zwei.jpg"

# art -> (Pfad-Teil, Funktionsvorsatz, Dateien des Auftrags)
ARTEN = {"reel": ("video", "video", [MP4, JPG]), "folge": ("ton", "ton", [MP3])}


@pytest.fixture
def db(monkeypatch, tmp_path):
    f = FalscheDB()
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setenv("MARKETING_PULT_KEY", PK)
    laeden, ablage = tmp_path / "laeden", tmp_path / "ablage"
    (ablage / FIRMA).mkdir(parents=True)
    laeden.mkdir()
    monkeypatch.setenv("MARKETING_BILD_ORDNER", str(laeden))
    monkeypatch.setenv("MARKETING_FIRMEN_ABLAGE", str(ablage))
    monkeypatch.delenv("MARKETING_MEDIEN_ORDNER", raising=False)
    f.laeden, f.eigen = laeden, ablage / FIRMA
    return f


@pytest.fixture
def c():
    return TestClient(server.app)


def _anlegen(db, *namen):
    for n in namen:
        (db.laeden / n).write_bytes(b"probe")
        (db.eigen / n).write_bytes(b"probe")


def _weg(db, name) -> bool:
    return not (db.laeden / name).exists() and not (db.eigen / name).exists()


def _url(art):
    return f"/api/pult/{ARTEN[art][0]}/{AID}/loeschen"


def _ok(dateien, behaelt=False):
    return [{"ergebnis": {"ok": True, "dateien": dateien, "sales_behaelt": behaelt}}]


# --- Schluessel und Formen ------------------------------------------------------------------------

@pytest.mark.parametrize("art", ARTEN)
def test_schluessel_pflicht(db, c, art):
    teil = ARTEN[art][0]
    for kopf in ({}, {"X-Pult-Key": "falsch"}):
        assert c.post(_url(art), headers=kopf, json={"mandant": FIRMA}).status_code == 401
        assert c.post(f"/api/pult/{teil}/loeschen-fehlgeschlagene", headers=kopf,
                      json={"mandant": FIRMA}).status_code == 401
    assert not db.sql


@pytest.mark.parametrize("art", ARTEN)
def test_ohne_mandant_422_ohne_sql(db, c, art):
    teil = ARTEN[art][0]
    assert c.post(_url(art), headers=P, json={}).status_code == 422
    assert c.post(_url(art), headers=P, json={"mandant": "../x"}).status_code == 422
    assert c.post(f"/api/pult/{teil}/loeschen-fehlgeschlagene", headers=P, json={}).status_code == 422
    assert not db.sql


@pytest.mark.parametrize("art", ARTEN)
def test_kaputte_id_404_ohne_sql(db, c, art):
    r = c.post(f"/api/pult/{ARTEN[art][0]}/keine-uuid/loeschen", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 404 and not db.sql


# --- Einzeln loeschen -----------------------------------------------------------------------------

@pytest.mark.parametrize("art", ARTEN)
def test_ok_entfernt_beide_kopien(db, c, art):
    _, vorsatz, dateien = ARTEN[art]
    _anlegen(db, *dateien)
    db.antworten = [_ok(dateien), [{"ergebnis": len(dateien)}]]
    r = c.post(_url(art), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "grund": "", "dateien_entfernt": 2 * len(dateien), "sales_behaelt": False}
    assert all(_weg(db, n) for n in dateien)
    sql = db.sql[0]
    assert f"marketing.{vorsatz}_loeschen(" in sql and f"'{AID}'::uuid" in sql and f"'{FIRMA}'" in sql
    assert "DELETE" not in sql.upper()


@pytest.mark.parametrize("art", ARTEN)
def test_sales_behaelt_laesst_laeden_datei_liegen(db, c, art):
    dateien = ARTEN[art][2]
    _anlegen(db, *dateien)
    db.antworten = [_ok(dateien, behaelt=True)]
    r = c.post(_url(art), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "grund": "", "dateien_entfernt": len(dateien), "sales_behaelt": True}
    for n in dateien:
        assert (db.laeden / n).exists() and not (db.eigen / n).exists()
    assert len(db.sql) == 1                       # keine Zuordnung freigegeben


@pytest.mark.parametrize("art, grund", [("reel", "unbekannt"), ("reel", "laeuft"), ("reel", "neubau"),
                                        ("reel", "auftrag"), ("folge", "unbekannt"), ("folge", "laeuft")])
def test_absage_mit_grund_keine_datei_weg(db, c, art, grund):
    dateien = ARTEN[art][2]
    _anlegen(db, *dateien)
    db.antworten = [[{"ergebnis": {"ok": False, "grund": grund}}]]
    r = c.post(_url(art), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"ok": False, "grund": grund}
    for n in dateien:
        assert (db.laeden / n).exists() and (db.eigen / n).exists()
    assert len(db.sql) == 1


@pytest.mark.parametrize("art", ARTEN)
def test_ergebnis_als_json_text(db, c, art):
    dateien = ARTEN[art][2]
    _anlegen(db, *dateien)
    db.antworten = [[{"ergebnis": json.dumps({"ok": True, "dateien": dateien, "sales_behaelt": False})}],
                    [{"ergebnis": len(dateien)}]]
    r = c.post(_url(art), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 2 * len(dateien)
    assert all(_weg(db, n) for n in dateien)


@pytest.mark.parametrize("art", ARTEN)
def test_db_fehler_503_keine_datei_weg(db, c, art):
    dateien = ARTEN[art][2]
    _anlegen(db, *dateien)
    db.fehler = [RuntimeError("Verbindung weg")]
    r = c.post(_url(art), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 503 and r.json()["detail"] == "Marketing-Datenbank nicht erreichbar"
    for n in dateien:
        assert (db.laeden / n).exists() and (db.eigen / n).exists()


@pytest.mark.parametrize("roh", [None, "kein json", "[1, 2]", 7, ["ok"]])
def test_unbrauchbares_ergebnis_503(db, c, roh):
    _anlegen(db, MP4)
    db.antworten = [[{"ergebnis": roh}]]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 503 and (db.laeden / MP4).exists() and (db.eigen / MP4).exists()


def test_keine_zeile_503(db, c):
    db.antworten = [[]]
    assert c.post(_url("reel"), headers=P, json={"mandant": FIRMA}).status_code == 503


def test_nur_textnamen_werden_entfernt(db, c):
    _anlegen(db, MP4)
    db.antworten = [_ok([MP4, 7, None, {"x": 1}]), [{"ergebnis": 1}]]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 2 and _weg(db, MP4)


def test_fehlende_sales_angabe_laesst_laeden_datei_liegen(db, c):
    # ohne ausdrueckliches sales_behaelt=false nie aus der Ablage der Laeden loeschen (endgueltig, fail-closed)
    _anlegen(db, MP4)
    db.antworten = [[{"ergebnis": {"ok": True, "dateien": [MP4]}}]]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["sales_behaelt"] is True
    assert (db.laeden / MP4).exists() and not (db.eigen / MP4).exists() and len(db.sql) == 1


def test_aufruf_im_prozess(db):
    # die Oberflaeche ruft die Wege als Funktion auf (aid=, payload=, x_pult_key=)
    _anlegen(db, MP3)
    db.antworten = [_ok([MP3]), [{"ergebnis": 1}]]
    antwort = loeschen.pult_folge_loeschen(aid=AID, payload={"mandant": FIRMA}, x_pult_key=PK)
    assert antwort == {"ok": True, "grund": "", "dateien_entfernt": 2, "sales_behaelt": False}
    db.antworten = [[{"ergebnis": {"anzahl": 0, "eintraege": []}}]]
    assert loeschen.pult_reels_aufraeumen(payload={"mandant": FIRMA}, x_pult_key=PK) == \
        {"anzahl": 0, "dateien_entfernt": 0}


# --- Zuordnung Datei -> Firma ---------------------------------------------------------------------

@pytest.mark.parametrize("art", ARTEN)
def test_zuordnung_nur_fuer_entfernte_dateien(db, c, art):
    _, _, dateien = ARTEN[art]
    _anlegen(db, *dateien)
    db.antworten = [_ok(dateien), [{"ergebnis": len(dateien)}]]
    assert c.post(_url(art), headers=P, json={"mandant": FIRMA}).status_code == 200
    assert len(db.sql) == 2
    zweit = db.sql[1]
    assert f"marketing.medien_zuordnung_loeschen('{FIRMA}', ARRAY[" in zweit and "]::text[]" in zweit
    for n in dateien:
        assert f"'{n}'" in zweit
    assert "DELETE" not in zweit.upper()


def test_zuordnung_auch_fuer_schon_fehlende_datei(db, c):
    # liegt die Datei schon nicht mehr bei den Laeden, ist sie nachweislich weg -> Zeile darf gehen
    db.antworten = [_ok([MP4]), [{"ergebnis": 1}]]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 0
    assert len(db.sql) == 2 and f"'{MP4}'" in db.sql[1]


def test_entfernen_scheitert_kein_aufruf_fuer_diesen_namen(db, c, monkeypatch):
    _anlegen(db, MP4, JPG)
    echt = os.remove

    def remove(pfad, *a, **k):
        if os.path.basename(pfad) == MP4 and os.path.dirname(pfad) == str(db.laeden):
            raise PermissionError("gesperrt")
        return echt(pfad, *a, **k)
    monkeypatch.setattr(medienablage.os, "remove", remove)
    db.antworten = [_ok([MP4, JPG]), [{"ergebnis": 1}]]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 3
    assert (db.laeden / MP4).exists()
    assert len(db.sql) == 2 and f"'{JPG}'" in db.sql[1] and f"'{MP4}'" not in db.sql[1]


def test_alle_entfernen_scheitern_kein_aufruf(db, c, monkeypatch):
    _anlegen(db, MP4)

    def remove(pfad, *a, **k):
        raise PermissionError("gesperrt")
    monkeypatch.setattr(medienablage.os, "remove", remove)
    db.antworten = [_ok([MP4])]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 0 and len(db.sql) == 1


def test_sales_behaelt_kein_zuordnungsaufruf(db, c):
    # auch wenn die Laeden-Datei schon fehlt: Sales braucht sie, die Zuordnung bleibt
    db.antworten = [_ok([MP4], behaelt=True)]
    assert c.post(_url("reel"), headers=P, json={"mandant": FIRMA}).status_code == 200
    assert len(db.sql) == 1


def test_ohne_laeden_ordner_kein_zuordnungsaufruf(db, c, monkeypatch):
    _anlegen(db, MP4)
    monkeypatch.delenv("MARKETING_BILD_ORDNER")
    db.antworten = [_ok([MP4])]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 1
    assert (db.laeden / MP4).exists() and not (db.eigen / MP4).exists() and len(db.sql) == 1


@pytest.mark.parametrize("fehler", [RuntimeError("Verbindung weg"), RuntimeError("ERROR:  abgelehnt")])
def test_zuordnungsaufruf_wirft_antwort_bleibt_ok(db, c, fehler):
    _anlegen(db, MP4)
    db.antworten = [_ok([MP4])]
    db.fehler = [None, fehler]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "grund": "", "dateien_entfernt": 2, "sales_behaelt": False}
    assert len(db.sql) == 2 and _weg(db, MP4)


# --- Sammelweg: alle fehlgeschlagenen -------------------------------------------------------------

def test_sammelweg_reels_je_eintrag_richtig(db, c):
    _anlegen(db, MP4, JPG, MP4_B, JPG_B)
    db.antworten = [[{"ergebnis": {"anzahl": 3, "eintraege": [
        {"dateien": [MP4, JPG], "sales_behaelt": False},
        {"dateien": [MP4_B, JPG_B], "sales_behaelt": True}]}}], [{"ergebnis": 2}]]
    r = c.post("/api/pult/video/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"anzahl": 3, "dateien_entfernt": 6}
    assert _weg(db, MP4) and _weg(db, JPG)
    for n in (MP4_B, JPG_B):
        assert (db.laeden / n).exists() and not (db.eigen / n).exists()
    erst = db.sql[0]
    assert f"marketing.video_loeschen_fehlgeschlagene('{FIRMA}')" in erst and "DELETE" not in erst.upper()
    assert len(db.sql) == 2
    assert f"'{MP4}'" in db.sql[1] and f"'{JPG}'" in db.sql[1]
    assert f"'{MP4_B}'" not in db.sql[1] and f"'{JPG_B}'" not in db.sql[1]


def test_sammelweg_folgen(db, c):
    zwei = "pod-4567cdef-probe-zwei.mp3"
    _anlegen(db, MP3, zwei)
    db.antworten = [[{"ergebnis": json.dumps({"anzahl": 2, "eintraege": [
        {"dateien": [MP3], "sales_behaelt": True}, {"dateien": [zwei], "sales_behaelt": False}]})}],
        [{"ergebnis": 1}]]
    r = c.post("/api/pult/ton/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"anzahl": 2, "dateien_entfernt": 3}
    assert (db.laeden / MP3).exists() and not (db.eigen / MP3).exists() and _weg(db, zwei)
    assert "marketing.ton_loeschen_fehlgeschlagene(" in db.sql[0]
    assert len(db.sql) == 2 and f"'{zwei}'" in db.sql[1] and f"'{MP3}'" not in db.sql[1]


def test_sammelweg_nichts_frei_kein_zuordnungsaufruf(db, c):
    db.antworten = [[{"ergebnis": {"anzahl": 1, "eintraege": []}}]]
    r = c.post("/api/pult/video/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"anzahl": 1, "dateien_entfernt": 0} and len(db.sql) == 1


def test_sammelweg_zuordnung_wirft_bleibt_ok(db, c):
    _anlegen(db, MP3)
    db.antworten = [[{"ergebnis": {"anzahl": 1, "eintraege": [{"dateien": [MP3], "sales_behaelt": False}]}}]]
    db.fehler = [None, RuntimeError("Verbindung weg")]
    r = c.post("/api/pult/ton/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"anzahl": 1, "dateien_entfernt": 2}


@pytest.mark.parametrize("roh", [None, "kein json", {"anzahl": "drei", "eintraege": []},
                                 {"anzahl": 1, "eintraege": "x"}, {"anzahl": True, "eintraege": []}])
def test_sammelweg_unbrauchbar_503_keine_datei_weg(db, c, roh):
    _anlegen(db, MP4)
    db.antworten = [[{"ergebnis": roh}]]
    r = c.post("/api/pult/video/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 503 and (db.laeden / MP4).exists() and (db.eigen / MP4).exists()


def test_sammelweg_db_fehler_503(db, c):
    db.fehler = [RuntimeError("Verbindung weg")]
    r = c.post("/api/pult/ton/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 503


def test_server_haengt_die_wege_ein():
    wege = {(getattr(r, "path", ""), m) for r in server.app.routes for m in getattr(r, "methods", set()) or ()}
    for pfad in ("/api/pult/video/{aid}/loeschen", "/api/pult/ton/{aid}/loeschen",
                 "/api/pult/video/loeschen-fehlgeschlagene", "/api/pult/ton/loeschen-fehlgeschlagene"):
        assert (pfad, "POST") in wege
    assert loeschen.ARTEN == {"reel": "video", "folge": "ton"}
