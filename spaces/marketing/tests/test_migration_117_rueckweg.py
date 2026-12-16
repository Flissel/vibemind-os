"""Rueckweg zu Migration 117 (db/rueckweg/117_video_setup_zurueck.sql).

Statisch: laeuft immer, ohne Datenbank. Die Namen dessen, was zurueckzunehmen ist, liest der Test aus 117 selbst.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette wie test_migration_117 bis 116, dazu die
Loesch-Funktion aus 110 (Stand vor 117 im Betrieb), 117 selbst nicht. Proben mit Daten laufen in einer Transaktion
mit ROLLBACK; die Proben mit den echten Dateien (eigene Transaktion, COMMIT) enden wieder auf dem Stand vor 117. Nie
gegen eine echte Datenbank.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres
from spaces.marketing.tests.test_migration_117 import (
    ALLGEMEIN_DA, ALT_SPEICHERN, DB, LOESCHEN, M096, M098, M099, M100, M101, M102, M106, M110, M112, M115, M116, M117,
    SPERRE, SPERREN_ERSTER_LAUF, UNTERBAU_112, UNTERBAU_117, VERIFY, WERK_SQL, _anlegen, _code_zeilen, _definition,
    _lauf, _ohne_kommentare, _ohne_rumpfe, _pruefe, _speichern, _sperren,
)

RUECKWEG = DB / "rueckweg" / "117_video_setup_zurueck.sql"
KOPF = "-- Rueckweg zu 117_video_setup.sql: "


def _rueckweg() -> str:
    return RUECKWEG.read_text(encoding="utf-8")


def _was_117_anlegt() -> tuple[list[str], list[tuple[str, str]], dict[str, str], list[tuple[str, str]]]:
    """Tabellen, Spalten (Tabelle, Spalte), neue Funktionen (Name -> Signatur mit Typen) und Regeln an vorhandenen
    Tabellen (Tabelle, Name) aus 117."""
    code = _ohne_kommentare(M117.read_text(encoding="utf-8"))
    tabellen = re.findall(r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+marketing\.(\w+)\s*\(", code)
    spalten = re.findall(r"ALTER\s+TABLE\s+marketing\.(\w+)\s+ADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\s+(\w+)", code)
    regeln = re.findall(r"ALTER\s+TABLE\s+marketing\.(\w+)\s+ADD\s+CONSTRAINT\s+(\w+)", code)
    funktionen = {}
    for name, parameter in re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.(\w+)\(([^)]*)\)", code):
        if name != LOESCHEN:
            typen = ", ".join(" ".join(p.split()[1:]) for p in parameter.split(","))
            funktionen[name] = f"marketing.{name}({typen})"
    return tabellen, spalten, funktionen, regeln


# --- statisch --------------------------------------------------------------------------------------------------------

def test_rueckweg_kopf_und_eine_transaktion():
    r = _rueckweg()
    assert r.startswith(KOPF)
    zeilen = _code_zeilen(r)
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_rueckweg_nennt_alles_aus_117():
    tabellen, spalten, funktionen, regeln = _was_117_anlegt()
    assert tabellen and spalten and funktionen
    assert regeln == [("mandanten", SPERRE)]
    oben = _ohne_rumpfe(_rueckweg())
    # genau das, was 117 anlegt, und nichts sonst
    drops = re.findall(r"^DROP\s+(TABLE|FUNCTION)\s+IF\s+EXISTS\s+([^;]+);$", oben, flags=re.MULTILINE)
    # einzige benannte Ausnahme: die Alt-Signatur von video_setup_speichern (acht Parameter, frueher Stand des
    # Zweigs), die 117 selbst abraeumt; der Rueckweg nimmt sie ebenfalls mit
    assert ALT_SPEICHERN not in funktionen.values()
    assert sorted(drops) == sorted([("TABLE", f"marketing.{t}") for t in tabellen]
                                   + [("FUNCTION", sig) for sig in funktionen.values()]
                                   + [("FUNCTION", ALT_SPEICHERN)])
    assert len(re.findall(r"\bDROP\b", oben)) == len(drops) + len(spalten) + len(regeln)
    for tabelle, spalte in spalten:
        assert f"ALTER TABLE marketing.{tabelle} DROP COLUMN IF EXISTS {spalte};" in oben, spalte
    for tabelle, regel in regeln:
        assert oben.count(f"ALTER TABLE marketing.{tabelle} DROP CONSTRAINT IF EXISTS {regel};") == 1, regel
    assert len(re.findall(r"\bALTER\s+TABLE\b", oben)) == len(spalten) + len(regeln)
    assert re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.(\w+)\(", oben) == [LOESCHEN]
    for muster in (r"\bCASCADE\b", r"\bCREATE\s+(TABLE|INDEX|VIEW)\b", r"\bTRUNCATE\b", r"\bRENAME\b", r"\bGRANT\b",
                   r"\bREVOKE\b", r"\b(INSERT|UPDATE|DELETE)\b"):
        assert not re.search(muster, oben, flags=re.IGNORECASE), muster


KOPF_SPERREN_RUECKWEG = (
    "-- Sperren an vorhandenen Tabellen, jede vom Befehl bis COMMIT: ACCESS EXCLUSIVE (auch Lesen wartet) an\n"
    "--   marketing.video_szenen ab DROP COLUMN figur und an marketing.mandanten ab dem ersten DROP TABLE einer Tabelle,\n"
    "--   die auf die Marken zeigt (Postgres nimmt dabei deren Fremdschluessel-Trigger an mandanten weg); liegt 117 nicht\n"
    "--   vor, erst ab dem Wegnehmen der Regel mandanten_id_nicht_allgemein, der letzten Anweisung vor COMMIT. Laeuft die\n"
    "--   Sperrfrist (lock_timeout 5 s) ab, bricht alles ab und kann wiederholt werden; das Zeitfenster fuer den ganzen\n"
    "--   Rueckweg waehlen.")


def test_rueckweg_regel_zuletzt_und_kopf_nennt_sperren():
    """Das Wegnehmen der Regel an den Marken ist die letzte Anweisung vor COMMIT (Fix-Runde 1, gleiche Ordnung wie
    117); der Kopf nennt die Sperren an vorhandenen Tabellen."""
    r = _rueckweg()
    assert _code_zeilen(r)[-2:] == [f"ALTER TABLE marketing.mandanten DROP CONSTRAINT IF EXISTS {SPERRE};", "COMMIT;"]
    kopf = r[:r.index("\nBEGIN;\n")]
    assert kopf.count(KOPF_SPERREN_RUECKWEG) == 1 and "kurz exklusiv" not in kopf


def test_rueckweg_loeschfunktion_ist_110():
    r = _rueckweg()
    assert _definition(r, LOESCHEN) == _definition(M110.read_text(encoding="utf-8"), LOESCHEN)
    assert r.count(f"CREATE OR REPLACE FUNCTION marketing.{LOESCHEN}(") == 1


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")

# Je Zeile ein Eintrag: Spalten, Tabellen und Indizes (mit Rechten), Regeln, Funktionen (mit Rechten) und der
# Quelltext der Loesch-Funktion, in den Schemas, die die Kette anlegt.
SCHEMAS = "('marketing'::regnamespace, 'auftrag'::regnamespace)"
STAND = f"""
SELECT 'spalte ' || table_schema || '.' || table_name || '.' || column_name || ' ' || data_type AS x
  FROM information_schema.columns WHERE table_schema IN ('marketing', 'auftrag')
UNION ALL
SELECT 'objekt ' || c.oid::regclass::text || ' ' || c.relkind::text || ' ' || coalesce(c.relacl::text, '-')
  FROM pg_class c WHERE c.relnamespace IN {SCHEMAS}
UNION ALL
SELECT 'regel ' || k.conrelid::regclass::text || ' ' || k.conname || ' ' || pg_get_constraintdef(k.oid)
  FROM pg_constraint k WHERE k.connamespace IN {SCHEMAS}
UNION ALL
SELECT 'funktion ' || p.oid::regprocedure::text || ' ' || coalesce(p.proacl::text, '-')
  FROM pg_proc p WHERE p.pronamespace IN {SCHEMAS}
UNION ALL
SELECT 'loeschen ' || md5(pg_get_functiondef('marketing.{LOESCHEN}(text, text, text)'::regprocedure))
"""


def _ohne_klammer(p: Path) -> str:
    return zusammensetzen([str(p)]).removeprefix("BEGIN;\n").removesuffix("\nROLLBACK;\n")


def _stand(pg) -> str:
    return pg.ausfuehren(f"SELECT x FROM ({STAND}) s ORDER BY x;")


def _stand_gleich(vorher: str) -> str:
    """DO-Block: der Stand gleicht der Tabelle vorher (pg_temp); sonst Abbruch mit den Unterschieden."""
    return (f"DO $$ DECLARE d text; BEGIN\n"
            f"  SELECT string_agg(u, '; ' ORDER BY u) INTO d FROM (\n"
            f"    SELECT 'fehlt: ' || x AS u FROM (SELECT x FROM {vorher} EXCEPT ALL SELECT x FROM ({STAND}) a) f\n"
            f"    UNION ALL\n"
            f"    SELECT 'neu: ' || x FROM (SELECT x FROM ({STAND}) b EXCEPT ALL SELECT x FROM {vorher}) g) z;\n"
            f"  IF d IS NOT NULL THEN RAISE EXCEPTION 'Stand ungleich: %', d; END IF;\nEND $$;\n")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg117r") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (UNTERBAU_112, UNTERBAU_117, M096, M098, M099, M100, M101, M102, M106, M112, M115, M116):
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        # die Loesch-Funktion, wie sie vor 117 im Betrieb steht
        p.ausfuehren(_definition(M110.read_text(encoding="utf-8"), LOESCHEN) + "\n")
        yield p
    assert not (ordner / "postmaster.pid").exists()


@pytest.fixture(scope="module")
def stand116(pg):
    return _stand(pg)


@_OHNE_PG
def test_rueckweg_stellt_stand_vor_117_her(pg, stand116):
    """117 mit Daten in allen vier Tabellen und der Spalte, dann Rueckweg: Stand wie vorher, Marken und Clips bleiben,
    die Loesch-Funktion aus 110 laeuft ohne die Tabellen aus 117."""
    assert _stand(pg) == stand116
    meldung = "'[{\"kennung\": \"AbCdEfGh1234\", \"name\": \"Probe\"}]'::jsonb"
    _lauf(pg, f"CREATE TEMP TABLE stand_vor AS {STAND};\n"
          + WERK_SQL + "CREATE TEMP TABLE s117r AS SELECT pg_temp.werk117('p117r') AS s;\n"
          + _ohne_klammer(M117)
          + _pruefe("to_regclass('marketing.video_setup') IS NOT NULL", "117 nicht eingespielt")
          + f"SELECT {_anlegen('fig_b', 'markeb')};\n"
          + "SELECT marketing.video_figur_freigabe_setzen('fig_b', 'markeb', true, 'Betreiber');\n"
          + "SELECT " + _speichern("vibemind", figur="'fig_b'") + ";\n"
          + f"SELECT marketing.video_gemeldet_setzen('stimme', {meldung});\n"
          + "SELECT marketing.video_figur_vorschlag_anlegen('vibemind', 'x', '', '', 'Agent');\n"
          + _pruefe("marketing.video_clip_figur_setzen((SELECT s FROM s117r), (SELECT variante FROM "
                    "marketing.video_szenen WHERE id = (SELECT s FROM s117r)), 'fig_b')", "Clip-Figur")
          + _ohne_klammer(RUECKWEG)
          + _stand_gleich("stand_vor")
          + _pruefe("(SELECT count(*) FROM marketing.mandanten) = 3", "Marken angefasst")
          + _pruefe("(SELECT clip_datei FROM marketing.video_szenen WHERE id = (SELECT s FROM s117r)) = 'probe.mp4'",
                    "Clip angefasst")
          + _pruefe(f"marketing.{LOESCHEN}('markeb', 'markeb', 'Betreiber')->>'mandant' = 'markeb'",
                    "Loeschen scheitert")
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'markeb')", "Marke nicht geloescht"),
          "rueckweg")
    assert _stand(pg) == stand116


@_OHNE_PG
def test_rueckweg_zweimal(pg, stand116):
    """Die echten Dateien, jede in ihrer eigenen Transaktion: 117, dann der Rueckweg zweimal."""
    assert _stand(pg) == stand116
    pg.ausfuehren(M117.read_text(encoding="utf-8"))
    assert _stand(pg) != stand116
    pg.ausfuehren(_rueckweg())
    assert _stand(pg) == stand116
    pg.ausfuehren(_rueckweg())
    assert _stand(pg) == stand116


@_OHNE_PG
def test_117_nach_rueckweg_wieder_einspielbar(pg, stand116):
    assert "verify_117 ok" in pg.ausfuehren(zusammensetzen([str(M117), str(RUECKWEG), str(M117), str(VERIFY)]))
    assert _stand(pg) == stand116


ALT_ANLEGEN = f"CREATE FUNCTION {ALT_SPEICHERN} RETURNS jsonb LANGUAGE sql AS $$ SELECT NULL::jsonb $$;"
SPEICHERN_DA = ("SELECT p.oid::regprocedure::text AS x FROM pg_proc p "
                "WHERE p.pronamespace = 'marketing'::regnamespace AND p.proname = 'video_setup_speichern' ORDER BY 1;")


@_OHNE_PG
def test_117_raeumt_alte_signatur_ab(pg, stand116):
    """Ein frueher Stand des Zweigs liess video_setup_speichern mit acht Parametern liegen: 117 nimmt sie weg, danach
    gibt es genau eine, die mit sechs Parametern. Der Rueckweg nimmt beide."""
    assert _stand(pg) == stand116
    pg.ausfuehren(ALT_ANLEGEN)
    pg.ausfuehren(M117.read_text(encoding="utf-8"))
    da = pg.ausfuehren(SPEICHERN_DA)
    assert [z.strip() for z in da.splitlines() if "video_setup_speichern" in z] == [
        "marketing.video_setup_speichern(text,text,text,boolean,text,text)"]
    # derselbe Fall fuer den Rueckweg: die Alt-Signatur liegt neben der neuen
    pg.ausfuehren(ALT_ANLEGEN)
    pg.ausfuehren(_rueckweg())
    assert "video_setup_speichern" not in pg.ausfuehren(SPEICHERN_DA)
    assert _stand(pg) == stand116


ALLGEMEIN_ANLEGEN = "INSERT INTO marketing.mandanten (id, name) VALUES ('allgemein', 'Probe');"
SPERRE_DA = ("SELECT 'sperre ' || count(*) AS x FROM pg_constraint "
             f"WHERE conrelid = 'marketing.mandanten'::regclass AND conname = '{SPERRE}';")


@_OHNE_PG
def test_117_bricht_ab_wenn_marke_allgemein_da(pg, stand116):
    """Liegt vor 117 schon eine Marke 'allgemein', bricht 117 mit genau dem festen Satz ab; nichts bleibt halb
    stehen (keine Tabelle video_setup, keine Sperre)."""
    assert _stand(pg) == stand116
    pg.ausfuehren(ALLGEMEIN_ANLEGEN)
    try:
        with pytest.raises(RuntimeError) as e:
            pg.ausfuehren(M117.read_text(encoding="utf-8"))
        assert f"ERROR:  {ALLGEMEIN_DA}" in str(e.value)
        assert SPERRE not in str(e.value)
        assert "f" in pg.ausfuehren("SELECT to_regclass('marketing.video_setup') IS NOT NULL AS da;").split()
        assert "sperre 0" in pg.ausfuehren(SPERRE_DA)
    finally:
        pg.ausfuehren("DELETE FROM marketing.mandanten WHERE id = 'allgemein';")
    assert _stand(pg) == stand116


@_OHNE_PG
def test_rueckweg_nimmt_sperre_allgemein(pg, stand116):
    """Nach 117 scheitert eine Marke 'allgemein'; nach dem Rueckweg ist die Sperre weg und sie liesse sich anlegen."""
    assert _stand(pg) == stand116
    pg.ausfuehren(M117.read_text(encoding="utf-8"))
    assert "sperre 1" in pg.ausfuehren(SPERRE_DA)
    with pytest.raises(RuntimeError) as e:
        pg.ausfuehren(ALLGEMEIN_ANLEGEN)
    assert SPERRE in str(e.value)
    pg.ausfuehren(_rueckweg())
    assert "sperre 0" in pg.ausfuehren(SPERRE_DA)
    _lauf(pg, ALLGEMEIN_ANLEGEN + _pruefe("EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'allgemein')",
                                          "allgemein nicht angelegt"), "allgemein nach rueckweg")
    assert _stand(pg) == stand116


@_OHNE_PG
def test_sperren_wie_in_den_koepfen(pg, stand116):
    """Gemessen in pg_locks vor COMMIT: 117 beim ersten Lauf (dazu die Fremdschluessel), der Rueckweg nach 117 und
    ohne 117 davor. Nur Tabellen, die es vor 117 gab."""
    assert _stand(pg) == stand116
    assert _sperren(pg, M117) == SPERREN_ERSTER_LAUF
    beide = ["marketing.mandanten AccessExclusiveLock", "marketing.video_szenen AccessExclusiveLock"]
    assert _sperren(pg, RUECKWEG) == beide                                 # ohne 117 davor
    pg.ausfuehren(M117.read_text(encoding="utf-8"))
    try:
        assert _sperren(pg, RUECKWEG) == beide                             # nach 117
    finally:
        pg.ausfuehren(_rueckweg())
    assert _stand(pg) == stand116


@_OHNE_PG
def test_rueckweg_ohne_117(pg, stand116):
    assert _stand(pg) == stand116
    pg.ausfuehren(_rueckweg())
    assert _stand(pg) == stand116
