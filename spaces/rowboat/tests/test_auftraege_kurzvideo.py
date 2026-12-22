"""Pruefprogramm fuer Kurzvideo-Konzepte (deploy/headless/auftraege/kurzvideo_lesen.py).

Massstab sind die Vektoren ``kurzvideo_vektoren.json``: jede Kopie des Moduls prueft gegen dieselbe Datei.
"""
from __future__ import annotations

import ast
import copy
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ORDNER = TESTS.parent / "deploy" / "headless" / "auftraege"
VEKTOREN = TESTS / "kurzvideo_vektoren.json"
MODUL = ORDNER / "kurzvideo_lesen.py"


def _laden(name: str, datei: Path):
    spec = importlib.util.spec_from_file_location(name, datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


kl = _laden("auftraege_konzept_lesen_fuer_kurzvideo", ORDNER / "konzept_lesen.py")
kv = _laden("auftraege_kurzvideo_lesen", MODUL)

DATEI = json.loads(VEKTOREN.read_text(encoding="utf-8"))
BASIS = DATEI["basis"]
FAELLE = DATEI["faelle"]


def _anwenden(basis, aenderung):
    """Schritte ``["setze", pfad, wert]`` / ``["entferne", pfad]`` auf eine tiefe Kopie anwenden."""
    objekt = copy.deepcopy(basis)
    for schritt in aenderung:
        art, pfad = schritt[0], schritt[1]
        if not pfad:
            assert art == "setze"
            objekt = copy.deepcopy(schritt[2])
            continue
        ziel = objekt
        for teil in pfad[:-1]:
            ziel = ziel[teil]
        letzter = pfad[-1]
        if art == "setze":
            if isinstance(ziel, list) and letzter == len(ziel):
                ziel.append(copy.deepcopy(schritt[2]))
            else:
                ziel[letzter] = copy.deepcopy(schritt[2])
        else:
            assert art == "entferne"
            del ziel[letzter]
    return objekt


# --- Vektoren -----------------------------------------------------------------------------------------

def test_vektoren_vollstaendig():
    assert sorted(DATEI) == ["_hinweis", "basis", "faelle"]
    namen = [f["name"] for f in FAELLE]
    assert len(set(namen)) == len(namen)
    for muss in (
        "basis", "sekunden_gleitwert_ganz", "sekunden_text", "sekunden_wahr", "sekunden_bruch", "sekunden_19",
        "sekunden_91", "sekunden_20_mit_8", "sekunden_90_mit_8", "sekunden_90_mit_7", "sekunden_20_mit_9",
        "version_2", "version_wahr", "thema_kurz", "zielgruppe_leer", "bauanleitung_null", "bauanleitung_md",
        "bauanleitung_hoch", "hook_leer", "kopf_zu_lang", "auftrag_hex", "auftrag_gross", "fremder_schluessel",
        "schluessel_fehlt", "abschnitte_5", "sagt_kurz", "bild_unbekannt", "bild_ohne_schlagwort", "schlagwort_29",
        "bild_beides", "bild_keines", "datei_ohne_ordner", "datei_hoch", "datei_endung", "datei_grosse_endung",
        "clip_eigen", "clip_mp4_mit_bewegung", "clip_ohne_bewegung", "clip_vier", "folie_unbekannt",
        "folie_mit_schlagwort", "avatar_nackt", "zeilenumbruch", "nul", "kein_objekt",
    ):
        assert muss in namen, muss


def test_basis_zeigt_alle_bildarten_und_beide_quellen():
    assert BASIS["sekunden"] == 60 and len(BASIS["abschnitte"]) == 8
    assert {a["bild"] for a in BASIS["abschnitte"]} == set(kv.BILDER)
    bilder = [a for a in BASIS["abschnitte"] if a["bild"] in ("bild", "clip")]
    assert any("datei" in a for a in bilder) and any("motiv" in a for a in bilder)


@pytest.mark.parametrize("fall", FAELLE, ids=[f["name"] for f in FAELLE])
def test_vektoren(fall):
    objekt = _anwenden(BASIS, fall["aenderung"])
    fehler = kv.pruefen(objekt)
    assert (fehler == []) is fall["gueltig"], fehler
    if not fall["gueltig"] and "fehler_enthaelt" in fall:
        assert fall["fehler_enthaelt"] in fehler[0], fehler


def test_basis_ist_gueltig_und_wird_nicht_veraendert():
    objekt = copy.deepcopy(BASIS)
    vorher = copy.deepcopy(objekt)
    assert kv.pruefen(objekt) == []
    assert objekt == vorher


@pytest.mark.parametrize("objekt", [None, 3, "x", [], {"abschnitte": 3}, {"abschnitte": [None, 3, "x"]}])
def test_pruefen_wirft_nie(objekt):
    fehler = kv.pruefen(objekt)
    assert isinstance(fehler, list) and fehler
    assert all(isinstance(s, str) and s for s in fehler)


def test_je_abschnitt_hoechstens_ein_satz():
    objekt = copy.deepcopy(BASIS)
    objekt["abschnitte"][1]["sagt"] = "kurz"
    objekt["abschnitte"][1]["schlagwort"] = "s" * 29
    objekt["abschnitte"][4]["folie"] = "agenda"
    fehler = kv.pruefen(objekt)
    assert len(fehler) == 2, fehler
    assert fehler[0].startswith("Abschnitt 2: ") and fehler[1].startswith("Abschnitt 5: ")


def test_je_feld_hoechstens_ein_satz_bei_fehlendem_abschluss():
    objekt = copy.deepcopy(BASIS)
    del objekt["abschluss"]
    fehler = kv.pruefen(objekt)
    assert len(fehler) == 1 and '"abschluss"' in fehler[0], fehler


def test_nach_fremdem_schluessel_wird_weiter_geprueft():
    objekt = copy.deepcopy(BASIS)
    objekt["titel"] = "x"
    objekt["thema"] = "ab"
    fehler = kv.pruefen(objekt)
    assert len(fehler) == 2 and "titel" in fehler[0] and '"thema"' in fehler[1], fehler


def test_anzahl_satz_nennt_beide_grenzen():
    objekt = copy.deepcopy(BASIS)
    objekt["sekunden"] = 90
    del objekt["abschnitte"][7]
    (satz,) = kv.pruefen(objekt)
    assert '"abschnitte"' in satz and "8" in satz and "24" in satz, satz


# --- lesen --------------------------------------------------------------------------------------------

def _seite(block: str) -> str:
    return ("<!doctype html><html><head><title>Kurzvideo</title></head><body><h1>Kurzvideo</h1>"
            f'<script type="application/json" id="rowboat-konzept">{block}</script></body></html>')


def _block(daten) -> str:
    return json.dumps(daten, ensure_ascii=False).replace("</", "<\\/")


def test_lesen_gueltige_seite():
    html = _seite(_block({"art": "konzept", "bezuege": [], "kurzvideo": BASIS}))
    assert kv.lesen(html, kl) == (BASIS, None)


def test_lesen_ohne_block():
    assert kv.lesen("<!doctype html><html><body><p>Nichts</p></body></html>", kl) == (None, None)


def test_lesen_art_videokonzept():
    html = _seite(_block({"art": "videokonzept", "bezuege": [], "kurzvideo": BASIS}))
    daten, satz = kv.lesen(html, kl)
    assert daten is None and '"art"' in satz


def test_lesen_bezuege_keine_liste_von_texten():
    html = _seite(_block({"art": "konzept", "bezuege": [3], "kurzvideo": BASIS}))
    daten, satz = kv.lesen(html, kl)
    assert daten is None and '"bezuege"' in satz


def test_lesen_ohne_kurzvideo():
    html = _seite(_block({"art": "konzept", "bezuege": []}))
    daten, satz = kv.lesen(html, kl)
    assert daten is None and '"kurzvideo"' in satz


def test_lesen_kaputtes_json():
    daten, satz = kv.lesen(_seite('{"art": "konzept", "bezuege": ['), kl)
    assert daten is None and isinstance(satz, str) and satz


def test_lesen_kein_objekt():
    daten, satz = kv.lesen(_seite("[1, 2]"), kl)
    assert daten is None and isinstance(satz, str) and satz


def test_lesen_block_zu_lang():
    block = _block({"art": "konzept", "bezuege": [], "kurzvideo": BASIS})
    block += " " * (20_001 - len(block))
    assert len(block) == 20_001
    daten, satz = kv.lesen(_seite(block), kl)
    assert daten is None and isinstance(satz, str) and satz


def test_lesen_block_zu_lang_in_utf16_einheiten():
    block = _block({"art": "konzept", "bezuege": [], "kurzvideo": BASIS})
    block += " " * (19_999 - len(block)) + "\U0001f600"     # 20.000 Zeichen, 20.001 UTF-16-Einheiten
    assert len(block) == 20_000
    daten, satz = kv.lesen(_seite(block), kl)
    assert daten is None and isinstance(satz, str) and satz


def test_lesen_mit_maskiertem_script_ende():
    kurzvideo = copy.deepcopy(BASIS)
    kurzvideo["thema"] = "Warum </script im Text nichts kaputt macht"
    block = _block({"art": "konzept", "bezuege": [], "kurzvideo": kurzvideo})
    assert "<\\/script" in block and "</script" not in block
    daten, satz = kv.lesen(_seite(block), kl)
    assert satz is None and daten["thema"] == "Warum </script im Text nichts kaputt macht"


# --- Vendoring ----------------------------------------------------------------------------------------

def test_quelle_ist_ascii_und_ohne_fremde_importe():
    roh = MODUL.read_bytes()
    assert roh.isascii(), [i for i, b in enumerate(roh) if b > 127][:5]
    quelle = roh.decode("ascii")
    baum = ast.parse(quelle)
    importe = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            importe |= {a.name.split(".")[0] for a in knoten.names}
        elif isinstance(knoten, ast.ImportFrom):
            importe.add((knoten.module or "").split(".")[0])
    assert importe <= {"__future__", "math", "re"}, importe
    for verboten in ("open(", "print(", "logging", "os.", "sys.", "socket", "subprocess"):
        assert verboten not in quelle, verboten
    doku = ast.get_docstring(baum)
    assert "byte" in doku.lower()
    assert {"lesen", "pruefen"} <= {n.name for n in baum.body if isinstance(n, ast.FunctionDef)}


def test_konzept_lesen_unveraendert():
    if shutil.which("git") is None:
        pytest.skip("git fehlt")
    wurzel = TESTS.parents[2]
    vorhanden = subprocess.run(["git", "cat-file", "-e", "d379222e^{commit}"], cwd=wurzel,
                               capture_output=True, check=False)
    if vorhanden.returncode != 0:
        pytest.skip("Commit d379222e fehlt")
    pfad = (ORDNER / "konzept_lesen.py").relative_to(wurzel).as_posix()
    lauf = subprocess.run(["git", "diff", "--quiet", "d379222e", "--", pfad], cwd=wurzel,
                          capture_output=True, check=False)
    assert lauf.returncode == 0, lauf.stderr

