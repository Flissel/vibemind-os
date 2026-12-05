"""Tests fuer deploy/db_abrechnung.py: Werte, SCRAM-Verifier, SQL ohne Klartext, DSN-Datei.

Muster: spaces/zugang/tests/test_db_zugang.py, mit den Namen der Abrechnung. Die zwei Tests am Ende
laufen gegen das Test-Postgres (pg.datenbank) und werden ohne ABRECHNUNG_TEST_DSN uebersprungen.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import os
import secrets
import sys

import psycopg
import pytest
from psycopg import errors

from spaces.abrechnung.deploy import db_abrechnung
from spaces.abrechnung.tests import pg
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

PASSWORT = "0123456789abcdef0123456789abcdef0123456789abcdef"
WERTE = ("# Kommentar\nABRECHNUNG_DB_CONTAINER=db-container\nABRECHNUNG_DB_HOST=127.0.0.1\n"
         "ABRECHNUNG_DB_PORT=5432\nABRECHNUNG_DB_NAME=postgres\nVIBEMIND_ZUGANG_STUFE_ABRECHNUNG=aus\n")


@pytest.fixture()
def dienst(tmp_path):
    (tmp_path / "laufzeit").mkdir()
    (tmp_path / "laufzeit" / "werte.env").write_text(WERTE, encoding="utf-8")
    return tmp_path


def test_namen():
    assert db_abrechnung.ROLLE == "abrechnung_dienst"
    assert set(db_abrechnung.DB_WERTE) == {"ABRECHNUNG_DB_CONTAINER", "ABRECHNUNG_DB_HOST", "ABRECHNUNG_DB_PORT",
                                           "ABRECHNUNG_DB_NAME"}


def test_scram_verifier_gegen_das_beispiel_aus_rfc_7677():
    """Der Austausch aus RFC 7677 (Nutzer `user`, Passwort `pencil`) muss mit dem Verifier aufgehen."""
    salz = base64.b64decode("W22ZaJ0SNY7soEsUEjb6gQ==")
    kopf, schluessel = db_abrechnung.scram_verifier("pencil", salz, 4096).split("$")[1:]
    assert kopf == "4096:W22ZaJ0SNY7soEsUEjb6gQ=="
    stored_key, server_key = (base64.b64decode(t) for t in schluessel.split(":"))
    nonce = "rOprNGfwEbeRWgbNEkqO%hvYDpWUa2RaTCAfuxFIlj)hNlF$k0"
    nachricht = (f"n=user,r=rOprNGfwEbeRWgbNEkqO,r={nonce},s=W22ZaJ0SNY7soEsUEjb6gQ==,i=4096,"
                 f"c=biws,r={nonce}").encode()
    beweis = base64.b64decode("dHzbZapWIk4jUhN+Ute9ytag9zjfMHgsqmmiz7AndVQ=")
    unterschrift = hmac.new(stored_key, nachricht, hashlib.sha256).digest()
    client_key = bytes(a ^ b for a, b in zip(beweis, unterschrift))
    assert hashlib.sha256(client_key).digest() == stored_key
    server = base64.b64encode(hmac.new(server_key, nachricht, hashlib.sha256).digest()).decode()
    assert server == "6rriTRBi23WpRR/wtup+mMhUZUn/dB5nLTJRsjl95G4="


def test_sql_enthaelt_nur_den_verifier_und_bricht_ohne_rolle_ab():
    aus = io.StringIO()
    assert db_abrechnung.main(["x", "sql"], io.StringIO(PASSWORT + "\n"), aus) == 0
    sql = aus.getvalue()
    assert PASSWORT not in sql and "SCRAM-SHA-256$4096:" in sql
    assert "ALTER ROLE abrechnung_dienst WITH LOGIN NOINHERIT PASSWORD 'SCRAM-SHA-256$" in sql
    assert "Rolle abrechnung_dienst fehlt, zuerst db/001_abrechnung.sql einspielen" in sql
    assert sql.index("RAISE EXCEPTION") < sql.index("ALTER ROLE")
    assert "CREATE ROLE" not in sql and "SUPERUSER" not in sql and "GRANT" not in sql
    with pytest.raises(db_abrechnung.AbrechnungsFehler):
        db_abrechnung.rollen_sql("geheim'; DROP SCHEMA abrechnung; --")


@pytest.mark.parametrize("eingabe", ["", "\n", "kurz\n", "nicht-hex-" * 6 + "\n", PASSWORT + "'; --\n"])
def test_passwort_nur_in_der_erwarteten_form(eingabe, capsys):
    aus = io.StringIO()
    assert db_abrechnung.main(["x", "sql"], io.StringIO(eingabe), aus) == 2
    assert aus.getvalue() == ""
    assert eingabe.strip() == "" or eingabe.strip() not in capsys.readouterr().err


def test_passwort_nie_als_argument(capsys):
    assert db_abrechnung.main(["x", "sql", PASSWORT], io.StringIO(""), io.StringIO()) == 2
    assert db_abrechnung.main(["x", "dsn-schreiben", PASSWORT], io.StringIO(""), io.StringIO()) == 2
    assert PASSWORT not in capsys.readouterr().err


def test_dsn_schreiben(dienst, capsys):
    aus = io.StringIO()
    assert db_abrechnung.main(["x", "dsn-schreiben"], io.StringIO(PASSWORT + "\n"), aus, dienst) == 0
    ziel = dienst / "laufzeit" / "dsn"
    assert ziel.read_bytes() == f"postgresql://abrechnung_dienst:{PASSWORT}@127.0.0.1:5432/postgres\n".encode()
    assert not (dienst / "laufzeit" / "dsn.neu").exists()
    assert PASSWORT not in aus.getvalue() + capsys.readouterr().err
    if sys.platform != "win32":
        assert os.stat(ziel).st_mode & 0o777 == 0o600
        assert os.stat(dienst / "laufzeit").st_mode & 0o777 == 0o700


def test_werte_mit_crlf_kommen_ohne_cr_an(dienst):
    (dienst / "laufzeit" / "werte.env").write_bytes(WERTE.replace("\n", "\r\n").encode())
    aus = io.StringIO()
    assert db_abrechnung.main(["x", "wert", "ABRECHNUNG_DB_NAME"], None, aus, dienst) == 0
    assert aus.getvalue() == "postgres\n"
    assert db_abrechnung.main(["x", "dsn-schreiben"], io.StringIO(PASSWORT + "\r\n"), io.StringIO(), dienst) == 0
    assert b"\r" not in (dienst / "laufzeit" / "dsn").read_bytes()


def test_wert_nur_fuer_die_vier_namen_und_nie_ein_platzhalter(dienst, capsys):
    aus = io.StringIO()
    assert db_abrechnung.main(["x", "wert", "ABRECHNUNG_DB_CONTAINER"], None, aus, dienst) == 0
    assert aus.getvalue() == "db-container\n"
    assert db_abrechnung.main(["x", "wert", "VIBEMIND_ZUGANG_STUFE_ABRECHNUNG"], None, io.StringIO(), dienst) == 2
    (dienst / "laufzeit" / "werte.env").write_text("ABRECHNUNG_DB_HOST=<DB-HOST>\n", encoding="utf-8")
    assert db_abrechnung.main(["x", "wert", "ABRECHNUNG_DB_HOST"], None, io.StringIO(), dienst) == 2
    assert db_abrechnung.main(["x", "dsn-schreiben"], io.StringIO(PASSWORT + "\n"), io.StringIO(), dienst) == 2
    assert not (dienst / "laufzeit" / "dsn").exists()
    fehler = capsys.readouterr().err
    assert "<DB-HOST>" not in fehler and PASSWORT not in fehler and "ABRECHNUNG_DB_HOST" in fehler


@pytest.mark.parametrize("name,wert", [
    ("ABRECHNUNG_DB_PORT", "0"), ("ABRECHNUNG_DB_PORT", "54x"), ("ABRECHNUNG_DB_PORT", "123456"),
    ("ABRECHNUNG_DB_NAME", "post gres"), ("ABRECHNUNG_DB_NAME", "1db"), ("ABRECHNUNG_DB_HOST", "host;rm"),
    ("ABRECHNUNG_DB_CONTAINER", "-x"), ("ABRECHNUNG_DB_CONTAINER", ""),
])
def test_werte_nur_in_erlaubter_form(dienst, name, wert, capsys):
    (dienst / "laufzeit" / "werte.env").write_text(f"{name}={wert}\n", encoding="utf-8")
    assert db_abrechnung.main(["x", "wert", name], None, io.StringIO(), dienst) == 2
    fehler = capsys.readouterr().err
    assert name in fehler and (not wert or wert not in fehler.replace(name, ""))


def test_ohne_werte_datei_und_mit_falschem_aufruf(tmp_path):
    assert db_abrechnung.main(["x", "wert", "ABRECHNUNG_DB_NAME"], None, io.StringIO(), tmp_path) == 2
    assert db_abrechnung.main(["x"], None, io.StringIO(), tmp_path) == 2
    assert db_abrechnung.main(["x", "sql", "zuviel"], io.StringIO(PASSWORT), io.StringIO(), tmp_path) == 2


# --- gegen das Test-Postgres ---------------------------------------------------------------------

def test_rollen_sql_wirkt_auf_der_datenbank(datenbank, vorlage):  # noqa: F811
    """Mit demselben Passwort, das die Vorlage gesetzt hat: Danach meldet sich die Rolle damit an."""
    aus = io.StringIO()
    assert db_abrechnung.main(["x", "sql"], io.StringIO(vorlage.passwort + "\n"), aus) == 0
    with pg.verbinden(datenbank[0]) as c:
        c.execute(aus.getvalue().encode())
    with psycopg.connect(datenbank[1], connect_timeout=10) as c:
        assert c.execute("select current_user").fetchone() == ("abrechnung_dienst",)


def test_rollen_sql_bricht_ab_wenn_die_rolle_fehlt(datenbank):  # noqa: F811
    fehlt = "abrechnung_fehlt_" + secrets.token_hex(4)
    sql = db_abrechnung.rollen_sql(db_abrechnung.scram_verifier(PASSWORT)).replace(db_abrechnung.ROLLE, fehlt)
    with pg.verbinden(datenbank[0]) as c:
        with pytest.raises(errors.RaiseException):
            c.execute(sql.encode())
        assert c.execute("select count(*) from pg_roles where rolname = %s", (fehlt,)).fetchone() == (0,)
