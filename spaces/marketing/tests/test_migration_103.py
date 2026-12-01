"""Statische Pruefung der Migration 103 (Auftraege-Tafel, Projekte von Hand) und ihrer Verifikation.

Kein Datenbankzugriff: Der echte Lauf ist die migration_probe (103 + verify_103 in ROLLBACK).
"""
import re
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "db"
MIGRATION = DB / "103_auftragsbuch_tafel_projekte.sql"
VERIFY = DB / "verify_103.sql"

FREIGEGEBEN = {
    "auftrag.tafel": "auftrag.tafel(int)",
    "auftrag.k1_tafel": "auftrag.k1_tafel(int)",
    "auftrag.hand_projekt_anlegen": "auftrag.hand_projekt_anlegen(text, text, text, text, date, text)",
    "auftrag.hand_aufgabe_anlegen": "auftrag.hand_aufgabe_anlegen(uuid, text, text, date)",
    "auftrag.hand_stand": "auftrag.hand_stand(uuid, text, text)",
}
INTERN = {
    "auftrag._hand_grenze": "auftrag._hand_grenze()",
    "auftrag._hand_frist": "auftrag._hand_frist(date)",
}

# Diese Texte liest der Dienst (spaces/auftragsbuch/tafel.py) und gibt sie wortgleich weiter.
FESTE_TEXTE = (
    "Auftrag braucht Laden und Mandant",
    "Titel fehlt oder ist laenger als 120 Zeichen",
    "Ziel ist laenger als 1000 Zeichen",
    "Kontakt ist laenger als 200 Zeichen",
    "Frist ausserhalb heute bis 365 Tage",
    "Unbekannter Bereich",
    "Unbekanntes oder abgeschlossenes Projekt",
    "Tiefe ueberschritten: Folgeauftraege gehen hoechstens zwei Ebenen tief",
    "Tagesgrenze erreicht: hoechstens 50 Auftraege von Hand pro Tag",
)


def _sql() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _funktionen(s: str) -> dict[str, str]:
    teile = re.split(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+", s)[1:]
    return {re.match(r"(auftrag\.\w+)", t).group(1): t.split("$$;")[0] for t in teile}


def test_kopf_transaktion_und_sperrwunsch():
    s = _sql()
    assert s.startswith("-- RUNBOOK: nach 101. Idempotent, eine Transaktion. Danach verify_103 (in ROLLBACK).")
    zeilen = _code_zeilen(s)
    assert zeilen[0] == "BEGIN;"
    assert zeilen[1] == "SET LOCAL lock_timeout = '5s';"
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_idempotent_ohne_drop_und_ohne_passwort():
    s = _sql()
    assert not re.search(r"\bDROP\s+(FUNCTION|TABLE|ROLE|SCHEMA|COLUMN|INDEX)\b", s, flags=re.IGNORECASE)
    assert not re.search(r"CREATE\s+FUNCTION", s, flags=re.IGNORECASE)
    assert "ADD COLUMN IF NOT EXISTS projekt jsonb;" in s
    assert "ADD COLUMN IF NOT EXISTS lead_ref text;" in s
    assert "CREATE ROLE auftraege_tafel NOLOGIN;" in s
    assert "NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'auftraege_tafel')" in s
    assert "password" not in s.lower() and "LOGIN PASSWORD" not in s
    # Jede neue CHECK-Regel wird vorher entfernt (erneuter Lauf scheitert nicht).
    for name in re.findall(r"ADD CONSTRAINT (\w+)", s):
        assert f"DROP CONSTRAINT IF EXISTS {name};" in s


def test_keine_zweite_auftragstabelle():
    s = _sql()
    assert not re.search(r"CREATE\s+TABLE", s, flags=re.IGNORECASE)


def test_definierte_funktionen_sind_genau_die_erwarteten():
    assert set(_funktionen(_sql())) == set(FREIGEGEBEN) | set(INTERN)


def test_jede_funktion_security_definer_mit_festem_search_path():
    for name, teil in _funktionen(_sql()).items():
        assert "SECURITY DEFINER" in teil, name
        assert "SET search_path = auftrag, pg_temp" in teil, name


def test_rechte_nur_fuer_die_tafel_rolle():
    s = _sql()
    for sig in (*FREIGEGEBEN.values(), *INTERN.values()):
        assert f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;" in s, sig
    for sig in FREIGEGEBEN.values():
        assert f"GRANT EXECUTE ON FUNCTION {sig} TO auftraege_tafel;" in s, sig
    for sig in INTERN.values():
        assert f"GRANT EXECUTE ON FUNCTION {sig}" not in s, sig
    grants = re.findall(r"GRANT EXECUTE ON FUNCTION [^;]+ TO (\w+);", s)
    assert set(grants) == {"auftraege_tafel"}
    assert "GRANT USAGE ON SCHEMA auftrag TO auftraege_tafel;" in s
    assert not re.search(r"GRANT\s+(SELECT|INSERT|UPDATE|DELETE|ALL)\b[^;]*\bON\s+(TABLE\s+)?auftrag\.auftraege", s)


def test_hand_nur_paarweise_und_nur_eigene_arten():
    s = _sql()
    assert "CHECK ((von = 'hand') = (an = 'hand'))" in s
    assert "OR (von = 'hand' AND an = 'hand' AND art IN ('projekt', 'aufgabe'))" in s
    assert "art IN ('reel', 'video') OR von = 'brain'" in s  # Bestand aus 100 bleibt


def test_hand_stand_nur_zeilen_von_hand_und_ohne_freigabe():
    teil = _funktionen(_sql())["auftrag.hand_stand"]
    assert "WHERE id = p_id AND von = 'hand' AND stand = p_von_stand" in teil
    assert "wartet_freigabe" not in teil and "erzeugt" not in teil
    uebergaenge = set(re.findall(r"\('(\w+)', '(\w+)'\)", teil))
    assert uebergaenge == {("offen", "in_arbeit"), ("offen", "fertig"), ("offen", "abgebrochen"),
                           ("in_arbeit", "offen"), ("in_arbeit", "fertig"), ("in_arbeit", "abgebrochen")}


def test_tafel_ohne_lease_felder_und_begrenzt():
    f = _funktionen(_sql())
    assert "- 'vergeben_bis' - 'gemeldet_stand' - 'erinnert_am'" in f["auftrag.tafel"]
    assert "LIMIT 500" in f["auftrag.tafel"]
    k1 = f["auftrag.k1_tafel"]
    assert "LIMIT 300" in k1
    for feld in ("plan_rest", "uebergabe", "antwortkanal", "pruefung"):
        assert feld not in k1, feld


def test_feste_texte_stehen_in_der_migration():
    s = _sql()
    for text in FESTE_TEXTE:
        assert f"'{text}'" in s, text


def test_feste_texte_im_gleichstand_mit_dem_dienst():
    from spaces.auftragsbuch.tafel import ABLEHNUNGSTEXTE
    assert set(ABLEHNUNGSTEXTE) == set(FESTE_TEXTE)


def test_verify_nur_in_der_probe_und_deckt_alles_ab():
    v = VERIFY.read_text(encoding="utf-8")
    assert v.startswith("-- verify_103:")
    assert "LAEUFT NUR in der zurueckgerollten migration_probe" in v
    assert "COMMIT" not in v
    for name in ("tafel", "k1_tafel", "hand_projekt_anlegen", "hand_aufgabe_anlegen", "hand_stand"):
        assert f"auftrag.{name}(" in v, name
    assert "'probe-103'" in v
