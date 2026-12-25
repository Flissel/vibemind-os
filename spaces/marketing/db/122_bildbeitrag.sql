-- RUNBOOK: nach 121. Idempotent, eine Transaktion. Danach verify_122 (in ROLLBACK).
-- 122 benennt die Huelle pult_bild_einsetzen(uuid, jsonb, text) aus 080 um und legt eine neue davor: 080 nie ohne danach 122.
-- 122: Bildbeitrag aus dem Kalender (Plan 2026-12-25-kanaele-beliefern-stufe-a, Task 4; Spec 7.5 und 7.7).
--   Jede bestehende Anlege- und Bildfunktion kennt nur Newsletter: pult_bild_auftrag lehnt andere Arten ab, und
--   das Einsetzen eines fertigen Bildes speichert ueber pult_bloecke_speichern, das nur Newsletter nimmt.
--   1) verteiler_bildbeitrag_anlegen(p_mandant, p_titel, p_bloecke, p_plan) RETURNS uuid: sperrt den
--      Kalender-Eintrag (FOR UPDATE), lehnt ab, wenn er unbekannt ist, einer anderen Marke gehoert, nicht die Art
--      post hat, nicht geplant/verschoben ist oder schon einen Inhalt hat. Legt einen Inhalt art = 'post' (Stand
--      entwurf), Fassung 1 im Block-Format (Pruefung wie jede Fassung: pult_bloecke_fehler, genau ein Bildplatz und
--      der leer) und einen Bildauftrag "alle leeren" (Urheber system, Grundfassung 1, Staerke und Modus wie beim
--      Newsletter aus einer Vorlage) an und setzt kampagnen_plan.inhalt. Den Stand des Eintrags setzt die API
--      danach in derselben Anweisung (plan_aendern).
--   2) pult_bild_einsetzen(uuid, jsonb, text): die bisherige Huelle aus 080 heisst danach
--      _pult_bild_einsetzen_vor122 (nur beim ersten Einspielen umbenannt, Muster wie 080). Die neue Huelle ruft sie
--      fuer jeden Inhalt ausser art = 'post' mit denselben Argumenten (Newsletter- und Collagen-Weg unveraendert).
--      Bei einem Bildbeitrag: Pruefungen und Ablauf wie das Original aus 063 (Auftrag in Arbeit, Platz des
--      Auftrags, Bildname des Bild-Arbeiters, Nicht-Entwurf -> verworfen), gespeichert wird aber die naechste
--      Fassung direkt (Urheber agent, Felder und Layout der neuesten Fassung) statt ueber pult_bloecke_speichern.
--      Die 4-arg-Fassung (057) ruft die 3-arg-Huelle per Namen und bleibt unveraendert.
-- Sperrreihenfolge wie 063: erst der Bildauftrag, dann der Inhalt.
-- Rechte: verteiler_bildbeitrag_anlegen nicht fuer PUBLIC (Aufrufer ist die API-Rolle, wie die pult_-Funktionen
-- aus 080). Die Huelle bekommt wie in 060 und 080 keine eigenen GRANTs.
-- Rueckweg: rueckweg/122_bildbeitrag_zurueck.sql. Nachweis: verify_122.sql.
BEGIN;

-- 0) Die Huelle aus 080 umbenennen (nur beim ersten Einspielen)
DO $$ BEGIN
  IF to_regprocedure('marketing._pult_bild_einsetzen_vor122(uuid, jsonb, text)') IS NULL THEN
    ALTER FUNCTION marketing.pult_bild_einsetzen(uuid, jsonb, text) RENAME TO _pult_bild_einsetzen_vor122;
  END IF;
END $$;

-- 1) Bildbeitrag anlegen
CREATE OR REPLACE FUNCTION marketing.verteiler_bildbeitrag_anlegen(
    p_mandant text, p_titel text, p_bloecke jsonb, p_plan uuid) RETURNS uuid
LANGUAGE plpgsql AS $$
DECLARE pl marketing.kampagnen_plan; v_f text; v_id uuid; v_plaetze int; v_leer int;
BEGIN
  SELECT * INTO pl FROM marketing.kampagnen_plan WHERE id = p_plan FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Bildbeitrag: Unbekannter Eintrag'; END IF;
  IF pl.mandant IS DISTINCT FROM p_mandant THEN
    RAISE EXCEPTION 'Bildbeitrag: Der Eintrag gehoert zu einer anderen Marke'; END IF;
  IF pl.art IS DISTINCT FROM 'post' THEN RAISE EXCEPTION 'Bildbeitrag: Nur fuer Eintraege der Art post'; END IF;
  IF pl.status NOT IN ('geplant', 'verschoben') THEN
    RAISE EXCEPTION 'Bildbeitrag: Der Eintrag ist nicht geplant'; END IF;
  IF pl.inhalt IS NOT NULL THEN RAISE EXCEPTION 'Bildbeitrag: Der Eintrag hat schon einen Inhalt'; END IF;
  IF length(btrim(coalesce(p_titel, ''))) = 0 THEN RAISE EXCEPTION 'Bildbeitrag: Ohne Titel kein Bildbeitrag'; END IF;
  v_f := marketing.pult_bloecke_fehler(p_bloecke);
  IF v_f IS NOT NULL THEN RAISE EXCEPTION 'Bildbeitrag: %', v_f; END IF;
  SELECT count(*), count(*) FILTER (WHERE marketing._bild_platz_leer(e.value #>> '{data,props,url}'))
    INTO v_plaetze, v_leer
    FROM jsonb_each(p_bloecke) e WHERE marketing._bild_ist_platz(e.value);
  IF v_plaetze <> 1 OR v_leer <> 1 THEN
    RAISE EXCEPTION 'Bildbeitrag: Es braucht genau einen leeren Bildplatz'; END IF;
  INSERT INTO marketing.inhalte (mandant, art, titel) VALUES (p_mandant, 'post', btrim(p_titel))
  RETURNING id INTO v_id;
  INSERT INTO marketing.inhalt_fassungen (inhalt, fassung, felder, layout, layout_fassung, urheber, format, bloecke)
  VALUES (v_id, 1, jsonb_build_object('betreff', btrim(p_titel), 'vorschautext', ''),
          'dunkel', (SELECT fassung FROM marketing.layout_vorlagen WHERE name = 'dunkel'),
          'agent', 'bloecke', p_bloecke);
  INSERT INTO marketing.bild_auftraege (inhalt, platz, nur_leere, hinweis, grund_fassung, urheber)
  VALUES (v_id, NULL, true, '', 1, 'system');
  UPDATE marketing.kampagnen_plan SET inhalt = v_id, geaendert_am = now() WHERE id = p_plan;
  RETURN v_id;
END $$;

-- 2) Einsetzen, 3 Argumente: Bildbeitrag-Zweig, sonst die Huelle aus 080
CREATE OR REPLACE FUNCTION marketing.pult_bild_einsetzen(p_auftrag uuid, p_ergebnis jsonb, p_befund text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE v_art text; a marketing.bild_auftraege; v_status text; f record; v_grund jsonb; v_doc jsonb;
        k text; v text; v_jetzt text; v_alt text;
        v_ein text[] := ARRAY[]::text[]; v_weg text[] := ARRAY[]::text[]; v_n int; v_befund text;
BEGIN
  SELECT i.art INTO v_art FROM marketing.bild_auftraege b JOIN marketing.inhalte i ON i.id = b.inhalt
   WHERE b.id = p_auftrag;
  IF v_art IS DISTINCT FROM 'post' THEN
    RETURN marketing._pult_bild_einsetzen_vor122(p_auftrag, p_ergebnis, p_befund);
  END IF;
  SELECT * INTO a FROM marketing.bild_auftraege WHERE id = p_auftrag FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannter Auftrag'; END IF;
  IF a.status <> 'in_arbeit' THEN RAISE EXCEPTION 'Auftrag ist nicht in Arbeit (%)', a.status; END IF;
  IF jsonb_typeof(p_ergebnis) IS DISTINCT FROM 'object' THEN RAISE EXCEPTION 'Ergebnis muss ein Objekt sein'; END IF;
  FOR k, v IN SELECT key, value #>> '{}' FROM jsonb_each(p_ergebnis) LOOP
    IF a.platz IS NOT NULL AND k <> a.platz THEN
      RAISE EXCEPTION 'Platz % gehoert nicht zu diesem Auftrag', k; END IF;
    IF v IS NULL OR v !~ '^medien:nl-[0-9a-f]{8}-[A-Za-z0-9_-]{1,64}(\.jpg|-frei\.png)$' THEN
      RAISE EXCEPTION 'Ungueltiger Bildname fuer %', k; END IF;
  END LOOP;
  SELECT status INTO v_status FROM marketing.inhalte WHERE id = a.inhalt FOR UPDATE;
  IF v_status <> 'entwurf' THEN
    UPDATE marketing.bild_auftraege
       SET status = 'verworfen',
           befund = CASE WHEN v_status = 'eingereicht' THEN 'Liegt zur Freigabe – erst zurückziehen'
                         ELSE 'Inhalt inzwischen entschieden' END,
           vergeben_bis = NULL, geaendert_am = now() WHERE id = a.id;
    RETURN jsonb_build_object('fassung', NULL, 'eingesetzt', '[]'::jsonb, 'uebersprungen', '[]'::jsonb);
  END IF;
  SELECT fassung, felder, layout, layout_fassung, format, bloecke INTO f FROM marketing.inhalt_fassungen
   WHERE inhalt = a.inhalt ORDER BY fassung DESC LIMIT 1;
  IF f.format IS DISTINCT FROM 'bloecke' THEN RAISE EXCEPTION 'Bildbeitrag: Die neueste Fassung hat keine Bloecke'; END IF;
  SELECT bloecke INTO v_grund FROM marketing.inhalt_fassungen WHERE inhalt = a.inhalt AND fassung = a.grund_fassung;
  v_doc := f.bloecke;
  FOR k, v IN SELECT key, value #>> '{}' FROM jsonb_each(p_ergebnis) LOOP
    IF NOT marketing._bild_ist_platz(v_doc->k) THEN
      v_weg := v_weg || (k || ': Platz gibt es nicht mehr'); CONTINUE; END IF;
    v_jetzt := v_doc #>> ARRAY[k, 'data', 'props', 'url'];
    v_alt := v_grund #>> ARRAY[k, 'data', 'props', 'url'];
    IF marketing._bild_platz_leer(v_jetzt) OR v_jetzt IS NOT DISTINCT FROM v_alt THEN
      v_doc := jsonb_set(v_doc, ARRAY[k, 'data', 'props', 'url'], to_jsonb(v));
      v_ein := v_ein || k;
    ELSE
      v_weg := v_weg || (k || ': Platz inzwischen belegt');
    END IF;
  END LOOP;
  IF array_length(v_ein, 1) IS NOT NULL THEN
    v_n := f.fassung + 1;
    INSERT INTO marketing.inhalt_fassungen (inhalt, fassung, felder, layout, layout_fassung, urheber, format, bloecke)
    VALUES (a.inhalt, v_n, f.felder, f.layout, f.layout_fassung, 'agent', 'bloecke', v_doc);
  END IF;
  v_befund := concat_ws('; ', nullif(btrim(coalesce(p_befund, '')), ''),
                        nullif(array_to_string(v_weg, '; '), ''));
  -- Nichts eingesetzt: fehler mit Befund (nicht fertig), wie im Original - dann verteilt der Verteiler nichts.
  UPDATE marketing.bild_auftraege
     SET status = CASE WHEN array_length(v_ein, 1) IS NULL THEN 'fehler' ELSE 'fertig' END,
         ergebnis = p_ergebnis, befund = coalesce(v_befund, ''),
         vergeben_bis = NULL, geaendert_am = now() WHERE id = a.id;
  RETURN jsonb_build_object('fassung', v_n, 'eingesetzt', to_jsonb(v_ein), 'uebersprungen', to_jsonb(v_weg));
END $$;

REVOKE ALL ON FUNCTION marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid) FROM PUBLIC;

COMMIT;
