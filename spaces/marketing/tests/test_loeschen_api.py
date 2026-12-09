"""Reels und Folgen loeschen (Pult-Wege, Migration 105) ohne echte DB - FalscheDB wie test_video_api.

Loeschen ist endgueltig: hier nur erfundene Dateien unter tmp_path (Ablage der Laeden und eigene Ablage je Firma)
und eine falsche Datenbank. Firmen und Dateinamen sind erfunden."""
from __future__ import annotations

import inspect
import json
import logging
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
ALLE_NAMEN = (MP4, JPG, MP3, MP4_B, JPG_B)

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
    f.laeden, f.eigen, f.wurzel = laeden, ablage / FIRMA, tmp_path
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


def _nur_die_loeschfunktion(db):
    """Genau ein SQL je Anfrage, und nie etwas an der Zuordnung Datei -> Firma."""
    assert len(db.sql) == 1, db.sql
    assert not any("medien_zuordnung" in s or "medien_mandant" in s for s in db.sql)


def _warnungen(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records
            if r.name == loeschen.__name__ and r.levelno == logging.WARNING]


def _ohne_titel_und_pfad(db, texte):
    for t in texte:
        assert "Probe" not in t and "probe" not in t                  # kein Titel, kein Titelkennwort
        assert not any(n in t for n in ALLE_NAMEN)                    # keine Dateinamen
        assert str(db.wurzel) not in t and os.sep + "laeden" not in t and os.sep + "ablage" not in t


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
    db.antworten = [_ok(dateien)]
    r = c.post(_url(art), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "grund": "", "dateien_entfernt": 2 * len(dateien), "sales_behaelt": False}
    assert all(_weg(db, n) for n in dateien)
    sql = db.sql[0]
    assert f"marketing.{vorsatz}_loeschen(" in sql and f"'{AID}'::uuid" in sql and f"'{FIRMA}'" in sql
    assert "DELETE" not in sql.upper()
    _nur_die_loeschfunktion(db)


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
    _nur_die_loeschfunktion(db)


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
    db.antworten = [[{"ergebnis": json.dumps({"ok": True, "dateien": dateien, "sales_behaelt": False})}]]
    r = c.post(_url(art), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 2 * len(dateien)
    assert all(_weg(db, n) for n in dateien)
    _nur_die_loeschfunktion(db)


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
    db.antworten = [_ok([MP4, 7, None, {"x": 1}])]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 2 and _weg(db, MP4)


def test_fehlende_sales_angabe_laesst_laeden_datei_liegen(db, c):
    # ohne ausdrueckliches sales_behaelt=false nie aus der Ablage der Laeden loeschen (endgueltig, fail-closed)
    _anlegen(db, MP4)
    db.antworten = [[{"ergebnis": {"ok": True, "dateien": [MP4]}}]]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["sales_behaelt"] is True
    assert (db.laeden / MP4).exists() and not (db.eigen / MP4).exists() and len(db.sql) == 1


def test_ohne_laeden_ordner_nur_die_eigene_kopie(db, c, monkeypatch):
    _anlegen(db, MP4)
    monkeypatch.delenv("MARKETING_BILD_ORDNER")
    db.antworten = [_ok([MP4])]
    r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 1
    assert (db.laeden / MP4).exists() and not (db.eigen / MP4).exists()
    _nur_die_loeschfunktion(db)


def test_aufruf_im_prozess(db):
    # die Oberflaeche ruft die Wege als Funktion auf (aid=, payload=, x_pult_key=)
    _anlegen(db, MP3)
    db.antworten = [_ok([MP3])]
    antwort = loeschen.pult_folge_loeschen(aid=AID, payload={"mandant": FIRMA}, x_pult_key=PK)
    assert antwort == {"ok": True, "grund": "", "dateien_entfernt": 2, "sales_behaelt": False}
    db.antworten = [[{"ergebnis": {"anzahl": 0, "eintraege": []}}]]
    assert loeschen.pult_reels_aufraeumen(payload={"mandant": FIRMA}, x_pult_key=PK) == \
        {"anzahl": 0, "dateien_entfernt": 0}


# --- Zuordnung Datei -> Firma bleibt immer ----------------------------------------------------------
# Keine Zeile in marketing.medien_mandant hiesse "fuer alle Firmen sichtbar", und eine zweite API-Instanz auf
# einem anderen Rechner (eigener Medienordner, dieselbe Datenbank) kann noch eine Kopie haben.

@pytest.mark.parametrize("art", ARTEN)
@pytest.mark.parametrize("behaelt", [False, True])
@pytest.mark.parametrize("vorhanden", [True, False])
def test_einzeln_zuordnung_bleibt(db, c, art, behaelt, vorhanden):
    dateien = ARTEN[art][2]
    if vorhanden:
        _anlegen(db, *dateien)
    db.antworten = [_ok(dateien, behaelt=behaelt)]
    r = c.post(_url(art), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["sales_behaelt"] is behaelt
    _nur_die_loeschfunktion(db)


@pytest.mark.parametrize("art", ARTEN)
@pytest.mark.parametrize("behaelt", [False, True])
@pytest.mark.parametrize("vorhanden", [True, False])
def test_sammelweg_zuordnung_bleibt(db, c, art, behaelt, vorhanden):
    teil, vorsatz, dateien = ARTEN[art]
    if vorhanden:
        _anlegen(db, *dateien)
    db.antworten = [[{"ergebnis": {"anzahl": 1, "eintraege": [{"dateien": dateien, "sales_behaelt": behaelt}]}}]]
    r = c.post(f"/api/pult/{teil}/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["anzahl"] == 1
    assert f"marketing.{vorsatz}_loeschen_fehlgeschlagene(" in db.sql[0]
    _nur_die_loeschfunktion(db)


def test_quelltext_ruft_keine_zuordnung():
    quelle = inspect.getsource(loeschen).replace(loeschen.__doc__, "")   # der Kopf darf die Regel erklaeren
    assert "medien_zuordnung" not in quelle and "medien_mandant" not in quelle
    assert "fehlt_in_laeden" not in quelle and not hasattr(medienablage, "fehlt_in_laeden")


# --- Teilweise entfernt: Warnung ohne Titel und Pfad ----------------------------------------------------

def test_einzeln_datei_fehlt_im_eigenen_ordner_warnt(db, c, caplog):
    _anlegen(db, JPG)                                      # MP4 liegt nirgends mehr
    db.antworten = [_ok([MP4, JPG])]
    with caplog.at_level(logging.WARNING, logger=loeschen.__name__):
        r = c.post(_url("reel"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 2
    (text,) = _warnungen(caplog)
    assert "reel" in text and AID[:8] in text and AID not in text and FIRMA in text
    assert "erwartet 2" in text and "entfernt 1" in text
    _ohne_titel_und_pfad(db, [text])
    _nur_die_loeschfunktion(db)


def test_einzeln_entfernen_scheitert_warnt(db, c, monkeypatch, caplog):
    _anlegen(db, MP3)

    def remove(pfad, *a, **k):
        raise PermissionError("gesperrt")
    monkeypatch.setattr(medienablage.os, "remove", remove)
    db.antworten = [_ok([MP3])]
    with caplog.at_level(logging.WARNING, logger=loeschen.__name__):
        r = c.post(_url("folge"), headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json()["dateien_entfernt"] == 0
    (text,) = _warnungen(caplog)
    assert "folge" in text and AID[:8] in text and "erwartet 1" in text and "entfernt 0" in text
    _ohne_titel_und_pfad(db, [text])
    _nur_die_loeschfunktion(db)


@pytest.mark.parametrize("art", ARTEN)
@pytest.mark.parametrize("behaelt", [False, True])
def test_einzeln_alles_entfernt_keine_warnung(db, c, caplog, art, behaelt):
    dateien = ARTEN[art][2]
    _anlegen(db, *dateien)
    db.antworten = [_ok(dateien, behaelt=behaelt)]
    with caplog.at_level(logging.WARNING, logger=loeschen.__name__):
        assert c.post(_url(art), headers=P, json={"mandant": FIRMA}).status_code == 200
    assert _warnungen(caplog) == []


def test_ohne_eigenen_ordner_keine_warnung(db, c, monkeypatch, caplog):
    # ohne eigene Ablage (oder ohne Ordner der Firma) kann dort nichts liegen: kein Rest, keine Warnung
    monkeypatch.delenv("MARKETING_FIRMEN_ABLAGE")
    db.antworten = [_ok([MP4])]
    with caplog.at_level(logging.WARNING, logger=loeschen.__name__):
        assert c.post(_url("reel"), headers=P, json={"mandant": FIRMA}).status_code == 200
    assert _warnungen(caplog) == []
    db.eigen.rmdir()
    monkeypatch.setenv("MARKETING_FIRMEN_ABLAGE", str(db.eigen.parent))
    db.antworten = [_ok([MP4])]
    with caplog.at_level(logging.WARNING, logger=loeschen.__name__):
        assert c.post(_url("reel"), headers=P, json={"mandant": FIRMA}).status_code == 200
    assert _warnungen(caplog) == []


def test_sammelweg_teilweise_entfernt_warnt(db, c, caplog):
    _anlegen(db, MP4, JPG_B)                               # JPG und MP4_B liegen nirgends mehr
    db.antworten = [[{"ergebnis": {"anzahl": 3, "eintraege": [
        {"dateien": [MP4, JPG], "sales_behaelt": False},
        {"dateien": [MP4_B, JPG_B], "sales_behaelt": True}]}}]]
    with caplog.at_level(logging.WARNING, logger=loeschen.__name__):
        r = c.post("/api/pult/video/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"anzahl": 3, "dateien_entfernt": 3}
    (text,) = _warnungen(caplog)
    assert "reel" in text and FIRMA in text and "erwartet 4" in text and "entfernt 2" in text
    _ohne_titel_und_pfad(db, [text])
    _nur_die_loeschfunktion(db)


def test_sammelweg_alles_entfernt_keine_warnung(db, c, caplog):
    _anlegen(db, MP3)
    db.antworten = [[{"ergebnis": {"anzahl": 1, "eintraege": [{"dateien": [MP3], "sales_behaelt": False}]}}]]
    with caplog.at_level(logging.WARNING, logger=loeschen.__name__):
        assert c.post("/api/pult/ton/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA}).status_code == 200
    assert _warnungen(caplog) == []


# --- 503 nach gelaufener DB-Funktion: Warnung, damit Reste auffindbar sind -------------------------------

@pytest.mark.parametrize("art", ARTEN)
@pytest.mark.parametrize("roh", [None, "kein json", 7])
def test_einzeln_unbrauchbar_503_warnt(db, c, caplog, art, roh):
    db.antworten = [[{"ergebnis": roh}]]
    with caplog.at_level(logging.WARNING, logger=loeschen.__name__):
        assert c.post(_url(art), headers=P, json={"mandant": FIRMA}).status_code == 503
    (text,) = _warnungen(caplog)
    assert art in text and FIRMA in text
    _ohne_titel_und_pfad(db, [text])


@pytest.mark.parametrize("art", ARTEN)
@pytest.mark.parametrize("roh", [None, {"anzahl": "drei", "eintraege": []}, {"anzahl": 1, "eintraege": "x"}])
def test_sammelweg_unbrauchbar_503_warnt(db, c, caplog, art, roh):
    db.antworten = [[{"ergebnis": roh}]]
    with caplog.at_level(logging.WARNING, logger=loeschen.__name__):
        r = c.post(f"/api/pult/{ARTEN[art][0]}/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 503
    (text,) = _warnungen(caplog)
    assert art in text and FIRMA in text
    _ohne_titel_und_pfad(db, [text])


def test_db_nicht_erreichbar_keine_loeschwarnung(db, c, caplog):
    # lief die DB-Funktion gar nicht, gibt es keinen Rest: keine Warnung aus dieser Schicht
    db.fehler = [RuntimeError("Verbindung weg")]
    with caplog.at_level(logging.WARNING, logger=loeschen.__name__):
        assert c.post(_url("reel"), headers=P, json={"mandant": FIRMA}).status_code == 503
    assert _warnungen(caplog) == []


# --- Sammelweg: alle fehlgeschlagenen -------------------------------------------------------------

def test_sammelweg_reels_je_eintrag_richtig(db, c):
    _anlegen(db, MP4, JPG, MP4_B, JPG_B)
    db.antworten = [[{"ergebnis": {"anzahl": 3, "eintraege": [
        {"dateien": [MP4, JPG], "sales_behaelt": False},
        {"dateien": [MP4_B, JPG_B], "sales_behaelt": True}]}}]]
    r = c.post("/api/pult/video/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"anzahl": 3, "dateien_entfernt": 6}
    assert _weg(db, MP4) and _weg(db, JPG)
    for n in (MP4_B, JPG_B):
        assert (db.laeden / n).exists() and not (db.eigen / n).exists()
    erst = db.sql[0]
    assert f"marketing.video_loeschen_fehlgeschlagene('{FIRMA}')" in erst and "DELETE" not in erst.upper()
    _nur_die_loeschfunktion(db)


def test_sammelweg_folgen(db, c):
    zwei = "pod-4567cdef-probe-zwei.mp3"
    _anlegen(db, MP3, zwei)
    db.antworten = [[{"ergebnis": json.dumps({"anzahl": 2, "eintraege": [
        {"dateien": [MP3], "sales_behaelt": True}, {"dateien": [zwei], "sales_behaelt": False}]})}]]
    r = c.post("/api/pult/ton/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"anzahl": 2, "dateien_entfernt": 3}
    assert (db.laeden / MP3).exists() and not (db.eigen / MP3).exists() and _weg(db, zwei)
    assert "marketing.ton_loeschen_fehlgeschlagene(" in db.sql[0]
    _nur_die_loeschfunktion(db)


def test_sammelweg_ohne_eintraege(db, c):
    db.antworten = [[{"ergebnis": {"anzahl": 1, "eintraege": []}}]]
    r = c.post("/api/pult/video/loeschen-fehlgeschlagene", headers=P, json={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"anzahl": 1, "dateien_entfernt": 0}
    _nur_die_loeschfunktion(db)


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
    assert ("/api/pult/video/loeschen/bleibt-bei-sales", "GET") in wege
    assert loeschen.ARTEN == {"reel": "video", "folge": "ton"}


# --- Lesend: welche Reels bleiben bei Sales (fuer die Rueckfrage vor dem Loeschen) ---------------------

BLEIBT = "/api/pult/video/loeschen/bleibt-bei-sales"
R1, R2 = "0123abcd-1111-4111-8111-111111111111", "0123abcd-2222-4222-8222-222222222222"


def test_bleibt_schluessel_pflicht(db, c):
    for kopf in ({}, {"X-Pult-Key": "falsch"}):
        assert c.get(BLEIBT, headers=kopf, params={"mandant": FIRMA}).status_code == 401
    assert not db.sql


@pytest.mark.parametrize("params", [{}, {"mandant": ""}, {"mandant": "../x"}, {"mandant": "a b"}])
def test_bleibt_firma_pflicht_ohne_sql(db, c, params):
    assert c.get(BLEIBT, headers=P, params=params).status_code == 422
    assert not db.sql


def test_bleibt_ein_aufruf_der_lesenden_funktion(db, c):
    db.antworten = [[{"ergebnis": [R1, R2]}]]
    r = c.get(BLEIBT, headers=P, params={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"ids": [R1, R2]}
    (sql,) = db.sql                                       # genau ein Aufruf, kein eigenes SQL auf Tabellen
    assert sql.startswith(f"SELECT marketing.video_sales_behaelt('{FIRMA}')")
    assert not any(w in sql.upper() for w in ("DELETE", "INSERT", "UPDATE", " FROM ", "_LOESCHEN("))


def test_bleibt_leere_liste(db, c):
    db.antworten = [[{"ergebnis": []}]]
    r = c.get(BLEIBT, headers=P, params={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"ids": []}


def test_bleibt_json_als_text(db, c):
    db.antworten = [[{"ergebnis": json.dumps([R2])}]]
    r = c.get(BLEIBT, headers=P, params={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"ids": [R2]}


@pytest.mark.parametrize("roh", [None, "kein json", '{"ids": []}', {"ids": [R1]}, 7, [R1, 7], [None], [[R1]],
                                 "null"])
def test_bleibt_unbrauchbar_503(db, c, roh):
    db.antworten = [[{"ergebnis": roh}]]
    r = c.get(BLEIBT, headers=P, params={"mandant": FIRMA})
    assert r.status_code == 503 and r.json()["detail"] == "Marketing-Datenbank nicht erreichbar"


def test_bleibt_keine_zeile_oder_db_fehler_503(db, c):
    db.antworten = [[]]
    assert c.get(BLEIBT, headers=P, params={"mandant": FIRMA}).status_code == 503
    db.fehler = [RuntimeError("Verbindung weg")]
    r = c.get(BLEIBT, headers=P, params={"mandant": FIRMA})
    assert r.status_code == 503 and "Verbindung" not in r.text


def test_bleibt_kein_anderer_weg_faengt_den_pfad(db, c):
    # /api/pult/video/... gehoert sonst video.py (GET "", /bilder, /material; POST /{aid}/...): der Pfad
    # muss in der echten App bei diesem Weg ankommen, nicht als {aid} oder 405 woanders
    treffer = [r for r in server.app.routes
               if getattr(r, "path", None) == BLEIBT and "GET" in (getattr(r, "methods", None) or ())]
    assert len(treffer) == 1 and treffer[0].endpoint is loeschen.pult_reels_bleiben_bei_sales
    db.antworten = [[{"ergebnis": [R1]}]]
    r = c.get(BLEIBT, headers=P, params={"mandant": FIRMA})
    assert r.status_code == 200 and r.json() == {"ids": [R1]} and len(db.sql) == 1


def test_bleibt_aufruf_im_prozess(db):
    db.antworten = [[{"ergebnis": [R1]}]]
    assert loeschen.pult_reels_bleiben_bei_sales(mandant=FIRMA, x_pult_key=PK) == {"ids": [R1]}
