"""Custom Spaces in die Bereiche einer Marke eintragen und wieder austragen.

Wege: POST und DELETE /v1/verwaltung/{marke}/bereiche/{kennung}. Erlaubt fuer einen Verwalter der Marke
(Admin der Marke, Betreiber, bei Mitarbeit auch Admin der uebergeordneten) und fuer einen Schluessel aus
ZUGANG_CUSTOM_SCHLUESSEL (der Coding-Dienst), solange dieser nicht gesperrt ist. 404 fuer eine unbekannte
Marke nur an Betreiber und Custom-Schluessel, alle anderen 403. Welt: UeberWelt; cas ist
hier direkter Admin von markeb, der Custom-Schluessel gehoert der uebergeordneten Organisation.
"""
from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from spaces.zugang import schluessel as schluessel_form
from spaces.zugang.dienst import app_bauen
from spaces.zugang.regeln import Regel
from spaces.zugang.tests.hilfen import UeberWelt

K = "custom-kalender"


def weg(marke: str = "markeb", kennung: str = K) -> str:
    return f"/v1/verwaltung/{marke}/bereiche/{kennung}"


class CustomWelt(UeberWelt):
    """UeberWelt plus cas als Admin von markeb und zwei Schluessel der uebergeordneten: custom und anderer."""

    def __init__(self) -> None:
        super().__init__()
        s = self.speicher
        s.mitglied_anlegen(self.markeb.id, self.cas, "cas@example.invalid", True, True)
        self.custom_klartext, hash_wert = schluessel_form.erzeugen("vmk_")
        self.custom = s.schluessel_anlegen(self.plattform.id, "coding", hash_wert, None)
        self.anderer_klartext, hash_wert = schluessel_form.erzeugen("vmk_")
        self.anderer = s.schluessel_anlegen(self.plattform.id, "anderer", hash_wert, None)
        # Gross geschrieben in der Einstellung waere sie schon kleingeschrieben (einstellungen.py).
        self.einstellungen = replace(self.einstellungen, custom_schluessel=frozenset({self.custom.id.lower()}))
        self.app = app_bauen(self.speicher, self.pruefer, self.auth, self.einstellungen, uhr=lambda: self.zeit[0])
        self.client = TestClient(self.app)

    def bereiche(self, org) -> frozenset[str] | None:
        return self.speicher.regel(org.id, "organization", org.id).bereiche


@pytest.fixture()
def w() -> CustomWelt:
    return CustomWelt()


def auskunft(w: CustomWelt, kopf: dict, marke: str = "markeb") -> list[str]:
    antwort = w.client.get("/v1/zugang", params={"organization": marke}, headers=kopf)
    assert antwort.status_code == 200, antwort.text
    return antwort.json()["access"]["spaces"]


# --- Wer darf ----------------------------------------------------------------------------------

def test_admin_der_marke_traegt_ein(w):
    antwort = w.client.post(weg(), headers=w.als(w.cas))
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {"bereiche": ["custom-kalender", "ideas", "sales"]}
    assert w.bereiche(w.markeb) == {"ideas", "sales", K}
    assert K in auskunft(w, w.als(w.cas))


def test_betreiber_traegt_ein(w):
    assert w.client.post(weg(), headers=w.als(w.opa)).status_code == 200
    assert w.bereiche(w.markeb) == {"ideas", "sales", K}
    assert K in auskunft(w, w.als(w.cas))


def test_admin_der_ueber_mit_mitarbeit_traegt_ein(w):
    assert w.client.post(weg(), headers=w.als(w.ben)).status_code == 200
    assert K in w.bereiche(w.markeb)
    # Ist die Mitarbeit aus, ist er dort kein Verwalter mehr.
    w.speicher.ueber_mitarbeit_setzen(w.markeb.id, False)
    assert w.client.post(weg(kennung="custom-zwei"), headers=w.als(w.ben)).status_code == 403
    assert w.client.delete(weg(), headers=w.als(w.ben)).status_code == 403
    assert w.bereiche(w.markeb) == {"ideas", "sales", K}


def test_custom_schluessel_traegt_in_jeder_marke_ein(w):
    kopf = w.mit(w.custom_klartext)
    for marke in (w.markeb, w.markec, w.acme, w.andere):
        antwort = w.client.post(weg(marke.kurzname), headers=kopf)
        assert antwort.status_code == 200, (marke.kurzname, antwort.text)
        assert K in w.bereiche(marke)
    assert w.client.delete(weg("markec"), headers=kopf).json() == {"bereiche": ["ideas"]}


def test_anderer_schluessel_403(w):
    for methode in (w.client.post, w.client.delete):
        assert methode(weg(), headers=w.mit(w.anderer_klartext)).status_code == 403
    assert w.bereiche(w.markeb) == {"ideas", "sales"}


def test_schluessel_der_marke_selbst_403(w):
    klartext, hash_wert = schluessel_form.erzeugen("vmk_")
    w.speicher.schluessel_anlegen(w.markeb.id, "eigener", hash_wert, None)
    assert w.client.post(weg(), headers=w.mit(klartext)).status_code == 403
    assert w.bereiche(w.markeb) == {"ideas", "sales"}


def test_gesperrter_custom_schluessel_403(w):
    w.speicher.regel_setzen(w.plattform.id, "key", w.custom.id, True, None, "Pause")
    assert w.client.post(weg(), headers=w.mit(w.custom_klartext)).status_code == 403
    assert w.bereiche(w.markeb) == {"ideas", "sales"}


def test_custom_schluessel_in_gesperrter_organisation_403(w):
    w.speicher.regel_setzen(w.plattform.id, "organization", w.plattform.id, True,
                            ["ideas", "marketing", "sales"], "Pause")
    assert w.client.post(weg(), headers=w.mit(w.custom_klartext)).status_code == 403
    assert w.bereiche(w.markeb) == {"ideas", "sales"}


def test_widerrufener_custom_schluessel_401(w):
    w.speicher.schluessel_widerrufen(w.plattform.id, w.custom.id)
    assert w.client.post(weg(), headers=w.mit(w.custom_klartext)).status_code == 401


def test_admin_von_acme_kann_markeb_nicht_aendern_403(w):
    for methode in (w.client.post, w.client.delete):
        assert methode(weg(), headers=w.als(w.ada)).status_code == 403
    assert w.bereiche(w.markeb) == {"ideas", "sales"}


def test_gewoehnliches_mitglied_der_marke_403(w):
    w.speicher.mitglied_anlegen(w.markeb.id, w.ada, "ada@example.invalid", False, True)
    assert w.client.post(weg(), headers=w.als(w.ada)).status_code == 403
    assert w.bereiche(w.markeb) == {"ideas", "sales"}


def test_gesperrter_admin_der_marke_403(w):
    w.speicher.regel_setzen(w.markeb.id, "member", w.cas, True, None, "Pause")
    assert w.client.post(weg(), headers=w.als(w.cas)).status_code == 403


def test_ohne_anmeldung_401(w):
    assert w.client.post(weg()).status_code == 401
    assert w.client.delete(weg()).status_code == 401
    assert w.client.post(weg("gibtsnicht")).status_code == 401
    assert w.client.post(weg(), headers=w.mit("vmk_" + "x" * 43)).status_code == 401
    assert w.bereiche(w.markeb) == {"ideas", "sales"}


# --- Was darf hinein -----------------------------------------------------------------------------

@pytest.mark.parametrize("kennung", ["sales", "ideas"])
def test_eingebaute_kennung_422(w, kennung):
    w.speicher.regel_setzen(w.markeb.id, "organization", w.markeb.id, None, ["ideas"], "")
    for wer in (w.als(w.opa), w.mit(w.custom_klartext)):
        assert w.client.post(weg(kennung=kennung), headers=wer).status_code == 422
        assert w.client.delete(weg(kennung=kennung), headers=wer).status_code == 422
    assert w.bereiche(w.markeb) == {"ideas"}


@pytest.mark.parametrize("kennung", ["custom-" + "a" * 41, "Custom-x", "custom-", "custom_x", "custom-x.y"])
def test_ungueltige_kennung_422(w, kennung):
    assert w.client.post(weg(kennung=kennung), headers=w.als(w.opa)).status_code == 422
    assert w.client.delete(weg(kennung=kennung), headers=w.als(w.opa)).status_code == 422
    assert w.bereiche(w.markeb) == {"ideas", "sales"}


def test_laengste_kennung_geht(w):
    kennung = "custom-" + "a" * 33        # genau 40 Zeichen
    assert w.client.post(weg(kennung=kennung), headers=w.als(w.opa)).status_code == 200
    assert kennung in w.bereiche(w.markeb)


def test_uebergeordnete_organisation_404(w):
    for wer in (w.als(w.opa), w.mit(w.custom_klartext)):
        assert w.client.post(weg("plattform"), headers=wer).status_code == 404
        assert w.client.delete(weg("plattform"), headers=wer).status_code == 404
    assert w.bereiche(w.plattform) == {"ideas", "marketing", "sales"}


def test_uebergeordnete_organisation_fuer_ihren_admin_403(w):
    # ben ist Admin der uebergeordneten, darf aber nicht jede Marke aendern: Fuer ihn ist es 403, nicht 404.
    for methode in (w.client.post, w.client.delete):
        assert methode(weg("plattform"), headers=w.als(w.ben)).status_code == 403
    assert w.bereiche(w.plattform) == {"ideas", "marketing", "sales"}


@pytest.mark.parametrize("marke", ["gibtsnicht", "Markeb", "x"])
def test_unbekannte_marke_404(w, marke):
    for wer in (w.als(w.opa), w.mit(w.custom_klartext)):
        assert w.client.post(weg(marke), headers=wer).status_code == 404
        assert w.client.delete(weg(marke), headers=wer).status_code == 404


@pytest.mark.parametrize("marke", ["gibtsnicht", "Markeb", "x", "markec"])
def test_unbekannte_marke_fuer_andere_403_wie_eine_fremde(w, marke):
    # Wer nicht jede Marke aendern darf, sieht keinen Unterschied zwischen unbekannt und fremd (markec
    # verwaltet keiner von ihnen: Mitarbeit aus, ada und cas sind dort nicht Mitglied).
    for wer in (w.als(w.ada), w.als(w.cas), w.als(w.ben), w.mit(w.anderer_klartext)):
        for methode in (w.client.post, w.client.delete):
            antwort = methode(weg(marke), headers=wer)
            assert antwort.status_code == 403
            assert antwort.json() == {"detail": "Kein Zugang zu dieser Organisation"}
    assert w.bereiche(w.markec) == {"ideas"}


# --- Idempotent und genau ------------------------------------------------------------------------

def test_zweimal_eintragen_einmal_drin(w):
    kopf = w.als(w.cas)
    erste = w.client.post(weg(), headers=kopf)
    zweite = w.client.post(weg(), headers=kopf)
    assert erste.status_code == zweite.status_code == 200
    assert erste.json() == zweite.json() == {"bereiche": ["custom-kalender", "ideas", "sales"]}
    roh = w.speicher._regeln[(w.markeb.id, "organization", w.markeb.id)]
    assert sorted(roh.bereiche) == ["custom-kalender", "ideas", "sales"]


def test_entfernen_von_fehlendem_200(w):
    antwort = w.client.delete(weg(), headers=w.als(w.cas))
    assert antwort.status_code == 200
    assert antwort.json() == {"bereiche": ["ideas", "sales"]}
    assert w.bereiche(w.markeb) == {"ideas", "sales"}


def test_entfernen_nimmt_nur_die_kennung(w):
    kopf = w.als(w.cas)
    w.client.post(weg(), headers=kopf)
    w.client.post(weg(kennung="custom-zwei"), headers=kopf)
    antwort = w.client.delete(weg(), headers=kopf)
    assert antwort.status_code == 200
    assert antwort.json() == {"bereiche": ["custom-zwei", "ideas", "sales"]}
    assert w.bereiche(w.markeb) == {"custom-zwei", "ideas", "sales"}
    assert K not in auskunft(w, kopf)


def test_aendert_nur_die_bereiche_der_regel(w):
    w.speicher.regel_setzen(w.markeb.id, "organization", w.markeb.id, None, ["ideas", "sales"], "Hinweis")
    w.client.post(weg(), headers=w.als(w.cas))
    regel = w.speicher.regel(w.markeb.id, "organization", w.markeb.id)
    assert (regel.gesperrt, regel.meldung) == (None, "Hinweis")
    assert w.bereiche(w.markec) == {"ideas"}                   # andere Marken bleiben


def test_entfernen_aus_null_bleibt_null(w):
    w.speicher.regel_setzen(w.markeb.id, "organization", w.markeb.id, None, None, "Hinweis")
    antwort = w.client.delete(weg(), headers=w.als(w.opa))
    assert antwort.status_code == 200 and antwort.json() == {"bereiche": None}
    assert w.speicher.regel(w.markeb.id, "organization", w.markeb.id).bereiche is None


def test_eintragen_in_null_ergibt_genau_die_kennung(w):
    # Null heisst bei der Organisation: keine Bereiche (regeln.wirksam). Danach hat sie genau den Custom Space.
    w.speicher.regel_setzen(w.markeb.id, "organization", w.markeb.id, None, None, "Hinweis")
    antwort = w.client.post(weg(), headers=w.als(w.opa))
    assert antwort.status_code == 200 and antwort.json() == {"bereiche": [K]}
    regel = w.speicher.regel(w.markeb.id, "organization", w.markeb.id)
    assert (regel.gesperrt, regel.bereiche, regel.meldung) == (None, {K}, "Hinweis")
    assert auskunft(w, w.als(w.cas)) == [K]


def test_eintragen_in_leere_liste_ergibt_genau_die_kennung(w):
    w.speicher.regel_setzen(w.markeb.id, "organization", w.markeb.id, None, [], "")
    assert w.client.post(weg(), headers=w.als(w.opa)).json() == {"bereiche": [K]}
    assert auskunft(w, w.als(w.cas)) == [K]


def test_marke_ohne_regel(w):
    # Eine fehlende Regel entsteht beim Eintragen wie beim Anlegen einer Marke (gesperrt null, Meldung leer);
    # Entfernen legt keine an.
    leer = w.speicher.organisation_anlegen("leer", "Leer")
    antwort = w.client.delete(weg("leer"), headers=w.mit(w.custom_klartext))
    assert antwort.status_code == 200 and antwort.json() == {"bereiche": None}
    assert (leer.id, "organization", leer.id) not in w.speicher._regeln
    antwort = w.client.post(weg("leer"), headers=w.mit(w.custom_klartext))
    assert antwort.status_code == 200 and antwort.json() == {"bereiche": [K]}
    assert w.speicher._regeln[(leer.id, "organization", leer.id)] == Regel("organization", None, frozenset({K}), "")
