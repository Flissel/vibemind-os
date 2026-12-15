-- Unterbau NUR fuer den Test test_migration_113 auf einem leeren Wegwerf-Postgres, nach unterbau_110. Keine Migration.
-- unterbau_110 legt marketing.marken_spiegel nur mit der Spalte mandant an (pult_mandant_loeschen braucht nicht mehr).
-- 113 schreibt per Upsert (ON CONFLICT (mandant)) hinein, und die echte Tabelle hat Schluessel und Spalten aus 064/066.
-- Diese Datei bringt die Tabelle in genau diese Gestalt: Primaerschluessel, Fremdschluessel auf mandanten, die Spalten
-- aus 064 (stand, gespiegelt_am, fehler, hinweise) und 066 (profil) mit ihren Vorgaben.
BEGIN;

ALTER TABLE marketing.marken_spiegel ALTER COLUMN mandant SET NOT NULL;
ALTER TABLE marketing.marken_spiegel ADD PRIMARY KEY (mandant);
ALTER TABLE marketing.marken_spiegel ADD FOREIGN KEY (mandant) REFERENCES marketing.mandanten(id);
ALTER TABLE marketing.marken_spiegel ADD COLUMN IF NOT EXISTS stand text NOT NULL DEFAULT '';
ALTER TABLE marketing.marken_spiegel ADD COLUMN IF NOT EXISTS gespiegelt_am timestamptz;
ALTER TABLE marketing.marken_spiegel ADD COLUMN IF NOT EXISTS fehler text;
ALTER TABLE marketing.marken_spiegel ADD COLUMN IF NOT EXISTS hinweise jsonb NOT NULL DEFAULT '[]'::jsonb
  CHECK (jsonb_typeof(hinweise) = 'array');
ALTER TABLE marketing.marken_spiegel ADD COLUMN IF NOT EXISTS profil jsonb;

COMMIT;
