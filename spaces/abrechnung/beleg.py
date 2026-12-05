"""Je Position und Preis zaehlen, wie oft er angeboten, angenommen und abgelehnt wurde.
Ohne Ein- und Ausgabe."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal, Sequence

from spaces.abrechnung.modell import Angebot

PreisStand = Literal["annahme", "angeboten", "angenommen", "bezahlt"]

_GEZAEHLTE_STAENDE = ("gesendet", "angenommen", "abgelehnt", "zurueckgezogen")


@dataclass(frozen=True)
class Beleg:
    """Was ein Preis einer Position bisher erlebt hat. `bezahlt` bleibt vorerst 0."""

    schluessel: str
    preis_cent: int
    angeboten: int
    angenommen: int
    abgelehnt: int
    bezahlt: int
    gruende: tuple[str, ...]


@dataclass
class _Zaehler:
    angeboten: int = 0
    angenommen: int = 0
    abgelehnt: int = 0


def belege(angebote: Iterable[Angebot]) -> list[Beleg]:
    """Zaehlt nur gesendete, angenommene, abgelehnte und zurueckgezogene Angebote, je
    `(schluessel, einzelpreis_cent)`; ein zurueckgezogenes zaehlt nur als angeboten. Ein Angebot
    zaehlt je Preis einmal, auch wenn die Position darin mehrfach vorkommt."""
    zaehler: dict[tuple[str, int], _Zaehler] = {}
    gruende: dict[tuple[str, int], dict[str, None]] = {}
    for a in angebote:
        if a.stand not in _GEZAEHLTE_STAENDE:
            continue
        for paar in dict.fromkeys((z.schluessel, z.einzelpreis_cent) for z in a.zeilen):
            n = zaehler.setdefault(paar, _Zaehler())
            n.angeboten += 1
            if a.stand == "angenommen":
                n.angenommen += 1
            elif a.stand == "abgelehnt":
                n.abgelehnt += 1
                if a.absage_grund:
                    gruende.setdefault(paar, {})[a.absage_grund] = None
    return [
        Beleg(s, p, n.angeboten, n.angenommen, n.abgelehnt, 0, tuple(gruende.get((s, p), {})))
        for (s, p), n in sorted(zaehler.items())
    ]


def preis_stand(belege_der_position: Sequence[Beleg], listenpreis_cent: int) -> PreisStand:
    """Wie weit der Listenpreis belegt ist. Nur der Beleg zum Listenpreis zaehlt;
    bezahlt geht vor angenommen, angenommen vor angeboten."""
    beleg = next((b for b in belege_der_position if b.preis_cent == listenpreis_cent), None)
    if beleg is None:
        return "annahme"
    if beleg.bezahlt:
        return "bezahlt"
    if beleg.angenommen:
        return "angenommen"
    if beleg.angeboten:
        return "angeboten"
    return "annahme"
