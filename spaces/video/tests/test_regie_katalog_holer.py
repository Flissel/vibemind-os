"""Holer fuer ausgewaehlte Vorbilder: genau ein Prozessaufruf, feste Argumente, Grenzen vor dem Laden.

Kein Netz, kein echtes Lade-Programm: ``unechtes_ladeprogramm.py`` verhaelt sich nach aussen wie das echte und folgt
einem Plan je Test.
"""
from __future__ import annotations

import ast
import json
import sys
from datetime import date
from pathlib import Path

import pytest

from spaces.video.regie.katalog import holer
from spaces.video.regie.katalog.eintrag import HolenAbgelehnt, KatalogFehler, aus_adresse, eintrag_lesen
from spaces.video.regie.katalog.holer import (
    DATEI_MAX_BYTES,
    PROGRAMM_VARIABLE,
    HolenAbgebrochen,
    HolenEndgueltig,
    LadeHoler,
    befehl_aus_umgebung,
)
from spaces.video.regie.skills import ablage

UNECHT = Path(__file__).with_name("unechtes_ladeprogramm.py")
KENNUNG = "abcDEF12_-x"
ADRESSE = f"https://www.youtube.com/watch?v={KENNUNG}"
ANGABEN = {"id": KENNUNG, "_type": "video", "duration": 42, "height": 720, "filesize": 5_000_000,
           "is_live": False, "title": "Fremder Titel"}


def _holer(tmp_path: Path, **plan: object) -> tuple[LadeHoler, Path]:
    protokoll = tmp_path / "protokoll.jsonl"
    voll = {"protokoll": str(protokoll), "angaben": ANGABEN, "laden": {"dateien": {"video.mp4": 1000}}, **plan}
    plan_datei = tmp_path / "plan.json"
    plan_datei.write_text(json.dumps(voll), encoding="utf-8")
    return LadeHoler((sys.executable, str(UNECHT), str(plan_datei)), zeitlimit_s=30), protokoll


def _aufrufe(protokoll: Path) -> list[dict]:
    if not protokoll.exists():
        return []
    return [json.loads(z) for z in protokoll.read_text(encoding="utf-8").splitlines() if z.strip()]


def _ziel(tmp_path: Path) -> Path:
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    return ziel


# --- Adresse ---------------------------------------------------------------------------------


@pytest.mark.parametrize("adresse", [
    f"https://youtube.com/watch?v={KENNUNG}",
    f"http://www.youtube.com/watch?v={KENNUNG}",
    f"https://www.youtube.com/watch?v={KENNUNG}&list=PL123",
    "https://www.youtube.com/watch?v=abcDEF12_-",
    "https://www.youtube.com/watch?v=abcDEF12_-xy",
    f"https://www.youtube.com/watch?v={KENNUNG}\n",
    f"https://WWW.YOUTUBE.COM/watch?v={KENNUNG}",
    f"https://www.youtube.com/shorts/{KENNUNG}",
    f"https://www.example.invalid/watch?v={KENNUNG}",
    f"-https://www.youtube.com/watch?v={KENNUNG}",
    "",
])
def test_fremde_adresse_ohne_prozessaufruf_abgelehnt(tmp_path: Path, adresse: str) -> None:
    lader, protokoll = _holer(tmp_path)
    with pytest.raises(HolenEndgueltig) as fehler:
        lader.holen(adresse, _ziel(tmp_path))
    assert fehler.value.art == "form"
    assert _aufrufe(protokoll) == []
    assert "youtube" not in str(fehler.value).lower()


def test_ohne_programm_klarer_satz(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(PROGRAMM_VARIABLE, raising=False)
    with pytest.raises(HolenAbgelehnt) as fehler:
        LadeHoler().holen(ADRESSE, _ziel(tmp_path))
    assert PROGRAMM_VARIABLE in str(fehler.value)
    monkeypatch.setenv(PROGRAMM_VARIABLE, str(tmp_path / "gibt-es-nicht.exe"))
    with pytest.raises(HolenAbgelehnt) as fehler:
        befehl_aus_umgebung()
    assert PROGRAMM_VARIABLE in str(fehler.value)
    assert str(tmp_path) not in str(fehler.value)


def test_programm_aus_umgebung(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    programm = tmp_path / "lader.exe"
    programm.write_bytes(b"x")
    monkeypatch.setenv(PROGRAMM_VARIABLE, str(programm))
    assert befehl_aus_umgebung() == (str(programm),)


# --- Argumente -------------------------------------------------------------------------------


def test_zwei_aufrufe_mit_festen_argumenten(tmp_path: Path) -> None:
    lader, protokoll = _holer(tmp_path)
    ziel = _ziel(tmp_path)
    datei = lader.holen(ADRESSE, ziel)
    assert datei == ziel / "video.mp4"
    angaben, laden = _aufrufe(protokoll)
    for aufruf in (angaben, laden):
        argv = aufruf["argv"]
        for teil in ("--ignore-config", "--no-playlist", "--no-cookies", "--no-cookies-from-browser",
                     "--no-cache-dir"):
            assert teil in argv
        assert argv[-2:] == ["--", ADRESSE]
        assert argv[argv.index("-f") + 1] == holer.FORMAT
        assert Path(aufruf["cwd"]).resolve() == ziel.resolve()
        assert not {"PYTHONPATH", "ANTHROPIC_API_KEY"} & set(aufruf["umgebung"])
    assert "--dump-json" in angaben["argv"] and "--skip-download" in angaben["argv"]
    argv = laden["argv"]
    assert "--dump-json" not in argv
    for teil in ("--no-write-subs", "--no-write-auto-subs", "--no-write-thumbnail", "--no-write-info-json"):
        assert teil in argv
    assert argv[argv.index("--max-filesize") + 1] == holer.MAX_FILESIZE
    assert argv[argv.index("-o") + 1] == "video.%(ext)s"
    assert "720" in holer.FORMAT


def test_umgebung_des_kindes_nur_erlaubtes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GEHEIMER_SCHLUESSEL", "nicht-weitergeben")
    lader, protokoll = _holer(tmp_path)
    lader.holen(ADRESSE, _ziel(tmp_path))
    for aufruf in _aufrufe(protokoll):
        assert "GEHEIMER_SCHLUESSEL" not in aufruf["umgebung"]


# --- Grenzen vor dem Laden -------------------------------------------------------------------


@pytest.mark.parametrize("aenderung, art", [
    ({"duration": 901}, "zu_lang"),
    ({"duration": None}, "form"),
    ({"duration": "42"}, "form"),
    ({"height": 1080}, "form"),
    ({"height": None}, "form"),
    ({"filesize": DATEI_MAX_BYTES + 1}, "zu_gross"),
    ({"filesize": None, "filesize_approx": DATEI_MAX_BYTES + 1}, "zu_gross"),
    ({"is_live": True}, "form"),
    ({"_type": "playlist"}, "form"),
    ({"id": "anderesVid1"}, "form"),
])
def test_angaben_ausserhalb_der_grenzen(tmp_path: Path, aenderung: dict, art: str) -> None:
    lader, protokoll = _holer(tmp_path, angaben={**ANGABEN, **aenderung})
    ziel = _ziel(tmp_path)
    with pytest.raises(HolenEndgueltig) as fehler:
        lader.holen(ADRESSE, ziel)
    assert fehler.value.art == art
    assert len(_aufrufe(protokoll)) == 1
    assert list(ziel.iterdir()) == []
    assert "Fremder Titel" not in str(fehler.value)


@pytest.mark.parametrize("roh", ["kein json", "[1, 2]", "", '{"a": 1}\n{"b": 2}\n'])
def test_kaputte_angaben(tmp_path: Path, roh: str) -> None:
    lader, protokoll = _holer(tmp_path, angaben_roh=roh)
    with pytest.raises(HolenEndgueltig) as fehler:
        lader.holen(ADRESSE, _ziel(tmp_path))
    assert fehler.value.art == "form"
    assert len(_aufrufe(protokoll)) == 1


def test_zu_grosse_angaben(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(holer, "AUSGABE_MAX_BYTES", 100)
    lader, _ = _holer(tmp_path, angaben={**ANGABEN, "beschreibung": "x" * 500})
    with pytest.raises(HolenEndgueltig) as fehler:
        lader.holen(ADRESSE, _ziel(tmp_path))
    assert fehler.value.art == "form"


# --- Fehler des Programms --------------------------------------------------------------------


@pytest.mark.parametrize("meldung, art", [
    ("ERROR: [youtube] abc: Private video. Sign in if you've been granted access", "weg"),
    ("ERROR: [youtube] abc: Video unavailable", "weg"),
    ("ERROR: [youtube] abc: This video has been removed by the uploader", "weg"),
    ("ERROR: [youtube] abc: Sign in to confirm you're not a bot. Use --cookies", "anmeldung"),
    ("ERROR: [youtube] abc: Sign in to confirm your age", "anmeldung"),
    ("ERROR: [youtube] abc: Requested format is not available", "form"),
])
def test_bekannte_fehler_sind_endgueltig(tmp_path: Path, meldung: str, art: str) -> None:
    lader, _ = _holer(tmp_path, angaben_ende=1, angaben_fehler=meldung)
    with pytest.raises(HolenEndgueltig) as fehler:
        lader.holen(ADRESSE, _ziel(tmp_path))
    assert fehler.value.art == art
    assert "abc" not in str(fehler.value) and "ERROR" not in str(fehler.value)


def test_unbekannter_fehler_bei_den_angaben_lohnt_zweiten_versuch(tmp_path: Path) -> None:
    lader, _ = _holer(tmp_path, angaben_ende=1, angaben_fehler="ERROR: Unable to download webpage: timed out")
    with pytest.raises(HolenAbgebrochen) as fehler:
        lader.holen(ADRESSE, _ziel(tmp_path))
    assert "webpage" not in str(fehler.value)


def test_abbruch_beim_laden_raeumt_auf(tmp_path: Path) -> None:
    lader, _ = _holer(tmp_path, laden={"dateien": {"video.mp4.part": 500}, "ende": 1,
                                       "fehler": "ERROR: fragment 3 not found"})
    ziel = _ziel(tmp_path)
    with pytest.raises(HolenAbgebrochen):
        lader.holen(ADRESSE, ziel)
    assert list(ziel.iterdir()) == []


def test_zu_gross_beim_laden(tmp_path: Path) -> None:
    lader, _ = _holer(tmp_path, angaben={**ANGABEN, "filesize": None},
                      laden={"dateien": {}, "ende": 0,
                             "ausgabe": "[download] File is larger than max-filesize (400.00MiB > 300.00MiB). Aborting."})
    with pytest.raises(HolenEndgueltig) as fehler:
        lader.holen(ADRESSE, _ziel(tmp_path))
    assert fehler.value.art == "zu_gross"


def test_zeitlimit_raeumt_auf(tmp_path: Path) -> None:
    lader, _ = _holer(tmp_path, laden={"dateien": {"video.mp4.part": 10}, "schlafen": 5})
    lader.zeitlimit_s = 1
    ziel = _ziel(tmp_path)
    with pytest.raises(HolenAbgebrochen) as fehler:
        lader.holen(ADRESSE, ziel)
    assert "Minute" in str(fehler.value) or "Sekunde" in str(fehler.value)
    assert list(ziel.iterdir()) == []


@pytest.mark.parametrize("dateien", [
    {"video.mp4": 1000, "video.webm": 1000},
    {"film.mp4": 1000},
    {"video.mp4": 0},
    {"video.exe": 1000},
    {},
])
def test_falsches_ergebnis_raeumt_auf(tmp_path: Path, dateien: dict) -> None:
    lader, _ = _holer(tmp_path, laden={"dateien": dateien})
    ziel = _ziel(tmp_path)
    with pytest.raises(HolenAbgebrochen):
        lader.holen(ADRESSE, ziel)
    assert list(ziel.iterdir()) == []


def test_datei_ueber_der_grenze(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(holer, "DATEI_MAX_BYTES", 999)
    lader, _ = _holer(tmp_path, angaben={**ANGABEN, "filesize": None})
    ziel = _ziel(tmp_path)
    with pytest.raises(HolenEndgueltig) as fehler:
        lader.holen(ADRESSE, ziel)
    assert fehler.value.art == "zu_gross"
    assert list(ziel.iterdir()) == []


def test_zielordner_muss_leer_sein(tmp_path: Path) -> None:
    lader, protokoll = _holer(tmp_path)
    ziel = _ziel(tmp_path)
    (ziel / "alt.txt").write_text("x", encoding="utf-8")
    with pytest.raises(KatalogFehler):
        lader.holen(ADRESSE, ziel)
    assert _aufrufe(protokoll) == []


# --- Zusammen mit dem Katalog ----------------------------------------------------------------


def test_mit_aus_adresse_entsteht_ein_reel(tmp_path: Path) -> None:
    wurzel = tmp_path / "ablage"
    wurzel.mkdir()
    lader, _ = _holer(tmp_path)
    ordner = aus_adresse(ADRESSE, rechte="Satz zu den Rechten.", format="reel", holer=lader, wurzel=wurzel,
                         heute=date(2026, 12, 25))
    assert ordner == ablage.katalog_ordner(wurzel) / "reel-001"
    quelle = eintrag_lesen(ordner)
    assert quelle["herkunft"] == {"art": "adresse", "adresse": ADRESSE}
    assert (ordner / "video.mp4").stat().st_size == 1000
    assert [p.name for p in ablage.katalog_ordner(wurzel).iterdir()] == ["reel-001"]


# --- Riegel: was der Holer darf --------------------------------------------------------------


def test_holer_ruft_genau_einen_prozess_ohne_shell() -> None:
    quelltext = Path(holer.__file__).read_text(encoding="utf-8")
    baum = ast.parse(quelltext)
    module: set[str] = set()
    aufrufe: list[ast.Call] = []
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            module |= {alias.name.split(".")[0] for alias in knoten.names}
        elif isinstance(knoten, ast.ImportFrom) and knoten.level == 0 and knoten.module:
            module.add(knoten.module.split(".")[0])
        elif isinstance(knoten, ast.Call):
            aufrufe.append(knoten)
    assert module <= {"__future__", "collections", "json", "logging", "math", "os", "pathlib", "re", "shutil",
                      "subprocess", "typing", "spaces"}, module
    prozess = [a for a in aufrufe if isinstance(a.func, ast.Attribute) and isinstance(a.func.value, ast.Name)
               and a.func.value.id == "subprocess"]
    assert [a.func.attr for a in prozess] == ["run"]
    assert all(k.arg != "shell" for a in aufrufe for k in a.keywords)
    klein = quelltext.lower()
    # "socket" fehlt hier, weil "--socket-timeout" ein Argument ist; ein Import faengt die Modulliste oben.
    for verboten in ("popen", "os.system", "startfile", "spawn", "eval(", "exec(", "__import__", "importlib",
                     "urllib", "requests", "httpx", "http.client", "ctypes", "yt_dlp", "cookies.txt"):
        assert verboten not in klein, verboten
