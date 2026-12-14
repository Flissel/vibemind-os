"""Einladung und Admin-Ernennung im Wettlauf (ohne Migration, Sperre auf den Mitglieds-Zeilen des Kontos).

A) Ein Link wird gerade eingeloest (schon verbraucht), die Marke ernennt das Konto zum Admin, dann scheitert
   das Setzen des Passworts: Der Link darf nicht wieder aufgehen, sonst uebergaebe er ein Admin-Konto.
B) Ein Admin der uebergeordneten stellt einen Link fuer ein gewoehnliches Mitglied aus, waehrend die Marke es
   ernennt: Der Link darf nach der Ernennung nicht offen bleiben.
Die Interleavings werden im Speicher im Gedaechtnis nachgestellt.
"""
from __future__ import annotations

import uuid

import pytest

from spaces.zugang.speicher import KontoIstAdmin
from spaces.zugang.supabase_auth import AnmeldungAbgelehnt
from spaces.zugang.tests.hilfen import SpeicherImGedaechtnis, UeberWelt

M = "/v1/verwaltung/markeb/mitglieder"
PASSWORT = "ein-neues-langes-passwort"


@pytest.fixture()
def w() -> UeberWelt:
    welt = UeberWelt()
    welt.speicher.mitglied_anlegen(welt.markeb.id, welt.cas, "cas@example.invalid", True, True)
    return welt


def einloesen(w: UeberWelt, link: str):
    return w.client.post("/v1/einladung", json={"wert": link.split("#")[1], "passwort": PASSWORT})


def gewoehnliches_mitglied(w: UeberWelt) -> tuple[str, str]:
    """Der Admin der uebergeordneten legt ein Mitglied an: (Konto, Link)."""
    neu = w.client.post(M, json={"mail": "neu@example.invalid"}, headers=w.als(w.ben)).json()
    return neu["mitglied"]["konto"], neu["einladung"]["link"]


def passwort_scheitert(w: UeberWelt, monkeypatch, vorher=None) -> list:
    """Das Setzen des Passworts scheitert einmal; `vorher` laeuft genau in diesem Moment."""
    echt = w.auth.passwort_setzen
    gescheitert: list = []

    def setzen(kennung, passwort):
        if not gescheitert:
            gescheitert.append(kennung)
            if vorher is not None:
                vorher()
            raise AnmeldungAbgelehnt("abgelehnt")
        return echt(kennung, passwort)

    monkeypatch.setattr(w.auth, "passwort_setzen", setzen)
    return gescheitert


# --- A) Freigeben nach gescheitertem Passwort -----------------------------------------------------

def test_ernennung_waehrend_des_einloesens_oeffnet_den_link_nicht_wieder(w, monkeypatch):
    konto, link = gewoehnliches_mitglied(w)
    passwort_scheitert(w, monkeypatch, vorher=lambda: w.speicher.mitglied_admin_setzen(w.markeb.id, konto, True))
    assert einloesen(w, link).status_code == 422
    assert w.speicher.mitglied(w.markeb.id, konto).admin is True
    nochmal = einloesen(w, link)
    assert nochmal.status_code == 410 and nochmal.json()["detail"] == "Diese Einladung gilt nicht mehr"
    assert konto not in w.auth.passwoerter


def test_gescheitertes_passwort_ohne_ernennung_oeffnet_den_link_wieder(w, monkeypatch):
    konto, link = gewoehnliches_mitglied(w)
    passwort_scheitert(w, monkeypatch)
    assert einloesen(w, link).status_code == 422
    assert einloesen(w, link).status_code == 204
    assert w.auth.passwoerter[konto] == PASSWORT


def test_erster_admin_link_geht_nach_gescheitertem_passwort_wieder_auf(w, monkeypatch):
    # Der eigene erste Link eines Admins: dazwischen hat sich nichts geaendert, also wieder offen.
    neu = w.client.post(M, json={"mail": "chef@example.invalid", "admin": True}, headers=w.als(w.cas)).json()
    konto, link = neu["mitglied"]["konto"], neu["einladung"]["link"]
    passwort_scheitert(w, monkeypatch)
    assert einloesen(w, link).status_code == 422
    assert einloesen(w, link).status_code == 204
    assert w.auth.passwoerter[konto] == PASSWORT


# --- B) Ausstellen gegen eine gleichzeitige Ernennung ---------------------------------------------

def test_ernennung_kurz_vor_dem_ausstellen_verweigert_den_link(w, monkeypatch):
    konto, _ = gewoehnliches_mitglied(w)
    echt = w.speicher.einladung_anlegen

    def mit_ernennung_davor(*a, **k):
        # Die Ernennung ist durch, nachdem der Dienst `mitglied.admin` gelesen hat, aber vor dem Anlegen.
        w.speicher.mitglied_admin_setzen(w.markeb.id, konto, True)
        return echt(*a, **k)

    monkeypatch.setattr(w.speicher, "einladung_anlegen", mit_ernennung_davor)
    assert w.client.post(f"{M}/{konto}/einladung", headers=w.als(w.ben)).status_code == 403
    offen = [z for z, _ in w.speicher._einladungen.values() if z.konto_kennung == konto and not z.verbraucht]
    assert offen == []


def test_marke_stellt_den_link_fuer_ihren_admin_weiter_aus(w):
    konto, _ = gewoehnliches_mitglied(w)
    w.speicher.mitglied_admin_setzen(w.markeb.id, konto, True)
    assert w.client.post(f"{M}/{konto}/einladung", headers=w.als(w.cas)).status_code == 201


# --- Der Speicher selbst ------------------------------------------------------------------------

def _welt() -> tuple[SpeicherImGedaechtnis, str, str]:
    s = SpeicherImGedaechtnis()
    org = s.organisation_anlegen("markeb", "B")
    konto = str(uuid.uuid4())
    s.mitglied_anlegen(org.id, konto, "x@example.invalid", False, False)
    return s, org.id, konto


def test_speicher_anlegen_nur_ohne_admin():
    s, org, konto = _welt()
    s.einladung_anlegen(org, konto, "1" * 64, 9e12, 0, nur_ohne_admin=True)
    assert not s.einladung_nach_hash("1" * 64).verbraucht
    s.mitglied_admin_setzen(org, konto, True)
    with pytest.raises(KontoIstAdmin):
        s.einladung_anlegen(org, konto, "2" * 64, 9e12, 0, nur_ohne_admin=True)
    assert s.einladung_nach_hash("2" * 64) is None
    s.einladung_anlegen(org, konto, "3" * 64, 9e12, 0)        # wer Admin vergeben darf, stellt weiter aus
    assert not s.einladung_nach_hash("3" * 64).verbraucht


def test_speicher_freigeben_nur_ohne_ernennung_dazwischen():
    s, org, konto = _welt()
    s.einladung_anlegen(org, konto, "1" * 64, 9e12, 0)
    e = s.einladung_nach_hash("1" * 64)
    assert s.einladung_verbrauchen(e.id, 1)
    assert s.einladung_freigeben(e.id, admin_vorher=False) is True        # nichts geaendert: wieder offen
    assert s.einladung_verbrauchen(e.id, 1)
    s.mitglied_admin_setzen(org, konto, True)                              # dazwischen ernannt
    assert s.einladung_freigeben(e.id, admin_vorher=False) is False
    assert s.einladung_nach_hash("1" * 64).verbraucht
    assert s.einladung_freigeben(e.id, admin_vorher=True) is True          # war schon Admin: der eigene Link


def test_speicher_freigeben_unbekannt():
    s, _, _ = _welt()
    assert s.einladung_freigeben(str(uuid.uuid4()), admin_vorher=False) is False
