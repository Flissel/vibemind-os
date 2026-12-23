"""Aufnahme über das Mikrofon, nur im Arbeitsspeicher und höchstens eine Minute.

``Mikrofon`` ist die Schnittstelle, ``SounddeviceMikrofon`` die Umsetzung, ``KeinMikrofon`` steht dort, solange
der Schalter aus ist. ``sounddevice`` wird erst beim ersten Aufnehmen geladen. Jeder Fehler wird ein
``AufnahmeFehler`` mit einem Satz für den Betreiber; danach geht ein neuer Versuch.

Ungetestet: das echte Gerät. Die Tests setzen einen nachgebauten Strom ein und öffnen kein Mikrofon.
"""
from __future__ import annotations

import logging
import threading
import time
from contextlib import suppress
from typing import Any, Callable, Protocol

import numpy

LOG = logging.getLogger("desktop.sprache.aufnahme")

ABTASTRATE = 16000
AUSBLEIBEN_S = 0.5      # Blöcke kommen alle paar Hundertstel; so lange ohne heißt: Das Gerät liefert nicht mehr

_LUECKEN = "Die Aufnahme hat Lücken. Bitte noch einmal sprechen."
_STUMM = "Vom Mikrofon kommt kein Ton. Bitte den Anschluss prüfen und noch einmal sprechen."


class AufnahmeFehler(Exception):
    """Es kann nicht aufgenommen werden; der Text darf angezeigt werden."""


class Mikrofon(Protocol):
    def beginnen(self) -> None: ...

    def beenden(self) -> numpy.ndarray: ...     # float32, mono, mit ABTASTRATE

    def verwerfen(self) -> None: ...


class KeinMikrofon:
    def beginnen(self) -> None:
        raise AufnahmeFehler("Das Mikrofon ist ausgeschaltet. Zum Einschalten VIBEMIND_SPRACHE_MIKROFON=1 setzen "
                             "und den Sprachdienst neu starten.")

    def beenden(self) -> numpy.ndarray:
        raise AufnahmeFehler("Es läuft keine Aufnahme.")

    def verwerfen(self) -> None:
        pass


class _Puffer:
    """Ton einer einzigen Aufnahme. Jede bekommt ihren eigenen: Ein später Block der vorigen landet nie in ihr."""

    def __init__(self, hoechstens: int) -> None:
        self._sperre = threading.Lock()         # nimm läuft im Ton-Faden
        self._platz = hoechstens
        self._bloecke: list[numpy.ndarray] = []
        self._letzter: float | None = None      # wann zuletzt etwas kam
        self._mangel: str | None = None
        self._zu = False

    def laeuft(self) -> None:
        """Ab jetzt müssen Blöcke kommen. Das Öffnen selbst darf dauern, etwa bei Funk-Kopfhörern."""
        with self._sperre:
            if self._letzter is None:
                self._letzter = time.monotonic()

    def nimm(self, indata: numpy.ndarray, frames: int, zeit: Any, status: Any) -> None:
        with self._sperre:
            if self._zu:
                return
            self._pruefe_pause()
            self._letzter = time.monotonic()
            if status:      # Es fehlt Ton. Ein verlorenes „nicht“ machte aus dem Satz einen anderen Auftrag.
                self._mangel = _LUECKEN
            if self._platz > 0:
                block = indata[:self._platz, 0].copy()      # der Speicher gehört dem Gerät
                self._bloecke.append(block)
                self._platz -= len(block)

    def entnehmen(self) -> tuple[list[numpy.ndarray], str | None]:
        """Die Blöcke und, falls die Aufnahme nichts taugt, warum. Danach ist der Puffer leer und bleibt es."""
        with self._sperre:
            self._pruefe_pause()
            self._zu = True
            bloecke, self._bloecke = self._bloecke, []
            return bloecke, self._mangel or (None if bloecke else _STUMM)

    def _pruefe_pause(self) -> None:
        if self._letzter is not None and time.monotonic() - self._letzter > AUSBLEIBEN_S:
            self._mangel = self._mangel or _STUMM


def _sounddevice_strom(**angaben: Any) -> Any:
    import sounddevice      # erst hier: Der Import sucht schon nach Geräten

    return sounddevice.InputStream(**angaben)


class SounddeviceMikrofon:
    def __init__(self, *, stream_fabrik: Callable[..., Any] | None = None, hoechstens_s: float = 60.0) -> None:
        self._fabrik = stream_fabrik or _sounddevice_strom
        self._hoechstens = round(hoechstens_s * ABTASTRATE)
        # Für Öffnen und Schließen. Der Ton-Faden nimmt sie nie: Das Schließen wartet auf ihn, sonst stünden beide.
        self._sperre = threading.Lock()
        self._strom: Any = None
        self._puffer = _Puffer(0)

    def beginnen(self) -> None:
        with self._sperre:
            self._verwerfen()       # nie zwei offene Ströme
            puffer = _Puffer(self._hoechstens)
            strom = None
            try:
                strom = self._fabrik(samplerate=ABTASTRATE, channels=1, dtype="float32", callback=puffer.nimm)
                strom.start()
            except Exception as fehler:     # Paket, Gerät oder Freigabe: für den Betreiber dasselbe
                LOG.warning("Mikrofon nicht geöffnet (%s)", type(fehler).__name__)
                if strom is not None:
                    with suppress(Exception):
                        strom.close()
                raise AufnahmeFehler("Das Mikrofon lässt sich nicht öffnen. Bitte prüfen, ob es angeschlossen und "
                                     "in Windows für Programme freigegeben ist.") from fehler
            puffer.laeuft()
            self._strom, self._puffer = strom, puffer

    def beenden(self) -> numpy.ndarray:
        with self._sperre:
            if self._strom is None:
                raise AufnahmeFehler("Es läuft keine Aufnahme.")
            bloecke, mangel = self._puffer.entnehmen()
            self._schliessen()
            if mangel:
                raise AufnahmeFehler(mangel)
            return numpy.concatenate(bloecke)

    def verwerfen(self) -> None:
        with self._sperre:
            self._verwerfen()

    def _verwerfen(self) -> None:
        if self._strom is not None:
            self._puffer.entnehmen()
            self._schliessen()

    def _schliessen(self) -> None:
        strom, self._strom = self._strom, None      # zuerst: Auch nach einem Fehler geht ein neuer Versuch
        try:
            strom.close(ignore_errors=False)        # hält auch an; ohne die Angabe verschluckt sounddevice Fehler
        except Exception as fehler:
            LOG.warning("Mikrofon nicht geschlossen (%s)", type(fehler).__name__)
            raise AufnahmeFehler("Das Mikrofon ließ sich nicht richtig schließen. Bitte noch einmal "
                                 "versuchen.") from fehler
