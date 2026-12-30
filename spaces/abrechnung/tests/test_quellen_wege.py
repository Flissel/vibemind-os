"""Tests fuer die vier Lesewege `/v1/quellen/...` (Pipeline Teil B): Uebersicht der Projekte und ein
Projekt aus pm-claw, Kontakt und Mails aus Sales. Die Wege lesen nur, geben kein Geld aus pm-claw weiter und
bilden jede Quelle, die nicht da ist, auf 503 mit festem Text ab, ohne dass der Rest der Abrechnung stehen
bleibt.

pm-claw steht als `PmAttrappe` hinter einem echten `PmLeser`, Sales als `SalesAttrappe`. Alle Werte
sind erfunden."""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from spaces.abrechnung.beispiel import AGENT, AUSSTELLER, MENSCH, ORG, beispiel
from spaces.abrechnung.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.abrechnung.modell import Urheber
from spaces.abrechnung.pm_leser import PmLeser
from spaces.abrechnung.quellen import (
    GELD_SCHLUESSEL,
    KONTAKT_FEHLT,
    MAILS_TAGE,
    PM_AUS,
    PM_FELDER,
    PM_GESTOERT,
    PROJEKT_FEHLT,
    PROJEKTE_HOECHSTENS,
    SALES_AUS,
    SALES_GESTOERT,
    STUFEN,
    Quellen,
    QuelleNichtDa,
)
from spaces.abrechnung.speicher import SpeicherImGedaechtnis, ZeilenEingabe
from spaces.abrechnung.tests.hilfen import AU
from spaces.abrechnung.tests.pm_attrappe import TOKEN, URL, PmAttrappe

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
SLUG = "probe-projekt"
KONTAKT = "0b5e6c2a-4d1f-4e8a-9c3b-7f2d1e0a9b84"          # erfunden
MARKE = "markeb"                                          # eine andere Marke als die Heim-Marke
_WER = {"mensch": Angemeldet(ORG, MENSCH), "agent": Angemeldet(ORG, AGENT), MARKE: Angemeldet(MARKE, MENSCH),
        "sales": Angemeldet(ORG, Urheber("Sales", "agent", "key:sales-test"), sales=True)}


# --- Attrappen ------------------------------------------------------------------------------------

def projekt_antwort(**mehr: object) -> dict[str, object]:
    """Was pm-claws `projekt_lesen` der Rolle `abrechnung` liefert, mit Zaehlern, die die Abrechnung
    nicht weitergibt."""
    return {"slug": SLUG, "kuerzel": "PRB", "titel": "Probe-Webseite", "kundin_name": "Probe GmbH",
            "phase": "umsetzung", "aktiv": True, "template_version": 2, "zaehler": {"offen": 3},
            "abschnitte": {}, "warnungen_offen": 0, "entwuerfe_offen": 1, "entscheidungen": [],
            "externe_ref": KONTAKT, **mehr}


PHASEN = [{"phase": "aufnahme", "start": "2026-11-02", "ende": "2026-11-06", "status": "fertig"},
          {"phase": "umsetzung", "start": "2026-11-09", "ende": "2026-12-18", "status": "laeuft"}]


def steckbrief_antwort(**mehr: object) -> dict[str, object]:
    """Was `steckbrief_lesen` der Rolle `abrechnung` liefert (ohne Geld, `aufteilung` nur mit Stunden)."""
    return {"titel": "Probe-Webseite", "kunde": "Probe GmbH", "anbieter": "Beispiel-Betrieb",
            "projekttyp": "webseite", "groesse": "mittel", "stunden": 21,
            "aufteilung": [{"phase": "umsetzung", "stunden": 21}],
            "zeitplan_variante": "lang", "zeitplan_vorschlag": "kurz",
            "zeitraum": {"start": "2026-11-02", "ende": "2026-12-18"},
            "zusammenfassung": "Eine erfundene Webseite.", "zusammenfassung_status": "bestaetigt",
            "bereiche": [{"name": "web", "bestaetigt": True}], "portfolio": "nein", "phasen": PHASEN,
            "weiterfuehrend": ["Inhalte"], **mehr}


def feld(feld_id: str, kurz: str, antwort: str, status: str = "beantwortet") -> dict[str, object]:
    """Ein Feld, wie `feld_lesen` es liefert, mit Quelle, Beleg und wer, die die Abrechnung weglaesst."""
    return {"feld_id": feld_id, "kurz": kurz, "status": status, "antwort": antwort, "quelle": "mail-7",
            "beleg": "Zitat aus der Mail", "actor": "agent", "created_at": "2026-11-03T10:00:00+00:00"}


FELDER = [feld("K1", "Name", "Erika Probe"), feld("K2", "Firma", "Probe GmbH"),
          feld("K3", "Rechnungsadresse", "Probeweg 1\n00000 Probestadt"), feld("K4", "Steuernummer", "", "offen")]


def digest_eintrag(**mehr: object) -> dict[str, object]:
    """Ein Projekt, wie pm-claws `digest` es liefert."""
    return {"slug": SLUG, "phase": "umsetzung", "p1_offen": 2, "entwuerfe_offen": 1, "warnungen_offen": 0,
            "phase_vorschlag": None, **mehr}


def pm_antworten() -> dict[str, object]:
    return {"projekt_lesen": projekt_antwort(), "steckbrief_lesen": steckbrief_antwort(),
            "feld_lesen": {"felder": FELDER}, "digest": {"projekte": [digest_eintrag()]}}


class SalesAttrappe:
    """Statt des Sales-Lesers: liefert `kontakte` je Lead-ID und `mails` je Lead-ID; mit `fehler`
    wirft sie `QuelleNichtDa` mit diesem Text. `aufrufe` sammelt jeden Aufruf."""

    def __init__(self, kontakte: dict[str, dict[str, object]] | None = None,
                 mails: dict[str, list[dict[str, object]]] | None = None, fehler: str | None = None) -> None:
        self.kontakte = dict(kontakte or {})
        self.mail_liste = dict(mails or {})
        self.fehler = fehler
        self.aufrufe: list[tuple] = []

    def kontakt(self, lead_id: uuid.UUID) -> dict[str, object] | None:
        self.aufrufe.append(("kontakt", lead_id))
        if self.fehler is not None:
            raise QuelleNichtDa(self.fehler)
        return self.kontakte.get(str(lead_id))

    def mails(self, lead_id: uuid.UUID, tage: int) -> list[dict[str, object]]:
        self.aufrufe.append(("mails", lead_id, tage))
        if self.fehler is not None:
            raise QuelleNichtDa(self.fehler)
        return list(self.mail_liste.get(str(lead_id), []))


DATUM = datetime(2026, 12, 1, 8, 30, tzinfo=timezone.utc)


def kontakt_zeile(stufe: str = "won") -> dict[str, object]:
    return {"name": "Erika Probe", "firma": "Probe GmbH", "mail": "erika@probe.example.invalid",
            "bereiche": ["web", "marketing"], "stufe": stufe}


def sales_attrappe(stufe: str = "won") -> SalesAttrappe:
    return SalesAttrappe(
        kontakte={KONTAKT: kontakt_zeile(stufe)},
        mails={KONTAKT: [{"betreff": "Angebot Webseite", "datum": DATUM, "anfang": "Hallo, wir haben"},
                         {"betreff": "Rückfrage", "datum": DATUM - timedelta(days=3), "anfang": None}]})


def quellen_attrappen(pm: PmAttrappe | None = None, sales: SalesAttrappe | None = None) -> Quellen:
    """Quellen mit Attrappen: pm-claw hinter einem echten `PmLeser`."""
    pm = pm if pm is not None else PmAttrappe(antworten=pm_antworten())
    return Quellen(pm=PmLeser(URL, TOKEN, transport=pm.transport),
                   sales=sales if sales is not None else sales_attrappe())


# --- App ------------------------------------------------------------------------------------------

speicher: SpeicherImGedaechtnis


def _wer(request: Request) -> Angemeldet:
    wer = _WER.get(request.headers.get("x-test-wer", ""))
    if wer is None:
        raise NichtAngemeldet()
    return wer


def bauen(quellen: Quellen | None) -> FastAPI:
    global speicher
    speicher = beispiel(T)
    return app_bauen(speicher, _wer, AU, uhr=lambda: T, quellen=quellen, heim=ORG)


def c(a: FastAPI, art: str = "mensch") -> TestClient:
    return TestClient(a, headers={"x-test-wer": art})


def alle_schluessel(obj: object) -> set[str]:
    """Jeder Schluessel eines JSON-Werts, rekursiv durch Objekte und Listen."""
    if isinstance(obj, dict):
        return set(obj) | {s for wert in obj.values() for s in alle_schluessel(wert)}
    if isinstance(obj, list):
        return {s for wert in obj for s in alle_schluessel(wert)}
    return set()


WEGE = (f"/v1/quellen/projekte/{SLUG}", f"/v1/quellen/kontakte/{KONTAKT}", f"/v1/quellen/kontakte/{KONTAKT}/mails")
PROJEKTE = "/v1/quellen/projekte"
ALLE_WEGE = (PROJEKTE, *WEGE)


# --- feste Werte ----------------------------------------------------------------------------------

def test_feste_werte():
    assert MAILS_TAGE == 90
    assert PM_FELDER == ("K1", "K2", "K3", "K4")
    assert GELD_SCHLUESSEL == {"budget_eur", "aufteilung", "aufteilung_text", "satz_eur", "saetze", "betrag_eur",
                               "tokens", "token_rahmen", "token_hinweis"}
    assert STUFEN == {"new": "neu", "researched": "recherchiert", "qualified": "qualifiziert",
                      "contacted": "kontaktiert", "replied": "geantwortet", "meeting": "termin", "won": "gewonnen",
                      "lost": "verloren"}


# --- Zutritt --------------------------------------------------------------------------------------

def test_quellen_wege_fuer_mensch_und_agent():
    a = bauen(quellen_attrappen())
    for art in ("mensch", "agent"):
        for weg in ALLE_WEGE:
            r = c(a, art).get(weg)
            assert r.status_code == 200, (art, weg, r.text)
            assert r.headers["x-content-type-options"] == "nosniff"
    for weg in ALLE_WEGE:
        r = TestClient(a).get(weg)
        assert (r.status_code, r.json()) == (401, {"fehler": "Nicht angemeldet."})


def test_quellen_wege_tragen_die_handlung_lesen():
    a = bauen(None)
    wege = {r.path: getattr(r.endpoint, "handlung", None) for r in a.routes if getattr(r, "path", "").startswith(
        "/v1/quellen")}
    assert wege == {"/v1/quellen/projekte": "lesen", "/v1/quellen/projekte/{slug}": "lesen",
                    "/v1/quellen/kontakte/{kontakt_ref}": "lesen", "/v1/quellen/kontakte/{kontakt_ref}/mails": "lesen"}


# --- Uebersicht der Projekte ----------------------------------------------------------------------

EINTRAG = {"slug", "phase", "phase_vorschlag", "felder_offen", "mail_entwuerfe_offen", "warnungen_offen", "angebote"}


def pm_mit(*eintraege: object) -> PmAttrappe:
    return PmAttrappe(antworten={"digest": {"projekte": list(eintraege)}})


def angebot_an(projekt: str, gesendet: bool = False) -> None:
    """Ein Angebot an `projekt` im Speicher der zuletzt gebauten App."""
    a = speicher.angebot_speichern(ORG, None, None, None, [ZeilenEingabe("beratung", 100)], 30, MENSCH, T,
                                   projekt_ref=projekt, kontakt_ref=KONTAKT)
    if gesendet:
        speicher.angebot_senden(ORG, a.id, a.version, None, MENSCH, T, empfaenger_name="Probe GmbH",
                                aussteller=AUSSTELLER)


def test_projekte_liste_form():
    pm = pm_mit(digest_eintrag(), digest_eintrag(slug="zweites-projekt", phase="aufnahme", phase_vorschlag="umsetzung"))
    a = bauen(quellen_attrappen(pm))
    angebot_an(SLUG)
    angebot_an(SLUG, gesendet=True)
    r = c(a).get(PROJEKTE)
    assert r.status_code == 200
    bild = r.json()
    assert set(bild) == {"projekte", "abgeschnitten"} and bild["abgeschnitten"] is False
    assert bild["projekte"][0] == {"slug": "probe-projekt", "phase": "umsetzung", "phase_vorschlag": None,
                                   "felder_offen": 2, "mail_entwuerfe_offen": 1, "warnungen_offen": 0,
                                   "angebote": {"entwurf": 1, "gesendet": 1}}
    assert [p["slug"] for p in bild["projekte"]] == [SLUG, "zweites-projekt"]      # Reihenfolge von pm-claw
    assert bild["projekte"][1]["phase_vorschlag"] == "umsetzung"
    assert bild["projekte"][1]["angebote"] == {}
    assert pm.aufrufe == [("digest", {})]


def test_projekte_ohne_fremde_schluessel():
    pm = pm_mit(digest_eintrag(budget_eur=4321, kundin_name="Erika Probe", titel="Probe-Webseite"))
    r = c(bauen(quellen_attrappen(pm))).get(PROJEKTE)
    assert r.status_code == 200
    [eintrag] = r.json()["projekte"]
    assert set(eintrag) == EINTRAG
    assert "4321" not in r.text and "Erika Probe" not in r.text and "Probe-Webseite" not in r.text


def test_projekte_andere_marke_fragt_nicht():
    """Eine andere Marke hat hier keine Projekte: die leere Liste, auch wenn pm-claw nicht eingerichtet ist."""
    pm = pm_mit(digest_eintrag())
    for quellen in (quellen_attrappen(pm), None):
        r = c(bauen(quellen), MARKE).get(PROJEKTE)
        assert (r.status_code, r.json()) == (200, {"projekte": [], "abgeschnitten": False})
    assert pm.anfragen == [] and pm.aufrufe == []


def test_projekte_pm_aus():
    for quellen in (None, Quellen(pm=None, sales=sales_attrappe())):
        r = c(bauen(quellen)).get(PROJEKTE)
        assert (r.status_code, r.json()) == (503, {"fehler": PM_AUS})


_OHNE_SLUG = {s: wert for s, wert in digest_eintrag().items() if s != "slug"}


@pytest.mark.parametrize("antwort", [
    {"fehler": "x"}, {"fehler": "x", "projekte": []}, {}, {"projekte": None}, {"projekte": "x"}, {"projekte": [7]},
    {"projekte": [_OHNE_SLUG]}, {"projekte": [digest_eintrag(slug=7)]},
    {"projekte": [digest_eintrag(p1_offen="2")]}, {"projekte": [digest_eintrag(p1_offen=True)]},
    {"projekte": [digest_eintrag(p1_offen=-1)]}, {"projekte": [digest_eintrag(entwuerfe_offen=1.0)]},
    {"projekte": [digest_eintrag(warnungen_offen=None)]}, {"projekte": [digest_eintrag(phase=["umsetzung"])]},
    {"projekte": [digest_eintrag(phase=None)]}, {"projekte": [digest_eintrag(phase_vorschlag={"budget_eur": 1})]},
    {"projekte": [digest_eintrag(), 7]},
])
def test_projekte_pm_kaputt(antwort):
    r = c(bauen(quellen_attrappen(PmAttrappe(antworten={"digest": antwort})))).get(PROJEKTE)
    assert (r.status_code, r.json()) == (503, {"fehler": PM_GESTOERT})


def test_projekte_slug_ausserhalb_der_form_faellt_weg():
    pm = pm_mit(digest_eintrag(slug="Gross Geschrieben"), digest_eintrag(), digest_eintrag(slug=SLUG + "\n"))
    bild = c(bauen(quellen_attrappen(pm))).get(PROJEKTE).json()
    assert [p["slug"] for p in bild["projekte"]] == [SLUG]
    assert bild["abgeschnitten"] is False


def test_projekte_abgeschnitten():
    """Gezaehlt wird nach dem Auslassen: Ein Eintrag ausserhalb der Form macht die Liste nicht zu lang."""
    assert PROJEKTE_HOECHSTENS == 200
    viele = [digest_eintrag(slug=f"projekt-{i}") for i in range(PROJEKTE_HOECHSTENS + 1)]
    bild = c(bauen(quellen_attrappen(pm_mit(*viele)))).get(PROJEKTE).json()
    assert [p["slug"] for p in bild["projekte"]] == [e["slug"] for e in viele[:PROJEKTE_HOECHSTENS]]
    assert bild["abgeschnitten"] is True
    genau = [digest_eintrag(slug="Gross Geschrieben"), *viele[:PROJEKTE_HOECHSTENS]]
    bild = c(bauen(quellen_attrappen(pm_mit(*genau)))).get(PROJEKTE).json()
    assert len(bild["projekte"]) == PROJEKTE_HOECHSTENS and bild["abgeschnitten"] is False


def test_projekte_angebot_ohne_projekt_in_liste():
    a = bauen(quellen_attrappen(pm_mit(digest_eintrag())))
    angebot_an("anderes-projekt")
    r = c(a).get(PROJEKTE)
    assert [(p["slug"], p["angebote"]) for p in r.json()["projekte"]] == [(SLUG, {})]
    assert "anderes-projekt" not in r.text


def test_projekte_agent_darf_lesen_sales_nicht():
    pm = pm_mit(digest_eintrag())
    a = bauen(quellen_attrappen(pm))
    r = c(a, "sales").get(PROJEKTE)
    assert (r.status_code, r.json()) == (403, {"fehler": "Das ist nicht erlaubt."})
    assert pm.anfragen == []
    assert c(a, "agent").get(PROJEKTE).status_code == 200


# --- Projekt --------------------------------------------------------------------------------------

def test_projekt_bild():
    pm = PmAttrappe(antworten=pm_antworten())
    r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}")
    assert r.status_code == 200
    bild = r.json()
    assert set(bild) == {"slug", "kuerzel", "titel", "kundin_name", "phase", "aktiv", "kontakt_ref", "steckbrief",
                         "felder"}
    assert (bild["slug"], bild["kuerzel"], bild["titel"], bild["kundin_name"], bild["phase"], bild["aktiv"]) == \
        (SLUG, "PRB", "Probe-Webseite", "Probe GmbH", "umsetzung", True)
    assert set(bild["steckbrief"]) == {"projekttyp", "groesse", "stunden", "zeitplan_variante", "zeitraum",
                                       "zusammenfassung", "bereiche", "phasen", "phasen_stunden"}
    assert bild["steckbrief"]["zeitraum"] == {"start": "2026-11-02", "ende": "2026-12-18"}
    assert bild["steckbrief"]["bereiche"] == [{"name": "web", "bestaetigt": True}]
    assert [f["feld_id"] for f in bild["felder"]] == list(PM_FELDER)
    for f in bild["felder"]:
        assert set(f) == {"feld_id", "kurz", "status", "antwort"}
    assert bild["felder"][2] == {"feld_id": "K3", "kurz": "Rechnungsadresse", "status": "beantwortet",
                                 "antwort": "Probeweg 1\n00000 Probestadt"}
    assert "Zitat aus der Mail" not in r.text and "mail-7" not in r.text
    gelesen = [(name, argumente) for name, argumente in pm.aufrufe if name == "feld_lesen"]
    assert gelesen == [("feld_lesen", {"slug": SLUG, "feld_ids": "K1,K2,K3,K4"})]
    assert sorted(name for name, _ in pm.aufrufe) == ["feld_lesen", "projekt_lesen", "steckbrief_lesen"]


def test_projekt_felder_in_der_reihenfolge_von_pm_felder():
    pm = PmAttrappe(antworten={**pm_antworten(), "feld_lesen": {"felder": list(reversed(FELDER))}})
    bild = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}").json()
    assert [f["feld_id"] for f in bild["felder"]] == ["K1", "K2", "K3", "K4"]


@pytest.mark.parametrize("ref,erwartet", [
    (KONTAKT, KONTAKT), ("weg", None), (None, None), ("", None), ("   ", None), (17, None), (["x"], None),
    ({"budget_eur": 1}, None),
])
def test_projekt_kontakt_ref(ref, erwartet):
    kopf = projekt_antwort()
    if ref == "weg":
        del kopf["externe_ref"]
    else:
        kopf["externe_ref"] = ref
    pm = PmAttrappe(antworten={**pm_antworten(), "projekt_lesen": kopf})
    r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}")
    assert r.status_code == 200
    assert "kontakt_ref" in r.json() and r.json()["kontakt_ref"] == erwartet
    assert "externe_ref" not in alle_schluessel(r.json()) and "budget_eur" not in r.text


def test_projekt_ohne_geld():                                               # Review Focus 4
    geld = steckbrief_antwort(
        budget_eur=4321, stunden=21,
        aufteilung=[{"phase": "umsetzung", "stunden": 21, "satz_eur": 87, "betrag_eur": 1827}],
        saetze={"umsetzung": 87}, aufteilung_text="Umsetzung 21 h × 87 € = 1.827 € netto",
        tokens={"Sales": {"summe": 4321}}, token_rahmen={"Sales": 4321}, token_hinweis={"Sales": "87"})
    pm = PmAttrappe(antworten={**pm_antworten(), "steckbrief_lesen": geld})
    r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}")
    assert r.status_code == 200
    assert alle_schluessel(r.json()) & GELD_SCHLUESSEL == set()
    assert "4321" not in r.text and "87" not in r.text and "1827" not in r.text
    sb = r.json()["steckbrief"]
    assert sb["stunden"] == 21
    assert sb["phasen"] == PHASEN
    assert sb["phasen_stunden"] == [{"phase": "umsetzung", "stunden": 21}]


def test_projekt_ohne_geld_auch_verschachtelt():
    """Eine Erlaubnisliste auch eine Ebene tiefer: Geld in einer Phase, einem Bereich oder dem
    Zeitraum kommt nicht durch, und ein Objekt an Stelle eines einfachen Werts ist eine Stoerung."""
    tief = steckbrief_antwort(
        phasen=[{**PHASEN[0], "betrag_eur": 4321}], bereiche=[{"name": "web", "bestaetigt": True, "satz_eur": 87}],
        zeitraum={"start": None, "ende": None, "budget_eur": 4321})
    pm = PmAttrappe(antworten={**pm_antworten(), "steckbrief_lesen": tief})
    r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}")
    assert r.status_code == 200
    assert alle_schluessel(r.json()) & GELD_SCHLUESSEL == set()
    assert "4321" not in r.text and "87" not in r.text
    for kaputt in ({"titel": {"budget_eur": 4321}}, {"aktiv": ["4321"]}):
        pm = PmAttrappe(antworten={**pm_antworten(), "projekt_lesen": projekt_antwort(**kaputt)})
        r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}")
        assert (r.status_code, r.json()) == (503, {"fehler": PM_GESTOERT})


def test_projekt_fragt_keine_geld_felder():                                 # Review Focus 4
    mit_geld = FELDER + [feld("V1", "Stundensatz", "87 € je Stunde"), feld("Z8", "Budgetrahmen", "4321 €")]
    pm = PmAttrappe(antworten={**pm_antworten(), "feld_lesen": {"felder": mit_geld}})
    r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}")
    assert r.status_code == 200
    assert [f["feld_id"] for f in r.json()["felder"]] == ["K1", "K2", "K3", "K4"]
    assert "4321" not in r.text and "87" not in r.text and "Stundensatz" not in r.text
    for name, argumente in pm.aufrufe:
        if "feld_ids" in argumente:
            assert set(argumente["feld_ids"].split(",")) <= set(PM_FELDER)


def test_projekt_unbekannt_404():
    pm = PmAttrappe(antworten={"projekt_lesen": {"fehler": f"Projekt '{SLUG}' nicht gefunden."},
                               "steckbrief_lesen": {"fehler": f"Projekt '{SLUG}' nicht gefunden."},
                               "feld_lesen": {"fehler": f"Projekt '{SLUG}' nicht gefunden."}})
    r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}")
    assert (r.status_code, r.json()) == (404, {"fehler": PROJEKT_FEHLT})


@pytest.mark.parametrize("slug", ["Gross_X", "-vorne", "a" * 81, "mit%20leer", "%C3%A4rger"])
def test_slug_ungueltig_404_ohne_pm(slug):
    pm = PmAttrappe(antworten=pm_antworten())
    r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{slug}")
    assert (r.status_code, r.json()) == (404, {"fehler": PROJEKT_FEHLT})
    assert pm.anfragen == [] and pm.aufrufe == []


def test_pm_aus_503():
    for quellen in (None, Quellen(pm=None, sales=sales_attrappe())):
        a = bauen(quellen)
        r = c(a).get(f"/v1/quellen/projekte/{SLUG}")
        assert (r.status_code, r.json()) == (503, {"fehler": PM_AUS})
        assert r.headers["x-content-type-options"] == "nosniff"


def test_pm_gestoert_rest_laeuft(caplog):                                   # Review Focus 2
    caplog.set_level(logging.DEBUG)
    pm = PmAttrappe(antworten=pm_antworten(), ausfall=True)
    a = bauen(quellen_attrappen(pm))
    r = c(a).get(f"/v1/quellen/projekte/{SLUG}")
    assert (r.status_code, r.json()) == (503, {"fehler": PM_GESTOERT})
    assert c(a).get("/v1/angebote").status_code == 200
    assert c(a).get(f"/v1/quellen/kontakte/{KONTAKT}").status_code == 200
    assert c(a).get(f"/v1/quellen/kontakte/{KONTAKT}/mails").status_code == 200
    assert "example.invalid" not in caplog.text and TOKEN not in caplog.text
    assert not [s for s in caplog.records if s.exc_info]
    zeilen = [s.getMessage() for s in caplog.records if s.name == "abrechnung"]
    assert zeilen == ["Quelle pm nicht da: PmNichtErreichbar"]


@pytest.mark.parametrize("werkzeug", ["projekt_lesen", "steckbrief_lesen", "feld_lesen"])
def test_pm_fremder_fehler_wird_gestoert(werkzeug, caplog):
    caplog.set_level(logging.DEBUG)
    fremd = "Dieses Werkzeug darf die Abrechnung nicht aufrufen."
    pm = PmAttrappe(antworten={**pm_antworten(), werkzeug: {"fehler": fremd}})
    r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}")
    assert (r.status_code, r.json()) == (503, {"fehler": PM_GESTOERT})
    assert fremd not in r.text and fremd not in caplog.text


def test_pm_nicht_gefunden_fuer_ein_anderes_projekt_ist_gestoert():
    """Nur genau der Satz zum gefragten Slug heisst 404; derselbe Satz zu einem anderen Slug ist eine Stoerung."""
    pm = PmAttrappe(antworten={**pm_antworten(), "projekt_lesen": {"fehler": "Projekt 'anderes' nicht gefunden."}})
    r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}")
    assert (r.status_code, r.json()) == (503, {"fehler": PM_GESTOERT})


@pytest.mark.parametrize("ersatz", [{"steckbrief_lesen": {"phasen": "keine Liste"}},
                                    {"feld_lesen": {"felder": "keine Liste"}},
                                    {"feld_lesen": {"felder": [None]}},
                                    {"steckbrief_lesen": {**steckbrief_antwort(),
                                                          "aufteilung": [{"phase": {"satz_eur": 87}, "stunden": 1}]}},
                                    {"projekt_lesen": ["keine", "Antwort"]}])
def test_pm_antwort_ohne_vertrag_ist_gestoert(ersatz):
    pm = PmAttrappe(antworten={**pm_antworten(), **ersatz})
    r = c(bauen(quellen_attrappen(pm))).get(f"/v1/quellen/projekte/{SLUG}")
    assert (r.status_code, r.json()) == (503, {"fehler": PM_GESTOERT})


# --- Kontakt --------------------------------------------------------------------------------------

def test_kontakt_bild_mit_deutscher_stufe():
    sales = sales_attrappe("won")
    r = c(bauen(quellen_attrappen(sales=sales)), "agent").get(f"/v1/quellen/kontakte/{KONTAKT}")
    assert r.status_code == 200
    assert r.json() == {"kontakt_ref": KONTAKT, "name": "Erika Probe", "firma": "Probe GmbH",
                        "mail": "erika@probe.example.invalid", "bereiche": ["web", "marketing"], "stufe": "gewonnen"}
    assert sales.aufrufe == [("kontakt", uuid.UUID(KONTAKT))]
    for englisch, deutsch in STUFEN.items():
        r = c(bauen(quellen_attrappen(sales=sales_attrappe(englisch)))).get(f"/v1/quellen/kontakte/{KONTAKT}")
        assert r.json()["stufe"] == deutsch
    r = c(bauen(quellen_attrappen(sales=sales_attrappe("irgendwas")))).get(f"/v1/quellen/kontakte/{KONTAKT}")
    assert r.json()["stufe"] == "irgendwas"


@pytest.mark.parametrize("ref", ["kontakt-9", "lead-1", KONTAKT + "0", KONTAKT.replace("-", ""),
                                 "urn:uuid:" + KONTAKT, "{" + KONTAKT + "}"])
def test_kontakt_ref_kein_uuid_404_ohne_sales(ref):                         # Review Focus 5
    sales = sales_attrappe()
    a = bauen(quellen_attrappen(sales=sales))
    for weg in (f"/v1/quellen/kontakte/{ref}", f"/v1/quellen/kontakte/{ref}/mails"):
        r = c(a).get(weg)
        assert (r.status_code, r.json()) == (404, {"fehler": KONTAKT_FEHLT}), weg
    assert sales.aufrufe == []


def test_kontakt_unbekannt_404():
    sales = SalesAttrappe()
    a = bauen(quellen_attrappen(sales=sales))
    for weg in (f"/v1/quellen/kontakte/{KONTAKT}", f"/v1/quellen/kontakte/{KONTAKT}/mails"):
        r = c(a).get(weg)
        assert (r.status_code, r.json()) == (404, {"fehler": KONTAKT_FEHLT}), weg


def test_sales_aus_503():
    for quellen in (None, Quellen(pm=None, sales=None), quellen_attrappen(sales=SalesAttrappe(fehler=SALES_AUS))):
        a = bauen(quellen)
        for weg in WEGE[1:]:
            r = c(a).get(weg)
            assert (r.status_code, r.json()) == (503, {"fehler": SALES_AUS}), weg


def test_sales_gestoert_503(caplog):
    caplog.set_level(logging.DEBUG)
    a = bauen(quellen_attrappen(sales=SalesAttrappe(fehler=SALES_GESTOERT)))
    for weg in WEGE[1:]:
        r = c(a).get(weg)
        assert (r.status_code, r.json()) == (503, {"fehler": SALES_GESTOERT}), weg
    assert c(a).get(WEGE[0]).status_code == 200 and c(a).get("/v1/angebote").status_code == 200
    zeilen = [s.getMessage() for s in caplog.records if s.name == "abrechnung"]
    assert zeilen == ["Quelle sales nicht da: QuelleNichtDa"] * 2
    assert not [s for s in caplog.records if s.exc_info]


# --- Mails ----------------------------------------------------------------------------------------

def test_mails_bild():
    sales = sales_attrappe()
    r = c(bauen(quellen_attrappen(sales=sales))).get(f"/v1/quellen/kontakte/{KONTAKT}/mails")
    assert r.status_code == 200
    bild = r.json()
    assert bild == {"kontakt_ref": KONTAKT, "tage": 90, "mails": [
        {"betreff": "Angebot Webseite", "datum": "2026-12-01T08:30:00+00:00", "anfang": "Hallo, wir haben"},
        {"betreff": "Rückfrage", "datum": "2026-11-28T08:30:00+00:00", "anfang": None}]}
    assert ("mails", uuid.UUID(KONTAKT), 90) in sales.aufrufe
    for m in bild["mails"]:
        assert datetime.fromisoformat(m["datum"]).tzinfo is not None


def test_mails_ohne_mails_ist_eine_leere_liste():
    sales = SalesAttrappe(kontakte={KONTAKT: kontakt_zeile()})
    r = c(bauen(quellen_attrappen(sales=sales))).get(f"/v1/quellen/kontakte/{KONTAKT}/mails")
    assert (r.status_code, r.json()) == (200, {"kontakt_ref": KONTAKT, "tage": 90, "mails": []})


def test_mails_kennen_keinen_tage_parameter():
    sales = sales_attrappe()
    r = c(bauen(quellen_attrappen(sales=sales))).get(f"/v1/quellen/kontakte/{KONTAKT}/mails?tage=365")
    assert r.json()["tage"] == 90
    assert [a for a in sales.aufrufe if a[0] == "mails"] == [("mails", uuid.UUID(KONTAKT), 90)]


# --- nur lesen ------------------------------------------------------------------------------------

def test_quellen_schreiben_nichts():
    a = bauen(quellen_attrappen())
    vorher = speicher.verlauf(ORG, 500)
    for art in ("mensch", "agent"):
        for weg in ALLE_WEGE:
            assert c(a, art).get(weg).status_code == 200
    assert speicher.verlauf(ORG, 500) == vorher


@pytest.mark.parametrize("methode", ["POST", "PUT", "DELETE"])
def test_quellen_wege_nur_mit_get(methode):
    a = bauen(quellen_attrappen())
    for weg in ALLE_WEGE:
        assert c(a).request(methode, weg, json={}).status_code == 405


def test_antwort_ist_json_mit_umlauten():
    r = c(bauen(quellen_attrappen())).get(f"/v1/quellen/kontakte/{KONTAKT}/mails")
    assert r.headers["content-type"].startswith("application/json")
    assert json.loads(r.content)["mails"][1]["betreff"] == "Rückfrage"
