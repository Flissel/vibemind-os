"""Statische Pruefung der Migration 103 (Faden Allgemein des Marketing-Assistenten, CM1) und ihrer Verifikation.

Kein Datenbankzugriff: Der echte Lauf ist die migration_probe (103 + verify_091 + verify_103 in ROLLBACK).

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Ein Marken-Faden, der Allgemein-Runden holt; eine offene Allgemein-Runde, die bei ausgeschaltetem PC nie ablaeuft;
eine Abschrift von _marke_aufraeumen oder pult_marke_naechster, die sich ausser in der Art allgemein von 066/091
unterscheidet; SECURITY DEFINER; eine Migration ohne Transaktion.
"""
import re
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "db"
MIGRATION = DB / "103_marke_allgemein.sql"
VERIFY = DB / "verify_103.sql"


def _sql(pfad: Path = MIGRATION) -> str:
    return pfad.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _funktion(s: str, name: str) -> str:
    teile = re.split(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+", s)[1:]
    treffer = [t for t in teile if t.startswith(f"marketing.{name}(")]
    assert len(treffer) == 1, name
    return treffer[0].split("END $$;", 1)[0]


def _normal(s: str) -> str:
    """Ohne Kommentare und Leerraum-Unterschiede."""
    return " ".join(" ".join(_code_zeilen(s)).split())


def test_kopf_und_transaktion():
    s = _sql()
    assert s.startswith("-- RUNBOOK: nach 101")
    zeilen = _code_zeilen(s)
    assert zeilen[0] == "BEGIN;" and zeilen[1] == "SET LOCAL lock_timeout = '5s';" and zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1
    assert "SECURITY DEFINER" not in "\n".join(zeilen) and "GRANT" not in "\n".join(zeilen)


def test_art_allgemein_im_check():
    assert ("CHECK (art IN ('chat','uebernehmen','bearbeitung','wissen','allgemein'))" in _sql())


def test_aufraeumen_woertlich_aus_066_bis_auf_allgemein():
    neu = _normal(_funktion(_sql(), "_marke_aufraeumen"))
    alt = _normal(_funktion(_sql(DB / "066_marke_exakt.sql"), "_marke_aufraeumen"))
    assert neu.count("('chat','bearbeitung','allgemein')") == 2
    assert neu.replace("('chat','bearbeitung','allgemein')", "('chat','bearbeitung')") == alt


def test_naechster_aus_091_mit_filter_und_eigenem_verlauf():
    neu = _normal(_funktion(_sql(), "pult_marke_naechster"))
    alt = _normal(_funktion(_sql(DB / "091_marke_pflichtteil_vorschlag.sql"), "pult_marke_naechster"))
    assert "THEN m.art NOT IN ('wissen','allgemein') ELSE m.art = ANY (p_arten)" in neu
    assert "x NOT IN ('chat','uebernehmen','bearbeitung','wissen','allgemein')" in neu
    assert "(CASE WHEN a.art = 'allgemein' THEN art = 'allgemein' ELSE art IN ('chat','bearbeitung') END)" in neu
    # Rueckgabe, Vergabe und Vorschlags-Teil unveraendert
    for teil in ("RETURN jsonb_build_object('id', a.id, 'art', a.art, 'mandant', a.mandant, 'firma', v_firma,",
                 "SET status = 'in_arbeit', versuche = versuche + 1, vergeben_bis = now() + p_frist",
                 "ELSIF a.art IN ('chat','bearbeitung') THEN"):
        assert teil in neu and teil in alt


def test_anlegen_nur_aktive_firma_und_ein_platz():
    f = _normal(_funktion(_sql(), "pult_marke_allgemein_anlegen"))
    assert "WHERE id = p_mandant AND aktiv FOR NO KEY UPDATE" in f and "einrichtung" not in f
    assert "AND art <> 'wissen') THEN RAISE EXCEPTION 'Der Assistent arbeitet gerade'" in f
    assert "VALUES (p_mandant, 'allgemein', btrim(p_nachricht)" in f
    assert "PERFORM marketing._marke_aufraeumen(p_mandant);" in f


def test_verify_deckt_die_faelle_und_nutzt_nur_probe_firmen():
    v = _sql(VERIFY)
    for fall in ("(a)", "(b)", "(c)", "(d)", "(e)"):
        assert f"verify_103: {fall}" in v or f"-- {fall}" in v, fall
    firmen = set(re.findall(r"'(probe_103_[a-z]+)'", v))
    assert firmen == {"probe_103_a", "probe_103_aus", "probe_103_c", "probe_103_d"}
    assert "COMMIT" not in v and "BEGIN;" not in v      # migration_probe haelt die Transaktion
