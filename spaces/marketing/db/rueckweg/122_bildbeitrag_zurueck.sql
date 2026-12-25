-- Rueckweg fuer 122_bildbeitrag.sql. Eine Transaktion, wiederholbar.
-- Stellt den Stand vor 122 her: die Huelle aus 122 und verteiler_bildbeitrag_anlegen fallen weg, die Huelle aus
-- 080 (_pult_bild_einsetzen_vor122) heisst wieder pult_bild_einsetzen.
-- Schon angelegte Bildbeitraege (Inhalte art = 'post', ihre Fassungen und kampagnen_plan.inhalt) bleiben; sie zu
-- loeschen ist ein eigenes Wort des Betreibers. Ihre noch wartenden oder laufenden Bildauftraege werden verworfen:
-- ohne 122 koennte der Bild-Arbeiter sie nicht mehr einsetzen (pult_bloecke_speichern nimmt nur Newsletter).
BEGIN;

DROP FUNCTION IF EXISTS marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid);

DO $$ BEGIN
  IF to_regprocedure('marketing._pult_bild_einsetzen_vor122(uuid, jsonb, text)') IS NOT NULL THEN
    DROP FUNCTION IF EXISTS marketing.pult_bild_einsetzen(uuid, jsonb, text);
    ALTER FUNCTION marketing._pult_bild_einsetzen_vor122(uuid, jsonb, text) RENAME TO pult_bild_einsetzen;
  END IF;
END $$;

UPDATE marketing.bild_auftraege b
   SET status = 'verworfen', befund = 'Bildbeitrag zurueckgenommen (Rueckweg 122)', vergeben_bis = NULL,
       geaendert_am = now()
  FROM marketing.inhalte i
 WHERE i.id = b.inhalt AND i.art = 'post' AND b.status IN ('offen', 'in_arbeit');

COMMIT;
