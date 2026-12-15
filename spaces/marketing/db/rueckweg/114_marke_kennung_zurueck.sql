-- Rueckweg zu 114_marke_kennung.sql: entfernt die Form pult_mandant_einrichten(name, von, kennung) und stellt
-- _mandant_id_aus_name und pult_mandant_einrichten(name, von) woertlich wie in 086 wieder her (neue Kennungen
-- wieder mit Unterstrich, Kollisionen _2, _3 ...). Fasst keine Zeile an: Marken, die mit 114 angelegt wurden,
-- behalten ihre Kennung. Vorher sicherstellen, dass niemand mehr die Form mit drei Argumenten ruft (Marketing-API
-- auf den Stand vor Welle 1b). Danach gelten verify_086 und verify_091 wieder vollstaendig (verify_086 ab (b),
-- verify_091 auch (e) und (f)).

BEGIN;
SET LOCAL lock_timeout = '5s';

DROP FUNCTION IF EXISTS marketing.pult_mandant_einrichten(text, text, text);

-- woertlich aus 086
CREATE OR REPLACE FUNCTION marketing._mandant_id_aus_name(p_name text) RETURNS text
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE v text;
BEGIN
  v := lower(replace(replace(replace(replace(replace(replace(replace(replace(coalesce(p_name, ''),
         'Ä', 'ae'), 'Ö', 'oe'), 'Ü', 'ue'), 'ä', 'ae'), 'ö', 'oe'), 'ü', 'ue'), 'ẞ', 'ss'), 'ß', 'ss'));
  v := btrim(regexp_replace(v, '[^a-z0-9]+', '_', 'g'), '_');
  IF v !~ '^[a-z]' THEN v := 'm_' || v; END IF;
  IF char_length(v) < 2 THEN v := v || '_marke'; END IF;
  RETURN left(v, 31);
END $$;

-- woertlich aus 086
CREATE OR REPLACE FUNCTION marketing.pult_mandant_einrichten(p_name text, p_von text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE v_name text; v_f text; m marketing.mandanten; v_basis text; v_id text; v_n int := 1;
BEGIN
  v_f := marketing._mandant_name_fehler(p_name);
  IF v_f IS NOT NULL THEN RAISE EXCEPTION '%', v_f; END IF;
  IF length(btrim(coalesce(p_von, ''))) = 0 THEN RAISE EXCEPTION 'Ohne Namen keine Einrichtung'; END IF;
  v_name := btrim(p_name);
  -- Gleichzeitige Einrichtungen hintereinander: sonst legten zwei Aufrufe mit demselben Namen zwei Firmen an
  PERFORM pg_advisory_xact_lock(hashtext('marketing.pult_mandant_einrichten'));
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE lower(btrim(name)) = lower(v_name) AND aktiv) THEN
    RAISE EXCEPTION 'Diese Marke gibt es schon – bitte im normalen Marken-Chat weiterarbeiten'; END IF;
  SELECT * INTO m FROM marketing.mandanten
   WHERE lower(btrim(name)) = lower(v_name) AND einrichtung IS NOT NULL
   ORDER BY id LIMIT 1 FOR NO KEY UPDATE;
  IF FOUND THEN
    UPDATE marketing.mandanten SET einrichtung = 'laeuft' WHERE id = m.id;
    RETURN jsonb_build_object('id', m.id, 'name', m.name, 'fortgesetzt', true);
  END IF;
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE lower(btrim(name)) = lower(v_name)) THEN
    RAISE EXCEPTION 'Eine inaktive Marke mit diesem Namen gibt es schon'; END IF;
  v_basis := marketing._mandant_id_aus_name(v_name);
  v_id := v_basis;
  WHILE EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = v_id) LOOP
    v_n := v_n + 1;
    v_id := left(v_basis, 31 - char_length('_' || v_n)) || '_' || v_n;
  END LOOP;
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, eingerichtet_von)
  VALUES (v_id, v_name, false, '{}'::text[],
          '{"impressum":"","abmelde_hinweis":"","vermittlerangaben":""}'::jsonb, 'laeuft', btrim(p_von));
  RETURN jsonb_build_object('id', v_id, 'name', v_name, 'fortgesetzt', false);
END $$;

COMMIT;
