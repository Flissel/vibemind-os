"""Kanaele in der Verwaltung: WhatsApp-Nummer eintragen, Telegram-Code ausstellen, Kanal entfernen.

Welt: acme mit ada (Admin) und ben; andere mit cas (Admin); opa ist Betreiber. Alle Nummern und
Kennungen sind erkennbar erfunden.
"""
from __future__ import annotations

import logging
import re
import uuid

import pytest

from spaces.zugang.tests.hilfen import UeberWelt, Welt

TEAMS = "/v1/verwaltung/acme/teams"


@pytest.fixture
def w() -> Welt:
    return Welt()


def k(w: Welt, konto: str | None = None, org: str = "acme") -> str:
    return f"/v1/verwaltung/{org}/mitglieder/{konto or w.ben}/kanaele"


def test_nummer_wird_international_gespeichert(w):
    antwort = w.client.put(k(w) + "/whatsapp", json={"nummer": "0049 000 0000001"}, headers=w.als(w.ada))
    assert antwort.status_code == 200
    assert antwort.json() == {"kanal": {"kanal": "whatsapp", "kennung": "+490000000001",
                                        "bestaetigt_am": int(w.zeit[0])}}
    liste = w.client.get(TEAMS, headers=w.als(w.ada)).json()
    assert liste["kanaele"] == [{"konto": w.ben, "kanal": "whatsapp", "kennung": "+490000000001",
                                 "bestaetigt_am": int(w.zeit[0])}]


def test_falsche_nummer_422_ohne_echo(w):
    antwort = w.client.put(k(w) + "/whatsapp", json={"nummer": "000 0000001"}, headers=w.als(w.ada))
    assert antwort.status_code == 422
    assert antwort.json() == {"detail": "Das ist keine Telefonnummer in internationaler Schreibweise (+49...)"}
    assert "0000001" not in antwort.text
    assert w.speicher.kanaele(w.acme.id) == []


@pytest.mark.parametrize("nummer", ["+49 000 0000001" + " " * 30, "+49\n0000000001", "+49\x000000000001"])
def test_auch_die_formpruefung_nennt_die_nummer_nicht(w, nummer):
    antwort = w.client.put(k(w) + "/whatsapp", json={"nummer": nummer}, headers=w.als(w.ada))
    assert antwort.status_code == 422
    assert "0000001" not in antwort.text and "000000000" not in antwort.text
    assert w.speicher.kanaele(w.acme.id) == []


def test_nummer_eines_anderen_409(w):
    assert w.client.put(k(w) + "/whatsapp", json={"nummer": "+49 000 0000001"},
                        headers=w.als(w.ada)).status_code == 200
    antwort = w.client.put(k(w, w.ada) + "/whatsapp", json={"nummer": "+49 (0) 000 000-0001"},
                           headers=w.als(w.ada))
    assert antwort.status_code == 409
    assert antwort.json() == {"detail": "Diese Nummer ist schon einem anderen Konto zugeordnet"}
    assert "0000001" not in antwort.text
    assert [x.konto_kennung for x in w.speicher.kanaele(w.acme.id)] == [w.ben]


def test_nummer_einer_anderen_organisation_409(w):
    w.speicher.kanal_setzen(w.andere.id, w.cas, "whatsapp", "+490000000001", w.zeit[0])
    antwort = w.client.put(k(w) + "/whatsapp", json={"nummer": "+490000000001"}, headers=w.als(w.ada))
    assert antwort.status_code == 409 and w.speicher.kanaele(w.acme.id) == []


def test_nummer_ersetzen(w):
    kopf = w.als(w.ada)
    w.client.put(k(w) + "/whatsapp", json={"nummer": "+490000000001"}, headers=kopf)
    w.zeit[0] += 60
    antwort = w.client.put(k(w) + "/whatsapp", json={"nummer": "+490000000002"}, headers=kopf)
    assert antwort.status_code == 200 and antwort.json()["kanal"]["bestaetigt_am"] == int(w.zeit[0])
    assert [x.kennung for x in w.speicher.kanaele(w.acme.id)] == ["+490000000002"]


def test_telegram_nie_von_hand(w):
    kopf = w.als(w.ada)
    assert w.client.put(k(w) + "/telegram", json={"nummer": "1000000001"}, headers=kopf).status_code in (404, 405)
    assert w.client.put(k(w) + "/whatsapp", json={"kennung": "1000000001"}, headers=kopf).status_code == 422
    assert w.client.post(k(w) + "/telegram", json={"kennung": "1000000001"}, headers=kopf).status_code in (404, 405)
    assert w.speicher.kanaele(w.acme.id) == []


def test_verwaltung_zeigt_keine_telegram_kennung(w):
    w.speicher.kanal_setzen(w.acme.id, w.ben, "telegram", "1000000001", w.zeit[0])
    antwort = w.client.get(TEAMS, headers=w.als(w.ada))
    assert antwort.json()["kanaele"] == [{"konto": w.ben, "kanal": "telegram", "kennung": None,
                                          "bestaetigt_am": int(w.zeit[0])}]
    assert "1000000001" not in antwort.text


def test_code_genau_einmal(w):
    antwort = w.client.post(k(w) + "/telegram/code", headers=w.als(w.ada))
    assert antwort.status_code == 201
    code = antwort.json()["code"]
    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{5}-[A-HJ-NP-Z2-9]{5}", code)
    assert antwort.json() == {"code": code, "gueltig_bis": int(w.zeit[0] + 900)}
    liste = w.client.get(TEAMS, headers=w.als(w.ada)).text
    gespeichert = repr(vars(w.speicher))
    for form in (code, code.replace("-", "")):
        assert form not in liste and form not in gespeichert
    zweiter = w.client.post(k(w) + "/telegram/code", headers=w.als(w.ada)).json()["code"]
    assert zweiter != code


def test_kanal_entfernen(w):
    kopf = w.als(w.ada)
    w.client.put(k(w) + "/whatsapp", json={"nummer": "+490000000001"}, headers=kopf)
    w.speicher.kanal_setzen(w.acme.id, w.ben, "telegram", "1000000001", w.zeit[0])
    assert w.client.delete(k(w) + "/whatsapp", headers=kopf).status_code == 204
    assert [x.kanal for x in w.speicher.kanaele(w.acme.id)] == ["telegram"]
    assert w.client.delete(k(w) + "/telegram", headers=kopf).status_code == 204
    assert w.speicher.kanaele(w.acme.id) == []
    antwort = w.client.delete(k(w) + "/fax", headers=kopf)
    assert antwort.status_code == 404 and antwort.json() == {"detail": "Diesen Kanal gibt es nicht"}


def test_nur_verwalter(w):
    for kopf, status in (({}, 401), (w.als(w.ben), 403), (w.als(w.cas), 403)):
        assert w.client.put(k(w) + "/whatsapp", json={"nummer": "+490000000001"}, headers=kopf).status_code == status
        assert w.client.post(k(w) + "/telegram/code", headers=kopf).status_code == status
        assert w.client.delete(k(w) + "/whatsapp", headers=kopf).status_code == status
    unbekannt = k(w, str(uuid.uuid4()))
    kopf = w.als(w.ada)
    assert w.client.put(unbekannt + "/whatsapp", json={"nummer": "+490000000001"}, headers=kopf).status_code == 404
    assert w.client.post(unbekannt + "/telegram/code", headers=kopf).status_code == 404
    assert w.client.delete(unbekannt + "/whatsapp", headers=kopf).status_code == 404
    assert w.client.put(k(w, w.cas) + "/whatsapp", json={"nummer": "+490000000001"}, headers=kopf).status_code == 404
    assert w.speicher.kanaele(w.acme.id) == [] and w.speicher.kanaele(w.andere.id) == []
    assert w.client.put(k(w) + "/whatsapp", json={"nummer": "+490000000001"},
                        headers=w.als(w.opa)).status_code == 200


def test_kanal_eines_admins_nur_die_organisation_selbst():
    w = UeberWelt()
    s = w.speicher
    s.mitglied_anlegen(w.markeb.id, w.cas, "cas@example.invalid", True, True)      # direkter Admin der Marke
    s.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", False, True)     # gewoehnliches Mitglied
    kopf = w.als(w.ben)                                                             # Admin der uebergeordneten
    admin = k(w, w.cas, "markeb")
    assert w.client.put(admin + "/whatsapp", json={"nummer": "+490000000001"}, headers=kopf).status_code == 403
    assert w.client.post(admin + "/telegram/code", headers=kopf).status_code == 403
    assert w.client.delete(admin + "/whatsapp", headers=kopf).status_code == 403
    assert s.kanaele(w.markeb.id) == []
    gewoehnlich = k(w, w.ada, "markeb")
    assert w.client.put(gewoehnlich + "/whatsapp", json={"nummer": "+490000000002"}, headers=kopf).status_code == 200
    assert w.client.post(gewoehnlich + "/telegram/code", headers=kopf).status_code == 201
    assert w.client.delete(gewoehnlich + "/whatsapp", headers=kopf).status_code == 204
    assert w.client.put(admin + "/whatsapp", json={"nummer": "+490000000001"},
                        headers=w.als(w.cas)).status_code == 200


def test_keine_nummer_keine_kennung_kein_code_im_log(w, caplog):
    caplog.set_level(logging.DEBUG)
    kopf = w.als(w.ada)
    assert w.client.put(k(w) + "/whatsapp", json={"nummer": "0049 000 0000001"}, headers=kopf).status_code == 200
    assert w.client.put(k(w, w.ada) + "/whatsapp", json={"nummer": "+490000000001"},
                        headers=kopf).status_code == 409
    assert w.client.put(k(w) + "/whatsapp", json={"nummer": "000 0000001"}, headers=kopf).status_code == 422
    code = w.client.post(k(w) + "/telegram/code", headers=kopf).json()["code"]
    assert w.client.delete(k(w) + "/whatsapp", headers=kopf).status_code == 204
    text = caplog.text
    assert "0000001" not in text and code not in text and code.replace("-", "") not in text
    assert f"Kanal eingetragen: org=acme konto={w.ben} kanal=whatsapp durch={w.ada}" in text
    assert f"Telegram-Code ausgestellt: org=acme konto={w.ben} durch={w.ada}" in text
    assert f"Kanal entfernt: org=acme konto={w.ben} kanal=whatsapp durch={w.ada}" in text
