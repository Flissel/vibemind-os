"""Tests fuer felder.py und den einen Filter aller Lesewege. Von der Repo-Wurzel:
python -m pytest spaces/portfolio/tests -q.

Die Wege laufen gegen eine frische Beispielfirma; `c(name)` ist ein Client, der als diese Person
angemeldet ist. Dazu liest ein Test alle `dienst*.py` per `ast` und prueft, dass keine Route
Projektdaten an `felder.zeigen` vorbei zurueckgibt.
"""
from __future__ import annotations

import ast
import warnings
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.beispiel import ORG, beispielfirma
from spaces.portfolio.dienst import Angemeldet, app_bauen
from spaces.portfolio.felder import FELDKLASSE, klassen, zeigen
from spaces.portfolio.modell import Mitglied, Projekt
from spaces.portfolio.plan import BeispielPlaner

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
SPAETER = datetime(2026, 12, 6, 14, 30, tzinfo=timezone.utc)
ALLE = frozenset({"offen", "intern", "vertraulich"})
OFFEN = frozenset({"offen"})
OFFEN_INTERN = frozenset({"offen", "intern"})
ARTEN = ("projekt", "anteil", "paket", "vorhaben", "bewertung", "plan", "verlauf", "beleg", "rang", "herkunft")
HANDBUCH = "Handbuch für Partner"
KUNDENPORTAL = "Neues Kundenportal"


# --- klassen: die Tabelle aus 8.6 ------------------------------------------------------------
_ich = {stufe: Mitglied(id=f"m-{stufe}", name=stufe, abteilung_id="it", stufe=stufe)
        for stufe in ("mitarbeit", "leitung", "geschaeftsfuehrung")}
_laeuft = Projekt(id="p1", name="Projekt", stand="laeuft", art="intern", auftraggeber="intern",
                  projektleitung_id="jemand", eingereicht_von_id="jemand", eingereicht_am=T)

# Die fuenf Zeilen der Tabelle: (Stufe, beteiligt) -> Klassen.
TABELLE = {
    ("mitarbeit", True): OFFEN_INTERN,
    ("mitarbeit", False): OFFEN,
    ("leitung", True): ALLE,
    ("leitung", False): OFFEN,
    ("geschaeftsfuehrung", False): ALLE,
}


@pytest.mark.parametrize("klasse", sorted(ALLE))
@pytest.mark.parametrize(("stufe", "beteiligt"), list(TABELLE))
def test_tabelle_aus_8_6(stufe, beteiligt, klasse):
    sieht = klassen(_ich[stufe], _laeuft, beteiligt)
    assert (klasse in sieht) == (klasse in TABELLE[(stufe, beteiligt)])


def test_tabelle_projektleitung_in_mitarbeit_sieht_alles():
    leitet = replace(_laeuft, projektleitung_id=_ich["mitarbeit"].id)
    assert klassen(_ich["mitarbeit"], leitet, True) == ALLE


@pytest.mark.parametrize("stand", ["vorhaben", "in_pruefung", "zurueckgestellt", "abgelehnt"])
def test_vorhaben_einreicher_und_jede_leitung_sehen_intern(stand):
    vorhaben = replace(_laeuft, stand=stand, projektleitung_id=None, eingereicht_von_id=_ich["mitarbeit"].id)
    assert klassen(_ich["mitarbeit"], vorhaben, False) == OFFEN_INTERN  # wer eingereicht hat
    assert klassen(_ich["leitung"], vorhaben, False) == OFFEN_INTERN  # vertraulich erst, wenn beteiligt
    assert klassen(_ich["leitung"], vorhaben, True) == ALLE
    assert klassen(_ich["geschaeftsfuehrung"], vorhaben, False) == ALLE
    andere = Mitglied(id="m-andere", name="andere", abteilung_id="it", stufe="mitarbeit")
    assert klassen(andere, vorhaben, False) == OFFEN


def test_nach_der_annahme_gilt_wieder_die_tabelle():
    angenommen = replace(_laeuft, stand="angenommen", eingereicht_von_id=_ich["mitarbeit"].id)
    assert klassen(_ich["mitarbeit"], angenommen, False) == OFFEN
    assert klassen(_ich["leitung"], angenommen, False) == OFFEN


# --- zeigen ----------------------------------------------------------------------------------
def test_feldklasse_hat_jede_objektart_und_nur_bekannte_klassen():
    assert set(ARTEN) <= set(FELDKLASSE)
    assert {k for tabelle in FELDKLASSE.values() for k in tabelle.values()} <= ALLE
    for art, tabelle in FELDKLASSE.items():  # ein Unterfeld `a.b` braucht sein Feld `a`
        assert [k for k in tabelle if "." in k and k.rsplit(".", 1)[0] not in tabelle] == [], art


def test_zeigen_laesst_nur_erlaubte_klassen_durch():
    daten = {"id": "p1", "name": "Projekt", "auftraggeber": "Beispielkunde", "vertragsstand": "angebot"}
    assert zeigen("projekt", daten, OFFEN) == {"id": "p1", "name": "Projekt"}
    assert zeigen("projekt", daten, OFFEN_INTERN) == daten


def test_zeigen_filtert_unterfelder():
    daten = {"fortschritt": {"prozent": 50, "erledigt_pt": 10, "gesamt_pt": 20, "ungeplant": []}}
    assert zeigen("projekt", daten, OFFEN) == {"fortschritt": {"prozent": 50, "ungeplant": []}}
    assert zeigen("projekt", daten, OFFEN_INTERN) == daten


def test_zeigen_wirft_bei_einem_feld_ohne_klasse():
    with pytest.raises(KeyError):
        zeigen("projekt", {"id": "p1", "neues_feld": 1}, ALLE)
    with pytest.raises(KeyError):
        zeigen("projekt", {"fortschritt": {"prozent": 1, "neu": 2}}, ALLE)
    with pytest.raises(KeyError):  # auch wenn die Person die Klasse gar nicht saehe
        zeigen("projekt", {"neues_feld": 1}, frozenset())


# --- Die Wege gegen die Beispielfirma ---------------------------------------------------------
@pytest.fixture
def speicher():
    return beispielfirma(T)


def person(speicher, name):
    return next(m for m in speicher.mitglieder(ORG) if m.name == name)


@pytest.fixture
def c(speicher):
    clients: dict[str, TestClient] = {}

    def client(name: str) -> TestClient:
        if name not in clients:
            mitglied = person(speicher, name)
            anmeldung = Angemeldet(ORG, mitglied, f"member:{mitglied.id}")
            app = app_bauen(speicher, lambda r: anmeldung, uhr=lambda: SPAETER, planer=BeispielPlaner())
            clients[name] = TestClient(app, raise_server_exceptions=False)
        return clients[name]

    return client


def projekt_id(speicher, name):
    return next(p.id for p in speicher.projekte(ORG) if p.name == name)


# Wo in welcher Antwort Objekte welcher Art stehen: Pfad ("*" fuer jedes Listenelement) -> Arten.
_PROJEKT_LISTE = {("projekte", "*"): ("projekt", "rang"), ("projekte", "*", "anteile", "*"): ("anteil",)}
_PROJEKT = {(): ("projekt", "rang", "herkunft"), ("anteile", "*"): ("anteil",),
            ("anteile", "*", "arbeitspakete", "*"): ("paket",), ("verlauf", "*"): ("verlauf",),
            ("bewertung",): ("bewertung",)}
_VORHABEN = {(): ("vorhaben",), ("belege", "*"): ("beleg",), ("bewertungen", "*"): ("bewertung",),
             ("verlauf", "*"): ("verlauf",)}
_PLAENE = {("*",): ("plan",)}
_HINWEISE = {("plaene", "*"): ("hinweis", "plan"), ("gescheitert", "*"): ("hinweis",)}
_RANGFOLGE = {("projekte", "*"): ("rang",)}
_EINGANG = {("vorhaben", "*"): ("vorhaben",)}


def _an(wert, pfad):
    """Jedes Objekt, das in `wert` unter `pfad` steht."""
    if not pfad:
        if wert is not None:
            yield wert
        return
    kopf, *rest = pfad
    if kopf == "*":
        for teil in wert:
            yield from _an(teil, rest)
    elif kopf in wert:
        yield from _an(wert[kopf], rest)


def _ohne_klasse(objekt: dict, arten: tuple[str, ...]) -> list[str]:
    """Die Schluessel von `objekt` (auch Unterfelder, die die Tabelle fuehrt), die keine Klasse haben."""
    tabelle = {k: v for art in arten for k, v in FELDKLASSE[art].items()}
    fehlt = []
    for schluessel, wert in objekt.items():
        if schluessel not in tabelle:
            fehlt.append(schluessel)
        elif isinstance(wert, dict) and any(k.startswith(f"{schluessel}.") for k in tabelle):
            fehlt += [f"{schluessel}.{u}" for u in wert if f"{schluessel}.{u}" not in tabelle]
    return fehlt


def _lesewege(speicher) -> list[tuple[str, dict]]:
    wege = [("/v1/eingang", _EINGANG), ("/v1/rangfolge", _RANGFOLGE), ("/v1/hinweise", _HINWEISE)]
    wege += [(f"/v1/portfolios/{a.id}", _PROJEKT_LISTE) for a in speicher.abteilungen(ORG)]
    for p in speicher.projekte(ORG):
        wege += [(f"/v1/projekte/{p.id}", _PROJEKT), (f"/v1/vorhaben/{p.id}", _VORHABEN),
                 (f"/v1/projekte/{p.id}/plaene", _PLAENE)]
    return wege


def test_jedes_feld_hat_eine_klasse(speicher, c):
    # Ein angenommenes Vorhaben mit offenem Plan-Vorschlag, damit Plaene und Hinweise etwas zeigen.
    kira = person(speicher, "Kira")
    angenommen = c("Ida").post(f"/v1/vorhaben/{projekt_id(speicher, 'Rücksendung im Kundenportal')}/entscheidung",
                               json={"art": "angenommen", "projektleitung_id": kira.id})
    assert angenommen.status_code == 200
    ohne_klasse: set[str] = set()
    gesehen: set[str] = set()
    for name in ("Ida", "Ilja", "Kira", "Kemal", "Mara", "Milo", "Gesa"):
        for weg, objekte in _lesewege(speicher):
            antwort = c(name).get(weg)
            assert antwort.status_code in (200, 404), (name, weg, antwort.status_code)
            if antwort.status_code != 200:
                continue
            for pfad, arten in objekte.items():
                for objekt in _an(antwort.json(), pfad):
                    ohne_klasse |= {f"{'/'.join(arten)}: {k}" for k in _ohne_klasse(objekt, arten)}
                    gesehen |= {f"{arten[0]}.{k}" for k in objekt}
    assert sorted(ohne_klasse) == []
    # Der Test laeuft nicht leer: jede Art kam vor, mit ihren internen Feldern.
    for feld in ("projekt.verlauf", "anteil.arbeitspakete", "paket.titel", "verlauf.art", "bewertung.sichten",
                 "vorhaben.angaben", "beleg.verweis", "plan.anteile", "hinweis.projekt", "rang.profiteure"):
        assert feld in gesehen, feld


def test_mitarbeit_nicht_beteiligt_sieht_nur_offen(speicher, c):
    weg = f"/v1/projekte/{projekt_id(speicher, HANDBUCH)}"
    ilja = c("Ilja").get(weg).json()  # IT hat am Handbuch keinen Anteil
    for fehlt in ("verlauf", "vertragsstand", "auftraggeber", "profiteure"):
        assert fehlt not in ilja
    assert "sichten" not in ilja["bewertung"]  # Begruendung der Bewertung
    assert set(ilja["fortschritt"]) == {"prozent", "ungeplant"}  # kein Aufwand
    for anteil in ilja["anteile"]:
        assert "arbeitspakete" not in anteil and "erledigt_pt" not in anteil and "gesamt_pt" not in anteil
        assert {"prozent", "start_monat", "end_monat"} <= set(anteil)
    assert ilja["stand"] == "laeuft" and ilja["rang"] is not None and ilja["prozent_bewertung"] is not None
    assert ilja["projektleitung"]["name"] == "Kira" and ilja["eingereicht_von"]["name"] == "Kira"

    # Kemal (Kundenservice) ist beteiligt und sieht alles Interne wie bisher.
    kemal = c("Kemal").get(weg).json()
    assert {"verlauf", "vertragsstand", "auftraggeber", "profiteure"} <= set(kemal)
    assert "sichten" in kemal["bewertung"] and "gesamt_pt" in kemal["fortschritt"]
    assert all("arbeitspakete" in a for a in kemal["anteile"])


def test_portfolio_zeigt_keine_verborgenen(speicher, c):
    milo = person(speicher, "Milo")
    it = person(speicher, "Ilja").abteilung_id
    vorhaben = speicher.projekt_anlegen(ORG, "Geheimes Vorhaben", "intern", "Marketing", milo.id, milo.id, T,
                                        stand="vorhaben")
    speicher.anteil_anlegen(ORG, vorhaben.id, it, "2027-01", "2027-02", milo.id, T)

    def namen(wer):
        antwort = c(wer).get(f"/v1/portfolios/{it}")
        assert antwort.status_code == 200
        return {p["name"] for p in antwort.json()["projekte"]}

    assert "Geheimes Vorhaben" not in namen("Ilja")
    assert KUNDENPORTAL in namen("Ilja")
    assert "Geheimes Vorhaben" in namen("Ida") and "Geheimes Vorhaben" in namen("Gesa")


def test_rangfolge_ohne_aufwand_fuer_unbeteiligte(c):
    antwort = c("Ilja").get("/v1/rangfolge").json()
    zeilen = {z["name"]: z for z in antwort["projekte"]}
    handbuch = zeilen[HANDBUCH]
    assert [k for k in handbuch if "pt" in k or "aufwand" in k or k == "profiteure"] == []
    assert "profiteure" in zeilen[KUNDENPORTAL]  # beteiligt: die Angaben bleiben
    zellen = [m for a in antwort["auslastung"] for m in a["monate"]]
    assert zellen and all({"kapazitaet", "last"} <= set(m) for m in zellen)
    assert any(m["last"] for m in zellen)


# --- Kein Weg an felder.zeigen vorbei ---------------------------------------------------------
DIENST = Path(__file__).resolve().parents[1]
PROJEKTDATEN = {"projekt", "projekte", "projekte_der_abteilung", "pakete", "verlauf", "einreichung", "belege",
                "plaene"}
_ROUTE = {"get", "post", "put", "patch", "delete"}


def _ist_route(funktion: ast.FunctionDef) -> bool:
    return any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in _ROUTE
               and isinstance(d.func.value, ast.Name) and d.func.value.id == "app"
               for d in funktion.decorator_list)


class _Funktion:
    def __init__(self, modul: str, knoten: ast.FunctionDef) -> None:
        self.modul, self.knoten = modul, knoten
        self.speicher: set[str] = set()
        self.zeigt = False
        self.ruft: set[str] = set()
        for k in ast.walk(knoten):
            if not isinstance(k, ast.Call):
                continue
            f = k.func
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                if f.value.id == "speicher":
                    self.speicher.add(f.attr)
                if f.value.id == "felder" and f.attr in ("zeigen", "zeigen_gemeldet"):
                    self.zeigt = True
            elif isinstance(f, ast.Name):
                self.ruft.add(f.id)


def _funktionen() -> dict[str, list[_Funktion]]:
    alle: dict[str, list[_Funktion]] = {}
    for datei in sorted(DIENST.glob("dienst*.py")):
        for knoten in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
            if isinstance(knoten, ast.FunctionDef):
                alle.setdefault(knoten.name, []).append(_Funktion(datei.stem, knoten))
    return alle


def _erreicht(start: _Funktion, alle: dict[str, list[_Funktion]]) -> list[_Funktion]:
    """`start` und jeder eigene Helfer, den es (auch ueber andere Helfer) aufruft. Gleicher Name: erst
    das eigene Modul, sonst jedes dienst*.py."""
    gesehen: list[_Funktion] = []
    offen = [start]
    while offen:
        f = offen.pop()
        if any(f is g for g in gesehen):
            continue
        gesehen.append(f)
        for name in f.ruft:
            kandidaten = alle.get(name, [])
            eigene = [g for g in kandidaten if g.modul == f.modul]
            offen.extend(eigene or kandidaten)
    return gesehen


def test_ast_kein_weg_vorbei():
    alle = _funktionen()
    routen = [f for liste in alle.values() for f in liste if _ist_route(f.knoten)]
    mit_daten, ohne_filter = [], []
    for route in routen:
        erreicht = _erreicht(route, alle)
        if any(f.speicher & PROJEKTDATEN for f in erreicht):
            mit_daten.append(route.knoten.name)
            if not any(f.zeigt for f in erreicht):
                ohne_filter.append(f"{route.modul}.{route.knoten.name}")
    assert ohne_filter == []
    # Der Test laeuft nicht leer: die Lesewege mit Projektdaten sind darunter.
    assert {"portfolio_lesen", "projekt_lesen", "eingang_lesen", "vorhaben_lesen", "rangfolge_lesen",
            "plaene_lesen", "hinweise_lesen"} <= set(mit_daten)
