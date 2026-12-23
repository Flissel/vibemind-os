"""Format der Szene (22.12.2026): quer (1920x1080, Vorgabe) oder hoch (1080x1920) durch die Komposition."""
import re

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S, szene
from spaces.marketing.claw.video_slides import DICHTE_MIN, PUNKT_MAX, ZEILE_MAX, bild_pruefen, komposition, zeitplan

ERKLAER = {"firma": "Eine Firma", "titel": "Ein Thema", "stufe": "Der erste Schritt", "stufe_nr": 2, "stufen": 4,
           "figur": "tux", "figur_name": "Figur"}
FREMD = ("vergleich", "agenda", "code", "ausgaenge", "bildschirm")
EIGEN = ("titel", "zahl", "zitat", "stichpunkte")


def _plan(*schritte):
    return zeitplan({"schritte": list(schritte) or [S("titel", 0), S("stichpunkte", 1)]}, SAETZE_1_2_3, 6.0)


def _wurzel_klassen(html: str) -> list[str]:
    return re.search(r'<div id="szene" class="([^"]*)"', html).group(1).split()


def _stil(html: str) -> str:
    return html.split("<style>", 1)[1].split("</style>", 1)[0]


def _dichte(html: str, vorlage: str = "stichpunkte") -> float:
    teil = re.split(rf' t-{vorlage}[^"]*" data-start', html)[1]
    return float(re.search(r'<div class="inhalt" style="--k:([0-9.]+)"', teil).group(1))


def test_format_von():
    assert video_slides.format_von({"format": "hoch"}) == "hoch"
    for szene_ in ({}, {"format": "quer"}, {"format": "quadrat"}, {"format": None}, {"format": 1}, None):
        assert video_slides.format_von(szene_) == "quer", szene_
    assert video_slides.FORMATE == ("quer", "hoch")
    assert video_slides.MASSE == {"quer": (1920, 1080), "hoch": (1080, 1920)}


def test_ohne_format_bleibt_die_komposition_gleich():
    plan = _plan()
    ohne = komposition(szene(), plan, {}, "ton.wav", 6.0)
    for wert in ("quer", "quadrat", None, 1):                     # unbekannte Werte gelten als quer
        assert komposition({**szene(), "format": wert}, plan, {}, "ton.wav", 6.0) == ohne, wert
    assert 'data-width="1920" data-height="1080"' in ohne
    assert "hoch" not in _wurzel_klassen(ohne)
    hoch_css = video_slides._baustein("hoch.css")
    assert hoch_css.strip() not in ohne and ".hoch" not in ohne


def test_hochformat_setzt_masse_und_klasse():
    for erklaer in (None, ERKLAER):
        html = komposition(szene(format="hoch"), _plan(), {}, "ton.wav", 6.0, erklaer=erklaer)
        assert 'data-width="1080" data-height="1920"' in html and 'data-width="1920"' not in html
        assert "hoch" in _wurzel_klassen(html)
        stil = _stil(html)
        hoch_css = video_slides._baustein("hoch.css")
        assert hoch_css in stil
        assert stil.index(video_slides._baustein("erklaer.css")) < stil.index(hoch_css)   # nach erklaer.css


def test_hoch_css_regeln_beginnen_mit_hoch():
    css = re.sub(r"/\*.*?\*/", "", video_slides._baustein("hoch.css"), flags=re.S)
    selektoren = [s.strip() for block in re.findall(r"([^{}]+)\{[^{}]*\}", css) for s in block.split(",")]
    assert selektoren and all(s.startswith(".hoch") for s in selektoren), selektoren
    assert "gradient" not in css                                  # flache Flaechen, kein Verlauf


@pytest.mark.parametrize("nr, variante", [(2, 0), (3, 0), (1, 1)])
def test_hochformat_nimmt_immer_layout_0(nr, variante):
    plan = _plan(S("titel", 0), S("stichpunkte", 1), S("zahl", 2))
    quer = komposition(szene(nr=nr, variante=variante), plan, {}, "ton.wav", 6.0)
    assert re.search(r'class="clip schritt v[12] ', quer)           # quer wechselt das Layout
    for erklaer in (None, ERKLAER):
        html = komposition(szene(nr=nr, variante=variante, format="hoch"), plan, {}, "ton.wav", 6.0, erklaer=erklaer)
        assert html.count('class="clip schritt v0 ') == len(plan)
        assert not re.search(r'class="clip schritt v[12] ', html) and 'class="deko"' not in html
    klassen = _wurzel_klassen(
        komposition(szene(nr=nr, variante=variante, format="hoch"), plan, {}, "ton.wav", 6.0, erklaer=ERKLAER))
    assert "layout-v0" in klassen and "layout-v1" not in klassen and "layout-v2" not in klassen


def test_hochformat_lehnt_fremde_vorlagen_ab():
    for v in FREMD:
        bild = {"schritte": [S("titel", 0), S(v, 1)]}
        assert any(f"{v}: gibt es im Hochformat nicht" in f for f in bild_pruefen(bild, 3, format="hoch")), v
        assert not any("Hochformat" in f for f in bild_pruefen(bild, 3, format="quer")), v
        assert not any("Hochformat" in f for f in bild_pruefen(bild, 3)), v
    for v in EIGEN:
        assert bild_pruefen({"schritte": [S("titel", 0), S(v, 1)]}, 3, format="hoch") == [], v
    assert video_slides.HOCH_VORLAGEN == ("titel", "zahl", "zitat", "stichpunkte", "bildszene", "avatar",
                                           "clipszene")


@pytest.mark.parametrize("erklaer", [None, ERKLAER])
def test_hochformat_dichte_verkleinert_lange_stichpunkte(erklaer):
    plan = _plan(S("titel", 0), S("stichpunkte", 1, ueberschrift="Kopf", punkte=["x" * 110] * 5))
    k_hoch = _dichte(komposition(szene(format="hoch"), plan, {}, "ton.wav", 6.0, erklaer=erklaer))
    k_quer = _dichte(komposition(szene(), plan, {}, "ton.wav", 6.0, erklaer=erklaer))
    assert video_slides.DICHTE_MIN_HOCH <= k_hoch < 1.0         # hochkant darf sie tiefer sinken (Feinschliff)
    assert k_hoch < k_quer                                        # die Spalte ist hochkant schmaler


@pytest.mark.parametrize("erklaer", [None, ERKLAER])
def test_hochformat_laengster_gueltiger_text_passt_in_den_platz(erklaer):
    punkte = [("Wortlaut " * 10)[:PUNKT_MAX - 1] + "x"] * 5
    ueberschrift = ("Wortlaut " * 8)[:ZEILE_MAX - 1] + "x"
    schritt = S("stichpunkte", 1, ueberschrift=ueberschrift, punkte=punkte)
    assert bild_pruefen({"schritte": [S("titel", 0), schritt]}, 3, format="hoch") == []
    plan = _plan(S("titel", 0), schritt)
    k = _dichte(komposition(szene(format="hoch"), plan, {}, "ton.wav", 6.0, erklaer=erklaer))
    assert DICHTE_MIN <= k < 1.0
    modus = "hoch" if erklaer is None else "hoch_erklaer"           # Platz je Rahmen (Feinschliff 22.12.2026)
    assert video_slides._hoehe("stichpunkte", plan[1].felder, 0, modus, k) <= video_slides._HOEHE[modus][0]


def test_hochformat_mit_bildern_rechnet_die_dichte_hochkant():
    """Aufploppende Bilder schalten quer auf den Platz der grossen Figur; hochkant bleibt der eigene Platz."""
    lang = S("stichpunkte", 1, ueberschrift="Kopf", punkte=["x" * 110] * 5)
    mit_bild = {**lang, "bilder": ["a.png"]}
    ohne_bild = _dichte(komposition(szene(format="hoch"), _plan(S("titel", 0), lang), {}, "ton.wav", 6.0,
                                    erklaer=ERKLAER))
    assert _dichte(komposition(szene(format="hoch"), _plan(S("titel", 0), mit_bild), {}, "ton.wav", 6.0,
                               erklaer=ERKLAER)) == ohne_bild


@pytest.mark.parametrize("v", EIGEN)
def test_hochformat_lehnt_mehr_ab(v):
    """Die Karte "Mehr dazu im Video" hat hochkant keinen Platz; quer bleibt sie erlaubt."""
    bild = {"schritte": [S("titel", 0), S(v, 1, mehr="Ein anderes Video")]}
    assert f"Schritt 2, {v}: mehr gibt es im Hochformat nicht" in bild_pruefen(bild, 3, format="hoch")
    assert bild_pruefen(bild, 3, format="quer") == [] and bild_pruefen(bild, 3) == []


@pytest.mark.parametrize("v", EIGEN)
def test_hochformat_lehnt_bilder_ab(v):
    """Aufploppende Bilder haben hochkant keinen Platz; quer bleiben sie erlaubt."""
    bild = {"schritte": [S("titel", 0), S(v, 1, bilder=["a.png"])]}
    assert f"Schritt 2, {v}: bilder gibt es im Hochformat nicht" in bild_pruefen(bild, 3, format="hoch")
    assert bild_pruefen(bild, 3, format="quer") == [] and bild_pruefen(bild, 3) == []


def test_hochformat_ohne_mehr_und_bilder_bleibt_gueltig():
    bild = {"schritte": [S("titel", 0), S("zahl", 1), S("zitat", 2)]}
    assert bild_pruefen(bild, 3, format="hoch") == []
