-- Rueckweg zu 119_video_kurzform.sql: nimmt Kennzeichen, Format, Vorgabe und video_kurzform_setzen ganz zurueck.
-- Erst API und Arbeiter zuruecksetzen, dann dieses Skript: sonst scheitern deren Aufrufe danach.
-- Reels verlieren Kennzeichen, Format und Vorgabe; ihre Szenen bleiben und liefen danach quer. Texte, Bilder,
-- Fassungen und Vorschlaege bleiben, wie sie sind.
-- Wiederholbar, auch ohne 119 davor. Danach ist 119 wieder einspielbar (vorhandene Werke sind dann wieder 'lang').
-- Liegt 120 schon vor, zuerst deren Rueckweg.
-- Sperren bis COMMIT: ACCESS EXCLUSIVE auf marketing.video_szenen und marketing.video_werke (auch Lesen wartet).
--   Laeuft die Sperrfrist ab, bleibt nichts halb, und das Skript laesst sich wiederholen.
BEGIN;
SET LOCAL lock_timeout = '5s';

DROP FUNCTION IF EXISTS marketing.video_kurzform_setzen(uuid, jsonb, jsonb);
-- die Regeln fallen mit ihren Spalten
ALTER TABLE marketing.video_szenen DROP COLUMN IF EXISTS vorgabe;
ALTER TABLE marketing.video_szenen DROP COLUMN IF EXISTS format;
ALTER TABLE marketing.video_werke DROP COLUMN IF EXISTS form;

COMMIT;
