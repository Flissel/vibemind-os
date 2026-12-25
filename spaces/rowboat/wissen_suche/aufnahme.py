"""Aufnahme freigegebener Notizen ins Gedaechtnis (Hindsight), eine Runde je Stunde.

Eine Runde
- nimmt nur ``*.md`` aus den freigegebenen Ordnern (dieselbe Freigabe wie ``erinnern``, Verweise
  auf Notizen ausserhalb zaehlen nicht),
- prueft jede neue oder geaenderte Notiz mit der Datenschutz-Pruefung; schlaegt sie an, bleibt die
  Notiz draussen und steht mit ihrem Grund im Buch,
- gibt hoechstens ``hoechstens`` Notizen je Runde an Hindsight (jede kostet dort 2 bis 3 Aufrufe
  des Sprachmodells), bis zu ``parallel`` zugleich,
- loescht aus dem Gedaechtnis, was geloescht, verschoben, gesperrt oder nicht mehr freigegeben ist.

Das Buch (SQLite neben dem Index) haelt je Notiz Pruefsumme, Zustand und die Fassung der Regeln.
Aendern sich Regeln oder Sperrliste, wird jede Notiz neu geprueft, ohne Aufruf des Sprachmodells.
Rowboat-Notizen bleiben die Quelle: Buch und Gedaechtnis lassen sich jederzeit neu aufbauen.

Von Hand: ``python -m wissen_suche.aufnahme --einmal`` (eine Runde) oder ``--liste`` (gesperrte Notizen).
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from .erinnern import freigegebene
from .fakten import Gedaechtnis, GedaechtnisGestoert
from .indexer import bestand_scannen
from .pruefung import SperrlisteFehlt, gruende, regel_stand, sperrliste_laden

log = logging.getLogger(__name__)

MAX_ZEICHEN = 12000
MAX_VERSUCHE = 3
ZUSTAENDE = ("aufgenommen", "gesperrt", "zu_lang", "fehler", "offen")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS aufnahme (
    pfad TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL,
    status TEXT NOT NULL,
    grund TEXT NOT NULL DEFAULT '',
    versuche INTEGER NOT NULL DEFAULT 0,
    im_gedaechtnis INTEGER NOT NULL DEFAULT 0,
    regeln TEXT NOT NULL DEFAULT '',
    aktualisiert TEXT NOT NULL
);
"""


class Eintrag(NamedTuple):
    sha256: str
    status: str
    grund: str
    versuche: int
    im_gedaechtnis: bool
    regeln: str


class AufnahmeBuch:
    def __init__(self, datei: str | Path) -> None:
        datei = Path(datei)
        datei.parent.mkdir(parents=True, exist_ok=True)
        self._sperre = threading.Lock()
        self._db = sqlite3.connect(str(datei), check_same_thread=False)
        with self._sperre, self._db:
            self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._sperre:
            self._db.close()

    def eintraege(self) -> dict[str, Eintrag]:
        with self._sperre:
            zeilen = self._db.execute(
                "SELECT pfad, sha256, status, grund, versuche, im_gedaechtnis, regeln FROM aufnahme").fetchall()
        return {z[0]: Eintrag(z[1], z[2], z[3], z[4], bool(z[5]), z[6]) for z in zeilen}

    def setzen(self, pfad: str, sha256: str, status: str, grund: str = "", im_gedaechtnis: bool = False,
               regeln: str = "", versuche: int = 0) -> None:
        with self._sperre, self._db:
            self._db.execute(
                "INSERT INTO aufnahme (pfad, sha256, status, grund, versuche, im_gedaechtnis, regeln, aktualisiert)"
                " VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(pfad) DO UPDATE SET sha256=excluded.sha256,"
                " status=excluded.status, grund=excluded.grund, versuche=excluded.versuche,"
                " im_gedaechtnis=excluded.im_gedaechtnis, regeln=excluded.regeln, aktualisiert=excluded.aktualisiert",
                (pfad, sha256, status, grund[:300], versuche, int(im_gedaechtnis), regeln,
                 datetime.now(timezone.utc).isoformat(timespec="seconds")))

    def entfernen(self, pfad: str) -> None:
        with self._sperre, self._db:
            self._db.execute("DELETE FROM aufnahme WHERE pfad=?", (pfad,))

    def zahlen(self) -> dict[str, int]:
        with self._sperre:
            zeilen = self._db.execute("SELECT status, COUNT(*) FROM aufnahme GROUP BY status").fetchall()
        return {**{z: 0 for z in ZUSTAENDE}, **{z[0]: z[1] for z in zeilen}}

    def gesperrte(self) -> list[tuple[str, str]]:
        """Notizen, die draussen bleiben, mit Grund (Stichworte, nie der gefundene Wert)."""
        with self._sperre:
            return self._db.execute("SELECT pfad, grund FROM aufnahme WHERE status IN ('gesperrt','zu_lang','fehler')"
                                    " ORDER BY pfad").fetchall()


def _lesen(datei: Path) -> tuple[str, str] | None:
    try:
        roh = datei.read_bytes()
    except OSError:
        return None
    return hashlib.sha256(roh).hexdigest(), roh.decode("utf-8", errors="replace")


def aufnahme_runde(wurzel: Path, ordner: tuple[str, ...], buch: AufnahmeBuch, gedaechtnis: Gedaechtnis,
                   sperrwoerter: frozenset[str], hoechstens: int = 40, parallel: int = 4,
                   max_zeichen: int = MAX_ZEICHEN) -> dict:
    """Eine Runde. Liefert nur Zahlen, nie Pfade oder Inhalte."""
    erg = {"gestoert": False, "aufgenommen": 0, "gesperrt": 0, "geloescht": 0, "fehler": 0, "wartet": 0,
           "loeschen_ausgesetzt": False}
    if not gedaechtnis.gesund():
        erg["gestoert"] = True
        return erg
    wurzel = Path(wurzel)
    bestand = bestand_scannen(wurzel)
    erlaubt = {rel for rel in freigegebene(wurzel, bestand, ordner) if rel.lower().endswith(".md")}
    eintraege = buch.eintraege()
    regeln = regel_stand(sperrwoerter)

    def aus_dem_gedaechtnis(pfad: str) -> bool:
        try:
            gedaechtnis.loeschen(pfad)
        except GedaechtnisGestoert as exc:
            log.warning("Aufnahme: Loeschen gescheitert (%s)", exc)
            erg["fehler"] += 1
            return False
        erg["geloescht"] += 1
        return True

    # 1. Was nicht mehr freigegeben oder nicht mehr da ist, verschwindet. Ist der Wissensordner gerade
    #    nicht eingehaengt (leerer Bestand), wird nichts geloescht: sonst kostete jede Stoerung eine
    #    vollstaendige Neuaufnahme.
    if not bestand:
        erg["loeschen_ausgesetzt"] = bool(eintraege)
        return erg
    for pfad, e in eintraege.items():
        if pfad in erlaubt:
            continue
        if not e.im_gedaechtnis or aus_dem_gedaechtnis(pfad):
            buch.entfernen(pfad)

    # 2. Neue und geaenderte Notizen pruefen; saubere kommen auf die Liste fuer Hindsight.
    arbeit: list[tuple[str, str, str, bool, int]] = []
    for pfad in sorted(erlaubt):
        e = eintraege.get(pfad)
        gelesen = _lesen(wurzel / pfad)
        if gelesen is None:
            continue
        sha, text = gelesen
        gleich = e is not None and e.sha256 == sha
        if gleich and e.regeln == regeln and e.status != "offen":
            continue
        drin = bool(e and e.im_gedaechtnis)
        funde = gruende(text, sperrwoerter)
        if funde or len(text) > max_zeichen:
            if drin and not aus_dem_gedaechtnis(pfad):
                continue                                    # naechste Runde noch einmal
            buch.setzen(pfad, sha, "gesperrt" if funde else "zu_lang", ",".join(funde) or "zu lang", False, regeln)
            erg["gesperrt"] += 1
            continue
        if gleich and e.status == "aufgenommen" and drin:
            buch.setzen(pfad, sha, "aufgenommen", "", True, regeln)    # nur die Regeln sind neu
            continue
        arbeit.append((pfad, sha, text, drin, e.versuche if gleich and e.status == "offen" else 0))
    erg["wartet"] = max(0, len(arbeit) - max(0, hoechstens))
    arbeit = arbeit[:max(0, hoechstens)]

    # 3. Aufnehmen, bis zu ``parallel`` zugleich. Eine geaenderte Notiz wird erst geloescht, dann neu
    #    aufgenommen. Ins Buch schreibt nur dieser Faden.
    def eine(auftrag: tuple[str, str, str, bool, int]) -> tuple[bool, bool, str]:
        pfad, _, text, drin, _ = auftrag
        try:
            if drin:
                gedaechtnis.loeschen(pfad)
                drin = False
            zeit = datetime.fromtimestamp(bestand[pfad][1], timezone.utc).isoformat(timespec="seconds")
            gedaechtnis.aufnehmen(pfad, text, PurePosixPath(pfad).stem, zeit)
        except GedaechtnisGestoert as exc:
            return False, drin, str(exc)
        return True, True, ""

    if arbeit:
        with ThreadPoolExecutor(max_workers=max(1, parallel), thread_name_prefix="aufnahme") as becken:
            ergebnisse = list(becken.map(eine, arbeit))
        for (pfad, sha, _, _, versuche), (gut, drin, fehler) in zip(arbeit, ergebnisse):
            if gut:
                buch.setzen(pfad, sha, "aufgenommen", "", True, regeln)
                erg["aufgenommen"] += 1
            else:
                versuche += 1
                buch.setzen(pfad, sha, "fehler" if versuche >= MAX_VERSUCHE else "offen", fehler, drin, regeln,
                            versuche)
                erg["fehler"] += 1
    return erg


class Aufnahme(threading.Thread):
    """Faden: eine Runde nach dem Start, danach alle ``abstand_s`` Sekunden."""

    def __init__(self, wurzel: Path, ordner: tuple[str, ...], buch: AufnahmeBuch, gedaechtnis: Gedaechtnis,
                 sperrliste_datei: str, abstand_s: int = 3600, hoechstens: int = 40, parallel: int = 4) -> None:
        super().__init__(name="wissen-aufnahme", daemon=True)
        self.wurzel, self.ordner, self.buch, self.gedaechtnis = Path(wurzel), ordner, buch, gedaechtnis
        self.sperrliste_datei = sperrliste_datei
        self.abstand_s, self.hoechstens, self.parallel = abstand_s, hoechstens, parallel
        self.runde_fertig = threading.Event()
        self._stopp = threading.Event()

    def stoppen(self) -> None:
        self._stopp.set()

    def runde(self) -> dict | None:
        try:
            # Jede Runde neu lesen: eine geaenderte Sperrliste gilt ohne Neustart. Fehlt sie, laeuft nichts.
            sperrwoerter = sperrliste_laden(self.sperrliste_datei)
            erg = aufnahme_runde(self.wurzel, self.ordner, self.buch, self.gedaechtnis, sperrwoerter,
                                 self.hoechstens, self.parallel)
            log.info("Aufnahme: %s; Buch %s", erg, self.buch.zahlen())
            return erg
        except SperrlisteFehlt as exc:
            log.error("Aufnahme ausgesetzt: %s", exc)
        except Exception:  # noqa: BLE001 - der Faden darf nicht sterben
            log.exception("Aufnahme-Runde fehlgeschlagen")
        finally:
            self.runde_fertig.set()
        return None

    def run(self) -> None:
        while not self._stopp.is_set():
            self.runde()
            self._stopp.wait(self.abstand_s)


def buch_datei(index_datei: str) -> Path:
    return Path(index_datei).parent / "aufnahme.sqlite"


def main(argv: list[str] | None = None) -> int:
    import os
    import sys

    from .erinnern import ordner_liste
    from .server import baue_gedaechtnis, einstellungen_laden

    argv = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    e = einstellungen_laden(os.environ)
    buch = AufnahmeBuch(buch_datei(e.index_datei))
    try:
        if argv == ["--liste"]:
            for pfad, grund in buch.gesperrte():
                print(f"{grund}\t{pfad}")
            print(json.dumps(buch.zahlen(), ensure_ascii=False))
            return 0
        if argv != ["--einmal"]:
            print("Aufruf: python -m wissen_suche.aufnahme --einmal | --liste", file=sys.stderr)
            return 2
        gedaechtnis = baue_gedaechtnis(e)
        ordner = ordner_liste(e.erinnern_ordner)
        if gedaechtnis is None or not ordner:
            print("HINDSIGHT_URL und ERINNERN_ORDNER muessen gesetzt sein", file=sys.stderr)
            return 2
        erg = aufnahme_runde(Path(e.wissen_ordner), ordner, buch, gedaechtnis, sperrliste_laden(e.sperrliste_datei),
                             e.aufnahme_hoechstens, e.aufnahme_parallel)
        print(json.dumps({"runde": erg, "buch": buch.zahlen()}, ensure_ascii=False))
        return 0 if not erg["gestoert"] else 1
    finally:
        buch.close()


if __name__ == "__main__":
    raise SystemExit(main())
