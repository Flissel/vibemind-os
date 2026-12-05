"""Tests fuer fortschritt.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

import pytest

from spaces.portfolio.fortschritt import Fortschritt, fortschritt, projekt_fortschritt
from spaces.portfolio.modell import Anteil, Arbeitspaket


def p(anteil: str, pt: int, stand: str = "offen") -> Arbeitspaket:
    return Arbeitspaket(id=f"{anteil}-{pt}-{stand}", anteil_id=anteil, titel="Paket",
                        aufwand_pt=pt, stand=stand)


def a(kennung: str) -> Anteil:
    return Anteil(id=kennung, projekt_id="p1", abteilung_id=f"abt-{kennung}",
                  start_monat="2026-12", end_monat="2027-03")


def test_beispiel_aus_dem_entwurf_ergibt_46():
    pakete = ([p("it", 10, "erledigt")] * 4 + [p("it", 10)]
              + [p("mk", 6, "erledigt"), p("mk", 12), p("mk", 12)] + [p("ks", 10)] * 2)
    pf = projekt_fortschritt([a("it"), a("mk"), a("ks")], pakete)
    assert (pf.gesamt.erledigt_pt, pf.gesamt.gesamt_pt, pf.gesamt.prozent) == (46, 100, 46)
    assert [pf.je_anteil[k].prozent for k in ("it", "mk", "ks")] == [80, 20, 0]
    assert pf.ungeplant == ()


def test_abgerundet_wird_nie_auf():
    assert fortschritt([p("it", 2, "erledigt"), p("it", 1)]).prozent == 66


def test_in_arbeit_zaehlt_nicht():
    assert fortschritt([p("it", 5, "in_arbeit"), p("it", 5)]).prozent == 0


def test_ohne_pakete_nicht_geplant():
    assert fortschritt([]) == Fortschritt(0, 0, 0, False)


def test_alles_erledigt_ist_100():
    assert fortschritt([p("it", 3, "erledigt")]) == Fortschritt(3, 3, 100, True)


def test_ungeplanter_anteil_deckelt_auf_99():
    pf = projekt_fortschritt([a("it"), a("mk")], [p("it", 3, "erledigt")])
    assert pf.gesamt.prozent == 99
    assert pf.ungeplant == ("mk",)
    assert pf.je_anteil["mk"] == Fortschritt(0, 0, 0, False)


def test_paket_ohne_bekannten_anteil_ist_fehler():
    with pytest.raises(ValueError):
        projekt_fortschritt([a("it")], [p("mk", 1)])
