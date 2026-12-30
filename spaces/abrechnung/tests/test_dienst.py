"""Tests fuer dienst.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q."""
from __future__ import annotations

import json
import logging
import re
import runpy
import sys
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path

import anyio
import pytest
from fastapi import FastAPI, Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from spaces.abrechnung import dienst, zutritt
from spaces.abrechnung.aussteller import AusstellerFehlt, AusstellerNichtDa, ZugangFirmendaten
from spaces.abrechnung.beispiel import AGENT, MENSCH, ORG, beispiel
from spaces.abrechnung.deploy import speicher_probe
from spaces.abrechnung.dienst import Abgelehnt, Angemeldet, NichtAngemeldet, app_bauen
from spaces.abrechnung.druck import Aussteller
from spaces.abrechnung.modell import Position, Urheber
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.pm_leser import PmLeser
from spaces.abrechnung.quellen import Quellen
from spaces.abrechnung.sales_leser import SalesLeser
from spaces.abrechnung.rechte import HANDLUNGEN
from spaces.abrechnung.speicher import (GESTOERT, Gesperrt, Gestoert, SpeicherImGedaechtnis, Ungueltig,
                                        ZeilenEingabe)
from spaces.abrechnung.tests.hilfen import AU, Holen, Quelle, auskunft, einlass_fuer
from spaces.abrechnung.tests.test_quellen_wege import KONTAKT, quellen_attrappen

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)

# Wer fragt, steht im Test in einer Kopfzeile; ohne sie ist niemand angemeldet.
_SALES_KENNUNG = "sales-programm-1"        # erfunden
_WER = {"mensch": Angemeldet(ORG, MENSCH), "agent": Angemeldet(ORG, AGENT), "fremd": Angemeldet("andere", MENSCH),
        "kollegin": Angemeldet(ORG, Urheber("Kollegin", "mensch")),
        "sales": Angemeldet(ORG, Urheber("Sales", "agent", f"key:{_SALES_KENNUNG}"), sales=True)}

app: FastAPI
speicher: SpeicherImGedaechtnis


def _wer(request: Request) -> Angemeldet:
    wer = _WER.get(request.headers.get("x-test-wer", ""))
    if wer is None:
        raise NichtAngemeldet()
    return wer


@pytest.fixture(autouse=True)
def _frisch():
    """Je Test ein frischer Speicher aus den Beispieldaten und eine App darueber."""
    global app, speicher
    speicher = beispiel(T)
    app = app_bauen(speicher, _wer, AU, uhr=lambda: T, heim=ORG)
    yield


def c(art: str) -> TestClient:
    return TestClient(app, headers={"x-test-wer": art})


def fremd() -> TestClient:
    return c("fremd")


def nicht_angemeldet() -> TestClient:
    return TestClient(app)


def kunde() -> str:
    return next(k.id for k in speicher.kunden(ORG) if k.rechnungsname == "Beispiel GmbH")


def entwurf_id() -> str:
    return next(a.id for a in speicher.angebote(ORG) if a.stand == "entwurf")


def gesendet_id() -> str:
    return next(a.id for a in speicher.angebote(ORG) if a.stand == "gesendet")


def paket_id() -> str:
    return speicher.pakete(ORG)[0].id


def angenommen_id() -> str:
    return next(a.id for a in speicher.angebote(ORG) if a.stand == "angenommen")


def kv(kunde_id: str) -> int:
    """Die Version des Kunden, wie die Seite sie aus /v1/kunden geladen hat."""
    return next(k["version"] for k in c("mensch").get("/v1/kunden").json() if k["id"] == kunde_id)


def senden_rumpf(a: dict) -> dict:
    """Der Rumpf zum Senden: die gesehene Version des Angebots und die seines Kunden."""
    return {"version": a["version"], "kunde_version": kv(a["kunde"]["id"])}


def fuellen(wert):
    """Setzt {kunde}, {entwurf}, {gesendet}, {angenommen} und {paket} durch echte Kennungen aus ORG,
    auch in Rumpf-Dicts und -Listen. {vertrag} wird eine erfundene Kennung: Die Beispieldaten haben keinen
    Vertrag, und die Pruefungen, um die es in diesen Listen geht (401, 403, 415), kommen vor dem Speicher."""
    if isinstance(wert, str):
        return (wert.replace("{kunde}", kunde()).replace("{entwurf}", entwurf_id())
                .replace("{gesendet}", gesendet_id()).replace("{angenommen}", angenommen_id())
                .replace("{paket}", paket_id()).replace("{vertrag}", "0" * 32))
    if isinstance(wert, dict):
        return {k: fuellen(v) for k, v in wert.items()}
    if isinstance(wert, list):
        return [fuellen(v) for v in wert]
    return wert


def _stand() -> tuple:
    m = c("mensch")
    return (m.get("/v1/verlauf").json(), m.get("/v1/angebote").json(), m.get("/v1/preisliste").json(),
            m.get("/v1/kunden").json())


# --- aus dem Brief ---------------------------------------------------------------------------

def test_preisliste_zeigt_staende_und_belege():
    pos = {p["schluessel"]: p for p in c("mensch").get("/v1/preisliste").json()["fassung"]["positionen"]}
    assert (pos["beratung"]["stand"], pos["einrichtung"]["stand"], pos["erstgespraech"]["stand"]) == \
        ("angenommen", "angeboten", "annahme")
    assert pos["beratung"]["belege"] == [
        {"preis_cent": 10000, "angeboten": 1, "angenommen": 0, "abgelehnt": 1, "bezahlt": 0, "gruende": ["zu teuer"]},
        {"preis_cent": 12000, "angeboten": 1, "angenommen": 1, "abgelehnt": 0, "bezahlt": 0, "gruende": []},
    ]


def test_agent_entwirft_zum_listenpreis_und_mensch_sendet():
    r = c("agent").post("/v1/angebote", json={"kunde_id": kunde(),
                                              "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 150}]})
    assert r.status_code == 201
    assert (r.json()["summe_cent"], r.json()["stand"], r.json()["nummer"]) == (18000, "entwurf", None)
    g = c("mensch").post(f"/v1/angebote/{r.json()['id']}/senden", json=senden_rumpf(r.json()))
    assert g.status_code == 200
    assert g.json()["nummer"] == "AN-2026-0006"   # 0001 bis 0005 tragen die Beispielangebote


def test_paket_fuellt_die_zeilen():
    p = c("mensch").get("/v1/preisliste").json()["pakete"][0]["id"]
    r = c("mensch").post("/v1/angebote", json={"kunde_id": kunde(), "paket_id": p})
    assert r.status_code == 201
    assert r.json()["summe_cent"] == 135000
    assert len(r.json()["zeilen"]) == 2


_ABWEICHEND = [{"schluessel": "beratung", "menge_hundertstel": 100, "einzelpreis_cent": 1, "grund": "billig"}]
SCHREIBEND = [
    ("POST", "/v1/preisliste/fassungen",
     {"gueltig_ab": "2027-01-01",
      "positionen": [{"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 1, "text": ""}]}),
    ("POST", "/v1/pakete", {"name": "x", "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 100}]}),
    ("POST", "/v1/kunden", {"rechnungsname": "x", "anschrift": "", "mail": "", "kontakt_ref": ""}),
    ("PUT", "/v1/kunden/{kunde}", {"version": 1, "rechnungsname": "x", "anschrift": "", "mail": ""}),
    ("POST", "/v1/angebote/{entwurf}/senden", {"version": 1, "kunde_version": 1}),
    ("POST", "/v1/angebote/{entwurf}/verwerfen", {}),
    ("POST", "/v1/angebote/{gesendet}/entscheidung", {"stand": "angenommen", "ablauf_bestaetigt": True}),
    ("POST", "/v1/angebote/{gesendet}/zurueckziehen", {"grund": "Kunde hat abgesagt"}),
    ("POST", "/v1/angebote/{angenommen}/berichtigen", {"stand": "abgelehnt", "grund": "Kunde hat widerrufen"}),
    ("POST", "/v1/pakete/{paket}/ausblenden", {}),
    ("POST", "/v1/angebote", {"kunde_id": "{kunde}", "zeilen": _ABWEICHEND}),
    ("PUT", "/v1/angebote/{entwurf}", {"version": 1, "kunde_id": "{kunde}", "zeilen": _ABWEICHEND}),
    ("POST", "/v1/angebote/{angenommen}/vertrag", {}),
    ("POST", "/v1/sales/angebote/{angenommen}/vertrag", {"kontakt_ref": "lead-1", "wer": "Probe Mensch"}),
    ("POST", "/v1/weitergabe/{vertrag}", {}),
]


@pytest.mark.parametrize("methode,weg,rumpf", SCHREIBEND)
def test_agent_bekommt_403_und_nichts_aendert_sich(methode, weg, rumpf):       # Review Focus 2
    vorher = _stand()
    assert c("agent").request(methode, fuellen(weg), json=fuellen(rumpf)).status_code == 403
    assert vorher == _stand()


def test_jeder_schreibende_weg_steht_in_der_liste():
    wege = {(m, r.path) for r in app.routes for m in getattr(r, "methods", ()) if m in {"POST", "PUT", "PATCH", "DELETE"}}
    assert not [w for w in wege if w[0] in {"PATCH", "DELETE"}]
    assert {(m, re.sub(r"\{\w+\}", "{}", p)) for m, p in wege} == \
        {(m, re.sub(r"\{\w+\}", "{}", w)) for m, w, _ in SCHREIBEND}


def test_mensch_darf_abweichen_mit_grund_und_es_wird_markiert():
    r = c("mensch").post("/v1/angebote", json={
        "kunde_id": kunde(),
        "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 100, "einzelpreis_cent": 10000, "grund": "Erstkunde"}],
    })
    assert r.status_code == 201
    assert r.json()["abweichung"] is True


@pytest.mark.parametrize("zeile", [
    {"schluessel": "beratung", "menge_hundertstel": 1.5},
    {"schluessel": "beratung", "menge_hundertstel": "100"},
    {"schluessel": "beratung", "menge_hundertstel": True},
    {"schluessel": "beratung", "menge_hundertstel": 100, "rabatt": 10},
])
def test_keine_kommazahl_und_kein_fremdes_feld(zeile):
    assert c("mensch").post("/v1/angebote", json={"kunde_id": kunde(), "zeilen": [zeile]}).status_code == 422


def test_zeilen_und_paket_zugleich_oder_keins_ist_422():
    p = c("mensch").get("/v1/preisliste").json()["pakete"][0]["id"]
    zeilen = [{"schluessel": "beratung", "menge_hundertstel": 100}]
    beide = c("mensch").post("/v1/angebote", json={"kunde_id": kunde(), "zeilen": zeilen, "paket_id": p})
    keins = c("mensch").post("/v1/angebote", json={"kunde_id": kunde()})
    assert (beide.status_code, keins.status_code) == (422, 422)


def test_wartet_nennt_entwurf_und_abgelaufenes():
    assert [(w["art"], w["angebot"]["anzeige_stand"]) for w in c("mensch").get("/v1/wartet").json()] == \
        [("entwurf_senden", "entwurf"), ("entscheidung_offen", "abgelaufen")]


def test_druck_ist_html_mit_strenger_csp():
    r = c("agent").get(f"/v1/angebote/{entwurf_id()}/druck")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert "Entwurf" in r.text


def test_pflegeseite_ist_eine_leere_huelle_mit_derselben_csp_wie_die_anderen_seiten():
    """`GET /pflege` wie `GET /angebot`: dieselbe Datei-Auslieferung, dieselbe CSP; Mensch und Agent
    bekommen dieselbe Huelle, was sie duerfen, sagt erst /v1/ich. Geschlossen nur mit Anmeldung."""
    huelle = (Path(dienst.__file__).parent / "web" / "pflege.html").read_text(encoding="utf-8")
    for art in ("mensch", "agent"):
        r = c(art).get("/pflege")
        assert r.status_code == 200 and r.text == huelle
        assert r.headers["content-type"].startswith("text/html")
        assert r.headers["content-security-policy"] == c(art).get("/angebot").headers["content-security-policy"] \
            == dienst.CSP_SEITE
    assert c("mensch").get("/web/pflege.js").headers["content-type"].startswith("text/javascript")
    zu = app_bauen(beispiel(T), _wer, AU, uhr=lambda: T, seiten_offen=False)
    assert TestClient(zu).get("/pflege").status_code == 401
    assert TestClient(zu, headers={"x-test-wer": "agent"}).get("/pflege").status_code == 200
    assert c("mensch").post("/pflege", json={}).status_code == 405


def test_fehlerbilder():                                                        # Review Focus 5 mit
    assert c("mensch").get("/v1/angebote/gibtsnicht").status_code == 404
    assert fremd().get(f"/v1/angebote/{entwurf_id()}").status_code == 404
    assert fremd().post(f"/v1/angebote/{entwurf_id()}/senden", json={"version": 1, "kunde_version": 1}).status_code == 404
    assert fremd().get("/v1/angebote").json() == []
    assert fremd().get("/v1/kunden").json() == []
    assert c("mensch").post(f"/v1/angebote/{gesendet_id()}/verwerfen", json={}).status_code == 409
    assert c("mensch").post(f"/v1/angebote/{gesendet_id()}/entscheidung", json={"stand": "abgelehnt"}).status_code == 422
    assert nicht_angemeldet().get("/v1/ich").status_code == 401


# --- Vorgaben der Steuerung ------------------------------------------------------------------

def test_jeder_v1_weg_hat_eine_handlung():
    """Kein Weg unter /v1 ohne Rechtepruefung: jeder traegt eine bekannte Handlung."""
    v1 = [r for r in app.routes if isinstance(r, APIRoute) and r.path.startswith("/v1")]
    assert v1
    # Die Wege von Sales tragen "sales": eine Handlung, die es in den Rechten nicht gibt, weil sie ihr
    # eigener Pfad prueft (nur der Programm-Schluessel von Sales, kein Mensch, kein Agent).
    assert "sales" not in HANDLUNGEN
    assert [r.path for r in v1 if r.path.startswith("/v1/sales/")]
    assert [r.path for r in v1
            if r.path.startswith("/v1/sales/") and getattr(r.endpoint, "handlung", None) != "sales"] == []
    assert [r.path for r in v1
            if not r.path.startswith("/v1/sales/") and getattr(r.endpoint, "handlung", None) not in HANDLUNGEN] == []


@pytest.mark.parametrize("methode,weg", [("POST", "/v1/kunden"), ("PUT", "/v1/kunden/{kunde}"),
                                         ("POST", "/v1/preisliste/fassungen"), ("POST", "/v1/pakete"),
                                         ("POST", "/v1/angebote/{gesendet}/entscheidung"),
                                         ("POST", "/v1/angebote/{gesendet}/zurueckziehen"),
                                         ("POST", "/v1/angebote/{angenommen}/berichtigen"),
                                         ("POST", "/v1/pakete/{paket}/ausblenden"),
                                         ("POST", "/v1/angebote/{angenommen}/vertrag")])
def test_agent_bekommt_403_auch_bei_kaputtem_rumpf(methode, weg):
    vorher = _stand()
    for rumpf in ({"content": b"kaputt"}, {"json": {"unbekannt": 1.5}}):
        assert c("agent").request(methode, fuellen(weg), **rumpf).status_code == 403
    assert vorher == _stand()


def test_nicht_angemeldet_ist_401_vor_allem_anderen():
    r = nicht_angemeldet().post("/v1/kunden", content=b"kaputt")
    assert (r.status_code, r.json()) == (401, {"fehler": "Nicht angemeldet."})


def test_agent_darf_den_listenpreis_ausdruecklich_nennen():
    r = c("agent").post("/v1/angebote", json={
        "kunde_id": kunde(), "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 100, "einzelpreis_cent": 12000}]})
    assert r.status_code == 201
    assert r.json()["abweichung"] is False


def test_preis_fuer_unbekannte_position_gilt_als_abweichung():
    zeilen = [{"schluessel": "gibtsnicht", "menge_hundertstel": 100, "einzelpreis_cent": 0}]
    vorher = _stand()
    assert c("agent").post("/v1/angebote", json={"kunde_id": kunde(), "zeilen": zeilen}).status_code == 403
    assert c("mensch").post("/v1/angebote", json={"kunde_id": kunde(), "zeilen": zeilen}).status_code == 422
    assert vorher == _stand()


def test_agent_aendert_seinen_entwurf_zum_listenpreis():
    r = c("agent").put(f"/v1/angebote/{entwurf_id()}", json={
        "version": 1, "kunde_id": kunde(), "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 300}]})
    assert r.status_code == 200
    assert (r.json()["summe_cent"], r.json()["kunde"]["rechnungsname"], r.json()["gueltig_tage"]) == \
        (36000, "Beispiel GmbH", 30)


@pytest.mark.parametrize("rumpf", [{"kunde_id": "gibtsnicht", "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 100}]},
                                   {"kunde_id": "{kunde}", "paket_id": "gibtsnicht"}])
def test_unbekannte_kennung_im_rumpf_ist_404(rumpf):
    vorher = _stand()
    assert c("mensch").post("/v1/angebote", json=fuellen(rumpf)).status_code == 404
    assert vorher == _stand()


_ZEILE = [{"schluessel": "beratung", "menge_hundertstel": 100}]
MIT_KENNUNG = [
    ("GET", "/v1/angebote/{entwurf}", None),
    ("GET", "/v1/angebote/{gesendet}", None),
    ("GET", "/v1/angebote/{entwurf}/druck", None),
    ("PUT", "/v1/kunden/{kunde}", {"version": 1, "rechnungsname": "x", "anschrift": "", "mail": ""}),
    ("PUT", "/v1/angebote/{entwurf}", {"version": 1, "kunde_id": "{kunde}", "zeilen": _ZEILE}),
    ("PUT", "/v1/angebote/{entwurf}", {"version": 1, "kunde_id": "{kunde}", "gueltig_tage": 14, "zeilen": _ZEILE}),
    ("POST", "/v1/angebote/{entwurf}/senden", {"version": 1, "kunde_version": 1}),
    ("POST", "/v1/angebote/{entwurf}/verwerfen", {}),
    ("POST", "/v1/angebote/{gesendet}/entscheidung", {"stand": "angenommen"}),
    ("POST", "/v1/angebote/{gesendet}/entscheidung", {"stand": "abgelehnt", "grund": "zu teuer"}),
    ("POST", "/v1/angebote/{gesendet}/entscheidung", {"stand": "angenommen", "ablauf_bestaetigt": True}),
    ("POST", "/v1/angebote/{gesendet}/zurueckziehen", {"grund": "Kunde hat abgesagt"}),
    ("POST", "/v1/angebote/{angenommen}/berichtigen", {"stand": "abgelehnt", "grund": "Kunde hat widerrufen"}),
    ("POST", "/v1/angebote/{angenommen}/berichtigen", {"stand": "gesendet", "grund": "versehentlich"}),
    ("POST", "/v1/pakete/{paket}/ausblenden", {}),
    ("POST", "/v1/angebote", {"kunde_id": "{kunde}", "zeilen": _ZEILE}),
    ("POST", "/v1/angebote", {"kunde_id": "{kunde}", "paket_id": "{paket}"}),
    ("POST", "/v1/angebote/{angenommen}/vertrag", {}),
]


def _stand_fremd() -> tuple:
    f = fremd()
    return (f.get("/v1/verlauf").json(), f.get("/v1/angebote").json(), f.get("/v1/preisliste").json(),
            f.get("/v1/kunden").json())


@pytest.mark.parametrize("methode,weg,rumpf", MIT_KENNUNG)
def test_echte_kennung_aus_anderer_organisation_ist_404(methode, weg, rumpf):   # Review Focus: fremde Kennung
    """Echte Kennungen aus ORG, gefragt von einer anderen Organisation: 404, und auf beiden Seiten
    aendert sich nichts."""
    vorher, vorher_fremd = _stand(), _stand_fremd()
    assert vorher_fremd == ([], [], {"fassung": None, "kommende": [], "verworfene": [], "pakete": []}, [])
    assert fremd().request(methode, fuellen(weg), json=fuellen(rumpf)).status_code == 404
    assert (_stand(), _stand_fremd()) == (vorher, vorher_fremd)


def test_paket_aus_anderer_organisation_ist_404_auch_mit_eigenem_kunden():
    """Mit eigenem Kunden haengt die 404 allein am Paket: eine Suche ueber alle Organisationen fiele auf."""
    eigener = fremd().post("/v1/kunden", json={"rechnungsname": "Fremd KG", "anschrift": "", "mail": "",
                                               "kontakt_ref": ""}).json()["id"]
    vorher, vorher_fremd = _stand(), _stand_fremd()
    assert fremd().post("/v1/angebote", json={"kunde_id": eigener, "paket_id": paket_id()}).status_code == 404
    assert (_stand(), _stand_fremd()) == (vorher, vorher_fremd)


def test_fremde_kennungen_sind_404_und_aendern_nichts():
    vorher = _stand()
    assert fremd().put(f"/v1/kunden/{kunde()}", json={"version": 1, "rechnungsname": "x", "anschrift": "",
                                                       "mail": ""}).status_code == 404
    assert fremd().get(f"/v1/angebote/{entwurf_id()}/druck").status_code == 404
    assert vorher == _stand()


def test_fehlerrumpf_ist_immer_deutsch_und_ohne_detail():
    antworten = [
        c("mensch").post("/v1/kunden", content=b"kaputt", headers={"content-type": "application/json"}),
        c("mensch").post("/v1/kunden", json={"rechnungsname": 3, "anschrift": "", "mail": "", "kontakt_ref": ""}),
        c("mensch").post("/v1/kunden", json={"rechnungsname": "", "anschrift": "", "mail": "", "kontakt_ref": ""}),
        c("mensch").get("/v1/gibtsnicht"),
        c("mensch").delete("/v1/kunden"),
        c("agent").post("/v1/kunden", json={}),
        c("mensch").post(f"/v1/angebote/{gesendet_id()}/verwerfen", json={}),
    ]
    assert [a.status_code for a in antworten] == [422, 422, 422, 404, 405, 403, 409]
    for a in antworten:
        assert list(a.json()) == ["fehler"]
        assert isinstance(a.json()["fehler"], str) and a.json()["fehler"]
        assert a.headers["x-content-type-options"] == "nosniff"
    assert antworten[2].json() == {"fehler": "Rechnungsname: 1 bis 200 Zeichen."}


def test_jede_antwort_traegt_nosniff():
    for a in (c("mensch").get("/v1/ich"), nicht_angemeldet().get("/v1/ich"), c("agent").get(f"/v1/angebote/{entwurf_id()}/druck")):
        assert a.headers["x-content-type-options"] == "nosniff"


def test_ich_nennt_was_der_agent_darf():
    assert c("agent").get("/v1/ich").json() == {"name": "Agent", "art": "agent", "darf": ["lesen", "angebot_entwerfen"]}


def test_angebot_im_einzelnen():
    a = c("mensch").get(f"/v1/angebote/{gesendet_id()}").json()
    assert a["kunde"]["rechnungsname"] == "Muster & Söhne"
    assert (a["anzeige_stand"], a["gueltig_tage"], a["gueltig_bis"], a["nummer"]) == \
        ("abgelaufen", 30, "2026-11-25", "AN-2026-0002")
    assert a["gesendet_am"] == "2026-10-26T09:00:00+00:00"
    assert a["zeilen"][0] == {"schluessel": "einrichtung", "name": "Einrichtung", "einheit": "einmalig",
                              "text": "Wir richten die Umgebung ein und übergeben sie geprüft und betriebsbereit.",
                              "menge_hundertstel": 100, "einzelpreis_cent": 90000, "listenpreis_cent": 90000,
                              "grund": "", "betrag_cent": 90000}


def test_verlauf_neuester_zuerst():
    v = c("mensch").get("/v1/verlauf").json()
    assert (v[0]["art"], v[0]["urheber"], v[0]["urheber_art"]) == ("angebot_angelegt", "Agent", "agent")
    assert set(v[0]) == {"zeit", "urheber", "urheber_art", "art", "bezug", "alt", "neu"}


# --- Fix-Welle: Menschen-Entwurf und Version -------------------------------------------------

_MENSCHEN_ENTWURF = "Diesen Entwurf hat ein Mensch bearbeitet. Ein Agent darf ihn nicht ändern."
_VERSION_ALT = "Der Entwurf wurde inzwischen geändert. Bitte neu laden und prüfen."


def menschen_entwurf(zeilen: list | None = None) -> str:
    r = c("mensch").post("/v1/angebote", json={"kunde_id": kunde(), "zeilen": zeilen or [
        {"schluessel": "beratung", "menge_hundertstel": 400, "einzelpreis_cent": 10000, "grund": "Erstkunde"}]})
    assert r.status_code == 201 and r.json()["von_mensch_bearbeitet"] is True
    return r.json()["id"]


def anderer_kunde() -> str:
    return next(k.id for k in speicher.kunden(ORG) if k.rechnungsname == "Muster & Söhne")


@pytest.mark.parametrize("zeilen,rumpf", [
    (None, {"version": 1, "kunde_id": "{kunde}", "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 400}]}),
    ([{"schluessel": "beratung", "menge_hundertstel": 100}],
     {"version": 1, "kunde_id": "{anderer}", "zeilen": [{"schluessel": "einrichtung", "menge_hundertstel": 100000}]}),
])
def test_agent_aendert_keinen_entwurf_den_ein_mensch_gespeichert_hat(zeilen, rumpf):
    a = menschen_entwurf(zeilen)
    vorher = _stand()
    rumpf = {**rumpf, "kunde_id": anderer_kunde() if rumpf["kunde_id"] == "{anderer}" else kunde()}
    r = c("agent").put(f"/v1/angebote/{a}", json=rumpf)
    assert (r.status_code, r.json()) == (403, {"fehler": _MENSCHEN_ENTWURF})
    assert vorher == _stand()


def test_agent_aendert_seinen_entwurf_bis_ein_mensch_ihn_speichert():
    rumpf = {"kunde_id": kunde(), "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 200}]}
    a = c("agent").post("/v1/angebote", json=rumpf).json()
    assert (a["von_mensch_bearbeitet"], a["version"]) == (False, 1)
    g = c("agent").put(f"/v1/angebote/{a['id']}", json={**rumpf, "version": 1, "gueltig_tage": 14})
    assert (g.status_code, g.json()["version"]) == (200, 2)
    m = c("mensch").put(f"/v1/angebote/{a['id']}", json={**rumpf, "version": 2})
    assert (m.status_code, m.json()["von_mensch_bearbeitet"]) == (200, True)
    vorher = _stand()
    assert c("agent").put(f"/v1/angebote/{a['id']}", json={**rumpf, "version": m.json()["version"]}).status_code == 403
    assert vorher == _stand()


class _Veraltet:
    """Der echte Speicher, nur liefert `angebot` fuer eine Kennung einen frueheren Stand: als habe
    die Schnittstelle gelesen, kurz bevor ein Mensch den Entwurf gespeichert hat."""

    def __init__(self, echt: SpeicherImGedaechtnis, frueher) -> None:
        self._echt, self._frueher = echt, frueher

    def __getattr__(self, name: str):
        return getattr(self._echt, name)

    def angebot(self, org: str, angebot_id: str):
        return self._frueher if angebot_id == self._frueher.id else self._echt.angebot(org, angebot_id)


def test_menschen_entwurf_haelt_auch_wenn_der_mensch_zwischen_pruefung_und_schreiben_speichert():
    """Die fruehe Pruefung sieht den alten Stand und laesst den Agenten durch; der Speicher haelt ihn auf."""
    rumpf = {"kunde_id": kunde(), "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 200}]}
    a = c("agent").post("/v1/angebote", json=rumpf).json()["id"]
    frueher = speicher.angebot(ORG, a)
    mensch = c("mensch").put(f"/v1/angebote/{a}", json={**rumpf, "version": 1, "gueltig_tage": 14}).json()
    assert (mensch["von_mensch_bearbeitet"], mensch["version"]) == (True, 2)
    vorher = _stand()
    veraltet = app_bauen(_Veraltet(speicher, frueher), _wer, AU, uhr=lambda: T)
    r = TestClient(veraltet, headers={"x-test-wer": "agent"}).put(
        f"/v1/angebote/{a}", json={**rumpf, "version": 1, "kunde_id": anderer_kunde()})
    assert (r.status_code, r.json()) == (403, {"fehler": _MENSCHEN_ENTWURF})
    assert vorher == _stand()
    assert speicher.angebot(ORG, a).version == 2


def test_reihenfolge_beim_aendern_eines_entwurfs():
    """401, 403 fuer den Weg, 404 fuer unbekannt oder fremd, 403 fuer den Menschen-Entwurf, dann der Rumpf."""
    des_agenten = entwurf_id()
    a = menschen_entwurf()
    kaputt = {"content": b"kaputt", "headers": {"content-type": "application/json"}}
    assert nicht_angemeldet().put(f"/v1/angebote/{a}", **kaputt).status_code == 401
    assert c("agent").put("/v1/angebote/gibtsnicht", **kaputt).status_code == 404
    assert fremd().put(f"/v1/angebote/{a}", **kaputt).status_code == 404
    assert c("agent").put(f"/v1/angebote/{a}", **kaputt).json() == {"fehler": _MENSCHEN_ENTWURF}
    assert c("agent").put(f"/v1/angebote/{des_agenten}", **kaputt).status_code == 422


def test_angebot_traegt_version_und_menschenmerkmal():
    for a in c("mensch").get("/v1/angebote").json():
        assert isinstance(a["version"], int) and isinstance(a["von_mensch_bearbeitet"], bool)
    e = c("mensch").get(f"/v1/angebote/{entwurf_id()}").json()
    assert (e["version"], e["von_mensch_bearbeitet"]) == (1, False)


def test_senden_mit_alter_version_ist_409_und_aendert_nichts():
    a = menschen_entwurf([{"schluessel": "beratung", "menge_hundertstel": 100}])
    zwei = c("mensch").put(f"/v1/angebote/{a}", json={"version": 1, "kunde_id": kunde(),
                                                      "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 200}]})
    assert zwei.json()["version"] == 2
    vorher = _stand()
    r = c("mensch").post(f"/v1/angebote/{a}/senden", json={"version": 1, "kunde_version": kv(kunde())})
    assert (r.status_code, r.json()) == (409, {"fehler": _VERSION_ALT})
    assert vorher == _stand()
    g = c("mensch").post(f"/v1/angebote/{a}/senden", json=senden_rumpf(zwei.json()))
    assert (g.status_code, g.json()["stand"], g.json()["nummer"]) == (200, "gesendet", "AN-2026-0006")


def test_senden_haelt_den_aussteller_der_einstellung_fest():
    """Festgehalten wird der Aussteller, mit dem der Dienst gebaut ist; in der Antwort steht er nicht."""
    a = entwurf_id()
    r = c("mensch").post(f"/v1/angebote/{a}/senden", json={"version": 1, "kunde_version": 1})
    assert r.status_code == 200 and speicher.angebot(ORG, a).aussteller == AU
    assert "aussteller" not in r.json() and AU.name not in r.text


def test_senden_mit_zu_langem_aussteller_ist_verstaendlich():                    # Review Focus 5
    a = entwurf_id()
    vorher = speicher.angebote(ORG)
    lang = TestClient(app_bauen(speicher, _wer, Aussteller("x" * 301, "", "", ""), uhr=lambda: T, heim=ORG),
                      headers={"x-test-wer": "mensch"})
    r = lang.post(f"/v1/angebote/{a}/senden", json={"version": 1, "kunde_version": 1})
    assert (r.status_code, r.json()["fehler"]) == (422, "Die Firmendaten sind zu lang.")
    assert speicher.angebote(ORG) == vorher


# Der Aussteller aus den Firmendaten der Organisation (aussteller.py). Eine Anmeldung traegt hier nur, wer ueber
# `mit_firma` fragt; ohne sie gilt fuer die Heim-Marke die Einstellung.
_ANMELDUNG = "anmeldung-der-kollegin"
_NEU = Aussteller("Probe GmbH", "Probeweg 1\n00000 Probestadt", "probe@example.org", "Probesatz")


def mit_firma(quelle, org: str = ORG, sp=None) -> TestClient:
    """Ein angemeldeter Mensch von `org` und eine App, die `quelle` nach den Firmendaten fragt."""
    ich = Angemeldet(org, MENSCH, anmeldung=_ANMELDUNG)
    return TestClient(app_bauen(speicher if sp is None else sp, lambda _: ich, AU, uhr=lambda: T, heim=ORG,
                                firmendaten=quelle))


def entwurf_in(org: str) -> str:
    """Ein Entwurf in `org`; eine andere Marke als ORG bekommt dafuer Preisliste und Kunden."""
    if org == ORG:
        return entwurf_id()
    speicher.fassung_anlegen(org, date(2026, 1, 1), [Position("beratung", "Beratung", "stunde", 12000, "")], MENSCH, T)
    k = speicher.kunde_anlegen(org, "Marke B Kunde", "Weg 1", "", "", MENSCH, T)
    return speicher.angebot_speichern(org, None, None, k.id, [ZeilenEingabe("beratung", 100)], 30, MENSCH, T).id


_SENDEN = {"version": 1, "kunde_version": 1}


@pytest.mark.parametrize("org", [ORG, "markeb"])
def test_gesendet_bleibt_wie_es_war(org):
    quelle = Quelle(_NEU)
    m, a = mit_firma(quelle, org), entwurf_in(org)
    g = m.post(f"/v1/angebote/{a}/senden", json=_SENDEN)
    assert g.status_code == 200 and speicher.angebot(org, a).aussteller == _NEU
    assert "aussteller" not in g.json() and _NEU.name not in g.text
    blatt = m.get(f"/v1/angebote/{a}/druck").text
    assert "Probeweg 1" in blatt and "Probesatz" in blatt
    assert quelle.rufe == [(org, _ANMELDUNG)]                    # nur beim Senden
    for spaeter in (Aussteller("Anders AG", "Neuweg 5", "", ""), None, AusstellerNichtDa()):
        quelle.antwort = spaeter
        assert m.get(f"/v1/angebote/{a}/druck").text == blatt
    # Auch angenommen und auf „gesendet“ berichtigt bleibt das Abbild (Review Focus 2).
    assert m.post(f"/v1/angebote/{a}/entscheidung", json={"stand": "angenommen"}).status_code == 200
    assert m.post(f"/v1/angebote/{a}/berichtigen", json={"stand": "gesendet", "grund": "vertippt"}).status_code == 200
    assert m.get(f"/v1/angebote/{a}/druck").text == blatt
    assert m.post(f"/v1/angebote/{a}/zurueckziehen", json={"grund": "falscher Kunde"}).status_code == 200
    assert "Probeweg 1" in m.get(f"/v1/angebote/{a}/druck").text
    assert quelle.rufe == [(org, _ANMELDUNG)]


@pytest.mark.parametrize("org", [ORG, "markeb"])
def test_altes_angebot_druckt_die_einstellung(org):
    """Gesendet, bevor es das Abbild gab: die Einstellung, ohne Frage nach Firmendaten."""
    a = entwurf_in(org)
    g = speicher.angebot_senden(org, a, 1, 1, MENSCH, T, aussteller=_NEU)
    speicher._daten(org).angebote[a] = replace(g, aussteller=None)
    quelle = Quelle(_NEU)
    r = mit_firma(quelle, org).get(f"/v1/angebote/{a}/druck")
    assert r.status_code == 200 and AU.name in r.text and AU.hinweis in r.text and _NEU.name not in r.text
    assert quelle.rufe == []


def test_entwurf_zeigt_sofort_geaenderte_firmendaten():                           # Review Focus 2
    quelle = Quelle(_NEU)
    m, a = mit_firma(quelle), entwurf_id()
    assert "Probeweg 1" in m.get(f"/v1/angebote/{a}/druck").text
    quelle.antwort = Aussteller("Anders AG", "Neuweg 5", "", "")
    blatt = m.get(f"/v1/angebote/{a}/druck").text
    assert "Neuweg 5" in blatt and "Probeweg 1" not in blatt


def test_verworfenes_angebot_druckt_wie_ein_entwurf_und_laesst_sich_nicht_senden():
    quelle = Quelle(_NEU)
    m, a = mit_firma(quelle), entwurf_id()
    assert m.post(f"/v1/angebote/{a}/verwerfen", json={}).status_code == 200
    r = m.post(f"/v1/angebote/{a}/senden", json=_SENDEN)
    assert (r.status_code, r.json()) == (409, {"fehler": "Ein verworfenes Angebot lässt sich nicht senden."})
    assert quelle.rufe == []
    assert "Probeweg 1" in m.get(f"/v1/angebote/{a}/druck").text


@pytest.mark.parametrize("fehler, status", [(AusstellerNichtDa(), 503), (Abgelehnt(503), 503), (Abgelehnt(401), 401),
                                            (Abgelehnt(403), 403)])
def test_stoerung_beim_senden(fehler, status):
    vorher = _stand()
    m, a = mit_firma(Quelle(fehler)), entwurf_id()
    r = m.post(f"/v1/angebote/{a}/senden", json=_SENDEN)
    assert r.status_code == status and set(r.json()) == {"fehler"}
    if isinstance(fehler, AusstellerNichtDa):
        assert r.json()["fehler"] == str(fehler)
    d = m.get(f"/v1/angebote/{a}/druck")
    assert d.status_code == status
    for antwort in (r, d):
        assert antwort.headers.get("WWW-Authenticate") == ('Bearer realm="abrechnung"' if status == 401 else None)
    assert AU.name not in r.text + d.text
    assert speicher.angebot(ORG, a).stand == "entwurf" and _stand() == vorher


def test_zweites_senden_ohne_zugangsdienst():                                      # Review Focus 3
    quelle = Quelle(_NEU)
    m, a = mit_firma(quelle), entwurf_id()
    erst = m.post(f"/v1/angebote/{a}/senden", json=_SENDEN)
    vorher = _stand()
    quelle.antwort = AusstellerNichtDa()
    nochmal = m.post(f"/v1/angebote/{a}/senden", json=_SENDEN)
    assert (nochmal.status_code, nochmal.json()) == (200, erst.json())
    assert len(quelle.rufe) == 1 and _stand() == vorher


class _Dazwischen(Quelle):
    """Die Firmendaten, waehrend deren Lesen ein anderer Aufruf (`tun`) schon fertig wird."""

    def __init__(self, antwort, tun) -> None:
        super().__init__(antwort)
        self._tun = tun

    def firmendaten(self, organisation: str, anmeldung: str) -> Aussteller | None:
        self._tun()
        return super().firmendaten(organisation, anmeldung)


@pytest.mark.parametrize("antwort", [Aussteller("Anders AG", "Neuweg 5", "", ""), None, AusstellerNichtDa(),
                                     Abgelehnt(401), Abgelehnt(403)])
@pytest.mark.parametrize("org", [ORG, "markeb"])
def test_zwei_senden_zugleich_geben_dasselbe_angebot(org, antwort):
    """Der zweite Aufruf sah noch den Entwurf; waehrend er die Firmendaten liest, sendet der erste. Der zweite
    bekommt das gesendete Angebot unveraendert, gleich was seine Frage ergab, und nie einen 500."""
    a = entwurf_in(org)
    quelle = _Dazwischen(antwort, lambda: speicher.angebot_senden(org, a, 1, 1, MENSCH, T, aussteller=_NEU))
    r = mit_firma(quelle, org).post(f"/v1/angebote/{a}/senden", json=_SENDEN)
    assert (r.status_code, r.json()["stand"]) == (200, "gesendet")
    assert speicher.angebot(org, a).aussteller == _NEU
    assert [e.art for e in speicher.verlauf(org, 500)].count("angebot_gesendet") == \
        sum(x.nummer is not None for x in speicher.angebote(org))


@pytest.mark.parametrize("antwort", [_NEU, None, AusstellerNichtDa()])
def test_verwerfen_waehrend_des_sendens_ist_409(antwort):
    a = entwurf_in("markeb")
    quelle = _Dazwischen(antwort, lambda: speicher.angebot_verwerfen("markeb", a, MENSCH, T))
    r = mit_firma(quelle, "markeb").post(f"/v1/angebote/{a}/senden", json=_SENDEN)
    assert (r.status_code, r.json()) == (409, {"fehler": "Ein verworfenes Angebot lässt sich nicht senden."})


def test_ohne_heim_gibt_es_keinen_rueckfall():
    """Eine vergessene Heim-Marke fuehrt nie zu einem Aussteller, sondern zu 409."""
    ohne = TestClient(app_bauen(speicher, _wer, AU, uhr=lambda: T), headers={"x-test-wer": "mensch"})
    a = entwurf_id()
    r = ohne.post(f"/v1/angebote/{a}/senden", json=_SENDEN)
    assert (r.status_code, r.json()) == (409, {"fehler": str(AusstellerFehlt())})
    assert ohne.get(f"/v1/angebote/{a}/druck").status_code == 409
    assert ohne.get(f"/v1/angebote/{gesendet_id()}/druck").status_code == 200


@pytest.mark.parametrize("feld", [{"org": "markeb"}, {"organisation": "markeb"}, {"aussteller": {"name": "x"}},
                                  {"firmendaten": None}])
def test_organisation_nicht_aus_dem_rumpf(feld):
    quelle = Quelle(_NEU)
    r = mit_firma(quelle).post(f"/v1/angebote/{entwurf_id()}/senden", json={**_SENDEN, **feld})
    assert (r.status_code, r.json()) == (422, {"fehler": f"Unbekanntes Feld: {next(iter(feld))}."})
    assert quelle.rufe == [] and speicher.angebot(ORG, entwurf_id()).stand == "entwurf"


def test_firmendaten_ueber_den_grenzen_des_kerns_sind_verstaendlich():
    a = entwurf_id()
    r = mit_firma(Quelle(replace(_NEU, name="x" * 301))).post(f"/v1/angebote/{a}/senden", json=_SENDEN)
    assert (r.status_code, r.json()) == (422, {"fehler": "Die Firmendaten sind zu lang."})
    assert speicher.angebot(ORG, a).stand == "entwurf"


def test_zweimal_senden_ueber_die_schnittstelle_gibt_eine_nummer_und_einen_eintrag():   # Review Focus 3
    rumpf = senden_rumpf(c("mensch").get(f"/v1/angebote/{entwurf_id()}").json())
    erst = c("mensch").post(f"/v1/angebote/{entwurf_id()}/senden", json=rumpf).json()
    n = len(c("mensch").get("/v1/verlauf").json())
    nochmal = c("mensch").post(f"/v1/angebote/{erst['id']}/senden", json=rumpf)
    assert (nochmal.status_code, nochmal.json()) == (200, erst)
    assert len(c("mensch").get("/v1/verlauf").json()) == n


@pytest.mark.parametrize("rumpf", [
    {}, {"version": "1", "kunde_version": 1}, {"version": 1.0, "kunde_version": 1},
    {"version": True, "kunde_version": 1}, {"version": 1, "kunde_version": 1, "x": 1},
    {"version": 1}, {"kunde_version": 1}, {"version": 1, "kunde_version": "1"}, {"version": 1, "kunde_version": 1.0},
    {"version": 1, "kunde_version": True}, {"version": 1, "kunde_version": None},
])
def test_senden_verlangt_version_und_kunde_version_als_ganze_zahl(rumpf):
    vorher = _stand()
    assert c("mensch").post(f"/v1/angebote/{entwurf_id()}/senden", json=rumpf).status_code == 422
    assert vorher == _stand()


def test_nach_neuer_preisliste_kommt_der_mensch_weiter():
    """Entwurf zum Listenpreis, neue Fassung, Senden 422, Speichern ohne Preis nimmt den neuen, Senden 200."""
    m = c("mensch")
    zeilen = [{"schluessel": "beratung", "menge_hundertstel": 100}]
    a = m.post("/v1/angebote", json={"kunde_id": kunde(), "zeilen": zeilen}).json()
    neu = m.post("/v1/preisliste/fassungen", json={"gueltig_ab": T.date().isoformat(), "positionen": [
        {"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 14000, "text": ""}]})
    assert neu.status_code == 201
    s = m.post(f"/v1/angebote/{a['id']}/senden", json=senden_rumpf(a))
    assert (s.status_code, s.json()) == (422, {"fehler": "Die Preisliste hat sich geändert. Bitte den Entwurf neu speichern."})
    p = m.put(f"/v1/angebote/{a['id']}", json={"version": a["version"], "kunde_id": kunde(), "zeilen": zeilen})
    assert (p.status_code, p.json()["zeilen"][0]["einzelpreis_cent"], p.json()["abweichung"]) == (200, 14000, False)
    g = m.post(f"/v1/angebote/{a['id']}/senden", json=senden_rumpf(p.json()))
    assert (g.status_code, g.json()["stand"]) == (200, "gesendet")


def test_mensch_legt_fassung_kunde_und_paket_an():
    m = c("mensch")
    f = m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "positionen": [
        {"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 13000, "text": ""}]})
    assert f.status_code == 201
    assert f.json()["positionen"][0]["stand"] == "annahme"
    assert [k["gueltig_ab"] for k in m.get("/v1/preisliste").json()["kommende"]] == ["2027-01-01"]
    k = m.post("/v1/kunden", json={"rechnungsname": "Neu AG", "anschrift": "", "mail": "", "kontakt_ref": ""})
    assert k.status_code == 201 and k.json()["rechnungsname"] == "Neu AG"
    p = m.post("/v1/pakete", json={"name": "Klein", "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 100}]})
    assert p.status_code == 201 and p.json()["name"] == "Klein"


# --- Fix-Welle: jeder schreibende Weg verlangt JSON -----------------------------------------

_KEIN_JSON = {"fehler": "Der Rumpf muss JSON sein."}


@pytest.mark.parametrize("methode,weg,rumpf", SCHREIBEND)
@pytest.mark.parametrize("art", [None, "text/plain", "application/x-www-form-urlencoded", "multipart/form-data"])
def test_schreibender_weg_ohne_json_ist_415_und_aendert_nichts(methode, weg, rumpf, art):
    """Die Abwehr gegen Formulare fremder Seiten: ohne application/json kein Rumpf und keine Aenderung."""
    vorher = _stand()
    kopf = {} if art is None else {"content-type": art}
    # Auf einen Sales-Weg kommt nur Sales; ein Mensch bekaeme dort schon vorher 403.
    wer = "sales" if weg.startswith("/v1/sales/") else "mensch"
    r = c(wer).request(methode, fuellen(weg), content=b"{}", headers=kopf)
    assert (r.status_code, r.json()) == (415, _KEIN_JSON)
    assert vorher == _stand()


def test_json_mit_zeichensatz_gilt_als_json():
    r = c("mensch").post("/v1/kunden", content=b'{"rechnungsname": "Neu AG", "anschrift": "", "mail": "", "kontakt_ref": ""}',
                         headers={"content-type": "application/json; charset=utf-8"})
    assert r.status_code == 201


def test_415_erst_nach_401_und_403():
    assert nicht_angemeldet().post("/v1/kunden", content=b"{}", headers={"content-type": "text/plain"}).status_code == 401
    assert c("agent").post("/v1/kunden", content=b"{}", headers={"content-type": "text/plain"}).status_code == 403


def test_verwerfen_verlangt_ein_leeres_objekt():
    vorher = _stand()
    assert c("mensch").post(f"/v1/angebote/{entwurf_id()}/verwerfen", json={"grund": "x"}).status_code == 422
    assert vorher == _stand()
    assert c("mensch").post(f"/v1/angebote/{entwurf_id()}/verwerfen", json={}).json()["stand"] == "verworfen"


def test_fassung_gilt_ab_deutschem_tag():
    """Um 23:30 UTC am 31.12. gilt eine Fassung ab 01.01. schon: Preisliste, Agent und Senden."""
    silvester = datetime.fromisoformat("2026-12-31T23:30:00+00:00")
    s = SpeicherImGedaechtnis()
    s.fassung_anlegen(ORG, date(2027, 1, 1), [Position("beratung", "Beratung", "stunde", 13000, "")], MENSCH,
                      datetime.fromisoformat("2026-12-01T09:00:00+00:00"))
    k = s.kunde_anlegen(ORG, "Beispiel GmbH", "", "", "", MENSCH, silvester)
    nach_silvester = app_bauen(s, _wer, AU, uhr=lambda: silvester, heim=ORG)
    m = TestClient(nach_silvester, headers={"x-test-wer": "mensch"})
    p = m.get("/v1/preisliste").json()
    assert (p["fassung"]["gueltig_ab"], p["kommende"]) == ("2027-01-01", [])
    agent = TestClient(nach_silvester, headers={"x-test-wer": "agent"})
    r = agent.post("/v1/angebote", json={"kunde_id": k.id, "zeilen": [
        {"schluessel": "beratung", "menge_hundertstel": 100, "einzelpreis_cent": 13000}]})
    assert (r.status_code, r.json()["zeilen"][0]["einzelpreis_cent"]) == (201, 13000)
    g = m.post(f"/v1/angebote/{r.json()['id']}/senden",
               json={"version": r.json()["version"], "kunde_version": k.version}).json()
    assert (g["nummer"], g["gueltig_bis"], g["anzeige_stand"]) == ("AN-2027-0001", "2027-01-31", "gesendet")


# --- Aufgabe 2: Versionen, Kundenstand, Verlauf mit Grenze, Urheber-Kennung ------------------

_ENTWURF_ALT = "Der Entwurf wurde inzwischen geändert. Bitte neu laden."
_KUNDE_ALT = "Der Kunde wurde inzwischen geändert. Bitte neu laden."


def test_speichern_mit_alter_version_409():
    """Zwei Menschen laden Version 1; der erste speichert, der zweite bekommt 409."""
    a = menschen_entwurf([{"schluessel": "beratung", "menge_hundertstel": 100}])
    erste, zweite = c("mensch").get(f"/v1/angebote/{a}").json(), c("kollegin").get(f"/v1/angebote/{a}").json()
    assert erste["version"] == zweite["version"] == 1
    r1 = c("mensch").put(f"/v1/angebote/{a}", json={
        "version": erste["version"], "kunde_id": kunde(), "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 200}]})
    assert (r1.status_code, r1.json()["version"]) == (200, 2)
    vorher = _stand()
    r2 = c("kollegin").put(f"/v1/angebote/{a}", json={
        "version": zweite["version"], "kunde_id": anderer_kunde(), "gueltig_tage": 14,
        "zeilen": [{"schluessel": "einrichtung", "menge_hundertstel": 100}]})
    assert (r2.status_code, r2.json()) == (409, {"fehler": _ENTWURF_ALT})
    assert vorher == _stand()
    assert c("mensch").get(f"/v1/angebote/{a}").json() == r1.json()


def test_speichern_ohne_version_422():
    vorher = _stand()
    r = c("mensch").put(f"/v1/angebote/{entwurf_id()}", json={"kunde_id": kunde(), "zeilen": _ZEILE})
    assert (r.status_code, r.json()) == (422, {"fehler": "Pflichtfeld fehlt: version."})
    assert vorher == _stand()


@pytest.mark.parametrize("version", ["1", 1.0, True, None])
def test_version_streng(version):
    vorher = _stand()
    r = c("mensch").put(f"/v1/angebote/{entwurf_id()}", json={"version": version, "kunde_id": kunde(), "zeilen": _ZEILE})
    assert r.status_code == 422
    assert vorher == _stand()


def test_anlegen_kennt_keine_version():
    r = c("mensch").post("/v1/angebote", json={"version": 1, "kunde_id": kunde(), "zeilen": _ZEILE})
    assert (r.status_code, r.json()) == (422, {"fehler": "Unbekanntes Feld: version."})


def test_senden_nach_kundenaenderung_409():
    """Der Kunde wird nach dem Laden umbenannt: 409, nichts festgeschrieben, keine Nummer vergeben."""
    m = c("mensch")
    a = m.post("/v1/angebote", json={"kunde_id": kunde(), "zeilen": _ZEILE}).json()
    geladen = senden_rumpf(a)
    assert geladen["kunde_version"] == 1
    umbenannt = m.put(f"/v1/kunden/{kunde()}", json={"version": 1, "rechnungsname": "Umbenannt GmbH", "anschrift": "",
                                                     "mail": ""})
    assert (umbenannt.status_code, umbenannt.json()["version"]) == (200, 2)
    vorher = _stand()
    r = m.post(f"/v1/angebote/{a['id']}/senden", json=geladen)
    assert (r.status_code, r.json()) == (409, {"fehler": _KUNDE_ALT})
    assert vorher == _stand()
    g = m.post(f"/v1/angebote/{a['id']}/senden", json={**geladen, "kunde_version": umbenannt.json()["version"]})
    assert g.status_code == 200
    assert (g.json()["nummer"], g.json()["empfaenger_name"]) == ("AN-2026-0006", "Umbenannt GmbH")


def test_bilder_tragen_version_und_angelegt_von():
    m = c("mensch")
    assert all(set(k) == {"id", "rechnungsname", "anschrift", "mail", "kontakt_ref", "version", "steuernummer"}
               and k["version"] == 1 for k in m.get("/v1/kunden").json())
    for a in m.get("/v1/angebote").json():
        assert a["angelegt_von"] in ({"name": "Fenja", "art": "mensch"}, {"name": "Agent", "art": "agent"})
    assert m.get(f"/v1/angebote/{entwurf_id()}").json()["angelegt_von"] == {"name": "Agent", "art": "agent"}


class _Zaehlt:
    """Der echte Speicher; merkt sich, mit welcher Grenze der Verlauf gefragt wurde."""

    def __init__(self, echt: SpeicherImGedaechtnis) -> None:
        self._echt, self.grenzen = echt, []

    def __getattr__(self, name: str):
        return getattr(self._echt, name)

    def verlauf(self, org: str, hoechstens: int):
        self.grenzen.append(hoechstens)
        return self._echt.verlauf(org, hoechstens)


def test_verlauf_reicht_die_grenze_an_den_speicher():
    for i in range(120):
        speicher.kunde_anlegen(ORG, f"Kunde {i}", "", "", "", MENSCH, T)
    gezaehlt = _Zaehlt(speicher)
    v = TestClient(app_bauen(gezaehlt, _wer, AU, uhr=lambda: T), headers={"x-test-wer": "mensch"}).get("/v1/verlauf")
    assert gezaehlt.grenzen == [100]
    assert len(v.json()) == 100 and v.json()[0]["neu"] == "Kunde 119"


def test_angelegt_von_bleibt_wenn_der_eintrag_aus_dem_verlauf_faellt():
    a = c("agent").post("/v1/angebote", json={"kunde_id": kunde(), "zeilen": _ZEILE}).json()
    for i in range(101):
        speicher.kunde_anlegen(ORG, f"Kunde {i}", "", "", "", MENSCH, T)
    assert a["id"] not in [e["bezug"] for e in c("mensch").get("/v1/verlauf").json()]
    assert c("mensch").get(f"/v1/angebote/{a['id']}").json()["angelegt_von"] == {"name": "Agent", "art": "agent"}


_KENNUNG_MENSCH = "7e57" * 8
_KENNUNG_AGENT = "a9e7" * 8
_KENNUNG_SALES = "5a1e" * 8
_MIT_KENNUNG = {"mensch": Angemeldet(ORG, Urheber("Fenja", "mensch", _KENNUNG_MENSCH)),
                "agent": Angemeldet(ORG, Urheber("Agent", "agent", _KENNUNG_AGENT)),
                "sales": Angemeldet(ORG, Urheber("Sales", "agent", f"key:{_KENNUNG_SALES}"), sales=True)}


def test_kennung_nicht_in_antworten():
    """Mensch und Agent tragen eine Kennung; keine Antwort unter /v1 nennt das Feld oder den Wert."""
    s = beispiel(T)
    kennung_app = app_bauen(s, lambda r: _MIT_KENNUNG[r.headers["x-test-wer"]], AU, uhr=lambda: T,
                            quellen=quellen_attrappen(), heim=ORG)
    m = TestClient(kennung_app, headers={"x-test-wer": "mensch"})
    ag = TestClient(kennung_app, headers={"x-test-wer": "agent"})
    sa = TestClient(kennung_app, headers={"x-test-wer": "sales"})
    antworten = []

    def merken(r):
        assert r.status_code < 300, (r.request.url, r.text)
        antworten.append(r)
        return r.json()

    k = merken(m.post("/v1/kunden", json={"rechnungsname": "Neu AG", "anschrift": "", "mail": "", "kontakt_ref": ""}))
    merken(m.put(f"/v1/kunden/{k['id']}", json={"version": k["version"], "rechnungsname": "Neu AG & Co",
                                                 "anschrift": "", "mail": ""}))
    merken(m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "positionen": [
        {"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 13000, "text": ""}]}))
    merken(m.post("/v1/pakete", json={"name": "Klein", "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 100}]}))
    a = merken(ag.post("/v1/angebote", json={"kunde_id": k["id"], "zeilen": _ZEILE}))
    a = merken(m.put(f"/v1/angebote/{a['id']}", json={"version": a["version"], "kunde_id": k["id"], "zeilen": [
        {"schluessel": "beratung", "menge_hundertstel": 200}]}))
    merken(m.post(f"/v1/angebote/{a['id']}/senden", json={"version": a["version"], "kunde_version": 2}))
    merken(m.post(f"/v1/angebote/{a['id']}/entscheidung", json={"stand": "angenommen"}))
    weg = merken(ag.post("/v1/angebote", json={"kunde_id": k["id"], "zeilen": _ZEILE}))
    merken(m.post(f"/v1/angebote/{weg['id']}/verwerfen", json={}))
    merken(m.post(f"/v1/angebote/{a['id']}/berichtigen", json={"stand": "abgelehnt", "grund": "widerrufen"}))
    zurueck = merken(m.post("/v1/angebote", json={"kunde_id": k["id"], "zeilen": _ZEILE}))
    merken(m.post(f"/v1/angebote/{zurueck['id']}/senden", json={"version": zurueck["version"], "kunde_version": 2}))
    merken(m.post(f"/v1/angebote/{zurueck['id']}/zurueckziehen", json={"grund": "Kunde hat abgesagt"}))
    kommend = next(f["id"] for f in m.get("/v1/preisliste").json()["kommende"])
    merken(m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-02-01", "ersetzt": kommend, "positionen": [
        {"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 13500, "text": ""}]}))
    merken(m.post(f"/v1/pakete/{s.pakete(ORG)[0].id}/ausblenden", json={}))
    projekt = merken(ag.post("/v1/angebote", json={"projekt_ref": "probe-projekt", "kontakt_ref": "lead-1",
                                                   "zeilen": _ZEILE}))
    merken(m.post(f"/v1/angebote/{projekt['id']}/senden", json={"version": projekt["version"],
                                                                 "empfaenger_name": "Probe GmbH"}))
    merken(m.post(f"/v1/angebote/{projekt['id']}/entscheidung", json={"stand": "angenommen"}))
    merken(m.post(f"/v1/angebote/{projekt['id']}/vertrag", json={"rechnungsname": "Probe GmbH"}))
    folge = merken(ag.post("/v1/angebote", json={"projekt_ref": "probe-projekt", "kontakt_ref": "lead-1",
                                                 "zeilen": _ZEILE}))
    merken(m.post(f"/v1/angebote/{folge['id']}/senden", json={"version": folge["version"],
                                                               "empfaenger_name": "Probe GmbH"}))
    merken(m.post(f"/v1/angebote/{folge['id']}/entscheidung", json={"stand": "angenommen"}))
    merken(sa.post(f"/v1/sales/angebote/{folge['id']}/vertrag", json={"kontakt_ref": "lead-1",
                                                                       "wer": "Probe Mensch"}))

    gelesen = set()
    for route in kennung_app.routes:
        if isinstance(route, APIRoute) and route.path.startswith("/v1") and "GET" in route.methods:
            # Die Sales-Wege liest nur Sales (mit seiner Kennung), alle anderen lesen Mensch und Agent.
            # Sales liest nur Angebote seines Kontakts (lead-1): das Folgeangebot an das Projekt.
            von_sales = route.path.startswith("/v1/sales/")
            pfad = (route.path.replace("{angebot_id}", folge["id"] if von_sales else a["id"])
                    .replace("{slug}", "probe-projekt").replace("{kontakt_ref}", "lead-1" if von_sales else KONTAKT))
            for client in ((sa,) if von_sales else (m, ag)):
                r = client.get(pfad, params={"kontakt_ref": "lead-1"} if von_sales else None)
                assert r.status_code == 200, pfad
                antworten.append(r)
            gelesen.add(route.path)
    assert {"/v1/ich", "/v1/verlauf", "/v1/angebote/{angebot_id}", "/v1/angebote/{angebot_id}/druck",
            "/v1/vertraege", "/v1/quellen/projekte/{slug}", "/v1/quellen/kontakte/{kontakt_ref}",
            "/v1/quellen/kontakte/{kontakt_ref}/mails", "/v1/sales/kontakte/{kontakt_ref}/angebote",
            "/v1/sales/angebote/{angebot_id}/druck"} <= gelesen
    assert [v["unterschrieben_von"] for v in m.get("/v1/vertraege").json()] == [
        {"name": "Probe Mensch", "art": "mensch"}, {"name": "Fenja", "art": "mensch"}]

    for r in antworten:
        for verboten in ("kennung", _KENNUNG_MENSCH, _KENNUNG_AGENT, _KENNUNG_SALES):
            assert verboten not in r.text, (r.request.url, verboten)
    # Die Kennungen sind wirklich angekommen: im Verlauf des Speichers stehen sie.
    assert {e.urheber.kennung for e in s.verlauf(ORG, 500)} >= {_KENNUNG_MENSCH, _KENNUNG_AGENT,
                                                                 f"key:{_KENNUNG_SALES}"}


# --- Aufgabe 5: Zutritt ueber den Einlass, Fehlerbilder des Speichers, Grenze des Rumpfs ------

SCHLUESSEL = "dienst-schluessel-0123456789abcdefghij"     # erfunden
MITGLIED, PROGRAMM = "mitglied-wert", "vmk_programm-wert"
_KONTO, _KEY = "5a7c0e11b2d34f6a8b9c0d1e2f3a4b5c", "9f8e7d6c5b4a39281706f5e4d3c2b1a0"


def _holen() -> Holen:
    return Holen({MITGLIED: auskunft(ORG, "member", _KONTO), PROGRAMM: auskunft(ORG, "key", _KEY)})


def mit_einlass(stufe: str = "scharf", holen: Holen | None = None, schluessel: str | None = SCHLUESSEL) -> FastAPI:
    """Die App ueber dem Speicher dieses Tests, angemeldet wird ueber den Einlass."""
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen or _holen()), ORG, schluessel)
    return app_bauen(speicher, wer, AU, uhr=lambda: T)


def mit_wert(a: FastAPI, wert: str) -> TestClient:
    return TestClient(a, headers={"authorization": f"Bearer {wert}"})


@pytest.mark.parametrize("methode,weg,rumpf", SCHREIBEND)
def test_programm_schluessel_bekommt_403_auf_allen_schreibenden_wegen(methode, weg, rumpf):
    vorher = _stand()
    r = mit_wert(mit_einlass(), PROGRAMM).request(methode, fuellen(weg), json=fuellen(rumpf))
    assert r.status_code == 403
    assert vorher == _stand()


def test_programm_schluessel_liest_und_entwirft_zum_listenpreis():
    p = mit_wert(mit_einlass(), PROGRAMM)
    assert p.get("/v1/ich").json() == {"name": "Schlüssel 9f8e7d6c", "art": "agent",
                                       "darf": ["lesen", "angebot_entwerfen"]}
    assert p.get("/v1/preisliste").status_code == 200
    r = p.post("/v1/angebote", json={"kunde_id": kunde(), "zeilen": _ZEILE})
    assert (r.status_code, r.json()["summe_cent"], r.json()["angelegt_von"]) == \
        (201, 12000, {"name": "Schlüssel 9f8e7d6c", "art": "agent"})
    eintrag = next(e for e in speicher.verlauf(ORG, 5) if e.bezug == r.json()["id"])
    assert eintrag.urheber == Urheber("Schlüssel 9f8e7d6c", "agent", f"key:{_KEY}")


def test_mitglied_handelt_als_mensch_und_der_verlauf_kennt_das_konto():
    r = mit_wert(mit_einlass(), MITGLIED).post("/v1/kunden", json={"rechnungsname": "Neu AG", "anschrift": "",
                                                                  "mail": "", "kontakt_ref": ""})
    assert r.status_code == 201
    assert speicher.verlauf(ORG, 1)[0].urheber == Urheber("Konto 5a7c0e11", "mensch", f"member:{_KONTO}")


@pytest.mark.parametrize("stufe", ["aus", "melden"])
def test_dienst_schluessel_handelt_als_betreiber(stufe):
    holen = _holen()
    r = mit_wert(mit_einlass(stufe, holen), SCHLUESSEL).get("/v1/ich")
    assert (r.status_code, r.json()["name"], r.json()["art"]) == (200, "Betreiber", "mensch")
    assert holen.werte == []


_401 = {"fehler": "Nicht angemeldet."}
_403 = {"fehler": "Kein Zugang zur Abrechnung."}
_503 = {"fehler": "Anmeldung gerade nicht prüfbar."}
_REALM = 'Bearer realm="abrechnung"'


def test_401_403_503_mit_kopf_und_festem_text():
    holen = Holen({MITGLIED: auskunft(ORG, "member", _KONTO, bereiche=("marketing",))})
    a = mit_einlass("scharf", holen)
    ohne = TestClient(a).get("/v1/ich")
    assert (ohne.status_code, ohne.json(), ohne.headers["www-authenticate"]) == (401, _401, _REALM)
    kein = mit_wert(a, MITGLIED).get("/v1/ich")
    assert (kein.status_code, kein.json()) == (403, _403)
    stumm = mit_wert(a, "anderer-wert").get("/v1/ich")
    assert (stumm.status_code, stumm.json()) == (503, _503)
    for r in (ohne, kein, stumm):
        assert r.headers["x-content-type-options"] == "nosniff"
    assert "www-authenticate" not in kein.headers and "www-authenticate" not in stumm.headers


def test_nicht_angemeldet_traegt_den_kopf_auch_ohne_einlass():
    r = nicht_angemeldet().get("/v1/ich")
    assert (r.status_code, r.json(), r.headers["www-authenticate"]) == (401, _401, _REALM)


@pytest.mark.parametrize("stufe", ["aus", "melden", "scharf"])
@pytest.mark.parametrize("wert", ["geheim\rwert-1234", "geheim wert-1234", "geheim" + "x" * 9000,
                                  "geheim-wert-1234", "vmk_geheim-wert-1234", SCHLUESSEL + "geheim"])
def test_kein_fehlertext_und_keine_logzeile_nennt_den_wert(caplog, stufe, wert):
    caplog.set_level(logging.DEBUG)
    a = mit_einlass(stufe, Holen({"geheim-wert-1234": (401, b""),
                                  "vmk_geheim-wert-1234": auskunft(ORG, "key", _KEY, bereiche=())}))
    antworten = [TestClient(a, headers={"authorization": f"Bearer {wert}"}).request(m, p, json={})
                 for m, p in (("GET", "/v1/ich"), ("POST", "/v1/kunden"), ("GET", "/v1/angebote/x"))]
    assert {r.status_code for r in antworten} <= {401, 403, 503}
    log = caplog.text + "".join(str(s.exc_info) + str(s.exc_text) for s in caplog.records)
    for teil in (wert, wert.split()[0], wert.split("\r")[0], "geheim"):
        for r in antworten:
            assert teil not in r.text and teil not in str(r.headers), teil
        assert teil not in log, teil


class _Kaputt:
    """Der echte Speicher, nur scheitert `kunden` mit `fehler`."""

    def __init__(self, echt: SpeicherImGedaechtnis, fehler: Exception) -> None:
        self._echt, self._fehler = echt, fehler

    def __getattr__(self, name: str):
        return getattr(self._echt, name)

    def kunden(self, org: str):
        try:
            raise RuntimeError("Datenbank meldet geheim")
        except RuntimeError:
            raise self._fehler from None


def _kaputt(fehler: Exception) -> TestClient:
    return TestClient(app_bauen(_Kaputt(speicher, fehler), _wer, AU, uhr=lambda: T), headers={"x-test-wer": "mensch"})


def test_gestoerter_speicher_ist_503_mit_festem_text(caplog):
    caplog.set_level(logging.DEBUG)
    r = _kaputt(Gestoert(GESTOERT)).get("/v1/kunden")
    assert (r.status_code, r.json()) == (503, {"fehler": GESTOERT})
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "geheim" not in caplog.text and not [s for s in caplog.records if s.exc_info]


def test_schlichter_wertfehler_aus_dem_speicher_ist_500_ohne_seinen_text(caplog):
    """Ein schlichtes ValueError aus dem Speicher ist ein Fehler im Dienst, keine Eingabe des Nutzers."""
    caplog.set_level(logging.DEBUG)
    r = _kaputt(ValueError("geheim")).get("/v1/kunden")
    assert (r.status_code, r.json()) == (500, {"fehler": "Interner Fehler."})
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "geheim" not in r.text and "geheim" not in caplog.text
    assert not [s for s in caplog.records if s.exc_info]


@pytest.mark.parametrize("fehler,status", [(Ungueltig("Rechnungsname fehlt."), 422),
                                          (Gesperrt("Schon gesendet."), 409)])
def test_bestimmte_wertfehler_bleiben_eingaben(fehler, status):
    r = _kaputt(fehler).get("/v1/kunden")
    assert (r.status_code, r.json()) == (status, {"fehler": str(fehler)})


_KUNDE_NEU = {"rechnungsname": "Neu AG", "anschrift": "", "mail": "", "kontakt_ref": ""}


def _aufgefuellt(groesse: int) -> bytes:
    """Ein gueltiger Rumpf fuer /v1/kunden, mit Leerzeichen auf genau `groesse` Bytes gebracht."""
    roh = json.dumps(_KUNDE_NEU).encode()
    return roh + b" " * (groesse - len(roh))


def test_rumpf_ueber_der_grenze_ist_413_und_aendert_nichts():
    vorher = _stand()
    r = c("mensch").post("/v1/kunden", content=_aufgefuellt(dienst.RUMPF_MAX + 1),
                         headers={"content-type": "application/json"})
    assert (r.status_code, r.json()) == (413, {"fehler": "Der Rumpf ist zu groß."})
    assert vorher == _stand()


def test_rumpf_genau_an_der_grenze_geht():
    assert dienst.RUMPF_MAX == 262144
    r = c("mensch").post("/v1/kunden", content=_aufgefuellt(dienst.RUMPF_MAX),
                         headers={"content-type": "application/json"})
    assert r.status_code == 201


def test_413_erst_nach_401_und_403():
    gross = {"content": _aufgefuellt(dienst.RUMPF_MAX + 1), "headers": {"content-type": "application/json"}}
    assert nicht_angemeldet().post("/v1/kunden", **gross).status_code == 401
    assert c("agent").post("/v1/kunden", **gross).status_code == 403


async def _asgi(a: FastAPI, laenge: str | None, stuecke: int, stueck: int) -> tuple[int, int]:
    """Schickt einen Rumpf aus `stuecke` Stuecken je `stueck` Bytes direkt an die App. Gibt den
    Status zurueck und wie viele Stuecke die App gelesen hat."""
    koepfe = [(b"content-type", b"application/json"), (b"x-test-wer", b"mensch")]
    if laenge is not None:
        koepfe.append((b"content-length", laenge.encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
             "scheme": "http", "path": "/v1/kunden", "raw_path": b"/v1/kunden", "query_string": b"",
             "root_path": "", "headers": koepfe, "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8176)}
    gelesen, status = 0, 0

    async def receive():
        nonlocal gelesen
        if gelesen >= stuecke:
            return {"type": "http.disconnect"}
        gelesen += 1
        return {"type": "http.request", "body": b" " * stueck, "more_body": gelesen < stuecke}

    async def send(nachricht):
        nonlocal status
        if nachricht["type"] == "http.response.start":
            status = nachricht["status"]

    await a(scope, receive, send)
    return status, gelesen


@pytest.mark.parametrize("laenge", [None, "10"])
def test_gestueckelter_rumpf_wird_nur_bis_zur_grenze_gelesen(laenge):
    """Ohne (oder mit falscher) Content-Length liest die App hoechstens bis knapp ueber die Grenze."""
    vorher = _stand()
    status, gelesen = anyio.run(_asgi, app, laenge, 1000, 65536)
    assert status == 413
    assert gelesen <= dienst.RUMPF_MAX // 65536 + 1
    assert vorher == _stand()


@pytest.mark.parametrize("laenge", ["262145", "99999999999999999999", "9" * 5000, "abc", "-1", "١٠"])
def test_grosse_oder_kaputte_laenge_wird_gar_nicht_gelesen(laenge):
    status, gelesen = anyio.run(_asgi, app, laenge, 10, 65536)
    assert (status, gelesen) == (413, 0)


def test_gesund_ohne_anmeldung_und_ohne_mehr():
    for a in (app, mit_einlass("scharf", Holen())):
        r = TestClient(a).get("/gesund")
        assert (r.status_code, r.content) == (200, b'{"gesund":true}')
        assert "set-cookie" not in r.headers and "www-authenticate" not in r.headers
    assert TestClient(app).post("/gesund", json={}).status_code == 405


# --- main ------------------------------------------------------------------------------------

_DSN = "postgresql://abrechnung_dienst:geheimes-wort@127.0.0.1:5432/postgres"
_AUSSTELLER = {"name": "<Betrieb>", "anschrift": "<Strasse 1>", "mail": "", "hinweis": "<Satz zur Umsatzsteuer>"}
_UMGEBUNG = ("ABRECHNUNG_DSN_FILE", "ABRECHNUNG_AUSSTELLER_FILE", "ABRECHNUNG_SCHLUESSEL_FILE", "ABRECHNUNG_HOST",
             "ABRECHNUNG_PORT", "VIBEMIND_ZUGANG_ORGANISATION", "VIBEMIND_ZUGANG_URL",
             "VIBEMIND_ZUGANG_STUFE_ABRECHNUNG", "ABRECHNUNG_PM_URL", "ABRECHNUNG_PM_TOKEN_FILE",
             "ABRECHNUNG_SALES_SCHEMA", "ABRECHNUNG_SALES_KENNUNG")
_PM_TOKEN = "pm-token-abrechnung-main-0123456789abcdef"      # erfunden
_GEDAEMPFT = {"httpx": logging.WARNING, "httpcore": logging.WARNING, "psycopg": logging.CRITICAL,
              "psycopg.pool": logging.CRITICAL}


@pytest.fixture()
def umgebung(monkeypatch, tmp_path) -> Path:
    for name in _UMGEBUNG:
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "dsn").write_text(_DSN + "\n", encoding="utf-8")
    (tmp_path / "aussteller.json").write_text(json.dumps(_AUSSTELLER), encoding="utf-8")
    (tmp_path / "schluessel").write_text(SCHLUESSEL + "\n", encoding="utf-8")
    monkeypatch.setenv("ABRECHNUNG_DSN_FILE", str(tmp_path / "dsn"))
    monkeypatch.setenv("ABRECHNUNG_AUSSTELLER_FILE", str(tmp_path / "aussteller.json"))
    monkeypatch.setenv("ABRECHNUNG_SCHLUESSEL_FILE", str(tmp_path / "schluessel"))
    monkeypatch.setenv("VIBEMIND_ZUGANG_ORGANISATION", ORG)
    monkeypatch.setenv("VIBEMIND_ZUGANG_URL", "https://zugang.example.invalid")
    monkeypatch.setenv("VIBEMIND_ZUGANG_STUFE_ABRECHNUNG", "melden")
    return tmp_path


class _Pool:
    """Statt des echten Pools: merkt sich, wie er gebaut und ob er geschlossen wurde."""

    gebaut: list[_Pool] = []

    def __init__(self, dsn: str, **angaben) -> None:
        self.dsn, self.angaben, self.geschlossen = dsn, angaben, False
        _Pool.gebaut.append(self)

    def close(self, *args, **kwargs) -> None:
        self.geschlossen = True


@pytest.fixture()
def ersetzt(monkeypatch):
    """Pool, Server und Einlass ersetzt; liefert, was main damit gebaut hat."""
    import psycopg_pool
    import uvicorn

    from spaces.zugang import einlass as einlass_modul

    _Pool.gebaut = []
    gebaut: dict = {"einlaesse": [], "app_bauen": [], "holen": _holen()}
    echt_einlass, echt_app_bauen = einlass_modul.Einlass, dienst.app_bauen

    class _Einlass(echt_einlass):
        def __init__(self, einstellungen, **angaben) -> None:
            assert angaben == {}            # main reicht nichts weiter, nur die Einstellungen
            super().__init__(einstellungen, holen=gebaut["holen"])
            gebaut["einlaesse"].append(self)

    def _app_bauen(*args, **kwargs):
        gebaut["app_bauen"].append((args, kwargs))
        return echt_app_bauen(*args, **kwargs)

    def _run(a, **angaben):
        gebaut.update(app=a, run=angaben, pool_offen=not _Pool.gebaut[-1].geschlossen)
        # Waehrend der Server laeuft: Seiten nur mit Anmeldung, der eigene Schluessel bleibt im Dienst.
        gebaut["seite"] = TestClient(a).get("/").status_code
        gebaut["schluessel"] = mit_wert(a, SCHLUESSEL).get("/v1/ich").json()
        gebaut["mitglied"] = mit_wert(a, MITGLIED).get("/v1/ich").json()
        gebaut["gesund"] = TestClient(a).get("/gesund").status_code

    monkeypatch.setattr(psycopg_pool, "ConnectionPool", _Pool)
    monkeypatch.setattr(uvicorn, "run", _run)
    monkeypatch.setattr(einlass_modul, "Einlass", _Einlass)
    monkeypatch.setattr(dienst, "app_bauen", _app_bauen)
    # main stellt Logger dieses Prozesses um; danach gelten wieder die Stufen von vorher.
    stufen = {name: logging.getLogger(name).level for name in _GEDAEMPFT}
    yield gebaut
    for name, stufe in stufen.items():
        logging.getLogger(name).setLevel(stufe)


def test_main_baut_alles_zusammen(umgebung, ersetzt, capsys):
    assert dienst.main([]) == 0
    [pool] = _Pool.gebaut
    assert pool.dsn == _DSN and (pool.angaben["min_size"], pool.angaben["max_size"]) == (1, 4)
    assert ersetzt["pool_offen"] and pool.geschlossen
    [(args, kwargs)] = ersetzt["app_bauen"]
    speicher_, _wer_, aussteller_ = args
    assert isinstance(speicher_, PgSpeicher) and speicher_._pool is pool
    assert aussteller_ == Aussteller(**_AUSSTELLER)
    assert kwargs["seiten_offen"] is False and kwargs["heim"] == ORG
    assert isinstance(kwargs["firmendaten"], ZugangFirmendaten)
    [einlass] = ersetzt["einlaesse"]
    assert (einlass.einstellungen.dienst, einlass.einstellungen.stufe, einlass.einstellungen.organisation) == \
        ("abrechnung", "melden", ORG)
    assert (ersetzt["run"]["host"], ersetzt["run"]["port"], ersetzt["run"]["access_log"]) == ("127.0.0.1", 8176, False)
    assert ersetzt["seite"] == 401 and ersetzt["gesund"] == 200
    assert (ersetzt["schluessel"]["name"], ersetzt["mitglied"]["name"]) == ("Betreiber", "Konto 5a7c0e11")
    assert ersetzt["holen"].werte == [MITGLIED]          # der Dienst-Schluessel ging nie an den Einlass
    ausgabe = capsys.readouterr()
    assert SCHLUESSEL not in ausgabe.out + ausgabe.err and "geheimes-wort" not in ausgabe.out + ausgabe.err
    # Ohne ABRECHNUNG_PM_URL ist pm aus; Sales liest ueber denselben Pool im Schema der Vorgabe.
    quellen = kwargs["quellen"]
    assert isinstance(quellen, Quellen) and quellen.pm is None
    assert isinstance(quellen.sales, SalesLeser) and quellen.sales._pool is pool
    assert quellen.sales.kontakt_satz == SalesLeser(pool, "sales").kontakt_satz   # type: ignore[arg-type]


def test_main_baut_die_quellen_mit_pm_und_schliesst_den_pm_leser(umgebung, ersetzt, monkeypatch, capsys):
    (umgebung / "pm-token").write_text(_PM_TOKEN + "\n", encoding="utf-8")
    monkeypatch.setenv("ABRECHNUNG_PM_URL", "https://pm.example.invalid/mcp")
    monkeypatch.setenv("ABRECHNUNG_PM_TOKEN_FILE", str(umgebung / "pm-token"))
    monkeypatch.setenv("ABRECHNUNG_SALES_SCHEMA", "sales_probe")
    assert dienst.main([]) == 0
    [pool] = _Pool.gebaut
    [(_args, kwargs)] = ersetzt["app_bauen"]
    quellen = kwargs["quellen"]
    assert isinstance(quellen.pm, PmLeser)
    assert quellen.pm._client.is_closed                  # im finally geschlossen
    assert isinstance(quellen.sales, SalesLeser) and quellen.sales._pool is pool
    assert quellen.sales.kontakt_satz == SalesLeser(pool, "sales_probe").kontakt_satz   # type: ignore[arg-type]
    assert quellen.sales.mails_satz == SalesLeser(pool, "sales_probe").mails_satz       # type: ignore[arg-type]
    assert quellen.sales.kontakt_satz != SalesLeser(pool, "sales").kontakt_satz          # type: ignore[arg-type]
    ausgabe = capsys.readouterr()
    assert _PM_TOKEN not in ausgabe.out + ausgabe.err and "pm.example.invalid" not in ausgabe.out + ausgabe.err


def test_main_schliesst_den_pm_leser_auch_wenn_der_server_scheitert(umgebung, ersetzt, monkeypatch):
    import uvicorn

    (umgebung / "pm-token").write_text(_PM_TOKEN + "\n", encoding="utf-8")
    monkeypatch.setenv("ABRECHNUNG_PM_URL", "https://pm.example.invalid/mcp")
    monkeypatch.setenv("ABRECHNUNG_PM_TOKEN_FILE", str(umgebung / "pm-token"))

    def _scheitert(a, **angaben):
        raise RuntimeError("Server gescheitert")

    monkeypatch.setattr(uvicorn, "run", _scheitert)
    with pytest.raises(RuntimeError):
        dienst.main([])
    [(_args, kwargs)] = ersetzt["app_bauen"]
    assert kwargs["quellen"].pm._client.is_closed and _Pool.gebaut[-1].geschlossen


def test_main_daempft_die_logger_von_httpx_und_psycopg(umgebung, ersetzt):
    """Diese Logger nennten Adresse von pm-claw oder Texte der Datenbank (libpq); main laesst sie nur
    noch bei Warnungen (httpx) bzw. gar nicht mehr (psycopg) ins Log."""
    for name in _GEDAEMPFT:
        logging.getLogger(name).setLevel(logging.NOTSET)
    assert dienst.main([]) == 0
    assert {name: logging.getLogger(name).level for name in _GEDAEMPFT} == _GEDAEMPFT
    assert not logging.getLogger("psycopg.pool").isEnabledFor(logging.ERROR)
    assert not logging.getLogger("psycopg").isEnabledFor(logging.ERROR)
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)


def test_main_gibt_dem_pool_zeitgrenzen_fuer_sperren_und_anweisungen(umgebung, ersetzt):
    """Ohne lock_timeout wartete eine Anfrage beliebig lange auf eine Sperre, und die Abbildung von
    LockNotAvailable auf 409 griffe im Betrieb nie. Dieselben Werte wie die Probe des Speichers."""
    assert dienst.main([]) == 0
    [pool] = _Pool.gebaut
    assert pool.angaben["kwargs"] == {"options": "-c lock_timeout=5000 -c statement_timeout=15000"}
    assert pool.angaben["kwargs"]["options"] == speicher_probe._ZEITGRENZEN


@pytest.mark.parametrize("stufe, adresse, warnt", [
    ("melden", "", True), ("scharf", "", True), ("melden", "http://zugang.example.invalid", True),
    ("scharf", "https://zugang.example.invalid/?x=1", True), ("melden", "https://zugang.example.invalid", False),
    ("scharf", "http://127.0.0.1:8173", False), ("aus", "", False),
])
def test_main_warnt_beim_start_ohne_gueltige_adresse_des_zugangs(umgebung, ersetzt, monkeypatch, caplog, stufe,
                                                                  adresse, warnt):
    monkeypatch.setenv("VIBEMIND_ZUGANG_STUFE_ABRECHNUNG", stufe)
    monkeypatch.setenv("VIBEMIND_ZUGANG_URL", adresse)
    with caplog.at_level(logging.WARNING, logger="abrechnung"):
        assert dienst.main([]) == 0
    warnungen = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING and r.name == "abrechnung"]
    if warnt:
        assert warnungen == [f"Abrechnung startet auf der Stufe {stufe} ohne gültige VIBEMIND_ZUGANG_URL: "
                             + ("auf scharf antwortet der Dienst auf jede Anfrage mit 503." if stufe == "scharf" else
                                "auf melden kommt nur der Dienst-Schlüssel hinein.")]
    else:
        assert warnungen == []
    # Die Firmendaten kommen von derselben Adresse; ohne gueltige gibt es keine Quelle.
    [(_args, kwargs)] = ersetzt["app_bauen"]
    ohne_adresse = adresse in ("", "http://zugang.example.invalid", "https://zugang.example.invalid/?x=1")
    assert (kwargs["firmendaten"] is None) == ohne_adresse
    text = " ".join(r.getMessage() for r in caplog.records)
    for verboten in (str(umgebung), "zugang.example.invalid", "127.0.0.1:8173", SCHLUESSEL, "geheimes-wort"):
        assert verboten not in text


def test_main_schliesst_den_pool_auch_wenn_der_server_scheitert(umgebung, ersetzt, monkeypatch):
    import uvicorn

    def _scheitert(a, **angaben):
        raise RuntimeError("Server gescheitert")

    monkeypatch.setattr(uvicorn, "run", _scheitert)
    with pytest.raises(RuntimeError):
        dienst.main([])
    assert _Pool.gebaut[-1].geschlossen


@pytest.mark.parametrize("aenderung", [
    {"ABRECHNUNG_DSN_FILE": None}, {"ABRECHNUNG_AUSSTELLER_FILE": "gibtsnicht.json"},
    {"ABRECHNUNG_SCHLUESSEL_FILE": None}, {"VIBEMIND_ZUGANG_ORGANISATION": "Kein Kurzname"},
    {"ABRECHNUNG_PORT": "70000"},
])
def test_main_scheitert_an_den_einstellungen_mit_einer_zeile(umgebung, ersetzt, monkeypatch, capsys, aenderung):
    for name, wert in aenderung.items():
        if wert is None:
            monkeypatch.delenv(name)
        else:
            monkeypatch.setenv(name, wert)
    rueckgabe = dienst.main([])
    ausgabe = capsys.readouterr()
    assert rueckgabe != 0
    assert ausgabe.out == ""
    zeilen = ausgabe.err.splitlines()
    assert len(zeilen) == 1 and next(iter(aenderung)) in zeilen[0]
    assert "Traceback" not in ausgabe.err
    for verboten in (str(umgebung), "geheimes-wort", SCHLUESSEL, "gibtsnicht"):
        assert verboten not in ausgabe.err
    assert _Pool.gebaut == [] and "app" not in ersetzt


def test_main_nimmt_keine_angaben_auf_der_befehlszeile(umgebung, ersetzt):
    """Geheimnisse kommen nur aus Dateien; eine Angabe auf der Befehlszeile gibt es nicht."""
    with pytest.raises(SystemExit):
        dienst.main(["--dsn-datei", "x"])
    assert _Pool.gebaut == []


@pytest.mark.filterwarnings("ignore:.*found in sys.modules after import of package:RuntimeWarning")
def test_start_als_modul_bildet_die_ablehnung_ab(umgebung, ersetzt, monkeypatch):
    """`python -m spaces.abrechnung.dienst` laeuft als `__main__`, zutritt.py aber wirft `Abgelehnt`
    aus `spaces.abrechnung.dienst`: der Start muss die App aus diesem Modul bauen, sonst wird jede
    Ablehnung ein 500."""
    monkeypatch.setattr(sys, "argv", ["dienst"])
    with pytest.raises(SystemExit) as info:
        runpy.run_module("spaces.abrechnung.dienst", run_name="__main__")
    assert info.value.code == 0
    assert ersetzt["seite"] == 401 and len(ersetzt["app_bauen"]) == 1


# --- Entscheidungen 05.12.: Zurueckziehen, Berichtigen, Ablauf, Ersetzen, Ausblenden ---------

_ABGELAUFEN = "Das Angebot ist seit dem 26.11.2026 abgelaufen. Annehmen nur nach Bestätigung."   # gueltig_bis 25.11.
_NUR_GESENDETES = "Zurückziehen lässt sich nur ein gesendetes Angebot."
_NUR_ENTSCHEIDUNG = "Berichtigen lässt sich nur ein angenommenes oder abgelehntes Angebot."
_AUSGEBLENDET = "Dieses Paket ist ausgeblendet."
_NEUE_HANDLUNGEN = {"angebot_zurueckziehen", "angebot_berichtigen"}
_BERATUNG = [{"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 13000, "text": ""}]
_NEUE_WEGE = [w for w in SCHREIBEND
              if w[1].endswith(("/zurueckziehen", "/berichtigen", "/ausblenden", "/entscheidung"))
              or w[1].startswith(("/v1/kunden/", "/v1/preisliste"))]


def _eintraege(art: str) -> list[dict]:
    return [e for e in c("mensch").get("/v1/verlauf").json() if e["art"] == art]


def test_ich_nennt_die_neuen_handlungen_nur_beim_menschen():
    mensch, agent = c("mensch").get("/v1/ich").json()["darf"], c("agent").get("/v1/ich").json()["darf"]
    assert mensch == list(HANDLUNGEN) and _NEUE_HANDLUNGEN <= set(mensch)
    assert not _NEUE_HANDLUNGEN & set(agent)


def test_die_neuen_wege_sind_alle_in_der_liste():
    assert {w[1].rsplit("/", 1)[-1] for w in _NEUE_WEGE} >= {"zurueckziehen", "berichtigen", "ausblenden",
                                                            "entscheidung", "fassungen", "{kunde}"}


@pytest.mark.parametrize("methode,weg,rumpf", _NEUE_WEGE)
def test_agent_bekommt_403_vor_dem_rumpf_auf_den_neuen_wegen(methode, weg, rumpf):   # Review Focus 4
    """Mit einem Rumpf, der beim Menschen ginge, und mit einem kaputten: immer 403, nichts im Verlauf."""
    vorher = _stand()
    for art in ({"json": fuellen(rumpf)}, {"content": b"kaputt", "headers": {"content-type": "application/json"}}):
        r = c("agent").request(methode, fuellen(weg), **art)
        assert (r.status_code, r.json()) == (403, {"fehler": "Das ist nicht erlaubt."})
    assert vorher == _stand()


@pytest.mark.parametrize("methode,weg,rumpf", _NEUE_WEGE)
def test_dieselben_ruempfe_gehen_beim_menschen(methode, weg, rumpf):
    """Gegenprobe zu Review Focus 4: Die 403 des Agenten liegt an der Art, nicht am Rumpf."""
    assert c("mensch").request(methode, fuellen(weg), json=fuellen(rumpf)).status_code in (200, 201)


def test_agent_kann_keine_fassung_ersetzen():                                       # Review Focus 4
    kommend = c("mensch").post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "positionen": _BERATUNG})
    vorher = _stand()
    r = c("agent").post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-02-01", "ersetzt": kommend.json()["id"],
                                                          "positionen": _BERATUNG})
    assert r.status_code == 403
    assert vorher == _stand()


# --- Zurueckziehen ----------------------------------------------------------------------------

def test_mensch_zieht_ein_gesendetes_zurueck():
    a = gesendet_id()
    assert c("mensch").get(f"/v1/angebote/{a}").json()["anzeige_stand"] == "abgelaufen"
    r = c("mensch").post(f"/v1/angebote/{a}/zurueckziehen", json={"grund": "  Kunde hat abgesagt  "})
    assert r.status_code == 200
    b = r.json()
    assert (b["stand"], b["anzeige_stand"], b["rueckzug_grund"], b["zurueckgezogen_am"], b["nummer"]) == \
        ("zurueckgezogen", "zurueckgezogen", "Kunde hat abgesagt", T.isoformat(), "AN-2026-0002")
    assert b == c("mensch").get(f"/v1/angebote/{a}").json()
    assert [(e["bezug"], e["alt"], e["neu"]) for e in _eintraege("angebot_zurueckgezogen") if e["bezug"] == a] == \
        [(a, "gesendet", "zurückgezogen: Kunde hat abgesagt")]


def test_zurueckgezogenes_wartet_nicht_mehr_auf_eine_entscheidung():
    c("mensch").post(f"/v1/angebote/{gesendet_id()}/zurueckziehen", json={"grund": "Kunde hat abgesagt"})
    assert [w["art"] for w in c("mensch").get("/v1/wartet").json()] == ["entwurf_senden"]


def test_zweimal_zurueckziehen_gibt_es_unveraendert_zurueck():
    a = gesendet_id()
    erst = c("mensch").post(f"/v1/angebote/{a}/zurueckziehen", json={"grund": "erster Grund"}).json()
    nochmal = c("mensch").post(f"/v1/angebote/{a}/zurueckziehen", json={"grund": "zweiter Grund"})
    assert (nochmal.status_code, nochmal.json()) == (200, erst)
    assert len([e for e in _eintraege("angebot_zurueckgezogen") if e["bezug"] == a]) == 1


@pytest.mark.parametrize("ziel,rumpf,status,fehler", [
    ("{entwurf}", {"grund": "x"}, 409, _NUR_GESENDETES),
    ("{angenommen}", {"grund": "x"}, 409, _NUR_GESENDETES),
    ("{gesendet}", {}, 422, "Pflichtfeld fehlt: grund."),
    ("{gesendet}", {"grund": "   "}, 422, "Grund: 1 bis 500 Zeichen."),
    ("{gesendet}", {"grund": "x" * 501}, 422, "Grund: 1 bis 500 Zeichen."),
    ("{gesendet}", {"grund": "x\u0000"}, 422, "Grund enthält ein unzulässiges Zeichen."),
    ("{gesendet}", {"grund": 3}, 422, "Ungültiger Wert bei grund."),
    ("{gesendet}", {"grund": "x", "stand": "zurueckgezogen"}, 422, "Unbekanntes Feld: stand."),
    ("0" * 32, {"grund": "x"}, 404, "Angebot nicht gefunden."),
])
def test_zurueckziehen_fehler_wie_im_speicher(ziel, rumpf, status, fehler):
    vorher = _stand()
    r = c("mensch").post(f"/v1/angebote/{fuellen(ziel)}/zurueckziehen", json=rumpf)
    assert (r.status_code, r.json()) == (status, {"fehler": fehler})
    assert vorher == _stand()


def test_zurueckgezogenes_laesst_sich_weder_entscheiden_noch_berichtigen():
    a = gesendet_id()
    c("mensch").post(f"/v1/angebote/{a}/zurueckziehen", json={"grund": "Kunde hat abgesagt"})
    vorher = _stand()
    e = c("mensch").post(f"/v1/angebote/{a}/entscheidung", json={"stand": "angenommen", "ablauf_bestaetigt": True})
    b = c("mensch").post(f"/v1/angebote/{a}/berichtigen", json={"stand": "angenommen", "grund": "doch",
                                                                "ablauf_bestaetigt": True})
    assert (e.status_code, b.status_code, b.json()) == (409, 409, {"fehler": _NUR_ENTSCHEIDUNG})
    assert vorher == _stand()


# --- Annehmen nach Ablauf -----------------------------------------------------------------------

def test_annehmen_nach_ablauf_ohne_bestaetigung_ist_409():
    vorher = _stand()
    for rumpf in ({"stand": "angenommen"}, {"stand": "angenommen", "ablauf_bestaetigt": False}):
        r = c("mensch").post(f"/v1/angebote/{gesendet_id()}/entscheidung", json=rumpf)
        assert (r.status_code, r.json()) == (409, {"fehler": _ABGELAUFEN})
    assert vorher == _stand()


def test_annehmen_nach_ablauf_mit_bestaetigung_steht_im_verlauf():
    a = gesendet_id()
    r = c("mensch").post(f"/v1/angebote/{a}/entscheidung", json={"stand": "angenommen", "ablauf_bestaetigt": True})
    assert (r.status_code, r.json()["stand"], r.json()["anzeige_stand"]) == (200, "angenommen", "angenommen")
    assert [(e["bezug"], e["neu"]) for e in _eintraege("angebot_entschieden")][0] == \
        (a, "angenommen nach Ablauf (gültig bis 25.11.2026)")


def test_ablehnen_nach_ablauf_braucht_keine_bestaetigung():
    r = c("mensch").post(f"/v1/angebote/{gesendet_id()}/entscheidung", json={"stand": "abgelehnt", "grund": "zu spät"})
    assert (r.status_code, r.json()["stand"], r.json()["absage_grund"]) == (200, "abgelehnt", "zu spät")


@pytest.mark.parametrize("wert", ["ja", 1, 0, None, "true"])
def test_bestaetigung_ist_streng_wahr_oder_falsch(wert):
    vorher = _stand()
    r = c("mensch").post(f"/v1/angebote/{gesendet_id()}/entscheidung",
                         json={"stand": "angenommen", "ablauf_bestaetigt": wert})
    assert (r.status_code, r.json()) == (422, {"fehler": "Ungültiger Wert bei ablauf_bestaetigt."})
    assert vorher == _stand()


# --- Berichtigen --------------------------------------------------------------------------------

def test_mensch_berichtigt_angenommen_zu_abgelehnt():
    a = angenommen_id()
    r = c("mensch").post(f"/v1/angebote/{a}/berichtigen", json={"stand": "abgelehnt", "grund": "Kunde hat widerrufen"})
    assert r.status_code == 200
    b = r.json()
    assert (b["stand"], b["absage_grund"], b["berichtigung_grund"], b["zurueckgezogen_am"], b["rueckzug_grund"]) == \
        ("abgelehnt", "Kunde hat widerrufen", "Kunde hat widerrufen", None, "")
    assert [(e["bezug"], e["alt"], e["neu"]) for e in _eintraege("angebot_berichtigt")] == \
        [(a, "angenommen", "abgelehnt: Kunde hat widerrufen")]


def test_berichtigen_zurueck_nach_gesendet_hebt_die_entscheidung_auf():
    r = c("mensch").post(f"/v1/angebote/{angenommen_id()}/berichtigen", json={"stand": "gesendet",
                                                                             "grund": "versehentlich eingetragen"})
    assert (r.status_code, r.json()["stand"], r.json()["berichtigung_grund"]) == \
        (200, "gesendet", "versehentlich eingetragen")


def test_berichtigen_nach_angenommen_verlangt_nach_ablauf_die_bestaetigung():
    """Abgelaufen abgelehnt, dann berichtigt nach angenommen: wie beim Entscheiden nur mit Bestaetigung."""
    a = gesendet_id()
    c("mensch").post(f"/v1/angebote/{a}/entscheidung", json={"stand": "abgelehnt", "grund": "zu spät"})
    vorher = _stand()
    ohne = c("mensch").post(f"/v1/angebote/{a}/berichtigen", json={"stand": "angenommen", "grund": "doch angenommen"})
    assert (ohne.status_code, ohne.json()) == (409, {"fehler": _ABGELAUFEN})
    assert vorher == _stand()
    mit = c("mensch").post(f"/v1/angebote/{a}/berichtigen", json={"stand": "angenommen", "grund": "doch angenommen",
                                                                  "ablauf_bestaetigt": True})
    assert (mit.status_code, mit.json()["stand"], mit.json()["absage_grund"]) == (200, "angenommen", "")
    assert _eintraege("angebot_berichtigt")[0]["neu"] == \
        "angenommen nach Ablauf (gültig bis 25.11.2026): doch angenommen"


@pytest.mark.parametrize("ziel,rumpf,status,fehler", [
    ("{gesendet}", {"stand": "abgelehnt", "grund": "x"}, 409, _NUR_ENTSCHEIDUNG),
    ("{entwurf}", {"stand": "abgelehnt", "grund": "x"}, 409, _NUR_ENTSCHEIDUNG),
    ("{angenommen}", {"stand": "angenommen", "grund": "x"}, 422, "Das Angebot ist schon angenommen."),
    ("{angenommen}", {"stand": "verworfen", "grund": "x"}, 422,
     "Berichtigen geht nach angenommen, abgelehnt oder gesendet."),
    ("{angenommen}", {"stand": "abgelehnt"}, 422, "Pflichtfeld fehlt: grund."),
    ("{angenommen}", {"grund": "x"}, 422, "Pflichtfeld fehlt: stand."),
    ("{angenommen}", {"stand": "abgelehnt", "grund": " "}, 422, "Grund: 1 bis 500 Zeichen."),
    ("{angenommen}", {"stand": "abgelehnt", "grund": "x", "ablauf_bestaetigt": "ja"}, 422,
     "Ungültiger Wert bei ablauf_bestaetigt."),
    ("{angenommen}", {"stand": "abgelehnt", "grund": "x", "absage_grund": "y"}, 422, "Unbekanntes Feld: absage_grund."),
    ("0" * 32, {"stand": "abgelehnt", "grund": "x"}, 404, "Angebot nicht gefunden."),
])
def test_berichtigen_fehler_wie_im_speicher(ziel, rumpf, status, fehler):
    vorher = _stand()
    r = c("mensch").post(f"/v1/angebote/{fuellen(ziel)}/berichtigen", json=rumpf)
    assert (r.status_code, r.json()) == (status, {"fehler": fehler})
    assert vorher == _stand()


# --- Fassung ersetzen ---------------------------------------------------------------------------

def test_mensch_ersetzt_eine_kommende_fassung():
    m = c("mensch")
    alt = m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "positionen": _BERATUNG}).json()
    neu = m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-02-01", "ersetzt": alt["id"],
                                                   "positionen": _BERATUNG})
    assert (neu.status_code, neu.json()["gueltig_ab"]) == (201, "2027-02-01")
    p = m.get("/v1/preisliste").json()
    assert set(p) == {"fassung", "kommende", "verworfene", "pakete"}
    assert [f["id"] for f in p["kommende"]] == [neu.json()["id"]]
    assert p["verworfene"] == [{**alt, "verworfen_am": T.isoformat()}]
    assert p["fassung"]["gueltig_ab"] == "2026-01-01"
    assert [(e["bezug"], e["alt"], e["neu"]) for e in _eintraege("fassung_ersetzt")] == \
        [(neu.json()["id"], "2027-01-01", "2027-02-01")]


def test_ersetzen_auf_denselben_tag_geht():
    m = c("mensch")
    alt = m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "positionen": _BERATUNG}).json()
    neu = m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "ersetzt": alt["id"],
                                                   "positionen": _BERATUNG})
    assert neu.status_code == 201
    assert [f["gueltig_ab"] for f in m.get("/v1/preisliste").json()["kommende"]] == ["2027-01-01"]


def test_ersetzen_fehler_wie_im_speicher():
    m = c("mensch")
    gilt = m.get("/v1/preisliste").json()["fassung"]["id"]
    alt = m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "positionen": _BERATUNG}).json()
    m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-02-01", "ersetzt": alt["id"], "positionen": _BERATUNG})
    vorher = _stand()
    for ersetzt, status, fehler in [
        (alt["id"], 409, "Diese Fassung ist schon verworfen."),
        (gilt, 409, "Diese Fassung gilt schon und lässt sich nicht mehr ersetzen."),
        ("0" * 32, 404, "Fassung nicht gefunden."),
        (7, 422, "Ungültiger Wert bei ersetzt."),
    ]:
        r = m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-03-01", "ersetzt": ersetzt,
                                                     "positionen": _BERATUNG})
        assert (r.status_code, r.json()) == (status, {"fehler": fehler}), ersetzt
    assert vorher == _stand()


def test_fassung_aus_anderer_organisation_ersetzen_ist_404():
    alt = c("mensch").post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "positionen": _BERATUNG})
    vorher, vorher_fremd = _stand(), _stand_fremd()
    r = fremd().post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-02-01", "ersetzt": alt.json()["id"],
                                                       "positionen": _BERATUNG})
    assert (r.status_code, r.json()) == (404, {"fehler": "Fassung nicht gefunden."})
    assert (_stand(), _stand_fremd()) == (vorher, vorher_fremd)


# --- Paket ausblenden ---------------------------------------------------------------------------

def test_mensch_blendet_ein_paket_aus():
    p = paket_id()
    assert [x["ausgeblendet"] for x in c("mensch").get("/v1/preisliste").json()["pakete"]] == [False]
    r = c("mensch").post(f"/v1/pakete/{p}/ausblenden", json={})
    assert (r.status_code, r.json()) == (200, {"id": p, "name": "Einstieg", "ausgeblendet": True, "zeilen": [
        {"schluessel": "einrichtung", "menge_hundertstel": 100}, {"schluessel": "betrieb", "menge_hundertstel": 300}]})
    assert c("mensch").get("/v1/preisliste").json()["pakete"] == [r.json()]
    nochmal = c("mensch").post(f"/v1/pakete/{p}/ausblenden", json={})
    assert (nochmal.status_code, nochmal.json()) == (200, r.json())
    assert [(e["bezug"], e["neu"]) for e in _eintraege("paket_ausgeblendet")] == [(p, "Einstieg")]


def test_angebot_aus_ausgeblendetem_paket_ist_409():
    c("mensch").post(f"/v1/pakete/{paket_id()}/ausblenden", json={})
    vorher = _stand()
    for art in ("mensch", "agent"):
        r = c(art).post("/v1/angebote", json={"kunde_id": kunde(), "paket_id": paket_id()})
        assert (r.status_code, r.json()) == (409, {"fehler": _AUSGEBLENDET})
    assert vorher == _stand()


def test_paket_aus_anderer_organisation_ausblenden_ist_404():
    vorher, vorher_fremd = _stand(), _stand_fremd()
    r = fremd().post(f"/v1/pakete/{paket_id()}/ausblenden", json={})
    assert (r.status_code, r.json()) == (404, {"fehler": "Paket nicht gefunden."})
    assert (_stand(), _stand_fremd()) == (vorher, vorher_fremd)


@pytest.mark.parametrize("ziel,rumpf,status,fehler", [
    ("0" * 32, {}, 404, "Paket nicht gefunden."),
    ("{paket}", {"grund": "x"}, 422, "Unbekanntes Feld: grund."),
    ("{paket}", [], 422, "Der Rumpf muss ein JSON-Objekt sein."),
])
def test_ausblenden_fehler(ziel, rumpf, status, fehler):
    vorher = _stand()
    r = c("mensch").post(f"/v1/pakete/{fuellen(ziel)}/ausblenden", json=rumpf)
    assert (r.status_code, r.json()) == (status, {"fehler": fehler})
    assert vorher == _stand()


# --- Kunde aendern mit Version ------------------------------------------------------------------

def test_kunde_aendern_mit_version():
    m, k = c("mensch"), kunde()
    r = m.put(f"/v1/kunden/{k}", json={"version": 1, "rechnungsname": "Neu GmbH", "anschrift": "", "mail": ""})
    assert (r.status_code, r.json()["rechnungsname"], r.json()["version"]) == (200, "Neu GmbH", 2)
    vorher = _stand()
    alt = m.put(f"/v1/kunden/{k}", json={"version": 1, "rechnungsname": "Andere GmbH", "anschrift": "",
                                               "mail": ""})
    assert (alt.status_code, alt.json()) == (409, {"fehler": _KUNDE_ALT})
    assert vorher == _stand()


def test_kunde_aendern_liest_die_version_aus_dem_rumpf():
    """Zwei Menschen laden Version 1; der erste aendert, der zweite bekommt 409 statt still zu ueberschreiben."""
    k = kunde()
    rumpf = {"version": kv(k), "anschrift": "", "mail": ""}
    assert c("mensch").put(f"/v1/kunden/{k}", json={**rumpf, "rechnungsname": "Erste GmbH"}).status_code == 200
    r = c("kollegin").put(f"/v1/kunden/{k}", json={**rumpf, "rechnungsname": "Zweite GmbH"})
    assert (r.status_code, r.json()) == (409, {"fehler": _KUNDE_ALT})
    assert "Zweite GmbH" not in [k["rechnungsname"] for k in c("mensch").get("/v1/kunden").json()]


@pytest.mark.parametrize("version,fehler", [(None, "Pflichtfeld fehlt: version."), ("1", "Ungültiger Wert bei version."),
                                            (1.0, "Ungültiger Wert bei version."), (True, "Ungültiger Wert bei version.")])
def test_kunde_aendern_ohne_oder_mit_falscher_version_422(version, fehler):
    vorher = _stand()
    rumpf = {"rechnungsname": "x", "anschrift": "", "mail": ""} | ({} if version is None else {"version": version})
    r = c("mensch").put(f"/v1/kunden/{kunde()}", json=rumpf)
    assert (r.status_code, r.json()) == (422, {"fehler": fehler})
    assert vorher == _stand()


# --- Teil A, Aufgabe 4: Angebot an ein Projekt und Vertrag ------------------------------------

_NUR_ANGENOMMENES = "Einen Vertrag gibt es nur zu einem angenommenen Angebot."
_KUNDE_STEHT_FEST = "Zu diesem Angebot gibt es den Kunden schon. Rechnungsdaten bitte in der Pflege ändern."
_RECHNUNGSNAME_FEHLT = "Für den Vertrag fehlt der Rechnungsname."
_VERTRAG_SPERRT = "Zu diesem Angebot gibt es einen Vertrag. Es lässt sich nicht mehr ändern."
_EMPFAENGER_GENAU_EINS = "Ein Angebot gehört zu genau einem Kunden oder einem Projekt."
_KONTAKT_NUR_PROJEKT = "Einen Sales-Kontakt trägt nur ein Angebot an ein Projekt."
_PROJEKT_UNGUELTIG = "Projekt: Kleinbuchstaben, Ziffern und Bindestriche, höchstens 80 Zeichen."
_EMPFAENGER_FEHLT = "Für ein Angebot an ein Projekt fehlt der Empfänger."
_EMPFAENGER_AUS_KUNDE = "Ein Angebot an einen Kunden nimmt den Empfänger aus dem Kunden."
_KONTAKT_BELEGT = "Diesen Sales-Kontakt trägt schon ein Kunde."
_VERBOTEN = {"fehler": "Das ist nicht erlaubt."}
_PROJEKT = {"projekt_ref": "probe-projekt", "kontakt_ref": "lead-1", "zeilen": _ZEILE}
_EMPFAENGER = {"empfaenger_name": "Probe GmbH", "empfaenger_anschrift": "Probeweg 1\n00000 Probestadt"}
_RECHNUNG = {"rechnungsname": "Probe GmbH", "anschrift": "Probeweg 1\n00000 Probestadt", "mail": "rechnung@example.org",
             "steuernummer": "00/000/00000"}


def _vertraege() -> list:
    return c("mensch").get("/v1/vertraege").json()


def angenommenes_projekt(kontakt: str = "lead-1", wer: str = "mensch") -> dict:
    """Ein Angebot an das Projekt `probe-projekt`, angelegt von `wer`, gesendet und angenommen vom Menschen."""
    m = c("mensch")
    a = c(wer).post("/v1/angebote", json={**_PROJEKT, "kontakt_ref": kontakt})
    assert a.status_code == 201, a.text
    g = m.post(f"/v1/angebote/{a.json()['id']}/senden", json={"version": a.json()["version"], **_EMPFAENGER})
    assert g.status_code == 200, g.text
    e = m.post(f"/v1/angebote/{a.json()['id']}/entscheidung", json={"stand": "angenommen"})
    assert e.status_code == 200, e.text
    return e.json()


def test_mensch_durchlaeuft_die_kette_bis_zum_vertrag():
    """Projekt-Entwurf, Senden mit Empfaenger, Annehmen, Vertrag: Das Angebot zeigt den Vertrag,
    /v1/vertraege hat einen Eintrag und /v1/kunden den neuen Kunden."""
    m = c("mensch")
    entwurf = m.post("/v1/angebote", json=_PROJEKT)
    assert entwurf.status_code == 201
    e = entwurf.json()
    assert (e["kunde"], e["projekt_ref"], e["kontakt_ref"], e["vertrag"], e["stand"]) == \
        (None, "probe-projekt", "lead-1", None, "entwurf")
    g = m.post(f"/v1/angebote/{e['id']}/senden", json={"version": e["version"], **_EMPFAENGER})
    assert (g.status_code, g.json()["stand"], g.json()["nummer"]) == (200, "gesendet", "AN-2026-0006")
    assert (g.json()["empfaenger_name"], g.json()["empfaenger_anschrift"]) == \
        ("Probe GmbH", "Probeweg 1\n00000 Probestadt")
    a = m.post(f"/v1/angebote/{e['id']}/entscheidung", json={"stand": "angenommen"})
    assert (a.status_code, a.json()["stand"], a.json()["vertrag"]) == (200, "angenommen", None)
    kunden_vorher = m.get("/v1/kunden").json()

    r = m.post(f"/v1/angebote/{e['id']}/vertrag", json=_RECHNUNG)
    assert r.status_code == 200
    assert set(r.json()) == {"vertrag", "kunde"}
    v, k = r.json()["vertrag"], r.json()["kunde"]
    assert k == {"id": k["id"], "rechnungsname": "Probe GmbH", "anschrift": "Probeweg 1\n00000 Probestadt",
                 "mail": "rechnung@example.org", "kontakt_ref": "lead-1", "version": 1, "steuernummer": "00/000/00000"}
    assert v == {"id": v["id"], "angebot_id": e["id"], "kunde_id": k["id"], "unterschrieben_am": T.isoformat(),
                 "unterschrieben_von": {"name": "Fenja", "art": "mensch"}, "weitergabe": "offen",
                 "weitergegeben_am": None, "weitergabe_abgelehnt_grund": None}
    assert re.fullmatch(r"[0-9a-f]{32}", v["id"]) and re.fullmatch(r"[0-9a-f]{32}", k["id"])

    angebot = m.get(f"/v1/angebote/{e['id']}").json()
    assert angebot["vertrag"] == {"id": v["id"], "kunde_id": k["id"], "unterschrieben_am": T.isoformat(),
                                  "weitergabe": "offen"}
    assert (angebot["kunde"], angebot["stand"], angebot["projekt_ref"]) == (None, "angenommen", "probe-projekt")
    in_der_liste = next(x for x in m.get("/v1/angebote").json() if x["id"] == e["id"])
    assert (in_der_liste["vertrag"], in_der_liste["kunde"], in_der_liste["projekt_ref"], in_der_liste["kontakt_ref"]) \
        == (angebot["vertrag"], None, "probe-projekt", "lead-1")
    assert _vertraege() == [v]
    assert m.get("/v1/kunden").json() == sorted(kunden_vorher + [k], key=lambda x: x["rechnungsname"])
    assert [(x["art"], x["bezug"], x["alt"], x["neu"]) for x in m.get("/v1/verlauf").json()[:2]] == [
        ("vertrag_unterschrieben", v["id"], "AN-2026-0006", "Probe GmbH"),
        ("kunde_angelegt", k["id"], "", "Probe GmbH")]

    # Zweimal unterschreiben gibt denselben Vertrag und Kunden zurueck, gleich mit welchen Daten.
    vorher = _stand()
    nochmal = m.post(f"/v1/angebote/{e['id']}/vertrag", json={"rechnungsname": "Andere AG"})
    assert (nochmal.status_code, nochmal.json()) == (200, r.json())
    assert vorher == _stand()
    # Mit Vertrag ist das Angebot endgueltig.
    b = m.post(f"/v1/angebote/{e['id']}/berichtigen", json={"stand": "abgelehnt", "grund": "widerrufen"})
    assert (b.status_code, b.json()) == (409, {"fehler": _VERTRAG_SPERRT})
    assert vorher == _stand()


def test_agent_entwirft_fuer_ein_projekt_und_bekommt_beim_vertrag_403():   # Review Focus 5
    """Ein Agent legt einen Entwurf an ein Projekt an (201). Beim Vertrag bekommt er 403 von den Rechten,
    noch vor dem Rumpf, auch mit kaputtem Rumpf; der Verlauf bleibt, wie er war."""
    r = c("agent").post("/v1/angebote", json=_PROJEKT)
    assert r.status_code == 201
    assert (r.json()["kunde"], r.json()["projekt_ref"], r.json()["angelegt_von"]) == \
        (None, "probe-projekt", {"name": "Agent", "art": "agent"})
    projekt = angenommenes_projekt(kontakt="lead-2", wer="agent")
    vorher = _stand()
    for ziel in (projekt["id"], angenommen_id(), r.json()["id"], "0" * 32):
        for art in ({"json": {}}, {"json": _RECHNUNG}, {"json": {"unbekannt": 1.5}},
                    {"content": b"kaputt", "headers": {"content-type": "application/json"}},
                    {"content": b"{}", "headers": {"content-type": "text/plain"}}):
            a = c("agent").post(f"/v1/angebote/{ziel}/vertrag", **art)
            assert (a.status_code, a.json()) == (403, _VERBOTEN), (ziel, art)
    assert vorher == _stand()
    assert _vertraege() == []
    assert "vertrag_unterschreiben" not in c("agent").get("/v1/ich").json()["darf"]
    assert "vertrag_unterschreiben" in c("mensch").get("/v1/ich").json()["darf"]


@pytest.mark.parametrize("ziel,art,status,fehler", [
    ("{angenommen}", {"content": b"{}"}, 415, "Der Rumpf muss JSON sein."),
    ("{angenommen}", {"content": b"{}", "headers": {"content-type": "text/plain"}}, 415, "Der Rumpf muss JSON sein."),
    ("{angenommen}", {"json": {"rechnungsname": None, "grund": "x"}}, 422, "Unbekanntes Feld: grund."),
    ("{angenommen}", {"json": []}, 422, "Der Rumpf muss ein JSON-Objekt sein."),
    ("{angenommen}", {"content": b"kaputt", "headers": {"content-type": "application/json"}}, 422,
     "Der Rumpf ist kein gültiges JSON."),
    ("{angenommen}", {"json": {"rechnungsname": 3}}, 422, "Ungültiger Wert bei rechnungsname."),
    ("{angenommen}", {"json": {"steuernummer": 12345}}, 422, "Ungültiger Wert bei steuernummer."),
    ("{entwurf}", {"json": {}}, 409, _NUR_ANGENOMMENES),
    ("{gesendet}", {"json": {}}, 409, _NUR_ANGENOMMENES),
    ("{entwurf}", {"json": _RECHNUNG}, 409, _NUR_ANGENOMMENES),
    ("0" * 32, {"json": {}}, 404, "Angebot nicht gefunden."),
    ("gibtsnicht", {"json": {}}, 404, "Angebot nicht gefunden."),
    ("{angenommen}", {"json": {"rechnungsname": "Probe GmbH"}}, 422, _KUNDE_STEHT_FEST),
    ("{angenommen}", {"json": {"steuernummer": ""}}, 422, _KUNDE_STEHT_FEST),
])
def test_vertrag_fehlerbilder(ziel, art, status, fehler):
    vorher = _stand()
    r = c("mensch").post(f"/v1/angebote/{fuellen(ziel)}/vertrag", **art)
    assert (r.status_code, r.json()) == (status, {"fehler": fehler})
    assert vorher == _stand()
    assert _vertraege() == []


def test_vertrag_zum_angebot_an_einen_kunden_nutzt_diesen_kunden():
    m = c("mensch")
    kunden = m.get("/v1/kunden").json()
    r = m.post(f"/v1/angebote/{angenommen_id()}/vertrag", json={})
    assert r.status_code == 200
    assert r.json()["kunde"] == next(k for k in kunden if k["id"] == r.json()["vertrag"]["kunde_id"])
    assert r.json()["kunde"]["id"] == m.get(f"/v1/angebote/{angenommen_id()}").json()["kunde"]["id"]
    assert m.get("/v1/kunden").json() == kunden


def test_vertrag_zum_projekt_nutzt_den_kunden_mit_demselben_sales_kontakt():
    """Gibt es den Kunden zum Sales-Kontakt schon, kommt er wieder, ohne Rechnungsdaten; mit ihnen 422."""
    m = c("mensch")
    vorhanden = m.post("/v1/kunden", json={"rechnungsname": "Probe GmbH", "anschrift": "", "mail": "",
                                           "kontakt_ref": "lead-1"}).json()
    a = angenommenes_projekt("lead-1")
    vorher = _stand()
    mit = m.post(f"/v1/angebote/{a['id']}/vertrag", json=_RECHNUNG)
    assert (mit.status_code, mit.json()) == (422, {"fehler": _KUNDE_STEHT_FEST})
    assert vorher == _stand()
    ohne = m.post(f"/v1/angebote/{a['id']}/vertrag", json={})
    assert (ohne.status_code, ohne.json()["kunde"]) == (200, vorhanden)
    assert len(m.get("/v1/kunden").json()) == len(vorher[3])


def test_vertrag_zum_projekt_ohne_kunden_mit_leerem_rechnungsnamen_ist_422():
    """Ein ausdruecklich leerer Rechnungsname ist ein Fehler; der Empfaenger springt nur fuer einen
    fehlenden ein."""
    a = angenommenes_projekt("lead-3")
    vorher = _stand()
    for rumpf in ({"rechnungsname": "   "}, {"rechnungsname": ""}, {"rechnungsname": "\n", "anschrift": "Probeweg 1"}):
        r = c("mensch").post(f"/v1/angebote/{a['id']}/vertrag", json=rumpf)
        assert (r.status_code, r.json()) == (422, {"fehler": _RECHNUNGSNAME_FEHLT}), rumpf
    assert vorher == _stand()
    r = c("mensch").post(f"/v1/angebote/{a['id']}/vertrag", json={"rechnungsname": "Nur Name GmbH"})
    assert (r.status_code, r.json()["kunde"]["rechnungsname"], r.json()["kunde"]["anschrift"],
            r.json()["kunde"]["steuernummer"]) == (200, "Nur Name GmbH", _EMPFAENGER["empfaenger_anschrift"], "")


def test_vertrag_zum_projekt_ohne_kunden_nimmt_den_empfaenger_des_angebots():
    """Rumpf `{}`: Der neue Kunde traegt Name und Anschrift des festgeschriebenen Empfaengers."""
    m = c("mensch")
    a = angenommenes_projekt("lead-5")
    r = m.post(f"/v1/angebote/{a['id']}/vertrag", json={})
    assert r.status_code == 200, r.text
    k = r.json()["kunde"]
    assert k == {"id": k["id"], "rechnungsname": a["empfaenger_name"], "anschrift": a["empfaenger_anschrift"],
                 "mail": "", "kontakt_ref": "lead-5", "version": 1, "steuernummer": ""}
    assert (k["rechnungsname"], k["anschrift"]) == (_EMPFAENGER["empfaenger_name"], _EMPFAENGER["empfaenger_anschrift"])
    assert r.json()["vertrag"]["kunde_id"] == k["id"] and k in m.get("/v1/kunden").json()
    assert [(x["art"], x["neu"]) for x in m.get("/v1/verlauf").json()[:2]] == [
        ("vertrag_unterschrieben", _EMPFAENGER["empfaenger_name"]), ("kunde_angelegt", _EMPFAENGER["empfaenger_name"])]


def test_vertrag_aus_anderer_organisation_ist_404_und_aendert_nichts():
    a = angenommenes_projekt()
    vorher, vorher_fremd = _stand(), _stand_fremd()
    r = fremd().post(f"/v1/angebote/{a['id']}/vertrag", json=_RECHNUNG)
    assert (r.status_code, r.json()) == (404, {"fehler": "Angebot nicht gefunden."})
    assert (_stand(), _stand_fremd()) == (vorher, vorher_fremd)
    assert fremd().get("/v1/vertraege").json() == []


def test_vertraege_neuester_zuerst_und_nur_der_eigenen_organisation():
    m = c("mensch")
    erst = m.post(f"/v1/angebote/{angenommen_id()}/vertrag", json={}).json()["vertrag"]
    a = angenommenes_projekt("lead-4")
    zweit = m.post(f"/v1/angebote/{a['id']}/vertrag", json={"rechnungsname": "Zweite GmbH"}).json()["vertrag"]
    assert _vertraege() == [zweit, erst]
    assert c("agent").get("/v1/vertraege").json() == [zweit, erst]
    assert nicht_angemeldet().get("/v1/vertraege").status_code == 401
    assert fremd().get("/v1/vertraege").json() == []


# --- Senden: Empfaenger am Projekt, Kunde am Kunden --------------------------------------------

def test_senden_an_kunden_mit_empfaenger_ist_422():
    a = c("mensch").get(f"/v1/angebote/{entwurf_id()}").json()
    vorher = _stand()
    for extra in ({"empfaenger_name": "Probe GmbH"}, {"empfaenger_anschrift": ""},
                  {"empfaenger_name": "Probe GmbH", "empfaenger_anschrift": "Probeweg 1"}):
        r = c("mensch").post(f"/v1/angebote/{a['id']}/senden", json={**senden_rumpf(a), **extra})
        assert (r.status_code, r.json()) == (422, {"fehler": _EMPFAENGER_AUS_KUNDE}), extra
    assert vorher == _stand()


@pytest.mark.parametrize("rumpf,fehler", [
    ({}, _EMPFAENGER_FEHLT),
    ({"empfaenger_name": "   "}, _EMPFAENGER_FEHLT),
    ({"empfaenger_name": None, "empfaenger_anschrift": "Probeweg 1"}, _EMPFAENGER_FEHLT),
    ({"empfaenger_name": "Probe GmbH", "kunde_version": 1}, "Ein Angebot an ein Projekt hat keine Kundenversion."),
    ({"empfaenger_name": "x" * 201}, "Empfänger: 1 bis 200 Zeichen."),
    ({"empfaenger_name": "Probe GmbH", "empfaenger_anschrift": "x" * 501}, "Anschrift: 0 bis 500 Zeichen."),
    ({"empfaenger_name": 3}, "Ungültiger Wert bei empfaenger_name."),
    ({"empfaenger_name": "Probe GmbH", "empfaenger_anschrift": ["Probeweg 1"]},
     "Ungültiger Wert bei empfaenger_anschrift."),
])
def test_senden_an_ein_projekt_verlangt_den_empfaenger(rumpf, fehler):
    a = c("mensch").post("/v1/angebote", json=_PROJEKT).json()
    vorher = _stand()
    r = c("mensch").post(f"/v1/angebote/{a['id']}/senden", json={"version": a["version"], **rumpf})
    assert (r.status_code, r.json()) == (422, {"fehler": fehler})
    assert vorher == _stand()


def test_senden_an_kunden_ohne_kundenversion_ist_422():
    a = c("mensch").get(f"/v1/angebote/{entwurf_id()}").json()
    vorher = _stand()
    for rumpf in ({"version": a["version"]}, {"version": a["version"], "kunde_version": None}):
        r = c("mensch").post(f"/v1/angebote/{a['id']}/senden", json=rumpf)
        assert (r.status_code, r.json()) == (422, {"fehler": "Kundenversion muss eine ganze Zahl sein."}), rumpf
    assert vorher == _stand()


# --- Entwurf an Kunde oder Projekt --------------------------------------------------------------

@pytest.mark.parametrize("rumpf,fehler", [
    ({"zeilen": _ZEILE}, _EMPFAENGER_GENAU_EINS),
    ({"kunde_id": None, "zeilen": _ZEILE}, _EMPFAENGER_GENAU_EINS),
    ({"kunde_id": "{kunde}", "projekt_ref": "probe-projekt", "zeilen": _ZEILE}, _EMPFAENGER_GENAU_EINS),
    ({"kunde_id": "{kunde}", "kontakt_ref": "lead-1", "zeilen": _ZEILE}, _KONTAKT_NUR_PROJEKT),
    ({"projekt_ref": "Probe Projekt", "zeilen": _ZEILE}, _PROJEKT_UNGUELTIG),
    ({"projekt_ref": "-probe", "zeilen": _ZEILE}, _PROJEKT_UNGUELTIG),
    ({"projekt_ref": "p" * 81, "zeilen": _ZEILE}, _PROJEKT_UNGUELTIG),
    ({"projekt_ref": "probe-projekt", "kontakt_ref": "x" * 101, "zeilen": _ZEILE}, "Kontakt: 0 bis 100 Zeichen."),
    ({"kunde_id": "{kunde}", "projekt_ref": None, "zeilen": _ZEILE}, "Ungültiger Wert bei projekt_ref."),
    ({"projekt_ref": "probe-projekt", "kontakt_ref": None, "zeilen": _ZEILE}, "Ungültiger Wert bei kontakt_ref."),
    ({"projekt_ref": 7, "zeilen": _ZEILE}, "Ungültiger Wert bei projekt_ref."),
])
def test_entwurf_geht_an_genau_einen_kunden_oder_ein_projekt(rumpf, fehler):
    vorher = _stand()
    for art in ("mensch", "agent"):
        r = c(art).post("/v1/angebote", json=fuellen(rumpf))
        assert (r.status_code, r.json()) == (422, {"fehler": fehler}), art
    assert vorher == _stand()


def test_projekt_entwurf_aus_einem_paket():
    r = c("agent").post("/v1/angebote", json={"projekt_ref": "probe-projekt", "paket_id": paket_id()})
    assert (r.status_code, r.json()["summe_cent"], r.json()["kunde"], r.json()["kontakt_ref"]) == \
        (201, 135000, None, "")


def test_entwurf_wechselt_zwischen_kunde_und_projekt():
    a = c("agent").get(f"/v1/angebote/{entwurf_id()}").json()
    p = c("agent").put(f"/v1/angebote/{a['id']}", json={"version": a["version"], **_PROJEKT})
    assert p.status_code == 200
    assert (p.json()["kunde"], p.json()["projekt_ref"], p.json()["kontakt_ref"], p.json()["version"]) == \
        (None, "probe-projekt", "lead-1", 2)
    k = c("mensch").put(f"/v1/angebote/{a['id']}", json={"version": 2, "kunde_id": kunde(), "zeilen": _ZEILE})
    assert k.status_code == 200
    assert (k.json()["kunde"], k.json()["projekt_ref"], k.json()["kontakt_ref"]) == \
        ({"id": kunde(), "rechnungsname": "Beispiel GmbH"}, "", "")


def test_druck_eines_projekt_angebots():
    a = c("mensch").post("/v1/angebote", json=_PROJEKT).json()
    entwurf = c("agent").get(f"/v1/angebote/{a['id']}/druck")
    assert (entwurf.status_code, "Entwurf" in entwurf.text) == (200, True)
    g = angenommenes_projekt("lead-5")
    druck = c("mensch").get(f"/v1/angebote/{g['id']}/druck")
    assert druck.status_code == 200
    assert "Probe GmbH" in druck.text and g["nummer"] in druck.text


def test_wartet_nennt_auch_projekt_entwuerfe():
    a = c("agent").post("/v1/angebote", json=_PROJEKT).json()
    w = [x for x in c("mensch").get("/v1/wartet").json() if x["angebot"]["id"] == a["id"]]
    assert [(x["art"], x["angebot"]["kunde"], x["angebot"]["projekt_ref"]) for x in w] == \
        [("entwurf_senden", None, "probe-projekt")]


def test_bild_eines_angebots_traegt_projekt_kontakt_und_vertrag():
    m = c("mensch")
    for a in m.get("/v1/angebote").json() + [m.get(f"/v1/angebote/{entwurf_id()}").json()]:
        assert {"projekt_ref", "kontakt_ref", "vertrag"} <= set(a)
        assert (a["projekt_ref"], a["kontakt_ref"], a["vertrag"]) == ("", "", None)
        assert set(a["kunde"]) == {"id", "rechnungsname"}


# --- Steuernummer am Kunden ----------------------------------------------------------------------

def test_kunde_traegt_eine_steuernummer():
    m = c("mensch")
    neu = m.post("/v1/kunden", json={**_KUNDE_NEU, "steuernummer": " 00/000/00000 "})
    assert (neu.status_code, neu.json()["steuernummer"]) == (201, "00/000/00000")
    ohne = m.post("/v1/kunden", json={**_KUNDE_NEU, "rechnungsname": "Ohne AG"})
    assert (ohne.status_code, ohne.json()["steuernummer"]) == (201, "")
    k = neu.json()
    rumpf = {"rechnungsname": "Neu AG & Co", "anschrift": "", "mail": ""}
    # Ohne Angabe bleibt die Steuernummer, wie sie war (null ebenso).
    r = m.put(f"/v1/kunden/{k['id']}", json={**rumpf, "version": k["version"]})
    assert (r.status_code, r.json()["steuernummer"], r.json()["version"]) == (200, "00/000/00000", 2)
    r = m.put(f"/v1/kunden/{k['id']}", json={**rumpf, "version": 2, "steuernummer": None})
    assert (r.status_code, r.json()["steuernummer"], r.json()["version"]) == (200, "00/000/00000", 2)
    # Eine andere setzt sie, "" loescht sie; beides zaehlt die Version hoch.
    r = m.put(f"/v1/kunden/{k['id']}", json={**rumpf, "version": 2, "steuernummer": "11/111/11111"})
    assert (r.status_code, r.json()["steuernummer"], r.json()["version"]) == (200, "11/111/11111", 3)
    r = m.put(f"/v1/kunden/{k['id']}", json={**rumpf, "version": 3, "steuernummer": ""})
    assert (r.status_code, r.json()["steuernummer"], r.json()["version"]) == (200, "", 4)
    assert next(x for x in m.get("/v1/kunden").json() if x["id"] == k["id"]) == r.json()


@pytest.mark.parametrize("weg,rumpf,fehler", [
    ("/v1/kunden", {**_KUNDE_NEU, "steuernummer": None}, "Ungültiger Wert bei steuernummer."),
    ("/v1/kunden", {**_KUNDE_NEU, "steuernummer": 12345}, "Ungültiger Wert bei steuernummer."),
    ("/v1/kunden", {**_KUNDE_NEU, "steuernummer": "x" * 51}, "Steuernummer: 0 bis 50 Zeichen."),
    ("/v1/kunden/{kunde}", {"version": 1, "rechnungsname": "x", "anschrift": "", "mail": "", "steuernummer": 1},
     "Ungültiger Wert bei steuernummer."),
    ("/v1/kunden/{kunde}", {"version": 1, "rechnungsname": "x", "anschrift": "", "mail": "",
                            "steuernummer": "x" * 51}, "Steuernummer: 0 bis 50 Zeichen."),
])
def test_steuernummer_streng(weg, rumpf, fehler):
    vorher = _stand()
    r = c("mensch").request("POST" if weg == "/v1/kunden" else "PUT", fuellen(weg), json=rumpf)
    assert (r.status_code, r.json()) == (422, {"fehler": fehler})
    assert vorher == _stand()


def test_doppelter_sales_kontakt_beim_anlegen_ist_409():
    m = c("mensch")
    assert m.post("/v1/kunden", json={**_KUNDE_NEU, "kontakt_ref": "lead-1"}).status_code == 201
    vorher = _stand()
    r = m.post("/v1/kunden", json={**_KUNDE_NEU, "rechnungsname": "Andere AG", "kontakt_ref": " lead-1 "})
    assert (r.status_code, r.json()) == (409, {"fehler": _KONTAKT_BELEGT})
    assert vorher == _stand()


# --- Teil D, Aufgabe 5: der Sales-Schluessel kommt auf keinen alten Weg ----------------------

def test_sales_kommt_auf_keinen_alten_weg():
    """Sales ist ein Agent mit eigener Sperre: 403 vor `darf` und vor dem Rumpf, auch auf den Wegen,
    die jeder Agent darf. Den Durchlauf ueber alle Wege macht Aufgabe 7."""
    vorher = _stand()
    mit_quellen = app_bauen(speicher, _wer, AU, uhr=lambda: T, quellen=quellen_attrappen(), heim=ORG)
    s = TestClient(mit_quellen, headers={"x-test-wer": "sales"})
    quelle = f"/v1/quellen/kontakte/{KONTAKT}"
    for r in (s.get("/v1/ich"), s.get("/v1/angebote"), s.get(quelle),
              s.post(f"/v1/angebote/{angenommen_id()}/vertrag", content=b"kaputt",
                     headers={"content-type": "application/json"})):
        assert (r.status_code, r.json()) == (403, _VERBOTEN), r.request.url
    assert vorher == _stand()
    assert _vertraege() == []
    # Ein anderer Agent bleibt, wie er war, auch auf dem Leseweg der Quellen.
    agent = TestClient(mit_quellen, headers={"x-test-wer": "agent"})
    assert (agent.get("/v1/ich").status_code, agent.get(quelle).status_code) == (200, 200)


def test_sales_kommt_auf_keine_geschlossene_seite():
    zu = TestClient(app_bauen(speicher, _wer, AU, uhr=lambda: T, seiten_offen=False), headers={"x-test-wer": "sales"})
    for weg in ("/", "/angebot", "/pflege"):
        assert zu.get(weg).status_code == 403, weg


def test_main_reicht_die_sales_kennung_an_den_zutritt(umgebung, ersetzt, monkeypatch):
    monkeypatch.setenv("ABRECHNUNG_SALES_KENNUNG", _KEY)
    assert dienst.main([]) == 0
    # Das Subjekt `key:<_KEY>` ist jetzt Sales und kommt nicht auf /v1/ich; ein Mitglied schon.
    assert mit_wert(ersetzt["app"], PROGRAMM).get("/v1/ich").status_code == 403
    assert ersetzt["mitglied"]["name"] == "Konto 5a7c0e11"


@pytest.mark.parametrize("kennung, zeile", [
    (_KEY, "Sales-Schlüssel: an (Kennung gesetzt)"),
    ("", "Sales-Schlüssel: aus – ABRECHNUNG_SALES_KENNUNG leer, der Schlüssel von Sales gilt wie jeder Agent"),
])
def test_main_sagt_beim_start_ob_sales_an_ist(umgebung, ersetzt, monkeypatch, caplog, kennung, zeile):
    """Eine leere Kennung ist nicht zu: Sales waere dann ein gewoehnlicher Agent. Der Start sagt es,
    ohne die Kennung zu nennen."""
    monkeypatch.setenv("ABRECHNUNG_SALES_KENNUNG", kennung)
    with caplog.at_level(logging.INFO, logger="abrechnung"):
        assert dienst.main([]) == 0
    zeilen = [r.getMessage() for r in caplog.records if r.name == "abrechnung"]
    assert [z for z in zeilen if z.startswith("Sales-Schlüssel:")] == [zeile]
    assert _KEY not in " ".join(r.getMessage() for r in caplog.records)


# --- Teil D, Aufgabe 8: Weitergabe nachholen, „Wartet“, Dienststart mit Nachholer -------------------

from spaces.abrechnung.auftraege import (  # noqa: E402
    AuftraegeAbgelehnt,
    AuftraegeAndereNummer,
    AuftraegeNichtErreichbar,
    ERSATZGRUND,
    PmAuftraege,
    nachholen,
)
from spaces.abrechnung.tests.test_auftraege import AuftraegeAttrappe  # noqa: E402

_NICHT_EINGERICHTET = "Die Weitergabe an Aufträge ist nicht eingerichtet."
_NICHT_ERREICHT = ("Aufträge ist gerade nicht erreichbar. Die Weitergabe bleibt offen; der Dienst versucht es alle "
                   "fünf Minuten wieder.")
_NICHT_NOETIG = "Dieser Vertrag gehört zu keinem Projekt. An Aufträge gibt es nichts weiterzugeben."
_SCHON_ABGELEHNT = "Aufträge hat die Weitergabe abgelehnt. Sie wird nicht erneut versucht, bitte von Hand klären."
_VERTRAG_FEHLT = "Vertrag nicht gefunden."
_PM_UNBEKANNT = "Projekt 'x' nicht gefunden. Nichts gemeldet."
_PM_ANDERE_NUMMER = ("Projekt 'probe-projekt' hat schon den Vertrag zu Angebot AN-2026-0001. Ein anderes Angebot "
                     "meldet die Abrechnung hier nicht. Nichts geändert.")
_SALES_RUMPF = {"kontakt_ref": "lead-1", "wer": "Probe Mensch", "rechnungsname": "Probe GmbH"}


def _mit(att: AuftraegeAttrappe | None) -> FastAPI:
    """Die App ueber dem Speicher dieses Tests, mit der Attrappe als Anschluss an Auftraege."""
    return app_bauen(speicher, _wer, AU, uhr=lambda: T, auftraege=att, heim=ORG)


def _als(a: FastAPI, art: str) -> TestClient:
    return TestClient(a, headers={"x-test-wer": art})


def _kunden_vertrag() -> dict:
    """„Vertrag unterschrieben“ zum angenommenen Beispielangebot an einen Kunden: nichts weiterzugeben."""
    beispiel_angebot = next(a.id for a in speicher.angebote(ORG) if a.stand == "angenommen" and a.kunde_id)
    r = c("mensch").post(f"/v1/angebote/{beispiel_angebot}/vertrag", json={})
    assert r.status_code == 200, r.text
    return r.json()["vertrag"]


def _projekt_vertrag_vom_menschen(kontakt: str = "lead-1") -> tuple[dict, dict]:
    """Ein Vertrag zu einem Angebot an das Projekt, eingetragen auf der Seite der Abrechnung: Dieser Weg
    versucht die Weitergabe nicht, sie steht also offen. Je Sales-Kontakt entsteht dabei ein neuer Kunde."""
    p = angenommenes_projekt(kontakt)
    r = c("mensch").post(f"/v1/angebote/{p['id']}/vertrag", json=_RECHNUNG)
    assert r.status_code == 200, r.text
    return p, r.json()["vertrag"]


def _weitergabe(a: FastAPI, vertrag_id: str, art: str = "mensch", **rumpf):
    return _als(a, art).post(f"/v1/weitergabe/{vertrag_id}", **(rumpf or {"json": {}}))


def _vertrag_in_der_liste(vertrag_id: str) -> dict:
    return next(v for v in _vertraege() if v["id"] == vertrag_id)


def test_wartet_nennt_weitergabe_offen():
    att = AuftraegeAttrappe(fehler=AuftraegeNichtErreichbar())
    a = _mit(att)
    kunden = _kunden_vertrag()
    p = angenommenes_projekt()
    r = _als(a, "sales").post(f"/v1/sales/angebote/{p['id']}/vertrag", json=_SALES_RUMPF)
    assert (r.status_code, r.json()["weitergabe"]) == (200, "offen")
    vertrag_id = r.json()["vertrag"]["id"]

    liste = _als(a, "mensch").get("/v1/wartet").json()
    [eintrag] = [w for w in liste if w["art"] == "weitergabe_offen"]
    assert set(eintrag) == {"art", "angebot", "vertrag"}
    assert eintrag["vertrag"] == _vertrag_in_der_liste(vertrag_id)
    assert (eintrag["vertrag"]["id"], eintrag["vertrag"]["weitergabe"]) == (vertrag_id, "offen")
    assert (eintrag["angebot"]["id"], eintrag["angebot"]["vertrag"]["weitergabe"]) == (p["id"], "offen")
    # Nach den bisherigen Arten (Entwurf senden, Entscheidung offen), die es in den Beispieldaten gibt.
    arten = [w["art"] for w in liste]
    assert {"entwurf_senden", "entscheidung_offen"} <= set(arten) and arten[-1] == "weitergabe_offen"
    assert not [w for w in liste if w.get("vertrag", {}).get("id") == kunden["id"]]
    assert _als(a, "agent").get("/v1/wartet").json() == liste            # lesen darf auch der Agent

    att.fehler = None
    assert nachholen(speicher, att, ORG, T) == (1, 0)
    neu = _als(a, "mensch").get("/v1/wartet").json()
    assert [w for w in neu if w["art"].startswith("weitergabe_")] == []
    assert [w["art"] for w in neu] == arten[:-1]


def test_weitergabe_nachholen_weg_mensch():
    att = AuftraegeAttrappe()
    a = _mit(att)
    p, v = _projekt_vertrag_vom_menschen()
    assert v["weitergabe"] == "offen" and att.meldungen == []
    r = _weitergabe(a, v["id"])
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"vertrag"}
    assert r.json()["vertrag"] == {**v, "weitergabe": "erledigt", "weitergegeben_am": T.isoformat()}
    assert r.json()["vertrag"] == _vertrag_in_der_liste(v["id"])
    assert att.meldungen == [("probe-projekt", p["nummer"])]
    [eintrag] = [e for e in c("mensch").get("/v1/verlauf").json() if e["art"] == "vertrag_weitergegeben"]
    assert eintrag == {"zeit": T.isoformat(), "urheber": "Fenja", "urheber_art": "mensch",
                       "art": "vertrag_weitergegeben", "bezug": v["id"], "alt": p["nummer"], "neu": "probe-projekt"}
    assert next(e for e in speicher.verlauf(ORG, 5) if e.art == "vertrag_weitergegeben").urheber == MENSCH

    # Schon erledigt: 200 unveraendert, Auftraege wird nicht gerufen, kein zweiter Eintrag.
    zweit = _weitergabe(a, v["id"])
    assert (zweit.status_code, zweit.json()) == (200, r.json())
    assert len(att.meldungen) == 1
    assert len([e for e in speicher.verlauf(ORG, 50) if e.art == "vertrag_weitergegeben"]) == 1


def test_weitergabe_nachholen_weg_agent_und_sales_403_vor_dem_rumpf():
    att = AuftraegeAttrappe()
    a = _mit(att)
    _, v = _projekt_vertrag_vom_menschen()
    vorher = (_stand(), _vertraege())
    for art in ("agent", "sales"):
        for rumpf in ({"json": {}}, {"content": b"kaputt", "headers": {"content-type": "application/json"}},
                      {"json": {"unbekannt": 1.5}}):
            r = _weitergabe(a, v["id"], art, **rumpf)
            assert (r.status_code, r.json()) == (403, {"fehler": "Das ist nicht erlaubt."}), (art, rumpf)
    assert _weitergabe(a, v["id"], "niemand").status_code == 401
    assert att.meldungen == [] and (_stand(), _vertraege()) == vorher


def test_weitergabe_nachholen_weg_auftraege_nicht_erreichbar():
    att = AuftraegeAttrappe(fehler=AuftraegeNichtErreichbar())
    _, v = _projekt_vertrag_vom_menschen()
    vorher = _stand()
    r = _weitergabe(_mit(att), v["id"])
    assert (r.status_code, r.json()) == (503, {"fehler": _NICHT_ERREICHT})
    assert len(att.meldungen) == 1 and _vertrag_in_der_liste(v["id"])["weitergabe"] == "offen"
    assert _stand() == vorher


def test_weitergabe_nachholen_weg_auftraege_lehnt_ab():
    """Eine andere Ablehnung als die andere Nummer ist kein Endstand: 409 mit dem Satz von pm-claw, offen."""
    att = AuftraegeAttrappe(fehler=AuftraegeAbgelehnt(_PM_UNBEKANNT))
    _, v = _projekt_vertrag_vom_menschen()
    vorher = _stand()
    r = _weitergabe(_mit(att), v["id"])
    assert (r.status_code, r.json()) == (409, {"fehler": "Aufträge hat die Weitergabe abgelehnt: " + _PM_UNBEKANNT})
    assert _vertrag_in_der_liste(v["id"])["weitergabe"] == "offen" and _stand() == vorher


@pytest.mark.parametrize("fehler", [AuftraegeAbgelehnt(""), AuftraegeAbgelehnt("  \n\t ")])
def test_weitergabe_nachholen_weg_leerer_ablehnungstext(fehler):
    """Eine Ablehnung ohne Text und ohne andere Nummer ist kein Endstand: Die 409 sagt das neutral, nicht
    `ERSATZGRUND` (der gilt nur fuer die andere Nummer), und die Weitergabe bleibt offen."""
    _, v = _projekt_vertrag_vom_menschen()
    vorher = _stand()
    r = _weitergabe(_mit(AuftraegeAttrappe(fehler=fehler)), v["id"])
    assert (r.status_code, r.json()) == (409, {"fehler": dienst.ABGELEHNT_OHNE_TEXT})
    assert dienst.ABGELEHNT_OHNE_TEXT == ("pm-claw hat die Weitergabe abgelehnt und keinen Grund genannt. "
                                         "Sie bleibt offen.")
    assert ERSATZGRUND not in r.text
    assert _vertrag_in_der_liste(v["id"])["weitergabe"] == "offen" and _stand() == vorher


def test_weitergabe_nachholen_weg_andere_nummer_ohne_text():
    """Die andere Nummer ohne Text ist der Endstand: 409 mit `ERSATZGRUND`, wie er gespeichert ist."""
    _, v = _projekt_vertrag_vom_menschen()
    r = _weitergabe(_mit(AuftraegeAttrappe(fehler=AuftraegeAndereNummer(" "))), v["id"])
    assert (r.status_code, r.json()) == (409, {"fehler": "Aufträge hat die Weitergabe abgelehnt: " + ERSATZGRUND})
    assert _vertrag_in_der_liste(v["id"])["weitergabe"] == "abgelehnt"


def test_weitergabe_alter_weg_unter_vertraege_gibt_es_nicht():
    """Der Knopf ruft /v1/weitergabe/{id}; unter /v1/vertraege gibt es keinen schreibenden Weg."""
    att = AuftraegeAttrappe()
    _, v = _projekt_vertrag_vom_menschen()
    r = _als(_mit(att), "mensch").post(f"/v1/vertraege/{v['id']}/weitergabe", json={})
    assert r.status_code == 404 and att.meldungen == []
    assert _vertrag_in_der_liste(v["id"])["weitergabe"] == "offen"


def test_weitergabe_nachholen_weg_andere_nummer_ist_endstand():
    att = AuftraegeAttrappe(fehler=AuftraegeAndereNummer(_PM_ANDERE_NUMMER))
    a = _mit(att)
    p, v = _projekt_vertrag_vom_menschen()
    r = _weitergabe(a, v["id"])
    assert (r.status_code, r.json()) == (409, {"fehler": "Aufträge hat die Weitergabe abgelehnt: " + _PM_ANDERE_NUMMER})
    nachher = _vertrag_in_der_liste(v["id"])
    assert (nachher["weitergabe"], nachher["weitergabe_abgelehnt_grund"], nachher["weitergegeben_am"]) == \
        ("abgelehnt", _PM_ANDERE_NUMMER, None)
    [eintrag] = [e for e in c("mensch").get("/v1/verlauf").json() if e["art"] == "vertrag_weitergabe_abgelehnt"]
    assert (eintrag["urheber"], eintrag["bezug"], eintrag["alt"], eintrag["neu"]) == \
        ("Fenja", v["id"], p["nummer"], "probe-projekt")

    vorher = _stand()
    zweit = _weitergabe(a, v["id"])
    assert (zweit.status_code, zweit.json()) == (409, {"fehler": _SCHON_ABGELEHNT})
    assert len(att.meldungen) == 1 and _stand() == vorher


def test_weitergabe_nachholen_weg_ohne_auftraege_kunden_angebot_und_unbekannt():
    _, v = _projekt_vertrag_vom_menschen()
    kunden = _kunden_vertrag()
    att = AuftraegeAttrappe()
    vorher = _stand()
    r = _weitergabe(app, v["id"])                                      # die App dieses Tests hat keinen Anschluss
    assert (r.status_code, r.json()) == (503, {"fehler": _NICHT_EINGERICHTET})
    r = _weitergabe(_mit(att), kunden["id"])
    assert (r.status_code, r.json()) == (409, {"fehler": _NICHT_NOETIG})
    assert kunden["weitergabe"] == "nicht_noetig"
    for unbekannt in ("0" * 32, "gibtsnicht"):
        r = _weitergabe(_mit(att), unbekannt)
        assert (r.status_code, r.json()) == (404, {"fehler": _VERTRAG_FEHLT}), unbekannt
    r = _weitergabe(_mit(att), v["id"], "fremd")                       # eine andere Organisation
    assert (r.status_code, r.json()) == (404, {"fehler": _VERTRAG_FEHLT})
    assert att.meldungen == [] and _stand() == vorher


def test_weitergabe_nachholen_liest_das_angebot_ueber_den_vertrag(monkeypatch, caplog):
    """Das Angebot kommt ueber `v.angebot_id` aus dem Speicher. Liefert der Speicher dort ein anderes (er ist
    dann gestoert), wird nichts gemeldet und nichts geschrieben, und es wird kein 500."""
    att = AuftraegeAttrappe()
    _, v = _projekt_vertrag_vom_menschen()
    fremdes = speicher.angebot(ORG, gesendet_id())
    gelesen: list[str] = []

    def angebot(org: str, angebot_id: str):
        gelesen.append(angebot_id)
        return fremdes

    vorher = _stand()
    monkeypatch.setattr(speicher, "angebot", angebot)
    with caplog.at_level(logging.WARNING, logger="abrechnung"):
        r = _weitergabe(_mit(att), v["id"])
    assert (r.status_code, r.json()) == (503, {"fehler": GESTOERT})
    assert gelesen == [v["angebot_id"]] and att.meldungen == []
    monkeypatch.undo()
    assert _stand() == vorher and _vertrag_in_der_liste(v["id"])["weitergabe"] == "offen"
    assert fremdes.nummer not in caplog.text


def test_dienst_kennt_die_saetze_der_weitergabe():
    assert (dienst.WEITERGABE_NICHT_EINGERICHTET, dienst.WEITERGABE_NICHT_ERREICHT) == \
        (_NICHT_EINGERICHTET, _NICHT_ERREICHT)


def test_wartet_nennt_weitergabe_abgelehnt():
    att = AuftraegeAttrappe(fehler=AuftraegeAndereNummer(_PM_ANDERE_NUMMER))
    a = _mit(att)
    p = angenommenes_projekt()
    r = _als(a, "sales").post(f"/v1/sales/angebote/{p['id']}/vertrag", json=_SALES_RUMPF)
    assert (r.status_code, r.json()["weitergabe"]) == (200, "abgelehnt")
    vertrag_id = r.json()["vertrag"]["id"]
    meldungen = len(att.meldungen)

    def nur_abgelehnt() -> list[dict]:
        liste = _als(a, "mensch").get("/v1/wartet").json()
        [abgelehnt] = [w for w in liste if w["art"] == "weitergabe_abgelehnt"]
        assert set(abgelehnt) == {"art", "angebot", "vertrag"}
        assert (abgelehnt["vertrag"]["id"], abgelehnt["vertrag"]["weitergabe"],
                abgelehnt["vertrag"]["weitergabe_abgelehnt_grund"]) == (vertrag_id, "abgelehnt", _PM_ANDERE_NUMMER)
        assert (abgelehnt["angebot"]["id"], abgelehnt["angebot"]["vertrag"]["weitergabe"]) == (p["id"], "abgelehnt")
        assert [w for w in liste if w["art"] == "weitergabe_offen"] == []
        assert liste[-1] == abgelehnt
        return liste

    vorher = nur_abgelehnt()
    assert nachholen(speicher, att, ORG, T) == (0, 0)
    assert len(att.meldungen) == meldungen                  # der abgelehnte wird nie wieder versucht
    assert nur_abgelehnt() == vorher

    # Mit einem offenen daneben: erst die offenen, dann die abgelehnten.
    _, offen = _projekt_vertrag_vom_menschen("lead-2")
    liste = _als(a, "mensch").get("/v1/wartet").json()
    assert [(w["art"], w["vertrag"]["id"]) for w in liste if w["art"].startswith("weitergabe_")] == [
        ("weitergabe_offen", offen["id"]), ("weitergabe_abgelehnt", vertrag_id)]


def test_vertraege_und_angebot_zeigen_weitergabe():
    att = AuftraegeAttrappe()
    kunden = _kunden_vertrag()
    p, v = _projekt_vertrag_vom_menschen()
    m = c("mensch")
    for eintrag in _vertraege():
        assert {"weitergabe", "weitergegeben_am", "weitergabe_abgelehnt_grund"} <= set(eintrag)
    assert (_vertrag_in_der_liste(kunden["id"])["weitergabe"], _vertrag_in_der_liste(v["id"])["weitergabe"]) == \
        ("nicht_noetig", "offen")
    kunden_angebot = kunden["angebot_id"]
    assert m.get(f"/v1/angebote/{p['id']}").json()["vertrag"]["weitergabe"] == "offen"
    assert m.get(f"/v1/angebote/{kunden_angebot}").json()["vertrag"]["weitergabe"] == "nicht_noetig"
    assert _weitergabe(_mit(att), v["id"]).status_code == 200
    assert _vertrag_in_der_liste(v["id"])["weitergegeben_am"] == T.isoformat()
    for angebot in (m.get(f"/v1/angebote/{p['id']}").json(),
                    next(x for x in m.get("/v1/angebote").json() if x["id"] == p["id"])):
        assert angebot["vertrag"] == {"id": v["id"], "kunde_id": v["kunde_id"], "unterschrieben_am": T.isoformat(),
                                      "weitergabe": "erledigt"}


class _NachholerAttrappe:
    """Statt `auftraege.Nachholer`: merkt sich den Schritt und ob er gestartet und gehalten wurde."""

    gebaut: list[_NachholerAttrappe] = []
    ereignisse: list[str] = []

    def __init__(self, schritt, **angaben) -> None:
        self.schritt, self.angaben, self.gestartet, self.gehalten = schritt, angaben, False, False
        _NachholerAttrappe.gebaut.append(self)

    def start(self) -> None:
        self.gestartet = True
        _NachholerAttrappe.ereignisse.append("nachholer.start")

    def stop(self) -> None:
        self.gehalten = True
        _NachholerAttrappe.ereignisse.append("nachholer.stop")


@pytest.fixture()
def nachholer_ersetzt(monkeypatch, ersetzt):
    """Dazu: Nachholer, `nachholen_alle` und `wer_bauen` ersetzt; der Pool meldet sein Schliessen in die Ereignisse."""
    import psycopg_pool

    _NachholerAttrappe.gebaut, _NachholerAttrappe.ereignisse = [], []
    gerufen: dict = {"nachholen": [], "wer_bauen": []}
    echt_wer_bauen = zutritt.wer_bauen

    class _PoolMitEreignis(_Pool):
        def close(self, *args, **kwargs) -> None:
            _NachholerAttrappe.ereignisse.append("pool.close")
            super().close(*args, **kwargs)

    def _nachholen(*werte):
        gerufen["nachholen"].append(werte)
        return {}

    def _wer_bauen(*werte, **benannt):
        gerufen["wer_bauen"].append((werte, benannt))
        return echt_wer_bauen(*werte, **benannt)

    monkeypatch.setattr(psycopg_pool, "ConnectionPool", _PoolMitEreignis)
    monkeypatch.setattr(dienst, "Nachholer", _NachholerAttrappe)
    monkeypatch.setattr(dienst, "nachholen_alle", _nachholen)
    monkeypatch.setattr(zutritt, "wer_bauen", _wer_bauen)
    return gerufen


def _pm_einstellen(umgebung: Path, monkeypatch) -> None:
    (umgebung / "pm-token").write_text(_PM_TOKEN + "\n", encoding="utf-8")
    monkeypatch.setenv("ABRECHNUNG_PM_URL", "https://pm.example.invalid/mcp")
    monkeypatch.setenv("ABRECHNUNG_PM_TOKEN_FILE", str(umgebung / "pm-token"))


def _sales_kennung_an_wer_bauen(gerufen: dict) -> object:
    [(werte, benannt)] = gerufen["wer_bauen"]
    return benannt["sales_kennung"] if "sales_kennung" in benannt else werte[3]


def test_main_baut_nachholer_und_sales(umgebung, ersetzt, nachholer_ersetzt, monkeypatch):
    _pm_einstellen(umgebung, monkeypatch)
    monkeypatch.setenv("ABRECHNUNG_SALES_KENNUNG", _KEY)
    assert dienst.main([]) == 0
    [(args, kwargs)] = ersetzt["app_bauen"]
    quellen, auftraege = kwargs["quellen"], kwargs["auftraege"]
    # Der Anschluss an Auftraege nimmt den pm-Leser der Quellen: kein zweiter pm-Client.
    assert isinstance(quellen.pm, PmLeser) and isinstance(auftraege, PmAuftraege) and auftraege._pm is quellen.pm
    [nachholer] = _NachholerAttrappe.gebaut
    assert nachholer.gestartet and nachholer.gehalten and nachholer.angaben == {}
    nachholer.schritt()
    # Ohne feste Organisation: der Nachholer laeuft fuer jede Organisation, die der Speicher kennt.
    # pm-claw bekommt nur die Vertraege der Heim-Marke, der eingestellten Organisation (bis Welle 1c).
    [(speicher_, auftraege_, jetzt, heim)] = nachholer_ersetzt["nachholen"]
    assert (speicher_, auftraege_, heim) == (args[0], auftraege, ORG) and isinstance(speicher_, PgSpeicher)
    assert kwargs["heim"] == ORG
    assert jetzt.tzinfo is not None and abs((datetime.now(timezone.utc) - jetzt).total_seconds()) < 60
    # Erst der Nachholer, dann der Pool (M4 aus Aufgabe 6): kein Lauf mehr auf einem geschlossenen Pool.
    assert _NachholerAttrappe.ereignisse == ["nachholer.start", "nachholer.stop", "pool.close"]
    assert _sales_kennung_an_wer_bauen(nachholer_ersetzt) == _KEY


def test_main_ohne_pm_kein_nachholer(umgebung, ersetzt, nachholer_ersetzt):
    assert dienst.main([]) == 0
    [(_args, kwargs)] = ersetzt["app_bauen"]
    assert kwargs["quellen"].pm is None and kwargs["auftraege"] is None
    assert _NachholerAttrappe.gebaut == [] and _NachholerAttrappe.ereignisse == ["pool.close"]
    assert nachholer_ersetzt["nachholen"] == []
    assert _sales_kennung_an_wer_bauen(nachholer_ersetzt) is None


def test_main_haelt_den_nachholer_vor_dem_pool_auch_wenn_der_server_scheitert(umgebung, ersetzt, nachholer_ersetzt,
                                                                             monkeypatch):
    import uvicorn

    _pm_einstellen(umgebung, monkeypatch)

    def _scheitert(a, **angaben):
        raise RuntimeError("Server gescheitert")

    monkeypatch.setattr(uvicorn, "run", _scheitert)
    with pytest.raises(RuntimeError):
        dienst.main([])
    assert _NachholerAttrappe.ereignisse == ["nachholer.start", "nachholer.stop", "pool.close"]
    [(_args, kwargs)] = ersetzt["app_bauen"]
    assert kwargs["quellen"].pm._client.is_closed


def test_main_mit_echtem_nachholer_haelt_ihn_an(umgebung, ersetzt, monkeypatch):
    """Ohne Attrappe: Der echte Nachholer laeuft waehrend des Servers als Faden und ist nach main beendet."""
    import threading
    import uvicorn

    _pm_einstellen(umgebung, monkeypatch)
    laeuft: list[bool] = []

    def _run(a, **angaben):
        laeuft.append(any(f.name == "weitergabe-nachholer" and f.is_alive() for f in threading.enumerate()))

    monkeypatch.setattr(uvicorn, "run", _run)
    assert dienst.main([]) == 0
    assert laeuft == [True]
    assert not [f for f in threading.enumerate() if f.name == "weitergabe-nachholer" and f.is_alive()]


# --- Pipeline Teil E, Aufgabe 1: Sales holt das Druck-HTML eines gesendeten Angebots ----------------

_DRUCK_ERST_NACH_SENDEN = "Ein Angebot ohne Nummer gibt es für Sales nicht als Druck."
_FEHLT = {"fehler": "Angebot nicht gefunden."}


def _sales_druck(angebot_id: str, kontakt: str | None = "lead-1", art: str = "sales"):
    weg = f"/v1/sales/angebote/{angebot_id}/druck"
    return c(art).get(weg, params=None if kontakt is None else {"kontakt_ref": kontakt})


def gesendetes_projekt(kontakt: str = "lead-1") -> dict:
    """Ein Angebot an das Projekt `probe-projekt` mit dem Sales-Kontakt `kontakt`, gesendet vom Menschen."""
    m = c("mensch")
    a = m.post("/v1/angebote", json={**_PROJEKT, "kontakt_ref": kontakt})
    assert a.status_code == 201, a.text
    g = m.post(f"/v1/angebote/{a.json()['id']}/senden", json={"version": a.json()["version"], **_EMPFAENGER})
    assert g.status_code == 200, g.text
    return g.json()


def gesendet_an_kunden_mit_kontakt(kontakt: str = "lead-2") -> dict:
    """Ein Angebot an einen Kunden, der den Sales-Kontakt `kontakt` traegt (Folgeauftrag), gesendet."""
    m = c("mensch")
    k = m.post("/v1/kunden", json={**_KUNDE_NEU, "rechnungsname": "Folge GmbH", "kontakt_ref": kontakt})
    assert k.status_code == 201, k.text
    a = m.post("/v1/angebote", json={"kunde_id": k.json()["id"], "zeilen": _ZEILE})
    assert a.status_code == 201, a.text
    g = m.post(f"/v1/angebote/{a.json()['id']}/senden",
               json={"version": a.json()["version"], "kunde_version": k.json()["version"]})
    assert g.status_code == 200, g.text
    return g.json()


def test_sales_druck_gesendet():
    g = gesendetes_projekt()
    r = _sales_druck(g["id"])
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "text/html; charset=utf-8"
    assert r.headers["content-security-policy"] == dienst.CSP_DRUCK == "default-src 'none'; style-src 'unsafe-inline'"
    assert r.headers["cache-control"] == "no-store"
    assert g["nummer"] in r.text and "Probe GmbH" in r.text
    # Inhalt wie die Druckansicht der Abrechnung
    assert r.text == c("mensch").get(f"/v1/angebote/{g['id']}/druck").text


def test_sales_druck_kunden_angebot_ueber_kontakt():
    g = gesendet_an_kunden_mit_kontakt("lead-2")
    r = _sales_druck(g["id"], "lead-2")
    assert r.status_code == 200, r.text
    assert g["nummer"] in r.text and "Folge GmbH" in r.text


def test_sales_druck_fremder_kontakt_404():
    g = gesendet_an_kunden_mit_kontakt("lead-2")
    fremd_ = _sales_druck(g["id"], "lead-9")
    unbekannt = _sales_druck("0" * 32, "lead-2")
    assert (fremd_.status_code, fremd_.json()) == (404, _FEHLT)
    assert (unbekannt.status_code, unbekannt.json()) == (404, _FEHLT)
    assert fremd_.content == unbekannt.content
    # Auch ein Angebot an ein Projekt mit anderem Kontakt ist fremd.
    p = gesendetes_projekt("lead-1")
    assert (_sales_druck(p["id"], "lead-2").status_code, _sales_druck(p["id"], "lead-2").json()) == (404, _FEHLT)


def test_sales_druck_entwurf_409():
    m = c("mensch")
    entwurf = m.post("/v1/angebote", json=_PROJEKT).json()
    weg = m.post("/v1/angebote", json=_PROJEKT).json()
    assert m.post(f"/v1/angebote/{weg['id']}/verwerfen", json={}).status_code == 200
    for a in (entwurf, weg):
        r = _sales_druck(a["id"])
        assert (r.status_code, r.json()) == (409, {"fehler": _DRUCK_ERST_NACH_SENDEN}), a["id"]
    assert dienst.DRUCK_ERST_NACH_SENDEN == _DRUCK_ERST_NACH_SENDEN

    angenommen = angenommenes_projekt()
    abgelehnt = gesendetes_projekt()
    assert m.post(f"/v1/angebote/{abgelehnt['id']}/entscheidung", json={"stand": "abgelehnt",
                                                                       "grund": "Probe"}).status_code == 200
    zurueck = gesendetes_projekt()
    assert m.post(f"/v1/angebote/{zurueck['id']}/zurueckziehen", json={"grund": "Probe"}).status_code == 200
    for a in (angenommen, abgelehnt, zurueck):
        r = _sales_druck(a["id"])
        assert r.status_code == 200, (a["id"], r.text)
        assert a["nummer"] in r.text
    assert "Zurückgezogen am" in _sales_druck(zurueck["id"]).text


def test_sales_druck_ohne_kontakt_422():
    g = gesendetes_projekt()
    ohne = _sales_druck(g["id"], None)
    assert (ohne.status_code, ohne.json()) == (422, {"fehler": "Die Anfrage ist ungültig."})
    for kontakt in ("", "x" * 101):
        r = _sales_druck(g["id"], kontakt)
        assert (r.status_code, r.json()) == (422, {"fehler": dienst.KONTAKT_UNGUELTIG}), kontakt
    # Zweimal genannt ist nicht eindeutig.
    zweimal = c("sales").get(f"/v1/sales/angebote/{g['id']}/druck?kontakt_ref=lead-1&kontakt_ref=lead-9")
    assert zweimal.status_code == 422
    # Die Pruefung des Kontakts kommt vor dem Lesen: auch zu einem unbekannten Angebot 422, nicht 404.
    assert _sales_druck("0" * 32, "").status_code == 422


def test_sales_druck_nur_sales():
    g = gesendetes_projekt()
    for art in ("mensch", "agent", "fremd", "kollegin"):
        r = _sales_druck(g["id"], art=art)
        assert (r.status_code, r.json()) == (403, _VERBOTEN), art
    assert nicht_angemeldet().get(f"/v1/sales/angebote/{g['id']}/druck",
                                  params={"kontakt_ref": "lead-1"}).status_code == 401
    # Teil Ds Sperre gilt auch hier: der Sales-Schluessel kommt nicht auf den Druck der Abrechnung.
    r = c("sales").get(f"/v1/angebote/{g['id']}/druck")
    assert (r.status_code, r.json()) == (403, _VERBOTEN)
    routen = {r.path: getattr(r.endpoint, "handlung", None) for r in app.routes if isinstance(r, APIRoute)}
    assert routen["/v1/sales/angebote/{angebot_id}/druck"] == "sales"
