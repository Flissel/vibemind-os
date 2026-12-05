"""Tagesgrenzen je Lauf: wie oft eine Organisation am Tag ein Modell fragen darf.

Zwei Laeufe fragen ein Modell: `pruefen` (ein Vorhaben nach dem Raster bewerten) und `fuehren`
(Gespraech und Plan-Vorschlag). Der Speicher zaehlt jeden Aufruf je Organisation, Lauf und Tag
(`lauf_buchen`, `lauf_stand`); er haelt nur die Zahl, keinen Inhalt. Ein Tag ist das Datum in UTC.
Ist die Grenze erreicht, wirft `lauf_buchen` `LaufErschoepft`, und der Aufruf zaehlt nicht mit.
Der `BeispielPruefer` der Vorfuehrung fragt kein Modell und bucht darum nichts.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal, get_args

Lauf = Literal["pruefen", "fuehren"]
GRENZE: dict[Lauf, int] = {"pruefen": 30, "fuehren": 120}
LAEUFE: tuple[str, ...] = get_args(Lauf)


class LaufErschoepft(Exception):
    """Die Organisation hat diesen Lauf heute (UTC) schon so oft gebucht, wie `GRENZE` erlaubt."""

    def __init__(self, lauf: str) -> None:
        super().__init__(lauf)
        self.lauf = lauf


def tag_utc(jetzt: datetime) -> date:
    """Der Tag von `jetzt` in UTC. Eine Zeit ohne Zeitzone gilt schon als UTC."""
    if jetzt.tzinfo is None:
        return jetzt.date()
    return jetzt.astimezone(timezone.utc).date()
