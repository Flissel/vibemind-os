"""Render-Huelle fuer die Video-Werkbank: Argumente und Fehler ohne HyperFrames, Probe-Render nur wenn eingerichtet."""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from spaces.marketing.workers import video_rendern


def test_render_argumente_ohne_netzinstallation():
    a = video_rendern.render_argumente(Path("k/index.html"), Path("aus.mp4"))
    assert a[:4] == ["npx", "--no-install", "hyperframes", "render"] and a[a.index("--fps") + 1] == "30"


def test_normal_argumente_sind_fuer_concat_gleichfoermig():
    a = " ".join(video_rendern.normal_argumente(Path("a.mp4"), Path("b.mp4")))
    assert "yuv420p" in a and "-r 30" in a and "-ar 48000" in a and "+faststart" in a
    assert "libx264" in a and "aac" in a and "-ac 2" in a and "1920" in a and "1080" in a


def test_normal_argumente_mit_ton_nimmt_tonspur_aus_wav():
    a = video_rendern.normal_argumente(Path("a.mp4"), Path("b.mp4"), Path("ton.wav"))
    assert a.count("-i") == 2 and "-map" in a and "1:a:0" in a


class FakeProzess:
    """Ersetzt subprocess.Popen: schreibt optional in die Ausgabedatei, endet mit `code` oder laeuft in den Timeout."""
    letzter = None

    def __init__(self, args, **kw):
        self.args, self.kw, self.pid = args, kw, 4711
        FakeProzess.letzter = self
        self.code, self.haengt, self.text = 0, False, b""

    def wait(self, timeout=None):
        if self.haengt:
            raise subprocess.TimeoutExpired(self.args, timeout)
        if self.text:
            self.kw["stdout"].write(self.text)
        return self.code


def _fake(monkeypatch, code=0, haengt=False, text=b"", ziel=None):
    def bauen(args, **kw):
        p = FakeProzess(args, **kw)
        p.code, p.haengt, p.text = code, haengt, text
        if ziel is not None and code == 0 and not haengt:
            ziel.write_bytes(b"x")
        return p

    monkeypatch.setattr(video_rendern.subprocess, "Popen", bauen)
    monkeypatch.setattr(video_rendern.shutil, "which", lambda n: n)
    aufrufe = []
    monkeypatch.setattr(video_rendern, "_baum_beenden", lambda pid: aufrufe.append(pid))
    return aufrufe


def test_render_fehler_ohne_pfad_im_text(monkeypatch, tmp_path):
    _fake(monkeypatch, code=1, text=rb"Fehler in C:\Users\geheim\x.html")
    with pytest.raises(video_rendern.RenderFehler) as e:
        video_rendern.rendern(tmp_path / "index.html", tmp_path / "aus.mp4")
    assert "C:" not in e.value.grund and chr(92) not in e.value.grund and e.value.grund


def test_render_setzt_do_not_track_und_nutzt_datei_statt_pipe(monkeypatch, tmp_path):
    _fake(monkeypatch, ziel=tmp_path / "aus.mp4")
    video_rendern.rendern(tmp_path / "index.html", tmp_path / "aus.mp4")
    kw = FakeProzess.letzter.kw
    assert kw["env"]["DO_NOT_TRACK"] == "1"
    assert kw["stdout"] is not subprocess.PIPE and kw["stderr"] == subprocess.STDOUT


def test_timeout_beendet_den_prozessbaum_ueber_die_pid(monkeypatch, tmp_path):
    beendet = _fake(monkeypatch, haengt=True)
    with pytest.raises(video_rendern.RenderFehler) as e:
        video_rendern.rendern(tmp_path / "index.html", tmp_path / "aus.mp4", zeitlimit_s=1)
    assert beendet == [4711]
    assert "C:" not in e.value.grund and chr(92) not in e.value.grund and "Zeitlimit" in e.value.grund


def test_baum_kill_nutzt_taskkill_mit_pid_ohne_namensmuster(monkeypatch):
    gesehen = []
    monkeypatch.setattr(video_rendern.os, "name", "nt")
    monkeypatch.setattr(video_rendern.subprocess, "run", lambda a, **kw: gesehen.append(a))
    video_rendern._baum_beenden(4711)
    assert gesehen == [["taskkill", "/T", "/F", "/PID", "4711"]]


def test_abbruch_waehrend_des_wartens_beendet_ebenfalls_den_baum(monkeypatch, tmp_path):
    beendet = _fake(monkeypatch)

    def abbruch(self, timeout=None):
        raise KeyboardInterrupt

    monkeypatch.setattr(FakeProzess, "wait", abbruch)
    with pytest.raises(KeyboardInterrupt):
        video_rendern.rendern(tmp_path / "index.html", tmp_path / "aus.mp4")
    assert beendet == [4711]


@pytest.mark.skipif(not video_rendern.eingerichtet(), reason="HyperFrames nicht installiert")
def test_probe_render_zehn_sekunden_mit_ton(tmp_path):
    probe = video_rendern.WERKBANK / "probe"
    if not (probe / "ton.wav").exists():
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
                        "-ar", "48000", str(probe / "ton.wav")], check=True)
    video_rendern.rendern(probe / "index.html", tmp_path / "p.mp4")
    w = video_rendern.pruefen(tmp_path / "p.mp4")
    assert (w["breite"], w["hoehe"], w["fps"]) == (1920, 1080, 30)
    assert abs(w["dauer_s"] - 10) < 0.3 and w["ton"] is True
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(tmp_path / "p.mp4"), "-af", "volumedetect", "-vn",
                        "-f", "null", "-"], capture_output=True, text=True)
    pegel = float(re.search(r"mean_volume: (-?[\d.]+) dB", r.stderr).group(1))
    assert pegel > -50


# --- szene_rendern (Task 6) -----------------------------------------------------------------

def _bild(*vorlagen):
    from spaces.marketing.claw.tests.slide_hilfen import S
    return {"schritte": [S(v, i) for i, v in enumerate(vorlagen)]}


def _sprache(tmp_path, dauern=(2.0, 2.0, 2.0)):
    from spaces.marketing.scripts.slide_muster import stille_sprache
    return stille_sprache(tmp_path / "sprache", dauern)


def _strom(pfad, art):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", art, "-show_entries",
                        "stream=codec_name,pix_fmt,r_frame_rate,sample_rate,channels,width,height",
                        "-of", "json", str(pfad)], capture_output=True, text=True, check=True)
    import json
    return json.loads(r.stdout)["streams"][0]


def test_szene_mit_ungueltigem_bildplan_wirft_renderfehler(tmp_path):
    with pytest.raises(video_rendern.RenderFehler, match="Bildplan"):
        video_rendern.szene_rendern({"bild": _bild("titel")}, _sprache(tmp_path), {}, tmp_path / "o", tmp_path / "z.mp4")


def test_szene_dauer_weicht_zu_stark_ab_wirft_renderfehler(monkeypatch, tmp_path):
    def falsch_rendern(komposition, ziel, ton=None, zeitlimit_s=900):
        Path(ziel).write_bytes(b"x")

    monkeypatch.setattr(video_rendern, "rendern", falsch_rendern)
    monkeypatch.setattr(video_rendern, "_lauf", lambda args, *a, **k: (Path(args[-1]).write_bytes(b"x"), 0)[1])
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": 9.0})
    sprache = _sprache(tmp_path)
    with pytest.raises(video_rendern.RenderFehler, match="nicht so lang"):
        video_rendern.szene_rendern({"bild": _bild("titel", "zahl")}, sprache, {}, tmp_path / "o", tmp_path / "z.mp4")
    assert (tmp_path / "o" / "index.html").is_file() and (tmp_path / "o" / "ton.wav").is_file()
    assert not (tmp_path / "o" / "roh.mp4").exists()


@pytest.mark.skipif(not video_rendern.eingerichtet(), reason="HyperFrames nicht installiert")
def test_szene_rendert_mit_ton_und_richtiger_dauer(tmp_path):
    sprache = _sprache(tmp_path, (2.0, 2.0, 2.0))     # 6,3 s
    dauer = video_rendern.szene_rendern({"bild": _bild("titel", "zahl", "zitat")}, sprache, {},
                                        tmp_path / "szene", tmp_path / "clip.mp4")
    w = video_rendern.pruefen(tmp_path / "clip.mp4")
    assert (w["breite"], w["hoehe"], w["fps"]) == (1920, 1080, 30) and w["ton"] is True
    assert abs(dauer - sprache.dauer_s) <= 0.5 and abs(w["dauer_s"] - dauer) < 0.01


@pytest.mark.skipif(not video_rendern.eingerichtet(), reason="HyperFrames nicht installiert")
def test_zwei_szenen_haben_identische_streamparameter(tmp_path):
    """Grundlage fuers Zusammenfuegen per Stream-Kopie: jeder Clip hat dieselben Stream-Parameter."""
    clips = []
    for i, (vorlagen, dauern) in enumerate([(("titel", "zahl"), (2.0, 2.5)), (("stichpunkte", "agenda", "zitat"), (3.0, 1.5, 2.0))]):
        sprache = _sprache(tmp_path / f"s{i}", dauern)
        clip = tmp_path / f"clip{i}.mp4"
        video_rendern.szene_rendern({"bild": _bild(*vorlagen), "variante": i, "uebergang": "blende" if i else "schnitt"},
                                    sprache, {"akzent": "#E8A33D"}, tmp_path / f"o{i}", clip)
        clips.append(clip)
    a, b = ({art: _strom(c, art) for art in ("v:0", "a:0")} for c in clips)
    assert a["v:0"] == b["v:0"] and a["a:0"] == b["a:0"]
    assert (a["v:0"]["codec_name"], a["v:0"]["pix_fmt"], a["v:0"]["r_frame_rate"]) == ("h264", "yuv420p", "30/1")
    assert (a["a:0"]["codec_name"], a["a:0"]["sample_rate"], a["a:0"]["channels"]) == ("aac", "48000", 2)


def test_szene_dauerfehler_loescht_den_falschen_clip(monkeypatch, tmp_path):
    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf", lambda args, *a, **k: (Path(args[-1]).write_bytes(b"x"), 0)[1])
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": 9.0})
    ziel = tmp_path / "z.mp4"
    with pytest.raises(video_rendern.RenderFehler):
        video_rendern.szene_rendern({"bild": _bild("titel", "zahl")}, _sprache(tmp_path), {}, tmp_path / "o", ziel)
    assert not ziel.exists()


def test_szene_kopiert_das_bild_der_bildschirm_folie(monkeypatch, tmp_path):
    """Das Bild liegt als bild<i><endung> neben der HTML-Datei; die Komposition zeigt es ohne Pfad vom PC."""
    (tmp_path / "bilder").mkdir()
    (tmp_path / "bilder" / "start.png").write_bytes(b"\x89PNG-start")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path / 'bilder'}")
    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf", lambda args, *a, **k: (Path(args[-1]).write_bytes(b"x"), 0)[1])
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": 9.0})
    bild = _bild("titel", "bildschirm")
    bild["schritte"][1]["datei"] = "app/start.png"
    szene = {"bild": bild}
    with pytest.raises(video_rendern.RenderFehler, match="nicht so lang"):
        video_rendern.szene_rendern(szene, _sprache(tmp_path), {}, tmp_path / "o", tmp_path / "z.mp4")
    assert (tmp_path / "o" / "bild2.png").read_bytes() == b"\x89PNG-start"
    html = (tmp_path / "o" / "index.html").read_text(encoding="utf-8")
    assert 'src="bild2.png"' in html and str(tmp_path / "bilder") not in html
    assert "bild_name" not in bild["schritte"][1]                                  # die Szene selbst bleibt unberuehrt


def test_szene_mit_bild_das_es_nicht_gibt_wirft_renderfehler(monkeypatch, tmp_path):
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", "")
    bild = _bild("titel", "bildschirm")
    with pytest.raises(video_rendern.RenderFehler, match="Bilddatei"):
        video_rendern.szene_rendern({"bild": bild}, _sprache(tmp_path), {}, tmp_path / "o", tmp_path / "z.mp4")

# --- Format hoch (22.12.2026) -----------------------------------------------------------------

def test_normal_argumente_hochformat():
    assert "scale=1080:1920,setsar=1" in video_rendern.normal_argumente(Path("a.mp4"), Path("b.mp4"), format="hoch")
    assert "scale=1920:1080,setsar=1" in video_rendern.normal_argumente(Path("a.mp4"), Path("b.mp4"))
    assert "scale=1920:1080,setsar=1" in video_rendern.normal_argumente(Path("a.mp4"), Path("b.mp4"), format="quadrat")


def test_rendern_mit_ton_normalisiert_im_format(monkeypatch, tmp_path):
    aufrufe = []

    def lauf(args, *a, **k):
        aufrufe.append(args)
        Path(args[args.index("--output") + 1] if "--output" in args else args[-1]).write_bytes(b"x")
        return 0
    monkeypatch.setattr(video_rendern, "_lauf", lauf)
    video_rendern.rendern(tmp_path / "k.html", tmp_path / "z.mp4", ton=tmp_path / "ton.wav", format="hoch")
    assert "scale=1080:1920,setsar=1" in aufrufe[-1]


def test_szene_im_hochformat_prueft_und_normalisiert_hochkant(monkeypatch, tmp_path):
    aufrufe = []
    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf",
                        lambda args, *a, **k: (aufrufe.append(args), Path(args[-1]).write_bytes(b"x"), 0)[2])
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": 9.0})
    with pytest.raises(video_rendern.RenderFehler, match="nicht so lang"):
        video_rendern.szene_rendern({"bild": _bild("titel", "zahl"), "format": "hoch"}, _sprache(tmp_path), {},
                                    tmp_path / "o", tmp_path / "z.mp4")
    assert "scale=1080:1920,setsar=1" in aufrufe[-1]
    assert 'data-width="1080" data-height="1920"' in (tmp_path / "o" / "index.html").read_text(encoding="utf-8")
    with pytest.raises(video_rendern.RenderFehler, match="gibt es im Hochformat nicht"):
        video_rendern.szene_rendern({"bild": _bild("titel", "vergleich"), "format": "hoch"}, _sprache(tmp_path), {},
                                    tmp_path / "o2", tmp_path / "z2.mp4")


# --- Bildszene (22.12.2026) -------------------------------------------------------------------

def _ohne_renderer(monkeypatch):
    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf", lambda args, *a, **k: (Path(args[-1]).write_bytes(b"x"), 0)[1])
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": 9.0})


def _bildszene(datei, **extra):
    bild = _bild("titel", "bildszene")
    bild["schritte"][1]["datei"] = datei
    return {"bild": bild, **extra}


@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_szene_kopiert_das_bild_der_bildszene(monkeypatch, tmp_path, format):
    """Wie bei der Bildschirm-Folie liegt das Bild als bild<i><endung> neben der HTML-Datei."""
    (tmp_path / "bilder").mkdir()
    (tmp_path / "bilder" / "Szene.JPG").write_bytes(b"\xff\xd8szene")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path / 'bilder'}")
    _ohne_renderer(monkeypatch)
    szene = _bildszene("app/Szene.JPG", format=format)
    with pytest.raises(video_rendern.RenderFehler, match="nicht so lang"):
        video_rendern.szene_rendern(szene, _sprache(tmp_path), {}, tmp_path / "o", tmp_path / "z.mp4")
    assert (tmp_path / "o" / "bild2.jpg").read_bytes() == b"\xff\xd8szene"
    html = (tmp_path / "o" / "index.html").read_text(encoding="utf-8")
    assert '<img class="vollbild" src="bild2.jpg" alt="">' in html and str(tmp_path / "bilder") not in html
    assert "bild_name" not in szene["bild"]["schritte"][1]


def test_bildszene_mit_bild_das_es_nicht_gibt_wirft_renderfehler(monkeypatch, tmp_path):
    (tmp_path / "bilder").mkdir()
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path / 'bilder'}")
    _ohne_renderer(monkeypatch)
    with pytest.raises(video_rendern.RenderFehler, match="Bilddatei, die es nicht gibt"):
        video_rendern.szene_rendern(_bildszene("app/fehlt.png"), _sprache(tmp_path), {}, tmp_path / "o",
                                    tmp_path / "z.mp4")
    assert not (tmp_path / "o" / "index.html").exists()


def test_bildszene_bild_ordner_schraenkt_ein(monkeypatch, tmp_path):
    for name in ("app", "andere"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "a.png").write_bytes(b"\x89PNG-" + name.encode())
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path / 'app'};andere={tmp_path / 'andere'}")
    _ohne_renderer(monkeypatch)
    with pytest.raises(video_rendern.RenderFehler, match="Bilddatei, die es nicht gibt"):
        video_rendern.szene_rendern(_bildszene("andere/a.png", bild_ordner=frozenset({"app"})), _sprache(tmp_path),
                                    {}, tmp_path / "o1", tmp_path / "z1.mp4")
    with pytest.raises(video_rendern.RenderFehler, match="Bilddatei, die es nicht gibt"):
        video_rendern.szene_rendern(_bildszene("app/a.png", bild_ordner=frozenset()), _sprache(tmp_path),
                                    {}, tmp_path / "o2", tmp_path / "z2.mp4")
    with pytest.raises(video_rendern.RenderFehler, match="nicht so lang"):
        video_rendern.szene_rendern(_bildszene("app/a.png", bild_ordner=frozenset({"app"})), _sprache(tmp_path),
                                    {}, tmp_path / "o3", tmp_path / "z3.mp4")
    assert (tmp_path / "o3" / "bild2.png").read_bytes() == b"\x89PNG-app"


# --- Clip-Szene (22.12.2026) ------------------------------------------------------------------

def _vf(args: list[str]) -> str:
    return args[args.index("-vf") + 1]


@pytest.mark.parametrize("format, breite, hoehe", [("quer", 1920, 1080), ("hoch", 1080, 1920), ("quadrat", 1920, 1080)])
def test_clip_argumente(format, breite, hoehe):
    a = video_rendern.clip_argumente(Path("q.mp4"), Path("z.mp4"), 1.5, 2.15, format)
    assert a[0] == "ffmpeg" and a[-1] == "z.mp4" and "-an" in a and "-y" in a
    assert a[a.index("-ss") + 1] == "1.500" and a.index("-ss") < a.index("-i") and a[a.index("-i") + 1] == "q.mp4"
    assert a[a.index("-t") + 1] == "2.150" and a[a.index("-r") + 1] == "30"
    vf = _vf(a)
    # fuellend skalieren, mittig zuschneiden (nie verzerrt), 30 Bilder je Sekunde, letztes Bild stehen lassen
    assert f"scale={breite}:{hoehe}:force_original_aspect_ratio=increase" in vf and f"crop={breite}:{hoehe}" in vf
    assert "setsar=1" in vf and "fps=30" in vf and "tpad=stop_mode=clone:stop_duration=2.150" in vf
    assert vf.index("scale=") < vf.index("crop=") < vf.index("tpad=")
    assert a[a.index("-c:v") + 1] == "libx264" and a[a.index("-pix_fmt") + 1] == "yuv420p"
    assert "-c:a" not in a


def test_clip_argumente_ab_null():
    a = video_rendern.clip_argumente(Path("q.mp4"), Path("z.mp4"), 0, 5)
    assert a[a.index("-ss") + 1] == "0.000" and a[a.index("-t") + 1] == "5.000"


def _clipszene(datei, **extra):
    bild = _bild("titel", "clipszene")
    bild["schritte"][1]["datei"] = datei
    bild["schritte"][1].update({k: extra.pop(k) for k in ("ab_s", "clip_name") if k in extra})
    return {"bild": bild, **extra}


@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_szene_bereitet_den_clip_vor(monkeypatch, tmp_path, format):
    """Der Clip liegt als clip-<nr>.mp4 neben der HTML-Datei, auf die Dauer des Schritts gebracht; ein fremder
    clip_name der Szene zaehlt nicht."""
    (tmp_path / "clips").mkdir()
    (tmp_path / "clips" / "kurz.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path / 'clips'}")
    aufrufe = []
    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf",
                        lambda args, *a, **k: (aufrufe.append(args), Path(args[-1]).write_bytes(b"x"), 0)[2])
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": 9.0})
    szene = _clipszene("app/kurz.mp4", ab_s=1.25, clip_name="../fremd.mp4", format=format)
    sprache = _sprache(tmp_path)
    with pytest.raises(video_rendern.RenderFehler, match="nicht so lang"):
        video_rendern.szene_rendern(szene, sprache, {}, tmp_path / "o", tmp_path / "z.mp4")
    dauer = video_rendern.video_slides.zeitplan(szene["bild"], sprache.saetze, sprache.dauer_s)[1].dauer_s
    assert dauer > 2.0
    assert aufrufe[0] == video_rendern.clip_argumente((tmp_path / "clips" / "kurz.mp4").resolve(),
                                                      tmp_path / "o" / "clip-2.mp4", 1.25, dauer, format)
    assert (tmp_path / "o" / "clip-2.mp4").is_file()
    html = (tmp_path / "o" / "index.html").read_text(encoding="utf-8")
    assert '<video class="vollclip" muted playsinline src="clip-2.mp4"' in html
    assert "fremd" not in html and str(tmp_path / "clips") not in html
    assert szene["bild"]["schritte"][1]["clip_name"] == "../fremd.mp4"            # die Szene selbst bleibt unberuehrt


def test_clipszene_mit_datei_die_es_nicht_gibt_wirft_renderfehler(monkeypatch, tmp_path):
    (tmp_path / "clips").mkdir()
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path / 'clips'}")
    _ohne_renderer(monkeypatch)
    with pytest.raises(video_rendern.RenderFehler, match="Clipdatei, die es nicht gibt") as fehler:
        video_rendern.szene_rendern(_clipszene("app/fehlt.mp4"), _sprache(tmp_path), {}, tmp_path / "o",
                                    tmp_path / "z.mp4")
    assert str(tmp_path) not in fehler.value.grund
    assert not (tmp_path / "o" / "index.html").exists()


def test_clipszene_bild_ordner_schraenkt_ein(monkeypatch, tmp_path):
    (tmp_path / "clips").mkdir()
    (tmp_path / "clips" / "kurz.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path / 'clips'}")
    _ohne_renderer(monkeypatch)
    with pytest.raises(video_rendern.RenderFehler, match="Clipdatei, die es nicht gibt"):
        video_rendern.szene_rendern(_clipszene("app/kurz.mp4", bild_ordner=frozenset({"andere"})), _sprache(tmp_path),
                                    {}, tmp_path / "o", tmp_path / "z.mp4")


def test_clipszene_ffmpeg_scheitert(monkeypatch, tmp_path):
    (tmp_path / "clips").mkdir()
    (tmp_path / "clips" / "kurz.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path / 'clips'}")
    _ohne_renderer(monkeypatch)
    monkeypatch.setattr(video_rendern, "_lauf", lambda args, *a, **k: 1)
    with pytest.raises(video_rendern.RenderFehler, match="Clip") as fehler:
        video_rendern.szene_rendern(_clipszene("app/kurz.mp4"), _sprache(tmp_path), {}, tmp_path / "o",
                                    tmp_path / "z.mp4")
    assert str(tmp_path) not in fehler.value.grund and "Schritt 2" in fehler.value.grund
    assert not (tmp_path / "o" / "index.html").exists()


def test_clip_im_ersten_schritt_heisst_clip_1(monkeypatch, tmp_path):
    (tmp_path / "clips").mkdir()
    (tmp_path / "clips" / "kurz.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path / 'clips'}")
    aufrufe = []
    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf",
                        lambda args, *a, **k: (aufrufe.append(args), Path(args[-1]).write_bytes(b"x"), 0)[2])
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": 9.0})
    bild = _bild("clipszene", "titel")
    bild["schritte"][0]["datei"] = "app/kurz.mp4"
    sprache = _sprache(tmp_path)
    with pytest.raises(video_rendern.RenderFehler, match="nicht so lang"):
        video_rendern.szene_rendern({"bild": bild}, sprache, {}, tmp_path / "o", tmp_path / "z.mp4")
    dauer = video_rendern.video_slides.zeitplan(bild, sprache.saetze, sprache.dauer_s)[0].dauer_s
    clip = aufrufe[0]
    assert clip[-1] == str(tmp_path / "o" / "clip-1.mp4")
    assert clip[clip.index("-t") + 1] == f"{dauer:.3f}" and clip[clip.index("-ss") + 1] == "0.000"
    assert 'src="clip-1.mp4" data-start="0.000"' in (tmp_path / "o" / "index.html").read_text(encoding="utf-8")


# --- Lippen-Clips der grossen Figur (24.12.2026) ----------------------------------------------------------------------

ERKLAER = {"firma": "Acme", "titel": "Thema", "stufe": "", "stufe_nr": None, "stufen": 0,
           "figur": "tux", "figur_name": "Tux", "figur_gross": True}
FIGUR_BILDER = ("figur_zu.png", "figur_halb.png", "figur_offen.png")


def _renderer_ersetzt(monkeypatch, dauer_s):
    """Renderer, ffmpeg und ffprobe ersetzt; ffprobe meldet die Dauer der Sprache, die Szene wird also fertig."""
    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf", lambda args, *a, **k: (Path(args[-1]).write_bytes(b"x"), 0)[1])
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": dauer_s})


class _Lippen:
    """Ersetzt lippen.Lippen(...).clip: merkt sich jeden Aufruf und liefert `ergebnis` (Pfad, None oder Ausnahme)."""

    def __init__(self, ergebnis):
        self.ergebnis, self.aufrufe = ergebnis, []

    def __call__(self, wav, ab_s, dauer_s):
        self.aufrufe.append((wav, ab_s, dauer_s))
        if isinstance(self.ergebnis, BaseException):
            raise self.ergebnis
        return self.ergebnis


def _lippen_datei(tmp_path, inhalt=b"lippen-video"):
    pfad = tmp_path / "speicher" / "ergebnis.mp4"
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(inhalt)
    return pfad


def _erklaer_szene(**erklaer):
    return {"bild": _bild("titel", "zahl"), "erklaer": {**ERKLAER, **erklaer}}


def test_ohne_lippen_wie_bisher(monkeypatch, tmp_path):
    sprache = _sprache(tmp_path, (2.0, 2.0))
    _renderer_ersetzt(monkeypatch, sprache.dauer_s)
    video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / "alt", tmp_path / "alt.mp4")
    video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / "neu", tmp_path / "neu.mp4", lippen=None)
    alt = (tmp_path / "alt" / "index.html").read_bytes()
    assert alt == (tmp_path / "neu" / "index.html").read_bytes()
    assert b"figurclip" not in alt and b"kennzeichen" not in alt
    assert b'<div class="figur gross">' in alt                     # die grosse Figur ist da, nur ohne Clip


def test_lippen_fuer_grosse_figur(monkeypatch, tmp_path):
    sprache = _sprache(tmp_path, (2.0, 2.0))
    _renderer_ersetzt(monkeypatch, sprache.dauer_s)
    lippen = _Lippen(_lippen_datei(tmp_path))
    video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / "o", tmp_path / "z.mp4", lippen=lippen)
    assert lippen.aufrufe == [(sprache.wav, 0.0, sprache.dauer_s)]
    assert (tmp_path / "o" / "lippen-0.mp4").read_bytes() == b"lippen-video"
    html = (tmp_path / "o" / "index.html").read_text(encoding="utf-8")
    assert '<video class="figurclip" muted playsinline src="lippen-0.mp4"' in html
    assert str(tmp_path) not in html


def test_keine_grosse_figur_kein_lauf(monkeypatch, tmp_path):
    sprache = _sprache(tmp_path, (2.0, 2.0))
    _renderer_ersetzt(monkeypatch, sprache.dauer_s)
    lippen = _Lippen(_lippen_datei(tmp_path))
    video_rendern.szene_rendern(_erklaer_szene(figur_gross=False), sprache, {}, tmp_path / "o", tmp_path / "z.mp4",
                                lippen=lippen)
    assert lippen.aufrufe == []
    assert not list((tmp_path / "o").glob("lippen-*.mp4"))
    assert "figurclip" not in (tmp_path / "o" / "index.html").read_text(encoding="utf-8")


def test_lippen_none_baut_mit_bildern(monkeypatch, tmp_path):
    """Kein Clip: das Fenster zeigt das Standbild, die Szene wird trotzdem fertig."""
    sprache = _sprache(tmp_path, (2.0, 2.0))
    _renderer_ersetzt(monkeypatch, sprache.dauer_s)
    lippen = _Lippen(None)
    dauer = video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / "o", tmp_path / "z.mp4",
                                        lippen=lippen)
    assert len(lippen.aufrufe) == 1
    assert dauer == sprache.dauer_s and (tmp_path / "z.mp4").is_file()
    html = (tmp_path / "o" / "index.html").read_text(encoding="utf-8")
    assert "figurclip" not in html and '<div class="figur gross">' in html
    for name in FIGUR_BILDER:
        assert (tmp_path / "o" / name).is_file() and f'src="{name}"' in html
    assert not list((tmp_path / "o").glob("lippen-*.mp4"))


def test_lippen_wirft_nicht_durch(monkeypatch, tmp_path):
    sprache = _sprache(tmp_path, (2.0, 2.0))
    _renderer_ersetzt(monkeypatch, sprache.dauer_s)
    lippen = _Lippen(RuntimeError("Lauf gescheitert"))
    ohne = video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / "ohne", tmp_path / "ohne.mp4",
                                       lippen=_Lippen(None))
    dauer = video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / "o", tmp_path / "z.mp4",
                                        lippen=lippen)                 # kein RenderFehler, keine Ausnahme
    assert len(lippen.aufrufe) == 1 and dauer == ohne and (tmp_path / "z.mp4").is_file()
    assert (tmp_path / "o" / "index.html").read_bytes() == (tmp_path / "ohne" / "index.html").read_bytes()


def test_wert_aus_der_szene_zaehlt_nie(monkeypatch, tmp_path):
    sprache = _sprache(tmp_path, (2.0, 2.0))
    _renderer_ersetzt(monkeypatch, sprache.dauer_s)
    szene = _erklaer_szene(figur_clip="lippen-9.mp4")
    szene["bild"]["schritte"][1]["figur_clip"] = "lippen-8.mp4"
    (tmp_path / "o").mkdir()
    (tmp_path / "o" / "lippen-9.mp4").write_bytes(b"alt")
    video_rendern.szene_rendern(szene, sprache, {}, tmp_path / "o", tmp_path / "z.mp4")
    html = (tmp_path / "o" / "index.html").read_text(encoding="utf-8")
    assert "figurclip" not in html and "lippen-9" not in html and "lippen-8" not in html
    assert szene["erklaer"]["figur_clip"] == "lippen-9.mp4"            # die Szene selbst bleibt unberuehrt
    assert szene["bild"]["schritte"][1]["figur_clip"] == "lippen-8.mp4"


def test_alter_lippen_clip_im_ordner_wird_ersetzt(monkeypatch, tmp_path):
    sprache = _sprache(tmp_path, (2.0, 2.0))
    _renderer_ersetzt(monkeypatch, sprache.dauer_s)
    (tmp_path / "o").mkdir()
    (tmp_path / "o" / "lippen-0.mp4").write_bytes(b"alt")
    video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / "o", tmp_path / "z.mp4",
                                lippen=_Lippen(None))
    assert not (tmp_path / "o" / "lippen-0.mp4").exists()            # kein alter Clip zaehlt als neuer
    video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / "o", tmp_path / "z.mp4",
                                lippen=_Lippen(_lippen_datei(tmp_path, b"neu")))
    assert (tmp_path / "o" / "lippen-0.mp4").read_bytes() == b"neu"


def test_lippen_clip_der_sich_nicht_kopieren_laesst(monkeypatch, tmp_path):
    """Der gelieferte Pfad ist inzwischen weg: das Fenster zeigt das Standbild, die Szene wird fertig."""
    sprache = _sprache(tmp_path, (2.0, 2.0))
    _renderer_ersetzt(monkeypatch, sprache.dauer_s)
    video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / "o", tmp_path / "z.mp4",
                                lippen=_Lippen(tmp_path / "gibt_es_nicht.mp4"))
    assert "figurclip" not in (tmp_path / "o" / "index.html").read_text(encoding="utf-8")
    assert not (tmp_path / "o" / "lippen-0.mp4").exists() and (tmp_path / "z.mp4").is_file()


def test_fehler_beim_bestimmen_der_fenster_heisst_keine_fenster(monkeypatch, tmp_path):
    """Wirft figur_fenster, gibt es keine Fenster: kein Lauf, Standbild, die Szene wird fertig wie ohne `lippen`."""
    sprache = _sprache(tmp_path, (2.0, 2.0))
    _renderer_ersetzt(monkeypatch, sprache.dauer_s)
    video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / "ohne", tmp_path / "ohne.mp4")

    def kaputt(*a, **k):
        raise ValueError("kaputt")

    monkeypatch.setattr(video_rendern.video_slides, "figur_fenster", kaputt)
    lippen = _Lippen(_lippen_datei(tmp_path))
    szene = _erklaer_szene(figur_clip="lippen-0.mp4")
    dauer = video_rendern.szene_rendern(szene, sprache, {}, tmp_path / "o", tmp_path / "z.mp4", lippen=lippen)
    assert lippen.aufrufe == [] and dauer == sprache.dauer_s and (tmp_path / "z.mp4").is_file()
    html = (tmp_path / "o" / "index.html").read_bytes()
    assert b"figurclip" not in html and html == (tmp_path / "ohne" / "index.html").read_bytes()
    assert all((tmp_path / "o" / name).is_file() for name in FIGUR_BILDER)


def test_figur_der_ablage_wird_kopiert(monkeypatch, tmp_path):
    fassung = "a" * 64
    ablage = tmp_path / "ablage"
    (ablage / "eule" / fassung).mkdir(parents=True)
    for name in ("zu", "halb", "offen"):
        (ablage / "eule" / fassung / f"{name}.png").write_bytes(b"\x89PNG\r\n\x1a\n" + name.encode())
    sprache = _sprache(tmp_path, (2.0, 2.0))
    _renderer_ersetzt(monkeypatch, sprache.dauer_s)
    szene = _erklaer_szene(figur="eule", figur_ablage=str(ablage), figur_fassung=fassung)
    video_rendern.szene_rendern(szene, sprache, {}, tmp_path / "o", tmp_path / "z.mp4")
    for name in ("zu", "halb", "offen"):
        assert (tmp_path / "o" / f"figur_{name}.png").read_bytes() == b"\x89PNG\r\n\x1a\n" + name.encode()
    html = (tmp_path / "o" / "index.html").read_text(encoding="utf-8")
    assert '<div class="figur gross">' in html and str(ablage) not in html


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True, stdin=subprocess.DEVNULL, timeout=120)


def _ausschnitt(video, zeit_s, crop):
    """Rohe RGB-Bytes eines Ausschnitts (`crop` = w:h:x:y) aus dem Bild bei `zeit_s`."""
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{zeit_s:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"crop={crop}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True, stdin=subprocess.DEVNULL, timeout=120)
    return r.stdout


def _abweichung(a: bytes, b: bytes) -> float:
    assert a and len(a) == len(b)
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


# Innerer Bereich der grossen Figur quer (erklaer.css: 380 x 380, rechts 120, unten 170 -> x 1420-1800, y 530-910);
# 200 x 200 um die Mitte, weg vom Rand und von der Rundung
FIGUR_INNEN = "200:200:1510:620"


@pytest.mark.skipif(not video_rendern.eingerichtet(), reason="HyperFrames nicht installiert")
def test_echter_render_zeigt_clip(tmp_path):
    """Der Renderer zeichnet den Lippen-Clip wirklich in die Figur und spielt ihn ab. Zwei Renders derselben Szene,
    jeweils mit einem Clip: A kehrt nach einer Sekunde die Farben um, B ist dasselbe Testbild ohne Umkehr. Die Figur
    bewegt sich in beiden gleich, verglichen wird darum A mit B zur selben Zeit: bei 0,5 s fast gleich, bei 1,5 s
    deutlich verschieden. Ein Standbild statt des Videos und ein Video, das auf dem ersten Bild steht, gaeben bei
    1,5 s fast keinen Unterschied."""
    (tmp_path / "speicher").mkdir()
    ziele = {}
    for art, filter_ in (("a", ["-vf", "negate=enable='gte(t,1)'"]), ("b", [])):
        clip = tmp_path / "speicher" / f"testclip-{art}.mp4"
        _ffmpeg("-f", "lavfi", "-i", "testsrc=duration=2:size=480x480:rate=25", *filter_,
                "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip))
        sprache = _sprache(tmp_path / art, (1.0, 1.0))         # 2,15 s
        lippen = _Lippen(clip)
        ziele[art] = tmp_path / f"{art}.mp4"
        video_rendern.szene_rendern(_erklaer_szene(), sprache, {}, tmp_path / art / "szene", ziele[art], lippen=lippen)
        if art == "a":
            assert lippen.aufrufe == [(sprache.wav, 0.0, sprache.dauer_s)]
            assert 'class="figurclip"' in (tmp_path / art / "szene" / "index.html").read_text(encoding="utf-8")
    frueh, spaet = (_abweichung(_ausschnitt(ziele["a"], t, FIGUR_INNEN), _ausschnitt(ziele["b"], t, FIGUR_INNEN))
                    for t in (0.5, 1.5))
    text = f"mittlere Abweichung A gegen B im Bereich der Figur: frueh {frueh:.1f}, spaet {spaet:.1f}"
    assert spaet > 10, text
    assert spaet > 3 * frueh, text
    print(text)


# --- Spiegel einer Szene mit Marke einer Person (Plan 2026-12-24, Aufgabe 9) ------------------------------------------
# Ohne Render: _spiegeln und _spiegel_entfernen mit eingespritztem Kopieren und ersetztem Entfernen.

def _szene_fuer_spiegel(ordner: Path, marke: bool = True) -> Path:
    ordner.mkdir(parents=True)
    for name in ("figur_zu.png", "figur_halb.png", "index.html", "ton.wav"):
        (ordner / name).write_bytes(b"x")
    (ordner / "schriften").mkdir()
    (ordner / "schriften" / "a.woff2").write_bytes(b"x")
    if marke:
        (ordner / video_rendern.PERSON_MARKE).write_bytes(b"")
        os.utime(ordner / video_rendern.PERSON_MARKE, (1000.0, 1000.0))     # alt: der Spiegel bekommt eine frische
    return ordner


def _inhalt(ordner: Path) -> list[str]:
    return sorted(p.relative_to(ordner).as_posix() for p in ordner.rglob("*"))


def test_spiegel_marke_kommt_zuerst_und_frisch(tmp_path):
    ordner = _szene_fuer_spiegel(tmp_path / "szene")
    spiegel = tmp_path / "renders" / "szene-0123abcd"
    gesehen = []

    def kopieren(quelle, ziel, *a, **k):
        gesehen.append((Path(quelle).name, (spiegel / video_rendern.PERSON_MARKE).is_file()))
        return shutil.copy2(quelle, ziel, *a, **k)
    vorher = time.time()
    video_rendern._spiegeln(ordner, spiegel, kopieren=kopieren)
    assert gesehen and all(da for _, da in gesehen)                       # vor jeder Kopie liegt die Marke schon
    assert video_rendern.PERSON_MARKE not in [n for n, _ in gesehen]     # sie selbst wird nicht kopiert
    assert (spiegel / video_rendern.PERSON_MARKE).stat().st_mtime >= vorher - 2
    assert _inhalt(spiegel) == _inhalt(ordner)


def test_spiegel_kopie_bricht_ab_marke_bleibt(tmp_path):
    ordner = _szene_fuer_spiegel(tmp_path / "szene")
    spiegel = tmp_path / "renders" / "szene-0123abcd"
    zahl = []

    def kopieren(quelle, ziel, *a, **k):
        zahl.append(1)
        if len(zahl) == 2:
            raise OSError("Absturz mitten in der Kopie")
        return shutil.copy2(quelle, ziel, *a, **k)
    with pytest.raises(OSError):
        video_rendern._spiegeln(ordner, spiegel, kopieren=kopieren)
    assert (spiegel / video_rendern.PERSON_MARKE).is_file() and len(_inhalt(spiegel)) >= 2


def test_spiegel_entfernen_marke_zuletzt(tmp_path, monkeypatch, caplog):
    import logging
    caplog.set_level(logging.WARNING)
    spiegel = tmp_path / "renders" / "szene-0123abcd"
    video_rendern._spiegeln(_szene_fuer_spiegel(tmp_path / "szene"), spiegel)
    echt = os.remove

    def remove(pfad, *a, **k):
        if Path(pfad).name == "figur_halb.png":
            raise PermissionError(13, "gesperrt")
        return echt(pfad, *a, **k)
    monkeypatch.setattr(video_rendern.os, "remove", remove)
    video_rendern._spiegel_entfernen(spiegel)                           # wirft nie
    assert _inhalt(spiegel) == ["figur_halb.png", video_rendern.PERSON_MARKE]
    assert "PermissionError" in caplog.text and str(spiegel) not in caplog.text and spiegel.name not in caplog.text
    monkeypatch.setattr(video_rendern.os, "remove", echt)
    video_rendern._spiegel_entfernen(spiegel)
    assert not spiegel.exists()


def test_spiegel_ohne_marke_wie_bisher(tmp_path, monkeypatch):
    ordner = _szene_fuer_spiegel(tmp_path / "szene", marke=False)
    spiegel = tmp_path / "renders" / "szene-0123abcd"
    gerufen = []
    echt_copytree = shutil.copytree

    def copytree(quelle, ziel, *a, **k):
        gerufen.append((Path(quelle), Path(ziel), k.get("dirs_exist_ok", False)))
        return echt_copytree(quelle, ziel, *a, **k)
    monkeypatch.setattr(video_rendern.shutil, "copytree", copytree)
    video_rendern._spiegeln(ordner, spiegel)
    # eine Kopie wie bisher (copytree ruft sich fuer Unterordner selbst auf: nur der erste Aufruf ist unserer)
    assert gerufen[0] == (ordner, spiegel, False) and not any(z == spiegel for _, z, _ in gerufen[1:])
    assert _inhalt(spiegel) == _inhalt(ordner) and video_rendern.PERSON_MARKE not in _inhalt(spiegel)
    entfernt = []
    monkeypatch.setattr(video_rendern.shutil, "rmtree", lambda p, ignore_errors=False: entfernt.append(
        (Path(p), ignore_errors)))
    video_rendern._spiegel_entfernen(spiegel)
    assert entfernt == [(spiegel, True)]                                 # wie bisher: rmtree(ignore_errors=True)


def test_spiegel_entfernen_ohne_ordner_wirft_nie(tmp_path):
    video_rendern._spiegel_entfernen(tmp_path / "fehlt")


def test_szene_rendern_benutzt_spiegeln_und_entfernen():
    import inspect
    quelle = inspect.getsource(video_rendern.szene_rendern)
    assert "_spiegeln(ordner, spiegel)" in quelle and "_spiegel_entfernen(spiegel)" in quelle
    assert "copytree" not in quelle and "rmtree(spiegel" not in quelle