"""Referenzpunkt (E2): ein kleiner Punkt ueber allem, dort wo EyeTerm den Blick vermutet.

Entscheidung 29.11.2026: keine Mausbewegung, sondern nur ein Punkt zum Abgleichen.
Das Fenster ist durchsichtig, liegt ueber allem, bekommt keinen Fokus und laesst jeden Klick
durch (WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW). Es klickt und
tippt nicht. Waehrend der Kalibrierung zeigt es statt des Blicks das Ziel (groesser, andere Farbe).

Tkinter laeuft nur in seinem eigenen Faden; ``setze``/``ziel``/``sichtbar`` legen nur Werte ab,
die der Faden 30-mal je Sekunde abholt.
"""

from __future__ import annotations

import logging
import sys
import threading
from typing import Optional, Tuple

logger = logging.getLogger("eyeterm.punkt")

_SCHLUESSELFARBE = "#ff00fe"  # wird durchsichtig
_BLICK_FARBE = "#00c8ff"
_ZIEL_FARBE = "#ff6400"

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
KLICK_DURCH = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE


class ReferenzPunkt:
    def __init__(self, radius: int = 8, ziel_radius: int = 16) -> None:
        self._r = radius
        self._zr = ziel_radius
        self._pos: Optional[Tuple[int, int]] = None
        self._ziel: Optional[Tuple[int, int]] = None
        self._an = False
        self._halt = threading.Event()
        self._faden: Optional[threading.Thread] = None

    # Aufrufe aus dem Ablauf (beliebiger Faden)

    def setze(self, x: int, y: int) -> None:
        self._pos = (int(x), int(y))

    def ziel(self, punkt: Optional[Tuple[int, int]]) -> None:
        self._ziel = None if punkt is None else (int(punkt[0]), int(punkt[1]))

    def sichtbar(self, an: bool) -> None:
        self._an = bool(an)
        if self._an and (self._faden is None or not self._faden.is_alive()):
            self._halt.clear()
            self._faden = threading.Thread(target=self._fenster, name="eyeterm-punkt", daemon=True)
            self._faden.start()

    def stop(self) -> None:
        self._halt.set()
        if self._faden is not None:
            self._faden.join(timeout=2)
        self._faden = None

    # Fenster-Faden

    def _fenster(self) -> None:
        try:
            import tkinter as tk
        except Exception:  # noqa: BLE001
            logger.debug("tkinter fehlt, kein Referenzpunkt")
            return
        if sys.platform == "win32":
            try:  # nur dieser Faden: Pixel wie Windows sie meldet (Monitore mit Skalierung)
                import ctypes
                ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:  # noqa: BLE001
                pass
        groesse = 2 * self._zr + 2
        wurzel = tk.Tk()
        wurzel.overrideredirect(True)
        wurzel.attributes("-topmost", True)
        wurzel.configure(bg=_SCHLUESSELFARBE)
        try:
            wurzel.attributes("-transparentcolor", _SCHLUESSELFARBE)
        except Exception:  # noqa: BLE001
            pass
        flaeche = tk.Canvas(wurzel, width=groesse, height=groesse, bg=_SCHLUESSELFARBE,
                            highlightthickness=0, bd=0)
        flaeche.pack()
        wurzel.geometry(f"{groesse}x{groesse}+-10000+-10000")
        wurzel.update_idletasks()
        _klick_durch(wurzel)

        def zeichnen() -> None:
            if self._halt.is_set():
                wurzel.destroy()
                return
            ziel, pos = self._ziel, self._pos
            punkt, r, farbe = (ziel, self._zr, _ZIEL_FARBE) if ziel else (pos, self._r, _BLICK_FARBE)
            if not self._an or punkt is None:
                wurzel.withdraw()
            else:
                flaeche.delete("all")
                m = groesse // 2
                flaeche.create_oval(m - r, m - r, m + r, m + r, fill=farbe, outline="white", width=2)
                wurzel.geometry(f"+{punkt[0] - m}+{punkt[1] - m}")
                wurzel.deiconify()
                wurzel.attributes("-topmost", True)
            wurzel.after(33, zeichnen)

        wurzel.after(33, zeichnen)
        try:
            wurzel.mainloop()
        except Exception:  # noqa: BLE001
            pass


def _klick_durch(wurzel) -> None:
    """Fenster fuer Maus und Fokus unsichtbar machen (nur Windows)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(wurzel.winfo_id()) or wurzel.winfo_id()
        stil = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, stil | KLICK_DURCH)
    except Exception:  # noqa: BLE001
        logger.debug("Klick-durch nicht gesetzt")
