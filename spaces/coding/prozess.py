"""Kindprozesse ohne Konsolenfenster.

Der Dienst laeuft unter Windows als ``pythonw`` ohne eigene Konsole. Jeder Konsolen-Kindprozess (docker, node,
npm, git, taskkill, powershell ...) bekaeme dann ein eigenes Fenster, das sich nach vorn drängt. ``run`` und
``Popen`` setzen darum unter Windows ``CREATE_NO_WINDOW`` (zusaetzlich zu uebergebenen ``creationflags``);
anderswo reichen sie die Aufrufe unveraendert an ``subprocess`` weiter.

Alle Prozessstarts in ``spaces/coding`` laufen ueber dieses Modul; ein Test (``test_prozess``) findet neue
Aufrufe, die ``subprocess`` direkt benutzen.
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any, Dict

OHNE_FENSTER: int = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _ohne_fenster(kwargs: Dict[str, Any]) -> Dict[str, Any]:
    if OHNE_FENSTER:
        kwargs["creationflags"] = int(kwargs.get("creationflags") or 0) | OHNE_FENSTER
    return kwargs


def run(*args: Any, **kwargs: Any) -> "subprocess.CompletedProcess[Any]":
    """Wie ``subprocess.run``, unter Windows ohne Konsolenfenster."""
    return subprocess.run(*args, **_ohne_fenster(kwargs))  # noqa: S603 - Aufrufer bestimmen den Befehl


def Popen(*args: Any, **kwargs: Any) -> "subprocess.Popen[Any]":  # noqa: N802 - gleicher Name wie subprocess.Popen
    """Wie ``subprocess.Popen``, unter Windows ohne Konsolenfenster."""
    return subprocess.Popen(*args, **_ohne_fenster(kwargs))  # noqa: S603 - Aufrufer bestimmen den Befehl
