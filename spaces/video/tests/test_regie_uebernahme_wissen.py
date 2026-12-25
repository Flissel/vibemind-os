"""Pruefung, Fund 11: Was die Uebernahme im Wissen liest oder schreibt, liegt wirklich darunter, ohne Verknuepfung
oder Junction auf dem Weg."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from spaces.video.regie.uebernahme.wissen import WissenUnsicher, im_wissen, umweg


def _junction(link: Path, ziel: Path) -> None:
    try:
        import _winapi
    except ImportError:
        pytest.skip("Junctions gibt es nur unter Windows")
    ziel.mkdir(parents=True, exist_ok=True)
    try:
        _winapi.CreateJunction(str(ziel), str(link))
    except OSError as fehler:
        pytest.skip(f"Junction nicht anlegbar ({type(fehler).__name__})")


def test_gewoehnlicher_weg(tmp_path: Path) -> None:
    wissen = tmp_path / "wissen"
    (wissen / "Vorbilder" / "Auswahl").mkdir(parents=True)
    assert im_wissen(wissen, "Vorbilder", "Auswahl") == wissen / "Vorbilder" / "Auswahl"
    assert im_wissen(wissen, "Bauanleitungen", "Vorbild-muster-2.md") == wissen / "Bauanleitungen" / "Vorbild-muster-2.md"


def test_junction_auf_dem_weg(tmp_path: Path) -> None:
    wissen = tmp_path / "wissen"
    wissen.mkdir()
    _junction(wissen / "Vorbilder", tmp_path / "draussen")
    (tmp_path / "draussen" / "Auswahl").mkdir()
    assert umweg(wissen / "Vorbilder")
    with pytest.raises(WissenUnsicher):
        im_wissen(wissen, "Vorbilder", "Auswahl")
    with pytest.raises(WissenUnsicher):
        im_wissen(wissen, "Vorbilder")


def test_junction_innerhalb_des_wissens_auch_verboten(tmp_path: Path) -> None:
    wissen = tmp_path / "wissen"
    (wissen / "echt").mkdir(parents=True)
    _junction(wissen / "Bauanleitungen", wissen / "echt")
    with pytest.raises(WissenUnsicher):
        im_wissen(wissen, "Bauanleitungen", "Vorbild-muster-2.md")


def test_dateiverknuepfung(tmp_path: Path) -> None:
    wissen = tmp_path / "wissen"
    (wissen / "Vorbilder").mkdir(parents=True)
    ziel = tmp_path / "geheim.md"
    ziel.write_text("x", encoding="utf-8")
    try:
        os.symlink(ziel, wissen / "Vorbilder" / "Uebernahme-Stand.md")
    except OSError:
        pytest.skip("Verknuepfungen brauchen hier Rechte")
    with pytest.raises(WissenUnsicher):
        im_wissen(wissen, "Vorbilder", "Uebernahme-Stand.md")


@pytest.mark.parametrize("teil", ["..", ".", "", "a/b", "a\\b", "C:", "x\x00"])
def test_nur_einfache_namen(tmp_path: Path, teil: str) -> None:
    (tmp_path / "wissen").mkdir()
    with pytest.raises(WissenUnsicher):
        im_wissen(tmp_path / "wissen", teil)


def test_ohne_wurzel(tmp_path: Path) -> None:
    with pytest.raises(WissenUnsicher):
        im_wissen(tmp_path / "fehlt", "Vorbilder")
