-- RUNBOOK: nach 086. Idempotent, eine Transaktion. Danach verify_114 (in ROLLBACK).
-- 086 nie erneut einspielen ohne danach 114 (086 schreibt _mandant_id_aus_name und die Form mit zwei Argumenten
-- zurueck auf Kennungen mit Unterstrich). Rueckweg: rueckweg/114_marke_kennung_zurueck.sql.
-- verify_086 und verify_091 erwarten Kennungen mit Unterstrich (probe_086_a, probe_091_e) und werden nach 114 rot:
-- verify_086 bricht in (b) ab, auch (c), (d) und spaetere Faelle mit einer Probe-Marke ueber pult_mandant_einrichten
-- waeren rot; verify_091 bricht in (e) ab, (f) waere ebenso rot. Sie gelten fuer 086/091 allein, nach 114 gilt
-- verify_114 (Ausroll-Liste Welle 1b, Schritt 2).
-- 114: Kennung einer Marke vorgeben, neue Kennungen ohne Unterstrich (Spec 2026-12-14-organisationen-marken-stufe-1,
-- Abschnitte 1 und 4). Der Kurzname einer Marken-Organisation im Zugangsdienst ist zugleich die Kennung ihrer Marke
-- hier und passt auf ^[a-z][a-z0-9]{1,30}$ (weder - noch _).
--   1) _mandant_id_aus_name neu: Umlaute -> ae/oe/ue/ss, klein (wie 086), dann jedes Zeichen ausserhalb [a-z0-9]
--      weg; ohne Buchstaben vorn Praefix m, kuerzer als 2 -> Anhang marke, auf 31 Zeichen gekuerzt.
--      Bestehende Kennungen bleiben, wie sie sind (keine Umrechnung).
--   2) pult_mandant_einrichten(name, von) neu gefasst: woertlich wie 086, nur die Kollisionsschleife haengt 2, 3 ...
--      ohne _ an und kuerzt vorher so, dass 31 Zeichen nicht ueberschritten werden.
--   3) pult_mandant_einrichten(name, von, kennung) neu: dieselbe Namenspruefung und dieselbe Advisory-Sperre wie 086,
--      Kennung gegen ^[a-z][a-z0-9]{1,30}$ ('Ungültige Kennung', derselbe Satz wie die Marketing-API). Dann die
--      Zeile mit dieser id: hat sie eine Einrichtung (laeuft oder abgebrochen) -> fortsetzen wie 086 (einrichtung
--      wieder 'laeuft', Rueckgabe mit ihrem gespeicherten Namen); aktiv -> 'Diese Marke ist schon eingerichtet';
--      sonst (inaktiv, einrichtung NULL) -> 'Diese Marke ist abgeschaltet'. Eine in der App abgebrochene
--      Einrichtung bleibt so nie haengen.
--      Ohne Zeile wie 086: der Name einer aktiven Marke -> Satz aus 086, der Name jeder anderen Marke -> 'Eine
--      inaktive Marke mit diesem Namen gibt es schon' (pro Name hoechstens eine Firma), sonst neu anlegen.
--      Rueckgabe wie die Form mit zwei Argumenten: {"id", "name", "fortgesetzt"}.
-- Rechte: die beiden ersetzten Funktionen behalten ihre Rechte (CREATE OR REPLACE). Die neue Form mit drei Argumenten:
--   REVOKE ALL ... FROM PUBLIC, dann GRANT EXECUTE an genau die Rollen (ohne PUBLIC), die die Form mit zwei
--   Argumenten ausfuehren duerfen (aus ihrer ACL gelesen, so passt es auf jeder Datenbank). Kein SECURITY DEFINER,
--   kein SET search_path.
-- Ablehnungen: RAISE EXCEPTION ohne eigenen ERRCODE (P0001) wie 086; die Pult-API gibt sie als 422 weiter.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) id aus dem Namen
CREATE OR REPLACE FUNCTION marketing._mandant_id_aus_name(p_name text) RETURNS text
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE v text;
BEGIN
  v := lower(replace(replace(replace(replace(replace(replace(replace(replace(coalesce(p_name, ''),
         'Ä', 'ae'), 'Ö', 'oe'), 'Ü', 'ue'), 'ä', 'ae'), 'ö', 'oe'), 'ü', 'ue'), 'ẞ', 'ss'), 'ß', 'ss'));
  v := regexp_replace(v, '[^a-z0-9]+', '', 'g');
  IF v !~ '^[a-z]' THEN v := 'm' || v; END IF;
  IF char_length(v) < 2 THEN v := v || 'marke'; END IF;
  RETURN left(v, 31);
END $$;

-- 2) Einrichten / fortsetzen mit Kennung aus dem Namen (woertlich 086, nur die Kollisionsschleife ohne _)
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
    v_id := left(v_basis, 31 - char_length(v_n::text)) || v_n;
  END LOOP;
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, eingerichtet_von)
  VALUES (v_id, v_name, false, '{}'::text[],
          '{"impressum":"","abmelde_hinweis":"","vermittlerangaben":""}'::jsonb, 'laeuft', btrim(p_von));
  RETURN jsonb_build_object('id', v_id, 'name', v_name, 'fortgesetzt', false);
END $$;

-- 3) Einrichten / fortsetzen mit vorgegebener Kennung
CREATE OR REPLACE FUNCTION marketing.pult_mandant_einrichten(p_name text, p_von text, p_kennung text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE v_name text; v_f text; m marketing.mandanten;
BEGIN
  v_f := marketing._mandant_name_fehler(p_name);
  IF v_f IS NOT NULL THEN RAISE EXCEPTION '%', v_f; END IF;
  IF length(btrim(coalesce(p_von, ''))) = 0 THEN RAISE EXCEPTION 'Ohne Namen keine Einrichtung'; END IF;
  IF p_kennung IS NULL OR p_kennung !~ '^[a-z][a-z0-9]{1,30}$' THEN RAISE EXCEPTION 'Ungültige Kennung'; END IF;
  v_name := btrim(p_name);
  -- dieselbe Sperre wie die Form mit zwei Argumenten: beide Formen laufen hintereinander
  PERFORM pg_advisory_xact_lock(hashtext('marketing.pult_mandant_einrichten'));
  SELECT * INTO m FROM marketing.mandanten WHERE id = p_kennung FOR NO KEY UPDATE;
  IF FOUND THEN
    -- laeuft oder abgebrochen: fortsetzen wie 086 (eine Einrichtung ist nie aktiv, Tabellen-CHECK)
    IF m.einrichtung IS NOT NULL THEN
      UPDATE marketing.mandanten SET einrichtung = 'laeuft' WHERE id = m.id;
      RETURN jsonb_build_object('id', m.id, 'name', m.name, 'fortgesetzt', true);
    END IF;
    IF m.aktiv THEN RAISE EXCEPTION 'Diese Marke ist schon eingerichtet'; END IF;
    RAISE EXCEPTION 'Diese Marke ist abgeschaltet';
  END IF;
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE lower(btrim(name)) = lower(v_name) AND aktiv) THEN
    RAISE EXCEPTION 'Diese Marke gibt es schon – bitte im normalen Marken-Chat weiterarbeiten'; END IF;
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE lower(btrim(name)) = lower(v_name)) THEN
    RAISE EXCEPTION 'Eine inaktive Marke mit diesem Namen gibt es schon'; END IF;
  INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, eingerichtet_von)
  VALUES (p_kennung, v_name, false, '{}'::text[],
          '{"impressum":"","abmelde_hinweis":"","vermittlerangaben":""}'::jsonb, 'laeuft', btrim(p_von));
  RETURN jsonb_build_object('id', p_kennung, 'name', v_name, 'fortgesetzt', false);
END $$;

-- Rechte der neuen Form: zu fuer PUBLIC, offen fuer dieselben Rollen wie die Form mit zwei Argumenten
REVOKE ALL ON FUNCTION marketing.pult_mandant_einrichten(text, text, text) FROM PUBLIC;
DO $$ DECLARE r record; BEGIN
  FOR r IN SELECT DISTINCT a.grantee::regrole AS rolle
             FROM pg_proc p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
            WHERE p.oid = 'marketing.pult_mandant_einrichten(text, text)'::regprocedure
              AND a.privilege_type = 'EXECUTE' AND a.grantee <> 0 LOOP
    EXECUTE format('GRANT EXECUTE ON FUNCTION marketing.pult_mandant_einrichten(text, text, text) TO %s', r.rolle);
  END LOOP;
END $$;

COMMIT;
