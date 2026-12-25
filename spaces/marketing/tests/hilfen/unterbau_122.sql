-- Unterbau NUR fuer test_migration_122 auf einem leeren Wegwerf-Postgres. Keine Migration.
-- Rollen und Erweiterungen, die die echte Datenbank mitbringt und die Kette 001 bis 121 voraussetzt.
DO $$ DECLARE r text; BEGIN
  FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role', 'sales_app', 'authenticator'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN', r);
    END IF;
  END LOOP;
END $$;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;
