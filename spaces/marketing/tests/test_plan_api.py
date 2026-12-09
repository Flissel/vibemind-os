"""Kampagnenkalender (17.10.2026, Migration 071) ohne echte DB - FalscheDB wie test_ton_api."""
import pytest
from fastapi.testclient import TestClient

from spaces.marketing.api import server
from spaces.marketing.sync import _db
from spaces.marketing.tests.test_bilder_api import FalschePsql
from spaces.marketing.tests.test_pult_api import FalscheDB

PID = "0123abcd-2222-2222-2222-222222222222"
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


def test_pult_lesen_monat(db, c):
    db.antworten = [[{"id": PID, "datum": "2026-10-20", "art": "newsletter", "titel": "Herbst", "status": "geplant"}]]
    r = c.get("/api/pult/plan?mandant=vibemind&von=2026-10-01&bis=2026-10-31", headers=P)
    assert r.status_code == 200 and r.json()["eintraege"][0]["titel"] == "Herbst"
    assert "marketing.kampagnen_plan" in db.sql[0] and "'vibemind'" in db.sql[0] and "'2026-10-31'" in db.sql[0]


def test_pult_anlegen_als_betreiber(db, c):
    db.antworten = [[{"id": PID}]]
    r = c.post("/api/pult/plan", headers=P, json={"mandant": "vibemind", "datum": "2026-10-20", "art": "podcast",
                                                   "titel": "Folge 1", "notiz": "zwei Stimmen"})
    assert r.status_code == 200 and r.json() == {"id": PID}
    assert "marketing.plan_anlegen(" in db.sql[0] and "'betreiber'" in db.sql[0] and "INSERT" not in db.sql[0]


def test_pult_aendern(db, c):
    db.antworten = [[{"s": "verschoben"}]]
    r = c.post(f"/api/pult/plan/{PID}", headers=P, json={"datum": "2026-10-25"})
    assert r.status_code == 200 and r.json() == {"status": "verschoben"}
    assert "marketing.plan_aendern(" in db.sql[0] and "'2026-10-25'" in db.sql[0]


@pytest.mark.parametrize("koerper, grund", [
    ({"mandant": "vibemind", "datum": "20.10.2026", "art": "post", "titel": "T"}, "datum"),
    ({"mandant": "vibemind", "datum": "2026-10-20", "art": "fax", "titel": "T"}, "art"),
    ({"mandant": "vibemind", "datum": "2026-10-20", "art": "post", "titel": ""}, "titel"),
    ({"mandant": "vibemind", "datum": "2026-10-20", "art": "post", "titel": "T", "notiz": "x" * 1001}, "notiz"),
    ({"datum": "2026-10-20", "art": "post", "titel": "T"}, "mandant"),
])
def test_pult_anlegen_formen(db, c, koerper, grund):
    r = c.post("/api/pult/plan", headers=P, json=koerper)
    assert r.status_code == 422 and grund in r.json()["detail"].lower()
    assert not db.sql


def test_pult_braucht_schluessel(db, c):
    assert c.get("/api/pult/plan?mandant=vibemind").status_code == 401


def test_agent_vorschlag_ist_immer_vorschlag(db, c):
    db.antworten = [[{"id": PID}]]
    r = c.post("/api/plan/vorschlag", headers=A, json={"firma": "vibemind", "datum": "2026-10-22", "art": "newsletter",
                                                        "titel": "Herbst-Newsletter", "status": "geplant"})
    assert r.status_code == 200 and r.json() == {"id": PID, "status": "vorschlag"}
    assert "'agent'" in db.sql[0] and "'betreiber'" not in db.sql[0]


def test_agent_lesen(db, c):
    db.antworten = [[{"id": PID, "datum": "2026-10-22", "status": "vorschlag"}]]
    r = c.get("/api/plan?firma=vibemind&tage=14", headers=A)
    assert r.status_code == 200 and r.json()["eintraege"][0]["status"] == "vorschlag"


def test_agent_ohne_schluessel(db, c):
    assert c.get("/api/plan?firma=vibemind").status_code == 401


# --- Kampagnenplan Stufe 1 (08.12.2026): Art sales, Spalte kampagne, Beitrag zur Kampagne -----------------------

KID = "0123abcd-3333-3333-3333-333333333333"


def test_art_sales_vor_sonstiges():
    from spaces.marketing.api import plan
    assert "sales" in plan.ARTEN and plan.ARTEN.index("sales") == plan.ARTEN.index("sonstiges") - 1
    assert plan.ARTEN[-1] == "sonstiges"


def test_pult_anlegen_art_sales(db, c):
    db.antworten = [[{"id": PID}]]
    r = c.post("/api/pult/plan", headers=P, json={"mandant": "probe_103", "datum": "2026-12-10", "art": "sales",
                                                   "titel": "Persoenlich ansprechen"})
    assert r.status_code == 200 and r.json() == {"id": PID}
    assert "marketing.plan_anlegen(" in db.sql[0] and "'sales'" in db.sql[0]


def test_agent_vorschlag_art_sales(db, c):
    db.antworten = [[{"id": PID}]]
    r = c.post("/api/plan/vorschlag", headers=A, json={"firma": "probe_103", "datum": "2026-12-10", "art": "sales",
                                                        "titel": "Nachfassen"})
    assert r.status_code == 200 and r.json() == {"id": PID, "status": "vorschlag"}
    assert "'sales'" in db.sql[0] and "'agent'" in db.sql[0]


def test_pult_lesen_mit_spalte_kampagne(db, c):
    db.antworten = [[{"id": PID, "datum": "2026-12-10", "art": "sales", "kampagne": KID}]]
    r = c.get("/api/pult/plan?mandant=probe_103&von=2026-12-01&bis=2026-12-31", headers=P)
    assert r.status_code == 200 and r.json()["eintraege"][0]["kampagne"] == KID
    spalten = db.sql[0].split(" FROM ")[0]
    assert "kampagne" in [s.strip() for s in spalten.replace("SELECT", "").split(",")]


def test_pult_anlegen_zur_kampagne(db, c):
    db.antworten = [[{"id": KID}], [{"id": PID}]]
    r = c.post("/api/pult/plan", headers=P, json={"mandant": "probe_103", "datum": "2026-12-10", "art": "video",
                                                   "titel": "Kurzfilm", "notiz": "30 Sekunden", "kampagne": KID})
    assert r.status_code == 200 and r.json() == {"id": PID}
    assert len(db.sql) == 2
    pruefung, anlegen = db.sql
    assert "marketing.kampagnen " in pruefung and f"'{KID}'" in pruefung and "'probe_103'" in pruefung
    assert "marketing.kampagne_beitrag(" in anlegen and "'betreiber'" in anlegen and f"'{KID}'" in anlegen
    assert "plan_anlegen" not in anlegen and "INSERT" not in anlegen


def test_pult_anlegen_fremde_kampagne_404(db, c):
    db.antworten = [[]]                                   # Kampagne gehoert nicht zu diesem Mandanten
    r = c.post("/api/pult/plan", headers=P, json={"mandant": "probe_103", "datum": "2026-12-10", "art": "post",
                                                   "titel": "T", "kampagne": KID})
    assert r.status_code == 404
    assert len(db.sql) == 1 and "kampagne_beitrag" not in db.sql[0]


@pytest.mark.parametrize("kennung", ["keine-uuid", "x';--", 42])
def test_pult_anlegen_kaputte_kampagne_404(db, c, kennung):
    r = c.post("/api/pult/plan", headers=P, json={"mandant": "probe_103", "datum": "2026-12-10", "art": "post",
                                                   "titel": "T", "kampagne": kennung})
    assert r.status_code == 404 and not db.sql


def test_pult_anlegen_kampagne_prueft_den_eintrag_zuerst(db, c):
    r = c.post("/api/pult/plan", headers=P, json={"mandant": "probe_103", "datum": "2026-12-10", "art": "fax",
                                                   "titel": "T", "kampagne": KID})
    assert r.status_code == 422 and not db.sql


def test_pult_anlegen_kampagne_und_inhalt_zugleich_422(db, c):
    """kampagne_beitrag kennt keinen Inhalt - statt ihn still zu verlieren, wird abgelehnt."""
    r = c.post("/api/pult/plan", headers=P, json={"mandant": "probe_103", "datum": "2026-12-10", "art": "post",
                                                   "titel": "T", "kampagne": KID, "inhalt": PID})
    assert r.status_code == 422 and not db.sql


def test_pult_anlegen_ohne_kampagne_bleibt_plan_anlegen(db, c):
    db.antworten = [[{"id": PID}]]
    r = c.post("/api/pult/plan", headers=P, json={"mandant": "probe_103", "datum": "2026-12-10", "art": "post",
                                                   "titel": "T", "kampagne": ""})
    assert r.status_code == 200 and len(db.sql) == 1
    assert "marketing.plan_anlegen(" in db.sql[0] and "kampagne_beitrag" not in db.sql[0]
