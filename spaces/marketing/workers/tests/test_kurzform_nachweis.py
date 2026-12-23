"""Nachweisprogramm fuer Reels aus Motiven (Stufe C): Vorpruefung, Umgebung, Netzwaechter, Schleifen, Standbilder und
ein Trockenlauf der ganzen Strecke mit Attrappen. Nichts hier ruft eine echte Bilderzeugung, eine Stimme, einen
Renderer oder ein Netz ausserhalb dieses Rechners; der Trockenlauf braucht einen Wegwerf-Postgres
(MARKETING_TEST_PG_BIN) und laeuft sonst nicht. Alle Texte sind erfunden."""
from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from spaces.marketing.sync import _db
from spaces.marketing.workers import bild_worker, kurzform_nachweis, video_stimme
from spaces.marketing.workers.kurzform_nachweis import (SATZ_AUFGEGEBEN, SATZ_AUFTRAG_STAND, SATZ_BILDER_AUS,
                                                        SATZ_BILDER_BELEGT, SATZ_DB_GESPERRT, SATZ_FEHLERFOLGE,
                                                        SATZ_KONZEPT, SATZ_KONZEPT_DATEI, SATZ_KONZEPT_IM_REPO,
                                                        SATZ_RENDERT, SATZ_VIDEO_FEHLER, SATZ_ZEIT, SATZ_ZIEL_IM_REPO,
                                                        NachweisAbbruch)
from spaces.marketing.workers.kurzform_probe import LOKALE_ENGINE, SATZ_ADRESSE, SATZ_BEZAHLT, SATZ_DIENST
from spaces.marketing.workers.tests.test_werkbank_arbeiter_motive import KONZEPT_MOTIVE
from spaces.marketing.workers.video_stimme import Gesprochen, Satz
from spaces.marketing.workers.video_worte import Wort

REPO = Path(kurzform_nachweis.__file__).resolve().parents[3]


def _nur_motive() -> dict:
    """KONZEPT_MOTIVE, aber jedes Bild aus einer Datei wird ein Motiv (erfundene Saetze): baubar ohne Bildordner."""
    k, n = deepcopy(KONZEPT_MOTIVE), 0
    for a in k["abschnitte"]:
        for b in (a, *a.get("weitere", [])):
            if "datei" in b:
                n += 1
                del b["datei"]
                b["motiv"] = f"Ein ruhiges Bild am Morgen, Nummer {n}"
    return k


KONZEPT_NUR_MOTIVE = _nur_motive()


def server_env_keys() -> tuple[str, ...]:
    """Die Schluessel, die die API notfalls aus der .env holt (api/server.py), ohne die API zu importieren."""
    text = (REPO / "spaces" / "marketing" / "api" / "server.py").read_text(encoding="utf-8")
    kopf = text.split("_ENV_KEYS = (", 1)[1].split(")", 1)[0]
    return tuple(t.strip().strip('"') for t in kopf.replace("\n", " ").split(",") if t.strip())


def test_kette_wie_die_tests():
    from spaces.marketing.tests.test_migration_118 import KETTE_BIS_117, M118
    from spaces.marketing.tests.test_migration_119 import M119
    from spaces.marketing.tests.test_migration_120 import M120
    kette = [Path(p) for p in kurzform_nachweis.KETTE]
    assert kette[:-1] == [*KETTE_BIS_117, M118, M119, M120]
    assert kette[-1] == Path(kurzform_nachweis.__file__).parent / "tests" / "nachweis_unterbau.sql"
    assert all(p.is_file() for p in kette)


def test_nachweis_unterbau_nur_stummel():
    """Die Zusatzdatei legt nur an, was die Kette nicht hat; sie ersetzt keine Funktion und gibt keine Rechte."""
    text = kurzform_nachweis.KETTE[-1].read_text(encoding="utf-8")
    assert "CREATE OR REPLACE FUNCTION" not in text.upper() and "GRANT" not in text.upper()
    assert "ADD COLUMN IF NOT EXISTS profil jsonb" in text
    assert "ADD COLUMN IF NOT EXISTS dateiname text" in text


# --- Vorpruefung ------------------------------------------------------------------------------------------------------

@pytest.fixture
def bereit(tmp_path, monkeypatch):
    """Alles bereit: gueltiges Konzept ausserhalb des Repos, lokale Dienste antworten (Attrappen), genug Speicher."""
    konzept = tmp_path / "eingabe" / "konzept.json"
    konzept.parent.mkdir()
    konzept.write_text(json.dumps(KONZEPT_NUR_MOTIVE, ensure_ascii=False), encoding="utf-8")
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)
    monkeypatch.setattr(video_stimme, "DIENST", "http://127.0.0.1:8138")
    monkeypatch.setattr(video_stimme, "stimme_bereit", lambda *a, **k: True)
    monkeypatch.setattr(kurzform_nachweis.bild_comfy, "URL", "http://127.0.0.1:8188")
    monkeypatch.setattr(kurzform_nachweis, "freier_speicher_gb", lambda: 32.0)
    monkeypatch.setattr(kurzform_nachweis, "rendert_gerade", lambda: False)
    monkeypatch.setattr(kurzform_nachweis, "bilderzeugung_frei", lambda url: True)
    gestartet = []
    monkeypatch.setattr(kurzform_nachweis, "wegwerf_postgres", lambda *a: gestartet.append(a))
    return SimpleNamespace(konzept=konzept, ziel=tmp_path / "ziel", gestartet=gestartet, tmp=tmp_path)


@pytest.mark.parametrize("fall, satz", [("speicher", "Zu wenig freier Speicher"), ("render", SATZ_RENDERT),
                                        ("bilder_aus", SATZ_BILDER_AUS), ("bilder_belegt", SATZ_BILDER_BELEGT),
                                        ("konzept_im_repo", SATZ_KONZEPT_IM_REPO),
                                        ("ziel_im_repo", SATZ_ZIEL_IM_REPO),
                                        ("version_1", SATZ_KONZEPT), ("bezahlt", SATZ_BEZAHLT),
                                        ("dienst_fern", SATZ_ADRESSE), ("dienst_aus", SATZ_DIENST),
                                        ("bilder_fern", SATZ_BILDER_AUS), ("nicht_lesbar", SATZ_KONZEPT),
                                        ("bild_aus_datei", SATZ_KONZEPT_DATEI),
                                        ("konzept_fremdes_repo", SATZ_KONZEPT_IM_REPO),
                                        ("ziel_fremdes_repo", SATZ_ZIEL_IM_REPO)])
def test_vorpruefung_bricht_vor_dem_start_ab(bereit, monkeypatch, capsys, fall, satz):
    konzept, ziel = bereit.konzept, bereit.ziel
    if fall == "speicher":
        monkeypatch.setattr(kurzform_nachweis, "freier_speicher_gb", lambda: 1.0)
    elif fall == "render":
        monkeypatch.setattr(kurzform_nachweis, "rendert_gerade", lambda: True)
    elif fall == "bilder_aus":
        monkeypatch.setattr(kurzform_nachweis, "bilderzeugung_frei", lambda url: None)
    elif fall == "bilder_belegt":
        monkeypatch.setattr(kurzform_nachweis, "bilderzeugung_frei", lambda url: False)
    elif fall == "bilder_fern":
        monkeypatch.setattr(kurzform_nachweis.bild_comfy, "URL", "http://192.0.2.1:8188")
        monkeypatch.setattr(kurzform_nachweis, "bilderzeugung_frei",
                            lambda url: pytest.fail("eine ferne Bilderzeugung wird nie gefragt"))
    elif fall == "konzept_im_repo":
        konzept = REPO / "spaces" / "marketing" / "nachweis-gibt-es-nicht.json"        # nie angelegt
    elif fall == "ziel_im_repo":
        ziel = REPO / "nachweis-ziel-gibt-es-nicht"
    elif fall in ("konzept_fremdes_repo", "ziel_fremdes_repo"):
        fremd = bereit.tmp / "anderes-repo"
        (fremd / ".git").mkdir(parents=True)                 # ein anderer git-Arbeitsbaum, nur leer angelegt
        if fall == "konzept_fremdes_repo":
            konzept = fremd / "unter" / "konzept.json"
            konzept.parent.mkdir()
            konzept.write_text(bereit.konzept.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            ziel = fremd / "ziel"
    elif fall == "bild_aus_datei":                           # KONZEPT_MOTIVE nennt Bilder aus probe/*.png
        konzept.write_text(json.dumps(KONZEPT_MOTIVE), encoding="utf-8")
    elif fall == "version_1":
        konzept.write_text(json.dumps({**KONZEPT_NUR_MOTIVE, "version": 1}), encoding="utf-8")
    elif fall == "nicht_lesbar":
        konzept.write_text("{kein json", encoding="utf-8")
    elif fall == "bezahlt":
        monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    elif fall == "dienst_fern":
        monkeypatch.setattr(video_stimme, "DIENST", "http://192.0.2.1:8138")
        monkeypatch.setattr(video_stimme, "stimme_bereit", lambda *a, **k: pytest.fail("nie fern gefragt"))
    elif fall == "dienst_aus":
        monkeypatch.setattr(video_stimme, "stimme_bereit", lambda *a, **k: False)
    rc = kurzform_nachweis.main(["--konzept", str(konzept), "--ziel", str(ziel),
                                 "--pg-bin", str(bereit.tmp / "pg-bin")])
    aus = capsys.readouterr().out
    assert rc == 2
    assert aus.startswith(satz)
    assert bereit.gestartet == []
    assert not ziel.exists()
    assert str(bereit.tmp) not in aus and "\\" not in aus and "Teig" not in aus
    assert not (REPO / "nachweis-ziel-gibt-es-nicht").exists()


def test_vorpruefung_gibt_das_konzept_zurueck(bereit):
    assert kurzform_nachweis.vorpruefen(bereit.konzept, bereit.ziel, 6) == KONZEPT_NUR_MOTIVE


def test_vorpruefung_avatar_ohne_datei_ist_baubar(bereit):
    """Avatar braucht keinen Bildordner; ein Abschnitt als Avatar wird nicht abgelehnt."""
    k = deepcopy(KONZEPT_NUR_MOTIVE)
    letzter = k["abschnitte"][-1]
    k["abschnitte"][-1] = {"sagt": letzter["sagt"], "bild": "avatar"}
    from spaces.marketing.workers import kurzvideo_lesen
    assert kurzvideo_lesen.pruefen(k) == []
    bereit.konzept.write_text(json.dumps(k), encoding="utf-8")
    assert kurzform_nachweis.vorpruefen(bereit.konzept, bereit.ziel, 6) == k


def test_bild_aus_datei_auch_in_weitere():
    k = deepcopy(KONZEPT_NUR_MOTIVE)
    assert kurzform_nachweis._bild_aus_datei(k) is False
    weitere = next(a for a in k["abschnitte"] if a.get("weitere"))["weitere"][0]
    del weitere["motiv"]
    weitere["datei"] = "probe/b.png"
    assert kurzform_nachweis._bild_aus_datei(k) is True


def test_vorpruefung_reihenfolge(bereit, monkeypatch):
    """Erster Fund gewinnt: Konzept vor Ziel vor Stimme vor Bilderzeugung vor Render vor Speicher."""
    gefragt = []
    monkeypatch.setattr(kurzform_nachweis, "bilderzeugung_frei", lambda url: gefragt.append("bilder") or True)
    monkeypatch.setattr(kurzform_nachweis, "rendert_gerade", lambda: gefragt.append("render") or True)
    monkeypatch.setattr(kurzform_nachweis, "freier_speicher_gb", lambda: gefragt.append("speicher") or 1.0)
    with pytest.raises(NachweisAbbruch, match=SATZ_RENDERT):
        kurzform_nachweis.vorpruefen(bereit.konzept, bereit.ziel, 6)
    assert gefragt == ["bilder", "render"]


def test_vorpruefung_ziel_nicht_leer(bereit):
    bereit.ziel.mkdir()
    (bereit.ziel / "alt.txt").write_text("x", encoding="utf-8")
    with pytest.raises(NachweisAbbruch, match="Das Ziel ist nicht leer"):
        kurzform_nachweis.vorpruefen(bereit.konzept, bereit.ziel, 6)


def test_vorpruefung_konzept_ohne_motiv(bereit):
    ohne = deepcopy(KONZEPT_MOTIVE)
    for a in ohne["abschnitte"]:
        for b in (a, *a.get("weitere", [])):
            if "motiv" in b:
                del b["motiv"]
                b["datei"] = "probe/a.png"
    bereit.konzept.write_text(json.dumps(ohne), encoding="utf-8")
    with pytest.raises(NachweisAbbruch, match="kein Motiv"):
        kurzform_nachweis.vorpruefen(bereit.konzept, bereit.ziel, 6)


def test_main_ohne_pg_bin_bricht_vor_dem_start_ab(bereit, monkeypatch, capsys):
    monkeypatch.delenv("MARKETING_TEST_PG_BIN", raising=False)
    rc = kurzform_nachweis.main(["--konzept", str(bereit.konzept), "--ziel", str(bereit.ziel)])
    assert rc == 2 and capsys.readouterr().out.startswith(kurzform_nachweis.SATZ_PG)
    assert bereit.gestartet == [] and not bereit.ziel.exists()


# --- Messungen ---------------------------------------------------------------------------------------------------------

def test_freier_speicher_ist_eine_zahl():
    frei = kurzform_nachweis.freier_speicher_gb()
    assert isinstance(frei, float) and frei > 0


def test_rendert_gerade_liest_tasklist(monkeypatch):
    antworten = iter(['"ffmpeg.exe","4711","Console","1","50.000 K"\r\n',
                      "INFORMATION: Es werden keine Aufgaben mit den angegebenen Kriterien ausgefuehrt.\r\n"])
    gerufen = []

    def run(args, **kw):
        gerufen.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=next(antworten), stderr="")

    monkeypatch.setattr(kurzform_nachweis.subprocess, "run", run)
    assert kurzform_nachweis.rendert_gerade() is True
    assert kurzform_nachweis.rendert_gerade() is False
    assert gerufen[0] == ["tasklist", "/FO", "CSV", "/NH", "/FI", "IMAGENAME eq ffmpeg.exe"]


def test_rendert_gerade_unklar_heisst_ja(monkeypatch):
    def run(args, **kw):
        raise OSError("weg")
    monkeypatch.setattr(kurzform_nachweis.subprocess, "run", run)
    assert kurzform_nachweis.rendert_gerade() is True


@pytest.mark.parametrize("rumpf, erwartet", [(b'{"queue_running": [], "queue_pending": []}', True),
                                             (b'{"queue_running": [[1]], "queue_pending": []}', False),
                                             (b'{"queue_running": [], "queue_pending": [[2]]}', False),
                                             (b'kein json', None)])
def test_bilderzeugung_frei_liest_nur_die_schlange(monkeypatch, rumpf, erwartet):
    gerufen = []

    class Antwort(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout=None):
        gerufen.append((req.get_method(), req.full_url, timeout))
        return Antwort(rumpf)

    monkeypatch.setattr(kurzform_nachweis.urllib.request, "urlopen", urlopen)
    assert kurzform_nachweis.bilderzeugung_frei("http://127.0.0.1:1") is erwartet
    assert gerufen == [("GET", "http://127.0.0.1:1/queue", 5)]


def test_bilderzeugung_antwortet_nicht(monkeypatch):
    def urlopen(req, timeout=None):
        raise OSError("aus")
    monkeypatch.setattr(kurzform_nachweis.urllib.request, "urlopen", urlopen)
    assert kurzform_nachweis.bilderzeugung_frei("http://127.0.0.1:1") is None


# --- Umgebung und Netz -------------------------------------------------------------------------------------------------

def test_umgebung_ohne_env_und_im_ziel(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPABASE_PROBE_HOST", "nirgends")
    monkeypatch.setenv("WERKBANK_STIMME", "lokal")
    u = kurzform_nachweis.umgebung(tmp_path)
    for weg in ("SUPABASE_PROBE_HOST", "WERKBANK_STIMME", *kurzform_nachweis.OHNE_UMGEBUNG):
        assert weg in u and u[weg] is None                    # fehlt waehrend des Laufs
    assert u["MARKETING_FIRMEN_ABLAGE"] == str(tmp_path / "firmen")
    assert all(len(u[k]) == 32 for k in (*server_env_keys(), "MARKETING_BILD_KEY"))
    assert len({u[k] for k in (*server_env_keys(), "MARKETING_BILD_KEY")}) == len(server_env_keys()) + 1
    assert u["LOCALAPPDATA"] == str(tmp_path / "lokal") and u["WERKBANK_STIMME_NUR_LOKAL"] == "1"
    assert u["BILD_SELBSTPRUEFUNG"] == "0" and u["WERKBANK_BILD_WURZELN"] == ""
    assert u["MARKETING_BILD_ORDNER"] == u["MARKETING_MEDIEN_ORDNER"] == str(tmp_path / "ablage")
    assert u["MARKETING_STIMMEN"] == ""
    assert kurzform_nachweis.umgebung(tmp_path, "eigene-x")["MARKETING_STIMMEN"] == "eigene-x"
    assert kurzform_nachweis.umgebung(tmp_path)["MARKETING_BILD_KEY"] != u["MARKETING_BILD_KEY"]


def _netz():
    return (socket.socket.connect, socket.socket.connect_ex, socket.create_connection, socket.getaddrinfo,
            socket.gethostbyname, socket.gethostbyname_ex)


def test_nur_lokales_netz():
    original = _netz()
    zurueck = kurzform_nachweis.nur_lokales_netz()
    try:
        for aufloesen in (socket.gethostbyname, socket.gethostbyname_ex):
            with pytest.raises(ConnectionRefusedError, match="beispiel.invalid"):
                aufloesen("beispiel.invalid")
        assert socket.gethostbyname("127.0.0.1") == "127.0.0.1"
        with pytest.raises(ConnectionRefusedError, match="192.0.2.1"):
            socket.create_connection(("192.0.2.1", 80), timeout=1)
        s = socket.socket()
        try:
            with pytest.raises(ConnectionRefusedError, match="192.0.2.1"):
                s.connect(("192.0.2.1", 80))
            assert s.connect_ex(("192.0.2.1", 80)) != 0
        finally:
            s.close()
        with pytest.raises(ConnectionRefusedError, match="beispiel.invalid"):
            socket.getaddrinfo("beispiel.invalid", 80)
        # Loopback bleibt erreichbar: ein eigener Horcher auf 127.0.0.1
        horcher = socket.socket()
        horcher.bind(("127.0.0.1", 0))
        horcher.listen(1)
        try:
            with socket.create_connection(horcher.getsockname(), timeout=2):
                pass
        finally:
            horcher.close()
    finally:
        zurueck()
    assert _netz() == original


def test_netz_satz():
    assert kurzform_nachweis.SATZ_NETZ.format(ziel="x") == "Verbindung nach außen verweigert: x"


def test_psql_weg_wie_das_original(monkeypatch):
    gerufen = []

    def run(args, **kw):
        gerufen.append((args, kw))
        return subprocess.CompletedProcess(args, 0 if "gut" in kw["input"] else 3, stdout="t\n", stderr="kaputt")

    monkeypatch.setattr(kurzform_nachweis.subprocess, "run", run)
    w = SimpleNamespace(port=5999, psql=Path("C:/pg/bin/psql.exe"))
    weg = kurzform_nachweis.psql_weg(w)
    assert weg("SELECT 'gut'", None, True) == "t\n"
    args, kw = gerufen[0]
    assert args == [str(w.psql), "-X", "-h", "127.0.0.1", "-p", "5999", "-U", "postgres", "-d", "postgres",
                    "-v", "ON_ERROR_STOP=1", "-tA", "-f", "-"]
    assert kw["input"] == "SELECT 'gut'" and "PGPASSWORD" not in kw["env"] and kw["timeout"] == 120
    weg("SELECT 'gut'", None, False)
    assert "ON_ERROR_STOP=1" not in gerufen[1][0]
    with pytest.raises(RuntimeError, match="psql failed: kaputt"):
        weg("SELECT 1", None)


def test_psql_weg_zeitlimit(monkeypatch):
    def run(args, **kw):
        raise subprocess.TimeoutExpired(args, kw["timeout"])
    monkeypatch.setattr(kurzform_nachweis.subprocess, "run", run)
    weg = kurzform_nachweis.psql_weg(SimpleNamespace(port=5999, psql=Path("psql")))
    with pytest.raises(RuntimeError, match="psql failed: Zeitlimit"):
        weg("SELECT pg_sleep(999)", None, True)


# --- Schleifen -----------------------------------------------------------------------------------------------------------

def _lauf(**kw):
    return kurzform_nachweis.Lauf(api_url="http://127.0.0.1:1", stoppen=threading.Event(), sprechen_zaehler=[0], **kw)


def test_bild_schleife_startet_nie_dienste(monkeypatch):
    def nie(*a, **k):
        raise AssertionError("die Bilderzeugung wird nie gestartet")
    monkeypatch.setattr(bild_worker, "dienste_starten", nie)
    monkeypatch.setattr(bild_worker, "_dienste_bereit", nie)
    monkeypatch.setattr(bild_worker, "ollama_starten", nie)
    monkeypatch.setenv("MARKETING_BILD_KEY", "k" * 32)
    lauf, ergebnisse, pausen = _lauf(), iter(["motiv_bild", "leer", "frist", RuntimeError("x"), "leer"]), []

    def durchlauf(api, comfy, prompt, messen):
        assert isinstance(api, bild_worker.MotivApi) and api.basis == "http://127.0.0.1:1"
        e = next(ergebnisse, None)
        if e is None:
            lauf.stoppen.set()
            return "leer"
        if isinstance(e, Exception):
            raise e
        return e

    monkeypatch.setattr(kurzform_nachweis.bild_worker, "motiv_durchlauf", durchlauf)
    kurzform_nachweis.bild_schleife(lauf, comfy=object(), schlafen=pausen.append)
    assert pausen == [5, 5, 5, 5, 5]       # nach leer, frist, einem Fehler und beim Ende; nie nach einem Bild
    assert len(lauf.bild_dauern) == 1
    assert lauf.fehler_folge["bild"] == 0  # nach dem Fehler kam wieder "leer"


def test_schleifen_zaehlen_fehler_hintereinander(monkeypatch):
    monkeypatch.setenv("MARKETING_BILD_KEY", "k" * 32)
    lauf = _lauf()
    bild = iter(["motiv_fehler", RuntimeError("x"), "motiv_fehler"])

    def bild_durchlauf(*a):
        e = next(bild, None)
        if e is None:
            lauf.stoppen.set()
            return "motiv_fehler"
        if isinstance(e, Exception):
            raise e
        return e

    monkeypatch.setattr(kurzform_nachweis.bild_worker, "motiv_durchlauf", bild_durchlauf)
    kurzform_nachweis.bild_schleife(lauf, comfy=object(), schlafen=lambda s: None)
    assert lauf.fehler_folge["bild"] == 4
    lauf.stoppen.clear()
    werk = iter(["fehler", "fehler", RuntimeError("y"), "fehler"])

    def werk_durchlauf(api, **kw):
        e = next(werk, None)
        if e is None:
            lauf.stoppen.set()
            return "fehler"
        if isinstance(e, Exception):
            raise e
        return e

    monkeypatch.setattr(kurzform_nachweis.werkbank_arbeiter, "ein_durchlauf", werk_durchlauf)
    kurzform_nachweis.werkbank_schleife(lauf, sprechen=lambda *a: None, rendern=lambda *a: 0,
                                        fertigstellen=lambda *a: None, stimme_bereit=None, stimmen=None,
                                        tageszaehler=None, schlafen=lambda s: None)
    assert lauf.fehler_folge["werkbank"] == 5


def test_werkbank_schleife_zaehlt_und_fragt_kein_modell(monkeypatch, tmp_path):
    monkeypatch.setenv("MARKETING_BILD_KEY", "k" * 32)
    lauf, gerufen = _lauf(), []

    def durchlauf(api, fragen, kontext, sprechen, rendern, fertigstellen, **kw):
        gerufen.append(kw)
        assert api.basis == "http://127.0.0.1:1" and api.schluessel == "k" * 32
        with pytest.raises(RuntimeError, match="kein Modell"):
            fragen("s", "n")
        with pytest.raises(RuntimeError, match="kein Modell"):
            kontext("m", "f")
        assert kw["marke"]("probe") == {"akzent": "#2f6f4f", "schrift_anzeige": "", "schrift_text": ""}
        sprechen("Ein Satz.", "standard", tmp_path / "VibeMind" / "werkbank" / "abcd1234" / "s3")
        rendern({"nr": 3}, None, {}, tmp_path, tmp_path / "c.mp4")
        lauf.stoppen.set()
        return "clip"

    monkeypatch.setattr(kurzform_nachweis.werkbank_arbeiter, "ein_durchlauf", durchlauf)
    kurzform_nachweis.werkbank_schleife(lauf, sprechen=lambda *a, **k: "gesprochen",
                                        rendern=lambda *a, **k: 1.5, fertigstellen=lambda api, werk: "video",
                                        stimme_bereit=lambda: True, stimmen=None, tageszaehler=None,
                                        schlafen=lambda s: None)
    assert lauf.sprechen_zaehler == [1]
    assert [d[0] for d in lauf.szenen_dauern] == [3, 3]
    assert gerufen[0]["stimme_bereit"]() is True and gerufen[0]["stimmen"] is None


# --- Warten und Standbilder ------------------------------------------------------------------------------------------

class FalscheDb:
    """Ersatz fuer die Wegwerf-Datenbank in warten_bis: Antworten der Reihe nach."""

    def __init__(self, antworten):
        self.antworten, self.sql = list(antworten), []


def _st(erfuellt=False, **kw):
    """Eine Antwort von _status: das JSON wie aus json_build_object."""
    return json.dumps({"erfuellt": erfuellt, "auftrag": "werkbank", "gliederung": "text_ok", "fassung": 0,
                       "video_fehler": False, "aufgegeben": False, "szenen": "text_ok:2", "motive": "fertig:1",
                       **kw})


def _warten(monkeypatch, antworten):
    db = FalscheDb([a if a.startswith("{") or a == "" else _st(a == "t") for a in antworten])

    def weg(w):
        def psql(sql, container=None, streng=False):
            db.sql.append(sql)
            return db.antworten.pop(0) + "\n"
        return psql

    monkeypatch.setattr(kurzform_nachweis, "psql_weg", weg)
    return db


AID = "0e2a6c7d-1111-4222-8333-444455556666"


@pytest.mark.parametrize("antwort, satz", [(_st(auftrag="abgebrochen"), SATZ_AUFTRAG_STAND),
                                           (_st(auftrag="fertig"), SATZ_AUFTRAG_STAND),
                                           ("", SATZ_AUFTRAG_STAND),
                                           (_st(aufgegeben=True), SATZ_AUFGEGEBEN),
                                           (_st(video_fehler=True), SATZ_VIDEO_FEHLER)])
def test_warten_bis_haelt_frueh_an(monkeypatch, tmp_path, antwort, satz):
    _warten(monkeypatch, [antwort])
    with pytest.raises(kurzform_nachweis.NachweisGescheitert) as e:
        kurzform_nachweis.warten_bis(object(), AID, "true", 10_000, schlafen=lambda s: pytest.fail("kein Warten"),
                                     ziel=tmp_path, speicher=lambda: 9.0, uhr=lambda: 0.0)
    assert str(e.value) == satz


def test_warten_bis_haelt_bei_fehlerfolge_an(monkeypatch, tmp_path):
    _warten(monkeypatch, ["f", "f"])
    folge = iter([4, 5])
    with pytest.raises(kurzform_nachweis.NachweisGescheitert) as e:
        kurzform_nachweis.warten_bis(object(), AID, "true", 10_000, schlafen=lambda s: None, ziel=tmp_path,
                                     speicher=lambda: 9.0, uhr=lambda: 0.0, fehler_folge=lambda: next(folge))
    assert str(e.value) == SATZ_FEHLERFOLGE.format(n=5)


def test_warten_bis_erfuellt_und_protokolliert(monkeypatch, tmp_path):
    db = _warten(monkeypatch, ["f", "f", "t"])
    pausen, messungen = [], []
    kurzform_nachweis.warten_bis(object(), AID, "w.video_fassung >= 1", 100, schlafen=pausen.append,
                                 ziel=tmp_path, speicher=lambda: 9.5, messungen=messungen, uhr=lambda: 0.0)
    assert pausen == [10, 10] and messungen == [9.5, 9.5, 9.5]
    protokoll = (tmp_path / "protokoll.txt").read_text(encoding="utf-8")
    assert protokoll.count("frei 9.5 GB") == 3 and "erfuellt" in protokoll
    assert f"'{AID}'::uuid" in db.sql[0]


def test_warten_bis_frist(monkeypatch, tmp_path):
    _warten(monkeypatch, ["f"] * 5)
    uhr = iter([0.0, 0.0, 50.0, 101.0, 200.0])
    with pytest.raises(kurzform_nachweis.NachweisGescheitert, match=SATZ_ZEIT.format(min=2)):
        kurzform_nachweis.warten_bis(object(), AID, "true", 100, schlafen=lambda s: None, ziel=tmp_path,
                                     speicher=lambda: 9.0, uhr=lambda: next(uhr), frist_min=2)


def test_warten_bis_zu_wenig_speicher(monkeypatch, tmp_path):
    _warten(monkeypatch, ["f"] * 3)
    with pytest.raises(kurzform_nachweis.NachweisGescheitert, match="Zu wenig freier Speicher"):
        kurzform_nachweis.warten_bis(object(), AID, "true", 100, schlafen=lambda s: None, ziel=tmp_path,
                                     speicher=lambda: 2.0, speicher_min=6, uhr=lambda: 0.0)


def test_warten_bis_kennung_nur_als_uuid(tmp_path):
    with pytest.raises(ValueError):
        kurzform_nachweis.warten_bis(object(), "x'; DROP", "true", 1, schlafen=lambda s: None, ziel=tmp_path)


def test_standbilder_zeiten(tmp_path):
    aufrufe = []

    def lauf(args, zeitlimit_s, cwd, env):
        aufrufe.append(args)
        Path(args[-1]).write_bytes(b"\xff\xd8\xff")
        return 0

    ablaeufe = [{"dauer_s": 10.0, "schritte": [{"start_s": 0.0}, {"start_s": 4.0}]},
                {"dauer_s": 3.0, "schritte": [{"start_s": 0.0}]}]
    bilder = kurzform_nachweis.standbilder(tmp_path / "video.mp4", ablaeufe, tmp_path, lauf=lauf)
    assert [float(a[a.index("-ss") + 1]) for a in aufrufe] == [0.4, 4.4, 10.4]
    assert bilder == [tmp_path / "standbilder" / f"{n:02d}.jpg" for n in (1, 2, 3)]
    assert all(a[0] == "ffmpeg" and str(tmp_path / "video.mp4") in a and "-frames:v" in a for a in aufrufe)


# --- Aufraeumen: nie die echte Datenbank an laufenden Code ----------------------------------------------------------

class FalscherServer:
    def __init__(self):
        self.should_exit = False


def _server_faden(server) -> threading.Thread:
    def laufen():
        while not server.should_exit:
            time.sleep(0.01)
    f = threading.Thread(target=laufen, name="nachweis-test-api", daemon=True)
    f.start()
    return f


def test_beenden_kill_ohne_prozess_stoppt_den_server_trotzdem(monkeypatch):
    import psutil
    server = FalscherServer()
    faden, lauf, gesehen = _server_faden(server), _lauf(), []

    class Weg:
        pid = 4242

        def is_running(self):
            gesehen.append(server.should_exit)              # die API soll schon enden, bevor getoetet wird
            raise psutil.NoSuchProcess(4242)

    monkeypatch.setattr(kurzform_nachweis, "_eigene_kinder", lambda ausser: [Weg(), Weg()])
    monkeypatch.setattr(kurzform_nachweis.video_rendern, "_baum_beenden",
                        lambda pid: pytest.fail("ein verschwundener Prozess wird nicht beendet"))
    lebend = kurzform_nachweis._beenden(lauf, server, faden, set(), frist_s=1, server_frist_s=5)
    assert lebend == [] and not faden.is_alive() and gesehen == [True, True] and lauf.stoppen.is_set()


def _haengender_faden(halt: threading.Event) -> threading.Thread:
    f = threading.Thread(target=halt.wait, name="nachweis-haengt", daemon=True)
    f.start()
    return f


def test_aufraeumen_haengender_faden_stellt_nichts_zurueck(monkeypatch):
    monkeypatch.setattr(_db, "_run_psql", _db._run_psql)       # stellt nach dem Test zurueck
    monkeypatch.setattr(kurzform_nachweis, "_eigene_kinder", lambda ausser: [])
    halt, zurueck = threading.Event(), []
    lauf = _lauf()
    lauf.faeden.append(_haengender_faden(halt))
    try:
        aufraeumen = kurzform_nachweis._aufraeumer(lauf, {}, set(), lambda: zurueck.append(1), True,
                                                   frist_s=0.2, server_frist_s=0.2)
        assert aufraeumen() is False and aufraeumen() is False
        assert zurueck == [] and lauf.festgehalten is True
        with pytest.raises(RuntimeError, match=SATZ_DB_GESPERRT):
            _db._run_psql("SELECT 1", None)
    finally:
        halt.set()


@pytest.mark.parametrize("zurueckstellen", [True, False])
def test_aufraeumen_sauber(monkeypatch, zurueckstellen):
    monkeypatch.setattr(_db, "_run_psql", _db._run_psql)
    monkeypatch.setattr(kurzform_nachweis, "_eigene_kinder", lambda ausser: [])
    server, zurueck, lauf = FalscherServer(), [], _lauf()
    zustand = {"server": server, "faden": _server_faden(server)}
    aufraeumen = kurzform_nachweis._aufraeumer(lauf, zustand, set(), lambda: zurueck.append(1), zurueckstellen,
                                               frist_s=1, server_frist_s=5)
    assert aufraeumen() is True and lauf.festgehalten is False
    if zurueckstellen:
        assert zurueck == [1]
    else:                                                   # Kommandozeile: der Datenbankweg bleibt gesperrt
        assert zurueck == []
        with pytest.raises(RuntimeError, match=SATZ_DB_GESPERRT):
            _db._run_psql("SELECT 1", None)


# --- Render-Spiegel im Repository ------------------------------------------------------------------------------------

def _szene(ordner: Path, ton: str) -> Path:
    """Ein Szenenordner wie im Spiegel: index.html und eine Aufnahme mit dem Inhalt `ton`."""
    ordner.mkdir(parents=True)
    (ordner / "index.html").write_text("<p>gleich</p>", encoding="utf-8")
    (ordner / "satz-01.wav").write_bytes(b"RIFF-" + ton.encode())
    return ordner


def test_render_spiegel_nur_eigene_neue_weg(tmp_path):
    spiegel, eigene = tmp_path / "renders", tmp_path / "lokal"
    _szene(spiegel / "szene-alt00000", "eins")                     # vor dem Lauf da: bleibt
    _szene(eigene / "VibeMind" / "werkbank" / "ton" / "abcd1234" / "s01", "eins")    # behaltener Ton im Ziel
    vorher = kurzform_nachweis.render_spiegel_stand(spiegel)
    _szene(spiegel / "szene-eigen001", "eins")                     # aus diesem Lauf: weg
    _szene(spiegel / "szene-fremd001", "andere Sitzung")           # neu, gleiche index.html, fremder Ton: bleibt
    (spiegel / "szene-datei").write_text("x", encoding="utf-8")    # eine Datei: bleibt
    _szene(spiegel / "anderes", "eins")                            # kein szene-*: bleibt
    assert kurzform_nachweis.render_spiegel_aufraeumen(spiegel, vorher, eigene) == (1, 2)
    assert sorted(p.name for p in spiegel.iterdir()) == ["anderes", "szene-alt00000", "szene-datei",
                                                         "szene-fremd001"]


def test_render_spiegel_fehlt():
    assert kurzform_nachweis.render_spiegel_stand(Path("C:/gibt/es/nicht")) == set()
    assert kurzform_nachweis.render_spiegel_aufraeumen(Path("C:/gibt/es/nicht"), set(), Path("C:/x")) == (0, 0)


def test_render_spiegel_ist_der_des_renderers():
    assert kurzform_nachweis.RENDER_SPIEGEL == kurzform_nachweis.video_rendern.WERKBANK / "renders"


# --- Neubau nach Bild neu ------------------------------------------------------------------------------------------

def _neubau_staende():
    vorher = {"motive": [{"abschnitt": 1, "bild": 0, "stand": "fertig", "fassung": 1}],
              "szenen": [{"nr": 1, "variante": 1, "stand": "fertig", "vorgabe": [{"nr": 1}],
                          "bild": {"schritte": [{"vorlage": "bildszene", "datei": "auftrag/m01-0-f1.jpg"}]}}]}
    nachher = deepcopy(vorher)
    nachher["motive"][0]["fassung"] = 2
    nachher["szenen"][0].update(variante=2, bild={"schritte": [{"vorlage": "bildszene",
                                                                 "datei": "auftrag/m01-0-f2.jpg"}]})
    return vorher, nachher


@pytest.mark.parametrize("bruch", [None, "motiv_fassung", "motiv_stand", "bildplan", "variante", "szene_stand",
                                   "video_gleich", "gesprochen"])
def test_neubau_pruefen_jeder_teil(tmp_path, bruch):
    vorher, nachher = _neubau_staende()
    v1, v2 = tmp_path / "video.mp4", tmp_path / "video-2.mp4"
    v1.write_bytes(b"eins")
    v2.write_bytes(b"zwei")
    sprechen = 7
    if bruch == "motiv_fassung":
        nachher["motive"][0]["fassung"] = 1
    elif bruch == "motiv_stand":
        nachher["motive"][0]["stand"] = "gescheitert"
    elif bruch == "bildplan":
        nachher["szenen"][0]["bild"] = vorher["szenen"][0]["bild"]
    elif bruch == "variante":
        nachher["szenen"][0]["variante"] = 1
    elif bruch == "szene_stand":
        nachher["szenen"][0]["stand"] = "clip_wartet"
    elif bruch == "video_gleich":
        v2.write_bytes(b"eins")
    elif bruch == "gesprochen":
        sprechen = 8
    teile = kurzform_nachweis.neubau_pruefen(vorher, nachher, 1, 0, v1, v2, 7, sprechen)
    assert len(teile) == 6
    falsch = [text for text, ok in teile if not ok]
    assert falsch == [] if bruch is None else len(falsch) == 1


def test_bericht_nennt_zeit_und_wert_je_durchgefallenem_fall():
    """Wie im echten Lauf: P4 faellt nur an der Szenengrenze durch; der Bericht zeigt die Stelle, nie den Text."""
    ergebnis = {"bestanden": False,
                "p1": {"bestanden": True, "schlechtester": 0.06, "faelle": []},
                "p2": {"bestanden": True, "schlechtester": 0.0, "faelle": []},
                "p3": {"bestanden": False, "schlechtester": 0.2,
                       "faelle": [{"art": "untertitel", "nr": 3, "text": "Ein erfundener Satz", "zeit_s": 4.5,
                                   "wert_s": 0.2}]},
                "p4": {"bestanden": False, "schlechtester": 1.09, "faelle": [{"zeit_s": 16.02, "wert_s": 1.09},
                                                                           {"zeit_s": 3.0, "wert_s": None,
                                                                            "grund": "x"}]}}
    zeilen = kurzform_nachweis._p_zeilen(ergebnis)
    assert zeilen == ["Pruefung nicht bestanden.",
                      "P1 Wortanfang am Ton: bestanden, schlechtester Wert 0.060 s",
                      "P2 Satzende ausgeklungen: bestanden, schlechtester Wert 0.000 s",
                      "P3 kein Untertitel ueber dem naechsten Bild: durchgefallen, schlechtester Wert 0.200 s",
                      "  Fall bei 4.50 s: Wert 0.20 s",
                      "P4 Luft zwischen zwei Saetzen: durchgefallen, schlechtester Wert 1.090 s",
                      "  Fall bei 16.02 s: Wert 1.09 s",
                      "  Fall bei 3.00 s: Wert kein Messwert"]
    assert not any("erfunden" in z for z in zeilen)


# --- Trockenlauf der ganzen Strecke ------------------------------------------------------------------------------------

def _png(breite: int, hoehe: int) -> bytes:
    from PIL import Image
    puffer = io.BytesIO()
    Image.new("RGB", (breite, hoehe), (90, 120, 90)).save(puffer, "PNG")
    return puffer.getvalue()


class Bilderzeugung:
    """Attrappe der Bilderzeugung: antwortet immer, gibt ein einfarbiges PNG in der verlangten Groesse."""
    URL = "http://127.0.0.1:8188"

    def __init__(self):
        self.bilder = 0

    def laeuft(self):
        return True

    def freigeben(self):
        pass

    def erzeugen(self, text, breite, hoehe, seed, zeitlimit_s=300):
        self.bilder += 1
        return _png(breite, hoehe)

    def erzeugen_flux2(self, text, breite, hoehe, seed, referenzen=(), zeitlimit_s=300):
        return self.erzeugen(text, breite, hoehe, seed)


class Stimme:
    """Attrappe fuer szene_sprechen im Takt: je Satz eine Aufnahme mit Wort-Zeiten, dazu die WAV der Szene."""

    def __init__(self):
        self.texte, self.endhalt = [], []      # endhalt: (Szene, endhalt_s) je Aufruf

    def __call__(self, text, stimme, ordner, **kw):
        from spaces.marketing.claw import video_saetze
        ordner = Path(ordner)
        self.endhalt.append((kurzform_nachweis._szene_aus_ordner(ordner), kw.get("endhalt_s")))
        ordner.mkdir(parents=True, exist_ok=True)
        self.texte.append(text)
        saetze, t = [], 0.2
        for i, s in enumerate(video_saetze.saetze(text), 1):
            name = f"satz-{i:02d}.wav"
            (ordner / name).write_bytes(b"RIFF-" + name.encode())
            worte = []
            for w in s.split():
                worte.append(Wort(w, t, t + 0.3))
                t += 0.35
            saetze.append(Satz(s, worte[0].start_s, worte[-1].ende_s - worte[0].start_s, worte=worte,
                               aufnahme=name, schnitt=(0.02, 0.5)))
            t += 0.4
        (ordner / "stimme.wav").write_bytes(b"RIFF-stimme")
        return Gesprochen(saetze=saetze, engine=LOKALE_ENGINE, rueckfall=False, wav=ordner / "stimme.wav",
                          dauer_s=round(t, 2), takt=bool(kw.get("takt")), worte_quelle="erkannt")


MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 64


class Render:
    """Attrappe fuer szene_rendern: Clip und ablauf.json; merkt die Bilder der Schritte je Szene. Wie der echte
    Renderer legt sie beim ersten Aufruf eine Kopie der Szene im Render-Spiegel ab und laesst sie liegen (so, wie ein
    beendeter Faden seinen Spiegel liegen laesst)."""

    def __init__(self, spiegel: Path):
        self.aufrufe, self.spiegel = [], spiegel

    def __call__(self, szene, gesprochen, marke, ordner, ziel, auftrag_ordner=None):
        schritte = (szene.get("bild") or {}).get("schritte") or []
        self.aufrufe.append((szene["nr"], [(s.get("vorlage"), s.get("datei")) for s in schritte], auftrag_ordner))
        if len(self.aufrufe) == 1:                 # wie video_rendern: der ganze Szenenordner samt Aufnahmen
            kopie = self.spiegel / "szene-0123abcd"
            kopie.mkdir(parents=True)
            (kopie / "index.html").write_text(f"<p>Szene {szene['nr']}</p>", encoding="utf-8")
            for wav in Path(ordner).glob("*.wav"):
                (kopie / wav.name).write_bytes(wav.read_bytes())
        for s in schritte:
            datei = s.get("datei") or ""
            if datei.startswith("auftrag/"):
                assert (Path(auftrag_ordner) / datei.split("/", 1)[1]).is_file()
        ablauf = {"takt": True, "dauer_s": gesprochen.dauer_s,
                  "schritte": [{"vorlage": s.get("vorlage"), "start_s": round(i * 0.5, 3)} for i, s in
                               enumerate(schritte)]}
        (Path(ordner) / "ablauf.json").write_text(json.dumps(ablauf), encoding="utf-8")
        Path(ziel).write_bytes(MP4)
        return gesprochen.dauer_s


def fertigstellen(api, werk):
    """Attrappe fuer video_zusammen.fertigstellen: holt die Clips ueber die API und meldet ein kleines Video."""
    aid = str(werk["auftrag"])
    aid8 = aid.replace("-", "")[:8]
    fassung = int(werk.get("video_fassung") or 0) + 1
    ordner = Path(os.environ["LOCALAPPDATA"]) / "zusammen" / aid8
    ordner.mkdir(parents=True, exist_ok=True)
    for s in sorted(werk["szenen"], key=lambda s: s["nr"]):
        api.holen(aid, s["clip_datei"], ordner / s["clip_datei"])
    name = f"wb-{aid8}-video-f{fassung}.mp4"
    (ordner / name).write_bytes(MP4 + bytes([fassung]))          # jede Fassung ein anderes Video
    api.hochladen(aid, name, ordner / name)
    dauer = sum(float(s["dauer_s"]) for s in werk["szenen"])
    api.fertig(aid, {"datei": name, "bytes": len(MP4) + 1, "dauer_s": round(dauer, 2), "titel": "Probe",
                     "beschreibung": "Probe", "zeitmarken": [], "messnotiz": "", "warnungen": [], "hf_dateien": []})
    return "video"


def _werkbank_ordner(basis: str | None) -> set[str]:
    if not basis:
        return set()
    o = Path(basis) / "VibeMind" / "werkbank"
    return {p.name for p in o.iterdir()} if o.is_dir() else set()


@pytest.mark.skipif(not os.environ.get("MARKETING_TEST_PG_BIN"), reason="Live nur mit Wegwerf-Postgres")
def test_trockenlauf_ganze_strecke(tmp_path, monkeypatch):
    """Ein Konzept nur aus Motiven, ohne Bildordner, durch die ganze Strecke; alle Dienste sind Attrappen."""
    import spaces.marketing.api as api_paket
    from spaces.marketing.workers import werkbank_kurzform
    # api.server frisch importieren, damit er die Schluessel dieses Laufs liest; danach wieder der alte
    monkeypatch.delitem(sys.modules, "spaces.marketing.api.server", raising=False)
    monkeypatch.delattr(api_paket, "server", raising=False)
    echt = os.environ.get("LOCALAPPDATA")
    vorher_echt = _werkbank_ordner(echt)
    umgebung_vorher = dict(os.environ)
    netz_vorher = _netz()
    psql_vorher = _db._run_psql
    schluessel = []
    echte_umgebung = kurzform_nachweis.umgebung

    def umgebung(ziel, *a):
        u = echte_umgebung(ziel, *a)
        schluessel.extend(u[k] for k in kurzform_nachweis._schluessel_namen())
        return u

    monkeypatch.setattr(kurzform_nachweis, "umgebung", umgebung)
    konzept = tmp_path / "eingabe" / "konzept.json"
    konzept.parent.mkdir()
    konzept.write_text(json.dumps(KONZEPT_NUR_MOTIVE, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(kurzform_nachweis, "vorpruefen",
                        lambda k, z, m, **kw: json.loads(Path(k).read_text(encoding="utf-8")))
    gemessen = []

    def ton_ausziehen(video, wav):
        assert Path(video).read_bytes().startswith(MP4)
        Path(wav).write_bytes(b"RIFF-video")

    def video_pruefen(wav, szenen):
        gemessen.append([Path(s) for s in szenen])
        assert all((Path(s) / "ablauf.json").is_file() for s in szenen)
        return {"bestanden": True, **{k: {"bestanden": True, "schlechtester": 0.01} for k in ("p1", "p2", "p3", "p4")}}

    def standbild_lauf(args, zeitlimit_s, cwd, env):
        Path(args[-1]).write_bytes(b"\xff\xd8\xff")
        return 0

    echte_standbilder = kurzform_nachweis.standbilder
    monkeypatch.setattr(kurzform_nachweis, "ton_ausziehen", ton_ausziehen)
    monkeypatch.setattr(kurzform_nachweis, "video_pruefen", video_pruefen)
    monkeypatch.setattr(kurzform_nachweis, "standbilder",
                        lambda v, a, z: echte_standbilder(v, a, z, lauf=standbild_lauf))
    monkeypatch.setattr(kurzform_nachweis, "_laenge", lambda video: 31.0)
    spiegel = tmp_path / "renders"
    _szene(spiegel / "szene-alt00000", "<p>vorher da</p>")
    comfy, stimme, render = Bilderzeugung(), Stimme(), Render(spiegel)
    teile = {"bild": {"comfy": comfy, "schlafen": lambda s: time.sleep(0.2)},
             "werkbank": {"sprechen": stimme, "rendern": render, "fertigstellen": fertigstellen,
                          "stimme_bereit": lambda: True, "stimmen": None, "tageszaehler": None,
                          "schlafen": lambda s: time.sleep(0.2)},
             "warten": lambda s: time.sleep(0.5)}
    ziel = tmp_path / "ziel"

    erg = kurzform_nachweis.nachweis(konzept, ziel, "", Path(os.environ["MARKETING_TEST_PG_BIN"]), 0.0, 5, True,
                                     speicher_lauf=0.0, zurueckstellen=True, render_spiegel=spiegel, teile=teile)

    assert erg["bestanden"] is True and erg["video_fassung"] == 2 and erg["festgehalten"] is False
    n = len(werkbank_kurzform.motive_aus(KONZEPT_NUR_MOTIVE))
    motive = sorted((m["abschnitt"], m["bild"], m["stand"], m["fassung"], m["erledigt"]) for m in erg["motive"])
    assert len(motive) == n and motive[0] == (1, 0, "fertig", 2, True)
    assert all(m[2:] == ("fertig", 1, True) for m in motive[1:])
    aid8 = erg["aid"].replace("-", "")[:8]
    auftrag = ziel / "lokal" / "VibeMind" / "werkbank" / aid8 / "auftrag"
    assert {"m01-0-f1.jpg", "m01-0-f2.jpg"} <= {p.name for p in auftrag.iterdir()}
    erste = next(schritte for nr, schritte, _ in render.aufrufe if nr == 1)
    assert erste[0] == ("bildszene", "auftrag/m01-0-f1.jpg")
    letzte = [schritte for nr, schritte, _ in render.aufrufe if nr == 1][-1]
    assert letzte[0] == ("bildszene", "auftrag/m01-0-f2.jpg")
    assert all(d is None or d.startswith("auftrag/m") for _, schritte, _ in render.aufrufe for _, d in schritte)
    assert erg["sprechen_vorher"] == erg["sprechen_nachher"] == len(stimme.texte)
    # Halt am Ende nur in der letzten Szene (Befund aus dem echten Lauf: beide Szenen trugen ENDHALT_S)
    from spaces.marketing.workers import video_takt
    letzte_nr = max(s["nr"] for s in erg["szenen"])
    assert len(erg["szenen"]) >= 2 and sorted({nr for nr, _ in stimme.endhalt}) == [s["nr"] for s in erg["szenen"]]
    assert stimme.endhalt == [(nr, video_takt.ENDHALT_S if nr == letzte_nr else 0.0) for nr, _ in stimme.endhalt]
    assert comfy.bilder == n + 1
    assert (ziel / "video.mp4").read_bytes() == MP4 + b"\x01" and (ziel / "video-2.mp4").read_bytes() == MP4 + b"\x02"
    assert json.loads((ziel / "pruefung.json").read_text(encoding="utf-8"))["bestanden"] is True
    assert json.loads((ziel / "pruefung-2.json").read_text(encoding="utf-8"))["bestanden"] is True
    assert len(gemessen) == 2 and all(len(g) == len(erg["szenen"]) for g in gemessen)
    assert len(list((ziel / "motive").iterdir())) == n + 1
    assert (ziel / "standbilder").is_dir() and any((ziel / "standbilder").iterdir())
    assert len(erg["neubau"]) == 6 and all(ok for _, ok in erg["neubau"])
    bericht = (ziel / "bericht.txt").read_text(encoding="utf-8")
    assert "ohne Sprechen: ja" in bericht and "P1" in bericht and "P4" in bericht
    assert f"{n} erzeugt, 0 als Ersatzbild 1" in bericht
    assert "Render-Spiegel im Repository: 1 eigene entfernt, 0 stehen gelassen" in bericht
    assert kurzform_nachweis.SATZ_BILD_LAEUFT_WEITER in bericht
    assert sorted(p.name for p in spiegel.iterdir()) == ["szene-alt00000"]
    for verboten in (str(tmp_path), "Teig", "Morgen", os.environ.get("MARKETING_TEST_PG_BIN", "-")):
        assert verboten not in bericht
    protokoll = (ziel / "protokoll.txt").read_text(encoding="utf-8")
    assert len(schluessel) == len(kurzform_nachweis._schluessel_namen())
    for s in schluessel:
        assert s not in bericht and s not in protokoll
    assert "Traceback" not in protokoll
    # alles zurueck: Umgebung, Netz, Datenbankweg, Faeden, Wegwerf-Postgres
    assert dict(os.environ) == umgebung_vorher
    assert _netz() == netz_vorher
    assert _db._run_psql is psql_vorher
    assert not any(t.name.startswith("nachweis-") and t.is_alive() for t in threading.enumerate())
    assert not (ziel / "pg").exists()
    assert _werkbank_ordner(echt) == vorher_echt
