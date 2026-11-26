-- RUNBOOK: nach 093. Idempotent, eine Transaktion. Danach verify_102 (in ROLLBACK).
-- 102: Sales meldet an den Versandauftrag zurueck, was aus dem Entwurf wurde (Betreiber-Entscheid S9,
-- 25.11.2026). Bisher endete der Stand bei 'angenommen' (Entwurf angelegt) oder 'abgelehnt' (Tor in Sales).
-- Neu: zwei Spalten versand ('gesendet' | 'verworfen') und versand_am, gesetzt nur ueber
-- marketing.versandauftrag_versand(draft_id, drafts.status). Gerufen wird sie aus einem Trigger an den
-- Entwuerfen in sales-claw (db/versandauftrag-rueckmeldung.sql dort), also fuer jeden Weg, der einen
-- Entwurf auf 'sent' oder 'rejected' setzt, ohne den Versandcode zu aendern.
-- status bleibt unveraendert ('angenommen'); versand ist eine eigene Angabe daneben. Ein Entwurf, der erst
-- verworfen und spaeter doch gesendet wird (failed -> rejected gibt es, rejected -> sent nicht), behaelt den
-- letzten Stand. Diese Datei sendet nichts und gibt nichts frei.
BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE marketing.versandauftraege
    ADD COLUMN IF NOT EXISTS versand    text,
    ADD COLUMN IF NOT EXISTS versand_am timestamptz;
ALTER TABLE marketing.versandauftraege DROP CONSTRAINT IF EXISTS versandauftraege_versand_check;
ALTER TABLE marketing.versandauftraege ADD CONSTRAINT versandauftraege_versand_check
    CHECK (versand IS NULL OR (versand IN ('gesendet', 'verworfen') AND status = 'angenommen'));

CREATE INDEX IF NOT EXISTS idx_versandauftraege_draft
    ON marketing.versandauftraege(draft_id) WHERE draft_id IS NOT NULL;

-- SECURITY DEFINER wie versandauftrag_erledigen (043): sales_app hat kein Recht an der Tabelle.
-- p_stand ist der Wert aus drafts.status; nur 'sent' und 'rejected' zaehlen, alles andere aendert nichts.
-- Rueckgabe: Zahl der geaenderten Auftraege (0 oder 1; draft_id ist je Entwurf eindeutig).
CREATE OR REPLACE FUNCTION marketing.versandauftrag_versand(p_draft_id text, p_stand text)
RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = marketing, pg_temp AS $$
DECLARE
    v_versand text;
    v_n int;
BEGIN
    v_versand := CASE p_stand WHEN 'sent' THEN 'gesendet' WHEN 'rejected' THEN 'verworfen' END;
    IF v_versand IS NULL OR length(btrim(coalesce(p_draft_id, ''))) = 0 THEN
        RETURN 0;
    END IF;
    UPDATE marketing.versandauftraege
       SET versand = v_versand, versand_am = now()
     WHERE draft_id = btrim(p_draft_id) AND status = 'angenommen'
       AND versand IS DISTINCT FROM v_versand;
    GET DIAGNOSTICS v_n = ROW_COUNT;
    RETURN v_n;
END $$;

REVOKE ALL ON FUNCTION marketing.versandauftrag_versand(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marketing.versandauftrag_versand(text, text) TO sales_app;

COMMIT;
