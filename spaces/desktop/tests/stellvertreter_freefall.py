"""Stellvertreter für das fremde Programm: nimmt dessen Argumente an und tut, was die Angabe sagt.

Aufruf: ``python stellvertreter_freefall.py [angabe.json] --brain … --text … --mode … --private … --seconds … --yes``.
Die Angabe ist eine JSON-Datei vor den echten Argumenten oder, wo die Umgebung durchgereicht wird, der Text in
``STELLVERTRETER``. Alle Felder sind freiwillig:

``flut``        so viele Bytes ohne Zeilenende in die Ausgabe, vor allem anderen
``ausgabe``     Text für die Ausgabe, genau so; ``\\udc80`` bis ``\\udcff`` werden zu einzelnen (kaputten) Bytes
``fehler``      ebenso für die Fehlerausgabe
``dauer_s``     danach so lange weiterlaufen
``endwert``     Endwert, Vorgabe 0
``kind_port``   zuerst einen Kindprozess starten, der diesen Port hält und länger lebt als das Programm
``protokoll``   Datei, in die als JSON kommt, was ankam: Argumente, Umgebung, Ordner und die PIDs
``leitung_an``  PID eines Prozesses, der eine Kopie des Griffs auf die Ausgabe bekommt und sie so offen hält

Mit ``--kind <port>`` ist das Skript selbst nur der Halter des Ports.
"""
from __future__ import annotations

import ctypes
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

KIND_HOECHSTENS_S = 120          # Sicherheitsnetz: Kein Kind überlebt einen abgestürzten Test lange
_MIT_WERT = ("--brain", "--text", "--mode", "--private", "--seconds")


def main(argv: list[str]) -> int:
    if argv[:1] == ["--kind"]:
        return _kind(int(argv[1]))
    if argv and not argv[0].startswith("--"):
        angabe = json.loads(Path(argv[0]).read_text("utf-8"))
        argv = argv[1:]
    else:
        angabe = json.loads(os.environ.get("STELLVERTRETER") or "{}")

    protokoll = {"pid": os.getpid(), "argumente": argv, "umgebung": dict(os.environ), "ordner": os.getcwd()}
    if "kind_port" in angabe:
        protokoll["kind_pid"] = _kind_starten(angabe["kind_port"])
    if "leitung_an" in angabe:
        protokoll["griff"] = _leitung_kopieren(angabe["leitung_an"])
    if "protokoll" in angabe:        # in einem Zug, damit niemand eine halbe Datei liest
        ziel = Path(angabe["protokoll"])
        halb = ziel.with_suffix(".halb")
        halb.write_text(json.dumps(protokoll), "utf-8")
        halb.replace(ziel)
    if not _verstanden(argv):
        return 2

    rest = angabe.get("flut", 0)
    while rest > 0:
        rest -= sys.stdout.buffer.write(b"x" * min(rest, 65536))
    for strom, text in ((sys.stdout, angabe.get("ausgabe", "")), (sys.stderr, angabe.get("fehler", ""))):
        strom.buffer.write(text.encode("utf-8", "surrogateescape"))
        strom.buffer.flush()
    time.sleep(angabe.get("dauer_s", 0))
    return angabe.get("endwert", 0)


def _verstanden(argv: list[str]) -> bool:
    """Wie der Client: Das Argument nach einem Namen ist sein Wert, auch wenn es mit ``--`` beginnt."""
    werte: dict[str, str] = {}
    ja = False
    rest = iter(argv)
    for name in rest:
        if name == "--yes":
            ja = True
        elif name in _MIT_WERT:
            werte[name] = next(rest, "")
        else:
            return False
    return ja and all(werte.get(n) for n in _MIT_WERT) and werte["--mode"] in ("dry-run", "background")


def _kind_starten(port: int) -> int:
    # Ausgabe und Fehlerausgabe werden vererbt: Solange das Kind lebt, bleibt die Leitung offen.
    kind = subprocess.Popen([sys.executable, __file__, "--kind", str(port)])
    ende = time.monotonic() + 20
    while time.monotonic() < ende and kind.poll() is None:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return kind.pid
        except OSError:
            time.sleep(0.02)
    raise SystemExit(70)


def _kind(port: int) -> int:
    with socket.create_server(("127.0.0.1", port)):
        time.sleep(KIND_HOECHSTENS_S)
    return 0


def _leitung_kopieren(pid: int) -> int:
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetStdHandle.restype = k.GetCurrentProcess.restype = k.OpenProcess.restype = wintypes.HANDLE
    k.GetStdHandle.argtypes = [wintypes.DWORD]
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.DuplicateHandle.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.HANDLE),
                                  wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    ziel = k.OpenProcess(0x0040, False, pid)                       # PROCESS_DUP_HANDLE
    kopie = wintypes.HANDLE()
    if not ziel or not k.DuplicateHandle(k.GetCurrentProcess(), k.GetStdHandle(0xFFFFFFF5), ziel, ctypes.byref(kopie),
                                         0, False, 2):             # STD_OUTPUT_HANDLE, DUPLICATE_SAME_ACCESS
        raise ctypes.WinError(ctypes.get_last_error())
    return kopie.value or 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
