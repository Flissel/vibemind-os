-- Rueckweg zu 001_zugang.sql: entfernt das Schema `zugang` samt aller Daten darin und die
-- Rolle des Dienstes. Fasst nichts ausserhalb davon an. Vorher den Dienst stoppen.
-- Achtung: Die Konten in der Supabase-Anmeldung bleiben bestehen; sie gehoeren nicht zu diesem Schema.

BEGIN;

DROP SCHEMA zugang CASCADE;
DROP ROLE IF EXISTS zugang_dienst;

COMMIT;
