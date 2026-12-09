-- verify_107: Verlaufsbuch und Warteschlange des gemeinsamen Chats. In einer Transaktion mit ROLLBACK (Probe).
-- now() ist in der ganzen Transaktion gleich: Reihenfolge und Alter werden darum ueber erstellt_am, bereit_am,
-- vergeben_bis, geaendert_am und fertig_am von Hand gesetzt.
-- Streng: jeder Vergleich mit einem Wert, der fehlen kann (Zeile, Schluessel, Ergebnis), laeuft ueber
-- IS DISTINCT FROM / IS NOT TRUE / IS NOT FALSE - eine fehlende Zeile laesst eine Pruefung nie still durchgehen.
-- Zeilen des Verlaufs, die da sein muessen, holt pg_temp.da107 (wirft, wenn sie fehlen).
-- Rollen: laeuft als Besitzer des Schemas (wie die Migration, mit dem Recht fuer session_replication_role in 107.10
-- und fuer das zeitweise Ersetzen von pult_marke_anlegen in 107.5) und verlangt nichts fuer eine andere Rolle.
-- Vorgabe-Rechte spielen keine Rolle: die Pruefung ist mit und ohne sie dieselbe.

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

-- Hilfe: Zeile des Verlaufs zu einer Kennung (NULL = nicht da; nur fuer "darf nicht da sein")
CREATE FUNCTION pg_temp.v107(p_verlauf jsonb, p_kennung text) RETURNS jsonb
LANGUAGE sql AS $f$
  SELECT e FROM jsonb_array_elements(p_verlauf) e WHERE e->>'kennung' = p_kennung
$f$;

-- Hilfe: Zeile des Verlaufs, die da sein MUSS (genau einmal); sonst Ausnahme mit dem Abschnitt
CREATE FUNCTION pg_temp.da107(p_verlauf jsonb, p_kennung text, p_abschnitt text) RETURNS jsonb
LANGUAGE plpgsql AS $f$
DECLARE v_n int; e jsonb;
BEGIN
  SELECT count(*), max(x::text)::jsonb INTO v_n, e
    FROM jsonb_array_elements(coalesce(p_verlauf, '[]'::jsonb)) x WHERE x->>'kennung' IS NOT DISTINCT FROM p_kennung;
  IF p_kennung IS NULL OR v_n IS DISTINCT FROM 1 THEN
    RAISE EXCEPTION '%: Zeile % steht %-mal im Verlauf', p_abschnitt, coalesce(p_kennung, '(NULL)'), v_n; END IF;
  RETURN e;
END $f$;

-- 107.1 Anlegen: erste offen, dann wartend, Grenze fuenf wartende, leere/lange Nachricht, inaktive Firma
DO $$
DECLARE r jsonb;
BEGIN
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung_stand) VALUES
    ('probe_107', 'Probe 107', true, '{}', '{}', '{}'), ('probe_107b', 'Probe 107b', true, '{}', '{}', '{}');
  r := pg_temp.b107('probe_107', 'Eins', 100);
  IF r->>'status' IS DISTINCT FROM 'offen' OR NOT (r ? 'weitergereicht') OR r->>'weitergereicht' IS NOT NULL THEN
    RAISE EXCEPTION '107.1: erste Bitte nicht offen: %', r; END IF;
  IF (SELECT bereit_am FROM marketing.chat_bitten WHERE id = (r->>'id')::uuid) IS DISTINCT FROM now() THEN
    RAISE EXCEPTION '107.1: offene Bitte ohne bereit_am'; END IF;
  r := pg_temp.b107('probe_107', 'Zwei', 90);
  IF r->>'status' IS DISTINCT FROM 'wartet' THEN RAISE EXCEPTION '107.1: zweite Bitte wartet nicht: %', r; END IF;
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
        FROM marketing.chat_bitten WHERE mandant = 'probe_107') IS DISTINCT FROM '1/5' THEN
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
  IF (SELECT count(*) FROM marketing.chat_bitten WHERE mandant IN ('probe_107','probe_107b')) IS DISTINCT FROM 6::bigint THEN
    RAISE EXCEPTION '107.1: abgelehnte Bitten haben Zeilen hinterlassen'; END IF;
END $$;

-- 107.2 Platz "bereich": naechster, weiter, angelegt, fertig (nachruecken), zurueck
DO $$
DECLARE n jsonb; r jsonb; v_n int; s text;
BEGIN
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM pg_temp.i107('Eins') OR n->>'firma' IS DISTINCT FROM 'Probe 107'
     OR n->>'mandant' IS DISTINCT FROM 'probe_107' OR n->>'bereich' IS DISTINCT FROM 'plan'
     OR n->>'quelle' IS DISTINCT FROM 'leiste' OR NOT (n ? 'eltern') OR n->>'eltern' IS NOT NULL
     OR n->>'nachricht' IS DISTINCT FROM 'Eins'
     OR n->'verlauf' IS DISTINCT FROM '[]'::jsonb
     OR (n->>'fremdtext')::boolean IS NOT FALSE OR n->'bezug' IS DISTINCT FROM '{"bereich":"plan"}'::jsonb THEN
    RAISE EXCEPTION '107.2: naechster liefert falsch: %', n; END IF;
  IF (SELECT status || '/' || versuche FROM marketing.chat_bitten WHERE id = pg_temp.i107('Eins'))
     IS DISTINCT FROM 'in_arbeit/1' THEN RAISE EXCEPTION '107.2: abgeholte Bitte nicht in_arbeit'; END IF;
  r := marketing.chat_bitte_weiter(pg_temp.i107('Eins'), '5 minutes');
  IF r IS DISTINCT FROM '{"ok": true, "stopp": false}'::jsonb THEN RAISE EXCEPTION '107.2: weiter: %', r; END IF;
  v_n := marketing.chat_bitte_angelegt(pg_temp.i107('Eins'), '{"bereich": "plan", "bezug": {"monat": "2027-05"}}');
  IF v_n IS DISTINCT FROM 1 THEN RAISE EXCEPTION '107.2: angelegt zaehlt %', v_n; END IF;
  BEGIN
    PERFORM marketing.chat_bitte_angelegt(pg_temp.i107('Eins'), '["kein Objekt"]');
    RAISE EXCEPTION '107.2: Liste als Eintrag angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Der Eintrag muss ein Objekt sein%' THEN RAISE; END IF;
  END;
  FOR i IN 2..10 LOOP
    v_n := marketing.chat_bitte_angelegt(pg_temp.i107('Eins'), jsonb_build_object('bereich', 'plan', 'nr', i));
  END LOOP;
  IF v_n IS DISTINCT FROM 10 THEN RAISE EXCEPTION '107.2: zehnter Eintrag zaehlt %', v_n; END IF;
  BEGIN
    PERFORM marketing.chat_bitte_angelegt(pg_temp.i107('Eins'), '{"bereich": "plan", "nr": 11}');
    RAISE EXCEPTION '107.2: elfter Eintrag angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Hoechstens 10%' THEN RAISE; END IF;
  END;
  s := marketing.chat_bitte_fertig(pg_temp.i107('Eins'), 'Antwort eins', '["Hinweis"]', false);
  IF s IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION '107.2: fertig meldet nicht fertig: %', s; END IF;
  IF (SELECT status || '/' || antwort || '/' || hinweise::text || '/' || jsonb_array_length(angelegt)
        || '/' || (fertig_am = now()) || '/' || (vergeben_bis IS NULL)
        FROM marketing.chat_bitten WHERE id = pg_temp.i107('Eins'))
     IS DISTINCT FROM 'fertig/Antwort eins/["Hinweis"]/10/true/true' THEN
    RAISE EXCEPTION '107.2: fertige Bitte falsch gespeichert'; END IF;
  IF (SELECT status FROM marketing.chat_bitten WHERE id = pg_temp.i107('Zwei')) IS DISTINCT FROM 'offen'
     OR (SELECT bereit_am FROM marketing.chat_bitten WHERE id = pg_temp.i107('Zwei')) IS DISTINCT FROM now()
     OR (SELECT count(*) FROM marketing.chat_bitten WHERE mandant = 'probe_107' AND status = 'offen')
        IS DISTINCT FROM 1::bigint THEN
    RAISE EXCEPTION '107.2: die aelteste wartende ist nicht nachgerueckt'; END IF;
  BEGIN
    PERFORM marketing.chat_bitte_fertig(pg_temp.i107('Eins'), 'nochmal', NULL, false);
    RAISE EXCEPTION '107.2: fertig auf fertiger Bitte angenommen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Bitte ist nicht (mehr) in Arbeit' THEN RAISE; END IF;
  END;
  r := marketing.chat_bitte_weiter(pg_temp.i107('Eins'), '5 minutes');
  IF r IS DISTINCT FROM '{"ok": false, "stopp": false}'::jsonb THEN
    RAISE EXCEPTION '107.2: weiter auf fertiger Bitte: %', r; END IF;
  -- zurueck
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM pg_temp.i107('Zwei') THEN RAISE EXCEPTION '107.2: zweite nicht abgeholt'; END IF;
  -- Ergebnis erst in eine Variable: eine Unterabfrage im selben Ausdruck saehe den Stand vor dem Aufruf
  s := marketing.chat_bitte_zurueck(pg_temp.i107('Zwei'), 'Modell nicht erreichbar');
  IF s IS DISTINCT FROM 'fehler'
     OR (SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = pg_temp.i107('Zwei'))
        IS DISTINCT FROM 'fehler/Modell nicht erreichbar' THEN
    RAISE EXCEPTION '107.2: zurueck endet nicht als fehler'; END IF;
  s := marketing.chat_bitte_zurueck(pg_temp.i107('Zwei'), 'nochmal');
  IF s IS DISTINCT FROM 'fehler'
     OR (SELECT antwort FROM marketing.chat_bitten WHERE id = pg_temp.i107('Zwei'))
        IS DISTINCT FROM 'Modell nicht erreichbar' THEN
    RAISE EXCEPTION '107.2: zweites zurueck aendert etwas'; END IF;
  IF (SELECT status FROM marketing.chat_bitten WHERE id = pg_temp.i107('Drei')) IS DISTINCT FROM 'offen' THEN
    RAISE EXCEPTION '107.2: nach zurueck nicht nachgerueckt'; END IF;
  -- Bitte nicht (mehr) da (z. B. mit der Firma geloescht): fertig und zurueck werfen, kein Erfolgswert
  s := NULL;
  BEGIN
    s := marketing.chat_bitte_fertig(gen_random_uuid(), 'weg', NULL, false);
    RAISE EXCEPTION '107.2: fertig auf fehlender Bitte meldet %', coalesce(s, '(NULL)');
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Bitte ist nicht (mehr) in Arbeit' THEN RAISE; END IF;
  END;
  BEGIN
    s := marketing.chat_bitte_zurueck(gen_random_uuid(), 'weg');
    RAISE EXCEPTION '107.2: zurueck auf fehlender Bitte meldet %', coalesce(s, '(NULL)');
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Bitte ist nicht (mehr) in Arbeit' THEN RAISE; END IF;
  END;
  IF s IS NOT NULL THEN RAISE EXCEPTION '107.2: fehlende Bitte lieferte einen Wert: %', s; END IF;
  -- dritte: der Verlauf traegt die fertige erste Runde
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM pg_temp.i107('Drei')
     OR n->'verlauf' IS DISTINCT FROM '[{"bereich": "plan", "nachricht": "Eins", "antwort": "Antwort eins"}]'::jsonb THEN
    RAISE EXCEPTION '107.2: Verlauf in naechster falsch: %', n; END IF;
  s := marketing.chat_bitte_fertig(pg_temp.i107('Drei'), repeat('a', 5000), NULL, false);
  IF s IS DISTINCT FROM 'fertig'
     OR (SELECT length(antwort) FROM marketing.chat_bitten WHERE id = pg_temp.i107('Drei')) IS DISTINCT FROM 4000 THEN
    RAISE EXCEPTION '107.2: Antwort nicht auf 4000 gekuerzt'; END IF;
  IF (SELECT status FROM marketing.chat_bitten WHERE id = pg_temp.i107('Vier')) IS DISTINCT FROM 'offen' THEN
    RAISE EXCEPTION '107.2: vierte nicht nachgerueckt'; END IF;
END $$;

-- 107.3 PC aus: nicht abgeholt seit drei Minuten => fehler samt den wartenden; nicht, solange eine Bitte einer
-- anderen Firma frisch in Arbeit ist
DO $$
DECLARE v jsonb; b1 uuid; s text;
BEGIN
  -- frueheres Ende zaehlt nicht mehr als Lebenszeichen
  UPDATE marketing.chat_bitten SET fertig_am = now() - interval '1 hour'
   WHERE mandant IN ('probe_107','probe_107b') AND fertig_am IS NOT NULL;
  PERFORM pg_temp.b107('probe_107b', 'Fremd', 0);
  b1 := pg_temp.i107('Fremd');
  IF b1 IS NULL THEN RAISE EXCEPTION '107.3: Bitte von probe_107b fehlt'; END IF;
  UPDATE marketing.chat_bitten
     SET status = 'in_arbeit', versuche = 1, vergeben_bis = now() + interval '5 minutes', geaendert_am = now()
   WHERE id = b1;
  UPDATE marketing.chat_bitten SET bereit_am = now() - interval '3 minutes' WHERE id = pg_temp.i107('Vier');
  IF marketing._chat_bitten_pc_lebt() IS NOT TRUE THEN
    RAISE EXCEPTION '107.3: frische Bitte in Arbeit zaehlt nicht'; END IF;
  v := marketing.chat_verlauf('probe_107', 100);
  IF pg_temp.da107(v, 'bitte:' || pg_temp.i107('Vier'), '107.3')->>'status' IS DISTINCT FROM 'offen' THEN
    RAISE EXCEPTION '107.3: PC lebt, trotzdem verfallen'; END IF;
  -- jetzt hat der PC die fremde Bitte drei Minuten nicht angefasst
  UPDATE marketing.chat_bitten SET geaendert_am = now() - interval '3 minutes' WHERE id = b1;
  IF marketing._chat_bitten_pc_lebt() IS NOT FALSE THEN
    RAISE EXCEPTION '107.3: alte Bitte in Arbeit zaehlt als Leben'; END IF;
  v := marketing.chat_verlauf('probe_107', 100);
  IF pg_temp.da107(v, 'bitte:' || pg_temp.i107('Vier'), '107.3') - 'erstellt_am' - 'kennung' - 'hinweise' - 'angelegt'
     IS DISTINCT FROM '{"bereich": "plan", "bezug": {"bereich": "plan"}, "quelle": "leiste", "nachricht": "Vier",
          "antwort": "Der Assistent läuft am PC und ist gerade aus", "status": "fehler", "eltern": null,
          "kann": []}'::jsonb THEN
    RAISE EXCEPTION '107.3: nicht abgeholte Bitte nicht verfallen: %', pg_temp.v107(v, 'bitte:' || pg_temp.i107('Vier')); END IF;
  IF (SELECT count(*) FROM marketing.chat_bitten WHERE mandant = 'probe_107' AND nachricht IN ('Fuenf','Sechs')
        AND status = 'fehler' AND antwort = 'Der Assistent läuft am PC und ist gerade aus') IS DISTINCT FROM 2::bigint THEN
    RAISE EXCEPTION '107.3: wartende nicht mit verfallen'; END IF;
  IF (SELECT status FROM marketing.chat_bitten WHERE id = b1) IS DISTINCT FROM 'in_arbeit' THEN
    RAISE EXCEPTION '107.3: Bitte der anderen Firma angefasst'; END IF;
  s := marketing.chat_bitte_fertig(b1, 'Fremd fertig', NULL, false);
  IF s IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION '107.3: fremde Bitte nicht fertig: %', s; END IF;
END $$;

-- 107.4 Abgelaufene Vergabe: erst zurueck auf offen, beim zweiten Mal fehler
DO $$
DECLARE n jsonb; c1 uuid;
BEGIN
  PERFORM pg_temp.b107('probe_107', 'Vergabe', 40);
  c1 := pg_temp.i107('Vergabe');
  IF c1 IS NULL THEN RAISE EXCEPTION '107.4: Bitte fehlt'; END IF;
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM c1 THEN RAISE EXCEPTION '107.4: falsche Bitte abgeholt: %', n; END IF;
  UPDATE marketing.chat_bitten SET vergeben_bis = now() - interval '1 second' WHERE id = c1;
  PERFORM marketing.chat_verlauf('probe_107', 10);
  IF (SELECT status || '/' || versuche || '/' || (bereit_am = now()) || '/' || (vergeben_bis IS NULL)
        FROM marketing.chat_bitten WHERE id = c1) IS DISTINCT FROM 'offen/1/true/true' THEN
    RAISE EXCEPTION '107.4: erste abgelaufene Vergabe nicht zurueck auf offen'; END IF;
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM c1 THEN RAISE EXCEPTION '107.4: zweites Abholen falsch: %', n; END IF;
  UPDATE marketing.chat_bitten SET vergeben_bis = now() - interval '1 second' WHERE id = c1;
  PERFORM marketing.chat_verlauf('probe_107', 10);
  IF (SELECT status || '/' || versuche || '/' || antwort FROM marketing.chat_bitten WHERE id = c1)
     IS DISTINCT FROM 'fehler/2/Der Assistent ist nicht fertig geworden' THEN
    RAISE EXCEPTION '107.4: zweite abgelaufene Vergabe nicht fehler'; END IF;
END $$;

-- 107.5 Marke: frei => sofort weitergereicht; belegt => wartet; naechster reicht nach; 10 Minuten => fehler
DO $$
DECLARE r jsonb; v jsonb; m1 uuid; m2 uuid; e jsonb;
BEGIN
  IF EXISTS (SELECT 1 FROM marketing.marken_auftraege WHERE mandant = 'probe_107') THEN
    RAISE EXCEPTION '107.5: Probe-Firma hat schon Marken-Auftraege'; END IF;
  r := pg_temp.b107('probe_107', 'Marke eins', 30, 'marke', 'leiste', NULL, false, 'marke');
  IF r->>'status' IS DISTINCT FROM 'fertig' OR (r->>'weitergereicht' LIKE 'marke:%') IS NOT TRUE THEN
    RAISE EXCEPTION '107.5: freie Marke nicht weitergereicht: %', r; END IF;
  m1 := substr(r->>'weitergereicht', 7)::uuid;
  IF (SELECT mandant || '/' || art || '/' || status || '/' || nachricht FROM marketing.marken_auftraege WHERE id = m1)
     IS DISTINCT FROM 'probe_107/chat/offen/Marke eins' THEN
    RAISE EXCEPTION '107.5: Marken-Runde nicht angelegt'; END IF;
  -- Uebergabe an die Marke, waehrend sie arbeitet
  r := pg_temp.b107('probe_107', 'Marke zwei', 20, 'marke', 'uebergabe', 'bitte:' || pg_temp.i107('Drei'), false,
                    'marke');
  IF r->>'status' IS DISTINCT FROM 'wartet' OR NOT (r ? 'weitergereicht') OR r->>'weitergereicht' IS NOT NULL THEN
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
  IF pg_temp.i107('Marke eins') IS NULL OR pg_temp.i107('Marke zwei') IS NULL
     OR pg_temp.v107(v, 'bitte:' || pg_temp.i107('Marke eins')) IS NOT NULL
     OR pg_temp.v107(v, 'bitte:' || pg_temp.i107('Marke zwei')) IS NOT NULL THEN
    RAISE EXCEPTION '107.5: weitergereichte Bitte doppelt im Verlauf'; END IF;
  e := pg_temp.da107(v, 'marke:' || m2, '107.5');
  IF e->>'quelle' IS DISTINCT FROM 'uebergabe' OR e->>'eltern' IS DISTINCT FROM 'bitte:' || pg_temp.i107('Drei')
     OR e->>'bereich' IS DISTINCT FROM 'marke' OR e->'bezug' IS DISTINCT FROM '{"bereich": "marke"}'::jsonb
     OR e->>'status' IS DISTINCT FROM 'offen' OR e->'kann' IS DISTINCT FROM '[]'::jsonb
     OR e->>'nachricht' IS DISTINCT FROM 'Marke zwei' THEN
    RAISE EXCEPTION '107.5: Marken-Runde traegt quelle/eltern der Bitte nicht: %', e; END IF;
  e := pg_temp.da107(v, 'marke:' || m1, '107.5');
  IF e->>'quelle' IS DISTINCT FROM 'leiste' OR NOT (e ? 'eltern') OR e->>'eltern' IS NOT NULL
     OR e->>'antwort' IS DISTINCT FROM 'Marke fertig' OR e->>'status' IS DISTINCT FROM 'fertig' THEN
    RAISE EXCEPTION '107.5: erste Marken-Runde falsch: %', e; END IF;
  -- wartet zu lange
  r := pg_temp.b107('probe_107', 'Marke drei', 10, 'marke', 'leiste', NULL, false, 'marke');
  IF r->>'status' IS DISTINCT FROM 'wartet' THEN RAISE EXCEPTION '107.5: dritte wartet nicht: %', r; END IF;
  UPDATE marketing.chat_bitten SET erstellt_am = now() - interval '11 minutes' WHERE id = pg_temp.i107('Marke drei');
  v := marketing.chat_verlauf('probe_107', 100);
  e := pg_temp.da107(v, 'bitte:' || pg_temp.i107('Marke drei'), '107.5');
  IF e->>'status' IS DISTINCT FROM 'fehler'
     OR e->>'antwort' IS DISTINCT FROM 'Der Marken-Assistent war zu lange beschäftigt – bitte noch einmal senden' THEN
    RAISE EXCEPTION '107.5: zu lange wartende Marken-Bitte nicht fehler: %', e; END IF;
  -- Giftpille: wartende Marken-Bitte, solange die Marke noch arbeitet; dazu eine offene Bitte einer dritten Firma
  r := pg_temp.b107('probe_107', 'Marke gift', 5, 'marke', 'leiste', NULL, false, 'marke');
  IF r->>'status' IS DISTINCT FROM 'wartet' THEN RAISE EXCEPTION '107.5: Gift-Bitte wartet nicht: %', r; END IF;
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung_stand)
  VALUES ('probe_107c', 'Probe 107c', true, '{}', '{}', '{}');
  r := pg_temp.b107('probe_107c', 'Dritte Firma', 3);
  IF r->>'status' IS DISTINCT FROM 'offen' THEN RAISE EXCEPTION '107.5: Bitte von probe_107c nicht offen: %', r; END IF;
  UPDATE marketing.marken_auftraege SET status = 'fertig', antwort = 'Marke zwei fertig' WHERE id = m2;
END $$;

-- 107.5 (Fortsetzung) Giftpille: ein anderer Fehler als eine Ablehnung beim Weiterreichen an die Marke beendet nur
-- diese Bitte; naechster holt im selben Aufruf die Bitte einer anderen Firma. pult_marke_anlegen wird dafuer in der
-- Transaktion ersetzt (Definition per pg_get_functiondef gesichert, nicht kopiert) und danach wiederhergestellt.
DO $$
DECLARE v_oid oid; v_def text; v_gift uuid; v_c uuid; n jsonb; v jsonb; e jsonb; s text;
        v_vorher jsonb; v_nachher jsonb;
BEGIN
  v_gift := pg_temp.i107('Marke gift');
  v_c := (SELECT id FROM marketing.chat_bitten WHERE mandant = 'probe_107c' AND nachricht = 'Dritte Firma');
  IF v_gift IS NULL OR v_c IS NULL THEN RAISE EXCEPTION '107.5: Gift- oder Dritte-Firma-Bitte fehlt'; END IF;
  IF (SELECT count(*) FROM pg_proc p JOIN pg_namespace ns ON ns.oid = p.pronamespace
       WHERE ns.nspname = 'marketing' AND p.proname = 'pult_marke_anlegen') IS DISTINCT FROM 1::bigint THEN
    RAISE EXCEPTION '107.5: pult_marke_anlegen nicht genau einmal da'; END IF;
  v_oid := (SELECT p.oid FROM pg_proc p JOIN pg_namespace ns ON ns.oid = p.pronamespace
             WHERE ns.nspname = 'marketing' AND p.proname = 'pult_marke_anlegen');
  v_def := pg_get_functiondef(v_oid);
  -- alles andere als die beiden Bitten, vorher
  v_vorher := (SELECT jsonb_build_object(
                 'bitten', (SELECT jsonb_agg(to_jsonb(b) ORDER BY b.id) FROM marketing.chat_bitten b
                             WHERE b.id NOT IN (v_gift, v_c)),
                 'marke', (SELECT jsonb_agg(to_jsonb(a) ORDER BY a.id) FROM marketing.marken_auftraege a
                            WHERE a.mandant IN ('probe_107', 'probe_107b', 'probe_107c'))));
  EXECUTE format('CREATE OR REPLACE FUNCTION marketing.pult_marke_anlegen(%s) RETURNS %s LANGUAGE plpgsql AS %L',
                 pg_get_function_arguments(v_oid), pg_get_function_result(v_oid),
                 'BEGIN RAISE EXCEPTION ''Probe 107: Giftpille'' USING ERRCODE = ''23514''; END');
  n := marketing.chat_bitte_naechster('5 minutes');
  EXECUTE v_def;
  IF pg_get_functiondef(v_oid) IS DISTINCT FROM v_def THEN
    RAISE EXCEPTION '107.5: pult_marke_anlegen nicht wiederhergestellt'; END IF;
  IF (n->>'id')::uuid IS DISTINCT FROM v_c OR n->>'mandant' IS DISTINCT FROM 'probe_107c' THEN
    RAISE EXCEPTION '107.5: naechster holt nach der Giftpille nicht die Bitte der anderen Firma: %', n; END IF;
  IF (SELECT status || '/' || antwort || '/' || (weitergereicht IS NULL) || '/' || (vergeben_bis IS NULL)
             || '/' || (fertig_am IS NULL)
        FROM marketing.chat_bitten WHERE id = v_gift)
     IS DISTINCT FROM 'fehler/Der Wunsch ließ sich nicht an den Marken-Assistenten weitergeben – bitte auf der '
                      || 'Markenseite noch einmal sagen/true/true/true' THEN
    RAISE EXCEPTION '107.5: Gift-Bitte nicht mit dem festen Satz beendet: %',
      (SELECT to_jsonb(b) FROM marketing.chat_bitten b WHERE id = v_gift); END IF;
  IF (SELECT status || '/' || versuche FROM marketing.chat_bitten WHERE id = v_c) IS DISTINCT FROM 'in_arbeit/1' THEN
    RAISE EXCEPTION '107.5: Bitte von probe_107c nicht in Arbeit'; END IF;
  v_nachher := (SELECT jsonb_build_object(
                  'bitten', (SELECT jsonb_agg(to_jsonb(b) ORDER BY b.id) FROM marketing.chat_bitten b
                              WHERE b.id NOT IN (v_gift, v_c)),
                  'marke', (SELECT jsonb_agg(to_jsonb(a) ORDER BY a.id) FROM marketing.marken_auftraege a
                             WHERE a.mandant IN ('probe_107', 'probe_107b', 'probe_107c'))));
  IF v_nachher IS DISTINCT FROM v_vorher OR v_vorher IS NULL THEN
    RAISE EXCEPTION '107.5: die Giftpille hat noch etwas anderes veraendert'; END IF;
  -- im Verlauf: eine beendete Bitte, nicht mehr stoppbar
  v := marketing.chat_verlauf('probe_107', 100);
  e := pg_temp.da107(v, 'bitte:' || v_gift, '107.5');
  IF e->>'status' IS DISTINCT FROM 'fehler' OR e->'kann' IS DISTINCT FROM '[]'::jsonb THEN
    RAISE EXCEPTION '107.5: Gift-Bitte im Verlauf falsch: %', e; END IF;
  s := marketing.chat_bitte_fertig(v_c, 'Dritte fertig', NULL, false);
  IF s IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION '107.5: Bitte von probe_107c nicht fertig: %', s; END IF;
END $$;

-- 107.6 Uebergabe: kein Kind einer Uebergabe, hoechstens ein Kind je Runde, fremdtext bleibt und wird geerbt
DO $$
DECLARE r jsonb; n jsonb; v_m2 text;
BEGIN
  r := pg_temp.b107('probe_107', 'Kind', 5, '', 'uebergabe', 'bitte:' || pg_temp.i107('Eins'), true, 'plan');
  IF r->>'status' IS DISTINCT FROM 'offen' THEN RAISE EXCEPTION '107.6: Kind nicht offen: %', r; END IF;
  IF (SELECT quelle || '/' || eltern || '/' || fremdtext FROM marketing.chat_bitten WHERE id = pg_temp.i107('Kind'))
     IS DISTINCT FROM 'uebergabe/bitte:' || pg_temp.i107('Eins') || '/true' THEN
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
  IF v_m2 IS NULL THEN RAISE EXCEPTION '107.6: weitergereichte Marken-Runde fehlt'; END IF;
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
  IF (n->>'id')::uuid IS DISTINCT FROM pg_temp.i107('Kind') OR n->>'quelle' IS DISTINCT FROM 'uebergabe'
     OR n->>'eltern' IS DISTINCT FROM 'bitte:' || pg_temp.i107('Eins')
     OR (n->>'fremdtext')::boolean IS NOT TRUE THEN
    RAISE EXCEPTION '107.6: Kind falsch abgeholt: %', n; END IF;
  PERFORM marketing.chat_bitte_fertig(pg_temp.i107('Kind'), 'Kind fertig', NULL, false);
  IF (SELECT status || '/' || fremdtext FROM marketing.chat_bitten WHERE id = pg_temp.i107('Kind'))
     IS DISTINCT FROM 'fertig/true' THEN
    RAISE EXCEPTION '107.6: fremdtext des Kindes verloren'; END IF;
  -- Erben: Eltern-Bitte mit fremdem Text, Kind ohne Angabe
  UPDATE marketing.chat_bitten SET fremdtext = true WHERE id = pg_temp.i107('Vier');
  PERFORM pg_temp.b107('probe_107', 'Kind zwei', 4, '', 'uebergabe', 'bitte:' || pg_temp.i107('Vier'), false);
  IF (SELECT fremdtext FROM marketing.chat_bitten WHERE id = pg_temp.i107('Kind zwei')) IS NOT TRUE THEN
    RAISE EXCEPTION '107.6: fremdtext nicht geerbt'; END IF;
  PERFORM marketing.chat_bitte_stoppen('probe_107', pg_temp.i107('Kind zwei'));
END $$;

-- 107.7 Verlauf: drei Quellen, neueste zuletzt, Grenze, Editor-Runde mit inhalt und titel; probe_107b hat in
-- allen drei Quellen je eine Runde, keine davon steht im Verlauf von probe_107 und umgekehrt
DO $$
DECLARE v jsonb; k jsonb; v_inhalt uuid; v_inhalt_b uuid; e1 uuid; e2 uuid; eb uuid; mb uuid; e jsonb;
BEGIN
  -- Jede Pflichtspalte ausdruecklich (die echte Datenbank hat nicht ueberall die Vorgaben des Repos); nur id,
  -- erstellt_am und geaendert_am bleiben bei gen_random_uuid()/now(), wo die Reihenfolge sie nicht braucht.
  INSERT INTO marketing.inhalte (mandant, art, titel, status)
  VALUES ('probe_107', 'newsletter', 'Probe-Entwurf', 'entwurf')
  RETURNING id INTO v_inhalt;
  INSERT INTO marketing.chat_auftraege (inhalt, art, nachricht, kontext, status, antwort, hinweise, ergebnis, versuche,
                                        schritt, schritt_nr, erstellt_am)
  VALUES (v_inhalt, 'chat', 'Editor eins', '{}', 'fertig', 'Editor fertig', '[]', '{}', 0, '', 0,
          now() - interval '25 seconds')
  RETURNING id INTO e1;
  INSERT INTO marketing.chat_auftraege (inhalt, art, nachricht, kontext, status, antwort, hinweise, ergebnis, versuche,
                                        schritt, schritt_nr, vergeben_bis, erstellt_am)
  VALUES (v_inhalt, 'chat', 'Editor zwei', '{}', 'in_arbeit', '', '[]', '{}', 1, '', 0,
          now() + interval '5 minutes', now() - interval '1 second')
  RETURNING id INTO e2;
  -- probe_107b: je eine Marken- und Editor-Runde (die Bitte "Fremd" steht seit 107.3 in chat_bitten)
  INSERT INTO marketing.marken_auftraege (mandant, art, nachricht, kontext, status, antwort, hinweise, versuche)
  VALUES ('probe_107b', 'chat', 'Marke fremd', '{}', 'fertig', 'Marke fremd fertig', '[]', 0)
  RETURNING id INTO mb;
  INSERT INTO marketing.inhalte (mandant, art, titel, status)
  VALUES ('probe_107b', 'newsletter', 'Probe-Entwurf b', 'entwurf')
  RETURNING id INTO v_inhalt_b;
  INSERT INTO marketing.chat_auftraege (inhalt, art, nachricht, kontext, status, antwort, hinweise, ergebnis, versuche,
                                        schritt, schritt_nr)
  VALUES (v_inhalt_b, 'chat', 'Editor fremd', '{}', 'fertig', 'Editor fremd fertig', '[]', '{}', 0, '', 0)
  RETURNING id INTO eb;
  v := marketing.chat_verlauf('probe_107', 100);
  IF jsonb_typeof(v) IS DISTINCT FROM 'array'
     OR NOT EXISTS (SELECT 1 FROM jsonb_array_elements(v) x WHERE x->>'kennung' LIKE 'marke:%')
     OR NOT EXISTS (SELECT 1 FROM jsonb_array_elements(v) x WHERE x->>'kennung' LIKE 'newsletter:%')
     OR NOT EXISTS (SELECT 1 FROM jsonb_array_elements(v) x WHERE x->>'kennung' LIKE 'bitte:%') THEN
    RAISE EXCEPTION '107.7: nicht alle drei Quellen im Verlauf'; END IF;
  IF EXISTS (SELECT 1 FROM (SELECT (x->>'erstellt_am')::timestamptz AS t,
                                   lag((x->>'erstellt_am')::timestamptz) OVER (ORDER BY i) AS vorher
                              FROM jsonb_array_elements(v) WITH ORDINALITY AS a(x, i)) s
              WHERE s.t IS NULL OR s.t < s.vorher) THEN
    RAISE EXCEPTION '107.7: Verlauf nicht aufsteigend'; END IF;
  IF EXISTS (SELECT 1 FROM jsonb_array_elements(v) x
              WHERE (SELECT array_agg(f ORDER BY f) FROM jsonb_object_keys(x) f)
                    IS DISTINCT FROM ARRAY['angelegt','antwort','bereich','bezug','eltern','erstellt_am','hinweise',
                                           'kann','kennung','nachricht','quelle','status']) THEN
    RAISE EXCEPTION '107.7: Felder einer Verlaufszeile falsch'; END IF;
  e := pg_temp.da107(v, 'newsletter:' || e1, '107.7');
  IF e->>'bereich' IS DISTINCT FROM 'newsletter' OR e->'bezug'->>'inhalt' IS DISTINCT FROM v_inhalt::text
     OR e->'bezug'->>'titel' IS DISTINCT FROM 'Probe-Entwurf' OR e->'bezug'->>'bereich' IS DISTINCT FROM 'newsletter'
     OR e->>'antwort' IS DISTINCT FROM 'Editor fertig' OR e->'kann' IS DISTINCT FROM '[]'::jsonb THEN
    RAISE EXCEPTION '107.7: Editor-Runde falsch: %', e; END IF;
  IF pg_temp.da107(v, 'newsletter:' || e2, '107.7')->'kann' IS DISTINCT FROM '["stoppen"]'::jsonb THEN
    RAISE EXCEPTION '107.7: laufende Editor-Runde nicht stoppbar'; END IF;
  e := pg_temp.da107(v, 'bitte:' || pg_temp.i107('Eins'), '107.7');
  IF jsonb_array_length(e->'angelegt') IS DISTINCT FROM 10 OR e->'hinweise' IS DISTINCT FROM '["Hinweis"]'::jsonb THEN
    RAISE EXCEPTION '107.7: angelegt/hinweise der Bitte fehlen: %', e; END IF;
  -- nichts von probe_107b, aus keiner der drei Quellen
  IF pg_temp.i107('Fremd') IS NULL
     OR pg_temp.v107(v, 'bitte:' || pg_temp.i107('Fremd')) IS NOT NULL
     OR pg_temp.v107(v, 'marke:' || mb) IS NOT NULL
     OR pg_temp.v107(v, 'newsletter:' || eb) IS NOT NULL THEN
    RAISE EXCEPTION '107.7: Runde von probe_107b im Verlauf von probe_107'; END IF;
  k := marketing.chat_verlauf('probe_107', 3);
  IF jsonb_array_length(k) IS DISTINCT FROM 3
     OR k IS DISTINCT FROM (SELECT jsonb_agg(x ORDER BY i) FROM jsonb_array_elements(v) WITH ORDINALITY AS a(x, i)
                             WHERE i > jsonb_array_length(v) - 3) THEN
    RAISE EXCEPTION '107.7: Grenze liefert nicht die neuesten drei'; END IF;
  -- probe_107b sieht genau seine drei Runden, je eine aus jeder Quelle
  k := marketing.chat_verlauf('probe_107b', 100);
  IF (SELECT array_agg(x->>'kennung' ORDER BY x->>'kennung') FROM jsonb_array_elements(k) x)
     IS DISTINCT FROM (SELECT array_agg(z ORDER BY z)
                         FROM unnest(ARRAY['bitte:' || pg_temp.i107('Fremd'), 'marke:' || mb, 'newsletter:' || eb]) z)
     OR jsonb_array_length(k) IS DISTINCT FROM 3 THEN
    RAISE EXCEPTION '107.7: Verlauf von probe_107b falsch: %', k; END IF;
  IF pg_temp.da107(k, 'newsletter:' || eb, '107.7')->'bezug'->>'titel' IS DISTINCT FROM 'Probe-Entwurf b'
     OR pg_temp.da107(k, 'marke:' || mb, '107.7')->>'antwort' IS DISTINCT FROM 'Marke fremd fertig' THEN
    RAISE EXCEPTION '107.7: Runden von probe_107b falsch'; END IF;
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
  IF r->>'status' IS DISTINCT FROM 'wartet' THEN RAISE EXCEPTION '107.8: zweite wartet nicht: %', r; END IF;
  v := marketing.chat_verlauf('probe_107', 100);
  IF pg_temp.da107(v, 'bitte:' || pg_temp.i107('Stopp zwei'), '107.8')->'kann' IS DISTINCT FROM '["stoppen"]'::jsonb
     OR pg_temp.da107(v, 'bitte:' || pg_temp.i107('Stopp eins'), '107.8')->'kann'
        IS DISTINCT FROM '["stoppen"]'::jsonb THEN
    RAISE EXCEPTION '107.8: wartende/offene Bitte nicht stoppbar'; END IF;
  s := marketing.chat_bitte_stoppen('probe_107', pg_temp.i107('Stopp zwei'));
  IF s IS DISTINCT FROM 'fehler'
     OR (SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = pg_temp.i107('Stopp zwei'))
        IS DISTINCT FROM 'fehler/Gestoppt, bevor der Assistent begonnen hat' THEN
    RAISE EXCEPTION '107.8: wartende Bitte nicht gestoppt'; END IF;
  BEGIN
    PERFORM marketing.chat_bitte_stoppen('probe_107b', pg_temp.i107('Stopp eins'));
    RAISE EXCEPTION '107.8: fremde Firma konnte stoppen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Unbekannte Bitte' THEN RAISE; END IF;
  END;
  IF (SELECT status || '/' || (stopp IS NULL) FROM marketing.chat_bitten WHERE id = pg_temp.i107('Stopp eins'))
     IS DISTINCT FROM 'offen/true' THEN RAISE EXCEPTION '107.8: fremder Stopp hat etwas geaendert'; END IF;
  n := marketing.chat_bitte_naechster('5 minutes');
  IF (n->>'id')::uuid IS DISTINCT FROM pg_temp.i107('Stopp eins') THEN
    RAISE EXCEPTION '107.8: falsche Bitte abgeholt: %', n; END IF;
  s := marketing.chat_bitte_stoppen('probe_107', pg_temp.i107('Stopp eins'));
  IF s IS DISTINCT FROM 'in_arbeit'
     OR (SELECT status || '/' || (stopp IS NOT NULL) FROM marketing.chat_bitten WHERE id = pg_temp.i107('Stopp eins'))
        IS DISTINCT FROM 'in_arbeit/true' THEN
    RAISE EXCEPTION '107.8: laufende Bitte nicht vorgemerkt'; END IF;
  r := marketing.chat_bitte_weiter(pg_temp.i107('Stopp eins'), '5 minutes');
  IF r IS DISTINCT FROM '{"ok": false, "stopp": true}'::jsonb THEN
    RAISE EXCEPTION '107.8: weiter meldet keinen Stopp: %', r; END IF;
  s := marketing.chat_bitte_fertig(pg_temp.i107('Stopp eins'), 'trotzdem fertig', NULL, false);
  IF s IS DISTINCT FROM 'fehler'
     OR (SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = pg_temp.i107('Stopp eins'))
        IS DISTINCT FROM 'fehler/Gestoppt' THEN
    RAISE EXCEPTION '107.8: fertig nach Stopp nicht "Gestoppt"'; END IF;
  -- offene stoppen laesst die wartende nachruecken
  PERFORM pg_temp.b107('probe_107', 'Stopp drei', 1);
  PERFORM pg_temp.b107('probe_107', 'Stopp vier', 0);
  IF (SELECT status FROM marketing.chat_bitten WHERE id = pg_temp.i107('Stopp vier')) IS DISTINCT FROM 'wartet' THEN
    RAISE EXCEPTION '107.8: vierte wartet nicht'; END IF;
  s := marketing.chat_bitte_stoppen('probe_107', pg_temp.i107('Stopp drei'));
  IF s IS DISTINCT FROM 'fehler'
     OR (SELECT status FROM marketing.chat_bitten WHERE id = pg_temp.i107('Stopp vier')) IS DISTINCT FROM 'offen' THEN
    RAISE EXCEPTION '107.8: nach Stopp der offenen nicht nachgerueckt'; END IF;
  PERFORM marketing.chat_bitte_stoppen('probe_107', pg_temp.i107('Stopp vier'));
END $$;

-- 107.9 Rechte: keine der zwoelf neuen Funktionen (acht oeffentliche, vier Hilfen) ist fuer PUBLIC ausfuehrbar,
-- keine ist SECURITY DEFINER. Mehr wird nicht verlangt: die Aufrufer laufen als Besitzer (ueber sync/_db), und die
-- echte Datenbank hat fuer das Schema marketing keine Vorgabe-Rechte. Ob eine weitere Rolle die Funktionen
-- ausfuehren darf, haengt nur an solchen Vorgaben und wird darum nicht geprueft - die Pruefung ist mit und ohne
-- Vorgabe-Rechte dieselbe.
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
    IF has_function_privilege('public', s, 'EXECUTE') IS NOT FALSE THEN
      RAISE EXCEPTION '107.9: PUBLIC darf % ausfuehren', s; END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
              WHERE n.nspname = 'marketing' AND p.prosecdef
                AND (p.proname LIKE 'chat_bitte%' OR p.proname LIKE '_chat_bitten%' OR p.proname = 'chat_verlauf')) THEN
    RAISE EXCEPTION '107.9: SECURITY DEFINER gefunden'; END IF;
END $$;

-- 107.10 Firma loeschen (Rumpf aus 104 plus chat_bitten): eine Bitte in Arbeit sperrt; nach fertig und mit einer
-- offenen und einer wartenden Bitte geht das Loeschen durch, zaehlt chat_bitten, laesst keine Bitte der Firma stehen
-- und laesst probe_107b unberuehrt. Kommt zuletzt, weil es probe_107 abraeumt.
DO $$
DECLARE r jsonb; n jsonb; s text; a uuid; z uuid; d uuid; f uuid; v jsonb;
        v_anzahl bigint; v_b_vorher jsonb; v_b_nachher jsonb;
BEGIN
  IF EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE mandant IN ('probe_107','probe_107b')
              AND status IN ('wartet','offen','in_arbeit')) THEN
    RAISE EXCEPTION '107.10: Ausgangslage hat noch laufende Bitten'; END IF;
  PERFORM pg_temp.b107('probe_107', 'Loeschen eins', 30);
  a := pg_temp.i107('Loeschen eins');
  n := marketing.chat_bitte_naechster('5 minutes');
  IF a IS NULL OR (n->>'id')::uuid IS DISTINCT FROM a THEN
    RAISE EXCEPTION '107.10: Bitte nicht abgeholt: %', n; END IF;
  PERFORM pg_temp.b107('probe_107', 'Loeschen zwei', 20);
  PERFORM pg_temp.b107('probe_107', 'Loeschen drei', 10);
  PERFORM pg_temp.b107('probe_107b', 'Fremd offen', 0);
  z := pg_temp.i107('Loeschen zwei');
  d := pg_temp.i107('Loeschen drei');
  f := pg_temp.i107('Fremd offen');
  IF (SELECT string_agg(nachricht || '=' || status, ',' ORDER BY nachricht) FROM marketing.chat_bitten
       WHERE id IN (a, z, d, f)) IS DISTINCT FROM 'Fremd offen=offen,Loeschen drei=wartet,Loeschen eins=in_arbeit,Loeschen zwei=wartet' THEN
    RAISE EXCEPTION '107.10: Bitten nicht wie erwartet angelegt'; END IF;
  v_anzahl := (SELECT count(*) FROM marketing.chat_bitten WHERE mandant = 'probe_107');
  v_b_vorher := (SELECT jsonb_agg(to_jsonb(x) ORDER BY x.id) FROM marketing.chat_bitten x WHERE mandant = 'probe_107b');
  IF jsonb_array_length(v_b_vorher) IS DISTINCT FROM 2 THEN
    RAISE EXCEPTION '107.10: probe_107b hat nicht zwei Bitten: %', v_b_vorher; END IF;

  -- Bitte in Arbeit: abgelehnt, nichts weg
  BEGIN
    PERFORM marketing.pult_mandant_loeschen('probe_107', 'probe_107', 'verify_107');
    RAISE EXCEPTION '107.10: Firma mit Bitte in Arbeit wurde geloescht';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE 'Ein Auftrag dieser Marke laeuft gerade%' THEN RAISE; END IF;
  END;
  IF NOT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_107')
     OR (SELECT count(*) FROM marketing.chat_bitten WHERE mandant = 'probe_107') IS DISTINCT FROM v_anzahl
     OR (SELECT status FROM marketing.chat_bitten WHERE id = a) IS DISTINCT FROM 'in_arbeit' THEN
    RAISE EXCEPTION '107.10: abgelehntes Loeschen hat etwas veraendert'; END IF;

  -- fertig: die aelteste wartende rueckt nach, eine bleibt wartend
  s := marketing.chat_bitte_fertig(a, 'Loeschen fertig', NULL, false);
  IF s IS DISTINCT FROM 'fertig'
     OR (SELECT status FROM marketing.chat_bitten WHERE id = z) IS DISTINCT FROM 'offen'
     OR (SELECT status FROM marketing.chat_bitten WHERE id = d) IS DISTINCT FROM 'wartet' THEN
    RAISE EXCEPTION '107.10: nach fertig nicht eine offene und eine wartende'; END IF;

  r := marketing.pult_mandant_loeschen('probe_107', 'probe_107', 'verify_107');
  IF NOT (r ? 'chat_bitten') OR (r->>'chat_bitten')::bigint IS DISTINCT FROM v_anzahl
     OR (r->>'marken_auftraege')::int IS DISTINCT FROM 2 OR (r->>'chat_auftraege')::int IS DISTINCT FROM 2
     OR (r->>'inhalte')::int IS DISTINCT FROM 1 OR (r->>'auftraege_geschlossen')::int IS DISTINCT FROM 0
     OR r->>'mandant' IS DISTINCT FROM 'probe_107' OR r->>'von' IS DISTINCT FROM 'verify_107' THEN
    RAISE EXCEPTION '107.10: Zaehlung falsch (% Bitten erwartet): %', v_anzahl, r; END IF;
  IF v_anzahl < 3 THEN RAISE EXCEPTION '107.10: zu wenige Bitten gezaehlt: %', v_anzahl; END IF;
  IF EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE mandant = 'probe_107' OR id IN (a, z, d))
     OR EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_107')
     OR EXISTS (SELECT 1 FROM marketing.marken_auftraege WHERE mandant = 'probe_107')
     OR EXISTS (SELECT 1 FROM marketing.inhalte WHERE mandant = 'probe_107') THEN
    RAISE EXCEPTION '107.10: Reste der Firma stehen noch'; END IF;
  IF current_setting('session_replication_role') IS DISTINCT FROM 'origin' THEN
    RAISE EXCEPTION '107.10: Trigger bleiben nach dem Loeschen aus'; END IF;

  -- probe_107b unberuehrt: Bitten Zeile fuer Zeile gleich, Firma, Marken- und Editor-Runde da, Verlauf liest sie
  v_b_nachher := (SELECT jsonb_agg(to_jsonb(x) ORDER BY x.id) FROM marketing.chat_bitten x WHERE mandant = 'probe_107b');
  IF v_b_nachher IS DISTINCT FROM v_b_vorher
     OR NOT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'probe_107b')
     OR (SELECT count(*) FROM marketing.marken_auftraege WHERE mandant = 'probe_107b') IS DISTINCT FROM 1::bigint
     OR (SELECT count(*) FROM marketing.chat_auftraege c JOIN marketing.inhalte i ON i.id = c.inhalt
          WHERE i.mandant = 'probe_107b') IS DISTINCT FROM 1::bigint THEN
    RAISE EXCEPTION '107.10: probe_107b wurde veraendert'; END IF;
  v := marketing.chat_verlauf('probe_107b', 100);
  IF pg_temp.da107(v, 'bitte:' || f, '107.10')->>'status' IS DISTINCT FROM 'offen'
     OR jsonb_array_length(v) IS DISTINCT FROM 4 THEN
    RAISE EXCEPTION '107.10: Verlauf von probe_107b nach dem Loeschen falsch: %', v; END IF;

  -- der Arbeiter meldet sich zu einer mit der Firma geloeschten Bitte: Fehler statt Erfolgswert
  BEGIN
    s := marketing.chat_bitte_fertig(z, 'zu spaet', NULL, false);
    RAISE EXCEPTION '107.10: fertig auf geloeschter Bitte meldet %', s;
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Bitte ist nicht (mehr) in Arbeit' THEN RAISE; END IF;
  END;
  BEGIN
    s := marketing.chat_bitte_zurueck(z, 'zu spaet');
    RAISE EXCEPTION '107.10: zurueck auf geloeschter Bitte meldet %', s;
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IS DISTINCT FROM 'Bitte ist nicht (mehr) in Arbeit' THEN RAISE; END IF;
  END;
  RAISE NOTICE 'verify_107 ok';
END $$;
