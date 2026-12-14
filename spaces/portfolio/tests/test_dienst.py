"""Tests fuer dienst.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q.

Jeder Test bekommt eine frische Beispielfirma. `c(name)` ist ein Client, der als diese Person
angemeldet ist; alle Clients eines Tests teilen den Speicher.
"""
from __future__ import annotations

import warnings
from datetime import datetime, timezone
from pathlib import Path

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.beispiel import ORG, beispielfirma
from spaces.portfolio.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.portfolio.eingang import Angaben

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
SPAETER = datetime(2026, 12, 6, 14, 30, tzinfo=timezone.utc)


@pytest.fixture
def speicher():
    return beispielfirma(T)


def person(speicher, name):
    return next(m for m in speicher.mitglieder(ORG) if m.name == name)


@pytest.fixture
def c(speicher):
    clients: dict[str, TestClient] = {}

    def client(name: str) -> TestClient:
        if name not in clients:
            mitglied = person(speicher, name)
            anmeldung = Angemeldet(ORG, mitglied, f"member:{mitglied.id}")
            clients[name] = TestClient(app_bauen(speicher, lambda r: anmeldung, uhr=lambda: SPAETER))
        return clients[name]

    return client


@pytest.fixture
def app(speicher):
    return app_bauen(speicher, lambda r: Angemeldet(ORG, person(speicher, "Ilja"), "member:ilja"))


@pytest.fixture
def ilja(speicher):
    return person(speicher, "Ilja")


def abteilung_von(speicher, name):
    return person(speicher, name).abteilung_id


def projekt_nach_name(c, name):
    for abteilung in c("Ilja").get("/v1/abteilungen").json():
        for p in c("Ilja").get(f"/v1/portfolios/{abteilung['id']}").json()["projekte"]:
            if p["name"] == name:
                return p
    raise AssertionError(name)


def kp(c):
    """Das Kundenportal, geholt ueber das IT-Portfolio."""
    ich = c("Ilja").get("/v1/ich").json()["mitglied"]
    return next(p for p in c("Ilja").get(f"/v1/portfolios/{ich['abteilung']['id']}").json()["projekte"]
                if p["name"] == "Neues Kundenportal")


def handbuch(c):
    return projekt_nach_name(c, "Handbuch für Partner")


def newsletter(c):
    return projekt_nach_name(c, "Newsletter-Umzug")["id"]


def eigener_anteil(c, name):
    return next(a["id"] for a in c(name).get(f"/v1/projekte/{kp(c)['id']}").json()["anteile"] if a["eigen"])


def _offenes_paket_von(c, abteilung):
    anteile = c("Ilja").get(f"/v1/projekte/{kp(c)['id']}").json()["anteile"]
    return next(p["id"] for a in anteile if a["abteilung"]["name"] == abteilung
                for p in a["arbeitspakete"] if p["stand"] == "offen")


def ein_it_paket(c):
    return _offenes_paket_von(c, "IT")


def ein_mk_paket(c):
    return _offenes_paket_von(c, "Marketing")


# --- Abnahme ----------------------------------------------------------------------------------
def test_it_erledigt_und_alle_drei_portfolios_zeigen_dasselbe(c, speicher):         # Abnahme 2
    offenes = next(p for a in c("Ilja").get(f"/v1/projekte/{kp(c)['id']}").json()["anteile"] if a["eigen"]
                   for p in a["arbeitspakete"] if p["stand"] == "offen")
    assert c("Ilja").put(f"/v1/arbeitspakete/{offenes['id']}/stand", json={"stand": "erledigt"}).status_code == 200
    werte = {name: next(p for p in c(name).get(f"/v1/portfolios/{abteilung_von(speicher, name)}").json()["projekte"]
                        if p["name"] == "Neues Kundenportal")["fortschritt"]["prozent"]
             for name in ("Ilja", "Kemal", "Milo")}
    assert werte == {"Ilja": 56, "Kemal": 56, "Milo": 56}


def test_ausgangsstand_ist_46(c):                                                    # Abnahme 3
    assert kp(c)["fortschritt"] == {"prozent": 46, "erledigt_pt": 46, "gesamt_pt": 100, "ungeplant": []}


@pytest.mark.parametrize("rumpf", [{"stand": "erledigt", "prozent": 100}, {"prozent": 100}, {"fortschritt": 100}])
def test_keine_prozentzahl_wird_angenommen(c, rumpf):                                # Abnahme 4
    antwort = c("Ilja").put(f"/v1/arbeitspakete/{ein_it_paket(c)}/stand", json=rumpf)
    assert antwort.status_code == 422
    assert set(antwort.json()) == {"fehler"}
    assert kp(c)["fortschritt"]["prozent"] == 46


def test_marketing_paket_nicht_als_it_abschliessbar(c):                              # Abnahme 5
    assert c("Ilja").put(f"/v1/arbeitspakete/{ein_mk_paket(c)}/stand", json={"stand": "erledigt"}).status_code == 403
    assert kp(c)["fortschritt"]["prozent"] == 46


def test_aenderung_steht_im_verlauf_mit_namen(c):                                    # Abnahme 6
    c("Ilja").put(f"/v1/arbeitspakete/{ein_it_paket(c)}/stand", json={"stand": "in_arbeit"})
    oben = c("Ilja").get(f"/v1/projekte/{kp(c)['id']}").json()["verlauf"][0]
    assert (oben["urheber"], oben["art"], oben["alt"]) == ("Ilja", "paket_stand", "offen")
    assert oben["zeit"] == SPAETER.isoformat()


def test_kein_weg_legt_projekt_oder_portfolio_an(app):                               # Abnahme 1
    wege = {(m, r.path) for r in app.routes for m in getattr(r, "methods", ())}
    assert not [w for w in wege if w[0] in {"POST", "PUT", "PATCH", "DELETE"}
                and ("portfolio" in w[1] or w[1] in {"/v1/projekte", "/v1/projekte/{projekt_id}"})]
    assert not [w for w in wege if w[0] == "DELETE"]


# --- Rechte -----------------------------------------------------------------------------------
def test_planen_nur_leitung_und_anteil_nur_projektleitung(c, speicher):
    a_it = eigener_anteil(c, "Ida")
    assert c("Ilja").post(f"/v1/anteile/{a_it}/arbeitspakete", json={"titel": "x", "aufwand_pt": 2}).status_code == 403
    assert c("Ida").post(f"/v1/anteile/{a_it}/arbeitspakete", json={"titel": "x", "aufwand_pt": 2}).status_code == 201
    neu = {"abteilung_id": abteilung_von(speicher, "Kemal"), "start_monat": "2026-12", "end_monat": "2027-01"}
    assert c("Ida").post(f"/v1/projekte/{newsletter(c)}/anteile", json=neu).status_code == 403
    assert c("Mara").post(f"/v1/projekte/{newsletter(c)}/anteile", json=neu).status_code == 201
    assert c("Mara").post(f"/v1/projekte/{newsletter(c)}/anteile", json=neu).status_code == 409


def test_aufwand_setzen_nur_leitung(c):
    paket = ein_it_paket(c)
    assert c("Ilja").put(f"/v1/arbeitspakete/{paket}/aufwand", json={"aufwand_pt": 20}).status_code == 403
    antwort = c("Ida").put(f"/v1/arbeitspakete/{paket}/aufwand", json={"aufwand_pt": 20})
    assert antwort.status_code == 200
    assert antwort.json()["aufwand_pt"] == 20
    assert kp(c)["fortschritt"] == {"prozent": 41, "erledigt_pt": 46, "gesamt_pt": 110, "ungeplant": []}


def test_darf_felder_passen_zur_person(c):
    it = next(a for a in c("Ilja").get(f"/v1/projekte/{kp(c)['id']}").json()["anteile"] if a["eigen"])
    assert (it["darf_stand_setzen"], it["darf_planen"]) == (True, False)
    ida = c("Ida").get(f"/v1/projekte/{kp(c)['id']}").json()
    assert {a["abteilung"]["name"]: (a["darf_stand_setzen"], a["darf_planen"]) for a in ida["anteile"]} == {
        "IT": (True, True), "Marketing": (False, False), "Kundenservice": (False, False)}
    assert (ida["darf_fuehren"], ida["darf_beteiligen"]) == (False, False)
    kira = c("Kira").get(f"/v1/projekte/{kp(c)['id']}").json()
    assert (kira["darf_fuehren"], kira["darf_beteiligen"]) == (True, True)  # das Projekt laeuft


# --- Unbekannt, fremd, nicht angemeldet -------------------------------------------------------
def test_unbekannt_und_fremd_sind_404(c, speicher, ilja):
    for weg in ("/v1/projekte/gibtsnicht", "/v1/portfolios/gibtsnicht"):
        antwort = c("Ilja").get(weg)
        assert antwort.status_code == 404
        assert set(antwort.json()) == {"fehler"}
    # Eine Leitung der anderen Organisation; ein Mitglied gibt es nur in seiner eigenen.
    olga = speicher.mitglied_anlegen("andere", "Olga", speicher.abteilung_einspielen("andere", "Vertrieb").id,
                                     "leitung")
    fremd = TestClient(app_bauen(speicher, lambda r: Angemeldet("andere", olga, "member:olga")))
    assert fremd.get(f"/v1/projekte/{kp(c)['id']}").status_code == 404
    assert fremd.get(f"/v1/portfolios/{ilja.abteilung_id}").status_code == 404
    assert fremd.put(f"/v1/arbeitspakete/{ein_it_paket(c)}/stand", json={"stand": "erledigt"}).status_code == 404
    assert fremd.put(f"/v1/arbeitspakete/{ein_it_paket(c)}/aufwand", json={"aufwand_pt": 3}).status_code == 404
    assert fremd.post(f"/v1/anteile/{eigener_anteil(c, 'Ida')}/arbeitspakete",
                      json={"titel": "x", "aufwand_pt": 2}).status_code == 404
    neu = {"abteilung_id": abteilung_von(speicher, "Kemal"), "start_monat": "2026-12", "end_monat": "2027-01"}
    assert fremd.post(f"/v1/projekte/{newsletter(c)}/anteile", json=neu).status_code == 404
    assert kp(c)["fortschritt"]["prozent"] == 46
    assert [a["name"] for a in fremd.get("/v1/abteilungen").json()] == ["Vertrieb"]
    # Ein Mitglied, als stamme es aus der anderen Organisation, ist dort nicht eingeordnet.
    fremd_mit_ilja = TestClient(app_bauen(speicher, lambda r: Angemeldet("andere", ilja, "member:ilja")))
    assert fremd_mit_ilja.get("/v1/abteilungen").status_code == 403


def test_unbekannte_abteilung_beim_anteil_ist_404(c):
    neu = {"abteilung_id": "gibtsnicht", "start_monat": "2026-12", "end_monat": "2027-01"}
    antwort = c("Mara").post(f"/v1/projekte/{newsletter(c)}/anteile", json=neu)
    assert antwort.status_code == 404
    assert set(antwort.json()) == {"fehler"}


def test_nicht_angemeldet_ist_401(speicher):
    def keiner(r):
        raise NichtAngemeldet()
    client = TestClient(app_bauen(speicher, keiner))
    antwort = client.get("/v1/ich")
    assert antwort.status_code == 401
    assert set(antwort.json()) == {"fehler"}
    assert client.put("/v1/arbeitspakete/x/stand", json={"stand": "erledigt"}).status_code == 401
    assert client.put("/v1/arbeitspakete/x/stand", json={"prozent": 100}).status_code == 401


# --- Antworten --------------------------------------------------------------------------------
def test_ungeplanter_anteil_wird_beim_namen_genannt(c):
    # Kemal (Kundenservice) ist am Handbuch beteiligt und sieht den Aufwand; Ilja (IT) sieht ihn nicht.
    kemal = c("Kemal").get(f"/v1/projekte/{handbuch(c)['id']}").json()
    assert kemal["fortschritt"] == {"prozent": 99, "erledigt_pt": 16, "gesamt_pt": 16, "ungeplant": ["Marketing"]}
    assert handbuch(c)["fortschritt"] == {"prozent": 99, "ungeplant": ["Marketing"]}


def test_ich_und_abteilungen(c, speicher):
    ich = c("Ida").get("/v1/ich").json()
    assert ich == {"eingeordnet": True, "anwaerter": False, "eingerichtet": True,
                   "mitglied": {"id": person(speicher, "Ida").id, "name": "Ida", "stufe": "leitung",
                                "abteilung": {"id": abteilung_von(speicher, "Ida"), "name": "IT"}}}
    assert [a["name"] for a in c("Ida").get("/v1/abteilungen").json()] == ["IT", "Kundenservice", "Marketing"]


def test_portfolio_zeigt_projekte_der_abteilung(c, speicher):
    antwort = c("Kemal").get(f"/v1/portfolios/{abteilung_von(speicher, 'Kemal')}").json()
    assert antwort["abteilung"] == {"id": abteilung_von(speicher, "Kemal"), "name": "Kundenservice"}
    assert [p["name"] for p in antwort["projekte"]] == ["Handbuch für Partner", "Neues Kundenportal"]
    p = antwort["projekte"][1]
    assert set(p) == {"id", "name", "stand", "termin", "fortschritt", "anteile",
                      "prozent_bewertung", "rang", "vorgezogen", "ueberstimmt"}
    assert (p["stand"], p["termin"]) == ("laeuft", None)
    # Seit Stufe 2a ist das Kundenportal in der Beispielfirma bewertet (Bewertung der Leitung, 78 %).
    assert (p["prozent_bewertung"], p["vorgezogen"], p["ueberstimmt"]) == (78, None, None)
    assert isinstance(p["rang"], int)  # laufende Projekte stehen in der Rangfolge
    it = next(a for a in p["anteile"] if a["abteilung"]["name"] == "IT")
    assert set(it) == {"id", "abteilung", "prozent", "erledigt_pt", "gesamt_pt", "geplant", "eigen",
                       "start_monat", "end_monat", "zuletzt"}
    assert (it["prozent"], it["erledigt_pt"], it["gesamt_pt"], it["geplant"], it["eigen"]) == (80, 40, 50, True, False)
    assert (it["start_monat"], it["end_monat"], it["zuletzt"]) == ("2026-11", "2027-03", T.isoformat())
    ks = next(a for a in p["anteile"] if a["abteilung"]["name"] == "Kundenservice")
    assert (ks["eigen"], ks["zuletzt"]) == (True, None)


def test_projekt_mit_paketen_und_verlauf(c):
    p = c("Milo").get(f"/v1/projekte/{handbuch(c)['id']}").json()
    assert (p["art"], p["auftraggeber"], p["vertragsstand"]) == ("extern", "Beispielkunde", "unterschrieben")
    assert p["projektleitung"]["name"] == "Kira"
    ks = next(a for a in p["anteile"] if a["abteilung"]["name"] == "Kundenservice")
    paket = ks["arbeitspakete"][0]
    assert set(paket) == {"id", "titel", "aufwand_pt", "stand", "erledigt_von", "erledigt_am"}
    assert (paket["titel"], paket["aufwand_pt"], paket["stand"]) == ("Kapitel schreiben", 8, "erledigt")
    assert (paket["erledigt_von"], paket["erledigt_am"]) == ("Kemal", T.isoformat())
    mk = next(a for a in p["anteile"] if a["abteilung"]["name"] == "Marketing")
    assert (mk["geplant"], mk["arbeitspakete"]) == (False, [])
    # Kira legt an, Kemal erledigt; seit Stufe 2a dazu Gesa mit den Belegen und der Bewertung.
    assert {e["urheber"] for e in p["verlauf"]} == {"Kira", "Kemal", "Gesa"}
    assert {e["art"] for e in p["verlauf"] if e["urheber"] == "Gesa"} == {"beleg_angelegt", "bewertung"}
    assert set(p["verlauf"][0]) == {"zeit", "urheber", "art", "alt", "neu"}


def test_projekt_ohne_projektleitung(c, speicher):
    entwurf = Angaben(name="Rücksendung im Kundenportal", art="intern", auftraggeber="", ziel="", nutzen="",
                      profiteure="", abbruchkriterien="", wunschtermin=None, aufwaende=())
    kennung = speicher.vorhaben_anlegen(ORG, entwurf, person(speicher, "Milo").id, T).id
    p = c("Milo").get(f"/v1/projekte/{kennung}").json()
    assert (p["projektleitung"], p["darf_fuehren"]) == ({"id": None, "name": None}, False)


def test_schreibende_wege_liefern_das_ergebnis(c, speicher):
    paket = ein_it_paket(c)
    erledigt = c("Ilja").put(f"/v1/arbeitspakete/{paket}/stand", json={"stand": "erledigt"}).json()
    assert (erledigt["id"], erledigt["stand"], erledigt["erledigt_von"], erledigt["erledigt_am"]) == (
        paket, "erledigt", "Ilja", SPAETER.isoformat())
    neu = c("Ida").post(f"/v1/anteile/{eigener_anteil(c, 'Ida')}/arbeitspakete",
                        json={"titel": "Nachtest", "aufwand_pt": 4})
    assert neu.status_code == 201
    assert neu.json() == {"id": neu.json()["id"], "titel": "Nachtest", "aufwand_pt": 4, "stand": "offen",
                          "erledigt_von": None, "erledigt_am": None}
    anteil = c("Mara").post(f"/v1/projekte/{newsletter(c)}/anteile",
                            json={"abteilung_id": abteilung_von(speicher, "Kemal"),
                                  "start_monat": "2026-12", "end_monat": "2027-01"}).json()
    assert anteil == {"id": anteil["id"], "abteilung": {"id": abteilung_von(speicher, "Kemal"), "name": "Kundenservice"},
                      "prozent": 0, "erledigt_pt": 0, "gesamt_pt": 0, "geplant": False, "eigen": False,
                      "start_monat": "2026-12", "end_monat": "2027-01", "zuletzt": None}


# --- Falsche Ruempfe und Fehler aus dem Speicher ----------------------------------------------
@pytest.mark.parametrize("weg, methode, rumpf", [
    ("stand", "put", {"stand": "fertig"}),
    ("stand", "put", {}),
    ("aufwand", "put", {"aufwand_pt": "5"}),
    ("aufwand", "put", {"aufwand_pt": True}),
    ("aufwand", "put", {"aufwand_pt": 5, "prozent": 10}),
])
def test_falscher_rumpf_ist_422_mit_fehler(c, weg, methode, rumpf):
    antwort = getattr(c("Ida"), methode)(f"/v1/arbeitspakete/{ein_it_paket(c)}/{weg}", json=rumpf)
    assert antwort.status_code == 422
    assert set(antwort.json()) == {"fehler"}


def test_ungueltige_werte_aus_dem_speicher_sind_422(c, speicher):
    anteil = eigener_anteil(c, "Ida")
    for rumpf in ({"titel": "  ", "aufwand_pt": 2}, {"titel": "x", "aufwand_pt": 0}):
        antwort = c("Ida").post(f"/v1/anteile/{anteil}/arbeitspakete", json=rumpf)
        assert antwort.status_code == 422
        assert set(antwort.json()) == {"fehler"}
    falsch = {"abteilung_id": abteilung_von(speicher, "Kemal"), "start_monat": "2027-02", "end_monat": "2027-01"}
    assert c("Mara").post(f"/v1/projekte/{newsletter(c)}/anteile", json=falsch).status_code == 422


@pytest.mark.parametrize("start, ende", [("2026-12", "9999-12"), ("1999-12", "2027-01"), ("2026-12", "2100-01")])
def test_anteil_ausserhalb_2000_bis_2099_ist_422(c, speicher, start, ende):
    # Ein Anteil bis 9999-12 mit offenem Paket liess jede Lesung von Portfolio und Rangfolge haengen.
    neu = {"abteilung_id": abteilung_von(speicher, "Kemal"), "start_monat": start, "end_monat": ende}
    antwort = c("Mara").post(f"/v1/projekte/{newsletter(c)}/anteile", json=neu)
    assert antwort.status_code == 422
    assert antwort.json() == {"fehler": "Monat muss JJJJ-MM sein, Jahr 2000 bis 2099."}
    assert [a["abteilung"]["name"] for a in c("Mara").get(f"/v1/projekte/{newsletter(c)}").json()["anteile"]
            if a["abteilung"]["name"] == "Kundenservice"] == []


def test_anteil_an_den_grenzen_2000_und_2099(c, speicher):
    neu = {"abteilung_id": abteilung_von(speicher, "Kemal"), "start_monat": "2000-01", "end_monat": "2099-12"}
    antwort = c("Mara").post(f"/v1/projekte/{newsletter(c)}/anteile", json=neu)
    assert antwort.status_code == 201, antwort.text
    assert (antwort.json()["start_monat"], antwort.json()["end_monat"]) == ("2000-01", "2099-12")


def test_unerwarteter_fehler_verraet_nichts(speicher, ilja):
    class Kaputt:
        def __getattr__(self, name):
            raise RuntimeError("geheime Einzelheit")

    client = TestClient(app_bauen(Kaputt(), lambda r: Angemeldet(ORG, ilja, "member:ilja")),
                        raise_server_exceptions=False)
    antwort = client.get("/v1/abteilungen")
    assert antwort.status_code == 500
    assert set(antwort.json()) == {"fehler"}
    assert "geheim" not in antwort.text


ZEILE = "Kundin Beispiel, Vertrag V-geheim-7"  # steht so in keinem Log


@pytest.mark.parametrize("als_ursache", [False, True], ids=["direkt", "als_ursache"])
def test_datenbankfehler_bringt_keine_zeile_ins_log(speicher, ilja, caplog, als_ursache):
    """Ein Fehler der Datenbank kann die Werte einer Zeile tragen (`DETAIL: Failing row contains (...)`). Ins Log kommen
    nur seine Art und sein SQLSTATE, ohne Text und ohne Traceback, auch wenn er nur die Ursache eines anderen Fehlers
    ist; und der Fehler geht nicht weiter an Starlette oder uvicorn, die ihn sonst mit Traceback noch einmal schrieben
    (der Testclient wuerfe ihn dann hier)."""
    import logging

    import psycopg

    class Kaputt:
        def __getattr__(self, name):
            db = psycopg.errors.CheckViolation("new row violates check constraint\n"
                                               f"DETAIL: Failing row contains ({ZEILE}).")
            if not als_ursache:
                raise db
            raise RuntimeError(f"weiter: {db}") from db

    client = TestClient(app_bauen(Kaputt(), lambda r: Angemeldet(ORG, ilja, "member:ilja")))
    with caplog.at_level(logging.DEBUG):
        antwort = client.get("/v1/abteilungen")
    assert antwort.status_code == 500 and set(antwort.json()) == {"fehler"} and ZEILE not in antwort.text
    zeilen = caplog.text + "".join(str(z.exc_info) + str(z.exc_text) + str(z.args) for z in caplog.records)
    assert ZEILE not in zeilen and "Failing row" not in zeilen
    assert all(z.exc_info is None for z in caplog.records)
    [zeile] = [z.getMessage() for z in caplog.records if z.name == "portfolio"]
    assert "CheckViolation" in zeile and "23514" in zeile and "/v1/abteilungen" in zeile
    assert "weiter" not in zeile


def test_anderer_unerwarteter_fehler_geht_nicht_an_den_server(speicher, ilja, caplog):
    """Auch ein anderer unerwarteter Fehler endet als 500 beim Dienst: Er steht einmal im eigenen Log (mit Traceback),
    der Server bekommt ihn nicht noch einmal."""
    import logging

    class Kaputt:
        def __getattr__(self, name):
            raise RuntimeError("kaputt")

    client = TestClient(app_bauen(Kaputt(), lambda r: Angemeldet(ORG, ilja, "member:ilja")))
    with caplog.at_level(logging.DEBUG):
        antwort = client.get("/v1/abteilungen")
    assert antwort.status_code == 500 and set(antwort.json()) == {"fehler"}
    assert [z.name for z in caplog.records if z.exc_info is not None] == ["portfolio"]


class _NeuerAnteilZwischenDenLesern:
    """Wickelt den Speicher ein. Nach dem ersten der zwei Lesezugriffe (Anteile oder Pakete) eines
    Projekts legt eine andere Anfrage einen neuen Anteil samt Paket an, bevor der zweite kommt."""

    def __init__(self, innen, abteilung_id: str, urheber_id: str) -> None:
        self._innen, self._abteilung_id, self._urheber_id = innen, abteilung_id, urheber_id
        self.scharf = False

    def __getattr__(self, name):
        return getattr(self._innen, name)

    def _dazwischen(self, org: str, projekt_id: str) -> None:
        if self.scharf:
            self.scharf = False
            neu = self._innen.anteil_anlegen(org, projekt_id, self._abteilung_id, "2026-12", "2027-01",
                                             self._urheber_id, T)
            self._innen.paket_anlegen(org, neu.id, "Nachzug", 3, self._urheber_id, T)

    def anteile(self, org: str, projekt_id: str):
        ergebnis = self._innen.anteile(org, projekt_id)
        self._dazwischen(org, projekt_id)
        return ergebnis

    def pakete(self, org: str, projekt_id: str):
        ergebnis = self._innen.pakete(org, projekt_id)
        self._dazwischen(org, projekt_id)
        return ergebnis


def test_projekt_laedt_auch_wenn_dazwischen_ein_anteil_entsteht(c, speicher):
    projekt_id = newsletter(c)
    mara = person(speicher, "Mara")
    doppel = _NeuerAnteilZwischenDenLesern(speicher, abteilung_von(speicher, "Kemal"), mara.id)
    client = TestClient(app_bauen(doppel, lambda r: Angemeldet(ORG, mara, "member:mara")),
                        raise_server_exceptions=False)
    doppel.scharf = True
    antwort = client.get(f"/v1/projekte/{projekt_id}")
    assert doppel.scharf is False  # der neue Anteil ist wirklich zwischen den Lesern entstanden
    assert antwort.status_code == 200
    assert "Kundenservice" in [a["abteilung"]["name"] for a in antwort.json()["anteile"]]


def test_kein_feld_fuer_geld():
    from spaces.portfolio import dienst
    quelltext = Path(dienst.__file__).read_text(encoding="utf-8").lower()
    for wort in ("iban", "konto", "summe", "kosten", "tagessatz"):
        assert wort not in quelltext
