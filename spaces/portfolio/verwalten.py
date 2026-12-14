"""Verwaltung auf der Kommandozeile: die erste Geschaeftsfuehrung einer Organisation anlegen.

    python -m spaces.portfolio.verwalten erste-geschaeftsfuehrung --kennung member:<id> --name <Name> --abteilung <Name>
        [--organisation <Kurzname einer Marke>]

Liest `PORTFOLIO_DSN_FILE` und `VIBEMIND_ZUGANG_ORGANISATION` (einstellungen.py) und ruft
`erste_geschaeftsfuehrung` am Speicher in Postgres. `--organisation` nennt eine andere Marke als die eingestellte
und ersetzt dann die Einstellung; der Wert folgt dem Muster einer Marke (`^[a-z][a-z0-9]{1,30}$`, wie der Kopf
`X-VibeMind-Organisation`). So entsteht eine neue Marke im Portfolio: Eine Anfrage legt nie eine Organisation an.

Das geht nur, solange die Organisation kein Mitglied hat; jede weitere Person meldet sich im Dienst und wird dort
eingeordnet. Ein zweiter Aufruf endet mit einem Satz und Rueckgabe 1. Die Ausgabe nennt nie die DSN, auch nicht,
wenn die Datenbank nicht erreichbar ist.

Rueckgabe: 0 angelegt, 1 abgelehnt (schon eingerichtet, Datenbank), 2 falsche Angabe oder Einstellung.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from datetime import datetime, timezone

import psycopg

from spaces.portfolio.einstellungen import dsn_lesen, organisation_lesen
from spaces.portfolio.speicher import Gesperrt, Speicher, Ungueltig
from spaces.zugang.einlass import organisation_aus

ANGELEGT = "Erste Geschäftsführung angelegt: {name}, Abteilung {abteilung}."
SCHON_DA = "Diese Organisation hat schon eine Geschäftsführung, weitere Mitglieder ordnet sie im Portfolio ein."
NUR_MITGLIED = "Die Kennung muss die Form member:<id> haben."
DATENBANK = "Die Datenbank ist nicht erreichbar oder hat den Auftrag abgelehnt."
KEINE_MARKE = "--organisation ist kein Kurzname einer Marke."
ZEITGRENZEN = "-c lock_timeout=5000 -c statement_timeout=15000"  # wie dienst.ZEITGRENZEN

Oeffnen = Callable[[str], AbstractContextManager[Speicher]]


@contextmanager
def speicher_oeffnen(dsn: str) -> Iterator[Speicher]:
    """Ein `PgSpeicher` ueber einen kleinen Pool. Der Pool meldet gescheiterte Verbindungen im Log, mit Rechner und
    Port; solange der Befehl laeuft, bleibt dieses Log stumm."""
    from psycopg_pool import ConnectionPool

    from spaces.portfolio.pg_speicher import PgSpeicher

    pool_log = logging.getLogger("psycopg.pool")
    vorher = pool_log.disabled
    pool_log.disabled = True
    try:
        with ConnectionPool(dsn, min_size=1, max_size=1, timeout=10, open=True,
                            kwargs={"options": ZEITGRENZEN}) as pool:
            yield PgSpeicher(pool)
    finally:
        pool_log.disabled = vorher


def parser_bauen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m spaces.portfolio.verwalten",
                                     description="Verwaltung des Portfolio-Space; Einstellungen: einstellungen.py.")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    erste = befehle.add_parser("erste-geschaeftsfuehrung",
                               help="die erste Geschaeftsfuehrung einer Organisation ohne Mitglieder anlegen")
    erste.add_argument("--kennung", required=True, help="Kennung des Zugangsdienstes, member:<id>")
    erste.add_argument("--name", required=True)
    erste.add_argument("--abteilung", required=True, help="Name der Abteilung; fehlt sie, wird sie angelegt")
    erste.add_argument("--organisation", help="Kurzname der Marke; ohne: VIBEMIND_ZUGANG_ORGANISATION")
    return parser


def _organisation(wahl: argparse.Namespace, env: Mapping[str, str]) -> str:
    """Die Marke aus `--organisation`, sonst die eingestellte Organisation; ValueError mit dem Namen der Angabe."""
    if wahl.organisation is None:
        return organisation_lesen(env)
    marke = organisation_aus(wahl.organisation)  # der Wert selbst, wenn er dem Muster einer Marke folgt, sonst ""
    if not marke:
        raise ValueError(KEINE_MARKE)
    return marke


def _satz(text: str) -> str:
    return text if text.endswith(".") else f"{text}."


def main(argv: list[str] | None = None, umgebung: Mapping[str, str] | None = None,
         oeffnen: Oeffnen = speicher_oeffnen,
         uhr: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> int:
    wahl = parser_bauen().parse_args(argv)
    env = os.environ if umgebung is None else umgebung
    try:
        dsn = dsn_lesen(env)
        org = _organisation(wahl, env)
    except ValueError as fehler:  # die Meldung nennt nur den Namen der Einstellung oder des Schalters
        print(f"portfolio verwalten: {fehler}", file=sys.stderr)
        return 2
    vorsatz, _, rest = wahl.kennung.partition(":")
    if vorsatz != "member" or not rest:
        print(NUR_MITGLIED, file=sys.stderr)
        return 2
    try:
        with oeffnen(dsn) as speicher:
            mitglied = speicher.erste_geschaeftsfuehrung(org, wahl.kennung, wahl.name, wahl.abteilung, uhr())
            abteilung = next((a.name for a in speicher.abteilungen(org) if a.id == mitglied.abteilung_id),
                             wahl.abteilung)
    except Ungueltig as fehler:
        print(_satz(str(fehler)), file=sys.stderr)
        return 2
    except Gesperrt:  # nur "schon_eingerichtet": die Organisation hat schon Mitglieder
        print(SCHON_DA, file=sys.stderr)
        return 1
    except psycopg.Error:  # die Meldung von psycopg kann Rechner, Port oder Teile der DSN nennen
        print(DATENBANK, file=sys.stderr)
        return 1
    print(ANGELEGT.format(name=mitglied.name, abteilung=abteilung))
    return 0


if __name__ == "__main__":
    sys.exit(main())
