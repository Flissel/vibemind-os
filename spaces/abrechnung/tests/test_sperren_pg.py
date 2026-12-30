"""Sperren, Grenzen und Rueckweg des Schemas gegen ein echtes Postgres.

Jeder Test bekommt eine frische Datenbank aus `pg.datenbank`. Jeder Fall laeuft einmal als
Dienst-Rolle und einmal als Verwalter: Die Rechte der Rolle sperren, und die Trigger sperren
zusaetzlich fuer jeden, auch fuer den Verwalter. Ohne ABRECHNUNG_TEST_DSN werden die Tests
mit Grund uebersprungen; nur die drei Tests am Ende (eigener Rechner, Namensmuster) brauchen
keine Datenbank.
"""
from __future__ import annotations

import re
import secrets
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, LiteralString
from uuid import UUID

import psycopg
import pytest
from psycopg import errors, sql

from spaces.abrechnung.modell import MENGE_MAX, PREIS_MAX_CENT, Urheber
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.regeln import nummer
from spaces.abrechnung.speicher import GUELTIG_TAGE_MAX, NAME_MAX
from spaces.abrechnung.tests import pg
from spaces.abrechnung.tests.hilfen import pool_fuer
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

ORG = "org-a"
ANDERE_ORG = "org-b"
JETZT = datetime(2026, 3, 2, 10, 0, tzinfo=timezone.utc)
TABELLEN = ("fassung", "position", "fassung_verworfen", "paket", "paket_zeile", "paket_ausgeblendet", "kunde", "angebot",
            "angebot_zeile", "zaehler", "verlauf", "vertrag")


@dataclass
class Sitzung:
    c: psycopg.Connection
    wer: str

    @property
    def ohne_recht(self) -> type[psycopg.Error]:
        """Der Fehler, wo die Rolle kein Recht hat und fuer alle anderen ein Trigger sperrt."""
        return errors.InsufficientPrivilege if self.wer == "dienst" else errors.RaiseException


@pytest.fixture(params=["dienst", "verwalter"])
def s(request: pytest.FixtureRequest, datenbank: tuple[pg.Dsn, pg.Dsn]) -> Iterator[Sitzung]:  # noqa: F811
    verwalter, dienst = datenbank
    with pg.verbinden(dienst if request.param == "dienst" else verwalter) as c:
        yield Sitzung(c, request.param)


@pytest.fixture()
def als_dienst(datenbank: tuple[pg.Dsn, pg.Dsn]) -> Iterator[psycopg.Connection]:  # noqa: F811
    with pg.verbinden(datenbank[1]) as c:
        yield c


@pytest.fixture()
def als_verwalter(datenbank: tuple[pg.Dsn, pg.Dsn]) -> Iterator[psycopg.Connection]:  # noqa: F811
    with pg.verbinden(datenbank[0]) as c:
        yield c


# --- Bauhelfer: der normale Weg, wie ihn der Speicher geht --------------------------------

def eins(c: psycopg.Connection, satz: LiteralString, werte: tuple[Any, ...] | dict[str, Any] = ()) -> Any:
    zeile = c.execute(satz, werte).fetchone()
    assert zeile is not None
    return zeile[0]


def scheitert(c: psycopg.Connection, satz: LiteralString | sql.Composable, werte: tuple[Any, ...] | dict[str, Any],
              fehler: type[psycopg.Error]) -> psycopg.Error:
    with pytest.raises(fehler) as gefangen:
        c.execute(satz, werte)
    return gefangen.value


def fassung(c: psycopg.Connection, org: str = ORG, gueltig_ab: date = date(2026, 1, 1),
            positionen: tuple[tuple[int, str, int], ...] = ((1, "beratung", 12000),)) -> UUID:
    """Eine Fassung mit ihren Positionen (Platz, Schluessel, Preis) in einer Transaktion, wie der
    Speicher sie anlegt: Nur dort nimmt die Datenbank Positionen an."""
    with c.transaction():
        fid = eins(c, "INSERT INTO abrechnung.fassung (org, gueltig_ab, angelegt_am) VALUES (%s, %s, %s)"
                      " RETURNING id", (org, gueltig_ab, JETZT))
        for platz, schluessel, preis in positionen:
            c.execute(POSITION, (fid, platz, schluessel, preis))
    return fid


def fassung_scheitert(c: psycopg.Connection, positionen: tuple[tuple[int, str, int], ...],
                      fehler: type[psycopg.Error]) -> None:
    """Eine neue Fassung mit diesen Positionen scheitert ganz; es bleibt keine Fassung zurueck."""
    vorher = eins(c, "SELECT count(*) FROM abrechnung.fassung")
    with pytest.raises(fehler):
        fassung(c, gueltig_ab=date(2027, 1, 1), positionen=positionen)
    assert eins(c, "SELECT count(*) FROM abrechnung.fassung") == vorher


POSITION: LiteralString = ("INSERT INTO abrechnung.position (fassung_id, platz, schluessel, name, einheit, preis_cent,"
                           " text) VALUES (%s, %s, %s, 'Beratung', 'stunde', %s, '')")


KUNDE: LiteralString = ("INSERT INTO abrechnung.kunde (org, rechnungsname, anschrift, mail, kontakt_ref) "
                        "VALUES (%s, %s, '<Anschrift>', 'info@beispiel.test', %s) RETURNING id")


def kunde(c: psycopg.Connection, org: str = ORG, name: str = "Beispiel GmbH", kontakt_ref: str = "") -> UUID:
    return eins(c, KUNDE, (org, name, kontakt_ref))


ZEILE: LiteralString = ("INSERT INTO abrechnung.angebot_zeile (angebot_id, platz, schluessel, name, einheit, text,"
                        " menge_hundertstel, einzelpreis_cent, listenpreis_cent, grund)"
                        " VALUES (%s, %s, 'beratung', 'Beratung', 'stunde', '', %s, %s, 12000, %s)")


def entwurf(c: psycopg.Connection, kunde_id: UUID, org: str = ORG) -> UUID:
    """Ein Entwurf mit zwei Zeilen, angelegt vom Agenten."""
    aid = eins(c, "INSERT INTO abrechnung.angebot (org, kunde_id, stand, gueltig_tage, angelegt_am, angelegt_von_name,"
                  " angelegt_von_art) VALUES (%s, %s, 'entwurf', 30, %s, 'Agent', 'agent') RETURNING id",
               (org, kunde_id, JETZT))
    c.execute(ZEILE, (aid, 1, 150, 12000, ""))
    c.execute(ZEILE, (aid, 2, 100, 10000, "Stammkunde"))
    return aid


SENDEN: LiteralString = ("UPDATE abrechnung.angebot SET stand = 'gesendet', nummer = %s, jahr = %s, laufend = %s,"
                         " gesendet_am = %s, gueltig_bis = %s, empfaenger_name = 'Beispiel GmbH',"
                         " empfaenger_anschrift = '<Anschrift>' WHERE id = %s")


def senden(c: psycopg.Connection, aid: UUID, laufend: int = 1, org: str = ORG) -> None:
    """Zaehlt die Nummer hoch und schreibt das Angebot fest, wie der Speicher es tut."""
    c.execute("INSERT INTO abrechnung.zaehler (org, jahr, laufend) VALUES (%s, 2026, %s) "
              "ON CONFLICT (org, jahr) DO UPDATE SET laufend = EXCLUDED.laufend", (org, laufend))
    c.execute(SENDEN, (nummer(2026, laufend), 2026, laufend, JETZT, date(2026, 4, 1), aid))


def entscheiden(c: psycopg.Connection, aid: UUID, stand: str, grund: str = "") -> None:
    c.execute("UPDATE abrechnung.angebot SET stand = %s, entschieden_am = %s, absage_grund = %s WHERE id = %s",
              (stand, JETZT, grund, aid))


ZURUECKZIEHEN: LiteralString = ("UPDATE abrechnung.angebot SET stand = 'zurueckgezogen', zurueckgezogen_am = %s,"
                                " rueckzug_grund = %s WHERE id = %s")
BERICHTIGEN: LiteralString = ("UPDATE abrechnung.angebot SET stand = %s, entschieden_am = %s, absage_grund = %s,"
                              " berichtigung_grund = %s WHERE id = %s")


def zurueckziehen(c: psycopg.Connection, aid: UUID, grund: str = "Kunde sagt ab") -> None:
    c.execute(ZURUECKZIEHEN, (JETZT, grund, aid))


def berichtigen(c: psycopg.Connection, aid: UUID, nach: str, grund: str = "Mail vom Kunden") -> None:
    """Wie der Speicher: bei `abgelehnt` ist der Grund zugleich der Absagegrund, bei `gesendet`
    gibt es keinen Zeitpunkt der Entscheidung."""
    c.execute(BERICHTIGEN, (nach, None if nach == "gesendet" else JETZT, grund if nach == "abgelehnt" else "", grund,
                            aid))


def stand(c: psycopg.Connection, aid: UUID) -> str:
    return eins(c, "SELECT stand FROM abrechnung.angebot WHERE id = %s", (aid,))


def zeilen(c: psycopg.Connection, aid: UUID) -> list[tuple[int, int, int]]:
    return [(z[0], z[1], z[2]) for z in c.execute("SELECT platz, menge_hundertstel, einzelpreis_cent FROM abrechnung.angebot_zeile"
                                        " WHERE angebot_id = %s ORDER BY platz", (aid,)).fetchall()]


def gesperrtes_angebot_bleibt(s: Sitzung, aid: UUID, anderer_kunde: UUID) -> None:
    """Jede Aenderung an Angebot und Zeilen scheitert; die Zeilen bleiben, wie sie waren."""
    vorher = zeilen(s.c, aid)
    for satz, werte in [
        ("UPDATE abrechnung.angebot SET kunde_id = %s WHERE id = %s", (anderer_kunde, aid)),
        ("UPDATE abrechnung.angebot SET nummer = %s WHERE id = %s", (nummer(2026, 9), aid)),
        ("UPDATE abrechnung.angebot SET empfaenger_name = 'Andere GmbH' WHERE id = %s", (aid,)),
        ("UPDATE abrechnung.angebot SET gueltig_bis = gueltig_bis + 1 WHERE id = %s", (aid,)),
        ("UPDATE abrechnung.angebot SET gueltig_tage = 31 WHERE id = %s", (aid,)),
        ("UPDATE abrechnung.angebot SET version = version + 1 WHERE id = %s", (aid,)),
        ("UPDATE abrechnung.angebot SET stand = 'entwurf', nummer = NULL, jahr = NULL, laufend = NULL,"
         " gesendet_am = NULL, gueltig_bis = NULL, empfaenger_name = '', empfaenger_anschrift = '',"
         " entschieden_am = NULL, absage_grund = '' WHERE id = %s", (aid,)),
    ]:
        scheitert(s.c, satz, werte, errors.RaiseException)
    scheitert(s.c, ZEILE, (aid, 3, 100, 12000, ""), errors.RaiseException)
    scheitert(s.c, "DELETE FROM abrechnung.angebot_zeile WHERE angebot_id = %s", (aid,), errors.RaiseException)
    scheitert(s.c, "UPDATE abrechnung.angebot_zeile SET menge_hundertstel = 200 WHERE angebot_id = %s", (aid,),
              s.ohne_recht)
    scheitert(s.c, "DELETE FROM abrechnung.angebot WHERE id = %s", (aid,), s.ohne_recht)
    assert zeilen(s.c, aid) == vorher


# --- Sperren ---------------------------------------------------------------------------------

def test_verlauf_nur_anhaengen(s: Sitzung):
    folge = eins(s.c, "INSERT INTO abrechnung.verlauf (org, zeit, urheber_name, urheber_art, urheber_kennung, art,"
                      " bezug, alt, neu) VALUES (%s, %s, 'Fenja', 'mensch', 'k-1', 'kunde_angelegt', 'x', '', 'Neu')"
                      " RETURNING folge", (ORG, JETZT))
    scheitert(s.c, "UPDATE abrechnung.verlauf SET neu = 'anders' WHERE folge = %s", (folge,), s.ohne_recht)
    scheitert(s.c, "DELETE FROM abrechnung.verlauf WHERE folge = %s", (folge,), s.ohne_recht)
    scheitert(s.c, "TRUNCATE abrechnung.verlauf", (), s.ohne_recht)
    assert eins(s.c, "SELECT neu FROM abrechnung.verlauf WHERE folge = %s", (folge,)) == "Neu"


def test_fassung_und_position_unveraenderlich(s: Sitzung):
    fid = fassung(s.c)
    scheitert(s.c, "UPDATE abrechnung.fassung SET gueltig_ab = '2026-02-01' WHERE id = %s", (fid,), s.ohne_recht)
    scheitert(s.c, "DELETE FROM abrechnung.fassung WHERE id = %s", (fid,), s.ohne_recht)
    scheitert(s.c, "UPDATE abrechnung.position SET preis_cent = 1 WHERE fassung_id = %s", (fid,), s.ohne_recht)
    scheitert(s.c, "DELETE FROM abrechnung.position WHERE fassung_id = %s", (fid,), s.ohne_recht)
    assert eins(s.c, "SELECT preis_cent FROM abrechnung.position WHERE fassung_id = %s", (fid,)) == 12000


def test_bestehende_fassung_bekommt_keine_position(s: Sitzung):
    """Positionen entstehen nur in der Transaktion ihrer Fassung: nicht danach, auch nicht in einer
    Transaktion, die selbst gerade eine andere Fassung anlegt."""
    fid = fassung(s.c)
    scheitert(s.c, POSITION, (fid, 2, "nachtrag", 1), errors.RaiseException)
    with pytest.raises(errors.RaiseException):
        with s.c.transaction():
            neu = eins(s.c, "INSERT INTO abrechnung.fassung (org, gueltig_ab, angelegt_am) VALUES (%s, '2026-07-01', %s)"
                            " RETURNING id", (ORG, JETZT))
            s.c.execute(POSITION, (neu, 1, "beratung", 12000))
            s.c.execute(POSITION, (fid, 2, "nachtrag", 1))
    assert eins(s.c, "SELECT count(*) FROM abrechnung.position") == 1
    assert eins(s.c, "SELECT count(*) FROM abrechnung.fassung") == 1


def test_fassung_mit_positionen_in_einer_transaktion(s: Sitzung):
    fid = fassung(s.c, positionen=((1, "beratung", 12000), (2, "betrieb", 5000), (3, "einrichtung", 0)))
    assert [z[0] for z in s.c.execute("SELECT schluessel FROM abrechnung.position WHERE fassung_id = %s"
                                      " ORDER BY platz", (fid,)).fetchall()] == ["beratung", "betrieb", "einrichtung"]


def test_position_einer_fremden_laufenden_transaktion_scheitert(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    """Eine Fassung, die eine andere Transaktion gerade anlegt, bekommt von hier keine Position."""
    verwalter, dienst = datenbank
    with pg.verbinden(verwalter) as anlegen, pg.verbinden(dienst) as fremd:
        with anlegen.transaction():
            fid = eins(anlegen, "INSERT INTO abrechnung.fassung (org, gueltig_ab, angelegt_am) VALUES (%s, %s, %s)"
                                " RETURNING id", (ORG, date(2026, 1, 1), JETZT))
            fremd.execute("SET lock_timeout = '5s'")
            scheitert(fremd, POSITION, (fid, 1, "beratung", 12000), errors.RaiseException)
            anlegen.execute(POSITION, (fid, 1, "beratung", 12000))
        assert eins(anlegen, "SELECT count(*) FROM abrechnung.position") == 1


@pytest.mark.parametrize("ende", ["gesendet", "angenommen", "abgelehnt", "verworfen", "zurueckgezogen"])
def test_angebot_entsteht_nicht_gleich_abgeschlossen(s: Sitzung, ende: str):
    """Auch mit allen Feldern, die zum Stand passen, entsteht kein Angebot ausser als Entwurf."""
    k = kunde(s.c)
    scheitert(s.c, ANGEBOT_VOLL, _angebot_im_stand(ende, k, mit_nummer=ende != "verworfen"), errors.RaiseException)
    assert eins(s.c, "SELECT count(*) FROM abrechnung.angebot") == 0


@pytest.mark.parametrize("abweichung", [
    {"version": 2}, {"nummer": "AN-2026-0001"}, {"jahr": 2026}, {"laufend": 1}, {"gesendet_am": JETZT},
    {"gueltig_bis": date(2026, 4, 1)}, {"empfaenger_name": "X"}, {"empfaenger_anschrift": "Y"},
    {"entschieden_am": JETZT}, {"absage_grund": "Zu teuer"}, {"zurueckgezogen_am": JETZT},
    {"rueckzug_grund": "Kunde sagt ab"}, {"berichtigung_grund": "Mail vom Kunden"},
])
def test_entwurf_entsteht_in_version_1_ohne_felder_des_sendens(s: Sitzung, abweichung: dict[str, Any]):
    k = kunde(s.c)
    werte = {"org": ORG, "kunde_id": k, "jetzt": JETZT, "version": 1, "nummer": None, "jahr": None, "laufend": None,
             "gesendet_am": None, "gueltig_bis": None, "empfaenger_name": "", "empfaenger_anschrift": "",
             "entschieden_am": None, "absage_grund": "", "zurueckgezogen_am": None, "rueckzug_grund": "",
             "berichtigung_grund": ""}
    scheitert(s.c, ENTWURF_VOLL, {**werte, **abweichung}, errors.RaiseException)
    eins(s.c, ENTWURF_VOLL, werte)
    assert eins(s.c, "SELECT count(*) FROM abrechnung.angebot") == 1


ENTWURF_VOLL: LiteralString = (
    "INSERT INTO abrechnung.angebot (org, kunde_id, stand, gueltig_tage, angelegt_am, angelegt_von_name,"
    " angelegt_von_art, version, von_mensch_bearbeitet, nummer, jahr, laufend, gesendet_am, gueltig_bis,"
    " empfaenger_name, empfaenger_anschrift, entschieden_am, absage_grund, zurueckgezogen_am, rueckzug_grund,"
    " berichtigung_grund) VALUES (%(org)s, %(kunde_id)s, 'entwurf', 30, %(jetzt)s, 'Fenja', 'mensch', %(version)s,"
    " true, %(nummer)s, %(jahr)s, %(laufend)s, %(gesendet_am)s, %(gueltig_bis)s, %(empfaenger_name)s,"
    " %(empfaenger_anschrift)s, %(entschieden_am)s, %(absage_grund)s, %(zurueckgezogen_am)s, %(rueckzug_grund)s,"
    " %(berichtigung_grund)s) RETURNING id")


@pytest.mark.parametrize("ende", ["gesendet", "angenommen", "abgelehnt", "verworfen", "zurueckgezogen"])
def test_zeilen_nur_in_einen_entwurf(s: Sitzung, ende: str):
    aid = entwurf(s.c, kunde(s.c))
    s.c.execute(ZEILE, (aid, 3, 100, 12000, ""))                 # im Entwurf geht es
    if ende == "verworfen":
        s.c.execute("UPDATE abrechnung.angebot SET stand = 'verworfen' WHERE id = %s", (aid,))
    else:
        senden(s.c, aid)
        if ende == "zurueckgezogen":
            zurueckziehen(s.c, aid)
        elif ende != "gesendet":
            entscheiden(s.c, aid, ende, "Zu teuer" if ende == "abgelehnt" else "")
    fehler = scheitert(s.c, ZEILE, (aid, 4, 100, 12000, ""), errors.RaiseException)
    assert str(fehler).startswith(f"abrechnung.angebot_zeile: das Angebot ist im Stand {ende} gesperrt"), str(fehler)
    assert len(zeilen(s.c, aid)) == 3


@pytest.mark.parametrize("satz, zuerst", [
    ("TRUNCATE abrechnung.verlauf", "verlauf"),
    # Ohne Positionen und verworfene Fassungen verbieten es schon deren Fremdschluessel auf die Fassung.
    ("TRUNCATE abrechnung.fassung, abrechnung.position, abrechnung.fassung_verworfen", "fassung"),
    ("TRUNCATE abrechnung.position", "position"),                       # der Fremdschluessel der Positionen
    ("TRUNCATE abrechnung.fassung_verworfen", "fassung_verworfen"),
    ("TRUNCATE abrechnung.paket_ausgeblendet", "paket_ausgeblendet"),
    ("TRUNCATE abrechnung.paket, abrechnung.paket_zeile, abrechnung.paket_ausgeblendet", "paket"),
    ("TRUNCATE abrechnung.paket_zeile", "paket_zeile"),
    # Ohne Vertraege verbietet es schon deren Fremdschluessel auf das Angebot.
    ("TRUNCATE abrechnung.angebot, abrechnung.angebot_zeile, abrechnung.vertrag", "angebot"),
    ("TRUNCATE abrechnung.angebot_zeile", "angebot_zeile"),
    ("TRUNCATE abrechnung.vertrag", "vertrag"),
])
def test_leeren_gesperrt(s: Sitzung, satz: LiteralString, zuerst: str):
    """Leeren scheitert fuer den Dienst am Recht, fuer den Verwalter an der Sperre der ersten Tabelle."""
    fassung(s.c)
    entwurf(s.c, kunde(s.c))
    fehler = scheitert(s.c, satz, (), s.ohne_recht)
    if s.wer == "verwalter":
        assert str(fehler).startswith(f"abrechnung.{zuerst}: TRUNCATE ist gesperrt"), str(fehler)
    assert eins(s.c, "SELECT (SELECT count(*) FROM abrechnung.position) + (SELECT count(*) FROM abrechnung.angebot_zeile)"
                     " + (SELECT count(*) FROM abrechnung.fassung) + (SELECT count(*) FROM abrechnung.angebot)") == 5


@pytest.mark.parametrize("entscheidung, grund", [("angenommen", ""), ("abgelehnt", "Zu teuer")])
def test_gesendetes_angebot_nur_noch_entscheiden(s: Sitzung, entscheidung: str, grund: str):
    k, anderer = kunde(s.c), kunde(s.c, name="Zweite GmbH")
    aid = entwurf(s.c, k)
    senden(s.c, aid)
    gesperrtes_angebot_bleibt(s, aid, anderer)
    scheitert(s.c, "UPDATE abrechnung.angebot SET stand = 'verworfen' WHERE id = %s", (aid,), errors.RaiseException)
    entscheiden(s.c, aid, entscheidung, grund)
    assert (stand(s.c, aid), eins(s.c, "SELECT absage_grund FROM abrechnung.angebot WHERE id = %s", (aid,))) == (
        entscheidung, grund)
    gesperrtes_angebot_bleibt(s, aid, anderer)
    # Zurueck nach gesendet oder zur anderen Entscheidung geht nur als Berichtigen mit Grund.
    for satz in ("UPDATE abrechnung.angebot SET stand = 'gesendet', entschieden_am = NULL, absage_grund = ''"
                 " WHERE id = %s",
                 "UPDATE abrechnung.angebot SET entschieden_am = entschieden_am + interval '1 day' WHERE id = %s",
                 "UPDATE abrechnung.angebot SET absage_grund = absage_grund || ' nachgetragen' WHERE id = %s"):
        scheitert(s.c, satz, (aid,), errors.RaiseException)
    andere = "abgelehnt" if entscheidung == "angenommen" else "angenommen"
    scheitert(s.c, "UPDATE abrechnung.angebot SET stand = %s, absage_grund = %s WHERE id = %s",
              (andere, "Doch nicht" if andere == "abgelehnt" else "", aid), errors.RaiseException)
    assert stand(s.c, aid) == entscheidung


def test_entwurf_laesst_sich_aendern_und_zeilen_ersetzen(s: Sitzung):
    k, anderer = kunde(s.c), kunde(s.c, name="Zweite GmbH")
    aid = entwurf(s.c, k)
    s.c.execute("UPDATE abrechnung.angebot SET kunde_id = %s, gueltig_tage = %s, version = version + 1,"
                " von_mensch_bearbeitet = true WHERE id = %s", (anderer, GUELTIG_TAGE_MAX, aid))
    with s.c.transaction():
        s.c.execute("DELETE FROM abrechnung.angebot_zeile WHERE angebot_id = %s", (aid,))
        s.c.execute(ZEILE, (aid, 1, 300, 12000, ""))
    assert zeilen(s.c, aid) == [(1, 300, 12000)]
    assert eins(s.c, "SELECT (kunde_id, gueltig_tage, version, von_mensch_bearbeitet)::text FROM abrechnung.angebot"
                     " WHERE id = %s", (aid,)) == f"({anderer},{GUELTIG_TAGE_MAX},2,t)"


def test_entwurf_verliert_das_merkmal_des_menschen_nicht(s: Sitzung):
    aid = entwurf(s.c, kunde(s.c))
    s.c.execute("UPDATE abrechnung.angebot SET von_mensch_bearbeitet = true WHERE id = %s", (aid,))
    scheitert(s.c, "UPDATE abrechnung.angebot SET von_mensch_bearbeitet = false WHERE id = %s", (aid,),
              errors.RaiseException)
    scheitert(s.c, "UPDATE abrechnung.angebot SET von_mensch_bearbeitet = false, version = version + 1"
                   " WHERE id = %s", (aid,), errors.RaiseException)
    assert eins(s.c, "SELECT (von_mensch_bearbeitet, version)::text FROM abrechnung.angebot WHERE id = %s",
                (aid,)) == "(t,1)"


def test_version_des_entwurfs_sinkt_nicht(s: Sitzung):
    aid = entwurf(s.c, kunde(s.c))
    s.c.execute("UPDATE abrechnung.angebot SET version = 3 WHERE id = %s", (aid,))
    for version in (2, 1):
        scheitert(s.c, "UPDATE abrechnung.angebot SET version = %s WHERE id = %s", (version, aid),
                  errors.RaiseException)
    s.c.execute("UPDATE abrechnung.angebot SET gueltig_tage = 14 WHERE id = %s", (aid,))   # gleich bleiben geht
    assert eins(s.c, "SELECT version FROM abrechnung.angebot WHERE id = %s", (aid,)) == 3


def test_uebernahme_gelingt(s: Sitzung):
    """Ein Mensch uebernimmt einen Agenten-Entwurf unveraendert: nur das Merkmal aendert sich."""
    aid = entwurf(s.c, kunde(s.c))
    folge = eins(s.c, "SELECT folge FROM abrechnung.angebot WHERE id = %s", (aid,))
    s.c.execute("UPDATE abrechnung.angebot SET von_mensch_bearbeitet = true WHERE id = %s", (aid,))
    assert eins(s.c, "SELECT (von_mensch_bearbeitet, version, folge)::text FROM abrechnung.angebot WHERE id = %s",
                (aid,)) == f"(t,1,{folge})"
    assert zeilen(s.c, aid) == [(1, 150, 12000), (2, 100, 10000)]


@pytest.mark.parametrize("ende", ["verworfen", "angenommen", "abgelehnt", "zurueckgezogen"])
def test_abgeschlossenes_angebot_unveraenderlich(s: Sitzung, ende: str):
    k, anderer = kunde(s.c), kunde(s.c, name="Zweite GmbH")
    aid = entwurf(s.c, k)
    if ende == "verworfen":
        s.c.execute("UPDATE abrechnung.angebot SET stand = 'verworfen' WHERE id = %s", (aid,))
    elif ende == "zurueckgezogen":
        senden(s.c, aid)
        zurueckziehen(s.c, aid)
    else:
        senden(s.c, aid)
        entscheiden(s.c, aid, ende, "Zu teuer" if ende == "abgelehnt" else "")
    assert stand(s.c, aid) == ende
    gesperrtes_angebot_bleibt(s, aid, anderer)
    scheitert(s.c, "UPDATE abrechnung.angebot SET stand = 'entwurf' WHERE id = %s", (aid,), errors.RaiseException)
    assert stand(s.c, aid) == ende


def test_entwurf_laesst_sich_nur_auf_den_wegen_des_kerns_verlassen(s: Sitzung):
    """Beim Senden und Verwerfen aendert sich nichts am Inhalt; direkt entscheiden geht nicht."""
    k, anderer = kunde(s.c), kunde(s.c, name="Zweite GmbH")
    aid = entwurf(s.c, k)
    scheitert(s.c, "UPDATE abrechnung.angebot SET stand = 'verworfen', gueltig_tage = 31 WHERE id = %s", (aid,),
              errors.RaiseException)
    scheitert(s.c, "UPDATE abrechnung.angebot SET stand = 'angenommen', nummer = 'AN-2026-0001', jahr = 2026,"
                   " laufend = 1, gesendet_am = now(), gueltig_bis = '2026-04-01', empfaenger_name = 'X',"
                   " entschieden_am = now() WHERE id = %s", (aid,), errors.RaiseException)
    scheitert(s.c, "UPDATE abrechnung.angebot SET stand = 'gesendet', nummer = %s, jahr = 2026, laufend = 1,"
                   " gesendet_am = %s, gueltig_bis = '2026-04-01', empfaenger_name = 'Beispiel GmbH', kunde_id = %s"
                   " WHERE id = %s", (nummer(2026, 1), JETZT, anderer, aid), errors.RaiseException)
    assert stand(s.c, aid) == "entwurf"


def test_loeschen_verboten_fuer_den_dienst(als_dienst: psycopg.Connection):
    c = als_dienst
    k = kunde(c)
    aid = eins(c, "INSERT INTO abrechnung.angebot (org, kunde_id, stand, gueltig_tage, angelegt_am, angelegt_von_name,"
                  " angelegt_von_art) VALUES (%s, %s, 'entwurf', 30, %s, 'Agent', 'agent') RETURNING id",
               (ORG, k, JETZT))
    pid = eins(c, "INSERT INTO abrechnung.paket (org, name, angelegt_am) VALUES (%s, 'Start', %s) RETURNING id",
               (ORG, JETZT))
    for tabelle, kennung in [("angebot", aid), ("kunde", k), ("paket", pid)]:
        scheitert(c, sql.SQL("DELETE FROM abrechnung.{} WHERE id = %s").format(sql.Identifier(tabelle)), (kennung,),
                  errors.InsufficientPrivilege)
    assert eins(c, "SELECT count(*) FROM abrechnung.angebot") == 1


def test_rechte_der_rolle_in_der_datenbank(als_verwalter: psycopg.Connection):
    erwartet = {t: {"SELECT", "INSERT"} for t in TABELLEN}
    for t in ("kunde", "angebot", "zaehler"):
        erwartet[t].add("UPDATE")
    erwartet["angebot_zeile"].add("DELETE")
    for tabelle in TABELLEN:
        hat = {recht for recht in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
               if eins(als_verwalter, "SELECT has_table_privilege(%s, %s, %s)",
                       (pg.ROLLE, f"abrechnung.{tabelle}", recht))}
        assert hat == erwartet[tabelle], tabelle
    assert eins(als_verwalter, "SELECT has_schema_privilege(%s, 'abrechnung', 'USAGE')", (pg.ROLLE,))
    assert not eins(als_verwalter, "SELECT has_schema_privilege(%s, 'abrechnung', 'CREATE')", (pg.ROLLE,))
    assert eins(als_verwalter, "SELECT rolcanlogin FROM pg_roles WHERE rolname = %s", (pg.ROLLE,))  # nur im Test
    assert not eins(als_verwalter, "SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls FROM pg_roles"
                                   " WHERE rolname = %s", (pg.ROLLE,))


# --- Eindeutigkeit und Stand ----------------------------------------------------------------

def test_nummer_und_fassung_eindeutig_je_organisation(s: Sitzung):
    k = kunde(s.c)
    senden(s.c, entwurf(s.c, k), laufend=1)
    zweites = entwurf(s.c, k)
    scheitert(s.c, SENDEN, (nummer(2026, 1), 2026, 1, JETZT, date(2026, 4, 1), zweites), errors.UniqueViolation)
    senden(s.c, entwurf(s.c, kunde(s.c, ANDERE_ORG), ANDERE_ORG), laufend=1, org=ANDERE_ORG)

    fassung(s.c, gueltig_ab=date(2026, 6, 1))
    fehler = scheitert(s.c, "INSERT INTO abrechnung.fassung (org, gueltig_ab, angelegt_am) VALUES (%s, '2026-06-01', %s)",
                       (ORG, JETZT), errors.ExclusionViolation)
    assert fehler.diag.constraint_name == "fassung_reihe"
    fassung(s.c, ANDERE_ORG, gueltig_ab=date(2026, 6, 1))


def _angebot_im_stand(stand_: str, kunde_id: UUID, mit_nummer: bool) -> dict[str, Any]:
    """Eine Zeile, die zum Stand passt, nur die Nummer nach `mit_nummer`."""
    festgeschrieben = stand_ not in ("entwurf", "verworfen")
    return {
        "org": ORG, "kunde_id": kunde_id, "stand": stand_, "jetzt": JETZT,
        "nummer": nummer(2026, 1) if mit_nummer else None,
        "jahr": 2026 if festgeschrieben else None,
        "laufend": 1 if festgeschrieben else None,
        "gesendet_am": JETZT if festgeschrieben else None,
        "gueltig_bis": date(2026, 4, 1) if festgeschrieben else None,
        "empfaenger_name": "Beispiel GmbH" if festgeschrieben else "",
        "entschieden_am": JETZT if stand_ in ("angenommen", "abgelehnt") else None,
        "absage_grund": "Zu teuer" if stand_ == "abgelehnt" else "",
        "zurueckgezogen_am": JETZT if stand_ == "zurueckgezogen" else None,
        "rueckzug_grund": "Kunde sagt ab" if stand_ == "zurueckgezogen" else "",
    }


ANGEBOT_VOLL: LiteralString = (
    "INSERT INTO abrechnung.angebot (org, kunde_id, stand, gueltig_tage, angelegt_am, angelegt_von_name,"
    " angelegt_von_art, nummer, jahr, laufend, gesendet_am, gueltig_bis, empfaenger_name, entschieden_am,"
    " absage_grund) VALUES (%(org)s, %(kunde_id)s, %(stand)s, 30, %(jetzt)s, 'Fenja', 'mensch', %(nummer)s,"
    " %(jahr)s, %(laufend)s, %(gesendet_am)s, %(gueltig_bis)s, %(empfaenger_name)s, %(entschieden_am)s,"
    " %(absage_grund)s) RETURNING id")


def ankommen(c: psycopg.Connection, kunde_id: UUID, ziel: str, abweichung: dict[str, Any], laufend: int = 1) -> UUID:
    """Fuehrt einen neuen Entwurf auf den Wegen des Kerns in den Stand `ziel`; der letzte Schritt
    setzt die Spalten, die zum Stand passen, und dazu `abweichung`. Ein Angebot entsteht nur als
    Entwurf (Trigger); darum laesst sich ein falscher Stand nur noch auf diesem Weg versuchen."""
    aid = entwurf(c, kunde_id)
    passend = {**_angebot_im_stand(ziel, kunde_id, mit_nummer=ziel not in ("entwurf", "verworfen")),
               "nummer": nummer(2026, laufend), "laufend": laufend}
    if ziel in ("angenommen", "abgelehnt"):
        senden(c, aid, laufend)
        spalten = ("stand", "entschieden_am", "absage_grund")
    elif ziel == "gesendet":
        spalten = ("stand", "nummer", "jahr", "laufend", "gesendet_am", "gueltig_bis", "empfaenger_name")
    elif ziel == "zurueckgezogen":
        senden(c, aid, laufend)
        spalten = ("stand", "zurueckgezogen_am", "rueckzug_grund")
    elif ziel == "verworfen":
        spalten = ("stand",)
    else:
        spalten = ()
    werte = {**{sp: passend[sp] for sp in spalten}, **abweichung}
    if werte:
        c.execute(sql.SQL("UPDATE abrechnung.angebot SET {} WHERE id = %(id)s").format(sql.SQL(", ").join(
            sql.SQL("{} = {}").format(sql.Identifier(sp), sql.Placeholder(sp)) for sp in werte)), {**werte, "id": aid})
    return aid


# Wo ein Angebot bleibt, wenn der letzte Schritt von `ankommen` scheitert.
STAND_DAVOR = {"entwurf": "entwurf", "verworfen": "entwurf", "gesendet": "entwurf", "angenommen": "gesendet",
               "abgelehnt": "gesendet", "zurueckgezogen": "gesendet"}


def staende(c: psycopg.Connection) -> list[str]:
    return [z[0] for z in c.execute("SELECT stand FROM abrechnung.angebot ORDER BY folge").fetchall()]


@pytest.mark.parametrize("stand_", ["entwurf", "verworfen", "gesendet", "angenommen", "abgelehnt",
                                    "zurueckgezogen"])
def test_nummer_passt_zum_stand(s: Sitzung, stand_: str):
    """Jeder Stand ist erreichbar und hat genau dann eine Nummer, wenn er festgeschrieben ist. Der
    falsche Fall scheitert: am CHECK, wo der Weg die Spalte setzen darf (beim Senden), sonst schon
    am Trigger (Einfuegen nur als Entwurf, jeder Weg nur in seinen Spalten)."""
    k = kunde(s.c)
    festgeschrieben = stand_ not in ("entwurf", "verworfen")
    aid = ankommen(s.c, k, stand_, {})
    assert (stand(s.c, aid), eins(s.c, "SELECT nummer IS NOT NULL FROM abrechnung.angebot WHERE id = %s",
                                  (aid,))) == (stand_, festgeschrieben)
    falsch = {"nummer": None if festgeschrieben else nummer(2026, 2)}
    with pytest.raises(errors.CheckViolation if stand_ == "gesendet" else errors.RaiseException):
        ankommen(s.c, k, stand_, falsch, laufend=2)
    scheitert(s.c, ANGEBOT_VOLL, _angebot_im_stand(stand_, k, mit_nummer=not festgeschrieben), errors.RaiseException)
    assert staende(s.c) == [stand_, STAND_DAVOR[stand_]]


@pytest.mark.parametrize("stand_, abweichung, fehler", [
    ("gesendet", {"empfaenger_name": ""}, errors.CheckViolation),
    ("gesendet", {"gueltig_bis": None}, errors.CheckViolation),
    ("angenommen", {"entschieden_am": None}, errors.CheckViolation),
    ("angenommen", {"absage_grund": "Zu teuer"}, errors.CheckViolation),
    ("abgelehnt", {"absage_grund": ""}, errors.CheckViolation),
    ("abgelehnt", {"entschieden_am": None}, errors.CheckViolation),
    ("gesendet", {"entschieden_am": JETZT}, errors.RaiseException),
    ("verworfen", {"entschieden_am": JETZT}, errors.RaiseException),
    ("entwurf", {"empfaenger_name": "X"}, errors.RaiseException),
    ("zurueckgezogen", {"zurueckgezogen_am": None}, errors.CheckViolation),
    ("zurueckgezogen", {"rueckzug_grund": ""}, errors.CheckViolation),
    ("zurueckgezogen", {"entschieden_am": JETZT}, errors.RaiseException),
    ("zurueckgezogen", {"berichtigung_grund": "Mail vom Kunden"}, errors.RaiseException),
    ("gesendet", {"zurueckgezogen_am": JETZT}, errors.RaiseException),
    ("gesendet", {"berichtigung_grund": "Mail vom Kunden"}, errors.RaiseException),
    ("angenommen", {"rueckzug_grund": "Kunde sagt ab"}, errors.RaiseException),
    ("abgelehnt", {"berichtigung_grund": "Mail vom Kunden"}, errors.RaiseException),
    ("verworfen", {"rueckzug_grund": "Kunde sagt ab"}, errors.RaiseException),
])
def test_entscheidung_und_absagegrund_passen_zum_stand(s: Sitzung, stand_: str, abweichung: dict[str, Any],
                                                       fehler: type[psycopg.Error]):
    """Wo der Weg die Spalte setzen darf, haelt der CHECK; wo nicht, schon der Trigger. Direkt
    eingefuegt scheitert jeder dieser Staende am Trigger."""
    k = kunde(s.c)
    with pytest.raises(fehler):
        ankommen(s.c, k, stand_, abweichung)
    zeile = {**_angebot_im_stand(stand_, k, mit_nummer=stand_ not in ("entwurf", "verworfen")), **abweichung}
    scheitert(s.c, ANGEBOT_VOLL, zeile, errors.RaiseException)
    assert staende(s.c) == [STAND_DAVOR[stand_]]
    assert eins(s.c, "SELECT empfaenger_name FROM abrechnung.angebot") == (
        "Beispiel GmbH" if STAND_DAVOR[stand_] == "gesendet" else "")


# --- Zurueckziehen und Berichtigen ----------------------------------------------------------

def test_zurueckziehen_nur_aus_gesendet_und_nur_in_seinen_spalten(s: Sitzung):
    """Gesendet -> zurueckgezogen aendert genau Stand, Zeitpunkt und Grund; jede weitere Spalte,
    ein fehlender Zeitpunkt oder ein leerer Grund scheitert, und nichts aendert sich."""
    k = kunde(s.c)
    aid = entwurf(s.c, k)
    scheitert(s.c, ZURUECKZIEHEN, (JETZT, "Kunde sagt ab", aid), errors.RaiseException)       # aus dem Entwurf
    senden(s.c, aid)
    for satz, werte, fehler in [
        ("UPDATE abrechnung.angebot SET stand = 'zurueckgezogen', zurueckgezogen_am = %s, rueckzug_grund = %s,"
         " gueltig_tage = 31 WHERE id = %s", (JETZT, "Kunde sagt ab", aid), errors.RaiseException),
        ("UPDATE abrechnung.angebot SET stand = 'zurueckgezogen', zurueckgezogen_am = %s, rueckzug_grund = %s,"
         " empfaenger_name = 'Andere GmbH' WHERE id = %s", (JETZT, "Kunde sagt ab", aid), errors.RaiseException),
        ("UPDATE abrechnung.angebot SET stand = 'zurueckgezogen', zurueckgezogen_am = %s, rueckzug_grund = %s,"
         " berichtigung_grund = 'x' WHERE id = %s", (JETZT, "Kunde sagt ab", aid), errors.RaiseException),
        ("UPDATE abrechnung.angebot SET stand = 'zurueckgezogen', zurueckgezogen_am = %s, rueckzug_grund = %s,"
         " entschieden_am = %s WHERE id = %s", (JETZT, "Kunde sagt ab", JETZT, aid), errors.RaiseException),
        ("UPDATE abrechnung.angebot SET stand = 'zurueckgezogen', rueckzug_grund = %s WHERE id = %s",
         ("Kunde sagt ab", aid), errors.CheckViolation),
        (ZURUECKZIEHEN, (JETZT, "", aid), errors.CheckViolation),
        (ZURUECKZIEHEN, (JETZT, "x" * 501, aid), errors.CheckViolation),
        ("UPDATE abrechnung.angebot SET zurueckgezogen_am = %s, rueckzug_grund = %s WHERE id = %s",
         (JETZT, "Kunde sagt ab", aid), errors.RaiseException),                  # ohne Stand kein Weg
    ]:
        scheitert(s.c, satz, werte, fehler)
    assert stand(s.c, aid) == "gesendet"
    zurueckziehen(s.c, aid, "x" * 500)
    assert eins(s.c, "SELECT (stand, zurueckgezogen_am = %s, char_length(rueckzug_grund), nummer)::text"
                     " FROM abrechnung.angebot WHERE id = %s", (JETZT, aid)) == f"(zurueckgezogen,t,500,{nummer(2026, 1)})"


@pytest.mark.parametrize("grund", ["   ", " Kunde sagt ab", "Kunde sagt ab "])
def test_gruende_stehen_getrimmt(s: Sitzung, grund: str):
    """Der Kern trimmt jeden Grund und weist einen leeren ab; die Datenbank nimmt Rueckzugs-, Absage-
    und Berichtigungsgrund darum nur ohne Leerzeichen am Rand an, einen nur aus Leerzeichen also nie."""
    zurueck, abgelehnt, berichtigt = (entwurf(s.c, kunde(s.c, name=f"Kunde {i}")) for i in range(3))
    for laufend, aid in enumerate((zurueck, abgelehnt, berichtigt), start=1):
        senden(s.c, aid, laufend)
    entscheiden(s.c, berichtigt, "angenommen")
    scheitert(s.c, ZURUECKZIEHEN, (JETZT, grund, zurueck), errors.CheckViolation)
    scheitert(s.c, "UPDATE abrechnung.angebot SET stand = 'abgelehnt', entschieden_am = %s, absage_grund = %s"
                   " WHERE id = %s", (JETZT, grund, abgelehnt), errors.CheckViolation)
    scheitert(s.c, BERICHTIGEN, ("gesendet", None, "", grund, berichtigt), errors.CheckViolation)
    assert [stand(s.c, a) for a in (zurueck, abgelehnt, berichtigt)] == ["gesendet", "gesendet", "angenommen"]
    zurueckziehen(s.c, zurueck, grund.strip() or "Kunde sagt ab")


@pytest.mark.parametrize("entscheidung", ["angenommen", "abgelehnt"])
def test_entschiedenes_laesst_sich_nicht_zurueckziehen(s: Sitzung, entscheidung: str):
    aid = entwurf(s.c, kunde(s.c))
    senden(s.c, aid)
    entscheiden(s.c, aid, entscheidung, "Zu teuer" if entscheidung == "abgelehnt" else "")
    scheitert(s.c, "UPDATE abrechnung.angebot SET stand = 'zurueckgezogen', zurueckgezogen_am = %s,"
                   " rueckzug_grund = %s, entschieden_am = NULL, absage_grund = '' WHERE id = %s",
              (JETZT, "Kunde sagt ab", aid), errors.RaiseException)
    assert stand(s.c, aid) == entscheidung


def test_zurueckgezogenes_laesst_sich_gar_nicht_mehr_aendern(s: Sitzung):
    """Jedes UPDATE scheitert, auch eines, das nichts aendert, und auch jeder Weg zurueck."""
    k, anderer = kunde(s.c), kunde(s.c, name="Zweite GmbH")
    aid = entwurf(s.c, k)
    senden(s.c, aid)
    zurueckziehen(s.c, aid)
    gesperrtes_angebot_bleibt(s, aid, anderer)
    for satz, werte in [
        ("UPDATE abrechnung.angebot SET stand = stand WHERE id = %s", (aid,)),
        ("UPDATE abrechnung.angebot SET rueckzug_grund = 'anders' WHERE id = %s", (aid,)),
        ("UPDATE abrechnung.angebot SET zurueckgezogen_am = zurueckgezogen_am + interval '1 day' WHERE id = %s",
         (aid,)),
        ("UPDATE abrechnung.angebot SET berichtigung_grund = 'Mail vom Kunden' WHERE id = %s", (aid,)),
        ("UPDATE abrechnung.angebot SET stand = 'gesendet', zurueckgezogen_am = NULL, rueckzug_grund = ''"
         " WHERE id = %s", (aid,)),
        ("UPDATE abrechnung.angebot SET stand = 'verworfen' WHERE id = %s", (aid,)),
    ]:
        scheitert(s.c, satz, werte, errors.RaiseException)
    for nach in ("angenommen", "abgelehnt", "gesendet"):
        scheitert(s.c, BERICHTIGEN, (nach, None if nach == "gesendet" else JETZT, "Grund" if nach == "abgelehnt" else "",
                                     "Grund", aid), errors.RaiseException)
    scheitert(s.c, "UPDATE abrechnung.angebot SET stand = 'angenommen', entschieden_am = %s WHERE id = %s",
              (JETZT, aid), errors.RaiseException)
    assert eins(s.c, "SELECT (stand, rueckzug_grund)::text FROM abrechnung.angebot WHERE id = %s",
                (aid,)) == '(zurueckgezogen,"Kunde sagt ab")'


@pytest.mark.parametrize("von, nach", [
    ("angenommen", "abgelehnt"), ("abgelehnt", "angenommen"), ("angenommen", "gesendet"), ("abgelehnt", "gesendet"),
])
def test_berichtigen_nur_in_seinen_spalten_und_mit_grund(s: Sitzung, von: str, nach: str):
    k = kunde(s.c)
    aid = entwurf(s.c, k)
    senden(s.c, aid)
    entscheiden(s.c, aid, von, "Zu teuer" if von == "abgelehnt" else "")
    entschieden_am = None if nach == "gesendet" else JETZT
    absage = "Mail vom Kunden" if nach == "abgelehnt" else ""
    for zusatz, werte in [
        (", gueltig_tage = 31", ()), (", nummer = NULL", ()), (", empfaenger_name = 'Andere GmbH'", ()),
        (", rueckzug_grund = 'x'", ()), (", version = version + 1", ()),
    ]:
        satz = ("UPDATE abrechnung.angebot SET stand = %s, entschieden_am = %s, absage_grund = %s,"
                " berichtigung_grund = %s" + zusatz + " WHERE id = %s")
        scheitert(s.c, satz, (nach, entschieden_am, absage, "Mail vom Kunden", *werte, aid),  # type: ignore[arg-type]
                  errors.RaiseException)
    # Ohne Grund geht es nicht; mit zu langem auch nicht.
    scheitert(s.c, BERICHTIGEN, (nach, entschieden_am, absage, "", aid), errors.RaiseException)
    scheitert(s.c, BERICHTIGEN, (nach, entschieden_am, absage, "x" * 501, aid), errors.CheckViolation)
    # Die Spalten muessen zum neuen Stand passen.
    if nach == "gesendet":
        scheitert(s.c, BERICHTIGEN, (nach, JETZT, "", "Mail vom Kunden", aid), errors.CheckViolation)
    else:
        scheitert(s.c, BERICHTIGEN, (nach, None, absage, "Mail vom Kunden", aid), errors.CheckViolation)
    assert stand(s.c, aid) == von
    berichtigen(s.c, aid, nach)
    assert s.c.execute("SELECT stand, entschieden_am, absage_grund, berichtigung_grund FROM abrechnung.angebot"
                       " WHERE id = %s", (aid,)).fetchone() == (nach, entschieden_am, absage, "Mail vom Kunden")


def test_nach_dem_aufheben_wieder_entscheiden_der_grund_bleibt(s: Sitzung):
    aid = entwurf(s.c, kunde(s.c))
    senden(s.c, aid)
    entscheiden(s.c, aid, "angenommen")
    berichtigen(s.c, aid, "gesendet")
    scheitert(s.c, "UPDATE abrechnung.angebot SET stand = 'abgelehnt', entschieden_am = %s, absage_grund = 'Zu teuer',"
                   " berichtigung_grund = '' WHERE id = %s", (JETZT, aid), errors.RaiseException)
    entscheiden(s.c, aid, "abgelehnt", "Zu teuer")
    assert eins(s.c, "SELECT (stand, absage_grund, berichtigung_grund)::text FROM abrechnung.angebot WHERE id = %s",
                (aid,)) == '(abgelehnt,"Zu teuer","Mail vom Kunden")'
    berichtigen(s.c, aid, "angenommen", "Kunde nimmt doch")
    assert stand(s.c, aid) == "angenommen"


@pytest.mark.parametrize("von", ["angenommen", "abgelehnt"])
def test_entschiedenes_wird_kein_entwurf_und_nicht_verworfen(s: Sitzung, von: str):
    aid = entwurf(s.c, kunde(s.c))
    senden(s.c, aid)
    entscheiden(s.c, aid, von, "Zu teuer" if von == "abgelehnt" else "")
    for satz in ("UPDATE abrechnung.angebot SET stand = 'entwurf', nummer = NULL, jahr = NULL, laufend = NULL,"
                 " gesendet_am = NULL, gueltig_bis = NULL, empfaenger_name = '', empfaenger_anschrift = '',"
                 " entschieden_am = NULL, absage_grund = '', berichtigung_grund = 'Grund' WHERE id = %s",
                 "UPDATE abrechnung.angebot SET stand = 'entwurf', entschieden_am = NULL, absage_grund = '',"
                 " berichtigung_grund = 'Grund' WHERE id = %s",
                 "UPDATE abrechnung.angebot SET stand = 'verworfen', entschieden_am = NULL, absage_grund = '',"
                 " berichtigung_grund = 'Grund' WHERE id = %s"):
        scheitert(s.c, satz, (aid,), errors.RaiseException)
    assert stand(s.c, aid) == von


# --- Fassung ersetzen und Paket ausblenden ---------------------------------------------------

VERWERFEN: LiteralString = ("INSERT INTO abrechnung.fassung_verworfen (fassung_id, org, ersetzt_durch, verworfen_am)"
                            " VALUES (%s, %s, %s, %s)")
AUSBLENDEN: LiteralString = ("INSERT INTO abrechnung.paket_ausgeblendet (paket_id, org, ausgeblendet_am)"
                             " VALUES (%s, %s, %s)")
NEUE_FASSUNG: LiteralString = ("INSERT INTO abrechnung.fassung (org, gueltig_ab, angelegt_am) VALUES (%s, %s, %s)"
                               " RETURNING id")


def heute(c: psycopg.Connection) -> date:
    """Der deutsche Tag aus der Uhr der Datenbank: an ihm misst sie, ob eine Fassung schon gilt."""
    return eins(c, "SELECT (now() AT TIME ZONE 'Europe/Berlin')::date")


def ersetzen(c: psycopg.Connection, alt: UUID, gueltig_ab: date, org: str = ORG) -> UUID:
    """Legt die ersetzende Fassung an und verwirft `alt` in derselben Transaktion, wie der Speicher."""
    with c.transaction():
        neu = eins(c, NEUE_FASSUNG, (org, gueltig_ab, JETZT))
        c.execute(POSITION, (neu, 1, "beratung", 13000))
        c.execute(VERWERFEN, (alt, org, neu, JETZT))
    return neu


def nicht_verworfen(c: psycopg.Connection, org: str = ORG) -> list[date]:
    return [z[0] for z in c.execute(
        "SELECT gueltig_ab FROM abrechnung.fassung f WHERE org = %s AND NOT EXISTS"
        " (SELECT 1 FROM abrechnung.fassung_verworfen v WHERE v.fassung_id = f.id) ORDER BY gueltig_ab",
        (org,)).fetchall()]


def test_fassung_nach_allen_nicht_verworfenen_und_jeder_tag_einmal(s: Sitzung):
    """Die Pruefung beim Festschreiben: Unter den nicht verworfenen Fassungen einer Organisation kommt
    jeder Tag hoechstens einmal vor, und eine neue beginnt nach allen anderen. Eine verworfene zaehlt
    nicht mit, eine andere Organisation auch nicht."""
    tag = heute(s.c) + timedelta(days=30)
    a = fassung(s.c, gueltig_ab=tag)
    for frueher_oder_gleich in (tag, tag - timedelta(days=1)):
        with pytest.raises(errors.ExclusionViolation) as fehler:
            fassung(s.c, gueltig_ab=frueher_oder_gleich)
        assert fehler.value.diag.constraint_name == "fassung_reihe"
    with pytest.raises(errors.ExclusionViolation):                  # zwei am selben Tag in einer Transaktion
        with s.c.transaction():
            s.c.execute(NEUE_FASSUNG, (ORG, tag + timedelta(days=5), JETZT))
            s.c.execute(NEUE_FASSUNG, (ORG, tag + timedelta(days=5), JETZT))
    assert nicht_verworfen(s.c) == [tag]
    b = ersetzen(s.c, a, tag)                                         # derselbe Tag, A verworfen
    with pytest.raises(errors.ExclusionViolation):
        fassung(s.c, gueltig_ab=tag)
    ersetzen(s.c, b, tag - timedelta(days=3))                         # auch frueher als B
    fassung(s.c, ANDERE_ORG, gueltig_ab=tag - timedelta(days=3))
    assert nicht_verworfen(s.c) == [tag - timedelta(days=3)]
    assert eins(s.c, "SELECT count(*) FROM abrechnung.fassung WHERE org = %s", (ORG,)) == 3


@pytest.mark.parametrize("wer", ["dienst", "verwalter"])
@pytest.mark.parametrize("tage_anderer", [0, 10])
def test_gleicher_tag_aus_zwei_verbindungen(datenbank: tuple[pg.Dsn, pg.Dsn], wer: str,  # noqa: F811
                                            tage_anderer: int):
    """Review Focus 1, an der Datenbank selbst: Zwei Transaktionen legen zugleich eine Fassung an, ohne
    die Sperre des Speichers. Die zuerst festgeschriebene bleibt; die andere scheitert beim
    Festschreiben, obwohl sie ihre Fassung zuerst eingefuegt hat, am selben Tag wie an einem frueheren."""
    dsn = datenbank[1] if wer == "dienst" else datenbank[0]
    with pg.verbinden(dsn) as erste, pg.verbinden(dsn) as zweite:
        for c in (erste, zweite):           # wartete eine auf die andere, scheiterte der Test statt zu haengen
            c.execute("SET lock_timeout = '10s'")
        tag = heute(erste) + timedelta(days=30)
        with pytest.raises(errors.ExclusionViolation):
            with erste.transaction():
                erste.execute(NEUE_FASSUNG, (ORG, tag, JETZT))
                with zweite.transaction():
                    zweite.execute(NEUE_FASSUNG, (ORG, tag + timedelta(days=tage_anderer), JETZT))
        assert nicht_verworfen(erste) == [tag + timedelta(days=tage_anderer)]


SPERRE_DER_ORG: LiteralString = "SELECT pg_advisory_xact_lock(hashtext('abrechnung.fassung'), hashtext(%s))"


def warten_bis(bedingung: Callable[[], bool], sekunden: float = 5.0) -> bool:
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.05)
    return False


@pytest.mark.parametrize("wer", ["dienst", "verwalter"])
@pytest.mark.parametrize("tage_b", [0, 10])
def test_festschreiben_wartet_auf_die_sperre_der_organisation(datenbank: tuple[pg.Dsn, pg.Dsn],  # noqa: F811
                                                              wer: str, tage_b: int):
    """Review Focus 1, die Sperre in der Pruefung beim Festschreiben: B haelt die Sperre der
    Organisation (wie der Speicher) und fuegt eine Fassung ein. Das COMMIT von A, der seine Fassung
    vorher eingefuegt hat, wartet nachweislich auf diese Sperre (pg_locks). Nach Bs COMMIT liest As
    Pruefung neu, sieht Bs Fassung und scheitert mit `fassung_reihe`; B bleibt."""
    dsn = datenbank[1] if wer == "dienst" else datenbank[0]
    with pg.verbinden(dsn) as a, pg.verbinden(dsn) as b:
        for c in (a, b):                    # haengt etwas, scheitert der Test statt zu haengen
            c.execute("SET lock_timeout = '10s'")
        tag = heute(a) + timedelta(days=30)
        a.execute("BEGIN")
        a.execute(NEUE_FASSUNG, (ORG, tag, JETZT))
        b.execute("BEGIN")
        b.execute(SPERRE_DER_ORG, (ORG,))
        b.execute(NEUE_FASSUNG, (ORG, tag + timedelta(days=tage_b), JETZT))
        ergebnis_a: list[psycopg.Error | None] = []

        def a_festschreiben() -> None:
            try:
                a.execute("COMMIT")
            except psycopg.Error as fehler:
                ergebnis_a.append(fehler)
            else:
                ergebnis_a.append(None)

        faden = threading.Thread(target=a_festschreiben)
        faden.start()
        ergebnis_b: psycopg.Error | None = None
        try:
            a_wartet = warten_bis(lambda: eins(
                b, "SELECT count(*) FROM pg_locks WHERE pid = %s AND locktype = 'advisory' AND NOT granted",
                (a.info.backend_pid,)) == 1)
            a_lief_noch = faden.is_alive()
        finally:
            try:
                b.execute("COMMIT")
            except psycopg.Error as fehler:
                ergebnis_b = fehler
            faden.join(15)
        assert not faden.is_alive()
        assert a_wartet and a_lief_noch, f"A wartete nicht auf die Sperre: {ergebnis_a}"
        assert ergebnis_b is None, str(ergebnis_b)
        assert len(ergebnis_a) == 1 and isinstance(ergebnis_a[0], errors.ExclusionViolation), ergebnis_a
        assert ergebnis_a[0].diag.constraint_name == "fassung_reihe"
        assert nicht_verworfen(b) == [tag + timedelta(days=tage_b)]


@pytest.mark.parametrize("stufe", ["REPEATABLE READ", "SERIALIZABLE"])
def test_neue_fassung_nur_in_read_committed(s: Sitzung, stufe: LiteralString):
    """In REPEATABLE READ oder SERIALIZABLE saehe die Pruefung beim Festschreiben nur den Stand vom
    Beginn der Transaktion, nicht die zugleich festgeschriebene Fassung: Darum scheitert dort eine neue
    Fassung beim COMMIT, als Dienst wie als Verwalter, und es bleibt keine zurueck."""
    tag = heute(s.c) + timedelta(days=30)
    with pytest.raises(errors.RaiseException, match="nur in READ COMMITTED"):
        with s.c.transaction():
            s.c.execute(sql.SQL("SET TRANSACTION ISOLATION LEVEL {}").format(sql.SQL(stufe)))
            s.c.execute(NEUE_FASSUNG, (ORG, tag, JETZT))
    assert eins(s.c, "SELECT count(*) FROM abrechnung.fassung") == 0
    fassung(s.c, gueltig_ab=tag)                                      # in READ COMMITTED geht es
    assert nicht_verworfen(s.c) == [tag]


def test_verwerfen_nur_eine_kommende_und_nur_mit_der_ersetzenden(s: Sitzung):
    """Eine Zeile in `fassung_verworfen` entsteht nur fuer eine Fassung, die nach dem deutschen Tag der
    Datenbank beginnt, und nur in der Transaktion, die die ersetzende Fassung anlegt; jede Fassung
    wird hoechstens einmal verworfen, und nur in ihrer eigenen Organisation."""
    h = heute(s.c)
    vorgestern = fassung(s.c, gueltig_ab=h - timedelta(days=2))
    ab_heute = fassung(s.c, gueltig_ab=h)
    morgen = fassung(s.c, gueltig_ab=h + timedelta(days=1))
    for alt in (vorgestern, ab_heute):
        with pytest.raises(errors.RaiseException, match="nur eine Fassung, die noch nicht gilt"):
            ersetzen(s.c, alt, h + timedelta(days=5))
    # Ausserhalb der Transaktion der ersetzenden Fassung: eine aeltere Fassung als Ersatz, auch wenn
    # diese Transaktion selbst gerade eine andere Fassung anlegt.
    scheitert(s.c, VERWERFEN, (morgen, ORG, ab_heute, JETZT), errors.RaiseException)
    with pytest.raises(errors.RaiseException, match="nur in der Transaktion, die die ersetzende Fassung anlegt"):
        with s.c.transaction():
            eins(s.c, NEUE_FASSUNG, (ORG, h + timedelta(days=5), JETZT))
            s.c.execute(VERWERFEN, (morgen, ORG, ab_heute, JETZT))
    with pytest.raises(errors.ForeignKeyViolation):                 # in einer anderen Organisation
        with s.c.transaction():
            neu = eins(s.c, NEUE_FASSUNG, (ORG, h + timedelta(days=5), JETZT))
            s.c.execute(VERWERFEN, (morgen, ANDERE_ORG, neu, JETZT))
    assert eins(s.c, "SELECT count(*) FROM abrechnung.fassung_verworfen") == 0
    ersetzen(s.c, morgen, h + timedelta(days=1))
    with pytest.raises(errors.UniqueViolation):                     # ein zweites Mal
        ersetzen(s.c, morgen, h + timedelta(days=2))
    assert eins(s.c, "SELECT count(*) FROM abrechnung.fassung_verworfen") == 1
    assert nicht_verworfen(s.c) == [h - timedelta(days=2), h, h + timedelta(days=1)]


def test_eine_ersetzende_verwirft_nur_eine_fassung(s: Sitzung):
    """Wie im Kern verwirft eine neue Fassung hoechstens eine: Eine zweite Zeile mit derselben
    ersetzenden Fassung scheitert, auch in deren eigener Transaktion, und nichts bleibt zurueck."""
    h = heute(s.c)
    a = fassung(s.c, gueltig_ab=h + timedelta(days=1))
    c = fassung(s.c, gueltig_ab=h + timedelta(days=2))
    with pytest.raises(errors.UniqueViolation) as fehler:
        with s.c.transaction():
            b = eins(s.c, NEUE_FASSUNG, (ORG, h + timedelta(days=3), JETZT))
            s.c.execute(POSITION, (b, 1, "beratung", 13000))
            s.c.execute(VERWERFEN, (a, ORG, b, JETZT))
            s.c.execute(VERWERFEN, (c, ORG, b, JETZT))
    assert fehler.value.diag.constraint_name == "fassung_verworfen_ersetzt_durch_key"
    assert eins(s.c, "SELECT count(*) FROM abrechnung.fassung_verworfen") == 0
    assert nicht_verworfen(s.c) == [h + timedelta(days=1), h + timedelta(days=2)]


def test_anhaeng_tabellen_unveraenderlich(s: Sitzung):
    """`fassung_verworfen` und `paket_ausgeblendet`: nie aendern, loeschen oder leeren, auch als Verwalter."""
    morgen = fassung(s.c, gueltig_ab=heute(s.c) + timedelta(days=1))
    ersetzen(s.c, morgen, heute(s.c) + timedelta(days=2))
    pid = eins(s.c, "INSERT INTO abrechnung.paket (org, name, angelegt_am) VALUES (%s, 'Start', %s) RETURNING id",
               (ORG, JETZT))
    s.c.execute(AUSBLENDEN, (pid, ORG, JETZT))
    saetze: list[tuple[LiteralString, tuple[Any, ...]]] = [
        ("UPDATE abrechnung.fassung_verworfen SET verworfen_am = verworfen_am + interval '1 day'"
         " WHERE fassung_id = %s", (morgen,)),
        ("DELETE FROM abrechnung.fassung_verworfen WHERE fassung_id = %s", (morgen,)),
        ("TRUNCATE abrechnung.fassung_verworfen", ()),
        ("UPDATE abrechnung.paket_ausgeblendet SET ausgeblendet_am = ausgeblendet_am + interval '1 day'"
         " WHERE paket_id = %s", (pid,)),
        ("DELETE FROM abrechnung.paket_ausgeblendet WHERE paket_id = %s", (pid,)),
        ("TRUNCATE abrechnung.paket_ausgeblendet", ()),
    ]
    for satz, werte in saetze:
        fehler = scheitert(s.c, satz, werte, s.ohne_recht)
        if s.wer == "verwalter":
            assert "hier wird nur angehaengt" in str(fehler), str(fehler)
    assert eins(s.c, "SELECT (SELECT count(*) FROM abrechnung.fassung_verworfen WHERE verworfen_am = %s)"
                     " + (SELECT count(*) FROM abrechnung.paket_ausgeblendet WHERE ausgeblendet_am = %s)",
                (JETZT, JETZT)) == 2


def test_paket_und_seine_zeilen_unveraenderlich(s: Sitzung):
    """Ein Paket aendert sich nie (ausgeblendet wird es in seiner eigenen Tabelle): Paket und Zeilen
    lassen sich nicht aendern, loeschen oder leeren, auch als Verwalter."""
    pid = eins(s.c, "INSERT INTO abrechnung.paket (org, name, angelegt_am) VALUES (%s, 'Start', %s) RETURNING id",
               (ORG, JETZT))
    s.c.execute("INSERT INTO abrechnung.paket_zeile (paket_id, platz, schluessel, menge_hundertstel)"
                " VALUES (%s, 1, 'beratung', 100)", (pid,))
    saetze: list[tuple[LiteralString, tuple[Any, ...]]] = [
        ("UPDATE abrechnung.paket SET name = 'Anders' WHERE id = %s", (pid,)),
        ("UPDATE abrechnung.paket SET name = name WHERE id = %s", (pid,)),
        ("DELETE FROM abrechnung.paket WHERE id = %s", (pid,)),
        ("TRUNCATE abrechnung.paket, abrechnung.paket_zeile, abrechnung.paket_ausgeblendet", ()),
        ("UPDATE abrechnung.paket_zeile SET menge_hundertstel = 200 WHERE paket_id = %s", (pid,)),
        ("DELETE FROM abrechnung.paket_zeile WHERE paket_id = %s", (pid,)),
        ("TRUNCATE abrechnung.paket_zeile", ()),
    ]
    for satz, werte in saetze:
        fehler = scheitert(s.c, satz, werte, s.ohne_recht)
        if s.wer == "verwalter":
            assert "hier wird nur angehaengt" in str(fehler), str(fehler)
    assert s.c.execute("SELECT p.name, z.menge_hundertstel FROM abrechnung.paket p JOIN abrechnung.paket_zeile z"
                       " ON z.paket_id = p.id").fetchall() == [("Start", 100)]


def test_paket_einmal_ausblenden_und_nur_in_seiner_organisation(s: Sitzung):
    pid = eins(s.c, "INSERT INTO abrechnung.paket (org, name, angelegt_am) VALUES (%s, 'Start', %s) RETURNING id",
               (ORG, JETZT))
    scheitert(s.c, AUSBLENDEN, (pid, ANDERE_ORG, JETZT), errors.ForeignKeyViolation)
    scheitert(s.c, AUSBLENDEN, (UUID(int=7), ORG, JETZT), errors.ForeignKeyViolation)
    s.c.execute(AUSBLENDEN, (pid, ORG, JETZT))
    scheitert(s.c, AUSBLENDEN, (pid, ORG, JETZT), errors.UniqueViolation)
    assert eins(s.c, "SELECT count(*) FROM abrechnung.paket_ausgeblendet") == 1


# --- Grenzen des Kerns ----------------------------------------------------------------------

def test_preis_und_menge_in_den_grenzen(s: Sitzung):
    fassung(s.c, positionen=((1, "beratung", 12000), (2, "randpreis_2", 0), (3, "randpreis_3", PREIS_MAX_CENT)))
    for preis in (-1, 10_000_001):
        fassung_scheitert(s.c, ((1, "beratung", 12000), (2, "zu_teuer", preis)), errors.CheckViolation)
    aid = entwurf(s.c, kunde(s.c))
    s.c.execute(ZEILE, (aid, 3, MENGE_MAX, PREIS_MAX_CENT, "Grenze"))
    for menge, preis in [(0, 12000), (MENGE_MAX + 1, 12000), (100, -1), (100, 10_000_001)]:
        scheitert(s.c, ZEILE, (aid, 4, menge, preis, "Grund"), errors.CheckViolation)
    pid = eins(s.c, "INSERT INTO abrechnung.paket (org, name, angelegt_am) VALUES (%s, 'Start', %s) RETURNING id",
               (ORG, JETZT))
    paket_zeile: LiteralString = ("INSERT INTO abrechnung.paket_zeile (paket_id, platz, schluessel, menge_hundertstel)"
                                  " VALUES (%s, %s, 'beratung', %s)")
    s.c.execute(paket_zeile, (pid, 1, 100))
    scheitert(s.c, paket_zeile, (pid, 2, 0), errors.CheckViolation)


def test_texte_schluessel_und_zahl_der_zeilen_in_den_grenzen(s: Sitzung):
    kunde(s.c, name="x" * NAME_MAX)
    for name in ("", "x" * (NAME_MAX + 1)):
        scheitert(s.c, "INSERT INTO abrechnung.kunde (org, rechnungsname, anschrift, mail, kontakt_ref)"
                       " VALUES (%s, %s, '', '', '')", (ORG, name), errors.CheckViolation)
    fassung(s.c, positionen=((1, "beratung", 12000), (2, "b" * 31, 100)))
    for platz, schluessel in [(2, "Beratung"), (3, "b"), (4, "1beratung"), (5, "b" * 32)]:
        fassung_scheitert(s.c, ((1, "beratung", 12000), (platz, schluessel, 100)), errors.CheckViolation)
    fassung_scheitert(s.c, ((1, "beratung", 12000), (51, "platz_zu_weit", 100)), errors.CheckViolation)
    fassung_scheitert(s.c, ((1, "beratung", 12000), (2, "beratung", 100)), errors.UniqueViolation)  # Schluessel doppelt
    aid = entwurf(s.c, kunde(s.c))
    scheitert(s.c, ZEILE, (aid, 51, 100, 12000, ""), errors.CheckViolation)
    for tage in (0, GUELTIG_TAGE_MAX + 1):
        scheitert(s.c, "UPDATE abrechnung.angebot SET gueltig_tage = %s WHERE id = %s", (tage, aid),
                  errors.CheckViolation)


def test_angebot_nur_fuer_einen_kunden_derselben_organisation(s: Sitzung):
    fremder = kunde(s.c, ANDERE_ORG)
    scheitert(s.c, "INSERT INTO abrechnung.angebot (org, kunde_id, stand, gueltig_tage, angelegt_am, angelegt_von_name,"
                   " angelegt_von_art) VALUES (%s, %s, 'entwurf', 30, %s, 'Agent', 'agent')", (ORG, fremder, JETZT),
              errors.ForeignKeyViolation)


# --- Migration 002: Angebot an ein Projekt und Vertrag --------------------------------------

SCHON_EINGESPIELT = "abrechnung 002: schon eingespielt."
DOPPELTE_KONTAKTE = "abrechnung 002: doppelte Sales-Kontakte bei Kunden, bitte zuerst bereinigen."
KUNDE_PASST_NICHT = "abrechnung.vertrag: der Kunde passt nicht zum Angebot."
NEUES_ANGEBOT: LiteralString = (
    "INSERT INTO abrechnung.angebot (org, kunde_id, projekt_ref, kontakt_ref, stand, gueltig_tage, angelegt_am,"
    " angelegt_von_name, angelegt_von_art) VALUES (%s, %s, %s, %s, 'entwurf', 30, %s, 'Agent', 'agent') RETURNING id")
VERTRAG: LiteralString = ("INSERT INTO abrechnung.vertrag (org, angebot_id, kunde_id, unterschrieben_am,"
                          " unterschrieben_von_name, unterschrieben_von_art) VALUES (%s, %s, %s, %s, 'Fenja', %s)"
                          " RETURNING id")


def projekt_entwurf(c: psycopg.Connection, projekt_ref: str = "probe-projekt", kontakt_ref: str = "",
                    org: str = ORG) -> UUID:
    """Ein Entwurf an ein Projekt, ohne Kunden, mit einer Zeile."""
    aid = eins(c, NEUES_ANGEBOT, (org, None, projekt_ref, kontakt_ref, JETZT))
    c.execute(ZEILE, (aid, 1, 150, 12000, ""))
    return aid


def angenommen(c: psycopg.Connection, kunde_id: UUID, laufend: int = 1) -> UUID:
    aid = entwurf(c, kunde_id)
    senden(c, aid, laufend)
    entscheiden(c, aid, "angenommen")
    return aid


def vertrag(c: psycopg.Connection, aid: UUID, kunde_id: UUID, org: str = ORG) -> UUID:
    return eins(c, VERTRAG, (org, aid, kunde_id, JETZT, "mensch"))


def schema_bild(c: psycopg.Connection) -> dict[str, list[tuple[Any, ...]]]:
    """Alles, was 002 und sein Rueckweg anfassen: Spalten, Pruefungen und Schluessel, Indizes, Trigger,
    Funktionen samt Text, Rechte an Tabellen, Folgen und Funktionen."""
    return {
        "spalten": c.execute(
            "SELECT table_name::text, column_name::text, ordinal_position, data_type::text, is_nullable::text,"
            " column_default::text, is_identity::text FROM information_schema.columns"
            " WHERE table_schema = 'abrechnung' ORDER BY 1, 3").fetchall(),
        "pruefungen": c.execute(
            "SELECT conrelid::regclass::text, conname::text, pg_get_constraintdef(oid) FROM pg_constraint"
            " WHERE connamespace = 'abrechnung'::regnamespace ORDER BY 1, 2").fetchall(),
        "indizes": c.execute("SELECT indexname::text, indexdef FROM pg_indexes WHERE schemaname = 'abrechnung'"
                             " ORDER BY 1").fetchall(),
        "trigger": c.execute(
            "SELECT tgrelid::regclass::text, tgname::text, pg_get_triggerdef(oid) FROM pg_trigger"
            " WHERE NOT tgisinternal AND tgrelid IN (SELECT oid FROM pg_class"
            " WHERE relnamespace = 'abrechnung'::regnamespace) ORDER BY 1, 2").fetchall(),
        "funktionen": c.execute(
            "SELECT proname::text, pg_get_functiondef(oid), proacl::text FROM pg_proc"
            " WHERE pronamespace = 'abrechnung'::regnamespace ORDER BY 1").fetchall(),
        "rechte": c.execute("SELECT relname::text, relkind::text, relacl::text FROM pg_class"
                            " WHERE relnamespace = 'abrechnung'::regnamespace ORDER BY 1").fetchall(),
    }


def einspielen_scheitert(dsn: str, datei: Path, meldung: str) -> None:
    """Die Datei bricht mit genau dieser Meldung ab; ihre Transaktion endet ohne Wirkung."""
    with pytest.raises(errors.RaiseException) as gefangen:
        pg.einspielen(dsn, datei)
    assert gefangen.value.diag.message_primary == meldung


# Was 002 an Tabellen aus 001 anfuegt; ohne diese Spalten sieht jede Zeile aus wie vorher.
NEU_IN_002 = {"kunde": ["steuernummer"], "angebot": ["projekt_ref", "kontakt_ref"]}


def daten_bild(c: psycopg.Connection, ohne: dict[str, list[str]] | None = None) -> dict[str, list[Any]]:
    """Je Tabelle aus 001 alle Zeilen als JSON, sortiert, ohne die Spalten aus `ohne`."""
    return {name: [z[0] for z in c.execute(
        sql.SQL("SELECT to_jsonb(t) - %s::text[] FROM abrechnung.{} t ORDER BY 1").format(sql.Identifier(name)),
        ((ohne or {}).get(name, []),)).fetchall()] for name in TABELLEN if name != "vertrag"}


def test_002_auf_datenbank_mit_daten(vorlage: pg.Vorlage):  # noqa: F811
    """Eine Datenbank, die mit 001 schon gearbeitet hat, nimmt 002 an. Jede Zeile bleibt, wie sie war,
    die alten Angebote zeigen auf kein Projekt, kein Kunde hat eine Steuernummer, und der Speicher
    liest alles. Angelegt wird mit SQL so, wie der Speicher vor 002 schrieb; der heutige Speicher
    liest auch die Spalten aus 004 und braucht darum danach 003 und 004."""
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL) as (verwalter, dienst):
        with pg.verbinden(dienst) as c:
            fassung(c)
            with c.transaction():
                paket = eins(c, "INSERT INTO abrechnung.paket (org, name, angelegt_am) VALUES (%s, 'Start', %s)"
                                " RETURNING id", (ORG, JETZT))
                c.execute("INSERT INTO abrechnung.paket_zeile (paket_id, platz, schluessel, menge_hundertstel)"
                          " VALUES (%s, 1, 'beratung', 100)", (paket,))
            k = kunde(c, kontakt_ref="kontakt-1")
            kunde(c, name="Zweite GmbH")
            kunde(c, name="Dritte GmbH")                       # leer darf doppelt sein
            kunde(c, ANDERE_ORG, kontakt_ref="kontakt-1")       # andere Organisation
            gesendet, angenommen_ = entwurf(c, k), entwurf(c, k)
            senden(c, gesendet, 1)
            senden(c, angenommen_, 2)
            entscheiden(c, angenommen_, "angenommen")
            c.execute("INSERT INTO abrechnung.verlauf (org, zeit, urheber_name, urheber_art, urheber_kennung, art,"
                      " bezug, alt, neu) VALUES (%s, %s, 'Fenja', 'mensch', '', 'angebot_entschieden', %s,"
                      " 'gesendet', 'angenommen')", (ORG, JETZT, angenommen_.hex))
            vorher = daten_bild(c)
        assert [len(vorher[name]) for name in ("fassung", "paket", "kunde", "angebot", "angebot_zeile", "verlauf")] == [
            1, 1, 4, 2, 4, 1]

        pg.einspielen(verwalter, pg.SCHEMA_002_SQL)

        with pg.verbinden(verwalter) as c:
            assert daten_bild(c, NEU_IN_002) == vorher
            assert c.execute("SELECT projekt_ref, kontakt_ref, kunde_id IS NOT NULL FROM abrechnung.angebot"
                             ).fetchall() == [("", "", True)] * 2
            assert c.execute("SELECT DISTINCT steuernummer FROM abrechnung.kunde").fetchall() == [("",)]
        pg.einspielen(verwalter, pg.SCHEMA_003_SQL, pg.SCHEMA_004_SQL)
        with pool_fuer(dienst) as pool:
            sp = PgSpeicher(pool)
            assert sorted((a.stand, a.kunde_id, a.projekt_ref, a.kontakt_ref, len(a.zeilen)) for a in sp.angebote(ORG)) == [
                ("angenommen", k.hex, "", "", 2), ("gesendet", k.hex, "", "", 2)]
            assert [a.aussteller for a in sp.angebote(ORG)] == [None, None]
            assert [(x.rechnungsname, x.kontakt_ref, x.steuernummer) for x in sp.kunden(ORG)] == [
                ("Beispiel GmbH", "kontakt-1", ""), ("Dritte GmbH", "", ""), ("Zweite GmbH", "", "")]
            assert [(x.kontakt_ref, x.steuernummer) for x in sp.kunden(ANDERE_ORG)] == [("kontakt-1", "")]
            assert [len(sp.fassungen(ORG)), len(sp.pakete(ORG)), len(sp.verlauf(ORG, 500))] == [1, 1, 1]


def test_002_zweimal_bricht_ab(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    verwalter = datenbank[0]
    with pg.verbinden(verwalter) as c:
        vorher = schema_bild(c)
    einspielen_scheitert(verwalter, pg.SCHEMA_002_SQL, SCHON_EINGESPIELT)
    with pg.verbinden(verwalter) as c:
        assert schema_bild(c) == vorher


def test_002_doppelte_kontakte_brechen_ab(vorlage: pg.Vorlage):  # noqa: F811
    """Zwei Kunden einer Organisation mit demselben Sales-Kontakt: 002 aendert nichts. Nach dem
    Bereinigen nimmt dieselbe Datenbank 002 an."""
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL) as (verwalter, _):
        with pg.verbinden(verwalter) as c:
            kunde(c, kontakt_ref="kontakt-1")
            doppelt = kunde(c, name="Zweite GmbH", kontakt_ref="kontakt-1")
            kunde(c, ANDERE_ORG, kontakt_ref="kontakt-1")
            vorher = schema_bild(c)
        einspielen_scheitert(verwalter, pg.SCHEMA_002_SQL, DOPPELTE_KONTAKTE)
        with pg.verbinden(verwalter) as c:
            assert schema_bild(c) == vorher
            assert eins(c, "SELECT count(*) FROM abrechnung.kunde") == 3
            c.execute("DELETE FROM abrechnung.kunde WHERE id = %s", (doppelt,))
        pg.einspielen(verwalter, pg.SCHEMA_002_SQL)
        with pg.verbinden(verwalter) as c:
            assert eins(c, "SELECT count(*) FROM abrechnung.kunde WHERE steuernummer = ''") == 2


def test_angebot_braucht_kunde_oder_projekt(s: Sitzung):
    k = kunde(s.c)
    for kunde_id, projekt, kontakt in [(k, "probe-projekt", ""), (None, "", ""), (k, "", "kontakt-1"),
                                       (None, "", "kontakt-1")]:
        fehler = scheitert(s.c, NEUES_ANGEBOT, (ORG, kunde_id, projekt, kontakt, JETZT), errors.CheckViolation)
        assert fehler.diag.constraint_name == "angebot_empfaenger", (kunde_id, projekt, kontakt)
    for projekt in ("Gross_Buchstaben", "-vorne", "mit leer", "umlaut-ä", "a" * 81):
        fehler = scheitert(s.c, NEUES_ANGEBOT, (ORG, None, projekt, "", JETZT), errors.CheckViolation)
        assert fehler.diag.constraint_name == "angebot_projekt_ref_check", projekt
    fehler = scheitert(s.c, NEUES_ANGEBOT, (ORG, None, "probe-projekt", "k" * 101, JETZT), errors.CheckViolation)
    assert fehler.diag.constraint_name == "angebot_kontakt_ref_check"
    assert eins(s.c, "SELECT count(*) FROM abrechnung.angebot") == 0

    projekt_entwurf(s.c, "a" * 80)
    projekt_entwurf(s.c, "0-probe")
    aid = projekt_entwurf(s.c, "probe-projekt", "k" * 100)
    # Ein Entwurf wechselt zwischen Kunde und Projekt, solange er Entwurf ist.
    s.c.execute("UPDATE abrechnung.angebot SET kunde_id = %s, projekt_ref = '', kontakt_ref = '' WHERE id = %s",
                (k, aid))
    s.c.execute("UPDATE abrechnung.angebot SET kunde_id = NULL, projekt_ref = 'probe-projekt',"
                " kontakt_ref = 'kontakt-1' WHERE id = %s", (aid,))
    assert eins(s.c, "SELECT (kunde_id, projekt_ref, kontakt_ref)::text FROM abrechnung.angebot WHERE id = %s",
                (aid,)) == "(,probe-projekt,kontakt-1)"
    # Gesendet steht das Projekt so fest wie sonst der Kunde.
    senden(s.c, aid)
    for satz in ("UPDATE abrechnung.angebot SET projekt_ref = 'anderes-projekt' WHERE id = %s",
                 "UPDATE abrechnung.angebot SET kontakt_ref = 'kontakt-2' WHERE id = %s"):
        scheitert(s.c, satz, (aid,), errors.RaiseException)


def test_vertrag_nur_zu_angenommenem(s: Sitzung):
    k = kunde(s.c)
    aid = entwurf(s.c, k)
    scheitert(s.c, VERTRAG, (ORG, aid, k, JETZT, "mensch"), errors.RaiseException)      # Entwurf
    senden(s.c, aid)
    fehler = scheitert(s.c, VERTRAG, (ORG, aid, k, JETZT, "mensch"), errors.RaiseException)
    assert fehler.diag.message_primary == "abrechnung.vertrag: nur zu einem angenommenen Angebot (Stand gesendet)."
    abgelehnt = entwurf(s.c, k)
    senden(s.c, abgelehnt, laufend=2)
    entscheiden(s.c, abgelehnt, "abgelehnt", "Zu teuer")
    scheitert(s.c, VERTRAG, (ORG, abgelehnt, k, JETZT, "mensch"), errors.RaiseException)
    entscheiden(s.c, aid, "angenommen")
    # Nur ein Mensch unterschreibt; Angebot und Kunde gehoeren zur Organisation des Vertrags.
    scheitert(s.c, VERTRAG, (ORG, aid, k, JETZT, "agent"), errors.CheckViolation)
    scheitert(s.c, VERTRAG, (ANDERE_ORG, aid, kunde(s.c, ANDERE_ORG), JETZT, "mensch"), errors.RaiseException)
    fehler = scheitert(s.c, VERTRAG, (ORG, aid, kunde(s.c, ANDERE_ORG), JETZT, "mensch"), errors.RaiseException)
    assert fehler.diag.message_primary == KUNDE_PASST_NICHT
    assert eins(s.c, "SELECT count(*) FROM abrechnung.vertrag") == 0
    vid = vertrag(s.c, aid, k)
    fehler = scheitert(s.c, VERTRAG, (ORG, aid, k, JETZT, "mensch"), errors.UniqueViolation)  # einer je Angebot
    assert fehler.diag.constraint_name == "vertrag_angebot_id_key"
    assert eins(s.c, "SELECT (id, kunde_id, unterschrieben_von_art)::text FROM abrechnung.vertrag") == (
        f"({vid},{k},mensch)")


def projekt_angenommen(c: psycopg.Connection, kontakt_ref: str, laufend: int = 1) -> UUID:
    aid = projekt_entwurf(c, kontakt_ref=kontakt_ref)
    senden(c, aid, laufend)
    entscheiden(c, aid, "angenommen")
    return aid


def vertraege(c: psycopg.Connection) -> list[tuple[UUID, UUID]]:
    """Je Vertrag Angebot und Kunde, sortiert."""
    return sorted((z[0], z[1]) for z in c.execute("SELECT angebot_id, kunde_id FROM abrechnung.vertrag").fetchall())


def test_vertrag_nur_fuer_den_kunden_des_angebots(s: Sitzung):
    """Ein Angebot an einen Kunden: nur dieser Kunde. Ein Angebot an ein Projekt: ein Kunde der Organisation
    mit demselben Sales-Kontakt wie das Angebot, ohne Kontakt also einer ohne Kontakt."""
    k, anderer = kunde(s.c, kontakt_ref="k-1"), kunde(s.c, name="Zweite GmbH")
    an_kunde = angenommen(s.c, k, laufend=1)
    fehler = scheitert(s.c, VERTRAG, (ORG, an_kunde, anderer, JETZT, "mensch"), errors.RaiseException)
    assert fehler.diag.message_primary == KUNDE_PASST_NICHT

    mit_kontakt = projekt_angenommen(s.c, "k-1", laufend=2)
    ohne_kontakt = projekt_angenommen(s.c, "", laufend=3)
    k2 = kunde(s.c, name="Dritte GmbH", kontakt_ref="k-2")
    for aid, falsch in [(mit_kontakt, anderer), (mit_kontakt, k2), (ohne_kontakt, k), (ohne_kontakt, k2)]:
        fehler = scheitert(s.c, VERTRAG, (ORG, aid, falsch, JETZT, "mensch"), errors.RaiseException)
        assert fehler.diag.message_primary == KUNDE_PASST_NICHT
    assert eins(s.c, "SELECT count(*) FROM abrechnung.vertrag") == 0

    vertrag(s.c, an_kunde, k)
    vertrag(s.c, mit_kontakt, k)            # derselbe Sales-Kontakt
    vertrag(s.c, ohne_kontakt, anderer)     # beide ohne Kontakt
    assert vertraege(s.c) == sorted([(an_kunde, k), (mit_kontakt, k), (ohne_kontakt, anderer)])


def test_vertrag_unveraenderlich(s: Sitzung):
    """Bis auf die Weitergabe (003, siehe `test_vertrag_nur_weitergabe_aenderbar`) aendert sich ein
    Vertrag nicht."""
    k, anderer = kunde(s.c), kunde(s.c, name="Zweite GmbH")
    aid = angenommen(s.c, k)
    vid = vertrag(s.c, aid, k)
    for satz, werte, meldung in [
        ("UPDATE abrechnung.vertrag SET kunde_id = %s WHERE id = %s", (anderer, vid), NUR_WEITERGABE),
        ("UPDATE abrechnung.vertrag SET unterschrieben_von_name = 'Jemand' WHERE id = %s", (vid,), NUR_WEITERGABE),
        ("DELETE FROM abrechnung.vertrag WHERE id = %s", (vid,), "ist gesperrt"),
        ("TRUNCATE abrechnung.vertrag", (), "ist gesperrt"),
    ]:
        fehler = scheitert(s.c, satz, werte, s.ohne_recht)
        if s.wer == "verwalter":
            assert str(fehler).startswith("abrechnung.vertrag: ") and meldung in str(fehler), str(fehler)
    assert eins(s.c, "SELECT (id, kunde_id, unterschrieben_von_name)::text FROM abrechnung.vertrag") == (
        f"({vid},{k},Fenja)")


def test_angebot_mit_vertrag_gesperrt(s: Sitzung):
    k, anderer = kunde(s.c), kunde(s.c, name="Zweite GmbH")
    ohne, mit = angenommen(s.c, k, laufend=1), angenommen(s.c, k, laufend=2)
    vertrag(s.c, mit, k)
    for nach, absage in [("gesendet", ""), ("abgelehnt", "Mail vom Kunden")]:
        fehler = scheitert(s.c, BERICHTIGEN, (nach, None if nach == "gesendet" else JETZT, absage, "Mail vom Kunden",
                                              mit), errors.RaiseException)
        assert fehler.diag.message_primary == "abrechnung.angebot: zu diesem Angebot gibt es einen Vertrag."
    gesperrtes_angebot_bleibt(s, mit, anderer)
    assert stand(s.c, mit) == "angenommen"
    berichtigen(s.c, ohne, "gesendet")
    assert stand(s.c, ohne) == "gesendet"


def test_kunde_kontakt_eindeutig(s: Sitzung):
    kunde(s.c, kontakt_ref="kontakt-1")
    fehler = scheitert(s.c, KUNDE, (ORG, "Zweite GmbH", "kontakt-1"), errors.UniqueViolation)
    assert fehler.diag.constraint_name == "kunde_org_kontakt"
    kunde(s.c, ANDERE_ORG, kontakt_ref="kontakt-1")
    kunde(s.c), kunde(s.c)                                     # ohne Sales-Kontakt beliebig oft
    zweiter = kunde(s.c, kontakt_ref="kontakt-2")
    scheitert(s.c, "UPDATE abrechnung.kunde SET kontakt_ref = 'kontakt-1' WHERE id = %s", (zweiter,),
              errors.UniqueViolation)
    assert eins(s.c, "SELECT count(*) FROM abrechnung.kunde") == 5
    # Die Steuernummer haelt die Grenze des Kerns.
    s.c.execute("UPDATE abrechnung.kunde SET steuernummer = %s WHERE id = %s", ("1" * 50, zweiter))
    fehler = scheitert(s.c, "UPDATE abrechnung.kunde SET steuernummer = %s WHERE id = %s", ("1" * 51, zweiter),
                       errors.CheckViolation)
    assert fehler.diag.constraint_name == "kunde_steuernummer_check"


def test_rueckweg_002(vorlage: pg.Vorlage):  # noqa: F811
    """Ohne Vertrag, Projekt-Angebot und Steuernummer fuehrt der Rueckweg genau auf den Stand von 001
    zurueck. Die Daten aus der Zeit von 001 bleiben. Davor kommen die Rueckwege von 004 und 003."""
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL) as (nur_001, _):
        with pg.verbinden(nur_001) as c:
            bild_001 = schema_bild(c)
    with pg.datenbank_mit(vorlage, *pg.SCHEMA_DATEIEN) as (verwalter, _):
        with pg.verbinden(verwalter) as c:
            k = kunde(c, kontakt_ref="kontakt-1")
            aid = angenommen(c, k)
            assert schema_bild(c) != bild_001
        pg.einspielen(verwalter, pg.RUECKWEG_004_SQL, pg.RUECKWEG_003_SQL, pg.RUECKWEG_002_SQL)
        with pg.verbinden(verwalter) as c:
            bild = schema_bild(c)
            assert bild["spalten"] == bild_001["spalten"]
            assert bild["funktionen"] == bild_001["funktionen"]           # angebot_sperre wieder wie in 001
            assert bild == bild_001
            assert eins(c, "SELECT (id, kunde_id, stand)::text FROM abrechnung.angebot") == f"({aid},{k},angenommen)"


@pytest.mark.parametrize("was, meldung", [
    ("vertrag", "abrechnung 002 zurueck: verweigert, es gibt Vertraege."),
    ("projekt", "abrechnung 002 zurueck: verweigert, es gibt Angebote an ein Projekt."),
    ("steuernummer", "abrechnung 002 zurueck: verweigert, es gibt Kunden mit Steuernummer."),
])
def test_rueckweg_002_weigert_sich(datenbank: tuple[pg.Dsn, pg.Dsn], was: str, meldung: str):  # noqa: F811
    verwalter = datenbank[0]

    def daten(c: psycopg.Connection) -> Any:
        return c.execute("SELECT 'vertrag', id::text, '' FROM abrechnung.vertrag"
                         " UNION ALL SELECT 'angebot', id::text, projekt_ref FROM abrechnung.angebot"
                         " UNION ALL SELECT 'kunde', id::text, steuernummer FROM abrechnung.kunde ORDER BY 1, 2"
                         ).fetchall()

    pg.einspielen(verwalter, pg.RUECKWEG_004_SQL, pg.RUECKWEG_003_SQL)      # die Vorlage hat auch 003 und 004
    with pg.verbinden(verwalter) as c:
        k = kunde(c)
        if was == "vertrag":
            vertrag(c, angenommen(c, k), k)
        elif was == "projekt":
            projekt_entwurf(c)
        else:
            c.execute("UPDATE abrechnung.kunde SET steuernummer = 'probe-nummer' WHERE id = %s", (k,))
        vorher = (schema_bild(c), daten(c))
    einspielen_scheitert(verwalter, pg.RUECKWEG_002_SQL, meldung)
    with pg.verbinden(verwalter) as c:
        assert (schema_bild(c), daten(c)) == vorher


# --- Migration 003: Weitergabe des Vertrags ---------------------------------------------------

SCHON_EINGESPIELT_003 = "abrechnung 003: schon eingespielt."
OHNE_002 = "abrechnung 003: zuerst 002 einspielen."
NUR_WEITERGABE = "abrechnung.vertrag: nur die Weitergabe laesst sich eintragen, und nur einmal."
ERST_RUECKWEG_003 = "abrechnung 002 zurueck: zuerst den Rueckweg 003 einspielen."
WEITERGABE_SPALTEN = ("weitergegeben_am", "weitergabe_abgelehnt_am", "weitergabe_abgelehnt_grund")
WEITERGEBEN: LiteralString = ("UPDATE abrechnung.vertrag SET weitergegeben_am = unterschrieben_am + interval '1 minute'"
                              " WHERE id = %s")
ABLEHNEN: LiteralString = ("UPDATE abrechnung.vertrag SET weitergabe_abgelehnt_am = unterschrieben_am"
                           " + interval '2 minutes', weitergabe_abgelehnt_grund = %s WHERE id = %s")
MENSCH = Urheber("Fenja", "mensch")
T_SPEICHER = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def weitergabe(c: psycopg.Connection, vid: UUID) -> tuple[bool, bool, str | None]:
    """Ob weitergegeben, ob abgelehnt, und der Grund der Ablehnung."""
    zeile = c.execute("SELECT weitergegeben_am IS NOT NULL, weitergabe_abgelehnt_am IS NOT NULL,"
                      " weitergabe_abgelehnt_grund FROM abrechnung.vertrag WHERE id = %s", (vid,)).fetchone()
    assert zeile is not None
    return (zeile[0], zeile[1], zeile[2])


def test_003_auf_datenbank_mit_vertrag(vorlage: pg.Vorlage):  # noqa: F811
    """Eine Datenbank mit 001 und 002 und einem Vertrag zu einem Projekt-Angebot nimmt 003 an. Die
    Weitergabe ist danach leer; der Speicher liest den Vertrag und kann ihn weitergeben. Der Speicher
    dieses Stands liest die Spalten aus 003 und 004 und braucht sie darum: Angebot und Vertrag legt hier das
    SQL von 002 an, wie sie der Speicher davor angelegt hat, und nach 003 kommt 004."""
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL, pg.SCHEMA_002_SQL) as (verwalter, dienst):
        with pg.verbinden(dienst) as c:
            fassung(c)
            aid = eins(c, "INSERT INTO abrechnung.angebot (org, projekt_ref, kontakt_ref, stand, gueltig_tage,"
                          " angelegt_am, angelegt_von_name, angelegt_von_art) VALUES (%s, 'probe-projekt', 'kontakt-1',"
                          " 'entwurf', 30, %s, 'Fenja', 'mensch') RETURNING id", (ORG, JETZT))
            c.execute(ZEILE, (aid, 1, 100, 12000, ""))
            senden(c, aid)
            entscheiden(c, aid, "angenommen")
            k = kunde(c, kontakt_ref="kontakt-1")
            vid = vertrag(c, aid, k)

        pg.einspielen(verwalter, pg.SCHEMA_003_SQL)

        with pg.verbinden(verwalter) as c:
            assert c.execute("SELECT weitergegeben_am, weitergabe_abgelehnt_am, weitergabe_abgelehnt_grund"
                             " FROM abrechnung.vertrag").fetchall() == [(None, None, None)]
        pg.einspielen(verwalter, pg.SCHEMA_004_SQL)
        with pool_fuer(dienst) as pool:
            sp = PgSpeicher(pool)
            [v] = sp.vertraege(ORG)
            assert (v.id, v.angebot_id, v.kunde_id, v.unterschrieben_am, v.unterschrieben_von) == (
                vid.hex, aid.hex, k.hex, JETZT, MENSCH)
            assert (v.weitergegeben_am, v.weitergabe_abgelehnt_am, v.weitergabe_abgelehnt_grund) == (None, None, None)
            assert sp.vertrag_weitergegeben(ORG, v.id, MENSCH, T_SPEICHER).weitergegeben_am == T_SPEICHER


def test_003_zweimal_bricht_ab(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    verwalter = datenbank[0]
    with pg.verbinden(verwalter) as c:
        vorher = schema_bild(c)
    einspielen_scheitert(verwalter, pg.SCHEMA_003_SQL, SCHON_EINGESPIELT_003)
    with pg.verbinden(verwalter) as c:
        assert schema_bild(c) == vorher


def test_003_ohne_002_bricht_ab(vorlage: pg.Vorlage):  # noqa: F811
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL) as (verwalter, _):
        with pg.verbinden(verwalter) as c:
            vorher = schema_bild(c)
        einspielen_scheitert(verwalter, pg.SCHEMA_003_SQL, OHNE_002)
        with pg.verbinden(verwalter) as c:
            assert schema_bild(c) == vorher


def test_vertrag_nur_weitergabe_aenderbar(s: Sitzung):
    """Eingetragen wird genau ein Ausgang der Weitergabe, und nur einmal: weitergegeben oder abgelehnt
    (mit Grund). Danach aendert sich nichts mehr, auch kein Zuruecksetzen; alles andere am Vertrag
    bleibt gesperrt."""
    k = kunde(s.c)
    weiter = vertrag(s.c, angenommen(s.c, k, 1), k)
    abgelehnt = vertrag(s.c, angenommen(s.c, k, 2), k)
    offen = vertrag(s.c, angenommen(s.c, k, 3), k)

    s.c.execute(WEITERGEBEN, (weiter,))
    s.c.execute(ABLEHNEN, ("x", abgelehnt))

    # Ein Ausgang gilt einmal und endgueltig.
    for satz, werte in [
        (WEITERGEBEN, (weiter,)),
        ("UPDATE abrechnung.vertrag SET weitergegeben_am = weitergegeben_am + interval '1 minute' WHERE id = %s",
         (weiter,)),
        ("UPDATE abrechnung.vertrag SET weitergegeben_am = NULL WHERE id = %s", (weiter,)),
        (ABLEHNEN, ("x", abgelehnt)),
        (ABLEHNEN, ("y", abgelehnt)),
        ("UPDATE abrechnung.vertrag SET weitergabe_abgelehnt_grund = 'y' WHERE id = %s", (abgelehnt,)),
        ("UPDATE abrechnung.vertrag SET weitergabe_abgelehnt_am = NULL, weitergabe_abgelehnt_grund = NULL"
         " WHERE id = %s", (abgelehnt,)),
        ("UPDATE abrechnung.vertrag SET weitergabe_abgelehnt_am = NULL, weitergabe_abgelehnt_grund = NULL,"
         " weitergegeben_am = unterschrieben_am WHERE id = %s", (abgelehnt,)),
    ]:
        fehler = scheitert(s.c, satz, werte, errors.RaiseException)
        assert fehler.diag.message_primary == NUR_WEITERGABE, satz

    # Alles andere am Vertrag bleibt gesperrt; dem Dienst fehlt schon das Recht.
    for satz, werte in [("UPDATE abrechnung.vertrag SET kunde_id = kunde_id WHERE id = %s", (offen,)),
                        ("UPDATE abrechnung.vertrag SET unterschrieben_am = unterschrieben_am - interval '1 day'"
                         " WHERE id = %s", (offen,)),
                        ("DELETE FROM abrechnung.vertrag WHERE id = %s", (weiter,)),
                        ("TRUNCATE abrechnung.vertrag", ())]:
        fehler = scheitert(s.c, satz, werte, s.ohne_recht)
        if s.wer == "verwalter" and satz.startswith("UPDATE"):
            assert fehler.diag.message_primary == NUR_WEITERGABE, satz
    # Ohne Aenderung an der Weitergabe ist es kein Eintragen (auch nicht fuer den Dienst).
    fehler = scheitert(s.c, "UPDATE abrechnung.vertrag SET weitergegeben_am = weitergegeben_am WHERE id = %s",
                       (offen,), errors.RaiseException)
    assert fehler.diag.message_primary == NUR_WEITERGABE

    # Die Pruefungen: nach der Unterschrift, Zeitpunkt und Grund zusammen, nie beide Ausgaenge.
    for satz, werte, pruefung in [
        ("UPDATE abrechnung.vertrag SET weitergegeben_am = unterschrieben_am - interval '1 minute' WHERE id = %s",
         (offen,), "vertrag_weitergabe_nach_unterschrift"),
        ("UPDATE abrechnung.vertrag SET weitergabe_abgelehnt_am = unterschrieben_am - interval '1 minute',"
         " weitergabe_abgelehnt_grund = 'x' WHERE id = %s", (offen,), "vertrag_abgelehnt_nach_unterschrift"),
        ("UPDATE abrechnung.vertrag SET weitergabe_abgelehnt_am = unterschrieben_am WHERE id = %s", (offen,),
         "vertrag_abgelehnt_mit_grund"),
        ("UPDATE abrechnung.vertrag SET weitergabe_abgelehnt_grund = 'x' WHERE id = %s", (offen,),
         "vertrag_abgelehnt_mit_grund"),
        (WEITERGEBEN, (abgelehnt,), "vertrag_ein_ausgang"),
        (ABLEHNEN, ("x", weiter), "vertrag_ein_ausgang"),
        ("UPDATE abrechnung.vertrag SET weitergegeben_am = unterschrieben_am,"
         " weitergabe_abgelehnt_am = unterschrieben_am, weitergabe_abgelehnt_grund = 'x' WHERE id = %s", (offen,),
         "vertrag_ein_ausgang"),
    ]:
        fehler = scheitert(s.c, satz, werte, errors.CheckViolation)
        assert fehler.diag.constraint_name == pruefung, satz

    assert [weitergabe(s.c, v) for v in (weiter, abgelehnt, offen)] == [
        (True, False, None), (False, True, "x"), (False, False, None)]
    assert eins(s.c, "SELECT count(*) FROM abrechnung.vertrag") == 3
    # Der offene nimmt seinen Ausgang noch an.
    s.c.execute(WEITERGEBEN, (offen,))
    assert weitergabe(s.c, offen) == (True, False, None)


def sperre_ohne_schon_gesetzt() -> bytes:
    """Die Sperre `vertrag_weitergabe_sperre` aus 003 ohne ihren Zweig „schon gesetzt“ (ein eingetragener
    Ausgang aendert sich): Was sie dann durchlaesst, hielt nur dieser Zweig auf."""
    [funktion] = re.findall(r"CREATE FUNCTION abrechnung\.vertrag_weitergabe_sperre\(\).*?\n\$\$;",
                            pg.SCHEMA_003_SQL.read_text(encoding="utf-8"), flags=re.S)
    ohne, anzahl = re.subn(r"IF \(OLD\.weitergegeben_am IS NOT NULL.*?\)\)\n\s+OR \(NEW\.weitergegeben_am,",
                           "IF (NEW.weitergegeben_am,", funktion, flags=re.S)
    assert anzahl == 1 and "OLD.weitergegeben_am IS NOT NULL" not in ohne
    assert "OLD.weitergabe_abgelehnt_am IS NOT NULL" not in ohne and "to_jsonb(NEW)" in ohne
    return ohne.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1).encode()


def test_zweites_setzen_scheitert_am_zweig_schon_gesetzt(als_verwalter: psycopg.Connection):
    """Ein zweites Setzen mit anderem Wert, nur in den Spalten der Weitergabe: Es ist kein wertgleiches
    UPDATE und aendert keine fremde Spalte, also haelt es nur der Zweig „schon gesetzt“ auf. Das zeigt die
    Gegenprobe: Ohne diesen Zweig (in einer zurueckgerollten Transaktion) geht jeder Fall durch. Dazu der
    Fall, in dem sich nur `weitergabe_abgelehnt_am` aendert."""
    c = als_verwalter
    k = kunde(c)
    weiter = vertrag(c, angenommen(c, k, 1), k)
    abgelehnt = vertrag(c, angenommen(c, k, 2), k)
    c.execute(WEITERGEBEN, (weiter,))
    c.execute(ABLEHNEN, ("x", abgelehnt))
    vorher = [weitergabe(c, v) for v in (weiter, abgelehnt)]
    stand: LiteralString = ("SELECT weitergegeben_am, weitergabe_abgelehnt_am, weitergabe_abgelehnt_grund"
                            " FROM abrechnung.vertrag ORDER BY folge")
    genau_vorher = c.execute(stand).fetchall()
    # Jeder Fall aendert einen Wert gegenueber dem Stand davor, auch nacheinander in der Gegenprobe.
    faelle: list[tuple[LiteralString, tuple[Any, ...]]] = [
        ("UPDATE abrechnung.vertrag SET weitergegeben_am = unterschrieben_am + interval '5 minutes' WHERE id = %s",
         (weiter,)),
        ("UPDATE abrechnung.vertrag SET weitergabe_abgelehnt_am = weitergabe_abgelehnt_am + interval '1 minute'"
         " WHERE id = %s", (abgelehnt,)),
        ("UPDATE abrechnung.vertrag SET weitergabe_abgelehnt_grund = 'y' WHERE id = %s", (abgelehnt,)),
        ("UPDATE abrechnung.vertrag SET weitergabe_abgelehnt_am = unterschrieben_am + interval '5 minutes',"
         " weitergabe_abgelehnt_grund = 'z' WHERE id = %s", (abgelehnt,)),
    ]
    for satz, werte in faelle:
        fehler = scheitert(c, satz, werte, errors.RaiseException)
        assert fehler.diag.message_primary == NUR_WEITERGABE, satz
    assert c.execute(stand).fetchall() == genau_vorher
    with c.transaction(force_rollback=True):
        c.execute(sperre_ohne_schon_gesetzt())
        for satz, werte in faelle:
            assert c.execute(satz, werte).rowcount == 1, satz
    # Zurueckgerollt: die Sperre wie in 003, die Vertraege wie vorher.
    assert c.execute(stand).fetchall() == genau_vorher
    assert [weitergabe(c, v) for v in (weiter, abgelehnt)] == vorher
    fehler = scheitert(c, faelle[1][0], faelle[1][1], errors.RaiseException)
    assert fehler.diag.message_primary == NUR_WEITERGABE


def test_grund_der_ablehnung_hoechstens_300_zeichen(s: Sitzung):
    """Der Grund hat 1 bis 300 Zeichen (gezaehlt in Zeichen, nicht in Bytes), wie der Kern ihn kuerzt."""
    k = kunde(s.c)
    v = vertrag(s.c, angenommen(s.c, k, 1), k)
    for grund in ("", "x" * 301, "ä" * 301):
        fehler = scheitert(s.c, ABLEHNEN, (grund, v), errors.CheckViolation)
        assert fehler.diag.constraint_name == "vertrag_abgelehnt_grund_laenge", grund
    assert weitergabe(s.c, v) == (False, False, None)
    s.c.execute(ABLEHNEN, ("ä" * 300, v))
    assert weitergabe(s.c, v) == (False, True, "ä" * 300)


def test_dienst_darf_nur_die_weitergabe_schreiben(als_verwalter: psycopg.Connection):
    c = als_verwalter
    spalten = [z[0] for z in c.execute("SELECT column_name::text FROM information_schema.columns"
                                       " WHERE table_schema = 'abrechnung' AND table_name = 'vertrag'").fetchall()]
    assert set(WEITERGABE_SPALTEN) < set(spalten) and "kunde_id" in spalten
    for spalte in spalten:
        assert eins(c, "SELECT has_column_privilege(%s, 'abrechnung.vertrag', %s, 'UPDATE')",
                    (pg.ROLLE, spalte)) == (spalte in WEITERGABE_SPALTEN), spalte
    assert not eins(c, "SELECT has_table_privilege(%s, 'abrechnung.vertrag', 'UPDATE')", (pg.ROLLE,))
    assert not eins(c, "SELECT has_table_privilege(%s, 'abrechnung.vertrag', 'DELETE, TRUNCATE')", (pg.ROLLE,))


def rueckweg_003_bild(c: psycopg.Connection) -> dict[str, list[tuple[Any, ...]]]:
    """Was der Rueckweg 003 wiederherstellt: Spalten und Trigger des Vertrags, Funktionen im Schema."""
    return {
        "spalten": c.execute(
            "SELECT column_name::text, ordinal_position, data_type::text, is_nullable::text FROM"
            " information_schema.columns WHERE table_schema = 'abrechnung' AND table_name = 'vertrag'"
            " ORDER BY 2").fetchall(),
        "trigger": c.execute("SELECT tgname::text FROM pg_trigger WHERE NOT tgisinternal"
                             " AND tgrelid = 'abrechnung.vertrag'::regclass ORDER BY 1").fetchall(),
        "funktionen": c.execute("SELECT proname::text FROM pg_proc WHERE pronamespace = 'abrechnung'::regnamespace"
                                " ORDER BY 1").fetchall(),
    }


def test_rueckweg_003(vorlage: pg.Vorlage):  # noqa: F811
    """Auch mit Weitergaben fuehrt der Rueckweg auf den Stand von 002 zurueck (Entscheidung 9) und
    nennt die Zahl der Weitergaben, die dabei verloren gehen. Die Vertraege bleiben."""
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL, pg.SCHEMA_002_SQL) as (nur_002, _):
        with pg.verbinden(nur_002) as c:
            bild_002, ganz_002 = rueckweg_003_bild(c), schema_bild(c)
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL, pg.SCHEMA_002_SQL, pg.SCHEMA_003_SQL) as (verwalter, _):
        with pg.verbinden(verwalter) as c:
            k = kunde(c)
            weiter = vertrag(c, angenommen(c, k, 1), k)
            abgelehnt = vertrag(c, angenommen(c, k, 2), k)
            vertrag(c, angenommen(c, k, 3), k)
            c.execute(WEITERGEBEN, (weiter,))
            c.execute(ABLEHNEN, ("x", abgelehnt))
            vorher = vertraege(c)
            assert rueckweg_003_bild(c) != bild_002

        hinweise: list[str] = []
        with pg.verbinden(verwalter) as c:
            c.add_notice_handler(lambda d: hinweise.append(str(d.message_primary)))
            c.execute(pg.RUECKWEG_003_SQL.read_bytes())
        assert hinweise == ["abrechnung 003 zurueck: Vertraege mit Weitergabe: 1, mit abgelehnter Weitergabe: 1."
                            " Beide Marken gehen verloren."], hinweise

        with pg.verbinden(verwalter) as c:
            bild = rueckweg_003_bild(c)
            assert bild["spalten"] == bild_002["spalten"]
            assert bild["trigger"] == bild_002["trigger"]
            assert bild["funktionen"] == bild_002["funktionen"]
            assert schema_bild(c) == ganz_002
            assert vertraege(c) == vorher and len(vorher) == 3
            # Die Sperre ist wieder die aus 002.
            fehler = scheitert(c, "UPDATE abrechnung.vertrag SET kunde_id = kunde_id WHERE angebot_id = %s",
                               (vorher[0][0],), errors.RaiseException)
            assert "ist gesperrt" in str(fehler)


def test_rueckweg_002_verlangt_erst_rueckweg_003(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    verwalter = datenbank[0]
    pg.einspielen(verwalter, pg.RUECKWEG_004_SQL)
    with pg.verbinden(verwalter) as c:
        vorher = schema_bild(c)
    einspielen_scheitert(verwalter, pg.RUECKWEG_002_SQL, ERST_RUECKWEG_003)
    with pg.verbinden(verwalter) as c:
        assert schema_bild(c) == vorher


# --- Migration 004: Aussteller am gesendeten Angebot ------------------------------------------

SCHON_EINGESPIELT_004 = "abrechnung 004: schon eingespielt."
OHNE_003 = "abrechnung 004: zuerst 003 einspielen."
ERST_RUECKWEG_004 = "abrechnung 002 zurueck: zuerst den Rueckweg 004 einspielen."
MIT_AUSSTELLER = "abrechnung 004 zurueck: verweigert, es gibt Angebote mit Aussteller."
BIS_003 = (pg.SCHEMA_SQL, pg.SCHEMA_002_SQL, pg.SCHEMA_003_SQL)
# Was die vier Spalten hoechstens nehmen.
AUSSTELLER_GRENZEN = {"aussteller_name": 300, "aussteller_anschrift": 1000, "aussteller_mail": 300,
                      "aussteller_hinweis": 2000}
AUSSTELLER_SPALTEN = tuple(AUSSTELLER_GRENZEN)
ABBILD = {"aussteller_name": "Probe GmbH", "aussteller_anschrift": "Zeile 1\nZeile 2", "aussteller_mail": "",
          "aussteller_hinweis": ""}
OHNE_ABBILD = dict.fromkeys(AUSSTELLER_SPALTEN)


def abbild(c: psycopg.Connection, aid: UUID) -> dict[str, str | None]:
    zeile = c.execute("SELECT aussteller_name, aussteller_anschrift, aussteller_mail, aussteller_hinweis"
                      " FROM abrechnung.angebot WHERE id = %s", (aid,)).fetchone()
    assert zeile is not None
    return dict(zip(AUSSTELLER_SPALTEN, zeile))


def setzen(c: psycopg.Connection, aid: UUID, werte: dict[str, Any]) -> None:
    c.execute(sql.SQL("UPDATE abrechnung.angebot SET {} WHERE id = %(id)s").format(sql.SQL(", ").join(
        sql.SQL("{} = {}").format(sql.Identifier(sp), sql.Placeholder(sp)) for sp in werte)), {**werte, "id": aid})


def test_senden_mit_und_ohne_abbild(s: Sitzung):
    """Beim Senden haelt das Angebot den Aussteller fest; Mail und Hinweis duerfen leer sein. Ohne geht es
    auch: So sendet ein Dienst, der die vier Spalten nicht kennt."""
    k = kunde(s.c)
    mit = ankommen(s.c, k, "gesendet", ABBILD, laufend=1)
    ohne = entwurf(s.c, k)
    assert abbild(s.c, ohne) == OHNE_ABBILD
    senden(s.c, ohne, laufend=2)
    assert (abbild(s.c, mit), abbild(s.c, ohne)) == (ABBILD, OHNE_ABBILD)
    assert staende(s.c) == ["gesendet", "gesendet"]


@pytest.mark.parametrize("abweichung", [*({name: None} for name in AUSSTELLER_SPALTEN), {"aussteller_name": ""}])
def test_abbild_ganz_oder_gar_nicht(s: Sitzung, abweichung: dict[str, Any]):
    """Drei von vier Spalten genuegen nicht, und der Name ist nicht leer."""
    with pytest.raises(errors.CheckViolation) as fehler:
        ankommen(s.c, kunde(s.c), "gesendet", {**ABBILD, **abweichung})
    assert fehler.value.diag.constraint_name == "angebot_aussteller"
    assert staende(s.c) == ["entwurf"]


def test_abbild_in_den_grenzen(s: Sitzung):
    k = kunde(s.c)
    voll = {name: "x" * grenze for name, grenze in AUSSTELLER_GRENZEN.items()}
    assert abbild(s.c, ankommen(s.c, k, "gesendet", voll)) == voll
    for name in AUSSTELLER_SPALTEN:
        with pytest.raises(errors.CheckViolation) as fehler:
            ankommen(s.c, k, "gesendet", {**ABBILD, name: voll[name] + "x"}, laufend=2)
        assert fehler.value.diag.constraint_name == f"angebot_{name}_check"


def test_abbild_nur_beim_senden(s: Sitzung):
    """Weder beim Anlegen noch am Entwurf noch beim Verwerfen laesst sich eine der vier Spalten fuellen."""
    k = kunde(s.c)
    for werte in ({"aussteller_name": "X"}, {"aussteller_anschrift": ""}, {"aussteller_mail": ""},
                  {"aussteller_hinweis": "X"}, ABBILD):
        with pytest.raises(errors.RaiseException):
            s.c.execute(sql.SQL("INSERT INTO abrechnung.angebot (org, kunde_id, stand, gueltig_tage, angelegt_am,"
                                " angelegt_von_name, angelegt_von_art, {}) VALUES (%(org)s, %(kunde_id)s, 'entwurf', 30,"
                                " %(jetzt)s, 'Agent', 'agent', {})").format(
                sql.SQL(", ").join(sql.Identifier(sp) for sp in werte),
                sql.SQL(", ").join(sql.Placeholder(sp) for sp in werte)),
                {**werte, "org": ORG, "kunde_id": k, "jetzt": JETZT})
        assert staende(s.c) == []
    aid = entwurf(s.c, k)
    for werte in (*({name: "X"} for name in AUSSTELLER_SPALTEN), ABBILD):
        with pytest.raises(errors.RaiseException):
            setzen(s.c, aid, werte)
        with pytest.raises(errors.RaiseException):
            setzen(s.c, aid, {"stand": "verworfen", **werte})
    assert abbild(s.c, aid) == OHNE_ABBILD and staende(s.c) == ["entwurf"]


@pytest.mark.parametrize("anfang", [ABBILD, OHNE_ABBILD], ids=["mit", "ohne"])
def test_abbild_nach_dem_senden_unveraenderlich(s: Sitzung, anfang: dict[str, Any]):
    """Ab dem Senden aendert sich keine der vier Spalten mehr, auf keinem Weg: nicht fuer sich, nicht beim
    Entscheiden, Zurueckziehen oder Berichtigen. Auch nachtragen laesst sich nichts. Die Wege selbst gehen
    weiter und lassen das Abbild, wie es ist."""
    aid = ankommen(s.c, kunde(s.c), "gesendet", anfang)
    neu = [*({name: "Anders"} for name in AUSSTELLER_SPALTEN), dict.fromkeys(AUSSTELLER_SPALTEN, "Anders")]
    if anfang["aussteller_name"] is not None:
        neu += [*({name: None} for name in AUSSTELLER_SPALTEN), OHNE_ABBILD]

    def gesperrt(weg: dict[str, Any]) -> None:
        vorher = stand(s.c, aid)
        for werte in neu:
            with pytest.raises(errors.RaiseException):
                setzen(s.c, aid, {**weg, **werte})
        assert (stand(s.c, aid), abbild(s.c, aid)) == (vorher, anfang)

    annehmen = {"stand": "angenommen", "entschieden_am": JETZT}
    aufheben = {"stand": "gesendet", "entschieden_am": None, "berichtigung_grund": "Versehen"}
    gesperrt({})
    gesperrt(annehmen)
    gesperrt({"stand": "abgelehnt", "entschieden_am": JETZT, "absage_grund": "Zu teuer"})
    gesperrt({"stand": "zurueckgezogen", "zurueckgezogen_am": JETZT, "rueckzug_grund": "Versehen"})
    setzen(s.c, aid, annehmen)
    gesperrt({})
    gesperrt(aufheben)
    gesperrt({"stand": "abgelehnt", "absage_grund": "Zu teuer", "berichtigung_grund": "Zu teuer"})
    setzen(s.c, aid, aufheben)
    assert (stand(s.c, aid), abbild(s.c, aid)) == ("gesendet", anfang)
    gesperrt({})
    zurueckziehen(s.c, aid)
    gesperrt({})


def test_004_auf_datenbank_mit_daten(vorlage: pg.Vorlage):  # noqa: F811
    """Eine Datenbank mit gesendeten und angenommenen Angeboten nimmt 004 an. Jede Zeile bleibt, wie sie war;
    die vier Spalten sind ueberall leer und lassen sich nicht nachtragen."""
    neu_in_004 = {"angebot": list(AUSSTELLER_SPALTEN)}
    with pg.datenbank_mit(vorlage, *BIS_003) as (verwalter, _):
        with pg.verbinden(verwalter) as c:
            k = kunde(c)
            entwurf(c, k)
            alt = angenommen(c, k, 1)
            senden(c, entwurf(c, k), 2)
            vorher = daten_bild(c)
        pg.einspielen(verwalter, pg.SCHEMA_004_SQL)
        with pg.verbinden(verwalter) as c:
            assert daten_bild(c, neu_in_004) == vorher and len(vorher["angebot"]) == 3
            assert eins(c, "SELECT count(*) FROM abrechnung.angebot WHERE num_nonnulls(aussteller_name,"
                           " aussteller_anschrift, aussteller_mail, aussteller_hinweis) = 0") == 3
            with pytest.raises(errors.RaiseException):
                setzen(c, alt, ABBILD)


def test_004_zweimal_bricht_ab(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    verwalter = datenbank[0]
    with pg.verbinden(verwalter) as c:
        vorher = schema_bild(c)
    einspielen_scheitert(verwalter, pg.SCHEMA_004_SQL, SCHON_EINGESPIELT_004)
    with pg.verbinden(verwalter) as c:
        assert schema_bild(c) == vorher


@pytest.mark.parametrize("dateien", [BIS_003[:1], BIS_003[:2]], ids=["001", "002"])
def test_004_ohne_003_bricht_ab(vorlage: pg.Vorlage, dateien: tuple[Path, ...]):  # noqa: F811
    with pg.datenbank_mit(vorlage, *dateien) as (verwalter, _):
        with pg.verbinden(verwalter) as c:
            vorher = schema_bild(c)
        einspielen_scheitert(verwalter, pg.SCHEMA_004_SQL, OHNE_003)
        with pg.verbinden(verwalter) as c:
            assert schema_bild(c) == vorher


def angebote_zweier_organisationen(c: psycopg.Connection, mit: dict[str, Any]) -> None:
    """Entwuerfe, gesendete und entschiedene Angebote in zwei Organisationen; gesendet wird mit dem Abbild `mit`."""
    for org in (ORG, ANDERE_ORG):
        k = kunde(c, org)
        entwurf(c, k, org)
        for laufend in (1, 2):
            aid = entwurf(c, k, org)
            c.execute("INSERT INTO abrechnung.zaehler (org, jahr, laufend) VALUES (%s, 2026, %s)"
                      " ON CONFLICT (org, jahr) DO UPDATE SET laufend = EXCLUDED.laufend", (org, laufend))
            setzen(c, aid, {"stand": "gesendet", "nummer": nummer(2026, laufend), "jahr": 2026, "laufend": laufend,
                            "gesendet_am": JETZT, "gueltig_bis": date(2026, 4, 1), "empfaenger_name": "Beispiel GmbH",
                            **mit})
        entscheiden(c, aid, "angenommen")


def ausgabe(dsn: str, text: str) -> list[tuple[Any, ...]]:
    """Fuehrt den Text wie psql an einem Stueck aus und gibt alle Zeilen zurueck, die er ausgibt."""
    zeilen_: list[tuple[Any, ...]] = []
    with pg.verbinden(dsn) as c:
        ergebnis = c.execute(text.encode("utf-8"))
        while True:
            if ergebnis.description is not None:
                zeilen_ += ergebnis.fetchall()
            if not ergebnis.nextset():
                break
        assert c.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
    return zeilen_


def test_004_hin_pruefen_zurueck_und_wieder_hin(vorlage: pg.Vorlage):  # noqa: F811
    with pg.datenbank_mit(vorlage, *BIS_003) as (verwalter, _):
        with pg.verbinden(verwalter) as c:
            angebote_zweier_organisationen(c, {})
            bild_003, daten = schema_bild(c), daten_bild(c)
        pg.einspielen(verwalter, pg.SCHEMA_004_SQL)
        with pg.verbinden(verwalter) as c:
            bild_004 = schema_bild(c)
        assert ausgabe(verwalter, pg.VERIFY_004_SQL.read_text(encoding="utf-8")) == [("verify_004 ok",)]
        with pg.verbinden(verwalter) as c:
            assert schema_bild(c) == bild_004 != bild_003
        pg.einspielen(verwalter, pg.RUECKWEG_004_SQL)
        with pg.verbinden(verwalter) as c:
            assert schema_bild(c) == bild_003 and daten_bild(c) == daten
        pg.einspielen(verwalter, pg.SCHEMA_004_SQL, pg.VERIFY_004_SQL)
        with pg.verbinden(verwalter) as c:
            assert schema_bild(c)["funktionen"] == bild_004["funktionen"]
            assert schema_bild(c)["pruefungen"] == bild_004["pruefungen"]
            assert abbild(c, eins(c, "SELECT id FROM abrechnung.angebot WHERE stand = 'gesendet' LIMIT 1")) == OHNE_ABBILD


def zusammen(*dateien: Path) -> str:
    """Die Dateien in einer Transaktion, die am Ende zurueckgenommen wird, wie bei der Probe vor dem Einspielen:
    ohne die Zeilen, die genau BEGIN;, COMMIT; oder ROLLBACK; heissen."""
    rein = [z for datei in dateien for z in datei.read_text(encoding="utf-8").splitlines()
            if z not in ("BEGIN;", "COMMIT;", "ROLLBACK;")]
    assert not any(z.lstrip().upper().startswith("COMMIT") for z in rein)
    return "\n".join(["BEGIN;", *rein, "ROLLBACK;", ""])


@pytest.mark.parametrize("mit_daten", [False, True])
def test_004_probe_in_einer_transaktion(vorlage: pg.Vorlage, mit_daten: bool):  # noqa: F811
    """Migration, Pruefung und Rueckweg laufen in einer Transaktion durch, auch mit gesendeten Angeboten;
    danach ist die Datenbank wie vorher."""
    with pg.datenbank_mit(vorlage, *BIS_003) as (verwalter, _):
        with pg.verbinden(verwalter) as c:
            if mit_daten:
                angebote_zweier_organisationen(c, {})
            vorher = schema_bild(c), daten_bild(c)
        text = zusammen(pg.SCHEMA_004_SQL, pg.VERIFY_004_SQL, pg.RUECKWEG_004_SQL)
        assert ausgabe(verwalter, text) == [("verify_004 ok",)]
        with pg.verbinden(verwalter) as c:
            assert (schema_bild(c), daten_bild(c)) == vorher
            assert eins(c, "SELECT count(*) FROM pg_attribute WHERE attrelid = 'abrechnung.angebot'::regclass"
                           " AND attname LIKE 'aussteller%%' AND NOT attisdropped") == 0


@pytest.mark.parametrize("mit", [ABBILD, {}], ids=["mit_abbild", "ohne_abbild"])
def test_verify_004_auf_datenbank_mit_angeboten(datenbank: tuple[pg.Dsn, pg.Dsn], mit: dict[str, Any]):  # noqa: F811
    """Vorhandene Angebote stoeren die Pruefung nicht, und sie laesst alles, wie es war, auch die Zaehler."""
    verwalter = datenbank[0]
    with pg.verbinden(verwalter) as c:
        angebote_zweier_organisationen(c, mit)
        vorher = daten_bild(c)
    assert len(vorher["zaehler"]) == 2 and len(vorher["angebot"]) == 6
    assert ausgabe(verwalter, pg.VERIFY_004_SQL.read_text(encoding="utf-8")) == [("verify_004 ok",)]
    with pg.verbinden(verwalter) as c:
        assert daten_bild(c) == vorher


def funktion_ohne(name: str, teil: str) -> str:
    """Die Funktion aus 004 ohne `teil`."""
    [text] = re.findall(rf"CREATE OR REPLACE FUNCTION abrechnung\.{name}\(\).*?\n\$\$;",
                        pg.SCHEMA_004_SQL.read_text(encoding="utf-8"), flags=re.S)
    assert text.count(teil) == 1, teil
    return text.replace(teil, "")


@pytest.mark.parametrize("abweichung", [
    "ALTER TABLE abrechnung.angebot DROP COLUMN aussteller_hinweis CASCADE",
    "ALTER TABLE abrechnung.angebot ALTER COLUMN aussteller_mail SET DEFAULT ''",
    "ALTER TABLE abrechnung.angebot ALTER COLUMN aussteller_mail TYPE varchar(300)",
    "ALTER TABLE abrechnung.angebot DROP CONSTRAINT angebot_aussteller",
    "ALTER TABLE abrechnung.angebot DROP CONSTRAINT angebot_aussteller_name_check",
    "ALTER TABLE abrechnung.angebot DROP CONSTRAINT angebot_aussteller_hinweis_check",
    "ALTER TABLE abrechnung.angebot ADD CHECK (char_length(aussteller_anschrift) < 1000)",
    "ALTER TABLE abrechnung.angebot ADD CHECK (stand <> 'gesendet' OR aussteller_name IS NOT NULL)",
    "GRANT SELECT (aussteller_name) ON abrechnung.angebot TO PUBLIC",
    "REVOKE UPDATE ON abrechnung.angebot FROM abrechnung_dienst",
    "ALTER TABLE abrechnung.angebot DISABLE TRIGGER nur_wege_des_kerns",
    "ALTER TABLE abrechnung.angebot DISABLE TRIGGER nur_als_entwurf",
    # Je eine Spalte, die der Weg nicht freigibt oder das Einfuegen nicht prueft.
    ("angebot_sperre", ", 'aussteller_hinweis'"),
    ("angebot_neu_sperre", ", NEW.aussteller_hinweis"),
])
def test_verify_004_bemerkt_eine_abweichung(datenbank: tuple[pg.Dsn, pg.Dsn],  # noqa: F811
                                            abweichung: str | tuple[str, str]):
    verwalter = datenbank[0]
    satz = abweichung if isinstance(abweichung, str) else funktion_ohne(*abweichung)
    with pg.verbinden(verwalter) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute(satz.encode("utf-8"))
        vorher = daten_bild(c)
    with pytest.raises(errors.RaiseException) as fehler:
        pg.einspielen(verwalter, pg.VERIFY_004_SQL)
    assert str(fehler.value.diag.message_primary).startswith("PROBE: ")
    with pg.verbinden(verwalter) as c:
        assert daten_bild(c) == vorher


@pytest.mark.parametrize("weg", ["entscheiden", "zurueckziehen", "berichtigen"])
def test_verify_004_bemerkt_einen_offenen_weg(datenbank: tuple[pg.Dsn, pg.Dsn], weg: str):  # noqa: F811
    """Gibt einer der Wege nach dem Senden eine Spalte des Ausstellers frei, faellt es auf."""
    verwalter = datenbank[0]
    alt = {"entscheiden": "ARRAY['stand', 'entschieden_am', 'absage_grund']",
           "zurueckziehen": "ARRAY['stand', 'zurueckgezogen_am', 'rueckzug_grund']",
           "berichtigen": "ARRAY['stand', 'entschieden_am', 'absage_grund', 'berichtigung_grund']"}[weg]
    text = pg.SCHEMA_004_SQL.read_text(encoding="utf-8")
    [funktion] = re.findall(r"CREATE OR REPLACE FUNCTION abrechnung\.angebot_sperre\(\).*?\n\$\$;", text, flags=re.S)
    assert funktion.count(alt) == 1
    with pg.verbinden(verwalter) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute(funktion.replace(alt, alt[:-1] + ", 'aussteller_mail']").encode("utf-8"))
    with pytest.raises(errors.RaiseException, match="^PROBE: "):
        pg.einspielen(verwalter, pg.VERIFY_004_SQL)


def test_verify_004_bemerkt_ein_offenes_zurueckgezogenes_angebot(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    verwalter = datenbank[0]
    erster_weg = "        WHEN OLD.stand = 'entwurf' AND NEW.stand = 'entwurf'\n"
    text = pg.SCHEMA_004_SQL.read_text(encoding="utf-8")
    [funktion] = re.findall(r"CREATE OR REPLACE FUNCTION abrechnung\.angebot_sperre\(\).*?\n\$\$;", text, flags=re.S)
    assert funktion.count(erster_weg) == 1
    with pg.verbinden(verwalter) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute(funktion.replace(erster_weg, "        WHEN OLD.stand = 'zurueckgezogen' AND NEW.stand = 'zurueckgezogen'\n"
                                               "            THEN ARRAY['aussteller_mail']\n" + erster_weg).encode("utf-8"))
    with pytest.raises(errors.RaiseException, match="^PROBE: .*aussteller_mail.*zurueckgezogen"):
        pg.einspielen(verwalter, pg.VERIFY_004_SQL)


@pytest.mark.parametrize("schaden", [
    None,
    "ALTER TABLE abrechnung.angebot ALTER COLUMN aussteller_mail SET DEFAULT ''",       # Spalten
    "GRANT SELECT (aussteller_name) ON abrechnung.angebot TO PUBLIC",                   # Rechte
    "ALTER TABLE abrechnung.angebot DROP CONSTRAINT angebot_aussteller",                # Probe
], ids=["heil", "spalten", "rechte", "probe"])
def test_verify_004_einzeln_meldet_nur_bei_erfolg_ok(datenbank: tuple[pg.Dsn, pg.Dsn],  # noqa: F811
                                                     schaden: str | None):
    """Auch Anweisung fuer Anweisung geschickt, mit Weitermachen nach einem Fehler, kommt das ok nur, wenn jede
    Probe bestanden ist. Zurueck bleibt in keinem Fall etwas."""
    verwalter = datenbank[0]
    with pg.verbinden(verwalter) as c:       # nur in dieser Wegwerf-Datenbank
        if schaden is not None:
            c.execute(schaden.encode("utf-8"))
        vorher = schema_bild(c), daten_bild(c)
    zeilen_, fehler = pg.einzeln(verwalter, pg.VERIFY_004_SQL)
    if schaden is None:
        assert (zeilen_, fehler) == ([("verify_004 ok",)], [])
    else:
        assert zeilen_ == [] and fehler[0].startswith("PROBE: ")
    with pg.verbinden(verwalter) as c:
        assert (schema_bild(c), daten_bild(c)) == vorher


def test_rueckweg_004_weigert_sich(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    """Ein einziges Angebot mit Aussteller genuegt, gleich in welcher Organisation; dann aendert sich nichts."""
    verwalter = datenbank[0]
    with pg.verbinden(verwalter) as c:
        k = kunde(c)
        senden(c, entwurf(c, k), 1)
        ankommen(c, k, "angenommen", {}, laufend=2)
        ankommen(c, k, "gesendet", ABBILD, laufend=3)
        vorher = schema_bild(c), daten_bild(c)
    einspielen_scheitert(verwalter, pg.RUECKWEG_004_SQL, MIT_AUSSTELLER)
    with pg.verbinden(verwalter) as c:
        assert (schema_bild(c), daten_bild(c)) == vorher


def test_rueckweg_002_verlangt_erst_rueckweg_004(vorlage: pg.Vorlage):  # noqa: F811
    """002 weigert sich, solange 004 da ist, auch wenn 003 schon zurueck ist. Der Rueckweg von 003 fasst das
    Angebot nicht an und haengt nicht an 004: Auch in der Reihenfolge 003, 004, 002 kommt der Stand von 001
    heraus."""
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL) as (nur_001, _), pg.verbinden(nur_001) as c:
        bild_001 = schema_bild(c)
    with pg.datenbank_mit(vorlage, *pg.SCHEMA_DATEIEN) as (verwalter, _):
        einspielen_scheitert(verwalter, pg.RUECKWEG_002_SQL, ERST_RUECKWEG_004)
        pg.einspielen(verwalter, pg.RUECKWEG_003_SQL)
        with pg.verbinden(verwalter) as c:
            vorher = schema_bild(c)
        einspielen_scheitert(verwalter, pg.RUECKWEG_002_SQL, ERST_RUECKWEG_004)
        with pg.verbinden(verwalter) as c:
            assert schema_bild(c) == vorher
        pg.einspielen(verwalter, pg.RUECKWEG_004_SQL, pg.RUECKWEG_002_SQL)
        with pg.verbinden(verwalter) as c:
            assert schema_bild(c) == bild_001


# --- Rueckweg und Supabase-Rollen -----------------------------------------------------------

def _schema_und_rolle(c: psycopg.Connection) -> tuple[bool, bool]:
    return (bool(eins(c, "SELECT count(*) FROM pg_namespace WHERE nspname = 'abrechnung'")),
            bool(eins(c, "SELECT count(*) FROM pg_roles WHERE rolname = %s", (pg.ROLLE,))))


def test_rueckweg(vorlage: pg.Vorlage):  # noqa: F811
    """Der Rueckweg von 001 auf einer Datenbank mit 001 und 002. Die Rolle gilt fuer den ganzen Server und laesst sich nur loeschen, wenn keine andere Datenbank
    Rechte fuer sie haelt: darum erst die Vorlage abbauen und danach wieder aufbauen."""
    name = pg.neuer_name("test")
    vorlage.abbauen()
    try:
        pg.anlegen(vorlage.verwalter_dsn, name)
        pg.einspielen(pg.dsn_fuer(vorlage.verwalter_dsn, dbname=name), *pg.SCHEMA_DATEIEN)
        with pg.verbinden(pg.dsn_fuer(vorlage.verwalter_dsn, dbname=name)) as c:
            assert _schema_und_rolle(c) == (True, True)
            c.execute(pg.RUECKWEG_SQL.read_bytes())       # nimmt mit dem Schema auch alles aus 002 mit
            assert _schema_und_rolle(c) == (False, False)
    finally:
        pg.loeschen(vorlage.verwalter_dsn, name)
        vorlage.aufbauen()


def test_zweiter_lauf_scheitert_am_vorhandenen_schema(als_verwalter: psycopg.Connection):
    with pytest.raises(errors.DuplicateSchema):
        als_verwalter.execute(pg.SCHEMA_SQL.read_bytes())


def test_supabase_rollen_bekommen_nichts(vorlage: pg.Vorlage):  # noqa: F811
    """Gibt es `anon` und `authenticated` und oeffnen Vorgaben der Datenbank neue Tabellen fuer sie,
    nimmt das Schema ihnen alles wieder. Die beiden Rollen entstehen nur fuer diesen Test."""
    name = pg.neuer_name("test")
    with pg.rollen_auf_zeit(vorlage.verwalter_dsn, pg.SUPABASE_ROLLEN):
        try:
            pg.anlegen(vorlage.verwalter_dsn, name)
            with pg.verbinden(pg.dsn_fuer(vorlage.verwalter_dsn, dbname=name)) as c:
                for art in ("TABLES", "SEQUENCES", "FUNCTIONS"):
                    c.execute(sql.SQL("ALTER DEFAULT PRIVILEGES GRANT ALL ON {} TO anon, authenticated, PUBLIC")
                              .format(sql.SQL(art)))
            pg.einspielen(pg.dsn_fuer(vorlage.verwalter_dsn, dbname=name), *pg.SCHEMA_DATEIEN, pg.VERIFY_004_SQL)
            with pg.verbinden(pg.dsn_fuer(vorlage.verwalter_dsn, dbname=name)) as c:
                for rolle in (*pg.SUPABASE_ROLLEN, "public"):
                    assert not eins(c, "SELECT has_schema_privilege(%s, 'abrechnung', 'USAGE')", (rolle,)), rolle
                    for tabelle in TABELLEN:
                        assert not eins(c, "SELECT has_table_privilege(%s, %s, 'SELECT, INSERT, UPDATE, DELETE')",
                                        (rolle, f"abrechnung.{tabelle}")), (rolle, tabelle)
                    assert not eins(c, "SELECT bool_or(has_function_privilege(%s, p.oid, 'EXECUTE')) FROM pg_proc p"
                                       " JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'abrechnung'",
                                    (rolle,)), rolle
                    assert not eins(c, "SELECT bool_or(has_sequence_privilege(%s, k.oid, 'USAGE, SELECT, UPDATE'))"
                                       " FROM pg_class k WHERE k.relkind = 'S'"
                                       " AND k.relnamespace = 'abrechnung'::regnamespace", (rolle,)), rolle
                c.execute("GRANT SELECT (aussteller_mail) ON abrechnung.angebot TO anon")
            with pytest.raises(errors.RaiseException, match="^PROBE: anon hat Rechte an aussteller_mail"):
                pg.einspielen(pg.dsn_fuer(vorlage.verwalter_dsn, dbname=name), pg.VERIFY_004_SQL)
        finally:
            pg.loeschen(vorlage.verwalter_dsn, name)


def _rolle_da(dsn: str, rolle: str) -> bool:
    with pg.verbinden(dsn) as c:
        return bool(eins(c, "SELECT count(*) FROM pg_roles WHERE rolname = %s", (rolle,)))


def test_rollen_auf_zeit_gehen_auch_nach_einem_fehler(vorlage: pg.Vorlage):  # noqa: F811
    """Selbst angelegte Rollen gehen auch dann, wenn der Block scheitert; eine Rolle, die es schon
    gab, bleibt. Eine Rolle aus einem abgebrochenen Lauf (mit Vermerk) raeumt `rollen_entfernen` ab,
    eine fremde gleichen Namens ohne Vermerk nicht."""
    dsn = vorlage.verwalter_dsn
    eigen, fremd = f"abrechnung_probe_{secrets.token_hex(4)}", f"abrechnung_fremd_{secrets.token_hex(4)}"
    with pg.verbinden(dsn) as c:
        c.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(fremd)))
    try:
        with pytest.raises(RuntimeError, match="^Abbruch$"):
            with pg.rollen_auf_zeit(dsn, (eigen, fremd)) as angelegt:
                assert angelegt == [eigen] and _rolle_da(dsn, eigen)
                raise RuntimeError("Abbruch")
        assert (_rolle_da(dsn, eigen), _rolle_da(dsn, fremd)) == (False, True)

        assert pg.rollen_anlegen(dsn, (eigen,)) == [eigen]          # wie ein Lauf, der nie aufraeumt
        assert pg.rollen_entfernen(dsn, (eigen, fremd)) == [eigen]
        assert (_rolle_da(dsn, eigen), _rolle_da(dsn, fremd)) == (False, True)
    finally:
        with pg.verbinden(dsn) as c:
            for rolle in (eigen, fremd):
                c.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(rolle)))


# --- nur am eigenen Rechner (ohne Datenbank) ------------------------------------------------

GEHEIM = "geheim-0815"


@pytest.mark.parametrize("dsn", [
    f"postgresql://verwalter:{GEHEIM}@db.example.invalid:5432/postgres",
    f"host=10.0.0.5 port=5432 user=verwalter password={GEHEIM} dbname=postgres",
    f"host=127.0.0.1 hostaddr=10.0.0.5 user=verwalter password={GEHEIM}",
    f"host=localhost,db.example.invalid user=verwalter password={GEHEIM}",
    f"host=127.0.0.1, user=verwalter password={GEHEIM}",
    f"user=verwalter password={GEHEIM} dbname=postgres",
    f"host=127.0.0.1 service=fremd password={GEHEIM}",
    f"keine dsn {GEHEIM}",
])
def test_pg_nur_am_eigenen_rechner(monkeypatch: pytest.MonkeyPatch, dsn: str):
    def nie(*_: object, **__: object) -> None:
        raise AssertionError("Es wurde verbunden.")

    monkeypatch.setattr(psycopg, "connect", nie)
    monkeypatch.setattr(psycopg.Connection, "connect", nie)
    monkeypatch.setenv(pg.TEST_DSN_NAME, dsn)
    with pytest.raises(pg.NichtLokal) as fehler:
        pg.verwalter_dsn()
    assert pg.TEST_DSN_NAME in str(fehler.value) and GEHEIM not in str(fehler.value)


def test_pg_eigener_rechner_und_umgebung(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    for dsn in (f"postgresql://v:{GEHEIM}@127.0.0.1:55432/postgres", f"host=localhost password={GEHEIM}",
                f"postgresql://v:{GEHEIM}@[::1]:5432/postgres", f"host=127.0.0.1 hostaddr=::1 password={GEHEIM}"):
        monkeypatch.setenv(pg.TEST_DSN_NAME, dsn)
        geprueft = pg.verwalter_dsn()
        assert geprueft == dsn and repr(geprueft) == "<DSN>" and GEHEIM not in repr((geprueft, geprueft))
    monkeypatch.setenv("PGHOSTADDR", "10.0.0.5")
    with pytest.raises(pg.NichtLokal):
        pg.verwalter_dsn()
    monkeypatch.delenv(pg.TEST_DSN_NAME)
    assert pg.verwalter_dsn() is None


def test_nur_das_eigene_namensmuster():
    assert pg.eigener_name("abrechnung_test_0123abcd") and pg.eigener_name("abrechnung_vorlage_0123abcd")
    for name in ("postgres", "abrechnung", "abrechnung_test_0123abcde", "abrechnung_test_0123ABCD",
                 "zugang_test_0123abcd", "abrechnung_echt_0123abcd"):
        assert not pg.eigener_name(name), name
