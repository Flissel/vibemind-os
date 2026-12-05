"""Datenklassen des Portfolios und die Pruefung einzelner Werte. Ohne Ein- und Ausgabe.

Ein Projekt hat Anteile, je Abteilung einen. Ein Anteil hat Arbeitspakete mit Aufwand in
Personentagen. Fortschritt ist kein Feld: er wird aus den Arbeitspaketen gerechnet
(siehe fortschritt.py). Felder fuer Geld oder Bankdaten gibt es nicht.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

Stufe = Literal["mitarbeit", "leitung", "geschaeftsfuehrung"]
ProjektStand = Literal["vorhaben", "in_pruefung", "angenommen", "laeuft", "abgeschlossen",
                       "abgelehnt", "zurueckgestellt", "ruht", "abgebrochen"]
PaketStand = Literal["offen", "in_arbeit", "erledigt"]
Art = Literal["intern", "extern"]
Vertragsstand = Literal["kein", "angebot", "beauftragt", "unterschrieben"]

_MONAT = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")  # nur ASCII-Ziffern, sonst ordnet der Textvergleich falsch
_AUFWAND_MIN = 1
_AUFWAND_MAX = 5000


@dataclass(frozen=True)
class Abteilung:
    id: str
    name: str


@dataclass(frozen=True)
class Mitglied:
    id: str
    name: str
    abteilung_id: str
    stufe: Stufe


@dataclass(frozen=True)
class Projekt:
    id: str
    name: str
    stand: ProjektStand
    art: Art
    auftraggeber: str
    projektleitung_id: str
    eingereicht_von_id: str
    eingereicht_am: datetime
    vertragsstand: Vertragsstand = "kein"
    termin: date | None = None


@dataclass(frozen=True)
class Anteil:
    """Der Teil eines Projekts, den eine Abteilung von `start_monat` bis `end_monat` traegt."""

    id: str
    projekt_id: str
    abteilung_id: str
    start_monat: str
    end_monat: str


@dataclass(frozen=True)
class Arbeitspaket:
    """Ein Stueck Arbeit eines Anteils, Aufwand in ganzen Personentagen."""

    id: str
    anteil_id: str
    titel: str
    aufwand_pt: int
    stand: PaketStand = "offen"
    erledigt_von_id: str | None = None
    erledigt_am: datetime | None = None
    auftrag_id: str | None = None  # Verweis ins Auftragsbuch, erst ab Stufe 4 gefuellt


@dataclass(frozen=True)
class VerlaufsEintrag:
    """Eine Aenderung an einem Projekt: wer, wann, welche Art, von welchem zu welchem Wert."""

    id: str
    projekt_id: str
    zeit: datetime
    urheber_id: str
    art: str
    alt: str
    neu: str


def monat_gueltig(wert: str) -> bool:
    """Ein Monat ist `JJJJ-MM` mit Monat 01 bis 12."""
    return _MONAT.fullmatch(wert) is not None


def aufwand_gueltig(wert: object) -> bool:
    """Aufwand ist eine ganze Zahl von 1 bis 5000 Personentagen; `True`/`False` zaehlen nicht."""
    return isinstance(wert, int) and not isinstance(wert, bool) and _AUFWAND_MIN <= wert <= _AUFWAND_MAX
