"""Arbeit mit Zeitlimit, damit "best-effort" auch stimmt.

Befund 30.11.2026 (Notiz desktop-lesen-30s-befund): Vor einem festen Einzelschritt wartete der
Plan-Ausfuehrer 27,9 s auf einen Vektor; der Schritt selbst dauerte 1,4 s. Der Vorlauf heisst im
Code "best-effort, darf nie blockieren", wartete aber so lange, wie der Einbettungsdienst
brauchte (bis 30 s je Vektor, ``EMBEDDING_HTTP_TIMEOUT``). Dasselbe gilt fuer die Wissenstreffer
im Schritt und fuer das Schreiben ins Gedaechtnis danach.

``mit_frist`` laesst so eine Arbeit in einem eigenen Faden laufen und wartet hoechstens
``sekunden`` darauf:

    fertig in der Zeit    das Ergebnis, wie bisher
    nicht fertig          die Vorgabe; die Arbeit laeuft im Hintergrund zu Ende
                          (ein Faden laesst sich nicht abbrechen)

Fuer NACHSCHLAGEN gilt: Haengen schon so viele Faeden wie der Topf hat, wird gar nicht erst
gefragt (``uebersprungen``) - bei einem haengenden Dienst stauen sich so keine Abfragen.
Fuer SCHREIBEN (``immer=True``) gilt: es wird immer eingereiht und nie verworfen; nur die
Antwort wartet nicht laenger darauf.

Wirft nie. Zaehler je Name unter ``zaehler``.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as _Zeit
from typing import Any, Callable, Dict, Tuple

logger = logging.getLogger("brain.frist")

FAEDEN = 4
_TOPF = ThreadPoolExecutor(max_workers=FAEDEN, thread_name_prefix="frist")
_SPERRE = threading.Lock()
_laufend = 0
zaehler: Dict[str, Dict[str, int]] = {}


def sekunden(name: str, vorgabe: float) -> float:
    """Zeitlimit aus der Umgebung, zwischen 0,05 und 30 s; sonst die Vorgabe."""
    try:
        return min(30.0, max(0.05, float(os.environ.get(name, str(vorgabe)))))
    except ValueError:
        return vorgabe


def _zaehle(name: str, was: str, ms: int = -1) -> None:
    eintrag = zaehler.setdefault(name, {"fertig": 0, "zeit": 0, "uebersprungen": 0, "fehler": 0, "letzte_ms": -1})
    eintrag[was] += 1
    if ms >= 0:
        eintrag["letzte_ms"] = ms


def mit_frist(arbeit: Callable[[], Any], zeit_s: float, *, vorgabe: Any = None, name: str = "arbeit",
              immer: bool = False) -> Tuple[Any, bool]:
    """(Ergebnis, True) wenn ``arbeit`` in ``zeit_s`` fertig wurde, sonst (``vorgabe``, False).
    Ein Fehler in ``arbeit`` gilt als fertig ohne Ergebnis: (``vorgabe``, True)."""
    global _laufend
    try:
        with _SPERRE:
            if not immer and _laufend >= FAEDEN:
                _zaehle(name, "uebersprungen")
                return vorgabe, False
            _laufend += 1
        beginn = time.monotonic()

        def lauf() -> Any:
            global _laufend
            try:
                return arbeit()
            finally:
                with _SPERRE:
                    _laufend -= 1
                eintrag = zaehler.setdefault(name, {"fertig": 0, "zeit": 0, "uebersprungen": 0, "fehler": 0,
                                                    "letzte_ms": -1})
                eintrag["letzte_ms"] = int((time.monotonic() - beginn) * 1000)

        try:
            zukunft = _TOPF.submit(lauf)
        except Exception:  # noqa: BLE001 - z. B. beim Herunterfahren
            with _SPERRE:
                _laufend -= 1
            _zaehle(name, "fehler")
            return vorgabe, True
        try:
            wert = zukunft.result(timeout=max(0.0, float(zeit_s)))
            _zaehle(name, "fertig")
            return wert, True
        except _Zeit:
            _zaehle(name, "zeit")
            logger.info("[frist] %s nicht in %.1f s fertig - laeuft im Hintergrund weiter", name, zeit_s)
            return vorgabe, False
        except Exception as e:  # noqa: BLE001
            _zaehle(name, "fehler")
            logger.debug("[frist] %s: %s", name, type(e).__name__)
            return vorgabe, True
    except Exception:  # noqa: BLE001
        return vorgabe, True


def warten(zeit_s: float = 2.0) -> bool:
    """Nur fuer Tests: wartet, bis nichts mehr laeuft."""
    ende = time.time() + zeit_s
    while time.time() < ende:
        with _SPERRE:
            if _laufend <= 0:
                return True
        time.sleep(0.01)
    return False
