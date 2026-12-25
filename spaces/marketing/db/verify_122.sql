-- verify_122.sql — Nachweise fuer 122_bildbeitrag.sql. Laeuft nur ueber migration_probe (eine Transaktion,
-- ROLLBACK) - aendert nichts. Eigene Probe-Marke probe_122; "in Arbeit" wird direkt gesetzt.
BEGIN;

-- 0) Struktur und Rechte
DO $$ BEGIN
  IF to_regprocedure('marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid)') IS NULL THEN
    RAISE EXCEPTION 'PROBE: verteiler_bildbeitrag_anlegen fehlt'; END IF;
  IF to_regprocedure('marketing.pult_bild_einsetzen(uuid, jsonb, text)') IS NULL
     OR to_regprocedure('marketing.pult_bild_einsetzen(uuid, jsonb, text, jsonb)') IS NULL THEN
    RAISE EXCEPTION 'PROBE: pult_bild_einsetzen mit 3 und 4 Argumenten fehlt'; END IF;
  IF to_regprocedure('marketing._pult_bild_einsetzen_vor122(uuid, jsonb, text)') IS NULL
     OR to_regprocedure('marketing._pult_bild_einsetzen_vor080(uuid, jsonb, text)') IS NULL THEN
    RAISE EXCEPTION 'PROBE: Huelle aus 080 oder Original aus 063 fehlt'; END IF;
  IF (SELECT count(*) FROM pg_proc WHERE pronamespace = 'marketing'::regnamespace
       AND proname = 'pult_bild_einsetzen') <> 2 THEN
    RAISE EXCEPTION 'PROBE: nicht genau zwei pult_bild_einsetzen'; END IF;
  IF pg_get_functiondef('marketing.pult_bild_einsetzen(uuid, jsonb, text)'::regprocedure)
       NOT LIKE '%_pult_bild_einsetzen_vor122(p_auftrag, p_ergebnis, p_befund)%' THEN
    RAISE EXCEPTION 'PROBE: die Huelle ruft die Fassung vor 122 nicht'; END IF;
  IF pg_get_functiondef('marketing._pult_bild_einsetzen_vor122(uuid, jsonb, text)'::regprocedure)
       NOT LIKE '%_pult_bild_einsetzen_vor080%' THEN
    RAISE EXCEPTION 'PROBE: _pult_bild_einsetzen_vor122 ist nicht die Huelle aus 080'; END IF;
  IF has_function_privilege('public', 'marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid)', 'EXECUTE') THEN
    RAISE EXCEPTION 'PROBE: verteiler_bildbeitrag_anlegen ist fuer PUBLIC ausfuehrbar'; END IF;
END $$;

-- Probe-Daten: eine Marke, eine laufende Kampagne, ein Eintrag post und ein Eintrag newsletter
INSERT INTO marketing.mandanten (id, name, aktiv) VALUES ('probe_122', 'Probe 122', false), ('probe_122b', 'Probe 122 B', false);
INSERT INTO marketing.kampagnen (mandant, name, zielgruppe, von, bis, status)
VALUES ('probe_122', 'Probe 122', 'oeffentlich', current_date, current_date + 7, 'laeuft');
INSERT INTO marketing.kampagnen_plan (mandant, datum, art, titel, notiz, status, angelegt_von, kampagne)
SELECT 'probe_122', current_date, a, 'Probe 122 ' || a, 'Notiz', 'geplant', 'betreiber', k.id
  FROM marketing.kampagnen k, unnest(ARRAY['post', 'newsletter']) a WHERE k.mandant = 'probe_122';
CREATE TEMP TABLE _dok AS SELECT '{
 "root":{"type":"EmailLayout","data":{"backdropColor":"#F5F4F0","canvasColor":"#FFFFFF","textColor":"#1C1B18","childrenIds":["titel","bild","text"]}},
 "titel":{"type":"Heading","data":{"style":{},"props":{"text":"Probe 122","level":"h1"}}},
 "bild":{"type":"Image","data":{"style":{},"props":{"url":"medien:platzhalter-1x1.png","alt":"","width":552,"height":552}}},
 "text":{"type":"Text","data":{"style":{},"props":{"text":"Probe"}}}
}'::jsonb AS d;

-- 1) Anlegen: Inhalt post, Fassung 1, Bildauftrag system, Verweis im Eintrag; zweimal, fremde Marke, falsche Art
DO $$ DECLARE p uuid; pn uuid; i uuid; r record; BEGIN
  SELECT id INTO p FROM marketing.kampagnen_plan WHERE mandant = 'probe_122' AND art = 'post';
  SELECT id INTO pn FROM marketing.kampagnen_plan WHERE mandant = 'probe_122' AND art = 'newsletter';
  BEGIN
    PERFORM marketing.verteiler_bildbeitrag_anlegen('probe_122b', 'Probe', (SELECT d FROM _dok), p);
    RAISE EXCEPTION 'PROBE: fremde Marke angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Bildbeitrag: Der Eintrag gehoert zu einer anderen Marke%' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM marketing.verteiler_bildbeitrag_anlegen('probe_122', 'Probe', (SELECT d FROM _dok), pn);
    RAISE EXCEPTION 'PROBE: Eintrag newsletter angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Bildbeitrag: Nur fuer Eintraege der Art post%' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM marketing.verteiler_bildbeitrag_anlegen('probe_122', 'Probe',
              jsonb_set((SELECT d FROM _dok), '{bild,data,props,url}', '"medien:logo.png"'), p);
    RAISE EXCEPTION 'PROBE: Dokument ohne leeren Bildplatz angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Bildbeitrag: Es braucht genau einen leeren Bildplatz%' THEN RAISE; END IF;
  END;
  i := marketing.verteiler_bildbeitrag_anlegen('probe_122', 'Probe 122', (SELECT d FROM _dok), p);
  SELECT x.art, x.status, x.mandant INTO r FROM marketing.inhalte x WHERE x.id = i;
  IF r.art <> 'post' OR r.status <> 'entwurf' OR r.mandant <> 'probe_122' THEN
    RAISE EXCEPTION 'PROBE: Inhalt falsch angelegt'; END IF;
  IF (SELECT count(*) FROM marketing.inhalt_fassungen WHERE inhalt = i AND fassung = 1 AND format = 'bloecke') <> 1 THEN
    RAISE EXCEPTION 'PROBE: Fassung 1 fehlt'; END IF;
  IF (SELECT count(*) FROM marketing.bild_auftraege WHERE inhalt = i AND status = 'offen' AND urheber = 'system'
        AND grund_fassung = 1 AND nur_leere) <> 1 THEN
    RAISE EXCEPTION 'PROBE: Bildauftrag fehlt'; END IF;
  IF (SELECT inhalt FROM marketing.kampagnen_plan WHERE id = p) IS DISTINCT FROM i THEN
    RAISE EXCEPTION 'PROBE: Verweis im Eintrag fehlt'; END IF;
  BEGIN
    PERFORM marketing.verteiler_bildbeitrag_anlegen('probe_122', 'Probe 122', (SELECT d FROM _dok), p);
    RAISE EXCEPTION 'PROBE: zweiter Bildbeitrag fuer denselben Eintrag angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Bildbeitrag: Der Eintrag hat schon einen Inhalt%' THEN RAISE; END IF;
  END;
END $$;

-- 2) Einsetzen beim Bildbeitrag: naechste Fassung mit dem Bild, Auftrag fertig mit Befund
DO $$ DECLARE i uuid; b uuid; j jsonb; BEGIN
  SELECT inhalt INTO i FROM marketing.kampagnen_plan WHERE mandant = 'probe_122' AND art = 'post';
  SELECT id INTO b FROM marketing.bild_auftraege WHERE inhalt = i;
  UPDATE marketing.bild_auftraege SET status = 'in_arbeit', vergeben_bis = now() + interval '10 minutes' WHERE id = b;
  BEGIN
    PERFORM marketing.pult_bild_einsetzen(b, '{"bild":"medien:../boese.jpg"}', '');
    RAISE EXCEPTION 'PROBE: ungueltiger Bildname angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Ungueltiger Bildname%' THEN RAISE; END IF;
  END;
  j := marketing.pult_bild_einsetzen(b, '{"bild":"medien:nl-0123abcd-bild.jpg"}', 'Probe', '{}');
  IF (j->>'fassung')::int IS DISTINCT FROM 2 OR j->'eingesetzt' <> '["bild"]'::jsonb THEN
    RAISE EXCEPTION 'PROBE: Einsetzen beim Bildbeitrag: %', j; END IF;
  IF (SELECT bloecke #>> '{bild,data,props,url}' FROM marketing.inhalt_fassungen WHERE inhalt = i AND fassung = 2)
       IS DISTINCT FROM 'medien:nl-0123abcd-bild.jpg' THEN
    RAISE EXCEPTION 'PROBE: Bild steht nicht in Fassung 2'; END IF;
  IF (SELECT status || '|' || befund FROM marketing.bild_auftraege WHERE id = b) IS DISTINCT FROM 'fertig|Probe' THEN
    RAISE EXCEPTION 'PROBE: Bildauftrag nicht fertig mit Befund'; END IF;
END $$;

-- 3) Newsletter: die Huelle ruft das Original (gespeichert ueber pult_bloecke_speichern, Fassung 2)
DO $$ DECLARE n uuid; b uuid; j jsonb; BEGIN
  INSERT INTO marketing.inhalte (mandant, art, titel) VALUES ('probe_122', 'newsletter', 'Probe 122 Newsletter')
  RETURNING id INTO n;
  INSERT INTO marketing.inhalt_fassungen (inhalt, fassung, felder, layout, layout_fassung, urheber, format, bloecke)
  VALUES (n, 1, '{"betreff":"Probe","vorschautext":""}', 'dunkel',
          (SELECT fassung FROM marketing.layout_vorlagen WHERE name = 'dunkel'), 'betreiber', 'bloecke',
          (SELECT d FROM _dok));
  b := marketing.pult_bild_auftrag(n, NULL, true, '', 'system');
  UPDATE marketing.bild_auftraege SET status = 'in_arbeit', vergeben_bis = now() + interval '10 minutes' WHERE id = b;
  j := marketing.pult_bild_einsetzen(b, '{"bild":"medien:nl-4567abcd-bild.jpg"}', '');
  IF (j->>'fassung')::int IS DISTINCT FROM 2 OR j->'eingesetzt' <> '["bild"]'::jsonb THEN
    RAISE EXCEPTION 'PROBE: Newsletter-Weg geaendert: %', j; END IF;
  IF (SELECT status FROM marketing.bild_auftraege WHERE id = b) <> 'fertig' THEN
    RAISE EXCEPTION 'PROBE: Newsletter-Bildauftrag nicht fertig'; END IF;
  IF (SELECT urheber FROM marketing.inhalt_fassungen WHERE inhalt = n AND fassung = 2) <> 'agent' THEN
    RAISE EXCEPTION 'PROBE: Newsletter-Fassung 2 nicht vom Original gespeichert'; END IF;
END $$;

ROLLBACK;
