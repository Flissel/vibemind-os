"""Baustein der Video-Steuerung (27.12.2026): Werte, Buendel, Grundsatz und die Rangfolge je Feld."""
import copy
import os
import subprocess
import sys

import pytest

from spaces.marketing.claw import video_steuerung
from spaces.marketing.claw.video_steuerung import (BUENDEL, GRUNDSATZ, MARKE_BUENDEL, MARKE_SCHLUESSEL, SCHLUESSEL,
                                                   WERTE, aufloesen, gueltig, marke_ohne_video,
                                                   marke_wert_gueltig)

UNGUELTIG = [None, "", " ", "lustig", "Locker", " locker", 3, True, ["locker"], {"locker": 1}]


# --- Konstanten ---------------------------------------------------------------------------------

def test_konstanten_woertlich():
    assert SCHLUESSEL == ("vorwissen", "ziel", "ton", "anrede", "humor", "spannung", "erzaehlform", "belege")
    assert WERTE == {
        "vorwissen": ("laie", "praktiker", "fachperson"),
        "ziel": ("neugier", "entscheiden", "lernen", "handeln"),
        "ton": ("locker", "freundlich_sachlich", "nuechtern"),
        "anrede": ("du", "sie"),
        "humor": ("keiner", "leicht", "deutlich"),
        "spannung": ("ruhig", "mittel", "aufregend"),
        "erzaehlform": ("erklaerung", "fallgeschichte", "frage_antwort", "schritt_fuer_schritt"),
        "belege": ("unterlagen", "quelle_nennen")}
    assert BUENDEL == {
        "bisher": {},
        "fortbildung": {"vorwissen": "fachperson", "ziel": "lernen", "ton": "freundlich_sachlich", "anrede": "sie",
                        "humor": "keiner", "spannung": "ruhig", "erzaehlform": "erklaerung",
                        "belege": "quelle_nennen"},
        "entscheider": {"vorwissen": "praktiker", "ziel": "entscheiden", "ton": "nuechtern", "anrede": "sie",
                        "humor": "keiner", "spannung": "mittel", "erzaehlform": "erklaerung", "belege": "unterlagen"},
        "jung_locker": {"vorwissen": "laie", "ziel": "neugier", "ton": "locker", "anrede": "du",
                        "humor": "deutlich", "spannung": "aufregend", "erzaehlform": "fallgeschichte",
                        "belege": "unterlagen"}}
    assert GRUNDSATZ == {"vorwissen": "laie", "ziel": "entscheiden", "ton": "freundlich_sachlich", "anrede": "sie",
                         "humor": "leicht", "spannung": "mittel", "erzaehlform": "erklaerung", "belege": "unterlagen"}
    assert MARKE_BUENDEL == "video_buendel"
    assert MARKE_SCHLUESSEL == ("video_buendel", "video_vorwissen", "video_ziel", "video_ton", "video_anrede",
                                "video_humor", "video_spannung", "video_erzaehlform", "video_belege")


def test_konstanten_in_reihenfolge_und_gueltig():
    assert tuple(WERTE) == SCHLUESSEL and tuple(GRUNDSATZ) == SCHLUESSEL and gueltig(GRUNDSATZ)
    for name, werte in BUENDEL.items():
        assert name == "bisher" or (tuple(werte) == SCHLUESSEL and gueltig(werte)), name


# --- aufloesen ----------------------------------------------------------------------------------

def test_nichts_gesetzt_ist_bisher():
    assert aufloesen(None, None) is None
    assert aufloesen(None, {}) is None
    assert aufloesen(None, {"video_buendel": "bisher", "akzent": "#112233"}) is None


def test_ein_feld_der_marke_rest_grundsatz():
    assert aufloesen(None, {"video_ton": "locker"}) == {**GRUNDSATZ, "ton": "locker"}


@pytest.mark.parametrize("schluessel", SCHLUESSEL)
def test_jedes_feld_der_marke_wirkt_allein_auch_neben_bisher(schluessel):
    for wert in WERTE[schluessel]:
        soll = {**GRUNDSATZ, schluessel: wert}
        assert aufloesen(None, {f"video_{schluessel}": wert}) == soll
        assert aufloesen(None, {"video_buendel": "bisher", f"video_{schluessel}": wert}) == soll


def test_rangfolge_konzept_marke_buendel():
    marke = {"video_buendel": "fortbildung", "video_anrede": "du"}
    assert aufloesen(None, marke) == {**BUENDEL["fortbildung"], "anrede": "du"}
    konzept = dict(BUENDEL["jung_locker"])
    assert aufloesen(konzept, marke) == konzept


def test_ungueltiges_zaehlt_nicht():
    assert aufloesen({"ton": "locker"}, None) is None           # unvollstaendig
    assert aufloesen(None, {"video_ton": "lustig"}) is None
    assert aufloesen([], {"video_buendel": 3}) is None
    assert gueltig({**GRUNDSATZ, "ton": ["locker"]}) is False    # nicht hashbar, wirft nie


def test_ungueltiges_verdeckt_die_naechste_stufe_nicht():
    marke = {"video_buendel": "fortbildung", "video_ton": "lustig", "video_anrede": "du"}
    soll = {**BUENDEL["fortbildung"], "anrede": "du"}
    assert aufloesen(None, marke) == soll                                    # Tippfehler: der Wert des Buendels
    assert aufloesen({**GRUNDSATZ, "ton": "lustig"}, marke) == soll          # ungueltiges Konzept: ganz uebergangen
    assert aufloesen(None, {"video_buendel": "gibtsnicht", "video_ton": "locker"}) == {**GRUNDSATZ, "ton": "locker"}


@pytest.mark.parametrize("marke", ["x", 3, [], ["video_ton"], True])
def test_marke_in_falscher_form_wirft_nie(marke):
    assert aufloesen(None, marke) is None


def test_schluessel_in_reihenfolge_und_nie_fremde():
    rueckwaerts = {k: BUENDEL["jung_locker"][k] for k in reversed(SCHLUESSEL)}
    for konzept, marke in ((None, {"video_belege": "quelle_nennen", "video_vorwissen": "laie"}),
                           (None, {"video_buendel": "entscheider"}),
                           ({"fremd": "x", **rueckwaerts}, None)):
        assert tuple(aufloesen(konzept, marke)) == SCHLUESSEL


def test_konstanten_und_eingaben_bleiben_unveraendert():
    vorher = copy.deepcopy((WERTE, BUENDEL, GRUNDSATZ))
    konzept, marke = dict(BUENDEL["entscheider"]), {"video_buendel": "fortbildung"}
    for ergebnis in (aufloesen(None, marke), aufloesen(konzept, marke), aufloesen(None, {"video_ton": "locker"}),
                     aufloesen(dict(GRUNDSATZ), None)):
        ergebnis["ton"] = "kaputt"
        ergebnis.pop("ziel")
    assert (WERTE, BUENDEL, GRUNDSATZ) == vorher
    assert konzept == BUENDEL["entscheider"] and marke == {"video_buendel": "fortbildung"}


# --- gueltig und marke_wert_gueltig -------------------------------------------------------------

def test_gueltig_verlangt_alle_acht():
    assert gueltig(dict(GRUNDSATZ)) is True
    assert gueltig({**GRUNDSATZ, "fremd": ["x"]}) is True                    # weitere Schluessel stoeren nicht
    for schluessel in SCHLUESSEL:
        assert gueltig({k: v for k, v in GRUNDSATZ.items() if k != schluessel}) is False
        for wert in UNGUELTIG:
            if wert not in WERTE[schluessel]:
                assert gueltig({**GRUNDSATZ, schluessel: wert}) is False
    for roh in (None, {}, [], "x", 3, True, list(GRUNDSATZ.items())):
        assert gueltig(roh) is False


def test_marke_wert_gueltig():
    for name in BUENDEL:
        assert marke_wert_gueltig("video_buendel", name) is True
    for schluessel in SCHLUESSEL:
        for wert in WERTE[schluessel]:
            assert marke_wert_gueltig(f"video_{schluessel}", wert) is True
        for wert in UNGUELTIG:
            if wert not in WERTE[schluessel]:
                assert marke_wert_gueltig(f"video_{schluessel}", wert) is False
    for wert in [*UNGUELTIG, "Bisher"]:
        assert marke_wert_gueltig("video_buendel", wert) is False
    for schluessel in ("ton", "akzent", "video_", "video_fremd", "", None, 3, ["video_ton"]):
        assert marke_wert_gueltig(schluessel, "locker") is False


# --- Marke.md ohne die Video-Vorgaben -----------------------------------------------------------

KOPF = "---\nakzent: #112233\nvideo_buendel: fortbildung\n Video_Ton : locker\nstand: heute\n---\n"
REST = "## Ton\nvideo_ton: locker\n---\nvideo_humor: keiner\n"


def test_marke_ohne_video_nimmt_nur_die_zeilen_im_kopfteil():
    assert marke_ohne_video(KOPF + REST) == "---\nakzent: #112233\nstand: heute\n---\n" + REST
    assert marke_ohne_video("\ufeff" + KOPF) == "\ufeff---\nakzent: #112233\nstand: heute\n---\n"
    assert marke_ohne_video(KOPF.replace("\n", "\r\n")) == "---\r\nakzent: #112233\r\nstand: heute\r\n---\r\n"
    for schluessel in MARKE_SCHLUESSEL:
        assert marke_ohne_video(f"---\n{schluessel}: x\n---\nText") == "---\n---\nText"


@pytest.mark.parametrize("text", [
    "", "Nur Text", REST, "---\nakzent: #112233\n---\n" + REST, "---\r\nakzent: #112233 \r\n---\r\n" + REST,
    "---\nvideo_ton: locker\nohne Ende", "\n---\nvideo_ton: locker\n---\n",
    "---\nvideoton: a\ntext: video_ton\n---"])
def test_marke_ohne_video_sonst_byte_gleich(text):
    assert marke_ohne_video(text) == text


# --- eigenstaendig ------------------------------------------------------------------------------

def test_laeuft_allein_ohne_importe_aus_spaces():
    """Nur Standardbibliothek: die Datei laeuft fuer sich, ohne ein Modul aus `spaces` zu laden."""
    code = ("import runpy, sys; m = runpy.run_path(sys.argv[1]); "
            "assert not [n for n in sys.modules if n.split('.')[0] == 'spaces']; "
            "print(m['aufloesen'](None, {'video_ton': 'locker'})['ton'])")
    lauf = subprocess.run([sys.executable, "-I", "-c", code, os.path.abspath(video_steuerung.__file__)],
                          capture_output=True, text=True, timeout=60)
    assert lauf.returncode == 0 and lauf.stdout.strip() == "locker", lauf.stderr
