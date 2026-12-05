"""Tests fuer beispiel.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q.

`fuellen` laeuft gegen beide Speicher; die Art `pg` braucht ABRECHNUNG_TEST_DSN (tests/pg.py).
"""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from spaces.abrechnung.beispiel import AGENT, ORG, beispiel, fuellen
from spaces.abrechnung.beleg import Beleg, belege, preis_stand
from spaces.abrechnung.geld import summe
from spaces.abrechnung.regeln import anzeige_stand
from spaces.abrechnung.speicher import Speicher, SpeicherImGedaechtnis
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.abrechnung.tests.test_speicher import speicher  # noqa: F401  (Fixture: beide Arten)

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


def _bild(s: Speicher) -> tuple[object, ...]:
    """Die Beispieldaten ohne Kennungen, in der Reihenfolge, in der der Speicher sie liefert."""
    return (
        [(f.gueltig_ab, f.positionen, f.angelegt_am) for f in s.fassungen(ORG)],
        [(p.name, p.zeilen) for p in s.pakete(ORG)],
        [(k.rechnungsname, k.anschrift, k.mail, k.version) for k in s.kunden(ORG)],
        [(a.nummer, a.stand, a.zeilen, a.gueltig_tage, a.angelegt_am, a.gesendet_am, a.gueltig_bis,
          a.entschieden_am, a.absage_grund, a.empfaenger_name, a.angelegt_von, a.von_mensch_bearbeitet,
          a.version) for a in s.angebote(ORG)],
        [(v.zeit, v.urheber, v.art, v.alt, v.neu) for v in s.verlauf(ORG, 500)],
    )


def test_fuellen_gibt_in_jedem_speicher_dieselben_daten(speicher):
    fuellen(speicher, T)
    assert _bild(speicher) == _bild(beispiel(T))
    assert len(speicher.angebote(ORG)) == 4


def test_fuellen_nimmt_jede_zeitzone_und_legt_in_utc_ab(speicher):
    fuellen(speicher, T.astimezone(ZoneInfo("Europe/Berlin")))
    assert _bild(speicher) == _bild(beispiel(T))
    assert all(a.angelegt_am.utcoffset().total_seconds() == 0 for a in speicher.angebote(ORG))


def test_fuellen_verlangt_eine_zeitzone():
    s = SpeicherImGedaechtnis()
    with pytest.raises(ValueError):
        fuellen(s, T.replace(tzinfo=None))
    assert s.verlauf(ORG, 500) == []
