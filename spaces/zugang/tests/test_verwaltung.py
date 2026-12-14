"""Tests der Verwaltung (Mitglieder, Schluessel) und des Betriebs (Organisationen)."""
from __future__ import annotations

import pytest

from spaces.zugang.tests.hilfen import Welt

M = "/v1/verwaltung/acme/mitglieder"
S = "/v1/verwaltung/acme/schluessel"
B = "/v1/betrieb/organisationen"


@pytest.fixture()
def w() -> Welt:
    return Welt()


def auskunft(w: Welt, kopf: dict, org: str = "acme"):
    return w.client.get("/v1/zugang", params={"organization": org}, headers=kopf)


# --- Wer darf ------------------------------------------------------------------------------------

WEGE = [("get", M, None), ("post", M, {"mail": "neu@example.invalid"}), ("get", S, None),
        ("post", S, {"name": "dienst"})]


@pytest.mark.parametrize("methode,pfad,koerper", WEGE)
def test_nur_admins_der_organisation_und_der_betreiber(w, methode, pfad, koerper):
    def ruf(kopf):
        return w.client.request(methode, pfad, json=koerper, headers=kopf)

    assert ruf({}).status_code == 401
    assert ruf(w.als(w.ben)).status_code == 403          # Mitglied ohne Admin
    assert ruf(w.als(w.cas)).status_code == 403          # Admin einer anderen Organisation
    assert ruf(w.als(w.ada)).status_code in (200, 201)
    assert ruf(w.als(w.opa)).status_code in (200, 201) or methode == "post" and pfad == M   # zweites Anlegen: 409


def test_schluessel_ist_kein_verwalter(w):
    klartext = w.client.post(S, json={"name": "dienst"}, headers=w.als(w.ada)).json()["klartext"]
    assert w.client.get(M, headers=w.mit(klartext)).status_code == 401


def test_gesperrter_admin_verwaltet_nicht_mehr(w):
    w.speicher.mitglied_anlegen(w.acme.id, w.cas, "cas@example.invalid", True, True)
    w.speicher.regel_setzen(w.acme.id, "member", w.cas, True, None, "")
    assert w.client.get(M, headers=w.als(w.cas)).status_code == 403


def test_betrieb_nur_fuer_den_betreiber(w):
    assert w.client.get(B, headers=w.als(w.ada)).status_code == 403
    assert w.client.put(B + "/acme", json={"bereiche": ["ideas"]}, headers=w.als(w.ada)).status_code == 403
    assert w.client.get(B, headers=w.als(w.opa)).status_code == 200


# --- Mitglieder ----------------------------------------------------------------------------------

def test_liste_zeigt_gesetzt_und_wirksam(w):
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, None, ["sales", "ideas"], "")
    koerper = w.client.get(M, headers=w.als(w.ada)).json()
    assert koerper["organization"]["bereiche"] == ["ideas", "marketing", "sales"]
    assert koerper["organization"]["art"] == "marke"
    assert koerper["organization"]["ueber_mitarbeit"] is True
    nach_mail = {m["mail"]: m for m in koerper["mitglieder"]}
    assert nach_mail["ben@example.invalid"] == {
        "konto": w.ben, "mail": "ben@example.invalid", "admin": False, "aktiviert": True, "gesperrt": False,
        "bereiche": ["ideas", "sales"], "meldung": "", "wirksam": ["ideas", "sales"]}
    assert nach_mail["ada@example.invalid"]["bereiche"] is None
    assert nach_mail["ada@example.invalid"]["wirksam"] == ["ideas", "marketing", "sales"]


def test_mitglied_anlegen_gibt_die_einladung_genau_einmal(w):
    antwort = w.client.post(M, json={"mail": " Neu@Example.invalid ", "bereiche": ["sales"]}, headers=w.als(w.ada))
    assert antwort.status_code == 201
    koerper = antwort.json()
    konto = koerper["mitglied"]["konto"]
    assert w.auth.konten["neu@example.invalid"] == konto
    assert koerper["mitglied"]["wirksam"] == ["sales"] and koerper["mitglied"]["admin"] is False
    link = koerper["einladung"]["link"]
    assert link.startswith("https://zugang.example.invalid/einladung#") and len(link.split("#")[1]) == 43
    assert koerper["einladung"]["gueltig_bis"] == int(w.zeit[0] + 48 * 3600)
    assert link.split("#")[1] not in w.client.get(M, headers=w.als(w.ada)).text
    # Das neue Konto ist Mitglied dieser Organisation und keiner anderen.
    assert auskunft(w, w.als(konto)).json()["access"]["spaces"] == ["sales"]
    assert auskunft(w, w.als(konto), "andere").status_code == 403


def test_vorhandenes_konto_wird_nicht_angehaengt(w):
    fremd = w.auth.konto("schon-da@example.invalid", "irgendein-passwort")      # z. B. selbst registriert
    antwort = w.client.post(M, json={"mail": "schon-da@example.invalid"}, headers=w.als(w.ada))
    assert antwort.status_code == 409
    assert w.speicher.mitglied(w.acme.id, fremd) is None
    assert auskunft(w, w.als(fremd)).status_code == 403
    assert not any(r[0] == "passwort_setzen" for r in w.auth.rufe)


@pytest.mark.parametrize("koerper", [
    {"mail": "kein-at-zeichen"}, {"mail": "a b@example.invalid"},
    {"mail": "x@example.invalid", "bereiche": ["orders"]},          # hat die Organisation nicht
    {"mail": "x@example.invalid", "bereiche": ["Sales"]},           # ungueltige Kennung
    {"mail": "x@example.invalid", "unbekannt": 1},
])
def test_mitglied_anlegen_mit_falscher_eingabe(w, koerper):
    assert w.client.post(M, json=koerper, headers=w.als(w.ada)).status_code == 422
    assert not any(r[0] == "konto_anlegen" for r in w.auth.rufe)


def test_scheitert_das_speichern_bleibt_kein_konto_zurueck(w, monkeypatch):
    def kaputt(*a, **k):
        raise RuntimeError("Datenbank weg")

    monkeypatch.setattr(w.speicher, "einladung_anlegen", kaputt)
    with pytest.raises(RuntimeError):
        w.client.post(M, json={"mail": "neu@example.invalid"}, headers=w.als(w.ada))
    assert "neu@example.invalid" not in w.auth.konten
    assert [m.mail for m in w.speicher.mitglieder(w.acme.id)] == ["ada@example.invalid", "ben@example.invalid"]


def test_mitglied_aendern_nur_gesetzte_felder(w):
    kopf = w.als(w.ada)
    pfad = f"{M}/{w.ben}"
    assert w.client.patch(pfad, json={"bereiche": ["sales"]}, headers=kopf).json()["mitglied"]["wirksam"] == ["sales"]
    gesperrt = w.client.patch(pfad, json={"gesperrt": True, "meldung": "Pause"}, headers=kopf).json()["mitglied"]
    assert gesperrt["gesperrt"] is True and gesperrt["bereiche"] == ["sales"] and gesperrt["wirksam"] == []
    assert auskunft(w, w.als(w.ben)).json()["access"]["blocked"]["message"] == "Pause"
    frei = w.client.patch(pfad, json={"gesperrt": False, "bereiche": None, "admin": True}, headers=kopf).json()["mitglied"]
    assert frei == {"konto": w.ben, "mail": "ben@example.invalid", "admin": True, "aktiviert": True, "gesperrt": False,
                    "bereiche": None, "meldung": "Pause", "wirksam": ["ideas", "marketing", "sales"]}
    assert w.client.patch(pfad, json={"bereiche": ["orders"]}, headers=kopf).status_code == 422
    assert w.client.patch(f"{M}/{w.cas}", json={"admin": True}, headers=kopf).status_code == 404
    assert w.client.patch(f"{M}/keine-kennung", json={"admin": True}, headers=kopf).status_code == 404


def test_letzter_admin_bleibt(w):
    kopf, pfad = w.als(w.ada), f"{M}/{w.ada}"
    assert w.client.delete(pfad, headers=kopf).status_code == 409
    assert w.client.patch(pfad, json={"admin": False}, headers=kopf).status_code == 409
    assert w.client.patch(pfad, json={"gesperrt": True}, headers=kopf).status_code == 409
    assert w.client.delete(pfad, headers=w.als(w.opa)).status_code == 409        # auch der Betreiber nicht
    assert w.speicher.mitglied(w.acme.id, w.ada).admin is True
    assert w.client.patch(f"{M}/{w.ben}", json={"admin": True}, headers=kopf).status_code == 200
    assert w.client.patch(pfad, json={"admin": False}, headers=kopf).status_code == 200
    # Ben ist jetzt der einzige Admin; ein gesperrter zweiter Admin zaehlt nicht mit.
    w.speicher.mitglied_admin_setzen(w.acme.id, w.ada, True)
    w.speicher.regel_setzen(w.acme.id, "member", w.ada, True, None, "")
    assert w.client.delete(f"{M}/{w.ben}", headers=w.als(w.ben)).status_code == 409


def test_mitglied_loeschen_nimmt_schluessel_und_einladung_mit(w):
    kopf = w.als(w.ada)
    dan = w.auth.konto("dan@example.invalid")                      # eingeladen, Passwort noch nicht gesetzt
    w.speicher.mitglied_anlegen(w.acme.id, dan, "dan@example.invalid", False, False)
    klartext = w.client.post(S, json={"name": "dans", "konto": dan}, headers=kopf).json()["klartext"]
    link = w.client.post(f"{M}/{dan}/einladung", headers=kopf).json()["einladung"]["link"]
    assert auskunft(w, w.mit(klartext)).status_code == 200
    assert w.client.delete(f"{M}/{dan}", headers=kopf).status_code == 204
    assert auskunft(w, w.mit(klartext)).status_code == 401
    assert auskunft(w, w.als(dan)).status_code == 403
    assert w.client.post("/v1/einladung", json={"wert": link.split("#")[1],
                                                 "passwort": "ein-neues-langes-passwort"}).status_code == 404
    assert w.client.delete(f"{M}/{dan}", headers=kopf).status_code == 404


# --- Schluessel ----------------------------------------------------------------------------------

def test_schluessel_klartext_genau_einmal(w):
    kopf = w.als(w.ada)
    antwort = w.client.post(S, json={"name": " marketing-arbeiter ", "bereiche": ["marketing"]}, headers=kopf)
    assert antwort.status_code == 201
    klartext, zeile = antwort.json()["klartext"], antwort.json()["schluessel"]
    assert klartext.startswith("vmk_") and len(klartext) == 47
    assert zeile["name"] == "marketing-arbeiter" and zeile["wirksam"] == ["marketing"] and zeile["konto"] is None
    assert klartext not in w.client.get(S, headers=kopf).text
    assert auskunft(w, w.mit(klartext)).json()["access"]["spaces"] == ["marketing"]
    pfad = f"{S}/{zeile['id']}"
    assert w.client.patch(pfad, json={"gesperrt": True}, headers=kopf).json()["schluessel"]["wirksam"] == []
    assert auskunft(w, w.mit(klartext)).json()["access"]["blocked"]["level"] == "key"
    assert w.client.delete(pfad, headers=kopf).status_code == 204
    assert auskunft(w, w.mit(klartext)).status_code == 401
    assert w.client.get(S, headers=kopf).json() == {"schluessel": []}
    assert w.client.delete(pfad, headers=kopf).status_code == 404


def test_schluessel_falsche_eingabe_und_fremde_organisation(w):
    kopf = w.als(w.ada)
    assert w.client.post(S, json={"name": "x", "konto": w.cas}, headers=kopf).status_code == 422
    assert w.client.post(S, json={"name": "x", "bereiche": ["orders"]}, headers=kopf).status_code == 422
    assert w.client.post(S, json={"name": ""}, headers=kopf).status_code == 422
    fremd = w.client.post("/v1/verwaltung/andere/schluessel", json={"name": "x"}, headers=w.als(w.cas)).json()
    assert w.client.delete(f"{S}/{fremd['schluessel']['id']}", headers=kopf).status_code == 404
    assert auskunft(w, w.mit(fremd["klartext"]), "andere").status_code == 200


# --- Betrieb -------------------------------------------------------------------------------------

def test_organisation_anlegen_und_aendern(w):
    kopf = w.als(w.opa)
    antwort = w.client.post(B, json={"kurzname": "neu-gmbh", "name": "Neu", "bereiche": ["ideas", "sales"]}, headers=kopf)
    assert antwort.status_code == 201
    assert antwort.json()["organization"]["bereiche"] == ["ideas", "sales"]
    assert w.client.post(B, json={"kurzname": "neu-gmbh", "name": "Nochmal"}, headers=kopf).status_code == 409
    assert w.client.post(B, json={"kurzname": "Neu GmbH", "name": "x"}, headers=kopf).status_code == 422
    assert w.client.post(B, json={"kurzname": "ok-name", "name": "x", "bereiche": ["A"]}, headers=kopf).status_code == 422
    assert {o["slug"] for o in w.client.get(B, headers=kopf).json()["organizations"]} == {"acme", "andere", "neu-gmbh"}
    assert w.client.put(B + "/gibtsnicht", json={"gesperrt": True}, headers=kopf).status_code == 404
    assert w.client.put(B + "/acme", json={"bereiche": None}, headers=kopf).status_code == 422


def test_betreiber_nimmt_einen_bereich_weg(w):
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, None, ["sales"], "")
    geaendert = w.client.put(B + "/acme", json={"bereiche": ["ideas", "marketing"]}, headers=w.als(w.opa))
    assert geaendert.json()["organization"]["bereiche"] == ["ideas", "marketing"]
    assert auskunft(w, w.als(w.ben)).json()["access"]["spaces"] == []
    zeile = next(m for m in w.client.get(M, headers=w.als(w.ada)).json()["mitglieder"] if m["konto"] == w.ben)
    assert zeile["bereiche"] == ["sales"] and zeile["wirksam"] == []


def test_betreiber_sperrt_eine_organisation(w):
    w.client.put(B + "/acme", json={"gesperrt": True, "meldung": "Rechnung offen"}, headers=w.als(w.opa))
    assert auskunft(w, w.als(w.ada)).json()["access"] == {
        "blocked": {"reason": "blocked", "level": "organization", "message": "Rechnung offen"}, "spaces": []}
    assert w.client.get(M, headers=w.als(w.ada)).status_code == 403      # auch die Verwaltung ist zu
    assert w.client.get(M, headers=w.als(w.opa)).status_code == 200


def test_kein_klartext_im_log(w, caplog):
    caplog.set_level("DEBUG")
    kopf = w.als(w.ada)
    klartext = w.client.post(S, json={"name": "dienst"}, headers=kopf).json()["klartext"]
    link = w.client.post(M, json={"mail": "neu@example.invalid"}, headers=kopf).json()["einladung"]["link"]
    assert "angelegt" in caplog.text
    assert klartext not in caplog.text and link.split("#")[1] not in caplog.text


# --- Text, den die Datenbank ablehnen wuerde, kommt gar nicht erst an -----------------------------

@pytest.mark.parametrize("name", [" ", "\t", "a\x00b", "zeile\numbruch"])
def test_namen_ohne_inhalt_oder_mit_steuerzeichen_sind_422(w, name):
    assert w.client.post(S, json={"name": name}, headers=w.als(w.ada)).status_code == 422
    assert w.client.post("/v1/betrieb/organisationen", json={"kurzname": "neu-org", "name": name},
                         headers=w.als(w.opa)).status_code == 422
    assert w.speicher.schluessel_liste(w.acme.id) == [] and w.speicher.organisation("neu-org") is None


def test_meldung_und_mail_ohne_steuerzeichen(w):
    kopf = w.als(w.ada)
    assert w.client.patch(f"{M}/{w.ben}", json={"meldung": "a\x00b"}, headers=kopf).status_code == 422
    assert w.client.post(M, json={"mail": "a\x00b@example.invalid"}, headers=kopf).status_code == 422
    assert w.client.put("/v1/betrieb/organisationen/acme", json={"meldung": "x\x1fy"}, headers=w.als(w.opa)).status_code == 422
    assert not any(r[0] == "konto_anlegen" for r in w.auth.rufe)