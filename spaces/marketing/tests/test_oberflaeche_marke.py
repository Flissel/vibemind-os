"""Die Marketing-Oberflaeche nimmt die Marke aus dem Einlass (Welle 1b, Aufgabe 2).

Schickt die App den Kopf `X-VibeMind-Organisation` oder steht der Einlass auf `scharf`, gilt die Marke, die der
Einlass festlegt (`einlass.organisation_der_anfrage`): fest, ohne Umschalter, das Cookie `mk_firma` zaehlt nicht.
Ohne Kopf auf `aus` und `melden` bleibt alles wie bisher (Cookie und Umschalter). Eine Marke, die die Auskunft nicht
erlaubt, und ein ungueltiger Kopf geben 403, nie still die eingestellte.

Ohne Datenbank und ohne Netz: daten.* ist die Attrappe aus test_oberflaeche, die Auskunft des Zugangsdienstes eine
Funktion. Alle Marken und Werte sind erfunden (vibemind, markeb, acme, example.invalid).
"""
from __future__ import annotations

import json

import pytest
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import daten, huelle
from spaces.marketing.tests.test_oberflaeche import H, KEY, a  # noqa: F401 - Fixtures
from spaces.zugang import einlass

SEITE = "/oberflaeche/newsletter"
PROBE = "/oberflaeche/probe"
KOPF = einlass.KOPF_ORGANISATION
UEBER = "acme"                 # die uebergeordnete Organisation
ADA = "anmeldung-ada"          # Mitglied mit dem Bereich marketing
FIRMEN = [{"id": "vibemind", "name": "VibeMind", "aktiv": True, "einrichtung": None},
          {"id": "markeb", "name": "Marke B", "aktiv": True, "einrichtung": None}]
UMSCHALTER = f'action="{huelle.PFAD}/firma"'


class Auskunft:
    """Nachgestellte Auskunft: ADA hat den Bereich marketing, aber nur fuer die Marken in `erlaubt`."""

    def __init__(self, erlaubt: set[str]) -> None:
        self.erlaubt = erlaubt
        self.gefragt: list[str] = []

    def __call__(self, _adresse: str, organisation: str, wert: str):
        self.gefragt.append(organisation)
        if wert != ADA:
            return 401, b"{}"
        if organisation not in self.erlaubt:
            return 403, b"{}"
        return 200, json.dumps({"organization": {"id": "o", "slug": organisation, "ueber": UEBER},
                                "subject": {"kind": "member", "id": "m"},
                                "access": {"blocked": None, "spaces": ["marketing"]}}).encode()


@pytest.fixture(autouse=True)
def _einlass_zuruecksetzen():
    yield
    huelle.einlass_setzen(None)


def stufe(name: str, erlaubt: set[str] | None = None, organisation: str = "vibemind") -> Auskunft:
    auskunft = Auskunft(erlaubt if erlaubt is not None else {"vibemind"})
    e = einlass.Einstellungen("marketing", name, "https://zugang.example.invalid", organisation, UEBER)
    huelle.einlass_setzen(einlass.Einlass(e, holen=auskunft, melder=lambda _zeile: None))
    return auskunft


@pytest.fixture
def kontexte() -> list:
    return []


@pytest.fixture
def c(a, kontexte):
    """Die Oberflaeche und dazu eine Probeseite, die den Kontext festhaelt (gleiche Huelle wie jede Seite)."""
    a.firmen = list(FIRMEN)

    async def bauen(k):
        kontexte.append(k)
        return "Probe", "<p>Probe</p>"

    probe = APIRouter(prefix=huelle.PFAD, dependencies=[Depends(huelle.zugang_vorab)])
    probe.add_api_route("/probe", huelle.seiten_route("/probe", bauen), methods=["GET"])
    app = FastAPI()
    app.include_router(oberflaeche.router)
    app.include_router(probe)
    return TestClient(app)


def anmeldung(marke: str | None = None, wert: str = ADA) -> dict:
    kopfzeilen = {"Authorization": f"Bearer {wert}"}
    if marke is not None:
        kopfzeilen[KOPF] = marke
    return kopfzeilen


def schluessel(marke: str | None = None) -> dict:
    return anmeldung(marke, KEY)


def gelesen(a, name: str) -> list:
    return [x[1] for x in a.aufrufe if x[0] == name]


def test_kopf_markeb_erlaubt_zeigt_markeb(c, a, kontexte):
    stufe("melden", {"vibemind", "markeb"})
    r = c.get(PROBE, headers=anmeldung("markeb"))
    assert r.status_code == 200, r.text
    k = kontexte[-1]
    assert k.firma == "markeb" and k.fest
    assert [f["id"] for f in k.firmen] == ["markeb"]
    assert UMSCHALTER not in r.text
    # eine echte Seite liest nur die Daten der Marke aus dem Kopf
    r = c.get(SEITE, headers=anmeldung("markeb"))
    assert r.status_code == 200, r.text
    assert gelesen(a, "newsletter") == ["markeb"]
    assert UMSCHALTER not in r.text


def test_cookie_zaehlt_nicht_bei_kopf(c, a, kontexte):
    stufe("melden", {"vibemind", "markeb"})
    c.cookies.set(huelle.COOKIE_FIRMA, "vibemind")
    r = c.get(PROBE, headers=anmeldung("markeb"))
    assert r.status_code == 200, r.text
    assert kontexte[-1].firma == "markeb" and kontexte[-1].fest
    c.get(SEITE, headers=anmeldung("markeb"))
    assert gelesen(a, "newsletter") == ["markeb"]


def test_kopf_fremd_ohne_erlaubnis_403(c, a):
    """Auf melden mit dem festen Schluessel (bisheriger Weg): der Einlass laesst ein, aber nur fuer die eingestellte
    Marke. Mit einer Anmeldung ohne Erlaubnis fuer markeb lehnt schon der Einlass ab (auf melden 401, siehe
    test_scharf_kopf_fremd_mit_anmeldung_403 fuer scharf)."""
    stufe("melden", {"vibemind"})
    kopfzeilen = schluessel("markeb")
    assert c.get(SEITE, headers=kopfzeilen).status_code == 403
    r = c.post(f"{huelle.PFAD}/sprache", headers=kopfzeilen,
               data={"csrf": huelle.csrf_marke(), "sprache": "en"}, follow_redirects=False)
    assert r.status_code == 403 and "set-cookie" not in r.headers
    r = c.post(f"{huelle.PFAD}/plan/anlegen", headers=kopfzeilen,
               data={"csrf": huelle.csrf_marke(), "datum": "2026-12-20", "art": "newsletter", "titel": "x"},
               follow_redirects=False)
    assert r.status_code == 403
    assert c.get(f"{huelle.PFAD}/chat.json", headers=kopfzeilen).status_code == 403
    assert c.get(SEITE, headers=anmeldung("markeb")).status_code == 401
    assert a.aufrufe == [], "abgelehnt liest keine Daten"


def test_scharf_kopf_fremd_mit_anmeldung_403(c, a):
    stufe("scharf", {"vibemind"})
    assert c.get(SEITE, headers=anmeldung("markeb")).status_code == 403
    assert c.get(f"{huelle.PFAD}/chat.json", headers=anmeldung("markeb")).status_code == 403
    assert a.aufrufe == []


def test_stufe_aus_kopf_fremd_403(c, a):
    auskunft = stufe("aus")
    assert c.get(SEITE, headers=schluessel("markeb")).status_code == 403
    assert c.get(f"{huelle.PFAD}/chat.json", headers=schluessel("markeb")).status_code == 403
    assert auskunft.gefragt == [] and a.aufrufe == []


def test_stufe_aus_kopf_eingestellt_ok(c, a, kontexte):
    auskunft = stufe("aus")
    c.cookies.set(huelle.COOKIE_FIRMA, "markeb")
    r = c.get(PROBE, headers=schluessel("vibemind"))
    assert r.status_code == 200, r.text
    assert kontexte[-1].firma == "vibemind" and kontexte[-1].fest
    assert UMSCHALTER not in r.text
    assert auskunft.gefragt == []


def test_ohne_kopf_wie_bisher(c, a, kontexte):
    stufe("melden", {"vibemind", "markeb"})
    c.cookies.set(huelle.COOKIE_FIRMA, "markeb")
    for kopfzeilen in (anmeldung(), schluessel()):
        r = c.get(PROBE, headers=kopfzeilen)
        assert r.status_code == 200, r.text
        k = kontexte[-1]
        assert k.firma == "markeb" and not k.fest
        assert [f["id"] for f in k.firmen] == ["vibemind", "markeb"]
        assert UMSCHALTER in r.text
    # auf aus ebenso
    stufe("aus")
    r = c.get(PROBE, headers=schluessel())
    assert r.status_code == 200 and kontexte[-1].firma == "markeb" and not kontexte[-1].fest
    assert UMSCHALTER in r.text


def test_scharf_ohne_kopf_eingestellte_marke_fest(c, a, kontexte):
    stufe("scharf", {"vibemind", "markeb"})
    c.cookies.set(huelle.COOKIE_FIRMA, "markeb")
    r = c.get(PROBE, headers=anmeldung())
    assert r.status_code == 200, r.text
    assert kontexte[-1].firma == "vibemind" and kontexte[-1].fest
    assert UMSCHALTER not in r.text


@pytest.mark.parametrize("name", ["aus", "melden", "scharf"])
def test_ungueltiger_kopf_403(c, a, name):
    stufe(name, {"vibemind", "markeb"})
    kopfzeilen = anmeldung("marke_b") if name == "scharf" else schluessel("marke_b")
    assert c.get(SEITE, headers=kopfzeilen).status_code == 403
    assert a.aufrufe == []


def test_firma_setzen_bei_fest_404(c, a):
    stufe("melden", {"vibemind", "markeb"})
    for kopfzeilen in (anmeldung("markeb"), schluessel("vibemind")):
        r = c.post(f"{huelle.PFAD}/firma", headers=kopfzeilen,
                   data={"csrf": huelle.csrf_marke(), "firma": "vibemind", "zurueck": SEITE},
                   follow_redirects=False)
        assert r.status_code == 404, r.text
        assert "set-cookie" not in r.headers
    # ohne Kopf waehlt der Umschalter wie bisher
    r = c.post(f"{huelle.PFAD}/firma", headers=schluessel(),
               data={"csrf": huelle.csrf_marke(), "firma": "markeb", "zurueck": SEITE}, follow_redirects=False)
    assert r.status_code == 303 and huelle.COOKIE_FIRMA in r.headers.get("set-cookie", "")


def test_eingestellte_leer_gilt_vibemind(c, a, kontexte, monkeypatch):
    monkeypatch.setenv("VIBEMIND_ZUGANG_ORGANISATION", "")
    monkeypatch.setenv("VIBEMIND_ZUGANG_STUFE_MARKETING", "melden")
    monkeypatch.setenv("VIBEMIND_ZUGANG_URL", "https://zugang.example.invalid")
    huelle.einlass_setzen(None)
    assert huelle._einlass().einstellungen.organisation == ""
    r = c.get(PROBE, headers=schluessel("vibemind"))
    assert r.status_code == 200, r.text
    assert kontexte[-1].firma == "vibemind" and kontexte[-1].fest
    assert c.get(SEITE, headers=schluessel("markeb")).status_code == 403


def test_feste_marke_ohne_aktive_zeile_abgeschaltet(c, a, kontexte):
    """Aufgabe 3: eine ruhende Zeile ohne Einrichtung ist abgeschaltet (409, kein Formular), nie keine_firma."""
    stufe("melden", {"vibemind", "markeb"})
    a.firmen = [FIRMEN[0], {**FIRMEN[1], "aktiv": False}]
    r = c.get(PROBE, headers=anmeldung("markeb"))
    assert r.status_code == 409
    assert huelle.ABGESCHALTET in r.text and "<form" not in r.text
    assert kontexte == [] and UMSCHALTER not in r.text
    r = c.post(f"{huelle.PFAD}/plan/anlegen", headers=anmeldung("markeb"),
               data={"csrf": huelle.csrf_marke(), "datum": "2026-12-20", "art": "newsletter", "titel": "x"},
               follow_redirects=False)
    assert r.status_code == 409 and huelle.ABGESCHALTET in r.text


def test_firma_der_anfrage_und_zugang_am_request(c, a):
    """Die Schnittstelle fuer die naechsten Aufgaben: FirmaWahl und request.state.zugang = (status, organisation)."""
    stufe("melden", {"vibemind", "markeb"})
    gesehen: list = []

    async def zeigen(request: Request):
        wahl = await huelle.firma_der_anfrage(request)
        gesehen.append((request.state.zugang, wahl))
        return huelle.fehlerseite("de", 200, "ok", "ok")

    probe = APIRouter(prefix=huelle.PFAD, dependencies=[Depends(huelle.zugang_vorab)])
    probe.add_api_route("/wahl", zeigen, methods=["GET"])
    app = FastAPI()
    app.include_router(probe)
    d = TestClient(app)
    d.get(f"{huelle.PFAD}/wahl", headers=anmeldung("markeb"))
    d.get(f"{huelle.PFAD}/wahl", headers=schluessel())
    (zugang_fest, fest), (zugang_frei, frei) = gesehen
    assert zugang_fest == (None, "markeb")
    assert fest == huelle.FirmaWahl("markeb", True, FIRMEN[1])
    assert zugang_frei == (None, None)
    assert frei == huelle.FirmaWahl("vibemind", False, FIRMEN[0])


def test_chat_leiste_folgt_kopf(c, a, monkeypatch):
    stufe("melden", {"vibemind", "markeb"})
    gelesen_von: list = []
    monkeypatch.setattr(daten, "chat_verlauf", lambda m, n: gelesen_von.append(m) or [])
    c.cookies.set(huelle.COOKIE_FIRMA, "vibemind")
    r = c.get(f"{huelle.PFAD}/chat.json", headers=anmeldung("markeb"))
    assert r.status_code == 200, r.text
    assert gelesen_von == ["markeb"]
    # ohne Kopf wie bisher das Cookie
    r = c.get(f"{huelle.PFAD}/chat.json", headers=schluessel())
    assert r.status_code == 200 and gelesen_von == ["markeb", "vibemind"]


def test_start_warnt_bei_unterstrich(monkeypatch, caplog):
    warnungen = oberflaeche.mandanten_warnungen([{"id": "marke_b"}, {"id": "vibemind"}, {"id": "markeb"}])
    assert len(warnungen) == 1 and "marke_b" in warnungen[0]
    assert warnungen[0] == "Marke marke_b kann keine Organisation werden"
    assert oberflaeche.mandanten_warnungen([{"id": "vibemind"}, {"name": "ohne"}, "kaputt"]) == []
    # die Pruefung beim Start liest die Liste ueber daten.firmen (hier eine Attrappe) und schreibt je Zeile eine Warnung
    monkeypatch.setattr(daten, "firmen", lambda: [{"id": "marke_b"}, {"id": "markeb"}])
    with caplog.at_level("WARNING", logger=oberflaeche.__name__):
        oberflaeche.marken_kurznamen_pruefen()
    assert [r.getMessage() for r in caplog.records if "Organisation" in r.getMessage()] == [
        "Marke marke_b kann keine Organisation werden"]

    def kaputt():
        raise daten.DatenFehler("nicht_erreichbar")

    monkeypatch.setattr(daten, "firmen", kaputt)
    oberflaeche.marken_kurznamen_pruefen()                # nie ein Abbruch


def test_start_hook_haengt_an_marketing_api():
    """Der Hook haengt am Router der Oberflaeche; marketing-api (server.app) bindet ihn beim Einbinden ein. Gerufen
    wird er hier nicht: der Test fragt nie die Datenbank."""
    from spaces.marketing.api import server
    assert oberflaeche._beim_start in oberflaeche.router.on_startup
    assert oberflaeche._beim_start in server.app.router.on_startup
