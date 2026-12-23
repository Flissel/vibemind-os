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
GESTOERT_ANTEIL = 0.1   # so viele Blöcke dürfen einen Status tragen, denn ein einzelner Überlauf kommt vor

_LUECKEN = "Die Aufnahme hat Lücken. Bitte noch einmal sprechen."
_STUMM = "Vom Mikrofon kommt kein Ton. Bitte den Anschluss prüfen und noch einmal sprechen."
_SCHLIESSEN = "Das Mikrofon ließ sich nicht richtig schließen. Bitte noch einmal versuchen."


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
        self._letzter: float | None = None      # wann zuletzt etwas kam; None: es muss gerade nichts kommen
        self._gestoert = 0
        self._luecke = False
        self._verstummt = False
        self._zu = False

    def laeuft(self) -> None:
        """Ab jetzt müssen Blöcke kommen. Das Öffnen selbst darf dauern, etwa bei Funk-Kopfhörern."""
        with self._sperre:
            if self._letzter is None:
                self._letzter = time.monotonic()

    def nimm(self, indata: numpy.ndarray, frames: int, zeit: Any, status: Any) -> None:
        with self._sperre:
            if self._zu or self._platz <= 0:
                self._letzter = time.monotonic()
                return
            # Fehlt Ton, taugt der Satz nichts: Ein verlorenes „nicht“ machte daraus einen anderen Auftrag.
            self._luecke = self._luecke or self._pause()
            self._letzter = time.monotonic()
            self._gestoert += bool(status)
            block = indata[:self._platz, 0].copy()      # der Speicher gehört dem Gerät
            self._bloecke.append(block)
            self._platz -= len(block)

    def endet(self) -> bool:
        """Vor dem Anhalten: Kommt schon länger nichts mehr? Der Rest, den das Anhalten bringt, ändert daran nichts."""
        with self._sperre:
            self._verstummt = self._pause()
            self._letzter = None
            return self._verstummt

    def entnehmen(self) -> tuple[list[numpy.ndarray], str | None]:
        """Die Blöcke und, falls die Aufnahme nichts taugt, warum. Danach ist der Puffer leer und bleibt es."""
        with self._sperre:
            self._zu = True
            bloecke, self._bloecke = self._bloecke, []
            if self._verstummt or not bloecke:
                return bloecke, _STUMM
            if self._luecke or self._gestoert > GESTOERT_ANTEIL * len(bloecke):
                return bloecke, _LUECKEN
            return bloecke, None

    def _pause(self) -> bool:
        return self._letzter is not None and time.monotonic() - self._letzter > AUSBLEIBEN_S


class _Sounddevice:
    """Der Strom aus ``sounddevice``. Das Paket liest die Geräteliste nur beim Initialisieren: Ein später oder neu
    angestecktes Mikrofon fände es sonst erst nach einem Neustart des Dienstes."""

    def __init__(self) -> None:
        self._veraltet = False

    def vergessen(self) -> None:
        """Vor dem nächsten Strom die Geräte neu suchen. Nicht jedes Mal, denn das kostet Zeit beim Öffnen."""
        self._veraltet = True

    def strom(self, **angaben: Any) -> Any:
        """Nur rufen, wenn kein Strom offen ist: Das Beenden von PortAudio risse ihn mit."""
        import sounddevice      # erst hier: Der Import sucht schon nach Geräten

        if self._veraltet:
            if sounddevice._initialized:        # 0, wenn beim vorigen Versuch nur das Beenden gelang
                sounddevice._terminate()
            sounddevice._initialize()
            self._veraltet = False
        return sounddevice.InputStream(**angaben)


class SounddeviceMikrofon:
    def __init__(self, *, stream_fabrik: Callable[..., Any] | None = None, hoechstens_s: float = 60.0) -> None:
        self._geraete = _Sounddevice()
        self._fabrik = stream_fabrik or self._geraete.strom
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
                self._geraete.vergessen()
                raise AufnahmeFehler("Das Mikrofon lässt sich nicht öffnen. Bitte prüfen, ob es angeschlossen und "
                                     "in Windows für Programme freigegeben ist.") from fehler
            puffer.laeuft()
            self._strom, self._puffer = strom, puffer

    def beenden(self) -> numpy.ndarray:
        with self._sperre:
            if self._strom is None:
                raise AufnahmeFehler("Es läuft keine Aufnahme.")
            strom, self._strom = self._strom, None      # zuerst: Auch nach einem Fehler geht ein neuer Versuch
            self._puffer.endet()
            fehler = _versuche(strom.stop)              # liefert noch den letzten Block
            bloecke, mangel = self._puffer.entnehmen()
            fehler = _versuche(strom.close) or fehler
            if fehler or mangel == _STUMM:
                self._geraete.vergessen()
            if fehler or mangel:
                raise AufnahmeFehler(mangel or _SCHLIESSEN) from fehler
            return numpy.concatenate(bloecke)

    def verwerfen(self) -> None:
        with self._sperre:
            self._verwerfen()

    def _verwerfen(self) -> None:
        if self._strom is None:
            return
        strom, self._strom = self._strom, None
        verstummt = self._puffer.endet()
        self._puffer.entnehmen()
        fehler = _versuche(strom.stop)
        fehler = _versuche(strom.close) or fehler
        if fehler or verstummt:
            self._geraete.vergessen()
        if fehler:
            raise AufnahmeFehler(_SCHLIESSEN) from fehler


def _versuche(ende: Callable[..., Any]) -> Exception | None:
    """``stop`` oder ``close``. Der Fehler kommt zurück, statt zu fliegen: Auf ``stop`` folgt immer ``close``."""
    try:
        ende(ignore_errors=False)       # ohne die Angabe verschluckt sounddevice Fehler
    except Exception as fehler:
        LOG.warning("Mikrofon nicht richtig geschlossen (%s)", type(fehler).__name__)
        return fehler
    return None
