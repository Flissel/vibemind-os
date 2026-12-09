"""Gemeinsamer Chat, Stufe 1: Wege der API fuer Chat-Bitten (Pult, Arbeiter, schmaler Lese-Weg der Marke).

Ohne echte Datenbank: die DB-Hilfen werden ersetzt wie in test_marke_api (FalscheDB). Testdaten erfunden.
"""
from __future__ import annotations

import json
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.routing import Match

from spaces.marketing.api import chat as editor_chat
from spaces.marketing.api import chat_bitten, marke, server
from spaces.marketing.chat import verteiler
from spaces.marketing.tests.test_pult_api import FalscheDB

PK, BK, GK = "pult-k", "bild-k", "agent-k"
H = {"X-Pult-Key": PK}
HB = {"X-Bild-Key": BK}
HA = {"X-Agent-Key": GK}
BID = "44444444-4444-4444-4444-444444444444"
NEU = "55555555-5555-5555-5555-555555555555"
ZEILE = {"id": BID, "mandant": "alpha", "bereich": "allgemein", "quelle": "leiste", "fremdtext": False,
         "status": "in_arbeit", "gueltig": True}


def _db_fehler(text):
    return RuntimeError(f"ERROR:  {text}")


def _psql_verboten(*args, **kwargs):
    raise AssertionError("kein echter psql-Aufruf im Test")


@pytest.fixture
def umg(monkeypatch):
    from spaces.marketing.sync import _db
    f = FalscheDB()
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setattr(_db, "_run_psql", _psql_verboten)
    monkeypatch.setenv("MARKETING_PULT_KEY", PK)
    monkeypatch.setenv("MARKETING_BILD_KEY", BK)
    monkeypatch.setenv("MARKETING_AGENT_KEY", GK)
    monkeypatch.setattr(server, "API_KEY", "")   # PC: kein globaler Schluessel, Agent-Weg mit eigenem Schluessel
    return f, TestClient(server.app)


# ─── Schluessel (401) fuer jeden Weg ────────────────────────────────────

PULT_ROUTEN = [
    ("get", "/api/pult/chat/verlauf?mandant=alpha"),
    ("post", "/api/pult/chat/bitten"),
    ("post", f"/api/pult/chat/bitten/{BID}/stoppen?mandant=firma-a"),
    ("get", "/api/pult/chat/merkzettel?mandant=alpha"),
    ("post", "/api/pult/chat/merkzettel/anlegen"),
]
ARBEITER_ROUTEN = [
    ("post", "/api/chat/arbeiter/bitten/naechster"),
    ("post", f"/api/chat/arbeiter/bitten/{BID}/weiter"),
    ("post", f"/api/chat/arbeiter/bitten/{BID}/angelegt"),
    ("post", f"/api/chat/arbeiter/bitten/{BID}/uebergeben"),
    ("post", f"/api/chat/arbeiter/bitten/{BID}/fertig"),
    ("post", f"/api/chat/arbeiter/bitten/{BID}/zurueck"),
    ("post", f"/api/chat/arbeiter/bitten/{BID}/schreibt"),
    ("post", f"/api/chat/arbeiter/bitten/{BID}/merkzettel"),
    ("get", f"/api/chat/arbeiter/bitten/{BID}/merkzettel"),
]
AGENT_ROUTEN = [
    ("get", "/api/agent/chat/marke?firma=alpha"),
]


def _anfrage(c, methode):
    """POST mit leerem JSON-Body: FastAPI prueft Body-Formen vor dem Schluessel."""
    if methode == "get":
        return c.get
    return lambda pfad, **kw: c.post(pfad, json={}, **kw)


@pytest.mark.parametrize("methode,pfad", PULT_ROUTEN)
def test_pult_wege_ohne_schluessel_401(umg, methode, pfad):
    f, c = umg
    anfrage = _anfrage(c, methode)
    assert anfrage(pfad).status_code == 401
    assert anfrage(pfad, headers={"X-Pult-Key": "falsch"}).status_code == 401
    assert anfrage(pfad, headers=HB).status_code == 401      # Bild-Schluessel ist kein Pult-Schluessel
    assert anfrage(pfad, headers=HA).status_code == 401
    assert f.sql == []


@pytest.mark.parametrize("methode,pfad", ARBEITER_ROUTEN)
def test_arbeiter_wege_ohne_schluessel_401(umg, methode, pfad):
    f, c = umg
    anfrage = _anfrage(c, methode)
    assert anfrage(pfad).status_code == 401
    assert anfrage(pfad, headers={"X-Bild-Key": "falsch"}).status_code == 401
    assert anfrage(pfad, headers=H).status_code == 401       # Pult-Schluessel ist kein Bild-Schluessel
    assert anfrage(pfad, headers=HA).status_code == 401
    assert f.sql == []


@pytest.mark.parametrize("methode,pfad", AGENT_ROUTEN)
def test_agent_weg_ohne_schluessel_401(umg, methode, pfad):
    f, c = umg
    anfrage = _anfrage(c, methode)
    assert anfrage(pfad).status_code == 401
    assert anfrage(pfad, headers={"X-Agent-Key": "falsch"}).status_code == 401
    assert anfrage(pfad, headers=H).status_code == 401
    assert anfrage(pfad, headers=HB).status_code == 401
    assert f.sql == []


@pytest.mark.parametrize("methode,pfad", ARBEITER_ROUTEN)
def test_arbeiter_wege_brauchen_keinen_api_schluessel(umg, monkeypatch, methode, pfad):
    """Die Middleware nimmt /api/chat/arbeiter/ aus: auch mit globalem Schluessel entscheidet der Bild-Schluessel."""
    f, c = umg
    monkeypatch.setattr(server, "API_KEY", "api-k")
    r = _anfrage(c, methode)(pfad)
    assert r.status_code == 401 and r.json()["detail"] == "Bild-Schluessel fehlt oder falsch"
    assert f.sql == []


# ─── Pult: Verlauf ──────────────────────────────────────────────────────


def test_verlauf_liest_ueber_chat_verlauf(umg):
    f, c = umg
    runde = {"kennung": f"bitte:{BID}", "bereich": "plan", "status": "fertig"}
    f.antworten.append([{"v": [runde]}])
    r = c.get("/api/pult/chat/verlauf?mandant=alpha", headers=H)
    assert r.status_code == 200, r.text
    assert r.json() == {"verlauf": [runde]}
    assert f.sql == ["SELECT marketing.chat_verlauf('alpha', 40) AS v"]


def test_verlauf_grenze_und_firma(umg):
    f, c = umg
    f.antworten.append([{"v": None}])
    r = c.get("/api/pult/chat/verlauf?mandant=beta&limit=5", headers=H)
    assert r.status_code == 200 and r.json() == {"verlauf": []}
    assert "chat_verlauf('beta', 5)" in f.sql[0]
    n = len(f.sql)
    for pfad in ("/api/pult/chat/verlauf", "/api/pult/chat/verlauf?mandant=GROSS",
                 "/api/pult/chat/verlauf?mandant=alpha&limit=0", "/api/pult/chat/verlauf?mandant=alpha&limit=101"):
        assert c.get(pfad, headers=H).status_code == 422, pfad
    assert len(f.sql) == n


def test_verlauf_db_weg_503(umg):
    f, c = umg
    f.fehler.append(RuntimeError("ssh weg"))
    assert c.get("/api/pult/chat/verlauf?mandant=alpha", headers=H).status_code == 503


# ─── Pult: Bitte anlegen ────────────────────────────────────────────────

FELDER = {"mandant": "alpha", "bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-05"},
          "quelle": "leiste", "nachricht": "Plane drei Posts im Mai", "eltern": None, "ziel": "", "fremdtext": False}


def test_bitte_anlegen_gibt_alle_acht_argumente_und_die_kennung(umg):
    f, c = umg
    f.antworten.append([{"b": {"id": NEU, "status": "offen", "weitergereicht": None}}])
    r = c.post("/api/pult/chat/bitten", headers=H, json=FELDER)
    assert r.status_code == 200, r.text
    assert r.json() == {"id": NEU, "status": "offen", "weitergereicht": None, "kennung": f"bitte:{NEU}"}
    bezug = json.dumps(FELDER["bezug"], ensure_ascii=False)
    assert f.sql == [f"SELECT marketing.chat_bitte_anlegen('alpha', 'plan', '{bezug}'::jsonb, 'leiste', "
                     "'Plane drei Posts im Mai', NULL::text, '', FALSE) AS b"]


def test_bitte_anlegen_weitergereicht_an_die_marke(umg):
    f, c = umg
    f.antworten.append([{"b": {"id": NEU, "status": "fertig", "weitergereicht": f"marke:{BID}"}}])
    body = {**FELDER, "bereich": "marke", "bezug": {"bereich": "marke"}, "ziel": "marke", "fremdtext": True}
    r = c.post("/api/pult/chat/bitten", headers=H, json=body)
    assert r.status_code == 200, r.text
    assert r.json()["kennung"] == f"marke:{BID}" and r.json()["weitergereicht"] == f"marke:{BID}"
    assert ", 'marke', TRUE) AS b" in f.sql[0]


def test_bitte_anlegen_passt_zum_verteiler(umg):
    """Der Verteiler bekommt als `anlegen` einen Aufruf dieses Wegs und baut daraus die Kennung."""
    f, c = umg
    f.antworten.append([{"b": {"id": NEU, "status": "offen", "weitergereicht": None}}])

    def anlegen(zeile: dict) -> dict:
        r = c.post("/api/pult/chat/bitten", headers=H, json=zeile)
        assert r.status_code == 200, r.text
        return r.json()
    kennung = verteiler.annehmen(anlegen, "alpha", {"bereich": "plan", "titel": "Mai 2027"}, "Plane den Mai")
    assert kennung == f"bitte:{NEU}"
    assert "chat_bitte_anlegen('alpha', 'plan', " in f.sql[0] and "'Plane den Mai'" in f.sql[0]


def test_bitte_anlegen_eltern_als_text(umg):
    f, c = umg
    f.antworten.append([{"b": {"id": NEU, "status": "offen", "weitergereicht": None}}])
    body = {**FELDER, "quelle": "uebergabe", "eltern": f"bitte:{BID}"}
    assert c.post("/api/pult/chat/bitten", headers=H, json=body).status_code == 200
    assert f"'uebergabe', 'Plane drei Posts im Mai', 'bitte:{BID}'::text, '', FALSE" in f.sql[0]


@pytest.mark.parametrize("aenderung", [
    {"mandant": None}, {"mandant": "GROSS"}, {"mandant": "a b"},
    {"bezug": "plan"}, {"bezug": ["plan"]},
    {"fremdtext": "ja"}, {"fremdtext": 1},
    {"nachricht": 5}, {"bereich": None}, {"quelle": 3}, {"eltern": 7}, {"ziel": False},
    {"fremd": "zusatz"},
])
def test_bitte_anlegen_falsche_form_422_ohne_sql(umg, aenderung):
    f, c = umg
    body = {**FELDER, **aenderung}
    if "mandant" in aenderung and aenderung["mandant"] is None:
        body.pop("mandant")
    r = c.post("/api/pult/chat/bitten", headers=H, json=body)
    assert r.status_code == 422, (aenderung, r.text)
    assert f.sql == []


def test_bitte_anlegen_db_ablehnung_422_mit_grund(umg):
    f, c = umg
    f.fehler.append(_db_fehler("Bitte warten, bis eine Antwort da ist"))
    r = c.post("/api/pult/chat/bitten", headers=H, json=FELDER)
    assert r.status_code == 422 and r.json()["detail"] == "Bitte warten, bis eine Antwort da ist"
    f.fehler.append(RuntimeError("ssh weg"))
    assert c.post("/api/pult/chat/bitten", headers=H, json=FELDER).status_code == 503


# ─── Pult: Stueck im Seitenbezug gehoert der Firma ──────────────────────

B_WERK = "66666666-6666-6666-6666-666666666666"
WERKBANK = {"mandant": "firma-a", "bereich": "werkbank", "nachricht": "Was steht an?", "quelle": "leiste",
            "eltern": None, "ziel": "", "fremdtext": False,
            "bezug": {"bereich": "werkbank", "werk": B_WERK, "titel": "Thema B"}}
ANGELEGT = [{"b": {"id": NEU, "status": "offen", "weitergereicht": None}}]


def _gespeicherter_bezug(f) -> dict:
    """Bezug aus dem letzten Aufruf von chat_bitte_anlegen (drittes Argument, jsonb)."""
    anlegen = [s for s in f.sql if s.startswith("SELECT marketing.chat_bitte_anlegen(")]
    assert anlegen, f.sql
    treffer = re.search(r"'(\{.*?\})'::jsonb", anlegen[-1])
    assert treffer, anlegen[-1]
    return json.loads(treffer.group(1).replace("''", "'"))


def test_fremdes_stueck_faellt_vor_dem_speichern_weg(umg):
    f, c = umg
    f.antworten += [[], ANGELEGT]          # das Werk gehoert nicht firma-a
    r = c.post("/api/pult/chat/bitten", headers=H, json=WERKBANK)
    assert r.status_code == 200, r.text
    assert _gespeicherter_bezug(f) == {"bereich": "werkbank"}
    assert "Thema B" not in f.sql[-1] and B_WERK not in f.sql[-1]
    pruefung = f.sql[0]
    assert "FROM auftrag.auftraege" in pruefung and f"'{B_WERK}'::uuid" in pruefung and "'firma-a'" in pruefung


def test_eigenes_stueck_bleibt(umg):
    f, c = umg
    f.antworten += [[{"da": 1}], ANGELEGT]
    r = c.post("/api/pult/chat/bitten", headers=H, json=WERKBANK)
    assert r.status_code == 200, r.text
    assert _gespeicherter_bezug(f) == {"bereich": "werkbank", "titel": "Thema B", "werk": B_WERK}
    assert len(f.sql) == 2


def test_stueckpruefung_ohne_db_speichert_nichts(umg):
    """Fail-closed: laesst sich die Zugehoerigkeit nicht pruefen, wird die Bitte nicht angelegt (503)."""
    f, c = umg
    f.fehler.append(RuntimeError("ssh weg"))
    r = c.post("/api/pult/chat/bitten", headers=H, json=WERKBANK)
    assert r.status_code == 503
    assert len(f.sql) == 1 and "chat_bitte_anlegen" not in f.sql[0]


@pytest.mark.parametrize("bezug", [
    {"bereich": "werkbank", "werk": B_WERK, "kampagne": B_WERK},
    {"bereich": "werkbank", "titel": "x" * 3000},
])
def test_seitenbezug_falsche_form_422_ohne_sql(umg, bezug):
    f, c = umg
    r = c.post("/api/pult/chat/bitten", headers=H, json={**WERKBANK, "bezug": bezug})
    assert r.status_code == 422, r.text
    assert f.sql == []


def test_seitenbezug_wird_vor_dem_speichern_bereinigt(umg):
    """bezug_pruefen laeuft im Pult-Weg: Fremde Schluessel und ungueltige Kennungen fallen ohne Abfrage weg."""
    f, c = umg
    f.antworten.append(ANGELEGT)
    bezug = {"bereich": "werkbank", "werk": "kein-werk", "titel": "Thema A", "extra": "weg"}
    r = c.post("/api/pult/chat/bitten", headers=H, json={**WERKBANK, "bezug": bezug})
    assert r.status_code == 200, r.text
    assert _gespeicherter_bezug(f) == {"bereich": "werkbank", "titel": "Thema A"}
    assert len(f.sql) == 1


# ─── Pult: Bitte stoppen (Stufe 2, Task 7) ──────────────────────────────

STOPPEN = f"/api/pult/chat/bitten/{BID}/stoppen"


@pytest.mark.parametrize("stand", ["in_arbeit", "fehler", "fertig"])
def test_stoppen_eigene_bitte(umg, stand):
    """Die Firma kommt aus ?mandant=, die Bitte aus dem Pfad; chat_bitte_stoppen (107) prueft, dass sie zusammen
    gehoeren, und meldet den Stand danach (in_arbeit: stopp gesetzt; wartend: sofort fehler; erledigt: unveraendert)."""
    f, c = umg
    f.antworten.append([{"s": stand}])
    r = c.post(f"{STOPPEN}?mandant=firma-a", headers=H)
    assert r.status_code == 200, r.text
    assert r.json() == {"status": stand}
    assert f.sql == [f"SELECT marketing.chat_bitte_stoppen('firma-a', '{BID}'::uuid) AS s"]


@pytest.mark.parametrize("satz", ["Unbekannte Bitte", "Unbekannte oder inaktive Firma"])
def test_stoppen_fremde_bitte_404(umg, satz):
    """Eine Bitte einer anderen Firma findet chat_bitte_stoppen nicht (WHERE mandant = p_mandant): 404, wie eine
    unbekannte Bitte oder eine inaktive Firma. Kaputte Kennung 404 ohne SQL, fehlende Firma 422 ohne SQL."""
    f, c = umg
    f.fehler.append(_db_fehler(satz))
    r = c.post(f"{STOPPEN}?mandant=firma-b", headers=H)
    assert r.status_code == 404 and r.json()["detail"] == "Unbekannte Bitte"
    assert f.sql == [f"SELECT marketing.chat_bitte_stoppen('firma-b', '{BID}'::uuid) AS s"]
    assert c.post("/api/pult/chat/bitten/kein-uuid/stoppen?mandant=firma-a", headers=H).status_code == 404
    assert c.post(STOPPEN, headers=H).status_code == 422
    assert c.post(f"{STOPPEN}?mandant=GROSS", headers=H).status_code == 422
    assert len(f.sql) == 1
    f.fehler.append(RuntimeError("ssh: connect to host 10.0.0.9 refused"))
    r = c.post(f"{STOPPEN}?mandant=firma-a", headers=H)
    assert r.status_code == 503 and "10.0.0.9" not in r.text


# ─── Arbeiter: naechster, weiter ────────────────────────────────────────


def test_naechster_holt_eine_bitte(umg):
    f, c = umg
    bitte = {"id": BID, "mandant": "alpha", "firma": "Alpha", "bereich": "plan", "bezug": {"bereich": "plan"},
             "quelle": "leiste", "eltern": None, "fremdtext": False, "nachricht": "x", "verlauf": []}
    f.antworten.append([{"b": bitte}])
    r = c.post("/api/chat/arbeiter/bitten/naechster", headers=HB)
    assert r.status_code == 200 and r.json() == {"bitte": bitte}
    assert f.sql == ["SELECT marketing.chat_bitte_naechster('5 minutes'::interval) AS b"]


def test_naechster_ohne_bitte(umg):
    f, c = umg
    f.antworten.append([{"b": None}])
    assert c.post("/api/chat/arbeiter/bitten/naechster", headers=HB).json() == {"bitte": None}


def test_weiter_meldet_ok_und_stopp(umg):
    f, c = umg
    f.antworten.append([{"w": {"ok": False, "stopp": True}}])
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/weiter", headers=HB)
    assert r.status_code == 200 and r.json() == {"ok": False, "stopp": True}
    assert f.sql == [f"SELECT marketing.chat_bitte_weiter('{BID}'::uuid, '5 minutes'::interval) AS w"]


def test_unbekannte_kennung_404_ohne_sql(umg):
    f, c = umg
    for pfad in ("weiter", "angelegt", "uebergeben", "fertig", "zurueck", "schreibt", "merkzettel"):
        r = c.post(f"/api/chat/arbeiter/bitten/keine-uuid/{pfad}", headers=HB, json={"text": "x"})
        assert r.status_code == 404, pfad
    assert c.get("/api/chat/arbeiter/bitten/keine-uuid/merkzettel", headers=HB).status_code == 404
    assert f.sql == []


# ─── Arbeiter: angelegt ─────────────────────────────────────────────────


def test_angelegt_nimmt_nur_bereich_bezug_titel(umg):
    f, c = umg
    f.antworten.append([{"n": 2}])
    eintrag = {"bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-05", "fremd": "weg"},
               "titel": "Drei Posts im Mai", "url": "https://example.invalid/", "ok": True}
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/angelegt", headers=HB, json={"eintrag": eintrag})
    assert r.status_code == 200 and r.json() == {"n": 2}
    m = re.fullmatch(rf"SELECT marketing\.chat_bitte_angelegt\('{BID}'::uuid, '(.*)'::jsonb\) AS n", f.sql[0])
    assert m, f.sql[0]
    assert json.loads(m.group(1)) == {"bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-05"},
                                      "titel": "Drei Posts im Mai"}


def test_angelegt_bezug_folgt_dem_bereich(umg):
    f, c = umg
    f.antworten.append([{"n": 1}])
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/angelegt", headers=HB,
               json={"eintrag": {"bereich": "plan", "bezug": {"monat": "2027-06"}}})
    assert r.status_code == 200, r.text
    eintrag = json.loads(re.search(r"'(\{.*\})'::jsonb", f.sql[0]).group(1))
    assert eintrag == {"bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-06"}}


@pytest.mark.parametrize("payload", [
    {}, {"eintrag": "plan"}, {"eintrag": {"bezug": {}}},
    {"eintrag": {"bereich": "unbekannt", "bezug": {}}},
    {"eintrag": {"bereich": "plan", "bezug": "plan"}},
    {"eintrag": {"bereich": "plan", "bezug": {"monat": "2027-05", "inhalt": NEU}}},
    {"eintrag": {"bereich": "plan", "bezug": {"titel": "x" * 3000}}},
    {"eintrag": {"bereich": "plan", "bezug": {}, "titel": "x" * 121}},
    {"eintrag": {"bereich": "plan", "bezug": {}, "titel": 5}},
])
def test_angelegt_falsche_form_422_ohne_sql(umg, payload):
    f, c = umg
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/angelegt", headers=HB, json=payload)
    assert r.status_code == 422, (payload, r.text)
    assert f.sql == []


def test_angelegt_db_ablehnung_422(umg):
    f, c = umg
    f.fehler.append(_db_fehler("Bitte ist nicht (mehr) in Arbeit"))
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/angelegt", headers=HB,
               json={"eintrag": {"bereich": "plan", "bezug": {"bereich": "plan"}}})
    assert r.status_code == 422 and r.json()["detail"] == "Bitte ist nicht (mehr) in Arbeit"


# ─── Arbeiter: uebergeben ───────────────────────────────────────────────


def test_uebergeben_nimmt_die_firma_aus_der_zeile(umg):
    f, c = umg
    f.antworten += [[ZEILE], [{"b": {"id": NEU, "status": "offen", "weitergereicht": None}}]]
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/uebergeben", headers=HB,
               json={"bereich": "plan", "bitte": "Plane einen Post", "mandant": "beta"})
    assert r.status_code == 200, r.text
    assert r.json() == {"kennung": f"bitte:{NEU}"}
    assert f"FROM marketing.chat_bitten WHERE id = '{BID}'::uuid" in f.sql[0]
    anlegen = f.sql[1]
    assert anlegen.startswith("SELECT marketing.chat_bitte_anlegen('alpha', 'plan', ")
    assert "beta" not in anlegen
    assert f"'uebergabe', 'Plane einen Post', 'bitte:{BID}'::text, '', FALSE) AS b" in anlegen
    assert """'{"bereich": "plan"}'::jsonb""" in anlegen
    assert len(f.sql) == 2          # die Uebergabe nimmt den schon geprueften Bezug, keine Stueckpruefung


def test_uebergeben_vererbt_fremdtext(umg):
    f, c = umg
    f.antworten += [[{**ZEILE, "fremdtext": True}],
                    [{"b": {"id": NEU, "status": "offen", "weitergereicht": None}}]]
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/uebergeben", headers=HB,
               json={"bereich": "newsletter", "bitte": "Mach den Entwurf kuerzer"})
    assert r.status_code == 200 and r.json() == {"kennung": f"bitte:{NEU}"}
    assert f.sql[1].endswith(", '', TRUE) AS b")


@pytest.mark.parametrize("zeile", [
    {**ZEILE, "status": "offen"}, {**ZEILE, "status": "fertig"}, {**ZEILE, "gueltig": False},
])
def test_uebergeben_nicht_in_arbeit_409(umg, zeile):
    f, c = umg
    f.antworten.append([zeile])
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/uebergeben", headers=HB, json={"bereich": "plan", "bitte": "x"})
    assert r.status_code == 409
    assert len(f.sql) == 1                                # nur gelesen, nichts angelegt


def test_uebergeben_unbekannte_bitte_404(umg):
    f, c = umg
    f.antworten.append([])
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/uebergeben", headers=HB, json={"bereich": "plan", "bitte": "x"})
    assert r.status_code == 404 and len(f.sql) == 1


@pytest.mark.parametrize("zeile,payload,satz", [
    (ZEILE, {"bereich": "allgemein", "bitte": "x"}, "Dorthin kann diese Runde nicht übergeben"),
    ({**ZEILE, "bereich": "plan"}, {"bereich": "plan", "bitte": "x"}, "Dorthin kann diese Runde nicht übergeben"),
    (ZEILE, {"bereich": "gibtsnicht", "bitte": "x"}, "Dorthin kann diese Runde nicht übergeben"),
    # Stufe 1: nie an die Marke (der Marken-Arbeiter hielte den Text des Modells fuer die Worte des Betreibers)
    (ZEILE, {"bereich": "marke", "bitte": "Mach die Farben waermer"}, "Dorthin kann diese Runde nicht übergeben"),
    ({**ZEILE, "fremdtext": True}, {"bereich": "marke", "bitte": "x"}, "Dorthin kann diese Runde nicht übergeben"),
    ({**ZEILE, "quelle": "uebergabe"}, {"bereich": "plan", "bitte": "x"}, "Aus einer Übergabe wird nicht weiter"),
    (ZEILE, {"bereich": "plan", "bitte": "   "}, "Ohne Text gibt es keine Übergabe"),
    (ZEILE, {"bereich": "plan", "bitte": "/befehl"}, "Befehle mit / gibt es bei einer Übergabe nicht"),
    (ZEILE, {"bereich": "plan", "bitte": "x" * 2001}, "höchstens 2000 Zeichen"),
])
def test_uebergeben_abgelehnt_422_mit_deutschem_satz(umg, zeile, payload, satz):
    f, c = umg
    f.antworten.append([zeile])
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/uebergeben", headers=HB, json=payload)
    assert r.status_code == 422 and satz in r.json()["detail"], r.text
    assert not r.json()["detail"].startswith("f_")
    assert len(f.sql) == 1


def test_uebergeben_db_ablehnung_422_mit_grund(umg):
    f, c = umg
    f.antworten.append([ZEILE])
    f.fehler += [None, _db_fehler("Diese Runde hat schon uebergeben")]
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/uebergeben", headers=HB, json={"bereich": "plan", "bitte": "x"})
    assert r.status_code == 422 and r.json()["detail"] == "Diese Runde hat schon uebergeben"


# ─── Arbeiter: schreibt ─────────────────────────────────────────────────


def test_schreibt_meldet_die_bitte_als_schreibend(umg):
    f, c = umg
    f.antworten.append([{"s": None}])                     # void
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/schreibt", headers=HB)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert f.sql == [f"SELECT marketing.chat_bitte_schreibt('{BID}'::uuid) AS s"]


@pytest.mark.parametrize("satz", ["Bitte ist gestoppt", "Bitte ist nicht (mehr) in Arbeit",
                                  "Eine andere Ablehnung"])
def test_schreibt_route_409_nach_stopp(umg, satz):
    """Jede Ablehnung der DB-Funktion ist ein Stopp oder Ablauf: 409, nicht die 422 von pult._schreiben."""
    f, c = umg
    f.fehler.append(_db_fehler(satz))
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/schreibt", headers=HB)
    assert r.status_code == 409 and r.json()["detail"] == satz
    assert len(f.sql) == 1


def test_schreibt_db_weg_503(umg):
    f, c = umg
    f.fehler.append(RuntimeError("ssh: connect to host 10.0.0.9 refused"))
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/schreibt", headers=HB)
    assert r.status_code == 503 and "10.0.0.9" not in r.text


# ─── Arbeiter: Merkzettel ───────────────────────────────────────────────

MZ = "66666666-6666-4666-8666-666666666666"


def test_merkzettel_route_firma_aus_bitte(umg):
    """Die Firma steht nicht im Aufruf: chat_merkzettel_vorschlagen nimmt sie aus der Zeile der Bitte. Ein
    mitgeschicktes `mandant` wird nicht gelesen."""
    f, c = umg
    f.antworten.append([{"id": MZ}])
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/merkzettel", headers=HB,
               json={"text": "Du statt Sie, bitte", "mandant": "beta", "firma": "beta"})
    assert r.status_code == 200, r.text
    assert r.json() == {"id": MZ}
    assert f.sql == [f"SELECT marketing.chat_merkzettel_vorschlagen('{BID}'::uuid, 'Du statt Sie, bitte') AS id"]
    assert "beta" not in f.sql[0]


@pytest.mark.parametrize("satz", ["Bitte ist gestoppt", "Bitte ist nicht (mehr) in Arbeit"])
def test_merkzettel_route_409_nach_stopp(umg, satz):
    f, c = umg
    f.fehler.append(_db_fehler(satz))
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/merkzettel", headers=HB, json={"text": "x"})
    assert r.status_code == 409 and r.json()["detail"] == satz


@pytest.mark.parametrize("satz", ["Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen.",
                                  "Merkzettel: Höchstens 50 Einträge je Firma."])
def test_merkzettel_route_zu_lang_oder_voll_422(umg, satz):
    f, c = umg
    f.fehler.append(_db_fehler(satz))
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/merkzettel", headers=HB, json={"text": "x"})
    assert r.status_code == 422 and r.json()["detail"] == satz


@pytest.mark.parametrize("payload", [{}, {"text": None}, {"text": 7}, {"text": ["x"]},
                                     {"text": "x" * (chat_bitten.MERKZETTEL_ROH_MAX + 1)}])
def test_merkzettel_route_falsche_form_422_ohne_sql(umg, payload):
    f, c = umg
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/merkzettel", headers=HB, json=payload)
    assert r.status_code == 422, (payload, r.text)
    assert f.sql == []


def test_merkzettel_route_db_weg_503(umg):
    f, c = umg
    f.fehler.append(RuntimeError("container weg"))
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/merkzettel", headers=HB, json={"text": "x"})
    assert r.status_code == 503


def test_merkzettel_lesen_route_nur_gilt(umg):
    """Nur die geltenden Texte der Firma der Bitte; Vorschlaege, ids und Zeiten bleiben draussen."""
    f, c = umg
    f.antworten += [[{**ZEILE, "mandant": "alpha"}],
                    [{"z": {"gilt": [{"id": MZ, "text": "Du statt Sie", "erstellt_am": "2026-12-01"},
                                     {"id": NEU, "text": "Kurze Betreffzeilen", "erstellt_am": "2026-12-02"}],
                            "vorschlaege": [{"id": BID, "text": "Noch nicht angenommen", "erstellt_am": "x"}]}}]]
    r = c.get(f"/api/chat/arbeiter/bitten/{BID}/merkzettel", headers=HB)
    assert r.status_code == 200, r.text
    assert r.json() == {"gilt": ["Du statt Sie", "Kurze Betreffzeilen"]}
    assert f"FROM marketing.chat_bitten WHERE id = '{BID}'::uuid" in f.sql[0]
    assert f.sql[1] == "SELECT marketing.chat_merkzettel_lesen('alpha') AS z"


@pytest.mark.parametrize("zeile", [{**ZEILE, "status": "fertig"}, {**ZEILE, "gueltig": False}])
def test_merkzettel_lesen_nur_fuer_die_laufende_bitte(umg, zeile):
    f, c = umg
    f.antworten.append([zeile])
    r = c.get(f"/api/chat/arbeiter/bitten/{BID}/merkzettel", headers=HB)
    assert r.status_code == 409 and len(f.sql) == 1


def test_merkzettel_lesen_unbekannte_bitte_404(umg):
    f, c = umg
    f.antworten.append([])
    assert c.get(f"/api/chat/arbeiter/bitten/{BID}/merkzettel", headers=HB).status_code == 404
    assert len(f.sql) == 1


# ─── Arbeiter: fertig, zurueck ──────────────────────────────────────────


def test_fertig_reicht_antwort_hinweise_fremdtext_durch(umg):
    f, c = umg
    f.antworten.append([{"s": "fertig"}])
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/fertig", headers=HB,
               json={"antwort": "Erledigt", "hinweise": ["Ein Hinweis"], "fremdtext": True})
    assert r.status_code == 200 and r.json() == {"status": "fertig"}
    assert f.sql == [f"SELECT marketing.chat_bitte_fertig('{BID}'::uuid, 'Erledigt', '[\"Ein Hinweis\"]'::jsonb, "
                     "TRUE) AS s"]


def test_fertig_ohne_fremdtext_und_hinweise(umg):
    f, c = umg
    f.antworten.append([{"s": "fehler"}])
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/fertig", headers=HB, json={"antwort": "x" * 5000})
    assert r.status_code == 200 and r.json() == {"status": "fehler"}
    assert f"'{'x' * 4000}', '[]'::jsonb, FALSE) AS s" in f.sql[0]


@pytest.mark.parametrize("payload", [
    {}, {"antwort": 5}, {"antwort": "x", "hinweise": "h"}, {"antwort": "x", "hinweise": [1]},
    {"antwort": "x", "fremdtext": "ja"},
])
def test_fertig_falsche_form_422_ohne_sql(umg, payload):
    f, c = umg
    assert c.post(f"/api/chat/arbeiter/bitten/{BID}/fertig", headers=HB, json=payload).status_code == 422
    assert f.sql == []


def test_zurueck_meldet_den_stand(umg):
    f, c = umg
    f.antworten.append([{"s": "fehler"}])
    r = c.post(f"/api/chat/arbeiter/bitten/{BID}/zurueck", headers=HB, json={"antwort": "Modell nicht erreichbar"})
    assert r.status_code == 200 and r.json() == {"status": "fehler"}
    assert f.sql == [f"SELECT marketing.chat_bitte_zurueck('{BID}'::uuid, 'Modell nicht erreichbar') AS s"]
    assert c.post(f"/api/chat/arbeiter/bitten/{BID}/zurueck", headers=HB, json={"antwort": 3}).status_code == 422


# ─── Agent: Marke lesen ─────────────────────────────────────────────────


def test_agent_marke_ist_schmal_und_schreibt_nicht(umg):
    f, c = umg
    abschnitt = marke.ABSCHNITTE[0]
    profil = {"werte": {"akzent": "#123456", "logo": "data:image/png;base64,AAAA", "geheim": "x"},
              "abschnitte": {abschnitt: "Freundlich und klar", "Fremd": "weg"}}
    f.antworten.append([{"name": "Alpha", "profil": profil, "pflichtteil": {"impressum": "x"},
                         "einrichtung": "laeuft", "verlauf": ["x"]}])
    r = c.get("/api/agent/chat/marke?firma=alpha", headers=HA)
    assert r.status_code == 200, r.text
    j = r.json()
    assert set(j) == {"firma", "name", "profil"}
    assert j == {"firma": "alpha", "name": "Alpha",
                 "profil": {"werte": {"akzent": "#123456"}, "abschnitte": {abschnitt: "Freundlich und klar"}}}
    assert len(f.sql) == 1
    sql = f.sql[0]
    assert sql.startswith("SELECT ") and "'alpha'" in sql and "aktiv" in sql
    assert "marken_spiegel" in sql and "pflichtteil" not in sql
    assert not re.search(r"marketing\.\w+\(", sql)          # keine Funktion, also auch kein Aufraeumen
    for wort in ("INSERT", "UPDATE", "DELETE", "_aufraeumen", "pult_"):
        assert wort not in sql


def test_agent_marke_ohne_profil(umg):
    f, c = umg
    f.antworten.append([{"name": "Beta", "profil": None}])
    r = c.get("/api/agent/chat/marke?firma=beta", headers=HA)
    assert r.status_code == 200 and r.json() == {"firma": "beta", "name": "Beta", "profil": None}


def test_agent_marke_unbekannt_404_ungueltig_422(umg):
    f, c = umg
    f.antworten.append([])
    assert c.get("/api/agent/chat/marke?firma=gibtsnicht", headers=HA).status_code == 404
    n = len(f.sql)
    assert c.get("/api/agent/chat/marke", headers=HA).status_code == 422
    assert c.get("/api/agent/chat/marke?firma=GROSS", headers=HA).status_code == 422
    assert len(f.sql) == n
    f.fehler.append(RuntimeError("db weg"))
    assert c.get("/api/agent/chat/marke?firma=alpha", headers=HA).status_code == 503


# ─── Reihenfolge der Router ─────────────────────────────────────────────


def _erster_treffer(app, methode: str, pfad: str):
    scope = {"type": "http", "method": methode.upper(), "path": pfad.split("?")[0], "root_path": "",
             "query_string": b"", "headers": []}
    for route in app.routes:
        treffer, _ = route.matches(scope)
        if treffer == Match.FULL:
            return route
    return None


def test_wege_kollidieren_nicht_mit_dem_editor_arbeiter(umg):
    f, _ = umg
    pfade = [getattr(r, "path", "") for r in server.app.routes]
    # Reihenfolge wie in server.py: der Editor-Arbeiter (/api/chat/arbeiter/{aid}/...) steht vor den Bitten
    assert pfade.index("/api/chat/arbeiter/{aid}/weiter") < pfade.index("/api/chat/arbeiter/bitten/naechster")
    app = FastAPI()
    app.include_router(editor_chat.arbeiter_router)
    app.include_router(chat_bitten.arbeiter_router)
    f.antworten.append([{"b": None}])
    r = TestClient(app).post("/api/chat/arbeiter/bitten/naechster", headers=HB)
    assert r.status_code == 200 and r.json() == {"bitte": None}
    assert f.sql == ["SELECT marketing.chat_bitte_naechster('5 minutes'::interval) AS b"]
    assert _erster_treffer(app, "post", "/api/chat/arbeiter/bitten/naechster").endpoint \
        is chat_bitten.arbeiter_naechster
    # Und in der echten App trifft jeder Weg dieses Moduls zuerst sich selbst
    for methode, pfad in PULT_ROUTEN + ARBEITER_ROUTEN + AGENT_ROUTEN:
        route = _erster_treffer(server.app, methode, pfad)
        assert route is not None and route.endpoint.__module__ == chat_bitten.__name__, (pfad, route)
