"""Tests fuer die zwei Wege, ueber die Sales die Abrechnung ruft (Pipeline Teil D, Aufgabe 7):
`GET /v1/sales/kontakte/{kontakt_ref}/angebote` und `POST /v1/sales/angebote/{angebot_id}/vertrag`.

Sales meldet sich mit seinem eigenen Programm-Schluessel an (`Angemeldet.sales`); es kommt nur auf diese
zwei Wege, und kein anderer kommt darauf. Auftraege (pm-claw) ist eine Attrappe. Alle Werte sind erfunden.
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from spaces.abrechnung.auftraege import AuftraegeAndereNummer, AuftraegeNichtErreichbar
from spaces.abrechnung.beispiel import MENSCH, ORG, beispiel
from spaces.abrechnung.dienst import (K4_BUDGET_S, KONTAKT_UNGUELTIG, WER_MAX, WER_UNGUELTIG, Angemeldet,
                                      NichtAngemeldet, SalesVertragEin, app_bauen, fester_kunde_von,
                                      gehoert_zu_kontakt)
from spaces.abrechnung.modell import Angebot, Aussteller, Urheber
from spaces.abrechnung.speicher import (KUNDE_STEHT_FEST, NUR_ANGENOMMENES, Gestoert, SpeicherImGedaechtnis,
                                        ZeilenEingabe)
from spaces.abrechnung.tests.hilfen import Quelle
from spaces.abrechnung.tests.test_auftraege import AuftraegeAttrappe
from spaces.abrechnung.tests.test_dienst import AU, _WER as _WER_DIENST
from spaces.abrechnung.tests.test_quellen_wege import quellen_attrappen

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
SALES_KENNUNG = "key:sales-test"
SLUG = "probe-projekt"
_WER = {**{art: _WER_DIENST[art] for art in ("mensch", "agent", "fremd")},
        "sales": Angemeldet(ORG, Urheber("Sales", "agent", SALES_KENNUNG), sales=True)}
_VERBOTEN = {"fehler": "Das ist nicht erlaubt."}
_FEHLT = {"fehler": "Angebot nicht gefunden."}
_EINTRAG = {"id", "nummer", "stand", "anzeige_stand", "summe_cent", "gueltig_bis", "gesendet_am", "projekt_ref",
            "vertrag", "unterschreibbar", "vorschlag"}
_RUMPF = {"kontakt_ref": "lead-1", "wer": "Probe Mensch", "rechnungsname": "Probe GmbH", "anschrift": "Probeweg 1",
          "mail": "probe@example.org", "steuernummer": "DE000000000"}


class Attrappe(AuftraegeAttrappe):
    """Wie in test_auftraege.py, dazu zaehlt sie, wonach die Abrechnung fuer den Vorschlag fragt."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.gefragt: list[str] = []

    def steuernummer(self, slug: str) -> str:
        self.gefragt.append(slug)
        return super().steuernummer(slug)


def _wer(request: Request) -> Angemeldet:
    wer = _WER.get(request.headers.get("x-test-wer", ""))
    if wer is None:
        raise NichtAngemeldet()
    return wer


class Welt:
    """Ein frischer Speicher aus den Beispieldaten, eine App darueber und die Attrappe von Auftraege."""

    def __init__(self, auftraege: Attrappe | None = None, mit_auftraege: bool = True,
                 seiten_offen: bool = True, firmendaten: Quelle | None = None) -> None:
        self.s: SpeicherImGedaechtnis = beispiel(T)
        self.att = auftraege if auftraege is not None else Attrappe()
        self.app = app_bauen(self.s, _wer, AU, uhr=lambda: T, seiten_offen=seiten_offen,
                             quellen=quellen_attrappen(), auftraege=self.att if mit_auftraege else None,
                             heim=ORG, firmendaten=firmendaten)

    def c(self, art: str) -> TestClient:
        return TestClient(self.app, headers={"x-test-wer": art})

    def stand(self) -> tuple:
        return (self.s.verlauf(ORG, 500), self.s.kunden(ORG), self.s.vertraege(ORG), self.s.angebote(ORG))

    def projekt(self, kontakt: str = "lead-1", stand: str = "gesendet", vor_min: int = 0, projekt: str = SLUG,
                name: str = "Probe GmbH", anschrift: str = "Probeweg 1") -> Angebot:
        """Ein Angebot an `projekt` mit dem Sales-Kontakt `kontakt`, angelegt `vor_min` Minuten vor T."""
        t = T - timedelta(minutes=vor_min)
        a = self.s.angebot_speichern(ORG, None, None, None, [ZeilenEingabe("beratung", 200)], 30, MENSCH, t,
                                     projekt_ref=projekt, kontakt_ref=kontakt)
        if stand == "entwurf":
            return a
        a = self.s.angebot_senden(ORG, a.id, a.version, None, MENSCH, t, empfaenger_name=name,
                                  empfaenger_anschrift=anschrift, aussteller=AU)
        if stand == "angenommen":
            a = self.s.angebot_entscheiden(ORG, a.id, "angenommen", "", MENSCH, t)
        return a

    def kunde_mit_kontakt(self, kontakt: str = "lead-1", steuernummer: str = "DE111111111"):
        return self.s.kunde_anlegen(ORG, "Feste Kundin GmbH", "Festweg 2", "fest@example.org", kontakt, MENSCH,
                                    T - timedelta(days=2), steuernummer)

    def an_kunde(self, kunde_id: str, kunde_version: int, vor_min: int = 0) -> Angebot:
        t = T - timedelta(minutes=vor_min)
        a = self.s.angebot_speichern(ORG, None, None, kunde_id, [ZeilenEingabe("beratung", 100)], 30, MENSCH, t)
        return self.s.angebot_senden(ORG, a.id, a.version, kunde_version, MENSCH, t, aussteller=AU)

    def liste(self, kontakt: str = "lead-1") -> list[dict]:
        r = self.c("sales").get(f"/v1/sales/kontakte/{kontakt}/angebote")
        assert r.status_code == 200, r.text
        assert set(r.json()) == {"angebote"}
        return r.json()["angebote"]

    def vertrag(self, angebot_id: str, rumpf: dict | None = None, art: str = "sales"):
        return self.c(art).post(f"/v1/sales/angebote/{angebot_id}/vertrag", json=_RUMPF if rumpf is None else rumpf)


@pytest.fixture
def w() -> Welt:
    return Welt()


# --- Grenze: Sales nur auf seine Wege, kein anderer auf diese ---------------------------------------

def _gefuellt(pfad: str) -> str:
    return pfad.replace("{", "x").replace("}", "")


def test_sales_darf_nur_sales_wege(w):
    w.projekt(stand="angenommen")
    vorher = w.stand()
    andere = [(m, r.path) for r in w.app.routes if isinstance(r, APIRoute) and r.path.startswith("/v1/")
              and not r.path.startswith("/v1/sales/") for m in r.methods]
    pfade = {p for _, p in andere}
    assert {"/v1/ich", "/v1/angebote", "/v1/angebote/{angebot_id}/vertrag", "/v1/quellen/projekte/{slug}",
            "/v1/quellen/kontakte/{kontakt_ref}", "/v1/quellen/kontakte/{kontakt_ref}/mails"} <= pfade
    for methode, pfad in andere:
        r = w.c("sales").request(methode, _gefuellt(pfad), json={})
        assert (r.status_code, r.json()) == (403, _VERBOTEN), (methode, pfad)

    zu = Welt(seiten_offen=False)
    for pfad in ("/", "/angebot", "/pflege", "/web/stil.css"):
        r = zu.c("sales").get(pfad)
        assert (r.status_code, r.json()) == (403, _VERBOTEN), pfad
        assert zu.c("mensch").get(pfad).status_code == 200, pfad
    assert w.stand() == vorher


def test_nur_sales_darf_sales_wege(w):
    a = w.projekt(stand="angenommen")
    vorher = w.stand()
    for art in ("mensch", "agent", "fremd"):
        r = w.c(art).get("/v1/sales/kontakte/lead-1/angebote")
        assert (r.status_code, r.json()) == (403, _VERBOTEN), art
        for rumpf in ({"json": _RUMPF}, {"content": b"kaputt"}, {"json": {"unbekannt": 1.5}}):
            r = w.c(art).post(f"/v1/sales/angebote/{a.id}/vertrag", **rumpf)
            assert (r.status_code, r.json()) == (403, _VERBOTEN), (art, rumpf)
    assert TestClient(w.app).get("/v1/sales/kontakte/lead-1/angebote").status_code == 401
    assert w.stand() == vorher
    assert w.att.meldungen == [] and w.att.gefragt == []


def test_sales_wege_tragen_die_handlung_sales(w):
    wege = {r.path: getattr(r.endpoint, "handlung", None) for r in w.app.routes
            if isinstance(r, APIRoute) and r.path.startswith("/v1/sales/")}
    assert wege == {"/v1/sales/kontakte/{kontakt_ref}/angebote": "sales",
                    "/v1/sales/angebote/{angebot_id}/vertrag": "sales",
                    "/v1/sales/angebote/{angebot_id}/druck": "sales"}


# --- Angebote eines Kontakts ------------------------------------------------------------------------

def test_sales_angebote_eines_kontakts(w):
    projekt = w.projekt("lead-1", "gesendet", vor_min=30)
    w.projekt("lead-1", "entwurf", vor_min=20)
    w.projekt("lead-2", "gesendet", vor_min=10, projekt="anderes-projekt")
    k = w.kunde_mit_kontakt("lead-1")
    an_kunde = w.an_kunde(k.id, k.version, vor_min=5)

    r = w.c("sales").get("/v1/sales/kontakte/lead-1/angebote")
    assert r.status_code == 200
    angebote = r.json()["angebote"]
    assert [x["id"] for x in angebote] == [an_kunde.id, projekt.id]
    assert all(set(x) == _EINTRAG for x in angebote)
    assert "zeilen" not in r.text
    assert SALES_KENNUNG not in r.text and "kennung" not in r.text
    p = angebote[1]
    assert p == {"id": projekt.id, "nummer": projekt.nummer, "stand": "gesendet", "anzeige_stand": "gesendet",
                 "summe_cent": 24000, "gueltig_bis": projekt.gueltig_bis.isoformat(),
                 "gesendet_am": projekt.gesendet_am.isoformat(), "projekt_ref": SLUG, "vertrag": None,
                 "unterschreibbar": False, "vorschlag": None}
    assert (angebote[0]["projekt_ref"], angebote[0]["unterschreibbar"]) == ("", False)
    assert w.liste("lead-3") == []


def test_sales_sieht_alle_festgeschriebenen_staende_und_den_vertrag(w):
    a = w.projekt("lead-1", "angenommen", vor_min=30)
    b = w.projekt("lead-1", "gesendet", vor_min=20)
    w.s.angebot_entscheiden(ORG, b.id, "abgelehnt", "zu teuer", MENSCH, T)
    c = w.projekt("lead-1", "gesendet", vor_min=10)
    w.s.angebot_zurueckziehen(ORG, c.id, "anders geplant", MENSCH, T)
    verworfen = w.projekt("lead-1", "entwurf", vor_min=5)
    w.s.angebot_verwerfen(ORG, verworfen.id, MENSCH, T)
    assert [(x["id"], x["stand"]) for x in w.liste()] == [(c.id, "zurueckgezogen"), (b.id, "abgelehnt"),
                                                          (a.id, "angenommen")]
    assert w.vertrag(a.id).status_code == 200
    eintrag = w.liste()[2]
    v = w.s.vertraege(ORG)[0]
    assert eintrag["vertrag"] == {"id": v.id, "unterschrieben_am": T.isoformat(), "weitergabe": "erledigt"}
    assert (eintrag["unterschreibbar"], eintrag["vorschlag"]) == (False, None)


def test_sales_vorschlag_aus_empfaenger_und_k4():
    w = Welt(Attrappe(steuer="DE000000000"))
    a = w.projekt("lead-1", "angenommen")
    eintrag = w.liste()[0]
    assert (eintrag["id"], eintrag["unterschreibbar"]) == (a.id, True)
    assert eintrag["vorschlag"] == {"kunde_steht_fest": False, "rechnungsname": "Probe GmbH",
                                    "anschrift": "Probeweg 1", "steuernummer": "DE000000000"}
    assert w.att.gefragt == [SLUG]


def test_sales_vorschlag_ohne_pm():
    for w in (Welt(Attrappe(steuer="")), Welt(mit_auftraege=False)):
        w.projekt("lead-1", "angenommen")
        assert w.liste()[0]["vorschlag"]["steuernummer"] == ""


def test_sales_vorschlag_wenn_die_steuernummer_doch_wirft():
    """`Auftraege.steuernummer` wirft nach seinem Vertrag nie; tut es doch, bleibt es ein leerer Vorschlag."""

    class Wirft(Attrappe):
        def steuernummer(self, slug: str) -> str:
            raise AuftraegeNichtErreichbar()

    w = Welt(Wirft())
    w.projekt("lead-1", "angenommen")
    assert w.liste()[0]["vorschlag"]["steuernummer"] == ""


def test_sales_vorschlag_kunde_steht_fest():
    w = Welt(Attrappe(steuer="DE000000000"))
    k = w.kunde_mit_kontakt("lead-1", "DE111111111")
    w.projekt("lead-1", "angenommen")
    assert w.liste()[0]["vorschlag"] == {"kunde_steht_fest": True, "rechnungsname": k.rechnungsname,
                                         "anschrift": k.anschrift, "steuernummer": "DE111111111"}
    assert w.att.gefragt == []


def test_sales_kontakt_ref_zu_lang(w):
    r = w.c("sales").get(f"/v1/sales/kontakte/{'x' * 101}/angebote")
    assert (r.status_code, r.json()) == (422, {"fehler": KONTAKT_UNGUELTIG})
    assert w.c("sales").get(f"/v1/sales/kontakte/{'x' * 100}/angebote").status_code == 200


# --- Vertrag unterschrieben -----------------------------------------------------------------------

def test_sales_vertrag(w):
    a = w.projekt("lead-1", "angenommen")
    r = w.vertrag(a.id)
    assert r.status_code == 200, r.text
    antwort = r.json()
    assert set(antwort) == {"vertrag", "nummer", "kunde", "weitergabe"}
    v = w.s.vertraege(ORG)[0]
    assert antwort == {"vertrag": {"id": v.id, "unterschrieben_am": T.isoformat(), "weitergabe": "erledigt"},
                       "nummer": a.nummer, "kunde": {"rechnungsname": "Probe GmbH"}, "weitergabe": "erledigt"}
    assert SALES_KENNUNG not in r.text and "kennung" not in r.text
    k = next(x for x in w.s.kunden(ORG) if x.id == v.kunde_id)
    assert (k.anschrift, k.mail, k.steuernummer, k.kontakt_ref) == ("Probeweg 1", "probe@example.org",
                                                                   "DE000000000", "lead-1")
    eintraege = list(reversed(w.s.verlauf(ORG, 500)))[-3:]
    assert [e.art for e in eintraege] == ["kunde_angelegt", "vertrag_unterschrieben", "vertrag_weitergegeben"]
    assert {e.urheber for e in eintraege} == {Urheber("Probe Mensch", "mensch", SALES_KENNUNG)}
    assert (v.weitergegeben_am, v.unterschrieben_von) == (T, Urheber("Probe Mensch", "mensch"))
    assert w.att.meldungen == [(SLUG, a.nummer)]


def test_sales_vertrag_leere_texte_gelten_als_nicht_angegeben(w):
    """Sales schickt leere Felder als "" statt null (Aufgabe 11)."""
    a = w.projekt("lead-1", "angenommen")
    r = w.vertrag(a.id, {**_RUMPF, "mail": "", "steuernummer": ""})
    assert r.status_code == 200, r.text
    k = next(x for x in w.s.kunden(ORG) if x.kontakt_ref == "lead-1")
    assert (k.rechnungsname, k.mail, k.steuernummer) == ("Probe GmbH", "", "")

    b = w.projekt("lead-2", "angenommen", projekt="anderes-projekt", anschrift="Andererweg 3")
    r = w.vertrag(b.id, {"kontakt_ref": "lead-2", "wer": "Probe Mensch", "rechnungsname": "Andere GmbH",
                         "anschrift": "  ", "mail": " ", "steuernummer": ""})
    assert r.status_code == 200, r.text
    k = next(x for x in w.s.kunden(ORG) if x.kontakt_ref == "lead-2")
    assert (k.rechnungsname, k.anschrift) == ("Andere GmbH", "Andererweg 3")

    # Steht der Kunde fest, sind leere Texte keine Rechnungsdaten.
    fest = w.kunde_mit_kontakt("lead-3")
    c = w.projekt("lead-3", "angenommen", projekt="drittes-projekt")
    r = w.vertrag(c.id, {"kontakt_ref": "lead-3", "wer": "Probe Mensch", "anschrift": "", "mail": "",
                         "steuernummer": "   "})
    assert (r.status_code, r.json()["kunde"]) == (200, {"rechnungsname": fest.rechnungsname})

    # Der Rechnungsname bleibt Pflicht fuer einen neuen Kunden: "" ist kein fehlender Name.
    d = w.projekt("lead-4", "angenommen", projekt="viertes-projekt")
    r = w.vertrag(d.id, {"kontakt_ref": "lead-4", "wer": "Probe Mensch", "rechnungsname": "", "mail": ""})
    assert (r.status_code, r.json()) == (422, {"fehler": "Für den Vertrag fehlt der Rechnungsname."})


def test_sales_vertrag_weitergabe_offen():
    w = Welt(Attrappe(fehler=AuftraegeNichtErreichbar()))
    a = w.projekt("lead-1", "angenommen")
    r = w.vertrag(a.id)
    assert (r.status_code, r.json()["weitergabe"], r.json()["vertrag"]["weitergabe"]) == (200, "offen", "offen")
    v = w.s.vertraege(ORG)[0]
    assert (v.angebot_id, v.weitergegeben_am, v.weitergabe_abgelehnt_am) == (a.id, None, None)
    assert w.liste()[0]["vertrag"]["weitergabe"] == "offen"


def test_sales_vertrag_ohne_auftraege_bleibt_offen():
    w = Welt(mit_auftraege=False)
    a = w.projekt("lead-1", "angenommen")
    r = w.vertrag(a.id)
    assert (r.status_code, r.json()["weitergabe"]) == (200, "offen")


def test_sales_vertrag_weitergabe_abgelehnt():
    w = Welt(Attrappe(fehler=AuftraegeAndereNummer("x")))
    a = w.projekt("lead-1", "angenommen")
    r = w.vertrag(a.id)
    assert (r.status_code, r.json()["weitergabe"]) == (200, "abgelehnt")
    v = w.s.vertraege(ORG)[0]
    assert (v.angebot_id, v.weitergegeben_am) == (a.id, None)
    assert v.weitergabe_abgelehnt_am is not None
    assert w.liste()[0]["vertrag"]["weitergabe"] == "abgelehnt"


def test_sales_vertrag_fehler_der_weitergabe_aendert_die_200_nie():
    """Entscheidung 6: Auch ein Fehler, den `weitergabe_versuchen` nicht kennt, laesst den Vertrag bei 200."""
    w = Welt(Attrappe(fehler=RuntimeError("unerwartet")))
    a = w.projekt("lead-1", "angenommen")
    r = w.vertrag(a.id)
    assert (r.status_code, r.json()["weitergabe"]) == (200, "offen")
    assert "unerwartet" not in r.text
    assert len(w.s.vertraege(ORG)) == 1


def test_sales_vertrag_kunden_angebot_ist_nicht_noetig(w):
    k = w.kunde_mit_kontakt("lead-1")
    a = w.an_kunde(k.id, k.version)
    w.s.angebot_entscheiden(ORG, a.id, "angenommen", "", MENSCH, T)
    r = w.vertrag(a.id, {"kontakt_ref": "lead-1", "wer": "Probe Mensch"})
    assert (r.status_code, r.json()["weitergabe"], r.json()["kunde"]) == \
        (200, "nicht_noetig", {"rechnungsname": k.rechnungsname})
    assert w.att.meldungen == []


def test_sales_vertrag_fremder_kontakt(w):
    a = w.projekt("lead-1", "angenommen")
    gmbh_angenommen = next(x for x in w.s.angebote(ORG) if x.stand == "angenommen" and x.kunde_id is not None)
    vorher = w.stand()
    for angebot_id, kontakt in ((a.id, "lead-2"), ("0" * 32, "lead-1"), (gmbh_angenommen.id, "lead-1")):
        r = w.vertrag(angebot_id, {**_RUMPF, "kontakt_ref": kontakt})
        assert (r.status_code, r.json()) == (404, _FEHLT), (angebot_id, kontakt)
    assert w.stand() == vorher
    assert w.att.meldungen == []


@pytest.mark.parametrize("wer", ["", "   ", "x" * (WER_MAX + 1), "a\u0000b", " " + "x" * (WER_MAX + 1)])
def test_sales_vertrag_wer(w, wer):
    a = w.projekt("lead-1", "angenommen")
    vorher = w.stand()
    r = w.vertrag(a.id, {**_RUMPF, "wer": wer})
    assert (r.status_code, r.json()) == (422, {"fehler": WER_UNGUELTIG})
    ohne = {k: v for k, v in _RUMPF.items() if k != "wer"}
    r = w.vertrag(a.id, ohne)
    assert (r.status_code, r.json()) == (422, {"fehler": "Pflichtfeld fehlt: wer."})
    assert w.stand() == vorher


def test_sales_vertrag_wer_wird_getrimmt(w):
    a = w.projekt("lead-1", "angenommen")
    assert w.vertrag(a.id, {**_RUMPF, "wer": "  Probe Mensch\t"}).status_code == 200
    assert w.s.vertraege(ORG)[0].unterschrieben_von == Urheber("Probe Mensch", "mensch")
    lang = Welt()
    b = lang.projekt("lead-1", "angenommen")
    assert lang.vertrag(b.id, {**_RUMPF, "wer": " " + "x" * WER_MAX + " "}).status_code == 200


@pytest.mark.parametrize("kontakt", ["", "x" * 101, "lead\u00001"])
def test_sales_vertrag_kontakt_ungueltig(w, kontakt):
    a = w.projekt("lead-1", "angenommen")
    vorher = w.stand()
    r = w.vertrag(a.id, {**_RUMPF, "kontakt_ref": kontakt})
    assert (r.status_code, r.json()) == (422, {"fehler": KONTAKT_UNGUELTIG})
    assert w.stand() == vorher


def test_sales_vertrag_nicht_angenommen(w):
    a = w.projekt("lead-1", "gesendet")
    vorher = w.stand()
    r = w.vertrag(a.id)
    assert (r.status_code, r.json()) == (409, {"fehler": NUR_ANGENOMMENES})
    assert w.stand() == vorher


def test_sales_vertrag_kunde_steht_fest_mit_daten(w):
    k = w.kunde_mit_kontakt("lead-1")
    a = w.projekt("lead-1", "angenommen")
    vorher = w.stand()
    r = w.vertrag(a.id)
    assert (r.status_code, r.json()) == (422, {"fehler": KUNDE_STEHT_FEST})
    assert w.stand() == vorher
    r = w.vertrag(a.id, {"kontakt_ref": "lead-1", "wer": "Probe Mensch", "rechnungsname": None, "anschrift": None,
                         "mail": None, "steuernummer": None})
    assert (r.status_code, r.json()["kunde"], r.json()["weitergabe"]) == \
        (200, {"rechnungsname": k.rechnungsname}, "erledigt")
    assert w.s.vertraege(ORG)[0].kunde_id == k.id
    assert len(w.s.kunden(ORG)) == len(vorher[1])


def test_sales_vertrag_zweimal(w):
    a = w.projekt("lead-1", "angenommen")
    erst = w.vertrag(a.id)
    zweit = w.vertrag(a.id, {**_RUMPF, "rechnungsname": "Ganz Andere GmbH"})
    assert (erst.status_code, zweit.status_code) == (200, 200)
    assert zweit.json() == erst.json()
    arten = [e.art for e in w.s.verlauf(ORG, 500)]
    assert (arten.count("vertrag_unterschrieben"), arten.count("vertrag_weitergegeben")) == (1, 1)
    assert len(w.att.meldungen) == 1


def test_sales_vertrag_form(w):
    a = w.projekt("lead-1", "angenommen")
    vorher = w.stand()
    r = w.c("sales").post(f"/v1/sales/angebote/{a.id}/vertrag", content=json.dumps(_RUMPF).encode())
    assert (r.status_code, r.json()) == (415, {"fehler": "Der Rumpf muss JSON sein."})
    r = w.vertrag(a.id, {**_RUMPF, "unbekannt": 1})
    assert (r.status_code, r.json()) == (422, {"fehler": "Unbekanntes Feld: unbekannt."})
    r = w.vertrag(a.id, {**_RUMPF, "mail": 3})
    assert (r.status_code, r.json()) == (422, {"fehler": "Ungültiger Wert bei mail."})
    assert w.stand() == vorher


# --- Hilfen auf Modulebene (Teil E nutzt sie fuer den Druck-Weg) -------------------------------------

def test_gehoert_zu_kontakt_und_fester_kunde(w):
    k = w.kunde_mit_kontakt("lead-1")
    projekt = w.projekt("lead-1")
    fremd = w.projekt("lead-2", projekt="anderes-projekt")
    an_kunde = w.an_kunde(k.id, k.version)
    gmbh = next(x for x in w.s.kunden(ORG) if x.rechnungsname == "Beispiel GmbH")
    an_gmbh = w.an_kunde(gmbh.id, gmbh.version)
    kunden = w.s.kunden(ORG)
    nach_id = {x.id: x for x in kunden}
    assert [gehoert_zu_kontakt(x, nach_id, "lead-1") for x in (projekt, fremd, an_kunde, an_gmbh)] == \
        [True, False, True, False]
    assert not gehoert_zu_kontakt(an_gmbh, nach_id, "")
    assert [fester_kunde_von(x, kunden) for x in (projekt, fremd, an_kunde, an_gmbh)] == [k, None, k, gmbh]


def test_sales_vertrag_ein_behandelt_leeres_wie_nichts():
    ein = SalesVertragEin.model_validate_json(json.dumps({"kontakt_ref": "lead-1", "wer": "x", "rechnungsname": "",
                                                          "anschrift": " ", "mail": "", "steuernummer": "\t"}))
    assert (ein.rechnungsname, ein.anschrift, ein.mail, ein.steuernummer) == ("", None, None, None)


# --- Korrekturrunde 1: Zeitbudget fuer K4, Vertrag bleibt 200, nur Festgeschriebenes ----------------

class Haengt(Attrappe):
    """pm-claw haengt: `steuernummer` kehrt erst zurueck, wenn der Test `los` setzt."""

    def __init__(self) -> None:
        super().__init__(steuer="DE000000000")
        self.los = threading.Event()

    def steuernummer(self, slug: str) -> str:
        self.gefragt.append(slug)
        self.los.wait(30)
        return self.steuer


def test_sales_steuernummer_hat_ein_zeitbudget_je_anfrage():
    """Eine haengende pm-claw haelt den Reiter in Sales nicht auf: Nach K4_BUDGET_S ist die Steuernummer "",
    und fuer den Rest der Anfrage wird pm nicht mehr gefragt."""
    att = Haengt()
    w = Welt(att)
    try:
        w.projekt("lead-1", "angenommen", vor_min=10)
        w.projekt("lead-1", "angenommen", vor_min=5, projekt="zweites-projekt")
        anfang = time.monotonic()
        r = w.c("sales").get("/v1/sales/kontakte/lead-1/angebote")
        dauer = time.monotonic() - anfang
        assert r.status_code == 200
        assert dauer < K4_BUDGET_S + 2.0, dauer
        assert [x["vorschlag"]["steuernummer"] for x in r.json()["angebote"]] == ["", ""]
        assert [x["vorschlag"]["rechnungsname"] for x in r.json()["angebote"]] == ["Probe GmbH", "Probe GmbH"]
        assert len(att.gefragt) == 1
    finally:
        att.los.set()
    assert K4_BUDGET_S == 2.0


def test_sales_steuernummer_im_budget_fuer_jedes_angebot():
    w = Welt(Attrappe(steuer="DE000000000"))
    w.projekt("lead-1", "angenommen", vor_min=10)
    w.projekt("lead-1", "angenommen", vor_min=5, projekt="zweites-projekt")
    assert [x["vorschlag"]["steuernummer"] for x in w.liste()] == ["DE000000000", "DE000000000"]
    assert sorted(w.att.gefragt) == sorted([SLUG, "zweites-projekt"])


def _gestoert_nach_dem_vertrag(w: Welt) -> None:
    """Nach dem Vertrag liest der Speicher kein Angebot mehr (`Gestoert`); der Vertrag steht da schon."""
    echt_vertrag, echt_angebot = w.s.vertrag_unterschreiben, w.s.angebot
    stoerung = {"an": False}

    def vertrag_unterschreiben(*args, **kwargs):
        ergebnis = echt_vertrag(*args, **kwargs)
        stoerung["an"] = True
        return ergebnis

    def angebot(*args, **kwargs):
        if stoerung["an"]:
            raise Gestoert("Geheimtext")
        return echt_angebot(*args, **kwargs)

    w.s.vertrag_unterschreiben = vertrag_unterschreiben      # type: ignore[method-assign]
    w.s.angebot = angebot                                    # type: ignore[method-assign]


def test_sales_vertrag_bleibt_200_wenn_das_lesen_danach_gestoert_ist(w):
    a = w.projekt("lead-1", "angenommen")
    _gestoert_nach_dem_vertrag(w)
    r = w.vertrag(a.id)
    assert (r.status_code, r.json()["weitergabe"], r.json()["vertrag"]["weitergabe"]) == (200, "offen", "offen")
    assert "Geheimtext" not in r.text
    assert w.att.meldungen == []
    assert [v.angebot_id for v in w.s.vertraege(ORG)] == [a.id]


def test_menschen_vertrag_bleibt_200_wenn_das_lesen_danach_gestoert_ist(w):
    a = w.projekt("lead-1", "angenommen")
    _gestoert_nach_dem_vertrag(w)
    r = w.c("mensch").post(f"/v1/angebote/{a.id}/vertrag", json={})
    assert r.status_code == 200, r.text
    assert (r.json()["vertrag"]["angebot_id"], r.json()["vertrag"]["weitergabe"]) == (a.id, "offen")
    assert "Geheimtext" not in r.text
    assert [v.angebot_id for v in w.s.vertraege(ORG)] == [a.id]


def test_sales_vertrag_auf_entwurf_oder_verworfenes_ist_404(w):
    """Was Sales in der Liste nicht sieht (Entscheidung 3), gibt es fuer seinen Vertragsweg auch nicht."""
    entwurf = w.projekt("lead-1", "entwurf")
    verworfen = w.projekt("lead-1", "entwurf", projekt="zweites-projekt")
    w.s.angebot_verwerfen(ORG, verworfen.id, MENSCH, T)
    vorher = w.stand()
    for angebot_id in (entwurf.id, verworfen.id):
        r = w.vertrag(angebot_id)
        assert (r.status_code, r.json()) == (404, _FEHLT), angebot_id
    assert w.stand() == vorher


# --- Der Druck fuer Sales braucht eine Nummer und fragt darum nie nach Firmendaten -------------------

@pytest.mark.parametrize("mit_abbild", [True, False])
def test_sales_druck_fragt_nie(mit_abbild):
    """Mit Abbild steht es auf dem Blatt, ohne (vor der Umstellung gesendet) die Einstellung."""
    quelle = Quelle(Aussteller("Andere Firma AG", "Neuweg 5", "", ""))
    w = Welt(firmendaten=quelle)
    a = w.projekt()
    abbild = Aussteller("Abbild GmbH", "Abbildweg 3", "", "Abbildsatz") if mit_abbild else None
    w.s._daten(ORG).angebote[a.id] = replace(a, aussteller=abbild)
    r = w.c("sales").get(f"/v1/sales/angebote/{a.id}/druck", params={"kontakt_ref": "lead-1"})
    assert r.status_code == 200
    assert ("Abbild GmbH" in r.text, AU.name in r.text) == (mit_abbild, not mit_abbild)
    entwurf = w.projekt(stand="entwurf")
    assert w.c("sales").get(f"/v1/sales/angebote/{entwurf.id}/druck",
                            params={"kontakt_ref": "lead-1"}).status_code == 409
    assert "Andere Firma AG" not in r.text and quelle.rufe == []
