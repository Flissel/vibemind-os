"""Werkbank-API (Arbeiter, Pult, Upload in Teilen) ohne echte DB - FalscheDB wie test_auftrag_api."""
import copy
import hashlib
import json
import re
import types

import pytest
from fastapi.testclient import TestClient

from spaces.marketing.api import medien_mandant, medienablage, server, video, video_setup, werkbank
from spaces.marketing.claw.werkbank_grenzen import REEL_SATZ
from spaces.marketing.sync import _db
from spaces.marketing.tests.test_bilder_api import FalschePsql
from spaces.marketing.tests.test_pult_api import FalscheDB

AID = "0123abcd-4444-4444-4444-444444444444"
SID = "0123abcd-6666-6666-6666-666666666666"
VID2 = "0123abcd-5555-5555-5555-555555555555"
BK, PK, AK = "bild-k", "pult-k", "api-k"
B, P = {"X-Bild-Key": BK}, {"X-Pult-Key": PK}
A = "/api/werkbank/arbeiter"
PW = "/api/pult/werkbank"
NAME = "wb-0123abcd-s01-f1.mp4"
KENNUNG = "wb-abcdefghij"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100
KOPF_OK = {"mandant": "fin2gether", "stand": "in_arbeit", "werkbank": None}
SZENE_OK = {"auftrag": AID, "nr": 1, "mandant": "fin2gether"}
GESENDET_NEIN = [{"gesendet": False}]     # Antwort auf marketing._video_gesendet vor dem Schreiben (112)


def gliederung(n: int) -> dict:
    return {"titel": "T", "hook": "H", "stufen": [{"name": "Eins", "szenen": [{"kurz": f"s{i}"} for i in range(n)]}],
            "fehlt": []}


@pytest.fixture
def db(monkeypatch, tmp_path):
    f = FalscheDB()
    f.psql = FalschePsql(f)
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setattr(_db, "_run_psql", f.psql)
    monkeypatch.setenv("MARKETING_BILD_KEY", BK)
    monkeypatch.setenv("MARKETING_PULT_KEY", PK)
    monkeypatch.setenv("MARKETING_BILD_ORDNER", str(tmp_path))
    monkeypatch.delenv("MARKETING_WERKBANK_MAX_BYTES", raising=False)
    monkeypatch.setattr(server, "API_KEY", AK)
    monkeypatch.setattr(werkbank.shutil, "disk_usage", lambda o: types.SimpleNamespace(free=10 * 1024 ** 3))
    # /arbeit liest das Video-Setup je Marke; hier wie ohne 117 (kein Setup, keine Abfrage aus der Warteschlange)
    monkeypatch.setattr(video_setup, "fuer_arbeit", lambda mandant: None)
    f.ordner = tmp_path
    return f


@pytest.fixture
def c():
    return TestClient(server.app)


def beginnen(db, c, groesse, name=NAME):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/datei/{name}/beginnen", json={"bytes": groesse}, headers=B)
    assert r.status_code == 200, r.text


def teil(db, c, daten, offset, name=NAME):
    db.antworten = [[KOPF_OK]]
    return c.put(f"{A}/{AID}/datei/{name}/teil?offset={offset}", content=daten, headers=B)


# ─── Schluessel und Verknuepfung ─────────────────────────────────────────


def test_ohne_schluessel_401(db, c):
    assert c.get(f"{A}/arbeit").status_code == 401
    assert c.post(f"{A}/naechster", headers={"X-Bild-Key": "falsch"}).status_code == 401
    assert c.post(f"{A}/{AID}/datei/{NAME}/beginnen", json={"bytes": 1}).status_code == 401
    assert c.get(f"{A}/{AID}/datei/{NAME}").status_code == 401
    assert c.get(f"{PW}/{AID}?mandant=vibemind").status_code == 401
    assert c.get(f"{PW}/v/{KENNUNG}", headers={"X-Pult-Key": "falsch"}).status_code == 401
    assert c.post(f"{PW}/v/{KENNUNG}/urteil", json={}).status_code == 401 and db.sql == []


def test_naechster_beginnt_das_werk(db, c):
    db.antworten = [[{"a": {"id": AID, "art": "video"}}], [{"w": {"auftrag": AID}}]]
    r = c.post(f"{A}/naechster", headers=B)
    assert r.status_code == 200 and r.json() == {"auftrag": {"id": AID, "art": "video"}}
    assert "auftrag.video_naechster('10 minutes'" in db.sql[0]
    assert f"marketing.video_werk_beginnen('{AID}'::uuid)" in db.sql[1]


def test_naechster_leer(db, c):
    db.antworten = [[{"a": None}]]
    assert c.post(f"{A}/naechster", headers=B).json() == {"auftrag": None} and len(db.sql) == 1


def test_weiter_und_frist(db, c):
    db.antworten = [[KOPF_OK], [{"ok": True}], [KOPF_OK], [{"ok": True}]]
    assert c.post(f"{A}/{AID}/weiter", headers=B).json() == {"ok": True}
    assert "an = 'marketing'" in db.sql[0] and "art = 'video'" in db.sql[0]
    assert "auftrag.verlaengern" in db.sql[1]
    assert c.post(f"{A}/{AID}/frist", headers=B).json() == {"ok": True}
    assert f"auftrag.renderfrist('{AID}'::uuid, 1440)" in db.sql[3]


@pytest.mark.parametrize("methode, pfad, body", [
    ("post", "weiter", None), ("post", "frist", None), ("post", "gliederung", {"gliederung": gliederung(8)}),
    ("post", "szene-nehmen", None), ("post", "aufruf", None), ("post", "hinweis", {"key": "k", "satz": "s"}),
    ("post", f"datei/{NAME}/beginnen", {"bytes": 5}), ("post", f"datei/{NAME}/abschliessen", {"sha256": "0" * 64}),
    ("get", f"datei/{NAME}", None)])
def test_fremder_auftrag_404_ohne_schreiben(db, c, methode, pfad, body):
    db.antworten = [[]]
    r = getattr(c, methode)(f"{A}/{AID}/{pfad}", headers=B, **({"json": body} if body else {}))
    assert r.status_code == 404
    assert len(db.sql) == 1 and "an = 'marketing'" in db.sql[0] and "art = 'video'" in db.sql[0]
    assert "SELECT marketing.video_" not in db.sql[0] and "SELECT auftrag." not in db.sql[0]


def test_szenenroute_fremder_auftrag_404(db, c):
    db.antworten = [[]]
    r = c.post(f"{A}/szene/{SID}/fehler", json={"grund": "x"}, headers=B)
    assert r.status_code == 404 and len(db.sql) == 1 and "art = 'video'" in db.sql[0]


def test_arbeit_mit_markenstimme(db, c, monkeypatch):
    monkeypatch.setattr(video, "stimmen_liste", lambda: ["anna"])
    db.antworten = [[{"w": {"auftrag": AID, "mandant": "fin2gether", "stimme": None}},
                     {"w": {"auftrag": VID2, "mandant": "vibemind"}}],
                    [{"s": "anna"}], []]
    r = c.get(f"{A}/arbeit", headers=B)
    assert r.status_code == 200
    stimmen = [w["stimme"] for w in r.json()["werke"]]
    assert stimmen == ["anna", "standard"]
    assert "marketing.video_arbeit()" in db.sql[0]


def test_werk_traegt_mandant_name(db, c, monkeypatch):
    """Welle 1c: /arbeit legt den Namen der Marke (marketing.mandanten.name) als mandant_name ins Werk, gelesen in
    derselben Abfrage. Ohne Zeile in mandanten ist er der leere Text (coalesce im SQL, None hier ebenso)."""
    monkeypatch.setattr(video, "stimmen_liste", lambda: [])
    db.antworten = [[{"w": {"auftrag": AID, "mandant": "markeb"}, "mandant_name": "Marke B GmbH"},
                     {"w": {"auftrag": VID2, "mandant": "acme"}, "mandant_name": ""},
                     {"w": {"auftrag": AID, "mandant": "vibemind"}, "mandant_name": None},
                     {"w": {"auftrag": VID2, "mandant": "vibemind"}}],
                    [], [], [], [], [], []]
    werke = c.get(f"{A}/arbeit", headers=B).json()["werke"]
    assert [w["mandant_name"] for w in werke] == ["Marke B GmbH", "", "", ""]
    sql = db.sql[0]
    assert "marketing.video_arbeit()" in sql and "marketing.mandanten" in sql
    assert re.search(r"coalesce\(\(SELECT m\.name FROM marketing\.mandanten m WHERE m\.id = [^)]*'mandant'\), ''\)",
                     sql)
    assert len([s for s in db.sql if "marketing.mandanten" in s]) == 1           # keine eigene Abfrage je Werk
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|WITH)\b", sql)


def _setup_lesen(monkeypatch, antwort):
    """video_setup.fuer_arbeit ersetzt: zaehlt die Aufrufe (Marke je Aufruf), gibt immer dasselbe Objekt."""
    aufrufe = []

    def fuer_arbeit(mandant):
        aufrufe.append(mandant)
        return antwort
    monkeypatch.setattr(video_setup, "fuer_arbeit", fuer_arbeit)
    monkeypatch.setattr(video, "stimmen_liste", lambda: [])
    return aufrufe


def test_arbeit_haengt_setup_der_marke_an(db, c, monkeypatch):
    aufrufe = _setup_lesen(monkeypatch, {"stimme": "konto:AbCdEfGh12", "figur": None})
    db.antworten = [[{"w": {"auftrag": AID, "mandant": "firma-a"}}], [], []]
    r = c.get(f"{A}/arbeit", headers=B)
    assert r.status_code == 200
    assert r.json()["werke"][0]["setup"] == {"stimme": "konto:AbCdEfGh12", "figur": None}
    assert aufrufe == ["firma-a"]


def test_arbeit_ohne_117_kein_setup(db, c, monkeypatch):
    aufrufe = _setup_lesen(monkeypatch, None)
    db.antworten = [[{"w": {"auftrag": AID, "mandant": "firma-a"}}], [], []]
    werk = c.get(f"{A}/arbeit", headers=B).json()["werke"][0]
    assert "setup" not in werk and aufrufe == ["firma-a"]


def test_arbeit_setup_nicht_lesbar_geht_durch(db, c, monkeypatch):
    _setup_lesen(monkeypatch, {"nicht_lesbar": True})
    db.antworten = [[{"w": {"auftrag": AID, "mandant": "firma-a"}}], [], []]
    werk = c.get(f"{A}/arbeit", headers=B).json()["werke"][0]
    assert werk["setup"] == {"nicht_lesbar": True}


def test_arbeit_liest_setup_einmal_je_marke(db, monkeypatch):
    """Zwei Werke derselben Marke: ein Aufruf, je Werk eine eigene Kopie. Ohne Marke kein Aufruf und kein setup.
    Direkt gerufen (nicht ueber HTTP), damit die Gleichheit der Objekte pruefbar bleibt."""
    gegeben = {"stimme": "konto:AbCdEfGh12", "figur": None}
    aufrufe = _setup_lesen(monkeypatch, gegeben)
    db.antworten = [[{"w": {"auftrag": AID, "mandant": "firma-a"}}, {"w": {"auftrag": VID2, "mandant": "firma-a"}},
                     {"w": {"auftrag": AID}}], [], [], []]
    erstes, zweites, drittes = werkbank.arbeit(x_bild_key=BK)["werke"]
    assert aufrufe == ["firma-a"]
    assert "setup" not in drittes
    assert erstes["setup"] == gegeben and zweites["setup"] == gegeben
    assert erstes["setup"] is not zweites["setup"]
    assert erstes["setup"] is not gegeben and zweites["setup"] is not gegeben



# ─── Gliederung, Text, Bild ──────────────────────────────────────────────


def test_gliederung_ok_und_stufen_ueber_alle_szenen(db, c):
    g = {"stufen": [{"name": "A", "szenen": [{"kurz": "a"}] * 4}, {"name": "B", "szenen": ["b1", "b2", "b3", "b4"]}]}
    db.antworten = [[KOPF_OK], [{"k": KENNUNG}]]
    r = c.post(f"{A}/{AID}/gliederung", json={"gliederung": g, "quellen": [{"u": 1}]}, headers=B)
    assert r.status_code == 200 and r.json() == {"kennung": KENNUNG}
    assert "marketing.video_gliederung_setzen" in db.sql[1]


@pytest.mark.parametrize("n", [7, 16, 30])
def test_gliederung_falsche_szenenzahl_422(db, c, n):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/gliederung", json={"gliederung": gliederung(n), "quellen": []}, headers=B)
    assert r.status_code == 422 and len(db.sql) == 1


@pytest.mark.parametrize("muell", ["", "  ", None, 5, [], {}, {"kurz": ""}, {"kurz": 3}, {"bildart": "slide"}])
def test_gliederung_mit_muelleintrag_422(db, c, muell):
    g = gliederung(8)
    g["stufen"][0]["szenen"].append(muell)                   # 8 gueltige + Muell: SQL machte daraus 9 Szenen
    db.antworten = [[KOPF_OK]]
    assert c.post(f"{A}/{AID}/gliederung", json={"gliederung": g}, headers=B).status_code == 422
    assert len(db.sql) == 1


def test_gliederung_15_gueltige_plus_muell_422_und_16_gueltige_422(db, c):
    g = gliederung(15)
    g["stufen"].append({"name": "Z", "szenen": [None]})
    db.antworten = [[KOPF_OK]]
    assert c.post(f"{A}/{AID}/gliederung", json={"gliederung": g}, headers=B).status_code == 422
    db.antworten = [[KOPF_OK]]
    assert c.post(f"{A}/{AID}/gliederung", json={"gliederung": gliederung(16)}, headers=B).status_code == 422


def test_gliederung_stufe_ohne_szenenliste_422(db, c):
    db.antworten = [[KOPF_OK]]
    g = {"stufen": [{"name": "A", "szenen": "x"}]}
    assert c.post(f"{A}/{AID}/gliederung", json={"gliederung": g}, headers=B).status_code == 422


def test_gliederung_ohne_stufen_422(db, c):
    db.antworten = [[KOPF_OK]]
    assert c.post(f"{A}/{AID}/gliederung", json={"gliederung": {"stufen": []}}, headers=B).status_code == 422


def test_gliederung_nicht_dran_409(db, c):
    db.antworten = [[KOPF_OK], [{"k": None}]]
    assert c.post(f"{A}/{AID}/gliederung", json={"gliederung": gliederung(8)}, headers=B).status_code == 409


# ─── Kurzform: ein ganzes Reel in einem Aufruf (Stufe B) ─────────────────

KURZ = {"gliederung": {"titel": "T", "stufen": [{"name": "Kurzvideo", "szenen": [{"kurz": "a"}, {"kurz": "b"}]}]},
        "szenen": [{"kurz": "a", "sprechtext": "Eins zwei drei. Vier fünf sechs.",
                    "bild": {"schritte": [{"vorlage": "avatar", "ab_satz": 0},
                                          {"vorlage": "bildszene", "ab_satz": 1, "datei": "probe/a.png"}]},
                    "vorgabe": [{"nr": 1}, {"nr": 2}]}] * 2}


def _szenen_mit(nr: int, **feld) -> dict:
    """Kopie der Szenen von KURZ (die beiden Eintraege sind dasselbe Objekt), Szene `nr` mit geaenderten Feldern."""
    szenen = copy.deepcopy(KURZ["szenen"])
    szenen[nr - 1] = {**szenen[nr - 1], **feld}
    return {"szenen": szenen}


def test_kurzform_setzt_ueber_die_neue_funktion(db, c):
    db.antworten = [[KOPF_OK], [{"n": 2}]]
    r = c.post(f"{A}/{AID}/kurzform", json=KURZ, headers=B)
    assert r.status_code == 200 and r.json() == {"szenen": 2}
    assert "to_jsonb(w)->>'form'" in db.sql[0]
    assert db.sql[1].startswith(f"SELECT marketing.video_kurzform_setzen('{AID}'::uuid, ")


def test_kurzform_nicht_dran_409(db, c):
    db.antworten = [[KOPF_OK], [{"n": None}]]
    r = c.post(f"{A}/{AID}/kurzform", json=KURZ, headers=B)
    assert r.status_code == 409 and r.json()["detail"] == "Die Kurzform ist gerade nicht dran"
    assert len(db.sql) == 2


@pytest.mark.parametrize("fehler", [
    RuntimeError("psql: ERROR:  Szene 3: Pflichtfeld fehlt\n"
                 "CONTEXT:  PL/pgSQL function marketing.video_kurzform_setzen"),
    RuntimeError("ssh: Verbindung abgebrochen"),
    None])                                                   # keine Zeile zurueck
def test_kurzform_datenbankfehler_503_mit_festem_satz(db, c, fehler):
    """Der Weg hat den Koerper selbst geprueft: ein Fehler der Datenbank beim Schreiben ist unerwartet. Er ist 503
    (der Arbeiter versucht es im naechsten Durchlauf neu) mit genau einem festen Satz, nie die rohe Zeile."""
    db.antworten = [[KOPF_OK], []]
    db.fehler = [None, fehler]
    r = c.post(f"{A}/{AID}/kurzform", json=KURZ, headers=B)
    assert r.status_code == 503 and r.json()["detail"] == werkbank.KURZFORM_DB_FEHLER
    assert werkbank.KURZFORM_DB_FEHLER == "Die Datenbank hat das Reel gerade nicht angenommen."
    assert "Szene" not in r.text and "video_kurzform_setzen" not in r.text and len(db.sql) == 2


def test_kurzform_unzulaessiges_zeichen_bleibt_422_ohne_schreiben(db, c):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/kurzform", json={**KURZ, **_szenen_mit(1, sprechtext="Eins\x00zwei.")}, headers=B)
    assert r.status_code == 422 and r.json()["detail"] == "Ungueltige Eingabe (unzulaessiges Zeichen)"
    assert len(db.sql) == 1


@pytest.mark.parametrize("aenderung, satz", [
    ({"szenen": KURZ["szenen"][:1]}, "Eine Kurzform braucht 2 bis 6 Szenen"),
    ({"szenen": KURZ["szenen"] * 4}, "Eine Kurzform braucht 2 bis 6 Szenen"),
    (_szenen_mit(1, bild={"schritte": [{"vorlage": "avatar", "ab_satz": n} for n in range(17)]}),
     "Szene 1: Ein Bild der Kurzform braucht 2 bis 16 Schritte"),
    (_szenen_mit(2, bild={"schritte": [{"vorlage": "agenda", "ab_satz": 0}, {"vorlage": "avatar", "ab_satz": 1}]}),
     "Szene 2: Schritt 1 hat keine Vorlage des Hochformats"),
    (_szenen_mit(1, vorgabe=[{"nr": n} for n in range(1, 6)]), "Szene 1: Die Vorgabe nennt 2 bis 4 Abschnitte"),
    ({"gliederung": None}, "Eine Kurzform braucht eine Gliederung")])
def test_kurzform_grenzen_422_ohne_schreiben(db, c, aenderung, satz):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/kurzform", json={**KURZ, **aenderung}, headers=B)
    assert r.status_code == 422 and r.json()["detail"] == satz and len(db.sql) == 1


@pytest.mark.parametrize("aenderung, satz", [
    (_szenen_mit(2, sprechtext="   "), "Szene 2: Sprechtext fehlt"),
    (_szenen_mit(1, sprechtext=None), "Szene 1: Sprechtext fehlt"),
    ({"szenen": [KURZ["szenen"][0], "kein Objekt"]}, "Szene 2: Sprechtext fehlt"),
    (_szenen_mit(1, bild=None), "Szene 1: Ein Bild der Kurzform braucht 2 bis 16 Schritte"),
    (_szenen_mit(2, bild={"schritte": [{"vorlage": "avatar"}, "titel"]}),
     "Szene 2: Schritt 2 hat keine Vorlage des Hochformats"),
    (_szenen_mit(2, vorgabe=[{"nr": 1}]), "Szene 2: Die Vorgabe nennt 2 bis 4 Abschnitte"),
    (_szenen_mit(1, vorgabe=None), "Szene 1: Die Vorgabe nennt 2 bis 4 Abschnitte"),
    ({"gliederung": ["keine", "Gliederung"]}, "Eine Kurzform braucht eine Gliederung"),
    ({"szenen": None}, "Eine Kurzform braucht 2 bis 6 Szenen"),
    (_szenen_mit(1, sprechtext="x" * (werkbank.JSON_MAX + 1)), "Die Kurzform ist zu groß")])
def test_kurzform_weitere_saetze_422_ohne_schreiben(db, c, aenderung, satz):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/kurzform", json={**KURZ, **aenderung}, headers=B)
    assert r.status_code == 422 and r.json()["detail"] == satz and len(db.sql) == 1


def test_kurzform_ohne_schluessel_401_fremder_auftrag_404(db, c):
    kaputt = {**KURZ, "szenen": []}                            # 401 und 404 kommen vor jeder Pruefung (422)
    assert c.post(f"{A}/{AID}/kurzform", json=kaputt).status_code == 401
    assert c.post(f"{A}/{AID}/kurzform", json=kaputt, headers={"X-Bild-Key": "falsch"}).status_code == 401
    assert db.sql == []
    assert c.post(f"{A}/kaputt/kurzform", json=kaputt, headers=B).status_code == 404 and db.sql == []
    db.antworten = [[]]
    r = c.post(f"{A}/{AID}/kurzform", json=kaputt, headers=B)
    assert r.status_code == 404
    assert len(db.sql) == 1 and "an = 'marketing'" in db.sql[0] and "art = 'video'" in db.sql[0]
    assert "SELECT marketing.video_" not in db.sql[0]


def test_kurzform_text_geht_nur_gequotet_ins_sql(db, c):
    boese = "a'); DROP TABLE x; --"
    body = {**KURZ, **_szenen_mit(1, sprechtext=boese)}
    db.antworten = [[KOPF_OK], [{"n": 2}]]
    assert c.post(f"{A}/{AID}/kurzform", json=body, headers=B).status_code == 200
    assert boese not in db.sql[1] and "a''); DROP TABLE x; --" in db.sql[1]
    assert db.sql[1].endswith("::jsonb) AS n")


def test_lange_form_grenzen_unveraendert():
    assert (werkbank.SZENEN_MIN, werkbank.SZENEN_MAX) == (8, 15) and werkbank.SCHRITTE_MAX == 5


def test_pult_werk_meldet_reel(db, c):
    db.antworten = [[{**KOPF_OK, "form": "kurz"}], [{"w": {"auftrag": AID}}]]
    r = c.get(f"{PW}/{AID}?mandant=fin2gether", headers=P)
    assert r.status_code == 200 and r.json()["reel"] is True
    assert "(SELECT to_jsonb(w)->>'form' FROM marketing.video_werke w WHERE w.auftrag = auftraege.id) AS form" \
        in db.sql[0]
    assert len(db.sql) == 2                                    # keine eigene Abfrage fuer das Kennzeichen
    for kopf in ({**KOPF_OK, "form": "lang"}, KOPF_OK, {**KOPF_OK, "form": None}):   # ohne 119: form NULL
        db.antworten = [[kopf], [{"w": {"auftrag": AID}}]]
        assert c.get(f"{PW}/{AID}?mandant=fin2gether", headers=P).json()["reel"] is False


def test_vorschlag_kopf_liest_form(db, c):
    db.antworten = [[{"auftrag": AID, "szene": None, "tor": "gliederung", "stand": "offen", "mandant": "fin2gether",
                      "nr": None, "form": "kurz"}]]
    assert c.get(f"{PW}/v/{KENNUNG}", headers=P).status_code == 200
    assert "(SELECT to_jsonb(w)->>'form' FROM marketing.video_werke w WHERE w.auftrag = v.auftrag) AS form" \
        in db.sql[0]
    assert len(db.sql) == 1


TEXT = {"sprechtext": "Hallo.", "bildart": "slide", "uebergang": "schnitt", "quellen": [],
        "bild": {"schritte": [{"vorlage": "titel"}, {"vorlage": "zahl"}]}}


def test_text_ok(db, c):
    db.antworten = [[SZENE_OK], [{"k": KENNUNG}]]
    r = c.post(f"{A}/szene/{SID}/text", json=TEXT, headers=B)
    assert r.status_code == 200 and r.json() == {"kennung": KENNUNG}
    assert "marketing.video_szene_text_setzen" in db.sql[1]


def test_text_unbekannte_vorlage_422(db, c):
    db.antworten = [[SZENE_OK]]
    bild = {"schritte": [{"vorlage": "titel"}, {"vorlage": "gibtsnicht"}]}
    assert c.post(f"{A}/szene/{SID}/text", json={**TEXT, "bild": bild}, headers=B).status_code == 422


@pytest.mark.parametrize("aenderung", [
    {"bildart": "foto"}, {"uebergang": "wisch"}, {"bild": {"schritte": [{"vorlage": "titel"}]}},
    {"bild": {}}, {"bild": {"vorlage": "titel"}}, {"bild": {"schritte": "x"}}, {"bild": None},
    {"bild": {"schritte": [{"vorlage": "titel"}, "text"]}}, {"bild": {"schritte": [{"vorlage": "titel"}, {}]}},
    {"bild": {"schritte": [{"vorlage": "titel"}] * 6}}, {"sprechtext": ""}])
def test_text_ungueltig_422(db, c, aenderung):
    db.antworten = [[SZENE_OK]]
    assert c.post(f"{A}/szene/{SID}/text", json={**TEXT, **aenderung}, headers=B).status_code == 422
    assert len(db.sql) == 1


@pytest.mark.parametrize("bildart", ["slide", "avatar_gross", "avatar_slide", "clip"])
@pytest.mark.parametrize("bild", [{}, {"schritte": []}, {"schritte": [{"vorlage": "titel"}]},
                                  {"schritte": [{"vorlage": "titel"}, {"vorlage": "nix"}]}])
def test_bild_ohne_gueltige_schritte_422_fuer_jede_bildart(db, c, bildart, bild):
    db.antworten = [[SZENE_OK]]
    assert c.post(f"{A}/szene/{SID}/bild", json={"bildart": bildart, "bild": bild}, headers=B).status_code == 422
    assert len(db.sql) == 1


def test_bild(db, c):
    db.antworten = [[SZENE_OK], [{"ok": True}]]
    r = c.post(f"{A}/szene/{SID}/bild", json={"bildart": "avatar_slide", "bild": TEXT["bild"]}, headers=B)
    assert r.status_code == 200 and r.json() == {"ok": True} and "video_szene_bild_setzen" in db.sql[1]
    db.antworten = [[SZENE_OK]]
    assert c.post(f"{A}/szene/{SID}/bild", json={"bildart": "x", "bild": TEXT["bild"]}, headers=B).status_code == 422


BELEGE = [{"aussage": "12 Teilnehmer pro Gruppe", "quelle": "auftrag"}, {"aussage": "30 % Zeit", "quelle": "Marke.md"}]


def test_text_traegt_belege(db, c):
    db.antworten = [[SZENE_OK], [{"k": KENNUNG}]]
    r = c.post(f"{A}/szene/{SID}/text", json={**TEXT, "belege": BELEGE}, headers=B)
    assert r.status_code == 200
    assert '"belege": [{"aussage": "12 Teilnehmer pro Gruppe", "quelle": "auftrag"}' in db.sql[1]
    db.antworten = [[SZENE_OK], [{"k": KENNUNG}]]
    c.post(f"{A}/szene/{SID}/text", json=TEXT, headers=B)              # ohne belege: leere Liste
    assert '"belege": []' in db.sql[3]


@pytest.mark.parametrize("belege", [
    "x", [1], [{"aussage": "a"}], [{"aussage": "", "quelle": "q"}], [{"aussage": "a", "quelle": "q", "x": 1}],
    [{"aussage": "a" * 501, "quelle": "q"}], [{"aussage": "a", "quelle": "q" * 201}], [{"aussage": "a", "quelle": "q"}] * 41])
def test_belege_grenzen_422(db, c, belege):
    db.antworten = [[SZENE_OK]]
    assert c.post(f"{A}/szene/{SID}/text", json={**TEXT, "belege": belege}, headers=B).status_code == 422
    assert len(db.sql) == 1


def _beleg_mit(**felder):
    return [{"aussage": "12 Teilnehmer", "quelle": "Fachquellen/a.md", **felder}]


@pytest.mark.parametrize("nr", [1, 3, 999])
def test_beleg_traegt_die_nummer_seiner_aussage(db, c, nr):
    """Sie steht unveraendert im SQL beider Wege und kommt mit /arbeit so zurueck, wie die Datenbank sie haelt."""
    belege = _beleg_mit(nr=nr)
    gespeichert = f'[{{"aussage": "12 Teilnehmer", "quelle": "Fachquellen/a.md", "nr": {nr}}}]'
    db.antworten = [[SZENE_OK], [{"k": KENNUNG}]]
    assert c.post(f"{A}/szene/{SID}/text", json={**TEXT, "belege": belege}, headers=B).status_code == 200
    assert f'"belege": {gespeichert}' in db.sql[1]
    db.antworten = [[SZENE_OK], [{"ok": True}]]
    assert c.post(f"{A}/szene/{SID}/bild", json={"bildart": "slide", "bild": TEXT["bild"], "belege": belege},
                  headers=B).status_code == 200
    assert f"'{gespeichert}'::jsonb) AS ok" in db.sql[3]
    db.antworten = [[{"w": {"auftrag": AID, "szenen": [{"nr": 1, "belege": belege}]}, "mandant_name": "Muster GmbH"}]]
    assert c.get(f"{A}/arbeit", headers=B).json()["werke"][0]["szenen"][0]["belege"] == belege


@pytest.mark.parametrize("felder", [{"nr": 0}, {"nr": -1}, {"nr": True}, {"nr": "3"}, {"nr": 1000}, {"nr": 3.5},
                                    {"nr": None}, {"x": 1}, {"nr": 3, "x": 1}])
@pytest.mark.parametrize("weg", ["text", "bild"])
def test_beleg_mit_falscher_nummer_oder_fremdem_feld_422(db, c, weg, felder):
    db.antworten = [[SZENE_OK]]
    koerper = {**TEXT, "bildart": "slide", "belege": _beleg_mit(**felder)}
    assert c.post(f"{A}/szene/{SID}/{weg}", json=koerper, headers=B).status_code == 422
    assert len(db.sql) == 1


def test_belege_grenzen_kommen_aus_einer_quelle():
    """N4: API und Pruefung des Arbeiters lesen dieselben Grenzen."""
    from spaces.marketing.api import werkbank
    from spaces.marketing.claw import video_texte, werkbank_grenzen as g
    for name in ("BELEGE_MAX", "BELEG_AUSSAGE_MAX", "BELEG_QUELLE_MAX"):
        assert getattr(werkbank, name) == getattr(video_texte, name) == getattr(g, name)
    assert (g.BELEGE_MAX, g.BELEG_AUSSAGE_MAX, g.BELEG_QUELLE_MAX) == (40, 500, 200)


def test_bild_mit_quellen_und_belegen(db, c):
    db.antworten = [[SZENE_OK], [{"ok": True}]]
    r = c.post(f"{A}/szene/{SID}/bild", json={"bildart": "slide", "bild": TEXT["bild"], "quellen": ["Marke.md"],
                                              "belege": BELEGE[1:]}, headers=B)
    assert r.status_code == 200
    assert '\'["Marke.md"]\'::jsonb, \'[{"aussage": "30 % Zeit", "quelle": "Marke.md"}]\'::jsonb) AS ok' in db.sql[1]
    db.antworten = [[SZENE_OK], [{"ok": True}]]
    c.post(f"{A}/szene/{SID}/bild", json={"bildart": "slide", "bild": TEXT["bild"]}, headers=B)
    assert "NULL::jsonb, NULL::jsonb) AS ok" in db.sql[3]


def test_szene_nehmen(db, c):
    db.antworten = [[KOPF_OK], [{"s": {"id": SID, "nr": 1}}]]
    r = c.post(f"{A}/{AID}/szene-nehmen", headers=B)
    assert r.json() == {"szene": {"id": SID, "nr": 1}} and "'20 minutes'::interval" in db.sql[1]


# ─── Clip, Fehler, Hinweis, Aufruf, Fertig ───────────────────────────────

CLIP = {"variante": 1, "datei": NAME, "dauer_s": 21.5, "stimme": "eigene-c", "engine": "chatterbox"}


def test_clip_ok(db, c):
    (db.ordner / NAME).write_bytes(MP4)
    db.antworten = [[SZENE_OK], [{"k": KENNUNG}]]
    r = c.post(f"{A}/szene/{SID}/clip", json=CLIP, headers=B)
    assert r.status_code == 200 and r.json() == {"kennung": KENNUNG}
    assert "video_szene_clip_setzen" in db.sql[1] and NAME in db.sql[1]


def test_clip_variante_null_wird_angenommen(db, c):
    """Szenen beginnen bei Variante 0 (099); die erste Datei heisst f0."""
    (db.ordner / "wb-0123abcd-s01-f0.mp4").write_bytes(MP4)
    db.antworten = [[SZENE_OK], [{"k": KENNUNG}]]
    r = c.post(f"{A}/szene/{SID}/clip", json={**CLIP, "variante": 0, "datei": "wb-0123abcd-s01-f0.mp4"}, headers=B)
    assert r.status_code == 200 and "video_szene_clip_setzen" in db.sql[1] and ", 0, " in db.sql[1]


@pytest.mark.parametrize("variante", [-1, 1001, 1.5, "0", True])
def test_clip_variante_ausserhalb_422(db, c, variante):
    db.antworten = [[SZENE_OK]]
    assert c.post(f"{A}/szene/{SID}/clip", json={**CLIP, "variante": variante}, headers=B).status_code == 422


def test_clip_dateiversion_muss_zur_variante_passen_409(db, c):
    (db.ordner / NAME).write_bytes(MP4)                      # f1, Body sagt variante 2
    db.antworten = [[SZENE_OK]]
    assert c.post(f"{A}/szene/{SID}/clip", json={**CLIP, "variante": 2}, headers=B).status_code == 409
    assert len(db.sql) == 1


def test_clip_fremder_dateiname_409(db, c):
    (db.ordner / "wb-ffffffff-s01-f1.mp4").write_bytes(MP4)
    db.antworten = [[SZENE_OK]]
    r = c.post(f"{A}/szene/{SID}/clip", json={**CLIP, "datei": "wb-ffffffff-s01-f1.mp4"}, headers=B)
    assert r.status_code == 409 and len(db.sql) == 1


def test_clip_andere_szene_409(db, c):
    (db.ordner / "wb-0123abcd-s02-f1.mp4").write_bytes(MP4)
    db.antworten = [[SZENE_OK]]
    assert c.post(f"{A}/szene/{SID}/clip", json={**CLIP, "datei": "wb-0123abcd-s02-f1.mp4"}, headers=B).status_code == 409


def test_clip_datei_fehlt_409(db, c):
    db.antworten = [[SZENE_OK]]
    assert c.post(f"{A}/szene/{SID}/clip", json=CLIP, headers=B).status_code == 409 and len(db.sql) == 1


def test_fehler_hinweis_aufruf(db, c):
    db.antworten = [[SZENE_OK], [{"ok": True}]]
    r = c.post(f"{A}/szene/{SID}/fehler", json={"grund": "x" * 500}, headers=B)
    assert r.json() == {"ok": True} and "x" * 300 in db.sql[1] and "x" * 301 not in db.sql[1]
    db.antworten = [[KOPF_OK], [{"ok": False}]]
    assert c.post(f"{A}/{AID}/hinweis", json={"key": "stimme_fehlt", "satz": "Satz."}, headers=B).json() == {"ok": False}
    assert c.post(f"{A}/{AID}/hinweis", json={"key": "Gross Klein", "satz": "s"}, headers=B).status_code == 422
    db.antworten = [[KOPF_OK], [{"n": 3}]]
    assert c.post(f"{A}/{AID}/aufruf", headers=B).json() == {"aufrufe": 3}


def test_aufgegeben_melden_szene_und_gliederung(db, c):
    db.antworten = [[SZENE_OK], [{"ok": True}]]
    r = c.post(f"{A}/szene/{SID}/aufgegeben", json={"grund": "Szene 1: Quelle fehlt.", "wunsch": "mehr"}, headers=B)
    assert r.json() == {"ok": True}
    assert f"marketing.video_szene_aufgeben('{SID}'::uuid, 'Szene 1: Quelle fehlt.', 'mehr')" in db.sql[1]
    db.antworten = [[SZENE_OK], [{"ok": False}]]
    assert c.post(f"{A}/szene/{SID}/aufgegeben", json={"grund": "g" * 400}, headers=B).json() == {"ok": False}
    assert "'" + "g" * 300 + "', '')" in db.sql[3]
    db.antworten = [[KOPF_OK], [{"ok": True}]]
    r = c.post(f"{A}/{AID}/gliederung-aufgegeben", json={"grund": "G"}, headers=B)
    assert r.json() == {"ok": True} and f"marketing.video_gliederung_aufgeben('{AID}'::uuid, 'G', '')" in db.sql[5]
    assert c.post(f"{A}/szene/{SID}/aufgegeben", json={"grund": 3}, headers=B).status_code == 422


def test_aufgegeben_fremder_auftrag_404(db, c):
    db.antworten = [[]]
    assert c.post(f"{A}/szene/{SID}/aufgegeben", json={"grund": "g"}, headers=B).status_code == 404
    db.antworten = [[]]
    assert c.post(f"{A}/{AID}/gliederung-aufgegeben", json={"grund": "g"}, headers=B).status_code == 404
    assert not any("aufgeben" in s for s in db.sql)


def test_video_gescheitert_mit_versuch(db, c):
    db.antworten = [[KOPF_OK], [{"ok": True}]]
    r = c.post(f"{A}/{AID}/video-gescheitert", json={"grund": "Platz fehlt.", "versuch": 2}, headers=B)
    assert r.json() == {"ok": True} and f"marketing.video_bau_gescheitert('{AID}'::uuid, 2, 'Platz fehlt.')" in db.sql[1]
    for koerper in ({"grund": "g"}, {"grund": "g", "versuch": -1}, {"grund": "g", "versuch": "1"}):
        assert c.post(f"{A}/{AID}/video-gescheitert", json=koerper, headers=B).status_code == 422


FERTIG = {"datei": "wb-0123abcd-video-f1.mp4", "bytes": 5000, "dauer_s": 240.0, "titel": "T", "beschreibung": "B",
          "zeitmarken": [{"t": 0, "titel": "Start"}], "messnotiz": "M", "warnungen": []}


def test_fertig_gibt_datei_im_koerper_weiter(db, c):
    (db.ordner / FERTIG["datei"]).write_bytes(MP4)
    db.antworten = [[KOPF_OK], [{"ok": True}]]
    r = c.post(f"{A}/{AID}/fertig", json=FERTIG, headers=B)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "video_fertig_setzen" in db.sql[1] and '"datei": "wb-0123abcd-video-f1.mp4"' in db.sql[1]


@pytest.mark.parametrize("aenderung", [{"titel": "x" * 101}, {"beschreibung": "x" * 5001}, {"messnotiz": "x" * 1501}])
def test_fertig_grenzen_422(db, c, aenderung):
    (db.ordner / FERTIG["datei"]).write_bytes(MP4)
    db.antworten = [[KOPF_OK]]
    assert c.post(f"{A}/{AID}/fertig", json={**FERTIG, **aenderung}, headers=B).status_code == 422


@pytest.mark.parametrize("aenderung", [
    {"zeitmarken": "x"}, {"zeitmarken": ["x"]}, {"zeitmarken": [{"t": 0}] * 101}, {"zeitmarken": [{"t": "x" * 600}]},
    {"warnungen": "x"}, {"warnungen": [1]}, {"warnungen": ["x"] * 51}, {"warnungen": ["x" * 501]}])
def test_fertig_zeitmarken_und_warnungen_422(db, c, aenderung):
    (db.ordner / FERTIG["datei"]).write_bytes(MP4)
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/fertig", json={**FERTIG, **aenderung}, headers=B)
    assert r.status_code == 422 and len(db.sql) == 1


def test_quellen_grenzen_422(db, c):
    for quellen in ("x", [1], ["x"] * 201, ["x" * 2001]):
        db.antworten = [[KOPF_OK]]
        r = c.post(f"{A}/{AID}/gliederung", json={"gliederung": gliederung(8), "quellen": quellen}, headers=B)
        assert r.status_code == 422, quellen


def test_fertig_datei_fehlt_oder_fremd_409(db, c):
    db.antworten = [[KOPF_OK]]
    assert c.post(f"{A}/{AID}/fertig", json=FERTIG, headers=B).status_code == 409
    db.antworten = [[KOPF_OK]]
    assert c.post(f"{A}/{AID}/fertig", json={**FERTIG, "datei": "wb-ffffffff-video-f1.mp4"}, headers=B).status_code == 409


# ─── Upload in Teilen ────────────────────────────────────────────────────


def test_platz_reicht_nicht_507(db, c, monkeypatch):
    monkeypatch.setattr(werkbank.shutil, "disk_usage", lambda o: types.SimpleNamespace(free=10))
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/datei/{NAME}/beginnen", json={"bytes": 1000}, headers=B)
    assert r.status_code == 507 and not (db.ordner / (NAME + ".teil")).exists()


def test_ueber_zwei_gb_413(db, c):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/datei/{NAME}/beginnen", json={"bytes": 2 * 1024 ** 3 + 1}, headers=B)
    assert r.status_code == 413 and not (db.ordner / (NAME + ".teil")).exists()


def test_max_bytes_aus_der_umgebung(db, c, monkeypatch):
    monkeypatch.setenv("MARKETING_WERKBANK_MAX_BYTES", "100")
    db.antworten = [[KOPF_OK]]
    assert c.post(f"{A}/{AID}/datei/{NAME}/beginnen", json={"bytes": 101}, headers=B).status_code == 413


@pytest.mark.parametrize("name", ["../x.mp4", "wb-0123abcd-s1-f1.mp4", "wb-0123abcd-s01-f1.mp4.teil", "wb-0123ABCD-s01-f1.mp4",
                                  "x.mp4", "wb-0123abcd-s01-f1000.mp4"])
def test_ungueltiger_name_422(db, c, name):
    # "../x.mp4" enthaelt "/": der Router findet die Route nicht (404); alle anderen scheitern am Muster (422).
    erwartet = 404 if "/" in name else 422
    r = c.post(f"{A}/{AID}/datei/{name}/beginnen", json={"bytes": 5}, headers=B)
    assert r.status_code == erwartet and db.sql == []
    assert not list(db.ordner.iterdir())


def test_name_eines_anderen_auftrags_422(db, c):
    r = c.post(f"{A}/{AID}/datei/wb-ffffffff-s01-f1.mp4/beginnen", json={"bytes": 5}, headers=B)
    assert r.status_code == 422 and db.sql == [] and not list(db.ordner.iterdir())


def test_beginnen_legt_leere_teil_datei_an(db, c):
    beginnen(db, c, 100)
    assert (db.ordner / (NAME + ".teil")).read_bytes() == b""


def test_teil_haengt_an_und_meldet_laenge(db, c):
    beginnen(db, c, 100)
    assert teil(db, c, b"a" * 40, 0).json() == {"laenge": 40}
    assert teil(db, c, b"b" * 10, 40).json() == {"laenge": 50}
    assert (db.ordner / (NAME + ".teil")).read_bytes() == b"a" * 40 + b"b" * 10


def test_teil_mit_falschem_offset_409_nennt_laenge(db, c):
    beginnen(db, c, 100)
    teil(db, c, b"a" * 40, 0)
    r = teil(db, c, b"b" * 10, 7)
    assert r.status_code == 409 and r.json()["laenge"] == 40
    assert (db.ordner / (NAME + ".teil")).stat().st_size == 40


def test_teil_ohne_beginnen_409(db, c):
    assert teil(db, c, b"a", 0).status_code == 409


def test_teil_ueber_angemeldete_groesse_413_und_aufgeraeumt(db, c):
    beginnen(db, c, 10)
    assert teil(db, c, b"a" * 11, 0).status_code == 413
    assert not list(db.ordner.iterdir())


def test_teil_ueber_8_mb_413_waehrend_des_lesens(db, c, monkeypatch):
    monkeypatch.setattr(werkbank, "TEIL_MAX", 1000)
    beginnen(db, c, 10_000)
    r = teil(db, c, b"a" * 1001, 0)
    assert r.status_code == 413 and not list(db.ordner.iterdir())


def test_teil_ueber_limit_ohne_content_length_413(db, c, monkeypatch):
    monkeypatch.setattr(werkbank, "TEIL_MAX", 1000)
    beginnen(db, c, 10_000)
    db.antworten = [[KOPF_OK]]
    r = c.put(f"{A}/{AID}/datei/{NAME}/teil?offset=0", content=(b"a" * 400 for _ in range(4)), headers=B)
    assert r.status_code == 413 and not list(db.ordner.iterdir())


def hochladen(db, c, daten, name=NAME, sha=None):
    beginnen(db, c, len(daten), name)
    assert teil(db, c, daten, 0, name).status_code == 200
    db.antworten = [[KOPF_OK]]
    return c.post(f"{A}/{AID}/datei/{name}/abschliessen",
                  json={"sha256": sha or hashlib.sha256(daten).hexdigest()}, headers=B)


def test_abschliessen_legt_datei_ab_und_ordnet_mandant_zu(db, c):
    r = hochladen(db, c, MP4)
    assert r.status_code == 200 and r.json()["datei"] == NAME
    assert (db.ordner / NAME).read_bytes() == MP4
    assert sorted(p.name for p in db.ordner.iterdir()) == [NAME]
    assert len(db.psql.sql) == 1 and NAME in db.psql.sql[0] and "fin2gether" in db.psql.sql[0]


def test_abgebrochener_upload_laesst_keine_zieldatei(db, c):
    r = hochladen(db, c, MP4, sha="0" * 64)
    assert r.status_code == 422
    assert not (db.ordner / NAME).exists() and not (db.ordner / (NAME + ".teil")).exists()
    assert not list(db.ordner.iterdir())


def test_abschliessen_ohne_anmeldedatei_laesst_kein_teil_zurueck(db, c):
    beginnen(db, c, 5)
    (db.ordner / (NAME + ".teil.groesse")).unlink()
    (db.ordner / (NAME + ".teil")).write_bytes(b"abc")
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/datei/{NAME}/abschliessen", json={"sha256": "0" * 64}, headers=B)
    assert r.status_code == 409 and not list(db.ordner.iterdir())


def test_zu_kurzer_upload_422_und_aufgeraeumt(db, c):
    beginnen(db, c, len(MP4) + 5)
    teil(db, c, MP4, 0)
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/datei/{NAME}/abschliessen", json={"sha256": "0" * 64}, headers=B)
    assert r.status_code == 422 and not list(db.ordner.iterdir())


def test_kein_mp4_422(db, c):
    daten = b"GIF89a" + b"\x00" * 100
    r = hochladen(db, c, daten)
    assert r.status_code == 422 and not list(db.ordner.iterdir()) and db.psql.sql == []


def test_zuordnung_scheitert_loescht_teil(db, c):
    db.psql.fehler = [RuntimeError("x")]
    r = hochladen(db, c, MP4)
    assert r.status_code == 503 and not list(db.ordner.iterdir())


def test_abschliessen_loescht_aeltere_fassung(db, c):
    (db.ordner / "wb-0123abcd-s01-f1.mp4").write_bytes(MP4)
    (db.ordner / "wb-0123abcd-s02-f1.mp4").write_bytes(MP4)          # andere Szene bleibt
    (db.ordner / "wb-0123abcd-s01-f3.mp4").write_bytes(MP4)          # neuere Fassung bleibt
    r = hochladen(db, c, MP4, name="wb-0123abcd-s01-f2.mp4")
    assert r.status_code == 200
    assert sorted(p.name for p in db.ordner.iterdir()) == [
        "wb-0123abcd-s01-f2.mp4", "wb-0123abcd-s01-f3.mp4", "wb-0123abcd-s02-f1.mp4"]


def test_datei_holen_nur_eigener_auftrag(db, c):
    (db.ordner / NAME).write_bytes(MP4)
    (db.ordner / "wb-ffffffff-s01-f1.mp4").write_bytes(MP4)
    db.antworten = [[KOPF_OK]]
    r = c.get(f"{A}/{AID}/datei/{NAME}", headers=B)
    assert r.status_code == 200 and r.content == MP4 and r.headers["content-type"] == "video/mp4"
    db.antworten = [[KOPF_OK]]
    assert c.get(f"{A}/{AID}/datei/wb-ffffffff-s01-f1.mp4", headers=B).status_code == 404
    assert c.get(f"{A}/{AID}/datei/..%2Fsecret.mp4", headers=B).status_code == 404   # Pfadtrenner: keine Route
    db.antworten = [[KOPF_OK]]
    assert c.get(f"{A}/{AID}/datei/wb-0123abcd-s09-f1.mp4", headers=B).status_code == 404


# ─── Pult ────────────────────────────────────────────────────────────────

VZ = {"auftrag": AID, "szene": SID, "tor": "text", "stand": "offen", "mandant": "fin2gether", "nr": 3}


def test_pult_vorschlag_nach_kennung(db, c):
    db.antworten = [[VZ]]
    r = c.get(f"{PW}/v/{KENNUNG}", headers=P)
    assert r.json() == {"auftrag": AID, "tor": "text", "nr": 3, "mandant": "fin2gether", "aktuell": True}
    db.antworten = [[{**VZ, "stand": "angenommen"}]]
    assert c.get(f"{PW}/v/{KENNUNG}", headers=P).json()["aktuell"] is False
    db.antworten = [[]]
    assert c.get(f"{PW}/v/{KENNUNG}", headers=P).status_code == 404
    assert c.get(f"{PW}/v/kaputt", headers=P).status_code == 404


def test_pult_werk_und_fremder_mandant(db, c):
    db.antworten = [[{**KOPF_OK, "werkbank": {"szenen": 8}}], [{"w": {"auftrag": AID, "szenen": []}}]]
    r = c.get(f"{PW}/{AID}?mandant=fin2gether", headers=P)
    assert r.status_code == 200 and r.json()["werkbank"] == {"szenen": 8} and r.json()["stand"] == "in_arbeit"
    db.antworten = [[KOPF_OK]]
    assert c.get(f"{PW}/{AID}?mandant=vibemind", headers=P).status_code == 404 and len(db.sql) == 3


def test_pult_werk_mit_lebender_gliederung_nennt_kennung(db, c):
    db.antworten = [[{**KOPF_OK, "werkbank": {"szenen": 8}}],
                    [{"w": {"auftrag": AID, "szenen": []}, "gliederung_kennung": KENNUNG}]]
    r = c.get(f"{PW}/{AID}?mandant=fin2gether", headers=P)
    assert r.status_code == 200 and r.json()["gliederung_kennung"] == KENNUNG
    assert set(r.json()) == {"werk", "stand", "werkbank", "gliederung_kennung", "kennungen",   # bisherige bleiben
                             "gesendet", "kein_kanal", "aussprache",                   # Brief 6: Aussprache je Firma
                             "stimmwahl",                                              # Brief 9: Stimmwahl (116)
                             "reel"}                                                   # Kurzform (119)
    sql = db.sql[1]
    assert "szene IS NULL" in sql and "tor = 'gliederung'" in sql and "'wartend', 'offen'" in sql
    assert f"v.auftrag = '{AID}'::uuid" in sql


def test_pult_werk_ohne_lebende_gliederung_kennung_null(db, c):
    db.antworten = [[KOPF_OK], [{"w": {"auftrag": AID}, "gliederung_kennung": None}]]
    r = c.get(f"{PW}/{AID}?mandant=fin2gether", headers=P)
    assert r.status_code == 200 and r.json()["gliederung_kennung"] is None and r.json()["werk"] == {"auftrag": AID}


def test_pult_werk_fremder_mandant_404_ohne_kennung(db, c):
    db.antworten = [[KOPF_OK]]
    r = c.get(f"{PW}/{AID}?mandant=vibemind", headers=P)
    assert r.status_code == 404 and "kennung" not in r.text and len(db.sql) == 1


def test_szene_fremder_mandant_404(db, c):
    db.antworten = [[KOPF_OK]]
    assert c.get(f"{PW}/{AID}/szene/1?mandant=vibemind", headers=P).status_code == 404
    assert len(db.sql) == 1


def test_pult_szene(db, c):
    db.antworten = [[KOPF_OK], [{"szene": {"id": SID, "nr": 1}, "kennung": KENNUNG}]]
    r = c.get(f"{PW}/{AID}/szene/1?mandant=fin2gether", headers=P)
    assert r.json() == {"szene": {"id": SID, "nr": 1}, "kennung": KENNUNG}


def test_wunsch_mandant_vom_vorschlag(db, c):
    db.antworten = [[VZ], [{"ok": True}]]
    r = c.post(f"{PW}/v/{KENNUNG}/wunsch", json={"wunsch": "kuerzer", "mandant": "fin2gether", "von": "felix"}, headers=P)
    assert r.json() == {"ok": True} and "video_wunsch_setzen" in db.sql[1]
    db.antworten = [[VZ]]
    r = c.post(f"{PW}/v/{KENNUNG}/wunsch", json={"wunsch": "x", "mandant": "vibemind", "von": "felix"}, headers=P)
    assert r.status_code == 404 and len(db.sql) == 3


def test_urteil_setzt_wunsch_vor_dem_entscheiden(db, c):
    db.antworten = [[VZ], [{"ok": True}], [{"e": {"ok": True, "stand": "text_ok"}}]]
    r = c.post(f"{PW}/v/{KENNUNG}/urteil",
               json={"urteil": "nochmal", "wunsch": "mehr Zahlen", "mandant": "fin2gether", "von": "felix"}, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True, "stand": "text_ok"}
    assert "video_wunsch_setzen" in db.sql[1] and "mehr Zahlen" in db.sql[1]
    assert "video_entscheiden" in db.sql[2] and "'seite'" in db.sql[2]


def test_urteil_veraltet_409(db, c):
    db.antworten = [[VZ], [{"e": {"ok": False}}]]
    r = c.post(f"{PW}/v/{KENNUNG}/urteil", json={"urteil": "passt", "mandant": "fin2gether", "von": "felix"}, headers=P)
    assert r.status_code == 409
    assert "video_wunsch_setzen" not in " ".join(db.sql)


def test_urteil_ungueltig_422(db, c):
    r = c.post(f"{PW}/v/{KENNUNG}/urteil", json={"urteil": "vielleicht", "mandant": "fin2gether", "von": "f"}, headers=P)
    assert r.status_code == 422 and db.sql == []


def test_nochmal_versuchen_und_oeffnen(db, c):
    body = {"mandant": "fin2gether", "von": "felix"}
    db.antworten = [[KOPF_OK], [{"id": SID}], GESENDET_NEIN, [{"ok": True}]]
    assert c.post(f"{PW}/{AID}/szene/2/nochmal-versuchen", json=body, headers=P).json() == {"ok": True}
    assert "video_szene_nochmal" in db.sql[3] and "nr = 2" in db.sql[1] and "_video_gesendet" in db.sql[2]
    db.antworten = [[KOPF_OK], [{"id": SID}], GESENDET_NEIN, [{"ok": True}]]
    r = c.post(f"{PW}/{AID}/szene/2/oeffnen", json={**body, "wunsch": "anders"}, headers=P)
    assert r.json() == {"ok": True} and "video_szene_oeffnen" in db.sql[7] and "anders" in db.sql[7]
    db.antworten = [[KOPF_OK], [{"id": SID}], GESENDET_NEIN, [{"ok": False}]]
    assert c.post(f"{PW}/{AID}/szene/2/oeffnen", json={**body, "wunsch": "a"}, headers=P).status_code == 409


@pytest.mark.parametrize("wunsch", ["", "   ", None])
def test_oeffnen_ohne_wunsch_neuer_clip_gleicher_text(db, c, wunsch):
    """Entwurf 08.12.: ohne Wunsch nur ein neuer Clip; die SQL-Funktion nimmt leer/NULL (nullif(btrim(...)))."""
    body = {"mandant": KOPF_OK["mandant"], "von": "seite", **({} if wunsch is None else {"wunsch": wunsch})}
    db.antworten = [[KOPF_OK], [{"id": SID}], GESENDET_NEIN, [{"ok": True}]]
    r = c.post(f"{PW}/{AID}/szene/2/oeffnen", json=body, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "video_szene_oeffnen" in db.sql[3]
    assert db.sql[3].endswith("NULL) AS ok") if wunsch is None else "''" in db.sql[3]


def test_oeffnen_wunsch_zu_lang_422(db, c):
    body = {"mandant": KOPF_OK["mandant"], "von": "seite", "wunsch": "x" * 2001}
    assert c.post(f"{PW}/{AID}/szene/2/oeffnen", json=body, headers=P).status_code == 422 and db.sql == []


# --- Nur Ton neu (Migration 115): eigene Funktion, die das Layout der Szene behaelt ----------------------------------

TON_NEU_SQL = f"SELECT marketing.video_szene_ton_neu('{SID}'::uuid) AS ok"


def test_pult_ton_neu_ruft_die_neue_funktion_nicht_oeffnen(db, c):
    body = {"mandant": KOPF_OK["mandant"], "von": "seite", "wunsch": "anders"}     # ein Wunsch zaehlt hier nicht
    db.antworten = [[KOPF_OK], [{"id": SID}], GESENDET_NEIN, [{"ok": True}]]
    r = c.post(f"{PW}/{AID}/szene/2/ton-neu", json=body, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "an = 'marketing'" in db.sql[0] and "nr = 2" in db.sql[1]
    assert db.sql[2] == f"SELECT marketing._video_gesendet('{AID}'::uuid) AS gesendet"
    assert db.sql[3:] == [TON_NEU_SQL]
    assert not any("video_szene_oeffnen" in s or "anders" in s for s in db.sql)


def test_pult_ton_neu_abgelehnt_409(db, c):
    db.antworten = [[KOPF_OK], [{"id": SID}], GESENDET_NEIN, [{"ok": False}]]
    r = c.post(f"{PW}/{AID}/szene/2/ton-neu", json={"mandant": KOPF_OK["mandant"], "von": "seite"}, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == "Die Szene kann gerade nicht neu gesprochen werden"
    assert db.sql[-1] == TON_NEU_SQL


def test_pult_ton_neu_fremder_mandant_404_ohne_schluessel_401_unbekannte_szene_404(db, c):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{PW}/{AID}/szene/2/ton-neu", json={"mandant": "beispielfirma", "von": "seite"}, headers=P)
    assert r.status_code == 404 and len(db.sql) == 1
    assert c.post(f"{PW}/{AID}/szene/2/ton-neu", json={"mandant": KOPF_OK["mandant"], "von": "seite"}
                  ).status_code == 401 and len(db.sql) == 1
    db.antworten = [[KOPF_OK], []]
    r = c.post(f"{PW}/{AID}/szene/9/ton-neu", json={"mandant": KOPF_OK["mandant"], "von": "seite"}, headers=P)
    assert r.status_code == 404 and not any("video_szene_ton_neu" in s for s in db.sql)
    db.sql.clear()
    assert c.post(f"{PW}/kein-auftrag/szene/2/ton-neu", json={"mandant": KOPF_OK["mandant"], "von": "seite"},
                  headers=P).status_code == 404 and db.sql == []
    assert c.post(f"{PW}/{AID}/szene/2/ton-neu", json={"mandant": KOPF_OK["mandant"]},
                  headers=P).status_code == 422 and db.sql == []


def test_aufgegebene_szene_grund_sichtbar_dann_neuer_wunsch(db, c):
    """C1 an der API: der Arbeiter meldet die Aufgabe, die Szenenseite sieht den Grund, der Wunsch geht an die
    SQL-Funktion (die den Grund loescht; danach fragt der Arbeiter einmal neu)."""
    body = {"mandant": "fin2gether", "von": "felix"}
    db.antworten = [[SZENE_OK], [{"ok": True}]]
    c.post(f"{A}/szene/{SID}/aufgegeben", json={"grund": "Szene 2: Quelle fehlt – bitte Material ergänzen."}, headers=B)
    db.antworten = [[KOPF_OK], [{"szene": {"id": SID, "nr": 2, "stand": "geplant",
                                           "aufgegeben": "Szene 2: Quelle fehlt – bitte Material ergänzen."},
                                 "kennung": None}]]
    r = c.get(f"{PW}/{AID}/szene/2?mandant=fin2gether", headers=P)
    assert r.json()["szene"]["aufgegeben"] == "Szene 2: Quelle fehlt – bitte Material ergänzen."
    db.antworten = [[KOPF_OK], [{"id": SID}], [{"ok": True}]]
    r = c.post(f"{PW}/{AID}/szene/2/wunsch", json={**body, "wunsch": "Nimm die Zahl aus dem Angebot"}, headers=P)
    assert r.json() == {"ok": True}
    assert f"marketing.video_szene_wunsch('{SID}'::uuid, 'Nimm die Zahl aus dem Angebot')" in db.sql[-1]
    db.antworten = [[KOPF_OK], [{"id": SID}], [{"ok": False}]]
    assert c.post(f"{PW}/{AID}/szene/2/wunsch", json={**body, "wunsch": "x"}, headers=P).status_code == 409
    db.antworten = [[KOPF_OK]]
    assert c.post(f"{PW}/{AID}/szene/2/wunsch", json={**body, "wunsch": ""}, headers=P).status_code == 422


def test_gliederung_wunsch_und_neu_bauen(db, c):
    body = {"mandant": "fin2gether", "von": "felix"}
    db.antworten = [[KOPF_OK], [{"ok": True}]]
    assert c.post(f"{PW}/{AID}/gliederung/wunsch", json={**body, "wunsch": "kürzer"}, headers=P).json() == {"ok": True}
    assert f"marketing.video_gliederung_wunsch('{AID}'::uuid, 'kürzer')" in db.sql[1]
    db.antworten = [[KOPF_OK], [{"ok": False}]]
    assert c.post(f"{PW}/{AID}/gliederung/wunsch", json={**body, "wunsch": "x"}, headers=P).status_code == 409
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"ok": True}]]
    assert c.post(f"{PW}/{AID}/video/neu-bauen", json=body, headers=P).json() == {"ok": True}
    assert f"marketing.video_neu_bauen('{AID}'::uuid)" in db.sql[-1]
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"ok": False}]]
    assert c.post(f"{PW}/{AID}/video/neu-bauen", json=body, headers=P).status_code == 409


@pytest.mark.parametrize("pfad, extra", [("szene/2/wunsch", {"wunsch": "w"}), ("gliederung/wunsch", {"wunsch": "w"}),
                                         ("video/neu-bauen", {})])
def test_neue_pult_routen_fremder_mandant_404(db, c, pfad, extra):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{PW}/{AID}/{pfad}", json={"mandant": "vibemind", "von": "f", **extra}, headers=P)
    assert r.status_code == 404 and len(db.sql) == 1
    assert c.post(f"{PW}/{AID}/{pfad}", json={"mandant": "fin2gether", "von": "f", **extra}).status_code == 401


def test_nochmal_fremder_mandant_404(db, c):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{PW}/{AID}/szene/2/nochmal-versuchen", json={"mandant": "vibemind", "von": "f"}, headers=P)
    assert r.status_code == 404 and len(db.sql) == 1


# ─── Hartes Gesetz: nur SQL-Funktionen, nie datenmodifizierende Anweisungen ───


def test_nur_funktionsaufrufe_kein_insert_update_delete(db, c, monkeypatch):
    """Die Lektion aus dem Auftragsbuch: _schreiben verpackt jede Anweisung als Unterabfrage, ein
    WITH ... UPDATE faellt dort in Produktion durch. Hier laufen alle Schreibwege einmal; das aufgezeichnete
    SQL darf INSERT/UPDATE/DELETE nicht enthalten (Funktionsnamen wie video_... zaehlen nicht)."""
    monkeypatch.setattr(video, "stimmen_liste", lambda: [])
    (db.ordner / NAME).write_bytes(MP4)
    (db.ordner / FERTIG["datei"]).write_bytes(MP4)

    def lauf(antworten, f):
        db.antworten = list(antworten)
        f()

    ok = [{"ok": True}]
    lauf([[{"a": {"id": AID}}], [{"w": {}}]], lambda: c.post(f"{A}/naechster", headers=B))
    lauf([[{"w": {"mandant": "m"}}], []], lambda: c.get(f"{A}/arbeit", headers=B))
    lauf([[KOPF_OK], ok], lambda: c.post(f"{A}/{AID}/weiter", headers=B))
    lauf([[KOPF_OK], ok], lambda: c.post(f"{A}/{AID}/frist", headers=B))
    lauf([[KOPF_OK], [{"k": KENNUNG}]], lambda: c.post(f"{A}/{AID}/gliederung", json={"gliederung": gliederung(8)}, headers=B))
    lauf([[SZENE_OK], [{"k": KENNUNG}]], lambda: c.post(f"{A}/szene/{SID}/text", json=TEXT, headers=B))
    lauf([[SZENE_OK], ok], lambda: c.post(f"{A}/szene/{SID}/bild", json={"bildart": "slide", "bild": TEXT["bild"]}, headers=B))
    lauf([[KOPF_OK], [{"s": None}]], lambda: c.post(f"{A}/{AID}/szene-nehmen", headers=B))
    lauf([[SZENE_OK], [{"k": KENNUNG}]], lambda: c.post(f"{A}/szene/{SID}/clip", json=CLIP, headers=B))
    lauf([[SZENE_OK], ok], lambda: c.post(f"{A}/szene/{SID}/fehler", json={"grund": "g"}, headers=B))
    lauf([[KOPF_OK], ok], lambda: c.post(f"{A}/{AID}/hinweis", json={"key": "k", "satz": "s"}, headers=B))
    lauf([[KOPF_OK], [{"n": 1}]], lambda: c.post(f"{A}/{AID}/aufruf", headers=B))
    lauf([[KOPF_OK], ok], lambda: c.post(f"{A}/{AID}/fertig", json=FERTIG, headers=B))
    lauf([[VZ], ok], lambda: c.post(f"{PW}/v/{KENNUNG}/wunsch", json={"wunsch": "w", "mandant": "fin2gether", "von": "f"}, headers=P))
    lauf([[VZ], ok, [{"e": {"ok": True}}]], lambda: c.post(
        f"{PW}/v/{KENNUNG}/urteil", json={"urteil": "passt", "wunsch": "w", "mandant": "fin2gether", "von": "f"}, headers=P))
    nein = [{"gesendet": False}]
    lauf([[KOPF_OK], [{"id": SID}], nein, ok], lambda: c.post(
        f"{PW}/{AID}/szene/1/nochmal-versuchen", json={"mandant": "fin2gether", "von": "f"}, headers=P))
    lauf([[KOPF_OK], [{"id": SID}], nein, ok], lambda: c.post(
        f"{PW}/{AID}/szene/1/oeffnen", json={"mandant": "fin2gether", "von": "f", "wunsch": "w"}, headers=P))
    lauf([[KOPF_OK], [{"w": {}}]], lambda: c.get(f"{PW}/{AID}?mandant=fin2gether", headers=P))
    lauf([[KOPF_OK], [{"szene": {}}]], lambda: c.get(f"{PW}/{AID}/szene/1?mandant=fin2gether", headers=P))
    lauf([[VZ]], lambda: c.get(f"{PW}/v/{KENNUNG}", headers=P))
    lauf([[SZENE_OK], ok], lambda: c.post(f"{A}/szene/{SID}/aufgegeben", json={"grund": "g"}, headers=B))
    lauf([[KOPF_OK], ok], lambda: c.post(f"{A}/{AID}/gliederung-aufgegeben", json={"grund": "g"}, headers=B))
    lauf([[KOPF_OK], ok], lambda: c.post(f"{A}/{AID}/video-gescheitert", json={"grund": "g", "versuch": 0}, headers=B))
    lauf([[KOPF_OK], [{"id": SID}], ok], lambda: c.post(
        f"{PW}/{AID}/szene/1/wunsch", json={"mandant": "fin2gether", "von": "f", "wunsch": "w"}, headers=P))
    lauf([[KOPF_OK], ok], lambda: c.post(
        f"{PW}/{AID}/gliederung/wunsch", json={"mandant": "fin2gether", "von": "f", "wunsch": "w"}, headers=P))
    lauf([[KOPF_OK], nein, ok], lambda: c.post(
        f"{PW}/{AID}/video/neu-bauen", json={"mandant": "fin2gether", "von": "f"}, headers=P))
    lauf([[KOPF_OK], [{"n": 1}]], lambda: c.post(f"{A}/{AID}/selbst", headers=B))
    lauf([[KOPF_OK], [{"id": SID}], ok], lambda: c.post(
        f"{PW}/{AID}/szene/1/wunsch-entwurf", json={"mandant": "fin2gether", "von": "f", "text": "w"}, headers=P))
    lauf([[KOPF_OK], nein, [{"e": {"ok": True, "szenen": 1}}]], lambda: c.post(
        f"{PW}/{AID}/verbessern", json={"mandant": "fin2gether", "von": "f"}, headers=P))
    lauf([[KOPF_OK], nein, ok], lambda: c.post(
        f"{PW}/{AID}/ganz-neu", json={"mandant": "fin2gether", "von": "f", "wunsch": "w"}, headers=P))
    lauf([[KOPF_OK], nein, ok, [{"n": 1}]], lambda: c.post(
        f"{PW}/{AID}/an-sales", json={"mandant": "fin2gether", "von": "f", "fassung": 1}, headers=P))
    lauf([[KOPF_OK], [{"v": {"szenen": []}}]],                               # Vorgemerktes (118)
         lambda: c.get(f"{PW}/{AID}/vorgemerkt", params={"mandant": KOPF_OK["mandant"]}, headers=P))
    lauf([[KOPF_OK], nein, [{"e": {"ok": True, "szenen": 1}}]], lambda: c.post(
        f"{PW}/{AID}/vorgemerkt/anwenden", json={**BODY, "marke": "m"}, headers=P))
    lauf([[KOPF_OK], nein, [{"e": {"ok": True, "szenen": []}}]],
         lambda: werkbank.wuensche_eintragen(AID, KOPF_OK["mandant"], [1], "w", False, None))
    lauf([[KOPF_OK], nein, [{"e": {"ok": True, "szenen": []}}]],
         lambda: werkbank.ton_vormerken(AID, KOPF_OK["mandant"], [1], True))
    lauf([[KOPF_OK], [{"id": SID}], nein, ok], lambda: c.post(
        f"{PW}/{AID}/szene/1/ton-neu", json={"mandant": KOPF_OK["mandant"], "von": "f"}, headers=P))
    monkeypatch.setattr(werkbank, "_stimmen", {"namen": ()})                 # Stimmwahl (Brief 9, 116)
    lauf([], lambda: c.post(f"{A}/stimmen", json={"namen": ["alpha", "beta"]}, headers=B))
    lauf([[{"w": {"auftrag": AID, "mandant": "m"}}], [], [{"auftrag": AID, "wahl": None}]],
         lambda: c.get(f"{A}/arbeit", headers=B))
    lauf([[KOPF_OK], nein, ok], lambda: c.post(
        f"{PW}/{AID}/stimme", json={"mandant": KOPF_OK["mandant"], "von": "f", "name": "alpha"}, headers=P))
    lauf([[KOPF_OK], [{"id": SID}], nein, ok], lambda: c.post(
        f"{PW}/{AID}/szene/1/stimme", json={"mandant": KOPF_OK["mandant"], "von": "f", "name": None}, headers=P))
    assert len(db.sql) > 40
    schreibend = [s for s in db.sql if re.search(r"\b(INSERT|UPDATE|DELETE)\b", s, re.IGNORECASE)]
    assert schreibend == []
    assert not any(re.search(r"\bWITH\b", s) for s in db.sql)
    funktionen = [s for s in db.sql if s.startswith("SELECT marketing.video_") or s.startswith("SELECT auftrag.")]
    assert len(funktionen) >= 19                       # die Schreibwege laufen wirklich ueber Funktionen
    for neu in ("video_selbst_entscheiden(", "video_szene_wunsch_entwurf(", "video_verbessern_gesehen(", "video_ganz_neu(",
                "video_an_sales(", "video_szene_ton_neu(", "video_werk_stimme_setzen(", "video_szene_stimme_setzen(",
                "video_abnahme_merken(", "video_vorgemerkt_anwenden(", "video_wuensche_eintragen(",
                "video_ton_vormerken("):
        assert any(f"SELECT marketing.{neu}" in s for s in funktionen), neu


# --- Uebergaben aus Sales (Plan 04.12.: nur lesen, nur ueber die Funktion des Basis-Schemas) -----------------

UID = "0123abcd-7777-7777-7777-777777777777"


def _uebergabe(**anders):
    z = {"id": UID, "erstellt_am": "2026-12-04T10:00:00+00:00", "alter_s": 600, "thema": "Ein Thema",
         "minuten": "8", "stufen": 3, "szenen": 9, "zielgruppe": "Z", "hook": "H", "kernaussage": "K",
         "abschluss": "A", "fehler": None, "schon_uebergeben": False, "firma_fehlt": False}
    z.update(anders)
    return z


def test_uebergaben_ohne_schluessel_401(db, c):
    assert c.get(f"{PW}/uebergaben", params={"mandant": "beispielfirma"}).status_code == 401
    assert db.sql == []


def test_uebergaben_ruft_nur_die_funktion_auf(db, c, monkeypatch):
    monkeypatch.delenv("MARKETING_UEBERGABE_SCHEMATA", raising=False)
    db.antworten = [[{"da": True}], [_uebergabe(), _uebergabe(id=None, thema=None, firma_fehlt=True)]]
    r = c.get(f"{PW}/uebergaben", params={"mandant": "beispielfirma"}, headers=P)
    assert r.status_code == 200, r.text
    d = r.json()
    assert [u["id"] for u in d["uebergaben"]] == [UID]
    assert d["ohne_firma"] == 1 and d["nicht_eingerichtet"] == 0
    assert len(db.sql) == 2
    assert "to_regprocedure" in db.sql[0] and '"sales".video_uebergaben_fuer_marketing(text)' in db.sql[0]
    assert db.sql[1].startswith('SELECT * FROM "sales".video_uebergaben_fuer_marketing(')
    assert "'beispielfirma'" in db.sql[1]
    for sql in db.sql:   # nie die Tabelle selbst, nie schreiben
        assert "video_uebergabe " not in sql and "video_uebergabe\n" not in sql
        assert not re.search(r"\b(insert|update|delete)\b", sql, re.I)


def test_uebergaben_nicht_eingerichtet(db, c, monkeypatch):
    monkeypatch.delenv("MARKETING_UEBERGABE_SCHEMATA", raising=False)
    db.antworten = [[{"da": False}]]
    d = c.get(f"{PW}/uebergaben", params={"mandant": "beispielfirma"}, headers=P).json()
    assert d == {"uebergaben": [], "ohne_firma": 0, "nicht_eingerichtet": 1}
    assert len(db.sql) == 1


def test_uebergaben_mehrere_schemata_und_ungueltige_namen(db, c, monkeypatch):
    monkeypatch.setenv("MARKETING_UEBERGABE_SCHEMATA", "sales, laden_zwei ,Boese;drop,")
    db.antworten = [[{"da": True}], [_uebergabe()], [{"da": False}]]
    d = c.get(f"{PW}/uebergaben", params={"mandant": "beispielfirma"}, headers=P).json()
    assert len(d["uebergaben"]) == 1 and d["nicht_eingerichtet"] == 1
    assert '"laden_zwei"' in db.sql[2]
    assert not any("Boese" in s or "drop" in s for s in db.sql)


def test_uebergaben_db_fehler_503(db, c, monkeypatch):
    monkeypatch.delenv("MARKETING_UEBERGABE_SCHEMATA", raising=False)
    db.fehler = [RuntimeError("weg")]
    assert c.get(f"{PW}/uebergaben", params={"mandant": "beispielfirma"}, headers=P).status_code == 503


def test_uebergaben_route_schlaegt_nicht_auf_werk_durch(db, c, monkeypatch):
    # /uebergaben muss vor /{aid} stehen, sonst waere es ein 404 fuer eine unbekannte Auftrags-ID
    monkeypatch.delenv("MARKETING_UEBERGABE_SCHEMATA", raising=False)
    db.antworten = [[{"da": False}]]
    r = c.get(f"{PW}/uebergaben", params={"mandant": "beispielfirma"}, headers=P)
    assert r.status_code == 200 and "nicht_eingerichtet" in r.json()


def test_uebergaben_keine_schreibroute():
    for r in server.app.routes:
        if "uebergab" in getattr(r, "path", ""):
            assert getattr(r, "methods", set()) <= {"GET", "HEAD"}, r.path


# --- Eigener Text (Migration 106), Kennungen und Vorschau fuer die Oberflaeche ----------------------------------


def test_pult_text_selbst_ruft_die_funktion(db, c):
    db.antworten = [[KOPF_OK], [{"id": SID}], GESENDET_NEIN, [{"ok": True}]]
    r = c.post(f"{PW}/{AID}/szene/1/text", headers=P,
               json={"mandant": KOPF_OK["mandant"], "von": "seite", "text": " Neuer Wortlaut. ", "fassung": 3})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "an = 'marketing'" in db.sql[0] and "nr = 1" in db.sql[1]
    assert db.sql[-1].startswith("SELECT marketing.video_szene_text_selbst(")
    assert f"'{SID}'::uuid" in db.sql[-1] and "'Neuer Wortlaut.'" in db.sql[-1] and ", 3)" in db.sql[-1]


def test_pult_text_selbst_abgelehnt_409(db, c):
    db.antworten = [[KOPF_OK], [{"id": SID}], GESENDET_NEIN, [{"ok": False}]]
    r = c.post(f"{PW}/{AID}/szene/1/text", headers=P,
               json={"mandant": KOPF_OK["mandant"], "von": "seite", "text": "x", "fassung": 3})
    assert r.status_code == 409 and r.json()["detail"] == "Der Text kann gerade nicht geändert werden"


@pytest.mark.parametrize("koerper", [{"text": "", "fassung": 1}, {"text": "x" * 4001, "fassung": 1},
                                     {"text": "x", "fassung": "1"}, {"text": "x"}, {"text": 5, "fassung": 1},
                                     {"text": "x", "fassung": True}, {"text": "x", "fassung": -1}])
def test_pult_text_selbst_eingaben_422(db, c, koerper):
    r = c.post(f"{PW}/{AID}/szene/1/text", headers=P, json={"mandant": KOPF_OK["mandant"], "von": "seite", **koerper})
    assert r.status_code == 422 and not db.sql      # vor jedem Datenbankzugriff abgelehnt


def test_pult_text_selbst_fremde_firma_404_und_ohne_schluessel_401(db, c):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{PW}/{AID}/szene/1/text", headers=P,
               json={"mandant": "beispielfirma", "von": "seite", "text": "x", "fassung": 3})
    assert r.status_code == 404 and len(db.sql) == 1
    r = c.post(f"{PW}/{AID}/szene/1/text",
               json={"mandant": KOPF_OK["mandant"], "von": "seite", "text": "x", "fassung": 3})
    assert r.status_code == 401 and len(db.sql) == 1
    assert c.post(f"{PW}/kaputt/szene/1/text", headers=P,
                  json={"mandant": KOPF_OK["mandant"], "von": "seite", "text": "x", "fassung": 3}).status_code == 404
    assert len(db.sql) == 1


def test_pult_werk_liefert_kennungen(db, c):
    db.antworten = [[KOPF_OK], [{"w": {"auftrag": AID, "szenen": []}, "gliederung_kennung": None,
                                 "kennungen": {"1": KENNUNG}}]]
    r = c.get(f"{PW}/{AID}", params={"mandant": KOPF_OK["mandant"]}, headers=P)
    assert r.status_code == 200 and r.json()["kennungen"] == {"1": KENNUNG}
    sql = db.sql[1]
    assert "jsonb_object_agg(" in sql and "DISTINCT ON (s.nr)" in sql and "ORDER BY s.nr, v.angelegt DESC" in sql
    assert "'{}'::jsonb" in sql and "AS kennungen" in sql and sql.count("'wartend', 'offen'") == 2
    db.antworten = [[KOPF_OK], [{"w": {"auftrag": AID}, "gliederung_kennung": None, "kennungen": None}]]
    assert c.get(f"{PW}/{AID}", params={"mandant": KOPF_OK["mandant"]}, headers=P).json()["kennungen"] == {}


def test_pult_liste_liefert_vorschau_und_gliederung(db, c):
    db.antworten = [[{"id": AID, "stand": "werkbank", "vorschau_clip": NAME, "gliederung_stand": "text_ok"}]]
    r = c.get(PW, params={"mandant": KOPF_OK["mandant"], "limit": 5}, headers=P)
    assert r.status_code == 200
    assert r.json()["werke"][0]["vorschau_clip"] == NAME and r.json()["werke"][0]["gliederung_stand"] == "text_ok"
    sql = db.sql[0]
    assert sql.lstrip().upper().startswith("SELECT") and len(db.sql) == 1
    assert "AS vorschau_clip" in sql and "AS gliederung_stand" in sql
    assert "s.stand IN ('clip_wartet', 'fertig')" in sql and "s.clip_datei IS NOT NULL" in sql
    assert "ORDER BY s.nr LIMIT 1) AS vorschau_clip" in sql
    assert "an = 'marketing'" in sql and "art = 'video'" in sql and "LIMIT 5" in sql
    assert not re.search(r"\b(INSERT|UPDATE|DELETE)\b", sql, re.IGNORECASE)


@pytest.mark.parametrize("wunsch", ["", "   "])
def test_wunsch_leer_loescht_den_gespeicherten(db, c, wunsch):
    db.antworten = [[VZ], [{"ok": True}]]
    body = {"wunsch": wunsch, "mandant": KOPF_OK["mandant"], "von": "seite"}
    r = c.post(f"{PW}/v/{KENNUNG}/wunsch", json=body, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert db.sql[1] == f"SELECT marketing.video_wunsch_setzen('{KENNUNG}', '') AS ok"


def test_wunsch_zu_lang_oder_kein_text_422(db, c):
    for wunsch in ["x" * 2001, 5, None]:
        body = {"wunsch": wunsch, "mandant": KOPF_OK["mandant"], "von": "seite"}
        assert c.post(f"{PW}/v/{KENNUNG}/wunsch", json=body, headers=P).status_code == 422
    assert db.sql == []


def test_wunsch_ohne_schluessel_abgelehnt_wie_vorher(db, c):
    """Nur ein mitgeschicktes leeres Feld loescht; fehlt der Schluessel wunsch, bleibt es bei 422."""
    body = {"mandant": KOPF_OK["mandant"], "von": "seite"}
    assert c.post(f"{PW}/v/{KENNUNG}/wunsch", json=body, headers=P).status_code == 422
    assert db.sql == []


# --- Selbstlauf (Migration 112): Arbeiter-Route selbst, Pult-Routen, Sperre nach dem Senden -----------------------

BODY = {"mandant": KOPF_OK["mandant"], "von": "seite"}


def test_selbst_ruft_die_funktion(db, c):
    db.antworten = [[KOPF_OK], [{"n": 2}]]
    r = c.post(f"{A}/{AID}/selbst", headers=B)
    assert r.status_code == 200 and r.json() == {"entschieden": 2}
    assert "an = 'marketing'" in db.sql[0] and "art = 'video'" in db.sql[0]
    assert db.sql[1] == f"SELECT marketing.video_selbst_entscheiden('{AID}'::uuid) AS n"


def test_selbst_nur_fuer_marketing_video(db, c):
    db.antworten = [[]]
    r = c.post(f"{A}/{AID}/selbst", headers=B)
    assert r.status_code == 404
    assert len(db.sql) == 1 and "an = 'marketing'" in db.sql[0] and "art = 'video'" in db.sql[0]
    assert "SELECT marketing.video_" not in db.sql[0]      # der Kopf liest video_werke nur fuer form (119)
    assert c.post(f"{A}/kaputt/selbst", headers=B).status_code == 404 and len(db.sql) == 1


def test_selbst_ohne_schluessel_401(db, c):
    assert c.post(f"{A}/{AID}/selbst").status_code == 401
    assert c.post(f"{A}/{AID}/selbst", headers={"X-Bild-Key": "falsch"}).status_code == 401
    assert c.post(f"{A}/{AID}/selbst", headers=P).status_code == 401
    assert db.sql == []


def test_wunsch_entwurf_speichert_und_leert(db, c):
    pfad = f"{PW}/{AID}/szene/2/wunsch-entwurf"
    db.antworten = [[KOPF_OK], [{"id": SID}], [{"ok": True}]]
    r = c.post(pfad, json={**BODY, "text": " Mehr Zahlen "}, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "an = 'marketing'" in db.sql[0] and "nr = 2" in db.sql[1]
    assert db.sql[2] == f"SELECT marketing.video_szene_wunsch_entwurf('{SID}'::uuid, 'Mehr Zahlen') AS ok"
    db.antworten = [[KOPF_OK], [{"id": SID}], [{"ok": True}]]
    r = c.post(pfad, json={**BODY, "text": ""}, headers=P)              # leer leert den Entwurf
    assert r.status_code == 200
    assert db.sql[-1] == f"SELECT marketing.video_szene_wunsch_entwurf('{SID}'::uuid, '') AS ok"
    db.antworten = [[KOPF_OK], [{"id": SID}], [{"ok": False}]]
    r = c.post(pfad, json={**BODY, "text": "x"}, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == "Der Wunsch kann gerade nicht gespeichert werden"


def test_wunsch_entwurf_2001_zeichen_422_vor_db(db, c):
    pfad = f"{PW}/{AID}/szene/2/wunsch-entwurf"
    for koerper in ({"text": "x" * 2001}, {"text": None}, {"text": 5}, {}):
        assert c.post(pfad, json={**BODY, **koerper}, headers=P).status_code == 422
    assert c.post(pfad, json={"mandant": KOPF_OK["mandant"], "text": "x"}, headers=P).status_code == 422  # ohne von
    assert db.sql == []
    db.antworten = [[KOPF_OK], [{"id": SID}], [{"ok": True}]]
    assert c.post(pfad, json={**BODY, "text": "x" * 2000}, headers=P).status_code == 200


def test_verbessern_liefert_szenenzahl(db, c):
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"e": {"ok": True, "szenen": 3}}]]
    r = c.post(f"{PW}/{AID}/verbessern", json=BODY, headers=P)
    assert r.status_code == 200 and r.json() == {"szenen": 3}
    assert db.sql[1] == f"SELECT marketing._video_gesendet('{AID}'::uuid) AS gesendet"
    # ohne erwartet zaehlt {}: nur, wenn kein Wunsch gespeichert ist
    assert db.sql[2] == f"SELECT marketing.video_verbessern_gesehen('{AID}'::uuid, '{{}}'::jsonb) AS e"


@pytest.mark.parametrize("antwort, status, satz", [
    ({"ok": False, "grund": "geaendert", "szenen": [{"nr": 2, "wunsch": "x"}, {"nr": 4, "wunsch": None}]}, 409,
     werkbank.ANDERER_WUNSCH_SATZ.format(nr=2)),
    ({"ok": False, "grund": "belegt", "szenen": []}, 409,
     "Gerade wird an diesem Video gearbeitet. Bitte versuch es gleich noch einmal."),
    ({"ok": False, "grund": "zu", "szenen": []}, 409, werkbank.BEENDET_SATZ),
    ({"ok": False}, 503, None), (None, 503, None)], ids=["geaendert", "belegt", "zu", "ohne_grund", "leer"])
def test_verbessern_abgelehnt_nennt_den_grund(db, c, antwort, status, satz):
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"e": antwort}]]
    r = c.post(f"{PW}/{AID}/verbessern", json={**BODY, "erwartet": {"1": "a"}}, headers=P)
    assert r.status_code == status and (satz is None or r.json()["detail"] == satz)


def test_verbessern_reicht_erwartet_an_die_datenbank(db, c):
    """erwartet: Wunsch je Szene, der gespeichert sein muss. Verglichen wird in der Datenbank, unter ihrer Sperre."""
    erwartet = {"1": " A\r\nB\n", "2": ""}
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"e": {"ok": True, "szenen": 1}}]]
    r = c.post(f"{PW}/{AID}/verbessern", json={**BODY, "erwartet": erwartet}, headers=P)
    assert r.status_code == 200 and r.json() == {"szenen": 1} and len(db.sql) == 3
    text = _db._sql_literal(json.dumps(erwartet))                  # Zeilenenden bleiben im JSON als \\r\\n stehen
    assert db.sql[2] == f"SELECT marketing.video_verbessern_gesehen('{AID}'::uuid, {text}::jsonb) AS e"


@pytest.mark.parametrize("erwartet", [[], "x", {"0": "a"}, {"x": "a"}, {"1": 5}, {"1": None}, {"1": "x" * 2001},
                                      {"1": "a\x00b"}, {"1" * 12: "a"}])
def test_verbessern_erwartet_falsche_form_422(db, c, erwartet):
    r = c.post(f"{PW}/{AID}/verbessern", json={**BODY, "erwartet": erwartet}, headers=P)
    assert r.status_code == 422 and db.sql == []


def test_ganz_neu_braucht_wunsch_422(db, c):
    pfad = f"{PW}/{AID}/ganz-neu"
    for koerper in ({"wunsch": ""}, {"wunsch": "   "}, {}, {"wunsch": "x" * 2001}, {"wunsch": 5}):
        assert c.post(pfad, json={**BODY, **koerper}, headers=P).status_code == 422
    assert db.sql == []
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"ok": True}]]
    r = c.post(pfad, json={**BODY, "wunsch": " Alles kürzer "}, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert db.sql[-1] == f"SELECT marketing.video_ganz_neu('{AID}'::uuid, 'Alles kürzer') AS ok"
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"ok": False}]]
    r = c.post(pfad, json={**BODY, "wunsch": "w"}, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == "Das Video kann gerade nicht neu begonnen werden"


def test_an_sales_ruft_mit_fassung(db, c):
    pfad = f"{PW}/{AID}/an-sales"
    for koerper in ({"fassung": 0}, {"fassung": "2"}, {"fassung": True}, {"fassung": 1.5}, {}):
        assert c.post(pfad, json={**BODY, **koerper}, headers=P).status_code == 422
    assert db.sql == []
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"ok": True}]]
    r = c.post(pfad, json={**BODY, "fassung": 2}, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert db.sql[2] == f"SELECT marketing.video_an_sales('{AID}'::uuid, 2) AS ok"


def test_an_sales_alte_fassung_409(db, c):
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"ok": False}]]
    r = c.post(f"{PW}/{AID}/an-sales", json={**BODY, "fassung": 1}, headers=P)
    assert r.status_code == 409
    assert r.json()["detail"] == "Das Rohvideo ist nicht mehr aktuell. Bitte die Seite neu laden."


def test_an_sales_merkt_die_abnahme(db, c):
    """118: erst wenn das Video an Sales gegangen ist, und in einer eigenen Anweisung; bei Ablehnung gar nicht."""
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"ok": True}], [{"n": 9}]]
    assert c.post(f"{PW}/{AID}/an-sales", json={**BODY, "fassung": 2}, headers=P).json() == {"ok": True}
    assert db.sql[2:] == [f"SELECT marketing.video_an_sales('{AID}'::uuid, 2) AS ok",
                          f"SELECT marketing.video_abnahme_merken('{AID}'::uuid) AS n"]
    for antworten in ([[KOPF_OK], GESENDET_NEIN, [{"ok": False}]], [[KOPF_OK], [{"gesendet": True}]]):
        db.sql.clear()
        db.antworten = antworten
        assert c.post(f"{PW}/{AID}/an-sales", json={**BODY, "fassung": 2}, headers=P).status_code == 409
        assert not any("video_abnahme_merken" in s for s in db.sql)


def test_an_sales_gelingt_auch_ohne_118(db, c, caplog):
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"ok": True}]]
    db.fehler = [None, None, None, RuntimeError("psql failed: ERROR:  function geheim does not exist")]
    r = c.post(f"{PW}/{AID}/an-sales", json={**BODY, "fassung": 2}, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True} and "video_abnahme_merken" in db.sql[-1]
    zeilen = [e.getMessage() for e in caplog.records if e.name == werkbank.__name__]
    assert zeilen == ["Abnahme nicht gemerkt (RuntimeError)"] and "geheim" not in caplog.text


@pytest.mark.parametrize("pfad, extra", [("szene/2/wunsch-entwurf", {"text": "w"}), ("verbessern", {}),
                                         ("ganz-neu", {"wunsch": "w"}), ("an-sales", {"fassung": 1})])
def test_selbstlauf_routen_fremde_firma_404_ohne_schluessel_401(db, c, pfad, extra):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{PW}/{AID}/{pfad}", json={"mandant": "beispielfirma", "von": "seite", **extra}, headers=P)
    assert r.status_code == 404 and len(db.sql) == 1
    assert c.post(f"{PW}/{AID}/{pfad}", json={**BODY, **extra}).status_code == 401 and len(db.sql) == 1


@pytest.mark.parametrize("pfad, extra, szene", [
    ("szene/2/oeffnen", {"wunsch": "w"}, True), ("szene/2/text", {"text": "t", "fassung": 1}, True),
    ("szene/2/nochmal-versuchen", {}, True), ("szene/2/ton-neu", {}, True), ("video/neu-bauen", {}, False),
    ("verbessern", {}, False),
    ("ganz-neu", {"wunsch": "w"}, False), ("an-sales", {"fassung": 1}, False),
    ("stimme", {"name": None}, False), ("szene/2/stimme", {"name": None}, True)])
def test_gesendet_sperrt_alle_aenderungen(db, c, pfad, extra, szene):
    db.antworten = [[KOPF_OK]] + ([[{"id": SID}]] if szene else []) + [[{"gesendet": True}]]
    r = c.post(f"{PW}/{AID}/{pfad}", json={**BODY, **extra}, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == werkbank.GESENDET_SATZ
    assert r.json()["detail"] == ("Schon gesendet. Dieses Video lässt sich nicht mehr ändern; "
                                  "eine neue Fassung wäre ein neuer Auftrag.")
    assert db.sql[-1] == f"SELECT marketing._video_gesendet('{AID}'::uuid) AS gesendet"
    assert not any(s.startswith("SELECT marketing.video_") for s in db.sql)   # keine Schreibfunktion


def test_pult_werk_liefert_gesendet_und_kein_kanal(db, c):
    satz = "Kein Kanal hat das Video genommen: LinkedIn lehnt Videos über 10 Minuten ab."
    kopf = {**KOPF_OK, "stand": "werkbank", "kein_kanal": satz, "kein_kanal_fassung": 2}
    db.antworten = [[kopf], [{"w": {"auftrag": AID, "video_fassung": 2, "gesendet": False}}]]
    r = c.get(f"{PW}/{AID}", params={"mandant": KOPF_OK["mandant"]}, headers=P)
    assert r.status_code == 200 and r.json()["kein_kanal"] == satz and r.json()["gesendet"] is False
    assert "ergebnis->'kein_kanal' AS kein_kanal" in db.sql[0]
    assert "ergebnis->'kein_kanal_fassung' AS kein_kanal_fassung" in db.sql[0]
    # alte Fassung: der Satz gilt nicht mehr
    db.antworten = [[{**kopf, "kein_kanal_fassung": 1}], [{"w": {"auftrag": AID, "video_fassung": 2}}]]
    r = c.get(f"{PW}/{AID}", params={"mandant": KOPF_OK["mandant"]}, headers=P)
    assert r.json()["kein_kanal"] is None and r.json()["gesendet"] is False
    # ohne Vermerk, schon gesendet
    db.antworten = [[KOPF_OK], [{"w": {"auftrag": AID, "video_fassung": 2, "gesendet": True}}]]
    r = c.get(f"{PW}/{AID}", params={"mandant": KOPF_OK["mandant"]}, headers=P)
    assert r.json()["kein_kanal"] is None and r.json()["gesendet"] is True
    # Fassung als Wahrheitswert oder Text zaehlt nicht
    for falsch in (True, "2"):
        db.antworten = [[{**kopf, "kein_kanal_fassung": falsch}], [{"w": {"auftrag": AID, "video_fassung": 2}}]]
        assert c.get(f"{PW}/{AID}", params={"mandant": KOPF_OK["mandant"]}, headers=P).json()["kein_kanal"] is None


def test_daten_selbstlauf_ruft_die_pult_routen(monkeypatch):
    from spaces.marketing.api.oberflaeche import daten
    monkeypatch.delenv("MARKETING_PULT_KEY", raising=False)
    gesehen = []

    def falsch(name, antwort):
        def f(**werte):
            gesehen.append((name, werte))
            return antwort
        return f
    monkeypatch.setattr(werkbank, "pult_wunsch_entwurf", falsch("pult_wunsch_entwurf", {"ok": True}))
    monkeypatch.setattr(werkbank, "pult_verbessern", falsch("pult_verbessern", {"szenen": 2}))
    monkeypatch.setattr(werkbank, "pult_ganz_neu", falsch("pult_ganz_neu", {"ok": True}))
    monkeypatch.setattr(werkbank, "pult_an_sales", falsch("pult_an_sales", {"ok": True}))
    assert daten.werk_wunsch_entwurf("alpha", AID, 3, "Mehr Zahlen") == {"ok": True}
    assert daten.werk_verbessern("alpha", AID) == {"szenen": 2}
    assert daten.werk_verbessern("alpha", AID, {3: "heller", 4: ""}) == {"szenen": 2}
    assert daten.werk_ganz_neu("alpha", AID, "Alles neu") == {"ok": True}
    assert daten.werk_an_sales("alpha", AID, 4) == {"ok": True}
    von = "marketing-oberflaeche"
    assert gesehen == [
        ("pult_wunsch_entwurf", {"aid": AID, "nr": 3, "x_pult_key": "",
                                 "payload": {"mandant": "alpha", "von": von, "text": "Mehr Zahlen"}}),
        ("pult_verbessern", {"aid": AID, "payload": {"mandant": "alpha", "von": von}, "x_pult_key": ""}),
        ("pult_verbessern", {"aid": AID, "x_pult_key": "", "payload": {
            "mandant": "alpha", "von": von, "erwartet": {"3": "heller", "4": ""}}}),
        ("pult_ganz_neu", {"aid": AID, "payload": {"mandant": "alpha", "von": von, "wunsch": "Alles neu"},
                           "x_pult_key": ""}),
        ("pult_an_sales", {"aid": AID, "payload": {"mandant": "alpha", "von": von, "fassung": 4}, "x_pult_key": ""})]


def test_daten_selbstlauf_gesendet_wird_abgelehnt(monkeypatch):
    from fastapi import HTTPException

    from spaces.marketing.api.oberflaeche import daten

    def gesendet(**werte):
        raise HTTPException(409, werkbank.GESENDET_SATZ)
    monkeypatch.setattr(werkbank, "pult_verbessern", gesendet)
    with pytest.raises(daten.DatenFehler) as f:
        daten.werk_verbessern("alpha", AID)
    assert f.value.art == "abgelehnt" and f.value.grund == werkbank.GESENDET_SATZ


# --- Aussprache je Firma (Brief 6, Weg W2): Datei je Firma in der Firmen-Ablage, Schreiben nur ueber die Pult-Route ---

KOPF_A = {"mandant": "firma-a", "stand": "werkbank", "werkbank": None}
AUS = {"mandant": "firma-a", "von": "seite"}


@pytest.fixture
def ablage(monkeypatch, tmp_path):
    wurzel = tmp_path / "firmen"
    wurzel.mkdir()
    monkeypatch.setenv("MARKETING_FIRMEN_ABLAGE", str(wurzel))
    monkeypatch.delenv("MARKETING_MEDIEN_ORDNER", raising=False)
    return wurzel


def _aus_datei(ablage, mandant="firma-a"):
    return ablage / werkbank.AUSSPRACHE_ORDNER / f"aussprache-{mandant}.json"


def _aus_lesen(ablage, mandant="firma-a"):
    import json
    return json.loads(_aus_datei(ablage, mandant).read_text(encoding="utf-8"))


def _setzen(db, c, wort, sprechen, kopf=KOPF_A, body=AUS):
    db.antworten = [[kopf]]
    return c.post(f"{PW}/{AID}/aussprache", json={**body, "wort": wort, "sprechen": sprechen}, headers=P)


def test_aussprache_setzen_ueberschreiben_entfernen(db, c, ablage):
    r = _setzen(db, c, " Abc ", " a-be-ze ")
    assert r.status_code == 200 and r.json() == {"ok": True, "eintraege": 1}
    assert _aus_lesen(ablage) == {"Abc": "a-be-ze"}
    assert "an = 'marketing'" in db.sql[0] and "art = 'video'" in db.sql[0]
    assert _setzen(db, c, "Abc", "neu").status_code == 200 and _aus_lesen(ablage) == {"Abc": "neu"}
    assert _setzen(db, c, "Xyz", "iks").json()["eintraege"] == 2
    db.antworten = [[KOPF_A]]
    r = c.post(f"{PW}/{AID}/aussprache/entfernen", json={**AUS, "wort": "Abc"}, headers=P)
    assert r.status_code == 200 and _aus_lesen(ablage) == {"Xyz": "iks"}
    db.antworten = [[KOPF_A]]
    r = c.post(f"{PW}/{AID}/aussprache/entfernen", json={**AUS, "wort": "Abc"}, headers=P)
    assert r.status_code == 409 and _aus_lesen(ablage) == {"Xyz": "iks"}
    schreibend = [s for s in db.sql if re.search(r"\b(INSERT|UPDATE|DELETE|WITH)\b", s, re.IGNORECASE)]
    assert schreibend == [] and not any(s.startswith("SELECT marketing.") for s in db.sql)   # keine DB, keine Migration
    assert sorted(p.name for p in _aus_datei(ablage).parent.iterdir()) == ["aussprache-firma-a.json"]  # nichts Halbes


def test_aussprache_firma_a_nie_bei_firma_b(db, c, ablage):
    """Pflichttest der Koordination: was Firma A eintraegt, liest Firma B nie (Datei, /arbeit und Pult-Werk)."""
    assert _setzen(db, c, "Abc", "a-be-ze").status_code == 200
    assert werkbank.aussprache_lesen("firma-a") == {"Abc": "a-be-ze"}
    assert werkbank.aussprache_lesen("firma-b") == {}
    db.antworten = [[{"w": {"auftrag": AID, "mandant": "firma-a"}}, {"w": {"auftrag": VID2, "mandant": "firma-b"}}],
                    [], []]
    werke = c.get(f"{A}/arbeit", headers=B).json()["werke"]
    assert [(w["mandant"], w["aussprache"]) for w in werke] == [("firma-a", {"Abc": "a-be-ze"}), ("firma-b", {})]
    db.antworten = [[{**KOPF_A, "mandant": "firma-b"}], [{"w": {"auftrag": AID}}]]
    r = c.get(f"{PW}/{AID}", params={"mandant": "firma-b"}, headers=P)
    assert r.json()["aussprache"] == {"eintraege": {}, "eingerichtet": True}
    db.antworten = [[KOPF_A], [{"w": {"auftrag": AID}}]]
    r = c.get(f"{PW}/{AID}", params={"mandant": "firma-a"}, headers=P)
    assert r.json()["aussprache"] == {"eintraege": {"Abc": "a-be-ze"}, "eingerichtet": True}


def test_aussprache_mandant_kommt_aus_dem_auftrag(db, c, ablage):
    """Ein fremder Mandant im Rumpf ist 404 (wie die anderen Pult-Wege); geschrieben wird fuer den des Auftrags."""
    r = _setzen(db, c, "Abc", "x", body={**AUS, "mandant": "firma-b"})
    assert r.status_code == 404 and not (ablage / werkbank.AUSSPRACHE_ORDNER).exists()
    assert c.post(f"{PW}/{AID}/aussprache", json={**AUS, "wort": "Abc", "sprechen": "x"}).status_code == 401
    assert c.post(f"{PW}/kein-auftrag/aussprache", json={**AUS, "wort": "Abc", "sprechen": "x"},
                  headers=P).status_code == 404
    assert c.post(f"{PW}/{AID}/aussprache", json={"mandant": "firma-a", "wort": "Abc", "sprechen": "x"},
                  headers=P).status_code == 422                                   # ohne von
    assert not (ablage / werkbank.AUSSPRACHE_ORDNER).exists()


@pytest.mark.parametrize("mandant", ["../x", "a/b", "a\\b", "Firma-A", "-a", "", "x" * 65, "a.b"])
def test_aussprache_ungueltiger_mandant_abgelehnt_ohne_datei(db, c, ablage, mandant):
    r = _setzen(db, c, "Abc", "x", kopf={**KOPF_A, "mandant": mandant}, body={**AUS, "mandant": mandant})
    assert r.status_code in (404, 422), r.status_code
    assert list(ablage.rglob("*")) == [] and not list(ablage.parent.glob("aussprache*"))
    assert werkbank.aussprache_datei(mandant) is None and werkbank.aussprache_lesen(mandant) == {}


@pytest.mark.parametrize("wort, sprechen", [
    ("", "x"), ("Abc", ""), ("  ", "x"), ("x" * 61, "y"), ("Abc", "y" * 81), ("zwei\nzeilen", "x"),
    ("Abc", "a\rb"), ("Abc", "steuer\x07"), (5, "x"), ("Abc", None)])
def test_aussprache_grenzen_klare_ablehnung(db, c, ablage, wort, sprechen):
    r = _setzen(db, c, wort, sprechen)
    assert r.status_code == 422 and r.json()["detail"]
    assert not (ablage / werkbank.AUSSPRACHE_ORDNER).exists()


def test_aussprache_hoechstens_200_eintraege(db, c, ablage):
    import json
    datei = _aus_datei(ablage)
    datei.parent.mkdir()
    voll = {f"w{i}": "x" for i in range(200)}
    datei.write_text(json.dumps(voll), encoding="utf-8")
    r = _setzen(db, c, "Neu", "x")
    assert r.status_code == 422 and "200" in r.json()["detail"] and _aus_lesen(ablage) == voll
    assert _setzen(db, c, "w7", "anders").status_code == 200 and _aus_lesen(ablage)["w7"] == "anders"   # ueberschreiben


def test_aussprache_schreiben_atomar(db, c, ablage, monkeypatch):
    assert _setzen(db, c, "Abc", "a-be-ze").status_code == 200
    alt = _aus_datei(ablage).read_bytes()

    def kaputt(*a, **k):
        raise OSError("Platte voll")
    with monkeypatch.context() as m:
        m.setattr(werkbank.os, "replace", kaputt)
        r = _setzen(db, c, "Xyz", "iks")
    assert r.status_code == 503 and "Platte" not in r.text
    assert _aus_datei(ablage).read_bytes() == alt                                # die alte Datei bleibt ganz
    assert [p.name for p in _aus_datei(ablage).parent.iterdir()] == ["aussprache-firma-a.json"]


def test_aussprache_kaputte_datei_wird_nicht_ueberschrieben(db, c, ablage):
    datei = _aus_datei(ablage)
    datei.parent.mkdir()
    datei.write_text("{kaputt", encoding="utf-8")
    assert _setzen(db, c, "Abc", "x").status_code == 503 and datei.read_text(encoding="utf-8") == "{kaputt"
    assert werkbank.aussprache_lesen("firma-a") == {}                            # Lesen faellt still auf leer


def test_aussprache_ohne_ablage(db, c, monkeypatch):
    monkeypatch.delenv("MARKETING_FIRMEN_ABLAGE", raising=False)
    assert _setzen(db, c, "Abc", "x").status_code == 503
    assert werkbank.aussprache_lesen("firma-a") == {}
    db.antworten = [[KOPF_A], [{"w": {"auftrag": AID}}]]
    r = c.get(f"{PW}/{AID}", params={"mandant": "firma-a"}, headers=P)
    assert r.json()["aussprache"] == {"eintraege": {}, "eingerichtet": False}


def test_aussprache_ordner_ist_keine_firma():
    """Der Ordner der Listen kann nie ein Firmenordner der Medienablage sein (die verlangen einen Buchstaben vorn)."""
    assert not medienablage.firma_ok(werkbank.AUSSPRACHE_ORDNER)


# --- Stimmwahl je Auftrag und je Szene (Brief 9, Migration 116) ------------------------------------------------------
# Der Arbeiter meldet die SCHLUESSELNAMEN der Stimmen, die der Sprech-Rechner kennt (nie IDs); die API haelt sie im
# Speicher (nach einem Neustart leer, bis der Arbeiter wieder meldet). Gesetzt wird nur ueber die Pult-Routen.
# ID_ATTRAPPE ist frei erfunden und sieht nur aus wie eine ID; sie darf in keiner Antwort und keinem Log auftauchen.

ID_ATTRAPPE = "AbCdEfGhIjKlMnOpQrSt"


@pytest.fixture
def stimmen(monkeypatch):
    """Frische Liste im Speicher je Test (sonst wuerde sie zwischen Tests stehen bleiben)."""
    monkeypatch.setattr(werkbank, "_stimmen", {"namen": ()})
    return werkbank


def _melden(c, namen, headers=B):
    return c.post(f"{A}/stimmen", json={"namen": namen}, headers=headers)


def test_stimmen_melden_nur_mit_bild_schluessel_ohne_db(db, c, stimmen):
    assert _melden(c, ["alpha"], headers={}).status_code == 401
    assert _melden(c, ["alpha"], headers={"X-Bild-Key": "falsch"}).status_code == 401
    assert werkbank.stimmen_namen() == ()
    r = _melden(c, ["beta", "alpha", "alpha"])
    assert r.status_code == 200 and r.json() == {"ok": True, "namen": 2}
    assert werkbank.stimmen_namen() == ("alpha", "beta") and db.sql == []


def test_stimmen_melden_prueft_muster_und_nimmt_hoechstens_20(db, c, stimmen, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    namen = [f"s{i:02d}" for i in range(25)] + ["Gross", "-a", "a b", "a" * 33, "", 7, None, ID_ATTRAPPE, "ä"]
    r = _melden(c, namen)
    assert r.status_code == 200 and r.json() == {"ok": True, "namen": 20}
    assert werkbank.stimmen_namen() == tuple(f"s{i:02d}" for i in range(20))
    assert ID_ATTRAPPE not in r.text and ID_ATTRAPPE not in caplog.text and "Gross" not in caplog.text
    for falsch in ({"namen": "alpha"}, {"namen": {"a": 1}}, {}, {"namen": ["a"] * 201}):
        r = c.post(f"{A}/stimmen", json=falsch, headers=B)
        assert r.status_code == 422, falsch
        assert ID_ATTRAPPE not in r.text
    assert werkbank.stimmen_namen() == tuple(f"s{i:02d}" for i in range(20))       # Ablehnung laesst die Liste
    assert _melden(c, []).json() == {"ok": True, "namen": 0} and werkbank.stimmen_namen() == ()


def test_stimmen_zwei_bis_zwanzig_gueltige_grenzen(db, c, stimmen):
    gut = ["a", "0", "a" * 32, "eigene-b", "eigene_c9"]
    assert _melden(c, gut).json() == {"ok": True, "namen": 5}
    assert set(werkbank.stimmen_namen()) == set(gut)


def test_arbeit_gibt_die_werkwahl_mit(db, c, monkeypatch, stimmen):
    """stimme_wahl des Werks kommt nicht ueber _video_werk_json (Funktion bleibt), die API liest sie per to_jsonb(w);
    ohne Migration 116 (Feld fehlt) ist sie None. Die Szenenwahl kommt per to_jsonb(s) von selbst."""
    monkeypatch.setattr(video, "stimmen_liste", lambda: [])
    szene = {"nr": 1, "stimme_wahl": "eigene-c"}
    db.antworten = [[{"w": {"auftrag": AID, "mandant": "firma-a", "szenen": [szene]}},
                     {"w": {"auftrag": VID2, "mandant": "firma-b"}}],
                    [], [],
                    [{"auftrag": AID, "wahl": "eigene-b"}, {"auftrag": VID2, "wahl": None}]]
    werke = c.get(f"{A}/arbeit", headers=B).json()["werke"]
    assert [w["stimme_wahl"] for w in werke] == ["eigene-b", None]
    assert werke[0]["szenen"][0]["stimme_wahl"] == "eigene-c"
    lesen = db.sql[-1]
    assert "to_jsonb(w)->>'stimme_wahl'" in lesen and "marketing.video_werke w" in lesen
    assert f"'{AID}'::uuid" in lesen and f"'{VID2}'::uuid" in lesen
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|WITH)\b", lesen)
    # ohne 116 (die Spalte fehlt): to_jsonb(w)->>'stimme_wahl' ist NULL, kein Fehler
    db.antworten = [[{"w": {"auftrag": AID, "mandant": "firma-a"}}], [], [{"auftrag": AID, "wahl": None}]]
    assert c.get(f"{A}/arbeit", headers=B).json()["werke"][0]["stimme_wahl"] is None
    # ohne Werke: kein zweites Lesen
    db.sql.clear()
    db.antworten = [[]]
    assert c.get(f"{A}/arbeit", headers=B).json() == {"werke": []} and len(db.sql) == 1


def test_pult_werk_liefert_stimmwahl_nur_namen(db, c, stimmen):
    _melden(c, ["alpha", "beta"])
    db.antworten = [[KOPF_OK], [{"w": {"auftrag": AID}, "stimme_wahl": "beta", "stimmwahl_da": True}]]
    r = c.get(f"{PW}/{AID}", params={"mandant": KOPF_OK["mandant"]}, headers=P)
    assert r.json()["stimmwahl"] == {"namen": ["alpha", "beta"], "werk": "beta", "da": True}
    assert "to_jsonb(x)->>'stimme_wahl'" in db.sql[1] and "(to_jsonb(x)->'stimme_wahl') IS NOT NULL" in db.sql[1]
    # ohne 116: da false, keine Wahl
    db.antworten = [[KOPF_OK], [{"w": {"auftrag": AID}, "stimme_wahl": None, "stimmwahl_da": False}]]
    r = c.get(f"{PW}/{AID}", params={"mandant": KOPF_OK["mandant"]}, headers=P)
    assert r.json()["stimmwahl"] == {"namen": ["alpha", "beta"], "werk": None, "da": False}


def test_keine_id_in_einer_antwort(db, c, stimmen, monkeypatch):
    monkeypatch.setattr(video, "stimmen_liste", lambda: [])
    texte = [_melden(c, ["alpha", ID_ATTRAPPE, "beta"]).text]
    db.antworten = [[{"w": {"auftrag": AID, "mandant": "firma-a"}}], [], [{"auftrag": AID, "wahl": "alpha"}]]
    texte.append(c.get(f"{A}/arbeit", headers=B).text)
    db.antworten = [[KOPF_OK], [{"w": {"auftrag": AID}, "stimme_wahl": "alpha", "stimmwahl_da": True}]]
    texte.append(c.get(f"{PW}/{AID}", params={"mandant": KOPF_OK["mandant"]}, headers=P).text)
    texte.append(c.post(f"{PW}/{AID}/stimme", json={**BODY, "name": ID_ATTRAPPE}, headers=P).text)
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"ok": True}]]
    texte.append(c.post(f"{PW}/{AID}/stimme", json={**BODY, "name": "alpha"}, headers=P).text)
    for t in texte:
        assert ID_ATTRAPPE not in t and ID_ATTRAPPE.lower() not in t, t


@pytest.mark.parametrize("pfad, szene", [("stimme", False), ("szene/2/stimme", True)])
def test_stimme_setzen_und_zuruecksetzen(db, c, stimmen, pfad, szene):
    _melden(c, ["alpha", "beta"])
    funktion = "video_szene_stimme_setzen" if szene else "video_werk_stimme_setzen"
    ziel = SID if szene else AID
    for name, sql_name in (("beta", "'beta'"), (None, "NULL")):
        db.sql.clear()
        db.antworten = [[KOPF_OK]] + ([[{"id": SID}]] if szene else []) + [GESENDET_NEIN, [{"ok": True}]]
        r = c.post(f"{PW}/{AID}/{pfad}", json={**BODY, "name": name}, headers=P)
        assert r.status_code == 200 and r.json() == {"ok": True}
        assert db.sql[-2] == f"SELECT marketing._video_gesendet('{AID}'::uuid) AS gesendet"
        assert db.sql[-1] == f"SELECT marketing.{funktion}('{ziel}'::uuid, {sql_name}) AS ok"
        assert "an = 'marketing'" in db.sql[0] and "art = 'video'" in db.sql[0]
    # die Datenbank lehnt ab (Stand, falscher Name): 409, nichts weiter
    db.antworten = [[KOPF_OK]] + ([[{"id": SID}]] if szene else []) + [GESENDET_NEIN, [{"ok": False}]]
    assert c.post(f"{PW}/{AID}/{pfad}", json={**BODY, "name": "alpha"}, headers=P).status_code == 409


@pytest.mark.parametrize("pfad", ["stimme", "szene/2/stimme"])
def test_stimme_mandant_aus_dem_auftrag_und_schluessel(db, c, stimmen, pfad):
    _melden(c, ["alpha", "beta"])
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{PW}/{AID}/{pfad}", json={"mandant": "beispielfirma", "von": "seite", "name": "alpha"}, headers=P)
    assert r.status_code == 404 and len(db.sql) == 1
    assert c.post(f"{PW}/{AID}/{pfad}", json={**BODY, "name": "alpha"}).status_code == 401
    assert c.post(f"{PW}/{AID}/{pfad}", json={**BODY, "name": "alpha"},
                  headers={"X-Pult-Key": "falsch"}).status_code == 401
    assert c.post(f"{PW}/{AID}/{pfad}", json={"mandant": KOPF_OK["mandant"], "name": "alpha"},
                  headers=P).status_code == 422                                    # ohne von
    assert len(db.sql) == 1


@pytest.mark.parametrize("pfad", ["stimme", "szene/2/stimme"])
def test_stimme_name_muster_und_liste_ohne_db(db, c, stimmen, pfad):
    """Falscher Name: 422 ohne Datenbank. Ein Name, den der Sprech-Rechner nicht gemeldet hat: 409 ohne Schreiben
    (so kann bei einem alten Arbeiter, der nichts meldet, nichts gewaehlt werden, was nie gesprochen wuerde). Seit
    der Nacharbeit K1 liest die Route vor dem 409 die Auftragszeile (erst der Mandant, dann der Name), sonst nichts."""
    for falsch in ("", "Gross", "-a", "a b", "a" * 33, 5, True, ["alpha"], {"a": 1}, ID_ATTRAPPE):
        r = c.post(f"{PW}/{AID}/{pfad}", json={**BODY, "name": falsch}, headers=P)
        assert r.status_code == 422, falsch
    assert db.sql == []
    for gemeldet in ([], ["beta"]):
        _melden(c, gemeldet)
        db.sql.clear()
        db.antworten = [[KOPF_OK]]
        r = c.post(f"{PW}/{AID}/{pfad}", json={**BODY, "name": "alpha"}, headers=P)
        assert r.status_code == 409 and "nicht eingetragen" in r.json()["detail"], gemeldet
        assert len(db.sql) == 1 and "an = 'marketing'" in db.sql[0] and "art = 'video'" in db.sql[0]


@pytest.mark.parametrize("pfad", ["stimme", "szene/2/stimme"])
def test_stimme_erst_der_mandant_dann_der_name(db, c, stimmen, pfad):
    """Nacharbeit K1: ein fremder Mandant bekommt auch mit einem nicht gemeldeten Namen die Antwort fuer den fremden
    Mandanten (404 Unbekannter Auftrag), nicht 409; er erfaehrt so nichts ueber die gemeldeten Namen."""
    _melden(c, ["beta"])
    for name in ("alpha", "beta", None):
        db.sql.clear()
        db.antworten = [[KOPF_OK]]
        r = c.post(f"{PW}/{AID}/{pfad}", json={"mandant": "beispielfirma", "von": "seite", "name": name},
                   headers=P)
        assert r.status_code == 404 and r.json() == {"detail": "Unbekannter Auftrag"}, name
        assert len(db.sql) == 1


@pytest.mark.parametrize("pfad, szene", [("stimme", False), ("szene/2/stimme", True)])
def test_stimme_zuruecksetzen_ohne_gemeldete_namen(db, c, stimmen, pfad, szene):
    """Nacharbeit N1: nach einem Neustart der API (Liste leer, Arbeiter aus) oder wenn die Stimme am PC ausgetragen
    ist, geht Zuruecksetzen (name null) weiter; nur ein neuer Name braucht die Liste."""
    funktion = "video_szene_stimme_setzen" if szene else "video_werk_stimme_setzen"
    ziel = SID if szene else AID
    for gemeldet in ([], ["standard"]):
        _melden(c, gemeldet)
        db.sql.clear()
        db.antworten = [[KOPF_OK]] + ([[{"id": SID}]] if szene else []) + [GESENDET_NEIN, [{"ok": True}]]
        r = c.post(f"{PW}/{AID}/{pfad}", json={**BODY, "name": None}, headers=P)
        assert r.status_code == 200 and r.json() == {"ok": True}, gemeldet
        assert db.sql[-1] == f"SELECT marketing.{funktion}('{ziel}'::uuid, NULL) AS ok"


def test_stimme_aendern_spricht_nichts(db, c, stimmen):
    """Eine Stimmaenderung ruft nie video_szene_ton_neu, oeffnen oder nochmal: nur die Setz-Funktion."""
    _melden(c, ["alpha", "beta"])
    db.antworten = [[KOPF_OK], [{"id": SID}], GESENDET_NEIN, [{"ok": True}]]
    c.post(f"{PW}/{AID}/szene/2/stimme", json={**BODY, "name": "alpha"}, headers=P)
    db.antworten = [[KOPF_OK], GESENDET_NEIN, [{"ok": True}]]
    c.post(f"{PW}/{AID}/stimme", json={**BODY, "name": "beta"}, headers=P)
    aufrufe = [s for s in db.sql if s.startswith("SELECT marketing.video_")]
    assert [s.split("(")[0] for s in aufrufe] == ["SELECT marketing.video_szene_stimme_setzen",
                                                  "SELECT marketing.video_werk_stimme_setzen"]


# ─── Reel (Kurzform, 119): nur über das Konzept ändern (Sperren an Pult und Chat) ─────────────────────────────────

KOPF_REEL = {**KOPF_OK, "form": "kurz"}
VZ_REEL = {**VZ, "form": "kurz"}
GESPERRT = [("post", f"{PW}/{AID}/szene/2/wunsch", {"wunsch": "x"}),
            ("post", f"{PW}/{AID}/gliederung/wunsch", {"wunsch": "x"}),
            ("post", f"{PW}/{AID}/szene/2/wunsch-entwurf", {"text": "x"}),
            ("post", f"{PW}/{AID}/verbessern", {}), ("post", f"{PW}/{AID}/ganz-neu", {"wunsch": "x"}),
            ("post", f"{PW}/{AID}/szene/2/text", {"text": "x", "fassung": 1}),
            ("post", f"{PW}/{AID}/szene/2/oeffnen", {"wunsch": "anders"})]


@pytest.mark.parametrize("methode, pfad, extra", GESPERRT)
def test_reel_gesperrt_ohne_schreiben(db, c, methode, pfad, extra):
    db.antworten = [[KOPF_REEL]]
    r = getattr(c, methode)(pfad, json={"mandant": KOPF_OK["mandant"], "von": "seite", **extra}, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == REEL_SATZ and len(db.sql) == 1


def test_reel_urteil_nochmal_und_wunsch_am_vorschlag_gesperrt(db, c):
    body = {"mandant": VZ["mandant"], "von": "seite"}
    for extra in ({"urteil": "nochmal"}, {"urteil": "nochmal", "wunsch": "mehr Tempo"}):
        db.sql.clear()
        db.antworten = [[VZ_REEL]]
        r = c.post(f"{PW}/v/{KENNUNG}/urteil", json={**body, **extra}, headers=P)
        assert r.status_code == 409 and r.json()["detail"] == REEL_SATZ and len(db.sql) == 1, extra
    db.sql.clear()
    db.antworten = [[VZ_REEL]]
    r = c.post(f"{PW}/v/{KENNUNG}/wunsch", json={**body, "wunsch": "mehr Tempo"}, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == REEL_SATZ and len(db.sql) == 1
    db.sql.clear()                                                            # passt geht durch
    db.antworten = [[VZ_REEL], [{"e": {"ok": True, "stand": "text_ok"}}]]
    r = c.post(f"{PW}/v/{KENNUNG}/urteil", json={**body, "urteil": "passt"}, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True, "stand": "text_ok"}
    assert len(db.sql) == 2 and "SELECT marketing.video_entscheiden(" in db.sql[1] and "'passt'" in db.sql[1]


def test_reel_sperre_fremde_firma_404_zuerst(db, c):
    db.antworten = [[KOPF_REEL]]
    r = c.post(f"{PW}/{AID}/verbessern", json={"mandant": "beispielfirma", "von": "seite"}, headers=P)
    assert r.status_code == 404 and REEL_SATZ not in r.text


@pytest.mark.parametrize("methode, pfad, extra", GESPERRT)
def test_reel_sperre_nach_schluessel_kennung_und_firma(db, c, methode, pfad, extra):
    """Reihenfolge wie bisher: Schlüssel (401), Kennung (404 ohne SQL), Firma (404 mit nur der Kopfabfrage); erst
    danach die Sperre. Die 404 einer fremden Firma verrät nicht, dass es ein Reel ist."""
    body = {"mandant": KOPF_OK["mandant"], "von": "seite", **extra}
    assert getattr(c, methode)(pfad, json=body).status_code == 401 and db.sql == []
    kaputt = pfad.replace(AID, "kein-auftrag")
    assert getattr(c, methode)(kaputt, json=body, headers=P).status_code == 404 and db.sql == []
    db.antworten = [[KOPF_REEL]]
    r = getattr(c, methode)(pfad, json={**body, "mandant": "beispielfirma"}, headers=P)
    assert r.status_code == 404 and r.json() == {"detail": "Unbekannter Auftrag"} and len(db.sql) == 1


def test_reel_sperre_am_vorschlag_fremde_firma_404_zuerst(db, c):
    body = {"mandant": "beispielfirma", "von": "seite"}
    for pfad, extra in (("urteil", {"urteil": "nochmal"}), ("wunsch", {"wunsch": "mehr Tempo"})):
        db.sql.clear()
        db.antworten = [[VZ_REEL]]
        r = c.post(f"{PW}/v/{KENNUNG}/{pfad}", json={**body, **extra}, headers=P)
        assert r.status_code == 404 and r.json() == {"detail": "Unbekannter Vorschlag"} and len(db.sql) == 1, pfad


OK = [{"ok": True}]
ERLAUBT = [
    ("szene/2/ton-neu", {}, [[KOPF_REEL], [{"id": SID}], GESENDET_NEIN, OK], "video_szene_ton_neu("),
    ("szene/2/oeffnen", {}, [[KOPF_REEL], [{"id": SID}], GESENDET_NEIN, OK], "video_szene_oeffnen("),
    ("szene/2/oeffnen", {"wunsch": "   "}, [[KOPF_REEL], [{"id": SID}], GESENDET_NEIN, OK], "video_szene_oeffnen("),
    ("vorgemerkt/anwenden", {"marke": "m"}, [[KOPF_REEL], GESENDET_NEIN, [{"e": {"ok": True, "szenen": 1}}]],
     "video_vorgemerkt_anwenden("),
    # Reel: gesendet und der Stand der Bildauftraege (120) in einer Abfrage (Schlusswelle Plan C)
    ("an-sales", {"fassung": 1}, [[KOPF_REEL], [{"gesendet": False, "motive": {"motive": []}}], OK, [{"n": 1}]],
     "video_an_sales("),
    ("szene/2/nochmal-versuchen", {}, [[KOPF_REEL], [{"id": SID}], GESENDET_NEIN, OK], "video_szene_nochmal("),
    ("video/neu-bauen", {}, [[KOPF_REEL], GESENDET_NEIN, OK], "video_neu_bauen("),
    ("stimme", {"name": None}, [[KOPF_REEL], GESENDET_NEIN, OK], "video_werk_stimme_setzen("),
    ("szene/2/stimme", {"name": None}, [[KOPF_REEL], [{"id": SID}], GESENDET_NEIN, OK], "video_szene_stimme_setzen("),
]


@pytest.mark.parametrize("pfad, extra, antworten, funktion", ERLAUBT)
def test_reel_erlaubte_wege_schreiben(db, c, pfad, extra, antworten, funktion):
    db.antworten = list(antworten)
    r = c.post(f"{PW}/{AID}/{pfad}", json={**BODY, **extra}, headers=P)
    assert r.status_code == 200, r.text
    assert any(s.startswith(f"SELECT marketing.{funktion}") for s in db.sql)


@pytest.mark.parametrize("methode, pfad, extra", GESPERRT)
def test_lange_form_auf_den_gesperrten_wegen_unveraendert(db, c, methode, pfad, extra):
    """Lange Form ('lang', NULL ohne 119, oder gar kein Feld): dieselbe Antwort, dasselbe SQL, gleich viele Abfragen."""
    folge = [[{"id": SID}], GESENDET_NEIN, OK, [{"e": {"ok": True, "szenen": 1}}]]
    gesehen = []
    for kopf in (KOPF_OK, {**KOPF_OK, "form": None}, {**KOPF_OK, "form": "lang"}):
        db.sql.clear()
        db.antworten = [[kopf], *folge]
        r = getattr(c, methode)(pfad, json={"mandant": KOPF_OK["mandant"], "von": "seite", **extra}, headers=P)
        assert REEL_SATZ not in r.text and len(db.sql) > 1
        assert any(s.startswith("SELECT marketing.video_") for s in db.sql), pfad
        gesehen.append((r.status_code, r.json(), list(db.sql)))
    assert gesehen[0] == gesehen[1] == gesehen[2]


@pytest.mark.parametrize("pfad, extra", [("urteil", {"urteil": "nochmal", "wunsch": "w"}), ("wunsch", {"wunsch": "w"})])
def test_lange_form_am_vorschlag_unveraendert(db, c, pfad, extra):
    gesehen = []
    for vz in (VZ, {**VZ, "form": None}, {**VZ, "form": "lang"}):
        db.sql.clear()
        db.antworten = [[vz], OK, [{"e": {"ok": True, "stand": "text_ok"}}]]
        r = c.post(f"{PW}/v/{KENNUNG}/{pfad}", json={"mandant": VZ["mandant"], "von": "seite", **extra}, headers=P)
        assert r.status_code == 200 and REEL_SATZ not in r.text
        gesehen.append((r.json(), list(db.sql)))
    assert gesehen[0] == gesehen[1] == gesehen[2]


# Fix-Runde 1: auch „passt“ mit Wunsch schreibt beim Reel keinen Wunsch; „passt“ ohne Wunsch bleibt offen.

def test_reel_passt_mit_wunsch_gesperrt(db, c):
    db.antworten = [[VZ_REEL]]
    r = c.post(f"{PW}/v/{KENNUNG}/urteil",
               json={"mandant": VZ["mandant"], "von": "seite", "urteil": "passt", "wunsch": "mehr Tempo"}, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == REEL_SATZ and len(db.sql) == 1
    assert not any(s.startswith("SELECT marketing.video_") for s in db.sql)


@pytest.mark.parametrize("extra", [{}, {"wunsch": "   "}, {"wunsch": ""}, {"wunsch": None}])
def test_reel_passt_ohne_wunsch_geht_durch(db, c, extra):
    db.antworten = [[VZ_REEL], [{"e": {"ok": True, "stand": "text_ok"}}]]
    r = c.post(f"{PW}/v/{KENNUNG}/urteil",
               json={"mandant": VZ["mandant"], "von": "seite", "urteil": "passt", **extra}, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True, "stand": "text_ok"}
    assert len(db.sql) == 2 and db.sql[1] == f"SELECT marketing.video_entscheiden('{KENNUNG}', 'passt', 'seite') AS e"


def test_lange_form_passt_mit_wunsch_unveraendert(db, c):
    gesehen = []
    for vz in (VZ, {**VZ, "form": None}, {**VZ, "form": "lang"}):
        db.sql.clear()
        db.antworten = [[vz], OK, [{"e": {"ok": True, "stand": "text_ok"}}]]
        r = c.post(f"{PW}/v/{KENNUNG}/urteil",
                   json={"mandant": VZ["mandant"], "von": "seite", "urteil": "passt", "wunsch": "mehr Tempo"}, headers=P)
        assert r.status_code == 200 and REEL_SATZ not in r.text and len(db.sql) == 3
        assert "video_wunsch_setzen" in db.sql[1] and "video_entscheiden" in db.sql[2]
        gesehen.append((r.json(), list(db.sql)))
    assert gesehen[0] == gesehen[1] == gesehen[2]
