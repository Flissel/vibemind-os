"""Migration 120 (Bildauftraege aus Motiven, Herkunft des Tons) und ihre Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette wie test_migration_119, dann 118, 119 und 120
zweimal (wiederholbar). Jeder Einzeltest laeuft in einer eigenen Transaktion mit ROLLBACK; nur der Wettlauf zweier
Bild-Arbeiter schreibt fest und raeumt danach auf. Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres
from spaces.marketing.tests.test_migration_115 import HILFEN_SQL, _a, _werk
from spaces.marketing.tests.test_migration_117 import (
    DB, LOESCHEN, ROLLEN, _code_zeilen, _definition, _lauf, _ohne_kommentare, _ohne_rumpfe, _pruefe,
)
from spaces.marketing.tests.test_migration_118 import KETTE_BIS_117, M118, _Sitzung, _ist, _q, _warte_bis
from spaces.marketing.tests.test_migration_119 import HILFEN_119, M119, _r, _reel, _setzen, _szene

M120, VERIFY = DB / "120_video_motive.sql", DB / "verify_120.sql"
KOPF = "-- RUNBOOK: nach 119. Idempotent, eine Transaktion. Danach verify_120 (in ROLLBACK)."
REGEL = "-- 120 ersetzt keine Funktion; aeltere Dateien lassen sich danach erneut einspielen, 120 bleibt stehen."
NEU = {
    "video_motive_anlegen": "marketing.video_motive_anlegen(uuid, jsonb)",
    "video_motive": "marketing.video_motive(uuid)",
    "video_motiv_naechster": "marketing.video_motiv_naechster(interval)",
    "video_motiv_verlaengern": "marketing.video_motiv_verlaengern(uuid, interval)",
    "video_motiv_fertig": "marketing.video_motiv_fertig(uuid, text)",
    "video_motiv_fehler": "marketing.video_motiv_fehler(uuid, text)",
    "video_motiv_neu": "marketing.video_motiv_neu(uuid, int, int)",
    "video_motive_erledigt": "marketing.video_motive_erledigt(uuid, uuid[])",
    "video_motive_abschliessen": "marketing.video_motive_abschliessen(uuid)",
    "video_reel_bild_einsetzen": "marketing.video_reel_bild_einsetzen(uuid, jsonb, uuid[])",
}
# Trigger-Funktion: pult_mandant_loeschen loescht die Werke im replica-Modus, dort greift ON DELETE CASCADE nicht.
TRIGGER = "video_werke_motive_mit"
MIT_WERK = {"_video_motive_mit_werk": "marketing._video_motive_mit_werk()"}
# Trigger-Funktion: die Herkunft des Tons verfaellt bei neuem Text oder neuer Variante (wie video_szenen_ton_weg, 118).
TRIGGER_SZENEN = "video_szenen_ton_herkunft_weg"
HERKUNFT = {"_video_szene_ton_herkunft_weg": "marketing._video_szene_ton_herkunft_weg()"}
SPALTE = "ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS ton_aus_variante int;"
ZWEIMAL = "Die Bilderzeugung brach zweimal ab."
NICHT_GELUNGEN = "Das Bild ist nicht gelungen."
ZEIT_UM = "Die Zeit für die Bilder ist abgelaufen."
DATEI = r"^m[0-9]{2}-[0-9]-[0-9]{1,3}-[0-9]{1,2}\.jpg$"


def _sql() -> str:
    return M120.read_text(encoding="utf-8")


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
    namen = re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.(\w+)\(", _ohne_kommentare(_sql()))
    assert sorted(namen) == sorted([*NEU, *MIT_WERK, *HERKUNFT])
    assert not re.search(r"CREATE\s+FUNCTION", _ohne_kommentare(_sql()))
    assert LOESCHEN not in _ohne_kommentare(_sql())             # die Loesch-Funktion bleibt die aus 118
    # keiner der Namen kommt in einer frueheren Migration vor
    for datei in sorted(DB.glob("[0-9][0-9][0-9]_*.sql")):
        if datei.name < "120":
            alt = _ohne_kommentare(datei.read_text(encoding="utf-8"))
            for name in [*NEU, *MIT_WERK, *HERKUNFT]:
                assert not re.search(rf"FUNCTION\s+marketing\.{name}\(", alt), (datei.name, name)


def test_rechte_nur_entzogen():
    code = _ohne_kommentare(_sql())
    assert re.findall(r"^REVOKE ALL ON FUNCTION ([^;]*) FROM PUBLIC;", code, flags=re.MULTILINE) == [
        *NEU.values(), *MIT_WERK.values(), *HERKUNFT.values()]
    assert "REVOKE ALL ON TABLE marketing.video_motive FROM PUBLIC, anon, authenticated, sales_app;" in code
    assert not re.search(r"\bGRANT\b|SECURITY\s+DEFINER", code, flags=re.IGNORECASE)


def test_fremdschluessel_mit_cascade():
    assert re.search(r"REFERENCES\s+marketing\.video_werke\(auftrag\)\s+ON\s+DELETE\s+CASCADE", _sql())


def test_tabelle_spalte_und_trigger_wiederholbar():
    oben = _ohne_rumpfe(_sql())
    assert oben.count("CREATE TABLE IF NOT EXISTS marketing.video_motive (") == 1
    assert oben.count(SPALTE) == 1
    assert re.findall(r"\bALTER\s+TABLE\s+[^;]*;", oben) == [SPALTE]
    # der Trigger an video_werke entsteht nur, wenn er fehlt (DO-Block): kein DROP, ein weiterer Lauf sperrt nicht
    code = _ohne_kommentare(_sql())
    assert code.count("DO $$") == 1 and f"DROP TRIGGER IF EXISTS {TRIGGER}" not in code
    do = code[code.index("DO $$"):code.index("END $$;", code.index("DO $$"))]
    assert do.index("IF v_an IS NULL THEN") < do.index(
        f"CREATE TRIGGER {TRIGGER} AFTER DELETE ON marketing.video_werke FOR EACH ROW")
    assert do.index("IF v_an IS DISTINCT FROM 'A' THEN") < do.index(
        f"ALTER TABLE marketing.video_werke ENABLE ALWAYS TRIGGER {TRIGGER};")
    # der Trigger der Szenen wie video_szenen_ton_weg in 118: DROP IF EXISTS, dann CREATE, nach der Spalte
    drop = f"DROP TRIGGER IF EXISTS {TRIGGER_SZENEN} ON marketing.video_szenen;"
    neu = f"CREATE TRIGGER {TRIGGER_SZENEN} BEFORE UPDATE ON marketing.video_szenen FOR EACH ROW"
    assert oben.count(drop) == 1 and oben.count(neu) == 1
    assert oben.index(SPALTE) < oben.index(drop) < oben.index(neu)
    # kein Datenumbau ausserhalb der Funktionsrumpfe
    assert not re.search(r"\b(DELETE|UPDATE|INSERT|TRUNCATE)\b",
                         re.sub(r"ON\s+DELETE\s+CASCADE|BEFORE\s+UPDATE", "", oben))


def test_sperrt_erst_werk_dann_auftrag():
    """Wie video_ganz_neu, video_an_sales, video_verbessern (112) und video_kurzform_setzen (119)."""
    s = _sql()
    for name in ("video_motive_anlegen", "video_motiv_neu", "video_reel_bild_einsetzen"):
        sperren = re.findall(r"FROM\s+(marketing\.video_werke|auftrag\.auftraege)\b[^;]*FOR\s+UPDATE",
                             _ohne_kommentare(_definition(s, name)))
        assert sperren == ["marketing.video_werke", "auftrag.auftraege"], name


def test_naechster_ordnet_ueber_sperre():
    rumpf = _ohne_kommentare(_definition(_sql(), "video_motiv_naechster"))
    sperre = rumpf.index("pg_advisory_xact_lock(hashtext('marketing.video_motiv_naechster'))")
    assert rumpf.index("RETURN NULL") < sperre < rumpf.index("UPDATE marketing.video_motive")
    assert "FOR UPDATE OF m SKIP LOCKED" in rumpf


def test_saetze_und_dateimuster_woertlich():
    s = _sql()
    for satz in (ZWEIMAL, NICHT_GELUNGEN, ZEIT_UM):
        assert f"'{satz}'" in s, satz
    assert f"'{DATEI}'" in s


def test_verify_120_in_rollback_und_zusammen_eine_transaktion():
    """Die Klammern stehen allein auf ihrer Zeile: sonst uebersaehe migration_probe.zusammensetzen ein COMMIT und die
    Probe auf der echten Datenbank schriebe fest."""
    zeilen = _code_zeilen(_verify())
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "ROLLBACK;"
    probe = _ohne_rumpfe(zusammensetzen([str(M120), str(VERIFY)]))
    assert re.findall(r"\b(BEGIN|COMMIT|ROLLBACK)\b", probe, flags=re.IGNORECASE) == ["BEGIN", "ROLLBACK"]
    assert _code_zeilen(probe)[0] == "BEGIN;" and _code_zeilen(probe)[-1] == "ROLLBACK;"


def test_verify_120_liest_nur_und_prueft_alles():
    v = _verify()
    code = _ohne_rumpfe(v) + "\n".join(re.findall(r"\$\$(.*?)\$\$", _ohne_kommentare(v), re.DOTALL))
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|ALTER|CREATE|DROP|GRANT|REVOKE|TRUNCATE)\b", code,
                         flags=re.IGNORECASE)
    for sig in [*NEU.values(), *MIT_WERK.values(), *HERKUNFT.values()]:
        assert f"'{sig}'" in v, sig
    assert f"'{TRIGGER}'" in v and f"'{TRIGGER_SZENEN}'" in v and "tgtype = 9" in v and "tgtype = 19" in v
    for rolle in ("anon", "authenticated", "sales_app"):
        assert f"'{rolle}'" in v
    assert "confdeltype" in v and "ton_aus_variante" in v and "tgenabled" in v
    assert "RAISE NOTICE 'verify_120 ok';" in v


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg120") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (*KETTE_BIS_117, M118, M119, M120, M120):                             # 120 zweimal
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


# Hilfen je Probe (pg_temp, mit der Probe zurueckgerollt): m120(auftrag, abschnitt, bild) ist die id eines Motivs,
# zeile120(id) die Zeile als jsonb, motive120(auftrag) alle Zeilen des Auftrags (nach abschnitt, bild).
HILFEN_120 = """
CREATE FUNCTION pg_temp.m120(p_auftrag uuid, p_abschnitt int, p_bild int) RETURNS uuid LANGUAGE sql AS $f$
  SELECT id FROM marketing.video_motive WHERE auftrag = p_auftrag AND abschnitt = p_abschnitt AND bild = p_bild;
$f$;
CREATE FUNCTION pg_temp.zeile120(p_id uuid) RETURNS jsonb LANGUAGE sql AS $f$
  SELECT to_jsonb(m) FROM marketing.video_motive m WHERE id = p_id;
$f$;
CREATE FUNCTION pg_temp.motive120(p_auftrag uuid) RETURNS jsonb LANGUAGE sql AS $f$
  SELECT coalesce(jsonb_agg(to_jsonb(m) ORDER BY abschnitt, bild), '[]') FROM marketing.video_motive m
   WHERE auftrag = p_auftrag;
$f$;
"""

ZWEI = [{"abschnitt": 1, "bild": 0, "motiv": "Ein Laib Brot auf dem Holztisch"},
        {"abschnitt": 2, "bild": 1, "motiv": "Mehl staubt ueber eine Schuessel"}]


def _probe(pg, rumpf: str, name: str) -> None:
    """rumpf in einer Transaktion mit ROLLBACK, mit den Hilfen aus 115, 119 und 120."""
    _lauf(pg, HILFEN_SQL + HILFEN_119 + HILFEN_120 + rumpf, name)


def reel120(name: str) -> str:
    """Ein Video-Auftrag mit Kurzvideo-Konzept in in_arbeit, Werk in geplant (wie reel119)."""
    return _reel(name, f"t120{name}")


def kurz120(name: str) -> str:
    """reel120 mit den Motiven ZWEI, dann das Reel gesetzt und die Texte selbst entschieden (Szenen text_ok, Auftrag
    werkbank)."""
    a = _r(name)
    return (reel120(name) + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2) + _ist(f"to_jsonb({_setzen(a)})", 2)
            + _ist(f"to_jsonb(marketing.video_selbst_entscheiden({a}))", 2))


def _anlegen(a: str, motive: object) -> str:
    return f"marketing.video_motive_anlegen({a}, {_q(json.dumps(motive))}::jsonb)"


def _m(a: str, abschnitt: int, bild: int) -> str:
    return f"pg_temp.m120({a}, {abschnitt}, {bild})"


def _naechster(frist: str = "interval '5 min'") -> str:
    return f"marketing.video_motiv_naechster({frist})"


def _vergeben(a: str, abschnitt: int, bild: int) -> str:
    """Der naechste Aufruf vergibt genau dieses Motiv (Testaufbau)."""
    return _ist(f"{_naechster()} - 'motiv' - 'auftrag' - 'id' - 'fassung' - 'versuch'",
                {"abschnitt": abschnitt, "bild": bild}) + _pruefe(
        f"(SELECT stand = 'in_arbeit' FROM marketing.video_motive WHERE id = {_m(a, abschnitt, bild)})", "vergeben")


def _name(abschnitt: int, bild: int, fassung: int = 1, versuch: int = 1) -> str:
    """Der Dateiname, den die API aus der Zeile baut (_motiv_ziel in api/werkbank.py)."""
    return f"m{abschnitt:02d}-{bild}-{fassung}-{versuch}.jpg"


def _fertig(a: str, abschnitt: int, bild: int) -> str:
    """Vergeben (Fassung 1, Versuch 1) und fertig mit dem Namen aus der Zeile."""
    return _vergeben(a, abschnitt, bild) + _pruefe(
        f"marketing.video_motiv_fertig({_m(a, abschnitt, bild)}, '{_name(abschnitt, bild)}')", "fertig")


def _felder(a: str, *felder: str) -> str:
    werte = ", ".join(f"to_jsonb(m)->'{x}'" for x in felder)
    return (f"SELECT coalesce(jsonb_agg(jsonb_build_array({werte}) ORDER BY abschnitt, bild), '[]') "
            f"FROM marketing.video_motive m WHERE auftrag = {a}")


def _alles(a: str) -> str:
    """Werk, Szenen, Vorschlaege, Fassungen, Auftrag und Motive des Auftrags."""
    return ("jsonb_build_array(\n"
            f"  (SELECT to_jsonb(w) FROM marketing.video_werke w WHERE auftrag = {a}),\n"
            f"  (SELECT jsonb_agg(to_jsonb(s) ORDER BY nr) FROM marketing.video_szenen s WHERE auftrag = {a}),\n"
            f"  (SELECT jsonb_agg(to_jsonb(v) ORDER BY kennung) FROM marketing.video_vorschlaege v "
            f"WHERE auftrag = {a}),\n"
            f"  (SELECT jsonb_agg(to_jsonb(f) ORDER BY id) FROM marketing.video_szenen_fassungen f "
            f"WHERE auftrag = {a}),\n"
            f"  (SELECT to_jsonb(x) FROM auftrag.auftraege x WHERE id = {a}),\n"
            f"  pg_temp.motive120({a}))")


def _merken(a: str, tabelle: str = "vor") -> str:
    return f"CREATE TEMP TABLE {tabelle} AS SELECT {_alles(a)} AS x;\n"


def _unveraendert(a: str, tabelle: str = "vor") -> str:
    return _pruefe(f"(SELECT x FROM {tabelle}) = {_alles(a)}", "geaendert")


BILD_NEU = {"schritte": [{"vorlage": "avatar", "ab_satz": 0},
                         {"vorlage": "bildszene", "datei": "_motive/m01-0-1-1.jpg", "ab_satz": 1, "ab_wort": 2,
                          "bewegung": "rein"}]}


def _einsetzen(szene: str, ids: str, bild: object = None) -> str:
    b = BILD_NEU if bild is None else bild
    return f"marketing.video_reel_bild_einsetzen({szene}, {_q(json.dumps(b))}::jsonb, {ids})"


# --- Einspielen ------------------------------------------------------------------------------------------------------

@_OHNE_PG
def test_120_wiederholbar_und_verify(pg):
    assert "verify_120 ok" in pg.ausfuehren(_verify())
    assert "verify_120 ok" in pg.ausfuehren(zusammensetzen([str(M120), str(VERIFY)]))


SPERREN_SQL = (
    "SELECT 'SPERRE ' || c.oid::regclass::text || ' ' || l.mode AS x FROM pg_locks l "
    "JOIN pg_class c ON c.oid = l.relation WHERE l.pid = pg_backend_pid() AND l.locktype = 'relation' "
    "AND c.relname IN ('video_werke', 'video_szenen') ORDER BY 1;")


@_OHNE_PG
def test_sperren_wie_im_kopf_zweiter_lauf(pg):
    rumpf = "\n".join(z for z in _sql().splitlines() if z.strip() not in ("BEGIN;", "COMMIT;"))
    aus = pg.ausfuehren("BEGIN;\n" + rumpf + "\n" + SPERREN_SQL + "\nROLLBACK;\n")
    assert [z.strip().removeprefix("SPERRE ") for z in aus.splitlines() if "SPERRE " in z and "||" not in z] == [
        # video_werke gar nicht: der Trigger dort steht schon, der DO-Block legt nichts an
        "marketing.video_szenen AccessExclusiveLock", "marketing.video_szenen AccessShareLock",
        "marketing.video_szenen ShareRowExclusiveLock"]


# --- Anlegen und lesen -----------------------------------------------------------------------------------------------

@_OHNE_PG
def test_anlegen_idempotent_und_hoechstens_20(pg):
    a, b = _r("r"), _r("s")
    neunzehn = [{"abschnitt": 10 + i, "bild": 0, "motiv": f"Brot Nummer {i}"} for i in range(19)]
    einundzwanzig = [{"abschnitt": 1 + i, "bild": 0, "motiv": f"Brot Nummer {i}"} for i in range(21)]
    _probe(pg, reel120("r") + reel120("s")
           + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2)
           + _ist(_felder(a, "abschnitt", "bild", "motiv", "stand", "fassung", "versuche", "datei", "fehler",
                          "erledigt", "vergeben_bis"),
                  [[1, 0, ZWEI[0]["motiv"], "offen", 1, 0, None, None, False, None],
                   [2, 1, ZWEI[1]["motiv"], "offen", 1, 0, None, None, False, None]])
           + f"UPDATE marketing.video_motive SET angelegt = now() - interval '5 min' WHERE auftrag = {a};\n"
           + f"CREATE TEMP TABLE m0 AS SELECT pg_temp.motive120({a}) AS x;\n"
           + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2)
           + _pruefe(f"(SELECT x FROM m0) = pg_temp.motive120({a})", "zweites Anlegen aendert")
           + _ist(f"to_jsonb({_anlegen(a, neunzehn)})", None)
           + _pruefe(f"(SELECT x FROM m0) = pg_temp.motive120({a})", "19 weitere angelegt")
           + _ist(f"to_jsonb({_anlegen(a, neunzehn[:18])})", 20)
           + _ist(f"to_jsonb({_anlegen(b, einundzwanzig)})", None)
           + _ist(f"to_jsonb({_anlegen(b, einundzwanzig[:20])})", 20), "anlegen")


@_OHNE_PG
@pytest.mark.parametrize("motive", [
    [ZWEI[0], {**ZWEI[1], "abschnitt": 1, "bild": 0}],
    [{**ZWEI[0], "abschnitt": 0}], [{**ZWEI[0], "abschnitt": 100}], [{**ZWEI[0], "abschnitt": 1.5}],
    [{**ZWEI[0], "abschnitt": "1"}], [{**ZWEI[0], "bild": 10}], [{**ZWEI[0], "bild": -1}],
    [{**ZWEI[0], "motiv": "  \n "}], [{**ZWEI[0], "motiv": "x" * 601}], [{**ZWEI[0], "motiv": 7}],
    [{"abschnitt": 1, "bild": 0}], ["Brot"], [], {"motive": ZWEI},
], ids=["doppelt", "abschnitt0", "abschnitt100", "abschnitt_bruch", "abschnitt_text", "bild10", "bild_minus",
        "motiv_leer", "motiv_601", "motiv_zahl", "ohne_motiv", "kein_objekt", "leer", "keine_liste"])
def test_anlegen_falsche_eingabe_null(pg, motive):
    a = _r("r")
    _probe(pg, reel120("r") + _merken(a) + _ist(f"to_jsonb({_anlegen(a, motive)})", None) + _unveraendert(a),
           "eingabe")


@_OHNE_PG
def test_anlegen_kuerzt_und_nimmt_600(pg):
    a = _r("r")
    _probe(pg, reel120("r")
           + _ist(f"to_jsonb({_anlegen(a, [{'abschnitt': 99, 'bild': 9, 'motiv': ' ' + 'x' * 600 + chr(10)}])})", 1)
           + _ist(_felder(a, "abschnitt", "bild", "motiv"), [[99, 9, "x" * 600]]), "600")


@_OHNE_PG
@pytest.mark.parametrize("fall", ["gliederung_gesetzt", "ohne_kurzvideo", "auftrag_erzeugt", "ohne_werk"])
def test_anlegen_nur_vor_der_gliederung_und_nur_fuer_kurzvideo(pg, fall):
    a = _r("r")
    aufbau = {
        "gliederung_gesetzt": reel120("r") + _ist(f"to_jsonb({_setzen(a)})", 2),
        "ohne_kurzvideo": ("INSERT INTO r119 SELECT 'r', auftrag.anlegen('sales', 'marketing', 't120l', 'probe', "
                           "'video', '{\"thema\":\"Sauerteig\"}');\n"
                           f"UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval "
                           f"'10 min' WHERE id = {a};\nSELECT marketing.video_werk_beginnen({a});\n"),
        "auftrag_erzeugt": reel120("r") + f"UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = {a};\n",
        "ohne_werk": ("INSERT INTO r119 SELECT 'r', auftrag.anlegen('sales', 'marketing', 't120o', 'probe', 'video', "
                      "'{\"kurzvideo\":{\"version\":2}}');\n"
                      f"UPDATE auftrag.auftraege SET stand = 'in_arbeit' WHERE id = {a};\n"),
    }[fall]
    _probe(pg, aufbau + _merken(a) + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", None) + _unveraendert(a), fall)


@_OHNE_PG
def test_lesen_und_frist_aus_anzahl(pg):
    a = _r("r")
    leer = {"motive": [], "frist_abgelaufen": False, "vergeben": False}
    _probe(pg, reel120("r")
           + _ist(f"marketing.video_motive({a})", leer)
           + _ist("marketing.video_motive(gen_random_uuid())", leer)
           + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2)
           + _ist(f"(SELECT jsonb_agg(m - 'id' ORDER BY o) FROM jsonb_array_elements(marketing.video_motive({a})"
                  f"->'motive') WITH ORDINALITY x(m, o))",
                  [{"abschnitt": z["abschnitt"], "bild": z["bild"], "motiv": z["motiv"], "stand": "offen",
                    "fassung": 1, "versuche": 0, "datei": None, "fehler": None, "erledigt": False} for z in ZWEI])
           + _pruefe(f"(SELECT bool_and((m->>'id')::uuid = {_m(a, 1, 0)} OR (m->>'id')::uuid = "
                     f"{_m(a, 2, 1)}) FROM jsonb_array_elements(marketing.video_motive({a})->'motive') m)", "id")
           + f"UPDATE marketing.video_motive SET angelegt = now() - interval '17 min' WHERE auftrag = {a};\n"
           + _ist(f"marketing.video_motive({a}) - 'motive'", {"frist_abgelaufen": False, "vergeben": False})
           + f"UPDATE marketing.video_motive SET angelegt = now() - interval '19 min' WHERE auftrag = {a};\n"
           + _ist(f"marketing.video_motive({a}) - 'motive'", {"frist_abgelaufen": True, "vergeben": False})
           + _vergeben(a, 1, 0)
           + _ist(f"marketing.video_motive({a}) - 'motive'", {"frist_abgelaufen": True, "vergeben": True}), "lesen")


# --- Vergeben, einer nach dem anderen --------------------------------------------------------------------------------

@_OHNE_PG
def test_naechster_streng_nacheinander(pg):
    a, b = _r("r"), _r("s")
    _probe(pg, reel120("r") + reel120("s")
           + _ist(f"to_jsonb({_anlegen(a, ZWEI[:1])})", 1) + _ist(f"to_jsonb({_anlegen(b, ZWEI[1:])})", 1)
           + f"UPDATE marketing.video_motive SET angelegt = now() - interval '1 min' WHERE auftrag = {a};\n"
           + f"CREATE TEMP TABLE n1 AS SELECT {_naechster()} AS x;\n"
           + _ist("SELECT x - 'id' - 'auftrag' FROM n1", {"abschnitt": 1, "bild": 0, "motiv": ZWEI[0]["motiv"],
                                                          "fassung": 1, "versuch": 1})
           + _pruefe(f"(SELECT (x->>'id')::uuid = {_m(a, 1, 0)} AND (x->>'auftrag')::uuid = {a} FROM n1)", "erstes")
           + _ist(f"SELECT jsonb_build_array(stand, versuche, vergeben_bis = now() + interval '5 min') "
                  f"FROM marketing.video_motive WHERE id = {_m(a, 1, 0)}", ["in_arbeit", 1, True])
           + _ist(_naechster(), None)
           + _pruefe(f"marketing.video_motiv_fertig({_m(a, 1, 0)}, 'm01-0-1-1.jpg')", "fertig")
           + _ist(f"{_naechster()} - 'id' - 'auftrag'", {"abschnitt": 2, "bild": 1, "motiv": ZWEI[1]["motiv"],
                                                          "fassung": 1, "versuch": 1})
           + _ist(_naechster(), None), "nacheinander")


@_OHNE_PG
@pytest.mark.parametrize("frist", ["NULL::interval", "interval '59 s'", "interval '61 min'", "interval '-5 min'"])
def test_naechster_frist_ausserhalb_null(pg, frist):
    a = _r("r")
    _probe(pg, reel120("r") + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2) + _merken(a)
           + _ist(_naechster(frist), None) + _unveraendert(a), "frist")


@_OHNE_PG
def test_naechster_nimmt_frist_1_und_60_min(pg):
    a = _r("r")
    _probe(pg, reel120("r") + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2)
           + _pruefe(_naechster("interval '1 min'") + " IS NOT NULL", "1 min")
           + f"UPDATE marketing.video_motive SET stand = 'offen', vergeben_bis = NULL WHERE auftrag = {a};\n"
           + _pruefe(_naechster("interval '60 min'") + " IS NOT NULL", "60 min"), "frist_ok")


@_OHNE_PG
def test_lease_abgelaufen_zweimal_dann_gescheitert(pg):
    a = _r("r")
    abgelaufen = f"UPDATE marketing.video_motive SET vergeben_bis = now() - interval '1 s' WHERE auftrag = {a};\n"
    _probe(pg, reel120("r") + _ist(f"to_jsonb({_anlegen(a, ZWEI[:1])})", 1)
           + _ist(f"{_naechster()}->'versuch'", 1) + abgelaufen
           + _ist(f"{_naechster()} - 'id' - 'auftrag' - 'motiv'", {"abschnitt": 1, "bild": 0, "fassung": 1,
                                                                    "versuch": 2})
           + _ist(_naechster(), None) + abgelaufen
           + _ist(_naechster(), None)
           + _ist(_felder(a, "stand", "fehler", "versuche", "vergeben_bis"), [["gescheitert", ZWEIMAL, 2, None]])
           + _ist(_naechster(), None), "lease")


@_OHNE_PG
@pytest.mark.parametrize("fall", ["erzeugt", "gesendet", "fehler"])
def test_naechster_nur_fuer_laufende_auftraege(pg, fall):
    a = _r("r")
    aendern = {
        "erzeugt": f"UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = {a};\n",
        "gesendet": (f"UPDATE auftrag.auftraege SET stand = 'werkbank', "
                     f"ergebnis = ergebnis || '{{\"gesendet\": true}}' WHERE id = {a};\n"),
        "fehler": f"UPDATE auftrag.auftraege SET stand = 'fehler' WHERE id = {a};\n",
    }[fall]
    _probe(pg, reel120("r") + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2) + aendern + _merken(a)
           + _ist(_naechster(), None) + _unveraendert(a), fall)


@_OHNE_PG
def test_verlaengern_nur_in_arbeit(pg):
    a = _r("r")
    _probe(pg, reel120("r") + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2)
           + _pruefe(f"NOT marketing.video_motiv_verlaengern({_m(a, 1, 0)}, interval '10 min')", "offen verlaengert")
           + _vergeben(a, 1, 0)
           + _pruefe(f"NOT marketing.video_motiv_verlaengern({_m(a, 1, 0)}, interval '61 min')", "61 min")
           + _pruefe(f"NOT marketing.video_motiv_verlaengern({_m(a, 1, 0)}, NULL)", "ohne Frist")
           + _pruefe(f"marketing.video_motiv_verlaengern({_m(a, 1, 0)}, interval '30 min')", "nicht verlaengert")
           + _pruefe(f"(SELECT vergeben_bis = now() + interval '30 min' FROM marketing.video_motive "
                     f"WHERE id = {_m(a, 1, 0)})", "Frist")
           + _pruefe("NOT marketing.video_motiv_verlaengern(gen_random_uuid(), interval '10 min')", "unbekannt"),
           "verlaengern")


# --- Fertig, Fehler, abschliessen, erledigt --------------------------------------------------------------------------

@_OHNE_PG
def test_fertig_und_fehler_nur_in_arbeit(pg):
    a = _r("r")
    m1, m2 = _m(a, 1, 0), _m(a, 2, 1)
    _probe(pg, reel120("r") + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2)
           + _pruefe(f"NOT marketing.video_motiv_fertig({m1}, 'm01-0-1-1.jpg')", "fertig an offener Zeile")
           + _pruefe(f"NOT marketing.video_motiv_fehler({m1}, 'kaputt')", "fehler an offener Zeile")
           + _vergeben(a, 1, 0)
           + "".join(_pruefe(f"NOT marketing.video_motiv_fertig({m1}, {_q(d)})", f"Datei {d}") for d in (
               "x.jpg", "m1-0-1-1.jpg", "m01-0-1-1.png", "m01-10-1-1.jpg", "m01-0-1234-1.jpg", "m01-0-1-123.jpg",
               "../m01-0-1-1.jpg", "m01-0-1-1.jpg\n", None,
               "m01-0-2-1.jpg", "m01-0-1-2.jpg", "m01-0-1-0.jpg", "m02-1-1-1.jpg", "m01-1-1-1.jpg"))
           + _pruefe(f"(SELECT stand = 'in_arbeit' FROM marketing.video_motive WHERE id = {m1})", "geaendert")
           + f"UPDATE marketing.video_motive SET fehler = 'alt', erledigt = true WHERE id = {m1};\n"   # Testaufbau
           + _pruefe(f"marketing.video_motiv_fertig({m1}, 'm01-0-1-1.jpg')", "fertig")
           + _ist(f"SELECT jsonb_build_array(stand, datei, fehler, vergeben_bis, erledigt, versuche) "
                  f"FROM marketing.video_motive WHERE id = {m1}",
                  ["fertig", "m01-0-1-1.jpg", None, None, False, 1])
           + _pruefe(f"NOT marketing.video_motiv_fertig({m1}, 'm01-0-1-1.jpg')", "zweimal fertig")
           + _pruefe(f"NOT marketing.video_motiv_fehler({m1}, 'kaputt')", "fehler nach fertig")
           + _vergeben(a, 2, 1)
           + _pruefe(f"marketing.video_motiv_fehler({m2}, '   ')", "fehler leer")
           + _ist(f"SELECT jsonb_build_array(stand, fehler, vergeben_bis, erledigt, datei) "
                  f"FROM marketing.video_motive WHERE id = {m2}", ["gescheitert", NICHT_GELUNGEN, None, False, None])
           + f"UPDATE marketing.video_motive SET stand = 'in_arbeit' WHERE id = {m2};\n"            # Testaufbau
           + _pruefe(f"marketing.video_motiv_fehler({m2}, repeat('z', 400))", "fehler lang")
           + _ist(f"SELECT to_jsonb(fehler) FROM marketing.video_motive WHERE id = {m2}", "z" * 300)
           + _pruefe(f"marketing.video_motiv_fehler({m2}, NULL) IS FALSE", "fehler zweimal"), "fertig_fehler")


@_OHNE_PG
def test_fertig_nach_neuer_vergabe_nimmt_den_alten_namen_nicht(pg):
    """Ein veralteter Halter (Versuch 1, Leihe abgelaufen) meldet fertig, nachdem das Motiv als Versuch 2 neu
    hinausging: abgelehnt, die Zeile bleibt in Arbeit. Nur der Name von Versuch 2 nimmt sie an (Abschnitt zweistellig).
    """
    a = _r("r")
    m = _m(a, 12, 3)
    zeile = f"SELECT jsonb_build_array(stand, versuche, datei) FROM marketing.video_motive WHERE id = {m}"
    _probe(pg, reel120("r") + _ist(f"to_jsonb({_anlegen(a, [{'abschnitt': 12, 'bild': 3, 'motiv': 'Ofenlicht'}])})", 1)
           + _ist(f"{_naechster()}->'versuch'", 1)
           + f"UPDATE marketing.video_motive SET vergeben_bis = now() - interval '1 s' WHERE auftrag = {a};\n"
           + _ist(f"{_naechster()}->'versuch'", 2)
           + _pruefe(f"NOT marketing.video_motiv_fertig({m}, '{_name(12, 3, 1, 1)}')", "alter Versuch angenommen")
           + _ist(zeile, ["in_arbeit", 2, None])
           + _pruefe(f"marketing.video_motiv_fertig({m}, '{_name(12, 3, 1, 2)}')", "neuer Versuch abgelehnt")
           + _ist(zeile, ["fertig", 2, "m12-3-1-2.jpg"]), "neue_vergabe")


@_OHNE_PG
def test_abschliessen_setzt_offene_auf_gescheitert(pg):
    a = _r("r")
    drei = [*ZWEI, {"abschnitt": 3, "bild": 0, "motiv": "Die Kruste knackt"}]
    _probe(pg, reel120("r") + _ist(f"to_jsonb({_anlegen(a, drei)})", 3)
           + _fertig(a, 1, 0) + _vergeben(a, 2, 1)
           + _ist(f"to_jsonb(marketing.video_motive_abschliessen({a}))", 2)
           + _ist(_felder(a, "abschnitt", "stand", "fehler", "vergeben_bis", "datei"),
                  [[1, "fertig", None, None, "m01-0-1-1.jpg"], [2, "gescheitert", ZEIT_UM, None, None],
                   [3, "gescheitert", ZEIT_UM, None, None]])
           + _ist(f"to_jsonb(marketing.video_motive_abschliessen({a}))", 0)
           + _ist(f"to_jsonb(marketing.video_motive_abschliessen(gen_random_uuid()))", None)
           + _ist(f"to_jsonb({_setzen(a)})", 2)
           + f"UPDATE marketing.video_motive SET stand = 'offen' WHERE auftrag = {a} AND abschnitt = 3;\n"
           + _merken(a)
           # nach der Gliederung: eine Zahl (nur neu bestellte Bilder enden noch), die erste Fassung bleibt offen
           + _ist(f"to_jsonb(marketing.video_motive_abschliessen({a}))", 0) + _unveraendert(a), "abschliessen")


# --- Frist fuer ein neu bestelltes Bild ("Bild neu", Fassung ab 2) ---------------------------------------------------
# video_motive_abschliessen beendet nach der Gliederung offene Motive ab Fassung 2, deren letzte Aenderung (geaendert,
# gesetzt von video_motiv_neu) mehr als 14 Minuten zurueckliegt (10 + 4 x 1 wie die erste Frist).

ZEIT_UM_BILD = "Die Zeit für das Bild ist abgelaufen."


def _neu_bestellt(name: str) -> str:
    """kurz120(name), Motiv (1, 0) fertig und gesehen, dann "Bild neu": Fassung 2, offen."""
    a = _r(name)
    return (kurz120(name) + _fertig(a, 1, 0)
            + f"UPDATE marketing.video_motive SET erledigt = true WHERE id = {_m(a, 1, 0)};\n"        # Testaufbau
            + _pruefe(_neu(a), "Bild neu abgelehnt")
            + _ist(f"SELECT jsonb_build_array(stand, fassung) FROM marketing.video_motive WHERE id = {_m(a, 1, 0)}",
                   ["offen", 2]))


def _vor(a: str, dauer: str, abschnitt: int = 1, bild: int = 0) -> str:
    """Die letzte Aenderung des Motivs liegt `dauer` zurueck (Testaufbau)."""
    return (f"UPDATE marketing.video_motive SET geaendert = now() - interval '{dauer}' "
            f"WHERE id = {_m(a, abschnitt, bild)};\n")


def _abschliessen(a: str, n: object) -> str:
    return _ist(f"to_jsonb(marketing.video_motive_abschliessen({a}))", n)


def test_satz_fuer_ein_neu_bestelltes_bild():
    assert f"'{ZEIT_UM_BILD}'" in _sql()
    assert "interval '14 minutes'" in _ohne_kommentare(_definition(_sql(), "video_motive_abschliessen"))


@_OHNE_PG
def test_abschliessen_neu_bestelltes_bild_erst_nach_14_minuten(pg):
    a = _r("r")
    zeile = (f"SELECT jsonb_build_array(stand, fassung, fehler, vergeben_bis, erledigt, datei) "
             f"FROM marketing.video_motive WHERE id = {_m(a, 1, 0)}")
    _probe(pg, _neu_bestellt("r")
           + _abschliessen(a, 0) + _ist(zeile, ["offen", 2, None, None, False, None])
           + _vor(a, "14 minutes") + _merken(a)
           + _abschliessen(a, 0) + _unveraendert(a)                                  # genau 14 Minuten: noch nicht
           + _vor(a, "14 minutes 1 second")
           + _abschliessen(a, 1) + _ist(zeile, ["gescheitert", 2, ZEIT_UM_BILD, None, False, None])
           + _pruefe(f"(SELECT geaendert = now() FROM marketing.video_motive WHERE id = {_m(a, 1, 0)})", "geaendert")
           + _abschliessen(a, 0)
           # das andere Motiv des Auftrags (erste Fassung, offen) bleibt, wie es ist
           + _ist(_felder(a, "abschnitt", "stand", "fassung"), [[1, "gescheitert", 2], [2, "offen", 1]])
           # danach geht "Bild neu" wieder (aus gescheitert): Fassung 3, offen
           + _pruefe(_neu(a), "Bild neu nach Ablauf abgelehnt")
           + _ist(f"SELECT jsonb_build_array(stand, fassung) FROM marketing.video_motive WHERE id = {_m(a, 1, 0)}",
                  ["offen", 3]), "neu_frist")


@_OHNE_PG
def test_abschliessen_laesst_erste_fassung_nach_der_gliederung(pg):
    a = _r("r")
    _probe(pg, kurz120("r") + _vor(a, "2 hours", 2, 1) + _vor(a, "2 hours", 1, 0) + _merken(a)
           + _abschliessen(a, 0) + _unveraendert(a), "erste_fassung")


@_OHNE_PG
def test_abschliessen_laesst_neu_bestelltes_in_arbeit(pg):
    """In Arbeit gilt die Leihe (video_motiv_naechster), nicht diese Frist."""
    a = _r("r")
    _probe(pg, _neu_bestellt("r") + _vergeben(a, 1, 0) + _vor(a, "2 hours") + _merken(a)
           + _abschliessen(a, 0) + _unveraendert(a), "in_arbeit")


@_OHNE_PG
def test_abschliessen_nur_der_eigene_auftrag(pg):
    a, b = _r("r"), _r("s")
    _probe(pg, _neu_bestellt("r") + kurz120("s")
           + f"UPDATE marketing.video_motive SET fassung = 2 WHERE id = {_m(b, 1, 0)};\n"            # Testaufbau
           + _vor(a, "15 minutes") + _vor(b, "15 minutes")
           + _merken(b, "vor_s")
           + _abschliessen(a, 1)
           + _ist(f"SELECT to_jsonb(stand) FROM marketing.video_motive WHERE id = {_m(a, 1, 0)}", "gescheitert")
           + _unveraendert(b, "vor_s")
           + _abschliessen(b, 1), "andere")


@_OHNE_PG
def test_abschliessen_in_der_gliederung_zaehlt_beide_arten(pg):
    """Steht die Gliederung (wieder) auf geplant, enden alle offenen und vergebenen wie bisher; die Zahl ist eine."""
    a = _r("r")
    _probe(pg, _neu_bestellt("r") + _vor(a, "15 minutes")
           + f"UPDATE marketing.video_werke SET gliederung_stand = 'geplant' WHERE auftrag = {a};\n"   # Testaufbau
           + _abschliessen(a, 2)
           + _ist(_felder(a, "abschnitt", "stand", "fehler"),
                  [[1, "gescheitert", ZEIT_UM], [2, "gescheitert", ZEIT_UM]]), "geplant")


@_OHNE_PG
def test_erledigt_nur_fertig_oder_gescheitert_des_auftrags(pg):
    a, b = _r("r"), _r("s")
    drei = [*ZWEI, {"abschnitt": 3, "bild": 0, "motiv": "Die Kruste knackt"}]
    _probe(pg, reel120("r") + reel120("s") + _ist(f"to_jsonb({_anlegen(a, drei)})", 3)
           + _ist(f"to_jsonb({_anlegen(b, ZWEI)})", 2)
           + f"UPDATE marketing.video_motive SET stand = 'fertig' WHERE auftrag = {b};\n"            # Testaufbau
           + _fertig(a, 1, 0) + _vergeben(a, 2, 1)
           + _pruefe(f"marketing.video_motiv_fehler({_m(a, 2, 1)}, 'kaputt')", "fehler")
           + _ist(f"to_jsonb(marketing.video_motive_erledigt({a}, ARRAY[{_m(a, 1, 0)}, {_m(a, 2, 1)}, "
                  f"{_m(a, 3, 0)}, {_m(b, 1, 0)}]))", 2)
           + _ist(_felder(a, "erledigt"), [[True], [True], [False]])
           + _ist(_felder(b, "erledigt"), [[False], [False]])
           + _ist(f"to_jsonb(marketing.video_motive_erledigt({a}, ARRAY[{_m(a, 1, 0)}]))", 0)
           + _ist(f"to_jsonb(marketing.video_motive_erledigt({a}, NULL))", 0), "erledigt")


# --- Bild einsetzen --------------------------------------------------------------------------------------------------

@_OHNE_PG
def test_einsetzen_vor_dem_sprechen_nur_bild(pg):
    a = _r("r")
    s1 = _szene(a, 1)
    _probe(pg, kurz120("r") + _fertig(a, 1, 0)
           + _ist(f"SELECT to_jsonb(stand) FROM marketing.video_szenen WHERE id = {s1}", "text_ok")
           + f"CREATE TEMP TABLE s0 AS SELECT to_jsonb(s) AS x FROM marketing.video_szenen s WHERE id = {s1};\n"
           + f"CREATE TEMP TABLE w0 AS SELECT jsonb_build_array((SELECT to_jsonb(w) FROM marketing.video_werke w "
             f"WHERE auftrag = {a}), (SELECT to_jsonb(x) FROM auftrag.auftraege x WHERE id = {a})) AS x;\n"
           # das offene Motiv (2, 1) steht mit in der Liste: es bleibt unerledigt
           + _pruefe(_einsetzen(s1, f"ARRAY[{_m(a, 1, 0)}, {_m(a, 2, 1)}]"), "eingesetzt")
           + _pruefe(f"(SELECT (SELECT x FROM s0) || jsonb_build_object('bild', {_q(json.dumps(BILD_NEU))}::jsonb, "
                     f"'geaendert', to_jsonb(now())) = to_jsonb(s) FROM marketing.video_szenen s WHERE id = {s1})",
                     "Szene anders als nur das Bild")
           + _ist(f"SELECT jsonb_build_array(stand, ton_aus_variante) FROM marketing.video_szenen WHERE id = {s1}",
                  ["text_ok", None])
           + _pruefe(f"(SELECT x FROM w0) = jsonb_build_array((SELECT to_jsonb(w) FROM marketing.video_werke w "
                     f"WHERE auftrag = {a}), (SELECT to_jsonb(x) FROM auftrag.auftraege x WHERE id = {a}))",
                     "Werk oder Auftrag geaendert")
           + _ist(_felder(a, "abschnitt", "stand", "erledigt"), [[1, "fertig", True], [2, "offen", False]]),
           "vor_sprechen")


@_OHNE_PG
@pytest.mark.parametrize("stand", ["geplant", "text_wartet"])
def test_einsetzen_geplant_und_text_wartet_nur_bild(pg, stand):
    a = _r("r")
    s1 = _szene(a, 1)
    _probe(pg, kurz120("r")
           + f"UPDATE marketing.video_szenen SET stand = '{stand}' WHERE id = {s1};\n"               # Testaufbau
           + _pruefe(_einsetzen(s1, "ARRAY[]::uuid[]"), "eingesetzt")
           + _ist(f"SELECT jsonb_build_array(stand, bild, ton_aus_variante) FROM marketing.video_szenen "
                  f"WHERE id = {s1}", [stand, BILD_NEU, None]), stand)


def _fertig_oeffnen(a: str) -> str:
    """Szene 1 fertig mit Variante 2, Layout-Versatz 0 und Clip; Auftrag auf erzeugt (Testaufbau)."""
    return (f"UPDATE marketing.video_szenen SET stand = 'fertig', variante = 2, layout_versatz = 0, "
            f"clip_datei = 'probe.mp4', dauer_s = 5, fehler = 'alt', aufgegeben = 'alt' WHERE id = {_szene(a, 1)};\n"
            + _pruefe(f"auftrag.stand_setzen({a}, 'werkbank', 'erzeugt')", "erzeugt"))


@_OHNE_PG
def test_einsetzen_fertig_oeffnet_wie_ton_neu(pg):
    a = _r("r")
    s1 = _szene(a, 1)
    # ohne Bild und Herkunft des Tons; Fassungen fehlen, denn nur das neue Bild ergibt eine
    vergleich = (f"jsonb_build_array((SELECT to_jsonb(s) - 'bild' - 'ton_aus_variante' FROM marketing.video_szenen s "
                 f"WHERE id = {s1}), (SELECT to_jsonb(w) FROM marketing.video_werke w WHERE auftrag = {a}), "
                 f"(SELECT jsonb_agg(to_jsonb(s) ORDER BY nr) FROM marketing.video_szenen s WHERE auftrag = {a} "
                 f"AND nr <> 1), (SELECT to_jsonb(x) FROM auftrag.auftraege x WHERE id = {a}))")
    ton_neu = ("CREATE TEMP TABLE ton120 (x jsonb);\n"
               "DO $$ DECLARE v jsonb; BEGIN\n  BEGIN\n"
               f"    IF NOT marketing.video_szene_ton_neu({s1}) THEN RAISE EXCEPTION 'ton_neu false'; END IF;\n"
               f"    v := {vergleich};\n"
               "    RAISE EXCEPTION 'zurueck120';\n"
               "  EXCEPTION WHEN raise_exception THEN\n    IF SQLERRM <> 'zurueck120' THEN RAISE; END IF;\n  END;\n"
               "  INSERT INTO ton120 VALUES (v);\nEND $$;\n")
    _probe(pg, kurz120("r") + _fertig(a, 1, 0) + _fertig_oeffnen(a) + ton_neu
           + _pruefe(f"(SELECT stand = 'fertig' FROM marketing.video_szenen WHERE id = {s1})", "nicht zurueck")
           + _pruefe(_einsetzen(s1, f"ARRAY[{_m(a, 1, 0)}]"), "eingesetzt")
           + _ist(f"SELECT jsonb_build_array(stand, variante, ton_aus_variante, layout_versatz, clip_datei, dauer_s, "
                  f"fehler, aufgegeben, bild) FROM marketing.video_szenen WHERE id = {s1}",
                  ["text_ok", 3, 2, -1, None, None, None, None, BILD_NEU])
           + _ist(f"SELECT jsonb_build_array(video_veraltet, video_fehler) FROM marketing.video_werke "
                  f"WHERE auftrag = {a}", [True, None])
           + _ist(f"SELECT to_jsonb(stand) FROM auftrag.auftraege WHERE id = {a}", "werkbank")
           + _pruefe(f"(SELECT x FROM ton120) = {vergleich}", "anders als Ton neu")
           + _ist(_felder(a, "abschnitt", "erledigt"), [[1, True], [2, False]])
           # der Werkbank-Arbeiter bekommt die Szene mit der Herkunft des Tons (to_jsonb(s), keine Funktion ersetzt)
           + _ist(f"SELECT jsonb_build_array(n->'nr', n->'stand', n->'variante', n->'layout_versatz', "
                  f"n->'ton_aus_variante') FROM (SELECT marketing.video_szene_nehmen({a}, interval '10 min') AS n) x",
                  [1, "wird_erzeugt", 3, -1, 2]),
           "fertig_oeffnen")


@_OHNE_PG
def test_einsetzen_fertig_aus_werkbank_bleibt_werkbank(pg):
    a = _r("r")
    s1 = _szene(a, 1)
    _probe(pg, kurz120("r")
           + f"UPDATE marketing.video_szenen SET stand = 'fertig' WHERE id = {s1};\n"               # Testaufbau
           + f"CREATE TEMP TABLE v0 AS SELECT cardinality(verlauf) AS n FROM auftrag.auftraege WHERE id = {a};\n"
           + _pruefe(_einsetzen(s1, "NULL"), "eingesetzt")
           + _pruefe(f"(SELECT stand = 'werkbank' AND cardinality(verlauf) = (SELECT n FROM v0) "
                     f"FROM auftrag.auftraege WHERE id = {a})", "Stand gesetzt")
           + _ist(f"SELECT jsonb_build_array(stand, variante, ton_aus_variante) FROM marketing.video_szenen "
                  f"WHERE id = {s1}", ["text_ok", 1, 0]), "fertig_werkbank")


def _herkunft(s: str) -> str:
    return f"SELECT jsonb_build_array(variante, ton_aus_variante) FROM marketing.video_szenen WHERE id = {s}"


def _eingesetzt_aus_fertig(a: str, s1: str) -> str:
    """Szene 1 fertig mit Variante 2, dann das Bild eingesetzt: Variante 3, Ton aus Variante 2."""
    return (_fertig(a, 1, 0) + _fertig_oeffnen(a)
            + _pruefe(_einsetzen(s1, f"ARRAY[{_m(a, 1, 0)}]"), "eingesetzt") + _ist(_herkunft(s1), [3, 2]))


@_OHNE_PG
def test_herkunft_verfaellt_bei_neuem_text(pg):
    """Nach dem Einsetzen ein Wunsch und ein neuer Text (Fassung + 1, Variante bleibt): der behaltene Ton passt nicht
    mehr zum Text, die Herkunft wird NULL."""
    a = _r("r")
    s1 = _szene(a, 1)
    _probe(pg, kurz120("r") + _eingesetzt_aus_fertig(a, s1)
           + _pruefe(f"marketing.video_szene_neu_mit_wunsch({s1}, 'Kuerzer, bitte')", "Wunsch abgelehnt")
           + _pruefe(f"marketing.video_szene_text_setzen({s1}, "
                     f"'{{\"sprechtext\":\"Ganz neuer Text\",\"bildart\":\"slide\"}}') IS NOT NULL", "Text abgelehnt")
           + _ist(_herkunft(s1), [3, None]), "herkunft_text")


@_OHNE_PG
def test_herkunft_verfaellt_bei_ton_neu(pg):
    """Nach dem Einsetzen und Rendern "Ton neu" (115): neue Variante ohne Herkunft, also neuer Ton."""
    a = _r("r")
    s1 = _szene(a, 1)
    _probe(pg, kurz120("r") + _eingesetzt_aus_fertig(a, s1)
           + f"UPDATE marketing.video_szenen SET stand = 'fertig', clip_datei = 'neu.mp4' WHERE id = {s1};\n"
           + _ist(_herkunft(s1), [3, 2])
           + _pruefe(f"marketing.video_szene_ton_neu({s1})", "Ton neu abgelehnt")
           + _ist(_herkunft(s1), [4, None]), "herkunft_ton_neu")


@_OHNE_PG
def test_herkunft_bleibt_ohne_neuen_text_und_beim_zweiten_bild(pg):
    """Aenderungen ohne neuen Text und ohne neue Variante lassen die Herkunft stehen; ein zweites Bild direkt danach
    (Szene wieder fertig) setzt die neue Herkunft, und die bleibt."""
    a = _r("r")
    s1 = _szene(a, 1)
    _probe(pg, kurz120("r") + _eingesetzt_aus_fertig(a, s1)
           + _ist(f"SELECT jsonb_build_array(n->'nr', n->'variante', n->'ton_aus_variante') "
                  f"FROM (SELECT marketing.video_szene_nehmen({a}, interval '10 min') AS n) x", [1, 3, 2])
           + f"UPDATE marketing.video_szenen SET stand = 'fertig', clip_datei = 'neu.mp4', dauer_s = 4, "
             f"sprechtext = sprechtext, fassung = fassung, variante = variante, bild = '{{}}' WHERE id = {s1};\n"
           + _ist(_herkunft(s1), [3, 2])
           + _pruefe(_einsetzen(s1, "ARRAY[]::uuid[]"), "zweites Bild abgelehnt")
           + _ist(_herkunft(s1), [4, 3]), "herkunft_bleibt")


def _einsetzen_fall(fall: str) -> tuple[str, str]:
    """-> (Aufbau, Aufruf) fuer einen Fall, der false ergibt. Der Auftrag heisst r."""
    a = _r("r")
    s1, ids = _szene(a, 1), f"ARRAY[{_m(a, 1, 0)}]"
    kurz = kurz120("r") + _fertig(a, 1, 0)
    if fall in ("wird_erzeugt", "clip_wartet"):
        return (kurz + f"UPDATE marketing.video_szenen SET stand = '{fall}' WHERE id = {s1};\n"), _einsetzen(s1, ids)
    if fall == "erzeugt_aber_gesendet":
        return (kurz + _fertig_oeffnen(a) + f"UPDATE auftrag.auftraege SET ergebnis = ergebnis || "
                f"'{{\"gesendet\": true}}' WHERE id = {a};\n"), _einsetzen(s1, ids)
    if fall == "auftrag_fertig":
        return (kurz + _fertig_oeffnen(a) + f"UPDATE auftrag.auftraege SET stand = 'fertig' WHERE id = {a};\n"
                ), _einsetzen(s1, ids)
    if fall == "bild_kein_objekt":
        return kurz, _einsetzen(s1, ids, BILD_NEU["schritte"])
    if fall == "fremde_zeile":
        return (kurz + reel120("s") + _ist(f"to_jsonb({_anlegen(_r('s'), ZWEI)})", 2)), _einsetzen(
            s1, f"ARRAY[{_m(a, 1, 0)}, {_m(_r('s'), 1, 0)}]")
    if fall == "unbekannte_zeile":
        return kurz, _einsetzen(s1, f"ARRAY[{_m(a, 1, 0)}, gen_random_uuid()]")
    if fall == "unbekannte_szene":
        return kurz, _einsetzen("gen_random_uuid()", ids)
    if fall == "lange_form":
        return (kurz + _werk("w", "t120e") + f"UPDATE r119 SET a = {_a('w')} WHERE name = 'r';\n"), _einsetzen(
            s1, "ARRAY[]::uuid[]")
    raise AssertionError(fall)


@_OHNE_PG
@pytest.mark.parametrize("fall", ["wird_erzeugt", "clip_wartet", "erzeugt_aber_gesendet", "auftrag_fertig",
                                  "bild_kein_objekt", "fremde_zeile", "unbekannte_zeile", "unbekannte_szene",
                                  "lange_form"])
def test_einsetzen_abgelehnt_aendert_nichts(pg, fall):
    """Ergebnis false; Werk, Szenen, Vorschlaege, Fassungen, Auftrag und Motive wie vorher (to_jsonb vor/nach)."""
    aufbau, aufruf = _einsetzen_fall(fall)
    a = _r("r")
    _probe(pg, aufbau + _merken(a) + _pruefe(f"{aufruf} IS FALSE", "nicht false") + _unveraendert(a), fall)


# --- Bild neu --------------------------------------------------------------------------------------------------------

def _neu(a: str, abschnitt: int = 1, bild: int = 0) -> str:
    return f"marketing.video_motiv_neu({a}, {abschnitt}, {bild})"


@_OHNE_PG
def test_bild_neu_nur_nach_fertig_oder_gescheitert_und_nie_gesendet(pg):
    a = _r("r")
    _probe(pg, kurz120("r")
           + _pruefe(f"{_neu(a)} IS FALSE", "offen neu")
           + _fertig(a, 1, 0)
           + f"UPDATE marketing.video_motive SET erledigt = true WHERE auftrag = {a};\n"             # Testaufbau
           + _pruefe(_neu(a), "fertig nicht neu")
           + _ist(f"SELECT jsonb_build_array(stand, fassung, versuche, vergeben_bis, datei, fehler, erledigt) "
                  f"FROM marketing.video_motive WHERE id = {_m(a, 1, 0)}", ["offen", 2, 0, None, None, None, False])
           + _ist(f"SELECT to_jsonb(stand) FROM auftrag.auftraege WHERE id = {a}", "werkbank")
           + _ist(f"{_naechster()} - 'id' - 'auftrag' - 'motiv'", {"abschnitt": 1, "bild": 0, "fassung": 2,
                                                                    "versuch": 1})
           # der Name der alten Fassung nimmt das neue Bild nicht an
           + _pruefe(f"NOT marketing.video_motiv_fertig({_m(a, 1, 0)}, '{_name(1, 0, 1, 1)}')", "alte Fassung")
           + _ist(f"SELECT jsonb_build_array(stand, datei) FROM marketing.video_motive WHERE id = {_m(a, 1, 0)}",
                  ["in_arbeit", None])
           + _pruefe(f"marketing.video_motiv_fehler({_m(a, 1, 0)}, NULL)", "fehler")
           + _pruefe(f"auftrag.stand_setzen({a}, 'werkbank', 'erzeugt')", "erzeugt")
           + _pruefe(_neu(a), "gescheitert nicht neu")
           + _ist(f"SELECT jsonb_build_array(stand, fassung) FROM marketing.video_motive WHERE id = {_m(a, 1, 0)}",
                  ["offen", 3])
           + _ist(f"SELECT jsonb_build_array(stand, ergebnis->'werkbank'->'szenen') FROM auftrag.auftraege "
                  f"WHERE id = {a}", ["werkbank", 2]), "neu")


def _neu_fall(fall: str) -> str:
    """Aufbau fuer einen Fall, in dem video_motiv_neu(r, 1, 0) false ergibt."""
    a = _r("r")
    kurz = kurz120("r") + _fertig(a, 1, 0)
    return {
        "gesendet": kurz + (f"UPDATE auftrag.auftraege SET ergebnis = ergebnis || '{{\"gesendet\": true}}' "
                            f"WHERE id = {a};\n"),
        "auftrag_fertig": kurz + f"UPDATE auftrag.auftraege SET stand = 'fertig' WHERE id = {a};\n",
        "auftrag_in_arbeit": kurz + f"UPDATE auftrag.auftraege SET stand = 'in_arbeit' WHERE id = {a};\n",
        "gliederung_geplant": kurz + f"UPDATE marketing.video_werke SET gliederung_stand = 'geplant' "
                                     f"WHERE auftrag = {a};\n",
        "in_arbeit": kurz120("r") + _vergeben(a, 1, 0),
        "zeile_fehlt": kurz + f"DELETE FROM marketing.video_motive WHERE id = {_m(a, 1, 0)};\n",
        "noch_kein_reel": (reel120("r") + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2) + _fertig(a, 1, 0)
                           + f"UPDATE auftrag.auftraege SET stand = 'werkbank' WHERE id = {a};\n"),
    }[fall]


@_OHNE_PG
@pytest.mark.parametrize("fall", ["gesendet", "auftrag_fertig", "auftrag_in_arbeit", "gliederung_geplant",
                                  "in_arbeit", "zeile_fehlt", "noch_kein_reel"])
def test_bild_neu_abgelehnt_aendert_nichts(pg, fall):
    a = _r("r")
    _probe(pg, _neu_fall(fall) + _merken(a) + _pruefe(f"{_neu(a)} IS FALSE", "nicht false") + _unveraendert(a), fall)


# --- Marke loeschen, lange Form, Rechte ------------------------------------------------------------------------------

@_OHNE_PG
def test_marke_loeschen_nimmt_motive_mit(pg):
    """pult_mandant_loeschen loescht die Werke im replica-Modus (ohne Fremdschluessel-Trigger): die Bildauftraege gehen
    trotzdem mit, ueber den Trigger, der immer feuert. Die Motive einer anderen Marke bleiben."""
    def auftrag(name: str, marke: str) -> str:
        a = _r(name)
        return (f"INSERT INTO r119 SELECT '{name}', auftrag.anlegen('sales', 'marketing', 't120{name}', '{marke}', "
                "'video', '{\"kurzvideo\":{\"version\":2}}');\n"
                f"UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' "
                f"WHERE id = {a};\n" + _pruefe(f"marketing.video_werk_beginnen({a}) IS NOT NULL", "kein Werk")
                + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2)
                + f"UPDATE auftrag.auftraege SET stand = 'werkbank', vergeben_bis = NULL WHERE id = {a};\n")
    _probe(pg, auftrag("b1", "markeb") + auftrag("b2", "markeb") + auftrag("v", "vibemind")
           + f"UPDATE marketing.video_motive SET stand = 'fertig', datei = 'm01-0-1-1.jpg' "             # Testaufbau
             f"WHERE auftrag = {_r('b1')} AND abschnitt = 1;\n"
           + "CREATE TEMP TABLE l120 AS SELECT marketing.pult_mandant_loeschen('markeb', 'markeb', 'Betreiber') AS r;\n"
           + _pruefe("(SELECT r->>'mandant' FROM l120) = 'markeb'", "nicht geloescht")
           + _pruefe("NOT EXISTS (SELECT 1 FROM marketing.video_werke WHERE mandant = 'markeb')", "Werk da")
           + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_motive WHERE auftrag IN ({_r('b1')}, {_r('b2')}))",
                     "Motive der Marke da")
           + _ist(f"SELECT to_jsonb(count(*)) FROM marketing.video_motive WHERE auftrag = {_r('v')}", 2)
           + _pruefe("current_setting('session_replication_role') = 'origin'", "replica bleibt"), "marke")


@_OHNE_PG
def test_ohne_den_trigger_blieben_die_motive_der_marke(pg):
    """Warum 120 den Trigger braucht: im selben Lauf abgeschaltet, laesst pult_mandant_loeschen die Bildauftraege als
    Waisen stehen (ON DELETE CASCADE feuert im replica-Modus nicht)."""
    a = _r("b")
    _probe(pg, f"INSERT INTO r119 SELECT 'b', auftrag.anlegen('sales', 'marketing', 't120b', 'markeb', 'video', "
               "'{\"kurzvideo\":{\"version\":2}}');\n"
               f"UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' "
               f"WHERE id = {a};\nSELECT marketing.video_werk_beginnen({a});\n"
           + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2)
           + f"UPDATE auftrag.auftraege SET stand = 'werkbank', vergeben_bis = NULL WHERE id = {a};\n"
           + f"ALTER TABLE marketing.video_werke DISABLE TRIGGER {TRIGGER};\n"
           + "SELECT marketing.pult_mandant_loeschen('markeb', 'markeb', 'Betreiber');\n"
           + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_werke WHERE auftrag = {a})", "Werk da")
           + _ist(f"SELECT to_jsonb(count(*)) FROM marketing.video_motive WHERE auftrag = {a}", 2), "waisen")


@_OHNE_PG
def test_werk_loeschen_ohne_replica_nimmt_motive_mit(pg):
    a = _r("r")
    _probe(pg, reel120("r") + _ist(f"to_jsonb({_anlegen(a, ZWEI)})", 2)
           + f"DELETE FROM marketing.video_werke WHERE auftrag = {a};\n"
           + _ist(f"SELECT to_jsonb(count(*)) FROM marketing.video_motive WHERE auftrag = {a}", 0), "kaskade")


@_OHNE_PG
def test_lange_form_unberuehrt(pg):
    w = _a("w")
    s1 = f"(SELECT id FROM marketing.video_szenen WHERE auftrag = {w} AND nr = 1)"
    _probe(pg, _werk("w", "t120")
           + _ist(f"SELECT jsonb_agg(to_jsonb(s)->'ton_aus_variante' ORDER BY nr) FROM marketing.video_szenen s "
                  f"WHERE auftrag = {w}", [None, None])
           + f"CREATE TEMP TABLE s0 AS SELECT to_jsonb(s) AS x FROM marketing.video_szenen s WHERE id = {s1};\n"
           + _pruefe(f"marketing.video_szene_ton_neu({s1})", "Ton neu")
           + _pruefe(f"(SELECT (SELECT x FROM s0) || jsonb_build_object('stand', 'text_ok', "
                     f"'variante', (x->>'variante')::int + 1, 'layout_versatz', (x->>'layout_versatz')::int - 1, "
                     f"'clip_datei', null, 'dauer_s', null, 'geaendert', to_jsonb(now())) FROM s0) = "
                     f"(SELECT to_jsonb(s) FROM marketing.video_szenen s WHERE id = {s1})", "Ton neu anders")
           + _ist(f"SELECT jsonb_agg(to_jsonb(s)->'ton_aus_variante' ORDER BY nr) FROM marketing.video_szenen s "
                  f"WHERE auftrag = {w}", [None, None])
           + _ist(f"to_jsonb({_anlegen(w, ZWEI)})", None)
           + _pruefe(f"marketing.video_motiv_neu({w}, 1, 0) IS FALSE", "neu")
           + _ist(f"marketing.video_motive({w})", {"motive": [], "frist_abgelaufen": False, "vergeben": False}),
           "lang")


@_OHNE_PG
def test_fremde_rollen_duerfen_nicht(pg):
    teile = [f"NOT has_function_privilege('{r}', '{sig}', 'EXECUTE')"
             for sig in [*NEU.values(), *MIT_WERK.values(), *HERKUNFT.values()] for r in ROLLEN]
    teile += [f"NOT has_table_privilege('{r}', 'marketing.video_motive', 'SELECT')" for r in ROLLEN]
    _lauf(pg, _pruefe(" AND ".join(teile), "Rechte zu weit"), "rechte")


# --- Zwei Bild-Arbeiter zugleich (schreibt fest, raeumt auf) ---------------------------------------------------------

_WL = "(SELECT a FROM wl120)"


@_OHNE_PG
def test_zwei_arbeiter_zugleich_nur_einer_bekommt_ein_motiv(pg):
    """Arbeiter A haelt seine Transaktion nach dem Vergeben offen; B ruft zugleich. Ohne die Sperre saehe B die Leihe
    von A nicht und naehme das zweite Motiv (SKIP LOCKED). Mit ihr wartet B, sieht dann die Leihe und bekommt NULL."""
    pg.ausfuehren(
        "CREATE TABLE wl120 AS SELECT auftrag.anlegen('sales', 'marketing', 't120wl', 'probe', 'video', "
        "'{\"kurzvideo\":{\"version\":2}}') AS a;\n"
        f"UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = {_WL};\n"
        f"SELECT marketing.video_werk_beginnen({_WL});\n"
        f"SELECT {_anlegen(_WL, ZWEI)};\n")
    try:
        a = _Sitzung(pg, f"BEGIN;\nSELECT 'erst=' || ({_naechster()}->>'abschnitt');\nSELECT pg_sleep(2);\nCOMMIT;\n")
        try:
            _warte_bis(pg, a, 1, "query LIKE 'SELECT pg_sleep(%'")
            dann = pg.ausfuehren(f"SELECT 'dann=' || coalesce({_naechster()}::text, 'NULL');\n"
                                 "SELECT 'vergeben=' || count(*) FROM marketing.video_motive "
                                 f"WHERE auftrag = {_WL} AND stand = 'in_arbeit';\n")
        finally:
            a.join(60)
        assert "erst=1" in a.aus, a.aus
        assert "dann=NULL" in dann and "vergeben=1" in dann, dann
    finally:
        pg.ausfuehren(f"DELETE FROM marketing.video_motive WHERE auftrag = {_WL};\n"
                      f"DELETE FROM marketing.video_werke WHERE auftrag = {_WL};\n"
                      f"DELETE FROM auftrag.auftraege WHERE id = {_WL};\nDROP TABLE wl120;\n")
