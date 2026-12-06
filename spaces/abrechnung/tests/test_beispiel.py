"""Tests fuer beispiel.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q.

`fuellen` laeuft gegen beide Speicher; die Art `pg` braucht ABRECHNUNG_TEST_DSN (tests/pg.py). Dort
prueft die Datenbank auch selbst, dass die verworfene Fassung nach ihrer Uhr noch nicht galt.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from spaces.abrechnung.beispiel import AGENT, MENSCH, ORG, beispiel, fuellen
from spaces.abrechnung.beleg import Beleg, belege, preis_stand
from spaces.abrechnung.geld import summe
from spaces.abrechnung.regeln import anzeige_stand, geschaeftstag, gueltige_fassung
from spaces.abrechnung.speicher import Speicher, SpeicherImGedaechtnis
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.abrechnung.tests.test_speicher import speicher  # noqa: F401  (Fixture: beide Arten)

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def test_nummern_in_der_reihenfolge_der_tabelle():
    nummern = sorted(a.nummer for a in beispiel(T).angebote(ORG) if a.nummer)
    assert nummern == ["AN-2026-0001", "AN-2026-0002", "AN-2026-0003", "AN-2026-0004", "AN-2026-0005"]


def test_sechs_angebote_mit_den_staenden_aus_der_tabelle():
    s = beispiel(T)
    heute = T.date()
    staende = sorted(anzeige_stand(a, heute) for a in s.angebote(ORG))
    assert staende == ["abgelaufen", "abgelehnt", "angenommen", "angenommen", "entwurf", "zurueckgezogen"]


def test_ein_zurueckgezogenes_angebot_mit_grund():
    s = beispiel(T)
    [z] = [a for a in s.angebote(ORG) if a.stand == "zurueckgezogen"]
    assert z.nummer and z.rueckzug_grund and z.zurueckgezogen_am is not None
    assert z.zurueckgezogen_am < T and z.gesendet_am is not None and z.gesendet_am < z.zurueckgezogen_am
    eintrag = next(v for v in s.verlauf(ORG, 500) if v.bezug == z.id and v.art == "angebot_zurueckgezogen")
    assert (eintrag.urheber, eintrag.neu) == (MENSCH, f"zurückgezogen: {z.rueckzug_grund}")


def test_ein_nach_ablauf_angenommenes_angebot():
    s = beispiel(T)
    [a] = [a for a in s.angebote(ORG) if a.stand == "angenommen" and a.entschieden_am is not None
           and a.gueltig_bis is not None and geschaeftstag(a.entschieden_am) > a.gueltig_bis]
    eintrag = next(v for v in s.verlauf(ORG, 500) if v.bezug == a.id and v.art == "angebot_entschieden")
    assert eintrag.neu == f"angenommen nach Ablauf (gültig bis {a.gueltig_bis:%d.%m.%Y})"


def test_ohne_wunsch_keine_kommende_fassung():
    """Die Tests von Dienst und Seiten legen auf den Beispieldaten selbst neue Fassungen an."""
    assert [(f.gueltig_ab.isoformat(), f.verworfen_am) for f in beispiel(T).fassungen(ORG)] == [("2026-01-01", None)]


def test_eine_verworfene_fassung_ersetzt_am_selben_tag():
    s = beispiel(T, ersetzte_fassung=True)
    alle = s.fassungen(ORG)
    [verworfen] = [f for f in alle if f.verworfen_am is not None]
    [ersatz] = [f for f in alle if f.verworfen_am is None and f.gueltig_ab > geschaeftstag(T)]
    assert ersatz.gueltig_ab == verworfen.gueltig_ab and ersatz.positionen != verworfen.positionen
    assert gueltige_fassung(alle, ersatz.gueltig_ab) == ersatz
    assert gueltige_fassung(alle, geschaeftstag(T)).gueltig_ab.isoformat() == "2026-01-01"
    eintrag = next(v for v in s.verlauf(ORG, 500) if v.art == "fassung_ersetzt")
    assert (eintrag.bezug, eintrag.alt, eintrag.neu, eintrag.urheber) == (
        ersatz.id, verworfen.gueltig_ab.isoformat(), ersatz.gueltig_ab.isoformat(), MENSCH)


def test_die_kommende_fassung_liegt_auch_nach_der_echten_uhr_in_der_zukunft():
    """Eine Datenbank verwirft nur, was nach ihrer eigenen Uhr noch nicht gilt; auch mit einem `jetzt`
    weit in der Vergangenheit."""
    frueher = T - timedelta(days=250)      # die erste Fassung gilt da schon
    s = beispiel(frueher, ersetzte_fassung=True)
    [verworfen] = [f for f in s.fassungen(ORG) if f.verworfen_am is not None]
    echt = geschaeftstag(datetime.now(timezone.utc))
    assert verworfen.gueltig_ab > echt and verworfen.verworfen_am.date() >= echt - timedelta(days=2)


def test_die_kommende_fassung_bleibt_bei_echtem_jetzt_beim_jetzt():
    jetzt = datetime.now(timezone.utc)
    s = beispiel(jetzt, ersetzte_fassung=True)
    [verworfen] = [f for f in s.fassungen(ORG) if f.verworfen_am is not None]
    assert verworfen.gueltig_ab == geschaeftstag(jetzt) + timedelta(days=30)
    assert verworfen.verworfen_am == jetzt - timedelta(days=1)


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
        [(f.gueltig_ab, f.positionen, f.angelegt_am, f.verworfen_am) for f in s.fassungen(ORG)],
        [(p.name, p.zeilen, p.ausgeblendet_am) for p in s.pakete(ORG)],
        [(k.rechnungsname, k.anschrift, k.mail, k.version) for k in s.kunden(ORG)],
        [(a.nummer, a.stand, a.zeilen, a.gueltig_tage, a.angelegt_am, a.gesendet_am, a.gueltig_bis,
          a.entschieden_am, a.absage_grund, a.empfaenger_name, a.angelegt_von, a.von_mensch_bearbeitet,
          a.version, a.zurueckgezogen_am, a.rueckzug_grund, a.berichtigung_grund) for a in s.angebote(ORG)],
        [(v.zeit, v.urheber, v.art, v.alt, v.neu) for v in s.verlauf(ORG, 500)],
    )


@pytest.mark.parametrize("ersetzte_fassung", [False, True])
def test_fuellen_gibt_in_jedem_speicher_dieselben_daten(speicher, ersetzte_fassung):
    fuellen(speicher, T, ersetzte_fassung)
    assert _bild(speicher) == _bild(beispiel(T, ersetzte_fassung))
    assert len(speicher.angebote(ORG)) == 6
    assert sum(1 for f in speicher.fassungen(ORG) if f.verworfen_am is not None) == int(ersetzte_fassung)


def test_fuellen_nimmt_jede_zeitzone_und_legt_in_utc_ab(speicher):
    fuellen(speicher, T.astimezone(ZoneInfo("Europe/Berlin")))
    assert _bild(speicher) == _bild(beispiel(T))
    assert all(a.angelegt_am.utcoffset().total_seconds() == 0 for a in speicher.angebote(ORG))


def test_fuellen_verlangt_eine_zeitzone():
    s = SpeicherImGedaechtnis()
    with pytest.raises(ValueError):
        fuellen(s, T.replace(tzinfo=None))
    assert s.verlauf(ORG, 500) == []
