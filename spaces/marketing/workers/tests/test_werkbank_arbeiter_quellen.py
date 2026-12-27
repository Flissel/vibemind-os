"""Werkbank-Arbeiter: die Quellenzeile geht nur bei belege = quelle_nennen an den Render (27.12.2026). Sie entsteht beim
Rendern aus den gespeicherten Belegen; an der Szene, am Bildplan und an den Aufrufen der API aendert sie nichts."""
from __future__ import annotations

import copy
import logging

import pytest

from spaces.marketing.claw import stilprofil, video_quellen
from spaces.marketing.claw.markenprofil import Profil
from spaces.marketing.claw.video_steuerung import BUENDEL, GRUNDSATZ
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_A, BILD, SATZ, F, FakeApi, Fragen,  # noqa: F401
                                                                    rendern_fake, werk, zeile)
from spaces.marketing.workers.werkbank_arbeiter import ein_durchlauf

NENNEN = {"video_belege": "quelle_nennen"}
BELEGE = [{"aussage": "Teams sparen 30 % Zeit.", "quelle": "Marke.md"},
          {"aussage": "Drei Übungen genügen.", "quelle": "Schulungen/Leitlinie 2024.pdf"}]


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    for name in ("WERKBANK_ERKLAER", "WERKBANK_ERKLAER_MARKEN", stilprofil.ENV):
        monkeypatch.delenv(name, raising=False)


def _rendern(F, werte=None, belege=BELEGE, konzept=None):
    """(gerenderte Szene, gespeicherte Zeile, API) eines Durchlaufs, der eine Szene erzeugt."""
    gesehen = []

    def rendern(szene, gesprochen, marke, ordner, ziel):
        gesehen.append(copy.deepcopy(szene))
        return rendern_fake(szene, gesprochen, marke, ordner, ziel)

    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=copy.deepcopy(BILD), belege=copy.deepcopy(belege))
    eingabe = {"thema": "Thema", "beschreibung": "Text", **({"konzept": konzept} if konzept else {})}
    api = FakeApi([werk(szenen=[z], stand="text_ok", eingabe=eingabe)], nehmen={AID_A: z})
    profil = Profil(werte=dict(werte or {}), abschnitte={})
    assert ein_durchlauf(api, fragen=Fragen(), marken_profil=lambda mandant, name: profil,
                         **{**F, "rendern": rendern}) == "clip"
    return gesehen[0], z, api


@pytest.mark.parametrize("werte,konzept", [
    (NENNEN, None), ({"video_buendel": "fortbildung"}, None),
    ({}, {"name": "Reihe 1", "steuerung": dict(BUENDEL["fortbildung"])})])
def test_bei_quelle_nennen_bekommt_der_render_die_zeile(F, werte, konzept):
    szene, _, _ = _rendern(F, werte, konzept=konzept)
    assert szene["quellenzeile"] == "Quelle: Leitlinie 2024"


@pytest.mark.parametrize("werte,konzept", [
    ({}, None), ({"video_ton": "locker"}, None), ({"video_belege": "unterlagen"}, None),
    ({"video_belege": "alle"}, None), ({"video_buendel": "bisher"}, None),
    (NENNEN, {"name": "Reihe 1", "steuerung": dict(GRUNDSATZ)})])     # das Konzept schlaegt die Marke
def test_sonst_bekommt_der_render_dieselbe_szene_wie_bisher(F, werte, konzept):
    szene, z, _ = _rendern(F, werte, konzept=konzept)
    assert "quellenzeile" not in szene
    assert szene == {**z, "variante": szene["variante"]}


@pytest.mark.parametrize("belege", [None, [], BELEGE[:1], [{"aussage": "x", "quelle": "auftrag"}], "kaputt", [None, 5]])
def test_ohne_nennbare_quelle_kein_feld(F, belege):
    assert "quellenzeile" not in _rendern(F, NENNEN, belege=belege)[0]


def test_die_zeile_steht_nur_an_der_gerenderten_szene(F):
    szene, z, api = _rendern(F, NENNEN)
    ohne = {k: w for k, w in szene.items() if k != "quellenzeile"}
    assert ohne == {**z, "variante": szene["variante"]}               # Bildplan, Text und Belege wie gespeichert
    assert z["bild"] == BILD and "quellenzeile" not in z and "Quelle: " not in repr(api.log)


def test_ein_fehler_kostet_nur_die_zeile(F, monkeypatch, caplog):
    def kaputt(belege):
        raise RuntimeError("Leitlinie 2024")
    monkeypatch.setattr(video_quellen, "quellenzeile", kaputt)
    with caplog.at_level(logging.WARNING, logger="werkbank_arbeiter"):
        szene, _, api = _rendern(F, NENNEN)
    assert "quellenzeile" not in szene and api.zaehlt("szene_clip") == 1
    assert "RuntimeError" in caplog.text and "Leitlinie" not in caplog.text


def test_reel_bekommt_keine_zeile():
    """Festlegung 13: der Text eines Reels kommt woertlich aus seinem Konzept, auch mit Vorgaben der Marke."""
    c = wa._Lauf(FakeApi(), fragen=None, kontext=None, sprechen=None, rendern=None, fertigstellen=None, warte=None,
                 marke=None, ordner=None, brief=None, jetzt=lambda: 0.0, heute=None,
                 marken_profil=lambda mandant, name: Profil(werte=dict(NENNEN), abschnitte={}))
    reel = werk(eingabe={"kurzvideo": {"szenen": []}})
    assert wa._ist_reel(reel) and wa._quellenzeile(c, reel, {"belege": BELEGE}) == ""
    assert wa._quellenzeile(c, werk(aid="b" * 36), {"belege": BELEGE}) == "Quelle: Leitlinie 2024"
