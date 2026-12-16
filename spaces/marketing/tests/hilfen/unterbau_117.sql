-- Unterbau NUR fuer den Test test_migration_117 auf einem leeren Wegwerf-Postgres. Keine Migration.
-- Laeuft nach unterbau_112 und vor der Kette 096 bis 116. Enthaelt, was 117 und verify_117 darueber hinaus
-- voraussetzen: marketing.mandanten (Fremdschluessel der neuen Tabellen, Spalten wie unterbau_110) und jede Tabelle,
-- die pult_mandant_loeschen (Rumpf aus 110) anfasst und die die Kette nicht anlegt. auftrag.auftraege und die Tabellen
-- der Video-Werkbank kommen echt aus 096, 099 und 102. Keine Regeln, keine Vorgaben ausser den Schluesseln.
BEGIN;

CREATE SCHEMA IF NOT EXISTS marketing;

-- Firmen (Spalten wie unterbau_110; aktiv und verteiler wie 050)
CREATE TABLE IF NOT EXISTS marketing.mandanten (
    id                text PRIMARY KEY,
    name              text,
    aktiv             boolean NOT NULL DEFAULT false,
    verteiler         text[] NOT NULL DEFAULT '{}',
    pflichtteil       jsonb NOT NULL DEFAULT '{}'::jsonb,
    einrichtung       text,
    einrichtung_stand jsonb NOT NULL DEFAULT '{}'::jsonb,
    eingerichtet_von  text
);

-- Inhalte und ihre Kinder
CREATE TABLE IF NOT EXISTS marketing.inhalte (
    id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mandant text
);
CREATE TABLE IF NOT EXISTS marketing.seite_mailfassungen (inhalt uuid);
CREATE TABLE IF NOT EXISTS marketing.inhalt_fassungen (inhalt uuid);
CREATE TABLE IF NOT EXISTS marketing.rueckmeldungen (inhalt uuid);
CREATE TABLE IF NOT EXISTS marketing.bild_auftraege (inhalt uuid, status text);
CREATE TABLE IF NOT EXISTS marketing.chat_auftraege (inhalt uuid, status text);
CREATE TABLE IF NOT EXISTS marketing.kampagnen_plan (mandant text, inhalt uuid);
CREATE TABLE IF NOT EXISTS marketing.kampagnen (mandant text);

-- Vorlagen
CREATE TABLE IF NOT EXISTS marketing.layout_vorlagen (name text, mandant text);
CREATE TABLE IF NOT EXISTS marketing.layout_fassungen (layout text);
CREATE TABLE IF NOT EXISTS marketing.newsletter_vorlagen (name text, mandant text);
CREATE TABLE IF NOT EXISTS marketing.newsletter_vorlagen_fassungen (vorlage text);

-- Marke
CREATE TABLE IF NOT EXISTS marketing.marken_vorschlaege (mandant text);
CREATE TABLE IF NOT EXISTS marketing.marken_auftraege (mandant text, status text);
CREATE TABLE IF NOT EXISTS marketing.marken_spiegel (mandant text);
CREATE TABLE IF NOT EXISTS marketing.marken_unterlagen (mandant text);

-- Ton, Reels, Medien
CREATE TABLE IF NOT EXISTS marketing.ton_auftraege (mandant text, status text);
CREATE TABLE IF NOT EXISTS marketing.video_auftraege (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mandant    text,
    status     text,
    vorgaenger uuid
);
CREATE TABLE IF NOT EXISTS marketing.reel_bilder (video_auftrag uuid);
CREATE TABLE IF NOT EXISTS marketing.medien_mandant (mandant text);

-- Chat (107, 110)
CREATE TABLE IF NOT EXISTS marketing.chat_bitten (mandant text, status text);
CREATE TABLE IF NOT EXISTS marketing.chat_merkzettel (mandant text);

COMMIT;
