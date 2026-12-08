"""Was Mensch und Agent duerfen. Ohne Ein- und Ausgabe.

Die Schnittstelle fragt vor jeder Handlung hier nach. Erlaubt ist nur, was in `_ERLAUBT`
steht: eine unbekannte Art oder eine unbekannte Handlung ist verboten.
"""
from __future__ import annotations

from typing import Literal, get_args

from spaces.abrechnung.modell import HandelndeArt

Handlung = Literal["lesen", "angebot_entwerfen", "preis_abweichen", "preisliste_aendern", "kunde_pflegen",
                   "angebot_senden", "angebot_entscheiden", "angebot_verwerfen", "angebot_zurueckziehen",
                   "angebot_berichtigen", "vertrag_unterschreiben", "weitergabe_nachholen"]
HANDLUNGEN: tuple[str, ...] = get_args(Handlung)

_ERLAUBT: dict[str, frozenset[str]] = {
    "mensch": frozenset(HANDLUNGEN),
    # Der Agent entwirft nur. Alles andere, auch Zurueckziehen, Berichtigen, „Vertrag unterschrieben“ und
    # das Nachholen der Weitergabe, ist dem Menschen vorbehalten.
    "agent": frozenset({"lesen", "angebot_entwerfen"}),
}


def darf(art: HandelndeArt, handlung: str) -> bool:
    """Ob `art` die `handlung` ausfuehren darf. Alles Unbekannte ergibt False."""
    if not isinstance(art, str) or not isinstance(handlung, str):
        return False
    return handlung in _ERLAUBT.get(art, frozenset())
