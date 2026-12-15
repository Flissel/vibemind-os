-- pruefen_marken_abgleich: Marken in Marketing (marketing.mandanten) gegen die Organisationen im Zugangsdienst
-- (zugang.organisation). Keine Migration. Nur lesend: eine Transaktion READ ONLY, am Ende ROLLBACK. Laeuft als
-- Schritt 3 der Ausroll-Liste von Welle 1b (docs/operations/2026-12-15-orga-marken-welle-1b-ausrollen.md), ueber
-- stdin an psql. Beide Schemas muessen in derselben Datenbank liegen.
-- Ab Welle 1b gilt in der App: Die Marke im Marketing ist die aktive Organisation, ihr Kurzname ist die Kennung der
-- Zeile in marketing.mandanten. Eine Zeile je Abweichung, sortiert nach Befund und Kennung:
--   kennung_ungueltig  Kennung passt nicht auf ^[a-z][a-z0-9]{1,30}$ (etwa mit _): Sie kann nie eine Organisation
--                      werden. In der App ist diese Marke nach Welle 1b nicht erreichbar.
--   ohne_organisation  gueltige Kennung, aber keine Organisation der Art marke mit diesem Kurznamen (auch, wenn nur
--                      die uebergeordnete Organisation so heisst). In der App erst erreichbar, wenn die Marke als
--                      Organisation angelegt ist (Welle 0, Schritt 5).
--   ohne_marketing     Organisation der Art marke ohne Zeile hier. Keine Stoerung: Marketing fuehrt diese Marke in
--                      der App beim ersten Aufruf in die Einrichtung, mit ihrem Kurznamen als Kennung.
-- Keine Zeile heisst: keine Abweichung. Die Spalten aktiv und einrichtung kommen aus marketing.mandanten (bei
-- ohne_marketing leer).
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';

SELECT befund, kennung, name, aktiv, einrichtung
  FROM (
    SELECT 'kennung_ungueltig' AS befund, m.id AS kennung, m.name, m.aktiv, m.einrichtung
      FROM marketing.mandanten m
     WHERE m.id !~ '^[a-z][a-z0-9]{1,30}$'
    UNION ALL
    SELECT 'ohne_organisation', m.id, m.name, m.aktiv, m.einrichtung
      FROM marketing.mandanten m
     WHERE m.id ~ '^[a-z][a-z0-9]{1,30}$'
       AND NOT EXISTS (SELECT 1 FROM zugang.organisation o WHERE o.kurzname = m.id AND o.art = 'marke')
    UNION ALL
    SELECT 'ohne_marketing', o.kurzname, o.name, NULL, NULL
      FROM zugang.organisation o
     WHERE o.art = 'marke'
       AND NOT EXISTS (SELECT 1 FROM marketing.mandanten m WHERE m.id = o.kurzname)
  ) befunde
 ORDER BY befund, kennung;

ROLLBACK;
