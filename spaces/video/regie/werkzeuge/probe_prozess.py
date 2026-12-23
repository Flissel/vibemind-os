"""Bildpruefung eines Skills fuer eine Marke als eigener Prozess: bis 145 Renders, also mit Zeitlimit von aussen.

``python -m spaces.video.regie.werkzeuge.probe_prozess <datei.json>``: Die Datei traegt ``{"skill", "mandant",
"marke"}`` (``marke`` sind die Werte der Marke, fuer ``allgemein`` ``null``). Daneben entsteht ``ergebnis_datei`` mit
``{"bestanden", "satz"}``; der Satz ist der erste Fehler der Bildpruefung. Das Ergebnis, das zaehlt, legt
``probe_folien`` selbst in der Ablage der Skills ab.

Rueckgabe: 0 bestanden, 1 durchgefallen, 2 Fehler. Bei 2 gibt es keine Ergebnis-Datei, auch keine alte.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from spaces.video.regie.skills.ablage import ablage, skills_ordner
from spaces.video.regie.skills.grenzen import NAME
from spaces.video.regie.skills.probe import probe_folien
from spaces.video.regie.skills.skill import skill_laden

# privat in lauf.py; die Dateien der Bildpruefung liegen im Ordner des Laufs und werden genauso gelesen und geschrieben
from .lauf import LaufFehler, _json_lesen, _json_schreiben

LOG = logging.getLogger(__name__)

BESTANDEN, DURCHGEFALLEN, FEHLER = 0, 1, 2


def ergebnis_datei(datei: Path) -> Path:
    """Wo das Ergebnis zu dieser Auftragsdatei steht; ein Skillname enthaelt nie einen Punkt."""
    return datei.with_name(f"{datei.stem}.ergebnis.json")


def _pruefen(datei: Path) -> int:
    auftrag = _json_lesen(datei)
    wurzel = ablage()
    if auftrag is None or wurzel is None:
        raise LaufFehler("Auftrag oder Ablage fehlt.")
    name = auftrag["skill"]
    if not isinstance(name, str) or NAME.fullmatch(name) is None:
        raise LaufFehler("Der Skill hat keinen gültigen Namen.")
    skill = skill_laden(skills_ordner(wurzel) / name)
    ergebnis = probe_folien(skill, mandant=auftrag["mandant"], marke=auftrag["marke"])
    bestanden = ergebnis["bestanden"] is True
    satz = "" if bestanden else next(iter(ergebnis["fehler"]), f"Skill {name}: Bildprüfung nicht bestanden.")
    _json_schreiben(ergebnis_datei(datei), {"bestanden": bestanden, "satz": satz})
    return BESTANDEN if bestanden else DURCHGEFALLEN


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        LOG.error("Bildpruefung: genau eine Datei angeben.")
        return FEHLER
    datei = Path(argv[0])
    try:
        ergebnis_datei(datei).unlink(missing_ok=True)
        return _pruefen(datei)
    except Exception:   # noqa: BLE001 - jeder Fehler heisst: nicht geprueft; der Aufrufer liest nur die Rueckgabe
        LOG.exception("Bildpruefung nicht moeglich")
        return FEHLER


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main(sys.argv[1:]))
