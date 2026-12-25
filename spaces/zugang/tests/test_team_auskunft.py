"""Team-Schluessel und die Auskunft GET /v1/team/{org}/{team}.

Welt: acme mit ada (Admin) und ben; Teams laden1 (ben) und laden2 (leer). Der Team-Schluessel entsteht
wie beim Betreiber ueber die Verwaltung. Alle Nummern und Kennungen sind erkennbar erfunden.
"""
from __future__ import annotations

import json

import pytest

from spaces.zugang import schluessel as schluessel_form
from spaces.zugang.tests.hilfen import UeberWelt, Welt

S = "/v1/verwaltung/acme/schluessel"


def team_schluessel(w: Welt, team: str = "laden1", org: str = "acme", kopf: dict | None = None) -> tuple[str, str]:
    antwort = w.client.post(f"/v1/verwaltung/{org}/schluessel", json={"name": team, "team_auskunft": team},
                            headers=kopf or w.als(w.ada))
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["klartext"], antwort.json()["schluessel"]["id"]


def frage(w: Welt, kopf: dict, team: str = "laden1", org: str = "acme"):
    return w.client.get(f"/v1/team/{org}/{team}", headers=kopf)


@pytest.fixture
def w() -> Welt:
    welt = Welt()
    s = welt.speicher
    s.team_anlegen(welt.acme.id, "laden1", "Laden 1")
    s.team_anlegen(welt.acme.id, "laden2", "Laden 2")
    s.team_mitglied_setzen(welt.acme.id, "laden1", welt.ben)
    return welt


def test_liste_mit_admins_und_kanaelen(w):
    w.speicher.kanal_setzen(w.acme.id, w.ben, "whatsapp", "+490000000001", w.zeit[0])
    klartext, _ = team_schluessel(w)
    antwort = frage(w, w.mit(klartext))
    assert antwort.status_code == 200
    assert antwort.json() == {
        "organization": {"id": w.acme.id, "slug": "acme"},
        "team": {"kurzname": "laden1", "name": "Laden 1"},
        "mitglieder": [
            {"konto": w.ada, "name": "ada@example.invalid", "admin": True, "kanaele": [], "blocked": None},
            {"konto": w.ben, "name": "ben@example.invalid", "admin": False,
             "kanaele": [{"kanal": "whatsapp", "kennung": "+490000000001", "bestaetigt_am": int(w.zeit[0])}],
             "blocked": None},
        ]}


def test_admins_stehen_in_jedem_team(w):
    klartext, _ = team_schluessel(w, "laden2")
    assert [m["konto"] for m in frage(w, w.mit(klartext), "laden2").json()["mitglieder"]] == [w.ada]


def test_telegram_kennung_steht_in_der_auskunft(w):
    w.speicher.kanal_setzen(w.acme.id, w.ben, "telegram", "1000000001", w.zeit[0])
    w.speicher.kanal_setzen(w.acme.id, w.ben, "whatsapp", "+490000000001", w.zeit[0])
    klartext, _ = team_schluessel(w)
    ben = frage(w, w.mit(klartext)).json()["mitglieder"][1]
    assert ben["kanaele"] == [{"kanal": "telegram", "kennung": "1000000001", "bestaetigt_am": int(w.zeit[0])},
                              {"kanal": "whatsapp", "kennung": "+490000000001", "bestaetigt_am": int(w.zeit[0])}]


def test_gesperrtes_mitglied_steht_mit_sperre(w):
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, True, None, "x")
    klartext, _ = team_schluessel(w)
    antwort = frage(w, w.mit(klartext))
    assert antwort.status_code == 200
    ada, ben = antwort.json()["mitglieder"]
    assert ben["blocked"] == {"reason": "blocked", "level": "member", "message": "x"}
    assert ada["blocked"] is None


def test_gesperrte_organisation_sperrt_jeden_und_bleibt_200(w):
    klartext, _ = team_schluessel(w)
    w.speicher.regel_setzen(w.acme.id, "organization", w.acme.id, True, ["ideas"], "Pause")
    antwort = frage(w, w.mit(klartext))
    assert antwort.status_code == 200
    assert [m["blocked"] for m in antwort.json()["mitglieder"]] == [
        {"reason": "blocked", "level": "organization", "message": "Pause"}] * 2


def test_schluessel_fuer_team_a_bekommt_b_nicht(w):
    klartext, _ = team_schluessel(w)
    koerper = []
    for team, org in (("laden2", "acme"), ("gibtsnicht", "acme"), ("laden1", "andere"), ("Laden1", "acme"),
                      ("laden1", "gibtsnicht"), ("laden1", "ACME")):
        antwort = frage(w, w.mit(klartext), team, org)
        assert antwort.status_code == 403, (team, org)
        koerper.append(antwort.json())
    assert all(k == {"detail": "Kein Zugang zu dieser Organisation"} for k in koerper)


def test_menschen_bekommen_403(w):
    for wer in (w.ada, w.ben, w.opa):
        assert frage(w, w.als(wer)).status_code == 403


def test_ohne_oder_mit_falscher_anmeldung_401(w):
    assert frage(w, {}).status_code == 401
    assert frage(w, w.mit("vmk_" + "a" * 43)).status_code == 401


def test_andere_schluessel_bekommen_403(w):
    frei = w.client.post(S, json={"name": "frei"}, headers=w.als(w.ada)).json()["klartext"]
    von_ben = w.client.post(S, json={"name": "ben", "konto": w.ben}, headers=w.als(w.ada)).json()["klartext"]
    assert frage(w, w.mit(frei)).status_code == 403
    assert frage(w, w.mit(von_ben)).status_code == 403


def test_gesperrter_team_schluessel_403_widerrufener_401(w):
    klartext, sid = team_schluessel(w)
    kopf = w.als(w.ada)
    assert w.client.patch(f"{S}/{sid}", json={"gesperrt": True}, headers=kopf).status_code == 200
    assert frage(w, w.mit(klartext)).status_code == 403
    assert w.client.patch(f"{S}/{sid}", json={"gesperrt": False}, headers=kopf).status_code == 200
    assert frage(w, w.mit(klartext)).status_code == 200
    assert w.client.delete(f"{S}/{sid}", headers=kopf).status_code == 204
    assert frage(w, w.mit(klartext)).status_code == 401


def test_team_schluessel_oeffnet_keinen_space(w):
    # 403 statt 200 mit leerer Liste: der Einlass laesst bei einem Aufruf ohne Bereich jede 200 durch.
    klartext, sid = team_schluessel(w)
    for organisation in ("acme", "andere"):
        antwort = w.client.get("/v1/zugang", params={"organization": organisation}, headers=w.mit(klartext))
        assert antwort.status_code == 403 and antwort.json() == {"detail": "Kein Zugang zu dieser Organisation"}
    kopf = w.als(w.ada)
    for bereiche in (["ideas"], None, []):
        antwort = w.client.patch(f"{S}/{sid}", json={"bereiche": bereiche}, headers=kopf)
        assert antwort.status_code == 422 and antwort.json() == {"detail": "Ein Team-Schluessel hat keine Bereiche"}
    assert w.speicher.regel(w.acme.id, "key", sid).bereiche == frozenset()
    bild = next(s for s in w.client.get(S, headers=kopf).json()["schluessel"] if s["id"] == sid)
    assert bild["team_auskunft"] == "laden1" and bild["wirksam"] == [] and bild["konto"] is None


def test_team_schluessel_der_uebergeordneten_oeffnet_keine_marke():
    w = UeberWelt()
    w.speicher.team_anlegen(w.plattform.id, "laden1", "Laden 1")
    w.speicher.org_bereich_aufnehmen(w.markeb.id, "custom-eigen")
    klartext, _ = team_schluessel(w, org="plattform", kopf=w.als(w.ben))
    for organisation in ("markeb", "markec", "plattform"):
        antwort = w.client.get("/v1/zugang", params={"organization": organisation}, headers=w.mit(klartext))
        assert antwort.status_code == 403 and antwort.json() == {"detail": "Kein Zugang zu dieser Organisation"}


def test_team_schluessel_anlegen_falsch(w):
    kopf = w.als(w.ada)
    for koerper, text in (({"name": "x", "team_auskunft": "gibtsnicht"}, "Dieses Team gibt es nicht"),
                          ({"name": "x", "team_auskunft": "Laden1"}, "Dieses Team gibt es nicht"),
                          ({"name": "x", "team_auskunft": "laden1", "konto": w.ben},
                           "Ein Team-Schluessel gehoert keinem Mitglied"),
                          ({"name": "x", "team_auskunft": "laden1", "bereiche": ["ideas"]},
                           "Ein Team-Schluessel hat keine Bereiche"),
                          ({"name": "x", "team_auskunft": "laden1", "bereiche": None},
                           "Ein Team-Schluessel hat keine Bereiche")):
        antwort = w.client.post(S, json=koerper, headers=kopf)
        assert antwort.status_code == 422 and antwort.json() == {"detail": text}, koerper
    assert w.client.post(S, json={"name": "x", "team_auskunft": "laden1"}, headers=w.als(w.ben)).status_code == 403
    assert w.speicher.schluessel_liste(w.acme.id) == []

    antwort = w.client.post(S, json={"name": "laden1", "team_auskunft": "laden1"}, headers=kopf)
    assert antwort.status_code == 201
    klartext = antwort.json()["klartext"]
    assert schluessel_form.form_gueltig(klartext, "vmk_") and antwort.text.count(klartext) == 1
    assert antwort.json()["schluessel"]["team_auskunft"] == "laden1"
    w.client.post(S, json={"name": "frei"}, headers=kopf)
    liste = w.client.get(S, headers=kopf)
    assert klartext not in liste.text
    assert sorted((s["name"], s["team_auskunft"]) for s in liste.json()["schluessel"]) == [
        ("frei", None), ("laden1", "laden1")]


def test_admin_der_uebergeordneten_legt_keinen_team_schluessel_an():
    w = UeberWelt()
    w.speicher.team_anlegen(w.markeb.id, "laden1", "Laden 1")
    mb = "/v1/verwaltung/markeb/schluessel"
    antwort = w.client.post(mb, json={"name": "laden1", "team_auskunft": "laden1"}, headers=w.als(w.ben))
    assert antwort.status_code == 403 and w.speicher.schluessel_liste(w.markeb.id) == []
    # Einen schon angelegten Team-Schluessel sperrt oder widerruft er ebenfalls nicht.
    klartext, sid = team_schluessel(w, org="markeb", kopf=w.als(w.opa))
    assert w.client.patch(f"{mb}/{sid}", json={"gesperrt": True}, headers=w.als(w.ben)).status_code == 403
    assert w.client.delete(f"{mb}/{sid}", headers=w.als(w.ben)).status_code == 403
    assert frage(w, w.mit(klartext), org="markeb").status_code == 200


def test_team_loeschen_macht_den_schluessel_ungueltig(w):
    klartext, sid = team_schluessel(w)
    assert w.client.delete("/v1/verwaltung/acme/teams/laden1", headers=w.als(w.ada)).status_code == 204
    assert frage(w, w.mit(klartext)).status_code == 401
    assert w.speicher.schluessel_liste(w.acme.id) == []


def test_mitglied_entfernt_fehlt_sofort(w):
    klartext, _ = team_schluessel(w)
    assert [m["konto"] for m in frage(w, w.mit(klartext)).json()["mitglieder"]] == [w.ada, w.ben]
    assert w.client.delete(f"/v1/verwaltung/acme/teams/laden1/mitglieder/{w.ben}",
                           headers=w.als(w.ada)).status_code == 204
    assert [m["konto"] for m in frage(w, w.mit(klartext)).json()["mitglieder"]] == [w.ada]


# --- Admins der uebergeordneten in der Team-Liste einer Marke (Entscheidung des Betreibers 25.12.) ---

@pytest.fixture
def u() -> UeberWelt:
    welt = UeberWelt()
    s = welt.speicher
    s.mitglied_anlegen(welt.markeb.id, welt.cas, "cas@example.invalid", True, True)     # direkter Admin der Marke
    s.mitglied_anlegen(welt.markeb.id, welt.ada, "ada@example.invalid", False, True)    # gewoehnlich, im Team
    welt.dora = welt.auth.konto("dora@example.invalid", Welt.PASSWORT)
    s.mitglied_anlegen(welt.plattform.id, welt.dora, "dora@example.invalid", False, True)  # gewoehnlich, oben
    s.team_anlegen(welt.markeb.id, "laden1", "Laden 1")
    s.team_mitglied_setzen(welt.markeb.id, "laden1", welt.ada)
    s.kanal_setzen(welt.plattform.id, welt.ben, "whatsapp", "+490000000002", welt.zeit[0])
    return welt


def test_admins_der_uebergeordneten_stehen_in_der_team_liste_der_marke(u):
    klartext, _ = team_schluessel(u, org="markeb", kopf=u.als(u.cas))
    mitglieder = frage(u, u.mit(klartext), org="markeb").json()["mitglieder"]
    assert [(m["konto"], m["admin"]) for m in mitglieder] == [(u.ada, False), (u.cas, True), (u.ben, True)]
    assert mitglieder[2] == {"konto": u.ben, "name": "ben@example.invalid", "admin": True,
                             "kanaele": [{"kanal": "whatsapp", "kennung": "+490000000002",
                                          "bestaetigt_am": int(u.zeit[0])}],
                             "blocked": None}
    assert u.dora not in json.dumps(mitglieder)


def test_ohne_mitarbeit_stehen_admins_der_uebergeordneten_nicht_darin(u):
    klartext, _ = team_schluessel(u, org="markeb", kopf=u.als(u.cas))
    u.speicher.ueber_mitarbeit_setzen(u.markeb.id, False)
    assert [m["konto"] for m in frage(u, u.mit(klartext), org="markeb").json()["mitglieder"]] == [u.ada, u.cas]


def test_gesperrter_admin_der_uebergeordneten_steht_mit_sperre(u):
    klartext, _ = team_schluessel(u, org="markeb", kopf=u.als(u.cas))
    u.speicher.regel_setzen(u.plattform.id, "member", u.ben, True, None, "pause")
    ben = frage(u, u.mit(klartext), org="markeb").json()["mitglieder"][2]
    assert ben["konto"] == u.ben and ben["blocked"] == {"reason": "blocked", "level": "member", "message": "pause"}


def test_admin_der_uebergeordneten_der_direkt_mitglied_ist_steht_nur_einmal(u):
    u.speicher.mitglied_anlegen(u.markeb.id, u.ben, "ben@example.invalid", False, True)
    klartext, _ = team_schluessel(u, org="markeb", kopf=u.als(u.cas))
    # Direkt Mitglied, nicht Admin und nicht im Team: Dann gilt allein die direkte Mitgliedschaft.
    assert [m["konto"] for m in frage(u, u.mit(klartext), org="markeb").json()["mitglieder"]] == [u.ada, u.cas]
