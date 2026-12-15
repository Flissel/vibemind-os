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




# --- 4. Bilder, die aufploppen ----------------------------------------------------------------------

def pruefen(schritt):
    return bild_pruefen({"schritte": [S("titel", 0), schritt]}, 3)


@pytest.mark.parametrize("vorlage", ["titel", "stichpunkte", "zahl", "zitat", "vergleich"])
def test_bilder_gueltig(vorlage):
    assert pruefen(S(vorlage, 1, bilder=["a.png"])) == []
    assert pruefen(S(vorlage, 1, bilder=["a.png", "b-2.jpg", "c_3.webp"])) == []


def test_bilder_vorlagen():
    assert video_slides.BILDER_VORLAGEN == ("titel", "stichpunkte", "zahl", "zitat", "vergleich")
    assert video_slides.BILDER_MAX == 3


@pytest.mark.parametrize("bilder", [[], ["a.png"] * 4, ["../x.png"], ["a b.png"], ["a.gif"], "a.png", None, [5],
                                    ["a.png", "http://x/y.png"]])
def test_bilder_ungueltig(bilder):
    fehler = pruefen(S("stichpunkte", 1, bilder=bilder))
    assert any("stichpunkte: bilder nennt 1 bis 3 Bilddateien (png, jpg, jpeg, webp)" in f for f in fehler), fehler


@pytest.mark.parametrize("vorlage", ["agenda", "code", "ausgaenge", "bildschirm"])
def test_bilder_auf_falscher_vorlage(vorlage):
    fehler = pruefen(S(vorlage, 1, bilder=["a.png"]))
    assert any(f"{vorlage}: bilder gibt es auf dieser Folie nicht" in f for f in fehler), fehler


def test_ohne_feld_keine_pruefung():
    assert pruefen(S("stichpunkte", 1)) == []


def drei_punkte_zwei_bilder(**extra):
    return [S("titel", 0), S("stichpunkte", 1, punkte=["Eins", "Zwei", "Drei"], bilder=["a.png", "b.webp"], **extra)]


def test_bilder_ploppen_mit_den_punkten_auf():
    html = html_erklaer(drei_punkte_zwei_bilder())
    teil = html[html.index('id="schritt2"'):]
    schritt = re.search(r'<div id="schritt2" class="([^"]*)"', html).group(1).split()
    assert "mit-bild" in schritt and "v0" in schritt
    bilder = re.findall(r'<img class="(popbild[^"]*)" src="([^"]*)" alt="" style="([^"]*)">', teil)
    assert [(k, s) for k, s, _ in bilder] == [("popbild geht", "a.png"), ("popbild", "b.webp")]
    punkte = re.findall(r'<li class="rein" style="--d:([0-9.]+)s"', teil)
    d = [re.search(r"--d:([0-9.]+)s", st).group(1) for _, _, st in bilder]
    assert d == punkte[:2]
    weg = re.search(r"--weg:([0-9.]+)s", bilder[0][2]).group(1)
    assert abs(float(weg) - (float(d[1]) - 0.05)) < 0.006 and "--weg" not in bilder[1][2]
    assert "--r:-3deg" in bilder[0][2] and "--r:3deg" in bilder[1][2]
    # die Bilder stehen nach dem Bewegungsblock im Schritt
    assert teil.index('class="bewegung') < teil.index('class="popbild')
    assert html.count('class="popbild') == 2


def test_bilder_ohne_einblendung_kommen_nacheinander():
    saetze = [SAETZE_1_2_3[0], SAETZE_1_2_3[1]]
    plan = zeitplan({"schritte": [S("titel", 0), S("zahl", 1, bilder=["a.png", "b.png", "c.png"])]}, saetze, 9.0)
    html = komposition(szene(), plan, {}, "ton.wav", 9.0, erklaer=ERKLAER)
    d = [float(x) for x in re.findall(r'class="popbild[^"]*" src="[^"]*" alt="" style="--d:([0-9.]+)s', html)]
    assert d == [0.6, 2.6, 4.6]
    assert re.findall(r"--r:(-?\d)deg", html) == ["-3", "3", "-2"]
    assert html.count('class="popbild geht"') == 2


def test_bilder_kommen_hoechstens_kurz_vor_dem_ende():
    html = html_erklaer([S("titel", 0), S("zahl", 2, bilder=["a.png", "b.png", "c.png"])])   # Schritt 4,3 bis 6,0 s
    d = [float(x) for x in re.findall(r'class="popbild[^"]*" src="[^"]*" alt="" style="--d:([0-9.]+)s', html)]
    assert d and max(d) <= 1.7 - 0.6 + 1e-9


def test_ohne_erklaer_werden_bilder_ignoriert():
    mit = html_fuer(drei_punkte_zwei_bilder())
    ohne = html_fuer([S("titel", 0), S("stichpunkte", 1, punkte=["Eins", "Zwei", "Drei"])])
    assert mit == ohne and 'class="popbild' not in mit


def test_ohne_bilder_kein_popbild_im_markup():
    html = html_erklaer([S("titel", 0), S("stichpunkte", 1, punkte=["Eins", "Zwei", "Drei"])])
    assert 'class="popbild' not in html and " mit-bild" not in html.split("</style>")[1]


def test_nur_schlichte_namen_erscheinen():
    plan = zeitplan({"schritte": [S("titel", 0), S("zitat", 1)]}, SAETZE_1_2_3, 6.0)
    plan[1].felder = {**plan[1].felder, "bilder": ['"><script>.png', "../x.png", "ok.png"]}
    html = komposition(szene(), plan, {}, "ton.wav", 6.0, erklaer=ERKLAER)
    assert "<script>" not in html and "../x.png" not in html and 'src="ok.png"' in html
    assert html.count('class="popbild') == 1


def test_popbild_css_steht_im_html():
    css = css_aus(html_erklaer(drei_punkte_zwei_bilder()))
    assert "@keyframes pop" in css and "@keyframes weg" in css
    assert re.search(r"\.erklaer \.popbild \{[^}]*max-height: 330px", css)
    assert re.search(r"\.erklaer \.popbild\.geht \{[^}]*weg \.25s ease-in var\(--weg\) forwards", css)
    for v, breite in ((0, 1220), (1, 1220), (2, 1060)):
        assert re.search(rf"\.erklaer \.mit-bild\.v{v} \.inhalt \{{[^}}]*width: {breite}px", css)


def test_mit_bild_nutzt_den_platz_der_grossen_figur():
    lang = ["Jede Anfrage laeuft ueber denselben Weg und wird dort einheitlich protokolliert"] * 3
    def k(html):
        return float(re.findall(r'<div class="inhalt" style="--k:([0-9.]+)"', html)[-1])
    ohne = html_erklaer([S("titel", 0), S("stichpunkte", 1, punkte=lang)])
    mit = html_erklaer([S("titel", 0), S("stichpunkte", 1, punkte=lang, bilder=["a.png"])])
    assert k(mit) < k(ohne)
    f = {"ueberschrift": "Kopf", "punkte": lang}
    assert k(mit) == video_slides._dichte("stichpunkte", f, 0, "gross")


def test_mit_mehr_karte_rueckt_das_bild_unter_die_karte():
    html = html_erklaer([S("titel", 0), S("stichpunkte", 1, punkte=["Eins", "Zwei"], bilder=["a.png"],
                                          mehr="Ein anderes Video")])
    schritt = re.search(r'<div id="schritt2" class="([^"]*)"', html).group(1).split()
    assert "mit-bild" in schritt and "mit-mehr" in schritt
    css = css_aus(html)
    assert re.search(r"\.erklaer \.mit-bild\.mit-mehr \.popbild \{[^}]*top: 160px[^}]*max-height: 240px", css)
    nur_mehr = html_erklaer([S("titel", 0), S("stichpunkte", 1, punkte=["Eins", "Zwei"], mehr="Ein anderes Video")])
    assert "mit-mehr" not in nur_mehr.split("</style>")[1]


def test_popbild_steht_auf_dunkler_plakette():
    # Symbole aus Unterlagen sind oft weiss auf durchsichtigem Grund; auf hellem Grund waeren sie sonst unsichtbar
    hell = css_aus(html_erklaer(drei_punkte_zwei_bilder(), marke={"akzent": AKZENT, "grund_art": "hell"}))
    assert f".erklaer .popbild {{ background: {video_slides.PLAKETTE}; }}" in hell
    dunkel = css_aus(html_erklaer(drei_punkte_zwei_bilder(), marke={"akzent": AKZENT}))
    assert video_slides.PLAKETTE not in dunkel      # dunkler Grund: weisse Symbole sind ohne Plakette sichtbar


def test_popbild_hebt_sich_auf_dunklem_grund_ab():
    # Durchsicht 15.12.: auf dunklem Grund war die Bildkarte kaum vom Grund zu unterscheiden
    css = css_aus(html_erklaer(drei_punkte_zwei_bilder(), marke={"akzent": AKZENT}))
    regel = re.search(r"\.erklaer \.popbild \{([^}]*)\}", css).group(1)
    assert "background: rgba(255,255,255,.06)" in regel and "border: 1px solid var(--linie-stark)" in regel


def test_komposition_beschreibt_den_zahl_marker():
    assert "zahl-marker" in komposition.__doc__
