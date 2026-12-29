"""Stil, Motivschluessel und Bestelltext der bestellten Bilder eines Bildfilms."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from spaces.video.regie.werkzeuge import bildmotive, medien
from spaces.video.regie.werkzeuge.bildmotive import STIL_OHNE, Stil, auftrag, schluessel, stil_von
from spaces.video.regie.werkzeuge.mischung import bild_schluessel
from spaces.video.tests.regie_skill_hilfe import BILDSTIL

MOTIV = "A tidy workbench seen from the front"
STIL = Stil("werkstatt-hell", "Clean product photo, soft light.", ("people", "cables"), False)
SUMME, ANDERE = "a" * 64, "b" * 64


def test_stil_kommt_aus_den_vorgaben_sonst_gilt_der_rahmen_ohne_skill() -> None:
    vorgabe = BILDSTIL | {"verbote": ["Schrift im Bild", "Kabel"], "dunkel": True}
    assert stil_von({"bildstil": vorgabe}, "Rahmen") == Stil(
        "werkstatt-hell", BILDSTIL["bild_rahmen"], ("Schrift im Bild", "Kabel"), True)
    for ohne in ({}, {"bildstil": None}):
        assert stil_von(ohne, medien.BILD_STIL) == Stil(STIL_OHNE, medien.BILD_STIL, (), False)


def test_schluessel_folgt_der_formel() -> None:
    teile = ["bild2", bildmotive.einheitlich(MOTIV), "werkstatt-hell", SUMME, 0]
    assert schluessel(MOTIV, "werkstatt-hell", SUMME) == hashlib.sha256(json.dumps(teile).encode()).hexdigest()[:16]


def test_schluessel_haengt_an_motiv_stil_vorlage_und_dauer() -> None:
    alle = [schluessel(MOTIV, "hell", ""), schluessel(f"{MOTIV} again", "hell", ""), schluessel(MOTIV, "dunkel", ""),
            schluessel(MOTIV, "hell", SUMME), schluessel(MOTIV, "hell", ANDERE), schluessel(MOTIV, "hell", "", 5)]
    assert len(set(alle)) == len(alle) and all(len(wert) == 16 for wert in alle)


@pytest.mark.parametrize("gleich", [MOTIV.upper(), f"  {MOTIV.replace(' ', '   ')} ", f"{MOTIV}."],
                         ids=["gross", "leerzeichen", "punkt"])
def test_dasselbe_motiv_anders_geschrieben_kostet_nichts_neues(gleich: str) -> None:
    assert schluessel(gleich, "hell", SUMME) == schluessel(MOTIV, "hell", SUMME)


def test_schluessel_gleicht_nie_dem_des_folienfilms() -> None:
    assert schluessel(MOTIV, STIL_OHNE, "") != bild_schluessel({"motiv": MOTIV})


@pytest.mark.parametrize("vorlage", ["a" * 10, "A" * 64, "medien/vorlage.jpg", f"{SUMME}\n"])
def test_schluessel_nur_mit_einer_pruefsumme(vorlage: str) -> None:
    with pytest.raises(ValueError):
        schluessel(MOTIV, "hell", vorlage)


def test_der_bestelltext_entsteht_nur_aus_festen_teilen() -> None:
    rahmen = "Clean product photo, soft light. Avoid: people; cables."
    assert auftrag(MOTIV, STIL, "vorlage") == f"{MOTIV}. {rahmen} {bildmotive.OHNE_SCHRIFT}"
    assert auftrag(MOTIV, STIL, "mit_vorlage") == (
        f"{bildmotive.VORLAGE_SATZ} {MOTIV}. {rahmen} {bildmotive.OHNE_SCHRIFT}")
    assert auftrag(MOTIV, STIL, "bezug") == f"{bildmotive.BEZUG_SATZ} {MOTIV}. {bildmotive.OHNE_SCHRIFT}"


def test_ohne_verbote_steht_keines_im_bestelltext() -> None:
    text = auftrag(f"{MOTIV}.", dataclasses.replace(STIL, verbote=()), "vorlage")
    assert text == f"{MOTIV}. Clean product photo, soft light. {bildmotive.OHNE_SCHRIFT}"


def test_unbekannte_rolle_ergibt_keinen_bestelltext() -> None:
    with pytest.raises(ValueError):
        auftrag(MOTIV, STIL, "clip")


def test_kein_import_von_medien() -> None:
    code = ("import sys, spaces.video.regie.werkzeuge.bildmotive\n"
            "print('spaces.video.regie.werkzeuge.medien' in sys.modules)")
    lauf = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[3], capture_output=True,
                          text=True, timeout=60, check=True)
    assert lauf.stdout.strip() == "False"
