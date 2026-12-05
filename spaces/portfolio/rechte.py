"""Wer was aendern darf. Ohne Ein- und Ausgabe.

Den Stand eines Arbeitspakets setzt jedes Mitglied der Abteilung, der der Anteil gehoert.
Planen (Arbeitspaket anlegen, Aufwand setzen) darf nur die Leitung dieser Abteilung.
Anteile anlegen darf nur die Projektleitung. Die Stufe `geschaeftsfuehrung` gibt keine
zusaetzlichen Rechte: sie plant nicht und legt Anteile nur an, wenn sie Projektleitung ist.
"""
from __future__ import annotations

from spaces.portfolio.modell import Anteil, Mitglied, Projekt


def darf_stand_setzen(wer: Mitglied, anteil: Anteil) -> bool:
    """Jedes Mitglied der Abteilung des Anteils."""
    return wer.abteilung_id == anteil.abteilung_id


def darf_planen(wer: Mitglied, anteil: Anteil) -> bool:
    """Arbeitspaket anlegen, Aufwand setzen: nur Stufe `leitung` derselben Abteilung."""
    return wer.stufe == "leitung" and wer.abteilung_id == anteil.abteilung_id


def darf_fuehren(wer: Mitglied, projekt: Projekt) -> bool:
    """Anteile anlegen: nur die Projektleitung."""
    return wer.id == projekt.projektleitung_id
