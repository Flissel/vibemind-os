"""Tests fuer Vertrag und Protokoll im Dienst: `POST /v1/projekte/{id}/vertrag`, `GET /v1/zugriffe`.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Jeder Test bekommt eine frische
Firma aus hilfen.py; `c(name)` ist ein Client, der als diese Person angemeldet ist. Der Verweis auf
den Vertrag ist `vertraulich`: ihn sehen Projektleitung, beteiligte Leitung und Geschaeftsfuehrung,
und jede Antwort, die ihn mit Wert ausliefert, steht je Projekt einmal im Protokoll.
"""
from __future__ import annotations

import json
import warnings
from dataclasses import replace

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.dienst import (
    INTERN_OHNE_VERTRAG,
    PLAN_GRUND_SATZ,
    VERTRAG_ERST_AB_ANGENOMMEN,
    Angemeldet,
    NichtAngemeldet,
    app_bauen,
)
from spaces.portfolio.plan import BeispielPlaner
from spaces.portfolio.tests.hilfen import (
    ORG,
    T,
    bewertet,
    firma,
    kennung,
    milos_angaben,
    speicher_fixture,
    vorhaben_mit,
)
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

KOPF = "X-Person"
VERWEIS = "Abrechnung, Vertrag Nr. 2026-0042"
ANDERER = "Ablage Verträge, Ordner 7"
IBAN = "DE89 3704 0044 0532 0130 00"  # das bekannte oeffentliche Beispiel, keine echte Verbindung


def _wer(s):
    def wer(request):
        mitglied = next((m for m in s.mitglieder(ORG) if m.name == request.headers.get(KOPF)), None)
        if mitglied is None:
            raise NichtAngemeldet()
        return Angemeldet(ORG, mitglied, f"member:{mitglied.id}")
    return wer


speicher = speicher_fixture()


@pytest.fixture
def s(speicher):
    return firma(speicher)


@pytest.fixture
def c(s):
    app = app_bauen(s, _wer(s), uhr=lambda: T, planer=BeispielPlaner())
    clients: dict[str, TestClient] = {}

    def client(name: str) -> TestClient:
        if name not in clients:
            clients[name] = TestClient(app, headers={KOPF: name})
        return clients[name]
    return client


def laufend(s, name="Handbuch", leitung="Kemal", stand="laeuft", art="extern"):
    """Ein Projekt (Vorgabe extern) mit Anteil der IT; Projektleitung Kemal (Stufe mitarbeit). Gibt die Kennung."""
    p = s.projekt_anlegen(ORG, name, art, "Beispielkunde", kennung(s, leitung), kennung(s, leitung), T,
                          stand=stand)
    if stand == "laeuft":
        s.anteil_anlegen(ORG, p.id, kennung(s, "IT"), "2027-01", "2027-03", kennung(s, leitung), T)
    return p.id


def mit_verweis(s, name="Handbuch", verweis=VERWEIS):
    pid = laufend(s, name)
    s.vertrag_setzen(ORG, pid, "beauftragt", verweis, kennung(s, "Kemal"), T)
    return pid


def vertrag(c, wer, pid, stand="beauftragt", verweis=VERWEIS):
    return c(wer).post(f"/v1/projekte/{pid}/vertrag", json={"stand": stand, "verweis": verweis})


def protokoll(s):
    return [(z.mitglied_id, z.projekt_id, z.feld, z.weg) for z in reversed(s.zugriffe(ORG))]  # aeltester zuerst


# --- Vertrag setzen ----------------------------------------------------------------------------
def test_vertrag_setzen_ueber_den_weg(c, s):
    pid = laufend(s)
    antwort = vertrag(c, "Kemal", pid)
    assert antwort.status_code == 200, antwort.text
    p = antwort.json()
    assert (p["id"], p["vertragsstand"], p["vertrag_verweis"], p["darf_vertrag"]) == (pid, "beauftragt", VERWEIS, True)
    assert p["verlauf"][0]["art"] == "vertrag"
    # Die Antwort liefert den Verweis aus: ein Eintrag mit dem Weg dieser Anfrage.
    assert protokoll(s) == [(kennung(s, "Kemal"), pid, "vertrag_verweis", f"/v1/projekte/{pid}/vertrag")]
    assert s.projekt(ORG, pid).vertrag_verweis == VERWEIS


def test_vertrag_setzen_reihenfolge_404_403_speicher(c, s):
    pid = laufend(s)
    assert vertrag(c, "Kemal", "unbekannt").status_code == 404
    for wer in ("Ida", "Gesa", "Ilja"):  # nur die Projektleitung
        antwort = vertrag(c, wer, pid, verweis=IBAN)  # das Recht fehlt vor dem falschen Wert
        assert antwort.status_code == 403, wer
    konto = vertrag(c, "Kemal", pid, verweis=IBAN)
    assert konto.status_code == 422 and "Kontonummer" in konto.json()["fehler"]
    assert IBAN not in konto.text
    assert vertrag(c, "Kemal", pid, verweis=IBAN.lower()).status_code == 422
    assert vertrag(c, "Kemal", pid, stand="kein", verweis=VERWEIS).status_code == 422
    assert vertrag(c, "Kemal", pid, verweis="").status_code == 422
    assert vertrag(c, "Kemal", pid, stand="bezahlt").status_code == 422
    falsch = c("Kemal").post(f"/v1/projekte/{pid}/vertrag", json={"stand": "beauftragt", "verweis": VERWEIS,
                                                                  "summe": 1})
    assert falsch.status_code == 422
    assert IBAN not in falsch.text
    assert s.projekt(ORG, pid).vertragsstand == "kein" and s.zugriffe(ORG) == []


def test_vertrag_erst_ab_angenommen(c, s):
    pid = laufend(s, leitung="Kira", stand="in_pruefung")
    antwort = vertrag(c, "Kira", pid)
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": VERTRAG_ERST_AB_ANGENOMMEN}
    assert s.projekt(ORG, pid).vertragsstand == "kein"


def test_internes_projekt_hat_keinen_vertrag(c, s):
    pid = laufend(s, name="Intern", art="intern")
    for stand, verweis in (("unterschrieben", VERWEIS), ("kein", "")):
        antwort = vertrag(c, "Kemal", pid, stand, verweis)
        assert antwort.status_code == 409
        assert antwort.json() == {"fehler": INTERN_OHNE_VERTRAG}
    assert vertrag(c, "Ida", pid).status_code == 403  # das Recht vor dem Stand: nur die Projektleitung
    p = c("Kemal").get(f"/v1/projekte/{pid}").json()
    assert (p["darf_vertrag"], p["vertragsstand"], p["vertrag_verweis"]) == (False, "kein", "")
    assert s.zugriffe(ORG) == []
    extern = laufend(s)  # extern unveraendert
    assert c("Kemal").get(f"/v1/projekte/{extern}").json()["darf_vertrag"] is True
    assert vertrag(c, "Kemal", extern).status_code == 200


# --- Wer sieht den Verweis ---------------------------------------------------------------------
def test_wer_sieht_den_verweis(c, s):
    pid = mit_verweis(s)  # Projektleitung Kemal (mitarbeit, Kundenservice), Anteil der IT
    it = kennung(s, "IT")
    sehen = ("Kemal", "Ida", "Gesa")  # Projektleitung, Leitung beteiligt, Geschaeftsfuehrung
    nicht = ("Ilja", "Mara", "Milo")  # Mitarbeit beteiligt, Leitung nicht beteiligt, Mitarbeit nicht beteiligt
    for wer in (*sehen, *nicht):
        projekt = c(wer).get(f"/v1/projekte/{pid}")
        liste = c(wer).get(f"/v1/portfolios/{it}")
        assert projekt.status_code == liste.status_code == 200
        eintrag = next(p for p in liste.json()["projekte"] if p["id"] == pid)
        # Die Liste zeigt den Verweis nie (die Seite braucht ihn nicht), auch wer ihn sehen darf, bekommt ihn nicht.
        assert "vertrag_verweis" not in eintrag and VERWEIS not in liste.text, wer
        if wer in sehen:
            assert projekt.json()["vertrag_verweis"] == VERWEIS, wer
        else:
            assert "vertrag_verweis" not in projekt.json() and VERWEIS not in projekt.text, wer
        assert projekt.json()["darf_vertrag"] is (wer == "Kemal")
        # Wege ohne vertrauliche Felder liefern ihn niemandem.
        for weg in ("/v1/rangfolge", "/v1/hinweise", "/v1/eingang", f"/v1/projekte/{pid}/plaene",
                    f"/v1/vorhaben/{pid}"):
            assert VERWEIS not in c(wer).get(weg).text, (wer, weg)


def test_darf_vertrag_erst_ab_angenommen(c, s):
    pid = laufend(s, leitung="Kira", stand="in_pruefung")
    assert c("Kira").get(f"/v1/projekte/{pid}").json()["darf_vertrag"] is False
    pid = laufend(s, name="Angenommen", leitung="Kira", stand="angenommen")
    assert c("Kira").get(f"/v1/projekte/{pid}").json()["darf_vertrag"] is True


# --- Protokoll ---------------------------------------------------------------------------------
def test_zugriff_steht_im_protokoll(c, s):
    pid = mit_verweis(s)
    ida = kennung(s, "Ida")
    assert c("Ida").get(f"/v1/projekte/{pid}").status_code == 200  # Leitung beteiligt
    assert protokoll(s) == [(ida, pid, "vertrag_verweis", f"/v1/projekte/{pid}")]
    assert s.zugriffe(ORG)[0].zeit == T
    assert c("Ilja").get(f"/v1/projekte/{pid}").status_code == 200  # Mitarbeit: sieht ihn nicht
    leer = laufend(s, name="Ohne Vertrag")
    assert c("Ida").get(f"/v1/projekte/{leer}").json()["vertrag_verweis"] == ""  # leer: kein Eintrag
    assert len(s.zugriffe(ORG)) == 1
    # Die Portfolio-Liste der IT mit drei Projekten mit Verweis (und einem ohne) liefert keinen Verweis aus und
    # schreibt darum nichts ins Protokoll, wie oft sie auch geladen wird.
    weitere = [mit_verweis(s, name, f"Abrechnung, Vertrag Nr. 2026-00{i}") for i, name in ((43, "Zwei"), (44, "Drei"))]
    it = kennung(s, "IT")
    for _ in range(3):
        liste = c("Ida").get(f"/v1/portfolios/{it}")
        assert liste.status_code == 200 and len(liste.json()["projekte"]) == 4
        assert "vertrag_verweis" not in liste.text
    # Wege ohne den Verweis schreiben nichts.
    for weg in ("/v1/rangfolge", "/v1/hinweise", "/v1/eingang", f"/v1/projekte/{pid}/plaene"):
        assert c("Ida").get(weg).status_code == 200
    assert protokoll(s) == [(ida, pid, "vertrag_verweis", f"/v1/projekte/{pid}")]
    # Die Projektsicht eines der weiteren Projekte liefert ihn aus: genau ein neuer Eintrag.
    assert c("Ida").get(f"/v1/projekte/{weitere[0]}").json()["vertrag_verweis"] == "Abrechnung, Vertrag Nr. 2026-0043"
    assert protokoll(s)[1:] == [(ida, weitere[0], "vertrag_verweis", f"/v1/projekte/{weitere[0]}")]


def test_kurze_form_mit_vertraulichem_feld_scheitert(c, s, monkeypatch):
    """Die kurze Form schreibt nichts ins Protokoll, weil sie kein vertrauliches Feld traegt. Ginge doch eines
    durch (etwa nach einer Aenderung an `_projekt`), liefert der Dienst es nicht ungeprotokolliert aus, sondern
    scheitert (500), wie die Unterlage der Auskunft."""
    from spaces.portfolio import dienst
    pid = mit_verweis(s)
    echt = dienst._projekt

    def mit_verweis_auch_kurz(speicher, ich, projekt, abteilungen, klassen, namen=None):
        antwort, gemeldet = echt(speicher, ich, projekt, abteilungen, klassen, namen)
        if namen is None and "vertraulich" in klassen and projekt.id == pid:
            return {**antwort, "vertrag_verweis": projekt.vertrag_verweis}, (*gemeldet, "vertrag_verweis")
        return antwort, gemeldet
    monkeypatch.setattr(dienst, "_projekt", mit_verweis_auch_kurz)
    for wer in ("Ida", "Gesa"):  # beteiligte Leitung, Geschaeftsfuehrung: beide duerften ihn sehen
        liste = c(wer).get(f"/v1/portfolios/{kennung(s, 'IT')}")
        assert liste.status_code == 500 and VERWEIS not in liste.text, liste.text
    assert protokoll(s) == []
    assert c("Ilja").get(f"/v1/portfolios/{kennung(s, 'IT')}").status_code == 200  # ohne `vertraulich`: nichts gemeldet


def test_zugriffe_nur_geschaeftsfuehrung(c, s):
    pid = mit_verweis(s)
    for wer in ("Ida", "Kira", "Kemal", "Ilja"):  # Leitung, auch die Projektleitung: 403
        antwort = c(wer).get("/v1/zugriffe")
        assert antwort.status_code == 403, wer
        assert VERWEIS not in antwort.text
    c("Ida").get(f"/v1/projekte/{pid}")
    antwort = c("Gesa").get("/v1/zugriffe")
    assert antwort.status_code == 200
    assert antwort.json() == [{"zeit": T.isoformat(), "wer": {"id": kennung(s, "Ida"), "name": "Ida"},
                               "projekt": {"id": pid, "name": "Handbuch"}, "feld": "vertrag_verweis",
                               "weg": f"/v1/projekte/{pid}"}]
    assert VERWEIS not in antwort.text  # das Protokoll nennt das Feld, nie den Wert
    assert len(s.zugriffe(ORG)) == 1  # das Protokoll zu lesen schreibt nichts


# --- Verlauf und Plan nennen den Verweis nie ---------------------------------------------------
def _extern_angenommen(c, s) -> tuple[str, str]:
    """Milos Vorhaben als externes, von Ida angenommen (Projektleitung Kira), mit offenem Plan fuer Marketing."""
    _, vid = vorhaben_mit(s, replace(milos_angaben(s), art="extern"))
    bewertet(s, vid, 5)
    antwort = c("Ida").post(f"/v1/vorhaben/{vid}/entscheidung",
                            json={"art": "angenommen", "projektleitung_id": kennung(s, "Kira")})
    assert antwort.status_code == 200, antwort.text
    plan = c("Kira").get(f"/v1/projekte/{vid}/plaene").json()[0]
    assert plan["stand"] == "offen" and [a["abteilung"]["name"] for a in plan["anteile"]] == ["Marketing"]
    return vid, plan["id"]


def test_verlauf_ohne_wert(c, s):
    vid, plan_id = _extern_angenommen(c, s)
    assert vertrag(c, "Kira", vid, "angebot", VERWEIS).status_code == 200
    assert vertrag(c, "Kira", vid, "beauftragt", ANDERER).status_code == 200
    p = c("Kira").get(f"/v1/projekte/{vid}").json()
    assert p["vertrag_verweis"] == ANDERER
    eintraege = [e for e in p["verlauf"] if e["art"] == "vertrag"]
    assert [(e["alt"], e["neu"]) for e in eintraege] == [("angebot", "beauftragt (Verweis geändert)"),
                                                        ("kein", "angebot (Verweis geändert)")]
    verlauf = json.dumps(p["verlauf"], ensure_ascii=False)
    for wert in (VERWEIS, ANDERER, "2026-0042", "Ordner"):
        assert wert not in verlauf
    for wer in ("Kira", "Mara", "Gesa"):
        texte = [c(wer).get(f"/v1/projekte/{vid}/plaene").text, c(wer).get("/v1/hinweise").text,
                 c(wer).get(f"/v1/vorhaben/{vid}").text]
        assert all(VERWEIS not in t and ANDERER not in t for t in texte), wer
    ganz = c("Kira").post(f"/v1/plaene/{plan_id}/ganz", json={})
    assert ganz.status_code == 200 and ANDERER not in ganz.text


def test_extern_nur_unterschrieben_laeuft(c, s):
    vid, plan_id = _extern_angenommen(c, s)
    assert c("Kira").post(f"/v1/plaene/{plan_id}/ganz", json={}).status_code == 200
    assert vertrag(c, "Kira", vid, "beauftragt").status_code == 200
    antwort = c("Mara").post(f"/v1/plaene/{plan_id}/anteil", json={"abteilung_id": kennung(s, "Marketing")})
    assert antwort.status_code == 409
    assert antwort.json() == {"fehler": PLAN_GRUND_SATZ["vertrag_fehlt"]}
    assert "Vertrag" in PLAN_GRUND_SATZ["vertrag_fehlt"]
    assert c("Kira").get(f"/v1/projekte/{vid}").json()["stand"] == "angenommen"
    assert c("Kira").get(f"/v1/projekte/{vid}/plaene").json()[0]["stand"] == "offen"
    assert vertrag(c, "Kira", vid, "unterschrieben").status_code == 200
    antwort = c("Mara").post(f"/v1/plaene/{plan_id}/anteil", json={"abteilung_id": kennung(s, "Marketing")})
    assert antwort.status_code == 200 and antwort.json()["stand"] == "gilt"
    assert c("Kira").get(f"/v1/projekte/{vid}").json()["stand"] == "laeuft"
