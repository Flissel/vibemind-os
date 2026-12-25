"""Lokale Modelle der Wissenssuche: Einbetter und Nachsortierer als ONNX auf dem Prozessor.

Damit rechnet der Mini-PC selbst, auch wenn der PC aus ist. Beide Modelle sind klein (zusammen rund
300 MB) und liegen als Dateien neben dem Dienst; im Image sind sie nicht. ``onnxruntime`` und
``tokenizers`` werden erst beim Laden eingebunden, damit der Dienst ohne sie startet, solange er
Ollama am PC benutzt.

Der Einbetter haelt sich an den Vertrag aus ``einbetten.py``: eine falsche Dimension wird zu
``PcNichtErreichbar`` (die Suche antwortet per Stichwort), ein Text, an dem das Modell scheitert, zu
``EingabeAbgelehnt`` (der Indexer merkt die Notiz als fehlerhaft vor und macht mit der naechsten weiter).
"""
from __future__ import annotations

import logging
import math
import re
import time
from pathlib import Path
from typing import Any, Callable, Protocol

import numpy as np

from .einbetten import EingabeAbgelehnt, PcNichtErreichbar

log = logging.getLogger(__name__)

# Vorsaetze der E5-Modelle (intfloat/multilingual-e5-*): ohne sie sinkt die Trefferguete.
VORSATZ_FRAGE = "query: "
VORSATZ_DOKUMENT = "passage: "


class ModellFehlt(Exception):
    """Modell- oder Tokenizer-Datei fehlt oder die Laufzeit dafuer ist nicht installiert."""


class Nachsortierer(Protocol):
    def werte(self, frage: str, texte: list[str]) -> list[float]: ...


def _laden(modell_datei: str, tokenizer_datei: str, faeden: int, max_tokens: int) -> tuple[Any, Any]:
    for datei in (modell_datei, tokenizer_datei):
        if not datei or not Path(datei).is_file():
            raise ModellFehlt(f"Datei fehlt: {Path(datei).name if datei else '(kein Pfad)'}")
    try:
        import onnxruntime as ort
        from tokenizers import Tokenizer
    except ImportError as exc:
        raise ModellFehlt(f"Laufzeit fehlt: {exc.name}") from None
    wahl = ort.SessionOptions()
    wahl.intra_op_num_threads = max(1, faeden)
    wahl.inter_op_num_threads = 1
    # Ohne Speicher-Vorrat der Laufzeit: mit ihm wuchs der Prozess am 25.12. auf rund 1,3 GB, ohne auf
    # rund 0,7 GB (beide Modelle samt Tokenizern), bei etwa einem Viertel mehr Rechenzeit.
    wahl.enable_cpu_mem_arena = False
    wahl.enable_mem_pattern = False
    sitzung = ort.InferenceSession(str(modell_datei), sess_options=wahl, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(tokenizer_datei))
    tokenizer.enable_truncation(max_length=max_tokens)
    tokenizer.no_padding()
    return sitzung, tokenizer


def _auffuell_zahl(tokenizer: Any) -> int:
    for name in ("<pad>", "[PAD]"):
        zahl = tokenizer.token_to_id(name)
        if zahl is not None:
            return int(zahl)
    return 0


def _eingabe(sitzung: Any, kodiert: list[Any], auffuellen: int, max_tokens: int) -> dict[str, np.ndarray]:
    """Fuellt den Stapel auf gleiche Laenge auf; die Maske sagt dem Modell, was Auffuellung ist."""
    reihen = [list(k.ids)[:max_tokens] for k in kodiert]
    laenge = max(1, max(len(r) for r in reihen))
    ids = np.full((len(reihen), laenge), auffuellen, dtype=np.int64)
    maske = np.zeros((len(reihen), laenge), dtype=np.int64)
    for i, r in enumerate(reihen):
        ids[i, :len(r)] = r
        maske[i, :len(r)] = 1
    feed = {"input_ids": ids, "attention_mask": maske}
    if "token_type_ids" in {e.name for e in sitzung.get_inputs()}:
        # Bei Paaren kennzeichnet der Tokenizer den zweiten Teil; BERT-artige Kreuz-Modelle brauchen das.
        typen = np.zeros_like(ids)
        for i, k in enumerate(kodiert):
            eigene = list(getattr(k, "type_ids", None) or [])[:max_tokens]
            typen[i, :len(eigene)] = eigene
        feed["token_type_ids"] = typen
    return feed


class OnnxEinbetter:
    """Einbetter mit einem E5-Modell als ONNX: Mittelwert ueber die echten Stellen, L2-normiert."""

    def __init__(self, modell_datei: str, tokenizer_datei: str, modell: str, dim: int, faeden: int = 1,
                 max_tokens: int = 512, stapel: int = 8, sitzung: Any = None, tokenizer: Any = None) -> None:
        self.modell = modell
        self.dim = dim
        self.max_tokens = max_tokens
        self.stapel = max(1, stapel)
        if sitzung is None or tokenizer is None:
            sitzung, tokenizer = _laden(modell_datei, tokenizer_datei, faeden, max_tokens)
        self._sitzung = sitzung
        self._tokenizer = tokenizer
        self._auffuellen = _auffuell_zahl(tokenizer)

    def dokumente(self, texte: list[str]) -> list[list[float]]:
        return self._einbetten([VORSATZ_DOKUMENT + t for t in texte])

    def frage(self, text: str) -> list[float]:
        return self._einbetten([VORSATZ_FRAGE + text])[0]

    def _stapel_rechnen(self, texte: list[str]) -> list[list[float]]:
        feed = _eingabe(self._sitzung, self._tokenizer.encode_batch(texte), self._auffuellen, self.max_tokens)
        h = np.asarray(self._sitzung.run(None, feed)[0], dtype=np.float32)
        if h.ndim != 3 or h.shape[2] != self.dim:
            raise PcNichtErreichbar(f"falsche Dimension {h.shape[-1]} statt {self.dim} ({self.modell})")
        maske = feed["attention_mask"][..., None].astype(np.float32)
        v = (h * maske).sum(axis=1) / np.clip(maske.sum(axis=1), 1e-9, None)
        v = v / np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-12, None)
        if not np.isfinite(v).all():
            raise ValueError("Vektor enthaelt keine Zahlen")
        return v.astype(float).tolist()

    def _einbetten(self, texte: list[str]) -> list[list[float]]:
        ergebnis: list[list[float]] = []
        for i in range(0, len(texte), self.stapel):
            teil = texte[i:i + self.stapel]
            try:
                ergebnis += self._stapel_rechnen(teil)
                continue
            except PcNichtErreichbar:
                raise
            except Exception as exc:  # noqa: BLE001 - unten einzeln nachrechnen
                log.warning("Einbetten eines Stapels gestoert (%s), Texte einzeln", type(exc).__name__)
            # Einzeln nachrechnen: die guten Texte gelingen, am schlechten scheitert nur seine Notiz.
            for text in teil:
                try:
                    ergebnis += self._stapel_rechnen([text])
                except PcNichtErreichbar:
                    raise
                except Exception as exc:  # noqa: BLE001
                    raise EingabeAbgelehnt(
                        f"lokales Einbett-Modell scheitert an einem Text ({type(exc).__name__}, {self.modell})") from None
        return ergebnis


class OnnxNachsortierer:
    """Bewertet (Frage, Text)-Paare mit einem Kreuz-Modell als ONNX; Werte zwischen 0 und 1."""

    def __init__(self, modell_datei: str, tokenizer_datei: str, faeden: int = 1, max_tokens: int = 512,
                 stapel: int = 4, sitzung: Any = None, tokenizer: Any = None) -> None:
        self.max_tokens = max_tokens
        self.stapel = max(1, stapel)
        if sitzung is None or tokenizer is None:
            sitzung, tokenizer = _laden(modell_datei, tokenizer_datei, faeden, max_tokens)
        self._sitzung = sitzung
        self._tokenizer = tokenizer
        self._auffuellen = _auffuell_zahl(tokenizer)

    def werte(self, frage: str, texte: list[str]) -> list[float]:
        ergebnis: list[float] = []
        for i in range(0, len(texte), self.stapel):
            paare = [(frage, t) for t in texte[i:i + self.stapel]]
            feed = _eingabe(self._sitzung, self._tokenizer.encode_batch(paare), self._auffuellen, self.max_tokens)
            roh = np.asarray(self._sitzung.run(None, feed)[0], dtype=np.float64).reshape(len(paare), -1)[:, 0]
            # Ein unbrauchbarer Wert (NaN, unendlich) zaehlt als schlechtester, nicht als bester.
            ergebnis += [1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, float(x))))) if math.isfinite(float(x)) else 0.0
                         for x in roh]
        return ergebnis


class FakeNachsortierer:
    """Fuer Tests: Wert = Zahl der gemeinsamen Woerter von Frage und Text."""

    def __init__(self) -> None:
        self.aufrufe = 0

    def werte(self, frage: str, texte: list[str]) -> list[float]:
        self.aufrufe += 1
        woerter = set(re.findall(r"\w+", frage.lower()))
        return [float(len(woerter & set(re.findall(r"\w+", t.lower())))) for t in texte]


def nachsortieren(sortierer: Nachsortierer, frage: str, texte: list[str], frist: float | None,
                  stapel: int = 4, uhr: Callable[[], float] = time.monotonic) -> tuple[list[int], bool]:
    """Neue Reihenfolge der ``texte`` (als Stellen) und ob alle bewertet wurden.

    ``frist`` ist ein Zeitpunkt auf ``uhr``. Ein Stapel beginnt nur, wenn er voraussichtlich vor der
    Frist endet (Massstab: die Dauer des vorigen Stapels). Der Rest bleibt unbewertet hinter den
    bewerteten Texten, in seiner alten Reihenfolge. Faellt der Nachsortierer aus, bleibt die alte
    Reihenfolge ganz erhalten.
    """
    werte: dict[int, float] = {}
    letzte = 0.0
    try:
        for i in range(0, len(texte), max(1, stapel)):
            beginn = uhr() if frist is not None else 0.0
            if frist is not None and beginn + letzte > frist:
                log.warning("Nachsortieren vor der Frist beendet (%d von %d bewertet)", len(werte), len(texte))
                break
            for j, wert in enumerate(sortierer.werte(frage, texte[i:i + stapel])):
                werte[i + j] = wert
            if frist is not None:
                letzte = uhr() - beginn
    except Exception as exc:  # noqa: BLE001 - ohne Nachsortierer gilt die Reihenfolge der Suche
        log.warning("Nachsortieren gestoert (%s), Reihenfolge der Suche bleibt", type(exc).__name__)
        return list(range(len(texte))), False
    bewertet = sorted(werte, key=lambda k: (-werte[k], k))
    rest = [k for k in range(len(texte)) if k not in werte]
    return bewertet + rest, len(werte) == len(texte)
