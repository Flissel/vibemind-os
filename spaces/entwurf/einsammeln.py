"""Einsammeln: kopiert die Dateien eines Projekts aus dem Entwurfswerkzeug in den Ordner einer Fassung.

Namen, Groessen und Inhalte sind fremde Eingabe. Was nicht passt, wird uebergangen und vermerkt;
nur ohne index.html ist das Ergebnis unbrauchbar.
"""
from __future__ import annotations

from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TypeVar

from spaces.entwurf import pfade
from spaces.entwurf.werkzeug import Datei, Werkzeug, WerkzeugFehler

_T = TypeVar("_T")

DATEI_MAX = 5 * 1024 * 1024
FASSUNG_MAX = 50 * 1024 * 1024
DATEIEN_MAX = 500

_STARTSEITE = "index.html"
_EIGENE = "DESIGN.md"  # hat der Dienst selbst hochgeladen, gehoert nicht zum Prototyp
_NAMEN_MAX = 5
_NAME_LAENGE = 80


class KeineStartseite(Exception):
    def __init__(self, vermerke: list[str]) -> None:
        super().__init__("index.html fehlt")
        self.vermerke = vermerke


class Abgebrochen(Exception):
    pass


def einsammeln(werkzeug: Werkzeug, projekt: str, ziel: Path, abgebrochen: Callable[[], bool],
               pausieren: Callable[[], object] = lambda: None) -> list[str]:
    """Legt `ziel` neu an, fuellt es und gibt die Vermerke zurueck. Bei einer Ausnahme raeumt der Aufrufer auf.

    `pausieren` laeuft vor jedem zweiten Versuch.
    """
    ziel.mkdir(parents=True)
    abrufen = partial(_mit_zweitem_versuch, abgebrochen, pausieren)
    uebergangen: dict[str, list[str]] = {}  # Grund -> Pfade
    summe = abrufe = 0
    startseite = False
    for datei, teile in _auswahl(abrufen(werkzeug.dateien, projekt), uebergangen):
        groesse = datei.groesse or 0
        grund = None
        if not startseite and datei.pfad != _STARTSEITE:  # sie steht vorn, also kommt sie nicht mehr
            grund = "Ohne index.html nicht geholt"
        elif groesse > DATEI_MAX:
            grund = "Zu groß"
        elif summe + groesse > FASSUNG_MAX:
            grund = "Fassung zu groß"
        elif abrufe == DATEIEN_MAX:  # Abrufe statt Dateien: Sonst hielte eine lange Liste den Dienst beliebig auf.
            grund = "Zu viele Dateien"
        else:
            if abgebrochen():
                raise Abgebrochen
            abrufe += 1
            platz = FASSUNG_MAX - summe
            inhalt = abrufen(werkzeug.datei_holen, projekt, datei.pfad, min(DATEI_MAX, platz))
            if inhalt is None:
                grund = "Zu groß" if platz >= DATEI_MAX else "Fassung zu groß"
            elif not _schreiben(ziel.joinpath(*teile), inhalt):
                grund = "Nicht speicherbar"
            else:
                startseite = True
                summe += len(inhalt)
                if datei.groesse not in (None, len(inhalt)):
                    grund = "Größe weicht ab"  # gespeichert, aber vielleicht hat das Werkzeug den Inhalt umgebaut
        if grund:
            uebergangen.setdefault(grund, []).append(datei.pfad)
    if abgebrochen():
        raise Abgebrochen
    vermerke = [_vermerk(grund, namen) for grund, namen in uebergangen.items()]
    if not startseite:
        raise KeineStartseite(vermerke)
    return vermerke


def _mit_zweitem_versuch(abgebrochen: Callable[[], bool], pausieren: Callable[[], object],
                         abruf: Callable[..., _T], *angaben: object) -> _T:
    """Der Lauf ist fertig und gezaehlt, ein Aussetzer soll ihn nicht kosten. Eine Ablehnung gilt sofort."""
    try:
        return abruf(*angaben)
    except WerkzeugFehler as fehler:
        if fehler.art == "abgelehnt":
            raise
    pausieren()
    if abgebrochen():
        raise Abgebrochen
    return abruf(*angaben)


def _auswahl(liste: list[Datei], uebergangen: dict[str, list[str]]) -> list[tuple[Datei, tuple[str, ...]]]:
    """Dateien mit sicherem Pfad und erlaubter Endung, index.html zuerst, von jeder Schreibweise nur die erste."""
    auswahl = {}
    for datei in sorted(liste, key=lambda datei: datei.pfad != _STARTSEITE):
        teile = pfade.teile(datei.pfad)
        schluessel = datei.pfad.lower()  # Windows unterscheidet Gross und Klein nicht, auch nicht bei Ordnern
        if datei.pfad == _EIGENE:
            continue
        if pfade.versteckt(datei.pfad):  # Einstellungen und Ablagen von Werkzeugen, manchmal mit Schluesseln
            uebergangen.setdefault("Versteckte Datei", []).append(datei.pfad)
        elif teile is None:
            uebergangen.setdefault("Name nicht erlaubt", []).append(datei.pfad)
        elif pfade.endung(teile) not in pfade.INHALTSTYPEN:
            uebergangen.setdefault("Endung nicht erlaubt", []).append(datei.pfad)
        elif schluessel in auswahl:
            uebergangen.setdefault("Name doppelt", []).append(datei.pfad)
        else:
            auswahl[schluessel] = datei, teile
    return list(auswahl.values())


def _schreiben(pfad: Path, inhalt: bytes) -> bool:
    """False, wenn Windows den Pfad nicht annimmt, er schon belegt ist oder der Platz nicht reicht."""
    try:
        pfad.parent.mkdir(parents=True, exist_ok=True)
        datei = pfad.open("xb")  # x: Auch was `lower` nicht als gleich erkennt, ueberschreibt nichts.
    except OSError:
        return False
    try:
        with datei:
            datei.write(inhalt)
    except OSError:
        pfad.unlink()  # sonst laege eine halbe Datei in der Fassung
        return False
    return True


def _vermerk(grund: str, namen: list[str]) -> str:
    gezeigt = [_sauber(name) for name in namen[:_NAMEN_MAX]]
    if len(namen) > _NAMEN_MAX:
        gezeigt.append("…")
    return f"{grund}: {len(namen)} {'Datei' if len(namen) == 1 else 'Dateien'} ({', '.join(gezeigt)})"


def _sauber(name: str) -> str:
    # isprintable schliesst neben Steuerzeichen auch einzelne Surrogate und Zeichen aus, die die Leserichtung drehen.
    return "".join(zeichen if zeichen.isprintable() else "?" for zeichen in name[:_NAME_LAENGE])
