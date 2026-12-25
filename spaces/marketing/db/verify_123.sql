-- verify_123.sql - Nachweise fuer 123_verteiler_einmal.sql. Laeuft nur ueber migration_probe (eine Transaktion,
-- ROLLBACK) - aendert nichts. Eigene quelle 'verteiler:probe_123:...'.
BEGIN;

-- 0) Der Index: eindeutig, partiell, auf (quelle, kanal)
DO $$ DECLARE v_def text; BEGIN
  IF to_regclass('marketing.versandauftraege_verteiler_einmal') IS NULL THEN
    RAISE EXCEPTION 'PROBE: Index versandauftraege_verteiler_einmal fehlt'; END IF;
  SELECT pg_get_indexdef('marketing.versandauftraege_verteiler_einmal'::regclass) INTO v_def;
  IF v_def NOT LIKE 'CREATE UNIQUE INDEX %' OR v_def NOT LIKE '%(quelle, kanal)%'
     OR v_def NOT LIKE '%WHERE (quelle ~~ ''verteiler:\%''::text)%' THEN
    RAISE EXCEPTION 'PROBE: Index nicht eindeutig, nicht partiell oder auf anderen Spalten: %', v_def; END IF;
END $$;

-- 1) Zweiter Auftrag des Verteilers fuer dieselbe quelle und denselben Kanal scheitert; anderer Kanal und andere
--    quelle gehen weiter
DO $$ DECLARE v jsonb; BEGIN
  v := marketing.versandauftrag_anlegen('mastodon_post', '', 'Probe 123 eins', 'Thema', '', '', 'verteiler:probe_123:reel:x');
  IF NOT coalesce((v->>'ok')::boolean, false) THEN RAISE EXCEPTION 'PROBE: erster Auftrag abgelehnt: %', v; END IF;
  BEGIN
    PERFORM marketing.versandauftrag_anlegen('mastodon_post', '', 'Probe 123 zwei', 'Thema', '', '',
                                             'verteiler:probe_123:reel:x');
    RAISE EXCEPTION 'PROBE: zweiter Auftrag fuer dieselbe quelle und denselben Kanal angelegt';
  EXCEPTION WHEN unique_violation THEN NULL;
  END;
  v := marketing.versandauftrag_anlegen('bluesky_post', '', 'Probe 123 drei', 'Thema', '', '', 'verteiler:probe_123:reel:x');
  IF NOT coalesce((v->>'ok')::boolean, false) THEN RAISE EXCEPTION 'PROBE: anderer Kanal abgelehnt: %', v; END IF;
  PERFORM marketing.versandauftrag_anlegen('mastodon_post', '', 'Probe 123 vier', 'Thema', '', '', 'probe_123:hand');
  PERFORM marketing.versandauftrag_anlegen('mastodon_post', '', 'Probe 123 fuenf', 'Thema', '', '', 'probe_123:hand');
  IF (SELECT count(*) FROM marketing.versandauftraege WHERE quelle = 'probe_123:hand') <> 2 THEN
    RAISE EXCEPTION 'PROBE: Auftraege ausserhalb des Verteilers sind betroffen'; END IF;
END $$;

SELECT 'verify_123 ok';
ROLLBACK;
