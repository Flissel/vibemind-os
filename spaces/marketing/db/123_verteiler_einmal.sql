-- RUNBOOK: nach 122. Idempotent, eine Transaktion. Danach verify_123 (in ROLLBACK).
-- 123: eine Abgabe je Stueck und Kanal (Haertung 4, Kanaele beliefern). Die Route abgeben prueft "schon da" und
--   legt den Versandauftrag in EINER Anweisung an; zwei gleichzeitige Anweisungen sehen einander nicht und legen
--   sonst zwei Auftraege an (test_verteiler_live: strikter xfail). Ein partieller eindeutiger Index auf
--   (quelle, kanal) fuer die Auftraege des Verteilers (quelle 'verteiler:...') laesst die zweite in der Datenbank
--   scheitern; die API meldet das als "schon_da".
--   Gibt es schon doppelte Paare, bricht 123 ab und nennt nur ihre Zahl: geloescht wird nichts (das ist ein
--   eigenes Wort des Betreibers). Auftraege mit anderer quelle (Teilen von Hand, Agenten) bleiben unberuehrt.
-- Rueckweg: rueckweg/123_verteiler_einmal_zurueck.sql. Nachweis: verify_123.sql.
BEGIN;

DO $$ DECLARE v_doppelt int; BEGIN
  SELECT count(*) INTO v_doppelt FROM (
    SELECT 1 FROM marketing.versandauftraege WHERE quelle LIKE 'verteiler:%'
     GROUP BY quelle, kanal HAVING count(*) > 1) d;
  IF v_doppelt > 0 THEN
    RAISE EXCEPTION '123: % Paare (quelle, kanal) des Verteilers sind doppelt, erst klaeren - nichts geaendert',
      v_doppelt;
  END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS versandauftraege_verteiler_einmal
  ON marketing.versandauftraege (quelle, kanal) WHERE quelle LIKE 'verteiler:%';

COMMIT;
