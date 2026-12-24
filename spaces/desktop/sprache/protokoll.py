"""Protokoll des Sprachdienstes: je Satz eine Zeile JSON mit Zeiten und Ausgang, nie der Satz.

Geschrieben werden nur die festen Felder, und ``spur``, ``ausgang`` und ``programm`` nur mit einem festen Code. Ein
unbekanntes Feld fällt weg; mit einem unbekannten Code entsteht keine Zeile.

Über der Grenze wird die Datei umbenannt (``protokoll.jsonl.1``) und ersetzt die ältere: Es bleiben höchstens zwei.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from spaces.desktop.app_start import PROGRAMME

LOG = logging.getLogger("desktop.sprache.protokoll")

FELDER = ("zeit", "ton_s", "erkennung_s", "durchgaenge", "geraten", "anteil", "sprache", "sicherheit", "kein_ton",
          "spur", "ausgang", "programm", "bis_start_ms", "seit_loslassen_ms")
SPUREN = ("schnell", "gehirn", "keine")
AUSGAENGE = (
    "stopp", "bericht", "nichts_verstanden", "kein_ton", "unsicher", "floskel", "zu_lang", "abgebrochen", "uebergeben",
    "abgelehnt", "gehirn_weg", "ungewiss", "fehler",
    # nur die schnelle Spur
    "not_aus", "unbekanntes_programm", "geoeffnet", "vorgeholt", "gestartet_ohne_fenster", "trocken", "belegt",
    "abgeloest", "gescheitert",
)


class Protokoll:
    """Darf aus jedem Faden kommen."""

    def __init__(self, datei: Path, *, uhr: Callable[[], float] = time.time, hoechstens_bytes: int = 1_000_000) -> None:
        self._datei, self._uhr, self._hoechstens = datei, uhr, hoechstens_bytes
        self._sperre = threading.Lock()

    def schreibe(self, **werte: object) -> None:
        """Wirft nie: Ein volles Laufwerk darf keinen Satz aufhalten. Was fehlt, wird ``null``."""
        try:
            if (werte.get("ausgang") not in AUSGAENGE or werte.get("spur") not in SPUREN
                    or werte.get("programm") not in (None, *PROGRAMME)):
                LOG.warning("Protokoll: unbekannter Code, keine Zeile geschrieben")
                return
            werte["zeit"] = datetime.fromtimestamp(self._uhr()).astimezone().isoformat(timespec="milliseconds")
            zeile = json.dumps({feld: _gerundet(werte.get(feld)) for feld in FELDER}).encode("ascii") + b"\n"
            with self._sperre:
                self._anhaengen(zeile)
        except Exception as fehler:
            LOG.warning("Protokoll nicht geschrieben (%s)", type(fehler).__name__)

    def _anhaengen(self, zeile: bytes) -> None:
        self._datei.parent.mkdir(parents=True, exist_ok=True)
        if self._datei.is_file() and self._datei.stat().st_size + len(zeile) > self._hoechstens:
            os.replace(self._datei, self._datei.with_name(self._datei.name + ".1"))
        with self._datei.open("ab") as datei:
            datei.write(zeile)


def _gerundet(wert: object) -> object:
    return round(wert, 3) if isinstance(wert, float) else wert
