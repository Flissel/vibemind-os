-- verify_004.sql: Nachweise fuer 004_firmendaten.sql. Laeuft in einer Transaktion und nimmt am Ende alles
-- zurueck; aendert nichts. Bricht bei der ersten Abweichung mit einer Meldung ab, die mit 'PROBE: ' beginnt.
-- Letzte Ausgabe, nur wenn jede Probe bestanden ist: verify_004 ok
BEGIN;

-- 0) Die Spalten: Name, Typ, Pflicht, in dieser Reihenfolge
DO $$
DECLARE
    ist text;
BEGIN
    SELECT string_agg(attname || ' ' || format_type(atttypid, atttypmod) || CASE WHEN attnotnull THEN ' pflicht' ELSE '' END,
                      ', ' ORDER BY attnum)
        INTO ist FROM pg_attribute
        WHERE attrelid = to_regclass('zugang.firmendaten') AND attnum > 0 AND NOT attisdropped;
    IF ist IS DISTINCT FROM 'org_id uuid pflicht, firma text pflicht, anschrift text pflicht, mail text pflicht, '
            'hinweis text pflicht, steuernummer text pflicht, geaendert_am timestamp with time zone pflicht, '
            'geaendert_von uuid pflicht' THEN
        RAISE EXCEPTION 'PROBE: Spalten von zugang.firmendaten weichen ab: %', coalesce(ist, 'Tabelle fehlt');
    END IF;
END
$$;

-- 1) Die Rechte: der Dienst liest, legt an und aendert; anon und authenticated duerfen nichts, auch nicht
--    ueber PUBLIC oder an einer einzelnen Spalte
DO $$
DECLARE
    rolle text;
    recht text;
BEGIN
    FOREACH recht IN ARRAY ARRAY['SELECT', 'INSERT', 'UPDATE'] LOOP
        IF NOT has_table_privilege('zugang_dienst', 'zugang.firmendaten', recht) THEN
            RAISE EXCEPTION 'PROBE: zugang_dienst fehlt %', recht;
        END IF;
    END LOOP;
    FOREACH recht IN ARRAY ARRAY['DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'] LOOP
        IF has_table_privilege('zugang_dienst', 'zugang.firmendaten', recht) THEN
            RAISE EXCEPTION 'PROBE: zugang_dienst hat % zu viel', recht;
        END IF;
    END LOOP;
    FOREACH rolle IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF has_table_privilege(rolle, 'zugang.firmendaten', 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
           OR has_any_column_privilege(rolle, 'zugang.firmendaten', 'SELECT, INSERT, UPDATE, REFERENCES') THEN
            RAISE EXCEPTION 'PROBE: % hat Rechte an zugang.firmendaten', rolle;
        END IF;
    END LOOP;
END
$$;

-- 2) Als Dienst: anlegen, ersetzen, Grenzen, und die Zeile faellt mit ihrer Organisation
SAVEPOINT probe;
SET ROLE zugang_dienst;

DO $$
DECLARE
    org uuid;
    zeile zugang.firmendaten;
    fall record;
BEGIN
    INSERT INTO zugang.organisation (kurzname, name) VALUES ('probe004', 'Probe') RETURNING id INTO org;
    INSERT INTO zugang.firmendaten (org_id, firma, anschrift, geaendert_am, geaendert_von)
        VALUES (org, 'Probe', E'Zeile 1\nZeile 2', now(), org);
    SELECT * INTO zeile FROM zugang.firmendaten WHERE org_id = org;
    IF (zeile.mail, zeile.hinweis, zeile.steuernummer) IS DISTINCT FROM (''::text, ''::text, ''::text) THEN
        RAISE EXCEPTION 'PROBE: mail, hinweis und steuernummer sind ohne Angabe nicht leer';
    END IF;

    -- Eine Zeile je Organisation, und jede Grenze genau: der laengste erlaubte Wert geht, einer mehr nicht.
    BEGIN
        INSERT INTO zugang.firmendaten (org_id, firma, anschrift, geaendert_am, geaendert_von)
            VALUES (org, 'Probe', 'Probe', now(), org);
        RAISE EXCEPTION 'PROBE: zweite Zeile fuer dieselbe Organisation angelegt';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    FOR fall IN SELECT * FROM (VALUES ('firma', 200), ('anschrift', 500), ('mail', 200), ('hinweis', 1000),
                                      ('steuernummer', 50)) AS f (spalte, grenze) LOOP
        EXECUTE format('UPDATE zugang.firmendaten SET %I = repeat(''x'', %s) WHERE org_id = $1', fall.spalte, fall.grenze)
            USING org;
        BEGIN
            EXECUTE format('UPDATE zugang.firmendaten SET %I = repeat(''x'', %s) WHERE org_id = $1',
                           fall.spalte, fall.grenze + 1) USING org;
            RAISE EXCEPTION 'PROBE: % nimmt mehr als % Zeichen', fall.spalte, fall.grenze;
        EXCEPTION WHEN check_violation THEN NULL;
        END;
    END LOOP;
    FOR fall IN SELECT * FROM (VALUES ('firma', ''), ('firma', ' Probe'), ('firma', 'Probe '), ('anschrift', ''))
                AS f (spalte, wert) LOOP
        BEGIN
            EXECUTE format('UPDATE zugang.firmendaten SET %I = %L WHERE org_id = $1', fall.spalte, fall.wert) USING org;
            RAISE EXCEPTION 'PROBE: % nimmt den Wert "%"', fall.spalte, fall.wert;
        EXCEPTION WHEN check_violation THEN NULL;
        END;
    END LOOP;

    DELETE FROM zugang.organisation WHERE id = org;
    IF EXISTS (SELECT 1 FROM zugang.firmendaten WHERE org_id = org) THEN
        RAISE EXCEPTION 'PROBE: die Zeile bleibt ohne ihre Organisation stehen';
    END IF;
END
$$;

-- Das ok kommt vor dem Zuruecknehmen: Ist eine Probe gescheitert, lehnt die Transaktion es ab. Nach dem Sicherungspunkt
-- ginge sie weiter.
SELECT 'verify_004 ok';

ROLLBACK TO SAVEPOINT probe;
RESET ROLE;
ROLLBACK;
