"""Migration 114 (Kennung einer Marke vorgeben, neue Kennungen ohne Unterstrich), verify_114 und ihr Rueckweg.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau wie test_migration_110 (unterbau_110), darauf 086, dann
114 zweimal (wiederholbar). Jeder Einzeltest laeuft in einer eigenen Transaktion mit ROLLBACK. Nie gegen eine echte
Datenbank. Nur erfundene Marken (acme, markeb).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres

DB = Path(__file__).resolve().parents[1] / "db"
HILFEN = Path(__file__).resolve().parent / "hilfen"
M086 = DB / "086_marke_einrichtung.sql"
V086 = DB / "verify_086.sql"
M114 = DB / "114_marke_kennung.sql"
VERIFY = DB / "verify_114.sql"
RUECKWEG = DB / "rueckweg" / "114_marke_kennung_zurueck.sql"
UNTERBAU = HILFEN / "unterbau_110.sql"

KOPF = "-- RUNBOOK: nach 086. Idempotent, eine Transaktion. Danach verify_114 (in ROLLBACK)."

ZWEI = "marketing.pult_mandant_einrichten(text, text)"
DREI = "marketing.pult_mandant_einrichten(text, text, text)"

# Saetze (P0001)
UNGUELTIG = "Ungültige Kennung"                    # wie marke.KENNUNG_UNGUELTIG
SCHON_EINGERICHTET = "Diese Marke ist schon eingerichtet"
ABGESCHALTET = "Diese Marke ist abgeschaltet"
NAME_AKTIV = "Diese Marke gibt es schon – bitte im normalen Marken-Chat weiterarbeiten"     # wie 086
NAME_INAKTIV = "Eine inaktive Marke mit diesem Namen gibt es schon"                          # wie 086

_KLAMMER = re.compile(r"^[ \t]*(BEGIN|COMMIT|ROLLBACK)[ \t]*;[ \t]*$", re.IGNORECASE | re.MULTILINE)


def _sql() -> str:
    return M114.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _funktion(s: str, kopf: str) -> str:
    """Der Block ab "CREATE OR REPLACE FUNCTION <kopf>" bis einschliesslich "END $$;"."""
    start = s.index("CREATE OR REPLACE FUNCTION " + kopf)
    return s[start:s.index("END $$;", start) + len("END $$;")]


# --- Dateien ----------------------------------------------------------------------------------------------------------

def test_114_hat_rueckweg_und_verify():
    for p in (M114, VERIFY, RUECKWEG):
        assert p.is_file(), p
    assert _sql().splitlines()[0] == KOPF
    zeilen = _code_zeilen(_sql())
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1
    r = _code_zeilen(RUECKWEG.read_text(encoding="utf-8"))
    assert r[0] == "BEGIN;" and r[-1] == "COMMIT;"


def test_114_aendert_086_nicht():
    """086 gilt fuer sich (Ruling R2): ihre Kennungen mit Unterstrich und verify_086 bleiben, wie sie sind."""
    alt = M086.read_text(encoding="utf-8")
    assert "v := btrim(regexp_replace(v, '[^a-z0-9]+', '_', 'g'), '_');" in alt
    assert "IF v !~ '^[a-z]' THEN v := 'm_' || v; END IF;" in alt
    assert "v_id := left(v_basis, 31 - char_length('_' || v_n)) || '_' || v_n;" in alt
    v = V086.read_text(encoding="utf-8")
    assert "IF v IS DISTINCT FROM 'mueller_soehne_gmbh'" in v
    assert "r->>'id' <> 'probe_086_d_2'" in v


def test_114_nur_funktionen_keine_tabellen():
    code = _ohne_kommentare(_sql())
    for muster in (r"ALTER\s+TABLE", r"CREATE\s+TABLE", r"\bDROP\b", r"SECURITY\s+DEFINER", r"\bSET\s+search_path",
                   r"\bDELETE\b", r"\bTRUNCATE\b"):
        assert not re.search(muster, code, flags=re.IGNORECASE), muster
    geschrieben = set(re.findall(r"\b(?:INSERT\s+INTO|UPDATE)\s+marketing\.(\w+)", code))
    assert geschrieben == {"mandanten"}
    koepfe = re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+(marketing\.\w+\([^)]*\))", code)
    assert koepfe == ["marketing._mandant_id_aus_name(p_name text)",
                      "marketing.pult_mandant_einrichten(p_name text, p_von text)",
                      "marketing.pult_mandant_einrichten(p_name text, p_von text, p_kennung text)"]


def test_114_rechte():
    code = _ohne_kommentare(_sql())
    assert f"REVOKE ALL ON FUNCTION {DREI} FROM PUBLIC;" in code
    # GRANT EXECUTE an die Rollen, die die Form mit zwei Argumenten ausfuehren duerfen (ohne PUBLIC)
    assert f"'{ZWEI}'::regprocedure" in code
    assert "GRANT EXECUTE ON FUNCTION marketing.pult_mandant_einrichten(text, text, text) TO %s" in code


def test_114_kennung_regel_und_saetze():
    drei = _ohne_kommentare(_funktion(_sql(), "marketing.pult_mandant_einrichten(p_name text, p_von text, "
                                               "p_kennung text)"))
    assert "p_kennung !~ '^[a-z][a-z0-9]{1,30}$'" in drei
    for satz in (UNGUELTIG, SCHON_EINGERICHTET, ABGESCHALTET, NAME_AKTIV, NAME_INAKTIV):
        assert f"RAISE EXCEPTION '{satz}'" in drei, satz
    # dieselbe Sperre wie 086
    assert "PERFORM pg_advisory_xact_lock(hashtext('marketing.pult_mandant_einrichten'));" in drei
    # R4: laufende und abgebrochene Einrichtung fortsetzen wie 086
    einzeilig = re.sub(r"\s+", " ", drei)
    assert ("IF m.einrichtung IS NOT NULL THEN UPDATE marketing.mandanten SET einrichtung = 'laeuft' WHERE id = m.id; "
            "RETURN jsonb_build_object('id', m.id, 'name', m.name, 'fortgesetzt', true); END IF;") in einzeilig
    zwei = _ohne_kommentare(_funktion(_sql(), "marketing.pult_mandant_einrichten(p_name text, p_von text)"))
    assert "v_id := left(v_basis, 31 - char_length(v_n::text)) || v_n;" in zwei
    assert "'_'" not in zwei


def test_rueckweg_stellt_086_woertlich_her():
    alt = M086.read_text(encoding="utf-8")
    rueck = RUECKWEG.read_text(encoding="utf-8")
    for kopf in ("marketing._mandant_id_aus_name(p_name text)",
                 "marketing.pult_mandant_einrichten(p_name text, p_von text)"):
        assert _funktion(alt, kopf) in rueck, kopf
    assert f"DROP FUNCTION IF EXISTS {DREI};" in rueck


def test_verify_114_klammert_sich_selbst_in_rollback():
    v = VERIFY.read_text(encoding="utf-8")
    zeilen = _code_zeilen(v)
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "ROLLBACK;"
    code = _ohne_kommentare(v).upper()
    assert "COMMIT" not in code and "VACUUM" not in code
    assert code.count("ROLLBACK") == 1
    assert "RAISE NOTICE 'verify_114 ok';" in v
    for beispiel in ("'muellersoehnegmbh'", "'m3ddruck'", "'amarke'"):
        assert beispiel in v, beispiel
    assert DREI in v and ZWEI in v


# --- Wegwerf-Postgres -------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg114") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (UNTERBAU, M086, M114, M114):    # 114 zweimal: wiederholbar
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


def _marke(kennung: str, name: str, aktiv: bool, einrichtung: str | None = None) -> str:
    """Marke direkt einfuegen (alle Spalten, die verify_113 auch nennt)."""
    ein = "NULL" if einrichtung is None else f"'{einrichtung}'"
    von = "NULL" if einrichtung is None else "'probe'"
    return ("INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, einrichtung_stand, "
            f"eingerichtet_von) VALUES ('{kennung}', '{name}', {str(aktiv).lower()}, '{{}}', '{{}}', {ein}, '{{}}', "
            f"{von});\n")


def _lauf(pg, rumpf: str, name: str) -> str:
    aus = pg.ausfuehren("BEGIN;\n" + rumpf + f"\nDO $$ BEGIN RAISE NOTICE 'probe {name} ok'; END $$;\nROLLBACK;\n")
    assert f"probe {name} ok" in aus
    return aus


def _wirft(aufruf: str, satz: str) -> str:
    return (f"DO $$ BEGIN\n  PERFORM {aufruf};\n  RAISE EXCEPTION 'angenommen: {aufruf.replace(chr(39), '')}';\n"
            f"EXCEPTION WHEN raise_exception THEN\n  IF SQLSTATE <> 'P0001' OR SQLERRM IS DISTINCT FROM "
            f"'{satz.replace(chr(39), chr(39) * 2)}' THEN RAISE; END IF;\nEND $$;\n")


def _pruefe(bedingung: str, meldung: str) -> str:
    return f"DO $$ BEGIN IF ({bedingung}) IS NOT TRUE THEN RAISE EXCEPTION '{meldung}'; END IF; END $$;\n"


def _ohne_klammer(p: Path) -> str:
    return _KLAMMER.sub("", p.read_text(encoding="utf-8"))


@_OHNE_PG
def test_neue_kennung_ohne_unterstrich(pg):
    rumpf = ""
    for name, kennung in (("Müller & Söhne GmbH", "muellersoehnegmbh"), ("3D-Druck", "m3ddruck"), ("A", "amarke"),
                          ("  Straße -- Übung!  ", "strasseuebung"), ("", "mmarke")):
        aufruf = f"marketing._mandant_id_aus_name('{name}')"
        rumpf += _pruefe(f"{aufruf} = '{kennung}'", f"{kennung} falsch")
        rumpf += _pruefe(f"{aufruf} ~ '^[a-z][a-z0-9]{{1,30}}$'", f"{kennung} passt nicht")
    rumpf += _pruefe(f"marketing._mandant_id_aus_name(repeat('Abc', 20)) = left(repeat('abc', 20), 31)", "lang falsch")
    _lauf(pg, rumpf, "kennung")


@_OHNE_PG
def test_kollision_bekommt_ziffer(pg):
    _lauf(pg, _marke("muellersoehnegmbh", "Mueller und Soehne", True)
          + _pruefe("marketing.pult_mandant_einrichten('Müller & Söhne GmbH', 'Test')->>'id' = 'muellersoehnegmbh2'",
                    "zweite Kennung falsch")
          + _pruefe("marketing.pult_mandant_einrichten('Müller-Söhne GmbH', 'Test')->>'id' = 'muellersoehnegmbh3'",
                    "dritte Kennung falsch")
          # bei 31 Zeichen wird VOR der Ziffer gekuerzt
          + _marke(("x" * 31), "Lang Eins", True)
          + _pruefe(f"marketing.pult_mandant_einrichten('{'X' * 40}', 'Test')->>'id' = '{'x' * 30}2'",
                    "lange Kennung falsch"), "kollision")


@_OHNE_PG
def test_kennung_vorgegeben(pg):
    _lauf(pg, _pruefe("marketing.pult_mandant_einrichten('Marke B', ' Test ', 'markeb') = "
                      "'{\"id\":\"markeb\",\"name\":\"Marke B\",\"fortgesetzt\":false}'::jsonb", "Rueckgabe falsch")
          + _pruefe("(SELECT NOT aktiv AND einrichtung = 'laeuft' AND eingerichtet_von = 'Test' AND verteiler = '{}' "
                    "AND pflichtteil = '{\"impressum\":\"\",\"abmelde_hinweis\":\"\",\"vermittlerangaben\":\"\"}'::jsonb "
                    "FROM marketing.mandanten WHERE id = 'markeb')", "Zeile falsch"), "vorgegeben")


@_OHNE_PG
def test_kennung_vorgegeben_fortsetzen(pg):
    _lauf(pg, "SELECT marketing.pult_mandant_einrichten('Marke B', 'Test', 'markeb');\n"
          + _pruefe("marketing.pult_mandant_einrichten('Marke B', 'Test', 'markeb') = "
                    "'{\"id\":\"markeb\",\"name\":\"Marke B\",\"fortgesetzt\":true}'::jsonb", "Fortsetzen falsch")
          + _pruefe("(SELECT count(*) FROM marketing.mandanten) = 1", "zweite Zeile"), "fortsetzen")


@_OHNE_PG
def test_kennung_ungueltig(pg):
    rumpf = ""
    for kennung in ("'marke_b'", "'Mb'", "'m'", "'mark-b'", "'1markeb'", f"'{'m' * 32}'", "NULL", "''", "'markeb '"):
        rumpf += _wirft(f"marketing.pult_mandant_einrichten('Marke B', 'Test', {kennung})", UNGUELTIG)
    rumpf += _pruefe("NOT EXISTS (SELECT 1 FROM marketing.mandanten)", "trotzdem angelegt")
    # Name und Betreiber werden wie in 086 geprueft
    rumpf += _wirft("marketing.pult_mandant_einrichten('a<b', 'Test', 'markeb')", "Ungültiger Firmenname")
    rumpf += _wirft("marketing.pult_mandant_einrichten('Marke B', '  ', 'markeb')", "Ohne Namen keine Einrichtung")
    # genau 31 Zeichen gehen
    rumpf += _pruefe(f"marketing.pult_mandant_einrichten('Marke L', 'Test', '{'m' * 31}')->>'id' = '{'m' * 31}'",
                     "31 Zeichen")
    _lauf(pg, rumpf, "ungueltig")


@_OHNE_PG
def test_kennung_schon_aktiv(pg):
    _lauf(pg, _marke("markeb", "Marke B", True)
          + _wirft("marketing.pult_mandant_einrichten('Marke B', 'Test', 'markeb')", SCHON_EINGERICHTET)
          + _wirft("marketing.pult_mandant_einrichten('Ganz anders', 'Test', 'markeb')", SCHON_EINGERICHTET),
          "aktiv")


@_OHNE_PG
def test_kennung_abgeschaltet(pg):
    """Abgeschaltet ist nur eine inaktive Marke ohne Einrichtung (einrichtung IS NULL)."""
    _lauf(pg, _marke("markeb", "Marke B", False)
          + _wirft("marketing.pult_mandant_einrichten('Marke B', 'Test', 'markeb')", ABGESCHALTET)
          + _wirft("marketing.pult_mandant_einrichten('Ganz anders', 'Test', 'markeb')", ABGESCHALTET)
          + _pruefe("(SELECT NOT aktiv AND einrichtung IS NULL FROM marketing.mandanten WHERE id = 'markeb')",
                    "abgeschaltet veraendert"), "abgeschaltet")


@_OHNE_PG
def test_kennung_abgebrochen_wird_fortgesetzt(pg):
    """R4: eine abgebrochene Einrichtung mit dieser Kennung wird fortgesetzt wie in 086 (wieder laeuft)."""
    _lauf(pg, _marke("markeb", "Marke B", False, "abgebrochen")
          + _pruefe("marketing.pult_mandant_einrichten('Marke B', 'Test', 'markeb') = "
                    "'{\"id\":\"markeb\",\"name\":\"Marke B\",\"fortgesetzt\":true}'::jsonb", "Rueckgabe falsch")
          + _pruefe("(SELECT NOT aktiv AND einrichtung = 'laeuft' FROM marketing.mandanten WHERE id = 'markeb')",
                    "nicht wieder laeuft")
          + _pruefe("(SELECT count(*) FROM marketing.mandanten) = 1", "zweite Zeile")
          # ein weiterer Aufruf setzt die nun laufende Einrichtung fort
          + _pruefe("(marketing.pult_mandant_einrichten('Marke B', 'Test', 'markeb')->>'fortgesetzt')::boolean",
                    "zweites Fortsetzen falsch"), "abgebrochen")


@_OHNE_PG
def test_kennung_name_einer_anderen_marke(pg):
    _lauf(pg, _marke("acme", "Acme", True) + _marke("acmealt", "Acme Alt", False)
          + _wirft("marketing.pult_mandant_einrichten(' acme ', 'Test', 'markeb')", NAME_AKTIV)
          + _wirft("marketing.pult_mandant_einrichten('ACME ALT', 'Test', 'markeb')", NAME_INAKTIV)
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'markeb')", "trotzdem angelegt"),
          "name")


@_OHNE_PG
def test_114_zweimal(pg):
    # 114 lief im Fixture zweimal; verify allein (klammert sich selbst) und wie die Probe gegen die echte DB
    assert "verify_114 ok" in pg.ausfuehren(VERIFY.read_text(encoding="utf-8"))
    assert "verify_114 ok" in pg.ausfuehren(zusammensetzen([str(M114), str(VERIFY)]))
    rest = pg.ausfuehren("SELECT count(*) FROM marketing.mandanten;")
    assert re.findall(r"^\s*(\d+)\s*$", rest, flags=re.MULTILINE) == ["0"]


@_OHNE_PG
def test_114_rechte_wie_zwei_argumente(pg):
    """Wer die Form mit zwei Argumenten ausfuehren darf, darf es auch mit drei; PUBLIC nicht."""
    _lauf(pg, "CREATE ROLE probe_114_dienst NOLOGIN;\nCREATE ROLE probe_114_fremd NOLOGIN;\n"
          + f"GRANT EXECUTE ON FUNCTION {ZWEI} TO probe_114_dienst;\n"
          + _ohne_klammer(M114)
          + _pruefe(f"has_function_privilege('probe_114_dienst', '{DREI}', 'EXECUTE')", "Dienst ohne Recht")
          + _pruefe(f"NOT has_function_privilege('probe_114_fremd', '{DREI}', 'EXECUTE')", "PUBLIC hat Recht")
          + _ohne_klammer(VERIFY), "rechte")


@_OHNE_PG
def test_114_rueckweg(pg):
    _lauf(pg, _ohne_klammer(RUECKWEG)
          + _pruefe(f"to_regprocedure('{DREI}') IS NULL", "Form mit drei Argumenten noch da")
          + _pruefe(f"to_regprocedure('{ZWEI}') IS NOT NULL", "Form mit zwei Argumenten fehlt")
          + _pruefe("marketing.pult_mandant_einrichten('Marke B', 'Test')->>'id' = 'marke_b'", "nicht marke_b")
          + _pruefe("marketing._mandant_id_aus_name('Müller & Söhne GmbH') = 'mueller_soehne_gmbh'", "alte Regel fehlt"),
          "rueckweg")
