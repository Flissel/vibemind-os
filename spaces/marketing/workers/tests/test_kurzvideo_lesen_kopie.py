"""Die Kopie von kurzvideo_lesen im Marketing-Bereich muss byte-gleich zur Quelle im Rowboat-Bereich bleiben.

Massstab sind dieselben Vektoren wie fuer die Quelle (``spaces/rowboat/tests/kurzvideo_vektoren.json``).
"""
import copy
import json
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[4]
QUELLE = WURZEL / "spaces" / "rowboat" / "deploy" / "headless" / "auftraege" / "kurzvideo_lesen.py"
KOPIE = WURZEL / "spaces" / "marketing" / "workers" / "kurzvideo_lesen.py"
VEKTOREN = WURZEL / "spaces" / "rowboat" / "tests" / "kurzvideo_vektoren.json"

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


def test_kopie_byte_gleich():
    assert QUELLE.is_file(), QUELLE
    assert KOPIE.is_file(), KOPIE
    assert KOPIE.read_bytes() == QUELLE.read_bytes()


def test_kopie_ist_importierbar():
    from spaces.marketing.workers import kurzvideo_lesen

    assert kurzvideo_lesen.VERSION == 2
    assert kurzvideo_lesen.bildfolge({"sagt": "Eins zwei drei vier.", "bild": "avatar",
                                      "weitere": [{"bild": "avatar"}]}) == [0, 2]


@pytest.mark.parametrize("fall", FAELLE, ids=[f["name"] for f in FAELLE])
def test_kopie_besteht_die_vektoren(fall):
    # dieselbe Anwendung der Aenderungen wie in spaces/rowboat/tests/test_auftraege_kurzvideo.py (_anwenden)
    from spaces.marketing.workers import kurzvideo_lesen

    fehler = kurzvideo_lesen.pruefen(_anwenden(BASIS, fall["aenderung"]))
    assert (fehler == []) is fall["gueltig"], fehler
    if not fall["gueltig"] and "fehler_enthaelt" in fall:
        assert fall["fehler_enthaelt"] in fehler[0], fehler
