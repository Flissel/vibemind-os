"""Wirksamen Zugang aus der Regelkette rechnen. Ohne Ein- und Ausgabe.

Die Kette beginnt immer mit der Regel der Organisation, danach folgen Mitglied und/oder
Schluessel. Eine untere Ebene kann nur einschraenken: Bereiche sind der Schnitt aller gesetzten
Mengen, die erste Sperre von oben gewinnt.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, Sequence

Ebene = Literal["organization", "member", "key"]

_BEREICH = re.compile(r"[a-z][a-z0-9_-]{0,63}")
_ERLAUBTE_KETTEN = (
    ("organization",),
    ("organization", "member"),
    ("organization", "key"),
    ("organization", "member", "key"),
)


@dataclass(frozen=True)
class Regel:
    """Was auf einer Ebene gesetzt ist. `None` heisst: nichts gesetzt, es gilt die Ebene darueber."""

    ebene: Ebene
    gesperrt: bool | None = None
    bereiche: frozenset[str] | None = None
    meldung: str = ""


@dataclass(frozen=True)
class Sperre:
    ebene: Ebene
    meldung: str


@dataclass(frozen=True)
class Zugang:
    """Ergebnis der Kette. `bereiche` ist sortiert und leer, sobald gesperrt ist."""

    gesperrt: Sperre | None
    bereiche: tuple[str, ...]


def bereich_gueltig(kennung: object) -> bool:
    return isinstance(kennung, str) and _BEREICH.fullmatch(kennung) is not None


def wirksam(kette: Sequence[Regel]) -> Zugang:
    """Rechnet den wirksamen Zugang. Wirft `ValueError` bei einer Kette in falscher Form."""
    if tuple(r.ebene for r in kette) not in _ERLAUBTE_KETTEN:
        raise ValueError("Regelkette in falscher Form")
    for regel in kette:
        if regel.gesperrt:
            return Zugang(Sperre(regel.ebene, regel.meldung), ())
    # Eine Organisation ohne gesetzte Bereiche hat keine: nichts ist die sichere Vorgabe.
    menge = kette[0].bereiche or frozenset()
    for regel in kette[1:]:
        if regel.bereiche is not None:
            menge = menge & regel.bereiche
    return Zugang(None, tuple(sorted(menge)))
