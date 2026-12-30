-- Rueckweg zu 004_aussteller_abbild.sql: entfernt die vier Spalten des Ausstellers am Angebot samt ihren
-- Pruefungen und stellt die beiden Sperren des Angebots wieder her, wie 002 und 001 sie anlegen. Danach steht
-- das Schema wieder auf 003; die Angebote bleiben.
--
-- Der Rueckweg loescht keine Daten, die nur 004 kennt: Gibt es ein Angebot mit Aussteller, weigert er sich, ehe
-- er etwas aendert. Dann bleibt 004 stehen; der Stand des Dienstes vor 004 laeuft auch damit.
-- Kommt die Sperre auf das Angebot nicht binnen fuenf Sekunden, bricht die Datei ohne Wirkung ab.
-- Vorher den Dienst stoppen und danach auf einem Stand vor 004 starten: Der neue Stand liest die Spalten.
-- Dieser Rueckweg kommt vor denen von 003 und 002. Fasst nichts ausserhalb des Schemas `abrechnung` an.

BEGIN;
SET LOCAL lock_timeout = '5s';

-- Erst sperren und pruefen, dann aendern: Nach der Pruefung kommt kein Angebot mit Aussteller mehr dazu.
DO $$
BEGIN
    LOCK TABLE abrechnung.angebot IN ACCESS EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM abrechnung.angebot
               WHERE num_nonnulls(aussteller_name, aussteller_anschrift, aussteller_mail, aussteller_hinweis) > 0) THEN
        RAISE EXCEPTION 'abrechnung 004 zurueck: verweigert, es gibt Angebote mit Aussteller.';
    END IF;
END
$$;

-- Wortgleich wie in 002_projekt_und_vertrag.sql.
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

-- Wortgleich wie in 001_abrechnung.sql.
CREATE OR REPLACE FUNCTION abrechnung.angebot_neu_sperre() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.stand IS DISTINCT FROM 'entwurf' OR NEW.version IS DISTINCT FROM 1
        OR num_nonnulls(NEW.nummer, NEW.jahr, NEW.laufend, NEW.gesendet_am, NEW.gueltig_bis, NEW.entschieden_am,
                        NEW.zurueckgezogen_am) <> 0
        OR NEW.empfaenger_name <> '' OR NEW.empfaenger_anschrift <> '' OR NEW.absage_grund <> ''
        OR NEW.rueckzug_grund <> '' OR NEW.berichtigung_grund <> '' THEN
        RAISE EXCEPTION 'abrechnung.angebot: ein Angebot entsteht nur als Entwurf in Version 1.';
    END IF;
    RETURN NEW;
END
$$;

-- Die Pruefungen der einzelnen Spalten gehen mit ihnen.
ALTER TABLE abrechnung.angebot
    DROP CONSTRAINT angebot_aussteller,
    DROP COLUMN aussteller_hinweis,
    DROP COLUMN aussteller_mail,
    DROP COLUMN aussteller_anschrift,
    DROP COLUMN aussteller_name;

COMMIT;
