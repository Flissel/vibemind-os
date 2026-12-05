"""Wegwerf-Datenbanken fuer die Tests gegen ein echtes Postgres.

`ABRECHNUNG_TEST_DSN` nennt die DSN des Verwalters an einem Test-Postgres am eigenen Rechner.
Fehlt sie, werden die Tests mit Grund uebersprungen; nennt sie einen anderen Rechner, bricht der
Lauf ab, bevor irgendetwas verbunden wird.

Die Fixture `vorlage` legt einmal je Lauf eine Vorlagen-Datenbank an, spielt dort
`db/001_abrechnung.sql` ein und gibt der Rolle `abrechnung_dienst` ein zufaelliges Passwort. Die
Fixture `datenbank` kopiert daraus fuer jeden Test eine frische Datenbank und raeumt sie danach
ab. Geleert wird nie: Die Sperren verbieten auch das Leeren, und kein Test schaltet Trigger ab.

Die Rolle gilt fuer den ganzen Server. Darum laufen die Tests nacheinander, nie parallel, und
abgeraeumt werden nur Datenbanken mit dem eigenen Namensmuster (`abrechnung_vorlage_<8 hex>`,
`abrechnung_test_<8 hex>`), auch Reste aus einem abgebrochenen Lauf.

DSN und Passwort stehen in keiner Meldung: Fehler nennen nur den Namen der Einstellung, und eine
DSN zeigt sich in Tracebacks und Testausgaben als `<DSN>`.
"""
from __future__ import annotations

import os
import re
import secrets
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

TEST_DSN_NAME = "ABRECHNUNG_TEST_DSN"
ROLLE = "abrechnung_dienst"
_DB = Path(__file__).resolve().parents[1] / "db"
SCHEMA_SQL = _DB / "001_abrechnung.sql"
RUECKWEG_SQL = _DB / "rueckweg" / "001_abrechnung_zurueck.sql"
EIGENER_RECHNER = frozenset({"127.0.0.1", "localhost", "::1"})
# libpq nimmt fehlende Angaben aus der Umgebung; diese beiden koennten einen anderen Rechner nennen.
_FREMDE_UMGEBUNG = ("PGHOSTADDR", "PGSERVICE")
_MUSTER = re.compile(r"abrechnung_(vorlage|test)_[0-9a-f]{8}")


class NichtLokal(Exception):
    """Die DSN nennt keinen Rechner oder einen anderen als den eigenen."""


class Dsn(str):
    """Eine DSN, die sich in Tracebacks und Testausgaben nicht zeigt."""

    def __repr__(self) -> str:
        return "<DSN>"


def lokal_pruefen(dsn: str) -> Dsn:
    """Die DSN, wenn sie nur den eigenen Rechner nennt, sonst `NichtLokal`. Verbindet nicht."""
    nur_lokal = f"{TEST_DSN_NAME} muss den eigenen Rechner nennen (127.0.0.1, localhost oder ::1)."
    try:
        teile = conninfo_to_dict(dsn)
    except psycopg.Error:
        raise NichtLokal(f"{TEST_DSN_NAME} ist keine lesbare DSN.") from None
    rechner = str(teile.get("host") or "").split(",")
    if teile.get("hostaddr"):
        rechner += str(teile["hostaddr"]).split(",")
    if "service" in teile or any(r not in EIGENER_RECHNER for r in rechner):
        raise NichtLokal(nur_lokal)
    if any(os.environ.get(name) for name in _FREMDE_UMGEBUNG):
        raise NichtLokal(f"{nur_lokal} PGHOSTADDR und PGSERVICE muessen leer sein.")
    return Dsn(dsn)


def verwalter_dsn() -> Dsn | None:
    """Die geprufte DSN aus `ABRECHNUNG_TEST_DSN`; None, wenn sie fehlt."""
    wert = os.environ.get(TEST_DSN_NAME, "").strip()
    return lokal_pruefen(wert) if wert else None


def dsn_fuer(dsn: str, **aenderungen: str) -> Dsn:
    """Dieselbe DSN mit anderer Datenbank, anderem Nutzer oder Passwort."""
    return Dsn(make_conninfo(dsn, **aenderungen))


def verbinden(dsn: str) -> psycopg.Connection:
    """Eine Verbindung mit autocommit. Scheitert sie, nennt der Fehler nur den Namen der Einstellung."""
    try:
        return psycopg.connect(dsn, autocommit=True, connect_timeout=10)
    except psycopg.OperationalError:
        raise RuntimeError(f"Keine Verbindung zum Test-Postgres aus {TEST_DSN_NAME}.") from None


def eigener_name(name: str) -> bool:
    return _MUSTER.fullmatch(name) is not None


def neuer_name(art: str) -> str:
    name = f"abrechnung_{art}_{secrets.token_hex(4)}"
    assert eigener_name(name), name
    return name


def anlegen(verwalter: str, name: str, vorlage: str | None = None) -> None:
    assert eigener_name(name), name
    satz = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
    if vorlage is not None:
        satz = sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(sql.Identifier(name), sql.Identifier(vorlage))
    with verbinden(verwalter) as c:
        c.execute(satz)


def loeschen(verwalter: str, name: str) -> None:
    """Loescht eine Datenbank mit dem eigenen Namensmuster, auch wenn noch jemand verbunden ist."""
    assert eigener_name(name), name
    with verbinden(verwalter) as c:
        c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def aufraeumen(verwalter: str) -> None:
    """Raeumt Reste frueherer Laeufe ab: nur Datenbanken mit dem eigenen Namensmuster."""
    with verbinden(verwalter) as c:
        namen = [str(z[0]) for z in c.execute("SELECT datname FROM pg_database").fetchall()]
    for name in namen:
        if eigener_name(name):
            loeschen(verwalter, name)


class Vorlage:
    """Die Vorlagen-Datenbank mit dem Schema; `name` und `passwort` wechseln bei jedem Aufbau."""

    def __init__(self, verwalter: Dsn) -> None:
        self.verwalter_dsn = verwalter
        self.name = ""
        self.passwort = ""

    def aufbauen(self) -> None:
        name = neuer_name("vorlage")
        passwort = secrets.token_hex(24)
        anlegen(self.verwalter_dsn, name)
        self.name = name
        try:
            with verbinden(dsn_fuer(self.verwalter_dsn, dbname=name)) as c:
                c.execute(SCHEMA_SQL.read_bytes())
                c.execute(sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                    sql.Identifier(ROLLE), sql.Literal(passwort)))
        except BaseException:
            self.abbauen()
            raise
        self.passwort = passwort

    def abbauen(self) -> None:
        if self.name:
            loeschen(self.verwalter_dsn, self.name)
        self.name = ""
        self.passwort = ""


# Eine Vorlage je Prozess, auch wenn mehrere Testmodule die Fixture einbinden: Jede weitere
# haette ein neues Passwort gesetzt und die DSN der ersten ungueltig gemacht.
_vorlage: Vorlage | None = None


@pytest.fixture(scope="session")
def vorlage() -> Iterator[Vorlage]:
    global _vorlage
    try:
        dsn = verwalter_dsn()
    except NichtLokal as fehler:
        pytest.exit(str(fehler), returncode=2)
    if dsn is None:
        pytest.skip(f"{TEST_DSN_NAME} ist nicht gesetzt: die Tests gegen Postgres laufen nicht.")
    if _vorlage is None:
        aufraeumen(dsn)
        neu = Vorlage(dsn)
        neu.aufbauen()
        _vorlage = neu
    yield _vorlage
    if _vorlage is not None:
        _vorlage.abbauen()
        _vorlage = None


@pytest.fixture()
def datenbank(vorlage: Vorlage) -> Iterator[tuple[Dsn, Dsn]]:
    """Eine frische Datenbank aus der Vorlage: `(verwalter_dsn, dienst_dsn)`."""
    name = neuer_name("test")
    anlegen(vorlage.verwalter_dsn, name, vorlage.name)
    try:
        yield (dsn_fuer(vorlage.verwalter_dsn, dbname=name),
               dsn_fuer(vorlage.verwalter_dsn, dbname=name, user=ROLLE, password=vorlage.passwort))
    finally:
        loeschen(vorlage.verwalter_dsn, name)
