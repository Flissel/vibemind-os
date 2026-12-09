-- Unterbau NUR fuer den Test test_migration_103 auf einem leeren Wegwerf-Postgres. Keine Migration.
-- Enthaelt genau das, was 071 und 095 beim Einspielen voraussetzen (und was verify_103 einfuegt).
BEGIN;

CREATE SCHEMA IF NOT EXISTS marketing;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sales_app') THEN
    CREATE ROLE sales_app NOLOGIN;
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS marketing.mandanten (
    id        text PRIMARY KEY,
    name      text,
    aktiv     boolean,
    verteiler text[]
);

CREATE TABLE IF NOT EXISTS marketing.inhalte (
    id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    status text
);

-- Leere Huellen: 071 entzieht PUBLIC das Ausfuehren dieser Podcast-Funktionen (aus 069/070).
CREATE OR REPLACE FUNCTION marketing.ton_auftrag_anlegen(text, text, text, jsonb) RETURNS void
LANGUAGE sql AS $$ SELECT NULL::void $$;
CREATE OR REPLACE FUNCTION marketing.ton_naechster(interval) RETURNS void
LANGUAGE sql AS $$ SELECT NULL::void $$;
CREATE OR REPLACE FUNCTION marketing.ton_verlaengern(uuid, interval) RETURNS void
LANGUAGE sql AS $$ SELECT NULL::void $$;
CREATE OR REPLACE FUNCTION marketing.ton_abschliessen(uuid, text, numeric, text) RETURNS void
LANGUAGE sql AS $$ SELECT NULL::void $$;

COMMIT;
