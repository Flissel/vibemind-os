"""Statische Pruefung der Migration 107 (Verlaufsbuch und Warteschlange des gemeinsamen Chats) und ihrer Verifikation.

Kein Datenbankzugriff: Der echte Lauf ist die Probe gegen eine Wegwerf-Datenbank (107 + verify_107 in ROLLBACK).
"""
from __future__ import annotations

import re
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "db"
MIGRATION = DB / "107_chat_bitten.sql"
VERIFY = DB / "verify_107.sql"

KOPF = "-- RUNBOOK: nach 105 (Reihenfolge 104, 105, 107, 108). Idempotent, eine Transaktion. Danach verify_107 (in ROLLBACK)."

# Loesch-Funktion: Rumpf aus 104 plus chat_bitten; diese Tabellen loescht sie (chat_bitten vor mandanten)
LOESCHEN = "pult_mandant_loeschen"
LOESCH_TABELLEN = (
    "seite_mailfassungen", "inhalt_fassungen", "rueckmeldungen", "bild_auftraege", "chat_auftraege", "kampagnen_plan",
    "kampagnen", "inhalte", "layout_fassungen", "layout_vorlagen", "newsletter_vorlagen_fassungen",
    "newsletter_vorlagen", "marken_vorschlaege", "marken_auftraege", "marken_spiegel", "ton_auftraege", "reel_bilder",
    "video_auftraege", "medien_mandant", "video_hf_clips", "video_vorschlaege", "video_szenen", "video_werke",
    "chat_bitten", "mandanten",
)
LAEUFT = "Ein Auftrag dieser Marke laeuft gerade - danach erneut versuchen"
NICHT_IN_ARBEIT = "RAISE EXCEPTION 'Bitte ist nicht (mehr) in Arbeit'"

# Name -> Signatur (fuer REVOKE und has_function_privilege)
OEFFENTLICH = {
    "chat_bitte_anlegen": "marketing.chat_bitte_anlegen(text, text, jsonb, text, text, text, text, boolean)",
    "chat_bitte_naechster": "marketing.chat_bitte_naechster(interval)",
    "chat_bitte_weiter": "marketing.chat_bitte_weiter(uuid, interval)",
    "chat_bitte_angelegt": "marketing.chat_bitte_angelegt(uuid, jsonb)",
    "chat_bitte_fertig": "marketing.chat_bitte_fertig(uuid, text, jsonb, boolean)",
    "chat_bitte_zurueck": "marketing.chat_bitte_zurueck(uuid, text)",
    "chat_bitte_stoppen": "marketing.chat_bitte_stoppen(text, uuid)",
    "chat_verlauf": "marketing.chat_verlauf(text, int)",
}
HILFEN = {
    "_chat_bitten_pc_lebt": "marketing._chat_bitten_pc_lebt()",
    "_chat_bitten_nachruecken": "marketing._chat_bitten_nachruecken(text)",
    "_chat_bitten_marke_nachreichen": "marketing._chat_bitten_marke_nachreichen(text)",
    "_chat_bitten_aufraeumen": "marketing._chat_bitten_aufraeumen(text)",
}

FESTE_TEXTE = (
    "Unbekannte oder inaktive Firma",
    "Ohne Nachricht kein Auftrag",
    "Die Nachricht ist zu lang (hoechstens 2000 Zeichen)",
    "Bitte warten, bis eine Antwort da ist",
    "Aus einer Uebergabe wird nicht weiter uebergeben",
    "Diese Runde hat schon uebergeben",
    "Der Assistent läuft am PC und ist gerade aus",
    "Der Assistent ist nicht fertig geworden",
    "Der Marken-Assistent war zu lange beschäftigt – bitte noch einmal senden",
    "Gestoppt, bevor der Assistent begonnen hat",
    "'Gestoppt'",
    "Bitte ist nicht (mehr) in Arbeit",
    "Der Wunsch ließ sich nicht an den Marken-Assistenten weitergeben – bitte auf der Markenseite noch einmal sagen",
)
GIFT_TEXT = FESTE_TEXTE[-1]


def _sql() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _funktionen(s: str) -> dict[str, str]:
    teile = re.split(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+", s)[1:]
    return {re.match(r"marketing\.(\w+)", t).group(1): t.split("$$;", 1)[0] for t in teile}


def test_kopf_transaktion_und_sperrwunsch():
    s = _sql()
    assert s.startswith(KOPF)
    zeilen = _code_zeilen(s)
    assert zeilen[0] == "BEGIN;"
    assert zeilen[1] == "SET LOCAL lock_timeout = '5s';"
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_kein_vermerk_offen_und_loeschfunktion_raeumt_jede_tabelle():
    s = _sql()
    assert "OFFEN:" not in s
    rumpf = _ohne_kommentare(_funktionen(s)[LOESCHEN])
    stellen = {}
    for tabelle in LOESCH_TABELLEN:
        treffer = [m.start() for m in re.finditer(rf"DELETE FROM marketing\.{tabelle}\b", rumpf)]
        assert len(treffer) == 1, tabelle
        stellen[tabelle] = treffer[0]
    assert set(re.findall(r"DELETE FROM marketing\.(\w+)", rumpf)) == set(LOESCH_TABELLEN)
    assert stellen["video_werke"] < stellen["chat_bitten"] < stellen["mandanten"]
    assert "jsonb_build_object('chat_bitten', k)" in rumpf


def test_loeschfunktion_traegt_alles_aus_104_und_sperrt_bei_bitte_in_arbeit():
    rumpf = _ohne_kommentare(_funktionen(_sql())[LOESCHEN])
    assert rumpf.startswith("marketing.pult_mandant_loeschen(p_mandant text, p_bestaetigung text, p_von text)\n"
                            "RETURNS jsonb LANGUAGE plpgsql AS $$")
    assert re.search(r"PERFORM 1 FROM auftrag\.auftraege WHERE mandant = p_mandant AND an = 'marketing'\s+"
                     r"AND stand IN \('offen', 'in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe'\) FOR UPDATE;",
                     rumpf)
    for teil in ("auftraege_geschlossen", "'Marke geloescht'", "h.stand = 'bestellt'",
                 "SELECT * INTO m FROM marketing.mandanten WHERE id = p_mandant FOR UPDATE;"):
        assert teil in rumpf, teil
    # die Bitte in Arbeit ist eine weitere Bedingung derselben Sperre, mit derselben Meldung
    beginn_sperre = rumpf.index("IF EXISTS (SELECT 1 FROM marketing.bild_auftraege")
    sperre = rumpf[beginn_sperre:].split(" THEN\n", 1)[0]
    assert re.search(r"OR EXISTS \(SELECT 1 FROM marketing\.chat_bitten WHERE mandant = p_mandant "
                     r"AND status = 'in_arbeit'\)", sperre)
    assert rumpf.count(LAEUFT) == 1
    # die uebrigen Bedingungen der Sperre aus 104
    assert re.search(r"OR EXISTS \(SELECT 1 FROM marketing\.video_szenen s JOIN marketing\.video_werke w "
                     r"ON w\.auftrag = s\.auftrag\s+WHERE w\.mandant = p_mandant AND s\.vergeben_bis > now\(\)\)", sperre)
    assert re.search(r"OR EXISTS \(SELECT 1 FROM marketing\.video_hf_clips h JOIN marketing\.video_werke w "
                     r"ON w\.auftrag = h\.auftrag\s+WHERE w\.mandant = p_mandant "
                     r"AND \(h\.vergeben_bis > now\(\) OR h\.stand = 'bestellt'\)\)", sperre)
    assert re.search(r"OR EXISTS \(SELECT 1 FROM auftrag\.auftraege WHERE mandant = p_mandant AND an = 'marketing'\s+"
                     r"AND stand = 'in_arbeit' AND vergeben_bis > now\(\)\)$", sperre)
    # Zeilensperren vor der Pruefung: erst das Auftragsbuch (104), direkt danach die offenen Bitten (107)
    auftragsbuch = re.search(r"PERFORM 1 FROM auftrag\.auftraege WHERE[^;]*FOR UPDATE;", rumpf)
    bitten = re.search(r"PERFORM 1 FROM marketing\.chat_bitten WHERE mandant = p_mandant AND status = 'offen' "
                       r"FOR UPDATE;", rumpf)
    assert auftragsbuch and bitten
    assert rumpf[auftragsbuch.end():bitten.start()].strip() == ""
    assert bitten.end() < beginn_sperre
    # Firma zuerst gesperrt (Sperrreihenfolge mandanten -> chat_bitten)
    assert rumpf.index("FROM marketing.mandanten WHERE id = p_mandant FOR UPDATE") < rumpf.index("chat_bitten")
    # Auftragsbuch schliessen vor dem replica-Modus; Nachfolger anderer Firmen verlieren nur den Vorgaenger
    replica = rumpf.index("PERFORM set_config('session_replication_role', 'replica', true);")
    assert beginn_sperre < rumpf.index("UPDATE auftrag.auftraege") < replica
    assert re.search(r"UPDATE marketing\.video_auftraege SET vorgaenger = NULL\s+WHERE vorgaenger IN "
                     r"\(SELECT id FROM marketing\.video_auftraege WHERE mandant = p_mandant\)\s+"
                     r"AND mandant IS DISTINCT FROM p_mandant;", rumpf)
    assert rumpf.index("SET vorgaenger = NULL") < rumpf.index("DELETE FROM marketing.video_auftraege")


FIRMENSPERRE = re.compile(r"FROM marketing\.mandanten\b[^;]*\bFOR (NO KEY )?UPDATE\b")
# Funktionen, die eine Bitte offen machen (anlegen: INSERT als offen; nachruecken: wartet -> offen; aufraeumen:
# abgelaufene Vergabe -> offen). Hilfen, die die Firma sperren und dann offen schreiben, gibt es keine weiteren.
MACHEN_OFFEN = {"chat_bitte_anlegen", "_chat_bitten_nachruecken", "_chat_bitten_aufraeumen"}


def _offen_schreiben(rumpf: str) -> list[int]:
    """Stellen der Anweisungen, die in chat_bitten eine Zeile offen schreiben (INSERT oder UPDATE ... 'offen')."""
    stellen = []
    for m in re.finditer(r"\b(INSERT INTO|UPDATE) marketing\.chat_bitten\b[^;]*;", rumpf):
        anweisung = m.group(0)
        if m.group(1) == "INSERT INTO":
            assert re.search(r"\(\s*[^)]*\bstatus\b", anweisung), "INSERT ohne status faellt auf die Vorgabe 'offen'"
        teil = anweisung.split(" WHERE ", 1)[0] if m.group(1) == "UPDATE" else anweisung
        if "'offen'" in teil:
            stellen.append(m.start())
    return stellen


def test_wer_eine_bitte_offen_macht_sperrt_vorher_die_firma():
    """Grund, warum die Loesch-Funktion wartende Bitten nicht sperren muss: jeder Weg nach offen haelt die Firma."""
    f = {n: _ohne_kommentare(r) for n, r in _funktionen(_sql()).items()}
    gefunden = {n for n, r in f.items() if _offen_schreiben(r)}
    assert gefunden == MACHEN_OFFEN
    for name in MACHEN_OFFEN:
        sperre = FIRMENSPERRE.search(f[name])
        assert sperre, name
        assert all(sperre.end() <= stelle for stelle in _offen_schreiben(f[name])), name
    # anlegen und nachruecken sperren genau die Firma, fuer die sie schreiben
    assert "FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE" in f["chat_bitte_anlegen"]
    assert "FROM marketing.mandanten WHERE id = p_mandant FOR NO KEY UPDATE" in f["_chat_bitten_nachruecken"]
    # aufraeumen sperrt die Firmen genau der Zeilen, deren Vergabe abgelaufen ist (dieselbe Bedingung wie das UPDATE)
    a = f["_chat_bitten_aufraeumen"]
    assert "(status = 'in_arbeit' AND vergeben_bis < now())" in FIRMENSPERRE.search(a).group(0)
    assert re.search(r"WHERE status = 'in_arbeit' AND vergeben_bis < now\(\)\s+AND \(p_mandant IS NULL OR "
                     r"mandant = p_mandant\);", a[FIRMENSPERRE.search(a).end():])
    # die Loesch-Funktion haelt die Firma von Anfang bis Ende (FOR UPDATE, erste Sperre im Rumpf)
    loeschen = f[LOESCHEN]
    assert FIRMENSPERRE.search(loeschen).group(0).endswith("FOR UPDATE")
    assert FIRMENSPERRE.search(loeschen).start() < loeschen.index("PERFORM 1 FROM auftrag.auftraege")


def test_nachreichen_ein_fehler_haelt_nur_die_eine_bitte_auf():
    """Giftpille: ein unerwarteter Fehler beim Weiterreichen an die Marke darf naechster nicht abbrechen."""
    r = _ohne_kommentare(_funktionen(_sql())["_chat_bitten_marke_nachreichen"])
    block = r.split("v_auftrag := marketing.pult_marke_anlegen(", 1)[1].split("    END;\n", 1)[0]
    zweige = re.split(r"\b(?:EXCEPTION\s+)?WHEN\s+(\w+)\s+THEN\b", block)
    # [Aufruf, 'raise_exception', Rumpf, 'OTHERS', Rumpf]: erst die Ablehnung der Marke, dann alles andere
    assert [z.lower() for z in zweige[1::2]] == ["raise_exception", "others"]
    ablehnung, andere = zweige[2], zweige[4]
    # Ablehnung unveraendert: der Grund der Marke wird die Antwort
    assert "antwort = left(SQLERRM, 4000)" in ablehnung and "CONTINUE;" in ablehnung
    # alles andere: fester Satz, kein SQLERRM, nur der SQLSTATE ins Protokoll, weiter mit der naechsten Firma
    assert "SQLERRM" not in andere
    assert f"antwort = '{GIFT_TEXT}'" in andere
    assert re.search(r"RAISE WARNING '[^']*%[^']*', SQLSTATE;", andere)
    assert re.search(r"SET status = 'fehler',", andere) and "WHERE id = v_id;" in andere
    assert andere.rstrip().endswith("CONTINUE;")
    assert "fertig_am" not in andere    # fertig_am setzen nur fertig und zurueck (Lebenszeichen des PCs)
    # sonst schluckt die Datei nirgends Fehler
    assert len(re.findall(r"\bWHEN\s+OTHERS\b", _ohne_kommentare(_sql()))) == 1


def test_fertig_und_zurueck_werfen_bei_fehlender_zeile():
    f = _funktionen(_sql())
    fertig = _ohne_kommentare(f["chat_bitte_fertig"])
    sperre = "SELECT * INTO b FROM marketing.chat_bitten WHERE id = p_bitte FOR UPDATE;"
    # die Pruefung steht unmittelbar nach der Sperre der Zeile (dazwischen nur Leerraum/Kommentar)
    nach = fertig.split(sperre, 1)[1].lstrip()
    assert nach.startswith(f"IF NOT FOUND OR b.status IS DISTINCT FROM 'in_arbeit' THEN {NICHT_IN_ARBEIT}; END IF;")
    zurueck = _ohne_kommentare(f["chat_bitte_zurueck"])
    nach = zurueck.split(sperre, 1)[1].lstrip()
    assert nach.startswith(f"IF NOT FOUND THEN {NICHT_IN_ARBEIT}; END IF;")
    nach = nach.split("END IF;", 1)[1].lstrip()
    assert nach.startswith("IF b.status IS DISTINCT FROM 'in_arbeit' THEN RETURN b.status; END IF;")
    assert "b.status <> " not in fertig and "b.status <> " not in zurueck


def test_idempotent_ohne_drop_grant_security_definer():
    s = _sql()
    code = _ohne_kommentare(s)
    assert not re.search(r"\bDROP\b", code, flags=re.IGNORECASE)
    assert not re.search(r"\bGRANT\b", code, flags=re.IGNORECASE)
    assert not re.search(r"SECURITY\s+DEFINER", code, flags=re.IGNORECASE)
    assert not re.search(r"CREATE\s+FUNCTION", code, flags=re.IGNORECASE)
    assert not re.search(r"CREATE\s+TABLE\s+(?!IF\s+NOT\s+EXISTS)", code, flags=re.IGNORECASE)
    assert not re.search(r"CREATE\s+(UNIQUE\s+)?INDEX\s+(?!IF\s+NOT\s+EXISTS)", code, flags=re.IGNORECASE)
    assert "CREATE TABLE IF NOT EXISTS marketing.chat_bitten" in code


def test_tabelle_spalten_und_regeln():
    s = _sql()
    tabelle = s.split("CREATE TABLE IF NOT EXISTS marketing.chat_bitten", 1)[1].split(");", 1)[0]
    for spalte in ("id", "mandant", "bereich", "bezug", "quelle", "eltern", "ziel", "weitergereicht", "fremdtext",
                   "nachricht", "anhaenge", "status", "antwort", "hinweise", "angelegt", "bestellung", "stopp",
                   "versuche", "vergeben_bis", "bereit_am", "erstellt_am", "geaendert_am", "fertig_am"):
        assert re.search(rf"^\s*{spalte}\s", tabelle, flags=re.MULTILINE), spalte
    assert "REFERENCES marketing.mandanten(id)" in tabelle
    for regel in ("bereich ~ '^[a-z][a-z0-9_]{0,30}$'", "quelle IN ('leiste','sprache','uebergabe')",
                  "ziel IN ('','marke')", "status IN ('wartet','offen','in_arbeit','fertig','fehler')",
                  "length(nachricht) BETWEEN 1 AND 2000",
                  "jsonb_typeof(bezug) = 'object' AND octet_length(bezug::text) <= 2048",
                  "length(eltern) <= 80", "length(weitergereicht) <= 80"):
        assert regel in tabelle, regel
    assert re.search(r"ON marketing\.chat_bitten \(mandant, erstellt_am\)", s)
    assert re.search(r"ON marketing\.chat_bitten \(status, erstellt_am\)", s)


def test_definierte_funktionen_sind_genau_die_dreizehn():
    s = _sql()
    f = _funktionen(s)
    assert set(f) == set(OEFFENTLICH) | set(HILFEN) | {LOESCHEN}
    assert len(re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION", s)) == 13
    assert list(f)[-1] == LOESCHEN
    # die Loesch-Funktion ist der letzte Block vor COMMIT (die Rechte der zwoelf stehen davor)
    assert _code_zeilen(s.split(f[LOESCHEN], 1)[1]) == ["$$;", "COMMIT;"]


def test_revoke_public_fuer_jede_neue_funktion_loeschen_wie_104():
    s = _sql()
    for sig in (*OEFFENTLICH.values(), *HILFEN.values()):
        assert f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;" in s, sig
    assert len(re.findall(r"^REVOKE ALL ON FUNCTION ", s, flags=re.MULTILINE)) == 12
    # 104 (wie 094): kein REVOKE, kein GRANT, kein SECURITY DEFINER fuer die Loesch-Funktion
    code = _ohne_kommentare(s)
    assert not re.search(r"(REVOKE|GRANT)[^;]*pult_mandant_loeschen", code, flags=re.IGNORECASE)


def test_naechster_nimmt_mit_skip_locked_und_raeumt_nicht_auf():
    f = _funktionen(_sql())
    assert re.search(r"FOR UPDATE(\s+OF\s+\w+)?\s+SKIP LOCKED", f["chat_bitte_naechster"])
    assert "_chat_bitten_aufraeumen" not in f["chat_bitte_naechster"]
    assert "chat_verlauf" not in f["chat_bitte_naechster"]
    assert "marketing._chat_bitten_marke_nachreichen(NULL)" in f["chat_bitte_naechster"]
    assert "marketing._chat_bitten_aufraeumen(p_mandant)" in f["chat_bitte_anlegen"]
    assert "marketing._chat_bitten_aufraeumen(p_mandant)" in f["chat_verlauf"]


def test_verlauf_raeumt_alle_drei_quellen_auf():
    v = _funktionen(_sql())["chat_verlauf"]
    assert "marketing._marke_aufraeumen(p_mandant)" in v
    assert "marketing.pult_chat_aufraeumen(" in v
    for quelle in ("marketing.marken_auftraege", "marketing.chat_auftraege", "marketing.chat_bitten"):
        assert quelle in v, quelle
    for kennung in ("'marke:'", "'newsletter:'", "'bitte:'"):
        assert kennung in v, kennung


def test_anlegen_sperrt_zuerst_die_firma():
    a = _funktionen(_sql())["chat_bitte_anlegen"]
    sperre = a.index("FROM marketing.mandanten WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE")
    assert sperre < a.index("_chat_bitten_aufraeumen") < a.index("INSERT INTO marketing.chat_bitten")


def test_feste_texte_woertlich():
    s = _sql()
    for text in FESTE_TEXTE:
        assert text in s, text


def test_verify_107_inhalt():
    v = VERIFY.read_text(encoding="utf-8")
    assert not re.search(r"^[ \t]*(BEGIN|COMMIT|ROLLBACK)[ \t]*;[ \t]*$", v, flags=re.IGNORECASE | re.MULTILINE)
    assert v.count("DO $$") == v.count("END $$;") >= 1
    for n in range(1, 11):
        assert f"107.{n}:" in v, n
    assert "pult_mandant_loeschen('probe_107', 'probe_107', 'verify_107')" in v
    assert "RAISE NOTICE 'verify_107 ok'" in v
    assert "probe_107" in v and "probe_107b" in v
    assert "has_function_privilege('public'" in v
    for sig in OEFFENTLICH.values():
        assert sig in v, sig
    assert "password" not in v.lower()


def test_rechte_ohne_vorgabe_rechte_und_ohne_weitere_rollen():
    # Die echte Datenbank hat fuer das Schema marketing keine Vorgabe-Rechte; die Aufrufer laufen als Besitzer.
    # 107 vergibt darum keine Rechte und aendert keine Vorgaben; verify_107 verlangt nichts fuer eine andere Rolle.
    code = _ohne_kommentare(_sql())
    assert not re.search(r"\bGRANT\b", code, flags=re.IGNORECASE)
    assert not re.search(r"ALTER\s+DEFAULT\s+PRIVILEGES", code, flags=re.IGNORECASE)
    v = VERIFY.read_text(encoding="utf-8")
    vcode = _ohne_kommentare(v)
    for rolle in ("service_role", "anon", "authenticated", "supabase_admin", "sales_app"):
        assert not re.search(rf"\b{rolle}\b", vcode), rolle
    assert not re.search(r"\bSET\s+(LOCAL\s+)?ROLE\b|\bGRANT\b|ALTER\s+DEFAULT\s+PRIVILEGES", vcode, flags=re.IGNORECASE)
    # has_function_privilege nur fuer PUBLIC, und zwar fuer alle zwoelf neuen Funktionen
    assert set(re.findall(r"has_function_privilege\(\s*'([^']*)'", vcode)) == {"public"}
    abschnitt = v.split("-- 107.9 Rechte", 1)[1].split("-- 107.10", 1)[0]
    for sig in (*OEFFENTLICH.values(), *HILFEN.values()):
        assert sig in abschnitt, sig
    assert "has_function_privilege('public', s, 'EXECUTE') IS NOT FALSE" in abschnitt
    assert "p.prosecdef" in abschnitt
