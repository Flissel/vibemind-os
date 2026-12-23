"""Szenenblende beim Verbinden hochkanter Clips (22.12.2026): Bild blendet, Ton wird nur aneinandergehaengt.

Die Argumente werden mit ersetztem `pruefen` und `_ffmpeg` geprueft; ein Lauf mit echtem ffmpeg misst Dauer und die
Stille an der Naht."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from spaces.marketing.workers import video_pruefgroessen as vp
from spaces.marketing.workers import video_zusammen as vz
from spaces.marketing.workers.video_rendern import normal_argumente, pruefen

GEMESSEN = {"input_i": "-23.40", "input_tp": "-4.10", "input_lra": "5.60", "input_thresh": "-33.90",
            "target_offset": "0.20"}
_NR = re.compile(r"-s(\d{2,3})-f\d+\.mp4$")


def _ffmpeg_mitschneiden(monkeypatch, masse, dauern, ohne_ton=(), ohne_takt=()):
    """Ersetzt `pruefen` (Masse, 30 fps, Ton ausser fuer die Szenen in `ohne_ton`, Dauer je Szene, die Kennung des
    Takts ausser fuer die Szenen in `ohne_takt`) und `_ffmpeg` (merkt die Argumente, schreibt fuer den Messlauf ein
    Protokoll mit gueltigen Lautheitswerten und sonst die Zieldatei). Liefert die Liste der Laeufe."""
    laeufe = []

    def pruefen_(p):
        nr = int(_NR.search(Path(p).name).group(1))
        return {"breite": masse[0], "hoehe": masse[1], "fps": 30, "dauer_s": dauern[nr - 1],
                "ton": nr not in ohne_ton, "takt": nr not in ohne_takt}

    def ffmpeg_(args, zeitlimit_s, schritt, protokoll=None):
        laeufe.append(list(args))
        if protokoll is not None:
            Path(protokoll).write_text("[Parsed_loudnorm_0]\n" + json.dumps(GEMESSEN) + "\n", encoding="utf-8")
        elif args[-1] != "-":
            Path(args[-1]).write_bytes(b"x")

    monkeypatch.setattr(vz, "pruefen", pruefen_)
    monkeypatch.setattr(vz, "_ffmpeg", ffmpeg_)
    return laeufe


def _graph(lauf):
    return lauf[lauf.index("-filter_complex") + 1]


# --- Argumente --------------------------------------------------------------------------------

def test_quer_verbindet_wie_bisher_ohne_neukodierung(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1920, 1080), dauern=[5.0, 6.0])
    vz.zusammenfuegen([tmp_path / "wb-x-s01-f0.mp4", tmp_path / "wb-x-s02-f0.mp4"], tmp_path / "v.mp4")
    assert "concat" in laeufe[0] and "xfade" not in " ".join(laeufe[0])


def test_hoch_blendet_und_schneidet_den_vorlauf(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0, 6.0, 4.0])
    vz.zusammenfuegen([tmp_path / f"wb-x-s0{i}-f0.mp4" for i in (1, 2, 3)], tmp_path / "v.mp4")
    graph = laeufe[0][laeufe[0].index("-filter_complex") + 1]
    assert graph.count("xfade=transition=fade:duration=0.333") == 2
    assert "offset=4.367" in graph and "offset=10.033" in graph      # 5-0,3-0,333 und 4,367+6-0,333
    assert "amix" not in graph and "acrossfade" not in graph and "concat=n=3:v=0:a=1" in graph
    assert laeufe[0][-1].endswith(".roh.mp4") and "libx264" in laeufe[0]


def test_hoch_mit_einem_clip_schneidet_nur_den_vorlauf(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0])
    vz.zusammenfuegen([tmp_path / "wb-x-s01-f0.mp4"], tmp_path / "v.mp4")
    assert "xfade" not in " ".join(laeufe[0]) and "0.300" in " ".join(laeufe[0])


def test_hoch_zu_kurzer_clip_nennt_die_szene_vor_jedem_lauf(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0, 0.5])
    with pytest.raises(vz.ZusammenFehler) as e:
        vz.zusammenfuegen([tmp_path / "wb-x-s01-f0.mp4", tmp_path / "wb-x-s02-f0.mp4"], tmp_path / "v.mp4")
    assert "Szene 2" in e.value.grund and laeufe == []


def test_hoch_ton_anteile_ergeben_die_bilddauer(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0, 6.0, 4.0])
    vz.zusammenfuegen([tmp_path / f"wb-x-s0{i}-f0.mp4" for i in (1, 2, 3)], tmp_path / "v.mp4")
    graph = _graph(laeufe[0])
    anteile = [float(x) for x in re.findall(r"atrim=duration=([\d.]+)\[a\d+\]", graph)]
    letzter_versatz = float(re.findall(r"offset=([\d.]+)", graph)[-1])
    letztes_bild = float(re.findall(r"trim=duration=([\d.]+)\[v\d+\]", graph)[-1])
    assert len(anteile) == 3
    assert abs(sum(anteile) - (letzter_versatz + letztes_bild)) < 0.001
    assert abs(sum(anteile) - (5.0 + 6.0 + 4.0 - 0.3 - 2 * 10 / 30)) < 0.001
    assert anteile[-1] == 4.0                                          # der letzte Clip behaelt seinen Ton ganz


def test_hoch_clip_ohne_tonspur_bekommt_stille(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0, 6.0, 4.0], ohne_ton={2})
    vz.zusammenfuegen([tmp_path / f"wb-x-s0{i}-f0.mp4" for i in (1, 2, 3)], tmp_path / "v.mp4")
    graph = _graph(laeufe[0])
    assert "[1:a]" not in graph and "[0:a]" in graph and "[2:a]" in graph
    assert re.search(r"anullsrc=r=48000:cl=stereo,atrim=duration=5\.666\[a1\]", graph)
    assert "concat=n=3:v=0:a=1" in graph


def test_quer_clip_ohne_tonspur_bleibt_ein_fehler(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1920, 1080), dauern=[5.0, 6.0], ohne_ton={2})
    with pytest.raises(vz.ZusammenFehler) as e:
        vz.zusammenfuegen([tmp_path / "wb-x-s01-f0.mp4", tmp_path / "wb-x-s02-f0.mp4"], tmp_path / "v.mp4")
    assert e.value.grund == "Szene 2 hat keinen Ton." and laeufe == []


def test_hoch_ohne_kennung_verbindet_wie_auf_der_basis(tmp_path, monkeypatch):
    """Schlusswelle B: hochkante Clips ohne Kennung des Takts (vor der Aenderung gerendert, anderer Aufrufer) werden
    wie auf der Basis per concat ohne Neukodierung verbunden: kein Vorlauf faellt weg, kein Satzende."""
    hoch = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0, 6.0, 4.0], ohne_takt={1, 2, 3})
    vz.zusammenfuegen([tmp_path / f"wb-x-s0{i}-f0.mp4" for i in (1, 2, 3)], tmp_path / "v.mp4")
    quer = _ffmpeg_mitschneiden(monkeypatch, masse=(1920, 1080), dauern=[5.0, 6.0, 4.0], ohne_takt={1, 2, 3})
    vz.zusammenfuegen([tmp_path / f"wb-x-s0{i}-f0.mp4" for i in (1, 2, 3)], tmp_path / "v.mp4")
    assert hoch[0] == quer[0] and "concat" in hoch[0] and "copy" in hoch[0]
    assert "xfade" not in " ".join(hoch[0]) and "-filter_complex" not in hoch[0]
    assert [len(x) for x in (hoch, quer)] == [3, 3]


def test_hoch_ohne_kennung_braucht_ton_wie_auf_der_basis(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0, 6.0], ohne_ton={2},
                                  ohne_takt={1, 2})
    with pytest.raises(vz.ZusammenFehler) as e:
        vz.zusammenfuegen([tmp_path / "wb-x-s01-f0.mp4", tmp_path / "wb-x-s02-f0.mp4"], tmp_path / "v.mp4")
    assert e.value.grund == "Szene 2 hat keinen Ton." and laeufe == []


@pytest.mark.parametrize("ohne_takt, szene", [({3}, "Szene 3"), ({1}, "Szene 1"), ({2, 3}, "Szene 2")])
def test_gemischtes_werk_nennt_die_erste_abweichende_szene(tmp_path, monkeypatch, ohne_takt, szene):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0, 6.0, 4.0], ohne_takt=ohne_takt)
    with pytest.raises(vz.ZusammenFehler) as e:
        vz.zusammenfuegen([tmp_path / f"wb-x-s0{i}-f0.mp4" for i in (1, 2, 3)], tmp_path / "v.mp4")
    assert e.value.grund.startswith(szene + " ") and "Takt" in e.value.grund and laeufe == []


@pytest.mark.parametrize("ohne_takt, satz", [
    ({1, 2}, "Szene 1 und 2 sind nicht im Takt gebaut; bitte diese Szenen neu rendern."),     # frueh alt, spaet neu
    ({3}, "Szene 3 ist nicht im Takt gebaut; bitte diese Szene neu rendern."),               # frueh neu, spaet alt
    ({1, 3}, "Szene 1 und 3 sind nicht im Takt gebaut; bitte diese Szenen neu rendern."),
    ({1, 2, 4}, "Szene 1, 2 und 4 sind nicht im Takt gebaut; bitte diese Szenen neu rendern."),
])
def test_gemischtes_werk_nennt_alle_szenen_ohne_kennung(tmp_path, monkeypatch, ohne_takt, satz):
    """Nachrunde M1: neu rendern muessen die Szenen OHNE Kennung, alle als Nummern; zu einer Szene mit Kennung kein
    Rat, sie neu zu erzeugen."""
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0, 6.0, 4.0, 4.0], ohne_takt=ohne_takt)
    with pytest.raises(vz.ZusammenFehler) as e:
        vz.zusammenfuegen([tmp_path / f"wb-x-s0{i}-f0.mp4" for i in (1, 2, 3, 4)], tmp_path / "v.mp4")
    assert e.value.grund == satz and laeufe == []


def test_blende_argumente_setzt_gleiche_stromwerte_und_ausgabe(tmp_path):
    a = vz.blende_argumente([tmp_path / "a.mp4", tmp_path / "b.mp4"], [5.0, 6.0], tmp_path / "z.mp4")
    graph = _graph(a)
    assert graph.count("fps=30") == 2 and graph.count("settb=1/30") == 2 and graph.count("format=yuv420p") == 2
    assert graph.count("aformat=sample_rates=48000:channel_layouts=stereo") == 2 and graph.count("asetpts") == 2
    s = " ".join(a)
    assert "-pix_fmt yuv420p" in s and "-r 30" in s and "-c:a aac" in s and "-ar 48000" in s and "-ac 2" in s
    assert "+faststart" in s and a[-1] == str(tmp_path / "z.mp4")
    # Nachrunde M5: die Kennung des Takts der Clips geht nicht ins fertige Video
    assert a[a.index("-map_metadata") + 1] == "-1" and a.index("-map_metadata") < len(a) - 1


# --- echtes ffmpeg ----------------------------------------------------------------------------

_DAUER = f"{64 / 30:.4f}"        # 64 Bilder bei 30 fps


def _farbclip(ziel: Path, farbe: str) -> Path:
    """Hochkanter Clip von 2,133 s: 0,30 s Stille, 1,4 s Ton 220 Hz, 0,433 s Stille (wie Vorlauf und Nachlauf im
    Takt). Klein und schnell kodiert, die Bildqualitaet ist hier egal."""
    ton = r"aevalsrc=0.5*sin(2*PI*220*t)*between(t\,0.3\,1.7):s=48000:d=" + _DAUER
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", f"color=c={farbe}:s=1080x1920:r=30:d={_DAUER}", "-f", "lavfi", "-i", ton,
         "-c:v", "libx264", "-preset", "ultrafast", "-crf", "40", "-pix_fmt", "yuv420p", "-r", "30",
         "-c:a", "aac", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(ziel)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=120)
    return ziel


def _ton_aus(video: Path) -> Path:
    wav = video.with_suffix(".wav")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn",
                    "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "1", str(wav)],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
                   timeout=120)
    return wav


def _stromdauern(video: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json",
                        str(video)], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, check=True)
    return {s["codec_type"]: float(s["duration"]) for s in json.loads(r.stdout)["streams"]}


def _im_takt_normalisiert(roh: Path, ziel: Path) -> Path:
    """Der Weg von szene_rendern im Takt: normal_argumente mit takt=True schreibt die Kennung in die Datei."""
    subprocess.run(normal_argumente(roh, ziel, format="hoch", takt=True), stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=120)
    return ziel


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg fehlt")
def test_hoch_echter_lauf_dauer_und_stille_an_der_naht(tmp_path):
    # zwei erzeugte Farbclips 1080x1920 von 2,133 s: 0,30 s Stille, 1,4 s Ton 220 Hz, 0,433 s Stille
    a, b = _farbclip(tmp_path / "a.roh.mp4", "red"), _farbclip(tmp_path / "b.roh.mp4", "blue")
    assert pruefen(a)["takt"] is False                                  # ohne Kennung: kein Takt-Clip
    # Schlusswelle B: die Kennung ueberlebt den echten ffmpeg-Weg (geschrieben beim Normalisieren, gelesen von pruefen)
    a = _im_takt_normalisiert(a, tmp_path / "wb-x-s01-f0.mp4")
    b = _im_takt_normalisiert(b, tmp_path / "wb-x-s02-f0.mp4")
    assert pruefen(a)["takt"] is True and pruefen(b)["takt"] is True
    for roh in tmp_path.glob("*.roh.mp4"):
        roh.unlink()
    vz.zusammenfuegen([a, b], tmp_path / "v.mp4")
    assert abs(pruefen(tmp_path / "v.mp4")["dauer_s"] - (2.133 - 0.3 + 2.133 - 0.333)) < 0.08
    daten, rate = vp.wav_lesen(_ton_aus(tmp_path / "v.mp4"))
    assert vp.p4(daten, rate, [(1.4, 1.8)])["bestanden"] is True      # 0,40 s Stille zwischen den Toenen
    dauern = _stromdauern(tmp_path / "v.mp4")
    print(f"MESSUNG bild={dauern['video']:.3f} ton={dauern['audio']:.3f}")
    assert abs(dauern["video"] - dauern["audio"]) < 1 / 30                # Bild und Ton gleich lang
    assert pruefen(tmp_path / "v.mp4")["takt"] is False                  # Nachrunde M5: keine Kennung im Video
    assert sorted(x.name for x in tmp_path.iterdir() if x.name.endswith((".txt", ".roh.mp4", ".log"))) == []
