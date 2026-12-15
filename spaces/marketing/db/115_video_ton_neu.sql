-- RUNBOOK: nach 112 (unabhaengig von 113). Idempotent, eine Transaktion. Danach verify_115 (in ROLLBACK).
-- 115: "Nur Ton neu" behaelt das Folien-Layout der Szene (Brief 7, 15.12.2026). Additiv:
--   * Spalte video_szenen.layout_versatz (Vorgabe 0). Der Arbeiter rendert mit der Layout-Variante
--     variante + layout_versatz; Dateiname und Clip-Schutz nehmen weiter die echte variante.
--   * video_szene_ton_neu(p_szene): genau video_szene_oeffnen (099) mit leerem Wunsch (nur aus fertig, nur bei Auftrag
--     in werkbank, erzeugt oder wartet_freigabe; variante + 1, Clip leer, Video veraltet, Auftrag zurueck auf werkbank;
--     Text und Fassung bleiben) und dazu layout_versatz - 1. So bleibt variante + layout_versatz gleich.
--   * Die anderen Wege (Clip ablehnen ohne Wunsch in 112 video_entscheiden, Wunsch am Clip-Tor in 099, eigener Text
--     in 106) lassen layout_versatz stehen und wechseln das Layout wie bisher.
--   * Keine Funktion wird ersetzt: _video_werk_json (video_arbeit) und video_szene_nehmen geben die Szenen per
--     to_jsonb(s) aus, die neue Spalte kommt dort von selbst mit.
-- Rechte wie video_szene_oeffnen: REVOKE ... FROM PUBLIC, kein GRANT (die Marketing-API verbindet als supabase_admin).
-- Rueckweg: siehe .superpowers/sdd/stil-werkbank/brief7-report.md (erst API und Arbeiter zurueck, dann die Funktion
-- und die Spalte entfernen).
BEGIN;
-- Ein Sperrwunsch auf der echten Tabelle bricht nach 5 Sekunden ab, statt den Betrieb warten zu lassen.
SET LOCAL lock_timeout = '5s';

ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS layout_versatz int NOT NULL DEFAULT 0;

-- Nur Ton neu: fertige Szene ohne Wunsch wieder oeffnen (wie video_szene_oeffnen mit NULL) und dabei das Layout
-- halten. Nur solange der Auftrag in werkbank, erzeugt oder wartet_freigabe steht, sonst false und nichts aendert sich.
CREATE OR REPLACE FUNCTION marketing.video_szene_ton_neu(p_szene uuid) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_s marketing.video_szenen;
    v_stand text;
BEGIN
    SELECT * INTO v_s FROM marketing.video_szenen WHERE id = p_szene FOR UPDATE;
    IF v_s.id IS NULL OR v_s.stand <> 'fertig' THEN RETURN false; END IF;
    SELECT stand INTO v_stand FROM auftrag.auftraege WHERE id = v_s.auftrag AND art = 'video';
    IF v_stand IS NULL OR v_stand NOT IN ('werkbank', 'erzeugt', 'wartet_freigabe') THEN RETURN false; END IF;
    UPDATE marketing.video_szenen
       SET stand = 'text_ok', variante = variante + 1, layout_versatz = layout_versatz - 1, fehler = NULL,
           clip_datei = NULL, dauer_s = NULL, aufgegeben = NULL, geaendert = now()
     WHERE id = p_szene;
    UPDATE marketing.video_werke SET video_veraltet = true, video_fehler = NULL, geaendert = now()
     WHERE auftrag = v_s.auftrag;
    IF v_stand <> 'werkbank' AND NOT auftrag.stand_setzen(v_s.auftrag, v_stand, 'werkbank') THEN
        RAISE EXCEPTION 'Der Auftrag liess sich nicht auf werkbank setzen'; END IF;
    PERFORM marketing._video_zaehlen(v_s.auftrag);
    RETURN true;
END $$;

REVOKE ALL ON FUNCTION marketing.video_szene_ton_neu(uuid) FROM PUBLIC;

COMMIT;
