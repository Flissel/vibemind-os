"""Statische Tests des Schemas: Die SQL-Datei wird nur als Text gelesen (keine Datenbank).

Ob das SQL auf der echten Datenbank laeuft, zeigt erst das Einspielen und deploy/speicher_probe.py.
"""
from __future__ import annotations

import ast
import inspect
import re
import textwrap
from pathlib import Path

from spaces.zugang import speicher
from spaces.zugang.tests.hilfen import SpeicherImGedaechtnis

DIENST = Path(__file__).resolve().parents[1]
SQL = (DIENST / "db" / "001_zugang.sql").read_text(encoding="utf-8")
ZURUECK = (DIENST / "db" / "rueckweg" / "001_zugang_zurueck.sql").read_text(encoding="utf-8")
OHNE_KOMMENTAR = "\n".join(z for z in SQL.splitlines() if not z.lstrip().startswith("--"))
_KEIN_SPALTENNAME = {"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"}


def tabellen() -> dict[str, tuple[str, ...]]:
    gefunden: dict[str, tuple[str, ...]] = {}
    for name, rumpf in re.findall(r"CREATE TABLE zugang\.(\w+) \((.*?)\n\);", OHNE_KOMMENTAR, flags=re.S):
        spalten = [z.split()[0] for z in rumpf.splitlines() if z.strip()]
        gefunden[name] = tuple(s for s in spalten if s not in _KEIN_SPALTENNAME)
    return gefunden


def test_spalten_im_gleichstand_mit_dem_code():
    assert tabellen() == speicher.SPALTEN


def test_jede_tabelle_traegt_die_organisation():
    for name, spalten in tabellen().items():
        if name != "organisation":
            assert "org_id" in spalten, name


_SQL_WORTE = {
    "select", "from", "where", "and", "order", "by", "insert", "into", "values", "returning", "update",
    "set", "delete", "join", "on", "is", "not", "null", "in", "conflict", "do", "excluded", "now",
    "to_timestamp", "extract", "epoch", "text", "uuid", "zugang", "s", "o", "m",
    "case", "when", "then", "end",
}


def sql_saetze() -> list[str]:
    """Alle SQL-Saetze von PgSpeicher; nebeneinander stehende Zeichenketten sind schon zusammengefuegt."""
    baum = ast.parse(textwrap.dedent(inspect.getsource(speicher.PgSpeicher)))
    return [k.value for k in ast.walk(baum) if isinstance(k, ast.Constant) and isinstance(k.value, str)
            and re.match(r"(select|insert|update|delete) ", k.value)]


def test_code_nennt_nur_vorhandene_tabellen_und_spalten():
    saetze = sql_saetze()
    assert len(saetze) >= 20
    bekannt = _SQL_WORTE | set(speicher.SPALTEN) | {s for spalten in speicher.SPALTEN.values() for s in spalten}
    for satz in saetze:
        assert set(re.findall(r"zugang\.(\w+)", satz)) <= set(speicher.SPALTEN), satz
        ohne_werte = re.sub(r"'[^']*'", "", satz)
        for wort in re.findall(r"[a-z_][a-z_0-9]*", ohne_werte):
            assert wort in bekannt, (wort, satz)


def test_jeder_satz_ausser_den_drei_nachschlage_wegen_traegt_die_organisation():
    ohne = [s for s in sql_saetze() if "org_id" not in s and "zugang.organisation" not in s]
    # Erlaubt ohne Organisation: Nachschlagen ueber den Hash, Aendern einer Einladung ueber ihre Kennung
    # und das Merkmal "Passwort gesetzt", das am Konto haengt und nur gesetzt, nie geloescht wird.
    aktivieren = "update zugang.mitglied set aktiviert_am = now() where konto_kennung = %s::uuid and aktiviert_am is null"
    for satz in ohne:
        assert ("sha256 = %s" in satz or ("zugang.einladung" in satz and "id = %s::uuid" in satz)
                or satz == aktivieren), satz
    assert aktivieren in ohne


def test_nur_abfrage_parameter():
    quelle = inspect.getsource(speicher.PgSpeicher)
    assert 'f"' not in quelle and ".format(" not in quelle and '" %' not in quelle


def test_keine_rechte_fuer_die_daten_schnittstelle():
    for zeile in OHNE_KOMMENTAR.splitlines():
        if re.search(r"\b(anon|authenticated|PUBLIC)\b", zeile):
            assert zeile.lstrip().startswith("REVOKE"), zeile
    assert "REVOKE ALL ON SCHEMA zugang FROM PUBLIC, anon, authenticated;" in SQL
    assert "REVOKE ALL ON ALL TABLES IN SCHEMA zugang FROM PUBLIC, anon, authenticated;" in SQL


def test_kein_kennwort_und_keine_anmeldung_im_sql():
    assert not re.search(r"password", OHNE_KOMMENTAR, flags=re.I)
    assert "CREATE ROLE zugang_dienst NOLOGIN;" in SQL


def test_eine_transaktion():
    assert OHNE_KOMMENTAR.strip().startswith("BEGIN;") and OHNE_KOMMENTAR.strip().endswith("COMMIT;")


def test_rueckweg_fasst_nur_das_eigene_schema_an():
    befehle = [z.strip() for z in ZURUECK.splitlines() if z.strip() and not z.lstrip().startswith("--")]
    assert befehle == ["BEGIN;", "DROP SCHEMA zugang CASCADE;", "DROP ROLE IF EXISTS zugang_dienst;", "COMMIT;"]


def test_speicher_im_gedaechtnis_hat_dieselben_methoden():
    def methoden(klasse) -> dict[str, list[str]]:
        return {n: list(inspect.signature(f).parameters)
                for n, f in inspect.getmembers(klasse, inspect.isfunction) if not n.startswith("_")}

    protokoll = methoden(speicher.Speicher)
    assert methoden(speicher.PgSpeicher) == protokoll
    assert methoden(SpeicherImGedaechtnis) == protokoll
