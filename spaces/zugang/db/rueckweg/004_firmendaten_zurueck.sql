-- Rueckweg zu 004_firmendaten.sql: entfernt die Tabelle `zugang.firmendaten`.
-- Verweigert, solange Firmendaten hinterlegt sind: Sie stehen nirgends sonst. Wer sie wirklich aufgeben
-- will, sichert und entfernt die Zeilen vorher von Hand.
-- Das DROP sperrt kurz auch `zugang.organisation`; kommt eine Sperre nicht binnen fuenf Sekunden, bricht die
-- Datei ohne Wirkung ab.
-- Vorher den Dienst auf einen Stand vor 004 zuruecksetzen: Der neue Stand liest die Tabelle.

BEGIN;
SET LOCAL lock_timeout = '5s';

-- Die Sperre haelt die Tabelle fest, bis die Transaktion endet: Nach der Pruefung kommt keine Zeile mehr dazu.
DO $$
BEGIN
    LOCK TABLE zugang.firmendaten IN ACCESS EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM zugang.firmendaten) THEN
        RAISE EXCEPTION 'zugang 004 zurueck: verweigert, es gibt Firmendaten.';
    END IF;
END
$$;

DROP TABLE zugang.firmendaten;

COMMIT;
