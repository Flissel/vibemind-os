-- Nur fuer den Nachweis (workers/kurzform_nachweis.py), am Ende von KETTE: Stummel fuer das, was die Routen der
-- Werkbank auf dem Betrieb lesen, die Kette (Unterbau + 096..120) aber nicht anlegt. Keine Funktion, keine Rechte,
-- keine Daten; laeuft nie gegen eine echte Datenbank.
--
-- /api/werkbank/arbeiter/arbeit liest je Werk die Markenstimme der Firma (marken_spiegel.profil->'werte'->>'stimme');
-- unterbau_117 legt marken_spiegel nur mit der Spalte mandant an.
ALTER TABLE marketing.marken_spiegel ADD COLUMN IF NOT EXISTS profil jsonb;

-- Clip- und Video-Upload (.../datei/{name}/abschliessen) ordnet die Datei der Firma zu: INSERT ... ON CONFLICT
-- (dateiname) in marketing.medien_mandant (Spalten wie 062). unterbau_117 legt die Tabelle nur mit mandant an.
ALTER TABLE marketing.medien_mandant ADD COLUMN IF NOT EXISTS dateiname text;
ALTER TABLE marketing.medien_mandant ADD COLUMN IF NOT EXISTS geaendert_am timestamptz NOT NULL DEFAULT now();
CREATE UNIQUE INDEX IF NOT EXISTS nachweis_medien_mandant_dateiname ON marketing.medien_mandant (dateiname);
