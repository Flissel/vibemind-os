"""Tests fuer modell.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

import dataclasses
import re
from datetime import datetime, timezone

import pytest

from spaces.portfolio.modell import (
    SICHTEN,
    Abteilung,
    Anteil,
    Arbeitspaket,
    Entscheidung,
    Kapazitaet,
    Mitglied,
    Projekt,
    Pruefauftrag,
    VerlaufsEintrag,
    Vorziehen,
    Ziel,
    aufwand_gueltig,
    monat_gueltig,
)
from spaces.portfolio.rechte import darf_fuehren


@pytest.mark.parametrize("w,ok", [("2026-12", True), ("2026-00", False), ("2026-13", False),
                                  ("26-12", False), ("2026-1", False), ("", False),
                                  ("２０２６-12", False), ("٢٠٢٧-01", False),
                                  # Nur die Jahre 2000 bis 2099: sonst ordnet der Textvergleich falsch
                                  # ("10000-01" < "9999-12") und eine Monatsliste endet nie.
                                  ("2000-01", True), ("2099-12", True), ("1999-12", False),
                                  ("2100-01", False), ("9999-12", False), ("0000-01", False)])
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


def test_eingangsklassen_unveraenderlich_und_ohne_geldfelder():
    # `Entscheidung.prozent` ist die Bewertung zum Zeitpunkt der Entscheidung, kein Fortschritt.
    klassen = (Ziel, Kapazitaet, Entscheidung, Vorziehen, Pruefauftrag)
    for k in klassen:
        assert k.__dataclass_params__.frozen
    namen = {f.name for k in klassen for f in dataclasses.fields(k)}
    assert not [n for n in namen if re.search("iban|konto|summe|kosten|tagessatz", n)]


def test_sichten_in_fester_reihenfolge():
    assert SICHTEN == ("nutzen", "dringlichkeit", "machbarkeit", "risiko", "passung")


def test_pruefauftrag_und_vorziehen_beginnen_offen():
    jetzt = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
    auftrag = Pruefauftrag(id="a1", projekt_id="p1", anlass="eingang", verlangt_von_id=None,
                           angaben_stand="0" * 64, angelegt_am=jetzt)
    assert (auftrag.stand, auftrag.grund, auftrag.beendet_am) == ("offen", "", None)
    vorziehen = Vorziehen(id="z1", projekt_id="p1", gesetzt_von_id="gesa", gesetzt_am=jetzt, grund="Messe")
    assert (vorziehen.entfernt_von_id, vorziehen.entfernt_am, vorziehen.entfernt_grund) == (None, None, None)


def test_projekt_ohne_projektleitung():
    projekt = Projekt(id="p1", name="Vorhaben", stand="vorhaben", art="intern", auftraggeber="Marketing",
                      projektleitung_id=None, eingereicht_von_id="milo",
                      eingereicht_am=datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc))
    assert projekt.projektleitung_id is None
    mitglieder = [Mitglied(id=f"m-{stufe}", name=stufe, abteilung_id="it", stufe=stufe)
                  for stufe in ("mitarbeit", "leitung", "geschaeftsfuehrung")]
    mitglieder.append(Mitglied(id="milo", name="Milo", abteilung_id="marketing", stufe="mitarbeit"))
    assert not [m.id for m in mitglieder if darf_fuehren(m, projekt)]
