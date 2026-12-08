-- verify_107: Verlaufsbuch und Warteschlange des gemeinsamen Chats. In einer Transaktion mit ROLLBACK (Probe).
-- now() ist in der ganzen Transaktion gleich: Reihenfolge und Alter werden darum ueber erstellt_am, bereit_am,
-- vergeben_bis, geaendert_am und fertig_am von Hand gesetzt.

-- Hilfe: Bitte anlegen und um p_sek Sekunden zurueckdatieren (feste Reihenfolge trotz gleichem now())
CREATE FUNCTION pg_temp.b107(p_mandant text, p_nachricht text, p_sek int, p_ziel text DEFAULT '',
    p_quelle text DEFAULT 'leiste', p_eltern text DEFAULT NULL, p_fremd boolean DEFAULT false,
    p_bereich text DEFAULT 'plan') RETURNS jsonb
LANGUAGE plpgsql AS $f$
DECLARE r jsonb;
BEGIN
  r := marketing.chat_bitte_anlegen(p_mandant, p_bereich, jsonb_build_object('bereich', p_bereich), p_quelle,
                                    p_nachricht, p_eltern, p_ziel, p_fremd);
  UPDATE marketing.chat_bitten SET erstellt_am = now() - make_interval(secs => p_sek) WHERE id = (r->>'id')::uuid;
  RETURN r;
END $f$;

-- Hilfe: id einer Probe-Bitte ueber ihre (eindeutige) Nachricht
CREATE FUNCTION pg_temp.i107(p_nachricht text) RETURNS uuid
LANGUAGE sql AS $f$
  SELECT id FROM marketing.chat_bitten WHERE mandant IN ('probe_107','probe_107b') AND nachricht = p_nachricht
$f$;

-- Hilfe: Zeile des Verlaufs zu einer Kennung (NULL = nicht da)
CREATE FUNCTION pg_temp.v107(p_verlauf jsonb, p_kennung text) RETURNS jsonb
LANGUAGE sql AS $f$
  SELECT e FROM jsonb_array_elements(p_verlauf) e WHERE e->>'kennung' = p_kennung
$f$;

-- 107.1 Anlegen: erste offen, dann wartend, Grenze fuenf wartende, leere/lange Nachricht, inaktive Firma
DO $$
DECLARE r jsonb;
BEGIN
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler) VALUES
    ('probe_107', 'Probe 107', true, '{}'), ('probe_107b', 'Probe 107b', true, '{}');
  r := pg_temp.b107('probe_107', 'Eins', 100);
  IF r->>'status' <> 'offen' OR r->>'weitergereicht' IS NOT NULL THEN
    RAISE EXCEPTION '107.1: erste Bitte nicht offen: %', r; END IF;
  IF (SELECT bereit_am FROM marketing.chat_bitten WHERE id = (r->>'id')::uuid) IS DISTINCT FROM now() THEN
    RAISE EXCEPTION '107.1: offene Bitte ohne bereit_am'; END IF;
  r := pg_temp.b107('probe_107', 'Zwei', 90);
  IF r->>'status' <> 'wartet' THEN RAISE EXCEPTION '107.1: zweite Bitte wartet nicht: %', r; END IF;
  PERFORM pg_temp.b107('probe_107', 'Drei', 80);
  PERFORM pg_temp.b107('probe_107', 'Vier', 70);
  PERFORM pg_temp.b107('probe_107', 'Fuenf', 60);
  PERFORM pg_temp.b107('probe_107', 'Sechs', 50);
  BEGIN
    PERFORM pg_temp.b107('probe_107', 'Sieben', 40);
    RAISE EXCEPTION '107.1: siebte Bitte angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Bitte warten%' THEN RAISE; END IF;
  END;
  IF (SELECT count(*) FILTER (WHERE status = 'offen') || '/' || count(*) FILTER (WHERE status = 'wartet')
        FROM marketing.chat_bitten WHERE mandant = 'probe_107') <> '1/5' THEN
    RAISE EXCEPTION '107.1: nicht eine offene und fuenf wartende'; END IF;
  BEGIN
    PERFORM marketing.chat_bitte_anlegen('probe_107', 'plan', '{}', 'leiste', '   ', NULL, '', false);
    RAISE EXCEPTION '107.1: leere Nachricht angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Ohne Nachricht kein Auftrag' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM marketing.chat_bitte_anlegen('probe_107', 'plan', '{}', 'leiste', repeat('x', 2001), NULL, '', false);
    RAISE EXCEPTION '107.1: zu lange Nachricht angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Die Nachricht ist zu lang (hoechstens 2000 Zeichen)' THEN RAISE; END IF;
  END;
  UPDATE marketing.mandanten SET aktiv = false WHERE id = 'probe_107b';
  BEGIN
    PERFORM marketing.chat_bitte_anlegen('probe_107b', 'plan', '{}', 'leiste', 'Inaktiv', NULL, '', false);
    RAISE EXCEPTION '107.1: inaktive Firma angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Unbekannte oder inaktive Firma' THEN RAISE; END IF;
  END;
  UPDATE marketing.mandanten SET aktiv = true WHERE id = 'probe_107b';
  IF (SELECT count(*) FROM marketing.chat_bitten WHERE mandant IN ('probe_107','probe_107b')) <> 6 THEN
    RAISE EXCEPTION '107.1: abgelehnte Bitten haben Zeilen hinterlassen'; END IF;
END $$;

-- 107.2 Platz "bereich": naechster, weiter, angelegt, fertig (nachruecken), zurueck
DO $$
DECLARE n jsonb; r jsonb; v_n int; s text;
BEGIN
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM pg_temp.i107('Eins') OR n->>'firma' <> 'Probe 107'
     OR n->>'mandant' <> 'probe_107' OR n->>'bereich' <> 'plan' OR n->>'quelle' <> 'leiste'
     OR jsonb_typeof(n->'verlauf') <> 'array' OR jsonb_array_length(n->'verlauf') <> 0
     OR (n->>'fremdtext')::boolean OR n->'bezug' <> '{"bereich":"plan"}'::jsonb THEN
    RAISE EXCEPTION '107.2: naechster liefert falsch: %', n; END IF;
  IF (SELECT status || '/' || versuche FROM marketing.chat_bitten WHERE id = pg_temp.i107('Eins'))
     <> 'in_arbeit/1' THEN RAISE EXCEPTION '107.2: abgeholte Bitte nicht in_arbeit'; END IF;
  r := marketing.chat_bitte_weiter(pg_temp.i107('Eins'), '5 minutes');
  IF r <> '{"ok": true, "stopp": false}'::jsonb THEN RAISE EXCEPTION '107.2: weiter: %', r; END IF;
  v_n := marketing.chat_bitte_angelegt(pg_temp.i107('Eins'), '{"bereich": "plan", "bezug": {"monat": "2027-05"}}');
  IF v_n <> 1 THEN RAISE EXCEPTION '107.2: angelegt zaehlt %', v_n; END IF;
  BEGIN
    PERFORM marketing.chat_bitte_angelegt(pg_temp.i107('Eins'), '["kein Objekt"]');
    RAISE EXCEPTION '107.2: Liste als Eintrag angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Der Eintrag muss ein Objekt sein%' THEN RAISE; END IF;
  END;
  FOR i IN 2..10 LOOP
    v_n := marketing.chat_bitte_angelegt(pg_temp.i107('Eins'), jsonb_build_object('bereich', 'plan', 'nr', i));
  END LOOP;
  BEGIN
    PERFORM marketing.chat_bitte_angelegt(pg_temp.i107('Eins'), '{"bereich": "plan", "nr": 11}');
    RAISE EXCEPTION '107.2: elfter Eintrag angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Hoechstens 10%' THEN RAISE; END IF;
  END;
  IF marketing.chat_bitte_fertig(pg_temp.i107('Eins'), 'Antwort eins', '["Hinweis"]', false) <> 'fertig' THEN
    RAISE EXCEPTION '107.2: fertig meldet nicht fertig'; END IF;
  IF (SELECT status || '/' || antwort || '/' || hinweise::text || '/' || jsonb_array_length(angelegt)
        || '/' || (fertig_am = now()) || '/' || (vergeben_bis IS NULL)
        FROM marketing.chat_bitten WHERE id = pg_temp.i107('Eins'))
     <> 'fertig/Antwort eins/["Hinweis"]/10/true/true' THEN
    RAISE EXCEPTION '107.2: fertige Bitte falsch gespeichert'; END IF;
  IF (SELECT status FROM marketing.chat_bitten WHERE id = pg_temp.i107('Zwei')) <> 'offen'
     OR (SELECT bereit_am FROM marketing.chat_bitten WHERE id = pg_temp.i107('Zwei')) IS DISTINCT FROM now()
     OR (SELECT count(*) FROM marketing.chat_bitten WHERE mandant = 'probe_107' AND status = 'offen') <> 1 THEN
    RAISE EXCEPTION '107.2: die aelteste wartende ist nicht nachgerueckt'; END IF;
  BEGIN
    PERFORM marketing.chat_bitte_fertig(pg_temp.i107('Eins'), 'nochmal', NULL, false);
    RAISE EXCEPTION '107.2: fertig auf fertiger Bitte angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Bitte ist nicht (mehr) in Arbeit' THEN RAISE; END IF;
  END;
  r := marketing.chat_bitte_weiter(pg_temp.i107('Eins'), '5 minutes');
  IF r <> '{"ok": false, "stopp": false}'::jsonb THEN RAISE EXCEPTION '107.2: weiter auf fertiger Bitte: %', r; END IF;
  -- zurueck
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM pg_temp.i107('Zwei') THEN RAISE EXCEPTION '107.2: zweite nicht abgeholt'; END IF;
  -- Ergebnis erst in eine Variable: eine Unterabfrage im selben Ausdruck saehe den Stand vor dem Aufruf
  s := marketing.chat_bitte_zurueck(pg_temp.i107('Zwei'), 'Modell nicht erreichbar');
  IF s <> 'fehler'
     OR (SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = pg_temp.i107('Zwei'))
        <> 'fehler/Modell nicht erreichbar' THEN
    RAISE EXCEPTION '107.2: zurueck endet nicht als fehler'; END IF;
  IF marketing.chat_bitte_zurueck(pg_temp.i107('Zwei'), 'nochmal') <> 'fehler' THEN
    RAISE EXCEPTION '107.2: zweites zurueck aendert etwas'; END IF;
  IF (SELECT status FROM marketing.chat_bitten WHERE id = pg_temp.i107('Drei')) <> 'offen' THEN
    RAISE EXCEPTION '107.2: nach zurueck nicht nachgerueckt'; END IF;
  -- dritte: der Verlauf traegt die fertige erste Runde (gekuerzt auf 400 Zeichen je Feld)
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM pg_temp.i107('Drei')
     OR n->'verlauf' <> '[{"bereich": "plan", "nachricht": "Eins", "antwort": "Antwort eins"}]'::jsonb THEN
    RAISE EXCEPTION '107.2: Verlauf in naechster falsch: %', n->'verlauf'; END IF;
  s := marketing.chat_bitte_fertig(pg_temp.i107('Drei'), repeat('a', 5000), NULL, false);
  IF s <> 'fertig'
     OR (SELECT length(antwort) FROM marketing.chat_bitten WHERE id = pg_temp.i107('Drei')) <> 4000 THEN
    RAISE EXCEPTION '107.2: Antwort nicht auf 4000 gekuerzt'; END IF;
  IF (SELECT status FROM marketing.chat_bitten WHERE id = pg_temp.i107('Vier')) <> 'offen' THEN
    RAISE EXCEPTION '107.2: vierte nicht nachgerueckt'; END IF;
END $$;

-- 107.3 PC aus: nicht abgeholt seit drei Minuten => fehler samt den wartenden; nicht, solange eine Bitte einer
-- anderen Firma frisch in Arbeit ist
DO $$
DECLARE v jsonb; b1 uuid;
BEGIN
  -- frueheres Ende zaehlt nicht mehr als Lebenszeichen
  UPDATE marketing.chat_bitten SET fertig_am = now() - interval '1 hour'
   WHERE mandant IN ('probe_107','probe_107b') AND fertig_am IS NOT NULL;
  PERFORM pg_temp.b107('probe_107b', 'Fremd', 0);
  b1 := pg_temp.i107('Fremd');
  UPDATE marketing.chat_bitten
     SET status = 'in_arbeit', versuche = 1, vergeben_bis = now() + interval '5 minutes', geaendert_am = now()
   WHERE id = b1;
  UPDATE marketing.chat_bitten SET bereit_am = now() - interval '3 minutes' WHERE id = pg_temp.i107('Vier');
  IF NOT marketing._chat_bitten_pc_lebt() THEN RAISE EXCEPTION '107.3: frische Bitte in Arbeit zaehlt nicht'; END IF;
  v := marketing.chat_verlauf('probe_107', 100);
  IF pg_temp.v107(v, 'bitte:' || pg_temp.i107('Vier'))->>'status' <> 'offen' THEN
    RAISE EXCEPTION '107.3: PC lebt, trotzdem verfallen'; END IF;
  -- jetzt hat der PC die fremde Bitte drei Minuten nicht angefasst
  UPDATE marketing.chat_bitten SET geaendert_am = now() - interval '3 minutes' WHERE id = b1;
  IF marketing._chat_bitten_pc_lebt() THEN RAISE EXCEPTION '107.3: alte Bitte in Arbeit zaehlt als Leben'; END IF;
  v := marketing.chat_verlauf('probe_107', 100);
  IF pg_temp.v107(v, 'bitte:' || pg_temp.i107('Vier')) - 'erstellt_am' - 'kennung' - 'hinweise' - 'angelegt'
     <> '{"bereich": "plan", "bezug": {"bereich": "plan"}, "quelle": "leiste", "nachricht": "Vier",
          "antwort": "Der Assistent läuft am PC und ist gerade aus", "status": "fehler", "eltern": null,
          "kann": []}'::jsonb THEN
    RAISE EXCEPTION '107.3: nicht abgeholte Bitte nicht verfallen: %', pg_temp.v107(v, 'bitte:' || pg_temp.i107('Vier')); END IF;
  IF (SELECT count(*) FROM marketing.chat_bitten WHERE mandant = 'probe_107' AND nachricht IN ('Fuenf','Sechs')
        AND status = 'fehler' AND antwort = 'Der Assistent läuft am PC und ist gerade aus') <> 2 THEN
    RAISE EXCEPTION '107.3: wartende nicht mit verfallen'; END IF;
  IF (SELECT status FROM marketing.chat_bitten WHERE id = b1) <> 'in_arbeit' THEN
    RAISE EXCEPTION '107.3: Bitte der anderen Firma angefasst'; END IF;
  IF marketing.chat_bitte_fertig(b1, 'Fremd fertig', NULL, false) <> 'fertig' THEN
    RAISE EXCEPTION '107.3: fremde Bitte nicht fertig'; END IF;
END $$;

-- 107.4 Abgelaufene Vergabe: erst zurueck auf offen, beim zweiten Mal fehler
DO $$
DECLARE n jsonb; c1 uuid;
BEGIN
  PERFORM pg_temp.b107('probe_107', 'Vergabe', 40);
  c1 := pg_temp.i107('Vergabe');
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM c1 THEN RAISE EXCEPTION '107.4: falsche Bitte abgeholt: %', n; END IF;
  UPDATE marketing.chat_bitten SET vergeben_bis = now() - interval '1 second' WHERE id = c1;
  PERFORM marketing.chat_verlauf('probe_107', 10);
  IF (SELECT status || '/' || versuche || '/' || (bereit_am = now()) || '/' || (vergeben_bis IS NULL)
        FROM marketing.chat_bitten WHERE id = c1) <> 'offen/1/true/true' THEN
    RAISE EXCEPTION '107.4: erste abgelaufene Vergabe nicht zurueck auf offen'; END IF;
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM c1 THEN RAISE EXCEPTION '107.4: zweites Abholen falsch: %', n; END IF;
  UPDATE marketing.chat_bitten SET vergeben_bis = now() - interval '1 second' WHERE id = c1;
  PERFORM marketing.chat_verlauf('probe_107', 10);
  IF (SELECT status || '/' || versuche || '/' || antwort FROM marketing.chat_bitten WHERE id = c1)
     <> 'fehler/2/Der Assistent ist nicht fertig geworden' THEN
    RAISE EXCEPTION '107.4: zweite abgelaufene Vergabe nicht fehler'; END IF;
END $$;

-- 107.5 Marke: frei => sofort weitergereicht; belegt => wartet; naechster reicht nach; 10 Minuten => fehler
DO $$
DECLARE r jsonb; v jsonb; m1 uuid; m2 uuid; e jsonb;
BEGIN
  IF EXISTS (SELECT 1 FROM marketing.marken_auftraege WHERE mandant = 'probe_107') THEN
    RAISE EXCEPTION '107.5: Probe-Firma hat schon Marken-Auftraege'; END IF;
  r := pg_temp.b107('probe_107', 'Marke eins', 30, 'marke', 'leiste', NULL, false, 'marke');
  IF r->>'status' <> 'fertig' OR r->>'weitergereicht' NOT LIKE 'marke:%' THEN
    RAISE EXCEPTION '107.5: freie Marke nicht weitergereicht: %', r; END IF;
  m1 := substr(r->>'weitergereicht', 7)::uuid;
  IF (SELECT mandant || '/' || art || '/' || status || '/' || nachricht FROM marketing.marken_auftraege WHERE id = m1)
     IS DISTINCT FROM 'probe_107/chat/offen/Marke eins' THEN
    RAISE EXCEPTION '107.5: Marken-Runde nicht angelegt'; END IF;
  -- Uebergabe an die Marke, waehrend sie arbeitet
  r := pg_temp.b107('probe_107', 'Marke zwei', 20, 'marke', 'uebergabe', 'bitte:' || pg_temp.i107('Drei'), false,
                    'marke');
  IF r->>'status' <> 'wartet' OR r->>'weitergereicht' IS NOT NULL THEN
    RAISE EXCEPTION '107.5: belegte Marke, Bitte wartet nicht: %', r; END IF;
  UPDATE marketing.marken_auftraege SET status = 'fertig', antwort = 'Marke fertig',
         erstellt_am = now() - interval '30 seconds' WHERE id = m1;
  PERFORM marketing.chat_bitte_naechster('5 minutes');
  SELECT substr(weitergereicht, 7)::uuid INTO m2 FROM marketing.chat_bitten
   WHERE id = pg_temp.i107('Marke zwei') AND status = 'fertig' AND weitergereicht LIKE 'marke:%';
  IF m2 IS NULL OR NOT EXISTS (SELECT 1 FROM marketing.marken_auftraege
                                WHERE id = m2 AND status = 'offen' AND nachricht = 'Marke zwei') THEN
    RAISE EXCEPTION '107.5: naechster hat nicht nachgereicht'; END IF;
  v := marketing.chat_verlauf('probe_107', 100);
  IF pg_temp.v107(v, 'bitte:' || pg_temp.i107('Marke eins')) IS NOT NULL
     OR pg_temp.v107(v, 'bitte:' || pg_temp.i107('Marke zwei')) IS NOT NULL THEN
    RAISE EXCEPTION '107.5: weitergereichte Bitte doppelt im Verlauf'; END IF;
  e := pg_temp.v107(v, 'marke:' || m2);
  IF e->>'quelle' <> 'uebergabe' OR e->>'eltern' <> 'bitte:' || pg_temp.i107('Drei') OR e->>'bereich' <> 'marke'
     OR e->'bezug' <> '{"bereich": "marke"}'::jsonb OR e->>'status' <> 'offen' OR e->'kann' <> '[]'::jsonb THEN
    RAISE EXCEPTION '107.5: Marken-Runde traegt quelle/eltern der Bitte nicht: %', e; END IF;
  e := pg_temp.v107(v, 'marke:' || m1);
  IF e->>'quelle' <> 'leiste' OR e->>'eltern' IS NOT NULL OR e->>'antwort' <> 'Marke fertig' THEN
    RAISE EXCEPTION '107.5: erste Marken-Runde falsch: %', e; END IF;
  -- wartet zu lange
  r := pg_temp.b107('probe_107', 'Marke drei', 10, 'marke', 'leiste', NULL, false, 'marke');
  IF r->>'status' <> 'wartet' THEN RAISE EXCEPTION '107.5: dritte wartet nicht: %', r; END IF;
  UPDATE marketing.chat_bitten SET erstellt_am = now() - interval '11 minutes' WHERE id = pg_temp.i107('Marke drei');
  v := marketing.chat_verlauf('probe_107', 100);
  e := pg_temp.v107(v, 'bitte:' || pg_temp.i107('Marke drei'));
  IF e->>'status' <> 'fehler'
     OR e->>'antwort' <> 'Der Marken-Assistent war zu lange beschäftigt – bitte noch einmal senden' THEN
    RAISE EXCEPTION '107.5: zu lange wartende Marken-Bitte nicht fehler: %', e; END IF;
  UPDATE marketing.marken_auftraege SET status = 'fertig', antwort = 'Marke zwei fertig' WHERE id = m2;
END $$;

-- 107.6 Uebergabe: kein Kind einer Uebergabe, hoechstens ein Kind je Runde, fremdtext bleibt und wird geerbt
DO $$
DECLARE r jsonb; n jsonb; v_m2 text;
BEGIN
  r := pg_temp.b107('probe_107', 'Kind', 5, '', 'uebergabe', 'bitte:' || pg_temp.i107('Eins'), true, 'plan');
  IF r->>'status' <> 'offen' THEN RAISE EXCEPTION '107.6: Kind nicht offen: %', r; END IF;
  IF (SELECT quelle || '/' || eltern || '/' || fremdtext FROM marketing.chat_bitten WHERE id = pg_temp.i107('Kind'))
     <> 'uebergabe/bitte:' || pg_temp.i107('Eins') || '/true' THEN
    RAISE EXCEPTION '107.6: Kind falsch gespeichert'; END IF;
  BEGIN
    PERFORM pg_temp.b107('probe_107', 'Zweites Kind', 4, '', 'uebergabe', 'bitte:' || pg_temp.i107('Eins'));
    RAISE EXCEPTION '107.6: zweites Kind angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Diese Runde hat schon uebergeben' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM pg_temp.b107('probe_107', 'Enkel', 4, '', 'uebergabe', 'bitte:' || pg_temp.i107('Kind'));
    RAISE EXCEPTION '107.6: Kind einer Uebergabe angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Aus einer Uebergabe wird nicht weiter uebergeben' THEN RAISE; END IF;
  END;
  -- die Marken-Runde, an die eine Uebergabe weitergereicht wurde, ist selbst eine Uebergabe
  SELECT weitergereicht INTO v_m2 FROM marketing.chat_bitten WHERE id = pg_temp.i107('Marke zwei');
  BEGIN
    PERFORM pg_temp.b107('probe_107', 'Enkel Marke', 4, '', 'uebergabe', v_m2);
    RAISE EXCEPTION '107.6: Kind einer weitergereichten Uebergabe angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Aus einer Uebergabe wird nicht weiter uebergeben' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM pg_temp.b107('probe_107', 'Fremdes Kind', 4, '', 'uebergabe', 'bitte:' || pg_temp.i107('Fremd'));
    RAISE EXCEPTION '107.6: Runde einer anderen Firma als Eltern angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Unbekannte Eltern-Runde' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM pg_temp.b107('probe_107', 'Waise', 4, '', 'uebergabe', NULL);
    RAISE EXCEPTION '107.6: Uebergabe ohne Eltern angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Eine Uebergabe braucht%' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM pg_temp.b107('probe_107', 'Leiste mit Eltern', 4, '', 'leiste', 'bitte:' || pg_temp.i107('Eins'));
    RAISE EXCEPTION '107.6: Eltern ohne Uebergabe angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Nur eine Uebergabe%' THEN RAISE; END IF;
  END;
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM pg_temp.i107('Kind') OR n->>'quelle' <> 'uebergabe'
     OR n->>'eltern' <> 'bitte:' || pg_temp.i107('Eins') OR NOT (n->>'fremdtext')::boolean THEN
    RAISE EXCEPTION '107.6: Kind falsch abgeholt: %', n; END IF;
  PERFORM marketing.chat_bitte_fertig(pg_temp.i107('Kind'), 'Kind fertig', NULL, false);
  IF NOT (SELECT fremdtext FROM marketing.chat_bitten WHERE id = pg_temp.i107('Kind')) THEN
    RAISE EXCEPTION '107.6: fremdtext des Kindes verloren'; END IF;
  -- Erben: Eltern-Bitte mit fremdem Text, Kind ohne Angabe
  UPDATE marketing.chat_bitten SET fremdtext = true WHERE id = pg_temp.i107('Vier');
  PERFORM pg_temp.b107('probe_107', 'Kind zwei', 4, '', 'uebergabe', 'bitte:' || pg_temp.i107('Vier'), false);
  IF NOT (SELECT fremdtext FROM marketing.chat_bitten WHERE id = pg_temp.i107('Kind zwei')) THEN
    RAISE EXCEPTION '107.6: fremdtext nicht geerbt'; END IF;
  PERFORM marketing.chat_bitte_stoppen('probe_107', pg_temp.i107('Kind zwei'));
END $$;

-- 107.7 Verlauf: drei Quellen, neueste zuletzt, Grenze, nichts von probe_107b, Editor-Runde mit inhalt und titel
DO $$
DECLARE v jsonb; k jsonb; v_inhalt uuid; e1 uuid; e2 uuid; e jsonb;
BEGIN
  INSERT INTO marketing.inhalte (mandant, art, titel) VALUES ('probe_107', 'newsletter', 'Probe-Entwurf')
  RETURNING id INTO v_inhalt;
  INSERT INTO marketing.chat_auftraege (inhalt, art, nachricht, status, antwort, erstellt_am)
  VALUES (v_inhalt, 'chat', 'Editor eins', 'fertig', 'Editor fertig', now() - interval '25 seconds')
  RETURNING id INTO e1;
  INSERT INTO marketing.chat_auftraege (inhalt, art, nachricht, status, versuche, vergeben_bis, erstellt_am)
  VALUES (v_inhalt, 'chat', 'Editor zwei', 'in_arbeit', 1, now() + interval '5 minutes', now() - interval '1 second')
  RETURNING id INTO e2;
  v := marketing.chat_verlauf('probe_107', 100);
  IF NOT EXISTS (SELECT 1 FROM jsonb_array_elements(v) x WHERE x->>'kennung' LIKE 'marke:%')
     OR NOT EXISTS (SELECT 1 FROM jsonb_array_elements(v) x WHERE x->>'kennung' LIKE 'newsletter:%')
     OR NOT EXISTS (SELECT 1 FROM jsonb_array_elements(v) x WHERE x->>'kennung' LIKE 'bitte:%') THEN
    RAISE EXCEPTION '107.7: nicht alle drei Quellen im Verlauf'; END IF;
  IF EXISTS (SELECT 1 FROM (SELECT (x->>'erstellt_am')::timestamptz AS t,
                                   lag((x->>'erstellt_am')::timestamptz) OVER (ORDER BY i) AS vorher
                              FROM jsonb_array_elements(v) WITH ORDINALITY AS a(x, i)) s
              WHERE s.t < s.vorher) THEN
    RAISE EXCEPTION '107.7: Verlauf nicht aufsteigend'; END IF;
  IF EXISTS (SELECT 1 FROM jsonb_array_elements(v) x
              WHERE (SELECT array_agg(f ORDER BY f) FROM jsonb_object_keys(x) f)
                    IS DISTINCT FROM ARRAY['angelegt','antwort','bereich','bezug','eltern','erstellt_am','hinweise',
                                           'kann','kennung','nachricht','quelle','status']) THEN
    RAISE EXCEPTION '107.7: Felder einer Verlaufszeile falsch'; END IF;
  e := pg_temp.v107(v, 'newsletter:' || e1);
  IF e->>'bereich' <> 'newsletter' OR e->'bezug'->>'inhalt' <> v_inhalt::text
     OR e->'bezug'->>'titel' <> 'Probe-Entwurf' OR e->'bezug'->>'bereich' <> 'newsletter'
     OR e->>'antwort' <> 'Editor fertig' OR e->'kann' <> '[]'::jsonb THEN
    RAISE EXCEPTION '107.7: Editor-Runde falsch: %', e; END IF;
  IF pg_temp.v107(v, 'newsletter:' || e2)->'kann' <> '["stoppen"]'::jsonb THEN
    RAISE EXCEPTION '107.7: laufende Editor-Runde nicht stoppbar'; END IF;
  e := pg_temp.v107(v, 'bitte:' || pg_temp.i107('Eins'));
  IF e->'angelegt' IS NULL OR jsonb_array_length(e->'angelegt') <> 10 OR e->'hinweise' <> '["Hinweis"]'::jsonb THEN
    RAISE EXCEPTION '107.7: angelegt/hinweise der Bitte fehlen: %', e; END IF;
  IF pg_temp.v107(v, 'bitte:' || pg_temp.i107('Fremd')) IS NOT NULL THEN
    RAISE EXCEPTION '107.7: Bitte von probe_107b im Verlauf von probe_107'; END IF;
  k := marketing.chat_verlauf('probe_107', 3);
  IF jsonb_array_length(k) <> 3
     OR k <> (SELECT jsonb_agg(x ORDER BY i) FROM jsonb_array_elements(v) WITH ORDINALITY AS a(x, i)
               WHERE i > jsonb_array_length(v) - 3) THEN
    RAISE EXCEPTION '107.7: Grenze liefert nicht die neuesten drei'; END IF;
  k := marketing.chat_verlauf('probe_107b', 100);
  IF jsonb_array_length(k) <> 1 OR k->0->>'kennung' <> 'bitte:' || pg_temp.i107('Fremd') THEN
    RAISE EXCEPTION '107.7: Verlauf von probe_107b falsch: %', k; END IF;
  BEGIN
    PERFORM marketing.chat_verlauf('probe_107', 101);
    RAISE EXCEPTION '107.7: Grenze 101 angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Grenze%' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM marketing.chat_verlauf('probe_107', 0);
    RAISE EXCEPTION '107.7: Grenze 0 angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Grenze%' THEN RAISE; END IF;
  END;
  UPDATE marketing.chat_auftraege SET status = 'fertig', vergeben_bis = NULL WHERE id = e2;
END $$;

-- 107.8 Stoppen: wartend/offen => fehler und nachruecken; laufend => weiter meldet stopp, fertig => "Gestoppt";
-- fremde Firma kann nicht stoppen
DO $$
DECLARE n jsonb; r jsonb; v jsonb; s text;
BEGIN
  PERFORM pg_temp.b107('probe_107', 'Stopp eins', 3);
  r := pg_temp.b107('probe_107', 'Stopp zwei', 2);
  IF r->>'status' <> 'wartet' THEN RAISE EXCEPTION '107.8: zweite wartet nicht: %', r; END IF;
  v := marketing.chat_verlauf('probe_107', 100);
  IF pg_temp.v107(v, 'bitte:' || pg_temp.i107('Stopp zwei'))->'kann' <> '["stoppen"]'::jsonb THEN
    RAISE EXCEPTION '107.8: wartende Bitte nicht stoppbar'; END IF;
  s := marketing.chat_bitte_stoppen('probe_107', pg_temp.i107('Stopp zwei'));
  IF s <> 'fehler'
     OR (SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = pg_temp.i107('Stopp zwei'))
        <> 'fehler/Gestoppt, bevor der Assistent begonnen hat' THEN
    RAISE EXCEPTION '107.8: wartende Bitte nicht gestoppt'; END IF;
  BEGIN
    PERFORM marketing.chat_bitte_stoppen('probe_107b', pg_temp.i107('Stopp eins'));
    RAISE EXCEPTION '107.8: fremde Firma konnte stoppen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Unbekannte Bitte' THEN RAISE; END IF;
  END;
  IF (SELECT status || '/' || (stopp IS NULL) FROM marketing.chat_bitten WHERE id = pg_temp.i107('Stopp eins'))
     <> 'offen/true' THEN RAISE EXCEPTION '107.8: fremder Stopp hat etwas geaendert'; END IF;
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM pg_temp.i107('Stopp eins') THEN
    RAISE EXCEPTION '107.8: falsche Bitte abgeholt: %', n; END IF;
  IF marketing.chat_bitte_stoppen('probe_107', pg_temp.i107('Stopp eins')) <> 'in_arbeit' THEN
    RAISE EXCEPTION '107.8: laufende Bitte nicht vorgemerkt'; END IF;
  r := marketing.chat_bitte_weiter(pg_temp.i107('Stopp eins'), '5 minutes');
  IF r <> '{"ok": false, "stopp": true}'::jsonb THEN RAISE EXCEPTION '107.8: weiter meldet keinen Stopp: %', r; END IF;
  s := marketing.chat_bitte_fertig(pg_temp.i107('Stopp eins'), 'trotzdem fertig', NULL, false);
  IF s <> 'fehler'
     OR (SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = pg_temp.i107('Stopp eins'))
        <> 'fehler/Gestoppt' THEN
    RAISE EXCEPTION '107.8: fertig nach Stopp nicht "Gestoppt"'; END IF;
  -- offene stoppen laesst die wartende nachruecken
  PERFORM pg_temp.b107('probe_107', 'Stopp drei', 1);
  PERFORM pg_temp.b107('probe_107', 'Stopp vier', 0);
  s := marketing.chat_bitte_stoppen('probe_107', pg_temp.i107('Stopp drei'));
  IF s <> 'fehler'
     OR (SELECT status FROM marketing.chat_bitten WHERE id = pg_temp.i107('Stopp vier')) <> 'offen' THEN
    RAISE EXCEPTION '107.8: nach Stopp der offenen nicht nachgerueckt'; END IF;
  PERFORM marketing.chat_bitte_stoppen('probe_107', pg_temp.i107('Stopp vier'));
END $$;

-- 107.9 Rechte: keine der acht oeffentlichen Funktionen (und keine Hilfe) fuer PUBLIC; service_role behaelt sie
DO $$
DECLARE s text;
BEGIN
  FOREACH s IN ARRAY ARRAY[
    'marketing.chat_bitte_anlegen(text, text, jsonb, text, text, text, text, boolean)',
    'marketing.chat_bitte_naechster(interval)',
    'marketing.chat_bitte_weiter(uuid, interval)',
    'marketing.chat_bitte_angelegt(uuid, jsonb)',
    'marketing.chat_bitte_fertig(uuid, text, jsonb, boolean)',
    'marketing.chat_bitte_zurueck(uuid, text)',
    'marketing.chat_bitte_stoppen(text, uuid)',
    'marketing.chat_verlauf(text, int)',
    'marketing._chat_bitten_pc_lebt()',
    'marketing._chat_bitten_nachruecken(text)',
    'marketing._chat_bitten_marke_nachreichen(text)',
    'marketing._chat_bitten_aufraeumen(text)'] LOOP
    IF has_function_privilege('public', s, 'EXECUTE') THEN
      RAISE EXCEPTION '107.9: PUBLIC darf % ausfuehren', s; END IF;
    IF NOT has_function_privilege('service_role', s, 'EXECUTE') THEN
      RAISE EXCEPTION '107.9: service_role darf % nicht ausfuehren', s; END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
              WHERE n.nspname = 'marketing' AND p.prosecdef
                AND (p.proname LIKE 'chat_bitte%' OR p.proname LIKE '_chat_bitten%' OR p.proname = 'chat_verlauf')) THEN
    RAISE EXCEPTION '107.9: SECURITY DEFINER gefunden'; END IF;
  RAISE NOTICE 'verify_107 ok';
END $$;
