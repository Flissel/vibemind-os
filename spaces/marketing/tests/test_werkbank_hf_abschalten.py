"""Einmal-Skript scripts/werkbank_hf_abschalten.py (Werkbank im Selbstlauf, Task 11).

Attrappe: `_db._run_psql` wird ersetzt, das Skript erreicht keine Datenbank.
Wegwerf-Postgres (nur mit MARKETING_TEST_PG_BIN): dieselben SQL-Texte gegen die Kette bis 112, mit psql -tA wie
`_db._psql_argv`. Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from spaces.marketing.scripts import werkbank_hf_abschalten as skript
from spaces.marketing.sync import _db
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, _umgebung, wegwerf_postgres
from spaces.marketing.tests.test_migration_112 import (HILFEN_SQL, M096, M098, M099, M100, M101, M102, M106, M112,
                                                       UNTERBAU)

W1 = "0123abcd-0000-4000-8000-000000000001"
W2 = "4567ef01-0000-4000-8000-000000000002"
K1 = "89abcdef-0000-4000-8000-000000000003"
LOCK = "psql failed: psql:<stdin>:2: ERROR:  canceling statement due to lock timeout"

LISTE = {
    "werke": [
        {"id": W1, "stand": "werkbank", "angelegt": "2026-12-01T09:00:00+01:00",
         "geaendert": "2026-12-09T18:30:12.5+01:00", "higgsfield": 3,
         "clips": {"vorgeschlagen": 1, "bestellt": 1, "fertig": 2}},
        {"id": W2, "stand": "in_arbeit", "angelegt": "2026-12-02T09:00:00+01:00",
         "geaendert": "2026-12-10T08:05:00+01:00", "higgsfield": 0, "clips": {}},
    ],
    "kenntnis": [
        {"id": K1, "stand": "wartet_freigabe", "angelegt": "2026-11-30T10:00:00+01:00",
         "geaendert": "2026-12-03T11:00:00+01:00"},
    ],
}


class Attrappe:
    """Ersatz fuer _db._run_psql: zeichnet jeden SQL-Text auf; die Liste kommt als eine JSON-Zeile, jede
    video_hf_abschalten-Antwort wie bei psql -tA nach dem Befehlsetikett SET."""

    def __init__(self, liste=LISTE, antworten=None, fehler_fuer=()):
        self.sql: list[str] = []
        self.liste = liste
        self.antworten = antworten or {}
        # id -> Fehlertext von _run_psql (eine Menge: der Lock-Timeout)
        self.fehler_fuer = fehler_fuer if isinstance(fehler_fuer, dict) else {i: LOCK for i in fehler_fuer}

    def __call__(self, sql, container, streng=False):
        assert container is None and streng is True
        self.sql.append(sql)
        m = re.search(r"video_hf_abschalten\('([0-9a-f-]{36})'::uuid\)", sql)
        if m is None:
            return json.dumps(self.liste) + "\n"
        if m.group(1) in self.fehler_fuer:
            raise RuntimeError(self.fehler_fuer[m.group(1)])
        antwort = self.antworten.get(m.group(1), {"szenen": 0, "clips": 0, "bestellt": 0})
        if isinstance(antwort, str):                               # rohe Ausgabe, z. B. unlesbar
            return "SET\n" + antwort + "\n"
        return "SET\n" + ("" if antwort is None else json.dumps(antwort)) + "\n"


@pytest.fixture
def psql(monkeypatch):
    a = Attrappe()
    monkeypatch.setattr(_db, "_run_psql", a)
    return a


def _nur_lesen(sql: str) -> bool:
    code = re.sub(r"'[^']*'", "''", sql)
    return (code.lstrip().upper().startswith("SELECT")
            and not re.search(r"\b(UPDATE|INSERT|DELETE|TRUNCATE|ALTER|DROP|CREATE|video_hf_abschalten)\b", code,
                              re.IGNORECASE))


def test_hf_liste_aendert_nichts(psql, capsys):
    assert skript.main([]) == 0
    assert len(psql.sql) == 1 and _nur_lesen(psql.sql[0])
    aus = capsys.readouterr().out
    # Kurz-id, Stand, Zahl der higgsfield-Uebergaenge und Clips je Stand
    zeile1 = next(z for z in aus.splitlines() if "0123abcd" in z)
    assert "werkbank" in zeile1 and "higgsfield 3" in zeile1
    assert "vorgeschlagen 1" in zeile1 and "bestellt 1" in zeile1 and "fertig 2" in zeile1
    assert "2026-12-09 18:30" in zeile1
    assert "higgsfield 0" in next(z for z in aus.splitlines() if "4567ef01" in z)
    # bestellt bleibt stehen: eigens genannt
    assert re.search(r"bestellt.*0123abcd", aus, re.IGNORECASE)
    # Video-Auftraege in erzeugt/wartet_freigabe nur zur Kenntnis
    assert "wartet_freigabe" in next(z for z in aus.splitlines() if "89abcdef" in z)
    # nur Kurzkennungen, nie die volle id
    assert W1 not in aus and W2 not in aus and K1 not in aus
    assert "--ausfuehren" in aus


def test_hf_liste_sql_nennt_die_staende():
    sql = skript.LISTE_SQL
    assert _nur_lesen(sql)
    assert "'in_arbeit', 'werkbank'" in sql and "'erzeugt', 'wartet_freigabe'" in sql
    assert "art = 'video'" in sql and "'higgsfield'" in sql


def test_hf_ausfuehren_ruft_je_werk(monkeypatch, capsys):
    a = Attrappe(antworten={W1: {"szenen": 3, "clips": 1, "bestellt": 1}})
    monkeypatch.setattr(_db, "_run_psql", a)
    assert skript.main(["--ausfuehren"]) == 0
    assert _nur_lesen(a.sql[0])
    aufrufe = a.sql[1:]
    # je Werk ein eigener psql-Aufruf (eigene kurze Transaktion), genau ein Werk je Aufruf
    assert [re.findall(r"[0-9a-f]{8}-[0-9a-f-]{27}", s) for s in aufrufe] == [[W1], [W2]]
    for s in aufrufe:
        assert s.count("video_hf_abschalten") == 1
        assert "SET lock_timeout = '5s';" in s
    aus = capsys.readouterr().out
    zeile = [z for z in aus.splitlines() if "0123abcd" in z][-1]
    assert "szenen 3" in zeile and "clips 1" in zeile and "bestellt 1" in zeile
    assert W1 not in aus


def test_hf_ausfuehren_macht_nach_fehler_weiter(monkeypatch, capsys):
    a = Attrappe(fehler_fuer={W1})
    monkeypatch.setattr(_db, "_run_psql", a)
    assert skript.main(["--ausfuehren"]) == 1                      # ein Werk ging nicht: Rueckgabe 1
    assert len(a.sql) == 3                                         # das zweite Werk kam trotzdem dran
    aus = capsys.readouterr().out
    assert "lock timeout" in [z for z in aus.splitlines() if "0123abcd" in z][-1]


def test_hf_ausfuehren_unlesbare_antwort_heisst_geaendert(monkeypatch, capsys):
    """Die Funktion lief schon (eigene Transaktion, festgeschrieben): nie "keine gueltige id" melden."""
    a = Attrappe(antworten={W1: "{kaputt"})
    monkeypatch.setattr(_db, "_run_psql", a)
    assert skript.main(["--ausfuehren"]) == 1
    zeile = [z for z in capsys.readouterr().out.splitlines() if "0123abcd" in z][-1]
    assert "geaendert, Antwort unlesbar" in zeile and "keine gueltige id" not in zeile
    assert len(a.sql) == 3                                         # das zweite Werk kam trotzdem dran


def test_hf_fehler_zeigt_nur_die_error_zeile(monkeypatch, capsys):
    text = ("psql failed: psql:<stdin>:2: ERROR:  deadlock detected\n"
            "DETAIL:  Process 1 waits for ShareLock on transaction 2.\n"
            "CONTEXT:  SQL statement \"UPDATE marketing.video_szenen\" PL/pgSQL function "
            "marketing.video_hf_abschalten(uuid) line 11\n"
            f"LINE 1: SELECT marketing.video_hf_abschalten('{W1}'::uuid);")
    a = Attrappe(fehler_fuer={W1: text, W2: f"psql failed: irgendwas ohne Kennzeichen {W2}"})
    monkeypatch.setattr(_db, "_run_psql", a)
    assert skript.main(["--ausfuehren"]) == 1
    aus = capsys.readouterr().out
    assert [z for z in aus.splitlines() if "0123abcd" in z][-1].endswith("FEHLER: ERROR:  deadlock detected")
    assert W1 not in aus and W2 not in aus and "CONTEXT" not in aus and "LINE 1" not in aus and "DETAIL" not in aus
    assert [z for z in aus.splitlines() if "4567ef01" in z][-1].endswith("FEHLER: " + skript.SATZ_PSQL_FEHLER)
    assert "irgendwas" not in aus


def test_hf_ausfuehren_unbekanntes_werk(monkeypatch, capsys):
    a = Attrappe(antworten={W1: None})
    monkeypatch.setattr(_db, "_run_psql", a)
    assert skript.main(["--ausfuehren"]) == 0
    assert "nicht gefunden" in [z for z in capsys.readouterr().out.splitlines() if "0123abcd" in z][-1]


def test_hf_ausfuehren_lehnt_fremde_id_ab(monkeypatch, capsys):
    """Die id geht als Literal in den SQL-Text: nur eine echte UUID."""
    liste = {"werke": [{"id": "x'); DROP TABLE y; --", "stand": "werkbank", "angelegt": "", "geaendert": "",
                        "higgsfield": 1, "clips": {}}], "kenntnis": []}
    a = Attrappe(liste=liste)
    monkeypatch.setattr(_db, "_run_psql", a)
    assert skript.main(["--ausfuehren"]) == 1
    assert len(a.sql) == 1


def test_hf_hilfe_sagt_nur_lesen_ohne_schalter(capsys):
    with pytest.raises(SystemExit):
        skript.main(["--help"])
    assert "--ausfuehren" in capsys.readouterr().out


# --- Wegwerf-Postgres ----------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pghf") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (UNTERBAU, M096, M098, M099, M100, M101, M102, M106, M112):
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p


def _psql_wie_db(pg):
    """Ersatz fuer _db._run_psql gegen den Wegwerf-Postgres, mit denselben Schaltern wie _db._psql_argv."""
    def run(sql, container, streng=False):
        argv = [str(pg.psql), "-h", "127.0.0.1", "-p", str(pg.port), "-U", "postgres", "-d", "postgres", "-X"]
        if streng:
            argv += ["-v", "ON_ERROR_STOP=1"]
        argv += ["-tA", "-f", "-"]
        r = subprocess.run(argv, input=sql, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, env=_umgebung())
        if r.returncode != 0:
            raise RuntimeError(f"psql failed: {r.stderr.strip()[:500]}")
        return r.stdout
    return run


def _zahl(pg, sql: str) -> int:
    return int(re.findall(r"^\s*(\d+)\s*$", pg.ausfuehren(sql), flags=re.MULTILINE)[-1])


def test_hf_wegwerf_db_liste_und_ausfuehren(pg, monkeypatch, capsys):
    clip = ("INSERT INTO marketing.video_hf_clips (auftrag, art, von_szene, nach_szene, von_variante, nach_variante, "
            "versuch, prompt, modell, dauer_s, preis, stand, hf_auftrag) SELECT a, 'uebergang', v.id, n.id, "
            "v.variante, n.variante, 1, 'Probe', 'kling3_0', 3, 1, '{stand}', {nr_hf} "
            "FROM t_hf JOIN marketing.video_szenen n ON n.auftrag = t_hf.a JOIN marketing.video_szenen v "
            "ON v.auftrag = n.auftrag AND v.nr = n.nr - 1 WHERE t_hf.name = 'w' AND n.nr = {nr};\n")
    pg.ausfuehren(
        "BEGIN;\n" + HILFEN_SQL
        + "CREATE TABLE t_hf (name text PRIMARY KEY, a uuid);\n"
        + "INSERT INTO t_hf VALUES ('w', pg_temp.werk112('thf1', 4)), ('ruhig', pg_temp.werk112('thf2', 2)), "
          "('erzeugt', pg_temp.werk112('thf3', 4));\n"
        + "SELECT marketing.video_entscheiden(pg_temp.k112(a), 'passt', 'selbst') FROM t_hf;\n"
        + "UPDATE marketing.video_szenen SET uebergang = 'higgsfield' WHERE nr IN (2, 3) "
          "AND auftrag IN (SELECT a FROM t_hf WHERE name IN ('w', 'erzeugt'));\n"
        + clip.format(stand="vorgeschlagen", nr_hf="NULL", nr=2)
        + clip.format(stand="bestellt", nr_hf="'hf-probe-1'", nr=3)
        + "UPDATE auftrag.auftraege SET stand = 'werkbank' WHERE id = (SELECT a FROM t_hf WHERE name = 'w');\n"
        + "UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = (SELECT a FROM t_hf WHERE name = 'erzeugt');\n"
        + "COMMIT;\n")
    ids = dict(line.split("|") for line in _psql_wie_db(pg)("SELECT name || '|' || a FROM t_hf;", None).split())
    monkeypatch.setattr(_db, "_run_psql", _psql_wie_db(pg))
    hf_w = "SELECT count(*) FROM marketing.video_szenen s JOIN t_hf ON t_hf.a = s.auftrag " \
           "WHERE t_hf.name = '{n}' AND s.uebergang = 'higgsfield';"

    # nur lesen: alles bleibt
    assert skript.main([]) == 0
    aus = capsys.readouterr().out
    zeile_w = next(z for z in aus.splitlines() if ids["w"][:8] in z)
    assert "werkbank" in zeile_w and "higgsfield 2" in zeile_w
    assert "vorgeschlagen 1" in zeile_w and "bestellt 1" in zeile_w
    assert "higgsfield 0" in next(z for z in aus.splitlines() if ids["ruhig"][:8] in z)
    assert "erzeugt" in next(z for z in aus.splitlines() if ids["erzeugt"][:8] in z)
    assert _zahl(pg, hf_w.format(n="w")) == 2
    assert _zahl(pg, "SELECT count(*) FROM marketing.video_hf_clips WHERE stand = 'vorgeschlagen';") == 1

    # ausfuehren: je Werk in in_arbeit/werkbank, erzeugt bleibt unberuehrt
    assert skript.main(["--ausfuehren"]) == 0
    aus = capsys.readouterr().out
    antwort = [z for z in aus.splitlines() if ids["w"][:8] in z][-1]
    assert "szenen 2" in antwort and "clips 1" in antwort and "bestellt 1" in antwort
    assert _zahl(pg, hf_w.format(n="w")) == 0
    assert _zahl(pg, hf_w.format(n="erzeugt")) == 2
    assert _zahl(pg, "SELECT count(*) FROM marketing.video_hf_clips WHERE stand = 'verworfen';") == 1
    assert _zahl(pg, "SELECT count(*) FROM marketing.video_hf_clips WHERE stand = 'bestellt';") == 1
    for i in ids.values():
        assert i not in aus
