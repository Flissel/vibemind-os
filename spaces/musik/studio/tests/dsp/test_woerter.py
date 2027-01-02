"""Der Standard-Erkenner gegen ein Ersatzpaket: kein Modell, kein Netz."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from djset.dsp.woerter import ErkennerFehlt, WhisperErkenner


class FakePaket:
    """Steht fuer das Modul faster_whisper und schreibt die Aufrufe mit."""

    def __init__(self, ordner: Path, abschnitte: list) -> None:
        self.ordner = ordner
        self.abschnitte = abschnitte
        self.geladen: list[tuple] = []
        self.erkannt: list[tuple] = []

    def download_model(self, name: str, local_files_only: bool) -> str:
        assert local_files_only is True, "der Dienst darf nichts herunterladen"
        return str(self.ordner)

    def WhisperModel(self, ordner: str, **angaben):  # noqa: N802 - Name des Pakets
        self.geladen.append((ordner, angaben))

        def transcribe(pfad: str, **optionen):
            self.erkannt.append((pfad, optionen))
            return iter(self.abschnitte), None

        return SimpleNamespace(transcribe=transcribe)


def _wort(ab: float, bis: float, text: str) -> SimpleNamespace:
    return SimpleNamespace(start=ab, end=bis, word=text)


@pytest.fixture
def paket(tmp_path, monkeypatch) -> FakePaket:
    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    fake = FakePaket(
        tmp_path,
        [
            SimpleNamespace(words=[_wort(1.004, 1.5, " Blaue"), _wort(1.5, 2.0, " Wagen")]),
            SimpleNamespace(words=None),
        ],
    )
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    return fake


def test_liefert_woerter_mit_zeiten_und_reicht_die_sprache_durch(paket, tmp_path):
    erkenner = WhisperErkenner()
    assert paket.geladen == []  # erst beim Aufruf

    woerter = erkenner(tmp_path / "s.wav", "de")

    assert woerter == [(1.004, 1.5, "Blaue"), (1.5, 2.0, "Wagen")]
    pfad, optionen = paket.erkannt[0]
    assert pfad == str(tmp_path / "s.wav")
    assert optionen["language"] == "de" and optionen["word_timestamps"] is True
    erkenner(tmp_path / "s.wav", "de")
    assert len(paket.geladen) == 1  # das Modell bleibt geladen


def test_fehlendes_paket_nennt_den_installationsweg(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)  # import scheitert
    with pytest.raises(ErkennerFehlt, match=r"pip install .*faster-whisper"):
        WhisperErkenner()(tmp_path / "s.wav", "en")


def test_fehlendes_modell_wird_gemeldet_nicht_geladen(paket, tmp_path):
    (tmp_path / "tokenizer.json").unlink()
    with pytest.raises(ErkennerFehlt, match="small"):
        WhisperErkenner()(tmp_path / "s.wav", "en")
    assert paket.geladen == []
