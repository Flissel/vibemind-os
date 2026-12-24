"""Das fremde Programm starten, lesen und samt Kindprozessen beenden.

Alles, was das Programm startet, gehört zu einem Windows-Job mit „Ende beim Schließen“: Beendet wird genau der Inhalt
dieses Jobs, nie etwas über einen Programmnamen oder den Halter eines Ports, und stirbt der Starter, stirbt der Job
mit. Damit kein früher Kindprozess entgeht, läuft das Programm erst an, wenn es im Job ist.

Die Ausgabe ist fremder Text. Sie geht Zeile für Zeile in den ``Zeilenleser`` und wird weder behalten noch geloggt.
Gewartet wird nie auf einen Lesefaden: Hält jemand außerhalb des Jobs die Leitung offen, kommt der nicht zurück.
"""
from __future__ import annotations

import contextlib
import ctypes
import errno
import os
import socket
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import BinaryIO, Callable, Mapping, Sequence

from .auswertung import Merkmale, Zeilenleser
from .einstellungen import Einstellungen

ZEILE_HOECHSTENS = 8192
TAKT_S = 0.02
PORT_FRIST_S = 1.0               # so lange darf der Port noch belegt sein, wenn sonst alles vorbei ist

_DURCHGEREICHT = ("SystemRoot", "SystemDrive", "windir", "ComSpec", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE",
                  "HOMEPATH", "LOCALAPPDATA", "APPDATA", "ProgramData", "ProgramFiles", "ProgramFiles(x86)",
                  "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS")

_ANGEHALTEN = 0x4                        # CREATE_SUSPENDED, fehlt in subprocess
_BUCHFUEHRUNG, _ERWEITERTE_GRENZEN = 1, 9        # JobObjectBasicAccountingInformation, …ExtendedLimitInformation
_ENDE_BEIM_SCHLIESSEN = 0x2000           # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
_ENDWERT_BEENDET = 1067                  # ERROR_PROCESS_ABORTED: keiner der Endwerte, die das Programm selbst kennt


def aufruf(e: Einstellungen, *, auftrag: str, programm: str, trocken: bool, sekunden: int) -> list[str]:
    if e.exe is None:
        raise FileNotFoundError("Es ist kein Programm eingerichtet.")
    return [str(e.exe),
            "--brain", f"ws://127.0.0.1:{e.gehirn_port}/v1/session",
            "--text", auftrag,
            "--mode", "background" if trocken is False else "dry-run",      # nur ein klares Nein fasst etwas an
            "--private", programm,
            "--seconds", str(sekunden),
            "--yes"]


def umgebung(e: Einstellungen, *, sekunden: int, ordner: Path, quelle: Mapping[str, str] | None = None) -> dict[str, str]:
    """Eine Erlaubnisliste und unsere Werte: Das fremde Programm erbt weder Schlüssel noch fremde Schalter."""
    gross = {name.upper(): wert for name, wert in (os.environ if quelle is None else quelle).items()}
    kind = {name: gross[name.upper()] for name in _DURCHGEREICHT if name.upper() in gross}
    if wurzel := kind.get("SystemRoot"):
        kind["PATH"] = rf"{wurzel}\System32;{wurzel}"
    return kind | {
        "NO_PROXY": "127.0.0.1",
        "FREEFALL_PROVIDER": f"openai-compatible:{e.modell}",
        "FREEFALL_OPENAI_COMPATIBLE_BASE_URL": e.abo_url,
        "FREEFALL_MAX_TURNS": str(e.runden),
        "FREEFALL_MAX_SECONDS": str(sekunden),
        "FREEFALL_DECIDER": "local",
        "FREEFALL_STT": "off",
        "FREEFALL_CONFIRMATIONS": "true",
        "FREEFALL_RISK_CHECK": "mutating",
        "FREEFALL_DRIVE_ALLOWED": "false",
        "FREEFALL_LOG_SESSIONS": "false",
        "FREEFALL_RUNS_DIR": str(ordner),
    }


def port_frei(port: int) -> bool:
    """Ob niemand den Port hält. Gefragt wird durch Binden, ohne je Verbindungen anzunehmen.

    An 127.0.0.1 allein gelänge das Binden auch neben einem Halter aller Adressen, und einer über IPv6 fällt nur
    über IPv6 auf. Beide nähmen Verbindungen an 127.0.0.1 an.
    """
    for familie, adresse in ((socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")):
        try:
            with socket.socket(familie, socket.SOCK_STREAM) as s:
                if sys.platform == "win32":
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                if familie == socket.AF_INET6:
                    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
                s.bind((adresse, port))
        except OSError as fehler:
            # Ein Rechner ohne IPv6 scheitert dort anders als an einem belegten Port.
            if familie == socket.AF_INET or fehler.errno in (errno.EADDRINUSE, errno.EACCES):
                return False
    return True


class Programm:
    """Ein gestartetes Programm samt Kindprozessen."""

    def __init__(self, befehl: Sequence[str], umgebung: Mapping[str, str], ordner: Path, *, gehirn_port: int) -> None:
        if sys.platform != "win32":
            raise OSError("Das fremde Programm läuft nur unter Windows.")
        self._port = gehirn_port
        self._leser = Zeilenleser()
        self._sperre = threading.Lock()          # zwei Lesefäden und ``merkmale`` an einem Zeilenleser
        self._leer_seit: float | None = None     # seit wann nur noch der Port fehlt
        self._job = _Job()
        try:
            self._prozess = subprocess.Popen(
                list(befehl), executable=befehl[0], env=dict(umgebung), cwd=ordner,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=_ANGEHALTEN | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW)
        except ValueError:                       # Nullzeichen in einem Argument
            self._job.schliessen()
            raise OSError("Der Aufruf enthält ein unerlaubtes Zeichen.") from None
        except BaseException:
            self._job.schliessen()
            raise
        try:
            griff = int(self._prozess._handle)   # type: ignore[attr-defined]  # Popen nennt ihn nicht öffentlich
            self._job.aufnehmen(griff)
            self._faeden = [
                threading.Thread(target=_lesen, args=(strom, melden, self._sperre), name=f"starter-{name}", daemon=True)
                for name, strom, melden in (("ausgabe", self._prozess.stdout, self._leser.ausgabe),
                                            ("fehlerausgabe", self._prozess.stderr, self._leser.fehlerausgabe))]
            for faden in self._faeden:
                faden.start()
            _fortsetzen(griff)
        except BaseException:
            # Es lief nie an und hat darum keine Kindprozesse. Es ist vielleicht nicht im Job: einzeln beenden.
            # Die Leitungen schließt hier niemand ausdrücklich: Das wartete auf einen Faden, der gerade liest.
            try:
                self._prozess.kill()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    self._prozess.wait(5)
            finally:
                self._job.schliessen()
            raise

    def laeuft(self) -> bool:
        """Nur der Hauptprozess."""
        return self._prozess.poll() is None

    def endwert(self) -> int | None:
        return self._prozess.poll()

    def beenden(self) -> None:
        """Hart, samt Kindprozessen. Mehrfach rufbar, wartet nicht."""
        self._job.beenden()

    def aufgeraeumt(self, frist_s: float) -> bool:
        """Ob alles vorbei ist: Hauptprozess weg, Kindprozesse beendet, Ausgabe gelesen, Port frei.

        Fehlt nur noch der Port, gilt das ``PORT_FRIST_S`` lang. Danach gehört er jemand anderem, denn von uns läuft
        nichts mehr, das ihn halten könnte.

        Auf den Hauptprozess wird gewartet, die übrigen werden nach ihm beendet. Die Frist gilt für alles zusammen.
        """
        ende = time.monotonic() + frist_s
        while not self._vorbei():
            rest = ende - time.monotonic()
            if rest <= 0:
                return False
            time.sleep(min(TAKT_S, rest))
        self._job.schliessen()
        return True

    def merkmale(self) -> Merkmale:
        with self._sperre:
            return self._leser.merkmale()

    def _vorbei(self) -> bool:
        if self.laeuft():
            return False
        self._job.beenden()
        if not self._job.leer() or any(f.is_alive() for f in self._faeden):
            return False
        if self._leer_seit is None:
            self._leer_seit = time.monotonic()
        return port_frei(self._port) or time.monotonic() - self._leer_seit >= PORT_FRIST_S


def _lesen(strom: BinaryIO, melden: Callable[[str], None], sperre: threading.Lock) -> None:
    """Meldet jede Zeile, von einer überlangen nur den Anfang. Zeilenende ist nur ``\\n``: gelesen werden Bytes."""
    anfang = True
    with strom:
        while stueck := strom.readline(ZEILE_HOECHSTENS):
            if anfang:
                with sperre:
                    melden(stueck.decode("utf-8", "replace"))
            anfang = stueck.endswith(b"\n")


# --- Windows --------------------------------------------------------------------------------------------------------


class _Grenzen(ctypes.Structure):                # JOBOBJECT_BASIC_LIMIT_INFORMATION
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class _ErweiterteGrenzen(ctypes.Structure):      # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("BasicLimitInformation", _Grenzen), ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class _Buchfuehrung(ctypes.Structure):           # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
    _fields_ = [("Zeiten", ctypes.c_int64 * 4), ("TotalPageFaultCount", wintypes.DWORD),
                ("TotalProcesses", wintypes.DWORD), ("ActiveProcesses", wintypes.DWORD),
                ("TotalTerminatedProcesses", wintypes.DWORD)]


if sys.platform == "win32":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
                                                    wintypes.LPVOID]
    _kernel32.QueryInformationJobObject.restype = wintypes.BOOL
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateJobObject.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _ntdll = ctypes.WinDLL("ntdll")
    _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    _ntdll.NtResumeProcess.restype = ctypes.c_long


class _Job:
    """Ein Windows-Job. Was darin läuft, endet spätestens, wenn sein einziger Griff zugeht, also auch mit uns."""

    def __init__(self) -> None:
        self._sperre = threading.Lock()          # Nach dem Schließen kann die Zahl des Griffs etwas anderes bezeichnen.
        self._griff: int | None = _kernel32.CreateJobObjectW(None, None)     # ohne Angabe wird er nicht vererbt
        if not self._griff:
            raise ctypes.WinError(ctypes.get_last_error())
        grenzen = _ErweiterteGrenzen()
        grenzen.BasicLimitInformation.LimitFlags = _ENDE_BEIM_SCHLIESSEN
        if not _kernel32.SetInformationJobObject(self._griff, _ERWEITERTE_GRENZEN, ctypes.byref(grenzen),
                                                 ctypes.sizeof(grenzen)):
            fehler = ctypes.WinError(ctypes.get_last_error())
            self.schliessen()
            raise fehler

    def aufnehmen(self, prozess: int) -> None:
        if not _kernel32.AssignProcessToJobObject(self._griff, prozess):
            raise ctypes.WinError(ctypes.get_last_error())

    def beenden(self) -> None:
        with self._sperre:
            if self._griff:
                _kernel32.TerminateJobObject(self._griff, _ENDWERT_BEENDET)

    def leer(self) -> bool:
        with self._sperre:
            if not self._griff:
                return True
            stand = _Buchfuehrung()
            return bool(_kernel32.QueryInformationJobObject(self._griff, _BUCHFUEHRUNG, ctypes.byref(stand),
                                                            ctypes.sizeof(stand), None)) and stand.ActiveProcesses == 0

    def schliessen(self) -> None:
        with self._sperre:
            if self._griff:
                _kernel32.CloseHandle(self._griff)
                self._griff = None


def _fortsetzen(prozess: int) -> None:
    """Lässt den angehalten gestarteten Prozess anlaufen. Den Griff seines Fadens gibt Popen nicht heraus."""
    status = _ntdll.NtResumeProcess(prozess)
    if status < 0:
        raise OSError(f"Das Programm lief nicht an (NTSTATUS {status & 0xFFFFFFFF:#010x}).")
