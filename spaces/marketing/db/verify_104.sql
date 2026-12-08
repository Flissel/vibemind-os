-- verify_104: Marke loeschen raeumt die Video-Werkbank mit. LAEUFT NUR in der zurueckgerollten migration_probe
-- (104 + verify_104 in einer Transaktion mit ROLLBACK) - nie gegen die echte Datenbank ausfuehren.
-- Probe-Marke probe_104 mit einem Werk-Auftrag im Auftragsbuch (werkbank), einem Werk, einer Szene, einem Vorschlag
-- und einem Clip; dazu Auftraege der Marke (offen, in_arbeit mit abgelaufener Leihe, erzeugt, wartet_freigabe,
-- fertig, an sales) und einer anderen Marke (probe_104_andere). now() steht in der Transaktion still: die Leihen
-- werden per UPDATE gesetzt und wieder entfernt. Laeuft als Rolle supabase_admin wie die Pult-API (dort
-- Superuser: beweist nichts fuer schwaechere Rollen). Die Zeilensperre vor der Pruefung (FOR UPDATE) braucht
-- eine zweite Sitzung und ist hier nicht pruefbar; sie steht im statischen Test.
DO $$
DECLARE a uuid := gen_random_uuid(); o_offen uuid := gen_random_uuid(); o_alt uuid := gen_random_uuid();
        o_erzeugt uuid := gen_random_uuid(); o_frei uuid := gen_random_uuid();
        o_fertig uuid := gen_random_uuid(); o_sales uuid := gen_random_uuid(); o_andere uuid := gen_random_uuid();
        s uuid; v text; h uuid; r jsonb; n_verlauf int;
BEGIN
  IF to_regprocedure('marketing.pult_mandant_loeschen(text, text, text)') IS NULL THEN
    RAISE EXCEPTION '104: pult_mandant_loeschen fehlt';
  END IF;
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler) VALUES ('probe_104', 'Probe 104', false, '{}');
  INSERT INTO auftrag.auftraege (id, von, an, laden, mandant, art, wurzel_id, frist_bis, stand, vergeben_bis) VALUES
    (a, 'sales', 'marketing', 'p104', 'probe_104', 'video', a, now() + interval '1 day', 'werkbank', NULL),
    (o_offen, 'sales', 'marketing', 'p104', 'probe_104', 'video', o_offen, now() + interval '1 day', 'offen', NULL),
    (o_alt, 'sales', 'marketing', 'p104', 'probe_104', 'reel', o_alt, now() + interval '1 day', 'in_arbeit',
     now() - interval '1 min'),
    (o_erzeugt, 'sales', 'marketing', 'p104', 'probe_104', 'video', o_erzeugt, now() + interval '1 day', 'erzeugt',
     NULL),
    (o_frei, 'sales', 'marketing', 'p104', 'probe_104', 'reel', o_frei, now() + interval '1 day', 'wartet_freigabe',
     NULL),
    (o_fertig, 'sales', 'marketing', 'p104', 'probe_104', 'video', o_fertig, now() + interval '1 day', 'fertig', NULL),
    (o_sales, 'marketing', 'sales', 'p104', 'probe_104', 'reel', o_sales, now() + interval '1 day', 'offen', NULL),
    (o_andere, 'sales', 'marketing', 'p104', 'probe_104_andere', 'video', o_andere, now() + interval '1 day',
     'offen', NULL);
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

  -- Clip bestellt, Leihe abgelaufen (Nummer vermerkt, bei Higgsfield bezahlt): abgelehnt
  UPDATE marketing.video_hf_clips SET vergeben_bis = now() - interval '1 min', hf_auftrag = 'probe104nummer'
   WHERE id = h;
  BEGIN PERFORM marketing.pult_mandant_loeschen('probe_104', 'probe_104', 'verify_104');
    RAISE EXCEPTION '104: Marke mit bestelltem Clip ohne Leihe wurde geloescht';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Ein Auftrag dieser Marke laeuft gerade%' THEN RAISE; END IF;
  END;

  -- Clip nicht bestellt, aber ausgeliehen: abgelehnt
  UPDATE marketing.video_hf_clips SET stand = 'fertig', hf_auftrag = NULL, vergeben_bis = now() + interval '5 min'
   WHERE id = h;
  BEGIN PERFORM marketing.pult_mandant_loeschen('probe_104', 'probe_104', 'verify_104');
    RAISE EXCEPTION '104: Marke mit ausgeliehenem fertigem Clip wurde geloescht';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Ein Auftrag dieser Marke laeuft gerade%' THEN RAISE; END IF;
  END;
  UPDATE marketing.video_hf_clips SET vergeben_bis = NULL WHERE id = h;

  -- Auftrag der Marke im Auftragsbuch ausgeliehen (der Arbeiter haelt ihn): abgelehnt
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '5 min' WHERE id = o_offen;
  BEGIN PERFORM marketing.pult_mandant_loeschen('probe_104', 'probe_104', 'verify_104');
    RAISE EXCEPTION '104: Marke mit ausgeliehenem Auftrag im Auftragsbuch wurde geloescht';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Ein Auftrag dieser Marke laeuft gerade%' THEN RAISE; END IF;
  END;
  UPDATE auftrag.auftraege SET stand = 'offen', vergeben_bis = NULL WHERE id = o_offen;

  IF NOT EXISTS (SELECT 1 FROM marketing.video_werke WHERE auftrag = a)
     OR NOT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_104')
     OR (SELECT stand FROM auftrag.auftraege WHERE id = o_alt) <> 'in_arbeit'
     OR (SELECT stand FROM auftrag.auftraege WHERE id = a) <> 'werkbank' THEN
    RAISE EXCEPTION '104: abgelehntes Loeschen hat etwas veraendert';
  END IF;
  n_verlauf := (SELECT cardinality(verlauf) FROM auftrag.auftraege WHERE id = o_offen);

  -- ohne Leihe: alles weg, je Tabelle genau eine Zeile gezaehlt, offene Auftraege geschlossen
  r := marketing.pult_mandant_loeschen('probe_104', 'probe_104', 'verify_104');
  IF (r->>'video_hf_clips')::int <> 1 OR (r->>'video_vorschlaege')::int <> 1
     OR (r->>'video_szenen')::int <> 1 OR (r->>'video_werke')::int <> 1
     OR (r->>'auftraege_geschlossen')::int <> 5 THEN
    RAISE EXCEPTION '104: Zaehlung falsch: %', r;
  END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_hf_clips WHERE auftrag = a)
     OR EXISTS (SELECT 1 FROM marketing.video_vorschlaege WHERE auftrag = a)
     OR EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = a)
     OR EXISTS (SELECT 1 FROM marketing.video_werke WHERE auftrag = a OR mandant = 'probe_104')
     OR EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_104') THEN
    RAISE EXCEPTION '104: Reste der Werkbank stehen noch';
  END IF;
  -- Werk-Auftrag (werkbank): Zeile steht noch, geschlossen, ein Eintrag im Verlauf
  IF NOT EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = a AND mandant = 'probe_104' AND stand = 'fehler'
                   AND fehler = 'Marke geloescht' AND vergeben_bis IS NULL AND cardinality(verlauf) = 1
                   AND verlauf[1]->>'stand' = 'fehler' AND verlauf[1]->>'fehler' = 'Marke geloescht') THEN
    RAISE EXCEPTION '104: Werk-Auftrag im Auftragsbuch mitgeloescht oder nicht geschlossen: %',
      (SELECT to_jsonb(x) FROM auftrag.auftraege x WHERE id = a);
  END IF;
  -- vorher offener Auftrag an Marketing: steht noch, geschlossen mit Grund und einem Eintrag mehr im Verlauf
  IF NOT EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = o_offen AND stand = 'fehler'
                   AND fehler = 'Marke geloescht' AND vergeben_bis IS NULL
                   AND cardinality(verlauf) = n_verlauf + 1
                   AND verlauf[cardinality(verlauf)]->>'stand' = 'fehler'
                   AND verlauf[cardinality(verlauf)]->>'fehler' = 'Marke geloescht') THEN
    RAISE EXCEPTION '104: offener Auftrag nicht geschlossen: %',
      (SELECT to_jsonb(x) FROM auftrag.auftraege x WHERE id = o_offen);
  END IF;
  IF (SELECT stand || '/' || fehler FROM auftrag.auftraege WHERE id = o_alt) <> 'fehler/Marke geloescht' THEN
    RAISE EXCEPTION '104: in_arbeit-Auftrag mit abgelaufener Leihe nicht geschlossen';
  END IF;
  -- erzeugt und wartet_freigabe: ebenfalls geschlossen, mit Eintrag im Verlauf
  IF (SELECT count(*) FROM auftrag.auftraege WHERE id IN (o_erzeugt, o_frei) AND stand = 'fehler'
        AND fehler = 'Marke geloescht' AND cardinality(verlauf) = 1
        AND verlauf[1]->>'stand' = 'fehler' AND verlauf[1]->>'fehler' = 'Marke geloescht') <> 2 THEN
    RAISE EXCEPTION '104: erzeugt/wartet_freigabe nicht geschlossen';
  END IF;
  -- fertiger Auftrag der Marke (Endstand): unberuehrt
  IF NOT EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = o_fertig AND stand = 'fertig' AND fehler IS NULL
                   AND cardinality(verlauf) = 0) THEN
    RAISE EXCEPTION '104: fertiger Auftrag wurde veraendert';
  END IF;
  -- Auftrag der Marke an einen anderen Empfaenger und Auftrag einer anderen Marke: unberuehrt
  IF NOT EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = o_sales AND stand = 'offen' AND fehler IS NULL
                   AND cardinality(verlauf) = 0)
     OR NOT EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = o_andere AND stand = 'offen' AND fehler IS NULL
                   AND cardinality(verlauf) = 0) THEN
    RAISE EXCEPTION '104: fremder Auftrag wurde veraendert';
  END IF;
  IF current_setting('session_replication_role') <> 'origin' THEN
    RAISE EXCEPTION '104: Trigger bleiben nach dem Loeschen aus';
  END IF;
  RAISE NOTICE 'verify_104 ok';
END $$;
