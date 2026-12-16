-- RUNBOOK: nach 115. Idempotent, eine Transaktion. Danach verify_116 (in ROLLBACK).
-- 116: Stimmwahl je Auftrag und je Szene (Brief 9, 15.12.2026). Additiv:
--   * Spalten video_werke.stimme_wahl und video_szenen.stimme_wahl (text, NULL = "wie Firma"). Darin steht nur ein
--     Schluesselname, den der Sprech-Rechner kennt, nie eine Stimmen-ID.
--   * video_werk_stimme_setzen(p_auftrag, p_name) und video_szene_stimme_setzen(p_szene, p_name): setzen den Namen
--     (Muster ^[a-z0-9][a-z0-9_-]{0,31}$) oder mit NULL zurueck auf "wie Firma". Nur solange der Auftrag in werkbank,
--     erzeugt oder wartet_freigabe steht und nicht gesendet ist, sonst false. Sie aendern NICHTS am Stand der Szene:
--     keine Szene wird geoeffnet, nichts wird gesprochen. Die neue Stimme gilt beim naechsten Sprechen.
--   * Keine Funktion wird ersetzt: video_arbeit (_video_werk_json) und video_szene_nehmen geben die Szene per
--     to_jsonb(s) aus, stimme_wahl der Szene kommt dort von selbst mit. Das Werk baut _video_werk_json Feld fuer
--     Feld; stimme_wahl des Werks liest die Marketing-API selbst ueber to_jsonb(w).
-- Rechte wie video_szene_ton_neu: REVOKE ... FROM PUBLIC, kein GRANT (die Marketing-API verbindet als supabase_admin).
-- Rueckweg: siehe .superpowers/sdd/stil-werkbank/brief9-report.md (erst Arbeiter und API zurueck, dann Funktionen und
-- Spalten entfernen).
BEGIN;
-- Ein Sperrwunsch auf der echten Tabelle bricht nach 5 Sekunden ab, statt den Betrieb warten zu lassen.
SET LOCAL lock_timeout = '5s';

ALTER TABLE marketing.video_werke ADD COLUMN IF NOT EXISTS stimme_wahl text;
ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS stimme_wahl text;

-- Stimme fuer das ganze Video (NULL = wie Firma). Aendert nur die Wahl.
CREATE OR REPLACE FUNCTION marketing.video_werk_stimme_setzen(p_auftrag uuid, p_name text) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_w marketing.video_werke;
    v_stand text;
BEGIN
    IF p_name IS NOT NULL AND p_name !~ '^[a-z0-9][a-z0-9_-]{0,31}$' THEN RETURN false; END IF;
    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL THEN RETURN false; END IF;
    SELECT stand INTO v_stand FROM auftrag.auftraege WHERE id = v_w.auftrag AND art = 'video';
    IF v_stand IS NULL OR v_stand NOT IN ('werkbank', 'erzeugt', 'wartet_freigabe') THEN RETURN false; END IF;
    IF marketing._video_gesendet(v_w.auftrag) THEN RETURN false; END IF;
    UPDATE marketing.video_werke SET stimme_wahl = p_name WHERE auftrag = v_w.auftrag;
    RETURN true;
END $$;

-- Stimme fuer eine Szene (NULL = wie das Video). Aendert nur die Wahl, nie den Stand der Szene.
CREATE OR REPLACE FUNCTION marketing.video_szene_stimme_setzen(p_szene uuid, p_name text) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_s marketing.video_szenen;
    v_stand text;
BEGIN
    IF p_name IS NOT NULL AND p_name !~ '^[a-z0-9][a-z0-9_-]{0,31}$' THEN RETURN false; END IF;
    SELECT * INTO v_s FROM marketing.video_szenen WHERE id = p_szene FOR UPDATE;
    IF v_s.id IS NULL THEN RETURN false; END IF;
    SELECT stand INTO v_stand FROM auftrag.auftraege WHERE id = v_s.auftrag AND art = 'video';
    IF v_stand IS NULL OR v_stand NOT IN ('werkbank', 'erzeugt', 'wartet_freigabe') THEN RETURN false; END IF;
    IF marketing._video_gesendet(v_s.auftrag) THEN RETURN false; END IF;
    UPDATE marketing.video_szenen SET stimme_wahl = p_name WHERE id = v_s.id;
    RETURN true;
END $$;

REVOKE ALL ON FUNCTION marketing.video_werk_stimme_setzen(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_szene_stimme_setzen(uuid, text) FROM PUBLIC;

COMMIT;
