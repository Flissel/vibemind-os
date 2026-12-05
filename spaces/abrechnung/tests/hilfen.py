"""Kleine Bauhelfer fuer die Tests: Fassung, Angebot und Zeile mit erfundenen Werten, ein Pool fuer
die Tests gegen Postgres und ein Einlass, der statt des Netzes eine eigene `holen`-Funktion fragt."""
from __future__ import annotations

import itertools
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime

from psycopg_pool import ConnectionPool

from spaces.abrechnung.modell import Angebot, AngebotStand, Einheit, Fassung, Position, Zeile
from spaces.zugang.einlass import Einlass, Einstellungen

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


@contextmanager
def pool_fuer(dsn: str) -> Iterator[ConnectionPool]:
    """Ein Pool mit hoechstens vier Verbindungen, wie ihn der Dienst von aussen baut. Auf eine Sperre
    wartet eine Anweisung hoechstens zehn Sekunden, damit kein Test haengen bleibt; geschlossen wird
    der Pool in jedem Fall."""
    pool = ConnectionPool(dsn, min_size=1, max_size=4, timeout=10, open=False,
                          kwargs={"options": "-c lock_timeout=10000 -c statement_timeout=30000"})
    try:
        pool.open(wait=True, timeout=10)
        yield pool
    finally:
        pool.close(timeout=5)


# --- Einlass ohne Netz -----------------------------------------------------------------------

ZUGANG_ADRESSE = "https://zugang.example.invalid"


def auskunft(org: str, art: str = "member", kennung: str = "0123456789abcdef0123456789abcdef",
             bereiche: tuple[str, ...] = ("abrechnung",), gesperrt: bool = False) -> tuple[int, bytes]:
    """Eine Antwort der Auskunft des Zugangsdienstes, wie der Einlass sie liest."""
    return 200, json.dumps({
        "organization": {"slug": org},
        "subject": {"kind": art, "id": kennung},
        "access": {"spaces": list(bereiche), "blocked": {"seit": "2026-01-01"} if gesperrt else None},
    }).encode()


class Holen:
    """Die `holen`-Funktion des Einlass in Tests: eine feste Antwort je Wert, sonst nicht erreichbar.
    Merkt sich jeden Wert, nach dem gefragt wurde."""

    def __init__(self, antworten: dict[str, tuple[int, bytes]] | None = None) -> None:
        self.antworten = dict(antworten or {})
        self.werte: list[str] = []

    def __call__(self, adresse: str, organisation: str, wert: str) -> tuple[int, bytes]:
        self.werte.append(wert)
        if wert not in self.antworten:
            raise OSError("nicht erreichbar")
        return self.antworten[wert]


def einlass_fuer(stufe: str, org: str, holen: Holen) -> Einlass:
    """Ein Einlass des Dienstes `abrechnung` auf `stufe`, der nur `holen` fragt."""
    return Einlass(Einstellungen("abrechnung", stufe, ZUGANG_ADRESSE, org), holen=holen)
