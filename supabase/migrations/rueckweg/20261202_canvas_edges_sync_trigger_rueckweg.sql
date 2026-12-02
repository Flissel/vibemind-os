-- Rueckweg zu 20261202_canvas_edges_sync_trigger.sql.
-- Entfernt den Ausloeser auf public.canvas_edges und seine Funktion. Die Outbox
-- public.canvas_sync_outbox und ihre Zeilen bleiben unberuehrt (sie gehoert zu
-- 20260611_canvas_sync_triggers.sql). Danach stossen Kanten-Aenderungen den
-- Abgleich wieder nicht an.

DROP TRIGGER IF EXISTS trg_emit_canvas_edge_sync ON public.canvas_edges;
DROP FUNCTION IF EXISTS public.emit_canvas_edge_sync_event();
