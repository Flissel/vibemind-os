"""Tests fuer beispiel.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q."""
from __future__ import annotations

from datetime import datetime, timezone

from spaces.abrechnung.beispiel import AGENT, ORG, beispiel
from spaces.abrechnung.beleg import Beleg, belege, preis_stand
from spaces.abrechnung.geld import summe
from spaces.abrechnung.regeln import anzeige_stand

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def test_nummern_in_der_reihenfolge_der_tabelle():
    nummern = sorted(a.nummer for a in beispiel(T).angebote(ORG) if a.nummer)
    assert nummern == ["AN-2026-0001", "AN-2026-0002", "AN-2026-0003"]


def test_vier_angebote_mit_den_staenden_aus_der_tabelle():
    s = beispiel(T)
    heute = T.date()
    staende = sorted(anzeige_stand(a, heute) for a in s.angebote(ORG))
    assert staende == ["abgelaufen", "abgelehnt", "angenommen", "entwurf"]


def test_einstieg_kostet_1350():
    a = next(a for a in beispiel(T).angebote(ORG) if len(a.zeilen) == 2)
    assert summe(a.zeilen) == 135000


def test_belege_der_beratung():
    s = beispiel(T)
    b = [x for x in belege(s.angebote(ORG)) if x.schluessel == "beratung"]
    assert b == [
        Beleg("beratung", 10000, 1, 0, 1, 0, ("zu teuer",)),
        Beleg("beratung", 12000, 1, 1, 0, 0, ()),
    ]
    assert preis_stand(b, 12000) == "angenommen"


def test_entwurf_stammt_vom_agenten():
    s = beispiel(T)
    e = next(a for a in s.angebote(ORG) if a.stand == "entwurf")
    assert next(v for v in s.verlauf(ORG, 500) if v.bezug == e.id).urheber == AGENT
    assert e.angelegt_von == AGENT
    assert e.von_mensch_bearbeitet is False
    assert all(a.von_mensch_bearbeitet for a in s.angebote(ORG) if a.id != e.id)
