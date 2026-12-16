"""Migration 116 (Stimmwahl je Auftrag und je Szene) und ihre Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette wie test_migration_115 (096, 098 bis 102, 106,
112, 115), dann 116 zweimal (wiederholbar), dann verify_116. Jeder Einzeltest laeuft in einer eigenen Transaktion mit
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
M116 = DB / "116_video_stimmwahl.sql"
VERIFY = DB / "verify_116.sql"
UNTERBAU = HILFEN / "unterbau_112.sql"

KOPF = "-- RUNBOOK: nach 115. Idempotent, eine Transaktion. Danach verify_116 (in ROLLBACK)."
SPALTEN = ("ALTER TABLE marketing.video_werke ADD COLUMN IF NOT EXISTS stimme_wahl text;",
           "ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS stimme_wahl text;")
WERK_F = "marketing.video_werk_stimme_setzen"
SZENE_F = "marketing.video_szene_stimme_setzen"
KOPF_WERK = f"CREATE OR REPLACE FUNCTION {WERK_F}(p_auftrag uuid, p_name text) RETURNS boolean"
KOPF_SZENE = f"CREATE OR REPLACE FUNCTION {SZENE_F}(p_szene uuid, p_name text) RETURNS boolean"
MUSTER = "'^[a-z0-9][a-z0-9_-]{0,31}$'"
ALTE = (DB / "099_video_werkbank.sql", DB / "102_video_hf_clips.sql", DB / "106_video_text_selbst.sql",
        DB / "112_video_selbstlauf.sql", DB / "113_unterlagen_stil.sql", M115)


def _sql() -> str:
    return M116.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _definition(s: str, voll: str) -> str:
    start = s.index(f"CREATE OR REPLACE FUNCTION {voll}(")
    return s[start:s.index("$$;", s.index("AS $$", start) + 5) + 3]


# --- Kopf, Transaktion, additiv, Rechte -----------------------------------------------------------------------------

def test_kopf():
    assert _sql().startswith(KOPF + "\n")


def test_transaktion_und_lock_timeout_wie_115():
    zeilen = _code_zeilen(_sql())
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1
    assert "SET LOCAL lock_timeout = '5s';" in _code_zeilen(M115.read_text(encoding="utf-8"))


def test_additiv_zwei_spalten_und_genau_zwei_neue_funktionen():
    code = _ohne_kommentare(_sql())
    for spalte in SPALTEN:
        assert code.count(spalte) == 1, spalte
    assert len(re.findall(r"\bADD\s+COLUMN\b", code)) == 2
    assert not re.search(r"\b(DROP|DELETE|TRUNCATE|RENAME|INSERT)\b", code)
    assert not re.search(r"\bCONSTRAINT\b|\bDEFAULT\b", code)                  # NULL heisst "wie Firma"
    assert not re.search(r"CREATE\s+FUNCTION", code)
    assert re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+([\w.]+)\(", code) == [WERK_F, SZENE_F]
    assert code.count(KOPF_WERK) == 1 and code.count(KOPF_SZENE) == 1
    # keine bestehende Funktion ersetzen (Brief 9): _video_werk_json, video_arbeit, video_szene_nehmen bleiben
    for alt in ("_video_werk_json", "video_arbeit", "video_szene_nehmen", "video_szene_oeffnen", "video_szene_ton_neu",
                "_video_zaehlen", "auftrag.stand_setzen"):
        assert alt not in code, alt


def test_funktionen_aendern_nur_die_wahl():
    """Kein Stand, keine Variante, kein Clip, kein veraltetes Video: eine Stimmaenderung loest nie ein Sprechen aus."""
    code = _ohne_kommentare(_sql())
    updates = re.findall(r"(?<!FOR )\bUPDATE\b\s+([\w.]+)\s+SET\s+(.*?)\s+WHERE", code, flags=re.DOTALL)
    assert updates == [("marketing.video_werke", "stimme_wahl = p_name"),
                       ("marketing.video_szenen", "stimme_wahl = p_name")]
    for f in (WERK_F, SZENE_F):
        rumpf = _definition(code, f)
        assert MUSTER in rumpf and "p_name IS NOT NULL AND p_name !~ " + MUSTER in rumpf, f
        assert "('werkbank', 'erzeugt', 'wartet_freigabe')" in rumpf, f
        assert "marketing._video_gesendet(" in rumpf, f
        for verboten in ("variante", "video_veraltet", "clip_datei", "stand =", "stand_setzen", "PERFORM"):
            assert verboten not in rumpf, (f, verboten)


def test_rechte_wie_video_szene_ton_neu():
    alt = _ohne_kommentare(M115.read_text(encoding="utf-8"))
    assert "REVOKE ALL ON FUNCTION marketing.video_szene_ton_neu(uuid) FROM PUBLIC;" in alt
    assert not re.search(r"\bGRANT\b", alt)
    code = _ohne_kommentare(_sql())
    assert re.findall(r"^REVOKE[^;]*;", code, flags=re.MULTILINE) == [
        f"REVOKE ALL ON FUNCTION {WERK_F}(uuid, text) FROM PUBLIC;",
        f"REVOKE ALL ON FUNCTION {SZENE_F}(uuid, text) FROM PUBLIC;"]
    assert not re.search(r"\bGRANT\b", code)
    assert not re.search(r"SECURITY\s+DEFINER|\bOWNER\s+TO\b|SET\s+search_path", code, flags=re.IGNORECASE)


def test_bestehende_migrationen_ohne_stimme_wahl():
    for datei in ALTE:
        code = _ohne_kommentare(datei.read_text(encoding="utf-8"))
        assert "stimme_wahl" not in code and "stimme_setzen" not in code, datei.name


# --- verify_116 ----------------------------------------------------------------------------------------------------

def test_verify_116_klammert_sich_selbst_in_rollback():
    v = _verify()
    zeilen = _code_zeilen(v)
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "ROLLBACK;"
    code = _ohne_kommentare(v).upper()
    assert "COMMIT" not in code and "VACUUM" not in code
    assert code.count("ROLLBACK") == 1 and len(re.findall(r"^\s*BEGIN;\s*$", code, flags=re.MULTILINE)) == 1
    assert "RAISE NOTICE 'verify_116 ok';" in v
    assert "password" not in v.lower()


def test_verify_116_prueft_spalten_funktionen_rechte_und_arbeiter_feld():
    v = _ohne_kommentare(_verify())
    for tabelle in ("video_werke", "video_szenen"):
        assert f"table_name = '{tabelle}' AND column_name = 'stimme_wahl'" in v, tabelle
    assert "is_nullable = 'YES'" in v
    for f in (WERK_F, SZENE_F):
        assert f"to_regprocedure('{f}(uuid, text)')" in v, f
        for rolle in ("public", "anon", "authenticated", "sales_app"):
            assert f"has_function_privilege('{rolle}', '{f}(uuid, text)', 'EXECUTE')" in v, (f, rolle)
    assert "marketing.video_arbeit()" in v and "marketing.video_szene_nehmen(" in v
    assert "? 'stimme_wahl'" in v


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg116") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (UNTERBAU, M096, M098, M099, M100, M101, M102, M106, M112, M115, M116, M116):   # 116 zweimal
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


# Hilfen je Probe (pg_temp, mit der Probe zurueckgerollt):
#   werk116(laden, n): Video-Auftrag, Gliederung und n Szenen ueber den Weg 'selbst' bis fertig (Auftrag werkbank)
#   s116(auftrag, nr): id der Szene nr
#   zeile116(szene): die Szene als jsonb ohne geaendert und vergeben_bis
#   werkzeile116(auftrag): das Werk als jsonb ohne geaendert
HILFEN_SQL = """
CREATE FUNCTION pg_temp.werk116(p_laden text, p_n int) RETURNS uuid LANGUAGE plpgsql AS $f$
DECLARE a uuid; g jsonb; s record; k text; r jsonb; n jsonb;
BEGIN
  a := auftrag.anlegen('sales', 'marketing', p_laden, 'probe', 'video', '{"thema":"Sauerteig"}');
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;
  PERFORM marketing.video_werk_beginnen(a);
  g := jsonb_build_object('titel', 'Sauerteig', 'stufen', jsonb_build_array(jsonb_build_object('name', 'Alles',
         'szenen', (SELECT jsonb_agg(jsonb_build_object('kurz', 's' || i)) FROM generate_series(1, p_n) i))));
  IF marketing.video_gliederung_setzen(a, g, '[]') IS NULL THEN RAISE EXCEPTION 'werk116: Gliederung'; END IF;
  k := (SELECT kennung FROM marketing.video_vorschlaege
         WHERE auftrag = a AND tor = 'gliederung' AND stand IN ('wartend', 'offen'));
  r := marketing.video_entscheiden(k, 'passt', 'selbst');
  IF r->>'ok' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'werk116: Gliederung %', r; END IF;
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = a ORDER BY nr LOOP
    k := marketing.video_szene_text_setzen(s.id, '{"sprechtext":"Probetext","bildart":"slide"}');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'text_ok' THEN RAISE EXCEPTION 'werk116: Text %', r; END IF;
    n := marketing.video_szene_nehmen(a, interval '20 min');
    k := marketing.video_szene_clip_setzen(s.id, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION 'werk116: Clip %', r; END IF;
  END LOOP;
  RETURN a;
END $f$;
CREATE FUNCTION pg_temp.s116(p_auftrag uuid, p_nr int) RETURNS uuid LANGUAGE sql AS $f$
  SELECT id FROM marketing.video_szenen WHERE auftrag = p_auftrag AND nr = p_nr;
$f$;
CREATE FUNCTION pg_temp.zeile116(p_szene uuid) RETURNS jsonb LANGUAGE sql AS $f$
  SELECT to_jsonb(s) - 'geaendert' - 'vergeben_bis' FROM marketing.video_szenen s WHERE id = p_szene;
$f$;
CREATE FUNCTION pg_temp.werkzeile116(p_auftrag uuid) RETURNS jsonb LANGUAGE sql AS $f$
  SELECT to_jsonb(w) - 'geaendert' FROM marketing.video_werke w WHERE auftrag = p_auftrag;
$f$;
CREATE TEMP TABLE w116 (name text PRIMARY KEY, a uuid);
"""


def _lauf(pg, rumpf: str, name: str) -> str:
    aus = pg.ausfuehren("BEGIN;\n" + HILFEN_SQL + rumpf
                        + f"\nDO $$ BEGIN RAISE NOTICE 'probe {name} ok'; END $$;\nROLLBACK;\n")
    assert f"probe {name} ok" in aus
    return aus


def _werk(name: str, laden: str, n: int = 2) -> str:
    return f"INSERT INTO w116 SELECT '{name}', pg_temp.werk116('{laden}', {n});\n"


def _a(name: str) -> str:
    return f"(SELECT a FROM w116 WHERE name = '{name}')"


@_OHNE_PG
def test_116_laeuft_wiederholbar_und_verify_116(pg):
    assert "verify_116 ok" in pg.ausfuehren(_verify())
    assert "verify_116 ok" in pg.ausfuehren(zusammensetzen([str(M116), str(VERIFY)]))
    rest = pg.ausfuehren("SELECT count(*) FROM auftrag.auftraege; SELECT count(*) FROM marketing.video_werke;")
    assert re.findall(r"^\s*(\d+)\s*$", rest, flags=re.MULTILINE) == ["0", "0"]


@_OHNE_PG
@pytest.mark.parametrize("auftrag_stand", ["werkbank", "erzeugt", "wartet_freigabe"])
def test_setzen_und_zuruecksetzen_aendert_nur_die_wahl(pg, auftrag_stand):
    """Werk und Szene: setzen, gleichen Wert noch einmal, zuruecksetzen (NULL). Stand der Szene, Variante, Clip,
    Werk (veraltet) und Auftrag bleiben, wie sie waren; geoeffnet und gesprochen wird nichts."""
    _lauf(pg, _werk("o", "p116a") + f"""DO $$
DECLARE a uuid := {_a('o')}; sid uuid; s_vorher jsonb; w_vorher jsonb; s2_vorher jsonb;
BEGIN
  UPDATE auftrag.auftraege SET stand = '{auftrag_stand}' WHERE id = a;
  sid := pg_temp.s116(a, 2);
  s_vorher := pg_temp.zeile116(sid); s2_vorher := pg_temp.zeile116(pg_temp.s116(a, 1));
  w_vorher := pg_temp.werkzeile116(a);
  IF s_vorher->'stimme_wahl' IS DISTINCT FROM 'null'::jsonb OR w_vorher->'stimme_wahl' IS DISTINCT FROM 'null'::jsonb THEN
    RAISE EXCEPTION 'Vorgabe nicht NULL: % %', s_vorher, w_vorher; END IF;
  IF NOT marketing.video_werk_stimme_setzen(a, 'eigene-b') THEN RAISE EXCEPTION 'Werk setzen'; END IF;
  IF NOT marketing.video_werk_stimme_setzen(a, 'eigene-b') THEN RAISE EXCEPTION 'Werk gleich'; END IF;
  IF NOT marketing.video_szene_stimme_setzen(sid, 'eigene_c9') THEN RAISE EXCEPTION 'Szene setzen'; END IF;
  IF (SELECT stimme_wahl FROM marketing.video_werke WHERE auftrag = a) IS DISTINCT FROM 'eigene-b'
     OR (SELECT stimme_wahl FROM marketing.video_szenen WHERE id = sid) IS DISTINCT FROM 'eigene_c9' THEN
    RAISE EXCEPTION 'nicht gesetzt'; END IF;
  IF pg_temp.zeile116(sid) - 'stimme_wahl' IS DISTINCT FROM s_vorher - 'stimme_wahl'
     OR pg_temp.zeile116(pg_temp.s116(a, 1)) IS DISTINCT FROM s2_vorher
     OR pg_temp.werkzeile116(a) - 'stimme_wahl' IS DISTINCT FROM w_vorher - 'stimme_wahl'
     OR (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM '{auftrag_stand}' THEN
    RAISE EXCEPTION 'mehr als die Wahl geaendert'; END IF;
  IF NOT marketing.video_werk_stimme_setzen(a, NULL) OR NOT marketing.video_szene_stimme_setzen(sid, NULL) THEN
    RAISE EXCEPTION 'zuruecksetzen'; END IF;
  IF pg_temp.zeile116(sid) IS DISTINCT FROM s_vorher OR pg_temp.werkzeile116(a) IS DISTINCT FROM w_vorher THEN
    RAISE EXCEPTION 'nicht zurueck: % / %', pg_temp.zeile116(sid), s_vorher; END IF;
  IF NOT marketing.video_szene_stimme_setzen(sid, repeat('a', 32)) OR NOT marketing.video_szene_stimme_setzen(sid, '0')
  THEN RAISE EXCEPTION 'Grenzwerte des Musters'; END IF;
END $$;
""", f"setzen-{auftrag_stand}")


@_OHNE_PG
def test_stand_der_szene_bleibt_in_jedem_stand(pg):
    """Auch an einer Szene in text_ok, wird_erzeugt (mit Leihe) oder mit Fehler: nur die Wahl aendert sich."""
    _lauf(pg, _werk("o", "p116b", 3) + f"""DO $$
DECLARE a uuid := {_a('o')}; s record; vorher jsonb;
BEGIN
  UPDATE marketing.video_szenen SET stand = 'text_ok' WHERE id = pg_temp.s116(a, 1);
  UPDATE marketing.video_szenen SET stand = 'wird_erzeugt', vergeben_bis = now() + interval '20 min'
   WHERE id = pg_temp.s116(a, 2);
  UPDATE marketing.video_szenen SET stand = 'text_ok', fehler = 'kaputt' WHERE id = pg_temp.s116(a, 3);
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = a LOOP
    vorher := to_jsonb((SELECT x FROM marketing.video_szenen x WHERE x.id = s.id));
    IF NOT marketing.video_szene_stimme_setzen(s.id, 'eigene-a') THEN RAISE EXCEPTION 'abgelehnt'; END IF;
    IF to_jsonb((SELECT x FROM marketing.video_szenen x WHERE x.id = s.id)) - 'stimme_wahl'
       IS DISTINCT FROM vorher - 'stimme_wahl' THEN
      RAISE EXCEPTION 'Szene veraendert: %', vorher; END IF;
  END LOOP;
END $$;
""", "stand-bleibt")


@_OHNE_PG
def test_falscher_name_wird_abgelehnt(pg):
    _lauf(pg, _werk("o", "p116c", 1) + f"""DO $$
DECLARE a uuid := {_a('o')}; sid uuid; name text;
BEGIN
  sid := pg_temp.s116(a, 1);
  PERFORM marketing.video_werk_stimme_setzen(a, 'eigene-a');
  PERFORM marketing.video_szene_stimme_setzen(sid, 'eigene-a');
  FOREACH name IN ARRAY ARRAY['', 'Eigene', '-a', '_a', 'a b', 'a.b', repeat('a', 33), E'a\\n', 'ä', 'a;b', 'a/b',
                              'AbCdEfGh12345678'] LOOP
    IF marketing.video_werk_stimme_setzen(a, name) OR marketing.video_szene_stimme_setzen(sid, name) THEN
      RAISE EXCEPTION 'falscher Name angenommen: %', name; END IF;
  END LOOP;
  IF (SELECT stimme_wahl FROM marketing.video_werke WHERE auftrag = a) IS DISTINCT FROM 'eigene-a'
     OR (SELECT stimme_wahl FROM marketing.video_szenen WHERE id = sid) IS DISTINCT FROM 'eigene-a' THEN
    RAISE EXCEPTION 'Wahl bei Ablehnung geaendert'; END IF;
END $$;
""", "falscher-name")


@_OHNE_PG
@pytest.mark.parametrize("auftrag_stand", ["in_arbeit", "fertig", "abgebrochen", "fehler", "abgelaufen", "offen"])
def test_falscher_stand_wird_abgelehnt(pg, auftrag_stand):
    _lauf(pg, _werk("o", "p116d", 1) + f"""DO $$
DECLARE a uuid := {_a('o')}; sid uuid;
BEGIN
  sid := pg_temp.s116(a, 1);
  UPDATE auftrag.auftraege SET stand = '{auftrag_stand}' WHERE id = a;
  IF marketing.video_werk_stimme_setzen(a, 'eigene-a') OR marketing.video_szene_stimme_setzen(sid, 'eigene-a')
     OR marketing.video_werk_stimme_setzen(a, NULL) OR marketing.video_szene_stimme_setzen(sid, NULL) THEN
    RAISE EXCEPTION 'Stand % angenommen', '{auftrag_stand}'; END IF;
  IF (SELECT stimme_wahl FROM marketing.video_werke WHERE auftrag = a) IS NOT NULL
     OR (SELECT stimme_wahl FROM marketing.video_szenen WHERE id = sid) IS NOT NULL THEN
    RAISE EXCEPTION 'geschrieben'; END IF;
END $$;
""", f"stand-{auftrag_stand}")


@_OHNE_PG
def test_gesendeter_auftrag_und_unbekanntes_wird_abgelehnt(pg):
    """Schon gesendet (ergebnis.gesendet, wie marketing._video_gesendet), der Auftrag steht aber noch in werkbank:
    die Funktionen pruefen das selbst. Dazu unbekannte Ids und NULL."""
    _lauf(pg, _werk("o", "p116e", 1) + f"""DO $$
DECLARE a uuid := {_a('o')}; sid uuid;
BEGIN
  sid := pg_temp.s116(a, 1);
  UPDATE auftrag.auftraege SET ergebnis = ergebnis || '{{"gesendet": true}}'::jsonb WHERE id = a;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) <> 'werkbank' OR NOT marketing._video_gesendet(a) THEN
    RAISE EXCEPTION 'Probe nicht gesendet'; END IF;
  IF marketing.video_werk_stimme_setzen(a, 'eigene-a') OR marketing.video_szene_stimme_setzen(sid, 'eigene-a')
     OR marketing.video_werk_stimme_setzen(a, NULL) OR marketing.video_szene_stimme_setzen(sid, NULL) THEN
    RAISE EXCEPTION 'gesendet angenommen'; END IF;
  IF marketing.video_werk_stimme_setzen('00000000-0000-4000-8000-000000000000', 'eigene-a')
     OR marketing.video_szene_stimme_setzen('00000000-0000-4000-8000-000000000000', 'eigene-a')
     OR marketing.video_werk_stimme_setzen(NULL, 'eigene-a') OR marketing.video_szene_stimme_setzen(NULL, 'eigene-a') THEN
    RAISE EXCEPTION 'unbekannt angenommen'; END IF;
END $$;
""", "gesendet")


@_OHNE_PG
def test_arbeiter_sieht_die_szenenwahl_von_selbst_die_werkwahl_nicht(pg):
    """video_arbeit und video_szene_nehmen geben die Szene per to_jsonb aus: stimme_wahl der Szene kommt von selbst.
    Das Werk baut _video_werk_json Feld fuer Feld: stimme_wahl des Werks fehlt dort (darum liest die API sie selbst
    ueber to_jsonb(w), statt eine bestehende Funktion zu ersetzen)."""
    _lauf(pg, _werk("o", "p116f", 1) + f"""DO $$
DECLARE a uuid := {_a('o')}; sid uuid; w jsonb; n jsonb;
BEGIN
  sid := pg_temp.s116(a, 1);
  PERFORM marketing.video_werk_stimme_setzen(a, 'eigene-b');
  PERFORM marketing.video_szene_stimme_setzen(sid, 'eigene-c');
  PERFORM marketing.video_szene_ton_neu(sid);
  SELECT x INTO w FROM marketing.video_arbeit() x WHERE x->>'auftrag' = a::text;
  IF w->'szenen'->0->>'stimme_wahl' IS DISTINCT FROM 'eigene-c' THEN
    RAISE EXCEPTION 'video_arbeit ohne Szenenwahl: %', w->'szenen'->0; END IF;
  IF w ? 'stimme_wahl' THEN RAISE EXCEPTION 'unerwartet: Werkwahl in _video_werk_json'; END IF;
  IF (SELECT to_jsonb(x)->>'stimme_wahl' FROM marketing.video_werke x WHERE x.auftrag = a) IS DISTINCT FROM 'eigene-b'
  THEN RAISE EXCEPTION 'to_jsonb(w) ohne Werkwahl'; END IF;
  n := marketing.video_szene_nehmen(a, interval '20 min');
  IF n->>'stimme_wahl' IS DISTINCT FROM 'eigene-c' THEN RAISE EXCEPTION 'nehmen ohne Szenenwahl: %', n; END IF;
END $$;
""", "arbeiter")


@_OHNE_PG
def test_rechte(pg):
    for f in (WERK_F, SZENE_F):
        bedingung = " AND ".join(f"NOT has_function_privilege('{r}', '{f}(uuid, text)', 'EXECUTE')"
                                 for r in ("public", "sales_app", "anon", "authenticated"))
        _lauf(pg, f"DO $$ BEGIN IF ({bedingung}) IS NOT TRUE THEN RAISE EXCEPTION 'Rechte zu weit'; END IF; END $$;\n",
              "rechte-" + f.rsplit(".", 1)[1])
