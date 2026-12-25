"""Migration 122 (Bildbeitrag aus dem Kalender), Rueckweg und Nachweis.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Rollen und Erweiterungen (hilfen/unterbau_122.sql), die echte
Kette 001 bis 121 ohne die Bubble- und Crowdfunding-Migrationen (sie brauchen Tabellen anderer Spaces), dann 122
zweimal (wiederholbar). Jeder Einzeltest laeuft in einer eigenen Transaktion mit ROLLBACK; die Tests der API gegen
diese Datenbank (unten) schreiben fest, jeder mit eigenen Eintraegen. Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import pytest

from spaces.marketing.claw import kanaele
from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres

DB = Path(__file__).resolve().parents[1] / "db"
HILFEN = Path(__file__).resolve().parent / "hilfen"
M122, VERIFY = DB / "122_bildbeitrag.sql", DB / "verify_122.sql"
RUECKWEG = DB / "rueckweg" / "122_bildbeitrag_zurueck.sql"
UNTERBAU = HILFEN / "unterbau_122.sql"
REGEL = "080 nie ohne danach 122."
NEU = "marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid)"
HUELLE = "marketing.pult_bild_einsetzen(uuid, jsonb, text)"
VOR122 = "marketing._pult_bild_einsetzen_vor122(uuid, jsonb, text)"
# Brauchen Tabellen anderer Spaces (public.ideas) und beruehren nichts, was 122 nutzt
AUSGELASSEN = {"033", "034", "035", "036", "037", "038", "040"}


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _code(pfad: Path) -> str:
    return _ohne_kommentare(pfad.read_text(encoding="utf-8"))


def _rumpf(code: str, name: str) -> str:
    treffer = re.search(rf"CREATE OR REPLACE FUNCTION marketing\.{name}\(.*?\$\$(.*?)\$\$", code, re.DOTALL)
    assert treffer, name
    return treffer.group(1)


# ---------------------------------------------------------------- statisch

def test_122_kopf_nennt_regel_080():
    kopf = M122.read_text(encoding="utf-8").splitlines()[:3]
    assert kopf[0].startswith("-- RUNBOOK: nach 121.")
    assert any(z.startswith("-- ") and z.rstrip().endswith(REGEL) for z in kopf)


def test_122_eine_transaktion():
    code = _code(M122).strip()
    assert code.startswith("BEGIN;") and code.endswith("COMMIT;")
    assert _code(RUECKWEG).strip().startswith("BEGIN;") and _code(RUECKWEG).strip().endswith("COMMIT;")
    assert _code(VERIFY).strip().endswith("ROLLBACK;")


def test_122_benennt_nur_um_wenn_noetig():
    code = _code(M122)
    block = re.search(r"DO \$\$ BEGIN(.*?)END \$\$;", code, re.DOTALL).group(1)
    assert f"IF to_regprocedure('{VOR122}') IS NULL THEN" in block
    assert "ALTER FUNCTION marketing.pult_bild_einsetzen(uuid, jsonb, text) RENAME TO _pult_bild_einsetzen_vor122;" in block
    # die Umbenennung steht vor der neuen Huelle
    assert code.index("RENAME TO _pult_bild_einsetzen_vor122") < code.index(
        "CREATE OR REPLACE FUNCTION marketing.pult_bild_einsetzen(")


def test_122_neue_funktion_prueft_plan_und_marke():
    rumpf = _rumpf(_code(M122), "verteiler_bildbeitrag_anlegen")
    assert "FROM marketing.kampagnen_plan WHERE id = p_plan FOR UPDATE" in rumpf
    assert "pl.mandant IS DISTINCT FROM p_mandant" in rumpf
    assert "pl.inhalt IS NOT NULL" in rumpf and "pl.art IS DISTINCT FROM 'post'" in rumpf
    assert "pl.status NOT IN ('geplant', 'verschoben')" in rumpf
    assert "marketing.pult_bloecke_fehler(p_bloecke)" in rumpf
    assert "VALUES (p_mandant, 'post', btrim(p_titel))" in rumpf
    assert "VALUES (v_id, NULL, true, '', 1, 'system')" in rumpf
    assert "UPDATE marketing.kampagnen_plan SET inhalt = v_id" in rumpf
    # die Pruefungen stehen vor dem ersten INSERT
    assert rumpf.index("pl.inhalt IS NOT NULL") < rumpf.index("INSERT INTO")


def test_122_huelle_ruft_original_fuer_alles_ausser_post():
    rumpf = _rumpf(_code(M122), "pult_bild_einsetzen")
    vorn = rumpf[:rumpf.index("FOR UPDATE")]
    assert "IF v_art IS DISTINCT FROM 'post' THEN" in vorn
    assert "RETURN marketing._pult_bild_einsetzen_vor122(p_auftrag, p_ergebnis, p_befund);" in vorn
    assert "pult_bloecke_speichern" not in rumpf          # der Weg, der nur Newsletter nimmt


def test_122_keine_andere_funktion_ersetzt():
    code = _code(M122)
    namen = set(re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.(\w+)\(", code))
    assert namen == {"verteiler_bildbeitrag_anlegen", "pult_bild_einsetzen"}
    assert not re.search(r"\b(CREATE|ALTER|DROP)\s+TABLE\b", code)
    assert not re.search(r"\bDROP\s+FUNCTION\b", code)
    assert "REVOKE ALL ON FUNCTION marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid) FROM PUBLIC;" in code


def test_122_rueckweg_nennt_jede_neue_funktion():
    code = _code(RUECKWEG)
    assert "DROP FUNCTION IF EXISTS marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid);" in code
    assert "DROP FUNCTION IF EXISTS marketing.pult_bild_einsetzen(uuid, jsonb, text);" in code
    assert "ALTER FUNCTION marketing._pult_bild_einsetzen_vor122(uuid, jsonb, text) RENAME TO pult_bild_einsetzen;" in code
    assert f"IF to_regprocedure('{VOR122}') IS NOT NULL THEN" in code
    assert not re.search(r"\bDELETE\b|\bTRUNCATE\b|\bDROP\s+TABLE\b", code)   # Inhalte bleiben


def test_122_verify_prueft_huelle():
    code = _code(VERIFY)
    assert code.count("RAISE EXCEPTION 'PROBE:") >= 10
    assert "_pult_bild_einsetzen_vor122(p_auftrag, p_ergebnis, p_befund)" in code
    assert "pult_bild_auftrag(n, NULL, true, '', 'system')" in code          # Probe mit einem Newsletter
    assert "has_function_privilege('public', 'marketing.verteiler_bildbeitrag_anlegen" in code


def test_122_dateien_ohne_namen():
    for pfad in (M122, VERIFY, RUECKWEG, UNTERBAU):
        text = pfad.read_text(encoding="utf-8").lower()
        assert "vibemind" not in text and "example.invalid" not in text, pfad.name


# ---------------------------------------------------------------- live

def _kette() -> list[Path]:
    return [p for p in sorted(DB.glob("[0-9][0-9][0-9]_*.sql")) if p.name[:3] <= "121" and p.name[:3] not in AUSGELASSEN]


class _Pg:
    """Der Wegwerf-Postgres und dazu ein Lesen mit -tA (eine Zeile, ohne Kopf) wie sync._db."""

    def __init__(self, p):
        self.p = p

    def ausfuehren(self, sql: str) -> str:
        return self.p.ausfuehren(sql)

    def roh(self, sql: str, streng: bool = True) -> str:
        fd, name = tempfile.mkstemp(suffix=".sql", prefix="wegwerf122_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(sql)
            argv = [str(self.p.psql), "-h", "127.0.0.1", "-p", str(self.p.port), "-U", "postgres", "-d", "postgres",
                    "-X", "-q", "-tA", "-f", name]
            if streng:
                argv[1:1] = ["-v", "ON_ERROR_STOP=1"]
            r = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=120,
                               env={k: v for k, v in os.environ.items() if not k.startswith("PG")})
        finally:
            os.unlink(name)
        if r.returncode != 0:
            raise RuntimeError(f"psql failed: {r.stderr.strip()[:500]}")
        return r.stdout

    def wert(self, aufbau: str, ausdruck: str) -> str:
        """In einer Transaktion mit ROLLBACK: aufbau ausfuehren, dann den Wert von ausdruck lesen."""
        aus = self.roh(f"BEGIN;\n{aufbau}\nSELECT 'wert=' || coalesce(({ausdruck})::text, 'NULL');\nROLLBACK;\n")
        treffer = re.findall(r"^wert=(.*)$", aus, re.MULTILINE)
        assert treffer, aus
        return treffer[-1]


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg122") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        p.ausfuehren(UNTERBAU.read_text(encoding="utf-8"))
        for datei in _kette():
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        g = _Pg(p)
        vorher = g.wert("", f"(SELECT md5(prosrc) FROM pg_proc WHERE oid = '{HUELLE}'::regprocedure)")
        p.ausfuehren(M122.read_text(encoding="utf-8"))
        p.ausfuehren(M122.read_text(encoding="utf-8"))          # wiederholbar
        p.ausfuehren(AUFBAU)
        g.vorher = vorher
        yield g
    assert not (ordner / "postmaster.pid").exists()


AUFBAU = (
    "INSERT INTO marketing.mandanten (id, name, aktiv) VALUES ('marke_a', 'Marke A', false), "
    "('marke_b', 'Marke B', false);\n"
    "INSERT INTO marketing.kampagnen (mandant, name, zielgruppe, von, bis, status, kernbotschaft) VALUES "
    "('marke_a', 'Herbst', 'oeffentlich', current_date - 3, current_date + 7, 'laeuft', 'Kern der Kampagne');\n")


def _eintrag(titel: str, art: str = "post", mandant: str = "marke_a", notiz: str = "Notiz") -> str:
    """SQL, das einen faelligen Eintrag anlegt (heute, geplant, laufende Kampagne der Marke A)."""
    return ("INSERT INTO marketing.kampagnen_plan (mandant, datum, art, titel, notiz, status, angelegt_von, kampagne) "
            f"SELECT '{mandant}', (now() AT TIME ZONE 'Europe/Berlin')::date, '{art}', '{titel}', '{notiz}', "
            "'geplant', 'betreiber', k.id FROM marketing.kampagnen k WHERE k.mandant = 'marke_a';\n")


def _plan(titel: str) -> str:
    return f"(SELECT id FROM marketing.kampagnen_plan WHERE titel = '{titel}')"


def _dok(verhaeltnis: str = "1:1") -> str:
    return "'" + json.dumps(kanaele.bildbeitrag_dokument("Probe", "Text", verhaeltnis)).replace("'", "''") + "'::jsonb"


def _anlegen(titel: str, verhaeltnis: str = "1:1", mandant: str = "marke_a") -> str:
    return f"SELECT marketing.verteiler_bildbeitrag_anlegen('{mandant}', 'Probe', {_dok(verhaeltnis)}, {_plan(titel)});\n"


def _auftrag(titel: str) -> str:
    return ("(SELECT b.id FROM marketing.bild_auftraege b JOIN marketing.kampagnen_plan p ON p.inhalt = b.inhalt "
            f"WHERE p.titel = '{titel}')")


@pytest.mark.parametrize("verhaeltnis", kanaele.BILD_VERHAELTNISSE)
def test_122_bildbeitrag_anlegen_und_einsetzen(pg, verhaeltnis):
    t = f"Einsetzen {verhaeltnis}"
    aufbau = (_eintrag(t) + _anlegen(t, verhaeltnis)
              + "SELECT marketing.pult_bild_naechster('10 minutes'::interval);\n")
    a = _auftrag(t)
    assert pg.wert(aufbau, f"marketing.pult_bild_datei_fehler({a}, 'bild')") == "NULL"
    einsetzen = aufbau + (f"SELECT marketing.pult_bild_einsetzen({a}, "
                          "'{\"bild\":\"medien:nl-0123abcd-bild.jpg\"}', 'Probe', '{}');\n")
    i = f"(SELECT inhalt FROM marketing.kampagnen_plan WHERE titel = '{t}')"
    assert pg.wert(einsetzen, f"(SELECT art || '|' || status FROM marketing.inhalte WHERE id = {i})") == "post|entwurf"
    assert pg.wert(einsetzen, f"(SELECT max(fassung) FROM marketing.inhalt_fassungen WHERE inhalt = {i})") == "2"
    assert pg.wert(einsetzen, f"(SELECT bloecke #>> '{{bild,data,props,url}}' FROM marketing.inhalt_fassungen "
                              f"WHERE inhalt = {i} AND fassung = 2)") == "medien:nl-0123abcd-bild.jpg"
    assert pg.wert(einsetzen, f"(SELECT status || '|' || befund FROM marketing.bild_auftraege WHERE id = {a})") \
        == "fertig|Probe"


def test_122_zweites_anlegen_fuer_denselben_eintrag_scheitert(pg):
    with pytest.raises(RuntimeError, match="Bildbeitrag: Der Eintrag hat schon einen Inhalt"):
        pg.wert(_eintrag("Zweimal") + _anlegen("Zweimal") + _anlegen("Zweimal"), "1")


@pytest.mark.parametrize("mandant, art, grund", [
    ("marke_b", "post", "anderen Marke"), ("marke_a", "newsletter", "Nur fuer Eintraege der Art post")])
def test_122_anlegen_lehnt_fremde_marke_und_art_ab(pg, mandant, art, grund):
    with pytest.raises(RuntimeError, match=grund):
        pg.wert(_eintrag("Fremd", art=art) + _anlegen("Fremd", mandant=mandant), "1")


def test_122_huelle_ruft_original_fuer_newsletter(pg):
    aufbau = (
        "INSERT INTO marketing.inhalte (mandant, art, titel) VALUES ('marke_a', 'newsletter', 'Brief');\n"
        "INSERT INTO marketing.inhalt_fassungen (inhalt, fassung, felder, layout, layout_fassung, urheber, format, "
        "bloecke) SELECT id, 1, '{\"betreff\":\"Brief\",\"vorschautext\":\"\"}', 'dunkel', "
        "(SELECT fassung FROM marketing.layout_vorlagen WHERE name = 'dunkel'), 'betreiber', 'bloecke', "
        f"{_dok()} FROM marketing.inhalte WHERE titel = 'Brief';\n"
        "SELECT marketing.pult_bild_auftrag(id, NULL, true, '', 'system') FROM marketing.inhalte WHERE titel = 'Brief';\n"
        "SELECT marketing.pult_bild_naechster('10 minutes'::interval);\n"
        "CREATE TEMP TABLE _e AS SELECT marketing.pult_bild_einsetzen(b.id, "
        "'{\"bild\":\"medien:nl-4567abcd-bild.jpg\"}', '') AS j FROM marketing.bild_auftraege b "
        "JOIN marketing.inhalte i ON i.id = b.inhalt WHERE i.titel = 'Brief';\n")
    assert pg.wert(aufbau, "(SELECT j->>'fassung' FROM _e)") == "2"
    assert pg.wert(aufbau, "(SELECT f.urheber || '|' || (f.bloecke #>> '{bild,data,props,url}') "
                           "FROM marketing.inhalt_fassungen f JOIN marketing.inhalte i ON i.id = f.inhalt "
                           "WHERE i.titel = 'Brief' AND f.fassung = 2)") == "agent|medien:nl-4567abcd-bild.jpg"
    # dieselbe Funktion wie vor 122 traegt den Newsletter-Weg
    assert pg.wert("", f"(SELECT md5(prosrc) FROM pg_proc WHERE oid = '{VOR122}'::regprocedure)") == pg.vorher


def test_122_rueckweg_stellt_original_her(pg):
    ohne = RUECKWEG.read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", "")
    assert pg.wert(ohne, f"(SELECT md5(prosrc) FROM pg_proc WHERE oid = '{HUELLE}'::regprocedure)") == pg.vorher
    assert pg.wert(ohne, f"to_regprocedure('{NEU}') IS NULL AND to_regprocedure('{VOR122}') IS NULL") == "true"
    # danach laesst sich 122 wieder einspielen
    neu = ohne + M122.read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", "")
    assert pg.wert(neu, f"to_regprocedure('{NEU}') IS NOT NULL") == "true"


def test_122_rueckweg_verwirft_wartende_bildauftraege_und_behaelt_inhalte(pg):
    ohne = RUECKWEG.read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", "")
    aufbau = _eintrag("Rueck") + _anlegen("Rueck") + ohne
    assert pg.wert(aufbau, f"(SELECT status FROM marketing.bild_auftraege WHERE id = {_auftrag('Rueck')})") \
        == "verworfen"
    assert pg.wert(aufbau, "(SELECT count(*) FROM marketing.inhalte i JOIN marketing.kampagnen_plan p "
                           "ON p.inhalt = i.id WHERE p.titel = 'Rueck')") == "1"


def test_122_post_taucht_nicht_in_newsletter_listen_auf(pg):
    aufbau = _eintrag("Liste") + _anlegen("Liste")
    i = "(SELECT inhalt FROM marketing.kampagnen_plan WHERE titel = 'Liste')"
    assert pg.wert(aufbau, f"(SELECT count(*) FROM jsonb_array_elements(marketing.pult_seite_kompositionen("
                           f"'marke_a', NULL)) e WHERE (e->>'inhalt')::uuid = {i})") == "0"
    # die Liste des Pults fuer art = newsletter (api/pult.inhalte) und die Freigabe-Liste filtern nach Art
    assert pg.wert(aufbau, f"(SELECT count(*) FROM marketing.inhalte i WHERE i.mandant = 'marke_a' "
                           f"AND i.art = 'newsletter' AND i.id = {i})") == "0"
    # der Newsletter-Editor kann den Bildbeitrag nicht speichern
    with pytest.raises(RuntimeError, match="Bloecke gibt es nur fuer Newsletter"):
        pg.wert(aufbau + f"SELECT marketing.pult_bloecke_speichern({i}, 1, 'x', '', {_dok()}, 'agent', false);", "1")


def test_122_verify_laeuft_gruen(pg):
    pg.ausfuehren(zusammensetzen([str(VERIFY)]))


def test_122_verify_080_bleibt_gruen(pg):
    pg.ausfuehren(zusammensetzen([str(DB / "verify_080.sql")]))


# ---------------------------------------------------------------- API gegen den Wegwerf-Postgres

@pytest.fixture
def api(pg, monkeypatch, tmp_path):
    """Die echten Routen; sync._db spricht mit dem Wegwerf-Postgres (jede Anfrage eine eigene Transaktion)."""
    from fastapi.testclient import TestClient

    from spaces.marketing.api import server
    from spaces.marketing.sync import _db
    monkeypatch.setattr(_db, "_run_psql", lambda sql, container=None, streng=False: pg.roh(sql, streng))
    monkeypatch.setenv("MARKETING_BILD_KEY", "bild-k")
    monkeypatch.setenv("MARKETING_BILD_ORDNER", str(tmp_path))
    monkeypatch.delenv("MARKETING_MEDIEN_ORDNER", raising=False)
    monkeypatch.setattr(server, "API_KEY", "api-k")
    monkeypatch.setenv("MARKETING_VERTEILER", "an")
    monkeypatch.setenv("MARKETING_KALENDER", "an")
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(
        {"marke_a": {"kanaele": ["bluesky_post", "mastodon_post"], "link": "https://example.invalid/a",
                     "bild": "1:1"}}))
    monkeypatch.setenv("MARKETING_VERTEILER_AB", "2026-01-01T00:00:00+00:00")
    monkeypatch.setenv("MARKETING_VERTEILER_TAG_JE_MARKE", "20")
    c = TestClient(server.app)
    c.headers.update({"X-Bild-Key": "bild-k"})
    c.ordner = tmp_path
    return c


def test_122_api_bildbeitrag_von_kalender_bis_abgabe(pg, api):
    """Kalender legt an und erledigt, der Bild-Arbeiter setzt ein, der Verteiler bietet das Stueck mit Bild an und
    gibt einen Versandauftrag ab - alles gegen die echte Kette."""
    pg.roh(_eintrag("Ganz", notiz="Notiz zum Bild"))
    pid = pg.roh("SELECT id FROM marketing.kampagnen_plan WHERE titel = 'Ganz';").strip()
    eintraege = api.get("/api/verteiler/arbeiter/kalender/faellig?limit=10").json()["eintraege"]
    assert any(e["id"] == pid and e["bild"] == "1:1" for e in eintraege)
    r = api.post(f"/api/verteiler/arbeiter/kalender/{pid}/bild").json()
    assert r["ok"] is True, r
    iid = r["inhalt"]
    assert pg.roh(f"SELECT status || '|' || inhalt FROM marketing.kampagnen_plan WHERE id = '{pid}';").strip() \
        == f"erledigt|{iid}"
    assert "Automatisch ausgefuehrt am" in pg.roh(f"SELECT notiz FROM marketing.kampagnen_plan WHERE id = '{pid}';")
    assert api.post(f"/api/verteiler/arbeiter/kalender/{pid}/bild").json() == {"ok": False, "grund": "nicht_faellig"}
    assert not any(e["id"] == pid for e in api.get("/api/verteiler/arbeiter/kalender/faellig?limit=10").json()[
        "eintraege"])
    # Bild-Arbeiter: naechster, Datei, fertig
    a = api.post("/api/bilder/arbeiter/naechster").json()["auftrag"]
    assert a["inhalt"] == iid
    name = f"nl-{a['id'][:8]}-bild.jpg"
    (api.ordner / name).write_bytes(b"\xff\xd8\xff" + b"0" * 4000)
    e = api.post(f"/api/bilder/arbeiter/{a['id']}/fertig", json={"ergebnis": {"bild": name}, "befund": "Probe"})
    assert e.status_code == 200 and e.json()["eingesetzt"] == ["bild"], e.text
    st = next(s for s in api.get("/api/verteiler/arbeiter/stuecke?limit=10").json()["stuecke"]
              if s["kennung"] == iid)
    assert st["art"] == "bildbeitrag" and st["medium"] == {"name": name, "art": "bild", "bytes": 4003}
    assert [k["kanal"] for k in st["kanaele"]] == ["bluesky_post", "mastodon_post"]
    r = api.post("/api/verteiler/arbeiter/abgeben", json={"art": "bildbeitrag", "kennung": iid,
                                                         "kanal": "bluesky_post", "nachricht": "Kurz.",
                                                         "betreff": "Probe"}).json()
    assert r["ok"] is True, r
    zeile = pg.roh(f"SELECT kanal || '|' || medien_datei || '|' || quelle FROM marketing.versandauftraege "
                   f"WHERE quelle = 'verteiler:marke_a:bildbeitrag:{iid}';").strip()
    assert zeile == f"bluesky_post|{name}|verteiler:marke_a:bildbeitrag:{iid}"
    # zweite Abgabe fuer denselben Kanal: schon da; das Stueck nennt nur noch Mastodon
    assert api.post("/api/verteiler/arbeiter/abgeben", json={"art": "bildbeitrag", "kennung": iid,
                                                             "kanal": "bluesky_post", "nachricht": "Kurz.",
                                                             "betreff": "Probe"}).json() == {
        "ok": False, "grund": "schon_da"}
    st = next(s for s in api.get("/api/verteiler/arbeiter/stuecke?limit=10").json()["stuecke"]
              if s["kennung"] == iid)
    assert [k["kanal"] for k in st["kanaele"]] == ["mastodon_post"]


def test_122_api_textbeitrag_gegen_echte_kette(pg, api, monkeypatch):
    """Task 3 gegen die echte Kette: Stueck, Abgabe je Kanal, Abschluss setzt erledigt."""
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(
        {"marke_a": {"kanaele": ["bluesky_post", "mastodon_post"], "link": "https://example.invalid/a"}}))
    pg.roh(_eintrag("Text", notiz="Notiz zum Text"))
    pid = pg.roh("SELECT id FROM marketing.kampagnen_plan WHERE titel = 'Text';").strip()
    st = next(s for s in api.get("/api/verteiler/arbeiter/stuecke?limit=10").json()["stuecke"]
              if s["kennung"] == pid)
    assert st["art"] == "textbeitrag" and "Kern der Kampagne" in st["texte"]["text_lang"]
    assert api.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "textbeitrag", "kennung": pid}).json() \
        == {"ok": False, "grund": "offen"}
    for k in st["kanaele"]:
        r = api.post("/api/verteiler/arbeiter/abgeben", json={"art": "textbeitrag", "kennung": pid,
                                                             "kanal": k["kanal"], "nachricht": "Ein Text.",
                                                             "betreff": "Text"}).json()
        assert r["ok"] is True, r
    r = api.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "textbeitrag", "kennung": pid}).json()
    assert r == {"ok": True, "stand": "erledigt"}
    assert pg.roh(f"SELECT status FROM marketing.kampagnen_plan WHERE id = '{pid}';").strip() == "erledigt"
