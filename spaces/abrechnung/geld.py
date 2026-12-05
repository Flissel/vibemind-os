"""Betraege in ganzen Cent rechnen und in deutscher Schreibweise als Text setzen."""
from __future__ import annotations

from typing import Iterable

from spaces.abrechnung.modell import Zeile


def zeilenbetrag(menge_hundertstel: int, einzelpreis_cent: int) -> int:
    """Menge mal Einzelpreis, kaufmaennisch auf ganze Cent gerundet."""
    return (menge_hundertstel * einzelpreis_cent + 50) // 100


def summe(zeilen: Iterable[Zeile]) -> int:
    return sum(zeilenbetrag(z.menge_hundertstel, z.einzelpreis_cent) for z in zeilen)


def euro(cent: int) -> str:
    """123456789 -> '1.234.567,89 €', mit geschuetztem Leerzeichen vor dem €."""
    vorzeichen = "-" if cent < 0 else ""
    ganz, rest = divmod(abs(cent), 100)
    return f"{vorzeichen}{ganz:,}".replace(",", ".") + f",{rest:02d} €"


def menge_text(menge_hundertstel: int) -> str:
    """150 -> '1,5', 100 -> '1': Nullen am Ende fallen weg."""
    ganz, rest = divmod(menge_hundertstel, 100)
    if rest == 0:
        return str(ganz)
    return f"{ganz},{rest:02d}".rstrip("0")
