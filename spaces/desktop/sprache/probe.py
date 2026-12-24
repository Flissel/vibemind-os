"""Probe von Hand: Was macht der Sprachdienst aus einer Tondatei oder einem Satz?

``python -m spaces.desktop.sprache.probe (--wav DATEI | --text SATZ) [--uebergeben]``

Braucht weder Mikrofon noch laufenden Dienst. Ohne ``--uebergeben`` geht nichts hinaus. Mit der Angabe wird der Satz
wie ein gesprochener an die Leitstelle übergeben und bis zum Bericht verfolgt; Strg+C lässt sie anhalten.

Rückgabe: 0 erledigt, 1 nicht verstanden, abgelehnt oder nicht fertig geworden, 2 falscher Aufruf.
"""
from __future__ import annotations

import argparse
import signal
import sys
import time
import wave
from typing import Any, Callable, Sequence

import numpy

from .ablauf import ABGELEHNT, GEHIRN_WEG_S, HOECHSTENS_ZEICHEN, NOT_AUS_FREMD, befehl, reagiert_nicht
from .aufnahme import ABTASTRATE
from .einstellungen import Einstellungen, EinstellungsFehler, laden
from .erkenner import Erkannt, ErkennerFehler, WhisperErkenner, unsinn
from .konsole import druckbar
from .uebergabe import Klient, LeitstelleSagtNein, LeitstelleWeg, not_aus_setzen

ABFRAGE_S = 1.0
RATEN = (4000, 384000)      # was darunter oder darüber im Kopf steht, ist ein Schaden und keine Abtastrate


class ProbenFehler(Exception):
    """Die Datei taugt nicht; der Text darf angezeigt werden."""


def wav_lesen(pfad: str) -> numpy.ndarray:
    """Der Ton, wie ihn auch das Mikrofon liefert: float32, mono, mit ``ABTASTRATE``."""
    try:
        with wave.open(pfad, "rb") as datei:
            kanaele, breite, rate = datei.getnchannels(), datei.getsampwidth(), datei.getframerate()
            roh = datei.readframes(datei.getnframes())
    except OSError:
        raise ProbenFehler("Die Datei lässt sich nicht lesen. Bitte den Pfad prüfen.") from None
    except (wave.Error, EOFError, RuntimeError):        # RuntimeError: falsche Längen im Kopf
        raise ProbenFehler("Das ist keine lesbare WAV-Datei. Gebraucht wird WAV mit 16 Bit PCM.") from None
    if breite != 2:
        raise ProbenFehler(f"Die Datei hat {8 * breite} Bit je Wert. Gebraucht wird WAV mit 16 Bit PCM.")
    if not RATEN[0] <= rate <= RATEN[1]:
        raise ProbenFehler("Die Datei nennt eine unmögliche Abtastrate. Vermutlich ist sie beschädigt.")
    werte = numpy.frombuffer(roh[:len(roh) // (2 * kanaele) * 2 * kanaele], dtype="<i2")
    ton = werte.reshape(-1, kanaele).mean(axis=1) / 32768.0
    laenge = round(len(ton) * ABTASTRATE / rate)
    if laenge == 0:
        raise ProbenFehler("Die Datei enthält keinen Ton.")
    if rate != ABTASTRATE:
        # Über das Spektrum: Was die neue Rate nicht fasst, fällt weg, statt als falscher Ton wiederzukommen.
        ton = numpy.fft.irfft(numpy.fft.rfft(ton)[:laenge // 2 + 1], n=laenge) * (laenge / len(ton))
    return ton.astype("float32")


def main(argv: Sequence[str] | None = None) -> int:
    zerlegen = argparse.ArgumentParser(prog="python -m spaces.desktop.sprache.probe",
                                       description="Zeigt, was der Sprachdienst versteht. Übergibt nur auf Wunsch.")
    quelle = zerlegen.add_mutually_exclusive_group(required=True)
    quelle.add_argument("--wav", metavar="DATEI", help="WAV mit 16 Bit PCM erkennen")
    quelle.add_argument("--text", metavar="SATZ", help="diesen Satz nehmen, ohne Erkennung")
    zerlegen.add_argument("--uebergeben", action="store_true", help="den Satz an die Leitstelle im Gehirn übergeben")
    angaben = zerlegen.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")    # umgeleitet kennt Windows nicht jede Schrift
    try:
        einstellungen = laden()
        erkannt = (_erkennen(angaben.wav, einstellungen) if angaben.wav is not None
                   else Erkannt(angaben.text, "", 0.0, 0.0))
        text = " ".join(erkannt.text.split())
        was, grund = befehl(text), unsinn(erkannt)
        print(f"Text:       {druckbar(text)}")
        if grund is not None and was != "stopp":        # wie im Dienst: Ein Stopp gilt auch undeutlich
            print(f"Urteil:     verworfen ({grund})")
            return 1
        if was != "stopp" and len(text) > HOECHSTENS_ZEICHEN:
            print(f"Urteil:     verworfen (zu_lang): höchstens {HOECHSTENS_ZEICHEN} Zeichen")
            return 1
        if was is not None:
            print(f"Urteil:     Zuruf ({was}), kein Auftrag. Zurufe übergibt die Probe nicht.")
            return 1 if angaben.uebergeben else 0
        print("Urteil:     brauchbar als Auftrag")
        if not angaben.uebergeben:
            print("Nichts übergeben. Dafür gibt es --uebergeben.")
            return 0
    except (EinstellungsFehler, ProbenFehler) as fehler:
        return _fehler(str(fehler), 2)
    except ErkennerFehler as fehler:
        return _fehler(str(fehler))
    except KeyboardInterrupt:
        return _fehler("Abgebrochen, nichts übergeben.")
    return _uebergeben(Klient(einstellungen.brain_url, einstellungen.schluessel), text)


def _fehler(text: str, rueckgabe: int = 1) -> int:
    print(text, file=sys.stderr)
    return rueckgabe


def _erkennen(pfad: str, einstellungen: Einstellungen) -> Erkannt:
    ton = wav_lesen(pfad)
    beginn = time.perf_counter()
    try:
        erkannt = WhisperErkenner(einstellungen.modell, sprache=einstellungen.sprache,
                                  geraet=einstellungen.geraet).erkenne(ton)
    except ErkennerFehler:
        raise
    except Exception as fehler:
        raise ErkennerFehler(f"Beim Erkennen ist ein Fehler aufgetreten ({type(fehler).__name__}).") from fehler
    dauer = time.perf_counter() - beginn
    print(f"Dauer:      {len(ton) / ABTASTRATE:.1f} s Ton, {dauer:.1f} s Erkennung samt Laden des Modells\n"
          f"Sprache:    {erkannt.sprache}\n"
          f"Sicherheit: {erkannt.sicherheit:.2f} (0 ist sicher, je kleiner, desto unsicherer)\n"
          f"Kein Ton:   {erkannt.kein_ton:.2f} (1 heißt: Da spricht niemand)")
    return erkannt


# --- Übergabe -------------------------------------------------------------------------------


def _uebergeben(klient: Klient, text: str) -> int:
    gewollt = False

    def strg_c(*_: Any) -> None:
        nonlocal gewollt        # nur merken: Eine Übergabe, die gerade läuft, soll erst zu Ende gehen
        gewollt = True

    vorher = signal.signal(signal.SIGINT, strg_c)
    try:
        try:
            kennung = klient.auftrag(text)["id"]
        except LeitstelleSagtNein as nein:
            return _fehler(ABGELEHNT.get(nein.grund, f"Die Leitstelle hat abgelehnt ({nein.grund})."))
        except LeitstelleWeg as weg:
            if not weg.ungewiss:
                return _fehler("Das Gehirn ist nicht erreichbar. Nichts gestartet.")
            _fehler("Das Gehirn hat nicht geantwortet. Ob die Aufgabe läuft, ist ungewiss, darum wird angehalten.")
            return halte_an(klient)
        print("Übergeben. Anhalten: Strg+C")
        try:
            stand = verfolge(klient, kennung, abbruch=lambda: gewollt, takt_s=ABFRAGE_S)
        except KeyboardInterrupt:
            return halte_an(klient)
        except (LeitstelleSagtNein, LeitstelleWeg):
            _fehler("Das Gehirn antwortet nicht mehr, darum wird angehalten.")
            return halte_an(klient)
        if stand is None:
            return _fehler("Das Gehirn kennt den Auftrag nicht mehr (neu gestartet?).")
        return 0 if stand.get("zustand") == "fertig" else 1
    finally:
        signal.signal(signal.SIGINT, vorher)


def verfolge(klient: Klient, kennung: str, *, abbruch: Callable[[], bool], takt_s: float,
             uhr: Callable[[], float] = time.monotonic, warten: Callable[[float], None] = time.sleep,
             wechsel: Callable[[Any], None] = lambda _zustand: None) -> dict[str, Any] | None:
    """Fragt einen Auftrag ab, bis er zu Ende ist, zeigt Zustand und Bericht und gibt den letzten Stand.

    ``None``: Das Gehirn kennt ihn nicht mehr. Antwortet es ``GEHIRN_WEG_S`` lang nicht, kommt die letzte Ausnahme
    durch, bei ``abbruch`` ein ``KeyboardInterrupt``. Angehalten wird hier nie. ``wechsel`` erfährt jeden neuen
    Zustand, auch den letzten, sobald er zu sehen ist.
    """
    zuletzt, zustand = uhr(), None
    while not abbruch():
        try:
            stand = klient.stand(kennung)
        except (LeitstelleSagtNein, LeitstelleWeg):
            if uhr() - zuletzt >= GEHIRN_WEG_S:
                raise
        else:
            zuletzt = uhr()
            if stand is None:
                return None
            fertig = stand.get("fertig") is True
            if stand.get("zustand") != zustand:
                zustand = stand.get("zustand")
                wechsel(zustand)
                if not fertig:
                    print("Läuft …" if zustand == "laeuft" else "Wartet …")
            if fertig:
                print(druckbar(stand.get("bericht") or "Die Aufgabe ist beendet. Ein Bericht dazu fehlt."))
                return stand
        warten(takt_s)
    raise KeyboardInterrupt


def halte_an(klient: Klient) -> int:
    """Wie im Dienst: Ohne Bestätigung der Leitstelle folgt der Not-Aus. Gibt immer 1."""
    try:
        antwort = klient.stopp()
    except (LeitstelleSagtNein, LeitstelleWeg):
        antwort = {}
    if antwort.get("ok") is True:
        print(druckbar(antwort.get("text") or "Angehalten."))
        return 1
    if not_aus_setzen():
        if reagiert_nicht(antwort):
            return _fehler(NOT_AUS_FREMD)
        return _fehler("Anhalten nicht bestätigt, darum Not-Aus gesetzt: Es wird kein Schritt mehr ausgeführt. Zum "
                       "Weitermachen die Datei STOP im Aufgaben-Ordner löschen.")
    return _fehler("Anhalten hat nicht geklappt. Bitte selbst eingreifen.")


if __name__ == "__main__":
    raise SystemExit(main())
