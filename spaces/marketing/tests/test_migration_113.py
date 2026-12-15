"""Migration 113 (Kaestchen je Unterlage und Stilprofil der Marke) und ihre Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau wie test_migration_110 (unterbau_110 + 107, 108, 110),
dazu marken_spiegel in der Gestalt aus 064/066 (unterbau_113), dann 113 zweimal (wiederholbar), dann verify_113.
Jeder Einzeltest laeuft in einer eigenen Transaktion mit ROLLBACK. Nie gegen eine echte Datenbank.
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
M107 = DB / "107_chat_bitten.sql"
M108 = DB / "108_marke_unterlagen.sql"
M110 = DB / "110_chat_merkzettel.sql"
M113 = DB / "113_unterlagen_stil.sql"
VERIFY = DB / "verify_113.sql"
UNTERBAU = HILFEN / "unterbau_110.sql"
UNTERBAU_113 = HILFEN / "unterbau_113.sql"

KOPF = "-- RUNBOOK: nach 110 (Reihenfolge 104, 105, 107, 108, 110, 113); unabhaengig von 112."

ZWECKE = ("folien", "design", "bilder", "ton", "hooks", "inhalt", "avatar", "stimme")
ZWECKE_SQL = "ARRAY['folien','design','bilder','ton','hooks','inhalt','avatar','stimme']"

# Spalten woertlich (ALTER TABLE ... ADD COLUMN IF NOT EXISTS <spalte> <art>;)
SPALTEN = {
    "marken_unterlagen": (("zwecke", "text[] NOT NULL DEFAULT '{}'"),
                          ("zwecke_von", "text NOT NULL DEFAULT ''"),
                          ("frage", "text")),
    "marken_spiegel": (("stil", "jsonb"),
                       ("stil_aktiv", "boolean NOT NULL DEFAULT true")),
}
# (Tabelle, Name, CHECK-Text woertlich)
CHECKS = (
    ("marken_unterlagen", "marken_unterlagen_zwecke_check", f"CHECK (zwecke <@ {ZWECKE_SQL}::text[])"),
    ("marken_unterlagen", "marken_unterlagen_zwecke_von_check", "CHECK (zwecke_von IN ('', 'assistent', 'betreiber'))"),
    ("marken_unterlagen", "marken_unterlagen_frage_check",
     "CHECK (frage IS NULL OR char_length(frage) BETWEEN 1 AND 200)"),
    ("marken_spiegel", "marken_spiegel_stil_check", "CHECK (stil IS NULL OR jsonb_typeof(stil) = 'object')"),
)

KOEPFE = {
    "pult_unterlage_zwecke": ("marketing.pult_unterlage_zwecke(p_mandant text, p_id uuid, p_zwecke text[], "
                              "p_von text) RETURNS boolean"),
    "pult_stil_aktiv": "marketing.pult_stil_aktiv(p_mandant text, p_aktiv boolean) RETURNS boolean",
    "pult_marke_stil_melden": ("marketing.pult_marke_stil_melden(p_mandant text, p_stil jsonb, p_zwecke jsonb) "
                               "RETURNS integer"),
}
SIGNATUREN = {
    "pult_unterlage_zwecke": "marketing.pult_unterlage_zwecke(text, uuid, text[], text)",
    "pult_stil_aktiv": "marketing.pult_stil_aktiv(text, boolean)",
    "pult_marke_stil_melden": "marketing.pult_marke_stil_melden(text, jsonb, jsonb)",
}

# Saetze (P0001), auf die sich die API (Task 6) verlaesst
UNBEKANNT = "Unbekanntes Kästchen."
AVATAR = "Avatar geht nur bei Bildern."
MARKE = "Diese Marke gibt es nicht."
STIL_OBJEKT = "Das Stilprofil muss ein Objekt sein."
SCHALTER = "Der Schalter braucht an oder aus."


def _sql() -> str:
    return M113.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _einzeilig(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _funktionen(s: str) -> dict[str, str]:
    """{name: Text ab "marketing.<name>(" bis vor "$$;"} je CREATE OR REPLACE FUNCTION."""
    teile = re.split(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+", s)[1:]
    return {re.match(r"marketing\.(\w+)", t).group(1): t.split("$$;", 1)[0] for t in teile}


# --- Kopf, Transaktion, Rechte ------------------------------------------------------------------------------------

def test_kopf_und_eine_transaktion():
    s = _sql()
    assert s.splitlines()[0] == KOPF
    zeilen = _code_zeilen(s)
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_idempotent_ohne_drop_grant_security_definer():
    code = _ohne_kommentare(_sql())
    for muster in (r"\bDROP\b", r"\bGRANT\b", r"SECURITY\s+DEFINER", r"ALTER\s+DEFAULT\s+PRIVILEGES",
                   r"\bSET\s+search_path", r"\bOWNER\s+TO\b", r"\bERRCODE\b"):
        assert not re.search(muster, code, flags=re.IGNORECASE), muster
    assert not re.search(r"CREATE\s+FUNCTION", code, flags=re.IGNORECASE)
    assert not re.search(r"CREATE\s+TABLE", code, flags=re.IGNORECASE)
    assert not re.search(r"ADD\s+COLUMN\s+(?!IF\s+NOT\s+EXISTS)", code, flags=re.IGNORECASE)


def test_fasst_nur_unterlagen_und_spiegel_an():
    """113 darf vor oder nach 112 laufen: sie aendert nur marken_unterlagen und marken_spiegel."""
    code = _ohne_kommentare(_sql())
    geaendert = set(re.findall(r"ALTER\s+TABLE\s+marketing\.(\w+)", code))
    assert geaendert == {"marken_unterlagen", "marken_spiegel"}
    geschrieben = set(re.findall(r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+marketing\.(\w+)", code))
    assert geschrieben == {"marken_unterlagen", "marken_spiegel"}


def test_aendert_keine_funktion_aus_064_bis_112():
    alt: set[str] = set()
    for p in DB.glob("[0-9][0-9][0-9]_*.sql"):
        if "064" <= p.name[:3] <= "112":
            alt |= set(re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.(\w+)\s*\(",
                                  _ohne_kommentare(p.read_text(encoding="utf-8"))))
    assert {"pult_mandant_loeschen", "pult_unterlagen_geben", "pult_marke_anlegen"} <= alt
    neu = set(_funktionen(_ohne_kommentare(_sql())))
    assert not (neu & alt), neu & alt


def test_revoke_je_neuer_funktion():
    code = _ohne_kommentare(_sql())
    for sig in SIGNATUREN.values():
        assert f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;" in code, sig
    assert len(re.findall(r"^REVOKE ALL ON FUNCTION ", code, flags=re.MULTILINE)) == len(SIGNATUREN)


def test_funktionen_mit_genau_diesen_signaturen():
    f = _funktionen(_sql())
    assert set(f) == set(KOEPFE)
    for name, kopf in KOEPFE.items():
        assert _einzeilig(f[name]).startswith(kopf + " LANGUAGE plpgsql AS $$"), name


# --- Spalten und CHECKs -------------------------------------------------------------------------------------------

def test_spalten_woertlich():
    code = _ohne_kommentare(_sql())
    for tabelle, spalten in SPALTEN.items():
        for spalte, art in spalten:
            assert re.search(rf"ALTER TABLE marketing\.{tabelle}\s+ADD COLUMN IF NOT EXISTS {spalte} "
                             rf"{re.escape(art)};", code), (tabelle, spalte)


def test_checks_woertlich_und_nur_wenn_nicht_vorhanden():
    """Jeder CHECK steht woertlich in einem DO-Block, der ihn nur anlegt, wenn es den Namen an der Tabelle noch
    nicht gibt (kein DROP: bestehende CHECKs bleiben unberuehrt)."""
    code = _ohne_kommentare(_sql())
    bloecke = re.findall(r"DO \$\$.*?END \$\$;", code, flags=re.DOTALL)
    for tabelle, name, text in CHECKS:
        treffer = [b for b in bloecke if f"ADD CONSTRAINT {name}" in b]
        assert len(treffer) == 1, name
        b = _einzeilig(treffer[0])
        assert (f"IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'marketing.{tabelle}'::regclass "
                f"AND conname = '{name}') THEN ALTER TABLE marketing.{tabelle} ADD CONSTRAINT {name} {text}; "
                f"END IF;") in b, name
    assert len(re.findall(r"ADD CONSTRAINT", code)) == len(CHECKS)


def test_zwecke_liste_ueberall_gleich():
    """Die acht Kaestchen stehen in CHECK und beiden Funktionen, die Kaestchen schreiben, in derselben Reihenfolge."""
    f = {n: _ohne_kommentare(r) for n, r in _funktionen(_sql()).items()}
    for name in ("pult_unterlage_zwecke", "pult_marke_stil_melden"):
        assert f"c_zwecke CONSTANT text[] := {ZWECKE_SQL};" in f[name], name
        assert "array_position(c_zwecke, z)" in f[name], name
    assert _ohne_kommentare(_sql()).count("ARRAY['folien'") == 3


# --- Regeln in den Funktionen ---------------------------------------------------------------------------------------

def test_betreiber_regel_im_melden():
    r = _einzeilig(_ohne_kommentare(_funktionen(_sql())["pult_marke_stil_melden"]))
    assert "u.zwecke_von <> 'betreiber'" in r
    assert "u.mandant = p_mandant" in r
    assert "zwecke_von = 'assistent'" in r
    # stil wird nur gesetzt, der Schalter nie
    assert "ON CONFLICT (mandant) DO UPDATE SET stil = EXCLUDED.stil;" in r
    assert "stil_aktiv" not in r


def test_umhaken_setzt_betreiber_und_loescht_frage():
    r = _einzeilig(_ohne_kommentare(_funktionen(_sql())["pult_unterlage_zwecke"]))
    assert "zwecke_von = 'betreiber', frage = NULL" in r
    assert f"RAISE EXCEPTION '{UNBEKANNT}'" in r and f"RAISE EXCEPTION '{AVATAR}'" in r
    assert r.index(f"RAISE EXCEPTION '{UNBEKANNT}'") < r.index("IF NOT FOUND THEN RETURN false; END IF;") \
        < r.index(f"RAISE EXCEPTION '{AVATAR}'")


def test_schalter_nur_stil_aktiv():
    r = _einzeilig(_ohne_kommentare(_funktionen(_sql())["pult_stil_aktiv"]))
    assert "ON CONFLICT (mandant) DO UPDATE SET stil_aktiv = EXCLUDED.stil_aktiv;" in r
    assert "SET stil =" not in r


def test_saetze_ohne_eigenen_errcode():
    saetze = set(re.findall(r"RAISE EXCEPTION '([^']*)'", _ohne_kommentare(_sql())))
    assert saetze == {UNBEKANNT, AVATAR, MARKE, STIL_OBJEKT, SCHALTER}


# --- verify_113 ----------------------------------------------------------------------------------------------------

def test_verify_113_klammert_sich_selbst_in_rollback():
    v = _verify()
    zeilen = _code_zeilen(v)
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "ROLLBACK;"
    code = _ohne_kommentare(v).upper()
    assert "COMMIT" not in code and "VACUUM" not in code
    assert code.count("ROLLBACK") == 1 and len(re.findall(r"^\s*BEGIN;\s*$", code, flags=re.MULTILINE)) == 1
    assert "RAISE NOTICE 'verify_113 ok';" in v
    assert "password" not in v.lower()
    for sig in SIGNATUREN.values():
        assert sig in v, sig
    for _t, name, _c in CHECKS:
        assert name in v, name


def test_verify_113_prueft_die_betreiber_regel():
    v = _ohne_kommentare(_verify())
    assert "pult_unterlage_zwecke(" in v and "pult_marke_stil_melden(" in v
    # erst umhaken (betreiber), dann melden, dann muss die Zeile unveraendert '...|betreiber|...' sein
    umhaken = v.index("marketing.pult_unterlage_zwecke('probe_113_a', md5('probe_113_a/folien')::uuid,\n")
    melden = v.index("n := marketing.pult_marke_stil_melden('probe_113_a'")
    pruefung = v.index("RAISE EXCEPTION 'verify_113: (c) Kaestchen des Betreibers ueberschrieben'")
    assert umhaken < melden < pruefung
    assert "|betreiber|<null>'" in v[melden:pruefung]


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg113") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (UNTERBAU, M107, M108, M110, UNTERBAU_113, M113, M113):    # 113 zweimal: wiederholbar
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


FIRMEN = ("INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, einrichtung_stand, "
          "eingerichtet_von) VALUES ('firma-a', 'Firma A', true, '{}', '{}', NULL, '{}', NULL), "
          "('firma-b', 'Firma B', true, '{}', '{}', NULL, '{}', NULL);\n")


def _id(name: str, mandant: str = "firma-a") -> str:
    return f"md5('{mandant}/{name}')::uuid"


def _datei(name: str, endung: str) -> str:
    return f"'unt-' || md5('{name}') || '.{endung}'"


def _unterlage(name: str, mandant: str = "firma-a", art: str = "folien", endung: str = "pptx") -> str:
    """Unterlage direkt einfuegen (alle Spalten aus 108 ausdruecklich); Dateiname haengt nur am Namen, damit zwei
    Marken denselben Dateinamen haben koennen."""
    return ("INSERT INTO marketing.marken_unterlagen (id, mandant, dateiname, anzeigename, art, groesse, angelegt_am, "
            f"angelegt_von, gegeben_am) VALUES ({_id(name, mandant)}, '{mandant}', {_datei(name, endung)}, "
            f"'{name}.{endung}', '{art}', 100, now(), 'probe', NULL);\n")


def _melden(mandant: str, eintraege: str, stil: str = "'{\"aus\": []}'::jsonb") -> str:
    return f"marketing.pult_marke_stil_melden('{mandant}', {stil}, '{eintraege}'::jsonb)"


def _lauf(pg, rumpf: str, name: str) -> str:
    aus = pg.ausfuehren("BEGIN;\n" + FIRMEN + rumpf
                        + f"\nDO $$ BEGIN RAISE NOTICE 'probe {name} ok'; END $$;\nROLLBACK;\n")
    assert f"probe {name} ok" in aus
    return aus


def _wirft(aufruf: str, satz: str) -> str:
    return (f"DO $$ BEGIN\n  PERFORM {aufruf};\n  RAISE EXCEPTION 'angenommen: {aufruf.replace(chr(39), '')}';\n"
            f"EXCEPTION WHEN raise_exception THEN\n  IF SQLSTATE <> 'P0001' OR SQLERRM IS DISTINCT FROM "
            f"'{satz.replace(chr(39), chr(39) * 2)}' THEN RAISE; END IF;\nEND $$;\n")


def _pruefe(bedingung: str, meldung: str) -> str:
    return f"DO $$ BEGIN IF ({bedingung}) IS NOT TRUE THEN RAISE EXCEPTION '{meldung}'; END IF; END $$;\n"


def _zeile(name: str, mandant: str = "firma-a") -> str:
    """zwecke/zwecke_von/frage einer Unterlage als ein Text."""
    return (f"(SELECT zwecke::text || '|' || zwecke_von || '|' || coalesce(frage, '<null>') "
            f"FROM marketing.marken_unterlagen WHERE id = {_id(name, mandant)})")


@_OHNE_PG
def test_113_laeuft_wiederholbar_und_verify_113(pg):
    # verify allein (klammert sich selbst) und wie die Probe gegen die echte DB: 113 + verify in einer Transaktion
    assert "verify_113 ok" in pg.ausfuehren(_verify())
    assert "verify_113 ok" in pg.ausfuehren(zusammensetzen([str(M113), str(VERIFY)]))
    rest = pg.ausfuehren("SELECT count(*) FROM marketing.mandanten; SELECT count(*) FROM marketing.marken_spiegel; "
                         "SELECT count(*) FROM marketing.marken_unterlagen;")
    assert re.findall(r"^\s*(\d+)\s*$", rest, flags=re.MULTILINE) == ["0", "0", "0"]


@_OHNE_PG
def test_bestehende_zeilen_bekommen_die_vorgaben(pg):
    _lauf(pg, _unterlage("alt")
          + "INSERT INTO marketing.marken_spiegel (mandant) VALUES ('firma-a');\n"
          + _pruefe(f"{_zeile('alt')} = '{{}}||<null>'", "Vorgaben der Unterlage falsch")
          + _pruefe("(SELECT stil IS NULL AND stil_aktiv FROM marketing.marken_spiegel WHERE mandant = 'firma-a')",
                    "Vorgaben des Spiegels falsch"), "vorgaben")


@_OHNE_PG
def test_betreiber_kaestchen_bleiben_beim_melden(pg):
    _lauf(pg, _unterlage("praesentation")
          + "CREATE TEMP TABLE r113 AS SELECT marketing.pult_unterlage_zwecke('firma-a', "
            f"{_id('praesentation')}, ARRAY['ton'], 'felix') AS r, NULL::integer AS n;\n"
          + "UPDATE r113 SET n = marketing.pult_marke_stil_melden('firma-a', '{}'::jsonb, format('[{\"dateiname\": "
            f"\"%s\", \"zwecke\": [\"folien\"], \"frage\": \"Folien-Vorbild?\"}}]', "
            f"{_datei('praesentation', 'pptx')})::jsonb);\n"
          + _pruefe("(SELECT r AND n = 0 FROM r113)", "Rueckgabe falsch")
          + _pruefe(f"{_zeile('praesentation')} = '{{ton}}|betreiber|<null>'", "Kaestchen des Betreibers geaendert"),
          "betreiber")


@_OHNE_PG
def test_melden_setzt_vorschlag_und_frage(pg):
    lang = "x" * 250
    eintraege = ('[{"dateiname": "%s", "zwecke": ["ton", "folien", "ton", "quatsch", 7, null, "hooks"], '
                 '"frage": "  Ist das euer Folien-Vorbild?  "},'
                 ' {"dateiname": "%s", "zwecke": "kein Array", "frage": "   "},'
                 ' {"dateiname": "%s", "zwecke": ["inhalt"], "frage": "%s"},'
                 ' {"dateiname": "unt-00000000000000000000000000000000.pdf", "zwecke": ["ton"]},'
                 ' "kein Objekt", {"zwecke": ["ton"]}]')
    _lauf(pg, _unterlage("eins") + _unterlage("zwei", art="pdf", endung="pdf")
          + _unterlage("drei", art="text", endung="md")
          + f"CREATE TEMP TABLE e113 AS SELECT format('{eintraege}', {_datei('eins', 'pptx')}, "
            f"{_datei('zwei', 'pdf')}, {_datei('drei', 'md')}, '{lang}')::jsonb AS e;\n"
          + "CREATE TEMP TABLE r113 AS SELECT marketing.pult_marke_stil_melden('firma-a', "
            "'{\"erstellt_am\": \"2026-12-10\", \"aus\": []}'::jsonb, (SELECT e FROM e113)) AS n;\n"
          + _pruefe("(SELECT n FROM r113) = 3", "Zahl falsch")
          + _pruefe(f"{_zeile('eins')} = '{{folien,ton,hooks}}|assistent|Ist das euer Folien-Vorbild?'",
                    "Vorschlag eins falsch")
          + _pruefe(f"{_zeile('zwei')} = '{{}}|assistent|<null>'", "Vorschlag zwei falsch")
          + _pruefe(f"{_zeile('drei')} = '{{inhalt}}|assistent|' || repeat('x', 200)", "Frage nicht gekuerzt")
          + _pruefe("(SELECT stil->>'erstellt_am' FROM marketing.marken_spiegel WHERE mandant = 'firma-a') "
                    "= '2026-12-10'", "stil nicht gesetzt")
          # ein zweites Melden ersetzt die Vorschlaege des Assistenten (sie sind nicht vom Betreiber)
          + "SELECT " + _melden("firma-a", "[]", "'{\"neu\": true}'::jsonb") + ";\n"
          + "SELECT marketing.pult_marke_stil_melden('firma-a', NULL, format('[{\"dateiname\": \"%s\", "
            f"\"zwecke\": [\"bilder\"]}}]', {_datei('eins', 'pptx')})::jsonb);\n"
          + _pruefe(f"{_zeile('eins')} = '{{bilder}}|assistent|<null>'", "zweiter Vorschlag nicht uebernommen")
          + _pruefe("(SELECT stil IS NULL FROM marketing.marken_spiegel WHERE mandant = 'firma-a')",
                    "stil NULL nicht gesetzt"), "vorschlag")


@_OHNE_PG
def test_avatar_nur_bei_bild(pg):
    _lauf(pg, _unterlage("folie") + _unterlage("foto", art="bild", endung="png")
          + _wirft(f"marketing.pult_unterlage_zwecke('firma-a', {_id('folie')}, ARRAY['avatar'], 'felix')", AVATAR)
          + f"SELECT marketing.pult_unterlage_zwecke('firma-a', {_id('foto')}, ARRAY['avatar', 'bilder'], 'felix');\n"
          + _pruefe(f"{_zeile('folie')} = '{{}}||<null>'", "abgelehnt und trotzdem geaendert")
          + _pruefe(f"{_zeile('foto')} = '{{bilder,avatar}}|betreiber|<null>'", "Bild-Avatar falsch")
          + "SELECT marketing.pult_marke_stil_melden('firma-a', '{}'::jsonb, format('[{\"dateiname\": \"%s\", "
            f"\"zwecke\": [\"avatar\", \"folien\"]}}]', {_datei('folie', 'pptx')})::jsonb);\n"
          + _pruefe(f"{_zeile('folie')} = '{{folien}}|assistent|<null>'", "Avatar bei Folien vorgeschlagen")
          + "UPDATE marketing.marken_unterlagen SET zwecke_von = '' WHERE id = " + _id("foto") + ";\n"
          + "SELECT marketing.pult_marke_stil_melden('firma-a', '{}'::jsonb, format('[{\"dateiname\": \"%s\", "
            f"\"zwecke\": [\"avatar\"]}}]', {_datei('foto', 'png')})::jsonb);\n"
          + _pruefe(f"{_zeile('foto')} = '{{avatar}}|assistent|<null>'", "Avatar beim Bild verworfen"), "avatar")


@_OHNE_PG
def test_umhaken_ordnet_und_lehnt_unbekanntes_ab(pg):
    _lauf(pg, _unterlage("eins")
          + "UPDATE marketing.marken_unterlagen SET zwecke = '{ton}', zwecke_von = 'assistent', frage = 'Wirklich?';\n"
          + _wirft(f"marketing.pult_unterlage_zwecke('firma-a', {_id('eins')}, ARRAY['ton', 'logo'], 'felix')",
                   UNBEKANNT)
          + _wirft(f"marketing.pult_unterlage_zwecke('firma-a', {_id('eins')}, ARRAY['ton', NULL], 'felix')",
                   UNBEKANNT)
          # unbekanntes Kaestchen auch bei fremder Unterlage: erst die Eingabe, dann die Zeile
          + _wirft("marketing.pult_unterlage_zwecke('firma-a', gen_random_uuid(), ARRAY['x'], 'felix')", UNBEKANNT)
          + _pruefe(f"{_zeile('eins')} = '{{ton}}|assistent|Wirklich?'", "abgelehnt und trotzdem geaendert")
          + _pruefe(f"marketing.pult_unterlage_zwecke('firma-a', {_id('eins')}, "
                    "ARRAY['stimme', 'folien', 'stimme', 'design'], 'felix')", "nicht true")
          + _pruefe(f"{_zeile('eins')} = '{{folien,design,stimme}}|betreiber|<null>'", "nicht geordnet")
          + _pruefe(f"marketing.pult_unterlage_zwecke('firma-a', {_id('eins')}, ARRAY[]::text[], 'felix')",
                    "leer nicht true")
          + _pruefe(f"{_zeile('eins')} = '{{}}|betreiber|<null>'", "leer falsch"), "umhaken")


@_OHNE_PG
def test_melden_fremde_marke_aendert_nichts(pg):
    _lauf(pg, _unterlage("geteilt") + _unterlage("geteilt", mandant="firma-b")
          + "INSERT INTO marketing.marken_spiegel (mandant, stil) VALUES ('firma-b', '{\"b\": 1}');\n"
          + "CREATE TEMP TABLE r113 AS SELECT marketing.pult_marke_stil_melden('firma-a', '{\"a\": 1}'::jsonb, "
            f"format('[{{\"dateiname\": \"%s\", \"zwecke\": [\"ton\"]}}]', {_datei('geteilt', 'pptx')})::jsonb) AS n;\n"
          + _pruefe("(SELECT n FROM r113) = 1", "Zahl falsch")
          + _pruefe(f"{_zeile('geteilt')} = '{{ton}}|assistent|<null>'", "eigene Unterlage nicht gesetzt")
          + _pruefe(f"{_zeile('geteilt', 'firma-b')} = '{{}}||<null>'", "fremde Unterlage geaendert")
          + _pruefe("(SELECT stil FROM marketing.marken_spiegel WHERE mandant = 'firma-b') = '{\"b\": 1}'::jsonb",
                    "fremder Spiegel geaendert")
          # Umhaken ueber die falsche Marke: false, nichts geaendert
          + _pruefe(f"marketing.pult_unterlage_zwecke('firma-b', {_id('geteilt')}, ARRAY['ton'], 'felix') = false",
                    "fremde Unterlage umgehakt")
          + _pruefe("marketing.pult_unterlage_zwecke('firma-a', gen_random_uuid(), ARRAY['ton'], 'felix') = false",
                    "unbekannte Unterlage umgehakt")
          + _pruefe(f"{_zeile('geteilt')} = '{{ton}}|assistent|<null>'", "Zeile ueber fremde Marke geaendert")
          + _wirft(_melden("firma-x", "[]"), MARKE)
          + _wirft("marketing.pult_marke_stil_melden('firma-a', '[]'::jsonb, '[]'::jsonb)", STIL_OBJEKT)
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.marken_spiegel WHERE mandant = 'firma-x')",
                    "Spiegel fuer unbekannte Marke"), "fremd")


@_OHNE_PG
def test_stil_aktiv_bleibt_beim_melden(pg):
    _lauf(pg, _pruefe("marketing.pult_stil_aktiv('firma-a', false)", "Schalter nicht true")
          + _pruefe("(SELECT stil IS NULL AND NOT stil_aktiv FROM marketing.marken_spiegel WHERE mandant = 'firma-a')",
                    "Schalter nicht gesetzt")
          + "SELECT " + _melden("firma-a", "[]", "'{\"aus\": [\"x\"]}'::jsonb") + ";\n"
          + _pruefe("(SELECT stil = '{\"aus\": [\"x\"]}'::jsonb AND NOT stil_aktiv FROM marketing.marken_spiegel "
                    "WHERE mandant = 'firma-a')", "Melden hat den Schalter geaendert")
          + _pruefe("marketing.pult_stil_aktiv('firma-a', true)", "Schalter wieder an nicht true")
          + _pruefe("(SELECT stil = '{\"aus\": [\"x\"]}'::jsonb AND stil_aktiv FROM marketing.marken_spiegel "
                    "WHERE mandant = 'firma-a')", "Schalter hat stil geaendert")
          + _pruefe("marketing.pult_stil_aktiv('firma-x', false) = false", "unbekannte Marke nicht false")
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.marken_spiegel WHERE mandant = 'firma-x')",
                    "Spiegel fuer unbekannte Marke")
          + _wirft("marketing.pult_stil_aktiv('firma-a', NULL)", SCHALTER), "schalter")
