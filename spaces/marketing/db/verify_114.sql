-- verify_114: Kennung einer Marke vorgeben, neue Kennungen ohne Unterstrich (114). Klammert sich selbst in
-- BEGIN ... ROLLBACK und aendert darum nie etwas. Ueber scripts/migration_probe (114 + verify_114) werden die Zeilen
-- BEGIN; und ROLLBACK; herausgenommen, dann laeuft alles in der umschliessenden Transaktion mit ROLLBACK. Kein COMMIT,
-- kein VACUUM. Probe-Marken probe114* mit Namen "Probe 114 ...". Wer direkt einfuegt, nennt jede Pflichtspalte
-- selbst, denn die echte Datenbank weicht von einer frisch gebauten ab. Jeder Fall wirft 'verify_114: ...'.
BEGIN;

-- Hilfe: fuehrt eine Anweisung aus und gibt die Meldung zurueck (NULL = kein Fehler)
CREATE FUNCTION pg_temp.v114_fehler(p_sql text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE p_sql;
  RETURN NULL;
EXCEPTION WHEN others THEN
  RETURN SQLERRM;
END $$;

-- (a) Funktionen und Rechte
DO $$ BEGIN
  IF to_regprocedure('marketing._mandant_id_aus_name(text)') IS NULL
     OR to_regprocedure('marketing.pult_mandant_einrichten(text, text)') IS NULL
     OR to_regprocedure('marketing.pult_mandant_einrichten(text, text, text)') IS NULL THEN
    RAISE EXCEPTION 'verify_114: Funktionen fehlen'; END IF;
  IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
              WHERE n.nspname = 'marketing' AND p.prosecdef
                AND p.proname IN ('pult_mandant_einrichten', '_mandant_id_aus_name')) THEN
    RAISE EXCEPTION 'verify_114: kein SECURITY DEFINER'; END IF;
  -- PUBLIC darf die neue Form nicht ausfuehren
  IF EXISTS (SELECT 1 FROM pg_proc p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
              WHERE p.oid = 'marketing.pult_mandant_einrichten(text, text, text)'::regprocedure
                AND a.grantee = 0 AND a.privilege_type = 'EXECUTE') THEN
    RAISE EXCEPTION 'verify_114: PUBLIC darf pult_mandant_einrichten(text, text, text) ausfuehren'; END IF;
  -- jede Rolle, die die Form mit zwei Argumenten ausfuehren darf, darf es auch mit drei
  IF EXISTS (SELECT 1 FROM pg_proc p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
              WHERE p.oid = 'marketing.pult_mandant_einrichten(text, text)'::regprocedure
                AND a.grantee <> 0 AND a.privilege_type = 'EXECUTE'
                AND NOT has_function_privilege(a.grantee, 'marketing.pult_mandant_einrichten(text, text, text)',
                                               'EXECUTE')) THEN
    RAISE EXCEPTION 'verify_114: eine Rolle darf die Form mit zwei Argumenten, aber nicht die mit drei'; END IF;
END $$;

-- (b) id aus dem Namen: ohne Unterstrich
DO $$ DECLARE v text; BEGIN
  v := marketing._mandant_id_aus_name('Müller & Söhne GmbH');
  IF v IS DISTINCT FROM 'muellersoehnegmbh' THEN RAISE EXCEPTION 'verify_114: Müller & Söhne GmbH -> %', v; END IF;
  v := marketing._mandant_id_aus_name('3D-Druck');
  IF v IS DISTINCT FROM 'm3ddruck' THEN RAISE EXCEPTION 'verify_114: 3D-Druck -> %', v; END IF;
  v := marketing._mandant_id_aus_name('A');
  IF v IS DISTINCT FROM 'amarke' THEN RAISE EXCEPTION 'verify_114: A -> %', v; END IF;
  v := marketing._mandant_id_aus_name(repeat('Abc', 20));
  IF v IS DISTINCT FROM left(repeat('abc', 20), 31) THEN RAISE EXCEPTION 'verify_114: 60 Zeichen -> %', v; END IF;
  FOREACH v IN ARRAY ARRAY[marketing._mandant_id_aus_name('Müller & Söhne GmbH'),
                           marketing._mandant_id_aus_name('3D-Druck'), marketing._mandant_id_aus_name('A'),
                           marketing._mandant_id_aus_name(repeat('Abc', 20))] LOOP
    IF v !~ '^[a-z][a-z0-9]{1,30}$' THEN RAISE EXCEPTION 'verify_114: % passt nicht auf die Regel', v; END IF;
  END LOOP;
END $$;

-- (c) Kollision mit der Form mit zwei Argumenten: Ziffer ohne Unterstrich
DO $$ DECLARE r jsonb; BEGIN
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE id LIKE 'probe114%' OR name ILIKE 'Probe 114%') THEN
    RAISE EXCEPTION 'verify_114: Probe-Marken probe114* stehen schon da'; END IF;
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, einrichtung_stand,
                                   eingerichtet_von)
  VALUES ('probe114k', 'Probe 114 K Belegt', true, '{}', '{}', NULL, '{}', NULL);
  r := marketing.pult_mandant_einrichten('Probe 114 K', 'Probe');
  IF r IS DISTINCT FROM '{"id":"probe114k2","name":"Probe 114 K","fortgesetzt":false}'::jsonb THEN
    RAISE EXCEPTION 'verify_114: (c) Kollision gab %', r; END IF;
END $$;

-- (d) vorgegebene Kennung: anlegen, fortsetzen
DO $$ DECLARE r jsonb; m marketing.mandanten; BEGIN
  r := marketing.pult_mandant_einrichten('Probe 114 B', ' Probe ', 'probe114b');
  IF r IS DISTINCT FROM '{"id":"probe114b","name":"Probe 114 B","fortgesetzt":false}'::jsonb THEN
    RAISE EXCEPTION 'verify_114: (d) anlegen gab %', r; END IF;
  SELECT * INTO m FROM marketing.mandanten WHERE id = 'probe114b';
  IF m.aktiv OR m.einrichtung IS DISTINCT FROM 'laeuft' OR m.eingerichtet_von IS DISTINCT FROM 'Probe' THEN
    RAISE EXCEPTION 'verify_114: (d) neue Zeile falsch: %', row_to_json(m); END IF;
  r := marketing.pult_mandant_einrichten('Probe 114 B', 'Probe', 'probe114b');
  IF r IS DISTINCT FROM '{"id":"probe114b","name":"Probe 114 B","fortgesetzt":true}'::jsonb THEN
    RAISE EXCEPTION 'verify_114: (d) fortsetzen gab %', r; END IF;
  IF (SELECT count(*) FROM marketing.mandanten WHERE lower(name) = 'probe 114 b') <> 1 THEN
    RAISE EXCEPTION 'verify_114: (d) fortsetzen hat eine zweite Zeile angelegt'; END IF;
END $$;

-- (e) Ablehnungen der Form mit drei Argumenten
DO $$ DECLARE msg text; k text; BEGIN
  FOREACH k IN ARRAY ARRAY['probe114_b', 'Pb', 'p', '1probe', 'probe-114', repeat('p', 32)] LOOP
    msg := pg_temp.v114_fehler(format('SELECT marketing.pult_mandant_einrichten(%L, %L, %L)',
                                      'Probe 114 U', 'Probe', k));
    IF msg IS DISTINCT FROM 'Ungültige Kennung' THEN
      RAISE EXCEPTION 'verify_114: (e) Kennung % muss abgelehnt werden, war: %', k, msg; END IF;
  END LOOP;
  msg := pg_temp.v114_fehler('SELECT marketing.pult_mandant_einrichten(''Probe 114 U'', ''Probe'', NULL)');
  IF msg IS DISTINCT FROM 'Ungültige Kennung' THEN
    RAISE EXCEPTION 'verify_114: (e) Kennung NULL muss abgelehnt werden, war: %', msg; END IF;
  -- aktiv
  msg := pg_temp.v114_fehler('SELECT marketing.pult_mandant_einrichten(''Probe 114 K Belegt'', ''Probe'', ''probe114k'')');
  IF msg IS DISTINCT FROM 'Diese Marke ist schon eingerichtet' THEN
    RAISE EXCEPTION 'verify_114: (e) aktive Kennung, war: %', msg; END IF;
  -- inaktiv ohne Einrichtung (einrichtung NULL): abgeschaltet
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, einrichtung_stand,
                                   eingerichtet_von)
  VALUES ('probe114x', 'Probe 114 X', false, '{}', '{}', NULL, '{}', NULL);
  msg := pg_temp.v114_fehler('SELECT marketing.pult_mandant_einrichten(''Probe 114 Z'', ''Probe'', ''probe114x'')');
  IF msg IS DISTINCT FROM 'Diese Marke ist abgeschaltet' THEN
    RAISE EXCEPTION 'verify_114: (e) Kennung probe114x muss abgeschaltet melden, war: %', msg; END IF;
  -- Name einer anderen Marke (aktiv wie 086, inaktiv wie 086)
  msg := pg_temp.v114_fehler('SELECT marketing.pult_mandant_einrichten('' probe 114 k belegt '', ''Probe'', ''probe114n'')');
  IF msg IS DISTINCT FROM 'Diese Marke gibt es schon – bitte im normalen Marken-Chat weiterarbeiten' THEN
    RAISE EXCEPTION 'verify_114: (e) Name einer aktiven Marke, war: %', msg; END IF;
  msg := pg_temp.v114_fehler('SELECT marketing.pult_mandant_einrichten(''Probe 114 X'', ''Probe'', ''probe114n'')');
  IF msg IS DISTINCT FROM 'Eine inaktive Marke mit diesem Namen gibt es schon' THEN
    RAISE EXCEPTION 'verify_114: (e) Name einer inaktiven Marke, war: %', msg; END IF;
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe114n') THEN
    RAISE EXCEPTION 'verify_114: (e) abgelehnt und trotzdem angelegt'; END IF;
END $$;

-- (f) abgebrochene Einrichtung mit dieser Kennung: fortsetzen wie 086
DO $$ DECLARE r jsonb; BEGIN
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, einrichtung_stand,
                                   eingerichtet_von)
  VALUES ('probe114y', 'Probe 114 Y', false, '{}', '{}', 'abgebrochen', '{}', 'Probe');
  r := marketing.pult_mandant_einrichten('Probe 114 Y', 'Probe', 'probe114y');
  IF r IS DISTINCT FROM '{"id":"probe114y","name":"Probe 114 Y","fortgesetzt":true}'::jsonb THEN
    RAISE EXCEPTION 'verify_114: (f) abgebrochen fortsetzen gab %', r; END IF;
  IF (SELECT einrichtung FROM marketing.mandanten WHERE id = 'probe114y') IS DISTINCT FROM 'laeuft'
     OR (SELECT count(*) FROM marketing.mandanten WHERE lower(name) = 'probe 114 y') <> 1 THEN
    RAISE EXCEPTION 'verify_114: (f) nach dem Fortsetzen muss genau eine Zeile mit einrichtung laeuft stehen'; END IF;
END $$;

DO $$ BEGIN RAISE NOTICE 'verify_114 ok'; END $$;

ROLLBACK;
