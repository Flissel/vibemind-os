-- verify_103: Auftraege-Tafel und Projekte von Hand (Spalten, Rolle, Rechte, Lesen, Anlegen, Stand).
-- LAEUFT NUR in der zurueckgerollten migration_probe (103 + verify_103): die Bloecke legen Probezeilen an - nie gegen
-- die echte Datenbank ausfuehren. Laden 'probe-103' gibt es sonst nicht. now() steht in einer Transaktion still.

-- 1: Spalten, Rolle, Rechte
DO $$
DECLARE v_sig text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'auftrag' AND table_name = 'auftraege' AND column_name = 'projekt'
                    AND data_type = 'jsonb') THEN
    RAISE EXCEPTION '103.1: Spalte projekt fehlt'; END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'auftrag' AND table_name = 'auftraege' AND column_name = 'lead_ref'
                    AND data_type = 'text') THEN
    RAISE EXCEPTION '103.1: Spalte lead_ref fehlt'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'auftraege_tafel' AND NOT rolcanlogin) THEN
    RAISE EXCEPTION '103.1: Rolle auftraege_tafel fehlt oder darf sich anmelden'; END IF;
  IF NOT has_schema_privilege('auftraege_tafel', 'auftrag', 'USAGE') THEN
    RAISE EXCEPTION '103.1: auftraege_tafel ohne USAGE auf auftrag'; END IF;
  IF has_table_privilege('auftraege_tafel', 'auftrag.auftraege', 'SELECT') THEN
    RAISE EXCEPTION '103.1: auftraege_tafel liest die Tabelle direkt'; END IF;
  FOREACH v_sig IN ARRAY ARRAY['auftrag.tafel(int)', 'auftrag.k1_tafel(int)',
                               'auftrag.hand_projekt_anlegen(text,text,text,text,date,text)',
                               'auftrag.hand_aufgabe_anlegen(uuid,text,text,date)',
                               'auftrag.hand_stand(uuid,text,text)'] LOOP
    IF NOT has_function_privilege('auftraege_tafel', v_sig, 'EXECUTE') THEN
      RAISE EXCEPTION '103.1: auftraege_tafel darf % nicht', v_sig; END IF;
    IF has_function_privilege('public', v_sig, 'EXECUTE') OR has_function_privilege('sales_app', v_sig, 'EXECUTE')
       OR has_function_privilege('brain_app', v_sig, 'EXECUTE') THEN
      RAISE EXCEPTION '103.1: PUBLIC, sales_app oder brain_app darf %', v_sig; END IF;
  END LOOP;
  FOREACH v_sig IN ARRAY ARRAY['auftrag._hand_grenze()', 'auftrag._hand_frist(date)'] LOOP
    IF has_function_privilege('auftraege_tafel', v_sig, 'EXECUTE') OR has_function_privilege('public', v_sig, 'EXECUTE') THEN
      RAISE EXCEPTION '103.1: % ist ausfuehrbar', v_sig; END IF;
  END LOOP;
  IF has_function_privilege('auftraege_tafel', 'auftrag.anlegen(text,text,text,text,text,jsonb,uuid)', 'EXECUTE')
     OR has_function_privilege('auftraege_tafel', 'auftrag.stand_setzen(uuid,text,text,text)', 'EXECUTE') THEN
    RAISE EXCEPTION '103.1: auftraege_tafel darf den Weg der Agenten'; END IF;
END $$;

-- 2: Projekt und Teilauftraege anlegen, Kette, Tafel, Stand
DO $$
DECLARE v_p uuid; v_a uuid; v_b uuid; v_c uuid; z auftrag.auftraege; v_n int; v_ok boolean;
BEGIN
  v_p := auftrag.hand_projekt_anlegen('probe-103', 'probe', '  Website neu  ', 'Bis Ende Monat online',
                                      (now() AT TIME ZONE 'Europe/Berlin')::date + 10, 'laden-a:kontakt-1');
  SELECT * INTO z FROM auftrag.auftraege WHERE id = v_p;
  IF z.von <> 'hand' OR z.an <> 'hand' OR z.art <> 'projekt' OR z.tiefe <> 0 OR z.wurzel_id <> v_p
     OR z.projekt->>'titel' <> 'Website neu' OR z.projekt->>'ziel' <> 'Bis Ende Monat online'
     OR z.lead_ref <> 'laden-a:kontakt-1' OR z.stand <> 'offen' THEN
    RAISE EXCEPTION '103.2: Projektzeile falsch'; END IF;
  IF z.frist_bis <> (((now() AT TIME ZONE 'Europe/Berlin')::date + 11)::timestamp AT TIME ZONE 'Europe/Berlin') THEN
    RAISE EXCEPTION '103.2: Frist ist nicht das Tagesende'; END IF;

  v_a := auftrag.hand_aufgabe_anlegen(v_p, 'Texte schreiben', 'marketing');
  v_b := auftrag.hand_aufgabe_anlegen(v_a, 'Bilder waehlen', NULL, (now() AT TIME ZONE 'Europe/Berlin')::date + 3);
  SELECT * INTO z FROM auftrag.auftraege WHERE id = v_a;
  IF z.eltern_id <> v_p OR z.wurzel_id <> v_p OR z.tiefe <> 1 OR z.eingabe->>'bereich' <> 'marketing'
     OR z.laden <> 'probe-103' OR z.projekt IS NOT NULL OR z.frist_bis <> (SELECT frist_bis FROM auftrag.auftraege WHERE id = v_p) THEN
    RAISE EXCEPTION '103.2: Teilauftrag falsch'; END IF;
  SELECT * INTO z FROM auftrag.auftraege WHERE id = v_b;
  IF z.tiefe <> 2 OR z.wurzel_id <> v_p OR z.eingabe ? 'bereich' THEN RAISE EXCEPTION '103.2: Enkel falsch'; END IF;

  BEGIN
    PERFORM auftrag.hand_aufgabe_anlegen(v_b, 'zu tief', NULL);
    RAISE EXCEPTION '103.2: Tiefe 3 angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Tiefe ueberschritten: Folgeauftraege gehen hoechstens zwei Ebenen tief' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM auftrag.hand_aufgabe_anlegen(v_p, 'x', 'rowboat');
    RAISE EXCEPTION '103.2: Bereich rowboat angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Unbekannter Bereich' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM auftrag.hand_projekt_anlegen('probe-103', 'probe', 'x', '', (now() AT TIME ZONE 'Europe/Berlin')::date - 1);
    RAISE EXCEPTION '103.2: Frist gestern angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Frist ausserhalb heute bis 365 Tage' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM auftrag.hand_projekt_anlegen('probe-103', 'probe', '   ', '', (now() AT TIME ZONE 'Europe/Berlin')::date);
    RAISE EXCEPTION '103.2: leerer Titel angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Titel fehlt oder ist laenger als 120 Zeichen' THEN RAISE; END IF;
  END;

  -- Tafel: alle drei Zeilen, ohne Lease-Felder
  SELECT count(*) INTO v_n FROM auftrag.tafel(30) t WHERE (t->>'id')::uuid IN (v_p, v_a, v_b);
  IF v_n <> 3 THEN RAISE EXCEPTION '103.2: Tafel zeigt % von 3', v_n; END IF;
  IF EXISTS (SELECT 1 FROM auftrag.tafel(30) t WHERE t ? 'vergeben_bis' OR t ? 'gemeldet_stand') THEN
    RAISE EXCEPTION '103.2: Tafel gibt Lease-Felder heraus'; END IF;
  PERFORM auftrag.k1_tafel(30);

  -- Stand von Hand
  IF NOT auftrag.hand_stand(v_a, 'offen', 'in_arbeit') THEN RAISE EXCEPTION '103.2: offen->in_arbeit'; END IF;
  IF auftrag.hand_stand(v_a, 'offen', 'fertig') THEN RAISE EXCEPTION '103.2: veralteter Stand angenommen'; END IF;
  IF auftrag.hand_stand(v_a, 'in_arbeit', 'wartet_freigabe') THEN RAISE EXCEPTION '103.2: Freigabe von Hand'; END IF;
  IF NOT auftrag.hand_stand(v_a, 'in_arbeit', 'fertig') THEN RAISE EXCEPTION '103.2: in_arbeit->fertig'; END IF;
  IF auftrag.hand_stand(v_a, 'fertig', 'offen') THEN RAISE EXCEPTION '103.2: fertig wieder offen'; END IF;
  SELECT array_length(verlauf, 1) INTO v_n FROM auftrag.auftraege WHERE id = v_a;
  IF v_n <> 3 THEN RAISE EXCEPTION '103.2: Verlauf hat % statt 3 Eintraege', v_n; END IF;

  -- Nur Zeilen von Hand
  v_c := auftrag.anlegen('sales', 'marketing', 'probe-103', 'probe', 'reel', '{}'::jsonb);
  IF auftrag.hand_stand(v_c, 'offen', 'fertig') THEN RAISE EXCEPTION '103.2: Agenten-Zeile von Hand geaendert'; END IF;
  BEGIN
    PERFORM auftrag.hand_aufgabe_anlegen(v_c, 'unter Sales', NULL);
    RAISE EXCEPTION '103.2: Teilauftrag unter Agenten-Zeile angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Unbekanntes oder abgeschlossenes Projekt' THEN RAISE; END IF;
  END;

  -- Kein Bote holt 'hand' ab: Vergabe an marketing liefert keine Zeile von Hand
  v_ok := true;
  IF EXISTS (SELECT 1 FROM auftrag.auftraege WHERE von = 'hand' AND an <> 'hand') THEN v_ok := false; END IF;
  IF NOT v_ok THEN RAISE EXCEPTION '103.2: Zeile von Hand mit anderem Empfaenger'; END IF;

  -- CHECKs: hand nur paarweise, Projekt nur an der Wurzel
  BEGIN
    INSERT INTO auftrag.auftraege (von, an, laden, mandant, art, wurzel_id, frist_bis)
    VALUES ('hand', 'marketing', 'probe-103', 'probe', 'aufgabe', gen_random_uuid(), now() + interval '1 hour');
    RAISE EXCEPTION '103.2: hand an marketing angenommen';
  EXCEPTION WHEN check_violation THEN NULL;
  END;
  BEGIN
    UPDATE auftrag.auftraege SET projekt = '{"titel": "x"}'::jsonb WHERE id = v_a;
    RAISE EXCEPTION '103.2: Projekt an einem Kind angenommen';
  EXCEPTION WHEN check_violation THEN NULL;
  END;
END $$;

SELECT 'verify_103 ok' AS ergebnis;
