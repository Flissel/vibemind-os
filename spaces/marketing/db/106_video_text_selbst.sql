-- RUNBOOK: nach 102 (braucht 099 und 102; 103 bis 105 der Nachbarn sind unabhaengig). Idempotent, eine Transaktion. Danach verify_106 (in ROLLBACK).
-- 106: Eigener Sprechtext des Ladeninhabers in der Video-Werkbank. Er ersetzt den Text einer Szene selbst; die
-- Szene geht ohne Text-Tor auf text_ok und wird neu erzeugt. text_selbst_fassung merkt sich die Fassung, die der
-- Inhaber geschrieben hat: solange text_selbst_fassung = fassung gilt, ist der Text "selbst geaendert, nicht gegen
-- die Quellen geprueft". Schreibt der Agent neu (video_szene_text_setzen), steigt fassung und der Vermerk faellt
-- von selbst weg - keine bestehende Funktion wird ersetzt. Spec: docs/superpowers/specs/2026-12-08-lange-videos-
-- pruefseite-design.md (Abschnitt "Eigener Text").
BEGIN;
-- Ein Sperrwunsch auf der echten Tabelle bricht nach 5 Sekunden ab, statt den Betrieb warten zu lassen.
SET LOCAL lock_timeout = '5s';

ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS text_selbst_fassung int;

-- Sprechtext einer Szene selbst ersetzen. Nur in text_wartet, text_ok, clip_wartet oder fertig, nur solange der
-- Auftrag in werkbank, erzeugt oder wartet_freigabe steht, nur fuer die Fassung, die der Inhaber gesehen hat
-- (p_fassung), und nur mit 1 bis 4000 Zeichen (nach dem Trimmen). Sonst false und nichts aendert sich.
-- Danach: neue Fassung, Stand text_ok, neue Variante (der alte Clip gehoert zum alten Text); Bild, Bildart,
-- Quellen und Belege bleiben. Ein offener Wunsch geht nicht verloren: er kommt ans Ende der Wunsch-Historie, danach
-- ist wunsch leer. Sein Tor wie bei den Nachbarn: am Clip-Tor (clip_wartet, fertig) clip wie video_entscheiden und
-- video_szene_bild_setzen, sonst rueckgabe_von bzw. text wie video_szene_text_setzen. Lebende Vorschlaege der Szene
-- werden geschlossen wie beim Entscheiden auf der Seite (offen -> zurueckziehen, wartend -> erledigt). War die Szene
-- fertig, ist das Video veraltet und der Auftrag geht zurueck auf werkbank (wie video_szene_oeffnen).
-- Sperrfolge wie video_entscheiden und video_wunsch_setzen: erst die lebenden Vorschlaege der Szene, dann die Szene.
CREATE OR REPLACE FUNCTION marketing.video_szene_text_selbst(p_szene uuid, p_text text, p_fassung int)
RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_s marketing.video_szenen;
    v_t text := btrim(p_text);
    v_stand text;
BEGIN
    PERFORM 1 FROM marketing.video_vorschlaege WHERE szene = p_szene AND stand IN ('wartend', 'offen') FOR UPDATE;
    SELECT * INTO v_s FROM marketing.video_szenen WHERE id = p_szene FOR UPDATE;
    IF v_s.id IS NULL THEN RETURN false; END IF;
    IF coalesce(v_t, '') = '' OR length(v_t) > 4000 THEN RETURN false; END IF;
    IF p_fassung IS DISTINCT FROM v_s.fassung THEN RETURN false; END IF;
    IF v_s.stand NOT IN ('text_wartet', 'text_ok', 'clip_wartet', 'fertig') THEN RETURN false; END IF;
    SELECT stand INTO v_stand FROM auftrag.auftraege WHERE id = v_s.auftrag AND art = 'video';
    IF v_stand IS NULL OR v_stand NOT IN ('werkbank', 'erzeugt', 'wartet_freigabe') THEN RETURN false; END IF;
    UPDATE marketing.video_szenen
       SET sprechtext = v_t,
           fassung = v_s.fassung + 1,
           text_selbst_fassung = v_s.fassung + 1,
           stand = 'text_ok',
           variante = variante + 1,
           -- SET sieht die alten Werte: der offene Wunsch kommt in die Historie, bevor wunsch leer wird
           wuensche = marketing._video_wunsch_anhaengen(wuensche, wunsch,
               CASE WHEN v_s.stand IN ('clip_wartet', 'fertig') THEN 'clip' ELSE coalesce(rueckgabe_von, 'text') END),
           clip_datei = NULL, dauer_s = NULL, fehler = NULL, aufgegeben = NULL, wunsch = NULL,
           rueckgabe_von = NULL, vergeben_bis = NULL,
           geaendert = now()
     WHERE id = p_szene;
    UPDATE marketing.video_vorschlaege
       SET stand = CASE WHEN stand = 'offen' THEN 'zurueckziehen' ELSE 'erledigt' END, entschieden_am = now()
     WHERE szene = p_szene AND stand IN ('wartend', 'offen');
    IF v_s.stand = 'fertig' THEN
        UPDATE marketing.video_werke SET video_veraltet = true, video_fehler = NULL, geaendert = now()
         WHERE auftrag = v_s.auftrag;
        IF v_stand <> 'werkbank' AND NOT auftrag.stand_setzen(v_s.auftrag, v_stand, 'werkbank') THEN
            RAISE EXCEPTION 'Der Auftrag liess sich nicht auf werkbank setzen'; END IF;
    END IF;
    PERFORM marketing._video_zaehlen(v_s.auftrag);
    RETURN true;
END $$;

REVOKE ALL ON FUNCTION marketing.video_szene_text_selbst(uuid, text, int) FROM PUBLIC;
-- Kein Grant an sales_app, anon, authenticated: nur die Marketing-API (supabase_admin) ruft die Funktion.

COMMIT;
