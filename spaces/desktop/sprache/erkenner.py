"""Erkenner des Sprachdienstes: aus Ton wird ein Satz, nur auf diesem Rechner.

``Erkenner`` ist die Schnittstelle, ``WhisperErkenner`` die Umsetzung mit faster-whisper auf der CPU.
Modell und Paket müssen schon da sein, es wird nichts nachgeladen. Der erkannte Satz steht nie im Log.
``unsinn`` sortiert aus, was solche Modelle bei Stille oder Rauschen erfinden.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field, replace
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
# Kürzel eines Senders mit Jahr, sonst nichts.
_SENDER_JAHR = re.compile(r"\W*[A-ZÄÖÜ]{2,4}\W+(?:19|20)[0-9]{2}\W*")
# Nur als ganzer Satz: „Schreib vielen Dank“ ist ein Auftrag.
FLOSKELN = (
    "vielen dank fürs zuschauen", "bis zum nächsten mal", "vielen dank", "danke", "danke schön", "dankeschön", "tschüss",
    "thanks for watching", "thank you for watching", "thank you", "thank you very much", "thank you so much", "thanks",
    "you", "bye", "bye bye",
)
# Ab diesem Anteil gilt die geratene Sprache. Gemessen am Modell „small“ mit kurzen Sätzen einer Windows-Stimme: richtig
# erkanntes Englisch lag bei mindestens 0,98, falsch geratene Sprachen lagen bei höchstens 0,55.
SPRACHE_KLAR = 0.8


@dataclass(frozen=True)
class Erkannt:
    text: str = field(repr=False)    # nie im repr: Sonst stünde der Satz in jedem Log, das ein Erkannt ausgibt
    sprache: str
    sicherheit: float        # mittlere Log-Wahrscheinlichkeit: 0 ist sicher, je kleiner, desto unsicherer
    kein_ton: float          # 0 bis 1: wie wahrscheinlich niemand gesprochen hat
    geraten: str = ""        # welche Sprache das Modell zuerst vermutet hat, und wie sicher
    anteil: float = 0.0
    dauer_s: float = 0.0     # alle Durchgänge zusammen, ohne das Laden des Modells
    durchgaenge: int = 1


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

    def __init__(self, modell: str, *, sprache: str | None = None, hinweis: str | None = None,
                 fabrik: Callable[..., Any] | None = None, uhr: Callable[[], float] = time.monotonic) -> None:
        """``sprache`` gilt, wenn das Modell die gesprochene nicht klar erkennt; ``None``: seine Vermutung gilt immer.

        ``hinweis``: Wörter, die wahrscheinlich vorkommen. Das Modell versteht sie dann eher, hört sie aber vielleicht
        auch, wo niemand sie gesagt hat.
        """
        self._name = modell
        self._sprache = sprache
        self._angaben = {} if hinweis is None else {"hotwords": hinweis}
        self._fabrik = fabrik or _whisper_modell
        self._uhr = uhr
        self._sperre = threading.Lock()
        self._modell: Any = None
        self._stand = "nicht geladen"

    def stand(self) -> str:
        """``nicht geladen``, ``geladen`` oder ``fehlt``. Ohne Sperre, damit die Frage nie auf das Laden wartet."""
        return self._stand

    def erkenne(self, ton: numpy.ndarray) -> Erkannt:
        modell = self._geladen()
        beginn, durchgaenge = self._uhr(), 1
        abschnitte, info = self._verstehe(modell, ton, None)
        geraten, anteil = info.language, info.language_probability
        if self._sprache is not None and geraten != self._sprache and anteil < SPRACHE_KLAR:
            abschnitte, info = self._verstehe(modell, ton, self._sprache)
            durchgaenge = 2
        erkannt = self._zusammen(list(abschnitte), info.language)    # erkannt wird erst beim Durchlaufen
        erkannt = replace(erkannt, geraten=geraten, anteil=anteil, dauer_s=self._uhr() - beginn, durchgaenge=durchgaenge)
        # Nur Messwerte, nie der Satz: Ohne sie ist hinterher nicht zu klären, warum etwas falsch verstanden wurde.
        LOG.info("Erkannt: ton=%.1fs geraten=%s %.2f sprache=%s sicherheit=%.2f kein_ton=%.2f", len(ton) / 16000,
                 geraten, anteil, erkannt.sprache, erkannt.sicherheit, erkannt.kein_ton)
        return erkannt

    def _verstehe(self, modell: Any, ton: numpy.ndarray, sprache: str | None) -> Any:
        return modell.transcribe(ton, language=sprache, vad_filter=True, condition_on_previous_text=False,
                                 **self._angaben)

    @staticmethod
    def _zusammen(abschnitte: list[Any], sprache: str) -> Erkannt:
        if not abschnitte:
            return Erkannt(text="", sprache=sprache, sicherheit=-9.0, kein_ton=1.0)
        dauern = [a.end - a.start for a in abschnitte]
        if sum(dauern) <= 0:
            dauern = [1.0] * len(abschnitte)
        return Erkannt(
            text=" ".join(a.text.strip() for a in abschnitte).strip(),
            sprache=sprache,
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
    if _NACHSPANN.match(erkannt.text) or _SENDER_JAHR.fullmatch(erkannt.text) or satz in FLOSKELN:
        return "floskel"
    return None
