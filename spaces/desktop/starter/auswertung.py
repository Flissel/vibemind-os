"""Was die Ausgabe und der Endwert des fremden Programms bedeuten. Rein: ohne Prozess und ohne Log.

Die Ausgabe ist fremder Text. Eine Antwort (``say:``) kann Zeilenumbrüche enthalten und damit jede andere Zeile
vortäuschen. Darum wertet jede Zeile eine Aufgabe höchstens ab: Fertig macht sie allein der Endwert 0, wenn
nichts dagegen spricht.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

TEXT_HOECHSTENS = 500

_ESC = "stopped: Esc pressed twice"
_BESTAETIGUNG = "log: confirm false"
_BUDGET = "budget: abgelehnt (tagesgrenze)"
_ZEIT = "timed out before the task ended"
_ANTWORT = "say: "
_FEHLER = "error:"                       # ohne Leerzeichen: Auch eine leere Fehlerzeile zählt
_FEHLER_OHNE_TEXT = "Fehler ohne Text"
_SCHRITT = re.compile(r"\S{1,80} ok=(true|false)\b")      # nur mit match


@dataclass(frozen=True)
class Merkmale:
    esc: bool = False
    bestaetigung: bool = False
    budget: bool = False
    zeit: bool = False
    schritte: int = 0
    gesagt: str = ""
    fehler: str = ""


@dataclass(frozen=True)
class Ergebnis:
    zustand: str
    grund: str
    ergebnis: str
    schritte: int


class Zeilenleser:
    """Sammelt die Merkmale Zeile für Zeile, ohne die Zeilen zu behalten."""

    def __init__(self) -> None:
        self._esc = self._bestaetigung = self._budget = self._zeit = False
        self._schritte = 0
        self._gesagt = ""
        self._fehler: str | None = None          # None: noch keine Fehlerzeile gesehen

    def ausgabe(self, zeile: str) -> None:
        zeile = zeile.rstrip("\r\n")
        self._budget_suchen(zeile)
        if zeile.startswith(_ANTWORT):           # zuerst: „say: ok=true“ ist eine Antwort, kein Schritt
            self._gesagt = _sauber(zeile[len(_ANTWORT):])
        elif zeile == _ESC:
            self._esc = True
        elif zeile.startswith(_BESTAETIGUNG):
            self._bestaetigung = True
        elif _SCHRITT.match(zeile):
            self._schritte += 1

    def fehlerausgabe(self, zeile: str) -> None:
        self._budget_suchen(zeile)
        # Nur die erste: Danach können die Titel aller sichtbaren Fenster folgen.
        if self._fehler is None and zeile.startswith(_FEHLER):
            self._fehler = _sauber(zeile[len(_FEHLER):]) or _FEHLER_OHNE_TEXT    # leer hieße: nie gesehen
            self._zeit = _ZEIT in zeile

    def merkmale(self) -> Merkmale:
        return Merkmale(esc=self._esc, bestaetigung=self._bestaetigung, budget=self._budget, zeit=self._zeit,
                        schritte=self._schritte, gesagt=self._gesagt, fehler=self._fehler or "")

    def _budget_suchen(self, zeile: str) -> None:
        if _BUDGET in zeile and not zeile.startswith("say:"):
            self._budget = True


def auswerten(endwert: int | None, m: Merkmale, *, angehalten: str | None = None) -> Ergebnis:
    """``angehalten`` ist der Grund, aus dem der Starter selbst beendet hat. Er geht allem vor."""
    zustand, grund = _lage(endwert, m, angehalten)
    text = m.gesagt if zustand == "fertig" else m.fehler or m.gesagt
    return Ergebnis(zustand=zustand, grund=grund, ergebnis=text, schritte=m.schritte)


def _lage(endwert: int | None, m: Merkmale, angehalten: str | None) -> tuple[str, str]:
    """Zustand und Grund; die erste zutreffende Zeile gewinnt."""
    if angehalten is not None:
        return ("abgebrochen" if angehalten in ("gestoppt", "not_aus") else "fehlgeschlagen"), angehalten
    if m.esc:
        return "abgebrochen", "gestoppt"
    if type(endwert) is not int or endwert not in (0, 1, 2, 3):      # auch True und False sind kein Endwert
        return "fehlgeschlagen", "zweiter_abgebrochen"
    if endwert == 2:
        return "fehlgeschlagen", "zweiter_aufruf_falsch"
    if endwert == 3:
        return "fehlgeschlagen", "zweiter_anderer_laeuft"
    if m.budget:
        return "fehlgeschlagen", "budget_erschoepft"
    if m.bestaetigung:
        return "fehlgeschlagen", "braucht_bestaetigung"
    if endwert == 0 and not m.zeit and not m.fehler:                 # eine Fehlerzeile spricht gegen den Endwert 0
        return "fertig", "zweiter_meldet_fertig"
    if m.zeit:
        return "fehlgeschlagen", "zeitgrenze"
    return "fehlgeschlagen", "zweiter_gescheitert"


def _sauber(text: str) -> str:
    """Fremder Text in einer Zeile, ohne Steuer- und Richtungszeichen (wie ``_sauber`` im Brain)."""
    zeichen = (z if unicodedata.category(z)[0] not in "CZ" else " " for z in text[:TEXT_HOECHSTENS * 4])
    return " ".join("".join(zeichen).split())[:TEXT_HOECHSTENS].rstrip()
