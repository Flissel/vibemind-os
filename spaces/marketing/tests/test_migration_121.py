"""Migration 121 (Figur der Art person mit Einwilligung) und ihre Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette wie test_migration_120 (bis 120), dann 121
zweimal (wiederholbar). Jeder Einzeltest laeuft in einer eigenen Transaktion mit ROLLBACK. Nie gegen eine echte
Datenbank.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres
from spaces.marketing.tests.test_migration_117 import (
    DB, FIG_ANGABEN, FIG_KENNUNG, FIG_UNBEKANNT, FIG_VERGEBEN, FIG_ZAHL, FIGUR_NICHT, M117, MARKE, OHNE_NAMEN,
    ROLLEN, TUX, _anlegen, _code_zeilen, _definition, _lauf, _lesen, _ohne_kommentare, _ohne_rumpfe, _pruefe,
    _speichern, _wirft,
)
from spaces.marketing.tests.test_migration_118 import KETTE_BIS_117, M118, _ist, _q
from spaces.marketing.tests.test_migration_119 import M119
from spaces.marketing.tests.test_migration_120 import M120

M121, VERIFY = DB / "121_video_person.sql", DB / "verify_121.sql"
KOPF = "-- RUNBOOK: nach 120. Idempotent, eine Transaktion. Danach verify_121 (in ROLLBACK)."
REGEL = ("-- 121 ersetzt video_setup_lesen, video_figuren_fuer und video_figur_freigabe_setzen aus 117: "
         "117 nie ohne danach 121.")

ERSETZT = {
    "video_setup_lesen": "marketing.video_setup_lesen(text)",
    "video_figuren_fuer": "marketing.video_figuren_fuer(text)",
    "video_figur_freigabe_setzen": "marketing.video_figur_freigabe_setzen(text, text, boolean, text)",
}
NEU = {
    "video_figur_person_anlegen":
        "marketing.video_figur_person_anlegen(text, text, text, text, text, text, text, text)",
    "video_figuren_personen": "marketing.video_figuren_personen()",
}
KOEPFE = {
    "video_figur_person_anlegen": ("(p_kennung text, p_name text, p_besitzer text,\n"
                                   "    p_fassung text, p_person text, p_einwilligung_art text, p_ausschnitt text,"
                                   " p_von text) RETURNS text"),
    "video_figuren_personen": "() RETURNS jsonb",
}
ANLEGEN_117 = "marketing.video_figur_anlegen(text, text, text, smallint, text, text, text)"

# Saetze der Ablehnung (P0001); die neuen beginnen mit "Figuren: "
PERSON_FREIGABE = "Figuren: Eine Person kann nicht für andere Marken freigegeben werden."
PERSON_NAME = "Figuren: Der Name der Person muss 1 bis 80 Zeichen haben."
EINWILLIGUNG = "Figuren: Ohne Einwilligung der Person keine Figur."
AUSSCHNITT = "Figuren: Unbekannter Ausschnitt."
SAETZE_NEU = (PERSON_FREIGABE, PERSON_NAME, EINWILLIGUNG, AUSSCHNITT)

# Pruefregeln an video_figuren, Ausdruck woertlich wie im Bauplan
REGELN = {
    "video_figuren_art_chk": "art IN ('mundbilder', 'person')",
    "video_figuren_bilder_chk": "(art = 'mundbilder' AND bilder IN (1, 3)) OR (art = 'person' AND bilder = 0)",
    "video_figuren_person_chk": (
        "art <> 'person' OR (quelle = 'ablage' AND besitzer IS NOT NULL AND NOT freigegeben "
        "AND fassung ~ '^[0-9a-f]{64}$' AND char_length(btrim(person)) BETWEEN 1 AND 80 "
        "AND einwilligung_art IN ('eigene', 'schriftlich') AND btrim(einwilligung_von) <> '' "
        "AND einwilligung_am IS NOT NULL)"),
    "video_figuren_ausschnitt_chk": "ausschnitt IN ('anfang', 'mitte', 'ende')",
}
SPALTEN = [
    "person text NOT NULL DEFAULT ''",
    "einwilligung_art text NOT NULL DEFAULT ''",
    "einwilligung_von text NOT NULL DEFAULT ''",
    "einwilligung_am timestamptz",
    "ausschnitt text NOT NULL DEFAULT 'mitte'",
]

# Was 121 an den drei Rumpfen aus 117 aendert, woertlich: neue Schluessel und der Zweig fuer Personen
NEUE_SCHLUESSEL = {"art", "ausschnitt", "person", "einwilligung_art", "einwilligung_am"}
FREIGABE_ZWEIG = (
    "    -- eine Person bleibt bei ihrer Marke: ihre Einwilligung gilt nur fuer diese\n"
    "    IF p_freigegeben AND EXISTS (SELECT 1 FROM marketing.video_figuren\n"
    "                                  WHERE kennung = p_kennung AND besitzer = p_besitzer AND art = 'person') THEN\n"
    f"        RAISE EXCEPTION '{PERSON_FREIGABE}'; END IF;\n")
ZUSAETZE = {
    "video_setup_lesen": [", 'art', v_f.art, 'ausschnitt', v_f.ausschnitt"],
    "video_figuren_fuer": [
        ", 'art', f.art",
        ("\n                                || CASE WHEN f.art = 'person' THEN jsonb_build_object(\n"
         "                                       'person', f.person, 'einwilligung_art', f.einwilligung_art,\n"
         "                                       'einwilligung_am', f.einwilligung_am) ELSE '{}'::jsonb END"),
        ",\n                                  'art', f.art",
    ],
    "video_figur_freigabe_setzen": [FREIGABE_ZWEIG],
}


def _sql() -> str:
    return M121.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


def _funktionen(datei: Path) -> set[str]:
    return set(re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.(\w+)\(",
                          _ohne_kommentare(datei.read_text(encoding="utf-8"))))


def _regel(name: str) -> str:
    """Der Ausdruck nach ADD CONSTRAINT <name> bis zum Semikolon, Leerraum zusammengezogen."""
    oben = _ohne_rumpfe(_sql())
    treffer = re.findall(rf"ADD\s+CONSTRAINT\s+{name}\s+(CHECK\s.*?);", oben, flags=re.DOTALL)
    assert len(treffer) == 1, name
    return " ".join(treffer[0].split())


# --- statisch --------------------------------------------------------------------------------------------------------

def test_kopf_und_regel():
    zeilen = M121.read_text(encoding="utf-8").splitlines()
    assert zeilen[0] == KOPF and zeilen[1] == REGEL


def test_eine_transaktion():
    zeilen = _code_zeilen(_sql())
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_ersetzt_nur_die_drei_funktionen():
    # jede CREATE OR REPLACE FUNCTION in 121 ist eine der drei ersetzten oder eine der zwei neuen
    assert _funktionen(M121) == {"video_setup_lesen", "video_figuren_fuer", "video_figur_freigabe_setzen",
                                 "video_figur_person_anlegen", "video_figuren_personen"}
    code = _ohne_kommentare(_sql())
    assert not re.search(r"CREATE\s+FUNCTION", code)
    for name, kopf in KOEPFE.items():
        assert code.count(f"CREATE OR REPLACE FUNCTION marketing.{name}{kopf}\n") == 1, name
    # die zwei neuen gibt es vorher nirgends; die drei ersetzten kommen aus 117
    for datei in sorted(DB.glob("[0-9][0-9][0-9]_*.sql")):
        if datei.name < "121":
            assert not _funktionen(datei) & set(NEU), datei.name
    assert set(ERSETZT) <= _funktionen(M117)


def test_ersetzte_ruempfe_sind_117_plus_feld():
    # ohne die neuen Schluessel ('art', 'ausschnitt', 'person', 'einwilligung_art', 'einwilligung_am') und ohne den
    # Personen-Zweig der Freigabe gleicht jeder ersetzte Rumpf dem aus 117 Zeichen fuer Zeichen
    alt, neu = M117.read_text(encoding="utf-8"), _sql()
    for name in ERSETZT:
        rumpf = _definition(neu, name)
        for zusatz in ZUSAETZE[name]:
            assert rumpf.count(zusatz) == 1, (name, zusatz)
            rumpf = rumpf.replace(zusatz, "", 1)
        assert rumpf == _definition(alt, name), name
    # die Zusaetze in Lesen und Liste bringen genau die neuen Schluessel, sonst nichts
    felder = "".join(ZUSAETZE["video_setup_lesen"] + ZUSAETZE["video_figuren_fuer"])
    assert set(re.findall(r"'(\w+)', [a-z_]+\.", felder)) == NEUE_SCHLUESSEL
    # der Zweig fuer Personen steht vor dem Schreiben
    assert FREIGABE_ZWEIG + "    UPDATE marketing.video_figuren SET freigegeben = p_freigegeben\n" in _definition(
        neu, "video_figur_freigabe_setzen")


def test_spalten_und_regeln_wiederholbar():
    oben = _ohne_rumpfe(_sql())
    for spalte in SPALTEN:
        assert oben.count(f"ADD COLUMN IF NOT EXISTS {spalte}") == 1, spalte
    assert not re.search(r"ADD\s+COLUMN\s+(?!IF\s+NOT\s+EXISTS)", oben)
    # jede Regel: erst DROP CONSTRAINT IF EXISTS, dann neu; der Ausdruck woertlich
    for name, ausdruck in REGELN.items():
        drop = f"ALTER TABLE marketing.video_figuren DROP CONSTRAINT IF EXISTS {name};"
        add = f"ALTER TABLE marketing.video_figuren ADD CONSTRAINT {name}"
        assert oben.count(drop) == 1 and oben.count(add) == 1, name
        assert oben.index(drop) < oben.index(add), name
        assert _regel(name) == f"CHECK ({ausdruck})", name
    # nur video_figuren wird geaendert, kein Datenumbau, kein anderes DROP
    assert set(re.findall(r"ALTER\s+TABLE\s+([\w.]+)", oben)) == {"marketing.video_figuren"}
    assert not re.search(r"\b(DELETE|UPDATE|INSERT|TRUNCATE|RENAME)\b", oben)
    assert len(re.findall(r"\bDROP\b", oben)) == len(REGELN)


def test_rechte_nur_entzogen():
    code = _ohne_kommentare(_sql())
    assert re.findall(r"^REVOKE ALL ON FUNCTION ([^;]*) FROM PUBLIC;", code, flags=re.MULTILINE) == list(NEU.values())
    assert len(re.findall(r"^REVOKE\b", code, flags=re.MULTILINE)) == len(NEU)
    assert not re.search(r"\bGRANT\b|SECURITY\s+DEFINER|\bOWNER\s+TO\b|SET\s+search_path", code, flags=re.IGNORECASE)


def test_saetze_woertlich_und_ohne_platzhalter():
    code = _ohne_kommentare(_sql())
    for satz in SAETZE_NEU:
        assert satz.startswith("Figuren: ")
        assert f"RAISE EXCEPTION '{satz}'" in code, satz
    anlegen = _ohne_kommentare(_definition(_sql(), "video_figur_person_anlegen"))
    raises = re.findall(r"RAISE EXCEPTION ([^;]*);", anlegen)
    assert raises and all(re.fullmatch(r"'[^'%]*'", r) for r in raises), raises
    for satz in (MARKE, OHNE_NAMEN, FIG_KENNUNG, FIG_ANGABEN, PERSON_NAME, EINWILLIGUNG, AUSSCHNITT, FIG_VERGEBEN,
                 FIG_ZAHL):
        assert f"'{satz}'" in anlegen, satz


def test_keine_marke_in_den_dateien():
    for datei in (_sql(), _verify()):
        for name in ("vibemind", "markeb", "acme"):
            assert name not in datei.lower(), name


def test_verify_121_in_rollback_und_zusammen_eine_transaktion():
    zeilen = _code_zeilen(_verify())
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "ROLLBACK;"
    code = _ohne_kommentare(_verify()).upper()
    assert "COMMIT" not in code and code.count("ROLLBACK") == 1
    probe = _ohne_rumpfe(zusammensetzen([str(M121), str(VERIFY)]))
    assert re.findall(r"\b(BEGIN|COMMIT|ROLLBACK)\b", probe, flags=re.IGNORECASE) == ["BEGIN", "ROLLBACK"]


def test_verify_121_prueft_spalten_regeln_funktionen_und_wirkung():
    v = _verify()
    for spalte in ("person", "einwilligung_art", "einwilligung_von", "einwilligung_am", "ausschnitt"):
        assert f"'{spalte}'" in v, spalte
    for name in REGELN:
        assert f"'{name}'" in v, name
    for name, sig in NEU.items():
        assert f"'{sig}'" in v and v.count(f"marketing.{name}(") >= 2, name
    for name in ERSETZT:
        assert f"marketing.{name}(" in v, name
    for rolle in ROLLEN:
        assert f"'{rolle}'" in v, rolle
    assert f"'{PERSON_FREIGABE}'" in v and "marketing.video_figur_loeschen(" in v
    assert "RAISE NOTICE 'verify_121 ok';" in v


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg121") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (*KETTE_BIS_117, M118, M119, M120, M121, M121):                       # 121 zweimal
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


FASSUNG = "repeat('c', 64)"
PERSON_ZEILE = {"kennung": "person_a", "name": "Moderation", "besitzer": "vibemind", "freigegeben": False,
                "art": "person", "quelle": "ablage", "schild": "KI-generiert", "nennung": "", "fassung": "c" * 64,
                "bilder": 0, "angelegt_von": "Betreiber", "person": "Probe Person", "einwilligung_art": "eigene",
                "einwilligung_von": "Betreiber", "ausschnitt": "mitte"}


def _person(kennung: str, besitzer: str, person: str = "'Probe Person'", art: str = "'eigene'",
            ausschnitt: str = "'mitte'", fassung: str = FASSUNG, name: str = "'Moderation'",
            von: str = "'Betreiber'") -> str:
    """Aufruf von video_figur_person_anlegen; die Werte ausser Kennung und Besitzer sind SQL."""
    return (f"marketing.video_figur_person_anlegen('{kennung}', {name}, '{besitzer}', {fassung}, {person}, {art}, "
            f"{ausschnitt}, {von})")


def _verletzt(anweisung: str, regel: str) -> str:
    """DO-Block: anweisung scheitert an genau dieser Pruefregel."""
    return (f"DO $$ DECLARE c text; BEGIN\n  {anweisung};\n  RAISE EXCEPTION 'angenommen: {regel}';\n"
            "EXCEPTION WHEN check_violation THEN\n  GET STACKED DIAGNOSTICS c = CONSTRAINT_NAME;\n"
            f"  IF c IS DISTINCT FROM '{regel}' THEN RAISE; END IF;\nEND $$;\n")


def _keine_zeile(kennung: str) -> str:
    return _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_figuren WHERE kennung = '{kennung}')",
                   f"{kennung} angelegt")


def _kommt_nicht_vor(wort: str, sql_jsonb: str, meldung: str) -> str:
    return _pruefe(f"position({_q(wort)} in ({sql_jsonb})::text) = 0", meldung)


@_OHNE_PG
def test_121_wiederholbar_und_verify(pg):
    assert "verify_121 ok" in pg.ausfuehren(_verify())
    assert "verify_121 ok" in pg.ausfuehren(zusammensetzen([str(M121), str(VERIFY)]))
    # verify laesst nichts zurueck
    rest = pg.ausfuehren("SELECT count(*) FROM marketing.video_figuren; SELECT count(*) FROM marketing.mandanten;")
    assert re.findall(r"^\s*(\d+)\s*$", rest, flags=re.MULTILINE) == ["1", "0"]


SPERREN_SQL = (
    "SELECT 'SPERRE ' || c.oid::regclass::text || ' ' || l.mode AS x FROM pg_locks l "
    "JOIN pg_class c ON c.oid = l.relation WHERE l.pid = pg_backend_pid() AND l.locktype = 'relation' "
    "AND c.relnamespace IN ('marketing'::regnamespace, 'auftrag'::regnamespace) AND c.relkind IN ('r', 'p') "
    "ORDER BY 1;")


@_OHNE_PG
def test_sperren_wie_im_kopf(pg):
    """Ein weiterer Lauf von 121 in einer Transaktion mit ROLLBACK: exklusiv nur video_figuren, die anderen Tabellen
    nur lesend (die Rumpfe der SQL-Funktionen werden beim Anlegen geprueft)."""
    rumpf = "\n".join(z for z in _sql().splitlines() if z.strip() not in ("BEGIN;", "COMMIT;"))
    aus = pg.ausfuehren("BEGIN;\n" + rumpf + "\n" + SPERREN_SQL + "\nROLLBACK;\n")
    sperren = [z.strip().removeprefix("SPERRE ") for z in aus.splitlines() if "SPERRE " in z and "||" not in z]
    assert sperren == [
        "marketing.video_figur_vorschlaege AccessShareLock", "marketing.video_figuren AccessExclusiveLock",
        "marketing.video_figuren AccessShareLock", "marketing.video_setup AccessShareLock"]


@_OHNE_PG
def test_person_anlegen(pg):
    zeile = "SELECT to_jsonb(f) - 'angelegt_am' - 'einwilligung_am' FROM marketing.video_figuren f WHERE kennung = "
    zwanzig = ("DO $$ BEGIN FOR i IN 1..20 LOOP PERFORM marketing.video_figur_anlegen('m_' || i, 'Figur', 'markeb', "
               "1::smallint, repeat('a', 64), NULL, 'Betreiber'); END LOOP; END $$;\n")
    _lauf(pg, "CREATE TEMP TABLE k121 AS SELECT "
          + _person("person_a", "vibemind", person="'  Probe Person  '", name="' Moderation '") + " AS k;\n"
          + _ist("SELECT to_jsonb(k) FROM k121", "person_a")
          + _ist(zeile + "'person_a'", PERSON_ZEILE)
          + _pruefe("(SELECT einwilligung_am = now() AND angelegt_am = now() FROM marketing.video_figuren "
                    "WHERE kennung = 'person_a')", "Zeitpunkte")
          + _ist("SELECT to_jsonb(einwilligung_art) FROM marketing.video_figuren WHERE kennung = 'person_a'",
                 "eigene")
          + "SELECT " + _person("person_s", "vibemind", art="'schriftlich'") + ";\n"
          + _ist("SELECT to_jsonb(einwilligung_art) FROM marketing.video_figuren WHERE kennung = 'person_s'",
                 "schriftlich")
          # wie video_figur_anlegen: Marke bekannt und aktiv, Name des Anlegenden, Kennung, Name, Grenze je Marke
          + _wirft(_person("person_x", "acme"), MARKE)
          + _wirft(_person("person_x", "unbekannt"), MARKE)
          + _wirft(_person("person_x", "vibemind", von="' '"), OHNE_NAMEN)
          + _wirft(_person("person_x", "vibemind", von="NULL"), OHNE_NAMEN)
          + _wirft(_person("Person_X", "vibemind"), FIG_KENNUNG)
          + _wirft(_person("x" * 31, "vibemind"), FIG_KENNUNG)
          + _wirft(_person("person_a", "vibemind"), FIG_VERGEBEN)
          + _wirft(_person("tux", "markeb"), FIG_VERGEBEN)
          + _wirft(_person("person_x", "vibemind", name="'  '"), FIG_ANGABEN)
          + _wirft(_person("person_x", "vibemind", name=_q("n" * 61)), FIG_ANGABEN)
          + _keine_zeile("person_x")
          + zwanzig + _wirft(_person("person_y", "markeb"), FIG_ZAHL) + _keine_zeile("person_y"), "anlegen")


@_OHNE_PG
@pytest.mark.parametrize("art", ["''", "'irgendwas'", "NULL", "' eigene'", "'Eigene'"])
def test_person_ohne_einwilligung(pg, art):
    assert EINWILLIGUNG.startswith("Figuren: ")
    _lauf(pg, _wirft(_person("person_a", "vibemind", art=art), EINWILLIGUNG) + _keine_zeile("person_a")
          # auch ein direkter Schreibzugriff kann die Einwilligung nicht leeren
          + "SELECT " + _person("person_b", "vibemind") + ";\n"
          + _verletzt("UPDATE marketing.video_figuren SET einwilligung_art = 'irgendwas' WHERE kennung = 'person_b'",
                      "video_figuren_person_chk")
          + _verletzt("UPDATE marketing.video_figuren SET einwilligung_von = ' ' WHERE kennung = 'person_b'",
                      "video_figuren_person_chk")
          + _verletzt("UPDATE marketing.video_figuren SET einwilligung_am = NULL WHERE kennung = 'person_b'",
                      "video_figuren_person_chk"), "einwilligung")


@_OHNE_PG
@pytest.mark.parametrize("person", ["''", "'   '", "NULL", _q("p" * 81), _q(" " + "p" * 81 + " ")])
def test_person_name_grenzen(pg, person):
    _lauf(pg, _wirft(_person("person_a", "vibemind", person=person), PERSON_NAME) + _keine_zeile("person_a")
          + "SELECT " + _person("person_b", "vibemind", person=_q("p" * 80)) + ";\n"
          + _ist("SELECT to_jsonb(person) FROM marketing.video_figuren WHERE kennung = 'person_b'", "p" * 80)
          + _verletzt("UPDATE marketing.video_figuren SET person = repeat('p', 81) WHERE kennung = 'person_b'",
                      "video_figuren_person_chk"), "name")


@_OHNE_PG
@pytest.mark.parametrize("fassung", ["repeat('c', 63)", "repeat('C', 64)", "repeat('c', 65)", "repeat('g', 64)",
                                     "''", "NULL"])
def test_person_fassung_muster(pg, fassung):
    _lauf(pg, _wirft(_person("person_a", "vibemind", fassung=fassung), FIG_ANGABEN) + _keine_zeile("person_a"),
          "fassung")


@_OHNE_PG
def test_person_ausschnitt(pg):
    _lauf(pg, "".join("SELECT " + _person(f"person_{a}", "vibemind", ausschnitt=f"'{a}'") + ";\n"
                      for a in ("anfang", "mitte", "ende"))
          + _ist("SELECT jsonb_agg(jsonb_build_array(kennung, ausschnitt) ORDER BY kennung) FROM "
                 "marketing.video_figuren WHERE art = 'person'",
                 [["person_anfang", "anfang"], ["person_ende", "ende"], ["person_mitte", "mitte"]])
          # ohne Angabe die Vorgabe mitte
          + "SELECT " + _person("person_null", "vibemind", ausschnitt="NULL") + ";\n"
          + _ist("SELECT to_jsonb(ausschnitt) FROM marketing.video_figuren WHERE kennung = 'person_null'", "mitte")
          + _wirft(_person("person_x", "vibemind", ausschnitt="'oben'"), AUSSCHNITT)
          + _wirft(_person("person_x", "vibemind", ausschnitt="'Mitte'"), AUSSCHNITT)
          + _keine_zeile("person_x")
          + _verletzt("UPDATE marketing.video_figuren SET ausschnitt = 'oben' WHERE kennung = 'person_ende'",
                      "video_figuren_ausschnitt_chk")
          + _verletzt("UPDATE marketing.video_figuren SET ausschnitt = 'oben' WHERE kennung = 'tux'",
                      "video_figuren_ausschnitt_chk"), "ausschnitt")


@_OHNE_PG
def test_person_nie_freigegeben(pg):
    _lauf(pg, "SELECT " + _person("person_a", "vibemind") + ";\n"
          + _wirft("marketing.video_figur_freigabe_setzen('person_a', 'vibemind', true, 'Betreiber')",
                   PERSON_FREIGABE)
          + _pruefe("(SELECT NOT freigegeben FROM marketing.video_figuren WHERE kennung = 'person_a')", "freigegeben")
          # zuruecknehmen schadet nicht; eine andere Marke erfaehrt nicht, dass es eine Person ist
          + _pruefe("marketing.video_figur_freigabe_setzen('person_a', 'vibemind', false, 'Betreiber') = 0",
                    "zuruecknehmen")
          + _wirft("marketing.video_figur_freigabe_setzen('person_a', 'markeb', true, 'Betreiber')", FIG_UNBEKANNT)
          # die vorherigen Pruefungen bleiben vorn: Marke, Name, Angabe
          + _wirft("marketing.video_figur_freigabe_setzen('person_a', 'acme', true, 'Betreiber')", MARKE)
          + _wirft("marketing.video_figur_freigabe_setzen('person_a', 'vibemind', true, ' ')", OHNE_NAMEN)
          + _wirft("marketing.video_figur_freigabe_setzen('person_a', 'vibemind', NULL, 'Betreiber')", FIG_ANGABEN)
          + _verletzt("UPDATE marketing.video_figuren SET freigegeben = true WHERE kennung = 'person_a'",
                      "video_figuren_person_chk")
          + _verletzt("UPDATE marketing.video_figuren SET quelle = 'haus' WHERE kennung = 'person_a'",
                      "video_figuren_person_chk"), "freigabe")


@_OHNE_PG
def test_bildfigur_unveraendert(pg):
    bild = ("SELECT to_jsonb(f) - 'angelegt_am' FROM marketing.video_figuren f WHERE kennung = ")
    _lauf(pg, f"SELECT {_anlegen('fig_eins', 'vibemind', bilder=1)}, {_anlegen('fig_drei', 'vibemind', bilder=3)};\n"
          + _ist(bild + "'fig_eins'",
                 {"kennung": "fig_eins", "name": "Figur fig_eins", "besitzer": "vibemind", "freigegeben": False,
                  "art": "mundbilder", "quelle": "ablage", "schild": "KI-Figur", "nennung": "", "fassung": "a" * 64,
                  "bilder": 1, "angelegt_von": "Betreiber", "person": "", "einwilligung_art": "",
                  "einwilligung_von": "", "einwilligung_am": None, "ausschnitt": "mitte"})
          + _ist("SELECT to_jsonb(bilder) FROM marketing.video_figuren WHERE kennung = 'fig_drei'", 3)
          + _wirft(_anlegen("fig_null", "vibemind", bilder=0), FIG_ANGABEN)
          + _verletzt("UPDATE marketing.video_figuren SET bilder = 0 WHERE kennung = 'fig_eins'",
                      "video_figuren_bilder_chk")
          + _verletzt("UPDATE marketing.video_figuren SET bilder = 2 WHERE kennung = 'fig_eins'",
                      "video_figuren_bilder_chk")
          + _verletzt("UPDATE marketing.video_figuren SET art = 'anders' WHERE kennung = 'fig_eins'",
                      "video_figuren_art_chk")
          # eine Bildfigur wird freigegeben wie in 117
          + _pruefe("marketing.video_figur_freigabe_setzen('fig_eins', 'vibemind', true, 'Betreiber') = 0",
                    "Freigabe")
          + _pruefe("(SELECT freigegeben FROM marketing.video_figuren WHERE kennung = 'fig_eins')", "nicht frei")
          # eine Person mit Bildern scheitert
          + "SELECT " + _person("person_a", "vibemind") + ";\n"
          + _verletzt("UPDATE marketing.video_figuren SET bilder = 3 WHERE kennung = 'person_a'",
                      "video_figuren_bilder_chk"), "bildfigur")


@_OHNE_PG
def test_fremde_person_im_setup(pg):
    _lauf(pg, "SELECT " + _person("person_a", "vibemind") + ";\n"
          + _wirft(_speichern("markeb", figur="'person_a'"), FIGUR_NICHT)
          + "SELECT " + _speichern("markeb") + ";\n"
          + "UPDATE marketing.video_setup SET figur = 'person_a' WHERE mandant = 'markeb';\n"
          + _ist(f"SELECT {_lesen('markeb')}->'figur'", None)
          + _ist(f"SELECT {_lesen('markeb')}->'hinweise'", ["figur_nicht_mehr_erlaubt"])
          + _kommt_nicht_vor("Probe Person", _lesen("markeb"), "Name der Person")
          + _kommt_nicht_vor("vibemind", _lesen("markeb"), "Besitzer genannt")
          + _pruefe("(SELECT figur FROM marketing.video_setup WHERE mandant = 'markeb') = 'person_a'",
                    "Wahl geloescht statt nur verborgen"), "fremd")


@_OHNE_PG
def test_setup_traegt_art(pg):
    _lauf(pg, "SELECT " + _person("person_a", "vibemind", ausschnitt="'ende'") + ";\n"
          + "SELECT " + _speichern("vibemind", figur="'person_a'") + ";\n"
          + _ist(f"SELECT {_lesen('vibemind')}->'figur'",
                 {"kennung": "person_a", "name": "Moderation", "schild": "KI-generiert", "nennung": "",
                  "quelle": "ablage", "fassung": "c" * 64, "bilder": 0, "art": "person", "ausschnitt": "ende"})
          + _ist(f"SELECT {_lesen('vibemind')}->'hinweise'", [])
          + _kommt_nicht_vor("Probe Person", _lesen("vibemind"), "Name der Person im Setup")
          + "SELECT " + _speichern("vibemind", figur="'tux'") + ";\n"
          + _pruefe(f"{_lesen('vibemind')}->'figur' = {TUX} || "
                    "'{\"art\": \"mundbilder\", \"ausschnitt\": \"mitte\"}'::jsonb", "tux"), "setup")


EIGENE_PERSON = ["art", "bilder", "eigen", "einwilligung_am", "einwilligung_art", "fassung", "freigegeben",
                 "gewaehlt_von", "kennung", "name", "nennung", "person", "quelle", "schild"]


def _eintrag(mandant: str, liste: str, kennung: str) -> str:
    return (f"(SELECT e FROM jsonb_array_elements(marketing.video_figuren_fuer('{mandant}')->'{liste}') e "
            f"WHERE e->>'kennung' = '{kennung}')")


def _schluessel(eintrag: str) -> str:
    return f"SELECT jsonb_agg(k ORDER BY k) FROM jsonb_object_keys({eintrag}) k"


@_OHNE_PG
def test_figuren_fuer(pg):
    _lauf(pg, "SELECT " + _person("person_a", "vibemind", art="'schriftlich'") + ";\n"
          + f"SELECT {_anlegen('fig_v', 'vibemind')}, {_anlegen('fig_b', 'markeb')};\n"
          + "SELECT marketing.video_figur_freigabe_setzen('fig_b', 'markeb', true, 'Betreiber');\n"
          # eigene Person: art, person, einwilligung_art, einwilligung_am; einwilligung_von nicht
          + _ist(_schluessel(_eintrag("vibemind", "eigene", "person_a")), EIGENE_PERSON)
          + _ist(f"SELECT {_eintrag('vibemind', 'eigene', 'person_a')} - 'einwilligung_am' - 'gewaehlt_von'",
                 {"kennung": "person_a", "name": "Moderation", "schild": "KI-generiert", "nennung": "",
                  "quelle": "ablage", "fassung": "c" * 64, "bilder": 0, "eigen": True, "freigegeben": False,
                  "art": "person", "person": "Probe Person", "einwilligung_art": "schriftlich"})
          + _pruefe(f"{_eintrag('vibemind', 'eigene', 'person_a')}->'einwilligung_am' = to_jsonb(now())",
                    "einwilligung_am")
          # eigene Bildfigur: art, sonst wie 117
          + _ist(_schluessel(_eintrag("vibemind", "eigene", "fig_v")),
                 sorted(set(EIGENE_PERSON) - {"person", "einwilligung_art", "einwilligung_am"}))
          + _ist(f"SELECT {_eintrag('vibemind', 'eigene', 'fig_v')}->'art'", "mundbilder")
          # waehlbar: jede Figur traegt art
          + _ist("SELECT jsonb_agg(jsonb_build_array(e->>'kennung', e->>'art') ORDER BY e->>'kennung') "
                 "FROM jsonb_array_elements(marketing.video_figuren_fuer('vibemind')->'waehlbar') e",
                 [["fig_b", "mundbilder"], ["tux", "mundbilder"]])
          + _ist(_schluessel(_eintrag("vibemind", "waehlbar", "fig_b")),
                 ["art", "bilder", "eigen", "fassung", "kennung", "name", "nennung", "quelle", "schild"])
          # in der Liste von Marke B fehlt die Person von A ganz
          + _ist("SELECT jsonb_agg(e->>'kennung' ORDER BY e->>'kennung') FROM jsonb_array_elements("
                 "marketing.video_figuren_fuer('markeb')->'waehlbar') e", ["tux"])
          + _kommt_nicht_vor("person_a", "marketing.video_figuren_fuer('markeb')", "Kennung der Person")
          + _kommt_nicht_vor("Probe Person", "marketing.video_figuren_fuer('markeb')", "Name der Person"),
          "fuer")


@_OHNE_PG
def test_personen_liste(pg):
    _lauf(pg, _ist("marketing.video_figuren_personen()", [])
          + "SELECT " + _person("person_b", "vibemind", fassung="repeat('b', 64)") + ";\n"
          + "SELECT " + _person("person_a", "markeb", fassung="repeat('a', 64)") + ";\n"
          + f"SELECT {_anlegen('fig_a', 'markeb')};\n"
          + _ist("marketing.video_figuren_personen()",
                 [{"kennung": "person_a", "fassung": "a" * 64}, {"kennung": "person_b", "fassung": "b" * 64}]),
          "personen")


@_OHNE_PG
def test_loeschen_und_marke_loeschen(pg):
    _lauf(pg, "SELECT " + _person("person_v", "vibemind") + ";\n"
          + "SELECT " + _person("person_v2", "vibemind") + ";\n"
          + "SELECT " + _person("person_b", "markeb") + ";\n"
          + "SELECT " + _speichern("vibemind", figur="'person_v'") + ";\n"
          + _pruefe("marketing.video_figur_loeschen('person_v', 'vibemind', 'Betreiber') = 0", "Rueckgabe")
          + _keine_zeile("person_v")
          + _ist(f"SELECT {_lesen('vibemind')}->'figur'", None)
          + "CREATE TEMP TABLE l121 AS SELECT marketing.pult_mandant_loeschen('markeb', 'markeb', 'Betreiber') AS r;\n"
          + _pruefe("(SELECT r->>'mandant' FROM l121) = 'markeb'", "nicht geloescht")
          + _keine_zeile("person_b")
          + _ist("marketing.video_figuren_personen()", [{"kennung": "person_v2", "fassung": "c" * 64}])
          + _pruefe("current_setting('session_replication_role') = 'origin'", "replica bleibt"), "loeschen")


@_OHNE_PG
def test_rechte(pg):
    teile = []
    for sig in NEU.values():
        teile += [f"has_function_privilege('{r}', '{sig}', 'EXECUTE') = "
                  f"has_function_privilege('{r}', '{ANLEGEN_117}', 'EXECUTE')" for r in ROLLEN]
        teile += [f"NOT has_function_privilege('{r}', '{sig}', 'EXECUTE')" for r in ROLLEN]
    for sig in ERSETZT.values():
        teile += [f"NOT has_function_privilege('{r}', '{sig}', 'EXECUTE')" for r in ROLLEN]
    _lauf(pg, _pruefe(" AND ".join(teile), "Rechte zu weit") + _pruefe(
        " AND ".join(f"to_regprocedure('{sig}') IS NOT NULL" for sig in NEU.values()), "Funktion fehlt"), "rechte")
