"""Auskunft, Liste der Organisationen und Verwaltung ueber die uebergeordnete Organisation.

Welt: plattform (art 'ueber', Bereiche ideas, marketing, sales), ben Admin dort; Marke markeb
(ideas, sales) mit Mitarbeit; Marke markec (ideas) ohne Mitarbeit der uebergeordneten.
"""
from __future__ import annotations

import pytest

from spaces.zugang import schluessel
from spaces.zugang.tests.hilfen import UeberWelt, Welt


@pytest.fixture()
def w() -> UeberWelt:
    return UeberWelt()


def frage(w: Welt, kopf: dict, org: str):
    return w.client.get("/v1/zugang", params={"organization": org}, headers=kopf)


def schluessel_fuer(w: Welt, org, konto=None) -> tuple[str, str]:
    klartext, hash_wert = schluessel.erzeugen()
    zeile = w.speicher.schluessel_anlegen(org.id, "dienst", hash_wert, konto)
    return klartext, zeile.id


def test_ueber_mitglied_bekommt_marke(w):
    antwort = frage(w, w.als(w.ben), "markeb")
    assert antwort.status_code == 200
    assert antwort.json() == {
        "organization": {"id": w.markeb.id, "slug": "markeb", "art": "marke", "ueber": "plattform"},
        "subject": {"kind": "member", "id": w.ben, "mail": "ben@example.invalid", "via": "ueber"},
        "access": {"blocked": None, "spaces": ["ideas", "sales"]},
    }


def test_ohne_mitarbeit_kein_zugang(w):
    assert frage(w, w.als(w.ben), "markec").status_code == 403


def test_direkte_sperre_wird_nicht_umgangen(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ben, "ben@example.invalid", False, True)
    w.speicher.regel_setzen(w.markeb.id, "member", w.ben, True, None, "gesperrt")
    antwort = frage(w, w.als(w.ben), "markeb")
    assert antwort.status_code == 200
    koerper = antwort.json()
    assert koerper["access"] == {"blocked": {"reason": "blocked", "level": "member", "message": "gesperrt"},
                                 "spaces": []}
    assert koerper["subject"]["via"] == "mitglied"


def test_direkte_regel_gilt_vor_der_ueber(w):
    # Direkte Mitgliedschaft mit eigener Einschraenkung: die Bereiche aus der uebergeordneten zaehlen nicht.
    w.speicher.mitglied_anlegen(w.markeb.id, w.ben, "ben@example.invalid", False, True)
    w.speicher.regel_setzen(w.markeb.id, "member", w.ben, None, ["ideas"], "")
    koerper = frage(w, w.als(w.ben), "markeb").json()
    assert koerper["access"]["spaces"] == ["ideas"]
    assert koerper["subject"]["via"] == "mitglied"


def test_schluessel_der_ueber_gilt_fuer_marke(w):
    klartext, sid = schluessel_fuer(w, w.plattform)
    antwort = frage(w, w.mit(klartext), "markeb")
    assert antwort.status_code == 200
    koerper = antwort.json()
    assert koerper["subject"] == {"kind": "key", "id": sid, "via": "ueber"}
    assert koerper["access"] == {"blocked": None, "spaces": ["ideas", "sales"]}


def test_persoenlicher_schluessel_der_ueber_folgt_direkter_sperre(w):
    # ben ist direkt in markeb gesperrt: sein Schluessel der uebergeordneten umgeht das nicht.
    w.speicher.mitglied_anlegen(w.markeb.id, w.ben, "ben@example.invalid", False, True)
    w.speicher.regel_setzen(w.markeb.id, "member", w.ben, True, None, "gesperrt")
    klartext, sid = schluessel_fuer(w, w.plattform, konto=w.ben)
    antwort = frage(w, w.mit(klartext), "markeb")
    assert antwort.status_code == 200
    koerper = antwort.json()
    assert koerper["subject"] == {"kind": "key", "id": sid, "via": "mitglied"}
    assert koerper["access"] == {"blocked": {"reason": "blocked", "level": "member", "message": "gesperrt"},
                                 "spaces": []}


def test_persoenlicher_schluessel_der_ueber_folgt_direkten_bereichen(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ben, "ben@example.invalid", False, True)
    w.speicher.regel_setzen(w.markeb.id, "member", w.ben, None, ["ideas"], "")
    klartext, sid = schluessel_fuer(w, w.plattform, konto=w.ben)
    koerper = frage(w, w.mit(klartext), "markeb").json()
    assert koerper["subject"] == {"kind": "key", "id": sid, "via": "mitglied"}
    assert koerper["access"] == {"blocked": None, "spaces": ["ideas"]}


def test_persoenlicher_schluessel_der_ueber_gesperrt_bleibt_in_der_marke_gesperrt(w):
    # Der Schluessel ist in der uebergeordneten gesperrt: die direkte Mitgliedschaft seines Kontos hebt das nicht auf.
    w.speicher.mitglied_anlegen(w.markeb.id, w.ben, "ben@example.invalid", False, True)
    klartext, sid = schluessel_fuer(w, w.plattform, konto=w.ben)
    w.speicher.regel_setzen(w.plattform.id, "key", sid, True, None, "schluessel aus")
    koerper = frage(w, w.mit(klartext), "markeb").json()
    assert koerper["subject"] == {"kind": "key", "id": sid, "via": "mitglied"}
    assert koerper["access"] == {"blocked": {"reason": "blocked", "level": "key", "message": "schluessel aus"},
                                 "spaces": []}


def test_persoenlicher_schluessel_der_ueber_eingeschraenkt_bleibt_in_der_marke_eingeschraenkt(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ben, "ben@example.invalid", False, True)
    w.speicher.regel_setzen(w.markeb.id, "member", w.ben, None, ["ideas", "sales"], "")
    klartext, sid = schluessel_fuer(w, w.plattform, konto=w.ben)
    w.speicher.regel_setzen(w.plattform.id, "key", sid, None, ["ideas"], "")
    koerper = frage(w, w.mit(klartext), "markeb").json()
    assert koerper["subject"] == {"kind": "key", "id": sid, "via": "mitglied"}
    assert koerper["access"] == {"blocked": None, "spaces": ["ideas"]}


def test_persoenlicher_schluessel_der_ueber_custom_space_der_marke_bleibt(w):
    w.speicher.regel_setzen(w.markeb.id, "organization", w.markeb.id, None, ["belege", "ideas", "sales"], "")
    w.speicher.mitglied_anlegen(w.markeb.id, w.ben, "ben@example.invalid", False, True)
    klartext, sid = schluessel_fuer(w, w.plattform, konto=w.ben)
    w.speicher.regel_setzen(w.plattform.id, "key", sid, None, ["ideas"], "")
    koerper = frage(w, w.mit(klartext), "markeb").json()
    assert koerper["access"] == {"blocked": None, "spaces": ["belege", "ideas"]}


def test_persoenlicher_schluessel_der_ueber_ohne_direkte_mitgliedschaft(w):
    klartext, sid = schluessel_fuer(w, w.plattform, konto=w.ben)
    koerper = frage(w, w.mit(klartext), "markeb").json()
    assert koerper["subject"] == {"kind": "key", "id": sid, "via": "ueber"}
    assert koerper["access"] == {"blocked": None, "spaces": ["ideas", "sales"]}


def test_schluessel_der_ueber_nicht_ohne_mitarbeit(w):
    klartext, _ = schluessel_fuer(w, w.plattform)
    assert frage(w, w.mit(klartext), "markec").status_code == 403


def test_schluessel_einer_marke_gilt_nicht_fuer_andere(w):
    klartext, _ = schluessel_fuer(w, w.markeb)
    assert frage(w, w.mit(klartext), "markec").status_code == 403
    assert frage(w, w.mit(klartext), "plattform").status_code == 403
    eigen = frage(w, w.mit(klartext), "markeb").json()
    assert eigen["subject"]["via"] == "mitglied"


def test_sperre_in_der_ueber_gilt_in_der_marke(w):
    w.speicher.regel_setzen(w.plattform.id, "member", w.ben, True, None, "pause")
    koerper = frage(w, w.als(w.ben), "markeb").json()
    assert koerper["access"] == {"blocked": {"reason": "blocked", "level": "member", "message": "pause"},
                                 "spaces": []}


def test_ueber_selbst_hat_kein_ueber_feld(w):
    koerper = frage(w, w.als(w.ben), "plattform").json()
    assert koerper["organization"] == {"id": w.plattform.id, "slug": "plattform", "art": "ueber"}
    assert koerper["subject"]["via"] == "mitglied"


def test_fremde_marke_ohne_ueber_bleibt_403(w):
    # ada ist nur in acme Mitglied, nicht in der uebergeordneten.
    assert frage(w, w.als(w.ada), "markeb").status_code == 403


def test_liste_enthaelt_marken_ueber(w):
    antwort = w.client.get("/v1/organisationen", headers=w.als(w.ben))
    assert antwort.status_code == 200
    zeilen = {o["slug"]: o for o in antwort.json()["organizations"]}
    assert zeilen["plattform"] == {"id": w.plattform.id, "slug": "plattform", "name": "Plattform",
                                   "admin": True, "art": "ueber", "via": "mitglied"}
    assert zeilen["markeb"] == {"id": w.markeb.id, "slug": "markeb", "name": "Marke B",
                                "admin": True, "art": "marke", "via": "ueber"}
    assert "markec" not in zeilen
    assert [o["slug"] for o in antwort.json()["organizations"]] == sorted(zeilen)


def test_liste_direkt_vor_ueber(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ben, "ben@example.invalid", False, True)
    zeilen = [o for o in w.client.get("/v1/organisationen", headers=w.als(w.ben)).json()["organizations"]
              if o["slug"] == "markeb"]
    assert zeilen == [{"id": w.markeb.id, "slug": "markeb", "name": "Marke B",
                       "admin": False, "art": "marke", "via": "mitglied"}]


def test_admin_der_ueber_verwaltet_marke(w):
    assert w.client.get("/v1/verwaltung/markeb/mitglieder", headers=w.als(w.ben)).status_code == 200
    assert w.client.get("/v1/verwaltung/markec/mitglieder", headers=w.als(w.ben)).status_code == 403


def test_gesperrter_admin_der_ueber_verwaltet_nicht(w):
    w.speicher.regel_setzen(w.plattform.id, "member", w.ben, True, None, "")
    assert w.client.get("/v1/verwaltung/markeb/mitglieder", headers=w.als(w.ben)).status_code == 403


def test_mitglied_ohne_admin_der_ueber_verwaltet_nicht(w):
    w.speicher.mitglied_admin_setzen(w.plattform.id, w.ben, False)
    assert w.client.get("/v1/verwaltung/markeb/mitglieder", headers=w.als(w.ben)).status_code == 403


def test_direktes_mitglied_verwaltet_nur_ueber_die_direkte_rolle(w):
    # Direkt Mitglied ohne Admin in der Marke: der Admin in der uebergeordneten hilft dann nicht.
    w.speicher.mitglied_anlegen(w.markeb.id, w.ben, "ben@example.invalid", False, True)
    assert w.client.get("/v1/verwaltung/markeb/mitglieder", headers=w.als(w.ben)).status_code == 403


def test_org_bild_kennt_art_und_mitarbeit(w):
    koerper = w.client.get("/v1/verwaltung/markeb/mitglieder", headers=w.als(w.ben)).json()
    assert koerper["organization"]["art"] == "marke"
    assert koerper["organization"]["ueber_mitarbeit"] is True
