"""Quellenzeile auf den Folien (27.12.2026): der Text aus den Belegen einer Szene und sein Platz im HTML."""
import copy
import logging
import unicodedata

import pytest

from spaces.marketing.claw import markenprofil, stil_werkbank, video_kontext, video_slides, video_texte
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S, szene
from spaces.marketing.claw.video_quellen import QUELLEN_MAX, ZEILE_MAX, quellenzeile
from spaces.marketing.claw.video_slides import komposition, zeitplan
from spaces.marketing.workers.video_stimme import Satz
from spaces.marketing.workers.video_worte import Wort

ERKLAER = {"firma": "Muster GmbH", "titel": "Ein Thema", "stufe": "Der erste Schritt", "stufe_nr": 2, "stufen": 4,
           "figur": "tux", "figur_name": "Figur"}
ZEILE = "Quelle: Leitlinie 2024"
ELEMENT = f'<div class="quellenzeile">{ZEILE}</div>'


def B(*quellen):
    return [{"aussage": "Eine Aussage.", "quelle": q} for q in quellen]


# --- Text -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("quelle", [
    "auftrag", "konzept", "konzept-datei", " Auftrag ", "Marke.md", "marke.MD", "firma-a/Marke.md", "firma-a\\Marke.md",
    "bezug/companys/firma-a/Marke.md", "companys/Marke", "Marke-Verlauf/2026-12-01-1200.md",
    "bezug/companys/firma-a/Marke-Verlauf/2026-12-01-1200.md", "firma-a\\marke-verlauf\\2026-12-01-1200.md",
    "a/auftrag", "konzept.md", "Schulungen/Konzept.pdf", "x\\KONZEPT-DATEI.html", "Auf\u200btrag",
    "bezug/Konzepte/Reihe-1.html", "Bezug\\companys\\Muster GmbH.md", "/BEZUG/Companys/Muster GmbH/Notiz.md",
    "./bezug/Konzepte/Kunde.md", ".\\BEZUG\\companys\\X.md", "../bezug/Kunde.md", ".././ bezug /Kunde.md",
    "Unterlagen der Firma (Auszug)", "x/unterlagen der firma (auszug).md"])
def test_nicht_nennbare_quellen(quelle):
    assert quellenzeile(B(quelle)) == ""
    assert quellenzeile(B(quelle, "Schulungen/Leitlinie 2024.pdf")) == ZEILE


def test_interne_namen_heissen_wie_in_ihren_modulen():
    for name in (video_texte.AUFTRAG, video_texte.KONZEPT, video_kontext.RESERVIERT, video_kontext.KONZEPT_DATEI,
                 stil_werkbank.FAKTEN_NAME, f"{markenprofil.VERLAUF}/2026-12-01-1200.md",
                 f"{video_kontext.BEZUG_PRAEFIX}Konzepte/Reihe-1.html"):
        assert quellenzeile(B(name)) == "", name


@pytest.mark.parametrize("quelle,soll", [
    ("Schulungen/Leitlinie 2024.pdf", "Leitlinie 2024"),
    ("Schulungen\\Leitlinie 2024.PDF", "Leitlinie 2024"),
    ("Fassung 2.1", "Fassung 2.1"),
    ("Fassung 2.1.docx", "Fassung 2.1"),
    ("Tabelle.csv", "Tabelle.csv"),
    ("Schulungen/Konzept Rücken.pdf", "Konzept Rücken"),
    ("Schulungen/bezug/Plan.md", "Plan"),                        # nur der oberste Ordner zählt
    ("https://example.com/hilfe/Leitlinie.html?id=5&ziel=/a/b#teil", "Leitlinie"),
    ("Webseiten/https://example.com/hilfe#teil/2", "hilfe"),     # Rowboat: "<Quelle>/<Name>"
    ("https://example.com/?q=1", "example.com"),
    ("Fragen/Was heißt C#? Teil 2.md", "Was heißt C#? Teil 2"),  # keine Adresse
    ("Schulungen/Markenhandbuch.md", "Markenhandbuch"),
    ("Schulungen/Leitlinie_Rücken_2024-03-01 (1).pdf", "Leitlinie Rücken 2024-03-01 (1)"),
    ("Angebot.pdf.md", "Angebot"),
    ("Ordner/Angebot.md/", "Angebot"),
    ("./Ordner/../Angebot.md", "Angebot"),
    (unicodedata.normalize("NFD", "Übungen.md"), "Übungen"),     # Dateinamen vom Mac
    ("Ein\u202eName\u200b\n  mit\tLeerraum.md", "EinName mit Leerraum"),
    ("Kaputt\ud800.md", "Kaputt"),                               # liesse sich nicht als UTF-8 schreiben
    (".md", ".md")])
def test_name_ohne_ordner_und_endung(quelle, soll):
    assert quellenzeile(B(quelle)) == f"Quelle: {soll}"


@pytest.mark.parametrize("endung", ["pdf", "docx", "doc", "md", "txt", "html", "pptx", "xlsx"])
def test_diese_endungen_fallen_weg(endung):
    assert quellenzeile(B(f"Ordner/Plan.{endung}")) == "Quelle: Plan"


def test_mehrere_quellen_in_reihenfolge_und_einmal():
    assert quellenzeile(B("x/B.pdf", "auftrag", "A.md", "y/b.md", "A.md")) == "Quellen: B · A"
    assert quellenzeile(B("A", "B", "C", "D")) == "Quellen: A · B · C" and QUELLEN_MAX == 3


def test_gleicher_name_in_zwei_ordnern_wird_einmal_genannt():
    assert quellenzeile(B("Rücken/Leitlinie 2024.pdf", "Knie/Leitlinie 2024.pdf")) == ZEILE


def test_lange_zeile_endet_an_der_wortgrenze():
    namen = ["Leitfaden für die tägliche Arbeit im Büro", "Handbuch für neue Kolleginnen und Kollegen",
             "Ablauf der Einarbeitung in drei Wochen"]
    zeile = quellenzeile(B(*namen))
    voll = "Quellen: " + " · ".join(namen)
    assert len(zeile) <= ZEILE_MAX == 110 and zeile.endswith("…")
    rest = voll[len(zeile) - 1:]
    assert voll.startswith(zeile[:-1]) and rest[0] == " "
    assert zeile[-2] not in " ·"


@pytest.mark.parametrize("erste,soll", [
    ("a" * 96, "Quelle: " + "a" * 96 + "…"),                     # nur der erste Name bleibt sichtbar
    ("a · " + "b" * 92, "Quelle: a · " + "b" * 92 + "…"),        # ein Trenner im Namen zählt nicht als zweite Quelle
    ("a" * 80, "Quellen: " + "a" * 80 + " · zweite Quelle mit…")])
def test_nach_dem_schnitt_zaehlen_die_sichtbaren_namen(erste, soll):
    assert quellenzeile(B(erste, "zweite Quelle mit langem Namen")) == soll


def test_genau_volle_zeile_bleibt_und_ein_langes_wort_wird_hart_geschnitten():
    passt = "a" * (ZEILE_MAX - len("Quelle: "))
    assert quellenzeile(B(passt)) == "Quelle: " + passt
    lang = quellenzeile(B("a" * 300))
    assert len(lang) == ZEILE_MAX and lang.startswith("Quelle: aaa") and lang.endswith("a…")


@pytest.mark.parametrize("belege", [
    None, "", "auftrag", 5, {}, {"quelle": "A.md"}, [], [None, 5, "A.md", [], {}], [{"quelle": None}],
    [{"quelle": 7}], [{"quelle": ["A.md"]}], [{"quelle": "  "}], [{"quelle": "///"}], [{"quelle": "\u200b"}],
    [{"quelle": "_"}]])
def test_muell_wirft_nie_und_gibt_keine_leere_zeile(belege):
    assert quellenzeile(belege) == ""


def test_muell_neben_einer_quelle_und_unveraenderte_eingabe():
    belege = [None, {"aussage": "x"}, *B("Leitlinie 2024.pdf")]
    vorher = copy.deepcopy(belege)
    assert quellenzeile(belege) == ZEILE and belege == vorher


# --- HTML -----------------------------------------------------------------------------------------------------------

def _worte_saetze():
    """Saetze mit Wort-Zeiten: hochkant laeuft die Seite damit im Takt."""
    return [Satz(f"{t} Wort.", ab, 1.8, worte=[Wort(t, ab, ab + 0.5), Wort("Wort.", ab + 0.6, ab + 1.2)])
            for t, ab in (("Eins", 0.0), ("Zwei", 2.15), ("Drei", 4.3))]


FAELLE = {
    "quer": ({}, [S("titel", 0), S("stichpunkte", 1), S("zahl", 2)], None, False),
    "erklaer": ({"variante": 1}, [S("titel", 0), S("bildszene", 1)], ERKLAER, False),
    "person": ({}, [S("avatar", 0), S("zahl", 1)], {**ERKLAER, "figur_art": "person"}, False),
    "hoch": ({"format": "hoch"}, [S("titel", 0), S("stichpunkte", 1)], None, False),
    "hoch_erklaer": ({"format": "hoch"}, [S("titel", 0), S("zitat", 1)], ERKLAER, False),
    "hoch_takt": ({"format": "hoch"}, [S("bildszene", 0), S("titel", 1)], None, True),
}


def _html(fall, marke=None, **felder):
    extra, schritte, erklaer, takt = FAELLE[fall]
    saetze = _worte_saetze() if takt else SAETZE_1_2_3
    plan = zeitplan({"schritte": schritte}, saetze, 6.0, takt=takt)
    return komposition(szene(**extra, **felder), plan, marke or {}, "ton.wav", 6.0, erklaer=erklaer,
                       saetze=saetze if takt else None)


@pytest.mark.parametrize("fall", list(FAELLE))
@pytest.mark.parametrize("wert", ["", "   ", None, 5, ["Quelle: A"]])
def test_ohne_text_byte_gleich(fall, wert):
    ohne = _html(fall)
    assert _html(fall, quellenzeile=wert) == ohne == _html(fall, belege=B("Schulungen/Leitlinie 2024.pdf"))
    assert "quellenzeile" not in ohne


@pytest.mark.parametrize("fall", [f for f in FAELLE if f.startswith("hoch")])
def test_hochkant_nie(fall):
    assert _html(fall, quellenzeile=ZEILE) == _html(fall)


@pytest.mark.parametrize("fall", [f for f in FAELLE if not f.startswith("hoch")])
def test_quer_genau_ein_element_nach_allen_schritten(fall):
    html = _html(fall, quellenzeile=ZEILE)
    css = "\n" + video_slides._baustein("quellen.css")
    assert html.count(ELEMENT) == 1 and html.count(css) == 1
    assert html.index(ELEMENT) > html.rindex('<div id="schritt')
    assert html.replace("\n" + ELEMENT, "").replace(css, "") == _html(fall)        # sonst aendert sich nichts


def test_steht_nach_dem_kennzeichen_einer_person():
    """quellen.css haelt ihm rechts Platz frei (.kennzeichen ~ .quellenzeile), das geht nur in dieser Reihenfolge."""
    html = _html("person", quellenzeile=ZEILE)
    assert html.index('<div class="kennzeichen">') < html.index(ELEMENT)
    assert ".kennzeichen ~ .quellenzeile" in video_slides._baustein("quellen.css")


def test_ohne_lesbare_css_datei_ohne_zeile(monkeypatch, caplog):
    ohne, echt = _html("quer"), video_slides._baustein

    def baustein(name):
        if name == "quellen.css":
            raise FileNotFoundError("geheimer Pfad")
        return echt(name)

    monkeypatch.setattr(video_slides, "_baustein", baustein)
    with caplog.at_level(logging.WARNING, logger="video_slides"):
        assert _html("quer", quellenzeile=ZEILE) == ohne
    assert "FileNotFoundError" in caplog.text and "geheim" not in caplog.text


def test_name_wird_maskiert():
    html = _html("quer", quellenzeile=quellenzeile(B('Ordner/<i>Plan & "Ziel".md')))
    assert "<i>Plan" not in html and "&lt;i&gt;Plan &amp; &quot;Ziel&quot;</div>" in html


def test_liegt_ueber_vollbild_schritten_und_unter_der_blende():
    css = video_slides._baustein("quellen.css")
    assert "z-index: 8" in css and "gradient" not in css
    assert "z-index: 7" in video_slides._baustein("vollbild.css") and "z-index: 9" in video_slides._baustein("stil.css")
