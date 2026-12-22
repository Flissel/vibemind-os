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
    "video_foliensatz_sichtbar": "marketing.video_foliensatz_sichtbar(text, text)",
    "video_setup_speichern": "marketing.video_setup_speichern(text, text, text, boolean, text, text)",
    "video_setup_ordner_zuteilen": "marketing.video_setup_ordner_zuteilen(text, text[], text[], text)",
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
    "video_foliensatz_sichtbar": "(p_mandant text, p_name text) RETURNS boolean",
    "video_setup_lesen": "(p_mandant text) RETURNS jsonb",
    "video_setup_speichern": ("(p_mandant text, p_foliensatz text, p_figur text, p_ohne_figur boolean, p_stimme text,\n"
                              "    p_von text) RETURNS jsonb"),
    "video_setup_ordner_zuteilen": ("(p_mandant text, p_bild_ordner text[], p_code_ordner text[],\n"
                                    "    p_von text) RETURNS jsonb"),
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
# Ein frueher Stand dieses Zweigs legte video_setup_speichern mit acht Parametern (mit den Ordnern) an; 117 raeumt
# sie ab, bevor die neue entsteht. Das einzige DROP in 117.
ALT_SPEICHERN = "marketing.video_setup_speichern(text, text, text, boolean, text, text[], text[], text)"
ALT_DROP = f"DROP FUNCTION IF EXISTS {ALT_SPEICHERN};"
# Aufgabe 3c: 'allgemein' heisst in der Meldung der Skills "fuer alle Marken"; keine Marke darf so heissen
SPERRE = "mandanten_id_nicht_allgemein"
SPERRE_DROP = f"ALTER TABLE marketing.mandanten DROP CONSTRAINT IF EXISTS {SPERRE};"
SPERRE_ADD = f"ALTER TABLE marketing.mandanten ADD CONSTRAINT {SPERRE}\n  CHECK (id <> 'allgemein');"
ALLGEMEIN_DA = ("Eine Marke trägt die Kennung allgemein. Dieser Name ist für Skills aller Marken reserviert. "
                "117 wird nicht eingespielt.")   # ohne Semikolon: die Saetze werden bis zum ; gelesen
# Kopf: welche vorhandenen Tabellen 117 wie sperrt (gemessen: test_sperren_wie_im_kopf_*)
KOPF_SPERREN = (
    "-- Sperren an vorhandenen Tabellen; jede gilt vom Befehl bis COMMIT, also bis zum Ende von 117:\n"
    "--   ACCESS EXCLUSIVE (auch Lesen wartet): marketing.video_szenen ab ADD COLUMN figur (auch beim zweiten Lauf, wenn\n"
    "--   die Spalte schon da ist), marketing.mandanten erst ab der Regel mandanten_id_nicht_allgemein, den letzten\n"
    "--   Anweisungen vor COMMIT. SHARE ROW EXCLUSIVE (Schreiben wartet, Lesen nicht): marketing.mandanten durch die\n"
    "--   Fremdschluessel von video_figuren, video_setup und video_figur_vorschlaege, nur beim ersten Lauf (danach legt\n"
    "--   CREATE TABLE IF NOT EXISTS nichts an). Die Pruefung 0) liest mandanten nur.\n"
    "-- Sperrfrist: lock_timeout 5 s wie 116; laeuft sie bei einem Befehl ab, bricht 117 als Ganzes ab und kann\n"
    "--   wiederholt werden. Das Zeitfenster zum Einspielen nach der ganzen Migration waehlen: bis COMMIT warten Arbeiter,\n"
    "--   die video_szenen schreiben oder lesen, am Ende auch jedes Lesen der Marken.\n"
    "-- Verklemmung: 117 haelt video_szenen exklusiv und verlangt zuletzt die exklusive Sperre an den Marken; "
    "haelt eine\n"
    "--   andere Transaktion eine Marke und wartet auf video_szenen, bricht die Datenbank eine der beiden ab "
    "(Deadlock),\n"
    "--   nichts bleibt halb, und 117 laesst sich wiederholen.")
# gemessen in pg_locks der eigenen Sitzung, vor COMMIT, nur Tabellen, die es vor 117 gab
SPERREN_ERSTER_LAUF = ["marketing.mandanten AccessExclusiveLock", "marketing.mandanten AccessShareLock",
                       "marketing.mandanten ShareRowExclusiveLock", "marketing.video_szenen AccessExclusiveLock"]
SPERREN_ZWEITER_LAUF = ["marketing.mandanten AccessExclusiveLock", "marketing.mandanten AccessShareLock",
                        "marketing.video_szenen AccessExclusiveLock"]
SPERREN_SQL = (
    "SELECT 'SPERRE ' || c.oid::regclass::text || ' ' || l.mode AS x FROM pg_locks l "
    "JOIN pg_class c ON c.oid = l.relation WHERE l.pid = pg_backend_pid() AND l.locktype = 'relation' "
    "AND c.relnamespace IN ('marketing'::regnamespace, 'auftrag'::regnamespace) AND c.relkind IN ('r', 'p') "
    "AND c.relname NOT IN ('video_figuren', 'video_setup', 'video_gemeldet', 'video_figur_vorschlaege') ORDER BY 1;")


def _sperren(pg, datei: Path) -> list[str]:
    """Rumpf der Datei (ohne BEGIN/COMMIT) in einer Transaktion, dann die eigenen Sperren an vorhandenen Tabellen;
    ROLLBACK. -> ["<tabelle> <modus>", ...]"""
    rumpf = "\n".join(z for z in datei.read_text(encoding="utf-8").splitlines() if z.strip() not in ("BEGIN;", "COMMIT;"))
    aus = pg.ausfuehren("BEGIN;\n" + rumpf + "\n" + SPERREN_SQL + "\nROLLBACK;\n")
    return [z.strip().removeprefix("SPERRE ") for z in aus.splitlines() if "SPERRE " in z and "||" not in z]


KOPF_FRUEHER = ("-- Lief eine fruehere Fassung von 117 schon festgeschrieben in dieser Datenbank, zuerst den Rueckweg "
                "einspielen:\n--   sonst fehlen an video_setup die Spalten ordner_von und ordner_am (die Tabelle "
                "entsteht mit IF NOT EXISTS).")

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
          FIG_HAUS, VORSCHLAG_ANGABEN, VORSCHLAG_ZAHL, VORSCHLAG_STAND, ALLGEMEIN_DA)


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
    # DROP nur zweimal: die Alt-Signatur vor dem Anlegen der neuen, die Sperre vor ihrem erneuten Anlegen (wie 086)
    assert code.count(ALT_DROP) == 1
    assert code.index(ALT_DROP) < code.index("CREATE OR REPLACE FUNCTION marketing.video_setup_speichern(")
    assert code.count(SPERRE_DROP) == 1 and code.count(SPERRE_ADD) == 1
    assert code.index(SPERRE_DROP) < code.index(SPERRE_ADD)
    assert not re.search(r"\b(DROP|TRUNCATE|RENAME)\b", code.replace(ALT_DROP, "", 1).replace(SPERRE_DROP, "", 1))
    for t in TABELLEN:
        assert f"CREATE TABLE IF NOT EXISTS marketing.{t} (" in code, t
    assert code.count("ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS figur text;") == 1
    # figur_verloren steht gleich in CREATE TABLE (117 ist noch nirgends eingespielt)
    setup = code[code.index("CREATE TABLE IF NOT EXISTS marketing.video_setup ("):]
    assert re.search(r"^\s+figur_verloren\s+text,$", setup.split(");", 1)[0], flags=re.MULTILINE)
    assert re.search(r"^\s+ordner_von\s+text,$", setup.split(");", 1)[0], flags=re.MULTILINE)
    assert re.search(r"^\s+ordner_am\s+timestamptz,$", setup.split(");", 1)[0], flags=re.MULTILINE)
    assert len(re.findall(r"\bALTER\s+TABLE\b", code)) == 3                 # Spalte figur, Sperre weg und wieder an
    # der Startwert ueberschreibt beim zweiten Lauf nichts (ein eingetragener Besitzer bleibt); ausserhalb der
    # Funktionen schreibt 117 nur diese eine Zeile
    oben = _ohne_rumpfe(_sql())
    einfuegen = re.findall(r"INSERT\s+INTO\s+marketing\.video_figuren\b.*?;", oben, flags=re.DOTALL)
    assert len(einfuegen) == 1 and einfuegen[0].rstrip(";").rstrip().endswith("ON CONFLICT (kennung) DO NOTHING")
    assert not re.search(r"^\s*(UPDATE|DELETE)\b", oben, flags=re.MULTILINE)
    assert len(re.findall(r"\bINSERT\b", oben)) == 1


def test_sperre_allgemein_pruefung_vorn_regel_am_ende():
    """Gibt es schon eine Marke 'allgemein', bricht 117 mit einem festen Satz ab, bevor irgendetwas angelegt wird
    (sonst scheiterte 117 erst am CHECK mit dessen rohem Text). Die Regel selbst kommt zuletzt, direkt vor COMMIT:
    ihre ACCESS EXCLUSIVE-Sperre an den Marken gilt bis COMMIT und soll so kurz wie moeglich sein (Fix-Runde 1).
    Die Kennung einer Marke aendert 117 nirgends."""
    s = _sql()
    code = _ohne_kommentare(s)
    pruefung = ("DO $$ BEGIN\n  IF EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'allgemein') THEN\n"
                f"    RAISE EXCEPTION '{ALLGEMEIN_DA}';\n  END IF;\nEND $$;")
    assert code.count(pruefung) == 1
    zeilen = _code_zeilen(s)
    assert zeilen[2:7] == [z.strip() for z in pruefung.splitlines()]        # direkt nach BEGIN und lock_timeout
    oben = _ohne_rumpfe(s)
    ddl = [m.start() for m in re.finditer(r"^(CREATE|ALTER|DROP|INSERT|REVOKE)\b", oben, flags=re.MULTILINE)]
    regel_drop, regel_add = oben.index(SPERRE_DROP), oben.index(SPERRE_ADD)
    assert oben.index("DO $$ $$;") < min(ddl)                              # die Pruefung vor allem DDL
    assert regel_drop < regel_add
    assert [p for p in ddl if p > regel_drop] == [regel_add]              # nach der letzten anderen Anweisung
    assert _code_zeilen(s.split(SPERRE_ADD, 1)[1]) == ["COMMIT;"]           # direkt vor COMMIT
    assert not re.search(r"\bSET\s+id\b", code, flags=re.IGNORECASE)
    # der Kommentar direkt ueber der Regel sagt, warum (allgemein) und warum am Ende (Sperre bis COMMIT)
    davor = s[:s.index(SPERRE_DROP)].rstrip("\n").splitlines()
    kommentar = []
    while davor and davor[-1].startswith("--"):
        kommentar.insert(0, davor.pop()[2:].strip())
    text = " ".join(kommentar)
    assert "allgemein" in text and "am Ende" in text and "COMMIT" in text, text


def test_kopf_nennt_die_sperren():
    s = _sql()
    kopf = s[:s.index("\nBEGIN;\n")]
    assert kopf.count(KOPF_SPERREN) == 1
    assert "kurz" not in KOPF_SPERREN and "sperren Tabellen kurz" not in kopf
    assert kopf.endswith(KOPF_SPERREN)                                    # letzter Absatz des Kopfs, wie vorher


def test_kopf_nennt_rueckweg_vor_frueherer_fassung():
    s = _sql()
    kopf = s[:s.index("\nBEGIN;\n")]
    assert kopf.count(KOPF_FRUEHER) == 1
    # bei den RUNBOOK-Zeilen: direkt nach der Regel zur Loesch-Funktion (Zeilen 2 bis 4)
    assert kopf.splitlines()[4:6] == KOPF_FRUEHER.splitlines()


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


def test_saetze_nennen_keine_marke():
    """Eine Marke erfaehrt nie, welche anderen es gibt: jede Ablehnung der neuen Funktionen ist ein fester Satz ohne
    Platzhalter (die Loesch-Funktion ist woertlich 110 und laeuft nur fuer den Betreiber)."""
    s = _sql()
    code = _ohne_kommentare(s.replace(_definition(s, LOESCHEN), ""))
    raises = re.findall(r"RAISE EXCEPTION ([^;]*);", code)
    assert raises and all(re.fullmatch(r"'[^'%]*'", r) for r in raises), raises
    # Hinweise beim Lesen sind feste Woerter
    lesen = _definition(s, "video_setup_lesen")
    assert sorted(set(re.findall(r'\["(\w+)"\]', lesen))) == ["figur_nicht_mehr_erlaubt", "foliensatz_nicht_gemeldet",
                                                               "skill_nicht_gemeldet", "stimme_nicht_gemeldet"]
    # gesperrte Figuren: nur Kennungen von Figuren des Hauses, nie ein Besitzer, nach derselben Regel wie nutzbar
    assert "'figuren_gesperrt', v_gesperrt" in lesen and lesen.count("'figuren_gesperrt'") == 2
    assert "quelle = 'haus' AND NOT marketing.video_figur_nutzbar(kennung, p_mandant)" in lesen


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
    # nach der Loesch-Funktion nur noch die Regel an den Marken (am Ende, s. test_sperre_allgemein_...) und COMMIT
    assert _code_zeilen(s.split(_definition(s, LOESCHEN), 1)[1]) == [
        SPERRE_DROP, *[z.strip() for z in SPERRE_ADD.splitlines()], "COMMIT;"]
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
    assert "'ordner_von'" in v and "'ordner_am'" in v
    assert v.count("'[\"figur_nicht_mehr_erlaubt\"]'::jsonb") >= 3                 # Freigabe, Loeschen, Marke weg
    for hinweis in ("foliensatz_nicht_gemeldet", "skill_nicht_gemeldet", "stimme_nicht_gemeldet"):
        assert hinweis in v, hinweis
    # Fix-Welle: gesperrte Figuren des Hauses (fuer die andere Marke da, beim Besitzer nicht, nie eine hochgeladene),
    # eine nicht mehr gemeldete Stimme bleibt beim unveraenderten Speichern, eine neue nicht
    assert "->'figuren_gesperrt'" in v and "'[\"tux\"]'::jsonb" in v and "? 'p117_fig'" in v
    assert "'konto:P117Probe0003'" in v and "'stimme_nicht_gemeldet'" in v
    for name, sig in NEU.items():
        assert f"('{sig}', '" in v, name                                       # Liste fuer to_regprocedure
        assert v.count(f"marketing.{name}(") >= 2, name                         # Dasein und Wirkung
    for rolle in ROLLEN:
        assert f"'{rolle}'" in v, rolle
    assert f"marketing.{LOESCHEN}(" in v
    assert "INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung_stand)" in v
    # Sperre der Kennung allgemein: da, wirkt (eigener Block mit EXCEPTION), und keine solche Marke
    assert f"conname = '{SPERRE}'" in v
    assert "VALUES ('allgemein'" in v and "EXCEPTION WHEN check_violation THEN" in v
    assert "WHERE id = 'allgemein'" in v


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
               stimme: str = "NULL", von: str = "'Betreiber'") -> str:
    """Aufruf von video_setup_speichern; die Werte sind SQL (Zeichenketten mit Anfuehrungszeichen)."""
    return f"marketing.video_setup_speichern('{mandant}', {foliensatz}, {figur}, {ohne}, {stimme}, {von})"


def _zuteilen(mandant: str, bild: str = "'{}'", code: str = "'{}'", von: str = "'Betreiber'") -> str:
    """Aufruf von video_setup_ordner_zuteilen (Ausroll-Weg); die Werte sind SQL."""
    return f"marketing.video_setup_ordner_zuteilen('{mandant}', {bild}::text[], {code}::text[], {von})"


def _ordner_melden(art: str, namen) -> str:
    eintraege = ", ".join(f'{{"kennung": "{n}"}}' for n in namen)
    return f"SELECT marketing.video_gemeldet_setzen('{art}', '[{eintraege}]'::jsonb);\n"


def _saetze_melden(*saetze: tuple[str, str]) -> str:
    """Meldung der Foliensaetze: je (Name, mandant), Format reel."""
    eintraege = ", ".join(f'{{"kennung": "{n}", "angaben": {{"format": "reel", "mandant": "{m}"}}}}'
                          for n, m in saetze)
    return f"SELECT marketing.video_gemeldet_setzen('foliensatz', '[{eintraege}]'::jsonb);\n"


def _anlegen(kennung: str, besitzer: str, bilder: int = 3, schild: str = "NULL", fassung: str = "repeat('a', 64)",
             name: str | None = None) -> str:
    name_sql = f"'Figur {kennung}'" if name is None else name
    return (f"marketing.video_figur_anlegen('{kennung}', {name_sql}, '{besitzer}', {bilder}::smallint, {fassung}, "
            f"{schild}, 'Betreiber')")


def _lesen(mandant: str) -> str:
    return f"marketing.video_setup_lesen('{mandant}')"


LEER = ('\'{"foliensatz": null, "figur": null, "ohne_figur": false, "stimme": null, "bild_ordner": [], '
        '"code_ordner": [], "skills": {}, "hinweise": [], "figuren_gesperrt": []}\'::jsonb')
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
def test_marke_allgemein_gesperrt(pg):
    """Nach 117 (hier zweimal eingespielt): eine Marke 'allgemein' scheitert am CHECK, eine andere Kennung geht;
    genau eine Regel dieses Namens."""
    anlegen = "INSERT INTO marketing.mandanten (id, name) VALUES ('{id}', 'Probe')"
    _lauf(pg, "DO $$ DECLARE c text; BEGIN\n"
              f"  {anlegen.format(id='allgemein')};\n"
              "  RAISE EXCEPTION 'angenommen: allgemein';\n"
              "EXCEPTION WHEN check_violation THEN\n"
              "  GET STACKED DIAGNOSTICS c = CONSTRAINT_NAME;\n"
              f"  IF c IS DISTINCT FROM '{SPERRE}' THEN RAISE; END IF;\nEND $$;\n"
              + anlegen.format(id="allgemeiner") + ";\n"
              + _pruefe("EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'allgemeiner')", "andere Kennung"),
          "allgemein")
    zahl = pg.ausfuehren("SELECT count(*) FROM pg_constraint "
                         f"WHERE conrelid = 'marketing.mandanten'::regclass AND conname = '{SPERRE}';")
    assert re.findall(r"^\s*(\d+)\s*$", zahl, flags=re.MULTILINE) == ["1"]


@_OHNE_PG
def test_sperren_wie_im_kopf_zweiter_lauf(pg):
    """117 ist hier schon eingespielt: ein weiterer Lauf nimmt keine Sperre der Fremdschluessel mehr, aber weiter
    ACCESS EXCLUSIVE an video_szenen (ADD COLUMN IF NOT EXISTS) und an den Marken (Regel am Ende)."""
    assert _sperren(pg, M117) == SPERREN_ZWEITER_LAUF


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
          + _speichern("vibemind", "'erklaer'", "'tux'", "false", "'standard'") + " AS r;\n"
          + _pruefe(f"(SELECT r FROM r117) = {_lesen('vibemind')}", "Rueckgabe ungleich lesen")
          + _pruefe(f"{_lesen('vibemind')} = jsonb_build_object('foliensatz', 'erklaer', 'figur', {TUX}, "
                    "'ohne_figur', false, 'stimme', 'standard', 'bild_ordner', '[]'::jsonb, "
                    "'code_ordner', '[]'::jsonb, 'skills', '{}'::jsonb, 'hinweise', '[]'::jsonb, "
                    "'figuren_gesperrt', '[]'::jsonb)", "gelesen falsch")
          + _pruefe(f"{_lesen('vibemind')}->'figur'->>'kennung' = 'tux'", "figur.kennung")
          + _pruefe("(SELECT geaendert_von = 'Betreiber' AND ordner_von IS NULL AND ordner_am IS NULL "
                    "FROM marketing.video_setup WHERE mandant = 'vibemind')", "geaendert_von oder ordner_von")
          # zweites Speichern ueberschreibt alles ausser skills und Ordnern; NULL heisst Vorgabe
          + "SELECT " + _speichern("vibemind", ohne="true") + ";\n"
          + _pruefe(f"{_lesen('vibemind')} = {LEER} || '{{\"ohne_figur\": true}}'::jsonb", "zweites Speichern")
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


def _stimme_melden(*kennungen: str) -> str:
    eintraege = ", ".join(f'{{"kennung": "{k}", "name": "Probe"}}' for k in kennungen)
    return f"SELECT marketing.video_gemeldet_setzen('stimme', '[{eintraege}]'::jsonb);\n"


@_OHNE_PG
def test_konto_stimme_nicht_mehr_gemeldet(pg):
    """Fix-Welle G2: eine gewaehlte Stimme des Kontos, die der PC nicht mehr meldet, bleibt stehen und traegt den
    Hinweis stimme_nicht_gemeldet. Unveraendert wieder speichern geht (die Marke aendert etwas anderes); eine neue
    Wahl muss gemeldet sein, auch die Stimme einer anderen Marke."""
    _lauf(pg, _stimme_melden("AbCdEfGh1234")
          + "SELECT " + _speichern("vibemind", stimme="'konto:AbCdEfGh1234'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'hinweise' = '[]'::jsonb", "Hinweis, obwohl gemeldet")
          + _stimme_melden("ZyXwVu987654")
          + _pruefe(f"{_lesen('vibemind')}->>'stimme' = 'konto:AbCdEfGh1234' "
                    f"AND {_lesen('vibemind')}->'hinweise' = '[\"stimme_nicht_gemeldet\"]'::jsonb", "kein Hinweis")
          + _pruefe(f"{_lesen('markeb')}->'hinweise' = '[]'::jsonb", "Hinweis bei anderer Marke")
          # unveraendert: angenommen, der Hinweis bleibt, die andere Aenderung gilt
          + "SELECT " + _speichern("vibemind", foliensatz="'erklaer'", stimme="'konto:AbCdEfGh1234'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->>'foliensatz' = 'erklaer' "
                    f"AND {_lesen('vibemind')}->'hinweise' = '[\"stimme_nicht_gemeldet\"]'::jsonb", "unveraendert")
          # neu und nicht gemeldet: abgelehnt, auch die gespeicherte Stimme einer anderen Marke
          + _wirft(_speichern("vibemind", stimme="'konto:AbCdEfGh9999'"), STIMME)
          + _wirft(_speichern("markeb", stimme="'konto:AbCdEfGh1234'"), STIMME)
          # nach einem Wechsel ist die alte Stimme neu: abgelehnt
          + "SELECT " + _speichern("vibemind", stimme="'standard'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'hinweise' = '[]'::jsonb", "Hinweis nach Wechsel")
          + _wirft(_speichern("vibemind", stimme="'konto:AbCdEfGh1234'"), STIMME)
          # wieder gemeldet: kein Hinweis
          + "SELECT " + _speichern("vibemind", stimme="'konto:ZyXwVu987654'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'hinweise' = '[]'::jsonb", "Hinweis bei gemeldeter Stimme"),
          "stimme_weg")


@_OHNE_PG
def test_konto_stimme_hinweis_nach_den_anderen(pg):
    """Reihenfolge der Hinweise: Figur, Foliensatz, Skill, Stimme."""
    _lauf(pg, _stimme_melden("AbCdEfGh1234") + _saetze_melden(("satz_v", "vibemind"))
          + "SELECT " + _speichern("vibemind", foliensatz="'satz_v'", stimme="'konto:AbCdEfGh1234'") + ";\n"
          + "SELECT marketing.video_setup_skill_setzen('vibemind', 'reel', 'satz_v', 'Betreiber');\n"
          + _stimme_melden() + _saetze_melden()
          + _pruefe(f"{_lesen('vibemind')}->'hinweise' = "
                    "'[\"foliensatz_nicht_gemeldet\", \"skill_nicht_gemeldet\", \"stimme_nicht_gemeldet\"]'::jsonb",
                    "Reihenfolge"), "stimme_reihe")


@_OHNE_PG
def test_figuren_gesperrt(pg):
    """Fix-Welle W2: figuren_gesperrt nennt die Figuren des Hauses, die die Marke nicht nutzen darf (Regel wie
    video_figur_nutzbar), mit und ohne Zeile. Nie eine hochgeladene Figur einer anderen Marke, nie ein Besitzer."""
    haus = ("INSERT INTO marketing.video_figuren (kennung, name, besitzer, freigegeben, quelle, bilder, angelegt_von) "
            "VALUES ('anker', 'Anker', 'markeb', false, 'haus', 3, 'Probe');\n")
    _lauf(pg, f"SELECT {_anlegen('fig_b', 'markeb')};\n"
          + _pruefe(f"{_lesen('vibemind')}->'figuren_gesperrt' = '[]'::jsonb", "ohne Besitzer gesperrt")
          # tux gehoert markeb, freigegeben; dann zurueckgenommen
          + "SELECT " + _speichern("vibemind", figur="'tux'") + ";\n"
          + "SELECT marketing.video_figur_besitzer_setzen('tux', 'markeb', true, 'Betreiber');\n"
          + _pruefe(f"{_lesen('vibemind')}->'figuren_gesperrt' = '[]'::jsonb", "freigegeben gesperrt")
          + "SELECT marketing.video_figur_freigabe_setzen('tux', 'markeb', false, 'Betreiber');\n"
          + _pruefe(f"{_lesen('vibemind')}->'figuren_gesperrt' = '[\"tux\"]'::jsonb "
                    f"AND {_lesen('vibemind')}->'figur' = 'null'::jsonb", "tux nicht gesperrt")
          + _pruefe(f"{_lesen('markeb')}->'figuren_gesperrt' = '[]'::jsonb", "beim Besitzer gesperrt")
          + _pruefe(f"{_lesen('unbekannt')}->'figuren_gesperrt' = '[\"tux\"]'::jsonb", "ohne Zeile")
          + haus
          + _pruefe(f"{_lesen('vibemind')}->'figuren_gesperrt' = '[\"anker\", \"tux\"]'::jsonb", "sortiert")
          + _pruefe(f"{_lesen('acme')}->'figuren_gesperrt' = '[\"anker\", \"tux\"]'::jsonb", "inaktive Marke")
          # nie die hochgeladene Figur einer anderen Marke, nie ihr Besitzer
          + _pruefe(f"strpos({_lesen('vibemind')}::text, 'fig_b') = 0 "
                    f"AND strpos({_lesen('vibemind')}::text, 'markeb') = 0", "fremde Figur oder Besitzer"), "gesperrt")


# verify_117 muss die Neuerungen der Fix-Welle fangen: je Fassung ersetzt ein Stellvertreter die echte Funktion
# (umbenannt, in der Transaktion) und verhaelt sich wie vor der Fix-Welle.
_LESEN_ALT = ("ALTER FUNCTION marketing.video_setup_lesen(text) RENAME TO video_setup_lesen_echt;\n"
              "CREATE FUNCTION marketing.video_setup_lesen(p text) RETURNS jsonb LANGUAGE sql AS $f$ "
              "SELECT {ersatz} FROM marketing.video_setup_lesen_echt(p) AS t(r) $f$;\n"
              "REVOKE ALL ON FUNCTION marketing.video_setup_lesen(text) FROM PUBLIC;\n")
_SPEICHERN_ALT = (
    "ALTER FUNCTION marketing.video_setup_speichern(text, text, text, boolean, text, text) "
    "RENAME TO video_setup_speichern_echt;\n"
    "CREATE FUNCTION marketing.video_setup_speichern(a text, b text, c text, d boolean, e text, f text) RETURNS jsonb "
    "LANGUAGE plpgsql AS $f$ BEGIN\n"
    "  IF e ~ '^konto:' AND NOT EXISTS (SELECT 1 FROM marketing.video_gemeldet WHERE art = 'stimme' "
    "AND kennung = substr(e, 7)) THEN RAISE EXCEPTION 'Video-Setup: Unbekannte Stimme.'; END IF;\n"
    "  RETURN marketing.video_setup_speichern_echt(a, b, c, d, e, f);\nEND $f$;\n"
    "REVOKE ALL ON FUNCTION marketing.video_setup_speichern(text, text, text, boolean, text, text) FROM PUBLIC;\n")


@_OHNE_PG
@pytest.mark.parametrize("alt", [
    _LESEN_ALT.format(ersatz="r - 'figuren_gesperrt'"),
    _LESEN_ALT.format(ersatz="jsonb_set(r, '{figuren_gesperrt}', '[]'::jsonb)"),
    _LESEN_ALT.format(ersatz="jsonb_set(r, '{hinweise}', (r->'hinweise') - 'stimme_nicht_gemeldet')"),
    _SPEICHERN_ALT,
], ids=["ohne_feld", "feld_leer", "ohne_stimm_hinweis", "speichern_alt"])
def test_verify_117_faengt_fehlende_neuerungen(pg, alt):
    rumpf = "\n".join(z for z in _verify().splitlines() if z.strip() not in ("BEGIN;", "ROLLBACK;"))
    with pytest.raises(RuntimeError, match=r"verify_117: \([45]\)"):
        pg.ausfuehren("BEGIN;\n" + alt + rumpf + "\nROLLBACK;\n")
    # Gegenprobe: derselbe Stellvertreter ohne Aenderung laesst verify_117 durch (es liegt an der Aenderung)
    if alt.startswith("ALTER FUNCTION marketing.video_setup_lesen("):
        assert "verify_117 ok" in pg.ausfuehren("BEGIN;\n" + _LESEN_ALT.format(ersatz="r") + rumpf + "\nROLLBACK;\n")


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
            "\"erklaervideo\", \"fuehrt_zu\": \"Folien im Stil der Marke\", \"mandant\": \"allgemein\"}}]'::jsonb")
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
    _lauf(pg, _ordner_melden("bild_ordner", [f"o{i}" for i in range(1, 22)])
          + _ordner_melden("code_ordner", [f"o{i}" for i in range(1, 22)])
          + "SELECT " + _zuteilen("vibemind", bild=zwanzig, code=zwanzig) + ";\n"
          + _pruefe(f"jsonb_array_length({_lesen('vibemind')}->'bild_ordner') = 20", "20")
          + _wirft(_zuteilen("vibemind", bild=einundzwanzig), ORDNER_ZAHL)
          + _wirft(_zuteilen("vibemind", code=einundzwanzig), ORDNER_ZAHL)
          + _wirft(_zuteilen("vibemind", bild="'{\"Bilder A\"}'"), ORDNER_NAME)
          + _wirft(_zuteilen("vibemind", code="'{\"\"}'"), ORDNER_NAME)
          + _wirft(_zuteilen("vibemind", bild="ARRAY[NULL]"), ORDNER_NAME)
          + _wirft(_zuteilen("vibemind", bild=f"'{{{'o' * 31}}}'"), ORDNER_NAME)
          + _wirft(_zuteilen("acme"), MARKE)
          + _wirft(_zuteilen("vibemind", von="' '"), OHNE_NAMEN)
          + _wirft(_zuteilen("vibemind", von="NULL"), OHNE_NAMEN)
          + "SELECT " + _zuteilen("vibemind", bild="NULL", code="NULL") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'bild_ordner' = '[]'::jsonb "
                    f"AND {_lesen('vibemind')}->'code_ordner' = '[]'::jsonb", "NULL nicht leer"), "ordner")


@_OHNE_PG
def test_ordner_zuteilen(pg):
    """Zuteilen nur gemeldeter Namen (je Art); Foliensatz, Figur, Stimme und Skills der Marke bleiben."""
    _lauf(pg, _ordner_melden("bild_ordner", ["bilder_a", "bilder_b"]) + _ordner_melden("code_ordner", ["code_a"])
          + _saetze_melden(("satz_v", "vibemind"))
          + "SELECT " + _speichern("vibemind", "'satz_v'", "'tux'", "false", "'standard'") + ";\n"
          + "SELECT marketing.video_setup_skill_setzen('vibemind', 'reel', 'satz_v', 'Arbeiter');\n"
          + "CREATE TEMP TABLE vor117 AS SELECT " + _lesen("vibemind") + " AS r, (SELECT to_jsonb(s) - 'bild_ordner' "
            "- 'code_ordner' - 'ordner_von' - 'ordner_am' FROM marketing.video_setup s WHERE mandant = 'vibemind') "
            "AS z;\n"
          + "CREATE TEMP TABLE r117 AS SELECT "
          + _zuteilen("vibemind", "'{bilder_b,bilder_a,bilder_a}'", "'{code_a}'", "'Ausrollen'") + " AS r;\n"
          + _pruefe(f"(SELECT r FROM r117) = {_lesen('vibemind')}", "Rueckgabe ungleich lesen")
          + _pruefe(f"{_lesen('vibemind')} = (SELECT r FROM vor117) || '{{\"bild_ordner\": [\"bilder_a\", "
                    "\"bilder_b\"], \"code_ordner\": [\"code_a\"]}'::jsonb", "Setup beruehrt")
          + _pruefe("(SELECT to_jsonb(s) - 'bild_ordner' - 'code_ordner' - 'ordner_von' - 'ordner_am' "
                    "FROM marketing.video_setup s WHERE mandant = 'vibemind') = (SELECT z FROM vor117)",
                    "andere Spalten geaendert")
          + _pruefe("(SELECT ordner_von = 'Ausrollen' AND ordner_am IS NOT NULL FROM marketing.video_setup "
                    "WHERE mandant = 'vibemind')", "ordner_von")
          # nicht gemeldet, falsche Art: abgelehnt, nichts geschrieben
          + _wirft(_zuteilen("vibemind", "'{bilder_c}'"), ORDNER_NAME)
          + _wirft(_zuteilen("vibemind", "'{code_a}'"), ORDNER_NAME)
          + _wirft(_zuteilen("vibemind", code="'{bilder_a}'"), ORDNER_NAME)
          + _pruefe(f"{_lesen('vibemind')}->'bild_ordner' = '[\"bilder_a\", \"bilder_b\"]'::jsonb", "geschrieben")
          # ohne Setup: die Zeile entsteht mit Leerwerten, nur die Ordner sind gesetzt
          + "SELECT " + _zuteilen("markeb", "'{bilder_a}'") + ";\n"
          + _pruefe(f"{_lesen('markeb')} = {LEER} || '{{\"bild_ordner\": [\"bilder_a\"]}}'::jsonb", "neue Zeile")
          + _pruefe(f"{_lesen('vibemind')}->'bild_ordner' = '[\"bilder_a\", \"bilder_b\"]'::jsonb",
                    "andere Marke beruehrt"), "zuteilen")


@_OHNE_PG
def test_speichern_laesst_ordner_unberuehrt(pg):
    """Die Ordner sind die Zuteilung: Speichern der Marke aendert weder sie noch wer und wann zugeteilt hat."""
    _lauf(pg, _ordner_melden("bild_ordner", ["bilder_a"]) + _ordner_melden("code_ordner", ["code_a"])
          + "SELECT " + _zuteilen("vibemind", "'{bilder_a}'", "'{code_a}'", "'Ausrollen'") + ";\n"
          + "CREATE TEMP TABLE o117 AS SELECT ordner_von, ordner_am FROM marketing.video_setup "
            "WHERE mandant = 'vibemind';\n"
          + "SELECT " + _speichern("vibemind", "'erklaer'", von="'Marke'") + ";\n"
          + "SELECT " + _speichern("vibemind", ohne="true", von="'Marke'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'bild_ordner' = '[\"bilder_a\"]'::jsonb "
                    f"AND {_lesen('vibemind')}->'code_ordner' = '[\"code_a\"]'::jsonb", "Ordner geaendert")
          + _pruefe("(SELECT s.ordner_von = o.ordner_von AND s.ordner_am = o.ordner_am AND s.geaendert_von = 'Marke' "
                    "FROM marketing.video_setup s, o117 o WHERE s.mandant = 'vibemind')", "ordner_von ueberschrieben")
          # erstes Speichern einer Marke ohne Zuteilung: leer
          + "SELECT " + _speichern("markeb", "'erklaer'") + ";\n"
          + _pruefe(f"{_lesen('markeb')}->'bild_ordner' = '[]'::jsonb", "Ordner beim ersten Speichern"),
          "ordner-bleiben")


@_OHNE_PG
def test_skill_setzen(pg):
    _lauf(pg, _saetze_melden(("mein_skill", "allgemein"), ("kurz-1", "vibemind"))
          + _pruefe("marketing.video_setup_skill_setzen('vibemind', 'erklaervideo', 'mein_skill', 'Arbeiter')"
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
          + _pruefe("(SELECT bool_and(e->'eigen' = 'false'::jsonb AND NOT e ? 'besitzer') FROM jsonb_array_elements("
                    "marketing.video_figuren_fuer('vibemind')->'waehlbar') e)", "eigen falsch oder besitzer da")
          + _pruefe("(SELECT array_agg(e->>'kennung') FROM jsonb_array_elements("
                    "marketing.video_figuren_fuer('vibemind')->'eigene') e) = ARRAY['fig_v']", "eigene")
          + _pruefe("marketing.video_figuren_fuer('vibemind')->'eigene'->0 ?& ARRAY['kennung', 'name', 'schild', "
                    "'nennung', 'quelle', 'fassung', 'bilder', 'freigegeben', 'gewaehlt_von', 'eigen'] "
                    "AND marketing.video_figuren_fuer('vibemind')->'eigene'->0->'eigen' = 'true'::jsonb", "Felder")
          + _pruefe("jsonb_typeof(marketing.video_figuren_fuer('acme')->'eigene') = 'array' "
                    "AND marketing.video_figuren_fuer('acme')->'vorschlaege' = '[]'::jsonb", "leer"), "fuer")


# --- Marken sehen einander nicht (Aufgabe 3b) ----------------------------------------------------------------------

def _kommt_nicht_vor(wort: str, sql_jsonb: str, meldung: str) -> str:
    return _pruefe(f"position('{wort}' in ({sql_jsonb})::text) = 0", meldung)


@_OHNE_PG
def test_fremde_figur_nennt_besitzer_nicht(pg):
    _lauf(pg, f"SELECT {_anlegen('fig_b', 'markeb')};\n"
          + "SELECT marketing.video_figur_freigabe_setzen('fig_b', 'markeb', true, 'Betreiber');\n"
          + _kommt_nicht_vor("markeb", "marketing.video_figuren_fuer('vibemind')", "Besitzer genannt")
          + _pruefe("marketing.video_figuren_fuer('vibemind')->'waehlbar' @> "
                    "'[{\"kennung\": \"fig_b\", \"eigen\": false}, {\"kennung\": \"tux\", \"eigen\": false}]'",
                    "fig_b oder tux fehlt")
          # gewaehlt und gelesen: auch das Setup nennt den Besitzer nicht
          + "SELECT " + _speichern("vibemind", figur="'fig_b'") + ";\n"
          + _kommt_nicht_vor("markeb", _lesen("vibemind"), "Besitzer im Setup"), "fremd-besitzer")


@_OHNE_PG
def test_hausfigur_mit_besitzer_nennt_ihn_nicht(pg):
    _lauf(pg, _pruefe("marketing.video_figur_besitzer_setzen('tux', 'markeb', true, 'Betreiber')", "Besitzer")
          + _kommt_nicht_vor("markeb", "marketing.video_figuren_fuer('vibemind')", "Besitzer genannt")
          + _pruefe("marketing.video_figuren_fuer('vibemind')->'waehlbar' @> "
                    "'[{\"kennung\": \"tux\", \"eigen\": false}]'", "tux fehlt")
          + _pruefe("marketing.video_figuren_fuer('markeb')->'eigene' @> '[{\"kennung\": \"tux\", \"eigen\": true}]'",
                    "tux nicht eigen beim Besitzer"), "haus-besitzer")


@_OHNE_PG
def test_gemeldet_foliensatz_mandant(pg):
    def satz(mandant: str | None) -> str:
        angaben = '{"format": "reel"' + ("" if mandant is None else f', "mandant": {mandant}') + "}"
        return ("marketing.video_gemeldet_setzen('foliensatz', '[{\"kennung\": \"satz_a\", \"angaben\": "
                + angaben + "}]')")

    _lauf(pg, _wirft(satz(None), MELDUNG_EINTRAG)
          + _wirft(satz('"Marke B"'), MELDUNG_EINTRAG)
          + _wirft(satz('""'), MELDUNG_EINTRAG)
          + _wirft(satz("1"), MELDUNG_EINTRAG)
          + _wirft("marketing.video_gemeldet_setzen('stimme', '[{\"kennung\": \"AbCdEfGh1234\", \"angaben\": "
                   "{\"mandant\": \"allgemein\"}}]')", MELDUNG_EINTRAG)
          + _pruefe(satz('"allgemein"') + " = 1", "allgemein")
          + _pruefe(satz('"vibemind"') + " = 1", "vibemind")
          # die Marke muss nicht bestehen
          + _pruefe(satz('"spaeter"') + " = 1", "spaetere Marke")
          + _pruefe("(SELECT angaben->>'mandant' FROM marketing.video_gemeldet WHERE art = 'foliensatz') = 'spaeter'",
                    "nicht gespeichert"), "foliensatz-mandant")


@_OHNE_PG
def test_fremder_skill_nicht_waehlbar(pg):
    _lauf(pg, _saetze_melden(("satz_b", "markeb"), ("satz_alle", "allgemein"))
          + _pruefe("NOT marketing.video_foliensatz_sichtbar('vibemind', 'satz_b') "
                    "AND marketing.video_foliensatz_sichtbar('markeb', 'satz_b') "
                    "AND marketing.video_foliensatz_sichtbar('vibemind', 'satz_alle') "
                    "AND NOT marketing.video_foliensatz_sichtbar('vibemind', 'gibt_es_nicht') "
                    "AND NOT marketing.video_foliensatz_sichtbar('vibemind', 'standard')", "sichtbar falsch")
          # derselbe Satz wie fuer einen nie gemeldeten: nichts verraet, dass es ihn bei einer anderen Marke gibt
          + _wirft(_speichern("vibemind", foliensatz="'satz_b'"), FOLIENSATZ)
          + _wirft(_speichern("vibemind", foliensatz="'gibt_es_nicht'"), FOLIENSATZ)
          + _wirft("marketing.video_setup_skill_setzen('vibemind', 'reel', 'satz_b', 'Arbeiter')", FOLIENSATZ)
          + _wirft("marketing.video_setup_skill_setzen('vibemind', 'reel', 'gibt_es_nicht', 'Arbeiter')", FOLIENSATZ)
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_setup WHERE mandant = 'vibemind')", "geschrieben")
          # die Marke, der er gehoert, darf beides; allgemein darf jede
          + "SELECT " + _speichern("markeb", foliensatz="'satz_b'") + ";\n"
          + "SELECT marketing.video_setup_skill_setzen('markeb', 'reel', 'satz_b', 'Arbeiter');\n"
          + _pruefe(f"{_lesen('markeb')}->>'foliensatz' = 'satz_b' "
                    f"AND {_lesen('markeb')}->'skills' = '{{\"reel\": \"satz_b\"}}'::jsonb", "markeb nicht gespeichert")
          + "SELECT " + _speichern("vibemind", foliensatz="'satz_alle'") + ";\n"
          + "SELECT marketing.video_setup_skill_setzen('vibemind', 'reel', 'satz_alle', 'Arbeiter');\n"
          + _pruefe(f"{_lesen('vibemind')}->'hinweise' = '[]'::jsonb", "Hinweis bei sichtbarem"),
          "fremder-skill")


@_OHNE_PG
def test_hinweis_foliensatz_nicht_gemeldet(pg):
    """Ein gewaehlter Skill, der nicht mehr gemeldet oder nicht mehr fuer die Marke ist, liest sich wie die verlorene
    Figur: null mit Hinweis; die Tabelle traegt die Wahl weiter, nach erneuter Meldung gilt sie wieder."""
    weg = (f"{_lesen('vibemind')}->'foliensatz' = 'null'::jsonb "
           f"AND {_lesen('vibemind')}->'hinweise' = '[\"foliensatz_nicht_gemeldet\"]'::jsonb "
           "AND (SELECT foliensatz FROM marketing.video_setup WHERE mandant = 'vibemind') = 'satz_v'")
    da = (f"{_lesen('vibemind')}->>'foliensatz' = 'satz_v' AND {_lesen('vibemind')}->'hinweise' = '[]'::jsonb")
    _lauf(pg, _saetze_melden(("satz_v", "vibemind"))
          + "SELECT " + _speichern("vibemind", foliensatz="'satz_v'") + ";\n"
          + _pruefe(da, "vorher")
          # nicht mehr gemeldet
          + _saetze_melden(("anderer", "allgemein"))
          + _pruefe(weg, "nicht gemeldet")
          + _saetze_melden(("satz_v", "vibemind"))
          + _pruefe(da, "nach erneuter Meldung")
          # wechselt zu einer anderen Marke
          + _saetze_melden(("satz_v", "markeb"))
          + _pruefe(weg, "fremd")
          + _kommt_nicht_vor("markeb", _lesen("vibemind"), "fremde Marke genannt")
          # Figur und Foliensatz zugleich: beide Hinweise
          + f"SELECT {_anlegen('fig_b', 'markeb')};\n"
          + "SELECT marketing.video_figur_freigabe_setzen('fig_b', 'markeb', true, 'Betreiber');\n"
          + "UPDATE marketing.video_setup SET figur = 'fig_b' WHERE mandant = 'vibemind';\n"
          + "SELECT marketing.video_figur_freigabe_setzen('fig_b', 'markeb', false, 'Betreiber');\n"
          + _pruefe(f"{_lesen('vibemind')}->'hinweise' = "
                    "'[\"figur_nicht_mehr_erlaubt\", \"foliensatz_nicht_gemeldet\"]'::jsonb", "zwei Hinweise"),
          "hinweis-foliensatz")


@_OHNE_PG
def test_hinweis_skill_nicht_gemeldet(pg):
    """Skills je Format: ein nicht sichtbarer Eintrag fehlt in der Rueckgabe, der Hinweis steht einmal, ohne Namen."""
    _lauf(pg, _saetze_melden(("skill_v", "vibemind"), ("skill_w", "vibemind"), ("skill_a", "allgemein"))
          + "SELECT marketing.video_setup_skill_setzen('vibemind', 'reel', 'skill_v', 'Arbeiter');\n"
          + "SELECT marketing.video_setup_skill_setzen('vibemind', 'podcast', 'skill_w', 'Arbeiter');\n"
          + "SELECT marketing.video_setup_skill_setzen('vibemind', 'erklaervideo', 'skill_a', 'Arbeiter');\n"
          + _saetze_melden(("skill_v", "markeb"), ("skill_a", "allgemein"))
          + _pruefe(f"{_lesen('vibemind')}->'skills' = '{{\"erklaervideo\": \"skill_a\"}}'::jsonb "
                    f"AND {_lesen('vibemind')}->'hinweise' = '[\"skill_nicht_gemeldet\"]'::jsonb", "Rueckgabe")
          + _kommt_nicht_vor("skill_v", _lesen("vibemind"), "Name des fremden Skills")
          + _kommt_nicht_vor("markeb", _lesen("vibemind"), "fremde Marke")
          + _pruefe("(SELECT skills FROM marketing.video_setup WHERE mandant = 'vibemind') = "
                    "'{\"reel\": \"skill_v\", \"podcast\": \"skill_w\", \"erklaervideo\": \"skill_a\"}'::jsonb",
                    "Tabelle geaendert")
          + _saetze_melden(("skill_v", "vibemind"), ("skill_w", "allgemein"), ("skill_a", "allgemein"))
          + _pruefe(f"{_lesen('vibemind')}->'skills' = (SELECT skills FROM marketing.video_setup "
                    f"WHERE mandant = 'vibemind') AND {_lesen('vibemind')}->'hinweise' = '[]'::jsonb", "wieder da"),
          "hinweis-skill")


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
