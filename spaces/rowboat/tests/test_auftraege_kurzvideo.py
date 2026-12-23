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
        "version_1", "version_3", "version_wahr", "thema_kurz", "zielgruppe_leer", "bauanleitung_null",
        "bauanleitung_md", "bauanleitung_hoch", "hook_leer", "kopf_zu_lang", "auftrag_hex", "auftrag_gross", "fremder_schluessel",
        "schluessel_fehlt", "abschnitte_5", "sagt_kurz", "bild_unbekannt", "bild_ohne_schlagwort", "schlagwort_29",
        "bild_beides", "bild_keines", "datei_ohne_ordner", "datei_hoch", "datei_endung", "datei_grosse_endung",
        "clip_eigen", "clip_mp4_mit_bewegung", "clip_ohne_bewegung", "clip_vier", "folie_unbekannt",
        "folie_mit_schlagwort", "avatar_nackt", "zeilenumbruch", "nul", "kein_objekt",
        # Nachbesserungswelle 1
        "datei_laufwerk_als_teil", "datei_laufwerk_im_namen", "datei_datenstrom", "datei_versteckt",
        "datei_punkte_leerzeichen", "datei_leerzeichen_am_ende", "datei_unterordner_mit_leerzeichen",
        "sagt_200_plus_leerraum", "kopf_leerraum_zu_lang", "zielgruppe_300_plus_leerzeichen",
        "bauanleitung_200_plus_leerzeichen", "einzeilig_nel", "einzeilig_zeilentrenner", "einzeilig_absatztrenner",
        "surrogat_hoch_im_thema", "surrogat_im_schluessel", "surrogat_paar_als_zeichen", "bauanleitung_laufwerk",
        "bauanleitung_kanal", "bauanleitung_heim", "bauanleitung_versteckt", "bauanleitung_schraegstrich_am_ende",
        "bauanleitung_unterordner",
        # Version 2
        "sagt_2_woerter", "sagt_31_woerter", "sagt_klein_am_anfang", "sagt_ziffer_am_anfang",
        "sagt_anfuehrung_am_anfang", "sagt_ohne_satzende", "sagt_ende_mit_anfuehrung", "sagt_leerraum_am_rand",
        "datei_ordner_auftrag", "folie_zeigt_gibt_es_nicht", "felder_fehlt", "felder_kein_objekt",
        "felder_fremdes_feld", "felder_titel_ohne_unterzeile", "felder_zahl_13_zeichen", "felder_erklaerung_81",
        "felder_zitat_ohne_von", "felder_punkte_einer", "felder_punkte_sechs", "felder_punkt_leer",
        "felder_punkt_zahl", "felder_zeilenumbruch", "worte_zu_wenige", "worte_zu_viele", "worte_untere_grenze",
        "worte_obere_grenze",
        # Version 2, weitere Bilder
        "weitere_bei_folie", "weitere_leer", "weitere_drei", "weitere_kein_objekt", "weitere_bild_folie",
        "weitere_schlagwort", "weitere_bild_beides", "weitere_bild_keines", "weitere_clip_ohne_bewegung",
        "weitere_clip_eigen", "weitere_avatar", "weitere_zeilenumbruch", "bei_leer", "bei_61", "bei_zahl",
        "bei_nur_teils", "bei_nicht_im_satz", "bei_vor_dem_bild_davor", "bei_nur_satzzeichen",
        "bei_gross_klein_und_satzzeichen", "bei_zweites_vorkommen", "drei_bilder_auf_drei_woertern", "motive_21",
        "clips_vier_mit_weitere",
        # Abschlusspruefung: ein Satz je Feld, "bei" ueber Satzzeichen, Grenzfaelle
        "clips_und_motive_zu_viele", "bei_ueber_gedankenstrich", "motive_20", "clips_drei", "bei_60",
        "sagt_30_woerter", "felder_punkte_zwei", "felder_punkte_fuenf", "version_fehlt",
    ):
        assert muss in namen, muss
    assert len(FAELLE) == 186


def test_basis_zeigt_alle_bildarten_und_beide_quellen():
    assert BASIS["sekunden"] == 30 and len(BASIS["abschnitte"]) == 8
    assert {a["bild"] for a in BASIS["abschnitte"]} == set(kv.BILDER)
    bilder = [a for a in BASIS["abschnitte"] if a["bild"] in ("bild", "clip")]
    assert any("datei" in a for a in bilder) and any("motiv" in a for a in bilder)
    weitere = [a["weitere"] for a in BASIS["abschnitte"] if "weitere" in a]
    assert any(all("bei" in e for e in w) for w in weitere)
    assert any(not any("bei" in e for e in w) for w in weitere)


@pytest.mark.parametrize("fall", FAELLE, ids=[f["name"] for f in FAELLE])
def test_vektoren(fall):
    objekt = _anwenden(BASIS, fall["aenderung"])
    fehler = kv.pruefen(objekt)
    assert (fehler == []) is fall["gueltig"], fehler
    if not fall["gueltig"] and "fehler_enthaelt" in fall:
        assert fall["fehler_enthaelt"] in fehler[0], fehler
    if "saetze" in fall:
        assert len(fehler) == fall["saetze"], fehler


def test_grenzfaelle_liegen_genau_auf_der_grenze():
    """Die gueltigen Grenzvektoren treffen ihre Grenze genau, nicht nur ungefaehr."""
    namen = ("motive_20", "clips_drei", "bei_60", "sagt_30_woerter", "felder_punkte_zwei", "felder_punkte_fuenf",
             "clips_und_motive_zu_viele")
    fall = {f["name"]: _anwenden(BASIS, f["aenderung"]) for f in FAELLE if f["name"] in namen}
    bilder = {n: [b for a in o["abschnitte"] for b in [a] + a.get("weitere", [])] for n, o in fall.items()}
    assert sum("motiv" in b for b in bilder["motive_20"]) == kv.MOTIVE_MAX
    assert sum(b["bild"] == "clip" and "bewegung" in b for b in bilder["clips_drei"]) == kv.CLIPS_MAX
    assert len(fall["bei_60"]["abschnitte"][2]["weitere"][0]["bei"]) == kv.BEI_MAX
    assert len(fall["sagt_30_woerter"]["abschnitte"][0]["sagt"].split()) == kv.WORTE_MAX
    assert len(fall["felder_punkte_zwei"]["abschnitte"][7]["felder"]["punkte"]) == kv.PUNKTE_MIN
    assert len(fall["felder_punkte_fuenf"]["abschnitte"][7]["felder"]["punkte"]) == kv.PUNKTE_MAX
    zu_viele = bilder["clips_und_motive_zu_viele"]
    assert sum(b["bild"] == "clip" and "bewegung" in b for b in zu_viele) > kv.CLIPS_MAX
    assert sum("motiv" in b for b in zu_viele) > kv.MOTIVE_MAX


def test_basis_ist_gueltig_und_wird_nicht_veraendert():
    objekt = copy.deepcopy(BASIS)
    vorher = copy.deepcopy(objekt)
    assert kv.pruefen(objekt) == []
    assert objekt == vorher


@pytest.mark.parametrize("objekt", [None, 3, "x", [], {"abschnitte": 3}, {"abschnitte": [None, 3, "x"]},
                                    {"\ud800": "\udfff"}, {"abschnitte": ["\udc00", {"\ud800": 1}]},
                                    {"bauanleitung": "Bauanleitungen/\ud800", "abschnitte": [{"datei": "\udfff"}]},
                                    {"version": 2, "abschnitte": [
                                        {"sagt": 3, "bild": "folie", "felder": 3},
                                        {"sagt": "A b c.", "bild": "folie", "folie": "stichpunkte",
                                         "felder": {"punkte": [None, 3]}}]},
                                    {"version": 2, "abschnitte": [{"sagt": "A b c.", "bild": "avatar",
                                                                   "weitere": [None, 3, {"bild": "bild", "bei": 3,
                                                                                         "motiv": None}]}]}])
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


def test_nul_und_surrogat_teilen_einen_satz():
    mit_nul = copy.deepcopy(BASIS)
    mit_nul["thema"] = "Wasser\x00sparen im Alltag"
    mit_surrogat = copy.deepcopy(BASIS)
    mit_surrogat["abschnitte"][2]["motiv"] = "Eine Sp\u00fclmaschine \udbff in einer hellen K\u00fcche"
    beide = copy.deepcopy(mit_nul)
    beide["abschnitte"][2]["motiv"] = mit_surrogat["abschnitte"][2]["motiv"]
    (satz,) = kv.pruefen(mit_nul)
    assert kv.pruefen(mit_surrogat) == [satz] and kv.pruefen(beide) == [satz]
    assert "U+0000" in satz and "U+D800" in satz and "U+DFFF" in satz


def test_hoechstlaenge_zaehlt_rohen_text_mindestlaenge_ohne_raender():
    objekt = copy.deepcopy(BASIS)
    objekt["abschnitte"][0]["sagt"] = "   " + "Aa bb ccc." + "   "      # 10 Zeichen, drei Woerter, ganzer Satz
    assert kv.pruefen(objekt) == []
    objekt["abschnitte"][0]["sagt"] = "   " + "Aa bb cc." + "   "
    assert kv.pruefen(objekt)[0].startswith('Abschnitt 1: "sagt"')
    objekt["abschnitte"][0]["sagt"] = "s" * kv.SAGT_MAX + " " * 1000
    assert kv.pruefen(objekt)[0].startswith('Abschnitt 1: "sagt"')
    doku = ast.get_docstring(ast.parse(MODUL.read_text(encoding="ascii")))
    assert "rohen" in doku and "strip" in doku


def test_anzahl_satz_nennt_beide_grenzen():
    objekt = copy.deepcopy(BASIS)
    objekt["sekunden"] = 90
    del objekt["abschnitte"][7]
    (satz,) = kv.pruefen(objekt)
    assert '"abschnitte"' in satz and "8" in satz and "24" in satz, satz


def test_version_1_ist_genau_ein_satz():
    objekt = copy.deepcopy(BASIS)
    objekt["version"] = 1
    objekt["abschnitte"][0]["sagt"] = "kurz"
    assert kv.pruefen(objekt) == ["Dieses Konzept hat die alte Form (Version 1). Lass es neu schreiben."]


def _kurz(a):
    """Abschnitt mit drei Woertern und ohne weitere Bilder (deren "bei" sonst nicht mehr im Satz stuende)."""
    return {k: w for k, w in a.items() if k != "weitere"} | {"sagt": "Eins zwei drei."}


def test_wortgrenzen_folgen_den_konstanten():
    assert (kv.WORTE_MIN, kv.WORTE_MAX) == (3, 30)
    assert (kv.WORTE_JE_10S_MIN, kv.WORTE_JE_10S_MAX) == (18, 32)
    objekt = copy.deepcopy(BASIS)
    objekt["abschnitte"] = [_kurz(a) for a in objekt["abschnitte"]]
    fehler = kv.pruefen(objekt)
    assert fehler == ['F\u00fcr 30 Sekunden braucht das Konzept 54 bis 96 W\u00f6rter in "sagt", nicht 24.']


def test_wortsatz_schweigt_bei_abschnittsfehlern():
    objekt = copy.deepcopy(BASIS)
    objekt["abschnitte"] = [_kurz(a) for a in objekt["abschnitte"]]
    objekt["abschnitte"][2]["sagt"] = "eins zwei drei."
    fehler = kv.pruefen(objekt)
    assert len(fehler) == 1 and fehler[0].startswith("Abschnitt 3: ")


def test_folienfelder_decken_die_vier_folien():
    assert set(kv.FOLIEN_FELDER) == set(kv.FOLIEN)
    for felder in kv.FOLIEN_FELDER.values():
        assert all(k == "punkte" or k in kv.FELD_MAX for k in felder)


@pytest.mark.parametrize("sagt, weitere, erwartet", [
    ("Eins zwei drei vier fuenf sechs.", [], [0]),
    ("Eins zwei drei vier fuenf sechs.", [{"bild": "avatar"}], [0, 3]),
    ("Eins zwei drei vier fuenf.", [{"bild": "avatar"}], [0, 3]),
    ("Eins zwei drei vier fuenf sechs sieben acht.", [{"bild": "avatar"}, {"bild": "avatar"}], [0, 3, 5]),
    ("Kundendaten, Vertraege, Gehaelter.", [{"bild": "avatar"}, {"bild": "avatar"}], [0, 1, 2]),
    ("Dein Team nutzt laengst KI, heimlich.", [{"bild": "avatar", "bei": "Heimlich"}], [0, 5]),
    ("Erst die Daten, dann die Daten der Kunden.", [{"bild": "avatar", "bei": "die Daten"},
                                                   {"bild": "avatar", "bei": "die daten"}], [0, 1, 4]),
    # "bei" woertlich ueber ein Wort nur aus Satzzeichen hinweg; die Zahlen zaehlen weiter nach sagt.split().
    ("Erst die Kiste \u2013 dann die Ablage f\u00fcr alle Zettel.", [{"bild": "avatar", "bei": "Kiste \u2013 dann"},
                                                                  {"bild": "avatar", "bei": "Ablage"}], [0, 2, 6]),
])
def test_bildfolge(sagt, weitere, erwartet):
    a = {"sagt": sagt, "bild": "avatar"}
    if weitere:
        a["weitere"] = weitere
    assert kv.bildfolge(a) == erwartet


@pytest.mark.parametrize("sagt, weitere, teil", [
    ("Eins zwei drei.", [{"bild": "avatar", "bei": "vier"}], "dahinter nicht vorkommen"),
    ("Eins zwei drei.", [{"bild": "avatar", "bei": "Eins"}], "dahinter nicht vorkommen"),
    ("Eins zwei drei.", [{"bild": "avatar", "bei": "\u2013 \u2026"}], "nennt kein Wort"),
    ("Eins zwei drei vier.", [{"bild": "avatar", "bei": "zwei"}, {"bild": "avatar"}], "Entweder nennen alle"),
    ("Eins zwei.", [{"bild": "avatar"}, {"bild": "avatar"}], "brauchen mindestens"),
])
def test_bildfolge_fehler(sagt, weitere, teil):
    ergebnis = kv.bildfolge({"sagt": sagt, "bild": "avatar", "weitere": weitere})
    assert isinstance(ergebnis, str) and teil in ergebnis
    assert not ergebnis.startswith("Abschnitt")


def test_bildfolge_der_basis_steigt_streng():
    for a in BASIS["abschnitte"]:
        folge = kv.bildfolge(a)
        assert isinstance(folge, list) and folge[0] == 0
        assert folge == sorted(set(folge)) and len(folge) == 1 + len(a.get("weitere", []))
        assert folge[-1] < len(a["sagt"].split())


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

