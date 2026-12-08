-- Rueckweg zu 001_portfolio.sql: entfernt das Schema `portfolio` samt aller Daten darin und die
-- Rolle des Dienstes. Fasst nichts ausserhalb davon an. Vorher den Dienst stoppen.
-- Die Rolle gilt fuer den ganzen Server: DROP ROLE gelingt nur, wenn keine andere Datenbank des
-- Servers noch Rechte fuer sie haelt.

BEGIN;

DROP SCHEMA portfolio CASCADE;
DROP ROLE IF EXISTS portfolio_dienst;

COMMIT;
