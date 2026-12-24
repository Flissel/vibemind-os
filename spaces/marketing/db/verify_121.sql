-- verify_121: Spalten und Pruefregeln an video_figuren, die zwei neuen Funktionen und die drei ersetzten (117) aus 121,
-- dazu ihre Wirkung an einer Person: anlegen, lesen, Freigabe scheitert, loeschen. Klammert sich selbst in BEGIN ...
-- ROLLBACK. Ueber scripts/migration_probe (121 + verify_121) laeuft alles in einer Transaktion mit ROLLBACK.
BEGIN;

-- 121.1: die fuenf Spalten mit Typ, Leer erlaubt und Vorgabe
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT * FROM (VALUES
      ('person', 'text', 'NO', '''''::text'),
      ('einwilligung_art', 'text', 'NO', '''''::text'),
      ('einwilligung_von', 'text', 'NO', '''''::text'),
      ('einwilligung_am', 'timestamptz', 'YES', NULL),
      ('ausschnitt', 'text', 'NO', '''mitte''::text')) v(spalte, typ, leer, vorgabe) LOOP
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'marketing' AND table_name = 'video_figuren' AND column_name = c.spalte
                      AND udt_name = c.typ AND is_nullable = c.leer
                      AND column_default IS NOT DISTINCT FROM c.vorgabe) THEN
      RAISE EXCEPTION 'verify_121: (1) video_figuren.% fehlt oder falsch', c.spalte; END IF;
  END LOOP;
END $$;

-- 121.2: die vier Pruefregeln, je genau einmal und woertlich
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT * FROM (VALUES
      ('video_figuren_art_chk', 'CHECK ((art = ANY (ARRAY[''mundbilder''::text, ''person''::text])))'),
      ('video_figuren_bilder_chk', 'CHECK ((((art = ''mundbilder''::text) AND (bilder = ANY (ARRAY[1, 3]))) OR '
                                   '((art = ''person''::text) AND (bilder = 0))))'),
      ('video_figuren_person_chk', 'CHECK (((art <> ''person''::text) OR ((quelle = ''ablage''::text) AND '
                                   '(besitzer IS NOT NULL) AND (NOT freigegeben) AND '
                                   '(fassung ~ ''^[0-9a-f]{64}$''::text) AND ((char_length(btrim(person)) >= 1) AND '
                                   '(char_length(btrim(person)) <= 80)) AND (einwilligung_art = ANY '
                                   '(ARRAY[''eigene''::text, ''schriftlich''::text])) AND '
                                   '(btrim(einwilligung_von) <> ''''::text) AND (einwilligung_am IS NOT NULL))))'),
      ('video_figuren_ausschnitt_chk', 'CHECK ((ausschnitt = ANY (ARRAY[''anfang''::text, ''mitte''::text, '
                                       '''ende''::text])))')) v(name, def) LOOP
    IF (SELECT array_agg(pg_get_constraintdef(oid)) FROM pg_constraint
         WHERE conrelid = 'marketing.video_figuren'::regclass AND contype = 'c' AND conname = c.name)
       IS DISTINCT FROM ARRAY[c.def] THEN
      RAISE EXCEPTION 'verify_121: (2) Regel % fehlt oder falsch', c.name; END IF;
  END LOOP;
END $$;

-- 121.3: die neuen und die ersetzten Funktionen mit Signatur und Rueckgabe, ohne SECURITY DEFINER; zu fuer public,
-- anon, authenticated und sales_app (soweit es die Rolle gibt, wie verify_117)
DO $$
DECLARE f record; r text;
BEGIN
  FOR f IN SELECT * FROM (VALUES
      ('marketing.video_figur_person_anlegen(text, text, text, text, text, text, text, text)', 'text'),
      ('marketing.video_figuren_personen()', 'jsonb'),
      ('marketing.video_setup_lesen(text)', 'jsonb'),
      ('marketing.video_figuren_fuer(text)', 'jsonb'),
      ('marketing.video_figur_freigabe_setzen(text, text, boolean, text)', 'integer')) v(sig, rueck) LOOP
    IF (SELECT prorettype::regtype::text FROM pg_proc WHERE oid = to_regprocedure(f.sig) AND NOT prosecdef)
       IS DISTINCT FROM f.rueck THEN
      RAISE EXCEPTION 'verify_121: (3) % fehlt oder falsch', f.sig; END IF;
    FOREACH r IN ARRAY ARRAY['public', 'anon', 'authenticated', 'sales_app'] LOOP
      IF (r = 'public' OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r))
         AND has_function_privilege(r, f.sig, 'EXECUTE') THEN
        RAISE EXCEPTION 'verify_121: (3) % darf % ausfuehren', r, f.sig; END IF;
    END LOOP;
  END LOOP;
END $$;

-- Probe-Marken
INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung_stand)
VALUES ('p121a', 'Probe 121 A', true, '{}', '{}', '{}'), ('p121b', 'Probe 121 B', true, '{}', '{}', '{}');

-- 121.4: Wirkung an einer Person
DO $$
DECLARE r jsonb; k text; n int;
BEGIN
  -- anlegen: Art person, hochgeladen, ohne Bilder, nie freigegeben, Schild KI-generiert, Einwilligung samt wer und wann
  k := marketing.video_figur_person_anlegen('p121_person', 'Probe', 'p121a', repeat('d', 64), 'Probe Person',
                                            'eigene', 'anfang', 'verify_121');
  IF k IS DISTINCT FROM 'p121_person'
     OR NOT EXISTS (SELECT 1 FROM marketing.video_figuren
                     WHERE kennung = 'p121_person' AND besitzer = 'p121a' AND art = 'person' AND quelle = 'ablage'
                       AND bilder = 0 AND NOT freigegeben AND schild = 'KI-generiert' AND person = 'Probe Person'
                       AND einwilligung_art = 'eigene' AND einwilligung_von = 'verify_121'
                       AND einwilligung_am IS NOT NULL AND ausschnitt = 'anfang') THEN
    RAISE EXCEPTION 'verify_121: (4) anlegen falsch'; END IF;
  -- ohne Einwilligung keine Person
  BEGIN
    PERFORM marketing.video_figur_person_anlegen('p121_ohne', 'Probe', 'p121a', repeat('d', 64), 'Probe Person',
                                                 '', 'mitte', 'verify_121');
    RAISE EXCEPTION 'verify_121: (4) ohne Einwilligung angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Figuren: Ohne Einwilligung der Person keine Figur.' THEN RAISE; END IF;
  END;
  IF EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = 'p121_ohne') THEN
    RAISE EXCEPTION 'verify_121: (4) Zeile ohne Einwilligung'; END IF;
  -- Liste fuer den Arbeiter: nur Kennung und Fassung
  r := marketing.video_figuren_personen();
  IF NOT r @> jsonb_build_array(jsonb_build_object('kennung', 'p121_person', 'fassung', repeat('d', 64)))
     OR EXISTS (SELECT 1 FROM jsonb_array_elements(r) e WHERE e - 'kennung' - 'fassung' <> '{}'::jsonb) THEN
    RAISE EXCEPTION 'verify_121: (4) Personen-Liste %', r; END IF;
  -- lesen: die eigene Marke waehlt sie, die Figur traegt art und ausschnitt
  r := marketing.video_setup_speichern('p121a', NULL, 'p121_person', false, NULL, 'verify_121');
  IF r->'figur'->>'kennung' IS DISTINCT FROM 'p121_person' OR r->'figur'->>'art' IS DISTINCT FROM 'person'
     OR r->'figur'->>'ausschnitt' IS DISTINCT FROM 'anfang' OR r->'hinweise' <> '[]'::jsonb THEN
    RAISE EXCEPTION 'verify_121: (4) Setup %', r; END IF;
  r := marketing.video_figuren_fuer('p121a');
  IF NOT r->'eigene' @> '[{"kennung": "p121_person", "art": "person", "person": "Probe Person",
                           "einwilligung_art": "eigene"}]'::jsonb
     OR NOT (SELECT e ? 'einwilligung_am' FROM jsonb_array_elements(r->'eigene') e
              WHERE e->>'kennung' = 'p121_person') THEN
    RAISE EXCEPTION 'verify_121: (4) eigene Figuren %', r; END IF;
  -- die andere Marke sieht sie nicht; per direktem Schreiben gewaehlt liest sie sich als null mit Hinweis
  r := marketing.video_figuren_fuer('p121b');
  IF strpos(r::text, 'p121_person') > 0 OR strpos(r::text, 'Probe Person') > 0 THEN
    RAISE EXCEPTION 'verify_121: (4) Person bei der anderen Marke %', r; END IF;
  PERFORM marketing.video_setup_speichern('p121b', NULL, NULL, false, NULL, 'verify_121');
  UPDATE marketing.video_setup SET figur = 'p121_person' WHERE mandant = 'p121b';
  r := marketing.video_setup_lesen('p121b');
  IF r->'figur' <> 'null'::jsonb OR r->'hinweise' <> '["figur_nicht_mehr_erlaubt"]'::jsonb
     OR strpos(r::text, 'Probe Person') > 0 THEN
    RAISE EXCEPTION 'verify_121: (4) fremde Person im Setup %', r; END IF;
  -- Freigabe scheitert: ueber die Funktion mit festem Satz, direkt an der Pruefregel
  BEGIN
    PERFORM marketing.video_figur_freigabe_setzen('p121_person', 'p121a', true, 'verify_121');
    RAISE EXCEPTION 'verify_121: (4) Person freigegeben';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Figuren: Eine Person kann nicht für andere Marken freigegeben werden.' THEN
      RAISE; END IF;
  END;
  BEGIN
    UPDATE marketing.video_figuren SET freigegeben = true WHERE kennung = 'p121_person';
    RAISE EXCEPTION 'verify_121: (4) Person direkt freigegeben';
  EXCEPTION WHEN check_violation THEN
    NULL;
  END;
  -- loeschen: die Zeile ist weg, die andere Marke hatte sie gewaehlt
  n := marketing.video_figur_loeschen('p121_person', 'p121a', 'verify_121');
  IF n <> 1 OR EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = 'p121_person')
     OR marketing.video_figuren_personen() @> '[{"kennung": "p121_person"}]'::jsonb THEN
    RAISE EXCEPTION 'verify_121: (4) loeschen'; END IF;
END $$;

DO $$ BEGIN
  RAISE NOTICE 'verify_121 ok';
END $$;

ROLLBACK;
