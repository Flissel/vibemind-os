"""Erkennung mit dem echten Modell; läuft nur mit eigenen Proben.

VIBEMIND_SPRACHE_PROBEN zeigt auf einen Ordner mit de.wav und en.wav (16 kHz, mono, 16 Bit) und
dem jeweils gesprochenen Satz in de.txt und en.txt. Ohne ihn wird übersprungen. Das Modell muss
schon auf dem Rechner liegen, es wird nichts nachgeladen.
"""

from __future__ import annotations

import os
import re
import wave
from pathlib import Path

import numpy as np
import pytest

from spaces.desktop.sprache.erkenner import WhisperErkenner

_ANGABE = os.environ.get("VIBEMIND_SPRACHE_PROBEN", "").strip()
PROBEN = Path(_ANGABE) if _ANGABE else None

pytestmark = pytest.mark.skipif(
    PROBEN is None or not all((PROBEN / f"{s}.wav").is_file() for s in ("de", "en")),
    reason="VIBEMIND_SPRACHE_PROBEN zeigt auf keinen Ordner mit de.wav und en.wav")


def _ton(datei: Path) -> np.ndarray:
    with wave.open(str(datei), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2), "16 kHz, mono, 16 Bit"
        roh = w.readframes(w.getnframes())
    return np.frombuffer(roh, dtype="<i2").astype(np.float32) / 32768.0


def _woerter(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.casefold()) if len(w) >= 4}      # „der“ und „the“ belegen nichts


@pytest.fixture(scope="module")
def erkenner() -> WhisperErkenner:
    return WhisperErkenner("small")


@pytest.mark.parametrize("sprache", ["de", "en"])
def test_sprache_und_ein_wort_stimmen(erkenner, sprache):
    erkannt = erkenner.erkenne(_ton(PROBEN / f"{sprache}.wav"))
    assert erkannt.sprache == sprache
    assert _woerter(erkannt.text) & _woerter((PROBEN / f"{sprache}.txt").read_text(encoding="utf-8-sig"))
