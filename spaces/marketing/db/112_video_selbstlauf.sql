-- RUNBOOK: nach 110 (unabhängig von 111). Idempotent, eine Transaktion. Danach verify_112 (in ROLLBACK).
-- 096, 098, 099, 101 und 102 nie erneut einspielen ohne danach 112.
-- 112: Video-Werkbank im Selbstlauf (Spec docs/superpowers/specs/2026-12-10-werkbank-selbstlauf-design.md, 5.2/5.3).
-- Teil A:
--   * video_entscheiden kennt den Weg 'selbst' (der Arbeiter sagt passt; Endstand wie bei 'rowboat'). Szenen aus
--     der Gliederung beginnen mit variante = video_werke.variante_ab.
--   * video_selbst_entscheiden: alle lebenden Vorschlaege eines Werks mit passt/selbst (Nachholung je Takt).
--   * Das Rohvideo bleibt in Marketing: video_fertig_setzen laesst den Auftrag auf werkbank; erst video_an_sales
--     setzt werkbank -> erzeugt, und nur fuer die aktuelle Fassung.
--   * Rueckweg: Nimmt kein Kanal das Video, darf Sales erzeugt -> werkbank setzen (nur art video).
--   * video_hf_abschalten: Higgsfield-Uebergaenge eines Werks werden Blenden (einmaliger Schritt beim Ausrollen).
--   * Spalten fuer Teil B: aufrufe_basis, alte_szenen, variante_ab (video_werke), wunsch_entwurf (video_szenen).
-- Teil B (Spec 5.4 und 8):
--   * video_szene_wunsch_entwurf: Wunsch je Szene sammeln, ohne etwas auszuloesen.
--   * video_szene_neu_mit_wunsch: eine Szene in jedem Stand mit Wunsch neu schreiben lassen.
--   * video_verbessern: alle Entwuerfe auf einmal anwenden (atomar), danach beginnt eine neue Fassung.
--   * video_ganz_neu: alte Szenen sichern und loeschen, die Gliederung mit Wunsch zurueck auf geplant.
--   * Nach dem Senden ist das Video zu: alle vier lehnen ab, Sales darf nicht mehr erzeugt -> werkbank.
-- Abschluss (letzte Pruefung):
--   * sales_video_senden: Sales markiert den Versand (gesendet = true), bevor ein Entwurf hinausgeht, und nur in
--     wartet_freigabe. Die Zeilensperre ordnet das gegen neu_mit_wunsch und ganz_neu (die sperren dieselbe Zeile).
--   * Ging trotzdem ein Entwurf hinaus, waehrend das Video in der Werkbank lag: Sales setzt werkbank -> fertig.
--   * ablaufen laesst offene Video-Auftraege stehen; _vergeben gibt sie auch nach Fristende noch heraus, mit neuer
--     Frist ab dem Vergeben.
-- Die Marketing-API verbindet als supabase_admin; kein Grant an anon, authenticated. Einziger Grant an sales_app:
-- sales_video_senden. Ersetzte Funktionen behalten beim CREATE OR REPLACE ihre Rechte.
BEGIN;
-- Ein Sperrwunsch auf der echten Tabelle bricht nach 5 Sekunden ab, statt den Betrieb warten zu lassen.
SET LOCAL lock_timeout = '5s';

-- Spalten (Teil A legt alle an, Teil B nutzt sie). aufrufe_basis: Stand von aufrufe beim Beginn der Fassung (der
-- Deckel zaehlt aufrufe - aufrufe_basis). alte_szenen: gesicherte Szenen frueherer Gliederungen ("Ganz neu").
-- variante_ab: erste Variante neuer Szenen, damit kein alter Clipname ueberschrieben wird. wunsch_entwurf: Wunsch
-- zu einer Szene, den der Betreiber auf der Pruefseite sammelt, bevor er "Verbessern" drueckt.
ALTER TABLE marketing.video_werke ADD COLUMN IF NOT EXISTS aufrufe_basis int NOT NULL DEFAULT 0;
ALTER TABLE marketing.video_werke ADD COLUMN IF NOT EXISTS alte_szenen jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE marketing.video_werke ADD COLUMN IF NOT EXISTS variante_ab int NOT NULL DEFAULT 0;
ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS wunsch_entwurf text
    CONSTRAINT video_szenen_wunsch_entwurf_chk CHECK (length(wunsch_entwurf) <= 2000);

-- Ist das Video schon an einen Kanal gegangen? Auftrag fertig oder Sales hat ergebnis.gesendet = true gesetzt.
-- Danach ist das Video zu: eine neue Fassung waere ein neuer Auftrag. Unbekannter Auftrag: false.
CREATE OR REPLACE FUNCTION marketing._video_gesendet(p_auftrag uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT 1 FROM auftrag.auftraege
                    WHERE id = p_auftrag AND (stand = 'fertig' OR ergebnis->>'gesendet' = 'true'));
$$;

-- Urteil (passt | nochmal) ueber den Weg rowboat | seite | selbst (wie 099). Neu: 'selbst' (der Arbeiter
-- entscheidet ohne Betreiber) behandelt den Endstand des Vorschlags wie 'rowboat' (passt -> angenommen, ohne Haken:
-- der Bote hakt ihn ab bzw. nimmt ein schon gepostetes offen aus Rowboat). Szenen aus der Gliederung beginnen mit
-- variante = variante_ab des Werks.
CREATE OR REPLACE FUNCTION marketing.video_entscheiden(p_kennung text, p_urteil text, p_weg text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_v marketing.video_vorschlaege;
    v_w marketing.video_werke;
    v_s marketing.video_szenen;
    v_passt boolean;
    v_nach text;
    v_neu text;
BEGIN
    IF p_urteil IS NULL OR p_urteil NOT IN ('passt', 'nochmal') OR p_weg IS NULL OR p_weg NOT IN ('rowboat', 'seite', 'selbst') THEN
        RETURN jsonb_build_object('ok', false);
    END IF;
    v_passt := p_urteil = 'passt';
    SELECT * INTO v_v FROM marketing.video_vorschlaege WHERE kennung = p_kennung FOR UPDATE;
    IF v_v.kennung IS NULL OR v_v.stand NOT IN ('wartend', 'offen') THEN
        RETURN jsonb_build_object('ok', false);
    END IF;
    IF EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = v_v.auftrag
                  AND stand IN ('fertig', 'abgebrochen', 'fehler', 'abgelaufen')) THEN
        RETURN jsonb_build_object('ok', false);       -- beendeter Auftrag: der Bote zieht den Vorschlag zurueck
    END IF;

    IF v_v.szene IS NULL THEN
        SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = v_v.auftrag FOR UPDATE;
        IF v_w.auftrag IS NULL OR v_w.gliederung_stand <> 'text_wartet' OR v_w.gliederung_fassung <> v_v.fassung THEN
            RETURN jsonb_build_object('ok', false);
        END IF;
        v_nach := CASE WHEN v_passt THEN 'text_ok' ELSE 'geplant' END;
        UPDATE marketing.video_werke
           SET gliederung_stand = v_nach,
               gliederung_wuensche = CASE WHEN v_passt AND gliederung_wunsch IS NOT NULL
                   THEN array_append(gliederung_wuensche, jsonb_build_object(
                            'text', gliederung_wunsch, 'zeit', now(), 'tor', 'gliederung'))
                   ELSE gliederung_wuensche END,
               gliederung_wunsch = CASE WHEN v_passt THEN NULL ELSE gliederung_wunsch END,
               geaendert = now()
         WHERE auftrag = v_v.auftrag;
        -- Szenen aus der Gliederung in Reihenfolge anlegen, nur wenn noch keine da sind
        IF v_passt AND NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = v_v.auftrag) THEN
            INSERT INTO marketing.video_szenen (auftrag, nr, stufe, kurz, bildart, quellen, stand, variante)
            SELECT v_v.auftrag, g.nr, g.stufe, g.kurz, g.bildart, g.quellen, 'geplant', v_w.variante_ab
              FROM marketing._video_gliederung_szenen(v_w.gliederung) g;
        END IF;
    ELSE
        SELECT * INTO v_s FROM marketing.video_szenen WHERE id = v_v.szene FOR UPDATE;
        IF v_s.id IS NULL THEN RETURN jsonb_build_object('ok', false); END IF;
        IF v_v.tor = 'text' THEN
            IF v_s.stand <> 'text_wartet' OR v_s.fassung <> v_v.fassung THEN
                RETURN jsonb_build_object('ok', false); END IF;
            v_nach := CASE WHEN v_passt THEN 'text_ok' ELSE 'geplant' END;
            UPDATE marketing.video_szenen
               SET stand = v_nach,
                   rueckgabe_von = CASE WHEN v_passt THEN NULL ELSE 'text' END,
                   wuensche = CASE WHEN v_passt AND wunsch IS NOT NULL
                       THEN array_append(wuensche, jsonb_build_object('text', wunsch, 'zeit', now(), 'tor', 'text'))
                       ELSE wuensche END,
                   wunsch = CASE WHEN v_passt THEN NULL ELSE wunsch END,
                   geaendert = now()
             WHERE id = v_s.id;
        ELSIF v_v.tor = 'clip' THEN
            IF v_s.stand <> 'clip_wartet' THEN RETURN jsonb_build_object('ok', false); END IF;
            IF v_passt THEN
                v_nach := 'fertig';
                UPDATE marketing.video_szenen
                   SET stand = 'fertig',
                       wuensche = CASE WHEN wunsch IS NOT NULL
                           THEN array_append(wuensche, jsonb_build_object('text', wunsch, 'zeit', now(), 'tor', 'clip'))
                           ELSE wuensche END,
                       wunsch = NULL, geaendert = now()
                 WHERE id = v_s.id;
            ELSIF v_s.wunsch IS NULL THEN
                -- ohne Wunsch: derselbe Text in einer neuen Variante
                v_nach := 'text_ok';
                UPDATE marketing.video_szenen
                   SET stand = 'text_ok', variante = variante + 1, fehler = NULL,
                       clip_datei = NULL, dauer_s = NULL, geaendert = now()
                 WHERE id = v_s.id;
            ELSE
                v_nach := 'geplant';
                UPDATE marketing.video_szenen
                   SET stand = 'geplant', rueckgabe_von = 'clip', fehler = NULL, geaendert = now()
                 WHERE id = v_s.id;
            END IF;
        ELSE
            RETURN jsonb_build_object('ok', false);
        END IF;
    END IF;

    v_neu := CASE WHEN p_weg IN ('rowboat', 'selbst') THEN (CASE WHEN v_passt THEN 'angenommen' ELSE 'verworfen' END)
                  ELSE (CASE WHEN v_v.stand = 'offen' THEN 'zurueckziehen' ELSE 'erledigt' END) END;
    UPDATE marketing.video_vorschlaege SET stand = v_neu, entschieden_am = now() WHERE kennung = p_kennung;
    PERFORM marketing._video_zaehlen(v_v.auftrag);
    RETURN jsonb_build_object('ok', true, 'stand', v_nach);
END $$;

-- Alle lebenden Vorschlaege (wartend, offen) eines Werks selbst entscheiden: je Kennung passt/selbst, Gliederung
-- zuerst, dann nach nr der Szene. Gibt die Zahl der angenommenen zurueck. Nur fuer Video-Auftraege an marketing in
-- in_arbeit oder werkbank, sonst 0. Sperrfolge wie video_entscheiden: erst die Vorschlaege, dann Werk bzw. Szene.
CREATE OR REPLACE FUNCTION marketing.video_selbst_entscheiden(p_auftrag uuid) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE
    v_k text;
    v_n int := 0;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM auftrag.auftraege
                    WHERE id = p_auftrag
                      AND an = 'marketing' AND art = 'video' AND stand IN ('in_arbeit', 'werkbank')) THEN
        RETURN 0;
    END IF;
    FOR v_k IN
        SELECT v.kennung
          FROM marketing.video_vorschlaege v
          LEFT JOIN marketing.video_szenen s ON s.id = v.szene
         WHERE v.auftrag = p_auftrag AND v.stand IN ('wartend', 'offen')
         ORDER BY (v.tor = 'gliederung') DESC, s.nr, v.angelegt
           FOR UPDATE OF v
    LOOP
        IF (marketing.video_entscheiden(v_k, 'passt', 'selbst')->>'ok')::boolean THEN
            v_n := v_n + 1;
        END IF;
    END LOOP;
    RETURN v_n;
END $$;

-- Fertiges Video melden (wie 102). Neu: der Auftrag bleibt auf werkbank, das Video ist das Rohvideo der Fassung N
-- (datei, fassung und die uebrigen Schluessel aus p_teil, etwa titel, stehen im Ergebnis). An Sales geht es erst mit
-- video_an_sales. Steht der Auftrag nicht auf werkbank, false wie bisher.
CREATE OR REPLACE FUNCTION marketing.video_fertig_setzen(p_auftrag uuid, p_teil jsonb) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_w marketing.video_werke;
    v_f int;
    v_teil jsonb := CASE WHEN jsonb_typeof(p_teil) = 'object' THEN p_teil ELSE '{}'::jsonb END;
BEGIN
    IF coalesce(btrim(v_teil->>'datei'), '') = '' THEN RETURN false; END IF;
    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL THEN RETURN false; END IF;
    IF NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag)
       OR EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag AND stand <> 'fertig') THEN
        RETURN false; END IF;
    IF NOT EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = p_auftrag AND stand = 'werkbank' AND art = 'video') THEN
        RETURN false; END IF;
    IF marketing._video_hf_blockiert(p_auftrag) THEN RETURN false; END IF;
    IF (SELECT coalesce(array_agg(x ORDER BY x), '{}') FROM jsonb_array_elements_text(
            CASE WHEN jsonb_typeof(v_teil->'hf_dateien') = 'array' THEN v_teil->'hf_dateien' ELSE '[]'::jsonb END) x)
       IS DISTINCT FROM
       (SELECT coalesce(array_agg(u->>'datei' ORDER BY u->>'datei'), '{}')
          FROM jsonb_array_elements(marketing._video_hf_fertige(p_auftrag)) u) THEN
        RETURN false; END IF;
    v_f := v_w.video_fassung + 1;
    UPDATE marketing.video_werke
       SET video_fassung = v_f, video_veraltet = false, video_fehler = NULL,
           video_datei = v_teil->>'datei', geaendert = now()
     WHERE auftrag = p_auftrag;
    PERFORM auftrag.ergebnis_mischen(p_auftrag, v_teil || jsonb_build_object('ki_hinweis', true, 'fassung', v_f));
    PERFORM marketing._video_zaehlen(p_auftrag);
    RETURN true;
END $$;

-- "Fertig, an Sales": werkbank -> erzeugt, nur fuer die Fassung, die der Betreiber gesehen hat (p_fassung > 0 und
-- gleich video_fassung), nur wenn das Video aktuell ist (nicht veraltet, Datei da, alle Szenen fertig, kein
-- Higgsfield-Uebergang offen) und noch nichts gesendet wurde. Ein frueherer Vermerk "kein Kanal" wird geloescht.
-- Sonst false und nichts aendert sich. Sperrfolge: Werk, dann Auftrag (wie video_fertig_setzen).
CREATE OR REPLACE FUNCTION marketing.video_an_sales(p_auftrag uuid, p_fassung int) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_w marketing.video_werke;
    v_a auftrag.auftraege;
BEGIN
    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL THEN RETURN false; END IF;
    SELECT * INTO v_a FROM auftrag.auftraege WHERE id = p_auftrag FOR UPDATE;
    IF v_a.id IS NULL OR v_a.stand <> 'werkbank' OR v_a.art <> 'video' THEN RETURN false; END IF;
    IF v_w.video_veraltet OR p_fassung IS NULL OR p_fassung <= 0 OR v_w.video_fassung <> p_fassung
       OR coalesce(btrim(v_w.video_datei), '') = '' THEN
        RETURN false; END IF;
    IF NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag)
       OR EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag AND stand <> 'fertig') THEN
        RETURN false; END IF;
    IF marketing._video_hf_blockiert(p_auftrag) THEN RETURN false; END IF;
    IF marketing._video_gesendet(p_auftrag) THEN RETURN false; END IF;
    PERFORM auftrag.ergebnis_mischen(p_auftrag, jsonb_build_object('kein_kanal', NULL, 'kein_kanal_fassung', NULL));
    IF NOT auftrag.stand_setzen(p_auftrag, 'werkbank', 'erzeugt') THEN
        RAISE EXCEPTION 'Der Auftrag liess sich nicht auf erzeugt setzen'; END IF;
    PERFORM marketing._video_zaehlen(p_auftrag);
    RETURN true;
END $$;

-- Arbeitsform eines Werks (wie 102), dazu aufrufe_basis (Deckel je Fassung) und gesendet (_video_gesendet).
-- alte_szenen bleibt draussen; wunsch_entwurf kommt ueber to_jsonb(s) mit.
CREATE OR REPLACE FUNCTION marketing._video_werk_json(p_auftrag uuid) RETURNS jsonb
LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'auftrag', w.auftrag, 'mandant', w.mandant, 'eingabe', a.eingabe,
        'gliederung_stand', w.gliederung_stand, 'gliederung_fassung', w.gliederung_fassung,
        'gliederung', w.gliederung, 'gliederung_wunsch', w.gliederung_wunsch,
        'gliederung_wuensche', to_jsonb(w.gliederung_wuensche), 'gliederung_aufgegeben', w.gliederung_aufgegeben,
        'quellen', w.quellen, 'stimme', w.stimme,
        'szenen', coalesce((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.nr)
                              FROM marketing.video_szenen s WHERE s.auftrag = w.auftrag), '[]'::jsonb),
        'alle_fertig', EXISTS (SELECT 1 FROM marketing.video_szenen s WHERE s.auftrag = w.auftrag)
                       AND NOT EXISTS (SELECT 1 FROM marketing.video_szenen s
                                        WHERE s.auftrag = w.auftrag AND s.stand <> 'fertig'),
        'video_fassung', w.video_fassung, 'video_veraltet', w.video_veraltet, 'aufrufe', w.aufrufe,
        'video_versuch', w.video_versuch, 'video_fehler', w.video_fehler,
        'hf_blockiert', marketing._video_hf_blockiert(w.auftrag),
        'hf_uebergaenge', marketing._video_hf_fertige(w.auftrag),
        'aufrufe_basis', w.aufrufe_basis, 'gesendet', marketing._video_gesendet(w.auftrag))
      FROM marketing.video_werke w JOIN auftrag.auftraege a ON a.id = w.auftrag
     WHERE w.auftrag = p_auftrag;
$$;

-- Wie 098 (nur eigene Zeilen, von = sales; fuer art video nur die Uebergaenge, die Sales braucht), dazu
-- erzeugt -> werkbank: Nimmt kein Kanal das Video, gibt Sales es mit Hinweis an die Werkbank zurueck. Das gilt nur,
-- solange nichts gesendet ist (ergebnis.gesendet, wie marketing._video_gesendet). Dazu werkbank -> fertig: ging ein
-- Entwurf hinaus, waehrend das Video wieder in der Werkbank lag, schliesst Sales den Auftrag ab (stand_setzen
-- verlangt dafuer ergebnis.gesendet). Fuer reel unveraendert (stand_setzen laesst werkbank nur fuer art video zu).
CREATE OR REPLACE FUNCTION auftrag.sales_stand_setzen(p_id uuid, p_von_stand text, p_nach_stand text,
    p_fehler text DEFAULT NULL) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
DECLARE v_art text;
BEGIN
    SELECT art INTO v_art FROM auftrag.auftraege WHERE id = p_id AND von = 'sales';
    IF v_art IS NULL THEN RETURN false; END IF;
    IF v_art = 'video' AND (p_von_stand IS NULL OR p_nach_stand IS NULL OR NOT ((p_von_stand, p_nach_stand) IN (
            ('erzeugt', 'wartet_freigabe'), ('wartet_freigabe', 'fertig'), ('wartet_freigabe', 'abgebrochen'),
            ('wartet_freigabe', 'erzeugt'), ('erzeugt', 'werkbank'), ('werkbank', 'fertig')))) THEN
        RETURN false;
    END IF;
    -- schon gesendet (wie marketing._video_gesendet): das Video ist zu, kein Rueckweg in die Werkbank
    IF v_art = 'video' AND p_von_stand = 'erzeugt' AND p_nach_stand = 'werkbank'
       AND EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = p_id AND ergebnis->>'gesendet' = 'true') THEN
        RETURN false;
    END IF;
    RETURN auftrag.stand_setzen(p_id, p_von_stand, p_nach_stand, p_fehler);
END $$;

-- Wie 098, dazu werkbank -> fertig, nur fuer art video (wie jedes Werkbank-Paar) und nur mit ergebnis.gesendet:
-- ein Entwurf ging hinaus, waehrend das Video wieder in der Werkbank lag (Wettlauf Senden gegen Verbessern).
CREATE OR REPLACE FUNCTION auftrag.stand_setzen(p_id uuid, p_von_stand text, p_nach_stand text,
    p_fehler text DEFAULT NULL) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
DECLARE v_fehler text := left(p_fehler, 300);
BEGIN
    IF (p_von_stand IS NULL OR p_nach_stand IS NULL) OR NOT ((p_von_stand, p_nach_stand) IN (
            ('offen', 'erzeugt'), ('offen', 'fehler'),
            ('in_arbeit', 'erzeugt'), ('in_arbeit', 'fehler'), ('in_arbeit', 'offen'),
            ('erzeugt', 'wartet_freigabe'), ('erzeugt', 'fehler'),
            ('wartet_freigabe', 'fertig'), ('wartet_freigabe', 'abgebrochen'),
            ('wartet_freigabe', 'fehler'),
            ('in_arbeit', 'werkbank'), ('werkbank', 'erzeugt'), ('werkbank', 'fehler'),
            ('werkbank', 'abgebrochen'), ('erzeugt', 'werkbank'), ('wartet_freigabe', 'werkbank'),
            ('wartet_freigabe', 'erzeugt'), ('werkbank', 'fertig'))) THEN
        RETURN false;
    END IF;
    UPDATE auftrag.auftraege
       SET stand = p_nach_stand,
           fehler = coalesce(v_fehler, fehler),
           vergeben_bis = NULL,
           geaendert = now(),
           verlauf = array_append(verlauf, jsonb_strip_nulls(jsonb_build_object(
               'stand', p_nach_stand, 'zeit', now(), 'fehler', v_fehler)))
     WHERE id = p_id AND stand = p_von_stand
       AND (art = 'video' OR ('werkbank' NOT IN (p_von_stand, p_nach_stand)
                              AND (p_von_stand, p_nach_stand) <> ('wartet_freigabe', 'erzeugt')))
       AND ((p_von_stand, p_nach_stand) <> ('werkbank', 'fertig') OR ergebnis->>'gesendet' = 'true');
    RETURN FOUND;
END $$;

-- Sales will einen Entwurf eines Video-Auftrags senden (der Versanddienst hat ihn eben beansprucht, noch ist nichts
-- hinaus): nur, solange der Auftrag auf wartet_freigabe steht. Dann steht ergebnis.gesendet = true, bevor etwas
-- hinausgeht, und Marketing sperrt das Video. Die Zeilensperre ordnet das gegen video_szene_neu_mit_wunsch und
-- video_ganz_neu, die dieselbe Zeile sperren, bevor sie gesendet pruefen. true: darf senden. false: der Auftrag steht
-- nicht mehr auf wartet_freigabe (etwa wieder in der Werkbank), nichts aendert sich. NULL: kein Video-Auftrag von
-- Sales.
CREATE OR REPLACE FUNCTION auftrag.sales_video_senden(p_id uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
DECLARE v_a auftrag.auftraege;
BEGIN
    SELECT * INTO v_a FROM auftrag.auftraege WHERE id = p_id AND von = 'sales' AND art = 'video' FOR UPDATE;
    IF v_a.id IS NULL THEN RETURN NULL; END IF;
    IF v_a.stand <> 'wartet_freigabe' THEN RETURN false; END IF;
    IF v_a.ergebnis->>'gesendet' IS DISTINCT FROM 'true'
       AND NOT auftrag.ergebnis_mischen(p_id, '{"gesendet": true}'::jsonb) THEN
        RAISE EXCEPTION '112: gesendet liess sich nicht setzen'; END IF;
    RETURN true;
END $$;

-- Wie 096, aber ein offener Video-Auftrag laeuft nicht ab: er wartet auf den Arbeiter, auch wenn der lange aus war
-- (der Bote legt Video-Auftraege auch nachts und beim Nachholen an). in_arbeit laeuft weiter nach Fristende ab.
CREATE OR REPLACE FUNCTION auftrag.ablaufen() RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
DECLARE v_n int;
BEGIN
    UPDATE auftrag.auftraege
       SET stand = 'abgelaufen', vergeben_bis = NULL, geaendert = now(),
           verlauf = array_append(verlauf, jsonb_build_object('stand', 'abgelaufen', 'zeit', now()))
     WHERE (stand = 'in_arbeit' OR (stand = 'offen' AND art <> 'video')) AND frist_bis < now();
    GET DIAGNOSTICS v_n = ROW_COUNT;
    RETURN v_n;
END $$;

-- Wie 101, dazu: ein offener Video-Auftrag wird auch nach Fristende noch vergeben (ablaufen laesst ihn stehen), und
-- seine Frist beginnt beim Vergeben neu (120 Minuten wie beim Anlegen), sonst liefe er in_arbeit sofort ab.
CREATE OR REPLACE FUNCTION auftrag._vergeben(p_an text, p_video boolean, p_lease interval) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
DECLARE a auftrag.auftraege;
BEGIN
    IF p_lease IS NULL THEN RAISE EXCEPTION 'Die Leihdauer fehlt'; END IF;
    LOOP
        SELECT * INTO a FROM auftrag.auftraege
         WHERE an = p_an AND von <> 'brain' AND (art = 'video') = p_video
           AND (frist_bis > now() OR (p_video AND stand = 'offen'))
           AND (stand = 'offen'
                OR (stand = 'in_arbeit' AND vergeben_bis < now() AND (p_video OR NOT (ergebnis ? 'video'))))
         ORDER BY angelegt
         LIMIT 1
         FOR UPDATE SKIP LOCKED;
        IF a.id IS NULL THEN RETURN NULL; END IF;

        IF a.versuche >= 2 THEN
            UPDATE auftrag.auftraege
               SET stand = 'fehler', fehler = 'Zwei Versuche ohne Ergebnis', vergeben_bis = NULL,
                   geaendert = now(),
                   verlauf = array_append(verlauf, jsonb_build_object(
                       'stand', 'fehler', 'zeit', now(), 'fehler', 'Zwei Versuche ohne Ergebnis'))
             WHERE id = a.id;
            a := NULL;
            CONTINUE;
        END IF;

        UPDATE auftrag.auftraege
           SET stand = 'in_arbeit', versuche = versuche + 1, vergeben_bis = now() + p_lease,
               frist_bis = CASE WHEN p_video AND stand = 'offen'
                                THEN greatest(frist_bis, now() + interval '120 minutes') ELSE frist_bis END,
               geaendert = now(),
               verlauf = CASE WHEN stand = 'in_arbeit' THEN verlauf
                              ELSE array_append(verlauf, jsonb_build_object('stand', 'in_arbeit', 'zeit', now())) END
         WHERE id = a.id
        RETURNING * INTO a;
        RETURN auftrag._uebergabe(a);
    END LOOP;
END $$;

-- Higgsfield fuer ein Werk abschalten (einmaliger Schritt beim Ausrollen, Liste vorab): Uebergaenge 'higgsfield'
-- werden 'blende'; Clips, die noch auf den Menschen oder auf das Bestellen warten (vorgeschlagen, freigegeben),
-- werden verworfen. Bestellte Clips werden nur gezaehlt und nicht angefasst, damit ein laufender Auftrag bei
-- Higgsfield nicht verloren geht. Lag schon ein Video vor und wurde etwas umgestellt, ist es veraltet.
-- Rueckgabe {"szenen": n, "clips": m, "bestellt": k}; NULL ohne Werk. Sperrfolge: Werk, dann Szenen und Clips.
CREATE OR REPLACE FUNCTION marketing.video_hf_abschalten(p_auftrag uuid) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_w marketing.video_werke;
    v_szenen int;
    v_clips int;
    v_bestellt int;
BEGIN
    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL THEN RETURN NULL; END IF;
    UPDATE marketing.video_szenen SET uebergang = 'blende', geaendert = now()
     WHERE auftrag = p_auftrag AND uebergang = 'higgsfield';
    GET DIAGNOSTICS v_szenen = ROW_COUNT;
    UPDATE marketing.video_hf_clips
       SET stand = 'verworfen', vergeben_bis = NULL, entschieden_am = now(), geaendert = now()
     WHERE auftrag = p_auftrag AND stand IN ('vorgeschlagen', 'freigegeben');
    GET DIAGNOSTICS v_clips = ROW_COUNT;
    SELECT count(*) INTO v_bestellt FROM marketing.video_hf_clips WHERE auftrag = p_auftrag AND stand = 'bestellt';
    IF v_szenen + v_clips > 0 THEN
        IF v_w.video_fassung > 0 THEN
            UPDATE marketing.video_werke SET video_veraltet = true, geaendert = now() WHERE auftrag = p_auftrag;
        END IF;
        PERFORM marketing._video_zaehlen(p_auftrag);
    END IF;
    RETURN jsonb_build_object('szenen', v_szenen, 'clips', v_clips, 'bestellt', v_bestellt);
END $$;

-- ===== Teil B =====

-- Wunsch-Entwurf einer Szene speichern ("Wuensche speichern" auf der Pruefseite). Jeder Stand der Szene; der Text
-- wird getrimmt (Leerzeichen, Tabulator, Zeilenumbruch aus dem Textfeld; so auch in den Funktionen darunter),
-- leer oder nur Leerraum leert den Entwurf (NULL). Loest nichts aus: nur die Spalte wunsch_entwurf
-- aendert sich. false bei unbekannter Szene, mehr als 2000 Zeichen, beendetem Auftrag oder schon gesendet.
CREATE OR REPLACE FUNCTION marketing.video_szene_wunsch_entwurf(p_szene uuid, p_text text) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_s marketing.video_szenen;
    v_t text := nullif(btrim(p_text, E' \t\r\n'), '');
BEGIN
    IF length(v_t) > 2000 THEN RETURN false; END IF;
    SELECT * INTO v_s FROM marketing.video_szenen WHERE id = p_szene FOR UPDATE;
    IF v_s.id IS NULL THEN RETURN false; END IF;
    IF NOT EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = v_s.auftrag AND art = 'video'
                      AND stand IN ('in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe'))
       OR marketing._video_gesendet(v_s.auftrag) THEN
        RETURN false; END IF;
    UPDATE marketing.video_szenen SET wunsch_entwurf = v_t WHERE id = p_szene;
    RETURN true;
END $$;

-- Eine Szene in jedem Stand mit Wunsch neu schreiben lassen (Verbessern). Wunsch 1 bis 2000 Zeichen nach dem
-- Trimmen; Auftrag in in_arbeit, werkbank, erzeugt oder wartet_freigabe und noch nicht gesendet; sonst false und
-- nichts aendert sich. Danach steht die Szene in geplant mit dem Wunsch, der Arbeiter schreibt den Text neu:
--   geplant: nur der Wunsch (rueckgabe_von bleibt);
--   text_wartet, text_ok: rueckgabe_von = text;
--   wird_erzeugt, clip_wartet, fertig: rueckgabe_von = clip (video_szene_text_setzen setzt dann die Variante +1 und
--   leert den alten Clip).
-- Ein noch offener alter Wunsch kommt zuerst in die Historie (Tor wie video_szene_text_selbst), dann der neue (Tor
-- text). aufgegeben, fehler und die Leihe des Arbeiters fallen weg. Lebende Vorschlaege der Szene werden geschlossen
-- wie in 106. War die Szene fertig, ist das Video veraltet und der Auftrag geht zurueck auf werkbank (wie
-- video_szene_oeffnen). Sperrfolge wie 106: erst die lebenden Vorschlaege der Szene, dann die Szene, dann der
-- Auftrag. Die Auftragszeile wird gesperrt, bevor gesendet geprueft wird (wie auftrag.sales_video_senden): ein
-- gleichzeitiger Versand wartet hier oder wird gesehen, das Video kann nicht nach dem Senden wieder aufgehen.
CREATE OR REPLACE FUNCTION marketing.video_szene_neu_mit_wunsch(p_szene uuid, p_wunsch text) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_s marketing.video_szenen;
    v_w text := btrim(p_wunsch, E' \t\r\n');
    v_stand text;
BEGIN
    IF coalesce(v_w, '') = '' OR length(v_w) > 2000 THEN RETURN false; END IF;
    PERFORM 1 FROM marketing.video_vorschlaege WHERE szene = p_szene AND stand IN ('wartend', 'offen') FOR UPDATE;
    SELECT * INTO v_s FROM marketing.video_szenen WHERE id = p_szene FOR UPDATE;
    IF v_s.id IS NULL THEN RETURN false; END IF;
    SELECT stand INTO v_stand FROM auftrag.auftraege WHERE id = v_s.auftrag AND art = 'video' FOR UPDATE;
    IF v_stand IS NULL OR v_stand NOT IN ('in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe') THEN
        RETURN false; END IF;
    IF marketing._video_gesendet(v_s.auftrag) THEN RETURN false; END IF;
    UPDATE marketing.video_szenen
       SET stand = 'geplant',
           rueckgabe_von = CASE WHEN v_s.stand IN ('text_wartet', 'text_ok') THEN 'text'
                                WHEN v_s.stand IN ('wird_erzeugt', 'clip_wartet', 'fertig') THEN 'clip'
                                ELSE rueckgabe_von END,
           -- SET sieht die alten Werte: der alte Wunsch kommt vor dem neuen in die Historie
           wuensche = marketing._video_wunsch_anhaengen(
               marketing._video_wunsch_anhaengen(wuensche, wunsch,
                   CASE WHEN v_s.stand IN ('wird_erzeugt', 'clip_wartet', 'fertig') THEN 'clip'
                        ELSE coalesce(rueckgabe_von, 'text') END),
               v_w, 'text'),
           wunsch = v_w, aufgegeben = NULL, fehler = NULL, vergeben_bis = NULL,
           geaendert = now()
     WHERE id = p_szene;
    UPDATE marketing.video_vorschlaege
       SET stand = CASE WHEN stand = 'offen' THEN 'zurueckziehen' ELSE 'erledigt' END, entschieden_am = now()
     WHERE szene = p_szene AND stand IN ('wartend', 'offen');
    IF v_s.stand = 'fertig' THEN
        UPDATE marketing.video_werke SET video_veraltet = true, video_fehler = NULL, geaendert = now()
         WHERE auftrag = v_s.auftrag;
        IF v_stand <> 'werkbank' AND NOT auftrag.stand_setzen(v_s.auftrag, v_stand, 'werkbank') THEN
            RAISE EXCEPTION 'Der Auftrag liess sich nicht auf werkbank setzen'; END IF;
    END IF;
    PERFORM marketing._video_zaehlen(v_s.auftrag);
    RETURN true;
END $$;

-- "Verbessern": alle Wunsch-Entwuerfe eines Werks anwenden (nach nr, je Szene video_szene_neu_mit_wunsch) und
-- leeren. Laesst sich eine Szene nicht neu setzen, bricht die ganze Funktion mit der Szenennummer ab (RAISE): nichts
-- aendert sich, die Entwuerfe stehen noch. Danach beginnt eine neue Fassung: aufrufe_basis = aufrufe (der Deckel
-- zaehlt neu), auch ohne Entwuerfe. {"ok": true, "szenen": n}; {"ok": false} ohne Werk, bei beendetem Auftrag oder
-- wenn schon gesendet. Sperrfolge wie video_ganz_neu: lebende Vorschlaege des Auftrags, dann das Werk, dann die
-- Szenen mit Entwurf (nach nr); den Auftrag sperrt erst neu_mit_wunsch bei der ersten Szene. Hat Sales bis dahin
-- gesendet (gleichzeitiger Versand), hat sich noch nichts geaendert: dann {"ok": false} statt Abbruch.
CREATE OR REPLACE FUNCTION marketing.video_verbessern(p_auftrag uuid) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_w marketing.video_werke;
    v_s record;
    v_n int := 0;
BEGIN
    PERFORM 1 FROM marketing.video_vorschlaege WHERE auftrag = p_auftrag AND stand IN ('wartend', 'offen') FOR UPDATE;
    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL OR marketing._video_gesendet(p_auftrag)
       OR NOT EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = p_auftrag AND art = 'video'
                         AND stand IN ('in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe')) THEN
        RETURN jsonb_build_object('ok', false); END IF;
    -- FOR UPDATE: ein gleichzeitig gespeicherter Entwurf wartet und geht nicht verloren
    FOR v_s IN SELECT id, nr, wunsch_entwurf FROM marketing.video_szenen
                WHERE auftrag = p_auftrag AND wunsch_entwurf IS NOT NULL ORDER BY nr FOR UPDATE LOOP
        IF NOT marketing.video_szene_neu_mit_wunsch(v_s.id, v_s.wunsch_entwurf) THEN
            IF v_n = 0 AND marketing._video_gesendet(p_auftrag) THEN RETURN jsonb_build_object('ok', false); END IF;
            RAISE EXCEPTION '112: Szene % liess sich nicht mit ihrem Wunsch neu setzen', v_s.nr; END IF;
        UPDATE marketing.video_szenen SET wunsch_entwurf = NULL WHERE id = v_s.id;
        v_n := v_n + 1;
    END LOOP;
    UPDATE marketing.video_werke SET aufrufe_basis = aufrufe, geaendert = now() WHERE auftrag = p_auftrag;
    RETURN jsonb_build_object('ok', true, 'szenen', v_n);
END $$;

-- "Ganz neu ab Gliederung": Wunsch 1 bis 2000 Zeichen nach dem Trimmen (Pflicht); Auftrag in in_arbeit, werkbank,
-- erzeugt oder wartet_freigabe und noch nicht gesendet; sonst false und nichts aendert sich.
--   1. Lebende Vorschlaege des Auftrags schliessen (offen -> zurueckziehen, wartend -> erledigt). Das geschieht VOR
--      dem Loesen von der Szene: video_entscheiden haelt jeden Vorschlag mit szene = NULL fuer eine Gliederung.
--   2. Szenen und Higgsfield-Clips als JSON an alte_szenen haengen, variante_ab = groesste Variante + 1 (kein neuer
--      Clipname ueberschreibt einen alten).
--   3. Vorschlaege behalten ihren Datensatz mit szene = NULL (video_vorschlaege_lebend liest per LEFT JOIN), Clips und
--      Szenen werden geloescht.
--   4. Gliederung zurueck auf geplant (Fassung + 1) mit dem Wunsch, der Wunsch kommt in die Historie; die alte
--      Gliederung bleibt als Vorlage fuer das Modell. video_entscheiden legt nach der neuen Gliederung frische
--      Szenen ab variante_ab an.
--   5. Ein vorhandenes Video ist veraltet, aufrufe_basis = aufrufe, der Auftrag geht zurueck auf werkbank.
--   6. Hinweise der alten Szenen fallen weg (video_szene_fehler: s<nr>:<k>; Arbeiter: <art>_s<nr>_f<fassung> mit
--      optionalem _w<n>), damit eine neue Szene gleicher Nummer wieder gemeldet wird. Andere Hinweise (Gliederung,
--      Budget, Higgsfield) bleiben in ihrer Reihenfolge.
-- Sperrfolge: lebende Vorschlaege des Auftrags, dann das Werk, dann die Szenen, dann der Auftrag (vor der Pruefung
-- auf gesendet, wie video_szene_neu_mit_wunsch).
CREATE OR REPLACE FUNCTION marketing.video_ganz_neu(p_auftrag uuid, p_wunsch text) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_w marketing.video_werke;
    v_t text := btrim(p_wunsch, E' \t\r\n');
    v_stand text;
BEGIN
    IF coalesce(v_t, '') = '' OR length(v_t) > 2000 THEN RETURN false; END IF;
    PERFORM 1 FROM marketing.video_vorschlaege WHERE auftrag = p_auftrag AND stand IN ('wartend', 'offen') FOR UPDATE;
    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL THEN RETURN false; END IF;
    PERFORM 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag ORDER BY nr FOR UPDATE;
    SELECT stand INTO v_stand FROM auftrag.auftraege WHERE id = p_auftrag AND art = 'video' FOR UPDATE;
    IF v_stand IS NULL OR v_stand NOT IN ('in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe') THEN
        RETURN false; END IF;
    IF marketing._video_gesendet(p_auftrag) THEN RETURN false; END IF;
    UPDATE marketing.video_vorschlaege
       SET stand = CASE WHEN stand = 'offen' THEN 'zurueckziehen' ELSE 'erledigt' END, entschieden_am = now()
     WHERE auftrag = p_auftrag AND stand IN ('wartend', 'offen');
    UPDATE marketing.video_werke
       SET alte_szenen = alte_szenen || jsonb_build_array(jsonb_build_object(
               'gliederung_fassung', v_w.gliederung_fassung, 'am', now(),
               'szenen', coalesce((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.nr)
                                     FROM marketing.video_szenen s WHERE s.auftrag = p_auftrag), '[]'::jsonb),
               'hf_clips', coalesce((SELECT jsonb_agg(to_jsonb(h) ORDER BY h.angelegt, h.id)
                                       FROM marketing.video_hf_clips h WHERE h.auftrag = p_auftrag), '[]'::jsonb))),
           variante_ab = coalesce((SELECT max(variante) + 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag),
                                  variante_ab)
     WHERE auftrag = p_auftrag;
    UPDATE marketing.video_vorschlaege SET szene = NULL WHERE auftrag = p_auftrag AND szene IS NOT NULL;
    DELETE FROM marketing.video_hf_clips WHERE auftrag = p_auftrag;
    DELETE FROM marketing.video_szenen WHERE auftrag = p_auftrag;
    UPDATE marketing.video_werke
       SET gliederung_stand = 'geplant',
           gliederung_fassung = gliederung_fassung + 1,
           gliederung_wuensche = marketing._video_wunsch_anhaengen(
               marketing._video_wunsch_anhaengen(gliederung_wuensche, gliederung_wunsch, 'gliederung'),
               v_t, 'gliederung'),
           gliederung_wunsch = v_t,
           gliederung_aufgegeben = NULL,
           video_veraltet = video_fassung > 0,
           video_fehler = NULL,
           aufrufe_basis = aufrufe,
           hinweise = coalesce((SELECT jsonb_agg(h ORDER BY o) FROM jsonb_array_elements(hinweise) WITH ORDINALITY
                                       x(h, o)
                                 WHERE coalesce(h->>'key', '')
                                       !~ '^(s[0-9]+:[0-9]+|[a-z]+_s[0-9]+_f[0-9]+(_w[0-9]+)?)$'), '[]'::jsonb),
           geaendert = now()
     WHERE auftrag = p_auftrag;
    IF v_stand <> 'werkbank' AND NOT auftrag.stand_setzen(p_auftrag, v_stand, 'werkbank') THEN
        RAISE EXCEPTION 'Der Auftrag liess sich nicht auf werkbank setzen'; END IF;
    PERFORM marketing._video_zaehlen(p_auftrag);
    RETURN true;
END $$;

REVOKE ALL ON FUNCTION marketing._video_gesendet(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_selbst_entscheiden(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_an_sales(uuid, int) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_hf_abschalten(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_szene_wunsch_entwurf(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_szene_neu_mit_wunsch(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_verbessern(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_ganz_neu(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION auftrag.sales_video_senden(uuid) FROM PUBLIC;
-- Kein Grant an anon, authenticated; die marketing-Funktionen ruft nur die Marketing-API (supabase_admin). Einziger
-- Grant: der Versanddienst von Sales markiert den Versand (wie die sales_*-Huellen aus 096).
GRANT EXECUTE ON FUNCTION auftrag.sales_video_senden(uuid) TO sales_app;

COMMIT;
