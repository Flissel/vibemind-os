"""Datenklassen der Abrechnung und erlaubte Werte. Ohne Ein- und Ausgabe.

Geld sind ganze Cent, Mengen ganze Hundertstel (150 = 1,5). Nirgends eine Kommazahl, und
`bool` gilt nicht als Zahl.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal, TypeGuard

Einheit = Literal["stunde", "einmalig", "monat"]
AngebotStand = Literal["entwurf", "gesendet", "angenommen", "abgelehnt", "verworfen", "zurueckgezogen"]
HandelndeArt = Literal["mensch", "agent"]

_SCHLUESSEL = re.compile(r"[a-z][a-z0-9_]{1,30}")
PREIS_MAX_CENT = 10_000_000
MENGE_MIN = 1
MENGE_MAX = 100_000


@dataclass(frozen=True)
class Position:
    """Ein Eintrag der Preisliste."""

    schluessel: str
    name: str
    einheit: Einheit
    preis_cent: int
    text: str


@dataclass(frozen=True)
class Fassung:
    """Eine Fassung der Preisliste. Wird nie veraendert, nur durch eine neue abgeloest. Wer eine noch
    nicht gueltige Fassung durch eine neue ersetzt, verwirft sie: Sie bleibt mit `verworfen_am`
    stehen und gilt nie."""

    id: str
    gueltig_ab: date
    positionen: tuple[Position, ...]
    angelegt_am: datetime
    verworfen_am: datetime | None = None


@dataclass(frozen=True)
class PaketZeile:
    schluessel: str
    menge_hundertstel: int


@dataclass(frozen=True)
class Paket:
    """Vorlage aus mehreren Positionen mit Menge, zum schnellen Fuellen eines Angebots. Ein Paket
    aendert sich nicht; statt es zu aendern, legt man ein neues an und blendet das alte aus
    (`ausgeblendet_am`)."""

    id: str
    name: str
    zeilen: tuple[PaketZeile, ...]
    ausgeblendet_am: datetime | None = None


@dataclass(frozen=True)
class Urheber:
    """Wer gehandelt hat: ein Mensch oder ein Agent. `kennung` ist die feste Kennung aus der
    Anmeldung; sie steht nur im Verlauf und in keiner Antwort nach aussen."""

    name: str
    art: HandelndeArt
    kennung: str = ""


@dataclass(frozen=True)
class Kunde:
    id: str
    rechnungsname: str
    anschrift: str
    mail: str
    kontakt_ref: str
    version: int = 1
    steuernummer: str = ""


@dataclass(frozen=True)
class Zeile:
    """Eine Zeile im Angebot. Name, Einheit, Text und Listenpreis sind eine Kopie aus der
    Fassung, die beim Speichern galt; `grund` erklaert einen abweichenden Einzelpreis."""

    schluessel: str
    name: str
    einheit: Einheit
    text: str
    menge_hundertstel: int
    einzelpreis_cent: int
    listenpreis_cent: int
    grund: str


@dataclass(frozen=True)
class Aussteller:
    """Wer das Angebot macht. `hinweis` ist der Satz zur Umsatzsteuer und kommt von aussen. Firmendaten
    stehen nie in `repr`, auch nicht in dem eines Angebots."""

    name: str = field(repr=False)
    anschrift: str = field(repr=False)
    mail: str = field(repr=False)
    hinweis: str = field(repr=False)


@dataclass(frozen=True)
class Angebot:
    """Ein Angebot. Nummer, Empfaenger und `gueltig_bis` werden erst beim Festschreiben gesetzt.
    `version` zaehlt jedes Speichern, das etwas aendert (1 beim Anlegen); `von_mensch_bearbeitet`
    wird wahr, sobald ein Mensch den Entwurf gespeichert hat, und bleibt es. `angelegt_von` ist,
    wer den Entwurf angelegt hat, mit Name und Art, ohne Kennung. `zurueckgezogen_am` und
    `rueckzug_grund` gibt es genau im Stand `zurueckgezogen`; `berichtigung_grund` ist der Grund
    der letzten Berichtigung einer Entscheidung und bleibt danach stehen.

    Ein Angebot gehoert genau einem Kunden (`kunde_id`) oder genau einem Projekt (`projekt_ref`, der
    Slug von pm-claw, dann `kunde_id` None). `kontakt_ref` ist der Sales-Kontakt und steht nur an einem
    Angebot an ein Projekt; sonst sind beide leer.

    `aussteller` ist das Abbild dessen, der das Angebot beim Senden gemacht hat, und aendert sich danach
    nicht mehr. None heisst: Entwurf, verworfen oder gesendet, bevor es das Abbild gab."""

    id: str
    kunde_id: str | None
    stand: AngebotStand
    zeilen: tuple[Zeile, ...]
    gueltig_tage: int
    angelegt_am: datetime
    nummer: str | None = None
    gesendet_am: datetime | None = None
    gueltig_bis: date | None = None
    empfaenger_name: str = ""
    empfaenger_anschrift: str = ""
    entschieden_am: datetime | None = None
    absage_grund: str = ""
    version: int = 1
    von_mensch_bearbeitet: bool = False
    angelegt_von: Urheber | None = None
    zurueckgezogen_am: datetime | None = None
    rueckzug_grund: str = ""
    berichtigung_grund: str = ""
    projekt_ref: str = ""
    kontakt_ref: str = ""
    aussteller: Aussteller | None = None


@dataclass(frozen=True)
class Vertrag:
    """„Vertrag unterschrieben“ zu genau einem angenommenen Angebot. Zeigt auf das Angebot und auf den
    Kunden, der dazu gehoert; das Angebot selbst aendert sich dabei nicht (ein Angebot an ein Projekt
    behaelt `kunde_id` None). `unterschrieben_von` ist Name und Art, ohne Kennung.

    Ein Vertrag aendert sich nie, bis auf den Ausgang der Weitergabe an Auftraege (pm-claw), der genau
    einmal eingetragen wird: `weitergegeben_am` (angenommen) oder `weitergabe_abgelehnt_am` mit
    `weitergabe_abgelehnt_grund` (endgueltig abgelehnt). Beide leer heisst offen oder nicht noetig."""

    id: str
    angebot_id: str
    kunde_id: str
    unterschrieben_am: datetime
    unterschrieben_von: Urheber
    weitergegeben_am: datetime | None = None
    weitergabe_abgelehnt_am: datetime | None = None
    weitergabe_abgelehnt_grund: str | None = None


@dataclass(frozen=True)
class VerlaufsEintrag:
    """Ein Eintrag im Verlauf. Der Verlauf wird nur angehaengt."""

    id: str
    zeit: datetime
    urheber: Urheber
    art: str
    bezug: str
    alt: str
    neu: str


def _ganzzahl(wert: object) -> TypeGuard[int]:
    return isinstance(wert, int) and not isinstance(wert, bool)


def schluessel_gueltig(wert: object) -> bool:
    return isinstance(wert, str) and _SCHLUESSEL.fullmatch(wert) is not None


def preis_gueltig(wert: object) -> bool:
    return _ganzzahl(wert) and 0 <= wert <= PREIS_MAX_CENT


def menge_gueltig(wert: object) -> bool:
    return _ganzzahl(wert) and MENGE_MIN <= wert <= MENGE_MAX
