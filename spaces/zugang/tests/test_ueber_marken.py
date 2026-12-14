"""Marken ueber die uebergeordnete Organisation anlegen und die Mitarbeit je Marke schalten.

Welt: UeberWelt (plattform 'ueber' mit ben als Admin, Marken markeb mit und markec ohne Mitarbeit).
"""
from __future__ import annotations

import pytest

from spaces.zugang.speicher import KurznameUngueltig
from spaces.zugang.tests.hilfen import SpeicherImGedaechtnis, UeberWelt, Welt

MARKEN = "/v1/ueber/marken"


@pytest.fixture()
def w() -> UeberWelt:
    return UeberWelt()


def frage(w: Welt, kopf: dict, org: str):
    return w.client.get("/v1/zugang", params={"organization": org}, headers=kopf)


# --- Marke anlegen ------------------------------------------------------------------------------

def test_admin_der_ueber_legt_marke_an(w):
    antwort = w.client.post(MARKEN, json={"kurzname": "markez", "name": "Marke Z"}, headers=w.als(w.ben))
    assert antwort.status_code == 201, antwort.text
    org = antwort.json()["organization"]
    assert org["slug"] == "markez" and org["name"] == "Marke Z"
    assert org["art"] == "marke" and org["ueber_mitarbeit"] is True
    assert org["bereiche"] == ["ideas", "marketing", "sales"]          # die Bereiche von plattform
    neu = w.speicher.organisation("markez")
    assert neu is not None and w.speicher.mitglieder(neu.id) == []
    # ben arbeitet ueber die uebergeordnete gleich darin mit
    assert frage(w, w.als(w.ben), "markez").json()["subject"]["via"] == "ueber"


def test_betreiber_legt_marke_an(w):
    antwort = w.client.post(MARKEN, json={"kurzname": "markez", "name": "Marke Z"}, headers=w.als(w.opa))
    assert antwort.status_code == 201
    assert antwort.json()["organization"]["bereiche"] == ["ideas", "marketing", "sales"]


@pytest.mark.parametrize("kurzname", ["marke-b", "marke_b", "Markeb", "1marke", "m", "a" * 32, "", "../x", "marke b"])
def test_kurzname_mit_bindestrich_abgelehnt(w, kurzname):
    antwort = w.client.post(MARKEN, json={"kurzname": kurzname, "name": "Marke"}, headers=w.als(w.ben))
    assert antwort.status_code == 422
    assert antwort.json()["detail"] == "Ungueltiger Kurzname"
    assert w.speicher.organisation(kurzname) is None


def test_kurzname_mit_31_zeichen_geht(w):
    assert w.client.post(MARKEN, json={"kurzname": "a" * 31, "name": "Lang"}, headers=w.als(w.ben)).status_code == 201


def test_gewoehnliches_mitglied_darf_nicht(w):
    w.speicher.mitglied_admin_setzen(w.plattform.id, w.ben, False)
    antwort = w.client.post(MARKEN, json={"kurzname": "markez", "name": "Marke Z"}, headers=w.als(w.ben))
    assert antwort.status_code == 403
    assert w.speicher.organisation("markez") is None


def test_gesperrter_admin_der_ueber_darf_nicht(w):
    w.speicher.regel_setzen(w.plattform.id, "member", w.ben, True, None, "")
    assert w.client.post(MARKEN, json={"kurzname": "markez", "name": "Z"}, headers=w.als(w.ben)).status_code == 403
    assert w.speicher.organisation("markez") is None


def test_admin_einer_marke_darf_nicht(w):
    # ada ist Admin von acme (einer Marke), nicht der uebergeordneten.
    assert w.client.post(MARKEN, json={"kurzname": "markez", "name": "Z"}, headers=w.als(w.ada)).status_code == 403


def test_ohne_ueber_409():
    w = Welt()      # ohne uebergeordnete Organisation
    antwort = w.client.post(MARKEN, json={"kurzname": "markez", "name": "Marke Z"}, headers=w.als(w.opa))
    assert antwort.status_code == 409
    assert antwort.json()["detail"] == "Es gibt keine uebergeordnete Organisation"
    assert w.client.post(MARKEN, json={"kurzname": "markez", "name": "Z"}, headers=w.als(w.ada)).status_code == 403
    assert w.speicher.organisation("markez") is None


@pytest.mark.parametrize("bereiche", [None, []])
def test_ueber_ohne_bereiche_409(w, bereiche):
    # Eine Marke ohne Bereiche waere leer, und Einschraenkungen der uebergeordneten griffen nicht.
    w.speicher.regel_setzen(w.plattform.id, "organization", w.plattform.id, None, bereiche, "")
    for kopf in (w.als(w.ben), w.als(w.opa)):
        antwort = w.client.post(MARKEN, json={"kurzname": "markez", "name": "Marke Z"}, headers=kopf)
        assert antwort.status_code == 409
        assert antwort.json()["detail"] == "Die uebergeordnete Organisation hat keine Bereiche"
    assert w.speicher.organisation("markez") is None


def test_doppelter_kurzname_409(w):
    for kurzname in ("markeb", "plattform", "acme"):
        antwort = w.client.post(MARKEN, json={"kurzname": kurzname, "name": "Nochmal"}, headers=w.als(w.ben))
        assert antwort.status_code == 409, kurzname
        assert antwort.json()["detail"] == "Diesen Kurznamen gibt es schon"


@pytest.mark.parametrize("name", [" ", "a\x00b"])
def test_name_ohne_inhalt_422(w, name):
    assert w.client.post(MARKEN, json={"kurzname": "markez", "name": name}, headers=w.als(w.ben)).status_code == 422
    assert w.speicher.organisation("markez") is None


def test_ohne_anmeldung_401(w):
    assert w.client.post(MARKEN, json={"kurzname": "markez", "name": "Z"}).status_code == 401


# --- Mitarbeit schalten -------------------------------------------------------------------------

def mitarbeit(w: Welt, kopf: dict, org: str, an):
    return w.client.patch(f"/v1/verwaltung/{org}", json={"ueber_mitarbeit": an}, headers=kopf)


def test_mitarbeit_schaltet_nur_die_marke(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.cas, "cas@example.invalid", True, True)
    # Der Admin der uebergeordneten entscheidet nicht ueber die Marke.
    assert mitarbeit(w, w.als(w.ben), "markeb", False).status_code == 403
    assert w.speicher.organisation("markeb").ueber_mitarbeit is True
    antwort = mitarbeit(w, w.als(w.cas), "markeb", False)
    assert antwort.status_code == 200
    assert antwort.json()["organization"]["slug"] == "markeb"
    assert antwort.json()["organization"]["ueber_mitarbeit"] is False
    assert frage(w, w.als(w.ben), "markeb").status_code == 403
    assert w.speicher.organisation("markec").ueber_mitarbeit is False          # die anderen bleiben, wie sie sind
    assert w.speicher.organisation("acme").ueber_mitarbeit is True
    assert mitarbeit(w, w.als(w.cas), "markeb", True).json()["organization"]["ueber_mitarbeit"] is True
    assert frage(w, w.als(w.ben), "markeb").status_code == 200


def test_betreiber_schaltet_mitarbeit(w):
    assert mitarbeit(w, w.als(w.opa), "markec", True).status_code == 200
    assert frage(w, w.als(w.ben), "markec").status_code == 200


def test_mitarbeit_nicht_fuer_gewoehnliche_oder_gesperrte_mitglieder(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.cas, "cas@example.invalid", False, True)
    assert mitarbeit(w, w.als(w.cas), "markeb", False).status_code == 403
    w.speicher.mitglied_admin_setzen(w.markeb.id, w.cas, True)
    w.speicher.regel_setzen(w.markeb.id, "member", w.cas, True, None, "")
    assert mitarbeit(w, w.als(w.cas), "markeb", False).status_code == 403
    assert mitarbeit(w, w.als(w.ada), "markeb", False).status_code == 403      # fremd
    assert w.speicher.organisation("markeb").ueber_mitarbeit is True


def test_mitarbeit_nicht_fuer_die_ueber_selbst(w):
    antwort = mitarbeit(w, w.als(w.ben), "plattform", False)
    assert antwort.status_code == 422
    assert w.speicher.organisation("plattform").ueber_mitarbeit is True


@pytest.mark.parametrize("koerper", [{}, {"ueber_mitarbeit": "nein"}, {"ueber_mitarbeit": None},
                                     {"ueber_mitarbeit": False, "gesperrt": True}])
def test_mitarbeit_nur_mit_einem_wahrheitswert(w, koerper):
    assert w.client.patch("/v1/verwaltung/acme", json=koerper, headers=w.als(w.ada)).status_code == 422
    assert w.speicher.organisation("acme").ueber_mitarbeit is True


def test_unbekannte_organisation_403(w):
    assert mitarbeit(w, w.als(w.opa), "gibtsnicht", False).status_code == 403


# --- Betrieb legt eine Marke nur mit gueltigem Kurznamen an --------------------------------------

@pytest.mark.parametrize("kurzname", ["neu-gmbh", "neu_gmbh", "a" * 32])
def test_betrieb_lehnt_ungueltigen_markennamen_ab(w, kurzname):
    antwort = w.client.post("/v1/betrieb/organisationen", json={"kurzname": kurzname, "name": "Neu"},
                            headers=w.als(w.opa))
    assert antwort.status_code == 422
    assert antwort.json()["detail"] == "Ungueltiger Kurzname"
    assert w.speicher.organisation(kurzname) is None


# --- Der Speicher im Gedaechtnis lehnt wie die Datenbank ab -------------------------------------

def test_speicher_lehnt_ungueltigen_markennamen_ab():
    s = SpeicherImGedaechtnis()
    for kurzname in ("marke-b", "Markeb", "1marke", "a" * 32):
        with pytest.raises(KurznameUngueltig):
            s.organisation_anlegen(kurzname, "Marke")
    with pytest.raises(KurznameUngueltig):
        s.organisation_anlegen("Plattform", "Plattform", "ueber")
    assert s.organisationen() == []
    assert s.organisation_anlegen("plattform-eins", "Plattform", "ueber").art == "ueber"   # '-' nur bei 'ueber'
