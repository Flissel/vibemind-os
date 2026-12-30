-- Rueckweg zu 002_projekt_und_vertrag.sql: entfernt Vertraege, Projekt und Sales-Kontakt am Angebot und
-- die Steuernummer am Kunden und stellt die Sperre des Angebots wieder her, wie 001 sie anlegt. Danach
-- steht das Schema wieder auf 001; die Daten aus der Zeit von 001 bleiben. Vorher den Dienst stoppen.
--
-- Der Rueckweg loescht keine Daten, die nur 002 kennt: Gibt es einen Vertrag, ein Angebot an ein Projekt
-- (ohne Kunden) oder einen Kunden mit Steuernummer, weigert er sich, ehe er etwas aendert.
-- Ist 004 oder 003 eingespielt, weigert er sich ebenso: zuerst rueckweg/004_aussteller_abbild_zurueck.sql,
-- dann rueckweg/003_vertrag_weitergabe_zurueck.sql.
-- Fasst nichts ausserhalb des Schemas `abrechnung` an; die Rolle des Dienstes bleibt.

BEGIN;

-- Erst pruefen, dann aendern. Die Sperre haelt die drei Tabellen fest, bis die Transaktion endet.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_attribute
               WHERE attrelid = 'abrechnung.angebot'::regclass AND attname = 'aussteller_name' AND NOT attisdropped) THEN
        RAISE EXCEPTION 'abrechnung 002 zurueck: zuerst den Rueckweg 004 einspielen.';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_attribute
               WHERE attrelid = 'abrechnung.vertrag'::regclass AND attname = 'weitergegeben_am' AND NOT attisdropped) THEN
        RAISE EXCEPTION 'abrechnung 002 zurueck: zuerst den Rueckweg 003 einspielen.';
    END IF;
    LOCK TABLE abrechnung.vertrag, abrechnung.angebot, abrechnung.kunde IN ACCESS EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM abrechnung.vertrag) THEN
        RAISE EXCEPTION 'abrechnung 002 zurueck: verweigert, es gibt Vertraege.';
    END IF;
    IF EXISTS (SELECT 1 FROM abrechnung.angebot WHERE kunde_id IS NULL) THEN
        RAISE EXCEPTION 'abrechnung 002 zurueck: verweigert, es gibt Angebote an ein Projekt.';
    END IF;
    IF EXISTS (SELECT 1 FROM abrechnung.kunde WHERE steuernummer <> '') THEN
        RAISE EXCEPTION 'abrechnung 002 zurueck: verweigert, es gibt Kunden mit Steuernummer.';
    END IF;
END
$$;

-- Die Trigger der Tabelle gehen mit ihr.
DROP TABLE abrechnung.vertrag;
DROP FUNCTION abrechnung.vertrag_neu_sperre();

-- Ein Angebot mit Kunden hat Projekt und Sales-Kontakt leer (`angebot_empfaenger`); sie gehen ohne Verlust.
ALTER TABLE abrechnung.angebot DROP CONSTRAINT angebot_empfaenger;
ALTER TABLE abrechnung.angebot DROP CONSTRAINT angebot_org_id;
ALTER TABLE abrechnung.angebot DROP COLUMN projekt_ref, DROP COLUMN kontakt_ref;
ALTER TABLE abrechnung.angebot ALTER COLUMN kunde_id SET NOT NULL;

DROP INDEX abrechnung.kunde_org_kontakt;
ALTER TABLE abrechnung.kunde DROP COLUMN steuernummer;

-- Wortgleich wie in 001_abrechnung.sql.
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
    erlaubt := CASE
        WHEN OLD.stand = 'entwurf' AND NEW.stand = 'entwurf'
            THEN ARRAY['kunde_id', 'gueltig_tage', 'version', 'von_mensch_bearbeitet']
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

COMMIT;
