"""Datenklassen des Portfolios und die Pruefung einzelner Werte. Ohne Ein- und Ausgabe.

Ein Projekt hat Anteile, je Abteilung einen. Ein Anteil hat Arbeitspakete mit Aufwand in
Personentagen. Fortschritt ist kein Feld: er wird aus den Arbeitspaketen gerechnet
(siehe fortschritt.py). Felder fuer Geld oder Bankdaten gibt es nicht. Die Angaben eines
eingereichten Vorhabens stehen in eingang.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, get_args

Stufe = Literal["mitarbeit", "leitung", "geschaeftsfuehrung"]
ProjektStand = Literal["vorhaben", "in_pruefung", "angenommen", "laeuft", "abgeschlossen",
                       "abgelehnt", "zurueckgestellt", "ruht", "abgebrochen"]
PaketStand = Literal["offen", "in_arbeit", "erledigt"]
Art = Literal["intern", "extern"]
Vertragsstand = Literal["kein", "angebot", "beauftragt", "unterschrieben"]
Sicht = Literal["nutzen", "dringlichkeit", "machbarkeit", "risiko", "passung"]
SICHTEN: tuple[Sicht, ...] = get_args(Sicht)
EntscheidungsArt = Literal["angenommen", "abgelehnt", "zurueckgestellt"]
Anlass = Literal["eingang", "leitung"]
AuftragsStand = Literal["offen", "fertig", "gescheitert", "veraltet"]
# Gespraech zum Einreichen (gespraech.py): offen fuer die naechste Nachricht, wartet auf den Agenten,
# oder als Vorhaben uebernommen.
GespraechsStand = Literal["offen", "wartet", "uebernommen"]

# Nur ASCII-Ziffern und nur die Jahre 2000 bis 2099, sonst ordnet der Textvergleich falsch:
# "10000-01" stuende vor "9999-12", und eine Monatsliste bis dorthin endete nie.
_MONAT = re.compile(r"^20[0-9]{2}-(0[1-9]|1[0-2])$")
MONAT_FEHLER = "Monat muss JJJJ-MM sein, Jahr 2000 bis 2099"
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
    projektleitung_id: str | None  # None, solange ein Vorhaben noch keine Projektleitung hat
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


@dataclass(frozen=True)
class Ziel:
    """Ein Unternehmensziel, auf das ein Vorhaben einzahlen kann."""

    id: str
    text: str


@dataclass(frozen=True)
class Kapazitaet:
    """Wie viele Personentage eine Abteilung in einem Monat fuer Projekte hat, gepflegt von ihrer Leitung."""

    abteilung_id: str
    monat: str
    tage: int
    gesetzt_von_id: str
    gesetzt_am: datetime


@dataclass(frozen=True)
class Entscheidung:
    """Annahme, Ablehnung oder Zurueckstellen eines Vorhabens.

    `prozent` und `schwelle` halten die Lage zum Zeitpunkt der Entscheidung fest.
    """

    id: str
    projekt_id: str
    zeit: datetime
    art: EntscheidungsArt
    von_id: str
    begruendung: str
    ueberstimmt: bool
    prozent: int | None
    schwelle: int


@dataclass(frozen=True)
class Vorziehen:
    """Ein Vorhaben steht ausser der Reihe vorn, bis jemand das mit Grund wieder entfernt."""

    id: str
    projekt_id: str
    gesetzt_von_id: str
    gesetzt_am: datetime
    grund: str
    entfernt_von_id: str | None = None
    entfernt_am: datetime | None = None
    entfernt_grund: str | None = None


@dataclass(frozen=True)
class Pruefauftrag:
    """Ein Auftrag, ein Vorhaben zu bewerten, gebunden an den Stand seiner Angaben.

    `verlangt_von_id` ist None, wenn kein Mitglied den Auftrag verlangt hat.
    """

    id: str
    projekt_id: str
    anlass: Anlass
    verlangt_von_id: str | None
    angaben_stand: str
    angelegt_am: datetime
    stand: AuftragsStand = "offen"
    grund: str = ""
    beendet_am: datetime | None = None


def monat_gueltig(wert: str) -> bool:
    """Ein Monat ist `JJJJ-MM` mit Jahr 2000 bis 2099 und Monat 01 bis 12."""
    return _MONAT.fullmatch(wert) is not None


def aufwand_gueltig(wert: object) -> bool:
    """Aufwand ist eine ganze Zahl von 1 bis 5000 Personentagen; `True`/`False` zaehlen nicht."""
    return isinstance(wert, int) and not isinstance(wert, bool) and _AUFWAND_MIN <= wert <= _AUFWAND_MAX
