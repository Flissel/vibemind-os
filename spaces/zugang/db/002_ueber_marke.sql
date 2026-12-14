-- ============================================================================
-- Schema `zugang`, Ergaenzung 002: uebergeordnete Organisation und Marken
-- ============================================================================
-- Jede Organisation ist entweder die eine uebergeordnete (art 'ueber') oder eine
-- Marke (art 'marke'). Es gibt hoechstens eine uebergeordnete; ein eindeutiger
-- Teilindex sorgt dafuer. Der Kurzname einer Marke ist strenger als der alte
-- (weder '-' noch '_', hoechstens 31 Zeichen); fuer die uebergeordnete gilt die
-- Regel aus 001 weiter.
--
-- `ueber_mitarbeit` gehoert zur Marke: Steht er auf true, duerfen Mitglieder der
-- uebergeordneten Organisation in der Marke mitarbeiten. Neue Marken starten
-- mit true.
--
-- Vorher pruefen: Bestehende Zeilen werden zu Marken (Vorgabe 'marke'). Hat eine
-- davon einen Kurznamen mit '-' oder '_', scheitert die Pruefung unten und die
-- ganze Transaktion faellt zurueck.
--
-- Rechte: Die Tabelle besteht schon, die Rechte aus 001 gelten fuer die neuen
-- Spalten mit. Rueckweg-Datei: rueckweg/002_ueber_marke_zurueck.sql
-- ============================================================================

BEGIN;

ALTER TABLE zugang.organisation
    ADD COLUMN art text NOT NULL DEFAULT 'marke' CHECK (art IN ('ueber', 'marke'));

ALTER TABLE zugang.organisation
    ADD COLUMN ueber_mitarbeit boolean NOT NULL DEFAULT true;

CREATE UNIQUE INDEX organisation_eine_ueber ON zugang.organisation ((art)) WHERE art = 'ueber';

ALTER TABLE zugang.organisation
    ADD CONSTRAINT organisation_marke_kurzname
    CHECK (art = 'ueber' OR kurzname ~ '^[a-z][a-z0-9]{1,30}$');

COMMIT;
