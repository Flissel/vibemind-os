"""Tests fuer den Plan-Vorschlag und die Hinweise im Dienst (Wege aus dienst_plan.py).

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Jeder Test bekommt eine frische
Firma aus hilfen.py, dazu eine fremde Organisation mit Olga. `c(name)` ist ein Client, der als diese
Person angemeldet ist. `starten` laeuft sofort in der Anfrage, ausser ein Test sammelt die Laeufe in
einer `Schlange`. Ein Modell oder das Netz wird nie gefragt: Stub-Planer antworten fest.
"""
from __future__ import annotations

import copy
import logging
import warnings
from dataclasses import replace
from datetime import timedelta

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.abo import AboFehler
from spaces.portfolio.dienst import AGENT, PLAN_GRUND_SATZ, Angemeldet, NichtAngemeldet, app_bauen
from spaces.portfolio.dienst_plan import (
    HINWEIS_TAGE,
    KEIN_PLANER,
    PLAN_FEHL_SATZ,
    PRUEF_GRUND_SATZ,
    SCHON_BESTAETIGT,
)
from spaces.portfolio.eingang import AufwandsAngabe
from spaces.portfolio.lauf import GRENZE
from spaces.portfolio.plan import BeispielPlaner, PlanUngueltig
from spaces.portfolio.pruefung import PRUEFER_GRUENDE, PrueferFehler
from spaces.portfolio.speicher import PLAN_FRIST, PLAN_GRUENDE, PRUEF_FRIST, Gesperrt
from spaces.portfolio.tests.hilfen import (
    ORG,
    T,
    bewertet,
    firma,
    kennung,
    milos_angaben,
    speicher_fixture,
    von_hand,
    vorhaben_mit,
)
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

KOPF = "X-Person"
ANDERE = "andere"
GEHEIM = "GEHEIMER-MODELLTEXT"


class Uhr:
    def __init__(self) -> None:
        self.jetzt = T

    def __call__(self):
        return self.jetzt


class StubPlaner:
    """Ein Planer, der vorschlaegt, was der Test vorgibt (sonst wie der Beispiel-Planer) oder wirft."""

    def __init__(self, antwort=None, fehler=None, kennung="stub"):
        self.antwort, self.fehler, self.kennung = antwort, fehler, kennung
        self.unterlagen: list = []

    def vorschlagen(self, unterlage):
        self.unterlagen.append(unterlage)
        if self.fehler is not None:
            raise self.fehler
        if self.antwort is None:
            return BeispielPlaner().vorschlagen(unterlage)
        return copy.deepcopy(self.antwort)


class Schlange:
    """`starten`, das die Laeufe nur sammelt; der Test fuehrt sie selbst aus."""

    def __init__(self) -> None:
        self.laeufe: list = []

    def __call__(self, lauf) -> None:
        self.laeufe.append(lauf)


def _wer(s):
    def wer(request):
        for org in (ORG, ANDERE):
            mitglied = next((m for m in s.mitglieder(org) if m.name == request.headers.get(KOPF)), None)
            if mitglied is not None:
                return Angemeldet(org, mitglied, f"member:{mitglied.id}")
        raise NichtAngemeldet()
    return wer


speicher = speicher_fixture()


@pytest.fixture
def s(speicher):
    firma(speicher)
    fremd = speicher.abteilung_einspielen(ANDERE, "IT")
    speicher.mitglied_anlegen(ANDERE, "Olga", fremd.id, "geschaeftsfuehrung")
    return speicher


@pytest.fixture
def uhr():
    return Uhr()


@pytest.fixture
def bauen(s, uhr):
    """Baut die App (Vorgabe: mit BeispielPlaner) und gibt `client(name)` zurueck."""
    def bauen(speicher=None, **mehr):
        mehr.setdefault("planer", BeispielPlaner())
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


def zwei_abteilungen(s, *mehr):
    """Milos Angaben mit Aufwand in IT (30 PT) und Marketing (20 PT), dazu `mehr`."""
    return replace(milos_angaben(s), aufwaende=(AufwandsAngabe(kennung(s, "IT"), 30, "2027-01", "2027-03"),
                                                AufwandsAngabe(kennung(s, "Marketing"), 20, "2027-02", "2027-04"),
                                                *mehr))


def eingereicht(s, angaben=None) -> str:
    """Milos Vorhaben, bestaetigt und mit voller Punktzahl bewertet (ueber der Schwelle)."""
    _, pid = vorhaben_mit(s, angaben or zwei_abteilungen(s))
    bewertet(s, pid, 5)
    return pid


def annehmen(c, s, pid, wer="Ida", leitung="Kira"):
    antwort = c(wer).post(f"/v1/vorhaben/{pid}/entscheidung",
                          json={"art": "angenommen", "projektleitung_id": kennung(s, leitung)})
    assert antwort.status_code == 200, antwort.text
    return antwort


def plaene(c, pid, wer="Kira"):
    antwort = c(wer).get(f"/v1/projekte/{pid}/plaene")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def angenommen_mit_plan(c, s, angaben=None) -> tuple[str, str]:
    """Angenommen, Projektleitung Kira; der Beispiel-Planer hat einen offenen Vorschlag. Gibt (Projekt, Plan)."""
    pid = eingereicht(s, angaben)
    annehmen(c, s, pid)
    vorschlag = plaene(c, pid)[0]
    assert vorschlag["stand"] == "offen"
    return pid, vorschlag["id"]


def anteil(c, wer, plan_id, s, abteilung):
    return c(wer).post(f"/v1/plaene/{plan_id}/anteil", json={"abteilung_id": kennung(s, abteilung)})


def ganz(c, wer, plan_id):
    return c(wer).post(f"/v1/plaene/{plan_id}/ganz", json={})


def verwerfen(c, wer, plan_id, grund="Passt so nicht."):
    return c(wer).post(f"/v1/plaene/{plan_id}/verwerfen", json={"grund": grund})


def hinweise(c, wer):
    antwort = c(wer).get("/v1/hinweise")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


# --- Vorschlag nach der Annahme ---------------------------------------------------------------
def test_annahme_stoesst_vorschlag_an(c, s):
    pid = eingereicht(s)
    annehmen(c, s, pid)
    liste = plaene(c, pid)
    assert len(liste) == 1
    p = liste[0]
    assert set(p) == {"id", "stand", "begruendung", "anteile", "ganz", "darf_ganz", "darf_verwerfen",
                      "darf_verlangen", "verworfen_grund", "grund_satz"}
    assert (p["stand"], p["ganz"], p["darf_ganz"], p["darf_verwerfen"], p["darf_verlangen"],
            p["verworfen_grund"], p["grund_satz"]) == ("offen", None, True, True, False, "", "")
    assert p["begruendung"]
    it = {"id": kennung(s, "IT"), "name": "IT"}
    assert p["anteile"][0] == {
        "abteilung": it, "start_monat": "2027-01", "end_monat": "2027-03",
        "pakete": [{"titel": "Vorbereitung", "aufwand_pt": 6, "fuer_space": False},
                   {"titel": "Umsetzung", "aufwand_pt": 18, "fuer_space": False},
                   {"titel": "Abschluss", "aufwand_pt": 6, "fuer_space": False}],
        "bestaetigt": None, "darf_bestaetigen": False}  # Kira leitet den Kundenservice, nicht die IT
    assert [a["abteilung"]["name"] for a in p["anteile"]] == ["IT", "Marketing"]
    projekt = c("Kira").get(f"/v1/projekte/{pid}").json()
    assert projekt["stand"] == "angenommen" and projekt["anteile"] == []
    assert s.pakete(ORG, pid) == []
    # Der Agent hat den Vorschlag geschrieben, keine Person; der Beispiel-Planer bucht keinen Lauf.
    eintrag = projekt["verlauf"][0]
    assert (eintrag["art"], eintrag["urheber"]) == ("plan_vorgeschlagen", AGENT)
    assert next(e for e in s.verlauf(ORG, pid) if e.art == "plan_vorgeschlagen").urheber_id == ""
    assert s.lauf_stand(ORG, "fuehren", T) == 0


def test_ohne_planer_kein_vorschlag(bauen, s):
    c = bauen(planer=None)
    pid = eingereicht(s)
    annehmen(c, s, pid)
    assert plaene(c, pid) == [] and s.plaene(ORG, pid) == []
    antwort = c("Kira").post(f"/v1/projekte/{pid}/plaene", json={})
    assert antwort.status_code == 409 and antwort.json() == {"fehler": KEIN_PLANER}


def test_ablehnen_stoesst_nichts_an(c, s):
    pid = eingereicht(s)
    antwort = c("Ida").post(f"/v1/vorhaben/{pid}/entscheidung", json={"art": "abgelehnt", "begruendung": "Nein."})
    assert antwort.status_code == 200
    assert s.plaene(ORG, pid) == []


class _Kaputt:
    """Ein Speicher, dessen `plan_anlegen` scheitert; alles andere reicht er durch."""

    def __init__(self, s, fehler):
        self._s, self._fehler = s, fehler

    def plan_anlegen(self, *args, **kwargs):
        raise self._fehler

    def __getattr__(self, name):
        return getattr(self._s, name)


@pytest.mark.parametrize("fehler", [Gesperrt("plan_offen"), RuntimeError(GEHEIM)])
def test_scheitert_der_vorschlag_gilt_die_annahme_trotzdem(bauen, s, fehler, caplog):
    c = bauen(speicher=_Kaputt(s, fehler))
    pid = eingereicht(s)
    with caplog.at_level(logging.DEBUG, logger="portfolio"):
        antwort = annehmen(c, s, pid)
    assert antwort.json()["stand"] == "angenommen" and s.projekt(ORG, pid).stand == "angenommen"
    assert GEHEIM not in caplog.text


def test_starten_scheitert_annahme_gilt_trotzdem(bauen, s, caplog):
    """Wie beim Verlangen: wirft `starten`, ist der Vorschlag gleich gescheitert (`nicht_erreichbar`)."""
    def kaputt(lauf):
        raise RuntimeError(GEHEIM)
    c = bauen(starten=kaputt)
    pid = eingereicht(s)
    with caplog.at_level(logging.DEBUG, logger="portfolio"):
        assert annehmen(c, s, pid).json()["stand"] == "angenommen"
    plan = s.plaene(ORG, pid)[0]
    assert (plan.stand, plan.verworfen_grund) == ("gescheitert", "nicht_erreichbar")
    eintrag = s.verlauf(ORG, pid)[0]
    assert (eintrag.art, eintrag.urheber_id, eintrag.neu) == ("plan_gescheitert", "", "nicht_erreichbar")
    assert GEHEIM not in caplog.text
    p = plaene(c, pid)[0]
    assert (p["stand"], p["grund_satz"], p["darf_verlangen"]) == (
        "gescheitert", PLAN_FEHL_SATZ["nicht_erreichbar"], True)  # nichts haengt bis PLAN_FRIST


def test_starten_scheitert_beim_verlangen_503_und_gescheitert(bauen, s, uhr, caplog):
    """Wirft `starten` bei POST .../plaene, ist der Vorschlag gescheitert (`nicht_erreichbar`), keine 500."""
    weiche = {"kaputt": False}

    def starten(lauf):
        if weiche["kaputt"]:
            raise RuntimeError(GEHEIM)
        lauf()
    c = bauen(planer=StubPlaner(fehler=AboFehler("nicht_erreichbar")), starten=starten)
    pid = eingereicht(s)
    annehmen(c, s, pid)  # der erste Vorschlag scheitert regulaer; Kira darf einen neuen verlangen
    weiche["kaputt"] = True
    uhr.jetzt = T + timedelta(minutes=1)
    with caplog.at_level(logging.DEBUG, logger="portfolio"):
        antwort = TestClient(c("Kira").app, headers={KOPF: "Kira"}, raise_server_exceptions=False).post(
            f"/v1/projekte/{pid}/plaene", json={})
    assert antwort.status_code == 503, antwort.text
    assert antwort.json() == {"fehler": PLAN_FEHL_SATZ["nicht_erreichbar"]}
    neu = s.plaene(ORG, pid)[0]
    assert (neu.stand, neu.verworfen_grund) == ("gescheitert", "nicht_erreichbar")
    eintrag = s.verlauf(ORG, pid)[0]
    assert (eintrag.art, eintrag.urheber_id, eintrag.neu, eintrag.zeit) == (
        "plan_gescheitert", "", "nicht_erreichbar", uhr.jetzt)
    assert GEHEIM not in caplog.text
    # Nichts haengt: ein neuer Vorschlag geht sofort wieder.
    weiche["kaputt"] = False
    assert c("Kira").post(f"/v1/projekte/{pid}/plaene", json={}).status_code == 202


# --- Bestaetigen ueber die Wege ---------------------------------------------------------------
def test_bestaetigen_ueber_wege(c, s):
    pid, plan_id = angenommen_mit_plan(c, s)

    antwort = anteil(c, "Ida", plan_id, s, "IT")
    assert antwort.status_code == 200, antwort.text
    p = antwort.json()
    assert p["stand"] == "offen"
    assert p["anteile"][0]["bestaetigt"] == {"von": "Ida", "am": T.isoformat()}
    assert p["anteile"][0]["darf_bestaetigen"] is False  # schon bestaetigt
    assert p["anteile"][1]["bestaetigt"] is None

    assert ganz(c, "Kira", plan_id).json()["ganz"] == {"von": "Kira", "am": T.isoformat()}
    assert s.projekt(ORG, pid).stand == "angenommen"  # Marketing fehlt noch

    antwort = anteil(c, "Mara", plan_id, s, "Marketing")
    assert antwort.status_code == 200
    p = antwort.json()
    assert p["stand"] == "gilt"
    assert (p["darf_ganz"], p["darf_verwerfen"]) == (False, False)
    assert [a["darf_bestaetigen"] for a in p["anteile"]] == [False, False]

    projekt = c("Ilja").get(f"/v1/projekte/{pid}").json()
    assert projekt["stand"] == "laeuft"
    assert projekt["fortschritt"] == {"prozent": 0, "erledigt_pt": 0, "gesamt_pt": 50, "ungeplant": []}
    # Fortschritt rechnet mit den neuen Paketen.
    it = next(a for a in projekt["anteile"] if a["abteilung"]["name"] == "IT")
    umsetzung = next(x for x in it["arbeitspakete"] if x["titel"] == "Umsetzung")
    assert c("Ilja").put(f"/v1/arbeitspakete/{umsetzung['id']}/stand", json={"stand": "erledigt"}).status_code == 200
    assert c("Ilja").get(f"/v1/projekte/{pid}").json()["fortschritt"]["erledigt_pt"] == 18
    # Portfolios der beteiligten Abteilungen zeigen das Projekt, das des Kundenservice nicht.
    for abteilung, drin in (("IT", True), ("Marketing", True), ("Kundenservice", False)):
        projekte = c("Ilja").get(f"/v1/portfolios/{kennung(s, abteilung)}").json()["projekte"]
        assert (pid in [x["id"] for x in projekte]) is drin, abteilung
        if drin:
            assert next(x for x in projekte if x["id"] == pid)["fortschritt"]["prozent"] == 36
    # Wer bestaetigt hat, steht im Verlauf, auch bei den angelegten Anteilen.
    arten = {(e["art"], e["urheber"]) for e in projekt["verlauf"]}
    assert {("plan_anteil_bestaetigt", "Ida"), ("plan_bestaetigt", "Kira"), ("plan_anteil_bestaetigt", "Mara"),
            ("anteil_angelegt", "Mara"), ("plan_gilt", "Mara")} <= arten


def test_zweimal_bestaetigen(c, s):
    _, plan_id = angenommen_mit_plan(c, s)
    assert anteil(c, "Ida", plan_id, s, "IT").status_code == 200
    antwort = anteil(c, "Ida", plan_id, s, "IT")
    assert antwort.status_code == 409 and antwort.json() == {"fehler": SCHON_BESTAETIGT}
    assert ganz(c, "Kira", plan_id).status_code == 200
    antwort = ganz(c, "Kira", plan_id)
    assert antwort.status_code == 409 and antwort.json() == {"fehler": SCHON_BESTAETIGT}


def test_abteilung_ohne_leitung_bestaetigt_die_geschaeftsfuehrung(c, s):
    einkauf = s.abteilung_einspielen(ORG, "Einkauf").id
    _, plan_id = angenommen_mit_plan(c, s, zwei_abteilungen(s, AufwandsAngabe(einkauf, 10, "2027-01", "2027-01")))
    vorschlag = plaene(c, s.plan(ORG, plan_id).projekt_id, wer="Gesa")[0]
    assert [a["darf_bestaetigen"] for a in vorschlag["anteile"]] == [False, False, True]
    assert anteil(c, "Ida", plan_id, s, "Einkauf").status_code == 403
    assert anteil(c, "Gesa", plan_id, s, "IT").status_code == 403  # die IT hat eine Leitung
    assert anteil(c, "Gesa", plan_id, s, "Einkauf").status_code == 200


def beteiligen(c, wer, pid, s, abteilung="Marketing"):
    return c(wer).post(f"/v1/projekte/{pid}/anteile", json={"abteilung_id": kennung(s, abteilung),
                                                            "start_monat": "2027-01", "end_monat": "2027-01"})


def test_vor_dem_start_kein_anteil_von_hand(c, s):
    """Regel R12: vor dem Start entstehen Anteile nur ueber den Plan; die Seite zeigt kein Formular."""
    pid, plan_id = angenommen_mit_plan(c, s)
    projekt = c("Kira").get(f"/v1/projekte/{pid}").json()
    assert (projekt["darf_fuehren"], projekt["darf_beteiligen"]) == (True, False)
    verlauf = s.verlauf(ORG, pid)
    antwort = beteiligen(c, "Kira", pid, s)
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": PLAN_GRUND_SATZ["plan_vor_beteiligen"]}
    assert s.anteile(ORG, pid) == [] and s.verlauf(ORG, pid) == verlauf
    assert beteiligen(c, "Ida", pid, s).status_code == 403  # das Recht kommt vor dem Stand
    # Ist der Plan bestaetigt, laeuft das Projekt; dann beteiligt die Projektleitung wie in Stufe 1.
    for antwort in (ganz(c, "Kira", plan_id), anteil(c, "Ida", plan_id, s, "IT"),
                    anteil(c, "Mara", plan_id, s, "Marketing")):
        assert antwort.status_code == 200, antwort.text
    projekt = c("Kira").get(f"/v1/projekte/{pid}").json()
    assert (projekt["stand"], projekt["darf_beteiligen"]) == ("laeuft", True)
    assert c("Ida").get(f"/v1/projekte/{pid}").json()["darf_beteiligen"] is False  # nicht die Projektleitung
    assert beteiligen(c, "Kira", pid, s, "Kundenservice").status_code == 201


def test_verwerfen_und_neuer_plan_fuehren_zum_start(c, s):
    """Von angenommen nach laeuft nur ueber einen Plan, der gilt; auch nach einem verworfenen."""
    pid, erster = angenommen_mit_plan(c, s)
    assert beteiligen(c, "Kira", pid, s).status_code == 409  # kein Umweg von Hand
    assert verwerfen(c, "Kira", erster, "Marketing später.").status_code == 200
    antwort = c("Kira").post(f"/v1/projekte/{pid}/plaene", json={})
    assert antwort.status_code == 202
    zweiter = plaene(c, pid)[0]
    assert (zweiter["stand"], zweiter["id"] != erster) == ("offen", True)
    for antwort in (anteil(c, "Mara", zweiter["id"], s, "Marketing"), ganz(c, "Kira", zweiter["id"]),
                    anteil(c, "Ida", zweiter["id"], s, "IT")):
        assert antwort.status_code == 200, antwort.text
    assert antwort.json()["stand"] == "gilt"
    assert [p["stand"] for p in plaene(c, pid)] == ["gilt", "verworfen"]
    projekt = c("Kira").get(f"/v1/projekte/{pid}").json()
    assert projekt["stand"] == "laeuft" and s.projekt(ORG, pid).stand == "laeuft"
    assert sorted(a["abteilung"]["name"] for a in projekt["anteile"]) == ["IT", "Marketing"]


def test_vorhandener_anteil_verhindert_den_plan(c, s):
    """Nur noch mit Daten von vor Regel R12 erreichbar: ein Anteil, der schon vor dem Start da war."""
    pid, plan_id = angenommen_mit_plan(c, s)
    assert ganz(c, "Kira", plan_id).status_code == 200
    assert anteil(c, "Ida", plan_id, s, "IT").status_code == 200
    # Der oeffentliche Weg sperrt das; hier legt der Test den alten Anteil am Weg vorbei an.
    marketing, kira = kennung(s, "Marketing"), kennung(s, "Kira")
    von_hand(s, pid, lambda kern, b: kern._anteil_anlegen_ohne_schloss(b, pid, marketing, "2027-01", "2027-01",
                                                                       kira, T))
    antwort = anteil(c, "Mara", plan_id, s, "Marketing")
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": PLAN_GRUND_SATZ["anteil_vorhanden"]}
    # Der Satz raet zu keinem Schritt, der wieder hierher fuehrt (verwerfen und neu verlangen).
    assert "verwerfen" not in PLAN_GRUND_SATZ["anteil_vorhanden"]
    assert "nicht gelten" in PLAN_GRUND_SATZ["anteil_vorhanden"]
    assert plaene(c, pid)[0]["stand"] == "offen" and s.projekt(ORG, pid).stand == "angenommen"


def test_jeder_plan_grund_hat_einen_satz():
    assert set(PLAN_GRUND_SATZ) == set(PLAN_GRUENDE)
    assert all(satz.endswith(".") for satz in PLAN_GRUND_SATZ.values())


def test_nicht_offen_ergibt_satz(c, s):
    _, plan_id = angenommen_mit_plan(c, s)
    assert verwerfen(c, "Kira", plan_id).status_code == 200
    for antwort in (ganz(c, "Kira", plan_id), anteil(c, "Ida", plan_id, s, "IT"), verwerfen(c, "Kira", plan_id)):
        assert antwort.status_code == 409 and antwort.json() == {"fehler": PLAN_GRUND_SATZ["verworfen"]}


# --- Verwerfen und neu verlangen --------------------------------------------------------------
def test_verwerfen_und_neu_verlangen(c, s):
    pid, plan_id = angenommen_mit_plan(c, s)
    antwort = c("Kira").post(f"/v1/projekte/{pid}/plaene", json={})
    assert antwort.status_code == 409 and antwort.json() == {"fehler": PLAN_GRUND_SATZ["plan_offen"]}
    for grund in ("", "   ", "\n"):
        antwort = verwerfen(c, "Kira", plan_id, grund)
        assert antwort.status_code == 422 and set(antwort.json()) == {"fehler"}
    assert plaene(c, pid)[0]["stand"] == "offen"
    antwort = verwerfen(c, "Gesa", plan_id, "  Zu grob.  ")
    assert antwort.status_code == 200
    assert (antwort.json()["stand"], antwort.json()["verworfen_grund"]) == ("verworfen", "Zu grob.")
    antwort = c("Kira").post(f"/v1/projekte/{pid}/plaene", json={})
    assert antwort.status_code == 202
    assert antwort.json()["stand"] == "entsteht"  # so, wie er angelegt ist; der Lauf laeuft danach
    liste = plaene(c, pid)
    assert [p["stand"] for p in liste] == ["offen", "verworfen"]


def test_ruempfe_sind_streng(c, s):
    pid, plan_id = angenommen_mit_plan(c, s)
    falsch = [
        (f"/v1/plaene/{plan_id}/anteil", {"abteilung_id": 5}),
        (f"/v1/plaene/{plan_id}/anteil", {"abteilung_id": kennung(s, "IT"), "stand": "gilt"}),
        (f"/v1/plaene/{plan_id}/ganz", {"prozent": 100}),
        (f"/v1/plaene/{plan_id}/verwerfen", {"grund": 5}),
        (f"/v1/plaene/{plan_id}/verwerfen", {}),
        (f"/v1/projekte/{pid}/plaene", {"anteile": []}),
    ]
    for pfad, rumpf in falsch:
        wer = "Ida" if pfad.endswith("anteil") else "Kira"
        antwort = c(wer).post(pfad, json=rumpf)
        assert antwort.status_code == 422, (pfad, rumpf)
        assert set(antwort.json()) == {"fehler"}
    assert plaene(c, pid)[0]["stand"] == "offen"


# --- Rechte -----------------------------------------------------------------------------------
def test_rechte(c, s):
    pid, plan_id = angenommen_mit_plan(c, s)
    vorher = plaene(c, pid)
    verboten = [
        ("Ilja", lambda: anteil(c, "Ilja", plan_id, s, "IT")),     # Mitarbeit der IT
        ("Mara", lambda: anteil(c, "Mara", plan_id, s, "IT")),     # fremde Leitung
        ("Milo", lambda: anteil(c, "Milo", plan_id, s, "Marketing")),  # hat eingereicht, Mitarbeit
        ("Ida", lambda: ganz(c, "Ida", plan_id)),                  # Leitung, aber nicht Projektleitung
        ("Gesa", lambda: ganz(c, "Gesa", plan_id)),
        ("Milo", lambda: ganz(c, "Milo", plan_id)),
        ("Ida", lambda: verwerfen(c, "Ida", plan_id)),
        ("Milo", lambda: verwerfen(c, "Milo", plan_id)),
        ("Ilja", lambda: verwerfen(c, "Ilja", plan_id)),
        ("Gesa", lambda: c("Gesa").post(f"/v1/projekte/{pid}/plaene", json={})),
        ("Milo", lambda: c("Milo").post(f"/v1/projekte/{pid}/plaene", json={})),
    ]
    for wer, aufruf in verboten:
        antwort = aufruf()
        assert antwort.status_code == 403, (wer, antwort.status_code)
        assert set(antwort.json()) == {"fehler"}
    # 403 vor dem Rumpf des Speichers: auch ein leerer Grund ergibt 403, nicht 422.
    assert verwerfen(c, "Milo", plan_id, "").status_code == 403
    # Fremde Organisation: der Plan und das Projekt sind unbekannt.
    for antwort in (c("Olga").get(f"/v1/projekte/{pid}/plaene"), anteil(c, "Olga", plan_id, s, "IT"),
                    ganz(c, "Olga", plan_id), verwerfen(c, "Olga", plan_id),
                    c("Olga").post(f"/v1/projekte/{pid}/plaene", json={})):
        assert antwort.status_code == 404 and set(antwort.json()) == {"fehler"}
    for antwort in (ganz(c, "Kira", "unbekannt"), anteil(c, "Ida", "unbekannt", s, "IT"),
                    anteil(c, "Ida", plan_id, s, "Kundenservice"),  # keine Stelle im Plan
                    c("Kira").get("/v1/projekte/unbekannt/plaene")):
        assert antwort.status_code == 404
    assert plaene(c, pid) == vorher
    assert c("Milo").get(f"/v1/projekte/{pid}/plaene").status_code == 200  # sehen darf jedes Mitglied


def test_plan_eines_verborgenen_projekts_ist_unbekannt(c, s):
    pid, plan_id = angenommen_mit_plan(c, s)
    # In dieser Stufe fuehrt kein Weg dorthin; hier von Hand.
    von_hand(s, pid, lambda _, b: b.projekte.__setitem__(pid, replace(b.projekte[pid], stand="zurueckgestellt")))
    assert c("Kemal").get(f"/v1/projekte/{pid}/plaene").status_code == 404
    assert ganz(c, "Kemal", plan_id).status_code == 404
    assert c("Kira").get(f"/v1/projekte/{pid}/plaene").status_code == 200  # Leitung sieht es


def test_darf_felder_je_person(c, s):
    pid, _ = angenommen_mit_plan(c, s)
    def felder(wer):
        p = plaene(c, pid, wer)[0]
        return p["darf_ganz"], p["darf_verwerfen"], [a["darf_bestaetigen"] for a in p.get("anteile", [])]
    assert felder("Kira") == (True, True, [False, False])
    assert felder("Ida") == (False, False, [True, False])
    assert felder("Mara") == (False, False, [False, True])
    assert felder("Gesa") == (False, True, [False, False])
    assert felder("Milo") == (False, False, [])  # nicht beteiligt: den Vorschlag selbst sieht er nicht


# --- Der Lauf im Hintergrund ------------------------------------------------------------------
def test_planer_scheitert(bauen, s):
    stub = StubPlaner(fehler=PrueferFehler("nicht_erreichbar"))
    c = bauen(planer=stub)
    pid = eingereicht(s)
    annehmen(c, s, pid)
    p = plaene(c, pid)[0]
    assert (p["stand"], p["verworfen_grund"], p["darf_ganz"], p["darf_verwerfen"]) == (
        "gescheitert", "nicht_erreichbar", False, False)
    # Der Grund steht als fester Satz am Vorschlag, derselbe wie in den Hinweisen.
    assert p["grund_satz"] == PLAN_FEHL_SATZ["nicht_erreichbar"]
    assert s.projekt(ORG, pid).stand == "angenommen"
    hinweis = {"projekt": {"id": pid, "name": "Rücksendung im Kundenportal"}, "was": "Plan",
               "grund_satz": PLAN_FEHL_SATZ["nicht_erreichbar"], "am": T.isoformat()}
    for wer in ("Kira", "Ida", "Gesa"):  # Projektleitung fuehrt, Leitung und Geschaeftsfuehrung entscheiden
        assert hinweise(c, wer)["gescheitert"] == [hinweis], wer
    for wer in ("Milo", "Ilja"):  # wer eingereicht hat und Mitarbeit: weder entscheiden noch fuehren
        assert hinweise(c, wer)["gescheitert"] == [], wer
    # Die Projektleitung verlangt einen neuen; diesmal klappt es.
    stub.fehler = None
    assert c("Kira").post(f"/v1/projekte/{pid}/plaene", json={}).status_code == 202
    assert [x["stand"] for x in plaene(c, pid)] == ["offen", "gescheitert"]
    assert hinweise(c, "Kira")["gescheitert"] == []  # ein neuerer Lauf verdeckt das Scheitern
    assert s.lauf_stand(ORG, "fuehren", T) == 2  # ein Planer ausser der Vorfuehrung bucht je Lauf


@pytest.mark.parametrize("fehler, grund", [
    (PrueferFehler("nicht_erreichbar"), "nicht_erreichbar"),
    (PrueferFehler("budget"), "budget"),
    (PrueferFehler(GEHEIM), "antwort_unbrauchbar"),
    (AboFehler("nicht_erreichbar"), "nicht_erreichbar"),
    (AboFehler("budget"), "budget"),
    (AboFehler("antwort_unbrauchbar"), "antwort_unbrauchbar"),
    (PlanUngueltig(GEHEIM), "antwort_unbrauchbar"),
    (RecursionError(GEHEIM), "antwort_unbrauchbar"),
    (ValueError(GEHEIM), "antwort_unbrauchbar"),
    (KeyError(GEHEIM), "antwort_unbrauchbar"),
])
def test_fehler_des_planers_ergeben_grundwort(bauen, s, fehler, grund, caplog):
    c = bauen(planer=StubPlaner(fehler=fehler))
    pid = eingereicht(s)
    with caplog.at_level(logging.DEBUG, logger="portfolio"):
        annehmen(c, s, pid)
    p = plaene(c, pid)[0]
    assert (p["stand"], p["verworfen_grund"]) == ("gescheitert", grund)
    assert GEHEIM not in caplog.text
    assert caplog.records, "der gescheiterte Lauf steht im Protokoll"
    assert hinweise(c, "Kira")["gescheitert"][0]["grund_satz"] == p["grund_satz"] == PLAN_FEHL_SATZ[grund]


def test_fremdes_grundwort_ergibt_den_allgemeinen_satz(c, s):
    pid, plan_id = angenommen_mit_plan(c, s)
    # Ein Grundwort, das kein Satz kennt (etwa aus einer aelteren Fassung); hier von Hand.
    von_hand(s, pid, lambda _, b: b.plaene.__setitem__(
        plan_id, replace(b.plaene[plan_id], stand="gescheitert", verworfen_grund=GEHEIM)))
    p = plaene(c, pid)[0]
    assert p["grund_satz"] == "Der Vorschlag ist gescheitert."
    assert hinweise(c, "Kira")["gescheitert"][0]["grund_satz"] == p["grund_satz"]


def test_nur_ein_gescheiterter_vorschlag_hat_einen_grund_satz(c, s):
    pid, plan_id = angenommen_mit_plan(c, s)
    assert verwerfen(c, "Kira", plan_id, "Zu grob.").status_code == 200
    p = plaene(c, pid)[0]
    assert (p["stand"], p["verworfen_grund"], p["grund_satz"]) == ("verworfen", "Zu grob.", "")


@pytest.mark.parametrize("antwort", [
    {"begruendung": GEHEIM, "anteile": [{"abteilung": "Einkauf", "start_monat": "2027-01", "end_monat": "2027-01",
                                         "pakete": [{"titel": GEHEIM, "aufwand_pt": 3, "fuer_space": False}]}]},
    {"begruendung": GEHEIM, "anteile": []},
    {"begruendung": GEHEIM, "anteile": [{"abteilung": "IT", "start_monat": "2027-01", "end_monat": "2027-01",
                                         "pakete": [{"titel": GEHEIM, "aufwand_pt": True, "fuer_space": False}]}]},
    [GEHEIM],
    None,
])
def test_unbrauchbarer_vorschlag(bauen, s, antwort, caplog):
    stub = StubPlaner(antwort=antwort)
    if antwort is None:
        stub.vorschlagen = lambda unterlage: None
    c = bauen(planer=stub)
    pid = eingereicht(s)
    with caplog.at_level(logging.DEBUG, logger="portfolio"):
        annehmen(c, s, pid)
    p = plaene(c, pid)[0]
    assert (p["stand"], p["verworfen_grund"], p["anteile"], p["begruendung"]) == (
        "gescheitert", "antwort_unbrauchbar", [], "")
    assert GEHEIM not in caplog.text and GEHEIM not in c("Kira").get(f"/v1/projekte/{pid}").text


def test_neuen_vorschlag_verlangen_darf_nur_die_projektleitung_beim_juengsten_gescheiterten(bauen, s):
    c = bauen(planer=StubPlaner(fehler=AboFehler("nicht_erreichbar")))
    pid = eingereicht(s)
    annehmen(c, s, pid)
    assert plaene(c, pid, "Kira")[0]["darf_verlangen"] is True  # Kira ist die Projektleitung
    for wer in ("Ida", "Milo"):
        assert plaene(c, pid, wer)[0]["darf_verlangen"] is False
    antwort = c("Kira").post(f"/v1/projekte/{pid}/plaene", json={})
    assert antwort.status_code == 202 and antwort.json()["darf_verlangen"] is False  # entsteht gerade
    liste = plaene(c, pid)
    assert [(p["stand"], p["darf_verlangen"]) for p in liste] == [("gescheitert", True), ("gescheitert", False)]


def test_neuen_vorschlag_verlangen_nach_verwerfen(c, s):
    pid, plan_id = angenommen_mit_plan(c, s)
    assert verwerfen(c, "Kira", plan_id).status_code == 200
    assert plaene(c, pid, "Kira")[0]["darf_verlangen"] is True
    assert plaene(c, pid, "Ida")[0]["darf_verlangen"] is False  # die Geschaeftsfuehrung, nicht die Projektleitung
    assert c("Kira").post(f"/v1/projekte/{pid}/plaene", json={}).status_code == 202
    assert [(p["stand"], p["darf_verlangen"]) for p in plaene(c, pid)] == [("offen", False), ("verworfen", False)]


def test_liegen_gebliebener_vorschlag_gilt_als_gescheitert(bauen, s, uhr):
    schlange = Schlange()
    c = bauen(starten=schlange)
    pid = eingereicht(s)
    annehmen(c, s, pid)
    uhr.jetzt = T + PLAN_FRIST - timedelta(seconds=1)
    p = plaene(c, pid)[0]
    assert (p["stand"], p["verworfen_grund"], p["darf_verlangen"]) == ("entsteht", "", False)
    assert c("Kira").post(f"/v1/projekte/{pid}/plaene", json={}).status_code == 409

    assert p["grund_satz"] == ""

    uhr.jetzt = T + PLAN_FRIST
    p = plaene(c, pid)[0]
    assert (p["stand"], p["verworfen_grund"], p["darf_verlangen"]) == ("gescheitert", "nicht_erreichbar", True)
    assert p["grund_satz"] == PLAN_FEHL_SATZ["nicht_erreichbar"]
    assert plaene(c, pid, "Ida")[0]["darf_verlangen"] is False
    assert s.plaene(ORG, pid)[0].stand == "entsteht"  # gespeichert bleibt er, bis ein neuer verlangt wird
    assert hinweise(c, "Kira")["gescheitert"][0]["grund_satz"] == PLAN_FEHL_SATZ["nicht_erreichbar"]
    antwort = c("Kira").post(f"/v1/projekte/{pid}/plaene", json={})
    assert antwort.status_code == 202, antwort.text
    assert [p["stand"] for p in plaene(c, pid)] == ["entsteht", "gescheitert"]


def test_liegen_gebliebener_vorschlag_laesst_sich_verwerfen(bauen, s, uhr):
    """Sobald ein haengender Vorschlag als gescheitert gilt, bietet die Antwort Verwerfen an, und es geht."""
    c = bauen(starten=Schlange())
    pid = eingereicht(s)
    annehmen(c, s, pid)
    plan_id = plaene(c, pid)[0]["id"]
    uhr.jetzt = T + PLAN_FRIST - timedelta(seconds=1)
    assert [plaene(c, pid, wer)[0]["darf_verwerfen"] for wer in ("Kira", "Gesa", "Milo")] == [False, False, False]
    assert verwerfen(c, "Kira", plan_id).status_code == 409

    uhr.jetzt = T + PLAN_FRIST
    # Wer einen offenen Vorschlag verwerfen darf (Projektleitung, Geschaeftsfuehrung), darf es jetzt auch hier.
    assert [plaene(c, pid, wer)[0]["darf_verwerfen"] for wer in ("Kira", "Gesa", "Milo")] == [True, True, False]
    assert verwerfen(c, "Milo", plan_id).status_code == 403
    antwort = verwerfen(c, "Kira", plan_id, "Hängt.")
    assert antwort.status_code == 200, antwort.text
    p = antwort.json()
    assert (p["stand"], p["verworfen_grund"], p["darf_verwerfen"], p["grund_satz"]) == ("verworfen", "Hängt.", False, "")
    assert [e.art for e in s.verlauf(ORG, pid)[:2]] == ["plan_verworfen", "plan_gescheitert"]


def test_budget_erschoepft(bauen, s):
    for _ in range(GRENZE["fuehren"]):
        s.lauf_buchen(ORG, "fuehren", T)
    stub = StubPlaner()
    c = bauen(planer=stub)
    pid = eingereicht(s)
    annehmen(c, s, pid)
    assert (plaene(c, pid)[0]["stand"], plaene(c, pid)[0]["verworfen_grund"]) == ("gescheitert", "budget")
    assert stub.unterlagen == []  # nicht gefragt
    assert s.lauf_stand(ORG, "fuehren", T) == GRENZE["fuehren"]


def test_vorfuehrung_bucht_nichts(bauen, s):
    for _ in range(GRENZE["fuehren"]):
        s.lauf_buchen(ORG, "fuehren", T)
    c = bauen(planer=StubPlaner(kennung="vorfuehrung"))
    pid = eingereicht(s)
    annehmen(c, s, pid)
    assert plaene(c, pid)[0]["stand"] == "offen"


def test_unterlage_nur_dieses_projekt_ohne_personen(bauen, s):
    stub = StubPlaner()
    c = bauen(planer=stub)
    andere = eingereicht(s, replace(milos_angaben(s), name="Anderes Vorhaben"))
    pid = eingereicht(s)
    annehmen(c, s, pid)
    (unterlage,) = stub.unterlagen
    assert unterlage.name == "Rücksendung im Kundenportal" and unterlage.heute == T.date()
    assert unterlage.aufwaende == (("IT", 30, "2027-01", "2027-03"), ("Marketing", 20, "2027-02", "2027-04"))
    assert set(unterlage.abteilungen) == {"IT", "Kundenservice", "Marketing"}
    text = repr(unterlage)
    for m in s.mitglieder(ORG):
        assert m.name not in text and m.id not in text
    assert pid not in text and andere not in text and "Anderes Vorhaben" not in text


def test_mehrdeutiger_name_ordnet_nichts_zu(bauen, s):
    s.abteilung_einspielen(ORG, " it ")  # zweimal "IT" ohne Rand und Gross/Klein
    c = bauen(planer=StubPlaner())
    pid = eingereicht(s)
    annehmen(c, s, pid)
    assert (plaene(c, pid)[0]["stand"], plaene(c, pid)[0]["verworfen_grund"]) == (
        "gescheitert", "antwort_unbrauchbar")


def test_abgeloester_lauf_wird_still_verworfen(bauen, s, uhr, caplog):
    schlange = Schlange()
    stub = StubPlaner()
    c = bauen(planer=stub, starten=schlange)
    pid = eingereicht(s)
    annehmen(c, s, pid)
    (erster,) = schlange.laeufe
    assert plaene(c, pid)[0]["stand"] == "entsteht"
    # Der Lauf bleibt liegen; nach der Frist verlangt die Projektleitung einen neuen.
    uhr.jetzt = T + PLAN_FRIST
    assert c("Kira").post(f"/v1/projekte/{pid}/plaene", json={}).status_code == 202
    zweiter = schlange.laeufe[1]
    zweiter()
    nachher = plaene(c, pid)
    assert [x["stand"] for x in nachher] == ["offen", "gescheitert"]
    verlauf = s.verlauf(ORG, pid)
    with caplog.at_level(logging.DEBUG, logger="portfolio"):
        erster()  # spaet: wird verworfen, ohne Fehler, ohne Frage an den Planer und ohne Lauf
    assert plaene(c, pid) == nachher and s.verlauf(ORG, pid) == verlauf
    assert len(caplog.records) == 1
    assert len(stub.unterlagen) == 1 and s.lauf_stand(ORG, "fuehren", uhr.jetzt) == 1


def test_veraltet_beim_speichern_wird_still_verworfen(bauen, s, uhr, caplog):
    """Waehrend der Planer arbeitet, wird der Vorschlag abgeloest: `plan_fuellen` wirft `Veraltet`."""
    schlange = Schlange()
    stub = StubPlaner()
    c = bauen(planer=stub, starten=schlange)
    pid = eingereicht(s)
    annehmen(c, s, pid)
    (lauf,) = schlange.laeufe
    alt = s.plaene(ORG, pid)[0]

    def abloesen(unterlage):
        stub.unterlagen.append(unterlage)
        s.plan_anlegen(ORG, pid, T + PLAN_FRIST)  # setzt den haengenden Vorschlag auf gescheitert
        return BeispielPlaner().vorschlagen(unterlage)
    stub.vorschlagen = abloesen
    with caplog.at_level(logging.DEBUG, logger="portfolio"):
        lauf()
    assert s.plan(ORG, alt.id).stand == "gescheitert" and s.plan(ORG, alt.id).anteile == ()
    assert len(caplog.records) == 1 and "Umsetzung" not in caplog.text


# --- Hinweise ---------------------------------------------------------------------------------
def test_hinweise(c, s):
    pid, plan_id = angenommen_mit_plan(c, s)
    h = hinweise(c, "Ida")
    assert set(h) == {"plaene", "gescheitert"}
    assert [p["id"] for p in h["plaene"]] == [plan_id]
    eintrag = h["plaene"][0]
    assert eintrag["projekt"] == {"id": pid, "name": "Rücksendung im Kundenportal"}
    assert {k: v for k, v in eintrag.items() if k != "projekt"} == plaene(c, pid, "Ida")[0]
    assert [p["id"] for p in hinweise(c, "Mara")["plaene"]] == [plan_id]
    assert [p["id"] for p in hinweise(c, "Kira")["plaene"]] == [plan_id]  # das Ganze
    for wer in ("Ilja", "Milo", "Kemal", "Gesa", "Olga"):
        assert hinweise(c, wer) == {"plaene": [], "gescheitert": []}, wer

    assert anteil(c, "Ida", plan_id, s, "IT").status_code == 200
    assert hinweise(c, "Ida")["plaene"] == []  # nichts mehr zu bestaetigen
    assert [p["id"] for p in hinweise(c, "Mara")["plaene"]] == [plan_id]

    # Ein gescheiterter Pruefauftrag erscheint mit Satz bei denen, die entscheiden duerfen.
    _, vid = vorhaben_mit(s, replace(milos_angaben(s), name="Messe"))
    auftrag = s.pruefauftrag_anlegen(ORG, vid, "eingang", None, T)
    s.pruefauftrag_scheitern(ORG, auftrag.id, "nicht_erreichbar", T + timedelta(minutes=2))
    bewertung = {"projekt": {"id": vid, "name": "Messe"}, "was": "Bewertung",
                 "grund_satz": PRUEF_GRUND_SATZ["nicht_erreichbar"], "am": (T + timedelta(minutes=2)).isoformat()}
    assert hinweise(c, "Ida")["gescheitert"] == [bewertung]
    assert hinweise(c, "Gesa")["gescheitert"] == [bewertung]
    for wer in ("Milo", "Kemal", "Olga"):  # eingereicht (darf nicht entscheiden), sieht es nicht, fremd
        assert hinweise(c, wer)["gescheitert"] == [], wer


def test_hinweise_saetze_fuer_jeden_grund():
    assert set(PRUEF_GRUND_SATZ) == {*PRUEFER_GRUENDE, "abgelaufen"}
    assert set(PLAN_FEHL_SATZ) == set(PRUEFER_GRUENDE)
    assert HINWEIS_TAGE == 30


def test_hinweise_gescheitert_neueste_zuerst_und_hoechstens_30_tage(c, s, uhr):
    _, alt = vorhaben_mit(s, replace(milos_angaben(s), name="Alt"))
    auftrag = s.pruefauftrag_anlegen(ORG, alt, "eingang", None, T)
    s.pruefauftrag_scheitern(ORG, auftrag.id, "budget", T)
    _, neu = vorhaben_mit(s, replace(milos_angaben(s), name="Neu"))
    auftrag = s.pruefauftrag_anlegen(ORG, neu, "eingang", None, T)
    s.pruefauftrag_scheitern(ORG, auftrag.id, GEHEIM, T + timedelta(days=1))  # fremdes Grundwort
    uhr.jetzt = T + timedelta(days=HINWEIS_TAGE)
    h = hinweise(c, "Ida")["gescheitert"]
    assert [x["projekt"]["name"] for x in h] == ["Neu", "Alt"]
    assert h[0]["grund_satz"] and GEHEIM not in h[0]["grund_satz"]
    uhr.jetzt = T + timedelta(days=HINWEIS_TAGE, seconds=1)
    assert [x["projekt"]["name"] for x in hinweise(c, "Ida")["gescheitert"]] == ["Neu"]
    # Ein neuerer Auftrag (hier noch offen) verdeckt das Scheitern.
    s.pruefauftrag_anlegen(ORG, neu, "eingang", None, uhr.jetzt)
    assert hinweise(c, "Ida")["gescheitert"] == []


def test_haengende_laeufe_gelten_als_gescheitert(bauen, s, uhr):
    c = bauen(planer=StubPlaner(), starten=Schlange())
    pid = eingereicht(s)
    annehmen(c, s, pid)  # der Plan entsteht und bleibt liegen
    _, vid = vorhaben_mit(s, replace(milos_angaben(s), name="Messe"))
    s.pruefauftrag_anlegen(ORG, vid, "eingang", None, T)  # bleibt offen
    assert hinweise(c, "Ida")["gescheitert"] == []
    uhr.jetzt = T + max(PLAN_FRIST, PRUEF_FRIST)
    h = {x["was"]: x for x in hinweise(c, "Ida")["gescheitert"]}
    assert h["Plan"]["grund_satz"] == PLAN_FEHL_SATZ["nicht_erreichbar"]
    assert h["Plan"]["am"] == (T + PLAN_FRIST).isoformat()
    assert h["Bewertung"]["grund_satz"] == PRUEF_GRUND_SATZ["abgelaufen"]
    assert h["Bewertung"]["am"] == (T + PRUEF_FRIST).isoformat()


def test_hinweise_ohne_anmeldung(bauen):
    c = bauen()
    assert c("Niemand").get("/v1/hinweise").status_code == 401
