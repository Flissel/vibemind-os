"""Bildfilm der Video-Regie: die Grenzen je Machart, der Bildplan einer Szene und die Zeitpunkte der Einblendungen."""
from __future__ import annotations

import json
import random
from types import SimpleNamespace

import pytest

from spaces.marketing.claw import video_texte
from spaces.video.regie.werkzeuge import bildfilm, lauf
from spaces.video.regie.werkzeuge.bildfilm import BILD, FOLIEN, Grenzen, grenzen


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


def szene_mit(einblendung: object = None, *, nr: object = 2, text: object = TEXT, **plan: object) -> dict:
    """Eine Szene, wie ``bildplan_fehler`` sie bekommt: ``plan`` legt sich ueber einen gueltigen Bildplan."""
    roh = {"motiv": {"bestand": "regal"}, "bewegung": "zoom", "einblendung": einblendung} | plan
    return {"nr": nr, "sprechtext": text, "bildplan": bildfilm.bildplan_lesen(roh)}


def fehler(einblendung: object = None, **angaben: object) -> list[str]:
    saetze = bildfilm.bildplan_fehler(szene_mit(einblendung, **angaben), BESTAND)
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


@pytest.mark.parametrize(("plan", "stufe"), [
    ({"bewegung": "bildpaar"}, "Stufe 3"), ({"bewegung": "clip"}, "Stufe 4"), ({"bezug_auf_szene": 1}, "Stufe 3"),
    ({"motiv": {"text": "a quiet workbench"}}, "Stufe 3"), ({"motiv": "a quiet workbench"}, "Stufe 3"),
    ({"motiv": {"bestand": "regal", "text": "a quiet workbench"}}, "Stufe 3")])
def test_was_spaeter_kommt_nennt_seine_stufe(plan: dict, stufe: str) -> None:
    (satz,) = fehler(**plan)
    assert stufe in satz


@pytest.mark.parametrize("plan", [{"bewegung": "schwenk"}, {"bewegung": None}, {"bewegung": ["zoom"]},
                                  {"motiv": None}, {"motiv": []}, {"motiv": {}}])
def test_motiv_und_bewegung_sind_pflicht(plan: dict) -> None:
    assert len(fehler(**plan)) == 1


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
          {"art": "tafel", "punkte": [[], {}]}]


@pytest.mark.parametrize("roh", UNSINN)
def test_kein_unsinn_wirft(roh: object) -> None:
    plan = bildfilm.bildplan_lesen(roh)
    assert (plan is None) == (not isinstance(roh, dict))
    plaene = [plan, roh] + [bildfilm.bildplan_lesen({feld: roh}) for feld in ("motiv", "bewegung", "einblendung",
                                                                             "bezug_auf_szene")]
    for eintrag in plaene:
        for nr, text in ((1, TEXT), (roh, roh)):
            szene = {"nr": nr, "sprechtext": text, "bildplan": eintrag}
            assert bildfilm.bildplan_fehler(szene, BESTAND)
            assert bildfilm.neben_fehler(szene, szene) == []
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


@pytest.mark.parametrize("form", [bildfilm.SZENEN_FORM, bildfilm.SZENEN_FORM_LISTE])
def test_szenen_form_zeigt_den_ganzen_bildplan(form: str) -> None:
    beispiel, *einblendungen = [json.loads(zeile) for zeile in form.replace("\n ", " ").splitlines()
                                if zeile.startswith("{")]
    (szene,) = beispiel["szenen"]
    assert set(szene) == {"nr", "sprechtext", "bildplan", "belege", "ohne_sachaussage", "aendert_text"}
    assert szene["bildplan"]["bewegung"] == "zoom" and szene["bildplan"]["einblendung"] is None
    assert [e["art"] for e in einblendungen] == list(bildfilm.EINBLENDUNGEN)
    for einblendung in einblendungen:       # jedes gezeigte Feld kommt beim Lesen auch an
        assert bildfilm.bildplan_lesen({"einblendung": einblendung})["einblendung"] == einblendung
    assert "2 bis 8 Sätze, 25 bis 80 Wörter" in form and "vorlage" not in form.casefold()


def test_beleg_je_nach_lauf() -> None:
    assert '"belege": [{"nr": 3}]' in bildfilm.SZENEN_FORM_LISTE and '"quelle"' not in bildfilm.SZENEN_FORM_LISTE
    assert '"quelle"' in bildfilm.SZENEN_FORM


def test_konzept_form_ohne_bildart() -> None:
    konzept = json.loads(bildfilm.KONZEPT_FORM)
    assert set(konzept) == {"thema", "hook", "kernaussage", "stufen", "abschluss"}
    assert set(konzept["stufen"][0]["szenen"][0]) == {"kurz", "notiz"}


def test_regel_nennt_was_die_pruefung_ablehnt() -> None:
    for teil in ("regeln.bestand", "Szene 1", "2 bis 4 Wörter", "1 bis 3 Punkte", "ab_satz", "Beleg", "nacheinander",
                 "2 bis 4 Minuten", "25 bis 80 Wörter", *bildfilm.EINBLENDUNGEN,
                 *map(str, (bildfilm.TITEL_MAX, bildfilm.UNTERZEILE_MAX, bildfilm.WORT_MAX, bildfilm.UEBERSCHRIFT_MAX,
                            bildfilm.PUNKT_MAX))):
        assert teil in bildfilm.REGEL, teil
    for teil in ("zeigt", "einblendung", "Folien", "Bestand", *bildfilm.EINBLENDUNGEN):
        assert teil in bildfilm.PRUEF_REGEL, teil
