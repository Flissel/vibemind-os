"""Tests fuer geld.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q."""
from __future__ import annotations

import pytest

from spaces.abrechnung.geld import euro, menge_text, summe, zeilenbetrag
from spaces.abrechnung.modell import Zeile


def z(schluessel: str, menge: int, preis: int) -> Zeile:
    """Eine Zeile zum Listenpreis."""
    return Zeile(
        schluessel=schluessel,
        name=schluessel,
        einheit="stunde",
        text="",
        menge_hundertstel=menge,
        einzelpreis_cent=preis,
        listenpreis_cent=preis,
        grund="",
    )


@pytest.mark.parametrize("m,p,erwartet", [
    (100, 12000, 12000), (150, 12000, 18000), (25, 9999, 2500), (33, 9999, 3300),
    (1, 50, 1), (1, 49, 0), (300, 0, 0),
])
def test_zeilenbetrag(m, p, erwartet):
    assert zeilenbetrag(m, p) == erwartet


def test_summe_ueber_zeilen():
    assert summe([z("einrichtung", 100, 90000), z("betrieb", 300, 15000)]) == 135000


@pytest.mark.parametrize("c,text", [
    (0, "0,00 €"), (5, "0,05 €"), (100000, "1.000,00 €"),
    (123456789, "1.234.567,89 €"),
])
def test_euro(c, text):
    assert euro(c) == text


@pytest.mark.parametrize("m,text", [
    (100, "1"), (150, "1,5"), (25, "0,25"), (200, "2"), (1050, "10,5"),
])
def test_menge_text(m, text):
    assert menge_text(m) == text
