-- verify_117: Video-Setup je Marke (117). Klammert sich selbst in BEGIN ... ROLLBACK und aendert darum nie etwas.
-- Ueber scripts/migration_probe (117 + verify_117) werden die Zeilen BEGIN; und ROLLBACK; herausgenommen, dann laeuft
-- alles in der umschliessenden Transaktion mit ROLLBACK. Kein COMMIT, kein VACUUM.
-- Zwei Probe-Marken p117a und p117b (aktiv, direkt eingefuegt). Fremde Zeilen beruehrt die Probe nur in der
-- Transaktion: video_gemeldet_setzen ersetzt die gemeldeten Stimmen, Ordner und Foliensaetze, der Besitzer von tux
-- wird kurz umgeschrieben; das ROLLBACK stellt beides wieder her.
-- 117.1 Tabellen, Spalten und Sperre der Kennung allgemein, 117.2 Funktionen und Rechte, 117.3 Startwert,
-- 117.4 Wirkung (Setup, Figuren, gesperrte Figuren des Hauses, Meldung, nicht mehr gemeldete Stimme, Skill, Vorschlag,
-- Clip), 117.5 Marke loeschen.
BEGIN;

-- 117.1: Tabellen, Fremdschluessel der Wahl (ON DELETE SET NULL), Spalte figur je Clip
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['video_figuren', 'video_setup', 'video_gemeldet', 'video_figur_vorschlaege'] LOOP
    IF NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'marketing' AND table_name = t) THEN
      RAISE EXCEPTION 'verify_117: (1) Tabelle % fehlt', t; END IF;
  END LOOP;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                  WHERE conrelid = 'marketing.video_setup'::regclass AND contype = 'f'
                    AND confrelid = 'marketing.video_figuren'::regclass AND confdeltype = 'n') THEN
    RAISE EXCEPTION 'verify_117: (1) video_setup.figur ohne ON DELETE SET NULL'; END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'marketing' AND table_name = 'video_szenen' AND column_name = 'figur'
                    AND data_type = 'text' AND is_nullable = 'YES' AND column_default IS NULL) THEN
    RAISE EXCEPTION 'verify_117: (1) video_szenen.figur fehlt oder falsch'; END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'marketing' AND table_name = 'video_setup' AND column_name = 'figur_verloren'
                    AND data_type = 'text' AND is_nullable = 'YES' AND column_default IS NULL) THEN
    RAISE EXCEPTION 'verify_117: (1) video_setup.figur_verloren fehlt oder falsch'; END IF;
  IF (SELECT count(*) FROM information_schema.columns
       WHERE table_schema = 'marketing' AND table_name = 'video_setup' AND is_nullable = 'YES'
         AND column_default IS NULL
         AND ((column_name = 'ordner_von' AND data_type = 'text')
              OR (column_name = 'ordner_am' AND data_type = 'timestamp with time zone'))) <> 2 THEN
    RAISE EXCEPTION 'verify_117: (1) video_setup.ordner_von oder ordner_am fehlt oder falsch'; END IF;
END $$;

-- 117.1: Kennung allgemein an den Marken gesperrt (sie heisst in der Meldung der Skills "fuer alle Marken")
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'allgemein') THEN
    RAISE EXCEPTION 'verify_117: (1) eine Marke traegt die reservierte Kennung allgemein'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                  WHERE conrelid = 'marketing.mandanten'::regclass AND conname = 'mandanten_id_nicht_allgemein'
                    AND contype = 'c' AND convalidated) THEN
    RAISE EXCEPTION 'verify_117: (1) Sperre mandanten_id_nicht_allgemein fehlt'; END IF;
END $$;
DO $$
DECLARE c text;
BEGIN
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung_stand)
  VALUES ('allgemein', 'Probe 117 allgemein', false, '{}', '{}', '{}');
  RAISE EXCEPTION 'verify_117: (1) Marke allgemein angelegt';
EXCEPTION WHEN check_violation THEN
  GET STACKED DIAGNOSTICS c = CONSTRAINT_NAME;
  IF c IS DISTINCT FROM 'mandanten_id_nicht_allgemein' THEN RAISE; END IF;
END $$;

-- 117.2: Funktionen da, Rueckgabetyp, nur fuer den Besitzer (wie 116); Tabellen ebenso zu
DO $$
DECLARE f record; t text; r text;
BEGIN
  FOR f IN SELECT * FROM (VALUES
      ('marketing.video_figur_nutzbar(text, text)', 'boolean'),
      ('marketing.video_foliensatz_sichtbar(text, text)', 'boolean'),
      ('marketing.video_setup_lesen(text)', 'jsonb'),
      ('marketing.video_setup_speichern(text, text, text, boolean, text, text)', 'jsonb'),
      ('marketing.video_setup_ordner_zuteilen(text, text[], text[], text)', 'jsonb'),
      ('marketing.video_setup_skill_setzen(text, text, text, text)', 'jsonb'),
      ('marketing.video_gemeldet_setzen(text, jsonb)', 'integer'),
      ('marketing.video_figuren_fuer(text)', 'jsonb'),
      ('marketing.video_figur_anlegen(text, text, text, smallint, text, text, text)', 'text'),
      ('marketing.video_figur_freigabe_setzen(text, text, boolean, text)', 'integer'),
      ('marketing.video_figur_loeschen(text, text, text)', 'integer'),
      ('marketing.video_figur_besitzer_setzen(text, text, boolean, text)', 'boolean'),
      ('marketing.video_figur_vorschlag_anlegen(text, text, text, text, text)', 'uuid'),
      ('marketing.video_figur_vorschlag_stand(uuid, text, text, text)', 'boolean'),
      ('marketing.video_clip_figur_setzen(uuid, integer, text)', 'boolean')) v(sig, rueck) LOOP
    IF to_regprocedure(f.sig) IS NULL THEN RAISE EXCEPTION 'verify_117: (2) Funktion fehlt: %', f.sig; END IF;
    IF (SELECT prorettype::regtype::text FROM pg_proc WHERE oid = to_regprocedure(f.sig)) IS DISTINCT FROM f.rueck THEN
      RAISE EXCEPTION 'verify_117: (2) % gibt nicht % zurueck', f.sig, f.rueck; END IF;
    FOREACH r IN ARRAY ARRAY['public', 'anon', 'authenticated', 'sales_app'] LOOP
      IF (r = 'public' OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r))
         AND has_function_privilege(r, f.sig, 'EXECUTE') THEN
        RAISE EXCEPTION 'verify_117: (2) % darf % ausfuehren', r, f.sig; END IF;
    END LOOP;
  END LOOP;
  -- die Fassung eines frueheren Stands (acht Parameter, mit den Ordnern) ist weg
  IF to_regprocedure('marketing.video_setup_speichern(text, text, text, boolean, text, text[], text[], text)')
     IS NOT NULL THEN
    RAISE EXCEPTION 'verify_117: (2) alte video_setup_speichern mit Ordnern liegt noch'; END IF;
  FOREACH t IN ARRAY ARRAY['video_figuren', 'video_setup', 'video_gemeldet', 'video_figur_vorschlaege'] LOOP
    FOREACH r IN ARRAY ARRAY['public', 'anon', 'authenticated', 'sales_app'] LOOP
      IF (r = 'public' OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r))
         AND has_table_privilege(r, 'marketing.' || t, 'SELECT, INSERT, UPDATE, DELETE') THEN
        RAISE EXCEPTION 'verify_117: (2) % darf Tabelle % lesen oder schreiben', r, t; END IF;
    END LOOP;
  END LOOP;
END $$;

-- 117.3: Startwert tux (Quelle haus, drei Bilder, Schild, Nennung). Der Besitzer kann nach der Ausroll-Liste gesetzt sein.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM marketing.video_figuren
                  WHERE kennung = 'tux' AND name = 'Tux' AND art = 'mundbilder' AND quelle = 'haus' AND bilder = 3
                    AND schild = 'KI-Figur' AND nennung = 'Tux von Larry Ewing' AND fassung = '') THEN
    RAISE EXCEPTION 'verify_117: (3) tux fehlt oder falsch'; END IF;
END $$;

-- Probe-Marken
INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung_stand)
VALUES ('p117a', 'Probe 117 A', true, '{}', '{}', '{}'), ('p117b', 'Probe 117 B', true, '{}', '{}', '{}');

-- 117.4: Wirkung
DO $$
DECLARE r jsonb; n int; v uuid; k text;
BEGIN
  -- leeres Setup, ohne Zeile; figuren_gesperrt nach der Regel gezaehlt (tux kann nach der Ausroll-Liste einer Marke
  -- gehoeren)
  r := marketing.video_setup_lesen('p117a');
  IF r - 'figuren_gesperrt' IS DISTINCT FROM jsonb_build_object('foliensatz', NULL::text,
       'figur', NULL::jsonb, 'ohne_figur', false, 'stimme', NULL::text, 'bild_ordner', '[]'::jsonb,
       'code_ordner', '[]'::jsonb, 'skills', '{}'::jsonb, 'hinweise', '[]'::jsonb)
     OR r->'figuren_gesperrt' IS DISTINCT FROM coalesce((SELECT jsonb_agg(kennung ORDER BY kennung)
          FROM marketing.video_figuren WHERE quelle = 'haus' AND besitzer IS NOT NULL AND besitzer <> 'p117a'
            AND NOT freigegeben), '[]'::jsonb) THEN
    RAISE EXCEPTION 'verify_117: (4) leeres Setup falsch %', r; END IF;
  -- Ordner teilt der Betreiber zu, nur gemeldete; Speichern laesst sie samt ordner_von und ordner_am stehen
  PERFORM marketing.video_gemeldet_setzen('bild_ordner', '[{"kennung": "p117_bilder"}]');
  r := marketing.video_setup_ordner_zuteilen('p117a', '{p117_bilder}', '{}', 'verify_117 Ausrollen');
  IF r->'bild_ordner' IS DISTINCT FROM '["p117_bilder"]'::jsonb OR r->'code_ordner' <> '[]'::jsonb THEN
    RAISE EXCEPTION 'verify_117: (4) zuteilen %', r; END IF;
  BEGIN
    PERFORM marketing.video_setup_ordner_zuteilen('p117a', '{p117_fremd}', '{}', 'verify_117');
    RAISE EXCEPTION 'verify_117: (4) nicht gemeldeter Ordner angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Video-Setup: Ungültiger Ordner-Name.' THEN RAISE; END IF;
  END;
  -- eigene Figur anlegen und speichern
  k := marketing.video_figur_anlegen('p117_fig', 'Probe', 'p117a', 3::smallint, repeat('a', 64), NULL, 'verify_117');
  IF k IS DISTINCT FROM 'p117_fig' OR NOT marketing.video_figur_nutzbar('p117_fig', 'p117a')
     OR marketing.video_figur_nutzbar('p117_fig', 'p117b') THEN
    RAISE EXCEPTION 'verify_117: (4) anlegen oder nutzbar falsch'; END IF;
  r := marketing.video_setup_speichern('p117a', 'erklaer', 'p117_fig', false, 'standard', 'verify_117');
  IF r IS DISTINCT FROM marketing.video_setup_lesen('p117a') OR r->>'foliensatz' IS DISTINCT FROM 'erklaer'
     OR r->'figur'->>'kennung' IS DISTINCT FROM 'p117_fig' OR r->>'stimme' IS DISTINCT FROM 'standard'
     OR r->'bild_ordner' IS DISTINCT FROM '["p117_bilder"]'::jsonb OR r->'hinweise' <> '[]'::jsonb THEN
    RAISE EXCEPTION 'verify_117: (4) speichern %', r; END IF;
  IF NOT EXISTS (SELECT 1 FROM marketing.video_setup WHERE mandant = 'p117a' AND ordner_von = 'verify_117 Ausrollen'
                    AND ordner_am IS NOT NULL AND geaendert_von = 'verify_117') THEN
    RAISE EXCEPTION 'verify_117: (4) ordner_von nach Speichern falsch'; END IF;
  -- fremde Figur: erst nach Freigabe waehlbar; zuruecknehmen zeigt null mit Hinweis
  BEGIN
    PERFORM marketing.video_setup_speichern('p117b', NULL, 'p117_fig', false, NULL, 'verify_117');
    RAISE EXCEPTION 'verify_117: (4) fremde Figur angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Video-Setup: Diese Figur ist für die Marke nicht wählbar.' THEN RAISE; END IF;
  END;
  IF marketing.video_figur_freigabe_setzen('p117_fig', 'p117a', true, 'verify_117') <> 0 THEN
    RAISE EXCEPTION 'verify_117: (4) Freigabe zaehlt falsch'; END IF;
  PERFORM marketing.video_setup_speichern('p117b', NULL, 'p117_fig', false, NULL, 'verify_117');
  -- die andere Marke sieht die Figur mit eigen false, nie ihren Besitzer
  r := marketing.video_figuren_fuer('p117b');
  IF NOT r->'waehlbar' @> '[{"kennung": "p117_fig", "eigen": false}]'::jsonb OR strpos(r::text, 'p117a') > 0
     OR strpos(marketing.video_setup_lesen('p117b')::text, 'p117a') > 0
     OR NOT marketing.video_figuren_fuer('p117a')->'eigene' @> '[{"kennung": "p117_fig", "eigen": true}]'::jsonb THEN
    RAISE EXCEPTION 'verify_117: (4) Figuren nennen den Besitzer %', r; END IF;
  IF marketing.video_figur_freigabe_setzen('p117_fig', 'p117a', false, 'verify_117') <> 1 THEN
    RAISE EXCEPTION 'verify_117: (4) Zuruecknehmen zaehlt falsch'; END IF;
  r := marketing.video_setup_lesen('p117b');
  IF r->'figur' <> 'null'::jsonb OR r->'hinweise' <> '["figur_nicht_mehr_erlaubt"]'::jsonb
     OR r->'figuren_gesperrt' ? 'p117_fig' THEN
    RAISE EXCEPTION 'verify_117: (4) Hinweis fehlt %', r; END IF;
  IF (marketing.video_figuren_fuer('p117a')->'eigene'->0->>'gewaehlt_von')::int <> 1 THEN
    RAISE EXCEPTION 'verify_117: (4) gewaehlt_von falsch'; END IF;
  -- Meldung: Stimme des Kontos und Foliensatz erst nach Meldung waehlbar; ein ungueltiger Eintrag lehnt alles ab
  n := marketing.video_gemeldet_setzen('stimme', '[{"kennung": "P117Probe0001", "name": "Probe",
         "angaben": {"art": "premade", "sprache": "de", "probe": ""}}]');
  IF n <> 1 THEN RAISE EXCEPTION 'verify_117: (4) Meldung Stimme'; END IF;
  -- Foliensatz: allen (allgemein) oder einer Marke; fuer jede andere gilt er als nicht gemeldet
  n := marketing.video_gemeldet_setzen('foliensatz', '[{"kennung": "p117_satz", "angaben": {"format": "reel",
         "mandant": "allgemein"}}, {"kennung": "p117_satz_b", "angaben": {"format": "reel", "mandant": "p117b"}}]');
  IF n <> 2 THEN RAISE EXCEPTION 'verify_117: (4) Meldung Foliensatz'; END IF;
  IF NOT marketing.video_foliensatz_sichtbar('p117a', 'p117_satz')
     OR marketing.video_foliensatz_sichtbar('p117a', 'p117_satz_b')
     OR NOT marketing.video_foliensatz_sichtbar('p117b', 'p117_satz_b') THEN
    RAISE EXCEPTION 'verify_117: (4) Foliensatz sichtbar falsch'; END IF;
  BEGIN
    PERFORM marketing.video_setup_speichern('p117a', 'p117_satz_b', NULL, false, NULL, 'verify_117');
    RAISE EXCEPTION 'verify_117: (4) fremder Foliensatz angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Video-Setup: Unbekannter Foliensatz.' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM marketing.video_gemeldet_setzen('foliensatz', '[{"kennung": "p117_satz", "angaben": {"format": "reel"}}]');
    RAISE EXCEPTION 'verify_117: (4) Foliensatz ohne mandant angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Meldung: Ungültiger Eintrag.' THEN RAISE; END IF;
  END;
  r := marketing.video_setup_speichern('p117a', 'p117_satz', NULL, true, 'konto:P117Probe0001', 'verify_117');
  IF r->>'stimme' IS DISTINCT FROM 'konto:P117Probe0001' OR r->>'foliensatz' IS DISTINCT FROM 'p117_satz'
     OR r->>'ohne_figur' IS DISTINCT FROM 'true' THEN
    RAISE EXCEPTION 'verify_117: (4) gemeldete Werte nicht gespeichert %', r; END IF;
  BEGIN
    PERFORM marketing.video_gemeldet_setzen('stimme', '[{"kennung": "P117Probe0002", "angaben": {"probe": "http://x"}}]');
    RAISE EXCEPTION 'verify_117: (4) http-Probe angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Meldung: Ungültiger Eintrag.' THEN RAISE; END IF;
  END;
  IF NOT EXISTS (SELECT 1 FROM marketing.video_gemeldet WHERE art = 'stimme' AND kennung = 'P117Probe0001') THEN
    RAISE EXCEPTION 'verify_117: (4) abgelehnte Meldung hat geschrieben'; END IF;
  -- die gewaehlte Stimme des Kontos wird nicht mehr gemeldet: sie bleibt, mit Hinweis; unveraendert speichern geht,
  -- eine neue nicht gemeldete Wahl nicht, auch nicht die gespeicherte Stimme einer anderen Marke
  PERFORM marketing.video_gemeldet_setzen('stimme', '[{"kennung": "P117Probe0002", "name": "Probe 2"}]');
  r := marketing.video_setup_lesen('p117a');
  IF r->>'stimme' IS DISTINCT FROM 'konto:P117Probe0001'
     OR r->'hinweise' IS DISTINCT FROM '["stimme_nicht_gemeldet"]'::jsonb THEN
    RAISE EXCEPTION 'verify_117: (4) Stimme nicht mehr gemeldet %', r; END IF;
  BEGIN
    r := marketing.video_setup_speichern('p117a', 'p117_satz', NULL, true, 'konto:P117Probe0001', 'verify_117');
  EXCEPTION WHEN raise_exception THEN
    RAISE EXCEPTION 'verify_117: (4) unveraenderte Stimme abgelehnt (%)', SQLERRM;
  END;
  BEGIN
    PERFORM marketing.video_setup_speichern('p117a', 'p117_satz', NULL, true, 'konto:P117Probe0003', 'verify_117');
    RAISE EXCEPTION 'verify_117: (4) neue, nicht gemeldete Stimme angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Video-Setup: Unbekannte Stimme.' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM marketing.video_setup_speichern('p117b', NULL, NULL, false, 'konto:P117Probe0001', 'verify_117');
    RAISE EXCEPTION 'verify_117: (4) Stimme einer anderen Marke angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Video-Setup: Unbekannte Stimme.' THEN RAISE; END IF;
  END;
  PERFORM marketing.video_gemeldet_setzen('stimme', '[{"kennung": "P117Probe0001", "name": "Probe"}]');
  IF marketing.video_setup_lesen('p117a')->'hinweise' ? 'stimme_nicht_gemeldet' THEN
    RAISE EXCEPTION 'verify_117: (4) Hinweis nach erneuter Meldung'; END IF;
  -- Skill je Format: nur ein sichtbarer
  r := marketing.video_setup_skill_setzen('p117a', 'erklaervideo', 'p117_satz', 'verify_117');
  IF r->'skills' IS DISTINCT FROM '{"erklaervideo": "p117_satz"}'::jsonb THEN
    RAISE EXCEPTION 'verify_117: (4) Skill %', r; END IF;
  BEGIN
    PERFORM marketing.video_setup_skill_setzen('p117a', 'reel', 'p117_satz_b', 'verify_117');
    RAISE EXCEPTION 'verify_117: (4) fremder Skill angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Video-Setup: Unbekannter Foliensatz.' THEN RAISE; END IF;
  END;
  -- der Skill gehoert jetzt der anderen Marke: Foliensatz null, Skill fehlt, Hinweise ohne Namen; die Wahl bleibt
  PERFORM marketing.video_gemeldet_setzen('foliensatz', '[{"kennung": "p117_satz", "angaben": {"format": "reel",
            "mandant": "p117b"}}]');
  r := marketing.video_setup_lesen('p117a');
  IF r->'foliensatz' <> 'null'::jsonb OR r->'skills' <> '{}'::jsonb
     OR r->'hinweise' <> '["foliensatz_nicht_gemeldet", "skill_nicht_gemeldet"]'::jsonb OR strpos(r::text, 'p117b') > 0
     OR (SELECT foliensatz FROM marketing.video_setup WHERE mandant = 'p117a') IS DISTINCT FROM 'p117_satz' THEN
    RAISE EXCEPTION 'verify_117: (4) nicht sichtbarer Skill %', r; END IF;
  r := marketing.video_setup_skill_setzen('p117a', 'erklaervideo', NULL, 'verify_117');
  IF r->'skills' <> '{}'::jsonb OR (SELECT skills FROM marketing.video_setup WHERE mandant = 'p117a') <> '{}'::jsonb THEN
    RAISE EXCEPTION 'verify_117: (4) Skill nicht geloescht'; END IF;
  -- Vorschlag
  v := marketing.video_figur_vorschlag_anlegen('p117a', 'Probe-Figur', 'Probe', '', 'verify_117');
  IF NOT marketing.video_figuren_fuer('p117a')->'vorschlaege' @> jsonb_build_array(jsonb_build_object('id', v)) THEN
    RAISE EXCEPTION 'verify_117: (4) Vorschlag nicht gelistet'; END IF;
  IF NOT marketing.video_figur_vorschlag_stand(v, 'p117a', 'verworfen', 'verify_117')
     OR marketing.video_figur_vorschlag_stand(v, 'p117a', 'erledigt', 'verify_117') THEN
    RAISE EXCEPTION 'verify_117: (4) Vorschlag-Stand'; END IF;
  -- Figur loeschen: Haus nie, Ablage nur der Besitzer
  IF marketing.video_figur_besitzer_setzen('p117_fig', 'p117b', true, 'verify_117') THEN
    RAISE EXCEPTION 'verify_117: (4) Besitzer einer Ablage-Figur umgeschrieben'; END IF;
  k := marketing.video_figur_anlegen('p117_fig2', 'Probe 2', 'p117b', 1::smallint, repeat('b', 64), '', 'verify_117');
  -- p117a waehlt sie; nach dem Loeschen sieht p117a den Hinweis, bis sie neu speichert
  PERFORM marketing.video_figur_freigabe_setzen('p117_fig2', 'p117b', true, 'verify_117');
  PERFORM marketing.video_setup_speichern('p117a', NULL, 'p117_fig2', false, NULL, 'verify_117');
  n := marketing.video_figur_loeschen('p117_fig2', 'p117b', 'verify_117');
  IF n <> 1 OR EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = 'p117_fig2') THEN
    RAISE EXCEPTION 'verify_117: (4) loeschen'; END IF;
  r := marketing.video_setup_lesen('p117a');
  IF r->'figur' <> 'null'::jsonb OR r->'hinweise' <> '["figur_nicht_mehr_erlaubt"]'::jsonb THEN
    RAISE EXCEPTION 'verify_117: (4) Hinweis nach Loeschen fehlt %', r; END IF;
  r := marketing.video_setup_speichern('p117a', NULL, NULL, false, NULL, 'verify_117');
  IF r->'hinweise' <> '[]'::jsonb THEN RAISE EXCEPTION 'verify_117: (4) Hinweis nach Speichern %', r; END IF;
  -- Figur je Clip: unbekannte Szene und falscher Name aendern nichts
  IF marketing.video_clip_figur_setzen(md5('verify_117/unbekannt')::uuid, 0, 'tux')
     OR marketing.video_clip_figur_setzen(md5('verify_117/unbekannt')::uuid, 0, 'Gross') THEN
    RAISE EXCEPTION 'verify_117: (4) Clip-Figur angenommen'; END IF;
  -- fuer 117.5: tux gehoert kurz p117a
  IF NOT marketing.video_figur_besitzer_setzen('tux', 'p117a', false, 'verify_117') THEN
    RAISE EXCEPTION 'verify_117: (4) Besitzer von tux'; END IF;
  -- gesperrte Figuren des Hauses: p117b sieht tux (Besitzer p117a, nicht freigegeben), p117a nicht; die hochgeladene
  -- p117_fig (gerade zurueckgenommen) und der Besitzer stehen nie dort
  IF NOT marketing.video_setup_lesen('p117b')->'figuren_gesperrt' @> '["tux"]'::jsonb
     OR marketing.video_setup_lesen('p117a')->'figuren_gesperrt' ? 'tux'
     OR marketing.video_setup_lesen('p117b')->'figuren_gesperrt' ? 'p117_fig'
     OR strpos(marketing.video_setup_lesen('p117b')::text, 'p117a') > 0 THEN
    RAISE EXCEPTION 'verify_117: (4) figuren_gesperrt %', marketing.video_setup_lesen('p117b'); END IF;
  -- p117b waehlt wieder die (freigegebene) Ablage-Figur von p117a
  PERFORM marketing.video_figur_freigabe_setzen('p117_fig', 'p117a', true, 'verify_117');
  PERFORM marketing.video_figur_vorschlag_anlegen('p117a', 'Probe-Figur 2', '', '', 'verify_117');
END $$;

-- 117.5: Marke loeschen raeumt Setup, Vorschlaege und Ablage-Figuren; die Wahl anderer Marken wird leer und als
-- verloren vermerkt (Hinweis beim Lesen), tux wird frei
DO $$
DECLARE r jsonb;
BEGIN
  r := marketing.pult_mandant_loeschen('p117a', 'p117a', 'verify_117');
  IF r ?| ARRAY['video_setup', 'video_figuren', 'video_figur_vorschlaege'] OR r->>'mandant' IS DISTINCT FROM 'p117a' THEN
    RAISE EXCEPTION 'verify_117: (5) Antwort %', r; END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_setup WHERE mandant = 'p117a')
     OR EXISTS (SELECT 1 FROM marketing.video_figur_vorschlaege WHERE mandant = 'p117a')
     OR EXISTS (SELECT 1 FROM marketing.video_figuren WHERE besitzer = 'p117a' OR kennung = 'p117_fig') THEN
    RAISE EXCEPTION 'verify_117: (5) Zeilen der Marke bleiben'; END IF;
  IF (SELECT figur FROM marketing.video_setup WHERE mandant = 'p117b') IS NOT NULL THEN
    RAISE EXCEPTION 'verify_117: (5) Wahl zeigt auf geloeschte Figur'; END IF;
  IF (SELECT figur_verloren FROM marketing.video_setup WHERE mandant = 'p117b') IS DISTINCT FROM 'p117_fig' THEN
    RAISE EXCEPTION 'verify_117: (5) figur_verloren nicht gesetzt'; END IF;
  r := marketing.video_setup_lesen('p117b');
  IF r->'figur' <> 'null'::jsonb OR r->'hinweise' <> '["figur_nicht_mehr_erlaubt"]'::jsonb
     OR r->'figuren_gesperrt' ? 'tux' THEN
    RAISE EXCEPTION 'verify_117: (5) Hinweis fehlt oder tux gesperrt %', r; END IF;
  IF NOT EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = 'tux' AND besitzer IS NULL AND freigegeben) THEN
    RAISE EXCEPTION 'verify_117: (5) tux nicht frei'; END IF;
  IF current_setting('session_replication_role') <> 'origin' THEN
    RAISE EXCEPTION 'verify_117: (5) replica-Modus bleibt'; END IF;
END $$;

DO $$ BEGIN
  RAISE NOTICE 'verify_117 ok';
END $$;

ROLLBACK;
