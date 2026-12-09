-- RUNBOOK: nach 103. Idempotent, eine Transaktion. Danach verify_103 und verify_109 (je in ROLLBACK).
-- 109: Absagen einer Kampagne sagt auch ihre schon bestaetigten Beitraege ab (Nachtrag 09.12.2026 zum Entwurf
-- docs/superpowers/specs/2026-12-08-kampagnenplan-stufe-1-design.md, Entscheidung des Betreibers).
--   * kampagne_entscheiden(..., 'ablehnen'): Beitraege in vorschlag, geplant und verschoben werden abgesagt
--     (bisher nur vorschlag). erledigt und schon abgesagt bleiben. 'abgesagt' in der Antwort zaehlt alle.
--   * kampagne_status(..., 'abgesagt'): dieselbe Regel; die Zeile der Kampagne wird vorher gesperrt (FOR UPDATE),
--     damit ein gleichzeitiges kampagne_beitrag (FOR SHARE) nicht dazwischenrutscht.
--   * Unveraendert: bestaetigen, neu_planen (nur vorschlag wird abgesagt, bestaetigte bleiben), alle Saetze.
-- Nur CREATE OR REPLACE mit gleicher Signatur und gleicher Rueckgabe: die Rechte aus 095/103 bleiben stehen.
-- Keine Tabelle, keine Spalte, kein Check. Ein Absagen versendet nichts und bestellt nichts.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- Das eine Ja (oder Nein) des Menschen zur ganzen Kampagne.
--   bestaetigen: aus in_planung, vorschlag, geplant, laeuft. Beitraege im Stand vorschlag werden geplant,
--                die Kampagne geplant (war sie laeuft, bleibt sie laeuft).
--   ablehnen:    Kampagne abgesagt, ihre Beitraege in vorschlag, geplant und verschoben abgesagt (seit 109);
--                erledigte bleiben.
--   neu_planen:  Kampagne in_planung, ihre Beitraege im Stand vorschlag abgesagt (bestaetigte bleiben);
--                ein nicht leerer p_wunsch ersetzt wunsch.
-- Aus abgeschlossen und abgesagt nichts davon. Die Zeile ist gesperrt (FOR UPDATE): ein zweiter Klick findet
-- keine Vorschlaege mehr und ist wirkungslos.
CREATE OR REPLACE FUNCTION marketing.kampagne_entscheiden(p_id uuid, p_wahl text, p_wunsch text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  alt marketing.kampagnen;
  v_wunsch text := btrim(coalesce(p_wunsch, ''));
  v_status text;
  n_bestaetigt int := 0;
  n_abgesagt int := 0;
BEGIN
  IF p_wahl IS NULL OR p_wahl NOT IN ('bestaetigen', 'ablehnen', 'neu_planen') THEN
    RAISE EXCEPTION 'Wahl unbekannt'; END IF;
  IF p_wahl = 'neu_planen' AND length(v_wunsch) > 1000 THEN RAISE EXCEPTION 'Wunsch zu lang'; END IF;
  SELECT * INTO alt FROM marketing.kampagnen WHERE id = p_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Kampagne unbekannt'; END IF;
  IF alt.status IN ('abgeschlossen', 'abgesagt') THEN
    RAISE EXCEPTION 'Kampagne ist abgeschlossen oder abgesagt'; END IF;

  IF p_wahl = 'bestaetigen' THEN
    UPDATE marketing.kampagnen_plan SET status = 'geplant', geaendert_am = now()
     WHERE kampagne = p_id AND status = 'vorschlag';
    GET DIAGNOSTICS n_bestaetigt = ROW_COUNT;
    v_status := CASE WHEN alt.status = 'laeuft' THEN 'laeuft' ELSE 'geplant' END;
    UPDATE marketing.kampagnen SET status = v_status, geaendert_am = now() WHERE id = p_id;
  ELSIF p_wahl = 'ablehnen' THEN
    UPDATE marketing.kampagnen_plan SET status = 'abgesagt', geaendert_am = now()
     WHERE kampagne = p_id AND status IN ('vorschlag', 'geplant', 'verschoben');
    GET DIAGNOSTICS n_abgesagt = ROW_COUNT;
    v_status := 'abgesagt';
    UPDATE marketing.kampagnen SET status = v_status, geaendert_am = now() WHERE id = p_id;
  ELSIF p_wahl = 'neu_planen' THEN
    UPDATE marketing.kampagnen_plan SET status = 'abgesagt', geaendert_am = now()
     WHERE kampagne = p_id AND status = 'vorschlag';
    GET DIAGNOSTICS n_abgesagt = ROW_COUNT;
    v_status := 'in_planung';
    UPDATE marketing.kampagnen
       SET status = v_status, wunsch = CASE WHEN v_wunsch <> '' THEN v_wunsch ELSE wunsch END,
           geaendert_am = now()
     WHERE id = p_id;
  END IF;
  RETURN jsonb_build_object('status', v_status, 'bestaetigt', n_bestaetigt, 'abgesagt', n_abgesagt);
END $$;

-- Wie 103 (alte Sales-Seite setzt weiter direkt). Seit 109: wird eine Kampagne abgesagt, werden ihre Beitraege in
-- vorschlag, geplant und verschoben abgesagt (erledigte bleiben). Die Zeile der Kampagne wird dafuer zuerst
-- gesperrt. Alle anderen Zielstaende wie bisher.
CREATE OR REPLACE FUNCTION marketing.kampagne_status(p_id uuid, p_status text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE v text;
BEGIN
  IF p_status NOT IN ('in_planung', 'vorschlag', 'geplant', 'laeuft', 'abgeschlossen', 'abgesagt') THEN
    RAISE EXCEPTION 'Unbekannter Status'; END IF;
  IF p_status = 'abgesagt' THEN
    PERFORM 1 FROM marketing.kampagnen WHERE id = p_id FOR UPDATE;
    UPDATE marketing.kampagnen_plan SET status = 'abgesagt', geaendert_am = now()
     WHERE kampagne = p_id AND status IN ('vorschlag', 'geplant', 'verschoben');
  END IF;
  UPDATE marketing.kampagnen SET status = p_status, geaendert_am = now() WHERE id = p_id
  RETURNING status INTO v;
  IF v IS NULL THEN RAISE EXCEPTION 'Unbekannte Kampagne'; END IF;
  RETURN v;
END $$;

-- Schreiben bleibt der Marketing-API (Eigentuemer) vorbehalten, wie in 103. kampagne_status bleibt, wie 103 es
-- hinterlaesst (dort steht kein REVOKE).
REVOKE ALL ON FUNCTION marketing.kampagne_entscheiden(uuid, text, text) FROM PUBLIC;

COMMIT;
