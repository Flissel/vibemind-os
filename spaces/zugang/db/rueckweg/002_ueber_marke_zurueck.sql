-- Rueckweg zu 002_ueber_marke.sql: entfernt genau den Teilindex, die Pruefung des Marken-Kurznamens
-- und die zwei Spalten `ueber_mitarbeit` und `art` (die Pruefung der Art faellt mit ihrer Spalte).
-- Alle Organisationen bleiben bestehen, nur ihre Art und der Schalter der Mitarbeit gehen verloren.
-- Vorher den Dienst stoppen oder auf einen Stand vor 002 zuruecksetzen: Der neue Stand liest beide Spalten.

BEGIN;

DROP INDEX zugang.organisation_eine_ueber;
ALTER TABLE zugang.organisation DROP CONSTRAINT organisation_marke_kurzname;
ALTER TABLE zugang.organisation DROP COLUMN ueber_mitarbeit;
ALTER TABLE zugang.organisation DROP COLUMN art;

COMMIT;
