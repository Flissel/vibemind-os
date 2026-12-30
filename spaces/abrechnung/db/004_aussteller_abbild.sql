-- ============================================================================
-- Schema `abrechnung`, Stufe 004: Aussteller am gesendeten Angebot
-- ============================================================================
-- Setzt auf 003_vertrag_weitergabe.sql auf; 001 bis 003 bleiben unveraendert.
--
-- Beim Senden haelt das Angebot fest, wer es ausstellt: Name, Anschrift, Mail und der Satz zur
-- Umsatzsteuer (`hinweis`), in vier Spalten wie der Empfaenger. Danach aendert sich das Abbild nicht
-- mehr, auf keinem Weg und fuer keine Rolle, auch nicht fuer den Verwalter (Trigger).
--
-- Entweder sind alle vier Spalten gefuellt oder keine (NULL). Ein Entwurf und ein verworfenes Angebot
-- haben kein Abbild. Mail und Hinweis duerfen leer sein (''), der Name nicht.
--
-- Die Datenbank verlangt das Abbild beim Senden NICHT, das tut nur der Kern: So sendet auch der Stand des
-- Dienstes weiter, der die Spalten nicht kennt. Angebote von vor 004 bleiben ohne Abbild; nachtragen
-- laesst es sich nicht.
--
-- Die Grenzen wiederholen die des Kerns (speicher.AUSSTELLER_MAX); tests/test_schema.py haelt beide
-- gleich.
--
-- Rechte bleiben, wie sie sind: Die Rolle `abrechnung_dienst` liest, legt an und aendert das Angebot schon
-- seit 001 als ganze Tabelle, alle anderen haben dort nichts.
--
-- Nicht wiederholbar: Ein zweiter Lauf bricht ab, ehe er etwas aendert, ebenso ein Lauf ohne 003. Kommt die
-- Sperre auf das Angebot nicht binnen fuenf Sekunden, bricht die Datei ohne Wirkung ab.
-- Den Dienst vorher stoppen.
-- Pruefung: verify_004.sql. Rueckweg-Datei: rueckweg/004_aussteller_abbild_zurueck.sql
-- ============================================================================

BEGIN;
SET LOCAL lock_timeout = '5s';

-- Erst pruefen, dann aendern. Die Sperre haelt die Angebote fest, bis die Transaktion endet.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_attribute
                   WHERE attrelid = to_regclass('abrechnung.vertrag') AND attname = 'weitergegeben_am'
                     AND NOT attisdropped) THEN
        RAISE EXCEPTION 'abrechnung 004: zuerst 003 einspielen.';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_attribute
               WHERE attrelid = 'abrechnung.angebot'::regclass AND attname = 'aussteller_name' AND NOT attisdropped) THEN
        RAISE EXCEPTION 'abrechnung 004: schon eingespielt.';
    END IF;
    LOCK TABLE abrechnung.angebot IN ACCESS EXCLUSIVE MODE;
END
$$;

ALTER TABLE abrechnung.angebot
    ADD COLUMN aussteller_name text NULL CHECK (char_length(aussteller_name) BETWEEN 0 AND 300),
    ADD COLUMN aussteller_anschrift text NULL CHECK (char_length(aussteller_anschrift) BETWEEN 0 AND 1000),
    ADD COLUMN aussteller_mail text NULL CHECK (char_length(aussteller_mail) BETWEEN 0 AND 300),
    ADD COLUMN aussteller_hinweis text NULL CHECK (char_length(aussteller_hinweis) BETWEEN 0 AND 2000);

-- Ganz oder gar nicht, und nur ab dem Senden.
ALTER TABLE abrechnung.angebot ADD CONSTRAINT angebot_aussteller CHECK (
    CASE WHEN stand IN ('entwurf', 'verworfen')
        THEN num_nonnulls(aussteller_name, aussteller_anschrift, aussteller_mail, aussteller_hinweis) = 0
        ELSE num_nonnulls(aussteller_name, aussteller_anschrift, aussteller_mail, aussteller_hinweis) IN (0, 4)
             AND aussteller_name IS DISTINCT FROM ''
    END
);

-- ----------------------------------------------------------------------------
-- Sperren. Trigger gelten fuer jede Rolle, auch fuer den Verwalter.
-- ----------------------------------------------------------------------------

-- Wie in 002, mit einer Aenderung: Beim Senden, und nur dort, duerfen sich auch die vier Spalten des
-- Ausstellers aendern.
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
                       'empfaenger_name', 'empfaenger_anschrift', 'aussteller_name',
                       'aussteller_anschrift', 'aussteller_mail', 'aussteller_hinweis']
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

-- Wie in 001, mit einer Aenderung: Beim Einfuegen sind auch die vier Spalten des Ausstellers leer.
CREATE OR REPLACE FUNCTION abrechnung.angebot_neu_sperre() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.stand IS DISTINCT FROM 'entwurf' OR NEW.version IS DISTINCT FROM 1
        OR num_nonnulls(NEW.nummer, NEW.jahr, NEW.laufend, NEW.gesendet_am, NEW.gueltig_bis, NEW.entschieden_am,
                        NEW.zurueckgezogen_am, NEW.aussteller_name, NEW.aussteller_anschrift,
                        NEW.aussteller_mail, NEW.aussteller_hinweis) <> 0
        OR NEW.empfaenger_name <> '' OR NEW.empfaenger_anschrift <> '' OR NEW.absage_grund <> ''
        OR NEW.rueckzug_grund <> '' OR NEW.berichtigung_grund <> '' THEN
        RAISE EXCEPTION 'abrechnung.angebot: ein Angebot entsteht nur als Entwurf in Version 1.';
    END IF;
    RETURN NEW;
END
$$;

COMMIT;
