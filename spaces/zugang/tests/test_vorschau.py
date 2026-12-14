"""Die Vorschau: nachgestellte Daten, nur auf 127.0.0.1, nicht im Abbild."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from spaces.zugang.tests import vorschau
from spaces.zugang.tests.hilfen import Welt

ORDNER = Path(__file__).resolve().parents[1]


def _zugang(welt: Welt, kennung: str, kurzname: str = "acme") -> dict:
    antwort = welt.client.get("/v1/zugang", params={"organization": kurzname}, headers=welt.als(kennung))
    assert antwort.status_code == 200, antwort.text
    return antwort.json()["access"]


def test_ein_konto_in_zwei_organisationen():
    welt = vorschau.welt_bauen()
    dan = welt.auth.konten[vorschau.DAN]
    antwort = welt.client.get("/v1/organisationen", headers=welt.als(dan))
    assert [o["slug"] for o in antwort.json()["organizations"]] == ["acme", "andere"]
    assert welt.auth.passwoerter[dan] == Welt.PASSWORT


def test_vorschau_konto_mit_ueber_und_zwei_marken():
    welt = vorschau.welt_bauen()
    konto = welt.auth.konten[vorschau.VORSCHAU]
    assert welt.auth.passwoerter[konto] == Welt.PASSWORT
    antwort = welt.client.get("/v1/organisationen", headers=welt.als(konto))
    zeilen = {o["slug"]: o for o in antwort.json()["organizations"]}
    assert set(zeilen) == {"plattform", "vibemind", "markeb"}
    assert zeilen["plattform"]["art"] == "ueber" and zeilen["plattform"]["admin"] is True
    assert zeilen["vibemind"] == {"id": zeilen["vibemind"]["id"], "slug": "vibemind", "name": "VibeMind",
                                  "admin": True, "art": "marke", "via": "mitglied"}
    assert zeilen["markeb"]["art"] == "marke" and zeilen["markeb"]["via"] == "ueber"
    assert _zugang(welt, konto, "markeb")["spaces"] == ["ideas", "sales"]


def test_die_alten_konten_sehen_die_marken_nicht():
    welt = vorschau.welt_bauen()
    for kennung, slugs in ((welt.ada, ["acme"]), (welt.ben, ["acme"]), (welt.cas, ["andere"])):
        antwort = welt.client.get("/v1/organisationen", headers=welt.als(kennung))
        assert [o["slug"] for o in antwort.json()["organizations"]] == slugs


def test_bereiche_einer_person_einschraenken_und_wieder_freigeben():
    welt = vorschau.welt_bauen()
    assert _zugang(welt, welt.ben)["spaces"] == ["ideas", "marketing", "sales"]
    assert vorschau.befehl(welt, "bereiche acme ben@example.invalid sales,ideas\n") == "ok bereiche ideas,sales"
    assert _zugang(welt, welt.ben)["spaces"] == ["ideas", "sales"]
    assert _zugang(welt, welt.ada)["spaces"] == ["ideas", "marketing", "sales"], "nur die genannte Person"
    assert vorschau.befehl(welt, "bereiche acme ben@example.invalid -") == "ok bereiche -"
    assert _zugang(welt, welt.ben)["spaces"] == ["ideas", "marketing", "sales"]


def test_sperren_und_entsperren_laesst_die_bereiche_stehen():
    welt = vorschau.welt_bauen()
    vorschau.befehl(welt, "bereiche acme ben@example.invalid ideas")
    assert vorschau.befehl(welt, "sperren acme ben@example.invalid Bitte beim Admin melden") == "ok gesperrt"
    zugang = _zugang(welt, welt.ben)
    assert zugang["blocked"]["level"] == "member"
    assert zugang["blocked"]["message"] == "Bitte beim Admin melden"
    assert zugang["spaces"] == []
    assert vorschau.befehl(welt, "entsperren acme ben@example.invalid") == "ok entsperrt"
    zugang = _zugang(welt, welt.ben)
    assert zugang["blocked"] is None
    assert zugang["spaces"] == ["ideas"]


@pytest.mark.parametrize("zeile", [
    "loeschen acme ben@example.invalid",
    "bereiche acme",
    "bereiche acme ben@example.invalid",
    "bereiche acme ben@example.invalid Ideas",
    "bereiche acme ben@example.invalid ideas,../x",
    "bereiche gibtsnicht ben@example.invalid ideas",
    "bereiche acme niemand@example.invalid ideas",
    "sperren andere ben@example.invalid",
])
def test_falsche_befehle_aendern_nichts(zeile):
    welt = vorschau.welt_bauen()
    assert vorschau.befehl(welt, zeile).startswith("fehler ")
    assert _zugang(welt, welt.ben)["spaces"] == ["ideas", "marketing", "sales"]


def test_leere_zeile_und_ende():
    welt = vorschau.welt_bauen()
    assert vorschau.befehl(welt, "  \n") == ""
    assert vorschau.befehl(welt, "ende\n") == "ende"


def test_bindet_nur_die_eigene_maschine():
    assert vorschau.HOST == "127.0.0.1"
    server = vorschau.server_bauen(vorschau.welt_bauen(), 8179)
    assert server.config.host == "127.0.0.1"
    assert server.config.port == 8179
    # eine andere Adresse laesst sich nicht waehlen
    with pytest.raises(SystemExit):
        vorschau.parser_bauen().parse_args(["--host", "0.0.0.0"])
    assert vorschau.parser_bauen().parse_args([]).port == 8179


def test_der_dienst_der_vorschau_meldet_an():
    welt = vorschau.welt_bauen()
    client = TestClient(vorschau.server_bauen(welt, 8179).config.app)
    nein = client.post("/v1/anmelden", json={"mail": "ben@example.invalid", "passwort": "falsch-falsch-falsch"})
    assert nein.status_code == 401
    ja = client.post("/v1/anmelden", json={"mail": "ben@example.invalid", "passwort": Welt.PASSWORT})
    assert ja.status_code == 200
    token = ja.json()["access_token"]
    zugang = client.get("/v1/zugang", params={"organization": "acme"}, headers={"Authorization": "Bearer " + token})
    assert zugang.json()["access"]["spaces"] == ["ideas", "marketing", "sales"]


def test_steht_nicht_im_abbild():
    kopien = [z for z in (ORDNER / "Dockerfile").read_text(encoding="utf-8").splitlines()
              if re.match(r"\s*(COPY|ADD)\b", z) or z.startswith("     spaces/")]
    assert kopien, "Dockerfile ohne COPY?"
    assert not any("tests" in z or "vorschau" in z for z in kopien)
    assert not (ORDNER / "vorschau.py").exists(), "neben dienst.py kaeme die Datei ueber *.py ins Abbild"
