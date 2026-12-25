"""Verwaltung der Teams: anlegen, umbenennen, loeschen, Mitglieder zuordnen.

Welt: acme mit ada (Admin) und ben; andere mit cas (Admin); opa ist Betreiber.
"""
from __future__ import annotations

import itertools
import logging
import uuid

import pytest

from spaces.zugang import schluessel as schluessel_form
from spaces.zugang.tests.hilfen import UeberWelt, Welt

T = "/v1/verwaltung/acme/teams"
_frisch = itertools.count(1)


@pytest.fixture
def w() -> Welt:
    welt = Welt()
    welt.speicher.team_anlegen(welt.acme.id, "laden1", "Laden 1")
    return welt


def _aufruf(w: Welt, art: str, kopf: dict):
    if art == "get":
        return w.client.get(T, headers=kopf)
    if art == "post":
        return w.client.post(T, json={"kurzname": f"neu{next(_frisch)}", "name": "Neu"}, headers=kopf)
    if art == "patch":
        return w.client.patch(f"{T}/laden1", json={"name": "Laden Eins"}, headers=kopf)
    return w.client.put(f"{T}/laden1/mitglieder/{w.ben}", headers=kopf)


@pytest.mark.parametrize("art", ["get", "post", "patch", "put"])
def test_nur_verwalter(w, art):
    assert _aufruf(w, art, {}).status_code == 401
    assert _aufruf(w, art, w.als(w.ben)).status_code == 403
    assert _aufruf(w, art, w.als(w.cas)).status_code == 403
    assert 200 <= _aufruf(w, art, w.als(w.ada)).status_code < 300
    assert 200 <= _aufruf(w, art, w.als(w.opa)).status_code < 300
    klartext, hash_wert = schluessel_form.erzeugen("vmk_")
    w.speicher.schluessel_anlegen(w.acme.id, "dienst", hash_wert, None)
    assert _aufruf(w, art, w.mit(klartext)).status_code == 401


def test_loeschen_nur_verwalter(w):
    for kopf, status in (({}, 401), (w.als(w.ben), 403), (w.als(w.cas), 403)):
        assert w.client.delete(f"{T}/laden1", headers=kopf).status_code == status
    assert w.speicher.team(w.acme.id, "laden1") is not None


def test_team_anlegen_und_liste(w):
    antwort = w.client.post(T, json={"kurzname": "laden2", "name": "Laden 2"}, headers=w.als(w.ada))
    assert antwort.status_code == 201
    assert antwort.json() == {"team": {"kurzname": "laden2", "name": "Laden 2", "mitglieder": [], "personen": 1}}
    liste = w.client.get(T, headers=w.als(w.ada)).json()["teams"]
    assert liste == [{"kurzname": "laden1", "name": "Laden 1", "mitglieder": [], "personen": 1},
                     {"kurzname": "laden2", "name": "Laden 2", "mitglieder": [], "personen": 1}]


def test_name_wird_gekuerzt(w):
    antwort = w.client.post(T, json={"kurzname": "laden2", "name": "  Laden 2 "}, headers=w.als(w.ada))
    assert antwort.json()["team"]["name"] == "Laden 2"


@pytest.mark.parametrize("kurzname", ["Laden1", "l", "laden_1", "-laden", "laden 1", "a" * 32])
def test_kurzname_in_falscher_form(w, kurzname):
    antwort = w.client.post(T, json={"kurzname": kurzname, "name": "X"}, headers=w.als(w.ada))
    assert antwort.status_code == 422
    assert [t.kurzname for t in w.speicher.teams(w.acme.id)] == ["laden1"]


def test_team_doppelt(w):
    antwort = w.client.post(T, json={"kurzname": "laden1", "name": "Noch einmal"}, headers=w.als(w.ada))
    assert antwort.status_code == 409 and antwort.json() == {"detail": "Dieses Team gibt es schon"}
    assert w.speicher.team(w.acme.id, "laden1").name == "Laden 1"


def test_team_gehoert_seiner_organisation(w):
    assert w.client.post("/v1/verwaltung/andere/teams", json={"kurzname": "laden1", "name": "L"},
                         headers=w.als(w.cas)).status_code == 201
    assert [t["kurzname"] for t in w.client.get(T, headers=w.als(w.ada)).json()["teams"]] == ["laden1"]
    assert w.client.patch("/v1/verwaltung/andere/teams/laden1", json={"name": "X"},
                          headers=w.als(w.ada)).status_code == 403


def test_umbenennen(w):
    kopf = w.als(w.ada)
    antwort = w.client.patch(f"{T}/laden1", json={"name": "Neu"}, headers=kopf)
    assert antwort.status_code == 200 and antwort.json() == {"team": {"kurzname": "laden1", "name": "Neu",
                                                                      "mitglieder": [], "personen": 1}}
    assert w.client.patch(f"{T}/laden1", json={"name": "  "}, headers=kopf).status_code == 422
    assert w.client.patch(f"{T}/gibtsnicht", json={"name": "X"}, headers=kopf).status_code == 404
    assert w.client.patch(f"{T}/Laden1", json={"name": "X"}, headers=kopf).status_code == 404
    assert w.client.patch(f"{T}/laden1", json={"name": "a\x07b"}, headers=kopf).status_code == 422
    assert w.client.patch(f"{T}/laden1", json={"name": "X", "kurzname": "y"}, headers=kopf).status_code == 422
    assert w.speicher.team(w.acme.id, "laden1").name == "Neu"


def test_mitglied_zuordnen_und_entfernen(w):
    kopf = w.als(w.ada)
    m = f"{T}/laden1/mitglieder/{w.ben}"
    assert w.client.put(m, headers=kopf).status_code == 204
    assert w.client.put(m, headers=kopf).status_code == 204
    assert w.client.get(T, headers=kopf).json()["teams"][0]["mitglieder"] == [w.ben]
    assert w.client.delete(m, headers=kopf).status_code == 204
    assert w.client.get(T, headers=kopf).json()["teams"][0]["mitglieder"] == []
    unbekannt = str(uuid.uuid4())
    for weg in (f"{T}/laden1/mitglieder/{unbekannt}", f"{T}/laden1/mitglieder/kein-konto",
                f"{T}/gibtsnicht/mitglieder/{w.ben}", f"{T}/laden1/mitglieder/{w.cas}"):
        assert w.client.put(weg, headers=kopf).status_code == 404, weg
        assert w.client.delete(weg, headers=kopf).status_code == 404, weg


def test_loeschen(w):
    w.speicher.team_mitglied_setzen(w.acme.id, "laden1", w.ben)
    assert w.client.delete(f"{T}/laden1", headers=w.als(w.ada)).status_code == 204
    assert w.client.get(T, headers=w.als(w.ada)).json()["teams"] == []
    assert w.speicher.team_mitglieder(w.acme.id, "laden1") == []
    assert w.client.delete(f"{T}/laden1", headers=w.als(w.ada)).status_code == 404


def test_log_nennt_org_team_konto_und_durch(w, caplog):
    caplog.set_level(logging.DEBUG, logger="zugang")
    kopf = w.als(w.ada)
    w.client.post(T, json={"kurzname": "laden2", "name": "Laden 2"}, headers=kopf)
    w.client.patch(f"{T}/laden2", json={"name": "Zwei"}, headers=kopf)
    w.client.put(f"{T}/laden2/mitglieder/{w.ben}", headers=kopf)
    w.client.delete(f"{T}/laden2/mitglieder/{w.ben}", headers=kopf)
    w.client.delete(f"{T}/laden2", headers=kopf)
    text = caplog.text
    for zeile in (f"Team angelegt: org=acme team=laden2 durch={w.ada}",
                  f"Team umbenannt: org=acme team=laden2 durch={w.ada}",
                  f"Team-Mitglied gesetzt: org=acme team=laden2 konto={w.ben} durch={w.ada}",
                  f"Team-Mitglied entfernt: org=acme team=laden2 konto={w.ben} durch={w.ada}",
                  f"Team geloescht: org=acme team=laden2 durch={w.ada}"):
        assert zeile in text, zeile


def test_admin_der_ueber_loescht_kein_team_und_ordnet_keinen_admin_zu():
    w = UeberWelt()
    s = w.speicher
    s.mitglied_anlegen(w.markeb.id, w.cas, "cas@example.invalid", True, True)       # direkter Admin der Marke
    s.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", False, True)      # gewoehnliches Mitglied
    mt = "/v1/verwaltung/markeb/teams"
    kopf = w.als(w.ben)                                                              # Admin der uebergeordneten
    assert w.client.post(mt, json={"kurzname": "laden1", "name": "Laden 1"}, headers=kopf).status_code == 201
    assert w.client.delete(f"{mt}/laden1", headers=kopf).status_code == 403
    assert w.client.put(f"{mt}/laden1/mitglieder/{w.cas}", headers=kopf).status_code == 403
    assert w.client.put(f"{mt}/laden1/mitglieder/{w.ada}", headers=kopf).status_code == 204
    assert w.client.delete(f"{mt}/laden1/mitglieder/{w.ada}", headers=kopf).status_code == 204
    assert w.client.put(f"{mt}/laden1/mitglieder/{w.cas}", headers=w.als(w.cas)).status_code == 204
    assert w.client.delete(f"{mt}/laden1/mitglieder/{w.cas}", headers=kopf).status_code == 403
    assert s.team_mitglieder(w.markeb.id, "laden1") == [w.cas]
    assert w.client.delete(f"{mt}/laden1", headers=w.als(w.opa)).status_code == 204
    assert s.team(w.markeb.id, "laden1") is None


def test_personen_zaehlt_wie_die_team_liste():
    # Die Zahl kommt aus team_personen: Zugeordnete, direkte Admins und die Admins der uebergeordneten bei
    # Mitarbeit (ben); ein direkter Admin, der auch dort Admin ist, zaehlt einmal.
    w = UeberWelt()
    s = w.speicher
    s.mitglied_anlegen(w.markeb.id, w.cas, "cas@example.invalid", True, True)
    s.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", False, True)
    s.team_anlegen(w.markeb.id, "laden1", "Laden 1")
    kopf = w.als(w.opa)
    zahl = lambda: w.client.get("/v1/verwaltung/markeb/teams", headers=kopf).json()["teams"][0]["personen"]
    assert zahl() == 2                                               # cas direkt, ben ueber die uebergeordnete
    s.team_mitglied_setzen(w.markeb.id, "laden1", w.ada)
    assert zahl() == 3
    s.mitglied_anlegen(w.plattform.id, w.cas, "cas@example.invalid", True, True)
    assert zahl() == 3
    s.team_anlegen(w.markec.id, "laden1", "Laden 1")                # ohne Mitarbeit: ben zaehlt nicht
    assert w.client.get("/v1/verwaltung/markec/teams", headers=kopf).json()["teams"][0]["personen"] == 0
