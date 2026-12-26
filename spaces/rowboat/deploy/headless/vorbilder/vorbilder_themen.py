"""Abschnitte und Suchsaetze aus einem Markenprofil (``Marke.md``) lesen.

Reine Funktionen auf dem Text der Datei, keine Ein-/Ausgabe. Ein Abschnitt beginnt mit ``## <Name>`` am Zeilenanfang
und reicht bis zur naechsten solchen Zeile; andere Ueberschriften trennen nicht. HTML-Kommentare zaehlen nicht zum
Text, BOM und CRLF (Windows-Schreiber) sind ohne Wirkung.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import NamedTuple

SAETZE_MAX = 6                   # je Marke
SATZ_MAX = 100                   # Zeichen, ohne Aufzaehlungszeichen und ohne "en:"

_KOMMENTAR = re.compile(r"<!--.*?-->", re.DOTALL)
_ENGLISCH = re.compile(r"en:", re.IGNORECASE)


@dataclass(frozen=True)
class Suchsatz:
    satz: str
    sprache: str                 # "de" oder "en"


class Themen(NamedTuple):
    saetze: list[Suchsatz]
    ausgelassen: list[str]       # zu lang oder ueber der Hoechstzahl, in der Reihenfolge der Datei


def abschnitt(text: str, name: str) -> str:
    """Text des ersten Abschnitts ``## <name>`` ohne Leerraum an den Raendern; leer, wenn er fehlt."""
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    zeilen: list[str] = []
    drin = False
    for zeile in _KOMMENTAR.sub("", text).split("\n"):
        if zeile.startswith("## "):
            if drin:
                break
            drin = zeile[3:].strip() == name
        elif drin:
            zeilen.append(zeile)
    return "\n".join(zeilen).strip()


def themen_lesen(text: str) -> Themen:
    """Je Zeile unter ``## Themen`` ein Suchsatz, mit ``en:`` am Anfang englisch, sonst deutsch.

    Doppelte (gleiche Sprache, ohne Gross/Klein) fallen still weg; sie stehen nicht in ``ausgelassen``. Kein Satz
    beginnt mit ``-``, ``*`` oder Leerraum, auch nicht nach ``en:``: Davon haengt ab, dass die Ablage die Saetze der
    zweiten Klasse (``*erklaer:``) von denen der Kurzvideos unterscheidet.
    """
    saetze: list[Suchsatz] = []
    ausgelassen: list[str] = []
    gesehen: set[tuple[str, str]] = set()
    for zeile in abschnitt(text, "Themen").split("\n"):
        satz = " ".join(zeile.split()).lstrip("-* ")
        sprache = "de"
        if _ENGLISCH.match(satz):
            satz, sprache = satz[3:].lstrip("-* "), "en"
        schluessel = (satz.casefold(), sprache)
        if not satz or schluessel in gesehen:
            continue
        gesehen.add(schluessel)
        if len(satz) > SATZ_MAX or len(saetze) >= SAETZE_MAX:
            ausgelassen.append(satz)
        else:
            saetze.append(Suchsatz(satz, sprache))
    return Themen(saetze, ausgelassen)
