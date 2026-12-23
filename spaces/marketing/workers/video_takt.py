"""Takt der Video-Werkbank im Hochformat (22.12.2026): reine Rechnung am Ton eines gesprochenen Satzes.

`zuschneiden` schneidet die Aufnahme eines Satzes an der Lautstaerke zu: Gemessen wird in Abschnitten von 10 ms
(quadratischer Mittelwert, mono 16 Bit). Der Satz beginnt RAND_VOR_S vor dem ersten und endet RAND_NACH_S nach dem
letzten Abschnitt ueber der Ausklang-Schwelle. Das Satzende kommt so immer aus dem echten Ton, nie aus Zeiten einer
Erkennung. Fehlt der Aufnahme Rand, wird mit Stille aufgefuellt; das zugeschnittene Stueck der Aufnahme wird an
beiden Kanten kurz ein- und ausgeblendet, damit der Schnitt nicht knackt.

Alle Schwellen sind Anteile der lauten Sprache (95-Prozent-Wert der Pegel des Satzes), damit dieselben Zahlen bei
leiser und lauter Stimme gelten. Die Zahlen stammen aus dem Muster, dem abgenommenen Probe-Reel vom 22.12.2026; dort
lag die laute Sprache bei rund 5000, Ausklang 60 und Pause 400 werden so zu 0,012 und 0,08.

Nur Standardbibliothek, keine Dateien, keine Dienste."""
from __future__ import annotations

import math
import sys
from array import array
from dataclasses import dataclass

ABSCHNITT_S = 0.01             # Messabschnitt; Muster: abgenommenes Probe-Reel vom 22.12.2026, in 10 ms gemessen
AUSKLANG_ANTEIL = 0.012        # Ausklang-Schwelle; Muster: abgenommenes Probe-Reel vom 22.12.2026 (60 bei rund 5000)
PAUSEN_ANTEIL = 0.08           # Pausen-Schwelle zum Einrasten; Muster: abgenommenes Probe-Reel vom 22.12.2026 (400)
LEISE_ANTEIL = 0.05            # Schwelle der Pruefung am Satzende; Muster: abgenommenes Probe-Reel vom 22.12.2026
STILLE_ANTEIL = 0.03           # Stille am fertigen Video; Muster: abgenommenes Probe-Reel vom 22.12.2026, so gemessen
# darunter ist keine Sprache in der Aufnahme; weit unter dem Muster (abgenommenes Probe-Reel vom 22.12.2026: rund 5000)
LAUT_MIN = 100.0
RAND_VOR_S = 0.04              # Rand vor dem ersten Abschnitt; Muster: abgenommenes Probe-Reel vom 22.12.2026
RAND_NACH_S = 0.06             # Rand nach dem letzten Abschnitt; Muster: abgenommenes Probe-Reel vom 22.12.2026
TONBLENDE_S = 0.012            # Ein- und Ausblenden an den Kanten; Muster: abgenommenes Probe-Reel vom 22.12.2026
ATEMPAUSE_S = 0.30             # Stille zwischen zwei Saetzen; Muster: abgenommenes Probe-Reel vom 22.12.2026
# wahre Stille, die zwischen zwei Saetzen immer bleibt, auch wenn ein leises Ausklingen die Atempause kuerzt
# (Nachrunde vom 22.12.2026: die Haelfte der Atempause des Musters, abgenommenes Probe-Reel vom 22.12.2026)
PAUSE_MIN_S = 0.15
STILLE_MIN_S = 0.10            # Stille am Wortanfang, die einrastet; Muster: abgenommenes Probe-Reel vom 22.12.2026
FPS = 30                       # Bilder je Sekunde; Muster: abgenommenes Probe-Reel vom 22.12.2026
SZENENBLENDE_BILDER = 10       # Blende zwischen zwei Szenen; Muster: abgenommenes Probe-Reel vom 22.12.2026
# Vorlauf in Laenge der Atempause, Nachlauf in Laenge der Szenenblende: Das Verbinden schneidet genau den Nachlauf ab,
# der reine Stille ist, und zwischen zwei Szenen bleibt fast dieselbe Luft wie zwischen zwei Saetzen: 0,40 s wie im
# Muster plus der Rest des Aufrundens der Szene auf ganze Bilder, also 0,40 bis 0,433 s.
VORLAUF_S = ATEMPAUSE_S
NACHLAUF_S = SZENENBLENDE_BILDER / FPS
ENDHALT_S = 1.0                # Halt nach der letzten Szene; Muster: abgenommenes Probe-Reel vom 22.12.2026, rund 1 s


class TaktFehler(ValueError):
    """Die Aufnahme taugt nicht fuer den Takt (keine Sprache darin). Der Text ist ein kurzer Satz, nie Sprechtext."""


@dataclass(frozen=True)
class Zuschnitt:
    """Zugeschnittener Satz: `daten` roh mono 16 Bit mit genau RAND_VOR_S davor und RAND_NACH_S danach;
    `ab_s`/`bis_s` die Schnittstellen in Sekunden der Aufnahme; `laut` der 95-Prozent-Wert der ganzen Aufnahme.
    `leise_nach_s`: wie lange der Satz nach seinem letzten Abschnitt ueber der Stille-Schwelle der Pruefung
    (STILLE_ANTEIL * laut) noch dauert, bis zum Ende des Schnitts samt aufgefuelltem Rand. Bei hartem Ende ist das
    RAND_NACH_S (auf einen Abschnitt genau), bei leisem Ausklingen mehr."""
    daten: bytes
    ab_s: float
    bis_s: float
    laut: float
    leise_nach_s: float = RAND_NACH_S


def _samples(daten: bytes) -> array:
    # ein halbes Sample am Ende ist kein Ton; die Daten sind immer little endian
    s = array("h")
    s.frombytes(daten[: len(daten) - len(daten) % 2])
    if sys.byteorder == "big":
        s.byteswap()
    return s


def _roh(s: array) -> bytes:
    if sys.byteorder == "big":
        s = array("h", s)
        s.byteswap()
    return s.tobytes()


def _abschnitt(rate: int) -> int:
    return round(ABSCHNITT_S * rate)


def pegel(daten: bytes, rate: int) -> list[float]:
    """Quadratischer Mittelwert je vollem Abschnitt von 10 ms (mono 16 Bit); ein angebrochener Rest zaehlt nicht."""
    s = _samples(daten)
    n = _abschnitt(rate)
    return [math.sqrt(sum(x * x for x in s[i:i + n]) / n) for i in range(0, len(s) - n + 1, n)]


def laut(p: list[float]) -> float:
    """Laute Sprache: der 95-Prozent-Wert der Pegel (einzelne Spitzen zaehlen nicht), 0.0 ohne Pegel."""
    if not p:
        return 0.0
    return sorted(p)[int(0.95 * len(p))]


def _blenden(s: array, rate: int) -> None:
    # linear an beiden Kanten des aus der Aufnahme geschnittenen Stuecks, vor dem Auffuellen mit Stille (an
    # angefuegter Stille waere sie wirkungslos); ist das Stueck kuerzer als zwei Blenden, teilen sie es sich
    m = min(round(TONBLENDE_S * rate), len(s) // 2)
    for k in range(m):
        s[k] = round(s[k] * k / m)
        s[len(s) - 1 - k] = round(s[len(s) - 1 - k] * k / m)


def zuschneiden(daten: bytes, rate: int) -> Zuschnitt:
    """Schneidet einen Satz an der Lautstaerke zu (Regeln im Modul-Docstring). TaktFehler ohne Sprache.
    Die Blende liegt auf dem aus der Aufnahme geschnittenen Stueck, bevor fehlender Rand als Stille angefuegt wird."""
    p = pegel(daten, rate)
    wert = laut(p)
    if wert < LAUT_MIN:
        raise TaktFehler("Die Aufnahme ist durchgehend leise.")
    schwelle = AUSKLANG_ANTEIL * wert
    ueber = [i for i, x in enumerate(p) if x > schwelle]
    if not ueber:
        raise TaktFehler("Kein Abschnitt der Aufnahme liegt ueber der Ausklang-Schwelle.")
    s = _samples(daten)
    n = _abschnitt(rate)
    vor, nach = round(RAND_VOR_S * rate), round(RAND_NACH_S * rate)
    ab = ueber[0] * n - vor                   # in Samples; kann vor dem Anfang der Aufnahme liegen
    bis = (ueber[-1] + 1) * n + nach          # kann hinter dem Ende liegen
    stueck = s[max(ab, 0):min(bis, len(s))]
    _blenden(stueck, rate)
    davor = array("h", bytes(2 * max(-ab, 0)))
    danach = array("h", bytes(2 * max(bis - len(s), 0)))
    # leises Ende wie P4 es hoert: vom letzten Abschnitt ueber der Stille-Schwelle bis zum Ende des Schnitts
    hoerbar = [i for i in ueber if p[i] >= STILLE_ANTEIL * wert]       # nie leer: laut liegt selbst darueber
    return Zuschnitt(
        daten=_roh(davor + stueck + danach),
        ab_s=max(ab, 0) / rate,
        bis_s=min(bis, len(s)) / rate,
        laut=wert,
        leise_nach_s=(bis - (hoerbar[-1] + 1) * n) / rate,
    )
