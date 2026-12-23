"""Migration 119 (Kurzform am Werk, Format und Vorgabe je Szene, video_kurzform_setzen) und ihre Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette wie test_migration_118, dann 118 und 119 zweimal
(wiederholbar). Jeder Einzeltest laeuft in einer eigenen Transaktion mit ROLLBACK. Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres
from spaces.marketing.tests.test_migration_115 import HILFEN_SQL, _a, _werk
from spaces.marketing.tests.test_migration_117 import (
    DB, ROLLEN, _code_zeilen, _lauf, _ohne_kommentare, _ohne_rumpfe, _pruefe,
)
from spaces.marketing.tests.test_migration_118 import KETTE_BIS_117, M118, _ist, _q, _stand

M119, VERIFY = DB / "119_video_kurzform.sql", DB / "verify_119.sql"
KOPF = "-- RUNBOOK: nach 118. Idempotent, eine Transaktion. Danach verify_119 (in ROLLBACK)."
REGEL = "-- 119 ersetzt keine Funktion; aeltere Dateien lassen sich danach erneut einspielen, 119 bleibt stehen."
NEU = {"video_kurzform_setzen": "marketing.video_kurzform_setzen(uuid, jsonb, jsonb)"}
SPALTEN = (
    "ALTER TABLE marketing.video_werke ADD COLUMN IF NOT EXISTS form text NOT NULL DEFAULT 'lang'\n"
    "    CONSTRAINT video_werke_form_check CHECK (form IN ('lang', 'kurz'));",
    "ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS format text\n"
    "    CONSTRAINT video_szenen_format_check CHECK (format = 'hoch');",
    "ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS vorgabe jsonb\n"
    "    CONSTRAINT video_szenen_vorgabe_check CHECK (jsonb_typeof(vorgabe) = 'array');",
)


def _sql() -> str:
    return M119.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


# --- statisch --------------------------------------------------------------------------------------------------------

def test_kopf_regel_und_eine_transaktion():
    s = _sql()
    assert s.splitlines()[:2] == [KOPF, REGEL]
    zeilen = _code_zeilen(s)
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_keine_vorhandene_funktion_ersetzt():
    assert re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+([\w.]+)\(", _ohne_kommentare(_sql())) == [
        "marketing.video_kurzform_setzen"]
    assert not re.search(r"CREATE\s+FUNCTION", _ohne_kommentare(_sql()))


def test_rechte_nur_entzogen():
    code = _ohne_kommentare(_sql())
    assert re.findall(r"^REVOKE ALL ON FUNCTION ([^;]*) FROM PUBLIC;", code, flags=re.MULTILINE) == list(NEU.values())
    assert not re.search(r"\bGRANT\b|SECURITY\s+DEFINER", code, flags=re.IGNORECASE)


def test_keine_tabelle_fuer_bildauftraege():
    assert not re.search(r"CREATE\s+TABLE", _ohne_kommentare(_sql()), flags=re.IGNORECASE)   # kommt mit 120


def test_spalten_wiederholbar_mit_regel_inline():
    """Alle drei per ADD COLUMN IF NOT EXISTS, die Regel in derselben Anweisung: kein zweites ALTER TABLE."""
    oben = _ohne_rumpfe(_sql())
    for spalte in SPALTEN:
        assert oben.count(spalte) == 1, spalte
    assert len(re.findall(r"\bALTER\s+TABLE\b", oben)) == len(SPALTEN)


def test_sperrt_erst_werk_dann_auftrag():
    """Wie video_ganz_neu, video_an_sales und video_verbessern (112): sonst verklemmten sich zwei Aufrufe."""
    sperren = re.findall(r"FROM\s+(marketing\.video_werke|auftrag\.auftraege)\b[^;]*FOR\s+UPDATE",
                         _ohne_kommentare(_sql()))
    assert sperren == ["marketing.video_werke", "auftrag.auftraege"]


def test_verify_119_in_rollback_und_zusammen_eine_transaktion():
    """Die Klammern stehen allein auf ihrer Zeile: sonst uebersaehe migration_probe.zusammensetzen ein COMMIT und die
    Probe auf der echten Datenbank schriebe fest."""
    zeilen = _code_zeilen(_verify())
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "ROLLBACK;"
    probe = _ohne_rumpfe(zusammensetzen([str(M119), str(VERIFY)]))
    assert re.findall(r"\b(BEGIN|COMMIT|ROLLBACK)\b", probe, flags=re.IGNORECASE) == ["BEGIN", "ROLLBACK"]
    assert _code_zeilen(probe)[0] == "BEGIN;" and _code_zeilen(probe)[-1] == "ROLLBACK;"


def test_verify_119_liest_nur():
    code = _ohne_rumpfe(_verify()) + "\n".join(re.findall(r"\$\$(.*?)\$\$", _ohne_kommentare(_verify()), re.DOTALL))
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|ALTER|CREATE|DROP|GRANT|REVOKE|TRUNCATE)\b", code,
                         flags=re.IGNORECASE)


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg119") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (*KETTE_BIS_117, M118, M119, M119):                                   # 119 zweimal
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


# Hilfe je Probe (pg_temp, mit der Probe zurueckgerollt): reel119(laden) legt einen Video-Auftrag mit Kurzvideo-Konzept
# an, setzt ihn auf in_arbeit (mit Frist) und beginnt das Werk; r119 merkt sich die Werke unter einem Namen.
HILFEN_119 = """
CREATE FUNCTION pg_temp.reel119(p_laden text) RETURNS uuid LANGUAGE plpgsql AS $f$
DECLARE a uuid;
BEGIN
  a := auftrag.anlegen('sales', 'marketing', p_laden, 'probe', 'video', '{"thema":"Reel","kurzvideo":{"version":2}}');
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;
  IF marketing.video_werk_beginnen(a) IS NULL THEN RAISE EXCEPTION 'reel119: kein Werk'; END IF;
  RETURN a;
END $f$;
CREATE TEMP TABLE r119 (name text PRIMARY KEY, a uuid);
"""

# Zwei erfundene Szenen in der Form aus kurzvideo_lesen: je zwei Schritte (Figur, dann ein Bild mit Wortanker und
# Fahrt) und je zwei Abschnitte des Konzepts als Vorgabe.
SZENEN = [
    {"kurz": "Brot braucht nur Zeit",
     "sprechtext": "Brot braucht nur Zeit. Mehl, Wasser, Salz und eine Nacht.",
     "bild": {"schritte": [
         {"vorlage": "avatar", "ab_satz": 0},
         {"vorlage": "bildszene", "datei": "probe/a.png", "ab_satz": 1, "ab_wort": 2, "bewegung": "rein"}]},
     "vorgabe": [{"nr": 1, "sagt": "Brot braucht nur Zeit.", "bild": "avatar"},
                 {"nr": 2, "sagt": "Mehl, Wasser, Salz und eine Nacht.", "bild": "bild", "datei": "probe/a.png"}]},
    {"kurz": "Am Morgen nur noch backen",
     "sprechtext": "Am Morgen nur noch backen. Die Kruste knackt.",
     "bild": {"schritte": [
         {"vorlage": "avatar", "ab_satz": 0},
         {"vorlage": "bildszene", "datei": "probe/b.png", "ab_satz": 1, "ab_wort": 1, "bewegung": "raus"}]},
     "vorgabe": [{"nr": 3, "sagt": "Am Morgen nur noch backen.", "bild": "avatar"},
                 {"nr": 4, "sagt": "Die Kruste knackt.", "bild": "bild", "datei": "probe/b.png"}]},
]
GLIEDERUNG = {"titel": "Brot ueber Nacht", "hook": "Brot braucht nur Zeit",
              "stufen": [{"name": "Kurzvideo", "szenen": [{"kurz": s["kurz"], "bildart": "slide"} for s in SZENEN]}],
              "fehlt": []}


def _probe(pg, rumpf: str, name: str) -> None:
    """rumpf in einer Transaktion mit ROLLBACK, mit den Hilfen aus 115 und 119."""
    _lauf(pg, HILFEN_SQL + HILFEN_119 + rumpf, name)


def _reel(name: str, laden: str) -> str:
    return f"INSERT INTO r119 SELECT '{name}', pg_temp.reel119('{laden}');\n"


def _r(name: str) -> str:
    return f"(SELECT a FROM r119 WHERE name = '{name}')"


def _setzen(a: str, szenen: list | None = None, gliederung: object = None) -> str:
    g = GLIEDERUNG if gliederung is None else gliederung
    return (f"marketing.video_kurzform_setzen({a}, {_q(json.dumps(g))}::jsonb, "
            f"{_q(json.dumps(SZENEN if szenen is None else szenen))}::jsonb)")


def _szene(a: str, nr: int) -> str:
    return f"(SELECT id FROM marketing.video_szenen WHERE auftrag = {a} AND nr = {nr})"


def _szenen(a: str, *felder: str) -> str:
    """Die Szenen des Werks nach nr, je Zeile die genannten Spalten als Liste."""
    werte = ", ".join(f"to_jsonb(s)->'{x}'" for x in felder)
    return (f"SELECT jsonb_agg(jsonb_build_array({werte}) ORDER BY nr) FROM marketing.video_szenen s "
            f"WHERE auftrag = {a}")


def _merken(a: str) -> str:
    return f"CREATE TEMP TABLE vor AS SELECT {_stand(a)} AS x;\n"


def _unveraendert(a: str) -> str:
    return _pruefe(f"(SELECT x FROM vor) = {_stand(a)}", "geaendert")


# --- Einspielen ------------------------------------------------------------------------------------------------------

@_OHNE_PG
def test_119_wiederholbar_und_verify(pg):
    assert "verify_119 ok" in pg.ausfuehren(_verify())
    assert "verify_119 ok" in pg.ausfuehren(zusammensetzen([str(M119), str(VERIFY)]))


# --- Setzen ----------------------------------------------------------------------------------------------------------

@_OHNE_PG
def test_setzen_legt_reel_an_und_selbstlauf_nimmt_es(pg):
    a = _r("r")
    erwartet = [[i + 1, "Kurzvideo", s["kurz"], "text_wartet", "hoch", s["vorgabe"], "slide", "blende", s["bild"],
                 s["sprechtext"], 1, 0] for i, s in enumerate(SZENEN)]
    _probe(pg, _reel("r", "t119a")
           + _ist(f"SELECT eingabe->'kurzvideo' FROM auftrag.auftraege WHERE id = {a}", {"version": 2})
           + _ist(f"to_jsonb({_setzen(a)})", 2)
           + _ist(f"SELECT jsonb_build_array(form, gliederung_stand, gliederung_fassung, gliederung, "
                  f"gliederung_aufgegeben) FROM marketing.video_werke WHERE auftrag = {a}",
                  ["kurz", "text_ok", 1, GLIEDERUNG, None])
           + _ist(_szenen(a, "nr", "stufe", "kurz", "stand", "format", "vorgabe", "bildart", "uebergang", "bild",
                          "sprechtext", "fassung", "variante"), erwartet)
           + _ist(f"SELECT jsonb_build_array(stand, ergebnis->'werkbank'->'szenen', "
                  f"ergebnis->'werkbank'->'je_stand'->'text_wartet') FROM auftrag.auftraege WHERE id = {a}",
                  ["werkbank", 2, 2])
           + _ist(f"SELECT jsonb_agg(jsonb_build_array(tor, stand, fassung) ORDER BY angelegt) "
                  f"FROM marketing.video_vorschlaege WHERE auftrag = {a}",
                  [["text", "wartend", 1], ["text", "wartend", 1]])
           + _ist(f"to_jsonb(marketing.video_selbst_entscheiden({a}))", 2)
           + _ist(_szenen(a, "stand"), [["text_ok"], ["text_ok"]])
           + _ist(f"marketing.video_szene_nehmen({a}, interval '10 min')->'format'", "hoch")
           + _ist(f"SELECT jsonb_agg(jsonb_build_array(f->'nr', f->'fassung', f->'herkunft', f->'sprechtext') "
                  f"ORDER BY o) FROM jsonb_array_elements(marketing.video_fassungen({a})) WITH ORDINALITY x(f, o)",
                  [[i + 1, 1, "agent", s["sprechtext"]] for i, s in enumerate(SZENEN)]), "setzen")


@_OHNE_PG
def test_kurz_fehlt_leer_und_hoechstens_200_zeichen(pg):
    """Ohne kurz bleibt die Spalte leer (''), ein langes kurz wird auf 200 Zeichen gekuerzt; ohne Stufe heisst sie
    Kurzvideo."""
    szenen = copy.deepcopy(SZENEN)
    szenen[0]["kurz"] = "x" * 250
    del szenen[1]["kurz"]
    a = _r("r")
    _probe(pg, _reel("r", "t119k")
           + _ist(f"to_jsonb({_setzen(a, szenen, {'titel': 'ohne Stufen'})})", 2)
           + _ist(_szenen(a, "kurz", "stufe"), [["x" * 200, "Kurzvideo"], ["", "Kurzvideo"]]), "kurz")


@_OHNE_PG
def test_setzen_aus_werkbank_bleibt_werkbank(pg):
    a = _r("r")
    _probe(pg, _reel("r", "t119w")
           + f"UPDATE auftrag.auftraege SET stand = 'werkbank', vergeben_bis = NULL WHERE id = {a};\n"
           + f"CREATE TEMP TABLE v0 AS SELECT cardinality(verlauf) AS n FROM auftrag.auftraege WHERE id = {a};\n"
           + _ist(f"to_jsonb({_setzen(a)})", 2)
           + _pruefe(f"(SELECT stand = 'werkbank' AND cardinality(verlauf) = (SELECT n FROM v0) "
                     f"FROM auftrag.auftraege WHERE id = {a})", "Stand gesetzt"), "werkbank")


def _fall(fall: str) -> tuple[str, str]:
    """-> (Aufbau, Aufruf) fuer einen Fall, der abgelehnt wird."""
    reel, a = _reel("r", "t119f"), _r("r")
    szenen = copy.deepcopy(SZENEN)
    if fall == "eine_szene":
        return reel, _setzen(a, szenen[:1])
    if fall == "sieben_szenen":
        return reel, _setzen(a, [szenen[i % 2] for i in range(7)])
    if fall == "ohne_text":
        szenen[1]["sprechtext"] = " \n\t "
        return reel, _setzen(a, szenen)
    if fall == "vorgabe_kein_array":
        szenen[0]["vorgabe"] = {"nr": 1}
        return reel, _setzen(a, szenen)
    if fall == "bild_kein_objekt":
        szenen[1]["bild"] = szenen[1]["bild"]["schritte"]
        return reel, _setzen(a, szenen)
    if fall == "eintrag_kein_objekt":
        return reel, _setzen(a, [szenen[0], "Am Morgen nur noch backen"])
    if fall == "gliederung_kein_objekt":
        return reel, _setzen(a, szenen, ["Kurzvideo"])
    if fall == "auftrag_erzeugt":
        return reel + f"UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = {a};\n", _setzen(a)
    if fall == "zweimal":
        return reel + f"SELECT {_setzen(a)};\n", _setzen(a, list(reversed(szenen)))
    if fall == "schon_szenen":
        # lange Form mit zwei Szenen; die Gliederung zurueck auf geplant, damit allein die Szenen ablehnen
        return (_werk("w", "t119s") + "UPDATE marketing.video_werke SET gliederung_stand = 'geplant' "
                f"WHERE auftrag = {_a('w')};\n" + f"INSERT INTO r119 SELECT 'r', {_a('w')};\n"), _setzen(a)
    if fall == "lange_form":
        # ein gewoehnlicher Auftrag der langen Form (kein kurzvideo in der Eingabe), Werk in geplant ohne Szenen
        return ("INSERT INTO r119 SELECT 'r', auftrag.anlegen('sales', 'marketing', 't119l', 'probe', 'video', "
                "'{\"thema\":\"Sauerteig\"}');\n"
                f"UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' "
                f"WHERE id = {a};\n"
                + _pruefe(f"marketing.video_werk_beginnen({a}) IS NOT NULL", "kein Werk")
                + _pruefe(f"(SELECT NOT eingabe ? 'kurzvideo' FROM auftrag.auftraege WHERE id = {a}) AND "
                          f"(SELECT gliederung_stand = 'geplant' FROM marketing.video_werke WHERE auftrag = {a})",
                          "Aufbau")), _setzen(a)
    if fall == "ohne_werk":
        return (reel + f"DELETE FROM marketing.video_werke WHERE auftrag = {a};\n"), _setzen(a)
    raise AssertionError(fall)


@_OHNE_PG
@pytest.mark.parametrize("fall", ["eine_szene", "sieben_szenen", "ohne_text", "vorgabe_kein_array",
                                  "bild_kein_objekt", "auftrag_erzeugt", "schon_szenen", "eintrag_kein_objekt",
                                  "gliederung_kein_objekt", "zweimal", "ohne_werk", "lange_form"])
def test_setzen_abgelehnt_aendert_nichts(pg, fall):
    """Ergebnis NULL; Werk, Szenen, Vorschlaege, Fassungen und Auftrag wie vorher."""
    aufbau, aufruf = _fall(fall)
    a = _r("r")
    _probe(pg, aufbau + _merken(a) + _ist(f"to_jsonb({aufruf})", None) + _unveraendert(a), fall)


@_OHNE_PG
def test_sechs_szenen_gehen(pg):
    a = _r("r")
    _probe(pg, _reel("r", "t119g") + _ist(f"to_jsonb({_setzen(a, [SZENEN[i % 2] for i in range(6)])})", 6)
           + _ist(f"SELECT to_jsonb(max(nr)) FROM marketing.video_szenen WHERE auftrag = {a}", 6), "sechs")


@_OHNE_PG
def test_scheitert_der_text_bleibt_nichts(pg):
    """Liefert video_szene_text_setzen NULL, bricht alles ab: auch die erste Szene und das Werk bleiben, wie sie
    waren."""
    a = _r("r")
    _probe(pg, _reel("r", "t119x") + _merken(a)
           + "ALTER FUNCTION marketing.video_szene_text_setzen(uuid, jsonb) RENAME TO echt119;\n"
             "CREATE FUNCTION marketing.video_szene_text_setzen(p_szene uuid, p_text jsonb) RETURNS text "
             "LANGUAGE sql AS $f$ SELECT CASE WHEN (SELECT nr FROM marketing.video_szenen WHERE id = p_szene) = 1 "
             "THEN marketing.echt119(p_szene, p_text) END $f$;\n"
           + f"DO $$ BEGIN\n  PERFORM {_setzen(a)};\n  RAISE EXCEPTION 'angenommen';\n"
             "EXCEPTION WHEN raise_exception THEN\n"
             "  IF SQLERRM NOT LIKE '119: Szene 2 %' THEN RAISE; END IF;\nEND $$;\n"
           + _unveraendert(a), "text")


# --- Danach ----------------------------------------------------------------------------------------------------------

@_OHNE_PG
def test_ton_neu_behaelt_format_vorgabe_und_bild(pg):
    a = _r("r")
    felder = ("format", "vorgabe", "bild", "sprechtext")
    _probe(pg, _reel("r", "t119t") + _ist(f"to_jsonb({_setzen(a)})", 2)
           + _ist(f"to_jsonb(marketing.video_selbst_entscheiden({a}))", 2)
           + f"UPDATE marketing.video_szenen SET stand = 'fertig' WHERE id = {_szene(a, 1)};\n"   # Testaufbau
           + f"CREATE TEMP TABLE vor1 AS {_szenen(a, *felder)};\n"
           + _pruefe(f"marketing.video_szene_ton_neu({_szene(a, 1)})", "Ton neu")
           + _pruefe(f"(SELECT * FROM vor1) = ({_szenen(a, *felder)})", "Szene geaendert")
           + _ist(_szenen(a, "stand", "format"), [["text_ok", "hoch"], ["text_ok", "hoch"]]), "tonneu")


@_OHNE_PG
def test_lange_form_bleibt(pg):
    """Ein Werk der langen Form: form 'lang', Szenen ohne Format und Vorgabe. Die Arbeitsform zeigt beide Schluessel mit
    null und ist sonst dieselbe wie ohne die Spalten (im selben Lauf weggenommen, zurueckgerollt)."""
    ohne = ("jsonb_set(j, '{szenen}', (SELECT jsonb_agg(s - 'format' - 'vorgabe' ORDER BY o) "
            "FROM jsonb_array_elements(j->'szenen') WITH ORDINALITY x(s, o)))")
    _probe(pg, _werk("w", "t119") + f"CREATE TEMP TABLE mit AS SELECT marketing._video_werk_json({_a('w')}) AS j;\n"
           + _ist(f"SELECT to_jsonb(form) FROM marketing.video_werke WHERE auftrag = {_a('w')}", "lang")
           + _ist(_szenen(_a("w"), "format", "vorgabe"), [[None, None], [None, None]])
           + _pruefe("(SELECT bool_and(s ? 'format' AND s ? 'vorgabe' AND s->'format' = 'null' "
                     "AND s->'vorgabe' = 'null') FROM mit, jsonb_array_elements(j->'szenen') s)", "Schluessel")
           + "ALTER TABLE marketing.video_szenen DROP COLUMN format, DROP COLUMN vorgabe;\n"
           + _pruefe(f"(SELECT {ohne} FROM mit) = marketing._video_werk_json({_a('w')})", "sonst anders"),
           "lang")


@_OHNE_PG
def test_regeln_an_den_spalten(pg):
    for i, (aenderung, regel) in enumerate([
            ("video_werke SET form = 'mittel'", "video_werke_form_check"),
            ("video_szenen SET format = 'quer'", "video_szenen_format_check"),
            ("video_szenen SET vorgabe = '{}'", "video_szenen_vorgabe_check")]):
        with pytest.raises(RuntimeError) as e:
            _probe(pg, _werk("w", f"t119r{i}") + f"UPDATE marketing.{aenderung} WHERE auftrag = {_a('w')};\n",
                   "regel")
        assert regel in str(e.value)


@_OHNE_PG
def test_fremde_rollen_duerfen_nicht(pg):
    teile = [f"NOT has_function_privilege('{r}', '{sig}', 'EXECUTE')" for sig in NEU.values() for r in ROLLEN]
    _lauf(pg, _pruefe(" AND ".join(teile), "Rechte zu weit"), "rechte")
