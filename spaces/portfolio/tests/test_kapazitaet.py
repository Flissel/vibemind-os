"""Tests fuer kapazitaet.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from spaces.portfolio.eingang import AufwandsAngabe
from spaces.portfolio.kapazitaet import Last, auslastung, monat_plus, monat_von, monate, projekt_last, verteilen
from spaces.portfolio.modell import Anteil, Arbeitspaket, Kapazitaet

JETZT = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def test_monate():
    assert monate("2026-11", "2027-02") == ("2026-11", "2026-12", "2027-01", "2027-02")
    assert monate("2027-03", "2027-02") == ()
    assert monat_plus("2026-12", 1) == "2027-01" and monat_plus("2026-12", 11) == "2027-11"
    assert monat_von(date(2027, 6, 30)) == "2027-06"


def test_monate_hat_eine_harte_grenze():
    # Hoechstens 1200 Monate, so viele wie die Jahre 2000 bis 2099 haben; mehr ist ein Programmfehler.
    alle = monate("2000-01", "2099-12")
    assert len(alle) == 1200 and (alle[0], alle[-1]) == ("2000-01", "2099-12")
    with pytest.raises(ValueError):
        monate("2000-01", "2100-01")
    with pytest.raises(ValueError):
        monate("2026-12", "2199-12")


def test_verteilen_rest_auf_die_fruehesten_monate():
    assert verteilen(10, ("a", "b", "c")) == (("a", 4), ("b", 3), ("c", 3))
    assert verteilen(0, ("a",)) == () and verteilen(5, ()) == ()


A = AufwandsAngabe("it", 40, "2027-01", "2027-04")


def tage(lasten):
    return [(l.monat, l.tage) for l in lasten]


def test_schaetzung_verteilt_sich_auf_ihren_zeitraum():
    assert tage(projekt_last("p", [A], [], [], "2026-12")) == [
        ("2027-01", 10), ("2027-02", 10), ("2027-03", 10), ("2027-04", 10)]


def test_mitten_im_zeitraum_zaehlt_der_ganze_aufwand_auf_den_rest():
    assert tage(projekt_last("p", [A], [], [], "2027-03")) == [("2027-03", 20), ("2027-04", 20)]


def test_nach_dem_ende_steht_alles_im_laufenden_monat():
    assert tage(projekt_last("p", [A], [], [], "2027-06")) == [("2027-06", 40)]


def test_geplanter_anteil_schlaegt_die_schaetzung():
    anteil = Anteil("a1", "p", "it", "2027-01", "2027-02")
    pakete = [Arbeitspaket("k1", "a1", "Eins", 10, stand="erledigt"), Arbeitspaket("k2", "a1", "Zwei", 6),
              Arbeitspaket("k3", "a1", "Drei", 4, stand="in_arbeit")]
    assert tage(projekt_last("p", [A], [anteil], pakete, "2026-12")) == [("2027-01", 5), ("2027-02", 5)]


def test_anteil_ohne_pakete_laesst_die_schaetzung_gelten():
    lasten = projekt_last("p", [A], [Anteil("a1", "p", "it", "2027-01", "2027-02")], [], "2026-12")
    assert sum(l.tage for l in lasten) == 40


def test_last_traegt_projekt_und_abteilung():
    assert projekt_last("p", [A], [], [], "2027-06") == (Last("p", "it", "2027-06", 40),)


def test_reihenfolge_erst_schaetzungen_dann_nur_geplante_abteilungen():
    schaetzung = AufwandsAngabe("vertrieb", 2, "2027-01", "2027-02")
    anteil = Anteil("a1", "p", "it", "2027-02", "2027-02")
    lasten = projekt_last("p", [schaetzung], [anteil], [Arbeitspaket("k1", "a1", "Eins", 3)], "2027-01")
    assert [(l.abteilung_id, l.monat, l.tage) for l in lasten] == [
        ("vertrieb", "2027-01", 1), ("vertrieb", "2027-02", 1), ("it", "2027-02", 3)]


def test_monate_ohne_tage_erscheinen_nicht():
    wenig = AufwandsAngabe("it", 2, "2027-01", "2027-04")
    assert tage(projekt_last("p", [wenig], [], [], "2026-12")) == [("2027-01", 1), ("2027-02", 1)]


def test_ohne_anteil_mit_paketen_und_ohne_schaetzung_keine_last():
    anteil = Anteil("a1", "p", "it", "2027-01", "2027-02")
    assert projekt_last("p", [], [anteil], [], "2026-12") == ()


def test_alles_erledigt_ergibt_keine_last():
    anteil = Anteil("a1", "p", "it", "2027-01", "2027-02")
    erledigt = [Arbeitspaket("k1", "a1", "Eins", 10, stand="erledigt")]
    assert projekt_last("p", [A], [anteil], erledigt, "2026-12") == ()


def test_auslastung():
    kap = [Kapazitaet("it", "2027-01", 20, "m", JETZT)]
    z = auslastung([Last("p", "it", "2027-01", 25), Last("q", "it", "2027-02", 5)], kap, ["it"],
                   ["2027-01", "2027-02", "2027-03"])
    assert [(c.kapazitaet, c.last, c.ueberbucht, c.ungepflegt) for c in z] == [
        (20, 25, True, False), (None, 5, False, True), (None, 0, False, False)]


def test_auslastung_summiert_projekte_und_ordnet_abteilung_fuer_abteilung():
    lasten = [Last("p", "it", "2027-01", 5), Last("q", "it", "2027-01", 7), Last("p", "hr", "2027-01", 1),
              Last("p", "fremd", "2027-01", 9), Last("p", "it", "2030-01", 9)]
    kap = [Kapazitaet("it", "2027-01", 12, "m", JETZT)]
    z = auslastung(lasten, kap, ["hr", "it"], ["2027-01", "2027-02"])
    assert [(c.abteilung_id, c.monat, c.last, c.ueberbucht) for c in z] == [
        ("hr", "2027-01", 1, False), ("hr", "2027-02", 0, False),
        ("it", "2027-01", 12, False), ("it", "2027-02", 0, False)]
