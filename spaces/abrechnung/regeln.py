"""Regeln fuers Angebot: Geschaeftstag, gueltige Fassung, Abweichungen, Anzeige-Stand, Nummer.
Ohne Ein- und Ausgabe."""
from __future__ import annotations

from datetime import date, datetime
from typing import Iterable, Sequence
from zoneinfo import ZoneInfo

from spaces.abrechnung.modell import Angebot, Fassung, Zeile

GESCHAEFTSZONE = "Europe/Berlin"
_ZONE = ZoneInfo(GESCHAEFTSZONE)


def geschaeftstag(jetzt: datetime) -> date:
    """Der Tag in deutscher Zeit, an dem `jetzt` liegt. Tag, Jahr der Nummer, Gueltigkeit und
    Ablauf rechnen damit; die Zeitpunkte selbst halten die Speicher in UTC. Ohne Zeitzone
    `ValueError`."""
    if jetzt.tzinfo is None or jetzt.utcoffset() is None:
        raise ValueError("Der Zeitpunkt braucht eine Zeitzone.")
    return jetzt.astimezone(_ZONE).date()


def gueltige_fassung(fassungen: Sequence[Fassung], tag: date) -> Fassung | None:
    """Die Fassung mit dem spaetesten `gueltig_ab`, das nicht nach `tag` liegt. Verworfene gelten nie."""
    bis_zum_tag = [f for f in fassungen if f.verworfen_am is None and f.gueltig_ab <= tag]
    return max(bis_zum_tag, key=lambda f: f.gueltig_ab, default=None)


def abweichungen(zeilen: Iterable[Zeile]) -> tuple[Zeile, ...]:
    """Zeilen, deren Einzelpreis vom Listenpreis abweicht."""
    return tuple(z for z in zeilen if z.einzelpreis_cent != z.listenpreis_cent)


def anzeige_stand(a: Angebot, heute: date) -> str:
    """Wie das Angebot angezeigt wird. „abgelaufen“ wird nicht gespeichert, sondern aus
    `gueltig_bis` gerechnet, und gilt nur fuer gesendete Angebote."""
    if a.stand == "gesendet" and a.gueltig_bis is not None and heute > a.gueltig_bis:
        return "abgelaufen"
    return a.stand


def nummer(jahr: int, laufend: int) -> str:
    """Angebotsnummer, z. B. AN-2026-0001; die laufende Zahl hat mindestens vier Stellen."""
    return f"AN-{jahr}-{laufend:04d}"
