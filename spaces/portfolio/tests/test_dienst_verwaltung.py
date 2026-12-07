"""Tests fuer die Pflege der Organisation: Abteilungen und Ziele, der Verlauf der Organisation.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Jeder Test bekommt eine frische Firma
aus hilfen.py; `c(name)` ist ein Client, der als diese Person angemeldet ist. Abteilungen anlegen und
umbenennen, Ziele anlegen und beenden darf nur die Geschaeftsfuehrung (Gesa); jede Aenderung steht im
Verlauf der Organisation, den nur sie liest. Ein beendetes Ziel steht beim Einreichen und im Gespraech
nicht mehr zur Auswahl, an bestehenden Vorhaben bleibt es mit dem Zusatz "beendet".
"""
from __future__ import annotations

import warnings
from dataclasses import replace
from datetime import date, timedelta

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio import rechte
from spaces.portfolio.beispiel import ORG as BEISPIEL_ORG
from spaces.portfolio.beispiel import beispielfirma
from spaces.portfolio.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.portfolio.dienst_gespraech import namen_der_organisation
from spaces.portfolio.dienst_verwaltung import ABTEILUNG_SCHON_DA, ZIEL_SCHON_BEENDET
from spaces.portfolio.eingang import AufwandsAngabe
from spaces.portfolio.gespraech import Entwurf, EntwurfBeleg, FuehrerAntwort
from spaces.portfolio.modell import Mitglied, OrgEintrag
from spaces.portfolio.speicher import Doppelt, Gesperrt, NichtGefunden, Ungueltig
from spaces.portfolio.tests.hilfen import (
    NUR_GEDAECHTNIS,
    ORG,
    T,
    firma,
    kennung,
    milos_angaben,
    speicher_fixture,
)
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

KOPF = "X-Person"
FREMD = "andere"
GRUND = "Das Ziel ist erreicht."
SPAETER = T + timedelta(hours=1)


class Uhr:
    def __init__(self) -> None:
        self.jetzt = T

    def __call__(self):
        return self.jetzt


class Stub:
    """Ein Fuehrer, der feste Teile vorschlaegt und jede Unterlage festhaelt."""

    kennung = "stub"

    def __init__(self, teile=None):
        self.teile = teile or {}
        self.unterlagen = []

    def antworten(self, unterlage):
        self.unterlagen.append(unterlage)
        return FuehrerAntwort("Danke.", dict(self.teile))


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
    def bauen(**mehr):
        app = app_bauen(s, _wer(s), uhr=uhr, **mehr)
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


def gesa(s):
    return kennung(s, "Gesa")


def ziel(s, text="Weniger Anrufe", jetzt=T):
    return s.ziel_anlegen(ORG, text, gesa(s), jetzt)


def eintraege(s, org=ORG):
    return [(e.art, e.alt, e.neu, e.urheber_id) for e in s.org_verlauf(org)]


# --- Rechte ----------------------------------------------------------------------------------
def test_recht_nur_geschaeftsfuehrung():
    for stufe, darf in (("mitarbeit", False), ("leitung", False), ("geschaeftsfuehrung", True)):
        assert rechte.darf_organisation_pflegen(Mitglied("m", "M", "a", stufe)) is darf


def test_wege_nur_fuer_die_geschaeftsfuehrung(c, s):
    it, z = kennung(s, "IT"), ziel(s).id
    vorher = (s.abteilungen(ORG), s.ziele(ORG), s.org_verlauf(ORG))
    for wer in ("Ilja", "Ida"):  # Mitarbeit und Leitung
        for antwort in (c(wer).post("/v1/abteilungen", json={"name": "Einkauf"}),
                        c(wer).post(f"/v1/abteilungen/{it}/name", json={"name": "Technik"}),
                        c(wer).post("/v1/ziele", json={"text": "Wachsen"}),
                        c(wer).post(f"/v1/ziele/{z}/beenden", json={"grund": GRUND}),
                        c(wer).get("/v1/verwaltung/verlauf")):
            assert antwort.status_code == 403, (wer, antwort.request.url)
            assert antwort.json() == {"fehler": "Dafür fehlt die Berechtigung."}
    assert (s.abteilungen(ORG), s.ziele(ORG), s.org_verlauf(ORG)) == vorher


def test_unbekannt_vor_dem_recht(c):
    for wer in ("Ilja", "Gesa"):
        for antwort in (c(wer).post("/v1/abteilungen/gibt-es-nicht/name", json={"name": "Technik"}),
                        c(wer).post("/v1/ziele/gibt-es-nicht/beenden", json={"grund": GRUND})):
            assert antwort.status_code == 404, (wer, antwort.request.url)
            assert antwort.json() == {"fehler": "Das gibt es hier nicht."}


def test_fremde_organisation_ist_unbekannt(c, s):
    s.mitglied_anlegen(FREMD, "Olga", s.abteilung_einspielen(FREMD, "Vertrieb").id, "geschaeftsfuehrung")
    olga = s.mitglieder(FREMD)[0].id
    fremde_abteilung = s.abteilung_anlegen(FREMD, "Einkauf", olga, T)
    fremdes_ziel = s.ziel_anlegen(FREMD, "Wachsen", olga, T)
    for antwort in (c("Gesa").post(f"/v1/abteilungen/{fremde_abteilung.id}/name", json={"name": "Technik"}),
                    c("Gesa").post(f"/v1/ziele/{fremdes_ziel.id}/beenden", json={"grund": GRUND})):
        assert antwort.status_code == 404
    assert [z["id"] for z in c("Ilja").get("/v1/ziele").json()] == []
    assert c("Gesa").get("/v1/verwaltung/verlauf").json() == []
    assert [e.art for e in s.org_verlauf(FREMD)] == ["ziel_angelegt", "abteilung_angelegt"]
    assert fremde_abteilung in s.abteilungen(FREMD)


def test_ohne_anmeldung_401(c, s):
    for antwort in (c("Niemand").get("/v1/ziele"), c("Niemand").get("/v1/verwaltung/verlauf"),
                    c("Niemand").post("/v1/abteilungen", json={"name": "Einkauf"})):
        assert antwort.status_code == 401


# --- Abteilungen -----------------------------------------------------------------------------
def test_abteilung_anlegen_und_umbenennen(c, s, uhr):
    antwort = c("Gesa").post("/v1/abteilungen", json={"name": "  Einkauf  "})
    assert antwort.status_code == 201, antwort.text
    neu = antwort.json()
    assert set(neu) == {"id", "name"} and neu["name"] == "Einkauf"
    assert {"id": neu["id"], "name": "Einkauf"} in c("Ilja").get("/v1/abteilungen").json()

    uhr.jetzt = SPAETER
    antwort = c("Gesa").post(f"/v1/abteilungen/{neu['id']}/name", json={"name": "Beschaffung"})
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {"id": neu["id"], "name": "Beschaffung"}
    assert {a.id: a.name for a in s.abteilungen(ORG)}[neu["id"]] == "Beschaffung"
    assert eintraege(s) == [("abteilung_umbenannt", "Einkauf", "Beschaffung", gesa(s)),
                            ("abteilung_angelegt", "", "Einkauf", gesa(s))]
    assert [e.zeit for e in s.org_verlauf(ORG)] == [SPAETER, T]


def test_abteilung_doppelt_ohne_gross_und_klein(c, s):
    for name in ("IT", "it", " Marketing ", "KUNDENSERVICE"):
        antwort = c("Gesa").post("/v1/abteilungen", json={"name": name})
        assert antwort.status_code == 409, name
        assert antwort.json() == {"fehler": ABTEILUNG_SCHON_DA}
    antwort = c("Gesa").post(f"/v1/abteilungen/{kennung(s, 'IT')}/name", json={"name": "marketing"})
    assert antwort.status_code == 409 and antwort.json() == {"fehler": ABTEILUNG_SCHON_DA}
    assert len(s.abteilungen(ORG)) == 3 and s.org_verlauf(ORG) == []

    # Die eigene Abteilung nur anders geschrieben ist kein Doppel.
    antwort = c("Gesa").post(f"/v1/abteilungen/{kennung(s, 'IT')}/name", json={"name": "it"})
    assert antwort.status_code == 200 and antwort.json()["name"] == "it"
    # Derselbe Name noch einmal aendert nichts.
    antwort = c("Gesa").post(f"/v1/abteilungen/{kennung(s, 'it')}/name", json={"name": " it "})
    assert antwort.status_code == 422
    assert eintraege(s) == [("abteilung_umbenannt", "IT", "it", gesa(s))]


@pytest.mark.parametrize("name", ["", "   ", "x" * 81, "Ein\nkauf"])
def test_abteilung_name_grenzen(c, s, name):
    assert c("Gesa").post("/v1/abteilungen", json={"name": name}).status_code == 422
    assert c("Gesa").post(f"/v1/abteilungen/{kennung(s, 'IT')}/name", json={"name": name}).status_code == 422
    assert len(s.abteilungen(ORG)) == 3 and s.org_verlauf(ORG) == []


def test_abteilung_name_genau_80(c):
    assert c("Gesa").post("/v1/abteilungen", json={"name": "x" * 80}).status_code == 201


@pytest.mark.parametrize("rumpf", [{}, {"name": 5}, {"name": "Einkauf", "id": "x"}, {"name": None}])
def test_abteilung_rumpf_streng(c, rumpf):
    assert c("Gesa").post("/v1/abteilungen", json=rumpf).status_code == 422


# --- Ziele -----------------------------------------------------------------------------------
def test_ziele_anlegen_lesen_beenden(c, s, uhr):
    antwort = c("Gesa").post("/v1/ziele", json={"text": " Weniger Anrufe "})
    assert antwort.status_code == 201, antwort.text
    z = antwort.json()
    assert z == {"id": z["id"], "text": "Weniger Anrufe", "beendet": False, "beendet_am": None}
    zweites = c("Gesa").post("/v1/ziele", json={"text": "Wachsen"}).json()

    uhr.jetzt = SPAETER
    antwort = c("Gesa").post(f"/v1/ziele/{z['id']}/beenden", json={"grund": f"  {GRUND} "})
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {**z, "beendet": True, "beendet_am": SPAETER.isoformat()}

    # Jedes Mitglied liest alle Ziele, auch beendete.
    for wer in ("Ilja", "Ida", "Gesa"):
        assert c(wer).get("/v1/ziele").json() == [
            {**z, "beendet": True, "beendet_am": SPAETER.isoformat()}, zweites]
    assert eintraege(s) == [("ziel_beendet", "Weniger Anrufe", GRUND, gesa(s)),
                            ("ziel_angelegt", "", "Wachsen", gesa(s)),
                            ("ziel_angelegt", "", "Weniger Anrufe", gesa(s))]

    zweimal = c("Gesa").post(f"/v1/ziele/{z['id']}/beenden", json={"grund": GRUND})
    assert zweimal.status_code == 409 and zweimal.json() == {"fehler": ZIEL_SCHON_BEENDET}
    assert len(s.org_verlauf(ORG)) == 3
    assert s.ziele(ORG)[0].beendet_am == SPAETER


@pytest.mark.parametrize("text", ["", "  ", "x" * 301, "Zwei\nZeilen"])
def test_ziel_text_grenzen(c, s, text):
    assert c("Gesa").post("/v1/ziele", json={"text": text}).status_code == 422
    assert s.ziele(ORG) == [] and s.org_verlauf(ORG) == []


def test_ziel_text_genau_300_und_grund_genau_1000(c):
    z = c("Gesa").post("/v1/ziele", json={"text": "x" * 300})
    assert z.status_code == 201
    assert c("Gesa").post(f"/v1/ziele/{z.json()['id']}/beenden", json={"grund": "g" * 1000}).status_code == 200


@pytest.mark.parametrize("grund", ["", "   ", "g" * 1001])
def test_grund_grenzen(c, s, grund):
    z = ziel(s)
    assert c("Gesa").post(f"/v1/ziele/{z.id}/beenden", json={"grund": grund}).status_code == 422
    assert s.ziele(ORG)[0].beendet_am is None and len(s.org_verlauf(ORG)) == 1


@pytest.mark.parametrize("rumpf", [{}, {"text": 3}, {"text": "Wachsen", "beendet": True}])
def test_ziel_rumpf_streng(c, rumpf):
    assert c("Gesa").post("/v1/ziele", json=rumpf).status_code == 422


# --- Ein beendetes Ziel ----------------------------------------------------------------------
def _vorhaben_rumpf(s, **aenderungen):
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


def test_beendetes_ziel_nicht_beim_einreichen(c, s):
    alt, offen = ziel(s, "Weniger Anrufe"), ziel(s, "Wachsen")
    s.ziel_beenden(ORG, alt.id, GRUND, gesa(s), T)
    antwort = c("Milo").post("/v1/vorhaben", json=_vorhaben_rumpf(s, ziel_id=alt.id))
    assert antwort.status_code == 422
    assert "beendet" in antwort.json()["fehler"]
    assert s.projekte(ORG) == []

    antwort = c("Milo").post("/v1/vorhaben", json=_vorhaben_rumpf(s, ziel_id=offen.id))
    assert antwort.status_code == 201, antwort.text
    vorhaben = antwort.json()
    assert vorhaben["ziele"] == [{"id": offen.id, "text": "Wachsen"}]  # die Auswahl ohne das beendete
    # Ein bestehendes Vorhaben darf nicht nachtraeglich auf das beendete wechseln.
    antwort = c("Milo").put(f"/v1/vorhaben/{vorhaben['id']}", json=_vorhaben_rumpf(s, ziel_id=alt.id))
    assert antwort.status_code == 422


def test_bestehendes_vorhaben_behaelt_beendetes_ziel(c, s):
    z = ziel(s)
    antwort = c("Milo").post("/v1/vorhaben", json=_vorhaben_rumpf(s, ziel_id=z.id))
    assert antwort.status_code == 201
    pid = antwort.json()["id"]
    assert antwort.json()["angaben"]["unternehmensziel"] == {"id": z.id, "text": "Weniger Anrufe", "beendet": False}

    s.ziel_beenden(ORG, z.id, GRUND, gesa(s), T)
    voll = c("Milo").get(f"/v1/vorhaben/{pid}").json()
    assert voll["angaben"]["unternehmensziel"] == {"id": z.id, "text": "Weniger Anrufe", "beendet": True}
    assert voll["ziele"] == []
    # Aendern mit demselben Ziel bleibt moeglich.
    antwort = c("Milo").put(f"/v1/vorhaben/{pid}", json=_vorhaben_rumpf(s, ziel_id=z.id, nutzen="Mehr Ruhe."))
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["angaben"]["unternehmensziel"]["beendet"] is True
    assert s.einreichung(ORG, pid).angaben.ziel_id == z.id


@NUR_GEDAECHTNIS  # Gespraech: PgSpeicher ab Task 11b
def test_beendetes_ziel_nicht_im_gespraech(bauen, s):
    alt, offen = ziel(s, "Weniger Anrufe"), ziel(s, "Wachsen")
    s.ziel_beenden(ORG, alt.id, GRUND, gesa(s), T)
    namen = namen_der_organisation(s, ORG)
    assert namen.ziel_text == {offen.id: "Wachsen"} and namen.ziel_kennung == {"Wachsen": offen.id}

    stub = Stub(teile={"ziel_text": "Weniger Anrufe"})
    c = bauen(fuehrer=stub)
    gid = c("Milo").post("/v1/gespraeche", json={}).json()["id"]
    assert c("Milo").post(f"/v1/gespraeche/{gid}/nachrichten", json={"text": "Hallo"}).status_code == 202
    assert stub.unterlagen[-1].ziele == ("Wachsen",)
    assert s.gespraech(ORG, gid).entwurf.ziel_id is None  # der Agent kann das beendete nicht waehlen
    assert c("Milo").get(f"/v1/gespraeche/{gid}").json()["entwurf"]["ziel_text"] is None


def _voller_entwurf(s, **anders):
    werte = dict(
        name="Rücksendung im Portal", art="intern", auftraggeber="Kundenservice",
        ziel="Kunden melden Rücksendungen selbst an.", nutzen="Weniger Anrufe.", profiteure="Kundenservice",
        abbruchkriterien="Nach drei Monaten unter 10 %.", wunschtermin=date(2027, 6, 30),
        aufwaende=(AufwandsAngabe(kennung(s, "Marketing"), 20, "2027-01", "2027-03"),),
        belege=(EntwurfBeleg("nutzen", "Anrufstatistik 2026", "Ablage Kundenservice"),))
    werte.update(anders)
    return Entwurf(**werte)


@NUR_GEDAECHTNIS  # Gespraech: PgSpeicher ab Task 11b
def test_entwurf_mit_inzwischen_beendetem_ziel(c, s):
    """Was im Gespraech zu sehen ist, wird uebernommen: das beendete Ziel faellt weg, der Rest bleibt."""
    z = ziel(s)
    milo = kennung(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    g = s.nachricht_annehmen(ORG, g.id, milo, "Hallo", T)
    s.antwort_speichern(ORG, g.id, "Bitte prüfen.", _voller_entwurf(s, ziel_id=z.id), T, g.wartet_seit)
    s.ziel_beenden(ORG, z.id, GRUND, gesa(s), T)

    assert c("Milo").get(f"/v1/gespraeche/{g.id}").json()["entwurf"]["ziel_text"] is None
    antwort = c("Milo").post(f"/v1/gespraeche/{g.id}/uebernehmen", json={})
    assert antwort.status_code == 201, antwort.text
    pid = antwort.json()["vorhaben_id"]
    assert s.einreichung(ORG, pid).angaben.ziel_id is None
    assert c("Milo").get(f"/v1/vorhaben/{pid}").json()["angaben"]["unternehmensziel"] is None


# --- Speicher --------------------------------------------------------------------------------
def test_speicher_abteilung(s):
    neu = s.abteilung_anlegen(ORG, " Einkauf ", gesa(s), T)
    assert neu.name == "Einkauf" and neu in s.abteilungen(ORG)
    with pytest.raises(Doppelt):
        s.abteilung_anlegen(ORG, "einkauf", gesa(s), T)
    with pytest.raises(Doppelt):
        s.abteilung_umbenennen(ORG, neu.id, "IT", gesa(s), T)
    with pytest.raises(NichtGefunden):
        s.abteilung_umbenennen(ORG, "gibt-es-nicht", "Technik", gesa(s), T)
    with pytest.raises(NichtGefunden):  # wer aendert, muss Mitglied sein
        s.abteilung_anlegen(ORG, "Technik", "niemand", T)
    with pytest.raises(NichtGefunden):  # eine fremde Kennung ist unbekannt
        s.abteilung_umbenennen(FREMD, neu.id, "Technik", gesa(s), T)
    with pytest.raises(Ungueltig):
        s.abteilung_umbenennen(ORG, neu.id, "Einkauf", gesa(s), T)
    assert s.abteilungen(FREMD) == []
    assert eintraege(s) == [("abteilung_angelegt", "", "Einkauf", gesa(s))]
    assert s.org_verlauf(FREMD) == []


def test_speicher_ziel(s):
    z = ziel(s, " Wachsen ")
    assert (z.text, z.beendet_am) == ("Wachsen", None)
    beendet = s.ziel_beenden(ORG, z.id, GRUND, gesa(s), SPAETER)
    assert beendet == replace(z, beendet_am=SPAETER) and s.ziele(ORG) == [beendet]
    with pytest.raises(Gesperrt) as fehler:
        s.ziel_beenden(ORG, z.id, GRUND, gesa(s), SPAETER)
    assert fehler.value.grund == "schon_beendet"
    with pytest.raises(NichtGefunden):
        s.ziel_beenden(FREMD, z.id, GRUND, gesa(s), SPAETER)
    with pytest.raises(NichtGefunden):
        s.ziel_beenden(ORG, "gibt-es-nicht", GRUND, gesa(s), SPAETER)
    with pytest.raises(Ungueltig):
        s.ziel_beenden(ORG, ziel(s, "Neu").id, "", gesa(s), SPAETER)


def test_speicher_beendetes_ziel_beim_vorhaben(s):
    alt = ziel(s)
    milo = kennung(s, "Milo")
    p = s.vorhaben_anlegen(ORG, replace(milos_angaben(s), ziel_id=alt.id), milo, T)
    s.ziel_beenden(ORG, alt.id, GRUND, gesa(s), T)
    with pytest.raises(Ungueltig):
        s.vorhaben_anlegen(ORG, replace(milos_angaben(s), ziel_id=alt.id), milo, T)
    # Das bestehende Vorhaben behaelt es, auch beim Aendern.
    s.einreichung_setzen(ORG, p.id, replace(milos_angaben(s), ziel_id=alt.id, nutzen="Mehr Ruhe."), milo, T)
    assert s.einreichung(ORG, p.id).angaben.ziel_id == alt.id


def test_org_verlauf_neuester_zuerst_und_hoechstens(s):
    for i in range(5):
        s.abteilung_anlegen(ORG, f"Abteilung {i}", gesa(s), T + timedelta(minutes=i))
    verlauf = s.org_verlauf(ORG)
    assert [e.neu for e in verlauf] == [f"Abteilung {i}" for i in (4, 3, 2, 1, 0)]
    assert all(isinstance(e, OrgEintrag) and e.id for e in verlauf)
    assert [e.neu for e in s.org_verlauf(ORG, hoechstens=2)] == ["Abteilung 4", "Abteilung 3"]
    for falsch in (0, -1, True, "2"):
        with pytest.raises(Ungueltig):
            s.org_verlauf(ORG, hoechstens=falsch)


def test_beispielfirma_schreibt_keinen_organisationsverlauf():
    b = beispielfirma(T)
    assert b.abteilungen(BEISPIEL_ORG) and b.ziele(BEISPIEL_ORG)
    assert b.org_verlauf(BEISPIEL_ORG) == []


# --- Verlauf der Organisation im Dienst -------------------------------------------------------
def test_verlauf_lesen(c, s, uhr):
    c("Gesa").post("/v1/abteilungen", json={"name": "Einkauf"})
    uhr.jetzt = SPAETER
    z = c("Gesa").post("/v1/ziele", json={"text": "Wachsen"}).json()
    c("Gesa").post(f"/v1/ziele/{z['id']}/beenden", json={"grund": GRUND})
    antwort = c("Gesa").get("/v1/verwaltung/verlauf")
    assert antwort.status_code == 200
    gesa_ = {"id": gesa(s), "name": "Gesa"}
    assert antwort.json() == [
        {"zeit": SPAETER.isoformat(), "urheber": gesa_, "art": "ziel_beendet", "alt": "Wachsen", "neu": GRUND},
        {"zeit": SPAETER.isoformat(), "urheber": gesa_, "art": "ziel_angelegt", "alt": "", "neu": "Wachsen"},
        {"zeit": T.isoformat(), "urheber": gesa_, "art": "abteilung_angelegt", "alt": "", "neu": "Einkauf"},
    ]
