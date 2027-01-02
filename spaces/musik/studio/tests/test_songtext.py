"""Songtext: Tag lesen, Zeilen bilden, Zeilen den gemessenen Woertern zuordnen.

Alle Texte und Wortlisten sind erfunden; der Ton ist ein Clicktrack.
"""

import subprocess
from pathlib import Path

import pytest

from djset import songtext
from djset.render.stretch import RenderToolMissing, ffmpeg_path
from djset.songtext import (
    Wortzeit,
    text_aus_datei,
    textzeilen_bilden,
    zeilen_zuordnen,
)
from tests.fixtures.make_audio import click_track


def _woerter(text: str, ab: float = 0.0, schritt: float = 0.5) -> list[Wortzeit]:
    """Jedes Wort dauert 0.4 s, alle `schritt` Sekunden eines."""
    return [
        Wortzeit(ab=ab + i * schritt, bis=ab + i * schritt + 0.4, wort=wort)
        for i, wort in enumerate(text.split())
    ]


# ---------------------------------------------------------------- Zeilen


def test_abschnittsmarken_und_leerzeilen_sind_keine_textzeilen():
    roh = "[verse]\nErste Zeile\n\n  [Chorus]  \nZweite Zeile\n[Outro: leise]\n"
    assert textzeilen_bilden(roh) == ["Erste Zeile", "Zweite Zeile"]


def test_marke_am_zeilenanfang_laesst_den_text_stehen():
    assert textzeilen_bilden("[Chorus] Komm mit mir\r\n[00:12.50]Bleib hier") == [
        "Komm mit mir",
        "Bleib hier",
    ]


def test_lange_zeile_wird_am_mittleren_komma_geteilt():
    zeile = "Der Regen faellt, die Lichter gehen aus, und niemand ist zu Haus"
    assert textzeilen_bilden(zeile) == [
        "Der Regen faellt, die Lichter gehen aus,",
        "Und niemand ist zu Haus",
    ]


def test_lange_zeile_ohne_komma_bleibt_ganz():
    zeile = "Eine sehr lange Zeile ganz ohne jedes Komma mitten im Satz"
    assert textzeilen_bilden(zeile) == [zeile]


def test_anfuehrung_und_gedankenstrich_werden_vereinheitlicht():
    assert textzeilen_bilden("It\u2019s late\u2014so late \u2014") == ["It's late, so late,"]


def test_nur_marken_ergibt_keine_zeilen():
    assert textzeilen_bilden("[Instrumental]\n\n[Ende]") == []


# ---------------------------------------------------------------- Zuordnung


def test_zeilen_bekommen_anfang_und_ende_ihrer_woerter():
    gehoert = _woerter("blaue Wagen rollen leise", ab=10.0) + _woerter(
        "gruene Tueren stehen offen", ab=20.0
    )
    erste, zweite = zeilen_zuordnen(
        ["Blaue Wagen rollen leise,", "Gruene Tueren stehen offen!"], gehoert
    )
    assert (erste.ab, erste.bis) == (10.0, 11.9)
    assert (zweite.ab, zweite.bis) == (20.0, 21.9)
    assert (erste.woerter, erste.treffer, erste.sicher) == (4, 4, True)


def test_umlaute_apostroph_und_bindestrich_zaehlen_als_treffer():
    gehoert = _woerter("Über it's la-la STRASSE")
    (zeile,) = zeilen_zuordnen(["über its la la Straße"], gehoert)
    assert (zeile.woerter, zeile.treffer) == (5, 5)


def test_falsch_gehoertes_wort_senkt_nur_die_guete():
    (zeile,) = zeilen_zuordnen(
        ["Blaue Wagen rollen leise"], _woerter("blaue Waagen rollen leise")
    )
    assert (zeile.treffer, zeile.woerter, zeile.sicher) == (3, 4, True)
    assert (zeile.ab, zeile.bis) == (0.0, 1.9)


def test_zu_wenig_treffer_ist_unsicher_und_bekommt_keine_zeit():
    (zeile,) = zeilen_zuordnen(
        ["Blaue Wagen rollen leise"], _woerter("ganz andere rollen hier")
    )
    assert (zeile.treffer, zeile.sicher) == (1, False)
    assert zeile.ab is None and zeile.bis is None


def test_nicht_gehoerte_zeile_verschiebt_die_anderen_nicht():
    gehoert = _woerter("eins zwei drei", ab=1.0) + _woerter("sieben acht neun", ab=30.0)
    zeilen = zeilen_zuordnen(
        ["Eins zwei drei", "Vier fuenf sechs", "Sieben acht neun"], gehoert
    )
    assert [z.sicher for z in zeilen] == [True, False, True]
    assert zeilen[2].ab == 30.0


def test_wiederholter_refrain_bekommt_zwei_verschiedene_zeiten():
    gehoert = _woerter("komm mit mir", ab=5.0) + _woerter("komm mit mir", ab=50.0)
    zeilen = zeilen_zuordnen(["Komm mit mir", "Komm mit mir"], gehoert)
    assert [z.ab for z in zeilen] == [5.0, 50.0]


def test_ein_weit_entfernter_zufallstreffer_dehnt_die_zeile_nicht():
    """"und" faellt schon 30 s vorher; die Zeile beginnt trotzdem erst bei 40 s."""
    gehoert = _woerter("und", ab=10.0) + _woerter("blaue Wagen rollen", ab=40.0)
    (zeile,) = zeilen_zuordnen(["Und blaue Wagen rollen"], gehoert)
    assert (zeile.ab, zeile.treffer, zeile.woerter) == (40.0, 3, 4)


def test_ohne_gehoerte_woerter_ist_jede_zeile_unsicher():
    (zeile,) = zeilen_zuordnen(["Blaue Wagen"], [])
    assert (zeile.treffer, zeile.woerter, zeile.sicher, zeile.ab) == (0, 2, False, None)


# ---------------------------------------------------------------- Tag


def _mp3(tmp_path: Path, *metadaten: str) -> Path:
    quelle = click_track(tmp_path / "quelle.wav", bpm=120.0, bars=1)
    ziel = tmp_path / "lied.mp3"
    befehl = [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(quelle)]
    for eintrag in metadaten:
        befehl += ["-metadata", eintrag]
    subprocess.run([*befehl, str(ziel)], check=True)
    return ziel


def test_text_aus_dem_tag_mit_umlaut_und_zeilenumbruch(tmp_path):
    datei = _mp3(tmp_path, "title=Probe", "lyrics-eng=[verse]\nGr\u00fcne T\u00fcren\nstehen offen")
    text = text_aus_datei(datei)
    assert text is not None
    assert textzeilen_bilden(text) == ["Gr\u00fcne T\u00fcren", "Stehen offen"]


def test_datei_ohne_tag_oder_ohne_ton_hat_keinen_text(tmp_path):
    assert text_aus_datei(_mp3(tmp_path, "title=Probe")) is None
    kaputt = tmp_path / "kaputt.mp3"
    kaputt.write_text("kein ton", encoding="utf-8")
    assert text_aus_datei(kaputt) is None


def test_fehlendes_ffprobe_ist_kein_abbruch(tmp_path, monkeypatch):
    def fehlt() -> str:
        raise RenderToolMissing("ffprobe fehlt")

    monkeypatch.setattr(songtext, "ffprobe_path", fehlt)
    assert text_aus_datei(tmp_path / "egal.mp3") is None


def test_wortzeit_mit_ende_vor_anfang_ist_ungueltig():
    with pytest.raises(ValueError):
        Wortzeit(ab=2.0, bis=1.0, wort="x")
