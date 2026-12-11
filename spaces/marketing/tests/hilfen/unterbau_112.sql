-- Unterbau NUR fuer den Test test_migration_112 auf einem leeren Wegwerf-Postgres. Keine Migration.
-- Enthaelt genau das, was 096, 098 bis 102, 106 und 112 beim Einspielen voraussetzen: das Schema marketing und die
-- Rollen, denen 096 Rechte gibt (sales_app) und denen 099/102 Rechte entziehen (anon, authenticated).
BEGIN;

CREATE SCHEMA IF NOT EXISTS marketing;

DO $$ DECLARE r text; BEGIN
  FOREACH r IN ARRAY ARRAY['sales_app', 'anon', 'authenticated'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN', r);
    END IF;
  END LOOP;
END $$;

COMMIT;
