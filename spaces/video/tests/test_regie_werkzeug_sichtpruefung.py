"""Sichtpruefung: Form, Schrift, Motiv, Doppeltes und Clips. Jede Regel mit einem Bild, das besteht, und einem, das
durchfaellt.

Kein Modell, kein Netz, kein ffmpeg: Die ``Augen`` sind Attrappen, die Bilder zeichnet der Test. Nur ein Test startet
die Texterkennung von Windows, und nur, wo es ``powershell.exe`` gibt.
"""
from __future__ import annotations

import io
import json
import os
import random
import shutil
import struct
import subprocess
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.werkzeuge import sichtpruefung
from spaces.video.regie.werkzeuge.sichtpruefung import (Augen, PruefungFehlt, bereit, bild_maengel, bild_zurichten,
                                                        clip_maengel)

MOTIV = "two colleagues at a workbench in soft daylight"


def bild(saat: int = 1, breite: int = 1376, hoehe: int = 768) -> Image.Image:
    """Bunte Flaechen; jede Saat ergibt ein deutlich anderes Bild."""
    zufall = random.Random(saat)
    klein = Image.new("RGB", (9, 6))
    klein.putdata([tuple(zufall.randrange(256) for _ in range(3)) for _ in range(54)])
    return klein.resize((breite, hoehe), Image.Resampling.BICUBIC)


def als_bytes(quelle: Image.Image, form: str = "PNG") -> bytes:
    strom = io.BytesIO()
    quelle.save(strom, form)
    return strom.getvalue()


def gemalt(grund: tuple[int, int, int], fleck: tuple[int, int, int] | None = None, anteil: float = 0.0) -> bytes:
    """Eine Flaeche in ``grund``, in der Mitte ein Rechteck in ``fleck`` mit ``anteil`` der Flaeche."""
    quelle = Image.new("RGB", (1376, 768), grund)
    if fleck is not None:
        breite, hoehe = (round(seite * anteil ** 0.5) for seite in quelle.size)
        quelle.paste(fleck, ((1376 - breite) // 2, (768 - hoehe) // 2, (1376 + breite) // 2, (768 + hoehe) // 2))
    return als_bytes(quelle)


def streuung(roh: bytes) -> float:
    with Image.open(io.BytesIO(roh)) as offen:
        return float(np.asarray(offen.convert("L")).std())


def ablegen(ziel: Path, saat: int = 1) -> Path:
    assert bild_zurichten(als_bytes(bild(saat)), ziel) is None
    return ziel


def augen(**ersatz: Any) -> Augen:
    """Augen, vor denen alles besteht: keine Schrift, das Motiv passt, der Clip dauert 5 s und bewegt sich."""
    def clipbild(_: Path, sekunde: float, ziel: Path) -> None:
        bild(round(sekunde * 100)).save(ziel)

    return Augen(**({"schrift": lambda bilder: [""] * len(bilder), "stellen": lambda bilder: [0] * len(bilder),
                     "motiv": lambda *_: 0.3, "clipbild": clipbild,
                     "clip": lambda _: {"breite": 1920, "hoehe": 1080, "dauer_s": 5.0}} | ersatz))


def fehlt(satz: str) -> Any:
    def werfen(*_: Any) -> Any:
        raise PruefungFehlt(satz)

    return werfen


# --- Form ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("masse", [(1376, 768), (1280, 720), (2752, 1536), (1536, 864)])
def test_gute_form_wird_ein_jpeg_in_voller_groesse(tmp_path: Path, masse: tuple[int, int]) -> None:
    ziel = tmp_path / "bild.jpg"
    assert bild_zurichten(als_bytes(bild(1, *masse)), ziel) is None
    with Image.open(ziel) as fertig:
        assert (fertig.format, fertig.size, fertig.mode) == ("JPEG", (1920, 1080), "RGB")
    assert [datei.name for datei in tmp_path.iterdir()] == ["bild.jpg"]


def test_zuschneiden_verzerrt_nicht(tmp_path: Path) -> None:
    quelle = Image.new("RGB", (1500, 800), "white")
    ImageDraw.Draw(quelle).ellipse((650, 300, 850, 500), fill="black")
    assert bild_zurichten(als_bytes(quelle), tmp_path / "bild.jpg") is None
    with Image.open(tmp_path / "bild.jpg") as fertig:
        dunkel = np.asarray(fertig.convert("L")) < 128
    assert abs(int(dunkel.any(axis=0).sum()) - int(dunkel.any(axis=1).sum())) <= 2


@pytest.mark.parametrize(("roh", "wort"), [
    (b"", "lesbar"), (b"kein Bild", "lesbar"), (als_bytes(bild())[:5000], "lesbar"),
    (als_bytes(bild(1, 1279, 720)), "1280"), (als_bytes(bild(1, 1376, 1376)), "Querformat"),
    (als_bytes(bild(1, 1300, 2300)), "Querformat"), (als_bytes(bild(1, 2600, 1000)), "Querformat"),
    (als_bytes(Image.new("RGB", (1376, 768), (90, 120, 150))), "einfarbig")],
    ids=["leer", "text", "abgeschnitten", "schmal", "quadrat", "hoch", "breit", "einfarbig"])
def test_schlechte_form_ist_ein_satz_und_keine_datei(tmp_path: Path, roh: bytes, wort: str) -> None:
    satz = bild_zurichten(roh, tmp_path / "bild.jpg")
    assert satz is not None and wort in satz and satz.endswith(".")
    assert list(tmp_path.iterdir()) == []


def test_einfarbiges_geht_nur_wenn_es_erlaubt_ist(tmp_path: Path) -> None:
    dunkel, ziel = als_bytes(Image.new("RGB", (1920, 1080), (6, 7, 8))), tmp_path / "bild.jpg"
    assert "einfarbig" in bild_zurichten(dunkel, ziel) and not ziel.exists()
    assert bild_zurichten(dunkel, ziel, einfarbig_erlaubt=True) is None and ziel.is_file()


@pytest.mark.parametrize(("roh", "wort"), [
    (b"kein Bild", "lesbar"), (als_bytes(bild(1, 1279, 720)), "1280"), (als_bytes(bild(1, 1376, 1376)), "Querformat")],
    ids=["text", "schmal", "quadrat"])
def test_auch_wo_einfarbiges_erlaubt_ist_gilt_die_form(tmp_path: Path, roh: bytes, wort: str) -> None:
    assert wort in bild_zurichten(roh, tmp_path / "bild.jpg", einfarbig_erlaubt=True)
    assert list(tmp_path.iterdir()) == []


def test_streuung_dunkler_bilder_gemessen() -> None:
    """Daran haengt ``STREUUNG_MIN_DUNKEL``: weit ueber Schwarz, weit unter einem kleinen hellen Fleck."""
    grund, fleck = (6, 6, 10), (200, 150, 90)
    assert streuung(gemalt((0, 0, 0))) == 0.0
    assert streuung(gemalt(grund, fleck, 0.004)) == pytest.approx(9.6, abs=0.1)
    assert streuung(gemalt(grund, fleck, 0.02)) == pytest.approx(21.3, abs=0.1)
    assert sichtpruefung.STREUUNG_MIN_DUNKEL == 4.0 and sichtpruefung.STREUUNG_MIN == 12.0


def test_ein_dunkles_bild_mit_wenig_inhalt_besteht_nur_als_dunkel(tmp_path: Path) -> None:
    roh = gemalt(grund=(6, 6, 10), fleck=(200, 150, 90), anteil=0.004)          # Streuung 9,6: zwischen beiden Grenzen
    assert bild_zurichten(roh, tmp_path / "a.jpg") == "Das Bild ist fast einfarbig."
    assert bild_zurichten(roh, tmp_path / "b.jpg", dunkel=True) is None
    assert [datei.name for datei in tmp_path.iterdir()] == ["b.jpg"]


@pytest.mark.parametrize("roh", [gemalt((0, 0, 0)), gemalt((6, 6, 10)), gemalt((6, 6, 10), (30, 30, 34), 0.02)],
                         ids=["schwarz", "fast schwarz", "kaum sichtbarer fleck"])
def test_ein_schwarzes_bild_faellt_auch_als_dunkel_durch(tmp_path: Path, roh: bytes) -> None:
    assert bild_zurichten(roh, tmp_path / "c.jpg", dunkel=True) == "Das Bild ist fast einfarbig."
    assert list(tmp_path.iterdir()) == []


def grauverlauf(von: int, bis: int) -> bytes:
    """Von links nach rechts gleichmaessig heller; der Mittelwert liegt in der Mitte zwischen beiden."""
    zeile = np.linspace(von, bis, 1376).round().astype(np.uint8)
    return als_bytes(Image.fromarray(np.tile(zeile, (768, 1))).convert("RGB"))


@pytest.mark.parametrize(("von", "bis", "gut"), [(185, 215, False), (52, 82, False), (45, 75, True)],
                         ids=["hell", "knapp zu hell", "knapp dunkel"])
def test_die_niedrige_grenze_gilt_nur_fuer_wirklich_dunkle_bilder(tmp_path: Path, von: int, bis: int,
                                                                  gut: bool) -> None:
    """Alle drei streuen gleich, rund 8,7; nur der Mittelwert (200, 67, 60) unterscheidet sie."""
    roh, satz = grauverlauf(von, bis), "Das Bild ist fast einfarbig."
    assert streuung(roh) == pytest.approx(8.7, abs=0.1)
    assert bild_zurichten(roh, tmp_path / "a.jpg") == satz
    assert bild_zurichten(roh, tmp_path / "b.jpg", dunkel=True) == (None if gut else satz)
    assert [datei.name for datei in tmp_path.iterdir()] == (["b.jpg"] if gut else [])


def test_ein_helles_bild_mit_inhalt_besteht_auch_als_dunkel(tmp_path: Path) -> None:
    roh = grauverlauf(150, 250)
    assert streuung(roh) > sichtpruefung.STREUUNG_MIN
    assert bild_zurichten(roh, tmp_path / "a.jpg", dunkel=True) is None


def test_erlaubtes_einfarbiges_geht_auch_als_dunkel(tmp_path: Path) -> None:
    ziel = tmp_path / "bild.jpg"
    assert bild_zurichten(gemalt((0, 0, 0)), ziel, einfarbig_erlaubt=True, dunkel=True) is None and ziel.is_file()


@pytest.mark.parametrize(("roh", "wort"), [
    (b"kein Bild", "lesbar"), (als_bytes(bild(1, 1279, 720)), "1280"), (als_bytes(bild(1, 1376, 1376)), "Querformat")],
    ids=["text", "schmal", "quadrat"])
def test_auch_fuer_dunkle_bilder_gilt_die_form(tmp_path: Path, roh: bytes, wort: str) -> None:
    assert wort in bild_zurichten(roh, tmp_path / "bild.jpg", dunkel=True)
    assert list(tmp_path.iterdir()) == []


def gedreht(marke: int, art: int, wert: bytes) -> bytes:
    """Ein sonst gutes Bild mit Drehung in den EXIF-Daten und dahinter einer kaputten Angabe."""
    felder = struct.pack("<HHIHH", 0x0112, 3, 1, 6, 0) + struct.pack("<HHI", marke, art, 1) + wert
    strom = io.BytesIO()
    bild(1, 1376, 768).save(strom, "JPEG", exif=b"Exif\0\0II*\0\x08\0\0\0\x02\0" + felder + b"\0\0\0\0")
    return strom.getvalue()


@pytest.mark.parametrize("angabe", [(0x011A, 2, b"ab\0\0"), (0xA005, 1, b"ab\0\0"), (0x010F, 11, b"ab\0\0")],
                         ids=["TypeError", "struct.error", "AttributeError"])
def test_kaputte_exif_daten_heissen_nicht_lesbar(tmp_path: Path, angabe: tuple[int, int, bytes]) -> None:
    assert bild_zurichten(gedreht(*angabe), tmp_path / "bild.jpg") == sichtpruefung.SATZ_BILD_UNLESBAR
    assert list(tmp_path.iterdir()) == []


# --- Schrift, Motiv, Doppeltes -------------------------------------------------------------------


@pytest.mark.parametrize("text", ["", ".", "i", "I . |", "a - 1", " \n ", "7 3", "7\n3\n4", "i l I 1", "1 1 1 1"])
def test_einzelne_zeichen_sind_keine_schrift(tmp_path: Path, text: str) -> None:
    assert bild_maengel(ablegen(tmp_path / "a.jpg"), MOTIV, [], augen(schrift=lambda _: [text])) == []


@pytest.mark.parametrize("text", ["Mutual Bank", "a1", "42", "Öl", ". ab .", "7 3 4 5 6", "1 + 1 7 3 4", "S A L E"])
def test_schrift_faellt_durch(tmp_path: Path, text: str) -> None:
    maengel = bild_maengel(ablegen(tmp_path / "a.jpg"), MOTIV, [], augen(schrift=lambda _: [text]))
    assert len(maengel) == 1 and "Schrift" in maengel[0]
    assert text not in maengel[0]


@pytest.mark.parametrize(("stellen", "gut"), [(0, True), (1, True), (2, False), (30, False)])
def test_schriftstellen_ab_grenzwert(tmp_path: Path, stellen: int, gut: bool) -> None:
    """Kleine, schraege Schrift findet nur der Schriftfinder; eine einzelne Stelle ist oft Rad oder Knopf."""
    maengel = bild_maengel(ablegen(tmp_path / "a.jpg"), MOTIV, [], augen(stellen=lambda _: [stellen]))
    assert maengel == ([] if gut else ["Im Bild steht Schrift."])


def test_schriftfinder_laeuft_nur_ohne_gelesenes(tmp_path: Path) -> None:
    """Er braucht Sekunden je Bild: Was die Texterkennung schon gelesen hat, sucht er nicht noch einmal."""
    maengel = bild_maengel(ablegen(tmp_path / "a.jpg"), MOTIV, [],
                           augen(schrift=lambda _: ["SALE"], stellen=fehlt("nicht noetig")))
    assert maengel == ["Im Bild steht Schrift."]


@pytest.mark.parametrize(("wert", "gut"), [(0.23, True), (0.31, True), (0.2299, False), (float("nan"), False)])
def test_motiv_ab_grenzwert(tmp_path: Path, wert: float, gut: bool) -> None:
    gefragt = []
    maengel = bild_maengel(ablegen(tmp_path / "a.jpg"), MOTIV, [],
                           augen(motiv=lambda datei, motiv: gefragt.append((datei, motiv)) or wert))
    assert gefragt == [(tmp_path / "a.jpg", MOTIV)]
    assert (maengel == []) is gut
    assert gut or "Motiv" in maengel[0]


def test_ohne_motiv_wird_es_nie_gemessen(tmp_path: Path) -> None:
    """``None`` steht fuer ein Bezugsbild; ein leerer Motivtext ist keines und wird gemessen."""
    datei, gefragt = ablegen(tmp_path / "a.jpg"), []
    blind = augen(motiv=lambda *angaben: gefragt.append(angaben) or 0.0)
    assert bild_maengel(datei, None, [], blind) == [] and gefragt == []
    assert bild_maengel(datei, "", [], blind) == ["Das Bild zeigt das Motiv nicht."]


def test_ohne_motiv_bleiben_schrift_und_doppeltes(tmp_path: Path) -> None:
    datei, kopie, anderes = (ablegen(tmp_path / f"{i}.jpg", saat) for i, saat in enumerate((1, 1, 2)))
    schrift, doppelt = "Im Bild steht Schrift.", "Das Bild sieht fast gleich aus wie ein anderes im Video."
    assert bild_maengel(datei, None, [], augen(schrift=lambda _: ["SALE"])) == [schrift]
    assert bild_maengel(datei, None, [], augen(stellen=lambda _: [2])) == [schrift]
    assert bild_maengel(datei, None, [anderes], augen()) == []
    assert bild_maengel(datei, None, [anderes, kopie], augen()) == [doppelt]


@pytest.mark.parametrize("ersatz", [{"schrift": fehlt("Weg.")}, {"stellen": fehlt("Weg.")}, {"schrift": lambda _: []}],
                         ids=["schrift", "stellen", "ohne ergebnis"])
def test_ohne_motiv_faellt_eine_ausgefallene_pruefung_auf(tmp_path: Path, ersatz: dict) -> None:
    with pytest.raises(PruefungFehlt):
        bild_maengel(ablegen(tmp_path / "a.jpg"), None, [], augen(**ersatz))


def test_fast_gleiches_bild_faellt_durch(tmp_path: Path) -> None:
    erstes, anderes = ablegen(tmp_path / "a.jpg", 1), ablegen(tmp_path / "b.jpg", 2)
    heller = bild(1).point(lambda wert: min(255, wert + 6))
    ImageDraw.Draw(heller).rectangle((20, 20, 60, 60), fill="white")
    assert bild_zurichten(als_bytes(heller), tmp_path / "c.jpg") is None
    assert bild_maengel(anderes, MOTIV, [erstes], augen()) == []
    maengel = bild_maengel(tmp_path / "c.jpg", MOTIV, [anderes, erstes], augen())
    assert len(maengel) == 1 and "gleich" in maengel[0]


def test_unlesbares_vergleichsbild_haelt_nichts_an(tmp_path: Path) -> None:
    datei, kopie = ablegen(tmp_path / "a.jpg"), ablegen(tmp_path / "b.jpg")
    leer, halb, weg = tmp_path / "leer.jpg", tmp_path / "halb.jpg", tmp_path / "weg.jpg"
    leer.write_bytes(b"")
    halb.write_bytes(kopie.read_bytes()[:9000])
    assert bild_maengel(datei, MOTIV, [leer, halb, weg], augen()) == []
    maengel = bild_maengel(datei, MOTIV, [leer, halb, weg, kopie], augen())
    assert len(maengel) == 1 and "gleich" in maengel[0]


def test_eigenes_bild_unlesbar_ist_eine_ausgefallene_pruefung(tmp_path: Path) -> None:
    (tmp_path / "a.jpg").write_bytes(b"")
    with pytest.raises(PruefungFehlt) as gefangen:
        bild_maengel(tmp_path / "a.jpg", MOTIV, [], augen())
    assert "a.jpg" not in str(gefangen.value)


def test_abgelegt_wird_erst_wenn_es_auf_der_platte_ist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folge: list[str] = []
    fsync, replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda griff: folge.append("fsync") or fsync(griff))
    monkeypatch.setattr(os, "replace", lambda von, nach: folge.append("replace") or replace(von, nach))
    ablegen(tmp_path / "a.jpg")
    sichtpruefung.datei_ablegen(b"clip", tmp_path / "c.mp4")
    assert folge == ["fsync", "replace"] * 2 and (tmp_path / "c.mp4").read_bytes() == b"clip"


def test_alle_maengel_auf_einmal(tmp_path: Path) -> None:
    datei = ablegen(tmp_path / "a.jpg")
    kopie = ablegen(tmp_path / "b.jpg")
    assert len(bild_maengel(kopie, MOTIV, [datei], augen(schrift=lambda _: ["ABC"], motiv=lambda *_: 0.1))) == 3


def test_ausgefallene_pruefung_ist_kein_mangel(tmp_path: Path) -> None:
    datei = ablegen(tmp_path / "a.jpg")
    for ersatz in ({"schrift": fehlt("Weg.")}, {"motiv": fehlt("Weg.")}, {"schrift": lambda _: []}):
        with pytest.raises(PruefungFehlt):
            bild_maengel(datei, MOTIV, [], augen(**ersatz))


# --- Clip ----------------------------------------------------------------------------------------


def test_guter_clip_besteht_mit_drei_bildern(tmp_path: Path) -> None:
    sekunden, gelesen = [], []
    gut = augen()

    def clipbild(clip: Path, sekunde: float, ziel: Path) -> None:
        sekunden.append(sekunde)
        gut.clipbild(clip, sekunde, ziel)

    maengel = clip_maengel(tmp_path / "c.mp4", tmp_path, augen(
        clipbild=clipbild, schrift=lambda bilder: gelesen.extend(bilder) or [""] * len(bilder)))
    assert maengel == []
    assert len(sekunden) == len(gelesen) == 3
    assert sekunden[0] == 0 and sekunden[1] == 2.5 and 4.5 <= sekunden[2] < 5.0


@pytest.mark.parametrize(("angaben", "wort"), [
    ({"breite": 1080, "hoehe": 1920, "dauer_s": 5.0}, "Querformat"),
    ({"breite": 1920, "hoehe": 1080, "dauer_s": 4.4}, "Sekunden"),
    ({"breite": 1920, "hoehe": 1080, "dauer_s": float("nan")}, "Sekunden")])
def test_clip_mit_falscher_form(tmp_path: Path, angaben: dict, wort: str) -> None:
    maengel = clip_maengel(tmp_path / "c.mp4", tmp_path, augen(clip=lambda _: angaben))
    assert len(maengel) == 1 and wort in maengel[0]


def test_stehender_clip_faellt_durch(tmp_path: Path) -> None:
    maengel = clip_maengel(tmp_path / "c.mp4", tmp_path, augen(clipbild=lambda c, s, ziel: bild(1).save(ziel)))
    assert len(maengel) == 1 and "bewegt" in maengel[0]


@pytest.mark.parametrize("stelle", [0, 1, 2])
def test_schrift_an_jeder_stelle_des_clips(tmp_path: Path, stelle: int) -> None:
    texte = ["", "", ""]
    texte[stelle] = "SALE"
    maengel = clip_maengel(tmp_path / "c.mp4", tmp_path, augen(schrift=lambda _: texte))
    assert len(maengel) == 1 and "Schrift" in maengel[0]


def scheitert(stueck: str, wo: Callable[[Path], bool]) -> Augen:
    """Augen, deren ``stueck`` an allen Clips scheitert, auf die ``wo`` zutrifft."""
    gut = getattr(augen(), stueck)

    def auge(datei: Path, *angaben: Any) -> Any:
        if wo(datei):
            raise RenderFehler("ffmpeg endete mit Exit 1.")
        return gut(datei, *angaben)

    return augen(**{stueck: auge})


@pytest.mark.parametrize("stueck", ["clip", "clipbild"])
def test_unlesbarer_clip_ist_nur_ein_mangel_wenn_die_probe_gelingt(tmp_path: Path, stueck: str) -> None:
    clip = tmp_path / "c.mp4"
    maengel = clip_maengel(clip, tmp_path, scheitert(stueck, lambda datei: datei == clip))
    assert len(maengel) == 1 and "lesbar" in maengel[0]
    with pytest.raises(PruefungFehlt, match="ffmpeg"):
        clip_maengel(clip, tmp_path, scheitert(stueck, lambda _: True))


def test_kaputtes_clipbild_ist_ein_unlesbarer_clip(tmp_path: Path) -> None:
    maengel = clip_maengel(tmp_path / "c.mp4", tmp_path, augen(clipbild=lambda c, s, ziel: ziel.write_bytes(b"x")))
    assert maengel == [sichtpruefung.SATZ_CLIP_UNLESBAR]


@pytest.mark.parametrize("fehler", [subprocess.TimeoutExpired("x", 60), OSError("C:/geheim")])
@pytest.mark.parametrize("stueck", ["clip", "clipbild"])
def test_gestoertes_ffmpeg_ist_kein_mangel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stueck: str,
                                           fehler: Exception) -> None:
    def run(*_: Any, **__: Any) -> Any:
        raise fehler

    monkeypatch.setattr(shutil, "which", lambda name: name)
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(PruefungFehlt) as gefangen:
        clip_maengel(tmp_path / "c.mp4", tmp_path, augen(**{stueck: getattr(Augen.echt(), stueck)}))
    assert "geheim" not in str(gefangen.value)


# --- bereit --------------------------------------------------------------------------------------


def test_bereit_probiert_alles_einmal() -> None:
    assert bereit(augen()) is None


@pytest.mark.parametrize("stueck", ["schrift", "stellen", "motiv", "clip", "clipbild"])
def test_bereit_nennt_was_fehlt(stueck: str) -> None:
    assert bereit(augen(**{stueck: fehlt("Das fehlt hier.")})) == "Das fehlt hier."


def test_bereit_ohne_powershell(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sichtpruefung.shutil, "which", lambda _: None)
    satz = bereit(augen(schrift=Augen.echt().schrift))
    assert satz is not None and "Texterkennung" in satz


@pytest.mark.parametrize("stueck", ["clip", "clipbild"])
def test_bereit_ohne_ffmpeg(monkeypatch: pytest.MonkeyPatch, stueck: str) -> None:
    monkeypatch.setattr(sichtpruefung.shutil, "which", lambda _: None)
    satz = bereit(augen(**{stueck: getattr(Augen.echt(), stueck)}))
    assert satz is not None and "ffmpeg" in satz


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="ffmpeg fehlt")
def test_bereit_mit_echtem_ffmpeg() -> None:
    echt = Augen.echt()
    assert bereit(augen(clip=echt.clip, clipbild=echt.clipbild)) is None


def fastembed_attrappe(monkeypatch: pytest.MonkeyPatch, fehler: Exception | None = None) -> list[tuple]:
    """Setzt ``fastembed`` durch ein Modul ohne Modell; die Liste haelt, womit geladen und was gemessen wurde."""
    aufrufe: list[tuple] = []

    class Modell:
        def __init__(self, name: str, **angaben: Any) -> None:
            aufrufe.append((name, angaben))
            if fehler is not None:
                raise fehler
            self.name = name

        def embed(self, dinge: list) -> Any:
            aufrufe.append(("embed", dinge[0]))
            yield np.array([3.0, 4.0]) if self.name.endswith("vision") else np.array([0.0, 2.0])

    modul = types.ModuleType("fastembed")
    modul.ImageEmbedding = modul.TextEmbedding = Modell                 # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "fastembed", modul)
    return aufrufe


def test_messmodell_nur_von_der_platte_und_nur_einmal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", "modelle")
    aufrufe = fastembed_attrappe(monkeypatch)
    messen, datei = Augen.echt().motiv, ablegen(tmp_path / "a.jpg")
    assert aufrufe == []                                                # erst beim ersten Gebrauch
    assert messen(datei, "x" * 400) == pytest.approx(0.8)
    assert messen(datei, "kurz") == pytest.approx(0.8)
    geladen = [aufruf for aufruf in aufrufe if aufruf[0] != "embed"]
    assert geladen == [(name, {"cache_dir": "modelle", "local_files_only": True})
                       for name in ("Qdrant/clip-ViT-B-32-vision", "Qdrant/clip-ViT-B-32-text")]
    assert [text for art, text in aufrufe if art == "embed" and isinstance(text, str)] == ["x" * 300, "kurz"]


def test_bereit_ohne_messmodell(monkeypatch: pytest.MonkeyPatch) -> None:
    fastembed_attrappe(monkeypatch, ValueError("Could not load model from C:/irgendwo"))
    satz = bereit(augen(motiv=Augen.echt().motiv))
    assert satz is not None and "Messmodell" in satz and "irgendwo" not in satz


# --- Schriftfinder -------------------------------------------------------------------------------


def finder_attrappe(monkeypatch: pytest.MonkeyPatch, ausgabe: bytes, code: int = 0,
                    fehler: Exception | None = None) -> list[tuple[list[str], dict]]:
    aufrufe = []

    def run(args: list[str], **angaben: Any) -> Any:
        aufrufe.append((args, angaben))
        if fehler is not None:
            raise fehler
        angaben["stdout"].write(ausgabe)
        return subprocess.CompletedProcess(args, code)

    monkeypatch.setattr(sichtpruefung.subprocess, "run", run)
    return aufrufe


def test_schriftfinder_sucht_alle_bilder_in_einem_prozess(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    aufrufe = finder_attrappe(monkeypatch, b"Hinweis einer Bibliothek\r\n[0, 3]\r\n")
    dateien = [tmp_path / "ä b.jpg", tmp_path / "c.jpg"]
    assert Augen.echt().stellen(dateien) == [0, 3]
    [(args, angaben)] = aufrufe
    assert args[:2] == [sys.executable, "-P"] and Path(args[2]).name == "schrift_finden.py" and Path(args[2]).is_file()
    assert args[3:] == [str(datei.resolve()) for datei in dateien] and angaben["timeout"] == 180


@pytest.mark.parametrize(("ausgabe", "code"), [
    (b"", 0), (b"[1]\n", 1), (b"Fehler\n", 0), (b"{}\n", 0), (b"[null]\n", 0), (b"[]\n", 0), (b"[0, 0]\n", 0)])
def test_kaputte_antwort_des_schriftfinders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ausgabe: bytes,
                                            code: int) -> None:
    finder_attrappe(monkeypatch, ausgabe, code)
    with pytest.raises(PruefungFehlt, match="Schriftfinder"):
        bild_maengel(ablegen(tmp_path / "a.jpg"), MOTIV, [], augen(stellen=Augen.echt().stellen))


@pytest.mark.parametrize("fehler", [subprocess.TimeoutExpired("x", 180), OSError("C:/geheim")])
def test_bereit_ohne_schriftfinder(monkeypatch: pytest.MonkeyPatch, fehler: Exception) -> None:
    finder_attrappe(monkeypatch, b"", fehler=fehler)
    satz = bereit(augen(stellen=Augen.echt().stellen))
    assert satz is not None and "Schriftfinder" in satz and "geheim" not in satz
    assert "EASYOCR_MODULE_PATH" in sichtpruefung.ABHILFE[satz]


def test_schriftfinder_findet_kleine_schrift(tmp_path: Path) -> None:
    """Der echte Schriftfinder, wo er eingerichtet ist."""
    leer, voll = ablegen(tmp_path / "leer.jpg"), Image.new("RGB", (1920, 1080), "white")
    for zeile in range(4):
        ImageDraw.Draw(voll).text((300, 400 + 60 * zeile), "Quartalsbericht", fill="black",
                                  font=ImageFont.load_default(26))
    voll.save(tmp_path / "voll.jpg")
    try:
        stellen = Augen.echt().stellen([leer, tmp_path / "voll.jpg"])
    except PruefungFehlt as grund:
        pytest.skip(str(grund))
    assert stellen[0] < sichtpruefung.STELLEN_MIN <= stellen[1]


# --- Texterkennung -------------------------------------------------------------------------------


def powershell_attrappe(monkeypatch: pytest.MonkeyPatch, ausgabe: bytes, code: int = 0,
                        fehler: Exception | None = None) -> list[tuple[list[str], dict, list[str], list[tuple]]]:
    """Je Start: Argumente, Angaben, die Pfade der Liste und die Masse dieser Bilder."""
    aufrufe = []

    def run(args: list[str], **angaben: Any) -> Any:
        liste = Path(args[-1]).read_text(encoding="utf-8").splitlines()
        aufrufe.append((args, angaben, liste, [Image.open(io.BytesIO(Path(p).read_bytes())).size for p in liste]))
        if fehler is not None:
            raise fehler
        angaben["stdout"].write(ausgabe)
        return subprocess.CompletedProcess(args, code)

    monkeypatch.setattr(sichtpruefung.shutil, "which", lambda name: name)
    monkeypatch.setattr(sichtpruefung.subprocess, "run", run)
    return aufrufe


def test_texterkennung_liest_jedes_bild_gross_und_klein(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein Prozess fuer alles: erst die Bilder, dann ihre Kopien, 640 breit."""
    texte = ("Übergabe ✓", "", "", "", "SALE", "")
    aufrufe = powershell_attrappe(monkeypatch, "".join(
        json.dumps({"text": text}, ensure_ascii=False) + "\n" for text in texte).encode())
    dateien = [ablegen(tmp_path / name) for name in ("ä b.jpg", "c.jpg", "d.jpg")]
    assert [text.strip() for text in Augen.echt().schrift(dateien)] == ["Übergabe ✓", "SALE", ""]
    [(args, angaben, liste, masse)] = aufrufe
    assert masse == [(1920, 1080)] * 3 + [(640, 360)] * 3
    assert args[:5] == ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    assert Path(args[5]).is_file() and Path(args[5]).name == "schrift_lesen.ps1"
    assert angaben["timeout"] == 60 and liste[:3] == [str(datei.resolve()) for datei in dateien]


def test_kleine_kopie_macht_aus_zwei_zeichen_kein_wort(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    powershell_attrappe(monkeypatch, b'{"text": "i"}\n{"text": "I"}\n')
    assert bild_maengel(ablegen(tmp_path / "a.jpg"), MOTIV, [], augen(schrift=Augen.echt().schrift)) == []


def test_unlesbares_bild_laesst_die_texterkennung_ausfallen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    aufrufe = powershell_attrappe(monkeypatch, b"")
    with pytest.raises(PruefungFehlt, match="Texterkennung"):
        Augen.echt().schrift([tmp_path / "weg.jpg"])
    assert aufrufe == []


@pytest.mark.parametrize(("ausgabe", "code"), [
    (b"", 0), (b'{"text": ""}\n', 0), (b'{"text": ""}\n' * 3, 0), (b'{"text": ""}\n' * 2, 1), (b"Fehler\n" * 2, 0),
    (b'{"text": null}\n' * 2, 0), (b'{"text": "\xff"}\n' * 2, 0), (b"[]\n" * 2, 0)])
def test_kaputte_antwort_der_texterkennung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ausgabe: bytes,
                                           code: int) -> None:
    powershell_attrappe(monkeypatch, ausgabe, code)
    with pytest.raises(PruefungFehlt, match="Texterkennung"):
        Augen.echt().schrift([ablegen(tmp_path / "a.jpg")])


@pytest.mark.parametrize("fehler", [subprocess.TimeoutExpired("x", 60), OSError("C:/geheim")])
def test_texterkennung_laeuft_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fehler: Exception) -> None:
    aufrufe = powershell_attrappe(monkeypatch, b"", fehler=fehler)
    with pytest.raises(PruefungFehlt) as gefangen:
        Augen.echt().schrift([ablegen(tmp_path / "a.jpg")])
    assert len(aufrufe) == 1
    assert "geheim" not in str(gefangen.value)


def test_ohne_sprache_ein_eigener_satz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    powershell_attrappe(monkeypatch, b"", sichtpruefung.EXIT_OHNE_SPRACHE)
    with pytest.raises(PruefungFehlt, match="Sprache"):
        Augen.echt().schrift([ablegen(tmp_path / "a.jpg")])


@pytest.mark.skipif(shutil.which("powershell.exe") is None, reason="Texterkennung gibt es nur unter Windows")
def test_texterkennung_von_windows(tmp_path: Path) -> None:
    ordner = tmp_path / "Prüfung"
    ordner.mkdir()
    leer, voll = ablegen(ordner / "leer.jpg"), Image.new("RGB", (1920, 1080), "white")
    ImageDraw.Draw(voll).text((300, 400), "Übergabe 42", fill="black", font=ImageFont.load_default(60))
    voll.save(ordner / "voll.jpg")
    try:
        texte = Augen.echt().schrift([leer, ordner / "voll.jpg", leer])
    except PruefungFehlt as grund:
        pytest.skip(str(grund))
    assert texte[0].strip() == texte[2].strip() == "" and "bergabe" in texte[1] and "\ufffd" not in texte[1]
