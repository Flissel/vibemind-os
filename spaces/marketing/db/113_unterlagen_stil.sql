-- RUNBOOK: nach 110 (Reihenfolge 104, 105, 107, 108, 110, 113); unabhaengig von 112.
-- Idempotent, eine Transaktion. Danach verify_113 (klammert sich selbst in BEGIN ... ROLLBACK; ueber
-- scripts/migration_probe zusammen mit 113 in einer Transaktion mit ROLLBACK).
-- 113: Kaestchen je Unterlage und Stilprofil der Marke (Spec 2026-12-10-unterlagen-stilvorlage-design, 6.1/6.2).
-- 113 fasst nur marketing.marken_unterlagen und marketing.marken_spiegel an, aendert keine bestehende Funktion
-- (pult_mandant_loeschen, pult_unterlagen_geben, pult_marke_anlegen bleiben wie sie sind) und keinen bestehenden
-- CHECK. Darum darf sie vor oder nach 112 laufen, und keine fruehere Migration muss danach erneut eingespielt werden.
--   1) marken_unterlagen: zwecke text[] (die gesetzten Kaestchen, nur die acht Werte unten), zwecke_von text
--      ('' = noch niemand, 'assistent' = Vorschlag des Lese-Laufs, 'betreiber' = vom Betreiber umgehakt),
--      frage text (Rueckfrage des Assistenten an genau diese Unterlage, 1..200 Zeichen oder NULL).
--   2) marken_spiegel: stil jsonb (Kurzfassung des Stilprofils fuer die Markenseite, ein Objekt oder NULL),
--      stil_aktiv boolean (Marken-Schalter "Unterlagen als Stilvorlage fuer Videos", Standard an).
--      Die neuen Spalten haben Vorgaben: bestehende Zeilen bekommen '{}', '', NULL, NULL, true.
--   3) pult_unterlage_zwecke(mandant, id, zwecke, von) -> boolean: der Betreiber hakt um. Setzt zwecke (doppelte
--      einmal, Reihenfolge der Kaestchen unten), zwecke_von = 'betreiber' und frage = NULL (die Rueckfrage ist mit
--      dem Umhaken beantwortet). Reihenfolge der Pruefungen: erst die Eingabe (ein Wert ausserhalb der acht oder
--      NULL -> 'Unbekanntes Kästchen.'), dann die Zeile (gehoert sie nicht dieser Marke -> false, nichts geaendert),
--      dann 'Avatar geht nur bei Bildern.' bei avatar und art <> 'bild'. zwecke NULL zaehlt wie leer. von wird nur
--      der Form halber angenommen (wie pult_unterlage_entfernen) und nicht gespeichert.
--   4) pult_stil_aktiv(mandant, aktiv) -> boolean: Upsert in marken_spiegel, setzt nur stil_aktiv. false bei
--      unbekannter Marke (keine Zeile in mandanten), dann wird nichts angelegt. aktiv NULL -> Ablehnung.
--   5) pult_marke_stil_melden(mandant, stil, zwecke) -> integer: der PC meldet nach dem Lese-Lauf. Setzt
--      marken_spiegel.stil = stil (Upsert; stil_aktiv bleibt, wie es ist; NULL leert). zwecke ist eine Liste
--      [{"dateiname": text, "zwecke": [text], "frage": text}]. Fuer jede Unterlage DIESER Marke mit diesem Dateinamen
--      und zwecke_von <> 'betreiber': zwecke = die gueltigen Werte (avatar nur bei art = 'bild'; doppelte einmal,
--      Reihenfolge der Kaestchen), zwecke_von = 'assistent', frage = getrimmt (Leerzeichen, Tab, CR, LF wie 110),
--      leer oder kein Text -> NULL, ueber 200 Zeichen auf 200 gekuerzt. Rueckgabe: Zahl der geaenderten Zeilen.
--      Ungueltiges in zwecke wird weggelassen, nicht abgelehnt (Spec 6.2: "Ungueltiges wird weggelassen und nicht
--      geraten"): Eintraege ohne Objekt oder ohne Text-Dateiname fallen weg, zwecke ohne Liste zaehlt wie leer,
--      zwecke selbst ohne Liste wie eine leere Liste. Nennt die Liste denselben Dateinamen mehrmals, gilt der erste.
--      Abgelehnt wird nur: unbekannte Marke ('Diese Marke gibt es nicht.' wie 108) und ein stil, der kein Objekt
--      ist ('Das Stilprofil muss ein Objekt sein.', statt des Postgres-Satzes mit dem Namen des CHECKs).
-- Die acht Kaestchen (Reihenfolge = Anzeige): folien, design, bilder, ton, hooks, inhalt, avatar, stimme. Sie stehen
--   woertlich im CHECK und in beiden schreibenden Funktionen (test_migration_113 prueft die Gleichheit).
-- Sperren:
--   * umhaken: nur die Zeilensperre der Unterlage (FOR NO KEY UPDATE zwischen Lesen von art und UPDATE). Haelt keine
--     Sperre auf mandanten: pult_mandant_loeschen (mandanten FOR UPDATE -> Kindzeilen) wartet hoechstens auf diese
--     eine Zeile, ein Kreis entsteht nicht.
--   * schalter und melden: erst mandanten FOR NO KEY UPDATE (wie die Spiegel-Schreiber aus 064/066), dann
--     marken_spiegel, dann (melden) die Unterlagen - dieselbe Reihenfolge wie 064/086/108 (mandanten -> Kindzeilen).
--   * umhaken gegen melden: das UPDATE in melden prueft zwecke_von <> 'betreiber' in READ COMMITTED an der neuesten
--     Fassung der Zeile neu. Hat der Betreiber zuerst umgehakt, laesst melden die Zeile aus; kam melden zuerst,
--     ueberschreibt das Umhaken danach den Vorschlag. Beides ist richtig.
-- Ablehnungen: RAISE EXCEPTION ohne eigenen ERRCODE (P0001) wie 108/110; die Pult-API gibt sie als 422 weiter.
-- Rechte: wie 108/110. Die drei neuen Funktionen mit REVOKE ... FROM PUBLIC zu, kein GRANT (die Aufrufer laufen als
--   Besitzer des Schemas ueber sync/_db), kein SECURITY DEFINER, kein SET search_path.
-- Constraints: je CHECK ein DO-Block, der ihn nur anlegt, wenn es den Namen an der Tabelle noch nicht gibt (kein
--   DROP, wiederholbar).
-- Sperrfrist: lock_timeout 5 s wie 107-110. ADD COLUMN und ADD CONSTRAINT nehmen AccessExclusiveLock auf beide
--   Tabellen; laeuft die Frist ab, bricht 113 ganz ab und kann wiederholt werden.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) Kaestchen je Unterlage
ALTER TABLE marketing.marken_unterlagen ADD COLUMN IF NOT EXISTS zwecke text[] NOT NULL DEFAULT '{}';
ALTER TABLE marketing.marken_unterlagen ADD COLUMN IF NOT EXISTS zwecke_von text NOT NULL DEFAULT '';
ALTER TABLE marketing.marken_unterlagen ADD COLUMN IF NOT EXISTS frage text;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'marketing.marken_unterlagen'::regclass
                  AND conname = 'marken_unterlagen_zwecke_check') THEN
    ALTER TABLE marketing.marken_unterlagen ADD CONSTRAINT marken_unterlagen_zwecke_check
      CHECK (zwecke <@ ARRAY['folien','design','bilder','ton','hooks','inhalt','avatar','stimme']::text[]);
  END IF;
END $$;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'marketing.marken_unterlagen'::regclass
                  AND conname = 'marken_unterlagen_zwecke_von_check') THEN
    ALTER TABLE marketing.marken_unterlagen ADD CONSTRAINT marken_unterlagen_zwecke_von_check
      CHECK (zwecke_von IN ('', 'assistent', 'betreiber'));
  END IF;
END $$;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'marketing.marken_unterlagen'::regclass
                  AND conname = 'marken_unterlagen_frage_check') THEN
    ALTER TABLE marketing.marken_unterlagen ADD CONSTRAINT marken_unterlagen_frage_check
      CHECK (frage IS NULL OR char_length(frage) BETWEEN 1 AND 200);
  END IF;
END $$;

-- 2) Stilprofil und Schalter der Marke
ALTER TABLE marketing.marken_spiegel ADD COLUMN IF NOT EXISTS stil jsonb;
ALTER TABLE marketing.marken_spiegel ADD COLUMN IF NOT EXISTS stil_aktiv boolean NOT NULL DEFAULT true;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'marketing.marken_spiegel'::regclass
                  AND conname = 'marken_spiegel_stil_check') THEN
    ALTER TABLE marketing.marken_spiegel ADD CONSTRAINT marken_spiegel_stil_check
      CHECK (stil IS NULL OR jsonb_typeof(stil) = 'object');
  END IF;
END $$;

-- 3) Umhaken durch den Betreiber
CREATE OR REPLACE FUNCTION marketing.pult_unterlage_zwecke(p_mandant text, p_id uuid, p_zwecke text[], p_von text)
RETURNS boolean LANGUAGE plpgsql AS $$
DECLARE
  c_zwecke CONSTANT text[] := ARRAY['folien','design','bilder','ton','hooks','inhalt','avatar','stimme'];
  v_art text;
  v_zwecke text[];
BEGIN
  -- erst die Eingabe: jeder Wert eines der acht Kaestchen (NULL nie)
  IF EXISTS (SELECT 1 FROM unnest(p_zwecke) z WHERE z IS NULL OR NOT (z = ANY (c_zwecke))) THEN
    RAISE EXCEPTION 'Unbekanntes Kästchen.';
  END IF;
  -- dann die Zeile: nur eine Unterlage dieser Marke
  SELECT art INTO v_art FROM marketing.marken_unterlagen WHERE id = p_id AND mandant = p_mandant FOR NO KEY UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;
  IF 'avatar' = ANY (p_zwecke) AND v_art <> 'bild' THEN
    RAISE EXCEPTION 'Avatar geht nur bei Bildern.';
  END IF;
  -- doppelte einmal, Reihenfolge der Kaestchen
  SELECT coalesce(array_agg(z ORDER BY array_position(c_zwecke, z)), '{}') INTO v_zwecke
    FROM (SELECT DISTINCT z FROM unnest(p_zwecke) z) d;
  UPDATE marketing.marken_unterlagen
     SET zwecke = v_zwecke, zwecke_von = 'betreiber', frage = NULL
   WHERE id = p_id AND mandant = p_mandant;
  RETURN true;
END $$;

-- 4) Marken-Schalter
CREATE OR REPLACE FUNCTION marketing.pult_stil_aktiv(p_mandant text, p_aktiv boolean)
RETURNS boolean LANGUAGE plpgsql AS $$
BEGIN
  IF p_aktiv IS NULL THEN RAISE EXCEPTION 'Der Schalter braucht an oder aus.'; END IF;
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant FOR NO KEY UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;
  INSERT INTO marketing.marken_spiegel (mandant, stil_aktiv) VALUES (p_mandant, p_aktiv)
  ON CONFLICT (mandant) DO UPDATE SET stil_aktiv = EXCLUDED.stil_aktiv;
  RETURN true;
END $$;

-- 5) Meldung des PCs nach dem Lese-Lauf
CREATE OR REPLACE FUNCTION marketing.pult_marke_stil_melden(p_mandant text, p_stil jsonb, p_zwecke jsonb)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
  c_zwecke CONSTANT text[] := ARRAY['folien','design','bilder','ton','hooks','inhalt','avatar','stimme'];
  c_leer CONSTANT text := E' \t\r\n';
  n integer;
BEGIN
  IF p_stil IS NOT NULL AND jsonb_typeof(p_stil) <> 'object' THEN
    RAISE EXCEPTION 'Das Stilprofil muss ein Objekt sein.';
  END IF;
  -- Sperrreihenfolge wie 064/086/108: mandanten -> marken_spiegel -> marken_unterlagen
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Diese Marke gibt es nicht.'; END IF;
  -- nur stil, der Schalter bleibt
  INSERT INTO marketing.marken_spiegel (mandant, stil) VALUES (p_mandant, p_stil)
  ON CONFLICT (mandant) DO UPDATE SET stil = EXCLUDED.stil;
  -- Vorschlaege: je Dateiname der erste Eintrag; nie fuer Zeilen, die der Betreiber umgehakt hat
  WITH eintraege AS (
    SELECT DISTINCT ON (e->>'dateiname') e->>'dateiname' AS dateiname, e->'zwecke' AS zwecke, e->'frage' AS frage
      FROM jsonb_array_elements(CASE WHEN jsonb_typeof(p_zwecke) = 'array' THEN p_zwecke ELSE '[]'::jsonb END)
           WITH ORDINALITY AS t(e, i)
     WHERE jsonb_typeof(e) = 'object' AND jsonb_typeof(e->'dateiname') = 'string'
     ORDER BY e->>'dateiname', i
  )
  UPDATE marketing.marken_unterlagen u
     SET zwecke = (SELECT coalesce(array_agg(z ORDER BY array_position(c_zwecke, z)), '{}')
                     FROM (SELECT DISTINCT w.z
                             FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof(e.zwecke) = 'array'
                                                                 THEN e.zwecke ELSE '[]'::jsonb END) AS w(z)
                            WHERE w.z = ANY (c_zwecke) AND (w.z <> 'avatar' OR u.art = 'bild')) d),
         zwecke_von = 'assistent',
         frage = CASE WHEN jsonb_typeof(e.frage) = 'string'
                      THEN nullif(btrim(left(btrim(e.frage #>> '{}', c_leer), 200), c_leer), '') END
    FROM eintraege e
   WHERE u.mandant = p_mandant AND u.dateiname = e.dateiname AND u.zwecke_von <> 'betreiber';
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$;

-- Rechte: die drei neuen Funktionen bewusst zu fuer PUBLIC (wie 108/110). Kein GRANT noetig.
REVOKE ALL ON FUNCTION marketing.pult_unterlage_zwecke(text, uuid, text[], text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.pult_stil_aktiv(text, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.pult_marke_stil_melden(text, jsonb, jsonb) FROM PUBLIC;

COMMIT;
