"""Misst, wann welches Wort gesungen wird (Wortzeiten fuer Musikvideos).

faster-whisper laeuft auf der CPU, wie Demucs in dsp/trennen.py. Es ist ein
optionales Extra (`pip install -e .[woerter]`) und wird erst beim ersten Aufruf
geladen. Das Modell muss schon auf dem Rechner liegen: aus einem Auftrag heraus
wird nichts heruntergeladen, die Meldung nennt den Weg.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

MODELL = "small"

INSTALLATION = 'pip install "faster-whisper>=1.2,<2"'
MODELL_HOLEN = (
    f"python -c \"import faster_whisper; faster_whisper.download_model('{MODELL}')\""
)

# (Tondatei, Sprache wie "de" oder "en") -> (ab, bis, Wort) in Sekunden
Erkenner = Callable[[Path, str], list[tuple[float, float, str]]]


class ErkennerFehlt(RuntimeError):
    """Paket oder Modell liegt nicht bereit - eine Frage der Umgebung."""


class WhisperErkenner:
    """Der echte Erkenner. Laedt das Modell beim ersten Aufruf und behaelt es."""

    def __init__(self) -> None:
        self._modell: Any = None

    def _laden(self) -> Any:
        if self._modell is None:
            try:
                import faster_whisper
            except ImportError as fehler:
                raise ErkennerFehlt(
                    f"faster-whisper ist nicht installiert. In der Studio-Umgebung: "
                    f"{INSTALLATION}"
                ) from fehler
            try:
                ordner = faster_whisper.download_model(MODELL, local_files_only=True)
                # Fehlt diese Datei, holte WhisperModel sie sonst aus dem Netz.
                if not (Path(ordner) / "tokenizer.json").is_file():
                    raise FileNotFoundError("tokenizer.json")
                self._modell = faster_whisper.WhisperModel(
                    ordner, device="cpu", compute_type="int8"
                )
            except Exception as fehler:  # noqa: BLE001 - jede Ladestoerung endet gleich
                raise ErkennerFehlt(
                    f"das Modell {MODELL} laesst sich nicht laden "
                    f"({type(fehler).__name__}). Einmal holen: {MODELL_HOLEN}"
                ) from fehler
        return self._modell

    def __call__(self, pfad: Path, sprache: str) -> list[tuple[float, float, str]]:
        # Ohne VAD: der Sprachfilter haelt Gesang leicht fuer Musik. Ohne
        # Vorwissen aus dem letzten Abschnitt: sonst wiederholt das Modell bei
        # Refrains denselben Satz weiter.
        abschnitte, _ = self._laden().transcribe(
            str(pfad),
            language=sprache,
            beam_size=5,
            word_timestamps=True,
            vad_filter=False,
            condition_on_previous_text=False,
        )
        return [
            (float(wort.start), float(wort.end), wort.word.strip())
            for abschnitt in abschnitte
            for wort in abschnitt.words or []
        ]
