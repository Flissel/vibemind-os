-- verify_120: Bildauftraege (video_motive), Herkunft des Tons, die zwei Trigger und die zwoelf Funktionen (zehn
-- aufrufbare, zwei Trigger-Funktionen) aus 120. Klammert sich selbst in BEGIN ... ROLLBACK und liest nur. Ueber scripts/migration_probe (120 + verify_120) laeuft alles in einer
-- Transaktion mit ROLLBACK.
BEGIN;

-- 120.1: die Tabelle mit allen Spalten, Typen, Leer erlaubt und Vorgaben
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT * FROM (VALUES
      ('id', 'uuid', 'NO', 'gen_random_uuid()'),
      ('auftrag', 'uuid', 'NO', NULL),
      ('abschnitt', 'int4', 'NO', NULL),
      ('bild', 'int4', 'NO', NULL),
      ('motiv', 'text', 'NO', NULL),
      ('stand', 'text', 'NO', '''offen''::text'),
      ('fassung', 'int4', 'NO', '1'),
      ('versuche', 'int4', 'NO', '0'),
      ('vergeben_bis', 'timestamptz', 'YES', NULL),
      ('datei', 'text', 'YES', NULL),
      ('fehler', 'text', 'YES', NULL),
      ('erledigt', 'bool', 'NO', 'false'),
      ('angelegt', 'timestamptz', 'NO', 'now()'),
      ('geaendert', 'timestamptz', 'NO', 'now()')) v(spalte, typ, leer, vorgabe) LOOP
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'marketing' AND table_name = 'video_motive' AND column_name = c.spalte
                      AND udt_name = c.typ AND is_nullable = c.leer
                      AND column_default IS NOT DISTINCT FROM c.vorgabe) THEN
      RAISE EXCEPTION 'verify_120: (1) video_motive.% fehlt oder falsch', c.spalte; END IF;
  END LOOP;
  IF (SELECT count(*) FROM information_schema.columns
       WHERE table_schema = 'marketing' AND table_name = 'video_motive') <> 14 THEN
    RAISE EXCEPTION 'verify_120: (1) video_motive hat andere Spalten'; END IF;
END $$;

-- 120.2: Schluessel, Fremdschluessel mit ON DELETE CASCADE, die Regeln
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                  WHERE conrelid = 'marketing.video_motive'::regclass AND contype = 'u'
                    AND pg_get_constraintdef(oid) = 'UNIQUE (auftrag, abschnitt, bild)') THEN
    RAISE EXCEPTION 'verify_120: (2) UNIQUE (auftrag, abschnitt, bild) fehlt'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                  WHERE conrelid = 'marketing.video_motive'::regclass AND contype = 'f'
                    AND confrelid = 'marketing.video_werke'::regclass AND confdeltype = 'c'
                    AND pg_get_constraintdef(oid) LIKE 'FOREIGN KEY (auftrag) REFERENCES marketing.video_werke(auftrag) %')
  THEN
    RAISE EXCEPTION 'verify_120: (2) Fremdschluessel auf video_werke (confdeltype c) fehlt'; END IF;
  IF (SELECT array_agg(pg_get_constraintdef(oid) ORDER BY pg_get_constraintdef(oid)) FROM pg_constraint
       WHERE conrelid = 'marketing.video_motive'::regclass AND contype = 'c')
     IS DISTINCT FROM ARRAY[
       'CHECK (((abschnitt >= 1) AND (abschnitt <= 99)))',
       'CHECK (((bild >= 0) AND (bild <= 9)))',
       'CHECK (((length(btrim(motiv)) >= 1) AND (length(btrim(motiv)) <= 600)))',
       'CHECK ((stand = ANY (ARRAY[''offen''::text, ''in_arbeit''::text, ''fertig''::text, ''gescheitert''::text])))'] THEN
    RAISE EXCEPTION 'verify_120: (2) Regeln an video_motive fehlen oder falsch'; END IF;
END $$;

-- 120.3: Herkunft des Tons
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'marketing' AND table_name = 'video_szenen'
                    AND column_name = 'ton_aus_variante' AND udt_name = 'int4' AND is_nullable = 'YES'
                    AND column_default IS NULL) THEN
    RAISE EXCEPTION 'verify_120: (3) video_szenen.ton_aus_variante fehlt oder falsch'; END IF;
END $$;

-- 120.4: die zwei Trigger. tgtype-Bits: 1 je Zeile, 2 davor, 8 beim Loeschen, 16 beim Aendern.
-- video_werke_motive_mit: nach dem Loeschen, je Zeile (9), feuert auch im replica-Modus (tgenabled 'A').
-- video_szenen_ton_herkunft_weg: vor dem Aendern, je Zeile (19), mit Bedingung, wie gewohnt an (tgenabled 'O').
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger
                  WHERE tgrelid = 'marketing.video_werke'::regclass AND tgname = 'video_werke_motive_mit'
                    AND tgfoid = to_regprocedure('marketing._video_motive_mit_werk()')
                    AND tgtype = 9 AND tgenabled = 'A' AND tgqual IS NULL) THEN
    RAISE EXCEPTION 'verify_120: (4) Trigger video_werke_motive_mit fehlt, falsch oder feuert nicht immer'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger
                  WHERE tgrelid = 'marketing.video_szenen'::regclass AND tgname = 'video_szenen_ton_herkunft_weg'
                    AND tgfoid = to_regprocedure('marketing._video_szene_ton_herkunft_weg()')
                    AND tgtype = 19 AND tgenabled = 'O' AND tgqual IS NOT NULL) THEN
    RAISE EXCEPTION 'verify_120: (4) Trigger video_szenen_ton_herkunft_weg fehlt oder falsch'; END IF;
END $$;

-- 120.5: die Funktionen mit genau diesen Signaturen und Rueckgaben, ohne SECURITY DEFINER; zu fuer public, anon,
-- authenticated und sales_app (offen fuer den Besitzer und, ueber die Vorgaberechte aus 003, fuer service_role).
-- Die Tabelle ist fuer dieselben Rollen zu.
DO $$
DECLARE
  f record;
  r text;
BEGIN
  FOR f IN SELECT * FROM (VALUES
      ('marketing.video_motive_anlegen(uuid, jsonb)', 'integer'),
      ('marketing.video_motive(uuid)', 'jsonb'),
      ('marketing.video_motiv_naechster(interval)', 'jsonb'),
      ('marketing.video_motiv_verlaengern(uuid, interval)', 'boolean'),
      ('marketing.video_motiv_fertig(uuid, text)', 'boolean'),
      ('marketing.video_motiv_fehler(uuid, text)', 'boolean'),
      ('marketing.video_motiv_neu(uuid, int, int)', 'boolean'),
      ('marketing.video_motive_erledigt(uuid, uuid[])', 'integer'),
      ('marketing.video_motive_abschliessen(uuid)', 'integer'),
      ('marketing.video_reel_bild_einsetzen(uuid, jsonb, uuid[])', 'boolean'),
      ('marketing._video_motive_mit_werk()', 'trigger'),
      ('marketing._video_szene_ton_herkunft_weg()', 'trigger')) v(sig, rueck) LOOP
    IF (SELECT prorettype::regtype::text FROM pg_proc WHERE oid = to_regprocedure(f.sig) AND NOT prosecdef)
       IS DISTINCT FROM f.rueck THEN
      RAISE EXCEPTION 'verify_120: (5) % fehlt oder falsch', f.sig; END IF;
    FOREACH r IN ARRAY ARRAY['public', 'anon', 'authenticated', 'sales_app'] LOOP
      IF has_function_privilege(r, f.sig, 'EXECUTE') THEN
        RAISE EXCEPTION 'verify_120: (5) % darf % ausfuehren', r, f.sig; END IF;
    END LOOP;
  END LOOP;
  -- kein einziges Recht an der Tabelle fuer PUBLIC (grantee 0) und die drei Rollen
  IF EXISTS (SELECT 1 FROM pg_class c CROSS JOIN LATERAL aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
              WHERE c.oid = 'marketing.video_motive'::regclass
                AND (a.grantee = 0 OR a.grantee IN (SELECT oid FROM pg_roles
                                                     WHERE rolname IN ('anon', 'authenticated', 'sales_app')))) THEN
    RAISE EXCEPTION 'verify_120: (5) video_motive ist fuer public, anon, authenticated oder sales_app offen'; END IF;
END $$;

DO $$ BEGIN
  RAISE NOTICE 'verify_120 ok';
END $$;

ROLLBACK;
