"""Einschuebe aus Bild, Clip und Figur: ihre Regeln je Szene und im Video, und wie sie sich ueber die Folien legen.

Rein: keine Datei, kein Netz, kein Modell, kein Render.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any

import pytest

from spaces.marketing.claw import video_slides
from spaces.video.regie.werkzeuge import mischung as mischung_modul
from spaces.video.regie.werkzeuge.mischung import (BEWEGUNG_MAX, BEWEGUNG_MIN, EINSCHUEBE_MAX, MISCHUNG_FORM,
                                                   MOTIV_MAX, MOTIV_MIN, mischen, motiv_schluessel, neben_fehler,
                                                   pruefen, regel, video_fehler)
from spaces.video.tests.regie_werkzeug_hilfe import einschub, szene_text

BILD = szene_text(1)["bild"]                                    # Folien ab Satz 0 und 1, vier Saetze je 15 Woerter


def szene(*mischung: Any, nr: int = 2, saetze: tuple[int, ...] = (15, 15, 15, 15), **felder: Any) -> dict[str, Any]:
    text = " ".join("Und" + " so" * (n - 1) + "." for n in saetze)
    return szene_text(nr, sprechtext=text, mischung=list(mischung)) | felder


def fehler(roh: Any, mit_figur: bool = True, clip_erlaubt: bool = True) -> list[str]:
    return pruefen(roh, mit_figur=mit_figur, clip_erlaubt=clip_erlaubt)


def ohne(objekt: dict[str, Any], feld: str) -> dict[str, Any]:
    return {name: wert for name, wert in objekt.items() if name != feld}


def medien(*einschuebe: dict[str, Any], **arten: str) -> dict[str, tuple[str, str]]:
    """Je Einschub ein Medium seiner Art, ``clip`` laesst sich auf ``bildszene`` umstellen."""
    art = {"bild": "bildszene", "clip": "clipszene"} | arten
    return {motiv_schluessel(e): (art[e["art"]], f"medien/{i}.x") for i, e in enumerate(einschuebe)}


def folge(bild: dict[str, Any]) -> list[tuple[int, str]]:
    return [(schritt["ab_satz"], schritt["vorlage"]) for schritt in bild["schritte"]]


# --- mischen -----------------------------------------------------------------------------------


def test_einschub_am_selben_satz_ersetzt_die_folie() -> None:
    bild = einschub(0, unterzeile="Ein ruhiger Anfang")
    gemischt = mischen(BILD, [bild], medien(bild))
    assert folge(gemischt) == [(0, "bildszene"), (1, "stichpunkte")]
    assert gemischt["schritte"][0] == {"vorlage": "bildszene", "ab_satz": 0, "datei": "medien/0.x",
                                       "schlagwort": bild["schlagwort"], "unterzeile": "Ein ruhiger Anfang"}
    assert gemischt["schritte"][1] == BILD["schritte"][1]


def test_einschuebe_dazwischen_teilen_die_folie() -> None:
    clip, figur = einschub(2, "clip"), einschub(3, "figur")
    gemischt = mischen(BILD, [figur, clip], medien(clip))       # die Reihenfolge der Liste ist egal
    assert folge(gemischt) == [(0, "titel"), (1, "stichpunkte"), (2, "clipszene"), (3, "avatar")]
    assert gemischt["schritte"][3] == {"vorlage": "avatar", "ab_satz": 3, "schlagwort": figur["schlagwort"]}
    assert video_slides.bild_pruefen(gemischt, 4) == []


def test_ohne_medium_bleiben_die_folien() -> None:
    bild, clip = einschub(0), einschub(2, "clip")
    assert json.dumps(mischen(BILD, [bild, clip], {})) == json.dumps(BILD)
    assert json.dumps(mischen(BILD, [], medien(bild))) == json.dumps(BILD)
    assert folge(mischen(BILD, [bild, clip], medien(clip))) == [(0, "titel"), (1, "stichpunkte"), (2, "clipszene")]


def test_clip_wird_zum_bild_wenn_nur_das_startbild_da_ist() -> None:
    clip = einschub(2, "clip")
    schritt = mischen(BILD, [clip], medien(clip, clip="bildszene"))["schritte"][2]
    assert schritt["vorlage"] == "bildszene" and "motiv" not in schritt and "bewegung" not in schritt


def test_mischen_aendert_seine_eingaben_nicht() -> None:
    bild, mischung = copy.deepcopy(BILD), [einschub(0), einschub(2, "figur")]
    vorher = copy.deepcopy((bild, mischung))
    for dateien in (medien(mischung[0]), {}):
        mischen(bild, mischung, dateien)["schritte"][1]["punkte"].append("Neu")     # auch das Ergebnis ist eine Kopie
    assert (bild, mischung) == vorher


def test_schluessel_haengt_an_art_motiv_und_bewegung() -> None:
    clip = einschub(2, "clip")
    schluessel = motiv_schluessel(clip)
    assert re.fullmatch(r"[0-9a-f]{16}", schluessel)
    gleich = clip | {"motiv": "  " + clip["motiv"].replace(" ", " \t "), "ab_satz": 0, "schlagwort": "Anders"}
    assert motiv_schluessel(gleich) == schluessel
    andere = [clip | {"art": "bild"}, clip | {"motiv": clip["motiv"] + " outside"}, clip | {"bewegung": "slow pan"}]
    assert len({schluessel, *map(motiv_schluessel, andere)}) == 4


def test_bild_haengt_nur_am_motiv() -> None:
    """Das Startbild eines Clips gilt weiter, wenn sich nur die Bewegung oder die Art aendert."""
    clip, bild = einschub(2, "clip"), einschub(2)
    schluessel = mischung_modul.bild_schluessel
    assert schluessel(clip) == schluessel(clip | {"bewegung": "slow pan"})
    assert schluessel(clip) == schluessel(bild | {"motiv": clip["motiv"]}) != motiv_schluessel(clip)
    assert schluessel(bild) == motiv_schluessel(bild) != schluessel(clip)          # ein Bild behaelt seinen


def test_regel_passende_einschuebe_woertlich() -> None:
    (satz,) = [s for s in regel(True, None).replace("\n", " ").split(". ") if s.startswith("Schreibst du")]
    assert all(wort in satz for wort in ("wörtlich", "art", "motiv", "bewegung"))


# --- pruefen -----------------------------------------------------------------------------------


@pytest.mark.parametrize("gut", [
    szene(einschub(2)),
    szene(einschub(0, "clip"), einschub(3, "figur"), nr=1),
    szene(einschub(3, "figur"), einschub(2, "clip"), einschub(0)),
    szene(einschub(2, motiv="a" * MOTIV_MIN)), szene(einschub(2, motiv="a" * MOTIV_MAX)),
    szene(einschub(0), einschub(2, "clip", bewegung="a" * BEWEGUNG_MIN), saetze=(15, 15, 9, 9)),     # Clip mit 18
    szene(einschub(0), einschub(2, "clip", bewegung="a" * BEWEGUNG_MAX), saetze=(15, 15, 9, 9)),
    szene(einschub(2, schlagwort="a" * 28, unterzeile="b" * 60)), szene(einschub(2, unterzeile="")),
    szene(einschub(2), saetze=(6, 5, 5, 4)),                    # Folien genau 55 %, ein Schritt mit 5 Woertern
])
def test_gueltige_szene(gut: dict[str, Any]) -> None:
    assert fehler(gut) == [] and video_slides.bild_pruefen(gut["bild"], 4) == []


@pytest.mark.parametrize(("schlecht", "wort"), [
    (ohne(szene(), "mischung"), "mischung"), (szene(), "mischung"),
    (szene(*[einschub(i) for i in range(EINSCHUEBE_MAX + 1)]), "mischung"),
    (szene(einschub(2, art="film")), "art ist"),
    (szene(einschub(2, motiv="a" * (MOTIV_MIN - 1))), "motiv"),
    (szene(einschub(2, motiv="a" * (MOTIV_MAX + 1))), "motiv"),
    (szene(einschub(2, motiv=" " * 30)), "motiv"), (szene(ohne(einschub(2), "motiv")), "motiv"),
    (szene(einschub(2, motiv="two people talking\nat a table")), "motiv"),
    (szene(einschub(0), einschub(3, "clip", bewegung="zu kurz")), "bewegung"),
    (szene(einschub(0), einschub(3, "clip", bewegung="a" * (BEWEGUNG_MAX + 1))), "bewegung"),
    (szene(einschub(2, bewegung="the hand moves slowly")), "bewegung"),         # nur beim Clip
    (szene(einschub(0), einschub(3, "figur", motiv="two people talking at a table")), "motiv"),
    (szene(einschub(2, schlagwort="")), "schlagwort"), (szene(einschub(2, schlagwort="a" * 29)), "schlagwort"),
    (szene(einschub(0), ohne(einschub(3, "figur"), "schlagwort")), "schlagwort"),
    (szene(einschub(2, schlagwort="Nur 3 Punkte")), "Ziffer"), (szene(einschub(2, unterzeile="seit 2020")), "Ziffer"),
    (szene(einschub(2, unterzeile="b" * 61)), "unterzeile"),
    (szene(einschub(2, schlagwort="Ru\u202ehe")), "schlagwort"),
    (szene(einschub(2, datei="x.jpg")), "Unbekannte Angabe: datei"),
    (szene(einschub(0, "figur"), einschub(3, "figur")), "eine Figur"),
    (szene(einschub(0, "clip"), einschub(3, "clip")), "ein Clip"),
    (szene(einschub(0), einschub(2, motiv=einschub(0)["motiv"].upper())), "dasselbe Motiv"),
    (szene(einschub(2), nr=1), "Szene 1"), (szene(einschub(0, "figur"), einschub(2), nr=1), "Szene 1"),
    (szene(einschub(3)), "55 %"),
    (szene(einschub(0), einschub(1)), "Folie"),
    (szene(einschub(2), einschub(3), saetze=(10, 10, 20, 4)), "mindestens 5"),
    (szene(einschub(2, "clip")), "höchstens 18"),
    (szene(einschub(0), einschub(2, "figur")), "Die Figur ab Satz 2 trägt 30 Wörter, erlaubt sind höchstens 18"),
])
def test_je_regel_ein_satz(schlecht: dict[str, Any], wort: str) -> None:
    (satz,) = fehler(schlecht)
    assert wort in satz and satz.endswith(".")


def test_figur_und_clip_nur_wo_es_sie_gibt() -> None:
    (satz,) = fehler(szene(einschub(0), einschub(3, "figur")), mit_figur=False)
    assert "keine Figur" in satz
    (satz,) = fehler(szene(einschub(3, "clip"), einschub(2)), clip_erlaubt=False)
    assert "Clip" in satz


def test_hoechstens_fuenf_schritte() -> None:
    voll = szene_text(2, ["titel", "stichpunkte", "vergleich", "zitat"], sprechtext=" ".join(["Und so so so so."] * 8),
                      mischung=[einschub(4), einschub(5), einschub(6)])
    (satz,) = fehler(voll)
    assert "7 Schritte" in satz and "höchstens 5" in satz


def test_alles_auf_einmal() -> None:
    """Eine Szene hat nur zwei Versuche: Text und Aufteilung stehen in derselben Ablehnung."""
    saetze = fehler(szene(einschub(3, schlagwort="Nur 3", motiv="kurz"), nr=1))
    assert [any(wort in satz for satz in saetze) for wort in ("Ziffer", "motiv", "55 %", "Szene 1")] == [True] * 4


@pytest.mark.parametrize("muell", [
    None, "x", 7, True, {}, {"ab_satz": 0}, [1], [None], [[]], ["x", {}], [{}], [einschub(2, ab_satz=True)],
    [einschub(4)], [einschub(-1)], [einschub(2, ab_satz=2.0)], [einschub(2, ab_satz="2")],
    [einschub(2), einschub(2, "figur")], [einschub(2, art=["bild"])], [einschub(2, motiv=5)],
    [einschub(2, schlagwort=None)], [einschub(2, unterzeile=[1])],
    [einschub(2) | {"x" * 500: 1, "a\nb": 2}], [einschub(2, motiv="\ud800" * 30)],
])
def test_unsinn_gibt_saetze_und_wirft_nie(muell: Any) -> None:
    saetze = fehler(szene() | {"mischung": muell})
    assert saetze and all(isinstance(satz, str) and len(satz) < 300 and "\n" not in satz for satz in saetze)


@pytest.mark.parametrize("roh", [None, 7, {}, {"mischung": [einschub(0)]},
                                 {"mischung": [einschub(0)], "sprechtext": 5, "bild": "x", "nr": []},
                                 szene(einschub(2)) | {"bild": {"schritte": [None, 3]}},
                                 szene(einschub(2)) | {"bild": {"schritte": [{"vorlage": ["titel"]}, {}]}}])
def test_kaputte_szene_wirft_nie(roh: Any) -> None:
    assert fehler(roh)


def test_laenge_zaehlt_ohne_rand() -> None:
    kurz, lang = "a" * (MOTIV_MIN - 1), "a" * MOTIV_MAX
    (satz,) = fehler(szene(einschub(2, motiv=f"   {kurz}   ")))
    assert f"hat {MOTIV_MIN - 1} Zeichen" in satz
    assert fehler(szene(einschub(2, motiv=f"  {lang}  ", schlagwort=f" {'b' * 28} ", unterzeile=f"{'c' * 60} "))) == []


def test_leere_unterzeile_kommt_nicht_aufs_bild() -> None:
    bild = einschub(2, schlagwort=" In Ruhe ", unterzeile="   ")
    assert fehler(szene(bild)) == []
    schritt = mischen(BILD, [bild], medien(bild))["schritte"][2]
    assert schritt["schlagwort"] == "In Ruhe" and "unterzeile" not in schritt


@pytest.mark.parametrize(("saetze", "stellen"), [
    ((10, 10, 10, 10), (0, 3)), ((12, 7, 9, 12), (0, 3)), ((8, 6, 7, 5, 7, 7), (0, 3, 5)),
    ((15, 15, 15, 15), (0, 3)), ((18, 12, 16, 14), (0, 3)), ((10, 12, 9, 11, 8, 10), (0, 3, 5)),
    ((15, 15, 15, 15, 15, 15), (0, 3, 5)), ((22, 18, 17, 16, 17), (0, 2, 4)),
    ((13, 12, 14, 13, 12, 13, 13), (0, 3, 6))])
def test_regeln_bleiben_bei_ueblichen_laengen_erfuellbar(saetze: tuple[int, ...], stellen: tuple[int, ...]) -> None:
    """40, 60 und 90 Woerter je Szene mit Folien ab Satz 0 und 1, die Figur am letzten Satz."""
    assert sum(saetze) in (40, 60, 90)
    *vorn, letzte = stellen
    mit = [*(einschub(ab, motiv=f"a quiet harbour, view {ab}") for ab in vorn), einschub(letzte, "figur")]
    assert fehler(szene(*mit, nr=1, saetze=saetze)) == []


# --- video_fehler ------------------------------------------------------------------------------


def test_gleiches_motiv_meldet_die_spaetere_szene() -> None:
    motiv = einschub(2)["motiv"]
    szenen = {5: szene(einschub(2, motiv=f" {motiv.upper().replace(' ', '  ')}"), nr=5), 2: szene(einschub(2), nr=2),
              3: szene(einschub(2, motiv="an empty platform at night"), nr=3), 4: szene_text(4)}
    ergebnis = video_fehler(szenen)
    assert list(ergebnis) == [5] and len(ergebnis[5]) == 1 and "Szene 2" in ergebnis[5][0]
    assert video_fehler(ohne(szenen, 5)) == video_fehler({}) == {}


def test_bild_und_clip_mit_demselben_motiv_sind_doppelt() -> None:
    clip = einschub(3, "clip", motiv=einschub(2)["motiv"])
    assert list(video_fehler({1: szene(einschub(2)), 2: szene(clip)})) == [2]


def test_schlusspunkt_macht_kein_neues_motiv() -> None:
    """Fuer ``medien.gehoert_zu`` ist es dasselbe Bild."""
    motiv = einschub(2)["motiv"].rstrip(".")
    ohne_punkt, mit_punkt = einschub(2, motiv=motiv), einschub(3, motiv=f"{motiv}. ")
    assert list(video_fehler({1: szene(ohne_punkt), 2: szene(mit_punkt)})) == [2]
    assert any("dasselbe Motiv" in satz for satz in fehler(szene(ohne_punkt, mit_punkt)))
    assert video_fehler({1: szene(ohne_punkt), 2: szene(einschub(2, motiv=f"{motiv} at night."))}) == {}


def test_dritter_clip_meldet_die_spaeteste_szene() -> None:
    szenen = {nr: szene(einschub(3, "clip", motiv=f"a quiet harbour, view {nr}"), nr=nr) for nr in (7, 2, 4)}
    ergebnis = video_fehler(szenen)
    assert list(ergebnis) == [7] and "2 Clips" in ergebnis[7][0]
    assert video_fehler(ohne(szenen, 4)) == {}
    assert list(video_fehler(szenen, zuerst=[7])) == [4]        # die 7 steht fest, es trifft die spaetere der anderen


@pytest.mark.parametrize("muell", [None, "x", [1], [{}], [einschub(2, motiv=5)], [einschub(2, art=["clip"])]])
def test_nachbarn_werfen_nie(muell: Any) -> None:
    assert neben_fehler({"mischung": muell}, {1: szene(einschub(2))}) == neben_fehler({}, {}) == []


# --- Regeltext ---------------------------------------------------------------------------------


def test_regel_nennt_nur_was_es_gibt() -> None:
    voll = regel(True, None)
    for wort in ("mischung", "55 %", "höchstens 18", "Figur", "höchstens 2 Clips", "Szene 1", "Logos"):
        assert wort in voll, wort
    assert voll.count("höchstens 18 Wörter") == 2 and "letzten Satz" in voll       # Clip und Figur
    assert "keine Figur" in regel(False, None) and "nur in diesen Szenen: 1, 4" in regel(True, [1, 4])
    assert "keine Clips" in regel(True, [])


def test_beispiel_im_regeltext_gilt() -> None:
    """Das Beispiel ist fuer eine Szene mit vier Saetzen; die Form nennt alle Felder."""
    beispiel = json.loads(re.search(r"\[\{.*\}\]", regel(False, []), re.S).group())
    assert pruefen(szene(*beispiel, nr=1), mit_figur=False, clip_erlaubt=False) == []
    assert all(f'"{feld}"' in MISCHUNG_FORM for feld in ("ab_satz", "art", "motiv", "bewegung", "schlagwort",
                                                         "unterzeile"))
