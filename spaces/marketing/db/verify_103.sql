-- verify_103: ausgeschriebene Kampagne, ein Ja, Sales-Schritte. In einer Transaktion mit ROLLBACK (migration_probe).
-- Loescht die Probe-Marke nicht ueber das Pult (alles wird zurueckgerollt), damit es auch auf einer kleinen
-- Wegwerf-Datenbank laeuft. Jede erwartete Ablehnung wird mit ihrem Satz geprueft.
DO $$
DECLARE
  k1 uuid; k2 uuid; k3 uuid;
  b1 uuid; b2 uuid; b3 uuid; b4 uuid; b5 uuid; bs uuid;
  kz marketing.kampagnen;
  r jsonb;
  s text;
  w text;
BEGIN
  -- 103.1: Spalten und Checks (die alten, von Postgres benannten Checks auf status und art sind weg)
  IF (SELECT count(*) FROM information_schema.columns
       WHERE table_schema = 'marketing' AND table_name = 'kampagnen' AND is_nullable = 'NO'
         AND column_name IN ('kernbotschaft', 'anlass', 'kanaele', 'wunsch')) <> 4 THEN
    RAISE EXCEPTION '103.1: neue Spalten fehlen oder sind nullbar'; END IF;
  IF (SELECT count(*) FROM pg_constraint
       WHERE contype = 'c' AND conrelid = 'marketing.kampagnen'::regclass
         AND conname IN ('kampagnen_status_chk', 'kampagnen_kernbotschaft_chk', 'kampagnen_anlass_chk',
                         'kampagnen_wunsch_chk', 'kampagnen_kanaele_chk')) <> 5
     OR NOT EXISTS (SELECT 1 FROM pg_constraint
                     WHERE contype = 'c' AND conrelid = 'marketing.kampagnen_plan'::regclass
                       AND conname = 'kampagnen_plan_art_chk') THEN
    RAISE EXCEPTION '103.1: Checks unter festem Namen fehlen'; END IF;
  IF (SELECT count(*) FROM pg_constraint con
        JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = con.conkey[1]
       WHERE con.contype = 'c' AND cardinality(con.conkey) = 1
         AND ((con.conrelid = 'marketing.kampagnen'::regclass AND a.attname = 'status')
           OR (con.conrelid = 'marketing.kampagnen_plan'::regclass AND a.attname = 'art'))) <> 2 THEN
    RAISE EXCEPTION '103.1: alter Check auf status oder art steht noch'; END IF;

  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler) VALUES ('probe_103', 'Probe 103', false, '{}');

  -- 103.2: kampagne_vorschlagen legt in_planung an, mit den ausgeschriebenen Feldern (doppelte Kanaele fallen weg)
  k1 := marketing.kampagne_vorschlagen('probe_103', 'Winteraktion', 'Mehr Vorbestellungen', 'sales',
          '{"stufen": ["contacted", "replied"], "art": "alle"}', current_date, current_date + 20,
          'Jetzt vorbestellen, an den Feiertagen entspannt abholen.', 'Feiertage',
          ARRAY['newsletter', 'video', 'newsletter', 'sales'], 'Bitte kurz und freundlich', 'betreiber');
  SELECT * INTO kz FROM marketing.kampagnen WHERE id = k1;
  IF kz.status <> 'in_planung' OR kz.kernbotschaft <> 'Jetzt vorbestellen, an den Feiertagen entspannt abholen.'
     OR kz.anlass <> 'Feiertage' OR kz.kanaele <> ARRAY['newsletter', 'video', 'sales']
     OR kz.wunsch <> 'Bitte kurz und freundlich' OR kz.angelegt_von <> 'betreiber'
     OR kz.filter <> '{"stufen": ["contacted", "replied"], "art": "alle"}'::jsonb THEN
    RAISE EXCEPTION '103.2: kampagne_vorschlagen falsch angelegt: %', row_to_json(kz); END IF;
  BEGIN PERFORM marketing.kampagne_vorschlagen('probe_103', 'X', '', 'sales', '{"stufen": ["irgendwann"]}',
          current_date, current_date, '', '', NULL, '', 'betreiber');
    RAISE EXCEPTION '103.2: falsche Stufe angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Stufe unbekannt' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_vorschlagen('probe_103', 'X', '', 'sales', '{"stufen": "contacted"}',
          current_date, current_date, '', '', NULL, '', 'betreiber');
    RAISE EXCEPTION '103.2: Stufen ohne Liste angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Stufe unbekannt' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_vorschlagen('probe_103', 'X', '', 'sales', '{"art": "verein"}',
          current_date, current_date, '', '', NULL, '', 'betreiber');
    RAISE EXCEPTION '103.2: falsche Art der Kontakte angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Art der Kontakte unbekannt' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_vorschlagen('probe_103', 'X', '', 'sales', '{}',
          current_date, current_date, '', '', ARRAY['fax'], '', 'betreiber');
    RAISE EXCEPTION '103.2: falscher Kanal angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kanal unbekannt' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_vorschlagen('probe_103', 'X', '', 'sales', '{}',
          current_date, current_date, repeat('x', 501), '', NULL, '', 'betreiber');
    RAISE EXCEPTION '103.2: zu lange Kernbotschaft angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kernbotschaft zu lang' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_vorschlagen('probe_103', 'X', '', 'sales', '{}',
          current_date, current_date, '', repeat('x', 301), NULL, '', 'betreiber');
    RAISE EXCEPTION '103.2: zu langer Anlass angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Anlass zu lang' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_vorschlagen('probe_103', 'X', '', 'sales', '{}',
          current_date, current_date, '', '', NULL, repeat('x', 1001), 'betreiber');
    RAISE EXCEPTION '103.2: zu langer Wunsch angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Wunsch zu lang' THEN RAISE; END IF;
  END;

  -- 103.3: kampagne_aendern - NULL laesst stehen, Zeitraum gegen Beitraege, Filter wird zusammengefuehrt
  s := marketing.kampagne_aendern(k1, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, false);
  IF s <> 'in_planung' OR EXISTS (SELECT 1 FROM marketing.kampagnen WHERE id = k1
       AND (name, ziel, kernbotschaft, anlass, kanaele, zielgruppe, filter, von, bis, wunsch)
           IS DISTINCT FROM (kz.name, kz.ziel, kz.kernbotschaft, kz.anlass, kz.kanaele, kz.zielgruppe,
                             kz.filter, kz.von, kz.bis, kz.wunsch)) THEN
    RAISE EXCEPTION '103.3: NULL hat etwas geaendert'; END IF;
  s := marketing.kampagne_aendern(k1, NULL, NULL, 'Vorbestellen lohnt sich', NULL, NULL, NULL, NULL, NULL, NULL,
                                  true);
  IF s <> 'in_planung' OR NOT EXISTS (SELECT 1 FROM marketing.kampagnen WHERE id = k1
       AND kernbotschaft = 'Vorbestellen lohnt sich' AND anlass = 'Feiertage' AND name = 'Winteraktion'
       AND kanaele = ARRAY['newsletter', 'video', 'sales']) THEN
    RAISE EXCEPTION '103.3: Aendern eines Feldes falsch'; END IF;
  BEGIN PERFORM marketing.kampagne_aendern(k1, NULL, NULL, NULL, NULL, ARRAY['video', 'fax'], NULL, NULL, NULL,
                                           NULL, false);
    RAISE EXCEPTION '103.3: falscher Kanal beim Aendern angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kanal unbekannt' THEN RAISE; END IF;
  END;

  -- Beitrag der Art sales (vom Agenten: vorschlag) und ein abgesagter Beitrag
  b1 := marketing.kampagne_beitrag(k1, current_date + 5, 'sales', 'Persoenlich ansprechen',
                                   'die Kontakte ohne Einwilligung anrufen', 'agent');
  IF (SELECT art || '/' || status || '/' || kampagne FROM marketing.kampagnen_plan WHERE id = b1)
     <> 'sales/vorschlag/' || k1 THEN RAISE EXCEPTION '103.3: Beitrag der Art sales falsch angelegt'; END IF;
  b2 := marketing.kampagne_beitrag(k1, current_date + 1, 'post', 'Auftakt', '', 'agent');
  PERFORM marketing.plan_aendern(b2, 'abgesagt', NULL, NULL, NULL, NULL);
  BEGIN PERFORM marketing.kampagne_aendern(k1, NULL, NULL, NULL, NULL, NULL, NULL, NULL, current_date + 10, NULL,
                                           false);
    RAISE EXCEPTION '103.3: Zeitraum ohne Beitrag angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Zeitraum schliesst Beitraege aus' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_aendern(k1, NULL, NULL, NULL, NULL, NULL, NULL, NULL, current_date + 9,
                                           current_date + 8, false);
    RAISE EXCEPTION '103.3: Ende vor Beginn angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Das Ende liegt vor dem Beginn' THEN RAISE; END IF;
  END;
  -- der abgesagte Beitrag (Tag +1) haelt den Zeitraum nicht fest
  PERFORM marketing.kampagne_aendern(k1, NULL, NULL, NULL, NULL, NULL, NULL, NULL, current_date + 3,
                                     current_date + 20, false);
  IF (SELECT von FROM marketing.kampagnen WHERE id = k1) <> current_date + 3 THEN
    RAISE EXCEPTION '103.3: Zeitraum nicht geaendert'; END IF;

  -- Altbestand (wie vor der Migration angelegt): leere neue Felder, fremder Schluessel im Filter bleibt
  k2 := marketing.kampagne_anlegen('probe_103', 'Altbestand', 'Termine', 'sales', '{"beziehung": "kunde"}',
                                   current_date, current_date + 30, 'betreiber');
  IF NOT EXISTS (SELECT 1 FROM marketing.kampagnen WHERE id = k2 AND kernbotschaft = '' AND anlass = ''
                   AND kanaele = '{}' AND wunsch = '') THEN
    RAISE EXCEPTION '103.3: Altbestand ohne leere Vorgaben'; END IF;
  PERFORM marketing.kampagne_aendern(k2, 'Altbestand neu', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, false);
  IF (SELECT filter FROM marketing.kampagnen WHERE id = k2) <> '{"beziehung": "kunde"}'::jsonb THEN
    RAISE EXCEPTION '103.3: Speichern anderer Felder hat den Filter veraendert'; END IF;
  PERFORM marketing.kampagne_aendern(k2, NULL, NULL, NULL, NULL, NULL, NULL, '{"stufen": ["contacted"]}', NULL,
                                     NULL, false);
  IF (SELECT filter FROM marketing.kampagnen WHERE id = k2)
     <> '{"beziehung": "kunde", "stufen": ["contacted"]}'::jsonb THEN
    RAISE EXCEPTION '103.3: Filter nicht zusammengefuehrt: %', (SELECT filter FROM marketing.kampagnen WHERE id = k2);
  END IF;
  BEGIN PERFORM marketing.kampagne_aendern(k2, NULL, NULL, NULL, NULL, NULL, NULL, '{"stufen": ["irgendwann"]}',
                                           NULL, NULL, false);
    RAISE EXCEPTION '103.3: falsche Stufe beim Aendern angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Stufe unbekannt' THEN RAISE; END IF;
  END;

  -- 103.4: kampagne_planung_fertig nur aus in_planung; p_nur_offen sperrt vorschlag, der Mensch darf aendern
  IF marketing.kampagne_planung_fertig(k1) <> 'vorschlag' THEN RAISE EXCEPTION '103.4: nicht vorschlag'; END IF;
  BEGIN PERFORM marketing.kampagne_planung_fertig(k1);
    RAISE EXCEPTION '103.4: planung_fertig aus vorschlag angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne ist nicht in Planung' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_aendern(k1, NULL, NULL, 'Agent ueberschreibt', NULL, NULL, NULL, NULL, NULL,
                                           NULL, true);
    RAISE EXCEPTION '103.4: Agent hat vorschlag geaendert';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne ist nicht in Planung' THEN RAISE; END IF;
  END;
  IF marketing.kampagne_aendern(k1, NULL, NULL, 'Jetzt vorbestellen', NULL, NULL, NULL, NULL, NULL, NULL, false)
     <> 'vorschlag' THEN RAISE EXCEPTION '103.4: Mensch durfte vorschlag nicht aendern'; END IF;
  BEGIN PERFORM marketing.kampagne_planung_fertig(gen_random_uuid());
    RAISE EXCEPTION '103.4: unbekannte Kampagne angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne unbekannt' THEN RAISE; END IF;
  END;

  -- 103.5: kampagne_entscheiden
  r := marketing.kampagne_entscheiden(k1, 'bestaetigen', NULL);
  IF r <> '{"status": "geplant", "bestaetigt": 1, "abgesagt": 0}'::jsonb
     OR (SELECT status FROM marketing.kampagnen WHERE id = k1) <> 'geplant'
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = b1) <> 'geplant'
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = b2) <> 'abgesagt' THEN
    RAISE EXCEPTION '103.5: bestaetigen falsch: %', r; END IF;
  -- zweiter Klick: wirkungslos, Stand bleibt
  r := marketing.kampagne_entscheiden(k1, 'bestaetigen', NULL);
  IF r <> '{"status": "geplant", "bestaetigt": 0, "abgesagt": 0}'::jsonb
     OR (SELECT status FROM marketing.kampagnen WHERE id = k1) <> 'geplant' THEN
    RAISE EXCEPTION '103.5: zweites bestaetigen nicht wirkungslos: %', r; END IF;
  -- der Agent kommt zu spaet: nichts wird ueberschrieben
  BEGIN PERFORM marketing.kampagne_planung_fertig(k1);
    RAISE EXCEPTION '103.5: planung_fertig nach bestaetigen angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne ist nicht in Planung' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_aendern(k1, NULL, NULL, 'Agent ueberschreibt', NULL, NULL, NULL, NULL, NULL,
                                           NULL, true);
    RAISE EXCEPTION '103.5: Agent hat geplant geaendert';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne ist nicht in Planung' THEN RAISE; END IF;
  END;
  IF (SELECT kernbotschaft || '/' || status FROM marketing.kampagnen WHERE id = k1)
     <> 'Jetzt vorbestellen/geplant' THEN RAISE EXCEPTION '103.5: zu spaeter Agent hat etwas veraendert'; END IF;

  -- laeuft bleibt laeuft; nachgereichter Vorschlag wird bestaetigt
  PERFORM marketing.kampagne_status(k1, 'laeuft');
  b3 := marketing.kampagne_beitrag(k1, current_date + 6, 'video', 'Kurzfilm aus der Backstube',
                                   '30 Sekunden, hochkant', 'agent');
  r := marketing.kampagne_entscheiden(k1, 'bestaetigen', '');
  IF r <> '{"status": "laeuft", "bestaetigt": 1, "abgesagt": 0}'::jsonb
     OR (SELECT status FROM marketing.kampagnen WHERE id = k1) <> 'laeuft'
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = b3) <> 'geplant' THEN
    RAISE EXCEPTION '103.5: bestaetigen aus laeuft falsch: %', r; END IF;

  -- neu_planen: offene Vorschlaege abgesagt, bestaetigte bleiben, Wunsch ersetzt (leerer Wunsch laesst stehen)
  b4 := marketing.kampagne_beitrag(k1, current_date + 7, 'newsletter', 'Adventsbrief', 'Gutschein', 'agent');
  r := marketing.kampagne_entscheiden(k1, 'neu_planen', 'Mehr Video, weniger Text');
  IF r <> '{"status": "in_planung", "bestaetigt": 0, "abgesagt": 1}'::jsonb
     OR (SELECT status || '/' || wunsch FROM marketing.kampagnen WHERE id = k1)
        <> 'in_planung/Mehr Video, weniger Text'
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = b4) <> 'abgesagt'
     OR (SELECT count(*) FROM marketing.kampagnen_plan WHERE id IN (b1, b3) AND status = 'geplant') <> 2 THEN
    RAISE EXCEPTION '103.5: neu_planen falsch: %', r; END IF;
  r := marketing.kampagne_entscheiden(k1, 'neu_planen', '   ');
  IF r <> '{"status": "in_planung", "bestaetigt": 0, "abgesagt": 0}'::jsonb
     OR (SELECT wunsch FROM marketing.kampagnen WHERE id = k1) <> 'Mehr Video, weniger Text' THEN
    RAISE EXCEPTION '103.5: leerer Wunsch hat ersetzt: %', r; END IF;
  BEGIN PERFORM marketing.kampagne_entscheiden(k1, 'neu_planen', repeat('x', 1001));
    RAISE EXCEPTION '103.5: zu langer Wunsch angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Wunsch zu lang' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_entscheiden(k1, 'vielleicht', NULL);
    RAISE EXCEPTION '103.5: unbekannte Wahl angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Wahl unbekannt' THEN RAISE; END IF;
  END;
  BEGIN PERFORM marketing.kampagne_entscheiden(gen_random_uuid(), 'bestaetigen', NULL);
    RAISE EXCEPTION '103.5: unbekannte Kampagne angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne unbekannt' THEN RAISE; END IF;
  END;

  -- ablehnen: Kampagne abgesagt, offene Vorschlaege abgesagt. Die Zahl ist mindestens 1: vor 109 nur der
  -- Vorschlag, ab 109 auch die bestaetigten Beitraege (verify_103 gilt vor und nach 109).
  b5 := marketing.kampagne_beitrag(k1, current_date + 8, 'aktion', 'Gutscheinaktion', '', 'agent');
  r := marketing.kampagne_entscheiden(k1, 'ablehnen', NULL);
  IF r->>'status' IS DISTINCT FROM 'abgesagt' OR (r->>'bestaetigt') IS DISTINCT FROM '0'
     OR coalesce((r->>'abgesagt')::int, 0) < 1
     OR (SELECT status FROM marketing.kampagnen WHERE id = k1) <> 'abgesagt'
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = b5) <> 'abgesagt' THEN
    RAISE EXCEPTION '103.5: ablehnen falsch: %', r; END IF;
  -- verbotene Staende: abgesagt und abgeschlossen
  FOREACH w IN ARRAY ARRAY['bestaetigen', 'ablehnen', 'neu_planen'] LOOP
    BEGIN PERFORM marketing.kampagne_entscheiden(k1, w, NULL);
      RAISE EXCEPTION '103.5: % aus abgesagt angenommen', w;
    EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne ist abgeschlossen oder abgesagt' THEN RAISE; END IF;
    END;
  END LOOP;
  BEGIN PERFORM marketing.kampagne_aendern(k1, 'Noch einmal', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, false);
    RAISE EXCEPTION '103.5: abgesagte Kampagne geaendert';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne ist abgeschlossen oder abgesagt' THEN RAISE; END IF;
  END;
  PERFORM marketing.kampagne_status(k2, 'abgeschlossen');
  BEGIN PERFORM marketing.kampagne_entscheiden(k2, 'ablehnen', NULL);
    RAISE EXCEPTION '103.5: ablehnen aus abgeschlossen angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne ist abgeschlossen oder abgesagt' THEN RAISE; END IF;
  END;

  -- 103.6: kein Beitrag zu einer abgesagten Kampagne
  BEGIN PERFORM marketing.kampagne_beitrag(k1, current_date + 9, 'post', 'Zu spaet', '', 'agent');
    RAISE EXCEPTION '103.6: Beitrag zu abgesagter Kampagne angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne ist abgeschlossen oder abgesagt' THEN RAISE; END IF;
  END;

  -- 103.7: kampagne_status kennt vorschlag; bestaetigen direkt aus in_planung; plan_anstehend liefert den
  -- Sales-Schritt. Zielgruppe ausserhalb von sales: der Filter wird nicht geprueft.
  k3 := marketing.kampagne_vorschlagen('probe_103', 'Fruehjahr', '', 'oeffentlich', '{"stufen": ["irgendwann"]}',
          current_date, current_date + 10, '', '', NULL, NULL, 'agent');
  IF marketing.kampagne_status(k3, 'vorschlag') <> 'vorschlag' THEN
    RAISE EXCEPTION '103.7: kampagne_status nimmt vorschlag nicht'; END IF;
  PERFORM marketing.kampagne_status(k3, 'in_planung');
  bs := marketing.kampagne_beitrag(k3, current_date, 'sales', 'Nachfassen', 'Kontakte ohne Einwilligung anrufen',
                                   'agent');
  r := marketing.kampagne_entscheiden(k3, 'bestaetigen', NULL);
  IF r <> '{"status": "geplant", "bestaetigt": 1, "abgesagt": 0}'::jsonb THEN
    RAISE EXCEPTION '103.7: bestaetigen aus in_planung falsch: %', r; END IF;
  -- plan_anstehend liefert alle Firmen und hoechstens 50 Zeilen: ist die Liste voll, kann der Schritt hinter
  -- fremden Eintraegen liegen. Dann nur ein Hinweis, kein Fehler.
  IF NOT EXISTS (SELECT 1 FROM marketing.plan_anstehend(1) p
                  WHERE p.id = bs AND p.art = 'sales' AND p.status = 'geplant' AND p.mandant = 'probe_103') THEN
    IF (SELECT count(*) FROM marketing.plan_anstehend(1)) < 50 THEN
      RAISE EXCEPTION '103.7: plan_anstehend liefert den Sales-Schritt nicht';
    END IF;
    RAISE NOTICE '103.7: plan_anstehend ist voll (50 Zeilen), Sales-Schritt nicht pruefbar';
  END IF;

  RAISE NOTICE 'verify_103 ok';
END $$;
