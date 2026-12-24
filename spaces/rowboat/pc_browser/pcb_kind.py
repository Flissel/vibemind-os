"""Browser-Brücke am PC: Kindprozess, der MCP über stdio spricht (nur Standardbibliothek).

``Kind`` startet das Browser-Programm bei Bedarf, führt den MCP-Handschlag (``initialize`` und
``notifications/initialized``) und ruft Werkzeuge über ``tools/call``. Protokoll: JSON-RPC 2.0, ein Objekt je
Zeile, UTF-8. Zeilen ohne passende ``id`` (Meldungen des Programms) werden überlesen. ``starts`` zählt die
erfolgreichen Starts; mit ``rufen(..., neu_starten=False)`` startet ``Kind`` nie einen Prozess, damit ein Aufrufer
Befehle an genau eine Instanz binden kann.

Die Frist von ``rufen`` gilt für alles zusammen: muss der Prozess erst starten, geht der Start von ihr ab.

Unter Windows startet das Kind ohne Fenster in eigener Prozessgruppe; Fehlerausgabe geht nach ``DEVNULL`` und
``close_fds=True`` verhindert, dass es fremde Handles erbt. Beendet wird über ``taskkill /T /F`` samt Enkeln.
Fehler sind ``KindFehler`` mit einer ``art``; die Nachricht nennt nur die Art, nie Inhalte. Meldet das Programm
selbst einen Fehler (``werkzeug``), steht dessen Text in ``KindFehler.text``, damit der Aufrufer ihn einordnen kann.
"""
from __future__ import annotations

import itertools
import json
import queue
import subprocess
import sys
import threading
import time
from typing import IO, Any, NoReturn, Sequence

PROTOKOLL_VERSION = "2024-11-05"
CLIENT_INFO = {"name": "pc-browser", "version": "1"}
STOPP_WARTEN_S = 5.0

_WINDOWS = sys.platform == "win32"


class KindFehler(RuntimeError):
    """Fehler beim Kindprozess; ``art`` ist ``start``, ``zeit``, ``beendet``, ``antwort`` oder ``werkzeug``."""

    def __init__(self, art: str, text: str | None = None) -> None:
        super().__init__(f"Kindprozess: {art}")
        self.art = art
        self.text = text


def _lesen(ausgabe: IO[bytes], ziel: queue.Queue[bytes | None]) -> None:
    """Lese-Thread: legt jede Ausgabezeile in die Warteschlange, am Ende ``None``."""
    try:
        for zeile in ausgabe:
            ziel.put(zeile)
    except (OSError, ValueError):
        pass
    finally:
        ziel.put(None)
        try:
            ausgabe.close()
        except OSError:
            pass


class Kind:
    """Ein Browser-Programm als Kindprozess; ``rufen`` ist für mehrere Threads sicher."""

    def __init__(self, befehl: Sequence[str], *, start_zeitlimit_s: float = 15.0) -> None:
        self._befehl = list(befehl)
        self._start_zeitlimit_s = start_zeitlimit_s
        self._sperre = threading.RLock()
        self._prozess: subprocess.Popen[bytes] | None = None
        self._antworten: queue.Queue[bytes | None] = queue.Queue()
        self._leser: threading.Thread | None = None
        self._ids = itertools.count(1)
        self._starts = 0

    @property
    def starts(self) -> int:
        """Zahl der erfolgreichen Starts (samt Handschlag); 0 vor dem ersten Start."""
        with self._sperre:
            return self._starts

    def laeuft(self) -> bool:
        with self._sperre:
            return self._prozess is not None and self._prozess.poll() is None

    def rufen(self, werkzeug: str, argumente: dict, zeitlimit_s: float, *, neu_starten: bool = True) -> str:
        """Ruft ein Werkzeug. Mit ``neu_starten=False`` startet es nie einen Prozess: läuft keiner, ``beendet``.

        ``zeitlimit_s`` gilt für Start und Aufruf zusammen.
        """
        with self._sperre:
            frist = time.monotonic() + zeitlimit_s
            if neu_starten:
                self._bereit(frist)
            elif not self.laeuft():
                self._scheitern("beendet")
            antwort = self._anfrage("tools/call", {"name": werkzeug, "arguments": argumente},
                                    frist - time.monotonic())
            if "error" in antwort:
                raise KindFehler("werkzeug")
            ergebnis = antwort.get("result")
            if not isinstance(ergebnis, dict):
                self._scheitern("antwort")
            teile = ergebnis.get("content")
            texte = [t["text"] for t in teile if isinstance(t, dict) and t.get("type") == "text"
                     and isinstance(t.get("text"), str)] if isinstance(teile, list) else []
            if ergebnis.get("isError") is True:
                raise KindFehler("werkzeug", "\n".join(texte) or None)
            if not texte:
                self._scheitern("antwort")
            return "\n".join(texte)

    def werkzeuge(self) -> list[str]:
        with self._sperre:
            self._bereit()
            antwort = self._anfrage("tools/list", {}, self._start_zeitlimit_s)
            ergebnis = antwort.get("result")
            liste = ergebnis.get("tools") if isinstance(ergebnis, dict) else None
            if not isinstance(liste, list):
                self._scheitern("antwort")
            return [w["name"] for w in liste if isinstance(w, dict) and isinstance(w.get("name"), str)]

    def stoppen(self) -> None:
        with self._sperre:
            prozess, leser = self._prozess, self._leser
            self._prozess, self._leser = None, None
            if prozess is None:
                return
            try:
                if prozess.stdin is not None:
                    prozess.stdin.close()
            except OSError:
                pass
            if prozess.poll() is None:  # nur Lebende: eine tote PID kann schon neu vergeben sein
                self._baum_beenden(prozess)
            try:
                prozess.wait(timeout=STOPP_WARTEN_S)
            except subprocess.TimeoutExpired:
                prozess.kill()
                try:
                    prozess.wait(timeout=STOPP_WARTEN_S)
                except subprocess.TimeoutExpired:
                    pass
            if leser is not None:
                leser.join(timeout=STOPP_WARTEN_S)

    # --- intern -------------------------------------------------------------------------------------------

    def _bereit(self, frist: float | None = None) -> None:
        """Startet den Prozess samt Handschlag, falls er nicht läuft; ``frist`` (Uhr ``monotonic``) kürzt den Start.

        Reicht die Zeit des Aufrufers nicht für den Start, ist das ``zeit`` und kein ``start``: das Programm ist dann
        nicht kaputt, der Aufruf war nur zu knapp.
        """
        if self.laeuft():
            return
        self.stoppen()
        zeitlimit_s = self._start_zeitlimit_s
        knapp = False
        if frist is not None and frist - time.monotonic() < zeitlimit_s:
            zeitlimit_s, knapp = frist - time.monotonic(), True
        flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if _WINDOWS else 0
        try:
            prozess = subprocess.Popen(self._befehl, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, close_fds=True, creationflags=flags)
        except (OSError, ValueError):
            raise KindFehler("start") from None
        assert prozess.stdout is not None
        self._prozess = prozess
        self._antworten = queue.Queue()
        self._leser = threading.Thread(target=_lesen, args=(prozess.stdout, self._antworten),
                                       name="pcb-kind-leser", daemon=True)
        self._leser.start()
        try:
            self._anfrage("initialize", {"protocolVersion": PROTOKOLL_VERSION, "capabilities": {},
                                         "clientInfo": CLIENT_INFO}, zeitlimit_s)
            self._senden({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except KindFehler as e:
            self.stoppen()
            raise KindFehler("zeit" if knapp and e.art == "zeit" else "start") from None
        self._starts += 1

    def _scheitern(self, art: str) -> NoReturn:
        self.stoppen()
        raise KindFehler(art)

    @staticmethod
    def _baum_beenden(prozess: subprocess.Popen[bytes]) -> None:
        """Beendet den Prozess samt Kindern: unter Windows ``taskkill /T /F`` als Liste ohne Shell."""
        if not _WINDOWS:
            prozess.kill()
            return
        try:
            subprocess.run(["taskkill", "/PID", str(prozess.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                           creationflags=subprocess.CREATE_NO_WINDOW, timeout=STOPP_WARTEN_S, check=False)
        except (OSError, subprocess.TimeoutExpired):
            prozess.kill()

    def _senden(self, objekt: dict[str, Any]) -> None:
        prozess = self._prozess
        if prozess is None or prozess.stdin is None:
            self._scheitern("beendet")
        try:
            prozess.stdin.write(json.dumps(objekt, ensure_ascii=False).encode("utf-8") + b"\n")
            prozess.stdin.flush()
        except (OSError, ValueError):
            self._scheitern("beendet")

    def _anfrage(self, methode: str, params: dict[str, Any], zeitlimit_s: float) -> dict[str, Any]:
        """Sendet eine Anfrage und wartet auf die Antwort mit derselben ``id``."""
        kennung = next(self._ids)
        self._senden({"jsonrpc": "2.0", "id": kennung, "method": methode, "params": params})
        frist = time.monotonic() + zeitlimit_s
        while True:
            rest = frist - time.monotonic()
            if rest <= 0:
                self._scheitern("zeit")
            try:
                zeile = self._antworten.get(timeout=rest)
            except queue.Empty:
                self._scheitern("zeit")
            if zeile is None:
                self._scheitern("beendet")
            try:
                nachricht = json.loads(zeile.decode("utf-8"))
            except ValueError:
                continue
            if isinstance(nachricht, dict) and nachricht.get("id") == kennung and "method" not in nachricht:
                return nachricht
