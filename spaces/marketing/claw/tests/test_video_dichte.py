"""Dichte der Folien (08.12.2026, Sichtprobe T7): viel Text wird kleiner, damit er zwischen Kopf und Leuchtlinie
passt; wenig Text bleibt so gross wie bisher. Code passt in die Breite seiner Karte."""
import re

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S
from spaces.marketing.claw.video_slides import (DICHTE_MIN, PUNKT_MAX, ZEILE_MAX, bild_pruefen, komposition,
                                                zeitplan)

ERKLAER = {"firma": "Pexon Consulting GmbH", "titel": "KI-Einführung", "stufe": "Der erste Anwendungsfall",
           "stufe_nr": 2, "stufen": 4, "figur": "tux", "figur_name": "Tux"}
MODI = ("ohne", "erklaer", "gross")
LAYOUTS = [(m, v) for m in MODI for v in (0, 1, 2)]


def _text(laenge: int, wort: str = "Wortlaut") -> str:
    """Deutscher Satz aus gewoehnlichen Woertern, genau `laenge` Zeichen lang."""
    s = ""
    while len(s) < laenge:
        s += (" " if s else "") + wort
    return s[:laenge].rstrip() + "x" * (laenge - len(s[:laenge].rstrip()))


P80, Z60 = _text(PUNKT_MAX), _text(ZEILE_MAX)
PROBE_PUNKTE = ["Ein konkretes Geschäftsproblem mit messbarem Nutzen auswählen",
                "Vorhandene Daten prüfen, bevor Werkzeuge gekauft werden",
                "Eine verantwortliche Person aus der Fachabteilung benennen",
                "Nach vier Wochen ehrlich bewerten und dann erst ausweiten"]
SCHLIMM = {
    "stichpunkte": {"ueberschrift": Z60, "punkte": [P80] * 5},
    "vergleich": {"links": {"titel": Z60, "punkte": [P80] * 4}, "rechts": {"titel": Z60, "punkte": [P80] * 4}},
    "agenda": {"punkte": [P80] * 3, "aktiv": 2},
}


def html(schritte, variante=0, modus="ohne"):
    erklaer = None if modus == "ohne" else {**ERKLAER, "figur_gross": modus == "gross"}
    plan = zeitplan({"schritte": schritte}, SAETZE_1_2_3, 6.0)
    return komposition({"bildart": "slide", "variante": variante}, plan, {}, "ton.wav", 6.0, erklaer=erklaer)


def dichte(vorlage, felder, variante=0, modus="ohne"):
    seite = html([S("titel", 0), S(vorlage, 1, **felder)], variante, modus)
    teil = seite.split(f' t-{vorlage}" data-start')[1]
    return float(re.search(r'<div class="inhalt" style="--k:([0-9.]+)"', teil).group(1))


def test_schlimmste_faelle_sind_gueltige_bildplaene():
    for vorlage, felder in SCHLIMM.items():
        assert bild_pruefen({"schritte": [S("titel", 0), S(vorlage, 1, **felder)]}, 3) == [], vorlage
    assert len(P80) == PUNKT_MAX and len(Z60) == ZEILE_MAX


@pytest.mark.parametrize("modus, variante", LAYOUTS)
def test_wenig_text_bleibt_gross(modus, variante):
    assert dichte("stichpunkte", {"ueberschrift": "Drei Dinge", "punkte": ["Klein anfangen", "Ehrlich messen"]},
                  variante, modus) == 1.0
    assert dichte("vergleich", {}, variante, modus) == 1.0
    assert dichte("agenda", {"punkte": ["Ausgangslage", "Anwendungsfall", "Betrieb"], "aktiv": 1},
                  variante, modus) == 1.0


@pytest.mark.parametrize("modus, variante", LAYOUTS)
@pytest.mark.parametrize("vorlage", sorted(SCHLIMM))
def test_viel_text_passt_in_den_platz(vorlage, modus, variante):
    k = dichte(vorlage, SCHLIMM[vorlage], variante, modus)
    assert DICHTE_MIN <= k < 1.0
    felder = {**S(vorlage, 1), **SCHLIMM[vorlage]}
    assert video_slides._hoehe(vorlage, felder, variante, modus, k) <= video_slides._HOEHE[modus][variante]


@pytest.mark.parametrize("variante", [0, 1])
@pytest.mark.parametrize("modus", ["erklaer", "gross"])
def test_probe_stichpunkte_im_erklaervideo_werden_dichter(modus, variante):
    """T7 Befund 1/2: vier Punkte um 60 Zeichen liefen unter das Schild und ueber die Leuchtlinie."""
    k = dichte("stichpunkte", {"ueberschrift": "Worauf es beim ersten KI-Projekt ankommt", "punkte": PROBE_PUNKTE},
               variante, modus)
    assert k < 1.0


def test_probe_vergleich_v2_mit_grosser_figur_wird_dichter():
    """T7 Befund 4: zwei gestapelte Bloecke neben der grossen Figur waren zu hoch."""
    felder = {"links": {"titel": "Ohne klaren Plan", "punkte": ["Viele Einzelversuche in verschiedenen Abteilungen",
                                                                 "Kein messbares Ziel und kein Budgetrahmen",
                                                                 "Frust im Team nach den ersten Rückschlägen"]},
              "rechts": {"titel": "Mit klarem Plan", "punkte": ["Ein Anwendungsfall mit eindeutigem Nutzen",
                                                                "Kennzahl und Zeitrahmen vorab vereinbart",
                                                                "Schnelle Akzeptanz, weil das Team mitentscheidet"]}}
    assert dichte("vergleich", felder, 2, "gross") < 1.0
    assert dichte("vergleich", felder, 0, "ohne") == 1.0        # nebeneinander auf voller Breite passt es


def test_mehr_text_wird_nie_groesser():
    for modus, variante in LAYOUTS:
        ks = [dichte("stichpunkte", {"ueberschrift": "Kopf", "punkte": PROBE_PUNKTE[:n] + [P80] * (n > 4)},
                     variante, modus) for n in (2, 3, 4, 5)]
        assert ks == sorted(ks, reverse=True), (modus, variante, ks)


def test_zeilen_umbruch_nach_woertern_und_ueberlange_woerter():
    px = 10 / video_slides._ZEICHEN_EM          # genau 10 Zeichen je Zeile bei Breite 100
    assert video_slides._zeilen("", 100, px) == 1
    assert video_slides._zeilen("eins zwei", 100, px) == 1
    assert video_slides._zeilen("eins zwei drei", 100, px) == 2
    assert video_slides._zeilen("x" * 25, 100, px) == 3                       # overflow-wrap: anywhere
    assert video_slides._zeilen("ab " + "x" * 25, 100, px) == 4


def test_stil_skaliert_die_dichten_vorlagen():
    css = (video_slides._ORDNER / "stil.css").read_text(encoding="utf-8")
    for regel in (r"\.punkte li \{[^}]*font-size: calc\(64px \* var\(--k, 1\)\)",
                  r"\.spalte \.punkte li \{[^}]*font-size: calc\(48px \* var\(--k, 1\)\)",
                  r"\.agenda li \{[^}]*font-size: calc\(76px \* var\(--k, 1\)\)",
                  r"\.kopf\.mittel \{[^}]*font-size: calc\(80px \* var\(--s, 1\) \* var\(--k, 1\)\)"):
        assert re.search(regel, css), regel
    for vorlage in ("stichpunkte", "vergleich", "agenda"):
        assert '<div class="inhalt" style="--k:%%k%%">' in (video_slides._ORDNER / f"{vorlage}.html").read_text(
            encoding="utf-8")


def test_ueberschriften_bleiben_groesser_als_die_punkte():
    """T7b: die Laengen-Skala der Ueberschrift kam zur Dichte hinzu, und 60 Zeichen standen kleiner als die Punkte."""
    seite = html([S("titel", 0), S("stichpunkte", 1, **SCHLIMM["stichpunkte"])], 0, "gross")
    s = float(re.search(r'<h2 class="kopf mittel rein" style="--s:([0-9.]+)"', seite.split("t-stichpunkte\" data")[1])
              .group(1))
    assert 80 * s > 64 and 76 * s > 52                              # v0/v1 und v2 (stil.css)
    seite = html([S("titel", 0), S("vergleich", 1, **SCHLIMM["vergleich"])], 2, "gross")
    for s in re.findall(r'<h3 class="spaltentitel" style="--s:([0-9.]+)"', seite):
        assert 66 * float(s) >= 48 and 60 * float(s) >= 45


def test_langer_dateiname_passt_in_eine_zeile_der_codekarte():
    datei = "vibemind-os/spaces/sales/claw/" + "a" * 50
    seite = html([S("titel", 0), S("code", 1, datei=datei)], 2, "gross")
    assert f'<div class="codekarte rein" style="--d:.2s;--datei:{len(datei)}">' in seite
    css = (video_slides._ORDNER / "erklaer.css").read_text(encoding="utf-8")
    assert re.search(r"\.codekarte \.datei \{[^}]*font-size: min\(26px, calc\(100cqw / \(var\(--datei, 40\) \* 0\.56\)\)\)",
                     css)


# --- Code: Breite folgt der laengsten Zeile ------------------------------------------------------

def test_code_nennt_die_laengste_zeile_und_die_karte_misst_ihre_breite():
    zeilen = ["def f():", "    return " + "x" * 68]          # 79 Zeichen, wie in der Probe
    seite = html([S("titel", 0), S("code", 1, zeilen=zeilen, markiert=[])], 2, "gross")
    assert '<ol class="codezeilen" style="--s:1.00;--zeichen:79">' in seite
    css = (video_slides._ORDNER / "erklaer.css").read_text(encoding="utf-8")
    # mit container-type nimmt die Karte ihre Breite nicht mehr aus dem Inhalt: im zentrierten v1 fiel sie sonst auf
    # ihren Innenabstand zusammen (T7b), darum eine feste Breite
    assert re.search(r"\.codekarte \{[^}]*width: 100%;[^}]*container-type: inline-size", css)
    assert re.search(r"\.codezeilen \{[^}]*font-size: min\(calc\(var\(--code-px\) \* var\(--s, 1\)\), "
                     r"calc\(\(100cqw - 92px\) / \(var\(--zeichen, 60\) \* 0\.61\)\)\)", css)
    assert re.search(r"\.codezeilen \{[^}]*font-variant-ligatures: none", css)   # -> bleibt ->, nicht ein Pfeil


# --- Ausgaenge: gleiche Schriftgroesse auf allen drei Karten --------------------------------------

def test_ausgaenge_haben_eine_gemeinsame_schriftgroesse():
    seite = html([S("titel", 0), S("ausgaenge", 1, tiefer="Beispiel: Angebotsentwurf mit KI in zehn Minuten",
                                   seitlich="Datenschutz richtig einordnen", zurueck="Hauptvideo")])
    skalen = re.findall(r'<h3 class="ziel" style="--s:([0-9.]+)"', seite)
    assert len(skalen) == 3 and len(set(skalen)) == 1
    assert skalen[0] == "0.80"              # nur das lange Wort (15 Zeichen) verkleinert, nicht die Satzlaenge
