"""Kostenschalter MARKETING_BESTELLEN als eigenes, neutrales Modul (api/kostenschalter.py). Die Oberflaeche
(oberflaeche/bestellen.py) und die Agent-Routen fuer Reels (video.py) und Folgen (ton.py) fragen denselben
Schalter. Nur der Wert "an" schaltet Bestellen ein; Vorgabe aus. Ohne Datenbank, ohne Netz."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

from spaces.marketing.api import kostenschalter
from spaces.marketing.api.oberflaeche import bestellen
from spaces.marketing.claw import werkzeuge
from spaces.marketing.claw.tests.test_versand_beauftragen import Rekorder


def test_name_und_satz():
    assert kostenschalter.SCHALTER_ENV == "MARKETING_BESTELLEN"
    assert "MARKETING_BESTELLEN" in kostenschalter.GESPERRT and "Betreiber" in kostenschalter.GESPERRT


@pytest.mark.parametrize("wert", [None, "", "aus", "1", "true", "ja", "AN-ja"])
def test_nur_an_schaltet_ein(monkeypatch, wert):
    if wert is None:
        monkeypatch.delenv(kostenschalter.SCHALTER_ENV, raising=False)
    else:
        monkeypatch.setenv(kostenschalter.SCHALTER_ENV, wert)
    assert kostenschalter.an() is False


@pytest.mark.parametrize("wert", ["an", " An ", "AN", "\tan\n"])
def test_an_auch_gross_und_mit_rand(monkeypatch, wert):
    monkeypatch.setenv(kostenschalter.SCHALTER_ENV, wert)
    assert kostenschalter.an() is True


def test_oberflaeche_folgt_dem_modul(monkeypatch):
    assert bestellen.SCHALTER_ENV == kostenschalter.SCHALTER_ENV
    monkeypatch.setenv(kostenschalter.SCHALTER_ENV, "an")
    assert bestellen.an() is True
    monkeypatch.setenv(kostenschalter.SCHALTER_ENV, "aus")
    assert bestellen.an() is False
    # bestellen.an fragt das Modul zur Aufrufzeit (keine eigene Kopie der Regel)
    monkeypatch.setattr(kostenschalter, "an", lambda: True)
    assert bestellen.an() is True


def test_modul_zieht_keine_oberflaeche_und_kein_fastapi():
    """Neutral: video.py und ton.py importieren es ohne Kreis ueber die Oberflaeche."""
    code = ("import sys; import spaces.marketing.api.kostenschalter; "
            "print(sorted(m for m in sys.modules if m.startswith(('fastapi', 'spaces.marketing.api.oberflaeche'))))")
    wurzel = Path(__file__).resolve().parents[3]
    aus = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=True,
                         cwd=wurzel)
    assert aus.stdout.strip() == "[]"


# --- Werkzeugbeschreibung des Agenten -------------------------------------------------------------------

@pytest.mark.parametrize("fn", [werkzeuge.reel_beauftragen, werkzeuge.podcast_beauftragen])
def test_werkzeuge_nennen_den_schalter(fn):
    doc = fn.__doc__ or ""
    assert "Kostenschalter" in doc and "nicht erneut" in doc


@pytest.mark.parametrize("fn, kw", [
    (werkzeuge.reel_beauftragen, {"art": "bilder", "titel": "T", "thema": "t", "sprechertext": "s",
                                  "bilder": ["a.png"]}),
    (werkzeuge.podcast_beauftragen, {"titel": "T", "skript": [{"sprecher": "Anna", "text": "Hallo."}]}),
])
def test_werkzeuge_geben_die_sperre_als_fehler_zurueck(fn, kw):
    rekorder = Rekorder([(422, json.dumps({"detail": kostenschalter.GESPERRT}))])
    with mock.patch.object(werkzeuge, "_roh_anfrage", rekorder), \
            mock.patch.dict("os.environ", {"MARKETING_API_URL": "http://x:5510"}):
        r = fn(**kw)
    assert r["ok"] is False and kostenschalter.GESPERRT in r["fehler"] and len(rekorder.aufrufe) == 1
