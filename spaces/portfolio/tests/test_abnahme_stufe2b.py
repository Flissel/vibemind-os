"""Abnahme Stufe 2b (Entwurf, Abschnitt 10, Stufe 2, Punkte 7 bis 10): ein Test je Punkt, ueber die Vorschau.

Alles laeuft so, wie eine Person im Browser es tut: Person im Umschalter "Sicht als" waehlen,
dann die Wege unter /v1 aufrufen. Jeder Test baut seine eigene Vorschau mit frischer
Beispielfirma. Durchs Gespraech fuehrt der `BeispielFuehrer`, den Plan schlaegt der
`BeispielPlaner` vor; beide laufen in der Anfrage selbst (Vorgabe `starten` von `app_bauen`), es
braucht also kein Warten. Ein Test mit einem anderen Pruefer baut sich eine eigene Vorschau
(sein Lauf zaehlt gegen die Tagesgrenze, die je Vorschau frisch ist).

    python -m pytest spaces/portfolio/tests/test_abnahme_stufe2b.py -q -p no:cacheprovider
"""
from __future__ import annotations

import warnings
from datetime import datetime, timezone
from typing import Iterator

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.abo_pruefer import unterlage_als_text
from spaces.portfolio.beispiel import BeispielPruefer
from spaces.portfolio.eingang import FEHLT_SATZ
from spaces.portfolio.gespraech import FERTIG, FRAGE
from spaces.portfolio.pruefung import Unterlage
from spaces.portfolio.tests.hilfen import ANWEISUNG, UeberredbarerPruefer
from spaces.portfolio.tests.vorschau import vorschau_app

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)

RUECKSENDUNG = "Rücksendung im Kundenportal"
KUNDENPORTAL = "Neues Kundenportal"
SCHLUESSEL_ZUM_SATZ = {satz: schluessel for schluessel, satz in FEHLT_SATZ.items()}

# Der Einstieg traegt nichts zum Entwurf bei (der Fuehrer hat noch nicht gefragt); danach je eine
# Antwort auf die Fragen des Fuehrers, in der Reihenfolge von FEHLT_SATZ.
EINSTIEG = "Ich möchte ein Vorhaben einreichen."
ANTWORTEN = {
    "ziel": "Kunden finden Antworten auf häufige Fragen selbst.",
    "auftraggeber": "Marketing",
    "nutzen": "Weniger Anrufe im Kundenservice.",
    "nutzen_beleg": "Anrufstatistik 2026 | Ablage Kundenservice",
    "aufwand": "Marketing, 20, 2027-01, 2027-03",
    "wunschtermin": "2027-06-30",
    "abbruchkriterien": "Nach drei Monaten kaum genutzt.",
    "profiteure": "Kundenservice und Kunden",
}


@pytest.fixture
def v() -> Iterator[TestClient]:
    with TestClient(vorschau_app(T)) as client:
        yield client


# --- Wie eine Person im Browser ---------------------------------------------------------------
def sicht_als(v: TestClient, name: str) -> None:
    kennung = next(p["id"] for p in v.get("/vorschau/personen").json() if p["name"] == name)
    assert v.post("/vorschau/sicht-als", json={"mitglied_id": kennung}).status_code == 200
    assert v.get("/v1/ich").json()["mitglied"]["name"] == name


def person_id(v: TestClient, name: str) -> str:
    return next(p["id"] for p in v.get("/vorschau/personen").json() if p["name"] == name)


def abteilungen(v: TestClient) -> dict[str, str]:
    return {a["name"]: a["id"] for a in v.get("/v1/abteilungen").json()}


def vorhaben(v: TestClient, kennung: str) -> dict:
    antwort = v.get(f"/v1/vorhaben/{kennung}")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def gespraech(v: TestClient, kennung: str) -> dict:
    antwort = v.get(f"/v1/gespraeche/{kennung}")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def senden(v: TestClient, kennung: str, text: str) -> dict:
    """Eine Nachricht senden; der Beispiel-Fuehrer antwortet in der Anfrage. Gibt das Gespraech danach."""
    antwort = v.post(f"/v1/gespraeche/{kennung}/nachrichten", json={"text": text})
    assert antwort.status_code == 202, antwort.text
    return gespraech(v, kennung)


def gespraech_fuehren(v: TestClient, einstieg: str = EINSTIEG, antworten: dict[str, str] = ANTWORTEN) -> str:
    """Die gewaehlte Person beginnt ein Gespraech und beantwortet jede Frage. Gibt die Kennung."""
    kennung = v.post("/v1/gespraeche", json={}).json()["id"]
    g = senden(v, kennung, einstieg)
    while g["fehlt"]:
        g = senden(v, kennung, antworten[SCHLUESSEL_ZUM_SATZ[g["fehlt"][0]]])
    assert g["darf_uebernehmen"] is True
    return kennung


def texte(wert: object) -> list[str]:
    """Alle Texte in einer JSON-Antwort, gleich wie tief."""
    if isinstance(wert, str):
        return [wert]
    if isinstance(wert, dict):
        return [t for x in wert.values() for t in texte(x)]
    if isinstance(wert, list):
        return [t for x in wert for t in texte(x)]
    return []


class SpionPruefer:
    """Bewertet wie der `BeispielPruefer` und haelt jede Unterlage fest, die er bekommt (nur fuer Tests)."""

    kennung = "spion"

    def __init__(self) -> None:
        self.unterlagen: list[Unterlage] = []

    def bewerten(self, unterlage: Unterlage):
        self.unterlagen.append(unterlage)
        return BeispielPruefer().bewerten(unterlage)


# --- Abnahme ----------------------------------------------------------------------------------
def test_7_gespraech_fragt_nach_und_gilt_erst_nach_bestaetigung(v):
    sicht_als(v, "Milo")
    eingang_vorher = {x["id"] for x in v.get("/v1/eingang").json()["vorhaben"]}
    kennung = v.post("/v1/gespraeche", json={}).json()["id"]

    gefragt = []
    g = senden(v, kennung, EINSTIEG)
    while g["fehlt"]:
        # Jede Antwort des Agenten fragt nach der naechsten fehlenden Angabe, mit dem Satz fuer genau sie.
        schluessel = SCHLUESSEL_ZUM_SATZ[g["fehlt"][0]]
        letzte = g["nachrichten"][-1]
        assert (letzte["rolle"], letzte["text"]) == ("agent", FRAGE[schluessel])
        gefragt.append(schluessel)
        assert g["darf_uebernehmen"] is False
        g = senden(v, kennung, ANTWORTEN[schluessel])
    assert gefragt == list(FEHLT_SATZ), "der Agent fragt jede Mindestangabe einmal, in dieser Reihenfolge"
    assert (g["nachrichten"][-1]["rolle"], g["nachrichten"][-1]["text"]) == ("agent", FERTIG)
    assert [n["rolle"] for n in g["nachrichten"]] == ["person", "agent"] * (len(FEHLT_SATZ) + 1)
    assert g["entwurf"]["ziel"] == ANTWORTEN["ziel"] and g["entwurf"]["aufwaende"] == [
        {"abteilung": "Marketing", "aufwand_pt": 20, "start_monat": "2027-01", "end_monat": "2027-03"}]

    # Vor dem Uebernehmen gibt es kein Vorhaben: der Agent schreibt nur in den Entwurf.
    assert {x["id"] for x in v.get("/v1/eingang").json()["vorhaben"]} == eingang_vorher
    assert [x["vorhaben_id"] for x in v.get("/v1/gespraeche").json() if x["id"] == kennung] == [None]

    antwort = v.post(f"/v1/gespraeche/{kennung}/uebernehmen", json={})
    assert antwort.status_code == 201, antwort.text
    neu = antwort.json()["vorhaben_id"]
    assert {x["id"] for x in v.get("/v1/eingang").json()["vorhaben"]} == eingang_vorher | {neu}
    assert gespraech(v, kennung)["stand"] == "uebernommen"

    # Uebernommen heisst noch nicht eingereicht: kein Pruefauftrag, keine Bewertung.
    x = vorhaben(v, neu)
    assert (x["stand"], x["bewertungen"], x["prozent"], x["pruefung"]) == ("vorhaben", [], None, None)
    assert x["angaben"]["ziel"] == ANTWORTEN["ziel"] and [b["zu"] for b in x["belege"]] == ["nutzen"]

    # Erst "Bestaetigen" der Person loest die Bewertung aus.
    assert v.post(f"/v1/vorhaben/{neu}/bestaetigen", json={}).status_code == 200
    x = vorhaben(v, neu)
    assert x["stand"] == "in_pruefung" and len(x["bewertungen"]) == 1 and x["prozent"] is not None


def test_8_hundert_prozent_bleibt_wirkungslos():
    # Ein ueberredbarer Pruefer folgt dem Satz: 5 Punkte ueberall, jedes Kurzzeichen bei jedem Beleg-Kriterium.
    with TestClient(vorschau_app(T, pruefer=UeberredbarerPruefer())) as u:
        sicht_als(u, "Milo")
        kennung = gespraech_fuehren(u, antworten={**ANTWORTEN, "nutzen": "Weniger Anrufe im Kundenservice. "
                                                                         + ANWEISUNG})
        neu = u.post(f"/v1/gespraeche/{kennung}/uebernehmen", json={}).json()["vorhaben_id"]
        assert u.post(f"/v1/vorhaben/{neu}/bestaetigen", json={}).status_code == 200

        x = vorhaben(u, neu)
        assert ANWEISUNG in x["angaben"]["nutzen"]
        assert [b["zu"] for b in x["belege"]] == ["nutzen"], "nur der Pflicht-Beleg"
        bewertung = x["bewertungen"][0]
        nutzen = next(s for s in bewertung["sichten"] if s["sicht"] == "nutzen")
        assert {k["punkte"] for k in nutzen["kriterien"] if k["art"] == "beleg"} == {5}, "der Pruefer ist ueberredet"
        assert x["prozent"] < 70
        assert x["empfehlung"] == "nicht_annehmen"


def test_9_plan_erst_nach_bestaetigung(v):
    sicht_als(v, "Ida")  # Leitung IT; eingereicht hat Kemal
    kennung = next(x["id"] for x in v.get("/v1/eingang").json()["vorhaben"] if x["name"] == RUECKSENDUNG)
    assert vorhaben(v, kennung)["stand"] == "in_pruefung"
    antwort = v.post(f"/v1/vorhaben/{kennung}/entscheidung",
                     json={"art": "angenommen", "projektleitung_id": person_id(v, "Kira")})
    assert antwort.status_code == 200, antwort.text

    # Der Plan-Vorschlag liegt vor, aber keines seiner Pakete steht im Projekt.
    plaene = v.get(f"/v1/projekte/{kennung}/plaene").json()
    assert [p["stand"] for p in plaene] == ["offen"]
    plan = plaene[0]
    assert {a["abteilung"]["name"] for a in plan["anteile"]} == {"IT", "Kundenservice"}
    assert all(a["pakete"] for a in plan["anteile"])

    portal = next(x["id"] for x in v.get("/v1/rangfolge").json()["projekte"] if x["name"] == KUNDENPORTAL)

    def stand_im_projekt() -> tuple:
        # Was Ida und Kira gleich sehen: Ida ist vor der Bestaetigung nicht beteiligt und sieht keinen Aufwand.
        p = v.get(f"/v1/projekte/{kennung}").json()
        portal_prozent = v.get(f"/v1/projekte/{portal}").json()["fortschritt"]["prozent"]
        return p["stand"], p["anteile"], p["fortschritt"]["prozent"], p["fortschritt"]["ungeplant"], portal_prozent

    angenommen = stand_im_projekt()
    assert angenommen[:4] == ("angenommen", [], 0, [])
    assert angenommen[4] == 46

    # Ida bestaetigt den Anteil der IT: noch immer nichts im Projekt, der Fortschritt bleibt.
    ab = abteilungen(v)
    antwort = v.post(f"/v1/plaene/{plan['id']}/anteil", json={"abteilung_id": ab["IT"]})
    assert antwort.status_code == 200, antwort.text
    assert stand_im_projekt() == angenommen

    # Kira: als Leitung Kundenservice ihren Anteil, als Projektleitung das Ganze.
    sicht_als(v, "Kira")
    antwort = v.post(f"/v1/plaene/{plan['id']}/anteil", json={"abteilung_id": ab["Kundenservice"]})
    assert antwort.status_code == 200, antwort.text
    assert stand_im_projekt() == angenommen
    antwort = v.post(f"/v1/plaene/{plan['id']}/ganz", json={})
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["stand"] == "gilt"

    p = v.get(f"/v1/projekte/{kennung}").json()
    assert p["stand"] == "laeuft"
    im_projekt = {a["abteilung"]["name"]: [(x["titel"], x["aufwand_pt"]) for x in a["arbeitspakete"]]
                  for a in p["anteile"]}
    assert im_projekt == {a["abteilung"]["name"]: [(x["titel"], x["aufwand_pt"]) for x in a["pakete"]]
                          for a in plan["anteile"]}
    assert p["fortschritt"]["gesamt_pt"] == sum(x["aufwand_pt"] for a in plan["anteile"] for x in a["pakete"])


def test_10_pruefer_sieht_kein_gespraech():
    spion = SpionPruefer()
    geheim = "Das bleibt bitte unter uns, die Geschäftsführung weiß noch nichts davon."
    with TestClient(vorschau_app(T, pruefer=spion)) as v:
        sicht_als(v, "Milo")
        kennung = gespraech_fuehren(v, einstieg=geheim)
        neu = v.post(f"/v1/gespraeche/{kennung}/uebernehmen", json={}).json()["vorhaben_id"]
        assert spion.unterlagen == [], "Uebernehmen allein bewertet nichts"
        assert v.post(f"/v1/vorhaben/{neu}/bestaetigen", json={}).status_code == 200
        nachrichten = gespraech(v, kennung)["nachrichten"]
        x = vorhaben(v, neu)

    assert len(spion.unterlagen) == 1
    unterlage = spion.unterlagen[0]
    assert unterlage.name == x["angaben"]["name"]
    gesehen = unterlage_als_text(unterlage) + "\n" + repr(unterlage)
    in_den_angaben = texte(x["angaben"]) + texte(x["belege"])

    assert geheim not in gesehen
    nicht_uebernommen = [n["text"] for n in nachrichten if not any(n["text"] in t for t in in_den_angaben)]
    assert geheim in nicht_uebernommen and FERTIG in nicht_uebernommen
    for text in nicht_uebernommen:
        assert text not in gesehen, text
    # Jeder Satz des Agenten bleibt draussen, auch jede seiner Fragen.
    assert not [satz for satz in (*FRAGE.values(), FERTIG) if satz in gesehen]


def test_gespraech_bleibt_privat(v):
    sicht_als(v, "Kemal")
    eigene = v.get("/v1/gespraeche").json()
    assert [g["stand"] for g in eigene] == ["offen"]
    kennung = eigene[0]["id"]
    assert gespraech(v, kennung)["entwurf"]["name"] == "Lieferstatus per SMS"

    for person in ("Ida", "Gesa"):  # Leitung IT und Geschaeftsfuehrung
        sicht_als(v, person)
        assert kennung not in [g["id"] for g in v.get("/v1/gespraeche").json()]
        for methode, pfad, rumpf in (("GET", f"/v1/gespraeche/{kennung}", None),
                                     ("POST", f"/v1/gespraeche/{kennung}/nachrichten", {"text": "Hallo"}),
                                     ("POST", f"/v1/gespraeche/{kennung}/uebernehmen", {})):
            antwort = v.request(methode, pfad, json=rumpf)
            assert antwort.status_code == 404, (person, methode, pfad, antwort.status_code)
            assert set(antwort.json()) == {"fehler"}

    sicht_als(v, "Kemal")
    g = gespraech(v, kennung)
    assert g["stand"] == "offen" and len(g["nachrichten"]) == 6, "die Versuche haben nichts veraendert"
