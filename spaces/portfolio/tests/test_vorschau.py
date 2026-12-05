"""Die Vorschau: Beispielfirma, Umschalter "Sicht als", nur auf 127.0.0.1."""
from __future__ import annotations

import warnings
from datetime import datetime, timezone

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.tests import vorschau
from spaces.portfolio.tests.vorschau import COOKIE, vorschau_app

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def v():
    return TestClient(vorschau_app(T))


def sicht_als(v, name):
    kennung = next(p["id"] for p in v.get("/vorschau/personen").json() if p["name"] == name)
    assert v.post("/vorschau/sicht-als", json={"mitglied_id": kennung}).status_code == 200


def kundenportal(v):
    abteilung = v.get("/v1/ich").json()["mitglied"]["abteilung"]["id"]
    return next(p for p in v.get(f"/v1/portfolios/{abteilung}").json()["projekte"]
                if p["name"] == "Neues Kundenportal")


def projekt(v):
    return v.get(f"/v1/projekte/{kundenportal(v)['id']}").json()


def eigener_anteil(v):
    return next(a["id"] for a in projekt(v)["anteile"] if a["eigen"])


def test_personen_nach_abteilung_und_name(v):
    personen = v.get("/vorschau/personen").json()
    assert all(set(p) == {"id", "name", "stufe", "abteilung"} for p in personen)
    assert [(p["abteilung"], p["name"]) for p in personen] == [
        ("IT", "Gesa"), ("IT", "Ida"), ("IT", "Ilja"), ("Kundenservice", "Kemal"), ("Kundenservice", "Kira"),
        ("Marketing", "Mara"), ("Marketing", "Milo")]
    assert next(p for p in personen if p["name"] == "Ida")["stufe"] == "leitung"


def test_sicht_als_wechselt_die_person(v):
    personen = v.get("/vorschau/personen").json()
    assert v.get("/v1/ich").json()["mitglied"]["id"] == personen[0]["id"]
    milo = next(p for p in personen if p["name"] == "Milo")
    assert v.post("/vorschau/sicht-als", json={"mitglied_id": milo["id"]}).status_code == 200
    assert v.get("/v1/ich").json()["mitglied"]["name"] == "Milo"


def test_cookie_ist_nur_fuer_den_dienst(v):
    milo = next(p for p in v.get("/vorschau/personen").json() if p["name"] == "Milo")
    kopf = v.post("/vorschau/sicht-als", json={"mitglied_id": milo["id"]}).headers["set-cookie"].lower()
    assert kopf.startswith(COOKIE + "=") and "httponly" in kopf and "samesite=lax" in kopf and "path=/" in kopf


def test_unbekannte_person_ist_404_und_falscher_cookie_401(v):
    antwort = v.post("/vorschau/sicht-als", json={"mitglied_id": "gibtsnicht"})
    assert antwort.status_code == 404
    assert set(antwort.json()) == {"fehler"}
    v.cookies.set(COOKIE, "gibtsnicht")
    antwort = v.get("/v1/ich")
    assert antwort.status_code == 401
    assert set(antwort.json()) == {"fehler"}
    assert v.get("/vorschau/personen").status_code == 200, "der Umschalter bleibt erreichbar"
    assert v.get("/").status_code == 200


@pytest.mark.parametrize("rumpf", [{}, {"mitglied_id": 5}, {"mitglied_id": "x", "stufe": "leitung"}])
def test_falscher_rumpf_beim_umschalten_ist_422(v, rumpf):
    antwort = v.post("/vorschau/sicht-als", json=rumpf)
    assert antwort.status_code == 422
    assert set(antwort.json()) == {"fehler"}


def test_titel_mit_html_kommt_als_text_zurueck(v):
    sicht_als(v, "Ida")
    a = eigener_anteil(v)
    v.post(f"/v1/anteile/{a}/arbeitspakete", json={"titel": "<script>alert(1)</script>", "aufwand_pt": 1})
    assert "<script>alert(1)</script>" in [p["titel"] for an in projekt(v)["anteile"] for p in an["arbeitspakete"]]


def test_beispielfirma_steht_wie_im_entwurf(v):
    sicht_als(v, "Kemal")
    p = kundenportal(v)
    assert p["fortschritt"]["prozent"] == 46
    assert {a["abteilung"]["name"]: (a["prozent"], a["eigen"]) for a in p["anteile"]} == {
        "IT": (80, False), "Marketing": (20, False), "Kundenservice": (0, True)}


def test_vorschau_bewertet_mit_dem_beispiel_pruefer(v):
    sicht_als(v, "Ida")
    eingang = v.get("/v1/eingang").json()
    assert (eingang["pruefer"], eingang["schwelle"]) == ("vorfuehrung", 70)
    assert [(x["name"], x["stand"], x["prozent"]) for x in eingang["vorhaben"]] == [
        ("Rücksendung im Kundenportal", "in_pruefung", 81), ("Kundenumfrage per App", "in_pruefung", 62),
        ("Messeauftritt im Frühjahr", "vorhaben", None), ("Neues Logo", "abgelehnt", None)]


def test_vorschau_rangfolge_und_auslastung(v):
    sicht_als(v, "Milo")
    rangfolge = v.get("/v1/rangfolge").json()
    assert rangfolge["monate"][0] == "2026-12"
    assert [(p["name"], p["rang"], p["prozent"]) for p in rangfolge["projekte"]] == [
        ("Neues Kundenportal", 1, 78), ("Handbuch für Partner", 2, 74), ("Newsletter-Umzug", 3, 71)]
    marketing = next(a for a in rangfolge["auslastung"] if a["abteilung"]["name"] == "Marketing")
    assert [m["kapazitaet"] for m in marketing["monate"]] == [25] * 10 + [None, None]


def test_vorschau_bindet_nur_loopback():
    assert vorschau.HOST == "127.0.0.1"


def test_main_startet_auf_loopback_mit_port(monkeypatch):
    import uvicorn

    gestartet = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **k: gestartet.update(k))
    vorschau.main(["--port", "8199"])
    assert (gestartet["host"], gestartet["port"]) == ("127.0.0.1", 8199)
    vorschau.main([])
    assert gestartet["port"] == vorschau.PORT == 8184
    with pytest.raises(SystemExit):
        vorschau.main(["--host", "0.0.0.0"])
