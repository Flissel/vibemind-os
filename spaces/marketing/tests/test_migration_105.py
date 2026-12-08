"""Statische Pruefung der Migration 105 (Reels und Podcast-Folgen endgueltig loeschen) und ihrer Verifikation.

Kein Datenbankzugriff: Der echte Lauf ist die Probe (105 + verify_105 in ROLLBACK).
"""
from __future__ import annotations

import re
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "db"
MIGRATION = DB / "105_reels_folgen_loeschen.sql"
VERIFY = DB / "verify_105.sql"

FUNKTIONEN = {
    "marketing.video_loeschen": "marketing.video_loeschen(uuid, text)",
    "marketing.ton_loeschen": "marketing.ton_loeschen(uuid, text)",
    "marketing.video_loeschen_fehlgeschlagene": "marketing.video_loeschen_fehlgeschlagene(text)",
    "marketing.ton_loeschen_fehlgeschlagene": "marketing.ton_loeschen_fehlgeschlagene(text)",
    "marketing.medien_zuordnung_loeschen": "marketing.medien_zuordnung_loeschen(text, text[])",
}
RUECKGABE = {name: "jsonb" for name in FUNKTIONEN} | {"marketing.medien_zuordnung_loeschen": "integer"}
GRUENDE = ("unbekannt", "laeuft", "neubau", "auftrag")


def _sql() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _funktionen(s: str) -> dict[str, str]:
    teile = re.split(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+", s)[1:]
    return {re.match(r"(marketing\.\w+)", t).group(1): t for t in teile}


def test_kopf_transaktion_und_sperrwunsch():
    s = _sql()
    assert s.startswith("-- RUNBOOK: nach 102. Idempotent, eine Transaktion. Danach verify_105 (in ROLLBACK).")
    zeilen = _code_zeilen(s)
    assert zeilen[0] == "BEGIN;"
    assert zeilen[1] == "SET LOCAL lock_timeout = '5s';"
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1
    assert max(len(z) for z in s.splitlines()) <= 120


def test_ohne_drop_grant_definer_und_tabellenaenderung():
    s = "\n".join(_code_zeilen(_sql()))  # der Kopfkommentar darf die Verbote nennen
    assert not re.search(r"\bDROP\b", s, flags=re.IGNORECASE)
    assert not re.search(r"\bGRANT\b", s, flags=re.IGNORECASE)
    assert "SECURITY DEFINER" not in s.upper()
    assert not re.search(r"\b(ALTER|CREATE)\s+TABLE\b", s, flags=re.IGNORECASE)
    assert not re.search(r"CREATE\s+FUNCTION", s, flags=re.IGNORECASE)


def test_genau_die_fuenf_funktionen_in_plpgsql():
    s = _sql()
    f = _funktionen(s)
    assert set(f) == set(FUNKTIONEN)
    assert len(re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION", s)) == 5
    for name, teil in f.items():
        kopf = teil.split("AS $$", 1)[0]
        assert "LANGUAGE plpgsql" in kopf, name
        assert re.search(rf"RETURNS\s+{RUECKGABE[name]}\b", kopf), name


def test_zuordnung_nur_ueber_eigene_funktion_und_eigenen_mandanten():
    # Keine Zeile in medien_mandant heisst "Gemeinsam" (fuer alle Firmen sichtbar): die Loeschfunktionen
    # duerfen die Zuordnung nicht anfassen, nur medien_zuordnung_loeschen, und nur fuer den eigenen Mandanten.
    s = _sql()
    f = _funktionen(s)
    code = "\n".join(_code_zeilen(s))
    deletes = re.findall(r"DELETE\s+FROM\s+marketing\.medien_mandant\b[^;]*;", code)
    assert len(deletes) == 1, deletes
    assert "mandant = p_mandant" in deletes[0]
    assert "dateiname = ANY(p_namen)" in deletes[0]
    for name in ("marketing.video_loeschen", "marketing.ton_loeschen",
                 "marketing.video_loeschen_fehlgeschlagene", "marketing.ton_loeschen_fehlgeschlagene"):
        assert "medien_mandant" not in f[name], name
    z = f["marketing.medien_zuordnung_loeschen"]
    assert "DELETE FROM marketing.medien_mandant" in z
    assert "GET DIAGNOSTICS" in z and "ROW_COUNT" in z
    assert "cardinality(p_namen)" in z
    assert "audit_log" not in z


def test_signaturen():
    s = _sql()
    assert "marketing.video_loeschen(p_id uuid, p_mandant text)" in s
    assert "marketing.ton_loeschen(p_id uuid, p_mandant text)" in s
    assert "marketing.video_loeschen_fehlgeschlagene(p_mandant text)" in s
    assert "marketing.ton_loeschen_fehlgeschlagene(p_mandant text)" in s
    assert "marketing.medien_zuordnung_loeschen(p_mandant text, p_namen text[])" in s


def test_revoke_public_fuer_jede_funktion():
    s = _sql()
    for sig in FUNKTIONEN.values():
        assert f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;" in s, sig


def test_gruende_kommen_vor():
    s = _sql()
    for grund in GRUENDE:
        assert f"'{grund}'" in s, grund


def test_video_regeln():
    v = _funktionen(_sql())["marketing.video_loeschen"]
    assert "FOR UPDATE" in v
    assert "mandant = p_mandant" in v
    assert "status NOT IN ('fertig', 'fehler', 'abgebrochen')" in v
    assert "vorgaenger = " in v
    # Auftragsbuch: als Text vergleichen, nicht casten
    assert "ergebnis->>'video' = " in v and "::text" in v
    assert "::uuid" not in v
    assert "stand IN ('offen', 'in_arbeit')" in v
    assert "stand IN ('erzeugt', 'wartet_freigabe', 'fertig')" in v
    assert "marketing.versandauftraege" in v and "status IN ('offen', 'angenommen')" in v
    assert "medien_mandant" not in v
    assert "INSERT INTO marketing.audit_log (actor, action, target_table, target_id, payload)" in v
    assert "'video_geloescht'" in v and "'marketing.video_auftraege'" in v and "'pult'" in v
    assert "DELETE FROM marketing.video_auftraege WHERE id = " in v
    assert "titel" not in v


def test_ton_regeln():
    t = _funktionen(_sql())["marketing.ton_loeschen"]
    assert "FOR UPDATE" in t
    assert "'neubau'" not in t and "'auftrag'" not in t and "auftrag.auftraege" not in t
    assert "marketing.versandauftraege" in t
    assert "'ton_geloescht'" in t and "'marketing.ton_auftraege'" in t
    assert "DELETE FROM marketing.ton_auftraege WHERE id = " in t
    assert "titel" not in t


def test_sammelfunktionen():
    f = _funktionen(_sql())
    v = f["marketing.video_loeschen_fehlgeschlagene"]
    assert "status IN ('fehler', 'abgebrochen')" in v and "NOT archiviert" in v
    assert "ORDER BY erstellt_am" in v and "marketing.video_loeschen(" in v
    assert "'anzahl'" in v and "'eintraege'" in v
    t = f["marketing.ton_loeschen_fehlgeschlagene"]
    assert "status IN ('fehler', 'abgebrochen')" in t and "archiviert" not in t
    assert "ORDER BY erstellt_am" in t and "marketing.ton_loeschen(" in t
    assert "'anzahl'" in t and "'eintraege'" in t


def test_rueckgabe_schluessel():
    s = _sql()
    for schluessel in ("'ok'", "'grund'", "'dateien'", "'sales_behaelt'", "'anzahl'", "'eintraege'"):
        assert schluessel in s, schluessel


def test_verify_105_inhalt():
    v = VERIFY.read_text(encoding="utf-8")
    assert v.startswith("-- verify_105")
    assert "nie gegen die echte Datenbank" in v
    assert not re.search(r"^[ \t]*(BEGIN|COMMIT|ROLLBACK)[ \t]*;[ \t]*$", v, flags=re.IGNORECASE | re.MULTILINE)
    assert v.count("DO $$") == v.count("END $$;")
    for n in range(1, 11):
        assert f"105.{n}:" in v, n
    assert "marketing.medien_zuordnung_loeschen(text,text[])" in v
    assert max(len(z) for z in v.splitlines()) <= 120
    assert "'p105a'" in v and "'p105b'" in v
    for rolle in ("anon", "authenticated", "sales_app"):
        assert f"'{rolle}'" in v, rolle
    assert v.rstrip().endswith("SELECT 'verify_105 ok' AS ergebnis;")
