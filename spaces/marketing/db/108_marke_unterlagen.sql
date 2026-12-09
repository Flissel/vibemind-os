-- RUNBOOK: nach 107 (Reihenfolge 104, 105, 107, 108). Idempotent, eine Transaktion. Danach verify_108 (in ROLLBACK).
-- 108 braucht 107: die Loesch-Funktion unten (Teil 5) ist der Rumpf aus 107 plus die Unterlagen.
-- 108: Unterlagen der Marke (Dokumente und Bilder, die der Betreiber im Marken-Chat ablegt und dem Assistenten
-- mitgibt). Vertrag: db-vertrag-unterlagen.md (Ruling 09.12.).
--   1) Tabelle marketing.marken_unterlagen: je Marke hoechstens eine Zeile je Dateiname (UNIQUE), Liste je
--      Marke nach angelegt_am DESC (Index). CHECKs: Dateiname unt-<32 hex>.<pdf|docx|pptx|txt|md|png|jpg>,
--      art pdf/word/folien/text/bild, anzeigename 1..200 Zeichen ohne Steuerzeichen, groesse 1..10485760,
--      angelegt_von 1..200 Zeichen.
--   2) pult_unterlage_anlegen(mandant, dateiname, anzeigename, art, groesse, von) -> jsonb
--      {id, anzeigename, art, neu}. Nur aktive Marken oder Marken in Einrichtung (sonst "Diese Marke gibt es
--      nicht."). Gleicher Dateiname der Marke noch einmal: nichts aendern, die gespeicherte Zeile mit
--      neu = false zurueck (auch bei 50). Sonst hoechstens 50 je Marke. Werte, die einen CHECK verletzen
--      wuerden, lehnt die Funktion vorher mit einem deutschen Satz ab (nie ein Postgres-Satz mit
--      Constraint-Namen). von wird getrimmt gespeichert, nur Leerzeichen zaehlt als leer.
--   3) pult_unterlage_entfernen(mandant, id, von) -> boolean: true = geloescht, false = gab es (bei dieser
--      Marke) nicht. Nie ein Fehler, wiederholbar.
--   4) pult_unterlagen_geben(mandant, ids, nachricht) -> uuid: 1 bis 5 verschiedene Kennungen der Marke
--      (doppelte zaehlen einmal, Reihenfolge der ersten Nennung). Legt ueber pult_marke_anlegen (086) einen
--      Chat-Auftrag mit kontext {"anhaenge": [{"art": "bild"|"dokument", "name": <dateiname>, "titel"?: <text>}, ...]}
--      an - dessen Ablehnung geht unveraendert durch - und setzt danach gegeben_am = now() fuer genau diese Zeilen.
--      titel (Fix-Welle F2) = Anzeigename ohne Steuer- und Formatzeichen (Cc, Cf, U+2028/U+2029), Leerraum zu einem
--      Leerzeichen, aussen getrimmt, hoechstens 80 Zeichen; bleibt nichts, fehlt der Schluessel.
--      Alles in einer Transaktion: lehnt pult_marke_anlegen ab, bleibt gegeben_am unveraendert.
--   5) pult_mandant_loeschen: woertlich der Rumpf aus 107 (Sperren, Auftragsbuch schliessen, Video-Werkbank,
--      chat_bitten), dazu genau eins: die Unterlagen der Marke gehen vor der Marke mit (Zahl unter dem Schluessel
--      unterlagen). Die Funktion loescht im replica-Modus, dort greift kein Fremdschluessel - ohne diese Zeile
--      blieben die Unterlagen als Waisen stehen. Signatur, Sprache und Rechte wie 107 (kein REVOKE, kein GRANT).
--      Die Dateien der Unterlagen auf der Platte raeumt die API nach dem Loeschen weg (api/marke.marke_loeschen).
-- Sperren:
--   * anlegen: Marke FOR KEY SHARE (schwaechste Sperre; blockiert nur pult_mandant_loeschen, das FOR UPDATE
--     nimmt - so kann die Marke zwischen Pruefung und Einfuegen nicht verschwinden, und das Einfuegen scheitert
--     nie an einem englischen Fremdschluessel-Satz), danach je Marke
--     pg_advisory_xact_lock(hashtextextended('marken_unterlagen:' || mandant, 0)): gleichzeitige Aufrufe
--     derselben Marke laufen hintereinander, damit Grenze 50 und "gleicher Dateiname = gleiche Zeile" genau
--     gelten. Jede Anweisung sieht in READ COMMITTED (Standard der Pult-API) den Stand nach der Sperre.
--   * geben: Reihenfolge wie 064/086 - erst mandanten (FOR NO KEY UPDATE, dieselbe Sperre, die
--     pult_marke_anlegen nimmt), dann die Unterlagen-Zeilen (FOR NO KEY UPDATE, damit entfernen sie zwischen
--     Pruefung und gegeben_am nicht wegnehmen kann), dann marken_auftraege (in pult_marke_anlegen). Damit
--     verklemmt sich geben nie mit pult_mandant_loeschen (mandanten FOR UPDATE -> Kindzeilen).
--   * entfernen: nur die Zeilensperre des DELETE.
-- Ablehnungen: RAISE EXCEPTION ohne eigenen ERRCODE (P0001) wie 086/094/104; die Pult-API (_schreiben) gibt
-- jede ERROR:-Ablehnung als 422 mit dem Satz weiter.
-- Rechte: wie 105-109. Wer diese Funktionen aufruft, laeuft als Besitzer des Schemas (Pult-API ueber sync/_db).
--   Darum braucht keine Funktion ein GRANT, und die drei neuen sind mit REVOKE ... FROM PUBLIC bewusst fuer alle
--   anderen zu: Funktionen sind nach der Postgres-Vorgabe fuer PUBLIC ausfuehrbar, und die Rollen mit USAGE auf das
--   Schema sind selbst Mitglieder von PUBLIC. Die Datei verlaesst sich nicht auf Vorgabe-Rechte (ALTER DEFAULT
--   PRIVILEGES, wie 003 sie anlegt): die echte Datenbank hat fuer das Schema marketing keine. Kein SECURITY DEFINER,
--   kein SET search_path. Die Loesch-Funktion behaelt die Rechte wie in 107: kein REVOKE, kein GRANT.
-- Sperrfrist: lock_timeout 5 s wie 107/109. Das Anlegen des Fremdschluessels nimmt ShareRowExclusiveLock auf
--   marketing.mandanten; ohne Frist koennte 108 hinter einer liegengebliebenen Transaktion warten und alle Schreiber
--   der Marken hinter sich stauen. Laeuft die Frist ab, bricht 108 ganz ab und kann wiederholt werden.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) Tabelle
CREATE TABLE IF NOT EXISTS marketing.marken_unterlagen (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mandant      text NOT NULL REFERENCES marketing.mandanten(id),
    dateiname    text NOT NULL,
    anzeigename  text NOT NULL,
    art          text NOT NULL,
    groesse      integer NOT NULL,
    angelegt_am  timestamptz NOT NULL DEFAULT now(),
    angelegt_von text NOT NULL,
    gegeben_am   timestamptz NULL,
    CONSTRAINT marken_unterlagen_mandant_dateiname_key UNIQUE (mandant, dateiname)
);
ALTER TABLE marketing.marken_unterlagen DROP CONSTRAINT IF EXISTS marken_unterlagen_dateiname_check;
ALTER TABLE marketing.marken_unterlagen ADD CONSTRAINT marken_unterlagen_dateiname_check
  CHECK (dateiname ~ '^unt-[0-9a-f]{32}\.(pdf|docx|pptx|txt|md|png|jpg)$');
ALTER TABLE marketing.marken_unterlagen DROP CONSTRAINT IF EXISTS marken_unterlagen_art_check;
ALTER TABLE marketing.marken_unterlagen ADD CONSTRAINT marken_unterlagen_art_check
  CHECK (art IN ('pdf','word','folien','text','bild'));
ALTER TABLE marketing.marken_unterlagen DROP CONSTRAINT IF EXISTS marken_unterlagen_anzeigename_check;
ALTER TABLE marketing.marken_unterlagen ADD CONSTRAINT marken_unterlagen_anzeigename_check
  CHECK (char_length(anzeigename) BETWEEN 1 AND 200 AND anzeigename !~ '[\x01-\x1f\x7f]');
ALTER TABLE marketing.marken_unterlagen DROP CONSTRAINT IF EXISTS marken_unterlagen_groesse_check;
ALTER TABLE marketing.marken_unterlagen ADD CONSTRAINT marken_unterlagen_groesse_check
  CHECK (groesse BETWEEN 1 AND 10485760);
ALTER TABLE marketing.marken_unterlagen DROP CONSTRAINT IF EXISTS marken_unterlagen_angelegt_von_check;
ALTER TABLE marketing.marken_unterlagen ADD CONSTRAINT marken_unterlagen_angelegt_von_check
  CHECK (char_length(angelegt_von) BETWEEN 1 AND 200);
-- Liste je Marke, neueste zuerst (zaehlt auch die 50)
CREATE INDEX IF NOT EXISTS marken_unterlagen_mandant_idx
  ON marketing.marken_unterlagen (mandant, angelegt_am DESC);

-- 2) Anlegen
CREATE OR REPLACE FUNCTION marketing.pult_unterlage_anlegen(
    p_mandant text, p_dateiname text, p_anzeigename text, p_art text, p_groesse integer, p_von text)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE u marketing.marken_unterlagen;
BEGIN
  -- Marke sperren (KEY SHARE): pult_mandant_loeschen wartet, bis diese Transaktion fertig ist
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND (aktiv OR einrichtung = 'laeuft') FOR KEY SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Diese Marke gibt es nicht.'; END IF;
  -- Dieselben Regeln wie die CHECKs der Tabelle, NULL zaehlt als verletzt (NOT NULL)
  IF NOT coalesce(p_dateiname ~ '^unt-[0-9a-f]{32}\.(pdf|docx|pptx|txt|md|png|jpg)$', false)
     OR NOT coalesce(p_art IN ('pdf','word','folien','text','bild'), false)
     OR NOT coalesce(char_length(p_anzeigename) BETWEEN 1 AND 200, false)
     OR coalesce(p_anzeigename ~ '[\x01-\x1f\x7f]', true)
     OR NOT coalesce(p_groesse BETWEEN 1 AND 10485760, false)
     OR NOT coalesce(char_length(btrim(p_von)) BETWEEN 1 AND 200, false) THEN
    RAISE EXCEPTION 'Diese Unterlage lässt sich so nicht ablegen.';
  END IF;
  -- Je Marke hintereinander: Grenze und "gleicher Dateiname" gelten genau
  PERFORM pg_advisory_xact_lock(hashtextextended('marken_unterlagen:' || p_mandant, 0));
  SELECT * INTO u FROM marketing.marken_unterlagen WHERE mandant = p_mandant AND dateiname = p_dateiname;
  IF FOUND THEN
    RETURN jsonb_build_object('id', u.id, 'anzeigename', u.anzeigename, 'art', u.art, 'neu', false);
  END IF;
  IF (SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = p_mandant) >= 50 THEN
    RAISE EXCEPTION 'Diese Marke hat schon 50 Unterlagen. Bitte entferne zuerst eine, die du nicht mehr brauchst.';
  END IF;
  INSERT INTO marketing.marken_unterlagen (mandant, dateiname, anzeigename, art, groesse, angelegt_von)
  VALUES (p_mandant, p_dateiname, p_anzeigename, p_art, p_groesse, btrim(p_von))
  RETURNING * INTO u;
  RETURN jsonb_build_object('id', u.id, 'anzeigename', u.anzeigename, 'art', u.art, 'neu', true);
END $$;

-- 3) Entfernen
CREATE OR REPLACE FUNCTION marketing.pult_unterlage_entfernen(p_mandant text, p_id uuid, p_von text)
RETURNS boolean LANGUAGE plpgsql AS $$
BEGIN
  DELETE FROM marketing.marken_unterlagen WHERE id = p_id AND mandant = p_mandant;
  RETURN FOUND;
END $$;

-- 4) Dem Assistenten geben
CREATE OR REPLACE FUNCTION marketing.pult_unterlagen_geben(p_mandant text, p_ids uuid[], p_nachricht text)
RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE v_ids uuid[]; v_kontext jsonb; v_auftrag uuid; n int;
  -- titel je Anhang (Fix-Welle F2): Steuer- und Formatzeichen (Cc, Cf nach Unicode 15, U+2028/U+2029) fallen weg,
  -- Leerraum (Zs) wird ein Leerzeichen. Dieselben zwei Klassen stehen in api/marke.py (_TITEL_WEG, _TITEL_LEER).
  c_weg CONSTANT text := '[\u0001-\u001f\u007f-\u009f\u00ad\u0600-\u0605\u061c\u06dd\u070f\u0890-\u0891\u08e2'
    '\u180e\u200b-\u200f\u2028-\u202e\u2060-\u2064\u2066-\u206f\ufeff\ufff9-\ufffb\U000110bd\U000110cd'
    '\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0001\U000e0020-\U000e007f]';
  c_leer CONSTANT text := '[ \u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]+';
BEGIN
  -- verschiedene Kennungen in der Reihenfolge ihrer ersten Nennung
  SELECT array_agg(x ORDER BY erste) INTO v_ids
    FROM (SELECT x, min(i) AS erste FROM unnest(p_ids) WITH ORDINALITY AS t(x, i) GROUP BY x) d;
  IF coalesce(cardinality(v_ids), 0) NOT BETWEEN 1 AND 5 THEN
    RAISE EXCEPTION 'Wähle eine bis 5 Unterlagen aus.';
  END IF;
  -- Sperrreihenfolge wie 064/086: mandanten -> Kindzeilen -> marken_auftraege (in pult_marke_anlegen)
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant FOR NO KEY UPDATE;
  PERFORM 1 FROM marketing.marken_unterlagen WHERE mandant = p_mandant AND id = ANY (v_ids) FOR NO KEY UPDATE;
  SELECT count(*) INTO n FROM marketing.marken_unterlagen WHERE mandant = p_mandant AND id = ANY (v_ids);
  IF n <> cardinality(v_ids) THEN   -- auch eine NULL-Kennung zaehlt nie
    RAISE EXCEPTION 'Diese Unterlage gibt es bei dieser Marke nicht (mehr).';
  END IF;
  -- titel: der Anzeigename gesaeubert, aussen ohne Leerzeichen, hoechstens 80 Zeichen; leer -> kein Schluessel
  SELECT jsonb_build_object('anhaenge', jsonb_agg(
           jsonb_build_object('art', CASE WHEN u.art = 'bild' THEN 'bild' ELSE 'dokument' END,
                              'name', u.dateiname)
           || CASE WHEN t.titel <> '' THEN jsonb_build_object('titel', t.titel) ELSE '{}'::jsonb END
           ORDER BY k.i))
    INTO v_kontext
    FROM unnest(v_ids) WITH ORDINALITY AS k(id, i)
    JOIN marketing.marken_unterlagen u ON u.id = k.id AND u.mandant = p_mandant
    CROSS JOIN LATERAL (SELECT btrim(left(btrim(regexp_replace(regexp_replace(u.anzeigename, c_weg, '', 'g'),
                                                               c_leer, ' ', 'g'), ' '), 80), ' ') AS titel) t;
  -- Ablehnung (unbekannte/inaktive Firma, Assistent arbeitet, Nachricht ...) geht unveraendert durch
  v_auftrag := marketing.pult_marke_anlegen(p_mandant, p_nachricht, v_kontext);
  UPDATE marketing.marken_unterlagen SET gegeben_am = now() WHERE mandant = p_mandant AND id = ANY (v_ids);
  RETURN v_auftrag;
END $$;

-- Rechte: die drei neuen Funktionen bewusst zu fuer PUBLIC. Kein GRANT noetig, denn die Aufrufer laufen als
-- Besitzer (ueber sync/_db); auf Vorgabe-Rechte wird nicht gebaut (die echte Datenbank hat fuer marketing keine).
REVOKE ALL ON FUNCTION marketing.pult_unterlage_anlegen(text, text, text, text, integer, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.pult_unterlage_entfernen(text, uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.pult_unterlagen_geben(text, uuid[], text) FROM PUBLIC;

-- 5) Marke loeschen: Rumpf aus 107 woertlich, dazu gehen die Unterlagen der Marke vor der Marke mit. Rechte wie
--    107 (kein REVOKE, kein GRANT).
CREATE OR REPLACE FUNCTION marketing.pult_mandant_loeschen(p_mandant text, p_bestaetigung text, p_von text)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  m marketing.mandanten;
  n jsonb := '{}'::jsonb;
  k int;
BEGIN
  IF length(btrim(coalesce(p_von, ''))) = 0 THEN RAISE EXCEPTION 'Ohne Namen kein Loeschen'; END IF;
  IF p_bestaetigung IS DISTINCT FROM p_mandant THEN
    RAISE EXCEPTION 'Bestaetigung stimmt nicht - die Kennung der Marke woertlich eingeben';
  END IF;
  SELECT * INTO m FROM marketing.mandanten WHERE id = p_mandant FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte Firma'; END IF;
  IF coalesce(cardinality(m.verteiler), 0) > 0 THEN
    RAISE EXCEPTION 'Marke versendet ueber einen Laden (Verteiler %) - erst den Verteiler leeren', m.verteiler;
  END IF;
  -- Auftragszeilen sperren, bevor geprueft wird: naechster/video_naechster ueberspringen sie dann (SKIP LOCKED)
  PERFORM 1 FROM auftrag.auftraege WHERE mandant = p_mandant AND an = 'marketing'
     AND stand IN ('offen', 'in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe') FOR UPDATE;
  -- Offene Bitten sperren, bevor geprueft wird: chat_bitte_naechster ueberspringt sie dann (SKIP LOCKED)
  -- Wartende brauchen keine Sperre: offen wird eine Bitte nur in chat_bitte_anlegen, _chat_bitten_nachruecken und
  -- _chat_bitten_aufraeumen, jeder Weg sperrt vorher die Firma, und die ist hier bis zum Ende gesperrt (FOR UPDATE).
  PERFORM 1 FROM marketing.chat_bitten WHERE mandant = p_mandant AND status = 'offen' FOR UPDATE;
  IF EXISTS (SELECT 1 FROM marketing.bild_auftraege b JOIN marketing.inhalte i ON i.id = b.inhalt
              WHERE i.mandant = p_mandant AND b.status = 'in_arbeit')
     OR EXISTS (SELECT 1 FROM marketing.chat_auftraege c JOIN marketing.inhalte i ON i.id = c.inhalt
              WHERE i.mandant = p_mandant AND c.status = 'in_arbeit')
     OR EXISTS (SELECT 1 FROM marketing.ton_auftraege WHERE mandant = p_mandant AND status = 'in_arbeit')
     OR EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE mandant = p_mandant AND status IN ('in_arbeit', 'bilder_laufen'))
     OR EXISTS (SELECT 1 FROM marketing.marken_auftraege WHERE mandant = p_mandant AND status = 'in_arbeit')
     OR EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE mandant = p_mandant AND status = 'in_arbeit')
     OR EXISTS (SELECT 1 FROM marketing.video_szenen s JOIN marketing.video_werke w ON w.auftrag = s.auftrag
              WHERE w.mandant = p_mandant AND s.vergeben_bis > now())
     OR EXISTS (SELECT 1 FROM marketing.video_hf_clips h JOIN marketing.video_werke w ON w.auftrag = h.auftrag
              WHERE w.mandant = p_mandant AND (h.vergeben_bis > now() OR h.stand = 'bestellt'))
     OR EXISTS (SELECT 1 FROM auftrag.auftraege WHERE mandant = p_mandant AND an = 'marketing'
              AND stand = 'in_arbeit' AND vergeben_bis > now()) THEN
    RAISE EXCEPTION 'Ein Auftrag dieser Marke laeuft gerade - danach erneut versuchen';
  END IF;

  -- Nicht abgeschlossene Auftraege der Marke an Marketing schliessen (nicht loeschen), noch vor dem replica-Modus
  UPDATE auftrag.auftraege
     SET stand = 'fehler', fehler = 'Marke geloescht', vergeben_bis = NULL, geaendert = now(),
         verlauf = array_append(verlauf, jsonb_build_object('stand', 'fehler', 'zeit', now(),
                                                            'fehler', 'Marke geloescht'))
   WHERE mandant = p_mandant AND an = 'marketing'
     AND stand IN ('offen', 'in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe');
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('auftraege_geschlossen', k);

  PERFORM set_config('session_replication_role', 'replica', true);

  DELETE FROM marketing.seite_mailfassungen s USING marketing.inhalte i
   WHERE s.inhalt = i.id AND i.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('seite_mailfassungen', k);
  DELETE FROM marketing.inhalt_fassungen f USING marketing.inhalte i
   WHERE f.inhalt = i.id AND i.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('inhalt_fassungen', k);
  DELETE FROM marketing.rueckmeldungen r USING marketing.inhalte i
   WHERE r.inhalt = i.id AND i.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('rueckmeldungen', k);
  DELETE FROM marketing.bild_auftraege b USING marketing.inhalte i
   WHERE b.inhalt = i.id AND i.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('bild_auftraege', k);
  DELETE FROM marketing.chat_auftraege c USING marketing.inhalte i
   WHERE c.inhalt = i.id AND i.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('chat_auftraege', k);
  DELETE FROM marketing.kampagnen_plan WHERE mandant = p_mandant
     OR inhalt IN (SELECT id FROM marketing.inhalte WHERE mandant = p_mandant);
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('kampagnen_plan', k);
  DELETE FROM marketing.kampagnen WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('kampagnen', k);
  DELETE FROM marketing.inhalte WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('inhalte', k);

  DELETE FROM marketing.layout_fassungen f USING marketing.layout_vorlagen l
   WHERE f.layout = l.name AND l.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('layout_fassungen', k);
  DELETE FROM marketing.layout_vorlagen WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('layout_vorlagen', k);
  DELETE FROM marketing.newsletter_vorlagen_fassungen f USING marketing.newsletter_vorlagen v
   WHERE f.vorlage = v.name AND v.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('newsletter_vorlagen_fassungen', k);
  DELETE FROM marketing.newsletter_vorlagen WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('newsletter_vorlagen', k);

  DELETE FROM marketing.marken_vorschlaege WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('marken_vorschlaege', k);
  DELETE FROM marketing.marken_auftraege WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('marken_auftraege', k);
  DELETE FROM marketing.marken_spiegel WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('marken_spiegel', k);

  DELETE FROM marketing.ton_auftraege WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('ton_auftraege', k);
  DELETE FROM marketing.reel_bilder r USING marketing.video_auftraege v
   WHERE r.video_auftrag = v.id AND v.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('reel_bilder', k);
  UPDATE marketing.video_auftraege SET vorgaenger = NULL
   WHERE vorgaenger IN (SELECT id FROM marketing.video_auftraege WHERE mandant = p_mandant)
     AND mandant IS DISTINCT FROM p_mandant;
  DELETE FROM marketing.video_auftraege WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('video_auftraege', k);
  DELETE FROM marketing.medien_mandant WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('medien_mandant', k);

  -- Video-Werkbank (099, 102), Kinder vor Eltern; die Zeilen im Auftragsbuch bleiben
  DELETE FROM marketing.video_hf_clips h USING marketing.video_werke w
   WHERE h.auftrag = w.auftrag AND w.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('video_hf_clips', k);
  DELETE FROM marketing.video_vorschlaege v USING marketing.video_werke w
   WHERE v.auftrag = w.auftrag AND w.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('video_vorschlaege', k);
  DELETE FROM marketing.video_szenen s USING marketing.video_werke w
   WHERE s.auftrag = w.auftrag AND w.mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('video_szenen', k);
  DELETE FROM marketing.video_werke WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('video_werke', k);

  -- Bitten des gemeinsamen Chats (107)
  DELETE FROM marketing.chat_bitten WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('chat_bitten', k);

  -- Unterlagen der Marke (108)
  DELETE FROM marketing.marken_unterlagen WHERE mandant = p_mandant;
  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('unterlagen', k);

  DELETE FROM marketing.mandanten WHERE id = p_mandant;
  PERFORM set_config('session_replication_role', 'origin', true);
  RETURN n || jsonb_build_object('mandant', p_mandant, 'von', p_von);
END $$;

COMMIT;
