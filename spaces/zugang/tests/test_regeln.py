"""Tests fuer regeln.py. Von der Repo-Wurzel: python -m pytest spaces/zugang/tests -q."""
from __future__ import annotations

import pytest

from spaces.zugang.regeln import Regel, Sperre, bereich_gueltig, wirksam

ORG = Regel("organization", bereiche=frozenset({"ideas", "sales", "marketing"}))


def test_mitglied_ohne_regel_erbt():
    assert wirksam([ORG, Regel("member")]).bereiche == ("ideas", "marketing", "sales")


def test_untere_ebene_schraenkt_nur_ein():
    z = wirksam([ORG, Regel("member", bereiche=frozenset({"sales", "orders"}))])
    assert z.bereiche == ("sales",)
    assert z.gesperrt is None


def test_org_ohne_bereiche_gibt_nichts():
    z = wirksam([Regel("organization"), Regel("member", bereiche=frozenset({"sales"}))])
    assert z.bereiche == ()


def test_mitglied_mit_leerer_menge_hat_nichts():
    assert wirksam([ORG, Regel("member", bereiche=frozenset())]).bereiche == ()


def test_sperre_oben_gewinnt():
    z = wirksam([
        Regel("organization", gesperrt=True, bereiche=ORG.bereiche, meldung="x"),
        Regel("member", gesperrt=False),
    ])
    assert z.gesperrt == Sperre("organization", "x")
    assert z.bereiche == ()


def test_sperre_unten_nennt_ihre_ebene():
    z = wirksam([ORG, Regel("member"), Regel("key", gesperrt=True, meldung="aus")])
    assert z.gesperrt == Sperre("key", "aus")
    assert z.bereiche == ()


def test_kette_mitglieds_schluessel():
    z = wirksam([
        ORG,
        Regel("member", bereiche=frozenset({"ideas", "sales"})),
        Regel("key", bereiche=frozenset({"sales", "marketing"})),
    ])
    assert z.bereiche == ("sales",)


def test_schluessel_der_organisation():
    assert wirksam([ORG, Regel("key", bereiche=frozenset({"marketing"}))]).bereiche == ("marketing",)


def test_nur_organisation():
    assert wirksam([ORG]).bereiche == ("ideas", "marketing", "sales")


@pytest.mark.parametrize("kette", [
    [],
    [Regel("member")],
    [ORG, Regel("organization")],
    [ORG, Regel("key"), Regel("member")],
    [ORG, Regel("member"), Regel("member")],
])
def test_falsche_kette_ist_fehler(kette):
    with pytest.raises(ValueError):
        wirksam(kette)


@pytest.mark.parametrize("k,ok", [
    ("sales", True), ("the_brain-2", True), ("a", True), ("a" * 64, True),
    ("Sales", False), ("", False), ("a" * 65, False), ("1a", False), ("sa les", False),
    ("sales\n", False), (None, False), (5, False),
])
def test_bereich_gueltig(k, ok):
    assert bereich_gueltig(k) is ok
