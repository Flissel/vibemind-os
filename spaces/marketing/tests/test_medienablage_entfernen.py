"""Marketing, Loeschen von Reels und Folgen: Dateien eines geloeschten Auftrags aus der Medienablage entfernen
(api/medienablage.py, `entfernen`). Nur erfundene Dateien unter tmp_path."""
from __future__ import annotations

import logging
import os

import pytest

from spaces.marketing.api import medienablage

REEL = "vid-0123abcd-probe.mp4"
POSTER = "vid-0123abcd-probe.jpg"
FOLGE = "pod-0123abcd-probe.mp3"


@pytest.fixture
def ordner(tmp_path, monkeypatch):
    laeden, eigen = tmp_path / "laeden", tmp_path / "eigen"
    laeden.mkdir()
    (eigen / "alpha").mkdir(parents=True)
    monkeypatch.setenv(medienablage.LAEDEN_ENV, str(laeden))
    monkeypatch.setenv(medienablage.ENV, str(eigen))
    monkeypatch.delenv("MARKETING_MEDIEN_ORDNER", raising=False)
    return laeden, eigen


def _anlegen(*pfade):
    for p in pfade:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"probe")


def test_entfernen_aus_beiden_ablagen(ordner):
    laeden, eigen = ordner
    _anlegen(laeden / REEL, eigen / "alpha" / REEL)
    assert medienablage.entfernen("alpha", REEL, True) == 2
    assert not (laeden / REEL).exists() and not (eigen / "alpha" / REEL).exists()


def test_entfernen_ohne_laeden_laesst_die_datei_fuer_sales(ordner):
    laeden, eigen = ordner
    _anlegen(laeden / POSTER, eigen / "alpha" / POSTER)
    assert medienablage.entfernen("alpha", POSTER, False) == 1
    assert (laeden / POSTER).is_file() and not (eigen / "alpha" / POSTER).exists()


@pytest.mark.parametrize("name", ["../x.mp4", "foto.png", REEL + "/.."])
def test_entfernen_ungueltiger_name(ordner, name):
    laeden, eigen = ordner
    _anlegen(laeden / REEL, eigen / "alpha" / REEL, eigen / "x.mp4")
    assert medienablage.entfernen("alpha", name, True) == 0
    assert (laeden / REEL).is_file() and (eigen / "alpha" / REEL).is_file() and (eigen / "x.mp4").is_file()


@pytest.mark.parametrize("firma", ["../alpha", "Alpha", "", None])
def test_entfernen_ungueltige_firma(ordner, firma):
    laeden, eigen = ordner
    _anlegen(laeden / FOLGE, eigen / "alpha" / FOLGE)
    assert medienablage.entfernen(firma, FOLGE, True) == 0
    assert (laeden / FOLGE).is_file() and (eigen / "alpha" / FOLGE).is_file()


def test_entfernen_fehlende_datei_ist_kein_fehler(ordner):
    assert medienablage.entfernen("alpha", FOLGE, True) == 0


def test_entfernen_laesst_die_datei_einer_anderen_firma(ordner):
    laeden, eigen = ordner
    _anlegen(eigen / "alpha" / REEL, eigen / "beta" / REEL)
    assert medienablage.entfernen("alpha", REEL, False) == 1
    assert (eigen / "beta" / REEL).is_file() and not (eigen / "alpha" / REEL).exists()
    assert medienablage.entfernen("gamma", REEL, False) == 0
    assert (eigen / "beta" / REEL).is_file()


def test_entfernen_oserror_wird_geloggt_nicht_geworfen(ordner, monkeypatch, caplog):
    laeden, eigen = ordner
    _anlegen(laeden / REEL, eigen / "alpha" / REEL)

    def wirft(pfad):
        raise PermissionError(13, "verweigert", str(pfad))
    monkeypatch.setattr(medienablage.os, "remove", wirft)
    with caplog.at_level(logging.WARNING, logger=medienablage.__name__):
        assert medienablage.entfernen("alpha", REEL, True) == 0
    assert (laeden / REEL).is_file() and (eigen / "alpha" / REEL).is_file()
    texte = [r.getMessage() for r in caplog.records]
    assert texte and all(REEL in t and "PermissionError" in t for t in texte)
    assert not any(str(laeden) in t or str(eigen) in t for t in texte)


def test_entfernen_ohne_beide_ablagen(ordner, monkeypatch):
    laeden, eigen = ordner
    _anlegen(laeden / REEL, eigen / "alpha" / REEL)
    monkeypatch.delenv(medienablage.ENV)
    monkeypatch.delenv(medienablage.LAEDEN_ENV)
    assert medienablage.entfernen("alpha", REEL, True) == 0
    assert (laeden / REEL).is_file() and (eigen / "alpha" / REEL).is_file()


def test_entfernen_legt_keinen_firmenordner_an(ordner):
    laeden, eigen = ordner
    _anlegen(laeden / REEL)
    assert medienablage.entfernen("beta", REEL, False) == 0
    assert not (eigen / "beta").exists()
    assert medienablage.entfernen("beta", REEL, True) == 1
    assert not (eigen / "beta").exists() and not (laeden / REEL).exists()


def test_entfernen_laesst_ordner_mit_dateinamen_stehen(ordner):
    # ein Ordner, der wie eine gueltige Datei heisst, ist keine Datei: bleibt stehen, zaehlt 0
    laeden, eigen = ordner
    for o in (laeden / REEL, eigen / "alpha" / REEL):
        o.mkdir()
        (o / "drin.txt").write_bytes(b"probe")
    assert medienablage.entfernen("alpha", REEL, True) == 0
    assert (laeden / REEL / "drin.txt").is_file() and (eigen / "alpha" / REEL / "drin.txt").is_file()


def test_entfernen_laesst_link_mit_dateinamen_stehen(ordner, tmp_path):
    # ein Link mit gueltigem Namen wird nicht entfernt, sein Ziel auch nicht
    laeden, eigen = ordner
    ziel = tmp_path / "ziel.mp4"
    ziel.write_bytes(b"probe")
    try:
        os.symlink(ziel, laeden / REEL)
        os.symlink(ziel, eigen / "alpha" / REEL)
    except (OSError, NotImplementedError) as f:
        pytest.skip(f"Links lassen sich hier nicht anlegen ({type(f).__name__})")
    assert medienablage.entfernen("alpha", REEL, True) == 0
    assert (laeden / REEL).is_symlink() and (eigen / "alpha" / REEL).is_symlink() and ziel.is_file()
