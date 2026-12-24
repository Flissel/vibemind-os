"""Zaehlt, wie oft der Agent in jedem Lauf das Modell aufgerufen hat. Laeuft am PC, nur lesend.

Der Vermittler kennt keinen Lauf, er schreibt je Aufruf nur Zeit, Weg und Status. Welche Aufrufe zu welchem Auftrag
gehoeren, sagt die Zeit: Es laeuft immer nur ein Auftrag, also gehoert alles bis zum Beginn des naechsten zu ihm.

Aufruf aus dem Ordner, der `spaces` enthaelt: python -m spaces.entwurf.umgebung.aufrufe_zaehlen <Protokoll>
Das Protokoll ist die Fehlerausgabe von starten.ps1.
"""
from __future__ import annotations

import argparse
import contextlib
import math
import os
import re
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

_ZEILE = re.compile(r"vermittler: (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)Z (?:POST (/v1/messages(?:/count_tokens)?) (\d{3})\b)?")
AUFRUF = "/v1/messages"


@dataclass(frozen=True)
class Zeile:
    zeit: float
    weg: str  # leer: kein Aufruf, etwa der Start des Vermittlers
    status: int


@dataclass(frozen=True)
class Lauf:
    kennung: str
    stand: str
    gestartet: float
    beendet: float | None


@dataclass(frozen=True)
class Zahl:
    aufrufe: int
    ohne_erfolg: int  # Aufrufe mit einem anderen Status als 200
    nach_ende: int  # Aufrufe, nachdem der Auftrag beendet war
    vorabfragen: int  # count_tokens, erzeugt keinen Text
    vollstaendig: bool  # False: das Protokoll beginnt erst nach dem Lauf


def zeilen_lesen(text: str) -> list[Zeile]:
    return [Zeile(datetime.fromisoformat(zeit + "+00:00").timestamp(), weg, int(status or 0))
            for zeit, weg, status in _ZEILE.findall(text)]


def laeufe_lesen(datei: Path) -> list[Lauf]:
    """Alle Auftraege, die einen Lauf hatten, in der Reihenfolge ihres Beginns."""
    with contextlib.closing(sqlite3.connect(f"{datei.resolve().as_uri()}?mode=ro", uri=True, timeout=10)) as db:
        return [Lauf(*zeile) for zeile in db.execute(
            "SELECT kennung, stand, gestartet, beendet FROM auftraege WHERE lauf_id<>'' ORDER BY gestartet")]


def zaehlen(zeilen: list[Zeile], laeufe: list[Lauf]) -> list[tuple[Lauf, Zahl]]:
    ergebnis = []
    # Das Protokoll kennt nur ganze Sekunden, abgerundet.
    grenzen = [math.floor(lauf.gestartet) for lauf in laeufe] + [math.inf]
    for lauf, von, bis in zip(laeufe, grenzen, grenzen[1:]):
        meine = [z for z in zeilen if von <= z.zeit < bis]
        aufrufe = [z for z in meine if z.weg == AUFRUF]
        ergebnis.append((lauf, Zahl(
            aufrufe=len(aufrufe),
            ohne_erfolg=sum(z.status != 200 for z in aufrufe),
            nach_ende=sum(lauf.beendet is not None and z.zeit > lauf.beendet for z in aufrufe),
            vorabfragen=sum(z.weg != "" for z in meine) - len(aufrufe),
            vollstaendig=any(z.zeit <= lauf.gestartet for z in zeilen),
        )))
    return ergebnis


def _satz(lauf: Lauf, zahl: Zahl) -> str:
    beginn = datetime.fromtimestamp(lauf.gestartet).strftime("%d.%m.%Y %H:%M:%S")
    dauer = "laeuft noch" if lauf.beendet is None else f"{lauf.beendet - lauf.gestartet:.0f} s"
    satz = (f"{lauf.kennung}  {beginn}  {lauf.stand}, {dauer}: {zahl.aufrufe} Aufrufe, davon {zahl.ohne_erfolg} ohne "
            f"Erfolg und {zahl.nach_ende} nach dem Ende; {zahl.vorabfragen} Vorabfragen")
    return satz if zahl.vollstaendig else satz + "  UNVOLLSTAENDIG: das Protokoll beginnt erst nach dem Beginn des Laufs"


def main(argumente: list[str] | None = None) -> int:
    leser = argparse.ArgumentParser(description="Modellaufrufe je Lauf zaehlen")
    leser.add_argument("protokoll", type=Path)
    leser.add_argument("--daten", type=Path, help="Datenordner des Entwurfsdienstes, sonst wie beim Dienst")
    angaben = leser.parse_args(argumente)
    daten = angaben.daten or Path(
        os.environ.get("ENTWURF_DATEN") or Path(os.environ.get("LOCALAPPDATA", "")) / "VibeMind" / "entwurf")
    try:
        zeilen = zeilen_lesen(angaben.protokoll.read_text(encoding="utf-8", errors="replace"))
        laeufe = laeufe_lesen(daten / "auftraege.sqlite")
    except (OSError, sqlite3.Error) as fehler:
        print(f"Protokoll oder Ablage nicht lesbar: {type(fehler).__name__}", file=sys.stderr)
        return 2
    for lauf, zahl in zaehlen(zeilen, laeufe):
        print(_satz(lauf, zahl))
    if not laeufe:
        print("Noch kein Lauf")
    return 0


if __name__ == "__main__":
    sys.exit(main())
