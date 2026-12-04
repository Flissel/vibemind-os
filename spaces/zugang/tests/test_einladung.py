"""Tests der Einladung: einmal, 48 Stunden, Passwort ab 12 Zeichen."""
from __future__ import annotations

import pytest

from spaces.zugang import schluessel
from spaces.zugang.tests.hilfen import Welt

NEU = "ein-neues-langes-passwort"


def welt() -> Welt:
    """Wie Welt, dazu dan: von acme eingeladen, hat sein Passwort noch nicht gesetzt."""
    w = Welt()
    w.dan = w.auth.konto("dan@example.invalid")
    w.speicher.mitglied_anlegen(w.acme.id, w.dan, "dan@example.invalid", False, False)
    return w


@pytest.fixture()
def w() -> Welt:
    return welt()


def einladen(w: Welt, konto: str | None = None) -> str:
    antwort = w.client.post(f"/v1/verwaltung/acme/mitglieder/{konto or w.dan}/einladung", headers=w.als(w.ada))
    assert antwort.status_code == 201
    return antwort.json()["einladung"]["link"].split("#")[1]


def einloesen(w: Welt, wert: str, passwort: str = NEU):
    return w.client.post("/v1/einladung", json={"wert": wert, "passwort": passwort})


def test_einloesen_setzt_das_passwort_und_gilt_einmal(w):
    wert = einladen(w)
    assert einloesen(w, wert).status_code == 204
    assert w.auth.passwoerter[w.dan] == NEU
    assert w.client.post("/v1/anmelden", json={"mail": "dan@example.invalid", "passwort": NEU}).status_code == 200
    assert einloesen(w, wert, "ein-anderes-langes-passwort").status_code == 410
    assert w.auth.passwoerter[w.dan] == NEU


def test_abgelaufen_nach_48_stunden(w):
    wert = einladen(w)
    w.zeit[0] += 48 * 3600 - 1
    frueh = welt()                                 # eigene Welt: knapp vor Ablauf geht es noch
    wert_frueh = einladen(frueh)
    frueh.zeit[0] += 48 * 3600 - 1
    assert einloesen(frueh, wert_frueh).status_code == 204
    w.zeit[0] += 1
    assert einloesen(w, wert).status_code == 410
    assert w.dan not in w.auth.passwoerter


@pytest.mark.parametrize("wert", ["", "x", "a" * 43, "../" + "a" * 40, "a" * 44])
def test_unbekannt_oder_falsche_form(w, wert):
    assert einloesen(w, wert).status_code in (404, 422)
    assert not any(r[0] == "passwort_setzen" for r in w.auth.rufe)


def test_kurzes_passwort_verbraucht_nichts(w):
    wert = einladen(w)
    assert einloesen(w, wert, "elf-zeichen").status_code == 422
    assert einloesen(w, wert, "x" * 129).status_code == 422
    assert einloesen(w, wert).status_code == 204


def test_neue_einladung_macht_die_alte_ungueltig(w):
    alt = einladen(w)
    neu = einladen(w)
    assert einloesen(w, alt).status_code == 410
    assert einloesen(w, neu).status_code == 204


def test_supabase_weg_verbraucht_nichts(w):
    wert = einladen(w)
    w.auth.weg = True
    assert einloesen(w, wert).status_code == 503
    w.auth.weg = False
    assert einloesen(w, wert).status_code == 204


def test_einladung_nur_fuer_mitglieder_der_eigenen_organisation(w):
    assert w.client.post(f"/v1/verwaltung/acme/mitglieder/{w.cas}/einladung", headers=w.als(w.ada)).status_code == 404
    assert w.client.post(f"/v1/verwaltung/acme/mitglieder/{w.ada}/einladung", headers=w.als(w.ben)).status_code == 403


def test_gespeichert_ist_nur_der_hash(w):
    wert = einladen(w)
    assert wert not in repr(vars(w.speicher))
    assert schluessel.hash_von(wert) in repr(vars(w.speicher))


def test_kein_wert_im_log(w, caplog):
    caplog.set_level("DEBUG")
    wert = einladen(w)
    einloesen(w, wert)
    assert "eingeloest" in caplog.text
    assert wert not in caplog.text and NEU not in caplog.text


# --- Ein Link uebergibt ein Konto: nur fuer Konten, die noch niemandem gehoeren ------------------

def neuer_link(w: Welt, konto: str, als: str | None = None, org: str = "acme"):
    return w.client.post(f"/v1/verwaltung/{org}/mitglieder/{konto}/einladung", headers=w.als(als or w.ada))


def test_kein_neuer_link_fuer_ein_mitglied_mit_passwort(w):
    """Sonst setzt ein Admin einem Mitglied ein neues Passwort und meldet sich als dieses Mitglied an."""
    assert neuer_link(w, w.ben).status_code == 409
    assert neuer_link(w, w.ada).status_code == 409                    # auch nicht fuer sich selbst
    assert not any(r[0] == "passwort_setzen" for r in w.auth.rufe)
    assert w.auth.passwoerter[w.ben] == Welt.PASSWORT
    assert w.speicher._einladungen == {}


def test_nach_dem_einloesen_gibt_es_keinen_neuen_link_mehr(w):
    assert w.client.get("/v1/verwaltung/acme/mitglieder", headers=w.als(w.ada)).json()["mitglieder"][2]["aktiviert"] is False
    assert einloesen(w, einladen(w)).status_code == 204
    assert w.speicher.mitglied(w.acme.id, w.dan).aktiviert is True
    assert neuer_link(w, w.dan).status_code == 409
    assert w.auth.passwoerter[w.dan] == NEU


def test_auch_der_betreiber_stellt_ueber_die_seite_keinen_link_fuer_ein_fertiges_konto_aus(w):
    assert neuer_link(w, w.ben, als=w.opa).status_code == 409
    assert neuer_link(w, w.dan, als=w.opa).status_code == 201


def test_kein_neuer_link_fuer_ein_konto_des_betreibers(w):
    """Der Betreiber ist Mitglied und hat sein Passwort noch nicht gesetzt: trotzdem kein Link durch einen Admin."""
    w.speicher.mitglied_anlegen(w.acme.id, w.opa, "opa@example.invalid", True, False)
    assert neuer_link(w, w.opa).status_code == 409
    assert w.auth.passwoerter[w.opa] == Welt.PASSWORT


def test_kein_neuer_link_fuer_ein_konto_das_noch_woanders_mitglied_ist(w):
    """dan ist auch Mitglied von `andere`: Kein Admin einer der beiden Organisationen uebernimmt das Konto."""
    w.speicher.mitglied_anlegen(w.andere.id, w.dan, "dan@example.invalid", False, False)
    assert neuer_link(w, w.dan).status_code == 409
    assert neuer_link(w, w.dan, als=w.cas, org="andere").status_code == 409


def test_ueber_die_seite_eingeladen_ist_noch_nicht_aktiviert_und_bekommt_einen_neuen_link(w):
    konto = w.client.post("/v1/verwaltung/acme/mitglieder", json={"mail": "eva@example.invalid"},
                          headers=w.als(w.ada)).json()["mitglied"]
    assert konto["aktiviert"] is False
    assert neuer_link(w, konto["konto"]).status_code == 201


def test_scheitert_das_passwort_bleibt_das_konto_aktiviert_und_der_link_gilt_weiter(w):
    wert = einladen(w)
    w.auth.weg = True
    assert einloesen(w, wert).status_code == 503
    w.auth.weg = False
    assert w.speicher.mitglied(w.acme.id, w.dan).aktiviert is True     # sichere Seite
    assert neuer_link(w, w.dan).status_code == 409
    assert einloesen(w, wert).status_code == 204


def test_einladungen_sind_je_verwalter_gebremst(w):
    for nummer in range(30):
        assert w.client.post("/v1/verwaltung/acme/mitglieder", json={"mail": f"n{nummer}@example.invalid"},
                             headers=w.als(w.ada)).status_code == 201
    letzte = w.client.post("/v1/verwaltung/acme/mitglieder", json={"mail": "n30@example.invalid"}, headers=w.als(w.ada))
    assert letzte.status_code == 429 and "n30@example.invalid" not in w.auth.konten
    w.zeit[0] += 3600
    assert w.client.post("/v1/verwaltung/acme/mitglieder", json={"mail": "n30@example.invalid"},
                         headers=w.als(w.ada)).status_code == 201


def test_passwort_gesetzt_gilt_fuer_das_konto_in_jeder_organisation(w):
    """dan setzt sein Passwort ueber einen Link aus `andere`; danach verlaesst er `andere`.
    Der Admin von acme bekommt trotzdem keinen Link mehr fuer ihn."""
    from spaces.zugang import einrichten

    w.speicher.mitglied_anlegen(w.andere.id, w.dan, "dan@example.invalid", False, True)     # vom Betreiber angehaengt
    link = einrichten.einladung_neu(w.speicher, "https://zugang.example.invalid", "andere", w.dan, uhr=lambda: w.zeit[0])
    assert einloesen(w, link.split("#")[1]).status_code == 204
    w.speicher.mitglied_loeschen(w.andere.id, w.dan)
    assert w.speicher.mitglied(w.acme.id, w.dan).aktiviert is True
    assert neuer_link(w, w.dan).status_code == 409
    assert w.auth.passwoerter[w.dan] == NEU