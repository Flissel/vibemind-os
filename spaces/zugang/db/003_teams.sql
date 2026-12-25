-- ============================================================================
-- Schema `zugang`, Ergaenzung 003: Teams und Kanaele
-- ============================================================================
-- Eine Organisation hat Teams (`team`); ein Mitglied gehoert einem oder mehreren
-- Teams an (`team_mitglied`). Admins der Organisation gehoeren jedem Team an, das
-- steht nicht in der Tabelle, sondern folgt aus `mitglied.admin`.
--
-- `mitglied_kanal` haelt je Mitglied hoechstens eine WhatsApp-Nummer und ein
-- Telegram-Konto. Eine Kennung gehoert ueber alle Organisationen genau einem
-- Konto. Die Formen der Kennungen stehen gleich in kanaele.py.
-- `kanal_code` haelt die einmaligen Codes zum Verknuepfen eines Telegram-Kontos,
-- nur als SHA-256.
--
-- `schluessel.team_auskunft`: Ist es gesetzt, ist der Schluessel ein Team-Schluessel
-- fuer genau dieses Team. Er gehoert keinem Mitglied, hat keine Bereiche und
-- faellt mit seinem Team weg.
--
-- Rein zusaetzlich: Bestehende Tabellen bekommen nur die eine Spalte und ihren
-- Fremdschluessel; keine Zeile wird geaendert. Die neuen Tabellen erben die
-- Rechte aus 001 nicht, darum vergibt diese Datei sie selbst, nur an die Rolle
-- des Dienstes.
--
-- Reihenfolge: erst 003 einspielen, dann den neuen Stand des Dienstes starten.
-- Rueckweg-Datei: rueckweg/003_teams_zurueck.sql
-- ============================================================================

BEGIN;

CREATE TABLE zugang.team (
    org_id uuid NOT NULL REFERENCES zugang.organisation (id) ON DELETE CASCADE,
    kurzname text NOT NULL CHECK (kurzname ~ '^[a-z][a-z0-9-]{1,30}$'),
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    angelegt_am timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, kurzname)
);

CREATE TABLE zugang.team_mitglied (
    org_id uuid NOT NULL,
    team text NOT NULL,
    konto_kennung uuid NOT NULL,
    PRIMARY KEY (org_id, team, konto_kennung),
    FOREIGN KEY (org_id, team) REFERENCES zugang.team (org_id, kurzname) ON DELETE CASCADE,
    FOREIGN KEY (org_id, konto_kennung) REFERENCES zugang.mitglied (org_id, konto_kennung) ON DELETE CASCADE
);

-- Eindeutig je (kanal, kennung) ueber alle Organisationen: eine Nummer gehoert nie zwei Personen.
CREATE TABLE zugang.mitglied_kanal (
    org_id uuid NOT NULL,
    konto_kennung uuid NOT NULL,
    kanal text NOT NULL CHECK (kanal IN ('whatsapp', 'telegram')),
    kennung text NOT NULL,
    bestaetigt_am timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, konto_kennung, kanal),
    UNIQUE (kanal, kennung),
    CONSTRAINT mitglied_kanal_form CHECK ((kanal = 'whatsapp' AND kennung ~ '^\+[1-9][0-9]{6,14}$') OR (kanal = 'telegram' AND kennung ~ '^[1-9][0-9]{0,15}$')),
    FOREIGN KEY (org_id, konto_kennung) REFERENCES zugang.mitglied (org_id, konto_kennung) ON DELETE CASCADE
);

CREATE TABLE zugang.kanal_code (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id uuid NOT NULL,
    konto_kennung uuid NOT NULL,
    sha256 text NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    gueltig_bis timestamptz NOT NULL,
    verbraucht_am timestamptz NULL,
    FOREIGN KEY (org_id, konto_kennung) REFERENCES zugang.mitglied (org_id, konto_kennung) ON DELETE CASCADE
);

CREATE INDEX kanal_code_mitglied ON zugang.kanal_code (org_id, konto_kennung);

ALTER TABLE zugang.schluessel ADD COLUMN team_auskunft text NULL;
ALTER TABLE zugang.schluessel ADD CONSTRAINT schluessel_team_auskunft FOREIGN KEY (org_id, team_auskunft) REFERENCES zugang.team (org_id, kurzname) ON DELETE CASCADE;

-- Neue Tabellen erben die Rechte aus 001 nicht: hier ausdruecklich.
REVOKE ALL ON zugang.team, zugang.team_mitglied, zugang.mitglied_kanal, zugang.kanal_code FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON zugang.team, zugang.team_mitglied, zugang.mitglied_kanal, zugang.kanal_code TO zugang_dienst;

COMMIT;
