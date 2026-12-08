-- RUNBOOK: nach 104 (Reihenfolge 104, 107, 108). Idempotent, eine Transaktion. Danach verify_107 (in ROLLBACK).
-- 107: Ein gemeinsamer Chat auf allen Seiten der Oberflaeche (Spec 2026-12-08-marketing-chat-gemeinsam-design.md
-- Abschnitt 4 bis 6). Verlaufsbuch und neuer Platz "bereich":
--   1) marketing.chat_bitten: Bitten der Bereiche ohne eigenen Assistenten (Platz "bereich" im Chat-Dienst) und die
--      Warteschlange vor dem Marken-Assistenten (ziel = 'marke'). Je Firma hoechstens eine laufende Bitte
--      (offen | in_arbeit) und fuenf wartende (alle Zeilen mit status = 'wartet', gleich welches Ziel).
--   2) chat_bitte_anlegen: Firma aktiv und gesperrt, erst aufraeumen. Ziel marke: Zeile wartet und wird sofort an
--      pult_marke_anlegen weitergereicht, wenn die Marke frei ist (weitergereicht = 'marke:<id>', die Zeile gilt
--      dann als fertig und erscheint im Verlauf nicht doppelt). Sonst offen oder - wenn schon eine laeuft - wartet.
--      Uebergabe: eltern Pflicht, hoechstens ein Kind je Runde, nie aus einer Runde, die selbst eine Uebergabe ist;
--      fremdtext erbt das Kind von einer Eltern-Bitte.
--   3) Platz "bereich": naechster (FOR UPDATE SKIP LOCKED, reicht vorher wartende Marken-Bitten nach, raeumt aber
--      NICHT auf - sonst griffe das Aufraeumen bei ausgeschaltetem PC nie und bei belegtem Platz zu frueh), weiter,
--      angelegt, fertig, zurueck; das Ende einer Bitte laesst die aelteste wartende der Firma nachruecken.
--   4) Aufraeumen beim Lesen (anlegen, chat_verlauf) wie 067: nicht abgeholt (2 min seit bereit) und der PC lebt
--      nicht => fehler, die wartenden derselben Firma mit; Vergabe abgelaufen => einmal neu, dann fehler; eine
--      Marken-Bitte, die 10 min gewartet hat => fehler. Der PC lebt, solange er eine Bitte in Arbeit in den letzten
--      2 min angefasst oder eine in den letzten 2 min beendet hat (fertig_am setzen nur fertig und zurueck).
--   5) chat_verlauf: ein Verlauf aus marken_auftraege (art chat), chat_auftraege (art chat, ueber inhalte.mandant)
--      und chat_bitten (ohne die weitergereichten), neueste zuletzt.
-- Sperrreihenfolge: mandanten -> marken_auftraege -> chat_bitten. Wer Zeilen einer Firma in chat_bitten aendert,
-- haelt zuerst die Firma (FOR NO KEY UPDATE, bei mehreren nach id sortiert); nur naechster, weiter und angelegt
-- fassen allein die eigene Zeile an.
-- Rechte: kein SECURITY DEFINER, keine eigenen GRANTs (Default Privileges aus 003); REVOKE ... FROM PUBLIC je
-- Funktion.
-- OFFEN: pult_mandant_loeschen wird hier nachgezogen, sobald 104 vorliegt (Rumpf aus 104 plus chat_bitten; in_arbeit sperrt das Loeschen).
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) Tabelle und Indizes
CREATE TABLE IF NOT EXISTS marketing.chat_bitten (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mandant        text NOT NULL REFERENCES marketing.mandanten(id),
    bereich        text NOT NULL CHECK (bereich ~ '^[a-z][a-z0-9_]{0,30}$'),
    bezug          jsonb NOT NULL DEFAULT '{}'::jsonb
                   CHECK (jsonb_typeof(bezug) = 'object' AND octet_length(bezug::text) <= 2048),
    quelle         text NOT NULL CHECK (quelle IN ('leiste','sprache','uebergabe')),
    eltern         text CHECK (length(eltern) <= 80),
    ziel           text NOT NULL DEFAULT '' CHECK (ziel IN ('','marke')),
    weitergereicht text CHECK (length(weitergereicht) <= 80),
    fremdtext      boolean NOT NULL DEFAULT false,
    nachricht      text NOT NULL CHECK (length(nachricht) BETWEEN 1 AND 2000),
    anhaenge       jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(anhaenge) = 'array'),
    status         text NOT NULL DEFAULT 'offen' CHECK (status IN ('wartet','offen','in_arbeit','fertig','fehler')),
    antwort        text,
    hinweise       jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(hinweise) = 'array'),
    angelegt       jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(angelegt) = 'array'),
    bestellung     jsonb,
    stopp          timestamptz,
    versuche       int NOT NULL DEFAULT 0,
    vergeben_bis   timestamptz,
    bereit_am      timestamptz,
    erstellt_am    timestamptz NOT NULL DEFAULT now(),
    geaendert_am   timestamptz NOT NULL DEFAULT now(),
    fertig_am      timestamptz
);
CREATE INDEX IF NOT EXISTS chat_bitten_mandant_idx ON marketing.chat_bitten (mandant, erstellt_am);
CREATE INDEX IF NOT EXISTS chat_bitten_status_idx ON marketing.chat_bitten (status, erstellt_am);

-- 2) Lebt der PC? Eine Bitte in Arbeit, deren Vergabe er in den letzten 2 min angefasst hat (naechster, weiter,
--    angelegt setzen geaendert_am; ein Stopp des Betreibers zaehlt nicht), oder eine Bitte, die er in den letzten
--    2 min beendet hat (fertig_am setzen nur fertig und zurueck). Das zweite deckt die Luecke zwischen dem Ende einer
--    Bitte und dem Abholen der naechsten: es gibt nur einen Platz fuer alle Firmen.
CREATE OR REPLACE FUNCTION marketing._chat_bitten_pc_lebt() RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM marketing.chat_bitten
                  WHERE status = 'in_arbeit' AND stopp IS NULL AND vergeben_bis > now()
                    AND geaendert_am > now() - interval '2 minutes')
      OR EXISTS (SELECT 1 FROM marketing.chat_bitten
                  WHERE status IN ('fertig','fehler') AND fertig_am > now() - interval '2 minutes')
$$;

-- 3) Nachruecken: laeuft fuer die Firma keine Bitte (offen | in_arbeit), wird die aelteste wartende ohne Ziel offen.
--    Erst ohne Sperre pruefen (das Lesen ruft das oft), dann unter der Sperre der Firma noch einmal.
CREATE OR REPLACE FUNCTION marketing._chat_bitten_nachruecken(p_mandant text) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE v_n int;
BEGIN
  IF EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE mandant = p_mandant AND status IN ('offen','in_arbeit'))
     OR NOT EXISTS (SELECT 1 FROM marketing.chat_bitten
                     WHERE mandant = p_mandant AND status = 'wartet' AND ziel = '') THEN
    RETURN 0; END IF;
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant FOR NO KEY UPDATE;
  IF EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE mandant = p_mandant AND status IN ('offen','in_arbeit')) THEN
    RETURN 0; END IF;
  UPDATE marketing.chat_bitten
     SET status = 'offen', bereit_am = now(), geaendert_am = now()
   WHERE id = (SELECT id FROM marketing.chat_bitten
                WHERE mandant = p_mandant AND status = 'wartet' AND ziel = ''
                ORDER BY erstellt_am, id LIMIT 1 FOR UPDATE);
  GET DIAGNOSTICS v_n = ROW_COUNT;
  RETURN v_n;
END $$;

-- 4) Nachreichen an den Marken-Assistenten: je Firma (nach id sortiert gesperrt, NULL = alle) die aelteste wartende
--    Bitte mit ziel = 'marke', sobald die Marke frei ist (kein Marken-Auftrag ausser Wissens-Laeufen offen oder in
--    Arbeit). Die Regeln der Marke bleiben bei pult_marke_anlegen; lehnt sie ab, endet die Bitte mit dem Grund.
--    Sperrreihenfolge: Firma, dann marken_auftraege (pult_marke_anlegen), dann die Zeile in chat_bitten.
CREATE OR REPLACE FUNCTION marketing._chat_bitten_marke_nachreichen(p_mandant text) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE v_m text; v_id uuid; v_nachricht text; v_auftrag uuid; v_n int := 0;
BEGIN
  FOR v_m IN SELECT m.id FROM marketing.mandanten m
              WHERE m.id IN (SELECT mandant FROM marketing.chat_bitten
                              WHERE status = 'wartet' AND ziel = 'marke'
                                AND (p_mandant IS NULL OR mandant = p_mandant))
              ORDER BY m.id FOR NO KEY UPDATE OF m LOOP
    PERFORM marketing._marke_aufraeumen(v_m);
    CONTINUE WHEN EXISTS (SELECT 1 FROM marketing.marken_auftraege
                           WHERE mandant = v_m AND status IN ('offen','in_arbeit') AND art <> 'wissen');
    SELECT id, nachricht INTO v_id, v_nachricht FROM marketing.chat_bitten
     WHERE mandant = v_m AND status = 'wartet' AND ziel = 'marke'
     ORDER BY erstellt_am, id LIMIT 1;
    CONTINUE WHEN v_id IS NULL;
    BEGIN
      v_auftrag := marketing.pult_marke_anlegen(v_m, v_nachricht, '{}'::jsonb);
    EXCEPTION WHEN raise_exception THEN
      UPDATE marketing.chat_bitten
         SET status = 'fehler', antwort = left(SQLERRM, 4000), vergeben_bis = NULL, geaendert_am = now()
       WHERE id = v_id;
      CONTINUE;
    END;
    UPDATE marketing.chat_bitten
       SET status = 'fertig', weitergereicht = 'marke:' || v_auftrag::text, geaendert_am = now()
     WHERE id = v_id;
    v_n := v_n + 1;
  END LOOP;
  RETURN v_n;
END $$;

-- 5) Aufraeumen beim Lesen (anlegen, chat_verlauf; nicht naechster). Erst die betroffenen Firmen sperren (nach id
--    sortiert), dann: nicht abgeholt und PC aus => fehler samt den wartenden der Firma ohne Ziel; Vergabe abgelaufen
--    => gestoppt endet, sonst einmal neu, dann fehler; Marken-Bitte 10 min gewartet => fehler; danach nachruecken
--    und nachreichen.
CREATE OR REPLACE FUNCTION marketing._chat_bitten_aufraeumen(p_mandant text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE v_lebt boolean; v_m text;
BEGIN
  -- Der PC zaehlt nur, wenn es eine nicht abgeholte Bitte gibt (spart die Suche beim haeufigen Lesen)
  v_lebt := NOT EXISTS (SELECT 1 FROM marketing.chat_bitten
                         WHERE status = 'offen' AND coalesce(bereit_am, erstellt_am) < now() - interval '2 minutes'
                           AND (p_mandant IS NULL OR mandant = p_mandant))
            OR marketing._chat_bitten_pc_lebt();
  PERFORM 1 FROM marketing.mandanten
   WHERE id IN (SELECT mandant FROM marketing.chat_bitten
                 WHERE ((status = 'offen' AND NOT v_lebt
                         AND coalesce(bereit_am, erstellt_am) < now() - interval '2 minutes')
                        OR (status = 'in_arbeit' AND vergeben_bis < now())
                        OR (status = 'wartet' AND ziel = 'marke' AND erstellt_am < now() - interval '10 minutes'))
                   AND (p_mandant IS NULL OR mandant = p_mandant))
   ORDER BY id FOR NO KEY UPDATE;
  WITH tot AS (
    UPDATE marketing.chat_bitten
       SET status = 'fehler', antwort = 'Der Assistent läuft am PC und ist gerade aus',
           vergeben_bis = NULL, geaendert_am = now()
     WHERE status = 'offen' AND coalesce(bereit_am, erstellt_am) < now() - interval '2 minutes'
       AND NOT v_lebt AND (p_mandant IS NULL OR mandant = p_mandant)
    RETURNING mandant)
  UPDATE marketing.chat_bitten w
     SET status = 'fehler', antwort = 'Der Assistent läuft am PC und ist gerade aus', geaendert_am = now()
    FROM (SELECT DISTINCT mandant FROM tot) t
   WHERE w.mandant = t.mandant AND w.status = 'wartet' AND w.ziel = '';
  UPDATE marketing.chat_bitten
     SET status = CASE WHEN stopp IS NULL AND versuche < 2 THEN 'offen' ELSE 'fehler' END,
         antwort = CASE WHEN stopp IS NOT NULL THEN 'Gestoppt'
                        WHEN versuche < 2 THEN antwort ELSE 'Der Assistent ist nicht fertig geworden' END,
         bereit_am = CASE WHEN stopp IS NULL AND versuche < 2 THEN now() ELSE bereit_am END,
         vergeben_bis = NULL, geaendert_am = now()
   WHERE status = 'in_arbeit' AND vergeben_bis < now()
     AND (p_mandant IS NULL OR mandant = p_mandant);
  UPDATE marketing.chat_bitten
     SET status = 'fehler', antwort = 'Der Marken-Assistent war zu lange beschäftigt – bitte noch einmal senden',
         geaendert_am = now()
   WHERE status = 'wartet' AND ziel = 'marke' AND erstellt_am < now() - interval '10 minutes'
     AND (p_mandant IS NULL OR mandant = p_mandant);
  FOR v_m IN SELECT DISTINCT mandant FROM marketing.chat_bitten
              WHERE status = 'wartet' AND ziel = '' AND (p_mandant IS NULL OR mandant = p_mandant)
              ORDER BY mandant LOOP
    PERFORM marketing._chat_bitten_nachruecken(v_m);
  END LOOP;
  PERFORM marketing._chat_bitten_marke_nachreichen(p_mandant);
END $$;

-- 6) Anlegen
CREATE OR REPLACE FUNCTION marketing.chat_bitte_anlegen(
    p_mandant text, p_bereich text, p_bezug jsonb, p_quelle text, p_nachricht text,
    p_eltern text, p_ziel text, p_fremdtext boolean) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE v_ziel text := coalesce(p_ziel, ''); v_bezug jsonb := coalesce(p_bezug, '{}'::jsonb);
  v_eltern text := nullif(btrim(coalesce(p_eltern, '')), ''); v_fremd boolean := coalesce(p_fremdtext, false);
  v_art text; v_eid uuid; v_da boolean; v_wartet boolean; v_id uuid; b marketing.chat_bitten;
BEGIN
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Firma'; END IF;
  IF length(btrim(coalesce(p_nachricht, ''))) = 0 THEN RAISE EXCEPTION 'Ohne Nachricht kein Auftrag'; END IF;
  IF length(p_nachricht) > 2000 THEN
    RAISE EXCEPTION 'Die Nachricht ist zu lang (hoechstens 2000 Zeichen)'; END IF;
  IF p_bereich IS NULL OR p_bereich !~ '^[a-z][a-z0-9_]{0,30}$' THEN RAISE EXCEPTION 'Unbekannter Bereich'; END IF;
  IF jsonb_typeof(v_bezug) <> 'object' OR octet_length(v_bezug::text) > 2048 THEN
    RAISE EXCEPTION 'Der Bezug muss ein Objekt sein (hoechstens 2048 Bytes)'; END IF;
  IF p_quelle IS NULL OR p_quelle NOT IN ('leiste','sprache','uebergabe') THEN
    RAISE EXCEPTION 'Unbekannte Quelle'; END IF;
  IF v_ziel NOT IN ('','marke') THEN RAISE EXCEPTION 'Unbekanntes Ziel'; END IF;
  IF p_quelle <> 'uebergabe' AND v_eltern IS NOT NULL THEN
    RAISE EXCEPTION 'Nur eine Uebergabe nennt eine Eltern-Runde'; END IF;
  IF p_quelle = 'uebergabe' THEN
    IF v_eltern IS NULL THEN RAISE EXCEPTION 'Eine Uebergabe braucht die Runde, von der sie kommt'; END IF;
    IF v_eltern !~ '^(bitte|marke|newsletter):[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
      RAISE EXCEPTION 'Unbekannte Eltern-Runde'; END IF;
    v_art := split_part(v_eltern, ':', 1);
    v_eid := split_part(v_eltern, ':', 2)::uuid;
    v_da := CASE v_art
      WHEN 'bitte' THEN EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE id = v_eid AND mandant = p_mandant)
      WHEN 'marke' THEN EXISTS (SELECT 1 FROM marketing.marken_auftraege WHERE id = v_eid AND mandant = p_mandant)
      ELSE EXISTS (SELECT 1 FROM marketing.chat_auftraege c JOIN marketing.inhalte i ON i.id = c.inhalt
                    WHERE c.id = v_eid AND i.mandant = p_mandant) END;
    IF NOT v_da THEN RAISE EXCEPTION 'Unbekannte Eltern-Runde'; END IF;
    -- Eine Uebergabe ist die Bitte selbst oder die Marken-Runde, an die eine Uebergabe weitergereicht wurde
    IF EXISTS (SELECT 1 FROM marketing.chat_bitten
                WHERE mandant = p_mandant AND quelle = 'uebergabe'
                  AND ('bitte:' || id::text = v_eltern OR weitergereicht = v_eltern)) THEN
      RAISE EXCEPTION 'Aus einer Uebergabe wird nicht weiter uebergeben'; END IF;
    IF EXISTS (SELECT 1 FROM marketing.chat_bitten
                WHERE mandant = p_mandant AND quelle = 'uebergabe' AND eltern = v_eltern) THEN
      RAISE EXCEPTION 'Diese Runde hat schon uebergeben'; END IF;
    IF v_art = 'bitte' THEN
      v_fremd := v_fremd OR (SELECT fremdtext FROM marketing.chat_bitten WHERE id = v_eid);
    END IF;
  END IF;
  PERFORM marketing._chat_bitten_aufraeumen(p_mandant);
  v_wartet := v_ziel = 'marke'
              OR EXISTS (SELECT 1 FROM marketing.chat_bitten
                          WHERE mandant = p_mandant AND status IN ('offen','in_arbeit'));
  IF v_wartet AND (SELECT count(*) FROM marketing.chat_bitten
                    WHERE mandant = p_mandant AND status = 'wartet') >= 5 THEN
    RAISE EXCEPTION 'Bitte warten, bis eine Antwort da ist'; END IF;
  INSERT INTO marketing.chat_bitten (mandant, bereich, bezug, quelle, eltern, ziel, fremdtext, nachricht,
                                     status, bereit_am)
  VALUES (p_mandant, p_bereich, v_bezug, p_quelle, v_eltern, v_ziel, v_fremd, btrim(p_nachricht),
          CASE WHEN v_wartet THEN 'wartet' ELSE 'offen' END, CASE WHEN v_wartet THEN NULL ELSE now() END)
  RETURNING id INTO v_id;
  IF v_ziel = 'marke' THEN
    PERFORM marketing._chat_bitten_marke_nachreichen(p_mandant);
  END IF;
  SELECT * INTO b FROM marketing.chat_bitten WHERE id = v_id;
  RETURN jsonb_build_object('id', b.id, 'status', b.status, 'weitergereicht', b.weitergereicht);
END $$;

-- 7) Platz "bereich": die aelteste offene Bitte abholen. Raeumt NICHT auf (Kopf), reicht nur wartende Marken-Bitten
--    nach. Der Verlauf (letzte sechs fertige Runden der Firma aus den drei Quellen von chat_verlauf, je Feld auf 400
--    Zeichen) wird hier ohne chat_verlauf gelesen: das raeumte auf und sperrte die Firma nach der Zeile.
CREATE OR REPLACE FUNCTION marketing.chat_bitte_naechster(p_frist interval) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE b marketing.chat_bitten; v_firma text; v_verlauf jsonb;
BEGIN
  IF p_frist IS NULL OR p_frist <= interval '0' OR p_frist > interval '1 hour' THEN
    RAISE EXCEPTION 'Frist ausserhalb 0 bis 60 Minuten'; END IF;
  PERFORM marketing._chat_bitten_marke_nachreichen(NULL);
  SELECT w.* INTO b FROM marketing.chat_bitten w
   WHERE w.status = 'offen'
   ORDER BY w.erstellt_am, w.id LIMIT 1 FOR UPDATE OF w SKIP LOCKED;
  IF NOT FOUND THEN RETURN NULL; END IF;
  UPDATE marketing.chat_bitten
     SET status = 'in_arbeit', versuche = versuche + 1, vergeben_bis = now() + p_frist, geaendert_am = now()
   WHERE id = b.id;
  SELECT name INTO v_firma FROM marketing.mandanten WHERE id = b.mandant;
  SELECT coalesce(jsonb_agg(jsonb_build_object('bereich', left(v.bereich, 400), 'nachricht', left(v.nachricht, 400),
                                               'antwort', left(v.antwort, 400))
                            ORDER BY v.erstellt_am, v.kennung), '[]'::jsonb)
    INTO v_verlauf
    FROM (SELECT * FROM (
            SELECT 'marke:' || a.id::text AS kennung, 'marke'::text AS bereich, a.nachricht, a.antwort, a.erstellt_am
              FROM marketing.marken_auftraege a
             WHERE a.mandant = b.mandant AND a.art = 'chat' AND a.status = 'fertig'
            UNION ALL
            SELECT 'newsletter:' || c.id::text, 'newsletter', c.nachricht, c.antwort, c.erstellt_am
              FROM marketing.chat_auftraege c JOIN marketing.inhalte i ON i.id = c.inhalt
             WHERE i.mandant = b.mandant AND c.art = 'chat' AND c.status = 'fertig'
            UNION ALL
            SELECT 'bitte:' || r.id::text, r.bereich, r.nachricht, coalesce(r.antwort, ''), r.erstellt_am
              FROM marketing.chat_bitten r
             WHERE r.mandant = b.mandant AND r.status = 'fertig' AND r.weitergereicht IS NULL) u
          ORDER BY u.erstellt_am DESC, u.kennung DESC LIMIT 6) v;
  RETURN jsonb_build_object('id', b.id, 'mandant', b.mandant, 'firma', v_firma, 'bereich', b.bereich,
           'bezug', b.bezug, 'quelle', b.quelle, 'eltern', b.eltern, 'fremdtext', b.fremdtext,
           'nachricht', b.nachricht, 'verlauf', v_verlauf);
END $$;

-- 8) Vergabe verlaengern; ein Stopp des Betreibers wird hier gemeldet (der Arbeiter bricht ab und ruft fertig)
CREATE OR REPLACE FUNCTION marketing.chat_bitte_weiter(p_bitte uuid, p_frist interval) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE b marketing.chat_bitten;
BEGIN
  IF p_frist IS NULL OR p_frist <= interval '0' OR p_frist > interval '1 hour' THEN
    RAISE EXCEPTION 'Frist ausserhalb 0 bis 60 Minuten'; END IF;
  SELECT * INTO b FROM marketing.chat_bitten WHERE id = p_bitte FOR UPDATE;
  IF NOT FOUND OR b.status <> 'in_arbeit' OR b.vergeben_bis IS NULL OR b.vergeben_bis <= now() THEN
    RETURN jsonb_build_object('ok', false, 'stopp', false); END IF;
  IF b.stopp IS NOT NULL THEN RETURN jsonb_build_object('ok', false, 'stopp', true); END IF;
  UPDATE marketing.chat_bitten SET vergeben_bis = now() + p_frist, geaendert_am = now() WHERE id = b.id;
  RETURN jsonb_build_object('ok', true, 'stopp', false);
END $$;

-- 9) Was die Runde in einem Bereich angelegt hat (fuer die Knoepfe "dort ansehen"), hoechstens 10 Eintraege
CREATE OR REPLACE FUNCTION marketing.chat_bitte_angelegt(p_bitte uuid, p_eintrag jsonb) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE b marketing.chat_bitten; v_n int;
BEGIN
  IF p_eintrag IS NULL OR jsonb_typeof(p_eintrag) <> 'object' OR octet_length(p_eintrag::text) > 2048 THEN
    RAISE EXCEPTION 'Der Eintrag muss ein Objekt sein (hoechstens 2048 Bytes)'; END IF;
  SELECT * INTO b FROM marketing.chat_bitten WHERE id = p_bitte FOR UPDATE;
  IF NOT FOUND OR b.status <> 'in_arbeit' OR b.vergeben_bis IS NULL OR b.vergeben_bis <= now() THEN
    RAISE EXCEPTION 'Bitte ist nicht (mehr) in Arbeit'; END IF;
  IF jsonb_array_length(b.angelegt) >= 10 THEN RAISE EXCEPTION 'Hoechstens 10 Eintraege je Bitte'; END IF;
  UPDATE marketing.chat_bitten
     SET angelegt = angelegt || jsonb_build_array(p_eintrag), geaendert_am = now()
   WHERE id = b.id
  RETURNING jsonb_array_length(angelegt) INTO v_n;
  RETURN v_n;
END $$;

-- 10) Fertig: Antwort auf 4000 Zeichen; nach einem Stopp endet die Bitte als fehler "Gestoppt"; fremdtext mit ODER
CREATE OR REPLACE FUNCTION marketing.chat_bitte_fertig(
    p_bitte uuid, p_antwort text, p_hinweise jsonb, p_fremdtext boolean) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE b marketing.chat_bitten; v_mandant text; v_status text;
BEGIN
  IF p_hinweise IS NOT NULL AND jsonb_typeof(p_hinweise) <> 'array' THEN
    RAISE EXCEPTION 'Hinweise muessen ein Array sein'; END IF;
  SELECT mandant INTO v_mandant FROM marketing.chat_bitten WHERE id = p_bitte;
  IF NOT FOUND THEN RAISE EXCEPTION 'Bitte ist nicht (mehr) in Arbeit'; END IF;
  PERFORM 1 FROM marketing.mandanten WHERE id = v_mandant FOR NO KEY UPDATE;
  SELECT * INTO b FROM marketing.chat_bitten WHERE id = p_bitte FOR UPDATE;
  IF b.status <> 'in_arbeit' THEN RAISE EXCEPTION 'Bitte ist nicht (mehr) in Arbeit'; END IF;
  v_status := CASE WHEN b.stopp IS NOT NULL THEN 'fehler' ELSE 'fertig' END;
  UPDATE marketing.chat_bitten
     SET status = v_status,
         antwort = CASE WHEN b.stopp IS NOT NULL THEN 'Gestoppt' ELSE left(coalesce(p_antwort, ''), 4000) END,
         hinweise = coalesce(p_hinweise, '[]'::jsonb),
         fremdtext = fremdtext OR coalesce(p_fremdtext, false),
         vergeben_bis = NULL, fertig_am = now(), geaendert_am = now()
   WHERE id = b.id;
  PERFORM marketing._chat_bitten_nachruecken(b.mandant);
  RETURN v_status;
END $$;

-- 11) Zurueck (der Arbeiter gibt auf): fehler mit Grund; schon erledigt => nichts zu tun, Stand zurueck
CREATE OR REPLACE FUNCTION marketing.chat_bitte_zurueck(p_bitte uuid, p_antwort text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE b marketing.chat_bitten; v_mandant text;
BEGIN
  SELECT mandant INTO v_mandant FROM marketing.chat_bitten WHERE id = p_bitte;
  IF NOT FOUND THEN RAISE EXCEPTION 'Bitte ist nicht (mehr) in Arbeit'; END IF;
  PERFORM 1 FROM marketing.mandanten WHERE id = v_mandant FOR NO KEY UPDATE;
  SELECT * INTO b FROM marketing.chat_bitten WHERE id = p_bitte FOR UPDATE;
  IF b.status <> 'in_arbeit' THEN RETURN b.status; END IF;
  UPDATE marketing.chat_bitten
     SET status = 'fehler',
         antwort = left(coalesce(nullif(btrim(p_antwort), ''), 'Der Assistent ist nicht fertig geworden'), 4000),
         vergeben_bis = NULL, fertig_am = now(), geaendert_am = now()
   WHERE id = b.id;
  PERFORM marketing._chat_bitten_nachruecken(b.mandant);
  RETURN 'fehler';
END $$;

-- 12) Stoppen (Betreiber): nur eine Bitte der eigenen Firma; wartend/offen => sofort fehler und nachruecken,
--     in Arbeit => stopp setzen (weiter meldet es, fertig beendet als "Gestoppt"); erledigt => Stand zurueck
CREATE OR REPLACE FUNCTION marketing.chat_bitte_stoppen(p_mandant text, p_bitte uuid) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE b marketing.chat_bitten;
BEGIN
  PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte oder inaktive Firma'; END IF;
  SELECT * INTO b FROM marketing.chat_bitten WHERE id = p_bitte AND mandant = p_mandant FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unbekannte Bitte'; END IF;
  IF b.status IN ('wartet','offen') THEN
    UPDATE marketing.chat_bitten
       SET status = 'fehler', antwort = 'Gestoppt, bevor der Assistent begonnen hat', stopp = now(),
           vergeben_bis = NULL, geaendert_am = now()
     WHERE id = b.id;
    PERFORM marketing._chat_bitten_nachruecken(p_mandant);
    RETURN 'fehler';
  END IF;
  IF b.status = 'in_arbeit' THEN
    UPDATE marketing.chat_bitten SET stopp = coalesce(stopp, now()), geaendert_am = now() WHERE id = b.id;
    RETURN 'in_arbeit';
  END IF;
  RETURN b.status;
END $$;

-- 13) Verlauf einer Firma aus drei Quellen, neueste zuletzt (die letzten p_limit Runden). Raeumt vorher alle drei
--     Quellen auf (Marke zuerst: Sperrreihenfolge marken_auftraege -> chat_bitten).
CREATE OR REPLACE FUNCTION marketing.chat_verlauf(p_mandant text, p_limit int) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE v_i uuid; v jsonb;
BEGIN
  IF p_mandant IS NULL THEN RAISE EXCEPTION 'Unbekannte oder inaktive Firma'; END IF;
  IF p_limit IS NULL OR p_limit < 1 OR p_limit > 100 THEN
    RAISE EXCEPTION 'Grenze muss zwischen 1 und 100 liegen'; END IF;
  PERFORM marketing._marke_aufraeumen(p_mandant);
  PERFORM marketing._chat_bitten_aufraeumen(p_mandant);
  FOR v_i IN SELECT DISTINCT c.inhalt FROM marketing.chat_auftraege c JOIN marketing.inhalte i ON i.id = c.inhalt
              WHERE i.mandant = p_mandant AND c.status IN ('wartet','offen','in_arbeit') ORDER BY c.inhalt LOOP
    PERFORM marketing.pult_chat_aufraeumen(v_i);
  END LOOP;
  SELECT coalesce(jsonb_agg(jsonb_build_object(
           'kennung', r.kennung, 'bereich', r.bereich, 'bezug', r.bezug, 'quelle', r.quelle,
           'nachricht', r.nachricht, 'antwort', r.antwort, 'hinweise', r.hinweise, 'status', r.status,
           'angelegt', r.angelegt, 'eltern', r.eltern, 'kann', r.kann, 'erstellt_am', to_jsonb(r.erstellt_am))
           ORDER BY r.erstellt_am, r.kennung), '[]'::jsonb)
    INTO v
    FROM (SELECT * FROM (
            -- Marken-Runden; quelle und eltern von der Bitte, die auf sie weitergereicht hat
            SELECT 'marke:' || a.id::text AS kennung, 'marke'::text AS bereich,
                   '{"bereich":"marke"}'::jsonb AS bezug, coalesce(w.quelle, 'leiste') AS quelle,
                   a.nachricht, a.antwort, a.hinweise, a.status, '[]'::jsonb AS angelegt, w.eltern,
                   '[]'::jsonb AS kann, a.erstellt_am
              FROM marketing.marken_auftraege a
              LEFT JOIN marketing.chat_bitten w ON w.mandant = a.mandant AND w.weitergereicht = 'marke:' || a.id::text
             WHERE a.mandant = p_mandant AND a.art = 'chat'
            UNION ALL
            -- Editor-Runden der Newsletter-Entwuerfe der Firma
            SELECT 'newsletter:' || c.id::text, 'newsletter',
                   jsonb_build_object('bereich', 'newsletter', 'inhalt', i.id, 'titel', i.titel), 'leiste',
                   c.nachricht, c.antwort, c.hinweise, c.status, '[]'::jsonb, NULL::text,
                   CASE WHEN c.status IN ('wartet','offen','in_arbeit') THEN '["stoppen"]'::jsonb
                        WHEN c.status = 'fertig' AND c.fassung_nachher IS NOT NULL
                             AND c.fassung_nachher = (SELECT max(f.fassung) FROM marketing.inhalt_fassungen f
                                                       WHERE f.inhalt = c.inhalt)
                          THEN '["rueckgaengig"]'::jsonb
                        ELSE '[]'::jsonb END,
                   c.erstellt_am
              FROM marketing.chat_auftraege c JOIN marketing.inhalte i ON i.id = c.inhalt
             WHERE i.mandant = p_mandant AND c.art = 'chat'
            UNION ALL
            -- Bitten der Firma ohne die weitergereichten (die stehen als Marken-Runde da)
            SELECT 'bitte:' || b.id::text, b.bereich, b.bezug, b.quelle, b.nachricht, coalesce(b.antwort, ''),
                   b.hinweise, b.status, b.angelegt, b.eltern,
                   CASE WHEN b.status IN ('wartet','offen','in_arbeit') THEN '["stoppen"]'::jsonb
                        ELSE '[]'::jsonb END,
                   b.erstellt_am
              FROM marketing.chat_bitten b
             WHERE b.mandant = p_mandant AND b.weitergereicht IS NULL) u
          ORDER BY u.erstellt_am DESC, u.kennung DESC LIMIT p_limit) r;
  RETURN v;
END $$;

-- 14) Rechte
REVOKE ALL ON FUNCTION marketing._chat_bitten_pc_lebt() FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing._chat_bitten_nachruecken(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing._chat_bitten_marke_nachreichen(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing._chat_bitten_aufraeumen(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.chat_bitte_anlegen(text, text, jsonb, text, text, text, text, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.chat_bitte_naechster(interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.chat_bitte_weiter(uuid, interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.chat_bitte_angelegt(uuid, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.chat_bitte_fertig(uuid, text, jsonb, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.chat_bitte_zurueck(uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.chat_bitte_stoppen(text, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marketing.chat_verlauf(text, int) FROM PUBLIC;

COMMIT;
