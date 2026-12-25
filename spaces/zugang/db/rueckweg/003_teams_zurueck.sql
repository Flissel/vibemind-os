-- Rueckweg zu 003_teams.sql: loescht alle Teams, Team-Zuordnungen, Kanaele und Verknuepfungs-Codes
-- und die Spalte `schluessel.team_auskunft` samt ihrem Fremdschluessel.
-- Vorher werden die Team-Schluessel widerrufen: Ohne die Spalte lebten sie sonst als gewoehnliche
-- Schluessel der Organisation weiter.
-- Vorher den Dienst auf einen Stand vor 003 zuruecksetzen: Der neue Stand liest die Spalte und die Tabellen.

BEGIN;

UPDATE zugang.schluessel SET widerrufen_am = now() WHERE team_auskunft IS NOT NULL AND widerrufen_am IS NULL;
ALTER TABLE zugang.schluessel DROP COLUMN team_auskunft;
DROP TABLE zugang.kanal_code;
DROP TABLE zugang.mitglied_kanal;
DROP TABLE zugang.team_mitglied;
DROP TABLE zugang.team;

COMMIT;
