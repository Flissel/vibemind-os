"""Browser-Brücke am PC: alles, was Chrome als Programm betrifft (nur Standardbibliothek).

Der Betreiber hat vier Regeln freigegeben (Entwurf, Nachtrag „Schritt 3“):

1. Die Brücke startet Chrome erst, nachdem der Betreiber am PC „Erlauben“ geklickt hat; das Fenster sagt vorher,
   dass Chrome für diesen Aufruf gestartet wird.
2. Geschlossen wird nur ein Chrome, den die Brücke selbst gestartet hat. Lief Chrome schon, bleibt er offen.
3. Geschlossen wird nur, wenn darin kein Tab des Betreibers liegt; sonst gehört er ab dann dem Betreiber. Die Brücke
   schließt ordentlich über das Fenster und beendet nie den Prozess. Hat der Prozess mehr als ein Fenster, schließt
   sie keines: ein zweites Fenster (anderes Profil, Inkognito) hat der Betreiber geöffnet, und die Tab-Liste des
   Browser-Programms zeigt es nicht.
4. „Fertig“ heißt: eine Zeit lang kein Aufruf (Vorgabe fünf Minuten, ``chrome_ruhe_minuten``). Starten und Schließen
   lassen sich in der Einstellungsdatei je für sich abstellen.

Was das Betriebssystem berührt (Prozessliste, Start, Fensternachrichten), steckt in kleinen Funktionen, die
``Chrome`` als Argumente bekommt; die Tests setzen dort Attrappen ein.
"""
from __future__ import annotations

import json
import logging
import math
import ntpath
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

_WINDOWS = sys.platform == "win32"

PROGRAMM_NAME = "chrome.exe"
# Orte, an denen Chrome üblicherweise liegt: je Umgebungsvariable der Unterordner unten.
_SUCHORTE = ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
_UNTERORDNER = ("Google", "Chrome", "Application", PROGRAMM_NAME)
_PROFIL = re.compile(r"[A-Za-z0-9 _-]{1,40}")
RUHE_MINUTEN_VORGABE = 5
RUHE_MINUTEN_MIN, RUHE_MINUTEN_MAX = 1, 120

# Schalter für ``CreateProcess`` (Werte der Windows-API; ``subprocess`` kennt sie nur unter Windows).
_DETACHED_PROCESS = 0x00000008
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_WM_CLOSE = 0x0010
_GW_OWNER = 4
# Ergebnis von ``fenster_schliessen``, wenn der Prozess mehr als ein Hauptfenster hat: keines wurde geschlossen.
MEHRERE_FENSTER = -1

_log_vorgabe = logging.getLogger("pc_browser")


@dataclass(frozen=True)
class ChromeEinstellung:
    starten: bool = True
    schliessen: bool = True
    ruhe_s: float = RUHE_MINUTEN_VORGABE * 60.0
    programm: str | None = None
    profil: str | None = None


def einstellung_lesen(datei: Path) -> ChromeEinstellung:
    """Liest die Chrome-Schlüssel aus der Einstellungsdatei der Brücke; jeder unbrauchbare Wert gibt seine Vorgabe.

    Schlüssel: ``chrome_starten`` und ``chrome_schliessen`` (nur echte ``true``/``false``), ``chrome_ruhe_minuten``
    (Zahl von 1 bis 120), ``chrome_programm`` (voller Pfad zur ``chrome.exe``), ``chrome_profil`` (Name eines
    Profilordners, nur Buchstaben, Ziffern, Leerzeichen, ``_`` und ``-``, höchstens 40 Zeichen). Die übrigen
    Schlüssel der Datei gehören anderen. Die Datei wird nie geschrieben.
    """
    vorgabe = ChromeEinstellung()
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return vorgabe
    if not isinstance(daten, dict):
        return vorgabe
    starten = daten.get("chrome_starten")
    schliessen = daten.get("chrome_schliessen")
    minuten = daten.get("chrome_ruhe_minuten")
    programm = daten.get("chrome_programm")
    profil = daten.get("chrome_profil")
    ruhe_s = vorgabe.ruhe_s
    if (isinstance(minuten, (int, float)) and not isinstance(minuten, bool) and math.isfinite(minuten)
            and RUHE_MINUTEN_MIN <= minuten <= RUHE_MINUTEN_MAX):
        ruhe_s = float(minuten) * 60.0
    return ChromeEinstellung(
        starten=starten if isinstance(starten, bool) else vorgabe.starten,
        schliessen=schliessen if isinstance(schliessen, bool) else vorgabe.schliessen,
        ruhe_s=ruhe_s,
        programm=programm if isinstance(programm, str) and programm and os.path.isabs(programm) else None,
        profil=profil if isinstance(profil, str) and _PROFIL.fullmatch(profil) else None,
    )


def programm_finden(einst: ChromeEinstellung, *, umgebung: Mapping[str, str] = os.environ,
                    gibt_es: Callable[[str], bool] = os.path.isfile) -> str | None:
    """Pfad zur ``chrome.exe``: zuerst der aus der Einstellung, sonst die üblichen Orte; ``None``, wenn keiner da ist.

    Der Pfad aus der Einstellung zählt nur, wenn er eine Datei namens ``chrome.exe`` nennt (Groß/Klein egal).
    """
    if einst.programm and ntpath.basename(einst.programm).lower() == PROGRAMM_NAME and gibt_es(einst.programm):
        return einst.programm
    for name in _SUCHORTE:
        basis = umgebung.get(name)
        if not basis:
            continue
        pfad = os.path.join(basis, *_UNTERORDNER)
        if gibt_es(pfad):
            return pfad
    return None


def laeuft() -> bool | None:
    """Läuft irgendein Prozess ``chrome.exe``? ``None``, wenn es sich nicht feststellen lässt (auch ohne Windows).

    Liest nur die Prozessliste (``CreateToolhelp32Snapshot``); Prozesse anderer Benutzer zählen mit.
    """
    if not _WINDOWS:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _Eintrag(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                        ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Eintrag)]
        kernel32.Process32FirstW.restype = wintypes.BOOL
        kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Eintrag)]
        kernel32.Process32NextW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        ungueltig = ctypes.c_void_p(-1).value
        schnappschuss = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)       # TH32CS_SNAPPROCESS
        if not schnappschuss or schnappschuss == ungueltig:
            return None
        try:
            eintrag = _Eintrag()
            eintrag.dwSize = ctypes.sizeof(_Eintrag)
            weiter = kernel32.Process32FirstW(schnappschuss, ctypes.byref(eintrag))
            if not weiter:
                return None
            while weiter:
                if eintrag.szExeFile.lower() == PROGRAMM_NAME:
                    return True
                weiter = kernel32.Process32NextW(schnappschuss, ctypes.byref(eintrag))
            # Nur „keine weiteren Einträge“ (ERROR_NO_MORE_FILES) heißt: die ganze Liste ist gelesen.
            return False if ctypes.get_last_error() == 18 else None
        finally:
            kernel32.CloseHandle(schnappschuss)
    except (OSError, AttributeError, ValueError, TypeError):
        return None


def starten(programm: str, profil: str | None, *, popen: Callable[..., Any] = subprocess.Popen) -> Any:
    """Startet genau ``programm`` und mit Profil zusätzlich ``--profile-directory=<profil>``, sonst keine Schalter.

    Chrome darf die Verbindungen der Brücke nicht erben und soll einen Neustart der Brücke überleben: darum ohne
    Ein- und Ausgabe, ohne geerbte Handles, abgelöst in eigener Prozessgruppe und, wo die Aufgabenplanung es
    erlaubt, außerhalb ihres Auftrags. Erlaubt sie das Ausbrechen nicht (``OSError``), ein zweiter Versuch ohne.
    """
    if profil is not None and not _PROFIL.fullmatch(profil):
        raise ValueError("profil")
    argumente = [programm] + ([f"--profile-directory={profil}"] if profil else [])
    gemeinsam = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                 "close_fds": True}
    abgeloest = _DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP
    try:
        return popen(argumente, creationflags=abgeloest | _CREATE_BREAKAWAY_FROM_JOB, **gemeinsam)
    except OSError:
        _log_vorgabe.warning("Chrome startet innerhalb des Auftrags der Aufgabenplanung (Ausbrechen nicht erlaubt): "
                             "er endet mit dem Stoppen der Brücke")
        return popen(argumente, creationflags=abgeloest, **gemeinsam)


def _user32() -> Any:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.EnumWindows.argtypes = [_RUECKRUF, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    return user32


def _rueckruf_typ() -> Any:
    import ctypes
    from ctypes import wintypes

    typ = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
    return typ(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


_RUECKRUF = _rueckruf_typ()


def fenster_schliessen(pid: int, *, user32: Any = None) -> int:
    """Bittet das eine sichtbare Hauptfenster des Prozesses ``pid`` per ``WM_CLOSE`` zu schließen.

    Gibt 1 zurück, wenn die Bitte ankam, 0 ohne Fenster und ``MEHRERE_FENSTER``, wenn der Prozess mehr als ein
    Hauptfenster hat; dann wird keines geschlossen (alle Profile und Inkognito-Fenster eines Chrome gehören zum
    selben Prozess, gemessen am PC: je offenem Fenster genau ein sichtbares Hauptfenster ohne Besitzer).

    ``WM_CLOSE`` ist dasselbe wie ein Klick auf das Kreuz des Fensters: Chrome räumt selbst auf und kann
    nachfragen. Der Prozess selbst wird nie beendet. Ohne Windows geschieht nichts.
    """
    if user32 is None:
        if not _WINDOWS:
            return 0
        user32 = _user32()
    import ctypes
    from ctypes import wintypes

    gefunden: list[int] = []

    def pruefen(fenster: int, _lparam: int) -> bool:
        besitzer = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(fenster, ctypes.pointer(besitzer))
        if besitzer.value == pid and user32.IsWindowVisible(fenster) and not user32.GetWindow(fenster, _GW_OWNER):
            gefunden.append(fenster)
        return True

    user32.EnumWindows(_RUECKRUF(pruefen), 0)
    if len(gefunden) > 1:
        return MEHRERE_FENSTER
    return sum(1 for fenster in gefunden if user32.PostMessageW(fenster, _WM_CLOSE, 0, 0))


class Chrome:
    """Hält fest, ob die Brücke Chrome selbst gestartet hat; startet und schließt nur nach den vier Regeln.

    Der Dienst ruft alle Methoden unter seiner eigenen Sperre; diese Klasse hat deshalb keine.
    """

    def __init__(self, einstellung: Callable[[], ChromeEinstellung], *,
                 laeuft: Callable[[], bool | None] = laeuft,
                 starten: Callable[[str, str | None], Any] = starten,
                 fenster_schliessen: Callable[[int], int] = fenster_schliessen,
                 programm_finden: Callable[[ChromeEinstellung], str | None] = programm_finden,
                 log: logging.Logger | None = None, uhr: Callable[[], float] = time.monotonic) -> None:
        self._einstellung = einstellung
        self._laeuft = laeuft
        self._starten = starten
        self._fenster_schliessen = fenster_schliessen
        self._programm_finden = programm_finden
        self._log = log or _log_vorgabe
        self._uhr = uhr
        self._prozess: Any = None
        self._seit: float | None = None

    def einstellung(self) -> ChromeEinstellung:
        """Die Einstellung, bei jedem Blick neu gelesen."""
        return self._einstellung()

    def _programm_wenn_startbar(self) -> tuple[ChromeEinstellung, str | None]:
        einst = self._einstellung()
        if not einst.starten:
            return einst, None
        programm = self._programm_finden(einst)
        if programm is None or self._laeuft() is not False:
            return einst, None
        return einst, programm

    def startbar(self) -> bool:
        """Wahr, wenn Starten eingeschaltet ist, ein Programm gefunden wird und sicher kein Chrome läuft."""
        return self._programm_wenn_startbar()[1] is not None

    def starten(self) -> bool:
        """Startet Chrome, wenn ``startbar``; merkt sich den Prozess. Falsch, wenn nichts gestartet wurde."""
        einst, programm = self._programm_wenn_startbar()
        if programm is None:
            return False
        try:
            prozess = self._starten(programm, einst.profil)
        except (OSError, ValueError) as e:
            self._log.warning("Chrome-Start gescheitert (%s)", type(e).__name__)
            return False
        self._prozess = prozess
        self._seit = self._uhr()
        self._log.info("Chrome von der Brücke gestartet")
        return True

    def selbst_gestartet(self) -> bool:
        """Wahr, solange der selbst gestartete Prozess läuft; ist er beendet, vergisst die Brücke ihn."""
        if self._prozess is None:
            return False
        if self._prozess.poll() is None:
            return True
        self.aufgeben()
        return False

    def aufgeben(self) -> None:
        """Vergisst den Prozess: der Chrome gehört ab jetzt dem Betreiber und wird nie geschlossen."""
        self._prozess = None
        self._seit = None

    def seit_start_s(self) -> float | None:
        """Sekunden seit dem eigenen Start; ``None`` ohne eigenen Start."""
        return None if self._seit is None or self._prozess is None else self._uhr() - self._seit

    def schliessen(self) -> int:
        """Schließt den selbst gestarteten Chrome über sein Fenster (nur wenn das Schließen eingeschaltet ist).

        Danach ist der Prozess vergessen, auch wenn kein Fenster zu finden war oder es mehrere gab. Gibt 1 zurück,
        wenn das Fenster die Bitte zum Schließen bekam, 0, wenn nichts geschah, und ``MEHRERE_FENSTER``, wenn der
        Prozess mehr als ein Fenster hat und deshalb offen bleibt.
        """
        if not self.selbst_gestartet() or not self._einstellung().schliessen:
            return 0
        pid = self._prozess.pid
        self.aufgeben()
        return self._fenster_schliessen(pid)
