"""Regelblatt der Stufe 2 an die Regie gebunden (Nacharbeit 6).

Die Folienregeln im Regelblatt sind von Hand geschrieben. Hier steht fest, dass jede genannte Regel wirklich in
``stil.bauplan_pruefen`` greift: Ein Bauplan, der sie verletzt, faellt durch; das unveraenderte Muster besteht. Ohne
Aenderung an ``skills/``: geprueft wird nur, was die Regie schon kann.
"""
from __future__ import annotations

import copy
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import uebernahme_hilfen as hilfen  # noqa: E402

from spaces.video.regie.skills import grenzen as regie  # noqa: E402
from spaces.video.regie.skills import stil  # noqa: E402
from spaces.video.regie.uebernahme.regelblatt import regelblatt  # noqa: E402


def _bauplan() -> dict:
    return copy.deepcopy(hilfen.muster_stil()["bauplan"])


def _gleiche_folie(b: dict) -> None:                     # B3
    b["szenen"][1]["folien"] = ["zitat", "zitat"]


def _folge_wie_davor(b: dict) -> None:                   # B4
    b["szenen"][1]["folien"] = list(b["szenen"][0]["folien"])


def _clip_ohne_titel(b: dict) -> None:                   # B7
    b["szenen"][2]["bildart"] = "clip"
    b["szenen"][2]["folien"] = ["agenda", "titel"]


def _ausgaenge_zu_frueh(b: dict) -> None:                # B8
    b["szenen"][3]["folien"] = ["ausgaenge", "stichpunkte"]


def _ausgaenge_nicht_zuletzt(b: dict) -> None:           # B8, letzte Szene, aber nicht letzte Folie
    b["szenen"][-1]["folien"] = ["ausgaenge", "titel"]


def _wenig_vielfalt(b: dict) -> None:                    # B5
    for n, platz in enumerate(b["szenen"]):
        platz["folien"] = ["titel", "zahl"] if n % 2 == 0 else ["zahl", "zitat"]


# (Kennung, Aenderung, Satz im Regelblatt, Teil des Fehlers der Regie)
REGELN: list[tuple[str, Callable[[dict], None], str, str]] = [
    ("zwei-verschiedene", _gleiche_folie, "mindestens zwei verschiedene", "mindestens zwei verschiedene Folien"),
    ("folge-wie-davor", _folge_wie_davor, "nie genau dieselbe Folienfolge wie die Szene davor",
     "dieselbe Folienfolge wie Szene"),
    ("clip-titel", _clip_ohne_titel, "bildart clip verlangt titel als erste Folie", "bildart clip verlangt titel"),
    ("ausgaenge-frueh", _ausgaenge_zu_frueh, "ausgaenge nur als letzte Folie der letzten Szene",
     "ausgaenge darf nur die letzte Folie"),
    ("ausgaenge-nicht-zuletzt", _ausgaenge_nicht_zuletzt, "ausgaenge nur als letzte Folie der letzten Szene",
     "ausgaenge darf nur die letzte Folie"),
    ("vielfalt", _wenig_vielfalt, f"mindestens {regie.VIELFALT_VORLAGEN} verschiedene Folien",
     "verlangt sind mindestens"),
]


def test_muster_besteht() -> None:
    assert stil.bauplan_pruefen(_bauplan()) == []


@pytest.mark.parametrize(("aendern", "satz", "fehler"), [r[1:] for r in REGELN], ids=[r[0] for r in REGELN])
def test_verletzte_regel_faellt_in_der_regie_durch(aendern: Callable[[dict], None], satz: str, fehler: str) -> None:
    assert satz in regelblatt()                             # die Regel steht im Blatt ...
    bauplan = _bauplan()
    aendern(bauplan)
    funde = stil.bauplan_pruefen(bauplan)                   # ... und genau diese Regel lehnt in der Regie ab
    assert len(funde) == 1 and fehler in funde[0], funde


def test_eingehaltene_regeln_bestehen() -> None:
    """Gegenprobe zu jeder Regel: ein Bauplan, der sie knapp einhaelt, besteht."""
    bauplan = _bauplan()
    bauplan["szenen"][2]["bildart"] = "clip"                 # clip mit titel zuerst
    bauplan["szenen"][2]["folien"] = ["titel", "agenda"]
    bauplan["szenen"][-1]["folien"] = ["zitat", "ausgaenge"]  # ausgaenge als allerletzte Folie
    assert stil.bauplan_pruefen(bauplan) == []


def test_namen_im_blatt_kennt_die_regie() -> None:
    assert "clip" in regie.BILDARTEN and {"titel", "ausgaenge"} <= set(regie.VORLAGEN)
