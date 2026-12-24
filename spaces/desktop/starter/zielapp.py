"""Die Ziel-App des zweiten Ausführers: welches Programm ein Schlüssel meint, ob es bereitsteht, und sein Start.

Das fremde Programm bindet den ganzen Prozess der App, nicht ein Fenster. Darum genügt ein gesperrtes Fenster
(Sperrliste in ``blick``), und nichts startet, gleich ob es minimiert ist oder hinter anderen liegt. Dasselbe gilt für
ein Fenster, das sich nicht auslesen ließ (``unlesbar``): Es kann der App gehören. Fenstertitel verlassen diese Datei
nicht, und kein Fenster wird nach vorn geholt.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from spaces.desktop import app_start, blick

# Der Aufrufer nennt nur den Schlüssel, nie ein Programm. Nicht in ``app_start.PROGRAMME``: Das ist zugleich die
# Auswahl des vorhandenen Werkzeugs.
ZIELE = {"textverarbeitung": "winword", "tabellenkalkulation": "excel", "editor": "notepad"}
# Office zeigt beim Start zuerst ein Ladebild; das Programmfenster hat diese Klasse.
KLASSEN = {"winword": "OpusApp", "excel": "XLMAIN"}
WARTEN_S = 25.0                 # Office kalt gestartet braucht länger als 8 s
NACHLAUF_S = 2.0                # so lange nach ihrem Fenster darf die App noch alte Dokumente öffnen, bevor ``nachsehen`` prüft
TAKT_S = 0.25

_NICHT_OFFEN = "ziel_app_nicht_offen"
_STARTET_NICHT = "ziel_app_startet_nicht"


def vorbereiten(schluessel: str, *, trocken: bool, halt: threading.Event,
                liste: Callable[[], list[dict[str, Any]] | None] | None = None, klasse: Callable[[int], str] | None = None,
                starten: Callable[[Path], int] | None = None, uhr: Callable[[], float] = time.monotonic) -> str | None:
    """``None``, wenn die App ein Fenster und kein gesperrtes hat, sonst der Grund. Im Trockenlauf startet nichts."""
    liste = liste or blick.sichtbare_fenster
    programm = ZIELE.get(schluessel)
    if programm is None:
        return "keine_ziel_app"
    grund = _lage(programm, liste(), klasse)
    if grund != _NICHT_OFFEN or trocken is not False:       # nur ein klares Nein startet etwas
        return grund
    pfad = programmdatei(programm)
    if pfad is None:
        return _STARTET_NICHT
    if halt.is_set():
        return "gestoppt"
    try:
        (starten or app_start.starten)(pfad)
    except OSError:
        return _STARTET_NICHT
    ende = uhr() + WARTEN_S
    while uhr() < ende:
        if halt.wait(TAKT_S):
            return "gestoppt"
        fenster = liste()
        if fenster is None:                                # noch nicht gesehen, denn gestartet ist sie
            continue
        grund = _lage(programm, fenster, klasse)
        if grund is None:
            return "gestoppt" if halt.wait(NACHLAUF_S) else None
        if grund != _NICHT_OFFEN:
            return grund
    return _STARTET_NICHT


def nachsehen(schluessel: str, *, liste: Callable[[], list[dict[str, Any]] | None] | None = None,
              klasse: Callable[[int], str] | None = None) -> str | None:
    """Der letzte Blick, unmittelbar bevor das fremde Programm startet: ``None`` oder der Grund dagegen."""
    return _lage(ZIELE[schluessel], (liste or blick.sichtbare_fenster)(), klasse)


def programmdatei(programm: str) -> Path | None:
    """Der Ort der Programmdatei; ``None``, wenn sie auf diesem Rechner fehlt."""
    if programm == "notepad":
        return app_start.programmdatei("editor")
    datei = f"{programm}.exe"
    kandidaten = [app_start._app_pfad_aus_registry(datei)]
    if basis := os.environ.get("ProgramFiles"):
        kandidaten.append(Path(basis) / "Microsoft Office" / "root" / "Office16" / datei)
    for pfad in kandidaten:
        # Nur eine Datei mit genau dem erwarteten Namen, nie etwas anderes aus der Registry.
        if pfad is not None and pfad.name.lower() == datei and os.path.isfile(pfad):
            return pfad
    return None


def _lage(programm: str, fenster: list[dict[str, Any]] | None, klasse: Callable[[int], str] | None) -> str | None:
    if fenster is None:
        return _STARTET_NICHT
    eigene = [f for f in fenster if f["programm"] == programm]
    if any(f.get("unlesbar") for f in fenster) or any(blick.gesperrt(programm, f["titel"]) for f in eigene):
        return "fenster_gesperrt"
    return None if any(_programmfenster(f, klasse or app_start.fensterklasse) for f in eigene) else _NICHT_OFFEN


def _programmfenster(f: dict[str, Any], klasse: Callable[[int], str]) -> bool:
    """Ob das ein Fenster ist, in dem sich arbeiten lässt, und nicht das Ladebild."""
    erwartet = KLASSEN.get(f["programm"])
    return erwartet is None or "hwnd" not in f or klasse(f["hwnd"]) == erwartet
