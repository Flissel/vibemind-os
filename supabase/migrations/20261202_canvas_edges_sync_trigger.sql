-- ============================================================================
-- Canvas↔Rowboat sync: Verbindungen (canvas_edges) stossen den Abgleich an
-- ============================================================================
-- Worker A (DB->FS) leert public.canvas_sync_outbox, fasst nach bubble_id
-- zusammen und rendert jede betroffene Bubble neu. Die Verbindungen einer Karte
-- liest er beim Rendern selbst aus public.canvas_edges. Bisher fehlte nur der
-- Anstoss: aendert sich allein eine Zeile in canvas_edges, entstand kein
-- Outbox-Eintrag. Diese Migration ergaenzt genau das:
--
--   1. emit_canvas_edge_sync_event() — AFTER INSERT/UPDATE/DELETE auf
--      public.canvas_edges, FOR EACH ROW. Fuer jeden Endpunkt der Kante
--      (from_node_id, to_node_id; bei UPDATE alte UND neue, ohne Doppel) wird
--      die aktuelle Karte aus public.canvas_nodes gelesen. Fehlt sie (z. B.
--      Kaskaden-Loeschen beim Loeschen der Karte) oder ist linked_idea_id NULL,
--      wird sie uebersprungen. Sonst eine Zeile in die BESTEHENDE
--      public.canvas_sync_outbox: node_id = Karte, bubble_id = linked_idea_id,
--      operation = 'UPDATE', payload = to_jsonb(karte), origin = 'db'.
--      Danach einmal pg_notify('vibemind_canvas_sync',''), nur wenn mindestens
--      eine Zeile geschrieben wurde.
--   2. Schleifensperre wie in 20260611_canvas_sync_triggers.sql: steht die
--      Sitzungs-GUC vibemind.sync_origin auf 'fs', passiert nichts.
--
-- Keine neue Outbox-Tabelle, keine Aenderung am Worker: fuer ihn sieht eine
-- Kanten-Aenderung aus wie eine Karten-Aenderung (UPDATE) an den Endpunkten.
-- Voraussetzung: 20260611_canvas_sync_columns.sql und
-- 20260611_canvas_sync_triggers.sql (legt die Outbox an) sind eingespielt.
-- Rueckweg: rueckweg/20261202_canvas_edges_sync_trigger_rueckweg.sql
--
-- Apply (PostgREST cannot run DDL — via docker-exec psql; MSYS_NO_PATHCONV=1 on
-- Git-Bash so the /tmp path is not mangled to a Windows path):
--   docker cp 20261202_canvas_edges_sync_trigger.sql <supabase-db>:/tmp/
--   MSYS_NO_PATHCONV=1 docker exec <supabase-db> psql -U supabase_admin -d postgres -f /tmp/20261202_canvas_edges_sync_trigger.sql

BEGIN;

-- ─── 1. Emit-Funktion mit Schleifensperre und NULL-Bubble-Auslassung ──────
CREATE OR REPLACE FUNCTION public.emit_canvas_edge_sync_event() RETURNS trigger AS $$
DECLARE
    origin_tag  text;
    v_endpunkte text[] := ARRAY[]::text[];
    v_node_id   text;
    v_karte     public.canvas_nodes%ROWTYPE;
    v_geschrieben integer := 0;
BEGIN
    -- Aenderung aus einem Worker-B-/Drainer-Schreiben: nicht zurueckspiegeln.
    BEGIN
        origin_tag := current_setting('vibemind.sync_origin', true);
    EXCEPTION WHEN OTHERS THEN
        origin_tag := NULL;
    END;
    IF origin_tag = 'fs' THEN
        RETURN COALESCE(NEW, OLD);
    END IF;

    -- Endpunkte sammeln: bei UPDATE alte und neue, Doppel fallen weg.
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        v_endpunkte := v_endpunkte || ARRAY[OLD.from_node_id, OLD.to_node_id];
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        v_endpunkte := v_endpunkte || ARRAY[NEW.from_node_id, NEW.to_node_id];
    END IF;

    FOR v_node_id IN
        SELECT DISTINCT e FROM unnest(v_endpunkte) AS e WHERE e IS NOT NULL
    LOOP
        SELECT * INTO v_karte FROM public.canvas_nodes WHERE id = v_node_id;
        -- Karte weg (Kaskade beim Loeschen) oder ohne Bubble: nichts zu rendern.
        IF NOT FOUND OR v_karte.linked_idea_id IS NULL THEN
            CONTINUE;
        END IF;

        INSERT INTO public.canvas_sync_outbox
            (node_id, bubble_id, operation, payload, origin)
        VALUES
            (v_karte.id, v_karte.linked_idea_id, 'UPDATE', to_jsonb(v_karte), 'db');
        v_geschrieben := v_geschrieben + 1;
    END LOOP;

    IF v_geschrieben > 0 THEN
        PERFORM pg_notify('vibemind_canvas_sync', '');
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

-- ─── 2. Ein AFTER-Ausloeser auf public.canvas_edges ──────────────────────
DROP TRIGGER IF EXISTS trg_emit_canvas_edge_sync ON public.canvas_edges;
CREATE TRIGGER trg_emit_canvas_edge_sync
    AFTER INSERT OR UPDATE OR DELETE ON public.canvas_edges
    FOR EACH ROW EXECUTE FUNCTION public.emit_canvas_edge_sync_event();

COMMIT;

NOTIFY pgrst, 'reload schema';

-- ────────────────────────────────────────────────────────────────────────
-- Smoke test (manual) — zwei Karten MIT linked_idea_id:
--   INSERT INTO public.canvas_edges (from_node_id, to_node_id) VALUES ('<a>','<b>');
--   SELECT node_id, bubble_id, operation, origin FROM public.canvas_sync_outbox
--     ORDER BY emitted_at DESC LIMIT 2;   -- 2 Zeilen, operation='UPDATE', origin='db'
--   -- Schleifensperre (KEINE neue Zeile):
--   BEGIN; SELECT set_config('vibemind.sync_origin','fs',true);
--   DELETE FROM public.canvas_edges WHERE from_node_id='<a>' AND to_node_id='<b>'; COMMIT;
-- ────────────────────────────────────────────────────────────────────────
