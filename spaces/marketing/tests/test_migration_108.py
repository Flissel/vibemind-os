"""Statische Pruefung der Migration 108 (Unterlagen je Marke, Loeschen einer Marke raeumt sie mit) und ihrer
Verifikation.

Kein Datenbankzugriff: Der echte Lauf ist die Probe gegen eine Wegwerf-Datenbank (108 + 108 + verify_108 in ROLLBACK).
"""
from __future__ import annotations

import re
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "db"
MIGRATION = DB / "108_marke_unterlagen.sql"
VORGAENGER = DB / "107_chat_bitten.sql"
VERIFY = DB / "verify_108.sql"

KOPF = "-- RUNBOOK: nach 107 (Reihenfolge 104, 105, 107, 108)."
LOESCHEN = "pult_mandant_loeschen"
LOESCH_KOPF = ("CREATE OR REPLACE FUNCTION marketing.pult_mandant_loeschen(p_mandant text, p_bestaetigung text, "
               "p_von text)\nRETURNS jsonb LANGUAGE plpgsql AS $$")
# Das Einzige, was 108 an der Loesch-Funktion aus 107 aendert: die Unterlagen der Marke gehen vor der Marke mit,
# gezaehlt unter "unterlagen" (ein eigener Block mit Leerzeile danach, wie die Bitten in 107). Alles andere bleibt
# Zeichen fuer Zeichen gleich.
ZUSATZ = ("  -- Unterlagen der Marke (108)\n"
          "  DELETE FROM marketing.marken_unterlagen WHERE mandant = p_mandant;\n"
          "  GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('unterlagen', k);\n"
          "\n")

# Vertrag (db-vertrag-unterlagen.md): Signatur -> Rueckgabe
SIGNATUREN = {
    "pult_unterlage_anlegen": ("marketing.pult_unterlage_anlegen(\n    p_mandant text, p_dateiname text, "
                               "p_anzeigename text, p_art text, p_groesse integer, p_von text)\nRETURNS jsonb"),
    "pult_unterlage_entfernen": "marketing.pult_unterlage_entfernen(p_mandant text, p_id uuid, p_von text)\n"
                                "RETURNS boolean",
    "pult_unterlagen_geben": "marketing.pult_unterlagen_geben(p_mandant text, p_ids uuid[], p_nachricht text)\n"
                             "RETURNS uuid",
}
ABLEHNUNGEN = {
    "pult_unterlage_anlegen": ("Diese Marke gibt es nicht.", "Diese Unterlage lässt sich so nicht ablegen.",
                               "Diese Marke hat schon 50 Unterlagen. Bitte entferne zuerst eine, die du nicht mehr "
                               "brauchst."),
    "pult_unterlage_entfernen": (),
    "pult_unterlagen_geben": ("Wähle eine bis 5 Unterlagen aus.",
                              "Diese Unterlage gibt es bei dieser Marke nicht (mehr)."),
}
CHECKS = {
    "marken_unterlagen_dateiname_check": r"CHECK (dateiname ~ '^unt-[0-9a-f]{32}\.(pdf|docx|pptx|txt|md|png|jpg)$')",
    "marken_unterlagen_art_check": "CHECK (art IN ('pdf','word','folien','text','bild'))",
    "marken_unterlagen_anzeigename_check": r"CHECK (char_length(anzeigename) BETWEEN 1 AND 200 AND anzeigename !~ "
                                           r"'[\x01-\x1f\x7f]')",
    "marken_unterlagen_groesse_check": "CHECK (groesse BETWEEN 1 AND 10485760)",
    "marken_unterlagen_angelegt_von_check": "CHECK (char_length(angelegt_von) BETWEEN 1 AND 200)",
}
# Schluessel der Antwort von pult_mandant_loeschen in 107 (Zaehler je Tabelle, dazu mandant und von)
SCHLUESSEL_107 = (
    "auftraege_geschlossen", "seite_mailfassungen", "inhalt_fassungen", "rueckmeldungen", "bild_auftraege",
    "chat_auftraege", "kampagnen_plan", "kampagnen", "inhalte", "layout_fassungen", "layout_vorlagen",
    "newsletter_vorlagen_fassungen", "newsletter_vorlagen", "marken_vorschlaege", "marken_auftraege", "marken_spiegel",
    "ton_auftraege", "reel_bilder", "video_auftraege", "medien_mandant", "video_hf_clips", "video_vorschlaege",
    "video_szenen", "video_werke", "chat_bitten",
)


def _sql() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _funktionen(s: str) -> dict[str, str]:
    """{name: Text ab "marketing.<name>(" bis vor "$$;"} je CREATE OR REPLACE FUNCTION."""
    teile = re.split(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+", s)[1:]
    return {re.match(r"marketing\.(\w+)", t).group(1): t.split("$$;", 1)[0] for t in teile}


def loesch_funktion(s: str) -> str:
    """Die Definition von pult_mandant_loeschen woertlich, von CREATE bis einschliesslich END $$; (mit Kommentaren)."""
    start = s.index("CREATE OR REPLACE FUNCTION marketing.pult_mandant_loeschen(")
    return s[start:s.index("END $$;", start) + len("END $$;")]


# --- Kopf, Transaktion, Rechte ------------------------------------------------------------------------------------

def test_kopf_und_eine_transaktion():
    s = _sql()
    assert s.startswith(KOPF)
    assert "ENTWURF" not in s and "Entwurf" not in s.split("BEGIN;", 1)[0]
    zeilen = _code_zeilen(s)
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_sperrfrist_gleich_nach_begin_wie_107_und_109():
    # das Anlegen des Fremdschluessels nimmt ShareRowExclusiveLock auf marketing.mandanten: ohne Frist koennte 108
    # hinter einer liegengebliebenen Transaktion warten und alle Schreiber der Marken hinter sich stauen
    zeilen = _code_zeilen(_sql())
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert sum("lock_timeout" in z for z in zeilen) == 1
    for alt in ("107_chat_bitten.sql", "109_kampagne_absagen_alles.sql"):
        assert _code_zeilen((DB / alt).read_text(encoding="utf-8"))[:2] == zeilen[:2], alt


def test_idempotent_ohne_drop_von_tabelle_oder_funktion():
    code = _ohne_kommentare(_sql())
    assert "CREATE TABLE IF NOT EXISTS marketing.marken_unterlagen" in code
    assert not re.search(r"CREATE\s+TABLE\s+(?!IF\s+NOT\s+EXISTS)", code, flags=re.IGNORECASE)
    assert not re.search(r"CREATE\s+(UNIQUE\s+)?INDEX\s+(?!IF\s+NOT\s+EXISTS)", code, flags=re.IGNORECASE)
    assert not re.search(r"CREATE\s+FUNCTION", code, flags=re.IGNORECASE)
    assert not re.search(r"\bDROP\s+(TABLE|FUNCTION|INDEX)\b", code, flags=re.IGNORECASE)
    # jeder CHECK wird vor dem Anlegen weggenommen (zweiter Lauf), sonst kein DROP
    assert len(re.findall(r"\bDROP\b", code)) == len(CHECKS)


REVOKES = [
    "REVOKE ALL ON FUNCTION marketing.pult_unterlage_anlegen(text, text, text, text, integer, text) FROM PUBLIC;",
    "REVOKE ALL ON FUNCTION marketing.pult_unterlage_entfernen(text, uuid, text) FROM PUBLIC;",
    "REVOKE ALL ON FUNCTION marketing.pult_unterlagen_geben(text, uuid[], text) FROM PUBLIC;",
]


def test_rechte_die_drei_neuen_zu_fuer_public_die_loesch_funktion_wie_107():
    # die drei neuen Funktionen wie 105-109 mit REVOKE ... FROM PUBLIC zu (die Rollen mit USAGE auf das Schema sind
    # selbst Mitglieder von PUBLIC); pult_mandant_loeschen behaelt die Rechte aus 107: kein GRANT, kein REVOKE
    code = _ohne_kommentare(_sql())
    zeilen = _code_zeilen(_sql())
    assert [z for z in zeilen if re.search(r"\bREVOKE\b", z, flags=re.IGNORECASE)] == REVOKES
    assert len(re.findall(r"\bREVOKE\b", code, flags=re.IGNORECASE)) == len(REVOKES)
    # nach den drei neuen Funktionen, vor der Loesch-Funktion
    s = _sql()
    ende_geben = s.index("END $$;", s.index("CREATE OR REPLACE FUNCTION marketing.pult_unterlagen_geben("))
    assert ende_geben < s.index(REVOKES[0]) < s.index(REVOKES[2]) \
        < s.index("CREATE OR REPLACE FUNCTION marketing.pult_mandant_loeschen(")
    for muster in (r"SECURITY\s+DEFINER", r"\bGRANT\b", r"ALTER\s+DEFAULT\s+PRIVILEGES",
                   r"\bSET\s+search_path", r"ALTER\s+FUNCTION", r"\bOWNER\s+TO\b"):
        assert not re.search(muster, code, flags=re.IGNORECASE), muster
    assert not re.search(r"(GRANT|REVOKE|ALTER\s+FUNCTION)[^;]*pult_mandant_loeschen", code, flags=re.IGNORECASE)


# --- Tabelle -------------------------------------------------------------------------------------------------------

def test_tabelle_spalten_schluessel_und_index():
    s = _sql()
    tabelle = s.split("CREATE TABLE IF NOT EXISTS marketing.marken_unterlagen (", 1)[1].split("\n);", 1)[0]
    for spalte, art in (("id", "uuid PRIMARY KEY DEFAULT gen_random_uuid()"),
                        ("mandant", "text NOT NULL REFERENCES marketing.mandanten(id)"),
                        ("dateiname", "text NOT NULL"), ("anzeigename", "text NOT NULL"), ("art", "text NOT NULL"),
                        ("groesse", "integer NOT NULL"), ("angelegt_am", "timestamptz NOT NULL DEFAULT now()"),
                        ("angelegt_von", "text NOT NULL"), ("gegeben_am", "timestamptz NULL")):
        assert re.search(rf"^\s*{spalte}\s+{re.escape(art)},?$", tabelle, flags=re.MULTILINE), spalte
    assert "CONSTRAINT marken_unterlagen_mandant_dateiname_key UNIQUE (mandant, dateiname)" in tabelle
    assert re.search(r"CREATE INDEX IF NOT EXISTS marken_unterlagen_mandant_idx\s+"
                     r"ON marketing\.marken_unterlagen \(mandant, angelegt_am DESC\);", s)


def test_checks_benannt_und_wie_im_vertrag():
    s = _sql()
    for name, regel in CHECKS.items():
        assert f"ALTER TABLE marketing.marken_unterlagen DROP CONSTRAINT IF EXISTS {name};" in s, name
        assert re.search(rf"ADD CONSTRAINT {name}\s+{re.escape(regel)};", s), name


# --- die drei Funktionen ---------------------------------------------------------------------------------------------

def test_vier_funktionen_mit_den_signaturen_des_vertrags():
    s = _sql()
    f = _funktionen(s)
    assert list(f) == ["pult_unterlage_anlegen", "pult_unterlage_entfernen", "pult_unterlagen_geben", LOESCHEN]
    for name, kopf in SIGNATUREN.items():
        assert f[name].startswith(kopf + " LANGUAGE plpgsql AS $$"), name
    # die Loesch-Funktion ist der letzte Block vor COMMIT
    assert _code_zeilen(s.split(loesch_funktion(s), 1)[1]) == ["COMMIT;"]


def test_ablehnungssaetze_des_vertrags():
    f = _funktionen(_sql())
    for name, saetze in ABLEHNUNGEN.items():
        gefunden = re.findall(r"RAISE EXCEPTION '([^']*)';", _ohne_kommentare(f[name]))
        assert gefunden == list(saetze), name


def test_anlegen_sperrt_marke_und_je_marke():
    a = _ohne_kommentare(_funktionen(_sql())["pult_unterlage_anlegen"])
    marke = a.index("FROM marketing.mandanten WHERE id = p_mandant AND (aktiv OR einrichtung = 'laeuft') FOR KEY SHARE;")
    sperre = a.index("PERFORM pg_advisory_xact_lock(hashtextextended('marken_unterlagen:' || p_mandant, 0));")
    assert marke < sperre < a.index("INSERT INTO marketing.marken_unterlagen")
    assert "neu', false" in a and "neu', true" in a and ">= 50" in a


def test_geben_reicht_an_pult_marke_anlegen_und_setzt_gegeben_am_danach():
    g = _ohne_kommentare(_funktionen(_sql())["pult_unterlagen_geben"])
    mandant = g.index("PERFORM 1 FROM marketing.mandanten WHERE id = p_mandant FOR NO KEY UPDATE;")
    zeilen = g.index("PERFORM 1 FROM marketing.marken_unterlagen WHERE mandant = p_mandant AND id = ANY (v_ids) "
                     "FOR NO KEY UPDATE;")
    anlegen = g.index("v_auftrag := marketing.pult_marke_anlegen(p_mandant, p_nachricht, v_kontext);")
    gegeben = g.index("UPDATE marketing.marken_unterlagen SET gegeben_am = now()")
    assert mandant < zeilen < anlegen < gegeben


# --- Loesch-Funktion: Rumpf aus 107 plus Unterlagen ------------------------------------------------------------

def test_loeschfunktion_ist_107_plus_genau_die_unterlagen():
    """Drift-Waechter: 108 aendert die Loesch-Funktion nur um den ZUSATZ. Wer sie in 108 sonst anfasst (oder 107
    nachtraeglich aendert), faellt hier auf."""
    alt, neu = loesch_funktion(VORGAENGER.read_text(encoding="utf-8")), loesch_funktion(_sql())
    assert neu.startswith(LOESCH_KOPF) and alt.startswith(LOESCH_KOPF)
    assert neu.count(ZUSATZ) == 1
    assert neu.replace(ZUSATZ, "", 1) == alt


def test_unterlagen_nach_den_bitten_und_vor_der_marke():
    r = loesch_funktion(_sql())
    bitten = r.index("n := n || jsonb_build_object('chat_bitten', k);\n")
    zusatz = r.index(ZUSATZ)
    assert r[bitten:zusatz].count("\n") == 2                               # direkt danach, eine Leerzeile dazwischen
    assert zusatz < r.index("DELETE FROM marketing.mandanten WHERE id = p_mandant;")
    assert zusatz > r.index("PERFORM set_config('session_replication_role', 'replica', true);")


def test_loeschfunktion_zaehlt_alles_aus_107_und_die_unterlagen():
    r = _ohne_kommentare(loesch_funktion(_sql()))
    schluessel = re.findall(r"jsonb_build_object\('(\w+)', k\)", r)
    assert schluessel == [*SCHLUESSEL_107, "unterlagen"]
    assert "RETURN n || jsonb_build_object('mandant', p_mandant, 'von', p_von);" in r
    geloescht = re.findall(r"DELETE FROM marketing\.(\w+)", r)
    assert geloescht.count("marken_unterlagen") == 1 and geloescht[-1] == "mandanten"


# --- verify_108 ----------------------------------------------------------------------------------------------------

def test_verify_108_in_rollback_tauglich():
    v = _verify()
    assert not re.search(r"^[ \t]*(BEGIN|COMMIT|ROLLBACK)[ \t]*;[ \t]*$", v, flags=re.IGNORECASE | re.MULTILINE)
    code = _ohne_kommentare(v).upper()
    assert "COMMIT" not in code and "ROLLBACK" not in code and "VACUUM" not in code
    assert v.count("DO $$") >= 10                                  # (a) bis (i), Anlegen der Marken, Schluss
    assert v.count("END $$;") == v.count("DO $$") + v.count("CREATE FUNCTION pg_temp.") == v.count("DO $$") + 1
    assert v.rstrip().endswith("RAISE NOTICE 'verify_108 ok';\nEND $$;")
    assert "ENTWURF" not in v and "(Entwurf)" not in v
    assert "password" not in v.lower()


def test_verify_108_nimmt_keine_rolle_an():
    vcode = _ohne_kommentare(_verify())
    for rolle in ("service_role", "anon", "authenticated", "supabase_admin", "sales_app"):
        assert not re.search(rf"\b{rolle}\b", vcode), rolle
    assert not re.search(r"\bSET\s+(LOCAL\s+)?ROLE\b|\bGRANT\b|\bREVOKE\b|ALTER\s+DEFAULT\s+PRIVILEGES", vcode,
                         flags=re.IGNORECASE)
    assert set(re.findall(r"has_function_privilege\(\s*'([^']*)'", vcode)) == {"public"}


def test_verify_108_prueft_kein_ausfuehrungsrecht_fuer_public():
    vcode = " ".join(_ohne_kommentare(_verify()).split())
    for sig in ("pult_unterlage_anlegen(text, text, text, text, integer, text)",
                "pult_unterlage_entfernen(text, uuid, text)", "pult_unterlagen_geben(text, uuid[], text)"):
        assert f"has_function_privilege('public', 'marketing.{sig}', 'EXECUTE')" in vcode, sig
    # die Loesch-Funktion behaelt die Rechte aus 107: verify prueft dort nichts zu PUBLIC
    assert not re.search(r"has_function_privilege\([^)]*pult_mandant_loeschen", vcode)


def test_verify_108_prueft_das_loeschen_der_marke():
    v = _verify()
    teil = v.split("-- (i) Marke loeschen", 1)[1].split("-- Aufraeumen", 1)[0]
    assert "marketing.pult_mandant_loeschen('probe_108_l', 'probe_108_l', 'verify_108')" in teil
    assert "(r->>'unterlagen')::int IS DISTINCT FROM 2" in teil
    assert "probe_108_m" in teil                                     # die andere Marke behaelt ihre Unterlagen
    assert "session_replication_role" in teil
    # 107 bleibt: eine Bitte in Arbeit sperrt, chat_bitten wird gezaehlt und geraeumt
    assert "Ein Auftrag dieser Marke laeuft gerade - danach erneut versuchen" in teil
    assert "(r->>'chat_bitten')::int IS DISTINCT FROM 1" in teil
    for schluessel in SCHLUESSEL_107:
        assert f"'{schluessel}'" in teil, schluessel


def test_verify_108_fuellt_jede_pflichtspalte_der_bitten():
    """Die echte Datenbank weicht ab: wer direkt einfuegt, nennt jede NOT-NULL-Spalte selbst."""
    v = _ohne_kommentare(_verify())
    inserts = [re.sub(r"\s+", " ", i) for i in re.findall(r"INSERT INTO marketing\.chat_bitten \(([^)]*)\)", v)]
    assert len(inserts) == 1
    spalten = {s.strip() for s in inserts[0].split(",")}
    assert spalten >= {"mandant", "bereich", "bezug", "quelle", "ziel", "fremdtext", "nachricht", "anhaenge",
                       "status", "hinweise", "angelegt", "versuche", "erstellt_am", "geaendert_am"}
    tabellen = set(re.findall(r"INSERT INTO marketing\.(\w+)", v))
    assert tabellen == {"mandanten", "marken_unterlagen", "chat_bitten"}


def test_verify_108_raeumt_alles_weg():
    v = _verify()
    schluss = v.split("-- Aufraeumen", 1)[1]
    for tabelle in ("marken_unterlagen", "marken_auftraege", "chat_bitten"):
        assert f"DELETE FROM marketing.{tabelle} WHERE mandant LIKE 'probe\\_108\\_%';" in schluss, tabelle
    assert "DELETE FROM marketing.mandanten WHERE id LIKE 'probe\\_108\\_%';" in schluss
    assert "DROP FUNCTION pg_temp.v108_fehler(text);" in schluss
    for tabelle in ("mandanten", "marken_unterlagen", "marken_auftraege", "marken_vorschlaege", "chat_bitten"):
        assert f"FROM marketing.{tabelle} WHERE" in schluss.split("DO $$", 1)[1], tabelle
