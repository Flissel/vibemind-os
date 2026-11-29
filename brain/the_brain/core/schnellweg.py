"""Schneller Weg fuer feste Saetze (Gehirn-Plan, Schritt 4c).

Gemessen am 29.11.2026 an 528 Saetzen: Ein Satz braucht im Mittel 2,0 s. Davon liegen 0,9 s im
ausgefuehrten Schritt und 1,0 s drumherum - fast gleich viel bei jeder Faehigkeit. Der
Ausfuehrer (core/plan_executor.py) rechnet je Satz fuenf bis sechs Einbettungen zu je 130 bis
200 ms, auch wenn der Weg schon feststeht:

    vor dem Schritt   aehnliche fruehere Entscheidungen und die Selbsteinschaetzung suchen
    im Schritt        drei Wissenstreffer fuer die Anzeige suchen
    nach dem Schritt  Plan und Schritt in den Graphen, die Entscheidung ins Gedaechtnis, die
                      Selbsteinschaetzung fortschreiben, die Zusammenfassung ins Episoden-Gedaechtnis

Fuer einen FESTEN Satz mit genau einem Schritt (Muster hat entschieden, kein Planer, kein Modell)
gilt mit ``SCHNELLWEG=1``:

  * vor dem Schritt wird nichts gesucht - das Ergebnis liest bei einem festen Weg niemand;
  * die Wissenstreffer fuer die Anzeige entfallen;
  * alles nach dem Schritt wird weiter geschrieben, aber im Hintergrund: die Antwort wartet
    nicht mehr darauf.

Planer-Saetze, Ketten und Agenten-Auftraege laufen unveraendert.

Der Nachlauf ist ein Faden mit begrenzter Warteschlange. Ist sie voll, wird sofort an Ort und
Stelle geschrieben: es geht nichts verloren, der Satz ist dann nur so langsam wie bisher. Stuerzt
das Gehirn ab, waehrend etwas in der Schlange liegt, fehlt dieser Eintrag im Gedaechtnis.

Schalter: ``SCHNELLWEG`` (Vorgabe 0 = aus, alles wie bisher).
"""
from __future__ import annotations

import logging
import os
import queue
import threading
import time
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger("brain.schnellweg")

WARTESCHLANGE_MAX = 200
# Stufen aus core/entscheidung_graph.stufe_aus_plan, bei denen ein Muster entschieden hat.
FESTE_STUFEN = frozenset({"abkuerzung-regex", "ideen-fest", "lesesatz-fest", "sales-fest"})


def an() -> bool:
    return os.environ.get("SCHNELLWEG", "0") in ("1", "true", "True")


def fester_satz(plan: Any) -> bool:
    """Ein Plan mit genau einem Schritt, den ein festes Muster gebaut hat. Wirft nie."""
    try:
        from core.entscheidung_graph import stufe_aus_plan

        hops = getattr(plan, "hops", None)
        if not isinstance(hops, list) or len(hops) != 1:
            return False
        return stufe_aus_plan(getattr(plan, "plan_id", None)) in FESTE_STUFEN
    except Exception:  # noqa: BLE001
        return False


def gilt(plan: Any) -> bool:
    """Laeuft dieser Plan auf dem schnellen Weg?"""
    return an() and fester_satz(plan)


class Nachlauf:
    """Ein Faden, eine begrenzte Warteschlange. ``nachher`` blockiert nie und verliert nichts."""

    def __init__(self, maxsize: int = WARTESCHLANGE_MAX) -> None:
        self._schlange: "queue.Queue[Callable[[], Any]]" = queue.Queue(maxsize=maxsize)
        self.zaehler: Dict[str, int] = {"gemeldet": 0, "erledigt": 0, "fehler": 0, "sofort": 0,
                                        "letzte_ms": -1}
        self._faden: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def _starten(self) -> None:
        with self._lock:
            if self._faden is None or not self._faden.is_alive():
                self._faden = threading.Thread(target=self._schleife, name="Schnellweg-Nachlauf", daemon=True)
                self._faden.start()

    def _einen(self, arbeit: Callable[[], Any]) -> None:
        beginn = time.monotonic()
        try:
            arbeit()
            self.zaehler["erledigt"] += 1
        except Exception as e:  # noqa: BLE001 - das Schreiben war schon vorher "best effort"
            self.zaehler["fehler"] += 1
            logger.debug(f"[schnellweg] Nachlauf fehlgeschlagen: {type(e).__name__}")
        finally:
            self.zaehler["letzte_ms"] = int((time.monotonic() - beginn) * 1000)

    def nachher(self, arbeit: Callable[[], Any]) -> bool:
        """Fuehrt ``arbeit`` spaeter im Hintergrund aus. True = eingereiht. Ist die Schlange voll,
        laeuft sie sofort hier (False): nichts geht verloren. Wirft nie."""
        try:
            self._schlange.put_nowait(arbeit)
        except queue.Full:
            self.zaehler["sofort"] += 1
            self._einen(arbeit)
            return False
        self.zaehler["gemeldet"] += 1
        self._starten()
        return True

    def _schleife(self) -> None:
        while True:
            arbeit = self._schlange.get()
            try:
                self._einen(arbeit)
            finally:
                self._schlange.task_done()

    def warten(self, zeit_s: float = 2.0) -> bool:
        """Nur fuer Tests: wartet, bis die Schlange leer ist."""
        ende = time.time() + zeit_s
        while time.time() < ende:
            if self._schlange.unfinished_tasks == 0:
                return True
            time.sleep(0.01)
        return False


_NACHLAUF: Optional[Nachlauf] = None
_NACHLAUF_LOCK = threading.Lock()


def nachlauf() -> Nachlauf:
    global _NACHLAUF
    with _NACHLAUF_LOCK:
        if _NACHLAUF is None:
            _NACHLAUF = Nachlauf()
        return _NACHLAUF


def nachher(arbeit: Callable[[], Any]) -> bool:
    """``arbeit`` im Hintergrund ausfuehren (siehe ``Nachlauf.nachher``). Wirft nie."""
    try:
        return nachlauf().nachher(arbeit)
    except Exception:  # noqa: BLE001
        try:
            arbeit()
        except Exception:  # noqa: BLE001
            pass
        return False


def zaehler() -> Dict[str, Any]:
    """Schalter und Zaehler fuer /api/decision_graph/stats."""
    return {"an": an(), **(dict(_NACHLAUF.zaehler) if _NACHLAUF is not None else {})}
