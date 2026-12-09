-- RUNBOOK: nach 102. Idempotent, eine Transaktion. Danach verify_103 (in ROLLBACK).
-- 103: Kampagnenplan Stufe 1 (08.12.2026, Spec docs/superpowers/specs/2026-12-08-kampagnenplan-stufe-1-design.md):
--   * Eine Kampagne ist ausgeschrieben: Kernbotschaft, Anlass, Kanaele, dazu der Wunsch des Menschen in eigenen
--     Worten (beim Anlegen ueber den Agenten und bei "Neu planen lassen").
--   * Neuer Stand 'vorschlag': fertig geplant, wartet auf EIN Ja des Menschen (kampagne_entscheiden).
--     'geplant' erreicht die Marketing-Oberflaeche nur ueber dieses Ja; kampagne_status bleibt fuer die alte
--     Sales-Seite, wie es ist.
--   * Neue Art 'sales' fuer Planeintraege (Schritte fuer Sales, erscheinen ueber plan_anstehend im Morgen-Bericht).
--   * Zielgruppe 'sales' merkt sich in filter die Stufen und die Art der Kontakte. Andere Schluessel bleiben
--     erlaubt (Altbestand); geprueft werden nur 'stufen' und 'art'.
-- Ein Plan, eine Kampagne oder ein Ja versendet nichts und bestellt nichts.
-- Saetze, die mit "Kampagne ist " beginnen, meinen einen Konflikt mit dem Stand (die API macht daraus 409).
BEGIN;
SET LOCAL lock_timeout = '5s';

-- Neue Spalten (Altbestand bekommt leere Werte).
ALTER TABLE marketing.kampagnen ADD COLUMN IF NOT EXISTS kernbotschaft text NOT NULL DEFAULT '';
ALTER TABLE marketing.kampagnen ADD COLUMN IF NOT EXISTS anlass text NOT NULL DEFAULT '';
ALTER TABLE marketing.kampagnen ADD COLUMN IF NOT EXISTS kanaele text[] NOT NULL DEFAULT '{}';
ALTER TABLE marketing.kampagnen ADD COLUMN IF NOT EXISTS wunsch text NOT NULL DEFAULT '';

-- Kanaele: jedes Element eine Art, hoechstens 7, keine doppelten, kein NULL (fuer den Check, darum IMMUTABLE).
CREATE OR REPLACE FUNCTION marketing._kampagne_kanaele_ok(p text[]) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
    SELECT p IS NOT NULL
       AND cardinality(p) <= 7
       AND array_position(p, NULL) IS NULL
       AND p <@ ARRAY['newsletter','post','podcast','video','aktion','sales','sonstiges']::text[]
       AND (SELECT count(DISTINCT k) FROM unnest(p) AS k) = cardinality(p);
$$;

-- Die alten, von Postgres benannten Checks auf kampagnen.status und kampagnen_plan.art entfernen, ohne den
-- Namen zu raten: jeder CHECK, dessen Spaltenliste genau diese eine Spalte ist. Bei einem zweiten Lauf trifft
-- das die eigenen festen Checks unten; sie werden gleich danach neu angelegt.
DO $$
DECLARE c record;
BEGIN
  FOR c IN
    SELECT con.conname, con.conrelid::regclass::text AS tabelle
      FROM pg_constraint con
      JOIN pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = con.conkey[1]
     WHERE con.contype = 'c'
       AND cardinality(con.conkey) = 1
       AND ((con.conrelid = 'marketing.kampagnen'::regclass AND att.attname = 'status')
         OR (con.conrelid = 'marketing.kampagnen_plan'::regclass AND att.attname = 'art'))
  LOOP
    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', c.tabelle, c.conname);
  END LOOP;
END $$;

ALTER TABLE marketing.kampagnen DROP CONSTRAINT IF EXISTS kampagnen_status_chk;
ALTER TABLE marketing.kampagnen ADD CONSTRAINT kampagnen_status_chk
    CHECK (status IN ('in_planung', 'vorschlag', 'geplant', 'laeuft', 'abgeschlossen', 'abgesagt'));
ALTER TABLE marketing.kampagnen_plan DROP CONSTRAINT IF EXISTS kampagnen_plan_art_chk;
ALTER TABLE marketing.kampagnen_plan ADD CONSTRAINT kampagnen_plan_art_chk
    CHECK (art IN ('newsletter', 'post', 'podcast', 'video', 'aktion', 'sales', 'sonstiges'));

ALTER TABLE marketing.kampagnen DROP CONSTRAINT IF EXISTS kampagnen_kernbotschaft_chk;
ALTER TABLE marketing.kampagnen ADD CONSTRAINT kampagnen_kernbotschaft_chk
    CHECK (length(kernbotschaft) <= 500);
ALTER TABLE marketing.kampagnen DROP CONSTRAINT IF EXISTS kampagnen_anlass_chk;
ALTER TABLE marketing.kampagnen ADD CONSTRAINT kampagnen_anlass_chk
    CHECK (length(anlass) <= 300);
ALTER TABLE marketing.kampagnen DROP CONSTRAINT IF EXISTS kampagnen_wunsch_chk;
ALTER TABLE marketing.kampagnen ADD CONSTRAINT kampagnen_wunsch_chk
    CHECK (length(wunsch) <= 1000);
ALTER TABLE marketing.kampagnen DROP CONSTRAINT IF EXISTS kampagnen_kanaele_chk;
ALTER TABLE marketing.kampagnen ADD CONSTRAINT kampagnen_kanaele_chk
    CHECK (marketing._kampagne_kanaele_ok(kanaele));

-- Kanaele pruefen und vereinheitlichen: NULL wird leer, doppelte fallen weg (erste Stelle zaehlt), jedes
-- Element muss eine Art sein. Danach sind es hoechstens 7.
CREATE OR REPLACE FUNCTION marketing._kampagne_kanaele(p text[]) RETURNS text[]
LANGUAGE plpgsql AS $$
DECLARE v text[];
BEGIN
  IF p IS NULL THEN RETURN '{}'::text[]; END IF;
  IF array_position(p, NULL) IS NOT NULL
     OR NOT (p <@ ARRAY['newsletter','post','podcast','video','aktion','sales','sonstiges']::text[]) THEN
    RAISE EXCEPTION 'Kanal unbekannt'; END IF;
  SELECT coalesce(array_agg(k ORDER BY stelle), '{}'::text[]) INTO v
    FROM (SELECT k, min(o) AS stelle FROM unnest(p) WITH ORDINALITY AS t(k, o) GROUP BY k) s;
  RETURN v;
END $$;

-- Filterform bei Zielgruppe 'sales': nur 'stufen' (Liste aus Stufen) und 'art' (alle | firma | person)
-- werden geprueft; andere Schluessel bleiben unberuehrt.
CREATE OR REPLACE FUNCTION marketing._kampagne_filter_pruefen(p_filter jsonb, p_zielgruppe text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF p_filter IS NULL OR jsonb_typeof(p_filter) <> 'object' THEN
    RAISE EXCEPTION 'Filter muss ein Objekt sein'; END IF;
  IF p_zielgruppe IS DISTINCT FROM 'sales' THEN RETURN; END IF;
  IF p_filter ? 'stufen' THEN
    IF jsonb_typeof(p_filter->'stufen') <> 'array' OR EXISTS (
         SELECT 1 FROM jsonb_array_elements(p_filter->'stufen') AS e(w)
          WHERE jsonb_typeof(e.w) <> 'string'
             OR (e.w #>> '{}') NOT IN ('new', 'researched', 'qualified', 'contacted', 'replied', 'meeting',
                                       'won', 'lost')) THEN
      RAISE EXCEPTION 'Stufe unbekannt'; END IF;
  END IF;
  IF p_filter ? 'art' THEN
    IF jsonb_typeof(p_filter->'art') <> 'string'
       OR (p_filter->>'art') NOT IN ('alle', 'firma', 'person') THEN
      RAISE EXCEPTION 'Art der Kontakte unbekannt'; END IF;
  END IF;
END $$;

-- Anlegen durch den Agenten (oder einen Menschen ueber den Agenten): Stand in_planung, mit dem
-- Ausgeschriebenen, soweit schon bekannt (leere Felder fuellt der Kampagnen-Arbeiter).
-- EIN Planer: Beitraege plant fuer eine Kampagne in_planung nur der Kampagnen-Arbeiter
-- (workers/telegram_bot.py). Der Agent im Chat legt nur an und gibt mit p_wunsch mit, was der Mensch will.
-- So plant niemand doppelt. Erzwungen wird das hier nicht.
CREATE OR REPLACE FUNCTION marketing.kampagne_vorschlagen(p_mandant text, p_name text, p_ziel text,
    p_zielgruppe text, p_filter jsonb, p_von date, p_bis date, p_kernbotschaft text, p_anlass text,
    p_kanaele text[], p_wunsch text, p_wer text) RETURNS uuid
LANGUAGE plpgsql AS $$
DECLARE
  v uuid;
  v_kern text := btrim(coalesce(p_kernbotschaft, ''));
  v_anlass text := btrim(coalesce(p_anlass, ''));
  v_wunsch text := btrim(coalesce(p_wunsch, ''));
  v_filter jsonb := coalesce(p_filter, '{}'::jsonb);
  v_kanaele text[];
BEGIN
  IF length(v_kern) > 500 THEN RAISE EXCEPTION 'Kernbotschaft zu lang'; END IF;
  IF length(v_anlass) > 300 THEN RAISE EXCEPTION 'Anlass zu lang'; END IF;
  IF length(v_wunsch) > 1000 THEN RAISE EXCEPTION 'Wunsch zu lang'; END IF;
  v_kanaele := marketing._kampagne_kanaele(p_kanaele);
  PERFORM marketing._kampagne_filter_pruefen(v_filter, p_zielgruppe);
  -- Pruefungen wie beim Anlegen durch den Menschen (Firma, Zielgruppe, Zeitraum, Name, wer).
  v := marketing.kampagne_anlegen(p_mandant, p_name, p_ziel, p_zielgruppe, v_filter, p_von, p_bis, p_wer);
  UPDATE marketing.kampagnen
     SET kernbotschaft = v_kern, anlass = v_anlass, kanaele = v_kanaele, wunsch = v_wunsch
   WHERE id = v;
  RETURN v;
END $$;

-- Der planende Agent ist fertig: in_planung -> vorschlag (wartet auf das Ja). Aus jedem anderen Stand
-- abgelehnt, damit der Agent keine bestaetigte, laufende oder abgesagte Kampagne zurueck auf "wartet" zieht.
CREATE OR REPLACE FUNCTION marketing.kampagne_planung_fertig(p_id uuid) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE v text;
BEGIN
  SELECT status INTO v FROM marketing.kampagnen WHERE id = p_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Kampagne unbekannt'; END IF;
  IF v <> 'in_planung' THEN RAISE EXCEPTION 'Kampagne ist nicht in Planung'; END IF;
  UPDATE marketing.kampagnen SET status = 'vorschlag', geaendert_am = now() WHERE id = p_id
  RETURNING status INTO v;
  RETURN v;
END $$;

-- Aendern. NULL laesst ein Feld stehen. p_nur_offen = true ist der Weg des Agenten: nur im Stand in_planung
-- (was ein Mensch ab 'vorschlag' sieht oder geaendert hat, ueberschreibt der Agent nicht). Abgeschlossene und
-- abgesagte Kampagnen bleiben, wie sie sind. Ein gesetzter p_filter wird mit dem vorhandenen zusammengefuehrt
-- (filter || p_filter), damit fremde Schluessel des Altbestands bleiben. Ein neuer Zeitraum darf keinen nicht
-- abgesagten Beitrag ausschliessen. Gibt den Stand zurueck.
CREATE OR REPLACE FUNCTION marketing.kampagne_aendern(p_id uuid, p_name text, p_ziel text, p_kernbotschaft text,
    p_anlass text, p_kanaele text[], p_zielgruppe text, p_filter jsonb, p_von date, p_bis date,
    p_nur_offen boolean) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  alt marketing.kampagnen;
  v_kern text;
  v_anlass text;
  v_kanaele text[];
  v_zielgruppe text;
  v_filter jsonb;
  v_von date;
  v_bis date;
  v text;
BEGIN
  SELECT * INTO alt FROM marketing.kampagnen WHERE id = p_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Kampagne unbekannt'; END IF;
  IF alt.status IN ('abgeschlossen', 'abgesagt') THEN
    RAISE EXCEPTION 'Kampagne ist abgeschlossen oder abgesagt'; END IF;
  IF coalesce(p_nur_offen, false) AND alt.status <> 'in_planung' THEN
    RAISE EXCEPTION 'Kampagne ist nicht in Planung'; END IF;

  v_kern := coalesce(btrim(p_kernbotschaft), alt.kernbotschaft);
  IF length(v_kern) > 500 THEN RAISE EXCEPTION 'Kernbotschaft zu lang'; END IF;
  v_anlass := coalesce(btrim(p_anlass), alt.anlass);
  IF length(v_anlass) > 300 THEN RAISE EXCEPTION 'Anlass zu lang'; END IF;
  v_kanaele := CASE WHEN p_kanaele IS NULL THEN alt.kanaele ELSE marketing._kampagne_kanaele(p_kanaele) END;

  v_zielgruppe := coalesce(p_zielgruppe, alt.zielgruppe);
  IF v_zielgruppe NOT IN ('sales', 'oeffentlich', 'verteiler') THEN
    RAISE EXCEPTION 'Zielgruppe muss sales, oeffentlich oder verteiler sein'; END IF;
  IF p_filter IS NOT NULL AND jsonb_typeof(p_filter) <> 'object' THEN
    RAISE EXCEPTION 'Filter muss ein Objekt sein'; END IF;
  v_filter := CASE WHEN p_filter IS NULL THEN alt.filter ELSE alt.filter || p_filter END;
  IF p_filter IS NOT NULL OR p_zielgruppe IS NOT NULL THEN
    PERFORM marketing._kampagne_filter_pruefen(v_filter, v_zielgruppe);
  END IF;

  v_von := coalesce(p_von, alt.von);
  v_bis := coalesce(p_bis, alt.bis);
  IF v_bis < v_von THEN RAISE EXCEPTION 'Das Ende liegt vor dem Beginn'; END IF;
  IF (v_von <> alt.von OR v_bis <> alt.bis) AND EXISTS (
       SELECT 1 FROM marketing.kampagnen_plan
        WHERE kampagne = p_id AND status <> 'abgesagt' AND (datum < v_von OR datum > v_bis)) THEN
    RAISE EXCEPTION 'Zeitraum schliesst Beitraege aus'; END IF;

  UPDATE marketing.kampagnen
     SET name = coalesce(btrim(p_name), alt.name), ziel = coalesce(p_ziel, alt.ziel),
         kernbotschaft = v_kern, anlass = v_anlass, kanaele = v_kanaele, zielgruppe = v_zielgruppe,
         filter = v_filter, von = v_von, bis = v_bis, geaendert_am = now()
   WHERE id = p_id
  RETURNING status INTO v;
  RETURN v;
END $$;

-- Das eine Ja (oder Nein) des Menschen zur ganzen Kampagne.
--   bestaetigen: aus in_planung, vorschlag, geplant, laeuft. Beitraege im Stand vorschlag werden geplant,
--                die Kampagne geplant (war sie laeuft, bleibt sie laeuft).
--   ablehnen:    Kampagne abgesagt, ihre Beitraege im Stand vorschlag abgesagt.
--   neu_planen:  Kampagne in_planung, ihre Beitraege im Stand vorschlag abgesagt (bestaetigte bleiben);
--                ein nicht leerer p_wunsch ersetzt wunsch.
-- Aus abgeschlossen und abgesagt nichts davon. Die Zeile ist gesperrt (FOR UPDATE): ein zweiter Klick findet
-- keine Vorschlaege mehr und ist wirkungslos.
CREATE OR REPLACE FUNCTION marketing.kampagne_entscheiden(p_id uuid, p_wahl text, p_wunsch text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  alt marketing.kampagnen;
  v_wunsch text := btrim(coalesce(p_wunsch, ''));
  v_status text;
  n_bestaetigt int := 0;
  n_abgesagt int := 0;
BEGIN
  IF p_wahl IS NULL OR p_wahl NOT IN ('bestaetigen', 'ablehnen', 'neu_planen') THEN
    RAISE EXCEPTION 'Wahl unbekannt'; END IF;
  IF p_wahl = 'neu_planen' AND length(v_wunsch) > 1000 THEN RAISE EXCEPTION 'Wunsch zu lang'; END IF;
  SELECT * INTO alt FROM marketing.kampagnen WHERE id = p_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Kampagne unbekannt'; END IF;
  IF alt.status IN ('abgeschlossen', 'abgesagt') THEN
    RAISE EXCEPTION 'Kampagne ist abgeschlossen oder abgesagt'; END IF;

  IF p_wahl = 'bestaetigen' THEN
    UPDATE marketing.kampagnen_plan SET status = 'geplant', geaendert_am = now()
     WHERE kampagne = p_id AND status = 'vorschlag';
    GET DIAGNOSTICS n_bestaetigt = ROW_COUNT;
    v_status := CASE WHEN alt.status = 'laeuft' THEN 'laeuft' ELSE 'geplant' END;
    UPDATE marketing.kampagnen SET status = v_status, geaendert_am = now() WHERE id = p_id;
  ELSE
    UPDATE marketing.kampagnen_plan SET status = 'abgesagt', geaendert_am = now()
     WHERE kampagne = p_id AND status = 'vorschlag';
    GET DIAGNOSTICS n_abgesagt = ROW_COUNT;
    IF p_wahl = 'ablehnen' THEN
      v_status := 'abgesagt';
      UPDATE marketing.kampagnen SET status = v_status, geaendert_am = now() WHERE id = p_id;
    ELSE
      v_status := 'in_planung';
      UPDATE marketing.kampagnen
         SET status = v_status, wunsch = CASE WHEN v_wunsch <> '' THEN v_wunsch ELSE wunsch END,
             geaendert_am = now()
       WHERE id = p_id;
    END IF;
  END IF;
  RETURN jsonb_build_object('status', v_status, 'bestaetigt', n_bestaetigt, 'abgesagt', n_abgesagt);
END $$;

-- 095 erweitert: Status nimmt zusaetzlich 'vorschlag' an, sonst gleich (alte Sales-Seite setzt weiter direkt).
CREATE OR REPLACE FUNCTION marketing.kampagne_status(p_id uuid, p_status text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE v text;
BEGIN
  IF p_status NOT IN ('in_planung', 'vorschlag', 'geplant', 'laeuft', 'abgeschlossen', 'abgesagt') THEN
    RAISE EXCEPTION 'Unbekannter Status'; END IF;
  UPDATE marketing.kampagnen SET status = p_status, geaendert_am = now() WHERE id = p_id
  RETURNING status INTO v;
  IF v IS NULL THEN RAISE EXCEPTION 'Unbekannte Kampagne'; END IF;
  RETURN v;
END $$;

-- 095 erweitert: zu einer abgeschlossenen oder abgesagten Kampagne gibt es keinen Beitrag mehr. In geplant und
-- laeuft bleibt Nachreichen erlaubt. Die Art 'sales' nimmt der erweiterte Check an. Die Zeile wird geteilt
-- gesperrt, damit ein gleichzeitiges Ablehnen den neuen Vorschlag nicht verpasst.
CREATE OR REPLACE FUNCTION marketing.kampagne_beitrag(p_kampagne uuid, p_datum date, p_art text,
    p_titel text, p_notiz text, p_von text) RETURNS uuid
LANGUAGE plpgsql AS $$
DECLARE k marketing.kampagnen; v uuid;
BEGIN
  SELECT * INTO k FROM marketing.kampagnen WHERE id = p_kampagne FOR SHARE;
  IF k.id IS NULL THEN RAISE EXCEPTION 'Unbekannte Kampagne'; END IF;
  IF k.status IN ('abgeschlossen', 'abgesagt') THEN
    RAISE EXCEPTION 'Kampagne ist abgeschlossen oder abgesagt'; END IF;
  IF p_datum < k.von OR p_datum > k.bis THEN
    RAISE EXCEPTION 'Datum liegt ausserhalb der Kampagne (% bis %)', k.von, k.bis; END IF;
  v := marketing.plan_anlegen(k.mandant, p_datum, p_art, p_titel, p_notiz, NULL, p_von);
  UPDATE marketing.kampagnen_plan SET kampagne = k.id WHERE id = v;
  RETURN v;
END $$;

-- Schreiben bleibt der Marketing-API (Eigentuemer) vorbehalten, wie in 071.
REVOKE ALL ON FUNCTION marketing.kampagne_vorschlagen(text, text, text, text, jsonb, date, date, text, text, text[], text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.kampagne_planung_fertig(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.kampagne_aendern(uuid, text, text, text, text, text[], text, jsonb, date, date, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.kampagne_entscheiden(uuid, text, text) FROM PUBLIC;

COMMIT;
