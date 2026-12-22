-- Rueckweg zu 118_video_chat_und_fassungen.sql: nimmt Fassungen, Ton-Vermerk, Eintragen und Anwenden ganz zurueck.
-- Erst API und Chat-Arbeiter zuruecksetzen, dann dieses Skript: sonst scheitern deren Aufrufe danach.
-- Die gesammelten Fassungen sind danach verloren, samt der Abnahmen; ebenso die Vermerke "Nur Ton neu". Die Szenen,
-- ihre Texte und die gespeicherten Wuensche bleiben. pult_mandant_loeschen steht danach woertlich wie in 117.
-- Wiederholbar, auch ohne 118 davor. Danach ist 118 wieder einspielbar (der heutige Text kommt dann neu als Bestand).
-- Liegt danach eine Migration, die pult_mandant_loeschen neu schreibt, zuerst deren Rueckweg.
-- Sperre bis COMMIT: marketing.video_szenen ACCESS EXCLUSIVE (auch Lesen wartet). Laeuft die Sperrfrist ab, bleibt
--   nichts halb, und das Skript laesst sich wiederholen.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- Zuerst die Loesch-Funktion: die Fassung aus 118 raeumt die Tabelle mit auf, die unten wegfaellt.
-- woertlich aus 117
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
  -- 117: Video-Setup, Figuren-Vorschlaege und Figuren der Marke. Im replica-Modus greift ON DELETE SET NULL
  -- nicht: eine Wahl anderer Marken, die auf eine geloeschte Figur zeigt, wird hier selbst geleert und als
  -- verloren vermerkt (nach dem Loeschen, damit auch eine Wahl erfasst ist, die nebenher gespeichert wurde).
  DELETE FROM marketing.video_setup WHERE mandant = p_mandant;
  DELETE FROM marketing.video_figur_vorschlaege WHERE mandant = p_mandant;
  DELETE FROM marketing.video_figuren WHERE besitzer = p_mandant AND quelle = 'ablage';
  UPDATE marketing.video_setup s SET figur_verloren = s.figur, figur = NULL
   WHERE s.figur IS NOT NULL AND NOT EXISTS (SELECT 1 FROM marketing.video_figuren f WHERE f.kennung = s.figur);
  UPDATE marketing.video_figuren SET besitzer = NULL, freigegeben = true
   WHERE besitzer = p_mandant AND quelle = 'haus';
  DELETE FROM marketing.mandanten WHERE id = p_mandant;
  PERFORM set_config('session_replication_role', 'origin', true);
  RETURN n || jsonb_build_object('mandant', p_mandant, 'von', p_von);
END $$;

DROP TRIGGER IF EXISTS video_szenen_fassung ON marketing.video_szenen;
DROP TRIGGER IF EXISTS video_szenen_ton_weg ON marketing.video_szenen;
DROP FUNCTION IF EXISTS marketing._video_szene_fassung_merken();
DROP FUNCTION IF EXISTS marketing._video_szene_ton_weg();
DROP FUNCTION IF EXISTS marketing.video_wuensche_eintragen(uuid, int[], text, boolean, text);
DROP FUNCTION IF EXISTS marketing.video_ton_vormerken(uuid, int[], boolean);
DROP FUNCTION IF EXISTS marketing.video_vorgemerkt_anwenden(uuid, text);
DROP FUNCTION IF EXISTS marketing.video_verbessern_gesehen(uuid, jsonb);
DROP FUNCTION IF EXISTS marketing._video_ganz_sperren(uuid);
DROP FUNCTION IF EXISTS marketing.video_vorgemerkt(uuid);
DROP FUNCTION IF EXISTS marketing.video_fassungen(uuid);
DROP FUNCTION IF EXISTS marketing.video_abnahme_merken(uuid);
ALTER TABLE marketing.video_szenen DROP COLUMN IF EXISTS ton_vorgemerkt;
DROP TABLE IF EXISTS marketing.video_szenen_fassungen;

COMMIT;
