-- verify_104: Marke loeschen raeumt die Video-Werkbank mit. LAEUFT NUR in der zurueckgerollten migration_probe
-- (104 + verify_104 in einer Transaktion mit ROLLBACK) - nie gegen die echte Datenbank ausfuehren.
-- Probe-Marke probe_104 mit einem Auftrag im Auftragsbuch, einem Werk, einer Szene, einem Vorschlag und einem
-- Clip. now() steht in der Transaktion still: die Leihen werden per UPDATE gesetzt und wieder entfernt.
DO $$
DECLARE a uuid := gen_random_uuid(); s uuid; v text; h uuid; r jsonb;
BEGIN
  IF to_regprocedure('marketing.pult_mandant_loeschen(text, text, text)') IS NULL THEN
    RAISE EXCEPTION '104: pult_mandant_loeschen fehlt';
  END IF;
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler) VALUES ('probe_104', 'Probe 104', false, '{}');
  INSERT INTO auftrag.auftraege (id, von, an, laden, mandant, art, wurzel_id, frist_bis, stand)
    VALUES (a, 'sales', 'marketing', 'p104', 'probe_104', 'video', a, now() + interval '1 day', 'werkbank');
  INSERT INTO marketing.video_werke (auftrag, mandant) VALUES (a, 'probe_104');
  INSERT INTO marketing.video_szenen (auftrag, nr, stand) VALUES (a, 1, 'fertig') RETURNING id INTO s;
  v := marketing._video_kennung();
  INSERT INTO marketing.video_vorschlaege (kennung, auftrag, szene, tor, fassung, stand)
    VALUES (v, a, s, 'clip', 1, 'erledigt');
  INSERT INTO marketing.video_hf_clips (auftrag, art, nach_szene, nach_variante, versuch, prompt, modell, dauer_s, preis)
    VALUES (a, 'szene', s, 0, 1, 'Probe-Clip 104', 'kling3_0', 5, 10) RETURNING id INTO h;

  -- Szene ausgeliehen: abgelehnt, nichts weg
  UPDATE marketing.video_szenen SET stand = 'wird_erzeugt', vergeben_bis = now() + interval '5 min' WHERE id = s;
  BEGIN PERFORM marketing.pult_mandant_loeschen('probe_104', 'probe_104', 'verify_104');
    RAISE EXCEPTION '104: Marke mit ausgeliehener Szene wurde geloescht';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Ein Auftrag dieser Marke laeuft gerade%' THEN RAISE; END IF;
  END;
  UPDATE marketing.video_szenen SET stand = 'fertig', vergeben_bis = NULL WHERE id = s;

  -- Clip ausgeliehen (Bestellung laeuft): abgelehnt, nichts weg
  UPDATE marketing.video_hf_clips SET stand = 'bestellt', vergeben_bis = now() + interval '5 min' WHERE id = h;
  BEGIN PERFORM marketing.pult_mandant_loeschen('probe_104', 'probe_104', 'verify_104');
    RAISE EXCEPTION '104: Marke mit ausgeliehenem Clip wurde geloescht';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Ein Auftrag dieser Marke laeuft gerade%' THEN RAISE; END IF;
  END;
  UPDATE marketing.video_hf_clips SET stand = 'fertig', vergeben_bis = NULL WHERE id = h;
  IF NOT EXISTS (SELECT 1 FROM marketing.video_werke WHERE auftrag = a)
     OR NOT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_104') THEN
    RAISE EXCEPTION '104: abgelehntes Loeschen hat etwas entfernt';
  END IF;

  -- ohne Leihe: alles weg, je Tabelle genau eine Zeile gezaehlt
  r := marketing.pult_mandant_loeschen('probe_104', 'probe_104', 'verify_104');
  IF (r->>'video_hf_clips')::int <> 1 OR (r->>'video_vorschlaege')::int <> 1
     OR (r->>'video_szenen')::int <> 1 OR (r->>'video_werke')::int <> 1 THEN
    RAISE EXCEPTION '104: Zaehlung falsch: %', r;
  END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_hf_clips WHERE auftrag = a)
     OR EXISTS (SELECT 1 FROM marketing.video_vorschlaege WHERE auftrag = a)
     OR EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = a)
     OR EXISTS (SELECT 1 FROM marketing.video_werke WHERE auftrag = a OR mandant = 'probe_104')
     OR EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_104') THEN
    RAISE EXCEPTION '104: Reste der Werkbank stehen noch';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = a AND mandant = 'probe_104') THEN
    RAISE EXCEPTION '104: Zeile im Auftragsbuch wurde mitgeloescht';
  END IF;
  IF current_setting('session_replication_role') <> 'origin' THEN
    RAISE EXCEPTION '104: Trigger bleiben nach dem Loeschen aus';
  END IF;
  RAISE NOTICE 'verify_104 ok';
END $$;
