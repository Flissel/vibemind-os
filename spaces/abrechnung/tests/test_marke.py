"""Die Abrechnung folgt der Marke der Anfrage (Welle 1a, Aufgabe 2).

Die Marke kommt nur aus dem Ergebnis des Einlass (`organisation_der_anfrage`), gewaehlt mit dem Kopf
`X-VibeMind-Organisation`. Ohne Kopf gilt die eingestellte Organisation `vibemind` wie bisher. Ein Datensatz
einer anderen Marke ist fuer die Anfrage nicht da (404). Eine Marke, die die Auskunft nicht erlaubt hat, ist 403,
nie still die Daten der eingestellten. Der Nachholer bearbeitet jede Organisation fuer sich.

Der Einlass fragt nie das Netz, sondern `hilfen.Holen`. Alle Werte sind erfunden.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from fastapi import Response
from fastapi.testclient import TestClient

from spaces.abrechnung import zutritt
from spaces.abrechnung.auftraege import nachholen_alle
from spaces.abrechnung.aussteller import AusstellerFehlt, AusstellerNichtDa
from spaces.abrechnung.dienst import CSP_DRUCK, WEITERGABE_NICHT_EINGERICHTET, app_bauen
from spaces.abrechnung.modell import Angebot, Aussteller, PaketZeile, Position, Urheber, Vertrag
from spaces.abrechnung.quellen import KONTAKT_FEHLT, PROJEKT_FEHLT
from spaces.abrechnung.speicher import Speicher, SpeicherImGedaechtnis, ZeilenEingabe
from spaces.abrechnung.tests.hilfen import AU, Holen, Quelle, auskunft, einlass_fuer
from spaces.abrechnung.tests.pm_attrappe import PmAttrappe
from spaces.abrechnung.tests.test_auftraege import AuftraegeAttrappe
from spaces.abrechnung.tests.test_quellen_wege import KONTAKT, SLUG, pm_antworten, quellen_attrappen, sales_attrappe
from spaces.zugang.einlass import KOPF_ORGANISATION

ORG = "vibemind"            # die eingestellte Organisation, die Heim-Marke ohne Kopf
MARKE = "markeb"            # eine andere Marke unter derselben uebergeordneten Organisation
UEBER = "plattform"
SCHLUESSEL = "dienst-schluessel-0123456789abcdefghij"      # der eigene Schluessel des Dienstes
MITGLIED = "mitglied-wert"
PROGRAMM = "vmk_sales-programm-wert"
KONTO = "5a7c0e11b2d34f6a8b9c0d1e2f3a4b5c"
KEY = "9f8e7d6c5b4a39281706f5e4d3c2b1a0"                    # der Programm-Schluessel von Sales
T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
M = Urheber("Fenja", "mensch")
BERATUNG = Position("beratung", "Beratung", "stunde", 12000, "")
KOMMEND_AB = date(2027, 1, 4)
ZEILE = [{"schluessel": "beratung", "menge_hundertstel": 100}]
KEIN_ZUGANG = {"fehler": "Kein Zugang zur Abrechnung."}
# Die Firmendaten der beiden Marken; kein Feld kommt in der anderen oder in der Einstellung (`AU`) vor.
FIRMA = {ORG: Aussteller("Heim Probe GmbH", "Heimweg 1\n00000 Heimstadt", "heim@example.org", "Heimsatz"),
         MARKE: Aussteller("Marke Probe KG", "Markenweg 2\n00000 Markenstadt", "marke@example.org", "Markensatz")}


def holen_beide() -> Holen:
    """Mitglied und Sales-Schluessel duerfen in beiden Marken in die Abrechnung."""
    return Holen({
        (ORG, MITGLIED): auskunft(ORG, "member", KONTO),
        (MARKE, MITGLIED): auskunft(MARKE, "member", KONTO, ueber=UEBER),
        (ORG, PROGRAMM): auskunft(ORG, "key", KEY),
        (MARKE, PROGRAMM): auskunft(MARKE, "key", KEY, ueber=UEBER),
    })


class _Auftraege(AuftraegeAttrappe):
    """Wie die Attrappe aus test_auftraege, merkt sich dazu jede Frage nach der Steuernummer (K4)."""

    def __init__(self) -> None:
        super().__init__(steuer="12/345/67890")
        self.k4: list[str] = []

    def steuernummer(self, slug: str) -> str:
        self.k4.append(slug)
        return super().steuernummer(slug)


def welt(stufe: str = "melden", holen: Holen | None = None, ueber: str = UEBER,
         firma: Quelle | None = None) -> SimpleNamespace:
    """Ein Speicher im Gedaechtnis und die App darueber, mit dem echten Zutritt und einem Einlass ohne Netz.
    pm-claw, Sales, Auftraege und die Firmendaten sind Attrappen, die jeden Aufruf mitschreiben; Heim-Marke ist
    vibemind. Ohne `firma` hat jede der beiden Marken eigene Firmendaten."""
    firma = firma if firma is not None else Quelle(dict(FIRMA))
    holen = holen if holen is not None else holen_beide()
    speicher = SpeicherImGedaechtnis()
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen, ueber), ORG, SCHLUESSEL, KEY)
    pm, sales, att = PmAttrappe(antworten=pm_antworten()), sales_attrappe(), _Auftraege()
    app = app_bauen(speicher, wer, AU, uhr=lambda: T, quellen=quellen_attrappen(pm, sales), auftraege=att, heim=ORG,
                    firmendaten=firma)
    return SimpleNamespace(s=speicher, holen=holen, app=app, pm=pm, sales=sales, att=att, firma=firma)


def client(w: SimpleNamespace, wert: str, kopf: str | None = None) -> TestClient:
    koepfe = {"authorization": f"Bearer {wert}"}
    if kopf is not None:
        koepfe[KOPF_ORGANISATION] = kopf
    return TestClient(w.app, headers=koepfe)


def als(w: SimpleNamespace, org: str, wert: str = MITGLIED) -> TestClient:
    """Eine Anfrage fuer `org`: die Heim-Marke ohne Kopf, jede andere mit Kopf."""
    return client(w, wert, None if org == ORG else org)


def stand(s: Speicher) -> tuple:
    """Alles, was eine Anfrage in irgendeiner der beiden Marken aendern koennte."""
    return tuple((s.fassungen(o), s.pakete(o), s.kunden(o), s.angebote(o), s.vertraege(o), s.verlauf(o, 500))
                 for o in (ORG, MARKE))


def einrichten(s: Speicher, org: str) -> dict[str, str]:
    """Daten einer Organisation, direkt im Speicher: Preisliste mit kommender Fassung, Paket, Kunde mit
    Sales-Kontakt, ein Entwurf, ein gesendetes, ein angenommenes Angebot und ein Vertrag."""
    s.fassung_anlegen(org, date(2026, 1, 1), [BERATUNG], M, T)
    kommend = s.fassung_anlegen(org, KOMMEND_AB, [BERATUNG], M, T)
    paket = s.paket_anlegen(org, "Einstieg", [PaketZeile("beratung", 100)], M, T)
    k = s.kunde_anlegen(org, "Beispiel GmbH", "Musterweg 1\n00000 Beispielstadt", "", "lead-1", M, T)

    def angebot(stand_: str) -> Angebot:
        a = s.angebot_speichern(org, None, None, k.id, [ZeilenEingabe("beratung", 100)], 30, M, T)
        if stand_ != "entwurf":
            a = s.angebot_senden(org, a.id, a.version, k.version, M, T, aussteller=AU)
        if stand_ == "angenommen":
            a = s.angebot_entscheiden(org, a.id, "angenommen", "", M, T)
        return a

    entwurf, gesendet, angenommen, mit_vertrag = (angebot("entwurf"), angebot("gesendet"), angebot("angenommen"),
                                                  angebot("angenommen"))
    v, _ = s.vertrag_unterschreiben(org, mit_vertrag.id, None, None, None, None, M, T)
    return {"fassung": kommend.id, "paket": paket.id, "kunde": k.id, "entwurf": entwurf.id, "gesendet": gesendet.id,
            "angenommen": angenommen.id, "vertrag": v.id}


# --- Mit Kopf arbeitet die Anfrage in der Marke --------------------------------------------------

def test_kopf_markeb_legt_angebot_in_markeb_an():
    w = welt()
    b = als(w, MARKE)
    assert b.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2026-01-01", "positionen": [
        {"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 12000, "text": ""}]}
    ).status_code == 201
    kunde = b.post("/v1/kunden", json={"rechnungsname": "Marke B GmbH", "anschrift": "", "mail": "",
                                       "kontakt_ref": ""}).json()["id"]
    r = b.post("/v1/angebote", json={"kunde_id": kunde, "zeilen": ZEILE})
    assert r.status_code == 201
    kennung = r.json()["id"]

    assert b.get(f"/v1/angebote/{kennung}").status_code == 200
    assert [a["id"] for a in b.get("/v1/angebote").json()] == [kennung]
    # Ohne Kopf gilt vibemind: dort gibt es das Angebot nicht.
    heim = als(w, ORG)
    assert heim.get(f"/v1/angebote/{kennung}").status_code == 404
    assert (heim.get("/v1/angebote").json(), heim.get("/v1/kunden").json(), heim.get("/v1/verlauf").json()) == \
        ([], [], [])
    assert heim.get("/v1/preisliste").json()["fassung"] is None
    # Im Speicher steht alles unter markeb, nichts unter vibemind.
    assert w.s.angebot(MARKE, kennung) is not None and w.s.angebot(ORG, kennung) is None
    assert [e.urheber.kennung for e in w.s.verlauf(MARKE, 500)] == [f"member:{KONTO}"] * 3
    # Der Kopf, der vibemind ausdruecklich nennt, ist dasselbe wie keiner.
    assert client(w, MITGLIED, ORG).get(f"/v1/angebote/{kennung}").status_code == 404


def test_kopf_fragt_die_auskunft_nach_genau_dieser_marke():
    """Der Kopf der eingestellten Marke ist dieselbe Frage wie keiner (die Antwort kommt aus dem Gedaechtnis);
    eine andere Marke ist eine eigene Frage."""
    w = welt()
    for kopf in (None, ORG, MARKE):
        assert client(w, MITGLIED, kopf).get("/v1/angebote").status_code == 200
    assert w.holen.rufe == [(ORG, MITGLIED), (MARKE, MITGLIED)]


# --- Ein Datensatz der anderen Marke ist nicht da: 404 auf jedem Weg ------------------------------

_RUMPF_FASSUNG = {"gueltig_ab": KOMMEND_AB.isoformat(), "ersetzt": "{fassung}", "positionen": [
    {"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 13000, "text": ""}]}
_SALES_VERTRAG = {"kontakt_ref": "lead-1", "wer": "Probe Mensch"}

# (Weg in der App, Methode, Adresse mit Platzhaltern, Rumpf, Wert). Jeder Weg mit einer Kennung steht hier;
# die Kennungen stammen aus der Organisation, die die Anfrage NICHT nennt.
FREMDE_WEGE = [
    ("/v1/angebote/{angebot_id}", "GET", "/v1/angebote/{entwurf}", None, MITGLIED),
    ("/v1/angebote/{angebot_id}", "PUT", "/v1/angebote/{entwurf}",
     {"version": 1, "kunde_id": "{kunde}", "zeilen": ZEILE}, MITGLIED),
    ("/v1/angebote/{angebot_id}/druck", "GET", "/v1/angebote/{gesendet}/druck", None, MITGLIED),
    ("/v1/angebote/{angebot_id}/senden", "POST", "/v1/angebote/{entwurf}/senden",
     {"version": 1, "kunde_version": 1}, MITGLIED),
    ("/v1/angebote/{angebot_id}/verwerfen", "POST", "/v1/angebote/{entwurf}/verwerfen", {}, MITGLIED),
    ("/v1/angebote/{angebot_id}/entscheidung", "POST", "/v1/angebote/{gesendet}/entscheidung",
     {"stand": "angenommen"}, MITGLIED),
    ("/v1/angebote/{angebot_id}/zurueckziehen", "POST", "/v1/angebote/{gesendet}/zurueckziehen",
     {"grund": "Kunde hat abgesagt"}, MITGLIED),
    ("/v1/angebote/{angebot_id}/berichtigen", "POST", "/v1/angebote/{angenommen}/berichtigen",
     {"stand": "gesendet", "grund": "versehentlich"}, MITGLIED),
    ("/v1/angebote/{angebot_id}/vertrag", "POST", "/v1/angebote/{angenommen}/vertrag", {}, MITGLIED),
    ("/v1/angebote", "POST", "/v1/angebote", {"kunde_id": "{kunde}", "zeilen": ZEILE}, MITGLIED),
    ("/v1/kunden/{kunde_id}", "PUT", "/v1/kunden/{kunde}",
     {"version": 1, "rechnungsname": "x", "anschrift": "", "mail": ""}, MITGLIED),
    ("/v1/pakete/{paket_id}/ausblenden", "POST", "/v1/pakete/{paket}/ausblenden", {}, MITGLIED),
    ("/v1/preisliste/fassungen", "POST", "/v1/preisliste/fassungen", _RUMPF_FASSUNG, MITGLIED),
    ("/v1/weitergabe/{vertrag_id}", "POST", "/v1/weitergabe/{vertrag}", {}, MITGLIED),
    ("/v1/sales/angebote/{angebot_id}/vertrag", "POST", "/v1/sales/angebote/{angenommen}/vertrag",
     _SALES_VERTRAG, PROGRAMM),
    ("/v1/sales/angebote/{angebot_id}/druck", "GET", "/v1/sales/angebote/{gesendet}/druck?kontakt_ref=lead-1",
     None, PROGRAMM),
]
# Die Quellen-Wege lesen pm-claw und Sales, die bis Welle 1c nur der Heim-Marke gehoeren: Fuer jede andere Marke
# sind sie 404, ohne dass die Quelle gefragt wird (test_quellen_nur_fuer_die_heim_marke). Ausnahme ist die
# Uebersicht der Projekte (`GET /v1/quellen/projekte`, ohne Kennung): Sie ist dort eine leere Liste.
QUELLEN_WEGE = [
    ("/v1/quellen/projekte/{slug}", f"/v1/quellen/projekte/{SLUG}", PROJEKT_FEHLT),
    ("/v1/quellen/kontakte/{kontakt_ref}", f"/v1/quellen/kontakte/{KONTAKT}", KONTAKT_FEHLT),
    ("/v1/quellen/kontakte/{kontakt_ref}/mails", f"/v1/quellen/kontakte/{KONTAKT}/mails", KONTAKT_FEHLT),
]
# Die Angebote zum Sales-Kontakt sind eine Liste ohne Kennung eines Datensatzes; test_listen_der_anderen_marke_
# sind_leer prueft sie.
OHNE_DATENSATZ = {"/v1/sales/kontakte/{kontakt_ref}/angebote"}


def _fuellen(wert: object, ids: dict[str, str]) -> object:
    if isinstance(wert, str):
        for name, kennung in ids.items():
            wert = wert.replace("{" + name + "}", kennung)
        return wert
    if isinstance(wert, dict):
        return {k: _fuellen(v, ids) for k, v in wert.items()}
    if isinstance(wert, list):
        return [_fuellen(v, ids) for v in wert]
    return wert


def test_jeder_weg_mit_kennung_steht_in_der_tabelle():
    w = welt()
    mit_kennung = {(m, r.path) for r in w.app.routes if isinstance(r, APIRoute) and r.path.startswith("/v1")
                   for m in r.methods if "{" in r.path or m in ("POST", "PUT")}
    in_tabelle = {(methode, weg) for weg, methode, *_ in FREMDE_WEGE} | {("GET", weg) for weg, *_ in QUELLEN_WEGE}
    # Ohne Kennung im Rumpf: Pakete und Kunden anlegen ziehen nichts aus einer anderen Marke heran.
    ohne_fremde_kennung = {("POST", "/v1/pakete"), ("POST", "/v1/kunden")}
    rest = {(m, p) for m, p in mit_kennung - in_tabelle - ohne_fremde_kennung if p not in OHNE_DATENSATZ}
    assert rest == set()


@pytest.mark.parametrize("eigen, fremd", [(ORG, MARKE), (MARKE, ORG)], ids=["vibemind-daten", "markeb-daten"])
@pytest.mark.parametrize("weg, methode, adresse, rumpf, wert", FREMDE_WEGE, ids=[f"{m} {a}" for _, m, a, *_ in FREMDE_WEGE])
def test_fremdes_angebot_ist_404(eigen, fremd, weg, methode, adresse, rumpf, wert):
    """Lesen, Aendern und Loeschen (Verwerfen) eines Angebots, Kunden und Vertrags mit Kennungen der anderen
    Marke: 404, und in keiner Marke aendert sich etwas. Dieselbe Anfrage aus der eigenen Marke ist nie 404."""
    w = welt()
    ids = einrichten(w.s, eigen)
    einrichten(w.s, fremd)                     # die anfragende Marke hat eigene Daten derselben Art
    vorher = stand(w.s)
    r = als(w, fremd, wert).request(methode, _fuellen(adresse, ids), json=_fuellen(rumpf, ids))
    assert r.status_code == 404, r.text
    assert stand(w.s) == vorher
    assert als(w, eigen, wert).request(methode, _fuellen(adresse, ids), json=_fuellen(rumpf, ids)).status_code != 404


@pytest.mark.parametrize("eigen, fremd", [(ORG, MARKE), (MARKE, ORG)], ids=["vibemind-daten", "markeb-daten"])
def test_listen_der_anderen_marke_sind_leer(eigen, fremd):
    w = welt()
    einrichten(w.s, eigen)
    f = als(w, fremd)
    for adresse in ("/v1/angebote", "/v1/kunden", "/v1/vertraege", "/v1/verlauf", "/v1/wartet"):
        assert f.get(adresse).json() == [], adresse
    assert f.get("/v1/preisliste").json() == {"fassung": None, "kommende": [], "verworfene": [], "pakete": []}
    assert als(w, fremd, PROGRAMM).get("/v1/sales/kontakte/lead-1/angebote").json() == {"angebote": []}
    assert len(als(w, eigen, PROGRAMM).get("/v1/sales/kontakte/lead-1/angebote").json()["angebote"]) == 3


# --- pm-claw und Sales nur fuer die Heim-Marke (bis Welle 1c) ------------------------------------

@pytest.mark.parametrize("weg, adresse, text", QUELLEN_WEGE, ids=[w for w, *_ in QUELLEN_WEGE])
def test_quellen_nur_fuer_die_heim_marke(weg, adresse, text):
    """Eine andere Marke bekommt 404 mit dem Satz eines unbekannten Projekts oder Kontakts; weder pm-claw noch
    Sales wird gefragt. Die Heim-Marke liest wie bisher."""
    w = welt()
    r = als(w, MARKE).get(adresse)
    assert (r.status_code, r.json()) == (404, {"fehler": text})
    assert (w.pm.anfragen, w.pm.aufrufe, w.sales.aufrufe) == ([], [], [])
    assert als(w, ORG).get(adresse).status_code == 200
    assert w.pm.aufrufe or w.sales.aufrufe


def _projekt_angebot(s: Speicher, org: str) -> Angebot:
    """Ein angenommenes Angebot an das Projekt SLUG zum Sales-Kontakt KONTAKT, noch ohne Vertrag."""
    s.fassung_anlegen(org, date(2026, 1, 1), [BERATUNG], M, T)
    a = s.angebot_speichern(org, None, None, None, [ZeilenEingabe("beratung", 200)], 30, M, T,
                            projekt_ref=SLUG, kontakt_ref=KONTAKT)
    a = s.angebot_senden(org, a.id, a.version, None, M, T, empfaenger_name="Probe GmbH", aussteller=AU)
    return s.angebot_entscheiden(org, a.id, "angenommen", "", M, T)


@pytest.mark.parametrize("org, steuer, k4", [(ORG, "12/345/67890", [SLUG]), (MARKE, "", [])])
def test_k4_vorschlag_nur_fuer_die_heim_marke(org, steuer, k4):
    w = welt()
    _projekt_angebot(w.s, org)
    [eintrag] = als(w, org, PROGRAMM).get(f"/v1/sales/kontakte/{KONTAKT}/angebote").json()["angebote"]
    assert eintrag["unterschreibbar"] and eintrag["vorschlag"]["steuernummer"] == steuer
    assert w.att.k4 == k4


def test_weitergabe_nur_fuer_die_heim_marke():
    """Fuer eine andere Marke gilt Auftraege als nicht eingerichtet: Der Vertrag aus Sales bleibt offen, der
    Knopf sagt 503 „nicht eingerichtet“, und pm-claw bekommt nichts. Die Heim-Marke meldet wie bisher."""
    w = welt()
    for org in (ORG, MARKE):
        _projekt_angebot(w.s, org)
    vertraege = {}
    for org in (MARKE, ORG):
        a = w.s.angebote(org)[0]
        r = als(w, org, PROGRAMM).post(f"/v1/sales/angebote/{a.id}/vertrag", json={"kontakt_ref": KONTAKT,
                                                                                   "wer": "Probe Mensch"})
        assert r.status_code == 200
        vertraege[org] = r.json()
    assert (vertraege[MARKE]["weitergabe"], vertraege[ORG]["weitergabe"]) == ("offen", "erledigt")
    assert w.att.meldungen == [(SLUG, w.s.angebote(ORG)[0].nummer)]
    knopf = als(w, MARKE).post(f"/v1/weitergabe/{vertraege[MARKE]['vertrag']['id']}", json={})
    assert (knopf.status_code, knopf.json()) == (503, {"fehler": WEITERGABE_NICHT_EINGERICHTET})
    assert len(w.att.meldungen) == 1
    assert [v.weitergegeben_am for v in w.s.vertraege(MARKE)] == [None]


# --- Eine Marke ohne Erlaubnis: 403, nie die Daten der eingestellten ------------------------------

@pytest.mark.parametrize("ueber, antwort", [
    (UEBER, (403, b"")),                                                # die Auskunft sagt fremd
    (UEBER, auskunft(ORG, "member", KONTO, ueber=UEBER)),               # sie nennt die eingestellte
    (UEBER, auskunft(MARKE, "member", KONTO)),                          # ohne uebergeordnete Organisation
    (UEBER, auskunft(MARKE, "member", KONTO, ueber="andere")),          # mit einer anderen uebergeordneten
    ("", auskunft(MARKE, "member", KONTO, ueber=UEBER)),                # der Dienst kennt keine uebergeordnete
], ids=["403", "eingestellte", "ohne-ueber", "anderes-ueber", "dienst-ohne-ueber"])
def test_fremde_marke_ohne_erlaubnis_403(ueber, antwort):
    holen = Holen({(ORG, MITGLIED): auskunft(ORG, "member", KONTO), (MARKE, MITGLIED): antwort})
    w = welt("scharf", holen, ueber)
    einrichten(w.s, ORG)
    vorher = stand(w.s)
    for methode, adresse, rumpf in (("GET", "/v1/angebote", None), ("GET", "/v1/ich", None),
                                    ("POST", "/v1/kunden", {"rechnungsname": "x", "anschrift": "", "mail": "",
                                                            "kontakt_ref": ""})):
        r = client(w, MITGLIED, MARKE).request(methode, adresse, json=rumpf)
        assert (r.status_code, r.json()) == (403, KEIN_ZUGANG), adresse
    assert stand(w.s) == vorher
    assert len(client(w, MITGLIED).get("/v1/angebote").json()) == 4          # ohne Kopf wie bisher


def test_fremde_marke_auf_melden_ist_abgelehnt_ohne_daten():
    """Auf `melden` lehnt der Einlass jeden Wert ab, den die Auskunft nicht erlaubt, mit 401 (Welle 0); auch
    dann kommen die Daten der eingestellten Marke nie heraus."""
    w = welt("melden", Holen({(ORG, MITGLIED): auskunft(ORG, "member", KONTO), (MARKE, MITGLIED): (403, b"")}))
    einrichten(w.s, ORG)
    r = client(w, MITGLIED, MARKE).get("/v1/angebote")
    assert (r.status_code, r.json()) == (401, {"fehler": "Nicht angemeldet."})


@pytest.mark.parametrize("kopf", ["", "MarkeB", "m", "x" * 40, "markeb,vibemind", "1markeb"])
def test_ungueltiger_kopf_ist_403(kopf):
    w = welt("scharf")
    einrichten(w.s, ORG)
    r = client(w, MITGLIED, kopf).get("/v1/angebote")
    assert (r.status_code, r.json()) == (403, KEIN_ZUGANG)


def test_stufe_aus_mit_fremdem_kopf_403():
    """Review Focus 1: Auf `aus` fragt niemand die Auskunft; eine andere Marke ist 403, nie vibemind."""
    w = welt("aus")
    einrichten(w.s, ORG)
    r = client(w, SCHLUESSEL, MARKE).get("/v1/angebote")
    assert (r.status_code, r.json()) == (403, KEIN_ZUGANG)
    assert client(w, SCHLUESSEL, "Kaputt!").get("/v1/angebote").status_code == 403
    assert len(client(w, SCHLUESSEL).get("/v1/angebote").json()) == 4
    assert len(client(w, SCHLUESSEL, ORG).get("/v1/angebote").json()) == 4
    assert client(w, MITGLIED, MARKE).get("/v1/angebote").status_code == 401      # nur der eigene Schluessel
    assert w.holen.werte == []


def test_eigener_schluessel_gilt_nur_fuer_die_eingestellte():
    """Der eigene Schluessel hat keine Auskunft, also keine Marke ausser der eingestellten."""
    w = welt("melden")
    einrichten(w.s, MARKE)
    r = client(w, SCHLUESSEL, MARKE).get("/v1/angebote")
    assert (r.status_code, r.json()) == (403, KEIN_ZUGANG)
    ohne = client(w, SCHLUESSEL).get("/v1/ich")
    assert (ohne.status_code, ohne.json()["name"]) == (200, "Betreiber")
    assert client(w, SCHLUESSEL).get("/v1/angebote").json() == []
    assert w.holen.werte == []                  # der eigene Schluessel geht auch mit Kopf nie an die Auskunft


# --- Der Nachholer: jede Organisation fuer sich (Review Focus 5) ---------------------------------

def _projekt_vertrag(s: Speicher, org: str, projekt: str) -> tuple[Angebot, Vertrag]:
    """Ein Vertrag zu einem angenommenen Angebot an `projekt`, mit offener Weitergabe."""
    s.fassung_anlegen(org, date(2026, 1, 1), [BERATUNG], M, T)
    a = s.angebot_speichern(org, None, None, None, [ZeilenEingabe("beratung", 200)], 30, M, T,
                            projekt_ref=projekt, kontakt_ref="lead-1")
    a = s.angebot_senden(org, a.id, a.version, None, M, T, empfaenger_name="Probe GmbH", aussteller=AU)
    a = s.angebot_entscheiden(org, a.id, "angenommen", "", M, T)
    v, _ = s.vertrag_unterschreiben(org, a.id, None, None, None, None, M, T)
    return a, v


class _Spion:
    """Der Speicher, der sich merkt, fuer welche Organisation gerade gelesen und geschrieben wird."""

    def __init__(self, s: SpeicherImGedaechtnis) -> None:
        self._s = s
        self.lauf = ""
        self.gelesen: list[tuple[str, str]] = []
        self.geschrieben: list[tuple[str, str]] = []

    def __getattr__(self, name: str) -> object:
        return getattr(self._s, name)

    def angebote(self, org: str) -> list[Angebot]:
        self.gelesen.append(("angebote", org))
        return self._s.angebote(org)

    def vertraege(self, org: str) -> list[Vertrag]:
        self.gelesen.append(("vertraege", org))
        self.lauf = org
        return self._s.vertraege(org)

    def vertrag_weitergegeben(self, org: str, vertrag_id: str, urheber: Urheber, jetzt: datetime) -> Vertrag:
        self.geschrieben.append((org, vertrag_id))
        return self._s.vertrag_weitergegeben(org, vertrag_id, urheber, jetzt)


class _Anschluss(AuftraegeAttrappe):
    """Merkt sich zu jeder Meldung die Organisation, deren Lauf sie geschickt hat."""

    def __init__(self, spion: _Spion) -> None:
        super().__init__()
        self.spion = spion
        self.je_lauf: list[tuple[str, str, str]] = []

    def vertrag_melden(self, slug: str, angebotsnummer: str) -> None:
        self.je_lauf.append((self.spion.lauf, slug, angebotsnummer))
        super().vertrag_melden(slug, angebotsnummer)


def test_nachholer_bearbeitet_jede_organisation_fuer_sich():
    """Jede Organisation wird genau einmal und nur mit ihren eigenen Vertraegen bearbeitet. pm-claw gehoert bis
    Welle 1c nur der Heim-Marke: Nur deren Vertrag wird gemeldet, der von markeb bleibt offen."""
    s = SpeicherImGedaechtnis()
    vertraege = {org: _projekt_vertrag(s, org, f"projekt-{org}") for org in (ORG, MARKE)}
    s.kunde_anlegen("nurkunde", "Ohne Angebot KG", "", "", "", M, T)          # ohne Angebot: nichts zu tun
    spion = _Spion(s)
    anschluss = _Anschluss(spion)
    jetzt = T + timedelta(minutes=5)

    assert nachholen_alle(spion, anschluss, jetzt, ORG) == {MARKE: (0, 1), ORG: (1, 0)}   # type: ignore[arg-type]

    assert sorted(spion.gelesen) == sorted([("angebote", MARKE), ("vertraege", MARKE),
                                            ("angebote", ORG), ("vertraege", ORG)])
    a_heim, v_heim = vertraege[ORG]
    assert anschluss.je_lauf == [(ORG, f"projekt-{ORG}", a_heim.nummer)]
    assert spion.geschrieben == [(ORG, v_heim.id)]
    assert ([x.weitergegeben_am for x in s.vertraege(ORG)], [x.weitergegeben_am for x in s.vertraege(MARKE)]) == \
        ([jetzt], [None])
    # Ein zweiter Lauf meldet nichts mehr; markeb bleibt offen und wird nie gemeldet.
    assert nachholen_alle(spion, anschluss, jetzt, ORG) == {MARKE: (0, 1), ORG: (0, 0)}   # type: ignore[arg-type]
    assert len(anschluss.meldungen) == 1


def test_nachholer_eine_organisation_haelt_die_anderen_nicht_auf(caplog):
    s = SpeicherImGedaechtnis()
    _projekt_vertrag(s, MARKE, "projekt-markeb")
    a, _ = _projekt_vertrag(s, ORG, "projekt-vibemind")

    class Kaputt(_Spion):
        def angebote(self, org: str) -> list[Angebot]:
            if org == MARKE:
                raise RuntimeError("Geheimtext")
            return super().angebote(org)

    caplog.set_level(logging.DEBUG)
    spion = Kaputt(s)
    anschluss = _Anschluss(spion)
    assert nachholen_alle(spion, anschluss, T, ORG) == {ORG: (1, 0)}                   # type: ignore[arg-type]
    assert anschluss.meldungen == [("projekt-vibemind", a.nummer)]
    assert s.vertraege(ORG)[0].weitergegeben_am == T and s.vertraege(MARKE)[0].weitergegeben_am is None
    zeilen = [r.getMessage() for r in caplog.records if r.name == "abrechnung.auftraege"]
    assert zeilen == [f"Nachholen: Organisation {MARKE} uebersprungen (RuntimeError)"]
    assert "Geheimtext" not in caplog.text


def test_quellen_ohne_heim_marke_lassen_sich_nicht_bauen():
    """Fail closed: Wer pm-claw, Sales oder Auftraege anschliesst, muss die Heim-Marke nennen."""
    wer = zutritt.wer_bauen(einlass_fuer("melden", ORG, holen_beide(), UEBER), ORG, SCHLUESSEL, KEY)
    for angaben in ({"quellen": quellen_attrappen()}, {"auftraege": _Auftraege()}):
        with pytest.raises(ValueError, match="heim"):
            app_bauen(SpeicherImGedaechtnis(), wer, AU, **angaben)          # type: ignore[arg-type]
    assert app_bauen(SpeicherImGedaechtnis(), wer, AU) is not None          # ohne Quellen braucht es keine


# --- Der Aussteller kommt von der Marke der Anfrage ------------------------------------------------

def _teile(au: Aussteller) -> list[str]:
    """Woran man einen Aussteller auf dem Blatt erkennt: jede Zeile jedes Feldes, das er hat. Den Ort aus `AU`
    traegt auch der Kunde aus `einrichten`; er zaehlt darum nicht."""
    return [zeile for feld in (au.name, au.anschrift, au.mail, au.hinweis) for zeile in feld.splitlines()
            if zeile and zeile != "00000 Beispielstadt"]


def _zeigt_nur(text: str, au: Aussteller) -> None:
    assert all(teil in text for teil in _teile(au))
    for anderer in (*FIRMA.values(), AU):
        if anderer != au:
            assert not any(teil in text for teil in _teile(anderer))


def test_jede_marke_druckt_ihre_firmendaten():
    w = welt()
    for org in (ORG, MARKE):
        ids, c = einrichten(w.s, org), als(w, org)
        entwurf = c.get(f"/v1/angebote/{ids['entwurf']}/druck")
        assert entwurf.status_code == 200 and "Angebot (Entwurf)" in entwurf.text
        _zeigt_nur(entwurf.text, FIRMA[org])
        g = c.post(f"/v1/angebote/{ids['entwurf']}/senden", json={"version": 1, "kunde_version": 1})
        assert (g.status_code, g.json()["nummer"]) == (200, "AN-2026-0004")
        assert w.s.angebot(org, ids["entwurf"]).aussteller == FIRMA[org]
        gesendet = c.get(f"/v1/angebote/{ids['entwurf']}/druck")
        assert gesendet.status_code == 200 and "AN-2026-0004" in gesendet.text
        _zeigt_nur(gesendet.text, FIRMA[org])
    assert w.firma.rufe == [(ORG, MITGLIED)] * 2 + [(MARKE, MITGLIED)] * 2      # je Entwurf und Senden einmal


def test_marke_ohne_firmendaten():
    """Ohne Firmendaten hat eine andere Marke keinen Aussteller: 409 mit dem Satz, auch in der Druckansicht, und
    nie der eingestellte. Der Entwurf bleibt, eine Nummer ist nicht verbraucht."""
    w = welt(firma=Quelle({ORG: FIRMA[ORG]}))
    ids, c, satz = einrichten(w.s, MARKE), als(w, MARKE), str(AusstellerFehlt())
    vorher = stand(w.s)
    r = c.post(f"/v1/angebote/{ids['entwurf']}/senden", json={"version": 1, "kunde_version": 1})
    assert (r.status_code, r.json()) == (409, {"fehler": satz})
    d = c.get(f"/v1/angebote/{ids['entwurf']}/druck")
    assert (d.status_code, d.headers["content-type"]) == (409, "text/html; charset=utf-8")
    assert d.headers["content-security-policy"] == CSP_DRUCK and d.headers["cache-control"] == "no-store"
    assert satz in d.text
    for text in (r.text, d.text):
        assert not any(teil in text for au in (AU, FIRMA[ORG]) for teil in _teile(au))
    assert stand(w.s) == vorher
    # Mit Firmendaten geht dasselbe Senden durch, mit der naechsten Nummer.
    w.firma.antwort = dict(FIRMA)
    g = c.post(f"/v1/angebote/{ids['entwurf']}/senden", json={"version": 1, "kunde_version": 1})
    assert (g.status_code, g.json()["nummer"]) == (200, "AN-2026-0004")


def test_heim_marke_ohne_firmendaten_nimmt_die_einstellung():
    w = welt(firma=Quelle(None))
    ids, c = einrichten(w.s, ORG), als(w, ORG)
    _zeigt_nur(c.get(f"/v1/angebote/{ids['entwurf']}/druck").text, AU)
    assert c.post(f"/v1/angebote/{ids['entwurf']}/senden", json={"version": 1, "kunde_version": 1}).status_code == 200
    assert w.s.angebot(ORG, ids["entwurf"]).aussteller == AU


def test_eigener_schluessel_nimmt_die_einstellung_und_fragt_nicht():
    w = welt()
    ids, c = einrichten(w.s, ORG), client(w, SCHLUESSEL)
    _zeigt_nur(c.get(f"/v1/angebote/{ids['entwurf']}/druck").text, AU)
    assert c.post(f"/v1/angebote/{ids['entwurf']}/senden", json={"version": 1, "kunde_version": 1}).status_code == 200
    assert w.s.angebot(ORG, ids["entwurf"]).aussteller == AU and w.firma.rufe == []


@pytest.mark.parametrize("org", [ORG, MARKE])
def test_stoerung_der_firmendaten_ist_nie_die_einstellung(org):
    w = welt(firma=Quelle(AusstellerNichtDa()))
    ids, c, satz = einrichten(w.s, org), als(w, org), str(AusstellerNichtDa())
    vorher = stand(w.s)
    r = c.post(f"/v1/angebote/{ids['entwurf']}/senden", json={"version": 1, "kunde_version": 1})
    assert (r.status_code, r.json()) == (503, {"fehler": satz})
    d = c.get(f"/v1/angebote/{ids['entwurf']}/druck")
    assert (d.status_code, d.headers["content-type"]) == (503, "text/html; charset=utf-8")
    assert d.headers["content-security-policy"] == CSP_DRUCK and satz in d.text
    assert not any(teil in r.text + d.text for teil in _teile(AU))
    assert stand(w.s) == vorher


# --- Kein Zwischenspeicher ueber Marken hinweg ----------------------------------------------------

def _vary(r) -> list[str]:
    return [t.strip().lower() for t in r.headers.get("vary", "").split(",") if t.strip()]


def test_antworten_sind_nie_zwischengespeichert_und_variieren_mit_der_marke():
    """Die App speichert Antworten nach der Adresse; den Kopf der Marke setzt sie erst danach. Darum sagt
    jede Antwort `no-store` und `Vary: X-VibeMind-Organisation`, damit nie die Antwort einer Marke fuer
    die andere gilt. Auch Fehler (401, 404); ein eigenes Cache-Control bleibt, wie es ist."""
    w = welt()
    einrichten(w.s, ORG)
    einrichten(w.s, MARKE)
    antworten = [als(w, ORG).get("/v1/angebote"), als(w, MARKE).get("/v1/angebote"),
                 client(w, MITGLIED, "fremd").get("/v1/angebote"), als(w, MARKE).get("/v1/ich"),
                 als(w, ORG).get("/v1/angebote/gibt-es-nicht"), TestClient(w.app).get("/gesund")]
    assert [r.status_code for r in antworten] == [200, 200, 401, 200, 404, 200]
    for r in antworten:
        assert r.headers["cache-control"] == "no-store", r.url
        assert _vary(r).count(KOPF_ORGANISATION.lower()) == 1, r.url
        assert r.headers["x-content-type-options"] == "nosniff"


def test_vary_wird_ergaenzt_nicht_ersetzt():
    """Setzt eine Antwort selbst `Vary` oder `Cache-Control`, haengt die Abrechnung nur an bzw. laesst es."""
    w = welt()

    @w.app.get("/test-vary")
    def _mit_vary() -> Response:
        return Response("x", headers={"Vary": "Accept-Encoding", "Cache-Control": "private, max-age=5"})

    r = TestClient(w.app).get("/test-vary")
    assert _vary(r) == ["accept-encoding", KOPF_ORGANISATION.lower()]
    assert r.headers["cache-control"] == "private, max-age=5"
