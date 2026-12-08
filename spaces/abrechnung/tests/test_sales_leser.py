"""Tests fuer sales_leser.py: Die Abrechnung liest Sales nur ueber die zwei Lesefunktionen im
Sales-Schema, je Aufruf mit einer Verbindung aus dem Pool, als Dienst-Rolle wie der Dienst.

Gegen ein echtes Postgres laeuft der Ersatz des Sales-Schemas (`tests/sales_ersatz.sql`, Schema
`sales_ersatz`) in einer Kopie der Vorlage. Fehlen Funktion, Schema oder Recht, ist Sales fuer die
Abrechnung nicht eingerichtet (`SALES_AUS`); jeder andere Fehler der Datenbank oder des Pools ist
`SALES_GESTOERT`. Kein Text der Datenbank geht dabei nach aussen oder ins Log. Ohne
ABRECHNUNG_TEST_DSN werden die Tests gegen Postgres mit Grund uebersprungen.
"""
from __future__ import annotations

import logging
import re
import socket
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, LiteralString

import psycopg
import pytest
from psycopg import sql
from psycopg_pool import ConnectionPool

from spaces.abrechnung.quellen import SALES_AUS, SALES_GESTOERT, QuelleNichtDa, SalesZugang
from spaces.abrechnung.sales_leser import SalesLeser
from spaces.abrechnung.tests import pg
from spaces.abrechnung.tests.hilfen import pool_fuer
from spaces.abrechnung.tests.pg import datenbank_mit_sales, vorlage  # noqa: F401  (Fixtures)

ERSATZ = "sales_ersatz"
LEAD = uuid.UUID("5a1e5000-0000-4000-8000-000000000001")
OHNE_BEREICHE = uuid.UUID("5a1e5000-0000-4000-8000-000000000002")
UNBEKANNT = uuid.UUID("5a1e5000-0000-4000-8000-0000000000ff")
JETZT = datetime.now(timezone.utc).replace(microsecond=0)
PLUS_ZWEI = timezone(timedelta(hours=2))
# Die Mails von LEAD in der Reihenfolge, in der der Ersatz sie liefert (nach `platz`), mit Absicht nicht
# nach Datum sortiert. Die vierte liegt 200 Tage zurueck und faellt mit 90 Tagen heraus.
MAILS = (
    (1, "Frage zum Angebot", (JETZT - timedelta(days=2)).astimezone(PLUS_ZWEI), "Guten Tag, eine kurze Frage."),
    (2, "Unterlagen", JETZT - timedelta(days=10), None),
    (3, "Termin", JETZT - timedelta(days=1), "Passt der Dienstag?"),
    (4, "Alte Anfrage", JETZT - timedelta(days=200), "Vor langer Zeit."),
)


# --- Helfer ---------------------------------------------------------------------------------------

def eins(c: psycopg.Connection, satz: LiteralString | sql.Composable, werte: tuple[Any, ...] = ()) -> Any:
    zeile = c.execute(satz, werte).fetchone()
    assert zeile is not None
    return zeile[0]


@pytest.fixture()
def sales_db(datenbank_mit_sales: tuple[pg.Dsn, pg.Dsn]) -> tuple[pg.Dsn, pg.Dsn]:  # noqa: F811
    """Die Kopie mit Ersatz und erfundenen Daten: LEAD mit vier Mails, OHNE_BEREICHE ohne Mails."""
    verwalter, dienst = datenbank_mit_sales
    with pg.verbinden(verwalter) as c:
        c.execute("INSERT INTO sales_ersatz.ersatz_leads (id, name, firma, mail, bereiche, stufe) VALUES"
                  " (%s, %s, %s, %s, %s, %s), (%s, %s, %s, %s, %s, %s)",
                  (LEAD, "Erika Beispiel", "Beispiel Werkstatt GmbH", "erika@beispiel.test", ["Web", "Daten"],
                   "qualified",
                   OHNE_BEREICHE, "Max Muster", "", "max@muster.test", [], "eine-neue-stufe"))
        for platz, betreff, datum, anfang in MAILS:
            c.execute("INSERT INTO sales_ersatz.ersatz_mails (lead_id, platz, betreff, datum, anfang)"
                      " VALUES (%s, %s, %s, %s, %s)", (LEAD, platz, betreff, datum, anfang))
    return verwalter, dienst


@pytest.fixture()
def dienst_pool(sales_db: tuple[pg.Dsn, pg.Dsn]) -> Iterator[ConnectionPool]:
    with pool_fuer(sales_db[1]) as pool:
        yield pool


def nicht_da(aufruf: Callable[[], object], text: str) -> QuelleNichtDa:
    """Der Aufruf scheitert mit `QuelleNichtDa(text)`, ohne Ursache und ohne Text der Datenbank."""
    with pytest.raises(QuelleNichtDa) as info:
        aufruf()
    assert str(info.value) == text
    assert info.value.__cause__ is None and info.value.__suppress_context__
    return info.value


def beide(leser: SalesLeser) -> tuple[Callable[[], object], Callable[[], object]]:
    return (lambda: leser.kontakt(LEAD)), (lambda: leser.mails(LEAD, 90))


# --- Vertrag mit sales-claw -----------------------------------------------------------------------

def test_ersatz_hat_die_signaturen_von_sales(sales_db: tuple[pg.Dsn, pg.Dsn]):
    """Die Signaturen sind wortgleich mit sales-claw db/abrechnung-bruecke.sql: SECURITY DEFINER,
    STABLE, fester search_path; ausfuehren darf abrechnung_dienst, PUBLIC nicht."""
    erwartet = {
        "lead_fuer_abrechnung": ("p_lead_id uuid",
                                 "TABLE(name text, firma text, mail text, bereiche text[], stufe text)"),
        "mails_fuer_abrechnung": ("p_lead_id uuid, p_tage integer",
                                  "TABLE(betreff text, datum timestamp with time zone, anfang text)"),
    }
    with pg.verbinden(sales_db[0]) as c:
        zeilen = c.execute(
            "SELECT p.proname, pg_get_function_arguments(p.oid), pg_get_function_result(p.oid), p.prosecdef,"
            " p.provolatile, p.proconfig, has_function_privilege(%s, p.oid, 'EXECUTE'),"
            " has_function_privilege('public', p.oid, 'EXECUTE')"
            " FROM pg_proc p WHERE p.pronamespace = %s::regnamespace ORDER BY p.proname",
            (pg.ROLLE, ERSATZ)).fetchall()
        assert eins(c, "SELECT obj_description(%s::regnamespace, 'pg_namespace')", (ERSATZ,)).startswith(
            "Ersatz des Sales-Schemas nur fuer die Tests")
    assert {z[0]: (z[1], z[2]) for z in zeilen} == erwartet
    for _, _, _, definer, volatil, config, dienst_darf, public_darf in zeilen:
        assert (definer, volatil, config) == (True, "s", ["search_path=pg_catalog, pg_temp"])
        assert dienst_darf and not public_darf


def test_leser_erfuellt_den_zugang():
    leser: SalesZugang = SalesLeser(ConnectionPool("", open=False), ERSATZ)
    assert callable(leser.kontakt) and callable(leser.mails)


# --- lesen ----------------------------------------------------------------------------------------

def test_kontakt_lesen(dienst_pool: ConnectionPool):
    leser = SalesLeser(dienst_pool, ERSATZ)
    kontakt = leser.kontakt(LEAD)
    assert kontakt == {"name": "Erika Beispiel", "firma": "Beispiel Werkstatt GmbH", "mail": "erika@beispiel.test",
                       "bereiche": ["Web", "Daten"], "stufe": "qualified"}
    assert isinstance(kontakt["bereiche"], list)
    # Die Stufe kommt, wie die Datenbank sie liefert; uebersetzt wird erst im Weg.
    assert leser.kontakt(OHNE_BEREICHE) == {"name": "Max Muster", "firma": "", "mail": "max@muster.test",
                                            "bereiche": [], "stufe": "eine-neue-stufe"}


def test_kontakt_unbekannt_ist_none(dienst_pool: ConnectionPool):
    assert SalesLeser(dienst_pool, ERSATZ).kontakt(UNBEKANNT) is None


def test_mails_lesen(dienst_pool: ConnectionPool):
    leser = SalesLeser(dienst_pool, ERSATZ)
    mails = leser.mails(LEAD, 90)
    assert [m["betreff"] for m in mails] == ["Frage zum Angebot", "Unterlagen", "Termin"]
    assert [set(m) for m in mails] == [{"betreff", "datum", "anfang"}] * 3
    assert [m["anfang"] for m in mails] == ["Guten Tag, eine kurze Frage.", None, "Passt der Dienstag?"]
    for mail, (_, _, datum, _) in zip(mails, MAILS):
        assert isinstance(mail["datum"], datetime)
        assert mail["datum"].tzinfo == timezone.utc
        assert mail["datum"] == datum
    # `tage` geht an die Funktion: mit drei Tagen bleibt nur, was juenger ist.
    assert [m["betreff"] for m in leser.mails(LEAD, 3)] == ["Frage zum Angebot", "Termin"]
    assert leser.mails(LEAD, 365)[-1]["betreff"] == "Alte Anfrage"
    assert leser.mails(OHNE_BEREICHE, 90) == []
    assert leser.mails(UNBEKANNT, 90) == []


# --- Sales nicht eingerichtet oder gestoert --------------------------------------------------------

def test_ohne_execute_sales_aus(sales_db: tuple[pg.Dsn, pg.Dsn], dienst_pool: ConnectionPool,
                                caplog: pytest.LogCaptureFixture):
    """Die Funktionen gibt es, aber der Verwalter hat das Recht zurueckgenommen: 503, kein 500."""
    with pg.verbinden(sales_db[0]) as c:
        c.execute("REVOKE EXECUTE ON FUNCTION sales_ersatz.lead_fuer_abrechnung(uuid) FROM abrechnung_dienst")
        c.execute("REVOKE EXECUTE ON FUNCTION sales_ersatz.mails_fuer_abrechnung(uuid, integer)"
                  " FROM abrechnung_dienst")
    caplog.set_level(logging.DEBUG)
    for aufruf in beide(SalesLeser(dienst_pool, ERSATZ)):
        nicht_da(aufruf, SALES_AUS)
    assert not [r for r in caplog.records if "permission" in r.getMessage() or ERSATZ in r.getMessage()]


def test_ohne_usage_auf_dem_schema_sales_aus(sales_db: tuple[pg.Dsn, pg.Dsn], dienst_pool: ConnectionPool):
    with pg.verbinden(sales_db[0]) as c:
        c.execute("REVOKE USAGE ON SCHEMA sales_ersatz FROM abrechnung_dienst")
    for aufruf in beide(SalesLeser(dienst_pool, ERSATZ)):
        nicht_da(aufruf, SALES_AUS)


def test_schema_ohne_funktionen_sales_aus(sales_db: tuple[pg.Dsn, pg.Dsn], dienst_pool: ConnectionPool):
    """`ABRECHNUNG_SALES_SCHEMA` nennt ein Schema, das es gibt und das die Rolle sehen darf, aber ohne
    die beiden Funktionen."""
    with pg.verbinden(sales_db[0]) as c:
        c.execute("CREATE SCHEMA sales_leer")
        c.execute("GRANT USAGE ON SCHEMA sales_leer TO abrechnung_dienst")
    for aufruf in beide(SalesLeser(dienst_pool, "sales_leer")):
        nicht_da(aufruf, SALES_AUS)


def test_unbekanntes_schema_sales_aus(dienst_pool: ConnectionPool):
    for aufruf in beide(SalesLeser(dienst_pool, "sales_gibt_es_nicht")):
        nicht_da(aufruf, SALES_AUS)


def test_andere_datenbankfehler_sales_gestoert(sales_db: tuple[pg.Dsn, pg.Dsn], dienst_pool: ConnectionPool):
    """Eine Funktion, die zur Laufzeit scheitert, ist kein fehlendes Einrichten: gestoert."""
    with pg.verbinden(sales_db[0]) as c:
        c.execute("CREATE OR REPLACE FUNCTION sales_ersatz.lead_fuer_abrechnung(p_lead_id uuid)"
                  " RETURNS TABLE(name text, firma text, mail text, bereiche text[], stufe text)"
                  " LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp"
                  " AS $$ SELECT 'x', 'x', 'x', '{}'::text[], (1 / 0)::text $$")
    nicht_da(lambda: SalesLeser(dienst_pool, ERSATZ).kontakt(LEAD), SALES_GESTOERT)


def _ersatz_mit(verwalter: str, schema: LiteralString, kontakt_spalten: LiteralString, kontakt_werte: LiteralString,
                mails_spalten: LiteralString, mails_werte: LiteralString) -> None:
    """Ein weiterer Ersatz in derselben Kopie, dessen Funktionen andere Spalten liefern als der Vertrag:
    So saehe es aus, wenn sales-claw die Funktionen aendert, ohne die Abrechnung mitzuziehen."""
    with pg.verbinden(verwalter) as c, c.transaction():
        c.execute("CREATE SCHEMA " + schema)
        c.execute("CREATE FUNCTION " + schema + ".lead_fuer_abrechnung(p_lead_id uuid) RETURNS TABLE("
                  + kontakt_spalten + ") LANGUAGE sql STABLE SECURITY DEFINER"
                  " SET search_path = pg_catalog, pg_temp AS $$ SELECT " + kontakt_werte + " $$")
        c.execute("CREATE FUNCTION " + schema + ".mails_fuer_abrechnung(p_lead_id uuid, p_tage integer)"
                  " RETURNS TABLE(" + mails_spalten + ") LANGUAGE sql STABLE SECURITY DEFINER"
                  " SET search_path = pg_catalog, pg_temp AS $$ SELECT " + mails_werte + " $$")
        c.execute("REVOKE ALL ON ALL FUNCTIONS IN SCHEMA " + schema + " FROM PUBLIC")
        c.execute("GRANT USAGE ON SCHEMA " + schema + " TO abrechnung_dienst")
        c.execute("GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA " + schema + " TO abrechnung_dienst")


def test_umbenannte_spalte_sales_gestoert(sales_db: tuple[pg.Dsn, pg.Dsn], dienst_pool: ConnectionPool):
    """Liefert eine Funktion eine Spalte unter anderem Namen, ist das eine Stoerung (503), kein 500."""
    _ersatz_mit(sales_db[0], "sales_umbenannt",
                "name text, firma text, email text, bereiche text[], stufe text",
                "'Erika Beispiel', '', 'erika@beispiel.test', '{}'::text[], 'new'",
                "titel text, datum timestamp with time zone, anfang text",
                "'Frage', now(), NULL::text")
    for aufruf in beide(SalesLeser(dienst_pool, "sales_umbenannt")):
        nicht_da(aufruf, SALES_GESTOERT)


def test_falscher_typ_sales_gestoert(sales_db: tuple[pg.Dsn, pg.Dsn], dienst_pool: ConnectionPool):
    """`bereiche` als text statt text[] wird nie in einzelne Zeichen zerlegt, `datum` als text nie
    weitergereicht: beides ist eine Stoerung."""
    _ersatz_mit(sales_db[0], "sales_text",
                "name text, firma text, mail text, bereiche text, stufe text",
                "'Erika Beispiel', '', 'erika@beispiel.test', 'Web', 'new'",
                "betreff text, datum text, anfang text",
                "'Frage', '2026-01-01', NULL::text")
    for aufruf in beide(SalesLeser(dienst_pool, "sales_text")):
        nicht_da(aufruf, SALES_GESTOERT)


def _freier_port() -> int:
    """Ein Port am eigenen Rechner, an dem gerade niemand lauscht."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_datenbank_weg_sales_gestoert():
    """Ein Pool auf eine geschlossene Adresse: Nach `timeout` kommt PoolTimeout, daraus SALES_GESTOERT.
    Braucht keine Datenbank."""
    dsn = f"host=127.0.0.1 port={_freier_port()} dbname=sales user=abrechnung_dienst connect_timeout=1"
    pool = ConnectionPool(dsn, min_size=1, max_size=1, timeout=1, open=False)
    pool.open(wait=False)
    try:
        for aufruf in beide(SalesLeser(pool, ERSATZ)):
            nicht_da(aufruf, SALES_GESTOERT)
    finally:
        pool.close(timeout=1)


def test_geschlossener_pool_sales_gestoert():
    pool = ConnectionPool("host=127.0.0.1 port=1", open=False)
    for aufruf in beide(SalesLeser(pool, ERSATZ)):
        nicht_da(aufruf, SALES_GESTOERT)


# --- Anfrage und Schreiben --------------------------------------------------------------------------

def test_schema_steht_als_bezeichner_in_der_anfrage():
    leser = SalesLeser(ConnectionPool("", open=False), "sales_x")
    assert isinstance(leser.kontakt_satz, sql.Composed) and isinstance(leser.mails_satz, sql.Composed)
    assert leser.kontakt_satz.as_string() == 'SELECT * FROM "sales_x".lead_fuer_abrechnung(%s)'
    assert leser.mails_satz.as_string() == 'SELECT * FROM "sales_x".mails_fuer_abrechnung(%s, %s)'
    # Auch ein Name mit Anfuehrungszeichen bleibt ein Bezeichner.
    boese = SalesLeser(ConnectionPool("", open=False), 'x"; DROP SCHEMA abrechnung; --')
    assert boese.kontakt_satz.as_string() == \
        'SELECT * FROM "x""; DROP SCHEMA abrechnung; --".lead_fuer_abrechnung(%s)'
    text = (Path(__file__).resolve().parents[1] / "sales_leser.py").read_text(encoding="utf-8")
    # Kein f-String: kein f" und kein f' am Anfang eines Worts (in `betreff"` ist das f nur ein Buchstabe).
    f_string = re.compile(r"""(?<![A-Za-z0-9_])[rR]?[fF][rR]?["']""")
    assert f_string.search("x = f'{a}'") and f_string.search('y = rf"{b}"') and not f_string.search('"betreff"')
    assert not f_string.search(text)


def test_leser_schreibt_nichts(sales_db: tuple[pg.Dsn, pg.Dsn], dienst_pool: ConnectionPool):
    zaehlen = ("SELECT (SELECT count(*) FROM sales_ersatz.ersatz_leads), (SELECT count(*) FROM"
               " sales_ersatz.ersatz_mails), (SELECT count(*) FROM abrechnung.verlauf)")
    with pg.verbinden(sales_db[0]) as c:
        vorher = c.execute(zaehlen).fetchone()
    leser = SalesLeser(dienst_pool, ERSATZ)
    leser.kontakt(LEAD)
    leser.kontakt(UNBEKANNT)
    leser.mails(LEAD, 90)
    with pg.verbinden(sales_db[0]) as c:
        assert c.execute(zaehlen).fetchone() == vorher
    assert vorher is not None and vorher[:2] == (2, 4)
