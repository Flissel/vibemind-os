"""Tests fuer Anmelden, Erneuern, Abmelden und Passwort aendern."""
from __future__ import annotations

import pytest

from spaces.zugang.tests.hilfen import Welt

PW = Welt.PASSWORT


@pytest.fixture()
def w() -> Welt:
    return Welt()


def anmelden(w: Welt, mail="ada@example.invalid", passwort=PW):
    return w.client.post("/v1/anmelden", json={"mail": mail, "passwort": passwort})


def test_anmelden_reicht_die_anmeldung_durch(w):
    antwort = anmelden(w)
    assert antwort.status_code == 200
    koerper = antwort.json()
    assert set(koerper) == {"access_token", "refresh_token", "expires_at"}
    assert w.client.get("/v1/zugang", params={"organization": "acme"},
                        headers=w.mit(koerper["access_token"])).status_code == 200


def test_falsches_passwort_und_unbekannte_adresse_sehen_gleich_aus(w):
    falsch = anmelden(w, passwort="falsch-falsch-falsch")
    unbekannt = anmelden(w, mail="niemand@example.invalid")
    assert falsch.status_code == unbekannt.status_code == 401
    assert falsch.json() == unbekannt.json()


def test_gross_und_kleinschreibung_der_mail_zaehlt_nicht(w):
    assert anmelden(w, mail="  Ada@Example.INVALID ").status_code == 200


def test_sechster_versuch_wird_gebremst_ohne_die_supabase_zu_rufen(w):
    for _ in range(5):
        assert anmelden(w, passwort="falsch-falsch-falsch").status_code == 401
    rufe = len(w.auth.rufe)
    assert anmelden(w, mail="ADA@example.invalid").status_code == 429    # auch das richtige Passwort wartet
    assert len(w.auth.rufe) == rufe
    assert anmelden(w, mail="ben@example.invalid").status_code == 200     # andere Adresse: nicht betroffen
    w.zeit[0] += 301
    assert anmelden(w).status_code == 200


def test_erfolg_setzt_die_bremse_zurueck(w):
    for _ in range(4):
        anmelden(w, passwort="falsch-falsch-falsch")
    assert anmelden(w).status_code == 200
    for _ in range(4):
        assert anmelden(w, passwort="falsch-falsch-falsch").status_code == 401


def test_supabase_nicht_erreichbar(w):
    w.auth.weg = True
    antwort = anmelden(w)
    assert antwort.status_code == 503
    assert "supabase" not in antwort.text.lower()
    assert w.client.post("/v1/erneuern", json={"refresh_token": "erneuern-" + w.ada}).status_code == 503


@pytest.mark.parametrize("koerper", [{}, {"mail": "ada@example.invalid"}, {"mail": "a", "passwort": "x"},
                                     {"mail": "ada@example.invalid", "passwort": "x", "mehr": 1}])
def test_falsche_eingabe(w, koerper):
    assert w.client.post("/v1/anmelden", json=koerper).status_code == 422
    assert w.auth.rufe == []


def test_erneuern_und_abmelden(w):
    erste = anmelden(w).json()
    neu = w.client.post("/v1/erneuern", json={"refresh_token": erste["refresh_token"]})
    assert neu.status_code == 200 and set(neu.json()) == {"access_token", "refresh_token", "expires_at"}
    assert w.client.post("/v1/erneuern", json={"refresh_token": "erfunden"}).status_code == 401
    assert w.client.post("/v1/abmelden", headers=w.mit(erste["access_token"])).status_code == 204
    assert ("abmelden",) in w.auth.rufe
    assert w.client.post("/v1/abmelden").status_code == 401


def test_passwort_aendern(w):
    kopf = w.als(w.ben)
    neu = "noch-ein-langes-passwort"
    assert w.client.post("/v1/passwort", headers=kopf,
                         json={"passwort_alt": "falsch-falsch-falsch", "passwort_neu": neu}).status_code == 401
    assert w.client.post("/v1/passwort", headers=kopf,
                         json={"passwort_alt": PW, "passwort_neu": "elf-zeichen"}).status_code == 422
    assert w.auth.passwoerter[w.ben] == PW
    assert w.client.post("/v1/passwort", headers=kopf,
                         json={"passwort_alt": PW, "passwort_neu": neu}).status_code == 204
    assert w.auth.passwoerter[w.ben] == neu
    assert w.auth.rufe[-1] == ("abmelden",)                # die Probe-Anmeldung wird wieder geschlossen
    assert w.client.post("/v1/passwort", json={"passwort_alt": PW, "passwort_neu": neu}).status_code == 401


def test_keine_geheimnisse_im_log(w, caplog):
    caplog.set_level("DEBUG")
    token = anmelden(w).json()["access_token"]
    anmelden(w, passwort="falsch-falsch-falsch")
    w.client.post("/v1/passwort", headers=w.mit(token),
                  json={"passwort_alt": PW, "passwort_neu": "noch-ein-langes-passwort"})
    for geheim in (PW, "falsch-falsch-falsch", "noch-ein-langes-passwort", token):
        assert geheim not in caplog.text


# --- Bearer: nur druckbares ASCII, begrenzte Laenge ----------------------------------------------

@pytest.mark.parametrize("wert", ["\u00e9", "abc\u00e9def", "a b", "x" * 8193, "\x7f"])
@pytest.mark.parametrize("pfad,methode", [("/v1/abmelden", "post"), ("/v1/organisationen", "get"),
                                          ("/v1/zugang?organization=acme", "get")])
def test_unbrauchbarer_bearer_ist_401_und_erreicht_die_supabase_nicht(wert, pfad, methode):
    w = Welt()
    antwort = w.client.request(methode, pfad, headers={"Authorization": b"Bearer " + wert.encode("utf-8")})
    assert antwort.status_code == 401
    assert w.auth.rufe == []