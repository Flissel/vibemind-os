-- verify_102.sql — Rueckmeldung des Versands an den Versandauftrag. Nur ueber migration_probe (eine
-- Transaktion + ROLLBACK). Probe-Texte tragen probe_102. Jeder Fall wirft 'verify_102: ...', wenn er scheitert.

-- (a) Spalten, CHECK und Rechte
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'marketing'
                    AND table_name = 'versandauftraege' AND column_name = 'versand') THEN
        RAISE EXCEPTION 'verify_102: (a) Spalte versand fehlt';
    END IF;
    IF NOT has_function_privilege('sales_app', 'marketing.versandauftrag_versand(text, text)', 'EXECUTE') THEN
        RAISE EXCEPTION 'verify_102: (a) sales_app darf versandauftrag_versand nicht rufen';
    END IF;
    IF has_function_privilege('public', 'marketing.versandauftrag_versand(text, text)', 'EXECUTE') THEN
        RAISE EXCEPTION 'verify_102: (a) PUBLIC darf versandauftrag_versand rufen';
    END IF;
    IF has_table_privilege('sales_app', 'marketing.versandauftraege', 'UPDATE') THEN
        RAISE EXCEPTION 'verify_102: (a) sales_app hat UPDATE an der Tabelle';
    END IF;
END $$;

-- (b) bis (f)
DO $$
DECLARE
    v_a jsonb;
    v_id uuid;
    v_draft text := 'probe_102-' || md5(random()::text);
    v_n int;
    v_z record;
BEGIN
    v_a := marketing.versandauftrag_anlegen('linkedin_post', '', 'Text probe_102 zwei', 'Thema probe_102 zwei',
                                            '', '', 'probe_102');
    v_id := (v_a->>'id')::uuid;

    -- (b) vor angenommen aendert die Rueckmeldung nichts
    IF marketing.versandauftrag_versand(v_draft, 'sent') <> 0 THEN
        RAISE EXCEPTION 'verify_102: (b) Rueckmeldung an einen offenen Auftrag';
    END IF;

    PERFORM marketing.versandauftrag_erledigen(v_id, 'angenommen', v_draft, '');

    -- (c) fremde Staende und leere draft_id aendern nichts
    IF marketing.versandauftrag_versand(v_draft, 'pending') <> 0
       OR marketing.versandauftrag_versand(v_draft, 'failed') <> 0
       OR marketing.versandauftrag_versand('', 'sent') <> 0
       OR marketing.versandauftrag_versand(NULL, 'sent') <> 0 THEN
        RAISE EXCEPTION 'verify_102: (c) fremder Stand oder leere draft_id hat etwas geaendert';
    END IF;

    -- (d) rejected -> verworfen
    v_n := marketing.versandauftrag_versand(v_draft, 'rejected');
    SELECT status, versand, versand_am INTO v_z FROM marketing.versandauftraege WHERE id = v_id;
    IF v_n <> 1 OR v_z.versand <> 'verworfen' OR v_z.versand_am IS NULL OR v_z.status <> 'angenommen' THEN
        RAISE EXCEPTION 'verify_102: (d) verworfen nicht gesetzt (%, %)', v_n, v_z;
    END IF;

    -- (e) derselbe Stand noch einmal: 0
    IF marketing.versandauftrag_versand(v_draft, 'rejected') <> 0 THEN
        RAISE EXCEPTION 'verify_102: (e) wiederholte Rueckmeldung zaehlte';
    END IF;

    -- (f) sent -> gesendet (letzter Stand gilt)
    v_n := marketing.versandauftrag_versand(' ' || v_draft || ' ', 'sent');
    SELECT versand INTO v_z FROM marketing.versandauftraege WHERE id = v_id;
    IF v_n <> 1 OR v_z.versand <> 'gesendet' THEN
        RAISE EXCEPTION 'verify_102: (f) gesendet nicht gesetzt';
    END IF;
END $$;

-- (g) CHECK: versand nur bei angenommen
DO $$
DECLARE v_id uuid;
BEGIN
    v_id := (marketing.versandauftrag_anlegen('linkedin_post', '', 'Text probe_102 drei', 'Thema probe_102 drei',
                                              '', '', 'probe_102')->>'id')::uuid;
    BEGIN
        UPDATE marketing.versandauftraege SET versand = 'gesendet' WHERE id = v_id;
        RAISE EXCEPTION 'verify_102: (g) versand an einem offenen Auftrag erlaubt';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
END $$;
