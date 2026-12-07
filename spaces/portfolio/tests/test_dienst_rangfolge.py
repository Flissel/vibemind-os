"""Tests fuer Rangfolge, Kapazitaet und Vorziehen im Dienst (Wege aus dienst_rang.py, gebaut von dienst.app_bauen).

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Jeder Test bekommt eine frische
Firma aus hilfen.py; die Uhr steht auf T (5.12.2026), der laufende Monat ist also 2026-12.
`c(name)` ist ein Client, der als diese Person angemeldet ist (Kopf `X-Person`). Angenommene
Projekte entstehen ueber den Speicher, mit genau der Prozentzahl, die der Test braucht.
"""
from __future__ import annotations

import warnings
from dataclasses import replace
from pathlib import Path

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.bewertung import KriteriumUrteil, SichtUrteil, prozent
from spaces.portfolio.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.portfolio.eingang import AufwandsAngabe
from spaces.portfolio.raster import RASTER
from spaces.portfolio.tests.hilfen import ORG, T, firma, kennung, milos_angaben, speicher_fixture, von_hand
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

KOPF = "X-Person"
ANDERE = "andere"
GRUND = "Der Vertrag mit dem Kunden verlangt es bis März."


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
    app = app_bauen(s, _wer(s), uhr=lambda: T)
    clients: dict[str, TestClient] = {}

    def client(name: str) -> TestClient:
        if name not in clients:
            clients[name] = TestClient(app, headers={KOPF: name})
        return clients[name]
    return client


# --- Hilfen -----------------------------------------------------------------------------------
def urteil_mit(ziel: int) -> tuple[SichtUrteil, ...]:
    """Ein Urteil, das genau `ziel` Prozent ergibt; die Punkte verteilen sich ueber alle Kriterien."""
    punkte = next(p for p in range(126) if prozent(p) == ziel)
    kriterien = [(sicht, k) for sicht, ks in RASTER.items() for k in ks]
    je, rest = divmod(punkte, len(kriterien))
    werte = {k.schluessel: je + (1 if i < rest else 0) for i, (_, k) in enumerate(kriterien)}
    return tuple(SichtUrteil(sicht, tuple(KriteriumUrteil(k.schluessel, werte[k.schluessel], "Grund", ("B1",))
                                          for k in ks), "Urteil")
                 for sicht, ks in RASTER.items())


def eingereicht(s, name, wer="Milo", aufwaende=None) -> str:
    """Ein bestaetigtes Vorhaben (Stand `in_pruefung`) mit Nutzen-Beleg B1, eingereicht von `wer`."""
    angaben = replace(milos_angaben(s), name=name)
    if aufwaende is not None:
        angaben = replace(angaben, aufwaende=tuple(aufwaende))
    person = kennung(s, wer)
    pid = s.vorhaben_anlegen(ORG, angaben, person, T).id
    s.beleg_anlegen(ORG, pid, "nutzen", "Anrufstatistik 2026", "Ablage Kundenservice", person, T)
    s.einreichung_bestaetigen(ORG, pid, person, T)
    return pid


def bewerten(s, pid, ziel):
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    return s.bewertung_speichern(ORG, auftrag.id, urteil_mit(ziel), T)


def angenommen(s, name, ziel, wer="Milo", aufwaende=None) -> str:
    """Eingereicht, mit `ziel` Prozent bewertet und von Ida angenommen (Projektleitung Kira)."""
    pid = eingereicht(s, name, wer, aufwaende)
    bewerten(s, pid, ziel)
    s.entscheiden(ORG, pid, "angenommen", "", kennung(s, "Kira"), False, kennung(s, "Ida"), T)
    return pid


def drei(s) -> dict[int, str]:
    """Drei angenommene Projekte mit 78, 71 und 74 %; Prozent -> Kennung."""
    return {ziel: angenommen(s, f"Projekt {ziel}", ziel) for ziel in (78, 71, 74)}


def rangfolge(c, wer="Milo") -> dict:
    antwort = c(wer).get("/v1/rangfolge")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def zeile(c, pid, wer="Milo") -> dict:
    return next(z for z in rangfolge(c, wer)["projekte"] if z["id"] == pid)


def vorziehen(c, wer, pid, **rumpf):
    return c(wer).post(f"/v1/projekte/{pid}/vorziehen", json=rumpf)


def entfernen(c, wer, pid, **rumpf):
    return c(wer).post(f"/v1/projekte/{pid}/vorziehen/entfernen", json=rumpf)


def kapazitaet(c, wer, abteilung_id, monat="2026-12", tage=20):
    return c(wer).put("/v1/kapazitaet", json={"abteilung_id": abteilung_id, "monat": monat, "tage": tage})


def zellen(antwort, abteilung) -> dict[str, dict]:
    eintrag = next(a for a in antwort["auslastung"] if a["abteilung"]["name"] == abteilung)
    return {m["monat"]: m for m in eintrag["monate"]}


# --- Rangfolge --------------------------------------------------------------------------------
def test_rangfolge_nach_prozent(c, s):
    drei(s)
    projekte = rangfolge(c)["projekte"]
    assert [(z["name"], z["rang"], z["prozent"]) for z in projekte] == [
        ("Projekt 78", 1, 78), ("Projekt 74", 2, 74), ("Projekt 71", 3, 71)]
    alle = {"rang", "id", "name", "stand", "prozent", "eingereicht_von", "profiteure", "vorgezogen", "ueberstimmt",
            "darf_vorziehen"}
    assert set(rangfolge(c, "Gesa")["projekte"][0]) == alle
    assert set(projekte[0]) == alle - {"profiteure"}  # Milo ist nicht beteiligt: keine Angaben des Vorhabens
    assert {z["stand"] for z in projekte} == {"angenommen"}
    assert {(z["vorgezogen"], z["ueberstimmt"], z["darf_vorziehen"]) for z in projekte} == {(None, None, False)}
    assert {z["darf_vorziehen"] for z in rangfolge(c, "Gesa")["projekte"]} == {True}


def test_vorhaben_stehen_nicht_in_der_rangfolge(c, s):
    angenommen_ = angenommen(s, "Angenommen", 78)
    pruefung = eingereicht(s, "In Prüfung")
    bewerten(s, pruefung, 90)
    kira = kennung(s, "Kira")
    laufend = s.projekt_anlegen(ORG, "Läuft schon", "intern", "Geschäftsführung", kira, kira, T).id
    ruht = s.projekt_anlegen(ORG, "Ruht", "intern", "Geschäftsführung", kira, kira, T, stand="ruht").id
    for wer in ("Gesa", "Milo"):
        assert {z["id"] for z in rangfolge(c, wer)["projekte"]} == {angenommen_, laufend}
    assert pruefung and ruht


def test_vorziehen_nur_geschaeftsfuehrung_mit_grund(c, s):
    pid = drei(s)[71]
    antwort = vorziehen(c, "Ida", pid, grund=GRUND)
    assert antwort.status_code == 403
    assert set(antwort.json()) == {"fehler"}
    for rumpf in ({}, {"grund": ""}, {"grund": "   "}):
        antwort = vorziehen(c, "Gesa", pid, **rumpf)
        assert antwort.status_code == 422, rumpf
        assert set(antwort.json()) == {"fehler"}
    assert zeile(c, pid)["vorgezogen"] is None

    antwort = vorziehen(c, "Gesa", pid, grund=GRUND)
    assert antwort.status_code == 200
    z = antwort.json()
    assert (z["id"], z["rang"], z["darf_vorziehen"]) == (pid, 1, True)
    assert z["vorgezogen"] == {"von": "Gesa", "am": T.isoformat(), "grund": GRUND}

    milo = zeile(c, pid, "Milo")  # sichtbar fuer jedes Mitglied
    assert (milo["rang"], milo["vorgezogen"]["grund"], milo["darf_vorziehen"]) == (1, GRUND, False)
    assert [x["name"] for x in rangfolge(c)["projekte"]] == ["Projekt 71", "Projekt 78", "Projekt 74"]


def test_wer_eingereicht_hat_zieht_nicht_vor(c, s):
    pid = angenommen(s, "Von Gesa", 78, wer="Gesa")
    antwort = vorziehen(c, "Gesa", pid, grund=GRUND)
    assert antwort.status_code == 403
    assert set(antwort.json()) == {"fehler"}
    assert zeile(c, pid, "Gesa")["darf_vorziehen"] is False
    assert s.vorgezogen(ORG) == []


def test_marke_entfernen(c, s):
    pid = drei(s)[71]
    assert vorziehen(c, "Gesa", pid, grund=GRUND).status_code == 200
    assert entfernen(c, "Ida", pid, grund="Nicht mehr nötig.").status_code == 403
    for rumpf in ({}, {"grund": ""}):
        antwort = entfernen(c, "Gesa", pid, **rumpf)
        assert antwort.status_code == 422, rumpf
        assert set(antwort.json()) == {"fehler"}
    assert zeile(c, pid)["rang"] == 1

    antwort = entfernen(c, "Gesa", pid, grund="Der Kunde hat den Termin verschoben.")
    assert antwort.status_code == 200
    z = antwort.json()
    assert (z["id"], z["vorgezogen"], z["rang"]) == (pid, None, 3)
    assert [x["name"] for x in rangfolge(c)["projekte"]] == ["Projekt 78", "Projekt 74", "Projekt 71"]
    # Nichts geloescht: der Verlauf haelt Setzen und Entfernen mit Person und Grund fest.
    verlauf = c("Kira").get(f"/v1/projekte/{pid}").json()["verlauf"]  # Projektleitung
    assert [(e["art"], e["urheber"], e["neu"]) for e in verlauf[:2]] == [
        ("vorziehen_entfernt", "Gesa", "Der Kunde hat den Termin verschoben."), ("vorgezogen", "Gesa", GRUND)]
    antwort = entfernen(c, "Gesa", pid, grund="Noch einmal.")
    assert antwort.status_code == 404
    assert set(antwort.json()) == {"fehler"}


def test_zweimal_vorziehen_und_falscher_stand(c, s):
    pid = angenommen(s, "Angenommen", 78)
    assert vorziehen(c, "Gesa", pid, grund=GRUND).status_code == 200
    antwort = vorziehen(c, "Gesa", pid, grund="Noch einmal.")
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": "Das Projekt ist schon vorgezogen."}
    pruefung = eingereicht(s, "In Prüfung")
    assert vorziehen(c, "Ilja", pruefung, grund=GRUND).status_code == 404  # Vorhaben: fuer Ilja unbekannt
    antwort = vorziehen(c, "Gesa", pruefung, grund=GRUND)
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": "Das geht in diesem Stand nicht."}


def test_ueberstimmt_steht_an_der_zeile(c, s):
    pid = eingereicht(s, "Überstimmt")
    bewerten(s, pid, 60)
    s.entscheiden(ORG, pid, "angenommen", GRUND, kennung(s, "Kira"), True, kennung(s, "Gesa"), T)
    assert zeile(c, pid)["ueberstimmt"] == {"von": "Gesa", "am": T.isoformat(), "grund": GRUND}
    assert c("Milo").get(f"/v1/projekte/{pid}").json()["ueberstimmt"]["grund"] == GRUND


# --- Kapazitaet und Auslastung ----------------------------------------------------------------
def test_kapazitaet_pflegt_nur_die_leitung_der_abteilung(c, s):
    it, marketing = kennung(s, "IT"), kennung(s, "Marketing")
    for wer, abteilung in (("Ida", marketing), ("Ilja", it), ("Gesa", it)):
        antwort = kapazitaet(c, wer, abteilung)
        assert antwort.status_code == 403, wer
        assert set(antwort.json()) == {"fehler"}
    assert s.kapazitaeten(ORG) == []
    antwort = kapazitaet(c, "Ida", it)
    assert antwort.status_code == 200
    assert antwort.json() == {"abteilung": {"id": it, "name": "IT"}, "monat": "2026-12", "tage": 20}
    assert [(k.abteilung_id, k.monat, k.tage) for k in s.kapazitaeten(ORG)] == [(it, "2026-12", 20)]
    darf = {a["abteilung"]["name"]: a["darf_pflegen"] for a in rangfolge(c, "Ida")["auslastung"]}
    assert darf == {"IT": True, "Kundenservice": False, "Marketing": False}
    assert zellen(rangfolge(c, "Milo"), "IT")["2026-12"]["kapazitaet"] == 20


@pytest.mark.parametrize("aenderung", [{"tage": "20"}, {"tage": True}, {"tage": -1}, {"tage": 2001},
                                       {"tage": 20.0}, {"monat": "2027-13"}, {"monat": "12/2026"},
                                       {"monat": "9999-12"}, {"monat": "1999-12"}, {"monat": "2100-01"}])
def test_kapazitaet_falsche_werte(c, s, aenderung):
    rumpf = {"abteilung_id": kennung(s, "IT"), "monat": "2026-12", "tage": 20, **aenderung}
    antwort = c("Ida").put("/v1/kapazitaet", json=rumpf)
    assert antwort.status_code == 422
    assert set(antwort.json()) == {"fehler"}
    assert s.kapazitaeten(ORG) == []


@pytest.mark.parametrize("tage", [0, 2000])
def test_kapazitaet_grenzen(c, s, tage):
    assert kapazitaet(c, "Ida", kennung(s, "IT"), tage=tage).json()["tage"] == tage


@pytest.mark.parametrize("monat", ["2000-01", "2099-12"])
def test_kapazitaet_monat_an_den_grenzen(c, s, monat):
    antwort = kapazitaet(c, "Ida", kennung(s, "IT"), monat=monat)
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["monat"] == monat


def test_kapazitaet_monat_ausserhalb_nennt_den_grund(c, s):
    antwort = kapazitaet(c, "Ida", kennung(s, "IT"), monat="9999-12")
    assert antwort.json() == {"fehler": "Monat muss JJJJ-MM sein, Jahr 2000 bis 2099."}


def test_auslastung_zeigt_ueberbucht_und_nicht_gepflegt(c, s):
    it = kennung(s, "IT")
    assert kapazitaet(c, "Ida", it, "2026-12", 20).status_code == 200
    angenommen(s, "Lastig", 78, aufwaende=[AufwandsAngabe(it, 50, "2026-12", "2027-01")])
    antwort = rangfolge(c)
    assert [a["abteilung"]["name"] for a in antwort["auslastung"]] == ["IT", "Kundenservice", "Marketing"]
    it_zellen = zellen(antwort, "IT")
    assert it_zellen["2026-12"] == {"monat": "2026-12", "kapazitaet": 20, "last": 25, "ueberbucht": True,
                                    "ungepflegt": False}
    assert it_zellen["2027-01"] == {"monat": "2027-01", "kapazitaet": None, "last": 25, "ueberbucht": False,
                                    "ungepflegt": True}
    assert it_zellen["2027-02"] == {"monat": "2027-02", "kapazitaet": None, "last": 0, "ueberbucht": False,
                                    "ungepflegt": False}


def test_zwoelf_monate_ab_dem_laufenden(c):
    antwort = rangfolge(c)
    assert (len(antwort["monate"]), antwort["monate"][0], antwort["monate"][-1]) == (12, "2026-12", "2027-11")
    assert set(antwort) == {"monate", "projekte", "auslastung"}
    for eintrag in antwort["auslastung"]:
        assert [m["monat"] for m in eintrag["monate"]] == antwort["monate"]


def test_ueberfaelliger_aufwand_zaehlt_im_laufenden_monat(c, s):
    it, kira, ida = kennung(s, "IT"), kennung(s, "Kira"), kennung(s, "Ida")
    laufend = s.projekt_anlegen(ORG, "Verspätet", "intern", "Geschäftsführung", kira, kira, T)
    anteil = s.anteil_anlegen(ORG, laufend.id, it, "2026-09", "2026-10", kira, T)
    s.paket_anlegen(ORG, anteil.id, "Nacharbeit", 6, ida, T)
    erledigt = s.paket_anlegen(ORG, anteil.id, "Schon fertig", 4, ida, T)
    s.paket_stand_setzen(ORG, erledigt.id, "erledigt", kennung(s, "Ilja"), T)
    it_zellen = zellen(rangfolge(c), "IT")
    assert it_zellen["2026-12"]["last"] == 6
    assert sum(z["last"] for z in it_zellen.values()) == 6


# --- Herkunft und Stufe 1 ---------------------------------------------------------------------
def test_herkunft_steht_an_jeder_zeile(c, s):
    pid = angenommen(s, "Von Milo", 78)
    kira = kennung(s, "Kira")
    alt = s.projekt_anlegen(ORG, "Vor dem Eingang", "intern", "Geschäftsführung", kira, kira, T).id
    projekte = {z["id"]: z for z in rangfolge(c, "Gesa")["projekte"]}
    assert (projekte[pid]["eingereicht_von"], projekte[pid]["profiteure"]) == (
        {"name": "Milo", "abteilung": "Marketing"}, "Kundenservice und Kunden")
    assert (projekte[alt]["eingereicht_von"], projekte[alt]["profiteure"]) == (
        {"name": "Kira", "abteilung": "Kundenservice"}, "")
    assert (projekte[alt]["prozent"], projekte[alt]["rang"]) == (None, 2)  # ohne Bewertung ans Ende


def test_portfolio_und_projekt_zeigen_rang_und_bewertung(c, s):
    it, kira = kennung(s, "IT"), kennung(s, "Kira")
    neu = angenommen(s, "Angenommen", 78)
    # Vor dem Start entsteht ein Anteil nur ueber den Plan (anteil_anlegen sperrt); damit das angenommene
    # Projekt im IT-Portfolio steht, legt der Test ihn am Weg vorbei an.
    von_hand(s, neu, lambda kern, b: kern._anteil_anlegen_ohne_schloss(b, neu, it, "2027-01", "2027-03", kira, T))
    alt = s.projekt_anlegen(ORG, "Vor dem Eingang", "intern", "Geschäftsführung", kira, kira, T).id
    s.anteil_anlegen(ORG, alt, it, "2027-01", "2027-03", kira, T)

    portfolio = c("Ilja").get(f"/v1/portfolios/{it}").json()["projekte"]
    assert {p["name"]: (p["rang"], p["prozent_bewertung"], p["vorgezogen"], p["ueberstimmt"]) for p in portfolio} == {
        "Angenommen": (1, 78, None, None), "Vor dem Eingang": (2, None, None, None)}

    assert vorziehen(c, "Gesa", alt, grund=GRUND).status_code == 200
    p = c("Ilja").get(f"/v1/projekte/{alt}").json()
    assert (p["rang"], p["prozent_bewertung"], p["vorgezogen"]["grund"], p["ueberstimmt"]) == (1, None, GRUND, None)
    assert (p["eingereicht_von"], p["profiteure"], p["bewertung"]) == (
        {"name": "Kira", "abteilung": "Kundenservice"}, "", None)

    p = c("Ilja").get(f"/v1/projekte/{neu}").json()
    assert (p["rang"], p["prozent_bewertung"], p["vorgezogen"]) == (2, 78, None)
    assert (p["eingereicht_von"], p["profiteure"]) == ({"name": "Milo", "abteilung": "Marketing"},
                                                       "Kundenservice und Kunden")
    bewertung = p["bewertung"]
    assert set(bewertung) == {"zeit", "prozent", "empfehlung", "aktuell", "raster_version", "sichten"}
    assert (bewertung["prozent"], bewertung["aktuell"]) == (78, True)
    assert [x["sicht"] for x in bewertung["sichten"]] == list(RASTER)
    assert len(bewertung["sichten"]) == 5


def test_ausserhalb_der_rangfolge_kein_rang(c, s):
    pid = eingereicht(s, "In Prüfung")
    bewerten(s, pid, 60)
    p = c("Gesa").get(f"/v1/projekte/{pid}").json()
    assert (p["rang"], p["prozent_bewertung"], p["vorgezogen"], p["ueberstimmt"]) == (None, 60, None, None)
    assert p["bewertung"]["prozent"] == 60


# --- Was kein Weg annimmt ---------------------------------------------------------------------
@pytest.mark.parametrize("feld", ["rang", "prozent"])
def test_kein_weg_nimmt_einen_rang(c, s, feld):
    pid = drei(s)[71]
    antwort = vorziehen(c, "Gesa", pid, grund=GRUND, **{feld: 1})
    assert antwort.status_code == 422
    assert set(antwort.json()) == {"fehler"}
    assert s.vorgezogen(ORG) == []
    assert vorziehen(c, "Gesa", pid, grund=GRUND).status_code == 200
    antwort = entfernen(c, "Gesa", pid, grund="Erledigt.", **{feld: 3})
    assert antwort.status_code == 422
    assert len(s.vorgezogen(ORG)) == 1
    antwort = c("Ida").put("/v1/kapazitaet", json={"abteilung_id": kennung(s, "IT"), "monat": "2026-12",
                                                    "tage": 20, feld: 1})
    assert antwort.status_code == 422
    assert s.kapazitaeten(ORG) == []


def test_kein_feld_fuer_geld():
    from spaces.portfolio import dienst_rang
    quelltext = Path(dienst_rang.__file__).read_text(encoding="utf-8").lower()
    for wort in ("iban", "konto", "summe", "kosten", "tagessatz"):
        assert wort not in quelltext


# --- Fremde Organisation ----------------------------------------------------------------------
def test_fremde_organisation_ist_404(c, s):
    abteilung = s.abteilung_einspielen(ANDERE, "IT").id
    leitung = s.mitglied_anlegen(ANDERE, "Ida", abteilung, "leitung").id
    fremd = s.projekt_anlegen(ANDERE, "Fremd", "intern", "IT", leitung, leitung, T).id
    eigen = angenommen(s, "Eigen", 78)
    aufrufe = [
        ("Gesa", "post", f"/v1/projekte/{fremd}/vorziehen", {"grund": GRUND}),
        ("Gesa", "post", f"/v1/projekte/{fremd}/vorziehen/entfernen", {"grund": GRUND}),
        ("Gesa", "post", "/v1/projekte/gibtsnicht/vorziehen", {"grund": GRUND}),
        ("Ida", "put", "/v1/kapazitaet", {"abteilung_id": abteilung, "monat": "2026-12", "tage": 20}),
        ("Ilja", "put", "/v1/kapazitaet", {"abteilung_id": abteilung, "monat": "2026-12", "tage": 20}),
        ("Ida", "put", "/v1/kapazitaet", {"abteilung_id": "gibtsnicht", "monat": "2026-12", "tage": 20}),
        ("Gesa", "get", f"/v1/projekte/{fremd}", None),
    ]
    for wer, methode, weg, json_ in aufrufe:
        antwort = getattr(c(wer), methode)(weg, **({} if json_ is None else {"json": json_}))
        assert antwort.status_code == 404, (wer, methode, weg, antwort.text)
        assert set(antwort.json()) == {"fehler"}
    assert [z["id"] for z in rangfolge(c, "Gesa")["projekte"]] == [eigen]
    assert [a["abteilung"]["name"] for a in rangfolge(c)["auslastung"]] == ["IT", "Kundenservice", "Marketing"]
    assert (s.vorgezogen(ANDERE), s.kapazitaeten(ANDERE)) == ([], [])


def test_nicht_angemeldet_ist_401(c):
    for antwort in (c("Niemand").get("/v1/rangfolge"),
                    c("Niemand").put("/v1/kapazitaet", json={"abteilung_id": "x", "monat": "2026-12", "tage": 1})):
        assert antwort.status_code == 401
        assert set(antwort.json()) == {"fehler"}
