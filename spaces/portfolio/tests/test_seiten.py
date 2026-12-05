"""Tests der vier Seiten: Auslieferung, nichts von aussen, nichts als HTML, kein Feld fuer Prozent oder Rang."""
from __future__ import annotations

import re
import warnings

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.dienst import SEITEN, WEB
from spaces.portfolio.tests.vorschau import vorschau_app

SEITEN_NAMEN = ("portfolio", "projekt", "eingang", "rangfolge")
SKRIPTE = tuple(d for d in SEITEN if d.endswith(".js"))
HTML = tuple(d for d in SEITEN if d.endswith(".html"))
HELFER = ("el", "melden", "zeit", "datum", "fehlerMit", "ruf", "versuchen", "laden")
ART = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
VORFUEHRUNG = "Vorführung: Die Bewertung kommt hier von einer festen Regel, nicht vom Agenten."


def _text(datei: str) -> str:
    return (WEB / datei).read_text(encoding="utf-8")


@pytest.fixture
def v():
    return TestClient(vorschau_app())


def _koepfe_stimmen(antwort) -> None:
    richtlinie = antwort.headers["content-security-policy"]
    assert "default-src 'self'" in richtlinie and "frame-ancestors 'none'" in richtlinie
    assert "unsafe" not in richtlinie
    assert antwort.headers["x-content-type-options"] == "nosniff"


def test_seiten_werden_ausgeliefert(v):
    assert len(SEITEN) == 10
    assert set(SEITEN) == {f"{n}.html" for n in SEITEN_NAMEN} | {f"{n}.js" for n in SEITEN_NAMEN} | {
        "gemeinsam.js", "stil.css"}
    assert "Portfolio" in v.get("/").text
    for weg, datei in (("/", "portfolio.html"), ("/projekt", "projekt.html"), ("/eingang", "eingang.html"),
                       ("/rangfolge", "rangfolge.html")):
        antwort = v.get(weg)
        assert antwort.status_code == 200, weg
        assert antwort.headers["content-type"].startswith("text/html"), weg
        assert antwort.text == _text(datei), weg
        _koepfe_stimmen(antwort)
    for d in SEITEN:
        antwort = v.get(f"/web/{d}")
        assert antwort.status_code == 200, d
        assert antwort.headers["content-type"].startswith(ART[d[d.rindex("."):]]), d
        _koepfe_stimmen(antwort)
    for weg in ("/web/../dienst.py", "/web/gibtsnicht.js", "/web/%2e%2e/dienst.py", "/web/dienst_rang.py"):
        assert v.get(weg).status_code == 404


def test_nicht_gefunden_antwortet_mit_fehler(v):
    antwort = v.get("/web/gibtsnicht.js")
    assert set(antwort.json()) == {"fehler"}


@pytest.mark.parametrize("datei", sorted(SEITEN))
def test_nichts_von_aussen(datei):
    text = _text(datei)
    assert not re.search(r"https?://", text), datei
    assert not re.search(r"//[a-z0-9.-]+\.[a-z]{2,}/", text), datei
    assert not re.search(r"""(?:src|href|action)\s*=\s*["']?//|url\(\s*["']?//|@import|["'`]//""", text), datei


@pytest.mark.parametrize("datei", SKRIPTE)
def test_nichts_als_html(datei):
    text = _text(datei)
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", text), datei
    assert "setAttribute(" not in text and ".style" not in text, datei


def test_helfer_stehen_nur_einmal():
    for name in HELFER:
        fundorte = [d for d in SKRIPTE if f"function {name}(" in _text(d)]
        assert fundorte == ["gemeinsam.js"], (name, fundorte)
    gemeinsam = _text("gemeinsam.js")
    rueckgabe = gemeinsam[gemeinsam.rindex("return {"):]
    for name in HELFER:
        assert re.search(rf"\b{name}\b", rueckgabe), name


@pytest.mark.parametrize("name", SEITEN_NAMEN)
def test_jede_seite_laedt_gemeinsam_zuerst(name):
    text = _text(f"{name}.html")
    assert re.findall(r"<script[^>]*>", text) == ['<script src="/web/gemeinsam.js">', f'<script src="/web/{name}.js">']
    assert "<style" not in text and " style=" not in text and not re.search(r"\son\w+=", text)


@pytest.mark.parametrize("datei", [d for d in SEITEN if d.endswith((".html", ".js"))])
def test_kein_feld_fuer_prozent_oder_rang(datei):
    text = _text(datei)
    assert not re.search(r"""\b(?:name|id)\s*[=:]\s*["']?(?:prozent|rang|empfehlung|fortschritt)\b""", text), datei
    assert not re.search(r"""["'](?:prozent|fortschritt|rang|empfehlung)["']\s*:""", text), datei


@pytest.mark.parametrize("name", SEITEN_NAMEN)
def test_navigation_auf_allen_seiten(name):
    text = _text(f"{name}.html")
    for ziel in ("/", "/eingang", "/rangfolge"):
        assert f'href="{ziel}"' in text, (name, ziel)


def test_hinweis_auf_die_vorfuehrung():
    assert VORFUEHRUNG in _text("eingang.js")


def test_ueberbucht_steht_als_wort_da():
    text = _text("rangfolge.js")
    assert "überbucht" in text and "nicht gepflegt" in text


@pytest.mark.parametrize("weg", ["/", "/projekt", "/eingang", "/rangfolge"])
def test_hinweis_auf_vorschau_und_umschalter_auf_jeder_seite(v, weg):
    text = v.get(weg).text
    assert "Der Umschalter ist kein Schutz." in text
    assert 'id="sicht-als"' in text and 'id="sicht-als-feld"' in text


@pytest.mark.parametrize("name", SEITEN_NAMEN)
def test_jede_kennung_im_skript_gibt_es_auf_der_seite(name):
    seite = _text(f"{name}.html")
    vorhanden = set(re.findall(r'id="([\w-]+)"', seite))
    for skript in (f"{name}.js", "gemeinsam.js"):
        benutzt = set(re.findall(r'\$\("([\w-]+)"\)', _text(skript)))
        assert benutzt and benutzt <= vorhanden, (skript, benutzt - vorhanden)


def test_jeder_weg_im_skript_ist_ein_weg_der_vorschau():
    wege = {r.path for r in vorschau_app().routes}
    for name in SKRIPTE:
        skript = _text(name)
        anfaenge = set(re.findall(r'"(/(?:v1|vorschau)/[a-z/-]*)"', skript))
        assert anfaenge, name
        for anfang in anfaenge:
            assert any(weg.startswith(anfang.rstrip("/")) for weg in wege), (name, anfang)
