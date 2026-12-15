-- verify_116: Stimmwahl je Auftrag und je Szene (116). Klammert sich selbst in BEGIN ... ROLLBACK und aendert darum
-- nie etwas. Ueber scripts/migration_probe (116 + verify_116) werden die Zeilen BEGIN; und ROLLBACK; herausgenommen,
-- dann laeuft alles in der umschliessenden Transaktion mit ROLLBACK. Kein COMMIT, kein VACUUM.
-- Ein Probe-Auftrag im Laden p116v (direkt auf in_arbeit gesetzt, nicht ueber video_naechster; fremde Zeilen werden
-- nicht angefasst). Die Grenze von 20 Auftraegen je Absender zaehlt die echten Auftraege von heute mit.
-- 116.1 Spalten, 116.2 Funktionen und Rechte, 116.3 Wirkung, 116.4 Ablehnung, 116.5 Feld in der Arbeiter-Ausgabe.
BEGIN;

CREATE TEMP TABLE t116 (k text PRIMARY KEY, v uuid);

-- 116.1: Spalten da (text, NULL erlaubt: NULL heisst "wie Firma")
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'marketing' AND table_name = 'video_werke' AND column_name = 'stimme_wahl'
                    AND data_type = 'text' AND is_nullable = 'YES' AND column_default IS NULL) THEN
    RAISE EXCEPTION 'verify_116: (1) video_werke.stimme_wahl fehlt oder falsch'; END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'marketing' AND table_name = 'video_szenen' AND column_name = 'stimme_wahl'
                    AND data_type = 'text' AND is_nullable = 'YES' AND column_default IS NULL) THEN
    RAISE EXCEPTION 'verify_116: (1) video_szenen.stimme_wahl fehlt oder falsch'; END IF;
END $$;

-- 116.2: Funktionen da, geben boolean zurueck, nur fuer den Besitzer (wie video_szene_ton_neu)
DO $$ BEGIN
  IF to_regprocedure('marketing.video_werk_stimme_setzen(uuid, text)') IS NULL
     OR to_regprocedure('marketing.video_szene_stimme_setzen(uuid, text)') IS NULL THEN
    RAISE EXCEPTION 'verify_116: (2) Funktion fehlt'; END IF;
  IF (SELECT prorettype::regtype::text FROM pg_proc
       WHERE oid = to_regprocedure('marketing.video_werk_stimme_setzen(uuid, text)')) IS DISTINCT FROM 'boolean'
     OR (SELECT prorettype::regtype::text FROM pg_proc
          WHERE oid = to_regprocedure('marketing.video_szene_stimme_setzen(uuid, text)')) IS DISTINCT FROM 'boolean' THEN
    RAISE EXCEPTION 'verify_116: (2) Funktion gibt nicht boolean zurueck'; END IF;
  IF has_function_privilege('public', 'marketing.video_werk_stimme_setzen(uuid, text)', 'EXECUTE')
     OR has_function_privilege('public', 'marketing.video_szene_stimme_setzen(uuid, text)', 'EXECUTE') THEN
    RAISE EXCEPTION 'verify_116: (2) PUBLIC darf ausfuehren'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon')
     AND (has_function_privilege('anon', 'marketing.video_werk_stimme_setzen(uuid, text)', 'EXECUTE')
          OR has_function_privilege('anon', 'marketing.video_szene_stimme_setzen(uuid, text)', 'EXECUTE')) THEN
    RAISE EXCEPTION 'verify_116: (2) anon darf ausfuehren'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated')
     AND (has_function_privilege('authenticated', 'marketing.video_werk_stimme_setzen(uuid, text)', 'EXECUTE')
          OR has_function_privilege('authenticated', 'marketing.video_szene_stimme_setzen(uuid, text)', 'EXECUTE')) THEN
    RAISE EXCEPTION 'verify_116: (2) authenticated darf ausfuehren'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sales_app')
     AND (has_function_privilege('sales_app', 'marketing.video_werk_stimme_setzen(uuid, text)', 'EXECUTE')
          OR has_function_privilege('sales_app', 'marketing.video_szene_stimme_setzen(uuid, text)', 'EXECUTE')) THEN
    RAISE EXCEPTION 'verify_116: (2) sales_app darf ausfuehren'; END IF;
END $$;

-- Probe: Video-Auftrag mit zwei Szenen ueber den Weg 'selbst' bis fertig (Auftrag dann werkbank)
DO $$
DECLARE a uuid; g jsonb; s record; k text; r jsonb; n jsonb;
BEGIN
  a := auftrag.anlegen('sales', 'marketing', 'p116v', 'probe', 'video', '{"thema":"Sauerteig"}');
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;
  PERFORM marketing.video_werk_beginnen(a);
  g := jsonb_build_object('titel', 'Sauerteig', 'stufen', jsonb_build_array(jsonb_build_object('name', 'Alles',
         'szenen', jsonb_build_array(jsonb_build_object('kurz', 's1'), jsonb_build_object('kurz', 's2')))));
  IF marketing.video_gliederung_setzen(a, g, '[]') IS NULL THEN RAISE EXCEPTION 'verify_116: Gliederung'; END IF;
  k := (SELECT kennung FROM marketing.video_vorschlaege
         WHERE auftrag = a AND tor = 'gliederung' AND stand IN ('wartend', 'offen'));
  r := marketing.video_entscheiden(k, 'passt', 'selbst');
  IF r->>'ok' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'verify_116: Gliederung %', r; END IF;
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = a ORDER BY nr LOOP
    k := marketing.video_szene_text_setzen(s.id, '{"sprechtext":"Probetext","bildart":"slide"}');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'text_ok' THEN RAISE EXCEPTION 'verify_116: Text %', r; END IF;
    n := marketing.video_szene_nehmen(a, interval '20 min');
    k := marketing.video_szene_clip_setzen(s.id, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION 'verify_116: Clip %', r; END IF;
  END LOOP;
  INSERT INTO t116 VALUES ('a', a),
    ('s1', (SELECT id FROM marketing.video_szenen WHERE auftrag = a AND nr = 1)),
    ('s2', (SELECT id FROM marketing.video_szenen WHERE auftrag = a AND nr = 2));
  IF EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = a AND (stand <> 'fertig' OR stimme_wahl IS NOT NULL))
     OR (SELECT stimme_wahl FROM marketing.video_werke WHERE auftrag = a) IS NOT NULL THEN
    RAISE EXCEPTION 'verify_116: Probe nicht fertig oder Wahl nicht leer'; END IF;
END $$;

-- 116.3: Wirkung: nur die Wahl aendert sich (Stand, Variante, Clip, Video bleiben); NULL setzt zurueck
DO $$
DECLARE a uuid := (SELECT v FROM t116 WHERE k = 'a');
        s1 uuid := (SELECT v FROM t116 WHERE k = 's1');
        s_vorher jsonb; w_vorher jsonb;
BEGIN
  s_vorher := (SELECT to_jsonb(s) FROM marketing.video_szenen s WHERE id = s1);
  w_vorher := (SELECT to_jsonb(w) FROM marketing.video_werke w WHERE auftrag = a);
  IF NOT marketing.video_werk_stimme_setzen(a, 'probe-werk') OR NOT marketing.video_szene_stimme_setzen(s1, 'probe_s1') THEN
    RAISE EXCEPTION 'verify_116: (3) abgelehnt'; END IF;
  IF (SELECT stimme_wahl FROM marketing.video_werke WHERE auftrag = a) IS DISTINCT FROM 'probe-werk'
     OR (SELECT stimme_wahl FROM marketing.video_szenen WHERE id = s1) IS DISTINCT FROM 'probe_s1' THEN
    RAISE EXCEPTION 'verify_116: (3) Wahl nicht gesetzt'; END IF;
  IF (SELECT to_jsonb(s) - 'stimme_wahl' FROM marketing.video_szenen s WHERE id = s1) IS DISTINCT FROM s_vorher - 'stimme_wahl'
     OR (SELECT to_jsonb(w) - 'stimme_wahl' FROM marketing.video_werke w WHERE auftrag = a)
        IS DISTINCT FROM w_vorher - 'stimme_wahl'
     OR (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'werkbank' THEN
    RAISE EXCEPTION 'verify_116: (3) mehr als die Wahl geaendert'; END IF;
  IF NOT marketing.video_szene_stimme_setzen(s1, NULL) THEN RAISE EXCEPTION 'verify_116: (3) Zuruecksetzen abgelehnt'; END IF;
  IF (SELECT to_jsonb(s) FROM marketing.video_szenen s WHERE id = s1) IS DISTINCT FROM s_vorher THEN
    RAISE EXCEPTION 'verify_116: (3) Zuruecksetzen falsch'; END IF;
  IF NOT marketing.video_szene_stimme_setzen(s1, 'probe_s1') THEN RAISE EXCEPTION 'verify_116: (3) erneut'; END IF;
END $$;

-- 116.4: Ablehnung: falscher Name, unbekannt, gesendet, Auftrag in einem anderen Stand; nichts aendert sich
DO $$
DECLARE a uuid := (SELECT v FROM t116 WHERE k = 'a');
        s2 uuid := (SELECT v FROM t116 WHERE k = 's2');
BEGIN
  IF marketing.video_szene_stimme_setzen(s2, 'Gross') OR marketing.video_werk_stimme_setzen(a, '-a')
     OR marketing.video_szene_stimme_setzen(s2, repeat('a', 33)) OR marketing.video_werk_stimme_setzen(a, '') THEN
    RAISE EXCEPTION 'verify_116: (4) falscher Name angenommen'; END IF;
  IF marketing.video_szene_stimme_setzen(md5('verify_116/unbekannt')::uuid, 'probe')
     OR marketing.video_werk_stimme_setzen(md5('verify_116/unbekannt')::uuid, 'probe') THEN
    RAISE EXCEPTION 'verify_116: (4) unbekannt angenommen'; END IF;
  UPDATE auftrag.auftraege SET ergebnis = ergebnis || '{"gesendet": true}'::jsonb WHERE id = a;
  IF marketing.video_szene_stimme_setzen(s2, 'probe') OR marketing.video_werk_stimme_setzen(a, NULL) THEN
    RAISE EXCEPTION 'verify_116: (4) gesendet angenommen'; END IF;
  UPDATE auftrag.auftraege SET ergebnis = ergebnis - 'gesendet', stand = 'abgebrochen' WHERE id = a;
  IF marketing.video_szene_stimme_setzen(s2, 'probe') OR marketing.video_werk_stimme_setzen(a, NULL) THEN
    RAISE EXCEPTION 'verify_116: (4) abgebrochen angenommen'; END IF;
  UPDATE auftrag.auftraege SET stand = 'werkbank' WHERE id = a;
  IF (SELECT stimme_wahl FROM marketing.video_szenen WHERE id = s2) IS NOT NULL
     OR (SELECT stimme_wahl FROM marketing.video_werke WHERE auftrag = a) IS DISTINCT FROM 'probe-werk' THEN
    RAISE EXCEPTION 'verify_116: (4) bei Ablehnung geschrieben'; END IF;
END $$;

-- 116.5: Der Arbeiter sieht die Szenenwahl (video_arbeit und video_szene_nehmen per to_jsonb), die Werkwahl liest die
-- API ueber to_jsonb(w)
DO $$
DECLARE a uuid := (SELECT v FROM t116 WHERE k = 'a');
        s1 uuid := (SELECT v FROM t116 WHERE k = 's1');
        w jsonb; n jsonb;
BEGIN
  IF NOT marketing.video_szene_ton_neu(s1) THEN RAISE EXCEPTION 'verify_116: (5) ton_neu'; END IF;
  SELECT x INTO w FROM marketing.video_arbeit() x WHERE x->>'auftrag' = a::text;
  IF w IS NULL OR EXISTS (SELECT 1 FROM jsonb_array_elements(w->'szenen') e WHERE NOT (e ? 'stimme_wahl'))
     OR (SELECT e->>'stimme_wahl' FROM jsonb_array_elements(w->'szenen') e WHERE e->>'id' = s1::text)
        IS DISTINCT FROM 'probe_s1' THEN
    RAISE EXCEPTION 'verify_116: (5) video_arbeit ohne stimme_wahl'; END IF;
  n := marketing.video_szene_nehmen(a, interval '20 min');
  IF n IS NULL OR NOT (n ? 'stimme_wahl') OR n->>'stimme_wahl' IS DISTINCT FROM 'probe_s1' THEN
    RAISE EXCEPTION 'verify_116: (5) video_szene_nehmen ohne stimme_wahl'; END IF;
  IF (SELECT to_jsonb(x)->>'stimme_wahl' FROM marketing.video_werke x WHERE x.auftrag = a) IS DISTINCT FROM 'probe-werk' THEN
    RAISE EXCEPTION 'verify_116: (5) Werkwahl nicht lesbar'; END IF;
END $$;

DO $$ BEGIN
  RAISE NOTICE 'verify_116 ok';
END $$;

ROLLBACK;
