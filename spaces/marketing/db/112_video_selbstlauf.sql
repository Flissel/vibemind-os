-- RUNBOOK: nach 110 (unabhängig von 111). Idempotent, eine Transaktion. Danach verify_112 (in ROLLBACK).
-- 096, 098, 099 und 102 nie erneut einspielen ohne danach 112.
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
-- Die Marketing-API verbindet als supabase_admin; kein Grant an sales_app, anon, authenticated. Ersetzte Funktionen
-- behalten beim CREATE OR REPLACE ihre Rechte.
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
-- erzeugt -> werkbank: Nimmt kein Kanal das Video, gibt Sales es mit Hinweis an die Werkbank zurueck. Fuer reel
-- unveraendert (stand_setzen laesst werkbank ohnehin nur fuer art video zu).
CREATE OR REPLACE FUNCTION auftrag.sales_stand_setzen(p_id uuid, p_von_stand text, p_nach_stand text,
    p_fehler text DEFAULT NULL) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
DECLARE v_art text;
BEGIN
    SELECT art INTO v_art FROM auftrag.auftraege WHERE id = p_id AND von = 'sales';
    IF v_art IS NULL THEN RETURN false; END IF;
    IF v_art = 'video' AND (p_von_stand IS NULL OR p_nach_stand IS NULL OR NOT ((p_von_stand, p_nach_stand) IN (
            ('erzeugt', 'wartet_freigabe'), ('wartet_freigabe', 'fertig'), ('wartet_freigabe', 'abgebrochen'),
            ('wartet_freigabe', 'erzeugt'), ('erzeugt', 'werkbank')))) THEN
        RETURN false;
    END IF;
    RETURN auftrag.stand_setzen(p_id, p_von_stand, p_nach_stand, p_fehler);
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

REVOKE ALL ON FUNCTION marketing._video_gesendet(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_selbst_entscheiden(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_an_sales(uuid, int) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_hf_abschalten(uuid) FROM PUBLIC;
-- Kein Grant an sales_app, anon, authenticated: nur die Marketing-API (supabase_admin) ruft die neuen Funktionen.

COMMIT;
