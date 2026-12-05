"""Gemeinsame Hilfen fuer die Tests des Portfolios. Enthaelt selbst keine Tests."""
from __future__ import annotations

from spaces.portfolio.bewertung import KriteriumUrteil, SichtUrteil
from spaces.portfolio.raster import GERECHNET, RASTER


def alles(punkte, belege=()):
    """Ein Urteil, das jedem Kriterium dieselben Punkte gibt."""
    return tuple(SichtUrteil(s, tuple(KriteriumUrteil(k.schluessel, punkte, "Grund", belege) for k in ks),
                             "Urteil") for s, ks in RASTER.items())


VOLL_GERECHNET = {k: 5 for k in GERECHNET}
