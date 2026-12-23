-- RUNBOOK: nach 117. Idempotent, eine Transaktion. Danach verify_118 (in ROLLBACK).
-- 094, 095, 104, 107, 108, 110 und 117 nie erneut einspielen ohne danach 118.
--   (Sie schreiben pult_mandant_loeschen neu: ohne 118 danach blieben die Fassungen einer geloeschten Marke als Waisen
--   stehen, denn kein Fremdschluessel haengt sie an das Werk.)
-- 118: Werkbank-Video im Chat aendern (Entwurf docs/superpowers/specs/2026-12-22-werkbank-aendern-im-chat-design.md).
--   1) video_szenen_fassungen: jede Fassung einer Szene (Text, Bild, der Wunsch dazu, Herkunft, Zeit, Abnahme). Ein
--      Trigger an video_szenen fuellt sie; am Arbeiter und an den vorhandenen Funktionen aendert sich nichts. Der
--      heutige Text jeder Szene kommt als 'bestand' hinein. "Nur Ton neu" ergibt keine Fassung.
--   2) video_szenen.ton_vorgemerkt: Vermerk "Nur Ton neu" an einer fertigen Szene. Er loest nichts aus und faellt weg,
--      sobald die Szene nicht mehr fertig ist (Trigger).
--   3) video_wuensche_eintragen, video_ton_vormerken: fuer mehrere Szenen, alle oder keine.
--   4) video_vorgemerkt (lesen, mit Marke des Gezeigten), video_vorgemerkt_anwenden (nur, wenn die Marke noch passt),
--      video_verbessern_gesehen ("Verbessern" auf der Pruefseite: nur, wenn genau die gezeigten Wuensche gespeichert
--      sind). Beide sperren zuerst ueber _video_ganz_sperren und vergleichen erst dann.
--   5) video_fassungen (lesen) und video_abnahme_merken (nach "Fertig, an Sales").
--   6) pult_mandant_loeschen: Rumpf aus 117 woertlich plus das Loeschen der Fassungen direkt vor dem der Szenen.
-- Ablehnungen kommen als {"ok": false, "grund": ...} zurueck, dann ist nichts geschrieben.
-- Rechte wie 117: die Marketing-API verbindet als Besitzer; REVOKE ... FROM PUBLIC, kein GRANT, kein SECURITY DEFINER
--   (service_role darf ueber die Vorgaberechte aus 003).
-- Sperre an vorhandenen Tabellen, bis COMMIT: marketing.video_szenen ACCESS EXCLUSIVE (auch Lesen wartet);
--   marketing.video_werke wird nur gelesen. Laeuft die Sperrfrist ab oder bricht die Datenbank eine Verklemmung ab,
--   bleibt nichts halb, und 118 laesst sich wiederholen.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) Fassungen, ohne Fremdschluessel. auftrag: der Trigger unten schreibt, waehrend die Szene gesperrt ist, und ein
-- Verweis sperrte dabei auch das Werk; video_szene_bild_setzen und video_verbessern (erst Werk, dann Szene) verklemmten.
-- Mit dem Werk loescht sie pult_mandant_loeschen. szene: "Ganz neu" loescht die Szenen, ihre Fassungen bleiben.
CREATE TABLE IF NOT EXISTS marketing.video_szenen_fassungen (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    auftrag             uuid NOT NULL,
    szene               uuid NOT NULL,
    nr                  int NOT NULL,
    gliederung_fassung  int,
    fassung             int NOT NULL,
    variante            int NOT NULL,
    sprechtext          text,
    bildart             text,
    bild                jsonb,
    -- der Wunsch, der zu dieser Fassung fuehrte
    wunsch              text,
    herkunft            text NOT NULL CONSTRAINT video_szenen_fassungen_herkunft_chk
                        CHECK (herkunft IN ('bestand', 'agent', 'selbst', 'bild')),
    zeit                timestamptz NOT NULL DEFAULT now(),
    -- NULL: nicht abgenommen (nicht: abgelehnt)
    abgenommen_am       timestamptz,
    CONSTRAINT video_szenen_fassungen_uni UNIQUE (szene, fassung, variante)
);
REVOKE ALL ON TABLE marketing.video_szenen_fassungen FROM PUBLIC, anon, authenticated, sales_app;

-- 2) Vermerk "Nur Ton neu"
ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS ton_vorgemerkt boolean NOT NULL DEFAULT false;

-- Neue Fassung festhalten. herkunft: 'selbst' (neuer Text des Betreibers, der Wunsch an den Agenten gehoert nicht
-- dazu), 'agent' (neuer Text des Agenten), 'bild' (Text bleibt, nur das Bild ist neu).
CREATE OR REPLACE FUNCTION marketing._video_szene_fassung_merken() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_herkunft text := CASE WHEN NEW.fassung = OLD.fassung THEN 'bild'
                            WHEN NEW.text_selbst_fassung = NEW.fassung THEN 'selbst'
                            ELSE 'agent' END;
BEGIN
    -- ON CONFLICT: ein schon festgehaltener Stand darf die Aenderung der Szene nicht aufhalten
    INSERT INTO marketing.video_szenen_fassungen (auftrag, szene, nr, gliederung_fassung, fassung, variante,
                                                  sprechtext, bildart, bild, wunsch, herkunft)
    VALUES (NEW.auftrag, NEW.id, NEW.nr,
            (SELECT gliederung_fassung FROM marketing.video_werke WHERE auftrag = NEW.auftrag),
            NEW.fassung, NEW.variante, NEW.sprechtext, NEW.bildart, NEW.bild,
            CASE WHEN v_herkunft = 'selbst' THEN NULL ELSE OLD.wunsch END, v_herkunft)
    ON CONFLICT DO NOTHING;
    RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION marketing._video_szene_ton_weg() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.ton_vorgemerkt := false;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS video_szenen_fassung ON marketing.video_szenen;
CREATE TRIGGER video_szenen_fassung AFTER UPDATE ON marketing.video_szenen FOR EACH ROW
    WHEN ((NEW.fassung, NEW.sprechtext, NEW.bildart, NEW.bild)
          IS DISTINCT FROM (OLD.fassung, OLD.sprechtext, OLD.bildart, OLD.bild))
    EXECUTE FUNCTION marketing._video_szene_fassung_merken();
DROP TRIGGER IF EXISTS video_szenen_ton_weg ON marketing.video_szenen;
CREATE TRIGGER video_szenen_ton_weg BEFORE UPDATE ON marketing.video_szenen FOR EACH ROW
    WHEN (NEW.ton_vorgemerkt AND NEW.stand <> 'fertig')
    EXECUTE FUNCTION marketing._video_szene_ton_weg();

-- Anfangsbestand: der heutige Text jeder Szene, von der noch keine Fassung da ist
INSERT INTO marketing.video_szenen_fassungen (auftrag, szene, nr, gliederung_fassung, fassung, variante, sprechtext,
                                              bildart, bild, herkunft)
SELECT s.auftrag, s.id, s.nr, w.gliederung_fassung, s.fassung, s.variante, s.sprechtext, s.bildart, s.bild, 'bestand'
  FROM marketing.video_szenen s JOIN marketing.video_werke w ON w.auftrag = s.auftrag
 WHERE btrim(s.sprechtext, E' \t\r\n') <> ''
   AND NOT EXISTS (SELECT 1 FROM marketing.video_szenen_fassungen f WHERE f.szene = s.id);

-- 3) Wunsch-Entwurf fuer mehrere Szenen eintragen, alle oder keine. Ohne p_ersetzen haengt er sich als neue Zeile an
-- (steht er dort schon als letzte Zeile, bleibt der Text). Mit p_ersetzen muss jede genannte Szene genau p_bisher
-- tragen (leer: kein Wunsch); ein leerer p_wunsch leert sie dann. Zeilenenden zaehlen ueberall als LF (die Pruefseite
-- speichert CRLF), der Rand wird getrimmt wie in video_szene_wunsch_entwurf.
-- {"ok": true, "szenen": [{nr, wunsch, vorher}]}; sonst {"ok": false, "grund", "szenen": [{nr, wunsch}]} mit den
-- Szenen, an denen es liegt, und ihrem ganzen gespeicherten Wunsch:
--   zu (kein Werk, beendet oder gesendet), szene (gibt es nicht, oder keine genannt), leer, bisher, zu_lang (> 2000).
-- Sperren: die Marke FOR KEY SHARE (wie marken_unterlage_anlegen in 108; blockiert nur pult_mandant_loeschen, das die
-- Szenen sonst in beliebiger Folge naehme), dann die Szenen nach nr wie video_verbessern. Nicht der Auftrag: ihn halten
-- video_selbst_entscheiden und video_verbessern schon, wenn sie die naechste Szene brauchen. Sein Stand ist darum nur
-- gelesen; geht er waehrenddessen zu, lehnt video_szene_wunsch_entwurf ab, und spaeter prueft Anwenden unter Sperre.
CREATE OR REPLACE FUNCTION marketing.video_wuensche_eintragen(p_auftrag uuid, p_nrs int[], p_wunsch text,
    p_ersetzen boolean, p_bisher text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_neu text := coalesce(btrim(replace(replace(p_wunsch, E'\r\n', E'\n'), E'\r', E'\n'), E' \t\r\n'), '');
    v_bisher text := coalesce(btrim(replace(replace(p_bisher, E'\r\n', E'\n'), E'\r', E'\n'), E' \t\r\n'), '');
    v_ersetzen boolean := coalesce(p_ersetzen, false);
    v_plan jsonb;       -- je Szene {nr, wunsch, vorher}, so wie es danach stehen soll
    v_falsch jsonb;     -- die Szenen, an denen es liegt
    v_s record;
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = (SELECT mandant FROM marketing.video_werke WHERE auftrag = p_auftrag)
       FOR KEY SHARE;
    PERFORM 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag AND nr = ANY (p_nrs) ORDER BY nr FOR UPDATE;
    IF NOT EXISTS (SELECT 1 FROM marketing.video_werke w JOIN auftrag.auftraege a ON a.id = w.auftrag
                    WHERE w.auftrag = p_auftrag AND a.art = 'video'
                      AND a.stand IN ('in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe'))
       OR marketing._video_gesendet(p_auftrag) THEN
        RETURN jsonb_build_object('ok', false, 'grund', 'zu', 'szenen', '[]'::jsonb); END IF;

    SELECT coalesce(jsonb_agg(jsonb_build_object('nr', n, 'wunsch', NULL) ORDER BY n), '[]') INTO v_falsch
      FROM (SELECT DISTINCT unnest(p_nrs) AS n) g
     WHERE NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag AND nr = g.n);
    IF v_falsch <> '[]' OR coalesce(cardinality(p_nrs), 0) = 0 THEN
        RETURN jsonb_build_object('ok', false, 'grund', 'szene', 'szenen', v_falsch); END IF;
    IF v_neu = '' AND NOT v_ersetzen THEN
        RETURN jsonb_build_object('ok', false, 'grund', 'leer', 'szenen', '[]'::jsonb); END IF;

    SELECT jsonb_agg(jsonb_build_object('nr', nr, 'vorher', nullif(alt, ''), 'wunsch', nullif(
               CASE WHEN v_ersetzen OR alt = '' THEN v_neu
                    -- nur als ganze Zeile: "lauter" steht nicht schon in "Musik nicht lauter"
                    WHEN right(E'\n' || alt, length(v_neu) + 1) = E'\n' || v_neu THEN alt
                    ELSE alt || E'\n' || v_neu END, '')) ORDER BY nr) INTO v_plan
      FROM (SELECT nr, coalesce(btrim(replace(replace(wunsch_entwurf, E'\r\n', E'\n'), E'\r', E'\n'),
                                      E' \t\r\n'), '') AS alt
              FROM marketing.video_szenen WHERE auftrag = p_auftrag AND nr = ANY (p_nrs)) s;

    SELECT jsonb_agg(jsonb_build_object('nr', nr, 'wunsch', vorher) ORDER BY nr) INTO v_falsch
      FROM jsonb_to_recordset(v_plan) AS p(nr int, vorher text)
     WHERE v_ersetzen AND coalesce(vorher, '') <> v_bisher;
    IF v_falsch IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'grund', 'bisher', 'szenen', v_falsch); END IF;
    SELECT jsonb_agg(jsonb_build_object('nr', nr, 'wunsch', vorher) ORDER BY nr) INTO v_falsch
      FROM jsonb_to_recordset(v_plan) AS p(nr int, vorher text, wunsch text) WHERE length(wunsch) > 2000;
    IF v_falsch IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'grund', 'zu_lang', 'szenen', v_falsch); END IF;

    BEGIN
        FOR v_s IN SELECT s.id, p.wunsch FROM jsonb_to_recordset(v_plan) AS p(nr int, wunsch text)
                     JOIN marketing.video_szenen s ON s.auftrag = p_auftrag AND s.nr = p.nr LOOP
            IF NOT marketing.video_szene_wunsch_entwurf(v_s.id, v_s.wunsch) THEN
                RAISE EXCEPTION USING ERRCODE = 'MK118'; END IF;
        END LOOP;
    EXCEPTION WHEN SQLSTATE 'MK118' THEN      -- eben zugegangen; der Block nimmt schon geschriebene Szenen zurueck
        RETURN jsonb_build_object('ok', false, 'grund', 'zu', 'szenen', '[]'::jsonb);
    END;
    RETURN jsonb_build_object('ok', true, 'szenen', v_plan);
END $$;

-- "Nur Ton neu" fuer mehrere Szenen vormerken (p_an) oder zuruecknehmen, alle oder keine. Vormerken nur bei fertigen
-- Szenen ohne Fehler, solange der Auftrag in werkbank, erzeugt oder wartet_freigabe steht und nichts gesendet ist (wie
-- video_szene_ton_neu); zuruecknehmen geht immer. {"ok": true, "szenen": [{nr}]}; sonst {"ok": false, "grund",
-- "szenen": [{nr}]} mit den Szenen, an denen es liegt: zu, szene, nicht_fertig. Sperren wie oben.
CREATE OR REPLACE FUNCTION marketing.video_ton_vormerken(p_auftrag uuid, p_nrs int[], p_an boolean) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_an boolean := coalesce(p_an, false);
    v_szenen jsonb;
    v_falsch jsonb;
BEGIN
    PERFORM 1 FROM marketing.mandanten WHERE id = (SELECT mandant FROM marketing.video_werke WHERE auftrag = p_auftrag)
       FOR KEY SHARE;
    PERFORM 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag AND nr = ANY (p_nrs) ORDER BY nr FOR UPDATE;
    IF v_an AND (marketing._video_gesendet(p_auftrag)
                 OR NOT EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = p_auftrag AND art = 'video'
                                   AND stand IN ('werkbank', 'erzeugt', 'wartet_freigabe'))) THEN
        RETURN jsonb_build_object('ok', false, 'grund', 'zu', 'szenen', '[]'::jsonb); END IF;

    SELECT coalesce(jsonb_agg(jsonb_build_object('nr', g.n) ORDER BY g.n), '[]'),
           coalesce(jsonb_agg(jsonb_build_object('nr', g.n) ORDER BY g.n) FILTER (WHERE s.id IS NULL), '[]')
      INTO v_szenen, v_falsch
      FROM (SELECT DISTINCT unnest(p_nrs) AS n) g
      LEFT JOIN marketing.video_szenen s ON s.auftrag = p_auftrag AND s.nr = g.n;
    IF v_falsch <> '[]' OR v_szenen = '[]' THEN
        RETURN jsonb_build_object('ok', false, 'grund', 'szene', 'szenen', v_falsch); END IF;
    SELECT jsonb_agg(jsonb_build_object('nr', nr) ORDER BY nr) INTO v_falsch FROM marketing.video_szenen
     WHERE v_an AND auftrag = p_auftrag AND nr = ANY (p_nrs) AND (stand <> 'fertig' OR fehler IS NOT NULL);
    IF v_falsch IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'grund', 'nicht_fertig', 'szenen', v_falsch); END IF;

    UPDATE marketing.video_szenen SET ton_vorgemerkt = v_an WHERE auftrag = p_auftrag AND nr = ANY (p_nrs);
    RETURN jsonb_build_object('ok', true, 'szenen', v_szenen);
END $$;

-- 4) Was vorgemerkt ist: szenen = die Szenen mit Wunsch oder Vermerk, alle = der Wunsch jeder Szene, dazu die Marke
-- des Gezeigten. Die Marke aendert sich, sobald ein Eintrag dazukommt, wegfaellt oder anders lautet, seine Szene
-- inzwischen neu geschrieben oder neu erzeugt ist oder die Gliederung eine andere Fassung hat. NULL ohne Werk.
CREATE OR REPLACE FUNCTION marketing.video_vorgemerkt(p_auftrag uuid) RETURNS jsonb
LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'marke', md5(jsonb_build_array(w.auftrag, w.gliederung_fassung, coalesce(
            jsonb_agg(jsonb_build_array(s.id, s.nr, s.fassung, s.variante, s.wunsch_entwurf, s.ton_vorgemerkt)
                      ORDER BY s.nr) FILTER (WHERE s.wunsch_entwurf IS NOT NULL OR s.ton_vorgemerkt), '[]'))::text),
        'gesendet', marketing._video_gesendet(w.auftrag),
        'szenen', coalesce(
            jsonb_agg(jsonb_build_object('nr', s.nr, 'kurz', s.kurz, 'wunsch', s.wunsch_entwurf,
                                         'ton', s.ton_vorgemerkt)
                      ORDER BY s.nr) FILTER (WHERE s.wunsch_entwurf IS NOT NULL OR s.ton_vorgemerkt), '[]'),
        'alle', coalesce(
            jsonb_agg(jsonb_build_object('nr', s.nr, 'wunsch', s.wunsch_entwurf) ORDER BY s.nr)
                      FILTER (WHERE s.id IS NOT NULL), '[]'))
      FROM marketing.video_werke w LEFT JOIN marketing.video_szenen s ON s.auftrag = w.auftrag
     WHERE w.auftrag = p_auftrag
     GROUP BY w.auftrag;
$$;

-- Das ganze Video sperren, bevor verglichen und angewendet wird. NULL: gesperrt bis zum Ende der Transaktion, und das
-- Video laesst sich noch aendern; sonst der Grund: belegt | zu (kein Werk, beendet oder gesendet).
-- Gesperrt werden die lebenden Vorschlaege, das Werk, alle Szenen nach nr und der Auftrag (wie video_ganz_neu); alle
-- Szenen, damit zwischen Vergleich und Anwenden kein weiterer Wunsch dazukommt. Die Reihenfolge allein genuegt nicht:
-- video_szene_ton_neu und der Arbeiter halten schon die Szene, wenn sie das Werk brauchen, video_verbessern umgekehrt.
-- Darum NOWAIT: ist etwas belegt, gibt der innere Block alles wieder frei und versucht es neu, 5 Sekunden lang;
-- danach belegt: am Video wird gerade gearbeitet, das Gezeigte kann gleich noch gelten.
CREATE OR REPLACE FUNCTION marketing._video_ganz_sperren(p_auftrag uuid) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE v_bis timestamptz := clock_timestamp() + interval '5 seconds';
BEGIN
    LOOP
        BEGIN
            PERFORM 1 FROM marketing.video_vorschlaege
              WHERE auftrag = p_auftrag AND stand IN ('wartend', 'offen') FOR UPDATE NOWAIT;
            PERFORM 1 FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE NOWAIT;
            PERFORM 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag ORDER BY nr FOR UPDATE NOWAIT;
            -- noch einmal: bis zur Sperre der Szenen kann der Arbeiter einen neuen Vorschlag angelegt haben
            PERFORM 1 FROM marketing.video_vorschlaege
              WHERE auftrag = p_auftrag AND stand IN ('wartend', 'offen') FOR UPDATE NOWAIT;
            PERFORM 1 FROM auftrag.auftraege WHERE id = p_auftrag FOR UPDATE NOWAIT;
            EXIT;      -- regulaer verlassen: die Sperren bleiben
        EXCEPTION WHEN lock_not_available THEN
            IF clock_timestamp() > v_bis THEN RETURN 'belegt'; END IF;
            PERFORM pg_sleep(0.1);
        END;
    END LOOP;
    IF NOT EXISTS (SELECT 1 FROM marketing.video_werke w JOIN auftrag.auftraege a ON a.id = w.auftrag
                    WHERE w.auftrag = p_auftrag AND a.art = 'video'
                      AND a.stand IN ('in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe'))
       OR marketing._video_gesendet(p_auftrag) THEN RETURN 'zu'; END IF;
    RETURN NULL;
END $$;

-- Das Ja des Betreibers: alles Vorgemerkte anwenden, aber nur, wenn p_marke noch zu dem passt, was jetzt vorgemerkt ist
-- (video_vorgemerkt). Mit Wuenschen laeuft video_verbessern, danach video_szene_ton_neu fuer die Szenen, die nur den
-- Vermerk tragen (bei Wunsch und Vermerk zaehlt der Wunsch, neu gesprochen wird die Szene ohnehin).
-- {"ok": true, "szenen": n}; {"ok": false, "grund": zu | leer | geaendert (die Marke passt nicht) | belegt}. Scheitert
-- danach ein Teil: RAISE, und nichts ist angewendet. Sperren: _video_ganz_sperren.
CREATE OR REPLACE FUNCTION marketing.video_vorgemerkt_anwenden(p_auftrag uuid, p_marke text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_grund text := marketing._video_ganz_sperren(p_auftrag);
    v_da jsonb;
    v_ton uuid[];
    v_r jsonb;
    v_n int := 0;
    v_s record;
BEGIN
    IF v_grund IS NOT NULL THEN RETURN jsonb_build_object('ok', false, 'grund', v_grund); END IF;
    v_da := marketing.video_vorgemerkt(p_auftrag);
    IF v_da->'szenen' = '[]' THEN RETURN jsonb_build_object('ok', false, 'grund', 'leer'); END IF;
    IF v_da->>'marke' IS DISTINCT FROM p_marke THEN
        RETURN jsonb_build_object('ok', false, 'grund', 'geaendert'); END IF;

    -- vor video_verbessern gemerkt: danach sind die Wuensche leer
    v_ton := ARRAY(SELECT id FROM marketing.video_szenen
                    WHERE auftrag = p_auftrag AND ton_vorgemerkt AND wunsch_entwurf IS NULL);
    IF EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = p_auftrag AND wunsch_entwurf IS NOT NULL) THEN
        v_r := marketing.video_verbessern(p_auftrag);
        IF NOT (v_r->>'ok')::boolean THEN RAISE EXCEPTION '118: Die Wuensche liessen sich nicht anwenden'; END IF;
        v_n := (v_r->>'szenen')::int;
    END IF;
    FOR v_s IN SELECT id, nr FROM marketing.video_szenen WHERE id = ANY (v_ton) ORDER BY nr LOOP
        IF NOT marketing.video_szene_ton_neu(v_s.id) THEN
            RAISE EXCEPTION '118: Szene % liess sich nicht nur mit neuem Ton neu setzen', v_s.nr; END IF;
        v_n := v_n + 1;
    END LOOP;
    RETURN jsonb_build_object('ok', true, 'szenen', v_n);
END $$;

-- "Verbessern" auf der Pruefseite: video_verbessern, aber nur, wenn genau die Wuensche gespeichert sind, die p_erwartet
-- nennt ({"3": "Text"}; "" oder nicht genannt: kein Wunsch; NULL: gar keiner). Zeilenenden zaehlen als LF, der Rand
-- wird getrimmt (wie video_wuensche_eintragen).
-- {"ok": true, "szenen": n}; sonst {"ok": false, "grund", "szenen": [{nr, wunsch}]}, und nichts ist geschrieben:
--   geaendert (szenen: wo etwas anderes gespeichert ist, mit dem gespeicherten Wunsch), zu, belegt.
-- Sperren: _video_ganz_sperren; erst danach wird verglichen, ein beim Warten eingetragener Wunsch zaehlt also mit.
CREATE OR REPLACE FUNCTION marketing.video_verbessern_gesehen(p_auftrag uuid, p_erwartet jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
    v_grund text := marketing._video_ganz_sperren(p_auftrag);
    v_falsch jsonb;
    v_r jsonb;
BEGIN
    IF v_grund IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'grund', v_grund, 'szenen', '[]'::jsonb); END IF;
    SELECT jsonb_agg(jsonb_build_object('nr', nr, 'wunsch', nullif(da, '')) ORDER BY nr) INTO v_falsch
      FROM (SELECT nr, coalesce(btrim(replace(replace(s.wunsch_entwurf, E'\r\n', E'\n'), E'\r', E'\n'),
                                      E' \t\r\n'), '') AS da,
                   coalesce(btrim(replace(replace(x.wunsch, E'\r\n', E'\n'), E'\r', E'\n'), E' \t\r\n'), '') AS soll
              FROM (SELECT nr, wunsch_entwurf FROM marketing.video_szenen WHERE auftrag = p_auftrag) s
              FULL JOIN (SELECT key::int AS nr, value AS wunsch FROM jsonb_each_text(p_erwartet)) x USING (nr)) v
     WHERE da <> soll;
    IF v_falsch IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'grund', 'geaendert', 'szenen', v_falsch); END IF;
    v_r := marketing.video_verbessern(p_auftrag);
    IF NOT (v_r->>'ok')::boolean THEN RAISE EXCEPTION '118: Die Wuensche liessen sich nicht anwenden'; END IF;
    RETURN v_r;
END $$;

-- 5) Alle Fassungen eines Werks, auch die von Szenen, die "Ganz neu" geloescht hat: Liste ganzer Zeilen nach nr und
-- Zeit; [] ohne Werk.
CREATE OR REPLACE FUNCTION marketing.video_fassungen(p_auftrag uuid) RETURNS jsonb
LANGUAGE sql STABLE AS $$
    SELECT coalesce(jsonb_agg(to_jsonb(f) ORDER BY f.nr, f.zeit, f.fassung, f.variante), '[]')
      FROM marketing.video_szenen_fassungen f WHERE f.auftrag = p_auftrag;
$$;

-- Der Betreiber hat das Video abgenommen ("Fertig, an Sales"): die juengste Fassung jeder heutigen Szene bekommt den
-- Zeitpunkt, falls sie noch keinen hat. Nichts setzt ihn zurueck. Gibt die Zahl der neu abgenommenen Fassungen zurueck.
CREATE OR REPLACE FUNCTION marketing.video_abnahme_merken(p_auftrag uuid) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE v_n int;
BEGIN
    UPDATE marketing.video_szenen_fassungen SET abgenommen_am = now()
     WHERE abgenommen_am IS NULL
       AND id IN (SELECT DISTINCT ON (f.szene) f.id
                    FROM marketing.video_szenen_fassungen f JOIN marketing.video_szenen s ON s.id = f.szene
                   WHERE s.auftrag = p_auftrag
                   ORDER BY f.szene, f.fassung DESC, f.variante DESC);
    GET DIAGNOSTICS v_n = ROW_COUNT;
    RETURN v_n;
END $$;

REVOKE ALL ON FUNCTION marketing._video_szene_fassung_merken() FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing._video_szene_ton_weg() FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_wuensche_eintragen(uuid, int[], text, boolean, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_ton_vormerken(uuid, int[], boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_vorgemerkt(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing._video_ganz_sperren(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_vorgemerkt_anwenden(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_verbessern_gesehen(uuid, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_fassungen(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_abnahme_merken(uuid) FROM PUBLIC;

-- 6) Marke loeschen: Rumpf aus 117 woertlich, dazu die Fassungen direkt vor den Szenen. Rechte wie 117.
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
  -- 118: Fassungen der Szenen; ohne eigenen Zaehler, die Antwort behaelt ihre Schluessel
  DELETE FROM marketing.video_szenen_fassungen f USING marketing.video_werke w
   WHERE f.auftrag = w.auftrag AND w.mandant = p_mandant;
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

COMMIT;
