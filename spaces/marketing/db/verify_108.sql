-- verify_108: Unterlagen der Marke und Marke loeschen (108). LAEUFT NUR in einer zurueckgerollten Probe (108 +
-- verify in einer Transaktion mit ROLLBACK, wie scripts/migration_probe) - nie committed gegen die echte Datenbank.
-- Kein BEGIN, kein COMMIT, kein VACUUM: laeuft innerhalb der umschliessenden Transaktion.
-- Probe-Marken probe_108_* (aktiv, in Einrichtung, inaktiv), jede Zeile mit allen NOT-NULL-Spalten; wer direkt
-- einfuegt (mandanten, marken_unterlagen in (a), chat_bitten in (i)), nennt jede Pflichtspalte selbst, denn die
-- echte Datenbank weicht von einer frisch gebauten ab. Jeder Block raeumt seine Probe-Zeilen selbst wieder weg
-- (Unterlagen, Marken-Auftraege, Bitten, Marken); der letzte Block prueft, dass nichts stehen blieb. Laeuft als die
-- Rolle der Sitzung (Besitzer des Schemas, mit dem Recht fuer session_replication_role in (i) wie verify_107) und
-- nimmt nichts ueber andere Rollen an. now() steht in der Transaktion still: gegeben_am "unveraendert" wird deshalb
-- an Zeilen geprueft, die vorher NULL waren.
-- Die Sperren (Grenze 50 und gleicher Dateiname bei gleichzeitigen Aufrufen) brauchen zwei Sitzungen und sind
-- hier nicht pruefbar; sie stehen im Bericht zum Entwurf (108-entwurf-bericht.md, Nachweis c).

-- Hilfe: fuehrt eine Anweisung aus und gibt 'SQLSTATE Meldung' zurueck (NULL = kein Fehler). Am Ende geloescht.
CREATE FUNCTION pg_temp.v108_fehler(p_sql text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE p_sql;
  RETURN NULL;
EXCEPTION WHEN others THEN
  RETURN SQLSTATE || ' ' || SQLERRM;
END $$;

-- Probe-Marken anlegen (alle NOT-NULL-Spalten von mandanten gefuellt)
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE id LIKE 'probe\_108\_%') THEN
    RAISE EXCEPTION 'verify_108: Probe-Marken probe_108_* stehen schon da'; END IF;
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, einrichtung_stand,
                                   eingerichtet_von) VALUES
    ('probe_108_a', 'Probe 108 A', true,  '{}', '{}', NULL,     '{}', NULL),
    ('probe_108_b', 'Probe 108 B', true,  '{}', '{}', NULL,     '{}', NULL),
    ('probe_108_e', 'Probe 108 E', false, '{}', '{}', 'laeuft', '{}', 'verify_108'),
    ('probe_108_x', 'Probe 108 X', false, '{}', '{}', 'abgebrochen', '{}', 'verify_108'),
    ('probe_108_i', 'Probe 108 I', false, '{}', '{}', NULL,     '{}', NULL);
END $$;

-- (a) Tabelle, CHECKs, Index, Rechte
DO $$ DECLARE f text; BEGIN
  IF to_regclass('marketing.marken_unterlagen') IS NULL THEN RAISE EXCEPTION 'verify_108: Tabelle fehlt'; END IF;
  IF (SELECT count(*) FROM information_schema.columns
       WHERE table_schema = 'marketing' AND table_name = 'marken_unterlagen'
         AND ((column_name = 'id' AND data_type = 'uuid' AND is_nullable = 'NO')
           OR (column_name = 'mandant' AND data_type = 'text' AND is_nullable = 'NO')
           OR (column_name = 'dateiname' AND data_type = 'text' AND is_nullable = 'NO')
           OR (column_name = 'anzeigename' AND data_type = 'text' AND is_nullable = 'NO')
           OR (column_name = 'art' AND data_type = 'text' AND is_nullable = 'NO')
           OR (column_name = 'groesse' AND data_type = 'integer' AND is_nullable = 'NO')
           OR (column_name = 'angelegt_am' AND data_type = 'timestamp with time zone' AND is_nullable = 'NO')
           OR (column_name = 'angelegt_von' AND data_type = 'text' AND is_nullable = 'NO')
           OR (column_name = 'gegeben_am' AND data_type = 'timestamp with time zone' AND is_nullable = 'YES')))
     <> 9 THEN
    RAISE EXCEPTION 'verify_108: Spalten fehlen oder falsch'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_indexes WHERE schemaname = 'marketing' AND tablename = 'marken_unterlagen'
                  AND indexdef LIKE '%(mandant, angelegt_am DESC)%') THEN
    RAISE EXCEPTION 'verify_108: Index (mandant, angelegt_am DESC) fehlt'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'marketing.marken_unterlagen'::regclass
                  AND contype = 'u' AND pg_get_constraintdef(oid) = 'UNIQUE (mandant, dateiname)') THEN
    RAISE EXCEPTION 'verify_108: UNIQUE (mandant, dateiname) fehlt'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'marketing.marken_unterlagen'::regclass
                  AND contype = 'f' AND confrelid = 'marketing.mandanten'::regclass) THEN
    RAISE EXCEPTION 'verify_108: Fremdschluessel auf mandanten fehlt'; END IF;
  IF to_regprocedure('marketing.pult_unterlage_anlegen(text, text, text, text, integer, text)') IS NULL
     OR to_regprocedure('marketing.pult_unterlage_entfernen(text, uuid, text)') IS NULL
     OR to_regprocedure('marketing.pult_unterlagen_geben(text, uuid[], text)') IS NULL THEN
    RAISE EXCEPTION 'verify_108: Funktionen fehlen'; END IF;
  IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
              WHERE n.nspname = 'marketing' AND p.proname IN
                    ('pult_unterlage_anlegen', 'pult_unterlage_entfernen', 'pult_unterlagen_geben')
                AND (p.prosecdef OR p.proconfig IS NOT NULL)) THEN
    RAISE EXCEPTION 'verify_108: kein SECURITY DEFINER, kein SET (wie 086/094/104)'; END IF;
  -- die drei neuen Funktionen sind fuer PUBLIC zu (REVOKE in 108); andere Rollen prueft verify nicht
  IF has_function_privilege('public', 'marketing.pult_unterlage_anlegen(text, text, text, text, integer, text)',
                            'EXECUTE')
     OR has_function_privilege('public', 'marketing.pult_unterlage_entfernen(text, uuid, text)', 'EXECUTE')
     OR has_function_privilege('public', 'marketing.pult_unterlagen_geben(text, uuid[], text)', 'EXECUTE') THEN
    RAISE EXCEPTION 'verify_108: PUBLIC darf eine der neuen Funktionen ausfuehren'; END IF;
  -- Loesch-Funktion: gleiche Signatur und Rueckgabe wie 107, kein SECURITY DEFINER, kein SET
  IF to_regprocedure('marketing.pult_mandant_loeschen(text, text, text)') IS NULL
     OR (SELECT format_type(prorettype, NULL) FROM pg_proc
          WHERE oid = to_regprocedure('marketing.pult_mandant_loeschen(text, text, text)')) IS DISTINCT FROM 'jsonb'
     OR (SELECT prosecdef OR proconfig IS NOT NULL FROM pg_proc
          WHERE oid = to_regprocedure('marketing.pult_mandant_loeschen(text, text, text)')) IS NOT FALSE THEN
    RAISE EXCEPTION 'verify_108: pult_mandant_loeschen fehlt oder hat Signatur/Rechte geaendert'; END IF;
  -- Rueckgabetypen
  IF (SELECT string_agg(p.proname || ':' || format_type(p.prorettype, NULL), ',' ORDER BY p.proname)
        FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
       WHERE n.nspname = 'marketing'
         AND p.proname IN ('pult_unterlage_anlegen', 'pult_unterlage_entfernen', 'pult_unterlagen_geben'))
     IS DISTINCT FROM 'pult_unterlage_anlegen:jsonb,pult_unterlage_entfernen:boolean,pult_unterlagen_geben:uuid' THEN
    RAISE EXCEPTION 'verify_108: Rueckgabetypen falsch'; END IF;
  -- Die Tabellen-CHECKs selbst greifen (direkt eingefuegt, alle NOT-NULL-Spalten gefuellt)
  FOREACH f IN ARRAY ARRAY[
    format('(%L, %L, %L, %L, %s, %L)', 'probe_108_a', 'leitfaden.pdf', 'leitfaden.pdf', 'pdf', 1, 'v'),
    format('(%L, %L, %L, %L, %s, %L)', 'probe_108_a', 'unt-' || md5('c1') || '.pdf', 'leitfaden.pdf', 'exe', 1, 'v'),
    format('(%L, %L, %L, %L, %s, %L)', 'probe_108_a', 'unt-' || md5('c2') || '.pdf', '', 'pdf', 1, 'v'),
    format('(%L, %L, %L, %L, %s, %L)', 'probe_108_a', 'unt-' || md5('c3') || '.pdf', E'a\tb', 'pdf', 1, 'v'),
    format('(%L, %L, %L, %L, %s, %L)', 'probe_108_a', 'unt-' || md5('c4') || '.pdf', 'leitfaden.pdf', 'pdf', 0, 'v'),
    format('(%L, %L, %L, %L, %s, %L)', 'probe_108_a', 'unt-' || md5('c5') || '.pdf', 'leitfaden.pdf', 'pdf', 1, '')
  ] LOOP
    f := pg_temp.v108_fehler('INSERT INTO marketing.marken_unterlagen (id, mandant, dateiname, anzeigename, art, '
           || 'groesse, angelegt_von, angelegt_am, gegeben_am) SELECT gen_random_uuid(), v.* , now(), NULL FROM (VALUES '
           || f || ') v');
    IF f IS NULL OR f NOT LIKE '23514 %' THEN
      RAISE EXCEPTION 'verify_108: Tabellen-CHECK greift nicht: %', f; END IF;
  END LOOP;
END $$;

-- (b) anlegen: neu, gleicher Dateiname, andere Marke, unbekannte/inaktive Marke, Marke in Einrichtung
DO $$ DECLARE r jsonb; r2 jsonb; d text := 'unt-' || md5('probe_108_b1') || '.pdf'; u marketing.marken_unterlagen;
              f text;
BEGIN
  r := marketing.pult_unterlage_anlegen('probe_108_a', d, 'leitfaden.pdf', 'pdf', 12345, '  verify_108  ');
  SELECT * INTO u FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_a' AND dateiname = d;
  IF NOT FOUND THEN RAISE EXCEPTION 'verify_108: (b) Zeile nicht angelegt'; END IF;
  IF r IS DISTINCT FROM jsonb_build_object('id', u.id::text, 'anzeigename', 'leitfaden.pdf', 'art', 'pdf', 'neu', true)
     OR jsonb_typeof(r->'id') <> 'string' OR jsonb_typeof(r->'neu') <> 'boolean' THEN
    RAISE EXCEPTION 'verify_108: (b) Rueckgabe neu falsch: %', r; END IF;
  IF u.groesse <> 12345 OR u.angelegt_von <> 'verify_108' OR u.gegeben_am IS NOT NULL OR u.angelegt_am <> now() THEN
    RAISE EXCEPTION 'verify_108: (b) gespeicherte Zeile falsch: %', row_to_json(u); END IF;
  -- gleicher (Marke, Dateiname) noch einmal, andere Werte: gleiche id, neu false, nichts geaendert
  r2 := marketing.pult_unterlage_anlegen('probe_108_a', d, 'anders.txt', 'text', 7, 'jemand');
  IF r2 IS DISTINCT FROM jsonb_build_object('id', u.id::text, 'anzeigename', 'leitfaden.pdf', 'art', 'pdf', 'neu', false) THEN
    RAISE EXCEPTION 'verify_108: (b) zweites Anlegen gab %', r2; END IF;
  IF NOT EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE id = u.id AND anzeigename = 'leitfaden.pdf'
                  AND art = 'pdf' AND groesse = 12345 AND angelegt_von = 'verify_108')
     OR (SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_a') <> 1 THEN
    RAISE EXCEPTION 'verify_108: (b) zweites Anlegen hat etwas geaendert'; END IF;
  -- gleicher Dateiname bei einer zweiten Marke: eigene Zeile
  r2 := marketing.pult_unterlage_anlegen('probe_108_b', d, 'leitfaden.pdf', 'pdf', 12345, 'verify_108');
  IF (r2->>'neu')::boolean IS DISTINCT FROM true OR (r2->>'id')::uuid = u.id
     OR (SELECT count(*) FROM marketing.marken_unterlagen WHERE dateiname = d) <> 2 THEN
    RAISE EXCEPTION 'verify_108: (b) zweite Marke gab % (keine eigene Zeile)', r2; END IF;
  -- unbekannte, inaktive und abgebrochene Marke: abgelehnt mit dem Satz des Vertrags
  FOREACH f IN ARRAY ARRAY['probe_108_gibtsnicht', 'probe_108_i', 'probe_108_x', NULL] LOOP
    DECLARE m text := f; BEGIN
      f := pg_temp.v108_fehler(format('SELECT marketing.pult_unterlage_anlegen(%L, %L, %L, %L, %s, %L)',
             m, d, 'leitfaden.pdf', 'pdf', 1, 'verify_108'));
      IF f IS DISTINCT FROM 'P0001 Diese Marke gibt es nicht.' THEN
        RAISE EXCEPTION 'verify_108: (b) Marke % muss abgelehnt werden, war: %', m, f; END IF;
    END;
  END LOOP;
  IF EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE mandant IN ('probe_108_i', 'probe_108_x')) THEN
    RAISE EXCEPTION 'verify_108: (b) abgelehnte Marke hat eine Zeile bekommen'; END IF;
  -- Marke in Einrichtung (einrichtung = laeuft, nicht aktiv): angenommen
  r2 := marketing.pult_unterlage_anlegen('probe_108_e', d, 'leitfaden.pdf', 'pdf', 1, 'verify_108');
  IF (r2->>'neu')::boolean IS DISTINCT FROM true
     OR NOT EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE id = (r2->>'id')::uuid AND mandant = 'probe_108_e') THEN
    RAISE EXCEPTION 'verify_108: (b) Marke in Einrichtung muss angenommen werden: %', r2; END IF;
  DELETE FROM marketing.marken_unterlagen WHERE mandant LIKE 'probe\_108\_%';
END $$;

-- (c) Werte, die einen CHECK verletzen wuerden: deutscher Satz, P0001, nie ein Constraint-Name, keine Zeile;
-- die Grenzen selbst gehen
DO $$ DECLARE h text := md5('probe_108_c'); f text; fall text[]; n int := 0; BEGIN
  FOREACH fall SLICE 1 IN ARRAY ARRAY[
    -- dateiname, anzeigename, art, groesse, von
    ARRAY['leitfaden.pdf',                    'leitfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || upper(h) || '.pdf',       'leitfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.exe',              'leitfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.PDF',              'leitfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || left(h, 31) || '.pdf',    'leitfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || '0.pdf',             'leitfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.pdf.pdf',          'leitfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['../unt-' || h || '.pdf',           'leitfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || E'.pdf\n',           'leitfaden.pdf', 'pdf', '1', 'v'],
    ARRAY[NULL,                               'leitfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', 'exe', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', 'PDF', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', NULL,  '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              '',              'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              repeat('a', 201),'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              E'leit\tfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              E'leit\nfaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              E'leit\x01faden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              E'leit\x1ffaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              E'leit\x7ffaden.pdf', 'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              NULL,            'pdf', '1', 'v'],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', 'pdf', '0', 'v'],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', 'pdf', '-1', 'v'],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', 'pdf', '10485761', 'v'],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', 'pdf', NULL, 'v'],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', 'pdf', '1', ''],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', 'pdf', '1', '   '],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', 'pdf', '1', NULL],
    ARRAY['unt-' || h || '.pdf',              'leitfaden.pdf', 'pdf', '1', repeat('v', 201)]
  ] LOOP
    n := n + 1;
    f := pg_temp.v108_fehler(format('SELECT marketing.pult_unterlage_anlegen(%L, %L, %L, %L, %L::integer, %L)',
           'probe_108_a', fall[1], fall[2], fall[3], fall[4], fall[5]));
    IF f IS DISTINCT FROM 'P0001 Diese Unterlage lässt sich so nicht ablegen.' THEN
      RAISE EXCEPTION 'verify_108: (c) Fall % (%) muss mit dem deutschen Satz abgelehnt werden, war: %', n, fall, f;
    END IF;
  END LOOP;
  IF n <> 29 THEN RAISE EXCEPTION 'verify_108: (c) nur % Faelle gelaufen', n; END IF;
  IF EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_a') THEN
    RAISE EXCEPTION 'verify_108: (c) abgelehnter Wert hat eine Zeile angelegt'; END IF;
  -- Grenzen und alle Endungen/Arten gehen
  PERFORM marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('g1') || '.pdf', repeat('a', 200), 'pdf', 1, repeat('v', 200));
  PERFORM marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('g2') || '.docx', 'Ä', 'word', 10485760, 'v');
  PERFORM marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('g3') || '.pptx', 'folien.pptx', 'folien', 2, 'v');
  PERFORM marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('g4') || '.txt', 'notiz.txt', 'text', 3, 'v');
  PERFORM marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('g5') || '.md', 'notiz.md', 'text', 4, 'v');
  PERFORM marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('g6') || '.png', 'logo.png', 'bild', 5, 'v');
  PERFORM marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('g7') || '.jpg', 'foto.jpg', 'bild', 6, 'v');
  IF (SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_a') <> 7 THEN
    RAISE EXCEPTION 'verify_108: (c) Grenzwerte wurden nicht alle angenommen'; END IF;
  DELETE FROM marketing.marken_unterlagen WHERE mandant LIKE 'probe\_108\_%';
END $$;

-- (d) Grenze 50: die 51. neue abgelehnt, ein erneutes Hochladen einer vorhandenen bei 50 angenommen
DO $$ DECLARE r jsonb; erste uuid; f text; k int; BEGIN
  FOR k IN 1..50 LOOP
    r := marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('d' || k) || '.pdf', 'unterlage-' || k || '.pdf',
                                          'pdf', 100 + k, 'verify_108');
    IF (r->>'neu')::boolean IS DISTINCT FROM true THEN RAISE EXCEPTION 'verify_108: (d) Nr. % nicht neu: %', k, r; END IF;
    IF k = 1 THEN erste := (r->>'id')::uuid; END IF;
  END LOOP;
  f := pg_temp.v108_fehler(format('SELECT marketing.pult_unterlage_anlegen(%L, %L, %L, %L, %s, %L)',
         'probe_108_a', 'unt-' || md5('d51') || '.pdf', 'unterlage-51.pdf', 'pdf', 1, 'verify_108'));
  IF f IS DISTINCT FROM 'P0001 Diese Marke hat schon 50 Unterlagen. Bitte entferne zuerst eine, die du nicht mehr brauchst.' THEN
    RAISE EXCEPTION 'verify_108: (d) 51. Unterlage muss abgelehnt werden, war: %', f; END IF;
  IF (SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_a') <> 50 THEN
    RAISE EXCEPTION 'verify_108: (d) nach der Ablehnung nicht genau 50'; END IF;
  r := marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('d1') || '.pdf', 'neu-hochgeladen.pdf', 'pdf', 1, 'x');
  IF r IS DISTINCT FROM jsonb_build_object('id', erste::text, 'anzeigename', 'unterlage-1.pdf', 'art', 'pdf', 'neu', false) THEN
    RAISE EXCEPTION 'verify_108: (d) vorhandene bei 50 muss angenommen werden, gab: %', r; END IF;
  -- die Grenze gilt je Marke: eine andere Marke legt weiter an
  r := marketing.pult_unterlage_anlegen('probe_108_b', 'unt-' || md5('d51') || '.pdf', 'unterlage-51.pdf', 'pdf', 1, 'v');
  IF (r->>'neu')::boolean IS DISTINCT FROM true THEN RAISE EXCEPTION 'verify_108: (d) andere Marke: %', r; END IF;
  -- eine entfernt -> die 50. geht wieder
  IF NOT marketing.pult_unterlage_entfernen('probe_108_a', erste, 'verify_108') THEN
    RAISE EXCEPTION 'verify_108: (d) entfernen gab false'; END IF;
  r := marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('d51') || '.pdf', 'unterlage-51.pdf', 'pdf', 1, 'v');
  IF (r->>'neu')::boolean IS DISTINCT FROM true
     OR (SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_a') <> 50 THEN
    RAISE EXCEPTION 'verify_108: (d) nach dem Entfernen muss die 50. wieder gehen: %', r; END IF;
  DELETE FROM marketing.marken_unterlagen WHERE mandant LIKE 'probe\_108\_%';
END $$;

-- (e) entfernen: true, dann false; fremde Kennung false und die Zeile bleibt; NULL false
-- (Rueckgabe und Tabellenstand in getrennten Anweisungen: eine Anweisung sieht nicht, was eine in ihr gerufene
-- Funktion geloescht hat)
DO $$ DECLARE ua uuid; ub uuid; b boolean; BEGIN
  ua := (marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('e1') || '.pdf', 'leitfaden.pdf', 'pdf', 1, 'v')->>'id')::uuid;
  ub := (marketing.pult_unterlage_anlegen('probe_108_b', 'unt-' || md5('e1') || '.pdf', 'leitfaden.pdf', 'pdf', 1, 'v')->>'id')::uuid;
  b := marketing.pult_unterlage_entfernen('probe_108_a', ub, 'verify_108');
  IF b IS DISTINCT FROM false OR NOT EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE id = ub) THEN
    RAISE EXCEPTION 'verify_108: (e) fremde Kennung muss false geben und die Zeile stehen lassen'; END IF;
  b := marketing.pult_unterlage_entfernen('probe_108_a', ua, 'verify_108');
  IF b IS DISTINCT FROM true OR EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE id = ua) THEN
    RAISE EXCEPTION 'verify_108: (e) erstes Entfernen muss true geben und loeschen'; END IF;
  IF marketing.pult_unterlage_entfernen('probe_108_a', ua, 'verify_108') IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'verify_108: (e) zweites Entfernen muss false geben'; END IF;
  IF marketing.pult_unterlage_entfernen('probe_108_a', NULL, NULL) IS DISTINCT FROM false
     OR marketing.pult_unterlage_entfernen('probe_108_gibtsnicht', ub, 'v') IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'verify_108: (e) NULL/unbekannte Marke muss false geben'; END IF;
  IF NOT EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE id = ub) THEN
    RAISE EXCEPTION 'verify_108: (e) Zeile der anderen Marke ist weg'; END IF;
  DELETE FROM marketing.marken_unterlagen WHERE mandant LIKE 'probe\_108\_%';
END $$;

-- (f) geben: Reihenfolge, art-Abbildung, Namen, gegeben_am, doppelte, 0/6 Kennungen, fremde Kennung
DO $$ DECLARE u uuid[] := '{}'; d text[] := '{}'; ub uuid; aid uuid; f text; k int; a marketing.marken_auftraege;
              n_vorher int; arten text[] := ARRAY['pdf','bild','word','text','folien','bild','text'];
              endung text[] := ARRAY['pdf','png','docx','md','pptx','jpg','txt'];
BEGIN
  FOR k IN 1..7 LOOP
    d := d || ('unt-' || md5('f' || k) || '.' || endung[k]);
    u := u || (marketing.pult_unterlage_anlegen('probe_108_a', d[k], 'datei-' || k || '.' || endung[k], arten[k], k,
                                                'verify_108')->>'id')::uuid;
  END LOOP;
  ub := (marketing.pult_unterlage_anlegen('probe_108_b', d[1], 'leitfaden.pdf', 'pdf', 1, 'v')->>'id')::uuid;

  -- doppelte zaehlen einmal, Reihenfolge der ersten Nennung: 3, 1, 2
  aid := marketing.pult_unterlagen_geben('probe_108_a', ARRAY[u[3], u[1], u[2], u[3], u[1]], 'Bitte lies das');
  SELECT * INTO a FROM marketing.marken_auftraege WHERE id = aid;
  IF NOT FOUND OR a.mandant <> 'probe_108_a' OR a.art <> 'chat' OR a.status <> 'offen'
     OR a.nachricht <> 'Bitte lies das' THEN
    RAISE EXCEPTION 'verify_108: (f) Auftrag falsch: %', row_to_json(a); END IF;
  IF a.kontext IS DISTINCT FROM jsonb_build_object('anhaenge', jsonb_build_array(
       jsonb_build_object('art', 'dokument', 'name', d[3], 'titel', 'datei-3.docx'),
       jsonb_build_object('art', 'dokument', 'name', d[1], 'titel', 'datei-1.pdf'),
       jsonb_build_object('art', 'bild', 'name', d[2], 'titel', 'datei-2.png'))) THEN
    RAISE EXCEPTION 'verify_108: (f) kontext falsch: %', a.kontext; END IF;
  IF (SELECT count(*) FROM marketing.marken_unterlagen WHERE gegeben_am = now() AND id IN (u[1], u[2], u[3])) <> 3
     OR EXISTS (SELECT 1 FROM marketing.marken_unterlagen
                 WHERE gegeben_am IS NOT NULL AND id NOT IN (u[1], u[2], u[3]) AND mandant LIKE 'probe\_108\_%') THEN
    RAISE EXCEPTION 'verify_108: (f) gegeben_am nicht genau fuer die gegebenen Zeilen gesetzt'; END IF;
  UPDATE marketing.marken_auftraege SET status = 'fertig', geaendert_am = now() WHERE id = aid;

  -- 6 Nennungen, 5 verschiedene: geht; alle Arten abgebildet (bild -> bild, sonst dokument)
  aid := marketing.pult_unterlagen_geben('probe_108_a', ARRAY[u[4], u[5], u[6], u[7], u[2], u[4]], 'Alle Arten');
  IF (SELECT kontext FROM marketing.marken_auftraege WHERE id = aid) IS DISTINCT FROM
       jsonb_build_object('anhaenge', jsonb_build_array(
         jsonb_build_object('art', 'dokument', 'name', d[4], 'titel', 'datei-4.md'),
         jsonb_build_object('art', 'dokument', 'name', d[5], 'titel', 'datei-5.pptx'),
         jsonb_build_object('art', 'bild', 'name', d[6], 'titel', 'datei-6.jpg'),
         jsonb_build_object('art', 'dokument', 'name', d[7], 'titel', 'datei-7.txt'),
         jsonb_build_object('art', 'bild', 'name', d[2], 'titel', 'datei-2.png'))) THEN
    RAISE EXCEPTION 'verify_108: (f) Arten falsch abgebildet: %', (SELECT kontext FROM marketing.marken_auftraege WHERE id = aid);
  END IF;
  UPDATE marketing.marken_auftraege SET status = 'fertig', geaendert_am = now() WHERE id = aid;

  -- frische Zeile (gegeben_am NULL) fuer die Ablehnungen
  u := u || (marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('f8') || '.pdf', 'frisch.pdf', 'pdf', 8, 'v')->>'id')::uuid;
  n_vorher := (SELECT count(*) FROM marketing.marken_auftraege WHERE mandant = 'probe_108_a');

  -- 0 und 6 verschiedene Kennungen, NULL-Liste
  FOREACH f IN ARRAY ARRAY[
      'ARRAY[]::uuid[]', 'NULL::uuid[]',
      format('ARRAY[%L, %L, %L, %L, %L, %L]::uuid[]', u[1], u[2], u[3], u[4], u[5], u[8])] LOOP
    DECLARE liste text := f; BEGIN
      f := pg_temp.v108_fehler(format('SELECT marketing.pult_unterlagen_geben(%L, %s, %L)', 'probe_108_a', liste, 'x'));
      IF f IS DISTINCT FROM 'P0001 Wähle eine bis 5 Unterlagen aus.' THEN
        RAISE EXCEPTION 'verify_108: (f) Liste % muss abgelehnt werden, war: %', liste, f; END IF;
    END;
  END LOOP;
  -- fremde, unbekannte und NULL-Kennung; unbekannte Marke
  FOREACH f IN ARRAY ARRAY[
      format('%L, ARRAY[%L, %L]::uuid[]', 'probe_108_a', u[8], ub),
      format('%L, ARRAY[%L, %L]::uuid[]', 'probe_108_a', u[8], gen_random_uuid()),
      format('%L, ARRAY[%L, NULL]::uuid[]', 'probe_108_a', u[8]),
      format('%L, ARRAY[%L]::uuid[]', 'probe_108_gibtsnicht', u[8])] LOOP
    DECLARE fall text := f; BEGIN
      f := pg_temp.v108_fehler(format('SELECT marketing.pult_unterlagen_geben(%s, %L)', fall, 'x'));
      IF f IS DISTINCT FROM 'P0001 Diese Unterlage gibt es bei dieser Marke nicht (mehr).' THEN
        RAISE EXCEPTION 'verify_108: (f) % muss abgelehnt werden, war: %', fall, f; END IF;
    END;
  END LOOP;
  IF (SELECT count(*) FROM marketing.marken_auftraege WHERE mandant = 'probe_108_a') <> n_vorher
     OR EXISTS (SELECT 1 FROM marketing.marken_auftraege WHERE mandant IN ('probe_108_b', 'probe_108_gibtsnicht'))
     OR (SELECT gegeben_am FROM marketing.marken_unterlagen WHERE id = u[8]) IS NOT NULL
     OR (SELECT gegeben_am FROM marketing.marken_unterlagen WHERE id = ub) IS NOT NULL THEN
    RAISE EXCEPTION 'verify_108: (f) abgelehntes Geben hat einen Auftrag angelegt oder gegeben_am gesetzt'; END IF;

  -- Marke in Einrichtung: Geben geht (pult_marke_anlegen nimmt laeuft an)
  u := u || (marketing.pult_unterlage_anlegen('probe_108_e', 'unt-' || md5('f9') || '.png', 'logo.png', 'bild', 9, 'v')->>'id')::uuid;
  aid := marketing.pult_unterlagen_geben('probe_108_e', ARRAY[u[9]], 'Unser Logo');
  IF (SELECT kontext FROM marketing.marken_auftraege WHERE id = aid AND mandant = 'probe_108_e') IS DISTINCT FROM
       jsonb_build_object('anhaenge', jsonb_build_array(jsonb_build_object('art', 'bild', 'name', 'unt-' || md5('f9') || '.png',
                                                                           'titel', 'logo.png')))
     OR (SELECT gegeben_am FROM marketing.marken_unterlagen WHERE id = u[9]) IS DISTINCT FROM now() THEN
    RAISE EXCEPTION 'verify_108: (f) Geben bei Marke in Einrichtung falsch'; END IF;

  DELETE FROM marketing.marken_unterlagen WHERE mandant LIKE 'probe\_108\_%';
  DELETE FROM marketing.marken_auftraege WHERE mandant LIKE 'probe\_108\_%';
END $$;

-- (g) Ablehnung von pult_marke_anlegen geht unveraendert durch, gegeben_am bleibt NULL, kein Auftrag mehr
DO $$ DECLARE u1 uuid; laufend uuid; f text; n_vorher int; BEGIN
  u1 := (marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('g1') || '.pdf', 'leitfaden.pdf', 'pdf', 1, 'v')->>'id')::uuid;
  -- ein Auftrag der Marke laeuft schon (wie verify_086 (i)): der Assistent arbeitet gerade
  laufend := marketing.pult_marke_anlegen('probe_108_a', 'Hallo', '{}');
  n_vorher := (SELECT count(*) FROM marketing.marken_auftraege WHERE mandant = 'probe_108_a');
  f := pg_temp.v108_fehler(format('SELECT marketing.pult_unterlagen_geben(%L, ARRAY[%L]::uuid[], %L)',
         'probe_108_a', u1, 'Bitte lies das'));
  IF f IS DISTINCT FROM 'P0001 Der Assistent arbeitet gerade' THEN
    RAISE EXCEPTION 'verify_108: (g) laufender Auftrag: Ablehnung muss unveraendert durchgehen, war: %', f; END IF;
  -- leere Nachricht: Satz aus pult_marke_anlegen
  UPDATE marketing.marken_auftraege SET status = 'fertig', geaendert_am = now() WHERE id = laufend;
  f := pg_temp.v108_fehler(format('SELECT marketing.pult_unterlagen_geben(%L, ARRAY[%L]::uuid[], %L)',
         'probe_108_a', u1, '   '));
  IF f IS DISTINCT FROM 'P0001 Ohne Nachricht kein Auftrag' THEN
    RAISE EXCEPTION 'verify_108: (g) leere Nachricht: Ablehnung muss unveraendert durchgehen, war: %', f; END IF;
  -- Marke inzwischen inaktiv: Satz aus pult_marke_anlegen
  UPDATE marketing.mandanten SET aktiv = false WHERE id = 'probe_108_a';
  f := pg_temp.v108_fehler(format('SELECT marketing.pult_unterlagen_geben(%L, ARRAY[%L]::uuid[], %L)',
         'probe_108_a', u1, 'Bitte lies das'));
  IF f IS DISTINCT FROM 'P0001 Unbekannte oder inaktive Firma' THEN
    RAISE EXCEPTION 'verify_108: (g) inaktive Marke: Ablehnung muss unveraendert durchgehen, war: %', f; END IF;
  UPDATE marketing.mandanten SET aktiv = true WHERE id = 'probe_108_a';
  IF (SELECT gegeben_am FROM marketing.marken_unterlagen WHERE id = u1) IS NOT NULL THEN
    RAISE EXCEPTION 'verify_108: (g) gegeben_am trotz Ablehnung gesetzt'; END IF;
  IF (SELECT count(*) FROM marketing.marken_auftraege WHERE mandant = 'probe_108_a') <> n_vorher THEN
    RAISE EXCEPTION 'verify_108: (g) abgelehntes Geben hat einen Auftrag angelegt'; END IF;
  DELETE FROM marketing.marken_unterlagen WHERE mandant LIKE 'probe\_108\_%';
  DELETE FROM marketing.marken_auftraege WHERE mandant LIKE 'probe\_108\_%';
END $$;

-- (h) titel je Anhang (Fix-Welle F2): der gespeicherte Anzeigename ohne Steuer- und Formatzeichen (Cc, Cf,
-- U+2028/U+2029; entfernt, nicht ersetzt), Leerraum (Zs) zu einem Leerzeichen, aussen ohne Leerzeichen, hoechstens 80
-- Zeichen (nach dem Schnitt hinten ohne Leerzeichen); bleibt nichts, fehlt der Schluessel. Reihenfolge der Auswahl und
-- art-Abbildung bleiben, je Auftrag hoechstens 5. Der Tabellen-CHECK verbietet \x01-\x1f und \x7f im Anzeigenamen;
-- erreichbar sind C1-Steuerzeichen (\x80-\x9f), alle Formatzeichen und die Trenner - die prueft der letzte Teil einzeln.
DO $$ DECLARE fall text[]; u uuid[] := '{}'; titel text[] := '{}'; arten text[] := '{}'; d text[] := '{}';
              aid uuid; k int; b int; e jsonb; alle text; n_alle int; liste uuid[];
BEGIN
  FOREACH fall SLICE 1 IN ARRAY ARRAY[
    -- anzeigename, erwarteter titel (NULL = kein Schluessel), art
    ARRAY['leitfaden.pdf', 'leitfaden.pdf', 'pdf'],
    ARRAY[repeat('a', 200), repeat('a', 80), 'pdf'],                                   -- Schnitt bei 80
    ARRAY[repeat('x', 79) || ' ' || repeat('y', 10), repeat('x', 79), 'text'],         -- Schnitt endet auf Leerzeichen
    ARRAY[repeat(E'ä', 79) || E'\U0001F600\U0001F600', repeat(E'ä', 79) || E'\U0001F600', 'bild'], -- Zeichen
    ARRAY[E'leit\u200bfa\u00adden\u202e\ufeff.pdf', 'leitfaden.pdf', 'pdf'],           -- Formatzeichen
    ARRAY[E'leit\u0085faden\u009f.pdf', 'leitfaden.pdf', 'word'],                      -- C1-Steuerzeichen
    ARRAY[E'leit\u2028fa\u2029den.pdf', 'leitfaden.pdf', 'folien'],                    -- Zeilen- und Absatztrenner
    ARRAY[E'leit\U000E0041fa\U000110BDden.pdf', 'leitfaden.pdf', 'pdf'],               -- ausserhalb der BMP
    ARRAY[E'  Marken\u00a0\u00a0leit \u2003\u3000 faden  .pdf  ', 'Marken leit faden .pdf', 'bild'], -- Leerraum
    ARRAY[E'\u200b\u200e\ufeff', NULL, 'pdf'],                                         -- nichts bleibt
    ARRAY['   ', NULL, 'bild']                                                         -- nur Leerzeichen
  ] LOOP
    k := cardinality(u) + 1;
    d := d || ('unt-' || md5('h' || k) || CASE WHEN fall[3] = 'bild' THEN '.png' ELSE '.pdf' END);
    u := u || (marketing.pult_unterlage_anlegen('probe_108_a', d[k], fall[1], fall[3], k, 'verify_108')->>'id')::uuid;
    titel := titel || fall[2];
    arten := arten || fall[3];
  END LOOP;
  -- je Auftrag hoechstens 5, in umgekehrter Reihenfolge gegeben (die Reihenfolge der Auswahl gilt)
  b := cardinality(u);
  WHILE b >= 1 LOOP
    liste := ARRAY(SELECT u[i] FROM generate_series(b, greatest(1, b - 4), -1) i);
    aid := marketing.pult_unterlagen_geben('probe_108_a', liste, 'Titel');
    SELECT kontext->'anhaenge' INTO e FROM marketing.marken_auftraege WHERE id = aid;
    IF jsonb_array_length(e) <> cardinality(liste) THEN
      RAISE EXCEPTION 'verify_108: (h) % Anhaenge statt %', jsonb_array_length(e), cardinality(liste); END IF;
    FOR i IN 0 .. cardinality(liste) - 1 LOOP
      k := b - i;
      IF e->i->>'name' IS DISTINCT FROM d[k]
         OR e->i->>'art' IS DISTINCT FROM (CASE WHEN arten[k] = 'bild' THEN 'bild' ELSE 'dokument' END)
         OR e->i->>'titel' IS DISTINCT FROM titel[k]
         OR (titel[k] IS NULL AND e->i ? 'titel')
         OR (SELECT count(*) FROM jsonb_object_keys(e->i)) <> (CASE WHEN titel[k] IS NULL THEN 2 ELSE 3 END) THEN
        RAISE EXCEPTION 'verify_108: (h) Fall % falsch: % (erwartet titel %)', k, e->i, titel[k]; END IF;
    END LOOP;
    UPDATE marketing.marken_auftraege SET status = 'fertig', geaendert_am = now() WHERE id = aid;
    b := b - 5;
  END LOOP;
  -- jedes erreichbare Steuer- und Formatzeichen einzeln: C1 (\x80-\x9f), alle Cf (Unicode 15), U+2028/U+2029
  SELECT string_agg(chr(c), '' ORDER BY c), count(*) INTO alle, n_alle FROM (
    SELECT generate_series(a, z) AS c FROM (VALUES
      (128, 159), (173, 173), (1536, 1541), (1564, 1564), (1757, 1757), (1807, 1807), (2192, 2193), (2274, 2274),
      (6158, 6158), (8203, 8207), (8232, 8238), (8288, 8292), (8294, 8303), (65279, 65279), (65529, 65531),
      (69821, 69821), (69837, 69837), (78896, 78911), (113824, 113827), (119155, 119162), (917505, 917505),
      (917536, 917631)) r(a, z)) s;
  IF n_alle <> 204 THEN RAISE EXCEPTION 'verify_108: (h) % statt 204 Zeichen', n_alle; END IF;
  liste := '{}';
  FOR k IN 0 .. 2 LOOP
    liste := liste || (marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('hz' || k) || '.txt',
                         'a' || substr(alle, 1 + 100 * k, 100) || 'b', 'text', 1, 'verify_108')->>'id')::uuid;
  END LOOP;
  aid := marketing.pult_unterlagen_geben('probe_108_a', liste, 'Titel');
  IF (SELECT jsonb_agg(x->'titel') FROM marketing.marken_auftraege, jsonb_array_elements(kontext->'anhaenge') x
       WHERE id = aid) IS DISTINCT FROM '["ab", "ab", "ab"]'::jsonb THEN
    RAISE EXCEPTION 'verify_108: (h) Steuer-/Formatzeichen nicht alle entfernt: %',
      (SELECT kontext FROM marketing.marken_auftraege WHERE id = aid); END IF;
  -- 5 Anhaenge mit langen Titeln (4 Byte je Zeichen) bleiben unter der Grenze des Chats (4 KB)
  liste := '{}';
  FOR k IN 1 .. 5 LOOP
    liste := liste || (marketing.pult_unterlage_anlegen('probe_108_a', 'unt-' || md5('hg' || k) || '.pptx',
                         repeat(E'\U0001F600', 200), 'folien', 1, 'verify_108')->>'id')::uuid;
  END LOOP;
  UPDATE marketing.marken_auftraege SET status = 'fertig', geaendert_am = now() WHERE id = aid;
  aid := marketing.pult_unterlagen_geben('probe_108_a', liste, 'Titel');
  IF (SELECT octet_length(kontext::text) FROM marketing.marken_auftraege WHERE id = aid) > 4096 THEN
    RAISE EXCEPTION 'verify_108: (h) 5 lange Titel ueber 4 KB'; END IF;
  DELETE FROM marketing.marken_unterlagen WHERE mandant LIKE 'probe\_108\_%';
  DELETE FROM marketing.marken_auftraege WHERE mandant LIKE 'probe\_108\_%';
END $$;

-- (i) Marke loeschen: pult_mandant_loeschen (108 = Rumpf aus 107 plus Unterlagen). Die Unterlagen der Marke gehen
-- mit, auch eine schon gegebene (Zahl unter "unterlagen"); die einer anderen Marke bleiben Zeile fuer Zeile. Was 107
-- brachte, gilt weiter: eine Bitte der Marke in Arbeit sperrt mit demselben Satz und nichts geht weg; danach werden
-- die Bitten gezaehlt und geraeumt, und jeder Zaehler aus 107 steht in der Antwort. Rueckgabe und Tabellenstand in
-- getrennten Anweisungen (siehe (e)).
DO $$
DECLARE r jsonb; f text; b uuid; ul uuid[] := '{}'; k int; v_m_vorher jsonb; v_m_nachher jsonb;
        v_schluessel text[] := ARRAY['auftraege_geschlossen', 'seite_mailfassungen', 'inhalt_fassungen',
          'rueckmeldungen', 'bild_auftraege', 'chat_auftraege', 'kampagnen_plan', 'kampagnen', 'inhalte',
          'layout_fassungen', 'layout_vorlagen', 'newsletter_vorlagen_fassungen', 'newsletter_vorlagen',
          'marken_vorschlaege', 'marken_auftraege', 'marken_spiegel', 'ton_auftraege', 'reel_bilder', 'video_auftraege',
          'medien_mandant', 'video_hf_clips', 'video_vorschlaege', 'video_szenen', 'video_werke', 'chat_bitten',
          'unterlagen', 'mandant', 'von'];
BEGIN
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, einrichtung_stand,
                                   eingerichtet_von) VALUES
    ('probe_108_l', 'Probe 108 L', true, '{}', '{}', NULL, '{}', NULL),
    ('probe_108_m', 'Probe 108 M', true, '{}', '{}', NULL, '{}', NULL);
  FOR k IN 1..2 LOOP
    ul := ul || (marketing.pult_unterlage_anlegen('probe_108_l', 'unt-' || md5('i' || k) || '.pdf',
                                                  'leitfaden-' || k || '.pdf', 'pdf', k, 'verify_108')->>'id')::uuid;
  END LOOP;
  PERFORM marketing.pult_unterlage_anlegen('probe_108_m', 'unt-' || md5('i1') || '.pdf', 'leitfaden.pdf', 'pdf', 1,
                                           'verify_108');
  PERFORM marketing.pult_unterlagen_geben('probe_108_l', ARRAY[ul[1]], 'Bitte lies das');   -- eine schon gegeben
  v_m_vorher := (SELECT jsonb_agg(to_jsonb(x) ORDER BY x.id) FROM marketing.marken_unterlagen x
                  WHERE mandant = 'probe_108_m');
  IF jsonb_array_length(v_m_vorher) IS DISTINCT FROM 1
     OR (SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_l') IS DISTINCT FROM 2::bigint
     OR (SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_l' AND gegeben_am IS NOT NULL)
        IS DISTINCT FROM 1::bigint THEN
    RAISE EXCEPTION 'verify_108: (i) Ausgangslage falsch'; END IF;

  -- 107: eine Bitte der Marke in Arbeit sperrt (alle Pflichtspalten von chat_bitten ausdruecklich)
  INSERT INTO marketing.chat_bitten (id, mandant, bereich, bezug, quelle, eltern, ziel, weitergereicht, fremdtext,
                                     nachricht, anhaenge, status, antwort, hinweise, angelegt, bestellung, stopp,
                                     versuche, vergeben_bis, bereit_am, erstellt_am, geaendert_am, fertig_am)
    VALUES (gen_random_uuid(), 'probe_108_l', 'plan', '{}'::jsonb, 'leiste', NULL, '', NULL, false, 'Probe 108',
            '[]'::jsonb, 'in_arbeit', NULL, '[]'::jsonb, '[]'::jsonb, NULL, NULL, 1, now() + interval '5 minutes',
            now(), now(), now(), NULL)
    RETURNING id INTO b;
  f := pg_temp.v108_fehler(format('SELECT marketing.pult_mandant_loeschen(%L, %L, %L)',
         'probe_108_l', 'probe_108_l', 'verify_108'));
  IF f IS DISTINCT FROM 'P0001 Ein Auftrag dieser Marke laeuft gerade - danach erneut versuchen' THEN
    RAISE EXCEPTION 'verify_108: (i) Bitte in Arbeit muss das Loeschen sperren, war: %', f; END IF;
  IF NOT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_108_l')
     OR (SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_l') IS DISTINCT FROM 2::bigint
     OR (SELECT status FROM marketing.chat_bitten WHERE id = b) IS DISTINCT FROM 'in_arbeit' THEN
    RAISE EXCEPTION 'verify_108: (i) abgelehntes Loeschen hat etwas veraendert'; END IF;

  -- Bitte fertig: jetzt geht das Loeschen durch
  UPDATE marketing.chat_bitten SET status = 'fertig', antwort = 'fertig', vergeben_bis = NULL, fertig_am = now(),
                                   geaendert_am = now() WHERE id = b;
  r := marketing.pult_mandant_loeschen('probe_108_l', 'probe_108_l', 'verify_108');
  IF (r->>'unterlagen')::int IS DISTINCT FROM 2 OR (r->>'chat_bitten')::int IS DISTINCT FROM 1
     OR (r->>'marken_auftraege')::int IS DISTINCT FROM 1 OR (r->>'auftraege_geschlossen')::int IS DISTINCT FROM 0
     OR r->>'mandant' IS DISTINCT FROM 'probe_108_l' OR r->>'von' IS DISTINCT FROM 'verify_108' THEN
    RAISE EXCEPTION 'verify_108: (i) Zaehlung falsch: %', r; END IF;
  IF (SELECT array_agg(x ORDER BY x) FROM jsonb_object_keys(r) x)
     IS DISTINCT FROM (SELECT array_agg(x ORDER BY x) FROM unnest(v_schluessel) x) THEN
    RAISE EXCEPTION 'verify_108: (i) Schluessel der Antwort nicht die aus 107 plus unterlagen: %', r; END IF;
  IF EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_l' OR id = ANY (ul))
     OR EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_108_l')
     OR EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE mandant = 'probe_108_l' OR id = b)
     OR EXISTS (SELECT 1 FROM marketing.marken_auftraege WHERE mandant = 'probe_108_l') THEN
    RAISE EXCEPTION 'verify_108: (i) Reste der Marke stehen noch'; END IF;
  IF current_setting('session_replication_role') IS DISTINCT FROM 'origin' THEN
    RAISE EXCEPTION 'verify_108: (i) Trigger bleiben nach dem Loeschen aus'; END IF;
  -- die andere Marke: Unterlagen Zeile fuer Zeile gleich
  v_m_nachher := (SELECT jsonb_agg(to_jsonb(x) ORDER BY x.id) FROM marketing.marken_unterlagen x
                   WHERE mandant = 'probe_108_m');
  IF v_m_nachher IS DISTINCT FROM v_m_vorher OR NOT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_108_m') THEN
    RAISE EXCEPTION 'verify_108: (i) Unterlagen der anderen Marke veraendert'; END IF;
  -- und sie selbst geloescht: ihre eine Unterlage geht mit, keine Bitte
  r := marketing.pult_mandant_loeschen('probe_108_m', 'probe_108_m', 'verify_108');
  IF (r->>'unterlagen')::int IS DISTINCT FROM 1 OR (r->>'chat_bitten')::int IS DISTINCT FROM 0 THEN
    RAISE EXCEPTION 'verify_108: (i) Zaehlung der anderen Marke falsch: %', r; END IF;
  IF EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE mandant = 'probe_108_m')
     OR EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_108_m') THEN
    RAISE EXCEPTION 'verify_108: (i) Reste der anderen Marke stehen noch'; END IF;
END $$;

-- Aufraeumen und pruefen, dass nichts stehen blieb
DELETE FROM marketing.marken_unterlagen WHERE mandant LIKE 'probe\_108\_%';
DELETE FROM marketing.marken_auftraege WHERE mandant LIKE 'probe\_108\_%';
DELETE FROM marketing.chat_bitten WHERE mandant LIKE 'probe\_108\_%';
DELETE FROM marketing.mandanten WHERE id LIKE 'probe\_108\_%';
DROP FUNCTION pg_temp.v108_fehler(text);
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE id LIKE 'probe\_108\_%')
     OR EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE mandant LIKE 'probe\_108\_%')
     OR EXISTS (SELECT 1 FROM marketing.marken_auftraege WHERE mandant LIKE 'probe\_108\_%')
     OR EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE mandant LIKE 'probe\_108\_%')
     OR EXISTS (SELECT 1 FROM marketing.marken_vorschlaege WHERE mandant LIKE 'probe\_108\_%') THEN
    RAISE EXCEPTION 'verify_108: Probe-Zeilen stehen noch'; END IF;
  RAISE NOTICE 'verify_108 ok';
END $$;
