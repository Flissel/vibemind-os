"""Anzeige des Sprachdienstes: ein kleines Fenster unten rechts, das niemandem im Weg ist.

``fenstertext`` macht aus einer ``Meldung`` den Text, ``FensterAnzeige`` zeigt ihn, ``StilleAnzeige`` merkt ihn
sich nur. Das Fenster nimmt nie den Fokus und lässt jeden Klick durch. Als Werkzeugfenster überspringt es der
Desktop-Space beim Auflisten (``blick.py``), und unter einem Punkt findet Windows das Fenster dahinter. Halten
diese Eigenschaften nicht, bleibt es unsichtbar: Lieber keine Anzeige als ein Klick des Ausführers daneben.

Der Desktop-Agent liest den ganzen Bildschirm. Darum nimmt Windows das Fenster aus Bildschirmaufnahmen heraus. Lehnt es
das ab, steht dort nur ``neutraler_text``, ohne Satz und ohne Bericht, und der volle Text auf der Konsole des Dienstes.
Nie in einer Datei: Ist stderr umgeleitet, gilt die Anzeige als ausgefallen.

Lässt sich ein Text auch beim zweiten Versuch nicht zeigen, endet ``laufen`` mit einem Fehler. Still weitermachen darf
die Anzeige nicht: Der Dienst nähme auf, und niemand sähe, was er verstanden hat.

Ungetestet: das echte Fenster, also ``laufen`` und ``_user32``. Die Tests öffnen kein Fenster; sie prüfen den
Text, wie lange er steht, und die Reihenfolge am Fenster mit nachgebautem tkinter und ``user32``.
"""
from __future__ import annotations

import logging
import math
import queue
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable

LOG = logging.getLogger("desktop.sprache.anzeige")

HOECHSTENS_ZEICHEN = 1200
HOECHSTENS_ZEILEN = 20
VERSCHWINDET_S = 20.0
_TAKT_MS = 100

_WEGE = "Verwerfen: Sprechtaste antippen. Alles anhalten: zweimal Esc"
_VORLAGEN = {
    "bereit": "",
    "hoert": "Ich höre zu …",
    "erkennt": "Ich erkenne …",
    "verstanden": f"Verstanden: „{{}}“\n{_WEGE}",
    "wartet": "{}",
    "laeuft": "Läuft: {}",
    "bericht": "{}",
    "hinweis": "{}",
    "fehler": "{}",
}
# Ohne Satz und Bericht. Auch in Hinweis und Fehler kann ein Bericht stecken, wenn mehrere Meldungen zusammenstehen.
_NEUTRAL = {
    "bereit": "",
    "hoert": "Ich höre zu …",
    "erkennt": "Ich erkenne …",
    "verstanden": f"Verstanden, starte gleich\n{_WEGE}",
    "wartet": "Ein Auftrag wartet",
    "laeuft": "Läuft",
    "bericht": "Bericht liegt vor: im PowerShell-Fenster",
    "hinweis": "Hinweis: im PowerShell-Fenster",
    "fehler": "Fehler: im PowerShell-Fenster",
}
_VERSCHWINDEN = ("bericht", "hinweis", "fehler")

_GWL_EXSTYLE = -20
_GA_ROOT = 2
_AUS_AUFNAHMEN = 0x11        # WDA_EXCLUDEFROMCAPTURE
_NICHT_DURCHLAESSIG = "Das Fenster ließe sich nicht durchklicken"
_MITLESBAR = "Das Fenster wäre in Bildschirmaufnahmen zu lesen"
_WARUM_NEUTRAL = ("Windows nimmt das Fenster des Sprachdienstes nicht aus Bildschirmaufnahmen heraus. Darum steht dort "
                  "nur, was gerade geschieht. Sätze und Berichte kommen hierher.")
_STILE = 0x08000000 | 0x00000020 | 0x00000080 | 0x00080000     # NOACTIVATE, TRANSPARENT, TOOLWINDOW, LAYERED


@dataclass(frozen=True)
class Meldung:
    art: str                         # eine aus _VORLAGEN
    text: str = field(repr=False)    # nie im repr: Hier steht der gesprochene Satz

    def __post_init__(self) -> None:
        if self.art not in _VORLAGEN:
            raise ValueError(f"Unbekannte Art einer Meldung: {self.art}")


def fenstertext(m: Meldung) -> str:
    """Höchstens ``HOECHSTENS_ZEICHEN`` und ``HOECHSTENS_ZEILEN``. Gekürzt wird der Text darin, nie die Zeile
    zum Verwerfen und Anhalten."""
    vorlage, text = _VORLAGEN[m.art], m.text
    zeilen = text.split("\n")
    platz = HOECHSTENS_ZEILEN - vorlage.count("\n")
    if len(zeilen) > platz:
        text = "\n".join(zeilen[:platz]) + " …"
    platz = HOECHSTENS_ZEICHEN - len(vorlage.format(""))
    if len(text) > platz:
        text = text[:platz - 1] + "…"
    return vorlage.format(text)


def neutraler_text(m: Meldung) -> str:
    """Was in einer Bildschirmaufnahme stehen darf."""
    return _NEUTRAL[m.art]


class AnzeigeFehler(RuntimeError):
    """Das Fenster lässt sich nicht gefahrlos zeigen; der Text darf angezeigt werden."""


class StilleAnzeige:
    def __init__(self) -> None:
        self.letzte = Meldung("bereit", "")

    def zeige(self, m: Meldung) -> None:
        self.letzte = m


class FensterAnzeige:
    """``zeige`` und ``schliessen`` gehen aus jedem Faden, ``laufen`` gehört in den Hauptfaden."""

    def __init__(self) -> None:
        self._neu: queue.Queue[Meldung] = queue.Queue()
        self._zu = False
        self._text = self._neutral = ""
        self._bis = math.inf

    def zeige(self, m: Meldung) -> None:
        self._neu.put(m)

    def schliessen(self) -> None:
        """Nur ein Merker: Strg+C ruft das im Hauptfaden, vielleicht während der die Sperre der Reihe hält."""
        self._zu = True

    def _schritt(self, jetzt: float) -> str | None:
        """Was jetzt im Fenster steht: leer heißt unsichtbar, ``None`` heißt Ende."""
        if self._zu:
            return None
        while True:
            try:
                m = self._neu.get_nowait()
            except queue.Empty:
                break
            self._text, self._neutral = fenstertext(m), neutraler_text(m)
            self._bis = jetzt + VERSCHWINDET_S if m.art in _VERSCHWINDEN else math.inf
        return self._text if jetzt < self._bis else ""

    def laufen(self, bereit: Callable[[], Any]) -> None:
        """Zeigt Meldungen, bis ``schliessen`` gerufen wird. Wirft, sobald sich nichts mehr zeigen lässt.

        ``bereit`` kommt einmal, sobald das Fenster steht: Stile bestätigt, Fokus zurückgegeben, noch unsichtbar.
        """
        import tkinter      # erst hier: Ohne Mikrofon läuft der Dienst ohne Fenster

        user32 = _user32()
        wurzel = _anlegen(tkinter.Tk, user32)
        try:
            if not _unberuehrbar(user32, wurzel.winfo_id()):
                raise AnzeigeFehler(_NICHT_DURCHLAESSIG)
            feld = tkinter.Label(wurzel, font=("Segoe UI", 11), fg="white", bg="#202020", padx=14, pady=10,
                                 justify="left", wraplength=440)
            feld.pack()
            fenster = _Fenster(wurzel, feld, user32)
            fenster.verborgen()     # sagt schon beim Start, wenn hier nur Neutrales stehen wird
            bereit()
            self._schleife(wurzel, fenster)
        finally:
            wurzel.destroy()

    def _schleife(self, wurzel: Any, fenster: _Fenster) -> None:
        gescheitert = False
        ausfall: Exception | None = None

        def zeige(text: str) -> None:
            nonlocal gescheitert
            try:
                fenster.zeige(text, self._neutral)
                gescheitert = False
            except Exception as fehler:
                if gescheitert:         # der nächste Takt versucht denselben Text noch einmal, aber nur einmal
                    raise
                gescheitert = True
                LOG.warning("Anzeige gescheitert (%s)", type(fehler).__name__)

        def takt() -> None:
            nonlocal ausfall
            try:
                text = self._schritt(time.monotonic())
                if text is None:
                    wurzel.quit()
                    return
                zeige(text)
                wurzel.after(_TAKT_MS, takt)
            except Exception as fehler:     # hier gefangen: tkinter schriebe ihn nur nach stderr und liefe weiter
                ausfall = fehler
                wurzel.quit()

        wurzel.after(0, takt)
        wurzel.mainloop()
        if ausfall is not None:
            raise ausfall


def _anlegen(bauen: Callable[[], Any], user32: Any) -> Any:
    """Das Fenster einmal ganz durchsichtig entstehen lassen und wieder verbergen.

    Windows kennt das äußere Fenster erst, wenn tkinter es zum ersten Mal zeigt, und das erste Fenster eines
    Programms kann dabei den Fokus bekommen. Darum geschieht das hier beim Start und nicht bei der ersten Meldung,
    mitten in der Arbeit des Betreibers oder des Ausführers.
    """
    vorn = user32.GetForegroundWindow()
    wurzel = bauen()
    # Was tkinter selbst am Fenster ändert, vor unseren Stilen: Es baut das äußere Fenster dabei neu.
    wurzel.attributes("-alpha", 0.0)
    wurzel.overrideredirect(True)
    wurzel.attributes("-topmost", True)
    wurzel.geometry("-24-72")       # Abstand vom rechten und vom unteren Rand, über der Taskleiste
    wurzel.update_idletasks()
    _unberuehrbar(user32, wurzel.winfo_id())        # das Ergebnis prüfen laufen und jedes Zeigen selbst
    # Vor dem Verbergen: Danach wären wir nicht mehr vorn, und Windows ließe uns niemanden mehr nach vorn holen.
    if vorn and user32.GetForegroundWindow() != vorn:
        user32.SetForegroundWindow(vorn)
    wurzel.withdraw()
    return wurzel


class _Fenster:
    """Zeigt und verbirgt das angelegte Fenster, und zeigt es nie ohne bestätigte Stile: dann ``AnzeigeFehler``."""

    def __init__(self, wurzel: Any, feld: Any, user32: Any) -> None:
        self._wurzel = wurzel
        self._feld = feld
        self._user32 = user32
        self._gezeigt: str | None = ""      # None: Der letzte Versuch scheiterte
        self._warum_gesagt = False

    def verborgen(self) -> bool:
        """Fehlt das Fenster in Bildschirmaufnahmen? Wenn nicht, sagt die Konsole einmal, was das heißt."""
        if _aus_aufnahmen(self._user32, self._wurzel.winfo_id()):
            return True
        if not self._warum_gesagt:
            _auf_die_konsole(_WARUM_NEUTRAL)
            self._warum_gesagt = True
        return False

    def zeige(self, text: str, neutral: str) -> None:
        """``neutral`` steht statt ``text`` da, wenn Bildschirmaufnahmen das Fenster enthielten."""
        if text == self._gezeigt:
            return
        self._gezeigt = None
        if text:
            self._pruefe_stile()
            verborgen = self.verborgen()        # bei jedem Zeigen neu: tkinter kann das Fenster neu gebaut haben
            self._feld.configure(text=text if verborgen else neutral)
            self._wurzel.update_idletasks()     # neue Größe, bevor es zu sehen ist
            self._wurzel.deiconify()
            self._wurzel.attributes("-alpha", 0.94)
            self._pruefe_stile()                # falls tkinter beim Zeigen die Stile neu geschrieben hat
            if verborgen and not _aus_aufnahmen(self._user32, self._wurzel.winfo_id()):
                self._wurzel.withdraw()
                raise AnzeigeFehler(_MITLESBAR)     # der nächste Versuch zeigt nur noch Neutrales
            if not verborgen and text != neutral:
                _auf_die_konsole(text)
        else:
            self._wurzel.withdraw()
        self._gezeigt = text

    def _pruefe_stile(self) -> None:
        if not _unberuehrbar(self._user32, self._wurzel.winfo_id()):
            self._wurzel.withdraw()
            raise AnzeigeFehler(_NICHT_DURCHLAESSIG)


def _auf_die_konsole(text: str) -> None:
    if sys.stderr is None or not sys.stderr.isatty():       # umgeleitet läge der Satz in einer Datei
        raise AnzeigeFehler(f"{_MITLESBAR}, und es gibt keine Konsole für den Text")
    print("".join(z if z.isprintable() or z == "\n" else " " for z in text), file=sys.stderr, flush=True)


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
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    return user32


def _aeusseres(user32: Any, kennung: int) -> Any:
    """``winfo_id`` ist nur das Innere. ``None``, solange es das Äußere noch nicht gibt; das Innere bleibt unberührt."""
    haupt = user32.GetAncestor(kennung, _GA_ROOT)
    return None if haupt == kennung else haupt


def _aus_aufnahmen(user32: Any, kennung: int) -> bool:
    """Nimmt das Fenster aus Bildschirmaufnahmen heraus. ``False``, wenn Windows es ablehnt."""
    haupt = _aeusseres(user32, kennung)
    return haupt is not None and bool(user32.SetWindowDisplayAffinity(haupt, _AUS_AUFNAHMEN))


def _unberuehrbar(user32: Any, kennung: int) -> bool:
    """Kein Fokus, Klicks gehen durch, kein eigenes Fenster in Listen. ``False``, wenn Windows es nicht annimmt."""
    haupt = _aeusseres(user32, kennung)
    if haupt is None:
        return False
    user32.SetWindowLongPtrW(haupt, _GWL_EXSTYLE, user32.GetWindowLongPtrW(haupt, _GWL_EXSTYLE) | _STILE)
    return user32.GetWindowLongPtrW(haupt, _GWL_EXSTYLE) & _STILE == _STILE
