-- Unterbau NUR fuer den Test test_migration_110 auf einem leeren Wegwerf-Postgres. Keine Migration.
-- Enthaelt genau das, was 107, 108 und 110 beim Einspielen und verify_110 beim Laufen voraussetzen: leere Tabellen
-- mit den Spalten, die diese Dateien nennen (gesammelt per grep), dazu jede Tabelle, die pult_mandant_loeschen
-- (Rumpf aus 104/107/108) anfasst. Keine Regeln, keine Vorgaben ausser den Schluesseln, die 107/108/110 brauchen.
BEGIN;

CREATE SCHEMA IF NOT EXISTS marketing;
CREATE SCHEMA IF NOT EXISTS auftrag;

-- Firmen (Fremdschluessel aus 107, 108, 110; Spalten aus verify_107/verify_108/verify_110 und 108)
CREATE TABLE IF NOT EXISTS marketing.mandanten (
    id                text PRIMARY KEY,
    name              text,
    aktiv             boolean,
    verteiler         text[],
    pflichtteil       jsonb,
    einrichtung       text,
    einrichtung_stand jsonb,
    eingerichtet_von  text
);

-- Auftragsbuch (pult_mandant_loeschen: sperren, pruefen, schliessen)
CREATE TABLE IF NOT EXISTS auftrag.auftraege (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mandant      text,
    an           text,
    stand        text,
    fehler       text,
    vergeben_bis timestamptz,
    geaendert    timestamptz,
    verlauf      jsonb[]
);

-- Inhalte und ihre Kinder
CREATE TABLE IF NOT EXISTS marketing.inhalte (
    id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mandant text,
    art     text,
    titel   text,
    status  text
);
CREATE TABLE IF NOT EXISTS marketing.seite_mailfassungen (inhalt uuid);
CREATE TABLE IF NOT EXISTS marketing.inhalt_fassungen (inhalt uuid, fassung int);
CREATE TABLE IF NOT EXISTS marketing.rueckmeldungen (inhalt uuid);
CREATE TABLE IF NOT EXISTS marketing.bild_auftraege (inhalt uuid, status text);
CREATE TABLE IF NOT EXISTS marketing.chat_auftraege (
    id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    inhalt uuid,
    art    text,
    status text
);
CREATE TABLE IF NOT EXISTS marketing.kampagnen_plan (mandant text, inhalt uuid);
CREATE TABLE IF NOT EXISTS marketing.kampagnen (mandant text);

-- Vorlagen
CREATE TABLE IF NOT EXISTS marketing.layout_vorlagen (name text, mandant text);
CREATE TABLE IF NOT EXISTS marketing.layout_fassungen (layout text);
CREATE TABLE IF NOT EXISTS marketing.newsletter_vorlagen (name text, mandant text);
CREATE TABLE IF NOT EXISTS marketing.newsletter_vorlagen_fassungen (vorlage text);

-- Marke
CREATE TABLE IF NOT EXISTS marketing.marken_vorschlaege (mandant text);
CREATE TABLE IF NOT EXISTS marketing.marken_auftraege (
    id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mandant text,
    art     text,
    status  text
);
CREATE TABLE IF NOT EXISTS marketing.marken_spiegel (mandant text);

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

-- Video-Werkbank
CREATE TABLE IF NOT EXISTS marketing.video_werke (auftrag uuid, mandant text);
CREATE TABLE IF NOT EXISTS marketing.video_szenen (auftrag uuid, vergeben_bis timestamptz);
CREATE TABLE IF NOT EXISTS marketing.video_vorschlaege (auftrag uuid);
CREATE TABLE IF NOT EXISTS marketing.video_hf_clips (auftrag uuid, vergeben_bis timestamptz, stand text);

COMMIT;
