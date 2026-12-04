-- ============================================================================
-- Schema `zugang`: Organisationen, Mitglieder, Schluessel, Regeln, Einladungen
-- ============================================================================
-- Datenmodell nach dem Muster eines Modell-Gateways: Regeln auf den Ebenen
-- Organisation ('org'), Mitglied ('member') und Schluessel ('key'). Jede Zeile
-- traegt die Organisation; der Dienst fragt nie ohne sie.
--
-- Das Schema ist NICHT fuer die Daten-Schnittstelle gedacht: Die Rollen `anon`
-- und `authenticated` bekommen keine Rechte, und das Schema gehoert nicht in die
-- Liste der veroeffentlichten Schemas.
--
-- Die Rolle `zugang_dienst` entsteht hier ohne Anmeldung. Ihr Kennwort wird auf
-- dem Rechner der Datenbank gesetzt (deploy/ausrollen.md) und steht in keiner Datei
-- des Repos.
--
-- Anwenden und Rueckweg: deploy/ausrollen.md. Rueckweg-Datei: rueckweg/001_zugang_zurueck.sql
-- ============================================================================

BEGIN;

CREATE SCHEMA zugang;

CREATE TABLE zugang.organisation (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kurzname text NOT NULL UNIQUE CHECK (kurzname ~ '^[a-z][a-z0-9-]{1,62}$'),
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    angelegt_am timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE zugang.mitglied (
    org_id uuid NOT NULL REFERENCES zugang.organisation (id) ON DELETE CASCADE,
    konto_kennung uuid NOT NULL,
    mail text NOT NULL CHECK (length(mail) BETWEEN 3 AND 320),
    admin boolean NOT NULL DEFAULT false,
    angelegt_am timestamptz NOT NULL DEFAULT now(),
    -- Leer, solange ein eingeladenes Mitglied sein Passwort noch nicht selbst gesetzt hat.
    -- Nur dann darf ein Admin einen neuen Einladungs-Link ausstellen.
    aktiviert_am timestamptz NULL,
    PRIMARY KEY (org_id, konto_kennung)
);

CREATE TABLE zugang.schluessel (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id uuid NOT NULL REFERENCES zugang.organisation (id) ON DELETE CASCADE,
    sha256 text NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    konto_kennung uuid NULL,
    angelegt_am timestamptz NOT NULL DEFAULT now(),
    widerrufen_am timestamptz NULL,
    FOREIGN KEY (org_id, konto_kennung) REFERENCES zugang.mitglied (org_id, konto_kennung) ON DELETE CASCADE
);

CREATE TABLE zugang.regel (
    org_id uuid NOT NULL REFERENCES zugang.organisation (id) ON DELETE CASCADE,
    ebene text NOT NULL CHECK (ebene IN ('org', 'member', 'key')),
    betrifft text NOT NULL,
    gesperrt boolean NULL,
    bereiche text[] NULL,
    meldung text NOT NULL DEFAULT '' CHECK (length(meldung) <= 500),
    UNIQUE (org_id, ebene, betrifft)
);

CREATE TABLE zugang.einladung (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id uuid NOT NULL REFERENCES zugang.organisation (id) ON DELETE CASCADE,
    konto_kennung uuid NOT NULL,
    sha256 text NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    gueltig_bis timestamptz NOT NULL,
    verbraucht_am timestamptz NULL,
    FOREIGN KEY (org_id, konto_kennung) REFERENCES zugang.mitglied (org_id, konto_kennung) ON DELETE CASCADE
);

CREATE INDEX einladung_mitglied ON zugang.einladung (org_id, konto_kennung);
CREATE INDEX mitglied_konto ON zugang.mitglied (konto_kennung);

-- Rechte: nur die Rolle des Dienstes. Alles andere wird ausdruecklich entzogen, damit
-- Vorgaben der Datenbank (ALTER DEFAULT PRIVILEGES) hier nichts oeffnen.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'zugang_dienst') THEN
        CREATE ROLE zugang_dienst NOLOGIN;
    END IF;
END
$$;

REVOKE ALL ON SCHEMA zugang FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL TABLES IN SCHEMA zugang FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA zugang TO zugang_dienst;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA zugang TO zugang_dienst;

COMMIT;
