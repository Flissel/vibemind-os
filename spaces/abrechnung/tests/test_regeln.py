"""Tests fuer regeln.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q."""
from __future__ import annotations

import dataclasses
from datetime import date

from spaces.abrechnung.regeln import abweichungen, anzeige_stand, gueltige_fassung, nummer
from spaces.abrechnung.tests.hilfen import A, F, z


def test_gueltige_fassung_nimmt_die_juengste_bis_zum_tag():
    alt = F(date(2026, 1, 1), beratung=12000)
    neu = F(date(2026, 7, 1), beratung=14000)
    assert gueltige_fassung([neu, alt], date(2026, 6, 30)) is alt
    assert gueltige_fassung([neu, alt], date(2026, 7, 1)) is neu
    assert gueltige_fassung([neu, alt], date(2025, 12, 31)) is None
    assert gueltige_fassung([], date(2026, 1, 1)) is None


def test_abweichungen_nur_bei_anderem_preis():
    zeilen = [z("beratung", 100, 12000), z("betrieb", 100, 10000, liste=15000)]
    assert [x.schluessel for x in abweichungen(zeilen)] == ["betrieb"]


def test_abgelaufen_wird_gerechnet():
    a = A("gesendet", z("beratung", 100, 12000), bis=date(2026, 12, 5))
    assert anzeige_stand(a, date(2026, 12, 5)) == "gesendet"
    assert anzeige_stand(a, date(2026, 12, 6)) == "abgelaufen"
    assert anzeige_stand(dataclasses.replace(a, stand="angenommen"), date(2027, 1, 1)) == "angenommen"


def test_nummer():
    assert nummer(2026, 1) == "AN-2026-0001"
    assert nummer(2027, 12345) == "AN-2027-12345"
