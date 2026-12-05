"""Fortschritt aus Arbeitspaketen rechnen. Ohne Ein- und Ausgabe.

Fortschritt wird nie eingegeben, nur gerechnet: erledigte Personentage durch alle
Personentage, abgerundet. Ein Paket `in_arbeit` zaehlt nicht als erledigt. Hat ein Anteil
noch keine Arbeitspakete, ist das Projekt nicht durchgeplant und steht hoechstens bei 99.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Sequence

from spaces.portfolio.modell import Anteil, Arbeitspaket

_HOECHSTENS_UNGEPLANT = 99


@dataclass(frozen=True)
class Fortschritt:
    erledigt_pt: int
    gesamt_pt: int
    prozent: int
    geplant: bool


@dataclass(frozen=True)
class ProjektFortschritt:
    gesamt: Fortschritt
    je_anteil: dict[str, Fortschritt]
    ungeplant: tuple[str, ...]


def fortschritt(pakete: Iterable[Arbeitspaket]) -> Fortschritt:
    """Fortschritt einer Menge von Arbeitspaketen. Ohne Pakete: 0 und nicht geplant."""
    liste = list(pakete)
    gesamt_pt = sum(paket.aufwand_pt for paket in liste)
    erledigt_pt = sum(paket.aufwand_pt for paket in liste if paket.stand == "erledigt")
    prozent = erledigt_pt * 100 // gesamt_pt if gesamt_pt else 0
    return Fortschritt(erledigt_pt, gesamt_pt, prozent, bool(liste))


def projekt_fortschritt(anteile: Sequence[Anteil], pakete: Iterable[Arbeitspaket]) -> ProjektFortschritt:
    """Fortschritt je Anteil und fuer das ganze Projekt.

    Ein Paket, dessen Anteil nicht in `anteile` steht, ist ein Fehler (`ValueError`).
    """
    je_kennung: dict[str, list[Arbeitspaket]] = {anteil.id: [] for anteil in anteile}
    for paket in pakete:
        if paket.anteil_id not in je_kennung:
            raise ValueError(f"Arbeitspaket {paket.id} gehoert zu keinem bekannten Anteil")
        je_kennung[paket.anteil_id].append(paket)

    je_anteil = {kennung: fortschritt(liste) for kennung, liste in je_kennung.items()}
    ungeplant = tuple(anteil.id for anteil in anteile if not je_kennung[anteil.id])
    gesamt = fortschritt(paket for liste in je_kennung.values() for paket in liste)
    if ungeplant and gesamt.prozent > _HOECHSTENS_UNGEPLANT:
        gesamt = replace(gesamt, prozent=_HOECHSTENS_UNGEPLANT)
    return ProjektFortschritt(gesamt, je_anteil, ungeplant)
