-- verify_106: eigener Sprechtext (video_szene_text_selbst). LAEUFT NUR in der zurueckgerollten migration_probe
-- (106 + verify_106): der erste Block legt einen Probe-Auftrag an - nie gegen die echte Datenbank ausfuehren.
-- Fremde Zeilen werden nicht angefasst: der Probe-Auftrag wird direkt auf in_arbeit gesetzt (nicht ueber
-- video_naechster), vergeben wird nur ueber video_szene_nehmen des eigenen Auftrags. Ein Auftrag (o1) mit vier
-- Szenen; die Bloecke bauen aufeinander auf.
-- Kein eigenes BEGIN/COMMIT: die Probe laeuft in der umschliessenden Transaktion. Ohne sie verschwindet t106
-- (ON COMMIT DROP) nach der ersten Anweisung, und der erste Block bricht ab, bevor etwas bleibt.

CREATE TEMP TABLE t106 (k text PRIMARY KEY, v uuid) ON COMMIT DROP;

-- Eine Szene von geplant bzw. text_ok bis fertig bringen (Text, Freigabe, Erzeugen, Clip, Freigabe).
CREATE FUNCTION pg_temp.szene_fertig(p_szene uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE k text; r jsonb; s jsonb; v_a uuid;
BEGIN
  SELECT auftrag INTO v_a FROM marketing.video_szenen WHERE id = p_szene;
  IF (SELECT stand FROM marketing.video_szenen WHERE id = p_szene) = 'geplant' THEN
    k := marketing.video_szene_text_setzen(p_szene,
           jsonb_build_object('sprechtext', 'Probetext', 'bildart', 'slide', 'uebergang', 'schnitt'));
    IF k IS NULL THEN RAISE EXCEPTION '106.H: Text nicht angenommen'; END IF;
    r := marketing.video_entscheiden(k, 'passt', 'seite');
    IF r->>'ok' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION '106.H: Text nicht freigegeben %', r; END IF;
  END IF;
  s := marketing.video_szene_nehmen(v_a, interval '20 min');
  IF s IS NULL OR (s->>'id')::uuid IS DISTINCT FROM p_szene THEN
    RAISE EXCEPTION '106.H: falsche Szene genommen %', s; END IF;
  k := marketing.video_szene_clip_setzen(p_szene, (s->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
  IF k IS NULL THEN RAISE EXCEPTION '106.H: Clip nicht angenommen'; END IF;
  r := marketing.video_entscheiden(k, 'passt', 'seite');
  IF r->>'stand' IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION '106.H: Clip nicht freigegeben %', r; END IF;
END $$;

-- 0: ein Video-Auftrag mit Gliederung und vier Szenen (alle geplant)
DO $$
DECLARE a uuid; r jsonb; kg text;
BEGIN
  a := auftrag.anlegen('sales', 'marketing', 'p106a', 'probe', 'video', '{"thema":"Sauerteig"}');
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;
  INSERT INTO t106 VALUES ('o1', a);
  PERFORM marketing.video_werk_beginnen(a);
  kg := marketing.video_gliederung_setzen(a,
    '{"titel":"Probe","stufen":[{"name":"Anfang","szenen":[{"kurz":"s1"},{"kurz":"s2"}]},'
    '{"name":"Ende","szenen":[{"kurz":"s3"},{"kurz":"s4"}]}]}', '[]');
  r := marketing.video_entscheiden(kg, 'passt', 'seite');
  IF r->>'ok' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION '106.0: Gliederung %', r; END IF;
  INSERT INTO t106 SELECT 's' || nr, id FROM marketing.video_szenen WHERE auftrag = a;
  IF (SELECT count(*) FROM t106 WHERE t106.k LIKE 's%') IS DISTINCT FROM 4 THEN RAISE EXCEPTION '106.0: Szenen'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'werkbank' THEN
    RAISE EXCEPTION '106.0: Auftrag nicht werkbank'; END IF;
END $$;

-- 1: aus text_wartet (Vorschlag wartend bzw. offen); dazu die Formgrenzen (4) an einer Szene in text_wartet
DO $$
DECLARE a uuid := (SELECT t106.v FROM t106 WHERE t106.k = 'o1');
        s1 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's1');
        s2 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's2');
        k1 text; k2 text; w2 jsonb[];
BEGIN
  -- 4: geplant wird abgelehnt
  IF marketing.video_szene_text_selbst(s1, 'Neu', 0) THEN RAISE EXCEPTION '106.4: geplant angenommen'; END IF;
  IF (SELECT stand || ':' || fassung || ':' || coalesce(text_selbst_fassung::text, '-')
        FROM marketing.video_szenen WHERE id = s1) IS DISTINCT FROM 'geplant:0:-' THEN
    RAISE EXCEPTION '106.4: abgelehntes geplant hat etwas veraendert'; END IF;

  k1 := marketing.video_szene_text_setzen(s1, '{"sprechtext":"Probetext","bildart":"slide"}');
  k2 := marketing.video_szene_text_setzen(s2, '{"sprechtext":"Probetext","bildart":"slide"}');
  IF k1 IS NULL OR k2 IS NULL THEN RAISE EXCEPTION '106.1: Vorbereitung Text'; END IF;
  IF NOT marketing.video_vorschlag_gepostet(k2, 'Szene 2') THEN RAISE EXCEPTION '106.1: Vorbereitung gepostet'; END IF;

  -- 4: falsche Fassung, leerer Text, zu langer Text: false, nichts aendert sich
  IF marketing.video_szene_text_selbst(s1, 'Neu', 0) OR marketing.video_szene_text_selbst(s1, 'Neu', 2)
     OR marketing.video_szene_text_selbst(s1, 'Neu', NULL) THEN
    RAISE EXCEPTION '106.4: falsche Fassung angenommen'; END IF;
  IF marketing.video_szene_text_selbst(s1, '', 1) OR marketing.video_szene_text_selbst(s1, '   ', 1)
     OR marketing.video_szene_text_selbst(s1, NULL, 1) THEN
    RAISE EXCEPTION '106.4: leerer Text angenommen'; END IF;
  IF marketing.video_szene_text_selbst(s1, repeat('x', 4001), 1) THEN
    RAISE EXCEPTION '106.4: 4001 Zeichen angenommen'; END IF;
  IF marketing.video_szene_text_selbst(gen_random_uuid(), 'Neu', 1) THEN
    RAISE EXCEPTION '106.4: unbekannte Szene'; END IF;
  IF (SELECT stand || ':' || fassung || ':' || sprechtext || ':' || coalesce(text_selbst_fassung::text, '-')
        FROM marketing.video_szenen WHERE id = s1) IS DISTINCT FROM 'text_wartet:1:Probetext:-'
     OR (SELECT stand FROM marketing.video_vorschlaege WHERE kennung = k1) IS DISTINCT FROM 'wartend' THEN
    RAISE EXCEPTION '106.4: abgelehnter Text hat etwas veraendert'; END IF;

  -- 1: offener Wunsch an s1 (s2 ohne Wunsch); er darf beim eigenen Text nicht verloren gehen
  IF NOT marketing.video_wunsch_setzen(k1, 'Bitte kuerzer') THEN RAISE EXCEPTION '106.1: Vorbereitung Wunsch'; END IF;
  w2 := (SELECT wuensche FROM marketing.video_szenen WHERE id = s2);
  IF (SELECT wunsch FROM marketing.video_szenen WHERE id = s2) IS NOT NULL THEN
    RAISE EXCEPTION '106.1: Vorbereitung s2 hat einen Wunsch'; END IF;

  -- 1: wartend -> erledigt
  IF NOT marketing.video_szene_text_selbst(s1, '  Eigener Satz.  ', 1) THEN RAISE EXCEPTION '106.1: abgelehnt'; END IF;
  IF (SELECT coalesce(wunsch, '-') || ':' || cardinality(wuensche) || ':' || (wuensche[cardinality(wuensche)]->>'text')
             || ':' || (wuensche[cardinality(wuensche)]->>'tor')
        FROM marketing.video_szenen WHERE id = s1) IS DISTINCT FROM '-:1:Bitte kuerzer:text' THEN
    RAISE EXCEPTION '106.1: offener Wunsch nicht in der Historie'; END IF;
  IF (SELECT stand || ':' || fassung || ':' || text_selbst_fassung || ':' || sprechtext || ':' || variante
             || ':' || bildart
        FROM marketing.video_szenen WHERE id = s1) IS DISTINCT FROM 'text_ok:2:2:Eigener Satz.:1:slide' THEN
    RAISE EXCEPTION '106.1: Szene nach eigenem Text'; END IF;
  IF (SELECT stand FROM marketing.video_vorschlaege WHERE kennung = k1) IS DISTINCT FROM 'erledigt'
     OR (SELECT entschieden_am FROM marketing.video_vorschlaege WHERE kennung = k1) IS NULL THEN
    RAISE EXCEPTION '106.1: wartender Vorschlag nicht erledigt'; END IF;
  -- 1: offen -> zurueckziehen
  IF NOT marketing.video_szene_text_selbst(s2, 'Zweiter Satz.', 1) THEN
    RAISE EXCEPTION '106.1: offen abgelehnt'; END IF;
  IF (SELECT stand FROM marketing.video_vorschlaege WHERE kennung = k2) IS DISTINCT FROM 'zurueckziehen' THEN
    RAISE EXCEPTION '106.1: offener Vorschlag nicht zurueckziehen'; END IF;
  IF (SELECT wuensche FROM marketing.video_szenen WHERE id = s2) IS DISTINCT FROM w2
     OR (SELECT wunsch FROM marketing.video_szenen WHERE id = s2) IS NOT NULL THEN
    RAISE EXCEPTION '106.1: Historie ohne offenen Wunsch veraendert'; END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_vorschlaege WHERE szene IN (s1, s2) AND stand IN ('wartend', 'offen')) THEN
    RAISE EXCEPTION '106.1: lebender Vorschlag uebrig'; END IF;
  -- 4000 Zeichen sind erlaubt
  IF NOT marketing.video_szene_text_selbst(s2, repeat('y', 4000), 2) THEN
    RAISE EXCEPTION '106.1: 4000 Zeichen abgelehnt'; END IF;
  IF (SELECT fassung || ':' || text_selbst_fassung || ':' || length(sprechtext)
        FROM marketing.video_szenen WHERE id = s2)
     IS DISTINCT FROM '3:3:4000' THEN RAISE EXCEPTION '106.1: 4000 Zeichen'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'werkbank'
     OR (SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = a) THEN
    RAISE EXCEPTION '106.1: Auftrag oder Werk veraendert'; END IF;
  IF (SELECT ergebnis->'werkbank'->'je_stand'->>'text_ok' FROM auftrag.auftraege WHERE id = a)
     IS DISTINCT FROM '2' THEN
    RAISE EXCEPTION '106.1: Zaehlung'; END IF;
END $$;

-- 2: aus clip_wartet: neue Variante, Clip weg, Clip-Vorschlag erledigt; wird_erzeugt wird abgelehnt (4)
DO $$
DECLARE a uuid := (SELECT t106.v FROM t106 WHERE t106.k = 'o1');
        s1 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's1');
        r jsonb; c1 text;
BEGIN
  r := marketing.video_szene_nehmen(a, interval '20 min');
  IF (r->>'id')::uuid IS DISTINCT FROM s1 OR (r->>'variante')::int IS DISTINCT FROM 1 THEN
    RAISE EXCEPTION '106.2: nehmen %', r; END IF;
  c1 := marketing.video_szene_clip_setzen(s1, 1, 'p1.mp4', 4, 'standard', 'chatterbox');
  IF c1 IS NULL OR (SELECT stand FROM marketing.video_szenen WHERE id = s1) IS DISTINCT FROM 'clip_wartet' THEN
    RAISE EXCEPTION '106.2: Vorbereitung Clip'; END IF;
  -- offener Wunsch am Clip-Tor; dazu Felder, die der eigene Text leeren bzw. stehen lassen muss (nur in der Probe
  -- von Hand gesetzt)
  IF NOT marketing.video_wunsch_setzen(c1, 'Clip ruhiger') THEN RAISE EXCEPTION '106.2: Vorbereitung Wunsch'; END IF;
  UPDATE marketing.video_szenen
     SET fehler = 'Probefehler', rueckgabe_von = 'text', vergeben_bis = now() + interval '5 min',
         aufgegeben = 'Probegrund', bild = '{"probe": 1}', quellen = '["Probequelle"]',
         belege = '[{"aussage": "Probe", "quelle": "auftrag"}]'
   WHERE id = s1;
  IF NOT marketing.video_szene_text_selbst(s1, 'Dritter Satz.', 2) THEN RAISE EXCEPTION '106.2: abgelehnt'; END IF;
  IF (SELECT (wuensche[cardinality(wuensche)]->>'text') || ':' || (wuensche[cardinality(wuensche)]->>'tor')
        FROM marketing.video_szenen WHERE id = s1) IS DISTINCT FROM 'Clip ruhiger:clip' THEN
    RAISE EXCEPTION '106.2: Wunsch am Clip-Tor nicht mit tor clip in der Historie'; END IF;
  IF (SELECT fehler IS NULL AND rueckgabe_von IS NULL AND vergeben_bis IS NULL AND aufgegeben IS NULL
             AND wunsch IS NULL FROM marketing.video_szenen WHERE id = s1) IS DISTINCT FROM true THEN
    RAISE EXCEPTION '106.2: fehler, rueckgabe_von, vergeben_bis oder aufgegeben nicht geleert'; END IF;
  IF (SELECT bild = '{"probe": 1}'::jsonb AND quellen = '["Probequelle"]'::jsonb
             AND belege = '[{"aussage": "Probe", "quelle": "auftrag"}]'::jsonb
        FROM marketing.video_szenen WHERE id = s1) IS DISTINCT FROM true THEN
    RAISE EXCEPTION '106.2: Bild, Quellen oder Belege veraendert'; END IF;
  IF (SELECT stand || ':' || variante || ':' || coalesce(clip_datei, '-') || ':' || coalesce(dauer_s::text, '-') || ':'
             || fassung || ':' || text_selbst_fassung FROM marketing.video_szenen WHERE id = s1)
     IS DISTINCT FROM 'text_ok:2:-:-:3:3' THEN RAISE EXCEPTION '106.2: Szene nach eigenem Text'; END IF;
  IF (SELECT stand FROM marketing.video_vorschlaege WHERE kennung = c1) IS DISTINCT FROM 'erledigt' THEN
    RAISE EXCEPTION '106.2: Clip-Vorschlag nicht erledigt'; END IF;
  -- 4: wird_erzeugt
  r := marketing.video_szene_nehmen(a, interval '20 min');
  IF (r->>'id')::uuid IS DISTINCT FROM s1 OR (r->>'variante')::int IS DISTINCT FROM 2 THEN
    RAISE EXCEPTION '106.2: zweites nehmen %', r; END IF;
  IF marketing.video_szene_text_selbst(s1, 'Waehrend des Erzeugens', 3) THEN
    RAISE EXCEPTION '106.4: wird_erzeugt angenommen'; END IF;
  IF (SELECT stand || ':' || fassung || ':' || sprechtext FROM marketing.video_szenen WHERE id = s1)
     IS DISTINCT FROM 'wird_erzeugt:3:Dritter Satz.' THEN
    RAISE EXCEPTION '106.4: abgelehntes wird_erzeugt hat etwas veraendert'; END IF;
END $$;

-- 3: aus fertig bei Auftrag erzeugt: Video veraltet, Auftrag wieder werkbank, Uebergang daneben ueberholt
DO $$
DECLARE a uuid := (SELECT t106.v FROM t106 WHERE t106.k = 'o1');
        s1 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's1');
        s2 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's2');
        s3 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's3'); c text; r jsonb; h uuid; f int;
BEGIN
  c := marketing.video_szene_clip_setzen(s1, 2, 'p1b.mp4', 4, 'standard', 'chatterbox');
  r := marketing.video_entscheiden(c, 'passt', 'seite');
  IF r->>'stand' IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION '106.3: Vorbereitung s1 %', r; END IF;
  PERFORM pg_temp.szene_fertig(s2);
  PERFORM pg_temp.szene_fertig(s3);
  PERFORM pg_temp.szene_fertig((SELECT t106.v FROM t106 WHERE t106.k = 's4'));
  IF NOT marketing.video_fertig_setzen(a, '{"datei":"v.mp4"}') THEN
    RAISE EXCEPTION '106.3: Video nicht gemeldet'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'erzeugt' THEN
    RAISE EXCEPTION '106.3: Auftrag nicht erzeugt'; END IF;
  UPDATE marketing.video_werke SET video_fehler = 'Probefehler' WHERE auftrag = a;
  -- ein Uebergang IN s3 (nur in der Probe von Hand angelegt), passend zu den aktuellen Varianten
  UPDATE marketing.video_szenen SET uebergang = 'higgsfield' WHERE id = s3;
  -- jede Pflichtspalte ausdruecklich (die echte Datenbank kann Pflichtspalten ohne Vorgabe haben)
  INSERT INTO marketing.video_hf_clips (id, auftrag, art, von_szene, nach_szene, von_variante, nach_variante, versuch,
                                        prompt, modell, dauer_s, preis, stand, angelegt, geaendert)
  VALUES (gen_random_uuid(), a, 'uebergang', s2, s3, (SELECT variante FROM marketing.video_szenen WHERE id = s2),
          (SELECT variante FROM marketing.video_szenen WHERE id = s3), 1, 'Probe', 'kling3_0', 3, 1, 'verworfen',
          now(), now())
  RETURNING id INTO h;
  IF NOT (SELECT marketing._video_hf_aktuell(x) FROM marketing.video_hf_clips x WHERE x.id = h) THEN
    RAISE EXCEPTION '106.3: Vorbereitung Uebergang'; END IF;

  f := (SELECT fassung FROM marketing.video_szenen WHERE id = s3);
  IF NOT marketing.video_szene_text_selbst(s3, 'Selbst nach dem Video.', f) THEN
    RAISE EXCEPTION '106.3: abgelehnt'; END IF;
  IF (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'werkbank' THEN
    RAISE EXCEPTION '106.3: Auftrag nicht werkbank'; END IF;
  IF NOT (SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = a)
     OR (SELECT video_fehler FROM marketing.video_werke WHERE auftrag = a) IS NOT NULL THEN
    RAISE EXCEPTION '106.3: Video nicht veraltet'; END IF;
  IF (SELECT stand || ':' || coalesce(clip_datei, '-') || ':' || fassung || ':' || text_selbst_fassung
        FROM marketing.video_szenen WHERE id = s3) IS DISTINCT FROM 'text_ok:-:' || (f + 1) || ':' || (f + 1) THEN
    RAISE EXCEPTION '106.3: Szene nach eigenem Text'; END IF;
  IF (SELECT marketing._video_hf_aktuell(x) FROM marketing.video_hf_clips x WHERE x.id = h) THEN
    RAISE EXCEPTION '106.3: Uebergang neben der Szene nicht ueberholt'; END IF;
END $$;

-- 4: abgelehnte Staende und Eingaben (dazu Teile in 1 und 2): wird_erzeugt, falsche Fassung, leerer und zu
-- langer Text an einer fertigen Szene, Auftrag fertig, geplant (nach Rueckgabe vom Clip-Tor)
DO $$
DECLARE a uuid := (SELECT t106.v FROM t106 WHERE t106.k = 'o1');
        s2 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's2');
        s3 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's3');
        r jsonb; c text; f2 int; f3 int;
BEGIN
  f3 := (SELECT fassung FROM marketing.video_szenen WHERE id = s3);
  r := marketing.video_szene_nehmen(a, interval '20 min');
  IF (r->>'id')::uuid IS DISTINCT FROM s3 THEN RAISE EXCEPTION '106.4: nehmen s3 %', r; END IF;
  IF marketing.video_szene_text_selbst(s3, 'x', f3) THEN RAISE EXCEPTION '106.4: wird_erzeugt angenommen'; END IF;
  IF (SELECT stand FROM marketing.video_szenen WHERE id = s3) IS DISTINCT FROM 'wird_erzeugt' THEN
    RAISE EXCEPTION '106.4: abgelehntes wird_erzeugt hat etwas veraendert'; END IF;

  f2 := (SELECT fassung FROM marketing.video_szenen WHERE id = s2);
  IF marketing.video_szene_text_selbst(s2, 'x', f2 + 1) OR marketing.video_szene_text_selbst(s2, 'x', f2 - 1)
     OR marketing.video_szene_text_selbst(s2, ' ', f2)
     OR marketing.video_szene_text_selbst(s2, repeat('x', 4001), f2) THEN
    RAISE EXCEPTION '106.4: ungueltige Eingabe an fertiger Szene angenommen'; END IF;
  UPDATE auftrag.auftraege SET stand = 'fertig' WHERE id = a;
  IF marketing.video_szene_text_selbst(s2, 'Zu spaet.', f2) THEN
    RAISE EXCEPTION '106.4: Auftrag fertig angenommen'; END IF;
  IF (SELECT stand || ':' || fassung FROM marketing.video_szenen WHERE id = s2) IS DISTINCT FROM 'fertig:' || f2
     OR (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'fertig' THEN
    RAISE EXCEPTION '106.4: abgelehnter Text hat etwas veraendert'; END IF;
  UPDATE auftrag.auftraege SET stand = 'werkbank' WHERE id = a;

  -- geplant: Clip von s3 mit Wunsch zurueck (rueckgabe_von clip)
  c := marketing.video_szene_clip_setzen(s3, (r->>'variante')::int, 'p3.mp4', 4, 'standard', 'chatterbox');
  IF c IS NULL OR NOT marketing.video_wunsch_setzen(c, 'anders bitte') THEN
    RAISE EXCEPTION '106.4: Vorbereitung Clip s3'; END IF;
  r := marketing.video_entscheiden(c, 'nochmal', 'seite');
  IF r->>'stand' IS DISTINCT FROM 'geplant' THEN RAISE EXCEPTION '106.4: Vorbereitung geplant %', r; END IF;
  IF marketing.video_szene_text_selbst(s3, 'x', f3) THEN RAISE EXCEPTION '106.4: geplant angenommen'; END IF;
  IF (SELECT stand || ':' || fassung || ':' || text_selbst_fassung FROM marketing.video_szenen WHERE id = s3)
     IS DISTINCT FROM 'geplant:' || f3 || ':' || f3 THEN
    RAISE EXCEPTION '106.4: abgelehntes geplant hat etwas veraendert'; END IF;
END $$;

-- 5: schreibt der Agent neu (video_szene_text_setzen), faellt der Vermerk weg
DO $$
DECLARE s3 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's3'); f3 int; ka text;
BEGIN
  f3 := (SELECT fassung FROM marketing.video_szenen WHERE id = s3);
  ka := marketing.video_szene_text_setzen(s3, '{"sprechtext":"Agententext"}');
  IF ka IS NULL THEN RAISE EXCEPTION '106.5: Agententext abgelehnt'; END IF;
  IF (SELECT text_selbst_fassung = fassung FROM marketing.video_szenen WHERE id = s3) IS DISTINCT FROM false
     OR (SELECT fassung || ':' || text_selbst_fassung FROM marketing.video_szenen WHERE id = s3)
        IS DISTINCT FROM (f3 + 1) || ':' || f3 THEN
    RAISE EXCEPTION '106.5: Vermerk nach Agententext'; END IF;
END $$;

-- 6: _video_werk_json traegt text_selbst_fassung in jeder Szene (auch NULL bei nie selbst geaenderten)
DO $$
DECLARE a uuid := (SELECT t106.v FROM t106 WHERE t106.k = 'o1'); w jsonb;
BEGIN
  w := marketing._video_werk_json(a);
  IF (SELECT x->>'text_selbst_fassung' FROM jsonb_array_elements(w->'szenen') x WHERE (x->>'nr')::int = 1)
     IS DISTINCT FROM '3' THEN
    RAISE EXCEPTION '106.6: text_selbst_fassung fehlt %', w->'szenen'->0; END IF;
  IF (SELECT count(*) FROM jsonb_array_elements(w->'szenen') x WHERE x ? 'text_selbst_fassung') IS DISTINCT FROM 4
     OR (SELECT x->'text_selbst_fassung' FROM jsonb_array_elements(w->'szenen') x WHERE (x->>'nr')::int = 4)
        IS DISTINCT FROM 'null'::jsonb THEN
    RAISE EXCEPTION '106.6: Schluessel nicht in jeder Szene'; END IF;
END $$;

-- 7: Rechte
DO $$
BEGIN
  IF has_function_privilege('sales_app', 'marketing.video_szene_text_selbst(uuid, text, int)', 'EXECUTE')
     OR has_function_privilege('anon', 'marketing.video_szene_text_selbst(uuid, text, int)', 'EXECUTE')
     OR has_function_privilege('authenticated', 'marketing.video_szene_text_selbst(uuid, text, int)',
                               'EXECUTE') THEN
    RAISE EXCEPTION '106.7: fremde Rolle darf die Funktion rufen'; END IF;
END $$;

-- 8: Auftragsstand an einer Szene in text_ok: fertig wird abgelehnt, wartet_freigabe angenommen
DO $$
DECLARE a uuid := (SELECT t106.v FROM t106 WHERE t106.k = 'o1');
        s3 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's3'); ka text; r jsonb; f3 int;
BEGIN
  ka := (SELECT kennung FROM marketing.video_vorschlaege WHERE szene = s3 AND stand IN ('wartend', 'offen'));
  r := marketing.video_entscheiden(ka, 'passt', 'seite');
  IF (SELECT stand FROM marketing.video_szenen WHERE id = s3) IS DISTINCT FROM 'text_ok' THEN
    RAISE EXCEPTION '106.8: Vorbereitung text_ok %', r; END IF;
  f3 := (SELECT fassung FROM marketing.video_szenen WHERE id = s3);
  UPDATE auftrag.auftraege SET stand = 'fertig' WHERE id = a;
  IF marketing.video_szene_text_selbst(s3, 'Zu spaet.', f3) THEN
    RAISE EXCEPTION '106.8: Auftrag fertig mit Szene in text_ok angenommen'; END IF;
  IF (SELECT stand || ':' || fassung || ':' || sprechtext FROM marketing.video_szenen WHERE id = s3)
     IS DISTINCT FROM 'text_ok:' || f3 || ':Agententext' THEN
    RAISE EXCEPTION '106.8: abgelehnter Text hat etwas veraendert'; END IF;
  UPDATE auftrag.auftraege SET stand = 'wartet_freigabe' WHERE id = a;
  IF NOT marketing.video_szene_text_selbst(s3, 'Waehrend der Freigabe.', f3) THEN
    RAISE EXCEPTION '106.8: Auftrag wartet_freigabe abgelehnt'; END IF;
  IF (SELECT stand || ':' || fassung || ':' || text_selbst_fassung FROM marketing.video_szenen WHERE id = s3)
     IS DISTINCT FROM 'text_ok:' || (f3 + 1) || ':' || (f3 + 1)
     OR (SELECT stand FROM auftrag.auftraege WHERE id = a) IS DISTINCT FROM 'wartet_freigabe' THEN
    RAISE EXCEPTION '106.8: Szene oder Auftrag nach eigenem Text bei wartet_freigabe'; END IF;
  UPDATE auftrag.auftraege SET stand = 'werkbank' WHERE id = a;
END $$;

-- 9: was die Oberflaeche liest (gleichwertig zu pult_liste und pult_werk in api/werkbank.py) und ein leerer
-- Wunsch loescht den gespeicherten (video_wunsch_setzen). Danach steht s3 in clip_wartet mit lebendem Vorschlag.
DO $$
DECLARE a uuid := (SELECT t106.v FROM t106 WHERE t106.k = 'o1');
        s3 uuid := (SELECT t106.v FROM t106 WHERE t106.k = 's3'); r jsonb; kc text; vc text; gs text; kg jsonb;
        w3 jsonb[];
BEGIN
  r := marketing.video_szene_nehmen(a, interval '20 min');
  IF (r->>'id')::uuid IS DISTINCT FROM s3 THEN RAISE EXCEPTION '106.9: nehmen s3 %', r; END IF;
  kc := marketing.video_szene_clip_setzen(s3, (r->>'variante')::int, 'p3c.mp4', 4, 'standard', 'chatterbox');
  IF kc IS NULL THEN RAISE EXCEPTION '106.9: Vorbereitung Clip s3'; END IF;
  -- vorschau_clip und gliederung_stand
  SELECT (SELECT s.clip_datei FROM marketing.video_szenen s WHERE s.auftrag = x.id
           AND s.clip_datei IS NOT NULL AND s.stand IN ('clip_wartet', 'fertig') ORDER BY s.nr LIMIT 1),
         (SELECT w.gliederung_stand FROM marketing.video_werke w WHERE w.auftrag = x.id)
    INTO vc, gs FROM auftrag.auftraege x WHERE x.id = a;
  IF vc IS DISTINCT FROM 'p1b.mp4' OR gs IS DISTINCT FROM 'text_ok' THEN
    RAISE EXCEPTION '106.9: vorschau_clip % oder gliederung_stand %', vc, gs; END IF;
  -- kennungen: je Szene der juengste lebende Vorschlag
  SELECT coalesce(jsonb_object_agg(k.nr::text, k.kennung), '{}'::jsonb) INTO kg FROM (
    SELECT DISTINCT ON (s.nr) s.nr, v.kennung FROM marketing.video_vorschlaege v
      JOIN marketing.video_szenen s ON s.id = v.szene
     WHERE v.auftrag = a AND v.stand IN ('wartend', 'offen') ORDER BY s.nr, v.angelegt DESC) k;
  IF kg IS DISTINCT FROM jsonb_build_object('3', kc) THEN RAISE EXCEPTION '106.9: kennungen %', kg; END IF;
  -- leerer Wunsch loescht, die Historie bleibt
  w3 := (SELECT wuensche FROM marketing.video_szenen WHERE id = s3);
  IF NOT marketing.video_wunsch_setzen(kc, 'Weicher bitte') THEN RAISE EXCEPTION '106.9: Wunsch'; END IF;
  IF NOT marketing.video_wunsch_setzen(kc, '   ') THEN RAISE EXCEPTION '106.9: leerer Wunsch abgelehnt'; END IF;
  IF (SELECT wunsch FROM marketing.video_szenen WHERE id = s3) IS NOT NULL
     OR (SELECT wuensche FROM marketing.video_szenen WHERE id = s3) IS DISTINCT FROM w3 THEN
    RAISE EXCEPTION '106.9: leerer Wunsch hat nicht geloescht'; END IF;
END $$;

-- an die Hilfstabelle gebunden: ausserhalb einer Transaktion ist t106 schon weg, dann erscheint kein "ok"
SELECT 'verify_106 ok' AS ergebnis FROM t106 WHERE k = 'o1';
