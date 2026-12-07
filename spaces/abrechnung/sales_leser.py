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
(`SALES_AUS`); jeder andere Fehler der Datenbank oder des Pools heisst `SALES_GESTOERT`. Beides kommt
als `QuelleNichtDa` ohne Ursache heraus, und der Leser schreibt nichts ins Log: Kein Text der
Datenbank geht nach aussen.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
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


def _utc(zeit: datetime | None) -> datetime | None:
    return None if zeit is None else zeit.astimezone(timezone.utc)


class SalesLeser:
    """`SalesZugang` ueber die Lesefunktionen im Schema `schema` (`ABRECHNUNG_SALES_SCHEMA`)."""

    def __init__(self, pool: ConnectionPool, schema: str) -> None:
        self._pool = pool
        self.kontakt_satz = _KONTAKT.format(sql.Identifier(schema))
        self.mails_satz = _MAILS.format(sql.Identifier(schema))

    @contextmanager
    def _lesen(self) -> Iterator[psycopg.Connection]:
        """Eine Verbindung aus dem Pool fuer genau eine lesende Transaktion. Fehler kommen als
        `QuelleNichtDa` mit einem der beiden Sales-Texte heraus, immer ohne Ursache."""
        try:
            with self._pool.connection() as conn:
                conn.execute("SET TRANSACTION READ ONLY")
                yield conn
        except _NICHT_EINGERICHTET:
            raise QuelleNichtDa(SALES_AUS) from None
        except (PoolTimeout, psycopg.Error):     # auch PoolClosed, ein psycopg.OperationalError
            raise QuelleNichtDa(SALES_GESTOERT) from None

    def _alle(self, satz: sql.Composed, werte: Sequence[object]) -> list[dict[str, Any]]:
        with self._lesen() as conn:
            return conn.cursor(row_factory=dict_row).execute(satz, werte).fetchall()

    def kontakt(self, lead_id: uuid.UUID) -> dict[str, object] | None:
        """Der Kontakt mit `name`, `firma`, `mail`, `bereiche` (Liste) und `stufe`, wie Sales sie
        liefert; None, wenn Sales ihn nicht kennt oder nicht herausgibt."""
        zeilen = self._alle(self.kontakt_satz, (lead_id,))
        if not zeilen:
            return None
        r = zeilen[0]
        return {"name": r["name"], "firma": r["firma"], "mail": r["mail"], "bereiche": list(r["bereiche"] or []),
                "stufe": r["stufe"]}

    def mails(self, lead_id: uuid.UUID, tage: int) -> list[dict[str, object]]:
        """Die Mails des Kontakts aus den letzten `tage` Tagen, in der Reihenfolge, die Sales liefert:
        `betreff`, `datum` (in UTC) und `anfang` (None, wenn Sales den Text zurueckhaelt)."""
        return [{"betreff": r["betreff"], "datum": _utc(r["datum"]), "anfang": r["anfang"]}
                for r in self._alle(self.mails_satz, (lead_id, tage))]
