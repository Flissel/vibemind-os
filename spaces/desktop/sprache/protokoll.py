"""Protokoll des Sprachdienstes: je Satz eine Zeile JSON mit Zeiten und Ausgang, nie der Satz.

Geschrieben werden nur die festen Felder, und ``spur``, ``ausgang``, ``programm`` und ``ort`` nur mit einem festen
Code. Ein unbekanntes Feld fällt weg; mit einem unbekannten Code entsteht keine Zeile.

Über der Grenze wird die Datei umbenannt (``protokoll.jsonl.1``) und ersetzt die ältere: Es bleiben höchstens zwei.

``Protokoll`` schreibt sofort und kann dabei hängen, etwa an einem Laufwerk, das nicht antwortet. ``Schreiber`` stellt
einen eigenen Faden davor.
"""
from __future__ import annotations

import json
import logging
import math
import numbers
import os
import threading
import time
from collections import deque
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from spaces.desktop.app_start import PROGRAMME

LOG = logging.getLogger("desktop.sprache.protokoll")

FELDER = ("zeit", "ton_s", "erkennung_s", "durchgaenge", "geraten", "anteil", "sprache", "sicherheit", "kein_ton",
          "ort", "spur", "ausgang", "programm", "bis_start_ms", "seit_loslassen_ms")
ORTE = ("prozessor", "karte", "dienst")     # wo erkannt wurde; nur bei ``dienst`` hat die Aufnahme den PC verlassen
SPUREN = ("schnell", "gehirn", "keine")
AUSGAENGE = (
    "stopp", "bericht", "nichts_verstanden", "kein_ton", "unsicher", "floskel", "zu_lang", "abgebrochen", "uebergeben",
    "abgelehnt", "gehirn_weg", "ungewiss", "fehler", "not_aus",
    # nur die schnelle Spur
    "unbekanntes_programm", "geoeffnet", "vorgeholt", "gestartet_ohne_fenster", "trocken", "belegt", "abgeloest",
    "gescheitert",
)


class Protokoll:
    """Darf aus jedem Faden kommen."""

    def __init__(self, datei: Path, *, uhr: Callable[[], float] = time.time, hoechstens_bytes: int = 1_000_000) -> None:
        self._datei, self._uhr, self._hoechstens = datei, uhr, hoechstens_bytes
        self._sperre = threading.Lock()

    def schreibe(self, *, zeit: float | None = None, **werte: object) -> None:
        """Wirft nie. Was fehlt, wird ``null``. ``zeit`` in Sekunden seit 1970, ohne Angabe: jetzt."""
        try:
            if (werte.get("ausgang") not in AUSGAENGE or werte.get("spur") not in SPUREN
                    or werte.get("programm") not in (None, *PROGRAMME)
                    or werte.get("ort") not in (None, *ORTE)):
                LOG.warning("Protokoll: unbekannter Code, keine Zeile geschrieben")
                return
            sekunden = self._uhr() if zeit is None else zeit
            werte["zeit"] = datetime.fromtimestamp(sekunden).astimezone().isoformat(timespec="milliseconds")
            zeile = json.dumps({feld: _schreibbar(werte.get(feld)) for feld in FELDER}).encode("ascii") + b"\n"
            with self._sperre:
                self._anhaengen(zeile)
        except Exception as fehler:
            LOG.warning("Protokoll nicht geschrieben (%s)", type(fehler).__name__)

    def _anhaengen(self, zeile: bytes) -> None:
        self._datei.parent.mkdir(parents=True, exist_ok=True)
        if self._datei.is_file() and self._datei.stat().st_size + len(zeile) > self._hoechstens:
            with suppress(OSError):     # Windows lehnt ab, solange jemand die Datei liest: lieber zu groß als lückenhaft
                os.replace(self._datei, self._datei.with_name(self._datei.name + ".1"))
        with self._datei.open("ab") as datei:
            datei.write(zeile)


def _schreibbar(wert: object) -> object:
    """Auch Zahlen von numpy. ``nan`` und unendlich kennt JSON nicht."""
    if isinstance(wert, numbers.Integral):
        return int(wert)
    if isinstance(wert, numbers.Real):
        return round(float(wert), 3) if math.isfinite(wert) else None
    return wert


class Schreiber:
    """Schreibt in einem eigenen Faden. Der lebt nur, solange etwas in der Reihe steht; so geht auch nach ``warte`` noch
    eine Zeile hinaus."""

    def __init__(self, protokoll: Protokoll, *, uhr: Callable[[], float] = time.time, hoechstens: int = 100) -> None:
        self._protokoll, self._uhr, self._hoechstens = protokoll, uhr, hoechstens
        self._sperre = threading.Lock()         # nie beim Schreiben gehalten
        self._reihe: deque[dict[str, Any]] = deque()
        self._laeuft = False
        self._faden: threading.Thread | None = None     # der letzte; er kann gerade noch enden

    def reihe_ein(self, **werte: object) -> None:
        """Kehrt sofort zurück und wirft nie. Ist die Reihe voll, fällt diese Zeile weg."""
        with self._sperre:
            if len(self._reihe) >= self._hoechstens:
                LOG.warning("Protokoll kommt nicht nach, eine Zeile fällt weg")
                return
            self._reihe.append({**werte, "zeit": self._uhr()})
            if not self._laeuft:
                faden = threading.Thread(target=self._schreiben, name="sprache-protokoll", daemon=True)
                try:
                    faden.start()
                except RuntimeError:        # kein Platz für einen Faden: Die nächste Zeile versucht es wieder
                    LOG.warning("Protokoll wartet, es startet kein Faden")
                    return
                self._faden, self._laeuft = faden, True

    def warte(self, sekunden: float) -> None:
        """Bis alles geschrieben ist, aber höchstens so lange."""
        with self._sperre:
            faden = self._faden
        if faden is not None:
            faden.join(sekunden)

    def _schreiben(self) -> None:
        while True:
            with self._sperre:
                if not self._reihe:
                    self._laeuft = False
                    return
                werte = self._reihe.popleft()
            self._protokoll.schreibe(**werte)
