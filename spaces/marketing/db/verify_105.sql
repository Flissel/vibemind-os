-- verify_105: Reels und Podcast-Folgen loeschen. LAEUFT NUR in der zurueckgerollten Probe (105 + verify_105):
-- die Bloecke legen Probe-Mandanten, Auftraege, Versandauftraege und Medien-Zuordnungen an -
-- nie gegen die echte Datenbank ausfuehren. Fremde Zeilen werden nicht angefasst: alles laeuft ueber die
-- Probe-Mandanten p105a und p105b und eigene Dateinamen (vid-01050..., pod-01050...). Jeder Abschnitt wirft
-- '105.N: ...', wenn er scheitert. Die Medien-Zuordnung bleibt nach jedem Loeschen stehen (keine Zeile hiesse
-- "fuer alle Firmen sichtbar"; eine zweite API-Instanz kann noch eine Kopie haben): jeder Abschnitt prueft das.
-- Funktionen werden jeweils in eine Variable gerufen und erst danach geprueft (eine Unterabfrage im selben Ausdruck
-- saehe die Aenderung der Funktion nicht).

CREATE FUNCTION pg_temp.v105(p_mandant text, p_status text, p_datei text DEFAULT NULL, p_poster text DEFAULT NULL,
                             p_vorgaenger uuid DEFAULT NULL, p_archiviert boolean DEFAULT false) RETURNS uuid
LANGUAGE sql AS $$
  INSERT INTO marketing.video_auftraege (mandant, art, titel, briefing, status, datei, poster, vorgaenger, archiviert,
                                         vergeben_bis, angelegt_von)
  VALUES (p_mandant, 'bilder', 'Probe 105', '{}', p_status, p_datei, p_poster, p_vorgaenger, p_archiviert,
          CASE WHEN p_status = 'in_arbeit' THEN now() + interval '10 minutes' END, 'betreiber')
  RETURNING id;
$$;

CREATE FUNCTION pg_temp.t105(p_mandant text, p_status text, p_datei text DEFAULT NULL) RETURNS uuid
LANGUAGE sql AS $$
  INSERT INTO marketing.ton_auftraege (mandant, titel, skript, status, datei, vergeben_bis, angelegt_von)
  VALUES (p_mandant, 'Probe 105', '[{"sprecher":"a","text":"Probe"}]', p_status, p_datei,
          CASE WHEN p_status = 'in_arbeit' THEN now() + interval '10 minutes' END, 'betreiber')
  RETURNING id;
$$;

-- Versandauftrag mit einer Mediendatei in einem Status. empfaenger steht ausdruecklich da: im Repo (043) hat die
-- Spalte DEFAULT '', auf der echten Datenbank ist sie Pflicht ohne Vorgabe - so laeuft die Probe in beiden.
CREATE FUNCTION pg_temp.s105(p_datei text, p_status text) RETURNS void
LANGUAGE sql AS $$
  INSERT INTO marketing.versandauftraege (kanal, empfaenger, kennung, nachricht, medien_datei, textsumme, status)
  VALUES ('email', 'probe-105@example.invalid', 'probe-105', 'Probe', p_datei, md5(p_datei || p_status), p_status);
$$;

CREATE FUNCTION pg_temp.m105(p_datei text) RETURNS void
LANGUAGE sql AS $$
  INSERT INTO marketing.medien_mandant (dateiname, mandant) VALUES (p_datei, 'p105a');
$$;

CREATE FUNCTION pg_temp.medien(p_datei text) RETURNS int
LANGUAGE sql AS $$ SELECT count(*)::int FROM marketing.medien_mandant WHERE dateiname = p_datei; $$;

-- 0: Probe-Mandanten
DO $$ BEGIN
  INSERT INTO marketing.mandanten (id, name, aktiv)
  VALUES ('p105a', 'Probe 105 a', true), ('p105b', 'Probe 105 b', true);
END $$;

-- 1: unbekannte id und fremder Mandant -> unbekannt, Zeile bleibt
DO $$
DECLARE v uuid; r jsonb;
BEGIN
  v := pg_temp.v105('p105a', 'fertig', 'vid-01050001-eins.mp4');
  r := marketing.video_loeschen(gen_random_uuid(), 'p105a');
  IF r <> '{"ok": false, "grund": "unbekannt"}'::jsonb THEN RAISE EXCEPTION '105.1: unbekannte id %', r; END IF;
  r := marketing.video_loeschen(v, 'p105b');
  IF r <> '{"ok": false, "grund": "unbekannt"}'::jsonb THEN RAISE EXCEPTION '105.1: fremder Mandant %', r; END IF;
  r := marketing.video_loeschen(v, NULL);
  IF r->>'grund' IS DISTINCT FROM 'unbekannt' THEN RAISE EXCEPTION '105.1: Mandant NULL %', r; END IF;
  IF NOT EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE id = v) THEN
    RAISE EXCEPTION '105.1: Zeile ist weg'; END IF;
  IF EXISTS (SELECT 1 FROM marketing.audit_log WHERE target_id = v::text) THEN
    RAISE EXCEPTION '105.1: Spur ohne Loeschen'; END IF;
END $$;

-- 2: laufende Status (auch die KI-Vorstatus) -> laeuft, Zeile bleibt
DO $$
DECLARE v uuid; r jsonb; s text;
BEGIN
  FOREACH s IN ARRAY ARRAY['offen', 'in_arbeit', 'ideen', 'bilder_laufen', 'bilder_pruefen'] LOOP
    v := pg_temp.v105('p105a', s);
    r := marketing.video_loeschen(v, 'p105a');
    IF r <> '{"ok": false, "grund": "laeuft"}'::jsonb THEN RAISE EXCEPTION '105.2: Status % ergab %', s, r; END IF;
    IF NOT EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE id = v) THEN
      RAISE EXCEPTION '105.2: Zeile mit Status % ist weg', s; END IF;
  END LOOP;
END $$;

-- 3: fertig mit Datei und Vorschaubild, nie geteilt -> Zeile weg, Medien-Zuordnung bleibt, Nachfolger bleibt ohne
-- Vorgaenger, eine Spur
DO $$
DECLARE v uuid; n uuid; r jsonb; p jsonb;
BEGIN
  v := pg_temp.v105('p105a', 'fertig', 'vid-01050003-drei.mp4', 'vid-01050003-drei.jpg');
  n := pg_temp.v105('p105a', 'fertig', 'vid-01050003-nachfolger.mp4', NULL, v);
  INSERT INTO marketing.reel_bilder (video_auftrag, nr, idee, status, datei)
  VALUES (v, 1, 'Probe eins', 'fertig', 'ki-01050003-1-1.jpg'), (v, 2, 'Probe zwei', 'fehler', NULL);
  PERFORM pg_temp.m105('vid-01050003-drei.mp4');
  PERFORM pg_temp.m105('vid-01050003-drei.jpg');
  r := marketing.video_loeschen(v, 'p105a');
  IF r <> '{"ok": true, "dateien": ["vid-01050003-drei.mp4", "vid-01050003-drei.jpg"],
            "sales_behaelt": false}'::jsonb THEN
    RAISE EXCEPTION '105.3: Antwort %', r; END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE id = v) THEN RAISE EXCEPTION '105.3: Zeile noch da'; END IF;
  IF EXISTS (SELECT 1 FROM marketing.reel_bilder WHERE video_auftrag = v) THEN
    RAISE EXCEPTION '105.3: Reel-Bilder noch da'; END IF;
  IF pg_temp.medien('vid-01050003-drei.mp4') <> 1 OR pg_temp.medien('vid-01050003-drei.jpg') <> 1 THEN
    RAISE EXCEPTION '105.3: Medien-Zuordnung geloescht'; END IF;
  IF NOT EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE id = n AND vorgaenger IS NULL) THEN
    RAISE EXCEPTION '105.3: Nachfolger fehlt oder zeigt noch auf das geloeschte Reel'; END IF;
  IF (SELECT count(*) FROM marketing.audit_log WHERE action = 'video_geloescht' AND target_id = v::text) <> 1 THEN
    RAISE EXCEPTION '105.3: nicht genau eine Spur'; END IF;
  SELECT payload INTO p FROM marketing.audit_log WHERE action = 'video_geloescht' AND target_id = v::text;
  IF p <> '{"mandant": "p105a", "status": "fertig", "dateien": ["vid-01050003-drei.mp4", "vid-01050003-drei.jpg"],
            "sales_behaelt": false}'::jsonb
     OR (SELECT actor || '|' || target_table FROM marketing.audit_log
          WHERE action = 'video_geloescht' AND target_id = v::text) <> 'pult|marketing.video_auftraege' THEN
    RAISE EXCEPTION '105.3: Spur %', p; END IF;
  -- ohne Vorschaubild nur die Datei; fehler ohne Datei: leere Liste
  v := pg_temp.v105('p105a', 'fertig', 'vid-01050003-ohne.mp4');
  r := marketing.video_loeschen(v, 'p105a');
  IF r->'dateien' <> '["vid-01050003-ohne.mp4"]'::jsonb THEN RAISE EXCEPTION '105.3: ohne Poster %', r; END IF;
  v := pg_temp.v105('p105a', 'fehler');
  r := marketing.video_loeschen(v, 'p105a');
  IF r <> '{"ok": true, "dateien": [], "sales_behaelt": false}'::jsonb THEN
    RAISE EXCEPTION '105.3: fehler %', r; END IF;
END $$;

-- 4: Versandauftrag offen oder angenommen -> Sales behaelt die Datei; nur abgelehnt -> nicht
DO $$
DECLARE v uuid; r jsonb; s text; d text;
BEGIN
  FOREACH s IN ARRAY ARRAY['offen', 'angenommen'] LOOP
    d := 'vid-01050004-' || s || '.mp4';
    v := pg_temp.v105('p105a', 'fertig', d);
    PERFORM pg_temp.m105(d);
    PERFORM pg_temp.s105(d, s);
    PERFORM pg_temp.s105(d, 'abgelehnt');
    r := marketing.video_loeschen(v, 'p105a');
    IF r <> jsonb_build_object('ok', true, 'dateien', jsonb_build_array(d), 'sales_behaelt', true) THEN
      RAISE EXCEPTION '105.4: Versand % ergab %', s, r; END IF;
    IF pg_temp.medien(d) <> 1 THEN RAISE EXCEPTION '105.4: Medien-Zuordnung bei Versand % weg', s; END IF;
    IF EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE id = v) THEN
      RAISE EXCEPTION '105.4: Zeile bei Versand % noch da', s; END IF;
    IF (SELECT payload->>'sales_behaelt' FROM marketing.audit_log WHERE target_id = v::text) <> 'true' THEN
      RAISE EXCEPTION '105.4: Spur bei Versand % ohne sales_behaelt', s; END IF;
  END LOOP;
  d := 'vid-01050004-abgelehnt.mp4';
  v := pg_temp.v105('p105a', 'fertig', d);
  PERFORM pg_temp.m105(d);
  PERFORM pg_temp.s105(d, 'abgelehnt');
  r := marketing.video_loeschen(v, 'p105a');
  IF r->>'ok' <> 'true' OR r->>'sales_behaelt' <> 'false' THEN RAISE EXCEPTION '105.4: nur abgelehnt %', r; END IF;
  IF pg_temp.medien(d) <> 1 THEN RAISE EXCEPTION '105.4: Medien-Zuordnung bei abgelehnt geloescht'; END IF;
END $$;

-- 5: laufender Neubau (Nachfolger nicht erledigt) -> neubau, Zeile bleibt; erledigter Nachfolger sperrt nicht
DO $$
DECLARE v uuid; n uuid; r jsonb; s text;
BEGIN
  v := pg_temp.v105('p105a', 'fertig', 'vid-01050005-fuenf.mp4');
  n := pg_temp.v105('p105a', 'offen', NULL, NULL, v);
  FOREACH s IN ARRAY ARRAY['offen', 'in_arbeit', 'ideen', 'bilder_pruefen'] LOOP
    UPDATE marketing.video_auftraege SET status = s WHERE id = n;
    r := marketing.video_loeschen(v, 'p105a');
    IF r <> '{"ok": false, "grund": "neubau"}'::jsonb THEN RAISE EXCEPTION '105.5: Nachfolger % ergab %', s, r; END IF;
    IF NOT EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE id = v) THEN
      RAISE EXCEPTION '105.5: Zeile bei Nachfolger % weg', s; END IF;
  END LOOP;
  UPDATE marketing.video_auftraege SET status = 'fehler' WHERE id = n;
  r := marketing.video_loeschen(v, 'p105a');
  IF r->>'ok' <> 'true' THEN RAISE EXCEPTION '105.5: Nachfolger fehler sperrt %', r; END IF;
END $$;

-- 6: Auftragsbuch: offen/in_arbeit -> auftrag; erzeugt/wartet_freigabe/fertig -> Sales behaelt; fehler -> nicht
DO $$
DECLARE a1 uuid; a2 uuid; v uuid; r jsonb; s text; d text;
BEGIN
  a1 := auftrag.anlegen('sales', 'marketing', 'p105a', 'p105a', 'reel', '{"thema":"Probe eins"}');
  a2 := auftrag.anlegen('sales', 'marketing', 'p105a', 'p105a', 'reel', '{"thema":"Probe zwei"}');
  v := pg_temp.v105('p105a', 'fertig', 'vid-01050006-sechs.mp4');
  FOREACH s IN ARRAY ARRAY['offen', 'in_arbeit'] LOOP
    UPDATE auftrag.auftraege SET stand = s, ergebnis = jsonb_build_object('video', v::text),
           vergeben_bis = CASE WHEN s = 'in_arbeit' THEN now() + interval '10 minutes' END
     WHERE id = a1;
    r := marketing.video_loeschen(v, 'p105a');
    IF r <> '{"ok": false, "grund": "auftrag"}'::jsonb THEN RAISE EXCEPTION '105.6: stand % ergab %', s, r; END IF;
    IF NOT EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE id = v) THEN
      RAISE EXCEPTION '105.6: Zeile bei stand % weg', s; END IF;
  END LOOP;
  -- ein kaputter Wert in ergebnis.video wirft keinen Cast-Fehler
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', ergebnis = '{"video":"kein-uuid"}' WHERE id = a2;
  FOREACH s IN ARRAY ARRAY['erzeugt', 'wartet_freigabe', 'fertig'] LOOP
    d := 'vid-01050006-' || replace(s, '_', '-') || '.mp4';
    v := pg_temp.v105('p105a', 'fertig', d);
    PERFORM pg_temp.m105(d);
    UPDATE auftrag.auftraege SET stand = s, vergeben_bis = NULL, ergebnis = jsonb_build_object('video', v::text)
     WHERE id = a1;
    r := marketing.video_loeschen(v, 'p105a');
    IF r <> jsonb_build_object('ok', true, 'dateien', jsonb_build_array(d), 'sales_behaelt', true) THEN
      RAISE EXCEPTION '105.6: stand % ergab %', s, r; END IF;
    IF pg_temp.medien(d) <> 1 THEN RAISE EXCEPTION '105.6: Medien-Zuordnung bei stand % weg', s; END IF;
  END LOOP;
  d := 'vid-01050006-fehler.mp4';
  v := pg_temp.v105('p105a', 'fertig', d);
  PERFORM pg_temp.m105(d);
  UPDATE auftrag.auftraege SET stand = 'fehler', vergeben_bis = NULL, ergebnis = jsonb_build_object('video', v::text)
   WHERE id = a2;
  r := marketing.video_loeschen(v, 'p105a');
  IF r <> jsonb_build_object('ok', true, 'dateien', jsonb_build_array(d), 'sales_behaelt', false) THEN
    RAISE EXCEPTION '105.6: stand fehler ergab %', r; END IF;
  IF pg_temp.medien(d) <> 1 THEN RAISE EXCEPTION '105.6: Medien-Zuordnung bei stand fehler geloescht'; END IF;
END $$;

-- 7: Sammelfunktion Video: nur fehler/abgebrochen des Mandanten, nicht archiviert, nicht mit laufendem Neubau
DO $$
DECLARE f1 uuid; f2 uuid; f3 uuid; f4 uuid; fertig uuid; nf uuid; arch uuid; fremd uuid; r jsonb;
BEGIN
  DELETE FROM marketing.video_auftraege WHERE mandant IN ('p105a', 'p105b');
  f1 := pg_temp.v105('p105a', 'fehler', NULL, 'vid-01050007-eins.jpg');
  f2 := pg_temp.v105('p105a', 'abgebrochen', 'vid-01050007-zwei.mp4');
  f3 := pg_temp.v105('p105a', 'abgebrochen');
  UPDATE marketing.video_auftraege SET erstellt_am = '2000-01-02' WHERE id = f1;
  UPDATE marketing.video_auftraege SET erstellt_am = '2000-01-01' WHERE id = f2;
  f4 := pg_temp.v105('p105a', 'fehler');
  nf := pg_temp.v105('p105a', 'offen', NULL, NULL, f4);
  fertig := pg_temp.v105('p105a', 'fertig', 'vid-01050007-fertig.mp4');
  arch := pg_temp.v105('p105a', 'fehler', NULL, NULL, NULL, true);
  fremd := pg_temp.v105('p105b', 'fehler');
  PERFORM pg_temp.m105('vid-01050007-zwei.mp4');
  PERFORM pg_temp.m105('vid-01050007-eins.jpg');
  r := marketing.video_loeschen_fehlgeschlagene('p105a');
  IF r <> '{"anzahl": 3, "eintraege": [{"dateien": ["vid-01050007-zwei.mp4"], "sales_behaelt": false},
                                       {"dateien": ["vid-01050007-eins.jpg"], "sales_behaelt": false}]}'::jsonb THEN
    RAISE EXCEPTION '105.7: Antwort %', r; END IF;
  IF pg_temp.medien('vid-01050007-zwei.mp4') <> 1 OR pg_temp.medien('vid-01050007-eins.jpg') <> 1 THEN
    RAISE EXCEPTION '105.7: Medien-Zuordnung in der Sammelfunktion geloescht'; END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE id IN (f1, f2, f3)) THEN
    RAISE EXCEPTION '105.7: fehlgeschlagene noch da'; END IF;
  IF (SELECT count(*) FROM marketing.video_auftraege WHERE id IN (f4, nf, fertig, arch, fremd)) <> 5 THEN
    RAISE EXCEPTION '105.7: zu viel geloescht'; END IF;
  r := marketing.video_loeschen_fehlgeschlagene('p105b');
  IF r <> '{"anzahl": 1, "eintraege": []}'::jsonb OR EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE id = fremd)
     OR (SELECT count(*) FROM marketing.video_auftraege WHERE mandant = 'p105a') <> 4 THEN
    RAISE EXCEPTION '105.7: fremder Mandant %', r; END IF;
  r := marketing.video_loeschen_fehlgeschlagene('p105b');
  IF r <> '{"anzahl": 0, "eintraege": []}'::jsonb THEN RAISE EXCEPTION '105.7: nichts mehr da %', r; END IF;
END $$;

-- 8: Ton: unbekannt/fremd, laeuft, fertig ohne/mit Versandauftrag, ohne Datei, Sammelfunktion, Spur ton_geloescht
DO $$
DECLARE t uuid; r jsonb; s text; d text; f1 uuid; f2 uuid; bleibt uuid[]; fremd uuid; p jsonb;
BEGIN
  t := pg_temp.t105('p105a', 'fertig', 'pod-01050008-eins.mp3');
  r := marketing.ton_loeschen(gen_random_uuid(), 'p105a');
  IF r <> '{"ok": false, "grund": "unbekannt"}'::jsonb THEN RAISE EXCEPTION '105.8: unbekannte id %', r; END IF;
  r := marketing.ton_loeschen(t, 'p105b');
  IF r <> '{"ok": false, "grund": "unbekannt"}'::jsonb
     OR NOT EXISTS (SELECT 1 FROM marketing.ton_auftraege WHERE id = t) THEN
    RAISE EXCEPTION '105.8: fremder Mandant %', r; END IF;
  FOREACH s IN ARRAY ARRAY['offen', 'in_arbeit'] LOOP
    f1 := pg_temp.t105('p105a', s);
    r := marketing.ton_loeschen(f1, 'p105a');
    IF r <> '{"ok": false, "grund": "laeuft"}'::jsonb
       OR NOT EXISTS (SELECT 1 FROM marketing.ton_auftraege WHERE id = f1) THEN
      RAISE EXCEPTION '105.8: Status % ergab %', s, r; END IF;
  END LOOP;
  -- fertig, nie geteilt: Zeile weg, Medien-Zuordnung bleibt, eine vollstaendige Spur
  PERFORM pg_temp.m105('pod-01050008-eins.mp3');
  r := marketing.ton_loeschen(t, 'p105a');
  IF r <> '{"ok": true, "dateien": ["pod-01050008-eins.mp3"], "sales_behaelt": false}'::jsonb THEN
    RAISE EXCEPTION '105.8: fertig ohne Versand %', r; END IF;
  IF EXISTS (SELECT 1 FROM marketing.ton_auftraege WHERE id = t) THEN RAISE EXCEPTION '105.8: Zeile noch da'; END IF;
  IF pg_temp.medien('pod-01050008-eins.mp3') <> 1 THEN
    RAISE EXCEPTION '105.8: Medien-Zuordnung geloescht'; END IF;
  IF (SELECT count(*) FROM marketing.audit_log WHERE action = 'ton_geloescht' AND target_id = t::text) <> 1 THEN
    RAISE EXCEPTION '105.8: nicht genau eine Spur ton_geloescht'; END IF;
  SELECT payload INTO p FROM marketing.audit_log WHERE action = 'ton_geloescht' AND target_id = t::text;
  IF p <> '{"mandant": "p105a", "status": "fertig", "dateien": ["pod-01050008-eins.mp3"],
            "sales_behaelt": false}'::jsonb
     OR (SELECT actor || '|' || target_table FROM marketing.audit_log
          WHERE action = 'ton_geloescht' AND target_id = t::text) <> 'pult|marketing.ton_auftraege' THEN
    RAISE EXCEPTION '105.8: Spur %', p; END IF;
  -- fertig mit Versandauftrag offen / angenommen -> Sales behaelt; nur abgelehnt -> nicht
  FOREACH s IN ARRAY ARRAY['offen', 'angenommen'] LOOP
    d := 'pod-01050008-' || s || '.mp3';
    t := pg_temp.t105('p105a', 'fertig', d);
    PERFORM pg_temp.m105(d);
    PERFORM pg_temp.s105(d, s);
    r := marketing.ton_loeschen(t, 'p105a');
    IF r <> jsonb_build_object('ok', true, 'dateien', jsonb_build_array(d), 'sales_behaelt', true)
       OR pg_temp.medien(d) <> 1 THEN
      RAISE EXCEPTION '105.8: Versand % ergab %', s, r; END IF;
  END LOOP;
  d := 'pod-01050008-abgelehnt.mp3';
  t := pg_temp.t105('p105a', 'fertig', d);
  PERFORM pg_temp.m105(d);
  PERFORM pg_temp.s105(d, 'abgelehnt');
  r := marketing.ton_loeschen(t, 'p105a');
  IF r <> jsonb_build_object('ok', true, 'dateien', jsonb_build_array(d), 'sales_behaelt', false)
     OR pg_temp.medien(d) <> 1 THEN
    RAISE EXCEPTION '105.8: nur abgelehnt ergab %', r; END IF;
  -- ohne Datei (fehler): leere Liste
  t := pg_temp.t105('p105a', 'fehler');
  r := marketing.ton_loeschen(t, 'p105a');
  IF r <> '{"ok": true, "dateien": [], "sales_behaelt": false}'::jsonb THEN
    RAISE EXCEPTION '105.8: fehler ohne Datei %', r; END IF;
  -- Sammelfunktion
  DELETE FROM marketing.ton_auftraege WHERE mandant IN ('p105a', 'p105b');
  f1 := pg_temp.t105('p105a', 'fehler', 'pod-01050008-fehler.mp3');
  f2 := pg_temp.t105('p105a', 'abgebrochen');
  bleibt := ARRAY[pg_temp.t105('p105a', 'fertig', 'pod-01050008-fertig.mp3'), pg_temp.t105('p105a', 'offen'),
                  pg_temp.t105('p105a', 'in_arbeit')];
  fremd := pg_temp.t105('p105b', 'fehler');
  PERFORM pg_temp.m105('pod-01050008-fehler.mp3');
  r := marketing.ton_loeschen_fehlgeschlagene('p105a');
  IF r <> '{"anzahl": 2,
            "eintraege": [{"dateien": ["pod-01050008-fehler.mp3"], "sales_behaelt": false}]}'::jsonb THEN
    RAISE EXCEPTION '105.8: Sammelfunktion %', r; END IF;
  IF pg_temp.medien('pod-01050008-fehler.mp3') <> 1 THEN
    RAISE EXCEPTION '105.8: Medien-Zuordnung in der Sammelfunktion geloescht'; END IF;
  IF EXISTS (SELECT 1 FROM marketing.ton_auftraege WHERE id IN (f1, f2))
     OR (SELECT count(*) FROM marketing.ton_auftraege WHERE id = ANY(bleibt)) <> 3
     OR NOT EXISTS (SELECT 1 FROM marketing.ton_auftraege WHERE id = fremd) THEN
    RAISE EXCEPTION '105.8: Sammelfunktion hat die falschen Zeilen geloescht'; END IF;
END $$;

-- 9: Rechte: weder anon noch authenticated noch sales_app duerfen loeschen
DO $$
DECLARE rolle text; f text;
BEGIN
  FOREACH rolle IN ARRAY ARRAY['anon', 'authenticated', 'sales_app'] LOOP
    FOREACH f IN ARRAY ARRAY['marketing.video_loeschen(uuid,text)', 'marketing.ton_loeschen(uuid,text)',
                             'marketing.video_loeschen_fehlgeschlagene(text)',
                             'marketing.ton_loeschen_fehlgeschlagene(text)'] LOOP
      IF has_function_privilege(rolle, f, 'EXECUTE') THEN
        RAISE EXCEPTION '105.9: % darf % ausfuehren', rolle, f; END IF;
    END LOOP;
  END LOOP;
END $$;

-- 10: video_sales_behaelt (Rueckfrage vor dem Loeschen) listet genau die Reels, fuer die video_loeschen danach
-- sales_behaelt = true meldet: Auftragsbuch und Versandauftrag, auch archiviert; nicht laufende Reels, nicht
-- Auftragsbuch abgebrochen, nicht die andere Firma; leere Firma -> []; PUBLIC darf beide Funktionen nicht.
-- Eigener Probe-Laden: die Tagesgrenze im Auftragsbuch (5 je Absender und Laden) zaehlt Abschnitt 6 mit.
DO $$
DECLARE a1 uuid; a2 uuid; a3 uuid; a4 uuid; buch uuid; buch2 uuid; buch3 uuid; versand uuid; frei uuid;
        laeuft uuid; abgebr uuid; fremd uuid; l jsonb; r jsonb; z record; n int := 0; rolle text; f text;
BEGIN
  DELETE FROM marketing.video_auftraege WHERE mandant IN ('p105a', 'p105b');
  l := marketing.video_sales_behaelt('p105b');
  IF l IS DISTINCT FROM '[]'::jsonb THEN RAISE EXCEPTION '105.10: leere Firma %', l; END IF;
  l := marketing.video_sales_behaelt(NULL);
  IF l IS DISTINCT FROM '[]'::jsonb THEN RAISE EXCEPTION '105.10: Firma NULL %', l; END IF;
  a1 := auftrag.anlegen('sales', 'marketing', 'p105-laden10', 'p105a', 'reel', '{"thema":"Probe drei"}');
  a2 := auftrag.anlegen('sales', 'marketing', 'p105-laden10', 'p105a', 'reel', '{"thema":"Probe vier"}');
  a3 := auftrag.anlegen('sales', 'marketing', 'p105-laden10', 'p105a', 'reel', '{"thema":"Probe fuenf"}');
  a4 := auftrag.anlegen('sales', 'marketing', 'p105-laden10', 'p105a', 'reel', '{"thema":"Probe sechs"}');
  buch := pg_temp.v105('p105a', 'fertig', 'vid-01050010-buch.mp4');
  buch2 := pg_temp.v105('p105a', 'fehler');
  buch3 := pg_temp.v105('p105a', 'fertig', 'vid-01050010-buch-fertig.mp4');
  versand := pg_temp.v105('p105a', 'fertig', 'vid-01050010-versand.mp4', NULL, NULL, true);
  frei := pg_temp.v105('p105a', 'abgebrochen', 'vid-01050010-frei.mp4');
  laeuft := pg_temp.v105('p105a', 'in_arbeit', 'vid-01050010-laeuft.mp4');
  abgebr := pg_temp.v105('p105a', 'fertig', 'vid-01050010-abgebrochen.mp4');
  fremd := pg_temp.v105('p105b', 'fertig', 'vid-01050010-fremd.mp4');
  UPDATE auftrag.auftraege SET stand = 'wartet_freigabe', vergeben_bis = NULL,
         ergebnis = jsonb_build_object('video', buch::text) WHERE id = a1;
  UPDATE auftrag.auftraege SET stand = 'erzeugt', vergeben_bis = NULL,
         ergebnis = jsonb_build_object('video', buch2::text) WHERE id = a2;
  UPDATE auftrag.auftraege SET stand = 'fertig', vergeben_bis = NULL,
         ergebnis = jsonb_build_object('video', buch3::text) WHERE id = a4;
  UPDATE auftrag.auftraege SET stand = 'abgebrochen', vergeben_bis = NULL,
         ergebnis = jsonb_build_object('video', abgebr::text) WHERE id = a3;
  PERFORM pg_temp.s105('vid-01050010-versand.mp4', 'angenommen');
  PERFORM pg_temp.s105('vid-01050010-frei.mp4', 'abgelehnt');
  PERFORM pg_temp.s105('vid-01050010-laeuft.mp4', 'offen');
  PERFORM pg_temp.s105('vid-01050010-fremd.mp4', 'offen');
  l := marketing.video_sales_behaelt('p105a');
  IF jsonb_typeof(l) <> 'array' OR jsonb_array_length(l) <> 4
     OR NOT (l ? buch::text AND l ? buch2::text AND l ? buch3::text AND l ? versand::text) THEN
    RAISE EXCEPTION '105.10: Liste %', l; END IF;
  l := marketing.video_sales_behaelt('p105b');
  IF l <> jsonb_build_array(fremd::text) THEN RAISE EXCEPTION '105.10: andere Firma %', l; END IF;
  -- dieselbe Antwort wie video_loeschen: jede erledigte Zeile loeschen und sales_behaelt vergleichen
  l := marketing.video_sales_behaelt('p105a');
  FOR z IN SELECT id FROM marketing.video_auftraege
            WHERE mandant = 'p105a' AND status IN ('fertig', 'fehler', 'abgebrochen') ORDER BY id LOOP
    r := marketing.video_loeschen(z.id, 'p105a');
    IF r->>'ok' <> 'true' OR (r->>'sales_behaelt')::boolean IS DISTINCT FROM (l ? z.id::text) THEN
      RAISE EXCEPTION '105.10: % meldet %, Liste %', z.id, r, l; END IF;
    n := n + 1;
  END LOOP;
  IF n <> 6 THEN RAISE EXCEPTION '105.10: % statt 6 Reels verglichen', n; END IF;
  IF NOT EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE id = laeuft) THEN
    RAISE EXCEPTION '105.10: laufendes Reel geloescht'; END IF;
  FOREACH rolle IN ARRAY ARRAY['anon', 'authenticated', 'sales_app'] LOOP
    FOREACH f IN ARRAY ARRAY['marketing.video_bleibt_bei_sales(uuid,text)', 'marketing.video_sales_behaelt(text)'] LOOP
      IF has_function_privilege(rolle, f, 'EXECUTE') THEN
        RAISE EXCEPTION '105.10: % darf % ausfuehren', rolle, f; END IF;
    END LOOP;
  END LOOP;
END $$;

SELECT 'verify_105 ok' AS ergebnis;
