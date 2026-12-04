"""Tests fuer deploy/db_zugang.py: SCRAM-Verifier, SQL ohne Klartext, DSN-Datei."""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import os
import sys

import pytest

from spaces.zugang.deploy import db_zugang

PASSWORT = "0123456789abcdef0123456789abcdef0123456789abcdef"
WERTE = ("# Kommentar\nZUGANG_DB_CONTAINER=db-container\nZUGANG_DB_HOST=127.0.0.1\n"
         "ZUGANG_DB_PORT=5432\nZUGANG_DB_NAME=postgres\nZUGANG_BETREIBER=\n")


@pytest.fixture()
def dienst(tmp_path):
    (tmp_path / "laufzeit").mkdir()
    (tmp_path / "laufzeit" / "werte.env").write_text(WERTE, encoding="utf-8")
    return tmp_path


def test_scram_verifier_gegen_das_beispiel_aus_rfc_7677():
    """Der Austausch aus RFC 7677 (Nutzer `user`, Passwort `pencil`) muss mit dem Verifier aufgehen."""
    salz = base64.b64decode("W22ZaJ0SNY7soEsUEjb6gQ==")
    kopf, schluessel = db_zugang.scram_verifier("pencil", salz, 4096).split("$")[1:]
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
    assert db_zugang.main(["x", "sql"], io.StringIO(PASSWORT + "\n"), aus) == 0
    sql = aus.getvalue()
    assert PASSWORT not in sql and "SCRAM-SHA-256$4096:" in sql
    assert "ALTER ROLE zugang_dienst WITH LOGIN NOINHERIT PASSWORD 'SCRAM-SHA-256$" in sql
    assert sql.index("RAISE EXCEPTION") < sql.index("ALTER ROLE")
    assert "CREATE ROLE" not in sql and "SUPERUSER" not in sql and "GRANT" not in sql
    with pytest.raises(db_zugang.ZugangsFehler):
        db_zugang.rollen_sql("geheim'; DROP SCHEMA zugang; --")


@pytest.mark.parametrize("eingabe", ["", "\n", "kurz\n", "nicht-hex-" * 6 + "\n", PASSWORT + "'; --\n"])
def test_passwort_nur_in_der_erwarteten_form(eingabe, capsys):
    assert db_zugang.main(["x", "sql"], io.StringIO(eingabe), io.StringIO()) == 2
    assert eingabe.strip() == "" or eingabe.strip() not in capsys.readouterr().err


def test_dsn_schreiben(dienst):
    assert db_zugang.main(["x", "dsn-schreiben"], io.StringIO(PASSWORT + "\n"), io.StringIO(), dienst) == 0
    ziel = dienst / "laufzeit" / "dsn"
    assert ziel.read_bytes() == f"postgresql://zugang_dienst:{PASSWORT}@127.0.0.1:5432/postgres\n".encode()
    assert not (dienst / "laufzeit" / "dsn.neu").exists()
    if sys.platform != "win32":
        assert os.stat(ziel).st_mode & 0o777 == 0o600


def test_wert_nur_fuer_die_vier_namen_und_nie_ein_platzhalter(dienst, capsys):
    aus = io.StringIO()
    assert db_zugang.main(["x", "wert", "ZUGANG_DB_CONTAINER"], None, aus, dienst) == 0
    assert aus.getvalue() == "db-container\n"
    assert db_zugang.main(["x", "wert", "ZUGANG_BETREIBER"], None, io.StringIO(), dienst) == 2
    (dienst / "laufzeit" / "werte.env").write_text("ZUGANG_DB_HOST=<DB-HOST>\n", encoding="utf-8")
    assert db_zugang.main(["x", "wert", "ZUGANG_DB_HOST"], None, io.StringIO(), dienst) == 2
    assert db_zugang.main(["x", "dsn-schreiben"], io.StringIO(PASSWORT + "\n"), io.StringIO(), dienst) == 2
    assert not (dienst / "laufzeit" / "dsn").exists()
    fehler = capsys.readouterr().err
    assert "<DB-HOST>" not in fehler and PASSWORT not in fehler


def test_ohne_werte_datei_und_mit_falschem_aufruf(tmp_path, capsys):
    assert db_zugang.main(["x", "wert", "ZUGANG_DB_NAME"], None, io.StringIO(), tmp_path) == 2
    assert db_zugang.main(["x"], None, io.StringIO(), tmp_path) == 2
    assert db_zugang.main(["x", "sql", "zuviel"], io.StringIO(PASSWORT), io.StringIO(), tmp_path) == 2
