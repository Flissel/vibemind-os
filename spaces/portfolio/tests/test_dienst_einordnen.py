"""Tests fuer Anwaerter und Einordnung: wer neu kommt, meldet sich, die Geschaeftsfuehrung ordnet ein.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Der Zugangsdienst liefert nur eine Kennung
(`member:<id>`); hier sagt sie der Kopf `X-Kennung`, und `wer` sucht das Mitglied dazu wie im Betrieb ueber
`mitglied_zu_kennung`. Wer noch nicht eingeordnet ist, bekommt auf jedem Weg ausser `/v1/ich` und
`/v1/ich/melden` 403 mit dem Satz "Die Geschaeftsfuehrung ordnet dich noch ein." Rechte liest der Dienst je
Anfrage frisch aus dem Speicher: Ein Wechsel von Abteilung oder Stufe wirkt in der naechsten Anfrage.
"""
from __future__ import annotations

import json
import warnings
from datetime import timedelta

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.routing import APIRoute
    from fastapi.testclient import TestClient

from spaces.portfolio import rechte
from spaces.portfolio.beispiel import BeispielPruefer
from spaces.portfolio.dienst import Angemeldet, Eingeordnet, NichtAngemeldet, app_bauen
from spaces.portfolio.gespraech import BeispielFuehrer
from spaces.portfolio.modell import NULLZEICHEN, Anwaerter, Mitglied
from spaces.portfolio.plan import BeispielPlaner
from spaces.portfolio.speicher import Doppelt, Gesperrt, NichtGefunden, Ungueltig
from spaces.portfolio.tests.hilfen import ORG, T, firma, kennung, speicher_fixture
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.portfolio.tests.hilfen import zeichen  # noqa: F401  (Fixture)

KOPF = "X-Kennung"
FREMD = "andere"
NEU = "member:neu-1"
EINORDNEN_SATZ = "Die Geschäftsführung ordnet dich noch ein."
GRUND = "Gehört nicht zur Firma."
SPAETER = T + timedelta(hours=1)


class Uhr:
    def __init__(self) -> None:
        self.jetzt = T

    def __call__(self):
        return self.jetzt


def zugang(name: str) -> str:
    """Die Kennung des Zugangsdienstes fuer eine Person der Firma aus hilfen.py."""
    return f"member:{name.lower()}"


def _wer(s):
    def wer(request):
        k = request.headers.get(KOPF)
        if not k:
            raise NichtAngemeldet()
        return Angemeldet(ORG, s.mitglied_zu_kennung(ORG, k), k)
    return wer


speicher = speicher_fixture()


@pytest.fixture
def s(speicher):
    return firma(speicher)


@pytest.fixture
def uhr():
    return Uhr()


@pytest.fixture
def app(s, uhr):
    return app_bauen(s, _wer(s), uhr=uhr, pruefer=BeispielPruefer(), fuehrer=BeispielFuehrer(),
                     planer=BeispielPlaner())


@pytest.fixture
def c(app):
    clients: dict[str, TestClient] = {}

    def client(wer: str) -> TestClient:
        """Ein Client als Person der Firma (Name) oder mit einer rohen Kennung (`member:...`)."""
        if wer not in clients:
            clients[wer] = TestClient(app, headers={KOPF: wer if wer.startswith("member:") else zugang(wer)},
                                      raise_server_exceptions=False)
        return clients[wer]
    return client


def gesa(s):
    return kennung(s, "Gesa")


def gemeldet(s, k=NEU, name="Ole", jetzt=T) -> Anwaerter:
    return s.anwaerter_melden(ORG, k, name, jetzt)


def eintraege(s, org=ORG):
    return [(e.art, e.alt, e.neu, e.urheber_id) for e in s.org_verlauf(org)]


# --- Modell und Rechte -----------------------------------------------------------------------
def test_mitglied_hat_eine_zugangskennung():
    assert Mitglied("m", "M", "a", "mitarbeit").zugang_kennung is None
    assert Mitglied("m", "M", "a", "mitarbeit", "member:m").zugang_kennung == "member:m"


def test_recht_einordnen_nur_geschaeftsfuehrung():
    for stufe, darf in (("mitarbeit", False), ("leitung", False), ("geschaeftsfuehrung", True)):
        assert rechte.darf_einordnen(Mitglied("m", "M", "a", stufe)) is darf


# --- Speicher: melden --------------------------------------------------------------------------
def test_melden_macht_einen_anwaerter(s):
    a = gemeldet(s, name="  Ole  ")
    assert (a.kennung, a.name, a.gemeldet_am) == (NEU, "Ole", T)
    assert s.anwaerter(ORG) == [a]
    assert s.mitglied_zu_kennung(ORG, NEU) is None
    assert s.anwaerter(FREMD) == []
    assert eintraege(s) == [("anwaerter_gemeldet", "", "Ole", "")]


@pytest.mark.parametrize("name", ["", "   ", "x" * 81, "Ole\nNeu", 5, None])
def test_melden_name_eine_zeile_bis_80(s, name):
    with pytest.raises(Ungueltig):
        gemeldet(s, name=name)
    assert s.anwaerter(ORG) == [] and s.org_verlauf(ORG) == []


def test_melden_name_80_zeichen_geht(s):
    assert gemeldet(s, name="x" * 80).name == "x" * 80


@pytest.mark.parametrize("k", ["", " member:a", "member:a\n", 5, None, "m" * 201])
def test_melden_kennung_muss_taugen(s, k):
    with pytest.raises(Ungueltig):
        gemeldet(s, k=k)


def test_melden_doppelt(s):
    gemeldet(s)
    with pytest.raises(Doppelt):
        gemeldet(s, name="Ole zwei")
    with pytest.raises(Doppelt):  # schon Mitglied
        gemeldet(s, k=zugang("Ilja"))
    assert len(s.anwaerter(ORG)) == 1


def test_melden_in_einer_organisation_die_es_nicht_gibt(s):
    with pytest.raises(NichtGefunden):
        s.anwaerter_melden("gibt-es-nicht", NEU, "Ole", T)


def test_mitglied_zu_kennung(s):
    assert s.mitglied_zu_kennung(ORG, zugang("Ida")).name == "Ida"
    assert s.mitglied_zu_kennung(FREMD, zugang("Ida")) is None
    assert s.mitglied_zu_kennung(ORG, "member:unbekannt") is None


def test_mitglied_zu_kennung_mit_unspeicherbarem_zeichen(s, zeichen):
    """Nullzeichen und einzelne Surrogate: beide Speicher geben None, keiner scheitert an der Datenbank."""
    for wert in (zugang("Ida") + zeichen, zeichen, f"member:{zeichen}ida"):
        assert s.mitglied_zu_kennung(ORG, wert) is None, repr(wert)
    assert s.mitglied_zu_kennung(ORG, zugang("Ida")).name == "Ida"


def test_mitglied_anlegen_kennung_nur_einmal(s):
    with pytest.raises(Doppelt):
        s.mitglied_anlegen(ORG, "Zweite Ida", kennung(s, "IT"), "mitarbeit", zugang_kennung=zugang("Ida"))


# --- Speicher: einordnen und ablehnen -----------------------------------------------------------
def test_einordnen(s):
    a = gemeldet(s)
    it = kennung(s, "IT")
    m = s.einordnen(ORG, a.id, it, "mitarbeit", gesa(s), SPAETER)
    assert (m.name, m.abteilung_id, m.stufe, m.zugang_kennung) == ("Ole", it, "mitarbeit", NEU)
    assert s.mitglied_zu_kennung(ORG, NEU) == m == s.mitglied(ORG, m.id)
    assert s.anwaerter(ORG) == []
    assert eintraege(s)[0] == ("eingeordnet", "", "Ole: IT, mitarbeit", gesa(s))
    with pytest.raises(NichtGefunden):  # nur einmal
        s.einordnen(ORG, a.id, it, "mitarbeit", gesa(s), SPAETER)


def test_einordnen_prueft(s):
    a = gemeldet(s)
    with pytest.raises(NichtGefunden):
        s.einordnen(ORG, "gibt-es-nicht", kennung(s, "IT"), "mitarbeit", gesa(s), T)
    with pytest.raises(NichtGefunden):
        s.einordnen(ORG, a.id, "gibt-es-nicht", "mitarbeit", gesa(s), T)
    with pytest.raises(NichtGefunden):
        s.einordnen(FREMD, a.id, kennung(s, "IT"), "mitarbeit", gesa(s), T)
    with pytest.raises(Ungueltig):
        s.einordnen(ORG, a.id, kennung(s, "IT"), "chef", gesa(s), T)
    assert s.anwaerter(ORG) == [a] and len(s.org_verlauf(ORG)) == 1


def test_einordnen_wenn_die_kennung_inzwischen_mitglied_ist(s, c):
    a = gemeldet(s)
    s.mitglied_anlegen(ORG, "Ole", kennung(s, "IT"), "mitarbeit", zugang_kennung=NEU)  # auf anderem Weg
    with pytest.raises(Doppelt):
        s.einordnen(ORG, a.id, kennung(s, "IT"), "leitung", gesa(s), T)
    assert s.anwaerter(ORG) == [a] and len(s.mitglieder(ORG)) == 8 and len(s.org_verlauf(ORG)) == 1
    antwort = c("Gesa").post(f"/v1/anwaerter/{a.id}/einordnen", json={"abteilung_id": kennung(s, "IT"),
                                                                     "stufe": "leitung"})
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": "Diese Anmeldung gehört schon zu einem Mitglied."}


def test_ablehnen_und_24_stunden_sperre(s):
    a = gemeldet(s)
    with pytest.raises(Ungueltig):
        s.anwaerter_ablehnen(ORG, a.id, "  ", gesa(s), T)
    with pytest.raises(Ungueltig):
        s.anwaerter_ablehnen(ORG, a.id, "x" * 1001, gesa(s), T)
    s.anwaerter_ablehnen(ORG, a.id, GRUND, gesa(s), T)
    assert s.anwaerter(ORG) == []
    assert eintraege(s)[0] == ("anwaerter_abgelehnt", "Ole", GRUND, gesa(s))
    with pytest.raises(NichtGefunden):
        s.anwaerter_ablehnen(ORG, a.id, GRUND, gesa(s), T)
    for spaeter in (T, T + timedelta(hours=23, minutes=59)):
        with pytest.raises(Gesperrt) as f:
            gemeldet(s, jetzt=spaeter)
        assert f.value.grund == "abgelehnt"
    assert gemeldet(s, jetzt=T + timedelta(hours=24)).kennung == NEU


# --- Speicher: Einordnung aendern, letzte Geschaeftsfuehrung ------------------------------------
def test_einordnung_aendern(s):
    ilja = kennung(s, "Ilja")
    neu = s.einordnung_aendern(ORG, ilja, kennung(s, "Marketing"), "leitung", gesa(s), T)
    assert (neu.abteilung_id, neu.stufe, neu.name) == (kennung(s, "Marketing"), "leitung", "Ilja")
    assert s.mitglied(ORG, ilja) == neu
    assert eintraege(s) == [("einordnung_geaendert", "Ilja: IT, mitarbeit", "Ilja: Marketing, leitung", gesa(s))]
    with pytest.raises(Ungueltig):  # nichts geaendert
        s.einordnung_aendern(ORG, ilja, kennung(s, "Marketing"), "leitung", gesa(s), T)
    with pytest.raises(NichtGefunden):
        s.einordnung_aendern(ORG, ilja, "gibt-es-nicht", "leitung", gesa(s), T)
    with pytest.raises(NichtGefunden):
        s.einordnung_aendern(FREMD, ilja, kennung(s, "IT"), "leitung", gesa(s), T)
    with pytest.raises(Ungueltig):
        s.einordnung_aendern(ORG, ilja, kennung(s, "IT"), "chef", gesa(s), T)


def test_letzte_geschaeftsfuehrung_bleibt(s):
    with pytest.raises(Gesperrt) as f:
        s.einordnung_aendern(ORG, gesa(s), kennung(s, "IT"), "leitung", gesa(s), T)
    assert f.value.grund == "letzte_geschaeftsfuehrung"
    assert s.mitglied(ORG, gesa(s)).stufe == "geschaeftsfuehrung" and s.org_verlauf(ORG) == []
    # Die Abteilung wechseln darf sie, die Stufe bleibt.
    assert s.einordnung_aendern(ORG, gesa(s), kennung(s, "Marketing"), "geschaeftsfuehrung", gesa(s), T).stufe \
        == "geschaeftsfuehrung"
    # Mit einer zweiten Geschaeftsfuehrung geht es.
    s.einordnung_aendern(ORG, kennung(s, "Ida"), kennung(s, "IT"), "geschaeftsfuehrung", gesa(s), T)
    assert s.einordnung_aendern(ORG, gesa(s), kennung(s, "IT"), "leitung", gesa(s), T).stufe == "leitung"
    with pytest.raises(Gesperrt):  # jetzt ist Ida die letzte
        s.einordnung_aendern(ORG, kennung(s, "Ida"), kennung(s, "IT"), "mitarbeit", kennung(s, "Ida"), T)


# --- Speicher: die erste Geschaeftsfuehrung ----------------------------------------------------
def test_erste_geschaeftsfuehrung_nur_einmal(speicher):
    s = speicher
    m = s.erste_geschaeftsfuehrung("neu", "member:gf", "Greta", "Betrieb", T)
    assert (m.name, m.stufe, m.zugang_kennung) == ("Greta", "geschaeftsfuehrung", "member:gf")
    assert [a.name for a in s.abteilungen("neu")] == ["Betrieb"] and s.abteilungen("neu")[0].id == m.abteilung_id
    assert s.mitglied_zu_kennung("neu", "member:gf") == m
    assert [(e.art, e.neu, e.urheber_id) for e in s.org_verlauf("neu")] == [
        ("erste_geschaeftsfuehrung", "Greta: Betrieb", m.id), ("abteilung_angelegt", "Betrieb", m.id)]
    with pytest.raises(Gesperrt) as f:
        s.erste_geschaeftsfuehrung("neu", "member:gf2", "Gerd", "Betrieb", T)
    assert f.value.grund == "schon_eingerichtet"
    assert len(s.mitglieder("neu")) == 1


def test_erste_geschaeftsfuehrung_nimmt_eine_bestehende_abteilung(s):
    with pytest.raises(Gesperrt):  # die Firma hat schon Mitglieder
        s.erste_geschaeftsfuehrung(ORG, "member:gf", "Greta", "IT", T)
    leer = s  # dieselbe Ablage, Organisation "neu"
    betrieb = leer.abteilung_einspielen("neu", "Betrieb")
    m =leer.erste_geschaeftsfuehrung("neu", "member:gf", "Greta", " betrieb ", T)
    assert m.abteilung_id == betrieb.id and len(leer.abteilungen("neu")) == 1
    assert [e.art for e in leer.org_verlauf("neu")] == ["erste_geschaeftsfuehrung"]


def test_erste_geschaeftsfuehrung_war_anwaerter(speicher):
    s = speicher
    s.abteilung_einspielen("neu", "Betrieb")
    s.anwaerter_melden("neu", "member:gf", "Greta", T)
    m = s.erste_geschaeftsfuehrung("neu", "member:gf", "Greta", "Betrieb", T)
    assert s.anwaerter("neu") == [] and s.mitglied_zu_kennung("neu", "member:gf") == m


@pytest.mark.parametrize("k,name,abteilung", [("", "Greta", "Betrieb"), ("member:gf", "", "Betrieb"),
                                              ("member:gf", "Greta", ""), ("member:gf", "x" * 81, "Betrieb")])
def test_erste_geschaeftsfuehrung_prueft(speicher, k, name, abteilung):
    s = speicher
    with pytest.raises(Ungueltig):
        s.erste_geschaeftsfuehrung("neu", k, name, abteilung, T)
    assert s.mitglieder("neu") == [] and s.abteilungen("neu") == []


# --- Dienst: ein Anwaerter sieht nichts ---------------------------------------------------------
def _alle_wege(app) -> list[tuple[str, str]]:
    """Jeder Weg unter /v1/ ausser /v1/ich und /v1/ich/melden: (Methode, Pfad mit "x" fuer jede Kennung)."""
    wege = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/v1/"):
            continue
        if route.path in ("/v1/ich", "/v1/ich/melden"):
            continue
        pfad = "/".join("x" if teil.startswith("{") else teil for teil in route.path.split("/"))
        wege += [(methode, pfad) for methode in sorted(route.methods)]
    return wege


def test_anwaerter_bekommt_auf_jedem_weg_403(app, c, s):
    assert c(NEU).post("/v1/ich/melden", json={"name": "Ole"}).status_code == 201
    wege = _alle_wege(app)
    gets = {pfad for methode, pfad in wege if methode == "GET"}
    assert {"/v1/abteilungen", "/v1/mitglieder", "/v1/rangfolge", "/v1/ziele", "/v1/portfolios/x",
            "/v1/projekte/x", "/v1/eingang", "/v1/anwaerter"} <= gets
    for methode, pfad in wege:
        antwort = c(NEU).request(methode, pfad, json={})
        assert antwort.status_code == 403, (methode, pfad, antwort.status_code)
        assert antwort.json() == {"fehler": EINORDNEN_SATZ, "anwaerter": True}, (methode, pfad)
    # Ohne Meldung genauso, nur `anwaerter` ist falsch.
    for methode, pfad in wege:
        antwort = c("member:noch-nie").request(methode, pfad, json={})
        assert antwort.status_code == 403, (methode, pfad)
        assert antwort.json() == {"fehler": EINORDNEN_SATZ, "anwaerter": False}
    assert len(s.anwaerter(ORG)) == 1


def test_wege_bekommen_eine_eingeordnete_anmeldung(app):
    """Jeder Weg hinter `angemeldet` bekommt `Eingeordnet` (Mitglied nie None); nur /v1/ich* die `Angemeldet`."""
    typen = {}
    for route in app.routes:
        if isinstance(route, APIRoute) and route.path.startswith("/v1/"):
            for abhaengig in route.dependant.dependencies:
                typen[(route.path, tuple(sorted(route.methods)))] = abhaengig.call.__annotations__["return"]
    assert {k: v for k, v in typen.items() if v != "Eingeordnet"} == {
        ("/v1/ich", ("GET",)): "Angemeldet", ("/v1/ich/melden", ("POST",)): "Angemeldet"}
    assert Eingeordnet.__dataclass_fields__["mitglied"].type == "Mitglied"


def test_ich_fuer_anwaerter_und_mitglied(c, s):
    assert c(NEU).get("/v1/ich").json() == {"eingeordnet": False, "anwaerter": False, "eingerichtet": True}
    gemeldet(s)
    assert c(NEU).get("/v1/ich").json() == {"eingeordnet": False, "anwaerter": True, "eingerichtet": True}
    ida = c("Ida").get("/v1/ich").json()
    assert ida == {"eingeordnet": True, "anwaerter": False, "eingerichtet": True,
                   "mitglied": {"id": kennung(s, "Ida"), "name": "Ida", "stufe": "leitung",
                                "abteilung": {"id": kennung(s, "IT"), "name": "IT"}}}


def test_melden_ueber_den_dienst(c, s, zeichen):
    for rumpf in ({"name": ""}, {"name": "   "}, {"name": "x" * 81}, {}, {"name": 5},
                  {"name": "Ole", "stufe": "leitung"}):
        antwort = c(NEU).post("/v1/ich/melden", json=rumpf)
        assert antwort.status_code == 422, rumpf
        assert set(antwort.json()) == {"fehler"}
    # Ein Nullzeichen oder einzelnes Surrogat weisen beide Speicher ab (Postgres speichert keins): 422 statt 500.
    antwort = c(NEU).post("/v1/ich/melden", content=json.dumps({"name": f"A{zeichen}"}),
                          headers={"content-type": "application/json"})
    assert antwort.status_code == 422 and antwort.json() == {"fehler": f"{NULLZEICHEN}."}
    assert s.anwaerter(ORG) == []
    antwort = c(NEU).post("/v1/ich/melden", json={"name": " Ole "})
    assert antwort.status_code == 201
    assert antwort.json() == {"eingeordnet": False, "anwaerter": True}
    assert [a.name for a in s.anwaerter(ORG)] == ["Ole"]
    doppelt = c(NEU).post("/v1/ich/melden", json={"name": "Ole"})
    assert doppelt.status_code == 409 and set(doppelt.json()) == {"fehler"}
    schon = c("Ilja").post("/v1/ich/melden", json={"name": "Ilja"})
    assert schon.status_code == 409 and set(schon.json()) == {"fehler"}
    assert len(s.anwaerter(ORG)) == 1


def test_ohne_anmeldung_bleibt_es_401(c):
    client = c("Ida")
    for antwort in (client.get("/v1/ich", headers={KOPF: ""}), client.post("/v1/ich/melden", json={"name": "x"},
                                                                          headers={KOPF: ""}),
                    client.get("/v1/abteilungen", headers={KOPF: ""})):
        assert antwort.status_code == 401 and set(antwort.json()) == {"fehler"}


# --- Dienst: die Geschaeftsfuehrung ordnet ein ------------------------------------------------
def test_einordnen_und_danach_sofort_sehen(c, s, uhr):
    c(NEU).post("/v1/ich/melden", json={"name": "Ole"})
    liste = c("Gesa").get("/v1/anwaerter")
    assert liste.status_code == 200
    [a] = liste.json()
    assert a == {"id": s.anwaerter(ORG)[0].id, "name": "Ole", "zugang_kennung": NEU, "gemeldet_am": T.isoformat()}
    uhr.jetzt = SPAETER
    it = kennung(s, "IT")
    antwort = c("Gesa").post(f"/v1/anwaerter/{a['id']}/einordnen", json={"abteilung_id": it, "stufe": "mitarbeit"})
    assert antwort.status_code == 200, antwort.text
    ole = s.mitglied_zu_kennung(ORG, NEU)
    assert antwort.json() == {"id": ole.id, "name": "Ole", "stufe": "mitarbeit",
                              "abteilung": {"id": it, "name": "IT"}, "zugang_kennung": NEU}
    # Die naechste Anfrage sieht schon die Seiten.
    ich = c(NEU).get("/v1/ich").json()
    assert ich["eingeordnet"] is True and ich["mitglied"]["name"] == "Ole"
    assert c(NEU).get("/v1/abteilungen").status_code == 200
    assert c(NEU).get(f"/v1/portfolios/{it}").status_code == 200
    assert c("Gesa").get("/v1/anwaerter").json() == []
    assert ("eingeordnet", "", "Ole: IT, mitarbeit") in [(e["art"], e["alt"], e["neu"])
                                                       for e in c("Gesa").get("/v1/verwaltung/verlauf").json()]


def test_einordnen_nur_die_geschaeftsfuehrung(c, s):
    a = gemeldet(s)
    it = kennung(s, "IT")
    for wer in ("Ilja", "Ida"):
        for antwort in (c(wer).get("/v1/anwaerter"),
                        c(wer).post(f"/v1/anwaerter/{a.id}/einordnen", json={"abteilung_id": it, "stufe": "leitung"}),
                        c(wer).post(f"/v1/anwaerter/{a.id}/ablehnen", json={"grund": GRUND}),
                        c(wer).post(f"/v1/mitglieder/{kennung(s, wer)}/einordnung",
                                    json={"abteilung_id": it, "stufe": "geschaeftsfuehrung"})):
            assert antwort.status_code == 403, (wer, antwort.request.url)
            assert antwort.json() == {"fehler": "Dafür fehlt die Berechtigung."}
    assert s.anwaerter(ORG) == [a] and s.mitglied(ORG, kennung(s, "Ida")).stufe == "leitung"


def test_einordnen_unbekannt_vor_dem_recht_und_falscher_rumpf(c, s):
    it = kennung(s, "IT")
    for wer in ("Ilja", "Gesa"):
        for antwort in (c(wer).post("/v1/anwaerter/gibt-es-nicht/einordnen",
                                    json={"abteilung_id": it, "stufe": "leitung"}),
                        c(wer).post("/v1/anwaerter/gibt-es-nicht/ablehnen", json={"grund": GRUND}),
                        c(wer).post("/v1/mitglieder/gibt-es-nicht/einordnung",
                                    json={"abteilung_id": it, "stufe": "leitung"})):
            assert antwort.status_code == 404, (wer, antwort.request.url)
    a = gemeldet(s)
    for rumpf in ({"abteilung_id": it, "stufe": "chef"}, {"abteilung_id": it}, {"abteilung_id": 5, "stufe": "leitung"},
                  {"abteilung_id": it, "stufe": "leitung", "name": "Ole"}):
        antwort = c("Gesa").post(f"/v1/anwaerter/{a.id}/einordnen", json=rumpf)
        assert antwort.status_code == 422, rumpf
    antwort = c("Gesa").post(f"/v1/anwaerter/{a.id}/einordnen", json={"abteilung_id": "gibt-es-nicht",
                                                                     "stufe": "leitung"})
    assert antwort.status_code == 404
    assert s.anwaerter(ORG) == [a]


def test_ablehnen_ueber_den_dienst(c, s, uhr):
    c(NEU).post("/v1/ich/melden", json={"name": "Ole"})
    a = s.anwaerter(ORG)[0]
    assert c("Gesa").post(f"/v1/anwaerter/{a.id}/ablehnen", json={"grund": ""}).status_code == 422
    antwort = c("Gesa").post(f"/v1/anwaerter/{a.id}/ablehnen", json={"grund": GRUND})
    assert antwort.status_code == 200 and antwort.json() == {"id": a.id, "name": "Ole", "abgelehnt": True}
    assert c(NEU).get("/v1/ich").json() == {"eingeordnet": False, "anwaerter": False, "eingerichtet": True}
    uhr.jetzt = T + timedelta(hours=23)
    gesperrt = c(NEU).post("/v1/ich/melden", json={"name": "Ole"})
    assert gesperrt.status_code == 409
    assert gesperrt.json() == {"fehler": "Deine Meldung wurde abgelehnt. Neu melden kannst du dich erst "
                                         "24 Stunden danach."}
    uhr.jetzt = T + timedelta(hours=24)
    assert c(NEU).post("/v1/ich/melden", json={"name": "Ole"}).status_code == 201


def test_wechsel_der_abteilung_wirkt_in_der_naechsten_anfrage(c, s):
    # Ein Projekt, an dem nur IT einen Anteil hat: Ilja (IT) ist beteiligt und sieht den Verlauf.
    ida, it = kennung(s, "Ida"), kennung(s, "IT")
    p = s.projekt_anlegen(ORG, "Neues Netz", "intern", "IT", ida, ida, T)
    s.anteil_anlegen(ORG, p.id, it, "2027-01", "2027-02", ida, T)
    assert "verlauf" in c("Ilja").get(f"/v1/projekte/{p.id}").json()
    antwort = c("Gesa").post(f"/v1/mitglieder/{kennung(s, 'Ilja')}/einordnung",
                             json={"abteilung_id": kennung(s, "Marketing"), "stufe": "mitarbeit"})
    assert antwort.status_code == 200
    assert antwort.json()["abteilung"] == {"id": kennung(s, "Marketing"), "name": "Marketing"}
    assert "verlauf" not in c("Ilja").get(f"/v1/projekte/{p.id}").json()
    assert c("Ilja").get("/v1/ich").json()["mitglied"]["abteilung"]["name"] == "Marketing"


def test_neue_stufe_wirkt_auch_wenn_die_anmeldung_ein_altes_mitglied_traegt(s):
    """Haelt `wer` ein Mitglied von frueher (etwa aus einem Zwischenspeicher), liest der Dienst trotzdem frisch."""
    alt = s.mitglied(ORG, kennung(s, "Ilja"))
    client = TestClient(app_bauen(s, lambda r: Angemeldet(ORG, alt, zugang("Ilja"))))
    assert client.get("/v1/anwaerter").status_code == 403
    s.einordnung_aendern(ORG, alt.id, alt.abteilung_id, "geschaeftsfuehrung", gesa(s), T)
    assert client.get("/v1/anwaerter").status_code == 200
    assert client.get("/v1/ich").json()["mitglied"]["stufe"] == "geschaeftsfuehrung"


def test_letzte_geschaeftsfuehrung_ueber_den_dienst(c, s):
    weg = f"/v1/mitglieder/{gesa(s)}/einordnung"
    antwort = c("Gesa").post(weg, json={"abteilung_id": kennung(s, "IT"), "stufe": "leitung"})
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": "Die letzte Geschäftsführung kann sich nicht herabstufen. "
                                        "Ordne erst eine zweite Geschäftsführung ein."}
    zweite = c("Gesa").post(f"/v1/mitglieder/{kennung(s, 'Ida')}/einordnung",
                            json={"abteilung_id": kennung(s, "IT"), "stufe": "geschaeftsfuehrung"})
    assert zweite.status_code == 200
    assert c("Gesa").post(weg, json={"abteilung_id": kennung(s, "IT"), "stufe": "leitung"}).status_code == 200
    # Gesa ist jetzt Leitung: die Verwaltung ist fuer sie zu.
    assert c("Gesa").get("/v1/anwaerter").status_code == 403
    gleich = c("Ida").post(f"/v1/mitglieder/{kennung(s, 'Ida')}/einordnung",
                           json={"abteilung_id": kennung(s, "IT"), "stufe": "geschaeftsfuehrung"})
    assert gleich.status_code == 422


def test_mitglieder_zugangskennung_nur_fuer_die_geschaeftsfuehrung(c, s):
    gf = c("Gesa").get("/v1/mitglieder").json()
    assert {m["name"]: m["zugang_kennung"] for m in gf}["Ida"] == zugang("Ida")
    for wer in ("Ida", "Ilja"):
        liste = c(wer).get("/v1/mitglieder").json()
        assert all(set(m) == {"id", "name", "stufe", "abteilung"} for m in liste), wer
        assert "member:" not in str(liste)


def test_fremde_organisation(s):
    s.abteilung_einspielen(FREMD, "Vertrieb")
    s.mitglied_anlegen(FREMD, "Olga", s.abteilungen(FREMD)[0].id, "geschaeftsfuehrung", zugang_kennung="member:olga")
    a = gemeldet(s)

    def wer(request):
        return Angemeldet(FREMD, s.mitglied_zu_kennung(FREMD, "member:olga"), "member:olga")
    olga = TestClient(app_bauen(s, wer))
    assert olga.get("/v1/anwaerter").json() == []
    assert olga.post(f"/v1/anwaerter/{a.id}/einordnen",
                     json={"abteilung_id": s.abteilungen(FREMD)[0].id, "stufe": "mitarbeit"}).status_code == 404
    assert olga.post(f"/v1/mitglieder/{kennung(s, 'Ilja')}/einordnung",
                     json={"abteilung_id": s.abteilungen(FREMD)[0].id, "stufe": "mitarbeit"}).status_code == 404
    assert s.anwaerter(ORG) == [a]
