"""Werkbank-Arbeiter: die Figur am Clip (Video-Setup-Anschluss, Plan 2026-12-16, Teil 5, F15).

Direkt nach der Meldung des Clips (szene_clip) meldet der Arbeiter, mit welcher Figur der Clip gebaut wurde
(api.clip_figur -> video_clip_figur_setzen): die Figur des Rahmens, wenn der Clip sie zeigt, sonst None. Das schreibt
nur eine Spalte und aendert an keinem Video etwas. Scheitert die Meldung oder kennt die API sie nicht, bleibt die
Szene fertig; die Logzeile kommt einmal je Fehlerart."""
from __future__ import annotations

import logging

import pytest

from spaces.marketing.workers.tests.test_werkbank_arbeiter import F, sprechen_fake  # noqa: F401
from spaces.marketing.workers.tests.test_werkbank_arbeiter_figur import ERKLAER, Render, SzenenApi, _api
from spaces.marketing.workers.werkbank_arbeiter import ein_durchlauf

OHNE_STIL = {"thema": "Thema", "beschreibung": "Text"}


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    for name in ("WERKBANK_ERKLAER", "WERKBANK_FIGUR", "WERKBANK_ERKLAER_MARKEN", "WERKBANK_LIPPEN_URL",
                 "WERKBANK_STIMME_NUR_LOKAL", "WERKBANK_STIMME", "WERKBANK_ORDNER_AUS_SETUP", "WERKBANK_FIGUR_FEHLT"):
        monkeypatch.delenv(name, raising=False)


class ClipFigurApi(SzenenApi):
    antwort: object = True

    def clip_figur(self, sid, variante, figur):
        self._("clip_figur", sid=sid, variante=variante, figur=figur)
        if isinstance(self.antwort, Exception):
            raise self.antwort
        return self.antwort


def _mit_meldung(api: SzenenApi) -> ClipFigurApi:
    api.__class__ = ClipFigurApi
    return api


def _reihenfolge(api) -> list[str]:
    return [n for n, _ in api.log if n in ("szene_clip", "clip_figur", "selbst")]


def test_figur_des_rahmens_am_clip(F):
    api, render = _mit_meldung(_api(eingabe=ERKLAER)), Render()        # Rahmen an, Figur tux aus dem Repository
    assert ein_durchlauf(api, personen=lambda: None, **{**F, "rendern": render}) == "clip"
    assert render.aufrufe[0].szene["erklaer"]["figur"] == "tux"
    clip = api.rufe("szene_clip")[0]
    assert api.rufe("clip_figur") == [{"sid": clip["sid"], "variante": clip["variante"], "figur": "tux"}]
    folge = _reihenfolge(api)
    assert folge[folge.index("szene_clip"):] == ["szene_clip", "clip_figur", "selbst"]   # direkt nach dem Clip


def test_ohne_rahmen_keine_figur(F):
    api, render = _mit_meldung(_api(eingabe=OHNE_STIL)), Render()
    assert ein_durchlauf(api, personen=lambda: None, **{**F, "rendern": render}) == "clip"
    assert [a["figur"] for a in api.rufe("clip_figur")] == [None]


def test_figur_ohne_bilder_zaehlt_nicht(F, monkeypatch):
    """Zeigt der Clip die Figur nicht (keine Bilder, video_slides.figur_von), wird None gemeldet."""
    monkeypatch.setenv("WERKBANK_FIGUR", "gibt_es_nicht")
    api, render = _mit_meldung(_api(eingabe=ERKLAER)), Render()
    assert ein_durchlauf(api, personen=lambda: None, **{**F, "rendern": render}) == "clip"
    assert [a["figur"] for a in api.rufe("clip_figur")] == [None]


def test_alte_api_ohne_meldung_bleibt_fertig(F, caplog):
    api, render = _api(eingabe=ERKLAER), Render()                     # SzenenApi kennt clip_figur nicht
    with caplog.at_level(logging.WARNING):
        assert ein_durchlauf(api, personen=lambda: None, **{**F, "rendern": render}) == "clip"
    assert api.rufe("selbst") and not api.rufe("szene_fehler")


@pytest.mark.parametrize("antwort", [False, OSError("weg"), None])
def test_gescheiterte_meldung_bleibt_fertig_und_loggt_einmal(F, caplog, antwort):
    api = _mit_meldung(_api(eingabe=ERKLAER))
    api.antwort = antwort
    frisch = _api(eingabe=ERKLAER)
    with caplog.at_level(logging.WARNING):
        for _ in range(2):                                            # dieselbe Szene noch einmal (neue Variante)
            api.werke, api.nehmen = [dict(frisch.werke[0], szenen=[dict(frisch.werke[0]["szenen"][0])])], dict(
                frisch.nehmen)
            assert ein_durchlauf(api, personen=lambda: None, **{**F, "rendern": Render()}) == "clip"
    assert not api.rufe("szene_fehler") and len(api.rufe("clip_figur")) == 2
    assert caplog.text.count("Figur am Clip nicht gemeldet") == 1
    assert "tux" not in caplog.text                                   # nie Kennung oder Name einer Figur im Log
