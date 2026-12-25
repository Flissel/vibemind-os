"""Video-Setup je Marke: die SQL-Aufrufe von api/video_setup.py gegen 117 am Wegwerf-Postgres (auch Figuren und die
Adresse der Hoerprobe; der Abruf selbst laeuft ueber ein nachgebautes oeffnen, nie ins Netz).

Die anderen Tests ersetzen die Datenbank (FalscheDB) und fangen einen falsch geformten Aufruf nicht. Hier laufen die
echten Funktionen des Moduls; nur _db._run_psql zeigt auf einen Wegwerf-Postgres im tmp-Ordner (nur 127.0.0.1, freier
Port, eigener Server: die Live-Tests in test_migration_117*.py merken nichts davon). Kette wie test_migration_117 bis
116, Firmen wie dort, dann zwei Vorlagen: ohne117 (Stand vor 117) und postgres (mit 117). Jeder Test bekommt eine
frische Datenbank als Kopie einer Vorlage. Uebersprungen ohne MARKETING_TEST_PG_BIN. Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import io
import itertools
import json
import os
import subprocess
from pathlib import Path

import pytest
from fastapi import HTTPException
from PIL import Image

from spaces.marketing.api import medienablage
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
        {"name": "erklaer_kurz", "format": "erklaervideo", "fuehrt_zu": "Erklärvideo, drei Teile",
         "mandant": "allgemein"}]}, x_bild_key=BK) == {"ok": True, "anzahl": 1}


def _zuteilen(mandant: str, bild: list[str], code: list[str]) -> None:
    """Ordner zuteilen wie beim Ausrollen (von Hand, die API hat keinen Weg dafuer)."""
    _db._run_psql(f"SELECT marketing.video_setup_ordner_zuteilen('{mandant}', ARRAY{bild}::text[], "
                  f"ARRAY{code}::text[], 'Ausrollen');", None, streng=True)


# --- ohne 117 ----------------------------------------------------------------------------------------------------------

def test_ohne_117(ohne_117):
    assert vs.lesen("vibemind")["eingerichtet"] is False
    assert vs.fuer_arbeit("vibemind") is None
    assert vs.setup_ohne_werk("vibemind", x_bild_key=BK) == {"setup": None}
    # kein roher Text der Datenbank nach aussen
    assert _abgelehnt(lambda: vs.speichern("vibemind", {}, "Betreiber"), 503) == vs._NICHT_ERREICHBAR


def test_fuer_arbeit_marke_ohne_zuteilung_leere_ordner(live):
    """Fix-Welle W1: eine Marke ohne Zeile und ohne Zuteilung liest sich lesbar mit leeren Ordnern (keine), nicht als
    nicht lesbar und nicht als None."""
    s = vs.fuer_arbeit("markeb")
    assert isinstance(s, dict) and "nicht_lesbar" not in s
    assert s["bild_ordner"] == [] and s["code_ordner"] == [] and s["hinweise"] == [] and s["figuren_gesperrt"] == []
    assert vs.setup_ohne_werk("markeb", x_bild_key=BK) == {"setup": s}
    # Video-Setup-Anschluss, Teil 2: nie zugeteilt; leer zugeteilt ist eine Zuteilung (bewusst keine)
    assert s["ordner_zugeteilt"] is False
    _zuteilen("markeb", [], [])
    s = vs.fuer_arbeit("markeb")
    assert s["ordner_zugeteilt"] is True and s["bild_ordner"] == [] and s["code_ordner"] == []


def test_fuer_arbeit_lesefehler_nicht_lesbar(live):
    """Fix-Welle W1: 117 ist da, das Lesen scheitert (nachgestellt: die Funktion teilt durch null). fuer_arbeit gibt
    das Zeichen nicht_lesbar, die Route 503 ohne den Text der Datenbank."""
    _db._run_psql("CREATE OR REPLACE FUNCTION marketing.video_setup_lesen(p_mandant text) RETURNS jsonb "
                  "LANGUAGE sql AS $$ SELECT to_jsonb(1 / 0) $$", None, streng=True)
    assert vs.fuer_arbeit("vibemind") == {"nicht_lesbar": True}
    assert _abgelehnt(lambda: vs.setup_ohne_werk("vibemind", x_bild_key=BK), 503) == vs._NICHT_ERREICHBAR


def test_lesen_gesperrte_figur_des_hauses(live):
    """Fix-Welle W2: tux gehoert markeb und ist nicht freigegeben: vibemind sieht die Kennung in figuren_gesperrt,
    markeb nicht; der Besitzer steht nie in der Antwort."""
    _db._run_psql("SELECT marketing.video_figur_besitzer_setzen('tux', 'markeb', false, 'Betreiber');", None,
                  streng=True)
    s = vs.fuer_arbeit("vibemind")
    assert s["figuren_gesperrt"] == ["tux"] and "markeb" not in json.dumps(s)
    assert vs.fuer_arbeit("markeb")["figuren_gesperrt"] == []
    assert vs.lesen("vibemind")["setup"]["figuren_gesperrt"] == ["tux"]


# --- Lesen und Melden ----------------------------------------------------------------------------------------------------

def test_lesen_leer_dann_mit_meldungen(live):
    leer = vs.lesen("vibemind")
    assert leer["eingerichtet"] is True and leer["setup"]["foliensatz"] is None and leer["setup"]["hinweise"] == []
    assert [f["kennung"] for f in leer["figuren"]["waehlbar"]] == ["tux"]
    assert leer["auswahl"] == {"stimmen": [], "foliensaetze": []}
    _melden()
    a = vs.lesen("vibemind")["auswahl"]
    assert a["stimmen"] == [
        {"kennung": STIMME_EINS, "name": ("Eins " + "x" * 80)[:60], "art": "premade", "sprache": "de",
         "hoerprobe": True},
        {"kennung": STIMME_ZWEI, "name": "Zwei", "art": "", "sprache": "", "hoerprobe": False}]
    assert a["foliensaetze"] == [{"name": "erklaer_kurz", "format": "erklaervideo",
                                  "fuehrt_zu": "Erklärvideo, drei Teile"}]
    # gemeldete Ordner stehen nicht in der Antwort; nur zugeteilte, und die im Setup
    assert set(a) == {"stimmen", "foliensaetze"} and "bilder_a" not in json.dumps(vs.lesen("vibemind"))
    _zuteilen("vibemind", ["bilder_b"], [])
    assert vs.lesen("vibemind")["setup"]["bild_ordner"] == ["bilder_b"]
    assert "bilder_a" not in json.dumps(vs.lesen("vibemind"))
    # die Adresse der Hoerprobe liegt in der Datenbank, aber nie in der Antwort
    assert _zeile(f"SELECT angaben->>'probe' AS p FROM marketing.video_gemeldet WHERE kennung = '{STIMME_EINS}'") \
        == {"p": PROBE}
    assert "https" not in json.dumps(vs.lesen("vibemind"))


def test_meldungen_ersetzen_und_ablehnen(live):
    _melden()
    gemeldet = ("SELECT coalesce(string_agg(art || ':' || kennung, ',' ORDER BY art, kennung), '') AS o "
                "FROM marketing.video_gemeldet WHERE art IN ('bild_ordner', 'code_ordner')")
    assert vs.ordner_melden({"bild": [], "code": ["code_b"]}, x_bild_key=BK) == {"ok": True, "bild": 0, "code": 1}
    assert _zeile(gemeldet) == {"o": "code_ordner:code_b"}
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
    assert _zeile(gemeldet) == {"o": "code_ordner:code_b"}


# --- Speichern ---------------------------------------------------------------------------------------------------------

def test_speichern_gueltig(live):
    _melden()
    _zuteilen("vibemind", ["bilder_b", "bilder_a"], [])
    s = vs.speichern("vibemind", {"foliensatz": "erklaer_kurz", "figur": "tux", "stimme": f"konto:{STIMME_EINS}"},
                     "Betreiber")
    assert s["foliensatz"] == "erklaer_kurz" and s["figur"]["kennung"] == "tux"
    assert s["stimme"] == f"konto:{STIMME_EINS}" and s["bild_ordner"] == ["bilder_a", "bilder_b"]
    # fuer_arbeit sagt dazu, ob Ordner zugeteilt sind (Video-Setup-Anschluss, Teil 2); die Markenseite nicht
    assert vs.lesen("vibemind")["setup"] == s and vs.fuer_arbeit("vibemind") == {**s, "ordner_zugeteilt": True}
    assert vs.setup_ohne_werk("vibemind", x_bild_key=BK) == {"setup": {**s, "ordner_zugeteilt": True}}
    # "" heisst Vorgabe, ohne_figur ohne Figur; die zugeteilten Ordner bleiben
    s = vs.speichern("vibemind", {"foliensatz": "", "figur": None, "ohne_figur": True, "stimme": "standard"},
                     "Betreiber")
    assert s["foliensatz"] is None and s["figur"] is None and s["ohne_figur"] is True and s["stimme"] == "standard"
    assert s["bild_ordner"] == ["bilder_a", "bilder_b"]
    assert _zeile("SELECT geaendert_von FROM marketing.video_setup WHERE mandant = 'vibemind'") == \
        {"geaendert_von": "Betreiber"}


@pytest.mark.parametrize("mandant, werte, satz", [
    ("vibemind", {"foliensatz": "fremd"}, "Video-Setup: Unbekannter Foliensatz."),
    ("vibemind", {"figur": "gibtsnicht"}, "Video-Setup: Diese Figur ist für die Marke nicht wählbar."),
    ("vibemind", {"figur": "tux", "ohne_figur": True}, "Video-Setup: Entweder eine Figur oder ohne Figur."),
    ("vibemind", {"stimme": "konto:Unbekannt1234"}, "Video-Setup: Unbekannte Stimme."),
    ("vibemind", {"bild_ordner": ["bilder_a"]}, "werte kennt nur foliensatz, figur, ohne_figur, stimme"),
    ("acme", {}, "Unbekannte oder inaktive Marke"),
])
def test_speichern_ungueltig_mit_satz(live, mandant, werte, satz):
    assert _abgelehnt(lambda: vs.speichern(mandant, werte, "Betreiber")) == satz
    assert _zeile(f"SELECT count(*)::int AS n FROM marketing.video_setup WHERE mandant = '{mandant}'") == {"n": 0}


# --- Skill, Vorschlag, Fremdschluessel ---------------------------------------------------------------------------------

def test_skill_setzen_und_loeschen(live):
    assert vs.foliensaetze_melden({"saetze": [{"name": "reel_kurz", "format": "reel", "mandant": "vibemind"}]},
                                  x_bild_key=BK)["anzahl"] == 1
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


def test_vorschlag_verwerfen(live):
    vid = vs.figur_vorschlag({"mandant": "vibemind", "beschreibung": "Eine Eule"}, x_bild_key=BK)["id"]
    # nur die eigene Marke, nur ein offener Vorschlag
    assert vs.vorschlag_stand("markeb", vid, "verworfen", "Betreiber") is False
    assert _abgelehnt(lambda: vs.vorschlag_stand("vibemind", vid, "weg", "Betreiber")) == "Figuren: Unbekannter Stand."
    assert vs.vorschlag_stand("vibemind", vid, "verworfen", "Betreiber") is True
    assert vs.vorschlag_stand("vibemind", vid, "erledigt", "Betreiber") is False
    assert vs.lesen("vibemind")["figuren"]["vorschlaege"] == []
    assert _zeile(f"SELECT stand FROM marketing.video_figur_vorschlaege WHERE id = '{vid}'") == {"stand": "verworfen"}


# --- Figuren -----------------------------------------------------------------------------------------------------------

@pytest.fixture
def ablage(tmp_path, monkeypatch):
    wurzel = tmp_path / "ablage"
    wurzel.mkdir()
    monkeypatch.setenv(medienablage.ENV, str(wurzel))
    for name in medienablage.FLACHE_ENVS:
        monkeypatch.delenv(name, raising=False)
    return wurzel / vs.FIGUREN_ORDNER


def _png(farbe=(200, 30, 30, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (700, 700), farbe).save(buf, "PNG")
    return buf.getvalue()


def test_figur_anlegen_freigeben_loeschen(live, ablage):
    eule = vs.figur_anlegen("vibemind", "Eule", [_png((i * 80, 0, 0, 255)) for i in range(3)], "Betreiber")
    assert eule["kennung"] == "eule" and eule["bilder"] == 3
    eigene = vs.lesen("vibemind")["figuren"]["eigene"]
    assert [(f["kennung"], f["name"], f["quelle"], f["fassung"], f["bilder"], f["freigegeben"], f["schild"])
            for f in eigene] == [("eule", "Eule", "ablage", eule["fassung"], 3, False, "KI-Figur")]
    assert _zeile("SELECT besitzer, angelegt_von FROM marketing.video_figuren WHERE kennung = 'eule'") == \
        {"besitzer": "vibemind", "angelegt_von": "Betreiber"}
    # belegte Kennungen: eine zweite Eule und Tux (Figur des Hauses) bekommen _2
    assert vs.figur_anlegen("markeb", "Eule", [_png()], "Betreiber")["kennung"] == "eule_2"
    assert vs.figur_anlegen("vibemind", "Tux", [_png()], "Betreiber")["kennung"] == "tux_2"
    # die Bilder fuer den Arbeiter: nur Quelle ablage
    antwort = vs.figur_bild("eule", "halb", x_bild_key=BK)
    assert Path(antwort.path) == ablage / "eule" / "halb.png"
    assert _abgelehnt(lambda: vs.figur_bild("tux", "zu", x_bild_key=BK), 404)
    # nicht freigegeben: eine andere Marke kann sie nicht waehlen
    assert _abgelehnt(lambda: vs.speichern("markeb", {"figur": "eule"}, "Betreiber")) == vs.FIGUR_NICHT_WAEHLBAR
    assert vs.figur_freigabe("vibemind", "eule", True, "Betreiber") == 0
    assert vs.speichern("markeb", {"figur": "eule"}, "Betreiber")["figur"]["kennung"] == "eule"
    assert vs.figur_freigabe("vibemind", "eule", True, "Betreiber") == 1          # markeb hat sie gewaehlt
    assert _abgelehnt(lambda: vs.figur_freigabe("markeb", "eule", False, "Betreiber")) == \
        "Figuren: Unbekannte Figur oder nicht die eigene."
    # loeschen: nur der Besitzer; vorher bleibt der Ordner
    assert _abgelehnt(lambda: vs.figur_loeschen("markeb", "eule", "Betreiber")) == \
        "Figuren: Unbekannte Figur oder nicht die eigene."
    assert (ablage / "eule" / "zu.png").is_file()
    assert _abgelehnt(lambda: vs.figur_loeschen("vibemind", "tux", "Betreiber")) == \
        "Figuren: Unbekannte Figur oder nicht die eigene."
    assert vs.figur_loeschen("vibemind", "eule", "Betreiber") == 1
    assert not (ablage / "eule").exists() and (ablage / "eule_2").is_dir() and (ablage / "tux_2").is_dir()
    assert vs.lesen("markeb")["setup"]["hinweise"] == ["figur_nicht_mehr_erlaubt"]
    assert _abgelehnt(lambda: vs.figur_bild("eule", "zu", x_bild_key=BK), 404)


def test_figur_abgelehnt_raeumt_dateien(live, ablage):
    # die Datenbank lehnt ab (inaktive Marke): keine Datei bleibt liegen
    assert _abgelehnt(lambda: vs.figur_anlegen("acme", "Eule", [_png()], "Betreiber")) == \
        "Unbekannte oder inaktive Marke"
    assert list(ablage.iterdir()) == []
    assert _zeile("SELECT count(*)::int AS n FROM marketing.video_figuren WHERE quelle = 'ablage'") == {"n": 0}


# --- Marken sehen einander nicht (Aufgabe 3b) ----------------------------------------------------------------------

GEHEIM = "Folien nur fuer die andere Marke"


def test_lesen_nennt_keine_fremde_marke(live, ablage):
    # markeb hat eine freigegebene Figur, besitzt tux, hat einen eigenen Skill und Ordner
    vs.figur_anlegen("markeb", "Eule", [_png()], "Betreiber")
    vs.figur_freigabe("markeb", "eule", True, "Betreiber")
    _db._run_psql("SELECT marketing.video_figur_besitzer_setzen('tux', 'markeb', true, 'Betreiber');", None,
                  streng=True)
    vs.foliensaetze_melden({"saetze": [{"name": "satz_geheim", "format": "reel", "fuehrt_zu": GEHEIM,
                                        "mandant": "markeb"}]}, x_bild_key=BK)
    vs.ordner_melden({"bild": ["nur_b"], "code": []}, x_bild_key=BK)
    _zuteilen("markeb", ["nur_b"], [])
    vs.speichern("vibemind", {"figur": "eule"}, "Betreiber")
    antwort = vs.lesen("vibemind")
    text = json.dumps(antwort, ensure_ascii=False)
    assert "markeb" not in text and "satz_geheim" not in text and GEHEIM not in text and "nur_b" not in text
    assert {f["kennung"]: f["eigen"] for f in antwort["figuren"]["waehlbar"]} == {"eule": False, "tux": False}
    assert antwort["setup"]["figur"]["kennung"] == "eule"


def test_auswahl_zeigt_nur_sichtbare_skills(live):
    vs.foliensaetze_melden({"saetze": [
        {"name": "satz_alle", "format": "reel", "mandant": "allgemein"},
        {"name": "satz_vibe", "format": "erklaervideo", "mandant": "vibemind"},
        {"name": "satz_geheim", "format": "podcast", "fuehrt_zu": GEHEIM, "mandant": "markeb"}]}, x_bild_key=BK)
    antwort = vs.lesen("vibemind")
    assert [s["name"] for s in antwort["auswahl"]["foliensaetze"]] == ["satz_alle", "satz_vibe"]
    assert all(set(s) == {"name", "format", "fuehrt_zu"} for s in antwort["auswahl"]["foliensaetze"])
    text = json.dumps(antwort, ensure_ascii=False)
    assert "markeb" not in text and "satz_geheim" not in text and GEHEIM not in text
    assert [s["name"] for s in vs.lesen("markeb")["auswahl"]["foliensaetze"]] == ["satz_alle", "satz_geheim"]
    # waehlen: nur die sichtbaren, ein fremder mit dem Satz fuer einen nicht gemeldeten
    assert vs.speichern("vibemind", {"foliensatz": "satz_vibe"}, "Betreiber")["foliensatz"] == "satz_vibe"
    assert _abgelehnt(lambda: vs.speichern("vibemind", {"foliensatz": "satz_geheim"}, "Betreiber")) == \
        "Video-Setup: Unbekannter Foliensatz."
    assert _abgelehnt(lambda: vs.skill_setzen("vibemind", {"format": "podcast", "skill": "satz_geheim"},
                                              x_bild_key=BK)) == "Video-Setup: Unbekannter Foliensatz."
    # der Skill wechselt zur anderen Marke: fuer vibemind null mit Hinweis
    vs.foliensaetze_melden({"saetze": [{"name": "satz_vibe", "format": "erklaervideo", "mandant": "markeb"}]},
                           x_bild_key=BK)
    s = vs.lesen("vibemind")["setup"]
    assert s["foliensatz"] is None and s["hinweise"] == ["foliensatz_nicht_gemeldet"]


def test_fremder_ordner_kommt_nicht_vor(live):
    vs.ordner_melden({"bild": ["nur_b", "bilder_a"], "code": ["code_a"]}, x_bild_key=BK)
    _zuteilen("markeb", ["nur_b"], [])
    _zuteilen("vibemind", ["bilder_a"], ["code_a"])
    antwort = vs.lesen("vibemind")
    assert antwort["setup"]["bild_ordner"] == ["bilder_a"] and antwort["setup"]["code_ordner"] == ["code_a"]
    assert "nur_b" not in json.dumps(antwort)
    assert vs.lesen("markeb")["setup"]["bild_ordner"] == ["nur_b"]
    # die Markenseite kann sie nicht setzen
    assert _abgelehnt(lambda: vs.speichern("vibemind", {"bild_ordner": ["nur_b"]}, "Betreiber")).startswith(
        "werte kennt nur")


# --- Hoerprobe ----------------------------------------------------------------------------------------------------------

class _Antwort:
    status, headers = 200, {"Content-Type": "audio/mpeg"}

    def read(self, n: int = -1) -> bytes:
        return b"ID3-ton"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def test_stimmprobe_adresse_aus_der_datenbank(live, monkeypatch):
    monkeypatch.delenv(vs.STIMMPROBE_ENV, raising=False)
    _melden()
    gerufen = []

    def oeffnen(req, timeout=None):
        gerufen.append(req.full_url)
        return _Antwort()
    assert vs.stimmprobe_holen(STIMME_EINS, oeffnen=oeffnen) == (b"ID3-ton", "audio/mpeg")
    assert gerufen == [PROBE]
    # ohne Probe, unbekannte Stimme: 404, kein Abruf
    assert _abgelehnt(lambda: vs.stimmprobe_holen(STIMME_ZWEI, oeffnen=oeffnen), 404)
    assert _abgelehnt(lambda: vs.stimmprobe_holen("Unbekannt1234", oeffnen=oeffnen), 404)
    assert gerufen == [PROBE]


def test_fremdschluessel_der_figur_wird_satz(live):
    # eine Wahl, deren Figur im selben Augenblick geloescht wird, scheitert am Fremdschluessel (23503); nachgestellt
    # ueber eine Hilfsfunktion, die eine unbekannte Figur eintraegt
    _db._run_psql("CREATE FUNCTION public.fk_probe() RETURNS jsonb LANGUAGE sql AS $$ INSERT INTO "
                  "marketing.video_setup (mandant, figur, geaendert_von) VALUES ('markeb', 'gibtsnicht', 'x') "
                  "RETURNING '{}'::jsonb $$", None, streng=True)
    assert _abgelehnt(lambda: vs._schreiben_117(lambda: "SELECT public.fk_probe() AS s")) == vs.FIGUR_NICHT_WAEHLBAR
    # jeder andere Fehler der Datenbank: 503 ohne ihren Text
    assert _abgelehnt(lambda: vs._schreiben_117(lambda: "SELECT 1/0 AS s"), 503) == vs._NICHT_ERREICHBAR
