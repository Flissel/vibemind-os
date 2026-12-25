"""Werkbank-Arbeiter: der Rahmen der Marke wirkt (Video-Setup-Anschluss, Plan 2026-12-16, Teil 3).

Reihenfolge wie im Entwurf: Auftrag vor Marke vor Vorgabe des Rechners. Ein Auftrag (eingabe.stil = "erklaer")
schaltet den Erklaer-Rahmen nur ein. Ein gespeicherter Foliensatz der Marke "erklaer" schaltet ihn ein, "standard"
aus (auch gegen WERKBANK_ERKLAER=1). Ohne gespeicherte Wahl (kein Setup, Foliensatz leer, ein Skill als Foliensatz)
und mit einem nicht lesbaren Setup gilt genau das Verhalten von heute (eingabe.stil, WERKBANK_ERKLAER)."""
from __future__ import annotations

import pytest

from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_A, BILD, SATZ, F,  # noqa: F401
                                                                    werk, zeile)
from spaces.marketing.workers.tests.test_werkbank_arbeiter_figur import Render, SzenenApi
from spaces.marketing.workers.werkbank_arbeiter import ein_durchlauf

ERKLAER = {"thema": "Thema", "beschreibung": "Text", "stil": "erklaer"}
OHNE_STIL = {"thema": "Thema", "beschreibung": "Text"}
OHNE_WAHL = ("fehlt", {"foliensatz": None, "figuren_gesperrt": []}, {"foliensatz": "", "figuren_gesperrt": []},
             {"foliensatz": "erklaer_kurz", "figuren_gesperrt": []}, {"nicht_lesbar": True})


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    for name in ("WERKBANK_ERKLAER", "WERKBANK_FIGUR", "WERKBANK_ERKLAER_MARKEN", "WERKBANK_STIMME_NUR_LOKAL",
                 "WERKBANK_STIMME", "WERKBANK_ORDNER_AUS_SETUP"):
        monkeypatch.delenv(name, raising=False)


def _werk(eingabe, setup):
    w = werk(eingabe=dict(eingabe))
    if setup != "fehlt":
        w["setup"] = setup
    return w


def _heute(eingabe, env: str) -> bool:
    """So entschied erklaer_an bis heute: Auftrag oder Rechner."""
    return eingabe.get("stil") == "erklaer" or env.strip() == "1"


@pytest.mark.parametrize("setup", OHNE_WAHL)
@pytest.mark.parametrize("eingabe", [ERKLAER, OHNE_STIL])
@pytest.mark.parametrize("env", ["", "1", "0"])
def test_ohne_wahl_der_marke_wie_bisher(monkeypatch, setup, eingabe, env):
    monkeypatch.setenv("WERKBANK_ERKLAER", env)
    assert wa.erklaer_an(_werk(eingabe, setup)) is _heute(eingabe, env)


@pytest.mark.parametrize("eingabe", [ERKLAER, OHNE_STIL])
@pytest.mark.parametrize("env", ["", "1"])
def test_marke_erklaer_schaltet_ein(monkeypatch, eingabe, env):
    monkeypatch.setenv("WERKBANK_ERKLAER", env)
    assert wa.erklaer_an(_werk(eingabe, {"foliensatz": "erklaer", "figuren_gesperrt": []})) is True


@pytest.mark.parametrize("env", ["", "1"])
def test_marke_standard_schaltet_aus_der_auftrag_wieder_ein(monkeypatch, env):
    monkeypatch.setenv("WERKBANK_ERKLAER", env)
    standard = {"foliensatz": "standard", "figuren_gesperrt": []}
    assert wa.erklaer_an(_werk(OHNE_STIL, standard)) is False          # Marke vor Rechner
    assert wa.erklaer_an(_werk(ERKLAER, standard)) is True             # Auftrag vor Marke


def test_kaputtes_werk_rahmen_aus():
    assert wa.erklaer_an({"eingabe": "kaputt", "setup": "kaputt"}) is False
    assert wa.erklaer_an(None) is False                                # noqa: wie bisher: wirft nie


def _api(eingabe, setup):
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    w = werk(szenen=[{**z, "stand": "text_ok"}], stand="text_ok", eingabe=dict(eingabe))
    if setup != "fehlt":
        w["setup"] = setup
    return SzenenApi([w], nehmen={AID_A: z})


def test_marke_erklaer_rendert_mit_rahmen(F):
    render = Render()
    api = _api(OHNE_STIL, {"foliensatz": "erklaer", "ohne_figur": True, "figuren_gesperrt": []})
    assert ein_durchlauf(api, personen=lambda: None, **{**F, "rendern": render}) == "clip"
    erklaer = render.aufrufe[0].szene["erklaer"]
    assert erklaer["titel"] == "Thema" and erklaer["figur"] is None              # Figur aus dem Setup: keine


def test_marke_standard_rendert_ohne_rahmen(F, monkeypatch):
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    render = Render()
    api = _api(OHNE_STIL, {"foliensatz": "standard", "figuren_gesperrt": []})
    assert ein_durchlauf(api, personen=lambda: None, **{**F, "rendern": render}) == "clip"
    assert "erklaer" not in render.aufrufe[0].szene


@pytest.mark.parametrize("setup", OHNE_WAHL[:4])
def test_ohne_wahl_rendert_wie_bisher(F, monkeypatch, setup):
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    render = Render()
    api = _api(OHNE_STIL, setup)
    assert ein_durchlauf(api, personen=lambda: None, figur_felder=lambda w, b, c: {},
                         **{**F, "rendern": render}) == "clip"
    assert "erklaer" in render.aufrufe[0].szene
