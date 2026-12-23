"""Erzeugter Ton fuer die Tests der Video-Werkbank: Sinus, Stille und WAV, rohe Daten mono 16 Bit (little endian).

Kein Ton aus Dateien: Die Tests arbeiten nur mit erzeugtem Ton, damit keine Aufnahme ins Repository muss."""
from __future__ import annotations

import io
import math
import sys
import wave
from array import array

FREQUENZ_HZ = 220.0            # tiefe Sprechlage; gut zwei Schwingungen je 10 ms halten den Pegel ruhig


def _roh(samples: array) -> bytes:
    if sys.byteorder == "big":
        samples.byteswap()
    return samples.tobytes()


def ton(dauer_s: float, pegel: int = 8000, rate: int = 24000) -> bytes:
    """Sinus mit Scheitelwert `pegel` (quadratischer Mittelwert rund 0,707 mal `pegel`)."""
    n = round(dauer_s * rate)
    schritt = 2 * math.pi * FREQUENZ_HZ / rate
    return _roh(array("h", (round(pegel * math.sin(i * schritt)) for i in range(n))))


def ausklang(dauer_s: float, anteil: float, pegel: int = 8000, rate: int = 24000) -> bytes:
    """Leises Ausklingen hinter `ton(..., pegel)`: derselbe Sinus mit `anteil` des Pegels (so auch `anteil` der lauten
    Sprache, denn beide Pegel sind gleich weit vom quadratischen Mittelwert entfernt)."""
    return ton(dauer_s, round(pegel * anteil), rate)


def stille(dauer_s: float, rate: int = 24000) -> bytes:
    return b"\x00\x00" * round(dauer_s * rate)


def als_wav(daten: bytes, rate: int = 24000) -> bytes:
    """Vollstaendige WAV-Datei (mono, 16 Bit) um rohe Daten."""
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(daten)
    return puffer.getvalue()
