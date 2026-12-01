-- RUNBOOK: nach 101. Idempotent, eine Transaktion. Danach verify_103 (in ROLLBACK).
-- 103: Auftraege-Tafel (A1) und Projekte (A2) im Auftragsbuch. Kein zweiter Auftragsspeicher: Ein Projekt ist ein
-- Wurzel-Auftrag in auftrag.auftraege, seine Teilauftraege sind Kinder darunter (eltern_id, wurzel_id, Tiefe <= 2).
-- Die Nummer 102 ist auf zwei offenen Zweigen schon vergeben; 103 haengt von keiner der beiden ab.
-- Neu:
--   * Spalten projekt (jsonb: Titel und Ziel, nur an einer Wurzel) und lead_ref (Verweis auf einen Kontakt, frei).
--   * Absender und Empfaenger 'hand': Was die Person in der App anlegt. Kein Bote und kein Agent holt 'hand' ab
--     (_vergeben wird mit dem eigenen Empfaenger aufgerufen, _empfang_naechster kennt nur sales und rowboat).
--   * Arten 'projekt' und 'aufgabe', nur fuer von = an = 'hand'.
--   * Lesen: tafel (Auftragsbuch) und k1_tafel (K1-Auftraege des Gehirns, public.brain_agent_auftraege).
--   * Schreiben von Hand: hand_projekt_anlegen, hand_aufgabe_anlegen, hand_stand; Tagesgrenze 50 je Kalendertag.
--   * Rolle auftraege_tafel (NOLOGIN, bleibt so), die nur diese fuenf Funktionen ausfuehren darf.
-- Nichts hier gibt frei, sendet oder vergibt Arbeit an einen Agenten.
BEGIN;

-- Ein Sperrwunsch auf der echten Tabelle bricht nach 5 Sekunden ab, statt den Betrieb warten zu lassen.
SET LOCAL lock_timeout = '5s';

ALTER TABLE auftrag.auftraege ADD COLUMN IF NOT EXISTS projekt jsonb;
ALTER TABLE auftrag.auftraege ADD COLUMN IF NOT EXISTS lead_ref text;

ALTER TABLE auftrag.auftraege DROP CONSTRAINT IF EXISTS auftraege_projekt_chk;
ALTER TABLE auftrag.auftraege ADD CONSTRAINT auftraege_projekt_chk CHECK (
    projekt IS NULL OR (tiefe = 0 AND jsonb_typeof(projekt) = 'object'));
ALTER TABLE auftrag.auftraege DROP CONSTRAINT IF EXISTS auftraege_lead_ref_chk;
ALTER TABLE auftrag.auftraege ADD CONSTRAINT auftraege_lead_ref_chk CHECK (
    lead_ref IS NULL OR char_length(lead_ref) BETWEEN 1 AND 200);

ALTER TABLE auftrag.auftraege DROP CONSTRAINT IF EXISTS auftraege_von_chk;
ALTER TABLE auftrag.auftraege ADD CONSTRAINT auftraege_von_chk CHECK (
    von IN ('sales', 'marketing', 'rowboat', 'brain', 'hand'));
ALTER TABLE auftrag.auftraege DROP CONSTRAINT IF EXISTS auftraege_an_chk;
ALTER TABLE auftrag.auftraege ADD CONSTRAINT auftraege_an_chk CHECK (
    an IN ('sales', 'marketing', 'rowboat', 'brain', 'hand'));
-- Wie 100, dazu: Projekte und Aufgaben von Hand, die nur bei 'hand' liegen.
ALTER TABLE auftrag.auftraege DROP CONSTRAINT IF EXISTS auftraege_art_chk;
ALTER TABLE auftrag.auftraege ADD CONSTRAINT auftraege_art_chk CHECK (
    art IN ('reel', 'video') OR von = 'brain'
    OR (von = 'hand' AND an = 'hand' AND art IN ('projekt', 'aufgabe')));
-- Rueckweg-Sperre: 'hand' gehoert nur zu Zeilen von Hand.
ALTER TABLE auftrag.auftraege DROP CONSTRAINT IF EXISTS auftraege_hand_chk;
ALTER TABLE auftrag.auftraege ADD CONSTRAINT auftraege_hand_chk CHECK ((von = 'hand') = (an = 'hand'));

CREATE INDEX IF NOT EXISTS auftraege_wurzel_idx ON auftrag.auftraege (wurzel_id);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'auftraege_tafel') THEN
        CREATE ROLE auftraege_tafel NOLOGIN;
    END IF;
END $$;

-- ---------------------------------------------------------------------------------------------------------
-- Lesen
-- ---------------------------------------------------------------------------------------------------------

-- Alle Laeden: was noch laeuft, alles aus laufenden Projekten und was sich in den letzten p_tage Tagen
-- geaendert hat (1 bis 365, Vorgabe 30). Hoechstens 500 Zeilen, die neuesten zuerst. Ohne Lease-Felder.
CREATE OR REPLACE FUNCTION auftrag.tafel(p_tage int) RETURNS SETOF jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
    SELECT to_jsonb(a) - 'vergeben_bis' - 'gemeldet_stand' - 'erinnert_am'
      FROM auftrag.auftraege a
     WHERE a.stand IN ('offen', 'in_arbeit', 'erzeugt', 'wartet_freigabe', 'werkbank')
        OR a.geaendert > now() - make_interval(days => least(greatest(coalesce(p_tage, 30), 1), 365))
        OR a.wurzel_id IN (SELECT p.id FROM auftrag.auftraege p
                            WHERE p.art = 'projekt' AND p.von = 'hand' AND p.stand IN ('offen', 'in_arbeit'))
     ORDER BY a.angelegt DESC
     LIMIT 500;
$$;

-- K1: Auftraege des Gehirns an seine Agenten. Texte gekuerzt; ohne Plan-Rest, Uebergabe und Antwortkanal.
-- plpgsql, damit die Datei auch dort laeuft, wo die K1-Tabelle (noch) fehlt: dann leer.
CREATE OR REPLACE FUNCTION auftrag.k1_tafel(p_tage int) RETURNS SETOF jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
BEGIN
    IF to_regclass('public.brain_agent_auftraege') IS NULL THEN RETURN; END IF;
    RETURN QUERY EXECUTE
        'SELECT jsonb_build_object(''id'', k.id, ''trace_id'', k.trace_id, ''plan_id'', k.plan_id,'
        ' ''hop_id'', k.hop_id, ''capability'', k.capability, ''agent'', k.agent,'
        ' ''auftrag'', left(k.auftrag, 500), ''status'', k.status, ''ergebnis'', left(k.ergebnis, 2000),'
        ' ''fehler'', left(k.fehler, 300), ''grund'', left(k.grund, 300), ''angelegt'', k.angelegt,'
        ' ''begonnen'', k.begonnen, ''beendet'', k.beendet, ''frist'', k.frist)'
        ' FROM public.brain_agent_auftraege k'
        ' WHERE k.status IN (''offen'', ''laeuft'') OR k.angelegt > now() - make_interval(days => $1)'
        ' ORDER BY k.angelegt DESC LIMIT 300'
        USING least(greatest(coalesce(p_tage, 30), 1), 365);
END $$;

-- ---------------------------------------------------------------------------------------------------------
-- Schreiben von Hand (nur von = an = 'hand'; kein Agent liest diese Zeilen als Arbeit)
-- ---------------------------------------------------------------------------------------------------------

-- Tagesgrenze fuer alles von Hand: 50 je Kalendertag (Europe/Berlin). Kein GRANT.
CREATE OR REPLACE FUNCTION auftrag._hand_grenze() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
DECLARE v_n int;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('auftrag:hand'));
    SELECT count(*) INTO v_n FROM auftrag.auftraege
     WHERE von = 'hand' AND (angelegt AT TIME ZONE 'Europe/Berlin')::date = (now() AT TIME ZONE 'Europe/Berlin')::date;
    IF v_n >= 50 THEN
        RAISE EXCEPTION 'Tagesgrenze erreicht: hoechstens 50 Auftraege von Hand pro Tag'; END IF;
END $$;

-- Fristende: Ende des Tages p_frist in Europe/Berlin; erlaubt heute bis 365 Tage.
CREATE OR REPLACE FUNCTION auftrag._hand_frist(p_frist date) RETURNS timestamptz
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
DECLARE v_heute date := (now() AT TIME ZONE 'Europe/Berlin')::date;
BEGIN
    IF p_frist IS NULL OR p_frist < v_heute OR p_frist > v_heute + 365 THEN
        RAISE EXCEPTION 'Frist ausserhalb heute bis 365 Tage'; END IF;
    RETURN (p_frist + 1)::timestamp AT TIME ZONE 'Europe/Berlin';
END $$;

-- Projekt = Wurzel-Auftrag mit Titel, Ziel, Frist und optionalem Kontakt. Laden und Mandant gibt der Dienst vor.
CREATE OR REPLACE FUNCTION auftrag.hand_projekt_anlegen(p_laden text, p_mandant text, p_titel text, p_ziel text,
    p_frist date, p_lead_ref text DEFAULT NULL) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
DECLARE
    v_id uuid := gen_random_uuid();
    v_titel text := btrim(coalesce(p_titel, ''));
    v_ziel text := btrim(coalesce(p_ziel, ''));
    v_lead text := nullif(btrim(coalesce(p_lead_ref, '')), '');
    v_frist timestamptz;
BEGIN
    IF coalesce(btrim(p_laden), '') = '' OR coalesce(btrim(p_mandant), '') = '' THEN
        RAISE EXCEPTION 'Auftrag braucht Laden und Mandant'; END IF;
    IF v_titel = '' OR char_length(v_titel) > 120 THEN
        RAISE EXCEPTION 'Titel fehlt oder ist laenger als 120 Zeichen'; END IF;
    IF char_length(v_ziel) > 1000 THEN RAISE EXCEPTION 'Ziel ist laenger als 1000 Zeichen'; END IF;
    IF char_length(v_lead) > 200 THEN RAISE EXCEPTION 'Kontakt ist laenger als 200 Zeichen'; END IF;
    v_frist := auftrag._hand_frist(p_frist);
    PERFORM auftrag._hand_grenze();

    INSERT INTO auftrag.auftraege (id, von, an, laden, mandant, art, eingabe, wurzel_id, tiefe, frist_bis,
                                   projekt, lead_ref, verlauf)
    VALUES (v_id, 'hand', 'hand', p_laden, p_mandant, 'projekt', jsonb_build_object('titel', v_titel), v_id, 0,
            v_frist, jsonb_build_object('titel', v_titel, 'ziel', v_ziel), v_lead,
            ARRAY[jsonb_build_object('stand', 'offen', 'zeit', now(), 'was', 'Projekt angelegt')]);
    RETURN v_id;
END $$;

-- Teilauftrag von Hand unter einem Projekt (oder unter einem Teilauftrag, bis Tiefe 2). Bereich nur zur Anzeige.
-- Ohne Frist gilt die Frist des Eltern-Auftrags.
CREATE OR REPLACE FUNCTION auftrag.hand_aufgabe_anlegen(p_eltern uuid, p_titel text, p_bereich text,
    p_frist date DEFAULT NULL) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
DECLARE
    v_id uuid := gen_random_uuid();
    v_titel text := btrim(coalesce(p_titel, ''));
    v_eltern auftrag.auftraege;
    v_frist timestamptz;
BEGIN
    IF v_titel = '' OR char_length(v_titel) > 120 THEN
        RAISE EXCEPTION 'Titel fehlt oder ist laenger als 120 Zeichen'; END IF;
    IF p_bereich IS NOT NULL AND p_bereich NOT IN ('sales', 'marketing', 'brain') THEN
        RAISE EXCEPTION 'Unbekannter Bereich'; END IF;
    SELECT * INTO v_eltern FROM auftrag.auftraege WHERE id = p_eltern FOR UPDATE;
    IF v_eltern.id IS NULL OR v_eltern.von <> 'hand' OR v_eltern.stand NOT IN ('offen', 'in_arbeit') THEN
        RAISE EXCEPTION 'Unbekanntes oder abgeschlossenes Projekt'; END IF;
    IF v_eltern.tiefe >= 2 THEN
        RAISE EXCEPTION 'Tiefe ueberschritten: Folgeauftraege gehen hoechstens zwei Ebenen tief'; END IF;
    v_frist := CASE WHEN p_frist IS NULL THEN v_eltern.frist_bis ELSE auftrag._hand_frist(p_frist) END;
    PERFORM auftrag._hand_grenze();

    INSERT INTO auftrag.auftraege (id, von, an, laden, mandant, art, eingabe, eltern_id, wurzel_id, tiefe,
                                   frist_bis, verlauf)
    VALUES (v_id, 'hand', 'hand', v_eltern.laden, v_eltern.mandant, 'aufgabe',
            jsonb_strip_nulls(jsonb_build_object('titel', v_titel, 'bereich', p_bereich)),
            v_eltern.id, v_eltern.wurzel_id, v_eltern.tiefe + 1, v_frist,
            ARRAY[jsonb_build_object('stand', 'offen', 'zeit', now(), 'was', 'Teilauftrag angelegt')]);
    RETURN v_id;
END $$;

-- Stand einer Zeile von Hand wechseln, nur wenn er noch p_von_stand ist. Nie fuer Zeilen der Agenten.
CREATE OR REPLACE FUNCTION auftrag.hand_stand(p_id uuid, p_von_stand text, p_nach_stand text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$
BEGIN
    IF (p_von_stand IS NULL OR p_nach_stand IS NULL) OR NOT ((p_von_stand, p_nach_stand) IN (
            ('offen', 'in_arbeit'), ('offen', 'fertig'), ('offen', 'abgebrochen'),
            ('in_arbeit', 'offen'), ('in_arbeit', 'fertig'), ('in_arbeit', 'abgebrochen'))) THEN
        RETURN false;
    END IF;
    UPDATE auftrag.auftraege
       SET stand = p_nach_stand, geaendert = now(),
           verlauf = array_append(verlauf, jsonb_build_object('stand', p_nach_stand, 'zeit', now()))
     WHERE id = p_id AND von = 'hand' AND stand = p_von_stand;
    RETURN FOUND;
END $$;

-- ---------------------------------------------------------------------------------------------------------
-- Rechte: neue Funktionen sind fuer PUBLIC ausfuehrbar - zuerst alles entziehen, dann nur auftraege_tafel.
-- Die Anmelde-Rolle des Dienstes wird beim Ausrollen Mitglied von auftraege_tafel (nicht in dieser Datei).
-- ---------------------------------------------------------------------------------------------------------
REVOKE ALL ON FUNCTION auftrag.tafel(int) FROM PUBLIC;
REVOKE ALL ON FUNCTION auftrag.k1_tafel(int) FROM PUBLIC;
REVOKE ALL ON FUNCTION auftrag._hand_grenze() FROM PUBLIC;
REVOKE ALL ON FUNCTION auftrag._hand_frist(date) FROM PUBLIC;
REVOKE ALL ON FUNCTION auftrag.hand_projekt_anlegen(text, text, text, text, date, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION auftrag.hand_aufgabe_anlegen(uuid, text, text, date) FROM PUBLIC;
REVOKE ALL ON FUNCTION auftrag.hand_stand(uuid, text, text) FROM PUBLIC;

GRANT USAGE ON SCHEMA auftrag TO auftraege_tafel;
GRANT EXECUTE ON FUNCTION auftrag.tafel(int) TO auftraege_tafel;
GRANT EXECUTE ON FUNCTION auftrag.k1_tafel(int) TO auftraege_tafel;
GRANT EXECUTE ON FUNCTION auftrag.hand_projekt_anlegen(text, text, text, text, date, text) TO auftraege_tafel;
GRANT EXECUTE ON FUNCTION auftrag.hand_aufgabe_anlegen(uuid, text, text, date) TO auftraege_tafel;
GRANT EXECUTE ON FUNCTION auftrag.hand_stand(uuid, text, text) TO auftraege_tafel;

COMMIT;
