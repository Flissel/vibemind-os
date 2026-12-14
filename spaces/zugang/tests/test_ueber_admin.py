"""Die Admin-Rolle in einer Marke vergibt und nimmt nur die Marke selbst (oder der Betreiber).

Ein Admin der uebergeordneten (ben in plattform) verwaltet in einer Marke mit Mitarbeit nur gewoehnliche
Mitglieder. Sonst setzte er dort einen eigenen Admin ein, der die von der Marke abgeschaltete Mitarbeit
wieder einschaltet. Welt: UeberWelt; cas wird hier direkter Admin von markeb.
"""
from __future__ import annotations

import uuid

import pytest

from spaces.zugang.tests.hilfen import SpeicherImGedaechtnis, UeberWelt

M = "/v1/verwaltung/markeb/mitglieder"


@pytest.fixture()
def w() -> UeberWelt:
    welt = UeberWelt()
    welt.speicher.mitglied_anlegen(welt.markeb.id, welt.cas, "cas@example.invalid", True, True)
    return welt


def anrufe(w: UeberWelt) -> list:
    return [r for r in w.auth.rufe if r[0] == "konto_anlegen"]


def test_admin_der_ueber_legt_keinen_admin_an(w):
    antwort = w.client.post(M, json={"mail": "neu@example.invalid", "admin": True}, headers=w.als(w.ben))
    assert antwort.status_code == 403
    assert [m.mail for m in w.speicher.mitglieder(w.markeb.id)] == ["cas@example.invalid"]
    assert anrufe(w) == []                            # nicht einmal ein Konto angelegt
    assert "neu@example.invalid" not in w.auth.konten


def test_admin_der_ueber_befoerdert_nicht(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", False, True)
    antwort = w.client.patch(f"{M}/{w.ada}", json={"admin": True}, headers=w.als(w.ben))
    assert antwort.status_code == 403
    assert w.speicher.mitglied(w.markeb.id, w.ada).admin is False


def test_admin_der_ueber_nimmt_keinem_admin_die_rolle(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", True, True)
    assert w.client.patch(f"{M}/{w.ada}", json={"admin": False}, headers=w.als(w.ben)).status_code == 403
    assert w.client.delete(f"{M}/{w.ada}", headers=w.als(w.ben)).status_code == 403
    assert w.speicher.mitglied(w.markeb.id, w.ada).admin is True


def test_admin_der_ueber_verwaltet_gewoehnliche_mitglieder(w):
    kopf = w.als(w.ben)
    neu = w.client.post(M, json={"mail": "neu@example.invalid"}, headers=kopf)
    assert neu.status_code == 201
    konto = neu.json()["mitglied"]["konto"]
    assert w.speicher.mitglied(w.markeb.id, konto).admin is False
    # Die Seite schickt beim Speichern immer den Haken "Admin" mit: unveraendert ist erlaubt.
    assert w.client.patch(f"{M}/{konto}", json={"admin": False, "gesperrt": True}, headers=kopf).status_code == 200
    assert w.speicher.regel(w.markeb.id, "member", konto).gesperrt is True
    assert w.client.post(f"{M}/{konto}/einladung", headers=kopf).status_code == 201
    assert w.client.delete(f"{M}/{konto}", headers=kopf).status_code == 204
    assert w.speicher.mitglied(w.markeb.id, konto) is None


@pytest.mark.parametrize("koerper", [{"gesperrt": True}, {"gesperrt": False}, {"bereiche": ["ideas"]},
                                     {"meldung": "x"}, {"admin": True, "gesperrt": True}])
def test_admin_der_ueber_aendert_keinen_admin_der_marke(w, koerper):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", True, True)
    w.speicher.regel_setzen(w.markeb.id, "member", w.ada, None, None, "")
    vorher = w.speicher.regel(w.markeb.id, "member", w.ada)
    assert w.client.patch(f"{M}/{w.ada}", json=koerper, headers=w.als(w.ben)).status_code == 403
    assert w.speicher.regel(w.markeb.id, "member", w.ada) == vorher
    assert w.speicher.mitglied(w.markeb.id, w.ada).admin is True


def test_admin_der_ueber_entsperrt_keinen_gesperrten_admin(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", True, True)
    w.speicher.regel_setzen(w.markeb.id, "member", w.ada, True, None, "Pause")
    assert w.client.patch(f"{M}/{w.ada}", json={"gesperrt": False}, headers=w.als(w.ben)).status_code == 403
    assert w.speicher.regel(w.markeb.id, "member", w.ada).gesperrt is True


def test_admin_der_ueber_sperrt_und_entsperrt_gewoehnliche_mitglieder(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", False, True)
    kopf = w.als(w.ben)
    assert w.client.patch(f"{M}/{w.ada}", json={"gesperrt": True}, headers=kopf).status_code == 200
    assert w.speicher.regel(w.markeb.id, "member", w.ada).gesperrt is True
    assert w.client.patch(f"{M}/{w.ada}", json={"gesperrt": False}, headers=kopf).status_code == 200
    assert w.speicher.regel(w.markeb.id, "member", w.ada).gesperrt is False


def test_marke_sperrt_ihren_admin_selbst(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", True, True)
    for wer in (w.cas, w.opa):
        assert w.client.patch(f"{M}/{w.ada}", json={"gesperrt": True}, headers=w.als(wer)).status_code == 200
        assert w.client.patch(f"{M}/{w.ada}", json={"gesperrt": False}, headers=w.als(wer)).status_code == 200


@pytest.mark.parametrize("wer", ["cas", "opa"])
def test_direkter_admin_und_betreiber_vergeben_admin(w, wer):
    kopf = w.als(getattr(w, wer))
    neu = w.client.post(M, json={"mail": "neu@example.invalid", "admin": True}, headers=kopf)
    assert neu.status_code == 201
    assert neu.json()["mitglied"]["admin"] is True
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", False, True)
    assert w.client.patch(f"{M}/{w.ada}", json={"admin": True}, headers=kopf).status_code == 200
    assert w.speicher.mitglied(w.markeb.id, w.ada).admin is True
    assert w.client.patch(f"{M}/{w.ada}", json={"admin": False}, headers=kopf).status_code == 200
    assert w.speicher.mitglied(w.markeb.id, w.ada).admin is False


def test_gesperrter_direkter_admin_vergibt_nicht(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", True, True)
    w.speicher.regel_setzen(w.markeb.id, "member", w.cas, True, None, "")
    assert w.client.post(M, json={"mail": "neu@example.invalid", "admin": True}, headers=w.als(w.cas)).status_code == 403


def test_einladung_fuer_einen_admin_nur_durch_die_marke(w):
    # Wer den Link oeffnet, setzt das Passwort des Kontos: Fuer ein eingeladenes Admin-Konto hiesse das,
    # der Admin der uebergeordneten uebernaehme einen Admin der Marke.
    neu = w.client.post(M, json={"mail": "neu@example.invalid", "admin": True}, headers=w.als(w.cas)).json()
    konto = neu["mitglied"]["konto"]
    assert w.client.post(f"{M}/{konto}/einladung", headers=w.als(w.ben)).status_code == 403
    assert w.client.post(f"{M}/{konto}/einladung", headers=w.als(w.cas)).status_code == 201


def einloesen(w: UeberWelt, link: str):
    return w.client.post("/v1/einladung", json={"wert": link.split("#")[1], "passwort": "ein-neues-langes-passwort"})


def test_alter_link_verfaellt_bei_admin_ernennung(w):
    # Der Admin der uebergeordneten haelt einen erlaubten Link fuer ein gewoehnliches Mitglied. Ernennt die
    # Marke das Konto spaeter zum Admin, uebernimmt er mit dem alten Link kein Admin-Konto.
    neu = w.client.post(M, json={"mail": "neu@example.invalid"}, headers=w.als(w.ben)).json()
    konto, link = neu["mitglied"]["konto"], neu["einladung"]["link"]
    assert w.client.patch(f"{M}/{konto}", json={"admin": True}, headers=w.als(w.cas)).status_code == 200
    antwort = einloesen(w, link)
    assert antwort.status_code == 410 and antwort.json()["detail"] == "Diese Einladung gilt nicht mehr"
    assert konto not in w.auth.passwoerter
    assert not any(r[0] == "passwort_setzen" for r in w.auth.rufe)
    assert w.speicher.mitglied(w.markeb.id, konto).aktiviert is False
    # Die Marke stellt danach einen neuen Link aus; der gilt.
    neuer = w.client.post(f"{M}/{konto}/einladung", headers=w.als(w.cas)).json()["einladung"]["link"]
    assert einloesen(w, neuer).status_code == 204


def test_unveraendertes_speichern_laesst_den_link_eines_admins_stehen(w):
    neu = w.client.post(M, json={"mail": "neu@example.invalid", "admin": True}, headers=w.als(w.cas)).json()
    konto, link = neu["mitglied"]["konto"], neu["einladung"]["link"]
    assert w.client.patch(f"{M}/{konto}", json={"admin": True, "bereiche": ["ideas"]},
                          headers=w.als(w.cas)).status_code == 200
    assert einloesen(w, link).status_code == 204


def test_eingeschleuster_admin_kann_mitarbeit_nicht_wieder_einschalten(w):
    # Der ganze Weg aus dem Befund: Ohne Admin in der Marke bleibt die Entscheidung bei ihr.
    kopf = w.als(w.ben)
    assert w.client.post(M, json={"mail": "neu@example.invalid", "admin": True}, headers=kopf).status_code == 403
    plain = w.client.post(M, json={"mail": "neu2@example.invalid"}, headers=kopf).json()["mitglied"]["konto"]
    assert w.client.patch(f"{M}/{plain}", json={"admin": True}, headers=kopf).status_code == 403
    assert w.client.patch("/v1/verwaltung/markeb", json={"ueber_mitarbeit": False}, headers=w.als(w.cas)).status_code == 200
    assert [m.konto_kennung for m in w.speicher.mitglieder(w.markeb.id) if m.admin] == [w.cas]


# --- Der Speicher entwertet die Einladungen in derselben Ernennung ------------------------------

def _offen(s: SpeicherImGedaechtnis, h: str) -> bool:
    return not s.einladung_nach_hash(h).verbraucht


def test_speicher_admin_ernennung_entwertet_jede_offene_einladung_des_kontos():
    s = SpeicherImGedaechtnis()
    a, b = s.organisation_anlegen("markea", "A"), s.organisation_anlegen("markeb", "B")
    konto, anderes = str(uuid.uuid4()), str(uuid.uuid4())
    s.mitglied_anlegen(a.id, konto, "x@example.invalid", False, False)
    s.mitglied_anlegen(b.id, konto, "x@example.invalid", False, False)
    s.mitglied_anlegen(b.id, anderes, "y@example.invalid", False, False)
    s.einladung_anlegen(a.id, konto, "1" * 64, 9e12, 0)
    s.einladung_anlegen(b.id, anderes, "2" * 64, 9e12, 0)
    s.mitglied_admin_setzen(b.id, konto, False)                   # kein Wechsel: nichts verfaellt
    assert _offen(s, "1" * 64)
    s.mitglied_admin_setzen(b.id, konto, True)                    # Admin in B: auch der Link aus A verfaellt
    assert not _offen(s, "1" * 64) and _offen(s, "2" * 64)
    s.einladung_anlegen(b.id, konto, "3" * 64, 9e12, 0)           # nach der Ernennung ausgestellt: gilt
    s.mitglied_admin_setzen(b.id, konto, True)                    # unveraendert: bleibt
    assert _offen(s, "3" * 64)


def test_speicher_anlegen_als_admin_entwertet_alte_einladungen():
    s = SpeicherImGedaechtnis()
    a, b = s.organisation_anlegen("markea", "A"), s.organisation_anlegen("markeb", "B")
    konto = str(uuid.uuid4())
    s.mitglied_anlegen(a.id, konto, "x@example.invalid", False, False)
    s.einladung_anlegen(a.id, konto, "1" * 64, 9e12, 0)
    s.mitglied_anlegen(b.id, konto, "x@example.invalid", True, True)
    assert not _offen(s, "1" * 64)


# --- Schluessel, die an einen Admin der Marke gebunden sind ------------------------------------

S = "/v1/verwaltung/markeb/schluessel"


def _schluessel(w: UeberWelt, kopf: dict, konto=None):
    return w.client.post(S, json={"name": "dienst", "konto": konto}, headers=kopf)


def test_admin_der_ueber_legt_keinen_schluessel_fuer_einen_admin_an(w):
    antwort = _schluessel(w, w.als(w.ben), w.cas)
    assert antwort.status_code == 403 and "klartext" not in antwort.text
    assert w.speicher.schluessel_liste(w.markeb.id) == []


def test_admin_der_ueber_legt_freie_und_mitglieds_schluessel_an(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", False, True)
    assert _schluessel(w, w.als(w.ben)).status_code == 201
    assert _schluessel(w, w.als(w.ben), w.ada).status_code == 201


@pytest.mark.parametrize("koerper", [{"gesperrt": True}, {"bereiche": ["ideas"]}, {"meldung": "x"}])
def test_admin_der_ueber_aendert_keinen_schluessel_eines_admins(w, koerper):
    sid = _schluessel(w, w.als(w.cas), w.cas).json()["schluessel"]["id"]
    vorher = w.speicher.regel(w.markeb.id, "key", sid)
    assert w.client.patch(f"{S}/{sid}", json=koerper, headers=w.als(w.ben)).status_code == 403
    assert w.speicher.regel(w.markeb.id, "key", sid) == vorher


def test_admin_der_ueber_widerruft_keinen_schluessel_eines_admins(w):
    sid = _schluessel(w, w.als(w.cas), w.cas).json()["schluessel"]["id"]
    assert w.client.delete(f"{S}/{sid}", headers=w.als(w.ben)).status_code == 403
    assert w.speicher.schluessel_nach_id(w.markeb.id, sid) is not None


def test_admin_der_ueber_sperrt_und_widerruft_freie_und_mitglieds_schluessel(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", False, True)
    kopf = w.als(w.ben)
    for konto in (None, w.ada):
        sid = _schluessel(w, kopf, konto).json()["schluessel"]["id"]
        assert w.client.patch(f"{S}/{sid}", json={"gesperrt": True}, headers=kopf).status_code == 200
        assert w.client.delete(f"{S}/{sid}", headers=kopf).status_code == 204


@pytest.mark.parametrize("wer", ["cas", "opa"])
def test_marke_und_betreiber_verwalten_schluessel_ihrer_admins(w, wer):
    kopf = w.als(getattr(w, wer))
    sid = _schluessel(w, kopf, w.cas).json()["schluessel"]["id"]
    assert w.client.patch(f"{S}/{sid}", json={"gesperrt": True}, headers=kopf).status_code == 200
    assert w.client.delete(f"{S}/{sid}", headers=kopf).status_code == 204


def test_schluessel_eines_spaeter_ernannten_mitglieds_ist_geschuetzt(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", False, True)
    sid = _schluessel(w, w.als(w.ben), w.ada).json()["schluessel"]["id"]
    w.speicher.mitglied_admin_setzen(w.markeb.id, w.ada, True)
    assert w.client.delete(f"{S}/{sid}", headers=w.als(w.ben)).status_code == 403
