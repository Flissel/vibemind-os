"""Lippen-Baustein (Plan 2026-12-24, Aufgabe 6): Adresse, Vorbereiten, Tonstueck, Lauf, Sperre, Speicher, Felder.

Kein Test ruft die Lippen-Laufzeit: `oeffnen`, `senden`, `lauf`, `pruefen`, `bewegen` sind nachgebaut. Nur
test_echter_oeffner_* spricht mit einem Wegwerf-Server, den der Test selbst auf 127.0.0.1 startet."""
import functools
import hashlib
import http.server
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
import wave
from pathlib import Path

import pytest

from spaces.marketing.claw import video_figuren, video_setup
from spaces.marketing.workers import lippen, video_rendern
from spaces.marketing.workers.tests.ton_helfer import als_wav, ton
from spaces.marketing.workers.video_rendern import RenderFehler

URL = "http://127.0.0.1:8901"
PNG = b"\x89PNG\r\n\x1a\n"
CLIP = b"\x00\x00\x00\x18ftypmp42" + b"\x01" * 64
FASSUNG = hashlib.sha256(CLIP).hexdigest()
KENNUNG = "sprecherin"


def _sinus(pfad: Path, sekunden: float, rate: int = 24000) -> Path:
    pfad.write_bytes(als_wav(ton(sekunden, rate=rate), rate))
    return pfad


def _stufen(pfad: Path, sekunden: int, rate: int = 24000) -> Path:
    """Jede Sekunde ein anderer Pegel: Fenster an verschiedenen Stellen haben verschiedene Bytes (ein reiner Sinus
    wiederholt sich alle 50 ms genau)."""
    pfad.write_bytes(als_wav(b"".join(ton(1.0, pegel=1000 + 500 * i, rate=rate) for i in range(sekunden)), rate))
    return pfad


def _dauer(wav: Path) -> float:
    with wave.open(str(wav)) as w:
        return w.getnframes() / w.getframerate()


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    ort = tmp_path / "figuren"
    monkeypatch.setenv("WERKBANK_FIGUREN_ABLAGE", str(ort))
    return ort


# --- Adresse und Obergrenze ---------------------------------------------------------------------------------------

def test_adresse_nur_lokal():
    assert lippen.adresse({}) is None
    assert lippen.adresse({"WERKBANK_LIPPEN_URL": "http://127.0.0.1:8901/"}) == "http://127.0.0.1:8901"
    for falsch in ("http://localhost:8901", "https://127.0.0.1:8901", "http://127.0.0.1", "http://10.0.0.5:8901",
                   "http://nutzer@127.0.0.1:8901", "http://127.0.0.1:8901/pfad", "http://127.0.0.1:8901?x=1"):
        assert lippen.adresse({"WERKBANK_LIPPEN_URL": falsch}) is None


def test_adresse_weitere_falsche_formen():
    for falsch in ("http://127.0.0.1:0", "http://127.0.0.1:99999", "http://127.0.0.1:8901#a", "http://127.0.0.1.:8901",
                   "http://[::1]:8901", "http://127.0.0.1:8901\\x", " ", "http://127.0.0.1:89a1"):
        assert lippen.adresse({"WERKBANK_LIPPEN_URL": falsch}) is None
    assert lippen.adresse({"WERKBANK_LIPPEN_URL": "  http://127.0.0.1:8901  "}) == "http://127.0.0.1:8901"


def test_adresse_liest_umgebung(monkeypatch):
    monkeypatch.setenv("WERKBANK_LIPPEN_URL", "http://127.0.0.1:8902")
    assert lippen.adresse() == "http://127.0.0.1:8902"
    monkeypatch.delenv("WERKBANK_LIPPEN_URL")
    assert lippen.adresse() is None


def test_max_s():
    assert lippen.max_s({}) == 40.0
    assert lippen.max_s({"WERKBANK_LIPPEN_MAX_S": "12.5"}) == 12.5
    for falsch in ("", "viel", "-1", "nan", "inf", "0"):
        assert lippen.max_s({"WERKBANK_LIPPEN_MAX_S": falsch}) == 40.0
    assert lippen.max_s({"WERKBANK_LIPPEN_MAX_S": "5000"}) == 600.0       # Deckel


# --- erreichbar ---------------------------------------------------------------------------------------------------

class Antwort:
    def __init__(self, status: int, rumpf: bytes = b""):
        self.status, self.rumpf = status, rumpf

    def read(self, n=-1):
        return self.rumpf

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_erreichbar():
    aufrufe = []

    def oeffnen_mit(status=None, fehler=None):
        def oeffnen(anfrage, timeout):
            aufrufe.append((anfrage.full_url, anfrage.get_method(), timeout))
            if fehler is not None:
                raise fehler
            return Antwort(status)
        return oeffnen

    assert lippen.erreichbar(URL, oeffnen_mit(200)) is True
    assert aufrufe == [(URL + "/healthz", "GET", 5)]
    assert lippen.erreichbar(URL, oeffnen_mit(503)) is False
    assert lippen.erreichbar(URL, oeffnen_mit(fehler=OSError("weg"))) is False
    assert lippen.erreichbar(URL, oeffnen_mit(fehler=socket.timeout("zu lange"))) is False
    assert lippen.erreichbar(URL, oeffnen_mit(fehler=TimeoutError())) is False
    assert len(aufrufe) == 5


def test_erreichbar_fremde_adresse_ruft_nichts():
    def nie(*a, **k):
        raise AssertionError("keine Anfrage an eine fremde Adresse")
    assert lippen.erreichbar("http://localhost:8901", nie) is False
    assert lippen.erreichbar("http://10.0.0.5:8901", nie) is False


# --- Argumente ----------------------------------------------------------------------------------------------------

def test_vorbereiten_argumente():
    a = lippen.vorbereiten_argumente(Path("q.mp4"), Path("z.mp4"), "ende")
    assert a[:6] == ["ffmpeg", "-y", "-loglevel", "error", "-t", "10"]
    assert "-an" in a and a[a.index("-map_metadata") + 1] == "-1" and a[-1] == "z.mp4"
    vf = a[a.index("-vf") + 1]
    assert vf == ("crop='min(iw,ih)':'min(iw,ih)':'(iw-min(iw,ih))*1':'(ih-min(iw,ih))*1',"
                  "scale=480:480,fps=25")
    assert "*0.5'" in lippen.vorbereiten_argumente(Path("q"), Path("z"), "mitte")[a.index("-vf") + 1]
    assert "*0'" in lippen.vorbereiten_argumente(Path("q"), Path("z"), "anfang")[a.index("-vf") + 1]


def test_vorbereiten_argumente_rest():
    a = lippen.vorbereiten_argumente(Path("q.mp4"), Path("z.mp4"), "mitte")
    # Eingabe festgelegt: nur Datei, nur MP4/MOV, nichts raten (vor -i, hinter -t 10)
    assert a[4:12] == ["-t", "10", "-protocol_whitelist", "file", "-f", "mov", "-i", "q.mp4"]
    assert a.count("-i") == 1 and a.count("-f") == 1
    hinter = a[a.index("-vf") + 2:]
    assert hinter == ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", "z.mp4"]
    for paar in (["-map", "0:v:0"], ["-map_chapters", "-1"]):
        i = a.index(paar[0])
        assert a[i:i + 2] == paar
    assert "-sn" in a and "-dn" in a


def test_standbild_argumente():
    assert lippen.standbild_argumente(Path("b.mp4"), Path("zu.png")) == [
        "ffmpeg", "-y", "-loglevel", "error", "-i", "b.mp4", "-frames:v", "1", "-vf", "scale=640:640", "zu.png"]


# --- vorbereiten --------------------------------------------------------------------------------------------------

class Lauf:
    """Nachgebautes video_rendern._lauf: legt die Zieldatei an (Video oder PNG) und gibt `code`."""

    def __init__(self, code: int = 0, fehler: Exception | None = None, standbild_code: int = 0):
        self.code, self.fehler, self.standbild_code = code, fehler, standbild_code
        self.aufrufe: list[tuple[list[str], float]] = []

    def __call__(self, args, zeitlimit_s, cwd, env, protokoll=None):
        self.aufrufe.append((list(args), zeitlimit_s))
        if self.fehler is not None:
            raise self.fehler
        ziel = Path(args[-1])
        standbild = ziel.suffix == ".png"
        ziel.write_bytes(PNG + b"bild" if standbild else b"video-bytes")
        return self.standbild_code if standbild else self.code


def pruefen_mit(**werte):
    def pruefen(pfad):
        return dict(werte)
    return pruefen


VIER = ("bereit.mp4", "zu.png", "halb.png", "offen.png")


def test_vorbereiten(tmp_path):
    ordner = tmp_path / "satz"
    ordner.mkdir()
    lauf = Lauf()
    assert lippen.vorbereiten(tmp_path / "clip.mp4", ordner, "mitte", lauf=lauf,
                              pruefen=pruefen_mit(dauer_s=10.0, breite=480, hoehe=480)) is True
    for name in VIER:
        assert (ordner / name).is_file()
    pngs = [(ordner / f"{t}.png").read_bytes() for t in ("zu", "halb", "offen")]
    assert pngs[0].startswith(PNG) and pngs[0] == pngs[1] == pngs[2]
    assert lauf.aufrufe[0][0] == lippen.vorbereiten_argumente(tmp_path / "clip.mp4", ordner / "bereit.mp4", "mitte")
    assert lauf.aufrufe[1][0] == lippen.standbild_argumente(ordner / "bereit.mp4", ordner / "zu.png")
    assert all(zeit == lippen.VORBEREITEN_ZEIT_S == 120 for _, zeit in lauf.aufrufe)


@pytest.mark.parametrize("lauf, pruefen", [
    (Lauf(), pruefen_mit(dauer_s=2.9, breite=480, hoehe=480)),           # zu kurz
    (Lauf(), pruefen_mit(dauer_s=10.0)),                                 # keine Breite
    (Lauf(), pruefen_mit(dauer_s=10.0, breite=640, hoehe=480)),          # falsche Masse
    (Lauf(), pruefen_mit(dauer_s=12.0, breite=480, hoehe=480)),          # zu lang
    (Lauf(code=1), pruefen_mit(dauer_s=10.0, breite=480, hoehe=480)),    # ffmpeg scheitert
    (Lauf(standbild_code=1), pruefen_mit(dauer_s=10.0, breite=480, hoehe=480)),
    (Lauf(fehler=RenderFehler("Zeitlimit beim Rendern ueberschritten.")),
     pruefen_mit(dauer_s=10.0, breite=480, hoehe=480)),                  # Zeitlimit
    (Lauf(), lambda p: (_ for _ in ()).throw(RenderFehler("Video ohne Bildspur."))),
], ids=["kurz", "ohne_breite", "masse", "lang", "lauf_1", "standbild_1", "zeitlimit", "pruefen_wirft"])
def test_vorbereiten_scheitert_ohne_reste(tmp_path, lauf, pruefen):
    ordner = tmp_path / "satz"
    ordner.mkdir()
    assert lippen.vorbereiten(tmp_path / "clip.mp4", ordner, "mitte", lauf=lauf, pruefen=pruefen) is False
    for name in VIER:
        assert not (ordner / name).exists()


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                    reason="ffmpeg oder ffprobe fehlt auf diesem Rechner")
def test_vorbereiten_echt_mit_testbild(tmp_path):
    """Echtes ffmpeg auf einem erzeugten Testbild (klein, wenige Sekunden): Filter und Pruefung passen zusammen."""
    quelle = tmp_path / "quelle.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=30",
                        "-t", "4", "-pix_fmt", "yuv420p", str(quelle)],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    assert r.returncode == 0
    ordner = tmp_path / "satz"
    ordner.mkdir()
    assert lippen.vorbereiten(quelle, ordner, "ende") is True
    info = video_rendern.pruefen(ordner / "bereit.mp4")
    assert (info["breite"], info["hoehe"], info["fps"], info["ton"]) == (480, 480, 25, False)
    assert abs(info["dauer_s"] - 4.0) < 0.2
    assert (ordner / "zu.png").read_bytes().startswith(PNG)


def test_vorbereiten_mit_person_dateien(ablage):
    """Der Vertrag mit video_figuren.person_dateien: der Satz landet im Ziel."""
    satz = video_figuren.person_dateien(
        KENNUNG, FASSUNG, "ende", lambda k: CLIP,
        lambda q, o, a: lippen.vorbereiten(q, o, a, lauf=Lauf(),
                                           pruefen=pruefen_mit(dauer_s=5.0, breite=480, hoehe=480)))
    assert set(satz) == {"bereit", "zu", "halb", "offen"}
    assert satz["bereit"] == ablage / KENNUNG / FASSUNG / "bereit.mp4"


# --- Tonstueck ----------------------------------------------------------------------------------------------------

def test_ton_stueck(tmp_path):
    wav = _sinus(tmp_path / "ton.wav", sekunden=4.0, rate=24000)
    assert lippen.ton_stueck(wav, 1.0, 2.0, tmp_path / "stueck.wav")
    with wave.open(str(tmp_path / "stueck.wav")) as w:
        assert w.getframerate() == 24000 and abs(w.getnframes() / 24000 - 2.0) < 0.01
    assert not lippen.ton_stueck(wav, 5.0, 1.0, tmp_path / "leer.wav")      # hinter dem Ende
    assert not lippen.ton_stueck(tmp_path / "fehlt.wav", 0, 1, tmp_path / "x.wav")


def test_ton_stueck_kappt_und_ist_genau(tmp_path):
    roh = ton(4.0)
    wav = tmp_path / "ton.wav"
    wav.write_bytes(als_wav(roh))
    assert lippen.ton_stueck(wav, 3.0, 5.0, tmp_path / "rest.wav")          # am Ende gekappt
    with wave.open(str(tmp_path / "rest.wav")) as w:
        assert w.getnframes() == 24000 and w.readframes(w.getnframes()) == roh[3 * 24000 * 2:]
    assert not lippen.ton_stueck(wav, 0.0, 0.0, tmp_path / "null.wav")
    assert not lippen.ton_stueck(wav, float("nan"), 1.0, tmp_path / "nan.wav")
    assert not lippen.ton_stueck(wav, -1.0, 1.0, tmp_path / "neg.wav")
    kaputt = tmp_path / "kaputt.wav"
    kaputt.write_bytes(b"RIFF....kein wav")
    assert not lippen.ton_stueck(kaputt, 0.0, 1.0, tmp_path / "k.wav")
    assert not any((tmp_path / n).exists() for n in ("null.wav", "nan.wav", "neg.wav", "k.wav", "leer.wav"))


# --- bewegen ------------------------------------------------------------------------------------------------------

class Senden:
    def __init__(self, status: int = 200, rumpf: bytes = b"video-mit-lippen", fehler: Exception | None = None):
        self.status, self.rumpf, self.fehler = status, rumpf, fehler
        self.aufrufe: list[tuple] = []

    def __call__(self, methode, url, daten, kopf, zeitlimit_s):
        self.aufrufe.append((methode, url, daten, dict(kopf), zeitlimit_s))
        if self.fehler is not None:
            raise self.fehler
        return self.status, self.rumpf


def _teile(daten: bytes, kopf: dict) -> dict[str, tuple[str | None, bytes]]:
    """Mehrteiligen Rumpf zerlegen: {Feld: (Dateiname oder None, Inhalt)}."""
    art = kopf["Content-Type"]
    assert art.startswith("multipart/form-data; boundary=")
    grenze = art.split("boundary=", 1)[1].encode()
    teile = {}
    for stueck in daten.split(b"--" + grenze)[1:]:
        if stueck.startswith(b"--"):
            break
        kopfzeilen, _, inhalt = stueck[2:].partition(b"\r\n\r\n")
        zeile = kopfzeilen.split(b"\r\n")[0].decode()
        name = zeile.split('name="', 1)[1].split('"', 1)[0]
        datei = zeile.split('filename="', 1)[1].split('"', 1)[0] if "filename=" in zeile else None
        teile[name] = (datei, inhalt[:-2])
    return teile


def _bewegen_dateien(tmp_path):
    bereit = tmp_path / "bereit.mp4"
    bereit.write_bytes(b"bereit-video")
    stueck = _sinus(tmp_path / "stueck.wav", 2.0)
    ziel_ordner = tmp_path / "aus"
    ziel_ordner.mkdir()
    return bereit, stueck, ziel_ordner / "lippen.mp4"


def test_bewegen_schickt_mehrteilig(tmp_path):
    bereit, stueck, ziel = _bewegen_dateien(tmp_path)
    senden = Senden()
    geprueft = []

    def pruefen(pfad):
        geprueft.append(Path(pfad).read_bytes())
        return {"breite": 480, "hoehe": 480, "fps": 25, "dauer_s": _dauer(stueck), "ton": False}

    assert lippen.bewegen(URL, bereit, stueck, ziel, senden=senden, pruefen=pruefen) is True
    [(methode, url, daten, kopf, zeit)] = senden.aufrufe
    assert (methode, url, zeit) == ("POST", URL + "/lipsync", 900)
    teile = _teile(daten, kopf)
    assert teile["video"] == ("bereit.mp4", b"bereit-video")
    assert teile["audio"] == ("ton.wav", stueck.read_bytes())
    assert teile["fps_num"] == (None, b"25") and teile["fps_den"] == (None, b"1")
    assert ziel.read_bytes() == b"video-mit-lippen" and geprueft == [b"video-mit-lippen"]
    assert sorted(p.name for p in ziel.parent.iterdir()) == ["lippen.mp4"]


def _video(dauer_s):
    return lambda pfad: {"breite": 480, "hoehe": 480, "fps": 25, "dauer_s": dauer_s, "ton": False}


def _ohne_bildspur(pfad):
    raise RenderFehler("Video ohne Bildspur.")


@pytest.mark.parametrize("senden, pruefen", [
    (Senden(status=500), _video(2.0)),
    (Senden(rumpf=b""), _video(2.0)),
    (Senden(), _ohne_bildspur),
    (Senden(), lambda pfad: {"dauer_s": 2.0, "ton": True}),               # Antwort ohne Breite: keine Bildspur
    (Senden(), lambda pfad: {"breite": 480, "dauer_s": 2.0}),             # ohne Hoehe
    (Senden(), _video(3.0)),
    (Senden(), _video(1.0)),
    (Senden(), lambda pfad: "kein dict"),
    (Senden(fehler=OSError("Verbindung")), _video(2.0)),
    (Senden(fehler=ConnectionRefusedError()), _video(2.0)),
], ids=["status_500", "leer", "ohne_bildspur", "ohne_breite", "ohne_hoehe", "laenger", "kuerzer", "pruefen_kaputt",
        "wirft", "abgewiesen"])
def test_bewegen_lehnt_ab(tmp_path, senden, pruefen):
    bereit, stueck, ziel = _bewegen_dateien(tmp_path)
    assert lippen.bewegen(URL, bereit, stueck, ziel, senden=senden, pruefen=pruefen) is False
    assert list(ziel.parent.iterdir()) == []                              # auch keine temporaere Datei


def test_bewegen_zeitlimit_ist_falsch_und_eigen(tmp_path):
    """senden wirft TimeoutError (Client gab auf): ZEITLIMIT, falsch wie False, nichts am Ziel."""
    bereit, stueck, ziel = _bewegen_dateien(tmp_path)
    antwort = lippen.bewegen(URL, bereit, stueck, ziel, senden=Senden(fehler=TimeoutError()), pruefen=_video(2.0))
    assert antwort is lippen.ZEITLIMIT and not antwort and antwort is not False
    assert list(ziel.parent.iterdir()) == []


def test_bewegen_ohne_dauer_ist_kein_video(tmp_path):
    """pruefen meldet 0,0, wenn die Dauer fehlt: beim kuerzesten Fenster (0,5 s) waere |0 - 0,5| <= 0,5."""
    bereit = tmp_path / "bereit.mp4"
    bereit.write_bytes(b"bereit-video")
    stueck = _sinus(tmp_path / "stueck.wav", 0.5)
    (tmp_path / "aus").mkdir()
    assert lippen.bewegen(URL, bereit, stueck, tmp_path / "aus" / "z.mp4", senden=Senden(),
                          pruefen=_video(0.0)) is False
    assert list((tmp_path / "aus").iterdir()) == []


def test_bewegen_toleranz_und_grenzen(tmp_path):
    bereit, stueck, ziel = _bewegen_dateien(tmp_path)
    assert lippen.bewegen(URL, bereit, stueck, ziel, senden=Senden(), pruefen=_video(2.5)) is True
    ziel.unlink()

    def nie(*a, **k):
        raise AssertionError("keine Anfrage an eine fremde Adresse")
    assert lippen.bewegen("http://localhost:8901", bereit, stueck, ziel, senden=nie, pruefen=_video(2.0)) is False
    gross = Senden(rumpf=b"x" * 16)
    alt = lippen.ANTWORT_MAX
    try:
        lippen.ANTWORT_MAX = 8
        assert lippen.bewegen(URL, bereit, stueck, ziel, senden=gross, pruefen=_video(2.0)) is False
    finally:
        lippen.ANTWORT_MAX = alt
    assert list(ziel.parent.iterdir()) == []


# --- Lippen.clip --------------------------------------------------------------------------------------------------

def _person(ablage: Path) -> Path:
    ordner = ablage / KENNUNG / FASSUNG
    ordner.mkdir(parents=True)
    (ordner / "clip.mp4").write_bytes(CLIP)
    bereit = ordner / "bereit.mp4"
    bereit.write_bytes(b"bereit-video")
    return bereit


class Bewegen:
    """Nachgebautes bewegen: schreibt bei Erfolg ein Video ans Ziel."""

    def __init__(self, ergebnis: bool = True, fehler: Exception | None = None, sperre: Path | None = None):
        self.ergebnis, self.fehler, self.sperre = ergebnis, fehler, sperre
        self.aufrufe: list[tuple] = []
        self.sperre_gesehen: list[bool] = []

    def __call__(self, url, bereit, ton, ziel):
        self.aufrufe.append((url, bereit, Path(ton).read_bytes(), ziel))
        if self.sperre is not None:
            self.sperre_gesehen.append(self.sperre.exists())
        if self.fehler is not None:
            raise self.fehler
        if self.ergebnis:
            Path(ziel).write_bytes(b"lippen:" + Path(ton).read_bytes()[-16:])
        return self.ergebnis


def _lippen(ablage, bewegen, max_s=40.0, **kw):
    return lippen.Lippen(URL, KENNUNG, FASSUNG, _person(ablage), max_s, wurzel=ablage, bewegen=bewegen, **kw)


def _reste(ablage: Path) -> list[str]:
    """Alles unter der Ablage ausser dem Satz der Person (Sperre, temporaere Ordner)."""
    satz = {"clip.mp4", "bereit.mp4", "lippen"}
    namen = []
    for p in ablage.rglob("*"):
        rel = p.relative_to(ablage).parts
        if rel in ((KENNUNG,), (KENNUNG, FASSUNG)) or (len(rel) == 3 and rel[2] in satz):
            continue
        if len(rel) == 4 and rel[2] == "lippen":
            continue
        namen.append("/".join(rel))
    return namen


def test_lippen_clip_speichert_und_nutzt_wieder(ablage, tmp_path):
    wav = _sinus(tmp_path / "ton.wav", 8.0)
    bewegen = Bewegen()
    l = _lippen(ablage, bewegen)
    eins = l.clip(wav, 1.0, 2.0)
    zwei = l.clip(wav, 1.0, 2.0)
    assert eins is not None and eins == zwei and len(bewegen.aufrufe) == 1
    assert eins.parent == ablage / KENNUNG / FASSUNG / "lippen"
    stueck = bewegen.aufrufe[0][2]
    assert eins.name == hashlib.sha256(stueck).hexdigest() + ".mp4"
    assert eins.read_bytes().startswith(b"lippen:")
    url, bereit, _, _ = bewegen.aufrufe[0]
    assert url == URL and bereit == ablage / KENNUNG / FASSUNG / "bereit.mp4"
    assert (l.ausfaelle, l.gekappt, l.verbraucht_s) == (0, 0, 2.0)
    assert _reste(ablage) == []


def test_lippen_obergrenze(ablage, tmp_path):
    wav = _stufen(tmp_path / "ton.wav", 12)
    bewegen = Bewegen()
    l = _lippen(ablage, bewegen, max_s=10)
    assert l.clip(wav, 0.0, 6.0) is not None
    assert l.clip(wav, 6.0, 6.0) is None
    assert l.gekappt == 1 and l.ausfaelle == 0 and len(bewegen.aufrufe) == 1 and l.verbraucht_s == 6.0


def test_lippen_ausfall_zaehlt(ablage, tmp_path):
    wav = _sinus(tmp_path / "ton.wav", 4.0)
    bereit = _person(ablage)
    for bewegen in (Bewegen(ergebnis=False), Bewegen(fehler=RuntimeError("kaputt"))):
        l = lippen.Lippen(URL, KENNUNG, FASSUNG, bereit, 40.0, wurzel=ablage, bewegen=bewegen)
        assert l.clip(wav, 0.0, 2.0) is None
        assert l.ausfaelle == 1 and l.gekappt == 0 and len(bewegen.aufrufe) == 1
        lippen_ordner = ablage / KENNUNG / FASSUNG / "lippen"
        assert not lippen_ordner.exists() or list(lippen_ordner.iterdir()) == []
        assert _reste(ablage) == []


def test_lippen_zu_kurzes_fenster(ablage, tmp_path):
    wav = _sinus(tmp_path / "ton.wav", 4.0)
    bewegen = Bewegen()
    l = _lippen(ablage, bewegen)
    assert l.clip(wav, 0.0, 0.3) is None
    assert l.clip(wav, 0.0, float("nan")) is None
    assert bewegen.aufrufe == [] and (l.ausfaelle, l.gekappt, l.verbraucht_s) == (0, 0, 0.0)


def test_lippen_tonstueck_fehlt_ist_ausfall(ablage, tmp_path):
    bewegen = Bewegen()
    l = _lippen(ablage, bewegen)
    assert l.clip(tmp_path / "fehlt.wav", 0.0, 2.0) is None
    assert bewegen.aufrufe == [] and l.ausfaelle == 1 and _reste(ablage) == []


def test_lippen_fremde_adresse_nimmt_keine_sperre(ablage, tmp_path):
    wav = _sinus(tmp_path / "ton.wav", 4.0)
    bewegen = Bewegen()
    l = lippen.Lippen("http://localhost:8901", KENNUNG, FASSUNG, _person(ablage), 40.0, wurzel=ablage,
                      bewegen=bewegen, warte=lambda s: pytest.fail("darf nicht warten"))
    (ablage / video_figuren.SPERRE).write_text("fremd")                    # waere sie gefragt, wartete clip
    assert l.clip(wav, 0.0, 2.0) is None
    assert bewegen.aufrufe == [] and l.ausfaelle == 1 and l.verbraucht_s == 0.0 and l.gekappt == 0
    assert (ablage / video_figuren.SPERRE).read_text() == "fremd"


def test_lippen_gibt_die_normierte_adresse_weiter(ablage, tmp_path):
    wav = _sinus(tmp_path / "ton.wav", 4.0)
    bewegen = Bewegen()
    l = lippen.Lippen(URL + "/", KENNUNG, FASSUNG, _person(ablage), 40.0, wurzel=ablage, bewegen=bewegen)
    assert l.clip(wav, 0.0, 2.0) is not None and bewegen.aufrufe[0][0] == URL


def test_lippen_kuerzestes_fenster_ohne_dauer_wird_nicht_gespeichert(ablage, tmp_path):
    wav = _sinus(tmp_path / "ton.wav", 4.0)
    bewegen = functools.partial(lippen.bewegen, senden=Senden(), pruefen=_video(0.0))
    l = _lippen(ablage, bewegen)
    assert l.clip(wav, 0.0, 0.5) is None
    assert l.ausfaelle == 1 and l.verbraucht_s == 0.5
    lippen_ordner = ablage / KENNUNG / FASSUNG / "lippen"
    assert not lippen_ordner.exists() or list(lippen_ordner.iterdir()) == []
    assert _reste(ablage) == []


def test_lippen_logzeilen_ohne_kennung_und_pfad(ablage, tmp_path, caplog):
    wav = _sinus(tmp_path / "ton.wav", 4.0)
    caplog.set_level(logging.DEBUG, logger="lippen")
    l = _lippen(ablage, Bewegen(ergebnis=False))
    l.clip(wav, 0.0, 2.0)
    lippen.bewegen(URL, tmp_path / "fehlt.mp4", wav, tmp_path / "z.mp4", senden=Senden(status=500))
    lippen.vorbereiten(tmp_path / "q.mp4", tmp_path, "mitte", lauf=Lauf(code=1), pruefen=_video(5.0))
    assert caplog.records
    for r in caplog.records:
        text = r.getMessage()
        assert KENNUNG not in text and FASSUNG not in text and str(tmp_path) not in text and "127.0.0.1" not in text


# --- Sperre -------------------------------------------------------------------------------------------------------

def test_sperre_wartet_und_uebernimmt(ablage, tmp_path):
    wav = _stufen(tmp_path / "ton.wav", 8)
    sperre = ablage / video_figuren.SPERRE

    # frisch: warten, bis ein anderer sie entfernt
    bewegen = Bewegen(sperre=sperre)
    gewartet = []

    def warte(s):
        gewartet.append(s)
        if len(gewartet) == 3:
            sperre.unlink()

    l = _lippen(ablage, bewegen, warte=warte, jetzt=lambda: os.stat(sperre).st_mtime + 10 if sperre.exists() else 0)
    sperre.write_text("anderer")
    assert l.clip(wav, 0.0, 2.0) is not None
    assert gewartet == [2.0, 2.0, 2.0] and len(bewegen.aufrufe) == 1 and bewegen.sperre_gesehen == [True]
    assert not sperre.exists()

    # liegen geblieben (aelter als 960 Sekunden): sofort
    bewegen = Bewegen(sperre=sperre)
    sperre.write_text("alt")
    alt = os.stat(sperre).st_mtime
    l2 = lippen.Lippen(URL, KENNUNG, FASSUNG, ablage / KENNUNG / FASSUNG / "bereit.mp4", 40.0, wurzel=ablage,
                       bewegen=bewegen, warte=lambda s: pytest.fail("darf nicht warten"), jetzt=lambda: alt + 961)
    assert l2.clip(wav, 2.0, 2.0) is not None
    assert len(bewegen.aufrufe) == 1 and bewegen.sperre_gesehen == [True] and not sperre.exists()

    # gescheiterter und werfender Lauf: die Sperre ist danach weg (Zeitlimit: test_sperre_bleibt_nach_zeitlimit_*)
    for b in (Bewegen(ergebnis=False, sperre=sperre), Bewegen(fehler=RuntimeError("kaputt"), sperre=sperre)):
        l3 = lippen.Lippen(URL, KENNUNG, FASSUNG, ablage / KENNUNG / FASSUNG / "bereit.mp4", 40.0, wurzel=ablage,
                           bewegen=b)
        assert l3.clip(wav, 4.0, 2.0) is None
        assert b.sperre_gesehen == [True] and not sperre.exists() and l3.ausfaelle == 1
    assert _reste(ablage) == []


def test_sperre_wartet_und_findet_fertiges_ergebnis(ablage, tmp_path):
    """Waehrend des Wartens hat der andere Prozess genau dieses Tonstueck gebaut: kein zweiter Lauf."""
    wav = _sinus(tmp_path / "ton.wav", 4.0)
    sperre = ablage / video_figuren.SPERRE
    stueck = tmp_path / "stueck.wav"
    assert lippen.ton_stueck(wav, 0.0, 2.0, stueck)
    schluessel = hashlib.sha256(stueck.read_bytes()).hexdigest()

    def warte(s):
        ziel = video_figuren.lippen_pfad(KENNUNG, FASSUNG, schluessel, ablage)
        ziel.write_bytes(b"vom anderen")
        sperre.unlink()

    bewegen = Bewegen()
    l = _lippen(ablage, bewegen, warte=warte, jetzt=lambda: os.stat(sperre).st_mtime if sperre.exists() else 0)
    sperre.write_text("anderer")
    pfad = l.clip(wav, 0.0, 2.0)
    assert pfad is not None and pfad.read_bytes() == b"vom anderen" and bewegen.aufrufe == []
    assert not sperre.exists()


class Abbruch(Exception):
    """Beendet ein Warten im Test."""


def _abbruch_nach(n: int):
    gewartet = []

    def warte(s):
        gewartet.append(s)
        if len(gewartet) >= n:
            raise Abbruch()
    return warte


def _alt_machen(pfad: Path, sekunden: float = 2000) -> None:
    t = time.time() - sekunden
    os.utime(pfad, (t, t))


def _liegen_gebliebene(pfad: Path) -> Path:
    pfad.write_text("tot")
    _alt_machen(pfad)
    return pfad


def _faden_laeuft() -> bool:
    return any(t.name == "lippen-sperre" and t.is_alive() for t in threading.enumerate())


def test_sperre_ausgaenge_geben_frei(ablage, tmp_path):
    """Erfolg, Ablehnung, Statusfehler, abgewiesene Verbindung, abgelehntes Ergebnis, Ausnahme, Strg+C: frei."""
    wav = _stufen(tmp_path / "ton.wav", 12)
    sperre = ablage / video_figuren.SPERRE
    bereit = _person(ablage)
    faelle = [Bewegen(sperre=sperre), Bewegen(ergebnis=False, sperre=sperre),
              Bewegen(fehler=RuntimeError("kaputt"), sperre=sperre),
              functools.partial(lippen.bewegen, senden=Senden(status=500), pruefen=_video(1.0)),
              functools.partial(lippen.bewegen, senden=Senden(fehler=ConnectionRefusedError()), pruefen=_video(1.0)),
              functools.partial(lippen.bewegen, senden=Senden(), pruefen=_video(5.0))]
    for i, b in enumerate(faelle):
        l = lippen.Lippen(URL, KENNUNG, FASSUNG, bereit, 40.0, wurzel=ablage, bewegen=b)
        erwartet = i == 0
        assert (l.clip(wav, float(i), 1.0) is not None) is erwartet
        assert not sperre.exists() and not _faden_laeuft()
    l = lippen.Lippen(URL, KENNUNG, FASSUNG, bereit, 40.0, wurzel=ablage, bewegen=Bewegen(fehler=KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        l.clip(wav, 10.0, 1.0)
    assert not sperre.exists() and not _faden_laeuft() and _reste(ablage) == []


@pytest.mark.parametrize("art", ["zeitlimit", "wirft_timeout", "bewegen_mit_timeout"])
def test_sperre_bleibt_nach_zeitlimit_liegen(ablage, tmp_path, monkeypatch, art):
    """Der Client gab auf, die Laufzeit rechnet vielleicht noch: die Sperre bleibt ohne Auffrischen liegen, andere
    warten, bis sie verfallen ist, dann geht es weiter."""
    monkeypatch.setattr(lippen, "SPERRE_AUFFRISCHEN_S", 0.02)
    wav = _stufen(tmp_path / "ton.wav", 6)
    sperre = ablage / video_figuren.SPERRE
    bewegen = {"zeitlimit": lambda url, bereit, ton, ziel: lippen.ZEITLIMIT,
               "wirft_timeout": Bewegen(fehler=TimeoutError()),
               "bewegen_mit_timeout": functools.partial(lippen.bewegen, senden=Senden(fehler=TimeoutError()),
                                                        pruefen=_video(2.0))}[art]
    l = _lippen(ablage, bewegen)
    assert l.clip(wav, 0.0, 2.0) is None and l.ausfaelle == 1 and l.verbraucht_s == 2.0
    assert sperre.exists() and not _faden_laeuft()
    stand = os.stat(sperre).st_mtime_ns
    time.sleep(0.15)
    assert os.stat(sperre).st_mtime_ns == stand                           # niemand frischt sie mehr auf

    # noch frisch: ein anderer wartet und laeuft nicht
    zweiter = Bewegen()
    l2 = lippen.Lippen(URL, KENNUNG, FASSUNG, ablage / KENNUNG / FASSUNG / "bereit.mp4", 40.0, wurzel=ablage,
                       bewegen=zweiter, warte=_abbruch_nach(2))
    assert l2.clip(wav, 2.0, 2.0) is None and zweiter.aufrufe == [] and sperre.exists()

    # verfallen (SPERRE_S nach dem letzten Auffrischen): uebernommen
    _alt_machen(sperre, lippen.SPERRE_S + 5)
    dritter = Bewegen(sperre=sperre)
    l3 = lippen.Lippen(URL, KENNUNG, FASSUNG, ablage / KENNUNG / FASSUNG / "bereit.mp4", 40.0, wurzel=ablage,
                       bewegen=dritter, warte=lambda s: pytest.fail("darf nicht warten"))
    assert l3.clip(wav, 2.0, 2.0) is not None and dritter.sperre_gesehen == [True]
    assert not sperre.exists() and _reste(ablage) == []


def test_sperre_lebender_besitzer_wird_nicht_uebernommen(ablage, tmp_path, monkeypatch):
    """Ein Lauf haelt die Sperre laenger als SPERRE_S: weil der Besitzer sie auffrischt, uebernimmt sie niemand."""
    monkeypatch.setattr(lippen, "SPERRE_AUFFRISCHEN_S", 0.02)
    wav = _stufen(tmp_path / "ton.wav", 4)
    sperre = ablage / video_figuren.SPERRE
    gesehen = {}

    def lange(url, bereit, ton, ziel):
        vorher = os.stat(sperre)
        _alt_machen(sperre)                 # Stand wie nach 2000 s ohne Auffrischen
        frist = time.time() + 5
        while os.stat(sperre).st_mtime < time.time() - 100 and time.time() < frist:
            time.sleep(0.01)
        gesehen["aufgefrischt"] = os.stat(sperre).st_mtime > time.time() - 100
        zweiter = lippen.Sperre(sperre, warte=_abbruch_nach(3), jetzt=time.time)
        with pytest.raises(Abbruch):
            zweiter.nehmen()
        nachher = os.stat(sperre)
        gesehen["zweiter"] = zweiter.besitzt()
        gesehen["dieselbe"] = (nachher.st_dev, nachher.st_ino) == (vorher.st_dev, vorher.st_ino)
        Path(ziel).write_bytes(b"lippen")
        return True

    l = _lippen(ablage, lange)
    assert l.clip(wav, 0.0, 2.0) is not None
    assert gesehen == {"aufgefrischt": True, "zweiter": False, "dieselbe": True}
    assert not sperre.exists() and not _faden_laeuft()


def test_uebernahme_zwei_bewerber_der_zweite_ist_schneller(tmp_path):
    """A sieht die liegen gebliebene Sperre; bevor A den Waechter hat, uebernimmt B ganz. A darf sie nicht nehmen."""
    pfad = _liegen_gebliebene(tmp_path / "lippen.sperre")
    a = lippen.Sperre(pfad, warte=_abbruch_nach(1), jetzt=time.time)
    b = lippen.Sperre(pfad, warte=_abbruch_nach(1), jetzt=time.time)

    def haken(name):
        if name == "alt_gesehen":
            b.nehmen()

    a.zwischenschritt = haken
    try:
        with pytest.raises(Abbruch):
            a.nehmen()
        assert [a.besitzt(), b.besitzt()] == [False, True]
        assert not (tmp_path / lippen.UEBERNAHME).exists()
    finally:
        b.freigeben()
        a.freigeben()
    assert not pfad.exists() and not _faden_laeuft()


def test_uebernahme_zwei_bewerber_waechter_haelt_den_zweiten_ab(tmp_path):
    """B kommt, waehrend A den Waechter haelt: B wartet, A bekommt die Sperre."""
    pfad = _liegen_gebliebene(tmp_path / "lippen.sperre")
    a = lippen.Sperre(pfad, warte=_abbruch_nach(1), jetzt=time.time)
    b = lippen.Sperre(pfad, warte=_abbruch_nach(1), jetzt=time.time)
    b_lief = []

    def haken(name):
        if name == "waechter_genommen":
            with pytest.raises(Abbruch):
                b.nehmen()
            b_lief.append(b.besitzt())

    a.zwischenschritt = haken
    try:
        a.nehmen()
        assert b_lief == [False] and [a.besitzt(), b.besitzt()] == [True, False]
        assert not (tmp_path / lippen.UEBERNAHME).exists()
    finally:
        a.freigeben()
        b.freigeben()
    assert not pfad.exists()


def test_uebernahme_liegen_gebliebener_waechter(tmp_path):
    pfad = _liegen_gebliebene(tmp_path / "lippen.sperre")
    _liegen_gebliebene(tmp_path / lippen.UEBERNAHME)                      # aelter als UEBERNAHME_S
    gewartet = []
    s = lippen.Sperre(pfad, warte=gewartet.append, jetzt=time.time)
    s.nehmen()
    try:
        assert s.besitzt() and gewartet == [2.0] and not (tmp_path / lippen.UEBERNAHME).exists()
    finally:
        s.freigeben()
    assert not pfad.exists()


def test_uebernahme_frischer_waechter_wird_abgewartet(tmp_path):
    pfad = _liegen_gebliebene(tmp_path / "lippen.sperre")
    (tmp_path / lippen.UEBERNAHME).write_text("anderer")                  # frisch: ein anderer uebernimmt gerade
    s = lippen.Sperre(pfad, warte=_abbruch_nach(2), jetzt=time.time)
    with pytest.raises(Abbruch):
        s.nehmen()
    assert not s.besitzt() and pfad.read_text() == "tot" and (tmp_path / lippen.UEBERNAHME).exists()


def test_sperre_freigabe_nach_identitaet(tmp_path):
    pfad = tmp_path / "lippen.sperre"
    s = lippen.Sperre(pfad, warte=nie)

    def voll(fd, daten):
        raise OSError(28, "kein Platz")

    s._schreiben = voll                                                   # Inhalt nicht geschrieben
    s.nehmen()
    assert pfad.read_bytes() == b"" and s.besitzt()
    s.freigeben()
    assert not pfad.exists()

    s2 = lippen.Sperre(pfad, warte=nie)
    s2.nehmen()
    pfad.unlink()
    pfad.write_text("fremd")                                              # inzwischen eine andere Datei
    assert not s2.besitzt()
    s2.freigeben()
    assert pfad.read_text() == "fremd" and not _faden_laeuft()


def test_sperre_stat_verweigert_ist_ein_warteschritt(tmp_path):
    pfad = _liegen_gebliebene(tmp_path / "lippen.sperre")
    gewartet = []
    s = lippen.Sperre(pfad, warte=gewartet.append, jetzt=time.time)
    echt, verweigert = os.stat, []

    def stat(p, *a, **k):
        if Path(p) == pfad and len(verweigert) < 2:
            verweigert.append(1)
            raise PermissionError(13, "wird eben geloescht")
        return echt(p, *a, **k)

    s._stat = stat
    s.nehmen()
    try:
        assert s.besitzt() and gewartet == [2.0, 2.0]
    finally:
        s.freigeben()

    immer = lippen.Sperre(_liegen_gebliebene(pfad), warte=lambda s: None, jetzt=time.time)

    def nie_lesbar(p, *a, **k):
        raise PermissionError(13, "gesperrt")

    immer._stat = nie_lesbar
    with pytest.raises(lippen.SperreAufgegeben):                           # dauerhaft verweigert: nach vielen Schritten
        immer.nehmen()
    assert not immer.besitzt() and not _faden_laeuft()


def _gestoert(echt, pfad: Path, nummer: int, fehler: OSError):
    """Dateigriff, der beim `nummer`-ten Aufruf fuer `pfad` einmal `fehler` wirft. FileNotFoundError beim Entfernen
    heisst: der Besitzer hat sie eben selbst entfernt (die Datei ist danach wirklich weg)."""
    aufrufe = []

    def griff(p, *a, **k):
        if Path(p) == pfad:
            aufrufe.append(1)
            if len(aufrufe) == nummer:
                if isinstance(fehler, FileNotFoundError):
                    echt(p, *a, **k)
                raise fehler
        return echt(p, *a, **k)
    return griff


UEBERNAHME_STOERUNGEN = [
    ("_stat", 2, PermissionError(13, "verweigert"), 1),                   # zweiter Blick in der Uebernahme
    ("_entfernen", 1, PermissionError(13, "verweigert"), 1),              # Entfernen der alten Sperre
    ("_entfernen", 1, FileNotFoundError(2, "weg"), 0),                    # der Besitzer gab sie eben selbst frei
    ("_oeffnen", 2, PermissionError(13, "verweigert"), 1),                # Anlegen auf einem Namen, der eben geht
]
STOERUNG_IDS = ["zweiter_blick", "entfernen_verweigert", "entfernen_schon_weg", "anlegen_verweigert"]


@pytest.mark.parametrize("griff, nummer, fehler, schritte", UEBERNAHME_STOERUNGEN, ids=STOERUNG_IDS)
def test_uebernahme_fehler_im_dateisystem_ist_ein_warteschritt(tmp_path, griff, nummer, fehler, schritte):
    pfad = _liegen_gebliebene(tmp_path / "lippen.sperre")
    gewartet = []
    s = lippen.Sperre(pfad, warte=gewartet.append, jetzt=time.time)
    setattr(s, griff, _gestoert(getattr(s, griff), pfad, nummer, fehler))
    s.nehmen()
    try:
        assert s.besitzt() and gewartet == [2.0] * schritte
        assert not (tmp_path / lippen.UEBERNAHME).exists()                # Waechter auf jedem Weg frei
    finally:
        s.freigeben()
    assert not pfad.exists()


@pytest.mark.parametrize("griff, nummer, fehler, schritte", UEBERNAHME_STOERUNGEN, ids=STOERUNG_IDS)
def test_uebernahme_fehler_zaehlt_keinen_ausfall(ablage, tmp_path, monkeypatch, griff, nummer, fehler, schritte):
    echte_sperre = lippen.Sperre

    def gestoerte(pfad, warte, jetzt):
        s = echte_sperre(pfad, warte, jetzt)
        setattr(s, griff, _gestoert(getattr(s, griff), Path(pfad), nummer, fehler))
        return s

    monkeypatch.setattr(lippen, "Sperre", gestoerte)
    wav = _sinus(tmp_path / "ton.wav", 4.0)
    bewegen, gewartet = Bewegen(), []
    l = _lippen(ablage, bewegen, warte=gewartet.append, jetzt=time.time)
    _liegen_gebliebene(ablage / video_figuren.SPERRE)
    assert l.clip(wav, 0.0, 2.0) is not None
    assert l.ausfaelle == 0 and len(bewegen.aufrufe) == 1 and gewartet == [2.0] * schritte
    assert _reste(ablage) == []


def test_waechter_nur_entfernt_wenn_noch_derselbe(tmp_path):
    """Zwischen dem ersten und dem zweiten Blick hat ein anderer den liegen gebliebenen Waechter ersetzt: er bleibt."""
    pfad = _liegen_gebliebene(tmp_path / "lippen.sperre")
    waechter = _liegen_gebliebene(tmp_path / lippen.UEBERNAHME)
    s = lippen.Sperre(pfad, warte=_abbruch_nach(1), jetzt=time.time)

    def haken(name):
        if name == "waechter_alt_gesehen":
            waechter.unlink()
            waechter.write_text("neu")

    s.zwischenschritt = haken
    with pytest.raises(Abbruch):
        s.nehmen()
    assert waechter.read_text() == "neu" and not s.besitzt() and pfad.read_text() == "tot"


def test_nach_dem_nehmen_noch_einmal_geprueft(tmp_path):
    """Ist die Datei gleich nach dem Nehmen nicht mehr die eigene, wird weiter gewartet; ist sie nicht pruefbar,
    wird nachgesehen statt aufgegeben."""
    pfad = tmp_path / "lippen.sperre"
    gewartet, runden = [], []

    def warte(s):
        gewartet.append(s)
        if pfad.exists():
            pfad.unlink()                                                 # der andere gibt seine frei

    def haken(name):
        if name == "genommen" and not runden:
            runden.append(1)
            fremd = tmp_path / "fremd.tmp"
            fremd.write_text("fremd")       # angelegt, solange die eigene noch liegt: sicher eine andere Identitaet
            os.replace(fremd, pfad)                                       # eben ersetzt

    s = lippen.Sperre(pfad, warte=warte, jetzt=time.time)
    s.zwischenschritt = haken
    s.nehmen()
    try:
        assert s.besitzt() and gewartet == [2.0]
    finally:
        s.freigeben()
    assert not pfad.exists()

    gewartet.clear()
    s2 = lippen.Sperre(pfad, warte=gewartet.append, jetzt=time.time)
    s2._stat = _gestoert(os.stat, pfad, 1, PermissionError(13, "verweigert"))
    s2.nehmen()
    try:
        assert s2.besitzt() and gewartet == [2.0]
    finally:
        s2.freigeben()
    assert not pfad.exists()


def test_auffrischen_uebersteht_voruebergehende_fehler(tmp_path, monkeypatch):
    monkeypatch.setattr(lippen, "SPERRE_AUFFRISCHEN_S", 0.02)
    pfad = tmp_path / "lippen.sperre"
    s = lippen.Sperre(pfad, warte=nie, jetzt=time.time)
    s.nehmen()
    try:
        echt, fehler = os.stat, []

        def stat(p, *a, **k):
            if Path(p) == pfad and len(fehler) < 3:
                fehler.append(1)
                raise PermissionError(13, "verweigert")
            return echt(p, *a, **k)

        s._stat = stat                      # zuerst die Stoerung, dann alt machen: auffrischen geht erst danach
        _alt_machen(pfad)
        frist = time.time() + 5
        while os.stat(pfad).st_mtime < time.time() - 100 and time.time() < frist:
            time.sleep(0.01)
        assert len(fehler) == 3 and os.stat(pfad).st_mtime > time.time() - 100 and _faden_laeuft()
    finally:
        s.freigeben()
    assert not pfad.exists() and not _faden_laeuft()


def test_lippen_nach_zeitlimit_kein_weiteres_warten(ablage, tmp_path):
    """Gegen eine haengende Laufzeit kostet jedes weitere Fenster sonst rund 900 s plus bis zu 960 s Warten."""
    wav = _stufen(tmp_path / "ton.wav", 6)
    bewegen = Bewegen(fehler=TimeoutError())
    l = _lippen(ablage, bewegen, warte=lambda s: pytest.fail("darf nicht warten"))
    assert l.clip(wav, 0.0, 2.0) is None
    start = time.monotonic()
    assert l.clip(wav, 2.0, 2.0) is None and l.clip(wav, 4.0, 1.0) is None
    assert time.monotonic() - start < 1.0
    assert len(bewegen.aufrufe) == 1 and l.ausfaelle == 3 and l.verbraucht_s == 2.0 and l.gekappt == 0
    assert (ablage / video_figuren.SPERRE).exists()                       # die liegen gelassene Sperre
    assert [r for r in _reste(ablage) if r != video_figuren.SPERRE] == []


class Uhr:
    """Gespielte Uhr: warte(s) rueckt sie vor, ohne zu schlafen. Mit `besitzer` frischt ein lebender Besitzer seine
    Sperre bei jedem Schritt auf (Zeitstempel = gespielte Zeit)."""

    def __init__(self, besitzer: Path | None = None):
        self.t, self.schritte, self.besitzer = time.time(), 0, besitzer

    def jetzt(self) -> float:
        return self.t

    def warte(self, s: float) -> None:
        self.schritte += 1
        self.t += s
        if self.besitzer is not None:
            os.utime(self.besitzer, (self.t, self.t))


def test_lebender_besitzer_begrenzt_durch_warten_max(tmp_path):
    """Ein Besitzer, der ewig auffrischt: nehmen gibt nach WARTEN_MAX_S auf, ohne Sperre, Faden oder Waechter."""
    assert lippen.WARTEN_MAX_S == 2 * lippen.SPERRE_S
    pfad = tmp_path / "lippen.sperre"
    pfad.write_text("lebt")
    uhr = Uhr(besitzer=pfad)
    os.utime(pfad, (uhr.t, uhr.t))
    start, vorher = uhr.t, os.stat(pfad)
    s = lippen.Sperre(pfad, warte=uhr.warte, jetzt=uhr.jetzt)
    with pytest.raises(lippen.SperreAufgegeben):
        s.nehmen()
    assert uhr.schritte == int(lippen.WARTEN_MAX_S / lippen.SPERRE_SCHRITT_S) + 1
    assert uhr.t - start > lippen.WARTEN_MAX_S
    nachher = os.stat(pfad)
    assert (nachher.st_dev, nachher.st_ino) == (vorher.st_dev, vorher.st_ino) and pfad.read_text() == "lebt"
    assert not s.besitzt() and not _faden_laeuft() and not (tmp_path / lippen.UEBERNAHME).exists()


@pytest.mark.parametrize("ziel", ["sperre", "waechter"])
def test_uebernahme_dauerhaft_verweigert_endet(tmp_path, caplog, ziel):
    """Das Entfernen der liegen gebliebenen Sperre bzw. des liegen gebliebenen Waechters scheitert immer: nach
    _VERWEIGERT_MAX Schritten ist Schluss (ein gelungener erster Blick setzt den Zaehler nicht zurueck)."""
    pfad = _liegen_gebliebene(tmp_path / "lippen.sperre")
    waechter = tmp_path / lippen.UEBERNAHME
    if ziel == "waechter":
        _liegen_gebliebene(waechter)
    verweigert = pfad if ziel == "sperre" else waechter
    echt = os.remove

    def entfernen(p):
        if Path(p) == verweigert:
            raise PermissionError(13, "verweigert")
        return echt(p)

    gewartet = []
    s = lippen.Sperre(pfad, warte=gewartet.append, jetzt=time.time)
    s._entfernen = entfernen
    caplog.set_level(logging.WARNING, logger="lippen")
    with pytest.raises(lippen.SperreAufgegeben):
        s.nehmen()
    assert gewartet == [2.0] * lippen._VERWEIGERT_MAX
    assert pfad.read_text() == "tot" and not s.besitzt() and not _faden_laeuft()
    assert waechter.exists() is (ziel == "waechter")                      # der eigene Waechter ging jedes Mal
    assert not any("uebernommen" in r.getMessage() for r in caplog.records)


def test_lippen_nach_aufgegebener_sperre_kein_weiteres_warten(ablage, tmp_path):
    wav = _stufen(tmp_path / "ton.wav", 6)
    sperre = ablage / video_figuren.SPERRE
    bewegen = Bewegen()
    uhr = Uhr(besitzer=sperre)
    l = _lippen(ablage, bewegen, warte=uhr.warte, jetzt=uhr.jetzt)
    sperre.write_text("lebt")
    os.utime(sperre, (uhr.t, uhr.t))
    assert l.clip(wav, 0.0, 2.0) is None
    schritte = uhr.schritte
    assert schritte > 0 and l.ausfaelle == 1
    assert l.clip(wav, 2.0, 2.0) is None and l.clip(wav, 4.0, 1.0) is None
    assert uhr.schritte == schritte and bewegen.aufrufe == [] and l.ausfaelle == 3 and l.verbraucht_s == 0.0
    assert sperre.read_text() == "lebt" and [r for r in _reste(ablage) if r != video_figuren.SPERRE] == []


# --- figur_felder -------------------------------------------------------------------------------------------------

def _werte(**anders) -> video_setup.Werte:
    grund = dict(foliensatz="", foliensatz_art="vorgabe", rahmen=False, figur="tux", figur_name="Tux",
                 schild="KI-Figur", nennung="", figur_fassung="", figur_quelle="haus", figur_art="mundbilder",
                 figur_ausschnitt="mitte", stimme=None, bild_ordner=None, code_ordner=None, skills={}, hinweise=())
    grund.update(anders)
    return video_setup.Werte(**grund)


def _bilder():
    satz = {t: PNG + f"bild-{t}".encode() * 4 for t in ("zu", "halb", "offen")}
    return satz, video_figuren.pruefsumme(satz)


def _vorbereiten_ok(quelle, ordner, ausschnitt):
    (ordner / "bereit.mp4").write_bytes(b"bereit-" + ausschnitt.encode())
    for teil in ("zu", "halb", "offen"):
        (ordner / f"{teil}.png").write_bytes(PNG + b"x")
    return True


def nie(*a, **k):
    raise AssertionError("nicht gerufen")


def test_figur_felder(ablage):
    assert lippen.figur_felder(_werte(figur=None, figur_name="", schild="", figur_quelle="", figur_art="",
                                      figur_ausschnitt=""), nie, nie, nie) == {}

    assert lippen.figur_felder(_werte(), nie, nie, nie) == {
        "figur": "tux", "figur_name": "Tux", "schild": "KI-Figur", "figur_art": "mundbilder"}

    satz, fassung = _bilder()
    bild = _werte(figur="eule", figur_name="Eule", figur_quelle="ablage", figur_fassung=fassung)
    assert lippen.figur_felder(bild, lambda k, b: satz[b], nie, nie) == {
        "figur": "eule", "figur_name": "Eule", "schild": "KI-Figur", "figur_art": "mundbilder",
        "figur_ablage": str(ablage), "figur_fassung": fassung}

    person = _werte(figur=KENNUNG, figur_name="Sprecherin", schild="KI-generiert", figur_quelle="ablage",
                    figur_fassung=FASSUNG, figur_art="person", figur_ausschnitt="ende")
    gesehen = []

    def vorbereiten(q, o, a):
        gesehen.append(a)
        return _vorbereiten_ok(q, o, a)

    assert lippen.figur_felder(person, nie, lambda k: CLIP, vorbereiten) == {
        "figur": KENNUNG, "figur_name": "Sprecherin", "schild": "KI-generiert", "figur_art": "person",
        "figur_ablage": str(ablage), "figur_fassung": FASSUNG,
        "figur_bereit": str(ablage / KENNUNG / FASSUNG / "bereit.mp4"), "kennzeichen": "KI-generiert"}
    assert gesehen == ["ende"]


def test_figur_felder_nicht_bereit(ablage):
    satz, fassung = _bilder()
    bild = _werte(figur="eule", figur_name="Eule", figur_quelle="ablage", figur_fassung=fassung)
    falsch = dict(satz, zu=b"kein png")
    assert lippen.figur_felder(bild, lambda k, b: falsch[b], nie, nie) == {"grund": "figur_nicht_bereit"}
    assert lippen.figur_felder(bild, nie, nie, nie) == {"grund": "figur_nicht_bereit"}

    person = _werte(figur=KENNUNG, figur_name="Sprecherin", figur_quelle="ablage", figur_fassung=FASSUNG,
                    figur_art="person", figur_ausschnitt="mitte")
    assert lippen.figur_felder(person, nie, lambda k: None, _vorbereiten_ok) == {"grund": "person_nicht_bereit"}
    assert lippen.figur_felder(person, nie, lambda k: CLIP, lambda q, o, a: False) == {"grund": "person_nicht_bereit"}
    assert lippen.figur_felder(person, nie, nie, nie) == {"grund": "person_nicht_bereit"}


# --- Schluss-Fix F2: eingestellt sagt, ob die Laeufe nach einem Zeitlimit oder aufgegebenem Warten ruhen --------------

def test_eingestellt_nach_zeitlimit(ablage, tmp_path):
    wav = _stufen(tmp_path / "ton.wav", 4)
    l = _lippen(ablage, Bewegen(fehler=TimeoutError()), warte=lambda s: pytest.fail("darf nicht warten"))
    assert l.eingestellt is False
    assert l.clip(wav, 0.0, 2.0) is None and l.eingestellt is True
    with pytest.raises(AttributeError):
        l.eingestellt = False                                             # nur lesbar
    assert l.eingestellt is True


def test_eingestellt_nach_aufgegebenem_warten(ablage, tmp_path):
    wav = _stufen(tmp_path / "ton.wav", 4)
    sperre = ablage / video_figuren.SPERRE
    uhr = Uhr(besitzer=sperre)
    l = _lippen(ablage, Bewegen(), warte=uhr.warte, jetzt=uhr.jetzt)
    sperre.write_text("lebt")
    os.utime(sperre, (uhr.t, uhr.t))
    assert l.clip(wav, 0.0, 2.0) is None and l.eingestellt is True


@pytest.mark.parametrize("art", ["gescheitert", "obergrenze", "fremde_adresse"])
def test_nicht_eingestellt_bei_anderen_gruenden(ablage, tmp_path, art):
    """Die anderen beiden Gruende fuer None (Obergrenze, gescheiterter Lauf) stellen nichts ein."""
    wav = _stufen(tmp_path / "ton.wav", 4)
    if art == "fremde_adresse":
        l = lippen.Lippen("http://localhost:8901", KENNUNG, FASSUNG, _person(ablage), 40.0, wurzel=ablage,
                          bewegen=Bewegen())
    else:
        l = _lippen(ablage, Bewegen(ergebnis=False), max_s=1.0 if art == "obergrenze" else 40.0)
    assert l.clip(wav, 0.0, 2.0) is None and l.eingestellt is False
    assert (l.ausfaelle, l.gekappt) == ((0, 1) if art == "obergrenze" else (1, 0))


# --- Schluss-Fix F7, F9, F11: Kopplungen an andere Module ----------------------------------------------------------

def test_temp_ordner_der_lippen_hat_eigene_frist_im_zwischenspeicher():
    """Ein Lippen-Lauf haelt seinen temporaeren Ordner bis zu WARTEN_MAX_S + ZEIT_S; das Aufraeumen des
    Zwischenspeichers laesst ihn bei einer gueltigen Person so lange liegen."""
    assert lippen._TEMP_PRAEFIX == video_figuren.LIPPEN_REST_PRAEFIX
    assert video_figuren.LIPPEN_REST_SEKUNDEN_MAX >= lippen.WARTEN_MAX_S + lippen.ZEIT_S


def test_kennzeichen_wie_in_der_komposition():
    from spaces.marketing.claw import video_slides
    assert lippen.KENNZEICHEN == video_slides.KENNZEICHEN == "KI-generiert"


def test_bildfigur_nicht_bereit_sagt_nicht_warten(ablage, caplog):
    caplog.set_level(logging.WARNING, logger="lippen")
    satz, fassung = _bilder()
    bild = _werte(figur="eule", figur_name="Eule", figur_quelle="ablage", figur_fassung=fassung)
    assert lippen.figur_felder(bild, nie, nie, nie) == {"grund": "figur_nicht_bereit"}
    assert caplog.records and "wartet" not in caplog.text and "ohne" in caplog.text
    assert "wartet" not in lippen.figur_felder.__doc__.split("FIGUR_NICHT_BEREIT", 1)[1].split(".", 1)[0]


# --- echter Oeffner gegen einen Wegwerf-Server auf 127.0.0.1 ------------------------------------------------------

class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - Name aus http.server
        if self.path == "/healthz":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        else:
            self.send_response(503)
            self.end_headers()

    def do_POST(self):  # noqa: N802
        laenge = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(laenge)
        self.send_response(302)
        self.send_header("Location", "http://127.0.0.1:1/woanders")
        self.end_headers()

    def log_message(self, *a):
        pass


class _Tropfen(http.server.BaseHTTPRequestHandler):
    """Kopf sofort, Rumpf langsam (ein Byte je 0,1 s): jede einzelne Socket-Operation ist schnell."""

    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.send_response(200)
        self.send_header("Content-Length", "1000")
        self.end_headers()
        try:
            for _ in range(50):
                self.wfile.write(b"x")
                time.sleep(0.1)
        except OSError:
            pass

    def log_message(self, *a):
        pass


def _starten(server_klasse, handler):
    s = server_klasse(("127.0.0.1", 0), handler)
    s.daemon_threads = True
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    return s


@pytest.fixture
def server():
    s = _starten(http.server.HTTPServer, _Handler)
    try:
        yield f"http://127.0.0.1:{s.server_address[1]}"
    finally:
        s.shutdown()
        s.server_close()


@pytest.fixture
def tropfen_server():
    s = _starten(http.server.ThreadingHTTPServer, _Tropfen)
    try:
        yield f"http://127.0.0.1:{s.server_address[1]}"
    finally:
        s.shutdown()
        s.server_close()


def test_echter_oeffner_erreichbar_und_ohne_weiterleitung(server, tmp_path):
    assert lippen.erreichbar(server) is True
    status, rumpf = lippen.senden_http("POST", server + "/lipsync", b"x", {"Content-Type": "text/plain"}, 5)
    assert (status, rumpf) == (302, b"")                                  # nicht gefolgt
    bereit, stueck, ziel = _bewegen_dateien(tmp_path)
    assert lippen.bewegen(server, bereit, stueck, ziel, pruefen=_video(2.0)) is False
    assert list(ziel.parent.iterdir()) == []
    with pytest.raises(ValueError):
        lippen.senden_http("POST", "http://localhost:1/lipsync", b"", {}, 5)
    with pytest.raises(ValueError):
        lippen.senden_http("POST", server + "/anderswo", b"", {}, 5)


def test_echter_netzgriff_gesamtfrist(tropfen_server, tmp_path, monkeypatch):
    """Kopf frueh, Rumpf langsam: die Gesamtfrist bricht ab, nicht erst das Zeitlimit je Operation."""
    start = time.monotonic()
    with pytest.raises(TimeoutError):
        lippen.senden_http("POST", tropfen_server + "/lipsync", b"x", {"Content-Type": "text/plain"}, 0.5)
    assert time.monotonic() - start < 2.0
    monkeypatch.setattr(lippen, "ZEIT_S", 0.5)
    bereit, stueck, ziel = _bewegen_dateien(tmp_path)
    start = time.monotonic()
    assert lippen.bewegen(tropfen_server, bereit, stueck, ziel, pruefen=_video(2.0)) is lippen.ZEITLIMIT
    assert time.monotonic() - start < 2.0 and list(ziel.parent.iterdir()) == []
