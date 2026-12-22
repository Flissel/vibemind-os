"""Pruefgroessen der Video-Werkbank im Hochformat (22.12.2026): reine Messung am Ton eines fertigen Stuecks.

Gemessen wird nur am Ton, nichts aus dem Bau wird nachgerechnet. Pegel und laute Sprache kommen aus `video_takt`
(Abschnitte von 10 ms, 95-Prozent-Wert); alle Schwellen sind Anteile der lauten Sprache der jeweiligen Daten.

- P1, Wortanfang am Ton: je Wortanfang die Zeit bis zum ersten Abschnitt ueber der Pausen-Schwelle; durchgefallen ab
  P1_GRENZE_S.
- P2, Satzende ausgeklungen: an der rohen Aufnahme eines Satzes liegt hinter dem Ende des Schnitts und vor seinem
  Anfang kein Abschnitt ueber der leisen Schwelle. Gemessen ist die Dauer dieser Sprache jenseits des Schnitts.
- P4, Luft: je erwarteter Luecke zwischen zwei Saetzen der stille Lauf (Abschnitte unter der Stille-Schwelle), der
  die Mitte der Luecke enthaelt; bestanden innerhalb P4_SPANNE_S.

Jedes Ergebnis ist `{"bestanden", "schlechtester", "faelle"}`. `faelle` nennt nur, was durchfaellt, als
`{"zeit_s", "wert_s"}`; laesst sich an einer Stelle nichts messen (ausserhalb der Daten, kein Ton danach), ist
`wert_s` None und `grund` sagt warum. `schlechtester` ist der schlechteste gemessene Wert, None ohne Messwert.
Ohne laute Sprache in den Daten faellt jede Pruefung durch, auch mit leerer Liste: Dann ist `faelle` leer und
`grund` steht am Ergebnis, denn die Schwellen haetten keinen Bezug. Alle Ergebnisse lassen sich als JSON schreiben.

Nur Standardbibliothek, keine Dienste; gelesen wird nur die uebergebene WAV-Datei."""
from __future__ import annotations

import math
import sys
import wave
from array import array
from pathlib import Path

from spaces.marketing.workers.video_takt import (
    ABSCHNITT_S,
    LAUT_MIN,
    LEISE_ANTEIL,
    PAUSEN_ANTEIL,
    STILLE_ANTEIL,
    laut,
    pegel,
)

P1_GRENZE_S = 0.10             # Wortanfang zu frueh vor dem Ton; Muster: abgenommenes Probe-Reel vom 22.12.2026
# Luft zwischen zwei Saetzen; Muster: abgenommenes Probe-Reel vom 22.12.2026 hatte 0,39 bis 0,41 s Stille
P4_SPANNE_S = (0.30, 0.50)
_GENAU = 6                     # Nachkommastellen der Messwerte: Sekunden aus Abschnitten, ohne Rauschen der Gleitkomma
_EPS = 1e-9                    # 0.29 / 0.01 ergibt 28.999...; ohne Zugabe faellt ein Zeitpunkt in den Abschnitt davor
_OHNE_SPRACHE = "In den Daten liegt keine laute Sprache; die Schwellen haetten keinen Bezug."


def wav_lesen(pfad: Path) -> tuple[bytes, int]:
    """Rohe Daten (mono 16 Bit, little endian) und Rate einer WAV-Datei. Stereo wird ganzzahlig zu mono gemittelt,
    weil die Tonspur eines fertigen Videos zweikanalig sein kann. ValueError fuer mehr Kanaele, eine andere Breite
    als 16 Bit oder eine unlesbare Datei: umskaliert wird nicht, das waere nicht mehr der gepruefte Ton."""
    try:
        with wave.open(str(pfad), "rb") as w:
            kanaele, breite, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
            daten = w.readframes(w.getnframes())
    except (wave.Error, EOFError) as fehler:
        raise ValueError(f"Die Datei ist keine lesbare WAV-Datei: {fehler}") from fehler
    if kanaele not in (1, 2) or breite != 2:
        raise ValueError(f"Erwartet ist mono oder stereo mit 16 Bit, die Datei hat {kanaele} Kanaele mit "
                         f"{8 * breite} Bit.")
    return (daten if kanaele == 1 else _mitteln(daten)), rate


def _mitteln(daten: bytes) -> bytes:
    # in Python-Ganzzahlen gerechnet, darum kein Ueberlauf; abgerundet bleibt das Mittel immer im 16-Bit-Bereich
    s = array("h")
    s.frombytes(daten[: len(daten) - len(daten) % 4])
    if sys.byteorder == "big":
        s.byteswap()
    mono = array("h", ((links + rechts) >> 1 for links, rechts in zip(s[0::2], s[1::2])))
    if sys.byteorder == "big":
        mono.byteswap()
    return mono.tobytes()


def _index(t: float) -> int:
    """Abschnitt, in dem der Zeitpunkt liegt."""
    return math.floor(t / ABSCHNITT_S + _EPS)


def _sek(x: float) -> float:
    return round(x, _GENAU)


def _ohne_sprache() -> dict:
    return {"bestanden": False, "schlechtester": None, "faelle": [], "grund": _OHNE_SPRACHE}


def _ergebnis(faelle: list[dict], schlechtester: float | None) -> dict:
    return {"bestanden": not faelle, "schlechtester": schlechtester, "faelle": faelle}


def p1(daten: bytes, rate: int, wortanfaenge: list[float]) -> dict:
    """Zeit je Wortanfang bis zum ersten Abschnitt ueber PAUSEN_ANTEIL der lauten Sprache; durchgefallen ab
    P1_GRENZE_S. Ein Wortanfang ausserhalb der Daten oder ohne Ton danach faellt ohne Messwert durch."""
    p = pegel(daten, rate)
    wert = laut(p)
    if wert < LAUT_MIN:
        return _ohne_sprache()
    schwelle = PAUSEN_ANTEIL * wert
    gemessen: list[float] = []
    faelle: list[dict] = []
    for t in wortanfaenge:
        i = _index(t)
        if not 0 <= i < len(p):
            faelle.append({"zeit_s": t, "wert_s": None, "grund": "Der Wortanfang liegt ausserhalb der Daten."})
            continue
        k = next((j for j in range(i, len(p)) if p[j] > schwelle), None)
        if k is None:
            faelle.append({"zeit_s": t, "wert_s": None, "grund": "Nach dem Wortanfang kommt kein Ton mehr."})
            continue
        warten = _sek(max(0.0, k * ABSCHNITT_S - t))
        gemessen.append(warten)
        if warten >= P1_GRENZE_S:
            faelle.append({"zeit_s": t, "wert_s": warten})
    return _ergebnis(faelle, max(gemessen, default=None))


def p2(aufnahme: bytes, rate: int, schnitt: tuple[float, float]) -> dict:
    """Sprache ueber LEISE_ANTEIL der lauten Sprache (der Aufnahme) jenseits des Schnitts: hinter `schnitt[1]` und
    vor `schnitt[0]`. Ein Abschnitt, den der Schnitt teilt, zaehlt mit, denn dann trifft der Schnitt in den Ton.
    Gemessen ist, wie weit diese Sprache ueber den Schnitt hinausreicht; bestanden nur bei 0."""
    p = pegel(aufnahme, rate)
    wert = laut(p)
    if wert < LAUT_MIN:
        return _ohne_sprache()
    schwelle = LEISE_ANTEIL * wert
    ab, bis = schnitt
    dauer = len(aufnahme) // 2 / rate
    faelle: list[dict] = []
    for t in (ab, bis):
        # ein halbes Sample Spiel: Schnittstellen sind Samplezahl durch Rate und koennen genau am Ende liegen
        if not -0.5 / rate <= t <= dauer + 0.5 / rate:
            faelle.append({"zeit_s": t, "wert_s": None, "grund": "Der Schnitt liegt ausserhalb der Aufnahme."})
    vorn = [i for i in range(min(math.ceil(ab / ABSCHNITT_S - _EPS), len(p))) if p[i] > schwelle]
    hinten = [i for i in range(max(_index(bis), 0), len(p)) if p[i] > schwelle]
    davor = _sek(ab - vorn[0] * ABSCHNITT_S) if vorn else 0.0
    dahinter = _sek((hinten[-1] + 1) * ABSCHNITT_S - bis) if hinten else 0.0
    if davor > 0:
        faelle.append({"zeit_s": ab, "wert_s": davor})
    if dahinter > 0:
        faelle.append({"zeit_s": bis, "wert_s": dahinter})
    return {"bestanden": not faelle, "schlechtester": max(davor, dahinter), "faelle": faelle}


def _abstand(x: float) -> float:
    """Wie weit ein stiller Lauf neben der erlaubten Spanne liegt, 0 innerhalb."""
    return max(P4_SPANNE_S[0] - x, x - P4_SPANNE_S[1], 0.0)


def p4(daten: bytes, rate: int, luecken: list[tuple[float, float]]) -> dict:
    """Je Luecke (Ausklingen des einen, Wortanfang des naechsten Satzes) der stille Lauf unter STILLE_ANTEIL der
    lauten Sprache, der die Mitte der Luecke enthaelt; bestanden innerhalb P4_SPANNE_S (Grenzen eingeschlossen).
    Ist die Mitte nicht still, misst der Lauf 0. `zeit_s` eines Falls ist der Anfang der Luecke."""
    p = pegel(daten, rate)
    wert = laut(p)
    if wert < LAUT_MIN:
        return _ohne_sprache()
    schwelle = STILLE_ANTEIL * wert
    gemessen: list[float] = []
    faelle: list[dict] = []
    for anfang, ende in luecken:
        m = _index((anfang + ende) / 2)
        if not 0 <= m < len(p):
            faelle.append({"zeit_s": anfang, "wert_s": None, "grund": "Die Luecke liegt ausserhalb der Daten."})
            continue
        lauf = 0
        if p[m] < schwelle:
            links, rechts = m, m
            while links > 0 and p[links - 1] < schwelle:
                links -= 1
            while rechts + 1 < len(p) and p[rechts + 1] < schwelle:
                rechts += 1
            lauf = rechts - links + 1
        still = _sek(lauf * ABSCHNITT_S)
        gemessen.append(still)
        if _abstand(still) > 0:
            faelle.append({"zeit_s": anfang, "wert_s": still})
    return _ergebnis(faelle, max(gemessen, key=_abstand, default=None))
