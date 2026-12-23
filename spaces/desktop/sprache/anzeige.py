"""Anzeige des Sprachdienstes: ein kleines Fenster unten rechts, das niemandem im Weg ist.

``fenstertext`` macht aus einer ``Meldung`` den Text, ``FensterAnzeige`` zeigt ihn, ``StilleAnzeige`` merkt ihn
sich nur. Das Fenster nimmt nie den Fokus und lässt jeden Klick durch. Als Werkzeugfenster überspringt es der
Desktop-Space beim Auflisten (``blick.py``), und unter einem Punkt findet Windows das Fenster dahinter. Halten
diese Eigenschaften nicht, bleibt es unsichtbar: Lieber keine Anzeige als ein Klick des Ausführers daneben.

Ungetestet: das echte Fenster, also ``laufen`` und ``_user32``. Die Tests öffnen kein Fenster; sie prüfen den
Text, wie lange er steht, und die Stile an einem nachgebauten ``user32``.
"""
from __future__ import annotations

import logging
import math
import queue
import time
from dataclasses import dataclass, field
from typing import Any

LOG = logging.getLogger("desktop.sprache.anzeige")

HOECHSTENS_ZEICHEN = 1200
VERSCHWINDET_S = 20.0
_TAKT_MS = 100

_VORLAGEN = {
    "bereit": "",
    "hoert": "Ich höre zu …",
    "erkennt": "Ich erkenne …",
    "verstanden": "Verstanden: „{}“\nAbbrechen: zweimal Esc",
    "laeuft": "Läuft: {}",
    "bericht": "{}",
    "hinweis": "{}",
    "fehler": "{}",
}
_VERSCHWINDEN = ("bericht", "hinweis", "fehler")

_GWL_EXSTYLE = -20
_GA_ROOT = 2
_STILE = 0x08000000 | 0x00000020 | 0x00000080 | 0x00080000     # NOACTIVATE, TRANSPARENT, TOOLWINDOW, LAYERED


@dataclass(frozen=True)
class Meldung:
    art: str                         # eine aus _VORLAGEN
    text: str = field(repr=False)    # nie im repr: Hier steht der gesprochene Satz

    def __post_init__(self) -> None:
        if self.art not in _VORLAGEN:
            raise ValueError(f"Unbekannte Art einer Meldung: {self.art}")


def fenstertext(m: Meldung) -> str:
    """Höchstens ``HOECHSTENS_ZEICHEN``. Gekürzt wird der Text darin, nie die Zeile zum Abbrechen."""
    vorlage = _VORLAGEN[m.art]
    platz = HOECHSTENS_ZEICHEN - len(vorlage.format(""))
    return vorlage.format(m.text if len(m.text) <= platz else m.text[:platz - 1] + "…")


class StilleAnzeige:
    def __init__(self) -> None:
        self.letzte = Meldung("bereit", "")

    def zeige(self, m: Meldung) -> None:
        self.letzte = m


class FensterAnzeige:
    """``zeige`` und ``schliessen`` gehen aus jedem Faden, ``laufen`` gehört in den Hauptfaden."""

    def __init__(self) -> None:
        self._neu: queue.Queue[Meldung | None] = queue.Queue()      # None: schließen
        self._text = ""
        self._bis = math.inf

    def zeige(self, m: Meldung) -> None:
        self._neu.put(m)

    def schliessen(self) -> None:
        self._neu.put(None)

    def _schritt(self, jetzt: float) -> str | None:
        """Was jetzt im Fenster steht: leer heißt unsichtbar, ``None`` heißt Ende."""
        while True:
            try:
                m = self._neu.get_nowait()
            except queue.Empty:
                break
            if m is None:
                return None
            self._text = fenstertext(m)
            self._bis = jetzt + VERSCHWINDET_S if m.art in _VERSCHWINDEN else math.inf
        return self._text if jetzt < self._bis else ""

    def laufen(self) -> None:
        """Zeigt Meldungen, bis ``schliessen`` gerufen wird."""
        import tkinter      # erst hier: Ohne Mikrofon läuft der Dienst ohne Fenster

        user32 = _user32()
        wurzel = tkinter.Tk()
        wurzel.withdraw()
        # Alles, was tkinter selbst am Fenster ändert, vor unseren Stilen: Es baut das Hauptfenster dabei neu.
        wurzel.overrideredirect(True)
        wurzel.attributes("-topmost", True)
        wurzel.attributes("-alpha", 0.0)
        wurzel.geometry("-24-72")       # Abstand vom rechten und vom unteren Rand, über der Taskleiste
        feld = tkinter.Label(wurzel, font=("Segoe UI", 11), fg="white", bg="#202020", padx=14, pady=10,
                             justify="left", wraplength=440)
        feld.pack()
        gezeigt = ""

        def takt() -> None:
            nonlocal gezeigt
            text = self._schritt(time.monotonic())
            if text is None:
                wurzel.quit()
                return
            wurzel.after(_TAKT_MS, takt)        # vor dem Zeichnen: Ein Fehler dort beendet die Anzeige nicht
            if text == gezeigt:
                return
            gezeigt = text
            if not text:
                wurzel.withdraw()
                return
            feld.configure(text=text)
            wurzel.update_idletasks()
            _unberuehrbar(user32, wurzel.winfo_id())
            wurzel.deiconify()
            wurzel.update_idletasks()
            # Beim ersten Mal kann das Hauptfenster gerade erst entstanden sein; bis hier war es ganz durchsichtig.
            if _unberuehrbar(user32, wurzel.winfo_id()):
                wurzel.attributes("-alpha", 0.94)
            else:
                wurzel.withdraw()
                LOG.warning("Anzeige bleibt aus: Das Fenster ließe sich nicht durchklicken")

        wurzel.after(0, takt)
        try:
            wurzel.mainloop()
        finally:
            wurzel.destroy()


def _user32() -> Any:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    # Ohne die Angaben kürzt ctypes Fenster-Kennungen auf 32 Bit.
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    return user32


def _unberuehrbar(user32: Any, kennung: int) -> bool:
    """Kein Fokus, Klicks gehen durch, kein eigenes Fenster in Listen. ``False``, wenn Windows es nicht annimmt."""
    haupt = user32.GetAncestor(kennung, _GA_ROOT)       # winfo_id ist nur das Innere, die Stile gehören nach außen
    if haupt in (None, kennung):                        # das Äußere gibt es noch nicht; das Innere nicht anfassen
        return False
    user32.SetWindowLongPtrW(haupt, _GWL_EXSTYLE, user32.GetWindowLongPtrW(haupt, _GWL_EXSTYLE) | _STILE)
    return user32.GetWindowLongPtrW(haupt, _GWL_EXSTYLE) & _STILE == _STILE
