-- RUNBOOK: nach 118. Idempotent, eine Transaktion. Danach verify_119 (in ROLLBACK).
-- 119 ersetzt keine Funktion; aeltere Dateien lassen sich danach erneut einspielen, 119 bleibt stehen.
-- 119: Kurzform in der Video-Werkbank. Ein Reel im Hochformat entsteht aus dem Kurzvideo-Konzept ohne Modell: der
--   Arbeiter liest das Konzept und stellt Gliederung, Szenen und Texte in einem Aufruf ein. Additiv:
--   1) video_werke.form: 'lang' (Erklaervideo wie bisher, Vorgabe fuer alle vorhandenen Werke) oder 'kurz' (Reel).
--   2) video_szenen.format: 'hoch' an den Szenen eines Reels, sonst NULL (quer wie bisher).
--   3) video_szenen.vorgabe: die Abschnitte des Konzepts zu dieser Szene (Liste), sonst NULL.
--   4) video_kurzform_setzen: ein ganzes Reel in einem Aufruf. Danach steht es wie eine lange Form nach der Gliederung
--      mit eingestellten Texten (Fassung, Fassungseintrag aus 118, Text-Vorschlag je Szene), und der Selbstlauf
--      entscheidet die Texte wie gewohnt. Alle drei Spalten kommen ueber to_jsonb(s) von selbst in die Arbeitsform und
--      in video_szene_nehmen; keine vorhandene Funktion wird dafuer ersetzt.
-- Die Reihe der Bildauftraege des Reels folgt in 120; 119 legt keine Tabelle an.
-- Rechte wie 118: die Marketing-API verbindet als Besitzer; REVOKE ... FROM PUBLIC, kein GRANT, kein SECURITY DEFINER
--   (service_role darf ueber die Vorgaberechte aus 003).
-- Sperren an vorhandenen Tabellen, bis COMMIT: ALTER TABLE nimmt ACCESS EXCLUSIVE auf marketing.video_werke und
--   marketing.video_szenen (auch Lesen wartet). Die Spalten haben keine oder eine feste Vorgabe, die Tabellen werden
--   nicht neu geschrieben; fuer die neuen Regeln (CHECK) liest Postgres aber jede Tabelle einmal ganz, unter der
--   exklusiven Sperre. lock_timeout begrenzt nur das Warten auf die Sperre, nicht dieses Lesen. Laeuft die Sperrfrist
--   ab, bleibt nichts halb, und 119 laesst sich wiederholen.
-- Rueckweg: rueckweg/119_video_kurzform_zurueck.sql.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) bis 3): Spalten, die Regeln in derselben Anweisung (steht die Spalte schon, faellt beides weg: wiederholbar)
ALTER TABLE marketing.video_werke ADD COLUMN IF NOT EXISTS form text NOT NULL DEFAULT 'lang'
    CONSTRAINT video_werke_form_check CHECK (form IN ('lang', 'kurz'));
ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS format text
    CONSTRAINT video_szenen_format_check CHECK (format = 'hoch');
ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS vorgabe jsonb
    CONSTRAINT video_szenen_vorgabe_check CHECK (jsonb_typeof(vorgabe) = 'array');

-- 4) Ein Reel setzen: p_gliederung (Objekt, wie sie der Betreiber sieht), p_szenen (2 bis 6 Eintraege, je
-- {kurz, sprechtext, bild: {schritte: [...]}, vorgabe: [...]}). Gibt die Zahl der Szenen zurueck; NULL = abgelehnt,
-- dann ist nichts geschrieben:
--   * Eingabe falsch: Gliederung kein Objekt, keine Liste mit 2 bis 6 Eintraegen, ein Eintrag kein Objekt, bild kein
--     Objekt, vorgabe keine Liste oder der Sprechtext leer (geprueft, bevor etwas gesperrt wird);
--   * kein Video-Auftrag an marketing in in_arbeit oder werkbank, kein Kurzvideo-Konzept in seiner Eingabe
--     (eingabe ? 'kurzvideo'; ein Auftrag der langen Form wird nie zum Reel), kein Werk, die Gliederung nicht mehr
--     geplant oder schon Szenen da.
-- Sonst: Werk auf kurz mit der Gliederung in text_ok (Fassung + 1), je Eintrag eine Szene (nr ab 1, Stufe = Name der
-- ersten Stufe, sonst Kurzvideo; Folie mit Blende im Hochformat, Variante ab variante_ab wie bei der langen Form), ihr
-- Text ueber video_szene_text_setzen. Liefert das NULL, bricht alles ab (RAISE). Danach geht der Auftrag von in_arbeit
-- auf werkbank (wie video_gliederung_setzen).
-- Sperren: das Werk, dann der Auftrag (beide FOR UPDATE), wie die vorhandenen Funktionen; so verklemmen sich zwei
-- Aufrufe am selben Auftrag nicht. Die neuen Szenen sieht niemand vor COMMIT.
CREATE OR REPLACE FUNCTION marketing.video_kurzform_setzen(p_auftrag uuid, p_gliederung jsonb, p_szenen jsonb)
RETURNS int
LANGUAGE plpgsql AS $$
DECLARE
    v_stand text;
    v_konzept boolean;
    v_w marketing.video_werke;
    v_stufe text;
    v_x jsonb;
    v_nr int;
    v_id uuid;
BEGIN
    IF jsonb_typeof(p_gliederung) IS DISTINCT FROM 'object' OR jsonb_typeof(p_szenen) IS DISTINCT FROM 'array' THEN
        RETURN NULL; END IF;
    IF jsonb_array_length(p_szenen) NOT BETWEEN 2 AND 6 THEN RETURN NULL; END IF;
    IF EXISTS (SELECT 1 FROM jsonb_array_elements(p_szenen) x
                WHERE jsonb_typeof(x) IS DISTINCT FROM 'object'
                   OR jsonb_typeof(x->'bild') IS DISTINCT FROM 'object'
                   OR jsonb_typeof(x->'vorgabe') IS DISTINCT FROM 'array'
                   OR coalesce(btrim(x->>'sprechtext', E' \t\r\n'), '') = '') THEN
        RETURN NULL; END IF;

    -- erst Werk, dann Auftrag: die Reihenfolge von video_ganz_neu, video_an_sales und video_verbessern (112)
    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL THEN RETURN NULL; END IF;
    SELECT stand, coalesce(eingabe ? 'kurzvideo', false) INTO v_stand, v_konzept FROM auftrag.auftraege
     WHERE id = p_auftrag AND an = 'marketing' AND art = 'video' FOR UPDATE;
    IF v_stand IS NULL OR v_stand NOT IN ('in_arbeit', 'werkbank') OR NOT v_konzept THEN RETURN NULL; END IF;
    IF v_w.gliederung_stand <> 'geplant'
       OR EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag) THEN
        RETURN NULL; END IF;

    UPDATE marketing.video_werke
       SET form = 'kurz', gliederung = p_gliederung, gliederung_stand = 'text_ok',
           gliederung_fassung = gliederung_fassung + 1, gliederung_aufgegeben = NULL, geaendert = now()
     WHERE auftrag = p_auftrag;

    v_stufe := coalesce(nullif(btrim(p_gliederung->'stufen'->0->>'name'), ''), 'Kurzvideo');
    FOR v_x, v_nr IN SELECT e.x, e.o::int FROM jsonb_array_elements(p_szenen) WITH ORDINALITY AS e(x, o) ORDER BY e.o
    LOOP
        -- variante ab variante_ab (wie video_entscheiden in 112): nach "Ganz neu" ueberschreibt kein neuer Clipname
        -- einen alten
        INSERT INTO marketing.video_szenen (auftrag, nr, stufe, kurz, bildart, uebergang, format, vorgabe, stand,
                                            variante)
        VALUES (p_auftrag, v_nr, v_stufe, left(coalesce(v_x->>'kurz', ''), 200), 'slide', 'blende', 'hoch',
                v_x->'vorgabe', 'geplant', v_w.variante_ab)
        RETURNING id INTO v_id;
        IF marketing.video_szene_text_setzen(v_id, jsonb_build_object(
               'sprechtext', v_x->>'sprechtext', 'bildart', 'slide', 'bild', v_x->'bild', 'uebergang', 'blende'))
           IS NULL THEN
            RAISE EXCEPTION '119: Szene % liess sich nicht mit ihrem Text setzen', v_nr; END IF;
    END LOOP;

    IF v_stand = 'in_arbeit' AND NOT auftrag.stand_setzen(p_auftrag, 'in_arbeit', 'werkbank') THEN
        RAISE EXCEPTION '119: Der Auftrag liess sich nicht auf werkbank setzen'; END IF;
    PERFORM marketing._video_zaehlen(p_auftrag);
    RETURN jsonb_array_length(p_szenen);
END $$;

REVOKE ALL ON FUNCTION marketing.video_kurzform_setzen(uuid, jsonb, jsonb) FROM PUBLIC;

COMMIT;
