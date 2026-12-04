"""Tests der Einladung: einmal, 48 Stunden, Passwort ab 12 Zeichen."""
from __future__ import annotations

import pytest

from spaces.zugang import schluessel
from spaces.zugang.tests.hilfen import Welt

NEU = "ein-neues-langes-passwort"


@pytest.fixture()
def w() -> Welt:
    return Welt()


def einladen(w: Welt, konto: str | None = None) -> str:
    antwort = w.client.post(f"/v1/verwaltung/acme/mitglieder/{konto or w.ben}/einladung", headers=w.als(w.ada))
    assert antwort.status_code == 201
    return antwort.json()["einladung"]["link"].split("#")[1]


def einloesen(w: Welt, wert: str, passwort: str = NEU):
    return w.client.post("/v1/einladung", json={"wert": wert, "passwort": passwort})


def test_einloesen_setzt_das_passwort_und_gilt_einmal(w):
    wert = einladen(w)
    assert einloesen(w, wert).status_code == 204
    assert w.auth.passwoerter[w.ben] == NEU
    assert w.client.post("/v1/anmelden", json={"mail": "ben@example.invalid", "passwort": NEU}).status_code == 200
    assert einloesen(w, wert, "ein-anderes-langes-passwort").status_code == 410
    assert w.auth.passwoerter[w.ben] == NEU


def test_abgelaufen_nach_48_stunden(w):
    wert = einladen(w)
    w.zeit[0] += 48 * 3600 - 1
    frueh = Welt()                                  # eigene Welt: knapp vor Ablauf geht es noch
    wert_frueh = einladen(frueh)
    frueh.zeit[0] += 48 * 3600 - 1
    assert einloesen(frueh, wert_frueh).status_code == 204
    w.zeit[0] += 1
    assert einloesen(w, wert).status_code == 410
    assert w.auth.passwoerter[w.ben] == Welt.PASSWORT


@pytest.mark.parametrize("wert", ["", "x", "a" * 43, "../" + "a" * 40, "a" * 44])
def test_unbekannt_oder_falsche_form(w, wert):
    assert einloesen(w, wert).status_code in (404, 422)
    assert not any(r[0] == "passwort_setzen" for r in w.auth.rufe)


def test_kurzes_passwort_verbraucht_nichts(w):
    wert = einladen(w)
    assert einloesen(w, wert, "elf-zeichen").status_code == 422
    assert einloesen(w, wert, "x" * 129).status_code == 422
    assert einloesen(w, wert).status_code == 204


def test_neue_einladung_macht_die_alte_ungueltig(w):
    alt = einladen(w)
    neu = einladen(w)
    assert einloesen(w, alt).status_code == 410
    assert einloesen(w, neu).status_code == 204


def test_supabase_weg_verbraucht_nichts(w):
    wert = einladen(w)
    w.auth.weg = True
    assert einloesen(w, wert).status_code == 503
    w.auth.weg = False
    assert einloesen(w, wert).status_code == 204


def test_einladung_nur_fuer_mitglieder_der_eigenen_organisation(w):
    assert w.client.post(f"/v1/verwaltung/acme/mitglieder/{w.cas}/einladung", headers=w.als(w.ada)).status_code == 404
    assert w.client.post(f"/v1/verwaltung/acme/mitglieder/{w.ada}/einladung", headers=w.als(w.ben)).status_code == 403


def test_gespeichert_ist_nur_der_hash(w):
    wert = einladen(w)
    assert wert not in repr(vars(w.speicher))
    assert schluessel.hash_von(wert) in repr(vars(w.speicher))


def test_kein_wert_im_log(w, caplog):
    caplog.set_level("DEBUG")
    wert = einladen(w)
    einloesen(w, wert)
    assert "eingeloest" in caplog.text
    assert wert not in caplog.text and NEU not in caplog.text
