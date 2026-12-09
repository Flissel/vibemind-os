"""Migration 110 (Merkzettel je Firma, Schreibanmeldung der Chat-Bitten, Loesch-Funktion mit Merkzettel) und ihre
Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau, 107, 108, 110, 110 (zweimal: wiederholbar), dann
verify_110 in einer Transaktion mit ROLLBACK. Jeder Einzeltest laeuft in einer eigenen Transaktion mit ROLLBACK.
Nie gegen eine echte Datenbank.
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
VERIFY = DB / "verify_110.sql"
UNTERBAU = HILFEN / "unterbau_110.sql"

KOPF = "-- RUNBOOK: nach 109. Idempotent, eine Transaktion. Danach verify_110 (in ROLLBACK)."
REGEL = "-- 094, 095, 104, 107 und 108 nie erneut einspielen ohne danach 110."
# Python-.strip() der Seite trimmt auch Umbrueche und Tabs; btrim ohne zweites Argument nur Leerzeichen
TRIM = "btrim(p_text, E' \\t\\r\\n')"
LOESCHEN = "pult_mandant_loeschen"
AUFRAEUMEN = "_chat_bitten_aufraeumen"

# Das Einzige, was 110 an der Loesch-Funktion aus 108 aendert: die Merkzettel der Firma gehen direkt vor der Firma mit.
# Ohne eigenen Zaehler: die Schluessel der Antwort bleiben die aus 108 (verify_108 prueft sie genau).
LOESCH_ZUSATZ = "  DELETE FROM marketing.chat_merkzettel WHERE mandant = p_mandant;\n"
LOESCH_ANKER = "  DELETE FROM marketing.mandanten WHERE id = p_mandant;\n"

# Das Einzige, was 110 an _chat_bitten_aufraeumen aus 107 aendert: eine Regel vor der Behandlung abgelaufener Vergaben.
UNTERBROCHEN = "Unterbrochen, nachdem schon etwas angelegt wurde. Bitte auf der Seite prüfen."
AUFRAEUMEN_ANKER = "  UPDATE marketing.chat_bitten\n     SET status = CASE WHEN stopp IS NULL AND versuche < 2"

# Fehlervertrag fuer die API (Task 4/5): die Klasse steht im Anfang des Satzes (alle P0001, wie 107/108).
IN_ARBEIT = "Bitte ist nicht (mehr) in Arbeit"
GESTOPPT = "Bitte ist gestoppt"
LAENGE = "Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen."
VOLL = "Merkzettel: Höchstens 50 Einträge je Firma."
FIRMA = "Unbekannte oder inaktive Firma"
EINTRAG = "Unbekannter Merkzettel-Eintrag"
NUR_VORSCHLAG = "Nur ein Vorschlag lässt sich annehmen oder verwerfen"

# Name -> Signatur (fuer REVOKE)
NEU = {
    "chat_bitte_schreibt": "marketing.chat_bitte_schreibt(uuid)",
    "chat_merkzettel_vorschlagen": "marketing.chat_merkzettel_vorschlagen(uuid, text)",
    "chat_merkzettel_lesen": "marketing.chat_merkzettel_lesen(text)",
    "pult_merkzettel_anlegen": "marketing.pult_merkzettel_anlegen(text, text)",
    "pult_merkzettel_annehmen": "marketing.pult_merkzettel_annehmen(text, uuid)",
    "pult_merkzettel_verwerfen": "marketing.pult_merkzettel_verwerfen(text, uuid)",
    "pult_merkzettel_aendern": "marketing.pult_merkzettel_aendern(text, uuid, text)",
    "pult_merkzettel_loeschen": "marketing.pult_merkzettel_loeschen(text, uuid)",
}
KOEPFE = {
    "chat_bitte_schreibt": "marketing.chat_bitte_schreibt(p_id uuid) RETURNS void",
    "chat_merkzettel_vorschlagen": "marketing.chat_merkzettel_vorschlagen(p_bitte uuid, p_text text) RETURNS uuid",
    "chat_merkzettel_lesen": "marketing.chat_merkzettel_lesen(p_mandant text) RETURNS jsonb",
    "pult_merkzettel_anlegen": "marketing.pult_merkzettel_anlegen(p_mandant text, p_text text) RETURNS uuid",
    "pult_merkzettel_annehmen": "marketing.pult_merkzettel_annehmen(p_mandant text, p_id uuid) RETURNS void",
    "pult_merkzettel_verwerfen": "marketing.pult_merkzettel_verwerfen(p_mandant text, p_id uuid) RETURNS void",
    "pult_merkzettel_aendern": ("marketing.pult_merkzettel_aendern(p_mandant text, p_id uuid, p_text text) "
                                "RETURNS void"),
    "pult_merkzettel_loeschen": "marketing.pult_merkzettel_loeschen(p_mandant text, p_id uuid) RETURNS void",
    AUFRAEUMEN: "marketing._chat_bitten_aufraeumen(p_mandant text) RETURNS void",
}
PULT = [n for n in NEU if n.startswith("pult_")]


def _sql() -> str:
    return M110.read_text(encoding="utf-8")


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


def _definition(s: str, name: str) -> str:
    """Die Definition einer Funktion woertlich, von CREATE bis einschliesslich END $$; (mit Kommentaren)."""
    start = s.index(f"CREATE OR REPLACE FUNCTION marketing.{name}(")
    return s[start:s.index("END $$;", start) + len("END $$;")]


# --- Kopf, Transaktion, Rechte ------------------------------------------------------------------------------------

def test_kopf_regel_und_eine_transaktion():
    s = _sql()
    assert s.startswith(KOPF)
    kopf = s.split("\nBEGIN;", 1)[0]
    assert REGEL in kopf.splitlines()
    assert s.splitlines()[1] == REGEL
    zeilen = _code_zeilen(s)
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1
    assert sum("lock_timeout" in z for z in zeilen) == 1


def test_regel_nennt_jede_migration_die_die_loesch_funktion_neu_schreibt():
    """Wer pult_mandant_loeschen neu schreibt und danach erneut eingespielt wird, nimmt das Loeschen der Merkzettel
    wieder heraus: jede solche Migration vor 110 steht in der Regel."""
    schreiben = sorted(p.name[:3] for p in DB.glob("[0-9][0-9][0-9]_*.sql")
                       if p.name[:3] < "110" and re.search(rf"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.{LOESCHEN}\(",
                                                           _ohne_kommentare(p.read_text(encoding="utf-8"))))
    assert schreiben == ["094", "095", "104", "107", "108"]
    genannt = re.findall(r"\d{3}", REGEL.split("nie erneut")[0])
    assert genannt == schreiben


def test_idempotent_ohne_drop_grant_security_definer():
    code = _ohne_kommentare(_sql())
    for muster in (r"\bDROP\b", r"\bGRANT\b", r"SECURITY\s+DEFINER", r"ALTER\s+DEFAULT\s+PRIVILEGES",
                   r"\bSET\s+search_path", r"\bOWNER\s+TO\b"):
        assert not re.search(muster, code, flags=re.IGNORECASE), muster
    assert not re.search(r"CREATE\s+FUNCTION", code, flags=re.IGNORECASE)
    assert not re.search(r"CREATE\s+TABLE\s+(?!IF\s+NOT\s+EXISTS)", code, flags=re.IGNORECASE)
    assert not re.search(r"CREATE\s+(UNIQUE\s+)?INDEX\s+(?!IF\s+NOT\s+EXISTS)", code, flags=re.IGNORECASE)
    assert not re.search(r"ADD\s+COLUMN\s+(?!IF\s+NOT\s+EXISTS)", code, flags=re.IGNORECASE)
    assert "CREATE TABLE IF NOT EXISTS marketing.chat_merkzettel" in code
    assert re.search(r"ALTER TABLE marketing\.chat_bitten\s+ADD COLUMN IF NOT EXISTS geschrieben boolean NOT NULL "
                     r"DEFAULT false;", code)


def test_revoke_je_neuer_funktion_nicht_fuer_die_loesch_funktion():
    s = _sql()
    code = _ohne_kommentare(s)
    erwartet = [*NEU.values(), "marketing._chat_bitten_aufraeumen(text)"]
    for sig in erwartet:
        assert f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;" in code, sig
    assert len(re.findall(r"^REVOKE ALL ON FUNCTION ", code, flags=re.MULTILINE)) == len(erwartet)
    assert not re.search(r"(GRANT|REVOKE|ALTER\s+FUNCTION)[^;]*pult_mandant_loeschen", code, flags=re.IGNORECASE)


def test_funktionen_mit_genau_diesen_signaturen():
    s = _sql()
    f = _funktionen(s)
    assert set(f) == set(KOEPFE) | {LOESCHEN}
    for name, kopf in KOEPFE.items():
        assert _einzeilig(f[name]).startswith(kopf + " LANGUAGE plpgsql AS $$"), name
    # die Loesch-Funktion ist der letzte Block vor COMMIT
    assert list(f)[-1] == LOESCHEN
    assert _code_zeilen(s.split(_definition(s, LOESCHEN), 1)[1]) == ["COMMIT;"]


# --- Tabelle und Spalte ---------------------------------------------------------------------------------------------

def test_tabelle_spalten_und_index():
    s = _sql()
    tabelle = s.split("CREATE TABLE IF NOT EXISTS marketing.chat_merkzettel (", 1)[1].split("\n);", 1)[0]
    for spalte, art in (("id", "uuid PRIMARY KEY DEFAULT gen_random_uuid()"),
                        ("mandant", "text NOT NULL REFERENCES marketing.mandanten(id)"),
                        ("text", "text NOT NULL CHECK (char_length(text) BETWEEN 1 AND 300)"),
                        ("stand", "text NOT NULL CHECK (stand IN ('vorschlag','gilt'))"),
                        ("bitte", "uuid NULL"),
                        ("erstellt_am", "timestamptz NOT NULL DEFAULT now()"),
                        ("geaendert_am", "timestamptz NOT NULL DEFAULT now()")):
        assert re.search(rf"^\s*{spalte}\s+{re.escape(art)},?$", tabelle, flags=re.MULTILINE), spalte
    assert len([z for z in tabelle.splitlines() if z.strip()]) == 7
    assert re.search(r"CREATE INDEX IF NOT EXISTS chat_merkzettel_mandant_stand_idx\s+"
                     r"ON marketing\.chat_merkzettel \(mandant, stand\);", s)


# --- Sperren und Pruefungen ---------------------------------------------------------------------------------------

FIRMENSPERRE = re.compile(r"FROM marketing\.mandanten WHERE id = (\w+)( AND aktiv)? FOR NO KEY UPDATE;")
BITTENSPERRE = "SELECT * INTO b FROM marketing.chat_bitten WHERE id = "


def test_schreibt_und_vorschlagen_sperren_erst_die_firma_dann_die_bitte():
    f = {n: _ohne_kommentare(r) for n, r in _funktionen(_sql()).items()}
    for name, param in (("chat_bitte_schreibt", "p_id"), ("chat_merkzettel_vorschlagen", "p_bitte")):
        r = f[name]
        firma = FIRMENSPERRE.search(r)
        assert firma and firma.group(1) == "v_mandant" and not firma.group(2), name
        bitte = r.index(f"{BITTENSPERRE}{param} FOR UPDATE;")
        assert r.index(f"SELECT mandant INTO v_mandant FROM marketing.chat_bitten WHERE id = {param};") \
            < firma.start() < bitte, name
        # dieselben Pruefungen, unmittelbar nach der Sperre der Bitte
        nach = r[bitte:].split(";", 1)[1]
        assert _einzeilig(nach).startswith(
            f"IF NOT FOUND OR b.status IS DISTINCT FROM 'in_arbeit' OR b.vergeben_bis IS NULL "
            f"OR b.vergeben_bis < now() THEN RAISE EXCEPTION '{IN_ARBEIT}'; END IF; "
            f"IF b.stopp IS NOT NULL THEN RAISE EXCEPTION '{GESTOPPT}'; END IF;"), name
    assert "SET geschrieben = true" in f["chat_bitte_schreibt"]
    # vorschlagen meldet die Bitte nur im Einfuege-Zweig an (gleicher Text -> gleiche id schreibt nichts), mit
    # genau den Spalten von schreibt, unmittelbar vor dem INSERT
    v = f["chat_merkzettel_vorschlagen"]
    anmelden = "UPDATE marketing.chat_bitten SET geschrieben = true, geaendert_am = now() WHERE id = b.id;"
    assert anmelden in f["chat_bitte_schreibt"]
    assert v.count("geschrieben") == 1 and v.count(anmelden) == 1
    gleich = v.index("IF FOUND THEN RETURN v_id; END IF;")
    assert gleich < v.index(f"RAISE EXCEPTION '{VOLL}'") < v.index(anmelden)
    assert v[v.index(anmelden) + len(anmelden):].lstrip().startswith("INSERT INTO marketing.chat_merkzettel")


def test_vorschlagen_prueft_laenge_gleichen_text_und_grenze_in_dieser_reihenfolge():
    r = _ohne_kommentare(_funktionen(_sql())["chat_merkzettel_vorschlagen"])
    laenge = r.index(f"RAISE EXCEPTION '{LAENGE}'")
    gleich = r.index("WHERE mandant = v_mandant AND text = v_text")
    grenze = r.index(f"RAISE EXCEPTION '{VOLL}'")
    einfuegen = r.index("INSERT INTO marketing.chat_merkzettel")
    assert r.index(BITTENSPERRE) < laenge < gleich < grenze < einfuegen
    assert f"v_text text := {TRIM};" in r
    assert ">= 50" in r and "'vorschlag'" in r


def test_jeder_text_wird_gleich_getrimmt():
    """Laengenpruefung, gespeicherter Wert und Vergleich auf gleichen Text nehmen alle v_text, das ueberall gleich
    getrimmt wird (Leerzeichen, Tab, CR, LF), nie ein btrim nur auf Leerzeichen."""
    f = {n: _ohne_kommentare(r) for n, r in _funktionen(_sql()).items()}
    for name in ("chat_merkzettel_vorschlagen", "pult_merkzettel_anlegen", "pult_merkzettel_aendern"):
        assert f[name].count(TRIM) == 1 and f"v_text text := {TRIM};" in f[name], name
        assert "btrim(p_text)" not in f[name], name
        assert "char_length(v_text) BETWEEN 1 AND 300" in f[name], name
    alle = "\n".join(r for n, r in f.items() if n != LOESCHEN)
    assert alle.count("btrim(") == 3


def test_pult_funktionen_sperren_die_firma_und_pruefen_die_zeile():
    f = {n: _ohne_kommentare(r) for n, r in _funktionen(_sql()).items()}
    for name in PULT:
        r = f[name]
        firma = FIRMENSPERRE.search(r)
        assert firma and firma.group(1) == "p_mandant" and firma.group(2), name
        assert r.index(f"RAISE EXCEPTION '{FIRMA}'") > firma.start(), name
        schreiben = re.search(r"\b(INSERT INTO|UPDATE|DELETE FROM) marketing\.chat_merkzettel\b", r)
        assert schreiben and firma.start() < schreiben.start(), name
        if name != "pult_merkzettel_anlegen":
            assert "mandant = p_mandant" in r[firma.end():], name
            assert f"RAISE EXCEPTION '{EINTRAG}'" in r, name
    assert f"RAISE EXCEPTION '{VOLL}'" in f["pult_merkzettel_anlegen"]
    assert "'gilt'" in f["pult_merkzettel_anlegen"]
    for name in ("pult_merkzettel_annehmen", "pult_merkzettel_verwerfen"):
        assert f"RAISE EXCEPTION '{NUR_VORSCHLAG}'" in f[name], name
    assert "DELETE FROM marketing.chat_merkzettel WHERE id = p_id AND mandant = p_mandant AND stand = 'vorschlag'" \
        in _einzeilig(f["pult_merkzettel_verwerfen"])
    for name in ("pult_merkzettel_anlegen", "pult_merkzettel_aendern"):
        assert f"RAISE EXCEPTION '{LAENGE}'" in f[name], name


def test_lesen_filtert_nach_firma_und_sortiert():
    r = _einzeilig(_ohne_kommentare(_funktionen(_sql())["chat_merkzettel_lesen"]))
    assert r.count("WHERE mandant = p_mandant") >= 1
    for teil in ("'gilt'", "'vorschlaege'", "'id'", "'text'", "'erstellt_am'", "ORDER BY erstellt_am, id"):
        assert teil in r, teil


def test_fehlervertrag_klassen_am_satzanfang():
    """409-Klasse beginnt mit "Bitte ist ", 422-Klasse mit "Merkzettel: ". Kein eigener ERRCODE (P0001)."""
    code = _ohne_kommentare(_sql())
    assert "ERRCODE" not in code
    saetze = set(re.findall(r"RAISE EXCEPTION '([^']*)'", "\n".join(
        _ohne_kommentare(r) for n, r in _funktionen(_sql()).items() if n in NEU)))
    assert saetze == {IN_ARBEIT, GESTOPPT, LAENGE, VOLL, FIRMA, EINTRAG, NUR_VORSCHLAG}
    for satz in saetze - {IN_ARBEIT, GESTOPPT}:
        assert not satz.startswith("Bitte ist "), satz
    for satz in saetze - {LAENGE, VOLL}:
        assert not satz.startswith("Merkzettel: "), satz


# --- Rumpf-Waechter: 107 und 108 plus genau der Zusatz -------------------------------------------------------------

def test_110_ist_108_plus_merkzettel():
    """Die Loesch-Funktion in 110 ist der Rumpf aus 108 plus genau die DELETE-Zeile direkt vor der Firma."""
    alt = _definition(M108.read_text(encoding="utf-8"), LOESCHEN)
    neu = _definition(_sql(), LOESCHEN)
    assert neu.count(LOESCH_ZUSATZ) == 1
    assert LOESCH_ZUSATZ + LOESCH_ANKER in neu
    assert neu.replace(LOESCH_ZUSATZ, "", 1) == alt


def test_aufraeumen_ist_107_plus_eine_regel():
    """_chat_bitten_aufraeumen in 110 ist der Rumpf aus 107 plus genau ein UPDATE vor der Behandlung der
    abgelaufenen Vergaben: geschrieben und ohne Stopp => fehler mit festem Satz."""
    alt = _definition(M107.read_text(encoding="utf-8"), AUFRAEUMEN)
    neu = _definition(_sql(), AUFRAEUMEN)
    assert alt.startswith("CREATE OR REPLACE FUNCTION marketing._chat_bitten_aufraeumen(p_mandant text) RETURNS void")
    assert alt.count(AUFRAEUMEN_ANKER) == 1 and neu.count(AUFRAEUMEN_ANKER) == 1
    davor, danach = neu.split(AUFRAEUMEN_ANKER, 1)
    alt_davor, alt_danach = alt.split(AUFRAEUMEN_ANKER, 1)
    assert danach == alt_danach
    assert davor.startswith(alt_davor)
    zusatz = davor[len(alt_davor):]
    code = _einzeilig(_ohne_kommentare(zusatz))
    assert code == (f"UPDATE marketing.chat_bitten SET status = 'fehler', antwort = '{UNTERBROCHEN}', "
                    "vergeben_bis = NULL, geaendert_am = now() WHERE status = 'in_arbeit' AND vergeben_bis < now() "
                    "AND geschrieben AND stopp IS NULL AND (p_mandant IS NULL OR mandant = p_mandant);")


# --- verify_110 ----------------------------------------------------------------------------------------------------

def test_verify_110_in_rollback_tauglich():
    v = _verify()
    assert not re.search(r"^[ \t]*(BEGIN|COMMIT|ROLLBACK)[ \t]*;[ \t]*$", v, flags=re.IGNORECASE | re.MULTILINE)
    code = _ohne_kommentare(v).upper()
    assert "COMMIT" not in code and "ROLLBACK" not in code and "VACUUM" not in code
    assert v.rstrip().endswith("RAISE NOTICE 'verify_110 ok';\nEND $$;")
    assert "password" not in v.lower()
    for name in (*NEU, AUFRAEUMEN, LOESCHEN):
        assert f"marketing.{name}(" in v, name


def test_verify_110_fuellt_jede_pflichtspalte():
    v = _ohne_kommentare(_verify())
    bitten = [_einzeilig(i) for i in re.findall(r"INSERT INTO marketing\.chat_bitten \(([^)]*)\)", v)]
    assert bitten
    for liste in bitten:
        spalten = {s.strip() for s in liste.split(",")}
        assert spalten >= {"id", "mandant", "bereich", "bezug", "quelle", "ziel", "fremdtext", "nachricht",
                           "anhaenge", "status", "hinweise", "angelegt", "versuche", "erstellt_am", "geaendert_am",
                           "geschrieben", "stopp", "vergeben_bis"}, liste
    firmen = [_einzeilig(i) for i in re.findall(r"INSERT INTO marketing\.mandanten \(([^)]*)\)", v)]
    assert firmen
    for liste in firmen:
        assert {s.strip() for s in liste.split(",")} >= {"id", "name", "aktiv", "verteiler", "pflichtteil",
                                                         "einrichtung_stand"}, liste
    zettel = [_einzeilig(i) for i in re.findall(r"INSERT INTO marketing\.chat_merkzettel \(([^)]*)\)", v)]
    for liste in zettel:
        assert {s.strip() for s in liste.split(",")} == {"id", "mandant", "text", "stand", "bitte", "erstellt_am",
                                                         "geaendert_am"}, liste


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg110") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (UNTERBAU, M107, M108, M110, M110):            # 110 zweimal: wiederholbar
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


FIRMEN = ("INSERT INTO marketing.mandanten (id, name, aktiv, verteiler, pflichtteil, einrichtung, einrichtung_stand, "
          "eingerichtet_von) VALUES ('firma-a', 'Firma A', true, '{}', '{}', NULL, '{}', NULL), "
          "('firma-b', 'Firma B', true, '{}', '{}', NULL, '{}', NULL);\n")


def _bitte(name: str, mandant: str = "firma-a", status: str = "in_arbeit", stopp: str = "NULL",
           vergeben: str = "now() + interval '5 minutes'", versuche: int = 1, geschrieben: str = "false") -> str:
    """Bitte direkt einfuegen (alle Spalten ausdruecklich); id ueber pg_temp-freie Konstante: md5 des Namens."""
    return ("INSERT INTO marketing.chat_bitten (id, mandant, bereich, bezug, quelle, eltern, ziel, weitergereicht, "
            "fremdtext, nachricht, anhaenge, status, antwort, hinweise, angelegt, bestellung, stopp, versuche, "
            "vergeben_bis, bereit_am, erstellt_am, geaendert_am, fertig_am, geschrieben) VALUES "
            f"({_id(name)}, '{mandant}', 'plan', '{{}}'::jsonb, 'leiste', NULL, '', NULL, false, '{name}', "
            f"'[]'::jsonb, '{status}', NULL, '[]'::jsonb, '[]'::jsonb, NULL, {stopp}, {versuche}, {vergeben}, "
            f"now(), now(), now(), NULL, {geschrieben});\n")


def _id(name: str) -> str:
    return f"md5('{name}')::uuid"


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


@_OHNE_PG
def test_110_laeuft_wiederholbar_und_verify_110(pg):
    assert "verify_110 ok" in pg.ausfuehren(zusammensetzen([str(VERIFY)]))
    rest = pg.ausfuehren("SELECT count(*) FROM marketing.mandanten; SELECT count(*) FROM marketing.chat_merkzettel;")
    assert re.findall(r"^\s*(\d+)\s*$", rest, flags=re.MULTILINE) == ["0", "0"]


@_OHNE_PG
def test_schreibt_nach_stopp_wirft(pg):
    _lauf(pg, _bitte("s1", stopp="now()") + _bitte("s2")
          + _wirft(f"marketing.chat_bitte_schreibt({_id('s1')})", GESTOPPT)
          + "SELECT marketing.chat_bitte_schreibt(" + _id("s2") + ");\n"
          + _pruefe(f"(SELECT geschrieben FROM marketing.chat_bitten WHERE id = {_id('s1')}) = false "
                    f"AND (SELECT geschrieben FROM marketing.chat_bitten WHERE id = {_id('s2')}) = true",
                    "geschrieben falsch"), "stopp")


@_OHNE_PG
def test_schreibt_nach_ablauf_wirft(pg):
    _lauf(pg, _bitte("a1", vergeben="now() - interval '1 second'") + _bitte("a2", status="fertig", vergeben="NULL")
          + _bitte("a3", status="offen", vergeben="NULL")
          + _wirft(f"marketing.chat_bitte_schreibt({_id('a1')})", IN_ARBEIT)
          + _wirft(f"marketing.chat_bitte_schreibt({_id('a2')})", IN_ARBEIT)
          + _wirft(f"marketing.chat_bitte_schreibt({_id('a3')})", IN_ARBEIT)
          + _wirft("marketing.chat_bitte_schreibt(gen_random_uuid())", IN_ARBEIT)
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE geschrieben)", "geschrieben gesetzt"),
          "ablauf")


@_OHNE_PG
def test_aufraeumen_nach_schreiben_ist_fehler_nicht_offen(pg):
    _lauf(pg, _bitte("u1")
          + f"SELECT marketing.chat_bitte_schreibt({_id('u1')});\n"
          + f"UPDATE marketing.chat_bitten SET vergeben_bis = now() - interval '1 second' WHERE id = {_id('u1')};\n"
          + "SELECT marketing._chat_bitten_aufraeumen('firma-a');\n"
          + _pruefe(f"(SELECT status || '/' || antwort || '/' || (vergeben_bis IS NULL) FROM marketing.chat_bitten "
                    f"WHERE id = {_id('u1')}) = 'fehler/{UNTERBROCHEN}/true'", "nicht unterbrochen"),
          "unterbrochen")


@_OHNE_PG
def test_aufraeumen_gestoppt_und_geschrieben_bleibt_gestoppt(pg):
    _lauf(pg, _bitte("g1", stopp="now()", geschrieben="true", vergeben="now() - interval '1 second'")
          + "SELECT marketing._chat_bitten_aufraeumen('firma-a');\n"
          + _pruefe(f"(SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = {_id('g1')}) "
                    "= 'fehler/Gestoppt'", "nicht Gestoppt"), "gestoppt")


@_OHNE_PG
def test_aufraeumen_ohne_schreiben_wie_107(pg):
    _lauf(pg, _bitte("o1", vergeben="now() - interval '1 second'")
          + _bitte("o2", versuche=2, vergeben="now() - interval '1 second'")
          + _bitte("o3", mandant="firma-b", geschrieben="true", vergeben="now() - interval '1 second'")
          + "SELECT marketing._chat_bitten_aufraeumen('firma-a');\n"
          + _pruefe(f"(SELECT status || '/' || (bereit_am = now()) || '/' || (vergeben_bis IS NULL) "
                    f"FROM marketing.chat_bitten WHERE id = {_id('o1')}) = 'offen/true/true'", "erste nicht offen")
          + _pruefe(f"(SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = {_id('o2')}) "
                    "= 'fehler/Der Assistent ist nicht fertig geworden'", "zweite nicht fehler")
          + _pruefe(f"(SELECT status FROM marketing.chat_bitten WHERE id = {_id('o3')}) = 'in_arbeit'",
                    "andere Firma angefasst"), "wie107")


@_OHNE_PG
def test_vorschlag_nach_stopp_wirft(pg):
    _lauf(pg, _bitte("v1", stopp="now()") + _bitte("v2", vergeben="now() - interval '1 second'")
          + _wirft(f"marketing.chat_merkzettel_vorschlagen({_id('v1')}, 'Immer duzen')", GESTOPPT)
          + _wirft(f"marketing.chat_merkzettel_vorschlagen({_id('v2')}, 'Immer duzen')", IN_ARBEIT)
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.chat_merkzettel)", "Zeile trotz Stopp"), "vstopp")


@_OHNE_PG
def test_vorschlag_dann_ablauf_aufraeumen_ist_fehler(pg):
    """Eine Runde schlaegt nur einen Merkzettel vor und haengt: die Vergabe laeuft ab, die Bitte wird nicht neu
    vergeben (ein zweiter Lauf formulierte anders und legte einen zweiten Vorschlag an), sondern endet."""
    _lauf(pg, _bitte("p1") + _bitte("p2")
          + f"SELECT marketing.chat_merkzettel_vorschlagen({_id('p1')}, 'Immer duzen');\n"
          + _pruefe(f"(SELECT geschrieben FROM marketing.chat_bitten WHERE id = {_id('p1')})", "nicht angemeldet")
          # gleicher Text einer anderen Bitte: dieselbe id, keine neue Zeile, keine Anmeldung
          + f"SELECT marketing.chat_merkzettel_vorschlagen({_id('p2')}, ' Immer duzen ');\n"
          + _pruefe(f"(SELECT geschrieben FROM marketing.chat_bitten WHERE id = {_id('p2')}) = false",
                    "gleicher Text hat angemeldet")
          + "UPDATE marketing.chat_bitten SET vergeben_bis = now() - interval '1 second';\n"
          + "SELECT marketing._chat_bitten_aufraeumen('firma-a');\n"
          + _pruefe(f"(SELECT status || '/' || antwort FROM marketing.chat_bitten WHERE id = {_id('p1')}) "
                    f"= 'fehler/{UNTERBROCHEN}'", "Vorschlag-Bitte nicht unterbrochen")
          + _pruefe(f"(SELECT status FROM marketing.chat_bitten WHERE id = {_id('p2')}) = 'offen'",
                    "Bitte ohne neue Zeile nicht wie 107")
          + _pruefe("(SELECT count(*) FROM marketing.chat_merkzettel) = 1", "Zeilen falsch"), "vorschlagablauf")


@_OHNE_PG
def test_vorschlag_gleicher_text_gibt_gleiche_id(pg):
    _lauf(pg, _bitte("d1") + _bitte("d2", mandant="firma-b")
          + "DO $$ DECLARE x uuid; y uuid; z uuid; w uuid; BEGIN\n"
          + f"  x := marketing.chat_merkzettel_vorschlagen({_id('d1')}, '  Immer duzen  ');\n"
          + f"  y := marketing.chat_merkzettel_vorschlagen({_id('d1')}, 'Immer duzen');\n"
          + f"  z := marketing.chat_merkzettel_vorschlagen({_id('d2')}, 'Immer duzen');\n"
          + "  PERFORM marketing.pult_merkzettel_annehmen('firma-a', x);\n"
          + f"  w := marketing.chat_merkzettel_vorschlagen({_id('d1')}, 'Immer duzen');\n"
          + "  IF x IS NULL OR x IS DISTINCT FROM y OR x IS DISTINCT FROM w OR z = x THEN\n"
          + "    RAISE EXCEPTION 'ids falsch'; END IF;\n"
          + "  IF (SELECT count(*) FROM marketing.chat_merkzettel WHERE mandant = 'firma-a') <> 1\n"
          + "     OR (SELECT text || '/' || stand || '/' || bitte::text FROM marketing.chat_merkzettel WHERE id = x)\n"
          + f"        IS DISTINCT FROM 'Immer duzen/gilt/' || {_id('d1')}::text THEN\n"
          + "    RAISE EXCEPTION 'Zeile falsch'; END IF;\n"
          + "END $$;\n", "gleich")


@_OHNE_PG
def test_grenze_50_je_firma(pg):
    _lauf(pg, _bitte("n1") + _bitte("n2", mandant="firma-b")
          + "DO $$ DECLARE x uuid; erste uuid; BEGIN\n"
          + "  FOR k IN 1..50 LOOP\n"
          + "    IF k % 2 = 0 THEN x := marketing.pult_merkzettel_anlegen('firma-a', 'Eintrag ' || k);\n"
          + f"    ELSE x := marketing.chat_merkzettel_vorschlagen({_id('n1')}, 'Eintrag ' || k); END IF;\n"
          + "    IF k = 1 THEN erste := x; END IF;\n"
          + "  END LOOP;\n"
          + f"  x := marketing.chat_merkzettel_vorschlagen({_id('n1')}, 'Eintrag 1');\n"
          + "  IF x IS DISTINCT FROM erste THEN RAISE EXCEPTION 'gleicher Text bei 50 abgelehnt'; END IF;\n"
          + f"  x := marketing.chat_merkzettel_vorschlagen({_id('n2')}, 'Eintrag 51');\n"
          + "  IF x IS NULL THEN RAISE EXCEPTION 'andere Firma'; END IF;\n"
          + "END $$;\n"
          + _wirft(f"marketing.chat_merkzettel_vorschlagen({_id('n1')}, 'Eintrag 51')", VOLL)
          + _wirft("marketing.pult_merkzettel_anlegen('firma-a', 'Eintrag 51')", VOLL)
          + _pruefe("(SELECT count(*) FROM marketing.chat_merkzettel WHERE mandant = 'firma-a') = 50",
                    "nicht genau 50")
          + "DO $$ BEGIN PERFORM marketing.pult_merkzettel_loeschen('firma-a', (SELECT id FROM "
          + "marketing.chat_merkzettel WHERE mandant = 'firma-a' AND text = 'Eintrag 2')); END $$;\n"
          + f"SELECT marketing.chat_merkzettel_vorschlagen({_id('n1')}, 'Eintrag 51');\n"
          + _pruefe("(SELECT count(*) FROM marketing.chat_merkzettel WHERE mandant = 'firma-a') = 50",
                    "nach dem Loeschen nicht wieder 50"), "grenze")


@_OHNE_PG
def test_text_301_zeichen_abgelehnt(pg):
    _lauf(pg, _bitte("t1")
          + _wirft(f"marketing.chat_merkzettel_vorschlagen({_id('t1')}, repeat('x', 301))", LAENGE)
          + _wirft(f"marketing.chat_merkzettel_vorschlagen({_id('t1')}, '   ')", LAENGE)
          + _wirft(f"marketing.chat_merkzettel_vorschlagen({_id('t1')}, NULL)", LAENGE)
          + _wirft("marketing.pult_merkzettel_anlegen('firma-a', repeat('x', 301))", LAENGE)
          + _wirft("marketing.pult_merkzettel_anlegen('firma-a', '')", LAENGE)
          + "DO $$ DECLARE x uuid; y uuid; BEGIN\n"
          + f"  x := marketing.chat_merkzettel_vorschlagen({_id('t1')}, '  ' || repeat('x', 300) || '  ');\n"
          + "  y := marketing.pult_merkzettel_anlegen('firma-a', repeat('y', 300));\n"
          + "  IF (SELECT char_length(text) FROM marketing.chat_merkzettel WHERE id = x) <> 300 THEN\n"
          + "    RAISE EXCEPTION 'nicht getrimmt'; END IF;\n"
          + "  BEGIN\n"
          + "    PERFORM marketing.pult_merkzettel_aendern('firma-a', y, repeat('z', 301));\n"
          + "    RAISE EXCEPTION 'aendern 301 angenommen';\n"
          + "  EXCEPTION WHEN raise_exception THEN\n"
          + f"    IF SQLERRM IS DISTINCT FROM '{LAENGE}' THEN RAISE; END IF;\n"
          + "  END;\n"
          + "  PERFORM marketing.pult_merkzettel_aendern('firma-a', y, ' Neu ');\n"
          + "  IF (SELECT text FROM marketing.chat_merkzettel WHERE id = y) IS DISTINCT FROM 'Neu' THEN\n"
          + "    RAISE EXCEPTION 'aendern falsch'; END IF;\n"
          + "END $$;\n", "laenge")


@_OHNE_PG
def test_umbrueche_und_tabs_zaehlen_wie_leerzeichen(pg):
    """Wie .strip() der Seite: ein Eintrag nur aus Umbruechen ist leer (Satz mit "Merkzettel: "), und "x\\n" ist
    derselbe Text wie "x" (gleiche id, keine zweite Zeile), auch ueber Pult anlegen und aendern."""
    _lauf(pg, _bitte("ws1")
          + _wirft(f"marketing.chat_merkzettel_vorschlagen({_id('ws1')}, E'\\n')", LAENGE)
          + _wirft(f"marketing.chat_merkzettel_vorschlagen({_id('ws1')}, E' \\t\\r\\n ')", LAENGE)
          + _wirft("marketing.pult_merkzettel_anlegen('firma-a', E'\\n\\n')", LAENGE)
          + "DO $$ DECLARE x uuid; y uuid; z uuid; BEGIN\n"
          + f"  x := marketing.chat_merkzettel_vorschlagen({_id('ws1')}, 'x');\n"
          + f"  y := marketing.chat_merkzettel_vorschlagen({_id('ws1')}, E'x\\n');\n"
          + f"  z := marketing.chat_merkzettel_vorschlagen({_id('ws1')}, E'\\t x \\r\\n');\n"
          + "  IF x IS NULL OR x IS DISTINCT FROM y OR x IS DISTINCT FROM z THEN RAISE EXCEPTION 'ids falsch'; END IF;\n"
          + "  y := marketing.pult_merkzettel_anlegen('firma-a', E'Gilt\\n');\n"
          + "  IF (SELECT text FROM marketing.chat_merkzettel WHERE id = y) IS DISTINCT FROM 'Gilt' THEN\n"
          + "    RAISE EXCEPTION 'anlegen nicht getrimmt'; END IF;\n"
          + "  PERFORM marketing.pult_merkzettel_aendern('firma-a', y, E'\\tNeu\\n');\n"
          + "  IF (SELECT text FROM marketing.chat_merkzettel WHERE id = y) IS DISTINCT FROM 'Neu' THEN\n"
          + "    RAISE EXCEPTION 'aendern nicht getrimmt'; END IF;\n"
          + "  BEGIN\n"
          + "    PERFORM marketing.pult_merkzettel_aendern('firma-a', y, E'\\r\\n');\n"
          + "    RAISE EXCEPTION 'aendern nur Umbruch angenommen';\n"
          + "  EXCEPTION WHEN raise_exception THEN\n"
          + f"    IF SQLERRM IS DISTINCT FROM '{LAENGE}' THEN RAISE; END IF;\n"
          + "  END;\n"
          + "  IF (SELECT count(*) FROM marketing.chat_merkzettel WHERE mandant = 'firma-a') <> 2 THEN\n"
          + "    RAISE EXCEPTION 'Zeilen falsch'; END IF;\n"
          + "END $$;\n", "umbruch")


@_OHNE_PG
def test_annehmen_fremder_firma_wirft(pg):
    _lauf(pg, _bitte("f1")
          + f"SELECT marketing.chat_merkzettel_vorschlagen({_id('f1')}, 'Fremd');\n"
          + "CREATE TEMP TABLE z110 AS SELECT id FROM marketing.chat_merkzettel WHERE text = 'Fremd';\n"
          + _wirft("marketing.pult_merkzettel_annehmen('firma-b', (SELECT id FROM z110))", EINTRAG)
          + _wirft("marketing.pult_merkzettel_verwerfen('firma-b', (SELECT id FROM z110))", EINTRAG)
          + _wirft("marketing.pult_merkzettel_aendern('firma-b', (SELECT id FROM z110), 'x')", EINTRAG)
          + _wirft("marketing.pult_merkzettel_loeschen('firma-b', (SELECT id FROM z110))", EINTRAG)
          + _wirft("marketing.pult_merkzettel_annehmen('firma-a', gen_random_uuid())", EINTRAG)
          + _wirft("marketing.pult_merkzettel_annehmen('firma-x', (SELECT id FROM z110))", FIRMA)
          + "UPDATE marketing.mandanten SET aktiv = false WHERE id = 'firma-b';\n"
          + _wirft("marketing.pult_merkzettel_anlegen('firma-b', 'x')", FIRMA)
          + _pruefe("(SELECT stand || '/' || text FROM marketing.chat_merkzettel WHERE id = (SELECT id FROM z110)) "
                    "= 'vorschlag/Fremd'", "fremde Firma hat etwas geaendert")
          + _pruefe("(SELECT (marketing.chat_merkzettel_lesen('firma-b'))) = "
                    "'{\"gilt\": [], \"vorschlaege\": []}'::jsonb", "Lesen zeigt Fremdes")
          + "SELECT marketing.pult_merkzettel_annehmen('firma-a', (SELECT id FROM z110));\n"
          + _pruefe("(SELECT stand FROM marketing.chat_merkzettel WHERE id = (SELECT id FROM z110)) = 'gilt'",
                    "nicht angenommen"), "fremd")


@_OHNE_PG
def test_verwerfen_trifft_nur_vorschlag(pg):
    _lauf(pg, _bitte("w1")
          + "CREATE TEMP TABLE z110 (name text, id uuid);\n"
          + "INSERT INTO z110 SELECT 'gilt', marketing.pult_merkzettel_anlegen('firma-a', 'Gilt schon');\n"
          + f"INSERT INTO z110 SELECT 'vor', marketing.chat_merkzettel_vorschlagen({_id('w1')}, 'Vorschlag');\n"
          + _wirft("marketing.pult_merkzettel_verwerfen('firma-a', (SELECT id FROM z110 WHERE name = 'gilt'))",
                   NUR_VORSCHLAG)
          + _wirft("marketing.pult_merkzettel_annehmen('firma-a', (SELECT id FROM z110 WHERE name = 'gilt'))",
                   NUR_VORSCHLAG)
          + "SELECT marketing.pult_merkzettel_verwerfen('firma-a', (SELECT id FROM z110 WHERE name = 'vor'));\n"
          + _pruefe("(SELECT string_agg(text || '=' || stand, ',') FROM marketing.chat_merkzettel) "
                    "= 'Gilt schon=gilt'", "verwerfen traf das Falsche")
          + "SELECT marketing.pult_merkzettel_loeschen('firma-a', (SELECT id FROM z110 WHERE name = 'gilt'));\n"
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.chat_merkzettel)", "loeschen ging nicht"), "verwerfen")


@_OHNE_PG
def test_mandant_loeschen_entfernt_merkzettel(pg):
    _lauf(pg, _bitte("l1", status="fertig", vergeben="NULL") + _bitte("l2", mandant="firma-b")
          + "SELECT marketing.pult_merkzettel_anlegen('firma-a', 'Eins');\n"
          + "SELECT marketing.pult_merkzettel_anlegen('firma-a', 'Zwei');\n"
          + f"SELECT marketing.chat_merkzettel_vorschlagen({_id('l2')}, 'Bleibt');\n"
          + "CREATE TEMP TABLE r110 AS SELECT marketing.pult_mandant_loeschen('firma-a', 'firma-a', 'probe') AS r;\n"
          + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.chat_merkzettel WHERE mandant = 'firma-a') "
                    "AND NOT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'firma-a') "
                    "AND (SELECT text FROM marketing.chat_merkzettel WHERE mandant = 'firma-b') = 'Bleibt'",
                    "Merkzettel nicht geraeumt")
          + _pruefe("(SELECT (r->>'chat_bitten')::int = 1 AND NOT (r ? 'merkzettel') FROM r110)",
                    "Antwort falsch")
          + _pruefe("current_setting('session_replication_role') = 'origin'", "Trigger aus"), "loeschen")
