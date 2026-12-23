"""Fremder Text für die Konsole."""
from __future__ import annotations


def druckbar(text: str) -> str:
    """Nur druckbare Zeichen und Zeilenumbrüche: Mit Steuerzeichen könnte ein Bericht die Konsole umschreiben."""
    return "".join(z if z.isprintable() or z == "\n" else " " for z in text)
