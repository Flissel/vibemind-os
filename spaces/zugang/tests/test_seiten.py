"""Tests der zwei Seiten: Auslieferung, Sicherheits-Koepfe, keine Fremd-Quellen."""
from __future__ import annotations

import re

import pytest

from spaces.zugang.dienst import WEB
from spaces.zugang.tests.hilfen import Welt

DATEIEN = ["verwaltung.html", "einladung.html", "verwaltung.js", "einladung.js", "stil.css"]


@pytest.fixture(scope="module")
def w() -> Welt:
    return Welt()


@pytest.mark.parametrize("pfad,art", [
    ("/verwaltung", "text/html"), ("/einladung", "text/html"), ("/web/verwaltung.js", "text/javascript"),
    ("/web/einladung.js", "text/javascript"), ("/web/stil.css", "text/css"),
])
def test_auslieferung_mit_koepfen(w, pfad, art):
    antwort = w.client.get(pfad)
    assert antwort.status_code == 200
    assert antwort.headers["content-type"].startswith(art)
    richtlinie = antwort.headers["content-security-policy"]
    assert "default-src 'self'" in richtlinie and "frame-ancestors 'none'" in richtlinie
    assert "unsafe" not in richtlinie
    assert antwort.headers["cache-control"] == "no-store"
    assert antwort.headers["x-content-type-options"] == "nosniff"
    assert antwort.headers["referrer-policy"] == "no-referrer"


@pytest.mark.parametrize("pfad", ["/web/dienst.py", "/web/..%2Fdienst.py", "/web/verwaltung.html", "/web/"])
def test_nur_die_drei_dateien(w, pfad):
    assert w.client.get(pfad).status_code == 404


@pytest.mark.parametrize("name", DATEIEN)
def test_keine_fremd_quellen_und_kein_dauerhafter_speicher(name):
    text = (WEB / name).read_text(encoding="utf-8")
    for verboten in ("http://", "https://", "//cdn", "localStorage", "sessionStorage", "document.cookie",
                     "innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "document.write"):
        assert verboten not in text, (name, verboten)


@pytest.mark.parametrize("name", ["verwaltung.html", "einladung.html"])
def test_seiten_ohne_eingebettetes_skript_oder_stil(name):
    text = (WEB / name).read_text(encoding="utf-8")
    assert re.findall(r"<script[^>]*>", text) == [f'<script src="/web/{name.replace(".html", ".js")}">']
    assert "<style" not in text and " style=" not in text and not re.search(r"\son\w+=", text)


def test_einladungsseite_ist_fuer_jeden_wert_dieselbe(w):
    assert w.client.get("/einladung").text == (WEB / "einladung.html").read_text(encoding="utf-8")
    assert w.client.get("/einladung/irgendwas").status_code == 404      # der Wert steht nie im Pfad


def test_jede_kennung_im_skript_gibt_es_auf_der_seite():
    for name in ("verwaltung", "einladung"):
        seite = (WEB / f"{name}.html").read_text(encoding="utf-8")
        skript = (WEB / f"{name}.js").read_text(encoding="utf-8")
        vorhanden = set(re.findall(r'id="([\w-]+)"', seite))
        benutzt = set(re.findall(r'\$\("([\w-]+)"\)', skript)) | set(re.findall(r'getElementById\("([\w-]+)"\)', skript))
        assert benutzt and benutzt <= vorhanden, (name, benutzt - vorhanden)


def test_jeder_weg_im_skript_ist_ein_weg_des_dienstes(w):
    wege = {r.path for r in w.app.routes}
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8") + (WEB / "einladung.js").read_text(encoding="utf-8")
    for anfang in set(re.findall(r'"(/v1/[a-z/]+)"', skript)):
        assert any(weg.startswith(anfang.rstrip("/")) for weg in wege), anfang


def test_verwaltung_kennt_den_eintritt_ueber_die_app():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert "Angemeldet über die App" in skript
    assert "Die Anmeldung der App ist abgelaufen. Die App fragt gleich neu." in skript


def test_neue_organisation_braucht_keine_neue_anmeldung():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert "bitte neu anmelden" not in skript
    assert "Organisation angelegt." in skript


def test_stil_setzt_hintergrund_und_schrift_nach_farbschema():
    # Ohne eigenen Hintergrund bleibt die Flaeche dahinter (z. B. der App-Reiter) hell, waehrend die
    # Schrift im dunklen Modus hell wird: weiss auf weiss.
    stil = (WEB / "stil.css").read_text(encoding="utf-8")
    regel = re.search(r"(?m)^html\s*\{([^}]*)\}", stil)
    assert regel, "stil.css braucht eine Regel fuer html"
    assert re.search(r"background(-color)?\s*:\s*Canvas\s*[;}]", regel.group(1) + ";")
    assert re.search(r"(?<![-\w])color\s*:\s*CanvasText\b", regel.group(1))
