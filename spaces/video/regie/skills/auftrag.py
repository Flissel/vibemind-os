"""Der Auftrag fuer ein Video, gemeinsam fuer Bauplan und Zuordnung.

Der Auftrag ist nur Daten; geprueft wird dort, wo ein Feld gebraucht wird (``minuten`` im Bauplan).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Auftrag:
    """Was bestellt ist. ``minuten`` ``None`` heisst: die Laenge des Skills."""

    mandant: str
    format: str = "erklaervideo"
    skill: str | None = None
    konzept_name: str = ""
    konzept_skill: str | None = None
    konzept_art: str | None = None
    minuten: float | None = None
    foliensatz: str | None = None
