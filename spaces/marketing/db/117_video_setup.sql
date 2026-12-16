-- RUNBOOK: nach 116. Idempotent, eine Transaktion. Danach verify_117 (in ROLLBACK).
-- 094, 095, 104, 107, 108 und 110 nie erneut einspielen ohne danach 117.
--   (Sie schreiben pult_mandant_loeschen neu: ohne 117 danach blieben Setup, Figuren und Vorschlaege einer geloeschten
--   Marke als Waisen stehen.)
-- Lief eine fruehere Fassung von 117 schon festgeschrieben in dieser Datenbank, zuerst den Rueckweg einspielen:
--   sonst fehlen an video_setup die Spalten ordner_von und ordner_am (die Tabelle entsteht mit IF NOT EXISTS).
-- 117: Video-Setup je Marke (Plan 2026-12-16-video-setup-je-marke, Aufgabe 1; Entwurf Abschnitte 8, 9 und 16a).
--   1) marketing.video_figuren: Sammlung der Figuren. kennung ^[a-z0-9_]{1,30}$, quelle 'haus' (Bilder im Repository)
--      oder 'ablage' (hochgeladen, fassung = SHA-256 der Bilder, 64 Hex-Zeichen). besitzer ist leer nur bei 'haus'.
--      Startwert tux (haus, ohne Besitzer, freigegeben). Ein zweiter Lauf laesst eine vorhandene Zeile stehen, ein
--      eingetragener Besitzer bleibt. Eine Marke darf eine Figur nutzen, wenn sie ihr gehoert, wenn sie freigegeben ist
--      oder wenn sie keinen Besitzer hat (video_figur_nutzbar).
--   2) marketing.video_setup: eine Zeile je Marke, geschrieben nur ueber die Funktionen. NULL heisst Vorgabe des
--      Rechners (Foliensatz, Figur) bzw. Stimme des Markenprofils; ohne_figur = ausdruecklich keine Figur;
--      skills = je Format der Standard-Skill der Marke. Die Ordner sind die Zuteilung des Betreibers (leer: keine),
--      dazu wer und wann zugeteilt hat (ordner_von, ordner_am); die Marke kann sie weder setzen noch ueberschreiben.
--      Eine Marke ohne Zeile hat ein leeres Setup. Die Vorgaben des Rechners loest die Datenbank nicht auf.
--   3) marketing.video_gemeldet: was der PC meldet (Stimmen des Kontos mit Art, Sprache und Adresse der Hoerprobe,
--      Ordner-Namen, Foliensaetze mit Format, Ziel und mandant), je Art in einem Zug ersetzt. Nur Kennungen und Namen,
--      nie Pfade, nie Schluessel. Ein Foliensatz gehoert allen (mandant 'allgemein') oder einer Marke (ihre Kennung;
--      sie muss nicht bestehen) und ist nur fuer diese sichtbar (video_foliensatz_sichtbar).
--   Marken sehen einander nicht: keine Antwort, kein Hinweis und kein Satz der Funktionen nennt eine andere Marke,
--      einen fremden Skill oder einen Ordner, der nur einer anderen Marke zugeteilt ist.
--   4) marketing.video_figur_vorschlaege: Vorschlaege des Agenten fuer eine Figur. Sie bestellen nichts.
--   5) video_szenen.figur: die Figur, mit der der Clip gebaut wurde (neben stimme und engine aus 099), gesetzt ueber
--      video_clip_figur_setzen. Keine vorhandene Funktion wird ersetzt.
--   6) Lesen und Speichern: video_setup_lesen, video_setup_speichern (ohne Ordner), video_setup_skill_setzen,
--      video_setup_ordner_zuteilen (nur gemeldete Namen; ohne Route, beim Ausrollen von Hand), dazu
--      video_foliensatz_sichtbar. Eine gewaehlte Figur, die die Marke nicht mehr nutzen darf, liest sich als null mit
--      Hinweis figur_nicht_mehr_erlaubt; die Wahl bleibt stehen und gilt wieder, sobald die Figur wieder freigegeben
--      ist. Wurde die gewaehlte Figur geloescht, steht ihre Kennung in figur_verloren und derselbe Hinweis bleibt, bis
--      die Marke neu speichert (das leert ihn). Ebenso ein gewaehlter Foliensatz, der fuer die Marke nicht (mehr)
--      gemeldet ist: null mit Hinweis foliensatz_nicht_gemeldet; ein solcher Skill je Format fehlt in skills, Hinweis
--      skill_nicht_gemeldet (einmal, ohne Namen). Speichern und Skill setzen nehmen nur einen sichtbaren an.
--      Eine gewaehlte Stimme des Kontos, die der PC nicht (mehr) meldet, bleibt stehen, Hinweis stimme_nicht_gemeldet
--      (das Video wartet); Speichern nimmt sie unveraendert wieder an, eine neue Wahl muss gemeldet sein.
--      figuren_gesperrt: die Kennungen der Figuren des Hauses, die die Marke nicht nutzen darf (Regel wie
--      video_figur_nutzbar), sortiert; nie eine hochgeladene Figur, nie ein Besitzer. Der PC nimmt seine Vorgabe-Figur
--      nur, wenn sie dort nicht steht.
--   7) Melden: video_gemeldet_setzen. Hoechstens 500 Stimmen, 50 je Ordner-Art, 100 Foliensaetze; ein ungueltiger
--      Eintrag lehnt die ganze Meldung ab.
--   8) Figuren: video_figuren_fuer (je Figur eigen, nie der Besitzer einer fremden), video_figur_anlegen (Quelle
--      ablage, hoechstens 20 je Marke),
--      video_figur_freigabe_setzen und video_figur_loeschen (nur der Besitzer, Loeschen nur bei ablage; Rueckgabe:
--      Zahl der anderen Marken, die sie gewaehlt hatten), video_figur_besitzer_setzen (nur haus, fuer die
--      Ausroll-Liste), video_figur_vorschlag_anlegen (hoechstens 20 offene je Marke), video_figur_vorschlag_stand.
--   9) pult_mandant_loeschen: Rumpf aus 110 woertlich plus Setup, Vorschlaege und Ablage-Figuren der Marke direkt vor
--      der Firma; wer bei anderen Marken eine dieser Figuren gewaehlt hatte, bekommt figur_verloren (Hinweis beim
--      Lesen wie bei video_figur_loeschen); ihre Haus-Figuren werden frei (ohne Besitzer, freigegeben). Ohne eigenen
--      Zaehler: die Antwort behaelt genau die Schluessel aus 108 (verify_108 prueft sie).
--  10) Regel mandanten_id_nicht_allgemein an den Marken (die Kennung allgemein ist fuer Skills aller Marken
--      reserviert), zuletzt vor COMMIT; ob es schon eine solche Marke gibt, prueft 0) ganz vorn.
-- Sperrreihenfolge wie 110: wer schreibt, haelt zuerst die Marke (FOR NO KEY UPDATE); die Grenzen zaehlen darum ohne
--   Wettlauf. video_gemeldet_setzen haelt je Art eine Advisory-Sperre (zwei Meldungen derselben Art nacheinander).
-- Ablehnungen: RAISE EXCEPTION ohne eigenen ERRCODE (P0001) wie 110, ganze Saetze fuer die Markenseite; die Klasse steht
--   vorn: "Video-Setup: ...", "Meldung: ...", "Figuren: ...", dazu "Unbekannte oder inaktive Marke" und
--   "Ohne Namen kein Speichern".
-- Rechte: wie 116 (Arbeiter-Funktionen) und 110 (Pult-Funktionen), beide gleich: die Marketing-API verbindet als
--   Besitzer (supabase_admin); jede neue Funktion ist mit REVOKE ... FROM PUBLIC fuer alle anderen zu, kein GRANT, kein
--   SECURITY DEFINER. Die vier neuen Tabellen wie video_hf_clips (102): REVOKE ALL FROM PUBLIC, anon, authenticated,
--   sales_app. Die Loesch-Funktion behaelt ihre Rechte wie in 110 (kein REVOKE, kein GRANT).
-- Sperren an vorhandenen Tabellen; jede gilt vom Befehl bis COMMIT, also bis zum Ende von 117:
--   ACCESS EXCLUSIVE (auch Lesen wartet): marketing.video_szenen ab ADD COLUMN figur (auch beim zweiten Lauf, wenn
--   die Spalte schon da ist), marketing.mandanten erst ab der Regel mandanten_id_nicht_allgemein, den letzten
--   Anweisungen vor COMMIT. SHARE ROW EXCLUSIVE (Schreiben wartet, Lesen nicht): marketing.mandanten durch die
--   Fremdschluessel von video_figuren, video_setup und video_figur_vorschlaege, nur beim ersten Lauf (danach legt
--   CREATE TABLE IF NOT EXISTS nichts an). Die Pruefung 0) liest mandanten nur.
-- Sperrfrist: lock_timeout 5 s wie 116; laeuft sie bei einem Befehl ab, bricht 117 als Ganzes ab und kann
--   wiederholt werden. Das Zeitfenster zum Einspielen nach der ganzen Migration waehlen: bis COMMIT warten Arbeiter,
--   die video_szenen schreiben oder lesen, am Ende auch jedes Lesen der Marken.
-- Verklemmung: 117 haelt video_szenen exklusiv und verlangt zuletzt die exklusive Sperre an den Marken; haelt eine
--   andere Transaktion eine Marke und wartet auf video_szenen, bricht die Datenbank eine der beiden ab (Deadlock),
--   nichts bleibt halb, und 117 laesst sich wiederholen.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 0) Kennung allgemein: zuerst geprueft, damit 117 mit einem klaren Satz abbricht statt am CHECK am Ende
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'allgemein') THEN
    RAISE EXCEPTION 'Eine Marke trägt die Kennung allgemein. Dieser Name ist für Skills aller Marken reserviert. 117 wird nicht eingespielt.';
  END IF;
END $$;

-- 1) Figuren
CREATE TABLE IF NOT EXISTS marketing.video_figuren (
    kennung      text PRIMARY KEY CONSTRAINT video_figuren_kennung_chk CHECK (kennung ~ '^[a-z0-9_]{1,30}$'),
    name         text NOT NULL CONSTRAINT video_figuren_name_chk CHECK (char_length(btrim(name)) BETWEEN 1 AND 60),
    besitzer     text REFERENCES marketing.mandanten(id),
    freigegeben  boolean NOT NULL DEFAULT false,
    art          text NOT NULL DEFAULT 'mundbilder' CONSTRAINT video_figuren_art_chk CHECK (art IN ('mundbilder')),
    quelle       text NOT NULL CONSTRAINT video_figuren_quelle_chk CHECK (quelle IN ('haus', 'ablage')),
    -- Text hinter dem Namen; leer heisst kein Schild
    schild       text NOT NULL DEFAULT 'KI-Figur' CONSTRAINT video_figuren_schild_chk CHECK (char_length(schild) <= 40),
    -- Zeile fuer die Videobeschreibung (bei tux die Nennung des Urhebers)
    nennung      text NOT NULL DEFAULT '' CONSTRAINT video_figuren_nennung_chk CHECK (char_length(nennung) <= 200),
    -- Pruefsumme der Bilder; aendert sie sich, holt der Arbeiter die Bilder neu (haus: leer, Bilder im Repository)
    fassung      text NOT NULL DEFAULT '',
    bilder       smallint NOT NULL CONSTRAINT video_figuren_bilder_chk CHECK (bilder IN (1, 3)),
    angelegt_am  timestamptz NOT NULL DEFAULT now(),
    angelegt_von text NOT NULL,
    CONSTRAINT video_figuren_besitzer_chk CHECK (besitzer IS NOT NULL OR quelle = 'haus'),
    CONSTRAINT video_figuren_fassung_chk CHECK (fassung ~ '^[0-9a-f]{64}$' OR (quelle = 'haus' AND fassung = ''))
);
CREATE INDEX IF NOT EXISTS video_figuren_besitzer_idx ON marketing.video_figuren (besitzer);

-- 2) Setup je Marke
CREATE TABLE IF NOT EXISTS marketing.video_setup (
    mandant       text PRIMARY KEY REFERENCES marketing.mandanten(id),
    foliensatz    text CONSTRAINT video_setup_foliensatz_chk CHECK (foliensatz ~ '^[a-z0-9][a-z0-9_-]{0,39}$'),
    figur         text REFERENCES marketing.video_figuren(kennung) ON DELETE SET NULL,
    ohne_figur    boolean NOT NULL DEFAULT false,
    -- Kennung einer gewaehlten Figur, die geloescht wurde (Figur oder ihre Marke); NULL im Normalfall. Damit sieht
    -- die Marke den Hinweis figur_nicht_mehr_erlaubt, bis sie neu speichert.
    figur_verloren text,
    stimme        text CONSTRAINT video_setup_stimme_chk
                  CHECK (stimme ~ '^[a-z0-9][a-z0-9_-]{0,31}$' OR stimme ~ '^konto:[A-Za-z0-9]{8,64}$'),
    -- Zuteilung des Betreibers (video_setup_ordner_zuteilen); NULL bei ordner_von/ordner_am: nie zugeteilt
    bild_ordner   text[] NOT NULL DEFAULT '{}',
    code_ordner   text[] NOT NULL DEFAULT '{}',
    ordner_von    text,
    ordner_am     timestamptz,
    skills        jsonb NOT NULL DEFAULT '{}'::jsonb
                  CONSTRAINT video_setup_skills_chk CHECK (jsonb_typeof(skills) = 'object'),
    geaendert_am  timestamptz NOT NULL DEFAULT now(),
    geaendert_von text NOT NULL,
    CONSTRAINT video_setup_figur_chk CHECK (NOT (ohne_figur AND figur IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS video_setup_figur_idx ON marketing.video_setup (figur);

-- 3) Gemeldete Auswahl des PCs
CREATE TABLE IF NOT EXISTS marketing.video_gemeldet (
    art         text NOT NULL CONSTRAINT video_gemeldet_art_chk
                CHECK (art IN ('stimme', 'bild_ordner', 'code_ordner', 'foliensatz')),
    kennung     text NOT NULL,
    name        text NOT NULL,
    angaben     jsonb NOT NULL DEFAULT '{}'::jsonb
                CONSTRAINT video_gemeldet_angaben_chk CHECK (jsonb_typeof(angaben) = 'object'),
    gemeldet_am timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (art, kennung)
);

-- 4) Vorschlaege des Agenten fuer eine Figur
CREATE TABLE IF NOT EXISTS marketing.video_figur_vorschlaege (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mandant       text NOT NULL REFERENCES marketing.mandanten(id),
    beschreibung  text NOT NULL CONSTRAINT video_figur_vorschlaege_beschreibung_chk
                  CHECK (char_length(btrim(beschreibung)) BETWEEN 1 AND 1000),
    wozu          text NOT NULL DEFAULT '' CONSTRAINT video_figur_vorschlaege_wozu_chk CHECK (char_length(wozu) <= 300),
    preis_hinweis text NOT NULL DEFAULT ''
                  CONSTRAINT video_figur_vorschlaege_preis_chk CHECK (char_length(preis_hinweis) <= 100),
    stand         text NOT NULL DEFAULT 'offen'
                  CONSTRAINT video_figur_vorschlaege_stand_chk CHECK (stand IN ('offen', 'verworfen', 'erledigt')),
    angelegt_am   timestamptz NOT NULL DEFAULT now(),
    von           text NOT NULL
);
CREATE INDEX IF NOT EXISTS video_figur_vorschlaege_mandant_stand_idx
  ON marketing.video_figur_vorschlaege (mandant, stand);

-- 5) Figur je Clip (NULL: ohne Figur gebaut oder vor 117)
ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS figur text;

-- Startwert: die heutige Figur, fuer alle Marken waehlbar. Den Besitzer traegt ein Schritt der Ausroll-Liste ein.
INSERT INTO marketing.video_figuren (kennung, name, besitzer, freigegeben, art, quelle, schild, nennung, fassung, bilder,
                                     angelegt_von)
VALUES ('tux', 'Tux', NULL, true, 'mundbilder', 'haus', 'KI-Figur', 'Tux von Larry Ewing', '', 3, 'Migration 117')
ON CONFLICT (kennung) DO NOTHING;

-- 6) Darf die Marke die Figur nutzen? Besitzer, freigegeben oder ohne Besitzer.
CREATE OR REPLACE FUNCTION marketing.video_figur_nutzbar(p_kennung text, p_mandant text) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT 1 FROM marketing.video_figuren
                    WHERE kennung = p_kennung AND (besitzer IS NULL OR besitzer = p_mandant OR freigegeben));
$$;

-- Darf die Marke einen gemeldeten Foliensatz (Skill) waehlen? Er gehoert allen oder ihr. Die Foliensaetze des Hauses
-- sind nie gemeldet und stehen hier nicht.
CREATE OR REPLACE FUNCTION marketing.video_foliensatz_sichtbar(p_mandant text, p_name text) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT 1 FROM marketing.video_gemeldet
                    WHERE art = 'foliensatz' AND kennung = p_name AND angaben->>'mandant' IN ('allgemein', p_mandant));
$$;

-- Setup einer Marke lesen. Ohne Zeile lauter Leerwerte; nur lesen, keine Sperre. Was die Marke nicht (mehr) nutzen
-- darf, fehlt in der Rueckgabe und steht als Hinweis da (ohne Namen); die gespeicherte Wahl bleibt.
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
                                          'bilder', v_f.bilder);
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

-- Ein frueher Stand dieses Zweigs legte video_setup_speichern mit den Ordnern an (acht Parameter). CREATE OR REPLACE
-- ersetzt nur dieselbe Signatur; ohne dieses DROP blieben in einer schon geprobten Datenbank zwei Fassungen stehen,
-- und die alte setzte weiter Ordner.
DROP FUNCTION IF EXISTS marketing.video_setup_speichern(text, text, text, boolean, text, text[], text[], text);

-- Setup speichern (Markenseite). Ueberschreibt Foliensatz, Figur und Stimme; Skills und die zugeteilten Ordner
-- (mit ordner_von, ordner_am) bleiben, beim ersten Speichern sind die Ordner leer. Rueckgabe wie video_setup_lesen.
CREATE OR REPLACE FUNCTION marketing.video_setup_speichern(p_mandant text, p_foliensatz text, p_figur text, p_ohne_figur boolean, p_stimme text,
    p_von text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_von text := btrim(coalesce(p_von, ''));
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    IF v_von = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    -- Foliensatz: einer des Hauses oder ein fuer die Marke sichtbarer Skill; ein fremder bekommt denselben Satz wie
    -- ein nie gemeldeter
    IF p_foliensatz IS NOT NULL AND p_foliensatz NOT IN ('standard', 'erklaer')
       AND NOT marketing.video_foliensatz_sichtbar(p_mandant, p_foliensatz) THEN
        RAISE EXCEPTION 'Video-Setup: Unbekannter Foliensatz.'; END IF;
    IF p_figur IS NOT NULL AND coalesce(p_ohne_figur, false) THEN
        RAISE EXCEPTION 'Video-Setup: Entweder eine Figur oder ohne Figur.'; END IF;
    IF p_figur IS NOT NULL AND NOT marketing.video_figur_nutzbar(p_figur, p_mandant) THEN
        RAISE EXCEPTION 'Video-Setup: Diese Figur ist für die Marke nicht wählbar.'; END IF;
    -- Stimme: ein Name wie im Startskript oder eine gemeldete Stimme des Kontos; die gespeicherte Stimme der Marke
    -- unveraendert auch dann, wenn der PC sie nicht mehr meldet (Hinweis stimme_nicht_gemeldet beim Lesen)
    IF p_stimme IS NOT NULL AND p_stimme !~ '^[a-z0-9][a-z0-9_-]{0,31}$'
       AND NOT (p_stimme ~ '^konto:' AND EXISTS (SELECT 1 FROM marketing.video_gemeldet
                                                  WHERE art = 'stimme' AND kennung = substr(p_stimme, 7)))
       AND p_stimme IS DISTINCT FROM (SELECT stimme FROM marketing.video_setup WHERE mandant = p_mandant) THEN
        RAISE EXCEPTION 'Video-Setup: Unbekannte Stimme.'; END IF;
    -- figur_verloren immer leer: wer speichert, hat den Hinweis gesehen
    INSERT INTO marketing.video_setup (mandant, foliensatz, figur, ohne_figur, figur_verloren, stimme, geaendert_am,
                                       geaendert_von)
    VALUES (p_mandant, p_foliensatz, p_figur, coalesce(p_ohne_figur, false), NULL, p_stimme, now(), v_von)
    ON CONFLICT (mandant) DO UPDATE
       SET foliensatz = EXCLUDED.foliensatz, figur = EXCLUDED.figur, ohne_figur = EXCLUDED.ohne_figur,
           figur_verloren = NULL, stimme = EXCLUDED.stimme, geaendert_am = now(),
           geaendert_von = EXCLUDED.geaendert_von;
    RETURN marketing.video_setup_lesen(p_mandant);
END $$;

-- Ordner einer Marke zuteilen (Betreiber, beim Ausrollen von Hand; keine Route der API). Setzt beide Listen samt
-- ordner_von und ordner_am, sonst nichts; ohne Setup entsteht die Zeile mit Leerwerten. Nur Namen, die der Rechner
-- fuer ihre Art gemeldet hat. Rechte wie die Nachbarn: REVOKE ALL FROM PUBLIC, kein GRANT; damit ruft sie nur die
-- Rolle, mit der der Betreiber beim Ausrollen an der Datenbank arbeitet und mit der die API verbindet (Besitzer).
-- Rueckgabe wie video_setup_lesen.
CREATE OR REPLACE FUNCTION marketing.video_setup_ordner_zuteilen(p_mandant text, p_bild_ordner text[], p_code_ordner text[],
    p_von text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_von text := btrim(coalesce(p_von, ''));
    v_bild text[];
    v_code text[];
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    IF v_von = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    IF EXISTS (SELECT 1 FROM unnest(coalesce(p_bild_ordner, '{}')) o
                WHERE o IS NULL OR o !~ '^[a-z0-9_]{1,30}$'
                   OR NOT EXISTS (SELECT 1 FROM marketing.video_gemeldet WHERE art = 'bild_ordner' AND kennung = o))
       OR EXISTS (SELECT 1 FROM unnest(coalesce(p_code_ordner, '{}')) o
                   WHERE o IS NULL OR o !~ '^[a-z0-9_]{1,30}$'
                      OR NOT EXISTS (SELECT 1 FROM marketing.video_gemeldet WHERE art = 'code_ordner' AND kennung = o))
    THEN
        RAISE EXCEPTION 'Video-Setup: Ungültiger Ordner-Name.'; END IF;
    v_bild := ARRAY(SELECT DISTINCT o FROM unnest(coalesce(p_bild_ordner, '{}')) o ORDER BY o);
    v_code := ARRAY(SELECT DISTINCT o FROM unnest(coalesce(p_code_ordner, '{}')) o ORDER BY o);
    IF cardinality(v_bild) > 20 OR cardinality(v_code) > 20 THEN
        RAISE EXCEPTION 'Video-Setup: Höchstens 20 Ordner je Art.'; END IF;
    -- geaendert_am/geaendert_von nur beim Anlegen der Zeile: sie gehoeren zum Speichern der Marke
    INSERT INTO marketing.video_setup (mandant, bild_ordner, code_ordner, ordner_von, ordner_am, geaendert_am,
                                       geaendert_von)
    VALUES (p_mandant, v_bild, v_code, v_von, now(), now(), v_von)
    ON CONFLICT (mandant) DO UPDATE
       SET bild_ordner = EXCLUDED.bild_ordner, code_ordner = EXCLUDED.code_ordner, ordner_von = EXCLUDED.ordner_von,
           ordner_am = EXCLUDED.ordner_am;
    RETURN marketing.video_setup_lesen(p_mandant);
END $$;

-- Standard-Skill der Marke fuer ein Format setzen (NULL loescht den Eintrag); nur ein fuer die Marke sichtbarer
-- Skill, sonst derselbe Satz wie fuer einen nicht gemeldeten Foliensatz. Rueckgabe wie video_setup_lesen.
CREATE OR REPLACE FUNCTION marketing.video_setup_skill_setzen(p_mandant text, p_format text, p_skill text, p_von text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_von text := btrim(coalesce(p_von, ''));
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    IF v_von = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    IF p_format IS NULL OR p_format NOT IN ('erklaervideo', 'reel', 'podcast') THEN
        RAISE EXCEPTION 'Video-Setup: Unbekanntes Format.'; END IF;
    IF p_skill IS NOT NULL AND (p_skill !~ '^[a-z0-9][a-z0-9_-]{0,39}$' OR p_skill IN ('standard', 'erklaer')) THEN
        RAISE EXCEPTION 'Video-Setup: Ungültiger Skill-Name.'; END IF;
    IF p_skill IS NOT NULL AND NOT marketing.video_foliensatz_sichtbar(p_mandant, p_skill) THEN
        RAISE EXCEPTION 'Video-Setup: Unbekannter Foliensatz.'; END IF;
    INSERT INTO marketing.video_setup AS s (mandant, skills, geaendert_am, geaendert_von)
    VALUES (p_mandant, CASE WHEN p_skill IS NULL THEN '{}'::jsonb ELSE jsonb_build_object(p_format, p_skill) END,
            now(), v_von)
    ON CONFLICT (mandant) DO UPDATE
       SET skills = CASE WHEN p_skill IS NULL THEN s.skills - p_format
                         ELSE s.skills || jsonb_build_object(p_format, p_skill) END,
           geaendert_am = now(), geaendert_von = v_von;
    RETURN marketing.video_setup_lesen(p_mandant);
END $$;

-- 7) Meldung des PCs: ersetzt alle Zeilen der Art in einem Zug. Eintrag {kennung, name, angaben}; ohne name gilt
--    die Kennung. Rueckgabe: Zahl der Eintraege.
CREATE OR REPLACE FUNCTION marketing.video_gemeldet_setzen(p_art text, p_eintraege jsonb) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
    v_grenze int;
    v_muster text;
    v_felder text[];
    v_e jsonb;
    v_kennung text;
    v_name text;
    v_angaben jsonb;
    v_neu jsonb := '[]'::jsonb;
BEGIN
    CASE p_art
        WHEN 'stimme' THEN
            v_grenze := 500; v_muster := '^[A-Za-z0-9]{8,64}$'; v_felder := ARRAY['art', 'sprache', 'probe'];
        WHEN 'bild_ordner', 'code_ordner' THEN
            v_grenze := 50; v_muster := '^[a-z0-9_]{1,30}$'; v_felder := '{}';
        WHEN 'foliensatz' THEN
            v_grenze := 100; v_muster := '^[a-z0-9][a-z0-9_-]{0,39}$';
            v_felder := ARRAY['format', 'fuehrt_zu', 'mandant'];
        ELSE
            RAISE EXCEPTION 'Meldung: Unbekannte Art.';
    END CASE;
    IF jsonb_typeof(p_eintraege) IS DISTINCT FROM 'array' THEN RAISE EXCEPTION 'Meldung: Ungültiger Eintrag.'; END IF;
    IF jsonb_array_length(p_eintraege) > v_grenze THEN RAISE EXCEPTION 'Meldung: Zu viele Einträge.'; END IF;
    FOR v_e IN SELECT x FROM jsonb_array_elements(p_eintraege) x LOOP
        IF jsonb_typeof(v_e) IS DISTINCT FROM 'object' THEN RAISE EXCEPTION 'Meldung: Ungültiger Eintrag.'; END IF;
        v_kennung := CASE WHEN jsonb_typeof(v_e->'kennung') = 'string' THEN v_e->>'kennung' END;
        v_name := CASE WHEN coalesce(jsonb_typeof(v_e->'name'), 'null') = 'null' THEN v_kennung
                       WHEN jsonb_typeof(v_e->'name') = 'string' THEN btrim(v_e->>'name') END;
        v_angaben := CASE WHEN coalesce(jsonb_typeof(v_e->'angaben'), 'null') = 'null' THEN '{}'::jsonb
                          ELSE v_e->'angaben' END;
        IF v_kennung IS NULL OR v_kennung !~ v_muster
           OR (p_art = 'foliensatz' AND v_kennung IN ('standard', 'erklaer'))
           OR v_name IS NULL OR char_length(v_name) NOT BETWEEN 1 AND 60
           OR jsonb_typeof(v_angaben) <> 'object'
           OR EXISTS (SELECT 1 FROM jsonb_each(v_angaben) a
                       WHERE NOT (a.key = ANY (v_felder)) OR jsonb_typeof(a.value) <> 'string')
           OR char_length(coalesce(v_angaben->>'art', '')) > 40
           OR char_length(coalesce(v_angaben->>'sprache', '')) > 40
           -- Hoerprobe: leer oder https, hoechstens 500 Zeichen (die API holt sie nur von erlaubten Rechnern)
           OR NOT (coalesce(v_angaben->>'probe', '') = ''
                   OR (char_length(v_angaben->>'probe') <= 500 AND v_angaben->>'probe' ~ '^https://\S+$'))
           OR (v_angaben ? 'format' AND v_angaben->>'format' NOT IN ('erklaervideo', 'reel', 'podcast'))
           OR char_length(coalesce(v_angaben->>'fuehrt_zu', '')) > 200
           -- Foliensatz: wem er gehoert, Pflicht; 'allgemein' (alle) oder eine Kennung wie die einer Marke (Muster der
           -- API fuer Marken; 'allgemein' passt hinein), die Marke muss nicht bestehen
           OR (p_art = 'foliensatz' AND coalesce(v_angaben->>'mandant', '') !~ '^[a-z][a-z0-9_-]{0,40}$') THEN
            RAISE EXCEPTION 'Meldung: Ungültiger Eintrag.';
        END IF;
        v_neu := v_neu || jsonb_build_array(jsonb_build_object('kennung', v_kennung, 'name', v_name,
                                                               'angaben', v_angaben));
    END LOOP;
    IF (SELECT count(DISTINCT x->>'kennung') FROM jsonb_array_elements(v_neu) x) <> jsonb_array_length(v_neu) THEN
        RAISE EXCEPTION 'Meldung: Ungültiger Eintrag.'; END IF;
    PERFORM pg_advisory_xact_lock(hashtext('marketing.video_gemeldet'), hashtext(p_art));
    DELETE FROM marketing.video_gemeldet WHERE art = p_art;
    INSERT INTO marketing.video_gemeldet (art, kennung, name, angaben, gemeldet_am)
    SELECT p_art, x->>'kennung', x->>'name', x->'angaben', now() FROM jsonb_array_elements(v_neu) x;
    RETURN jsonb_array_length(v_neu);
END $$;

-- 8) Figuren einer Marke: eigene (mit gewaehlt_von = Zahl anderer Marken, die sie gewaehlt haben), waehlbare fremde
--    und offene Vorschlaege. Je Figur eigen (true nur bei den eigenen); wem eine fremde gehoert, steht nie darin.
--    Nur lesen.
CREATE OR REPLACE FUNCTION marketing.video_figuren_fuer(p_mandant text) RETURNS jsonb
LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'eigene', coalesce((SELECT jsonb_agg(jsonb_build_object(
                                'kennung', f.kennung, 'name', f.name, 'schild', f.schild, 'nennung', f.nennung,
                                'quelle', f.quelle, 'fassung', f.fassung, 'bilder', f.bilder, 'eigen', true,
                                'freigegeben', f.freigegeben,
                                'gewaehlt_von', (SELECT count(*) FROM marketing.video_setup s
                                                  WHERE s.figur = f.kennung AND s.mandant <> p_mandant))
                                ORDER BY f.angelegt_am, f.kennung)
                              FROM marketing.video_figuren f WHERE f.besitzer = p_mandant), '[]'::jsonb),
        'waehlbar', coalesce((SELECT jsonb_agg(jsonb_build_object(
                                  'kennung', f.kennung, 'name', f.name, 'schild', f.schild, 'nennung', f.nennung,
                                  'quelle', f.quelle, 'fassung', f.fassung, 'bilder', f.bilder, 'eigen', false)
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

-- Eigene Figur anlegen (Quelle ablage, nicht freigegeben). Die Bilder legt die API vorher in ihre Ablage.
CREATE OR REPLACE FUNCTION marketing.video_figur_anlegen(p_kennung text, p_name text, p_besitzer text, p_bilder smallint,
    p_fassung text, p_schild text, p_von text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
    v_name text := btrim(coalesce(p_name, ''));
    v_schild text := coalesce(btrim(p_schild), 'KI-Figur');
    v_von text := btrim(coalesce(p_von, ''));
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = p_besitzer AND aktiv FOR NO KEY UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    IF v_von = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    IF p_kennung IS NULL OR p_kennung !~ '^[a-z0-9_]{1,30}$' THEN RAISE EXCEPTION 'Figuren: Ungültige Kennung.'; END IF;
    IF char_length(v_name) NOT BETWEEN 1 AND 60 OR p_bilder IS NULL OR p_bilder NOT IN (1, 3)
       OR p_fassung IS NULL OR p_fassung !~ '^[0-9a-f]{64}$' OR char_length(v_schild) > 40 THEN
        RAISE EXCEPTION 'Figuren: Ungültige Angaben.'; END IF;
    IF EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = p_kennung) THEN
        RAISE EXCEPTION 'Figuren: Diese Kennung ist schon vergeben.'; END IF;
    IF (SELECT count(*) FROM marketing.video_figuren WHERE besitzer = p_besitzer AND quelle = 'ablage') >= 20 THEN
        RAISE EXCEPTION 'Figuren: Höchstens 20 eigene Figuren je Marke.'; END IF;
    INSERT INTO marketing.video_figuren (kennung, name, besitzer, freigegeben, art, quelle, schild, nennung, fassung,
                                         bilder, angelegt_von)
    VALUES (p_kennung, v_name, p_besitzer, false, 'mundbilder', 'ablage', v_schild, '', p_fassung, p_bilder, v_von)
    ON CONFLICT (kennung) DO NOTHING;
    -- dieselbe Kennung kann zwischen Pruefung und Einfuegen von einer anderen Marke gekommen sein
    IF NOT FOUND THEN RAISE EXCEPTION 'Figuren: Diese Kennung ist schon vergeben.'; END IF;
    RETURN p_kennung;
END $$;

-- Freigabe fuer andere Marken setzen oder zuruecknehmen (nur der Besitzer). Rueckgabe: Zahl der anderen Marken, die
-- die Figur gerade gewaehlt haben.
CREATE OR REPLACE FUNCTION marketing.video_figur_freigabe_setzen(p_kennung text, p_besitzer text, p_freigegeben boolean,
    p_von text) RETURNS integer
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = p_besitzer AND aktiv FOR NO KEY UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    IF btrim(coalesce(p_von, '')) = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    IF p_freigegeben IS NULL THEN RAISE EXCEPTION 'Figuren: Ungültige Angaben.'; END IF;
    UPDATE marketing.video_figuren SET freigegeben = p_freigegeben
     WHERE kennung = p_kennung AND besitzer = p_besitzer;
    IF NOT FOUND THEN RAISE EXCEPTION 'Figuren: Unbekannte Figur oder nicht die eigene.'; END IF;
    RETURN (SELECT count(*) FROM marketing.video_setup WHERE figur = p_kennung AND mandant <> p_besitzer);
END $$;

-- Eigene Figur loeschen (nur der Besitzer, nur Quelle ablage). Jede Wahl dieser Figur wird leer (ON DELETE SET NULL);
-- bei anderen Marken steht die Kennung vorher in figur_verloren (Hinweis beim Lesen).
-- Rueckgabe: Zahl der anderen Marken, die sie gewaehlt hatten.
CREATE OR REPLACE FUNCTION marketing.video_figur_loeschen(p_kennung text, p_besitzer text, p_von text) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
    v_f marketing.video_figuren;
    v_n int;
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = p_besitzer AND aktiv FOR NO KEY UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    IF btrim(coalesce(p_von, '')) = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    SELECT * INTO v_f FROM marketing.video_figuren WHERE kennung = p_kennung AND besitzer = p_besitzer FOR UPDATE;
    IF v_f.kennung IS NULL THEN RAISE EXCEPTION 'Figuren: Unbekannte Figur oder nicht die eigene.'; END IF;
    IF v_f.quelle <> 'ablage' THEN RAISE EXCEPTION 'Figuren: Eine Figur des Hauses lässt sich nicht löschen.'; END IF;
    -- die Figurzeile ist gesperrt: eine Wahl, die jetzt noch gespeichert wird, wartet und scheitert am Fremdschluessel
    UPDATE marketing.video_setup SET figur_verloren = p_kennung WHERE figur = p_kennung AND mandant <> p_besitzer;
    GET DIAGNOSTICS v_n = ROW_COUNT;
    DELETE FROM marketing.video_figuren WHERE kennung = p_kennung;
    RETURN v_n;
END $$;

-- Besitzer einer Figur des Hauses eintragen (Ausroll-Liste) oder mit NULL wieder entfernen. Nur Quelle haus; sonst
-- false.
CREATE OR REPLACE FUNCTION marketing.video_figur_besitzer_setzen(p_kennung text, p_besitzer text, p_freigegeben boolean,
    p_von text) RETURNS boolean
LANGUAGE plpgsql AS $$
BEGIN
    IF btrim(coalesce(p_von, '')) = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    IF p_besitzer IS NOT NULL THEN
        PERFORM 1 FROM marketing.mandanten WHERE id = p_besitzer AND aktiv FOR NO KEY UPDATE;
        IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    END IF;
    IF p_freigegeben IS NULL THEN RAISE EXCEPTION 'Figuren: Ungültige Angaben.'; END IF;
    UPDATE marketing.video_figuren SET besitzer = p_besitzer, freigegeben = p_freigegeben
     WHERE kennung = p_kennung AND quelle = 'haus';
    RETURN FOUND;
END $$;

-- Vorschlag des Agenten fuer eine Figur ablegen (bestellt nichts). Hoechstens 20 offene je Marke.
CREATE OR REPLACE FUNCTION marketing.video_figur_vorschlag_anlegen(p_mandant text, p_beschreibung text, p_wozu text,
    p_preis_hinweis text, p_von text) RETURNS uuid
LANGUAGE plpgsql AS $$
DECLARE
    v_beschreibung text := btrim(coalesce(p_beschreibung, ''));
    v_wozu text := btrim(coalesce(p_wozu, ''));
    v_preis text := btrim(coalesce(p_preis_hinweis, ''));
    v_von text := btrim(coalesce(p_von, ''));
    v_id uuid;
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    IF v_von = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    IF char_length(v_beschreibung) NOT BETWEEN 1 AND 1000 OR char_length(v_wozu) > 300
       OR char_length(v_preis) > 100 THEN
        RAISE EXCEPTION 'Figuren: Ungültiger Vorschlag.'; END IF;
    IF (SELECT count(*) FROM marketing.video_figur_vorschlaege WHERE mandant = p_mandant AND stand = 'offen') >= 20 THEN
        RAISE EXCEPTION 'Figuren: Höchstens 20 offene Vorschläge je Marke.'; END IF;
    INSERT INTO marketing.video_figur_vorschlaege (mandant, beschreibung, wozu, preis_hinweis, von)
    VALUES (p_mandant, v_beschreibung, v_wozu, v_preis, v_von)
    RETURNING id INTO v_id;
    RETURN v_id;
END $$;

-- Vorschlag verwerfen oder erledigen (nur ein offener der eigenen Marke; sonst false).
CREATE OR REPLACE FUNCTION marketing.video_figur_vorschlag_stand(p_id uuid, p_mandant text, p_stand text, p_von text) RETURNS boolean
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Marke'; END IF;
    IF btrim(coalesce(p_von, '')) = '' THEN RAISE EXCEPTION 'Ohne Namen kein Speichern'; END IF;
    IF p_stand IS NULL OR p_stand NOT IN ('verworfen', 'erledigt') THEN
        RAISE EXCEPTION 'Figuren: Unbekannter Stand.'; END IF;
    UPDATE marketing.video_figur_vorschlaege SET stand = p_stand
     WHERE id = p_id AND mandant = p_mandant AND stand = 'offen';
    RETURN FOUND;
END $$;

-- Figur des Clips melden (Arbeiter, nach video_szene_clip_setzen): nur fuer die aktuelle Variante einer Szene mit
-- Clip; NULL heisst ohne Figur gebaut. Aendert nur die Figur, nie Stand, Variante oder Clip.
CREATE OR REPLACE FUNCTION marketing.video_clip_figur_setzen(p_szene uuid, p_variante integer, p_figur text) RETURNS boolean
LANGUAGE plpgsql AS $$
BEGIN
    IF p_figur IS NOT NULL AND p_figur !~ '^[a-z0-9_]{1,30}$' THEN RETURN false; END IF;
    UPDATE marketing.video_szenen SET figur = p_figur
     WHERE id = p_szene AND variante = p_variante AND clip_datei IS NOT NULL;
    RETURN FOUND;
END $$;

-- Rechte: die neuen Funktionen und Tabellen bewusst zu fuer alle ausser dem Besitzer (die Marketing-API).
REVOKE ALL ON FUNCTION marketing.video_figur_nutzbar(text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_foliensatz_sichtbar(text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_setup_lesen(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_setup_speichern(text, text, text, boolean, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_setup_ordner_zuteilen(text, text[], text[], text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_setup_skill_setzen(text, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_gemeldet_setzen(text, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_figuren_fuer(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_figur_anlegen(text, text, text, smallint, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_figur_freigabe_setzen(text, text, boolean, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_figur_loeschen(text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_figur_besitzer_setzen(text, text, boolean, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_figur_vorschlag_anlegen(text, text, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_figur_vorschlag_stand(uuid, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_clip_figur_setzen(uuid, integer, text) FROM PUBLIC;
REVOKE ALL ON TABLE marketing.video_figuren FROM PUBLIC, anon, authenticated, sales_app;
REVOKE ALL ON TABLE marketing.video_setup FROM PUBLIC, anon, authenticated, sales_app;
REVOKE ALL ON TABLE marketing.video_gemeldet FROM PUBLIC, anon, authenticated, sales_app;
REVOKE ALL ON TABLE marketing.video_figur_vorschlaege FROM PUBLIC, anon, authenticated, sales_app;

-- 9) Marke loeschen: Rumpf aus 110 woertlich, dazu gehen Setup, Vorschlaege und Ablage-Figuren der Marke direkt vor der
--    Marke mit, ihre Haus-Figuren werden frei. Rechte wie 110 (kein REVOKE, kein GRANT).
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

-- 10) Regel an den Marken. In der Meldung der Skills heisst mandant 'allgemein' "fuer alle Marken", eine Marke dieses
-- Namens saehe darum die Skills aller Marken; der CHECK haelt jede Marke mit dieser Kennung fern, beim Anlegen wie beim
-- Umbenennen. Er steht am Ende, weil DROP/ADD CONSTRAINT die Marken mit ACCESS EXCLUSIVE sperren und die Sperre bis
-- COMMIT gilt: so wartet das Lesen der Marken nur waehrend dieser letzten Anweisungen.
ALTER TABLE marketing.mandanten DROP CONSTRAINT IF EXISTS mandanten_id_nicht_allgemein;
ALTER TABLE marketing.mandanten ADD CONSTRAINT mandanten_id_nicht_allgemein
  CHECK (id <> 'allgemein');

COMMIT;
