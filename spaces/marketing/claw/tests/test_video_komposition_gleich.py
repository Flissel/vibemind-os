"""Querformat byte-gleich (Review 22.12.2026): fuer Szenen ohne `format` und ohne Vollbild-Vorlagen liefert
`komposition` dasselbe HTML wie vor der Video-Mischform. Die Vergleichsdateien unter daten/komposition_quer/ sind
mit genau diesen Eingaben (FAELLE, html_fall) aus dem Stand vor der Mischform (d379222e) erzeugt, aus einem per
`git archive` exportierten Baum, ohne HEAD zu bewegen. Eine Datei je Fall, Name = Fall."""
from pathlib import Path

import pytest

from spaces.marketing.claw import video_mund, video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S, szene
from spaces.marketing.claw.video_slides import komposition, zeitplan

DATEN = Path(__file__).parent / "daten" / "komposition_quer"
# neutrale Texte wie in den anderen Tests; die Figur "tux" liegt im Repository (video_werkbank/figuren)
ERKLAER = {"firma": "Eine Firma", "titel": "Ein Thema", "stufe": "Der erste Schritt", "stufe_nr": 2, "stufen": 4,
           "figur": "tux", "figur_name": "Figur"}
MUND = video_mund.keyframes([(0.0, 0), (0.5, 2), (1.0, 1), (2.5, 0)], 6.0)
HELL = {"grund_art": "hell", "akzent": "#FFD400"}

# Fall: (Szene, Schritte, Marke, Erklaer-Rahmen, Mund-CSS). Jede Vorlage vor der Mischform kommt vor, die Layouts
# 0, 1 und 2 (ueber `variante`), mit und ohne Erklaer-Rahmen, mit `mehr`, mit `bilder` und eine Clip-Szene.
FAELLE = {
    "ohne_rahmen_v0": (szene(variante=0), [S("titel", 0), S("stichpunkte", 1), S("zahl", 2)], {}, None, ""),
    "ohne_rahmen_v1": (szene(variante=1), [S("zitat", 0), S("vergleich", 1), S("titel", 2)], {}, None, ""),
    "ohne_rahmen_v2": (szene(variante=2), [S("agenda", 0), S("code", 1), S("bildschirm", 2)], {}, None, ""),
    "ohne_rahmen_mehr_v2": (szene(variante=2), [S("zahl", 0, mehr="Ein Kapitel"), S("vergleich", 1)], {}, None, ""),
    "erklaer_v0_ausgaenge": (szene(variante=0), [S("stichpunkte", 0, mehr="Ein Kapitel"), S("zahl", 1),
                                                 S("ausgaenge", 2)], {}, ERKLAER, MUND),
    "erklaer_gross_v1_bilder": (szene(variante=1), [S("titel", 0, bilder=["bild1.png"]),
                                                    S("stichpunkte", 1, mehr="Ein Kapitel", bilder=["bild2.png"]),
                                                    S("zitat", 2)], {}, {**ERKLAER, "figur_gross": True}, MUND),
    "erklaer_v2": (szene(variante=2), [S("agenda", 0), S("code", 1), S("bildschirm", 2)], {}, ERKLAER, ""),
    "clip": (szene(variante=0, bildart="clip"), [S("stichpunkte", 0), S("zahl", 1)], {}, None, ""),
    "hell_blende": (szene(variante=1, uebergang="blende"), [S("zahl", 0), S("zitat", 1)], HELL, None, ""),
}


def html_fall(name: str) -> str:
    sz, schritte, marke, erklaer, mund = FAELLE[name]
    plan = zeitplan({"schritte": schritte}, SAETZE_1_2_3, 6.0)
    return komposition(sz, plan, marke, "ton.wav", 6.0, erklaer=erklaer, mund_css=mund)


def test_jeder_fall_hat_eine_datei():
    assert sorted(p.stem for p in DATEN.glob("*.html")) == sorted(FAELLE)


@pytest.mark.parametrize("name", sorted(FAELLE))
def test_querformat_byte_gleich_wie_vor_der_mischform(name):
    # .gitattributes setzt *.html auf eol=lf; zur Sicherheit wird auf der gespeicherten Seite nur \r\n zu \n
    # (falls eine Auscheckung doch umwandelt), die Komposition selbst geht unveraendert als UTF-8 in den Vergleich
    gespeichert = (DATEN / f"{name}.html").read_bytes().replace(b"\r\n", b"\n")
    assert html_fall(name).encode("utf-8") == gespeichert


# --- vollbild.css nur mit Vollbild-Schritt ---------------------------------------------------

def _stil(html: str) -> str:
    return html.split("<style>", 1)[1].split("</style>", 1)[0]


@pytest.mark.parametrize("name", sorted(FAELLE))
def test_ohne_vollbild_schritt_kein_vollbild_css(name):
    vollbild = video_slides._baustein("vollbild.css")
    assert vollbild.strip() not in html_fall(name) and ".vollschritt" not in html_fall(name)


@pytest.mark.parametrize("format", [None, "hoch"])
@pytest.mark.parametrize("vorlage", list(video_slides.VOLLBILD_VORLAGEN))
@pytest.mark.parametrize("erklaer", [None, ERKLAER])
def test_vollbild_css_nach_erklaer_und_vor_hoch(vorlage, format, erklaer):
    sz = szene(variante=0, **({"format": format} if format else {}))
    plan = zeitplan({"schritte": [S("titel", 0), S(vorlage, 1)]}, SAETZE_1_2_3, 6.0)
    stil = _stil(komposition(sz, plan, {}, "ton.wav", 6.0, erklaer=erklaer))
    teile = [video_slides._baustein(d) for d in ("stil.css", "erklaer.css", "vollbild.css")]
    if format == "hoch":
        teile.append(video_slides._baustein("hoch.css"))
    stellen = [stil.index(t) for t in teile]
    assert stellen == sorted(stellen) and stil.count(teile[2]) == 1


def test_vollbild_css_ohne_verlauf():
    assert "gradient" not in video_slides._baustein("vollbild.css")         # flache Flaechen, kein Verlauf
