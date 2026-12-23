"""Rueckweg zu Migration 120 (db/rueckweg/120_video_motive_zurueck.sql).

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette bis 119, 120 selbst nicht. Nie gegen eine echte
Datenbank.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres
from spaces.marketing.tests.test_migration_115 import HILFEN_SQL, _a, _werk
from spaces.marketing.tests.test_migration_117 import DB, _code_zeilen, _lauf, _ohne_rumpfe, _pruefe
from spaces.marketing.tests.test_migration_117_rueckweg import STAND as STAND_OHNE_TRIGGER
from spaces.marketing.tests.test_migration_117_rueckweg import _ohne_klammer
from spaces.marketing.tests.test_migration_118 import KETTE_BIS_117, M118, _ist
from spaces.marketing.tests.test_migration_119 import HILFEN_119, M119, SZENEN, _r, _reel, _setzen, _szene
from spaces.marketing.tests.test_migration_120 import (
    HERKUNFT, HILFEN_120, M120, MIT_WERK, NEU, TRIGGER, TRIGGER_SZENEN, VERIFY, ZWEI, _anlegen, _einsetzen, _m,
)

RUECKWEG = DB / "rueckweg" / "120_video_motive_zurueck.sql"
# wie 118/119, dazu die Trigger an video_werke
STAND = (STAND_OHNE_TRIGGER + "UNION ALL\nSELECT 'trigger ' || pg_get_triggerdef(t.oid) || ' ' || t.tgenabled::text "
         "FROM pg_trigger t\n WHERE t.tgrelid IN ('marketing.video_szenen'::regclass, "
         "'marketing.video_werke'::regclass) AND NOT t.tgisinternal\n")


def _rueckweg() -> str:
    return RUECKWEG.read_text(encoding="utf-8")


def _stand(pg) -> str:
    return pg.ausfuehren(f"SELECT x FROM ({STAND}) s ORDER BY x;")


def _eintraege(stand: str) -> set[str]:
    return {z.strip() for z in stand.splitlines()
            if z.strip().split(" ")[0] in ("spalte", "objekt", "regel", "funktion", "loeschen", "trigger")}


def test_rueckweg_kopf_und_eine_transaktion():
    r = _rueckweg()
    assert r.startswith("-- Rueckweg zu 120_video_motive.sql:")
    kopf = " ".join(z.lstrip("- ") for z in r[:r.index("\nBEGIN;\n")].splitlines())
    assert "Erst Bild-Arbeiter, Werkbank-Arbeiter und API zuruecksetzen" in kopf
    assert "_motive/" in kopf and "auftrag" in kopf and "ton" in kopf
    assert "Wiederholbar, auch ohne 120 davor" in kopf
    zeilen = _code_zeilen(r)
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_rueckweg_nimmt_genau_das_aus_120():
    oben = _ohne_rumpfe(_rueckweg())
    assert _code_zeilen(oben)[2:-1] == (
        [f"DROP FUNCTION IF EXISTS {sig};" for sig in NEU.values()]
        + [f"DROP TRIGGER IF EXISTS {TRIGGER} ON marketing.video_werke;"]
        + [f"DROP FUNCTION IF EXISTS {sig};" for sig in MIT_WERK.values()]
        + [f"DROP TRIGGER IF EXISTS {TRIGGER_SZENEN} ON marketing.video_szenen;"]
        + [f"DROP FUNCTION IF EXISTS {sig};" for sig in HERKUNFT.values()]
        + ["DROP TABLE IF EXISTS marketing.video_motive;",
           "ALTER TABLE marketing.video_szenen DROP COLUMN IF EXISTS ton_aus_variante;"])
    assert not re.search(r"\bCASCADE\b", oben, flags=re.IGNORECASE)


_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg120r") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (*KETTE_BIS_117, M118, M119):
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


SPERREN_SQL = (
    "SELECT 'SPERRE ' || c.oid::regclass::text || ' ' || l.mode AS x FROM pg_locks l "
    "JOIN pg_class c ON c.oid = l.relation WHERE l.pid = pg_backend_pid() AND l.locktype = 'relation' "
    "AND c.relname IN ('video_werke', 'video_szenen') ORDER BY 1;")


@_OHNE_PG
def test_sperren_wie_im_kopf_erster_lauf(pg):
    """120 auf einem Stand ohne 120 (zurueckgerollt): die Sperren an vorhandenen Tabellen, wie der Kopf sie nennt."""
    rumpf = "\n".join(z for z in M120.read_text(encoding="utf-8").splitlines() if z.strip() not in ("BEGIN;", "COMMIT;"))
    aus = pg.ausfuehren("BEGIN;\n" + rumpf + "\n" + SPERREN_SQL + "\nROLLBACK;\n")
    assert _sperren(aus) == [
        "marketing.video_szenen AccessExclusiveLock", "marketing.video_szenen ShareRowExclusiveLock",
        "marketing.video_werke AccessShareLock", "marketing.video_werke ShareRowExclusiveLock"]


def _sperren(aus: str) -> list[str]:
    return [z.strip().removeprefix("SPERRE ") for z in aus.splitlines() if "SPERRE " in z and "||" not in z]


@_OHNE_PG
def test_sperren_rueckweg_wie_im_kopf(pg):
    """120 festgeschrieben, dann der Rueckweg in einer Transaktion mit ROLLBACK (seine Sperren), dann der Rueckweg
    festgeschrieben: danach steht alles wie vor dem Test."""
    vorher = _stand(pg)
    pg.ausfuehren(M120.read_text(encoding="utf-8"))
    rumpf = "\n".join(z for z in _rueckweg().splitlines() if z.strip() not in ("BEGIN;", "COMMIT;"))
    aus = pg.ausfuehren("BEGIN;\n" + rumpf + "\n" + SPERREN_SQL + "\nROLLBACK;\n")
    pg.ausfuehren(_rueckweg())
    assert _stand(pg) == vorher
    assert _sperren(aus) == ["marketing.video_szenen AccessExclusiveLock", "marketing.video_szenen AccessShareLock",
                             "marketing.video_werke AccessExclusiveLock", "marketing.video_werke AccessShareLock"]


@_OHNE_PG
def test_rueckweg_zweimal_und_120_wieder(pg):
    """Die echten Dateien, jede in ihrer eigenen Transaktion: Rueckweg ohne 120 davor, 120, Rueckweg zweimal. 120
    bringt genau Tabelle, Spalte, Trigger und Funktionen; danach ist alles andere wie vorher."""
    vorher = _stand(pg)
    pg.ausfuehren(_rueckweg())
    assert _stand(pg) == vorher
    pg.ausfuehren(M120.read_text(encoding="utf-8"))
    mit = _stand(pg)
    alt, neu = _eintraege(vorher), _eintraege(mit)
    assert alt <= neu
    dazu = sorted(" ".join(z.split()[:2]) for z in neu - alt)
    assert [z for z in dazu if z.startswith("funktion ")] == sorted(
        "funktion " + sig.replace(", ", ",").replace("(int,", "(integer,").replace(",int)", ",integer)")
        .replace(",int,", ",integer,") for sig in [*NEU.values(), *MIT_WERK.values(), *HERKUNFT.values()])
    assert "spalte marketing.video_szenen.ton_aus_variante" in dazu
    assert "spalte marketing.video_motive.motiv" in dazu and "objekt marketing.video_motive" in dazu
    assert sorted(z for z in neu - alt if z.startswith("trigger ")) == [
        f"trigger CREATE TRIGGER {TRIGGER_SZENEN} BEFORE UPDATE ON marketing.video_szenen FOR EACH ROW WHEN "
        "(((new.ton_aus_variante IS NOT NULL) AND (((new.sprechtext IS DISTINCT FROM old.sprechtext) OR "
        "(new.fassung IS DISTINCT FROM old.fassung)) OR ((new.variante IS DISTINCT FROM old.variante) AND (NOT (new.ton_aus_variante IS DISTINCT "
        "FROM old.ton_aus_variante)))))) EXECUTE FUNCTION marketing._video_szene_ton_herkunft_weg() O",
        f"trigger CREATE TRIGGER {TRIGGER} AFTER DELETE ON marketing.video_werke FOR EACH ROW EXECUTE FUNCTION "
        "marketing._video_motive_mit_werk() A"]
    assert not [z for z in dazu if z.startswith(("loeschen ", "regel marketing.video_werke",
                                                 "regel marketing.video_szenen"))]
    pg.ausfuehren(_rueckweg())
    pg.ausfuehren(_rueckweg())
    assert _stand(pg) == vorher
    assert "verify_120 ok" in pg.ausfuehren(zusammensetzen([str(M120), str(RUECKWEG), str(M120), str(VERIFY)]))
    assert _stand(pg) == vorher


@_OHNE_PG
def test_rueckweg_laesst_reels_und_lange_form_heil(pg):
    """Mit Daten: Tabelle, Spalte, Trigger und Funktionen sind weg; die Szenen des Reels bleiben mit eingesetztem Bild,
    video_kurzform_setzen und Ton neu laufen fuer Reel und lange Form wie vor 120."""
    a, b = _r("r"), _r("s")
    # HILFEN_120 nach 120: ihre SQL-Funktionen lesen video_motive schon beim Anlegen
    _lauf(pg, HILFEN_SQL + HILFEN_119 + _ohne_klammer(M120) + HILFEN_120 + _reel("r", "t120r") + _reel("s", "t120s")
          + _werk("w", "t120rw")
          + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2) + _ist(f"to_jsonb({_setzen(a)})", 2)
          + f"SELECT marketing.video_selbst_entscheiden({a});\n"
          + f"UPDATE marketing.video_szenen SET stand = 'fertig' WHERE id = {_szene(a, 1)};\n"   # Testaufbau
          + _pruefe(_einsetzen(_szene(a, 1), f"ARRAY[{_m(a, 1, 0)}]"), "eingesetzt")
          + _ohne_klammer(RUECKWEG)
          + _pruefe(" AND ".join(f"to_regprocedure('{sig}') IS NULL"
                                 for sig in [*NEU.values(), *MIT_WERK.values(), *HERKUNFT.values()]), "Funktion da")
          + _pruefe("to_regclass('marketing.video_motive') IS NULL", "Tabelle da")
          + _pruefe("NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'marketing' AND "
                    "table_name = 'video_szenen' AND column_name = 'ton_aus_variante')", "Spalte da")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname IN ('{TRIGGER}', '{TRIGGER_SZENEN}'))",
                    "Trigger da")
          + _ist(f"SELECT jsonb_agg(jsonb_build_array(nr, stand, sprechtext, bild->'schritte'->1->'datei') "
                 f"ORDER BY nr) FROM marketing.video_szenen WHERE auftrag = {a}",
                 [[1, "text_ok", SZENEN[0]["sprechtext"], "_motive/m01-0-1-1.jpg"],
                  [2, "text_ok", SZENEN[1]["sprechtext"], SZENEN[1]["bild"]["schritte"][1]["datei"]]])
          + _ist(f"to_jsonb({_setzen(b)})", 2)
          + f"UPDATE marketing.video_szenen SET stand = 'fertig' WHERE id = {_szene(a, 1)};\n"   # Testaufbau
          + _pruefe(f"marketing.video_szene_ton_neu({_szene(a, 1)})", "Ton neu Reel")
          + _pruefe(f"marketing.video_szene_ton_neu({_szene(_a('w'), 1)})", "Ton neu lang"), "rueckweg")
