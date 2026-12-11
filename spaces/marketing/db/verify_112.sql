-- verify_112: Werkbank im Selbstlauf (112). LAEUFT NUR in der zurueckgerollten migration_probe (112 + verify_112):
-- die Bloecke legen Probe-Auftraege an - nie gegen die echte Datenbank ausfuehren. Fremde Zeilen werden nicht
-- angefasst: die Probe-Auftraege werden direkt auf in_arbeit gesetzt (nicht ueber video_naechster). Laeden p112a..p112f
-- (Tagesgrenze 2 Videos je Laden; die Grenze von 20 je Absender zaehlt die echten Auftraege von heute mit).
-- o1 = Hauptweg (Gliederung bis an Sales und zurueck), o2 = Grenzen von video_selbst_entscheiden, r1 = Reel.
-- Teil B: o3 = Wunsch-Entwurf und neu_mit_wunsch in geplant/text_wartet, o4 = Rueckweg von erzeugt und Verbessern,
-- o5 = Ganz neu.
-- Abschluss: o6 = Sales markiert den Versand, o7 = Versand verweigert in der Werkbank, dann werkbank -> fertig.
-- Kein eigenes BEGIN/COMMIT: die Probe laeuft in der umschliessenden Transaktion (die Temp-Tabelle t112 und die
-- pg_temp-Hilfen gehen mit dem ROLLBACK).
-- Teil B haengt seine Bloecke (112.9 ...) vor dem Schluss an.

CREATE TEMP TABLE t112 (k text PRIMARY KEY, v uuid);

-- Hilfe: Video-Auftrag von sales an marketing in in_arbeit, mit Werk und Gliederung (n Szenen, Vorschlag wartend)
CREATE FUNCTION pg_temp.v112_werk(p_laden text, p_n int) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE a uuid; g jsonb;
BEGIN
  a := auftrag.anlegen('sales', 'marketing', p_laden, 'probe', 'video', '{"thema":"Sauerteig"}');
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;
  PERFORM marketing.video_werk_beginnen(a);
  g := jsonb_build_object('titel', 'Sauerteig', 'stufen', jsonb_build_array(jsonb_build_object('name', 'Alles',
         'szenen', (SELECT jsonb_agg(jsonb_build_object('kurz', 's' || i)) FROM generate_series(1, p_n) i))));
  IF marketing.video_gliederung_setzen(a, g, '[]') IS NULL THEN RAISE EXCEPTION 'verify_112: Gliederung'; END IF;
  RETURN a;
END $$;

-- Hilfe: Kennung des lebenden Gliederungs-Vorschlags
CREATE FUNCTION pg_temp.v112_k(p_auftrag uuid) RETURNS text LANGUAGE sql AS $$
  SELECT kennung FROM marketing.video_vorschlaege
   WHERE auftrag = p_auftrag AND tor = 'gliederung' AND stand IN ('wartend', 'offen');
$$;

-- 112.1: Spalten da (Typ, Pflicht, Vorgabe) und die Grenze von wunsch_entwurf greift
DO $$ DECLARE f text; BEGIN
  IF (SELECT count(*) FROM information_schema.columns
       WHERE table_schema = 'marketing' AND table_name = 'video_werke' AND is_nullable = 'NO'
         AND ((column_name = 'aufrufe_basis' AND data_type = 'integer' AND column_default = '0')
           OR (column_name = 'alte_szenen' AND data_type = 'jsonb' AND column_default = '''[]''::jsonb')
           OR (column_name = 'variante_ab' AND data_type = 'integer' AND column_default = '0')))
     IS DISTINCT FROM 3::bigint THEN
    RAISE EXCEPTION '112.1: Spalten von video_werke fehlen oder falsch'; END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'marketing' AND table_name = 'video_szenen' AND column_name = 'wunsch_entwurf'
                    AND data_type = 'text' AND is_nullable = 'YES' AND column_default IS NULL) THEN
    RAISE EXCEPTION '112.1: video_szenen.wunsch_entwurf fehlt oder falsch'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'marketing.video_szenen'::regclass
                  AND conname = 'video_szenen_wunsch_entwurf_chk' AND contype = 'c') THEN
    RAISE EXCEPTION '112.1: CHECK auf wunsch_entwurf fehlt'; END IF;
  FOREACH f IN ARRAY ARRAY['_video_gesendet(uuid)', 'video_selbst_entscheiden(uuid)', 'video_an_sales(uuid,integer)',
                           'video_hf_abschalten(uuid)', 'video_szene_wunsch_entwurf(uuid,text)',
                           'video_szene_neu_mit_wunsch(uuid,text)', 'video_verbessern(uuid)',
                           'video_ganz_neu(uuid,text)'] LOOP
    IF to_regprocedure('marketing.' || f) IS NULL THEN RAISE EXCEPTION '112.1: Funktion % fehlt', f; END IF;
    IF has_function_privilege('public', 'marketing.' || f, 'EXECUTE') THEN
      RAISE EXCEPTION '112.1: PUBLIC darf % ausfuehren', f; END IF;
  END LOOP;
END $$;

-- 0: o1 mit vier Szenen ab variante_ab 3, Gliederung wartend
DO $$ DECLARE a uuid; BEGIN
  a := pg_temp.v112_werk('p112a', 4);
  INSERT INTO t112 VALUES ('o1', a);
  UPDATE marketing.video_werke SET variante_ab = 3 WHERE auftrag = a;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'werkbank' THEN
    RAISE EXCEPTION '112.0: Auftrag nicht werkbank'; END IF;
END $$;

-- 112.2: Weg 'selbst' nimmt an (passt -> angenommen, ohne Haken); ein unbekannter Weg nicht
DO $$
DECLARE a uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o1');
        k text; r jsonb;
BEGIN
  k := pg_temp.v112_k(a);
  r := marketing.video_entscheiden(k, 'passt', 'fremd');
  IF r IS DISTINCT FROM '{"ok": false}'::jsonb
     OR (SELECT stand FROM marketing.video_vorschlaege WHERE kennung = k) IS DISTINCT FROM 'wartend' THEN
    RAISE EXCEPTION '112.2: unbekannter Weg angenommen %', r; END IF;
  r := marketing.video_entscheiden(k, 'passt', 'selbst');
  IF r IS DISTINCT FROM '{"ok": true, "stand": "text_ok"}'::jsonb THEN
    RAISE EXCEPTION '112.2: selbst nicht angenommen %', r; END IF;
  IF (SELECT stand || '/' || abgehakt || '/' || (entschieden_am IS NOT NULL)
        FROM marketing.video_vorschlaege WHERE kennung = k) IS DISTINCT FROM 'angenommen/false/true' THEN
    RAISE EXCEPTION '112.2: Vorschlag nicht angenommen'; END IF;
END $$;

-- 112.4: Nach der Gliederung entstehen die Szenen mit variante = variante_ab
DO $$
DECLARE a uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o1');
BEGIN
  IF (SELECT count(*) FROM marketing.video_szenen WHERE auftrag = a) IS DISTINCT FROM 4::bigint
     OR EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = a AND variante IS DISTINCT FROM 3) THEN
    RAISE EXCEPTION '112.4: Szenen nicht mit variante_ab angelegt'; END IF;
  INSERT INTO t112 SELECT 's' || nr, id FROM marketing.video_szenen WHERE auftrag = a;
END $$;

-- 112.3: video_selbst_entscheiden ist 0 fuer reel, fuer an <> marketing und fuer einen fertigen Auftrag (der
-- Vorschlag lebt danach weiter); fuer den echten Fall 1, danach 0
DO $$ DECLARE a uuid; n int; BEGIN
  a := pg_temp.v112_werk('p112b', 2);
  INSERT INTO t112 VALUES ('o2', a);
  UPDATE auftrag.auftraege SET art = 'reel' WHERE id = a;
  n := marketing.video_selbst_entscheiden(a);
  IF n IS DISTINCT FROM 0 THEN RAISE EXCEPTION '112.3: reel entschieden (%)', n; END IF;
  UPDATE auftrag.auftraege SET art = 'video', an = 'rowboat' WHERE id = a;
  n := marketing.video_selbst_entscheiden(a);
  IF n IS DISTINCT FROM 0 THEN RAISE EXCEPTION '112.3: an rowboat entschieden (%)', n; END IF;
  UPDATE auftrag.auftraege SET an = 'marketing', stand = 'fertig' WHERE id = a;
  n := marketing.video_selbst_entscheiden(a);
  IF n IS DISTINCT FROM 0 THEN RAISE EXCEPTION '112.3: fertig entschieden (%)', n; END IF;
  IF pg_temp.v112_k(a) IS NULL THEN RAISE EXCEPTION '112.3: Vorschlag trotz 0 geschlossen'; END IF;
  UPDATE auftrag.auftraege SET stand = 'werkbank' WHERE id = a;
  n := marketing.video_selbst_entscheiden(a);
  IF n IS DISTINCT FROM 1 OR pg_temp.v112_k(a) IS NOT NULL THEN
    RAISE EXCEPTION '112.3: lebender Vorschlag nicht entschieden (%)', n; END IF;
  n := marketing.video_selbst_entscheiden(a);
  IF n IS DISTINCT FROM 0 THEN RAISE EXCEPTION '112.3: zweimal entschieden (%)', n; END IF;
END $$;

-- 112.5: Alle Szenen von o1 ueber 'selbst' bis fertig (Texte per video_selbst_entscheiden), dann bleibt der
-- Auftrag nach video_fertig_setzen auf werkbank; Fassung und Datei stehen im Werk und im Ergebnis
DO $$
DECLARE a uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o1');
        s record; k text; n jsonb; r jsonb;
BEGIN
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = a ORDER BY nr LOOP
    k := marketing.video_szene_text_setzen(s.id, '{"sprechtext":"Probetext","bildart":"slide"}');
    IF k IS NULL THEN RAISE EXCEPTION '112.5: Text nicht angenommen'; END IF;
  END LOOP;
  IF marketing.video_selbst_entscheiden(a) IS DISTINCT FROM 4 THEN
    RAISE EXCEPTION '112.5: Texte nicht entschieden'; END IF;
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = a ORDER BY nr LOOP
    n := marketing.video_szene_nehmen(a, interval '20 min');
    IF (n->>'id')::uuid IS DISTINCT FROM s.id THEN RAISE EXCEPTION '112.5: falsche Szene genommen %', n; END IF;
    k := marketing.video_szene_clip_setzen(s.id, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION '112.5: Clip nicht fertig %', r; END IF;
  END LOOP;
  IF NOT marketing.video_fertig_setzen(a, '{"datei":"wb-0123abcd-video-f1.mp4","titel":"Sauerteig"}') THEN
    RAISE EXCEPTION '112.5: Video nicht gemeldet'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'werkbank' THEN
    RAISE EXCEPTION '112.5: Auftrag nicht auf werkbank geblieben'; END IF;
  IF (SELECT video_fassung || '/' || video_datei || '/' || video_veraltet FROM marketing.video_werke WHERE auftrag = a)
     IS DISTINCT FROM '1/wb-0123abcd-video-f1.mp4/false' THEN
    RAISE EXCEPTION '112.5: Werk falsch'; END IF;
  IF (SELECT ergebnis->>'datei' || '/' || (ergebnis->>'fassung') || '/' || (ergebnis->>'titel')
        FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'wb-0123abcd-video-f1.mp4/1/Sauerteig' THEN
    RAISE EXCEPTION '112.5: Ergebnis ohne datei/fassung/titel'; END IF;
  IF (marketing._video_werk_json(a)->>'gesendet')::boolean IS DISTINCT FROM false
     OR (marketing._video_werk_json(a)->>'aufrufe_basis')::int IS DISTINCT FROM 0
     OR marketing._video_werk_json(a) ? 'alte_szenen' THEN
    RAISE EXCEPTION '112.5: Werk-JSON falsch'; END IF;
END $$;

-- 112.6: video_an_sales lehnt ab bei veraltet, falscher Fassung, Fassung 0, gesendet und Stand erzeugt; nimmt die
-- aktuelle Fassung (werkbank -> erzeugt, der Vermerk kein_kanal wird geloescht)
DO $$
DECLARE a uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o1');
BEGIN
  UPDATE marketing.video_werke SET video_veraltet = true WHERE auftrag = a;
  IF marketing.video_an_sales(a, 1) THEN RAISE EXCEPTION '112.6: veraltet angenommen'; END IF;
  UPDATE marketing.video_werke SET video_veraltet = false WHERE auftrag = a;
  IF marketing.video_an_sales(a, 2) THEN RAISE EXCEPTION '112.6: falsche Fassung angenommen'; END IF;
  IF marketing.video_an_sales(a, 0) OR marketing.video_an_sales(a, NULL) THEN
    RAISE EXCEPTION '112.6: Fassung 0 angenommen'; END IF;
  PERFORM auftrag.ergebnis_mischen(a, '{"gesendet": true}');
  IF NOT marketing._video_gesendet(a) THEN RAISE EXCEPTION '112.6: gesendet nicht erkannt'; END IF;
  IF marketing.video_an_sales(a, 1) THEN RAISE EXCEPTION '112.6: gesendet angenommen'; END IF;
  PERFORM auftrag.ergebnis_mischen(a, '{"gesendet": false, "kein_kanal": true, "kein_kanal_fassung": 1}');
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'werkbank' THEN
    RAISE EXCEPTION '112.6: abgelehnter Aufruf hat den Stand geaendert'; END IF;
  IF NOT marketing.video_an_sales(a, 1) THEN RAISE EXCEPTION '112.6: aktuelle Fassung abgelehnt'; END IF;
  IF (SELECT stand || '/' || (ergebnis->'kein_kanal') || '/' || (ergebnis->'kein_kanal_fassung')
        FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'erzeugt/null/null' THEN
    RAISE EXCEPTION '112.6: nicht erzeugt oder kein_kanal steht noch'; END IF;
  IF marketing.video_an_sales(a, 1) THEN RAISE EXCEPTION '112.6: Stand erzeugt angenommen'; END IF;
END $$;

-- 112.7: sales_stand_setzen erzeugt -> werkbank ist true fuer Video, false fuer werkbank -> erzeugt und fuer Reels
DO $$
DECLARE a uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o1');
        r uuid;
BEGIN
  IF NOT auftrag.sales_stand_setzen(a, 'erzeugt', 'werkbank') THEN
    RAISE EXCEPTION '112.7: Rueckweg erzeugt -> werkbank abgelehnt'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'werkbank' THEN
    RAISE EXCEPTION '112.7: nicht zurueck auf werkbank'; END IF;
  IF auftrag.sales_stand_setzen(a, 'werkbank', 'erzeugt') THEN
    RAISE EXCEPTION '112.7: Sales darf werkbank -> erzeugt'; END IF;
  r := auftrag.anlegen('sales', 'marketing', 'p112c', 'probe', 'reel', '{}');
  INSERT INTO t112 VALUES ('r1', r);
  UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = r;
  IF auftrag.sales_stand_setzen(r, 'erzeugt', 'werkbank') THEN
    RAISE EXCEPTION '112.7: Reel erzeugt -> werkbank'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = r) IS DISTINCT FROM 'erzeugt' THEN
    RAISE EXCEPTION '112.7: Reel veraendert'; END IF;
END $$;

-- 112.8: video_hf_abschalten stellt Higgsfield-Uebergaenge auf Blende, verwirft wartende Clips, laesst bestellte
-- stehen und macht ein vorhandenes Video veraltet; ein zweiter Lauf aendert nichts mehr
DO $$
DECLARE a uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o1');
        r jsonb; v int;
BEGIN
  UPDATE marketing.video_szenen SET uebergang = 'higgsfield' WHERE auftrag = a AND nr IN (2, 3, 4);
  -- jede Pflichtspalte ausdruecklich (die echte Datenbank kann Pflichtspalten ohne Vorgabe haben)
  INSERT INTO marketing.video_hf_clips (id, auftrag, art, von_szene, nach_szene, von_variante, nach_variante, versuch,
                                        prompt, modell, dauer_s, preis, stand, hf_auftrag, angelegt, geaendert)
  SELECT gen_random_uuid(), a, 'uebergang', vs.id, ns.id, vs.variante, ns.variante, 1, 'Probe', 'kling3_0', 3, 1,
         CASE ns.nr WHEN 2 THEN 'vorgeschlagen' WHEN 3 THEN 'freigegeben' ELSE 'bestellt' END,
         CASE ns.nr WHEN 4 THEN 'hf-probe-112' END, now(), now()
    FROM marketing.video_szenen ns
    JOIN marketing.video_szenen vs ON vs.auftrag = ns.auftrag AND vs.nr = ns.nr - 1
   WHERE ns.auftrag = a AND ns.nr IN (2, 3, 4);
  r := marketing.video_hf_abschalten(a);
  IF r IS DISTINCT FROM '{"szenen": 3, "clips": 2, "bestellt": 1}'::jsonb THEN
    RAISE EXCEPTION '112.8: Antwort %', r; END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = a AND uebergang = 'higgsfield')
     OR (SELECT count(*) FROM marketing.video_szenen WHERE auftrag = a AND uebergang = 'blende')
        IS DISTINCT FROM 3::bigint THEN
    RAISE EXCEPTION '112.8: nicht auf Blende umgestellt'; END IF;
  IF (SELECT string_agg(h.stand || ':' || coalesce(h.hf_auftrag, '-'), ',' ORDER BY s.nr)
        FROM marketing.video_hf_clips h JOIN marketing.video_szenen s ON s.id = h.nach_szene WHERE h.auftrag = a)
     IS DISTINCT FROM 'verworfen:-,verworfen:-,bestellt:hf-probe-112' THEN
    RAISE EXCEPTION '112.8: Clips falsch behandelt'; END IF;
  IF NOT (SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = a) THEN
    RAISE EXCEPTION '112.8: vorhandenes Video nicht veraltet'; END IF;
  UPDATE marketing.video_werke SET video_veraltet = false WHERE auftrag = a;
  r := marketing.video_hf_abschalten(a);
  IF r IS DISTINCT FROM '{"szenen": 0, "clips": 0, "bestellt": 1}'::jsonb
     OR (SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = a) THEN
    RAISE EXCEPTION '112.8: zweiter Lauf hat etwas geaendert %', r; END IF;
  IF marketing.video_hf_abschalten(gen_random_uuid()) IS NOT NULL THEN
    RAISE EXCEPTION '112.8: unbekanntes Werk'; END IF;
END $$;

-- ===== Teil B =====

-- Hilfe: Szene nr eines Probe-Auftrags
CREATE FUNCTION pg_temp.v112_s(p_auftrag uuid, p_nr int) RETURNS uuid LANGUAGE sql AS $$
  SELECT id FROM marketing.video_szenen WHERE auftrag = p_auftrag AND nr = p_nr;
$$;

-- 112.9: Wunsch-Entwurf in jedem Stand der Szene, getrimmt; loest nichts aus; Leerraum leert; mehr als 2000 Zeichen
-- und ein beendeter Auftrag: false, nichts aendert sich
DO $$ DECLARE a uuid; s1 uuid; s2 uuid; k text; BEGIN
  a := pg_temp.v112_werk('p112d', 2);
  INSERT INTO t112 VALUES ('o3', a);
  IF NOT (marketing.video_entscheiden(pg_temp.v112_k(a), 'passt', 'selbst')->>'ok')::boolean THEN
    RAISE EXCEPTION '112.9: Gliederung'; END IF;
  s1 := pg_temp.v112_s(a, 1);
  s2 := pg_temp.v112_s(a, 2);
  k := marketing.video_szene_text_setzen(s2, '{"sprechtext":"Probetext","bildart":"slide"}');
  IF NOT marketing.video_szene_wunsch_entwurf(s1, '  Bitte waermer  ')
     OR NOT marketing.video_szene_wunsch_entwurf(s2, 'Zwei anders') THEN
    RAISE EXCEPTION '112.9: Entwurf abgelehnt'; END IF;
  IF (SELECT string_agg(nr || ':' || stand || ':' || wunsch_entwurf || ':' || coalesce(wunsch, '-') || ':'
                        || cardinality(wuensche), ',' ORDER BY nr)
        FROM marketing.video_szenen WHERE auftrag = a)
     IS DISTINCT FROM '1:geplant:Bitte waermer:-:0,2:text_wartet:Zwei anders:-:0' THEN
    RAISE EXCEPTION '112.9: Entwurf falsch gespeichert oder etwas ausgeloest'; END IF;
  IF (SELECT stand FROM marketing.video_vorschlaege WHERE kennung = k) IS DISTINCT FROM 'wartend' THEN
    RAISE EXCEPTION '112.9: Vorschlag angefasst'; END IF;
  -- Aufruf und Nachsehen getrennt: eine Abfrage im selben Ausdruck saehe die Aenderung der Funktion nicht
  IF marketing.video_szene_wunsch_entwurf(s1, repeat('x', 2001)) THEN
    RAISE EXCEPTION '112.9: 2001 Zeichen angenommen'; END IF;
  IF (SELECT wunsch_entwurf FROM marketing.video_szenen WHERE id = s1) IS DISTINCT FROM 'Bitte waermer' THEN
    RAISE EXCEPTION '112.9: 2001 Zeichen haben geaendert'; END IF;
  UPDATE auftrag.auftraege SET stand = 'abgebrochen' WHERE id = a;
  IF marketing.video_szene_wunsch_entwurf(s1, 'neu') THEN RAISE EXCEPTION '112.9: beendet angenommen'; END IF;
  UPDATE auftrag.auftraege SET stand = 'werkbank' WHERE id = a;
  IF NOT marketing.video_szene_wunsch_entwurf(s1, E'  \n ') THEN
    RAISE EXCEPTION '112.9: Leerraum abgelehnt'; END IF;
  IF (SELECT wunsch_entwurf FROM marketing.video_szenen WHERE id = s1) IS NOT NULL THEN
    RAISE EXCEPTION '112.9: Leerraum leert nicht'; END IF;
  IF marketing.video_szene_wunsch_entwurf(gen_random_uuid(), 'x') THEN
    RAISE EXCEPTION '112.9: unbekannte Szene'; END IF;
END $$;

-- 112.10: neu_mit_wunsch je Stand (geplant: nur Wunsch; text_wartet: Text neu; fertig: Clip neu), dazu der
-- Rueckweg von erzeugt: das Video ist veraltet und der Auftrag geht zurueck auf werkbank
DO $$
DECLARE a uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o3');
        b uuid; s record; k text; n jsonb;
BEGIN
  IF NOT marketing.video_szene_neu_mit_wunsch(pg_temp.v112_s(a, 1), 'Mehr Bilder')
     OR NOT marketing.video_szene_neu_mit_wunsch(pg_temp.v112_s(a, 2), '  Andere Worte ') THEN
    RAISE EXCEPTION '112.10: abgelehnt'; END IF;
  IF (SELECT string_agg(nr || ':' || stand || ':' || coalesce(rueckgabe_von, '-') || ':' || wunsch || ':'
                        || (wuensche[cardinality(wuensche)]->>'text'), ',' ORDER BY nr)
        FROM marketing.video_szenen WHERE auftrag = a)
     IS DISTINCT FROM '1:geplant:-:Mehr Bilder:Mehr Bilder,2:geplant:text:Andere Worte:Andere Worte' THEN
    RAISE EXCEPTION '112.10: geplant/text_wartet falsch'; END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_vorschlaege WHERE auftrag = a AND stand IN ('wartend', 'offen')) THEN
    RAISE EXCEPTION '112.10: Vorschlag lebt noch'; END IF;
  IF marketing.video_szene_neu_mit_wunsch(pg_temp.v112_s(a, 1), '   ')
     OR marketing.video_szene_neu_mit_wunsch(pg_temp.v112_s(a, 1), repeat('x', 2001)) THEN
    RAISE EXCEPTION '112.10: leer oder zu lang angenommen'; END IF;
  -- o4: bis an Sales, dann eine fertige Szene mit Wunsch neu
  b := pg_temp.v112_werk('p112d', 2);
  INSERT INTO t112 VALUES ('o4', b);
  PERFORM marketing.video_entscheiden(pg_temp.v112_k(b), 'passt', 'selbst');
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = b ORDER BY nr LOOP
    k := marketing.video_szene_text_setzen(s.id, '{"sprechtext":"Probetext","bildart":"slide"}');
    PERFORM marketing.video_entscheiden(k, 'passt', 'selbst');
    n := marketing.video_szene_nehmen(b, interval '20 min');
    k := marketing.video_szene_clip_setzen(s.id, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
    PERFORM marketing.video_entscheiden(k, 'passt', 'selbst');
  END LOOP;
  IF NOT marketing.video_fertig_setzen(b, '{"datei":"wb-0123abcd-video-f1.mp4"}') THEN
    RAISE EXCEPTION '112.10: o4 kein Video'; END IF;
  IF NOT marketing.video_an_sales(b, 1) THEN RAISE EXCEPTION '112.10: o4 nicht an Sales'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = b) IS DISTINCT FROM 'erzeugt' THEN
    RAISE EXCEPTION '112.10: o4 nicht erzeugt'; END IF;
  IF NOT marketing.video_szene_neu_mit_wunsch(pg_temp.v112_s(b, 1), 'Ruhiger') THEN
    RAISE EXCEPTION '112.10: fertige Szene abgelehnt'; END IF;
  IF (SELECT stand || ':' || rueckgabe_von || ':' || wunsch FROM marketing.video_szenen WHERE id = pg_temp.v112_s(b, 1))
     IS DISTINCT FROM 'geplant:clip:Ruhiger' THEN
    RAISE EXCEPTION '112.10: fertige Szene falsch'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = b) IS DISTINCT FROM 'werkbank'
     OR NOT (SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = b) THEN
    RAISE EXCEPTION '112.10: Rueckweg von erzeugt fehlt'; END IF;
END $$;

-- 112.11: Verbessern ist atomar: scheitert eine Szene, bleibt alles wie vorher (auch die schon angewandte erste
-- Szene, alle Entwuerfe stehen noch); danach wendet es alle an, leert die Entwuerfe und setzt aufrufe_basis
DO $$
DECLARE b uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o4');
        vor_s jsonb; vor_w jsonb; r jsonb;
BEGIN
  PERFORM marketing.video_szene_wunsch_entwurf(pg_temp.v112_s(b, 1), 'Eins neu');
  -- Leerraum kommt nur am Entwurf-Weg vorbei in die Spalte; neu_mit_wunsch lehnt ihn ab
  UPDATE marketing.video_szenen SET wunsch_entwurf = '   ' WHERE id = pg_temp.v112_s(b, 2);
  UPDATE marketing.video_werke SET aufrufe = 9 WHERE auftrag = b;
  vor_s := (SELECT jsonb_agg(to_jsonb(s) ORDER BY s.nr) FROM marketing.video_szenen s WHERE s.auftrag = b);
  vor_w := (SELECT to_jsonb(w) FROM marketing.video_werke w WHERE w.auftrag = b);
  BEGIN
    PERFORM marketing.video_verbessern(b);
    RAISE EXCEPTION '112.11: kaputte Szene nicht abgebrochen';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE '112: Szene 2 %' THEN RAISE EXCEPTION '112.11: falsche Meldung: %', SQLERRM; END IF;
  END;
  IF (SELECT jsonb_agg(to_jsonb(s) ORDER BY s.nr) FROM marketing.video_szenen s WHERE s.auftrag = b)
       IS DISTINCT FROM vor_s
     OR (SELECT to_jsonb(w) FROM marketing.video_werke w WHERE w.auftrag = b) IS DISTINCT FROM vor_w THEN
    RAISE EXCEPTION '112.11: nicht atomar'; END IF;
  PERFORM marketing.video_szene_wunsch_entwurf(pg_temp.v112_s(b, 2), 'Zwei frischer');
  r := marketing.video_verbessern(b);
  IF r IS DISTINCT FROM '{"ok": true, "szenen": 2}'::jsonb THEN RAISE EXCEPTION '112.11: Antwort %', r; END IF;
  IF (SELECT string_agg(nr || ':' || stand || ':' || rueckgabe_von || ':' || wunsch, ',' ORDER BY nr)
        FROM marketing.video_szenen WHERE auftrag = b)
     IS DISTINCT FROM '1:geplant:clip:Eins neu,2:geplant:clip:Zwei frischer' THEN
    RAISE EXCEPTION '112.11: nicht angewandt'; END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = b AND wunsch_entwurf IS NOT NULL)
     OR (SELECT aufrufe_basis FROM marketing.video_werke WHERE auftrag = b) IS DISTINCT FROM 9 THEN
    RAISE EXCEPTION '112.11: Entwuerfe oder Basis falsch'; END IF;
END $$;

-- 112.12: Gesendet sperrt alles: Entwurf, neu_mit_wunsch, Verbessern, Ganz neu, an Sales und den Rueckweg von Sales;
-- nichts aendert sich. Ungesendet geht der Rueckweg wieder.
DO $$
DECLARE a uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o3');
        vor_s jsonb; vor_w jsonb;
BEGIN
  PERFORM marketing.video_szene_wunsch_entwurf(pg_temp.v112_s(a, 2), 'Steht schon');
  PERFORM auftrag.ergebnis_mischen(a, '{"gesendet": true}');
  vor_s := (SELECT jsonb_agg(to_jsonb(s) ORDER BY s.nr) FROM marketing.video_szenen s WHERE s.auftrag = a);
  vor_w := (SELECT to_jsonb(w) FROM marketing.video_werke w WHERE w.auftrag = a);
  IF marketing.video_szene_wunsch_entwurf(pg_temp.v112_s(a, 1), 'x') THEN
    RAISE EXCEPTION '112.12: Entwurf nach dem Senden'; END IF;
  IF marketing.video_szene_neu_mit_wunsch(pg_temp.v112_s(a, 1), 'x') THEN
    RAISE EXCEPTION '112.12: neu_mit_wunsch nach dem Senden'; END IF;
  IF marketing.video_verbessern(a) IS DISTINCT FROM '{"ok": false}'::jsonb THEN
    RAISE EXCEPTION '112.12: Verbessern nach dem Senden'; END IF;
  IF marketing.video_ganz_neu(a, 'x') THEN RAISE EXCEPTION '112.12: Ganz neu nach dem Senden'; END IF;
  IF marketing.video_an_sales(a, 1) THEN RAISE EXCEPTION '112.12: an Sales nach dem Senden'; END IF;
  IF (SELECT jsonb_agg(to_jsonb(s) ORDER BY s.nr) FROM marketing.video_szenen s WHERE s.auftrag = a)
       IS DISTINCT FROM vor_s
     OR (SELECT to_jsonb(w) FROM marketing.video_werke w WHERE w.auftrag = a) IS DISTINCT FROM vor_w
     OR (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'werkbank' THEN
    RAISE EXCEPTION '112.12: gesperrter Aufruf hat etwas geaendert'; END IF;
  UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = a;
  IF auftrag.sales_stand_setzen(a, 'erzeugt', 'werkbank') THEN
    RAISE EXCEPTION '112.12: Sales darf nach dem Senden zurueck'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'erzeugt' THEN
    RAISE EXCEPTION '112.12: abgelehnter Rueckweg hat den Stand geaendert'; END IF;
  PERFORM auftrag.ergebnis_mischen(a, '{"gesendet": false}');
  IF NOT auftrag.sales_stand_setzen(a, 'erzeugt', 'werkbank') THEN
    RAISE EXCEPTION '112.12: ungesendet kein Rueckweg'; END IF;
END $$;

-- 112.13: Ganz neu schliesst die lebenden Vorschlaege (kein lebender ohne Szene bleibt), sichert Szenen und Clips,
-- loescht sie und setzt die Gliederung mit dem Wunsch auf geplant. Danach legen video_gliederung_setzen und
-- video_entscheiden(passt, selbst) frische Szenen mit variante = variante_ab an.
DO $$
DECLARE c uuid; s1 uuid; s2 uuid; k text; kc text; n jsonb; gf int; mv int; r jsonb;
BEGIN
  c := pg_temp.v112_werk('p112e', 2);
  INSERT INTO t112 VALUES ('o5', c);
  PERFORM marketing.video_entscheiden(pg_temp.v112_k(c), 'passt', 'selbst');
  s1 := pg_temp.v112_s(c, 1);
  s2 := pg_temp.v112_s(c, 2);
  k := marketing.video_szene_text_setzen(s2, '{"sprechtext":"Probetext","bildart":"slide"}');
  PERFORM marketing.video_entscheiden(k, 'passt', 'selbst');
  n := marketing.video_szene_nehmen(c, interval '20 min');
  kc := marketing.video_szene_clip_setzen(s2, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
  PERFORM marketing.video_vorschlag_gepostet(kc, 'Clip');
  k := marketing.video_szene_text_setzen(s1, '{"sprechtext":"Probetext","bildart":"slide"}');
  PERFORM marketing.video_szene_wunsch_entwurf(s1, 'Entwurf eins');
  INSERT INTO marketing.video_hf_clips (id, auftrag, art, von_szene, nach_szene, von_variante, nach_variante, versuch,
                                        prompt, modell, dauer_s, preis, stand, angelegt, geaendert)
  VALUES (gen_random_uuid(), c, 'uebergang', s1, s2, 0, 0, 1, 'Probe', 'kling3_0', 3, 1, 'verworfen', now(), now());
  UPDATE marketing.video_szenen SET variante = 5 WHERE id = s2;
  UPDATE marketing.video_werke SET aufrufe = 4 WHERE auftrag = c;
  SELECT gliederung_fassung INTO gf FROM marketing.video_werke WHERE auftrag = c;
  IF marketing.video_ganz_neu(c, '   ') OR marketing.video_ganz_neu(c, repeat('x', 2001)) THEN
    RAISE EXCEPTION '112.13: leer oder zu lang angenommen'; END IF;
  IF NOT marketing.video_ganz_neu(c, '  Kuerzer und frischer  ') THEN RAISE EXCEPTION '112.13: abgelehnt'; END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_vorschlaege
              WHERE auftrag = c AND stand IN ('wartend', 'offen') AND szene IS NULL AND tor <> 'gliederung') THEN
    RAISE EXCEPTION '112.13: lebender Vorschlag ohne Szene'; END IF;
  IF (SELECT stand FROM marketing.video_vorschlaege WHERE kennung = k) IS DISTINCT FROM 'erledigt'
     OR (SELECT stand FROM marketing.video_vorschlaege WHERE kennung = kc) IS DISTINCT FROM 'zurueckziehen' THEN
    RAISE EXCEPTION '112.13: Vorschlaege nicht geschlossen'; END IF;
  r := marketing.video_entscheiden(kc, 'passt', 'selbst');
  IF r IS DISTINCT FROM '{"ok": false}'::jsonb THEN RAISE EXCEPTION '112.13: alte Kennung wirkt %', r; END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_vorschlaege WHERE auftrag = c AND szene IS NOT NULL)
     OR EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = c)
     OR EXISTS (SELECT 1 FROM marketing.video_hf_clips WHERE auftrag = c) THEN
    RAISE EXCEPTION '112.13: nicht geloescht'; END IF;
  IF (SELECT jsonb_array_length(alte_szenen) = 1
             AND (alte_szenen->0->>'gliederung_fassung')::int = gf AND alte_szenen->0 ? 'am'
             AND jsonb_array_length(alte_szenen->0->'szenen') = 2
             AND jsonb_array_length(alte_szenen->0->'hf_clips') = 1
             AND alte_szenen->0->'szenen'->0->>'wunsch_entwurf' = 'Entwurf eins'
        FROM marketing.video_werke WHERE auftrag = c) IS NOT TRUE THEN
    RAISE EXCEPTION '112.13: nicht gesichert'; END IF;
  IF (SELECT gliederung_stand || ':' || (gliederung_fassung - gf) || ':' || gliederung_wunsch || ':'
             || (gliederung_aufgegeben IS NULL) || ':' || variante_ab || ':' || video_veraltet || ':' || aufrufe_basis
        FROM marketing.video_werke WHERE auftrag = c)
     IS DISTINCT FROM 'geplant:1:Kuerzer und frischer:true:6:false:4' THEN
    RAISE EXCEPTION '112.13: Werk falsch'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = c) IS DISTINCT FROM 'werkbank' THEN
    RAISE EXCEPTION '112.13: nicht werkbank'; END IF;
  k := marketing.video_gliederung_setzen(c, '{"titel":"Neu","stufen":[{"name":"A","szenen":["n1","n2","n3"]}]}', '[]');
  IF k IS NULL THEN RAISE EXCEPTION '112.13: neue Gliederung abgelehnt'; END IF;
  r := marketing.video_entscheiden(k, 'passt', 'selbst');
  IF r IS DISTINCT FROM '{"ok": true, "stand": "text_ok"}'::jsonb THEN
    RAISE EXCEPTION '112.13: neue Gliederung nicht angenommen %', r; END IF;
  IF (SELECT string_agg(nr || ':' || stand || ':' || variante, ',' ORDER BY nr)
        FROM marketing.video_szenen WHERE auftrag = c)
     IS DISTINCT FROM '1:geplant:6,2:geplant:6,3:geplant:6' THEN
    RAISE EXCEPTION '112.13: keine frischen Szenen ab variante_ab'; END IF;
END $$;

-- 112.14: Die Wunsch-Historie der Gliederung enthaelt den Wunsch von Ganz neu genau einmal (Tor gliederung)
DO $$
DECLARE c uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o5');
BEGIN
  IF (SELECT count(*) FROM marketing.video_werke, unnest(gliederung_wuensche) x
       WHERE auftrag = c AND x->>'text' = 'Kuerzer und frischer' AND x->>'tor' = 'gliederung')
     IS DISTINCT FROM 1::bigint THEN
    RAISE EXCEPTION '112.14: Wunsch nicht genau einmal in der Historie'; END IF;
END $$;

-- ===== Abschluss =====

-- Hilfe: Probe-Auftrag durch alle Szenen, Video melden, an Sales, Sales legt Entwuerfe an (wartet_freigabe)
CREATE FUNCTION pg_temp.v112_wartet(p_laden text) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE a uuid; s record; k text; n jsonb;
BEGIN
  a := pg_temp.v112_werk(p_laden, 2);
  PERFORM marketing.video_entscheiden(pg_temp.v112_k(a), 'passt', 'selbst');
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = a ORDER BY nr LOOP
    k := marketing.video_szene_text_setzen(s.id, '{"sprechtext":"Probetext","bildart":"slide"}');
    PERFORM marketing.video_entscheiden(k, 'passt', 'selbst');
    n := marketing.video_szene_nehmen(a, interval '20 min');
    k := marketing.video_szene_clip_setzen(s.id, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
    PERFORM marketing.video_entscheiden(k, 'passt', 'selbst');
  END LOOP;
  IF NOT marketing.video_fertig_setzen(a, '{"datei":"wb-0123abcd-video-f1.mp4"}')
     OR NOT marketing.video_an_sales(a, 1)
     OR NOT auftrag.sales_stand_setzen(a, 'erzeugt', 'wartet_freigabe') THEN
    RAISE EXCEPTION 'verify_112: Probe-Auftrag nicht bis wartet_freigabe'; END IF;
  RETURN a;
END $$;

-- 112.15: sales_video_senden (Recht nur fuer sales_app): in wartet_freigabe true und gesendet = true, danach sperrt
-- Marketing Verbessern und eine neu geschriebene Szene; steht das Video wieder in der Werkbank, false und nichts
-- aendert sich; kein Video-Auftrag von Sales: NULL
DO $$ DECLARE a uuid; b uuid; BEGIN
  IF to_regprocedure('auftrag.sales_video_senden(uuid)') IS NULL THEN
    RAISE EXCEPTION '112.15: Funktion fehlt'; END IF;
  IF has_function_privilege('public', 'auftrag.sales_video_senden(uuid)', 'EXECUTE')
     OR NOT has_function_privilege('sales_app', 'auftrag.sales_video_senden(uuid)', 'EXECUTE') THEN
    RAISE EXCEPTION '112.15: Rechte falsch'; END IF;
  a := pg_temp.v112_wartet('p112f');
  INSERT INTO t112 VALUES ('o6', a);
  PERFORM marketing.video_szene_wunsch_entwurf(pg_temp.v112_s(a, 1), 'Eins kuerzer');
  IF auftrag.sales_video_senden(a) IS NOT TRUE THEN RAISE EXCEPTION '112.15: wartet_freigabe abgelehnt'; END IF;
  IF (SELECT ergebnis->'gesendet' FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'true'::jsonb THEN
    RAISE EXCEPTION '112.15: nicht markiert'; END IF;
  IF marketing.video_verbessern(a) IS DISTINCT FROM '{"ok": false}'::jsonb
     OR marketing.video_szene_neu_mit_wunsch(pg_temp.v112_s(a, 2), 'x') THEN
    RAISE EXCEPTION '112.15: Marketing nach dem Markieren nicht gesperrt'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'wartet_freigabe' THEN
    RAISE EXCEPTION '112.15: Stand veraendert'; END IF;
  b := pg_temp.v112_wartet('p112f');
  INSERT INTO t112 VALUES ('o7', b);
  IF NOT marketing.video_szene_neu_mit_wunsch(pg_temp.v112_s(b, 1), 'Ruhiger') THEN
    RAISE EXCEPTION '112.15: o7 Szene abgelehnt'; END IF;
  IF auftrag.sales_video_senden(b) IS NOT FALSE THEN RAISE EXCEPTION '112.15: Senden aus werkbank'; END IF;
  IF (SELECT stand || ':' || (ergebnis ? 'gesendet') FROM auftrag.auftraege WHERE id = b)
     IS DISTINCT FROM 'werkbank:false' THEN
    RAISE EXCEPTION '112.15: abgelehntes Senden hat etwas geaendert'; END IF;
  IF auftrag.sales_video_senden((SELECT t112.v FROM t112 WHERE t112.k = 'r1')) IS NOT NULL
     OR auftrag.sales_video_senden(gen_random_uuid()) IS NOT NULL THEN
    RAISE EXCEPTION '112.15: Reel oder unbekannt nicht NULL'; END IF;
END $$;

-- 112.16: werkbank -> fertig nur mit ergebnis.gesendet (ein Entwurf ging hinaus, waehrend das Video in der Werkbank
-- lag); Reel nie
DO $$ DECLARE b uuid := (SELECT t112.v FROM t112 WHERE t112.k = 'o7'); BEGIN
  IF auftrag.sales_stand_setzen(b, 'werkbank', 'fertig') OR auftrag.stand_setzen(b, 'werkbank', 'fertig') THEN
    RAISE EXCEPTION '112.16: fertig ohne gesendet'; END IF;
  PERFORM auftrag.ergebnis_mischen(b, '{"gesendet": true}');
  IF NOT auftrag.sales_stand_setzen(b, 'werkbank', 'fertig') THEN RAISE EXCEPTION '112.16: fertig abgelehnt'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = b) IS DISTINCT FROM 'fertig' THEN
    RAISE EXCEPTION '112.16: nicht fertig'; END IF;
  UPDATE auftrag.auftraege SET stand = 'werkbank', ergebnis = ergebnis || '{"gesendet": true}'
   WHERE id = (SELECT t112.v FROM t112 WHERE t112.k = 'r1');
  IF auftrag.sales_stand_setzen((SELECT t112.v FROM t112 WHERE t112.k = 'r1'), 'werkbank', 'fertig') THEN
    RAISE EXCEPTION '112.16: Reel fertig'; END IF;
END $$;

-- 112.17: offene Video-Auftraege laufen nicht ab und werden nach Fristende noch vergeben (mit neuer Frist); die
-- Aenderungen sperren den Auftrag vor der Pruefung auf gesendet. Nur am Text der Funktionen geprueft: ablaufen und
-- video_naechster fassen fremde Zeilen an.
DO $$ BEGIN
  IF pg_get_functiondef('auftrag.ablaufen()'::regprocedure)
       NOT LIKE '%(stand = ''in_arbeit'' OR (stand = ''offen'' AND art <> ''video'')) AND frist_bis < now()%' THEN
    RAISE EXCEPTION '112.17: ablaufen laesst offene Videos nicht stehen'; END IF;
  IF pg_get_functiondef('auftrag._vergeben(text,boolean,interval)'::regprocedure)
       NOT LIKE '%(frist_bis > now() OR (p_video AND stand = ''offen''))%'
     OR pg_get_functiondef('auftrag._vergeben(text,boolean,interval)'::regprocedure)
       NOT LIKE '%greatest(frist_bis, now() + interval ''120 minutes'')%' THEN
    RAISE EXCEPTION '112.17: _vergeben gibt spaete Videos nicht heraus'; END IF;
  IF pg_get_functiondef('marketing.video_szene_neu_mit_wunsch(uuid,text)'::regprocedure)
       NOT LIKE '%WHERE id = v_s.auftrag AND art = ''video'' FOR UPDATE;%'
     OR pg_get_functiondef('marketing.video_ganz_neu(uuid,text)'::regprocedure)
       NOT LIKE '%WHERE id = p_auftrag AND art = ''video'' FOR UPDATE;%' THEN
    RAISE EXCEPTION '112.17: Aenderung sperrt den Auftrag nicht'; END IF;
END $$;

-- Schluss
DROP FUNCTION pg_temp.v112_wartet(text);
DROP FUNCTION pg_temp.v112_werk(text, int);
DROP FUNCTION pg_temp.v112_k(uuid);
DROP FUNCTION pg_temp.v112_s(uuid, int);
DO $$ BEGIN
  RAISE NOTICE 'verify_112 ok';
END $$;
