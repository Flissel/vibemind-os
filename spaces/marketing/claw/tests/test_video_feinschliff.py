"""Feinschliff der Video-Werkbank (15.12.2026): Themenzeile an der Wortgrenze, Schild neben der v2-Akzentflaeche,
grosse Zahl auf hellem Grund mit Leuchtmarker, Bilder, die auf einer Folie aufploppen (Feld `bilder`)."""
import re

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S, html_fuer, szene
from spaces.marketing.claw.video_slides import THEMA_MAX, bild_pruefen, komposition, thema_kurz, zeitplan

LANG = "Ein Gateway als Standard: Alle Modelle hinter einem Endp"
ERKLAER = {"firma": "Beispiel GmbH", "titel": "Kurzes Thema", "stufe": "Erste Stufe", "stufe_nr": 1, "stufen": 3}
AKZENT = "#3FD8C9"


def html_erklaer(schritte, variante=0, marke=None, erklaer=ERKLAER, saetze=SAETZE_1_2_3, dauer=6.0):
    plan = zeitplan({"schritte": schritte}, saetze, dauer)
    return komposition(szene(variante=variante), plan, marke or {}, "ton.wav", dauer, erklaer=erklaer)


def wurzel_klassen(html):
    return re.search(r'<div id="szene" class="([^"]*)"', html).group(1).split()


def css_aus(html):
    return html.split("<style>")[1].split("</style>")[0]


# --- 1. Themenzeile an der Wortgrenze -----------------------------------------------------------

def test_thema_max_ist_44():
    assert THEMA_MAX == 44


def test_langes_thema_endet_an_einer_wortgrenze():
    assert len(LANG) > THEMA_MAX
    kurz = thema_kurz(LANG)
    assert kurz.endswith("…") and "Endp" not in kurz and len(kurz) <= THEMA_MAX + 1
    letztes = kurz[:-1].split()[-1]
    assert letztes in LANG.split() and not kurz[:-1].endswith((" ", ":", ","))
    assert LANG.startswith(kurz[:-1])


def test_satzzeichen_vor_dem_schnitt_fallen_weg():
    text = "Kapitel eins: " + "Wort " * 12
    kurz = thema_kurz("Erste Folge im Ueberblick, kurz erklaert: Alles was du brauchst und mehr")
    assert kurz.endswith("…") and not re.search(r"[:;,.\-–—·/\s]…$", kurz)
    assert not re.search(r"[:;,.\-–—·/\s]…$", thema_kurz(text))


def test_kurzes_thema_bleibt_unveraendert():
    assert thema_kurz("  Kurzes Thema  ") == "Kurzes Thema"
    genau = "x" * 20 + " " + "y" * 23                                   # genau 44 Zeichen
    assert thema_kurz(genau) == genau
    assert thema_kurz(None) == ""


def test_riesenwort_wird_hart_geschnitten():
    kurz = thema_kurz("A" * 80)
    assert kurz == "A" * (THEMA_MAX - 1) + "…" and len(kurz) == THEMA_MAX


def test_eigene_grenze():
    assert thema_kurz("eins zwei drei vier", grenze=10) == "eins zwei…"


def test_rahmen_zeigt_das_gekuerzte_thema():
    html = html_erklaer([S("titel", 0), S("zahl", 2)], erklaer={**ERKLAER, "titel": LANG})
    assert f"<span>{thema_kurz(LANG)} · Stufe 1/3</span>" in html and "Endp" not in html
    assert re.search(r"\.erklaer \.stufen span \{[^}]*white-space: nowrap", css_aus(html))


def test_thema_wird_nach_dem_kuerzen_maskiert():
    titel = "Vergleich <A> & <B> im ganzen Ablauf mit allen Varianten der Pruefung"
    html = html_erklaer([S("titel", 0), S("zahl", 2)], erklaer={**ERKLAER, "titel": titel})
    assert "&lt;A&gt; &amp; &lt;B&gt;" in html and "<A>" not in html


# --- 2. Schild neben der Akzentflaeche in v2 -----------------------------------------------------

def test_wurzel_traegt_das_layout_im_erklaervideo():
    for v in (0, 1, 2):
        klassen = wurzel_klassen(html_erklaer([S("titel", 0), S("zahl", 2)], variante=v))
        assert f"layout-v{v}" in klassen and "erklaer" in klassen
        assert not {"v0", "v1", "v2"} & set(klassen)          # nie v2 selbst: sonst greift .v2 .logo auf die Wurzel


def test_ohne_erklaer_keine_layout_klasse():
    for v in (0, 1, 2):
        html = html_fuer([S("titel", 0), S("zahl", 2)], variante=v)
        assert not any(k.startswith("layout-") for k in wurzel_klassen(html))


def test_schild_rueckt_nur_in_v2_aus_der_akzentflaeche():
    css = css_aus(html_erklaer([S("titel", 0), S("zahl", 2)], variante=2))
    assert re.search(r"\.erklaer\.layout-v2 \.schild \{[^}]*left: 420px", css)
    assert re.search(r"\.erklaer \.schild \{[^}]*left: 160px", css)              # v0/v1 unveraendert
    regeln = re.findall(r"[^{}]*layout-v\d[^{}]*\{", css)
    assert regeln and all("layout-v2" in r and "layout-v0" not in r and "layout-v1" not in r for r in regeln)




# --- 3. Grosse Zahl auf hellem Grund ---------------------------------------------------------------

@pytest.mark.parametrize("akzent", ["#F0C850", AKZENT])
def test_heller_akzent_auf_hellem_grund_bekommt_marker(akzent):
    for erklaer in (None, ERKLAER):
        html = html_erklaer([S("titel", 0), S("zahl", 2)], marke={"akzent": akzent, "grund_art": "hell"}, erklaer=erklaer)
        assert "zahl-marker" in wurzel_klassen(html)
    css = css_aus(html)
    regel = re.search(r"\.zahl-marker \.zahl \{([^}]*)\}", css).group(1)
    assert "color: var(--text)" in regel and "box-shadow: inset 0 -.16em 0 var(--akzent)" in regel
    assert "gradient" not in regel


def test_weniger_heller_akzent_und_dunkler_grund_ohne_marker():
    hell_blau = html_fuer([S("titel", 0), S("zahl", 2)], marke={"akzent": "#4C8DFF", "grund_art": "hell"})
    dunkel_gelb = html_fuer([S("titel", 0), S("zahl", 2)], marke={"akzent": "#F0C850"})
    dunkel_erklaer = html_erklaer([S("titel", 0), S("zahl", 2)], marke={"akzent": "#F0C850", "grund_art": "dunkel"})
    for html in (hell_blau, dunkel_gelb, dunkel_erklaer):
        assert "zahl-marker" not in wurzel_klassen(html)
    assert wurzel_klassen(dunkel_gelb) == ["wurzel"]


def test_akzent_text_bleibt_wie_bisher():
    html = html_fuer([S("titel", 0), S("zahl", 2)], marke={"akzent": "#F0C850", "grund_art": "hell"})
    akzent = video_slides._farbe("#F0C850")
    erwartet = video_slides._hex(video_slides._abdunkeln(akzent, video_slides._farbe(video_slides.HELL_GRUND)))
    assert f"--akzent-text: {erwartet};" in html


def test_marker_grenze_bei_0_40():
    assert video_slides.ZAHL_MARKER_AB == 0.40


