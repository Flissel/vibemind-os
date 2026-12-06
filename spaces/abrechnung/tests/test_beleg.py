"""Tests fuer beleg.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q."""
from __future__ import annotations

import pytest

from spaces.abrechnung.beleg import Beleg, belege, preis_stand
from spaces.abrechnung.tests.hilfen import A, z


def test_belege_zaehlen_je_preis():
    b = belege([
        A("angenommen", z("beratung", 200, 12000)),
        A("abgelehnt", z("beratung", 400, 10000, liste=12000), grund="zu teuer"),
        A("gesendet", z("beratung", 100, 12000), z("beratung", 300, 12000)),
        A("entwurf", z("beratung", 100, 12000)),
        A("verworfen", z("beratung", 100, 12000)),
    ])
    assert b == [
        Beleg("beratung", 10000, 1, 0, 1, 0, ("zu teuer",)),
        Beleg("beratung", 12000, 2, 1, 0, 0, ()),
    ]


@pytest.mark.parametrize("b,erwartet", [
    ([], "annahme"),
    ([Beleg("x", 100, 1, 0, 0, 0, ())], "angeboten"),
    ([Beleg("x", 100, 2, 1, 0, 0, ())], "angenommen"),
    ([Beleg("x", 100, 2, 1, 0, 1, ())], "bezahlt"),
    ([Beleg("x", 80, 3, 3, 0, 0, ())], "annahme"),
])
def test_preis_stand_zaehlt_nur_den_listenpreis(b, erwartet):
    assert preis_stand(b, 100) == erwartet


def test_beleg_zaehlt_zurueckgezogen_als_angeboten():
    b = belege([
        A("zurueckgezogen", z("beratung", 100, 12000)),
        A("angenommen", z("beratung", 100, 9000, liste=12000, grund="Erstkunde")),
        A("zurueckgezogen", z("beratung", 100, 9000, liste=12000, grund="Erstkunde"), grund=""),
    ])
    assert b == [
        Beleg("beratung", 9000, 2, 1, 0, 0, ()),
        Beleg("beratung", 12000, 1, 0, 0, 0, ()),
    ]
    assert preis_stand(b, 12000) == "angeboten"
