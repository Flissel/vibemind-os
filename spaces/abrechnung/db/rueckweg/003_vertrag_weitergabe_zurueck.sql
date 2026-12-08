-- Rueckweg zu 003_vertrag_weitergabe.sql: entfernt die Weitergabe am Vertrag (Spalten, Pruefungen, das
-- Recht des Dienstes darauf) und stellt die Sperre des Vertrags wieder her, wie 002 sie anlegt. Danach
-- steht das Schema wieder auf 002; die Vertraege bleiben. Vorher den Dienst stoppen.
--
-- Anders als der Rueckweg von 002 weigert er sich nicht, wenn es schon Weitergaben gibt: Die Marken
-- gehen verloren, und eine Meldung nennt ihre Zahl. Sie lassen sich wiederherstellen: Nach erneutem
-- Einspielen von 003 meldet der Dienst alle Projekt-Vertraege noch einmal, und Auftraege antwortet bei
-- gleicher Nummer, ohne etwas neu anzulegen. Eine abgelehnte Weitergabe lehnt Auftraege erneut ab.
-- Fasst nichts ausserhalb des Schemas `abrechnung` an; die Rolle des Dienstes bleibt.

BEGIN;

-- Die Sperre haelt die Vertraege fest, bis die Transaktion endet.
DO $$
DECLARE
    weitergegeben bigint;
    abgelehnt bigint;
BEGIN
    LOCK TABLE abrechnung.vertrag IN ACCESS EXCLUSIVE MODE;
    SELECT count(*) FILTER (WHERE weitergegeben_am IS NOT NULL),
           count(*) FILTER (WHERE weitergabe_abgelehnt_am IS NOT NULL)
        INTO weitergegeben, abgelehnt FROM abrechnung.vertrag;
    RAISE NOTICE 'abrechnung 003 zurueck: Vertraege mit Weitergabe: %, mit abgelehnter Weitergabe: %. Beide Marken gehen verloren.',
        weitergegeben, abgelehnt;
END
$$;

DROP TRIGGER nur_weitergabe ON abrechnung.vertrag;
DROP TRIGGER nie_loeschen ON abrechnung.vertrag;
DROP FUNCTION abrechnung.vertrag_weitergabe_sperre();

-- Wortgleich wie in 002_projekt_und_vertrag.sql; `nie_leeren` ist geblieben.
CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.vertrag
    FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();

REVOKE UPDATE (weitergegeben_am, weitergabe_abgelehnt_am, weitergabe_abgelehnt_grund) ON abrechnung.vertrag
    FROM abrechnung_dienst;

ALTER TABLE abrechnung.vertrag
    DROP CONSTRAINT vertrag_ein_ausgang,
    DROP CONSTRAINT vertrag_abgelehnt_grund_laenge,
    DROP CONSTRAINT vertrag_abgelehnt_mit_grund,
    DROP CONSTRAINT vertrag_abgelehnt_nach_unterschrift,
    DROP CONSTRAINT vertrag_weitergabe_nach_unterschrift,
    DROP COLUMN weitergabe_abgelehnt_grund,
    DROP COLUMN weitergabe_abgelehnt_am,
    DROP COLUMN weitergegeben_am;

COMMIT;
