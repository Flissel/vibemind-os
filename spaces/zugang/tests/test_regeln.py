"""Tests fuer regeln.py. Von der Repo-Wurzel: python -m pytest spaces/zugang/tests -q."""
from __future__ import annotations

import pytest

from spaces.zugang.regeln import (
    Regel,
    Sperre,
    Zugang,
    bereich_gueltig,
    wirksam,
    wirksam_mitglied_schluessel,
    wirksam_ueber,
)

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


# Regelkette ueber die uebergeordnete Organisation: Marke, dann die uebergeordnete, dann deren
# Mitglied und/oder Schluessel.

MARKE = Regel("organization", bereiche=frozenset({"ideas", "sales"}))
UEBER = Regel("organization", bereiche=frozenset({"ideas", "sales", "marketing"}))


def test_ueber_ohne_eigene_regeln_bekommt_die_bereiche_der_marke():
    z = wirksam_ueber(MARKE, UEBER, ())
    assert z.bereiche == ("ideas", "sales")
    assert z.gesperrt is None


def test_mitglied_der_ueber_schraenkt_eingebaute_ein():
    z = wirksam_ueber(MARKE, UEBER, (Regel("member", bereiche=frozenset({"ideas"})),))
    assert z.bereiche == ("ideas",)


def test_custom_space_der_marke_bleibt():
    z = wirksam_ueber(
        Regel("organization", bereiche=frozenset({"ideas", "belege"})),
        Regel("organization", bereiche=frozenset({"ideas"})),
        (Regel("member", bereiche=frozenset({"ideas"})),),
    )
    assert z.bereiche == ("belege", "ideas")


def test_sperre_der_marke_gewinnt():
    z = wirksam_ueber(
        Regel("organization", gesperrt=True, bereiche=MARKE.bereiche, meldung="marke aus"),
        Regel("organization", gesperrt=True, bereiche=UEBER.bereiche, meldung="ueber aus"),
        (Regel("member", gesperrt=True, meldung="mitglied aus"),),
    )
    assert z.gesperrt == Sperre("organization", "marke aus")
    assert z.gesperrt.ebene == "organization"
    assert z.bereiche == ()


def test_sperre_des_mitglieds_der_ueber_sperrt():
    z = wirksam_ueber(MARKE, UEBER, (Regel("member", gesperrt=True, meldung="aus"),))
    assert z.gesperrt == Sperre("member", "aus")
    assert z.gesperrt.ebene == "member"
    assert z.bereiche == ()


def test_sperre_der_ueber_sperrt():
    z = wirksam_ueber(MARKE, Regel("organization", gesperrt=True, meldung="ueber aus"), ())
    assert z.gesperrt == Sperre("organization", "ueber aus")
    assert z.bereiche == ()


def test_ueber_mit_mitglied_und_schluessel():
    z = wirksam_ueber(
        Regel("organization", bereiche=frozenset({"ideas", "sales", "belege"})),
        UEBER,
        (
            Regel("member", bereiche=frozenset({"ideas", "sales"})),
            Regel("key", bereiche=frozenset({"sales", "marketing"})),
        ),
    )
    assert z.bereiche == ("belege", "sales")


def test_ungesetzte_bereiche_von_marke_und_ueber_sind_leer():
    assert wirksam_ueber(Regel("organization"), UEBER, ()).bereiche == ()
    # Ohne eingebaute Bereiche der uebergeordneten ist alles der Marke eigen und bleibt.
    z = wirksam_ueber(MARKE, Regel("organization"), (Regel("member", bereiche=frozenset()),))
    assert z.bereiche == ("ideas", "sales")


def test_falsche_kette():
    with pytest.raises(ValueError):
        wirksam_ueber(MARKE, UEBER, (Regel("key"), Regel("member")))


@pytest.mark.parametrize("marke,ueber,rest", [
    (Regel("member"), UEBER, ()),
    (MARKE, Regel("key"), ()),
    (MARKE, UEBER, (Regel("organization"),)),
    (MARKE, UEBER, (Regel("member"), Regel("member"))),
])
def test_falsche_ebenen_sind_fehler(marke, ueber, rest):
    with pytest.raises(ValueError):
        wirksam_ueber(marke, ueber, rest)


# Ein Schluessel der uebergeordneten, dessen Konto direkt Mitglied der Marke ist: Es gilt die direkte
# Kette des Kontos in der Marke, dazu schraenkt die Schluessel-Regel der uebergeordneten die
# eingebauten Bereiche ein.

DIREKT = (Regel("organization", bereiche=frozenset({"ideas", "sales"})), Regel("member"))


def test_mitglied_schluessel_ohne_eigene_regel_hat_die_direkten_bereiche():
    z = wirksam_mitglied_schluessel(DIREKT, UEBER, Regel("key"))
    assert z == Zugang(None, ("ideas", "sales"))


def test_mitglied_schluessel_regel_schraenkt_ein():
    z = wirksam_mitglied_schluessel(
        (DIREKT[0], Regel("member", bereiche=frozenset({"ideas", "sales"}))),
        UEBER, Regel("key", bereiche=frozenset({"ideas"})))
    assert z == Zugang(None, ("ideas",))


def test_mitglied_schluessel_custom_space_der_marke_bleibt():
    z = wirksam_mitglied_schluessel(
        (Regel("organization", bereiche=frozenset({"ideas", "sales", "belege"})), Regel("member")),
        UEBER, Regel("key", bereiche=frozenset({"ideas"})))
    assert z == Zugang(None, ("belege", "ideas"))


def test_mitglied_schluessel_gesperrter_schluessel_sperrt():
    z = wirksam_mitglied_schluessel(DIREKT, UEBER, Regel("key", gesperrt=True, meldung="schluessel aus"))
    assert z == Zugang(Sperre("key", "schluessel aus"), ())


def test_mitglied_schluessel_sperre_in_der_marke_gewinnt():
    z = wirksam_mitglied_schluessel(
        (DIREKT[0], Regel("member", gesperrt=True, meldung="mitglied aus")),
        UEBER, Regel("key", gesperrt=True, meldung="schluessel aus"))
    assert z == Zugang(Sperre("member", "mitglied aus"), ())
    z = wirksam_mitglied_schluessel(
        (Regel("organization", gesperrt=True, meldung="marke aus"), Regel("member")),
        UEBER, Regel("key", gesperrt=True, meldung="schluessel aus"))
    assert z == Zugang(Sperre("organization", "marke aus"), ())


def test_mitglied_schluessel_ohne_eingebaute_bereiche_bleibt_alles_der_marke():
    z = wirksam_mitglied_schluessel(DIREKT, Regel("organization"), Regel("key", bereiche=frozenset()))
    assert z == Zugang(None, ("ideas", "sales"))


@pytest.mark.parametrize("direkt,ueber,schluessel", [
    ((Regel("organization"),), UEBER, Regel("key")),
    ((Regel("organization"), Regel("key")), UEBER, Regel("key")),
    (DIREKT, Regel("member"), Regel("key")),
    (DIREKT, UEBER, Regel("member")),
])
def test_mitglied_schluessel_falsche_ebenen_sind_fehler(direkt, ueber, schluessel):
    with pytest.raises(ValueError):
        wirksam_mitglied_schluessel(direkt, ueber, schluessel)
