-- verify_109: Absagen einer Kampagne sagt auch ihre bestaetigten Beitraege ab. In einer Transaktion mit ROLLBACK
-- (migration_probe), auch auf der echten Datenbank. Direkt geschrieben wird nur die Probe-Firma; alles andere
-- laeuft ueber die Funktionen. Jede erwartete Ablehnung wird mit ihrem Satz geprueft.
DO $$
DECLARE
  k1 uuid; k2 uuid; k4 uuid; k5 uuid;
  b_v uuid; b_g uuid; b_s uuid; b_e uuid;    -- Kampagne k1: vorschlag, geplant, verschoben, erledigt
  a_g uuid; a_v uuid;                        -- zweite Kampagne k2 derselben Firma
  o_g uuid; o_v uuid;                        -- Planeintraege ohne Kampagne
  n_g uuid; n_v uuid;                        -- k4 fuer neu_planen
  s_g uuid; s_e uuid; s_v uuid;              -- k5 fuer kampagne_status
  r jsonb;
  s text;
  vorher text;
  unbeteiligt text;
BEGIN
  -- 109.7: Rechte. kampagne_entscheiden bleibt der Marketing-API vorbehalten (REVOKE wie in 103). Fuer
  -- kampagne_status steht weder in 095 noch in 103 ein REVOKE; dass 109 daran nichts aendert, prueft der
  -- Migrationstest (Vergleich vor und nach 109).
  IF has_function_privilege('public', 'marketing.kampagne_entscheiden(uuid, text, text)', 'EXECUTE') THEN
    RAISE EXCEPTION '109.7: kampagne_entscheiden ist fuer PUBLIC ausfuehrbar'; END IF;

  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler) VALUES ('probe_109', 'Probe 109', false, '{}');

  -- Kampagne k1: drei Beitraege bestaetigt, dann einer verschoben, einer erledigt, dazu ein neuer Vorschlag
  k1 := marketing.kampagne_vorschlagen('probe_109', 'Winteraktion', 'Mehr Vorbestellungen', 'sales', '{}',
          current_date, current_date + 20, 'Jetzt vorbestellen', 'Feiertage', ARRAY['sales', 'post', 'video'], '',
          'betreiber');
  b_g := marketing.kampagne_beitrag(k1, current_date + 1, 'sales', 'Nachfassen', 'Kontakte anrufen', 'agent');
  b_s := marketing.kampagne_beitrag(k1, current_date + 2, 'post', 'Auftakt', '', 'agent');
  b_e := marketing.kampagne_beitrag(k1, current_date + 3, 'post', 'Rueckblick', '', 'agent');
  r := marketing.kampagne_entscheiden(k1, 'bestaetigen', NULL);
  IF r <> '{"status": "geplant", "bestaetigt": 3, "abgesagt": 0}'::jsonb THEN
    RAISE EXCEPTION '109.1: Vorbereitung, bestaetigen falsch: %', r; END IF;
  PERFORM marketing.plan_aendern(b_s, 'verschoben', NULL, NULL, NULL, NULL);
  PERFORM marketing.plan_aendern(b_e, 'erledigt', NULL, NULL, NULL, NULL);
  b_v := marketing.kampagne_beitrag(k1, current_date + 4, 'video', 'Kurzfilm', '30 Sekunden', 'agent');
  IF (SELECT string_agg(status, ',' ORDER BY datum) FROM marketing.kampagnen_plan WHERE kampagne = k1)
     <> 'geplant,verschoben,erledigt,vorschlag'
     OR (SELECT status FROM marketing.kampagnen WHERE id = k1) <> 'geplant' THEN
    RAISE EXCEPTION '109.1: Vorbereitung, Staende falsch'; END IF;

  -- Zweite Kampagne k2 derselben Firma (ein bestaetigter Beitrag, ein Vorschlag) und Planeintraege ohne Kampagne
  k2 := marketing.kampagne_vorschlagen('probe_109', 'Fruehjahr', '', 'oeffentlich', '{}', current_date,
          current_date + 20, '', '', NULL, '', 'agent');
  a_g := marketing.kampagne_beitrag(k2, current_date + 1, 'post', 'Fruehjahrsgruss', '', 'agent');
  PERFORM marketing.kampagne_entscheiden(k2, 'bestaetigen', NULL);
  a_v := marketing.kampagne_beitrag(k2, current_date + 2, 'newsletter', 'Fruehjahrsbrief', '', 'agent');
  o_g := marketing.plan_anlegen('probe_109', current_date + 1, 'post', 'Ohne Kampagne', '', NULL, 'betreiber');
  o_v := marketing.plan_anlegen('probe_109', current_date + 2, 'post', 'Vorschlag ohne Kampagne', '', NULL, 'agent');
  unbeteiligt := (SELECT string_agg(id::text || '=' || status, ',' ORDER BY id) FROM marketing.kampagnen_plan
                   WHERE id IN (a_g, a_v, o_g, o_v));
  IF unbeteiligt <> (SELECT string_agg(id::text || '=' || st, ',' ORDER BY id)
                       FROM (VALUES (a_g, 'geplant'), (a_v, 'vorschlag'), (o_g, 'geplant'), (o_v, 'vorschlag'))
                            AS t(id, st)) THEN
    RAISE EXCEPTION '109.6: Vorbereitung, Staende falsch: %', unbeteiligt; END IF;

  -- 109.2 (vorher): der bestaetigte Sales-Schritt steht in plan_anstehend. plan_anstehend liefert alle Firmen und
  -- hoechstens 50 Zeilen: ist die Liste voll, nur ein Hinweis.
  IF NOT EXISTS (SELECT 1 FROM marketing.plan_anstehend(7) p
                  WHERE p.id = b_g AND p.mandant = 'probe_109' AND p.status = 'geplant') THEN
    IF (SELECT count(*) FROM marketing.plan_anstehend(7)) < 50 THEN
      RAISE EXCEPTION '109.2: plan_anstehend liefert den Sales-Schritt schon vor dem Absagen nicht'; END IF;
    RAISE NOTICE '109.2: plan_anstehend ist voll (50 Zeilen), Sales-Schritt vorher nicht pruefbar';
  END IF;

  -- 109.1: ablehnen sagt vorschlag, geplant und verschoben ab; erledigt bleibt
  r := marketing.kampagne_entscheiden(k1, 'ablehnen', NULL);
  IF r <> '{"status": "abgesagt", "bestaetigt": 0, "abgesagt": 3}'::jsonb
     OR (SELECT status FROM marketing.kampagnen WHERE id = k1) <> 'abgesagt'
     OR (SELECT count(*) FROM marketing.kampagnen_plan WHERE id IN (b_v, b_g, b_s) AND status = 'abgesagt') <> 3
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = b_e) <> 'erledigt' THEN
    RAISE EXCEPTION '109.1: ablehnen falsch: % / %', r,
      (SELECT string_agg(status, ',' ORDER BY datum) FROM marketing.kampagnen_plan WHERE kampagne = k1); END IF;

  -- 109.6: die zweite Kampagne und Planeintraege ohne Kampagne bleiben unberuehrt
  IF (SELECT string_agg(id::text || '=' || status, ',' ORDER BY id) FROM marketing.kampagnen_plan
       WHERE id IN (a_g, a_v, o_g, o_v)) <> unbeteiligt
     OR (SELECT status FROM marketing.kampagnen WHERE id = k2) <> 'geplant' THEN
    RAISE EXCEPTION '109.6: ablehnen hat fremde Beitraege veraendert'; END IF;

  -- 109.2: der abgesagte Sales-Schritt steht nicht mehr in plan_anstehend (nur die eigene Probe-Firma)
  IF EXISTS (SELECT 1 FROM marketing.plan_anstehend(7) p WHERE p.id = b_g AND p.mandant = 'probe_109') THEN
    RAISE EXCEPTION '109.2: abgesagter Sales-Schritt steht noch in plan_anstehend'; END IF;

  -- 109.3: zweites ablehnen wird mit dem bekannten Satz abgelehnt und aendert keinen Beitrag
  vorher := (SELECT string_agg(id::text || '=' || status, ',' ORDER BY id) FROM marketing.kampagnen_plan
              WHERE mandant = 'probe_109');
  BEGIN PERFORM marketing.kampagne_entscheiden(k1, 'ablehnen', NULL);
    RAISE EXCEPTION '109.3: zweites ablehnen angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Kampagne ist abgeschlossen oder abgesagt' THEN RAISE; END IF;
  END;
  IF (SELECT string_agg(id::text || '=' || status, ',' ORDER BY id) FROM marketing.kampagnen_plan
       WHERE mandant = 'probe_109') <> vorher THEN
    RAISE EXCEPTION '109.3: zweites ablehnen hat einen Beitrag veraendert'; END IF;

  -- 109.4: neu_planen sagt nur den Vorschlag ab, der bestaetigte Beitrag bleibt geplant
  k4 := marketing.kampagne_vorschlagen('probe_109', 'Sommerfest', '', 'oeffentlich', '{}', current_date,
          current_date + 20, '', '', NULL, '', 'agent');
  n_g := marketing.kampagne_beitrag(k4, current_date + 5, 'post', 'Einladung', '', 'agent');
  PERFORM marketing.kampagne_entscheiden(k4, 'bestaetigen', NULL);
  n_v := marketing.kampagne_beitrag(k4, current_date + 6, 'video', 'Rundgang', '', 'agent');
  r := marketing.kampagne_entscheiden(k4, 'neu_planen', 'Mehr Video');
  IF r <> '{"status": "in_planung", "bestaetigt": 0, "abgesagt": 1}'::jsonb
     OR (SELECT status FROM marketing.kampagnen WHERE id = k4) <> 'in_planung'
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = n_g) <> 'geplant'
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = n_v) <> 'abgesagt' THEN
    RAISE EXCEPTION '109.4: neu_planen falsch: %', r; END IF;

  -- 109.5: kampagne_status(..., 'abgesagt') auf einer laufenden Kampagne: geplant und vorschlag abgesagt,
  -- erledigt bleibt; andere Kampagnen und Planeintraege ohne Kampagne bleiben
  k5 := marketing.kampagne_vorschlagen('probe_109', 'Herbstmarkt', '', 'oeffentlich', '{}', current_date,
          current_date + 20, '', '', NULL, '', 'agent');
  s_g := marketing.kampagne_beitrag(k5, current_date + 7, 'post', 'Ankuendigung', '', 'agent');
  s_e := marketing.kampagne_beitrag(k5, current_date + 8, 'post', 'Erinnerung', '', 'agent');
  PERFORM marketing.kampagne_entscheiden(k5, 'bestaetigen', NULL);
  PERFORM marketing.kampagne_status(k5, 'laeuft');
  PERFORM marketing.plan_aendern(s_e, 'erledigt', NULL, NULL, NULL, NULL);
  s_v := marketing.kampagne_beitrag(k5, current_date + 9, 'video', 'Rueckschau', '', 'agent');
  s := marketing.kampagne_status(k5, 'abgesagt');
  IF s <> 'abgesagt'
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = s_g) <> 'abgesagt'
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = s_v) <> 'abgesagt'
     OR (SELECT status FROM marketing.kampagnen_plan WHERE id = s_e) <> 'erledigt' THEN
    RAISE EXCEPTION '109.5: kampagne_status abgesagt falsch: %',
      (SELECT string_agg(status, ',' ORDER BY datum) FROM marketing.kampagnen_plan WHERE kampagne = k5); END IF;
  IF (SELECT string_agg(id::text || '=' || status, ',' ORDER BY id) FROM marketing.kampagnen_plan
       WHERE id IN (a_g, a_v, o_g, o_v)) <> unbeteiligt THEN
    RAISE EXCEPTION '109.6: kampagne_status abgesagt hat fremde Beitraege veraendert'; END IF;
  -- zweites kampagne_status(..., 'abgesagt'): kein Beitrag wechselt den Stand
  vorher := (SELECT string_agg(id::text || '=' || status, ',' ORDER BY id) FROM marketing.kampagnen_plan
              WHERE mandant = 'probe_109');
  IF marketing.kampagne_status(k5, 'abgesagt') <> 'abgesagt'
     OR (SELECT string_agg(id::text || '=' || status, ',' ORDER BY id) FROM marketing.kampagnen_plan
          WHERE mandant = 'probe_109') <> vorher THEN
    RAISE EXCEPTION '109.5: zweites kampagne_status abgesagt hat einen Beitrag veraendert'; END IF;
  -- kampagne_status(..., 'laeuft') auf einer anderen Kampagne aendert keinen Beitrag
  IF marketing.kampagne_status(k2, 'laeuft') <> 'laeuft'
     OR (SELECT string_agg(id::text || '=' || status, ',' ORDER BY id) FROM marketing.kampagnen_plan
          WHERE mandant = 'probe_109') <> vorher THEN
    RAISE EXCEPTION '109.5: kampagne_status laeuft hat einen Beitrag veraendert'; END IF;
  BEGIN PERFORM marketing.kampagne_status(gen_random_uuid(), 'abgesagt');
    RAISE EXCEPTION '109.5: unbekannte Kampagne angenommen';
  EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'Unbekannte Kampagne' THEN RAISE; END IF;
  END;

  RAISE NOTICE 'verify_109 ok';
END $$;
