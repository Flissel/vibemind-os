-- RUNBOOK: nach 102. Idempotent, eine Transaktion. Danach verify_104 (in ROLLBACK).
-- 104: Marke loeschen raeumt auch die Video-Werkbank mit. pult_mandant_loeschen stammt aus 094 und wurde in 095
-- erweitert; die Werkbank-Tabellen kamen danach (099: video_werke, video_szenen, video_vorschlaege; 102:
-- video_hf_clips). Die Funktion loescht im replica-Modus, dort greift kein Fremdschluessel - ohne diese Zeilen
-- blieben nach dem Loeschen einer Marke Waisen in der Werkbank stehen.
--   * Rumpf = Stand 095, dazu abgelehnt, solange
--       - eine Szene oder ein Higgsfield-Clip eines Werks der Marke ausgeliehen ist (vergeben_bis in der Zukunft:
--         ein Arbeiter erzeugt oder bestellt gerade),
--       - ein Higgsfield-Clip auf bestellt steht (bei Higgsfield bezahlt und in Arbeit; 102 legt die Leihe nach dem
--         Vermerken der Nummer absichtlich in die Vergangenheit),
--       - ein Auftrag der Marke an Marketing im Auftragsbuch ausgeliehen ist (in_arbeit, vergeben_bis in der Zukunft).
--     Vor dieser Pruefung sperrt die Funktion die Auftragszeilen der Marke an Marketing in denselben Staenden, die sie
--     spaeter schliesst (FOR UPDATE): auftrag.naechster/video_naechster vergeben mit SKIP LOCKED (096:115, 101:189)
--     und koennen so zwischen Pruefung und Schliessen keine Leihe mehr vergeben; eine schon vergebene sieht die
--     Pruefung.
--   * Geloescht werden Clips, Vorschlaege, Szenen und Werke der Marke, Kinder vor Eltern. Die Zeilen im
--     Auftragsbuch (auftrag.auftraege) bleiben stehen: das Buch gehoert allen Laeden, nicht der Marke.
--   * Offene Auftraege der Marke an Marketing werden aber mit dem Grund 'Marke geloescht' auf fehler gesetzt, mit
--     Eintrag im Verlauf wie auftrag.naechster in 096 (Zahl unter auftraege_geschlossen). Auftraege der Marke an
--     andere Bereiche bleiben unberuehrt. Geschlossen werden die Staende
--       - offen, in_arbeit: sonst nimmt der Arbeiter sie wieder und legt ueber video_werk_beginnen (099:192-196)
--         Werkbank-Zeilen fuer eine Marke an, die es nicht mehr gibt;
--       - erzeugt, wartet_freigabe: sonst legt der Auftrags-Bote in Sales fuer ein Video einen Freigabe-Eintrag an
--         bzw. wartet auf ihn, dessen Seite das Werk liest (api/werkbank.py:986-987 antwortet dann 404), und prueft
--         ein Reel gegen die Reels der Marke, die hier geloescht werden (sales-claw auftrag_bote.py:158-161,
--         reel_teilen.py:45-55). 096/098 erlauben erzeugt -> fehler und wartet_freigabe -> fehler;
--       - werkbank: das Werk wird hier mit der Marke geloescht, der Auftrag stuende sonst zwischen den Toren und
--         zeigte ins Leere (098:164 erlaubt werkbank -> fehler).
--     Endstaende (fertig, abgebrochen, fehler, abgelaufen) bleiben unberuehrt. Das Schliessen laeuft vor dem
--     Umschalten auf replica: auf auftrag.auftraege liegen nur interne Fremdschluessel-Trigger (eltern_id und
--     video_werke.auftrag), keine eigenen Trigger, keine Regeln, kein RLS - der replica-Modus braeuchte es nicht.
-- Rechte: wie 094 - kein SECURITY DEFINER, keine eigenen GRANTs. Aufgerufen wird die Funktion von der Pult-API als
-- Rolle supabase_admin (SUPABASE_DB_USER, Standard in sync/_db.py:134; laut 094 die Eigentuemerin).
BEGIN;

-- 095 erweitert: Video-Werkbank der Marke mit loeschen (sonst Waisen im replica-Modus).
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
  IF EXISTS (SELECT 1 FROM marketing.bild_auftraege b JOIN marketing.inhalte i ON i.id = b.inhalt
              WHERE i.mandant = p_mandant AND b.status = 'in_arbeit')
     OR EXISTS (SELECT 1 FROM marketing.chat_auftraege c JOIN marketing.inhalte i ON i.id = c.inhalt
              WHERE i.mandant = p_mandant AND c.status = 'in_arbeit')
     OR EXISTS (SELECT 1 FROM marketing.ton_auftraege WHERE mandant = p_mandant AND status = 'in_arbeit')
     OR EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE mandant = p_mandant AND status IN ('in_arbeit', 'bilder_laufen'))
     OR EXISTS (SELECT 1 FROM marketing.marken_auftraege WHERE mandant = p_mandant AND status = 'in_arbeit')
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

  DELETE FROM marketing.mandanten WHERE id = p_mandant;
  PERFORM set_config('session_replication_role', 'origin', true);
  RETURN n || jsonb_build_object('mandant', p_mandant, 'von', p_von);
END $$;

COMMIT;
