-- verify_113: Kaestchen je Unterlage und Stilprofil der Marke (113). Klammert sich selbst in BEGIN ... ROLLBACK und
-- aendert darum nie etwas. Ueber scripts/migration_probe (113 + verify_113) werden die Zeilen BEGIN; und ROLLBACK;
-- herausgenommen, dann laeuft alles in der umschliessenden Transaktion mit ROLLBACK. Kein COMMIT, kein VACUUM.
-- Probe-Marken probe_113_a und probe_113_b. Wer direkt einfuegt (mandanten, marken_unterlagen, marken_spiegel),
-- nennt jede Pflichtspalte selbst, denn die echte Datenbank weicht von einer frisch gebauten ab. Laeuft als die
-- Rolle der Sitzung (Besitzer des Schemas) und nimmt nichts ueber andere Rollen an.
-- Gleichzeitige Aufrufe (umhaken gegen melden) brauchen zwei Sitzungen und sind hier nicht pruefbar.
BEGIN;

-- Hilfe: fuehrt eine Anweisung aus und gibt 'SQLSTATE Meldung' zurueck (NULL = kein Fehler).
CREATE FUNCTION pg_temp.v113_fehler(p_sql text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE p_sql;
  RETURN NULL;
EXCEPTION WHEN others THEN
  RETURN SQLSTATE || ' ' || SQLERRM;
END $$;

-- Hilfe: zwecke|zwecke_von|frage einer Probe-Unterlage als ein Text
CREATE FUNCTION pg_temp.v113_zeile(p_id uuid) RETURNS text LANGUAGE sql AS $$
  SELECT zwecke::text || '|' || zwecke_von || '|' || coalesce(frage, '<null>')
    FROM marketing.marken_unterlagen WHERE id = p_id
$$;

-- Probe-Marken und -Unterlagen (alle NOT-NULL-Spalten von mandanten und marken_unterlagen gefuellt)
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE id LIKE 'probe\_113\_%') THEN
    RAISE EXCEPTION 'verify_113: Probe-Marken probe_113_* stehen schon da'; END IF;
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, einrichtung_stand,
                                   eingerichtet_von) VALUES
    ('probe_113_a', 'Probe 113 A', true, '{}', '{}', NULL, '{}', NULL),
    ('probe_113_b', 'Probe 113 B', true, '{}', '{}', NULL, '{}', NULL);
  INSERT INTO marketing.marken_unterlagen (id, mandant, dateiname, anzeigename, art, groesse, angelegt_am,
                                           angelegt_von, gegeben_am) VALUES
    (md5('probe_113_a/folien')::uuid, 'probe_113_a', 'unt-' || md5('probe_113_folien') || '.pptx', 'vorbild.pptx',
     'folien', 100, now(), 'verify_113', NULL),
    (md5('probe_113_a/bild')::uuid, 'probe_113_a', 'unt-' || md5('probe_113_bild') || '.png', 'figur.png',
     'bild', 100, now(), 'verify_113', NULL),
    (md5('probe_113_a/text')::uuid, 'probe_113_a', 'unt-' || md5('probe_113_text') || '.md', 'notizen.md',
     'text', 100, now(), 'verify_113', NULL),
    (md5('probe_113_b/folien')::uuid, 'probe_113_b', 'unt-' || md5('probe_113_folien') || '.pptx', 'vorbild.pptx',
     'folien', 100, now(), 'verify_113', NULL);
END $$;

-- (a) Spalten, Vorgaben, CHECKs, Funktionen, Rechte
DO $$ DECLARE f text; BEGIN
  IF (SELECT count(*) FROM information_schema.columns
       WHERE table_schema = 'marketing'
         AND ((table_name = 'marken_unterlagen' AND column_name = 'zwecke' AND data_type = 'ARRAY'
               AND udt_name = '_text' AND is_nullable = 'NO' AND column_default LIKE '''{}''::text[]%')
           OR (table_name = 'marken_unterlagen' AND column_name = 'zwecke_von' AND data_type = 'text'
               AND is_nullable = 'NO' AND column_default LIKE '''''::text%')
           OR (table_name = 'marken_unterlagen' AND column_name = 'frage' AND data_type = 'text'
               AND is_nullable = 'YES' AND column_default IS NULL)
           OR (table_name = 'marken_spiegel' AND column_name = 'stil' AND data_type = 'jsonb'
               AND is_nullable = 'YES' AND column_default IS NULL)
           OR (table_name = 'marken_spiegel' AND column_name = 'stil_aktiv' AND data_type = 'boolean'
               AND is_nullable = 'NO' AND column_default = 'true'))) <> 5 THEN
    RAISE EXCEPTION 'verify_113: Spalten fehlen oder falsch'; END IF;
  IF (SELECT count(*) FROM pg_constraint
       WHERE contype = 'c'
         AND ((conrelid = 'marketing.marken_unterlagen'::regclass AND conname IN
                 ('marken_unterlagen_zwecke_check', 'marken_unterlagen_zwecke_von_check',
                  'marken_unterlagen_frage_check'))
           OR (conrelid = 'marketing.marken_spiegel'::regclass AND conname = 'marken_spiegel_stil_check'))) <> 4 THEN
    RAISE EXCEPTION 'verify_113: CHECKs fehlen'; END IF;
  -- die CHECKs greifen (23514), auch an Zeilen, die keine Funktion schreibt
  FOREACH f IN ARRAY ARRAY[
    'UPDATE marketing.marken_unterlagen SET zwecke = ''{logo}'' WHERE mandant = ''probe_113_a''',
    'UPDATE marketing.marken_unterlagen SET zwecke = ARRAY[NULL]::text[] WHERE mandant = ''probe_113_a''',
    'UPDATE marketing.marken_unterlagen SET zwecke_von = ''jemand'' WHERE mandant = ''probe_113_a''',
    'UPDATE marketing.marken_unterlagen SET frage = '''' WHERE mandant = ''probe_113_a''',
    'UPDATE marketing.marken_unterlagen SET frage = repeat(''x'', 201) WHERE mandant = ''probe_113_a''',
    'INSERT INTO marketing.marken_spiegel (mandant, stil) VALUES (''probe_113_a'', ''[]''::jsonb)'
  ] LOOP
    f := pg_temp.v113_fehler(f);
    IF f IS NULL OR f NOT LIKE '23514 %' THEN
      RAISE EXCEPTION 'verify_113: CHECK greift nicht: %', f; END IF;
  END LOOP;
  -- Vorgaben an den Probe-Zeilen
  IF pg_temp.v113_zeile(md5('probe_113_a/folien')::uuid) IS DISTINCT FROM '{}||<null>' THEN
    RAISE EXCEPTION 'verify_113: Vorgaben der Unterlage falsch'; END IF;
  -- Funktionen, Rueckgaben, kein SECURITY DEFINER, kein SET, fuer PUBLIC zu
  IF to_regprocedure('marketing.pult_unterlage_zwecke(text, uuid, text[], text)') IS NULL
     OR to_regprocedure('marketing.pult_stil_aktiv(text, boolean)') IS NULL
     OR to_regprocedure('marketing.pult_marke_stil_melden(text, jsonb, jsonb)') IS NULL THEN
    RAISE EXCEPTION 'verify_113: Funktionen fehlen'; END IF;
  IF (SELECT string_agg(p.proname || ':' || format_type(p.prorettype, NULL), ',' ORDER BY p.proname)
        FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
       WHERE n.nspname = 'marketing'
         AND p.proname IN ('pult_unterlage_zwecke', 'pult_stil_aktiv', 'pult_marke_stil_melden'))
     IS DISTINCT FROM 'pult_marke_stil_melden:integer,pult_stil_aktiv:boolean,pult_unterlage_zwecke:boolean' THEN
    RAISE EXCEPTION 'verify_113: Rueckgabetypen falsch (oder doppelte Funktionen)'; END IF;
  IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
              WHERE n.nspname = 'marketing'
                AND p.proname IN ('pult_unterlage_zwecke', 'pult_stil_aktiv', 'pult_marke_stil_melden')
                AND (p.prosecdef OR p.proconfig IS NOT NULL OR p.prolang <> (SELECT oid FROM pg_language
                                                                              WHERE lanname = 'plpgsql'))) THEN
    RAISE EXCEPTION 'verify_113: kein SECURITY DEFINER, kein SET, nur plpgsql'; END IF;
  IF has_function_privilege('public', 'marketing.pult_unterlage_zwecke(text, uuid, text[], text)', 'EXECUTE')
     OR has_function_privilege('public', 'marketing.pult_stil_aktiv(text, boolean)', 'EXECUTE')
     OR has_function_privilege('public', 'marketing.pult_marke_stil_melden(text, jsonb, jsonb)', 'EXECUTE') THEN
    RAISE EXCEPTION 'verify_113: PUBLIC darf eine der neuen Funktionen ausfuehren'; END IF;
END $$;

-- (b) Umhaken: Ordnung, unbekanntes Kaestchen, Avatar, fremde Marke
DO $$ DECLARE f text; BEGIN
  UPDATE marketing.marken_unterlagen SET zwecke = '{ton}', zwecke_von = 'assistent', frage = 'Vorbild?'
   WHERE id = md5('probe_113_a/folien')::uuid;
  f := pg_temp.v113_fehler('SELECT marketing.pult_unterlage_zwecke(''probe_113_a'', md5(''probe_113_a/folien'')::uuid, '
                           || 'ARRAY[''ton'', ''logo''], ''verify_113'')');
  IF f IS DISTINCT FROM 'P0001 Unbekanntes Kästchen.' THEN
    RAISE EXCEPTION 'verify_113: (b) unbekanntes Kaestchen: %', f; END IF;
  f := pg_temp.v113_fehler('SELECT marketing.pult_unterlage_zwecke(''probe_113_a'', md5(''probe_113_a/folien'')::uuid, '
                           || 'ARRAY[''avatar''], ''verify_113'')');
  IF f IS DISTINCT FROM 'P0001 Avatar geht nur bei Bildern.' THEN
    RAISE EXCEPTION 'verify_113: (b) Avatar bei Folien: %', f; END IF;
  IF pg_temp.v113_zeile(md5('probe_113_a/folien')::uuid) IS DISTINCT FROM '{ton}|assistent|Vorbild?' THEN
    RAISE EXCEPTION 'verify_113: (b) Ablehnung hat geaendert'; END IF;
  IF marketing.pult_unterlage_zwecke('probe_113_b', md5('probe_113_a/folien')::uuid, ARRAY['ton'], 'verify_113')
     IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'verify_113: (b) fremde Marke hat umgehakt'; END IF;
  IF marketing.pult_unterlage_zwecke('probe_113_a', md5('probe_113_a/folien')::uuid,
                                     ARRAY['stimme', 'folien', 'stimme'], 'verify_113') IS DISTINCT FROM true
     OR pg_temp.v113_zeile(md5('probe_113_a/folien')::uuid) IS DISTINCT FROM '{folien,stimme}|betreiber|<null>' THEN
    RAISE EXCEPTION 'verify_113: (b) Umhaken falsch: %', pg_temp.v113_zeile(md5('probe_113_a/folien')::uuid); END IF;
  IF marketing.pult_unterlage_zwecke('probe_113_a', md5('probe_113_a/bild')::uuid, ARRAY['avatar'], 'verify_113')
     IS DISTINCT FROM true
     OR pg_temp.v113_zeile(md5('probe_113_a/bild')::uuid) IS DISTINCT FROM '{avatar}|betreiber|<null>' THEN
    RAISE EXCEPTION 'verify_113: (b) Avatar beim Bild falsch'; END IF;
END $$;

-- (c) Melden: die Betreiber-Regel an der Probezeile, Vorschlag mit Frage, fremde Marke, Schalter bleibt
DO $$ DECLARE n int; f text; z jsonb; BEGIN
  IF marketing.pult_stil_aktiv('probe_113_a', false) IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'verify_113: (c) Schalter nicht gesetzt'; END IF;
  IF marketing.pult_stil_aktiv('probe_113_gibtsnicht', false) IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'verify_113: (c) Schalter fuer unbekannte Marke'; END IF;
  -- bild und folien sind vom Betreiber (b), text noch von niemandem
  UPDATE marketing.marken_unterlagen SET zwecke = '{}', zwecke_von = '', frage = NULL
   WHERE id = md5('probe_113_a/text')::uuid;
  z := jsonb_build_array(
    jsonb_build_object('dateiname', 'unt-' || md5('probe_113_folien') || '.pptx', 'zwecke', '["ton"]'::jsonb,
                       'frage', 'Folien-Vorbild?'),
    jsonb_build_object('dateiname', 'unt-' || md5('probe_113_bild') || '.png', 'zwecke', '["bilder"]'::jsonb),
    jsonb_build_object('dateiname', 'unt-' || md5('probe_113_text') || '.md',
                       'zwecke', '["inhalt", "avatar", "quatsch", "hooks", "inhalt"]'::jsonb,
                       'frage', '  Sind das eure Fakten?  '));
  n := marketing.pult_marke_stil_melden('probe_113_a', '{"aus": ["probe"]}'::jsonb, z);
  IF n IS DISTINCT FROM 1 THEN RAISE EXCEPTION 'verify_113: (c) Zahl % statt 1', n; END IF;
  IF pg_temp.v113_zeile(md5('probe_113_a/folien')::uuid) IS DISTINCT FROM '{folien,stimme}|betreiber|<null>'
     OR pg_temp.v113_zeile(md5('probe_113_a/bild')::uuid) IS DISTINCT FROM '{avatar}|betreiber|<null>' THEN
    RAISE EXCEPTION 'verify_113: (c) Kaestchen des Betreibers ueberschrieben'; END IF;
  IF pg_temp.v113_zeile(md5('probe_113_a/text')::uuid)
     IS DISTINCT FROM '{hooks,inhalt}|assistent|Sind das eure Fakten?' THEN
    RAISE EXCEPTION 'verify_113: (c) Vorschlag falsch: %', pg_temp.v113_zeile(md5('probe_113_a/text')::uuid); END IF;
  IF pg_temp.v113_zeile(md5('probe_113_b/folien')::uuid) IS DISTINCT FROM '{}||<null>' THEN
    RAISE EXCEPTION 'verify_113: (c) Unterlage der fremden Marke geaendert'; END IF;
  IF NOT EXISTS (SELECT 1 FROM marketing.marken_spiegel WHERE mandant = 'probe_113_a'
                  AND stil = '{"aus": ["probe"]}'::jsonb AND NOT stil_aktiv) THEN
    RAISE EXCEPTION 'verify_113: (c) stil nicht gesetzt oder Schalter geaendert'; END IF;
  IF EXISTS (SELECT 1 FROM marketing.marken_spiegel WHERE mandant IN ('probe_113_b', 'probe_113_gibtsnicht')) THEN
    RAISE EXCEPTION 'verify_113: (c) Spiegel einer anderen Marke angelegt'; END IF;
  f := pg_temp.v113_fehler('SELECT marketing.pult_marke_stil_melden(''probe_113_gibtsnicht'', ''{}''::jsonb, '
                           || '''[]''::jsonb)');
  IF f IS DISTINCT FROM 'P0001 Diese Marke gibt es nicht.' THEN
    RAISE EXCEPTION 'verify_113: (c) unbekannte Marke: %', f; END IF;
  f := pg_temp.v113_fehler('SELECT marketing.pult_marke_stil_melden(''probe_113_a'', ''[]''::jsonb, ''[]''::jsonb)');
  IF f IS DISTINCT FROM 'P0001 Das Stilprofil muss ein Objekt sein.' THEN
    RAISE EXCEPTION 'verify_113: (c) stil ohne Objekt: %', f; END IF;
  RAISE NOTICE 'verify_113 ok';
END $$;

ROLLBACK;
