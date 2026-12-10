-- verify_112: Werkbank im Selbstlauf (112). LAEUFT NUR in der zurueckgerollten migration_probe (112 + verify_112):
-- die Bloecke legen Probe-Auftraege an - nie gegen die echte Datenbank ausfuehren. Fremde Zeilen werden nicht
-- angefasst: die Probe-Auftraege werden direkt auf in_arbeit gesetzt (nicht ueber video_naechster). Laeden p112a..p112d
-- (Tagesgrenze 2 Videos je Laden; die Grenze von 20 je Absender zaehlt die echten Auftraege von heute mit).
-- o1 = Hauptweg (Gliederung bis an Sales und zurueck), o2 = Grenzen von video_selbst_entscheiden, r1 = Reel.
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
                           'video_hf_abschalten(uuid)'] LOOP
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

-- Schluss (Teil B haengt seine Bloecke davor an)
DROP FUNCTION pg_temp.v112_werk(text, int);
DROP FUNCTION pg_temp.v112_k(uuid);
DO $$ BEGIN
  RAISE NOTICE 'verify_112 ok';
END $$;
