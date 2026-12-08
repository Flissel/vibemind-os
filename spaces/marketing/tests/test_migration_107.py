"""Statische Pruefung der Migration 107 (Verlaufsbuch und Warteschlange des gemeinsamen Chats) und ihrer Verifikation.

Kein Datenbankzugriff: Der echte Lauf ist die Probe gegen eine Wegwerf-Datenbank (107 + verify_107 in ROLLBACK).
"""
from __future__ import annotations

import re
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "db"
MIGRATION = DB / "107_chat_bitten.sql"
VERIFY = DB / "verify_107.sql"

KOPF = "-- RUNBOOK: nach 104 (Reihenfolge 104, 107, 108). Idempotent, eine Transaktion. Danach verify_107 (in ROLLBACK)."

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
)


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


def test_vermerk_offen_und_keine_loeschfunktion():
    s = _sql()
    assert "-- OFFEN: pult_mandant_loeschen" in s
    assert "pult_mandant_loeschen" not in _ohne_kommentare(s)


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


def test_definierte_funktionen_sind_genau_die_zwoelf():
    s = _sql()
    assert set(_funktionen(s)) == set(OEFFENTLICH) | set(HILFEN)
    assert len(re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION", s)) == 12


def test_revoke_public_fuer_jede_funktion():
    s = _sql()
    for sig in (*OEFFENTLICH.values(), *HILFEN.values()):
        assert f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;" in s, sig
    assert len(re.findall(r"^REVOKE ALL ON FUNCTION ", s, flags=re.MULTILINE)) == 12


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
    for n in range(1, 10):
        assert f"107.{n}:" in v, n
    assert "RAISE NOTICE 'verify_107 ok'" in v
    assert "probe_107" in v and "probe_107b" in v
    assert "has_function_privilege('public'" in v
    for sig in OEFFENTLICH.values():
        assert sig in v, sig
    assert "password" not in v.lower()
