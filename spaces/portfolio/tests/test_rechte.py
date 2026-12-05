"""Tests fuer rechte.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

from datetime import datetime

from spaces.portfolio.modell import Anteil, Mitglied, Projekt
from spaces.portfolio.rechte import darf_fuehren, darf_planen, darf_stand_setzen

it_m = Mitglied(id="it-m", name="Mitarbeit IT", abteilung_id="it", stufe="mitarbeit")
it_l = Mitglied(id="it-l", name="Leitung IT", abteilung_id="it", stufe="leitung")
mk_l = Mitglied(id="mk-l", name="Leitung Marketing", abteilung_id="mk", stufe="leitung")
gf = Mitglied(id="gf", name="Geschaeftsfuehrung", abteilung_id="it", stufe="geschaeftsfuehrung")

it = Anteil(id="a-it", projekt_id="p1", abteilung_id="it", start_monat="2026-12", end_monat="2027-03")

projekt = Projekt(id="p1", name="Projekt", stand="laeuft", art="intern", auftraggeber="intern",
                  projektleitung_id=mk_l.id, eingereicht_von_id=it_m.id,
                  eingereicht_am=datetime(2026, 12, 1, 9, 0))


def test_stand_setzen_nur_eigene_abteilung():
    assert darf_stand_setzen(it_m, it) and darf_stand_setzen(it_l, it) and not darf_stand_setzen(mk_l, it)


def test_planen_nur_leitung_der_abteilung():
    assert darf_planen(it_l, it) and not darf_planen(it_m, it) and not darf_planen(mk_l, it) and not darf_planen(gf, it)


def test_fuehren_nur_projektleitung():
    assert darf_fuehren(mk_l, projekt) and not darf_fuehren(it_l, projekt) and not darf_fuehren(gf, projekt)
