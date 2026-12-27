"""Vertrag mit Sales: was dessen Anmeldung ueber VibeMind aus zwei Antworten dieses Dienstes liest.

Sales liegt in einem eigenen Repo (`sales-mcp/vibemind_anmeldung.py`, dazu eine unveraenderte Kopie von
`einlass.py`) und fragt bei jeder Anfrage aus der App. Es liest nur, was `gelesen_zugang` und `gelesen_rollen`
herausgreifen, und den Status. Wird hier ein Test rot, muss zuerst Sales angepasst und ausgerollt werden:

    GET /v1/zugang          ob die Person hinein darf und wer sie ist
    GET /v1/organisationen  ob sie Admin der Marke oder Betreiber ist; davon haengt das Freigeben ab
"""
from __future__ import annotations

import pytest

from spaces.zugang import schluessel
from spaces.zugang.tests.hilfen import UeberWelt


@pytest.fixture()
def w() -> UeberWelt:
    return UeberWelt()


def frage_zugang(w: UeberWelt, kopf: dict, org: str):
    return w.client.get("/v1/zugang", params={"organization": org}, headers=kopf)


def frage_rollen(w: UeberWelt, kopf: dict):
    return w.client.get("/v1/organisationen", headers=kopf)


def gelesen_zugang(w: UeberWelt, kennung: str, org: str) -> dict:
    antwort = frage_zugang(w, w.als(kennung), org)
    assert antwort.status_code == 200
    koerper = antwort.json()
    wer, zugang = koerper["subject"], koerper["access"]
    # Sales unterscheidet null und Objekt; was im Objekt steht, liest es nicht.
    assert zugang["blocked"] is None or isinstance(zugang["blocked"], dict)
    return {"slug": koerper["organization"]["slug"], "kind": wer["kind"], "id": wer["id"], "mail": wer["mail"],
            "gesperrt": zugang["blocked"] is not None, "spaces": zugang["spaces"]}


def gelesen_rollen(w: UeberWelt, kennung: str) -> dict:
    """`betreiber` und je Kurzname `admin`. Sales verwirft die ganze Antwort, wenn eine Zeile nicht passt."""
    antwort = frage_rollen(w, w.als(kennung))
    assert antwort.status_code == 200
    koerper = antwort.json()
    zeilen = koerper["organizations"]
    assert isinstance(koerper["betreiber"], bool) and isinstance(zeilen, list)
    assert all(isinstance(z["slug"], str) and isinstance(z["admin"], bool) for z in zeilen)
    return {"betreiber": koerper["betreiber"], "admin": {z["slug"]: z["admin"] for z in zeilen}}


def person(kennung: str, mail: str, org: str, *spaces: str, gesperrt: bool = False) -> dict:
    return {"slug": org, "kind": "member", "id": kennung, "mail": mail, "gesperrt": gesperrt, "spaces": list(spaces)}


def test_admin(w):
    assert gelesen_zugang(w, w.ada, "acme") == person(
        w.ada, "ada@example.invalid", "acme", "ideas", "marketing", "sales")
    assert gelesen_rollen(w, w.ada) == {"betreiber": False, "admin": {"acme": True}}


def test_mitglied(w):
    # ben ist Admin der uebergeordneten; in acme zaehlt nur seine direkte Mitgliedschaft ohne Admin.
    assert gelesen_zugang(w, w.ben, "acme") == person(
        w.ben, "ben@example.invalid", "acme", "ideas", "marketing", "sales")
    assert gelesen_rollen(w, w.ben)["admin"]["acme"] is False


def test_betreiber_braucht_eine_mitgliedschaft(w):
    assert frage_zugang(w, w.als(w.opa), "acme").status_code == 403
    assert gelesen_rollen(w, w.opa) == {"betreiber": True, "admin": {}}
    w.speicher.mitglied_anlegen(w.acme.id, w.opa, "opa@example.invalid", False, True)
    assert gelesen_zugang(w, w.opa, "acme") == person(
        w.opa, "opa@example.invalid", "acme", "ideas", "marketing", "sales")
    assert gelesen_rollen(w, w.opa) == {"betreiber": True, "admin": {"acme": False}}


@pytest.mark.parametrize("admin", [True, False])
def test_mitglied_der_uebergeordneten(w, admin):
    w.speicher.mitglied_admin_setzen(w.plattform.id, w.ben, admin)
    assert gelesen_zugang(w, w.ben, "markeb") == person(w.ben, "ben@example.invalid", "markeb", "ideas", "sales")
    assert gelesen_rollen(w, w.ben) == {
        "betreiber": False, "admin": {"acme": False, "andere": admin, "markeb": admin, "plattform": admin}}


@pytest.mark.parametrize("ebene", ["member", "organization"])
def test_gesperrt(w, ebene):
    w.speicher.regel_setzen(w.acme.id, ebene, w.ada if ebene == "member" else w.acme.id, True, None, "")
    assert gelesen_zugang(w, w.ada, "acme") == person(w.ada, "ada@example.invalid", "acme", gesperrt=True)
    # Die Liste kennt die Sperre nicht. Darum fragt Sales immer zuerst /v1/zugang.
    assert gelesen_rollen(w, w.ada)["admin"] == {"acme": True}


def test_ohne_bereich_sales(w):
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, None, ["ideas"], "")
    assert gelesen_zugang(w, w.ben, "acme") == person(w.ben, "ben@example.invalid", "acme", "ideas")


def test_abgelehnt_nur_mit_401_und_403(w):
    assert frage_zugang(w, w.als(w.cas), "acme").status_code == 403           # Mitglied einer anderen Marke
    abgelaufen = w.mit(w.paar.token(w.ada, ablauf_in=-120))
    assert frage_zugang(w, abgelaufen, "acme").status_code == 401
    assert frage_rollen(w, abgelaufen).status_code == 401


@pytest.mark.parametrize("art", ["marke", "admin", "betreiber", "uebergeordnete", "team"])
def test_schluessel_bekommt_nie_die_rollen(w, art):
    w.speicher.mitglied_anlegen(w.acme.id, w.opa, "opa@example.invalid", True, True)
    w.speicher.team_anlegen(w.acme.id, "vertrieb", "Vertrieb")
    org, konto, team = {"marke": (w.acme, None, None), "admin": (w.acme, w.ada, None),
                        "betreiber": (w.acme, w.opa, None), "uebergeordnete": (w.plattform, None, None),
                        "team": (w.acme, None, "vertrieb")}[art]
    klartext, hash_wert = schluessel.erzeugen()
    w.speicher.schluessel_anlegen(org.id, "dienst", hash_wert, konto, team)
    assert klartext.startswith("vmk_")            # daran erkennt Sales ihn, ohne zu fragen
    assert frage_rollen(w, w.mit(klartext)).status_code == 401
    zugang = frage_zugang(w, w.mit(klartext), "markeb" if art == "uebergeordnete" else "acme")
    if art == "team":
        assert zugang.status_code == 403
    else:
        assert (zugang.status_code, zugang.json()["subject"]["kind"]) == (200, "key")
