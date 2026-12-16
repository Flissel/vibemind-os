"""Video-Setup je Marke: die SQL-Aufrufe von api/video_setup.py gegen 117 am Wegwerf-Postgres.

Die anderen Tests ersetzen die Datenbank (FalscheDB) und fangen einen falsch geformten Aufruf nicht. Hier laufen die
echten Funktionen des Moduls; nur _db._run_psql zeigt auf einen Wegwerf-Postgres im tmp-Ordner (nur 127.0.0.1, freier
Port, eigener Server: die Live-Tests in test_migration_117*.py merken nichts davon). Kette wie test_migration_117 bis
116, Firmen wie dort, dann zwei Vorlagen: ohne117 (Stand vor 117) und postgres (mit 117). Jeder Test bekommt eine
frische Datenbank als Kopie einer Vorlage. Uebersprungen ohne MARKETING_TEST_PG_BIN. Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import itertools
import json
import os
import subprocess
from pathlib import Path

import pytest
from fastapi import HTTPException

from spaces.marketing.api import video_setup as vs
from spaces.marketing.sync import _db
from spaces.marketing.tests import test_migration_117 as t117
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, _umgebung, wegwerf_postgres

BK = "bild-k"
STIMME_EINS, STIMME_ZWEI = "AbCdEfGh1234", "ZyXwVu987654"
PROBE = "https://storage.googleapis.com/probe/eins.mp3"
_nummer = itertools.count(1)


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pgvs") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (t117.UNTERBAU_112, t117.UNTERBAU_117, t117.M096, t117.M098, t117.M099, t117.M100, t117.M101,
                      t117.M102, t117.M106, t117.M112, t117.M115, t117.M116):
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        p.ausfuehren(t117.FIRMEN)
        p.ausfuehren("CREATE DATABASE ohne117 TEMPLATE postgres;")
        p.ausfuehren(t117.M117.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


def _db_umlenken(monkeypatch, pg, vorlage: str) -> None:
    """Frische Datenbank aus der Vorlage; _db._run_psql spricht nur noch mit ihr (wie das echte: stdin, -tA, streng
    mit ON_ERROR_STOP, Fehler als RuntimeError 'psql failed: ...')."""
    name = f"probe_{next(_nummer)}"
    pg.ausfuehren(f"CREATE DATABASE {name} TEMPLATE {vorlage};")

    def run_psql(sql: str, container, streng: bool = False) -> str:
        argv = [str(pg.psql), "-h", "127.0.0.1", "-p", str(pg.port), "-U", "postgres", "-d", name, "-X"]
        if streng:
            argv += ["-v", "ON_ERROR_STOP=1"]
        r = subprocess.run(argv + ["-tA", "-f", "-"], input=sql, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, env=_umgebung())
        if r.returncode != 0:
            raise RuntimeError(f"psql failed: {r.stderr.strip()[:500]}")
        return r.stdout
    monkeypatch.setattr(_db, "_run_psql", run_psql)
    monkeypatch.setenv("MARKETING_BILD_KEY", BK)


@pytest.fixture
def live(pg, monkeypatch):
    _db_umlenken(monkeypatch, pg, "postgres")
    return pg


@pytest.fixture
def ohne_117(pg, monkeypatch):
    _db_umlenken(monkeypatch, pg, "ohne117")
    return pg


def _abgelehnt(aufruf, status: int = 422) -> str:
    with pytest.raises(HTTPException) as e:
        aufruf()
    assert e.value.status_code == status, e.value.detail
    return e.value.detail


def _zeile(sql: str) -> dict | None:
    return _db.query_one(sql, streng=True)


def _melden() -> None:
    assert vs.konto_stimmen_melden({"stimmen": [
        {"kennung": STIMME_EINS, "name": "Eins " + "x" * 80, "art": "premade", "sprache": "de", "probe": PROBE},
        {"kennung": STIMME_ZWEI, "name": "Zwei", "art": "", "sprache": None}]}, x_bild_key=BK) == \
        {"ok": True, "anzahl": 2}
    assert vs.ordner_melden({"bild": ["bilder_a", "Bilder A", "bilder_b"], "code": ["code_a"]}, x_bild_key=BK) == \
        {"ok": True, "bild": 2, "code": 1}
    assert vs.foliensaetze_melden({"saetze": [
        {"name": "erklaer_kurz", "format": "erklaervideo", "fuehrt_zu": "Erklärvideo, drei Teile"}]},
        x_bild_key=BK) == {"ok": True, "anzahl": 1}


# --- ohne 117 ----------------------------------------------------------------------------------------------------------

def test_ohne_117(ohne_117):
    assert vs.lesen("vibemind")["eingerichtet"] is False
    assert vs.fuer_arbeit("vibemind") is None
    assert vs.setup_ohne_werk("vibemind", x_bild_key=BK) == {"setup": None}
    # kein roher Text der Datenbank nach aussen
    assert _abgelehnt(lambda: vs.speichern("vibemind", {}, "Betreiber"), 503) == vs._NICHT_ERREICHBAR


# --- Lesen und Melden ----------------------------------------------------------------------------------------------------

def test_lesen_leer_dann_mit_meldungen(live):
    leer = vs.lesen("vibemind")
    assert leer["eingerichtet"] is True and leer["setup"]["foliensatz"] is None and leer["setup"]["hinweise"] == []
    assert [f["kennung"] for f in leer["figuren"]["waehlbar"]] == ["tux"]
    assert leer["auswahl"] == {"stimmen": [], "bild_ordner": [], "code_ordner": [], "foliensaetze": []}
    _melden()
    a = vs.lesen("vibemind")["auswahl"]
    assert a["stimmen"] == [
        {"kennung": STIMME_EINS, "name": ("Eins " + "x" * 80)[:60], "art": "premade", "sprache": "de",
         "hoerprobe": True},
        {"kennung": STIMME_ZWEI, "name": "Zwei", "art": "", "sprache": "", "hoerprobe": False}]
    assert a["bild_ordner"] == ["bilder_a", "bilder_b"] and a["code_ordner"] == ["code_a"]
    assert a["foliensaetze"] == [{"name": "erklaer_kurz", "format": "erklaervideo",
                                  "fuehrt_zu": "Erklärvideo, drei Teile"}]
    # die Adresse der Hoerprobe liegt in der Datenbank, aber nie in der Antwort
    assert _zeile(f"SELECT angaben->>'probe' AS p FROM marketing.video_gemeldet WHERE kennung = '{STIMME_EINS}'") \
        == {"p": PROBE}
    assert "https" not in json.dumps(vs.lesen("vibemind"))


def test_meldungen_ersetzen_und_ablehnen(live):
    _melden()
    assert vs.ordner_melden({"bild": [], "code": ["code_b"]}, x_bild_key=BK) == {"ok": True, "bild": 0, "code": 1}
    a = vs.lesen("vibemind")["auswahl"]
    assert a["bild_ordner"] == [] and a["code_ordner"] == ["code_b"]
    # ein ungueltiger Eintrag lehnt die ganze Meldung ab, die alte Liste bleibt
    satz = _abgelehnt(lambda: vs.konto_stimmen_melden({"stimmen": [{"kennung": STIMME_EINS}, {"kennung": "kurz"}]},
                                                      x_bild_key=BK))
    assert satz == "Meldung: Ungültiger Eintrag."
    assert len(vs.lesen("vibemind")["auswahl"]["stimmen"]) == 2
    # Hoerprobe nur https (die Datenbank prueft das Schema)
    satz = _abgelehnt(lambda: vs.konto_stimmen_melden(
        {"stimmen": [{"kennung": STIMME_EINS, "probe": "http://storage.googleapis.com/x.mp3"}]}, x_bild_key=BK))
    assert satz == "Meldung: Ungültiger Eintrag."
    # falsch geformte Ordner-Meldung aendert nichts
    _abgelehnt(lambda: vs.ordner_melden({"code": []}, x_bild_key=BK))
    assert vs.lesen("vibemind")["auswahl"]["code_ordner"] == ["code_b"]


# --- Speichern ---------------------------------------------------------------------------------------------------------

def test_speichern_gueltig(live):
    _melden()
    s = vs.speichern("vibemind", {"foliensatz": "erklaer_kurz", "figur": "tux", "stimme": f"konto:{STIMME_EINS}",
                                  "bild_ordner": ["bilder_b", "bilder_a"], "code_ordner": []}, "Betreiber")
    assert s["foliensatz"] == "erklaer_kurz" and s["figur"]["kennung"] == "tux"
    assert s["stimme"] == f"konto:{STIMME_EINS}" and s["bild_ordner"] == ["bilder_a", "bilder_b"]
    assert vs.lesen("vibemind")["setup"] == s and vs.fuer_arbeit("vibemind") == s
    assert vs.setup_ohne_werk("vibemind", x_bild_key=BK) == {"setup": s}
    # "" heisst Vorgabe, ohne_figur ohne Figur
    s = vs.speichern("vibemind", {"foliensatz": "", "figur": None, "ohne_figur": True, "stimme": "standard"},
                     "Betreiber")
    assert s["foliensatz"] is None and s["figur"] is None and s["ohne_figur"] is True and s["stimme"] == "standard"
    assert s["bild_ordner"] == []
    assert _zeile("SELECT geaendert_von FROM marketing.video_setup WHERE mandant = 'vibemind'") == \
        {"geaendert_von": "Betreiber"}


@pytest.mark.parametrize("mandant, werte, satz", [
    ("vibemind", {"foliensatz": "fremd"}, "Video-Setup: Unbekannter Foliensatz."),
    ("vibemind", {"figur": "gibtsnicht"}, "Video-Setup: Diese Figur ist für die Marke nicht wählbar."),
    ("vibemind", {"figur": "tux", "ohne_figur": True}, "Video-Setup: Entweder eine Figur oder ohne Figur."),
    ("vibemind", {"stimme": "konto:Unbekannt1234"}, "Video-Setup: Unbekannte Stimme."),
    ("vibemind", {"bild_ordner": ["Bilder A"]}, "Video-Setup: Ungültiger Ordner-Name."),
    ("vibemind", {"code_ordner": [f"code_{i}" for i in range(21)]}, "Video-Setup: Höchstens 20 Ordner je Art."),
    ("acme", {}, "Unbekannte oder inaktive Marke"),
])
def test_speichern_ungueltig_mit_satz(live, mandant, werte, satz):
    assert _abgelehnt(lambda: vs.speichern(mandant, werte, "Betreiber")) == satz
    assert _zeile(f"SELECT count(*)::int AS n FROM marketing.video_setup WHERE mandant = '{mandant}'") == {"n": 0}


# --- Skill, Vorschlag, Fremdschluessel ---------------------------------------------------------------------------------

def test_skill_setzen_und_loeschen(live):
    r = vs.skill_setzen("vibemind", {"format": "reel", "skill": "reel_kurz"}, x_bild_key=BK)
    assert r["setup"]["skills"] == {"reel": "reel_kurz"}
    assert vs.skill_setzen("vibemind", {"format": "reel", "skill": None}, x_bild_key=BK)["setup"]["skills"] == {}
    assert _abgelehnt(lambda: vs.skill_setzen("vibemind", {"format": "reel", "skill": "standard"},
                                              x_bild_key=BK)) == "Video-Setup: Ungültiger Skill-Name."
    assert _abgelehnt(lambda: vs.skill_setzen("vibemind", {"format": "film", "skill": "x"},
                                              x_bild_key=BK)) == "Video-Setup: Unbekanntes Format."


def test_vorschlag_anlegen(live):
    vid = vs.figur_vorschlag({"mandant": "vibemind", "beschreibung": "Eine Eule", "wozu": "Erklärvideos",
                              "preis_hinweis": None}, x_bild_key=BK)["id"]
    offen = vs.lesen("vibemind")["figuren"]["vorschlaege"]
    assert [(v["id"], v["beschreibung"], v["wozu"], v["preis_hinweis"], v["von"]) for v in offen] == \
        [(vid, "Eine Eule", "Erklärvideos", "", "Agent")]
    assert _abgelehnt(lambda: vs.figur_vorschlag({"mandant": "vibemind", "beschreibung": "  "}, x_bild_key=BK)) == \
        "Figuren: Ungültiger Vorschlag."


def test_fremdschluessel_der_figur_wird_satz(live):
    # eine Wahl, deren Figur im selben Augenblick geloescht wird, scheitert am Fremdschluessel (23503); nachgestellt
    # ueber eine Hilfsfunktion, die eine unbekannte Figur eintraegt
    _db._run_psql("CREATE FUNCTION public.fk_probe() RETURNS jsonb LANGUAGE sql AS $$ INSERT INTO "
                  "marketing.video_setup (mandant, figur, geaendert_von) VALUES ('markeb', 'gibtsnicht', 'x') "
                  "RETURNING '{}'::jsonb $$", None, streng=True)
    assert _abgelehnt(lambda: vs._schreiben_117(lambda: "SELECT public.fk_probe() AS s")) == vs.FIGUR_NICHT_WAEHLBAR
    # jeder andere Fehler der Datenbank: 503 ohne ihren Text
    assert _abgelehnt(lambda: vs._schreiben_117(lambda: "SELECT 1/0 AS s"), 503) == vs._NICHT_ERREICHBAR
