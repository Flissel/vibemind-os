-- ============================================================================
-- Schema `portfolio`: Organisation, Abteilungen, Mitglieder, Anwaerter, Ziele,
-- Projekte mit Anteilen und Arbeitspaketen, Eingang und Bewertung, Entscheidungen,
-- Vorziehen, Kapazitaet, Gespraeche, Plan-Vorschlaege, Tagesgrenzen, Verlaeufe
-- und das Protokoll der Zugriffe
-- ============================================================================
-- Eine Tabelle je Objektart des Speichers (speicher.py); die Spalten heissen wie die
-- Felder der Datenklassen (modell.py, eingang.py, bewertung.py, gespraech.py). Jede
-- Zeile traegt die Organisation (`org`), ausser der Kind-Tabelle `gespraech_nachricht`:
-- Sie verweist nur auf ihr Gespraech (das selbst die Organisation traegt) und auf
-- nichts sonst, kann also nicht in eine andere Organisation zeigen. Alle anderen
-- Verweise gehen ueber (org, Kennung) und zeigen so nie in eine andere Organisation,
-- auch die der Plan-Anteile (Plan, Abteilung, wer bestaetigt hat). Kennungen sind 32
-- Zeichen hex (wie `uuid4().hex` im Speicher). `folge` haelt die Reihenfolge des
-- Einfuegens fest, wo sie eine Liste ordnet (im Gedaechtnis: die Reihenfolge des
-- Anlegens); sie steht in keiner Antwort. `platz` zaehlt die Nachrichten eines
-- Gespraechs und die Anteile eines Plans ab 1.
--
-- Braucht eine Datenbank mit Kodierung UTF8 (`normalize`) und Postgres ab 13
-- (`gen_random_uuid`).
--
-- Werte, die der Speicher als ganze Einheit schreibt und nie einzeln aendert, stehen
-- als jsonb: die Aufwandsangaben einer Einreichung, die Sichten einer Bewertung, der
-- Entwurf eines Gespraechs und die Pakete eines vorgeschlagenen Anteils.
--
-- Geld gibt es hier nicht. Der Vertrag steht nur als Verweis da (`vertrag_verweis`,
-- hoechstens 300 Zeichen, nie etwas, das wie eine Kontonummer aussieht); kein Name
-- einer Tabelle oder Spalte nennt Geld oder Bankdaten (tests/test_schema.py).
--
-- Die Grenzen (Textlaengen, Zahlen, erlaubte Werte, Monate) wiederholen die des Kerns;
-- tests/test_schema.py haelt beide gleich. Massgeblich bleiben die Pruefungen im Kern:
-- Die Datenbank faengt nur ab, was an ihnen vorbei kaeme. Texte der Verlaeufe haben im
-- Kern keine eigene Grenze und hier auch nicht.
--
-- Was der Kern sperrt, sperrt hier die Datenbank selbst, fuer jede Rolle, auch fuer den
-- Verwalter (Trigger): Verlauf, Verlauf der Organisation, Zugriffe, Entscheidungen,
-- Bewertungen und die Nachrichten der Gespraeche werden nur angehaengt (aendern,
-- loeschen und leeren gesperrt). Aus allen anderen Tabellen wird nie eine Zeile
-- geloescht und keine geleert. Ein Anwaerter verschwindet darum nicht, wenn er
-- eingeordnet oder abgelehnt wird (im Gedaechtnis faellt er aus der Liste der
-- Wartenden): Er bekommt den Stand `eingeordnet` oder `abgelehnt` mit dem Zeitpunkt
-- (`entschieden_am`), danach aendert er sich nie mehr. Die letzte Ablehnung einer
-- Kennung ist die juengste Zeile mit `abgelehnt`. Hoechstens ein wartender Anwaerter je
-- Kennung, ein offener Pruefauftrag, ein aktives Vorziehen und ein entstehender oder
-- offener Plan je Projekt: Das haelt der Kern unter seinem Schloss und die Datenbank
-- zusaetzlich mit einem Index. Die Tagesgrenze je Lauf haelt die Datenbank selbst
-- (`zahl` hoechstens `GRENZE`). Die Rechte der Rolle `portfolio_dienst` sperren
-- zusaetzlich: kein Loeschen, und Aendern nur, wo der Kern aendert.
--
-- Nur Kern und Schnittstelle pruefen, nicht die Datenbank: Rechte der Personen, die
-- Wege zwischen den Staenden von Projekten, Plaenen und Gespraechen, Fristen und die
-- Frist nach einer Ablehnung, dass Abteilungsnamen ohne Ruecksicht auf Gross- und
-- Kleinschreibung einmalig sind und dass die Organisation nie ohne Geschaeftsfuehrung
-- ist.
--
-- Das Schema ist NICHT fuer die Daten-Schnittstelle gedacht: `PUBLIC` und, wo es
-- sie gibt, die Supabase-Rollen `anon` und `authenticated` bekommen keine Rechte,
-- und das Schema gehoert nicht in die Liste der veroeffentlichten Schemas.
--
-- Die Rolle `portfolio_dienst` entsteht hier ohne Anmeldung; ihr Kennwort wird
-- auf dem Rechner der Datenbank gesetzt und steht in keiner Datei des Repos.
--
-- Nicht wiederholbar: Ein zweiter Lauf scheitert am vorhandenen Schema.
-- Rueckweg-Datei: rueckweg/001_portfolio_zurueck.sql
-- ============================================================================

BEGIN;

CREATE SCHEMA portfolio;

-- Eine Organisation gibt es, sobald sie etwas hat; ein Anwaerter meldet sich nur bei einer, die es gibt.
CREATE TABLE portfolio.organisation (
    org text NOT NULL PRIMARY KEY,
    schwelle integer NOT NULL DEFAULT 70 CHECK (schwelle BETWEEN 0 AND 100)
);

CREATE TABLE portfolio.abteilung (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL REFERENCES portfolio.organisation (org),
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80),
    folge bigint GENERATED ALWAYS AS IDENTITY,
    UNIQUE (org, id)
);

CREATE TABLE portfolio.mitglied (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80),
    abteilung_id text NOT NULL,
    stufe text NOT NULL CHECK (stufe IN ('mitarbeit', 'leitung', 'geschaeftsfuehrung')),
    zugang_kennung text NULL CHECK (char_length(zugang_kennung) BETWEEN 1 AND 200),
    folge bigint GENERATED ALWAYS AS IDENTITY,
    UNIQUE (org, id),
    UNIQUE (org, zugang_kennung),
    FOREIGN KEY (org, abteilung_id) REFERENCES portfolio.abteilung (org, id)
);

-- Wer sich gemeldet hat. Einordnen und Ablehnen loeschen ihn nicht, sie setzen Stand und Zeitpunkt.
CREATE TABLE portfolio.anwaerter (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL REFERENCES portfolio.organisation (org),
    kennung text NOT NULL CHECK (char_length(kennung) BETWEEN 1 AND 200),
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80),
    gemeldet_am timestamptz NOT NULL,
    stand text NOT NULL DEFAULT 'wartet' CHECK (stand IN ('wartet', 'eingeordnet', 'abgelehnt')),
    entschieden_am timestamptz NULL,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    CHECK ((entschieden_am IS NULL) = (stand = 'wartet'))
);

CREATE TABLE portfolio.ziel (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL REFERENCES portfolio.organisation (org),
    text text NOT NULL CHECK (char_length(text) BETWEEN 1 AND 300),
    beendet_am timestamptz NULL,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    UNIQUE (org, id)
);

CREATE TABLE portfolio.projekt (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 120),
    stand text NOT NULL CHECK (stand IN ('vorhaben', 'in_pruefung', 'angenommen', 'laeuft', 'abgeschlossen', 'abgelehnt', 'zurueckgestellt', 'ruht', 'abgebrochen')),
    art text NOT NULL CHECK (art IN ('intern', 'extern')),
    auftraggeber text NOT NULL CHECK (char_length(auftraggeber) BETWEEN 0 AND 200),
    projektleitung_id text NULL,
    eingereicht_von_id text NOT NULL,
    eingereicht_am timestamptz NOT NULL,
    vertragsstand text NOT NULL DEFAULT 'kein' CHECK (vertragsstand IN ('kein', 'angebot', 'beauftragt', 'unterschrieben')),
    termin date NULL,
    vertrag_verweis text NOT NULL DEFAULT '' CHECK (length(vertrag_verweis) <= 300),
    folge bigint GENERATED ALWAYS AS IDENTITY,
    UNIQUE (org, id),
    FOREIGN KEY (org, projektleitung_id) REFERENCES portfolio.mitglied (org, id),
    FOREIGN KEY (org, eingereicht_von_id) REFERENCES portfolio.mitglied (org, id)
);

-- Ohne Vertrag gibt es keinen Verweis (modell.vertrag_fehler).
ALTER TABLE portfolio.projekt ADD CONSTRAINT projekt_ohne_vertrag_ohne_verweis CHECK (
    vertragsstand <> 'kein' OR vertrag_verweis = ''
);

-- Bankdaten gibt es nirgends: Wie im Kern wird der Verweis nach NFKC und ohne Leerraum, ohne Ruecksicht
-- auf Gross- und Kleinschreibung, gegen das Muster einer Kontonummer (IBAN) geprueft.
ALTER TABLE portfolio.projekt ADD CONSTRAINT projekt_verweis_ohne_bankdaten CHECK (
    regexp_replace(normalize(vertrag_verweis, NFKC), '\s', '', 'g') !~* '[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}'
);

CREATE TABLE portfolio.anteil (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    projekt_id text NOT NULL,
    abteilung_id text NOT NULL,
    start_monat text NOT NULL CHECK (start_monat ~ '^20[0-9]{2}-(0[1-9]|1[0-2])$'),
    end_monat text NOT NULL CHECK (end_monat ~ '^20[0-9]{2}-(0[1-9]|1[0-2])$'),
    folge bigint GENERATED ALWAYS AS IDENTITY,
    CHECK (end_monat COLLATE "C" >= start_monat COLLATE "C"),
    UNIQUE (org, id),
    UNIQUE (projekt_id, abteilung_id),
    FOREIGN KEY (org, projekt_id) REFERENCES portfolio.projekt (org, id),
    FOREIGN KEY (org, abteilung_id) REFERENCES portfolio.abteilung (org, id)
);

CREATE TABLE portfolio.arbeitspaket (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    anteil_id text NOT NULL,
    titel text NOT NULL CHECK (char_length(titel) BETWEEN 1 AND 200),
    aufwand_pt integer NOT NULL CHECK (aufwand_pt BETWEEN 1 AND 5000),
    stand text NOT NULL DEFAULT 'offen' CHECK (stand IN ('offen', 'in_arbeit', 'erledigt')),
    erledigt_von_id text NULL,
    erledigt_am timestamptz NULL,
    auftrag_id text NULL,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    CHECK ((erledigt_am IS NULL) = (stand <> 'erledigt') AND (erledigt_von_id IS NULL) = (erledigt_am IS NULL)),
    UNIQUE (org, id),
    FOREIGN KEY (org, anteil_id) REFERENCES portfolio.anteil (org, id),
    FOREIGN KEY (org, erledigt_von_id) REFERENCES portfolio.mitglied (org, id)
);

-- Verlauf eines Projekts. `urheber_id` ist leer, wo kein Mitglied geschrieben hat (Agent, Pruefung ohne
-- verlangendes Mitglied).
CREATE TABLE portfolio.verlauf (
    folge bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id text NOT NULL UNIQUE DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    projekt_id text NOT NULL,
    zeit timestamptz NOT NULL,
    urheber_id text NOT NULL CHECK (urheber_id = '' OR urheber_id ~ '^[0-9a-f]{32}$'),
    art text NOT NULL,
    alt text NOT NULL,
    neu text NOT NULL,
    FOREIGN KEY (org, projekt_id) REFERENCES portfolio.projekt (org, id)
);

-- Verlauf der Organisation. `urheber_id` ist leer bei der Meldung eines Anwaerters (er ist kein Mitglied).
CREATE TABLE portfolio.org_verlauf (
    folge bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id text NOT NULL UNIQUE DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL REFERENCES portfolio.organisation (org),
    zeit timestamptz NOT NULL,
    urheber_id text NOT NULL CHECK (urheber_id = '' OR urheber_id ~ '^[0-9a-f]{32}$'),
    art text NOT NULL,
    alt text NOT NULL,
    neu text NOT NULL
);

-- Protokoll: wer wann ueber welchen Weg ein vertrauliches Feld eines Projekts bekam. Nie der Wert.
CREATE TABLE portfolio.zugriff (
    folge bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id text NOT NULL UNIQUE DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    zeit timestamptz NOT NULL,
    mitglied_id text NOT NULL,
    projekt_id text NOT NULL,
    feld text NOT NULL CHECK (feld <> ''),
    weg text NOT NULL CHECK (weg <> ''),
    FOREIGN KEY (org, mitglied_id) REFERENCES portfolio.mitglied (org, id),
    FOREIGN KEY (org, projekt_id) REFERENCES portfolio.projekt (org, id)
);

-- Die Angaben eines Vorhabens (eingang.Angaben) Feld fuer Feld; je Projekt eine Einreichung.
CREATE TABLE portfolio.einreichung (
    projekt_id text NOT NULL PRIMARY KEY,
    org text NOT NULL,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 120),
    art text NOT NULL CHECK (art IN ('intern', 'extern')),
    auftraggeber text NOT NULL CHECK (char_length(auftraggeber) BETWEEN 0 AND 200),
    ziel text NOT NULL CHECK (char_length(ziel) BETWEEN 0 AND 200),
    nutzen text NOT NULL CHECK (char_length(nutzen) BETWEEN 0 AND 2000),
    profiteure text NOT NULL CHECK (char_length(profiteure) BETWEEN 0 AND 2000),
    abbruchkriterien text NOT NULL CHECK (char_length(abbruchkriterien) BETWEEN 0 AND 2000),
    wunschtermin date NULL,
    aufwaende jsonb NOT NULL DEFAULT '[]' CHECK (CASE WHEN jsonb_typeof(aufwaende) = 'array' THEN jsonb_array_length(aufwaende) BETWEEN 0 AND 20 ELSE false END),
    folge_bei_verzug text NOT NULL DEFAULT '' CHECK (char_length(folge_bei_verzug) BETWEEN 0 AND 2000),
    risiken text NOT NULL DEFAULT '' CHECK (char_length(risiken) BETWEEN 0 AND 2000),
    ziel_id text NULL,
    bestaetigt boolean NOT NULL DEFAULT false,
    geaendert_am timestamptz NOT NULL,
    FOREIGN KEY (org, projekt_id) REFERENCES portfolio.projekt (org, id),
    FOREIGN KEY (org, ziel_id) REFERENCES portfolio.ziel (org, id)
);

-- Belege werden nie geloescht, nur zurueckgezogen; ihre Zahl ergibt das naechste Kurzzeichen.
CREATE TABLE portfolio.beleg (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    projekt_id text NOT NULL,
    kurz text NOT NULL CHECK (kurz ~ '^B[1-9][0-9]*$'),
    zu text NOT NULL CHECK (zu IN ('nutzen', 'dringlichkeit', 'machbarkeit', 'risiko', 'passung')),
    beschreibung text NOT NULL CHECK (char_length(beschreibung) BETWEEN 1 AND 300),
    verweis text NOT NULL CHECK (char_length(verweis) BETWEEN 1 AND 300),
    angelegt_am timestamptz NOT NULL,
    zurueckgezogen_am timestamptz NULL,
    gesehen_von_id text NULL,
    gesehen_am timestamptz NULL,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    CHECK ((gesehen_von_id IS NULL) = (gesehen_am IS NULL)),
    UNIQUE (projekt_id, kurz),
    FOREIGN KEY (org, projekt_id) REFERENCES portfolio.projekt (org, id),
    FOREIGN KEY (org, gesehen_von_id) REFERENCES portfolio.mitglied (org, id)
);

CREATE TABLE portfolio.pruefauftrag (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    projekt_id text NOT NULL,
    anlass text NOT NULL CHECK (anlass IN ('eingang', 'leitung')),
    verlangt_von_id text NULL,
    angaben_stand text NOT NULL CHECK (angaben_stand ~ '^[0-9a-f]{64}$'),
    angelegt_am timestamptz NOT NULL,
    stand text NOT NULL DEFAULT 'offen' CHECK (stand IN ('offen', 'fertig', 'gescheitert', 'veraltet')),
    grund text NOT NULL DEFAULT '' CHECK (char_length(grund) BETWEEN 0 AND 1000),
    beendet_am timestamptz NULL,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    CHECK ((beendet_am IS NULL) = (stand = 'offen')),
    FOREIGN KEY (org, projekt_id) REFERENCES portfolio.projekt (org, id),
    FOREIGN KEY (org, verlangt_von_id) REFERENCES portfolio.mitglied (org, id)
);

-- Prozent und Empfehlung rechnet der Kern aus den Punkten; hier stehen sie, wie er sie gerechnet hat.
CREATE TABLE portfolio.bewertung (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    projekt_id text NOT NULL,
    zeit timestamptz NOT NULL,
    angaben_stand text NOT NULL CHECK (angaben_stand ~ '^[0-9a-f]{64}$'),
    raster_version integer NOT NULL CHECK (raster_version >= 1),
    sichten jsonb NOT NULL CHECK (jsonb_typeof(sichten) = 'array'),
    prozent integer NOT NULL CHECK (prozent BETWEEN 0 AND 100),
    empfehlung text NOT NULL CHECK (empfehlung IN ('annehmen', 'nicht_annehmen')),
    anlass text NOT NULL CHECK (anlass IN ('eingang', 'leitung')),
    verlangt_von_id text NULL,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    FOREIGN KEY (org, projekt_id) REFERENCES portfolio.projekt (org, id),
    FOREIGN KEY (org, verlangt_von_id) REFERENCES portfolio.mitglied (org, id)
);

-- Eine Annahme ohne Ueberstimmen braucht keine Begruendung; leer ist sie nur dann.
CREATE TABLE portfolio.entscheidung (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    projekt_id text NOT NULL,
    zeit timestamptz NOT NULL,
    art text NOT NULL CHECK (art IN ('angenommen', 'abgelehnt', 'zurueckgestellt')),
    von_id text NOT NULL,
    begruendung text NOT NULL CHECK (char_length(begruendung) BETWEEN 0 AND 1000),
    ueberstimmt boolean NOT NULL,
    prozent integer NULL CHECK (prozent BETWEEN 0 AND 100),
    schwelle integer NOT NULL CHECK (schwelle BETWEEN 0 AND 100),
    folge bigint GENERATED ALWAYS AS IDENTITY,
    FOREIGN KEY (org, projekt_id) REFERENCES portfolio.projekt (org, id),
    FOREIGN KEY (org, von_id) REFERENCES portfolio.mitglied (org, id)
);

-- Ein Vorziehen bleibt stehen, wenn es entfernt wird: wer, wann und warum, alle drei oder keins.
CREATE TABLE portfolio.vorziehen (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    projekt_id text NOT NULL,
    gesetzt_von_id text NOT NULL,
    gesetzt_am timestamptz NOT NULL,
    grund text NOT NULL CHECK (char_length(grund) BETWEEN 1 AND 1000),
    entfernt_von_id text NULL,
    entfernt_am timestamptz NULL,
    entfernt_grund text NULL CHECK (char_length(entfernt_grund) BETWEEN 1 AND 1000),
    folge bigint GENERATED ALWAYS AS IDENTITY,
    CHECK (num_nulls(entfernt_von_id, entfernt_am, entfernt_grund) IN (0, 3)),
    FOREIGN KEY (org, projekt_id) REFERENCES portfolio.projekt (org, id),
    FOREIGN KEY (org, gesetzt_von_id) REFERENCES portfolio.mitglied (org, id),
    FOREIGN KEY (org, entfernt_von_id) REFERENCES portfolio.mitglied (org, id)
);

-- Je Abteilung und Monat ein Wert; ein neuer ersetzt den alten (der Kern haelt keinen Verlauf dazu).
CREATE TABLE portfolio.kapazitaet (
    org text NOT NULL,
    abteilung_id text NOT NULL,
    monat text NOT NULL CHECK (monat ~ '^20[0-9]{2}-(0[1-9]|1[0-2])$'),
    tage integer NOT NULL CHECK (tage BETWEEN 0 AND 2000),
    gesetzt_von_id text NOT NULL,
    gesetzt_am timestamptz NOT NULL,
    PRIMARY KEY (org, abteilung_id, monat),
    FOREIGN KEY (org, abteilung_id) REFERENCES portfolio.abteilung (org, id),
    FOREIGN KEY (org, gesetzt_von_id) REFERENCES portfolio.mitglied (org, id)
);

-- Ein Gespraech zum Einreichen. Seine Nachrichten stehen in `gespraech_nachricht`.
CREATE TABLE portfolio.gespraech (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    mitglied_id text NOT NULL,
    begonnen_am timestamptz NOT NULL,
    stand text NOT NULL CHECK (stand IN ('offen', 'wartet', 'uebernommen')),
    entwurf jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(entwurf) = 'object'),
    vorhaben_id text NULL,
    wartet_seit timestamptz NULL,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    CHECK ((wartet_seit IS NULL) = (stand <> 'wartet')),
    CHECK ((vorhaben_id IS NULL) = (stand <> 'uebernommen')),
    UNIQUE (org, id),
    FOREIGN KEY (org, mitglied_id) REFERENCES portfolio.mitglied (org, id),
    FOREIGN KEY (org, vorhaben_id) REFERENCES portfolio.projekt (org, id)
);

CREATE TABLE portfolio.gespraech_nachricht (
    gespraech_id text NOT NULL REFERENCES portfolio.gespraech (id),
    platz integer NOT NULL CHECK (platz >= 1),
    rolle text NOT NULL CHECK (rolle IN ('person', 'agent')),
    text text NOT NULL CHECK (char_length(text) BETWEEN 1 AND 2000),
    zeit timestamptz NOT NULL,
    PRIMARY KEY (gespraech_id, platz)
);

-- Ein Plan-Vorschlag des Agenten. Seine Anteile stehen in `plan_anteil`, je Anteil die Pakete als jsonb.
CREATE TABLE portfolio.plan (
    id text PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', '') CHECK (id ~ '^[0-9a-f]{32}$'),
    org text NOT NULL,
    projekt_id text NOT NULL,
    stand text NOT NULL CHECK (stand IN ('entsteht', 'offen', 'gilt', 'verworfen', 'gescheitert')),
    begruendung text NOT NULL DEFAULT '' CHECK (char_length(begruendung) BETWEEN 0 AND 600),
    ganz_bestaetigt_von_id text NULL,
    ganz_bestaetigt_am timestamptz NULL,
    verworfen_grund text NOT NULL DEFAULT '' CHECK (char_length(verworfen_grund) BETWEEN 0 AND 1000),
    angelegt_am timestamptz NOT NULL,
    folge bigint GENERATED ALWAYS AS IDENTITY,
    CHECK ((ganz_bestaetigt_von_id IS NULL) = (ganz_bestaetigt_am IS NULL)),
    UNIQUE (org, id),
    FOREIGN KEY (org, projekt_id) REFERENCES portfolio.projekt (org, id),
    FOREIGN KEY (org, ganz_bestaetigt_von_id) REFERENCES portfolio.mitglied (org, id)
);

-- Ein vorgeschlagener Anteil nennt eine Abteilung und spaeter, wer bestaetigt hat; damit beides nie in eine
-- andere Organisation zeigt, traegt er die Organisation seines Plans und verweist ueber (org, Kennung).
CREATE TABLE portfolio.plan_anteil (
    plan_id text NOT NULL,
    org text NOT NULL,
    platz integer NOT NULL CHECK (platz BETWEEN 1 AND 8),
    abteilung_id text NOT NULL,
    start_monat text NOT NULL CHECK (start_monat ~ '^20[0-9]{2}-(0[1-9]|1[0-2])$'),
    end_monat text NOT NULL CHECK (end_monat ~ '^20[0-9]{2}-(0[1-9]|1[0-2])$'),
    pakete jsonb NOT NULL CHECK (CASE WHEN jsonb_typeof(pakete) = 'array' THEN jsonb_array_length(pakete) BETWEEN 1 AND 20 ELSE false END),
    bestaetigt_von_id text NULL,
    bestaetigt_am timestamptz NULL,
    CHECK (end_monat COLLATE "C" >= start_monat COLLATE "C"),
    CHECK ((bestaetigt_von_id IS NULL) = (bestaetigt_am IS NULL)),
    PRIMARY KEY (plan_id, platz),
    UNIQUE (plan_id, abteilung_id),
    FOREIGN KEY (org, plan_id) REFERENCES portfolio.plan (org, id),
    FOREIGN KEY (org, abteilung_id) REFERENCES portfolio.abteilung (org, id),
    FOREIGN KEY (org, bestaetigt_von_id) REFERENCES portfolio.mitglied (org, id)
);

-- Gebuchte Laeufe je Organisation, Lauf und Tag (UTC); nur die Zahl, hoechstens die Grenze des Laufs.
CREATE TABLE portfolio.lauf (
    org text NOT NULL,
    lauf text NOT NULL CHECK (lauf IN ('pruefen', 'fuehren')),
    tag date NOT NULL,
    zahl integer NOT NULL,
    CHECK (zahl >= 1 AND zahl <= CASE lauf WHEN 'pruefen' THEN 30 WHEN 'fuehren' THEN 120 END),
    PRIMARY KEY (org, lauf, tag)
);

-- Was der Kern unter seinem Schloss einmal haelt, haelt die Datenbank zusaetzlich.
CREATE UNIQUE INDEX anwaerter_wartet_einmal ON portfolio.anwaerter (org, kennung) WHERE stand = 'wartet';
CREATE UNIQUE INDEX pruefauftrag_offen_einmal ON portfolio.pruefauftrag (org, projekt_id) WHERE stand = 'offen';
CREATE UNIQUE INDEX vorziehen_aktiv_einmal ON portfolio.vorziehen (org, projekt_id) WHERE entfernt_am IS NULL;
CREATE UNIQUE INDEX plan_offen_einmal ON portfolio.plan (org, projekt_id) WHERE stand IN ('entsteht', 'offen');

CREATE INDEX anwaerter_org_kennung ON portfolio.anwaerter (org, kennung, entschieden_am);
CREATE INDEX verlauf_org_projekt ON portfolio.verlauf (org, projekt_id, folge);
CREATE INDEX org_verlauf_org_folge ON portfolio.org_verlauf (org, folge);
CREATE INDEX zugriff_org_folge ON portfolio.zugriff (org, folge);
CREATE INDEX bewertung_org_projekt ON portfolio.bewertung (org, projekt_id, folge);
CREATE INDEX entscheidung_org_projekt ON portfolio.entscheidung (org, projekt_id, folge);
CREATE INDEX pruefauftrag_org_projekt ON portfolio.pruefauftrag (org, projekt_id, folge);
CREATE INDEX beleg_org_projekt ON portfolio.beleg (org, projekt_id);
CREATE INDEX anteil_org_projekt ON portfolio.anteil (org, projekt_id);
CREATE INDEX arbeitspaket_org_anteil ON portfolio.arbeitspaket (org, anteil_id);
CREATE INDEX plan_org_projekt ON portfolio.plan (org, projekt_id);
CREATE INDEX gespraech_org_mitglied ON portfolio.gespraech (org, mitglied_id);

-- ----------------------------------------------------------------------------
-- Sperren. Trigger gelten fuer jede Rolle, auch fuer den Verwalter.
-- ----------------------------------------------------------------------------

-- Nur anhaengen: nie aendern, loeschen oder leeren.
CREATE FUNCTION portfolio.unveraenderlich() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    RAISE EXCEPTION 'portfolio.%: % ist gesperrt, hier wird nur angehaengt.', TG_TABLE_NAME, TG_OP;
END
$$;

-- Nie loeschen und nie leeren: Was einmal da ist, bleibt; es aendert sich hoechstens auf den Wegen des Kerns.
CREATE FUNCTION portfolio.unloeschbar() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    RAISE EXCEPTION 'portfolio.%: % ist gesperrt, hier wird nichts geloescht.', TG_TABLE_NAME, TG_OP;
END
$$;

CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON portfolio.verlauf
    FOR EACH ROW EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.verlauf
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON portfolio.org_verlauf
    FOR EACH ROW EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.org_verlauf
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON portfolio.zugriff
    FOR EACH ROW EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.zugriff
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON portfolio.entscheidung
    FOR EACH ROW EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.entscheidung
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON portfolio.bewertung
    FOR EACH ROW EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.bewertung
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON portfolio.gespraech_nachricht
    FOR EACH ROW EXECUTE FUNCTION portfolio.unveraenderlich();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.gespraech_nachricht
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unveraenderlich();

CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.organisation
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.organisation
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.abteilung
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.abteilung
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.mitglied
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.mitglied
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.anwaerter
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.anwaerter
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.ziel
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.ziel
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.projekt
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.projekt
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.anteil
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.anteil
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.arbeitspaket
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.arbeitspaket
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.einreichung
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.einreichung
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.beleg
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.beleg
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.pruefauftrag
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.pruefauftrag
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.vorziehen
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.vorziehen
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.kapazitaet
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.kapazitaet
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.gespraech
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.gespraech
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.plan
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.plan
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.plan_anteil
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.plan_anteil
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.lauf
    FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();
CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.lauf
    FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();

-- Ein Anwaerter entsteht nur wartend. Wartend aendert er sich nur einmal: eingeordnet oder abgelehnt, mit
-- dem Zeitpunkt (der CHECK der Tabelle haelt Stand und Zeitpunkt zusammen); danach nie mehr.
CREATE FUNCTION portfolio.anwaerter_sperre() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.stand IS DISTINCT FROM 'wartet' THEN
            RAISE EXCEPTION 'portfolio.anwaerter: ein Anwaerter entsteht nur wartend.';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.stand <> 'wartet' OR NEW.stand NOT IN ('wartet', 'eingeordnet', 'abgelehnt')
        OR (to_jsonb(NEW) - ARRAY['stand', 'entschieden_am']) IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['stand', 'entschieden_am']) THEN
        RAISE EXCEPTION 'portfolio.anwaerter: im Stand % gesperrt, nur Einordnen oder Ablehnen.', OLD.stand;
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER nur_wartend_aendern BEFORE INSERT OR UPDATE ON portfolio.anwaerter
    FOR EACH ROW EXECUTE FUNCTION portfolio.anwaerter_sperre();

-- ----------------------------------------------------------------------------
-- Rechte: nur die Rolle des Dienstes. Alles andere wird ausdruecklich entzogen,
-- damit Vorgaben der Datenbank (ALTER DEFAULT PRIVILEGES) hier nichts oeffnen.
-- ----------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'portfolio_dienst') THEN
        CREATE ROLE portfolio_dienst NOLOGIN;
    END IF;
END
$$;

REVOKE ALL ON SCHEMA portfolio FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA portfolio FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA portfolio FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA portfolio FROM PUBLIC;

-- Die Supabase-Rollen gibt es auf einem reinen Postgres nicht; genannt werden sie nur, wo es sie gibt.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON SCHEMA portfolio FROM anon;
        REVOKE ALL ON ALL TABLES IN SCHEMA portfolio FROM anon;
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA portfolio FROM anon;
        REVOKE ALL ON ALL FUNCTIONS IN SCHEMA portfolio FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON SCHEMA portfolio FROM authenticated;
        REVOKE ALL ON ALL TABLES IN SCHEMA portfolio FROM authenticated;
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA portfolio FROM authenticated;
        REVOKE ALL ON ALL FUNCTIONS IN SCHEMA portfolio FROM authenticated;
    END IF;
END
$$;

-- Lesen und Anhaengen ueberall. Aendern nur, wo der Kern aendert (nicht: Anteile und alles, woran nur
-- angehaengt wird). Loeschen und Leeren nirgends.
GRANT USAGE ON SCHEMA portfolio TO portfolio_dienst;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA portfolio TO portfolio_dienst;
GRANT UPDATE ON portfolio.organisation TO portfolio_dienst;
GRANT UPDATE ON portfolio.abteilung TO portfolio_dienst;
GRANT UPDATE ON portfolio.mitglied TO portfolio_dienst;
GRANT UPDATE ON portfolio.anwaerter TO portfolio_dienst;
GRANT UPDATE ON portfolio.ziel TO portfolio_dienst;
GRANT UPDATE ON portfolio.projekt TO portfolio_dienst;
GRANT UPDATE ON portfolio.arbeitspaket TO portfolio_dienst;
GRANT UPDATE ON portfolio.einreichung TO portfolio_dienst;
GRANT UPDATE ON portfolio.beleg TO portfolio_dienst;
GRANT UPDATE ON portfolio.pruefauftrag TO portfolio_dienst;
GRANT UPDATE ON portfolio.vorziehen TO portfolio_dienst;
GRANT UPDATE ON portfolio.kapazitaet TO portfolio_dienst;
GRANT UPDATE ON portfolio.gespraech TO portfolio_dienst;
GRANT UPDATE ON portfolio.plan TO portfolio_dienst;
GRANT UPDATE ON portfolio.plan_anteil TO portfolio_dienst;
GRANT UPDATE ON portfolio.lauf TO portfolio_dienst;

COMMIT;
