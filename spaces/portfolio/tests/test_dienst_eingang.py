"""Tests fuer den Eingang im Dienst (Wege aus dienst_eingang.py, gebaut von dienst.app_bauen).

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Jeder Test bekommt eine frische
Firma aus hilfen.py. `c(name)` ist ein Client, der als diese Person angemeldet ist: `_wer` liest
ihren Namen aus dem Kopf `X-Person`. Alle Clients eines Tests teilen Speicher und Uhr. Bewertet
wird mit dem `BeispielPruefer`, wo nichts anderes steht; fuer Milos Vorhaben gibt er 47 %.
"""
from __future__ import annotations

import logging
import warnings
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.beispiel import BeispielPruefer
from spaces.portfolio.bewertung import OHNE_BELEG, KriteriumUrteil, SichtUrteil
from spaces.portfolio.dienst import GRUND_SATZ, Angemeldet, NichtAngemeldet, app_bauen
from spaces.portfolio.eingang import Angaben, AufwandsAngabe
from spaces.portfolio.pruefung import PrueferFehler
from spaces.portfolio.raster import RASTER
from spaces.portfolio.speicher import GRUENDE
from spaces.portfolio.tests.hilfen import ORG, T, alles, firma, kennung, speicher_fixture
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

KOPF = "X-Person"
ANDERE = "andere"
PROZENT_MILO = 47  # BeispielPruefer: Nutzen 18, Dringlichkeit 9, Machbarkeit 14, Risiko 12, Passung 6 = 59 Punkte
KEIN_PRUEFER = "Hier ist kein Prüfer angeschlossen."
NUTZEN_BELEG = {"zu": "nutzen", "beschreibung": "Anrufstatistik 2026", "verweis": "Ablage Kundenservice"}


class Uhr:
    def __init__(self) -> None:
        self.jetzt = T

    def __call__(self):
        return self.jetzt


class Spion:
    """Ein Pruefer, der antwortet, was der Test vorgibt, oder den vorgegebenen Fehler wirft."""

    kennung = "spion"

    def __init__(self, antwort=None, fehler=None, dabei=None):
        self.antwort, self.fehler, self.dabei = antwort, fehler, dabei

    def bewerten(self, unterlage):
        if self.dabei:
            self.dabei()
        if self.fehler:
            raise self.fehler
        return self.antwort


def _wer(s):
    def wer(request):
        mitglied = next((m for m in s.mitglieder(ORG) if m.name == request.headers.get(KOPF)), None)
        if mitglied is None:
            raise NichtAngemeldet()
        return Angemeldet(ORG, mitglied, f"member:{mitglied.id}")
    return wer


speicher = speicher_fixture()


@pytest.fixture
def s(speicher):
    return firma(speicher)


@pytest.fixture
def uhr():
    return Uhr()


@pytest.fixture
def bauen(s, uhr):
    """Baut die App (Vorgabe: mit BeispielPruefer) und gibt `client(name)` zurueck."""
    def bauen(speicher=None, **mehr):
        mehr.setdefault("pruefer", BeispielPruefer())
        app = app_bauen(speicher or s, _wer(s), uhr=uhr, **mehr)
        clients: dict[str, TestClient] = {}

        def client(name: str) -> TestClient:
            if name not in clients:
                clients[name] = TestClient(app, headers={KOPF: name})
            return clients[name]
        return client
    return bauen


@pytest.fixture
def c(bauen):
    return bauen()


def rumpf(s, **aenderungen):
    """Vollstaendige Angaben als JSON, Aufwand im Marketing; ein Nutzen-Beleg fehlt noch."""
    werte = {
        "name": "Rücksendung im Kundenportal", "art": "intern", "auftraggeber": "Kundenservice",
        "ziel": "Kunden melden Rücksendungen selbst im Portal an.",
        "nutzen": "Weniger Anrufe im Kundenservice.", "profiteure": "Kundenservice und Kunden",
        "abbruchkriterien": "Nach drei Monaten nutzen weniger als 10 % das Formular.",
        "wunschtermin": "2027-06-30",
        "aufwaende": [{"abteilung_id": kennung(s, "Marketing"), "aufwand_pt": 20,
                       "start_monat": "2027-01", "end_monat": "2027-03"}],
        "folge_bei_verzug": "", "risiken": "", "ziel_id": None,
    }
    werte.update(aenderungen)
    return werte


def anlegen(c, s, wer="Milo", **aenderungen) -> str:
    antwort = c(wer).post("/v1/vorhaben", json=rumpf(s, **aenderungen))
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def beleg_dazu(c, wer, pid) -> str:
    antwort = c(wer).post(f"/v1/vorhaben/{pid}/belege", json=NUTZEN_BELEG)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["belege"][-1]["id"]


def bestaetigen(c, wer, pid):
    return c(wer).post(f"/v1/vorhaben/{pid}/bestaetigen", json={})


def einreichen(c, s, wer="Milo", **aenderungen) -> str:
    """Angelegt, mit Nutzen-Beleg und bestaetigt (damit auch bewertet, wenn ein Pruefer da ist)."""
    pid = anlegen(c, s, wer, **aenderungen)
    beleg_dazu(c, wer, pid)
    antwort = bestaetigen(c, wer, pid)
    assert antwort.status_code == 200, antwort.text
    return pid


def voll(c, wer, pid):
    antwort = c(wer).get(f"/v1/vorhaben/{pid}")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def entscheiden(c, wer, pid, **rumpf_):
    return c(wer).post(f"/v1/vorhaben/{pid}/entscheidung", json=rumpf_)


def sicht(v, name):
    return next(x for x in v["bewertungen"][0]["sichten"] if x["sicht"] == name)


def fuenf_und_nur_belegguete_mit_beleg():
    return tuple(SichtUrteil(sicht_, tuple(KriteriumUrteil(k.schluessel, 5, "Grund",
                                                           ("B1",) if k.schluessel == "nutzen_belegguete" else ())
                                           for k in ks), "Urteil")
                 for sicht_, ks in RASTER.items())


# --- Einreichen und Bestaetigen ---------------------------------------------------------------
def test_einreichen_setzt_die_person_aus_der_anmeldung(c, s):
    falsch = c("Milo").post("/v1/vorhaben", json={**rumpf(s), "eingereicht_von_id": kennung(s, "Gesa")})
    assert falsch.status_code == 422
    assert set(falsch.json()) == {"fehler"}
    assert c("Gesa").get("/v1/eingang").json()["vorhaben"] == []
    antwort = c("Milo").post("/v1/vorhaben", json=rumpf(s))
    assert antwort.status_code == 201
    v = antwort.json()
    assert v["eingereicht_von"] == {"name": "Milo", "abteilung": "Marketing"}
    assert (v["stand"], v["eigen"], v["eingereicht_am"]) == ("vorhaben", True, T.isoformat())


def test_unvollstaendig_bestaetigen(c, s):
    pid = anlegen(c, s, abbruchkriterien="")
    antwort = bestaetigen(c, "Milo", pid)
    assert antwort.status_code == 409
    fehlt = ["mindestens ein Beleg für den Nutzen", "Abbruchkriterien"]
    assert antwort.json() == {"fehler": "Es fehlt noch: mindestens ein Beleg für den Nutzen, Abbruchkriterien.",
                              "fehlt": fehlt}
    v = voll(c, "Milo", pid)
    assert (v["stand"], v["bewertungen"], v["fehlt"]) == ("vorhaben", [], fehlt)


def test_bestaetigen_bewertet(c, s):
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    antwort = bestaetigen(c, "Milo", pid)
    assert antwort.status_code == 200
    v = antwort.json()
    assert v["stand"] == "in_pruefung"
    assert isinstance(v["bewertungen"][0]["prozent"], int)
    assert v["pruefung"] is None
    assert (v["prozent"], v["empfehlung"], v["bewertung_aktuell"]) == (PROZENT_MILO, "nicht_annehmen", True)


def test_nutzen_angabe_ohne_beleg_zaehlt_null(bauen, s):
    c = bauen(pruefer=Spion(fuenf_und_nur_belegguete_mit_beleg()))
    pid = einreichen(c, s)
    kriterien = {k["schluessel"]: k for k in sicht(voll(c, "Milo", pid), "nutzen")["kriterien"]}
    assert kriterien["nutzen_messbar"]["punkte"] == 0
    assert kriterien["nutzen_messbar"]["begruendung"] == OHNE_BELEG
    assert (kriterien["nutzen_belegguete"]["punkte"], kriterien["nutzen_belegguete"]["belege"]) == (5, ["B1"])


@pytest.mark.parametrize("wert, erwartet", [("2027-06-30", "2027-06-30"), (None, None)])
def test_wunschtermin_als_tag(c, s, wert, erwartet):
    antwort = c("Milo").post("/v1/vorhaben", json=rumpf(s, wunschtermin=wert))
    assert antwort.status_code == 201
    assert antwort.json()["angaben"]["wunschtermin"] == erwartet


@pytest.mark.parametrize("wert", ["2027-13-01", "20270630", 20270630, "morgen", "2027-06-30T00:00:00", ""])
def test_falscher_wunschtermin_ist_422(c, s, wert):
    antwort = c("Milo").post("/v1/vorhaben", json=rumpf(s, wunschtermin=wert))
    assert antwort.status_code == 422
    assert set(antwort.json()) == {"fehler"}
    assert c("Milo").get("/v1/eingang").json()["vorhaben"] == []


@pytest.mark.parametrize("start, ende", [("2027-01", "9999-12"), ("1999-12", "2027-03"), ("9999-01", "9999-12")])
def test_aufwand_ausserhalb_2000_bis_2099_ist_422(c, s, start, ende):
    # Ein Endmonat wie 9999-12 liess die Monatsliste der Last nie enden und legte den Dienst lahm.
    aufwaende = [{"abteilung_id": kennung(s, "Marketing"), "aufwand_pt": 20, "start_monat": start, "end_monat": ende}]
    antwort = c("Milo").post("/v1/vorhaben", json=rumpf(s, aufwaende=aufwaende))
    assert antwort.status_code == 422
    assert antwort.json() == {"fehler": "Monat muss JJJJ-MM sein, Jahr 2000 bis 2099."}
    assert c("Milo").get("/v1/eingang").json()["vorhaben"] == []


def test_aufwand_an_den_grenzen_2000_und_2099(c, s):
    aufwaende = [{"abteilung_id": kennung(s, "Marketing"), "aufwand_pt": 20,
                  "start_monat": "2000-01", "end_monat": "2099-12"}]
    antwort = c("Milo").post("/v1/vorhaben", json=rumpf(s, aufwaende=aufwaende))
    assert antwort.status_code == 201, antwort.text
    assert [(a["start_monat"], a["end_monat"]) for a in antwort.json()["angaben"]["aufwaende"]] == [
        ("2000-01", "2099-12")]


def test_ungueltige_angaben_nennen_den_grund(c, s):
    antwort = c("Milo").post("/v1/vorhaben", json=rumpf(s, name="   "))
    assert antwort.status_code == 422
    assert antwort.json() == {"fehler": "Name muss 1 bis 120 Zeichen haben."}


# --- Sehen ------------------------------------------------------------------------------------
def test_mitglieder(c, s):
    mitglieder = c("Kemal").get("/v1/mitglieder").json()
    assert [m["name"] for m in mitglieder] == ["Gesa", "Ida", "Ilja", "Kemal", "Kira", "Mara", "Milo"]
    assert mitglieder[1] == {"id": kennung(s, "Ida"), "name": "Ida", "stufe": "leitung",
                             "abteilung": {"id": kennung(s, "IT"), "name": "IT"}}


def test_eingang_zeigt_nur_was_man_sehen_darf(c, s):
    milos = einreichen(c, s, "Milo")
    kiras = anlegen(c, s, "Kira", name="Schulung im Kundenservice")

    def kennungen(wer):
        return {v["id"] for v in c(wer).get("/v1/eingang").json()["vorhaben"]}
    assert kennungen("Kemal") == set()
    assert kennungen("Milo") == {milos}
    assert kennungen("Mara") == kennungen("Gesa") == {milos, kiras}


def test_eingang_reihenfolge_und_kopf(c, s, uhr):
    entwurf = anlegen(c, s, "Kira", name="Entwurf")
    uhr.jetzt = T + timedelta(minutes=1)
    erstes = einreichen(c, s, "Milo", name="Erstes")
    uhr.jetzt = T + timedelta(minutes=2)
    zweites = einreichen(c, s, "Mara", name="Zweites")
    eingang = c("Gesa").get("/v1/eingang").json()
    assert (eingang["pruefer"], eingang["schwelle"]) == ("vorfuehrung", 70)
    assert [v["id"] for v in eingang["vorhaben"]] == [erstes, zweites, entwurf]
    assert set(eingang["vorhaben"][0]) == {"id", "name", "stand", "eingereicht_von", "eingereicht_am", "prozent",
                                           "empfehlung", "bewertung_aktuell", "fehlt", "eigen"}
    oben = eingang["vorhaben"][0]
    assert (oben["name"], oben["stand"], oben["prozent"], oben["fehlt"], oben["eigen"]) == (
        "Erstes", "in_pruefung", PROZENT_MILO, [], False)
    unten = eingang["vorhaben"][2]
    assert (unten["prozent"], unten["empfehlung"], unten["bewertung_aktuell"]) == (None, None, None)
    assert unten["fehlt"] == ["mindestens ein Beleg für den Nutzen"]


def test_abgelehnt_steht_unten(c, s):
    abgelehnt = einreichen(c, s, "Milo", name="Abgelehnt")
    assert entscheiden(c, "Ida", abgelehnt, art="abgelehnt", begruendung="Passt nicht.").status_code == 200
    zurueck = einreichen(c, s, "Milo", name="Zurückgestellt")
    assert entscheiden(c, "Ida", zurueck, art="zurueckgestellt", begruendung="Später.").status_code == 200
    offen = anlegen(c, s, "Milo", name="Offen")
    pruefung = einreichen(c, s, "Milo", name="In Prüfung")
    assert [v["name"] for v in c("Gesa").get("/v1/eingang").json()["vorhaben"]] == [
        "In Prüfung", "Offen", "Zurückgestellt", "Abgelehnt"]
    assert offen and pruefung


def test_eingang_ohne_pruefer_nennt_keinen(bauen):
    assert bauen(pruefer=None)("Gesa").get("/v1/eingang").json()["pruefer"] is None


def test_fremdes_vorhaben_ist_404(c, s):
    pid = einreichen(c, s)
    for weg in (f"/v1/vorhaben/{pid}", f"/v1/projekte/{pid}"):
        antwort = c("Kemal").get(weg)
        assert antwort.status_code == 404
        assert set(antwort.json()) == {"fehler"}
    assert c("Milo").get(f"/v1/projekte/{pid}").status_code == 200
    assert c("Ida").get(f"/v1/projekte/{pid}").status_code == 200


@pytest.mark.parametrize("stand", ["vorhaben", "in_pruefung", "zurueckgestellt", "abgelehnt", "angenommen"])
def test_stufe_1_zeigt_vorhaben_nur_wer_sie_sehen_darf(c, s, stand):
    pid = anlegen(c, s) if stand == "vorhaben" else einreichen(c, s)
    if stand in ("zurueckgestellt", "abgelehnt"):
        assert entscheiden(c, "Ida", pid, art=stand, begruendung="Später.").status_code == 200
    if stand == "angenommen":
        assert entscheiden(c, "Gesa", pid, art=stand, begruendung="Muss sein.", ueberstimmen=True,
                           projektleitung_id=kennung(s, "Kira")).status_code == 200
    assert voll(c, "Gesa", pid)["stand"] == stand
    sichtbar = stand == "angenommen"
    for wer in ("Kemal", "Ilja"):  # Mitarbeit, nicht eingereicht
        assert c(wer).get(f"/v1/projekte/{pid}").status_code == (200 if sichtbar else 404)
        anteil = {"abteilung_id": kennung(s, "IT"), "start_monat": "2027-01", "end_monat": "2027-02"}
        assert c(wer).post(f"/v1/projekte/{pid}/anteile", json=anteil).status_code == (403 if sichtbar else 404)
    for wer in ("Milo", "Ida", "Gesa"):  # eingereicht, Leitung, Geschaeftsfuehrung
        assert c(wer).get(f"/v1/projekte/{pid}").status_code == 200


def test_unbekannte_kennung_ist_404(c):
    for weg in ("/v1/vorhaben/gibtsnicht", "/v1/projekte/gibtsnicht"):
        assert c("Gesa").get(weg).status_code == 404
    assert c("Gesa").post("/v1/belege/gibtsnicht/gesehen", json={}).status_code == 404


def test_voll_hat_alle_felder(c, s):
    ziel = s.ziel_einspielen(ORG, "Weniger Anrufe")
    pid = einreichen(c, s, ziel_id=ziel.id)
    v = voll(c, "Ida", pid)
    assert set(v) == {"id", "name", "stand", "eingereicht_von", "eingereicht_am", "prozent", "empfehlung",
                      "bewertung_aktuell", "fehlt", "eigen", "angaben", "ziele", "belege", "bewertungen", "pruefung",
                      "entscheidungen", "darf", "verdraengung", "verlauf"}
    assert v["angaben"] == {
        "name": "Rücksendung im Kundenportal", "art": "intern", "auftraggeber": "Kundenservice",
        "ziel": "Kunden melden Rücksendungen selbst im Portal an.", "nutzen": "Weniger Anrufe im Kundenservice.",
        "profiteure": "Kundenservice und Kunden",
        "abbruchkriterien": "Nach drei Monaten nutzen weniger als 10 % das Formular.",
        "wunschtermin": "2027-06-30", "folge_bei_verzug": "", "risiken": "",
        "aufwaende": [{"abteilung": {"id": kennung(s, "Marketing"), "name": "Marketing"}, "aufwand_pt": 20,
                       "start_monat": "2027-01", "end_monat": "2027-03"}],
        "unternehmensziel": {"id": ziel.id, "text": "Weniger Anrufe", "beendet": False},
    }
    assert v["ziele"] == [{"id": ziel.id, "text": "Weniger Anrufe"}]
    beleg = v["belege"][0]
    assert beleg == {"id": beleg["id"], "kurz": "B1", "zu": "nutzen", "beschreibung": "Anrufstatistik 2026",
                     "verweis": "Ablage Kundenservice", "gesehen_von": None, "gesehen_am": None,
                     "zurueckgezogen": False}
    bewertung = v["bewertungen"][0]
    assert set(bewertung) == {"zeit", "prozent", "empfehlung", "aktuell", "raster_version", "sichten"}
    assert (bewertung["zeit"], bewertung["aktuell"], bewertung["raster_version"]) == (T.isoformat(), True, 2)
    assert [x["sicht"] for x in bewertung["sichten"]] == list(RASTER)
    nutzen = sicht(v, "nutzen")
    assert set(nutzen) == {"sicht", "name", "punkte", "urteil", "todos", "kriterien"}
    assert (nutzen["name"], nutzen["punkte"]) == ("Nutzen", 18)
    assert nutzen["kriterien"][0] == {"schluessel": "nutzen_messbar", "name": "Der Nutzen ist messbar benannt",
                                      "art": "beleg", "punkte": 4, "begruendung": "Feste Regel der Vorführung.",
                                      "belege": ["B1"]}
    assert v["entscheidungen"] == []
    assert set(v["verdraengung"]) == {"rang", "ueberbucht", "ungepflegt", "wartende"}


def test_verlauf_nennt_die_pruefung(c, s):
    pid = einreichen(c, s)
    for weg in (f"/v1/vorhaben/{pid}", f"/v1/projekte/{pid}"):
        verlauf = c("Ida").get(weg).json()["verlauf"]
        assert (verlauf[0]["art"], verlauf[0]["urheber"]) == ("bewertung", "Prüfung")
        assert {e["urheber"] for e in verlauf[1:]} == {"Milo"}


def test_darf_passt_zur_person(c, s):
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    assert voll(c, "Milo", pid)["darf"] == {"aendern": True, "bestaetigen": True, "bewertung_verlangen": True,
                                            "entscheiden": False, "ueberstimmen": False}
    assert voll(c, "Ida", pid)["darf"] == {"aendern": False, "bestaetigen": False, "bewertung_verlangen": True,
                                           "entscheiden": False, "ueberstimmen": False}
    bestaetigen(c, "Milo", pid)
    assert voll(c, "Milo", pid)["darf"] == {"aendern": True, "bestaetigen": False, "bewertung_verlangen": True,
                                            "entscheiden": False, "ueberstimmen": False}
    assert voll(c, "Ida", pid)["darf"] == {"aendern": False, "bestaetigen": False, "bewertung_verlangen": True,
                                           "entscheiden": True, "ueberstimmen": False}
    assert voll(c, "Gesa", pid)["darf"] == {"aendern": False, "bestaetigen": False, "bewertung_verlangen": True,
                                            "entscheiden": True, "ueberstimmen": True}
    entscheiden(c, "Ida", pid, art="abgelehnt", begruendung="Passt nicht.")
    assert voll(c, "Milo", pid)["darf"] == {"aendern": False, "bestaetigen": False, "bewertung_verlangen": False,
                                            "entscheiden": False, "ueberstimmen": False}
    assert voll(c, "Gesa", pid)["darf"]["entscheiden"] is False


def test_ohne_pruefer_darf_niemand_bewertung_verlangen(bauen, s):
    c = bauen(pruefer=None)
    pid = einreichen(c, s)
    assert voll(c, "Milo", pid)["darf"]["bewertung_verlangen"] is False
    assert voll(c, "Gesa", pid)["darf"]["bewertung_verlangen"] is False


# --- Aendern und Belege -----------------------------------------------------------------------
def test_nur_wer_eingereicht_hat_aendert(c, s):
    pid = einreichen(c, s)
    neu = rumpf(s, name="Rücksendung per App")
    antwort = c("Mara").put(f"/v1/vorhaben/{pid}", json=neu)
    assert antwort.status_code == 403
    assert set(antwort.json()) == {"fehler"}
    antwort = c("Milo").put(f"/v1/vorhaben/{pid}", json=neu)
    assert antwort.status_code == 200
    v = antwort.json()
    assert (v["name"], v["angaben"]["name"], v["stand"], v["bewertung_aktuell"]) == (
        "Rücksendung per App", "Rücksendung per App", "vorhaben", False)


def test_beleg_anlegen_und_zurueckziehen(c, s):
    pid = anlegen(c, s)
    assert c("Mara").post(f"/v1/vorhaben/{pid}/belege", json=NUTZEN_BELEG).status_code == 403
    bid = beleg_dazu(c, "Milo", pid)
    assert c("Mara").post(f"/v1/belege/{bid}/zurueckziehen", json={}).status_code == 403
    antwort = c("Milo").post(f"/v1/belege/{bid}/zurueckziehen", json={})
    assert antwort.status_code == 200
    v = antwort.json()
    assert v["belege"][0]["zurueckgezogen"] is True
    assert v["fehlt"] == ["mindestens ein Beleg für den Nutzen"]
    for falsch in ({**NUTZEN_BELEG, "zu": "kosmos"}, {**NUTZEN_BELEG, "beschreibung": "  "}):
        antwort = c("Milo").post(f"/v1/vorhaben/{pid}/belege", json=falsch)
        assert antwort.status_code == 422
        assert set(antwort.json()) == {"fehler"}
    assert len(voll(c, "Milo", pid)["belege"]) == 1


def test_beleg_abhaken(c, s):
    pid = einreichen(c, s)
    bid = voll(c, "Milo", pid)["belege"][0]["id"]
    assert c("Milo").post(f"/v1/belege/{bid}/gesehen", json={}).status_code == 403
    antwort = c("Ida").post(f"/v1/belege/{bid}/gesehen", json={})
    assert antwort.status_code == 200
    beleg = antwort.json()["belege"][0]
    assert (beleg["gesehen_von"], beleg["gesehen_am"]) == ("Ida", T.isoformat())


def test_beleg_eines_fremden_vorhabens_ist_404(c, s):
    pid = einreichen(c, s)
    bid = voll(c, "Milo", pid)["belege"][0]["id"]
    assert c("Kemal").post(f"/v1/belege/{bid}/zurueckziehen", json={}).status_code == 404
    assert c("Kemal").post(f"/v1/belege/{bid}/gesehen", json={}).status_code == 404


def test_nach_der_entscheidung_ist_nichts_mehr_zu_aendern(c, s):
    pid = einreichen(c, s)
    entscheiden(c, "Ida", pid, art="abgelehnt", begruendung="Passt nicht.")
    antwort = c("Milo").put(f"/v1/vorhaben/{pid}", json=rumpf(s, name="Noch einmal"))
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": GRUND_SATZ["entschieden"]}


# --- Entscheiden ------------------------------------------------------------------------------
def test_wer_eingereicht_hat_kann_nicht_annehmen(c, s):
    annehmen = {"art": "angenommen", "begruendung": "Passt.", "projektleitung_id": kennung(s, "Kira")}
    milos = einreichen(c, s, "Milo")
    assert entscheiden(c, "Milo", milos, **annehmen).status_code == 403
    maras = einreichen(c, s, "Mara")
    assert entscheiden(c, "Mara", maras, **annehmen).status_code == 403
    gesas = einreichen(c, s, "Gesa")
    for ueberstimmen in (False, True):
        antwort = entscheiden(c, "Gesa", gesas, **annehmen, ueberstimmen=ueberstimmen)
        assert antwort.status_code == 403
        assert set(antwort.json()) == {"fehler"}
    assert {voll(c, "Gesa", pid)["stand"] for pid in (milos, maras, gesas)} == {"in_pruefung"}


def test_annehmen_benennt_die_projektleitung(c, s):
    s.schwelle_setzen(ORG, 40)
    pid = einreichen(c, s)
    antwort = entscheiden(c, "Ida", pid, art="angenommen", projektleitung_id=kennung(s, "Kira"))
    assert antwort.status_code == 200
    v = antwort.json()
    assert v["stand"] == "angenommen"
    assert v["entscheidungen"] == [{"zeit": T.isoformat(), "art": "angenommen", "von": "Ida", "begruendung": "",
                                    "ueberstimmt": False, "prozent": PROZENT_MILO, "schwelle": 40}]
    assert "verdraengung" not in v
    projekt = c("Ida").get(f"/v1/projekte/{pid}").json()
    assert projekt["projektleitung"] == {"id": kennung(s, "Kira"), "name": "Kira"}
    assert c("Kemal").get(f"/v1/projekte/{pid}").status_code == 200  # angenommen: kein Vorhaben mehr


def test_annehmen_ohne_projektleitung(c, s):
    s.schwelle_setzen(ORG, 40)
    pid = einreichen(c, s)
    antwort = entscheiden(c, "Ida", pid, art="angenommen")
    assert antwort.status_code == 422
    assert antwort.json() == {"fehler": "Eine Annahme braucht eine Projektleitung."}
    assert voll(c, "Ida", pid)["stand"] == "in_pruefung"


def test_unter_der_schwelle_nur_geschaeftsfuehrung_mit_begruendung(c, s):
    pid = einreichen(c, s)
    kira = kennung(s, "Kira")
    antwort = entscheiden(c, "Ida", pid, art="angenommen", projektleitung_id=kira)
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": GRUND_SATZ["unter_schwelle"]}
    assert entscheiden(c, "Ida", pid, art="angenommen", projektleitung_id=kira, ueberstimmen=True,
                       begruendung="Muss sein.").status_code == 403
    antwort = entscheiden(c, "Gesa", pid, art="angenommen", projektleitung_id=kira, ueberstimmen=True)
    assert antwort.status_code == 422
    assert set(antwort.json()) == {"fehler"}
    begruendung = "Der Vertrag mit dem Kunden verlangt es bis Juni."
    antwort = entscheiden(c, "Gesa", pid, art="angenommen", projektleitung_id=kira, ueberstimmen=True,
                          begruendung=begruendung)
    assert antwort.status_code == 200
    erste = antwort.json()["entscheidungen"][0]
    assert (erste["ueberstimmt"], erste["von"], erste["begruendung"]) == (True, "Gesa", begruendung)
    assert begruendung in c("Ida").get(f"/v1/projekte/{pid}").text


def test_ablehnen_braucht_eine_begruendung(c, s):
    pid = einreichen(c, s)
    assert entscheiden(c, "Ida", pid, art="abgelehnt").status_code == 422
    assert entscheiden(c, "Ida", pid, art="vielleicht", begruendung="x").status_code == 422
    antwort = entscheiden(c, "Ida", pid, art="zurueckgestellt", begruendung="Erst im Frühjahr.")
    assert antwort.status_code == 200
    assert antwort.json()["stand"] == "zurueckgestellt"
    antwort = entscheiden(c, "Ida", pid, art="zurueckgestellt", begruendung="Noch einmal.")
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": GRUND_SATZ["falscher_stand"]}


def test_verdraengung_vor_dem_annehmen(c, s):
    it, ida, kira = kennung(s, "IT"), kennung(s, "Ida"), kennung(s, "Kira")
    s.kapazitaet_setzen(ORG, it, "2027-01", 20, ida, T)
    laufend = s.projekt_anlegen(ORG, "Neues Kundenportal", "intern", "Geschäftsführung", kira, kira, T)
    anteil = s.anteil_anlegen(ORG, laufend.id, it, "2027-01", "2027-01", kira, T)
    s.paket_anlegen(ORG, anteil.id, "Lasttest", 15, ida, T)
    pid = einreichen(c, s, aufwaende=[{"abteilung_id": it, "aufwand_pt": 20,
                                       "start_monat": "2027-01", "end_monat": "2027-02"}])
    verdraengung = voll(c, "Ida", pid)["verdraengung"]
    assert verdraengung["ueberbucht"][0]["abteilung"] == "IT"
    assert verdraengung["wartende"][0]["name"] == "Neues Kundenportal"
    assert verdraengung == {
        "rang": 1,
        "ueberbucht": [{"abteilung": "IT", "monat": "2027-01", "kapazitaet": 20, "last": 25}],
        "ungepflegt": [{"abteilung": "IT", "monat": "2027-02"}],
        "wartende": [{"id": laufend.id, "name": "Neues Kundenportal", "prozent": None}],
    }
    assert "verdraengung" not in voll(c, "Milo", pid)


# --- Bewertung --------------------------------------------------------------------------------
def test_dieselben_angaben_zweimal(c, s):
    pid = einreichen(c, s)
    assert c("Milo").put(f"/v1/vorhaben/{pid}", json=rumpf(s)).status_code == 200
    assert bestaetigen(c, "Milo", pid).status_code == 200
    assert len(voll(c, "Milo", pid)["bewertungen"]) == 1
    antwort = c("Milo").post(f"/v1/projekte/{pid}/bewertung", json={})
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": GRUND_SATZ["unveraendert"]}


def test_neue_angaben_werden_am_naechsten_tag_bewertet(c, s, uhr):
    pid = einreichen(c, s)
    assert c("Milo").put(f"/v1/vorhaben/{pid}", json=rumpf(s, nutzen="Halb so viele Anrufe.")).status_code == 200
    v = bestaetigen(c, "Milo", pid).json()  # heute schon bewertet: es gilt die letzte Bewertung
    assert (v["stand"], len(v["bewertungen"]), v["bewertung_aktuell"]) == ("in_pruefung", 1, False)
    assert v["bewertungen"][0]["aktuell"] is False
    antwort = c("Ida").post(f"/v1/projekte/{pid}/bewertung", json={})
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": GRUND_SATZ["heute_schon"]}
    uhr.jetzt = T + timedelta(days=1)
    antwort = c("Ida").post(f"/v1/projekte/{pid}/bewertung", json={})
    assert antwort.status_code == 202
    assert antwort.json() == {"pruefung": {"stand": "fertig", "grund": ""}}
    v = voll(c, "Milo", pid)
    assert [b["aktuell"] for b in v["bewertungen"]] == [True, False]
    assert "sichten" in v["bewertungen"][0] and "sichten" not in v["bewertungen"][1]
    assert v["bewertung_aktuell"] is True


def test_bewertung_fuer_ein_laufendes_projekt(c, s, uhr):
    kira = kennung(s, "Kira")
    laufend = s.projekt_anlegen(ORG, "Neues Kundenportal", "intern", "Geschäftsführung", kira, kira, T)
    assert c("Ida").post(f"/v1/projekte/{laufend.id}/bewertung", json={}).status_code == 404  # ohne Einreichung
    angaben = Angaben(name="Neues Kundenportal", art="intern", auftraggeber="Geschäftsführung", ziel="Ein Portal.",
                      nutzen="Weniger Anrufe.", profiteure="Kunden", abbruchkriterien="Keine Nutzung.",
                      wunschtermin=date(2027, 6, 30),
                      aufwaende=(AufwandsAngabe(kennung(s, "IT"), 40, "2027-01", "2027-03"),))
    s.einreichung_einspielen(ORG, laufend.id, angaben, T)
    assert c("Kemal").post(f"/v1/projekte/{laufend.id}/bewertung", json={}).status_code == 403
    antwort = c("Ida").post(f"/v1/projekte/{laufend.id}/bewertung", json={})
    assert antwort.status_code == 202
    assert antwort.json() == {"pruefung": {"stand": "fertig", "grund": ""}}
    assert s.bewertungen(ORG, laufend.id)[0].anlass == "leitung"
    assert s.bewertungen(ORG, laufend.id)[0].verlangt_von_id == kennung(s, "Ida")


def test_bewertung_faellt_aus(bauen, s):
    c = bauen(pruefer=Spion(fehler=PrueferFehler("nicht_erreichbar")))
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    antwort = bestaetigen(c, "Milo", pid)
    assert antwort.status_code == 200
    v = antwort.json()
    assert v["pruefung"] == {"stand": "gescheitert", "grund": "nicht_erreichbar"}
    assert (v["stand"], v["bewertungen"]) == ("in_pruefung", [])


def test_ohne_pruefer(bauen, s):
    c = bauen(pruefer=None)
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    antwort = bestaetigen(c, "Milo", pid)
    assert antwort.status_code == 200
    v = antwort.json()
    assert (v["stand"], v["bewertungen"], v["pruefung"]) == ("in_pruefung", [], None)
    antwort = c("Milo").post(f"/v1/projekte/{pid}/bewertung", json={})
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": KEIN_PRUEFER}


def test_starten_wird_benutzt(bauen, s):
    laeufe = []
    c = bauen(starten=laeufe.append)
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    v = bestaetigen(c, "Milo", pid).json()
    assert v["bewertungen"] == []
    assert v["pruefung"]["stand"] == "offen"
    antwort = c("Milo").post(f"/v1/projekte/{pid}/bewertung", json={})
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": GRUND_SATZ["laeuft_schon"]}
    assert len(laeufe) == 1
    laeufe[0]()
    v = voll(c, "Milo", pid)
    assert len(v["bewertungen"]) == 1
    assert v["pruefung"] is None


def test_lauf_nach_der_entscheidung_aendert_den_wert_nicht(bauen, s, caplog):
    # Die Geschaeftsfuehrung nimmt gegen die (noch fehlende) Bewertung an, waehrend der Lauf offen ist.
    laeufe = []
    c = bauen(starten=laeufe.append)
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    assert bestaetigen(c, "Milo", pid).json()["pruefung"]["stand"] == "offen"
    antwort = entscheiden(c, "Gesa", pid, art="angenommen", projektleitung_id=kennung(s, "Kira"),
                          ueberstimmen=True, begruendung="Der Vertrag verlangt es bis Juni.")
    assert antwort.status_code == 200, antwort.text
    vorher = c("Kira").get(f"/v1/projekte/{pid}").json()  # Projektleitung: sieht auch den Verlauf
    assert vorher["prozent_bewertung"] is None
    with caplog.at_level(logging.WARNING, logger="portfolio"):
        laeufe.pop()()  # der Lauf wird erst jetzt fertig
    nachher = c("Kira").get(f"/v1/projekte/{pid}").json()
    assert nachher["prozent_bewertung"] is None and nachher["rang"] == vorher["rang"]
    assert s.bewertungen(ORG, pid) == [] and s.entscheidungen(ORG, pid)[0].prozent is None
    assert s.pruefauftrag(ORG, pid).stand == "veraltet"
    assert "bewertung" not in [e["art"] for e in nachher["verlauf"]]


def test_bewertung_verlangen_antwortet_mit_dem_offenen_auftrag(bauen, s, uhr):
    laeufe = []
    c = bauen(starten=laeufe.append)
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    bestaetigen(c, "Milo", pid)
    laeufe.pop()()
    c("Milo").put(f"/v1/vorhaben/{pid}", json=rumpf(s, nutzen="Halb so viele Anrufe."))
    bestaetigen(c, "Milo", pid)
    uhr.jetzt = T + timedelta(days=1)
    antwort = c("Milo").post(f"/v1/projekte/{pid}/bewertung", json={})
    assert antwort.status_code == 202
    assert antwort.json() == {"pruefung": {"stand": "offen", "grund": ""}}


def test_haengender_lauf_wird_als_abgelaufen_gezeigt(bauen, s, uhr):
    laeufe = []
    c = bauen(starten=laeufe.append)
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    bestaetigen(c, "Milo", pid)
    uhr.jetzt = T + timedelta(minutes=31)
    assert voll(c, "Milo", pid)["pruefung"] == {"stand": "gescheitert", "grund": "abgelaufen"}


class _SpeichernGehtSchief:
    """Wickelt den Speicher ein; `bewertung_speichern` wirft einen unerwarteten Fehler."""

    def __init__(self, innen) -> None:
        self._innen = innen

    def __getattr__(self, name):
        return getattr(self._innen, name)

    def bewertung_speichern(self, *args, **kwargs):
        raise RuntimeError("Rücksendung im Kundenportal")


def test_lauf_mit_unerwartetem_fehler_reisst_nichts_mit(bauen, s, caplog):
    c = bauen(speicher=_SpeichernGehtSchief(s))
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    with caplog.at_level(logging.WARNING, logger="portfolio"):
        antwort = bestaetigen(c, "Milo", pid)
    assert antwort.status_code == 200
    assert antwort.json()["pruefung"] == {"stand": "offen", "grund": ""}
    assert [r.levelno for r in caplog.records] == [logging.ERROR]


class _ScheiternGehtSchief:
    """Wickelt den Speicher ein; `pruefauftrag_scheitern` wirft einen unerwarteten Fehler."""

    def __init__(self, innen) -> None:
        self._innen = innen

    def __getattr__(self, name):
        return getattr(self._innen, name)

    def pruefauftrag_scheitern(self, *args, **kwargs):
        raise RuntimeError("Speicher besetzt")


def test_unerwarteter_fehler_nach_modellfehler_protokolliert_nur_die_art(bauen, s, caplog):
    """Text des Modells (hier ein erfundenes Beleg-Kurzzeichen im Fehler des Urteils) kommt nie ins Protokoll,
    auch nicht ueber die Kette der Ausnahmen, wenn danach das Scheitern-Setzen selbst scheitert."""
    geheim = "GEHEIMER-MODELLTEXT"
    c = bauen(speicher=_ScheiternGehtSchief(s), pruefer=Spion(alles(4, (geheim,))))
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    with caplog.at_level(logging.DEBUG, logger="portfolio"):
        assert bestaetigen(c, "Milo", pid).status_code == 200
    assert [r.levelno for r in caplog.records] == [logging.ERROR]
    assert "RuntimeError" in caplog.text
    assert geheim not in caplog.text
    assert all(r.exc_info is None and r.exc_text is None for r in caplog.records)


def test_veraltete_bewertung_wird_protokolliert_und_verworfen(bauen, s, caplog):
    milo = kennung(s, "Milo")
    neu = {}
    spion = Spion(alles(4, ("B1",)), dabei=lambda: s.einreichung_setzen(ORG, neu["pid"], neu["angaben"], milo, T))
    c = bauen(pruefer=spion)
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    neu.update(pid=pid, angaben=replace(s.einreichung(ORG, pid).angaben, nutzen="Anders."))
    with caplog.at_level(logging.WARNING, logger="portfolio"):
        antwort = bestaetigen(c, "Milo", pid)
    assert antwort.status_code == 200
    v = antwort.json()
    assert (v["stand"], v["bewertungen"], v["pruefung"]) == ("vorhaben", [], None)
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    assert "Rücksendung" not in caplog.text and "Anders." not in caplog.text


def test_gescheiterter_lauf_wird_ohne_freitext_protokolliert(bauen, s, caplog):
    c = bauen(pruefer=Spion(fehler=PrueferFehler("budget")))
    pid = anlegen(c, s)
    beleg_dazu(c, "Milo", pid)
    with caplog.at_level(logging.WARNING, logger="portfolio"):
        assert bestaetigen(c, "Milo", pid).status_code == 200
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    assert "budget" in caplog.text
    assert "Rücksendung" not in caplog.text and "Milo" not in caplog.text


# --- Was kein Weg annimmt ---------------------------------------------------------------------
WEGE_MIT_RUMPF = [
    ("post", "/v1/vorhaben", "angaben"),
    ("put", "/v1/vorhaben/{pid}", "angaben"),
    ("post", "/v1/vorhaben/{pid}/belege", "beleg"),
    ("post", "/v1/belege/{bid}/zurueckziehen", "leer"),
    ("post", "/v1/belege/{bid}/gesehen", "leer"),
    ("post", "/v1/vorhaben/{pid}/bestaetigen", "leer"),
    ("post", "/v1/projekte/{pid}/bewertung", "leer"),
    ("post", "/v1/vorhaben/{pid}/entscheidung", "entscheidung"),
]


@pytest.mark.parametrize("feld", ["prozent", "empfehlung"])
@pytest.mark.parametrize("methode, weg, art", WEGE_MIT_RUMPF)
def test_kein_weg_nimmt_prozent_oder_empfehlung(c, s, methode, weg, art, feld):
    pid = anlegen(c, s)
    bid = beleg_dazu(c, "Milo", pid)
    ruempfe = {"angaben": rumpf(s), "beleg": NUTZEN_BELEG, "leer": {},
               "entscheidung": {"art": "angenommen", "begruendung": "Passt.",
                                "projektleitung_id": kennung(s, "Kira"), "ueberstimmen": True}}
    wer = "Gesa" if art == "entscheidung" or weg.endswith("gesehen") else "Milo"
    antwort = getattr(c(wer), methode)(weg.format(pid=pid, bid=bid), json={**ruempfe[art], feld: 90})
    assert antwort.status_code == 422
    assert set(antwort.json()) == {"fehler"}
    v = voll(c, "Gesa", pid)
    assert (v["stand"], v["bewertungen"], v["belege"][0]["gesehen_von"], len(v["belege"])) == (
        "vorhaben", [], None, 1)


def test_jeder_grund_hat_einen_satz():
    assert set(GRUND_SATZ) == set(GRUENDE)
    assert all(satz.endswith(".") for satz in GRUND_SATZ.values())


def test_kein_feld_fuer_geld():
    from spaces.portfolio import dienst_eingang
    quelltext = Path(dienst_eingang.__file__).read_text(encoding="utf-8").lower()
    for wort in ("iban", "konto", "summe", "kosten", "tagessatz"):
        assert wort not in quelltext


# --- Fremde Organisation ----------------------------------------------------------------------
def zweite_organisation(s):
    """Eine zweite Organisation im selben Speicher, mit einem bestaetigten Vorhaben samt Beleg."""
    abteilung = s.abteilung_einspielen(ANDERE, "IT").id
    leitung = s.mitglied_anlegen(ANDERE, "Ida", abteilung, "leitung").id
    milo = s.mitglied_anlegen(ANDERE, "Milo", abteilung, "mitarbeit").id
    ziel = s.ziel_einspielen(ANDERE, "Wachsen").id
    angaben = Angaben(name="Fremdes Vorhaben", art="intern", auftraggeber="IT", ziel="Ein Ziel.", nutzen="Viel.",
                      profiteure="Alle", abbruchkriterien="Keins.", wunschtermin=date(2027, 6, 30),
                      aufwaende=(AufwandsAngabe(abteilung, 10, "2027-01", "2027-02"),), ziel_id=ziel)
    pid = s.vorhaben_anlegen(ANDERE, angaben, milo, T).id
    bid = s.beleg_anlegen(ANDERE, pid, "nutzen", "Zahl", "Ablage", milo, T).id
    s.einreichung_bestaetigen(ANDERE, pid, milo, T)
    return {"abteilung": abteilung, "leitung": leitung, "ziel": ziel, "pid": pid, "bid": bid}


def test_fremde_organisation_ist_404(c, s):
    fremd = zweite_organisation(s)
    eigen = einreichen(c, s)
    pid, bid = fremd["pid"], fremd["bid"]
    fremder_aufwand = [{"abteilung_id": fremd["abteilung"], "aufwand_pt": 5,
                        "start_monat": "2027-01", "end_monat": "2027-01"}]
    entscheidung = {"art": "angenommen", "begruendung": "Passt.", "projektleitung_id": fremd["leitung"],
                    "ueberstimmen": True}
    aufrufe = [
        ("Gesa", "get", f"/v1/vorhaben/{pid}", None),
        ("Gesa", "get", f"/v1/projekte/{pid}", None),
        ("Gesa", "put", f"/v1/vorhaben/{pid}", rumpf(s)),
        ("Gesa", "post", f"/v1/vorhaben/{pid}/belege", NUTZEN_BELEG),
        ("Gesa", "post", f"/v1/belege/{bid}/zurueckziehen", {}),
        ("Gesa", "post", f"/v1/belege/{bid}/gesehen", {}),
        ("Gesa", "post", f"/v1/vorhaben/{pid}/bestaetigen", {}),
        ("Gesa", "post", f"/v1/projekte/{pid}/bewertung", {}),
        ("Gesa", "post", f"/v1/vorhaben/{pid}/entscheidung", entscheidung),
        # Kennungen der anderen Organisation im Rumpf
        ("Milo", "post", "/v1/vorhaben", rumpf(s, aufwaende=fremder_aufwand)),
        ("Milo", "post", "/v1/vorhaben", rumpf(s, ziel_id=fremd["ziel"])),
        ("Milo", "put", f"/v1/vorhaben/{eigen}", rumpf(s, aufwaende=fremder_aufwand)),
        ("Gesa", "post", f"/v1/vorhaben/{eigen}/entscheidung", entscheidung),
    ]
    for wer, methode, weg, json_ in aufrufe:
        antwort = getattr(c(wer), methode)(weg, **({} if json_ is None else {"json": json_}))
        assert antwort.status_code == 404, (wer, methode, weg, antwort.text)
        assert set(antwort.json()) == {"fehler"}
    assert [v["id"] for v in c("Gesa").get("/v1/eingang").json()["vorhaben"]] == [eigen]
    assert len(c("Gesa").get("/v1/mitglieder").json()) == 7
    assert (s.projekt(ANDERE, pid).stand, s.bewertungen(ANDERE, pid), s.entscheidungen(ANDERE, pid)) == (
        "in_pruefung", [], [])
    assert s.beleg(ANDERE, bid).gesehen_von_id is None and s.beleg(ANDERE, bid).zurueckgezogen_am is None
    assert voll(c, "Gesa", eigen)["stand"] == "in_pruefung"
