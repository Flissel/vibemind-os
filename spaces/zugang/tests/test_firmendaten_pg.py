"""db/004_firmendaten.sql gegen ein echtes Postgres: einspielen, pruefen, zurueck.

Laeuft nur mit der DSN eines Test-Postgres am eigenen Rechner; Wache und Helfer stehen in
spaces/abrechnung/tests/pg.py. Jeder Test bekommt eine eigene Datenbank und raeumt sie wieder ab,
danach auch die Rollen, die er angelegt hat.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest

from spaces.abrechnung.tests import pg
from spaces.zugang.speicher import Firmendaten, PgSpeicher
from spaces.zugang.tests.test_firmendaten import VOLL, VOLL_B

DB = Path(__file__).resolve().parents[1] / "db"
BIS_003 = (DB / "001_zugang.sql", DB / "002_ueber_marke.sql", DB / "003_teams.sql")
SQL_004 = DB / "004_firmendaten.sql"
VERIFY_004 = DB / "verify_004.sql"
ZURUECK_004 = DB / "rueckweg" / "004_firmendaten_zurueck.sql"
ROLLEN = ("zugang_dienst", *pg.SUPABASE_ROLLEN)
KONTO = "11111111-1111-4111-8111-111111111111"


def reste_entfernen(verwalter: str) -> None:
    """Reste eines abgebrochenen Laufs: erst seine Test-Datenbank, sonst haengen die Rollen noch an ihr, dann die
    Rollen mit Vermerk. Eine Vorlage der Abrechnung bleibt, sie kann im selben Lauf noch gebraucht werden."""
    with pg.verbinden(verwalter) as c:
        namen = [str(z[0]) for z in c.execute("SELECT datname FROM pg_database").fetchall()]
    for name in namen:
        if pg.eigener_name(name) and name.startswith("abrechnung_test_"):
            pg.loeschen(verwalter, name)
    pg.rollen_entfernen(verwalter, ROLLEN)


@pytest.fixture()
def dsn() -> Iterator[pg.Dsn]:
    """Eine frische Datenbank mit 001 bis 004."""
    try:
        verwalter = pg.verwalter_dsn()
    except pg.NichtLokal as fehler:
        pytest.exit(str(fehler), returncode=2)
    if verwalter is None:
        pytest.skip(f"{pg.TEST_DSN_NAME} ist nicht gesetzt: die Tests gegen Postgres laufen nicht.")
    reste_entfernen(verwalter)
    name = pg.neuer_name("test")
    # Erst die Datenbank weg, dann die Rollen: Solange es ihre Rechte gibt, lassen sie sich nicht entfernen.
    with pg.rollen_auf_zeit(verwalter, ROLLEN):
        pg.anlegen(verwalter, name)
        try:
            ziel = pg.dsn_fuer(verwalter, dbname=name)
            pg.einspielen(ziel, *BIS_003, SQL_004)
            yield ziel
        finally:
            pg.loeschen(verwalter, name)


def wert(dsn: str, satz: str):
    with pg.verbinden(dsn) as c:
        return c.execute(satz).fetchone()[0]


def tun(dsn: str, *saetze: str) -> None:
    with pg.verbinden(dsn) as c:
        for satz in saetze:
            c.execute(satz)


class DienstPool:
    """Wie der Pool des Dienstes: jede Verbindung eine Transaktion, als Rolle `zugang_dienst`."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection]:
        with pg.verbinden(self._dsn) as c:
            c.execute("SET ROLE zugang_dienst")
            with c.transaction():
                yield c


def test_004_hin_pruefen_zurueck(dsn):
    pg.einspielen(dsn, VERIFY_004)
    assert wert(dsn, "SELECT count(*) FROM zugang.organisation") == 0
    assert wert(dsn, "SELECT count(*) FROM zugang.firmendaten") == 0
    pg.einspielen(dsn, ZURUECK_004)
    assert wert(dsn, "SELECT to_regclass('zugang.firmendaten')") is None
    assert wert(dsn, "SELECT to_regclass('zugang.organisation')") is not None
    pg.einspielen(dsn, SQL_004, VERIFY_004)
    assert wert(dsn, "SELECT to_regclass('zugang.firmendaten')") is not None


def zusammen(*dateien: Path) -> str:
    """Die Dateien in einer Transaktion, die am Ende zurueckgenommen wird, wie bei der Probe vor dem Einspielen:
    ohne die Zeilen, die genau BEGIN;, COMMIT; oder ROLLBACK; heissen."""
    rein = [z for datei in dateien for z in datei.read_text(encoding="utf-8").splitlines()
            if z not in ("BEGIN;", "COMMIT;", "ROLLBACK;")]
    return "\n".join(["BEGIN;", *rein, "ROLLBACK;", ""])


def ausgabe(dsn: str, text: str) -> list[tuple]:
    """Fuehrt den Text wie psql an einem Stueck aus und gibt alle Zeilen zurueck, die er ausgibt."""
    zeilen: list[tuple] = []
    with pg.verbinden(dsn) as c:
        ergebnis = c.execute(text.encode("utf-8"))
        while True:
            if ergebnis.description is not None:
                zeilen += ergebnis.fetchall()
            if not ergebnis.nextset():
                break
        assert c.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
    return zeilen


@pytest.mark.parametrize("mit_daten", [False, True])
def test_004_probe_in_einer_transaktion(dsn, mit_daten):
    """Migration, Pruefung und Rueckweg laufen in einer Transaktion durch, auch mit vorhandenen Organisationen;
    danach ist die Datenbank wie vorher."""
    pg.einspielen(dsn, ZURUECK_004)                       # der Stand vor 004
    if mit_daten:
        tun(dsn, "INSERT INTO zugang.organisation (kurzname, name) VALUES ('markeb', 'Marke B')")
    bild = ("SELECT jsonb_build_array("
            "(SELECT jsonb_agg(to_jsonb(o) ORDER BY o.id) FROM zugang.organisation o),"
            "(SELECT jsonb_agg(jsonb_build_array(relname, relkind, relacl::text) ORDER BY relname) FROM pg_class"
            " WHERE relnamespace = 'zugang'::regnamespace),"
            "(SELECT jsonb_agg(jsonb_build_array(conrelid::regclass, conname) ORDER BY conrelid, conname)"
            " FROM pg_constraint WHERE connamespace = 'zugang'::regnamespace))")
    vorher = wert(dsn, bild)
    assert ausgabe(dsn, zusammen(SQL_004, VERIFY_004, ZURUECK_004)) == [("verify_004 ok",)]
    assert wert(dsn, bild) == vorher
    assert wert(dsn, "SELECT to_regclass('zugang.firmendaten')") is None


def test_rueckweg_mit_daten_verweigert(dsn):
    tun(dsn, "INSERT INTO zugang.organisation (kurzname, name) VALUES ('probe004', 'Probe')",
        "INSERT INTO zugang.firmendaten (org_id, firma, anschrift, geaendert_am, geaendert_von)"
        " SELECT id, 'Probe', 'Probe', now(), id FROM zugang.organisation")
    with pytest.raises(psycopg.errors.RaiseException,
                       match="zugang 004 zurueck: verweigert, es gibt Firmendaten."):
        pg.einspielen(dsn, ZURUECK_004)
    assert wert(dsn, "SELECT count(*) FROM zugang.firmendaten") == 1


@pytest.mark.parametrize("zu_viel", ["GRANT DELETE ON zugang.firmendaten TO zugang_dienst",
                                     "GRANT SELECT ON zugang.firmendaten TO anon",
                                     "GRANT SELECT (firma) ON zugang.firmendaten TO authenticated",
                                     "GRANT SELECT ON zugang.firmendaten TO PUBLIC",
                                     "ALTER TABLE zugang.firmendaten ADD COLUMN mehr text"])
def test_verify_004_bemerkt_eine_abweichung(dsn, zu_viel):
    tun(dsn, zu_viel)
    with pytest.raises(psycopg.errors.RaiseException, match="PROBE: "):
        pg.einspielen(dsn, VERIFY_004)


@pytest.mark.parametrize("schaden", [
    None,
    "ALTER TABLE zugang.firmendaten ADD COLUMN mehr text",                              # Spalten
    "GRANT SELECT ON zugang.firmendaten TO anon",                                       # Rechte
    "ALTER TABLE zugang.firmendaten DROP CONSTRAINT firmendaten_firma_check",           # Probe
], ids=["heil", "spalten", "rechte", "probe"])
def test_verify_004_einzeln_meldet_nur_bei_erfolg_ok(dsn, schaden):
    """Auch Anweisung fuer Anweisung geschickt, mit Weitermachen nach einem Fehler, kommt das ok nur, wenn jede
    Probe bestanden ist. Zurueck bleibt in keinem Fall etwas."""
    if schaden is not None:
        tun(dsn, schaden)
    zeilen, fehler = pg.einzeln(dsn, VERIFY_004)
    if schaden is None:
        assert (zeilen, fehler) == ([("verify_004 ok",)], [])
    else:
        assert zeilen == [] and fehler[0].startswith("PROBE: ")
    assert wert(dsn, "SELECT count(*) FROM zugang.organisation") == 0


def test_speicher_schreibt_und_liest_als_dienst(dsn):
    speicher = PgSpeicher(DienstPool(dsn))
    org = speicher.organisation_anlegen("probe004", "Probe")
    andere = speicher.organisation_anlegen("markeb", "Marke B")
    assert speicher.firmendaten(org.id) is None
    speicher.firmendaten_setzen(org.id, **VOLL, konto_kennung=KONTO, jetzt=1000.0)
    speicher.firmendaten_setzen(andere.id, **VOLL_B, konto_kennung=KONTO, jetzt=1000.0)
    assert speicher.firmendaten(org.id) == Firmendaten(org.id, **VOLL, geaendert_am=1000.0)
    neu = {**VOLL, "firma": "Neu GmbH", "hinweis": ""}
    speicher.firmendaten_setzen(org.id, **neu, konto_kennung=KONTO, jetzt=2000.0)
    assert speicher.firmendaten(org.id) == Firmendaten(org.id, **neu, geaendert_am=2000.0)
    assert speicher.firmendaten(andere.id) == Firmendaten(andere.id, **VOLL_B, geaendert_am=1000.0)
    assert str(wert(dsn, "SELECT DISTINCT geaendert_von FROM zugang.firmendaten")) == KONTO
    # Die Rolle des Dienstes darf die Zeile nicht loeschen; mit der Organisation faellt sie trotzdem.
    speicher.organisation_loeschen(org.id)
    assert speicher.firmendaten(org.id) is None and speicher.firmendaten(andere.id) is not None
