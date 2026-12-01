-- RUNBOOK: nach 101 (102 ist auf zwei Zweigen vergeben, cc/marketing-s9-versandstand und cc/werkbank-hf; 103 haengt
-- von keiner der beiden ab). Idempotent, eine Transaktion. Danach verify_103 ueber migration_probe (in ROLLBACK).
-- 103 ersetzt pult_marke_naechster(interval, text[]) (zuletzt 091) und _marke_aufraeumen(text) (zuletzt 066).
-- Ein Replay von 064, 066, 078, 086 oder 091 ueberschreibt sie wieder mit der alten Fassung (dann holte der
-- Marken-Faden auch Allgemein-Runden, und eine offene Allgemein-Runde bei ausgeschaltetem PC liefe nie ab) -
-- danach IMMER 103 erneut einspielen und verify_091 und verify_103 zusammen ueber migration_probe laufen lassen.
-- 103: Faden "Allgemein" des Marketing-Assistenten (Plan sales-marketing-auftraege, Stufe CM1, 01.12.2026).
--   Ein Faden, der weder an einen Entwurf noch an das Markenprofil gebunden ist: er liest Kampagnenplan, Reels,
--   Podcast-Folgen und Werkbank der gewaehlten Firma, antwortet und schlaegt vor - er aendert nichts.
--   Er ist eine weitere Art der bestehenden Marken-Auftraege (kein eigener Speicher daneben):
--   1) Art 'allgemein' in marken_auftraege_art_check.
--   2) pult_marke_naechster woertlich aus 091; neu nur:
--      - p_arten kennt 'allgemein' (eigener Faden im Chat-Arbeiter: arten=allgemein);
--      - ohne p_arten (Marken-Faden) gibt es weder 'wissen' noch 'allgemein';
--      - der Verlauf einer Allgemein-Runde sind die letzten 10 fertigen Allgemein-Runden der Firma (nie die des
--        Markenprofils und umgekehrt).
--   3) _marke_aufraeumen woertlich aus 066; neu nur: eine offene Allgemein-Runde endet wie eine offene Chat-Runde
--      nach 2 Minuten mit "Der Assistent läuft am PC und ist gerade aus" (sonst haelte sie den Platz der Firma
--      fest, solange der PC aus ist).
--   4) neu pult_marke_allgemein_anlegen(text, text, jsonb): wie pult_marke_anlegen (086), aber nur fuer aktive
--      Firmen (keine laufende Einrichtung) und mit art = 'allgemein'.
--   Es laeuft je Firma hoechstens eine Runde des Assistenten zugleich (Index marken_auftraege_ein_laufender aus
--   066 bleibt unveraendert): eine Allgemein-Runde und eine Marken-Runde derselben Firma warten aufeinander.
--   Vorschlaege am Profil gibt es aus einer Allgemein-Runde nie: pult_marke_vorschlag (066) nimmt nur
--   chat/bearbeitung an.
-- Sperrreihenfolge wie 064: mandanten -> marken_auftraege -> marken_vorschlaege.
-- Rechte: wie 060/064/066/078/086/091 - kein SECURITY DEFINER, kein SET search_path, keine eigenen GRANTs
-- (Default Privileges aus 003 gelten).
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) Arten
ALTER TABLE marketing.marken_auftraege DROP CONSTRAINT IF EXISTS marken_auftraege_art_check;
ALTER TABLE marketing.marken_auftraege ADD CONSTRAINT marken_auftraege_art_check
  CHECK (art IN ('chat','uebernehmen','bearbeitung','wissen','allgemein'));

-- 2) woertlich aus 091; neu nur: Art allgemein (Filter und Verlauf)
CREATE OR REPLACE FUNCTION marketing.pult_marke_naechster(p_frist interval, p_arten text[])
RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE a marketing.marken_auftraege; v_firma text; v_verlauf jsonb; v_vorschlag jsonb;
  v_einrichtung text; v_pflichtteil jsonb; v_stand jsonb;
BEGIN
  IF p_arten IS NOT NULL AND (cardinality(p_arten) = 0 OR EXISTS (
       SELECT 1 FROM unnest(p_arten) x
        WHERE x IS NULL OR x NOT IN ('chat','uebernehmen','bearbeitung','wissen','allgemein'))) THEN
    RAISE EXCEPTION 'Unbekannte Auftragsart'; END IF;
  PERFORM marketing._marke_aufraeumen(NULL);
  -- p_arten NULL = Marken-Faden (alles ausser wissen und allgemein), sonst genau die genannten Arten
  -- (Wissens-Faden: ARRAY['wissen'], Allgemein-Faden: ARRAY['allgemein']). Nie zwei Wissens-Laeufe derselben
  -- Firma zugleich.
  SELECT m.* INTO a FROM marketing.marken_auftraege m
   WHERE m.status = 'offen'
     AND (CASE WHEN p_arten IS NULL THEN m.art NOT IN ('wissen','allgemein') ELSE m.art = ANY (p_arten) END)
     AND NOT (m.art = 'wissen' AND EXISTS (SELECT 1 FROM marketing.marken_auftraege w
                                            WHERE w.mandant = m.mandant AND w.art = 'wissen'
                                              AND w.status = 'in_arbeit'))
   ORDER BY (m.art = 'wissen'), m.erstellt_am LIMIT 1 FOR UPDATE OF m SKIP LOCKED;
  IF NOT FOUND THEN RETURN NULL; END IF;
  SELECT name, einrichtung, pflichtteil, einrichtung_stand INTO v_firma, v_einrichtung, v_pflichtteil, v_stand
    FROM marketing.mandanten WHERE id = a.mandant;
  -- Verlauf: die letzten 10 fertigen Runden desselben Fadens der Firma, aelteste zuerst (Allgemein: nur
  -- Allgemein-Runden; sonst Chat- und Bearbeitungs-Runden wie bisher)
  SELECT coalesce(jsonb_agg(jsonb_build_object('nachricht', v.nachricht, 'antwort', v.antwort)
                            ORDER BY v.erstellt_am), '[]'::jsonb)
    INTO v_verlauf
    FROM (SELECT nachricht, antwort, erstellt_am FROM marketing.marken_auftraege
           WHERE mandant = a.mandant AND status = 'fertig'
             AND (CASE WHEN a.art = 'allgemein' THEN art = 'allgemein' ELSE art IN ('chat','bearbeitung') END)
           ORDER BY erstellt_am DESC LIMIT 10) v;
  IF a.art = 'uebernehmen' THEN
    SELECT jsonb_build_object('id', id, 'vorschlag', vorschlag) INTO v_vorschlag
      FROM marketing.marken_vorschlaege WHERE id = a.vorschlag;
  ELSIF a.art IN ('chat','bearbeitung') THEN
    SELECT jsonb_build_object('id', id, 'vorschlag', vorschlag) INTO v_vorschlag
      FROM marketing.marken_vorschlaege WHERE mandant = a.mandant AND status = 'offen';
  END IF;
  UPDATE marketing.marken_auftraege
     SET status = 'in_arbeit', versuche = versuche + 1, vergeben_bis = now() + p_frist, geaendert_am = now()
   WHERE id = a.id;
  RETURN jsonb_build_object('id', a.id, 'art', a.art, 'mandant', a.mandant, 'firma', v_firma,
           'nachricht', a.nachricht, 'kontext', a.kontext, 'verlauf', v_verlauf,
           'vorschlag', v_vorschlag, 'einrichtung', v_einrichtung, 'pflichtteil', v_pflichtteil)
         || CASE WHEN v_einrichtung = 'laeuft'
                 THEN jsonb_build_object('einrichtung_stand', v_stand)
                 ELSE '{}'::jsonb END;
END $$;

-- 3) woertlich aus 066; neu nur: 'allgemein' neben 'chat' und 'bearbeitung' beim Ablauf offener Runden
CREATE OR REPLACE FUNCTION marketing._marke_aufraeumen(p_mandant text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  -- 8) Erst die betroffenen Firmen sperren (nach id sortiert: zwei Aufraeumer verklemmen sich nie), dann die
  -- Auftraege. Haelt der Aufrufer die Firma schon (anlegen, bearbeiten, uebernehmen), aendert das nichts.
  PERFORM 1 FROM marketing.mandanten
   WHERE id IN (SELECT mandant FROM marketing.marken_auftraege
                 WHERE ((status = 'offen' AND art IN ('chat','bearbeitung','allgemein')
                         AND erstellt_am < now() - interval '2 minutes')
                        OR (status = 'in_arbeit' AND vergeben_bis < now()))
                   AND (p_mandant IS NULL OR mandant = p_mandant))
   ORDER BY id FOR NO KEY UPDATE;
  UPDATE marketing.marken_auftraege
     SET status = 'fehler', antwort = 'Der Assistent läuft am PC und ist gerade aus',
         vergeben_bis = NULL, geaendert_am = now()
   WHERE status = 'offen' AND art IN ('chat','bearbeitung','allgemein')
     AND erstellt_am < now() - interval '2 minutes'
     AND (p_mandant IS NULL OR mandant = p_mandant);
  -- Abgelaufene Vergabe: einmal neu, dann fehler. Ein Wissens-Lauf mit wartendem Nachfolger endet als ersetzt
  -- (sonst stuenden zwei wartende Laeufe derselben Firma -> marken_auftraege_ein_wissen).
  WITH tot AS (
    UPDATE marketing.marken_auftraege a
       SET status = CASE WHEN a.art = 'wissen' AND marketing._marke_wissen_wartet(a.mandant) THEN 'fertig'
                         WHEN a.versuche < 2 THEN 'offen' ELSE 'fehler' END,
           antwort = CASE WHEN a.art = 'wissen' AND marketing._marke_wissen_wartet(a.mandant)
                            THEN 'Ersetzt durch einen neueren Wissens-Lauf.'
                          WHEN a.versuche < 2 THEN a.antwort ELSE 'Der Assistent ist nicht fertig geworden' END,
           erstellt_am = CASE WHEN a.art = 'wissen' AND marketing._marke_wissen_wartet(a.mandant) THEN a.erstellt_am
                              WHEN a.versuche < 2 THEN now() ELSE a.erstellt_am END,
           vergeben_bis = NULL, geaendert_am = now()
     WHERE a.status = 'in_arbeit' AND a.vergeben_bis < now()
       AND (p_mandant IS NULL OR a.mandant = p_mandant)
    RETURNING a.art, a.status, a.vorschlag)
  UPDATE marketing.marken_vorschlaege v
     SET status = 'offen', entschieden_von = NULL, entschieden_am = NULL
    FROM tot
   WHERE tot.art = 'uebernehmen' AND tot.status = 'fehler' AND v.id = tot.vorschlag
     AND v.status = 'angenommen';
END $$;

-- 4) neu: eine Runde im Faden Allgemein (nur aktive Firmen; Pruefungen wie pult_marke_anlegen aus 086)
CREATE OR REPLACE FUNCTION marketing.pult_marke_allgemein_anlegen(
    p_mandant text, p_nachricht text, p_kontext jsonb) RETURNS uuid
LANGUAGE plpgsql AS $$
DECLARE v_id uuid;
BEGIN
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Firma'; END IF;
  IF length(btrim(coalesce(p_nachricht, ''))) = 0 THEN RAISE EXCEPTION 'Ohne Nachricht kein Auftrag'; END IF;
  IF length(p_nachricht) > 2000 THEN
    RAISE EXCEPTION 'Die Nachricht ist zu lang (hoechstens 2000 Zeichen)'; END IF;
  IF p_kontext IS NOT NULL AND jsonb_typeof(p_kontext) <> 'object' THEN
    RAISE EXCEPTION 'Kontext muss ein Objekt sein'; END IF;
  PERFORM marketing._marke_aufraeumen(p_mandant);
  IF EXISTS (SELECT 1 FROM marketing.marken_auftraege
              WHERE mandant = p_mandant AND status IN ('offen','in_arbeit') AND art <> 'wissen') THEN
    RAISE EXCEPTION 'Der Assistent arbeitet gerade'; END IF;
  INSERT INTO marketing.marken_auftraege (mandant, art, nachricht, kontext)
  VALUES (p_mandant, 'allgemein', btrim(p_nachricht), coalesce(p_kontext, '{}'::jsonb))
  RETURNING id INTO v_id;
  RETURN v_id;
END $$;

COMMIT;
