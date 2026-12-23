"""Rueckweg zu Migration 118 (db/rueckweg/118_video_chat_und_fassungen_zurueck.sql).

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette bis 117, 118 selbst nicht. Nie gegen eine echte
Datenbank.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres
from spaces.marketing.tests.test_migration_115 import HILFEN_SQL, _a, _werk
from spaces.marketing.tests.test_migration_117 import DB, LOESCHEN, M117, _code_zeilen, _definition, _lauf, _pruefe
from spaces.marketing.tests.test_migration_117_rueckweg import STAND as STAND_OHNE_TRIGGER
from spaces.marketing.tests.test_migration_117_rueckweg import _ohne_klammer
from spaces.marketing.tests.test_migration_118 import KETTE_BIS_117, M118, TABELLE, VERIFY

RUECKWEG = DB / "rueckweg" / "118_video_chat_und_fassungen_zurueck.sql"

STAND = (STAND_OHNE_TRIGGER + "UNION ALL\nSELECT 'trigger ' || pg_get_triggerdef(t.oid) FROM pg_trigger t\n"
         " WHERE t.tgrelid = 'marketing.video_szenen'::regclass AND NOT t.tgisinternal\n")


def _rueckweg() -> str:
    return RUECKWEG.read_text(encoding="utf-8")


def _stand(pg) -> str:
    return pg.ausfuehren(f"SELECT x FROM ({STAND}) s ORDER BY x;")


def test_rueckweg_kopf_und_eine_transaktion():
    r = _rueckweg()
    kopf = " ".join(z.lstrip("- ") for z in r[:r.index("\nBEGIN;\n")].splitlines())
    assert kopf.startswith("Rueckweg zu 118_video_chat_und_fassungen.sql: ")
    assert "Erst API und Chat-Arbeiter zuruecksetzen" in kopf
    assert "Die gesammelten Fassungen sind danach verloren" in kopf
    zeilen = _code_zeilen(r)
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_rueckweg_loeschfunktion_ist_117():
    assert _definition(_rueckweg(), LOESCHEN) == _definition(M117.read_text(encoding="utf-8"), LOESCHEN)


_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg118r") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in KETTE_BIS_117:
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


@_OHNE_PG
def test_rueckweg_stellt_117_wieder_her(pg):
    """Die echten Dateien, jede in ihrer eigenen Transaktion; der Rueckweg laeuft auch ohne 118 davor."""
    vorher = _stand(pg)
    pg.ausfuehren(_rueckweg())
    assert _stand(pg) == vorher
    pg.ausfuehren(M118.read_text(encoding="utf-8"))
    assert _stand(pg) != vorher
    pg.ausfuehren(_rueckweg())
    assert _stand(pg) == vorher
    assert "verify_118 ok" in pg.ausfuehren(zusammensetzen([str(M118), str(RUECKWEG), str(M118), str(VERIFY)]))


@_OHNE_PG
def test_rueckweg_laesst_szenen_und_ihre_funktionen_heil(pg):
    """Mit Daten: die Fassungen sind weg, die Szenen bleiben, Verbessern und Marke loeschen laufen wie vor 118."""
    _lauf(pg, HILFEN_SQL + _ohne_klammer(M118) + _werk("w", "t118r")
          + _pruefe(f"(SELECT count(*) FROM marketing.{TABELLE}) = 2", "keine Fassungen") + _ohne_klammer(RUECKWEG)
          + _pruefe(f"to_regclass('marketing.{TABELLE}') IS NULL", "Tabelle da")
          + f"SELECT marketing.video_szene_wunsch_entwurf(pg_temp.s115({_a('w')}, 1), 'Kuerzer');\n"
          + _pruefe(f"marketing.video_verbessern({_a('w')}) = '{{\"ok\": true, \"szenen\": 1}}'", "Verbessern")
          + _pruefe(f"marketing.video_szene_text_setzen(pg_temp.s115({_a('w')}, 1), '{{\"sprechtext\": \"Zwei\"}}') "
                    "IS NOT NULL", "Text")
          + f"UPDATE marketing.video_werke SET mandant = 'markeb' WHERE auftrag = {_a('w')};\n"
          + _pruefe(f"marketing.{LOESCHEN}('markeb', 'markeb', 'Betreiber')->>'video_szenen' = '2'", "Loeschen"),
          "rueckweg")
