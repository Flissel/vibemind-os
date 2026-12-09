-- RUNBOOK: nach 109. Idempotent, eine Transaktion. Danach verify_110 (in ROLLBACK).
-- 094, 095, 104, 107 und 108 nie erneut einspielen ohne danach 110.
--   (094, 095, 104, 107 und 108 schreiben pult_mandant_loeschen neu, 107 auch _chat_bitten_aufraeumen: ohne 110
--   danach blieben die Merkzettel einer geloeschten Firma als Waisen stehen, und eine unterbrochene Bitte, die schon
--   etwas angelegt hat, liefe noch einmal.)
-- 110: Merkzettel je Firma und Schreibanmeldung der Chat-Bitten (Plan Marketing-Projektleiter Stufe 2, Task 3).
--   1) marketing.chat_merkzettel: kurze Saetze, die der Chat ueber eine Firma wissen soll. stand 'vorschlag' (vom
--      Assistenten vorgeschlagen, wartet auf den Betreiber) oder 'gilt'. Text 1 bis 300 Zeichen, hoechstens 50
--      Eintraege je Firma (Vorschlaege und geltende zusammen). bitte = die Bitte, aus der ein Vorschlag kam (ohne
--      Fremdschluessel: die Bitte darf vor dem Eintrag verschwinden). Index (mandant, stand).
--   2) chat_bitten.geschrieben: die Bitte hat schon etwas angelegt (chat_bitte_schreibt vor jedem Schreiben des
--      Werkzeug-Servers, chat_merkzettel_vorschlagen bei einer neuen Zeile). Laeuft ihre Vergabe danach ab, wird
--      sie nicht neu vergeben (ein zweiter Lauf legte dasselbe noch einmal an), sondern endet als fehler mit dem Satz
--      "Unterbrochen, ..." (Regel in 7).
--   3) chat_bitte_schreibt(id): erst die Firma, dann die Bitte sperren; wirft, wenn die Bitte fehlt, nicht in Arbeit
--      ist, gestoppt wurde oder ihre Vergabe abgelaufen ist; sonst geschrieben = true.
--   4) chat_merkzettel_vorschlagen(bitte, text) -> id: Firma aus der Bitte, Firma und Bitte gesperrt wie 3), dieselben
--      Pruefungen wie 3), Laenge nach dem Trimmen, gleicher Text der Firma (getrimmt, gleich welcher Stand) => dessen id
--      ohne neue Zeile (auch bei 50, ohne Anmeldung), sonst Grenze 50; eine neue Zeile ('vorschlag') meldet die Bitte
--      als geschrieben an wie 3): ein zweiter Lauf nach abgelaufener Vergabe legt keinen zweiten, anders formulierten
--      Vorschlag an.
--   5) Pult: anlegen (stand 'gilt', Grenze 50), annehmen (nur vorschlag -> gilt), verwerfen (loescht nur einen
--      Vorschlag), aendern (Text, Stand bleibt), loeschen (jeder Stand). Jede sperrt die aktive Firma und wirft bei
--      einer Zeile, die fehlt oder einer anderen Firma gehoert. Texte werden getrimmt gespeichert.
--   Trimmen heisst ueberall btrim(p_text, E' \t\r\n'): Leerzeichen, Tab, CR und LF wie .strip() der Seite (ein
--      Eintrag nur aus Umbruechen ist leer, "x\n" und "x" sind derselbe Text).
--   6) chat_merkzettel_lesen(mandant) -> {"gilt": [...], "vorschlaege": [...]}, je {id, text, erstellt_am}, nach
--      erstellt_am. Nur lesen, keine Sperre, nur die Zeilen dieser Firma.
--   7) _chat_bitten_aufraeumen: Rumpf aus 107 plus eine Regel vor der Behandlung abgelaufener Vergaben: in Arbeit,
--      abgelaufen, geschrieben und ohne Stopp => fehler "Unterbrochen, ...". Mit Stopp gilt 107 ("Gestoppt"), ohne
--      geschrieben gilt 107 unveraendert. Gleiche Signatur wie 107.
--   8) pult_mandant_loeschen: Rumpf aus 108 woertlich plus das Loeschen der Merkzettel direkt vor der Firma (im
--      replica-Modus greift kein Fremdschluessel). Ohne eigenen Zaehler: die Antwort behaelt genau die Schluessel aus
--      108 (verify_108 prueft sie). Der Merkzettel sperrt das Loeschen nicht.
-- Sperrreihenfolge wie 107: mandanten -> chat_bitten -> chat_merkzettel. Jede neue Funktion, die schreibt, haelt
--   zuerst die Firma (FOR NO KEY UPDATE); die Grenze 50 und "gleicher Text" zaehlen darum ohne Wettlauf.
-- Ablehnungen: RAISE EXCEPTION ohne eigenen ERRCODE (P0001) wie 107/108. Die Pult-API sieht nur den Satz, die Klasse
--   steht vorn: "Bitte ist ..." = die Bitte darf nicht (mehr) schreiben (gestoppt, abgelaufen, nicht in Arbeit,
--   fehlt), "Merkzettel: ..." = Laenge oder Grenze, "Unbekannte oder inaktive Firma" und "Unbekannter
--   Merkzettel-Eintrag" = nicht da, "Nur ein Vorschlag ..." = der Stand passt nicht.
-- Rechte: wie 107/108. Die Aufrufer laufen als Besitzer des Schemas (ueber sync/_db); jede neue oder ersetzte Funktion
--   ist mit REVOKE ... FROM PUBLIC fuer alle anderen zu. Kein GRANT, kein SECURITY DEFINER. Die Loesch-Funktion behaelt
--   die Rechte wie in 107/108: kein REVOKE, kein GRANT.
-- Sperrfrist: lock_timeout 5 s wie 107/108/109 (Fremdschluessel und ADD COLUMN sperren Tabellen kurz); laeuft sie ab,
--   bricht 110 ganz ab und kann wiederholt werden.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) Tabelle, Index, Spalte
CREATE TABLE IF NOT EXISTS marketing.chat_merkzettel (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mandant      text NOT NULL REFERENCES marketing.mandanten(id),
    text         text NOT NULL CHECK (char_length(text) BETWEEN 1 AND 300),
    stand        text NOT NULL CHECK (stand IN ('vorschlag','gilt')),
    bitte        uuid NULL,
    erstellt_am  timestamptz NOT NULL DEFAULT now(),
    geaendert_am timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS chat_merkzettel_mandant_stand_idx
  ON marketing.chat_merkzettel (mandant, stand);
ALTER TABLE marketing.chat_bitten
  ADD COLUMN IF NOT EXISTS geschrieben boolean NOT NULL DEFAULT false;

-- 2) Schreibanmeldung: vor jedem Schreiben des Werkzeug-Servers. Setzt auch geaendert_am (Lebenszeichen des PCs wie
--    weiter und angelegt).
CREATE OR REPLACE FUNCTION marketing.chat_bitte_schreibt(p_id uuid) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE b marketing.chat_bitten; v_mandant text;
BEGIN
  SELECT mandant INTO v_mandant FROM marketing.chat_bitten WHERE id = p_id;
  IF NOT FOUND THEN RAISE EXCEPTION 'Bitte ist nicht (mehr) in Arbeit'; END IF;
  PERFORM 1 FROM marketing.mandanten WHERE id = v_mandant FOR NO KEY UPDATE;
  SELECT * INTO b FROM marketing.chat_bitten WHERE id = p_id FOR UPDATE;
  -- zwischen Lesen und Sperre kann die Zeile mit ihrer Firma geloescht worden sein
  IF NOT FOUND OR b.status IS DISTINCT FROM 'in_arbeit' OR b.vergeben_bis IS NULL
     OR b.vergeben_bis < now() THEN RAISE EXCEPTION 'Bitte ist nicht (mehr) in Arbeit'; END IF;
  IF b.stopp IS NOT NULL THEN RAISE EXCEPTION 'Bitte ist gestoppt'; END IF;
  UPDATE marketing.chat_bitten SET geschrieben = true, geaendert_am = now() WHERE id = b.id;
END $$;

-- 3) Vorschlag des Assistenten fuer den Merkzettel seiner Firma (die Firma kommt nur aus der Bitte)
CREATE OR REPLACE FUNCTION marketing.chat_merkzettel_vorschlagen(p_bitte uuid, p_text text) RETURNS uuid
LANGUAGE plpgsql AS $$
DECLARE b marketing.chat_bitten; v_mandant text; v_text text := btrim(p_text, E' \t\r\n'); v_id uuid;
BEGIN
  SELECT mandant INTO v_mandant FROM marketing.chat_bitten WHERE id = p_bitte;
  IF NOT FOUND THEN RAISE EXCEPTION 'Bitte ist nicht (mehr) in Arbeit'; END IF;
  -- erst die Firma (zaehlt die Grenze ohne Wettlauf), dann die Bitte
  PERFORM 1 FROM marketing.mandanten WHERE id = v_mandant FOR NO KEY UPDATE;
  SELECT * INTO b FROM marketing.chat_bitten WHERE id = p_bitte FOR UPDATE;
  -- dieselben Pruefungen wie chat_bitte_schreibt
  IF NOT FOUND OR b.status IS DISTINCT FROM 'in_arbeit' OR b.vergeben_bis IS NULL
     OR b.vergeben_bis < now() THEN RAISE EXCEPTION 'Bitte ist nicht (mehr) in Arbeit'; END IF;
  IF b.stopp IS NOT NULL THEN RAISE EXCEPTION 'Bitte ist gestoppt'; END IF;
  IF NOT coalesce(char_length(v_text) BETWEEN 1 AND 300, false) THEN
    RAISE EXCEPTION 'Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen.'; END IF;
  -- gleicher Text der Firma: dieselbe Zeile, auch bei 50
  SELECT id INTO v_id FROM marketing.chat_merkzettel
   WHERE mandant = v_mandant AND text = v_text
   ORDER BY erstellt_am, id LIMIT 1;
  IF FOUND THEN RETURN v_id; END IF;
  IF (SELECT count(*) FROM marketing.chat_merkzettel WHERE mandant = v_mandant) >= 50 THEN
    RAISE EXCEPTION 'Merkzettel: Höchstens 50 Einträge je Firma.'; END IF;
  -- neue Zeile: die Bitte hat geschrieben (laeuft ihre Vergabe ab, legt ein zweiter Lauf keinen zweiten, anders
  -- formulierten Vorschlag an)
  UPDATE marketing.chat_bitten SET geschrieben = true, geaendert_am = now() WHERE id = b.id;
  INSERT INTO marketing.chat_merkzettel (mandant, text, stand, bitte)
  VALUES (v_mandant, v_text, 'vorschlag', b.id)
  RETURNING id INTO v_id;
  RETURN v_id;
END $$;

-- 4) Pult: anlegen (gilt sofort)
CREATE OR REPLACE FUNCTION marketing.pult_merkzettel_anlegen(p_mandant text, p_text text) RETURNS uuid
LANGUAGE plpgsql AS $$
DECLARE v_text text := btrim(p_text, E' \t\r\n'); v_id uuid;
BEGIN
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Firma'; END IF;
  IF NOT coalesce(char_length(v_text) BETWEEN 1 AND 300, false) THEN
    RAISE EXCEPTION 'Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen.'; END IF;
  IF (SELECT count(*) FROM marketing.chat_merkzettel WHERE mandant = p_mandant) >= 50 THEN
    RAISE EXCEPTION 'Merkzettel: Höchstens 50 Einträge je Firma.'; END IF;
  INSERT INTO marketing.chat_merkzettel (mandant, text, stand, bitte)
  VALUES (p_mandant, v_text, 'gilt', NULL)
  RETURNING id INTO v_id;
  RETURN v_id;
END $$;

-- 5) Pult: einen Vorschlag annehmen
CREATE OR REPLACE FUNCTION marketing.pult_merkzettel_annehmen(p_mandant text, p_id uuid) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE z marketing.chat_merkzettel;
BEGIN
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Firma'; END IF;
  SELECT * INTO z FROM marketing.chat_merkzettel WHERE id = p_id AND mandant = p_mandant FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannter Merkzettel-Eintrag'; END IF;
  IF z.stand IS DISTINCT FROM 'vorschlag' THEN
    RAISE EXCEPTION 'Nur ein Vorschlag lässt sich annehmen oder verwerfen'; END IF;
  UPDATE marketing.chat_merkzettel SET stand = 'gilt', geaendert_am = now() WHERE id = z.id;
END $$;

-- 6) Pult: einen Vorschlag verwerfen (ein geltender Eintrag bleibt; dafuer gibt es loeschen)
CREATE OR REPLACE FUNCTION marketing.pult_merkzettel_verwerfen(p_mandant text, p_id uuid) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE z marketing.chat_merkzettel;
BEGIN
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Firma'; END IF;
  SELECT * INTO z FROM marketing.chat_merkzettel WHERE id = p_id AND mandant = p_mandant FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannter Merkzettel-Eintrag'; END IF;
  IF z.stand IS DISTINCT FROM 'vorschlag' THEN
    RAISE EXCEPTION 'Nur ein Vorschlag lässt sich annehmen oder verwerfen'; END IF;
  DELETE FROM marketing.chat_merkzettel WHERE id = p_id AND mandant = p_mandant AND stand = 'vorschlag';
END $$;

-- 7) Pult: Text aendern (der Stand bleibt)
CREATE OR REPLACE FUNCTION marketing.pult_merkzettel_aendern(p_mandant text, p_id uuid, p_text text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE z marketing.chat_merkzettel; v_text text := btrim(p_text, E' \t\r\n');
BEGIN
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Firma'; END IF;
  SELECT * INTO z FROM marketing.chat_merkzettel WHERE id = p_id AND mandant = p_mandant FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannter Merkzettel-Eintrag'; END IF;
  IF NOT coalesce(char_length(v_text) BETWEEN 1 AND 300, false) THEN
    RAISE EXCEPTION 'Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen.'; END IF;
  UPDATE marketing.chat_merkzettel SET text = v_text, geaendert_am = now() WHERE id = z.id;
END $$;

-- 8) Pult: einen Eintrag loeschen (jeder Stand)
CREATE OR REPLACE FUNCTION marketing.pult_merkzettel_loeschen(p_mandant text, p_id uuid) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Firma'; END IF;
  DELETE FROM marketing.chat_merkzettel WHERE id = p_id AND mandant = p_mandant;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannter Merkzettel-Eintrag'; END IF;
END $$;

-- 9) Lesen: nur die Zeilen dieser Firma, je Stand nach erstellt_am
CREATE OR REPLACE FUNCTION marketing.chat_merkzettel_lesen(p_mandant text) RETURNS jsonb
LANGUAGE plpgsql AS $$
BEGIN
  RETURN (SELECT jsonb_build_object(
            'gilt', coalesce(jsonb_agg(jsonb_build_object('id', id, 'text', text, 'erstellt_am', erstellt_am)
                                       ORDER BY erstellt_am, id) FILTER (WHERE stand = 'gilt'), '[]'::jsonb),
            'vorschlaege', coalesce(jsonb_agg(jsonb_build_object('id', id, 'text', text, 'erstellt_am', erstellt_am)
                                              ORDER BY erstellt_am, id) FILTER (WHERE stand = 'vorschlag'),
                                    '[]'::jsonb))
            FROM marketing.chat_merkzettel WHERE mandant = p_mandant);
END $$;

-- 10) Aufraeumen beim Lesen: Rumpf aus 107 plus die Regel fuer Bitten, die schon etwas angelegt haben
CREATE OR REPLACE FUNCTION marketing._chat_bitten_aufraeumen(p_mandant text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE v_lebt boolean; v_m text;
BEGIN
  -- Der PC zaehlt nur, wenn es eine nicht abgeholte Bitte gibt (spart die Suche beim haeufigen Lesen)
  v_lebt := NOT EXISTS (SELECT 1 FROM marketing.chat_bitten
                         WHERE status = 'offen' AND coalesce(bereit_am, erstellt_am) < now() - interval '2 minutes'
                           AND (p_mandant IS NULL OR mandant = p_mandant))
            OR marketing._chat_bitten_pc_lebt();
  PERFORM 1 FROM marketing.mandanten
   WHERE id IN (SELECT mandant FROM marketing.chat_bitten
                 WHERE ((status = 'offen' AND NOT v_lebt
                         AND coalesce(bereit_am, erstellt_am) < now() - interval '2 minutes')
                        OR (status = 'in_arbeit' AND vergeben_bis < now())
                        OR (status = 'wartet' AND ziel = 'marke' AND erstellt_am < now() - interval '10 minutes'))
                   AND (p_mandant IS NULL OR mandant = p_mandant))
   ORDER BY id FOR NO KEY UPDATE;
  WITH tot AS (
    UPDATE marketing.chat_bitten
       SET status = 'fehler', antwort = 'Der Assistent läuft am PC und ist gerade aus',
           vergeben_bis = NULL, geaendert_am = now()
     WHERE status = 'offen' AND coalesce(bereit_am, erstellt_am) < now() - interval '2 minutes'
       AND NOT v_lebt AND (p_mandant IS NULL OR mandant = p_mandant)
    RETURNING mandant)
  UPDATE marketing.chat_bitten w
     SET status = 'fehler', antwort = 'Der Assistent läuft am PC und ist gerade aus', geaendert_am = now()
    FROM (SELECT DISTINCT mandant FROM tot) t
   WHERE w.mandant = t.mandant AND w.status = 'wartet' AND w.ziel = '';
  -- 110: hat die Bitte schon etwas angelegt (geschrieben), wird sie nicht neu vergeben (ein zweiter Lauf legte
  --      dasselbe noch einmal an), sondern endet; mit Stopp gilt unten weiter "Gestoppt" wie in 107
  UPDATE marketing.chat_bitten
     SET status = 'fehler', antwort = 'Unterbrochen, nachdem schon etwas angelegt wurde. Bitte auf der Seite prüfen.',
         vergeben_bis = NULL, geaendert_am = now()
   WHERE status = 'in_arbeit' AND vergeben_bis < now() AND geschrieben AND stopp IS NULL
     AND (p_mandant IS NULL OR mandant = p_mandant);
  UPDATE marketing.chat_bitten
     SET status = CASE WHEN stopp IS NULL AND versuche < 2 THEN 'offen' ELSE 'fehler' END,
         antwort = CASE WHEN stopp IS NOT NULL THEN 'Gestoppt'
                        WHEN versuche < 2 THEN antwort ELSE 'Der Assistent ist nicht fertig geworden' END,
         bereit_am = CASE WHEN stopp IS NULL AND versuche < 2 THEN now() ELSE bereit_am END,
         vergeben_bis = NULL, geaendert_am = now()
   WHERE status = 'in_arbeit' AND vergeben_bis < now()
     AND (p_mandant IS NULL OR mandant = p_mandant);
  UPDATE marketing.chat_bitten
     SET status = 'fehler', antwort = 'Der Marken-Assistent war zu lange beschäftigt – bitte noch einmal senden',
         geaendert_am = now()
   WHERE status = 'wartet' AND ziel = 'marke' AND erstellt_am < now() - interval '10 minutes'
     AND (p_mandant IS NULL OR mandant = p_mandant);
  FOR v_m IN SELECT DISTINCT mandant FROM marketing.chat_bitten
              WHERE status = 'wartet' AND ziel = '' AND (p_mandant IS NULL OR mandant = p_mandant)
              ORDER BY mandant LOOP
    PERFORM marketing._chat_bitten_nachruecken(v_m);
  END LOOP;
  PERFORM marketing._chat_bitten_marke_nachreichen(p_mandant);
END $$;

-- 11) Rechte: die acht neuen Funktionen und das ersetzte Aufraeumen bewusst zu fuer PUBLIC. Kein GRANT noetig, denn
--     die Aufrufer laufen als Besitzer (ueber sync/_db); auf Vorgabe-Rechte wird nicht gebaut.
REVOKE ALL ON FUNCTION marketing.chat_bitte_schreibt(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.chat_merkzettel_vorschlagen(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.chat_merkzettel_lesen(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.pult_merkzettel_anlegen(text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.pult_merkzettel_annehmen(text, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.pult_merkzettel_verwerfen(text, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.pult_merkzettel_aendern(text, uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.pult_merkzettel_loeschen(text, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing._chat_bitten_aufraeumen(text) FROM PUBLIC;

-- 12) Firma loeschen: Rumpf aus 108 woertlich, dazu gehen die Merkzettel der Firma direkt vor der Firma mit. Rechte
--     wie 107/108 (kein REVOKE, kein GRANT).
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

  DELETE FROM marketing.chat_merkzettel WHERE mandant = p_mandant;
  DELETE FROM marketing.mandanten WHERE id = p_mandant;
  PERFORM set_config('session_replication_role', 'origin', true);
  RETURN n || jsonb_build_object('mandant', p_mandant, 'von', p_von);
END $$;

COMMIT;
