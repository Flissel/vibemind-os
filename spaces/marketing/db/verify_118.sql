-- verify_118: Fassungen, Ton-Vermerk, Eintragen und Anwenden (118). Klammert sich selbst in BEGIN ... ROLLBACK und
-- liest nur. Ueber scripts/migration_probe (118 + verify_118) laeuft alles in einer Transaktion mit ROLLBACK.
BEGIN;

-- 118.1: Tabelle (Spalten, Regel je Szene/Fassung/Variante, kein Fremdschluessel) und Spalte
DO $$ BEGIN
  IF (SELECT string_agg(column_name || ' ' || udt_name || CASE is_nullable WHEN 'NO' THEN '!' ELSE '' END, ', '
                        ORDER BY ordinal_position)
        FROM information_schema.columns WHERE table_schema = 'marketing' AND table_name = 'video_szenen_fassungen')
     IS DISTINCT FROM 'id uuid!, auftrag uuid!, szene uuid!, nr int4!, gliederung_fassung int4, fassung int4!, '
                      'variante int4!, sprechtext text, bildart text, bild jsonb, wunsch text, herkunft text!, '
                      'zeit timestamptz!, abgenommen_am timestamptz' THEN
    RAISE EXCEPTION 'verify_118: (1) Tabelle video_szenen_fassungen fehlt oder hat andere Spalten'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'marketing.video_szenen_fassungen'::regclass
                    AND contype = 'u' AND pg_get_constraintdef(oid) = 'UNIQUE (szene, fassung, variante)') THEN
    RAISE EXCEPTION 'verify_118: (1) UNIQUE (szene, fassung, variante) fehlt'; END IF;
  IF EXISTS (SELECT 1 FROM pg_constraint
              WHERE conrelid = 'marketing.video_szenen_fassungen'::regclass AND contype = 'f') THEN
    RAISE EXCEPTION 'verify_118: (1) Fremdschluessel an den Fassungen: der Trigger sperrte das Werk mit'; END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'marketing' AND table_name = 'video_szenen' AND column_name = 'ton_vorgemerkt'
                    AND data_type = 'boolean' AND is_nullable = 'NO' AND column_default = 'false') THEN
    RAISE EXCEPTION 'verify_118: (1) video_szenen.ton_vorgemerkt fehlt oder falsch'; END IF;
END $$;

-- 118.2: Trigger an video_szenen, beide eingeschaltet
DO $$
DECLARE t record;
BEGIN
  FOR t IN SELECT * FROM (VALUES
      ('video_szenen_fassung', 'AFTER UPDATE', 'marketing._video_szene_fassung_merken()'),
      ('video_szenen_ton_weg', 'BEFORE UPDATE', 'marketing._video_szene_ton_weg()')) v(name, wann, funktion) LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_trigger
                    WHERE tgrelid = 'marketing.video_szenen'::regclass AND tgname = t.name AND tgenabled = 'O'
                      AND tgfoid = to_regprocedure(t.funktion)
                      AND strpos(pg_get_triggerdef(oid), ' ' || t.wann || ' ON ') > 0) THEN
      RAISE EXCEPTION 'verify_118: (2) Trigger % fehlt oder falsch', t.name; END IF;
  END LOOP;
END $$;

-- 118.3: Funktionen mit Rueckgabetyp; Funktionen und Tabelle zu fuer public, anon, authenticated und sales_app. Offen
-- bleiben sie fuer den Besitzer und, ueber die Vorgaberechte aus 003, fuer service_role (wie 102 und 117).
DO $$
DECLARE f record; r text;
BEGIN
  FOR f IN SELECT * FROM (VALUES
      ('marketing.video_wuensche_eintragen(uuid, int[], text, boolean, text)', 'jsonb'),
      ('marketing.video_ton_vormerken(uuid, int[], boolean)', 'jsonb'),
      ('marketing.video_vorgemerkt(uuid)', 'jsonb'),
      ('marketing._video_ganz_sperren(uuid)', 'text'),
      ('marketing.video_vorgemerkt_anwenden(uuid, text)', 'jsonb'),
      ('marketing.video_verbessern_gesehen(uuid, jsonb)', 'jsonb'),
      ('marketing.video_fassungen(uuid)', 'jsonb'),
      ('marketing.video_abnahme_merken(uuid)', 'integer'),
      ('marketing._video_szene_fassung_merken()', 'trigger'),
      ('marketing._video_szene_ton_weg()', 'trigger')) v(sig, rueck) LOOP
    IF (SELECT prorettype::regtype::text FROM pg_proc WHERE oid = to_regprocedure(f.sig)) IS DISTINCT FROM f.rueck THEN
      RAISE EXCEPTION 'verify_118: (3) % fehlt oder gibt nicht % zurueck', f.sig, f.rueck; END IF;
    FOREACH r IN ARRAY ARRAY['public', 'anon', 'authenticated', 'sales_app'] LOOP
      IF has_function_privilege(r, f.sig, 'EXECUTE') THEN
        RAISE EXCEPTION 'verify_118: (3) % darf % ausfuehren', r, f.sig; END IF;
    END LOOP;
  END LOOP;
  FOREACH r IN ARRAY ARRAY['public', 'anon', 'authenticated', 'sales_app'] LOOP
    IF has_table_privilege(r, 'marketing.video_szenen_fassungen', 'SELECT, INSERT, UPDATE, DELETE') THEN
      RAISE EXCEPTION 'verify_118: (3) % darf die Fassungen lesen oder schreiben', r; END IF;
  END LOOP;
  IF strpos(pg_get_functiondef('marketing.pult_mandant_loeschen(text, text, text)'::regprocedure),
            'DELETE FROM marketing.video_szenen_fassungen') = 0 THEN
    RAISE EXCEPTION 'verify_118: (3) pult_mandant_loeschen laesst die Fassungen stehen'; END IF;
END $$;

-- 118.4: jede Szene mit Text hat mindestens eine Fassung (Anfangsbestand, danach der Trigger)
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM marketing.video_szenen s
              WHERE btrim(s.sprechtext, E' \t\r\n') <> ''
                AND NOT EXISTS (SELECT 1 FROM marketing.video_szenen_fassungen f WHERE f.szene = s.id)) THEN
    RAISE EXCEPTION 'verify_118: (4) eine Szene mit Text hat keine Fassung'; END IF;
END $$;

DO $$ BEGIN
  RAISE NOTICE 'verify_118 ok';
END $$;

ROLLBACK;
