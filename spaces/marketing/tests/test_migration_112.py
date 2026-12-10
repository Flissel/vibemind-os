"""Migration 112 (Werkbank im Selbstlauf) und ihre Verifikation.

Teil A: Weg 'selbst' in video_entscheiden, video_selbst_entscheiden, das Rohvideo bleibt in Marketing
(video_fertig_setzen ohne Standwechsel, video_an_sales), Rueckweg von Sales (sales_stand_setzen erzeugt->werkbank),
Higgsfield aus (video_hf_abschalten), neue Spalten fuer Teil B. Teil B haengt seine Tests unten an.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau, 096, 098 bis 102, 106, 112, 112 (zweimal: wiederholbar),
dann verify_112 in einer Transaktion mit ROLLBACK. Jeder Einzeltest laeuft in einer eigenen Transaktion mit ROLLBACK.
Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres

DB = Path(__file__).resolve().parents[1] / "db"
HILFEN = Path(__file__).resolve().parent / "hilfen"
WURZEL = Path(__file__).resolve().parents[3]
M096 = DB / "096_auftragsbuch.sql"
M098 = DB / "098_auftragsbuch_video.sql"
M099 = DB / "099_video_werkbank.sql"
M100 = DB / "100_auftragsbuch_brain.sql"
M101 = DB / "101_auftragsbuch_empfang.sql"
M102 = DB / "102_video_hf_clips.sql"
M106 = DB / "106_video_text_selbst.sql"
M112 = DB / "112_video_selbstlauf.sql"
VERIFY = DB / "verify_112.sql"
UNTERBAU = HILFEN / "unterbau_112.sql"
BASIS = "ebef1a99"

KOPF = "-- RUNBOOK: nach 110 (unabhängig von 111). Idempotent, eine Transaktion. Danach verify_112 (in ROLLBACK)."
REGEL = "-- 096, 098, 099 und 102 nie erneut einspielen ohne danach 112."

# Name -> Signatur (fuer REVOKE). Teil B traegt seine neuen Funktionen hier nach.
NEU = {
    "_video_gesendet": "marketing._video_gesendet(uuid)",
    "video_selbst_entscheiden": "marketing.video_selbst_entscheiden(uuid)",
    "video_an_sales": "marketing.video_an_sales(uuid, int)",
    "video_hf_abschalten": "marketing.video_hf_abschalten(uuid)",
}
# Ersetzte Funktionen behalten ihre Rechte: kein REVOKE, kein GRANT.
ERSETZT = {
    "video_entscheiden": "marketing.video_entscheiden",
    "video_fertig_setzen": "marketing.video_fertig_setzen",
    "_video_werk_json": "marketing._video_werk_json",
    "sales_stand_setzen": "auftrag.sales_stand_setzen",
}


def _sql() -> str:
    return M112.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _einzeilig(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _definition(s: str, voll: str) -> str:
    """Die Definition einer Funktion woertlich, von CREATE bis einschliesslich des schliessenden $$; (mit
    Kommentaren im Rumpf). voll = schema.name."""
    start = s.index(f"CREATE OR REPLACE FUNCTION {voll}(")
    return s[start:s.index("$$;", s.index("AS $$", start) + 5) + 3]


# --- Kopf, Transaktion, Rechte ------------------------------------------------------------------------------------

def test_kopf_und_regel():
    s = _sql()
    assert s.startswith(KOPF + "\n")
    assert s.splitlines()[1] == REGEL


def test_regel_nennt_jede_migration_die_eine_ersetzte_funktion_schreibt():
    """Wer eine der ersetzten Funktionen neu schreibt und danach erneut eingespielt wird, nimmt 112 wieder heraus."""
    schreiben = set()
    for p in DB.glob("[0-9][0-9][0-9]_*.sql"):
        if p.name[:3] >= "112":
            continue
        code = _ohne_kommentare(p.read_text(encoding="utf-8"))
        if any(re.search(rf"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+{re.escape(v)}\(", code) for v in ERSETZT.values()):
            schreiben.add(p.name[:3])
    assert sorted(schreiben) == ["096", "098", "099", "102"]
    assert re.findall(r"\d{3}", REGEL.split("nie erneut")[0]) == sorted(schreiben)


def test_transaktion_und_lock_timeout():
    zeilen = _code_zeilen(_sql())
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_revoke_je_neuer_funktion():
    code = _ohne_kommentare(_sql())
    for sig in NEU.values():
        assert code.count(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;") == 1, sig
    assert len(re.findall(r"^REVOKE ALL ON FUNCTION ", code, flags=re.MULTILINE)) == len(NEU)
    assert not re.search(r"\bGRANT\b", code)
    for voll in ERSETZT.values():
        assert not re.search(rf"(REVOKE|ALTER\s+FUNCTION)[^;]*{re.escape(voll)}\(", code), voll


def test_idempotent():
    code = _ohne_kommentare(_sql())
    assert not re.search(r"CREATE\s+FUNCTION", code)
    assert not re.search(r"ADD\s+COLUMN\s+(?!IF\s+NOT\s+EXISTS)", code)
    assert not re.search(r"\bDROP\b", code)
    for spalte in (r"marketing\.video_werke\s+ADD COLUMN IF NOT EXISTS aufrufe_basis int NOT NULL DEFAULT 0;",
                   r"marketing\.video_werke\s+ADD COLUMN IF NOT EXISTS alte_szenen jsonb NOT NULL DEFAULT '\[\]'",
                   r"marketing\.video_werke\s+ADD COLUMN IF NOT EXISTS variante_ab int NOT NULL DEFAULT 0;",
                   r"marketing\.video_szenen\s+ADD COLUMN IF NOT EXISTS wunsch_entwurf text\s+CONSTRAINT "
                   r"video_szenen_wunsch_entwurf_chk CHECK \(length\(wunsch_entwurf\) <= 2000\);"):
        assert re.search(spalte, code), spalte


def test_kein_video_py_server_py():
    """api/video.py und api/server.py gehoeren cc-messbarkeit: dieser Zweig fasst sie nicht an."""
    try:
        r = subprocess.run(["git", "-C", str(WURZEL), "diff", "--name-only", BASIS], capture_output=True, text=True,
                           timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("git nicht verfuegbar")
    if r.returncode != 0:
        pytest.skip(f"Basis {BASIS} nicht im Repo")
    namen = set(r.stdout.split())
    assert "spaces/marketing/api/video.py" not in namen
    assert "spaces/marketing/api/server.py" not in namen


# --- Rumpf-Waechter: die ersetzten Funktionen sind ihre Vorlage plus genau die Aenderung ---------------------------

def test_video_entscheiden_ist_099_plus_selbst():
    alt = _definition(M099.read_text(encoding="utf-8"), "marketing.video_entscheiden")
    neu = _definition(_sql(), "marketing.video_entscheiden")
    ersetzungen = (
        ("p_weg NOT IN ('rowboat', 'seite')", "p_weg NOT IN ('rowboat', 'seite', 'selbst')"),
        ("INSERT INTO marketing.video_szenen (auftrag, nr, stufe, kurz, bildart, quellen, stand)",
         "INSERT INTO marketing.video_szenen (auftrag, nr, stufe, kurz, bildart, quellen, stand, variante)"),
        ("g.bildart, g.quellen, 'geplant'\n", "g.bildart, g.quellen, 'geplant', v_w.variante_ab\n"),
        ("v_neu := CASE WHEN p_weg = 'rowboat' THEN", "v_neu := CASE WHEN p_weg IN ('rowboat', 'selbst') THEN"),
    )
    erwartet = alt
    for vorher, nachher in ersetzungen:
        assert erwartet.count(vorher) == 1, vorher
        erwartet = erwartet.replace(vorher, nachher)
    assert neu == erwartet


def test_video_fertig_setzen_ist_102_ohne_standwechsel():
    alt = _definition(M102.read_text(encoding="utf-8"), "marketing.video_fertig_setzen")
    neu = _definition(_sql(), "marketing.video_fertig_setzen")
    weg = ("    IF NOT auftrag.stand_setzen(p_auftrag, 'werkbank', 'erzeugt') THEN\n"
           "        RAISE EXCEPTION 'Der Auftrag liess sich nicht auf erzeugt setzen'; END IF;\n")
    assert alt.count(weg) == 1
    assert neu == alt.replace(weg, "")
    assert "stand_setzen" not in neu


def test_werk_json_ist_102_plus_basis_und_gesendet():
    alt = _definition(M102.read_text(encoding="utf-8"), "marketing._video_werk_json")
    neu = _definition(_sql(), "marketing._video_werk_json")
    vorher = "        'hf_uebergaenge', marketing._video_hf_fertige(w.auftrag))\n"
    nachher = ("        'hf_uebergaenge', marketing._video_hf_fertige(w.auftrag),\n"
               "        'aufrufe_basis', w.aufrufe_basis, 'gesendet', marketing._video_gesendet(w.auftrag))\n")
    assert alt.count(vorher) == 1
    assert neu == alt.replace(vorher, nachher)
    assert "alte_szenen" not in neu


def test_sales_stand_setzen_ist_098_plus_rueckweg():
    alt = _definition(M098.read_text(encoding="utf-8"), "auftrag.sales_stand_setzen")
    neu = _definition(_sql(), "auftrag.sales_stand_setzen")
    vorher = "            ('wartet_freigabe', 'erzeugt')))) THEN\n"
    nachher = "            ('wartet_freigabe', 'erzeugt'), ('erzeugt', 'werkbank')))) THEN\n"
    assert alt.count(vorher) == 1
    assert neu == alt.replace(vorher, nachher)


def test_gesendet_liest_fertig_oder_ergebnis():
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing._video_gesendet")))
    assert r.startswith("CREATE OR REPLACE FUNCTION marketing._video_gesendet(p_auftrag uuid) RETURNS boolean")
    assert "stand = 'fertig' OR ergebnis->>'gesendet' = 'true'" in r


def test_an_sales_sperrt_werk_dann_auftrag():
    r = _ohne_kommentare(_definition(_sql(), "marketing.video_an_sales"))
    werk = r.index("FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;")
    auftrag = r.index("FROM auftrag.auftraege WHERE id = p_auftrag FOR UPDATE;")
    mischen = r.index("auftrag.ergebnis_mischen(p_auftrag, jsonb_build_object('kein_kanal', NULL, "
                      "'kein_kanal_fassung', NULL))")
    setzen = r.index("auftrag.stand_setzen(p_auftrag, 'werkbank', 'erzeugt')")
    assert werk < auftrag < mischen < setzen
    for teil in ("marketing._video_hf_blockiert(p_auftrag)", "marketing._video_gesendet(p_auftrag)",
                 "v_w.video_veraltet", "v_w.video_datei"):
        assert r.index(teil) < mischen, teil


def test_selbst_entscheiden_sperrt_vorschlaege_gliederung_zuerst():
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing.video_selbst_entscheiden")))
    assert "an = 'marketing' AND art = 'video' AND stand IN ('in_arbeit', 'werkbank')" in r
    assert "v.stand IN ('wartend', 'offen')" in r and "FOR UPDATE OF v" in r
    assert "ORDER BY (v.tor = 'gliederung') DESC, s.nr, v.angelegt" in r
    assert "marketing.video_entscheiden(v_k, 'passt', 'selbst')" in r


def test_hf_abschalten_laesst_bestellt_stehen():
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing.video_hf_abschalten")))
    assert r.index("FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;") \
        < r.index("UPDATE marketing.video_szenen SET uebergang = 'blende'")
    assert "stand IN ('vorgeschlagen', 'freigegeben')" in r
    assert re.search(r"UPDATE marketing\.video_hf_clips[^;]*'bestellt'", r) is None


# --- verify_112 (statisch) ------------------------------------------------------------------------------------------

def test_verify_112_in_rollback_tauglich():
    v = _verify()
    assert not re.search(r"^[ \t]*(BEGIN|COMMIT|ROLLBACK)[ \t]*;[ \t]*$", v, flags=re.IGNORECASE | re.MULTILINE)
    code = _ohne_kommentare(v).upper()
    assert "COMMIT" not in code and "ROLLBACK" not in code and "VACUUM" not in code
    assert v.rstrip().endswith("RAISE NOTICE 'verify_112 ok';\nEND $$;")
    for n in range(1, 9):
        assert f"'112.{n}:" in v, n
    for name in (*NEU, "video_entscheiden", "video_fertig_setzen", "sales_stand_setzen"):
        assert f".{name}(" in v, name


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg112") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        # die Kette aus 096 bis 110, die Auftragsbuch und Werkbank betrifft; 097, 104, 105, 107, 108 und 110 fassen
        # nichts an, was 112 nutzt (Reels, Loeschen, Chat). 112 zweimal: wiederholbar
        for datei in (UNTERBAU, M096, M098, M099, M100, M101, M102, M106, M112, M112):
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        assert "verify_112 ok" in p.ausfuehren(zusammensetzen([str(VERIFY)]))
        yield p
    assert not (ordner / "postmaster.pid").exists()


# Hilfen je Probe (pg_temp, mit der Probe zurueckgerollt):
#   werk112(laden, n): Video-Auftrag von sales an marketing, in_arbeit, Werk, Gliederung mit n Szenen (wartend)
#   fertig112(auftrag): Gliederung und alle Szenen ueber den Weg 'selbst' bis fertig (Auftrag dann werkbank)
#   k112(auftrag): Kennung des lebenden Gliederungs-Vorschlags
HILFEN_SQL = """
CREATE FUNCTION pg_temp.werk112(p_laden text, p_n int) RETURNS uuid LANGUAGE plpgsql AS $f$
DECLARE a uuid; g jsonb;
BEGIN
  a := auftrag.anlegen('sales', 'marketing', p_laden, 'probe', 'video', '{"thema":"Sauerteig"}');
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;
  PERFORM marketing.video_werk_beginnen(a);
  g := jsonb_build_object('titel', 'Sauerteig', 'stufen', jsonb_build_array(jsonb_build_object('name', 'Alles',
         'szenen', (SELECT jsonb_agg(jsonb_build_object('kurz', 's' || i)) FROM generate_series(1, p_n) i))));
  IF marketing.video_gliederung_setzen(a, g, '[]') IS NULL THEN RAISE EXCEPTION 'werk112: Gliederung'; END IF;
  RETURN a;
END $f$;
CREATE FUNCTION pg_temp.k112(p_auftrag uuid) RETURNS text LANGUAGE sql AS $f$
  SELECT kennung FROM marketing.video_vorschlaege
   WHERE auftrag = p_auftrag AND tor = 'gliederung' AND stand IN ('wartend', 'offen');
$f$;
CREATE FUNCTION pg_temp.fertig112(p_auftrag uuid) RETURNS void LANGUAGE plpgsql AS $f$
DECLARE s record; k text; r jsonb; n jsonb;
BEGIN
  IF pg_temp.k112(p_auftrag) IS NOT NULL THEN
    r := marketing.video_entscheiden(pg_temp.k112(p_auftrag), 'passt', 'selbst');
    IF r->>'ok' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'fertig112: Gliederung %', r; END IF;
  END IF;
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = p_auftrag ORDER BY nr LOOP
    k := marketing.video_szene_text_setzen(s.id, '{"sprechtext":"Probetext","bildart":"slide"}');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'text_ok' THEN RAISE EXCEPTION 'fertig112: Text %', r; END IF;
    n := marketing.video_szene_nehmen(p_auftrag, interval '20 min');
    k := marketing.video_szene_clip_setzen(s.id, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION 'fertig112: Clip %', r; END IF;
  END LOOP;
END $f$;
"""


def _lauf(pg, rumpf: str, name: str) -> str:
    """rumpf (SQL, Pruefungen als DO-Bloecke) in einer Transaktion mit ROLLBACK; am Ende eine Meldung, damit sicher
    ist, dass alles lief."""
    aus = pg.ausfuehren("BEGIN;\n" + HILFEN_SQL + rumpf
                        + f"\nDO $$ BEGIN RAISE NOTICE 'probe {name} ok'; END $$;\nROLLBACK;\n")
    assert f"probe {name} ok" in aus
    return aus


def _pruefe(bedingung: str, meldung: str) -> str:
    return f"DO $$ BEGIN IF ({bedingung}) IS NOT TRUE THEN RAISE EXCEPTION '{meldung}'; END IF; END $$;\n"


def _werk(name: str, laden: str, n: int = 2) -> str:
    """Werk anlegen und seine id in der Temp-Tabelle w112 unter name ablegen."""
    return ("CREATE TEMP TABLE IF NOT EXISTS w112 (name text PRIMARY KEY, a uuid);\n"
            f"INSERT INTO w112 SELECT '{name}', pg_temp.werk112('{laden}', {n});\n")


def _a(name: str) -> str:
    return f"(SELECT a FROM w112 WHERE name = '{name}')"


@_OHNE_PG
def test_verify_112_laeuft(pg):
    assert "verify_112 ok" in pg.ausfuehren(zusammensetzen([str(VERIFY)]))
    rest = pg.ausfuehren("SELECT count(*) FROM auftrag.auftraege; SELECT count(*) FROM marketing.video_werke;")
    assert re.findall(r"^\s*(\d+)\s*$", rest, flags=re.MULTILINE) == ["0", "0"]


@_OHNE_PG
def test_selbst_wird_angenommen(pg):
    _lauf(pg, _werk("w", "t112a")
          + "UPDATE marketing.video_werke SET variante_ab = 4 WHERE auftrag = " + _a("w") + ";\n"
          + "CREATE TEMP TABLE k112 AS SELECT pg_temp.k112(" + _a("w") + ") AS k;\n"
          + _pruefe("(SELECT stand FROM marketing.video_vorschlaege WHERE kennung = (SELECT k FROM k112)) = 'wartend'",
                    "nicht wartend")
          + _pruefe("marketing.video_entscheiden((SELECT k FROM k112), 'passt', 'selbst') = "
                    "'{\"ok\": true, \"stand\": \"text_ok\"}'::jsonb", "nicht ok")
          + _pruefe("(SELECT stand || '/' || abgehakt || '/' || (entschieden_am IS NOT NULL) "
                    "FROM marketing.video_vorschlaege WHERE kennung = (SELECT k FROM k112)) = 'angenommen/false/true'",
                    "nicht angenommen")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_szenen WHERE auftrag = {_a('w')} AND variante = 4) = 2",
                    "Szenen ohne variante_ab"), "selbst")


@_OHNE_PG
def test_selbst_aus_offen_wird_angenommen(pg):
    """Ein schon gepostetes offen geht ueber 'selbst' ebenso auf angenommen (der Bote nimmt es aus Rowboat)."""
    _lauf(pg, _werk("w", "t112b")
          + "CREATE TEMP TABLE k112 AS SELECT pg_temp.k112(" + _a("w") + ") AS k;\n"
          + "SELECT marketing.video_vorschlag_gepostet((SELECT k FROM k112), 'Gliederung');\n"
          + _pruefe("(marketing.video_entscheiden((SELECT k FROM k112), 'passt', 'selbst'))->>'ok' = 'true'",
                    "nicht ok")
          + _pruefe("(SELECT stand FROM marketing.video_vorschlaege WHERE kennung = (SELECT k FROM k112)) "
                    "= 'angenommen'", "nicht angenommen"), "offen")


@_OHNE_PG
def test_unbekannter_weg_abgelehnt(pg):
    _lauf(pg, _werk("w", "t112c")
          + "CREATE TEMP TABLE k112 AS SELECT pg_temp.k112(" + _a("w") + ") AS k;\n"
          + _pruefe("marketing.video_entscheiden((SELECT k FROM k112), 'passt', 'fremd') = '{\"ok\": false}'::jsonb",
                    "fremd angenommen")
          + _pruefe("marketing.video_entscheiden((SELECT k FROM k112), 'passt', NULL) = '{\"ok\": false}'::jsonb",
                    "NULL angenommen")
          + _pruefe("marketing.video_entscheiden((SELECT k FROM k112), 'passt', 'SELBST') = '{\"ok\": false}'::jsonb",
                    "SELBST angenommen")
          + _pruefe("(SELECT stand FROM marketing.video_vorschlaege WHERE kennung = (SELECT k FROM k112)) = 'wartend'",
                    "Vorschlag veraendert")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = {_a('w')})", "Szenen da"),
          "weg")


@_OHNE_PG
def test_selbst_entscheiden_nur_fuer_eigene_laufende_videos(pg):
    _lauf(pg, _werk("w", "t112d")
          + "UPDATE auftrag.auftraege SET an = 'sales' WHERE id = " + _a("w") + ";\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 0", "an sales entschieden")
          + "UPDATE auftrag.auftraege SET an = 'marketing', stand = 'fertig' WHERE id = " + _a("w") + ";\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 0", "fertig entschieden")
          + "UPDATE auftrag.auftraege SET stand = 'werkbank', art = 'reel' WHERE id = " + _a("w") + ";\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 0", "reel entschieden")
          + _pruefe(f"pg_temp.k112({_a('w')}) IS NOT NULL", "Vorschlag geschlossen")
          + "UPDATE auftrag.auftraege SET art = 'video' WHERE id = " + _a("w") + ";\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 1", "nicht genau einer")
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 0", "zweimal entschieden")
          + _pruefe("marketing.video_selbst_entscheiden(gen_random_uuid()) = 0", "unbekannt"), "selbstalle")


@_OHNE_PG
def test_selbst_entscheiden_gliederung_dann_szenen(pg):
    """Nach der Gliederung entstehen Szenen; deren wartende Texte entscheidet der naechste Aufruf, nach nr."""
    _lauf(pg, _werk("w", "t112e", 3)
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 1", "Gliederung")
          + "SELECT marketing.video_szene_text_setzen(id, '{\"sprechtext\":\"T\",\"bildart\":\"slide\"}') "
          + f"FROM marketing.video_szenen WHERE auftrag = {_a('w')} AND nr IN (2, 3);\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 2", "Texte")
          + _pruefe(f"(SELECT string_agg(nr || stand, ',' ORDER BY nr) FROM marketing.video_szenen "
                    f"WHERE auftrag = {_a('w')}) = '1geplant,2text_ok,3text_ok'", "Stand falsch")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_vorschlaege WHERE auftrag = {_a('w')} "
                    "AND stand IN ('wartend', 'offen'))", "noch lebend"), "reihe")


@_OHNE_PG
def test_fertig_setzen_bleibt_auf_werkbank(pg):
    _lauf(pg, _werk("w", "t112f")
          + f"SELECT pg_temp.fertig112({_a('w')});\n"
          + _pruefe(f"marketing.video_fertig_setzen({_a('w')}, "
                    "'{\"datei\":\"wb-0123abcd-video-f1.mp4\",\"titel\":\"Sauerteig\"}')", "nicht angenommen")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {_a('w')}) = 'werkbank'", "nicht werkbank")
          + _pruefe(f"(SELECT video_fassung || '/' || video_datei || '/' || video_veraltet FROM marketing.video_werke "
                    f"WHERE auftrag = {_a('w')}) = '1/wb-0123abcd-video-f1.mp4/false'", "Werk falsch")
          + _pruefe(f"(SELECT ergebnis->>'datei' || '/' || (ergebnis->>'fassung') || '/' || (ergebnis->>'titel') "
                    f"|| '/' || (ergebnis->>'ki_hinweis') FROM auftrag.auftraege WHERE id = {_a('w')}) "
                    "= 'wb-0123abcd-video-f1.mp4/1/Sauerteig/true'", "Ergebnis falsch")
          + _pruefe(f"marketing.video_fertig_setzen({_a('w')}, '{{\"datei\":\"f2.mp4\"}}')", "zweite nicht angenommen")
          + _pruefe(f"(SELECT video_fassung FROM marketing.video_werke WHERE auftrag = {_a('w')}) = 2", "nicht +1")
          + "UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = " + _a("w") + ";\n"
          + _pruefe(f"NOT marketing.video_fertig_setzen({_a('w')}, '{{\"datei\":\"f3.mp4\"}}')", "erzeugt angenommen"),
          "fertig")


@_OHNE_PG
def test_an_sales_nur_aktuelle_fassung(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112g")
          + _pruefe(f"NOT marketing.video_an_sales({a}, 0)", "ohne Video angenommen")
          + f"SELECT pg_temp.fertig112({a});\n"
          + _pruefe(f"NOT marketing.video_an_sales({a}, 1)", "ohne Video (alle fertig) angenommen")
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f2.mp4\"}}');\n"
          + _pruefe(f"NOT marketing.video_an_sales({a}, 1)", "alte Fassung angenommen")
          + _pruefe(f"NOT marketing.video_an_sales({a}, 0)", "Fassung 0 angenommen")
          + _pruefe(f"NOT marketing.video_an_sales({a}, NULL)", "NULL angenommen")
          + _pruefe(f"NOT marketing.video_an_sales({a}, 3)", "kuenftige Fassung angenommen")
          + f"UPDATE marketing.video_werke SET video_veraltet = true WHERE auftrag = {a};\n"
          + _pruefe(f"NOT marketing.video_an_sales({a}, 2)", "veraltet angenommen")
          + f"UPDATE marketing.video_werke SET video_veraltet = false WHERE auftrag = {a};\n"
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": true}}');\n"
          + _pruefe(f"NOT marketing.video_an_sales({a}, 2)", "gesendet angenommen")
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": false, \"kein_kanal\": true, "
          + "\"kein_kanal_fassung\": 1}');\n"
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "Stand vor an_sales")
          + _pruefe(f"marketing.video_an_sales({a}, 2)", "aktuelle Fassung abgelehnt")
          + _pruefe(f"(SELECT stand || '/' || (ergebnis->'kein_kanal') || '/' || (ergebnis->'kein_kanal_fassung') "
                    f"FROM auftrag.auftraege WHERE id = {a}) = 'erzeugt/null/null'", "nicht erzeugt")
          + _pruefe(f"NOT marketing.video_an_sales({a}, 2)", "erzeugt nochmal angenommen")
          + _pruefe("NOT marketing.video_an_sales(gen_random_uuid(), 1)", "unbekannt angenommen"), "ansales")


@_OHNE_PG
def test_an_sales_nicht_bei_offenem_higgsfield(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112h")
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + f"UPDATE marketing.video_szenen SET uebergang = 'higgsfield' WHERE auftrag = {a} AND nr = 2;\n"
          + _pruefe(f"NOT marketing.video_an_sales({a}, 1)", "Higgsfield offen angenommen")
          + f"SELECT marketing.video_hf_abschalten({a});\n"
          + f"UPDATE marketing.video_werke SET video_veraltet = false WHERE auftrag = {a};\n"
          + _pruefe(f"marketing.video_an_sales({a}, 1)", "nach dem Abschalten abgelehnt"), "anhf")


@_OHNE_PG
def test_sales_darf_erzeugt_nach_werkbank_nur_fuer_video(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112i")
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + _pruefe(f"NOT auftrag.sales_stand_setzen({a}, 'werkbank', 'erzeugt')", "Sales werkbank->erzeugt")
          + _pruefe(f"marketing.video_an_sales({a}, 1)", "an_sales")
          + _pruefe(f"auftrag.sales_stand_setzen({a}, 'erzeugt', 'werkbank')", "Rueckweg abgelehnt")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "nicht zurueck")
          + _pruefe(f"NOT auftrag.sales_stand_setzen({a}, 'erzeugt', 'werkbank')", "aus werkbank nochmal")
          # Reel: der Rueckweg gilt nur fuer Videos
          + "CREATE TEMP TABLE r112 AS SELECT auftrag.anlegen('sales', 'marketing', 't112r', 'probe', 'reel', "
          + "'{}') AS r;\n"
          + "UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = (SELECT r FROM r112);\n"
          + _pruefe("NOT auftrag.sales_stand_setzen((SELECT r FROM r112), 'erzeugt', 'werkbank')", "Reel zurueck")
          + _pruefe("(SELECT stand FROM auftrag.auftraege WHERE id = (SELECT r FROM r112)) = 'erzeugt'",
                    "Reel veraendert")
          # fremder Absender: nur eigene Zeilen
          + f"UPDATE auftrag.auftraege SET stand = 'erzeugt', von = 'rowboat' WHERE id = {a};\n"
          + _pruefe(f"NOT auftrag.sales_stand_setzen({a}, 'erzeugt', 'werkbank')", "fremder Absender"),
          "rueckweg")


@_OHNE_PG
def test_hf_abschalten(pg):
    a = _a("w")
    clip = ("INSERT INTO marketing.video_hf_clips (auftrag, art, von_szene, nach_szene, von_variante, nach_variante, "
            "versuch, prompt, modell, dauer_s, preis, stand, hf_auftrag) SELECT {a}, 'uebergang', v.id, n.id, "
            "v.variante, n.variante, 1, 'Probe', 'kling3_0', 3, 1, '{stand}', {nr_hf} "
            "FROM marketing.video_szenen n JOIN marketing.video_szenen v ON v.auftrag = n.auftrag AND v.nr = n.nr - 1 "
            "WHERE n.auftrag = {a} AND n.nr = {nr};\n")
    _lauf(pg, _werk("w", "t112j", 5) + _werk("leer", "t112k", 2)
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + f"UPDATE marketing.video_szenen SET uebergang = 'higgsfield' WHERE auftrag = {a} AND nr IN (2, 3, 4, 5);\n"
          + clip.format(a=a, stand="vorgeschlagen", nr_hf="NULL", nr=2)
          + clip.format(a=a, stand="freigegeben", nr_hf="NULL", nr=3)
          + clip.format(a=a, stand="bestellt", nr_hf="'hf-probe-1'", nr=4)
          + _pruefe(f"marketing.video_hf_abschalten({a}) = '{{\"szenen\": 4, \"clips\": 2, \"bestellt\": 1}}'::jsonb",
                    "Antwort falsch")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = {a} "
                    "AND uebergang = 'higgsfield')", "noch higgsfield")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_szenen WHERE auftrag = {a} AND uebergang = 'blende') = 4",
                    "nicht blende")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_hf_clips WHERE auftrag = {a}) = 3", "Clips weg")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_hf_clips WHERE auftrag = {a} AND stand = 'verworfen') = 2",
                    "nicht verworfen")
          + _pruefe(f"(SELECT hf_auftrag FROM marketing.video_hf_clips WHERE auftrag = {a} AND stand = 'bestellt') "
                    "= 'hf-probe-1'", "bestellt angefasst")
          + _pruefe(f"(SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = {a})", "nicht veraltet")
          # zweiter Lauf: nichts mehr umzustellen, bestellt wird weiter nur gezaehlt
          + f"UPDATE marketing.video_werke SET video_veraltet = false WHERE auftrag = {a};\n"
          + _pruefe(f"marketing.video_hf_abschalten({a}) = '{{\"szenen\": 0, \"clips\": 0, \"bestellt\": 1}}'::jsonb",
                    "zweiter Lauf falsch")
          + _pruefe(f"NOT (SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = {a})",
                    "ohne Umstellung veraltet")
          # ohne Video (Fassung 0): umgestellt, aber nicht veraltet
          + f"SELECT pg_temp.fertig112({_a('leer')});\n"
          + f"UPDATE marketing.video_szenen SET uebergang = 'higgsfield' WHERE auftrag = {_a('leer')} AND nr = 2;\n"
          + _pruefe(f"marketing.video_hf_abschalten({_a('leer')}) = "
                    "'{\"szenen\": 1, \"clips\": 0, \"bestellt\": 0}'::jsonb", "leer falsch")
          + _pruefe(f"NOT (SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = {_a('leer')})",
                    "ohne Video veraltet")
          + _pruefe("marketing.video_hf_abschalten(gen_random_uuid()) IS NULL", "unbekanntes Werk"), "hf")


@_OHNE_PG
def test_werk_json_zeigt_basis_und_gesendet(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112l")
          + f"UPDATE marketing.video_werke SET aufrufe = 7, aufrufe_basis = 5, alte_szenen = '[{{\"x\": 1}}]' "
          + f"WHERE auftrag = {a};\n"
          + _pruefe(f"(SELECT (j->>'aufrufe_basis')::int = 5 AND (j->>'gesendet')::boolean = false "
                    f"AND NOT (j ? 'alte_szenen') FROM (SELECT marketing._video_werk_json({a}) j) x)", "json falsch")
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": true}}');\n"
          + _pruefe(f"(marketing._video_werk_json({a})->>'gesendet')::boolean", "gesendet nicht gezeigt")
          + _pruefe(f"marketing._video_gesendet({a})", "gesendet falsch")
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": false}}');\n"
          + _pruefe(f"NOT marketing._video_gesendet({a})", "gesendet false falsch")
          + f"UPDATE auftrag.auftraege SET stand = 'fertig' WHERE id = {a};\n"
          + _pruefe(f"marketing._video_gesendet({a})", "fertig nicht gesendet")
          + _pruefe("NOT marketing._video_gesendet(gen_random_uuid())", "unbekannt gesendet")
          + _pruefe(f"(SELECT (to_jsonb(s) ? 'wunsch_entwurf') FROM marketing.video_szenen s "
                    f"WHERE auftrag = {a} LIMIT 1) IS NOT FALSE", "wunsch_entwurf fehlt"), "json")


@_OHNE_PG
def test_wunsch_entwurf_hoechstens_2000(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112m")
          + f"SELECT marketing.video_entscheiden(pg_temp.k112({a}), 'passt', 'selbst');\n"
          + f"UPDATE marketing.video_szenen SET wunsch_entwurf = repeat('x', 2000) WHERE auftrag = {a} AND nr = 1;\n"
          + "DO $$ BEGIN\n"
          + f"  UPDATE marketing.video_szenen SET wunsch_entwurf = repeat('x', 2001) WHERE auftrag = {a} AND nr = 2;\n"
          + "  RAISE EXCEPTION '2001 angenommen';\n"
          + "EXCEPTION WHEN check_violation THEN NULL;\n"
          + "END $$;\n", "entwurf")
