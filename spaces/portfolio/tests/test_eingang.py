"""Tests fuer eingang.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

import dataclasses
import re
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

from spaces.portfolio.eingang import (
    FEHLT_SATZ,
    Angaben,
    AufwandsAngabe,
    Beleg,
    Einreichung,
    angaben_pruefen,
    angaben_stand,
    beleg_pruefen,
    fehlende_angaben,
)

JETZT = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
VOLL = Angaben(name="Rücksendung im Kundenportal", art="intern", auftraggeber="Kundenservice",
               ziel="Kunden melden Rücksendungen selbst im Portal an.",
               nutzen="Weniger Anrufe im Kundenservice.", profiteure="Kundenservice und Kunden",
               abbruchkriterien="Nach drei Monaten nutzen weniger als 10 % das Formular.",
               wunschtermin=date(2027, 6, 30),
               aufwaende=(AufwandsAngabe("abt-it", 40, "2027-01", "2027-04"),))
LEER = Angaben(name="Idee", art="intern", auftraggeber="", ziel="", nutzen="", profiteure="",
               abbruchkriterien="", wunschtermin=None, aufwaende=())


def beleg(kurz="B1", zu="nutzen", **mehr):
    return Beleg(id=kurz.lower(), projekt_id="p1", kurz=kurz, zu=zu, beschreibung="Anrufstatistik 2026",
                 verweis="Ablage Kundenservice, Ordner Statistik", angelegt_am=JETZT, **mehr)


def aufwand(abteilung_id="abt-it", aufwand_pt=40, start="2027-01", ende="2027-04"):
    return AufwandsAngabe(abteilung_id, aufwand_pt, start, ende)


# --- Mindestangaben ---------------------------------------------------------------------------
def test_vollstaendig_fehlt_nichts():
    assert fehlende_angaben(VOLL, [beleg()]) == ()


def test_leerer_entwurf_nennt_alles_in_fester_reihenfolge():
    assert fehlende_angaben(LEER, []) == ("ziel", "auftraggeber", "nutzen", "nutzen_beleg", "aufwand",
                                          "wunschtermin", "abbruchkriterien", "profiteure")
    assert tuple(FEHLT_SATZ) == fehlende_angaben(LEER, [])


def test_saetze_stehen_fest():
    assert FEHLT_SATZ == {
        "ziel": "Ziel in einem Satz",
        "auftraggeber": "Auftraggeber",
        "nutzen": "erwarteter Nutzen",
        "nutzen_beleg": "mindestens ein Beleg für den Nutzen",
        "aufwand": "geschätzter Aufwand je beteiligter Abteilung mit Start- und Endmonat",
        "wunschtermin": "Wunschtermin",
        "abbruchkriterien": "Abbruchkriterien",
        "profiteure": "wer davon profitiert",
    }


def test_nur_leerzeichen_gilt_als_leer():
    assert "ziel" in fehlende_angaben(replace(VOLL, ziel="   "), [beleg()])


def test_beleg_fuer_andere_sicht_oder_zurueckgezogen_zaehlt_nicht():
    assert fehlende_angaben(VOLL, [beleg(zu="risiko")]) == ("nutzen_beleg",)
    assert fehlende_angaben(VOLL, [beleg(zurueckgezogen_am=JETZT)]) == ("nutzen_beleg",)


# --- Stand der Angaben ------------------------------------------------------------------------
def test_stand_aendert_sich_mit_angaben_und_belegen_aber_nicht_mit_dem_haken():
    a = angaben_stand(VOLL, [beleg()])
    assert len(a) == 64 and a == angaben_stand(VOLL, [beleg()])
    assert a != angaben_stand(replace(VOLL, nutzen="Weniger Anrufe im Kundenservice!"), [beleg()])
    assert a != angaben_stand(VOLL, [beleg(), beleg("B2")])
    assert a == angaben_stand(VOLL, [beleg(gesehen_von_id="m1", gesehen_am=JETZT)])
    assert a == angaben_stand(VOLL, [beleg(), beleg("B2", zurueckgezogen_am=JETZT)])
    assert angaben_stand(VOLL, [beleg("B2"), beleg()]) == angaben_stand(VOLL, [beleg(), beleg("B2")])


def test_stand_ist_hex_und_haengt_an_wunschtermin_und_aufwand():
    a = angaben_stand(VOLL, [])
    assert re.fullmatch("[0-9a-f]{64}", a)
    assert a != angaben_stand(replace(VOLL, wunschtermin=None), [])
    assert a != angaben_stand(replace(VOLL, aufwaende=(aufwand(aufwand_pt=41),)), [])


# --- Pruefung der Angaben ---------------------------------------------------------------------
def test_volle_und_leere_angaben_sind_gueltig():
    assert angaben_pruefen(VOLL) is None
    assert angaben_pruefen(LEER) is None


def test_grenzwerte_gehen_noch():
    grenze = replace(VOLL, name="n" * 120, ziel="z" * 200, auftraggeber="a" * 200, nutzen="n" * 2000,
                     profiteure="p" * 2000, abbruchkriterien="a" * 2000, folge_bei_verzug="f" * 2000,
                     risiken="r" * 2000, aufwaende=tuple(aufwand(f"abt-{i}") for i in range(20)))
    assert angaben_pruefen(grenze) is None
    assert angaben_pruefen(replace(VOLL, aufwaende=(aufwand(aufwand_pt=1), aufwand("abt-mk", 5000)))) is None
    assert angaben_pruefen(replace(VOLL, aufwaende=(aufwand(start="2027-03", ende="2027-03"),))) is None


@pytest.mark.parametrize("aenderung", [
    {"name": ""},
    {"name": "   "},
    {"name": "n" * 121},
    {"ziel": "Erste Zeile\nzweite Zeile"},
    {"ziel": "Erste Zeile\rzweite Zeile"},
    {"ziel": "z" * 201},
    {"auftraggeber": "a" * 201},
    {"nutzen": "n" * 2001},
    {"profiteure": "p" * 2001},
    {"abbruchkriterien": "a" * 2001},
    {"folge_bei_verzug": "f" * 2001},
    {"risiken": "r" * 2001},
    {"aufwaende": tuple(aufwand(f"abt-{i}") for i in range(21))},
    {"aufwaende": (aufwand(), aufwand(aufwand_pt=10))},
    {"aufwaende": (aufwand(aufwand_pt=0),)},
    {"aufwaende": (aufwand(aufwand_pt=5001),)},
    {"aufwaende": (aufwand(aufwand_pt=True),)},
    {"aufwaende": (aufwand(start="2027-13"),)},
    {"aufwaende": (aufwand(start="2027-04", ende="2027-01"),)},
    {"aufwaende": (aufwand(abteilung_id=""),)},
    {"wunschtermin": "2027-06-30"},
    {"wunschtermin": datetime(2027, 6, 30, 12, 0)},
    {"art": "fremd"},
    {"nutzen": 42},
    {"ziel_id": 7},
], ids=lambda a: next(iter(a)))
def test_ungueltige_angaben_nennen_einen_grund(aenderung):
    grund = angaben_pruefen(replace(VOLL, **aenderung))
    assert isinstance(grund, str) and grund


# --- Pruefung eines Belegs --------------------------------------------------------------------
def test_gueltiger_beleg():
    assert beleg_pruefen("nutzen", "Anrufstatistik 2026", "Ablage Kundenservice") is None
    assert beleg_pruefen("passung", "b" * 300, "v" * 300) is None


@pytest.mark.parametrize("zu,beschreibung,verweis", [
    ("preis", "Anrufstatistik 2026", "Ablage Kundenservice"),
    ("nutzen", "", "Ablage Kundenservice"),
    ("nutzen", "   ", "Ablage Kundenservice"),
    ("nutzen", "Anrufstatistik 2026", ""),
    ("nutzen", "b" * 301, "Ablage Kundenservice"),
    ("nutzen", "Anrufstatistik 2026", "v" * 301),
    ("nutzen", None, "Ablage Kundenservice"),
])
def test_ungueltiger_beleg_nennt_einen_grund(zu, beschreibung, verweis):
    grund = beleg_pruefen(zu, beschreibung, verweis)
    assert isinstance(grund, str) and grund


# --- Form der Datenklassen --------------------------------------------------------------------
def test_datenklassen_sind_unveraenderlich_und_ohne_geldfelder():
    klassen = (AufwandsAngabe, Angaben, Einreichung, Beleg)
    for k in klassen:
        assert k.__dataclass_params__.frozen
    namen = {f.name for k in klassen for f in dataclasses.fields(k)}
    assert not [n for n in namen if re.search("iban|konto|summe|kosten|tagessatz", n)]
