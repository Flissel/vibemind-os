"""Wegwerf-Datenbanken fuer die Tests gegen ein echtes Postgres.

`ABRECHNUNG_TEST_DSN` nennt die DSN des Verwalters an einem Test-Postgres am eigenen Rechner.
Fehlt sie, werden die Tests mit Grund uebersprungen; nennt sie einen anderen Rechner, bricht der
Lauf ab, bevor irgendetwas verbunden wird.

Die Fixture `vorlage` legt einmal je Lauf eine Vorlagen-Datenbank an, spielt dort alle
Schema-Dateien ein (`db/001_abrechnung.sql`, `db/002_projekt_und_vertrag.sql`,
`db/003_vertrag_weitergabe.sql`, dann `db/004_aussteller_abbild.sql`) und gibt der Rolle
`abrechnung_dienst` ein zufaelliges Passwort.
Die Fixture `datenbank` kopiert daraus fuer jeden Test eine frische Datenbank und raeumt sie danach
ab. `datenbank_mit` legt statt einer Kopie eine Datenbank nur mit den genannten Schema-Dateien an,
etwa nur mit 001, um 002 auf einem alten Stand einzuspielen, oder mit 001 und 002 fuer 003. `datenbank_mit_sales` ist eine Kopie der Vorlage mit dem Ersatz des
Sales-Schemas (`tests/sales_ersatz.sql`). Geleert wird nie: Die Sperren verbieten auch das Leeren, und kein Test schaltet
Trigger ab.

Die Rolle gilt fuer den ganzen Server. Darum laufen die Tests nacheinander, nie parallel, und
abgeraeumt werden nur Datenbanken mit dem eigenen Namensmuster (`abrechnung_vorlage_<8 hex>`,
`abrechnung_test_<8 hex>`), auch Reste aus einem abgebrochenen Lauf.

Rollen, die die Tests fuer den ganzen Server anlegen (die Rolle des Dienstes fuer die Vorlage; die
Supabase-Rollen `anon` und `authenticated`, die es auf einem reinen Postgres nicht gibt), tragen
einen Vermerk, der in derselben Transaktion entsteht wie die Rolle. Entfernt werden nur Rollen mit diesem Vermerk: am Ende des Tests, auch wenn
er scheitert, und beim Aufraeumen zu Beginn des naechsten Laufs, falls ein Lauf abgebrochen ist.
Eine Rolle, die es schon vorher gab, bleibt unberuehrt.

DSN und Passwort stehen in keiner Meldung: Fehler nennen nur den Namen der Einstellung, und eine
DSN zeigt sich in Tracebacks und Testausgaben als `<DSN>`.
"""
from __future__ import annotations

import os
import re
import secrets
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

TEST_DSN_NAME = "ABRECHNUNG_TEST_DSN"
ROLLE = "abrechnung_dienst"
_DB = Path(__file__).resolve().parents[1] / "db"
SCHEMA_SQL = _DB / "001_abrechnung.sql"
RUECKWEG_SQL = _DB / "rueckweg" / "001_abrechnung_zurueck.sql"
SCHEMA_002_SQL = _DB / "002_projekt_und_vertrag.sql"
RUECKWEG_002_SQL = _DB / "rueckweg" / "002_projekt_und_vertrag_zurueck.sql"
SCHEMA_003_SQL = _DB / "003_vertrag_weitergabe.sql"
RUECKWEG_003_SQL = _DB / "rueckweg" / "003_vertrag_weitergabe_zurueck.sql"
SCHEMA_004_SQL = _DB / "004_aussteller_abbild.sql"
RUECKWEG_004_SQL = _DB / "rueckweg" / "004_aussteller_abbild_zurueck.sql"
VERIFY_004_SQL = _DB / "verify_004.sql"
# Alle Schema-Dateien in der Reihenfolge, in der sie eingespielt werden.
SCHEMA_DATEIEN = (SCHEMA_SQL, SCHEMA_002_SQL, SCHEMA_003_SQL, SCHEMA_004_SQL)
# Ersatz des Sales-Schemas (Schema `sales_ersatz`); nur in einer Kopie der Vorlage, nie in der Vorlage.
SALES_ERSATZ_SQL = Path(__file__).resolve().parent / "sales_ersatz.sql"
EIGENER_RECHNER = frozenset({"127.0.0.1", "localhost", "::1"})
# libpq nimmt fehlende Angaben aus der Umgebung; diese beiden koennten einen anderen Rechner nennen.
_FREMDE_UMGEBUNG = ("PGHOSTADDR", "PGSERVICE")
_MUSTER = re.compile(r"abrechnung_(vorlage|test)_[0-9a-f]{8}")
SUPABASE_ROLLEN = ("anon", "authenticated")
ROLLEN_VERMERK = "abrechnung-tests: nur fuer einen Test angelegt, darf entfernt werden"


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


def einspielen(dsn: str, *dateien: Path) -> None:
    """Spielt die SQL-Dateien nacheinander in die Datenbank der DSN ein. Jede Datei ist ihre eigene
    Transaktion; scheitert eine, kommen die folgenden nicht mehr dran, und die Verbindung geht zu
    (die offene Transaktion der gescheiterten Datei endet damit ohne Wirkung)."""
    with verbinden(dsn) as c:
        for datei in dateien:
            c.execute(datei.read_bytes())


# Was in SQL zusammengehoert: ein Kommentar, ein Text in $$ oder in '...', sonst Zeichen fuer Zeichen.
_STUECK = re.compile(r"--[^\n]*|(\$\w*\$).*?\1|'(?:[^']|'')*'|.", re.S)


def anweisungen(text: str) -> list[str]:
    """Zerlegt eine SQL-Datei in ihre Anweisungen, ohne Kommentare. Ein Semikolon in $$ oder in '...' trennt nicht."""
    fertig, offen = [], ""
    for treffer in _STUECK.finditer(text):
        stueck = treffer.group()
        if stueck.startswith("--"):
            continue
        offen += stueck
        if stueck == ";":
            fertig.append(offen.strip())
            offen = ""
    assert not offen.strip(), "Nach der letzten Anweisung fehlt das Semikolon."
    return fertig


def einzeln(dsn: str, datei: Path) -> tuple[list[tuple[Any, ...]], list[str]]:
    """Schickt die Anweisungen der Datei einzeln und macht nach einem Fehler weiter, wie psql ohne ON_ERROR_STOP.
    Zurueck kommen alle ausgegebenen Zeilen und die Meldungen der Fehler."""
    zeilen: list[tuple[Any, ...]] = []
    fehler: list[str] = []
    with verbinden(dsn) as c:
        for anweisung in anweisungen(datei.read_text(encoding="utf-8")):
            try:
                ergebnis = c.execute(anweisung.encode("utf-8"))
            except psycopg.Error as f:
                fehler.append(str(f.diag.message_primary))
            else:
                if ergebnis.description is not None:
                    zeilen += ergebnis.fetchall()
        assert c.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
    return zeilen, fehler


def loeschen(verwalter: str, name: str) -> None:
    """Loescht eine Datenbank mit dem eigenen Namensmuster, auch wenn noch jemand verbunden ist."""
    assert eigener_name(name), name
    with verbinden(verwalter) as c:
        c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def aufraeumen(verwalter: str) -> None:
    """Raeumt Reste frueherer Laeufe ab: Datenbanken mit dem eigenen Namensmuster, danach die Rollen,
    die ein Test angelegt hat (Vermerk)."""
    with verbinden(verwalter) as c:
        namen = [str(z[0]) for z in c.execute("SELECT datname FROM pg_database").fetchall()]
    for name in namen:
        if eigener_name(name):
            loeschen(verwalter, name)
    rollen_entfernen(verwalter, (ROLLE, *SUPABASE_ROLLEN))


def rollen_anlegen(verwalter: str, namen: Iterable[str]) -> list[str]:
    """Legt jede fehlende Rolle ohne Anmeldung an, mit Vermerk in derselben Transaktion; gibt die
    angelegten zurueck. Eine vorhandene Rolle bleibt, wie sie ist."""
    angelegt: list[str] = []
    with verbinden(verwalter) as c:
        for name in namen:
            with c.transaction():
                if c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone() is None:
                    c.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(name)))
                    c.execute(sql.SQL("COMMENT ON ROLE {} IS {}").format(sql.Identifier(name),
                                                                           sql.Literal(ROLLEN_VERMERK)))
                    angelegt.append(name)
    return angelegt


def rollen_entfernen(verwalter: str, namen: Iterable[str]) -> list[str]:
    """Entfernt von den genannten Rollen die mit Vermerk und gibt sie zurueck; andere bleiben.
    Scheitert eine, werden die uebrigen trotzdem versucht; danach kommt der erste Fehler."""
    fehler: list[psycopg.Error] = []
    with verbinden(verwalter) as c:
        mit_vermerk = [str(z[0]) for z in c.execute(
            "SELECT rolname FROM pg_roles WHERE rolname = ANY(%s) AND shobj_description(oid, 'pg_authid') = %s"
            " ORDER BY rolname", (list(namen), ROLLEN_VERMERK)).fetchall()]
        for name in mit_vermerk:
            try:
                c.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))
            except psycopg.Error as f:
                fehler.append(f)
    if fehler:
        raise fehler[0]
    return mit_vermerk


@contextmanager
def rollen_auf_zeit(verwalter: str, namen: Iterable[str]) -> Iterator[list[str]]:
    """Legt die fehlenden Rollen fuer die Dauer des Blocks an und entfernt sie danach wieder, auch
    wenn der Block scheitert. Gibt die angelegten zurueck."""
    angelegt = rollen_anlegen(verwalter, namen)
    try:
        yield angelegt
    finally:
        rollen_entfernen(verwalter, angelegt)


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
            rollen_anlegen(self.verwalter_dsn, (ROLLE,))      # mit Vermerk; das Schema nimmt sie, wie sie ist
            einspielen(dsn_fuer(self.verwalter_dsn, dbname=name), *SCHEMA_DATEIEN)
            with verbinden(dsn_fuer(self.verwalter_dsn, dbname=name)) as c:
                c.execute(sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                    sql.Identifier(ROLLE), sql.Literal(passwort)))
        except BaseException:
            self.abbauen()
            raise
        self.passwort = passwort

    def abbauen(self) -> None:
        """Loescht die Vorlage und danach die Rolle des Dienstes, wenn die Tests sie angelegt haben."""
        try:
            if self.name:
                loeschen(self.verwalter_dsn, self.name)
        finally:
            self.name = ""
            self.passwort = ""
            rollen_entfernen(self.verwalter_dsn, (ROLLE,))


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


@pytest.fixture()
def datenbank_mit_sales(vorlage: Vorlage) -> Iterator[tuple[Dsn, Dsn]]:
    """Eine frische Kopie der Vorlage und darin der Ersatz des Sales-Schemas: `(verwalter_dsn,
    dienst_dsn)`. Der Ersatz gibt `abrechnung_dienst` Rechte; er liegt darum nur in dieser Kopie, die
    danach in jedem Fall abgeraeumt wird, nie in der Vorlage (sonst liesse sich die Rolle im Rueckweg
    nicht mehr entfernen)."""
    name = neuer_name("test")
    anlegen(vorlage.verwalter_dsn, name, vorlage.name)
    try:
        einspielen(dsn_fuer(vorlage.verwalter_dsn, dbname=name), SALES_ERSATZ_SQL)
        yield (dsn_fuer(vorlage.verwalter_dsn, dbname=name),
               dsn_fuer(vorlage.verwalter_dsn, dbname=name, user=ROLLE, password=vorlage.passwort))
    finally:
        loeschen(vorlage.verwalter_dsn, name)


@contextmanager
def datenbank_mit(vorlage: Vorlage, *dateien: Path) -> Iterator[tuple[Dsn, Dsn]]:
    """Eine frische Datenbank nur mit den genannten Schema-Dateien statt einer Kopie der Vorlage:
    `(verwalter_dsn, dienst_dsn)`. Die Rolle des Dienstes und ihr Passwort sind die der Vorlage.
    Abgeraeumt wird sie danach in jedem Fall."""
    name = neuer_name("test")
    anlegen(vorlage.verwalter_dsn, name)
    try:
        einspielen(dsn_fuer(vorlage.verwalter_dsn, dbname=name), *dateien)
        yield (dsn_fuer(vorlage.verwalter_dsn, dbname=name),
               dsn_fuer(vorlage.verwalter_dsn, dbname=name, user=ROLLE, password=vorlage.passwort))
    finally:
        loeschen(vorlage.verwalter_dsn, name)
