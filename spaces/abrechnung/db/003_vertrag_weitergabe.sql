-- ============================================================================
-- Schema `abrechnung`, Stufe 003: Weitergabe des Vertrags an Auftraege (pm-claw)
-- ============================================================================
-- Setzt auf 002_projekt_und_vertrag.sql auf; 001 und 002 bleiben unveraendert.
--
-- Ein Vertrag zu einem Angebot an ein Projekt wird an Auftraege (pm-claw) weitergegeben. Am Vertrag
-- steht der Ausgang, genau einer und genau einmal:
--   - `weitergegeben_am`: Auftraege hat den Vertrag angenommen.
--   - `weitergabe_abgelehnt_am` mit `weitergabe_abgelehnt_grund`: Auftraege hat ihn endgueltig
--     abgelehnt (ein Folgevertrag mit anderer Angebotsnummer); der Grund ist der Text von pm-claw.
-- Beide leer heisst: Die Weitergabe ist offen oder nicht noetig (Angebot an einen Kunden).
--
-- Sonst bleibt der Vertrag, wie er ist, fuer jede Rolle, auch fuer den Verwalter (Trigger):
-- Eingetragen wird nur ein Ausgang, und nur einmal. Ein eingetragener Ausgang aendert sich nicht mehr
-- und wird nicht zurueckgesetzt; ein Vertrag wird nie geloescht oder geleert. Die Ausgaenge liegen
-- nicht vor der Unterschrift, nie sind beide gesetzt, und der Grund hat 1 bis 300 Zeichen, wie der
-- Kern ihn kuerzt (Pruefungen).
--
-- Rechte wie in 002: `PUBLIC` und, wo es sie gibt, `anon` und `authenticated` bekommen nichts. Die
-- Rolle `abrechnung_dienst` darf zusaetzlich die drei Spalten der Weitergabe schreiben, sonst nichts.
--
-- Nicht wiederholbar: Ein zweiter Lauf bricht ab, ehe er etwas aendert, ebenso ein Lauf ohne 002.
-- Den Dienst vorher stoppen.
-- Rueckweg-Datei: rueckweg/003_vertrag_weitergabe_zurueck.sql
-- ============================================================================

BEGIN;

-- Erst pruefen, dann aendern. Die Sperre haelt die Vertraege fest, bis die Transaktion endet.
DO $$
BEGIN
    IF to_regclass('abrechnung.vertrag') IS NULL THEN
        RAISE EXCEPTION 'abrechnung 003: zuerst 002 einspielen.';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_attribute
               WHERE attrelid = 'abrechnung.vertrag'::regclass AND attname = 'weitergegeben_am' AND NOT attisdropped) THEN
        RAISE EXCEPTION 'abrechnung 003: schon eingespielt.';
    END IF;
    LOCK TABLE abrechnung.vertrag IN ACCESS EXCLUSIVE MODE;
END
$$;

ALTER TABLE abrechnung.vertrag
    ADD COLUMN weitergegeben_am timestamptz NULL,
    ADD COLUMN weitergabe_abgelehnt_am timestamptz NULL,
    ADD COLUMN weitergabe_abgelehnt_grund text NULL,
    ADD CONSTRAINT vertrag_weitergabe_nach_unterschrift
        CHECK (weitergegeben_am IS NULL OR weitergegeben_am >= unterschrieben_am),
    ADD CONSTRAINT vertrag_abgelehnt_nach_unterschrift
        CHECK (weitergabe_abgelehnt_am IS NULL OR weitergabe_abgelehnt_am >= unterschrieben_am),
    ADD CONSTRAINT vertrag_abgelehnt_mit_grund
        CHECK ((weitergabe_abgelehnt_am IS NULL) = (weitergabe_abgelehnt_grund IS NULL)),
    ADD CONSTRAINT vertrag_abgelehnt_grund_laenge
        CHECK (weitergabe_abgelehnt_grund IS NULL OR char_length(weitergabe_abgelehnt_grund) BETWEEN 1 AND 300),
    ADD CONSTRAINT vertrag_ein_ausgang
        CHECK (weitergegeben_am IS NULL OR weitergabe_abgelehnt_am IS NULL);

-- ----------------------------------------------------------------------------
-- Sperren. Trigger gelten fuer jede Rolle, auch fuer den Verwalter.
-- ----------------------------------------------------------------------------

-- `nur_anhaengen` aus 002 sperrte Aendern und Loeschen zugleich. Loeschen bleibt gesperrt (`nie_loeschen`),
-- Aendern geht nur noch als Eintragen der Weitergabe (`nur_weitergabe`). `nie_leeren` bleibt.
DROP TRIGGER nur_anhaengen ON abrechnung.vertrag;

CREATE TRIGGER nie_loeschen BEFORE DELETE ON abrechnung.vertrag
    FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();

-- Ein Aendern ist erlaubt, wenn es einen Ausgang der Weitergabe eintraegt und sonst nichts: Ein schon
-- eingetragener Ausgang bleibt, wie er ist (auch nicht zurueck auf NULL), die Weitergabe aendert sich
-- ueberhaupt (sonst traegt es nichts ein), und alle anderen Spalten bleiben gleich. Dass nie beide
-- Ausgaenge gesetzt sind und Zeitpunkt und Grund zusammengehoeren, halten die Pruefungen oben.
CREATE FUNCTION abrechnung.vertrag_weitergabe_sperre() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF (OLD.weitergegeben_am IS NOT NULL AND NEW.weitergegeben_am IS DISTINCT FROM OLD.weitergegeben_am)
        OR (OLD.weitergabe_abgelehnt_am IS NOT NULL
            AND (NEW.weitergabe_abgelehnt_am IS DISTINCT FROM OLD.weitergabe_abgelehnt_am
                 OR NEW.weitergabe_abgelehnt_grund IS DISTINCT FROM OLD.weitergabe_abgelehnt_grund))
        OR (NEW.weitergegeben_am, NEW.weitergabe_abgelehnt_am, NEW.weitergabe_abgelehnt_grund)
            IS NOT DISTINCT FROM (OLD.weitergegeben_am, OLD.weitergabe_abgelehnt_am, OLD.weitergabe_abgelehnt_grund)
        OR (to_jsonb(NEW) - 'weitergegeben_am' - 'weitergabe_abgelehnt_am' - 'weitergabe_abgelehnt_grund')
            IS DISTINCT FROM (to_jsonb(OLD) - 'weitergegeben_am' - 'weitergabe_abgelehnt_am' - 'weitergabe_abgelehnt_grund')
    THEN
        RAISE EXCEPTION 'abrechnung.vertrag: nur die Weitergabe laesst sich eintragen, und nur einmal.';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER nur_weitergabe BEFORE UPDATE ON abrechnung.vertrag
    FOR EACH ROW EXECUTE FUNCTION abrechnung.vertrag_weitergabe_sperre();

-- ----------------------------------------------------------------------------
-- Rechte wie in 002: Entzogen wird wieder fuer das ganze Schema, so trifft es auch die neue Funktion,
-- gleich was Vorgaben der Datenbank (ALTER DEFAULT PRIVILEGES) ihr gegeben haben; was 001 und 002
-- schon entzogen haben, bleibt entzogen.
-- ----------------------------------------------------------------------------
REVOKE ALL ON SCHEMA abrechnung FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA abrechnung FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA abrechnung FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA abrechnung FROM PUBLIC;

-- Die Supabase-Rollen gibt es auf einem reinen Postgres nicht; genannt werden sie nur, wo es sie gibt.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON SCHEMA abrechnung FROM anon;
        REVOKE ALL ON ALL TABLES IN SCHEMA abrechnung FROM anon;
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA abrechnung FROM anon;
        REVOKE ALL ON ALL FUNCTIONS IN SCHEMA abrechnung FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON SCHEMA abrechnung FROM authenticated;
        REVOKE ALL ON ALL TABLES IN SCHEMA abrechnung FROM authenticated;
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA abrechnung FROM authenticated;
        REVOKE ALL ON ALL FUNCTIONS IN SCHEMA abrechnung FROM authenticated;
    END IF;
END
$$;

GRANT UPDATE (weitergegeben_am, weitergabe_abgelehnt_am, weitergabe_abgelehnt_grund) ON abrechnung.vertrag
    TO abrechnung_dienst;

COMMIT;
