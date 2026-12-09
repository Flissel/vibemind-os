-- RUNBOOK: nach 102. Idempotent, eine Transaktion. Danach verify_105 (in ROLLBACK).
-- 105: Reels und Podcast-Folgen endgueltig loeschen (Pult). Die Regeln stehen hier in SQL, die API ruft nur auf
-- und raeumt danach die Dateien im Medienordner weg (Liste "dateien" in der Antwort).
--   * Nur der eigene Mandant: fremde oder unbekannte id -> {"ok": false, "grund": "unbekannt"}.
--   * Nur erledigte Auftraege (fertig, fehler, abgebrochen); alles andere laeuft noch -> "laeuft".
--   * Reel: laeuft ein Neubau (Nachfolger mit vorgaenger = id, noch nicht erledigt) -> "neubau";
--     wartet ein Auftrag im Auftragsbuch (ergebnis.video = id, stand offen oder in_arbeit) -> "auftrag".
--   * sales_behaelt: Sales braucht die Datei noch (Auftragsbuch erzeugt/wartet_freigabe/fertig, oder ein
--     Versandauftrag offen/angenommen mit dieser Datei). Dann laesst die API die Dateien liegen.
--   * Die Medien-Zuordnung (marketing.medien_mandant) bleibt beim Loeschen IMMER stehen: keine Zeile hiesse
--     "fuer alle Firmen sichtbar", und eine zweite API-Instanz auf einem anderen Rechner (eigener Medienordner,
--     dieselbe Datenbank) kann noch eine Kopie der Datei haben. Eine verwaiste Zeile schadet nicht. Zeilen gehen
--     nur weg, wenn die Firma selbst geloescht wird (094).
--   * Spur im audit_log: Mandant, Status, Dateien, sales_behaelt. Der Titel steht nicht im payload, die
--     Dateinamen enthalten aber das kurze Kennwort (slug) des Titels.
--   * Reel-Bilder gehen per CASCADE mit, Nachfolger behalten ihre Zeile (vorgaenger wird per SET NULL leer).
--   * Sammelfunktionen: alle fehlgeschlagenen (fehler, abgebrochen) des Mandanten, aelteste zuerst, je Zeile
--     ueber die Einzelfunktion; Reels im Archiv bleiben. Antwort {"anzahl", "eintraege"}; in eintraege nur
--     geloeschte Zeilen mit mindestens einer Datei.
--   * video_bleibt_bei_sales(id, datei): die Regel fuer sales_behaelt an genau einer Stelle (video_loeschen ruft
--     sie). video_sales_behaelt(mandant), lesend: jsonb-Liste der IDs (Text) aller erledigten Reels der Firma
--     (archiviert oder nicht), fuer die sie gilt, nie NULL. Damit sagt die Rueckfrage vor dem Loeschen immer,
--     wenn die Datei bei Sales bleibt, auch bei einem Reel aus einem Sales-Auftrag.
-- Rechte: kein SECURITY DEFINER, keine GRANTs (die Pult-API laeuft als Eigentuemerin), PUBLIC entzogen.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- Braucht Sales die Datei dieses Reels noch? Auftragsbuch erzeugt/wartet_freigabe/fertig (ergebnis.video als Text
-- verglichen, ein kaputter Wert wirft keinen Cast-Fehler) oder ein Versandauftrag offen/angenommen mit der Datei.
CREATE OR REPLACE FUNCTION marketing.video_bleibt_bei_sales(p_id uuid, p_datei text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM auftrag.auftraege
                  WHERE ergebnis->>'video' = p_id::text AND stand IN ('erzeugt', 'wartet_freigabe', 'fertig'))
         OR (p_datei IS NOT NULL
             AND EXISTS (SELECT 1 FROM marketing.versandauftraege
                          WHERE medien_datei = p_datei AND status IN ('offen', 'angenommen')));
$$;

-- Lesend fuer die Rueckfrage: IDs der erledigten Reels der Firma, deren Datei bei Sales bleibt; leer = [].
CREATE OR REPLACE FUNCTION marketing.video_sales_behaelt(p_mandant text) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT coalesce(jsonb_agg(id::text ORDER BY id), '[]'::jsonb)
    FROM marketing.video_auftraege
   WHERE mandant = p_mandant AND status IN ('fertig', 'fehler', 'abgebrochen')
     AND marketing.video_bleibt_bei_sales(id, datei);
$$;

CREATE OR REPLACE FUNCTION marketing.video_loeschen(p_id uuid, p_mandant text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE a marketing.video_auftraege; d text[]; behaelt boolean;
BEGIN
  -- Sperre auf die Zeile: video_nochmal sperrt denselben Vorgaenger. Gewinnt der Neubau, sagt das Loeschen
  -- 'neubau' ab. Gewinnt das Loeschen, scheitert der Neubau am Fremdschluessel; dafuer zeigt die Oberflaeche
  -- einen klaren Satz (bestellen.reel_nochmal).
  SELECT * INTO a FROM marketing.video_auftraege WHERE id = p_id AND mandant = p_mandant FOR UPDATE;
  IF NOT FOUND THEN RETURN jsonb_build_object('ok', false, 'grund', 'unbekannt'); END IF;
  IF a.status NOT IN ('fertig', 'fehler', 'abgebrochen') THEN
    RETURN jsonb_build_object('ok', false, 'grund', 'laeuft'); END IF;
  IF EXISTS (SELECT 1 FROM marketing.video_auftraege
              WHERE vorgaenger = a.id AND status NOT IN ('fertig', 'fehler', 'abgebrochen')) THEN
    RETURN jsonb_build_object('ok', false, 'grund', 'neubau'); END IF;
  -- Auftragsbuch: ergebnis.video als Text vergleichen (ein kaputter Wert darf keinen Cast-Fehler werfen).
  IF EXISTS (SELECT 1 FROM auftrag.auftraege
              WHERE ergebnis->>'video' = a.id::text AND stand IN ('offen', 'in_arbeit')) THEN
    RETURN jsonb_build_object('ok', false, 'grund', 'auftrag'); END IF;
  d := array_remove(ARRAY[a.datei, a.poster], NULL);
  behaelt := marketing.video_bleibt_bei_sales(a.id, a.datei);
  INSERT INTO marketing.audit_log (actor, action, target_table, target_id, payload)
  VALUES ('pult', 'video_geloescht', 'marketing.video_auftraege', a.id::text,
          jsonb_build_object('mandant', a.mandant, 'status', a.status, 'dateien', to_jsonb(d),
                             'sales_behaelt', behaelt));
  DELETE FROM marketing.video_auftraege WHERE id = p_id;
  RETURN jsonb_build_object('ok', true, 'dateien', to_jsonb(d), 'sales_behaelt', behaelt);
END $$;

CREATE OR REPLACE FUNCTION marketing.ton_loeschen(p_id uuid, p_mandant text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE a marketing.ton_auftraege; d text[]; behaelt boolean;
BEGIN
  SELECT * INTO a FROM marketing.ton_auftraege WHERE id = p_id AND mandant = p_mandant FOR UPDATE;
  IF NOT FOUND THEN RETURN jsonb_build_object('ok', false, 'grund', 'unbekannt'); END IF;
  IF a.status NOT IN ('fertig', 'fehler', 'abgebrochen') THEN
    RETURN jsonb_build_object('ok', false, 'grund', 'laeuft'); END IF;
  d := array_remove(ARRAY[a.datei], NULL);
  behaelt := a.datei IS NOT NULL
             AND EXISTS (SELECT 1 FROM marketing.versandauftraege
                          WHERE medien_datei = a.datei AND status IN ('offen', 'angenommen'));
  INSERT INTO marketing.audit_log (actor, action, target_table, target_id, payload)
  VALUES ('pult', 'ton_geloescht', 'marketing.ton_auftraege', a.id::text,
          jsonb_build_object('mandant', a.mandant, 'status', a.status, 'dateien', to_jsonb(d),
                             'sales_behaelt', behaelt));
  DELETE FROM marketing.ton_auftraege WHERE id = p_id;
  RETURN jsonb_build_object('ok', true, 'dateien', to_jsonb(d), 'sales_behaelt', behaelt);
END $$;

CREATE OR REPLACE FUNCTION marketing.video_loeschen_fehlgeschlagene(p_mandant text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE z record; r jsonb; n int := 0; e jsonb := '[]'::jsonb;
BEGIN
  FOR z IN SELECT id FROM marketing.video_auftraege
            WHERE mandant = p_mandant AND status IN ('fehler', 'abgebrochen') AND NOT archiviert
            ORDER BY erstellt_am, id LOOP
    r := marketing.video_loeschen(z.id, p_mandant);
    IF (r->>'ok')::boolean THEN
      n := n + 1;
      IF jsonb_array_length(r->'dateien') > 0 THEN
        e := e || jsonb_build_array(jsonb_build_object('dateien', r->'dateien',
                                                       'sales_behaelt', r->'sales_behaelt'));
      END IF;
    END IF;
  END LOOP;
  RETURN jsonb_build_object('anzahl', n, 'eintraege', e);
END $$;

CREATE OR REPLACE FUNCTION marketing.ton_loeschen_fehlgeschlagene(p_mandant text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE z record; r jsonb; n int := 0; e jsonb := '[]'::jsonb;
BEGIN
  FOR z IN SELECT id FROM marketing.ton_auftraege
            WHERE mandant = p_mandant AND status IN ('fehler', 'abgebrochen')
            ORDER BY erstellt_am, id LOOP
    r := marketing.ton_loeschen(z.id, p_mandant);
    IF (r->>'ok')::boolean THEN
      n := n + 1;
      IF jsonb_array_length(r->'dateien') > 0 THEN
        e := e || jsonb_build_array(jsonb_build_object('dateien', r->'dateien',
                                                       'sales_behaelt', r->'sales_behaelt'));
      END IF;
    END IF;
  END LOOP;
  RETURN jsonb_build_object('anzahl', n, 'eintraege', e);
END $$;

-- Funktionen sind standardmaessig fuer PUBLIC ausfuehrbar: nur die Marketing-API (Eigentuemerin) loescht.
REVOKE ALL ON FUNCTION marketing.video_loeschen(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.ton_loeschen(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_loeschen_fehlgeschlagene(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.ton_loeschen_fehlgeschlagene(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_bleibt_bei_sales(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_sales_behaelt(text) FROM PUBLIC;

COMMIT;
