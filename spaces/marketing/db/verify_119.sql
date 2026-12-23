-- verify_119: Kennzeichen, Format, Vorgabe und video_kurzform_setzen (119). Klammert sich selbst in BEGIN ... ROLLBACK
-- und liest nur. Ueber scripts/migration_probe (119 + verify_119) laeuft alles in einer Transaktion mit ROLLBACK.
BEGIN;

-- 119.1: die drei Spalten mit Typ, Leer erlaubt, Vorgabe und Regel
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT * FROM (VALUES
      ('video_werke', 'form', 'text', 'NO', '''lang''::text', 'video_werke_form_check',
       'CHECK ((form = ANY (ARRAY[''lang''::text, ''kurz''::text])))'),
      ('video_szenen', 'format', 'text', 'YES', NULL, 'video_szenen_format_check',
       'CHECK ((format = ''hoch''::text))'),
      ('video_szenen', 'vorgabe', 'jsonb', 'YES', NULL, 'video_szenen_vorgabe_check',
       'CHECK ((jsonb_typeof(vorgabe) = ''array''::text))')) v(tabelle, spalte, typ, leer, vorgabe, regel, def) LOOP
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'marketing' AND table_name = c.tabelle AND column_name = c.spalte
                      AND udt_name = c.typ AND is_nullable = c.leer
                      AND column_default IS NOT DISTINCT FROM c.vorgabe) THEN
      RAISE EXCEPTION 'verify_119: (1) %.% fehlt oder falsch', c.tabelle, c.spalte; END IF;
    IF (SELECT pg_get_constraintdef(k.oid) FROM pg_constraint k
         WHERE k.conrelid = to_regclass('marketing.' || c.tabelle) AND k.conname = c.regel AND k.contype = 'c')
       IS DISTINCT FROM c.def THEN
      RAISE EXCEPTION 'verify_119: (1) Regel % fehlt oder falsch', c.regel; END IF;
  END LOOP;
END $$;

-- 119.2: die Funktion mit genau dieser Signatur und int als Rueckgabe, ohne SECURITY DEFINER; zu fuer public, anon,
-- authenticated und sales_app. Offen bleibt sie fuer den Besitzer und, ueber die Vorgaberechte aus 003, fuer
-- service_role (wie 118).
DO $$
DECLARE r text;
BEGIN
  IF (SELECT prorettype::regtype::text FROM pg_proc
       WHERE oid = to_regprocedure('marketing.video_kurzform_setzen(uuid, jsonb, jsonb)') AND NOT prosecdef)
     IS DISTINCT FROM 'integer' THEN
    RAISE EXCEPTION 'verify_119: (2) marketing.video_kurzform_setzen(uuid, jsonb, jsonb) fehlt oder falsch'; END IF;
  FOREACH r IN ARRAY ARRAY['public', 'anon', 'authenticated', 'sales_app'] LOOP
    IF has_function_privilege(r, 'marketing.video_kurzform_setzen(uuid, jsonb, jsonb)', 'EXECUTE') THEN
      RAISE EXCEPTION 'verify_119: (2) % darf video_kurzform_setzen ausfuehren', r; END IF;
  END LOOP;
END $$;

DO $$ BEGIN
  RAISE NOTICE 'verify_119 ok';
END $$;

ROLLBACK;
