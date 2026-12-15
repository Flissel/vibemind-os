"""Die Figur bewegt sich im Erklaervideo (15.12.2026, Betreiber-Wahl Variante A "Huepfen und Zeigen"): bei jedem
neuen Inhalt duckt sie sich, huepft, landet und neigt sich zum gerade erschienenen Punkt; der Punkt blitzt kurz auf.
Ohne Erklaer-Rahmen oder ohne Figur kommt kein Bewegungs-CSS dazu."""
import re

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S, szene
from spaces.marketing.claw.video_slides import (HUEPF_ABSTAND_S, MOMENTE_MAX, Schritt, _punkt_zeiten,
                                                figur_bewegung_css, figur_momente, komposition, zeitplan)
from spaces.marketing.workers.video_stimme import Satz

VIER = [Satz("Eins.", 0.0, 2.0), Satz("Zwei.", 2.0, 2.0), Satz("Drei.", 4.0, 2.0), Satz("Vier.", 6.0, 2.0)]
ERKLAER = {"firma": "Probe", "titel": "Thema", "stufe": "Erste Stufe", "stufe_nr": 1, "stufen": 3,
           "figur": "tux", "figur_name": "Tux"}
MUND = "@keyframes mund0 { 0% { opacity: 1; } }"
STOPP = re.compile(r"([\d.]+)% \{ transform: ([^;]+); \}")


def html_mit(schritte, erklaer=ERKLAER, saetze=SAETZE_1_2_3, dauer=6.0, marke=None, mund_css=MUND):
    plan = zeitplan({"schritte": schritte}, saetze, dauer)
    return komposition(szene(), plan, marke or {}, "ton.wav", dauer, erklaer=erklaer, mund_css=mund_css)


def erklaer_css():
    return (video_slides._ORDNER / "erklaer.css").read_text(encoding="utf-8")


# --- 1. Momente ---------------------------------------------------------------------------------

def test_momente_fuer_titel_und_drei_punkte():
    plan = zeitplan({"schritte": [S("titel", 0), S("stichpunkte", 1, punkte=["A", "B", "C"])]}, VIER, 8.0)
    p = plan[1]
    erwartet = [(0.3, 8.0)] + [(p.start_s + z, w) for z, w in zip(_punkt_zeiten(3, p), (14.0, 9.0, 4.0))]
    momente = figur_momente(plan)
    assert [t for t, _ in momente] == pytest.approx([t for t, _ in erwartet])
    assert [w for _, w in momente] == pytest.approx([8.0, 14.0, 9.0, 4.0])
    assert [t for t, _ in momente] == pytest.approx([0.3, 2.45, 4.0, 6.0])


def test_ein_einzelner_punkt_neigt_sich_wie_der_oberste():
    p = Schritt("stichpunkte", {"ueberschrift": "Kopf", "punkte": ["A"]}, 0.0, 5.0, [])
    assert figur_momente([p]) == [(pytest.approx(0.45), pytest.approx(14.0))]


def test_vergleich_links_12_rechts_6():
    felder = {"links": {"titel": "A", "punkte": ["a"]}, "rechts": {"titel": "B", "punkte": ["b"]}}
    mit_grenze = Schritt("vergleich", felder, 1.0, 6.0, [4.0])
    assert figur_momente([mit_grenze]) == [(pytest.approx(1.3), 12.0), (pytest.approx(4.0), 6.0)]
    ohne_grenze = Schritt("vergleich", felder, 0.0, 6.0, [])      # rechte Seite wie in _inhalt nach 1,4 s
    assert figur_momente([ohne_grenze]) == [(pytest.approx(0.3), 12.0), (pytest.approx(1.4), 6.0)]


def test_ausgaenge_neigen_sich_wie_drei_punkte():
    p = Schritt("ausgaenge", {}, 0.0, 8.0, [2.0, 4.0])
    momente = figur_momente([p])
    assert [t for t, _ in momente] == pytest.approx([0.45, 2.0, 4.0])
    assert [w for _, w in momente] == pytest.approx([14.0, 9.0, 4.0])


@pytest.mark.parametrize("vorlage", ["titel", "zahl", "zitat", "agenda", "code", "bildschirm"])
def test_andere_folien_ein_moment_mit_8_grad(vorlage):
    assert figur_momente([Schritt(vorlage, {}, 2.0, 3.0, [])]) == [(pytest.approx(2.3), 8.0)]


def test_zu_nahe_momente_entfallen():
    # Punkte ohne Satzgrenze folgen sich im Abstand 0,5 s: 0,45 / 0,95 / 1,45 -> der mittlere ist zu nah am ersten,
    # der dritte zaehlt ab dem zuletzt behaltenen (1,0 s) und bleibt
    p = Schritt("stichpunkte", {"ueberschrift": "Kopf", "punkte": ["A", "B", "C"]}, 0.0, 6.0, [])
    momente = figur_momente([p])
    assert [t for t, _ in momente] == pytest.approx([0.45, 1.45])
    assert [w for _, w in momente] == pytest.approx([14.0, 4.0])
    assert all(b[0] - a[0] >= HUEPF_ABSTAND_S for a, b in zip(momente, momente[1:]))


def test_hoechstens_momente_max():
    plan = [Schritt("titel", {}, float(i), 1.0, []) for i in range(MOMENTE_MAX + 20)]
    momente = figur_momente(plan)
    assert MOMENTE_MAX == 40 and len(momente) == MOMENTE_MAX
    assert momente[-1][0] == pytest.approx(MOMENTE_MAX - 1 + 0.3)


def test_momente_steigen():
    plan = zeitplan({"schritte": [S("titel", 0), S("vergleich", 1), S("stichpunkte", 2)]}, VIER, 8.0)
    zeiten = [t for t, _ in figur_momente(plan)]
    assert zeiten == sorted(zeiten) and len(zeiten) >= 3


# --- 2. Keyframes -------------------------------------------------------------------------------

def test_css_hat_keyframes_und_regel_an_der_figur():
    css = figur_bewegung_css([(0.3, 8.0), (2.0, 14.0)], 6.0)
    assert "@keyframes tux {" in css
    assert ".erklaer .figur { animation: tux 6.000s linear both; transform-origin: 50% 90%; }" in css


def test_prozente_steigen_streng_von_0_bis_100():
    css = figur_bewegung_css([(0.3, 8.0), (2.0, 14.0), (4.0, 4.0)], 6.0)
    prozente = [float(p) for p, _ in STOPP.findall(css)]
    assert prozente[0] == 0.0 and prozente[-1] == 100.0
    assert all(b > a for a, b in zip(prozente, prozente[1:]))
    assert all(re.fullmatch(r"\d+\.\d{3}", p) for p, _ in STOPP.findall(css))


def test_ablauf_eines_moments():
    css = figur_bewegung_css([(0.3, 8.0), (2.0, 14.0)], 6.0)
    stopps = dict(STOPP.findall(css))
    ruhe = "translateY(0) rotate(0deg) scale(1,1)"
    assert stopps["0.000"] == ruhe
    assert stopps["2.000"] == ruhe                                                    # 0,12 s: vorige Pose
    assert stopps["3.667"] == "translateY(0) rotate(0deg) scale(1.06,.9)"             # 0,22 s: ducken
    assert stopps["6.333"] == "translateY(-46px) rotate(-8deg) scale(.94,1.08)"       # 0,38 s: Sprung
    assert stopps["8.667"] == "translateY(0) rotate(-8deg) scale(1.05,.94)"           # 0,52 s: landen
    assert stopps["10.667"] == "translateY(0) rotate(-8deg) scale(1,1)"               # 0,64 s: steht geneigt
    assert stopps["30.333"] == "translateY(0) rotate(-8deg) scale(1,1)"               # 1,82 s: vorige Pose
    assert stopps["32.000"] == "translateY(0) rotate(-8deg) scale(1.06,.9)"           # 1,92 s: ducken
    assert stopps["34.667"] == "translateY(-46px) rotate(-14deg) scale(.94,1.08)"     # 2,08 s: Sprung
    assert stopps["100.000"] == "translateY(0) rotate(-14deg) scale(1,1)"             # Ende: letzte Pose


def test_transform_immer_translate_rotate_scale():
    css = figur_bewegung_css([(0.3, 8.0), (2.0, 10.6667), (4.0, 4.0)], 6.0)
    formen = [f for _, f in STOPP.findall(css)]
    assert formen and all(re.fullmatch(r"translateY\((0|-46px)\) rotate\(-?[\d.]+deg\) scale\([\d.]+,[\d.]+\)", f)
                          for f in formen)
    assert "rotate(-10.67deg)" in css


def test_ohne_momente_leer():
    assert figur_bewegung_css([], 6.0) == ""


def test_zeiten_am_rand_werden_geklemmt():
    css = figur_bewegung_css([(0.05, 8.0), (5.95, 14.0)], 6.0)
    prozente = [float(p) for p, _ in STOPP.findall(css)]
    assert prozente[0] == 0.0 and prozente[-1] == 100.0
    assert all(0.0 <= p <= 100.0 for p in prozente)
    assert all(b > a for a, b in zip(prozente, prozente[1:]))


# --- 3. In der Komposition ----------------------------------------------------------------------

def test_mit_figur_steht_die_bewegung_nach_dem_mund_und_vor_hell():
    html = html_mit([S("titel", 0), S("stichpunkte", 1)], marke={"grund_art": "hell"})
    assert "@keyframes tux" in html and ".erklaer .figur { animation: tux 6.000s" in html
    assert MUND in html
    assert html.index(MUND) < html.index("@keyframes tux") < html.index(video_slides.HELL_CSS)


def test_ohne_erklaer_keine_bewegung():
    html = html_mit([S("titel", 0), S("stichpunkte", 1)], erklaer=None)
    assert "@keyframes tux" not in html and "animation: tux" not in html


@pytest.mark.parametrize("figur", ["gibtsnicht", None, "../tux"])
def test_ohne_figur_keine_bewegung(figur):
    html = html_mit([S("titel", 0), S("stichpunkte", 1)], erklaer={**ERKLAER, "figur": figur})
    assert "@keyframes tux" not in html and "animation: tux" not in html


def test_sonst_bleibt_das_html_gleich(monkeypatch):
    schritte = [S("titel", 0), S("stichpunkte", 1), S("vergleich", 2)]
    plan = zeitplan({"schritte": schritte}, SAETZE_1_2_3, 6.0)
    bewegung = figur_bewegung_css(figur_momente(plan), 6.0)
    mit = html_mit(schritte)
    monkeypatch.setattr(video_slides, "figur_bewegung_css", lambda momente, dauer_s: "")
    ohne = html_mit(schritte)
    assert bewegung and bewegung in mit
    assert mit.replace("\n" + bewegung, "", 1) == ohne


# --- 4. erklaer.css: Spiegeln und Blitz ---------------------------------------------------------

def test_figur_ist_gespiegelt():
    css = erklaer_css()
    regel = re.search(r"\.erklaer \.figur img \{([^}]*)\}", css).group(1)
    assert "transform: scaleX(-1);" in regel and "left: -22%" in regel and "width: 144%" in regel


def test_punkt_blitzt_nur_im_erklaervideo():
    css = erklaer_css()
    assert ("@keyframes blitz { 0% { transform: scaleX(1); } 35% { transform: scaleX(1.8); } "
            "100% { transform: scaleX(1); } }") in css
    assert (".erklaer .punkte .marke { transform-origin: 0 50%; animation: blitz .7s ease-out both; "
            "animation-delay: calc(var(--d, 0s) + .2s); }") in css
    assert all(z.lstrip().startswith(".erklaer") for z in css.splitlines() if "animation: blitz" in z)


def test_wippen_bleibt():
    css = erklaer_css()
    assert "@keyframes wippen" in css and "animation: wippen" in css


def test_marke_erbt_die_einblendzeit_vom_punkt():
    html = html_mit([S("titel", 0), S("stichpunkte", 1), S("vergleich", 2)])
    assert re.search(r'<li class="rein" style="--d:[\d.]+s"><span class="marke"></span>', html)
    assert html.count('<span class="marke"></span>') == 4      # zwei Stichpunkte, je ein Punkt links und rechts
