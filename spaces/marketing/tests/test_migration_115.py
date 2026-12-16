"""Migration 115 ("Nur Ton neu" behaelt das Layout) und ihre Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette wie test_migration_112 (096, 098 bis 102, 106,
112), dann 115 zweimal (wiederholbar), dann verify_115. Jeder Einzeltest laeuft in einer eigenen Transaktion mit
ROLLBACK. Nie gegen eine echte Datenbank.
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
M096 = DB / "096_auftragsbuch.sql"
M098 = DB / "098_auftragsbuch_video.sql"
M099 = DB / "099_video_werkbank.sql"
M100 = DB / "100_auftragsbuch_brain.sql"
M101 = DB / "101_auftragsbuch_empfang.sql"
M102 = DB / "102_video_hf_clips.sql"
M106 = DB / "106_video_text_selbst.sql"
M112 = DB / "112_video_selbstlauf.sql"
M115 = DB / "115_video_ton_neu.sql"
VERIFY = DB / "verify_115.sql"
UNTERBAU = HILFEN / "unterbau_112.sql"

KOPF = "-- RUNBOOK: nach 112 (unabhaengig von 113). Idempotent, eine Transaktion. Danach verify_115 (in ROLLBACK)."
SPALTE = "ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS layout_versatz int NOT NULL DEFAULT 0;"
KOPF_FUNKTION = "CREATE OR REPLACE FUNCTION marketing.video_szene_ton_neu(p_szene uuid) RETURNS boolean"
SIGNATUR = "marketing.video_szene_ton_neu(uuid)"


def _sql() -> str:
    return M115.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _definition(s: str, voll: str) -> str:
    """Die Definition einer Funktion woertlich, von CREATE bis einschliesslich des schliessenden $$;."""
    start = s.index(f"CREATE OR REPLACE FUNCTION {voll}(")
    return s[start:s.index("$$;", s.index("AS $$", start) + 5) + 3]


# --- Kopf, Transaktion, Rechte ------------------------------------------------------------------------------------

def test_kopf():
    assert _sql().startswith(KOPF + "\n")


def test_transaktion_und_lock_timeout():
    zeilen = _code_zeilen(_sql())
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_additiv_spalte_und_genau_eine_neue_funktion():
    code = _ohne_kommentare(_sql())
    assert code.count(SPALTE) == 1
    assert len(re.findall(r"\bADD\s+COLUMN\b", code)) == 1
    assert not re.search(r"\b(DROP|DELETE|TRUNCATE|RENAME)\b", code)
    # kein Datenumbau: UPDATE nur im Rumpf der Funktion (dazu die Zeilensperre FOR UPDATE)
    assert not re.search(r"(?<!FOR )\bUPDATE\b(?!\s+marketing\.video_(szenen|werke)\s+SET)", code)
    assert len(re.findall(r"(?<!FOR )\bUPDATE\b", code)) == 2
    assert not re.search(r"CREATE\s+FUNCTION", code)
    assert re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+([\w.]+)\(", code) == ["marketing.video_szene_ton_neu"]
    assert code.count(KOPF_FUNKTION) == 1
    # _video_werk_json liefert die Szenen per to_jsonb(s): die neue Spalte kommt von selbst mit, nichts ersetzen
    assert "_video_werk_json" not in code and "video_arbeit" not in code and "video_szene_oeffnen" not in code


def test_rechte_wie_video_szene_oeffnen():
    """099: video_szene_oeffnen ist mit REVOKE ... FROM PUBLIC zu, kein GRANT. 115 macht es genauso."""
    alt = _ohne_kommentare(M099.read_text(encoding="utf-8"))
    assert "REVOKE ALL ON FUNCTION marketing.video_szene_oeffnen(uuid, text) FROM PUBLIC;" in alt
    assert not re.search(r"\bGRANT\b[^;]*video_szene_oeffnen", alt)
    code = _ohne_kommentare(_sql())
    assert re.findall(r"^REVOKE[^;]*;", code, flags=re.MULTILINE) == [
        f"REVOKE ALL ON FUNCTION {SIGNATUR} FROM PUBLIC;"]
    assert not re.search(r"\bGRANT\b", code)
    assert not re.search(r"SECURITY\s+DEFINER|\bOWNER\s+TO\b|SET\s+search_path", code, flags=re.IGNORECASE)


# --- Rumpf-Waechter: ton_neu ist video_szene_oeffnen ohne Wunsch plus genau layout_versatz - 1 ---------------------

def test_ton_neu_ist_oeffnen_ohne_wunsch_plus_versatz():
    alt = _definition(M099.read_text(encoding="utf-8"), "marketing.video_szene_oeffnen")
    neu = _definition(_sql(), "marketing.video_szene_ton_neu")
    ersetzungen = (
        ("marketing.video_szene_oeffnen(p_szene uuid, p_wunsch text)", "marketing.video_szene_ton_neu(p_szene uuid)"),
        ("    v_w text := nullif(btrim(left(p_wunsch, 2000)), '');\n", ""),
        ("    IF v_w IS NULL THEN\n"
         "        UPDATE marketing.video_szenen\n"
         "           SET stand = 'text_ok', variante = variante + 1, fehler = NULL, clip_datei = NULL, dauer_s = NULL,\n"
         "               aufgegeben = NULL, geaendert = now()\n"
         "         WHERE id = p_szene;\n"
         "    ELSE\n"
         "        UPDATE marketing.video_szenen\n"
         "           SET stand = 'geplant', rueckgabe_von = 'clip', wunsch = v_w, fehler = NULL, aufgegeben = NULL,\n"
         "               geaendert = now()\n"
         "         WHERE id = p_szene;\n"
         "    END IF;\n",
         "    UPDATE marketing.video_szenen\n"
         "       SET stand = 'text_ok', variante = variante + 1, layout_versatz = layout_versatz - 1, fehler = NULL,\n"
         "           clip_datei = NULL, dauer_s = NULL, aufgegeben = NULL, geaendert = now()\n"
         "     WHERE id = p_szene;\n"),
    )
    erwartet = alt
    for vorher, nachher in ersetzungen:
        assert erwartet.count(vorher) == 1, vorher
        erwartet = erwartet.replace(vorher, nachher)
    assert neu == erwartet


def test_099_und_112_bleiben_unveraendert():
    """Die anderen Wege (Clip ablehnen ohne Wunsch in 112, Wunsch am Clip-Tor in 099) wollen den Layoutwechsel."""
    for datei in (M099, M112):
        code = _ohne_kommentare(datei.read_text(encoding="utf-8"))
        assert "layout_versatz" not in code and "video_szene_ton_neu" not in code, datei.name


# --- verify_115 ----------------------------------------------------------------------------------------------------

def test_verify_115_klammert_sich_selbst_in_rollback():
    v = _verify()
    zeilen = _code_zeilen(v)
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "ROLLBACK;"
    code = _ohne_kommentare(v).upper()
    assert "COMMIT" not in code and "VACUUM" not in code
    assert code.count("ROLLBACK") == 1 and len(re.findall(r"^\s*BEGIN;\s*$", code, flags=re.MULTILINE)) == 1
    assert "RAISE NOTICE 'verify_115 ok';" in v
    assert "password" not in v.lower()


def test_verify_115_prueft_spalte_funktion_rechte_und_arbeiter_feld():
    v = _ohne_kommentare(_verify())
    assert "column_name = 'layout_versatz'" in v and "is_nullable = 'NO'" in v and "column_default = '0'" in v
    assert "to_regprocedure('marketing.video_szene_ton_neu(uuid)')" in v
    for rolle in ("public", "anon", "authenticated", "sales_app"):
        assert f"has_function_privilege('{rolle}', 'marketing.video_szene_ton_neu(uuid)', 'EXECUTE')" in v, rolle
    assert "marketing.video_arbeit()" in v and "marketing.video_szene_nehmen(" in v
    assert "? 'layout_versatz'" in v


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg115") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (UNTERBAU, M096, M098, M099, M100, M101, M102, M106, M112, M115, M115):   # 115 zweimal
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


# Hilfen je Probe (pg_temp, mit der Probe zurueckgerollt):
#   werk115(laden, n): Video-Auftrag, Gliederung und n Szenen ueber den Weg 'selbst' bis fertig (Auftrag werkbank)
#   s115(auftrag, nr): id der Szene nr
#   zeile115(szene): die Szene als jsonb ohne geaendert und vergeben_bis
HILFEN_SQL = """
CREATE FUNCTION pg_temp.werk115(p_laden text, p_n int) RETURNS uuid LANGUAGE plpgsql AS $f$
DECLARE a uuid; g jsonb; s record; k text; r jsonb; n jsonb;
BEGIN
  a := auftrag.anlegen('sales', 'marketing', p_laden, 'probe', 'video', '{"thema":"Sauerteig"}');
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;
  PERFORM marketing.video_werk_beginnen(a);
  g := jsonb_build_object('titel', 'Sauerteig', 'stufen', jsonb_build_array(jsonb_build_object('name', 'Alles',
         'szenen', (SELECT jsonb_agg(jsonb_build_object('kurz', 's' || i)) FROM generate_series(1, p_n) i))));
  IF marketing.video_gliederung_setzen(a, g, '[]') IS NULL THEN RAISE EXCEPTION 'werk115: Gliederung'; END IF;
  k := (SELECT kennung FROM marketing.video_vorschlaege
         WHERE auftrag = a AND tor = 'gliederung' AND stand IN ('wartend', 'offen'));
  r := marketing.video_entscheiden(k, 'passt', 'selbst');
  IF r->>'ok' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'werk115: Gliederung %', r; END IF;
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = a ORDER BY nr LOOP
    k := marketing.video_szene_text_setzen(s.id, '{"sprechtext":"Probetext","bildart":"slide"}');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'text_ok' THEN RAISE EXCEPTION 'werk115: Text %', r; END IF;
    n := marketing.video_szene_nehmen(a, interval '20 min');
    k := marketing.video_szene_clip_setzen(s.id, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION 'werk115: Clip %', r; END IF;
  END LOOP;
  RETURN a;
END $f$;
CREATE FUNCTION pg_temp.s115(p_auftrag uuid, p_nr int) RETURNS uuid LANGUAGE sql AS $f$
  SELECT id FROM marketing.video_szenen WHERE auftrag = p_auftrag AND nr = p_nr;
$f$;
CREATE FUNCTION pg_temp.zeile115(p_szene uuid) RETURNS jsonb LANGUAGE sql AS $f$
  SELECT to_jsonb(s) - 'geaendert' - 'vergeben_bis' FROM marketing.video_szenen s WHERE id = p_szene;
$f$;
CREATE TEMP TABLE w115 (name text PRIMARY KEY, a uuid);
"""


def _lauf(pg, rumpf: str, name: str) -> str:
    aus = pg.ausfuehren("BEGIN;\n" + HILFEN_SQL + rumpf
                        + f"\nDO $$ BEGIN RAISE NOTICE 'probe {name} ok'; END $$;\nROLLBACK;\n")
    assert f"probe {name} ok" in aus
    return aus


def _werk(name: str, laden: str, n: int = 2) -> str:
    return f"INSERT INTO w115 SELECT '{name}', pg_temp.werk115('{laden}', {n});\n"


def _a(name: str) -> str:
    return f"(SELECT a FROM w115 WHERE name = '{name}')"


def _pruefe(bedingung: str, meldung: str) -> str:
    return f"DO $$ BEGIN IF ({bedingung}) IS NOT TRUE THEN RAISE EXCEPTION '{meldung}'; END IF; END $$;\n"


@_OHNE_PG
def test_115_laeuft_wiederholbar_und_verify_115(pg):
    # verify allein (klammert sich selbst) und wie die Probe gegen die echte DB: 115 + verify in einer Transaktion
    assert "verify_115 ok" in pg.ausfuehren(_verify())
    assert "verify_115 ok" in pg.ausfuehren(zusammensetzen([str(M115), str(VERIFY)]))
    rest = pg.ausfuehren("SELECT count(*) FROM auftrag.auftraege; SELECT count(*) FROM marketing.video_werke;")
    assert re.findall(r"^\s*(\d+)\s*$", rest, flags=re.MULTILINE) == ["0", "0"]


@_OHNE_PG
@pytest.mark.parametrize("auftrag_stand", ["werkbank", "erzeugt"])
def test_ton_neu_tut_was_oeffnen_ohne_wunsch_tut_plus_versatz(pg, auftrag_stand):
    """Gleiche Szene einmal mit video_szene_oeffnen(NULL) (zurueckgerollt), einmal mit video_szene_ton_neu: Szene,
    Werk und Auftrag gleich, nur layout_versatz eins kleiner."""
    nach_erzeugt = ("" if auftrag_stand == "werkbank" else
                    f"SELECT marketing.video_fertig_setzen({_a('o')}, '{{\"datei\": \"probe.mp4\"}}');\n"
                    f"SELECT marketing.video_an_sales({_a('o')}, 1);\n")
    _lauf(pg, _werk("o", "p115a") + nach_erzeugt
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {_a('o')}) = '{auftrag_stand}'",
                    "Auftragsstand nicht erreicht")
          + f"""DO $$
DECLARE a uuid := {_a('o')}; sid uuid; vorher jsonb; o_s jsonb; o_w jsonb; o_a text; t_s jsonb; t_w jsonb; t_a text;
BEGIN
  sid := pg_temp.s115(a, 2);
  vorher := pg_temp.zeile115(sid);
  BEGIN
    IF NOT marketing.video_szene_oeffnen(sid, NULL) THEN RAISE EXCEPTION 'oeffnen abgelehnt'; END IF;
    o_s := pg_temp.zeile115(sid);
    o_w := (SELECT to_jsonb(w) - 'geaendert' FROM marketing.video_werke w WHERE auftrag = a);
    o_a := (SELECT stand FROM auftrag.auftraege WHERE id = a);
    RAISE EXCEPTION USING ERRCODE = 'P0099', MESSAGE = 'zurueck';
  EXCEPTION WHEN SQLSTATE 'P0099' THEN NULL;
  END;
  IF pg_temp.zeile115(sid) IS DISTINCT FROM vorher THEN RAISE EXCEPTION 'nicht zurueckgerollt'; END IF;
  IF NOT marketing.video_szene_ton_neu(sid) THEN RAISE EXCEPTION 'ton_neu abgelehnt'; END IF;
  t_s := pg_temp.zeile115(sid);
  t_w := (SELECT to_jsonb(w) - 'geaendert' FROM marketing.video_werke w WHERE auftrag = a);
  t_a := (SELECT stand FROM auftrag.auftraege WHERE id = a);
  IF t_s - 'layout_versatz' IS DISTINCT FROM o_s - 'layout_versatz' THEN
    RAISE EXCEPTION 'Szene weicht ab: % / %', t_s, o_s; END IF;
  IF (t_s->>'layout_versatz')::int IS DISTINCT FROM (o_s->>'layout_versatz')::int - 1
     OR (o_s->>'layout_versatz')::int IS DISTINCT FROM 0 THEN
    RAISE EXCEPTION 'layout_versatz falsch: % / %', t_s->'layout_versatz', o_s->'layout_versatz'; END IF;
  IF t_w IS DISTINCT FROM o_w OR t_a IS DISTINCT FROM o_a OR t_a <> 'werkbank' THEN
    RAISE EXCEPTION 'Werk oder Auftrag weicht ab: % % / % %', t_w, t_a, o_w, o_a; END IF;
  IF t_s->>'stand' <> 'text_ok' OR (t_s->>'variante')::int <> (vorher->>'variante')::int + 1
     OR t_s->>'sprechtext' IS DISTINCT FROM vorher->>'sprechtext' OR t_s->'fassung' IS DISTINCT FROM vorher->'fassung'
     OR t_s->>'clip_datei' IS NOT NULL OR NOT (t_w->>'video_veraltet')::boolean THEN
    RAISE EXCEPTION 'Wirkung falsch: %', t_s; END IF;
  -- die andere Szene bleibt, wie sie war
  IF (SELECT stand FROM marketing.video_szenen WHERE id = pg_temp.s115(a, 1)) <> 'fertig' THEN
    RAISE EXCEPTION 'Nachbarszene angefasst'; END IF;
END $$;
""", f"gleich-{auftrag_stand}")


@_OHNE_PG
def test_zwei_klicks_und_layout_summe_bleibt(pg):
    """Zwei Mal Nur Ton neu (dazwischen wieder fertig): variante + layout_versatz bleibt gleich; der zweite Klick
    ohne neuen Clip wird abgelehnt (nur aus fertig)."""
    _lauf(pg, _werk("o", "p115b", 1) + f"""DO $$
DECLARE a uuid := {_a('o')}; sid uuid; summe int; n jsonb; k text;
BEGIN
  sid := pg_temp.s115(a, 1);
  summe := (SELECT variante + layout_versatz FROM marketing.video_szenen WHERE id = sid);
  IF NOT marketing.video_szene_ton_neu(sid) THEN RAISE EXCEPTION 'erster Klick'; END IF;
  IF marketing.video_szene_ton_neu(sid) THEN RAISE EXCEPTION 'zweiter Klick ohne fertig angenommen'; END IF;
  n := marketing.video_szene_nehmen(a, interval '20 min');
  k := marketing.video_szene_clip_setzen(sid, (n->>'variante')::int, 'probe2.mp4', 5, 'standard', 'chatterbox');
  PERFORM marketing.video_entscheiden(k, 'passt', 'selbst');
  IF NOT marketing.video_szene_ton_neu(sid) THEN RAISE EXCEPTION 'zweiter Klick nach fertig'; END IF;
  IF (SELECT variante + layout_versatz FROM marketing.video_szenen WHERE id = sid) IS DISTINCT FROM summe
     OR (SELECT layout_versatz FROM marketing.video_szenen WHERE id = sid) IS DISTINCT FROM -2 THEN
    RAISE EXCEPTION 'Summe verschoben'; END IF;
END $$;
""", "zwei-klicks")


@_OHNE_PG
def test_clip_ablehnen_ohne_wunsch_laesst_den_versatz(pg):
    """112 video_entscheiden (Clip nochmal ohne Wunsch): variante + 1, layout_versatz bleibt -> Layout wechselt."""
    _lauf(pg, _werk("o", "p115c", 1) + f"""DO $$
DECLARE a uuid := {_a('o')}; sid uuid; n jsonb; k text; r jsonb;
BEGIN
  sid := pg_temp.s115(a, 1);
  IF NOT marketing.video_szene_ton_neu(sid) THEN RAISE EXCEPTION 'ton_neu'; END IF;
  n := marketing.video_szene_nehmen(a, interval '20 min');
  k := marketing.video_szene_clip_setzen(sid, (n->>'variante')::int, 'probe2.mp4', 5, 'standard', 'chatterbox');
  r := marketing.video_entscheiden(k, 'nochmal', 'seite');
  IF r->>'stand' IS DISTINCT FROM 'text_ok' THEN RAISE EXCEPTION 'nochmal %', r; END IF;
  IF (SELECT variante FROM marketing.video_szenen WHERE id = sid) IS DISTINCT FROM (n->>'variante')::int + 1
     OR (SELECT layout_versatz FROM marketing.video_szenen WHERE id = sid) IS DISTINCT FROM -1 THEN
    RAISE EXCEPTION 'Clip ablehnen hat den Versatz geaendert'; END IF;
END $$;
""", "ablehnen")


@_OHNE_PG
def test_ton_neu_lehnt_ab_wie_oeffnen(pg):
    """Unbekannte Szene, Szene nicht fertig, Auftrag nicht in werkbank/erzeugt/wartet_freigabe: false, nichts aendert
    sich (wie video_szene_oeffnen)."""
    _lauf(pg, _werk("o", "p115d", 2) + f"""DO $$
DECLARE a uuid := {_a('o')}; s1 uuid; s2 uuid; vorher jsonb;
BEGIN
  s1 := pg_temp.s115(a, 1); s2 := pg_temp.s115(a, 2);
  IF marketing.video_szene_ton_neu('00000000-0000-4000-8000-000000000000') THEN RAISE EXCEPTION 'unbekannt'; END IF;
  IF marketing.video_szene_ton_neu(NULL) THEN RAISE EXCEPTION 'NULL'; END IF;
  IF NOT marketing.video_szene_ton_neu(s1) THEN RAISE EXCEPTION 'erster'; END IF;
  vorher := pg_temp.zeile115(s1);
  IF marketing.video_szene_ton_neu(s1) OR pg_temp.zeile115(s1) IS DISTINCT FROM vorher THEN
    RAISE EXCEPTION 'nicht fertig angenommen'; END IF;
  UPDATE auftrag.auftraege SET stand = 'abgebrochen' WHERE id = a;
  vorher := pg_temp.zeile115(s2);
  IF marketing.video_szene_ton_neu(s2) OR pg_temp.zeile115(s2) IS DISTINCT FROM vorher THEN
    RAISE EXCEPTION 'abgebrochener Auftrag angenommen'; END IF;
END $$;
""", "ablehnen-wie-oeffnen")


@_OHNE_PG
def test_arbeiter_sieht_layout_versatz(pg):
    """video_arbeit (Szenen per to_jsonb) und video_szene_nehmen liefern layout_versatz mit, ohne Ersatz einer
    Funktion."""
    _lauf(pg, _werk("o", "p115e", 1) + f"""DO $$
DECLARE a uuid := {_a('o')}; sid uuid; w jsonb; n jsonb;
BEGIN
  sid := pg_temp.s115(a, 1);
  PERFORM marketing.video_szene_ton_neu(sid);
  SELECT x INTO w FROM marketing.video_arbeit() x WHERE x->>'auftrag' = a::text;
  IF (w->'szenen'->0->>'layout_versatz')::int IS DISTINCT FROM -1 THEN
    RAISE EXCEPTION 'video_arbeit ohne layout_versatz: %', w->'szenen'->0; END IF;
  n := marketing.video_szene_nehmen(a, interval '20 min');
  IF (n->>'layout_versatz')::int IS DISTINCT FROM -1 THEN RAISE EXCEPTION 'nehmen ohne layout_versatz: %', n; END IF;
END $$;
""", "arbeiter")


@_OHNE_PG
def test_rechte(pg):
    _lauf(pg, _pruefe("NOT has_function_privilege('public', 'marketing.video_szene_ton_neu(uuid)', 'EXECUTE') "
                      "AND NOT has_function_privilege('sales_app', 'marketing.video_szene_ton_neu(uuid)', 'EXECUTE') "
                      "AND NOT has_function_privilege('anon', 'marketing.video_szene_ton_neu(uuid)', 'EXECUTE')",
                      "Rechte zu weit"), "rechte")
