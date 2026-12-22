"""Trifft jeder Selektor eines Stilblatts ein Element der Probe-Folien? (selektoren.py, Entscheidungen E2, H, I)

Kein Render, kein Kindprozess: verglichen wird auf dem gebauten HTML mit html.parser der Standardbibliothek.
"""
from __future__ import annotations

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.video_slides import Schritt
from spaces.video.regie.skills import grenzen
from spaces.video.regie.skills.bildpruefung import PROBE_LAYOUTS
from spaces.video.regie.skills.huelle import szene_html
from spaces.video.regie.skills.probe import PROBE_DAUER_S, PROBE_ERKLAER, probe_html, probe_inhalt, probe_szene
from spaces.video.regie.skills.selektoren import (KEIN_TREFFER, KOMMENTAR, SELEKTOR_KURZ, ZUSTAND, ZUSTANDS_KLASSEN,
                                                  Ungemessen, kurz, mit_kommentar, seite_lesen, selektoren,
                                                  sichtbarer_anfang, trifft, ungemessen, ungemessen_gruende,
                                                  zustands_klasse)
from spaces.video.regie.skills.skill import MUSTER_SKILL, skill_laden
from spaces.video.regie.skills.stilblatt import ERLAUBTE_KLASSEN, stilblatt_pruefen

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


@pytest.mark.parametrize("html", [
    '<div class="a"><p class="b">eins<p class="c">zwei</p></p></div>',          # <p> schliesst <p> von selbst
    '<div class="a"><p class="b">eins<div class="c">zwei</div></p></div>',      # <div> schliesst <p>
    '<ul class="a"><li class="b">eins<li class="c">zwei</li></li></ul>',         # <li> schliesst <li>
    '<div class="a"><span class="c">x</div></span>',                             # Ende-Tag passt nicht
    '<div class="a"><span class="c">x</span></div></span>',                      # Ende-Tag ohne offenes Element
    '<div class="a"><span class="c">x</span>',                                    # bleibt offen
    '<div class="a"><span class="c" class="d">x</span></div>',                  # zweimal class
    '<div class="a"><div class="c"/></div>',                                      # <div/> ist offen
    '<div class="a"><a class="c"><a class="d">x</a></a></div>',                  # <a> in <a>
], ids=["p-p", "p-div", "li-li", "falsches-ende", "fremdes-ende", "offen", "zwei-class", "div-leer", "a-a"])
def test_unlesbare_seite_trifft_nichts(html: str) -> None:
    """Was ein Browser von selbst schliessen oder anders lesen wuerde, baut der Leser nicht nach: kein Treffer."""
    assert seite_lesen(html) == []
    assert not trifft(".a", seite_lesen(html)) and not trifft(".c", seite_lesen(html))


def test_lesbare_verschachtelung() -> None:
    seite = seite_lesen('<ul class="a"><li class="b"><ol><li class="c">x</li></ol></li></ul><p class="d">y</p>')
    assert trifft(".a > .b .c", seite) and trifft(".b > ol > .c", seite) and trifft(".d", seite)
    assert seite_lesen("") == [] and seite_lesen(3) == []                       # type: ignore[arg-type]


@pytest.mark.parametrize("vorlage", grenzen.VORLAGEN)
@pytest.mark.parametrize("layout", PROBE_LAYOUTS)
def test_probe_folien_sind_lesbar(vorlage: str, layout: int) -> None:
    assert seite_lesen(probe_html(vorlage, skill_laden(MUSTER_SKILL), None, layout)) != []


def test_selektoren_je_glied_ohne_keyframes() -> None:
    blatt = ("@keyframes skill-auf { from { opacity: 0; } }\n"
             ".rein, .codezeilen li { animation: skill-auf .4s ease-out both; }\n"
             "/* .kommentar { } */\n.v1 .deko { border-style: none; }\n")
    assert selektoren(blatt) == [".rein", ".codezeilen li", ".v1 .deko"]
    assert selektoren("") == [] and selektoren("@import 'a';") == [] and selektoren(3) == []   # type: ignore[arg-type]


def test_ungemessen_reihenfolge_und_einmal() -> None:
    seiten = [_SEITE, '<div class="kopf">x</div>']
    blatt = ".kopf, .x { font-style: italic; }\n.agenda li, .x, .y { font-style: italic; }\n"
    assert ungemessen(blatt, seiten) == [".x", ".y"]
    assert ungemessen(blatt, []) == [".kopf", ".x", ".agenda li", ".y"]


def test_zustands_klassen() -> None:
    assert ZUSTANDS_KLASSEN == ("zoom",)
    assert all(k in ERLAUBTE_KLASSEN for k in ZUSTANDS_KLASSEN)
    assert zustands_klasse(".zoom .rein") == "zoom" and zustands_klasse(".bewegung.zoom > .inhalt") == "zoom"
    assert zustands_klasse("div.zoom .kopf:first-child") == "zoom"
    assert zustands_klasse(".zoomer .rein") is None and zustands_klasse(".rein") is None
    assert zustands_klasse("zoom .rein") is None and zustands_klasse(".zoom ~ .rein") is None   # unverstanden
    assert zustands_klasse(None) is None                                          # type: ignore[arg-type]


_STAND = "{ font-style: italic; }"


@pytest.mark.parametrize("blatt, betroffen", [
    (f".agenda/**/li {_STAND}", [".agenda li"]),
    (f".kopf/* x */.mittel {_STAND}", [".kopf .mittel"]),
    (f".kopf /* x */ {_STAND}", [".kopf"]),
    (f".kopf/**/{_STAND}", [".kopf"]),
    (f".kopf, /* x */ .mittel {_STAND}", [".kopf", ".mittel"]),
    (f".a {_STAND}\n.kopf/**/.mittel, .zitat {_STAND}\n.b {_STAND}", [".kopf .mittel", ".zitat"]),
    (f"/* vorn */ .kopf {_STAND}", []),
    (f"/* eins */\n/* zwei */\n\t.kopf {_STAND}", []),
    (f".kopf {_STAND} /* nach der Regel */ .zitat {_STAND}", []),
    (f"/* vor keyframes */\n@keyframes skill-a {{ /* x */ from {{ opacity: 0; }} }}\n.kopf {_STAND}", []),
    (".kopf { font-style: /* im Rumpf */ italic; }", []),
    ("", []),
])
def test_kommentar_im_selektor(blatt: str, betroffen: list[str]) -> None:
    assert mit_kommentar(blatt) == betroffen
    if betroffen:
        gruende = ungemessen_gruende(blatt, [_SEITE])
        assert [u.selektor for u in gruende if u.grund == KOMMENTAR] == betroffen


def test_kommentar_unsicher_heisst_alles() -> None:
    assert mit_kommentar("\x00.kopf {}") is None and mit_kommentar(3) is None          # type: ignore[arg-type]
    blatt = f"\x00.agenda {_STAND}"
    assert [u.grund for u in ungemessen_gruende(blatt, [_SEITE])] == [KOMMENTAR]


def test_muster_stilblatt_hat_keinen_kommentar_im_selektor() -> None:
    muster = skill_laden(MUSTER_SKILL)
    assert "/*" in muster.stilblatt and mit_kommentar(muster.stilblatt) == []


def test_gruende_in_reihenfolge() -> None:
    blatt = (f".agenda/**/li, .zoom .agenda, .agenda, .x {_STAND}\n.zoom/**/.agenda {_STAND}\n"
             f".zoom .agenda {_STAND}")
    assert ungemessen_gruende(blatt, [_SEITE]) == [
        Ungemessen(".agenda li", KOMMENTAR), Ungemessen(".zoom .agenda", KOMMENTAR),
        Ungemessen(".agenda", KOMMENTAR), Ungemessen(".x", KOMMENTAR)]      # die anderen .zoom .agenda: schon da
    assert ungemessen_gruende(f".zoom .agenda, .agenda, .x {_STAND}", [_SEITE]) == [
        Ungemessen(".zoom .agenda", ZUSTAND, "zoom"), Ungemessen(".x", KEIN_TREFFER)]
    assert ungemessen(f".zoom .agenda, .agenda, .x {_STAND}", [_SEITE]) == [".zoom .agenda", ".x"]


def test_kurz() -> None:
    assert kurz("  .a\n  >  .b ") == ".a > .b"
    lang = ".a " * 60
    assert len(kurz(lang)) == SELEKTOR_KURZ and kurz(lang).endswith("…")


def _probe_seiten(skill: object) -> list[str]:
    return [probe_html(v, skill, None, n) for v in grenzen.VORLAGEN for n in PROBE_LAYOUTS]   # type: ignore


def test_muster_skill_jeder_selektor_trifft() -> None:
    muster = skill_laden(MUSTER_SKILL)
    gesucht = [".rein", ".codezeilen li", ".codekarte", ".ausgang", ".v1 .deko", ".spalte", ".spalte.rechts",
               ".punkte .marke"]
    assert selektoren(muster.stilblatt) == gesucht
    assert ungemessen(muster.stilblatt, _probe_seiten(muster)) == []


def test_erlaubte_klassen_ohne_probe_folie() -> None:
    """Diese erlaubten Klassen zeigt keine der 29 Probe-Folien; ein Selektor, der eine von ihnen verlangt, laesst die
    Probe vor dem Render scheitern. Bild und Figur zeigt die Probe nicht (Bilder, Figur, Karte "Mehr dazu"), ebenso
    die Blende, den hellen Grund mit Leuchtmarker und den Ausschnitt eines Bildschirms."""
    gesehen = {k for html in _probe_seiten(skill_laden(MUSTER_SKILL)) for e in seite_lesen(html) for k in e.klassen}
    fehlend = [k for k in ERLAUBTE_KLASSEN if k not in gesehen]
    assert fehlend == ["bildschirm-bild", "mit-bild", "mit-mehr", "mehr", "popbild", "geht", "figur-gross",
                       "zahl-marker", "blende", "ein", "aus", "figur", "gross", "wippe", "m0", "m1", "m2",
                       "figurname"]


# --- Entscheidung H2: echte Szenen tragen keine nennbare Klasse, die ihre Probe-Folie nicht traegt ----------------

_LANG_S = 30.0                       # steht laenger als video_slides.STILL_MAX_S still: komposition setzt .zoom
_REICH = {
    "titel": {"zeile": "Ein deutlich längerer Titel für die Musterfirma mit vielen Wörtern",
              "unterzeile": "Und eine Unterzeile, die ebenfalls bis an ihre Grenze reicht",
              "mehr": "Ein weiteres Beispiel"},
    "stichpunkte": {"ueberschrift": "Fünf Punkte im Beispiel der Musterfirma",
                    "punkte": ["Eins im Beispiel", "Zwei im Beispiel mit etwas mehr Text als der erste Punkt",
                               "Drei", "Vier im Beispiel", "Fünf im Beispiel und damit der letzte erlaubte Punkt"],
                    "mehr": "Ein weiteres Beispiel"},
    "zahl": {"zahl": "42", "einheit": "Prozent", "erklaerung": "Eine kurze Erklärung der Zahl",
             "mehr": "Ein weiteres Beispiel"},
    "zitat": {"zitat": "Kurz.", "von": "Jemand im Beispiel", "mehr": "Ein weiteres Beispiel"},
    "vergleich": {"links": {"titel": "Links", "punkte": ["a", "b", "c", "d"]},
                  "rechts": {"titel": "Rechts mit einem längeren Titel", "punkte": ["nur einer"]},
                  "mehr": "Ein weiteres Beispiel"},
    "agenda": {"punkte": ["Erstens", "Zweitens", "Drittens"], "aktiv": 3, "mehr": "Ein weiteres Beispiel"},
    "code": {"ueberschrift": "Längerer Code", "datei": "beispiel/lang.py",
             "zeilen": ["def f(x):", "", *[f"    y{i} = x + {i}" for i in range(11)], "    return y0"],
             "ab_zeile": 120, "markiert": [], "mehr": "Ein weiteres Beispiel"},
    "ausgaenge": {"ueberschrift": "Weiter", "tiefer": "Tiefer hinein", "seitlich": "Daneben weiter",
                  "zurueck": "Zurück zum Anfang"},
    "bildschirm": {"datei": "beispiel/b.png", "unterschrift": "Nur eine Unterschrift, keine Überschrift",
                   "mehr": "Ein weiteres Beispiel"},
}
_REICH_ERKLAER = {"firma": "Musterfirma", "titel": "Ein Thema, das länger ist als die Anzeige der Stufen erlaubt",
                  "stufe": "Stufe drei", "stufe_nr": 3, "stufen": 5}
_MARKEN = ({}, {"akzent": "#F2E94E", "grund_art": "hell"})      # dunkel; hell mit hellem Akzent (zahl-marker)


def _klassen(html: str) -> set[str]:
    seite = seite_lesen(html)
    assert seite, "Seite nicht lesbar"
    return {k for e in seite for k in e.klassen}


def test_reiche_inhalte_sind_gueltig() -> None:
    assert set(_REICH) == set(grenzen.VORLAGEN)
    for vorlage, felder in {**_REICH, **probe_inhalt()}.items():
        assert video_slides._felder_fehler(vorlage, felder) == [], vorlage


def test_echte_szenen_zeigen_keine_nennbare_klasse_mehr_als_die_probe() -> None:
    """Raster echter Szenen, gebaut wie die Huelle sie baut (``huelle.szene_html`` ueber ``video_slides.komposition``,
    mit dem Muster-Skill): neun Vorlagen x drei Layouts x kurz (``PROBE_DAUER_S``) und lang (30 s, laenger als
    ``STILL_MAX_S``: ``_steht_still``) x Probe-Inhalt und ein reicherer Inhalt je Vorlage (mehr oder weniger Punkte,
    laengere Texte, andere aktive und erledigte Punkte, keine oder viele markierte Zeilen, Karte "Mehr dazu", keine
    Ueberschrift, Einblendungen, Blende, andere Stufe) x zwei Marken.

    Jede Klasse einer echten Seite steht auf der Probe-Folie derselben Vorlage im selben Layout (mit derselben Marke)
    oder ist von einem Stilblatt nicht nennbar: auf keiner Probe-Folie (ein Selektor mit ihr faellt nach E2 durch),
    in ``ZUSTANDS_KLASSEN`` (faellt nach H1 durch) oder nicht in ``stilblatt.ERLAUBTE_KLASSEN``. Bilder und Figur
    bleiben ausserhalb des Rasters: ihre Klassen (``mit-bild``, ``popbild``, ``figur`` …) stehen auf keiner
    Probe-Folie und sind darum nicht nennbar. Die Klassen, die nur dank ``ZUSTANDS_KLASSEN`` durchgehen, sind genau
    ``ZUSTANDS_KLASSEN``: das Tupel ist noetig und nicht zu weit."""
    muster = skill_laden(MUSTER_SKILL)
    inhalt = probe_inhalt()
    gefunden: dict[str, set[str]] = {}
    seiten = 0
    for marke in _MARKEN:
        probe = {(v, n): _klassen(probe_html(v, muster, marke, n)) for v in grenzen.VORLAGEN
                 for n in PROBE_LAYOUTS}
        alle_probe = set().union(*probe.values())
        for (v, n), auf_probe in probe.items():
            for dauer in (PROBE_DAUER_S, _LANG_S):
                for reich in (False, True):
                    szene = {**probe_szene(n), "uebergang": "blende" if reich else "schnitt"}
                    felder = _REICH[v] if reich else inhalt[v]
                    einblendungen = [1.0, 2.0] if reich and v in video_slides.EINBLENDEN else []
                    plan = [Schritt(v, felder, 0.0, dauer, einblendungen)]
                    html = szene_html(szene, plan, marke, "ton.wav", dauer, muster,
                                      erklaer=dict(_REICH_ERKLAER if reich else PROBE_ERKLAER))
                    seiten += 1
                    for k in _klassen(html) - auf_probe:
                        if k in ERLAUBTE_KLASSEN and k in alle_probe:
                            gefunden.setdefault(k, set()).add(f"{v}-v{n}")
    assert seiten == 2 * 9 * 3 * 2 * 2
    assert set(gefunden) == set(ZUSTANDS_KLASSEN), gefunden
    assert gefunden["zoom"] == {f"{v}-v{n}" for v in grenzen.VORLAGEN if v != "bildschirm"
                                for n in PROBE_LAYOUTS}


def test_zoom_regel_trifft_echte_szene_aber_gilt_als_ungemessen() -> None:
    """Der Befund: .zoom .rein trifft in einer langen echten Szene auf titel, gemessen wuerde es nur auf bildschirm."""
    muster = skill_laden(MUSTER_SKILL)
    blatt = ".zoom .rein { font-style: italic; }"
    assert stilblatt_pruefen(blatt) == []
    lang = szene_html(probe_szene(0), [Schritt("titel", probe_inhalt()["titel"], 0.0, _LANG_S, [])], {}, "ton.wav",
                      _LANG_S, muster, erklaer=dict(PROBE_ERKLAER))
    assert trifft(".zoom .rein", seite_lesen(lang))
    assert not trifft(".zoom .rein", seite_lesen(probe_html("titel", muster, None, 0)))
    assert ungemessen_gruende(blatt, _probe_seiten(muster)) == [Ungemessen(".zoom .rein", ZUSTAND, "zoom")]


# --- Entscheidung N: der Anfangszustand jeder Einblendung ist unsichtbar ------------------------------------------
#
# Waehrend ein Element auf seinen Takt (--d) wartet, zeigt es mit fill-mode both den Schritt from. Gemessen wird nur
# der Endzustand (Dauer und Verzoegerung 0); der Anfang muss darum unsichtbar sein: genau ein opacity, Wert null.

_WEIT = "@keyframes skill-weit { from { transform: translate(120px, -120px) scale(1.5); } }\n"


def _blatt(schritt: str) -> str:
    return f"@keyframes skill-a {{ {schritt} }}\n.punkte li {{ animation-name: skill-a; }}\n"


@pytest.mark.parametrize("schritt", [
    "from { opacity: 0; transform: translateY(16px); }", "from { transform: scale(.5); opacity: 0 }",
    "from { opacity: 0.0 }", "from { opacity: .0 }", "from { opacity: 0.00 }", "0% { opacity: 0 }",
    "from { opacity: 0 /* unsichtbar */ }", "from { OPACITY: 0 }",          # CSS: Namen ohne Gross und Klein
])
def test_unsichtbarer_anfang_ist_gemessen(schritt: str) -> None:
    assert sichtbarer_anfang(_blatt(schritt)) == []


@pytest.mark.parametrize("schritt", [
    "from { opacity: 0.01 }", "from { opacity: 1 }", "from { opacity: 0.5 }", "from { opacity: 0% }",
    "from { transform: translate(120px, -120px) scale(1.5); }", "from { opacity: 0; opacity: 1 }",
    "from { opacity: 1; opacity: 0 }", "from { opacity: 0; opacity: 0 }", "0% { transform: scale(1.5) }",
    "0% { opacity: .5; transform: translateY(16px) }", "from { opacity: var(--skill-o) }", "from { }",
    "from { opacity: 0; OPACITY: 1 }",
])
def test_sichtbarer_anfang_ist_nicht_gemessen(schritt: str) -> None:
    assert sichtbarer_anfang(_blatt(schritt)) == ["skill-a"]


def test_sichtbarer_anfang_aus_dem_review() -> None:
    blatt = _WEIT + ".punkte li { animation-name: skill-weit; }\n"
    assert sichtbarer_anfang(blatt) == ["skill-weit"]
    assert ungemessen(blatt, _probe_seiten(skill_laden(MUSTER_SKILL))) == []      # die Selektoren treffen alle


def test_sichtbarer_anfang_auch_ungenutzt_und_je_block_einmal() -> None:
    blatt = ("@keyframes skill-gut { from { opacity: 0 } }\n" + _WEIT
             + "@keyframes skill-b { 0% { opacity: 1 } }\n" + _WEIT + ".rein { animation-name: skill-gut; }\n")
    assert sichtbarer_anfang(blatt) == ["skill-weit", "skill-b"]


@pytest.mark.parametrize("blatt", ["", "  \n", "/* nur ein Kommentar */", ".kopf { font-style: italic; }",
                                   ".rein { animation-name: none; }"])
def test_ohne_keyframes_unberuehrt(blatt: str) -> None:
    assert sichtbarer_anfang(blatt) == []


def test_muster_hat_unsichtbaren_anfang() -> None:
    muster = skill_laden(MUSTER_SKILL)
    assert "@keyframes skill-auf" in muster.stilblatt and sichtbarer_anfang(muster.stilblatt) == []
    assert sorted(p.name for p in MUSTER_SKILL.iterdir()) == ["SKILL.md", "herkunft.json", "stil.json",
                                                             "stilblatt.css"]


@pytest.mark.parametrize("eingabe", [None, b"@keyframes skill-a { from { opacity: 1 } }", 3, ["x"]])
def test_sichtbarer_anfang_unlesbar_ist_nicht_gemessen(eingabe: object) -> None:
    assert sichtbarer_anfang(eingabe) is None                                       # type: ignore[arg-type]


def test_sichtbarer_anfang_wirft_nie() -> None:
    viele = "@keyframes skill-a { from { opacity: 1 } }\n" * 10_000         # zu lang: die Textpruefung weist es ab
    assert sichtbarer_anfang(viele) == []
    erlaubt_lang = "@keyframes skill-a{from{opacity:1}}" * 500                 # unter der Grenze: 500 Bloecke
    assert len(erlaubt_lang) <= 20_000 and sichtbarer_anfang(erlaubt_lang) == ["skill-a"]
    for kaputt in ("}{", "{}", "/* offen", "@keyframes skill-a { }", "@keyframes { from { opacity: 0 } }",
                   "@keyframes skill-a { from { opacity: 0 } to { opacity: 1 } }", "\x00", "@import 'a';"):
        assert isinstance(sichtbarer_anfang(kaputt), list)
