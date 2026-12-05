"""Kleine Bauhelfer fuer die Tests: Fassung, Angebot und Zeile mit erfundenen Werten."""
from __future__ import annotations

import itertools
from datetime import date, datetime

from spaces.abrechnung.modell import Angebot, AngebotStand, Einheit, Fassung, Position, Zeile

_ANGELEGT = datetime(2026, 1, 1, 9, 0)
_laufend = itertools.count(1)


def F(tag: date, **preise: int) -> Fassung:
    """Eine Fassung ab `tag`, je Schluessel eine Position zum genannten Preis."""
    return Fassung(
        id=f"fassung-{tag.isoformat()}",
        gueltig_ab=tag,
        positionen=tuple(
            Position(schluessel=s, name=s, einheit="stunde", preis_cent=p, text="")
            for s, p in preise.items()
        ),
        angelegt_am=_ANGELEGT,
    )


def z(schluessel: str, menge: int, preis: int, liste: int | None = None, grund: str = "",
      einheit: Einheit = "stunde") -> Zeile:
    """Eine Zeile; ohne `liste` ist der Listenpreis gleich dem Preis."""
    return Zeile(
        schluessel=schluessel,
        name=schluessel,
        einheit=einheit,
        text="",
        menge_hundertstel=menge,
        einzelpreis_cent=preis,
        listenpreis_cent=preis if liste is None else liste,
        grund=grund,
    )


def A(stand: AngebotStand, *zeilen: Zeile, grund: str = "", bis: date | None = None) -> Angebot:
    """Ein Angebot im Stand `stand`; `grund` ist der Absagegrund, `bis` das Ende der Gueltigkeit."""
    return Angebot(
        id=f"angebot-{next(_laufend)}",
        kunde_id="kunde-1",
        stand=stand,
        zeilen=zeilen,
        gueltig_tage=30,
        angelegt_am=_ANGELEGT,
        gueltig_bis=bis,
        absage_grund=grund,
    )
