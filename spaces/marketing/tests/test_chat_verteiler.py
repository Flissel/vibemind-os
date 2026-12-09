"""Gemeinsamer Chat, Stufe 1: der Verteiler nimmt Bitten an und reicht Uebergaben weiter (ohne Datenbank)."""
from __future__ import annotations

import pytest

from spaces.marketing.chat import verteiler
from spaces.marketing.chat.bereiche import BEREICHE
from spaces.marketing.chat.verteiler import NACHRICHT_MAX, Abgelehnt

UUID_A = "0b6c3f1e-9a4d-4c2e-8f10-1a2b3c4d5e6f"
FELDER = {"mandant", "bereich", "bezug", "quelle", "nachricht", "eltern", "ziel", "fremdtext"}


class Anlegen:
    """Steht fuer bitte_anlegen der API: merkt sich jede Zeile, antwortet mit einer festen Antwort."""

    def __init__(self, antwort=None):
        self.antwort = antwort if antwort is not None else {"id": "b-1", "status": "offen", "weitergereicht": None}
        self.zeilen = []

    def __call__(self, zeile: dict) -> dict:
        self.zeilen.append(zeile)
        return self.antwort


# --- annehmen ---------------------------------------------------------------------------------------------------

def test_annehmen_legt_genau_die_acht_felder_an():
    anlegen = Anlegen()
    kennung = verteiler.annehmen(anlegen, "alpha", {"bereich": "plan", "monat": "2027-05", "titel": "Mai 2027"},
                                 "  Plane drei Posts\r\nim Mai  ")
    assert kennung == "bitte:b-1"
    assert len(anlegen.zeilen) == 1
    zeile = anlegen.zeilen[0]
    assert set(zeile) == FELDER
    assert zeile == {"mandant": "alpha", "bereich": "plan",
                     "bezug": {"bereich": "plan", "titel": "Mai 2027", "monat": "2027-05"},
                     "quelle": "leiste", "nachricht": "Plane drei Posts\nim Mai", "eltern": None, "ziel": "",
                     "fremdtext": False}


def test_ziel_marke_nur_auf_dem_bereich_marke():
    for bereich in ("marke", "plan", "allgemein", "newsletter", "reels", "podcast", "werkbank", "gibt-es-nicht"):
        anlegen = Anlegen()
        verteiler.annehmen(anlegen, "alpha", {"bereich": bereich}, "Hallo")
        erwartet = "marke" if bereich == "marke" else ""
        assert anlegen.zeilen[0]["ziel"] == erwartet, bereich


def test_unbekannter_bereich_wird_allgemein():
    anlegen = Anlegen()
    verteiler.annehmen(anlegen, "alpha", "kein objekt", "Hallo")
    assert anlegen.zeilen[0]["bereich"] == "allgemein"
    assert anlegen.zeilen[0]["bezug"] == {"bereich": "allgemein"}


def test_kennung_aus_weitergereicht():
    anlegen = Anlegen({"id": "b-2", "status": "wartet", "weitergereicht": "marke:m-9"})
    assert verteiler.annehmen(anlegen, "alpha", {"bereich": "marke"}, "Neue Farben") == "marke:m-9"


def test_kennung_sonst_aus_der_bitte():
    anlegen = Anlegen({"id": "b-3", "status": "offen", "weitergereicht": ""})
    assert verteiler.annehmen(anlegen, "alpha", {"bereich": "marke"}, "Neue Farben") == "bitte:b-3"
    anlegen = Anlegen({"id": "b-4", "status": "offen"})
    assert verteiler.annehmen(anlegen, "alpha", {"bereich": "reels"}, "Idee") == "bitte:b-4"


@pytest.mark.parametrize("nachricht, grund", [
    ("", "f_leer"),
    ("   \r\n\t ", "f_leer"),
    (None, "f_leer"),
    ("x" * (NACHRICHT_MAX + 1), "f_zu_lang"),
    ("/hilfe", "f_befehl"),
    ("  /neu bitte", "f_befehl"),
])
def test_annehmen_lehnt_nachricht_ab(nachricht, grund):
    anlegen = Anlegen()
    with pytest.raises(Abgelehnt) as fehler:
        verteiler.annehmen(anlegen, "alpha", {"bereich": "plan"}, nachricht)
    assert fehler.value.grund == grund
    assert anlegen.zeilen == []


def test_genau_2000_zeichen_gehen_noch():
    anlegen = Anlegen()
    verteiler.annehmen(anlegen, "alpha", {"bereich": "plan"}, "  " + "x" * NACHRICHT_MAX + "  ")
    assert len(anlegen.zeilen[0]["nachricht"]) == NACHRICHT_MAX


def test_annehmen_lehnt_bezug_ab():
    anlegen = Anlegen()
    with pytest.raises(Abgelehnt) as fehler:
        verteiler.annehmen(anlegen, "alpha", {"bereich": "plan", "monat": "2027-05", "inhalt": UUID_A}, "Hallo")
    assert fehler.value.grund == "f_bezug"
    assert anlegen.zeilen == []


def test_annehmen_lehnt_tief_verschachtelten_bezug_ab():
    innen: dict = {}
    for _ in range(100_000):
        innen = {"a": innen}
    anlegen = Anlegen()
    with pytest.raises(Abgelehnt) as fehler:
        verteiler.annehmen(anlegen, "alpha", {"bereich": "plan", "a": innen}, "Hallo")
    assert fehler.value.grund == "f_bezug"
    assert anlegen.zeilen == []


def test_abgelehnt_ist_value_error_mit_grund():
    fehler = Abgelehnt("f_leer")
    assert isinstance(fehler, ValueError)
    assert fehler.grund == "f_leer"


def test_annehmen_reicht_quelle_eltern_und_fremdtext_durch():
    anlegen = Anlegen()
    verteiler.annehmen(anlegen, "beta", {"bereich": "podcast"}, "Folge planen", quelle="sprache",
                       eltern="bitte:b-0", fremdtext=True)
    zeile = anlegen.zeilen[0]
    assert (zeile["mandant"], zeile["quelle"], zeile["eltern"], zeile["fremdtext"]) == \
        ("beta", "sprache", "bitte:b-0", True)


# --- uebergeben -------------------------------------------------------------------------------------------------

def _eltern(**anders) -> dict:
    return {"id": "b-7", "bereich": "allgemein", "quelle": "leiste", "fremdtext": False, "mandant": "alpha", **anders}


def test_uebergeben_legt_die_zielrunde_an():
    anlegen = Anlegen({"id": "b-8", "status": "offen", "weitergereicht": None})
    kennung = verteiler.uebergeben(anlegen, _eltern(), "plan", "  Trag den Newsletter im Mai ein ")
    assert kennung == "bitte:b-8"
    assert anlegen.zeilen == [{"mandant": "alpha", "bereich": "plan", "bezug": {"bereich": "plan"},
                               "quelle": "uebergabe", "nachricht": "Trag den Newsletter im Mai ein",
                               "eltern": "bitte:b-7", "ziel": "", "fremdtext": False}]


def test_uebergeben_vererbt_fremdtext():
    anlegen = Anlegen()
    verteiler.uebergeben(anlegen, _eltern(fremdtext=True), "plan", "Vorschlag anlegen")
    assert anlegen.zeilen[0]["fremdtext"] is True


MARKEN_PLAETZE = sorted(n for n, b in BEREICHE.items() if b.platz == "marke")


@pytest.mark.parametrize("ziel", MARKEN_PLAETZE)
@pytest.mark.parametrize("eltern", [_eltern(), _eltern(bereich="plan"), _eltern(bereich="newsletter", fremdtext=True)])
def test_uebergeben_nie_an_die_marke(eltern, ziel):
    """Der Marken-Arbeiter haelt eine Nachricht fuer die Worte des Betreibers (Rechtsangaben woertlich). Eine
    Uebergabe ist Text des Modells: sie darf dort nie ankommen (Stufe 1)."""
    anlegen = Anlegen()
    with pytest.raises(Abgelehnt) as fehler:
        verteiler.uebergeben(anlegen, eltern, ziel, "Farbe pruefen")
    assert fehler.value.grund == "f_ziel"
    assert anlegen.zeilen == []


def test_bitte_auf_der_markenseite_geht_weiter_an_die_marke():
    assert MARKEN_PLAETZE == ["marke"]
    for quelle in ("leiste", "sprache"):
        anlegen = Anlegen()
        verteiler.annehmen(anlegen, "alpha", {"bereich": "marke"}, "Neue Farben", quelle=quelle)
        assert anlegen.zeilen[0]["ziel"] == "marke" and anlegen.zeilen[0]["quelle"] == quelle
        assert anlegen.zeilen[0]["eltern"] is None


@pytest.mark.parametrize("eltern, ziel, grund", [
    (_eltern(bereich="plan"), "plan", "f_ziel"),           # eigener Bereich
    (_eltern(), "allgemein", "f_ziel"),
    (_eltern(), "gibt-es-nicht", "f_ziel"),
    (_eltern(quelle="uebergabe"), "plan", "f_weiter"),     # Uebergabe aus einer Uebergabe
])
def test_uebergeben_lehnt_ab(eltern, ziel, grund):
    anlegen = Anlegen()
    with pytest.raises(Abgelehnt) as fehler:
        verteiler.uebergeben(anlegen, eltern, ziel, "Bitte weiter")
    assert fehler.value.grund == grund
    assert anlegen.zeilen == []


@pytest.mark.parametrize("eltern", [_eltern(), _eltern(bereich="plan"), _eltern(bereich="merkzettel")])
def test_uebergabe_an_merkzettel_abgelehnt(eltern):
    """Der Merkzettel ist kein Ziel einer Uebergabe (uebergabe=False): Vorschlaege dorthin legt nur
    merkzettel_vorschlagen an."""
    assert BEREICHE["merkzettel"].uebergabe is False
    anlegen = Anlegen()
    with pytest.raises(Abgelehnt) as fehler:
        verteiler.uebergeben(anlegen, eltern, "merkzettel", "Merk dir kurze Betreffzeilen")
    assert fehler.value.grund == "f_ziel"
    assert anlegen.zeilen == []


def test_aus_dem_merkzettel_darf_uebergeben_werden():
    anlegen = Anlegen()
    assert verteiler.uebergeben(anlegen, _eltern(bereich="merkzettel"), "plan", "Post planen") == "bitte:b-1"
    assert anlegen.zeilen[0]["bereich"] == "plan"


def test_uebergeben_prueft_die_bitte_wie_annehmen():
    anlegen = Anlegen()
    with pytest.raises(Abgelehnt) as fehler:
        verteiler.uebergeben(anlegen, _eltern(), "plan", "   ")
    assert fehler.value.grund == "f_leer"
    assert anlegen.zeilen == []
