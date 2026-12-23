"""Hochformat ohne Beschriftung der Figur (Wunsch des Betreibers, 22.12.2026): im Kurzvideo zeigt der Erklaer-Rahmen
weder den Namen noch das Schild der Figur, in keinem Hochformat-Modus, mit und ohne Takt. Das Querformat bleibt."""
from __future__ import annotations

import pytest

from spaces.marketing.claw import video_slides as vsl
from spaces.marketing.workers.video_stimme import Satz
from spaces.marketing.workers.video_worte import Wort


def _satz(start, *worte):     # worte: (text, anfang, ende) in Szenenzeit
    return Satz(" ".join(w[0] for w in worte), start, worte[-1][2] + 0.06 - start,
                worte=[Wort(*w) for w in worte])


SAETZE = [_satz(0.30, ("Erster", 0.34, 0.80), ("Satz", 0.80, 1.30), ("hier.", 1.30, 1.84)),
          _satz(2.20, ("Zweiter", 2.24, 2.70), ("Satz.", 2.70, 3.30))]
DAUER = 4.0
MARKE = {"akzent": "#22AA66"}

NAME, SCHILD = "Name der Figur", "Schild-Text"
ERKLAER = {"firma": "Eine Firma", "titel": "Ein Thema", "stufe": "Der erste Schritt", "stufe_nr": 1, "stufen": 2,
           "figur": "testfigur", "figur_name": NAME, "schild": SCHILD}

# Bildplan mit einer Folie (titel) und einem Vollbild-Schritt (bildszene)
BILD = {"schritte": [{"vorlage": "titel", "ab_satz": 0, "zeile": "Die Zeile", "unterzeile": "Darunter"},
                     {"vorlage": "bildszene", "ab_satz": 1, "datei": "a/2.png", "schlagwort": "Ein Schlagwort"}]}

# Hochformat-Modus aus komposition: ohne Rahmen "hoch", mit kleiner Figur "hoch_erklaer", mit grosser "hoch_gross"
MODI = {"hoch": None, "hoch_erklaer": {**ERKLAER, "figur_gross": False}, "hoch_gross": {**ERKLAER, "figur_gross": True}}


@pytest.fixture
def figur_ordner(tmp_path, monkeypatch):
    """Drei Mundbilder der Testfigur in einem eigenen Ordner (nur Kopfbytes, keine echten Bilder), damit
    figur_dateien sie findet, unabhaengig von den Bildern im Repository."""
    ordner = tmp_path / "figuren"
    (ordner / ERKLAER["figur"]).mkdir(parents=True)
    for name in vsl.MUNDBILDER:
        (ordner / ERKLAER["figur"] / f"{name}.png").write_bytes(b"\x89PNG")
    monkeypatch.setattr(vsl, "FIGUREN_ORDNER", ordner)
    assert len(vsl.figur_dateien(ERKLAER["figur"])) == 3
    return ordner


def _html(erklaer, takt, szene=None):
    szene = {"format": "hoch"} if szene is None else szene
    plan = vsl.zeitplan(BILD, SAETZE, DAUER, takt=takt)
    for i, p in enumerate(plan, 1):
        if p.vorlage == "bildszene":
            p.felder = {**p.felder, "bild_name": f"bild{i}.png"}
    return vsl.komposition(szene, plan, MARKE, "ton.wav", DAUER, erklaer=erklaer,
                           saetze=SAETZE if takt else None)


def _ohne_beschriftung(html, *texte):
    # das Element fehlt im Koerper; die Regeln .erklaer .figurname aus erklaer.css bleiben im Stil, denn das
    # Querformat braucht sie byte-gleich. Name und Schild fehlen im ganzen HTML.
    assert "figurname" not in html.split("<body>", 1)[1]
    klein = html.casefold()
    for text in texte:
        assert text.casefold() not in klein


@pytest.mark.parametrize("takt", [False, True])
@pytest.mark.parametrize("modus", sorted(MODI))
def test_hochformat_ohne_name_und_schild_der_figur(figur_ordner, modus, takt):
    html = _html(MODI[modus], takt)
    assert ("ut-block" in html) is takt                                  # der Takt greift wirklich
    assert "t-titel" in html and "t-bildszene" in html                 # eine Folie und ein Vollbild-Schritt
    _ohne_beschriftung(html, NAME, SCHILD)
    if MODI[modus] is not None:
        koerper = html.split("<body>", 1)[1]
        assert ("figur-gross" in koerper) is (modus == "hoch_gross")   # der Modus ist der genannte (Klasse der Wurzel)
        assert 'class="figur' in html and '<div class="kopfzeile">' in html
        # die Teile des Rahmens ausser der Beschriftung bleiben
        assert '<div class="schild">Der erste Schritt</div>' in html and '<div class="leuchtlinie"></div>' in html
        assert "Ein Thema · Stufe 1/2" in html and 'src="figur_offen.png"' in html


@pytest.mark.parametrize("takt", [False, True])
@pytest.mark.parametrize("modus", ["hoch_erklaer", "hoch_gross"])
def test_hochformat_ohne_eigenes_und_ohne_vorgabe_schild(figur_ordner, modus, takt):
    eigen = _html({**MODI[modus], "schild": "Maskottchen"}, takt)
    _ohne_beschriftung(eigen, NAME, "Maskottchen")
    vorgabe = {k: v for k, v in MODI[modus].items() if k != "schild"}       # ohne Feld die Vorgabe "KI-Figur"
    _ohne_beschriftung(_html(vorgabe, takt), NAME, "KI-Figur")


@pytest.mark.parametrize("gross", [False, True])
def test_querformat_zeigt_name_und_schild_wie_heute(figur_ordner, gross):
    html = _html({**ERKLAER, "figur_gross": gross}, False, szene={"variante": 0})
    klasse = "figurname gross" if gross else "figurname"
    assert f'<div class="{klasse}">{NAME} · <b>{SCHILD}</b></div>' in html
    vorgabe = {k: v for k, v in ERKLAER.items() if k != "schild"}
    assert f"{NAME} · <b>KI-Figur</b></div>" in _html(vorgabe, False, szene={"variante": 0})


RAHMEN_HEUTE = (
    '<div class="kopfzeile"><span class="firma">Eine Firma</span><img class="logo" src="logo.png" alt=""></div>\n'
    '<div class="schild">Der erste Schritt</div>\n'
    '<div class="stufen"><span>Ein Thema · Stufe 1/2</span><i class="an"></i><i class=""></i></div>\n'
    '<div class="leuchtlinie"></div>\n'
    '<div class="figur gross"><div class="wippe"><img class="m0" src="figur_zu.png" alt="">'
    '<img class="m1" src="figur_halb.png" alt=""><img class="m2" src="figur_offen.png" alt=""></div></div>\n'
    '<div class="figurname gross">Name der Figur · <b>Schild-Text</b></div>')


def test_erklaer_rahmen_ohne_schalter_wie_heute(figur_ordner):
    erklaer = {**ERKLAER, "figur_gross": True}
    assert vsl._erklaer_rahmen(erklaer, "logo.png") == RAHMEN_HEUTE


def test_erklaer_rahmen_mit_schalter_ohne_beschriftung(figur_ordner):
    erklaer = {**ERKLAER, "figur_gross": True}
    assert vsl._erklaer_rahmen(erklaer, "logo.png", beschriftung=True) == RAHMEN_HEUTE
    ohne = vsl._erklaer_rahmen(erklaer, "logo.png", beschriftung=False)
    assert ohne == RAHMEN_HEUTE.rsplit("\n", 1)[0]          # nur die Zeile mit Name und Schild faellt weg
