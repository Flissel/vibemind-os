-- Ersatz des Sales-Schemas fuer die Tests der Abrechnung (tests/test_sales_leser.py).
--
-- Kein echtes Sales: Die Tests spielen diese Datei nur in die Kopie der Vorlage ein (Fixture
-- `datenbank_mit_sales` in tests/pg.py), nie in die Vorlage selbst, und raeumen die Kopie danach ab.
--
-- Die beiden Funktionen tragen genau die Signaturen aus sales-claw db/abrechnung-bruecke.sql
-- (Vertrag mit der Abrechnung, nur gemeinsam aendern):
--
--   lead_fuer_abrechnung(p_lead_id uuid)
--     RETURNS TABLE(name text, firma text, mail text, bereiche text[], stufe text)
--   mails_fuer_abrechnung(p_lead_id uuid, p_tage integer)
--     RETURNS TABLE(betreff text, datum timestamp with time zone, anfang text)
--
-- Sie lesen aus zwei kleinen Ersatztabellen und pruefen keine Sichtregeln; die prueft sales-claw.
-- Die Mails kommen in der Reihenfolge von `platz`, damit ein Test sieht, dass der Leser die
-- gelieferte Reihenfolge haelt. Ausfuehren darf nur abrechnung_dienst; die Tabellen selbst
-- bekommt die Rolle nicht.
BEGIN;

CREATE SCHEMA sales_ersatz;
COMMENT ON SCHEMA sales_ersatz IS 'Ersatz des Sales-Schemas nur fuer die Tests der Abrechnung, kein echtes Sales.';

CREATE TABLE sales_ersatz.ersatz_leads (
  id       uuid PRIMARY KEY,
  name     text NOT NULL,
  firma    text NOT NULL,
  mail     text NOT NULL,
  bereiche text[] NOT NULL DEFAULT '{}',
  stufe    text NOT NULL
);

CREATE TABLE sales_ersatz.ersatz_mails (
  lead_id uuid NOT NULL REFERENCES sales_ersatz.ersatz_leads (id),
  platz   integer NOT NULL,
  betreff text NOT NULL,
  datum   timestamp with time zone NOT NULL,
  anfang  text,
  PRIMARY KEY (lead_id, platz)
);

CREATE FUNCTION sales_ersatz.lead_fuer_abrechnung(p_lead_id uuid)
RETURNS TABLE(name text, firma text, mail text, bereiche text[], stufe text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT l.name, l.firma, l.mail, l.bereiche, l.stufe
    FROM sales_ersatz.ersatz_leads l
   WHERE l.id = p_lead_id
$$;

CREATE FUNCTION sales_ersatz.mails_fuer_abrechnung(p_lead_id uuid, p_tage integer)
RETURNS TABLE(betreff text, datum timestamp with time zone, anfang text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
  SELECT m.betreff, m.datum, m.anfang
    FROM sales_ersatz.ersatz_mails m
   WHERE m.lead_id = p_lead_id
     AND m.datum > now() - p_tage * interval '1 day'
   ORDER BY m.platz
$$;

REVOKE ALL ON FUNCTION sales_ersatz.lead_fuer_abrechnung(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION sales_ersatz.mails_fuer_abrechnung(uuid, integer) FROM PUBLIC;
GRANT USAGE ON SCHEMA sales_ersatz TO abrechnung_dienst;
GRANT EXECUTE ON FUNCTION sales_ersatz.lead_fuer_abrechnung(uuid) TO abrechnung_dienst;
GRANT EXECUTE ON FUNCTION sales_ersatz.mails_fuer_abrechnung(uuid, integer) TO abrechnung_dienst;

COMMIT;
