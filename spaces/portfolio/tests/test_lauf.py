"""Tests fuer lauf.py: Tagesgrenzen je Lauf und Organisation, gezaehlt vom Speicher.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from spaces.portfolio.beispiel import BeispielPruefer
from spaces.portfolio.lauf import GRENZE, LaufErschoepft
from spaces.portfolio.pruefung import PruefungGescheitert, bewerten
from spaces.portfolio.speicher import Ungueltig
from spaces.portfolio.tests.hilfen import ORG, T, alles, firma, speicher_fixture, vorhaben
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

ANDERE = "andere-firma"
speicher = speicher_fixture("gedaechtnis")  # Task 11b: speicher_fixture() (auch "pg")


class Spion:
    """Ein Pruefer mit eigener Kennung, der festhaelt, ob er gefragt wurde."""

    kennung = "spion"

    def __init__(self, antwort=None):
        self.antwort, self.gesehen = antwort, []

    def bewerten(self, unterlage):
        self.gesehen.append(unterlage)
        return self.antwort


def voll(s, org, lauf, jetzt=T):
    for _ in range(GRENZE[lauf]):
        s.lauf_buchen(org, lauf, jetzt)


def test_grenzen():
    assert GRENZE == {"pruefen": 30, "fuehren": 120}


def test_grenze_je_lauf_und_tag(speicher):
    s = speicher
    for i in range(30):
        assert s.lauf_stand(ORG, "pruefen", T) == i
        s.lauf_buchen(ORG, "pruefen", T)
    assert s.lauf_stand(ORG, "pruefen", T) == 30
    with pytest.raises(LaufErschoepft):
        s.lauf_buchen(ORG, "pruefen", T)
    assert s.lauf_stand(ORG, "pruefen", T) == 30  # der abgewiesene Aufruf zaehlt nicht
    # Spaeter am selben Tag in UTC, auch in einer anderen Zeitzone geschrieben: noch voll.
    with pytest.raises(LaufErschoepft):
        s.lauf_buchen(ORG, "pruefen", T.replace(hour=23, minute=59))
    mitternacht_berlin = datetime(2026, 12, 6, 0, 30, tzinfo=timezone(timedelta(hours=1)))  # 23:30 UTC
    with pytest.raises(LaufErschoepft):
        s.lauf_buchen(ORG, "pruefen", mitternacht_berlin)
    # `fuehren` zaehlt fuer sich.
    assert s.lauf_stand(ORG, "fuehren", T) == 0
    s.lauf_buchen(ORG, "fuehren", T)
    assert s.lauf_stand(ORG, "fuehren", T) == 1
    # Am naechsten Tag in UTC beginnt die Zaehlung neu.
    morgen = datetime(2026, 12, 6, 0, 0, tzinfo=timezone.utc)
    assert s.lauf_stand(ORG, "pruefen", morgen) == 0
    s.lauf_buchen(ORG, "pruefen", morgen)
    assert s.lauf_stand(ORG, "pruefen", morgen) == 1
    assert s.lauf_stand(ORG, "pruefen", T) == 30


def test_fuehren_hat_seine_eigene_grenze(speicher):
    s = speicher
    voll(s, ORG, "fuehren")
    with pytest.raises(LaufErschoepft):
        s.lauf_buchen(ORG, "fuehren", T)
    assert s.lauf_stand(ORG, "fuehren", T) == 120 and s.lauf_stand(ORG, "pruefen", T) == 0


def test_grenze_je_organisation(speicher):
    s = firma(speicher)
    voll(s, ORG, "pruefen")
    with pytest.raises(LaufErschoepft):
        s.lauf_buchen(ORG, "pruefen", T)
    assert s.lauf_stand(ANDERE, "pruefen", T) == 0
    s.lauf_buchen(ANDERE, "pruefen", T)
    assert s.lauf_stand(ANDERE, "pruefen", T) == 1 and s.lauf_stand(ORG, "pruefen", T) == 30


def test_lesen_und_buchen_legen_keine_organisation_an(speicher):
    s = speicher
    s.lauf_buchen(ANDERE, "pruefen", T)
    assert s.abteilungen(ANDERE) == [] and s.lauf_stand(ANDERE, "pruefen", T) == 1


def test_unbekannter_lauf(speicher):
    s = speicher
    with pytest.raises(Ungueltig):
        s.lauf_buchen(ORG, "plaudern", T)
    with pytest.raises(Ungueltig):
        s.lauf_stand(ORG, "plaudern", T)


def test_vorfuehrung_bucht_nicht(speicher):
    s = firma(speicher)
    for _ in range(40):
        s, pid = vorhaben(s)
        bewerten(s, BeispielPruefer(), ORG, pid, "eingang", None, T)
        assert s.pruefauftrag(ORG, pid).stand == "fertig"
    assert s.lauf_stand(ORG, "pruefen", T) == 0


def test_pruefer_bucht_einen_lauf(speicher):
    s, pid = vorhaben(firma(speicher))
    bewerten(s, Spion(alles(4, ("B1",))), ORG, pid, "eingang", None, T)
    assert s.lauf_stand(ORG, "pruefen", T) == 1 and s.lauf_stand(ORG, "fuehren", T) == 0


def test_erschoepft_scheitert_mit_budget(speicher):
    s, pid = vorhaben(firma(speicher))
    voll(s, ORG, "pruefen")
    spion = Spion(alles(4, ("B1",)))
    with pytest.raises(PruefungGescheitert) as f:
        bewerten(s, spion, ORG, pid, "eingang", None, T)
    assert f.value.grund == "budget" and spion.gesehen == []
    auftrag = s.pruefauftrag(ORG, pid)
    assert (auftrag.stand, auftrag.grund) == ("gescheitert", "budget") and s.bewertungen(ORG, pid) == []
    assert s.lauf_stand(ORG, "pruefen", T) == 30
    assert s.verlauf(ORG, pid)[0].art == "bewertung_gescheitert"


def test_erschoepft_in_einer_anderen_organisation_stoert_nicht(speicher):
    s, pid = vorhaben(firma(speicher))
    voll(s, ANDERE, "pruefen")
    spion = Spion(alles(4, ("B1",)))
    bewerten(s, spion, ORG, pid, "eingang", None, T)
    assert len(spion.gesehen) == 1 and s.lauf_stand(ORG, "pruefen", T) == 1
