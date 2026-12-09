"""Migration 109 (Absagen einer Kampagne sagt auch ihre bestaetigten Beitraege ab) und ihre Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau + 071 + 095 + 103, verify_103, 109, verify_103,
verify_109, 109 ein zweites Mal, verify_109 noch einmal. Jede verify-Datei in einer eigenen Transaktion mit
ROLLBACK. Nie gegen eine echte Datenbank.
"""
import os
import re
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres

DB = Path(__file__).resolve().parents[1] / "db"
HILFEN = Path(__file__).resolve().parent / "hilfen"
M071 = DB / "071_kampagnen_plan.sql"
M095 = DB / "095_kampagnen.sql"
M103 = DB / "103_kampagne_ausgeschrieben.sql"
M109 = DB / "109_kampagne_absagen_alles.sql"
VERIFY_103 = DB / "verify_103.sql"
VERIFY = DB / "verify_109.sql"
VERIFY_095 = DB / "verify_095.sql"
UNTERBAU = HILFEN / "unterbau_103.sql"

SIGNATUREN = {
    "kampagne_entscheiden": "marketing.kampagne_entscheiden(p_id uuid, p_wahl text, p_wunsch text) RETURNS jsonb",
    "kampagne_status": "marketing.kampagne_status(p_id uuid, p_status text) RETURNS text",
}
PROBE_FIRMA = ("INSERT INTO marketing.mandanten (id, name, aktiv, verteiler) "
               "VALUES ('probe_109', 'Probe 109', false, '{}')")
OFFEN = ("'vorschlag'", "'geplant'", "'verschoben'")
FREMDE_TABELLEN = ("versandauftraege", "broadcast_proposals", "reply_proposals")


def _sql() -> str:
    return M109.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _einzeilig(s: str) -> str:
    return re.sub(r"\s+", " ", s)


def _rumpf(name: str) -> str:
    s = _einzeilig(_ohne_kommentare(_sql()))
    return s.split(f"CREATE OR REPLACE FUNCTION {SIGNATUREN[name]}", 1)[1].split("END $$;", 1)[0]


def test_kopf_und_eine_transaktion():
    s = _sql()
    assert s.startswith("-- RUNBOOK: nach 103.")
    zeilen = _code_zeilen(s)
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1
    assert "SET LOCAL lock_timeout = '5s';" in zeilen


def test_ersetzt_genau_diese_zwei_funktionen_mit_alter_signatur():
    s = _einzeilig(_ohne_kommentare(_sql()))
    for name, sig in SIGNATUREN.items():
        assert s.count(f"CREATE OR REPLACE FUNCTION {sig} LANGUAGE plpgsql AS $$") == 1, name
    assert len(re.findall(r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION", s, flags=re.IGNORECASE)) == 2


def test_keine_tabelle_keine_spalte_kein_drop():
    s = _ohne_kommentare(_sql())
    for muster in (r"\bCREATE\s+TABLE\b", r"\bALTER\s+TABLE\b", r"\bADD\s+COLUMN\b", r"\bDROP\b",
                   r"\bCONSTRAINT\b", r"\bCREATE\s+INDEX\b", r"\bINSERT\b", r"\bDELETE\b"):
        assert not re.search(muster, s, flags=re.IGNORECASE), muster


def test_rechte_nur_revoke_fuer_entscheiden_hilfsfunktionen_unberuehrt():
    s = _einzeilig(_ohne_kommentare(_sql()))
    assert set(re.findall(r"REVOKE ALL ON FUNCTION (.*?) FROM PUBLIC;", s)) == {
        "marketing.kampagne_entscheiden(uuid, text, text)"}
    assert not re.search(r"\bGRANT\b", s) and "SECURITY DEFINER" not in s
    assert "_kampagne_" not in s


def test_ablehnen_sagt_auch_bestaetigte_ab_neu_planen_nur_vorschlaege():
    r = _rumpf("kampagne_entscheiden")
    assert "FOR UPDATE" in r
    ablehnen = r.split("ELSIF p_wahl = 'ablehnen' THEN", 1)[1].split("ELSIF", 1)[0]
    assert "UPDATE marketing.kampagnen_plan SET status = 'abgesagt', geaendert_am = now()" in ablehnen
    for stand in OFFEN:
        assert stand in ablehnen, stand
    assert "'erledigt'" not in ablehnen
    neu = r.split("ELSIF p_wahl = 'neu_planen' THEN", 1)[1]
    assert "WHERE kampagne = p_id AND status = 'vorschlag';" in neu
    assert "'geplant'" not in neu and "'verschoben'" not in neu
    # bestaetigen wie in 103
    assert ("UPDATE marketing.kampagnen_plan SET status = 'geplant', geaendert_am = now() "
            "WHERE kampagne = p_id AND status = 'vorschlag';") in r
    for satz in ("Wahl unbekannt", "Wunsch zu lang", "Kampagne unbekannt", "Kampagne ist abgeschlossen oder abgesagt"):
        assert f"'{satz}'" in r, satz


def test_status_abgesagt_sperrt_und_sagt_beitraege_ab():
    r = _rumpf("kampagne_status")
    assert "'Unbekannter Status'" in r and "'Unbekannte Kampagne'" in r
    for stand in ("in_planung", "vorschlag", "geplant", "laeuft", "abgeschlossen", "abgesagt"):
        assert f"'{stand}'" in r, stand
    teil = r.split("IF p_status = 'abgesagt' THEN", 1)[1]
    sperre, beitraege = teil.index("FOR UPDATE"), teil.index("UPDATE marketing.kampagnen_plan")
    assert sperre < beitraege
    for stand in OFFEN:
        assert stand in teil.split("UPDATE marketing.kampagnen_plan", 1)[1].split(";", 1)[0], stand


def test_verify_109_in_rollback_tauglich():
    v = _verify()
    assert not re.search(r"^[ \t]*(BEGIN|COMMIT|ROLLBACK)[ \t]*;[ \t]*$", v, flags=re.IGNORECASE | re.MULTILINE)
    assert "COMMIT" not in v.upper() and "ROLLBACK" not in _ohne_kommentare(v).upper()
    assert v.count("DO $$") == v.count("END $$;") == 1
    assert "pult_mandant_loeschen" not in v
    assert "RAISE NOTICE 'verify_109 ok'" in v
    for n in range(1, 8):
        assert f"'109.{n}: " in v, n


def test_verify_109_schreibt_direkt_nur_die_probe_firma():
    v = _ohne_kommentare(_verify())
    inserts = re.findall(r"INSERT\s+INTO[^;]*", v, flags=re.IGNORECASE)
    assert [_einzeilig(i).strip() for i in inserts] == [PROBE_FIRMA]
    assert not re.search(r"\b(UPDATE|DELETE\s+FROM)\s+marketing\.", v, flags=re.IGNORECASE)
    for tabelle in FREMDE_TABELLEN:
        assert tabelle not in v, tabelle
    for funktion in ("kampagne_vorschlagen", "kampagne_beitrag", "kampagne_entscheiden", "kampagne_status",
                     "plan_aendern", "plan_anlegen", "plan_anstehend"):
        assert f"marketing.{funktion}(" in v, funktion


def test_verify_109_prueft_die_rechte():
    v = _einzeilig(_ohne_kommentare(_verify()))
    assert "has_function_privilege('public', 'marketing.kampagne_entscheiden(uuid, text, text)', 'EXECUTE')" in v


def test_verify_103_haelt_beim_ablehnen_keine_feste_zahl_mehr():
    """verify_103 muss vor und nach 109 gelten: die Pruefung von ablehnen nennt keine feste Zahl."""
    v = VERIFY_103.read_text(encoding="utf-8")
    teil = v.split("-- ablehnen:", 1)[1].split("-- verbotene Staende", 1)[0]
    assert "marketing.kampagne_entscheiden(k1, 'ablehnen', NULL)" in teil
    assert '"abgesagt": 1}' not in teil
    assert "coalesce((r->>'abgesagt')::int, 0) < 1" in teil and "r->>'status' IS DISTINCT FROM 'abgesagt'" in teil


def test_kein_name_aus_der_sperrliste():
    alt = VERIFY_095.read_text(encoding="utf-8")
    treffer = re.search(r"kampagne_anlegen\([^;]*?,\s*'([^']+)'\);", alt, flags=re.DOTALL)
    assert treffer, "verify_095 hat keinen p_wer mehr"
    sperre = treffer.group(1)
    assert sperre not in ("betreiber", "agent")
    for datei in (M109, VERIFY):
        inhalt = datei.read_text(encoding="utf-8")
        assert not re.search(rf"\b{re.escape(sperre)}\b", inhalt, flags=re.IGNORECASE), datei.name
        for wer in re.findall(r"kampagne_(?:vorschlagen|anlegen)\([^;]*?,\s*'([^']*)'\)", inhalt, flags=re.DOTALL):
            assert wer in ("betreiber", "agent"), (datei.name, wer)


_RECHTE = ("SELECT p.oid::regprocedure::text || ' ' || coalesce(p.proacl::text, 'NULL') FROM pg_proc p "
           "WHERE p.oid IN ('marketing.kampagne_status(uuid, text)'::regprocedure, "
           "'marketing.kampagne_entscheiden(uuid, text, text)'::regprocedure) ORDER BY 1;")


@pytest.mark.skipif(not os.environ.get(BIN_NAME), reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
def test_migration_109_laeuft_und_ist_wiederholbar(tmp_path):
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), tmp_path / "pg") as pg:
        for datei in (UNTERBAU, M071, M095, M103):
            pg.ausfuehren(datei.read_text(encoding="utf-8"))
        assert "verify_103 ok" in pg.ausfuehren(zusammensetzen([str(VERIFY_103)]))    # vor 109
        rechte_vorher = pg.ausfuehren(_RECHTE)
        pg.ausfuehren(_sql())
        assert "verify_103 ok" in pg.ausfuehren(zusammensetzen([str(VERIFY_103)]))    # nach 109
        assert "verify_109 ok" in pg.ausfuehren(zusammensetzen([str(VERIFY)]))
        pg.ausfuehren(_sql())                                                         # zweimal: mehrfach einspielbar
        assert "verify_109 ok" in pg.ausfuehren(zusammensetzen([str(VERIFY)]))
        assert pg.ausfuehren(_RECHTE) == rechte_vorher                               # 109 aendert keine Rechte
        rest = pg.ausfuehren("SELECT id FROM marketing.mandanten;")
        assert "probe_103" not in rest and "probe_109" not in rest
    assert not (tmp_path / "pg" / "postmaster.pid").exists()
