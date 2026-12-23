"""Auftragsablage des Entwurfsdienstes: SQLite-Datei und Ordner der Fassungen.

Steuerung und Laeufer greifen aus verschiedenen Faeden zu. Darum hat jeder Aufruf eine eigene
Verbindung, und jeder Wechsel des Stands ist ein einzelnes UPDATE, das den alten Stand prueft.
"""
from __future__ import annotations

import contextlib
import json
import sqlite3
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from spaces.entwurf.pfade import KENNUNG, neue_kennung

STAENDE = ("wartet", "baut", "fertig", "fehler", "abgebrochen")
_ENDSTAENDE = STAENDE[2:]
_MERKBAR = frozenset({"projekt_id", "lauf_id", "lauf_offen", "gezaehlt", "ohne_marke", "vermerke"})

_TABELLE = """
CREATE TABLE IF NOT EXISTS auftraege (
    nummer           INTEGER PRIMARY KEY AUTOINCREMENT,
    kennung          TEXT NOT NULL UNIQUE,
    titel            TEXT NOT NULL,
    beschreibung     TEXT NOT NULL,
    marke            TEXT NOT NULL,
    herkunft_art     TEXT NOT NULL,
    herkunft_kennung TEXT NOT NULL,
    stand            TEXT NOT NULL DEFAULT 'wartet',
    fassung          INTEGER NOT NULL DEFAULT 0,
    fehler           TEXT NOT NULL DEFAULT '',
    ohne_marke       INTEGER NOT NULL DEFAULT 0,
    vermerke         TEXT NOT NULL DEFAULT '[]',
    projekt_id       TEXT NOT NULL DEFAULT '',
    lauf_id          TEXT NOT NULL DEFAULT '',
    lauf_offen       INTEGER NOT NULL DEFAULT 0,
    gezaehlt         INTEGER NOT NULL DEFAULT 0,
    gebucht          INTEGER NOT NULL DEFAULT 0,
    erstellt         REAL NOT NULL,
    gestartet        REAL,
    beendet          REAL
)
"""


@dataclass(frozen=True)
class Auftrag:
    kennung: str
    titel: str
    beschreibung: str
    marke: str
    herkunft_art: str
    herkunft_kennung: str
    stand: str
    fassung: int
    fehler: str
    ohne_marke: bool
    vermerke: tuple[str, ...]
    projekt_id: str
    lauf_id: str
    lauf_offen: bool
    gezaehlt: bool
    gebucht: bool
    erstellt: float
    gestartet: float | None
    beendet: float | None


def _auftrag(zeile: sqlite3.Row) -> Auftrag:
    werte = dict(zeile)
    del werte["nummer"]
    for feld in ("ohne_marke", "lauf_offen", "gezaehlt", "gebucht"):
        werte[feld] = bool(werte[feld])
    werte["vermerke"] = tuple(json.loads(werte["vermerke"]))
    return Auftrag(**werte)


class Ablage:
    def __init__(self, daten: Path, uhr: Callable[[], float] = time.time, *, einrichten: bool = True) -> None:
        self._daten = daten
        self._datei = daten / "auftraege.sqlite"
        self._uhr = uhr
        if einrichten:
            self.einrichten()

    def einrichten(self) -> None:
        """Legt Ordner und Tabelle an, falls sie fehlen. Davor veraendert die Ablage nichts und ist nicht nutzbar."""
        self._daten.mkdir(parents=True, exist_ok=True)
        with self._verbindung() as db:
            db.execute(_TABELLE)

    @property
    def daten(self) -> Path:
        """Datenordner; darin hat jeder Auftrag einen Ordner mit seiner Kennung als Namen."""
        return self._daten

    @contextlib.contextmanager
    def _verbindung(self) -> Iterator[sqlite3.Connection]:
        # isolation_level=None: jede Anweisung gilt sofort, Transaktionen beginnt nur `anlegen`.
        with contextlib.closing(sqlite3.connect(self._datei, timeout=10, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            yield db

    def _aendern(self, anweisung: str, werte: tuple) -> bool:
        with self._verbindung() as db:
            return db.execute(anweisung, werte).rowcount == 1

    def _liste(self, bedingung: str) -> list[Auftrag]:
        with self._verbindung() as db:
            zeilen = db.execute(f"SELECT * FROM auftraege WHERE {bedingung} ORDER BY nummer").fetchall()
        return [_auftrag(zeile) for zeile in zeilen]

    def anlegen(self, titel: str, beschreibung: str, marke: str, herkunft_art: str,
                herkunft_kennung: str) -> tuple[Auftrag, bool]:
        """Legt einen Auftrag an. Ist fuer die Herkunft noch einer offen, kommt dieser zurueck (neu = False)."""
        with self._verbindung() as db:
            db.execute("BEGIN IMMEDIATE")  # Suchen und Anlegen als ein Schritt, sonst entstehen Doppelte
            zeile = db.execute(
                "SELECT * FROM auftraege WHERE herkunft_art=? AND herkunft_kennung=? AND stand IN ('wartet', 'baut')",
                (herkunft_art, herkunft_kennung),
            ).fetchone()
            neu = zeile is None
            if neu:
                kennung = neue_kennung()
                db.execute(
                    "INSERT INTO auftraege (kennung, titel, beschreibung, marke, herkunft_art, herkunft_kennung,"
                    " erstellt) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (kennung, titel, beschreibung, marke, herkunft_art, herkunft_kennung, self._uhr()),
                )
                zeile = db.execute("SELECT * FROM auftraege WHERE kennung=?", (kennung,)).fetchone()
            db.execute("COMMIT")
        return _auftrag(zeile), neu

    def hole(self, kennung: str) -> Auftrag:
        """KeyError bei falscher Form oder unbekannter Kennung."""
        if not KENNUNG.fullmatch(kennung):
            raise KeyError(kennung)
        with self._verbindung() as db:
            zeile = db.execute("SELECT * FROM auftraege WHERE kennung=?", (kennung,)).fetchone()
        if zeile is None:
            raise KeyError(kennung)
        return _auftrag(zeile)

    def naechster(self) -> Auftrag | None:
        with self._verbindung() as db:
            zeile = db.execute("SELECT * FROM auftraege WHERE stand='wartet' ORDER BY nummer LIMIT 1").fetchone()
        return None if zeile is None else _auftrag(zeile)

    def beginnen(self, kennung: str) -> bool:
        return self._aendern("UPDATE auftraege SET stand='baut', gestartet=? WHERE kennung=? AND stand='wartet'",
                             (self._uhr(), kennung))

    def merken(self, kennung: str, **felder: object) -> None:
        """Haelt Angaben zum Lauf fest, in jedem Stand. Den Stand selbst aendert `merken` nie."""
        fremd = felder.keys() - _MERKBAR
        if fremd:
            raise ValueError(f"Feld nicht erlaubt: {', '.join(sorted(fremd))}")
        if not felder:
            return
        if "vermerke" in felder:
            felder["vermerke"] = json.dumps(list(felder["vermerke"]))
        zuweisungen = ", ".join(f"{feld}=?" for feld in felder)
        if not self._aendern(f"UPDATE auftraege SET {zuweisungen} WHERE kennung=?", (*felder.values(), kennung)):
            raise KeyError(kennung)

    def beenden(self, kennung: str, stand: str, *, fehler: str = "", fassung: int | None = None) -> bool:
        """Schliesst einen bauenden Auftrag ab. False heisst: Ein Abbruch war schneller."""
        if stand not in _ENDSTAENDE:
            raise ValueError(f"Kein Endstand: {stand}")
        return self._aendern(
            "UPDATE auftraege SET stand=?, fehler=?, fassung=COALESCE(?, fassung), beendet=?"
            " WHERE kennung=? AND stand='baut'",
            (stand, fehler, fassung, self._uhr(), kennung),
        )

    def abbrechen(self, kennung: str) -> bool:
        return self._aendern(
            "UPDATE auftraege SET stand='abgebrochen', beendet=? WHERE kennung=? AND stand IN ('wartet', 'baut')",
            (self._uhr(), kennung),
        )

    def buchung_festhalten(self, kennung: str) -> bool:
        """True genau einmal je Auftrag: Nur wer True bekommt, darf den Lauf beim Tageszaehler buchen."""
        return self._aendern("UPDATE auftraege SET gebucht=1 WHERE kennung=? AND gebucht=0", (kennung,))

    def ungebuchte(self) -> list[Auftrag]:
        """Beendete Auftraege, deren Lauf gezaehlt, aber noch nicht gebucht ist."""
        return self._liste("gezaehlt=1 AND gebucht=0 AND stand<>'baut'")

    def unterbrochene(self) -> list[Auftrag]:
        """Auftraege, die beim letzten Ende des Dienstes noch gebaut wurden."""
        return self._liste("stand='baut'")

    def offene_laeufe(self) -> list[Auftrag]:
        """Beendete Auftraege, deren Lauf im Entwurfswerkzeug noch nicht nachweislich zu Ende ist."""
        return self._liste("lauf_offen=1 AND stand<>'baut'")

    def fassung_ordner(self, kennung: str, n: int) -> Path:
        """Ordner einer Fassung; legt ihn nicht an."""
        if not KENNUNG.fullmatch(kennung):
            raise KeyError(kennung)
        if n < 1:
            raise ValueError(f"Keine Fassung: {n}")
        return self._daten / kennung / f"fassung-{n}"
