"""Messwerte eines Vorbild-Videos aus Lauras Schnitten und Transkript. Reine Rechnung, kein Netz, keine Datei.

Entscheidungen:

- Lauras Schnitte (shots) sind die Szenen des Vorbilds. Abschnitte (Einstieg, Hauptteil, ...) kennt Laura nicht; sie
  kommen von aussen.
- Gerechnet wird exakt mit ``fractions.Fraction``; erst am Ende wird gerundet. Das Ergebnis haengt so nicht von der
  Reihenfolge der Eingaben ab.
- Ein Schnitt braucht ganze Zahlen ``src_in_frame >= 0`` und ``src_out_frame_exclusive > src_in_frame``, sonst
  ``ValueError``. Ueberlappungen und Luecken zwischen Schnitten werden nicht korrigiert: jeder Schnitt zaehlt mit
  seiner eigenen Laenge.
- Dauer: ``dauer_frames``, aber nie weniger als das groesste ``src_out_frame_exclusive`` der Schnitte. Ist
  ``dauer_frames`` kleiner (oder fehlt es), gilt das groesste Schnittende; es wird nie weniger Zeit gezaehlt, als die
  Schnitte abdecken.
- Ein Segment ohne Text (fehlt, kein ``str``, kein Objekt) zaehlt null Woerter.
- Jede ungueltige Zahl (``bool``, ``NaN``, unendlich, Text, ``None``, zu gross fuer eine Gleitkommazahl) ist ein
  ``ValueError`` mit kurzem Satz; keine andere Ausnahme verlaesst ``messwerte``. Das Ergebnis traegt nur endliche
  Zahlen.
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Any, TypeGuard

VERSION = 1


def _ganzzahl(wert: object) -> TypeGuard[int]:
    return isinstance(wert, int) and not isinstance(wert, bool)


def _endlich(wert: Fraction, stellen: int) -> float:
    gross = False
    zahl = 0.0
    try:
        zahl = float(round(wert, stellen))
    except OverflowError:
        gross = True
    if gross or not math.isfinite(zahl):
        raise ValueError("Ein Messwert ist zu gross fuer eine Zahl.")
    return zahl


def _schnitte_lesen(schnitte: object) -> list[tuple[int, int]]:
    if not isinstance(schnitte, list) or not schnitte:
        raise ValueError("Ohne Schnitte gibt es keine Messwerte.")
    gelesen: list[tuple[int, int]] = []
    for schnitt in schnitte:
        if not isinstance(schnitt, dict):
            raise ValueError("Ein Schnitt ist kein Objekt.")
        anfang, ende = schnitt.get("src_in_frame"), schnitt.get("src_out_frame_exclusive")
        if not _ganzzahl(anfang) or not _ganzzahl(ende):
            raise ValueError("Ein Schnitt hat keine ganzen Bildnummern.")
        if anfang < 0 or ende <= anfang:
            raise ValueError("Ein Schnitt beginnt vor Bild 0 oder endet nicht nach seinem Anfang.")
        gelesen.append((anfang, ende))
    return sorted(gelesen)


def _woerter(segmente: object) -> int:
    if not isinstance(segmente, list):
        raise ValueError("Das Transkript ist keine Liste.")
    summe = 0
    for segment in segmente:
        text = segment.get("text") if isinstance(segment, dict) else None
        if isinstance(text, str):
            summe += len(text.split())
    return summe


def _anteile(abschnitte: object, dauer_s: Fraction) -> list[dict[str, Any]]:
    if abschnitte is None:
        return []
    if not isinstance(abschnitte, list):
        raise ValueError("Die Abschnitte sind keine Liste.")
    if not abschnitte:
        return []
    marken: list[tuple[str, Fraction]] = []
    for abschnitt in abschnitte:
        if not isinstance(abschnitt, dict):
            raise ValueError("Ein Abschnitt ist kein Objekt.")
        name, ab = abschnitt.get("name"), abschnitt.get("ab_s")
        if not isinstance(name, str) or not name:
            raise ValueError("Ein Abschnitt hat keinen Namen.")
        # Ganze Zahlen und Brueche sind exakt und immer endlich; nur eine Gleitkommazahl kann NaN oder unendlich sein.
        # (math.isfinite auf einer riesigen ganzen Zahl wuerde OverflowError werfen.)
        if (isinstance(ab, bool) or not isinstance(ab, (int, float, Fraction))
                or (isinstance(ab, float) and not math.isfinite(ab))):
            raise ValueError("Ein Abschnitt hat keine endliche Startsekunde.")
        marken.append((name, Fraction(ab)))
    if marken[0][1] != 0:
        raise ValueError("Der erste Abschnitt muss bei 0 Sekunden beginnen.")
    for (_, vorher), (_, nachher) in zip(marken, marken[1:]):
        if nachher <= vorher:
            raise ValueError("Die Abschnitte muessen streng steigend beginnen.")
    if marken[-1][1] >= dauer_s:
        raise ValueError("Ein Abschnitt beginnt erst nach dem Ende des Videos.")
    grenzen = [ab for _, ab in marken[1:]] + [dauer_s]
    return [{"name": name, "anteil": _endlich((bis - ab) / dauer_s, 3)}
            for (name, ab), bis in zip(marken, grenzen)]


def messwerte(schnitte: list[dict], segmente: list[dict], *, rate_num: int, rate_den: int,
              dauer_frames: int | None = None, abschnitte: list[dict] | None = None) -> dict:
    """Dauer, Szenenlaengen, Schnitte und Woerter je Minute und Anteile der Abschnitte. Siehe Moduldoku."""
    if not _ganzzahl(rate_num) or not _ganzzahl(rate_den) or rate_num <= 0 or rate_den <= 0:
        raise ValueError("Die Bildrate braucht ganze Zahlen groesser 0.")
    gelesen = _schnitte_lesen(schnitte)
    letztes_ende = max(ende for _, ende in gelesen)
    if dauer_frames is None:
        dauer_frames = letztes_ende
    elif not _ganzzahl(dauer_frames) or dauer_frames <= 0:
        raise ValueError("Die Dauer in Bildern muss eine ganze Zahl groesser 0 sein.")
    else:
        dauer_frames = max(dauer_frames, letztes_ende)  # nie weniger Zeit zaehlen, als die Schnitte abdecken
    sekunde_je_bild = Fraction(rate_den, rate_num)
    dauer_s = dauer_frames * sekunde_je_bild
    laengen = [(ende - anfang) * sekunde_je_bild for anfang, ende in gelesen]
    szenen = len(laengen)
    woerter = _woerter(segmente)
    minuten = dauer_s / 60
    return {
        "version": VERSION,
        "dauer_s": _endlich(dauer_s, 2),
        "szenen": szenen,
        "szene_s": {
            "mittel": _endlich(sum(laengen, Fraction(0)) / szenen, 2),
            "min": _endlich(min(laengen), 2),
            "max": _endlich(max(laengen), 2),
        },
        "schnitte_je_minute": _endlich((szenen - 1) / minuten, 2),
        "woerter": woerter,
        "woerter_je_minute": _endlich(woerter / minuten, 2),
        "anteile": _anteile(abschnitte, dauer_s),
    }
