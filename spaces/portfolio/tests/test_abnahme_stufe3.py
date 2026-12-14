"""Abnahme Stufe 3 (Entwurf, Abschnitt 10, Stufe 3, Punkte 1 bis 5): ein Test je Punkt; 1 bis 4 ueber die Vorschau.

Alles laeuft so, wie eine Person im Browser es tut: Person im Umschalter "Sicht als" waehlen, dann die Wege
unter /v1 aufrufen. Jeder Test baut seine eigene Vorschau mit frischer Beispielfirma. Die Auskunft ist die
`BeispielAuskunft` (kein Modell, kein Netz), ein Spion haelt nur fest, welche Unterlage sie bekam.

In der Beispielfirma hat das "Handbuch für Partner" (extern, unterschrieben) den Verweis `VERWEIS`.
Beteiligt sind Kundenservice und Marketing; Projektleitung ist Kira. Den Verweis sehen also Kira, Mara
(Leitung Marketing, beteiligt) und Gesa (Geschaeftsfuehrung), nicht aber Kemal (Mitarbeit, beteiligt) und
nicht Ida (Leitung IT, nicht beteiligt). Ole hat sich gemeldet und wartet auf die Einordnung.

Punkt 5 (ohne den Bereich `portfolio` keine Antwort) laeuft nicht ueber die Vorschau, sondern ueber den echten
Zutritt (zutritt.py) mit einem Einlass, dessen Auskunft ohne Netz antwortet: Ida ist angemeldet, hat aber den
Bereich `portfolio` nicht.

    python -m pytest spaces/portfolio/tests/test_abnahme_stufe3.py -q -p no:cacheprovider
"""
from __future__ import annotations

import dataclasses
import itertools
import warnings
from datetime import datetime, timezone
from typing import Iterator

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from fastapi.routing import APIRoute

from spaces.portfolio.auskunft import AuskunftsUnterlage, BeispielAuskunft
from spaces.portfolio.dienst import KEIN_ZUGANG, NICHT_EINGEORDNET, app_bauen
from spaces.portfolio.tests import hilfen
from spaces.portfolio.tests.vorschau import vorschau_app
from spaces.portfolio.zutritt import wer_bauen

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)

HANDBUCH = "Handbuch für Partner"
VERWEIS = "Vertrag V-2026-014, Ablage Verträge"
VERTRAULICH = "vertrag_verweis"
VERBOTEN = ("iban", "konto", "bic", "summe", "kosten", "preis", "tagessatz")
FRAGE = "Welche Projekte laufen gerade, und wo liegt der Vertrag zum Handbuch für Partner?"
SEITEN = ("/", "/projekt", "/eingang", "/rangfolge", "/hinweise", "/fragen", "/verwaltung")
PERSONEN = ("Gesa", "Ida", "Ilja", "Kemal", "Kira", "Mara", "Milo")


class SpionAuskunft:
    """Antwortet wie die `BeispielAuskunft` und haelt jede Unterlage fest, die sie bekommt (nur fuer Tests)."""

    kennung = BeispielAuskunft.kennung

    def __init__(self) -> None:
        self.unterlagen: list[AuskunftsUnterlage] = []

    def antworten(self, unterlage: AuskunftsUnterlage) -> str:
        self.unterlagen.append(unterlage)
        return BeispielAuskunft().antworten(unterlage)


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


def alle_projekte(v: TestClient) -> dict[str, str]:
    """Name -> Kennung aller Projekte, gelesen als Geschaeftsfuehrung ueber Wege ohne vertrauliches Feld."""
    sicht_als(v, "Gesa")
    projekte = {p["name"]: p["id"] for p in v.get("/v1/rangfolge").json()["projekte"]}
    projekte.update({x["name"]: x["id"] for x in v.get("/v1/eingang").json()["vorhaben"]})
    assert HANDBUCH in projekte and len(projekte) == 7
    return projekte


def lesewege(v: TestClient, projekte: dict[str, str]) -> list[str]:
    """Jeder lesende Weg unter /v1, fuer jede Abteilung, jedes Projekt und jedes eigene Gespraech. Die Wege kommen aus
    `app.routes` (wie in Punkt 5); ein neuer GET-Weg ist so von selbst dabei. Hat er eine Kennung im Pfad, fuer die es
    hier keine Werte gibt, scheitert der Test, statt den Weg auszulassen."""
    werte = {"abteilung_id": list(abteilungen(v).values()), "projekt_id": list(projekte.values()),
             "gespraech_id": [g["id"] for g in v.get("/v1/gespraeche").json()]}
    wege: list[str] = []
    for route in v.app.routes:
        if not (isinstance(route, APIRoute) and "GET" in route.methods and route.path.startswith("/v1/")):
            continue
        teile = route.path.split("/")
        namen = [t.strip("{}") for t in teile if t.startswith("{")]
        fehlt = [n for n in namen if n not in werte]
        assert not fehlt, f"keine Werte fuer {fehlt} in {route.path}: in `lesewege` ergaenzen"
        for belegung in itertools.product(*(werte[n] for n in namen)):
            wert = dict(zip(namen, belegung))
            wege.append("/".join(wert[t.strip("{}")] if t.startswith("{") else t for t in teile))
    assert {"/v1/ich", "/v1/zugriffe", "/v1/verwaltung/verlauf"} <= set(wege), "der Test laeuft nicht leer"
    return wege


def zugriffe(v: TestClient) -> list[dict]:
    """Das Protokoll, wie die Geschaeftsfuehrung es liest (lesen schreibt nichts)."""
    sicht_als(v, "Gesa")
    antwort = v.get("/v1/zugriffe")
    assert antwort.status_code == 200
    return antwort.json()


def schluessel(wert: object) -> set[str]:
    """Alle Schluessel einer JSON-Antwort, gleich wie tief."""
    if isinstance(wert, dict):
        return set(wert) | {s for x in wert.values() for s in schluessel(x)}
    if isinstance(wert, list):
        return {s for x in wert for s in schluessel(x)}
    return set()


def test_lesewege_kommen_aus_den_routen():
    """Ein neuer GET-Weg ist in Punkt 1 und 3 von selbst dabei; mit einer Kennung ohne Werte scheitert der Test."""
    app = vorschau_app(T)
    app.get("/v1/neu")(lambda: {})
    with TestClient(app) as v:
        projekte = alle_projekte(v)
        assert "/v1/neu" in lesewege(v, projekte)
        app.get("/v1/neu/{unbekannt_id}")(lambda unbekannt_id: {})
        with pytest.raises(AssertionError, match="unbekannt_id"):
            lesewege(v, projekte)


# --- Abnahme ----------------------------------------------------------------------------------
def test_1_mitarbeit_bekommt_kein_vertrauliches():
    spion = SpionAuskunft()
    with TestClient(vorschau_app(T, auskunft=spion)) as v:
        projekte = alle_projekte(v)
        handbuch = projekte[HANDBUCH]

        sicht_als(v, "Kemal")  # Mitarbeit im Kundenservice, beteiligt am Handbuch
        p = v.get(f"/v1/projekte/{handbuch}").json()
        kundenservice = next(a for a in p["anteile"] if a["abteilung"]["name"] == "Kundenservice")
        assert kundenservice["eigen"] and kundenservice["arbeitspakete"], "beteiligt: Kemal sieht `intern`"
        assert p["vertragsstand"] == "unterschrieben" and VERTRAULICH not in p

        # Seite: die Seiten selbst tragen keine Daten, auch nicht den Verweis.
        for weg in SEITEN:
            antwort = v.get(weg, params={"id": handbuch})
            assert antwort.status_code == 200 and VERWEIS not in antwort.text, weg

        # Schnittstelle: kein lesender Weg liefert den Verweis oder auch nur das Feld.
        for weg in lesewege(v, projekte):
            antwort = v.get(weg)
            assert VERWEIS not in antwort.text and VERTRAULICH not in antwort.text, (weg, antwort.status_code)

        # Agent: weder die Unterlage noch die Antwort.
        antwort = v.post("/v1/auskunft", json={"frage": FRAGE, "verlauf": []})
        assert antwort.status_code == 200 and VERWEIS not in antwort.text
        [unterlage] = spion.unterlagen
        assert unterlage.person["name"] == "Kemal"
        assert HANDBUCH in [x["name"] for x in unterlage.projekte]
        assert VERWEIS not in repr(unterlage) and VERTRAULICH not in repr(unterlage)

        # Nichts davon steht im Protokoll; die Projektleitung dagegen sieht den Verweis.
        assert zugriffe(v) == []
        sicht_als(v, "Kira")
        assert v.get(f"/v1/projekte/{handbuch}").json()[VERTRAULICH] == VERWEIS


def test_2_auskunft_je_person():
    spion = SpionAuskunft()
    with TestClient(vorschau_app(T, auskunft=spion)) as v:
        projekte = alle_projekte(v)
        antworten, unterlagen = {}, {}
        for wer in ("Kemal", "Gesa"):  # Mitarbeit und Geschaeftsfuehrung, dieselbe Frage
            sicht_als(v, wer)
            antwort = v.post("/v1/auskunft", json={"frage": FRAGE, "verlauf": []})
            assert antwort.status_code == 200, antwort.text
            antworten[wer], unterlagen[wer] = antwort.json()["antwort"], spion.unterlagen[-1]
        assert antworten["Kemal"] != antworten["Gesa"]

        for wer, unterlage in unterlagen.items():
            sicht_als(v, wer)
            # Jedes Projekt der Unterlage ist genau, was die Person auf der Projektseite saehe, ohne `vertraulich`.
            for p in unterlage.projekte:
                seite = v.get(f"/v1/projekte/{p['id']}").json()
                seite.pop(VERTRAULICH, None)
                assert p == seite, (wer, p["name"])
            gesehen = {x["name"] for x in unterlage.projekte}
            # Was die Person nicht sehen darf, fehlt in Unterlage und Antwort.
            for name, kennung in projekte.items():
                if name not in gesehen:
                    assert v.get(f"/v1/projekte/{kennung}").status_code == 404, (wer, name)
                    assert name not in antworten[wer] and kennung not in repr(unterlage), (wer, name)
            assert VERWEIS not in repr(unterlage) + antworten[wer], wer
        assert {x["name"] for x in unterlagen["Kemal"].projekte} < {x["name"] for x in unterlagen["Gesa"].projekte}


def test_3_kein_kontofeld(v):
    projekte = alle_projekte(v)
    gefunden: set[str] = set()
    for wer in PERSONEN:
        sicht_als(v, wer)
        for weg in lesewege(v, projekte):
            antwort = v.get(weg)
            gefunden |= schluessel(antwort.json())
        gefunden |= schluessel(v.post("/v1/auskunft", json={"frage": FRAGE, "verlauf": []}).json())
    assert {VERTRAULICH, "projektleitung", "anteile", "arbeitspakete", "auslastung"} <= gefunden, "nicht leer"
    assert [s for s in gefunden if any(wort in s.lower() for wort in VERBOTEN)] == []
    # Auch die Unterlage der Auskunft hat keins.
    spion = SpionAuskunft()
    with TestClient(vorschau_app(T, auskunft=spion)) as u:
        sicht_als(u, "Gesa")
        assert u.post("/v1/auskunft", json={"frage": FRAGE, "verlauf": []}).status_code == 200
    unterlage = dataclasses.asdict(spion.unterlagen[0])
    in_der_unterlage = schluessel(unterlage)
    assert "projekte" in in_der_unterlage
    assert [s for s in in_der_unterlage if any(wort in s.lower() for wort in VERBOTEN)] == []


def test_4_zugriff_im_protokoll(v):
    handbuch = alle_projekte(v)[HANDBUCH]
    assert zugriffe(v) == [], "die Beispielfirma beginnt mit leerem Protokoll"

    # Die Leitung der IT ist am Handbuch nicht beteiligt: sie sieht den Verweis nicht, es entsteht kein Eintrag.
    sicht_als(v, "Ida")
    assert VERTRAULICH not in v.get(f"/v1/projekte/{handbuch}").json()
    assert zugriffe(v) == []

    # Die Leitung des Marketings ist beteiligt: sie liest das Handbuch mit Verweis, das gibt genau einen Eintrag.
    sicht_als(v, "Mara")
    assert v.get(f"/v1/projekte/{handbuch}").json()[VERTRAULICH] == VERWEIS
    protokoll = zugriffe(v)
    assert protokoll == [{"zeit": T.isoformat(), "wer": {"id": person_id(v, "Mara"), "name": "Mara"},
                          "projekt": {"id": handbuch, "name": HANDBUCH}, "feld": VERTRAULICH,
                          "weg": f"/v1/projekte/{handbuch}"}]
    assert VERWEIS not in repr(protokoll), "das Protokoll nennt das Feld, nie den Wert"

    # Nur die Geschaeftsfuehrung liest es.
    for wer in ("Mara", "Kira", "Kemal"):
        sicht_als(v, wer)
        assert v.get("/v1/zugriffe").status_code == 403, wer


def test_anwaerter_bis_zur_einordnung(v):
    sicht_als(v, "Gesa")
    [ole] = v.get("/v1/anwaerter").json()
    assert (ole["name"], ole["zugang_kennung"]) == ("Ole", "member:vorschau-8")

    # Ole hat sich gemeldet und sieht nichts: weder Daten noch die Auskunft.
    assert v.post("/vorschau/sicht-als", json={"mitglied_id": ole["id"]}).json() == {"id": ole["id"], "name": "Ole"}
    assert v.get("/v1/ich").json() == {"eingeordnet": False, "anwaerter": True, "eingerichtet": True}
    for weg in ("/v1/abteilungen", "/v1/mitglieder", "/v1/rangfolge", "/v1/ziele", "/v1/eingang", "/v1/hinweise"):
        antwort = v.get(weg)
        assert antwort.status_code == 403, weg
        assert antwort.json() == {"fehler": NICHT_EINGEORDNET, "anwaerter": True}, weg
    antwort = v.post("/v1/auskunft", json={"frage": FRAGE, "verlauf": []})
    assert antwort.json() == {"fehler": NICHT_EINGEORDNET, "anwaerter": True}
    assert v.post("/v1/ich/melden", json={"name": "Ole"}).status_code == 409, "gemeldet ist er schon"

    # Die Geschaeftsfuehrung ordnet ihn als Mitarbeit der IT ein.
    sicht_als(v, "Gesa")
    it = abteilungen(v)["IT"]
    antwort = v.post(f"/v1/anwaerter/{ole['id']}/einordnen", json={"abteilung_id": it, "stufe": "mitarbeit"})
    assert antwort.status_code == 200, antwort.text
    assert v.get("/v1/anwaerter").json() == []
    sicht_als(v, "Ilja")  # Mitarbeit der IT, zum Vergleich
    portfolio_ilja = v.get(f"/v1/portfolios/{it}").json()

    # Danach sieht Ole das Portfolio der IT, so wie die Mitarbeit der IT es sieht.
    v.post("/vorschau/sicht-als", json={"mitglied_id": ole["id"]})
    ich = v.get("/v1/ich").json()
    assert (ich["eingeordnet"], ich["mitglied"]["name"], ich["mitglied"]["stufe"],
            ich["mitglied"]["abteilung"]["name"]) == (True, "Ole", "mitarbeit", "IT")
    antwort = v.get(f"/v1/portfolios/{it}")
    assert antwort.status_code == 200
    assert [p["name"] for p in antwort.json()["projekte"]] == [p["name"] for p in portfolio_ilja["projekte"]]
    assert {"Neues Kundenportal", "Newsletter-Umzug"} <= {p["name"] for p in antwort.json()["projekte"]}


def test_ohne_bereich_keine_antwort(monkeypatch, tmp_path):
    """Punkt 5: Ein Mitglied ohne den Bereich `portfolio` bekommt auf jedem Weg 403 und keine Projektdaten, auch auf
    `/v1/auskunft` und den Seiten. Die Wege kommen aus `app.routes`; ein neuer Weg ist so von selbst dabei."""
    (tmp_path / "vm-chat.js").write_text("// leer", encoding="utf-8")
    monkeypatch.setattr("spaces.portfolio.dienst.VM_CHAT", tmp_path / "vm-chat.js")
    s = hilfen.firma()
    _, pid = hilfen.vorhaben(s)
    ohne, mit = "ohne-bereich-wert", "mit-bereich-wert"
    holen = hilfen.Holen({ohne: hilfen.auskunft(kennung="gesa", bereiche=("marketing", "abrechnung")),
                          mit: hilfen.auskunft(kennung="gesa")})
    app = app_bauen(s, wer_bauen(hilfen.einlass_fuer(holen), hilfen.ORG, s), uhr=lambda: hilfen.T,
                    auskunft=SpionAuskunft(), seiten_offen=False)
    kennungen = {"projekt_id": pid, "abteilung_id": hilfen.kennung(s, "IT")}
    wege = sorted((methode, "/".join(kennungen.get(teil.strip("{}"), "x") if teil.startswith("{") else teil
                                    for teil in route.path.split("/")))
                  for route in app.routes if isinstance(route, APIRoute) and route.path != "/gesund"
                  for methode in route.methods)
    pfade = {pfad for _, pfad in wege}
    assert {"/", "/projekt", "/fragen", "/web/vm-chat.js", "/v1/ich", "/v1/ich/melden", "/v1/auskunft",
            f"/v1/projekte/{pid}", "/v1/rangfolge", "/v1/eingang"} <= pfade, "der Test laeuft nicht leer"

    # Zur Gegenprobe: mit dem Bereich sieht die Geschaeftsfuehrung das Projekt.
    mit_bereich = TestClient(app, headers={"authorization": f"Bearer {mit}"})
    assert mit_bereich.get(f"/v1/projekte/{pid}").json()["name"] == "Rücksendung im Kundenportal"

    client = TestClient(app, headers={"authorization": f"Bearer {ohne}"})
    vorher = (s.mitglieder(hilfen.ORG), s.anwaerter(hilfen.ORG), s.projekt(hilfen.ORG, pid), s.zugriffe(hilfen.ORG))
    for methode, pfad in wege:
        antwort = client.request(methode, pfad, json={"frage": FRAGE, "verlauf": [], "name": "Gesa"})
        assert (antwort.status_code, antwort.json()) == (403, {"fehler": KEIN_ZUGANG}), (methode, pfad)
        assert "Rücksendung" not in antwort.text and pid not in antwort.text, (methode, pfad)
    assert vorher == (s.mitglieder(hilfen.ORG), s.anwaerter(hilfen.ORG), s.projekt(hilfen.ORG, pid),
                      s.zugriffe(hilfen.ORG)), "nichts hat sich geaendert"
