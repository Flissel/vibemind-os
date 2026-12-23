"""Pfadpruefung: Kennungen, sichere Pfadteile, Dateien ohne Verknuepfungen."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from spaces.entwurf.pfade import INHALTSTYPEN, KENNUNG, datei_im_ordner, endung, neue_kennung, teile, versteckt


@pytest.mark.parametrize("pfad", [
    "", "/a.html", "../a.html", "a/../b.html", "a//b.html", "./a.html", "a\\b.html",
    "C:/a.html", "a:b.html", "a\x00.html", "a\n.html", "con.html", "NUL", "aux.css", "a./b.html",
    "a /b.html", "x" * 300 + ".html",
])
def test_unsichere_pfade_werden_abgelehnt(pfad):
    assert teile(pfad) is None


@pytest.mark.parametrize("pfad", [
    ".", "..", "a/", "a.html.", "a.html ", "\\\\server\\a.html", "a.html:strom",
    "a\x7f.html", "a\x85.html", "a\ud800.html",
    "a?.html", "a*.html", 'a".html', "a<b.html", "a>b.html", "a|b.html",
])
def test_weitere_unsichere_pfade(pfad):
    assert teile(pfad) is None


@pytest.mark.parametrize("name", [
    "CON", "Prn.txt", "nul.tar.gz", "com1.js", "LPT9.html", "com¹.html", "lpt³", "conin$", "CONOUT$.css",
    "con .html",
])
def test_geraetenamen_in_jedem_teil(name):
    assert teile(name) is None
    assert teile(f"seiten/{name}") is None
    assert teile(f"{name}/index.html") is None


@pytest.mark.parametrize("pfad", [
    ".env", ".env.json", ".claude/settings.json", "css/.alt/a.css", "a/.b.html", "..a.html", ".git/a:b",
])
def test_versteckte_pfade_werden_abgelehnt(pfad):
    assert versteckt(pfad)
    assert teile(pfad) is None


@pytest.mark.parametrize("pfad", ["", "a.html", "a.b/c.d.html", "../a.html", "./a.html", "a/../b.html", "..", "a/"])
def test_nicht_versteckt(pfad):
    assert not versteckt(pfad)


@pytest.mark.parametrize("pfad", ["console.html", "com.html", "com10.html", "lpt.css", "nullen/aux1.js", "a.con"])
def test_aehnliche_namen_sind_keine_geraete(pfad):
    assert teile(pfad) == tuple(pfad.split("/"))


def test_viele_kurze_teile_werden_zusammen_zu_lang():
    assert teile("ab/" * 100 + "a.html") is None


def test_guter_pfad():
    assert teile("seiten/über uns.html") == ("seiten", "über uns.html")


def test_endung_wird_nicht_geprueft():
    assert teile("README") == ("README",)
    assert teile("src/app.ts") == ("src", "app.ts")


@pytest.mark.parametrize("pfad, erwartet", [
    ("index.html", ".html"), ("a/LOGO.PNG", ".png"), ("a.b/lies", ""), ("a.tar.css", ".css"),
])
def test_endung(pfad, erwartet):
    assert endung(teile(pfad)) == erwartet


def test_endung_ohne_teile():
    assert endung(()) == ""


def test_kennung_ohne_zeilenende():
    assert KENNUNG.fullmatch("a" * 16 + "\n") is None


def test_neue_kennungen_passen_und_sind_verschieden():
    kennungen = {neue_kennung() for _ in range(200)}
    assert len(kennungen) == 200
    assert all(KENNUNG.fullmatch(k) for k in kennungen)


def test_genau_neun_endungen():
    assert set(INHALTSTYPEN) == {".html", ".css", ".js", ".json", ".svg", ".png", ".jpg", ".webp", ".woff2"}


def test_datei_im_ordner(tmp_path):
    (tmp_path / "css").mkdir()
    datei = tmp_path / "css" / "a.css"
    datei.write_bytes(b"a{}")
    assert datei_im_ordner(tmp_path, ("css", "a.css")) == datei


def test_ordner_und_fehlendes_sind_keine_datei(tmp_path):
    (tmp_path / "css").mkdir()
    (tmp_path / "a.css").write_bytes(b"")
    assert datei_im_ordner(tmp_path, ("css",)) is None
    assert datei_im_ordner(tmp_path, ()) is None
    assert datei_im_ordner(tmp_path, ("fehlt.html",)) is None
    assert datei_im_ordner(tmp_path, ("fehlt", "a.html")) is None
    assert datei_im_ordner(tmp_path, ("a.css", "b.css")) is None
    assert datei_im_ordner(tmp_path / "fehlt", ("a.html",)) is None


def test_ungepruefte_teile_fuehren_nicht_hinaus(tmp_path):
    ordner = tmp_path / "fassung-1"
    ordner.mkdir()
    fremd = tmp_path / "geheim.html"
    fremd.write_bytes(b"x")
    assert datei_im_ordner(ordner, ("..", "geheim.html")) is None
    assert datei_im_ordner(ordner, (str(fremd),)) is None
    assert datei_im_ordner(ordner, ("a\x00.html",)) is None


def _ordner_verknuepfen(ziel: Path, ort: Path) -> None:
    try:
        import _winapi
    except ImportError:
        _winapi = None
    try:
        if _winapi is not None:
            _winapi.CreateJunction(str(ziel), str(ort))
        else:
            os.symlink(ziel, ort, target_is_directory=True)
    except OSError as e:
        pytest.skip(f"Verknuepfung nicht moeglich: {e}")


@pytest.mark.parametrize("ziel_im_ordner", [False, True])
def test_verknuepfter_ordner_im_pfad(tmp_path, ziel_im_ordner):
    ordner = tmp_path / "fassung-1"
    ordner.mkdir()
    ziel = (ordner if ziel_im_ordner else tmp_path) / "echt"
    ziel.mkdir()
    (ziel / "a.html").write_bytes(b"x")
    _ordner_verknuepfen(ziel, ordner / "link")
    assert (ordner / "link" / "a.html").read_bytes() == b"x"
    assert datei_im_ordner(ordner, ("link", "a.html")) is None


def test_verknuepfte_datei(tmp_path):
    (tmp_path / "echt.html").write_bytes(b"x")
    try:
        os.symlink(tmp_path / "echt.html", tmp_path / "link.html")
    except OSError as e:
        pytest.skip(f"Verknuepfung nicht moeglich: {e}")
    assert datei_im_ordner(tmp_path, ("link.html",)) is None


def test_ordner_selbst_darf_hinter_einer_verknuepfung_liegen(tmp_path):
    echt = tmp_path / "echt"
    echt.mkdir()
    (echt / "a.html").write_bytes(b"x")
    _ordner_verknuepfen(echt, tmp_path / "daten")
    assert datei_im_ordner(tmp_path / "daten", ("a.html",)) == tmp_path / "daten" / "a.html"


def test_anderer_name_derselben_datei_gilt_nicht(tmp_path, monkeypatch):
    # So antwortet Windows auf einen Kurznamen: GEHEIM~1.CSS ist in Wahrheit geheimnisvoll.css2.
    (tmp_path / "GEHEIM~1.CSS").write_bytes(b"x")
    assert datei_im_ordner(tmp_path, ("GEHEIM~1.CSS",)) is not None
    echt = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda pfad, strict=False: (
        echt(pfad, strict).with_name("geheimnisvoll.css2") if pfad.name == "GEHEIM~1.CSS" else echt(pfad, strict)))
    assert datei_im_ordner(tmp_path, ("GEHEIM~1.CSS",)) is None


def test_gross_und_klein_entscheidet_das_dateisystem(tmp_path):
    (tmp_path / "Seiten").mkdir()
    (tmp_path / "Seiten" / "Über.html").write_bytes(b"x")
    erwartet = (tmp_path / "seiten").exists()
    assert (datei_im_ordner(tmp_path, ("sEITEN", "üBER.HTML")) is not None) == erwartet
