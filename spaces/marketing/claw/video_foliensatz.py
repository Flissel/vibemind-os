"""Foliensatz einer Marke (Video-Setup je Marke, 117): die zwei Foliensaetze des Hauses oder ein gemeldeter Skill.

`standard` und `erklaer` sind die heutigen Folien ohne und mit Erklaer-Rahmen; jeder andere Name ist ein Skill (Form
und Stilblatt kommen dann aus dem Skill, Arbeit „Video-Skills und Hermes-Regie“). Kein Name heisst: die Vorgabe des
Rechners (WERKBANK_ERKLAER)."""
from __future__ import annotations

HAUS = ("standard", "erklaer")


def art(name: str | None) -> str:
    """Art des Namens: "vorgabe" (kein Name), "haus" (standard, erklaer) oder "skill"."""
    if not name:
        return "vorgabe"
    return "haus" if name in HAUS else "skill"


def rahmen_an(name: str | None, vorgabe: bool) -> bool:
    """Erklaer-Rahmen an? erklaer ja, standard nein, ein Skill oder kein Name: die Vorgabe des Rechners."""
    if name == "erklaer":
        return True
    if name == "standard":
        return False
    return vorgabe
