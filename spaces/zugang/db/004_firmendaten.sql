-- ============================================================================
-- Schema `zugang`, Ergaenzung 004: Firmendaten
-- ============================================================================
-- Jede Organisation hat hoechstens eine Zeile: Firma, Anschrift, Mail, ein Satz
-- zur Umsatzsteuer (`hinweis`) und die Steuernummer. Ohne Zeile sind keine
-- Firmendaten hinterlegt; leere Zeilen gibt es nicht. `geaendert_von` ist die
-- Kennung des Kontos, das zuletzt gespeichert hat (ohne Fremdschluessel: Der
-- Betreiber muss kein Mitglied sein).
--
-- Die Grenzen prueft der Dienst vorher (dienst.py, FirmendatenEin); hier stehen
-- sie noch einmal, damit nichts anderes hineinkommt.
--
-- Rein zusaetzlich: Bestehende Tabellen und Zeilen bleiben, wie sie sind. Die neue
-- Tabelle erbt die Rechte aus 001 nicht, darum vergibt diese Datei sie selbst, nur
-- an die Rolle des Dienstes und ohne DELETE: Eine Zeile faellt nur mit ihrer
-- Organisation weg.
--
-- Der Fremdschluessel sperrt kurz `zugang.organisation`. Kommt die Sperre nicht
-- binnen fuenf Sekunden, bricht die Datei ab und laesst sich erneut einspielen.
--
-- Reihenfolge: erst 004 einspielen, dann den neuen Stand des Dienstes starten.
-- Pruefung: verify_004.sql. Rueckweg-Datei: rueckweg/004_firmendaten_zurueck.sql
-- ============================================================================

BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE TABLE zugang.firmendaten (
    org_id uuid PRIMARY KEY REFERENCES zugang.organisation (id) ON DELETE CASCADE,
    firma text NOT NULL CHECK (length(firma) BETWEEN 1 AND 200 AND firma = btrim(firma)),
    anschrift text NOT NULL CHECK (length(anschrift) BETWEEN 1 AND 500),
    mail text NOT NULL DEFAULT '' CHECK (length(mail) <= 200),
    hinweis text NOT NULL DEFAULT '' CHECK (length(hinweis) <= 1000),
    steuernummer text NOT NULL DEFAULT '' CHECK (length(steuernummer) <= 50),
    geaendert_am timestamptz NOT NULL,
    geaendert_von uuid NOT NULL
);

-- Neue Tabellen erben die Rechte aus 001 nicht: hier ausdruecklich.
REVOKE ALL ON zugang.firmendaten FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON zugang.firmendaten TO zugang_dienst;

COMMIT;
