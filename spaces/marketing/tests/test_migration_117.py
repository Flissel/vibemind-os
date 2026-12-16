"""Migration 117 (Video-Setup je Marke: Setup, Figuren, gemeldete Auswahl, Figuren-Vorschlaege, Figur je Clip,
Loesch-Funktion mit Setup und Figuren) und ihre Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau 112 und 117, Kette wie test_migration_116 (096, 098 bis
102, 106, 112, 115, 116), dann 117 zweimal (wiederholbar), dann verify_117. Jeder Einzeltest laeuft in einer eigenen
Transaktion mit ROLLBACK. Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres

DB = Path(__file__).resolve().parents[1] / "db"
HILFEN = Path(__file__).resolve().parent / "hilfen"
M096 = DB / "096_auftragsbuch.sql"
M098 = DB / "098_auftragsbuch_video.sql"
M099 = DB / "099_video_werkbank.sql"
M100 = DB / "100_auftragsbuch_brain.sql"
M101 = DB / "101_auftragsbuch_empfang.sql"
M102 = DB / "102_video_hf_clips.sql"
M106 = DB / "106_video_text_selbst.sql"
M110 = DB / "110_chat_merkzettel.sql"
M112 = DB / "112_video_selbstlauf.sql"
M115 = DB / "115_video_ton_neu.sql"
M116 = DB / "116_video_stimmwahl.sql"
M117 = DB / "117_video_setup.sql"
VERIFY = DB / "verify_117.sql"
UNTERBAU_112 = HILFEN / "unterbau_112.sql"
UNTERBAU_117 = HILFEN / "unterbau_117.sql"

KOPF = "-- RUNBOOK: nach 116. Idempotent, eine Transaktion. Danach verify_117 (in ROLLBACK)."
REGEL = "-- 094, 095, 104, 107, 108 und 110 nie erneut einspielen ohne danach 117."
LOESCHEN = "pult_mandant_loeschen"

# Das Einzige, was 117 an der Loesch-Funktion aus 110 aendert: Setup, Vorschlaege und Figuren der Marke, direkt vor
# der Firma. Ohne eigenen Zaehler: die Schluessel der Antwort bleiben die aus 108 (verify_108 prueft sie genau).
LOESCH_ZUSATZ = (
    "  -- 117: Video-Setup, Figuren-Vorschlaege und Figuren der Marke. Im replica-Modus greift ON DELETE SET NULL\n"
    "  -- nicht: eine Wahl anderer Marken, die auf eine geloeschte Figur zeigt, wird hier selbst geleert und als\n"
    "  -- verloren vermerkt (nach dem Loeschen, damit auch eine Wahl erfasst ist, die nebenher gespeichert wurde).\n"
    "  DELETE FROM marketing.video_setup WHERE mandant = p_mandant;\n"
    "  DELETE FROM marketing.video_figur_vorschlaege WHERE mandant = p_mandant;\n"
    "  DELETE FROM marketing.video_figuren WHERE besitzer = p_mandant AND quelle = 'ablage';\n"
    "  UPDATE marketing.video_setup s SET figur_verloren = s.figur, figur = NULL\n"
    "   WHERE s.figur IS NOT NULL AND NOT EXISTS (SELECT 1 FROM marketing.video_figuren f WHERE f.kennung = s.figur);\n"
    "  UPDATE marketing.video_figuren SET besitzer = NULL, freigegeben = true\n"
    "   WHERE besitzer = p_mandant AND quelle = 'haus';\n"
)
LOESCH_ANKER = "  DELETE FROM marketing.mandanten WHERE id = p_mandant;\n"

# Name -> Signatur (fuer REVOKE, to_regprocedure und has_function_privilege)
NEU = {
    "video_figur_nutzbar": "marketing.video_figur_nutzbar(text, text)",
    "video_setup_lesen": "marketing.video_setup_lesen(text)",
    "video_setup_speichern": "marketing.video_setup_speichern(text, text, text, boolean, text, text[], text[], text)",
    "video_setup_skill_setzen": "marketing.video_setup_skill_setzen(text, text, text, text)",
    "video_gemeldet_setzen": "marketing.video_gemeldet_setzen(text, jsonb)",
    "video_figuren_fuer": "marketing.video_figuren_fuer(text)",
    "video_figur_anlegen": "marketing.video_figur_anlegen(text, text, text, smallint, text, text, text)",
    "video_figur_freigabe_setzen": "marketing.video_figur_freigabe_setzen(text, text, boolean, text)",
    "video_figur_loeschen": "marketing.video_figur_loeschen(text, text, text)",
    "video_figur_besitzer_setzen": "marketing.video_figur_besitzer_setzen(text, text, boolean, text)",
    "video_figur_vorschlag_anlegen": "marketing.video_figur_vorschlag_anlegen(text, text, text, text, text)",
    "video_figur_vorschlag_stand": "marketing.video_figur_vorschlag_stand(uuid, text, text, text)",
    "video_clip_figur_setzen": "marketing.video_clip_figur_setzen(uuid, integer, text)",
}
KOEPFE = {
    "video_figur_nutzbar": "(p_kennung text, p_mandant text) RETURNS boolean",
    "video_setup_lesen": "(p_mandant text) RETURNS jsonb",
    "video_setup_speichern": ("(p_mandant text, p_foliensatz text, p_figur text, p_ohne_figur boolean, p_stimme text,\n"
                              "    p_bild_ordner text[], p_code_ordner text[], p_von text) RETURNS jsonb"),
    "video_setup_skill_setzen": "(p_mandant text, p_format text, p_skill text, p_von text) RETURNS jsonb",
    "video_gemeldet_setzen": "(p_art text, p_eintraege jsonb) RETURNS integer",
    "video_figuren_fuer": "(p_mandant text) RETURNS jsonb",
    "video_figur_anlegen": ("(p_kennung text, p_name text, p_besitzer text, p_bilder smallint,\n"
                            "    p_fassung text, p_schild text, p_von text) RETURNS text"),
    "video_figur_freigabe_setzen": ("(p_kennung text, p_besitzer text, p_freigegeben boolean,\n"
                                    "    p_von text) RETURNS integer"),
    "video_figur_loeschen": "(p_kennung text, p_besitzer text, p_von text) RETURNS integer",
    "video_figur_besitzer_setzen": ("(p_kennung text, p_besitzer text, p_freigegeben boolean,\n"
                                    "    p_von text) RETURNS boolean"),
    "video_figur_vorschlag_anlegen": ("(p_mandant text, p_beschreibung text, p_wozu text,\n"
                                      "    p_preis_hinweis text, p_von text) RETURNS uuid"),
    "video_figur_vorschlag_stand": "(p_id uuid, p_mandant text, p_stand text, p_von text) RETURNS boolean",
    "video_clip_figur_setzen": "(p_szene uuid, p_variante integer, p_figur text) RETURNS boolean",
}
TABELLEN = ("video_figuren", "video_setup", "video_gemeldet", "video_figur_vorschlaege")
ROLLEN = ("public", "anon", "authenticated", "sales_app")

# Fehlervertrag fuer die API (Task 2/3): ganze Saetze, alle P0001 wie 107/108/110.
MARKE = "Unbekannte oder inaktive Marke"
OHNE_NAMEN = "Ohne Namen kein Speichern"
FOLIENSATZ = "Video-Setup: Unbekannter Foliensatz."
FIGUR_NICHT = "Video-Setup: Diese Figur ist für die Marke nicht wählbar."
FIGUR_UND_OHNE = "Video-Setup: Entweder eine Figur oder ohne Figur."
STIMME = "Video-Setup: Unbekannte Stimme."
ORDNER_NAME = "Video-Setup: Ungültiger Ordner-Name."
ORDNER_ZAHL = "Video-Setup: Höchstens 20 Ordner je Art."
FORMAT = "Video-Setup: Unbekanntes Format."
SKILL = "Video-Setup: Ungültiger Skill-Name."
MELDUNG_ART = "Meldung: Unbekannte Art."
MELDUNG_ZAHL = "Meldung: Zu viele Einträge."
MELDUNG_EINTRAG = "Meldung: Ungültiger Eintrag."
FIG_KENNUNG = "Figuren: Ungültige Kennung."
FIG_ANGABEN = "Figuren: Ungültige Angaben."
FIG_VERGEBEN = "Figuren: Diese Kennung ist schon vergeben."
FIG_ZAHL = "Figuren: Höchstens 20 eigene Figuren je Marke."
FIG_UNBEKANNT = "Figuren: Unbekannte Figur oder nicht die eigene."
FIG_HAUS = "Figuren: Eine Figur des Hauses lässt sich nicht löschen."
VORSCHLAG_ANGABEN = "Figuren: Ungültiger Vorschlag."
VORSCHLAG_ZAHL = "Figuren: Höchstens 20 offene Vorschläge je Marke."
VORSCHLAG_STAND = "Figuren: Unbekannter Stand."
SAETZE = (MARKE, OHNE_NAMEN, FOLIENSATZ, FIGUR_NICHT, FIGUR_UND_OHNE, STIMME, ORDNER_NAME, ORDNER_ZAHL, FORMAT, SKILL,
          MELDUNG_ART, MELDUNG_ZAHL, MELDUNG_EINTRAG, FIG_KENNUNG, FIG_ANGABEN, FIG_VERGEBEN, FIG_ZAHL, FIG_UNBEKANNT,
          FIG_HAUS, VORSCHLAG_ANGABEN, VORSCHLAG_ZAHL, VORSCHLAG_STAND)


def _sql() -> str:
    return M117.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _ohne_rumpfe(s: str) -> str:
    """Code ohne Kommentare und ohne die Rumpfe der Funktionen ($$ ... $$): nur die Anweisungen der Migration."""
    return re.sub(r"\$\$.*?\$\$", "$$ $$", _ohne_kommentare(s), flags=re.DOTALL)


def _definition(s: str, name: str) -> str:
    """Die Definition einer Funktion woertlich, von CREATE bis einschliesslich END $$; (mit Kommentaren)."""
    start = s.index(f"CREATE OR REPLACE FUNCTION marketing.{name}(")
    return s[start:s.index("$$;", s.index("AS $$", start) + 5) + 3]


# --- Kopf, Transaktion, Wiederholbarkeit, Rechte ----------------------------------------------------------------------

def test_kopf_regel_und_eine_transaktion():
    s = _sql()
    assert s.startswith(KOPF + "\n")
    assert s.splitlines()[1] == REGEL
    zeilen = _code_zeilen(s)
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1
    assert sum("lock_timeout" in z for z in zeilen) == 1


def test_regel_nennt_jede_migration_die_die_loesch_funktion_neu_schreibt():
    """Wer pult_mandant_loeschen neu schreibt und danach erneut eingespielt wird, nimmt das Raeumen von Setup und
    Figuren wieder heraus: jede solche Migration vor 117 steht in der Regel."""
    schreiben = sorted(p.name[:3] for p in DB.glob("[0-9][0-9][0-9]_*.sql")
                       if p.name[:3] < "117" and re.search(rf"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.{LOESCHEN}\(",
                                                           _ohne_kommentare(p.read_text(encoding="utf-8"))))
    assert schreiben == ["094", "095", "104", "107", "108", "110"]
    assert re.findall(r"\d{3}", REGEL.split("nie erneut")[0]) == schreiben


def test_wiederholbar():
    code = _ohne_kommentare(_sql())
    assert not re.search(r"CREATE\s+TABLE\s+(?!IF\s+NOT\s+EXISTS)", code)
    assert not re.search(r"CREATE\s+(UNIQUE\s+)?INDEX\s+(?!IF\s+NOT\s+EXISTS)", code)
    assert not re.search(r"CREATE\s+FUNCTION", code)
    assert not re.search(r"ADD\s+COLUMN\s+(?!IF\s+NOT\s+EXISTS)", code)
    assert not re.search(r"\b(DROP|TRUNCATE|RENAME)\b", code)
    for t in TABELLEN:
        assert f"CREATE TABLE IF NOT EXISTS marketing.{t} (" in code, t
    assert code.count("ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS figur text;") == 1
    # figur_verloren steht gleich in CREATE TABLE (117 ist noch nirgends eingespielt)
    setup = code[code.index("CREATE TABLE IF NOT EXISTS marketing.video_setup ("):]
    assert re.search(r"^\s+figur_verloren\s+text,$", setup.split(");", 1)[0], flags=re.MULTILINE)
    assert len(re.findall(r"\bALTER\s+TABLE\b", code)) == 1
    # der Startwert ueberschreibt beim zweiten Lauf nichts (ein eingetragener Besitzer bleibt); ausserhalb der
    # Funktionen schreibt 117 nur diese eine Zeile
    oben = _ohne_rumpfe(_sql())
    einfuegen = re.findall(r"INSERT\s+INTO\s+marketing\.video_figuren\b.*?;", oben, flags=re.DOTALL)
    assert len(einfuegen) == 1 and einfuegen[0].rstrip(";").rstrip().endswith("ON CONFLICT (kennung) DO NOTHING")
    assert not re.search(r"^\s*(UPDATE|DELETE)\b", oben, flags=re.MULTILINE)
    assert len(re.findall(r"\bINSERT\b", oben)) == 1


def test_genau_die_neuen_funktionen_und_die_loesch_funktion():
    code = _ohne_kommentare(_sql())
    namen = re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.(\w+)\(", code)
    assert sorted(namen) == sorted([*NEU, LOESCHEN])
    assert namen[-1] == LOESCHEN
    for name, kopf in KOEPFE.items():
        assert code.count(f"CREATE OR REPLACE FUNCTION marketing.{name}{kopf}\n") == 1, name
    # vorhandene Funktionen bleiben unveraendert (Clip setzen, Werkbank, Arbeit)
    for alt in ("video_szene_clip_setzen", "video_arbeit", "_video_werk_json", "video_szene_nehmen"):
        assert f"marketing.{alt}(" not in code, alt


def test_rechte_wie_116():
    code = _ohne_kommentare(_sql())
    revokes = re.findall(r"^REVOKE ALL ON FUNCTION ([^;]*) FROM PUBLIC;", code, flags=re.MULTILINE)
    assert sorted(revokes) == sorted(NEU.values())
    assert not re.search(rf"REVOKE[^;]*{LOESCHEN}", code)                     # Rechte der Loesch-Funktion bleiben
    tabellen = re.findall(r"^REVOKE ALL ON TABLE marketing\.(\w+) FROM PUBLIC, anon, authenticated, sales_app;",
                          code, flags=re.MULTILINE)
    assert sorted(tabellen) == sorted(TABELLEN)
    assert len(re.findall(r"^REVOKE\b", code, flags=re.MULTILINE)) == len(NEU) + len(TABELLEN)
    assert not re.search(r"\bGRANT\b", code)
    assert not re.search(r"SECURITY\s+DEFINER|\bOWNER\s+TO\b|SET\s+search_path", code, flags=re.IGNORECASE)


def test_startwert_tux_ohne_markenname():
    s = _sql()
    code = _ohne_kommentare(s)
    zeile = re.search(r"INSERT\s+INTO\s+marketing\.video_figuren\s*\(([^)]*)\)\s*VALUES\s*\((.*?)\)\s*ON CONFLICT",
                      _ohne_rumpfe(s), flags=re.DOTALL)
    spalten = [x.strip() for x in zeile.group(1).split(",")]
    werte = [x.strip() for x in re.split(r",(?![^(]*\))", zeile.group(2))]
    paar = dict(zip(spalten, werte))
    assert paar == {"kennung": "'tux'", "name": "'Tux'", "besitzer": "NULL", "freigegeben": "true",
                    "art": "'mundbilder'", "quelle": "'haus'", "schild": "'KI-Figur'",
                    "nennung": "'Tux von Larry Ewing'", "fassung": "''", "bilder": "3",
                    "angelegt_von": "'Migration 117'"}
    # kein Markenname: nichts schreibt in mandanten, kein Besitzer ausser NULL, keine Testwerte in den Dateien
    assert not re.search(r"(INSERT\s+INTO|UPDATE)\s+marketing\.mandanten", code)
    for datei in (s, _verify()):
        for name in ("vibemind", "markeb", "acme"):
            assert name not in datei.lower(), name


def test_saetze_stehen_woertlich_in_der_migration():
    code = _ohne_kommentare(_sql())
    for satz in SAETZE:
        assert f"RAISE EXCEPTION '{satz}'" in code, satz


def test_muster_der_festen_werte():
    code = _ohne_kommentare(_sql())
    for muster in ("'^[a-z0-9_]{1,30}$'", "'^[a-z0-9][a-z0-9_-]{0,31}$'", "'^[A-Za-z0-9]{8,64}$'",
                   "'^[a-z0-9][a-z0-9_-]{0,39}$'"):
        assert muster in code, muster
    assert "('erklaervideo', 'reel', 'podcast')" in code
    assert "('standard', 'erklaer')" in code


# --- Loesch-Funktion: 110 woertlich plus genau der Zusatz -----------------------------------------------------------

def test_117_ist_110_plus_setup_und_figuren():
    """Die Loesch-Funktion in 117 ist der Rumpf aus 110 plus genau der Zusatz direkt vor der Firma."""
    alt = _definition(M110.read_text(encoding="utf-8"), LOESCHEN)
    neu = _definition(_sql(), LOESCHEN)
    assert neu.count(LOESCH_ZUSATZ) == 1
    assert LOESCH_ZUSATZ + LOESCH_ANKER in neu
    assert neu.replace(LOESCH_ZUSATZ, "", 1) == alt


def test_loesch_funktion_ist_die_letzte_und_110_die_vorige():
    s = _sql()
    assert _code_zeilen(s.split(_definition(s, LOESCHEN), 1)[1]) == ["COMMIT;"]
    hoechste = [p.name[:3] for p in sorted(DB.glob("[0-9][0-9][0-9]_*.sql"))
                if re.search(rf"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.{LOESCHEN}\(",
                             _ohne_kommentare(p.read_text(encoding="utf-8")))]
    assert hoechste[-2:] == ["110", "117"]


# --- verify_117 ----------------------------------------------------------------------------------------------------

def test_verify_117_klammert_sich_selbst_in_rollback():
    v = _verify()
    zeilen = _code_zeilen(v)
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "ROLLBACK;"
    code = _ohne_kommentare(v).upper()
    assert "COMMIT" not in code and "VACUUM" not in code
    assert code.count("ROLLBACK") == 1 and len(re.findall(r"^\s*BEGIN;\s*$", code, flags=re.MULTILINE)) == 1
    assert "RAISE NOTICE 'verify_117 ok';" in v
    assert "password" not in v.lower()


def test_verify_117_prueft_tabellen_funktionen_rechte_und_wirkung():
    v = _ohne_kommentare(_verify())
    for t in TABELLEN:
        assert f"'{t}'" in v, t
    assert "table_name = 'video_szenen' AND column_name = 'figur'" in v
    assert "table_name = 'video_setup' AND column_name = 'figur_verloren'" in v
    assert v.count("'[\"figur_nicht_mehr_erlaubt\"]'::jsonb") >= 3                 # Freigabe, Loeschen, Marke weg
    for name, sig in NEU.items():
        assert f"('{sig}', '" in v, name                                       # Liste fuer to_regprocedure
        assert v.count(f"marketing.{name}(") >= 2, name                         # Dasein und Wirkung
    for rolle in ROLLEN:
        assert f"'{rolle}'" in v, rolle
    assert f"marketing.{LOESCHEN}(" in v
    assert "INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung_stand)" in v


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg117") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (UNTERBAU_112, UNTERBAU_117, M096, M098, M099, M100, M101, M102, M106, M112, M115, M116,
                      M117, M117):                                                       # 117 zweimal
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


FIRMEN = ("INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung_stand) VALUES "
          "('vibemind', 'Vibemind', true, '{}', '{}', '{}'), ('markeb', 'Marke B', true, '{}', '{}', '{}'), "
          "('acme', 'Acme', false, '{}', '{}', '{}');\n")

# Hilfe je Probe (pg_temp, mit der Probe zurueckgerollt): werk117(laden) legt einen Video-Auftrag mit einer Szene
# ueber den Weg 'selbst' bis fertig an (wie werk116) und gibt die id der Szene zurueck.
WERK_SQL = """
CREATE FUNCTION pg_temp.werk117(p_laden text) RETURNS uuid LANGUAGE plpgsql AS $f$
DECLARE a uuid; g jsonb; s uuid; k text; r jsonb; n jsonb;
BEGIN
  a := auftrag.anlegen('sales', 'marketing', p_laden, 'probe', 'video', '{"thema":"Sauerteig"}');
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;
  PERFORM marketing.video_werk_beginnen(a);
  g := jsonb_build_object('titel', 'Sauerteig', 'stufen', jsonb_build_array(jsonb_build_object('name', 'Alles',
         'szenen', jsonb_build_array(jsonb_build_object('kurz', 's1')))));
  IF marketing.video_gliederung_setzen(a, g, '[]') IS NULL THEN RAISE EXCEPTION 'werk117: Gliederung'; END IF;
  k := (SELECT kennung FROM marketing.video_vorschlaege
         WHERE auftrag = a AND tor = 'gliederung' AND stand IN ('wartend', 'offen'));
  r := marketing.video_entscheiden(k, 'passt', 'selbst');
  IF r->>'ok' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'werk117: Gliederung %', r; END IF;
  s := (SELECT id FROM marketing.video_szenen WHERE auftrag = a);
  k := marketing.video_szene_text_setzen(s, '{"sprechtext":"Probetext","bildart":"slide"}');
  r := marketing.video_entscheiden(k, 'passt', 'selbst');
  n := marketing.video_szene_nehmen(a, interval '20 min');
  k := marketing.video_szene_clip_setzen(s, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
  r := marketing.video_entscheiden(k, 'passt', 'selbst');
  IF r->>'stand' IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION 'werk117: Clip %', r; END IF;
  RETURN s;
END $f$;
"""


def _lauf(pg, rumpf: str, name: str) -> str:
    """rumpf (SQL, Pruefungen als DO-Bloecke) in einer Transaktion mit ROLLBACK; am Ende eine Meldung, damit sicher
    ist, dass alles lief."""
    aus = pg.ausfuehren("BEGIN;\n" + FIRMEN + rumpf
                        + f"\nDO $$ BEGIN RAISE NOTICE 'probe {name} ok'; END $$;\nROLLBACK;\n")
    assert f"probe {name} ok" in aus
    return aus


def _wirft(aufruf: str, satz: str) -> str:
    """DO-Block: aufruf muss mit genau satz abgelehnt werden (P0001)."""
    return (f"DO $$ BEGIN\n  PERFORM {aufruf};\n  RAISE EXCEPTION 'angenommen: {aufruf.replace(chr(39), '')}';\n"
            f"EXCEPTION WHEN raise_exception THEN\n  IF SQLSTATE <> 'P0001' OR SQLERRM IS DISTINCT FROM "
            f"'{satz.replace(chr(39), chr(39) * 2)}' THEN RAISE; END IF;\nEND $$;\n")


def _pruefe(bedingung: str, meldung: str) -> str:
    return f"DO $$ BEGIN IF ({bedingung}) IS NOT TRUE THEN RAISE EXCEPTION '{meldung}'; END IF; END $$;\n"


def _speichern(mandant: str, foliensatz: str = "NULL", figur: str = "NULL", ohne: str = "false",
               stimme: str = "NULL", bild: str = "'{}'", code: str = "'{}'", von: str = "'Betreiber'") -> str:
    """Aufruf von video_setup_speichern; die Werte sind SQL (Zeichenketten mit Anfuehrungszeichen)."""
    return (f"marketing.video_setup_speichern('{mandant}', {foliensatz}, {figur}, {ohne}, {stimme}, "
            f"{bild}::text[], {code}::text[], {von})")


def _anlegen(kennung: str, besitzer: str, bilder: int = 3, schild: str = "NULL", fassung: str = "repeat('a', 64)",
             name: str | None = None) -> str:
    name_sql = f"'Figur {kennung}'" if name is None else name
    return (f"marketing.video_figur_anlegen('{kennung}', {name_sql}, '{besitzer}', {bilder}::smallint, {fassung}, "
            f"{schild}, 'Betreiber')")


def _lesen(mandant: str) -> str:
    return f"marketing.video_setup_lesen('{mandant}')"


LEER = ('\'{"foliensatz": null, "figur": null, "ohne_figur": false, "stimme": null, "bild_ordner": [], '
        '"code_ordner": [], "skills": {}, "hinweise": []}\'::jsonb')
TUX = ('\'{"kennung": "tux", "name": "Tux", "schild": "KI-Figur", "nennung": "Tux von Larry Ewing", '
       '"quelle": "haus", "fassung": "", "bilder": 3}\'::jsonb')


@_OHNE_PG
def test_117_laeuft_wiederholbar_und_verify_117(pg):
    assert "verify_117 ok" in pg.ausfuehren(_verify())
    assert "verify_117 ok" in pg.ausfuehren(zusammensetzen([str(M117), str(VERIFY)]))
    rest = pg.ausfuehren("SELECT count(*) FROM marketing.video_setup; SELECT count(*) FROM marketing.video_gemeldet; "
                         "SELECT count(*) FROM marketing.video_figur_vorschlaege; "
                         "SELECT count(*) FROM marketing.video_figuren; SELECT count(*) FROM marketing.mandanten;")
    assert re.findall(r"^\s*(\d+)\s*$", rest, flags=re.MULTILINE) == ["0", "0", "0", "1", "0"]


@_OHNE_PG
def test_startwert_tux_und_erneutes_einspielen_laesst_den_besitzer(pg):
    _lauf(pg, _pruefe("(SELECT to_jsonb(f) - 'angelegt_am' FROM marketing.video_figuren f WHERE kennung = 'tux') = "
                      "'{\"kennung\": \"tux\", \"name\": \"Tux\", \"besitzer\": null, \"freigegeben\": true, "
                      "\"art\": \"mundbilder\", \"quelle\": \"haus\", \"schild\": \"KI-Figur\", "
                      "\"nennung\": \"Tux von Larry Ewing\", \"fassung\": \"\", \"bilder\": 3, "
                      "\"angelegt_von\": \"Migration 117\"}'::jsonb", "tux falsch")
          + "SELECT marketing.video_figur_besitzer_setzen('tux', 'markeb', false, 'Betreiber');\n"
          + zusammensetzen([str(M117)]).removeprefix("BEGIN;\n").removesuffix("\nROLLBACK;\n")
          + _pruefe("(SELECT besitzer = 'markeb' AND NOT freigegeben FROM marketing.video_figuren "
                    "WHERE kennung = 'tux')", "Besitzer ueberschrieben"), "tux")


@_OHNE_PG
def test_leeres_setup(pg):
    _lauf(pg, _pruefe(f"{_lesen('vibemind')} = {LEER}", "nicht leer")
          + _pruefe(f"{_lesen('unbekannt')} = {LEER}", "unbekannt nicht leer")
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_setup)", "Zeile angelegt"), "leer")


@_OHNE_PG
def test_speichern_und_lesen(pg):
    _lauf(pg, "CREATE TEMP TABLE r117 AS SELECT "
          + _speichern("vibemind", "'erklaer'", "'tux'", "false", "'standard'", "'{bilder_a,bilder_a}'") + " AS r;\n"
          + _pruefe(f"(SELECT r FROM r117) = {_lesen('vibemind')}", "Rueckgabe ungleich lesen")
          + _pruefe(f"{_lesen('vibemind')} = jsonb_build_object('foliensatz', 'erklaer', 'figur', {TUX}, "
                    "'ohne_figur', false, 'stimme', 'standard', 'bild_ordner', '[\"bilder_a\"]'::jsonb, "
                    "'code_ordner', '[]'::jsonb, 'skills', '{}'::jsonb, 'hinweise', '[]'::jsonb)", "gelesen falsch")
          + _pruefe(f"{_lesen('vibemind')}->'figur'->>'kennung' = 'tux'", "figur.kennung")
          + _pruefe("(SELECT geaendert_von FROM marketing.video_setup WHERE mandant = 'vibemind') = 'Betreiber'",
                    "geaendert_von")
          # zweites Speichern ueberschreibt alles ausser skills; NULL heisst Vorgabe
          + "SELECT " + _speichern("vibemind", ohne="true", code="'{code_b,code_a}'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')} = {LEER} || '{{\"ohne_figur\": true, \"code_ordner\": "
                    "[\"code_a\", \"code_b\"]}'::jsonb", "zweites Speichern")
          + _pruefe(f"{_lesen('markeb')} = {LEER}", "andere Marke beruehrt")
          + _wirft(_speichern("vibemind", figur="'tux'", ohne="true"), FIGUR_UND_OHNE)
          + _wirft(_speichern("acme"), MARKE)
          + _wirft(_speichern("unbekannt"), MARKE)
          + _wirft(_speichern("vibemind", von="' '"), OHNE_NAMEN)
          + _wirft(_speichern("vibemind", von="NULL"), OHNE_NAMEN), "speichern")


@_OHNE_PG
def test_fremde_figur_abgelehnt(pg):
    _lauf(pg, f"SELECT {_anlegen('fig_b', 'markeb')};\n"
          + _pruefe("NOT marketing.video_figur_nutzbar('fig_b', 'vibemind') "
                    "AND marketing.video_figur_nutzbar('fig_b', 'markeb') "
                    "AND marketing.video_figur_nutzbar('tux', 'vibemind') "
                    "AND NOT marketing.video_figur_nutzbar('gibt_es_nicht', 'vibemind')", "nutzbar falsch")
          + _wirft(_speichern("vibemind", figur="'fig_b'"), FIGUR_NICHT)
          + _wirft(_speichern("vibemind", figur="'gibt_es_nicht'"), FIGUR_NICHT)
          + "SELECT " + _speichern("markeb", figur="'fig_b'") + ";\n"
          + _pruefe("marketing.video_figur_freigabe_setzen('fig_b', 'markeb', true, 'Betreiber') = 0",
                    "Freigabe zaehlt falsch")
          + "SELECT " + _speichern("vibemind", figur="'fig_b'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'figur'->>'kennung' = 'fig_b'", "nach Freigabe nicht gespeichert"),
          "fremd")


@_OHNE_PG
def test_freigabe_zurueck(pg):
    _lauf(pg, f"SELECT {_anlegen('fig_b', 'markeb')};\n"
          + "SELECT marketing.video_figur_freigabe_setzen('fig_b', 'markeb', true, 'Betreiber');\n"
          + "SELECT " + _speichern("vibemind", figur="'fig_b'") + ";\n"
          + _pruefe("(marketing.video_figuren_fuer('markeb')->'eigene'->0->>'gewaehlt_von')::int = 1",
                    "gewaehlt_von")
          + _wirft("marketing.video_figur_freigabe_setzen('fig_b', 'vibemind', false, 'Betreiber')", FIG_UNBEKANNT)
          + _pruefe("marketing.video_figur_freigabe_setzen('fig_b', 'markeb', false, 'Betreiber') = 1",
                    "Rueckgabe nicht 1")
          + _pruefe(f"{_lesen('vibemind')}->'figur' = 'null'::jsonb "
                    f"AND {_lesen('vibemind')}->'hinweise' = '[\"figur_nicht_mehr_erlaubt\"]'::jsonb",
                    "kein Hinweis")
          + _pruefe("(SELECT figur FROM marketing.video_setup WHERE mandant = 'vibemind') = 'fig_b'",
                    "Wahl geloescht statt nur verborgen")
          + _pruefe("NOT (marketing.video_figuren_fuer('vibemind')->'waehlbar' @> '[{\"kennung\": \"fig_b\"}]') "
                    "AND marketing.video_figuren_fuer('vibemind')->'waehlbar' @> '[{\"kennung\": \"tux\"}]'",
                    "waehlbar falsch")
          + _pruefe("(marketing.video_figuren_fuer('markeb')->'eigene'->0->>'freigegeben')::boolean = false",
                    "eigene falsch")
          # wieder freigegeben: die Wahl gilt wieder
          + "SELECT marketing.video_figur_freigabe_setzen('fig_b', 'markeb', true, 'Betreiber');\n"
          + _pruefe(f"{_lesen('vibemind')}->'figur'->>'kennung' = 'fig_b' "
                    f"AND {_lesen('vibemind')}->'hinweise' = '[]'::jsonb", "nicht wieder da"), "zurueck")


@_OHNE_PG
def test_figur_loeschen_leert_wahl(pg):
    _lauf(pg, f"SELECT {_anlegen('fig_b', 'markeb')};\n"
          + "SELECT marketing.video_figur_freigabe_setzen('fig_b', 'markeb', true, 'Betreiber');\n"
          + "SELECT " + _speichern("vibemind", figur="'fig_b'") + ";\n"
          + "SELECT " + _speichern("markeb", figur="'fig_b'") + ";\n"
          + _wirft("marketing.video_figur_loeschen('fig_b', 'vibemind', 'Betreiber')", FIG_UNBEKANNT)
          + _wirft("marketing.video_figur_loeschen('fig_b', 'markeb', '')", OHNE_NAMEN)
          + _pruefe("marketing.video_figur_loeschen('fig_b', 'markeb', 'Betreiber') = 1", "Rueckgabe nicht 1")
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = 'fig_b')", "Figur noch da")
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_setup WHERE figur IS NOT NULL)", "Wahl nicht leer")
          # die andere Marke sieht den Satz, der Besitzer nicht (er hat selbst geloescht)
          + _pruefe(f"{_lesen('vibemind')}->'figur' = 'null'::jsonb "
                    f"AND {_lesen('vibemind')}->'hinweise' = '[\"figur_nicht_mehr_erlaubt\"]'::jsonb", "kein Hinweis")
          + _pruefe(f"{_lesen('markeb')}->'figur' = 'null'::jsonb AND {_lesen('markeb')}->'hinweise' = '[]'::jsonb",
                    "Hinweis beim Besitzer")
          + _pruefe("(SELECT figur_verloren FROM marketing.video_setup WHERE mandant = 'vibemind') = 'fig_b' "
                    "AND (SELECT figur_verloren FROM marketing.video_setup WHERE mandant = 'markeb') IS NULL",
                    "figur_verloren falsch")
          # wer neu speichert, hat den Satz gesehen
          + "SELECT " + _speichern("vibemind", foliensatz="'erklaer'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'hinweise' = '[]'::jsonb", "Hinweis nach Speichern")
          + _pruefe("(SELECT figur_verloren FROM marketing.video_setup WHERE mandant = 'vibemind') IS NULL",
                    "figur_verloren nach Speichern")
          + _wirft("marketing.video_figur_loeschen('fig_b', 'markeb', 'Betreiber')", FIG_UNBEKANNT), "loeschen")


@_OHNE_PG
def test_haus_figur_nicht_loeschbar(pg):
    _lauf(pg, f"SELECT {_anlegen('fig_b', 'markeb')};\n"
          + _pruefe("marketing.video_figur_besitzer_setzen('tux', 'markeb', false, 'Betreiber')", "Besitzer")
          + _pruefe("(SELECT besitzer = 'markeb' AND NOT freigegeben FROM marketing.video_figuren "
                    "WHERE kennung = 'tux')", "Besitzer nicht gesetzt")
          + _wirft("marketing.video_figur_loeschen('tux', 'markeb', 'Betreiber')", FIG_HAUS)
          + _pruefe("EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = 'tux')", "tux weg")
          + _pruefe("NOT marketing.video_figur_besitzer_setzen('fig_b', 'vibemind', true, 'Betreiber') "
                    "AND NOT marketing.video_figur_besitzer_setzen('gibt_es_nicht', 'vibemind', true, 'Betreiber')",
                    "Ablage oder unbekannt angenommen")
          + _pruefe("(SELECT besitzer FROM marketing.video_figuren WHERE kennung = 'fig_b') = 'markeb'",
                    "Ablage-Figur umgeschrieben")
          + _wirft("marketing.video_figur_besitzer_setzen('tux', 'acme', true, 'Betreiber')", MARKE)
          + _wirft("marketing.video_figur_besitzer_setzen('tux', 'vibemind', true, '')", OHNE_NAMEN)
          + _pruefe("marketing.video_figur_besitzer_setzen('tux', NULL, true, 'Betreiber')", "zurueck")
          + _pruefe("(SELECT besitzer IS NULL AND freigegeben FROM marketing.video_figuren WHERE kennung = 'tux')",
                    "nicht zurueck"), "haus")


@_OHNE_PG
def test_hoechstens_20_figuren(pg):
    _lauf(pg, "SELECT " + ", ".join(_anlegen(f"fig_{i}", "markeb") for i in range(20)) + ";\n"
          + _wirft(_anlegen("fig_20", "markeb"), FIG_ZAHL)
          + _pruefe(f"{_anlegen('fig_v', 'vibemind', bilder=1, schild=chr(39) * 2)} = 'fig_v'", "andere Marke")
          + _pruefe("(SELECT schild = '' AND bilder = 1 AND quelle = 'ablage' AND NOT freigegeben "
                    "AND besitzer = 'vibemind' FROM marketing.video_figuren WHERE kennung = 'fig_v')", "Zeile falsch")
          + _pruefe("(SELECT schild FROM marketing.video_figuren WHERE kennung = 'fig_0') = 'KI-Figur'",
                    "Schild-Vorgabe")
          + _wirft(_anlegen("tux", "vibemind"), FIG_VERGEBEN)
          + _wirft(_anlegen("fig_0", "vibemind"), FIG_VERGEBEN)
          + _wirft(_anlegen("Fig", "vibemind"), FIG_KENNUNG)
          + _wirft(_anlegen("f" * 31, "vibemind"), FIG_KENNUNG)
          + _wirft(_anlegen("fig_x", "vibemind", bilder=2), FIG_ANGABEN)
          + _wirft(_anlegen("fig_x", "vibemind", fassung="'abc'"), FIG_ANGABEN)
          + _wirft(_anlegen("fig_x", "vibemind", name="' '"), FIG_ANGABEN)
          + _wirft(_anlegen("fig_x", "vibemind", schild="repeat('s', 41)"), FIG_ANGABEN)
          + _wirft(_anlegen("fig_x", "acme"), MARKE)
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = 'fig_x')", "angelegt"),
          "zwanzig")


@_OHNE_PG
def test_konto_stimme_muss_gemeldet_sein(pg):
    meldung = ("'[{\"kennung\": \"AbCdEfGh1234\", \"name\": \"Probe\", \"angaben\": {\"art\": \"premade\", "
               "\"sprache\": \"de\", \"probe\": \"https://beispiel.invalid/probe.mp3\"}}]'::jsonb")
    _lauf(pg, _wirft(_speichern("vibemind", stimme="'konto:AbCdEfGh1234'"), STIMME)
          + _pruefe(f"marketing.video_gemeldet_setzen('stimme', {meldung}) = 1", "Meldung")
          + "SELECT " + _speichern("vibemind", stimme="'konto:AbCdEfGh1234'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->>'stimme' = 'konto:AbCdEfGh1234'", "nicht gespeichert")
          + _pruefe("(SELECT angaben->>'probe' FROM marketing.video_gemeldet WHERE art = 'stimme' "
                    "AND kennung = 'AbCdEfGh1234') = 'https://beispiel.invalid/probe.mp3'", "Angaben")
          + "SELECT " + _speichern("vibemind", stimme="'eigene-b'") + ";\n"
          + _wirft(_speichern("vibemind", stimme="'konto:kurz'"), STIMME)
          + _wirft(_speichern("vibemind", stimme="'konto:AbCdEfGh9999'"), STIMME)
          + _wirft(_speichern("vibemind", stimme="'Gross'"), STIMME)
          + _wirft(_speichern("vibemind", stimme="''"), STIMME)
          + _pruefe(f"{_lesen('vibemind')}->>'stimme' = 'eigene-b'", "Ablehnung hat geschrieben"), "konto")


@_OHNE_PG
def test_gemeldet_ersetzt_und_begrenzt(pg):
    def stimmen(n: int, probe: str = "") -> str:
        return (f"(SELECT jsonb_agg(jsonb_build_object('kennung', 'Stimme' || lpad(i::text, 4, '0'), 'name', "
                f"'S' || i, 'angaben', jsonb_build_object('probe', '{probe}'))) FROM generate_series(1, {n}) i)")

    def eintrag(art: str, roh: str) -> str:
        return _wirft(f"marketing.video_gemeldet_setzen('{art}', '{roh}'::jsonb)", MELDUNG_EINTRAG)

    _lauf(pg, _pruefe(f"marketing.video_gemeldet_setzen('stimme', {stimmen(2)}) = 2", "erste")
          + _pruefe("marketing.video_gemeldet_setzen('stimme', '[{\"kennung\": \"AbCdEfGh1234\", \"name\": \"B\"}]') "
                    "= 1", "zweite")
          + _pruefe("(SELECT array_agg(kennung) FROM marketing.video_gemeldet WHERE art = 'stimme') "
                    "= ARRAY['AbCdEfGh1234']", "nicht ersetzt")
          + _pruefe(f"marketing.video_gemeldet_setzen('stimme', {stimmen(500)}) = 500", "500")
          + _wirft(f"marketing.video_gemeldet_setzen('stimme', {stimmen(501)})", MELDUNG_ZAHL)
          + _wirft(f"marketing.video_gemeldet_setzen('stimme', {stimmen(3, 'http://beispiel.invalid/a.mp3')})",
                   MELDUNG_EINTRAG)
          + eintrag("stimme", '[{"kennung": "Ab Cd Ef Gh", "name": "B"}]')
          + eintrag("stimme", '[{"kennung": "AbCdEfGh1234"}, {"kennung": "AbCdEfGh1234"}]')
          + eintrag("stimme", '[{"kennung": "AbCdEfGh1234", "angaben": {"preis": "1"}}]')
          + eintrag("stimme", '[{"kennung": "AbCdEfGh1234", "angaben": {"sprache": 1}}]')
          + eintrag("stimme", '[{"kennung": "AbCdEfGh1234", "angaben": {"probe": "https://x/' + "a" * 500 + '"}}]')
          + eintrag("stimme", '{"kennung": "AbCdEfGh1234"}')
          + eintrag("stimme", '["AbCdEfGh1234"]')
          + _pruefe("(SELECT count(*) FROM marketing.video_gemeldet WHERE art = 'stimme') = 500",
                    "Ablehnung hat geschrieben")
          # Ordner und Foliensaetze
          + _pruefe("marketing.video_gemeldet_setzen('bild_ordner', '[{\"kennung\": \"bilder_a\"}]') = 1", "Ordner")
          + _pruefe("(SELECT name FROM marketing.video_gemeldet WHERE art = 'bild_ordner') = 'bilder_a'",
                    "Name ohne Angabe")
          + eintrag("bild_ordner", '[{"kennung": "Bilder A"}]')
          + eintrag("code_ordner", '[{"kennung": "code_a", "angaben": {"format": "reel"}}]')
          + _wirft("marketing.video_gemeldet_setzen('code_ordner', (SELECT jsonb_agg(jsonb_build_object('kennung', "
                   "'c' || i)) FROM generate_series(1, 51) i))", MELDUNG_ZAHL)
          + _wirft("marketing.video_gemeldet_setzen('foliensatz', (SELECT jsonb_agg(jsonb_build_object('kennung', "
                   "'s' || i)) FROM generate_series(1, 101) i))", MELDUNG_ZAHL)
          + eintrag("foliensatz", '[{"kennung": "standard"}]')
          + eintrag("foliensatz", '[{"kennung": "erklaer"}]')
          + eintrag("foliensatz", '[{"kennung": "mein_satz", "angaben": {"format": "film"}}]')
          + _wirft("marketing.video_gemeldet_setzen('figur', '[]')", MELDUNG_ART)
          + _pruefe("marketing.video_gemeldet_setzen('stimme', '[]') = 0", "leere Meldung")
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_gemeldet WHERE art = 'stimme') "
                    "AND EXISTS (SELECT 1 FROM marketing.video_gemeldet WHERE art = 'bild_ordner')",
                    "leere Meldung leert nur ihre Art"), "gemeldet")


@_OHNE_PG
def test_foliensatz_haus_oder_gemeldet(pg):
    satz = ("'[{\"kennung\": \"eigener_satz\", \"name\": \"Eigener Satz\", \"angaben\": {\"format\": "
            "\"erklaervideo\", \"fuehrt_zu\": \"Folien im Stil der Marke\"}}]'::jsonb")
    _lauf(pg, "SELECT " + _speichern("vibemind", foliensatz="'standard'") + ";\n"
          + "SELECT " + _speichern("vibemind", foliensatz="'erklaer'") + ";\n"
          + _wirft(_speichern("vibemind", foliensatz="'eigener_satz'"), FOLIENSATZ)
          + _wirft(_speichern("vibemind", foliensatz="'Gross'"), FOLIENSATZ)
          + _pruefe(f"marketing.video_gemeldet_setzen('foliensatz', {satz}) = 1", "Meldung")
          + "SELECT " + _speichern("vibemind", foliensatz="'eigener_satz'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->>'foliensatz' = 'eigener_satz'", "nicht gespeichert")
          + "SELECT " + _speichern("vibemind") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'foliensatz' = 'null'::jsonb", "NULL nicht Vorgabe"), "foliensatz")


@_OHNE_PG
def test_ordner_muster_und_grenze(pg):
    zwanzig = "(SELECT array_agg('o' || i) FROM generate_series(1, 20) i)"
    einundzwanzig = "(SELECT array_agg('o' || i) FROM generate_series(1, 21) i)"
    _lauf(pg, "SELECT " + _speichern("vibemind", bild=zwanzig, code=zwanzig) + ";\n"
          + _pruefe(f"jsonb_array_length({_lesen('vibemind')}->'bild_ordner') = 20", "20")
          + _wirft(_speichern("vibemind", bild=einundzwanzig), ORDNER_ZAHL)
          + _wirft(_speichern("vibemind", code=einundzwanzig), ORDNER_ZAHL)
          + _wirft(_speichern("vibemind", bild="'{\"Bilder A\"}'"), ORDNER_NAME)
          + _wirft(_speichern("vibemind", code="'{\"\"}'"), ORDNER_NAME)
          + _wirft(_speichern("vibemind", bild="ARRAY[NULL]"), ORDNER_NAME)
          + _wirft(_speichern("vibemind", bild=f"'{{{'o' * 31}}}'"), ORDNER_NAME)
          + "SELECT " + _speichern("vibemind", bild="NULL", code="NULL") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'bild_ordner' = '[]'::jsonb "
                    f"AND {_lesen('vibemind')}->'code_ordner' = '[]'::jsonb", "NULL nicht leer"), "ordner")


@_OHNE_PG
def test_skill_setzen(pg):
    _lauf(pg, _pruefe("marketing.video_setup_skill_setzen('vibemind', 'erklaervideo', 'mein_skill', 'Arbeiter')"
                      "->'skills' = '{\"erklaervideo\": \"mein_skill\"}'::jsonb", "gueltig")
          + "SELECT marketing.video_setup_skill_setzen('vibemind', 'reel', 'kurz-1', 'Arbeiter');\n"
          + _wirft("marketing.video_setup_skill_setzen('vibemind', 'podcast', 'standard', 'Arbeiter')", SKILL)
          + _wirft("marketing.video_setup_skill_setzen('vibemind', 'podcast', 'erklaer', 'Arbeiter')", SKILL)
          + _wirft("marketing.video_setup_skill_setzen('vibemind', 'podcast', 'Gross', 'Arbeiter')", SKILL)
          + _wirft("marketing.video_setup_skill_setzen('vibemind', 'film', 'mein_skill', 'Arbeiter')", FORMAT)
          + _wirft("marketing.video_setup_skill_setzen('acme', 'reel', 'mein_skill', 'Arbeiter')", MARKE)
          + _wirft("marketing.video_setup_skill_setzen('vibemind', 'reel', 'mein_skill', '')", OHNE_NAMEN)
          # Speichern laesst die Skills stehen
          + "SELECT " + _speichern("vibemind", foliensatz="'erklaer'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'skills' = "
                    "'{\"erklaervideo\": \"mein_skill\", \"reel\": \"kurz-1\"}'::jsonb", "Skills weg")
          + _pruefe("marketing.video_setup_skill_setzen('vibemind', 'erklaervideo', NULL, 'Arbeiter')->'skills' "
                    "= '{\"reel\": \"kurz-1\"}'::jsonb", "NULL loescht nicht")
          + _pruefe(f"{_lesen('vibemind')}->>'foliensatz' = 'erklaer'", "Setup beruehrt"), "skill")


@_OHNE_PG
def test_vorschlag_anlegen_und_stand(pg):
    _lauf(pg, "CREATE TEMP TABLE v117 AS SELECT marketing.video_figur_vorschlag_anlegen('vibemind', "
          "'Ein Bäcker mit Mütze', 'Erklaervideos', 'etwa 1 Euro', 'Agent') AS id;\n"
          + _pruefe("marketing.video_figuren_fuer('vibemind')->'vorschlaege' @> jsonb_build_array(jsonb_build_object("
                    "'id', (SELECT id FROM v117), 'beschreibung', 'Ein Bäcker mit Mütze', 'wozu', 'Erklaervideos', "
                    "'preis_hinweis', 'etwa 1 Euro', 'von', 'Agent'))", "nicht gelistet")
          + _pruefe("NOT marketing.video_figur_vorschlag_stand((SELECT id FROM v117), 'markeb', 'verworfen', 'B')",
                    "fremde Marke")
          + _wirft("marketing.video_figur_vorschlag_stand((SELECT id FROM v117), 'vibemind', 'offen', 'B')",
                   VORSCHLAG_STAND)
          + _pruefe("marketing.video_figur_vorschlag_stand((SELECT id FROM v117), 'vibemind', 'verworfen', 'B')",
                    "verwerfen")
          + _pruefe("NOT marketing.video_figur_vorschlag_stand((SELECT id FROM v117), 'vibemind', 'erledigt', 'B')",
                    "zweimal")
          + _pruefe("marketing.video_figuren_fuer('vibemind')->'vorschlaege' = '[]'::jsonb", "verworfen gelistet")
          + _wirft("marketing.video_figur_vorschlag_anlegen('vibemind', ' ', '', '', 'Agent')", VORSCHLAG_ANGABEN)
          + _wirft("marketing.video_figur_vorschlag_anlegen('vibemind', repeat('x', 1001), '', '', 'Agent')",
                   VORSCHLAG_ANGABEN)
          + _wirft("marketing.video_figur_vorschlag_anlegen('acme', 'x', '', '', 'Agent')", MARKE)
          + "SELECT marketing.video_figur_vorschlag_anlegen('vibemind', 'v' || i, NULL, NULL, 'Agent') "
            "FROM generate_series(1, 20) i;\n"
          + _wirft("marketing.video_figur_vorschlag_anlegen('vibemind', 'zu viel', '', '', 'Agent')", VORSCHLAG_ZAHL)
          + _pruefe("marketing.video_figur_vorschlag_anlegen('markeb', 'andere Marke', '', '', 'Agent') IS NOT NULL",
                    "Grenze je Marke"), "vorschlag")


@_OHNE_PG
def test_figuren_fuer(pg):
    _lauf(pg, f"SELECT {_anlegen('fig_b', 'markeb')}, {_anlegen('fig_v', 'vibemind')};\n"
          + "SELECT marketing.video_figur_freigabe_setzen('fig_b', 'markeb', true, 'Betreiber');\n"
          + _pruefe("(SELECT array_agg(e->>'kennung' ORDER BY e->>'kennung') FROM jsonb_array_elements("
                    "marketing.video_figuren_fuer('vibemind')->'waehlbar') e) = ARRAY['fig_b', 'tux']", "waehlbar")
          + _pruefe("(SELECT e->>'besitzer' FROM jsonb_array_elements(marketing.video_figuren_fuer('vibemind')"
                    "->'waehlbar') e WHERE e->>'kennung' = 'fig_b') = 'markeb'", "besitzer fehlt")
          + _pruefe("(SELECT array_agg(e->>'kennung') FROM jsonb_array_elements("
                    "marketing.video_figuren_fuer('vibemind')->'eigene') e) = ARRAY['fig_v']", "eigene")
          + _pruefe("marketing.video_figuren_fuer('vibemind')->'eigene'->0 ?& ARRAY['kennung', 'name', 'schild', "
                    "'nennung', 'quelle', 'fassung', 'bilder', 'freigegeben', 'gewaehlt_von']", "Felder")
          + _pruefe("jsonb_typeof(marketing.video_figuren_fuer('acme')->'eigene') = 'array' "
                    "AND marketing.video_figuren_fuer('acme')->'vorschlaege' = '[]'::jsonb", "leer"), "fuer")


@_OHNE_PG
def test_clip_figur_setzen(pg):
    _lauf(pg, WERK_SQL + "CREATE TEMP TABLE s117 AS SELECT pg_temp.werk117('p117c') AS s;\n"
          + "CREATE TEMP TABLE z117 AS SELECT to_jsonb(x) - 'figur' AS z FROM marketing.video_szenen x "
            "WHERE id = (SELECT s FROM s117);\n"
          + _pruefe("(SELECT figur IS NULL FROM marketing.video_szenen WHERE id = (SELECT s FROM s117))", "Vorgabe")
          + _pruefe("marketing.video_clip_figur_setzen((SELECT s FROM s117), "
                    "(SELECT variante FROM marketing.video_szenen WHERE id = (SELECT s FROM s117)), 'tux')", "setzen")
          + _pruefe("(SELECT figur = 'tux' FROM marketing.video_szenen WHERE id = (SELECT s FROM s117))", "nicht da")
          + _pruefe("(SELECT to_jsonb(x) - 'figur' FROM marketing.video_szenen x WHERE id = (SELECT s FROM s117)) "
                    "= (SELECT z FROM z117)", "mehr als die Figur geaendert")
          + _pruefe("NOT marketing.video_clip_figur_setzen((SELECT s FROM s117), 99, 'fig_b') "
                    "AND NOT marketing.video_clip_figur_setzen((SELECT s FROM s117), "
                    "(SELECT variante FROM marketing.video_szenen WHERE id = (SELECT s FROM s117)), 'Gross') "
                    "AND NOT marketing.video_clip_figur_setzen(md5('unbekannt')::uuid, 0, 'tux')", "angenommen")
          + _pruefe("marketing.video_clip_figur_setzen((SELECT s FROM s117), "
                    "(SELECT variante FROM marketing.video_szenen WHERE id = (SELECT s FROM s117)), NULL)", "NULL")
          + _pruefe("(SELECT figur IS NULL FROM marketing.video_szenen WHERE id = (SELECT s FROM s117))",
                    "NULL nicht gesetzt"), "clip")


@_OHNE_PG
def test_marke_loeschen_raeumt_auf(pg):
    _lauf(pg, f"SELECT {_anlegen('fig_b', 'markeb')}, {_anlegen('fig_v', 'vibemind')};\n"
          + "SELECT marketing.video_figur_freigabe_setzen('fig_b', 'markeb', true, 'Betreiber');\n"
          + "SELECT marketing.video_figur_besitzer_setzen('tux', 'markeb', false, 'Betreiber');\n"
          + "SELECT " + _speichern("markeb", figur="'tux'") + ";\n"
          + "SELECT " + _speichern("vibemind", figur="'fig_b'") + ";\n"
          + "SELECT marketing.video_figur_vorschlag_anlegen('markeb', 'x', '', '', 'Agent');\n"
          + "SELECT marketing.video_figur_vorschlag_anlegen('vibemind', 'y', '', '', 'Agent');\n"
          + "CREATE TEMP TABLE l117 AS SELECT marketing.pult_mandant_loeschen('markeb', 'markeb', 'Betreiber') AS r;\n"
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'markeb')", "Marke da")
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_setup WHERE mandant = 'markeb')", "Setup da")
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_figur_vorschlaege WHERE mandant = 'markeb') "
                    "AND EXISTS (SELECT 1 FROM marketing.video_figur_vorschlaege WHERE mandant = 'vibemind')",
                    "Vorschlaege")
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = 'fig_b') "
                    "AND EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = 'fig_v')", "Ablage-Figuren")
          + _pruefe("(SELECT figur FROM marketing.video_setup WHERE mandant = 'vibemind') IS NULL",
                    "Wahl zeigt auf geloeschte Figur")
          + _pruefe(f"{_lesen('vibemind')}->'figur' = 'null'::jsonb "
                    f"AND {_lesen('vibemind')}->'hinweise' = '[\"figur_nicht_mehr_erlaubt\"]'::jsonb", "kein Hinweis")
          + "SELECT " + _speichern("vibemind") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'hinweise' = '[]'::jsonb", "Hinweis nach Speichern")
          + _pruefe("(SELECT besitzer IS NULL AND freigegeben FROM marketing.video_figuren WHERE kennung = 'tux')",
                    "tux nicht frei")
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_figuren WHERE besitzer = 'markeb')", "Besitzer bleibt")
          + _pruefe("NOT ((SELECT r FROM l117) ?| ARRAY['video_setup', 'video_figuren', 'video_figur_vorschlaege']) "
                    "AND (SELECT r->>'mandant' FROM l117) = 'markeb'", "Antwort hat neue Schluessel")
          + _pruefe("current_setting('session_replication_role') = 'origin'", "replica bleibt"), "marke-loeschen")


@_OHNE_PG
def test_rechte(pg):
    teile = []
    for sig in NEU.values():
        teile += [f"NOT has_function_privilege('{r}', '{sig}', 'EXECUTE')" for r in ROLLEN]
    for t in TABELLEN:
        teile += [f"NOT has_table_privilege('{r}', 'marketing.{t}', 'SELECT')" for r in ROLLEN]
    _lauf(pg, _pruefe(" AND ".join(teile), "Rechte zu weit"), "rechte")
