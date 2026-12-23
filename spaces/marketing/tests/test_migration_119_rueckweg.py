"""Rueckweg zu Migration 119 (db/rueckweg/119_video_kurzform_zurueck.sql).

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette bis 118, 119 selbst nicht. Nie gegen eine echte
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
from spaces.marketing.tests.test_migration_117_rueckweg import _ohne_klammer
from spaces.marketing.tests.test_migration_118 import KETTE_BIS_117, M118, _ist
from spaces.marketing.tests.test_migration_118_rueckweg import STAND
from spaces.marketing.tests.test_migration_119 import HILFEN_119, M119, NEU, SZENEN, VERIFY, _r, _reel, _setzen, _szene

RUECKWEG = DB / "rueckweg" / "119_video_kurzform_zurueck.sql"
SPALTEN = (("video_szenen", "vorgabe"), ("video_szenen", "format"), ("video_werke", "form"))


def _rueckweg() -> str:
    return RUECKWEG.read_text(encoding="utf-8")


def _stand(pg) -> str:
    return pg.ausfuehren(f"SELECT x FROM ({STAND}) s ORDER BY x;")


def _eintraege(stand: str) -> set[str]:
    """Die Eintraege aus der Ausgabe von _stand, ohne Kopf und Zeilenzahl."""
    return {z.strip() for z in stand.splitlines()
            if z.strip().split(" ")[0] in ("spalte", "objekt", "regel", "funktion", "loeschen", "trigger")}


def test_rueckweg_kopf_und_eine_transaktion():
    r = _rueckweg()
    assert r.startswith("-- Rueckweg zu 119_video_kurzform.sql: ")
    kopf = " ".join(z.lstrip("- ") for z in r[:r.index("\nBEGIN;\n")].splitlines())
    assert "Erst API und Arbeiter zuruecksetzen" in kopf
    assert "ihre Szenen bleiben und liefen danach quer" in kopf
    assert "Wiederholbar, auch ohne 119 davor" in kopf
    zeilen = _code_zeilen(r)
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_rueckweg_nimmt_genau_das_aus_119():
    oben = _ohne_rumpfe(_rueckweg())
    assert _code_zeilen(oben)[2:-1] == (
        [f"DROP FUNCTION IF EXISTS {sig};" for sig in NEU.values()]
        + [f"ALTER TABLE marketing.{t} DROP COLUMN IF EXISTS {s};" for t, s in SPALTEN])
    assert not re.search(r"\bCASCADE\b", oben, flags=re.IGNORECASE)


_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg119r") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (*KETTE_BIS_117, M118):
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


@_OHNE_PG
def test_rueckweg_zweimal_und_119_wieder(pg):
    """Die echten Dateien, jede in ihrer eigenen Transaktion: Rueckweg ohne 119 davor, 119, Rueckweg zweimal. 119
    bringt genau die drei Spalten mit ihren Regeln und die Funktion; danach ist alles andere wie vorher."""
    vorher = _stand(pg)
    pg.ausfuehren(_rueckweg())
    assert _stand(pg) == vorher
    pg.ausfuehren(M119.read_text(encoding="utf-8"))
    mit = _stand(pg)
    alt, neu = _eintraege(vorher), _eintraege(mit)
    assert alt <= neu
    assert sorted(" ".join(z.split()[:3 if z.startswith("regel ") else 2]) for z in neu - alt) == [
        "funktion marketing.video_kurzform_setzen(uuid,jsonb,jsonb)",
        "regel marketing.video_szenen video_szenen_format_check",
        "regel marketing.video_szenen video_szenen_vorgabe_check",
        "regel marketing.video_werke video_werke_form_check",
        "spalte marketing.video_szenen.format", "spalte marketing.video_szenen.vorgabe",
        "spalte marketing.video_werke.form"]
    pg.ausfuehren(_rueckweg())
    pg.ausfuehren(_rueckweg())
    assert _stand(pg) == vorher
    assert "verify_119 ok" in pg.ausfuehren(zusammensetzen([str(M119), str(RUECKWEG), str(M119), str(VERIFY)]))
    assert _stand(pg) == vorher


@_OHNE_PG
def test_rueckweg_laesst_reels_und_lange_form_heil(pg):
    """Mit Daten: Kennzeichen, Format, Vorgabe und Funktion sind weg, die Szenen des Reels bleiben mit Text und Bild,
    Ton neu laeuft fuer Reel und lange Form wie vor 119."""
    a = _r("r")
    _lauf(pg, HILFEN_SQL + HILFEN_119 + _ohne_klammer(M119) + _reel("r", "t119r") + _werk("w", "t119rw")
          + _ist(f"to_jsonb({_setzen(a)})", 2) + f"SELECT marketing.video_selbst_entscheiden({a});\n"
          + _ohne_klammer(RUECKWEG)
          + _pruefe(f"to_regprocedure('{NEU['video_kurzform_setzen']}') IS NULL", "Funktion da")
          + _pruefe("NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'marketing' AND "
                    "(table_name, column_name) IN (('video_werke', 'form'), ('video_szenen', 'format'), "
                    "('video_szenen', 'vorgabe')))", "Spalte da")
          + _ist(f"SELECT jsonb_agg(jsonb_build_array(nr, stand, sprechtext, bild) ORDER BY nr) "
                 f"FROM marketing.video_szenen WHERE auftrag = {a}",
                 [[i + 1, "text_ok", s["sprechtext"], s["bild"]] for i, s in enumerate(SZENEN)])
          + f"UPDATE marketing.video_szenen SET stand = 'fertig' WHERE id = {_szene(a, 1)};\n"   # Testaufbau
          + _pruefe(f"marketing.video_szene_ton_neu({_szene(a, 1)})", "Ton neu Reel")
          + _pruefe(f"marketing.video_szene_ton_neu({_szene(_a('w'), 1)})", "Ton neu lang"), "rueckweg")
