"""Kontaktboegen aus den Standbildern einer Messung: Zahl, Reihenfolge, Beschriftung, Groesse."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from PIL import Image

from spaces.video.regie.uebernahme.kontaktbogen import (
    BOEGEN_MAX,
    BOGEN_BILDER,
    BOGEN_MAX_BYTES,
    KACHEL_HOCH,
    KACHEL_QUER,
    KontaktbogenFehler,
    boegen_bauen,
)


def _bilder(eintrag: Path, anzahl: int) -> list[dict]:
    ordner = eintrag / "bilder"
    ordner.mkdir(parents=True, exist_ok=True)
    zeilen = []
    for i in range(anzahl):
        szene, k = i // 3 + 1, i % 3
        name = f"szene-{szene:03d}-{k}.jpg"
        Image.new("RGB", (360, 640), (i * 3 % 256, 80, 160)).save(ordner / name, "JPEG")
        zeilen.append({"datei": f"bilder/{name}", "szene": szene, "frame": i * 10, "sekunde": i * 0.5})
    return zeilen


@pytest.mark.parametrize("anzahl, boegen", [(1, 1), (7, 1), (12, 1), (13, 2), (60, 5), (72, 6)])
def test_zahl_der_boegen(tmp_path: Path, anzahl: int, boegen: int) -> None:
    ergebnis = boegen_bauen(tmp_path / "e", _bilder(tmp_path / "e", anzahl), tmp_path / "z")
    assert len(ergebnis) == boegen
    assert sum(len(b.bilder) for b in ergebnis) == anzahl
    assert all(len(b.bilder) <= BOGEN_BILDER for b in ergebnis)


def test_mehr_bilder_als_platz_werden_gleichmaessig_gewaehlt(tmp_path: Path) -> None:
    zeilen = _bilder(tmp_path / "e", 90)
    ergebnis = boegen_bauen(tmp_path / "e", zeilen, tmp_path / "z")
    assert len(ergebnis) == BOEGEN_MAX
    gewaehlt = [bild["sekunde"] for b in ergebnis for bild in b.bilder]
    assert len(gewaehlt) == BOEGEN_MAX * BOGEN_BILDER
    assert gewaehlt[0] == 0.0 and gewaehlt[-1] == 89 * 0.5
    assert gewaehlt == sorted(gewaehlt)


def test_reihenfolge_nach_sekunde_und_beschriftung(tmp_path: Path) -> None:
    zeilen = list(reversed(_bilder(tmp_path / "e", 4)))
    zeilen[0] = {**zeilen[0], "sekunde": 12.34}
    (bogen,) = boegen_bauen(tmp_path / "e", zeilen, tmp_path / "z")
    assert [b["sekunde"] for b in bogen.bilder] == [0.0, 0.5, 1.0, 12.34]
    assert bogen.beschriftungen == ["Szene 1 · 0,0 s", "Szene 1 · 0,5 s", "Szene 1 · 1,0 s", "Szene 2 · 12,3 s"]


def test_boegen_sind_kleine_jpegs(tmp_path: Path) -> None:
    ergebnis = boegen_bauen(tmp_path / "e", _bilder(tmp_path / "e", 24), tmp_path / "z")
    for nummer, bogen in enumerate(ergebnis, start=1):
        assert bogen.datei == tmp_path / "z" / f"bogen-{nummer}.jpg"
        assert 0 < bogen.datei.stat().st_size < BOGEN_MAX_BYTES
        with Image.open(bogen.datei) as bild:
            assert bild.format == "JPEG"
            assert bild.width <= 1200 and bild.height <= 1200


def test_ungueltige_zeilen_werden_uebergangen(tmp_path: Path) -> None:
    eintrag = tmp_path / "e"
    zeilen = _bilder(eintrag, 3)
    (eintrag / "bilder" / "kein-bild.jpg").write_bytes(b"kein jpeg")
    (eintrag / "bilder" / "szene-009-0.jpg").write_bytes(b"kein jpeg")
    Image.new("RGB", (10, 10)).save(tmp_path / "draussen.jpg", "JPEG")
    schlecht = [
        {"datei": "bilder/../../draussen.jpg", "szene": 1, "frame": 1, "sekunde": 1.0},
        {"datei": "bilder/kein-bild.jpg", "szene": 1, "frame": 1, "sekunde": 1.0},
        {"datei": "bilder/szene-009-0.jpg", "szene": 9, "frame": 1, "sekunde": 1.0},
        {"datei": "bilder/szene-001-0.jpg", "szene": "1", "frame": 1, "sekunde": 1.0},
        {"datei": "bilder/szene-001-0.jpg", "szene": 1, "frame": 1, "sekunde": float("nan")},
        {"datei": "bilder/szene-001-0.jpg", "szene": True, "frame": 1, "sekunde": 1.0},
        {"datei": "bilder/szene-077-0.jpg", "szene": 77, "frame": 1, "sekunde": 1.0},
        "keine zeile",
    ]
    (bogen,) = boegen_bauen(eintrag, zeilen + schlecht, tmp_path / "z")
    assert len(bogen.bilder) == 3


def test_verknuepfung_wird_uebergangen(tmp_path: Path) -> None:
    eintrag = tmp_path / "e"
    zeilen = _bilder(eintrag, 2)
    Image.new("RGB", (10, 10)).save(tmp_path / "fremd.jpg", "JPEG")
    try:
        os.symlink(tmp_path / "fremd.jpg", eintrag / "bilder" / "szene-005-0.jpg")
    except OSError:
        pytest.skip("Verknuepfungen sind hier nicht erlaubt")
    zeilen.append({"datei": "bilder/szene-005-0.jpg", "szene": 5, "frame": 1, "sekunde": 9.0})
    (bogen,) = boegen_bauen(eintrag, zeilen, tmp_path / "z")
    assert len(bogen.bilder) == 2


def test_ohne_gueltiges_bild_fehler(tmp_path: Path) -> None:
    with pytest.raises(KontaktbogenFehler):
        boegen_bauen(tmp_path / "e", [], tmp_path / "z")
    with pytest.raises(KontaktbogenFehler):
        boegen_bauen(tmp_path / "e", [{"datei": "bilder/szene-001-0.jpg", "szene": 1, "frame": 0, "sekunde": 0}],
                     tmp_path / "z")


def _quer(eintrag: Path, anzahl: int) -> list[dict]:
    ordner = eintrag / "bilder"
    ordner.mkdir(parents=True, exist_ok=True)
    zeilen = []
    for i in range(anzahl):
        name = f"szene-{i + 1:03d}-0.jpg"
        Image.new("RGB", (1280, 720), (i * 3 % 256, 80, 160)).save(ordner / name, "JPEG")
        zeilen.append({"datei": f"bilder/{name}", "szene": i + 1, "frame": i * 10, "sekunde": i * 20.0})
    return zeilen


def test_kacheln_quer_fuer_erklaervideo(tmp_path: Path) -> None:
    """Stufe 2: Fuer Erklaervideos sind die Kacheln quer (320 x 180), sonst bliebe vom Bild zu wenig."""
    (bogen,) = boegen_bauen(tmp_path / "e", _quer(tmp_path / "e", 8), tmp_path / "z", kachel=KACHEL_QUER)
    assert KACHEL_QUER == (320, 180)
    with Image.open(bogen.datei) as bild:
        assert bild.size == (4 * 320, 2 * (180 + 30))


def test_kacheln_hochkant_wie_bisher(tmp_path: Path) -> None:
    (bogen,) = boegen_bauen(tmp_path / "e", _bilder(tmp_path / "e", 8), tmp_path / "z")
    assert KACHEL_HOCH == (240, 320)
    with Image.open(bogen.datei) as bild:
        assert bild.size == (4 * 240, 2 * (320 + 30))


def test_quer_bleibt_unter_der_groesse_der_tuer(tmp_path: Path) -> None:
    ergebnis = boegen_bauen(tmp_path / "e", _quer(tmp_path / "e", 72), tmp_path / "z", kachel=KACHEL_QUER)
    assert len(ergebnis) == BOEGEN_MAX
    assert all(0 < b.datei.stat().st_size < BOGEN_MAX_BYTES for b in ergebnis)


def test_riesiges_bild_wird_uebergangen(tmp_path: Path) -> None:
    eintrag = tmp_path / "e"
    zeilen = _bilder(eintrag, 1)
    Image.new("RGB", (9000, 100)).save(eintrag / "bilder" / "szene-002-0.jpg", "JPEG")
    zeilen.append({"datei": "bilder/szene-002-0.jpg", "szene": 2, "frame": 1, "sekunde": 3.0})
    (bogen,) = boegen_bauen(eintrag, zeilen, tmp_path / "z")
    assert len(bogen.bilder) == 1
