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
    "marketing.video_bleibt_bei_sales": "marketing.video_bleibt_bei_sales(uuid, text)",
    "marketing.video_sales_behaelt": "marketing.video_sales_behaelt(text)",
}
LOESCHFUNKTIONEN = ("marketing.video_loeschen", "marketing.ton_loeschen", "marketing.video_loeschen_fehlgeschlagene",
                    "marketing.ton_loeschen_fehlgeschlagene")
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


def test_genau_die_sechs_funktionen():
    s = _sql()
    f = _funktionen(s)
    assert set(f) == set(FUNKTIONEN)
    assert len(re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION", s)) == 6
    # die vier Loeschfunktionen schreiben (plpgsql, jsonb)
    for name in LOESCHFUNKTIONEN:
        kopf = f[name].split("AS $$", 1)[0]
        assert "LANGUAGE plpgsql" in kopf, name
        assert re.search(r"RETURNS\s+jsonb\b", kopf), name
        assert "STABLE" not in kopf, name


def test_lesende_funktionen_fuer_die_rueckfrage():
    s = _sql()
    kopfkommentar = s.split("BEGIN;", 1)[0]
    assert "video_bleibt_bei_sales" in kopfkommentar and "video_sales_behaelt" in kopfkommentar
    f = _funktionen(s)
    h = f["marketing.video_bleibt_bei_sales"]
    kopf = h.split("AS $$", 1)[0]
    assert h.startswith("marketing.video_bleibt_bei_sales(p_id uuid, p_datei text)")
    assert re.search(r"RETURNS\s+boolean\b", kopf) and "STABLE" in kopf
    # genau die Regel fuer sales_behaelt: Auftragsbuch erzeugt/wartet_freigabe/fertig oder Versand offen/angenommen
    assert "auftrag.auftraege" in h and "ergebnis->>'video' = p_id::text" in h
    assert "stand IN ('erzeugt', 'wartet_freigabe', 'fertig')" in h
    assert "p_datei IS NOT NULL" in h and "medien_datei = p_datei" in h
    assert "marketing.versandauftraege" in h and "status IN ('offen', 'angenommen')" in h
    assert "::uuid" not in h and "DELETE" not in h.upper() and "INSERT" not in h.upper()
    lst = f["marketing.video_sales_behaelt"]
    kopf = lst.split("AS $$", 1)[0]
    assert lst.startswith("marketing.video_sales_behaelt(p_mandant text)")
    assert re.search(r"RETURNS\s+jsonb\b", kopf) and "STABLE" in kopf
    assert "mandant = p_mandant" in lst and "status IN ('fertig', 'fehler', 'abgebrochen')" in lst
    assert "archiviert" not in lst                       # archiviert oder nicht: beide zaehlen
    assert "marketing.video_bleibt_bei_sales(" in lst and "'[]'::jsonb" in lst
    assert "DELETE" not in lst.upper() and "INSERT" not in lst.upper()


def test_zuordnung_bleibt_immer():
    # Keine Zeile in medien_mandant heisst "fuer alle Firmen sichtbar", und eine zweite API-Instanz auf einem
    # anderen Rechner kann noch eine Kopie haben: beim Loeschen geht die Zuordnung nie weg (nur mit der Firma, 094).
    s = _sql()
    code = "\n".join(_code_zeilen(s))
    assert not re.search(r"DELETE\s+FROM\s+marketing\.medien_mandant\b", code, flags=re.IGNORECASE)
    assert "medien_zuordnung_loeschen" not in code
    for name, teil in _funktionen(s).items():
        assert "medien_mandant" not in teil, name


def test_signaturen():
    s = _sql()
    assert "marketing.video_loeschen(p_id uuid, p_mandant text)" in s
    assert "marketing.ton_loeschen(p_id uuid, p_mandant text)" in s
    assert "marketing.video_loeschen_fehlgeschlagene(p_mandant text)" in s
    assert "marketing.ton_loeschen_fehlgeschlagene(p_mandant text)" in s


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
    # die Regel fuer sales_behaelt steht nur im Helfer (an genau einer Stelle)
    assert "behaelt := marketing.video_bleibt_bei_sales(a.id, a.datei);" in v
    assert "'erzeugt'" not in v and "marketing.versandauftraege" not in v
    assert "medien_mandant" not in v
    # der Kommentar zum Wettlauf mit dem Neubau nennt beide Ausgaenge
    assert "kann nicht dazwischenkommen" not in v
    assert "'neubau'" in v and "Fremdschluessel" in v and "bestellen.reel_nochmal" in v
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
    assert "105.11:" not in v and "medien_zuordnung_loeschen" not in v
    # 10: die Liste fuer die Rueckfrage deckt sich mit sales_behaelt aus video_loeschen
    zehn = v.split("-- 10:", 1)[1]
    assert "marketing.video_sales_behaelt(" in zehn and "marketing.video_loeschen(" in zehn
    assert "'[]'::jsonb" in zehn and "'abgebrochen'" in zehn and "'p105b'" in zehn
    # alle drei Auftragsbuch-Staende, bei denen Sales die Datei behaelt
    for stand in ("erzeugt", "wartet_freigabe", "fertig"):
        assert f"SET stand = '{stand}'" in zehn, stand
    for f in ("marketing.video_bleibt_bei_sales(uuid,text)", "marketing.video_sales_behaelt(text)"):
        assert f"'{f}'" in v, f
    assert v.index("-- 10:") < v.index("SELECT 'verify_105 ok'")
    # nach jedem erfolgreichen Loeschen ist die Zuordnung noch da: Video und Ton, mit und ohne sales_behaelt
    for teil in ("105.3: Medien-Zuordnung", "105.4: Medien-Zuordnung", "105.6: Medien-Zuordnung",
                 "105.8: Medien-Zuordnung", "105.8: Versand"):
        assert teil in v, teil
    assert max(len(z) for z in v.splitlines()) <= 120
    assert "'p105a'" in v and "'p105b'" in v
    for rolle in ("anon", "authenticated", "sales_app"):
        assert f"'{rolle}'" in v, rolle
    assert v.rstrip().endswith("SELECT 'verify_105 ok' AS ergebnis;")


def test_verify_105_versandauftrag_nennt_empfaenger():
    # Auf der echten Datenbank ist empfaenger Pflicht OHNE Vorgabe (im Repo, 043: DEFAULT ''): jede Probezeile
    # muss die Spalte selbst fuellen, sonst scheitert verify_105 dort mit "null value in column empfaenger".
    code = "\n".join(_code_zeilen(VERIFY.read_text(encoding="utf-8")))
    einfuegungen = re.findall(r"INSERT\s+INTO\s+marketing\.versandauftraege\b\s*(\([^)]*\))?", code,
                              flags=re.IGNORECASE)
    assert einfuegungen, "keine Probezeile in marketing.versandauftraege gefunden"
    for spalten in einfuegungen:
        assert spalten, "INSERT ohne Spaltenliste"
        assert re.search(r"\bempfaenger\b", spalten), spalten
