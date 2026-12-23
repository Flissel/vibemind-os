"""Chat-Wege zum Vormerken am offenen Video (/api/agent/chat/werkbank/{aid}/wuensche und /ton) und das Ja der Seite
(/api/pult/werkbank/{aid}/vorgemerkt). Falsche Datenbank wie test_werkbank_api; der letzte Test geht dieselben Wege
gegen ein Wegwerf-Postgres mit Migration 118 (nur mit MARKETING_TEST_PG_BIN)."""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from spaces.marketing.api import server, werkbank
from spaces.marketing.claw.werkbank_grenzen import REEL_SATZ
from spaces.marketing.sync import _db
from spaces.marketing.tests.test_migration_115 import HILFEN_SQL, _a, _werk
from spaces.marketing.tests.test_migration_118 import _OHNE_PG, pg  # noqa: F401 (Fixture)
from spaces.marketing.tests.test_pult_api import FalscheDB

AID = "0123abcd-4444-4444-4444-444444444444"
AGENT, PULT = {"X-Agent-Key": "agent-k"}, {"X-Pult-Key": "pult-k"}
CHAT, PW = "/api/agent/chat/werkbank", "/api/pult/werkbank"
FIRMA_OK = [{"da": 1}]
KOPF_OK = [{"mandant": "firma-a", "stand": "werkbank", "werkbank": None}]
GESENDET_NEIN, GESENDET_JA = [{"gesendet": False}], [{"gesendet": True}]
WUNSCH = {"szenen": [3], "wunsch": "Kürzer"}
JA = {"mandant": "firma-a", "von": "seite", "marke": "abc123"}
WEGE = [("wuensche", WUNSCH), ("ton", {"szenen": [3]})]


@pytest.fixture
def db(monkeypatch):
    f = FalscheDB()
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setenv("MARKETING_PULT_KEY", "pult-k")
    monkeypatch.setenv("MARKETING_AGENT_KEY", "agent-k")
    monkeypatch.setattr(server, "API_KEY", "")
    return f


@pytest.fixture
def c():
    return TestClient(server.app)


def _chat(c, weg, body, firma="firma-a", aid=AID, headers=AGENT):
    return c.post(f"{CHAT}/{aid}/{weg}", params={"firma": firma}, json=body, headers=headers)


def _antwort(db, erg, gesendet=GESENDET_NEIN):
    db.antworten = [FIRMA_OK, KOPF_OK, gesendet, [{"e": erg}]]


def _geschrieben(db) -> list[str]:
    return [s for s in db.sql if s.startswith("SELECT marketing.video_")]


# ─── Schluessel, Firma, Kennung ─────────────────────────────────────────


@pytest.mark.parametrize("weg, body", WEGE)
def test_ohne_oder_mit_falschem_schluessel_nichts_geschrieben(db, c, weg, body):
    for kopf in ({}, {"X-Agent-Key": "falsch"}, PULT):
        assert _chat(c, weg, body, headers=kopf).status_code == 401
    assert db.sql == []


@pytest.mark.parametrize("weg, body", WEGE)
def test_fremde_firma_404_ohne_schreiben(db, c, weg, body):
    db.antworten = [FIRMA_OK, [{**KOPF_OK[0], "mandant": "firma-b"}]]
    r = _chat(c, weg, body)
    assert r.status_code == 404 and r.json()["detail"] == "Unbekannter Auftrag" and "firma-b" not in r.text
    db.antworten = [[]]                                                      # unbekannte oder ruhende Firma
    r = _chat(c, weg, body, firma="firma-ruht")
    assert r.status_code == 404 and r.json()["detail"] == "Unbekannte Firma"
    n = len(db.sql)
    assert _chat(c, weg, body, aid="kein-uuid").status_code == 404 and len(db.sql) == n
    assert _geschrieben(db) == []


# ─── Wuensche eintragen ─────────────────────────────────────────────────


def test_wuensche_ruft_die_eine_datenbankfunktion(db, c):
    szenen = [{"nr": 3, "wunsch": "Kürzer\nDirekter", "vorher": "Kürzer"}]
    _antwort(db, {"ok": True, "szenen": szenen})
    r = _chat(c, "wuensche", {"szenen": [3], "wunsch": " Direkter "})
    assert r.status_code == 200 and r.json() == {"ok": True, "szenen": szenen}
    assert db.sql[2] == f"SELECT marketing._video_gesendet('{AID}'::uuid) AS gesendet"
    assert _geschrieben(db) == [f"SELECT marketing.video_wuensche_eintragen('{AID}'::uuid, ARRAY[3]::int[], "
                                "'Direkter', FALSE, NULL) AS e"]
    assert len(db.sql) == 4


def test_ersetzen_und_leeren_mit_bisher(db, c):
    """bisher geht ungetrimmt an die Datenbank, nur mit LF; ein leerer Wunsch mit ersetzen leert."""
    _antwort(db, {"ok": True, "szenen": [{"nr": 1, "wunsch": None, "vorher": "it's"}]})
    r = _chat(c, "wuensche", {"szenen": [1], "wunsch": "", "ersetzen": True, "bisher": "it's\r\n"})
    assert r.status_code == 200 and r.json()["szenen"][0]["vorher"] == "it's"
    assert db.sql[-1].endswith("ARRAY[1]::int[], '', TRUE, 'it''s\n') AS e")


def test_zeilenenden_gehen_als_lf_an_die_datenbank(db, c):
    """Unter Windows macht der Weg zu psql aus CRLF ein CR CR LF, die Datenbank laese zwei Umbrueche."""
    _antwort(db, {"ok": True, "szenen": []})
    assert _chat(c, "wuensche", {"szenen": [1], "wunsch": "A\r\nB\rC\nD", "ersetzen": True,
                                 "bisher": "E\r\nF\rG\nH"}).status_code == 200
    assert db.sql[-1].endswith("'A\nB\nC\nD', TRUE, 'E\nF\nG\nH') AS e")
    _antwort(db, {"ok": True, "szenen": []})                                # die Laenge zaehlt danach
    assert _chat(c, "wuensche", {"szenen": [1], "wunsch": "x\r\n" * 999 + "xx"}).status_code == 200


@pytest.mark.parametrize("body", [{"szenen": [3], "wunsch": "a\x00b"},
                                  {"szenen": [3], "wunsch": "w", "ersetzen": True, "bisher": "a\x00b"}])
def test_nullzeichen_422_ohne_schreiben(db, c, body):
    _antwort(db, {"ok": True, "szenen": []})
    assert _chat(c, "wuensche", body).status_code == 422 and _geschrieben(db) == []


@pytest.mark.parametrize("weg, rest", [("wuensche", {"wunsch": "w"}), ("ton", {})])
def test_szenen_doppelt_zaehlen_einmal(db, c, weg, rest):
    _antwort(db, {"ok": True, "szenen": [{"nr": 1}, {"nr": 3}]})
    assert _chat(c, weg, {"szenen": [3, 3, 1], **rest}).status_code == 200
    assert "ARRAY[1, 3]::int[]" in db.sql[-1]


@pytest.mark.parametrize("weg, rest", [("wuensche", {"wunsch": "w"}), ("ton", {})])
@pytest.mark.parametrize("szenen", [None, [], "3", ["3"], [0], [-1], [True], [1.5], [2 ** 31], {"3": 1}, 3])
def test_szenen_form_abgelehnt(db, c, weg, rest, szenen):
    db.antworten = [FIRMA_OK]
    r = _chat(c, weg, {"szenen": szenen, **rest})
    assert r.status_code == 422 and r.json()["detail"] == "szenen muss eine Liste von Szenennummern sein."
    assert len(db.sql) == 1 and "marketing.mandanten" in db.sql[0]          # nur die Firma, kein SQL zum Video


def test_ueber_2000_zeichen_abgelehnt_nicht_gekuerzt(db, c):
    db.antworten = [FIRMA_OK]
    r = _chat(c, "wuensche", {"szenen": [3], "wunsch": "x" * 2001})
    assert r.status_code == 422 and "2000" in r.json()["detail"] and _geschrieben(db) == []
    _antwort(db, {"ok": True, "szenen": []})
    assert _chat(c, "wuensche", {"szenen": [3], "wunsch": "x" * 2000}).status_code == 200
    assert f"'{'x' * 2000}'" in db.sql[-1]


@pytest.mark.parametrize("weg, body", [
    ("wuensche", {"szenen": [3]}), ("wuensche", {"szenen": [3], "ersetzen": True}),       # ohne wunsch nie leeren
    ("wuensche", {"szenen": [3], "wunsch": 5}), ("wuensche", {**WUNSCH, "ersetzen": "false"}),
    ("wuensche", {**WUNSCH, "ersetzen": 1}), ("wuensche", {**WUNSCH, "bisher": ["x"]}),
    ("ton", {"szenen": [3], "zuruecknehmen": "nein"})])
def test_falsche_form_422_ohne_schreiben(db, c, weg, body):
    db.antworten = [FIRMA_OK]
    assert _chat(c, weg, body).status_code == 422 and len(db.sql) == 1


@pytest.mark.parametrize("grund, satz", [
    ("bisher", "Nicht eingetragen: Gespeichert ist ein anderer Text als angegeben. Zeig ihn ganz und frag, was weg "
               "soll."),
    ("zu_lang", "Nicht eingetragen: Mit dem gespeicherten Wunsch zusammen wären es mehr als 2000 Zeichen.")])
def test_bisher_und_zu_lang_liefern_den_ganzen_inhalt(db, c, grund, satz):
    szenen = [{"nr": 1, "wunsch": "y" * 2000}, {"nr": 3, "wunsch": None}]
    _antwort(db, {"ok": False, "grund": grund, "szenen": szenen})
    r = _chat(c, "wuensche", WUNSCH)
    assert r.status_code == 200 and r.json() == {"ok": False, "grund": satz, "szenen": szenen}


# ─── Nur Ton neu vormerken ──────────────────────────────────────────────


@pytest.mark.parametrize("body, an", [({"szenen": [2]}, "TRUE"), ({"szenen": [2], "zuruecknehmen": False}, "TRUE"),
                                      ({"szenen": [2], "zuruecknehmen": True}, "FALSE")])
def test_ton_vormerken_und_zuruecknehmen(db, c, body, an):
    _antwort(db, {"ok": True, "szenen": [{"nr": 2}]})
    r = _chat(c, "ton", body)
    assert r.status_code == 200 and r.json() == {"ok": True, "szenen": [{"nr": 2}]}
    assert _geschrieben(db) == [f"SELECT marketing.video_ton_vormerken('{AID}'::uuid, ARRAY[2]::int[], {an}) AS e"]


# ─── Ablehnungen mit Satz ───────────────────────────────────────────────


@pytest.mark.parametrize("weg, body", WEGE)
def test_gesendet_409_mit_dem_satz_der_seite(db, c, weg, body):
    _antwort(db, {"ok": True, "szenen": []}, GESENDET_JA)
    r = _chat(c, weg, body)
    assert r.status_code == 409 and r.json()["detail"] == werkbank.GESENDET_SATZ and _geschrieben(db) == []


@pytest.mark.parametrize("weg, grund, szenen, code, satz", [
    ("wuensche", "zu", [], 409, "Dieses Video ist beendet und lässt sich nicht mehr ändern."),
    ("ton", "zu", [], 409, "Dieses Video ist beendet und lässt sich nicht mehr ändern."),
    ("wuensche", "leer", [], 422, "Der Wunsch ist leer."),
    ("wuensche", "szene", [{"nr": 8, "wunsch": None}, {"nr": 9, "wunsch": None}], 422,
     "Diese Szene gibt es in dem Video nicht: 8, 9."),
    ("ton", "szene", [{"nr": 9}], 422, "Diese Szene gibt es in dem Video nicht: 9."),
    ("ton", "nicht_fertig", [{"nr": 2}, {"nr": 4}], 422,
     "Nur Ton neu geht nur bei einer fertigen Szene ohne Fehler. Gerade nicht bei: 2, 4.")])
def test_ablehnung_mit_satz(db, c, weg, grund, szenen, code, satz):
    _antwort(db, {"ok": False, "grund": grund, "szenen": szenen})
    r = _chat(c, weg, dict(WEGE)[weg])
    assert r.status_code == code and r.json()["detail"] == satz


@pytest.mark.parametrize("weg, body", WEGE)
def test_unbekannte_antwort_ist_kein_erfolg(db, c, weg, body):
    for erg in (None, {}, {"ok": False, "grund": "neu", "szenen": []}):
        _antwort(db, erg)
        assert _chat(c, weg, body).status_code == 503


# ─── Reel (Kurzform, 119): Wünsche nur über das Konzept ─────────────────


def test_reel_wunsch_aus_dem_chat_gesperrt_ton_erlaubt(db, c):
    db.antworten = [FIRMA_OK, [{**KOPF_OK[0], "form": "kurz"}]]
    r = _chat(c, "wuensche", WUNSCH)
    assert r.status_code == 409 and r.json()["detail"] == REEL_SATZ and _geschrieben(db) == []
    db.antworten = [FIRMA_OK, [{**KOPF_OK[0], "form": "kurz"}], GESENDET_NEIN, [{"e": {"ok": True, "szenen": []}}]]
    assert _chat(c, "ton", {"szenen": [3]}).status_code == 200


def test_reel_wunsch_sperre_ohne_weitere_abfrage_und_fremde_firma_zuerst(db, c):
    """Die Sperre liest nur den Kopf (keine Abfrage nach dem Gesendet-Stand); eine fremde Firma bleibt 404."""
    db.antworten = [FIRMA_OK, [{**KOPF_OK[0], "form": "kurz"}]]
    assert _chat(c, "wuensche", WUNSCH).status_code == 409 and len(db.sql) == 2
    db.sql.clear()
    db.antworten = [FIRMA_OK, [{**KOPF_OK[0], "form": "kurz", "mandant": "firma-b"}]]
    r = _chat(c, "wuensche", WUNSCH)
    assert r.status_code == 404 and r.json()["detail"] == "Unbekannter Auftrag" and REEL_SATZ not in r.text


@pytest.mark.parametrize("form", [None, "lang"])
def test_lange_form_wunsch_aus_dem_chat_unveraendert(db, c, form):
    _antwort(db, {"ok": True, "szenen": []})
    db.antworten[1] = [{**KOPF_OK[0], "form": form}]
    assert _chat(c, "wuensche", WUNSCH).status_code == 200 and len(db.sql) == 4 and len(_geschrieben(db)) == 1


# ─── Vorgemerktes lesen, Ja ─────────────────────────────────────────────


def test_vorgemerkt_gibt_das_json_der_datenbank(db, c):
    v = {"marke": "abc123", "gesendet": False, "szenen": [{"nr": 1, "kurz": "K", "wunsch": "w", "ton": False}],
         "alle": [{"nr": 1, "wunsch": "w"}, {"nr": 2, "wunsch": None}]}
    db.antworten = [KOPF_OK, [{"v": v}]]
    r = c.get(f"{PW}/{AID}/vorgemerkt", params={"mandant": "firma-a"}, headers=PULT)
    assert r.status_code == 200 and r.json() == v
    assert db.sql[-1] == f"SELECT marketing.video_vorgemerkt('{AID}'::uuid) AS v"
    db.antworten = [KOPF_OK, [{"v": None}]]
    r = c.get(f"{PW}/{AID}/vorgemerkt", params={"mandant": "firma-a"}, headers=PULT)
    assert r.status_code == 404 and r.json()["detail"] == "Der Auftrag hat noch kein Werk"


def test_vorgemerkt_nennt_wuensche_mit_lf(db, c):
    v = {"marke": "m", "gesendet": False, "szenen": [{"nr": 1, "kurz": "K", "wunsch": "A\r\nB", "ton": False},
                                                     {"nr": 2, "kurz": "K", "wunsch": None, "ton": True}],
         "alle": [{"nr": 1, "wunsch": "A\r\nB"}, {"nr": 2, "wunsch": None}]}
    db.antworten = [KOPF_OK, [{"v": v}]]
    r = c.get(f"{PW}/{AID}/vorgemerkt", params={"mandant": "firma-a"}, headers=PULT).json()
    assert [s["wunsch"] for s in r["szenen"]] == [s["wunsch"] for s in r["alle"]] == ["A\nB", None]


def test_anwenden_mit_marke(db, c):
    db.antworten = [KOPF_OK, GESENDET_NEIN, [{"e": {"ok": True, "szenen": 2}}]]
    r = c.post(f"{PW}/{AID}/vorgemerkt/anwenden", json=JA, headers=PULT)
    assert r.status_code == 200 and r.json() == {"ok": True, "szenen": 2}
    assert _geschrieben(db) == [f"SELECT marketing.video_vorgemerkt_anwenden('{AID}'::uuid, 'abc123') AS e"]


@pytest.mark.parametrize("grund", ["geaendert", "leer", "belegt"])
def test_anwenden_gibt_geaendert_weiter(db, c, grund):
    db.antworten = [KOPF_OK, GESENDET_NEIN, [{"e": {"ok": False, "grund": grund}}]]
    r = c.post(f"{PW}/{AID}/vorgemerkt/anwenden", json=JA, headers=PULT)
    assert r.status_code == 200 and r.json() == {"ok": False, "grund": grund}


def test_anwenden_zu_oder_gesendet_409(db, c):
    db.antworten = [KOPF_OK, GESENDET_NEIN, [{"e": {"ok": False, "grund": "zu"}}]]
    r = c.post(f"{PW}/{AID}/vorgemerkt/anwenden", json=JA, headers=PULT)
    assert r.status_code == 409 and r.json()["detail"] == werkbank.BEENDET_SATZ
    db.sql.clear()
    db.antworten = [KOPF_OK, GESENDET_JA]
    r = c.post(f"{PW}/{AID}/vorgemerkt/anwenden", json=JA, headers=PULT)
    assert r.status_code == 409 and r.json()["detail"] == werkbank.GESENDET_SATZ and _geschrieben(db) == []


def test_anwenden_ohne_marke_oder_von_422(db, c):
    for koerper in ({**JA, "marke": ""}, {**JA, "marke": None}, {**JA, "marke": 5}, {**JA, "von": ""}):
        assert c.post(f"{PW}/{AID}/vorgemerkt/anwenden", json=koerper, headers=PULT).status_code == 422
    assert db.sql == []


def test_anwenden_nullzeichen_in_der_marke_422(db, c):
    db.antworten = [KOPF_OK, GESENDET_NEIN]
    r = c.post(f"{PW}/{AID}/vorgemerkt/anwenden", json={**JA, "marke": "a\x00b"}, headers=PULT)
    assert r.status_code == 422 and _geschrieben(db) == []


def test_vorgemerkt_fremde_firma_404(db, c):
    db.antworten = [KOPF_OK, KOPF_OK]
    assert c.get(f"{PW}/{AID}/vorgemerkt", params={"mandant": "firma-b"}, headers=PULT).status_code == 404
    assert c.post(f"{PW}/{AID}/vorgemerkt/anwenden", json={**JA, "mandant": "firma-b"},
                  headers=PULT).status_code == 404
    assert _geschrieben(db) == [] and len(db.sql) == 2


def test_agenten_schluessel_oeffnet_vorgemerkt_nicht(db, c):
    for kopf in (AGENT, {"X-Pult-Key": "agent-k"}):
        assert c.get(f"{PW}/{AID}/vorgemerkt", params={"mandant": "firma-a"}, headers=kopf).status_code == 401
        assert c.post(f"{PW}/{AID}/vorgemerkt/anwenden", json=JA, headers=kopf).status_code == 401
    assert _chat(c, "vorgemerkt/anwenden", JA).status_code == 404          # im Chat gibt es den Weg nicht
    assert db.sql == []


# ─── Dieselben Wege gegen ein echtes Postgres ───────────────────────────


@pytest.fixture
def werk(pg, monkeypatch):  # noqa: F811
    """Kennung eines eigenen Werks mit drei fertigen Szenen; nur _run_psql zeigt auf das Wegwerf-Postgres. Wie
    subprocess mit text=True unter Windows macht es aus jedem LF ein CRLF."""
    pg.ausfuehren("INSERT INTO marketing.mandanten (id, name, aktiv) VALUES ('firma-a', 'Firma A', true) "
                  "ON CONFLICT DO NOTHING;\n"
                  + HILFEN_SQL + _werk("w", f"chat118-{uuid.uuid4()}", 3)          # Tagesgrenze je Laden
                  + f"UPDATE auftrag.auftraege SET mandant = 'firma-a' WHERE id = {_a('w')};\n"
                    f"UPDATE marketing.video_werke SET mandant = 'firma-a' WHERE auftrag = {_a('w')};")
    monkeypatch.setattr(_db, "_run_psql", lambda sql, container, streng=False: pg.ausfuehren(
        "\\pset tuples_only on\n\\pset format unaligned\n" + sql.replace("\n", "\r\n") + ";"))
    monkeypatch.setenv("MARKETING_PULT_KEY", "pult-k")
    monkeypatch.setenv("MARKETING_AGENT_KEY", "agent-k")
    monkeypatch.setattr(server, "API_KEY", "")
    return _db.query_one("SELECT id FROM auftrag.auftraege WHERE mandant = 'firma-a' ORDER BY angelegt DESC LIMIT 1",
                         streng=True)["id"]


@_OHNE_PG
@pytest.mark.parametrize("getippt", ["A\nB", "A\r\nB"])
def test_gelesener_mehrzeiliger_entwurf_gilt_als_bisher(werk, c, getippt):
    """Auf der Seite gespeichert, im Chat gelesen, woertlich als bisher zurueck: das ist der gespeicherte Text."""
    r = c.post(f"{PW}/{werk}/szene/1/wunsch-entwurf", json={**JA, "text": getippt}, headers=PULT)
    assert r.status_code == 200
    gelesen = c.get(f"{CHAT}/{werk}", params={"firma": "firma-a"}, headers=AGENT).json()["werk"]["szenen"][0]
    vorgemerkt = c.get(f"{PW}/{werk}/vorgemerkt", params={"mandant": "firma-a"}, headers=PULT).json()
    bisher = gelesen["wunsch_entwurf"]
    r = _chat(c, "wuensche", {"szenen": [1], "wunsch": "C\r\nD", "ersetzen": True, "bisher": bisher}, aid=werk)
    assert r.json() == {"ok": True, "szenen": [{"nr": 1, "wunsch": "C\nD", "vorher": bisher}]}
    assert vorgemerkt["szenen"][0]["wunsch"] == vorgemerkt["alle"][0]["wunsch"] == bisher


@_OHNE_PG
def test_wege_gegen_wegwerf_postgres(werk, pg, c):  # noqa: F811
    """Eintragen, vormerken, lesen, anwenden durch die ganze API."""
    aid, pfad = werk, f"{PW}/{werk}/vorgemerkt"

    def ruf(weg, body):
        return _chat(c, weg, body, aid=aid)

    def lesen():
        return c.get(pfad, params={"mandant": "firma-a"}, headers=PULT).json()

    text = "Größer: 'so' \\ und\nzweite Zeile"
    assert ruf("wuensche", {"szenen": [1, 2], "wunsch": text}).json() == {
        "ok": True, "szenen": [{"nr": n, "wunsch": text, "vorher": None} for n in (1, 2)]}
    assert ruf("wuensche", {"szenen": [2], "wunsch": "", "ersetzen": True, "bisher": "anders"}).json() == {
        "ok": False, "grund": werkbank.BISHER_SATZ, "szenen": [{"nr": 2, "wunsch": text}]}
    assert ruf("wuensche", {"szenen": [2], "wunsch": "", "ersetzen": True, "bisher": text}).json()["ok"] is True
    assert ruf("wuensche", {"szenen": [1], "wunsch": "x" * 1990}).json()["grund"] == werkbank.ZU_LANG_SATZ
    assert ruf("wuensche", {"szenen": [1], "wunsch": " "}).json()["detail"] == werkbank.LEER_SATZ
    assert ruf("ton", {"szenen": [3, 9]}).json()["detail"] == "Diese Szene gibt es in dem Video nicht: 9."
    alt = lesen()
    assert ruf("ton", {"szenen": [3]}).json() == {"ok": True, "szenen": [{"nr": 3}]}
    neu = lesen()
    assert [(s["nr"], s["wunsch"], s["ton"]) for s in neu["szenen"]] == [(1, text, False), (3, None, True)]

    def ja(marke):
        return c.post(f"{pfad}/anwenden", json={**JA, "marke": marke}, headers=PULT).json()
    assert ja(alt["marke"]) == {"ok": False, "grund": "geaendert"} and lesen() == neu
    assert ja(neu["marke"]) == {"ok": True, "szenen": 2}
    assert ja(neu["marke"]) == {"ok": False, "grund": "leer"}
    danach = c.get(f"{CHAT}/{aid}", params={"firma": "firma-a"}, headers=AGENT).json()["werk"]
    assert [s["stand"] for s in danach["szenen"]] == ["geplant", "fertig", "text_ok"] and danach["in_arbeit"] is True
    pg.ausfuehren("UPDATE auftrag.auftraege SET stand = 'abgebrochen' WHERE mandant = 'firma-a';")
    r = ruf("wuensche", WUNSCH)
    assert r.status_code == 409 and r.json()["detail"] == werkbank.BEENDET_SATZ
