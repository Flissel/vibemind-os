"""Migration 103 (ausgeschriebene Kampagne, ein Ja, Sales-Schritte) und ihre Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port), Unterbau + 071 + 095 + 103 (zweimal) eingespielt und
verify_103 in ROLLBACK gefahren. Nie gegen eine echte Datenbank.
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
VERIFY = DB / "verify_103.sql"
VERIFY_095 = DB / "verify_095.sql"
UNTERBAU = HILFEN / "unterbau_103.sql"

SIGNATUREN = {
    "kampagne_vorschlagen": (
        "marketing.kampagne_vorschlagen(p_mandant text, p_name text, p_ziel text, p_zielgruppe text, "
        "p_filter jsonb, p_von date, p_bis date, p_kernbotschaft text, p_anlass text, p_kanaele text[], "
        "p_wunsch text, p_wer text) RETURNS uuid"),
    "kampagne_planung_fertig": "marketing.kampagne_planung_fertig(p_id uuid) RETURNS text",
    "kampagne_aendern": (
        "marketing.kampagne_aendern(p_id uuid, p_name text, p_ziel text, p_kernbotschaft text, p_anlass text, "
        "p_kanaele text[], p_zielgruppe text, p_filter jsonb, p_von date, p_bis date, p_nur_offen boolean) "
        "RETURNS text"),
    "kampagne_entscheiden": "marketing.kampagne_entscheiden(p_id uuid, p_wahl text, p_wunsch text) RETURNS jsonb",
}
TYPEN = {
    "kampagne_vorschlagen": "marketing.kampagne_vorschlagen(text, text, text, text, jsonb, date, date, text, text, "
                            "text[], text, text)",
    "kampagne_planung_fertig": "marketing.kampagne_planung_fertig(uuid)",
    "kampagne_aendern": "marketing.kampagne_aendern(uuid, text, text, text, text, text[], text, jsonb, date, date, "
                        "boolean)",
    "kampagne_entscheiden": "marketing.kampagne_entscheiden(uuid, text, text)",
}
FESTE_SAETZE = (
    "Kampagne ist nicht in Planung",
    "Kampagne ist abgeschlossen oder abgesagt",
    "Kampagne unbekannt",
    "Wahl unbekannt",
    "Kanal unbekannt",
    "Stufe unbekannt",
    "Art der Kontakte unbekannt",
    "Zeitraum schliesst Beitraege aus",
    "Kernbotschaft zu lang",
    "Anlass zu lang",
    "Wunsch zu lang",
)
ARTEN = ("newsletter", "post", "podcast", "video", "aktion", "sales", "sonstiges")
STAENDE = ("in_planung", "vorschlag", "geplant", "laeuft", "abgeschlossen", "abgesagt")
STUFEN = ("new", "researched", "qualified", "contacted", "replied", "meeting", "won", "lost")


def _sql() -> str:
    return M103.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _einzeilig(s: str) -> str:
    return re.sub(r"\s+", " ", s)


def _check(s: str, name: str) -> str:
    treffer = re.search(rf"ADD\s+CONSTRAINT\s+{name}\s+CHECK\s*\((.*?)\);", s, flags=re.DOTALL)
    assert treffer, name
    return treffer.group(1)


def test_kopf_und_eine_transaktion():
    s = _sql()
    assert s.startswith("-- RUNBOOK: nach 102.")
    zeilen = _code_zeilen(s)
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_vier_neue_signaturen_und_revoke_genau_fuer_diese():
    s = _einzeilig(_sql())
    for name, sig in SIGNATUREN.items():
        assert f"CREATE OR REPLACE FUNCTION {sig}" in s, name
    revokes = set(re.findall(r"REVOKE ALL ON FUNCTION (.*?) FROM PUBLIC;", s))
    assert revokes == set(TYPEN.values()), revokes


def test_neue_funktionen_plpgsql():
    s = _einzeilig(_sql())
    for name, sig in SIGNATUREN.items():
        kopf = s.split(f"CREATE OR REPLACE FUNCTION {sig}", 1)[1].split("AS $$", 1)[0]
        assert "LANGUAGE plpgsql" in kopf, name


def test_spalten_ohne_verlust_hinzugefuegt():
    s = _einzeilig(_sql())
    assert "ADD COLUMN IF NOT EXISTS kernbotschaft text NOT NULL DEFAULT ''" in s
    assert "ADD COLUMN IF NOT EXISTS anlass text NOT NULL DEFAULT ''" in s
    assert "ADD COLUMN IF NOT EXISTS kanaele text[] NOT NULL DEFAULT '{}'" in s
    assert "ADD COLUMN IF NOT EXISTS wunsch text NOT NULL DEFAULT ''" in s
    assert not re.search(r"\bDROP\s+(TABLE|COLUMN|SCHEMA)\b", s, flags=re.IGNORECASE)


def test_checks_unter_festem_namen_mit_neuen_werten():
    s = _sql()
    status = _check(s, "kampagnen_status_chk")
    for stand in STAENDE:
        assert f"'{stand}'" in status, stand
    art = _check(s, "kampagnen_plan_art_chk")
    assert "'sales'" in art and "'vorschlag'" in status
    for name in ("kampagnen_kernbotschaft_chk", "kampagnen_anlass_chk", "kampagnen_wunsch_chk",
                 "kampagnen_kanaele_chk"):
        _check(s, name)
        assert f"DROP CONSTRAINT IF EXISTS {name};" in s, name
    assert "<= 500" in _check(s, "kampagnen_kernbotschaft_chk")
    assert "<= 300" in _check(s, "kampagnen_anlass_chk")
    assert "<= 1000" in _check(s, "kampagnen_wunsch_chk")


def test_alte_checks_ohne_namen_raten_entfernt():
    s = _einzeilig(_sql())
    # die alten, von Postgres benannten Checks werden ueber pg_constraint gefunden, nicht per Namen geraten
    assert "contype = 'c'" in s and "conkey" in s
    assert "kampagnen_status_check" not in s and "kampagnen_plan_art_check" not in s


def test_listen_der_arten_stufen():
    s = _sql()
    for art in ARTEN:
        assert f"'{art}'" in s, art
    for stufe in STUFEN:
        assert f"'{stufe}'" in s, stufe
    for art in ("alle", "firma", "person"):
        assert f"'{art}'" in s, art


def test_feste_ablehnungssaetze_woertlich():
    s = _sql()
    for satz in FESTE_SAETZE:
        assert f"'{satz}'" in s, satz


def test_beitrag_und_status_ersetzt_mit_alter_signatur():
    s = _einzeilig(_sql())
    assert ("CREATE OR REPLACE FUNCTION marketing.kampagne_beitrag(p_kampagne uuid, p_datum date, p_art text, "
            "p_titel text, p_notiz text, p_von text) RETURNS uuid") in s
    assert "CREATE OR REPLACE FUNCTION marketing.kampagne_status(p_id uuid, p_status text) RETURNS text" in s
    assert "CREATE OR REPLACE FUNCTION marketing.pult_mandant_loeschen" not in s
    assert "CREATE OR REPLACE FUNCTION marketing.plan_" not in s


def test_entscheiden_sperrt_die_zeile():
    s = _einzeilig(_sql())
    teil = s.split("CREATE OR REPLACE FUNCTION marketing.kampagne_entscheiden", 1)[1].split("END $$;", 1)[0]
    assert "FOR UPDATE" in teil


def test_verify_103_in_rollback_tauglich():
    v = _verify()
    assert not re.search(r"^[ \t]*(BEGIN|COMMIT|ROLLBACK)[ \t]*;[ \t]*$", v, flags=re.IGNORECASE | re.MULTILINE)
    assert "COMMIT" not in v.upper()
    assert "pult_mandant_loeschen" not in v
    assert v.count("DO $$") == v.count("END $$;") == 1
    assert "'probe_103'" in v and "'Probe 103'" in v
    assert "'betreiber'" in v
    for name in TYPEN:
        assert f"marketing.{name}(" in v, name
    assert "marketing.plan_anstehend(" in v
    assert "'sales'" in v
    for satz in FESTE_SAETZE:
        assert satz in v, satz


def test_kein_name_aus_der_sperrliste():
    # Der Vorname, den verify_095 als letztes Argument (p_wer) von kampagne_anlegen nutzt, wird gelesen statt
    # hier hingeschrieben, und darf in den neuen Dateien nicht vorkommen.
    alt = VERIFY_095.read_text(encoding="utf-8")
    treffer = re.search(r"kampagne_anlegen\([^;]*?,\s*'([^']+)'\);", alt, flags=re.DOTALL)
    assert treffer, "verify_095 hat keinen p_wer mehr"
    sperre = treffer.group(1)
    assert sperre not in ("betreiber", "agent")
    for datei in (M103, VERIFY):
        inhalt = datei.read_text(encoding="utf-8")
        assert not re.search(rf"\b{re.escape(sperre)}\b", inhalt, flags=re.IGNORECASE), datei.name
        # jeder p_wer-Wert in den neuen Dateien ist 'betreiber' oder 'agent'
        for wer in re.findall(r"kampagne_(?:vorschlagen|anlegen)\([^;]*?,\s*'([^']*)'\)", inhalt, flags=re.DOTALL):
            assert wer in ("betreiber", "agent"), (datei.name, wer)


@pytest.mark.skipif(not os.environ.get(BIN_NAME), reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
def test_migration_103_laeuft_und_ist_wiederholbar(tmp_path):
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), tmp_path / "pg") as pg:
        for datei in (UNTERBAU, M071, M095, M103, M103):      # 103 zweimal: idempotent
            pg.ausfuehren(datei.read_text(encoding="utf-8"))
        pg.ausfuehren(zusammensetzen([str(VERIFY)]))            # in ROLLBACK
        assert "probe_103" not in pg.ausfuehren("SELECT id FROM marketing.mandanten;")
    assert not (tmp_path / "pg" / "postmaster.pid").exists()
