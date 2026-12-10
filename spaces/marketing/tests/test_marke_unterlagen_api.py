"""Unterlagen je Marke ueber die API (Markenseite Stufe 2, 09.12.2026): ablegen (nur als Funktion), auflisten,
entfernen, dem Assistenten geben und dem Arbeiter ausliefern. Falsche DB wie test_marke_api; Ablage in tmp_path.
Nur erfundene Daten (Marken blumen und werkstatt)."""
import json
import logging
import os
import re
import time
import typing
import urllib.parse

import pytest
from fastapi import HTTPException, Request, UploadFile
from fastapi.testclient import TestClient

from spaces.marketing.api import marke, server, unterlagen_ablage, video
from spaces.marketing.api.oberflaeche import medien as oberflaeche_medien
from spaces.marketing.api.pult import lit
from spaces.marketing.tests.test_medien_mandant import FalschePsql
from spaces.marketing.tests.test_pult_api import FalscheDB

PK, BK, AK = "pult-k", "bild-k", "api-k"
H = {"X-Pult-Key": PK}
HB = {"X-Bild-Key": BK}
AID = "22222222-2222-2222-2222-222222222222"
U1 = "44444444-4444-4444-4444-444444444444"
U2 = "55555555-5555-5555-5555-555555555555"
AUFTRAG = "66666666-6666-6666-6666-666666666666"
PDF = b"%PDF-1.4 erfundener Leitfaden INHALT-PDF-7f3a"
PNG = b"\x89PNG\r\n\x1a\n erfundenes Bild INHALT-PNG-9c1e"
PDF_PLATTE = unterlagen_ablage.plattenname(PDF, ".pdf")
PNG_PLATTE = unterlagen_ablage.plattenname(PNG, ".png")
NEU = [{"n": 0, "vorhanden": False}]
ANDERE_AKTIV = [{"aktiv": True, "andere_aktiv": True}]
GELOESCHT = [{"ergebnis": {"inhalte": 0, "mandant": "blumen"}}]


def _db_fehler(text):
    return RuntimeError(f"ERROR:  {text}")


def _zeile(id_=U1, anzeige="leitfaden.pdf", art="pdf", neu=True):
    """Antwort von marketing.pult_unterlage_anlegen (jsonb) unter `ergebnis`."""
    return [{"ergebnis": {"id": id_, "anzeigename": anzeige, "art": art, "neu": neu}}]


# Postgres nimmt keine datenmodifizierende Anweisung in der Unterabfrage, in die _db.query_one jede Abfrage packt:
# die API schreibt nur ueber Funktionen der Datenbank (db-vertrag-unterlagen.md).
_SCHREIBEND = re.compile(r"(?i)\b(insert\s+into|update\s+\S+\s+set|delete\s+from)\b")


@pytest.fixture
def umg(monkeypatch, tmp_path):
    """Falsche DB und Ablage in tmp_path. Nach jedem Test: keine aufgezeichnete Anweisung schreibt selbst."""
    f, ablage, c = _umgebung(monkeypatch, tmp_path)
    yield f, ablage, c
    schreibend = [s for s in f.sql if _SCHREIBEND.search(s)]
    assert schreibend == [], schreibend


def _umgebung(monkeypatch, tmp_path):
    from spaces.marketing.sync import _db
    f = FalscheDB()
    f.psql = FalschePsql()
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setattr(_db, "_run_psql", f.psql)
    bilder, ablage = tmp_path / "bilder", tmp_path / "ablage"
    bilder.mkdir()
    ablage.mkdir()
    monkeypatch.setenv("MARKETING_PULT_KEY", PK)
    monkeypatch.setenv("MARKETING_BILD_KEY", BK)
    monkeypatch.setenv("MARKETING_BILD_ORDNER", str(bilder))
    monkeypatch.delenv("MARKETING_MEDIEN_ORDNER", raising=False)
    monkeypatch.setenv("MARKETING_FIRMEN_ABLAGE", str(ablage))
    monkeypatch.setattr(server, "API_KEY", AK)
    return f, ablage, TestClient(server.app)


def _ordner(ablage, marke_="blumen"):
    return ablage / marke_ / "unterlagen"


def _dateien(ablage) -> list[str]:
    """Alle Dateien unter der Ablage (rekursiv), als relative Pfade."""
    return sorted(os.path.relpath(os.path.join(w, n), ablage) for w, _, ns in os.walk(ablage) for n in ns)


def _ablegen(name="leitfaden.pdf", roh=PDF, mandant="blumen", von="Anna", key=PK):
    return marke.unterlage_ablegen(mandant, name, roh, von, x_pult_key=key)


def _abgelehnt(aufruf) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        aufruf()
    return e.value


def _job(mandant="blumen", anhaenge=None, **extra):
    z = {"mandant": mandant, "status": "in_arbeit", "gueltig": True,
         "anhaenge": anhaenge if anhaenge is not None else [{"art": "dokument", "name": PDF_PLATTE}]}
    z.update(extra)
    return [z]


# ─── Ablegen ────────────────────────────────────────────────────────────


def test_ablegen_ohne_schluessel_401(umg, monkeypatch):
    f, ablage, _ = umg
    assert _abgelehnt(lambda: _ablegen(key=None)).status_code == 401
    assert _abgelehnt(lambda: _ablegen(key="falsch")).status_code == 401
    monkeypatch.delenv("MARKETING_PULT_KEY")
    assert _abgelehnt(lambda: _ablegen()).status_code == 503
    assert f.sql == [] and _dateien(ablage) == []


def test_ablegen_legt_datei_und_zeile_an(umg):
    f, ablage, _ = umg
    f.antworten += [NEU, _zeile()]
    aus = _ablegen()
    assert aus == {"id": U1, "anzeigename": "leitfaden.pdf", "art": "pdf", "neu": True}
    assert (_ordner(ablage) / PDF_PLATTE).read_bytes() == PDF
    assert len(f.sql) == 2
    # erst die Marke (aktiv ODER in Einrichtung, wie pult_marke_anlegen) samt Zahl, dann die Zeile
    assert "marketing.mandanten" in f.sql[0] and "id = 'blumen'" in f.sql[0]
    assert "aktiv OR einrichtung = 'laeuft'" in f.sql[0]
    assert "count(*) FROM marketing.marken_unterlagen WHERE mandant = 'blumen'" in f.sql[0]
    assert f.sql[1] == (f"SELECT marketing.pult_unterlage_anlegen('blumen', '{PDF_PLATTE}', 'leitfaden.pdf', "
                        f"'pdf', {len(PDF)}, 'Anna') AS ergebnis")
    assert PDF_PLATTE not in json.dumps(aus)


@pytest.mark.parametrize("ergebnis", [
    {"id": U1, "anzeigename": "leitfaden.pdf", "art": "pdf", "neu": True},
    json.dumps({"id": U1, "anzeigename": "leitfaden.pdf", "art": "pdf", "neu": True}),
])
def test_ablegen_nimmt_objekt_und_json_text(umg, ergebnis):
    f, _, _ = umg
    f.antworten += [NEU, [{"ergebnis": ergebnis}]]
    assert _ablegen() == {"id": U1, "anzeigename": "leitfaden.pdf", "art": "pdf", "neu": True}


def test_drei_schreibwege_je_eine_funktion(umg):
    """Jeder Schreibweg schickt genau eine Anweisung, und die ist der Aufruf einer Funktion der Datenbank."""
    f, _, c = umg
    f.antworten += [NEU, _zeile()]
    _ablegen()
    schreibend = [s for s in f.sql if "pult_unterlage" in s]
    assert len(schreibend) == 1 and schreibend[0].startswith("SELECT marketing.pult_unterlage_anlegen(")
    f.sql.clear()
    f.antworten += [[{"dateiname": PDF_PLATTE}], [{"ergebnis": True}]]
    assert c.post("/api/pult/marke/unterlagen/entfernen", headers=H,
                  json={"mandant": "blumen", "id": U1, "von": "Anna"}).status_code == 200
    schreibend = [s for s in f.sql if "pult_unterlage" in s]
    assert len(schreibend) == 1 and schreibend[0].startswith("SELECT marketing.pult_unterlage_entfernen(")
    assert schreibend[0] == f"SELECT marketing.pult_unterlage_entfernen('blumen', '{U1}'::uuid, 'Anna') AS ergebnis"
    f.sql.clear()
    f.antworten += [[{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf"}], [{"ergebnis": AUFTRAG}]]
    assert _lesen(c, [U1]).status_code == 200
    schreibend = [s for s in f.sql if "pult_unterlage" in s]
    assert len(schreibend) == 1 and schreibend[0].startswith("SELECT marketing.pult_unterlagen_geben(")
    assert not any("pult_marke_anlegen" in s for s in f.sql)


def test_schreibende_anweisung_waere_aufgefallen():
    """Der Waechter der Fixture erkennt, was Postgres in der Unterabfrage ablehnen wuerde."""
    for sql in ("WITH n AS (INSERT INTO marketing.marken_unterlagen (a) VALUES (1) RETURNING 1) SELECT 1",
                "WITH g AS (UPDATE marketing.marken_unterlagen SET gegeben_am = now() RETURNING 1) SELECT 1",
                "WITH w AS (DELETE FROM marketing.marken_unterlagen RETURNING 1) SELECT 1"):
        assert _SCHREIBEND.search(sql)
    assert not _SCHREIBEND.search("SELECT marketing.pult_unterlage_entfernen('blumen', 'x'::uuid, 'A') AS ergebnis")


def test_ablegen_anzeigename_ohne_pfad(umg):
    f, ablage, _ = umg
    f.antworten += [NEU, _zeile()]
    _ablegen(name="C:\\geheim\\ordner\\leitfaden.pdf")
    assert "geheim" not in f.sql[1] and "'leitfaden.pdf'" in f.sql[1]


def test_ablegen_zweimal_ist_kein_fehler(umg):
    f, ablage, _ = umg
    f.antworten += [NEU, _zeile()]
    assert _ablegen()["neu"] is True
    f.antworten += [[{"n": 1, "vorhanden": True}], _zeile(neu=False)]
    aus = _ablegen(name="nochmal.pdf")
    assert aus == {"id": U1, "anzeigename": "leitfaden.pdf", "art": "pdf", "neu": False}
    assert _dateien(ablage) == [os.path.join("blumen", "unterlagen", PDF_PLATTE)]


@pytest.mark.parametrize("name,roh,grund", [
    ("leer.pdf", b"", "leer"),
    ("gross.pdf", b"%PDF-" + b"x" * unterlagen_ablage.GROESSE_MAX, "zu_gross"),
    ("programm.exe", b"MZ erfunden", "art"),
    ("bild.pdf", PNG, "inhalt"),
], ids=["leer", "zu_gross", "art", "inhalt"])
def test_ablegen_abgelehnt_schreibt_nichts(umg, name, roh, grund):
    f, ablage, _ = umg
    f.antworten += [NEU, _zeile()]
    e = _abgelehnt(lambda: _ablegen(name=name, roh=roh))
    assert e.status_code == 422 and e.detail == marke.UNTERLAGE_ABGELEHNT[grund]
    assert name not in e.detail
    assert f.sql == [] and _dateien(ablage) == [] and os.listdir(ablage) == []


def test_ablehnungssaetze_klar_und_ohne_feldnamen():
    saetze = [*marke.UNTERLAGE_ABGELEHNT.values(), marke.UNTERLAGEN_ABLAGE_FEHLT, marke.UNTERLAGEN_GRENZE,
              marke.UNTERLAGE_NICHT_GESPEICHERT, marke.UNTERLAGE_NICHT_ENTFERNT, marke.UNTERLAGE_UNBEKANNT,
              marke.UNTERLAGEN_ZAHL]
    assert set(marke.UNTERLAGE_ABGELEHNT) == {"leer", "zu_gross", "art", "inhalt"}
    for s in saetze:
        assert s and s[0].isupper()
        for feld in ("mandant", "dateiname", "anzeigename", "ids", "zu_gross", "_"):
            assert feld not in s, s
    assert str(unterlagen_ablage.JE_MARKE_MAX) in marke.UNTERLAGEN_GRENZE
    assert marke.UNTERLAGEN_AUFTRAG == "Lies diese Unterlagen und übernimm, was zur Marke gehört."


def test_ablegen_ohne_ablage_422(umg, monkeypatch, tmp_path):
    """Fix-Welle M1: "nicht eingerichtet" ist 422 mit Satz (daten._rufen reicht ihn als abgelehnt durch), nicht 503."""
    f, ablage, _ = umg
    monkeypatch.delenv("MARKETING_FIRMEN_ABLAGE")
    f.antworten += [NEU, _zeile()]
    e = _abgelehnt(lambda: _ablegen())
    assert e.status_code == 422 and e.detail == marke.UNTERLAGEN_ABLAGE_FEHLT
    # zeigt die Ablage auf den flachen Bildordner, gilt sie als nicht eingerichtet
    monkeypatch.setenv("MARKETING_FIRMEN_ABLAGE", str(tmp_path / "bilder"))
    e = _abgelehnt(lambda: _ablegen())
    assert e.status_code == 422 and e.detail == marke.UNTERLAGEN_ABLAGE_FEHLT
    assert f.sql == [] and _dateien(ablage) == [] and _dateien(tmp_path / "bilder") == []


def test_ablegen_ablage_verschwindet_vor_der_datei_422(umg, monkeypatch):
    f, ablage, _ = umg

    def weg(*a, **k):
        raise unterlagen_ablage.NichtAblegbar("keine_ablage")
    f.antworten += [NEU, _zeile()]
    monkeypatch.setattr(unterlagen_ablage, "ablegen", weg)
    e = _abgelehnt(lambda: _ablegen())
    assert e.status_code == 422 and e.detail == marke.UNTERLAGEN_ABLAGE_FEHLT
    assert not any("pult_unterlage" in s for s in f.sql)


def test_ablegen_unbekannte_marke_404_ohne_ordner(umg):
    f, ablage, _ = umg
    f.antworten += [[]]
    e = _abgelehnt(lambda: _ablegen(mandant="werkstatt"))
    assert e.status_code == 404
    assert os.listdir(ablage) == [] and len(f.sql) == 1 and "pult_unterlage" not in f.sql[0]
    for boese in ("../x", "Blumen", "", None, "blumen\n"):
        n = len(f.sql)
        assert _abgelehnt(lambda: _ablegen(mandant=boese)).status_code == 422
        assert len(f.sql) == n
    assert os.listdir(ablage) == []


def test_ablegen_von_fehlt_422(umg):
    f, ablage, _ = umg
    for von in ("", "  ", None, "x" * 201):
        assert _abgelehnt(lambda: _ablegen(von=von)).status_code == 422
    assert f.sql == [] and os.listdir(ablage) == []


def test_ablegen_grenze_je_marke_422(umg):
    f, ablage, _ = umg
    f.antworten += [[{"n": unterlagen_ablage.JE_MARKE_MAX, "vorhanden": False}], _zeile()]
    e = _abgelehnt(lambda: _ablegen())
    assert e.status_code == 422 and e.detail == marke.UNTERLAGEN_GRENZE
    assert len(f.sql) == 1 and os.listdir(ablage) == []
    # liegt dieselbe Datei schon da, ist das kein Fehler, auch an der Grenze
    f.antworten.clear()
    f.antworten += [[{"n": unterlagen_ablage.JE_MARKE_MAX, "vorhanden": True}], _zeile(neu=False)]
    assert _ablegen()["neu"] is False


@pytest.mark.parametrize("n", [None, "viel", -1, True])
def test_ablegen_zahl_unlesbar_503(umg, n):
    f, ablage, _ = umg
    f.antworten += [[{"n": n, "vorhanden": False}], _zeile()]
    assert _abgelehnt(lambda: _ablegen()).status_code == 503
    assert len(f.sql) == 1 and os.listdir(ablage) == []


def test_zahl_unlesbar_eigene_protokollzeile_loesch_vorschau_unveraendert(umg, caplog):
    """Fix-Welle M4: die Zahl der Unterlagen protokolliert als "Unterlagen", nicht als "Loesch-Vorschau"; die Zeile
    der Loesch-Vorschau bleibt Byte fuer Byte."""
    f, _, _ = umg
    caplog.set_level(logging.WARNING, logger=marke.log.name)
    f.antworten += [[{"n": None, "vorhanden": False}], _zeile()]
    _abgelehnt(lambda: _ablegen())
    with pytest.raises(HTTPException):
        marke._anzahl({"inhalte": "viel"}, "inhalte")
    zeilen = [r.getMessage() for r in caplog.records if r.name == marke.log.name]
    assert zeilen == ["Unterlagen: Zaehler n fehlt oder ist unlesbar ('NoneType')",
                      "Loesch-Vorschau: Zaehler inhalte fehlt oder ist unlesbar ('str')"]


def test_ablegen_db_weg_vor_der_datei_503(umg):
    f, ablage, _ = umg
    f.fehler += [RuntimeError("db weg")]
    assert _abgelehnt(lambda: _ablegen()).status_code == 503
    assert os.listdir(ablage) == []


def _nachgelesen(f) -> str:
    """Die frische Lesung nach einer gescheiterten Zeile (die letzte Anweisung)."""
    sql = f.sql[-1]
    assert sql.startswith("SELECT id::text AS id, anzeigename, art FROM marketing.marken_unterlagen")
    assert f"mandant = 'blumen' AND dateiname = '{PDF_PLATTE}'" in sql
    return sql


def test_einfuegen_scheitert_datei_wieder_weg(umg):
    """Die frische Lesung zeigt sicher keine Zeile: die eben geschriebene Datei verschwindet, der Fehler bleibt."""
    f, ablage, _ = umg
    # Datenbank weg beim Einfuegen
    f.antworten += [NEU, []]
    f.fehler += [None, RuntimeError("db weg")]
    e = _abgelehnt(lambda: _ablegen())
    assert e.status_code == 503 and e.detail == "Marketing-Datenbank nicht erreichbar"
    assert _dateien(ablage) == [] and len(f.sql) == 3
    _nachgelesen(f)
    # Ablehnung der Datenbank (z. B. Grenze inzwischen erreicht): 422 mit ihrem Satz, Datei ebenfalls weg
    f.sql.clear()
    f.antworten += [NEU, []]
    f.fehler += [None, _db_fehler(marke.UNTERLAGEN_GRENZE)]
    e = _abgelehnt(lambda: _ablegen())
    assert e.status_code == 422 and e.detail == marke.UNTERLAGEN_GRENZE
    assert _dateien(ablage) == [] and len(f.sql) == 3


@pytest.mark.parametrize("antwort", [[], [{"ergebnis": None}], [{"ergebnis": "kaputt"}], [{"ergebnis": 5}],
                                     [{"ergebnis": {"anzeigename": "x"}}], [{"ergebnis": "[1, 2]"}]],
                         ids=["keine_zeile", "null", "kein_json", "zahl", "ohne_id", "json_liste"])
def test_ergebnis_unbrauchbar_503_datei_weg(umg, antwort):
    f, ablage, _ = umg
    f.antworten += [NEU, antwort, []]
    e = _abgelehnt(lambda: _ablegen())
    assert e.status_code == 503
    assert _dateien(ablage) == [] and len(f.sql) == 3
    _nachgelesen(f)


def test_zeile_scheitert_aber_zeile_da_datei_bleibt(umg):
    """Zwei gleiche Ablagen zugleich: scheitert die eigene Zeile, steht aber eine (der anderen), bleibt die Datei
    und die Ablage gilt als gelungen (neu False)."""
    f, ablage, _ = umg
    f.antworten += [NEU, [{"id": U2, "anzeigename": "zuerst.pdf", "art": "pdf"}]]
    f.fehler += [None, RuntimeError("db weg")]
    assert _ablegen() == {"id": U2, "anzeigename": "zuerst.pdf", "art": "pdf", "neu": False}
    assert (_ordner(ablage) / PDF_PLATTE).read_bytes() == PDF
    _nachgelesen(f)
    # ebenso bei einer Ablehnung der Datenbank und bei einem unbrauchbaren Ergebnis
    for fehler, antwort in ((_db_fehler("Diese Unterlage lässt sich so nicht ablegen."), None),
                            (None, [{"ergebnis": "kaputt"}])):
        os.remove(_ordner(ablage) / PDF_PLATTE)
        f.antworten.clear()
        f.antworten += [NEU] + ([antwort] if antwort else []) + [[{"id": U2, "anzeigename": "zuerst.pdf",
                                                                    "art": "pdf"}]]
        f.fehler += [None, fehler]
        assert _ablegen()["neu"] is False
        assert (_ordner(ablage) / PDF_PLATTE).read_bytes() == PDF


def test_zeile_scheitert_lesen_scheitert_datei_bleibt(umg):
    """Laesst sich nicht klaeren, ob eine Zeile steht, bleibt die Datei (ein Waisenkind ist harmlos und geht mit
    der Marke); der urspruengliche Fehler geht durch."""
    f, ablage, _ = umg
    f.antworten += [NEU]
    f.fehler += [None, _db_fehler("Diese Marke gibt es nicht."), RuntimeError("db weg")]
    e = _abgelehnt(lambda: _ablegen())
    assert e.status_code == 422 and e.detail == "Diese Marke gibt es nicht."
    assert (_ordner(ablage) / PDF_PLATTE).read_bytes() == PDF
    _nachgelesen(f)


def test_einfuegen_scheitert_fremde_datei_bleibt(umg):
    """Lag die Datei schon da (nicht von diesem Aufruf geschrieben), wird sie nie entfernt."""
    f, ablage, _ = umg
    assert unterlagen_ablage.ablegen("blumen", PDF_PLATTE, PDF) is True
    for fehler, antworten in ((RuntimeError("db weg"), [NEU, []]), (_db_fehler("Nein."), [NEU, []]),
                              (None, [NEU, [{"ergebnis": "kaputt"}], []])):
        f.antworten.clear()
        f.antworten += antworten
        f.fehler += [None, fehler]
        assert _abgelehnt(lambda: _ablegen()).status_code in (422, 503)
        assert (_ordner(ablage) / PDF_PLATTE).read_bytes() == PDF


def test_ablegen_platte_scheitert_503(umg, monkeypatch):
    f, ablage, _ = umg

    def kaputt(*a, **k):
        raise PermissionError("kein Zugriff")
    f.antworten += [NEU, _zeile()]
    with monkeypatch.context() as m:
        m.setattr(unterlagen_ablage, "ablegen", kaputt)
        e = _abgelehnt(lambda: _ablegen())
    assert e.status_code == 503 and e.detail == marke.UNTERLAGE_NICHT_GESPEICHERT
    assert len(f.sql) == 1 and "pult_unterlage" not in f.sql[0]

    def nicht_ablegbar(*a, **k):
        raise unterlagen_ablage.NichtAblegbar("ordner")
    f.antworten.clear()
    f.antworten += [NEU, _zeile()]
    with monkeypatch.context() as m:
        m.setattr(unterlagen_ablage, "ablegen", nicht_ablegbar)
        e = _abgelehnt(lambda: _ablegen())
    assert e.status_code == 503 and e.detail == marke.UNTERLAGE_NICHT_GESPEICHERT
    assert not any("pult_unterlage" in s for s in f.sql)


def test_keine_route_nimmt_unterlagen_an():
    """Hochladen geht nur ueber die Funktion (die Oberflaeche ruft sie, hinter Anmeldung und CSRF); unter /api/ gibt
    es nur Liste, Entfernen, Lesen-lassen, Kaestchen (10.12.) und die Dateinamen fuer den Arbeiter (10.12.), und keine
    dieser Routen nimmt eine Datei oder rohe Bytes an."""
    api = [r for r in server.app.routes if r.path.startswith("/api/") and "unterlage" in r.path]
    routen = {(r.path, m) for r in api for m in (getattr(r, "methods", None) or ())}
    assert routen == {("/api/pult/marke/unterlagen", "GET"), ("/api/pult/marke/unterlagen/entfernen", "POST"),
                      ("/api/pult/marke/unterlagen/lesen", "POST"), ("/api/pult/marke/unterlagen/zwecke", "POST"),
                      ("/api/marke/arbeiter/unterlagen_namen", "GET")}
    for r in api:
        hinweise = typing.get_type_hints(r.endpoint)
        for name, typ in hinweise.items():
            assert typ not in (bytes, bytearray, UploadFile, Request, list[UploadFile]), (r.path, name)
        body = [p.name for p in r.dependant.body_params]
        assert body in ([], ["payload"]), (r.path, body)
        if body:
            assert hinweise["payload"] is dict, r.path


# ─── Liste ──────────────────────────────────────────────────────────────


def test_liste_ohne_plattenname(umg):
    f, _, c = umg
    zeile = {"id": U1, "anzeigename": "leitfaden.pdf", "art": "pdf", "groesse": 1234,
             "angelegt_am": "2026-12-09 10:00:00+01", "angelegt_von": "Anna", "gegeben_am": None,
             "dateiname": PDF_PLATTE, "mandant": "blumen"}
    f.antworten.append([zeile])
    r = c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "eingerichtet": True,
        "unterlagen": [{"id": U1, "anzeigename": "leitfaden.pdf", "art": "pdf", "groesse": 1234,
                        "angelegt_am": "2026-12-09 10:00:00+01", "angelegt_von": "Anna", "gegeben_am": None,
                        "zwecke": [], "zwecke_von": "", "frage": None}],
        "grenzen": {"groesse": unterlagen_ablage.GROESSE_MAX, "text": unterlagen_ablage.TEXT_MAX,
                    "je_marke": unterlagen_ablage.JE_MARKE_MAX, "je_lauf": 5},
        "stil": {"kurz": None, "aktiv": True, "veraltet": []}}
    assert PDF_PLATTE not in r.text and "dateiname" not in r.text
    assert "WHERE mandant = 'blumen'" in f.sql[0]
    # der Dateiname steht nur im Schluessel fuer den Teil der Kurzfassung, nie als eigene Spalte (Plan 2026-12-10)
    spalten = f.sql[0].split(" FROM marketing.marken_unterlagen")[0]
    assert "dateiname" not in spalten.replace("stil->'teile'->u.dateiname", "")


def test_liste_ohne_ablage_und_falsche_eingaben(umg, monkeypatch):
    f, _, c = umg
    monkeypatch.delenv("MARKETING_FIRMEN_ABLAGE")
    f.antworten.append([])
    r = c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H)
    assert r.status_code == 200 and r.json()["eingerichtet"] is False and r.json()["unterlagen"] == []
    n = len(f.sql)
    assert c.get("/api/pult/marke/unterlagen", headers=H).status_code == 422
    assert c.get("/api/pult/marke/unterlagen?mandant=A", headers=H).status_code == 422
    assert len(f.sql) == n
    f.fehler += [RuntimeError("db weg")]
    assert c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H).status_code == 503


@pytest.mark.parametrize("methode,pfad", [("get", "/api/pult/marke/unterlagen?mandant=blumen"),
                                          ("post", "/api/pult/marke/unterlagen/entfernen"),
                                          ("post", "/api/pult/marke/unterlagen/lesen")])
def test_unterlagen_routen_ohne_schluessel_401(umg, methode, pfad):
    f, _, c = umg
    body = {"mandant": "blumen", "id": U1, "ids": [U1], "von": "Anna"}
    for kopf in ({}, {"X-Pult-Key": "falsch"}, HB):
        r = c.get(pfad, headers=kopf) if methode == "get" else c.post(pfad, headers=kopf, json=body)
        assert r.status_code == 401
    assert f.sql == []


# ─── Entfernen ──────────────────────────────────────────────────────────


def test_entfernen_erst_datei_dann_zeile(umg, monkeypatch):
    f, ablage, c = umg
    assert unterlagen_ablage.ablegen("blumen", PDF_PLATTE, PDF) is True
    echt = unterlagen_ablage.entfernen
    schritte = []

    def beobachtet(m, d):
        schritte.append(("datei", len(f.sql)))
        return echt(m, d)
    monkeypatch.setattr(unterlagen_ablage, "entfernen", beobachtet)
    f.antworten += [[{"dateiname": PDF_PLATTE}], [{"ergebnis": True}]]
    r = c.post("/api/pult/marke/unterlagen/entfernen", headers=H, json={"mandant": "blumen", "id": U1, "von": "Anna"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert schritte == [("datei", 1)]                      # nach dem Lesen, vor dem Loeschen der Zeile
    assert len(f.sql) == 2
    assert f"id = '{U1}'::uuid AND mandant = 'blumen'" in f.sql[0] and "SELECT dateiname" in f.sql[0]
    assert f.sql[1] == f"SELECT marketing.pult_unterlage_entfernen('blumen', '{U1}'::uuid, 'Anna') AS ergebnis"
    assert _dateien(ablage) == []


@pytest.mark.parametrize("ergebnis", [True, False, "t", "f"])
def test_entfernen_wahr_und_falsch_sind_erfolg(umg, ergebnis):
    """false = die Zeile war schon weg: wiederholbar, also ebenfalls Erfolg."""
    f, _, c = umg
    f.antworten += [[{"dateiname": PDF_PLATTE}], [{"ergebnis": ergebnis}]]
    r = c.post("/api/pult/marke/unterlagen/entfernen", headers=H, json={"mandant": "blumen", "id": U1, "von": "Anna"})
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_entfernen_zeile_scheitert(umg):
    f, _, c = umg
    f.antworten += [[{"dateiname": PDF_PLATTE}]]
    f.fehler += [None, RuntimeError("db weg")]
    r = c.post("/api/pult/marke/unterlagen/entfernen", headers=H, json={"mandant": "blumen", "id": U1, "von": "Anna"})
    assert r.status_code == 503
    f.antworten += [[{"dateiname": PDF_PLATTE}]]
    f.fehler += [None, _db_fehler("Nein.")]
    r = c.post("/api/pult/marke/unterlagen/entfernen", headers=H, json={"mandant": "blumen", "id": U1, "von": "Anna"})
    assert r.status_code == 422 and r.json()["detail"] == "Nein."


def test_entfernen_datei_bleibt_zeile_bleibt_503(umg, monkeypatch):
    f, ablage, c = umg
    assert unterlagen_ablage.ablegen("blumen", PDF_PLATTE, PDF) is True
    f.antworten += [[{"dateiname": PDF_PLATTE}], [{"n": 1}]]
    with monkeypatch.context() as m:
        m.setattr(os, "remove", lambda *a, **k: (_ for _ in ()).throw(PermissionError("gesperrt")))
        r = c.post("/api/pult/marke/unterlagen/entfernen", headers=H,
                   json={"mandant": "blumen", "id": U1, "von": "Anna"})
    assert r.status_code == 503 and r.json()["detail"] == marke.UNTERLAGE_NICHT_ENTFERNT
    assert len(f.sql) == 1 and not any("pult_unterlage_entfernen" in s for s in f.sql)
    assert (_ordner(ablage) / PDF_PLATTE).read_bytes() == PDF


def test_entfernen_ohne_ablage_422_zeile_bleibt(umg, monkeypatch):
    f, _, c = umg
    monkeypatch.delenv("MARKETING_FIRMEN_ABLAGE")
    f.antworten += [[{"dateiname": PDF_PLATTE}], [{"ergebnis": True}]]
    r = c.post("/api/pult/marke/unterlagen/entfernen", headers=H, json={"mandant": "blumen", "id": U1, "von": "Anna"})
    assert r.status_code == 422 and r.json()["detail"] == marke.UNTERLAGEN_ABLAGE_FEHLT
    assert not any("pult_unterlage_entfernen" in s for s in f.sql)


def test_entfernen_fehlende_datei_loescht_die_zeile(umg):
    f, _, c = umg
    f.antworten += [[{"dateiname": PDF_PLATTE}], [{"ergebnis": True}]]
    r = c.post("/api/pult/marke/unterlagen/entfernen", headers=H, json={"mandant": "blumen", "id": U1, "von": "Anna"})
    assert r.status_code == 200 and "pult_unterlage_entfernen" in f.sql[-1]


def test_entfernen_fremde_marke_404(umg):
    f, ablage, c = umg
    assert unterlagen_ablage.ablegen("blumen", PDF_PLATTE, PDF) is True
    f.antworten += [[]]                                  # die Unterlage gehoert nicht zu werkstatt
    r = c.post("/api/pult/marke/unterlagen/entfernen", headers=H,
               json={"mandant": "werkstatt", "id": U1, "von": "Anna"})
    assert r.status_code == 404 and r.json()["detail"] == marke.UNTERLAGE_UNBEKANNT
    assert "mandant = 'werkstatt'" in f.sql[0] and len(f.sql) == 1
    assert (_ordner(ablage) / PDF_PLATTE).read_bytes() == PDF
    n = len(f.sql)
    for boese in ("x", "", None, 5, ["a"]):
        r = c.post("/api/pult/marke/unterlagen/entfernen", headers=H,
                   json={"mandant": "blumen", "id": boese, "von": "Anna"})
        assert r.status_code == 404
    assert c.post("/api/pult/marke/unterlagen/entfernen", headers=H,
                  json={"mandant": "blumen", "id": U1}).status_code == 422
    assert len(f.sql) == n


# ─── Dem Assistenten geben ──────────────────────────────────────────────


def _lesen(c, ids, mandant="blumen", von="Anna"):
    return c.post("/api/pult/marke/unterlagen/lesen", headers=H, json={"mandant": mandant, "ids": ids, "von": von})


def test_lesen_baut_anhaenge(umg, monkeypatch):
    """Die Datenbank baut kontext, legt den Auftrag an und setzt gegeben_am (pult_unterlagen_geben); die API prueft
    die Kennungen vorher (404) und laesst die Anhaenge durch dieselbe Pruefung wie der Marken-Chat."""
    f, _, c = umg
    geprueft = []
    echt = marke._nachricht_und_kontext

    def beobachtet(payload):
        geprueft.append(payload)
        return echt(payload)
    monkeypatch.setattr(marke, "_nachricht_und_kontext", beobachtet)
    # die Datenbank liefert in beliebiger Reihenfolge; die Anhaenge folgen der Auswahl
    f.antworten += [[{"id": U2, "dateiname": PNG_PLATTE, "art": "bild"},
                     {"id": U1, "dateiname": PDF_PLATTE, "art": "pdf"}], [{"ergebnis": AUFTRAG}]]
    r = _lesen(c, [U1, U2])
    assert r.status_code == 200, r.text
    assert r.json() == {"auftrag": AUFTRAG}
    assert "WHERE mandant = 'blumen'" in f.sql[0] and f"'{U1}'::uuid" in f.sql[0] and f"'{U2}'::uuid" in f.sql[0]
    kontext = {"anhaenge": [{"art": "dokument", "name": PDF_PLATTE}, {"art": "bild", "name": PNG_PLATTE}]}
    assert geprueft == [{"nachricht": marke.UNTERLAGEN_AUFTRAG, "kontext": kontext}]
    assert f.sql[1] == (f"SELECT marketing.pult_unterlagen_geben('blumen', ARRAY['{U1}'::uuid, '{U2}'::uuid]::uuid[], "
                        f"{lit(marke.UNTERLAGEN_AUFTRAG)}) AS ergebnis")
    assert len(f.sql) == 2


def test_lesen_anhaenge_tragen_den_titel_wie_die_datenbank(umg, monkeypatch):
    """Fix-Welle F2: die Pruefung (KONTEXT_MAX) sieht den kontext so, wie ihn pult_unterlagen_geben baut - mit titel
    (Anzeigename gesaeubert, hoechstens 80 Zeichen; ohne Rest kein Schluessel)."""
    f, _, c = umg
    geprueft = []
    echt = marke._nachricht_und_kontext
    monkeypatch.setattr(marke, "_nachricht_und_kontext", lambda p: geprueft.append(p) or echt(p))
    f.antworten += [[{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf", "anzeigename": "  leit\u200bfaden  2026.pdf"},
                     {"id": U2, "dateiname": PNG_PLATTE, "art": "bild", "anzeigename": "\u200e\ufeff"}],
                    [{"ergebnis": AUFTRAG}]]
    assert _lesen(c, [U1, U2]).status_code == 200
    assert "anzeigename" in f.sql[0]
    assert geprueft[0]["kontext"] == {"anhaenge": [
        {"art": "dokument", "name": PDF_PLATTE, "titel": "leitfaden 2026.pdf"}, {"art": "bild", "name": PNG_PLATTE}]}


@pytest.mark.parametrize("anzeige,titel", [
    ("leitfaden.pdf", "leitfaden.pdf"),
    ("a" * 200, "a" * 80),
    ("x" * 79 + " " + "y" * 10, "x" * 79),
    ("\u00e4" * 79 + "\U0001F600\U0001F600", "\u00e4" * 79 + "\U0001F600"),
    ("leit\u200bfa\u00adden\u202e\ufeff.pdf", "leitfaden.pdf"),
    ("leit\u0085faden\u009f.pdf", "leitfaden.pdf"),
    ("leit\u2028fa\u2029den.pdf", "leitfaden.pdf"),
    ("leit\U000E0041fa\U000110BDden.pdf", "leitfaden.pdf"),
    ("  Marken\u00a0\u00a0leit \u2003\u3000 faden  .pdf  ", "Marken leit faden .pdf"),
    ("\u200b\u200e\ufeff", None),
    ("   ", None),
    (None, None),
    (5, None),
], ids=["normal", "schnitt_80", "schnitt_leerzeichen", "zeichen_nicht_bytes", "formatzeichen", "c1", "trenner",
        "ausserhalb_bmp", "leerraum", "nichts_bleibt", "nur_leerzeichen", "none", "zahl"])
def test_titel_gleiche_faelle_wie_verify_108(anzeige, titel):
    """Dieselben Faelle wie verify-108 (h): der Spiegel in der API rechnet wie pult_unterlagen_geben."""
    assert marke._unterlage_titel(anzeige) == titel


def test_titel_entfernt_alle_steuer_und_formatzeichen_und_fasst_leerraum():
    import unicodedata
    weg = [chr(c) for c in range(1, 0x110000) if unicodedata.category(chr(c)) in ("Cc", "Cf")] + ["\u2028", "\u2029"]
    assert all(marke._TITEL_WEG.fullmatch(z) for z in weg)
    leer = [chr(c) for c in range(0x110000) if chr(c).isspace() and not marke._TITEL_WEG.fullmatch(chr(c))]
    assert all(marke._TITEL_LEER.fullmatch(z) for z in leer) and leer
    for z in ("a", "\u00e4", "-", ".", "\U0001F600", "\u4e2d"):
        assert not marke._TITEL_WEG.fullmatch(z) and not marke._TITEL_LEER.fullmatch(z)


def test_lesen_doppelte_id_einmal(umg):
    f, _, c = umg
    f.antworten += [[{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf"}], [{"ergebnis": AUFTRAG}]]
    assert _lesen(c, [U1, U1.upper()]).status_code == 200
    assert f.sql[1].count(U1) == 1


@pytest.mark.parametrize("antwort", [[], [{"ergebnis": None}], [{"ergebnis": ""}]], ids=["keine", "null", "leer"])
def test_lesen_ohne_auftrag_503(umg, antwort):
    f, _, c = umg
    f.antworten += [[{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf"}], antwort]
    assert _lesen(c, [U1]).status_code == 503


def test_lesen_zu_viele_422(umg):
    f, _, c = umg
    ids = [f"4444444{i}-4444-4444-4444-444444444444" for i in range(6)]
    r = _lesen(c, ids)
    assert r.status_code == 422 and r.json()["detail"] == marke.UNTERLAGEN_ZAHL
    for falsch in ([], None, "x", {"a": 1}):
        assert _lesen(c, falsch).status_code == 422
    assert _lesen(c, [U1], von="").status_code == 422
    assert _lesen(c, [U1], mandant="../x").status_code == 422
    assert f.sql == []


def test_lesen_fremde_id_404(umg):
    f, _, c = umg
    f.antworten += [[{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf"}], [{"ergebnis": AUFTRAG}]]
    r = _lesen(c, [U1, U2])                                # U2 gehoert nicht zu blumen
    assert r.status_code == 404 and r.json()["detail"] == marke.UNTERLAGE_UNBEKANNT
    assert len(f.sql) == 1 and not any("pult_unterlagen_geben" in s for s in f.sql)
    r = _lesen(c, [U1, "kein-uuid"])
    assert r.status_code == 404 and len(f.sql) == 1


def test_lesen_assistent_arbeitet_422(umg):
    f, _, c = umg
    f.antworten += [[{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf"}]]
    f.fehler += [None, _db_fehler("Der Assistent arbeitet gerade")]
    r = _lesen(c, [U1])
    assert r.status_code == 422 and r.json()["detail"] == "Der Assistent arbeitet gerade"
    f.antworten += [[{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf"}]]
    f.fehler += [None, RuntimeError("db weg")]
    assert _lesen(c, [U1]).status_code == 503


def test_lesen_ohne_ablage_422(umg, monkeypatch):
    f, _, c = umg
    monkeypatch.delenv("MARKETING_FIRMEN_ABLAGE")
    r = _lesen(c, [U1])
    assert r.status_code == 422 and r.json()["detail"] == marke.UNTERLAGEN_ABLAGE_FEHLT
    assert not any("pult_unterlagen_geben" in s for s in f.sql)


# ─── Arbeiter holt die Datei ────────────────────────────────────────────


def _holen(c, name, kopf=HB, aid=AID):
    return c.get(f"/api/marke/arbeiter/{aid}/medien/{name}", headers=kopf)


def test_arbeiter_bekommt_eigene_unterlage(umg):
    f, ablage, c = umg
    unterlagen_ablage.ablegen("blumen", PDF_PLATTE, PDF)
    unterlagen_ablage.ablegen("blumen", PNG_PLATTE, PNG)
    f.antworten.append(_job())
    r = _holen(c, PDF_PLATTE)
    assert r.status_code == 200, r.text
    assert r.content == PDF and r.headers["content-type"].startswith("application/pdf")
    assert "content-disposition" not in r.headers and r.headers["cache-control"] == "no-store"
    assert f"id = '{AID}'::uuid" in f.sql[0] and "anhaenge" in f.sql[0]
    f.antworten.append(_job(anhaenge=[{"art": "dokument", "name": PDF_PLATTE}, {"art": "bild", "name": PNG_PLATTE}]))
    r = _holen(c, PNG_PLATTE)
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert len(f.sql) == 2                                 # je Abruf eine Lesung, keine Medien-Sicht


def test_arbeiter_fremde_marke_404(umg):
    f, ablage, c = umg
    unterlagen_ablage.ablegen("werkstatt", PDF_PLATTE, PDF)
    f.antworten.append(_job(mandant="blumen"))             # Auftrag von blumen nennt die Datei, sie liegt bei werkstatt
    assert _holen(c, PDF_PLATTE).status_code == 404


def test_arbeiter_nicht_im_auftrag_404(umg):
    f, ablage, c = umg
    unterlagen_ablage.ablegen("blumen", PDF_PLATTE, PDF)
    for job in (_job(anhaenge=[]), _job(anhaenge=[{"art": "bild", "name": PNG_PLATTE}]),
                _job(anhaenge=[PDF_PLATTE]), _job(anhaenge="x"),
                [{"mandant": "blumen", "status": "in_arbeit", "gueltig": True}],
                _job(status="fertig"), _job(gueltig=False), _job(gueltig="f"), []):
        f.antworten.append(job)
        r = _holen(c, PDF_PLATTE)
        assert r.status_code == 404 and PDF not in r.content, job


def test_arbeiter_unterlage_nie_aus_den_medienordnern(umg, tmp_path):
    """Ein Name der Ablage wird nur aus der Ablage geliefert, nie (als Rueckfall) aus den flachen Medienordnern."""
    f, ablage, c = umg
    (tmp_path / "bilder" / PDF_PLATTE).write_bytes(PDF)
    f.antworten += [_job(), [{"name": "Blumen", "eigene": [PDF_PLATTE], "fremde": [], "gemeinsam": []}]]
    r = _holen(c, PDF_PLATTE)
    assert r.status_code == 404 and PDF not in r.content


def test_arbeiter_andere_namen_wie_bisher(umg, tmp_path):
    f, ablage, c = umg
    (tmp_path / "bilder" / "foto.jpg").write_bytes(b"BILD")
    f.antworten += [[{"mandant": "blumen", "art": "chat", "status": "in_arbeit", "gueltig": True}],
                    [{"name": "Blumen", "eigene": ["foto.jpg"], "fremde": [], "gemeinsam": []}]]
    r = _holen(c, "foto.jpg")
    assert r.status_code == 200 and r.content == b"BILD"


def test_keine_route_ohne_schluessel_liefert_unterlage(umg, monkeypatch):
    f, ablage, c = umg
    monkeypatch.setenv("MARKETING_UI_KEY", "ui-k")
    unterlagen_ablage.ablegen("blumen", PDF_PLATTE, PDF)
    unterlagen_ablage.ablegen("blumen", PNG_PLATTE, PNG)
    inhalte = (PDF, PNG)
    antworten = []
    for name in (PDF_PLATTE, PNG_PLATTE):
        # signierter Video-Link (gueltige Signatur) und die signierten Adressen der Oberflaeche
        ablauf = int(time.time()) + 60
        antworten.append(c.get(f"/api/video/medien/{ablauf}/{video._signatur(ablauf, name)}/{name}"))
        bis = str(int(time.time()) + 60)
        for pfad, zweck in (("medien", oberflaeche_medien._ZWECK), ("bild", oberflaeche_medien._BILD_ZWECK)):
            sig = oberflaeche_medien._signatur("blumen", name, bis, zweck)
            q = urllib.parse.urlencode({"firma": "blumen", "bis": bis, "sig": sig})
            antworten.append(c.get(f"/oberflaeche/{pfad}/{name}?{q}"))
        # Arbeiter-Routen ohne, mit falschem und mit dem Pult-Schluessel
        for kopf in ({}, {"X-Bild-Key": "falsch"}, H):
            f.antworten.append(_job(anhaenge=[{"art": "dokument", "name": name}]))
            antworten.append(_holen(c, name, kopf=kopf))
            antworten.append(c.get(f"/api/chat/arbeiter/{AID}/medien/{name}", headers=kopf))
            antworten.append(c.get(f"/api/bilder/arbeiter/{AID}/quelle?platz=b1", headers=kopf))
        # Chat-Arbeiter mit richtigem Schluessel: liefert nur aus den Medienordnern
        f.antworten.clear()
        f.antworten += [[{"inhalt": "x", "art": "chat", "status": "in_arbeit", "gueltig": True, "kontext": {},
                          "mandant": "blumen"}],
                        [{"name": "Blumen", "eigene": [name], "fremde": [], "gemeinsam": []}]]
        antworten.append(c.get(f"/api/chat/arbeiter/{AID}/medien/{name}", headers=HB))
        f.antworten.clear()
    antworten.append(c.get("/api/pult/marke/unterlagen?mandant=blumen"))
    antworten.append(c.post("/api/pult/marke/unterlagen/lesen", json={"mandant": "blumen", "ids": [U1], "von": "A"}))
    assert len(antworten) == 2 * (3 + 9 + 1) + 2
    for r in antworten:
        assert not (r.status_code == 200 and any(i in r.content for i in inhalte)), (r.request.url, r.status_code)
    assert not any("pult_unterlagen_geben" in s for s in f.sql)


# ─── Marke loeschen raeumt die Ablage ───────────────────────────────────


def test_marke_loeschen_raeumt_die_ablage(umg):
    f, ablage, c = umg
    unterlagen_ablage.ablegen("blumen", PDF_PLATTE, PDF)
    unterlagen_ablage.ablegen("werkstatt", PNG_PLATTE, PNG)
    body = {"mandant": "blumen", "von": "Anna", "bestaetigung": "blumen"}
    # die Datenbank lehnt ab: die Unterlagen bleiben
    f.antworten += [ANDERE_AKTIV]
    f.fehler += [None, _db_fehler("Marke hat laufende Auftraege")]
    r = c.post("/api/pult/marke/loeschen", headers=H, json=body)
    assert r.status_code == 422
    assert (_ordner(ablage) / PDF_PLATTE).exists()
    # geloescht: die Ablage der Marke ist leer, die Antwort wie bisher, andere Marken unberuehrt
    f.antworten += [ANDERE_AKTIV, GELOESCHT]
    r = c.post("/api/pult/marke/loeschen", headers=H, json=body)
    assert r.status_code == 200 and r.json() == {"ok": True, "geloescht": GELOESCHT[0]["ergebnis"]}
    assert not (_ordner(ablage) / PDF_PLATTE).exists()
    assert (_ordner(ablage, "werkstatt") / PNG_PLATTE).read_bytes() == PNG


def test_marke_loeschen_ablage_fehler_aendert_die_antwort_nicht(umg, monkeypatch):
    f, ablage, c = umg
    monkeypatch.setattr(unterlagen_ablage, "alles_entfernen", lambda m: 0)
    f.antworten += [ANDERE_AKTIV, GELOESCHT]
    r = c.post("/api/pult/marke/loeschen", headers=H, json={"mandant": "blumen", "von": "Anna",
                                                             "bestaetigung": "blumen"})
    assert r.status_code == 200 and r.json()["ok"] is True


# ─── Protokoll ──────────────────────────────────────────────────────────


def test_kein_name_im_protokoll(umg, monkeypatch, caplog):
    """Keine Protokollzeile nennt Datei, Anzeigename, Marke oder Inhalt - auch nicht auf den Fehlerwegen.
    Ausgenommen sind nur httpx/httpcore: das ist der Testclient, der jede Adresse protokolliert."""
    f, ablage, c = umg
    caplog.set_level(logging.DEBUG)
    # ablegen: gut, Platte scheitert, Zeile scheitert (Datei wird entfernt), Entfernen der Datei scheitert dabei auch
    f.antworten += [NEU, _zeile()]
    _ablegen(name="geheimer-leitfaden.pdf")
    with monkeypatch.context() as m:
        m.setattr(unterlagen_ablage, "ablegen", lambda *a: (_ for _ in ()).throw(PermissionError("x")))
        f.antworten += [NEU]
        _abgelehnt(lambda: _ablegen(name="geheimer-leitfaden.pdf"))
    f.antworten.clear()
    f.antworten += [NEU, []]
    f.fehler += [None, RuntimeError("db weg blumen")]
    with monkeypatch.context() as m:
        m.setattr(os, "remove", lambda *a, **k: (_ for _ in ()).throw(PermissionError("gesperrt")))
        _abgelehnt(lambda: _ablegen(name="geheimer-leitfaden.png", roh=PNG))
    os.remove(_ordner(ablage) / PNG_PLATTE)
    # Zeile scheitert, aber eine steht schon; Zeile scheitert und das Nachlesen auch
    f.antworten.clear()
    f.fehler.clear()
    f.antworten += [NEU, [{"id": U2, "anzeigename": "geheimer-leitfaden.png", "art": "bild"}]]
    f.fehler += [None, RuntimeError("db weg")]
    _ablegen(name="geheimer-leitfaden.png", roh=PNG)
    os.remove(_ordner(ablage) / PNG_PLATTE)
    f.antworten += [NEU]
    f.fehler += [None, RuntimeError("db weg"), RuntimeError("db weg")]
    _abgelehnt(lambda: _ablegen(name="geheimer-leitfaden.png", roh=PNG))
    f.antworten.clear()
    f.fehler.clear()
    f.antworten += [[{"n": "unlesbar", "vorhanden": False}]]
    _abgelehnt(lambda: _ablegen(name="geheimer-leitfaden.pdf"))
    # entfernen: gut und gescheitert
    f.antworten += [[{"dateiname": PDF_PLATTE}], [{"ergebnis": True}]]
    c.post("/api/pult/marke/unterlagen/entfernen", headers=H, json={"mandant": "blumen", "id": U1, "von": "Anna"})
    unterlagen_ablage.ablegen("blumen", PDF_PLATTE, PDF)
    f.antworten += [[{"dateiname": PDF_PLATTE}]]
    with monkeypatch.context() as m:
        m.setattr(os, "remove", lambda *a, **k: (_ for _ in ()).throw(PermissionError("gesperrt")))
        c.post("/api/pult/marke/unterlagen/entfernen", headers=H, json={"mandant": "blumen", "id": U1, "von": "Anna"})
    # lesen: gut und abgelehnt; Liste
    f.antworten += [[{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf"}], [{"ergebnis": AUFTRAG}]]
    _lesen(c, [U1])
    f.antworten += [[{"id": U1, "dateiname": PDF_PLATTE, "art": "pdf"}]]
    f.fehler += [None, _db_fehler("Der Assistent arbeitet gerade")]
    _lesen(c, [U1])
    f.antworten += [[{"id": U1, "anzeigename": "geheimer-leitfaden.pdf", "art": "pdf", "groesse": 1}]]
    c.get("/api/pult/marke/unterlagen?mandant=blumen", headers=H)
    # ausliefern: gut, nicht im Auftrag, fremde Marke, Datei fehlt
    f.antworten.append(_job())
    assert _holen(c, PDF_PLATTE).status_code == 200
    f.antworten.append(_job(anhaenge=[]))
    _holen(c, PDF_PLATTE)
    f.antworten.append(_job(mandant="werkstatt"))
    _holen(c, PDF_PLATTE)
    f.antworten.append(_job(anhaenge=[{"art": "bild", "name": PNG_PLATTE}]))
    _holen(c, PNG_PLATTE)
    # loeschen der Marke raeumt die Ablage
    f.antworten += [ANDERE_AKTIV, GELOESCHT]
    c.post("/api/pult/marke/loeschen", headers=H, json={"mandant": "blumen", "von": "Anna", "bestaetigung": "blumen"})
    eigene = [r for r in caplog.records if not r.name.startswith(("httpx", "httpcore"))]
    text = "\n".join(r.getMessage() for r in eigene)
    assert any("Unterlagen" in r.getMessage() for r in eigene)   # die Fehlerwege protokollieren wirklich
    for verboten in ("blumen", "werkstatt", "geheim", "leitfaden", PDF_PLATTE, PDF_PLATTE[4:20], PNG_PLATTE[4:20],
                     "INHALT", "Anna"):
        assert verboten not in text, verboten
