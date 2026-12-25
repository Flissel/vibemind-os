"""Erkennen über einen Dienst: Die Aufnahme verlässt den PC. Kommt nichts Brauchbares zurück, erkennt der PC selbst.

``DienstErkenner`` schickt je Satz den Ton an die eingestellte Adresse und wirft ``DienstNicht``, wenn das nicht
klappt. ``MitRueckfall`` fängt das, schreibt den Grund in einem Satz ins Log und lässt den lokalen Erkenner ran.
Der Schlüssel wird je Satz aus seiner Datei gelesen und steht nur im Kopf der Anfrage, nie in Log, Ausnahme oder
Darstellung. Wie bei Whisper steht der erkannte Satz nie im Log. Die Form von Anfrage und Antwort kennt ``dienstform``.
"""
from __future__ import annotations

import http.client
import json
import logging
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Mapping

from . import dienstform
from .dienstform import SCHLUESSEL_KOPF, FormFehler
from .erkenner import Erkannt, Erkenner

if TYPE_CHECKING:
    import numpy

LOG = logging.getLogger("desktop.sprache.erkenner_dienst")

HOECHSTENS_BYTES = 1024 * 1024           # eine Antwort ist ein Satz; mehr ist keine Antwort auf diese Frage
KEIN_SCHLUESSEL = "kein Schlüssel für den Dienst"
NICHT_LESBAR = "die Antwort des Dienstes ist nicht lesbar"

# url, Köpfe, Körper, Frist in Sekunden; gibt den Körper der Antwort oder wirft DienstNicht
Senden = Callable[[str, Mapping[str, str], bytes, float], bytes]


class DienstNicht(Exception):
    """Der Dienst hat diesen Satz nicht erkannt. ``grund`` ist ein Halbsatz ohne Text, Schlüssel oder Adresse."""

    def __init__(self, grund: str) -> None:
        super().__init__(grund)
        self.grund = grund


class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    """Eine Umleitung trüge Schlüssel und Ton anderswohin. Ohne neue Anfrage endet sie als HTTPError mit 3xx."""

    def redirect_request(self, *_: object, **__: object) -> None:
        return None


# Ohne Vermittler aus der Umgebung: Sonst bestimmte eine Variable, über welchen Rechner der Schlüssel geht.
_OEFFNER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _KeineUmleitung())


def _senden(url: str, koepfe: Mapping[str, str], koerper: bytes, frist_s: float) -> bytes:
    anfrage = urllib.request.Request(url, data=koerper, headers=dict(koepfe), method="POST")
    # Jede Ausnahme hier ohne Kette (from None): In ihr stünden Adresse und Anfrage samt Schlüssel.
    try:
        with _OEFFNER.open(anfrage, timeout=frist_s) as antwort:
            daten = antwort.read(HOECHSTENS_BYTES + 1)
    except urllib.error.HTTPError as fehler:
        code = int(fehler.code)
        fehler.close()                   # den Körper nie lesen: Dort kann alles Mögliche stehen
        if 300 <= code < 400:
            raise DienstNicht("der Dienst leitet um") from None
        raise DienstNicht(f"der Dienst antwortet mit {code}") from None
    except urllib.error.URLError as fehler:
        if isinstance(fehler.reason, TimeoutError):
            raise DienstNicht(f"keine Antwort in {frist_s:.1f} s") from None
        raise DienstNicht(f"der Dienst ist nicht erreichbar ({type(fehler.reason).__name__})") from None
    except TimeoutError:
        raise DienstNicht(f"keine Antwort in {frist_s:.1f} s") from None
    except http.client.HTTPException:
        raise DienstNicht(NICHT_LESBAR) from None
    except OSError as fehler:
        raise DienstNicht(f"der Dienst ist nicht erreichbar ({type(fehler).__name__})") from None
    if len(daten) > HOECHSTENS_BYTES:
        raise DienstNicht("die Antwort des Dienstes ist zu lang")
    return daten


def _pcm(ton: numpy.ndarray) -> bytes:
    """float32 von -1 bis 1 zu 16 Bit little-endian. Was darüber hinausgeht, wird abgeschnitten, nicht umgeklappt."""
    import numpy as np

    werte = np.nan_to_num(np.asarray(ton, dtype=np.float32), nan=0.0, posinf=1.0, neginf=-1.0)
    return np.round(np.clip(werte, -1.0, 1.0) * 32767).astype("<i2").tobytes()


class DienstErkenner:
    """Jeder Satz ist eine Anfrage. Nichts wird zwischengespeichert, auch der Schlüssel nicht."""

    def __init__(self, url: str, modell: str, schluessel_datei: Path | None, frist_s: float, *,
                 uhr: Callable[[], float] = time.monotonic, senden: Senden | None = None) -> None:
        self._url, self._modell, self._datei, self._frist_s = url, modell, schluessel_datei, frist_s
        self._uhr = uhr
        self._senden = senden or _senden

    def stand(self) -> str:
        return "bereit" if self.schluessel_da() else "kein schluessel"

    def schluessel_da(self) -> bool:
        return self._schluessel() is not None

    def _schluessel(self) -> str | None:
        """Je Satz neu: So wirkt ein neuer Schlüssel ohne Neustart, und ein entfernter wirkt nicht weiter."""
        if self._datei is None:
            return None
        try:
            text = self._datei.read_text(encoding="utf-8").strip()
        except (OSError, ValueError):    # ValueError: falsche Kodierung oder unmöglicher Pfad
            return None
        if text.startswith("\ufeff"):
            text = text[1:].strip()
        # Ein Kopf trägt nur sichtbare ASCII-Zeichen. Leerraum darin heißt: Da stehen zwei Dinge oder ein Rest.
        if not text or not text.isascii() or not text.isprintable() or any(z.isspace() for z in text):
            return None
        return text

    def erkenne(self, ton: numpy.ndarray) -> Erkannt:
        beginn = self._uhr()
        schluessel = self._schluessel()
        if schluessel is None:
            raise DienstNicht(KEIN_SCHLUESSEL)
        koepfe, koerper = dienstform.anfrage(_pcm(ton), self._modell)
        roh = self._mit_frist({**koepfe, SCHLUESSEL_KOPF: schluessel}, koerper)
        try:
            antwort = dienstform.antwort(json.loads(roh))
        except (ValueError, RecursionError, FormFehler):     # ValueError: kein JSON oder keine Kodierung
            raise DienstNicht(NICHT_LESBAR) from None
        erkannt = Erkannt(text=antwort.text, sprache=antwort.sprache, sicherheit=antwort.sicherheit,
                          kein_ton=antwort.kein_ton, geraten=antwort.sprache, anteil=antwort.anteil,
                          dauer_s=self._uhr() - beginn, durchgaenge=1, ort="dienst")
        # Nur Messwerte, nie der Satz, wie beim lokalen Erkenner.
        LOG.info("Erkannt: ton=%.1fs sprache=%s sicherheit=%.2f kein_ton=%.2f ort=dienst dauer=%.2fs",
                 len(ton) / 16000, erkannt.sprache, erkannt.sicherheit, erkannt.kein_ton, erkannt.dauer_s)
        return erkannt

    def _mit_frist(self, koepfe: Mapping[str, str], koerper: bytes) -> bytes:
        """Die Frist gilt streng: Die Zeitgrenze des Sockets gilt je Schritt, ein zäher Dienst bliebe darunter."""
        ergebnis: list[bytes | BaseException] = []

        def lauf() -> None:
            try:
                ergebnis.append(self._senden(self._url, koepfe, koerper, self._frist_s))
            except BaseException as fehler:      # im Faden des Satzes geworfen, nicht hier
                ergebnis.append(fehler)

        faden = threading.Thread(target=lauf, name="sprache-dienst", daemon=True)
        faden.start()
        faden.join(self._frist_s)
        if not ergebnis:                         # der Faden endet von selbst, spätestens mit der Zeitgrenze des Sockets
            raise DienstNicht(f"keine Antwort in {self._frist_s:.1f} s")
        (wert,) = ergebnis
        if isinstance(wert, BaseException):
            raise wert
        return wert


class MitRueckfall:
    """Erst der Dienst, und wenn der nicht kann, der PC. Je Satz höchstens eine Warnung."""

    def __init__(self, dienst: Erkenner, lokal: Erkenner) -> None:
        self.dienst, self.lokal = dienst, lokal

    def stand(self) -> str:
        """Der des PCs: Er erkennt, wenn alles andere scheitert."""
        return self.lokal.stand()

    def erkenne(self, ton: numpy.ndarray) -> Erkannt:
        try:
            return self.dienst.erkenne(ton)
        except DienstNicht as fehler:
            grund = fehler.grund
        except Exception as fehler:      # nur die Art: Der Text einer fremden Ausnahme kann alles enthalten
            grund = f"unerwarteter Fehler ({type(fehler).__name__})"
        # nach dem except: Die Ausnahme hält sonst den Ton fest, während der PC rechnet
        LOG.warning("Der PC erkennt diesen Satz selbst: %s.", grund)
        return self.lokal.erkenne(ton)
