"""Werkbank-Arbeiter: was geschieht, wenn das Bild der Figur fehlt (Video-Setup-Anschluss, Plan 2026-12-16, Teil 4).

WERKBANK_FIGUR_FEHLT: "ohne" (Vorgabe, auch jeder unbekannte Wert) = wie bisher: laesst sich die Bildfigur der Marke
nicht holen, entsteht das Video ohne sie, mit dem Hinweis figur_nicht_bereit. "warten" = das Werk wartet vor dem
Sprechen (Hinweis figur_fehlt_<Tag>) und vor Texten und Kurzform (still, wie bei einer Person), nimmt nie eine andere
Figur und spricht nichts; der naechste Durchlauf holt die Figur neu."""
from __future__ import annotations

import pytest

from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (F, GLIEDERUNG, Fragen, sprechen_fake,  # noqa: F401
                                                                    werk, zeile)
from spaces.marketing.workers.tests.test_werkbank_arbeiter_figur import (ERKLAER, SETUP_ABLAGE, SETUP_PERSON, TAG,
                                                                         Felder, Render, _api, _hinweise)
from spaces.marketing.workers.tests.test_werkbank_arbeiter_ordner import OrdnerApi
from spaces.marketing.workers.werkbank_arbeiter import ein_durchlauf

SCHALTER = "WERKBANK_FIGUR_FEHLT"
NICHT_BEREIT = {"grund": "figur_nicht_bereit"}
BEREIT = {"figur": "eule", "figur_name": "Eule", "schild": "Maskottchen", "figur_art": "mundbilder"}
FEHLT_HINWEIS = (f"figur_fehlt_{TAG}", wa.SATZ_FIGUR_FEHLT_WARTET)


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    for name in (SCHALTER, "WERKBANK_ERKLAER", "WERKBANK_FIGUR", "WERKBANK_ERKLAER_MARKEN", "WERKBANK_LIPPEN_URL",
                 "WERKBANK_LIPPEN_MAX_S", "WERKBANK_STIMME_NUR_LOKAL", "WERKBANK_STIMME", "WERKBANK_ORDNER_AUS_SETUP"):
        monkeypatch.delenv(name, raising=False)


def _durchlauf(api, felder, render, **kw):
    return ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: False, personen=lambda: None,
                         **{**F_WERTE, **kw, "rendern": render})


F_WERTE: dict = {}


@pytest.fixture(autouse=True)
def f_werte(F):
    F_WERTE.clear()
    F_WERTE.update(F)
    yield
    F_WERTE.clear()


def test_schalter_werte(monkeypatch):
    assert wa.figur_fehlt_warten() is False
    for wert, an in (("warten", True), (" Warten ", True), ("ohne", False), ("", False), ("ja", False),
                     ("1", False)):
        monkeypatch.setenv(SCHALTER, wert)
        assert wa.figur_fehlt_warten() is an, wert


@pytest.mark.parametrize("wert", [None, "ohne", "unbekannt"])
def test_ohne_schalter_entsteht_ohne_figur_wie_bisher(monkeypatch, wert):
    """Oberste Regel: ohne Schalter (oder mit "ohne" oder einem unbekannten Wert) wie bisher."""
    if wert is not None:
        monkeypatch.setenv(SCHALTER, wert)
    api, render = _api(SETUP_ABLAGE), Render()
    assert _durchlauf(api, Felder(NICHT_BEREIT), render) == "clip"
    assert render.aufrufe[0].szene["erklaer"]["figur"] is None and len(sprechen_fake.gerufen) == 1
    assert _hinweise(api) == [(f"figur_nicht_bereit_{TAG}", wa.SATZ_FIGUR_NICHT_BEREIT)]


def test_warten_vor_dem_sprechen(monkeypatch):
    monkeypatch.setenv(SCHALTER, "warten")
    api, render = _api(SETUP_ABLAGE), Render()
    assert _durchlauf(api, Felder(NICHT_BEREIT), render) == "wartet"
    assert not sprechen_fake.gerufen and not render.aufrufe and not api.rufe("szene_nehmen")
    assert _hinweise(api) == [FEHLT_HINWEIS]
    assert _durchlauf(api, Felder(NICHT_BEREIT), render) == "wartet"       # derselbe Tag: kein zweiter Hinweis
    assert len(api.rufe("hinweis")) == 1


def test_warten_nach_dem_nehmen(monkeypatch):
    """Ohne Kandidat vor dem Nehmen: auch nach dem Nehmen nie gesprochen."""
    monkeypatch.setenv(SCHALTER, "warten")
    api, render = _api(SETUP_ABLAGE), Render()
    api.werke[0]["szenen"][0]["stand"] = "wird_erzeugt"
    assert _durchlauf(api, Felder(NICHT_BEREIT), render) == "wartet"
    assert api.rufe("szene_nehmen") and not sprechen_fake.gerufen and not render.aufrufe
    assert _hinweise(api) == [FEHLT_HINWEIS]


def test_warten_mit_bereiter_figur_baut(monkeypatch):
    monkeypatch.setenv(SCHALTER, "warten")
    api, render = _api(SETUP_ABLAGE), Render()
    assert _durchlauf(api, Felder(BEREIT), render) == "clip"
    assert render.aufrufe[0].szene["erklaer"]["figur"] == "eule" and not _hinweise(api)


def test_warten_naechster_durchlauf_holt_neu(monkeypatch):
    monkeypatch.setenv(SCHALTER, "warten")
    api, render = _api(SETUP_ABLAGE), Render()
    assert _durchlauf(api, Felder(NICHT_BEREIT), render) == "wartet"
    assert _durchlauf(api, Felder(BEREIT), render) == "clip"
    assert render.aufrufe[0].szene["erklaer"]["figur"] == "eule"


def test_warten_ohne_setup_oder_ohne_rahmen_wie_bisher(monkeypatch):
    """Ohne Setup (oder ohne Erklaer-Rahmen) gibt es keine Figur der Marke: nichts wartet."""
    monkeypatch.setenv(SCHALTER, "warten")
    api, render = _api(), Render()
    assert _durchlauf(api, Felder(NICHT_BEREIT), render) == "clip"
    api2, render2 = _api(SETUP_ABLAGE, eingabe={"thema": "Thema", "beschreibung": "Text"}), Render()
    assert _durchlauf(api2, Felder(NICHT_BEREIT), render2) == "clip"
    assert not _hinweise(api) and not _hinweise(api2)


def test_warten_person_behaelt_ihren_hinweis(monkeypatch):
    monkeypatch.setenv(SCHALTER, "warten")
    api, render = _api(SETUP_PERSON), Render()
    assert _durchlauf(api, Felder({"grund": "person_nicht_bereit"}), render) == "wartet"
    assert [k for k, _ in _hinweise(api)] == [f"person_nicht_bereit_{TAG}"]


def test_warten_vor_den_texten_still(monkeypatch):
    monkeypatch.setenv(SCHALTER, "warten")
    w = werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1)], eingabe=dict(ERKLAER), setup=SETUP_ABLAGE)
    api, fragen = OrdnerApi([w]), Fragen()
    felder = Felder(NICHT_BEREIT)
    ein_durchlauf(api, fragen=fragen, figur_felder=felder, personen=lambda: None, **F_WERTE)
    assert not fragen.nachrichten and not api.rufe("szene_text") and api.zaehlt("aufruf") == 0
    # wie bei der Person: der Textschritt schreibt keinen eigenen Hinweis
    assert not [k for k, _ in _hinweise(api) if not k.startswith("figur_fehlt_")]
    felder.antwort = BEREIT                                       # der naechste Durchlauf holt die Figur neu
    ein_durchlauf(api, fragen=fragen, figur_felder=felder, personen=lambda: None, **F_WERTE)
    assert fragen.nachrichten


def test_ohne_schalter_texte_wie_bisher():
    w = werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1)], eingabe=dict(ERKLAER), setup=SETUP_ABLAGE)
    api, fragen = OrdnerApi([w]), Fragen()
    assert ein_durchlauf(api, fragen=fragen, figur_felder=Felder(NICHT_BEREIT), personen=lambda: None,
                         **F_WERTE) == "texte"
    assert fragen.nachrichten


@pytest.mark.parametrize("wert, gebaut", [("warten", 0), (None, 1)])
def test_reel_plan_mit_fehlender_figur(monkeypatch, tmp_path, wert, gebaut):
    """Mit "warten" baut die Kurzform keinen Plan ohne die Figur (still, wie bei einer Person); ohne Schalter wie
    bisher."""
    from spaces.marketing.workers.tests.kurzform_hilfen import bilder_anlegen
    from spaces.marketing.workers.tests.test_werkbank_arbeiter import wirft
    from spaces.marketing.workers.tests.test_werkbank_arbeiter_figur import REEL_KURZ
    from spaces.marketing.workers.tests.test_werkbank_arbeiter_kurzform import KurzApi
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    if wert is not None:
        monkeypatch.setenv(SCHALTER, wert)
    bilder_anlegen(tmp_path, monkeypatch)
    api = KurzApi([werk(eingabe=REEL_KURZ, setup=SETUP_ABLAGE)])
    felder = Felder(NICHT_BEREIT)
    kw = dict(fragen=wirft(AssertionError("Modell beruehrt")), figur_felder=felder, lippen_bereit=lambda: True,
              personen=lambda: None, **F_WERTE)
    assert ein_durchlauf(api, **kw) != "fehler"
    assert api.zaehlt("kurzform") == gebaut and not api.rufe("gliederung_aufgegeben")
    if wert == "warten":
        felder.antwort = BEREIT
        assert ein_durchlauf(api, **kw) == "gliederung" and api.zaehlt("kurzform") == 1
