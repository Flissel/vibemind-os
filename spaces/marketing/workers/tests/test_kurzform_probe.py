"""Probe der Kurzform (22.12.2026): ein Hochformat-Video durch die ganze Strecke und die Pruefung am fertigen Video.

Gesprochen wird nur aus erzeugten Aufnahmen oder ueber einen ersetzten Sendeweg; kein Test spricht einen Dienst an.
Rendern und Verbinden sind ersetzt (Clips und Video sind dann WAV-Dateien mit der Dauer, die sie haetten), nur der
Test mit dem echten Renderlauf rendert wirklich."""
import json
import shutil
import struct
import wave
import zlib
from pathlib import Path

import pytest

from spaces.marketing.claw.video_saetze import saetze as saetze_trennen
from spaces.marketing.workers import kurzform_probe as kp
from spaces.marketing.workers import video_pruefgroessen as vp
from spaces.marketing.workers import video_rendern, video_stimme, video_worte
from spaces.marketing.workers.tests.ton_helfer import als_wav, stille, ton
from spaces.marketing.workers.video_rendern import pruefen
from spaces.marketing.workers.video_takt import ENDHALT_S, FPS, SZENENBLENDE_BILDER, VORLAUF_S

BEISPIEL = Path(__file__).resolve().parents[2] / "video_werkbank" / "probe" / "kurzform-beispiel.json"
FARBEN = ((40, 90, 160), (200, 120, 40), (60, 140, 80), (150, 60, 120))
# Ton je Satz: zwei Stuecke mit 0,24 s Pause dazwischen, zusammen 1 bis 2 s
TOENE = ((0.60, 0.50), (0.50, 0.40), (0.70, 0.60), (0.60, 0.60), (0.50, 0.50))


def _png(farbe: tuple[int, int, int], breite: int = 108, hoehe: int = 192) -> bytes:
    """Einfarbiges PNG, von Hand geschrieben (kein Werkzeug noetig)."""
    def block(art: bytes, daten: bytes) -> bytes:
        return struct.pack(">I", len(daten)) + art + daten + struct.pack(">I", zlib.crc32(art + daten) & 0xFFFFFFFF)
    roh = zlib.compress((b"\x00" + bytes(farbe) * breite) * hoehe)
    return (b"\x89PNG\r\n\x1a\n" + block(b"IHDR", struct.pack(">IIBBBBB", breite, hoehe, 8, 2, 0, 0, 0))
            + block(b"IDAT", roh) + block(b"IEND", b""))


def _wav_dauer(pfad: Path) -> float:
    with wave.open(str(pfad), "rb") as w:
        return w.getnframes() / w.getframerate()


def verbinden(toene: list[Path], ziel: Path) -> Path:
    """Der Ton, den das Verbinden ergaebe: vom ersten Szenen-Ton faellt der Vorlauf weg, jeder ausser dem letzten
    endet eine Szenenblende vor seinem Ende (dort setzt die naechste Szene ein)."""
    blende = SZENENBLENDE_BILDER / FPS
    teile, rate = [], 24000
    for i, pfad in enumerate(toene):
        daten, rate = vp.wav_lesen(pfad)
        n = len(daten) // 2
        ab = round(VORLAUF_S * rate) if i == 0 else 0
        bis = n if i == len(toene) - 1 else round(n - blende * rate)
        teile.append(daten[2 * ab:2 * bis])
    ziel.write_bytes(als_wav(b"".join(teile), rate))
    return ziel


def _strecke_ersetzen(monkeypatch) -> None:
    """Rendern und Verbinden ersetzt: ein Clip ist eine Kopie des Szenen-Tons, das Video der verbundene Ton, und der
    Ton des Videos wird nur kopiert. So haben alle Dateien die Dauer, die sie haetten."""
    def lauf(args, *a, **k):
        ton_datei = args[args.index("-i", args.index("-i") + 1) + 1] if args.count("-i") > 1 else None
        if ton_datei:
            shutil.copyfile(ton_datei, args[-1])
        else:
            Path(args[-1]).write_bytes(b"x")
        return 0

    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf", lauf)
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"breite": 1080, "hoehe": 1920, "fps": 30,
                                                            "dauer_s": _wav_dauer(Path(p)), "ton": True})
    monkeypatch.setattr(kp.video_zusammen, "zusammenfuegen",
                        lambda clips, ziel, musik=None, **k: verbinden(clips, ziel))
    monkeypatch.setattr(kp, "ton_ausziehen", lambda video, wav: shutil.copyfile(video, wav))


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    # die Werkbank dieses Rechners darf nicht auf die bezahlte Stimme stehen; die Bildordner stellt der Test zurueck
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", "")


@pytest.fixture
def beispiel():
    return BEISPIEL


@pytest.fixture
def bilder(tmp_path):
    ordner = tmp_path / "bilder"
    ordner.mkdir()
    for nr, farbe in enumerate(FARBEN, 1):
        (ordner / f"bild-{nr}.png").write_bytes(_png(farbe))
    return ordner


@pytest.fixture
def aufnahmen(tmp_path, beispiel):
    """Je Satz des Beispiels eine WAV: 0,05 s Stille, Ton mit 0,24 s Pause, 0,24 s Stille."""
    szenen = json.loads(beispiel.read_text(encoding="utf-8"))["szenen"]
    zahl = sum(len(saetze_trennen(s["text"])) for s in szenen)
    ordner = tmp_path / "aufnahmen"
    ordner.mkdir()
    for nr in range(zahl):
        a, b = TOENE[nr % len(TOENE)]
        daten = stille(0.05) + ton(a) + stille(0.24) + ton(b) + stille(0.24)
        (ordner / f"aufnahme-{nr + 1:02d}.wav").write_bytes(als_wav(daten))
    return ordner


@pytest.fixture
def zwei_szenen_ordner(monkeypatch, tmp_path, beispiel, bilder, aufnahmen):
    """Die zwei Szenen des Beispiels, gesprochen aus den Aufnahmen und mit ersetztem Rendern gebaut (ablauf.json,
    Aufnahmen, Szenen-Ton)."""
    _strecke_ersetzen(monkeypatch)
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"probe={bilder}")
    szenen = json.loads(beispiel.read_text(encoding="utf-8"))["szenen"]
    senden = kp.aufnahmen_senden(aufnahmen)
    ordner = []
    for nr, s in enumerate(szenen, 1):
        o = tmp_path / "gebaut" / f"szene-{nr:02d}"
        g = video_stimme.szene_sprechen(s["text"], "", o, senden=senden, takt=True, erkenner=lambda p, sp: None,
                                        endhalt_s=ENDHALT_S if nr == len(szenen) else 0.0)
        video_rendern.szene_rendern({"format": "hoch", "bild": s["bild"], "bild_ordner": {"probe"}}, g, {}, o,
                                    o / "clip.mp4")
        ordner.append(o)
    return ordner


@pytest.fixture
def video_ton(tmp_path, zwei_szenen_ordner):
    return verbinden([o / "stimme.wav" for o in zwei_szenen_ordner], tmp_path / "video.wav")


# --- aus dem Auftrag ----------------------------------------------------------------------------------------------

def test_lokal_senden_verlangt_immer_die_lokale_stimme(monkeypatch):
    gesehen = []
    monkeypatch.setattr(kp.video_stimme, "_post", lambda n, url=None: (gesehen.append(n), (200, {}, b""))[1])
    kp.lokal_senden({"text": "Eins.", "engine": "auto", "stimme": "s"})
    assert gesehen[0]["engine"] != "auto" and gesehen[0]["engine"] == kp.LOKALE_ENGINE and gesehen[0]["text"] == "Eins."


def test_abbruch_wenn_die_werkbank_auf_bezahlt_steht(monkeypatch, tmp_path, beispiel, bilder):
    monkeypatch.setattr(kp.video_stimme, "direkt_elevenlabs", lambda: True)
    gesprochen = []
    monkeypatch.setattr(kp.video_stimme, "szene_sprechen", lambda *a, **k: gesprochen.append(1))
    assert kp.main(["--szenen", str(beispiel), "--bilder", str(bilder), "--ziel", str(tmp_path / "z")]) == 2
    assert gesprochen == []


def test_probe_laeuft_durch_die_strecke_und_besteht_die_pruefung(monkeypatch, tmp_path, beispiel, bilder, aufnahmen):
    # Rendern und Verbinden ersetzt (schreiben Dateien mit passender Dauer); gesprochen wird aus erzeugten Aufnahmen
    _strecke_ersetzen(monkeypatch)
    ergebnis = kp.bauen(beispiel, bilder, tmp_path / "z", aufnahmen=aufnahmen, erkenner=lambda p, s: None)
    assert ergebnis["bestanden"] is True and {"p1", "p2", "p3", "p4"} <= set(ergebnis)
    assert (tmp_path / "z" / "szene-01" / "ablauf.json").is_file() and (tmp_path / "z" / "pruefung.json").is_file()


def test_aufnahmen_senden_meldet_fehlende_aufnahme(tmp_path):
    assert kp.aufnahmen_senden(tmp_path)({"text": "Eins."})[0] == 500


def test_video_pruefen_rechnet_die_lage_der_szenen(tmp_path, zwei_szenen_ordner, video_ton):
    e = vp.video_pruefen(video_ton, zwei_szenen_ordner)
    assert e["bestanden"] is True and e["p4"]["schlechtester"] == pytest.approx(0.40, abs=0.03)


@pytest.mark.skipif(not video_rendern.eingerichtet() or shutil.which("ffmpeg") is None, reason="Renderer fehlt")
def test_probe_echter_renderlauf_mit_erzeugtem_ton_und_erzeugten_bildern(tmp_path, beispiel, bilder, aufnahmen):
    ergebnis = kp.bauen(beispiel, bilder, tmp_path / "z", aufnahmen=aufnahmen, erkenner=lambda p, s: None)
    _messung_ausgeben(tmp_path / "z", ergebnis)
    assert ergebnis["bestanden"] is True and pruefen(tmp_path / "z" / "video.mp4")["hoehe"] == 1920


# --- ergaenzt -----------------------------------------------------------------------------------------------------

def _messung_ausgeben(ziel: Path, ergebnis: dict) -> None:
    """Zahlen des echten Laufs fuer den Bericht (sichtbar mit -rP): je Pruefgroesse bestanden und schlechtester Wert,
    Dauer des Videos und je Szene Dauer des Ablaufs neben der Dauer des Clips."""
    zeilen = [f"{k}: bestanden={ergebnis[k]['bestanden']} schlechtester={ergebnis[k]['schlechtester']}"
              for k in ("p1", "p2", "p3", "p4")]
    zeilen.append(f"video: {pruefen(ziel / 'video.mp4')['dauer_s']:.3f} s")
    for o in sorted(ziel.glob("szene-*")):
        a = json.loads((o / "ablauf.json").read_text(encoding="utf-8"))
        zeilen.append(f"{o.name}: ablauf {a['dauer_s']:.3f} s, clip {pruefen(o / 'clip.mp4')['dauer_s']:.3f} s")
    print("MESSUNG\n" + "\n".join(zeilen))


def test_abbruch_wenn_der_lokale_dienst_nicht_antwortet(monkeypatch, tmp_path, beispiel, bilder, capsys):
    monkeypatch.setattr(kp.video_stimme, "stimme_bereit", lambda *a, **k: False)
    gesprochen = []
    monkeypatch.setattr(kp.video_stimme, "szene_sprechen", lambda *a, **k: gesprochen.append(1))
    assert kp.main(["--szenen", str(beispiel), "--bilder", str(bilder), "--ziel", str(tmp_path / "z")]) == 2
    assert gesprochen == [] and "antwortet nicht" in capsys.readouterr().out


def test_ohne_aufnahmen_spricht_die_probe_nur_ueber_den_lokalen_weg(monkeypatch, tmp_path, beispiel, bilder):
    monkeypatch.setattr(kp.video_stimme, "stimme_bereit", lambda *a, **k: True)
    wege = []

    def sprechen(*a, **k):
        wege.append(k.get("senden"))
        raise video_stimme.StimmeFehler("Halt nach dem ersten Satz.")

    monkeypatch.setattr(kp.video_stimme, "szene_sprechen", sprechen)
    assert kp.main(["--szenen", str(beispiel), "--bilder", str(bilder), "--ziel", str(tmp_path / "z")]) == 1
    assert wege == [kp.lokal_senden]


def test_aufnahmen_senden_liefert_der_reihe_nach_ueber_alle_szenen(tmp_path):
    for name, laenge in (("b.wav", 2), ("a.wav", 1), ("c.txt", 3)):
        (tmp_path / name).write_bytes(als_wav(stille(0.01 * laenge)))
    senden = kp.aufnahmen_senden(tmp_path)
    antworten = [senden({"text": "x"}) for _ in range(3)]
    assert [a[0] for a in antworten] == [200, 200, 500]
    assert antworten[0][2] == (tmp_path / "a.wav").read_bytes() and antworten[1][2] == (tmp_path / "b.wav").read_bytes()


def test_main_fasst_zusammen_ohne_text_der_szenen(monkeypatch, tmp_path, beispiel, bilder, aufnahmen, capsys):
    _strecke_ersetzen(monkeypatch)
    # main nimmt den Erkenner von szene_sprechen; hier ohne Erkennung (sie laedt ein Modell und dauert)
    monkeypatch.setattr(video_worte, "erkennen", lambda wav, sprache="de": None)
    rueck = kp.main(["--szenen", str(beispiel), "--bilder", str(bilder), "--ziel", str(tmp_path / "z"),
                     "--aufnahmen", str(aufnahmen)])
    aus = capsys.readouterr().out
    assert rueck == 0 and "P4" in aus and str(tmp_path / "z" / "video.mp4") in aus
    texte = [s["text"] for s in json.loads(beispiel.read_text(encoding="utf-8"))["szenen"]]
    assert not any(w in aus for t in texte for w in t.split() if len(w) > 4)


def test_probe_raeumt_alte_szenen_weg_und_laesst_fremdes_liegen(monkeypatch, tmp_path, beispiel, bilder, aufnahmen):
    _strecke_ersetzen(monkeypatch)
    ziel = tmp_path / "z"
    (ziel / "szene-07").mkdir(parents=True)
    (ziel / "notiz.txt").write_text("bleibt", encoding="utf-8")
    kp.bauen(beispiel, bilder, ziel, aufnahmen=aufnahmen, erkenner=lambda p, s: None)
    assert sorted(o.name for o in ziel.glob("szene-*")) == ["szene-01", "szene-02"]
    assert (ziel / "notiz.txt").read_text(encoding="utf-8") == "bleibt"


def test_bildordner_der_probe_gilt_nur_waehrend_des_baus(monkeypatch, tmp_path, beispiel, bilder, aufnahmen):
    _strecke_ersetzen(monkeypatch)
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", "vorher=x")
    kp.bauen(beispiel, bilder, tmp_path / "z", aufnahmen=aufnahmen, erkenner=lambda p, s: None)
    assert kp.os.environ["WERKBANK_BILD_WURZELN"] == "vorher=x"
