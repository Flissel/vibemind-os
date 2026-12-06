-- ============================================================================
-- Schema `abrechnung`: Preisliste, Pakete, Kunden, Angebote, Zaehler, Verlauf
-- ============================================================================
-- Geld sind ganze Cent, Mengen ganze Hundertstel: nur `integer`, nirgends eine
-- Kommazahl. Jede Zeile traegt die Organisation (`org`), ausser in den drei
-- Kind-Tabellen (`position`, `paket_zeile`, `angebot_zeile`), die an der Kennung
-- ihres Elterneintrags haengen. `platz` zaehlt die Zeilen ab 1. `folge` haelt die
-- Reihenfolge des Einfuegens fest, wo sie eine Liste ordnet (Verlauf; Fassungen bei
-- gleichem Tag, Angebote bei gleichem Zeitpunkt, Kunden und Pakete bei gleichem
-- Namen); sie steht in keiner Antwort.
--
-- Die Grenzen (Preis, Menge, Textlaengen, Gueltigkeit in Tagen, Zahl der Zeilen,
-- erlaubte Werte) wiederholen die des Kerns (modell.py, speicher.py);
-- tests/test_schema.py haelt beide gleich. Texte des Verlaufs und Namen von
-- Urhebern haben im Kern keine eigene Grenze und hier auch nicht.
--
-- Was der Kern sperrt, sperrt hier die Datenbank selbst, fuer jede Rolle, auch
-- fuer den Verwalter (Trigger): Der Verlauf wird nur angehaengt, Fassungen bleiben,
-- wie sie sind (Positionen entstehen nur in der Transaktion ihrer Fassung), eine
-- noch nicht gueltige Fassung wird nur verworfen, wenn eine neue sie ersetzt, und eine
-- neue ersetzt hoechstens eine; unter den nicht verworfenen Fassungen kommt jeder Tag
-- hoechstens einmal vor. Pakete und ihre Zeilen bleiben, wie sie sind; ein Paket wird
-- nur ausgeblendet (verworfene Fassungen und ausgeblendete Pakete stehen in Tabellen,
-- an die nur angehaengt wird). Ein Angebot entsteht nur als Entwurf, und ein gesendetes
-- Angebot aendert sich nur noch durch Entscheiden oder Zurueckziehen, ein entschiedenes
-- nur durch Berichtigen mit Grund, ein zurueckgezogenes gar nicht mehr; Inhalt, Nummer
-- und Empfaenger bleiben ab dem Senden, wie sie sind. Absage-, Rueckzugs- und
-- Berichtigungsgrund stehen getrimmt. Leeren (TRUNCATE) ist dort ebenso gesperrt. Die
-- Rechte der Rolle `abrechnung_dienst` sperren zusaetzlich: Sie loescht nur Zeilen eines
-- Entwurfs.
--
-- Nur Kern und Schnittstelle pruefen, nicht die Datenbank: wer welchen Weg gehen darf
-- (Mensch oder Agent), die Bestaetigung beim Annehmen nach Ablauf (die Datenbank nimmt
-- `angenommen` auch nach `gueltig_bis` an, mit oder ohne Bestaetigung) und dass kein
-- Angebot aus einem ausgeblendeten Paket entsteht (ein Angebot kennt sein Paket nicht,
-- seine Zeilen sind Abschriften), ebenso die Preise einer Zeile gegen die Preisliste.
--
-- Das Schema ist NICHT fuer die Daten-Schnittstelle gedacht: `PUBLIC` und, wo es
-- sie gibt, die Supabase-Rollen `anon` und `authenticated` bekommen keine Rechte,
-- und das Schema gehoert nicht in die Liste der veroeffentlichten Schemas.
--
-- Die Rolle `abrechnung_dienst` entsteht hier ohne Anmeldung; ihr Kennwort wird
-- auf dem Rechner der Datenbank gesetzt und steht in keiner Datei des Repos.
--
-- Nicht wiederholbar: Ein zweiter Lauf scheitert am vorhandenen Schema.
-- Rueckweg-Datei: rueckweg/001_abrechnung_zurueck.sql
-- ============================================================================

BEGIN;

CREATE SCHEMA abrechnung;

-- Den Tag einer Fassung haelt die Pruefung beim Festschreiben (`fassung_reihe`, unten) eindeutig,
-- und zwar nur unter den nicht verworfenen: Eine ersetzende Fassung darf am Tag der verworfenen beginnen.
CREATE TABLE abrechnung.fassung (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org text NOT NULL,
    gueltig_ab date NOT NULL,
    angelegt_am timestamptz NOT NULL,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    UNIQUE (org, id)
);

CREATE TABLE abrechnung.position (
    fassung_id uuid NOT NULL REFERENCES abrechnung.fassung (id),
    platz integer NOT NULL CHECK (platz BETWEEN 1 AND 50),
    schluessel text NOT NULL CHECK (schluessel ~ '^[a-z][a-z0-9_]{1,30}$'),
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
    einheit text NOT NULL CHECK (einheit IN ('stunde', 'einmalig', 'monat')),
    preis_cent integer NOT NULL CHECK (preis_cent BETWEEN 0 AND 10000000),
    text text NOT NULL CHECK (char_length(text) BETWEEN 0 AND 500),
    PRIMARY KEY (fassung_id, platz),
    UNIQUE (fassung_id, schluessel)
);

-- Eine Fassung, die eine neue ersetzt hat, bevor sie galt: Sie bleibt stehen und gilt nie. Jede wird
-- hoechstens einmal verworfen, und jede neue ersetzt hoechstens eine; verworfene und ersetzende Fassung
-- gehoeren zur Organisation der Zeile.
CREATE TABLE abrechnung.fassung_verworfen (
    fassung_id uuid PRIMARY KEY,
    org text NOT NULL,
    ersetzt_durch uuid NOT NULL,
    verworfen_am timestamptz NOT NULL,
    UNIQUE (ersetzt_durch),
    CHECK (ersetzt_durch <> fassung_id),
    FOREIGN KEY (org, fassung_id) REFERENCES abrechnung.fassung (org, id),
    FOREIGN KEY (org, ersetzt_durch) REFERENCES abrechnung.fassung (org, id)
);

CREATE TABLE abrechnung.paket (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org text NOT NULL,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
    angelegt_am timestamptz NOT NULL,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    UNIQUE (org, id)
);

CREATE TABLE abrechnung.paket_zeile (
    paket_id uuid NOT NULL REFERENCES abrechnung.paket (id),
    platz integer NOT NULL CHECK (platz BETWEEN 1 AND 50),
    schluessel text NOT NULL CHECK (schluessel ~ '^[a-z][a-z0-9_]{1,30}$'),
    menge_hundertstel integer NOT NULL CHECK (menge_hundertstel BETWEEN 1 AND 100000),
    PRIMARY KEY (paket_id, platz)
);

-- Ein Paket aendert sich nicht; statt es zu aendern, legt die Pflege ein neues an und blendet das
-- alte aus, genau einmal.
CREATE TABLE abrechnung.paket_ausgeblendet (
    paket_id uuid PRIMARY KEY,
    org text NOT NULL,
    ausgeblendet_am timestamptz NOT NULL,
    FOREIGN KEY (org, paket_id) REFERENCES abrechnung.paket (org, id)
);

CREATE TABLE abrechnung.kunde (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org text NOT NULL,
    rechnungsname text NOT NULL CHECK (char_length(rechnungsname) BETWEEN 1 AND 200),
    anschrift text NOT NULL CHECK (char_length(anschrift) BETWEEN 0 AND 500),
    mail text NOT NULL CHECK (char_length(mail) BETWEEN 0 AND 200),
    kontakt_ref text NOT NULL CHECK (char_length(kontakt_ref) BETWEEN 0 AND 100),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    folge bigint GENERATED ALWAYS AS IDENTITY,
    UNIQUE (org, id)
);

CREATE TABLE abrechnung.angebot (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org text NOT NULL,
    kunde_id uuid NOT NULL,
    stand text NOT NULL CHECK (stand IN ('entwurf', 'gesendet', 'angenommen', 'abgelehnt', 'verworfen', 'zurueckgezogen')),
    gueltig_tage integer NOT NULL CHECK (gueltig_tage BETWEEN 1 AND 90),
    angelegt_am timestamptz NOT NULL,
    angelegt_von_name text NOT NULL,
    angelegt_von_art text NOT NULL CHECK (angelegt_von_art IN ('mensch', 'agent')),
    nummer text NULL,
    jahr integer NULL,
    laufend integer NULL CHECK (laufend >= 1),
    gesendet_am timestamptz NULL,
    gueltig_bis date NULL,
    empfaenger_name text NOT NULL DEFAULT '' CHECK (char_length(empfaenger_name) BETWEEN 0 AND 200),
    empfaenger_anschrift text NOT NULL DEFAULT '' CHECK (char_length(empfaenger_anschrift) BETWEEN 0 AND 500),
    entschieden_am timestamptz NULL,
    absage_grund text NOT NULL DEFAULT '' CHECK (char_length(absage_grund) BETWEEN 0 AND 500),
    zurueckgezogen_am timestamptz NULL,
    rueckzug_grund text NOT NULL DEFAULT '' CHECK (char_length(rueckzug_grund) BETWEEN 0 AND 500),
    berichtigung_grund text NOT NULL DEFAULT '' CHECK (char_length(berichtigung_grund) BETWEEN 0 AND 500),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    von_mensch_bearbeitet boolean NOT NULL DEFAULT false,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    UNIQUE (org, jahr, laufend),
    FOREIGN KEY (org, kunde_id) REFERENCES abrechnung.kunde (org, id)
);

-- Nummer, Jahr, laufende Zahl, Sendezeit, Gueltigkeit und Empfaenger gibt es genau ab dem
-- Senden (auch zurueckgezogen behaelt sie); ein Entwurf und ein verworfenes Angebot haben
-- nichts davon und auch keinen Grund einer Berichtigung.
ALTER TABLE abrechnung.angebot ADD CONSTRAINT angebot_festgeschrieben CHECK (
    CASE WHEN stand IN ('entwurf', 'verworfen')
        THEN num_nonnulls(nummer, jahr, laufend, gesendet_am, gueltig_bis) = 0
             AND empfaenger_name = '' AND empfaenger_anschrift = ''
             AND berichtigung_grund = ''
        ELSE num_nulls(nummer, jahr, laufend, gesendet_am, gueltig_bis) = 0
             AND empfaenger_name <> ''
    END
);

-- Einen Zeitpunkt der Entscheidung gibt es genau bei angenommen und abgelehnt (Verwerfen,
-- Zurueckziehen und Aufheben setzen keinen), einen Absagegrund genau bei abgelehnt. Zeitpunkt
-- und Grund des Zurueckziehens gibt es genau bei zurueckgezogen.
ALTER TABLE abrechnung.angebot ADD CONSTRAINT angebot_entschieden CHECK (
    (entschieden_am IS NOT NULL) = (stand IN ('angenommen', 'abgelehnt'))
    AND (absage_grund <> '') = (stand = 'abgelehnt')
    AND (zurueckgezogen_am IS NOT NULL) = (stand = 'zurueckgezogen')
    AND (rueckzug_grund <> '') = (stand = 'zurueckgezogen')
);

-- Der Kern trimmt jeden Grund und weist einen leeren ab: Ein Grund steht ohne Leerzeichen am Rand, einer
-- nur aus Leerzeichen also nie (leer ist er nur, wo der Stand keinen hat, siehe oben).
ALTER TABLE abrechnung.angebot ADD CONSTRAINT angebot_gruende_getrimmt CHECK (
    absage_grund = btrim(absage_grund) AND rueckzug_grund = btrim(rueckzug_grund)
    AND berichtigung_grund = btrim(berichtigung_grund)
);

CREATE TABLE abrechnung.angebot_zeile (
    angebot_id uuid NOT NULL REFERENCES abrechnung.angebot (id),
    platz integer NOT NULL CHECK (platz BETWEEN 1 AND 50),
    schluessel text NOT NULL CHECK (schluessel ~ '^[a-z][a-z0-9_]{1,30}$'),
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
    einheit text NOT NULL CHECK (einheit IN ('stunde', 'einmalig', 'monat')),
    text text NOT NULL CHECK (char_length(text) BETWEEN 0 AND 500),
    menge_hundertstel integer NOT NULL CHECK (menge_hundertstel BETWEEN 1 AND 100000),
    einzelpreis_cent integer NOT NULL CHECK (einzelpreis_cent BETWEEN 0 AND 10000000),
    listenpreis_cent integer NOT NULL CHECK (listenpreis_cent BETWEEN 0 AND 10000000),
    grund text NOT NULL CHECK (char_length(grund) BETWEEN 0 AND 500),
    PRIMARY KEY (angebot_id, platz)
);

CREATE TABLE abrechnung.zaehler (
    org text NOT NULL,
    jahr integer NOT NULL,
    laufend integer NOT NULL CHECK (laufend >= 1),
    PRIMARY KEY (org, jahr)
);

CREATE TABLE abrechnung.verlauf (
    folge bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    org text NOT NULL,
    zeit timestamptz NOT NULL,
    urheber_name text NOT NULL,
    urheber_art text NOT NULL CHECK (urheber_art IN ('mensch', 'agent')),
    urheber_kennung text NOT NULL,
    art text NOT NULL,
    bezug text NOT NULL,
    alt text NOT NULL,
    neu text NOT NULL
);

CREATE INDEX angebot_org_angelegt ON abrechnung.angebot (org, angelegt_am, folge);
CREATE INDEX verlauf_org_folge ON abrechnung.verlauf (org, folge);

-- ----------------------------------------------------------------------------
-- Sperren. Trigger gelten fuer jede Rolle, auch fuer den Verwalter.
-- ----------------------------------------------------------------------------

-- Verlauf, Fassung, Position, Paket, Paketzeile, verworfene Fassungen und ausgeblendete Pakete: nur
-- anhaengen, nie aendern, loeschen oder leeren. Ein Paket wird nicht geaendert, sondern ausgeblendet
-- (eigene Tabelle); statt es zu aendern, legt die Pflege ein neues an.
CREATE FUNCTION abrechnung.unveraenderlich() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    RAISE EXCEPTION 'abrechnung.%: % ist gesperrt, hier wird nur angehaengt.', TG_TABLE_NAME, TG_OP;
END
$$;

CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.verlauf
    FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.verlauf
    FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.fassung
    FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.fassung
    FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.position
    FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.position
    FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.paket
    FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.paket
    FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.paket_zeile
    FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.paket_zeile
    FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.fassung_verworfen
    FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.fassung_verworfen
    FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.paket_ausgeblendet
    FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.paket_ausgeblendet
    FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();

-- Eine Position entsteht nur in der Transaktion, die ihre Fassung anlegt; eine bestehende Fassung
-- bekommt nie eine neue Position. Verglichen wird `xmin` der Fassung (xid, 32 Bit) mit der eigenen
-- Transaktion: pg_current_xact_id() gibt die Kennung der obersten Transaktion als xid8 (64 Bit),
-- die Umwandlung nach xid nimmt davon die unteren 32 Bit. Eine Fassung aus einer anderen, auch einer
-- noch laufenden fremden Transaktion passt nie. Folge: Fassung und Positionen entstehen in derselben
-- Transaktion und nicht innerhalb eines SAVEPOINT (dort traegt die Fassung die Kennung der
-- Untertransaktion), so wie der Speicher es tut.
CREATE FUNCTION abrechnung.position_sperre() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM abrechnung.fassung f
                   WHERE f.id = NEW.fassung_id AND f.xmin = pg_current_xact_id()::xid) THEN
        RAISE EXCEPTION 'abrechnung.position: nur in der Transaktion, die die Fassung anlegt.';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER nur_mit_der_fassung BEFORE INSERT ON abrechnung.position
    FOR EACH ROW EXECUTE FUNCTION abrechnung.position_sperre();

-- Verworfen wird eine Fassung nur, wenn sie noch nicht gilt (ihr Tag liegt nach dem deutschen Tag
-- aus now(), dem Beginn der Transaktion), und nur in der Transaktion, die die ersetzende Fassung
-- anlegt: Verglichen wird `xmin` der ersetzenden Fassung, wie bei den Positionen (dort auch, warum
-- nicht innerhalb eines SAVEPOINT).
CREATE FUNCTION abrechnung.fassung_verworfen_sperre() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM abrechnung.fassung f
                   WHERE f.id = NEW.ersetzt_durch AND f.xmin = pg_current_xact_id()::xid) THEN
        RAISE EXCEPTION 'abrechnung.fassung_verworfen: nur in der Transaktion, die die ersetzende Fassung anlegt.';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM abrechnung.fassung f
                   WHERE f.id = NEW.fassung_id AND f.gueltig_ab > (now() AT TIME ZONE 'Europe/Berlin')::date) THEN
        RAISE EXCEPTION 'abrechnung.fassung_verworfen: nur eine Fassung, die noch nicht gilt.';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER nur_beim_ersetzen BEFORE INSERT ON abrechnung.fassung_verworfen
    FOR EACH ROW EXECUTE FUNCTION abrechnung.fassung_verworfen_sperre();

-- Die Pruefung beim Festschreiben (aufgeschoben bis zum COMMIT, wenn auch das Verwerfen in derselben
-- Transaktion steht): Unter den nicht verworfenen Fassungen einer Organisation kommt jeder Tag
-- hoechstens einmal vor, und eine neue beginnt nach allen anderen, die schon vor dieser Transaktion
-- da waren. Damit zwei zugleich festgeschriebene Transaktionen einander sehen, nimmt die Pruefung
-- dieselbe Sperre je Organisation wie der Speicher und liest danach neu; das gelingt nur in READ
-- COMMITTED (in REPEATABLE READ bliebe der Stand vom Beginn der Transaktion), darum nur dort. Die
-- Meldung traegt den Namen `fassung_reihe`, den der Speicher in den Fehler des Kerns uebersetzt.
CREATE FUNCTION abrechnung.fassung_reihe() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'abrechnung.fassung: eine neue Fassung nur in READ COMMITTED.';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtext('abrechnung.fassung'), hashtext(NEW.org));
    IF EXISTS (SELECT 1 FROM abrechnung.fassung_verworfen v WHERE v.fassung_id = NEW.id) THEN
        RETURN NULL;
    END IF;
    IF EXISTS (SELECT 1 FROM abrechnung.fassung f
               WHERE f.org = NEW.org AND f.id <> NEW.id
                 AND (f.gueltig_ab = NEW.gueltig_ab
                      OR (f.gueltig_ab > NEW.gueltig_ab AND f.xmin <> pg_current_xact_id()::xid))
                 AND NOT EXISTS (SELECT 1 FROM abrechnung.fassung_verworfen v WHERE v.fassung_id = f.id)) THEN
        RAISE EXCEPTION USING ERRCODE = 'exclusion_violation', CONSTRAINT = 'fassung_reihe',
            MESSAGE = 'abrechnung.fassung: eine neue Fassung gilt nach allen nicht verworfenen, jeder Tag einmal.';
    END IF;
    RETURN NULL;
END
$$;

CREATE CONSTRAINT TRIGGER fassung_reihe AFTER INSERT ON abrechnung.fassung
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION abrechnung.fassung_reihe();

-- Ein Angebot aendert sich nur auf den Wegen des Kerns, und jeder Weg nur in seinen Spalten:
-- Ein Entwurf bekommt neuen Inhalt, wird gesendet (Nummer, Empfaenger, Gueltigkeit) oder
-- verworfen; ein gesendetes wird angenommen, abgelehnt oder zurueckgezogen (Zeitpunkt, Grund).
-- Eine Entscheidung wird berichtigt: zur anderen Entscheidung oder zurueck nach gesendet, immer
-- mit einem Grund der Berichtigung. Ein verworfenes und ein zurueckgezogenes Angebot aendern sich
-- nie mehr. Im Entwurf geht das Merkmal des Menschen nicht verloren, und die Version sinkt nicht.
-- `folge` aendert sich auf keinem Weg. Loeschen laesst sich hoechstens ein Entwurf.
CREATE FUNCTION abrechnung.angebot_sperre() RETURNS trigger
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

CREATE TRIGGER nur_wege_des_kerns BEFORE UPDATE OR DELETE ON abrechnung.angebot
    FOR EACH ROW EXECUTE FUNCTION abrechnung.angebot_sperre();

-- Ein Angebot entsteht nur als Entwurf in Version 1, ohne Nummer und ohne die uebrigen Felder des
-- Sendens, der Entscheidung, des Zurueckziehens und des Berichtigens; dorthin kommt es nur ueber die
-- Wege oben.
CREATE FUNCTION abrechnung.angebot_neu_sperre() RETURNS trigger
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

CREATE TRIGGER nur_als_entwurf BEFORE INSERT ON abrechnung.angebot
    FOR EACH ROW EXECUTE FUNCTION abrechnung.angebot_neu_sperre();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.angebot
    FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();

-- Zeilen aendern sich nur, solange ihr Angebot ein Entwurf ist. FOR SHARE haelt das Angebot
-- fest, bis die Transaktion endet: Ein gleichzeitiges Senden wartet darauf.
CREATE FUNCTION abrechnung.angebot_zeile_sperre() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    stand_jetzt text;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        SELECT a.stand INTO stand_jetzt FROM abrechnung.angebot a WHERE a.id = OLD.angebot_id FOR SHARE;
        IF stand_jetzt <> 'entwurf' THEN
            RAISE EXCEPTION 'abrechnung.angebot_zeile: das Angebot ist im Stand % gesperrt.', stand_jetzt;
        END IF;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        SELECT a.stand INTO stand_jetzt FROM abrechnung.angebot a WHERE a.id = NEW.angebot_id FOR SHARE;
        IF stand_jetzt <> 'entwurf' THEN
            RAISE EXCEPTION 'abrechnung.angebot_zeile: das Angebot ist im Stand % gesperrt.', stand_jetzt;
        END IF;
        RETURN NEW;
    END IF;
    RETURN OLD;
END
$$;

CREATE TRIGGER nur_im_entwurf BEFORE INSERT OR UPDATE OR DELETE ON abrechnung.angebot_zeile
    FOR EACH ROW EXECUTE FUNCTION abrechnung.angebot_zeile_sperre();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.angebot_zeile
    FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();

-- ----------------------------------------------------------------------------
-- Rechte: nur die Rolle des Dienstes. Alles andere wird ausdruecklich entzogen,
-- damit Vorgaben der Datenbank (ALTER DEFAULT PRIVILEGES) hier nichts oeffnen.
-- ----------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'abrechnung_dienst') THEN
        CREATE ROLE abrechnung_dienst NOLOGIN;
    END IF;
END
$$;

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

GRANT USAGE ON SCHEMA abrechnung TO abrechnung_dienst;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA abrechnung TO abrechnung_dienst;
GRANT UPDATE ON abrechnung.kunde, abrechnung.angebot, abrechnung.zaehler TO abrechnung_dienst;
GRANT DELETE ON abrechnung.angebot_zeile TO abrechnung_dienst;

COMMIT;
