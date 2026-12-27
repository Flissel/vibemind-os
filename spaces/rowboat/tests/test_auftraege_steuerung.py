"""Feld ``steuerung`` in beiden Konzeptpruefungen und in der Uebergabe an Sales (deploy/headless/auftraege).

Massstab fuer das Videokonzept sind die Vektoren ``steuerung_vektoren.json`` (hier massgeblich, Kopien im Fork und in
Sales); die Faelle zum Kurzvideo stehen in ``kurzvideo_vektoren.json`` (``test_auftraege_kurzvideo.py``).
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
SPACES = TESTS.parents[1]
ORDNER = TESTS.parent / "deploy" / "headless" / "auftraege"
MARKETING = SPACES / "marketing"


def _laden(name: str, datei: Path):
    spec = importlib.util.spec_from_file_location(name, datei)
    modul = importlib.util.module_from_spec(spec)
    sys.modules[name] = modul                   # die dataclasses in server.py brauchen den Eintrag
    spec.loader.exec_module(modul)
    return modul


kl = _laden("auftraege_konzept_lesen_fuer_steuerung", ORDNER / "konzept_lesen.py")
kv = _laden("auftraege_kurzvideo_lesen_fuer_steuerung", ORDNER / "kurzvideo_lesen.py")
server = _laden("auftraege_server_fuer_steuerung", ORDNER / "server.py")
video_steuerung = _laden("video_steuerung_fuer_auftraege", MARKETING / "claw" / "video_steuerung.py")

DATEI = json.loads((TESTS / "steuerung_vektoren.json").read_text(encoding="utf-8"))
BASIS = DATEI["basis"]
FAELLE = DATEI["faelle"]
PFAD = "knowledge/Konzepte/x.html"

# Die Kopie im Fork: die mitgelieferte Kopie des Forks in diesem Repo (sobald der Pin sie enthaelt), die Datei neben
# der per Umgebung genannten konzept_vektoren.json und der Arbeitsbaum des Forks auf dem Entwickler-PC.
_FORK_REL = Path("apps/x/packages/shared/src/__fixtures__/steuerung_vektoren.json")
_UMGEBUNG = os.environ.get("KONZEPT_VEKTOREN_FORK")
FORK_ORTE = [p for p in (TESTS.parent / "rowboat" / _FORK_REL,
                         Path(_UMGEBUNG).with_name(_FORK_REL.name) if _UMGEBUNG else None,
                         Path("C:/Users/User/ClaudeWork/wt-konzept-steuerung-fork") / _FORK_REL) if p is not None]


def _video(fall: dict) -> dict:
    video = {**copy.deepcopy(BASIS), **copy.deepcopy(fall.get("setze", {}))}
    if "steuerung" in fall:
        video["steuerung"] = copy.deepcopy(fall["steuerung"])
    return video


# --- Vektoren ---------------------------------------------------------------------------------------------

def test_vektoren_vollstaendig():
    assert sorted(DATEI) == ["_hinweis", "basis", "faelle"]
    assert "steuerung" not in BASIS
    namen = [f["name"] for f in FAELLE]
    assert len(FAELLE) == len(set(namen)) == 45
    for f in FAELLE:
        assert {"name", "fehler"} <= f.keys() <= {"name", "setze", "steuerung", "fehler"}, f["name"]
    nach_name = {f["name"]: f for f in FAELLE}
    for name, buendel in video_steuerung.BUENDEL.items():
        if buendel:
            assert nach_name[f"buendel_{name}"] == {"name": f"buendel_{name}", "steuerung": buendel, "fehler": []}
    assert nach_name["grundsatz"]["steuerung"] == video_steuerung.GRUNDSATZ
    assert len(nach_name["leer"]["fehler"]) == 8


def test_kopie_im_fork_gleicht_dieser_datei():
    vorhanden = [p for p in FORK_ORTE if p.is_file()]
    if not vorhanden:
        pytest.skip("keine Fork-Kopie von steuerung_vektoren.json gefunden (gesucht: "
                    + ", ".join(str(p) for p in FORK_ORTE) + "); KONZEPT_VEKTOREN_FORK setzen")
    for ort in vorhanden:
        assert json.loads(ort.read_text(encoding="utf-8")) == DATEI, f"Kopie im Fork weicht ab: {ort}"


def test_konzept_vektoren_unveraendert():
    """Die 236 gemeinsamen Faelle bleiben, wie der Fork sie kennt; ``steuerung`` hat ihre eigene Datei."""
    roh = (TESTS / "konzept_vektoren.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(roh).hexdigest() == "bcc2557e31d83f0a0365e12cfecbe26620ea9c4f42c73c9022ab72bdf07311a2"
    assert len(json.loads(roh)["faelle"]) == 236


@pytest.mark.parametrize("fall", FAELLE, ids=[f["name"] for f in FAELLE])
def test_vektor(fall):
    video = _video(fall)
    assert kl._video_fehler(video) == fall["fehler"]
    assert kl.video_pruefen_objekt(video) == (fall["fehler"][0] if fall["fehler"] else None)


@pytest.mark.parametrize("fall", FAELLE, ids=[f["name"] for f in FAELLE])
def test_vektor_ueber_die_seite(fall):
    block = json.dumps({"art": "videokonzept", "bezuege": [], "video": _video(fall)}, ensure_ascii=False)
    daten, satz = kl.lesen(f'<script type="application/json" id="rowboat-konzept">{block}</script>')
    assert satz is None
    assert kl._video_fehler(daten["video"]) == fall["fehler"]


# --- Konstanten und Kopien --------------------------------------------------------------------------------

def test_werte_gleich_dem_baustein_der_werkbank():
    assert kl.STEUERUNG_WERTE == tuple(video_steuerung.WERTE.items())


def test_kurzvideo_hat_dieselben_werte_ohne_quelle_nennen():
    erwartet = {**video_steuerung.WERTE, "belege": ("unterlagen",)}
    assert kv.STEUERUNG_WERTE == tuple(erwartet.items())


@pytest.mark.parametrize("name", ["konzept_lesen.py", "kurzvideo_lesen.py"])
def test_kopie_im_marketing_byte_gleich(name):
    roh = (ORDNER / name).read_bytes()
    assert (MARKETING / "workers" / name).read_bytes() == roh
    assert roh.isascii()


# --- Kurzvideo --------------------------------------------------------------------------------------------

def test_kurzvideo_saetze_wie_beim_videokonzept():
    assert kv.steuerung_fehler(None) == kl.steuerung_fehler(None)
    ohne_belege = [s for s in kl.steuerung_fehler({}) if "belege" not in s]
    belege = '"steuerung.belege" fehlt oder ist ungültig (erlaubt: unterlagen).'
    assert kv.steuerung_fehler({}) == ohne_belege + [belege]


# --- Uebergabe an Sales -----------------------------------------------------------------------------------

def _rumpf_vorher(firma: str | None = None, marke: str | None = None) -> bytes:
    """Der Rumpf der Basis, wie der Dienst ihn ohne ``steuerung`` schon immer baut (Reihenfolge eingeschlossen)."""
    konzept = {k: BASIS[k] for k in ("thema", "zielgruppe", "minuten", "hook", "kernaussage", "stufen", "abschluss",
                                     "auftrag")}
    if firma:
        konzept["firma"] = firma
    if marke:
        konzept["marke"] = marke
    konzept |= {"pfad": PFAD, "name": "x"}
    return _bytes({"thema": "KI im Alltag", "minuten": 4, "zielgruppe": "Handwerker",
                   "beschreibung": "KI spart Zeit.\n\nProbier es aus.", "konzept": konzept})


def _bytes(rumpf: dict) -> bytes:
    return json.dumps(rumpf, ensure_ascii=False).encode("utf-8")


def test_rumpf_ohne_steuerung_byte_gleich():
    assert _bytes(server.rumpf_bauen(BASIS, PFAD)) == _rumpf_vorher()
    assert _bytes(server.rumpf_bauen({**BASIS, "firma": "firma-a"}, PFAD)) == _rumpf_vorher("firma-a")
    assert _bytes(server.rumpf_bauen(BASIS, PFAD, "firmaa")) == _rumpf_vorher("firmaa", "firmaa")


def test_rumpf_mit_steuerung_genau_die_acht_schluessel():
    werte = video_steuerung.BUENDEL["fortbildung"]
    roh = {"tempo": "schnell", **dict(reversed(werte.items()))}
    rumpf = server.rumpf_bauen({**BASIS, "steuerung": roh}, PFAD, "firmaa")
    assert list(rumpf["konzept"]["steuerung"].items()) == list(werte.items())      # Schluessel-Reihenfolge, kein tempo
    assert rumpf["konzept"]["steuerung"] is not roh
    del rumpf["konzept"]["steuerung"]                                              # sonst aendert sich nichts
    assert _bytes(rumpf) == _rumpf_vorher("firmaa", "firmaa")
