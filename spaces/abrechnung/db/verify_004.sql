-- verify_004.sql: Nachweise fuer 004_aussteller_abbild.sql. Laeuft in einer Transaktion und nimmt am Ende alles
-- zurueck; aendert nichts. Bricht bei der ersten Abweichung mit einer Meldung ab, die mit 'PROBE: ' beginnt.
-- Vorhandene Angebote liest und aendert die Pruefung nicht. Eine Angebotsnummer verbraucht sie nicht; nur die
-- innere Reihenfolge (`folge`) von Kunde und Angebot ueberspringt ein paar Zahlen.
-- Letzte Ausgabe, nur wenn jede Probe bestanden ist: verify_004 ok
BEGIN;

-- 0) Die Spalten: Name, Typ, ohne Pflicht und ohne Vorgabe, in dieser Reihenfolge
DO $$
DECLARE
    ist text;
BEGIN
    SELECT string_agg(attname || ' ' || format_type(atttypid, atttypmod) || CASE WHEN attnotnull THEN ' pflicht' ELSE '' END
                      || CASE WHEN atthasdef THEN ' vorgabe' ELSE '' END, ', ' ORDER BY attnum)
        INTO ist FROM pg_attribute
        WHERE attrelid = to_regclass('abrechnung.angebot') AND attname LIKE 'aussteller%' AND NOT attisdropped;
    IF ist IS DISTINCT FROM 'aussteller_name text, aussteller_anschrift text, aussteller_mail text, '
            'aussteller_hinweis text' THEN
        RAISE EXCEPTION 'PROBE: Spalten des Ausstellers an abrechnung.angebot weichen ab: %', coalesce(ist, 'keine da');
    END IF;
END
$$;

-- 1) Die Rechte an den vier Spalten: der Dienst liest, legt an und aendert; PUBLIC und, wo es sie gibt, anon und
--    authenticated duerfen nichts
DO $$
DECLARE
    spalte text;
    recht text;
    rolle text;
BEGIN
    FOREACH spalte IN ARRAY ARRAY['aussteller_name', 'aussteller_anschrift', 'aussteller_mail', 'aussteller_hinweis'] LOOP
        FOREACH recht IN ARRAY ARRAY['SELECT', 'INSERT', 'UPDATE'] LOOP
            IF NOT has_column_privilege('abrechnung_dienst', 'abrechnung.angebot', spalte, recht) THEN
                RAISE EXCEPTION 'PROBE: abrechnung_dienst fehlt % an %', recht, spalte;
            END IF;
        END LOOP;
        FOR rolle IN SELECT 'public' UNION ALL SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated') LOOP
            IF has_column_privilege(rolle, 'abrechnung.angebot', spalte, 'SELECT, INSERT, UPDATE, REFERENCES') THEN
                RAISE EXCEPTION 'PROBE: % hat Rechte an %', rolle, spalte;
            END IF;
        END LOOP;
    END LOOP;
END
$$;

-- 2) Als Dienst: zwei Entwuerfe, einer wird mit Abbild gesendet, einer ohne. Jeder Schritt der Liste muss genau so
--    ausgehen, wie es dort steht: 'geht', 'sperre' (ein Trigger lehnt ab) oder der Name der verletzten Pruefung.
SAVEPOINT probe;
SET ROLE abrechnung_dienst;

DO $$
DECLARE
    spalten CONSTANT text[] := ARRAY['aussteller_name', 'aussteller_anschrift', 'aussteller_mail', 'aussteller_hinweis'];
    grenzen CONSTANT integer[] := ARRAY[300, 1000, 300, 2000];
    -- $1 ist das Angebot mit Abbild, $2 das ohne, $3 der Kunde.
    aendern CONSTANT text := 'UPDATE abrechnung.angebot SET ';
    senden CONSTANT text := 'UPDATE abrechnung.angebot SET stand = ''gesendet'', nummer = ''PROBE'', jahr = 2026,'
        ' gesendet_am = now(), gueltig_bis = current_date, empfaenger_name = ''Probe''';
    annehmen CONSTANT text := 'stand = ''angenommen'', entschieden_am = now()';
    ablehnen CONSTANT text := 'stand = ''abgelehnt'', entschieden_am = now(), absage_grund = ''Probe''';
    zurueckziehen CONSTANT text := 'stand = ''zurueckgezogen'', zurueckgezogen_am = now(), rueckzug_grund = ''Probe''';
    umkehren CONSTANT text := 'stand = ''abgelehnt'', absage_grund = ''Probe'', berichtigung_grund = ''Probe''';
    aufheben CONSTANT text := 'stand = ''gesendet'', entschieden_am = NULL, berichtigung_grund = ''Probe''';
    neuer_kunde uuid;
    mit uuid;
    ohne uuid;
    schritt record;
    ergebnis text;
    zustand text;
    meldung text;
    pruefung text;
    anzahl bigint;
    zeile abrechnung.angebot;
BEGIN
    INSERT INTO abrechnung.kunde (org, rechnungsname, anschrift, mail, kontakt_ref)
        VALUES ('probe004', 'Probe', '', '', '') RETURNING id INTO neuer_kunde;
    INSERT INTO abrechnung.angebot (org, kunde_id, stand, gueltig_tage, angelegt_am, angelegt_von_name, angelegt_von_art)
        VALUES ('probe004', neuer_kunde, 'entwurf', 30, now(), 'Probe', 'agent') RETURNING id INTO mit;
    INSERT INTO abrechnung.angebot (org, kunde_id, stand, gueltig_tage, angelegt_am, angelegt_von_name, angelegt_von_art)
        VALUES ('probe004', neuer_kunde, 'entwurf', 30, now(), 'Probe', 'agent') RETURNING id INTO ohne;

    FOR schritt IN
        WITH je_spalte AS (
            SELECT s.name, s.platz, grenzen[s.platz] AS grenze FROM unnest(spalten) WITH ORDINALITY AS s (name, platz)
        ), wert AS (
            -- Was sich ab dem Senden nicht mehr setzen laesst: je Spalte ein anderer Wert, leer (NULL), und alle vier.
            SELECT format('%I = ''anders''', name) AS setzen, 'Aussteller ' || name AS was, true AS auch_ohne FROM je_spalte
            UNION ALL SELECT format('%I = NULL', name), name || ' geleert', false FROM je_spalte
            UNION ALL SELECT string_agg(format('%I = ''anders''', name), ', '), 'Aussteller ganz', true FROM je_spalte
            UNION ALL SELECT string_agg(format('%I = NULL', name), ', '), 'Aussteller ganz geleert', false FROM je_spalte
        ), angebot AS (
            SELECT '$1' AS id, true AS hat_abbild UNION ALL SELECT '$2', false
        ), weg (nr, was, setzen) AS (VALUES
            (90, 'gesendet', ''), (90, 'beim Annehmen', annehmen || ', '), (90, 'beim Ablehnen', ablehnen || ', '),
            (90, 'beim Zurueckziehen', zurueckziehen || ', '),
            (110, 'angenommen', ''), (110, 'beim Umkehren', umkehren || ', '), (110, 'beim Aufheben', aufheben || ', '),
            (130, 'wieder gesendet', ''), (150, 'zurueckgezogen', '')
        )
        SELECT * FROM (
            -- Vor dem Senden: weder beim Einfuegen noch am Entwurf noch beim Verwerfen
            SELECT 10 AS nr, 'Einfuegen mit ' || name AS was,
                   format('INSERT INTO abrechnung.angebot (org, kunde_id, stand, gueltig_tage, angelegt_am,'
                          ' angelegt_von_name, angelegt_von_art, %I)'
                          ' VALUES (''probe004'', $3, ''entwurf'', 30, now(), ''Probe'', ''agent'', ''x'')', name) AS satz,
                   'sperre' AS erwartet FROM je_spalte
            UNION ALL SELECT 20, 'Entwurf mit ' || name, aendern || format('%I = ''x'' WHERE id = $1', name), 'sperre'
                FROM je_spalte
            UNION ALL SELECT 30, 'Verwerfen mit ' || name,
                   aendern || format('stand = ''verworfen'', %I = ''x'' WHERE id = $1', name), 'sperre' FROM je_spalte
            -- Beim Senden: nie drei von vier, nie ein leerer Name, nie ueber die Grenze
            UNION ALL SELECT 40, 'Senden ohne ' || f.name,
                   senden || ', laufend = 1, ' || string_agg(format('%I = ''x''', a.name), ', ') || ' WHERE id = $1',
                   'angebot_aussteller' FROM je_spalte f JOIN je_spalte a ON a.name <> f.name GROUP BY f.name
            UNION ALL SELECT 50, 'Senden mit leerem Namen',
                   senden || ', laufend = 1, ' || string_agg(format('%I = ''''', name), ', ') || ' WHERE id = $1',
                   'angebot_aussteller' FROM je_spalte
            UNION ALL SELECT 60, 'Senden ueber der Grenze von ' || f.name,
                   senden || ', laufend = 1, '
                   || string_agg(format('%I = repeat(''x'', %s)', a.name, a.grenze + CASE WHEN a.name = f.name THEN 1 ELSE 0 END), ', ')
                   || ' WHERE id = $1',
                   'angebot_' || f.name || '_check' FROM je_spalte f CROSS JOIN je_spalte a GROUP BY f.name
            UNION ALL SELECT 70, 'Senden mit Abbild an der Grenze',
                   senden || ', laufend = 1, ' || string_agg(format('%I = repeat(''x'', %s)', name, grenze), ', ')
                   || ' WHERE id = $1', 'geht' FROM je_spalte
            UNION ALL SELECT 80, 'Senden ohne Abbild', senden || ', laufend = 2 WHERE id = $2', 'geht'
            -- Danach: auf keinem Weg eine der vier Spalten; die Wege selbst gehen weiter
            UNION ALL SELECT w.nr, v.was || ', ' || w.was || CASE WHEN a.hat_abbild THEN '' ELSE ' ohne Abbild' END,
                   aendern || w.setzen || v.setzen || ' WHERE id = ' || a.id, 'sperre'
                FROM weg w CROSS JOIN wert v JOIN angebot a ON a.hat_abbild OR v.auch_ohne
            UNION ALL SELECT 100, 'Annehmen', aendern || annehmen || ' WHERE id = ' || id, 'geht' FROM angebot
            UNION ALL SELECT 120, 'Aufheben', aendern || aufheben || ' WHERE id = ' || id, 'geht' FROM angebot
            UNION ALL SELECT 140, 'Zurueckziehen', aendern || zurueckziehen || ' WHERE id = ' || id, 'geht' FROM angebot
        ) AS alle ORDER BY nr, was
    LOOP
        BEGIN
            EXECUTE schritt.satz USING mit, ohne, neuer_kunde;
            GET DIAGNOSTICS anzahl = ROW_COUNT;
            ergebnis := CASE WHEN anzahl = 1 THEN 'geht' ELSE 'trifft ' || anzahl || ' Zeilen' END;
        EXCEPTION WHEN raise_exception OR check_violation THEN
            GET STACKED DIAGNOSTICS zustand = RETURNED_SQLSTATE, meldung = MESSAGE_TEXT, pruefung = CONSTRAINT_NAME;
            ergebnis := CASE WHEN zustand = '23514' THEN pruefung
                             WHEN meldung LIKE 'abrechnung.angebot: %' THEN 'sperre'
                             ELSE meldung END;
        END;
        IF ergebnis IS DISTINCT FROM schritt.erwartet THEN
            RAISE EXCEPTION 'PROBE: %: erwartet "%", kam "%"', schritt.was, schritt.erwartet, ergebnis;
        END IF;
    END LOOP;

    SELECT * INTO zeile FROM abrechnung.angebot WHERE id = mit;
    IF (zeile.stand, zeile.aussteller_name, zeile.aussteller_anschrift, zeile.aussteller_mail, zeile.aussteller_hinweis)
        IS DISTINCT FROM ('zurueckgezogen'::text, repeat('x', 300), repeat('x', 1000), repeat('x', 300), repeat('x', 2000)) THEN
        RAISE EXCEPTION 'PROBE: das Abbild ist nach Senden, Annehmen, Aufheben und Zurueckziehen nicht mehr dasselbe';
    END IF;
    SELECT * INTO zeile FROM abrechnung.angebot WHERE id = ohne;
    IF zeile.stand <> 'zurueckgezogen' OR num_nonnulls(zeile.aussteller_name, zeile.aussteller_anschrift, zeile.aussteller_mail,
                                                 zeile.aussteller_hinweis) <> 0 THEN
        RAISE EXCEPTION 'PROBE: ein ohne Abbild gesendetes Angebot hat eines bekommen';
    END IF;
END
$$;

-- Das ok kommt vor dem Zuruecknehmen: Ist eine Probe gescheitert, lehnt die Transaktion es ab. Nach dem Sicherungspunkt
-- ginge sie weiter.
SELECT 'verify_004 ok';

ROLLBACK TO SAVEPOINT probe;
RESET ROLE;
ROLLBACK;
