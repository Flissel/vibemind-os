"""Erkenner des Sprachdienstes: aus Ton wird ein Satz, nur auf diesem Rechner.

``Erkenner`` ist die Schnittstelle, ``WhisperErkenner`` die Umsetzung mit faster-whisper auf der CPU.
Modell und Paket müssen schon da sein, es wird nichts nachgeladen. Der erkannte Satz steht nie im Log.
``unsinn`` sortiert aus, was solche Modelle bei Stille oder Rauschen erfinden.
"""
from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Protocol

from .einstellungen import MODELLE

if TYPE_CHECKING:
    import numpy

LOG = logging.getLogger("desktop.sprache.erkenner")

# Nachspann, wie ihn solche Modelle bei Stille erfinden. Eng gefasst, denn „Untertitel ausschalten“ und
# „Copyright-Hinweis einfügen“ sind Aufträge. \W* am Anfang: Anführungszeichen und Leerraum zählen nicht.
_NACHSPANN = re.compile(
    r"\W*(?:untertitel(?:ung)?(?:\s*:|\s+(?:von|der|des|im\s+auftrag|durch|by)\b)"
    r"|subtitles\s+by\b"
    r"|copyright\b.*\b(?:19|20)[0-9]{2}\b)",
    re.IGNORECASE | re.DOTALL)
FLOSKELN = ("vielen dank fürs zuschauen", "thanks for watching", "bis zum nächsten mal")


@dataclass(frozen=True)
class Erkannt:
    text: str = field(repr=False)    # nie im repr: Sonst stünde der Satz in jedem Log, das ein Erkannt ausgibt
    sprache: str
    sicherheit: float        # mittlere Log-Wahrscheinlichkeit: 0 ist sicher, je kleiner, desto unsicherer
    kein_ton: float          # 0 bis 1: wie wahrscheinlich niemand gesprochen hat


class ErkennerFehler(Exception):
    """Es kann nicht erkannt werden; der Text darf angezeigt werden."""


class Erkenner(Protocol):
    def erkenne(self, ton: numpy.ndarray) -> Erkannt: ...

    def stand(self) -> str: ...


def _whisper_modell(modell: str, **angaben: Any) -> Any:
    from faster_whisper import WhisperModel, download_model    # erst hier: Der Import dauert und braucht Speicher

    ordner = modell if Path(modell).is_dir() else download_model(modell, local_files_only=True)
    # Fehlt diese Datei, holt WhisperModel sie trotz local_files_only aus dem Netz.
    if not (Path(ordner) / "tokenizer.json").is_file():
        raise FileNotFoundError("tokenizer.json")
    return WhisperModel(modell, **angaben)


class WhisperErkenner:
    """Lädt das Modell beim ersten Gebrauch. Nach einem Fehlschlag versucht es der nächste Gebrauch neu."""

    def __init__(self, modell: str, *, fabrik: Callable[..., Any] | None = None) -> None:
        self._name = modell
        self._fabrik = fabrik or _whisper_modell
        self._sperre = threading.Lock()
        self._modell: Any = None
        self._stand = "nicht geladen"

    def stand(self) -> str:
        """``nicht geladen``, ``geladen`` oder ``fehlt``. Ohne Sperre, damit die Frage nie auf das Laden wartet."""
        return self._stand

    def erkenne(self, ton: numpy.ndarray) -> Erkannt:
        abschnitte, info = self._geladen().transcribe(
            ton, language=None, vad_filter=True, condition_on_previous_text=False)
        abschnitte = list(abschnitte)    # erkannt wird erst beim Durchlaufen
        if not abschnitte:
            return Erkannt(text="", sprache=info.language, sicherheit=-9.0, kein_ton=1.0)
        dauern = [a.end - a.start for a in abschnitte]
        if sum(dauern) <= 0:
            dauern = [1.0] * len(abschnitte)
        return Erkannt(
            text=" ".join(a.text.strip() for a in abschnitte).strip(),
            sprache=info.language,
            sicherheit=sum(d * a.avg_logprob for d, a in zip(dauern, abschnitte)) / sum(dauern),
            kein_ton=max(a.no_speech_prob for a in abschnitte),
        )

    def _geladen(self) -> Any:
        with self._sperre:
            if self._modell is None:
                try:
                    self._modell = self._fabrik(self._name, device="cpu", compute_type="int8", local_files_only=True)
                except Exception as fehler:    # Paket, Modell oder Datei: für den Betreiber dasselbe
                    self._stand = "fehlt"
                    LOG.warning("Erkenner nicht geladen (%s)", type(fehler).__name__)
                    # Ein Ordner kann den Namen des Benutzers enthalten, darum nur bekannte Namen nennen.
                    modell = f"Das Modell „{self._name}“" if self._name in MODELLE else "Der angegebene Modell-Ordner"
                    raise ErkennerFehler(
                        f"{modell} oder das Paket faster-whisper fehlt oder lässt sich nicht "
                        "laden; es wird nichts nachgeladen.") from fehler
                self._stand = "geladen"
            return self._modell


def unsinn(erkannt: Erkannt) -> str | None:
    """Warum aus dem Erkannten kein Auftrag wird, oder ``None``, wenn es einer sein kann."""
    if sum(z.isalpha() for z in erkannt.text) < 2:
        return "nichts_verstanden"
    if erkannt.kein_ton > 0.6 and erkannt.sicherheit < -0.8:
        return "kein_ton"
    if erkannt.sicherheit < -1.2:
        return "unsicher"
    satz = " ".join(re.findall(r"\w+", erkannt.text.casefold()))    # ohne Satzzeichen
    if _NACHSPANN.match(erkannt.text) or satz in FLOSKELN:
        return "floskel"
    return None
