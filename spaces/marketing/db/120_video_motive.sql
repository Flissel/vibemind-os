-- RUNBOOK: nach 119. Idempotent, eine Transaktion. Danach verify_120 (in ROLLBACK).
-- 120 ersetzt keine Funktion; aeltere Dateien lassen sich danach erneut einspielen, 120 bleibt stehen.
-- 120: Bilder des Reels aus Motiven. Ein Abschnitt des Kurzvideo-Konzepts kann ein Bild mit einem beschreibenden Satz
--   (Motiv) nennen. Daraus werden Bildauftraege, die ein Bild-Arbeiter streng einer nach dem anderen abholt. Ein
--   neues Bild kommt in die Szene; ist die Szene schon fertig gesprochen, wird sie mit ihrem behaltenen Ton neu
--   gerendert. Additiv:
--   1) marketing.video_motive: ein Bildauftrag je Abschnitt und Bild (hoechstens 20 je Auftrag), mit Stand, Fassung,
--      Versuchen, Leihe, Datei und Fehler. erledigt: die Werkbank hat das Ergebnis gesehen.
--   2) video_szenen.ton_aus_variante: aus welcher Variante der Ton der Szene stammt, wenn sie nur wegen eines neuen
--      Bildes neu gerendert wird; sonst NULL. Regel fuer den Werkbank-Arbeiter: nicht NULL -> die Szene aus dem
--      behaltenen Ton dieser Variante neu rendern; NULL -> neuen Ton. Ein Trigger vor jedem UPDATE der Szene (wie
--      video_szenen_ton_weg in 118) setzt die Spalte auf NULL, sobald sich Sprechtext oder Fassung aendern oder die
--      Variante sich aendert, ohne dass dasselbe UPDATE die Herkunft selbst setzt ("Ton neu", Clip ohne Wunsch
--      abgelehnt, neuer Text nach Rueckgabe vom Clip-Tor). Die Spalte kommt ueber to_jsonb(s) von selbst in die
--      Arbeitsform und in video_szene_nehmen; keine vorhandene Funktion wird dafuer ersetzt.
--   3) Anlegen und lesen (video_motive_anlegen, video_motive), vergeben (video_motiv_naechster: eine Leihe fuer alle
--      Auftraege zugleich, ueber eine Sperre der Transaktion geordnet), verlaengern, fertig, Fehler, neu bestellen
--      (video_motiv_neu), gesehen (video_motive_erledigt), die Frist beenden (video_motive_abschliessen: vor der
--      Gliederung alle offenen und vergebenen, danach ein neu bestelltes Bild, das seit mehr als 14 Minuten offen
--      ist) und ein Bild einsetzen (video_reel_bild_einsetzen; aus fertig wie video_szene_ton_neu aus 115, dazu das
--      Bild und die Herkunft des Tons).
--   Abgelehnte Aufrufe geben NULL oder false zurueck, dann ist nichts geschrieben. Nur wenn ein innerer Aufruf
--   unerwartet scheitert (auftrag.stand_setzen), bricht alles ab (RAISE). Ein Werk der langen Form beruehrt 120 nicht.
-- Annahmen und Grenzen fuer die Arbeiter:
--   * Es gibt genau EINEN Bild-Arbeiter, und er arbeitet streng eines nach dem anderen. Die Leihe traegt kein Zeichen
--     ihres Halters: ein veralteter Halter (seine Leihe lief ab, das Motiv ging neu hinaus) wirkt mit verlaengern,
--     fertig und Fehler auf die Leihe, die die Zeile jetzt hat. fertig verlangt deshalb genau den Dateinamen aus der
--     Zeile (m<abschnitt zweistellig>-<bild>-<fassung>-<versuche>.jpg, wie die API ihn baut): der Name eines alten
--     Versuchs oder einer alten Fassung wird abgelehnt.
--   * "Einer nach dem anderen" gilt unter READ COMMITTED (Vorgabe): jede Anweisung nach der Sperre sieht die Leihe des
--     Vorgaengers. Unter REPEATABLE READ ist der Schnappschuss des Aufrufers aelter als die Sperre.
--   * frist_abgelaufen hat nur Sinn, solange die Gliederung des Werks geplant ist. Nach "Bild neu" ist sie fuer diesen
--     Auftrag immer wahr; der Arbeiter darf sie dann nicht lesen. Fuer ein neu bestelltes Bild entscheidet
--     video_motive_abschliessen selbst (14 Minuten ab "Bild neu"); der Arbeiter ruft sie, solange es offen ist.
--   * Nach "Bild neu" steht der Auftrag wieder in der Werkbank, waehrend alle Szenen fertig sein koennen. Der
--     Werkbank-Arbeiter fuegt nicht zusammen, und die API gibt den Auftrag nicht an Sales (pult_an_sales), solange
--     ein Motiv davon offen, in Arbeit oder fertig und nicht erledigt ist; 120 kann das nicht sperren, weil es keine
--     Funktion ersetzt (video_an_sales aus 112 prueft keine Motive).
--   * Marke loeschen prueft keine Leihe eines Motivs: ein Bild in Arbeit geht still verloren, fertig des Arbeiters
--     antwortet danach false.
-- Marke loeschen: pult_mandant_loeschen (118) loescht die Werke im replica-Modus, und dort feuern die Trigger der
--   Fremdschluessel nicht; ON DELETE CASCADE allein naehme die Bildauftraege also nicht mit. Deshalb loescht sie ein
--   eigener Trigger an video_werke mit (ENABLE ALWAYS: er feuert auch im replica-Modus). So traegt 120 das Loeschen
--   einer Marke ohne neue Loesch-Funktion; der Fremdschluessel mit ON DELETE CASCADE deckt jedes andere Loeschen.
--   Der Trigger laeuft mit den Rechten der Rolle, die das Werk loescht.
-- Rechte wie 118 und 119: die Marketing-API verbindet als Besitzer; REVOKE ... FROM PUBLIC, kein GRANT, kein
--   SECURITY DEFINER (service_role darf ueber die Vorgaberechte aus 003). Die Tabelle ist zu fuer PUBLIC, anon,
--   authenticated und sales_app (wie video_szenen_fassungen in 118).
-- Sperren an vorhandenen Tabellen, bis COMMIT (gemessen: test_sperren_wie_im_kopf_*):
--   ACCESS EXCLUSIVE (auch Lesen wartet) auf marketing.video_szenen durch ALTER TABLE ... ADD COLUMN und den Trigger
--   der Szenen (DROP TRIGGER IF EXISTS + CREATE TRIGGER wie 118), bei jedem Lauf.
--   SHARE ROW EXCLUSIVE (Schreiben wartet, Lesen nicht) auf marketing.video_werke durch den Fremdschluessel, CREATE
--   TRIGGER und ENABLE ALWAYS, nur beim ersten Lauf: der Trigger dort entsteht nur, wenn er fehlt, ein weiterer Lauf
--   sperrt video_werke nicht. Die neue Spalte hat weder Vorgabe noch Regel: Postgres schreibt video_szenen nicht neu
--   und liest sie auch nicht. lock_timeout begrenzt nur das Warten auf eine Sperre; laeuft die Frist ab, bleibt nichts
--   halb, und 120 laesst sich wiederholen.
-- Rueckweg: rueckweg/120_video_motive_zurueck.sql.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) Bildauftraege
CREATE TABLE IF NOT EXISTS marketing.video_motive (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    auftrag       uuid NOT NULL REFERENCES marketing.video_werke(auftrag) ON DELETE CASCADE,
    abschnitt     int NOT NULL CHECK (abschnitt BETWEEN 1 AND 99),
    bild          int NOT NULL CHECK (bild BETWEEN 0 AND 9),
    motiv         text NOT NULL CHECK (length(btrim(motiv)) BETWEEN 1 AND 600),
    stand         text NOT NULL DEFAULT 'offen' CHECK (stand IN ('offen', 'in_arbeit', 'fertig', 'gescheitert')),
    fassung       int NOT NULL DEFAULT 1,
    versuche      int NOT NULL DEFAULT 0,
    vergeben_bis  timestamptz,
    datei         text,
    fehler        text,
    erledigt      boolean NOT NULL DEFAULT false,
    angelegt      timestamptz NOT NULL DEFAULT now(),
    geaendert     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (auftrag, abschnitt, bild)
);
REVOKE ALL ON TABLE marketing.video_motive FROM PUBLIC, anon, authenticated, sales_app;

-- 2) Herkunft des Tons
ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS ton_aus_variante int;

-- Mit dem Werk gehen seine Bildauftraege, auch im replica-Modus (siehe Kopf).
CREATE OR REPLACE FUNCTION marketing._video_motive_mit_werk() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM marketing.video_motive WHERE auftrag = OLD.auftrag;
    RETURN NULL;
END $$;

-- Nur anlegen, wenn er fehlt (ein weiterer Lauf sperrt video_werke nicht); feuert er nicht immer, wieder auf ALWAYS.
DO $$
DECLARE v_an "char";
BEGIN
    SELECT tgenabled INTO v_an FROM pg_trigger
     WHERE tgrelid = 'marketing.video_werke'::regclass AND tgname = 'video_werke_motive_mit';
    IF v_an IS NULL THEN
        CREATE TRIGGER video_werke_motive_mit AFTER DELETE ON marketing.video_werke FOR EACH ROW
            EXECUTE FUNCTION marketing._video_motive_mit_werk();
    END IF;
    IF v_an IS DISTINCT FROM 'A' THEN
        ALTER TABLE marketing.video_werke ENABLE ALWAYS TRIGGER video_werke_motive_mit;
    END IF;
END $$;

-- Die Herkunft des Tons verfaellt (siehe Kopf, 2). BEFORE UPDATE wie video_szenen_ton_weg (118); beide Trigger
-- setzen verschiedene Spalten, ihre Reihenfolge (nach Namen) spielt keine Rolle.
CREATE OR REPLACE FUNCTION marketing._video_szene_ton_herkunft_weg() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.ton_aus_variante := NULL;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS video_szenen_ton_herkunft_weg ON marketing.video_szenen;
CREATE TRIGGER video_szenen_ton_herkunft_weg BEFORE UPDATE ON marketing.video_szenen FOR EACH ROW
    WHEN (NEW.ton_aus_variante IS NOT NULL
          AND ((NEW.sprechtext, NEW.fassung) IS DISTINCT FROM (OLD.sprechtext, OLD.fassung)
               OR (NEW.variante IS DISTINCT FROM OLD.variante
                   AND NEW.ton_aus_variante IS NOT DISTINCT FROM OLD.ton_aus_variante)))
    EXECUTE FUNCTION marketing._video_szene_ton_herkunft_weg();

-- 3) Motive anlegen: p_motive ist eine Liste mit 1 bis 20 Eintraegen {abschnitt: 1-99, bild: 0-9, motiv: Text mit 1
-- bis 600 Zeichen nach dem Trimmen}, kein Paar (abschnitt, bild) doppelt. Nur fuer einen Video-Auftrag an marketing in
-- in_arbeit oder werkbank mit Kurzvideo-Konzept (eingabe ? 'kurzvideo'), dessen Werk noch in der Gliederung geplant
-- ist, und nur, solange vorhandene und neue Zeilen zusammen hoechstens 20 sind. Vorhandene Paare bleiben, wie sie
-- sind (wiederholbar). Gibt die Zahl aller Zeilen des Auftrags zurueck; NULL = abgelehnt, nichts geschrieben.
-- Sperren: erst das Werk, dann der Auftrag (wie video_kurzform_setzen in 119).
CREATE OR REPLACE FUNCTION marketing.video_motive_anlegen(p_auftrag uuid, p_motive jsonb) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE
    v_w marketing.video_werke;
    v_stand text;
    v_konzept boolean;
    v_n int;
BEGIN
    IF jsonb_typeof(p_motive) IS DISTINCT FROM 'array' THEN RETURN NULL; END IF;
    IF jsonb_array_length(p_motive) NOT BETWEEN 1 AND 20 THEN RETURN NULL; END IF;
    IF EXISTS (SELECT 1 FROM jsonb_array_elements(p_motive) x
                WHERE jsonb_typeof(x) IS DISTINCT FROM 'object'
                   OR jsonb_typeof(x->'abschnitt') IS DISTINCT FROM 'number'
                   OR (x->>'abschnitt') !~ '^[1-9][0-9]?$'
                   OR jsonb_typeof(x->'bild') IS DISTINCT FROM 'number'
                   OR (x->>'bild') !~ '^[0-9]$'
                   OR jsonb_typeof(x->'motiv') IS DISTINCT FROM 'string'
                   OR length(btrim(x->>'motiv', E' \t\r\n')) NOT BETWEEN 1 AND 600) THEN
        RETURN NULL; END IF;
    IF (SELECT count(DISTINCT (x->>'abschnitt', x->>'bild')) FROM jsonb_array_elements(p_motive) x)
       <> jsonb_array_length(p_motive) THEN
        RETURN NULL; END IF;

    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL THEN RETURN NULL; END IF;
    SELECT stand, coalesce(eingabe ? 'kurzvideo', false) INTO v_stand, v_konzept FROM auftrag.auftraege
     WHERE id = p_auftrag AND an = 'marketing' AND art = 'video' FOR UPDATE;
    IF v_stand IS NULL OR v_stand NOT IN ('in_arbeit', 'werkbank') OR NOT v_konzept THEN RETURN NULL; END IF;
    IF v_w.gliederung_stand <> 'geplant' THEN RETURN NULL; END IF;
    SELECT (SELECT count(*) FROM marketing.video_motive WHERE auftrag = p_auftrag)
         + (SELECT count(*) FROM jsonb_array_elements(p_motive) x
             WHERE NOT EXISTS (SELECT 1 FROM marketing.video_motive m
                                WHERE m.auftrag = p_auftrag AND m.abschnitt = (x->>'abschnitt')::int
                                  AND m.bild = (x->>'bild')::int))
      INTO v_n;
    IF v_n > 20 THEN RETURN NULL; END IF;

    INSERT INTO marketing.video_motive (auftrag, abschnitt, bild, motiv)
    SELECT p_auftrag, (x->>'abschnitt')::int, (x->>'bild')::int, btrim(x->>'motiv', E' \t\r\n')
      FROM jsonb_array_elements(p_motive) x
    ON CONFLICT (auftrag, abschnitt, bild) DO NOTHING;
    RETURN (SELECT count(*) FROM marketing.video_motive WHERE auftrag = p_auftrag);
END $$;

-- Motive eines Auftrags lesen: {"motive": [...], "frist_abgelaufen": bool, "vergeben": bool}. Die Frist fuer alle
-- Bilder ist 10 Minuten plus 4 je Motiv ab dem ersten Anlegen; vergeben: ein Motiv wurde schon einmal abgeholt.
CREATE OR REPLACE FUNCTION marketing.video_motive(p_auftrag uuid) RETURNS jsonb
LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'motive', coalesce(jsonb_agg(jsonb_build_object(
            'id', m.id, 'abschnitt', m.abschnitt, 'bild', m.bild, 'motiv', m.motiv, 'stand', m.stand,
            'fassung', m.fassung, 'versuche', m.versuche, 'datei', m.datei, 'fehler', m.fehler,
            'erledigt', m.erledigt) ORDER BY m.abschnitt, m.bild), '[]'::jsonb),
        'frist_abgelaufen', coalesce(now() > min(m.angelegt) + make_interval(mins => 10 + 4 * count(*)::int), false),
        'vergeben', coalesce(bool_or(m.versuche > 0), false))
      FROM marketing.video_motive m
     WHERE m.auftrag = p_auftrag;
$$;

-- Naechstes Motiv an den Bild-Arbeiter, streng eines nach dem anderen ueber alle Auftraege: p_frist 1 bis 60 Minuten
-- (sonst NULL). Die Sperre der Transaktion ordnet gleichzeitige Aufrufe; der zweite sieht danach die Leihe des
-- ersten. Leihen, die zweimal abliefen, enden als gescheitert. Besteht eine gueltige Leihe, NULL. Sonst das aelteste
-- offene oder abgelaufene Motiv eines Auftrags in in_arbeit oder werkbank, der nicht gesendet ist; ohne Treffer NULL.
-- Rueckgabe {id, auftrag, abschnitt, bild, motiv, fassung, versuch} (versuch = neue Zahl der Versuche).
CREATE OR REPLACE FUNCTION marketing.video_motiv_naechster(p_frist interval) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE v_m marketing.video_motive;
BEGIN
    IF p_frist IS NULL OR p_frist < interval '1 minute' OR p_frist > interval '60 minutes' THEN RETURN NULL; END IF;
    PERFORM pg_advisory_xact_lock(hashtext('marketing.video_motiv_naechster'));
    UPDATE marketing.video_motive
       SET stand = 'gescheitert', fehler = 'Die Bilderzeugung brach zweimal ab.', vergeben_bis = NULL,
           erledigt = false, geaendert = now()
     WHERE stand = 'in_arbeit' AND vergeben_bis <= now() AND versuche >= 2;
    IF EXISTS (SELECT 1 FROM marketing.video_motive WHERE stand = 'in_arbeit' AND vergeben_bis > now()) THEN
        RETURN NULL; END IF;
    SELECT m.* INTO v_m
      FROM marketing.video_motive m JOIN auftrag.auftraege a ON a.id = m.auftrag
     WHERE (m.stand = 'offen' OR (m.stand = 'in_arbeit' AND m.vergeben_bis <= now()))
       AND a.stand IN ('in_arbeit', 'werkbank') AND NOT marketing._video_gesendet(m.auftrag)
     ORDER BY m.angelegt, m.auftrag, m.abschnitt, m.bild
     LIMIT 1
     FOR UPDATE OF m SKIP LOCKED;
    IF v_m.id IS NULL THEN RETURN NULL; END IF;
    UPDATE marketing.video_motive
       SET stand = 'in_arbeit', versuche = versuche + 1, vergeben_bis = now() + p_frist, geaendert = now()
     WHERE id = v_m.id
    RETURNING * INTO v_m;
    RETURN jsonb_build_object('id', v_m.id, 'auftrag', v_m.auftrag, 'abschnitt', v_m.abschnitt, 'bild', v_m.bild,
                              'motiv', v_m.motiv, 'fassung', v_m.fassung, 'versuch', v_m.versuche);
END $$;

-- Leihe verlaengern: nur in_arbeit, p_frist 1 bis 60 Minuten ab jetzt.
CREATE OR REPLACE FUNCTION marketing.video_motiv_verlaengern(p_id uuid, p_frist interval) RETURNS boolean
LANGUAGE plpgsql AS $$
BEGIN
    IF p_frist IS NULL OR p_frist < interval '1 minute' OR p_frist > interval '60 minutes' THEN RETURN false; END IF;
    UPDATE marketing.video_motive SET vergeben_bis = now() + p_frist, geaendert = now()
     WHERE id = p_id AND stand = 'in_arbeit';
    RETURN FOUND;
END $$;

-- Bild fertig: nur in_arbeit und nur mit genau dem Namen aus der Zeile, m<abschnitt zweistellig>-<bild>-<fassung>-
-- <versuche>.jpg (ohne Ordner, wie _motiv_ziel der API). Ein Name aus einem frueheren Versuch oder einer frueheren
-- Fassung wird abgelehnt (siehe Kopf: ein Bild-Arbeiter).
CREATE OR REPLACE FUNCTION marketing.video_motiv_fertig(p_id uuid, p_datei text) RETURNS boolean
LANGUAGE plpgsql AS $$
BEGIN
    IF p_datei IS NULL OR p_datei !~ '^m[0-9]{2}-[0-9]-[0-9]{1,3}-[0-9]{1,2}\.jpg$' THEN RETURN false; END IF;
    UPDATE marketing.video_motive
       SET stand = 'fertig', datei = p_datei, fehler = NULL, vergeben_bis = NULL, erledigt = false, geaendert = now()
     WHERE id = p_id AND stand = 'in_arbeit'
       AND p_datei = 'm' || lpad(abschnitt::text, 2, '0') || '-' || bild || '-' || fassung || '-' || versuche || '.jpg';
    RETURN FOUND;
END $$;

-- Bild gescheitert: nur in_arbeit; ohne Grund ein fester Satz, hoechstens 300 Zeichen.
CREATE OR REPLACE FUNCTION marketing.video_motiv_fehler(p_id uuid, p_fehler text) RETURNS boolean
LANGUAGE plpgsql AS $$
BEGIN
    UPDATE marketing.video_motive
       SET stand = 'gescheitert',
           fehler = left(coalesce(nullif(btrim(p_fehler), ''), 'Das Bild ist nicht gelungen.'), 300),
           vergeben_bis = NULL, erledigt = false, geaendert = now()
     WHERE id = p_id AND stand = 'in_arbeit';
    RETURN FOUND;
END $$;

-- Ein Bild neu bestellen (fertig oder gescheitert): nur fuer ein Reel nach der Gliederung, Auftrag in werkbank,
-- erzeugt oder wartet_freigabe und nicht gesendet. Das Motiv geht in einer neuen Fassung zurueck auf offen, der
-- Auftrag auf werkbank (sonst holte der Bild-Arbeiter es nicht ab).
-- Sperren: das Werk, das Motiv, dann der Auftrag (vor der Pruefung auf gesendet, wie video_ganz_neu).
CREATE OR REPLACE FUNCTION marketing.video_motiv_neu(p_auftrag uuid, p_abschnitt int, p_bild int) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_w marketing.video_werke;
    v_m marketing.video_motive;
    v_stand text;
BEGIN
    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL OR v_w.form <> 'kurz' OR v_w.gliederung_stand = 'geplant' THEN RETURN false; END IF;
    SELECT * INTO v_m FROM marketing.video_motive
     WHERE auftrag = p_auftrag AND abschnitt = p_abschnitt AND bild = p_bild FOR UPDATE;
    IF v_m.id IS NULL OR v_m.stand NOT IN ('fertig', 'gescheitert') THEN RETURN false; END IF;
    SELECT stand INTO v_stand FROM auftrag.auftraege WHERE id = p_auftrag AND art = 'video' FOR UPDATE;
    IF v_stand IS NULL OR v_stand NOT IN ('werkbank', 'erzeugt', 'wartet_freigabe') THEN RETURN false; END IF;
    IF marketing._video_gesendet(p_auftrag) THEN RETURN false; END IF;
    UPDATE marketing.video_motive
       SET stand = 'offen', fassung = fassung + 1, versuche = 0, vergeben_bis = NULL, datei = NULL, fehler = NULL,
           erledigt = false, geaendert = now()
     WHERE id = v_m.id;
    IF v_stand <> 'werkbank' AND NOT auftrag.stand_setzen(p_auftrag, v_stand, 'werkbank') THEN
        RAISE EXCEPTION '120: Der Auftrag liess sich nicht auf werkbank setzen'; END IF;
    PERFORM marketing._video_zaehlen(p_auftrag);
    RETURN true;
END $$;

-- Gesehen: erledigt = true nur fuer Zeilen dieses Auftrags in fertig oder gescheitert. Gibt die Zahl der Zeilen
-- zurueck, die sich geaendert haben.
CREATE OR REPLACE FUNCTION marketing.video_motive_erledigt(p_auftrag uuid, p_ids uuid[]) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE v_n int;
BEGIN
    UPDATE marketing.video_motive SET erledigt = true, geaendert = now()
     WHERE auftrag = p_auftrag AND id = ANY (p_ids) AND stand IN ('fertig', 'gescheitert') AND NOT erledigt;
    GET DIAGNOSTICS v_n = ROW_COUNT;
    RETURN v_n;
END $$;

-- Die Zeit fuer die Bilder ist um. Zwei Arten, die Zahl zaehlt beide zusammen (ohne Werk NULL):
--   1) Solange die Gliederung des Werks geplant ist: offene und vergebene Motive enden als gescheitert.
--   2) Immer: ein neu bestelltes Bild ("Bild neu", Fassung ab 2), das noch offen ist und dessen letzte Aenderung
--      (geaendert, von video_motiv_neu gesetzt) mehr als 14 Minuten zurueckliegt (10 + 4 x 1 wie die erste Frist),
--      endet als gescheitert. Ein vergebenes (in_arbeit) bleibt der Leihe ueberlassen (video_motiv_naechster).
-- Sperrt zuerst das Werk (wie video_motiv_neu: Werk, dann Motiv).
CREATE OR REPLACE FUNCTION marketing.video_motive_abschliessen(p_auftrag uuid) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE
    v_w marketing.video_werke;
    v_n int := 0;
    v_neu int;
BEGIN
    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL THEN RETURN NULL; END IF;
    IF v_w.gliederung_stand = 'geplant' THEN
        UPDATE marketing.video_motive
           SET stand = 'gescheitert', fehler = 'Die Zeit für die Bilder ist abgelaufen.', vergeben_bis = NULL,
               geaendert = now()
         WHERE auftrag = p_auftrag AND stand IN ('offen', 'in_arbeit');
        GET DIAGNOSTICS v_n = ROW_COUNT;
    END IF;
    UPDATE marketing.video_motive
       SET stand = 'gescheitert', fehler = 'Die Zeit für das Bild ist abgelaufen.', vergeben_bis = NULL,
           geaendert = now()
     WHERE auftrag = p_auftrag AND fassung >= 2 AND stand = 'offen'
       AND geaendert < now() - interval '14 minutes';
    GET DIAGNOSTICS v_neu = ROW_COUNT;
    RETURN v_n + v_neu;
END $$;

-- Ein neues Bild in eine Szene eines Reels setzen. p_bild: das ganze Bild der Szene (Objekt), p_ids: die Motive, die
-- damit erledigt sind (alle aus demselben Auftrag). Je Stand der Szene:
--   geplant, text_wartet, text_ok: nur das Bild.
--   fertig: wie video_szene_ton_neu (115), nur solange der Auftrag in werkbank, erzeugt oder wartet_freigabe steht und
--     nicht gesendet ist: Szene zurueck auf text_ok mit variante + 1 und layout_versatz - 1 (das Layout bleibt), dazu
--     das Bild und ton_aus_variante = die bisherige Variante (der Ton wird behalten). Video veraltet, Auftrag zurueck
--     auf werkbank.
--   sonst (wird_erzeugt, clip_wartet): false.
-- false ohne Aenderung auch, wenn p_bild kein Objekt ist, die Szene zu keinem Reel gehoert oder ein Motiv aus p_ids
-- nicht zu ihrem Auftrag. Bei true sind die Motive aus p_ids erledigt, soweit sie fertig oder gescheitert sind; ein
-- offenes oder vergebenes Motiv bleibt, wie es ist.
-- Sperren: das Werk, die Szene, dann der Auftrag (wie video_ganz_neu in 112: Werk, Szenen, Auftrag).
CREATE OR REPLACE FUNCTION marketing.video_reel_bild_einsetzen(p_szene uuid, p_bild jsonb, p_ids uuid[])
RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
    v_auftrag uuid;
    v_w marketing.video_werke;
    v_s marketing.video_szenen;
    v_stand text;
BEGIN
    IF jsonb_typeof(p_bild) IS DISTINCT FROM 'object' THEN RETURN false; END IF;
    SELECT auftrag INTO v_auftrag FROM marketing.video_szenen WHERE id = p_szene;
    IF v_auftrag IS NULL THEN RETURN false; END IF;
    SELECT * INTO v_w FROM marketing.video_werke WHERE auftrag = v_auftrag FOR UPDATE;
    IF v_w.auftrag IS NULL OR v_w.form <> 'kurz' THEN RETURN false; END IF;
    SELECT * INTO v_s FROM marketing.video_szenen WHERE id = p_szene FOR UPDATE;
    IF v_s.id IS NULL THEN RETURN false; END IF;
    IF EXISTS (SELECT 1 FROM unnest(coalesce(p_ids, '{}'::uuid[])) i(id)
                WHERE NOT EXISTS (SELECT 1 FROM marketing.video_motive m
                                   WHERE m.id = i.id AND m.auftrag = v_auftrag)) THEN
        RETURN false; END IF;

    IF v_s.stand IN ('geplant', 'text_wartet', 'text_ok') THEN
        UPDATE marketing.video_szenen SET bild = p_bild, geaendert = now() WHERE id = p_szene;
    ELSIF v_s.stand = 'fertig' THEN
        SELECT stand INTO v_stand FROM auftrag.auftraege WHERE id = v_auftrag AND art = 'video' FOR UPDATE;
        IF v_stand IS NULL OR v_stand NOT IN ('werkbank', 'erzeugt', 'wartet_freigabe')
           OR marketing._video_gesendet(v_auftrag) THEN
            RETURN false; END IF;
        UPDATE marketing.video_szenen
           SET stand = 'text_ok', ton_aus_variante = variante, variante = variante + 1,
               layout_versatz = layout_versatz - 1, bild = p_bild, fehler = NULL, clip_datei = NULL, dauer_s = NULL,
               aufgegeben = NULL, geaendert = now()
         WHERE id = p_szene;
        UPDATE marketing.video_werke SET video_veraltet = true, video_fehler = NULL, geaendert = now()
         WHERE auftrag = v_auftrag;
        IF v_stand <> 'werkbank' AND NOT auftrag.stand_setzen(v_auftrag, v_stand, 'werkbank') THEN
            RAISE EXCEPTION '120: Der Auftrag liess sich nicht auf werkbank setzen'; END IF;
        PERFORM marketing._video_zaehlen(v_auftrag);
    ELSE
        RETURN false;
    END IF;

    UPDATE marketing.video_motive SET erledigt = true, geaendert = now()
     WHERE auftrag = v_auftrag AND id = ANY (p_ids) AND stand IN ('fertig', 'gescheitert');
    RETURN true;
END $$;

REVOKE ALL ON FUNCTION marketing.video_motive_anlegen(uuid, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_motive(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_motiv_naechster(interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_motiv_verlaengern(uuid, interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_motiv_fertig(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_motiv_fehler(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_motiv_neu(uuid, int, int) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_motive_erledigt(uuid, uuid[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_motive_abschliessen(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.video_reel_bild_einsetzen(uuid, jsonb, uuid[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing._video_motive_mit_werk() FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing._video_szene_ton_herkunft_weg() FROM PUBLIC;

COMMIT;
