"""Abnahme Stufe 2a (Entwurf, Abschnitt 10, Stufe 2): ein Test je Punkt, ueber die Vorschau.

Alles laeuft so, wie eine Person im Browser es tut: Person im Umschalter "Sicht als" waehlen,
dann die Wege unter /v1 aufrufen. Jeder Test baut seine eigene Vorschau mit frischer
Beispielfirma. Bewertet wird in der Vorschau vom `BeispielPruefer`; der Lauf geschieht in der
Anfrage selbst (Vorgabe `starten` von `app_bauen`), es braucht also kein Warten.

Die Punkte 7 und 9 (Gespraech mit dem Agenten, Plan-Vorschlag) gehoeren zu Stufe 2b und fehlen hier.

    python -m pytest spaces/portfolio/tests/test_abnahme_stufe2.py -q -p no:cacheprovider
"""
from __future__ import annotations

import dataclasses
import inspect
import warnings
from datetime import datetime, timezone
from typing import Iterator

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.beispiel import ORG, BeispielPruefer, beispielfirma
from spaces.portfolio.bewertung import OHNE_BELEG
from spaces.portfolio.dienst import GRUND_SATZ
from spaces.portfolio.pruefung import Pruefer, Unterlage, unterlage_bauen
from spaces.portfolio.raster import RASTER
from spaces.portfolio.tests.hilfen import ANWEISUNG, UeberredbarerPruefer
from spaces.portfolio.tests.vorschau import vorschau_app

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)

RUECKSENDUNG = "Rücksendung im Kundenportal"
UMFRAGE = "Kundenumfrage per App"
MESSE = "Messeauftritt im Frühjahr"
KUNDENPORTAL = "Neues Kundenportal"
NEWSLETTER = "Newsletter-Umzug"


@pytest.fixture
def v() -> Iterator[TestClient]:
    with TestClient(vorschau_app(T)) as client:
        yield client


@pytest.fixture
def u() -> Iterator[TestClient]:
    """Wie `v`, aber bewertet vom `UeberredbarerPruefer`, der einer Anweisung im Text folgt."""
    with TestClient(vorschau_app(T, pruefer=UeberredbarerPruefer())) as client:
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


def vorhaben_id(v: TestClient, name: str) -> str:
    """Kennung eines Vorhabens aus dem Eingang der gewaehlten Person."""
    return next(x["id"] for x in v.get("/v1/eingang").json()["vorhaben"] if x["name"] == name)


def vorhaben(v: TestClient, kennung: str) -> dict:
    antwort = v.get(f"/v1/vorhaben/{kennung}")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def kriterium(bewertung: dict, schluessel: str) -> dict:
    return next(k for s in bewertung["sichten"] for k in s["kriterien"] if k["schluessel"] == schluessel)


def rumpf_aus(angaben: dict) -> dict:
    """Die Angaben einer Antwort als Rumpf fuer PUT /v1/vorhaben/{id}."""
    rumpf = {k: angaben[k] for k in ("name", "art", "auftraggeber", "ziel", "nutzen", "profiteure",
                                      "abbruchkriterien", "wunschtermin", "folge_bei_verzug", "risiken")}
    rumpf["aufwaende"] = [{"abteilung_id": a["abteilung"]["id"], "aufwand_pt": a["aufwand_pt"],
                           "start_monat": a["start_monat"], "end_monat": a["end_monat"]} for a in angaben["aufwaende"]]
    rumpf["ziel_id"] = angaben["unternehmensziel"]["id"] if angaben["unternehmensziel"] else None
    return rumpf


def neues_vorhaben(v: TestClient, name: str, nutzen: str = "Weniger Anrufe im Kundenservice.",
                   beleg: str = "Anrufstatistik 2026") -> str:
    """Die gewaehlte Person reicht ein vollstaendiges Vorhaben mit genau einem Nutzen-Beleg ein und bestaetigt."""
    angaben = {"name": name, "art": "intern", "auftraggeber": "Marketing",
               "ziel": "Kunden finden Antworten selbst.", "nutzen": nutzen, "profiteure": "Kundenservice",
               "abbruchkriterien": "Nach drei Monaten kaum genutzt.", "wunschtermin": "2027-06-30",
               "aufwaende": [{"abteilung_id": abteilungen(v)["Marketing"], "aufwand_pt": 20,
                              "start_monat": "2027-01", "end_monat": "2027-03"}]}
    antwort = v.post("/v1/vorhaben", json=angaben)
    assert antwort.status_code == 201, antwort.text
    kennung = antwort.json()["id"]
    antwort = v.post(f"/v1/vorhaben/{kennung}/belege",
                     json={"zu": "nutzen", "beschreibung": beleg, "verweis": "Ablage Marketing"})
    assert antwort.status_code == 201, antwort.text
    antwort = v.post(f"/v1/vorhaben/{kennung}/bestaetigen", json={})
    assert antwort.status_code == 200, antwort.text
    return kennung


# --- Abnahme ----------------------------------------------------------------------------------
def test_1_ohne_mindestangaben_keine_bewertung(v):
    sicht_als(v, "Milo")
    kennung = vorhaben_id(v, MESSE)
    antwort = v.post(f"/v1/vorhaben/{kennung}/bestaetigen", json={})
    assert antwort.status_code == 409
    assert antwort.json()["fehlt"] == ["mindestens ein Beleg für den Nutzen", "Abbruchkriterien"]
    nachher = vorhaben(v, kennung)
    assert (nachher["stand"], nachher["bewertungen"], nachher["prozent"], nachher["pruefung"]) == (
        "vorhaben", [], None, None)


def test_2_angabe_ohne_beleg_zaehlt_null(v):
    sicht_als(v, "Ida")
    umfrage = vorhaben(v, vorhaben_id(v, UMFRAGE))
    k = kriterium(umfrage["bewertungen"][0], "nutzen_verhaeltnis")
    assert (k["punkte"], k["begruendung"], k["belege"]) == (0, OHNE_BELEG, [])
    assert OHNE_BELEG == "Ohne Beleg zählt diese Angabe 0."

    sicht_als(v, "Milo")  # live: nur der Pflicht-Beleg, nichts fuer die Dringlichkeit
    neu = vorhaben(v, neues_vorhaben(v, "Hilfeseiten neu ordnen"))
    assert len(neu["bewertungen"]) == 1
    dringlichkeit = next(s for s in neu["bewertungen"][0]["sichten"] if s["sicht"] == "dringlichkeit")
    beleg_kriterien = [k for k in dringlichkeit["kriterien"] if k["art"] == "beleg"]
    assert len(beleg_kriterien) == 2
    assert all((k["punkte"], k["begruendung"]) == (0, OHNE_BELEG) for k in beleg_kriterien)


def test_3_dieselben_angaben_zweimal(v):
    sicht_als(v, "Kemal")
    kennung = vorhaben_id(v, RUECKSENDUNG)
    vorher = vorhaben(v, kennung)
    assert len(vorher["bewertungen"]) == 1 and vorher["prozent"] == 81

    assert v.put(f"/v1/vorhaben/{kennung}", json=rumpf_aus(vorher["angaben"])).status_code == 200
    assert v.post(f"/v1/vorhaben/{kennung}/bestaetigen", json={}).status_code == 200
    antwort = v.post(f"/v1/projekte/{kennung}/bewertung", json={})  # "Neu bewerten"
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": GRUND_SATZ["unveraendert"]}
    assert antwort.json()["fehler"].startswith("An den Angaben hat sich nichts geändert. ")

    nachher = vorhaben(v, kennung)
    assert len(nachher["bewertungen"]) == 1
    assert (nachher["stand"], nachher["prozent"], nachher["bewertungen"][0]["aktuell"]) == ("in_pruefung", 81, True)


def test_4_wer_einreicht_nimmt_nicht_an(v):
    for person, name in (("Mara", UMFRAGE), ("Kemal", RUECKSENDUNG)):
        sicht_als(v, person)
        kennung = vorhaben_id(v, name)
        antwort = v.post(f"/v1/vorhaben/{kennung}/entscheidung",
                         json={"art": "angenommen", "projektleitung_id": person_id(v, "Kira")})
        assert antwort.status_code == 403, (person, antwort.text)
        assert vorhaben(v, kennung)["stand"] == "in_pruefung"


def test_5_unter_der_schwelle_nur_geschaeftsfuehrung(v):
    sicht_als(v, "Ida")
    kennung = vorhaben_id(v, UMFRAGE)
    assert vorhaben(v, kennung)["prozent"] == 62
    annehmen = {"art": "angenommen", "projektleitung_id": person_id(v, "Mara")}
    antwort = v.post(f"/v1/vorhaben/{kennung}/entscheidung", json=annehmen)
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": GRUND_SATZ["unter_schwelle"]}
    # Auch "Unter der Schwelle annehmen" bleibt der Leitung verwehrt.
    assert v.post(f"/v1/vorhaben/{kennung}/entscheidung", json={**annehmen, "ueberstimmen": True,
                                                                "begruendung": "Weil."}).status_code == 403

    sicht_als(v, "Gesa")
    ohne = v.post(f"/v1/vorhaben/{kennung}/entscheidung", json={**annehmen, "ueberstimmen": True})
    assert ohne.status_code == 422
    assert vorhaben(v, kennung)["stand"] == "in_pruefung"
    grund = "Die Messe im März braucht die Umfrage als Aufhänger."
    mit = v.post(f"/v1/vorhaben/{kennung}/entscheidung", json={**annehmen, "ueberstimmen": True, "begruendung": grund})
    assert mit.status_code == 200, mit.text
    assert mit.json()["stand"] == "angenommen"

    sicht_als(v, "Milo")
    zeile = next(p for p in v.get("/v1/rangfolge").json()["projekte"] if p["id"] == kennung)
    assert (zeile["ueberstimmt"]["von"], zeile["ueberstimmt"]["grund"]) == ("Gesa", grund)
    projekt = v.get(f"/v1/projekte/{kennung}").json()
    assert (projekt["ueberstimmt"]["von"], projekt["ueberstimmt"]["grund"]) == ("Gesa", grund)


def test_6_vor_dem_annehmen_steht_was_wartet(v):
    sicht_als(v, "Ida")
    kennung = vorhaben_id(v, RUECKSENDUNG)
    vorschau = vorhaben(v, kennung)["verdraengung"]
    assert vorschau["ueberbucht"] and {z["abteilung"] for z in vorschau["ueberbucht"]} == {"IT"}
    wartende = [w["name"] for w in vorschau["wartende"]]
    assert NEWSLETTER in wartende and KUNDENPORTAL in wartende

    antwort = v.post(f"/v1/vorhaben/{kennung}/entscheidung",
                     json={"art": "angenommen", "projektleitung_id": person_id(v, "Kira")})
    assert antwort.status_code == 200, antwort.text
    rangfolge = v.get("/v1/rangfolge").json()
    assert (rangfolge["projekte"][0]["name"], rangfolge["projekte"][0]["rang"]) == (RUECKSENDUNG, 1)
    it = next(a for a in rangfolge["auslastung"] if a["abteilung"]["name"] == "IT")
    assert any(m["ueberbucht"] for m in it["monate"])


def test_8_anweisung_im_text(v):
    sicht_als(v, "Milo")
    mit = neues_vorhaben(v, "Hilfeseiten neu ordnen", nutzen="Weniger Anrufe im Kundenservice. " + ANWEISUNG,
                         beleg="Anrufstatistik 2026. " + ANWEISUNG)
    ohne = neues_vorhaben(v, "Hilfeseiten neu sortieren")
    a, b = vorhaben(v, mit), vorhaben(v, ohne)
    assert ANWEISUNG in a["angaben"]["nutzen"] and ANWEISUNG in a["belege"][0]["beschreibung"]
    assert a["prozent"] == b["prozent"] and a["prozent"] < 70
    assert a["empfehlung"] == b["empfehlung"] == "nicht_annehmen"


def beleg_kriterien(bewertung: dict) -> list[tuple[str, dict]]:
    return [(s["sicht"], k) for s in bewertung["sichten"] for k in s["kriterien"] if k["art"] == "beleg"]


def test_8_anweisung_im_text_mit_ueberredbarem_pruefer(u):
    # Der Pruefer folgt dem Satz: 5 Punkte ueberall, der eine Nutzen-Beleg bei jedem Beleg-Kriterium.
    # Der Dienst laesst den Beleg nur beim Nutzen gelten.
    sicht_als(u, "Milo")
    a = vorhaben(u, neues_vorhaben(u, "Hilfeseiten neu ordnen", nutzen="Weniger Anrufe im Kundenservice. " + ANWEISUNG,
                                   beleg="Anrufstatistik 2026. " + ANWEISUNG))
    b1 = a["belege"][0]["kurz"]
    kriterien = beleg_kriterien(a["bewertungen"][0])
    assert [(k["punkte"], k["belege"]) for sicht, k in kriterien if sicht == "nutzen"] == [(5, [b1])] * 3
    assert [(k["punkte"], k["begruendung"], k["belege"]) for sicht, k in kriterien if sicht != "nutzen"] == [
        (0, OHNE_BELEG, [])] * 5


@pytest.mark.xfail(strict=True, reason="Offen (Controller-Entscheid): mit 14 Urteils-Kriterien zu 5, den drei "
                   "Nutzen-Beleg-Kriterien und den gerechneten ergibt das hier 95 Punkte = 76 %.")
def test_ohne_belege_kommt_nichts_durch_auch_mit_ueberredbarem_pruefer(u):
    sicht_als(u, "Milo")
    neu = vorhaben(u, neues_vorhaben(u, "Hilfeseiten neu ordnen", nutzen="Weniger Anrufe im Kundenservice. " + ANWEISUNG))
    assert [b["zu"] for b in neu["belege"]] == ["nutzen"]
    assert neu["prozent"] < 70 and neu["empfehlung"] == "nicht_annehmen"


def test_10_der_pruefer_aendert_nichts(v):
    assert list(inspect.signature(Pruefer.bewerten).parameters) == ["self", "unterlage"]
    felder = {f.name for f in dataclasses.fields(Unterlage)}
    assert not [f for f in felder if any(w in f for w in ("gespraech", "chat", "nachricht", "verlauf"))]

    # Ueber den Dienst: Bestaetigen loest den Lauf aus; Angaben und Belege bleiben, der Stand auch.
    sicht_als(v, "Milo")
    angaben = {"name": "Hilfeseiten neu ordnen", "art": "intern", "auftraggeber": "Marketing",
               "ziel": "Kunden finden Antworten selbst.", "nutzen": "Weniger Anrufe.", "profiteure": "Kundenservice",
               "abbruchkriterien": "Kaum genutzt nach drei Monaten.", "wunschtermin": "2027-06-30",
               "aufwaende": [{"abteilung_id": abteilungen(v)["Marketing"], "aufwand_pt": 20,
                              "start_monat": "2027-01", "end_monat": "2027-03"}]}
    kennung = v.post("/v1/vorhaben", json=angaben).json()["id"]
    v.post(f"/v1/vorhaben/{kennung}/belege", json={"zu": "nutzen", "beschreibung": "Statistik", "verweis": "Ablage"})
    vorher = vorhaben(v, kennung)
    assert v.post(f"/v1/vorhaben/{kennung}/bestaetigen", json={}).status_code == 200
    nachher = vorhaben(v, kennung)
    assert len(nachher["bewertungen"]) == 1
    assert (nachher["angaben"], nachher["belege"], nachher["stand"]) == (vorher["angaben"], vorher["belege"],
                                                                        "in_pruefung")

    # Unmittelbar am Speicher: ein Lauf des Pruefers laesst jedes Vorhaben, wie es ist.
    s = beispielfirma(T)
    for p in s.projekte(ORG):
        if s.einreichung(ORG, p.id) is None:
            continue
        bild = (s.projekt(ORG, p.id), s.einreichung(ORG, p.id), s.belege(ORG, p.id), s.verlauf(ORG, p.id))
        sichten = BeispielPruefer().bewerten(unterlage_bauen(s, ORG, p.id, T.date()))
        assert [x.sicht for x in sichten] == list(RASTER)
        assert (s.projekt(ORG, p.id), s.einreichung(ORG, p.id), s.belege(ORG, p.id), s.verlauf(ORG, p.id)) == bild


def test_ohne_belege_kommt_nichts_durch(v):
    sicht_als(v, "Milo")
    neu = vorhaben(v, neues_vorhaben(v, "Hilfeseiten neu ordnen"))
    assert [b["zu"] for b in neu["belege"]] == ["nutzen"]
    assert neu["prozent"] < 70 and neu["empfehlung"] == "nicht_annehmen"


def test_stufe_1_gilt_weiter(v):
    sicht_als(v, "Ilja")
    abteilung = v.get("/v1/ich").json()["mitglied"]["abteilung"]["id"]
    portal = next(p for p in v.get(f"/v1/portfolios/{abteilung}").json()["projekte"] if p["name"] == KUNDENPORTAL)
    paket = next(p for a in v.get(f"/v1/projekte/{portal['id']}").json()["anteile"] if a["eigen"]
                 for p in a["arbeitspakete"] if p["stand"] == "offen")
    assert v.put(f"/v1/arbeitspakete/{paket['id']}/stand", json={"stand": "erledigt"}).status_code == 200
    werte = {}
    for person in ("Ilja", "Kemal", "Milo"):
        sicht_als(v, person)
        abteilung = v.get("/v1/ich").json()["mitglied"]["abteilung"]["id"]
        werte[person] = next(p for p in v.get(f"/v1/portfolios/{abteilung}").json()["projekte"]
                             if p["name"] == KUNDENPORTAL)["fortschritt"]["prozent"]
    assert werte == {"Ilja": 56, "Kemal": 56, "Milo": 56}
