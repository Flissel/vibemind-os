"""Browser-Brücke am PC: die eine Stelle, die entscheidet, ob ein Aufruf laufen darf (nur Standardbibliothek).

``Erlaubnis.entscheiden`` prüft einen Aufruf (eingeordnete Befehle samt Zweck). Klicken und Tippen (Klasse
``handeln``) laufen nur, wenn die Einstellung sie einschaltet, und immer erst nach Bestätigung am PC. Lesen und
Öffnen brauchen ebenfalls eine Bestätigung; „15 Minuten erlauben“ gibt sie für diese Zeit frei, nur für die Rechner,
die dabei gezeigt wurden, und nie für ``handeln``. Gefragt wird über ``fragen``; im Betrieb ist das
``fragen_im_prozess``, das ``pcb_fenster.py`` als eigenen Prozess startet. Alles, was keine klare Antwort ist, gilt
als ``keine_antwort`` und erlaubt nichts.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal, Sequence

from pcb_befehle import Befehl

FENSTER_FRIST_S = 60.0
FREIGABE_DAUER_S = 900.0
STOPP_WARTEN_S = 5.0
# Mehr als ein Wort mit Zeilenende schreibt das Fenster nie; längere Ausgaben gelten als unbekannt.
_MAX_AUSGABE_BYTES = 64

Antwort = Literal["erlauben", "erlauben_15", "ablehnen", "keine_antwort"]
_ANTWORTEN: frozenset[str] = frozenset({"erlauben", "erlauben_15", "ablehnen", "keine_antwort"})

_WINDOWS = sys.platform == "win32"


@dataclass(frozen=True)
class Anfrage:
    zweck: str
    befehle: tuple[str, ...]
    ziele: tuple[str, ...]
    mit_dauer: bool


@dataclass(frozen=True)
class Entscheid:
    erlaubt: bool
    art: str
    meldung: str


_ERLAUBT = Entscheid(True, "erlaubt", "")
_ABGELEHNT = Entscheid(False, "abgelehnt", "Am PC abgelehnt.")
_KEINE_ANTWORT = Entscheid(False, "keine_antwort",
                           "Am PC hat niemand bestätigt. Die Brücke geht nur, wenn jemand am PC sitzt.")
_NICHT_ERLAUBT = Entscheid(False, "nicht_erlaubt", "Klicken und Tippen ist über die Brücke noch ausgeschaltet.")


class Erlaubnis:
    """Entscheidet je Aufruf; merkt sich nur die laufende 15-Minuten-Freigabe: Frist und freigegebene Rechner."""

    def __init__(self, fragen: Callable[[Anfrage], str], *, handeln_an: Callable[[], bool],
                 uhr: Callable[[], float] = time.monotonic) -> None:
        self._fragen = fragen
        self._handeln_an = handeln_an
        self._uhr = uhr
        self._sperre = threading.Lock()
        self._freigabe_bis: float | None = None
        self._freigabe_ziele: frozenset[str] = frozenset()

    def entscheiden(self, befehle: Sequence[Befehl], zweck: str) -> Entscheid:
        handeln = any(b.klasse == "handeln" for b in befehle)
        if handeln and not self._handeln_an():
            return _NICHT_ERLAUBT
        ziele = tuple(dict.fromkeys(b.ziel for b in befehle if b.ziel))
        # Regel 2: ohne ``handeln`` und nur Rechner, die beim Freigeben gezeigt wurden. Ein Aufruf ohne ``goto``
        # bleibt im Arbeits-Tab, der nur über freigegebene ``goto`` dorthin kam. Grenze: Weiterleitungen der Seite
        # selbst (Redirects, Links, Skripte) sieht diese Stelle nicht.
        if not handeln:
            laufend = self._laufende_ziele()
            if laufend is not None and set(ziele) <= laufend:
                return _ERLAUBT
        mit_dauer = not handeln
        anfrage = Anfrage(zweck=zweck, befehle=tuple(b.text for b in befehle), ziele=ziele, mit_dauer=mit_dauer)
        try:
            antwort = self._fragen(anfrage)
        except Exception:  # noqa: BLE001 - jede Störung beim Fragen heißt: niemand hat bestätigt
            return _KEINE_ANTWORT
        if antwort == "erlauben":
            return _ERLAUBT
        if antwort == "erlauben_15":
            if mit_dauer:
                with self._sperre:
                    laufend = self._laufende_ziele_gesperrt() or frozenset()
                    self._freigabe_ziele = laufend | frozenset(ziele)
                    self._freigabe_bis = self._uhr() + FREIGABE_DAUER_S
            return _ERLAUBT
        if antwort == "ablehnen":
            with self._sperre:
                self._freigabe_bis, self._freigabe_ziele = None, frozenset()
            return _ABGELEHNT
        return _KEINE_ANTWORT

    def _laufende_ziele(self) -> frozenset[str] | None:
        with self._sperre:
            return self._laufende_ziele_gesperrt()

    def _laufende_ziele_gesperrt(self) -> frozenset[str] | None:
        """Freigegebene Rechner, wenn eine Freigabe läuft, sonst ``None``; bei Ablauf wird alles geleert."""
        if self._freigabe_bis is None:
            return None
        if self._uhr() >= self._freigabe_bis:
            self._freigabe_bis, self._freigabe_ziele = None, frozenset()
            return None
        return self._freigabe_ziele


def einstellung_handeln(datei: Path) -> bool:
    """Wahr nur, wenn ``datei`` lesbares JSON mit ``"handeln": true`` ist; fehlt sie oder ist sie kaputt: falsch."""
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return False
    return isinstance(daten, dict) and daten.get("handeln") is True


def _baum_beenden(prozess: subprocess.Popen[bytes]) -> None:
    """Beendet den Prozess samt Kindern: unter Windows ``taskkill /T /F`` als Liste ohne Shell (wie ``pcb_kind``)."""
    if prozess.poll() is not None:  # nur Lebende: eine tote PID kann schon neu vergeben sein
        return
    if not _WINDOWS:
        prozess.kill()
        return
    try:
        subprocess.run(["taskkill", "/PID", str(prozess.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=STOPP_WARTEN_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        prozess.kill()


def fragen_im_prozess(anfrage: Anfrage, *, befehl: Sequence[str], frist_s: float = FENSTER_FRIST_S,
                      nachlauf_s: float = 5.0) -> str:
    """Startet ``befehl``, gibt ihm die Anfrage als eine JSON-Zeile und liest ein Antwortwort zurück.

    Wartet höchstens ``frist_s + nachlauf_s`` Sekunden; danach wird der Prozess samt Kindern beendet. Zeitablauf,
    Exit-Code ungleich 0, Startfehler sowie leere oder unbekannte Ausgabe ergeben ``"keine_antwort"``.
    """
    zeile = json.dumps({"zweck": anfrage.zweck, "befehle": list(anfrage.befehle), "ziele": list(anfrage.ziele),
                        "mit_dauer": anfrage.mit_dauer, "frist_s": float(frist_s)}) + "\n"
    # Das Fenster braucht eine Oberfläche, aber keine Konsole; eigene Prozessgruppe wie in ``pcb_kind``.
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if _WINDOWS else 0
    try:
        prozess = subprocess.Popen(list(befehl), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, close_fds=True, creationflags=flags)
    except (OSError, ValueError):
        return "keine_antwort"
    try:
        ausgabe, _ = prozess.communicate(zeile.encode("ascii"), timeout=frist_s + nachlauf_s)
    except subprocess.TimeoutExpired:
        _baum_beenden(prozess)
        try:
            prozess.communicate(timeout=STOPP_WARTEN_S)
        except subprocess.TimeoutExpired:
            prozess.kill()
        return "keine_antwort"
    except BaseException:
        _baum_beenden(prozess)
        raise
    if prozess.returncode != 0 or len(ausgabe) > _MAX_AUSGABE_BYTES:
        return "keine_antwort"
    try:
        wort = ausgabe.decode("ascii").strip()
    except UnicodeDecodeError:
        return "keine_antwort"
    return wort if wort in _ANTWORTEN else "keine_antwort"
