"""Tests fuer dienst.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone

import pytest
from fastapi import FastAPI, Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from spaces.abrechnung.beispiel import AGENT, MENSCH, ORG, beispiel
from spaces.abrechnung.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.abrechnung.druck import Aussteller
from spaces.abrechnung.modell import Position, Urheber
from spaces.abrechnung.rechte import HANDLUNGEN
from spaces.abrechnung.speicher import SpeicherImGedaechtnis

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
AU = Aussteller("Beispiel-Betrieb", "Am Hof 2\n00000 Beispielstadt", "", "Erfundener Hinweis zur Steuer.")

# Wer fragt, steht im Test in einer Kopfzeile; ohne sie ist niemand angemeldet.
_WER = {"mensch": Angemeldet(ORG, MENSCH), "agent": Angemeldet(ORG, AGENT), "fremd": Angemeldet("andere", MENSCH),
        "kollegin": Angemeldet(ORG, Urheber("Kollegin", "mensch"))}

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
    app = app_bauen(speicher, _wer, AU, uhr=lambda: T)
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


def kv(kunde_id: str) -> int:
    """Die Version des Kunden, wie die Seite sie aus /v1/kunden geladen hat."""
    return next(k["version"] for k in c("mensch").get("/v1/kunden").json() if k["id"] == kunde_id)


def senden_rumpf(a: dict) -> dict:
    """Der Rumpf zum Senden: die gesehene Version des Angebots und die seines Kunden."""
    return {"version": a["version"], "kunde_version": kv(a["kunde"]["id"])}


def fuellen(wert):
    """Setzt {kunde}, {entwurf}, {gesendet} und {paket} durch echte Kennungen aus ORG, auch in
    Rumpf-Dicts und -Listen."""
    if isinstance(wert, str):
        return (wert.replace("{kunde}", kunde()).replace("{entwurf}", entwurf_id())
                .replace("{gesendet}", gesendet_id()).replace("{paket}", paket_id()))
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
    assert g.json()["nummer"] == "AN-2026-0004"   # 0001 bis 0003 tragen die Beispielangebote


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
    ("PUT", "/v1/kunden/{kunde}", {"rechnungsname": "x", "anschrift": "", "mail": ""}),
    ("POST", "/v1/angebote/{entwurf}/senden", {"version": 1, "kunde_version": 1}),
    ("POST", "/v1/angebote/{entwurf}/verwerfen", {}),
    ("POST", "/v1/angebote/{gesendet}/entscheidung", {"stand": "angenommen"}),
    ("POST", "/v1/angebote", {"kunde_id": "{kunde}", "zeilen": _ABWEICHEND}),
    ("PUT", "/v1/angebote/{entwurf}", {"version": 1, "kunde_id": "{kunde}", "zeilen": _ABWEICHEND}),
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
    assert [r.path for r in v1 if getattr(r.endpoint, "handlung", None) not in HANDLUNGEN] == []


@pytest.mark.parametrize("methode,weg", [("POST", "/v1/kunden"), ("PUT", "/v1/kunden/{kunde}"),
                                         ("POST", "/v1/preisliste/fassungen"), ("POST", "/v1/pakete"),
                                         ("POST", "/v1/angebote/{gesendet}/entscheidung")])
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
    ("PUT", "/v1/kunden/{kunde}", {"rechnungsname": "x", "anschrift": "", "mail": ""}),
    ("PUT", "/v1/angebote/{entwurf}", {"version": 1, "kunde_id": "{kunde}", "zeilen": _ZEILE}),
    ("PUT", "/v1/angebote/{entwurf}", {"version": 1, "kunde_id": "{kunde}", "gueltig_tage": 14, "zeilen": _ZEILE}),
    ("POST", "/v1/angebote/{entwurf}/senden", {"version": 1, "kunde_version": 1}),
    ("POST", "/v1/angebote/{entwurf}/verwerfen", {}),
    ("POST", "/v1/angebote/{gesendet}/entscheidung", {"stand": "angenommen"}),
    ("POST", "/v1/angebote/{gesendet}/entscheidung", {"stand": "abgelehnt", "grund": "zu teuer"}),
    ("POST", "/v1/angebote", {"kunde_id": "{kunde}", "zeilen": _ZEILE}),
    ("POST", "/v1/angebote", {"kunde_id": "{kunde}", "paket_id": "{paket}"}),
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
    assert vorher_fremd == ([], [], {"fassung": None, "kommende": [], "pakete": []}, [])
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
    assert fremd().put(f"/v1/kunden/{kunde()}", json={"rechnungsname": "x", "anschrift": "", "mail": ""}).status_code == 404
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
    assert (g.status_code, g.json()["stand"], g.json()["nummer"]) == (200, "gesendet", "AN-2026-0004")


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
    r = c("mensch").request(methode, fuellen(weg), content=b"{}", headers=kopf)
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
    nach_silvester = app_bauen(s, _wer, AU, uhr=lambda: silvester)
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
    umbenannt = m.put(f"/v1/kunden/{kunde()}", json={"rechnungsname": "Umbenannt GmbH", "anschrift": "", "mail": ""})
    assert (umbenannt.status_code, umbenannt.json()["version"]) == (200, 2)
    vorher = _stand()
    r = m.post(f"/v1/angebote/{a['id']}/senden", json=geladen)
    assert (r.status_code, r.json()) == (409, {"fehler": _KUNDE_ALT})
    assert vorher == _stand()
    g = m.post(f"/v1/angebote/{a['id']}/senden", json={**geladen, "kunde_version": umbenannt.json()["version"]})
    assert g.status_code == 200
    assert (g.json()["nummer"], g.json()["empfaenger_name"]) == ("AN-2026-0004", "Umbenannt GmbH")


def test_bilder_tragen_version_und_angelegt_von():
    m = c("mensch")
    assert all(set(k) == {"id", "rechnungsname", "anschrift", "mail", "kontakt_ref", "version"}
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
_MIT_KENNUNG = {"mensch": Angemeldet(ORG, Urheber("Fenja", "mensch", _KENNUNG_MENSCH)),
                "agent": Angemeldet(ORG, Urheber("Agent", "agent", _KENNUNG_AGENT))}


def test_kennung_nicht_in_antworten():
    """Mensch und Agent tragen eine Kennung; keine Antwort unter /v1 nennt das Feld oder den Wert."""
    s = beispiel(T)
    kennung_app = app_bauen(s, lambda r: _MIT_KENNUNG[r.headers["x-test-wer"]], AU, uhr=lambda: T)
    m = TestClient(kennung_app, headers={"x-test-wer": "mensch"})
    ag = TestClient(kennung_app, headers={"x-test-wer": "agent"})
    antworten = []

    def merken(r):
        assert r.status_code < 300, (r.request.url, r.text)
        antworten.append(r)
        return r.json()

    k = merken(m.post("/v1/kunden", json={"rechnungsname": "Neu AG", "anschrift": "", "mail": "", "kontakt_ref": ""}))
    merken(m.put(f"/v1/kunden/{k['id']}", json={"rechnungsname": "Neu AG & Co", "anschrift": "", "mail": ""}))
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

    gelesen = set()
    for route in kennung_app.routes:
        if isinstance(route, APIRoute) and route.path.startswith("/v1") and "GET" in route.methods:
            pfad = route.path.replace("{angebot_id}", a["id"])
            for client in (m, ag):
                r = client.get(pfad)
                assert r.status_code == 200, pfad
                antworten.append(r)
            gelesen.add(route.path)
    assert {"/v1/ich", "/v1/verlauf", "/v1/angebote/{angebot_id}", "/v1/angebote/{angebot_id}/druck"} <= gelesen

    for r in antworten:
        for verboten in ("kennung", _KENNUNG_MENSCH, _KENNUNG_AGENT):
            assert verboten not in r.text, (r.request.url, verboten)
    # Die Kennungen sind wirklich angekommen: im Verlauf des Speichers stehen sie.
    assert {e.urheber.kennung for e in s.verlauf(ORG, 500)} >= {_KENNUNG_MENSCH, _KENNUNG_AGENT}
