"""Taste halten zum Sprechen, zweimal Esc zum Anhalten.

``TastenWaechter`` ist der Zustandsautomat: Er fragt je Takt, ob eine Taste unten ist, und ruft dann die
übergebenen Funktionen auf, im Faden von ``takt``. ``windows_tasten`` liefert ihm das echte Lesen, nur mit
``GetAsyncKeyState``: kein Hook, nichts wird gesendet.

Eine andere Taste verwirft die Aufnahme nur, wenn die eigene die rechte Strg ist: Nur dort war dann eine
Tastenkombination gemeint. Bei den anderen verwürfen sonst Klicks und Tasten der laufenden Automatisierung jede
Aufnahme. Welche andere Taste unten ist, wird weder gemerkt noch geschrieben, und gefragt wird danach nur, solange
die eigene gehalten wird.

Ungetestet: das echte ``GetAsyncKeyState``. Die Tests setzen eine Attrappe ein und lesen keine Taste.
"""
from __future__ import annotations

import ctypes
import logging
import time
from typing import Any, Callable

LOG = logging.getLogger("desktop.sprache.taste")

MINDESTDAUER_S = 0.3
HOECHSTDAUER_S = 60.0
ESC_FENSTER_S = 0.6
TAKT_S = 0.02

_ESC = 0x1B
_STRG_RECHTS = 0xA3
_STRG = 0x11        # Sammelcode: ist auch bei der rechten Strg-Taste gesetzt
_UNTEN = 0x8000


class TastenWaechter:
    def __init__(self, *, taste_code: int, gedrueckt: Callable[[int], bool], andere: Callable[[], bool],
                 auf_druck: Callable[[], Any], auf_los: Callable[[], Any], auf_abbruch: Callable[[str], Any],
                 auf_stopp: Callable[[], Any], uhr: Callable[[], float] = time.monotonic) -> None:
        self._code = taste_code
        self._gedrueckt = gedrueckt
        self._andere = andere
        self._auf_druck = auf_druck
        self._auf_los = auf_los
        self._auf_abbruch = auf_abbruch
        self._auf_stopp = auf_stopp
        self._uhr = uhr
        # Als wären beide schon unten: Eine beim Start gehaltene Taste zählt so erst nach dem Loslassen.
        self._unten = True
        self._esc_unten = True
        self._seit: float | None = None             # Beginn der laufenden Aufnahme
        self._esc_davor: float | None = None        # erster Druck eines möglichen Paars

    def takt(self) -> None:
        jetzt = self._uhr()
        self._esc(jetzt)        # zuerst: Anhalten soll nicht auf das Öffnen des Mikrofons warten
        self._halten(jetzt)

    def _esc(self, jetzt: float) -> None:
        vorher, self._esc_unten = self._esc_unten, self._gedrueckt(_ESC)
        if vorher or not self._esc_unten:
            return
        davor, self._esc_davor = self._esc_davor, jetzt
        if davor is not None and jetzt - davor <= ESC_FENSTER_S:
            self._esc_davor = None
            self._rufe(self._auf_stopp)

    def _halten(self, jetzt: float) -> None:
        vorher, self._unten = self._unten, self._gedrueckt(self._code)
        if self._unten and not vorher:
            # Scheitert der Aufruf, läuft keine Aufnahme, also gibt es auch nichts loszulassen. Gezählt wird erst
            # ab seinem Ende: Öffnet das Mikrofon langsam, würde sonst aus einem Antippen eine Aufnahme.
            if self._rufe(self._auf_druck):
                jetzt = self._seit = self._uhr()
        if self._seit is None:
            return
        dauer = jetzt - self._seit
        if dauer >= HOECHSTDAUER_S:
            self._ende(self._auf_abbruch, "zu_lang")
        elif not self._unten:
            if dauer >= MINDESTDAUER_S:
                self._ende(self._auf_los)
            else:
                self._ende(self._auf_abbruch, "zu_kurz")
        elif self._andere():
            self._ende(self._auf_abbruch, "kombination")

    def _ende(self, funktion: Callable[..., Any], *angaben: str) -> None:
        self._seit = None               # vor dem Aufruf: Scheitert er, zählt trotzdem erst der nächste Druck
        self._rufe(funktion, *angaben)

    def _rufe(self, funktion: Callable[..., Any], *angaben: str) -> bool:
        """Ein Fehler darf den Faden nicht beenden, sonst wäre auch das Anhalten per Esc tot."""
        try:
            funktion(*angaben)
        except Exception as fehler:
            LOG.warning("Aufruf nach Tastendruck gescheitert (%s)", type(fehler).__name__)
            return False
        return True


def windows_tasten(taste_code: int) -> tuple[Callable[[int], bool], Callable[[], bool]]:
    """``gedrueckt`` und ``andere`` für den ``TastenWaechter``. Auch Maustasten zählen als andere
    Taste, aber nur neben der rechten Strg."""
    lesen = ctypes.WinDLL("user32").GetAsyncKeyState
    lesen.argtypes = [ctypes.c_int]
    lesen.restype = ctypes.c_short
    codes = [code for code in range(0x01, 0xFF) if code not in (taste_code, _STRG, _ESC)]

    def gedrueckt(code: int) -> bool:
        return bool(lesen(code) & _UNTEN)

    def andere() -> bool:
        return taste_code == _STRG_RECHTS and any(gedrueckt(code) for code in codes)

    return gedrueckt, andere
