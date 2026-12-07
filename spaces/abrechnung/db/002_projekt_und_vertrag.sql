-- ============================================================================
-- Schema `abrechnung`, Stufe 002: Angebot an ein Projekt, Steuernummer, Vertrag
-- ============================================================================
-- Setzt auf 001_abrechnung.sql auf, das unveraendert bleibt.
--
-- Ein Angebot gehoert zu genau einem Kunden (`kunde_id`) oder genau einem Projekt
-- (`projekt_ref`, der Slug von pm-claw); `kunde_id` darf darum leer sein. Einen Sales-Kontakt
-- (`kontakt_ref`) traegt nur ein Angebot an ein Projekt. Der Kunde bekommt eine Steuernummer.
-- Ein Sales-Kontakt steht in einer Organisation bei hoechstens einem Kunden.
--
-- Neu ist `vertrag`: Er zeigt auf genau ein angenommenes Angebot und auf den Kunden, der dazu
-- gehoert. Das Angebot selbst aendert sich dabei nicht; ein Angebot an ein Projekt behaelt
-- `kunde_id` leer, der Kunde steht im Vertrag.
--
-- Die Grenzen (Muster des Projekts, Laenge von Sales-Kontakt und Steuernummer) wiederholen die
-- des Kerns; tests/test_schema.py haelt beide gleich.
--
-- Was der Kern sperrt, sperrt auch hier die Datenbank selbst, fuer jede Rolle, auch fuer den
-- Verwalter (Trigger): Ein Vertrag entsteht nur zu einem angenommenen Angebot und wird nie
-- geaendert, geloescht oder geleert. Ein Angebot mit Vertrag aendert sich nicht mehr, auch nicht
-- durch Berichtigen. Ein Entwurf darf zwischen Kunde und Projekt wechseln; ab dem Senden stehen
-- Projekt und Sales-Kontakt fest wie der Kunde.
--
-- Rechte wie in 001: `PUBLIC` und, wo es sie gibt, `anon` und `authenticated` bekommen nichts.
-- Die Rolle `abrechnung_dienst` liest Vertraege und legt sie an.
--
-- Nicht wiederholbar: Ein zweiter Lauf bricht ab, ehe er etwas aendert, ebenso ein Lauf auf einer
-- Datenbank, in der ein Sales-Kontakt bei zwei Kunden einer Organisation steht (vorher bereinigen).
-- Den Dienst vorher stoppen.
-- Rueckweg-Datei: rueckweg/002_projekt_und_vertrag_zurueck.sql
-- ============================================================================

BEGIN;

-- Erst pruefen, dann aendern. Die Sperre haelt Kunden und Angebote fest, bis die Transaktion endet:
-- Zwischen Pruefung und eindeutigem Index kommt kein doppelter Sales-Kontakt dazu.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_attribute
               WHERE attrelid = 'abrechnung.angebot'::regclass AND attname = 'projekt_ref' AND NOT attisdropped) THEN
        RAISE EXCEPTION 'abrechnung 002: schon eingespielt.';
    END IF;
    LOCK TABLE abrechnung.kunde, abrechnung.angebot IN ACCESS EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM abrechnung.kunde WHERE kontakt_ref <> ''
               GROUP BY org, kontakt_ref HAVING count(*) > 1) THEN
        RAISE EXCEPTION 'abrechnung 002: doppelte Sales-Kontakte bei Kunden, bitte zuerst bereinigen.';
    END IF;
END
$$;

ALTER TABLE abrechnung.kunde
    ADD COLUMN steuernummer text NOT NULL DEFAULT '' CHECK (char_length(steuernummer) BETWEEN 0 AND 50);

CREATE UNIQUE INDEX kunde_org_kontakt ON abrechnung.kunde (org, kontakt_ref) WHERE kontakt_ref <> '';

ALTER TABLE abrechnung.angebot
    ADD COLUMN projekt_ref text NOT NULL DEFAULT '' CHECK (projekt_ref = '' OR projekt_ref ~ '^[a-z0-9][a-z0-9-]{0,79}$'),
    ADD COLUMN kontakt_ref text NOT NULL DEFAULT '' CHECK (char_length(kontakt_ref) BETWEEN 0 AND 100);

ALTER TABLE abrechnung.angebot ALTER COLUMN kunde_id DROP NOT NULL;

-- Genau einer: ein Kunde oder ein Projekt. Einen Sales-Kontakt gibt es nur ohne Kunden.
ALTER TABLE abrechnung.angebot ADD CONSTRAINT angebot_empfaenger CHECK (
    (kunde_id IS NULL) <> (projekt_ref = '') AND (kontakt_ref = '' OR kunde_id IS NULL)
);

-- Ziel des Fremdschluessels aus `vertrag`: Angebot und Vertrag gehoeren zur selben Organisation.
ALTER TABLE abrechnung.angebot ADD CONSTRAINT angebot_org_id UNIQUE (org, id);

CREATE TABLE abrechnung.vertrag (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org text NOT NULL,
    angebot_id uuid NOT NULL UNIQUE,
    kunde_id uuid NOT NULL,
    unterschrieben_am timestamptz NOT NULL,
    unterschrieben_von_name text NOT NULL,
    unterschrieben_von_art text NOT NULL CHECK (unterschrieben_von_art = 'mensch'),
    folge bigint GENERATED ALWAYS AS IDENTITY,
    FOREIGN KEY (org, angebot_id) REFERENCES abrechnung.angebot (org, id),
    FOREIGN KEY (org, kunde_id) REFERENCES abrechnung.kunde (org, id)
);

-- ----------------------------------------------------------------------------
-- Sperren. Trigger gelten fuer jede Rolle, auch fuer den Verwalter.
-- ----------------------------------------------------------------------------

-- Wie in 001, mit zwei Aenderungen: Ein Angebot mit Vertrag aendert sich auf keinem Weg mehr (das
-- Loeschen trifft hoechstens einen Entwurf, und ein Entwurf hat keinen Vertrag). Ein Entwurf darf
-- zusaetzlich Projekt und Sales-Kontakt wechseln; ab dem Senden stehen sie fest wie der Kunde.
-- Gegen einen gleichzeitig entstehenden Vertrag schuetzt das nur in READ COMMITTED, der Vorgabe, in
-- der der Dienst schreibt: Dort wartet das Berichtigen auf die Sperre des Vertrags (siehe
-- `vertrag_neu_sperre`) und sieht danach den Vertrag. Eine Sitzung in REPEATABLE READ (etwa eines
-- Verwalters von Hand) sieht einen Vertrag, der nach ihrem Beginn festgeschrieben wurde, nicht; das
-- deckt die Sperre nicht ab (in Kauf genommen).
CREATE OR REPLACE FUNCTION abrechnung.angebot_sperre() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    erlaubt text[];
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.stand <> 'entwurf' THEN
            RAISE EXCEPTION 'abrechnung.angebot: ein Angebot im Stand % laesst sich nicht loeschen.', OLD.stand;
        END IF;
        RETURN OLD;
    END IF;
    IF EXISTS (SELECT 1 FROM abrechnung.vertrag v WHERE v.angebot_id = OLD.id) THEN
        RAISE EXCEPTION 'abrechnung.angebot: zu diesem Angebot gibt es einen Vertrag.';
    END IF;
    erlaubt := CASE
        WHEN OLD.stand = 'entwurf' AND NEW.stand = 'entwurf'
            THEN ARRAY['kunde_id', 'projekt_ref', 'kontakt_ref', 'gueltig_tage', 'version',
                       'von_mensch_bearbeitet']
        WHEN OLD.stand = 'entwurf' AND NEW.stand = 'gesendet'
            THEN ARRAY['stand', 'nummer', 'jahr', 'laufend', 'gesendet_am', 'gueltig_bis',
                       'empfaenger_name', 'empfaenger_anschrift']
        WHEN OLD.stand = 'entwurf' AND NEW.stand = 'verworfen'
            THEN ARRAY['stand']
        WHEN OLD.stand = 'gesendet' AND NEW.stand IN ('angenommen', 'abgelehnt')
            THEN ARRAY['stand', 'entschieden_am', 'absage_grund']
        WHEN OLD.stand = 'gesendet' AND NEW.stand = 'zurueckgezogen'
            THEN ARRAY['stand', 'zurueckgezogen_am', 'rueckzug_grund']
        WHEN OLD.stand IN ('angenommen', 'abgelehnt') AND NEW.stand IN ('angenommen', 'abgelehnt', 'gesendet')
            AND NEW.stand <> OLD.stand
            THEN ARRAY['stand', 'entschieden_am', 'absage_grund', 'berichtigung_grund']
    END;
    IF erlaubt IS NULL OR (to_jsonb(NEW) - erlaubt) IS DISTINCT FROM (to_jsonb(OLD) - erlaubt) THEN
        RAISE EXCEPTION 'abrechnung.angebot: im Stand % gesperrt (% nach %).', OLD.stand, OLD.stand, NEW.stand;
    END IF;
    IF OLD.stand IN ('angenommen', 'abgelehnt') AND NEW.berichtigung_grund = '' THEN
        RAISE EXCEPTION 'abrechnung.angebot: eine Berichtigung braucht einen Grund.';
    END IF;
    IF NEW.stand = 'entwurf'
        AND ((OLD.von_mensch_bearbeitet AND NOT NEW.von_mensch_bearbeitet) OR NEW.version < OLD.version) THEN
        RAISE EXCEPTION 'abrechnung.angebot: ein Entwurf verliert das Merkmal des Menschen nicht, seine Version sinkt nicht.';
    END IF;
    RETURN NEW;
END
$$;

-- Ein Vertrag: nur anhaengen, nie aendern, loeschen oder leeren.
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.vertrag
    FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.vertrag
    FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();

-- Ein Vertrag entsteht nur zu einem angenommenen Angebot derselben Organisation und nur fuer den
-- Kunden, der dazu gehoert: Hat das Angebot einen Kunden, ist es dieser. Geht es an ein Projekt, ist
-- es ein Kunde der Organisation mit demselben Sales-Kontakt wie das Angebot (ohne Kontakt also einer
-- ohne Kontakt), so wie der Kern ihn findet oder anlegt. Stand, Kunde und Sales-Kontakt des Angebots
-- kommen aus einer Abfrage unter FOR SHARE: Das haelt das Angebot fest, bis die Transaktion endet, und
-- ein gleichzeitiges Berichtigen wartet darauf (in READ COMMITTED, siehe `angebot_sperre`).
CREATE FUNCTION abrechnung.vertrag_neu_sperre() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    stand_jetzt text;
    angebot_kunde uuid;
    angebot_kontakt text;
    kunde_kontakt text;
BEGIN
    SELECT a.stand, a.kunde_id, a.kontakt_ref INTO stand_jetzt, angebot_kunde, angebot_kontakt
        FROM abrechnung.angebot a WHERE a.id = NEW.angebot_id AND a.org = NEW.org FOR SHARE;
    IF stand_jetzt IS DISTINCT FROM 'angenommen' THEN
        RAISE EXCEPTION 'abrechnung.vertrag: nur zu einem angenommenen Angebot (Stand %).',
            coalesce(stand_jetzt, 'unbekannt');
    END IF;
    IF angebot_kunde IS NOT NULL THEN
        IF NEW.kunde_id IS DISTINCT FROM angebot_kunde THEN
            RAISE EXCEPTION 'abrechnung.vertrag: der Kunde passt nicht zum Angebot.';
        END IF;
    ELSE
        SELECT k.kontakt_ref INTO kunde_kontakt FROM abrechnung.kunde k
            WHERE k.id = NEW.kunde_id AND k.org = NEW.org;
        IF kunde_kontakt IS DISTINCT FROM angebot_kontakt THEN
            RAISE EXCEPTION 'abrechnung.vertrag: der Kunde passt nicht zum Angebot.';
        END IF;
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER nur_zu_angenommenem BEFORE INSERT ON abrechnung.vertrag
    FOR EACH ROW EXECUTE FUNCTION abrechnung.vertrag_neu_sperre();

-- ----------------------------------------------------------------------------
-- Rechte wie in 001: nur die Rolle des Dienstes. Entzogen wird wieder fuer das ganze Schema, so
-- trifft es auch die Folge von `vertrag.folge` und die neue Funktion, gleich was Vorgaben der
-- Datenbank (ALTER DEFAULT PRIVILEGES) ihnen gegeben haben; was 001 schon entzogen hat, bleibt entzogen.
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

GRANT SELECT, INSERT ON abrechnung.vertrag TO abrechnung_dienst;

COMMIT;
