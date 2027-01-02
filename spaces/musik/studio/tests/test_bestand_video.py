"""Bestand: Songtext, Wortzeiten und Schlaege (Grundlage fuer Musikvideos)."""

import json
import subprocess
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from djset.bestand import Bestand, BestandFehler
from djset.render.stretch import ffmpeg_path
from tests.fixtures.make_audio import click_track
from tests.fixtures.trenner import HalbTrenner

HEUTE = date(2027, 1, 2)
TEXT = "[verse]\nBlaue Wagen rollen\nGruene Tueren stehen offen\n"

NEUE_FELDER = {
    "songtext", "textzeilen", "wortzeiten", "wortzeiten_quelle", "schlaege", "sprache"
}


class FakeErkenner:
    """Hoert die erste Zeile ganz, von der zweiten nur ein Wort."""

    def __init__(self, woerter=None) -> None:
        self.aufrufe: list[tuple[Path, str]] = []
        self.woerter = woerter if woerter is not None else [
            (0.0, 0.5, "\U0001f3b5"),
            (1.0001, 1.4, "Blaue"),
            (1.5, 1.9, "Wagen"),
            (2.0, 2.4, "rollen"),
            (6.0, 6.3, "stehen"),
        ]

    def __call__(self, pfad: Path, sprache: str):
        self.aufrufe.append((pfad, sprache))
        return self.woerter


@pytest.fixture
def bestand(tmp_path: Path) -> Bestand:
    return Bestand(tmp_path / "bestand")


@pytest.fixture
def lied(bestand: Bestand) -> str:
    click_track(bestand.eingang / "lied.wav", bpm=120.0, bars=4)
    return bestand.aufnehmen("lied.wav", "Lied", "suno-eigen", HEUTE).id


def _mp3_mit_text(bestand: Bestand, name: str, text: str) -> None:
    quelle = click_track(bestand.wurzel / "quelle.wav", bpm=120.0, bars=4)
    subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(quelle),
         "-metadata", f"lyrics-eng={text}", str(bestand.eingang / name)],
        check=True,
    )


# ---------------------------------------------------------------- alte Eintraege


def test_alter_eintrag_laedt_und_wird_unveraendert_zurueckgeschrieben(bestand, lied):
    pfad = bestand.songs / "lied.json"
    alt = pfad.read_text(encoding="utf-8")
    assert not NEUE_FELDER & set(json.loads(alt))
    bestand._schreibe(bestand.hole("lied"))
    assert pfad.read_text(encoding="utf-8") == alt

    bestand.trennen("lied", HalbTrenner())

    neu = json.loads(pfad.read_text(encoding="utf-8"))
    assert neu.pop("stimmen") is not None
    erwartet = json.loads(alt)
    erwartet.pop("stimmen")
    assert neu == erwartet
    assert bestand.hole("lied").schlaege is None


# ---------------------------------------------------------------- Songtext


def test_aufnehmen_liest_den_songtext_aus_dem_tag(bestand):
    _mp3_mit_text(bestand, "lied.mp3", TEXT.strip())
    bestand.aufnehmen("lied.mp3", "Lied", "suno-eigen", HEUTE)
    eintrag = bestand.hole("lied")
    assert eintrag.songtext is not None and "[verse]" in eintrag.songtext
    assert [z.text for z in eintrag.textzeilen] == [
        "Blaue Wagen rollen", "Gruene Tueren stehen offen"
    ]
    assert not any(z.sicher for z in eintrag.textzeilen)


def test_tag_nur_mit_marken_ist_kein_songtext(bestand):
    _mp3_mit_text(bestand, "lied.mp3", "[Instrumental]")
    assert bestand.aufnehmen("lied.mp3", "Lied", "suno-eigen", HEUTE).songtext is None


def test_songtext_nachtragen(bestand, lied):
    eintrag = bestand.songtext_nachtragen("lied", TEXT, sprache="de")
    assert eintrag == bestand.hole("lied")
    assert (eintrag.songtext, eintrag.sprache) == (TEXT, "de")
    assert len(eintrag.textzeilen) == 2


@pytest.mark.parametrize("text", ["", "  \n", "[verse]\n[Ende]", "wort " * 5000])
def test_songtext_nachtragen_lehnt_leeres_und_uebergrosses_ab(bestand, lied, text):
    with pytest.raises(BestandFehler):
        bestand.songtext_nachtragen("lied", text)
    assert bestand.hole("lied").songtext is None


def test_songtext_nachtragen_aus_der_eingangsdatei(bestand):
    """Songs von vor dem Textfeld: die Eingangsdatei liegt noch da, gefunden
    wird sie an der Pruefsumme, nicht am Namen."""
    _mp3_mit_text(bestand, "lied.mp3", TEXT.strip())
    bestand.aufnehmen("lied.mp3", "Lied", "suno-eigen", HEUTE)
    pfad = bestand.songs / "lied.json"
    daten = {k: v for k, v in json.loads(pfad.read_text("utf-8")).items() if k not in NEUE_FELDER}
    pfad.write_text(json.dumps(daten), encoding="utf-8")
    (bestand.eingang / "lied.mp3").rename(bestand.eingang / "anders.mp3")
    _mp3_mit_text(bestand, "fremd.mp3", "Ganz anderer Text")

    eintrag = bestand.songtext_nachtragen("lied")

    assert eintrag.textzeilen[0].text == "Blaue Wagen rollen"


def test_nachtragen_ohne_text_und_ohne_tag_ist_ein_fehler(bestand, lied):
    with pytest.raises(BestandFehler, match="Tag"):
        bestand.songtext_nachtragen("lied")
    (bestand.eingang / "lied.wav").unlink()
    with pytest.raises(BestandFehler, match="Eingang"):
        bestand.songtext_nachtragen("lied")


# ---------------------------------------------------------------- Wortzeiten


def test_woerter_messen_am_ganzen_song_ohne_stimme(bestand, lied):
    bestand.songtext_nachtragen("lied", TEXT)
    erkenner = FakeErkenner()

    eintrag = bestand.woerter_messen("lied", erkenner, sprache="de")

    assert erkenner.aufrufe == [(bestand.pfad("lied"), "de")]
    assert eintrag == bestand.hole("lied")
    assert (eintrag.sprache, eintrag.wortzeiten_quelle) == ("de", "song")
    # Das Notensymbol ist kein Wort: der Mund bliebe sonst darauf offen.
    assert [w.wort for w in eintrag.wortzeiten] == ["Blaue", "Wagen", "rollen", "stehen"]
    erste, zweite = eintrag.textzeilen
    assert (erste.ab, erste.bis, erste.sicher) == (1.0, 2.4, True)
    assert (zweite.ab, zweite.treffer, zweite.sicher) == (None, 1, False)


def test_woerter_messen_nimmt_die_getrennte_stimme(bestand, lied):
    bestand.trennen("lied", HalbTrenner())
    erkenner = FakeErkenner()
    eintrag = bestand.woerter_messen("lied", erkenner, sprache="en")
    assert erkenner.aufrufe == [(bestand.songs / "lied.stimme.wav", "en")]
    assert eintrag.wortzeiten_quelle == "stimme"
    assert eintrag.textzeilen is None  # noch kein Songtext


def test_text_nach_dem_messen_wird_sofort_zugeordnet(bestand, lied):
    bestand.woerter_messen("lied", FakeErkenner(), sprache="de")
    assert bestand.songtext_nachtragen("lied", TEXT).textzeilen[0].ab == 1.0


def test_andere_sprache_verwirft_die_alten_wortzeiten(bestand, lied):
    bestand.woerter_messen("lied", FakeErkenner(), sprache="en")
    eintrag = bestand.songtext_nachtragen("lied", TEXT, sprache="de")
    assert eintrag.sprache == "de"
    assert eintrag.wortzeiten is None and eintrag.wortzeiten_quelle is None


def test_sprache_kommt_sonst_aus_dem_eintrag_oder_fehlt(bestand, lied):
    erkenner = FakeErkenner()
    with pytest.raises(BestandFehler, match="Sprache"):
        bestand.woerter_messen("lied", erkenner)
    with pytest.raises(BestandFehler, match="Sprache"):
        bestand.woerter_messen("lied", erkenner, sprache="Deutsch")
    assert erkenner.aufrufe == []
    bestand.songtext_nachtragen("lied", TEXT, sprache="de")
    bestand.woerter_messen("lied", erkenner)
    assert erkenner.aufrufe[0][1] == "de"


def test_unbrauchbare_zeiten_des_erkenners_fallen_weg(bestand, lied):
    erkenner = FakeErkenner([(3.0, 3.2, "spaet"), (2.0, 1.0, "verkehrt"),
                             (float("nan"), 1.0, "nan"), (1.0, 1.2, "frueh")])
    eintrag = bestand.woerter_messen("lied", erkenner, sprache="de")
    assert [w.wort for w in eintrag.wortzeiten] == ["frueh", "spaet"]


def test_gescheiterter_erkenner_laesst_den_eintrag_stehen(bestand, lied):
    vorher = (bestand.songs / "lied.json").read_bytes()

    def kaputt(pfad, sprache):
        raise RuntimeError("Modell umgefallen")

    with pytest.raises(BestandFehler, match="Modell umgefallen"):
        bestand.woerter_messen("lied", kaputt, sprache="de")
    assert (bestand.songs / "lied.json").read_bytes() == vorher


def test_text_waehrend_der_messung_geht_nicht_verloren(bestand, lied):
    """Messen dauert Minuten; was in der Zeit eingetragen wird, bleibt."""
    fake = FakeErkenner()

    def erkenner(pfad, sprache):
        bestand.songtext_nachtragen("lied", TEXT)
        return fake(pfad, sprache)

    eintrag = bestand.woerter_messen("lied", erkenner, sprache="de")
    assert eintrag.songtext == TEXT and eintrag.textzeilen[0].sicher


def test_text_waehrend_des_trennens_geht_nicht_verloren(bestand, lied):
    class Trenner(HalbTrenner):
        def trennen(self, quelle, stimme, begleitung):
            bestand.songtext_nachtragen("lied", TEXT)
            super().trennen(quelle, stimme, begleitung)

    eintrag = bestand.trennen("lied", Trenner())
    assert eintrag.songtext == TEXT and eintrag.stimmen is not None
    assert bestand.hole("lied") == eintrag


# ---------------------------------------------------------------- Schlaege


def test_schlaege_liegen_auf_den_klicks(bestand, lied):
    eintrag = bestand.schlaege_messen("lied")
    assert bestand.hole("lied").schlaege == eintrag.schlaege
    schlaege = np.array(eintrag.schlaege)
    assert len(schlaege) >= 14  # 16 Klicks im Abstand von 0.5 s
    assert np.abs(schlaege - np.round(schlaege / 0.5) * 0.5).max() < 0.06
    assert np.allclose(np.diff(schlaege), 0.5, atol=0.05)
    assert eintrag.messung is None
