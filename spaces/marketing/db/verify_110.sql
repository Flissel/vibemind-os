-- verify_110: Merkzettel je Firma, Schreibanmeldung der Chat-Bitten, Loesch-Funktion mit Merkzettel (110). LAEUFT NUR
-- in einer zurueckgerollten Probe (110 + verify in einer Transaktion mit ROLLBACK, wie scripts/migration_probe) - nie
-- committed gegen die echte Datenbank. Kein BEGIN, kein COMMIT, kein VACUUM: laeuft innerhalb der umschliessenden
-- Transaktion.
-- Probe-Firmen probe_110a, probe_110b (aktiv) und probe_110i (inaktiv). Wer direkt einfuegt (mandanten, chat_bitten,
-- chat_merkzettel), nennt jede Spalte selbst, denn die echte Datenbank weicht von einer frisch gebauten ab. Laeuft als
-- die Rolle der Sitzung (Besitzer des Schemas, mit dem Recht fuer session_replication_role in (g) wie verify_107/108)
-- und nimmt nichts ueber andere Rollen an. now() steht in der Transaktion still: Alter und Reihenfolge werden ueber
-- vergeben_bis und erstellt_am von Hand gesetzt.
-- Die Sperren (Grenze 50 und gleicher Text bei gleichzeitigen Aufrufen) brauchen zwei Sitzungen und sind hier nicht
-- pruefbar; geprueft wird, dass jede schreibende Funktion die Firma sperrt (test_migration_110).

-- Hilfe: fuehrt eine Anweisung aus und gibt 'SQLSTATE Meldung' zurueck (NULL = kein Fehler). Am Ende geloescht.
CREATE FUNCTION pg_temp.v110_fehler(p_sql text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE p_sql;
  RETURN NULL;
EXCEPTION WHEN others THEN
  RETURN SQLSTATE || ' ' || SQLERRM;
END $$;

-- Hilfe: Bitte direkt einfuegen, alle Spalten ausdruecklich; id = md5 der Nachricht (eindeutig je Probe)
CREATE FUNCTION pg_temp.b110(p_nachricht text, p_mandant text, p_status text, p_stopp timestamptz,
    p_vergeben_bis timestamptz, p_versuche int, p_geschrieben boolean) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE v_id uuid := md5('probe_110:' || p_nachricht)::uuid;
BEGIN
  INSERT INTO marketing.chat_bitten (id, mandant, bereich, bezug, quelle, eltern, ziel, weitergereicht, fremdtext,
                                     nachricht, anhaenge, status, antwort, hinweise, angelegt, bestellung, stopp,
                                     versuche, vergeben_bis, bereit_am, erstellt_am, geaendert_am, fertig_am,
                                     geschrieben)
  VALUES (v_id, p_mandant, 'plan', '{}'::jsonb, 'leiste', NULL, '', NULL, false, p_nachricht, '[]'::jsonb, p_status,
          NULL, '[]'::jsonb, '[]'::jsonb, NULL, p_stopp, p_versuche, p_vergeben_bis, now(), now(), now(), NULL,
          p_geschrieben);
  RETURN v_id;
END $$;

-- Probe-Firmen anlegen (alle Spalten von mandanten, die 107/108 verlangen)
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE id LIKE 'probe\_110%') THEN
    RAISE EXCEPTION 'verify_110: Probe-Firmen probe_110* stehen schon da'; END IF;
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, einrichtung_stand,
                                   eingerichtet_von) VALUES
    ('probe_110a', 'Probe 110 A', true,  '{}', '{}', NULL, '{}', NULL),
    ('probe_110b', 'Probe 110 B', true,  '{}', '{}', NULL, '{}', NULL),
    ('probe_110i', 'Probe 110 I', false, '{}', '{}', NULL, '{}', NULL);
END $$;

-- (a) Tabelle, Spalte, Index, Funktionen, Rechte
DO $$ DECLARE s text; f text; BEGIN
  IF to_regclass('marketing.chat_merkzettel') IS NULL THEN RAISE EXCEPTION 'verify_110: (a) Tabelle fehlt'; END IF;
  IF (SELECT count(*) FROM information_schema.columns
       WHERE table_schema = 'marketing' AND table_name = 'chat_merkzettel'
         AND ((column_name = 'id' AND data_type = 'uuid' AND is_nullable = 'NO')
           OR (column_name = 'mandant' AND data_type = 'text' AND is_nullable = 'NO')
           OR (column_name = 'text' AND data_type = 'text' AND is_nullable = 'NO')
           OR (column_name = 'stand' AND data_type = 'text' AND is_nullable = 'NO')
           OR (column_name = 'bitte' AND data_type = 'uuid' AND is_nullable = 'YES')
           OR (column_name = 'erstellt_am' AND data_type = 'timestamp with time zone' AND is_nullable = 'NO')
           OR (column_name = 'geaendert_am' AND data_type = 'timestamp with time zone' AND is_nullable = 'NO')))
     IS DISTINCT FROM 7::bigint
     OR (SELECT count(*) FROM information_schema.columns
          WHERE table_schema = 'marketing' AND table_name = 'chat_merkzettel') IS DISTINCT FROM 7::bigint THEN
    RAISE EXCEPTION 'verify_110: (a) Spalten von chat_merkzettel fehlen oder falsch'; END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'marketing' AND table_name = 'chat_bitten' AND column_name = 'geschrieben'
                    AND data_type = 'boolean' AND is_nullable = 'NO' AND column_default = 'false') THEN
    RAISE EXCEPTION 'verify_110: (a) chat_bitten.geschrieben fehlt oder falsch'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_indexes WHERE schemaname = 'marketing' AND tablename = 'chat_merkzettel'
                  AND indexdef LIKE '%(mandant, stand)') THEN
    RAISE EXCEPTION 'verify_110: (a) Index (mandant, stand) fehlt'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'marketing.chat_merkzettel'::regclass
                  AND contype = 'f' AND confrelid = 'marketing.mandanten'::regclass) THEN
    RAISE EXCEPTION 'verify_110: (a) Fremdschluessel auf mandanten fehlt'; END IF;
  -- die Tabellen-CHECKs greifen (direkt eingefuegt, alle Spalten genannt)
  FOREACH f IN ARRAY ARRAY[format('%L, %L', '', 'gilt'), format('%L, %L', repeat('x', 301), 'gilt'),
                           format('%L, %L', 'Probe', 'offen')] LOOP
    s := pg_temp.v110_fehler(
           'INSERT INTO marketing.chat_merkzettel (id, mandant, text, stand, bitte, erstellt_am, geaendert_am) '
           || 'SELECT gen_random_uuid(), ''probe_110a'', v.*, NULL, now(), now() FROM (VALUES (' || f || ')) v');
    IF s IS NULL OR s NOT LIKE '23514 %' THEN RAISE EXCEPTION 'verify_110: (a) CHECK greift nicht: %', s; END IF;
  END LOOP;
  -- Signaturen und Rueckgabetypen; kein SECURITY DEFINER, kein SET; PUBLIC darf nichts ausfuehren
  FOREACH s IN ARRAY ARRAY[
    'marketing.chat_bitte_schreibt(uuid):void',
    'marketing.chat_merkzettel_vorschlagen(uuid, text):uuid',
    'marketing.chat_merkzettel_lesen(text):jsonb',
    'marketing.pult_merkzettel_anlegen(text, text):uuid',
    'marketing.pult_merkzettel_annehmen(text, uuid):void',
    'marketing.pult_merkzettel_verwerfen(text, uuid):void',
    'marketing.pult_merkzettel_aendern(text, uuid, text):void',
    'marketing.pult_merkzettel_loeschen(text, uuid):void',
    'marketing._chat_bitten_aufraeumen(text):void'] LOOP
    f := split_part(s, ':', 1);
    IF to_regprocedure(f) IS NULL THEN RAISE EXCEPTION 'verify_110: (a) % fehlt', f; END IF;
    IF (SELECT format_type(prorettype, NULL) FROM pg_proc WHERE oid = to_regprocedure(f))
       IS DISTINCT FROM split_part(s, ':', 2) THEN
      RAISE EXCEPTION 'verify_110: (a) % gibt nicht % zurueck', f, split_part(s, ':', 2); END IF;
    IF (SELECT prosecdef OR proconfig IS NOT NULL FROM pg_proc WHERE oid = to_regprocedure(f)) IS NOT FALSE THEN
      RAISE EXCEPTION 'verify_110: (a) % ist SECURITY DEFINER oder hat SET', f; END IF;
    IF has_function_privilege('public', f, 'EXECUTE') IS NOT FALSE THEN
      RAISE EXCEPTION 'verify_110: (a) PUBLIC darf % ausfuehren', f; END IF;
  END LOOP;
  IF (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
       WHERE n.nspname = 'marketing' AND p.proname = '_chat_bitten_aufraeumen') IS DISTINCT FROM 1::bigint THEN
    RAISE EXCEPTION 'verify_110: (a) _chat_bitten_aufraeumen nicht genau einmal da (Signatur geaendert?)'; END IF;
  -- Loesch-Funktion: gleiche Signatur und Rueckgabe wie 107/108, kein SECURITY DEFINER, kein SET
  IF to_regprocedure('marketing.pult_mandant_loeschen(text, text, text)') IS NULL
     OR (SELECT format_type(prorettype, NULL) FROM pg_proc
          WHERE oid = to_regprocedure('marketing.pult_mandant_loeschen(text, text, text)')) IS DISTINCT FROM 'jsonb'
     OR (SELECT prosecdef OR proconfig IS NOT NULL FROM pg_proc
          WHERE oid = to_regprocedure('marketing.pult_mandant_loeschen(text, text, text)')) IS NOT FALSE THEN
    RAISE EXCEPTION 'verify_110: (a) pult_mandant_loeschen fehlt oder hat Signatur/Rechte geaendert'; END IF;
END $$;

-- (b) chat_bitte_schreibt: in Arbeit => geschrieben; gestoppt, abgelaufen, nicht in Arbeit, fehlt => Ablehnung,
-- nichts geaendert
DO $$ DECLARE ok uuid; st uuid; ab uuid; fe uuid; f text; BEGIN
  ok := pg_temp.b110('b ok', 'probe_110a', 'in_arbeit', NULL, now() + interval '5 minutes', 1, false);
  st := pg_temp.b110('b stopp', 'probe_110a', 'in_arbeit', now(), now() + interval '5 minutes', 1, false);
  ab := pg_temp.b110('b ab', 'probe_110a', 'in_arbeit', NULL, now() - interval '1 second', 1, false);
  fe := pg_temp.b110('b fertig', 'probe_110a', 'fertig', NULL, NULL, 1, false);
  UPDATE marketing.chat_bitten SET geaendert_am = now() - interval '1 minute' WHERE id = ok;
  PERFORM marketing.chat_bitte_schreibt(ok);
  IF (SELECT geschrieben::text || '/' || (geaendert_am = now()) || '/' || status FROM marketing.chat_bitten
       WHERE id = ok) IS DISTINCT FROM 'true/true/in_arbeit' THEN
    RAISE EXCEPTION 'verify_110: (b) schreibt hat nicht angemeldet'; END IF;
  PERFORM marketing.chat_bitte_schreibt(ok);                                     -- wiederholbar
  f := pg_temp.v110_fehler(format('SELECT marketing.chat_bitte_schreibt(%L)', st));
  IF f IS DISTINCT FROM 'P0001 Bitte ist gestoppt' THEN
    RAISE EXCEPTION 'verify_110: (b) gestoppte Bitte: %', f; END IF;
  FOREACH f IN ARRAY ARRAY[ab::text, fe::text, gen_random_uuid()::text] LOOP
    DECLARE i text := f; BEGIN
      f := pg_temp.v110_fehler(format('SELECT marketing.chat_bitte_schreibt(%L)', i));
      IF f IS DISTINCT FROM 'P0001 Bitte ist nicht (mehr) in Arbeit' THEN
        RAISE EXCEPTION 'verify_110: (b) Bitte % muss abgelehnt werden, war: %', i, f; END IF;
    END;
  END LOOP;
  IF EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE id IN (st, ab, fe) AND geschrieben) THEN
    RAISE EXCEPTION 'verify_110: (b) abgelehnte Anmeldung hat geschrieben gesetzt'; END IF;
  DELETE FROM marketing.chat_bitten WHERE mandant LIKE 'probe\_110%';
END $$;

-- (c) _chat_bitten_aufraeumen: geschrieben und abgelaufen => fehler "Unterbrochen, ..."; mit Stopp => "Gestoppt";
-- ohne geschrieben wie 107 (einmal neu, dann fehler); die andere Firma bleibt unberuehrt
DO $$ DECLARE u uuid; g uuid; o1 uuid; o2 uuid; fremd uuid; BEGIN
  u := pg_temp.b110('c unterbrochen', 'probe_110a', 'in_arbeit', NULL, now() + interval '5 minutes', 1, false);
  PERFORM marketing.chat_bitte_schreibt(u);
  UPDATE marketing.chat_bitten SET vergeben_bis = now() - interval '1 second' WHERE id = u;
  g := pg_temp.b110('c gestoppt', 'probe_110a', 'in_arbeit', now(), now() - interval '1 second', 1, true);
  o1 := pg_temp.b110('c ohne eins', 'probe_110a', 'in_arbeit', NULL, now() - interval '1 second', 1, false);
  o2 := pg_temp.b110('c ohne zwei', 'probe_110a', 'in_arbeit', NULL, now() - interval '1 second', 2, false);
  fremd := pg_temp.b110('c fremd', 'probe_110b', 'in_arbeit', NULL, now() - interval '1 second', 1, true);
  PERFORM marketing._chat_bitten_aufraeumen('probe_110a');
  IF (SELECT status || '/' || antwort || '/' || (vergeben_bis IS NULL) || '/' || (fertig_am IS NULL)
        FROM marketing.chat_bitten WHERE id = u)
     IS DISTINCT FROM 'fehler/Unterbrochen, nachdem schon etwas angelegt wurde. Bitte auf der Seite prüfen./true/true' THEN
    RAISE EXCEPTION 'verify_110: (c) geschriebene Bitte nicht unterbrochen: %',
      (SELECT to_jsonb(b) FROM marketing.chat_bitten b WHERE id = u); END IF;
  IF (SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = g) IS DISTINCT FROM 'fehler/Gestoppt' THEN
    RAISE EXCEPTION 'verify_110: (c) gestoppte geschriebene Bitte nicht "Gestoppt"'; END IF;
  IF (SELECT status || '/' || (bereit_am = now()) || '/' || (vergeben_bis IS NULL) FROM marketing.chat_bitten
       WHERE id = o1) IS DISTINCT FROM 'offen/true/true' THEN
    RAISE EXCEPTION 'verify_110: (c) Bitte ohne geschrieben nicht neu vergeben wie 107'; END IF;
  IF (SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = o2)
     IS DISTINCT FROM 'fehler/Der Assistent ist nicht fertig geworden' THEN
    RAISE EXCEPTION 'verify_110: (c) zweiter Ablauf ohne geschrieben nicht fehler wie 107'; END IF;
  IF (SELECT status FROM marketing.chat_bitten WHERE id = fremd) IS DISTINCT FROM 'in_arbeit' THEN
    RAISE EXCEPTION 'verify_110: (c) Bitte der anderen Firma angefasst'; END IF;
  -- die andere Firma beim eigenen Aufraeumen (nie NULL: das sperrte in der Probe die echten Firmen)
  PERFORM marketing._chat_bitten_aufraeumen('probe_110b');
  IF (SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = fremd)
     IS DISTINCT FROM 'fehler/Unterbrochen, nachdem schon etwas angelegt wurde. Bitte auf der Seite prüfen.' THEN
    RAISE EXCEPTION 'verify_110: (c) Aufraeumen der anderen Firma hat die geschriebene Bitte nicht beendet'; END IF;
  DELETE FROM marketing.chat_bitten WHERE mandant LIKE 'probe\_110%';
END $$;

-- (d) chat_merkzettel_vorschlagen: Firma aus der Bitte, getrimmt, gleicher Text gleiche id, Laenge, Grenze 50,
-- gestoppte und abgelaufene Bitte abgelehnt
DO $$ DECLARE ba uuid; bb uuid; st uuid; ab uuid; x uuid; y uuid; erste uuid; f text; BEGIN
  ba := pg_temp.b110('d a', 'probe_110a', 'in_arbeit', NULL, now() + interval '5 minutes', 1, false);
  bb := pg_temp.b110('d b', 'probe_110b', 'in_arbeit', NULL, now() + interval '5 minutes', 1, false);
  st := pg_temp.b110('d stopp', 'probe_110a', 'in_arbeit', now(), now() + interval '5 minutes', 1, false);
  ab := pg_temp.b110('d ab', 'probe_110a', 'in_arbeit', NULL, now() - interval '1 second', 1, false);
  UPDATE marketing.chat_bitten SET geaendert_am = now() - interval '1 minute' WHERE id = ba;
  x := marketing.chat_merkzettel_vorschlagen(ba, '  Immer duzen  ');
  IF (SELECT mandant || '/' || text || '/' || stand || '/' || bitte::text || '/' || (erstellt_am = now())
        FROM marketing.chat_merkzettel WHERE id = x)
     IS DISTINCT FROM 'probe_110a/Immer duzen/vorschlag/' || ba::text || '/true' THEN
    RAISE EXCEPTION 'verify_110: (d) Vorschlag falsch gespeichert'; END IF;
  y := marketing.chat_merkzettel_vorschlagen(ba, 'Immer duzen');
  IF y IS DISTINCT FROM x OR (SELECT count(*) FROM marketing.chat_merkzettel WHERE mandant = 'probe_110a') <> 1 THEN
    RAISE EXCEPTION 'verify_110: (d) gleicher Text gab neue Zeile'; END IF;
  -- eine neue Zeile meldet die Bitte als geschrieben an (geaendert_am wie chat_bitte_schreibt); gleicher Text einer
  -- anderen Bitte gibt dieselbe id und meldet nichts an
  IF (SELECT geschrieben::text || '/' || (geaendert_am = now()) FROM marketing.chat_bitten WHERE id = ba)
     IS DISTINCT FROM 'true/true' THEN
    RAISE EXCEPTION 'verify_110: (d) neuer Vorschlag hat die Bitte nicht als geschrieben angemeldet'; END IF;
  y := pg_temp.b110('d gleich', 'probe_110a', 'in_arbeit', NULL, now() + interval '5 minutes', 1, false);
  IF marketing.chat_merkzettel_vorschlagen(y, 'Immer duzen ') IS DISTINCT FROM x THEN
    RAISE EXCEPTION 'verify_110: (d) gleicher Text aus einer anderen Bitte gab eine neue Zeile'; END IF;
  IF (SELECT geschrieben FROM marketing.chat_bitten WHERE id = y) IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'verify_110: (d) gleicher Text hat die Bitte als geschrieben angemeldet'; END IF;
  -- dieselbe Firma nur ueber die Bitte: die Bitte von probe_110b legt bei probe_110b an
  y := marketing.chat_merkzettel_vorschlagen(bb, 'Immer duzen');
  IF y = x OR (SELECT mandant FROM marketing.chat_merkzettel WHERE id = y) IS DISTINCT FROM 'probe_110b' THEN
    RAISE EXCEPTION 'verify_110: (d) Vorschlag der anderen Firma falsch'; END IF;
  f := pg_temp.v110_fehler(format('SELECT marketing.chat_merkzettel_vorschlagen(%L, %L)', st, 'Stopp'));
  IF f IS DISTINCT FROM 'P0001 Bitte ist gestoppt' THEN RAISE EXCEPTION 'verify_110: (d) gestoppt: %', f; END IF;
  f := pg_temp.v110_fehler(format('SELECT marketing.chat_merkzettel_vorschlagen(%L, %L)', ab, 'Ab'));
  IF f IS DISTINCT FROM 'P0001 Bitte ist nicht (mehr) in Arbeit' THEN
    RAISE EXCEPTION 'verify_110: (d) abgelaufen: %', f; END IF;
  FOREACH f IN ARRAY ARRAY[repeat('x', 301), '   ', '', E'\n', E' \t\r\n '] LOOP
    DECLARE t text := f; BEGIN
      f := pg_temp.v110_fehler(format('SELECT marketing.chat_merkzettel_vorschlagen(%L, %L)', ba, t));
      IF f IS DISTINCT FROM 'P0001 Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen.' THEN
        RAISE EXCEPTION 'verify_110: (d) Laenge %: %', char_length(t), f; END IF;
    END;
  END LOOP;
  f := pg_temp.v110_fehler(format('SELECT marketing.chat_merkzettel_vorschlagen(%L, NULL)', ba));
  IF f IS DISTINCT FROM 'P0001 Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen.' THEN
    RAISE EXCEPTION 'verify_110: (d) NULL-Text: %', f; END IF;
  y := marketing.chat_merkzettel_vorschlagen(ba, ' ' || repeat('l', 300) || ' ');
  IF (SELECT char_length(text) FROM marketing.chat_merkzettel WHERE id = y) IS DISTINCT FROM 300 THEN
    RAISE EXCEPTION 'verify_110: (d) 300 Zeichen nach btrim nicht angenommen'; END IF;
  -- Grenze 50 (Vorschlaege und geltende zusammen); gleicher Text bei 50 gibt die vorhandene id
  erste := x;
  FOR k IN 1..48 LOOP
    IF k % 2 = 0 THEN PERFORM marketing.pult_merkzettel_anlegen('probe_110a', 'Grenze ' || k);
    ELSE PERFORM marketing.chat_merkzettel_vorschlagen(ba, 'Grenze ' || k); END IF;
  END LOOP;
  IF (SELECT count(*) FROM marketing.chat_merkzettel WHERE mandant = 'probe_110a') <> 50 THEN
    RAISE EXCEPTION 'verify_110: (d) Ausgangslage nicht 50'; END IF;
  f := pg_temp.v110_fehler(format('SELECT marketing.chat_merkzettel_vorschlagen(%L, %L)', ba, 'Grenze 51'));
  IF f IS DISTINCT FROM 'P0001 Merkzettel: Höchstens 50 Einträge je Firma.' THEN
    RAISE EXCEPTION 'verify_110: (d) 51. Vorschlag: %', f; END IF;
  f := pg_temp.v110_fehler(format('SELECT marketing.pult_merkzettel_anlegen(%L, %L)', 'probe_110a', 'Grenze 51'));
  IF f IS DISTINCT FROM 'P0001 Merkzettel: Höchstens 50 Einträge je Firma.' THEN
    RAISE EXCEPTION 'verify_110: (d) 51. Anlegen: %', f; END IF;
  IF marketing.chat_merkzettel_vorschlagen(ba, ' Immer duzen') IS DISTINCT FROM erste THEN
    RAISE EXCEPTION 'verify_110: (d) gleicher Text bei 50 abgelehnt'; END IF;
  -- Umbrueche und Tabs zaehlen beim Trimmen wie Leerzeichen (wie .strip() der Seite)
  IF marketing.chat_merkzettel_vorschlagen(ba, E'\tImmer duzen\r\n') IS DISTINCT FROM erste THEN
    RAISE EXCEPTION 'verify_110: (d) gleicher Text mit Umbruch nicht erkannt'; END IF;
  IF (SELECT count(*) FROM marketing.chat_merkzettel WHERE mandant = 'probe_110a') <> 50
     OR (SELECT count(*) FROM marketing.chat_merkzettel WHERE mandant = 'probe_110b') <> 1 THEN
    RAISE EXCEPTION 'verify_110: (d) Grenze hat Zeilen hinterlassen oder die andere Firma beruehrt'; END IF;
  DELETE FROM marketing.chat_merkzettel WHERE mandant LIKE 'probe\_110%';
  DELETE FROM marketing.chat_bitten WHERE mandant LIKE 'probe\_110%';
END $$;

-- (e) Pult: anlegen, annehmen, verwerfen, aendern, loeschen; fremde und fehlende Zeile, inaktive und unbekannte Firma
DO $$ DECLARE ba uuid; g uuid; v uuid; w uuid; fremd uuid; f text; fall text; BEGIN
  ba := pg_temp.b110('e a', 'probe_110a', 'in_arbeit', NULL, now() + interval '5 minutes', 1, false);
  g := marketing.pult_merkzettel_anlegen('probe_110a', '  Sie statt du  ');
  IF (SELECT mandant || '/' || text || '/' || stand || '/' || (bitte IS NULL) FROM marketing.chat_merkzettel
       WHERE id = g) IS DISTINCT FROM 'probe_110a/Sie statt du/gilt/true' THEN
    RAISE EXCEPTION 'verify_110: (e) anlegen falsch'; END IF;
  v := marketing.chat_merkzettel_vorschlagen(ba, 'Vorschlag eins');
  w := marketing.chat_merkzettel_vorschlagen(ba, 'Vorschlag zwei');
  -- direkt eingefuegt (alle Spalten): ein Eintrag der anderen Firma
  INSERT INTO marketing.chat_merkzettel (id, mandant, text, stand, bitte, erstellt_am, geaendert_am)
  VALUES (gen_random_uuid(), 'probe_110b', 'Fremd', 'vorschlag', NULL, now(), now())
  RETURNING id INTO fremd;
  -- fremde, fehlende, NULL-Zeile
  FOREACH fall IN ARRAY ARRAY[
      format('marketing.pult_merkzettel_annehmen(%L, %L)', 'probe_110a', fremd),
      format('marketing.pult_merkzettel_verwerfen(%L, %L)', 'probe_110a', fremd),
      format('marketing.pult_merkzettel_aendern(%L, %L, %L)', 'probe_110a', fremd, 'x'),
      format('marketing.pult_merkzettel_loeschen(%L, %L)', 'probe_110a', fremd),
      format('marketing.pult_merkzettel_annehmen(%L, %L)', 'probe_110b', v),
      format('marketing.pult_merkzettel_loeschen(%L, %L)', 'probe_110b', g),
      format('marketing.pult_merkzettel_annehmen(%L, %L)', 'probe_110a', gen_random_uuid()),
      format('marketing.pult_merkzettel_loeschen(%L, NULL)', 'probe_110a')] LOOP
    f := pg_temp.v110_fehler('SELECT ' || fall);
    IF f IS DISTINCT FROM 'P0001 Unbekannter Merkzettel-Eintrag' THEN
      RAISE EXCEPTION 'verify_110: (e) % muss abgelehnt werden, war: %', fall, f; END IF;
  END LOOP;
  -- inaktive und unbekannte Firma
  FOREACH fall IN ARRAY ARRAY[
      format('marketing.pult_merkzettel_anlegen(%L, %L)', 'probe_110i', 'x'),
      format('marketing.pult_merkzettel_anlegen(%L, %L)', 'probe_110_gibtsnicht', 'x'),
      format('marketing.pult_merkzettel_anlegen(NULL, %L)', 'x'),
      format('marketing.pult_merkzettel_annehmen(%L, %L)', 'probe_110i', v),
      format('marketing.pult_merkzettel_verwerfen(%L, %L)', 'probe_110i', v),
      format('marketing.pult_merkzettel_aendern(%L, %L, %L)', 'probe_110i', v, 'x'),
      format('marketing.pult_merkzettel_loeschen(%L, %L)', 'probe_110i', v)] LOOP
    f := pg_temp.v110_fehler('SELECT ' || fall);
    IF f IS DISTINCT FROM 'P0001 Unbekannte oder inaktive Firma' THEN
      RAISE EXCEPTION 'verify_110: (e) % muss abgelehnt werden, war: %', fall, f; END IF;
  END LOOP;
  -- nur ein Vorschlag laesst sich annehmen oder verwerfen
  FOREACH fall IN ARRAY ARRAY[format('marketing.pult_merkzettel_annehmen(%L, %L)', 'probe_110a', g),
                              format('marketing.pult_merkzettel_verwerfen(%L, %L)', 'probe_110a', g)] LOOP
    f := pg_temp.v110_fehler('SELECT ' || fall);
    IF f IS DISTINCT FROM 'P0001 Nur ein Vorschlag lässt sich annehmen oder verwerfen' THEN
      RAISE EXCEPTION 'verify_110: (e) % muss abgelehnt werden, war: %', fall, f; END IF;
  END LOOP;
  -- Laenge beim Aendern
  f := pg_temp.v110_fehler(format('SELECT marketing.pult_merkzettel_aendern(%L, %L, %L)', 'probe_110a', g,
                                  repeat('x', 301)));
  IF f IS DISTINCT FROM 'P0001 Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen.' THEN
    RAISE EXCEPTION 'verify_110: (e) aendern 301: %', f; END IF;
  IF (SELECT string_agg(mandant || ':' || text || '=' || stand, ',' ORDER BY mandant, text)
        FROM marketing.chat_merkzettel WHERE mandant LIKE 'probe\_110%')
     IS DISTINCT FROM 'probe_110a:Sie statt du=gilt,probe_110a:Vorschlag eins=vorschlag,'
                      'probe_110a:Vorschlag zwei=vorschlag,probe_110b:Fremd=vorschlag' THEN
    RAISE EXCEPTION 'verify_110: (e) Ablehnungen haben etwas veraendert'; END IF;
  -- jetzt die erlaubten Wege
  PERFORM marketing.pult_merkzettel_annehmen('probe_110a', v);
  PERFORM marketing.pult_merkzettel_verwerfen('probe_110a', w);
  PERFORM marketing.pult_merkzettel_aendern('probe_110a', g, ' Immer Sie ');
  PERFORM marketing.pult_merkzettel_aendern('probe_110a', v, 'Vorschlag eins, angenommen');
  IF (SELECT string_agg(text || '=' || stand, ',' ORDER BY text) FROM marketing.chat_merkzettel
       WHERE mandant = 'probe_110a')
     IS DISTINCT FROM 'Immer Sie=gilt,Vorschlag eins, angenommen=gilt' THEN
    RAISE EXCEPTION 'verify_110: (e) annehmen/verwerfen/aendern falsch'; END IF;
  PERFORM marketing.pult_merkzettel_loeschen('probe_110a', g);
  PERFORM marketing.pult_merkzettel_loeschen('probe_110a', v);
  IF EXISTS (SELECT 1 FROM marketing.chat_merkzettel WHERE mandant = 'probe_110a')
     OR NOT EXISTS (SELECT 1 FROM marketing.chat_merkzettel WHERE id = fremd) THEN
    RAISE EXCEPTION 'verify_110: (e) loeschen falsch'; END IF;
  DELETE FROM marketing.chat_merkzettel WHERE mandant LIKE 'probe\_110%';
  DELETE FROM marketing.chat_bitten WHERE mandant LIKE 'probe\_110%';
END $$;

-- (f) chat_merkzettel_lesen: nur die Firma, getrennt nach Stand, je nach erstellt_am, je Eintrag id, text, erstellt_am
DO $$ DECLARE r jsonb; a1 uuid; a2 uuid; a3 uuid; b1 uuid; BEGIN
  a1 := marketing.pult_merkzettel_anlegen('probe_110a', 'Zweiter');
  a2 := marketing.pult_merkzettel_anlegen('probe_110a', 'Erster');
  b1 := marketing.pult_merkzettel_anlegen('probe_110b', 'Fremd');
  INSERT INTO marketing.chat_merkzettel (id, mandant, text, stand, bitte, erstellt_am, geaendert_am)
  VALUES (gen_random_uuid(), 'probe_110a', 'Vorschlag', 'vorschlag', NULL, now() - interval '1 hour', now())
  RETURNING id INTO a3;
  UPDATE marketing.chat_merkzettel SET erstellt_am = now() - interval '2 minutes' WHERE id = a2;
  UPDATE marketing.chat_merkzettel SET erstellt_am = now() - interval '1 minute' WHERE id = a1;
  r := marketing.chat_merkzettel_lesen('probe_110a');
  IF r IS DISTINCT FROM jsonb_build_object(
       'gilt', jsonb_build_array(
         jsonb_build_object('id', a2, 'text', 'Erster', 'erstellt_am', now() - interval '2 minutes'),
         jsonb_build_object('id', a1, 'text', 'Zweiter', 'erstellt_am', now() - interval '1 minute')),
       'vorschlaege', jsonb_build_array(
         jsonb_build_object('id', a3, 'text', 'Vorschlag', 'erstellt_am', now() - interval '1 hour'))) THEN
    RAISE EXCEPTION 'verify_110: (f) Lesen falsch: %', r; END IF;
  IF marketing.chat_merkzettel_lesen('probe_110_gibtsnicht') IS DISTINCT FROM '{"gilt": [], "vorschlaege": []}'::jsonb
     OR jsonb_array_length(marketing.chat_merkzettel_lesen('probe_110b')->'gilt') IS DISTINCT FROM 1 THEN
    RAISE EXCEPTION 'verify_110: (f) Lesen einer anderen oder unbekannten Firma falsch'; END IF;
  DELETE FROM marketing.chat_merkzettel WHERE mandant LIKE 'probe\_110%';
END $$;

-- (g) Firma loeschen: pult_mandant_loeschen (110 = Rumpf aus 108 plus Merkzettel). Die Merkzettel der Firma gehen
-- mit (jeder Stand), die der anderen bleiben Zeile fuer Zeile; die Antwort hat genau die Schluessel aus 108. Rueckgabe
-- und Tabellenstand in getrennten Anweisungen (eine Anweisung sieht nicht, was eine in ihr gerufene Funktion loescht).
DO $$
DECLARE r jsonb; ba uuid; v_b_vorher jsonb; v_b_nachher jsonb;
        v_schluessel text[] := ARRAY['auftraege_geschlossen', 'seite_mailfassungen', 'inhalt_fassungen',
          'rueckmeldungen', 'bild_auftraege', 'chat_auftraege', 'kampagnen_plan', 'kampagnen', 'inhalte',
          'layout_fassungen', 'layout_vorlagen', 'newsletter_vorlagen_fassungen', 'newsletter_vorlagen',
          'marken_vorschlaege', 'marken_auftraege', 'marken_spiegel', 'ton_auftraege', 'reel_bilder', 'video_auftraege',
          'medien_mandant', 'video_hf_clips', 'video_vorschlaege', 'video_szenen', 'video_werke', 'chat_bitten',
          'unterlagen', 'mandant', 'von'];
BEGIN
  ba := pg_temp.b110('g a', 'probe_110a', 'in_arbeit', NULL, now() + interval '5 minutes', 1, false);
  PERFORM marketing.pult_merkzettel_anlegen('probe_110a', 'Gilt');
  PERFORM marketing.chat_merkzettel_vorschlagen(ba, 'Vorschlag');
  PERFORM marketing.pult_merkzettel_anlegen('probe_110b', 'Bleibt');
  UPDATE marketing.chat_bitten SET status = 'fertig', vergeben_bis = NULL, fertig_am = now() WHERE id = ba;
  v_b_vorher := (SELECT jsonb_agg(to_jsonb(x) ORDER BY x.id) FROM marketing.chat_merkzettel x
                  WHERE mandant = 'probe_110b');
  r := marketing.pult_mandant_loeschen('probe_110a', 'probe_110a', 'verify_110');
  IF (r->>'chat_bitten')::int IS DISTINCT FROM 1 OR r->>'mandant' IS DISTINCT FROM 'probe_110a'
     OR r->>'von' IS DISTINCT FROM 'verify_110' THEN
    RAISE EXCEPTION 'verify_110: (g) Zaehlung falsch: %', r; END IF;
  IF (SELECT array_agg(x ORDER BY x) FROM jsonb_object_keys(r) x)
     IS DISTINCT FROM (SELECT array_agg(x ORDER BY x) FROM unnest(v_schluessel) x) THEN
    RAISE EXCEPTION 'verify_110: (g) Schluessel der Antwort nicht die aus 108: %', r; END IF;
  IF EXISTS (SELECT 1 FROM marketing.chat_merkzettel WHERE mandant = 'probe_110a')
     OR EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_110a')
     OR EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE mandant = 'probe_110a') THEN
    RAISE EXCEPTION 'verify_110: (g) Reste der Firma stehen noch'; END IF;
  IF current_setting('session_replication_role') IS DISTINCT FROM 'origin' THEN
    RAISE EXCEPTION 'verify_110: (g) Trigger bleiben nach dem Loeschen aus'; END IF;
  v_b_nachher := (SELECT jsonb_agg(to_jsonb(x) ORDER BY x.id) FROM marketing.chat_merkzettel x
                   WHERE mandant = 'probe_110b');
  IF v_b_nachher IS DISTINCT FROM v_b_vorher OR jsonb_array_length(v_b_vorher) IS DISTINCT FROM 1 THEN
    RAISE EXCEPTION 'verify_110: (g) Merkzettel der anderen Firma veraendert'; END IF;
END $$;

-- Aufraeumen und pruefen, dass nichts stehen blieb
DELETE FROM marketing.chat_merkzettel WHERE mandant LIKE 'probe\_110%';
DELETE FROM marketing.chat_bitten WHERE mandant LIKE 'probe\_110%';
DELETE FROM marketing.mandanten WHERE id LIKE 'probe\_110%';
DROP FUNCTION pg_temp.v110_fehler(text);
DROP FUNCTION pg_temp.b110(text, text, text, timestamptz, timestamptz, int, boolean);
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE id LIKE 'probe\_110%')
     OR EXISTS (SELECT 1 FROM marketing.chat_merkzettel WHERE mandant LIKE 'probe\_110%')
     OR EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE mandant LIKE 'probe\_110%') THEN
    RAISE EXCEPTION 'verify_110: Probe-Zeilen stehen noch'; END IF;
  RAISE NOTICE 'verify_110 ok';
END $$;
