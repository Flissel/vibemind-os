"""Migration 123 (eine Abgabe je Stueck und Kanal), Rueckweg und Nachweis.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann ein eigener Wegwerf-Postgres im
tmp-Ordner (nur 127.0.0.1, freier Port): Unterbau und Kette bis 122 wie test_migration_122, dann 123 zweimal
(wiederholbar). Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres
from spaces.marketing.tests.test_migration_122 import AUSGELASSEN, AUFBAU, DB, M122, UNTERBAU, _ohne_kommentare, _Pg
from spaces.marketing.tests.test_verteiler_live import _zwei_sitzungen

M123, VERIFY = DB / "123_verteiler_einmal.sql", DB / "verify_123.sql"
RUECKWEG = DB / "rueckweg" / "123_verteiler_einmal_zurueck.sql"
INDEX = "versandauftraege_verteiler_einmal"


def _code(pfad: Path) -> str:
    return _ohne_kommentare(pfad.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- statisch

def test_123_kopf_und_eine_transaktion():
    assert M123.read_text(encoding="utf-8").splitlines()[0].startswith("-- RUNBOOK: nach 122.")
    code = _code(M123).strip()
    assert code.startswith("BEGIN;") and code.endswith("COMMIT;") and code.count("BEGIN;") == 1


def test_123_partieller_eindeutiger_index():
    code = re.sub(r"\s+", " ", _code(M123))
    assert (f"CREATE UNIQUE INDEX IF NOT EXISTS {INDEX} ON marketing.versandauftraege (quelle, kanal) "
            "WHERE quelle LIKE 'verteiler:%'") in code
    # Doppelte Paare werden nicht still geloescht: 123 bricht ab und nennt nur die Zahl
    assert "DELETE" not in code.upper() and "RAISE EXCEPTION" in code


def test_123_rueckweg_und_verify():
    assert f"DROP INDEX IF EXISTS marketing.{INDEX};" in _code(RUECKWEG)
    assert INDEX in _code(VERIFY) and "unique_violation" in _code(VERIFY)


def test_123_dateien_ohne_namen():
    for pfad in (M123, VERIFY, RUECKWEG):
        text = pfad.read_text(encoding="utf-8")
        assert text.isascii(), pfad
        assert not re.search(r"@|https?://", text), pfad


# ---------------------------------------------------------------- live

def _kette() -> list[Path]:
    return [p for p in sorted(DB.glob("[0-9][0-9][0-9]_*.sql")) if p.name[:3] <= "122" and p.name[:3] not in AUSGELASSEN]


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg123") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        p.ausfuehren(UNTERBAU.read_text(encoding="utf-8"))
        for datei in _kette():
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        assert M122 in _kette()
        p.ausfuehren(M123.read_text(encoding="utf-8"))
        p.ausfuehren(M123.read_text(encoding="utf-8"))          # wiederholbar
        p.ausfuehren(AUFBAU)
        yield _Pg(p)
    assert not (ordner / "postmaster.pid").exists()


def test_123_verify_laeuft_gruen(pg):
    pg.ausfuehren(zusammensetzen([str(VERIFY)]))


def test_123_zwei_gleichzeitige_abgaben_ein_auftrag(pg):
    """Zwilling des strikten xfail in test_verteiler_live: dieselben zwei Sitzungen, dieselbe Anweisung von abgeben
    ohne Sperre - mit dem Index aus 123 bleibt genau ein Auftrag (die zweite Sitzung scheitert am Index)."""
    assert _zwei_sitzungen(pg, "0123abcd-9999-9999-9999-99999999ab01", "vid-0123abcd-gleich-c.mp4", False) == "1"


def test_123_bricht_bei_doppelten_paaren_ab_und_aendert_nichts(pg):
    ohne = RUECKWEG.read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", "")
    doppelt = ("INSERT INTO marketing.versandauftraege (kanal, empfaenger, kennung, nachricht, quelle, textsumme) "
               "SELECT 'mastodon_post', '', '', 'Probe ' || n, 'verteiler:marke_a:reel:doppelt', md5(n::text) "
               "FROM generate_series(1, 2) n;\n")
    body = M123.read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", "")
    with pytest.raises(RuntimeError, match="123: 1 Paare"):
        pg.wert(ohne + doppelt + body, "1")
    assert pg.wert("", f"to_regclass('marketing.{INDEX}') IS NOT NULL") == "true"


def test_123_rueckweg_nimmt_den_index_und_123_geht_wieder(pg):
    ohne = RUECKWEG.read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", "")
    assert pg.wert(ohne, f"to_regclass('marketing.{INDEX}') IS NULL") == "true"
    neu = ohne + M123.read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", "")
    assert pg.wert(neu, f"to_regclass('marketing.{INDEX}') IS NOT NULL") == "true"
