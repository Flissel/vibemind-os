"""Quellen der Abrechnung: Aufträge (pm-claw, ueber pm-mcp) und Sales. Beide werden nur gelesen.

Hier stehen die festen Fehlertexte der Lesewege, die Ausnahmen fuer eine Quelle, die gerade nicht
da ist, und die Protokolle, ueber die die Wege die Quellen fragen. Die echten Zugaenge sind
`pm_leser.PmLeser` (pm-claw) und der Sales-Leser; Tests geben Attrappen hinein.

Eine Quelle, die nicht eingerichtet oder gerade nicht erreichbar ist, ergibt 503 mit einem der vier
Texte, und der Rest der Abrechnung laeuft weiter. Ein Projekt oder Kontakt, den es nicht gibt, ergibt
404.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Mapping, Protocol

PM_AUS = "Aufträge (pm-claw) sind für die Abrechnung nicht eingerichtet."
PM_GESTOERT = "Aufträge (pm-claw) sind gerade nicht erreichbar."
SALES_AUS = "Sales ist für die Abrechnung nicht eingerichtet."
SALES_GESTOERT = "Sales ist gerade nicht erreichbar."
PROJEKT_FEHLT = "Dieses Projekt gibt es in Aufträge nicht."
KONTAKT_FEHLT = "Diesen Sales-Kontakt gibt es nicht."

_TEXTE_503 = frozenset({PM_AUS, PM_GESTOERT, SALES_AUS, SALES_GESTOERT})


class QuelleNichtDa(Exception):
    """Eine Quelle ist nicht eingerichtet oder gerade nicht erreichbar (503). `str()` ist immer
    einer der vier 503-Texte; einen anderen Text nimmt sie nicht an, damit nie ein Wert, eine Adresse
    oder ein Datenbanktext nach aussen geht."""

    def __init__(self, text: str) -> None:
        if text not in _TEXTE_503:
            raise ValueError("QuelleNichtDa nimmt nur einen der vier 503-Texte")
        super().__init__(text)


class PmNichtErreichbar(QuelleNichtDa):
    """pm-claw ist nicht erreichbar oder hat keine brauchbare Antwort geliefert. Geworfen nur von
    `PmLeser`; `str()` ist immer `PM_GESTOERT`. Die Lesewege behandeln sie wie jeden Ausfall von
    pm-claw (503), Teil D faengt sie beim Hinweis an pm-claw und laesst die Weitergabe offen."""

    def __init__(self) -> None:
        super().__init__(PM_GESTOERT)


class PmZugang(Protocol):
    def werkzeug(self, name: str, argumente: Mapping[str, object]) -> dict[str, object]:
        """Ruft ein Werkzeug von pm-mcp auf. Wirft bei einem Ausfall `PmNichtErreichbar`; eine
        Antwort `{"fehler": ...}` des Werkzeugs kommt als Dict zurueck."""
        ...


class SalesZugang(Protocol):
    def kontakt(self, lead_id: uuid.UUID) -> dict[str, object] | None:
        ...

    def mails(self, lead_id: uuid.UUID, tage: int) -> list[dict[str, object]]:
        ...


@dataclass(frozen=True)
class Quellen:
    """Die Zugaenge der Lesewege; `None` heisst: nicht eingerichtet."""
    pm: PmZugang | None = None
    sales: SalesZugang | None = None
