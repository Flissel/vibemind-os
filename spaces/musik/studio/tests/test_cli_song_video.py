"""Die Unterkommandos `songtext` und `song-messen`."""

from datetime import date
from pathlib import Path

import pytest

from djset import cli
from djset.bestand import Bestand
from djset.dsp.woerter import ErkennerFehlt
from tests.fixtures.make_audio import click_track

TEXT = "[verse]\nBlaue Wagen rollen\nGruene Tueren stehen offen"


@pytest.fixture
def bestand(tmp_path: Path) -> Bestand:
    bestand = Bestand(tmp_path / "daten")
    click_track(bestand.eingang / "lied.wav", bpm=120.0, bars=4)
    bestand.aufnehmen("lied.wav", "Lied", "suno-eigen", date(2027, 1, 2))
    return bestand


def _ruf(bestand: Bestand, *argumente: str) -> int:
    return cli.main([*argumente, "--daten", str(bestand.wurzel)])


def test_songtext_aus_einer_textdatei(bestand, tmp_path, capsys):
    datei = tmp_path / "text.txt"
    datei.write_text(TEXT, encoding="utf-8-sig")  # wie der Windows-Editor speichert
    assert _ruf(bestand, "songtext", "--song", "lied", "--text-datei", str(datei),
                "--sprache", "de") == 0
    eintrag = bestand.hole("lied")
    assert eintrag.songtext == TEXT and eintrag.sprache == "de"
    assert "2 Zeilen" in capsys.readouterr().out


def test_songtext_ohne_datei_sucht_den_tag(bestand, capsys):
    assert _ruf(bestand, "songtext", "--song", "lied") == 1
    assert "Tag" in capsys.readouterr().err


def test_songtext_mit_unlesbarer_datei(bestand, tmp_path, capsys):
    assert _ruf(bestand, "songtext", "--song", "lied", "--text-datei",
                str(tmp_path / "fehlt.txt")) == 1
    assert capsys.readouterr().err.startswith("Fehler:")


def test_song_messen_misst_schlaege_und_woerter(bestand, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_erkenner", lambda: lambda pfad, sprache: [
        (1.0, 1.4, "Blaue"), (1.5, 1.9, "Wagen"), (2.0, 2.4, "rollen")])
    bestand.songtext_nachtragen("lied", TEXT)
    assert _ruf(bestand, "song-messen", "--song", "lied", "--sprache", "de") == 0
    eintrag = bestand.hole("lied")
    assert eintrag.schlaege and len(eintrag.wortzeiten) == 3
    ausgabe = capsys.readouterr().out
    assert "1 von 2 Zeilen sicher" in ausgabe
    assert "ganzen Song" in ausgabe


def test_song_messen_ohne_erkenner_behaelt_die_schlaege(bestand, monkeypatch, capsys):
    def fehlt(pfad, sprache):
        raise ErkennerFehlt("faster-whisper ist nicht installiert")

    monkeypatch.setattr(cli, "_erkenner", lambda: fehlt)
    assert _ruf(bestand, "song-messen", "--song", "lied", "--sprache", "de") == 1
    # Der Laeufer zeigt die letzte Zeile von stderr als Grund des Auftrags.
    letzte = capsys.readouterr().err.strip().splitlines()[-1]
    assert letzte.startswith("Fehler:") and "nicht installiert" in letzte
    assert bestand.hole("lied").schlaege


def test_unbekannter_song_und_falscher_ordner(bestand, tmp_path, capsys):
    assert _ruf(bestand, "song-messen", "--song", "gibtsnicht", "--sprache", "de") == 1
    falsch = tmp_path / "falsch"
    for befehl in ("song-messen", "songtext"):
        assert cli.main([befehl, "--song", "lied", "--daten", str(falsch)]) == 1
    assert not falsch.exists()
    assert "Fehler:" in capsys.readouterr().err
