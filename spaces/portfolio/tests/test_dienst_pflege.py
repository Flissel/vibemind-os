"""Tests fuer Angaben nach der Annahme und eine neue Projektleitung: Speicher und Dienst.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Jeder Test bekommt eine frische
Firma aus hilfen.py; `c(name)` ist ein Client, der als diese Person angemeldet ist. Name, Termin und
Auftraggeber pflegt die Projektleitung, ab `angenommen`; eine neue Projektleitung benennt die
Geschaeftsfuehrung, mit Begruendung. Beides steht im Verlauf.
"""
from __future__ import annotations

import warnings
from datetime import date, datetime, timezone

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio import rechte
from spaces.portfolio.dienst import (
    LEITUNG_ERST_AB_ANGENOMMEN,
    NICHT_ERLAUBT,
    PFLEGE_ERST_AB_ANGENOMMEN,
    Angemeldet,
    NichtAngemeldet,
    app_bauen,
)
from spaces.portfolio.plan import BeispielPlaner
from spaces.portfolio.speicher import PFLEGE_GRUENDE, Gesperrt, NichtGefunden, Ungueltig
from spaces.portfolio.tests.hilfen import (
    NUR_GEDAECHTNIS,
    ORG,
    T,
    bewertet,
    firma,
    kennung,
    speicher_fixture,
    vorhaben,
)
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

KOPF = "X-Person"
VERWEIS = "Abrechnung, Vertrag Nr. 2026-0042"
GRUND = "Kemal wechselt in ein anderes Projekt."
TERMIN = date(2027, 3, 31)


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
def c(s):
    app = app_bauen(s, _wer(s), uhr=lambda: T, planer=BeispielPlaner())
    clients: dict[str, TestClient] = {}

    def client(name: str) -> TestClient:
        if name not in clients:
            clients[name] = TestClient(app, headers={KOPF: name})
        return clients[name]
    return client


def laufend(s, name="Handbuch", leitung="Kemal", stand="laeuft"):
    """Ein externes Projekt mit Anteil der IT, Termin `TERMIN`; Projektleitung Kemal (mitarbeit). Gibt die Kennung."""
    p = s.projekt_anlegen(ORG, name, "extern", "Beispielkunde", kennung(s, leitung), kennung(s, leitung), T,
                          stand=stand, termin=TERMIN)
    if stand == "laeuft":
        s.anteil_anlegen(ORG, p.id, kennung(s, "IT"), "2027-01", "2027-03", kennung(s, leitung), T)
    return p.id


def eintraege(s, pid, *arten):
    """(art, alt, neu, urheber) der Verlaufseintraege dieser Arten, neuester zuerst."""
    return [(e.art, e.alt, e.neu, e.urheber_id) for e in s.verlauf(ORG, pid) if e.art in arten]


def pflegen(c, wer, pid, **rumpf):
    return c(wer).post(f"/v1/projekte/{pid}/angaben", json=rumpf)


def benennen(c, wer, pid, mitglied_id, begruendung=GRUND):
    return c(wer).post(f"/v1/projekte/{pid}/projektleitung", json={"mitglied_id": mitglied_id,
                                                                    "begruendung": begruendung})


# --- Speicher: Angaben pflegen ----------------------------------------------------------------
def test_angaben_pflegen_verlauf_je_feld(s):
    pid = laufend(s)
    kemal = kennung(s, "Kemal")
    neu = s.angaben_pflegen(ORG, pid, "  Handbuch 2  ", date(2027, 5, 31), " Partnerfirma ", kemal, T)
    assert (neu.name, neu.termin, neu.auftraggeber) == ("Handbuch 2", date(2027, 5, 31), "Partnerfirma")
    assert s.projekt(ORG, pid) == neu
    assert eintraege(s, pid, "name", "termin", "auftraggeber") == [
        ("auftraggeber", "Beispielkunde", "Partnerfirma", kemal),
        ("termin", "2027-03-31", "2027-05-31", kemal),
        ("name", "Handbuch", "Handbuch 2", kemal),
    ]
    # Nur ein Feld: ein Eintrag. "leer" leert den Termin, None laesst ein Feld, wie es ist.
    s.angaben_pflegen(ORG, pid, None, "leer", None, kemal, T)
    assert s.projekt(ORG, pid).termin is None
    assert eintraege(s, pid, "name", "termin", "auftraggeber")[0] == ("termin", "2027-05-31", "", kemal)
    assert len(eintraege(s, pid, "name", "termin", "auftraggeber")) == 4
    s.angaben_pflegen(ORG, pid, None, TERMIN, None, kemal, T)
    assert eintraege(s, pid, "termin")[0] == ("termin", "", "2027-03-31", kemal)
    assert (s.projekt(ORG, pid).name, s.projekt(ORG, pid).auftraggeber) == ("Handbuch 2", "Partnerfirma")


def test_angaben_ohne_aenderung_ungueltig(s):
    pid = laufend(s)
    kemal = kennung(s, "Kemal")
    vorher = s.verlauf(ORG, pid)
    for name, termin, auftraggeber in ((None, None, None), ("Handbuch", TERMIN, "Beispielkunde"),
                                       (" Handbuch ", None, None)):
        with pytest.raises(Ungueltig):
            s.angaben_pflegen(ORG, pid, name, termin, auftraggeber, kemal, T)
    s.angaben_pflegen(ORG, pid, None, "leer", None, kemal, T)
    with pytest.raises(Ungueltig):  # ist schon leer
        s.angaben_pflegen(ORG, pid, None, "leer", None, kemal, T)
    assert len(s.verlauf(ORG, pid)) == len(vorher) + 1


def test_angaben_grenzen_wie_beim_einreichen(s):
    pid = laufend(s)
    kemal = kennung(s, "Kemal")
    vorher = (s.projekt(ORG, pid), len(s.verlauf(ORG, pid)))
    falsch = [("", None, None), ("   ", None, None), ("x" * 121, None, None), (5, None, None),
              (None, None, ""), (None, None, "  "), (None, None, "x" * 201), (None, None, 7),
              (None, datetime(2027, 1, 1, tzinfo=timezone.utc), None), (None, "2027-01-01", None),
              (None, "LEER", None)]
    for name, termin, auftraggeber in falsch:
        with pytest.raises(Ungueltig):
            s.angaben_pflegen(ORG, pid, name, termin, auftraggeber, kemal, T)
    assert (s.projekt(ORG, pid), len(s.verlauf(ORG, pid))) == vorher
    # Die Grenzen selbst gehen durch.
    s.angaben_pflegen(ORG, pid, "x" * 120, None, "y" * 200, kemal, T)
    assert (len(s.projekt(ORG, pid).name), len(s.projekt(ORG, pid).auftraggeber)) == (120, 200)


def test_pflege_erst_ab_angenommen(s):
    _, vid = vorhaben(s)  # Milos Vorhaben, in_pruefung
    gesa, kira = kennung(s, "Gesa"), kennung(s, "Kira")
    with pytest.raises(Gesperrt) as fehler:
        s.angaben_pflegen(ORG, vid, "Neu", None, None, kennung(s, "Milo"), T)
    assert fehler.value.grund == "nicht_angenommen"
    with pytest.raises(Gesperrt) as fehler:
        s.projektleitung_benennen(ORG, vid, kira, GRUND, gesa, T)
    assert fehler.value.grund == "nicht_angenommen"
    assert s.projekt(ORG, vid).projektleitung_id is None
    for stand in ("angenommen", "abgeschlossen", "ruht"):  # ab angenommen in jedem Stand
        pid = laufend(s, name=stand, stand=stand)
        s.angaben_pflegen(ORG, pid, f"{stand} neu", None, None, kennung(s, "Kemal"), T)
        s.projektleitung_benennen(ORG, pid, kira, GRUND, gesa, T)


def test_pflege_unbekannt_oder_fremd(s):
    pid = laufend(s)
    kemal, gesa = kennung(s, "Kemal"), kennung(s, "Gesa")
    fremd = s.mitglied_anlegen("andere", "Olga", s.abteilung_einspielen("andere", "IT").id, "mitarbeit")
    for aufruf in (lambda: s.angaben_pflegen(ORG, "unbekannt", "Neu", None, None, kemal, T),
                   lambda: s.angaben_pflegen("andere", pid, "Neu", None, None, kemal, T),
                   lambda: s.angaben_pflegen(ORG, pid, "Neu", None, None, "unbekannt", T),
                   lambda: s.projektleitung_benennen(ORG, "unbekannt", kemal, GRUND, gesa, T),
                   lambda: s.projektleitung_benennen(ORG, pid, "unbekannt", GRUND, gesa, T),
                   lambda: s.projektleitung_benennen(ORG, pid, fremd.id, GRUND, gesa, T),
                   lambda: s.projektleitung_benennen(ORG, pid, kennung(s, "Ida"), GRUND, "unbekannt", T)):
        with pytest.raises(NichtGefunden):
            aufruf()
    assert s.projekt(ORG, pid).name == "Handbuch" and s.projekt(ORG, pid).projektleitung_id == kemal


# --- Speicher: Projektleitung neu benennen ----------------------------------------------------
def test_projektleitung_benennen_mit_begruendung(s):
    pid = laufend(s)
    gesa, ida = kennung(s, "Gesa"), kennung(s, "Ida")
    neu = s.projektleitung_benennen(ORG, pid, ida, f"  {GRUND}  ", gesa, T)
    assert neu.projektleitung_id == ida == s.projekt(ORG, pid).projektleitung_id
    assert eintraege(s, pid, "projektleitung") == [("projektleitung", "Kemal", f"Ida: {GRUND}", gesa)]
    vorher = len(s.verlauf(ORG, pid))
    for mitglied, text in ((kennung(s, "Kira"), ""), (kennung(s, "Kira"), "   "), (kennung(s, "Kira"), "x" * 1001),
                           (kennung(s, "Kira"), None), (ida, GRUND)):  # ohne Begruendung, zu lang, dieselbe Person
        with pytest.raises(Ungueltig):
            s.projektleitung_benennen(ORG, pid, mitglied, text, gesa, T)
    assert len(s.verlauf(ORG, pid)) == vorher and s.projekt(ORG, pid).projektleitung_id == ida
    s.projektleitung_benennen(ORG, pid, kennung(s, "Kira"), "x" * 1000, gesa, T)


def test_alte_projektleitung_nach_dem_wechsel_gesperrt(s):
    """Der Dienst prueft das Recht vorher. Benennt die Geschaeftsfuehrung inzwischen eine neue Projektleitung,
    sperrt der Speicher unter seinem Schloss, was die alte noch schickt; fuer die neue geht es."""
    pid = laufend(s)
    kemal, kira, gesa = kennung(s, "Kemal"), kennung(s, "Kira"), kennung(s, "Gesa")
    s.projektleitung_benennen(ORG, pid, kira, GRUND, gesa, T)
    vorher = (s.projekt(ORG, pid), s.verlauf(ORG, pid))
    for aufruf in (lambda: s.angaben_pflegen(ORG, pid, "Neu", None, None, kemal, T),
                   lambda: s.vertrag_setzen(ORG, pid, "unterschrieben", VERWEIS, kemal, T),
                   lambda: s.angaben_pflegen(ORG, pid, "Neu", None, None, gesa, T)):  # auch nicht die GF
        with pytest.raises(Gesperrt) as fehler:
            aufruf()
        assert fehler.value.grund == "nicht_projektleitung" and fehler.value.grund in PFLEGE_GRUENDE
    assert (s.projekt(ORG, pid), s.verlauf(ORG, pid)) == vorher
    assert s.angaben_pflegen(ORG, pid, "Neu", None, None, kira, T).name == "Neu"
    assert s.vertrag_setzen(ORG, pid, "unterschrieben", VERWEIS, kira, T).vertragsstand == "unterschrieben"


def test_recht_beim_pruefen_aber_nicht_mehr_im_speicher_403(c, s, monkeypatch):
    """Was zwischen der Pruefung im Dienst und dem Speicher die Projektleitung verliert, wird 403, nicht 409."""
    pid = laufend(s)
    assert benennen(c, "Gesa", pid, kennung(s, "Kira")).status_code == 200
    # Als haette der Dienst noch vor dem Wechsel geprueft:
    monkeypatch.setattr(rechte, "darf_angaben_pflegen", lambda *_: True)
    monkeypatch.setattr(rechte, "darf_vertrag_setzen", lambda *_: True)
    for antwort in (pflegen(c, "Kemal", pid, name="Neu"),
                    c("Kemal").post(f"/v1/projekte/{pid}/vertrag", json={"stand": "unterschrieben",
                                                                        "verweis": VERWEIS})):
        assert antwort.status_code == 403 and antwort.json() == {"fehler": NICHT_ERLAUBT}
    assert s.projekt(ORG, pid).name == "Handbuch"


def test_rechte():
    from spaces.portfolio.modell import Mitglied, Projekt
    leitung = Mitglied("pl", "Kemal", "ks", "mitarbeit")
    p = Projekt("p", "Handbuch", "laeuft", "extern", "Beispielkunde", "pl", "pl", T)
    andere = [Mitglied("l", "Ida", "it", "leitung"), Mitglied("m", "Ilja", "it", "mitarbeit"),
              Mitglied("g", "Gesa", "it", "geschaeftsfuehrung")]
    assert rechte.darf_angaben_pflegen(leitung, p)
    assert not any(rechte.darf_angaben_pflegen(m, p) for m in andere)
    assert rechte.darf_projektleitung_benennen(andere[2])
    assert not any(rechte.darf_projektleitung_benennen(m) for m in (leitung, *andere[:2]))


# --- Dienst: Angaben pflegen ------------------------------------------------------------------
def test_angaben_ueber_den_weg(c, s):
    pid = laufend(s)
    s.vertrag_setzen(ORG, pid, "beauftragt", VERWEIS, kennung(s, "Kemal"), T)
    antwort = pflegen(c, "Kemal", pid, name="Handbuch 2", termin="2027-05-31", auftraggeber="Partnerfirma")
    assert antwort.status_code == 200, antwort.text
    p = antwort.json()
    assert (p["id"], p["name"], p["termin"], p["auftraggeber"]) == (pid, "Handbuch 2", "2027-05-31", "Partnerfirma")
    assert (p["darf_pflegen"], p["darf_projektleitung"]) == (True, False)
    assert [(e["art"], e["alt"], e["neu"], e["urheber"]) for e in p["verlauf"][:3]] == [
        ("auftraggeber", "Beispielkunde", "Partnerfirma", "Kemal"), ("termin", "2027-03-31", "2027-05-31", "Kemal"),
        ("name", "Handbuch", "Handbuch 2", "Kemal")]
    # Dieselbe Projektsicht wie GET: der Verweis geht hinaus, also steht der Zugriff mit diesem Weg im Protokoll.
    assert p["vertrag_verweis"] == VERWEIS
    assert [(z.mitglied_id, z.weg) for z in s.zugriffe(ORG)] == [(kennung(s, "Kemal"), f"/v1/projekte/{pid}/angaben")]
    leer = pflegen(c, "Kemal", pid, termin="leer")
    assert leer.status_code == 200 and leer.json()["termin"] is None
    assert pflegen(c, "Kemal", pid, termin=None, name="Handbuch 3").json()["termin"] is None  # null: unveraendert


def test_angaben_reihenfolge_404_403_speicher(c, s):
    pid = laufend(s)
    assert pflegen(c, "Kemal", "unbekannt", name="Neu").status_code == 404
    for wer in ("Ida", "Ilja", "Gesa", "Kira"):  # Leitung beteiligt, Mitarbeit, Geschaeftsfuehrung, andere Leitung
        antwort = pflegen(c, wer, pid, name="")  # das Recht vor dem falschen Wert
        assert antwort.status_code == 403, wer
        assert set(antwort.json()) == {"fehler"}
    falsch = [{}, {"name": ""}, {"name": "x" * 121}, {"auftraggeber": ""}, {"auftraggeber": "x" * 201},
              {"termin": "2027-6-30"}, {"termin": "2027-02-30"}, {"termin": 20270630}, {"termin": "LEER"},
              {"name": 5}, {"name": "Neu", "prozent": 100}, {"name": "Handbuch"}]
    for rumpf in falsch:
        antwort = c("Kemal").post(f"/v1/projekte/{pid}/angaben", json=rumpf)
        assert antwort.status_code == 422, rumpf
        assert set(antwort.json()) == {"fehler"}
    assert s.projekt(ORG, pid).name == "Handbuch" and eintraege(s, pid, "name", "termin", "auftraggeber") == []


def test_alte_projektleitung_darf_nicht_mehr(c, s):
    pid = laufend(s)
    assert benennen(c, "Gesa", pid, kennung(s, "Ida")).status_code == 200
    assert pflegen(c, "Kemal", pid, name="Neu").status_code == 403
    assert c("Kemal").get(f"/v1/projekte/{pid}").json()["darf_pflegen"] is False
    assert pflegen(c, "Ida", pid, name="Neu").status_code == 200
    assert c("Ida").get(f"/v1/projekte/{pid}").json()["darf_pflegen"] is True


def test_pflege_vor_der_annahme_409(c, s):
    pid = laufend(s, name="In Pruefung", leitung="Kira", stand="in_pruefung")
    antwort = pflegen(c, "Kira", pid, name="Neu")
    assert antwort.status_code == 409 and antwort.json() == {"fehler": PFLEGE_ERST_AB_ANGENOMMEN}
    antwort = benennen(c, "Gesa", pid, kennung(s, "Ida"))
    assert antwort.status_code == 409 and antwort.json() == {"fehler": LEITUNG_ERST_AB_ANGENOMMEN}
    for wer in ("Kira", "Gesa"):
        p = c(wer).get(f"/v1/projekte/{pid}").json()
        assert (p["darf_pflegen"], p["darf_projektleitung"]) == (False, False), wer
    _, vid = vorhaben(s)  # ein echtes Vorhaben: ohne Projektleitung, die Geschaeftsfuehrung sieht es
    antwort = benennen(c, "Gesa", vid, kennung(s, "Ida"))
    assert antwort.status_code == 409 and antwort.json() == {"fehler": LEITUNG_ERST_AB_ANGENOMMEN}
    assert pflegen(c, "Milo", vid, name="Neu").status_code == 403  # wer eingereicht hat, aendert im Eingang
    assert s.projekt(ORG, pid).name == "In Pruefung" and s.projekt(ORG, vid).projektleitung_id is None


# --- Dienst: Projektleitung neu benennen ------------------------------------------------------
def test_projektleitung_ueber_den_weg(c, s):
    pid = laufend(s)
    s.vertrag_setzen(ORG, pid, "beauftragt", VERWEIS, kennung(s, "Kemal"), T)
    assert c("Gesa").get(f"/v1/projekte/{pid}").json()["darf_projektleitung"] is True
    antwort = benennen(c, "Gesa", pid, kennung(s, "Ida"))
    assert antwort.status_code == 200, antwort.text
    p = antwort.json()
    assert p["projektleitung"] == {"id": kennung(s, "Ida"), "name": "Ida"}
    assert (p["darf_pflegen"], p["darf_projektleitung"]) == (False, True)
    assert (p["verlauf"][0]["art"], p["verlauf"][0]["alt"], p["verlauf"][0]["neu"], p["verlauf"][0]["urheber"]) == (
        "projektleitung", "Kemal", f"Ida: {GRUND}", "Gesa")
    assert [z.weg for z in s.zugriffe(ORG)] == [f"/v1/projekte/{pid}/projektleitung", f"/v1/projekte/{pid}"]
    # Die alte Projektleitung (Mitarbeit, nicht beteiligt) sieht den Verweis nicht mehr, die neue schon.
    kemal = c("Kemal").get(f"/v1/projekte/{pid}")
    assert "vertrag_verweis" not in kemal.json() and VERWEIS not in kemal.text
    ida = c("Ida").get(f"/v1/projekte/{pid}").json()
    assert (ida["vertrag_verweis"], ida["darf_pflegen"], ida["darf_projektleitung"]) == (VERWEIS, True, False)


def test_projektleitung_reihenfolge_404_403_speicher(c, s):
    pid = laufend(s)
    ida = kennung(s, "Ida")
    assert benennen(c, "Gesa", "unbekannt", ida).status_code == 404
    for wer in ("Kemal", "Ida", "Ilja", "Kira"):  # Projektleitung, Leitung, Mitarbeit: nur die Geschaeftsfuehrung
        antwort = benennen(c, wer, pid, "unbekannt", "")
        assert antwort.status_code == 403, wer
    assert benennen(c, "Gesa", pid, "unbekannt").status_code == 404
    fremd = s.mitglied_anlegen("andere", "Olga", s.abteilung_einspielen("andere", "IT").id, "mitarbeit")
    assert benennen(c, "Gesa", pid, fremd.id).status_code == 404
    for text in ("", "   ", "x" * 1001):
        antwort = benennen(c, "Gesa", pid, ida, text)
        assert antwort.status_code == 422 and set(antwort.json()) == {"fehler"}, text
    assert c("Gesa").post(f"/v1/projekte/{pid}/projektleitung", json={"mitglied_id": ida}).status_code == 422
    assert benennen(c, "Gesa", pid, kennung(s, "Kemal")).status_code == 422  # ist es schon
    assert s.projekt(ORG, pid).projektleitung_id == kennung(s, "Kemal") and eintraege(s, pid, "projektleitung") == []


# --- Offener Plan: die neue Projektleitung bestaetigt das Ganze -------------------------------
def _angenommen_mit_plan(c, s) -> tuple[str, str]:
    """Milos Vorhaben, von Ida angenommen (Projektleitung Kira), mit offenem Plan fuer Marketing."""
    _, vid = vorhaben(s)
    bewertet(s, vid, 5)
    antwort = c("Ida").post(f"/v1/vorhaben/{vid}/entscheidung",
                            json={"art": "angenommen", "projektleitung_id": kennung(s, "Kira")})
    assert antwort.status_code == 200, antwort.text
    plan = c("Kira").get(f"/v1/projekte/{vid}/plaene").json()[0]
    assert plan["stand"] == "offen" and plan["darf_ganz"] is True
    return vid, plan["id"]


def darf_ganz(c, wer, vid):
    return c(wer).get(f"/v1/projekte/{vid}/plaene").json()[0]["darf_ganz"]


@NUR_GEDAECHTNIS  # Plan: PgSpeicher ab Task 11b
def test_wechsel_wirkt_auf_darf_ganz(c, s):
    vid, plan_id = _angenommen_mit_plan(c, s)
    assert benennen(c, "Gesa", vid, kennung(s, "Kemal")).status_code == 200
    assert (darf_ganz(c, "Kira", vid), darf_ganz(c, "Kemal", vid)) == (False, True)
    assert c("Kira").post(f"/v1/plaene/{plan_id}/ganz", json={}).status_code == 403
    assert c("Kemal").post(f"/v1/plaene/{plan_id}/ganz", json={}).status_code == 200
    antwort = c("Mara").post(f"/v1/plaene/{plan_id}/anteil", json={"abteilung_id": kennung(s, "Marketing")})
    assert antwort.status_code == 200 and antwort.json()["stand"] == "gilt"


@NUR_GEDAECHTNIS  # Plan: PgSpeicher ab Task 11b
def test_bestaetigung_der_alten_projektleitung_faellt_weg(c, s):
    vid, plan_id = _angenommen_mit_plan(c, s)
    assert c("Kira").post(f"/v1/plaene/{plan_id}/ganz", json={}).status_code == 200
    assert benennen(c, "Gesa", vid, kennung(s, "Kemal")).status_code == 200
    plan = s.plan(ORG, plan_id)
    assert (plan.stand, plan.ganz_bestaetigt_von_id, plan.ganz_bestaetigt_am) == ("offen", None, None)
    assert eintraege(s, vid, "plan_ganz_aufgehoben") == [("plan_ganz_aufgehoben", "", "Kira", kennung(s, "Gesa"))]
    assert (darf_ganz(c, "Kira", vid), darf_ganz(c, "Kemal", vid)) == (False, True)
    # Die Abteilung allein bringt den Plan nicht mehr zum Gelten: das Ganze fehlt.
    antwort = c("Mara").post(f"/v1/plaene/{plan_id}/anteil", json={"abteilung_id": kennung(s, "Marketing")})
    assert antwort.status_code == 200 and antwort.json()["stand"] == "offen"
    antwort = c("Kemal").post(f"/v1/plaene/{plan_id}/ganz", json={})
    assert antwort.status_code == 200 and antwort.json()["stand"] == "gilt"
    assert s.projekt(ORG, vid).stand == "laeuft"
