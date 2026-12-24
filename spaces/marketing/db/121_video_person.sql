-- RUNBOOK: nach 120. Idempotent, eine Transaktion. Danach verify_121 (in ROLLBACK).
-- 121 ersetzt video_setup_lesen, video_figuren_fuer und video_figur_freigabe_setzen aus 117: 117 nie ohne danach 121.
-- 121: Figur der Art person (Plan 2026-12-24-avatar-lippen, Aufgabe 1). Eine Marke legt eine Person als Figur an: ein
--   hochgeladener Clip (Quelle ablage, fassung = SHA-256 des Clips, 64 Hex-Zeichen) mit dokumentierter Einwilligung.
--   Er gehoert nur dieser Marke und wird nie fuer andere freigegeben. An marketing.video_figuren:
--   1) Spalten person (Name der Person), einwilligung_art ('eigene': die Person ist der Betreiber selbst;
--      'schriftlich': eine schriftliche Einwilligung liegt vor), einwilligung_von und einwilligung_am (wer sie wann
--      bestaetigt hat) und ausschnitt ('anfang', 'mitte', 'ende': welcher Teil des Clips genommen wird). Bildfiguren
--      behalten die Vorgaben (leer, NULL, 'mitte').
--   2) Pruefregeln: art IN ('mundbilder', 'person'); bilder 1 oder 3 bei mundbilder, 0 bei person
--      (video_figuren_bilder_chk); eine Person ist hochgeladen, hat einen Besitzer, ist nie freigegeben, hat eine
--      Fassung, einen Namen mit 1 bis 80 Zeichen und eine Einwilligung samt wer und wann (video_figuren_person_chk);
--      ausschnitt einer der drei Werte. Die Regeln halten auch direkte Schreibzugriffe und die Funktionen aus 117 auf.
--   3) Ersetzt, Rumpf aus 117 woertlich plus Feld: video_setup_lesen traegt in der Figur art und ausschnitt;
--      video_figuren_fuer traegt je Figur art, eigene Personen dazu person, einwilligung_art und einwilligung_am;
--      video_figur_freigabe_setzen lehnt die Freigabe einer eigenen Person ab, bevor sie schreibt. Eine fremde Person
--      ist nie nutzbar (video_figur_nutzbar aus 117: nie freigegeben): gewaehlt liest sie sich als null mit dem Hinweis
--      figur_nicht_mehr_erlaubt, in waehlbar steht sie nie, und die Freigabe einer fremden Kennung bekommt den Satz aus
--      117 (Unbekannte Figur oder nicht die eigene), der nicht verraet, dass es eine Person ist.
--   4) video_figur_person_anlegen: prueft wie video_figur_anlegen (Marke bekannt und aktiv, Name des Anlegenden,
--      Kennung, Name, Fassung, Kennung frei, hoechstens 20 eigene Figuren je Marke, Personen mitgezaehlt), dazu Name
--      der Person, Einwilligung und Ausschnitt (NULL heisst mitte). Schild 'KI-generiert', einwilligung_von und
--      angelegt_von = p_von, einwilligung_am = now(). Rueckgabe: die Kennung. Den Clip legt die API vorher ab.
--   5) video_figuren_personen: die Personen-Figuren aller Marken als [{kennung, fassung}], nach Kennung, ohne Personen
--      []. Fuer den Arbeiter (welche Clips er halten darf); ohne Name, Besitzer oder Einwilligung.
--   Loeschen: video_figur_loeschen (117) und pult_mandant_loeschen (118) nehmen Figuren der Quelle ablage, also auch
--   Personen; keine von beiden wird ersetzt.
-- Ablehnungen: RAISE EXCEPTION ohne eigenen ERRCODE (P0001) wie 117, ganze Saetze fuer die Markenseite, ohne Namen; die
--   neuen beginnen mit "Figuren: ", dazu wie in video_figur_anlegen "Unbekannte oder inaktive Marke" und "Ohne Namen
--   kein Speichern".
-- Rechte wie 117: die Marketing-API verbindet als Besitzer; die zwei neuen Funktionen sind mit REVOKE ... FROM PUBLIC
--   fuer alle anderen zu, kein GRANT, kein SECURITY DEFINER. Die drei ersetzten behalten ihre Rechte (CREATE OR
--   REPLACE aendert sie nicht).
-- Sperren an vorhandenen Tabellen, bei jedem Lauf bis COMMIT (gemessen: test_sperren_wie_im_kopf):
--   ACCESS EXCLUSIVE (auch Lesen wartet) auf marketing.video_figuren durch ALTER TABLE (Spalten und Pruefregeln). Die
--   neuen Spalten haben feste Vorgaben, Postgres schreibt die Tabelle nicht neu; jede Pruefregel liest sie beim Anlegen
--   einmal (wenige Zeilen). ACCESS SHARE (nur Lesen, wartet nur auf ACCESS EXCLUSIVE) auf video_setup und
--   video_figur_vorschlaege, weil Postgres die Rumpfe der SQL-Funktionen beim Anlegen prueft. lock_timeout 5 s wie
--   117; laeuft die Frist ab, bleibt nichts halb, und 121 laesst sich wiederholen.
-- Rueckweg: keine eigene Datei. 117 (und danach 118) erneut eingespielt stellt die drei Funktionen aus 117 her;
--   Spalten, Regeln und Personen bleiben, die Regeln halten die alte Freigabe auf (test_migration_121_rueckweg).
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) Spalten
ALTER TABLE marketing.video_figuren
    ADD COLUMN IF NOT EXISTS person text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS einwilligung_art text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS einwilligung_von text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS einwilligung_am timestamptz,
    ADD COLUMN IF NOT EXISTS ausschnitt text NOT NULL DEFAULT 'mitte';

-- 2) Pruefregeln: erst weg (wiederholbar), dann neu
ALTER TABLE marketing.video_figuren DROP CONSTRAINT IF EXISTS video_figuren_art_chk;
ALTER TABLE marketing.video_figuren ADD CONSTRAINT video_figuren_art_chk
  CHECK (art IN ('mundbilder', 'person'));
ALTER TABLE marketing.video_figuren DROP CONSTRAINT IF EXISTS video_figuren_bilder_chk;
ALTER TABLE marketing.video_figuren ADD CONSTRAINT video_figuren_bilder_chk
  CHECK ((art = 'mundbilder' AND bilder IN (1, 3)) OR (art = 'person' AND bilder = 0));
ALTER TABLE marketing.video_figuren DROP CONSTRAINT IF EXISTS video_figuren_person_chk;
ALTER TABLE marketing.video_figuren ADD CONSTRAINT video_figuren_person_chk
  CHECK (art <> 'person' OR (quelle = 'ablage' AND besitzer IS NOT NULL AND NOT freigegeben
         AND fassung ~ '^[0-9a-f]{64}$' AND char_length(btrim(person)) BETWEEN 1 AND 80
         AND einwilligung_art IN ('eigene', 'schriftlich') AND btrim(einwilligung_von) <> ''
         AND einwilligung_am IS NOT NULL));
ALTER TABLE marketing.video_figuren DROP CONSTRAINT IF EXISTS video_figuren_ausschnitt_chk;
ALTER TABLE marketing.video_figuren ADD CONSTRAINT video_figuren_ausschnitt_chk
  CHECK (ausschnitt IN ('anfang', 'mitte', 'ende'));

-- 3a) Setup einer Marke lesen (117), die Figur mit art und ausschnitt. Ohne Zeile lauter Leerwerte; nur lesen, keine
-- Sperre. Was die Marke nicht (mehr) nutzen darf, fehlt in der Rueckgabe und steht als Hinweis da (ohne Namen); die
-- gespeicherte Wahl bleibt.
CREATE OR REPLACE FUNCTION marketing.video_setup_lesen(p_mandant text) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
    v_s marketing.video_setup;
    v_f marketing.video_figuren;
    v_figur jsonb := 'null'::jsonb;
    v_foliensatz text;
    v_skills jsonb;
    v_hinweise jsonb := '[]'::jsonb;
    v_gesperrt jsonb;
BEGIN
    -- Figuren des Hauses, die die Marke nicht nutzen darf: nur Kennungen, fuer die Vorgabe-Figur des PCs
    v_gesperrt := coalesce((SELECT jsonb_agg(kennung ORDER BY kennung) FROM marketing.video_figuren
                             WHERE quelle = 'haus' AND NOT marketing.video_figur_nutzbar(kennung, p_mandant)),
                           '[]'::jsonb);
    SELECT * INTO v_s FROM marketing.video_setup WHERE mandant = p_mandant;
    IF v_s.mandant IS NULL THEN
        RETURN jsonb_build_object('foliensatz', NULL::text, 'figur', NULL::jsonb, 'ohne_figur', false,
                                  'stimme', NULL::text, 'bild_ordner', '[]'::jsonb, 'code_ordner', '[]'::jsonb,
                                  'skills', '{}'::jsonb, 'hinweise', '[]'::jsonb, 'figuren_gesperrt', v_gesperrt);
    END IF;
    IF v_s.figur IS NOT NULL THEN
        IF marketing.video_figur_nutzbar(v_s.figur, p_mandant) THEN
            SELECT * INTO v_f FROM marketing.video_figuren WHERE kennung = v_s.figur;
            v_figur := jsonb_build_object('kennung', v_f.kennung, 'name', v_f.name, 'schild', v_f.schild,
                                          'nennung', v_f.nennung, 'quelle', v_f.quelle, 'fassung', v_f.fassung,
                                          'bilder', v_f.bilder, 'art', v_f.art, 'ausschnitt', v_f.ausschnitt);
        ELSE
            -- die Wahl bleibt stehen; das Video laeuft ohne Figur, bis sie wieder erlaubt oder eine andere gewaehlt ist
            v_hinweise := '["figur_nicht_mehr_erlaubt"]'::jsonb;
        END IF;
    ELSIF v_s.figur_verloren IS NOT NULL THEN
        -- die gewaehlte Figur wurde geloescht; der Satz steht, bis die Marke neu speichert
        v_hinweise := '["figur_nicht_mehr_erlaubt"]'::jsonb;
    END IF;
    -- Foliensatz und Skills je Format: ein nicht (mehr) sichtbarer Skill wird nicht still weiter verwendet
    v_foliensatz := v_s.foliensatz;
    IF v_foliensatz IS NOT NULL AND v_foliensatz NOT IN ('standard', 'erklaer')
       AND NOT marketing.video_foliensatz_sichtbar(p_mandant, v_foliensatz) THEN
        v_foliensatz := NULL;
        v_hinweise := v_hinweise || '["foliensatz_nicht_gemeldet"]'::jsonb;
    END IF;
    v_skills := coalesce((SELECT jsonb_object_agg(k.key, k.value) FROM jsonb_each(v_s.skills) k
                           WHERE marketing.video_foliensatz_sichtbar(p_mandant, k.value #>> '{}')), '{}'::jsonb);
    IF v_skills <> v_s.skills THEN
        v_hinweise := v_hinweise || '["skill_nicht_gemeldet"]'::jsonb;
    END IF;
    -- Stimme des Kontos, die der PC nicht (mehr) meldet: sie bleibt stehen, das Video wartet
    IF v_s.stimme ~ '^konto:' AND NOT EXISTS (SELECT 1 FROM marketing.video_gemeldet
                                               WHERE art = 'stimme' AND kennung = substr(v_s.stimme, 7)) THEN
        v_hinweise := v_hinweise || '["stimme_nicht_gemeldet"]'::jsonb;
    END IF;
    RETURN jsonb_build_object('foliensatz', v_foliensatz, 'figur', v_figur, 'ohne_figur', v_s.ohne_figur,
                              'stimme', v_s.stimme, 'bild_ordner', to_jsonb(v_s.bild_ordner),
                              'code_ordner', to_jsonb(v_s.code_ordner), 'skills', v_skills,
                              'hinweise', v_hinweise, 'figuren_gesperrt', v_gesperrt);
END $$;

-- 3b) Figuren einer Marke (117), je Figur mit art, eigene Personen dazu mit person, einwilligung_art und
--    einwilligung_am. Eigene (mit gewaehlt_von = Zahl anderer Marken, die sie gewaehlt haben), waehlbare fremde und
--    offene Vorschlaege. Je Figur eigen (true nur bei den eigenen); wem eine fremde gehoert, steht nie darin.
--    Nur lesen.
CREATE OR REPLACE FUNCTION marketing.video_figuren_fuer(p_mandant text) RETURNS jsonb
LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'eigene', coalesce((SELECT jsonb_agg(jsonb_build_object(
                                'kennung', f.kennung, 'name', f.name, 'schild', f.schild, 'nennung', f.nennung,
                                'quelle', f.quelle, 'fassung', f.fassung, 'bilder', f.bilder, 'eigen', true,
                                'freigegeben', f.freigegeben, 'art', f.art,
                                'gewaehlt_von', (SELECT count(*) FROM marketing.video_setup s
                                                  WHERE s.figur = f.kennung AND s.mandant <> p_mandant))
                                || CASE WHEN f.art = 'person' THEN jsonb_build_object(
                                       'person', f.person, 'einwilligung_art', f.einwilligung_art,
                                       'einwilligung_am', f.einwilligung_am) ELSE '{}'::jsonb END
                                ORDER BY f.angelegt_am, f.kennung)
                              FROM marketing.video_figuren f WHERE f.besitzer = p_mandant), '[]'::jsonb),
        'waehlbar', coalesce((SELECT jsonb_agg(jsonb_build_object(
                                  'kennung', f.kennung, 'name', f.name, 'schild', f.schild, 'nennung', f.nennung,
                                  'quelle', f.quelle, 'fassung', f.fassung, 'bilder', f.bilder, 'eigen', false,
                                  'art', f.art)
                                  ORDER BY f.kennung)
                                FROM marketing.video_figuren f
                               WHERE f.besitzer IS DISTINCT FROM p_mandant
                                 AND (f.besitzer IS NULL OR f.freigegeben)), '[]'::jsonb),
        'vorschlaege', coalesce((SELECT jsonb_agg(jsonb_build_object(
                                     'id', v.id, 'beschreibung', v.beschreibung, 'wozu', v.wozu,
                                     'preis_hinweis', v.preis_hinweis, 'angelegt_am', v.angelegt_am, 'von', v.von)
                                     ORDER BY v.angelegt_am, v.id)
                                   FROM marketing.video_figur_vorschlaege v
                                  WHERE v.mandant = p_mandant AND v.stand = 'offen'), '[]'::jsonb));
$$;

-- 3c) Freigabe fuer andere Marken setzen oder zuruecknehmen (117, nur der Besitzer); eine Person nie. Rueckgabe: Zahl
-- der anderen Marken, die die Figur gerade gewaehlt haben.
CREATE OR REPLACE FUNCTION marketing.video_figur_freigabe_setzen(p_kennung text, p_besitzer text, p_freigegeben boolean,
    p_von text) RETURNS integer
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = p_besitzer AND aktiv FOR NO KEY UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    IF btrim(coalesce(p_von, '')) = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    IF p_freigegeben IS NULL THEN RAISE EXCEPTION 'Figuren: Ungültige Angaben.'; END IF;
    -- eine Person bleibt bei ihrer Marke: ihre Einwilligung gilt nur fuer diese
    IF p_freigegeben AND EXISTS (SELECT 1 FROM marketing.video_figuren
                                  WHERE kennung = p_kennung AND besitzer = p_besitzer AND art = 'person') THEN
        RAISE EXCEPTION 'Figuren: Eine Person kann nicht für andere Marken freigegeben werden.'; END IF;
    UPDATE marketing.video_figuren SET freigegeben = p_freigegeben
     WHERE kennung = p_kennung AND besitzer = p_besitzer;
    IF NOT FOUND THEN RAISE EXCEPTION 'Figuren: Unbekannte Figur oder nicht die eigene.'; END IF;
    RETURN (SELECT count(*) FROM marketing.video_setup WHERE figur = p_kennung AND mandant <> p_besitzer);
END $$;

-- 4) Eigene Person anlegen (Quelle ablage, nie freigegeben, Schild KI-generiert). Den Clip legt die API vorher in ihre
-- Ablage; p_fassung ist seine Pruefsumme. p_von bestaetigt die Einwilligung (einwilligung_von, einwilligung_am).
CREATE OR REPLACE FUNCTION marketing.video_figur_person_anlegen(p_kennung text, p_name text, p_besitzer text,
    p_fassung text, p_person text, p_einwilligung_art text, p_ausschnitt text, p_von text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
    v_name text := btrim(coalesce(p_name, ''));
    v_person text := btrim(coalesce(p_person, ''));
    v_ausschnitt text := coalesce(p_ausschnitt, 'mitte');
    v_von text := btrim(coalesce(p_von, ''));
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = p_besitzer AND aktiv FOR NO KEY UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    IF v_von = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    IF p_kennung IS NULL OR p_kennung !~ '^[a-z0-9_]{1,30}$' THEN RAISE EXCEPTION 'Figuren: Ungültige Kennung.'; END IF;
    IF char_length(v_name) NOT BETWEEN 1 AND 60 OR p_fassung IS NULL OR p_fassung !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'Figuren: Ungültige Angaben.'; END IF;
    IF char_length(v_person) NOT BETWEEN 1 AND 80 THEN
        RAISE EXCEPTION 'Figuren: Der Name der Person muss 1 bis 80 Zeichen haben.'; END IF;
    IF p_einwilligung_art IS NULL OR p_einwilligung_art NOT IN ('eigene', 'schriftlich') THEN
        RAISE EXCEPTION 'Figuren: Ohne Einwilligung der Person keine Figur.'; END IF;
    IF v_ausschnitt NOT IN ('anfang', 'mitte', 'ende') THEN
        RAISE EXCEPTION 'Figuren: Unbekannter Ausschnitt.'; END IF;
    IF EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = p_kennung) THEN
        RAISE EXCEPTION 'Figuren: Diese Kennung ist schon vergeben.'; END IF;
    IF (SELECT count(*) FROM marketing.video_figuren WHERE besitzer = p_besitzer AND quelle = 'ablage') >= 20 THEN
        RAISE EXCEPTION 'Figuren: Höchstens 20 eigene Figuren je Marke.'; END IF;
    INSERT INTO marketing.video_figuren (kennung, name, besitzer, freigegeben, art, quelle, schild, nennung, fassung,
                                         bilder, angelegt_von, person, einwilligung_art, einwilligung_von,
                                         einwilligung_am, ausschnitt)
    VALUES (p_kennung, v_name, p_besitzer, false, 'person', 'ablage', 'KI-generiert', '', p_fassung, 0, v_von,
            v_person, p_einwilligung_art, v_von, now(), v_ausschnitt)
    ON CONFLICT (kennung) DO NOTHING;
    -- dieselbe Kennung kann zwischen Pruefung und Einfuegen von einer anderen Marke gekommen sein
    IF NOT FOUND THEN RAISE EXCEPTION 'Figuren: Diese Kennung ist schon vergeben.'; END IF;
    RETURN p_kennung;
END $$;

-- 5) Personen-Figuren aller Marken fuer den Arbeiter: nur Kennung und Fassung, nach Kennung. Nur lesen.
CREATE OR REPLACE FUNCTION marketing.video_figuren_personen() RETURNS jsonb
LANGUAGE sql STABLE AS $$
    SELECT coalesce(jsonb_agg(jsonb_build_object('kennung', kennung, 'fassung', fassung) ORDER BY kennung),
                    '[]'::jsonb)
      FROM marketing.video_figuren
     WHERE art = 'person';
$$;

-- Rechte: die zwei neuen Funktionen bewusst zu fuer alle ausser dem Besitzer (die Marketing-API), wie 117.
REVOKE ALL ON FUNCTION marketing.video_figur_person_anlegen(text, text, text, text, text, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_figuren_personen() FROM PUBLIC;

COMMIT;
