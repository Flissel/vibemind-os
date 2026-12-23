-- Rueckweg zu 120_video_motive.sql: nimmt die Bildauftraege (Tabelle video_motive mit allen Zeilen), die Herkunft des
-- Tons (video_szenen.ton_aus_variante samt ihrem Trigger), den Trigger an video_werke und die Funktionen aus 120
-- ganz zurueck.
-- Erst Bild-Arbeiter, Werkbank-Arbeiter und API zuruecksetzen, dann dieses Skript: sonst scheitern deren Aufrufe
-- danach.
-- Die Dateien unter _motive/ am Server und die Ordner auftrag und ton am Rechner der Werkbank bleiben liegen; das
-- Skript loescht keine Datei. Eingesetzte Bilder bleiben in den Szenen, wie sie sind; eine Szene, die nach dem
-- Einsetzen noch auf ihr Rendern wartet, bekommt danach neuen Ton.
-- Wiederholbar, auch ohne 120 davor. Danach ist 120 wieder einspielbar (ohne die alten Bildauftraege).
-- Sperren bis COMMIT (gemessen: test_sperren_rueckweg_wie_im_kopf): ACCESS EXCLUSIVE (auch Lesen wartet) auf
--   marketing.video_werke (der Trigger und der Fremdschluessel fallen) und auf marketing.video_szenen (der Trigger
--   und DROP COLUMN; der Trigger zuerst, seine Bedingung haengt an der Spalte).
--   Laeuft die Sperrfrist ab, bleibt nichts halb, und das Skript laesst sich wiederholen.
BEGIN;
SET LOCAL lock_timeout = '5s';

DROP FUNCTION IF EXISTS marketing.video_motive_anlegen(uuid, jsonb);
DROP FUNCTION IF EXISTS marketing.video_motive(uuid);
DROP FUNCTION IF EXISTS marketing.video_motiv_naechster(interval);
DROP FUNCTION IF EXISTS marketing.video_motiv_verlaengern(uuid, interval);
DROP FUNCTION IF EXISTS marketing.video_motiv_fertig(uuid, text);
DROP FUNCTION IF EXISTS marketing.video_motiv_fehler(uuid, text);
DROP FUNCTION IF EXISTS marketing.video_motiv_neu(uuid, int, int);
DROP FUNCTION IF EXISTS marketing.video_motive_erledigt(uuid, uuid[]);
DROP FUNCTION IF EXISTS marketing.video_motive_abschliessen(uuid);
DROP FUNCTION IF EXISTS marketing.video_reel_bild_einsetzen(uuid, jsonb, uuid[]);
DROP TRIGGER IF EXISTS video_werke_motive_mit ON marketing.video_werke;
DROP FUNCTION IF EXISTS marketing._video_motive_mit_werk();
DROP TRIGGER IF EXISTS video_szenen_ton_herkunft_weg ON marketing.video_szenen;
DROP FUNCTION IF EXISTS marketing._video_szene_ton_herkunft_weg();
-- Regeln und Fremdschluessel fallen mit der Tabelle
DROP TABLE IF EXISTS marketing.video_motive;
ALTER TABLE marketing.video_szenen DROP COLUMN IF EXISTS ton_aus_variante;

COMMIT;
