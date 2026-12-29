"""Bildfilm der Video-Regie: die Grenzen je Machart, der Bildplan einer Szene und die Zeitpunkte der Einblendungen."""
from __future__ import annotations

import json
import random
from types import SimpleNamespace

import pytest

from spaces.marketing.claw import video_texte
from spaces.video.regie.werkzeuge import bildfilm, lauf
from spaces.video.regie.werkzeuge.bildfilm import BILD, FOLIEN, Grenzen, grenzen
from spaces.video.tests.regie_werkzeug_hilfe import sprechtext, szene_bild


def test_grenzen_je_machart() -> None:
    assert grenzen("folien") is FOLIEN and grenzen("bild") is BILD
    assert FOLIEN == Grenzen((3, 5), (8, 15), (35, 110), (2, 8), video_texte.BILDARTEN, "Folie")
    assert BILD == Grenzen((2, 4), (6, 12), (25, 80), (2, 8), ("bild",), "Einblendung")
    assert [grenzen(machart) for machart in lauf.MACHARTEN] == [FOLIEN, BILD]


def test_grenzen_sind_die_der_werkbank_und_des_auftrags() -> None:
    assert FOLIEN.szenen == (video_texte.SZENEN_MIN, video_texte.SZENEN_MAX)
    assert FOLIEN.woerter == (video_texte.WOERTER_MIN, video_texte.WOERTER_MAX)
    assert FOLIEN.saetze == (video_texte.SAETZE_MIN, video_texte.SAETZE_MAX)
    assert (FOLIEN.minuten, BILD.minuten) == ((lauf.MINUTEN_MIN, lauf.MINUTEN_MAX), lauf.MINUTEN_BILD)


# --- Bildplan ------------------------------------------------------------------------------------------------------

TEXT = "Erst kommt die Wärme. Dann folgt der Druck und am Ende die Ruhe."
BESTAND = {"werkbank-weit", "werkbank-nah", "regal"}
TITEL = {"art": "titel", "titel": "Wie Holz hält", "unterzeile": "Leim, Druck und Zeit"}
REIHE = {"art": "wortreihe", "ab_satz": 0, "woerter": ["Wärme", "Druck", "Ruhe"]}
TAFEL = {"art": "tafel", "ab_satz": 0, "ueberschrift": "Drei Dinge", "punkte": ["Wärme", "Druck"]}
ERSCHEINEN = {"form": "erscheinen", "ab_satz": 0, "stellen": 3, "folge": "links"}
AUSBREITEN = {"form": "ausbreiten", "ab_satz": 1, "von": "punkt", "dann": "unten", "licht": True}
MOTIV = "A tidy workbench seen from the front, soft side light"


def szene_mit(einblendung: object = None, *, nr: object = 2, text: object = TEXT, **plan: object) -> dict:
    """Eine Szene, wie ``bildplan_fehler`` sie bekommt: ``plan`` legt sich ueber einen gueltigen Bildplan."""
    roh = {"motiv": {"bestand": "regal"}, "bewegung": "zoom", "einblendung": einblendung} | plan
    return {"nr": nr, "sprechtext": text, "bildplan": bildfilm.bildplan_lesen(roh)}


def fehler(einblendung: object = None, *, bestellen: bool = False, **angaben: object) -> list[str]:
    saetze = bildfilm.bildplan_fehler(szene_mit(einblendung, **angaben), BESTAND, bestellen=bestellen)
    assert all(satz.startswith("Bildplan: ") for satz in saetze)
    return saetze


@pytest.mark.parametrize(("einblendung", "nr"), [
    (None, 2), (TITEL, 1), ({"art": "titel", "titel": "x" * 60, "unterzeile": "y" * 90}, 1),
    ({"art": "titel", "titel": "Ohne Unterzeile"}, 1), (REIHE, 2), (REIHE | {"woerter": ["w" * 24] * 2}, 2),
    (REIHE | {"ab_satz": 1, "woerter": ["a", "b", "c", "d"]}, 2), (TAFEL, 2),
    (TAFEL | {"ab_satz": 1, "ueberschrift": "u" * 40, "punkte": ["p" * 60] * 3}, 1), (TAFEL | {"punkte": ["eins"]}, 3)])
def test_gueltiger_plan_ergibt_keinen_satz(einblendung: object, nr: int) -> None:
    assert fehler(einblendung, nr=nr) == []


def test_ein_bild_das_es_nicht_gibt_ist_ein_satz_und_kein_pfad() -> None:
    for name in ("unbekannt", "../werkbank-weit", "C:\\x", "", "Werkbank-Weit", 7, None, ["regal"], {"a": 1}):
        szene = {"nr": 2, "sprechtext": TEXT, "bildplan": bildfilm.bildplan_lesen(
            {"motiv": {"bestand": name}, "bewegung": "zoom"})}
        (satz,) = bildfilm.bildplan_fehler(szene, {"werkbank-weit", "regal"})
        assert satz.startswith("Bildplan:") and "regal, werkbank-weit" in satz
        assert "../" not in satz and "C:" not in satz


@pytest.mark.parametrize("bestellen", [False, True])
def test_clip_kommt_erst_spaeter(bestellen: bool) -> None:
    assert fehler(bewegung="clip", bestellen=bestellen) == [
        "Bildplan: Die Bewegung clip gibt es erst ab Stufe 4 des Ausbaus. Nimm zoom."]


@pytest.mark.parametrize("plan", [{"bewegung": "schwenk"}, {"bewegung": None}, {"bewegung": ["zoom"]},
                                  {"motiv": None}, {"motiv": []}, {"motiv": {}}, {"motiv": MOTIV}])
def test_motiv_und_bewegung_sind_pflicht(plan: dict) -> None:
    assert len(fehler(**plan)) == len(fehler(**plan, bestellen=True)) == 1


# --- Textmotiv, Bezug und Bildpaar ---------------------------------------------------------------------------------


def test_textmotiv_gilt_nur_wenn_der_lauf_bestellen_kann() -> None:
    szene = szene_bild(2, motiv_text=MOTIV)
    assert bildfilm.bildplan_fehler(szene, BESTAND, bestellen=True) == []
    (satz,) = bildfilm.bildplan_fehler(szene, BESTAND)
    assert "Szene 2" in satz and "bestellt" in satz and MOTIV not in satz


@pytest.mark.parametrize(("text", "teile"), [
    ("x" * 19, ["19", "20 bis 400"]), ("x" * 401, ["401", "20 bis 400"]), (f"{MOTIV}\n{MOTIV}", ["Umbruch"]),
    ("", ["fehlt"]), (7, ["kein Text"]), (["x"], ["kein Text"])])
def test_was_an_einem_textmotiv_nicht_gilt(text: object, teile: list[str]) -> None:
    (satz,) = fehler(motiv={"text": text}, bestellen=True)
    assert all(teil in satz for teil in ("Szene 2", *teile))


@pytest.mark.parametrize("laenge", [20, 400])
def test_grenzen_des_textmotivs_gelten_mit(laenge: int) -> None:
    assert fehler(motiv={"text": "x" * laenge}, bestellen=True) == []


@pytest.mark.parametrize("bestellen", [False, True])
def test_motiv_nennt_nie_bestand_und_text_zugleich(bestellen: bool) -> None:
    (satz,) = fehler(motiv={"bestand": "regal", "text": MOTIV}, bestellen=bestellen)
    assert "Szene 2" in satz and "genau eines" in satz


@pytest.mark.parametrize("motiv", [{"bestand": "regal"}, {}, None, MOTIV])
def test_ohne_bestand_sagt_der_satz_dass_jedes_motiv_ein_text_ist(motiv: object) -> None:
    (satz,) = bildfilm.bildplan_fehler(szene_mit(motiv=motiv), set(), bestellen=True)
    assert "keinen Bestand" in satz and "jedes Motiv ein Text" in satz and "Es gibt nur" not in satz


@pytest.mark.parametrize(("plan", "bestellen"), [
    ({"bezug_auf_szene": 1, "bewegung": "bildpaar", "paar": ERSCHEINEN}, False),
    ({"bezug_auf_szene": 2, "bewegung": "bildpaar", "paar": AUSBREITEN}, False),
    *(({"bezug_auf_szene": 1, "bewegung": "bildpaar", "paar": paar}, False) for paar in (
        ERSCHEINEN | {"stellen": 1, "ab_satz": 1}, *(ERSCHEINEN | {"stellen": 6, "folge": f} for f in bildfilm.FOLGEN),
        *({"form": "ausbreiten", "ab_satz": 0, "von": von, "licht": False} for von in bildfilm.VON),
        *(AUSBREITEN | {"dann": dann} for dann in bildfilm.RICHTUNGEN))),
    ({"motiv": {"text": MOTIV}, "bezug_auf_szene": 1}, True),
    ({"motiv": {"text": MOTIV}, "bezug_auf_szene": 2, "bewegung": "bildpaar", "paar": ERSCHEINEN}, True)])
def test_gueltiger_bezug_und_gueltiges_paar(plan: dict, bestellen: bool) -> None:
    assert fehler(nr=3, bestellen=bestellen, **plan) == []


@pytest.mark.parametrize("bezug", ["2", 0, -1, 3, 4, 1.0, True, [1], {"nr": 1}])
def test_bezug_ist_die_nummer_einer_frueheren_szene(bezug: object) -> None:
    (satz,) = fehler(nr=3, bezug_auf_szene=bezug, bewegung="bildpaar", paar=ERSCHEINEN)
    assert "Szene 3" in satz and "bezug_auf_szene" in satz and "früheren" in satz


def test_szene_eins_hat_keine_fruehere() -> None:
    (satz,) = fehler(nr=1, motiv={"text": MOTIV}, bezug_auf_szene=1, bestellen=True)
    assert "Szene 1" in satz and "bezug_auf_szene" in satz


@pytest.mark.parametrize("nr", [1, 2])
@pytest.mark.parametrize("motiv", [{"bestand": "regal"}, {"text": MOTIV}])
@pytest.mark.parametrize("bezug", [None, 0, "1", 2, 9])
def test_rat_zum_bezug_eines_bildpaars_laesst_sich_befolgen(nr: int, motiv: dict, bezug: object) -> None:
    """Zwei Versuche hat eine Szene: Wer den Rat befolgt, darf danach keinen neuen Fehler bekommen."""
    szene = szene_mit(nr=nr, motiv=motiv, bewegung="bildpaar", bezug_auf_szene=bezug, paar=ERSCHEINEN)
    (satz,) = bildfilm.bildplan_fehler(szene, BESTAND, bestellen=True)
    ganzes = " text beschreibt dann das ganze Bild." if "text" in motiv else ""
    assert satz.endswith(f"Gibt es keine passende, nimm zoom und lass bezug_auf_szene und paar weg.{ganzes}")
    film = {1: {}, 2: {}}
    assert bildfilm.bezug_fehler(film | {nr: szene}, bestellen=True) == (
        [] if bezug is None else [satz])                        # wortgleich, nie doppelt
    befolgt = szene_mit(nr=nr, motiv=motiv)
    assert bildfilm.bildplan_fehler(befolgt, BESTAND, bestellen=True) == [] == bildfilm.bezug_fehler(
        film | {nr: befolgt})


@pytest.mark.parametrize("nr", [1, 2])
def test_rat_zum_bezug_eines_textmotivs_laesst_sich_befolgen(nr: int) -> None:
    szene = szene_mit(nr=nr, motiv={"text": MOTIV}, bezug_auf_szene=nr)
    (satz,) = bildfilm.bildplan_fehler(szene, BESTAND, bestellen=True)
    assert satz.endswith("Gibt es keine passende, lass das Feld weg. text beschreibt dann das ganze Bild.")
    assert bildfilm.bezug_fehler({1: {}, 2: {}} | {nr: szene}, bestellen=True) == [satz]
    assert fehler(nr=nr, motiv={"text": MOTIV}, bestellen=True) == []


def test_ohne_credits_sagt_der_rat_nichts_vom_text() -> None:
    """Ein Film nur aus dem Bestand bekommt dieselben Saetze wie immer."""
    szene = szene_mit(nr=2, motiv={"text": MOTIV}, bewegung="bildpaar", bezug_auf_szene=5, paar=ERSCHEINEN)
    _, satz = bildfilm.bildplan_fehler(szene, BESTAND)
    assert satz.endswith("Gibt es keine passende, nimm zoom und lass bezug_auf_szene und paar weg.")
    assert bildfilm.bezug_fehler({1: {}, 2: szene}) == [satz]


def test_ohne_credits_kommen_motiv_und_bezug_auf_einmal() -> None:
    motiv, bezug = fehler(nr=3, motiv={"text": MOTIV}, bezug_auf_szene=1)
    assert "bestellt" in motiv and "nur bei der Bewegung bildpaar" in bezug and "text" not in bezug


def test_bezug_steht_nicht_bei_einem_bestandsbild_mit_zoom() -> None:
    for bestellen in (False, True):
        (satz,) = fehler(nr=3, bezug_auf_szene=1, bestellen=bestellen)
        assert "Szene 3" in satz and "bezug_auf_szene" in satz and "bildpaar" in satz
        assert ("text" in satz) is bestellen        # ohne Credits steht nichts vom Bestellen im Satz


def test_bildpaar_verlangt_bezug_und_paar() -> None:
    (ohne_bezug,) = fehler(bewegung="bildpaar", paar=ERSCHEINEN)
    (ohne_paar,) = fehler(bewegung="bildpaar", bezug_auf_szene=1)
    (nur_paar,) = fehler(paar=ERSCHEINEN)
    assert "bezug_auf_szene" in ohne_bezug and "paar" in ohne_paar and "nur bei" in nur_paar
    assert all("Szene 2" in satz for satz in (ohne_bezug, ohne_paar, nur_paar))
    assert len(fehler(bewegung="bildpaar")) == 2


@pytest.mark.parametrize(("paar", "teil"), [
    *((ERSCHEINEN | {"stellen": anzahl}, "1 bis 6") for anzahl in (0, 7, "3", 3.0, True, None)),
    *((ERSCHEINEN | {"folge": folge}, "staerke, links oder oben") for folge in ("rechts", None, ["links"])),
    *((art | {"ab_satz": ab}, "von 0 bis 1") for art in (ERSCHEINEN, AUSBREITEN) for ab in (-1, 2, "0", True, None)),
    *((AUSBREITEN | {"von": von}, "von ist") for von in ("mitte", None, ["punkt"])),
    *((AUSBREITEN | {"licht": licht}, "licht") for licht in (1, "true", None)),
    (AUSBREITEN | {"dann": "punkt"}, "dann ist"), (AUSBREITEN | {"dann": ["unten"]}, "dann ist"),
    (AUSBREITEN | {"von": "links"}, "nur bei von punkt"),
    *((paar, "form ist") for paar in ({}, {"form": "wischen"}, {"form": ["erscheinen"]}, {"form": None})),
    *((paar, "Objekt") for paar in ("erscheinen", [ERSCHEINEN], 7, False))])
def test_was_an_einem_paar_nicht_gilt_ist_ein_satz(paar: object, teil: str) -> None:
    (satz,) = fehler(bewegung="bildpaar", bezug_auf_szene=1, paar=paar)
    assert teil in satz and "Szene 2" in satz


def test_lesen_behaelt_das_paar_ohne_fremde_felder() -> None:
    fremd = {"ort": [400, 300], "punkt": "960,500", "datei": "C:/x"}
    for paar in (ERSCHEINEN, AUSBREITEN):
        roh = {"motiv": {"bestand": "regal"}, "bewegung": "bildpaar", "bezug_auf_szene": 1, "paar": paar | fremd}
        plan = bildfilm.bildplan_lesen(roh)
        assert plan["paar"] == paar and bildfilm.bildplan_lesen(plan) == plan
        assert roh["paar"]["ort"] == [400, 300]
    ohne = {"form": "ausbreiten", "ab_satz": 0, "von": " links ", "dann": None, "licht": False}
    assert bildfilm.bildplan_lesen({"paar": ohne})["paar"] == {"form": "ausbreiten", "ab_satz": 0, "von": "links",
                                                               "licht": False}
    assert "paar" not in bildfilm.bildplan_lesen({"paar": None})


def test_bezug_zeigt_nur_auf_eine_fruehere_szene() -> None:
    szenen = {1: szene_bild(1, "werkbank-weit"), 2: szene_bild(2, "werkbank-nah", bezug=2, paar=ERSCHEINEN)}
    (satz,) = bildfilm.bezug_fehler(szenen)
    assert "Szene 2" in satz
    assert satz in bildfilm.bildplan_fehler(szenen[2], BESTAND)     # derselbe Satz, er steht also nie doppelt da


def test_bezug_im_ganzen_film() -> None:
    gut = {nr: szene_bild(nr, bezug=nr - 1 or None, paar=ERSCHEINEN if nr > 1 else None) for nr in range(1, 5)}
    assert bildfilm.bezug_fehler(gut) == [] == bildfilm.bezug_fehler({})
    assert bildfilm.bezug_fehler({1: {}, 2: {"bildplan": None}, 3: gut[3]}) == []       # noch nicht geschrieben
    (satz,) = bildfilm.bezug_fehler({1: gut[1], 4: gut[4]})
    assert "Szene 4" in satz and "Szene 3" in satz and "nicht" in satz
    assert len(bildfilm.bezug_fehler({nr: szene_bild(nr, bezug=9, paar=ERSCHEINEN) for nr in (1, 2)})) == 2


@pytest.mark.parametrize(("einblendung", "nr", "teil"), [
    (TITEL, 2, "Szene 1"), (TITEL | {"titel": "x" * 61}, 1, "61"), (TITEL | {"titel": " "}, 1, "titel fehlt"),
    (TITEL | {"unterzeile": "x" * 91}, 1, "91"), (TITEL | {"unterzeile": 7}, 1, "unterzeile"),
    (REIHE | {"woerter": ["Wärme"]}, 2, "2 bis 4"), (REIHE | {"woerter": list("abcde")}, 2, "2 bis 4"),
    (REIHE | {"woerter": "Wärme"}, 2, "2 bis 4"), (REIHE | {"woerter": ["Wärme", "x" * 25]}, 2, "25"),
    (REIHE | {"woerter": ["Wärme", 7]}, 2, "Wort 2"), (REIHE | {"woerter": ["Wärme", ""]}, 2, "Wort 2"),
    (TAFEL | {"punkte": []}, 2, "1 bis 3"), (TAFEL | {"punkte": list("abcd")}, 2, "1 bis 3"),
    (TAFEL | {"punkte": ["x" * 61]}, 2, "61"), (TAFEL | {"ueberschrift": "x" * 41}, 2, "41"),
    (TAFEL | {"ueberschrift": None}, 2, "ueberschrift"),
    *((art | {"ab_satz": ab}, 2, "von 0 bis 1") for art in (REIHE, TAFEL) for ab in (-1, 2, 1.0, "1", True, None)),
    *((TAFEL | {"ueberschrift": text}, 2, "ueberschrift")
      for text in ("zwei\nZeilen", "ein\x07Ton", "zwei\u2028Zeilen", "auf <<<", "zu >>>")),
    (TAFEL | {"punkte": ["gut", "zwei\nZeilen"]}, 2, "Punkt 2"), (REIHE | {"woerter": ["gut", "<<<"]}, 2, "Wort 2"),
    (TITEL | {"titel": "zwei\nZeilen"}, 1, "titel"), (TITEL | {"unterzeile": "zu >>>"}, 1, "unterzeile"),
    ({"art": "laufschrift"}, 2, "art ist"), ({"art": ["titel"]}, 2, "art ist"), ({}, 2, "art ist"),
    ("Titel", 2, "null"), ([TITEL], 1, "null"), ("", 2, "null"), (False, 2, "null")])
def test_was_an_einer_einblendung_nicht_gilt_ist_ein_satz(einblendung: object, nr: int, teil: str) -> None:
    (satz,) = fehler(einblendung, nr=nr)
    assert teil in satz


def test_alle_maengel_auf_einmal() -> None:
    assert len(fehler(TITEL | {"titel": "x" * 61, "unterzeile": "a\nb"}, motiv={"bestand": "x"}, bewegung="clip")) == 5


def test_lesen_nimmt_nur_bekanntes_und_kuerzt_leerraum() -> None:
    roh = {"motiv": {"bestand": " regal ", "pfad": "C:/x"}, "bewegung": "zoom ", "mischung": [], "datei": "x",
           "einblendung": {"art": "tafel", "ab_satz": 0, "ueberschrift": " Drei Dinge\n",
                           "punkte": [" Wärme ", "Druck"], "farbe": "rot", "woerter": ["x"]}, "bezug_auf_szene": None}
    plan = bildfilm.bildplan_lesen(roh)
    assert plan == {"motiv": {"bestand": "regal"}, "bewegung": "zoom", "einblendung": TAFEL}
    assert bildfilm.bildplan_lesen(plan) == plan
    assert roh["einblendung"]["farbe"] == "rot"
    assert bildfilm.bildplan_lesen({"motiv": {"bestand": "regal"}, "bewegung": "zoom"})["einblendung"] is None
    ohne = bildfilm.bildplan_lesen({"einblendung": {"art": "titel", "titel": "Holz", "unterzeile": None}})
    assert ohne["einblendung"] == {"art": "titel", "titel": "Holz", "unterzeile": ""}


UNSINN = [None, True, 0, -1, 1.5, float("nan"), "", "x", "\ud800", [], [None], {}, {"a": []}, {"bestand": {}},
          {"text": None}, {"art": {}}, {"art": "titel"}, {"art": "wortreihe", "woerter": {}},
          {"art": "tafel", "punkte": [[], {}]}, {"form": {}}, {"form": "erscheinen", "stellen": {}},
          {"form": "ausbreiten", "von": [], "dann": {}}]


@pytest.mark.parametrize("roh", UNSINN)
def test_kein_unsinn_wirft(roh: object) -> None:
    plan = bildfilm.bildplan_lesen(roh)
    assert (plan is None) == (not isinstance(roh, dict))
    plaene = [plan, roh] + [bildfilm.bildplan_lesen({feld: roh}) for feld in ("motiv", "bewegung", "einblendung",
                                                                             "bezug_auf_szene", "paar")]
    plaene.append(bildfilm.bildplan_lesen({"bewegung": "bildpaar", "bezug_auf_szene": roh, "paar": roh}))
    for eintrag in plaene:
        for nr, text in ((1, TEXT), (roh, roh)):
            szene = {"nr": nr, "sprechtext": text, "bildplan": eintrag}
            assert bildfilm.bildplan_fehler(szene, BESTAND) and bildfilm.bildplan_fehler(szene, (), bestellen=True)
            assert bildfilm.neben_fehler(szene, szene) == []
            assert all(isinstance(satz, str) for satz in bildfilm.bezug_fehler({2: szene}))
        assert all(isinstance(text, str) for text in bildfilm.einblendung_texte(eintrag))


def test_ohne_bildplan_ein_satz() -> None:
    for szene in ({"nr": 2, "sprechtext": TEXT}, {"nr": 2, "sprechtext": TEXT, "bildplan": None}):
        assert len(bildfilm.bildplan_fehler(szene, BESTAND)) == 1


# --- Nachbarn, Texte, Laenge ---------------------------------------------------------------------------------------


def test_nachbarn_zeigen_nicht_dasselbe_bild() -> None:
    zwei, drei = szene_mit(nr=2), szene_mit(nr=3)
    (satz,) = bildfilm.neben_fehler(drei, zwei)
    assert satz.startswith("Bildplan:") and "Szene 3" in satz and "Szene 2" in satz
    assert bildfilm.neben_fehler(drei, szene_mit(nr=2, motiv={"bestand": "werkbank-nah"})) == []
    assert bildfilm.neben_fehler(drei, None) == []


def test_nachbarn_mit_demselben_text_sind_dasselbe_bild() -> None:
    zwei = szene_bild(2, motiv_text=MOTIV)
    for text in (MOTIV, f"{MOTIV}.", MOTIV.upper(), MOTIV.replace(" ", "  ")):
        (satz,) = bildfilm.neben_fehler(szene_bild(3, motiv_text=text), zwei)
        assert satz.startswith("Bildplan:") and "Szene 3" in satz and "Szene 2" in satz and "Bestand" not in satz
        assert "schreib einen anderen text" in satz and "anderes Bild" not in satz
    assert bildfilm.neben_fehler(szene_bild(3, motiv_text=f"{MOTIV}, close"), zwei) == []
    # auch mit verschiedenem Bezug: verglichen wird nur der Text
    assert len(bildfilm.neben_fehler(szene_bild(3, motiv_text=MOTIV, bezug=2), szene_bild(2, motiv_text=MOTIV, bezug=1))
               ) == 1
    # ein Bild des Bestands, das zufaellig so heisst, ist ein anderes
    assert bildfilm.neben_fehler(szene_bild(3, "regal"), szene_bild(2, motiv_text="regal")) == []
    assert list(bildfilm.film_fehler({2: zwei, 3: szene_bild(3, motiv_text=MOTIV)})) == [3]


def test_film_fehler_trifft_die_spaetere_szene_und_nur_direkte_nachbarn() -> None:
    namen = {1: "regal", 2: "werkbank-nah", 3: "regal", 4: "regal", 6: "regal"}
    szenen = {nr: szene_mit(nr=nr, motiv={"bestand": namen[nr]}) for nr in (4, 6, 3, 1, 2)}
    gefunden = bildfilm.film_fehler(szenen)
    assert list(gefunden) == [4] and "Szene 3" in gefunden[4][0]
    assert bildfilm.film_fehler({}) == {}


def test_einblendung_texte_nennt_alles_was_im_bild_steht() -> None:
    def texte(einblendung: object) -> list[str]:
        return bildfilm.einblendung_texte(szene_mit(einblendung)["bildplan"])

    assert texte(TITEL) == ["Wie Holz hält", "Leim, Druck und Zeit"]
    assert texte({"art": "titel", "titel": "Holz"}) == ["Holz"]
    assert texte(REIHE) == ["Wärme", "Druck", "Ruhe"]
    assert texte(TAFEL) == ["Drei Dinge", "Wärme", "Druck"]
    assert texte(None) == [] == bildfilm.einblendung_texte(None)


def test_ziel_woerter() -> None:
    assert [bildfilm.ziel_woerter(*fall) for fall in ((2, 12), (4, 6), (3, 9))] == [30, 70, 50]


# --- Laenge und Wortreihe ------------------------------------------------------------------------------------------


def test_hoechst_woerter_ist_ein_fuenftel_mehr_und_nie_ueber_der_harten_grenze() -> None:
    assert [bildfilm.hoechst_woerter(ziel) for ziel in (30, 43, 50, 66, 67, 70, 80)] == [36, 52, 60, 80, 80, 80, 80]
    for ziel in range(1, 81):           # aufgerundet, ohne einen Rechenfehler der Kommazahl
        assert bildfilm.hoechst_woerter(ziel) == min(80, -(-ziel * 12 // 10))


def test_eine_zu_lange_szene_wird_mit_der_genauen_grenze_abgelehnt() -> None:
    satz = bildfilm.laenge_fehler(3, sprechtext(61), 43)
    assert satz == "Szene 3 hat 61 Wörter, vorgesehen sind höchstens 52. Kürze den Sprechtext auf etwa 43."


def test_genau_an_der_grenze_ist_eine_szene_nicht_zu_lang() -> None:
    assert bildfilm.laenge_fehler(3, sprechtext(52), 43) is None
    assert bildfilm.laenge_fehler(3, sprechtext(53), 43) is not None
    assert bildfilm.laenge_fehler(3, "", 43) is None


def test_rat_zur_laenge_laesst_sich_in_jedem_film_befolgen() -> None:
    """Wer auf etwa das Ziel kuerzt oder ergaenzt, liegt zwischen beiden Grenzen, auch ein Stueck daneben."""
    for minuten in range(BILD.minuten[0], BILD.minuten[1] + 1):
        for anzahl in range(BILD.szenen[0], BILD.szenen[1] + 1):
            ziel = bildfilm.ziel_woerter(minuten, anzahl)
            for woerter in range(round(0.9 * ziel), round(1.1 * ziel) + 1):
                text = sprechtext(woerter)
                assert BILD.woerter[0] <= woerter <= BILD.woerter[1]
                assert bildfilm.laenge_fehler(2, text, ziel) is None
                assert video_texte.video_pruefen({2: {"sprechtext": text}}, ziel_woerter=ziel) == {}


def reihe(*woerter: object) -> dict:
    return {"einblendung": {"art": "wortreihe", "ab_satz": 0, "woerter": list(woerter)}}


def test_haengendes_eigenschaftswort_in_der_wortreihe() -> None:
    text = "Die fest verschraubte Platte trägt die Werkbank."
    assert bildfilm.reihe_fehler(4, reihe("fest verschraubte", "Werkbank"), text) == [
        "Szene 4: In der Wortreihe steht ‚fest verschraubte‘ ohne sein Hauptwort. Nimm das Hauptwort dazu oder wähle "
        "ein anderes Wort."]
    assert bildfilm.reihe_fehler(4, reihe("fest verschraubte Platte", "Werkbank"), text) == []
    assert bildfilm.reihe_fehler(4, reihe("Platte", "Werkbank"), text) == []
    assert len(bildfilm.reihe_fehler(4, reihe("verschraubte", "die"), text.replace(" ", "\n"))) == 2


def test_rat_zur_wortreihe_fuehrt_nicht_ueber_die_zeichengrenze() -> None:
    """Passt das Hauptwort nicht mehr in den Eintrag, raet der Satz nicht dazu."""
    text = "Die fest verschraubte Werkbank steht. Das Regal auch."
    (satz,) = bildfilm.reihe_fehler(4, reihe("fest verschraubte", "Regal"), text)
    assert "Nimm das Hauptwort dazu" not in satz and "24 Zeichen" in satz and "anderes Wort" in satz
    assert any("24" in s for s in fehler(REIHE | {"woerter": ["fest verschraubte Werkbank", "Regal"]}, text=text))


@pytest.mark.parametrize(("eintrag", "text"), [
    ("schnell", "Das geht schnell, sicher und leise."),
    ("schnell", "Das geht schnell. Danach ist Ruhe."),
    ("schnell", "Das geht schnell – Regal um Regal."),
    ("schnell", "Das geht schnell „Regal um Regal“."),
    ("schnell", "Am Regal geht es schnell"),
    ("schnell", "Das geht schnell und leise am Regal."),
    ("schnell", "Das geht überschnell Regal um Regal."),
    ("schnell", "Das geht schnell-drehend Regal um Regal."),
    ("schnelle", "Das geht schnell Regal um Regal."),
    ("schnell,", "Das geht schnell, Regal um Regal."),
    ("Regal", "Das Regal Mitte steht fest."),
    ("12", "Hier stehen 12 Regale."),
])
def test_kein_haengendes_eigenschaftswort(eintrag: str, text: str) -> None:
    assert bildfilm.reihe_fehler(4, reihe(eintrag, "leise"), text) == []


@pytest.mark.parametrize("plan", [None, 7, {}, {"einblendung": None}, {"einblendung": []}, {"einblendung": TITEL},
                                  {"einblendung": TAFEL}, {"einblendung": {"art": []}},
                                  {"einblendung": {"art": "wortreihe"}}, {"einblendung": REIHE | {"woerter": "die"}},
                                  reihe(None, 3, "", "  ", ["die"])])
def test_ohne_lesbare_wortreihe_kein_satz(plan: object) -> None:
    assert bildfilm.reihe_fehler(4, plan, "Die Platte trägt die Werkbank.") == []


# --- Zeitpunkte ----------------------------------------------------------------------------------------------------

SAETZE = [SimpleNamespace(text="Erst kommt die Wärme.", start_s=0.0, dauer_s=2.0),
          SimpleNamespace(text="Dann folgt der Druck und am Ende die Ruhe.", start_s=2.15, dauer_s=4.0)]
DREI = [SimpleNamespace(text="Ein Satz.", start_s=start, dauer_s=2.0) for start in (0.0, 2.15, 4.3)]


def zeiten(einblendung: dict, saetze: list, dauer_s: float) -> list[tuple[int, float, float]]:
    """Stufe, Beginn und Ende; prueft dabei, was fuer jede Folge gilt."""
    folge = bildfilm.auftritte({"einblendung": einblendung}, saetze, dauer_s)
    assert all(a.art == einblendung["art"] and 0 <= a.start_s < a.ende_s <= dauer_s for a in folge)
    assert all(a.ende_s == b.start_s and a.stufe < b.stufe for a, b in zip(folge, folge[1:]))
    return [(a.stufe, a.start_s, a.ende_s) for a in folge]


def ungefaehr(*stufen: tuple[int, float, float]) -> list:
    return [pytest.approx(stufe, abs=0.01) for stufe in stufen]


def test_wortreihe_wird_hell_wo_das_wort_gesprochen_wird() -> None:
    plan = {"einblendung": {"art": "wortreihe", "ab_satz": 0, "woerter": ["Wärme", "Druck", "Ruhe"]}}
    a = bildfilm.auftritte(plan, SAETZE, 6.3)
    assert [x.stufe for x in a] == [1, 2, 3]
    assert [x.start_s for x in a] == pytest.approx([1.43, 3.58, 5.67], abs=0.01)
    assert [x.ende_s for x in a] == pytest.approx([3.58, 5.67, 5.9], abs=0.01)


def test_wortreihe_findet_ohne_gross_und_klein_und_erst_ab_ihrem_satz() -> None:
    assert zeiten(REIHE | {"woerter": ["WÄRME", "am  ende"]}, SAETZE, 6.3) == ungefaehr((1, 1.43, 4.53), (2, 4.53, 5.9))
    saetze = [SimpleNamespace(text="Druck und Ruhe.", start_s=0.0, dauer_s=1.0), *SAETZE[1:]]
    assert zeiten(REIHE | {"ab_satz": 1, "woerter": ["Druck", "Ruhe"]}, saetze, 6.3) == ungefaehr(
        (1, 3.58, 5.67), (2, 5.67, 5.9))


@pytest.mark.parametrize("woerter", [["Wärme", "Kälte", "Ruhe"], ["Druck", "Wärme", "Ruhe"], ["Ruhe", "Ruhe", "Ruhe"],
                                     ["Wärme", "Druck", "Uhe"], ["Wärme", "Druck", "Ruh"]])
def test_wortreihe_ohne_fundstelle_oder_reihenfolge_verteilt_sich_gleichmaessig(woerter: list[str]) -> None:
    assert zeiten(REIHE | {"woerter": woerter}, SAETZE, 6.3) == ungefaehr((1, 0.0, 2.65), (2, 2.65, 5.3), (3, 5.3, 5.9))


def test_wort_als_teil_eines_anderen_zaehlt_nicht() -> None:
    saetze = [SimpleNamespace(text="Die Unruhe und der Ruhe-Raum weichen der Ruhe.", start_s=0.0, dauer_s=4.6)]
    assert zeiten(REIHE | {"woerter": ["Unruhe", "Ruhe"]}, saetze, 6.0)[1][1] == pytest.approx(4.1, abs=0.01)


def test_wort_mit_ergaenzungsstrich_zaehlt() -> None:
    saetze = [SimpleNamespace(text="Auf die Wärme- und Druckphase folgt die Ruhe.", start_s=0.0, dauer_s=4.5)]
    assert zeiten(REIHE | {"woerter": ["Wärme", "Ruhe"]}, saetze, 6.0) == ungefaehr((1, 0.8, 4.0), (2, 4.0, 5.6))


def test_tafel_folgt_den_saetzen() -> None:
    assert zeiten(TAFEL, DREI, 6.5) == ungefaehr((0, 0.0, 2.15), (1, 2.15, 4.3), (2, 4.3, 6.1))
    assert zeiten(TAFEL | {"ab_satz": 1, "punkte": ["eins"]}, DREI, 6.5) == ungefaehr((0, 2.15, 4.3), (1, 4.3, 6.1))


def test_tafel_ohne_genug_saetze_verteilt_den_rest_gleichmaessig() -> None:
    drei = TAFEL | {"punkte": ["eins", "zwei", "drei"]}
    assert zeiten(drei, DREI[:1], 4.4) == ungefaehr((0, 0.0, 1.0), (1, 1.0, 2.0), (2, 2.0, 3.0), (3, 3.0, 4.0))
    assert zeiten(drei, DREI, 6.5) == ungefaehr((0, 0.0, 2.15), (1, 2.15, 4.3), (2, 4.3, 5.2), (3, 5.2, 6.1))


@pytest.mark.parametrize(("satz_s", "dauer_s", "ende"), [(2.0, 9.0, 3.0), (4.2, 9.0, 4.2), (2.0, 2.5, 2.1),
                                                         (8.0, 8.2, 7.8)])
def test_titel_steht_bis_zum_ende_des_ersten_satzes(satz_s: float, dauer_s: float, ende: float) -> None:
    saetze = [SimpleNamespace(text="Ein Satz.", start_s=0.0, dauer_s=satz_s)]
    assert zeiten(TITEL, saetze, dauer_s) == ungefaehr((0, 0.4, ende))


def test_stellen_beginnen_mit_ihrem_satz() -> None:
    assert bildfilm.paar_zeiten(ERSCHEINEN, DREI, 8.0) == (0.0, 2.15, 4.3)
    assert bildfilm.paar_zeiten(ERSCHEINEN | {"ab_satz": 1, "stellen": 1}, DREI, 8.0) == (2.15,)


def test_stellen_ohne_eigenen_satz_teilen_sich_den_rest() -> None:
    saetze = [SimpleNamespace(text="Eins.", start_s=0.0, dauer_s=2.0),
              SimpleNamespace(text="Zwei.", start_s=2.0, dauer_s=2.0)]
    zeiten = bildfilm.paar_zeiten({"form": "erscheinen", "ab_satz": 0, "stellen": 4, "folge": "links"}, saetze, 10.0)
    assert zeiten[:2] == (0.0, 2.0) and zeiten[1] < zeiten[2] < zeiten[3] < 10.0 - bildfilm.PAAR_SCHLUSS_S
    assert zeiten == pytest.approx((0.0, 2.0, 4.267, 6.533), abs=0.001)


def test_ausbreiten_hat_eine_zeit_und_mit_dann_zwei() -> None:
    ohne = {feld: wert for feld, wert in AUSBREITEN.items() if feld != "dann"}
    assert bildfilm.paar_zeiten(ohne, DREI, 8.0) == (2.15,)
    assert bildfilm.paar_zeiten(AUSBREITEN, DREI, 8.0) == (2.15, 4.3)
    # nach dem letzten Satz kommt keiner mehr: die Mitte bis zum Schluss des Paars
    assert bildfilm.paar_zeiten(AUSBREITEN | {"ab_satz": 2}, DREI, 8.0) == pytest.approx((4.3, 5.55))


@pytest.mark.parametrize("dauer_s", [0.5, 1.2, 5.0])
def test_zeiten_einer_kurzen_szene_laufen_nie_zurueck(dauer_s: float) -> None:
    for paar in (ERSCHEINEN | {"stellen": 6}, AUSBREITEN):
        zeiten = bildfilm.paar_zeiten(paar, DREI, dauer_s)
        assert all(0 <= a <= b for a, b in zip(zeiten, zeiten[1:]))


def test_ohne_einblendung_keine_auftritte() -> None:
    assert bildfilm.auftritte({"einblendung": None}, SAETZE, 6.3) == []


@pytest.mark.parametrize("einblendung", [TITEL, REIHE, REIHE | {"woerter": list("abcd")}, TAFEL])
def test_eine_sekunde_genuegt_und_der_letzte_stand_ist_zu_sehen(einblendung: dict) -> None:
    folge = zeiten(einblendung, SAETZE, 1.0)
    letzte = {"titel": 0, "wortreihe": len(einblendung.get("woerter", ())), "tafel": 2}[einblendung["art"]]
    assert folge[-1][0] == letzte and folge[-1][2] == pytest.approx(0.6)
    assert zeiten(einblendung, SAETZE, 0.3) == []


def test_jede_satzzeit_ergibt_eine_lueckenlose_folge() -> None:
    zufall = random.Random(7)
    for _ in range(3000):
        saetze = [SimpleNamespace(text=zufall.choice([TEXT, "Druck, Druck.", "Ruhe."]),
                                  start_s=zufall.choice([-1.0, 0.0, zufall.uniform(0, 12)]),
                                  dauer_s=zufall.choice([0.0, zufall.uniform(0, 6)]))
                  for _ in range(zufall.randint(1, 5))]
        ab, dauer = zufall.randrange(len(saetze)), zufall.choice([0.0, 0.7, 1.0, zufall.uniform(0, 14)])
        for einblendung in (TITEL, REIHE | {"ab_satz": ab}, TAFEL | {"ab_satz": ab, "punkte": ["p"] * (ab % 3 + 1)}):
            folge = zeiten(einblendung, saetze, dauer)
            assert bool(folge) == (dauer > 0.6)
            assert all(ende - start > 0.19 for _, start, ende in folge)


# --- Texte fuer das Modell -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("form", [bildfilm.SZENEN_FORM, bildfilm.SZENEN_FORM_LISTE,
                                  bildfilm.szenen_form(False, bestellen=True),
                                  bildfilm.szenen_form(True, bestellen=True, bestand=False)])
def test_szenen_form_zeigt_den_ganzen_bildplan(form: str) -> None:
    beispiel, *weitere = [json.loads(zeile) for zeile in form.replace("\n ", " ").splitlines()
                          if zeile.startswith("{")]
    einblendungen, paare = weitere[:3], weitere[3:]
    (szene,) = beispiel["szenen"]
    assert set(szene) == {"nr", "sprechtext", "bildplan", "belege", "ohne_sachaussage", "aendert_text"}
    assert szene["bildplan"]["bewegung"] == "zoom|bildpaar" and szene["bildplan"]["einblendung"] is None
    assert [e["art"] for e in einblendungen] == list(bildfilm.EINBLENDUNGEN)
    for einblendung in einblendungen:       # jedes gezeigte Feld kommt beim Lesen auch an
        assert bildfilm.bildplan_lesen({"einblendung": einblendung})["einblendung"] == einblendung
    assert [paar["form"] for paar in paare] == list(bildfilm.PAAR_FORMEN) and "bezug_auf_szene" in form
    for paar in paare:
        assert bildfilm.bildplan_lesen({"paar": paar})["paar"] == paar
    assert "2 bis 8 Sätze, 25 bis 80 Wörter" in form and "vorlage" not in form.casefold()


def test_szenen_form_nennt_den_text_nur_wo_bestellt_wird() -> None:
    assert bildfilm.szenen_form(False) == bildfilm.SZENEN_FORM and '{"text"' not in bildfilm.SZENEN_FORM
    assert bildfilm.szenen_form(True) == bildfilm.SZENEN_FORM_LISTE
    mit = bildfilm.szenen_form(True, bestellen=True)
    ohne_bestand = bildfilm.szenen_form(True, bestellen=True, bestand=False)
    assert '{"text"' in mit and '{"bestand"' in mit and "20 bis 400" in mit
    assert '{"text"' in ohne_bestand and "bestand" not in ohne_bestand


def test_regel_je_nach_lauf() -> None:
    assert bildfilm.REGEL_BESTELLEN not in bildfilm.regel()
    for wort in ("bestell", "motiv.text", "Credits"):
        assert wort not in bildfilm.regel() + bildfilm.SZENEN_FORM + bildfilm.SZENEN_FORM_LISTE
    mit, ohne_bestand = bildfilm.regel(bestellen=True), bildfilm.regel(bestellen=True, bestand=False)
    for regel in (mit, ohne_bestand):
        assert bildfilm.REGEL_BESTELLEN in regel and "wechseln sie sich" not in regel
        assert "Andere Bilder gibt es nicht" not in regel and "{" not in regel
    assert "regeln.bestand" in mit and "regeln.bestand" not in ohne_bestand
    assert "keinen Bestand" in ohne_bestand and "jedes motiv ein text" in ohne_bestand


def test_regel_zum_bestellen_nennt_was_ein_text_leisten_muss() -> None:
    for teil in ("englisch", "20 bis 400 Zeichen", "eine Zeile", "keine Schrift", "bezug_auf_szene",
                 "nur die Änderung", "nie denselben text, auch nicht mit verschiedenem bezug_auf_szene"):
        assert teil in bildfilm.REGEL_BESTELLEN, teil


def test_motiv_zeigen_in_allen_drei_formen() -> None:
    bestand = [{"name": "regal", "zeigt": "Ein Regal."}, {"name": "werkbank-nah", "zeigt": "Eine Werkbank."}]
    text = {"motiv": {"text": "a tidy workbench"}, "bewegung": "zoom", "einblendung": None}
    assert bildfilm.motiv_zeigen({"motiv": {"bestand": "regal"}}, bestand) == "regal: Ein Regal."
    assert bildfilm.motiv_zeigen({"motiv": {"bestand": "regal"}, "bezug_auf_szene": 2}, bestand) == "regal: Ein Regal."
    assert bildfilm.motiv_beschreiben({"motiv": {"bestand": "regal"}}, bestand) == "Ein Regal."
    assert bildfilm.motiv_beschreiben(text | {"bezug_auf_szene": 3}, ()) == (
        "a tidy workbench, wie Szene 3, nur geändert")
    assert bildfilm.motiv_zeigen(text, bestand) == "bestellt: a tidy workbench"
    assert bildfilm.motiv_zeigen(text | {"bezug_auf_szene": 3}, ()) == (
        "bestellt: a tidy workbench, wie Szene 3, nur geändert")


def test_regeln_des_pruefers_je_nach_lauf() -> None:
    assert "neue gibt es nicht" in bildfilm.pruef_regel()
    assert bildfilm.pruef_bilder_regel() == bildfilm.PRUEF_BILDER_REGEL
    assert "bestell" not in (bildfilm.pruef_regel() + bildfilm.PRUEF_BILDER_REGEL).casefold()
    mit, ohne_bestand = bildfilm.pruef_regel(bestellen=True), bildfilm.pruef_regel(bestellen=True, bestand=False)
    for regel in (mit, ohne_bestand):
        assert "neue gibt es nicht" not in regel and "{" not in regel
        for teil in ("bestellt:", "ersatzbild", "nur geändert", "bewegung", "bezug_auf_szene", "kostet Geld", "Beleg",
                     "dem Sprechtext widerspricht", "besser gefiele", "wortreihe", "soll_s"):
            assert teil in regel, teil
    assert "aus dem Bestand" in mit and "Bestand" not in ohne_bestand
    bilder = bildfilm.pruef_bilder_regel(bestellen=True)
    assert bilder.startswith(bildfilm.PRUEF_BILDER_REGEL)
    for teil in ("noch niemand angesehen", "nur sein Motivtext", "nichts behaupten, was die Quellen nicht tragen"):
        assert teil in bilder, teil


def test_beleg_je_nach_lauf() -> None:
    assert '"belege": [{"nr": 3}]' in bildfilm.SZENEN_FORM_LISTE and '"quelle"' not in bildfilm.SZENEN_FORM_LISTE
    assert '"quelle"' in bildfilm.SZENEN_FORM


def test_konzept_form_ohne_bildart() -> None:
    konzept = json.loads(bildfilm.KONZEPT_FORM)
    assert set(konzept) == {"thema", "hook", "kernaussage", "stufen", "abschluss"}
    assert set(konzept["stufen"][0]["szenen"][0]) == {"kurz", "notiz"}


def test_regel_nennt_was_die_pruefung_ablehnt() -> None:
    for teil in ("regeln.bestand", "Szene 1", "2 bis 4 Wörter", "1 bis 3 Punkte", "ab_satz", "Beleg", "nacheinander",
                 "2 bis 4 Minuten", "25 bis 80 Wörter", "naechstes", "nie ein Eigenschaftswort ohne sein Hauptwort",
                 *bildfilm.EINBLENDUNGEN, "bezug_auf_szene", "genau am Ort",
                 "zu einem Satz erscheinen", "zwei verschiedene Bilder", "1 bis 6", "dann",
                 "licht ist true, wenn ein heller Schein mitläuft, was nur neben punkt geht, sonst false.",
                 *bildfilm.BEWEGUNGEN, *bildfilm.PAAR_FORMEN,
                 *bildfilm.FOLGEN, *bildfilm.VON,
                 *map(str, (bildfilm.TITEL_MAX, bildfilm.UNTERZEILE_MAX, bildfilm.WORT_MAX, bildfilm.UEBERSCHRIFT_MAX,
                            bildfilm.PUNKT_MAX))):
        assert teil in bildfilm.regel(), teil
    for teil in ("zeigt", "einblendung", "Folien", "Bestand", "bildpaar", "bezug_auf_szene", *bildfilm.EINBLENDUNGEN,
                 "so viele Wörter", "soll_s", "nie ein Eigenschaftswort ohne sein Hauptwort"):
        assert teil in bildfilm.pruef_regel(), teil
    assert "bildpaar" in bildfilm.PRUEF_BILDER_REGEL
