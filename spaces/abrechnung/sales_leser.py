"""Der Sales-Leser: Die Abrechnung liest Sales nur ueber die zwei Lesefunktionen im Sales-Schema.

sales-claw legt sie mit db/abrechnung-bruecke.sql an (SECURITY DEFINER, ausfuehren darf nur
`abrechnung_dienst`); ihre Signaturen sind ein Vertrag mit sales-claw:

    <schema>.lead_fuer_abrechnung(p_lead_id uuid)
      RETURNS TABLE(name text, firma text, mail text, bereiche text[], stufe text)
    <schema>.mails_fuer_abrechnung(p_lead_id uuid, p_tage integer)
      RETURNS TABLE(betreff text, datum timestamp with time zone, anfang text)

Die Sichtregeln (Loeschantrag, Besitzer, sensible und ungepruefte Mails) prueft sales-claw in den
Funktionen; der Leser reicht nur weiter, was sie liefern, in der gelieferten Reihenfolge.

Jeder Aufruf nimmt eine Verbindung aus dem Pool, den der Dienst von aussen baut, und liest in einer
Transaktion, die nichts schreiben darf. Das Schema kommt nur als `sql.Identifier` in die Anfrage.
Fehlen Funktion, Schema, Tabelle oder Recht, ist Sales fuer die Abrechnung nicht eingerichtet
(`SALES_AUS`); jeder andere Fehler der Datenbank oder des Pools heisst `SALES_GESTOERT`, ebenso eine
Antwort, deren Spalten fehlen oder einen anderen Typ haben (die Zeilen werden noch innerhalb der
Fehlerbehandlung gebaut; `bereiche` als Text wird nie in Zeichen zerlegt). Beides kommt
als `QuelleNichtDa` ohne Ursache heraus, und der Leser schreibt nichts ins Log: Kein Text der
Datenbank geht nach aussen.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from typing import Any

import psycopg
from psycopg import errors, sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from spaces.abrechnung.quellen import SALES_AUS, SALES_GESTOERT, QuelleNichtDa

_KONTAKT = sql.SQL("SELECT * FROM {}.lead_fuer_abrechnung(%s)")
_MAILS = sql.SQL("SELECT * FROM {}.mails_fuer_abrechnung(%s, %s)")

# Diese Fehler heissen: Sales ist fuer die Abrechnung nicht eingerichtet (Funktion, Schema, Tabelle
# oder Recht fehlt). Alles andere ist eine Stoerung.
_NICHT_EINGERICHTET = (errors.UndefinedFunction, errors.InsufficientPrivilege, errors.InvalidSchemaName,
                       errors.UndefinedTable)
Reihe = dict[str, Any]


def _utc(zeit: object) -> datetime | None:
    """Der Zeitpunkt in UTC; alles ausser datetime und None ist ein gebrochener Vertrag (TypeError)."""
    if zeit is None:
        return None
    if not isinstance(zeit, datetime):
        raise TypeError("datum ist kein Zeitpunkt")
    return zeit.astimezone(timezone.utc)


def _liste(werte: object) -> list[object]:
    """`bereiche` als Liste; ein Text wird nie in Zeichen zerlegt, sondern ist ein gebrochener Vertrag."""
    if werte is None:
        return []
    if not isinstance(werte, list):
        raise TypeError("bereiche ist keine Liste")
    return list(werte)


def _kontakt(r: Reihe) -> dict[str, object]:
    return {"name": r["name"], "firma": r["firma"], "mail": r["mail"], "bereiche": _liste(r["bereiche"]),
            "stufe": r["stufe"]}


def _mail(r: Reihe) -> dict[str, object]:
    return {"betreff": r["betreff"], "datum": _utc(r["datum"]), "anfang": r["anfang"]}


class SalesLeser:
    """`SalesZugang` ueber die Lesefunktionen im Schema `schema` (`ABRECHNUNG_SALES_SCHEMA`)."""

    def __init__(self, pool: ConnectionPool, schema: str) -> None:
        self._pool = pool
        self.kontakt_satz = _KONTAKT.format(sql.Identifier(schema))
        self.mails_satz = _MAILS.format(sql.Identifier(schema))

    def _alle(self, satz: sql.Composed, werte: Sequence[object],
              bauen: Callable[[Reihe], dict[str, object]]) -> list[dict[str, object]]:
        """Liest mit einer Verbindung aus dem Pool in genau einer lesenden Transaktion und baut jede
        Zeile mit `bauen`, noch innerhalb der Fehlerbehandlung. Fehler kommen als `QuelleNichtDa` mit
        einem der beiden Sales-Texte heraus, immer ohne Ursache. Fehlt eine Spalte oder hat sie einen
        anderen Typ (KeyError, TypeError), hat sales-claw den Vertrag geaendert: eine Stoerung."""
        try:
            with self._pool.connection() as conn:
                conn.execute("SET TRANSACTION READ ONLY")
                zeilen = conn.cursor(row_factory=dict_row).execute(satz, werte).fetchall()
                return [bauen(r) for r in zeilen]
        except _NICHT_EINGERICHTET:
            raise QuelleNichtDa(SALES_AUS) from None
        except (PoolTimeout, psycopg.Error, KeyError, TypeError):   # auch PoolClosed (OperationalError)
            raise QuelleNichtDa(SALES_GESTOERT) from None

    def kontakt(self, lead_id: uuid.UUID) -> dict[str, object] | None:
        """Der Kontakt mit `name`, `firma`, `mail`, `bereiche` (Liste) und `stufe`, wie Sales sie
        liefert; None, wenn Sales ihn nicht kennt oder nicht herausgibt."""
        kontakte = self._alle(self.kontakt_satz, (lead_id,), _kontakt)
        return kontakte[0] if kontakte else None

    def mails(self, lead_id: uuid.UUID, tage: int) -> list[dict[str, object]]:
        """Die Mails des Kontakts aus den letzten `tage` Tagen, in der Reihenfolge, die Sales liefert:
        `betreff`, `datum` (in UTC) und `anfang` (None, wenn Sales den Text zurueckhaelt)."""
        return self._alle(self.mails_satz, (lead_id, tage), _mail)
