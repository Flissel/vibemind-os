"""Abnahme Stufe 1 (Entwurf, Abschnitt 10): ein Test je Punkt, nur ueber die Vorschau.

Alles laeuft so, wie eine Person im Browser es tut: Person im Umschalter "Sicht als" waehlen,
dann die Wege unter /v1 aufrufen. Kein Test greift auf den Speicher zu. Jeder Test baut seine
eigene Vorschau mit frischer Beispielfirma, die Reihenfolge der Tests ist also egal.

    python -m pytest spaces/portfolio/tests/test_abnahme.py -q -p no:cacheprovider
"""
from __future__ import annotations

import warnings
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Callable, Iterator

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.tests.vorschau import vorschau_app

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)

KUNDENPORTAL = "Neues Kundenportal"
HANDBUCH = "Handbuch für Partner"
NUR_LESEN = {"GET", "HEAD", "OPTIONS"}


@contextmanager
def vorschau() -> Iterator[TestClient]:
    with TestClient(vorschau_app(T)) as client:
        yield client


@pytest.fixture
def v() -> Iterator[TestClient]:
    with vorschau() as client:
        yield client


# --- Wie eine Person im Browser ---------------------------------------------------------------
def sicht_als(v: TestClient, name: str) -> None:
    """Im Umschalter "Sicht als" die Person mit diesem Namen waehlen."""
    kennung = next(p["id"] for p in v.get("/vorschau/personen").json() if p["name"] == name)
    assert v.post("/vorschau/sicht-als", json={"mitglied_id": kennung}).status_code == 200
    assert v.get("/v1/ich").json()["mitglied"]["name"] == name


def abteilungen(v: TestClient) -> dict[str, str]:
    """Name der Abteilung -> Kennung."""
    return {a["name"]: a["id"] for a in v.get("/v1/abteilungen").json()}


def eigenes_portfolio(v: TestClient) -> list[dict]:
    """Die Projekte im Portfolio der Abteilung der gewaehlten Person."""
    abteilung = v.get("/v1/ich").json()["mitglied"]["abteilung"]["id"]
    antwort = v.get(f"/v1/portfolios/{abteilung}")
    assert antwort.status_code == 200
    return antwort.json()["projekte"]


def im_eigenen_portfolio(v: TestClient, name: str) -> dict:
    treffer = [p for p in eigenes_portfolio(v) if p["name"] == name]
    assert len(treffer) == 1, f"{name} steht {len(treffer)}-mal im Portfolio"
    return treffer[0]


def projekt_id(v: TestClient, name: str) -> str:
    """Kennung eines Projekts, gesucht ueber alle Portfolios."""
    for kennung in abteilungen(v).values():
        for p in v.get(f"/v1/portfolios/{kennung}").json()["projekte"]:
            if p["name"] == name:
                return p["id"]
    raise AssertionError(f"{name} steht in keinem Portfolio")


def projekt(v: TestClient, name: str) -> dict:
    return v.get(f"/v1/projekte/{projekt_id(v, name)}").json()


def anteil_von(v: TestClient, name: str, abteilung: str) -> dict:
    return next(a for a in projekt(v, name)["anteile"] if a["abteilung"]["name"] == abteilung)


def offenes_paket(v: TestClient, name: str, abteilung: str) -> dict:
    return next(p for p in anteil_von(v, name, abteilung)["arbeitspakete"] if p["stand"] == "offen")


def schreibende_wege(v: TestClient) -> set[tuple[str, str]]:
    """Jeder Weg der App, der etwas aendern kann, als (Methode, Pfad), so wie die App ihn kennt."""
    return {(methode, weg.path) for weg in v.app.routes
            for methode in (getattr(weg, "methods", None) or ()) if methode not in NUR_LESEN}


def alles_sichtbare(v: TestClient) -> dict:
    """Was die gewaehlte Person sieht: sich selbst, alle Portfolios und jedes Projekt mit Verlauf."""
    portfolios = {name: v.get(f"/v1/portfolios/{kennung}").json() for name, kennung in abteilungen(v).items()}
    kennungen = sorted({p["id"] for pf in portfolios.values() for p in pf["projekte"]})
    return {"ich": v.get("/v1/ich").json(), "portfolios": portfolios,
            "projekte": {k: v.get(f"/v1/projekte/{k}").json() for k in kennungen}}


# --- Abnahme ----------------------------------------------------------------------------------
def test_1_ein_datensatz_drei_portfolios(v):
    """Ein Projekt in drei Portfolios ist ein Datensatz; keine zweite Kopie, kein Einlegen von Hand."""
    kennung = {}
    for person in ("Ilja", "Kemal", "Milo"):
        sicht_als(v, person)
        kennung[person] = im_eigenen_portfolio(v, KUNDENPORTAL)["id"]
    assert len(set(kennung.values())) == 1, kennung
    einzig = kennung["Ilja"]
    assert {a["abteilung"]["name"] for a in v.get(f"/v1/projekte/{einzig}").json()["anteile"]} == {
        "IT", "Kundenservice", "Marketing"}

    # Kein schreibender Weg fuer Projekt oder Portfolio, auch nicht fuer die Vorschau.
    wege = schreibende_wege(v)
    assert wege, "die App hat gar keinen schreibenden Weg: so prueft der Test nichts"
    assert not [w for w in wege if "portfolio" in w[1] or w[1].rstrip("/") in {"/v1/projekte",
                                                                                "/v1/projekte/{projekt_id}"}]
    assert not [w for w in wege if w[0] == "DELETE"]

    # Auch wer es von Hand versucht, kommt nicht durch, und es aendert sich nichts.
    sicht_als(v, "Kira")  # Projektleitung des Kundenportals
    ab = abteilungen(v)
    vorher = alles_sichtbare(v)
    versuche = [
        ("POST", "/v1/projekte", {"name": KUNDENPORTAL, "art": "intern", "auftraggeber": "Geschäftsführung"}),
        ("POST", f"/v1/portfolios/{ab['Kundenservice']}", {"projekt_id": einzig}),
        ("PUT", f"/v1/portfolios/{ab['Kundenservice']}", {"projekt_id": einzig}),
        ("POST", f"/v1/portfolios/{ab['Kundenservice']}/projekte", {"projekt_id": projekt_id(v, "Newsletter-Umzug")}),
        ("PUT", f"/v1/projekte/{einzig}", {"name": KUNDENPORTAL + " (Kopie)"}),
        ("DELETE", f"/v1/projekte/{einzig}", None),
    ]
    for methode, pfad, rumpf in versuche:
        antwort = v.request(methode, pfad, json=rumpf)
        assert antwort.status_code in {404, 405}, (methode, pfad, antwort.status_code)
        assert set(antwort.json()) == {"fehler"}
    # Ein zweiter Anteil derselben Abteilung wuerde das Projekt doppelt ins Portfolio legen: 409.
    doppelt = v.post(f"/v1/projekte/{einzig}/anteile",
                     json={"abteilung_id": ab["IT"], "start_monat": "2026-12", "end_monat": "2027-01"})
    assert doppelt.status_code == 409
    assert alles_sichtbare(v) == vorher


def test_2_it_erledigt_alle_sehen_56(v):
    """Erledigt die IT ein Arbeitspaket, zeigen alle drei Portfolios beim naechsten Laden 56 %."""
    portfolios = ("Ilja", "Kemal", "Milo")  # je eine Person aus IT, Kundenservice, Marketing
    vorher = {}
    for person in portfolios:
        sicht_als(v, person)
        vorher[person] = im_eigenen_portfolio(v, KUNDENPORTAL)["fortschritt"]["prozent"]
    assert vorher == {"Ilja": 46, "Kemal": 46, "Milo": 46}

    sicht_als(v, "Ilja")
    paket = offenes_paket(v, KUNDENPORTAL, "IT")
    assert paket["aufwand_pt"] == 10
    antwort = v.put(f"/v1/arbeitspakete/{paket['id']}/stand", json={"stand": "erledigt"})
    assert antwort.status_code == 200
    assert antwort.json()["erledigt_von"] == "Ilja"

    nachher = {}
    for person in portfolios:
        sicht_als(v, person)
        nachher[person] = im_eigenen_portfolio(v, KUNDENPORTAL)["fortschritt"]
    stand = {"prozent": 56, "erledigt_pt": 56, "gesamt_pt": 100, "ungeplant": []}
    assert nachher == {"Ilja": stand, "Kemal": stand, "Milo": stand}


def test_3_ausgang_46(v):
    """Der Stand aus dem Beispiel in 8.3: 40 von 50, 6 von 30, 0 von 20, zusammen 46 von 100."""
    sicht_als(v, "Kemal")  # das Bild in 8.3 ist das Portfolio des Kundenservice
    p = im_eigenen_portfolio(v, KUNDENPORTAL)
    assert (p["name"], p["stand"]) == (KUNDENPORTAL, "laeuft")
    assert p["fortschritt"] == {"prozent": 46, "erledigt_pt": 46, "gesamt_pt": 100, "ungeplant": []}
    assert {a["abteilung"]["name"]: (a["prozent"], a["erledigt_pt"], a["gesamt_pt"], a["eigen"])
            for a in p["anteile"]} == {
        "IT": (80, 40, 50, False), "Marketing": (20, 6, 30, False), "Kundenservice": (0, 0, 20, True)}


# Fuer jeden schreibenden Weg: wer ihn darf, und ein Rumpf, den er ohne Prozentzahl annimmt.
# Ein neuer schreibender Weg ohne Eintrag hier laesst test_4 scheitern, bis er eingetragen ist.
def _anteil_anlegen(v: TestClient) -> tuple[str, dict]:
    sicht_als(v, "Kira")  # Projektleitung; dem Handbuch fehlt noch ein Anteil der IT
    return (f"/v1/projekte/{projekt_id(v, HANDBUCH)}/anteile",
            {"abteilung_id": abteilungen(v)["IT"], "start_monat": "2026-12", "end_monat": "2027-01"})


def _paket_anlegen(v: TestClient) -> tuple[str, dict]:
    sicht_als(v, "Ida")  # Leitung IT
    return f"/v1/anteile/{anteil_von(v, KUNDENPORTAL, 'IT')['id']}/arbeitspakete", {"titel": "Nacharbeit",
                                                                                    "aufwand_pt": 5}


def _stand_setzen(v: TestClient) -> tuple[str, dict]:
    sicht_als(v, "Ilja")  # Mitarbeit IT
    return f"/v1/arbeitspakete/{offenes_paket(v, KUNDENPORTAL, 'IT')['id']}/stand", {"stand": "erledigt"}


def _aufwand_setzen(v: TestClient) -> tuple[str, dict]:
    sicht_als(v, "Ida")
    return f"/v1/arbeitspakete/{offenes_paket(v, KUNDENPORTAL, 'IT')['id']}/aufwand", {"aufwand_pt": 12}


def _sicht_als(v: TestClient) -> tuple[str, dict]:
    sicht_als(v, "Ilja")
    milo = next(p["id"] for p in v.get("/vorschau/personen").json() if p["name"] == "Milo")
    return "/vorschau/sicht-als", {"mitglied_id": milo}


GUELTIG: dict[tuple[str, str], Callable[[TestClient], tuple[str, dict]]] = {
    ("POST", "/v1/projekte/{projekt_id}/anteile"): _anteil_anlegen,
    ("POST", "/v1/anteile/{anteil_id}/arbeitspakete"): _paket_anlegen,
    ("PUT", "/v1/arbeitspakete/{paket_id}/stand"): _stand_setzen,
    ("PUT", "/v1/arbeitspakete/{paket_id}/aufwand"): _aufwand_setzen,
    ("POST", "/vorschau/sicht-als"): _sicht_als,
}


def test_4_keine_prozentzahl(v):
    """Jeder schreibende Weg lehnt `prozent` und `fortschritt` im Rumpf mit 422 ab, auch neben gueltigen Angaben."""
    wege = schreibende_wege(v)
    assert wege == set(GUELTIG), (
        f"schreibende Wege ohne Fall in der Abnahme: {sorted(wege - set(GUELTIG))}; "
        f"Faelle ohne Weg: {sorted(set(GUELTIG) - wege)}")

    for methode, vorlage in sorted(wege):
        with vorschau() as frisch:  # jeder Weg auf einer frischen Beispielfirma
            pfad, gueltig = GUELTIG[(methode, vorlage)](frisch)
            vorher = alles_sichtbare(frisch)
            for feld in ("prozent", "fortschritt"):
                for rumpf in ({feld: 100}, {**gueltig, feld: 100}):
                    antwort = frisch.request(methode, pfad, json=rumpf)
                    assert antwort.status_code == 422, (methode, vorlage, rumpf, antwort.status_code)
                    assert set(antwort.json()) == {"fehler"}
            assert alles_sichtbare(frisch) == vorher, (methode, vorlage)
            # Gegenprobe: ohne die Prozentzahl nimmt derselbe Weg dieselben Angaben an.
            antwort = frisch.request(methode, pfad, json=gueltig)
            assert 200 <= antwort.status_code < 300, (methode, vorlage, antwort.status_code, antwort.text)


def test_5_marketing_paket_nicht_als_it(v):
    """Ein Arbeitspaket des Marketings laesst sich nicht als IT abschliessen (403, der Wert bleibt)."""
    sicht_als(v, "Milo")
    paket = offenes_paket(v, KUNDENPORTAL, "Marketing")
    vorher = alles_sichtbare(v)

    for person in ("Ilja", "Ida", "Gesa"):  # Mitarbeit, Leitung und Geschaeftsfuehrung der IT
        sicht_als(v, person)
        antwort = v.put(f"/v1/arbeitspakete/{paket['id']}/stand", json={"stand": "erledigt"})
        assert antwort.status_code == 403, (person, antwort.status_code)
        assert set(antwort.json()) == {"fehler"}

    sicht_als(v, "Milo")
    assert alles_sichtbare(v) == vorher
    marketing = anteil_von(v, KUNDENPORTAL, "Marketing")
    assert next(p for p in marketing["arbeitspakete"] if p["id"] == paket["id"])["stand"] == "offen"
    assert marketing["prozent"] == 20
    assert im_eigenen_portfolio(v, KUNDENPORTAL)["fortschritt"]["prozent"] == 46

    # Gegenprobe: das Marketing selbst kann es.
    antwort = v.put(f"/v1/arbeitspakete/{paket['id']}/stand", json={"stand": "erledigt"})
    assert antwort.status_code == 200
    assert antwort.json()["erledigt_von"] == "Milo"


def test_6_alles_im_verlauf(v):
    """Anteil, Paket, Stand und Aufwand: genau vier neue Eintraege im Verlauf, je mit Art und Namen."""
    sicht_als(v, "Kira")  # Projektleitung des Handbuchs
    kennung = projekt_id(v, HANDBUCH)
    vorher = v.get(f"/v1/projekte/{kennung}").json()["verlauf"]

    anteil = v.post(f"/v1/projekte/{kennung}/anteile",
                    json={"abteilung_id": abteilungen(v)["IT"], "start_monat": "2026-12", "end_monat": "2027-02"})
    assert anteil.status_code == 201

    sicht_als(v, "Ida")  # Leitung IT plant
    paket = v.post(f"/v1/anteile/{anteil.json()['id']}/arbeitspakete", json={"titel": "Druckvorlage", "aufwand_pt": 4})
    assert paket.status_code == 201
    paket_id = paket.json()["id"]

    sicht_als(v, "Ilja")  # Mitarbeit IT schliesst ab
    assert v.put(f"/v1/arbeitspakete/{paket_id}/stand", json={"stand": "erledigt"}).status_code == 200

    sicht_als(v, "Ida")  # Leitung IT korrigiert den Aufwand
    assert v.put(f"/v1/arbeitspakete/{paket_id}/aufwand", json={"aufwand_pt": 6}).status_code == 200

    nachher = v.get(f"/v1/projekte/{kennung}").json()["verlauf"]
    assert len(nachher) == len(vorher) + 4
    assert nachher[4:] == vorher, "aeltere Eintraege bleiben, wie sie waren"
    neu = list(reversed(nachher[:4]))  # der Verlauf steht mit dem neuesten oben
    assert [(e["art"], e["urheber"]) for e in neu] == [
        ("anteil_angelegt", "Kira"), ("paket_angelegt", "Ida"), ("paket_stand", "Ilja"), ("paket_aufwand", "Ida")]
    assert [(e["alt"], e["neu"]) for e in neu] == [
        ("", "IT"), ("", "Druckvorlage (4 PT)"), ("offen", "Druckvorlage: erledigt"), ("4", "Druckvorlage: 6 PT")]
    assert all(e["zeit"] for e in neu)
