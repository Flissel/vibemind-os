"""Tests der zwei Seiten: Auslieferung, nichts von aussen, nichts als HTML, kein Feld fuer Prozent."""
from __future__ import annotations

import re
import warnings

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.dienst import WEB
from spaces.portfolio.tests.vorschau import vorschau_app

DATEIEN = ("portfolio.html", "projekt.html", "portfolio.js", "projekt.js", "stil.css")


@pytest.fixture
def v():
    return TestClient(vorschau_app())


def test_seiten_werden_ausgeliefert(v):
    assert "Portfolio" in v.get("/").text and v.get("/projekt").status_code == 200
    for d in DATEIEN:
        assert v.get(f"/web/{d}").status_code == 200
    for weg in ("/web/../dienst.py", "/web/gibtsnicht.js", "/web/%2e%2e/dienst.py"):
        assert v.get(weg).status_code == 404


@pytest.mark.parametrize("pfad, art", [
    ("/", "text/html"), ("/projekt", "text/html"), ("/web/portfolio.html", "text/html"),
    ("/web/projekt.html", "text/html"), ("/web/portfolio.js", "text/javascript"),
    ("/web/projekt.js", "text/javascript"), ("/web/stil.css", "text/css"),
])
def test_auslieferung_mit_art_und_koepfen(v, pfad, art):
    antwort = v.get(pfad)
    assert antwort.headers["content-type"].startswith(art)
    richtlinie = antwort.headers["content-security-policy"]
    assert "default-src 'self'" in richtlinie and "frame-ancestors 'none'" in richtlinie
    assert "unsafe" not in richtlinie
    assert antwort.headers["x-content-type-options"] == "nosniff"


def test_nicht_gefunden_antwortet_mit_fehler(v):
    antwort = v.get("/web/gibtsnicht.js")
    assert set(antwort.json()) == {"fehler"}


def test_nichts_wird_von_aussen_geladen_und_nichts_als_html_eingesetzt():
    for d in DATEIEN:
        text = (WEB / d).read_text(encoding="utf-8")
        assert not re.search(r"https?://|//[a-z0-9.-]+\.[a-z]{2,}/", text), d
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", text), d


def test_kein_eingabefeld_fuer_prozent():
    for d in ("portfolio.html", "projekt.html", "portfolio.js", "projekt.js"):
        text = (WEB / d).read_text(encoding="utf-8")
        assert not re.search(r"""name=["']?(prozent|fortschritt)|["'](prozent|fortschritt)["']\s*:""", text), d


def test_hinweis_auf_vorschau_steht_im_kopf(v):
    assert "Der Umschalter ist kein Schutz." in v.get("/").text


@pytest.mark.parametrize("name", ["portfolio", "projekt"])
def test_seiten_ohne_eingebettetes_skript_oder_stil(name):
    text = (WEB / f"{name}.html").read_text(encoding="utf-8")
    assert re.findall(r"<script[^>]*>", text) == [f'<script src="/web/{name}.js">']
    assert "<style" not in text and " style=" not in text and not re.search(r"\son\w+=", text)


@pytest.mark.parametrize("name", ["portfolio", "projekt"])
def test_jede_kennung_im_skript_gibt_es_auf_der_seite(name):
    seite = (WEB / f"{name}.html").read_text(encoding="utf-8")
    skript = (WEB / f"{name}.js").read_text(encoding="utf-8")
    vorhanden = set(re.findall(r'id="([\w-]+)"', seite))
    benutzt = set(re.findall(r'\$\("([\w-]+)"\)', skript))
    assert benutzt and benutzt <= vorhanden, benutzt - vorhanden


def test_jeder_weg_im_skript_ist_ein_weg_der_vorschau():
    wege = {r.path for r in vorschau_app().routes}
    for name in ("portfolio.js", "projekt.js"):
        skript = (WEB / name).read_text(encoding="utf-8")
        anfaenge = set(re.findall(r'"(/(?:v1|vorschau)/[a-z/-]*)"', skript))
        assert anfaenge, name
        for anfang in anfaenge:
            assert any(weg.startswith(anfang.rstrip("/")) for weg in wege), (name, anfang)


def test_daten_nur_als_text():
    for name in ("portfolio.js", "projekt.js"):
        skript = (WEB / name).read_text(encoding="utf-8")
        assert "setAttribute(" not in skript and ".style" not in skript, name
