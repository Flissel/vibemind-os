-- Rueckweg fuer 123_verteiler_einmal.sql. Eine Transaktion, wiederholbar.
-- Nimmt den Index weg; die Versandauftraege bleiben. Danach gilt wieder nur die Pruefung "schon da" der API.
BEGIN;

DROP INDEX IF EXISTS marketing.versandauftraege_verteiler_einmal;

COMMIT;
