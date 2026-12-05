-- Rueckweg zu 001_abrechnung.sql: entfernt das Schema `abrechnung` samt aller Daten darin und die
-- Rolle des Dienstes. Fasst nichts ausserhalb davon an. Vorher den Dienst stoppen.
-- Die Rolle gilt fuer den ganzen Server: DROP ROLE gelingt nur, wenn keine andere Datenbank des
-- Servers noch Rechte fuer sie haelt.

BEGIN;

DROP SCHEMA abrechnung CASCADE;
DROP ROLE IF EXISTS abrechnung_dienst;

COMMIT;
