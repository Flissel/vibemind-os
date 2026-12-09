"""Kampagnen (28.10.2026, Migration 095) ohne echte DB - FalscheDB wie test_plan_api."""
import pytest
from fastapi.testclient import TestClient

from spaces.marketing.api import server
from spaces.marketing.sync import _db
from spaces.marketing.tests.test_bilder_api import FalschePsql
from spaces.marketing.tests.test_pult_api import FalscheDB

KID = "0123abcd-3333-3333-3333-333333333333"
PK, AK = "pult-k", "api-k"
P, A = {"X-Pult-Key": PK}, {"X-API-Key": AK}


@pytest.fixture
def db(monkeypatch):
    f = FalscheDB()
    f.psql = FalschePsql(f)
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setattr(_db, "_run_psql", f.psql)
    monkeypatch.setenv("MARKETING_PULT_KEY", PK)
    monkeypatch.setattr(server, "API_KEY", AK)
    return f


@pytest.fixture
def c():
    return TestClient(server.app)


def test_pult_lesen_mit_beitraegen(db, c):
    db.antworten = [[{"id": KID, "name": "Herbst", "zielgruppe": "sales", "status": "geplant"}],
                    [{"id": "p1", "kampagne": KID, "titel": "Auftakt", "status": "vorschlag"}]]
    r = c.get("/api/pult/kampagnen?mandant=vibemind", headers=P)
    assert r.status_code == 200
    k = r.json()["kampagnen"][0]
    assert k["name"] == "Herbst" and k["beitraege"][0]["titel"] == "Auftakt"
    assert "marketing.kampagnen" in db.sql[0] and "'vibemind'" in db.sql[0]


def test_pult_anlegen(db, c):
    db.antworten = [[{"id": KID}]]
    r = c.post("/api/pult/kampagnen", headers=P, json={
        "mandant": "vibemind", "name": "Herbst", "ziel": "bAV-Termine", "zielgruppe": "verteiler",
        "von": "2026-11-01", "bis": "2026-11-30", "von_wer": "Felix"})
    assert r.status_code == 200 and r.json() == {"id": KID, "status": "in_planung"}
    assert "marketing.kampagne_anlegen(" in db.sql[0] and "'verteiler'" in db.sql[0]


@pytest.mark.parametrize("koerper, grund", [
    ({"mandant": "vibemind", "name": "H", "zielgruppe": "alle", "von": "2026-11-01", "bis": "2026-11-30"}, "zielgruppe"),
    ({"mandant": "vibemind", "name": "", "zielgruppe": "sales", "von": "2026-11-01", "bis": "2026-11-30"}, "name"),
    ({"mandant": "vibemind", "name": "H", "zielgruppe": "sales", "von": "1.11.", "bis": "2026-11-30"}, "von"),
])
def test_pult_anlegen_formen(db, c, koerper, grund):
    r = c.post("/api/pult/kampagnen", headers=P, json=koerper)
    assert r.status_code == 422 and grund in r.json()["detail"].lower()
    assert not db.sql


def test_agent_offen_beitrag_geplant(db, c):
    db.antworten = [[{"id": KID, "status": "in_planung"}], []]
    r = c.get("/api/plan/kampagnen", headers=A)
    assert r.status_code == 200 and r.json()["kampagnen"][0]["id"] == KID
    db.antworten = [[{"id": "p2"}]]
    r = c.post(f"/api/plan/kampagnen/{KID}/beitrag", headers=A,
               json={"datum": "2026-11-05", "art": "post", "titel": "Teaser"})
    assert r.status_code == 200 and r.json() == {"id": "p2", "status": "vorschlag"}
    assert "marketing.kampagne_beitrag(" in db.sql[-1] and "'agent'" in db.sql[-1]
    db.antworten = [[{"s": "vorschlag"}]]
    r = c.post(f"/api/plan/kampagnen/{KID}/geplant", headers=A)
    assert r.json() == {"status": "vorschlag"}
    assert "marketing.kampagne_planung_fertig(" in db.sql[-1] and "kampagne_status" not in db.sql[-1]


def test_ohne_schluessel(db, c):
    assert c.get("/api/pult/kampagnen?mandant=vibemind").status_code == 401
    assert c.get("/api/plan/kampagnen").status_code == 401


# --- Kampagnenplan Stufe 1 (08.12.2026, Migration 103) ------------------------------------------------------------

def _argumente(sql: str, funktion: str) -> list[str]:
    """Argumente eines DB-Aufrufs im SQL, an Kommas der obersten Ebene getrennt (Text in '...' und ARRAY[...]
    bleiben ganz) - so prueft der Test die Stelle jedes Arguments, nicht nur, ob ein Wert irgendwo steht."""
    rest = sql[sql.index(f"marketing.{funktion}(") + len(f"marketing.{funktion}("):]
    teile, aktuell, tiefe, im_text, i = [], "", 0, False, 0
    while i < len(rest):
        z = rest[i]
        if im_text:
            aktuell += z
            if z == "'" and rest[i + 1:i + 2] == "'":
                aktuell += "'"
                i += 1
            elif z == "'":
                im_text = False
        elif z == "'":
            im_text, aktuell = True, aktuell + z
        elif z in "([":
            tiefe, aktuell = tiefe + 1, aktuell + z
        elif z in ")]" and tiefe == 0:
            teile.append(aktuell.strip())
            return teile
        elif z in ")]":
            tiefe, aktuell = tiefe - 1, aktuell + z
        elif z == "," and tiefe == 0:
            teile.append(aktuell.strip())
            aktuell = ""
        else:
            aktuell += z
        i += 1
    raise AssertionError("Aufruf nicht geschlossen")


def _ablehnung(satz: str) -> Exception:
    return RuntimeError(f"psql: ERROR:  {satz}\nCONTEXT: PL/pgSQL")


VORSCHLAG = {"firma": "beispiel", "name": "Winteraktion", "wunsch": "Etwas fuer den Winter",
             "von": "2026-12-01", "bis": "2026-12-24", "zielgruppe": "sales"}


def test_konstanten():
    from spaces.marketing.api import kampagnen
    assert kampagnen.STATUS == ("in_planung", "vorschlag", "geplant", "laeuft", "abgeschlossen", "abgesagt")
    assert kampagnen.WAHLEN == ("bestaetigen", "ablehnen", "neu_planen")
    assert (kampagnen.KERN_MAX, kampagnen.ANLASS_MAX, kampagnen.WUNSCH_MAX) == (500, 300, 1000)
    for spalte in ("kernbotschaft", "anlass", "kanaele", "wunsch"):
        assert spalte in kampagnen._SPALTEN


@pytest.mark.parametrize("pfad", ["/api/plan/kampagnen/{kid}/geplant", "/api/plan/kampagnen/{kid}/ausschreiben"])
def test_agent_zu_spaet_409(db, c, pfad):
    db.fehler = [_ablehnung("Kampagne ist nicht in Planung")]
    r = c.post(pfad.format(kid=KID), headers=A, json={"kernbotschaft": "Neu"})
    assert r.status_code == 409 and r.json()["detail"] == "Kampagne ist nicht in Planung"


def test_pult_entscheiden_stand_409(db, c):
    db.antworten = [[{"id": KID}]]
    db.fehler = [None, _ablehnung("Kampagne ist abgeschlossen oder abgesagt")]
    r = c.post(f"/api/pult/kampagnen/{KID}/entscheiden", headers=P,
               json={"mandant": "beispiel", "wahl": "bestaetigen"})
    assert r.status_code == 409 and r.json()["detail"] == "Kampagne ist abgeschlossen oder abgesagt"


@pytest.mark.parametrize("pfad, kopf, koerper, lesen", [
    ("/api/plan/kampagnen/{kid}/beitrag", A, {"datum": "2026-12-05", "art": "post", "titel": "Teaser"}, False),
    ("/api/pult/kampagnen/{kid}", P, {"mandant": "beispiel", "anlass": "Winter"}, True),
])
def test_stand_der_kampagne_ist_ueberall_409(db, c, pfad, kopf, koerper, lesen):
    """B7: "Kampagne ist ..." gibt auch beim Beitrag des Agenten und beim Aendern im Pult 409, andere Saetze 422."""
    db.antworten = [[{"id": KID}]] if lesen else []
    db.fehler = ([None] if lesen else []) + [_ablehnung("Kampagne ist abgeschlossen oder abgesagt")]
    r = c.post(pfad.format(kid=KID), headers=kopf, json=koerper)
    assert r.status_code == 409 and r.json()["detail"] == "Kampagne ist abgeschlossen oder abgesagt"
    db.antworten = [[{"id": KID}]] if lesen else []
    db.fehler = ([None] if lesen else []) + [_ablehnung("Datum liegt in der Vergangenheit")]
    r = c.post(pfad.format(kid=KID), headers=kopf, json=koerper)
    assert r.status_code == 422 and r.json()["detail"] == "Datum liegt in der Vergangenheit"


def test_andere_ablehnung_bleibt_422(db, c):
    db.fehler = [_ablehnung("Kanal unbekannt")]
    r = c.post(f"/api/plan/kampagnen/{KID}/ausschreiben", headers=A, json={"kernbotschaft": "Neu"})
    assert r.status_code == 422 and r.json()["detail"] == "Kanal unbekannt"
    db.fehler = [_ablehnung("Kampagne unbekannt")]
    r = c.post(f"/api/plan/kampagnen/{KID}/geplant", headers=A)
    assert r.status_code == 422 and r.json()["detail"] == "Kampagne unbekannt"


def test_agent_lesen_stand(db, c):
    r = c.get("/api/plan/kampagnen", headers=A)
    assert r.status_code == 200 and "status = 'in_planung'" in db.sql[0]
    r = c.get("/api/plan/kampagnen?status=vorschlag", headers=A)
    assert r.status_code == 200 and "status = 'vorschlag'" in db.sql[-1]
    anzahl = len(db.sql)
    assert c.get("/api/plan/kampagnen?status=egal", headers=A).status_code == 422
    assert len(db.sql) == anzahl


def test_agent_lesen_firma(db, c):
    r = c.get("/api/plan/kampagnen?firma=beispiel", headers=A)
    assert r.status_code == 200 and "mandant = 'beispiel'" in db.sql[0]
    c.get("/api/plan/kampagnen", headers=A)
    assert "mandant =" not in db.sql[-1]
    assert c.get("/api/plan/kampagnen?firma=Kein Name", headers=A).status_code == 422


@pytest.mark.parametrize("kanaele", [["newsletter", "video"], "newsletter, video"])
def test_agent_vorschlagen(db, c, kanaele):
    db.antworten = [[{"id": KID}]]
    r = c.post("/api/plan/kampagnen", headers=A, json={
        **VORSCHLAG, "kanaele": kanaele, "kernbotschaft": "Wir sind's", "anlass": "Winter", "ziel": "Termine",
        "stufen": "contacted,replied", "art": "firma"})
    assert r.status_code == 200 and r.json() == {"id": KID, "status": "in_planung"}
    a = _argumente(db.sql[0], "kampagne_vorschlagen")
    assert a == ["'beispiel'", "'Winteraktion'", "'Termine'", "'sales'",
                 """'{"stufen": ["contacted", "replied"], "art": "firma"}'::jsonb""",
                 "'2026-12-01'::date", "'2026-12-24'::date", "'Wir sind''s'", "'Winter'",
                 "ARRAY['newsletter', 'video']::text[]", "'Etwas fuer den Winter'", "'agent'"]


def test_agent_vorschlagen_filter_nur_bei_sales(db, c):
    db.antworten = [[{"id": KID}]]
    r = c.post("/api/plan/kampagnen", headers=A, json={
        **VORSCHLAG, "zielgruppe": "verteiler", "stufen": "contacted", "art": "person"})
    assert r.status_code == 200
    a = _argumente(db.sql[0], "kampagne_vorschlagen")
    assert a[4] == "'{}'::jsonb" and a[9] == "ARRAY[]::text[]" and a[7:9] == ["''", "''"]


@pytest.mark.parametrize("zusatz, grund", [
    ({"kanaele": ["newsletter", "fax"]}, "kanaele"),
    ({"kanaele": "post, post"}, "kanaele"),
    ({"kanaele": ["newsletter", "post", "podcast", "video", "aktion", "sales", "sonstiges", "post"]}, "kanaele"),
    ({"stufen": "contacted,irgendwas"}, "stufen"),
    ({"art": "verein"}, "art"),
    ({"kernbotschaft": "x" * 501}, "kernbotschaft"),
    ({"wunsch": "x" * 1001}, "wunsch"),
    ({"name": ""}, "name"),
    ({"name": "x" * 121}, "name"),
    ({"ziel": "x" * 2001}, "ziel"),
    ({"zielgruppe": "alle"}, "zielgruppe"),
    ({"firma": "Kein Name"}, "firma"),
    ({"von": "1.12."}, "von"),
])
def test_agent_vorschlagen_formen(db, c, zusatz, grund):
    r = c.post("/api/plan/kampagnen", headers=A, json={**VORSCHLAG, **zusatz})
    assert r.status_code == 422 and grund in r.json()["detail"].lower()
    assert not db.sql


def test_agent_ausschreiben(db, c):
    db.antworten = [[{"s": "in_planung"}]]
    r = c.post(f"/api/plan/kampagnen/{KID}/ausschreiben", headers=A, json={
        "kernbotschaft": "Wir sind's", "anlass": "Winter", "kanaele": "newsletter", "ziel": "Termine",
        "stufen": ["contacted"], "name": "Andere Aktion", "zielgruppe": "verteiler", "von": "2026-01-01",
        "bis": "2026-01-31"})
    assert r.status_code == 200 and r.json() == {"status": "in_planung"}
    a = _argumente(db.sql[0], "kampagne_aendern")
    assert a == [f"'{KID}'::uuid", "NULL", "'Termine'", "'Wir sind''s'", "'Winter'",
                 "ARRAY['newsletter']::text[]", "NULL", """'{"stufen": ["contacted"]}'::jsonb""",
                 "NULL", "NULL", "true"]


def test_agent_ausschreiben_formen(db, c):
    for koerper in ({"kernbotschaft": "x" * 501}, {"anlass": "x" * 301}, {"kanaele": ["fax"]},
                    {"ziel": "x" * 2001}, {"art": "verein"}):
        r = c.post(f"/api/plan/kampagnen/{KID}/ausschreiben", headers=A, json=koerper)
        assert r.status_code == 422
    assert not db.sql


def test_pult_aendern(db, c):
    db.antworten = [[{"id": KID, "mandant": "beispiel"}], [{"s": "vorschlag"}]]
    r = c.post(f"/api/pult/kampagnen/{KID}", headers=P, json={"mandant": "beispiel", "name": "Winteraktion"})
    assert r.status_code == 200 and r.json() == {"status": "vorschlag"}
    assert "mandant = 'beispiel'" in db.sql[0]
    a = _argumente(db.sql[1], "kampagne_aendern")
    assert a == [f"'{KID}'::uuid", "'Winteraktion'", "NULL", "NULL", "NULL", "NULL", "NULL", "NULL",
                 "NULL", "NULL", "false"]


def test_pult_aendern_alle_felder(db, c):
    db.antworten = [[{"id": KID}], [{"s": "geplant"}]]
    r = c.post(f"/api/pult/kampagnen/{KID}", headers=P, json={
        "mandant": "beispiel", "name": "Winteraktion", "ziel": "Termine", "kernbotschaft": "Kern",
        "anlass": "Winter", "kanaele": [], "zielgruppe": "sales", "stufen": "replied", "art": "alle",
        "von": "2026-12-01", "bis": "2026-12-24"})
    assert r.status_code == 200
    a = _argumente(db.sql[1], "kampagne_aendern")
    assert a == [f"'{KID}'::uuid", "'Winteraktion'", "'Termine'", "'Kern'", "'Winter'", "ARRAY[]::text[]",
                 "'sales'", """'{"stufen": ["replied"], "art": "alle"}'::jsonb""", "'2026-12-01'::date",
                 "'2026-12-24'::date", "false"]


def test_pult_aendern_stufen_allein(db, c):
    """Review Focus 2: ohne zielgruppe nur die genannten Schluessel - fremde Schluessel fuehrt die DB zusammen."""
    db.antworten = [[{"id": KID}], [{"s": "geplant"}]]
    c.post(f"/api/pult/kampagnen/{KID}", headers=P, json={"mandant": "beispiel", "stufen": ["contacted"]})
    assert _argumente(db.sql[1], "kampagne_aendern")[6:8] == ["NULL", """'{"stufen": ["contacted"]}'::jsonb"""]
    db.antworten = [[{"id": KID}], [{"s": "geplant"}]]
    c.post(f"/api/pult/kampagnen/{KID}", headers=P, json={"mandant": "beispiel", "art": "person"})
    assert _argumente(db.sql[-1], "kampagne_aendern")[7] == """'{"art": "person"}'::jsonb"""


def test_pult_aendern_fremder_mandant(db, c):
    db.antworten = [[]]
    r = c.post(f"/api/pult/kampagnen/{KID}", headers=P, json={"mandant": "probe_103", "name": "Winteraktion"})
    assert r.status_code == 404
    assert len(db.sql) == 1 and "kampagne_aendern" not in db.sql[0]


def test_pult_aendern_formen(db, c):
    for koerper in ({"name": "x"}, {"mandant": "beispiel", "name": ""}, {"mandant": "beispiel", "ziel": "x" * 2001},
                    {"mandant": "beispiel", "kanaele": ["post", "post"]}, {"mandant": "beispiel", "von": "1.12."},
                    {"mandant": "beispiel", "zielgruppe": "alle"}, {"mandant": "beispiel", "stufen": "egal"}):
        assert c.post(f"/api/pult/kampagnen/{KID}", headers=P, json=koerper).status_code == 422
    assert not db.sql


def test_pult_entscheiden(db, c):
    db.antworten = [[{"id": KID}], [{"e": {"status": "in_planung", "bestaetigt": 0, "abgesagt": 2}}]]
    r = c.post(f"/api/pult/kampagnen/{KID}/entscheiden", headers=P,
               json={"mandant": "beispiel", "wahl": "neu_planen", "wunsch": "Mehr Video"})
    assert r.status_code == 200 and r.json() == {"status": "in_planung", "bestaetigt": 0, "abgesagt": 2}
    assert _argumente(db.sql[1], "kampagne_entscheiden") == [f"'{KID}'::uuid", "'neu_planen'", "'Mehr Video'"]
    db.antworten = [[{"id": KID}], [{"e": {"status": "geplant", "bestaetigt": 3, "abgesagt": 0}}]]
    r = c.post(f"/api/pult/kampagnen/{KID}/entscheiden", headers=P,
               json={"mandant": "beispiel", "wahl": "bestaetigen", "wunsch": "bleibt weg"})
    assert r.json()["bestaetigt"] == 3
    assert _argumente(db.sql[-1], "kampagne_entscheiden") == [f"'{KID}'::uuid", "'bestaetigen'", "NULL"]


def test_pult_entscheiden_formen_und_fremd(db, c):
    for koerper in ({"mandant": "beispiel", "wahl": "vielleicht"}, {"wahl": "ablehnen"},
                    {"mandant": "beispiel", "wahl": "neu_planen", "wunsch": "x" * 1001}):
        assert c.post(f"/api/pult/kampagnen/{KID}/entscheiden", headers=P, json=koerper).status_code == 422
    assert not db.sql
    db.antworten = [[]]
    r = c.post(f"/api/pult/kampagnen/{KID}/entscheiden", headers=P, json={"mandant": "probe_103", "wahl": "ablehnen"})
    assert r.status_code == 404 and len(db.sql) == 1 and "kampagne_entscheiden" not in db.sql[0]


def test_pult_eine(db, c):
    db.antworten = [[{"id": KID, "mandant": "beispiel", "name": "Winteraktion"}],
                    [{"id": "p1", "kampagne": KID, "titel": "Auftakt"}]]
    r = c.get(f"/api/pult/kampagnen/{KID}?mandant=beispiel", headers=P)
    assert r.status_code == 200
    k = r.json()["kampagne"]
    assert k["name"] == "Winteraktion" and k["beitraege"][0]["titel"] == "Auftakt"
    assert f"id = '{KID}'::uuid" in db.sql[0] and "mandant = 'beispiel'" in db.sql[0]
    db.antworten = [[]]
    assert c.get(f"/api/pult/kampagnen/{KID}?mandant=probe_103", headers=P).status_code == 404
    assert c.get("/api/pult/kampagnen/kaputt?mandant=beispiel", headers=P).status_code == 404


def test_zielgruppe_vor_kid(db, c, monkeypatch):
    monkeypatch.setenv("MARKETING_FAKTEN_SCHEMAS", "beispiel:probe_103")
    db.antworten = [[{"f": {"kontakte": 5, "newsletter_hoechstens": 2}}]]
    r = c.get("/api/pult/kampagnen/zielgruppe?mandant=beispiel&stufen=contacted", headers=P)
    assert r.status_code == 200 and r.json() == {"kontakte": 5, "newsletter_hoechstens": 2, "ohne_einwilligung": 3}
    assert "probe_103.leads" in db.sql[0] and "'contacted'" in db.sql[0]
    db.antworten = [[{"f": {"kontakte": 4, "newsletter_hoechstens": 4}}]]
    r = c.get("/api/plan/kampagnen/zielgruppe?firma=beispiel&stufen=contacted,replied&art=person", headers=A)
    assert r.status_code == 200 and r.json()["ohne_einwilligung"] == 0
    assert "'person'" in db.sql[-1] and "'replied'" in db.sql[-1]


def test_zielgruppe_formen(db, c, monkeypatch):
    monkeypatch.setenv("MARKETING_FAKTEN_SCHEMAS", "beispiel:probe_103")
    assert c.get("/api/pult/kampagnen/zielgruppe?mandant=beispiel&art=verein", headers=P).status_code == 422
    assert c.get("/api/plan/kampagnen/zielgruppe?firma=beispiel&stufen=egal", headers=A).status_code == 422
    assert not db.sql
    assert c.get("/api/pult/kampagnen/zielgruppe?mandant=probe_103", headers=P).status_code == 404
    db.fehler = [RuntimeError("Verbindung weg")]
    assert c.get("/api/plan/kampagnen/zielgruppe?firma=beispiel", headers=A).status_code == 503


def test_pult_zielgruppe_in_prozess(db, monkeypatch):
    """Task 6 ruft die Pult-Funktionen in-process mit Schluesselwoertern - Vorgaben ohne Query-Objekte."""
    from spaces.marketing.api import kampagnen
    monkeypatch.setenv("MARKETING_FAKTEN_SCHEMAS", "beispiel:probe_103")
    db.antworten = [[{"f": {"kontakte": 1, "newsletter_hoechstens": 0}}]]
    assert kampagnen.pult_zielgruppe(mandant="beispiel", x_pult_key=PK)["kontakte"] == 1


def test_agent_eine(db, c):
    db.antworten = [[{"id": KID, "mandant": "beispiel"}], []]
    r = c.get(f"/api/plan/kampagnen/{KID}", headers=A)
    assert r.status_code == 200 and r.json()["kampagne"]["beitraege"] == []
    assert "mandant =" not in db.sql[0]
    db.antworten = [[{"id": KID, "mandant": "beispiel"}], []]
    assert c.get(f"/api/plan/kampagnen/{KID}?firma=beispiel", headers=A).status_code == 200
    assert "mandant = 'beispiel'" in db.sql[-2]
    db.antworten = [[]]
    assert c.get(f"/api/plan/kampagnen/{KID}?firma=probe_103", headers=A).status_code == 404


@pytest.mark.parametrize("pfad, koerper, funktion", [
    ("ausschreiben", {"kernbotschaft": "Neu"}, "kampagne_aendern"),
    ("beitrag", {"datum": "2026-12-05", "art": "sales", "titel": "Anrufen"}, "kampagne_beitrag"),
    ("geplant", {}, "kampagne_planung_fertig"),
])
def test_agent_fremde_firma_404(db, c, pfad, koerper, funktion):
    db.antworten = [[]]
    r = c.post(f"/api/plan/kampagnen/{KID}/{pfad}", headers=A, json={**koerper, "firma": "probe_103"})
    assert r.status_code == 404
    assert len(db.sql) == 1 and funktion not in db.sql[0] and "mandant = 'probe_103'" in db.sql[0]
    db.antworten = [[{"id": KID}], [{"s": "in_planung", "id": "p3"}]]
    r = c.post(f"/api/plan/kampagnen/{KID}/{pfad}", headers=A, json={**koerper, "firma": "beispiel"})
    assert r.status_code == 200 and f"marketing.{funktion}(" in db.sql[-1]


@pytest.mark.parametrize("pfad, koerper", [
    ("beitrag", {"datum": "2026-12-05", "art": "post", "titel": "Teaser"}),
    ("geplant", None),
])
def test_agent_ohne_firma_kein_lesen(db, c, pfad, koerper):
    db.antworten = [[{"s": "vorschlag", "id": "p4"}]]
    r = c.post(f"/api/plan/kampagnen/{KID}/{pfad}", headers=A, json=koerper)
    assert r.status_code == 200 and len(db.sql) == 1


def test_geplant_ohne_rumpf(db, c):
    db.antworten = [[{"s": "vorschlag"}]]
    r = c.post(f"/api/plan/kampagnen/{KID}/geplant", headers=A)
    assert r.status_code == 200 and r.json() == {"status": "vorschlag"}
