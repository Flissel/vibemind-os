"""117 und 118 nach 121 erneut eingespielt, dann wieder 121 (Regel im Kopf von 121: 117 nie ohne danach 121).

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette bis 120, dann 121. Der Test schreibt fest und
raeumt danach auf. Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres
from spaces.marketing.tests.test_migration_117 import DB, M117, _ohne_kommentare
from spaces.marketing.tests.test_migration_118 import KETTE_BIS_117, M118
from spaces.marketing.tests.test_migration_119 import M119
from spaces.marketing.tests.test_migration_120 import M120
from spaces.marketing.tests.test_migration_121 import ERSETZT, M121, PERSON_FREIGABE, REGEL, VERIFY


def test_regel_nennt_die_herkunft_der_ersetzten():
    """Die drei ersetzten Funktionen stehen zuletzt in 117 (keine Migration zwischen 117 und 121 schreibt sie neu):
    genau 117 erneut eingespielt nimmt die Felder fuer Personen wieder heraus."""
    for name in ERSETZT:
        assert name in REGEL, name
        quellen = [p.name[:3] for p in sorted(DB.glob("[0-9][0-9][0-9]_*.sql")) if p.name[:3] < "121"
                   and re.search(rf"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.{name}\(",
                                 _ohne_kommentare(p.read_text(encoding="utf-8")))]
        assert quellen == ["117"], (name, quellen)
    assert REGEL.endswith("117 nie ohne danach 121.")


_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg121r") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (*KETTE_BIS_117, M118, M119, M120, M121):
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


AUFBAU = (
    "INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung_stand) VALUES "
    "('vibemind', 'Vibemind', true, '{}', '{}', '{}');\n"
    "SELECT marketing.video_figur_person_anlegen('person_r', 'Moderation', 'vibemind', repeat('c', 64), "
    "'Probe Person', 'eigene', 'ende', 'Betreiber');\n"
    "SELECT marketing.video_setup_speichern('vibemind', NULL, 'person_r', false, NULL, 'Betreiber');\n")
AUFRAEUMEN = ("DELETE FROM marketing.video_setup WHERE mandant = 'vibemind';\n"
              "DELETE FROM marketing.video_figuren WHERE besitzer = 'vibemind';\n"
              "DELETE FROM marketing.mandanten WHERE id = 'vibemind';\n")
ZEILE = ("SELECT 'zeile=' || concat_ws('|', art, quelle, bilder, freigegeben, person, einwilligung_art, ausschnitt, "
         "einwilligung_am IS NOT NULL) FROM marketing.video_figuren WHERE kennung = 'person_r';\n")
ZEILE_WERT = "zeile=person|ablage|0|f|Probe Person|eigene|ende|t"                       # boolean als f/t
FELDER = ("SELECT 'figur=' || (marketing.video_setup_lesen('vibemind')->'figur' ?& ARRAY['art', 'ausschnitt'])::text;\n"
          "SELECT 'eigene=' || (marketing.video_figuren_fuer('vibemind')->'eigene'->0 "
          "?& ARRAY['art', 'person', 'einwilligung_art', 'einwilligung_am'])::text;\n")
# die alte Freigabe aus 117 kennt keine Person: die Pruefregel haelt sie trotzdem auf
ALTE_FREIGABE = (
    "DO $$ DECLARE c text; BEGIN\n"
    "  PERFORM marketing.video_figur_freigabe_setzen('person_r', 'vibemind', true, 'Betreiber');\n"
    "  RAISE EXCEPTION 'angenommen';\n"
    "EXCEPTION WHEN check_violation THEN\n  GET STACKED DIAGNOSTICS c = CONSTRAINT_NAME;\n"
    "  IF c IS DISTINCT FROM 'video_figuren_person_chk' THEN RAISE; END IF;\n"
    "  RAISE NOTICE 'alte_freigabe=gesperrt';\nEND $$;\n")
NEUE_FREIGABE = (
    "DO $$ BEGIN\n"
    "  PERFORM marketing.video_figur_freigabe_setzen('person_r', 'vibemind', true, 'Betreiber');\n"
    "  RAISE EXCEPTION 'angenommen';\n"
    "EXCEPTION WHEN raise_exception THEN\n"
    f"  IF SQLERRM IS DISTINCT FROM '{PERSON_FREIGABE}' THEN RAISE; END IF;\n"
    "  RAISE NOTICE 'neue_freigabe=abgelehnt';\nEND $$;\n")


@_OHNE_PG
def test_117_und_118_erneut_dann_121(pg):
    """Nach 121 eine Person der Marke, gewaehlt. 117 und 118 erneut: die Person bleibt samt Einwilligung, die Felder
    fehlen beim Lesen (Rumpfe aus 117), die Freigabe scheitert an der Pruefregel. 121 erneut: die Felder sind wieder da
    und verify_121 laeuft durch."""
    pg.ausfuehren(AUFBAU)
    try:
        assert "figur=true" in pg.ausfuehren(FELDER)
        pg.ausfuehren(M117.read_text(encoding="utf-8"))
        pg.ausfuehren(M118.read_text(encoding="utf-8"))
        zwischen = pg.ausfuehren(ZEILE + FELDER + ALTE_FREIGABE)
        assert ZEILE_WERT in zwischen, zwischen
        assert "figur=false" in zwischen and "eigene=false" in zwischen, zwischen
        assert "alte_freigabe=gesperrt" in zwischen, zwischen
        pg.ausfuehren(M121.read_text(encoding="utf-8"))
        assert "verify_121 ok" in pg.ausfuehren(VERIFY.read_text(encoding="utf-8"))
        danach = pg.ausfuehren(ZEILE + FELDER + NEUE_FREIGABE)
        assert ZEILE_WERT in danach and "figur=true" in danach and "eigene=true" in danach, danach
        assert "neue_freigabe=abgelehnt" in danach, danach
    finally:
        pg.ausfuehren(AUFRAEUMEN)
