"""Figuren mit Klappmund: freistellen, aufklappen, setzen, Ersatz. Alle Bilder malt der Test selbst."""
import json

import numpy as np
import pytest
from PIL import Image

from spaces.marketing.workers import songfiguren
from spaces.marketing.workers.songfiguren import FigurFehler
from spaces.marketing.workers.tests.song_hilfen import AUFTRAG, figur_malen, figuren_ordner


@pytest.mark.parametrize("grund, farbe, name", [((0, 220, 0), (190, 110, 60), "gruen"), ((0, 0, 230), (60, 190, 80), "blau")])
def test_freistellen_nimmt_nur_den_hintergrund(grund, farbe, name):
    bild = Image.new("RGB", (60, 60), grund)
    bild.paste(farbe, (20, 20, 40, 40))
    frei = songfiguren.freistellen(bild, name)
    assert frei.getpixel((3, 3))[3] == 0 and frei.getpixel((30, 30))[3] == 255
    assert frei.getpixel((30, 30))[0] == farbe[0]


def test_gruene_figur_vor_blau_bleibt_gruen():
    bild = Image.new("RGB", (40, 40), (0, 0, 230))
    bild.paste((40, 200, 60), (10, 10, 30, 30))
    assert songfiguren.freistellen(bild, "blau").getpixel((20, 20)) == (40, 200, 60, 255)


def test_mund_klappt_auf_und_der_kopf_wandert_hoch(tmp_path):
    figur_malen(tmp_path, "igel")
    k = songfiguren.figur_laden(tmp_path, "igel")
    zu, null = k.zeichnen(0.0)
    offen, px = k.zeichnen(1.0)
    assert null == 0 and px == k.hoechstens == round(0.07 * 240) and offen.height == zu.height + px
    assert zu.getpixel((200, 245))[:3] == (20, 10, 10)                       # geschlossen: der gemalte Mund
    assert offen.getpixel((200, 245 + px))[:3] == (190, 110, 60)             # offen: er ist mit Haut ueberdeckt
    hoehle = [offen.getpixel((165, y)) for y in range(k.schnitt, k.schnitt + px)]
    assert songfiguren.MUNDHOEHLE in hoehle
    kopf = np.asarray(zu)[:k.schnitt]
    assert np.array_equal(kopf[kopf[..., 3] > 0], np.asarray(offen)[:k.schnitt][kopf[..., 3] > 0])


def test_setzen_stellt_fuesse_und_mundlinie_auf_den_punkt(tmp_path):
    figur_malen(tmp_path, "igel")
    k = songfiguren.figur_laden(tmp_path, "igel")
    for auf in (0.0, 1.0):
        bild = Image.new("RGB", (800, 1200), (255, 255, 255))
        k.setzen(bild, 240, fuss=(400, 1000), auf=auf)
        zeilen = np.where((np.asarray(bild) < 250).any(axis=(1, 2)))[0]
        assert abs(int(zeilen.max()) - 1000) <= 2                              # die Fuesse bleiben stehen
    gross = Image.new("RGB", (800, 1200), (255, 255, 255))
    k.setzen(gross, 480, mund=(400, 600))
    spalten = np.where((np.asarray(gross) < 250).any(axis=(0, 2)))[0]
    assert abs((int(spalten.max()) - int(spalten.min())) - 480) <= 6          # Kopfbreite wie bestellt


def test_mass_und_haut_wirken(tmp_path):
    figur_malen(tmp_path, "igel", mass=1.5, haut=[200, 500])
    k = songfiguren.figur_laden(tmp_path, "igel")
    assert k.mass == 1.5 and k.haut == (90, 90, 110, 255)


@pytest.mark.parametrize("aenderung", [
    {"mund": None}, {"mund": [1, 2, 3]}, {"mund": [240, 240, 160, 250]}, {"mund": [160, 240, 240, 900]}, {"mund": [160, 4, 240, 20]},
    {"kopf": [320, 80]}, {"kopf": [80, 999]}, {"freistellen": "rot"}, {"mass": 9}, {"mass": "1"}, {"haut": [999, 1]}])
def test_kaputte_angaben(tmp_path, aenderung):
    figur_malen(tmp_path, "igel", **aenderung)
    with pytest.raises(FigurFehler):
        songfiguren.figur_laden(tmp_path, "igel")


def test_buehne_vollstaendig_ohne_hinweise(tmp_path):
    b = songfiguren.buehne_laden(AUFTRAG, figuren_ordner(tmp_path))
    assert b.hinweise == [] and set(b.figuren) == {"igel", "ente", "frosch"}
    assert b.ort.size == (1166, 2074) and b.ort.getpixel((500, 900)) == (70, 60, 130)


def test_fehlendes_wird_ersetzt_und_genannt(tmp_path):
    ordner = figuren_ordner(tmp_path)
    (ordner / "figuren" / "ente.png").unlink()
    (ordner / "figuren" / "frosch.json").write_text("{", encoding="utf-8")
    (ordner / "orte" / "platz.png").write_bytes(b"kein Bild")
    b = songfiguren.buehne_laden(AUFTRAG, ordner)
    assert len(b.hinweise) == 3 and set(b.figuren) == {"igel", "ente", "frosch"}
    assert '"ente"' in b.hinweise[0] and '"frosch"' in b.hinweise[1] and '"platz"' in b.hinweise[2]
    assert str(tmp_path) not in json.dumps(b.hinweise)


@pytest.mark.parametrize("fehlt", [True, False])
def test_ohne_ordner_ein_hinweis_und_verschiedene_ersatzfiguren(tmp_path, fehlt):
    b = songfiguren.buehne_laden(AUFTRAG, tmp_path / "gibtsnicht" if fehlt else None)
    assert len(b.hinweise) == 1 and "nicht eingerichtet" in b.hinweise[0]
    bilder = {k.zeichnen(0.0)[0].tobytes() for k in b.figuren.values()}
    assert len(bilder) == 3 and all(k.zeichnen(1.0)[1] == k.hoechstens > 0 for k in b.figuren.values())


def test_ordner_aus_umgebung(monkeypatch, tmp_path):
    monkeypatch.delenv(songfiguren.ORDNER_ENV, raising=False)
    assert songfiguren.ordner_aus_umgebung() is None
    monkeypatch.setenv(songfiguren.ORDNER_ENV, str(tmp_path))
    assert songfiguren.ordner_aus_umgebung() == tmp_path
