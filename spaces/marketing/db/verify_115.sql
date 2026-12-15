-- verify_115: "Nur Ton neu" behaelt das Layout (115). Klammert sich selbst in BEGIN ... ROLLBACK und aendert darum nie
-- etwas. Ueber scripts/migration_probe (115 + verify_115) werden die Zeilen BEGIN; und ROLLBACK; herausgenommen, dann
-- laeuft alles in der umschliessenden Transaktion mit ROLLBACK. Kein COMMIT, kein VACUUM.
-- Ein Probe-Auftrag im Laden p115v (direkt auf in_arbeit gesetzt, nicht ueber video_naechster; fremde Zeilen werden
-- nicht angefasst). Die Grenze von 20 Auftraegen je Absender zaehlt die echten Auftraege von heute mit.
-- 115.1 Spalte, 115.2 Funktion und Rechte, 115.3 Wirkung, 115.4 Ablehnung, 115.5 Feld in der Arbeiter-Ausgabe.
BEGIN;

CREATE TEMP TABLE t115 (k text PRIMARY KEY, v uuid);

-- 115.1: Spalte da (Typ, Pflicht, Vorgabe 0)
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'marketing' AND table_name = 'video_szenen' AND column_name = 'layout_versatz'
                    AND data_type = 'integer' AND is_nullable = 'NO' AND column_default = '0') THEN
    RAISE EXCEPTION 'verify_115: (1) video_szenen.layout_versatz fehlt oder falsch'; END IF;
END $$;

-- 115.2: Funktion da, gibt boolean zurueck, nur fuer den Besitzer (wie video_szene_oeffnen)
DO $$ BEGIN
  IF to_regprocedure('marketing.video_szene_ton_neu(uuid)') IS NULL THEN
    RAISE EXCEPTION 'verify_115: (2) video_szene_ton_neu fehlt'; END IF;
  IF (SELECT prorettype::regtype::text FROM pg_proc
       WHERE oid = to_regprocedure('marketing.video_szene_ton_neu(uuid)')) IS DISTINCT FROM 'boolean' THEN
    RAISE EXCEPTION 'verify_115: (2) video_szene_ton_neu gibt nicht boolean zurueck'; END IF;
  IF has_function_privilege('public', 'marketing.video_szene_ton_neu(uuid)', 'EXECUTE') THEN
    RAISE EXCEPTION 'verify_115: (2) PUBLIC darf video_szene_ton_neu ausfuehren'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon')
     AND has_function_privilege('anon', 'marketing.video_szene_ton_neu(uuid)', 'EXECUTE') THEN
    RAISE EXCEPTION 'verify_115: (2) anon darf video_szene_ton_neu ausfuehren'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated')
     AND has_function_privilege('authenticated', 'marketing.video_szene_ton_neu(uuid)', 'EXECUTE') THEN
    RAISE EXCEPTION 'verify_115: (2) authenticated darf video_szene_ton_neu ausfuehren'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sales_app')
     AND has_function_privilege('sales_app', 'marketing.video_szene_ton_neu(uuid)', 'EXECUTE') THEN
    RAISE EXCEPTION 'verify_115: (2) sales_app darf video_szene_ton_neu ausfuehren'; END IF;
END $$;

-- Probe: Video-Auftrag mit zwei Szenen ueber den Weg 'selbst' bis fertig (Auftrag dann werkbank)
DO $$
DECLARE a uuid; g jsonb; s record; k text; r jsonb; n jsonb;
BEGIN
  a := auftrag.anlegen('sales', 'marketing', 'p115v', 'probe', 'video', '{"thema":"Sauerteig"}');
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;
  PERFORM marketing.video_werk_beginnen(a);
  g := jsonb_build_object('titel', 'Sauerteig', 'stufen', jsonb_build_array(jsonb_build_object('name', 'Alles',
         'szenen', jsonb_build_array(jsonb_build_object('kurz', 's1'), jsonb_build_object('kurz', 's2')))));
  IF marketing.video_gliederung_setzen(a, g, '[]') IS NULL THEN RAISE EXCEPTION 'verify_115: Gliederung'; END IF;
  k := (SELECT kennung FROM marketing.video_vorschlaege
         WHERE auftrag = a AND tor = 'gliederung' AND stand IN ('wartend', 'offen'));
  r := marketing.video_entscheiden(k, 'passt', 'selbst');
  IF r->>'ok' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'verify_115: Gliederung %', r; END IF;
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = a ORDER BY nr LOOP
    k := marketing.video_szene_text_setzen(s.id, '{"sprechtext":"Probetext","bildart":"slide"}');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'text_ok' THEN RAISE EXCEPTION 'verify_115: Text %', r; END IF;
    n := marketing.video_szene_nehmen(a, interval '20 min');
    k := marketing.video_szene_clip_setzen(s.id, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION 'verify_115: Clip %', r; END IF;
  END LOOP;
  INSERT INTO t115 VALUES ('a', a),
    ('s1', (SELECT id FROM marketing.video_szenen WHERE auftrag = a AND nr = 1)),
    ('s2', (SELECT id FROM marketing.video_szenen WHERE auftrag = a AND nr = 2));
  IF EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = a AND (stand <> 'fertig' OR layout_versatz <> 0)) THEN
    RAISE EXCEPTION 'verify_115: Probe nicht fertig oder Versatz nicht 0'; END IF;
END $$;

-- 115.3: Wirkung wie video_szene_oeffnen ohne Wunsch, dazu layout_versatz - 1 (variante + layout_versatz bleibt)
DO $$
DECLARE a uuid := (SELECT v FROM t115 WHERE k = 'a');
        s1 uuid := (SELECT v FROM t115 WHERE k = 's1');
        vorher marketing.video_szenen; nachher marketing.video_szenen;
BEGIN
  SELECT * INTO vorher FROM marketing.video_szenen WHERE id = s1;
  IF NOT marketing.video_szene_ton_neu(s1) THEN RAISE EXCEPTION 'verify_115: (3) abgelehnt'; END IF;
  SELECT * INTO nachher FROM marketing.video_szenen WHERE id = s1;
  IF nachher.stand <> 'text_ok' OR nachher.variante <> vorher.variante + 1
     OR nachher.layout_versatz <> vorher.layout_versatz - 1
     OR nachher.variante + nachher.layout_versatz <> vorher.variante + vorher.layout_versatz
     OR nachher.clip_datei IS NOT NULL OR nachher.dauer_s IS NOT NULL OR nachher.fehler IS NOT NULL
     OR nachher.sprechtext IS DISTINCT FROM vorher.sprechtext OR nachher.fassung IS DISTINCT FROM vorher.fassung
     OR nachher.bild IS DISTINCT FROM vorher.bild THEN
    RAISE EXCEPTION 'verify_115: (3) Wirkung falsch'; END IF;
  IF NOT (SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = a) THEN
    RAISE EXCEPTION 'verify_115: (3) Video nicht veraltet'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'werkbank' THEN
    RAISE EXCEPTION 'verify_115: (3) Auftrag nicht werkbank'; END IF;
  IF (SELECT stand FROM marketing.video_szenen WHERE id = (SELECT v FROM t115 WHERE k = 's2')) <> 'fertig' THEN
    RAISE EXCEPTION 'verify_115: (3) Nachbarszene angefasst'; END IF;
END $$;

-- 115.4: Ablehnung wie video_szene_oeffnen: nicht fertig, unbekannt, Auftrag in einem anderen Stand
DO $$
DECLARE a uuid := (SELECT v FROM t115 WHERE k = 'a');
        s1 uuid := (SELECT v FROM t115 WHERE k = 's1');
        s2 uuid := (SELECT v FROM t115 WHERE k = 's2');
        vorher jsonb;
BEGIN
  vorher := (SELECT to_jsonb(s) FROM marketing.video_szenen s WHERE id = s1);
  IF marketing.video_szene_ton_neu(s1)
     OR (SELECT to_jsonb(s) FROM marketing.video_szenen s WHERE id = s1) IS DISTINCT FROM vorher THEN
    RAISE EXCEPTION 'verify_115: (4) nicht fertige Szene angenommen'; END IF;
  IF marketing.video_szene_ton_neu(md5('verify_115/unbekannt')::uuid) THEN
    RAISE EXCEPTION 'verify_115: (4) unbekannte Szene angenommen'; END IF;
  UPDATE auftrag.auftraege SET stand = 'abgebrochen' WHERE id = a;
  vorher := (SELECT to_jsonb(s) FROM marketing.video_szenen s WHERE id = s2);
  IF marketing.video_szene_ton_neu(s2)
     OR (SELECT to_jsonb(s) FROM marketing.video_szenen s WHERE id = s2) IS DISTINCT FROM vorher THEN
    RAISE EXCEPTION 'verify_115: (4) Szene eines abgebrochenen Auftrags angenommen'; END IF;
  UPDATE auftrag.auftraege SET stand = 'werkbank' WHERE id = a;
END $$;

-- 115.5: Der Arbeiter sieht das Feld (video_arbeit und video_szene_nehmen geben die Szene per to_jsonb aus)
DO $$
DECLARE a uuid := (SELECT v FROM t115 WHERE k = 'a');
        s1 uuid := (SELECT v FROM t115 WHERE k = 's1');
        w jsonb; n jsonb;
BEGIN
  SELECT x INTO w FROM marketing.video_arbeit() x WHERE x->>'auftrag' = a::text;
  IF w IS NULL OR EXISTS (SELECT 1 FROM jsonb_array_elements(w->'szenen') e WHERE NOT (e ? 'layout_versatz'))
     OR (SELECT (e->>'layout_versatz')::int FROM jsonb_array_elements(w->'szenen') e WHERE e->>'id' = s1::text)
        IS DISTINCT FROM -1 THEN
    RAISE EXCEPTION 'verify_115: (5) video_arbeit ohne layout_versatz'; END IF;
  n := marketing.video_szene_nehmen(a, interval '20 min');
  IF n IS NULL OR NOT (n ? 'layout_versatz') OR (n->>'layout_versatz')::int IS DISTINCT FROM -1 THEN
    RAISE EXCEPTION 'verify_115: (5) video_szene_nehmen ohne layout_versatz'; END IF;
END $$;

DO $$ BEGIN
  RAISE NOTICE 'verify_115 ok';
END $$;

ROLLBACK;
