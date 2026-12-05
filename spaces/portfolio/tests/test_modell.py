"""Tests fuer modell.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

import dataclasses
import re

import pytest

from spaces.portfolio.modell import (
    Abteilung,
    Anteil,
    Arbeitspaket,
    Mitglied,
    Projekt,
    VerlaufsEintrag,
    aufwand_gueltig,
    monat_gueltig,
)


@pytest.mark.parametrize("w,ok", [("2026-12", True), ("2026-00", False), ("2026-13", False),
                                  ("26-12", False), ("2026-1", False), ("", False),
                                  ("２０２６-12", False), ("٢٠٢٧-01", False)])
def test_monat_gueltig(w, ok):
    assert monat_gueltig(w) is ok


@pytest.mark.parametrize("w,ok", [(1, True), (5000, True), (0, False), (-1, False), (5001, False),
                                  (2.5, False), ("3", False), (True, False)])
def test_aufwand_gueltig(w, ok):
    assert aufwand_gueltig(w) is ok


def test_kein_feld_fuer_geld_oder_bankdaten():
    namen = {f.name for k in (Abteilung, Mitglied, Projekt, Anteil, Arbeitspaket, VerlaufsEintrag)
             for f in dataclasses.fields(k)}
    assert not [n for n in namen if re.search("iban|konto|summe|kosten|tagessatz|prozent|fortschritt", n)]
