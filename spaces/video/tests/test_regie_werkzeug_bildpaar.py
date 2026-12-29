"""Bildpaar: ob zwei Bilder sich decken, wo sie sich unterscheiden, der gerechnete Clip und der Probe-Befehl. Alle
Bilder malt der Test selbst."""
from __future__ import annotations

import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.werkzeuge import bauteile, bildbau, bildpaar, server
from spaces.video.regie.werkzeuge.bildpaar import Paarplan
from spaces.video.regie.werkzeuge.lauf import LaufFehler

BREITE, HOEHE = 1920, 1080
ORTE = [(400, 300), (1200, 700), (1500, 250)]
ERSCHEINEN_3 = {"form": "erscheinen", "ab_satz": 0, "stellen": 3, "folge": "staerke"}
VOM_PUNKT = {"form": "ausbreiten", "ab_satz": 0, "von": "punkt", "licht": False}
braucht_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                    reason="ffmpeg fehlt")


def grundbild(saat: int, formen: int = 8, teiler: int = 1) -> np.ndarray:
    """Dunkler Grund mit weichen, mittelhellen Formen aus der Saat; ``teiler`` macht sie kleiner."""
    wuerfel = random.Random(saat)
    bild = Image.new("RGB", (BREITE, HOEHE), (10, 12, 16))
    stift = ImageDraw.Draw(bild)
    for _ in range(formen):
        x, y = wuerfel.randrange(BREITE), wuerfel.randrange(HOEHE)
        b, h = wuerfel.randrange(80, 260) // teiler, wuerfel.randrange(60, 200) // teiler
        farbe = tuple(wuerfel.randrange(60, 140) for _ in range(3))
        wuerfel.choice((stift.ellipse, stift.rectangle))((x - b, y - h, x + b, y + h), fill=farbe)
    feld = np.asarray(bild.filter(ImageFilter.GaussianBlur(6)), dtype=np.float32)
    feld.setflags(write=False)
    return feld


def mit_scheiben(a: np.ndarray, orte: Sequence[tuple[int, int]], radius: int, hell: Sequence[float] = (),
                 hart: bool = False) -> np.ndarray:
    """``a`` mit hellen Scheiben, in der Mitte am staerksten und zum Rand weich, ``hart`` ueberall gleich hell;
    ``hell`` ist die Farbe je Scheibe."""
    b = a.copy()
    y, x = np.ogrid[-radius:radius + 1, -radius:radius + 1]
    weit = np.hypot(x, y) / radius
    deckkraft = (weit <= 1 if hart else np.cos(np.pi / 2 * np.minimum(weit, 1)) ** 2).astype(np.float32)[..., None]
    for (mx, my), farbe in zip(orte, hell or [250.0] * len(orte), strict=True):
        stelle = b[my - radius:my + radius + 1, mx - radius:mx + radius + 1]
        stelle += deckkraft * (farbe - stelle)
    return b


def stellen(felder: dict[tuple[int, int], float], breite: int = 60, hoehe: int = 40, **angaben: int) -> list:
    """Die Stellen eines Paars, dessen Unterschied je Feld (Spalte, Zeile) vorgegeben ist, wieder als Felder."""
    b = np.zeros((hoehe, breite), dtype=np.float32)
    for (spalte, zeile), wert in felder.items():
        b[zeile, spalte] = wert
    b = np.repeat(np.kron(b, np.ones((8, 8), dtype=np.float32))[..., None], 3, axis=2)
    return [((x - 4) / 8, (y - 4) / 8) for x, y in bildpaar.flecken(np.zeros_like(b), b, **angaben)]


@pytest.fixture(scope="module")
def grund() -> np.ndarray:
    return grundbild(saat=1)


@pytest.fixture(scope="module")
def schwarz() -> np.ndarray:
    return np.zeros((HOEHE, BREITE, 3), dtype=np.float32)


def test_laden_gibt_das_bild_als_feld(tmp_path: Path) -> None:
    datei = tmp_path / "regal.png"
    Image.new("RGB", (BREITE, HOEHE), (0, 128, 255)).save(datei)
    feld = bildpaar.laden(datei)
    assert feld.shape == (HOEHE, BREITE, 3) and feld.dtype == np.float32
    assert feld[0, 0].tolist() == feld[-1, -1].tolist() == [0.0, 128.0, 255.0]


def test_laden_lehnt_eine_andere_groesse_ab(tmp_path: Path) -> None:
    datei = tmp_path / "werkbank-nah.png"
    Image.new("RGB", (1280, 720)).save(datei)
    with pytest.raises(LaufFehler) as fehler:
        bildpaar.laden(datei)
    assert "1920" in str(fehler.value) and "werkbank-nah" not in str(fehler.value)


def test_der_unterschied_ist_der_groesste_kanal_in_beide_richtungen() -> None:
    a = np.array([[[10, 20, 30], [200, 100, 50]]], dtype=np.float32)
    b = np.array([[[15, 20, 0], [200, 101, 50]]], dtype=np.float32)
    assert bildpaar.unterschied(a, b).tolist() == bildpaar.unterschied(b, a).tolist() == [[30.0, 1.0]]


def test_die_maske_ist_weich_und_laesst_kleine_unterschiede_weg() -> None:
    d = np.zeros((100, 200), dtype=np.float32)
    d[:, :100], d[:, 100:] = 200.0, bildpaar.MASKE_AB
    m = bildpaar.maske(d)
    assert m.shape == d.shape and m.min() == 0.0 and m.max() == 1.0
    assert (m[:, :90] == 1.0).all() and (m[:, 150:] == 0.0).all()
    assert ((m[50, 100:130] > 0.0) & (m[50, 100:130] < 1.0)).any()          # weicher Rand, nach aussen gewachsen


# Gemessen an den drei Paaren, die folgen (maske_anteil / inhalt_anteil / aussen):
#   deckend, drei Scheiben          0,0054 / 0,019 / 0,01
#   zwei verschiedene Bilder        0,4445 / 0,941 / 25,34
#   reiches Bild, 16 verschoben     0,2335 / 0,493 / 10,49      (nur der Anteil am Inhalt schlaegt an)
def test_ein_paar_mit_wenigen_neuen_flecken_deckt(grund: np.ndarray) -> None:
    urteil = bildpaar.deckung(grund, mit_scheiben(grund, ORTE, radius=40))
    assert urteil.deckt and urteil.inhalt_anteil < 0.15 and urteil.aussen < 3.0


def test_zwei_verschiedene_bilder_decken_nicht(grund: np.ndarray) -> None:
    assert not bildpaar.deckung(grund, grundbild(saat=2)).deckt


def test_ein_verschobenes_bild_deckt_nicht() -> None:
    reich = grundbild(saat=3, formen=300, teiler=6)
    urteil = bildpaar.deckung(reich, np.roll(reich, 16, axis=1))
    assert urteil.maske_anteil >= bildpaar.AENDERUNG_MIN and not urteil.deckt


def test_dasselbe_bild_zweimal_deckt_nicht_und_hat_keine_stellen(grund: np.ndarray) -> None:
    urteil = bildpaar.deckung(grund, grund)
    assert urteil.maske_anteil < bildpaar.AENDERUNG_MIN and not urteil.deckt
    assert bildpaar.flecken(grund, grund) == []


def test_zwei_schwarze_bilder_decken_nicht(schwarz: np.ndarray) -> None:
    assert bildpaar.deckung(schwarz, schwarz) == bildpaar.Deckung(0.0, 0.0, 0.0, False)


def test_ein_unterschied_neben_den_flecken_verhindert_die_deckung(grund: np.ndarray) -> None:
    urteil = bildpaar.deckung(grund, mit_scheiben(grund + 20, ORTE, radius=40))
    assert urteil.maske_anteil >= bildpaar.AENDERUNG_MIN and urteil.inhalt_anteil <= bildpaar.DECKUNG_INHALT_MAX
    assert urteil.aussen > bildpaar.DECKUNG_AUSSEN_MAX and not urteil.deckt


def test_die_masse_der_deckung_stimmen_mit_der_rechnung_von_hand() -> None:
    a, b = np.zeros((2, 100, 1000, 3), dtype=np.float32)
    a[:, :200], b[:, :200] = 0, 20              # Hintergrund in beiden: zaehlt nirgends
    a[:, 200:400], b[:, 200:400] = 26, 20       # Inhalt nur in A
    a[:, 400:600], b[:, 400:600] = 20, 38       # Inhalt nur in B
    a[:, 600:900], b[:, 600:900] = 100, 100
    a[:, 900:], b[:, 900:] = 50, 250            # neu; die Maske reicht 7 Punkte weiter nach links
    urteil = bildpaar.deckung(a, b)
    assert urteil.maske_anteil == pytest.approx(107 / 1000, abs=0.002)
    assert urteil.inhalt_anteil == pytest.approx(107 / 800, abs=0.002)
    assert urteil.aussen == pytest.approx((200 * 6 + 200 * 18) / 693, abs=0.03)
    assert urteil.deckt


def test_ohne_inhalt_neben_der_maske_ist_aussen_null() -> None:
    a = np.zeros((80, 80, 3), dtype=np.float32)
    assert bildpaar.deckung(a, a + 200) == bildpaar.Deckung(1.0, 1.0, 0.0, False)


def test_die_staerksten_stellen_werden_gefunden_und_geordnet(grund: np.ndarray) -> None:
    gefunden = bildpaar.flecken(grund, mit_scheiben(grund, ORTE, radius=40))
    assert len(gefunden) == 3
    for (x, y), (gx, gy) in zip(sorted(ORTE), bildpaar.ordnen(gefunden, "links"), strict=True):
        assert abs(x - gx) <= 8 and abs(y - gy) <= 8


def test_hoechstens_nimmt_die_staerksten_in_ihrer_reihenfolge(schwarz: np.ndarray) -> None:
    gefunden = bildpaar.flecken(schwarz, mit_scheiben(schwarz, ORTE, radius=40, hell=(150, 250, 200)), hoechstens=2)
    assert len(gefunden) == 2
    for (x, y), (gx, gy) in zip([ORTE[1], ORTE[2]], gefunden, strict=True):
        assert abs(x - gx) <= 8 and abs(y - gy) <= 8


def test_zwei_scheiben_innerhalb_der_sperre_sind_eine_stelle(schwarz: np.ndarray) -> None:
    sperre = bildpaar.FLECK_SPERRE * bildpaar.FLECK_FELD
    nah = mit_scheiben(schwarz, [(800, 500), (800 + sperre // 2, 500)], radius=20)
    assert len(bildpaar.flecken(schwarz, nah)) == 1
    fern = mit_scheiben(schwarz, [(800, 500), (800 + 2 * sperre, 500)], radius=20)
    assert len(bildpaar.flecken(schwarz, fern)) == 2


def test_eine_grosse_gleich_helle_scheibe_ist_eine_stelle_in_ihrer_mitte(grund: np.ndarray) -> None:
    for x, y in ORTE:
        [(gx, gy)] = bildpaar.flecken(grund, mit_scheiben(grund, [(x, y)], radius=60, hart=True))
        assert abs(x - gx) <= 8 and abs(y - gy) <= 8


def test_zwei_stellen_etwas_ueber_der_sperre_bleiben_zwei(schwarz: np.ndarray) -> None:
    orte = [(800, 500), (896, 500)]
    gefunden = bildpaar.flecken(schwarz, mit_scheiben(schwarz, orte, radius=20, hart=True))
    assert len(gefunden) == 2
    for (x, y), (gx, gy) in zip(orte, gefunden, strict=True):
        assert abs(x - gx) <= 8 and abs(y - gy) <= 8


def test_ab_welchem_unterschied_ein_feld_eine_stelle_ist() -> None:
    assert stellen({(20, 20): 39.5}) == []
    assert stellen({(20, 20): 40.5}) == [(20, 20)]


def test_schwache_felder_ziehen_den_ort_nicht_mit() -> None:
    assert stellen({(20, 20): 100} | {(x, 20): 39 for x in range(21, 29)}) == [(20, 20)]


def test_der_ort_ist_der_gewichtete_schwerpunkt() -> None:
    assert stellen({(20, 20): 150, (28, 20): 50}) == [(22, 20)]


def test_die_sperre_reicht_zehn_felder_weit_in_jeder_richtung() -> None:
    assert len(stellen({(20, 20): 100, (30, 20): 100})) == len(stellen({(20, 20): 100, (27, 27): 100})) == 1
    assert stellen({(20, 20): 100, (31, 20): 90}) == [(20, 20), (31, 20)]
    assert stellen({(20, 20): 100, (28, 28): 90}) == [(20, 20), (28, 28)]


def test_das_anfangsfeld_kommt_nicht_noch_einmal_wenn_der_ort_weit_wegrueckt() -> None:
    flaechen = {(29, y): 90 for y in range(17, 24)} | {(37, y): 90 for y in range(16, 25)}
    [(x, y)] = stellen({(20, 20): 100} | flaechen)
    assert x > 20 + bildpaar.FLECK_SPERRE and y == 20


def test_ohne_angabe_kommen_hoechstens_sechs_stellen() -> None:
    acht = {(5 + 15 * (i % 4), 5 + 20 * (i // 4)): 100 + i for i in range(8)}
    assert stellen(acht) == list(acht)[:1:-1]
    assert len(stellen(acht, hoechstens=50)) == 8


def test_gleich_starke_stellen_kommen_immer_von_oben_links(schwarz: np.ndarray) -> None:
    b = schwarz.copy()
    for x, y in ((1200, 400), (400, 400), (800, 80)):
        b[y:y + 8, x:x + 8] = 200.0
    assert bildpaar.flecken(schwarz, b) == [(804, 84), (404, 404), (1204, 404)]


def test_ordnen_kennt_die_drei_folgen_auch_bei_gleichstand() -> None:
    orte = [(900, 100), (100, 700), (900, 50), (300, 100)]
    assert bildpaar.ordnen(orte, "staerke") == orte
    assert bildpaar.ordnen(orte, "links") == [(100, 700), (300, 100), (900, 50), (900, 100)]
    assert bildpaar.ordnen(orte, "oben") == [(900, 50), (300, 100), (900, 100), (100, 700)]
    assert bildpaar.ordnen(orte[::-1], "links") == bildpaar.ordnen(orte, "links")


# --- Plan ----------------------------------------------------------------------------------------------------------


def paar_mit_plan(stellen: int, zeiten: Sequence[float]) -> tuple[np.ndarray, np.ndarray, Paarplan]:
    """Ein deckendes Paar mit weissen Scheiben und der Plan dazu; weiss, damit das Leuchten dort nichts mehr aendert."""
    a = grundbild(saat=1)
    b = mit_scheiben(a, ORTE[:stellen], radius=40, hell=[255] * stellen, hart=True)
    plan = bildpaar.planen(a, b, ERSCHEINEN_3 | {"stellen": stellen}, zeiten)
    assert isinstance(plan, Paarplan)
    return a, b, plan


@pytest.fixture(scope="module")
def balken(schwarz: np.ndarray) -> np.ndarray:
    """Schwarz mit einem grauen Balken von links nach rechts und einem von oben nach unten; die Mitte ist (960, 540)."""
    b = schwarz.copy()
    b[500:580, 100:1820] = 120
    b[60:1020, 920:1000] = 120
    return b


def test_planen_nimmt_die_staerksten_stellen_in_der_folge(grund: np.ndarray) -> None:
    b = mit_scheiben(grund, ORTE, radius=40, hell=(250, 180, 220), hart=True)
    paar = ERSCHEINEN_3 | {"stellen": 2}
    nach_staerke, von_oben = (bildpaar.planen(grund, b, paar | {"folge": folge}, [0.5, 1]) for folge in
                              ("staerke", "oben"))
    assert isinstance(nach_staerke, Paarplan) and isinstance(von_oben, Paarplan)
    for plan, erwartet in ((nach_staerke, [ORTE[0], ORTE[2]]), (von_oben, [ORTE[2], ORTE[0]])):
        assert (plan.form, plan.zeiten, len(plan.orte)) == ("erscheinen", (0.5, 1.0), 2)
        for (x, y), (gx, gy) in zip(erwartet, plan.orte, strict=True):
            assert abs(x - gx) <= 8 and abs(y - gy) <= 8


def test_zu_wenige_stellen_sind_ein_grund_fuer_den_rueckfall() -> None:
    a = grundbild(saat=1)
    grund = bildpaar.planen(a, mit_scheiben(a, [(400, 300)], radius=60), ERSCHEINEN_3, (0.5, 1.0, 1.5))
    assert grund == "Im Unterschied der Bilder ist nur 1 Stelle zu finden."
    grund = bildpaar.planen(a, mit_scheiben(a, ORTE[:2], radius=40), ERSCHEINEN_3, (0.5, 1.0, 1.5))
    assert grund == "Im Unterschied der Bilder sind nur 2 Stellen zu finden."


def test_bilder_die_sich_nicht_decken_sind_ein_grund_fuer_den_rueckfall(grund: np.ndarray) -> None:
    for paar in (ERSCHEINEN_3, VOM_PUNKT):
        assert bildpaar.planen(grund, grundbild(saat=2), paar, (0.5,)) == "Die beiden Bilder decken sich nicht."


def test_ein_zu_kleiner_unterschied_hat_seinen_eigenen_grund(grund: np.ndarray, schwarz: np.ndarray) -> None:
    kaum = "Die beiden Bilder unterscheiden sich kaum."
    klein = mit_scheiben(grund, ORTE[:1], radius=40)
    for paar in (ERSCHEINEN_3 | {"stellen": 1}, VOM_PUNKT):
        assert bildpaar.planen(grund, klein, paar, (0.5,)) == bildpaar.planen(grund, grund, paar, (0.5,)) == kaum
        assert bildpaar.planen(schwarz, schwarz, paar, (0.5,)) == kaum      # ohne Inhalt fehlt nur der Unterschied
        # Kaum Maske, aber ueberall etwas anders: Das deckt sich nicht
        assert bildpaar.planen(grund, grund + 20, paar, (0.5,)) == "Die beiden Bilder decken sich nicht."


def test_planen_fuer_ausbreiten(grund: np.ndarray) -> None:
    b = mit_scheiben(grund, ORTE, radius=40, hell=(180, 250, 180))
    plan = bildpaar.planen(grund, b, VOM_PUNKT | {"licht": True}, (0.5,))
    assert isinstance(plan, Paarplan)
    [(x, y)] = plan.orte
    assert abs(x - 1200) <= 8 and abs(y - 700) <= 8
    assert (plan.von, plan.dann, plan.licht, plan.reichweite) == ("punkt", None, True, None)
    plan = bildpaar.planen(grund, b, VOM_PUNKT | {"dann": "unten"}, (0.5, 2.0))
    assert isinstance(plan, Paarplan) and (plan.dann, plan.reichweite) == ("unten", bildpaar.REICHWEITE)
    assert bildpaar.planen(grund, b, VOM_PUNKT | {"von": "links"}, (0.5,)) == Paarplan("ausbreiten", (0.5,), (),
                                                                                       von="links")


def test_ein_blasser_unterschied_hat_keinen_ursprung_aber_eine_richtung() -> None:
    a = np.full((HOEHE, BREITE, 3), 100, dtype=np.float32)
    b = a.copy()
    b[300:500, 300:900] += 38
    assert bildpaar.deckung(a, b).deckt and bildpaar.flecken(a, b) == []
    satz = "Im Unterschied der Bilder ist keine Stelle zu finden."
    assert bildpaar.planen(a, b, VOM_PUNKT, (0.5,)) == bildpaar.planen(a, b, ERSCHEINEN_3, (0.5,)) == satz
    plan = bildpaar.planen(a, b, VOM_PUNKT | {"von": "links"}, (0.0,))
    assert isinstance(plan, Paarplan)
    mitte = bildpaar.einzelbild(a, b, plan, 1.0, 3.2)
    assert mitte[400, 320, 0] == 138 and mitte[400, 1000, 0] == 100


# --- Einzelbild ----------------------------------------------------------------------------------------------------


def punkt(bild: np.ndarray, ort: tuple[int, int]) -> int:
    return int(bild[ort[1], ort[0], 0])


def test_das_erste_bild_ist_a_und_das_letzte_ist_b() -> None:
    a, b, plan = paar_mit_plan(stellen=3, zeiten=(0.5, 1.0, 1.5))
    assert np.array_equal(bildpaar.einzelbild(a, b, plan, 0.0, 4.0), a.astype(np.uint8))
    assert np.array_equal(bildpaar.einzelbild(a, b, plan, 4.0, 4.0), b.astype(np.uint8))


def test_eine_stelle_erscheint_erst_zu_ihrer_zeit() -> None:
    a, b, plan = paar_mit_plan(stellen=2, zeiten=(0.5, 2.0))
    (x1, y1), (x2, y2) = plan.orte
    frueh = bildpaar.einzelbild(a, b, plan, 1.6, 6.0)
    assert abs(int(frueh[y1, x1, 0]) - int(b[y1, x1, 0])) <= 2          # erste Stelle steht
    assert abs(int(frueh[y2, x2, 0]) - int(a[y2, x2, 0])) <= 2          # zweite noch nicht


def test_eine_stelle_leuchtet_beim_erscheinen_auf_und_steht_dann(schwarz: np.ndarray) -> None:
    ort = (400, 300)
    b = mit_scheiben(schwarz, [ort], radius=80, hell=(100,), hart=True)
    plan = Paarplan("erscheinen", (0.5,), (ort,))
    halb, da, steht = (bildpaar.einzelbild(schwarz, b, plan, t, 8.0) for t in (0.95, 1.4, 2.7))
    # Farbe 100, Leuchten 0,55 · 100, in der Mitte vom Weichzeichnen kaum geschwaecht
    assert punkt(halb, ort) == pytest.approx(50 + 55 * 0.5 * (1 - 0.45 / 2.2), abs=6)
    assert punkt(da, ort) == pytest.approx(100 + 55 * (1 - 0.9 / 2.2), abs=6)
    assert punkt(steht, ort) == 100
    assert punkt(steht, (456, 300)) == pytest.approx(50, abs=1)         # halbe Deckkraft im Abstand FLECK_RADIUS
    assert punkt(steht, (475, 300)) == 0                                # weiter weg erst zum Schluss


def test_ueberlappende_stellen_decken_nicht_doppelt(schwarz: np.ndarray) -> None:
    b = np.full_like(schwarz, 100)
    plan = Paarplan("erscheinen", (0.0, 0.0), ((800, 500), (912, 500)))
    assert punkt(bildpaar.einzelbild(schwarz, b, plan, 3.0, 8.0), (856, 500)) == pytest.approx(50, abs=1)


def test_eine_stelle_am_bildrand_geht(schwarz: np.ndarray) -> None:
    b = np.full_like(schwarz, 100)
    plan = Paarplan("erscheinen", (0.0, 0.0), ((0, 0), (BREITE - 1, HOEHE - 1)))
    bild = bildpaar.einzelbild(schwarz, b, plan, 3.0, 8.0)
    assert bild[0, 0, 0] == bild[-1, -1, 0] == 100 and bild[540, 960, 0] == 0


def test_vom_punkt_aus_kommt_das_nahe_vor_dem_fernen(schwarz: np.ndarray, balken: np.ndarray) -> None:
    plan = Paarplan("ausbreiten", (1.0,), ((960, 540),))
    bilder = [bildpaar.einzelbild(schwarz, balken, plan, t, 10.0) for t in (1.0, 3.0, 5.5, 7.5)]
    assert [punkt(bild, (960, 540)) for bild in bilder] == [0, 120, 120, 120]
    assert [punkt(bild, (1500, 540)) for bild in bilder] == [0, 0, 120, 120]
    assert [punkt(bild, (110, 540)) for bild in bilder] == [0, 0, 0, 120]          # nach AUSBREITEN_HOECHSTENS_S da
    assert max(bild.max() for bild in bilder) == 120                               # ohne Licht nichts heller


@pytest.mark.parametrize(("von", "frueh", "spaet"), [
    ("links", (300, 540), (1600, 540)), ("rechts", (1600, 540), (300, 540)),
    ("oben", (960, 150), (960, 900)), ("unten", (960, 900), (960, 150))])
def test_eine_front_laeuft_von_ihrer_seite_bis_zum_schluss(schwarz: np.ndarray, balken: np.ndarray, von: str,
                                                          frueh: tuple[int, int], spaet: tuple[int, int]) -> None:
    plan = Paarplan("ausbreiten", (1.0,), (), von=von)
    beginn, mitte, ende = (bildpaar.einzelbild(schwarz, balken, plan, t, 6.2) for t in (1.0, 3.0, 5.0))
    assert beginn.max() == 0
    assert (punkt(mitte, frueh), punkt(mitte, spaet)) == (120, 0)
    assert np.array_equal(ende, balken)                                 # genau bis dauer_s - SCHLUSS_S


def test_ausserhalb_der_reichweite_bleibt_a_bis_zur_zweiten_zeit(schwarz: np.ndarray, balken: np.ndarray) -> None:
    plan = Paarplan("ausbreiten", (0.5, 3.0), ((960, 540),), dann="unten", reichweite=bildpaar.REICHWEITE)
    weit = round(bildpaar.REICHWEITE * BREITE)
    vorher, halb, fertig = (bildpaar.einzelbild(schwarz, balken, plan, t, 8.2) for t in (3.0, 4.9, 7.0))
    assert punkt(vorher, (960 + weit - 70, 540)) == punkt(vorher, (960, 1000)) == 120
    assert vorher[:, :960 - weit].max() == vorher[:, 960 + weit + 1:].max() == 0
    assert punkt(halb, (150, 578)) > 30 > punkt(halb, (150, 502)) == 0  # die Front kommt von unten
    assert punkt(halb, (960, 100)) == 120                               # und nimmt nichts zurueck
    assert np.array_equal(fertig, balken)


def test_licht_ist_ein_puls_am_ursprung_und_dann_ein_ring(schwarz: np.ndarray, balken: np.ndarray) -> None:
    ohne = Paarplan("ausbreiten", (1.0,), ((960, 540),))
    mit = Paarplan("ausbreiten", (1.0,), ((960, 540),), licht=True)

    def heller(t: float) -> np.ndarray:
        dunkel, hell = (bildpaar.einzelbild(schwarz, balken, plan, t, 10.0).astype(int) for plan in (ohne, mit))
        return (hell - dunkel)[..., 0]

    assert heller(1.0).max() == 0 < heller(1.0 + 1 / bildbau.FPS).max() < 20                 # geht weich an
    puls = heller(1.4)
    assert puls[540, 960] > 40 and puls[540, 1300] == 0
    # Nach der halben Zeit auf halbem Weg; der geht bis zum fernsten Punkt der Maske, rund 880 weit, und den Rand
    ring = heller(1.0 + bildpaar.AUSBREITEN_HOECHSTENS_S / 2)
    stelle = 960 + int(ring[540, 960:].argmax())
    assert abs(stelle - 960 - (880 + bildpaar.AUSBREITEN_RAND) / 2) < 8
    assert ring[540, stelle] == pytest.approx(255 * bildpaar.RING_ANTEIL, abs=3)
    assert ring[540, 960] == 0 and ring[540, stelle + 120] == 0
    neben = np.ones((HOEHE, BREITE), dtype=bool)
    neben[480:600, 80:1840] = neben[40:1040, 900:1020] = False
    assert ring[neben].max() == 0                                       # der Ring bleibt auf der Bahn


def test_der_ring_hat_die_farbe_des_ursprungs_in_voller_helligkeit(schwarz: np.ndarray, balken: np.ndarray) -> None:
    orange = balken * np.array([1, 0.5, 0], dtype=np.float32)
    plan = Paarplan("ausbreiten", (1.0,), ((960, 540),), licht=True)
    bild = bildpaar.einzelbild(schwarz, orange, plan, 4.0, 10.0)[540, 1000:].astype(int)
    rot, gruen, blau = bild[bild[:, 0].argmax()]
    assert rot > 150 and abs(gruen - rot / 2) <= 1 and blau == 0


def test_der_ring_geht_weg_wenn_die_reichweite_erreicht_ist(schwarz: np.ndarray, balken: np.ndarray) -> None:
    plan = Paarplan("ausbreiten", (0.5, 9.0), ((960, 540),), dann="oben", licht=True, reichweite=0.36)
    lauf_ende = 0.5 + bildpaar.AUSBREITEN_HOECHSTENS_S
    da, weg = (bildpaar.einzelbild(schwarz, balken, plan, t, 14.0) for t in (lauf_ende, lauf_ende + bildpaar.PULS_S))
    assert da.max() > 125 and weg.max() == 120


@pytest.mark.parametrize("plan", [
    Paarplan("erscheinen", (0.0, 0.5, 1.0), tuple(ORTE)), Paarplan("ausbreiten", (0.3,), (ORTE[0],)),
    Paarplan("ausbreiten", (0.3,), (), von="rechts")], ids=["erscheinen", "punkt", "rechts"])
def test_neben_der_maske_gleicht_jedes_bild_a(grund: np.ndarray, plan: Paarplan) -> None:
    b = mit_scheiben(grund, ORTE, radius=40)
    neben = np.ones((HOEHE, BREITE), dtype=bool)
    for x, y in ORTE:                                                   # Scheibe, bei erscheinen auch das Leuchten
        neben[y - 160:y + 161, x - 160:x + 161] = False
    for t in (0.5, 1.4, 2.6, 3.3, 3.9):
        bild = bildpaar.einzelbild(grund, b, plan, t, 4.0)
        assert np.abs(bild.astype(int) - grund)[neben].max() <= 2


def test_zum_schluss_geht_alles_was_noch_fehlt_in_b_ueber(schwarz: np.ndarray, balken: np.ndarray) -> None:
    plan = Paarplan("erscheinen", (0.5,), ((960, 540),))
    ab = 8.0 - bildpaar.SCHLUSS_S
    vorher, halb, danach = (bildpaar.einzelbild(schwarz, balken, plan, t, 8.0) for t in
                            (ab, ab + bildpaar.SCHLUSS_EIN_S / 2, ab + bildpaar.SCHLUSS_EIN_S))
    assert (punkt(vorher, (200, 540)), punkt(halb, (200, 540))) == (0, 60)
    assert np.array_equal(danach, balken)


PLAENE = {
    "weniger Zeiten als Stellen": Paarplan("erscheinen", (0.5,), tuple(ORTE)),
    "mehr Zeiten als Stellen": Paarplan("erscheinen", (0.5, 1.0, 1.5, 2.0, 2.5), tuple(ORTE)),
    "keine Zeit": Paarplan("erscheinen", (), tuple(ORTE)),
    "Zeit null und gleiche Zeiten": Paarplan("erscheinen", (0.0, 0.0, 1.0), tuple(ORTE)),
    "Zeiten unter null": Paarplan("erscheinen", (-1.0, -0.5, 1.0), tuple(ORTE)),
    "Zeiten im Schluss und danach": Paarplan("erscheinen", (0.5, 2.9, 50.0), tuple(ORTE)),
    "punkt ab null mit Licht": Paarplan("ausbreiten", (0.0,), (ORTE[0],), licht=True),
    "punkt ohne Zeit": Paarplan("ausbreiten", (), (ORTE[0],), licht=True),
    "punkt im Schluss": Paarplan("ausbreiten", (2.9,), (ORTE[0],), licht=True),
    "zweite Zeit im Schluss": Paarplan("ausbreiten", (0.5, 2.9), (ORTE[0],), dann="oben", licht=True, reichweite=0.36),
    "zweite Zeit fehlt": Paarplan("ausbreiten", (0.5,), (ORTE[0],), dann="oben", licht=True, reichweite=0.36),
    "zwei gleiche Zeiten": Paarplan("ausbreiten", (0.0, 0.0), (ORTE[0],), dann="links", licht=True, reichweite=0.36),
    "seite ab null": Paarplan("ausbreiten", (0.0,), (), von="unten"),
    "seite im Schluss": Paarplan("ausbreiten", (50.0,), (), von="unten"),
}


@pytest.mark.parametrize("name", PLAENE)
@pytest.mark.parametrize("dauer_s", [0.1, 0.5, 1.2, 3.0])
def test_das_erste_bild_ist_immer_a_und_das_letzte_immer_b(grund: np.ndarray, name: str, dauer_s: float) -> None:
    b = np.rint(mit_scheiben(grund, ORTE, radius=40))
    b[900:950, 100:300] += 20                                           # ein Rest, der zu keiner Stelle gehoert
    erstes, letztes = (bildpaar.einzelbild(grund, b, PLAENE[name], t, dauer_s) for t in
                       (0.0, dauer_s - 1 / bildbau.FPS))
    assert np.array_equal(erstes, grund) and np.array_equal(letztes, b)


def test_eine_stelle_ohne_zeit_kommt_erst_mit_dem_schluss(grund: np.ndarray) -> None:
    b = mit_scheiben(grund, ORTE, radius=40)
    bild = bildpaar.einzelbild(grund, b, PLAENE["weniger Zeiten als Stellen"], 1.8, 3.0)
    assert punkt(bild, ORTE[0]) >= 250
    assert [punkt(bild, ort) for ort in ORTE[1:]] == [int(grund[y, x, 0]) for x, y in ORTE[1:]]


def test_bei_zwei_gleichen_zeiten_deckt_nur_die_front_auf(schwarz: np.ndarray, balken: np.ndarray) -> None:
    plan = Paarplan("ausbreiten", (1.0, 1.0), ((960, 540),), dann="links", licht=True, reichweite=0.36)
    nur_front = Paarplan("ausbreiten", (1.0,), (), von="links")
    assert np.array_equal(*(bildpaar.einzelbild(schwarz, balken, p, 2.0, 6.0) for p in (plan, nur_front)))


# --- Clip ----------------------------------------------------------------------------------------------------------


@pytest.fixture
def dateien(tmp_path: Path) -> tuple[Path, Path]:
    """Zwei deckende Bilder mit drei neuen Stellen."""
    a = grundbild(saat=1)
    pfade = tmp_path / "werkbank-weit.png", tmp_path / "werkbank-nah.png"
    for feld, pfad in zip((a, mit_scheiben(a, ORTE, radius=40)), pfade, strict=True):
        Image.fromarray(np.rint(feld).astype(np.uint8)).save(pfad, compress_level=1)
    return pfade


def gross(feld: np.ndarray, zoom: float) -> np.ndarray:
    """Die Mitte des Bilds, um ``zoom`` vergroessert."""
    rand_x, rand_y = (BREITE - BREITE / zoom) / 2, (HOEHE - HOEHE / zoom) / 2
    return np.asarray(Image.fromarray(feld.astype(np.uint8)).resize(
        (BREITE, HOEHE), Image.Resampling.LANCZOS, box=(rand_x, rand_y, BREITE - rand_x, HOEHE - rand_y)))


def test_rechnen_gibt_ein_einzelbild_nach_dem_anderen_an_ffmpeg(tmp_path: Path, dateien: tuple[Path, Path]) -> None:
    gerufen: list[list[str]] = []
    bilder: list[np.ndarray] = []

    def ffmpeg(args: list[str], eingabe: bytes | Iterable[bytes]) -> None:
        assert isinstance(eingabe, Iterator)                            # nie alle Bilder auf einmal
        gerufen.append(args)
        bilder.extend(np.frombuffer(stueck, np.uint8).reshape(HOEHE, BREITE, 3) for stueck in eingabe)

    a, b = map(bildpaar.laden, dateien)
    plan = Paarplan("erscheinen", (0.0,), (ORTE[0],))
    bildpaar.rechnen(*dateien, plan, 0.21, tmp_path / "z.mp4", ffmpeg=ffmpeg)
    [args] = gerufen
    assert args[0] == "ffmpeg" and args[-1] == str(tmp_path / "z.mp4")
    ein = args.index("-i")
    assert args[ein + 1] == "-" and {"rawvideo", "rgb24", "1920x1080"} <= set(args[:ein])
    ab = args.index(bildbau._AUSGABE[0], ein)
    assert args[ab:ab + len(bildbau._AUSGABE)] == bildbau._AUSGABE
    assert len(bilder) == 6
    assert np.array_equal(bilder[0], a) and np.array_equal(bilder[-1], gross(b, bildbau.ZOOM_ENDE))


def test_rechnen_laesst_bei_einem_fehler_keine_halbe_datei(tmp_path: Path, dateien: tuple[Path, Path]) -> None:
    ziel = tmp_path / "z.mp4"

    def ffmpeg(args: list[str], eingabe: bytes | Iterable[bytes]) -> None:
        ziel.write_bytes(b"halb")
        raise RenderFehler("Muster.")

    with pytest.raises(RenderFehler, match="Muster"):
        bildpaar.rechnen(*dateien, Paarplan("erscheinen", (0.0,), (ORTE[0],)), 2.0, ziel, ffmpeg=ffmpeg)
    assert not ziel.exists()


def test_rechnen_braucht_ein_erstes_und_ein_letztes_bild(tmp_path: Path, dateien: tuple[Path, Path]) -> None:
    with pytest.raises(LaufFehler, match="zu kurz"):
        bildpaar.rechnen(*dateien, Paarplan("erscheinen", (0.0,), (ORTE[0],)), 0.04, tmp_path / "z.mp4",
                         ffmpeg=lambda *_: None)


KIND = "import sys, pathlib; pathlib.Path(sys.argv[1]).write_bytes(sys.stdin.buffer.read())"


def test_der_strom_kommt_ganz_an(tmp_path: Path) -> None:
    ziel = tmp_path / "z"
    bauteile._ffmpeg_strom([sys.executable, "-c", KIND, str(ziel)], (bytes([nr]) * 500_000 for nr in range(3)))
    assert ziel.read_bytes() == b"\0" * 500_000 + b"\1" * 500_000 + b"\2" * 500_000
    bauteile._ffmpeg_strom([sys.executable, "-c", KIND, str(ziel)], b"Regal")
    assert ziel.read_bytes() == b"Regal"


@pytest.mark.parametrize("code", [0, 1])
def test_bricht_das_programm_ab_haengt_der_strom_nicht(code: int, caplog: pytest.LogCaptureFixture) -> None:
    gezogen = 0

    def ohne_ende() -> Iterator[bytes]:
        nonlocal gezogen
        while True:
            gezogen += 1
            yield bytes(6_000_000)

    with pytest.raises(RenderFehler, match="Bildpaar"):
        bauteile._ffmpeg_strom([sys.executable, "-c", f"raise SystemExit({code})"], ohne_ende())
    assert gezogen < 20
    assert f"Exit {code}" in caplog.text


def test_laesst_sich_das_programm_nicht_starten_steht_der_grund_im_protokoll(
        monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def starten(*_: Any, **__: Any) -> None:
        raise PermissionError("C:/geheim/pfad")

    monkeypatch.setattr(bauteile.subprocess, "Popen", starten)
    with pytest.raises(RenderFehler, match="Bildpaar"):
        bauteile._ffmpeg_strom([sys.executable], b"")
    assert "PermissionError" in caplog.text and "geheim" not in caplog.text


def test_der_strom_hat_ein_zeitlimit(caplog: pytest.LogCaptureFixture) -> None:
    beginn = time.monotonic()
    with pytest.raises(RenderFehler):
        bauteile._ffmpeg_strom([sys.executable, "-c", "import time; time.sleep(60)"], [bytes(6_000_000)] * 3, 1.0)
    assert time.monotonic() - beginn < 30
    assert "Zeitlimit" in caplog.text


def test_ein_fehler_beim_rechnen_beendet_das_programm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    kinder: list[subprocess.Popen[bytes]] = []
    echt = subprocess.Popen

    def starten(*args: Any, **angaben: Any) -> subprocess.Popen[bytes]:
        kind = echt(*args, **angaben)
        kinder.append(kind)
        return kind

    def kaputt() -> Iterator[bytes]:
        yield b"eins"
        raise OSError("kein Schreibfehler")

    monkeypatch.setattr(bauteile.subprocess, "Popen", starten)
    with pytest.raises(OSError, match="kein Schreibfehler"):
        bauteile._ffmpeg_strom([sys.executable, "-c", KIND, str(tmp_path / "z")], kaputt())
    assert kinder[0].stdin is not None and kinder[0].stdin.closed
    assert kinder[0].poll() is not None and not (tmp_path / "z").exists()
    assert not [faden for faden in threading.enumerate() if isinstance(faden, threading.Timer)]


def test_ohne_ffmpeg_kommt_ein_satz() -> None:
    with pytest.raises(RenderFehler, match="nicht gefunden"):
        bauteile._ffmpeg_strom(["gibt-es-nicht-werkbank"], b"")


@braucht_ffmpeg
def test_der_clip_beginnt_mit_a_und_endet_mit_b(tmp_path: Path, dateien: tuple[Path, Path]) -> None:
    ziel = tmp_path / "paar.mp4"
    bildpaar.rechnen(*dateien, Paarplan("erscheinen", (0.2, 0.4, 0.6), tuple(ORTE)), 2.0, ziel,
                     ffmpeg=bauteile._ffmpeg_strom)
    gemessen = video_rendern.pruefen(ziel)
    assert (gemessen["breite"], gemessen["hoehe"], gemessen["fps"], gemessen["ton"]) == (BREITE, HOEHE, 30, False)
    assert gemessen["dauer_s"] == pytest.approx(2.0, abs=0.1)
    lauf = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(ziel), "-vf", r"select=eq(n\,0)+eq(n\,59)",
                           "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=True,
                          capture_output=True, stdin=subprocess.DEVNULL)
    erstes, letztes = np.frombuffer(lauf.stdout, np.uint8).reshape(2, HOEHE, BREITE, 3).astype(np.float32)
    a, b = map(bildpaar.laden, dateien)
    assert np.abs(erstes - a).mean() < 3
    b_gross = gross(b, bildbau.ZOOM_ENDE).astype(np.float32)
    assert np.abs(letztes - b_gross).mean() < 3
    for x, y in ORTE:                                                   # die Scheiben stehen am Ende, nicht am Anfang
        mx, my = round(960 + (x - 960) * 1.05), round(540 + (y - 540) * 1.05)
        assert np.abs(letztes - b_gross)[my - 20:my + 20, mx - 20:mx + 20].mean() < 6


# --- Probe-Befehl --------------------------------------------------------------------------------------------------


@pytest.fixture
def probe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[list[str]]]:
    """Der Befehl ohne echtes ffmpeg; danach darf im Temp-Ordner nichts mehr liegen."""
    gerufen: list[list[str]] = []

    def ffmpeg(args: list[str], eingabe: bytes | Iterable[bytes]) -> None:
        next(iter(eingabe))
        gerufen.append(args)
        Path(args[-1]).write_bytes(b"clip")

    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    monkeypatch.setattr(bauteile, "_ffmpeg_strom", ffmpeg)
    yield gerufen
    assert list(temp.iterdir()) == []


@pytest.fixture
def plaene(monkeypatch: pytest.MonkeyPatch) -> list[Paarplan]:
    gerechnet: list[Paarplan] = []
    echt = bildpaar.rechnen

    def rechnen(a: Path, b: Path, plan: Paarplan, *rest: Any, **angaben: Any) -> None:
        gerechnet.append(plan)
        echt(a, b, plan, *rest, **angaben)

    monkeypatch.setattr(bildpaar, "rechnen", rechnen)
    return gerechnet


def aufruf(dateien: tuple[Path, Path], ziel: Path, *mehr: str, form: str = "erscheinen",
           zeiten: str = "0.2,0.4,0.6") -> list[str]:
    return [*map(str, dateien), str(ziel), "--form", form, "--zeiten", zeiten, "--dauer", "2", *mehr]


def test_probe_nennt_masse_und_stellen_und_schreibt_den_clip(
        tmp_path: Path, dateien: tuple[Path, Path], probe: list, plaene: list[Paarplan],
        capsys: pytest.CaptureFixture[str]) -> None:
    ziel = tmp_path / "z.mp4"
    assert bildpaar.main(aufruf(dateien, ziel, "--folge", "links")) == 0
    ausgabe = capsys.readouterr()
    assert ausgabe.err == "" and ziel.read_bytes() == b"clip"
    zeilen = ausgabe.out.splitlines()
    assert any("Inhalt" in zeile and "außerhalb" in zeile and "0,25" in zeile for zeile in zeilen)
    assert any(zeile.startswith("3 Stellen gefunden: ") and zeile.count(",") == 5 for zeile in zeilen)
    [plan] = plaene
    assert plan.zeiten == (0.2, 0.4, 0.6) and [x for x, _ in plan.orte] == sorted(x for x, _ in plan.orte)


@braucht_ffmpeg
def test_probe_schreibt_mit_echtem_ffmpeg_einen_clip(tmp_path: Path, dateien: tuple[Path, Path]) -> None:
    ziel = tmp_path / "z.mp4"
    args = aufruf(dateien, ziel, "--von", "punkt", "--licht", form="ausbreiten", zeiten="0")
    args[args.index("--dauer") + 1] = "0.5"
    assert bildpaar.main(args) == 0
    assert video_rendern.pruefen(ziel)["dauer_s"] == pytest.approx(0.5, abs=0.1)


def test_probe_schreibt_nichts_wenn_die_bilder_nicht_decken(
        tmp_path: Path, dateien: tuple[Path, Path], probe: list, capsys: pytest.CaptureFixture[str]) -> None:
    anderes, ziel = tmp_path / "regal.png", tmp_path / "z.mp4"
    Image.fromarray(grundbild(saat=2).astype(np.uint8)).save(anderes)
    for mehr in ((), ("--orte", "400,300;500,300;600,300")):            # auch eigene Orte helfen da nicht
        assert bildpaar.main(aufruf((dateien[0], anderes), ziel, *mehr)) == 1
        ausgabe = capsys.readouterr()
        assert "decken sich nicht" in ausgabe.err and "Inhalt" in ausgabe.out
    assert not ziel.exists() and probe == []


def test_probe_nennt_einen_zu_kleinen_unterschied(tmp_path: Path, dateien: tuple[Path, Path], probe: list,
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    assert bildpaar.main(aufruf((dateien[0], dateien[0]), tmp_path / "z.mp4")) == 1
    assert capsys.readouterr().err == "Die beiden Bilder unterscheiden sich kaum.\n" and probe == []


def test_probe_nimmt_weniger_zeiten_als_stellen(tmp_path: Path, dateien: tuple[Path, Path], probe: list,
                                                plaene: list[Paarplan]) -> None:
    assert bildpaar.main(aufruf(dateien, tmp_path / "z.mp4", "--stellen", "3", zeiten="0.2,0.4")) == 0
    assert len(plaene[0].orte) == 3 and plaene[0].zeiten == (0.2, 0.4)


def test_probe_nimmt_eigene_orte_ursprung_und_reichweite(tmp_path: Path, dateien: tuple[Path, Path], probe: list,
                                                         plaene: list[Paarplan]) -> None:
    orte = [f"--orte={ORTE[2][0]},{ORTE[2][1]};100,100"]
    assert bildpaar.main(aufruf(dateien, tmp_path / "1.mp4", *orte, zeiten="0.2,0.4")) == 0
    mehr = ["--ursprung", "960,500", "--dann", "unten", "--licht"]
    assert bildpaar.main(aufruf(dateien, tmp_path / "2.mp4", *mehr, form="ausbreiten", zeiten="0.2,0.4")) == 0
    mehr = ["--reichweite", "0.2"]
    assert bildpaar.main(aufruf(dateien, tmp_path / "3.mp4", *mehr, form="ausbreiten", zeiten="0.2")) == 0
    assert bildpaar.main(aufruf(dateien, tmp_path / "4.mp4", "--von", "oben", form="ausbreiten", zeiten="0.2")) == 0
    assert plaene[0] == Paarplan("erscheinen", (0.2, 0.4), (ORTE[2], (100, 100)))
    assert plaene[1] == Paarplan("ausbreiten", (0.2, 0.4), ((960, 500),), dann="unten", licht=True,
                                 reichweite=bildpaar.REICHWEITE)
    assert len(plaene[2].orte) == 1 and plaene[2].reichweite == 0.2
    assert plaene[3] == Paarplan("ausbreiten", (0.2,), (), von="oben")


def test_probe_ueberschreibt_keine_datei(tmp_path: Path, dateien: tuple[Path, Path], probe: list,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    ziel = tmp_path / "z.mp4"
    ziel.write_bytes(b"alt")
    assert bildpaar.main(aufruf(dateien, ziel)) == 1
    assert ziel.read_bytes() == b"alt" and "gibt es schon" in capsys.readouterr().err and probe == []


def test_probe_ueberschreibt_auch_keine_datei_die_waehrenddessen_entsteht(
        tmp_path: Path, dateien: tuple[Path, Path], probe: list, monkeypatch: pytest.MonkeyPatch) -> None:
    ziel = tmp_path / "z.mp4"
    echt = bauteile._ffmpeg_strom

    def ffmpeg(args: list[str], eingabe: Iterable[bytes]) -> None:
        echt(args, eingabe)
        ziel.write_bytes(b"fremd")

    monkeypatch.setattr(bauteile, "_ffmpeg_strom", ffmpeg)
    assert bildpaar.main(aufruf(dateien, ziel)) == 1
    assert ziel.read_bytes() == b"fremd"


def test_probe_meldet_ein_gescheitertes_ffmpeg(tmp_path: Path, dateien: tuple[Path, Path], probe: list,
                                               monkeypatch: pytest.MonkeyPatch,
                                               capsys: pytest.CaptureFixture[str]) -> None:
    def ffmpeg(*_: object) -> None:
        raise RenderFehler("Muster.")

    monkeypatch.setattr(bauteile, "_ffmpeg_strom", ffmpeg)
    assert bildpaar.main(aufruf(dateien, tmp_path / "z.mp4")) == 1
    assert capsys.readouterr().err == "Muster.\n" and not (tmp_path / "z.mp4").exists()


def test_probe_lehnt_bilder_und_ziele_ab_mit_denen_nichts_geht(
        tmp_path: Path, dateien: tuple[Path, Path], probe: list, capsys: pytest.CaptureFixture[str]) -> None:
    text, hoch = tmp_path / "text.png", tmp_path / "hoch.png"
    text.write_text("kein Bild", encoding="utf-8")
    Image.new("RGB", (1080, 1920)).save(hoch)
    a, b = dateien
    for paar, ziel, teil in (((tmp_path / "fehlt.png", b), "z.mp4", "Bild A"), ((a, tmp_path), "z.mp4", "Bild B"),
                             ((a, text), "z.mp4", "Bild B"), ((hoch, b), "z.mp4", "16:9"),
                             ((a, b), "fehlt/z.mp4", "Ordner"), ((a, b), "z.txt", ".mp4")):
        assert bildpaar.main(aufruf(paar, tmp_path / ziel)) == 1
        fehler = capsys.readouterr().err
        assert teil in fehler and len(fehler.splitlines()) == 1 and str(tmp_path) not in fehler
    assert probe == []


@pytest.mark.parametrize("args", [
    ["--form", "drehen", "--zeiten", "1", "--dauer", "8"],
    ["--form", "erscheinen", "--dauer", "8"],
    ["--form", "erscheinen", "--zeiten", "1,zwei", "--dauer", "8"],
    ["--form", "erscheinen", "--zeiten=-1", "--dauer", "8"],
    ["--form", "erscheinen", "--zeiten", "nan", "--dauer", "8"],
    ["--form", "erscheinen", "--zeiten", "1", "--dauer", "0"],
    ["--form", "erscheinen", "--zeiten", "1", "--dauer", "inf"],
    ["--form", "erscheinen", "--zeiten", "1", "--dauer", "8", "--stellen", "7"],
    ["--form", "erscheinen", "--zeiten", "1", "--dauer", "8", "--orte", "400"],
    ["--form", "erscheinen", "--zeiten", "1", "--dauer", "8", "--orte", "1920,300"],
    ["--form", "erscheinen", "--zeiten", "1", "--dauer", "8", "--orte", "400,300", "--stellen", "2"],
    ["--form", "erscheinen", "--zeiten", "1", "--dauer", "8", "--licht"],
    ["--form", "ausbreiten", "--zeiten", "1", "--dauer", "8", "--orte", "400,300"],
    ["--form", "ausbreiten", "--zeiten", "1", "--dauer", "8", "--reichweite", "0"],
    ["--form", "ausbreiten", "--zeiten", "1,2", "--dauer", "8", "--von", "links", "--dann", "unten"],
    ["--form", "ausbreiten", "--zeiten", "1", "--dauer", "8", "--von", "links", "--ursprung", "960,500"],
])
def test_probe_antwortet_auf_falsche_angaben_mit_einem_satz(tmp_path: Path, args: list[str],
                                                            capsys: pytest.CaptureFixture[str]) -> None:
    assert bildpaar.main(["a.png", "b.png", str(tmp_path / "z.mp4"), *args]) == 2
    ausgabe = capsys.readouterr()
    assert "Die Angaben stimmen nicht: " in ausgabe.err and "Traceback" not in ausgabe.err
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("args", "satz"), [
    (["ausbreiten", "--zeiten", "1", "--dann", "unten"], "--dann braucht zwei Zeiten."),
    (["erscheinen", "--zeiten", "1,2,3", "--stellen", "2"], "Es gibt mehr Zeiten als Stellen."),
    (["erscheinen", "--zeiten", "1,2", "--orte", "400,300"], "Es gibt mehr Zeiten als Stellen."),
    (["ausbreiten", "--zeiten", "1,2"], "Ohne --dann gibt es nur eine Zeit."),
    (["ausbreiten", "--zeiten", "1,2,3", "--dann", "unten"], "--dann braucht zwei Zeiten."),
    (["erscheinen", "--zeiten", "1,8"], "Jede Zeit liegt vor dem Ende, das --dauer nennt."),
    (["erscheinen", "--zeiten", "1", "--orte", "400,300", "--folge", "links"],
     "--folge gibt es nicht neben --orte, die Orte stehen schon in ihrer Folge."),
])
def test_probe_uebergeht_keine_angabe_still(tmp_path: Path, args: list[str], satz: str,
                                            capsys: pytest.CaptureFixture[str]) -> None:
    assert bildpaar.main(["a.png", "b.png", str(tmp_path / "z.mp4"), "--dauer", "8", "--form", *args]) == 2
    assert capsys.readouterr().err.splitlines()[-1] == f"Die Angaben stimmen nicht: {satz}"


def test_kein_werkzeug_eines_agenten_ruft_den_probe_befehl() -> None:
    namen = {werkzeug["name"] for rolle in server.ROLLEN for werkzeug in server.werkzeuge(rolle, "mcp")}
    assert namen and not [name for name in namen if "paar" in name or "probe" in name]
    regie = Path(bildpaar.__file__).resolve().parents[1]
    for datei in regie.rglob("*.py"):
        if datei.name != "bildpaar.py":
            text = datei.read_text(encoding="utf-8")
            assert "werkzeuge.bildpaar" not in text and "bildpaar.main" not in text, datei.name
