"""Tests der Auskunft: GET /v1/zugang und GET /v1/organisationen."""
from __future__ import annotations

import pytest

from spaces.zugang import schluessel
from spaces.zugang.tests.hilfen import Welt


@pytest.fixture()
def w() -> Welt:
    return Welt()


def frage(w: Welt, kopf: dict | None, org: str | None = "acme"):
    params = {} if org is None else {"organization": org}
    return w.client.get("/v1/zugang", params=params, headers=kopf or {})


def schluessel_fuer(w: Welt, org, konto=None, bereiche=None) -> tuple[str, str]:
    klartext, hash_wert = schluessel.erzeugen()
    zeile = w.speicher.schluessel_anlegen(org.id, "dienst", hash_wert, konto)
    if bereiche is not None:
        w.speicher.regel_setzen(org.id, "key", zeile.id, None, bereiche, "")
    return klartext, zeile.id


def test_mitglied_mit_eigener_regel(w):
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, None, ["ideas", "sales"], "")
    antwort = frage(w, w.als(w.ben))
    assert antwort.status_code == 200
    assert antwort.json() == {
        "organization": {"id": w.acme.id, "slug": "acme", "art": "marke"},
        "subject": {"kind": "member", "id": w.ben, "mail": "ben@example.invalid", "via": "mitglied"},
        "access": {"blocked": None, "spaces": ["ideas", "sales"]},
    }
    assert antwort.headers["cache-control"] == "no-store"


def test_mail_kommt_aus_dem_mitglied_nicht_aus_der_anmeldung(w):
    # Die Adresse in der Anmeldung kann der Mensch selbst aendern; genannt wird die hinterlegte.
    kopf = w.mit(w.paar.token(w.ben, email="anders@example.invalid"))
    assert frage(w, kopf).json()["subject"]["mail"] == "ben@example.invalid"


def test_schluessel_eines_mitglieds_hat_keine_mail(w):
    klartext, sid = schluessel_fuer(w, w.acme, konto=w.ben)
    koerper = frage(w, w.mit(klartext)).json()
    assert koerper["subject"] == {"kind": "key", "id": sid, "via": "mitglied"}
    assert "mail" not in koerper["subject"]


def test_mitglied_ohne_regel_bekommt_die_der_organisation(w):
    assert frage(w, w.als(w.ada)).json()["access"]["spaces"] == ["ideas", "marketing", "sales"]


def test_schluessel_der_organisation(w):
    klartext, sid = schluessel_fuer(w, w.acme, bereiche=["marketing"])
    koerper = frage(w, w.mit(klartext)).json()
    assert koerper["subject"] == {"kind": "key", "id": sid, "via": "mitglied"}
    assert koerper["access"]["spaces"] == ["marketing"]
    assert klartext not in str(koerper)


def test_schluessel_eines_mitglieds_folgt_dem_mitglied(w):
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, None, ["ideas", "sales"], "")
    klartext, _ = schluessel_fuer(w, w.acme, konto=w.ben, bereiche=["sales", "marketing"])
    assert frage(w, w.mit(klartext)).json()["access"]["spaces"] == ["sales"]
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, True, ["ideas", "sales"], "gesperrt")
    gesperrt = frage(w, w.mit(klartext)).json()["access"]
    assert gesperrt == {"blocked": {"reason": "blocked", "level": "member", "message": "gesperrt"}, "spaces": []}


def test_gesperrtes_mitglied(w):
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, True, None, "bitte melden")
    antwort = frage(w, w.als(w.ben))
    assert antwort.status_code == 200
    assert antwort.json()["access"] == {
        "blocked": {"reason": "blocked", "level": "member", "message": "bitte melden"}, "spaces": []}


def test_gesperrte_organisation_sperrt_alle(w):
    w.speicher.regel_setzen(w.acme.id, "organization", w.acme.id, True, ["ideas"], "")
    assert frage(w, w.als(w.ada)).json()["access"]["blocked"]["level"] == "organization"


def test_organisation_verliert_einen_bereich(w):
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, None, ["sales"], "")
    assert frage(w, w.als(w.ben)).json()["access"]["spaces"] == ["sales"]
    w.speicher.regel_setzen(w.acme.id, "organization", w.acme.id, None, ["ideas", "marketing"], "")
    assert frage(w, w.als(w.ben)).json()["access"]["spaces"] == []


def test_kein_mitglied_dieser_organisation(w):
    fremd = frage(w, w.als(w.cas))
    unbekannt = frage(w, w.als(w.cas), org="gibtsnicht")
    assert fremd.status_code == unbekannt.status_code == 403
    assert fremd.json() == unbekannt.json()          # verraet nicht, ob es die Organisation gibt


def test_betreiber_ist_kein_mitglied(w):
    assert frage(w, w.als(w.opa)).status_code == 403


def test_schluessel_einer_anderen_organisation(w):
    klartext, _ = schluessel_fuer(w, w.acme)
    assert frage(w, w.mit(klartext), org="andere").status_code == 403


@pytest.mark.parametrize("org", ["Acme", "acme ", "a", "../acme", "acme%"])
def test_kurzname_in_falscher_form(w, org):
    assert frage(w, w.als(w.ada), org=org).status_code == 403


def test_ungueltige_werte_sind_401(w):
    klartext, sid = schluessel_fuer(w, w.acme)
    w.speicher.schluessel_widerrufen(w.acme.id, sid)
    fremdes_paar = Welt().paar
    for kopf in (None, {"Authorization": "Basic abc"}, {"Authorization": "Bearer"}, w.mit(klartext),
                 w.mit(schluessel.erzeugen()[0]), w.mit("vmk_zu-kurz"), w.mit("irgendwas"),
                 w.mit(fremdes_paar.token(w.ada)), w.mit(w.paar.token(w.ada, ablauf_in=-120))):
        antwort = frage(w, kopf)
        assert antwort.status_code == 401, kopf
        assert antwort.headers["www-authenticate"] == "Bearer"


def test_ohne_organisation(w):
    assert frage(w, w.als(w.ada), org=None).status_code == 422


def test_auskunft_ueberlebt_ausfall_der_supabase(w):
    assert frage(w, w.als(w.ada)).status_code == 200
    w.auth.weg = True
    assert frage(w, w.als(w.ada)).status_code == 200


def test_unbekannter_unterschrifts_schluessel_bei_ausfall_ist_401(w):
    w.auth.jwks_weg = True
    assert frage(w, w.als(w.ada)).status_code == 401


def test_meine_organisationen(w):
    w.speicher.mitglied_anlegen(w.andere.id, w.ada, "ada@example.invalid", False, True)
    antwort = w.client.get("/v1/organisationen", headers=w.als(w.ada))
    assert antwort.json() == {"betreiber": False, "organizations": [
        {"id": w.acme.id, "slug": "acme", "name": "Acme", "admin": True, "art": "marke", "via": "mitglied"},
        {"id": w.andere.id, "slug": "andere", "name": "Andere", "admin": False, "art": "marke",
         "via": "mitglied"},
    ]}
    assert w.client.get("/v1/organisationen", headers=w.als(w.opa)).json() == {"betreiber": True, "organizations": []}


def test_meine_organisationen_nicht_mit_schluessel(w):
    klartext, _ = schluessel_fuer(w, w.acme)
    assert w.client.get("/v1/organisationen", headers=w.mit(klartext)).status_code == 401


def test_gesund(w):
    assert w.client.get("/gesund").json() == {"gesund": True}
