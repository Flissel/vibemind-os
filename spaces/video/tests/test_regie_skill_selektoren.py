"""Trifft jeder Selektor eines Stilblatts ein Element der Probe-Folien? (selektoren.py, Entscheidung E2)

Kein Render, kein Kindprozess: verglichen wird auf dem gebauten HTML mit html.parser der Standardbibliothek.
"""
from __future__ import annotations

import pytest

from spaces.marketing.claw import video_slides
from spaces.video.regie.skills.bildpruefung import PROBE_LAYOUTS
from spaces.video.regie.skills.probe import probe_html
from spaces.video.regie.skills.selektoren import SELEKTOR_KURZ, kurz, seite_lesen, selektoren, trifft, ungemessen
from spaces.video.regie.skills.skill import MUSTER_SKILL, skill_laden
from spaces.video.regie.skills.stilblatt import ERLAUBTE_KLASSEN

_SEITE = """<html><head><style>.a { color: red }</style></head><body>
<div id="szene" class="wurzel erklaer layout-v1">
  <div class="clip schritt v1 t-agenda"><div class="deko"></div>
    <div class="bewegung"><div class="inhalt">
      <ol class="agenda"><li class="erledigt"><span class="nr">1</span>Eins</li><li>Zwei<br>und</li>
        <li class="aktiv">Drei<img class="bild" src="x.png"></li></ol>
    </div></div>
  </div>
</div></body></html>"""


@pytest.fixture(scope="module")
def seite() -> list:
    return seite_lesen(_SEITE)


@pytest.mark.parametrize("selektor", [
    ".agenda", "ol", "ol.agenda", ".agenda li", ".agenda > li", ".inhalt .agenda li", ".wurzel .agenda li",
    ".layout-v1 .agenda li", ".v1 .agenda li", ".v1 .deko", "li:first-child", "li:last-child", ".agenda li.aktiv",
    "li.aktiv:last-child", "li:first-child .nr", ".agenda > li > .nr", "li .bild", "img.bild", ".deko:first-child",
    ".schritt > .bewegung .agenda", "  .agenda   li  ", ".agenda\n>\nli",
])
def test_trifft(seite: list, selektor: str) -> None:
    assert trifft(selektor, seite)


@pytest.mark.parametrize("selektor", [
    ".v2 .agenda li", ".layout-v2 .agenda li", ".mit-bild .kopf", ".agenda > .nr", ".wurzel > .agenda",
    "li.aktiv:first-child", "li.erledigt:last-child", ".nr:last-child .x", "span.agenda", ".bild li",
    ".agenda li.fehlt", "ul", ".deko .nummer",
])
def test_trifft_nicht(seite: list, selektor: str) -> None:
    assert not trifft(selektor, seite)


@pytest.mark.parametrize("selektor", [
    "", "   ", "*", ".agenda *", "#szene", "li[class]", ".agenda + li", ".agenda ~ li", "li::before", "li:hover",
    "li:nth-child(1)", ".agenda >", "> li", ".agenda li,", ".agenda > > li",
    "li:first-child:not(.x)", ".a\\:b", ".agenda.", "li ,li",
])
def test_unverstandenes_trifft_nichts(seite: list, selektor: str) -> None:
    assert not trifft(selektor, seite)


def test_wirft_nie(seite: list) -> None:
    for wert in (None, 3, b".agenda", [".agenda"]):
        assert trifft(wert, seite) is False           # type: ignore[arg-type]
    assert trifft(".agenda", []) is False


def test_leere_elemente_haben_keine_kinder() -> None:
    seite = seite_lesen('<div class="a"><img class="b"><span class="c">x</span><br/><i class="d"></i></div>')
    assert trifft(".a > .c", seite) and trifft(".a > .d", seite) and not trifft(".b .c", seite)
    assert trifft(".c:first-child", seite) is False and trifft("img:first-child", seite)
    assert trifft(".d:last-child", seite)


def test_ungeschlossene_und_fremde_endtags() -> None:
    seite = seite_lesen('<div class="a"><p class="b">eins<p class="c">zwei</div></span><b class="d"></b>')
    assert trifft(".a .c", seite) and trifft(".a .b", seite) and not trifft(".a .d", seite)


def test_selektoren_je_glied_ohne_keyframes() -> None:
    blatt = ("@keyframes skill-auf { from { opacity: 0; } }\n"
             ".rein, .codezeilen li { animation: skill-auf .4s ease-out both; }\n"
             "/* .kommentar { } */\n.v1 .deko { border-style: none; }\n")
    assert selektoren(blatt) == [".rein", ".codezeilen li", ".v1 .deko"]
    assert selektoren("") == [] and selektoren("@import 'a';") == [] and selektoren(3) == []   # type: ignore[arg-type]


def test_ungemessen_reihenfolge_und_einmal() -> None:
    seiten = [_SEITE, '<div class="kopf">x</div>']
    blatt = ".kopf, .x { text-align: left; }\n.agenda li, .x, .y { text-align: left; }\n"
    assert ungemessen(blatt, seiten) == [".x", ".y"]
    assert ungemessen(blatt, []) == [".kopf", ".x", ".agenda li", ".y"]


def test_kurz() -> None:
    assert kurz("  .a\n  >  .b ") == ".a > .b"
    lang = ".a " * 60
    assert len(kurz(lang)) == SELEKTOR_KURZ and kurz(lang).endswith("…")


def _probe_seiten(skill: object) -> list[str]:
    return [probe_html(v, skill, None, n) for v in video_slides.VORLAGEN for n in PROBE_LAYOUTS]   # type: ignore


def test_muster_skill_jeder_selektor_trifft() -> None:
    muster = skill_laden(MUSTER_SKILL)
    gesucht = [".rein", ".codezeilen li", ".codekarte", ".ausgang", ".v1 .deko", ".spalte", ".spalte.rechts",
               ".punkte .marke"]
    assert selektoren(muster.stilblatt) == gesucht
    assert ungemessen(muster.stilblatt, _probe_seiten(muster)) == []


def test_erlaubte_klassen_ohne_probe_folie() -> None:
    """Diese erlaubten Klassen zeigt keine der 27 Probe-Folien; ein Selektor, der eine von ihnen verlangt, laesst die
    Probe vor dem Render scheitern. Bild und Figur zeigt die Probe nicht (Bilder, Figur, Karte "Mehr dazu"), ebenso
    die Blende, den hellen Grund mit Leuchtmarker und den Ausschnitt eines Bildschirms."""
    gesehen = {k for html in _probe_seiten(skill_laden(MUSTER_SKILL)) for e in seite_lesen(html) for k in e.klassen}
    fehlend = [k for k in ERLAUBTE_KLASSEN if k not in gesehen]
    assert fehlend == ["bildschirm-bild", "mit-bild", "mit-mehr", "mehr", "popbild", "geht", "figur-gross",
                       "zahl-marker", "blende", "ein", "aus", "figur", "gross", "wippe", "m0", "m1", "m2",
                       "figurname"]
