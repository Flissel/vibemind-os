-- Nachweise fuer 103 (Faden Allgemein des Marketing-Assistenten), nur ueber migration_probe (eine Transaktion +
-- ROLLBACK). Probe-Firmen probe_103_*. Jeder Fall wirft 'verify_103: ...', wenn er scheitert.

-- (a) Funktionen da, kein SECURITY DEFINER, Art erlaubt
DO $$ BEGIN
  IF to_regprocedure('marketing.pult_marke_naechster(interval, text[])') IS NULL
     OR to_regprocedure('marketing._marke_aufraeumen(text)') IS NULL
     OR to_regprocedure('marketing.pult_marke_allgemein_anlegen(text, text, jsonb)') IS NULL THEN
    RAISE EXCEPTION 'verify_103: Funktionen fehlen'; END IF;
  IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
              WHERE n.nspname = 'marketing' AND p.prosecdef
                AND p.proname IN ('pult_marke_naechster', '_marke_aufraeumen', 'pult_marke_allgemein_anlegen')) THEN
    RAISE EXCEPTION 'verify_103: kein SECURITY DEFINER'; END IF;
  IF pg_get_constraintdef((SELECT oid FROM pg_constraint WHERE conname = 'marken_auftraege_art_check'))
     NOT LIKE '%allgemein%' THEN
    RAISE EXCEPTION 'verify_103: Art allgemein fehlt im Check'; END IF;
END $$;

-- (b) anlegen: nur aktive Firma, eine Runde je Firma, Marken-Faden holt sie nie, Allgemein-Faden schon
DO $$ DECLARE aid uuid; j jsonb; BEGIN
  INSERT INTO marketing.mandanten (id, name, aktiv) VALUES ('probe_103_a', 'Probe 103 A', true);
  INSERT INTO marketing.mandanten (id, name, aktiv) VALUES ('probe_103_aus', 'Probe 103 Aus', false);
  BEGIN
    PERFORM marketing.pult_marke_allgemein_anlegen('probe_103_aus', 'Was steht im Plan?', '{}');
    RAISE EXCEPTION 'verify_103: (b) inaktive Firma angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Unbekannte oder inaktive Firma' THEN RAISE; END IF;
  END;
  aid := marketing.pult_marke_allgemein_anlegen('probe_103_a', '  Was steht im Plan?  ', NULL);
  IF (SELECT art || '|' || nachricht || '|' || kontext::text FROM marketing.marken_auftraege WHERE id = aid)
     <> 'allgemein|Was steht im Plan?|{}' THEN
    RAISE EXCEPTION 'verify_103: (b) Runde falsch angelegt'; END IF;
  BEGIN
    PERFORM marketing.pult_marke_anlegen('probe_103_a', 'Farben?', '{}');
    RAISE EXCEPTION 'verify_103: (b) zweite Runde derselben Firma angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Der Assistent arbeitet gerade' THEN RAISE; END IF;
  END;
  -- Marken-Faden (ohne Arten) sieht die Allgemein-Runde nicht (andere offene Runden anderer Probe-Firmen gibt es
  -- hier nicht; fremde echte Runden koennten vorher kommen - dann darf es nur nicht unsere sein)
  j := marketing.pult_marke_naechster(interval '5 minutes', NULL);
  IF j IS NOT NULL AND (j->>'id')::uuid = aid THEN
    RAISE EXCEPTION 'verify_103: (b) Marken-Faden hat die Allgemein-Runde geholt'; END IF;
  IF j IS NOT NULL THEN   -- fremde Runde wieder freigeben (ROLLBACK raeumt ohnehin auf)
    UPDATE marketing.marken_auftraege SET status = 'offen', versuche = versuche - 1, vergeben_bis = NULL
     WHERE id = (j->>'id')::uuid;
  END IF;
  j := marketing.pult_marke_naechster(interval '5 minutes', ARRAY['allgemein']);
  IF j IS NULL OR (j->>'id')::uuid <> aid OR j->>'art' <> 'allgemein' OR j->>'firma' <> 'Probe 103 A'
     OR j->'vorschlag' <> 'null'::jsonb OR j->'verlauf' <> '[]'::jsonb THEN
    RAISE EXCEPTION 'verify_103: (b) Allgemein-Faden bekommt die Runde nicht richtig: %', j; END IF;
  -- Vorschlaege aus einer Allgemein-Runde: nie
  BEGIN
    PERFORM marketing.pult_marke_vorschlag(aid, '{"abschnitte":{}}'::jsonb, 'x', '[]'::jsonb);
    RAISE EXCEPTION 'verify_103: (b) Vorschlag aus Allgemein angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Vorschlaege gibt es nur aus dem Chat' THEN RAISE; END IF;
  END;
END $$;

-- (c) Verlauf getrennt: Allgemein sieht nur Allgemein, der Marken-Chat nur Chat/Bearbeitung
DO $$ DECLARE aid uuid; j jsonb; BEGIN
  INSERT INTO marketing.mandanten (id, name, aktiv) VALUES ('probe_103_c', 'Probe 103 C', true);
  INSERT INTO marketing.marken_auftraege (mandant, art, nachricht, antwort, status, erstellt_am)
  VALUES ('probe_103_c', 'chat', 'Farbe?', 'Blau.', 'fertig', now() - interval '3 hours'),
         ('probe_103_c', 'allgemein', 'Reels?', 'Zwei laufen.', 'fertig', now() - interval '2 hours');
  aid := marketing.pult_marke_allgemein_anlegen('probe_103_c', 'Und die Folgen?', '{}');
  j := marketing.pult_marke_naechster(interval '5 minutes', ARRAY['allgemein']);
  IF (j->>'id')::uuid <> aid
     OR j->'verlauf' <> '[{"nachricht":"Reels?","antwort":"Zwei laufen."}]'::jsonb THEN
    RAISE EXCEPTION 'verify_103: (c) Verlauf vermischt: %', j->'verlauf'; END IF;
END $$;

-- (d) offene Allgemein-Runde bei ausgeschaltetem PC: nach 2 Minuten fehler, der Platz der Firma ist wieder frei
DO $$ DECLARE aid uuid; BEGIN
  INSERT INTO marketing.mandanten (id, name, aktiv) VALUES ('probe_103_d', 'Probe 103 D', true);
  aid := marketing.pult_marke_allgemein_anlegen('probe_103_d', 'Was ist geplant?', '{}');
  UPDATE marketing.marken_auftraege SET erstellt_am = now() - interval '3 minutes' WHERE id = aid;
  PERFORM marketing._marke_aufraeumen('probe_103_d');
  IF (SELECT status || '|' || antwort FROM marketing.marken_auftraege WHERE id = aid)
     <> 'fehler|Der Assistent läuft am PC und ist gerade aus' THEN
    RAISE EXCEPTION 'verify_103: (d) offene Runde nicht abgelaufen'; END IF;
  PERFORM marketing.pult_marke_anlegen('probe_103_d', 'Jetzt die Marke', '{}');
END $$;

-- (e) unbekannte Art im Filter weiter abgelehnt
DO $$ BEGIN
  BEGIN
    PERFORM marketing.pult_marke_naechster(interval '5 minutes', ARRAY['sales']);
    RAISE EXCEPTION 'verify_103: (e) unbekannte Art angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Unbekannte Auftragsart' THEN RAISE; END IF;
  END;
END $$;
